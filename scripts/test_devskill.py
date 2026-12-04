#!/usr/bin/env python3
"""Unit and integration test suite for DevSkill executable tooling.

Run via:
  python3 -m unittest discover -s scripts -p "test_*.py" -v
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_module(module_name: str, file_path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module from {file_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module  # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(module)
    return module


pr_wait = _load_module("pr_wait", REPO_ROOT / "scripts" / "pr-wait.py")
validate_skill = _load_module("validate_skill", REPO_ROOT / "scripts" / "validate-skill.py")
route = _load_module("route", REPO_ROOT / "scripts" / "route.py")
done_gate = _load_module("done_gate", REPO_ROOT / "scripts" / "done-gate.py")
read_receipt = _load_module("read_receipt", REPO_ROOT / "scripts" / "read-receipt.py")
compound_solution = _load_module(
    "compound_solution", REPO_ROOT / "scripts" / "compound-solution.py"
)


class TestPrWaitHelpers(unittest.TestCase):
    def test_bot_name_classification(self) -> None:
        self.assertEqual(pr_wait.bot_name("greptile-apps[bot]"), "greptile")
        self.assertEqual(pr_wait.bot_name("Macroscope Check"), "macroscope")
        self.assertEqual(pr_wait.bot_name("coderabbitai[bot]"), "coderabbit")
        self.assertIsNone(pr_wait.bot_name("alice-dev"))
        self.assertIsNone(pr_wait.bot_name(None))

    def test_plain_and_snippet(self) -> None:
        raw = "<!-- hidden --><div>Hello &amp; <b>world</b>   from   PR</div>"
        self.assertEqual(pr_wait.plain(raw).strip(), "Hello &  world    from   PR")
        self.assertEqual(pr_wait.snippet(raw, limit=20), "Hello & world fro...")
        self.assertEqual(pr_wait.snippet("short text", limit=50), "short text")

    def test_verdict_extraction(self) -> None:
        body = "Summary\n**Confidence Score: 5/5** — looks solid\nDetails..."
        self.assertEqual(pr_wait.verdict(body), "Confidence Score: 5/5 — looks solid")
        self.assertEqual(pr_wait.verdict("No summary marker here"), "")

    def test_digest_uses_sha256(self) -> None:
        sample = "<p>All   checks   passed</p>"
        normalized = " All checks passed "
        expected = hashlib.sha256(normalized.encode()).hexdigest()[:12]
        self.assertEqual(pr_wait.digest(sample), expected)
        self.assertEqual(len(pr_wait.digest(sample)), 12)

    def test_parse_target_accepts_url_and_number(self) -> None:
        completed = subprocess.CompletedProcess(args=["gh"], returncode=0, stdout='{"number":42}', stderr="")
        with mock.patch.object(pr_wait, "gh", return_value=completed):
            repo, pr = pr_wait.parse_target("https://github.com/acme/widget/pull/42/files", None)
            self.assertEqual((repo, pr), ("acme/widget", 42))

            repo2, pr2 = pr_wait.parse_target("#99", "acme/widget")
            self.assertEqual((repo2, pr2), ("acme/widget", 99))

    def test_parse_target_rejects_invalid_inputs(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            pr_wait.parse_target("not-a-pr", "acme/widget")
        self.assertEqual(ctx.exception.code, 2)

        with self.assertRaises(SystemExit) as ctx2:
            pr_wait.parse_target("0", "acme/widget")
        self.assertEqual(ctx2.exception.code, 2)

        with self.assertRaises(SystemExit) as ctx3:
            pr_wait.parse_target("12", "invalid_repo_format")
        self.assertEqual(ctx3.exception.code, 2)


class TestPrWaitWatcherFetch(unittest.TestCase):
    def _make_watcher(self, tmpdir: str) -> pr_wait.Watcher:
        with mock.patch.object(pr_wait, "STATE_DIR", Path(tmpdir)):
            return pr_wait.Watcher("acme/widget", 42, "ready", 20)

    def test_fetch_pr_handles_graphql_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            watcher = self._make_watcher(tmpdir)
            err_payload = json.dumps({"errors": [{"message": "Resource not accessible by integration"}]})
            proc = subprocess.CompletedProcess(args=["gh"], returncode=0, stdout=err_payload, stderr="")
            with mock.patch.object(pr_wait, "gh", return_value=proc):
                with self.assertRaises(pr_wait.GhError) as ctx:
                    watcher.fetch_pr()
                self.assertIn("GraphQL error", str(ctx.exception))
                self.assertFalse(ctx.exception.transient)

    def test_fetch_pr_handles_null_pull_request(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            watcher = self._make_watcher(tmpdir)
            null_payload = json.dumps({"data": {"viewer": {"login": "bot"}, "repository": {"pullRequest": None}}})
            proc = subprocess.CompletedProcess(args=["gh"], returncode=0, stdout=null_payload, stderr="")
            with mock.patch.object(pr_wait, "gh", return_value=proc):
                with self.assertRaises(pr_wait.GhError) as ctx:
                    watcher.fetch_pr()
                self.assertIn("not found or inaccessible", str(ctx.exception))
                self.assertFalse(ctx.exception.transient)

    def test_fetch_pr_falls_back_to_rest_on_rate_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            watcher = self._make_watcher(tmpdir)
            rest_pr = json.dumps(
                {
                    "html_url": "https://github.com/acme/widget/pull/42",
                    "state": "open",
                    "merged": False,
                    "mergeable_state": "clean",
                    "head": {"sha": "abc1234567890"},
                    "base": {"ref": "main", "sha": "def0987654321"},
                    "user": {"login": "alice"},
                }
            )

            def fake_gh(args: list[str], allow: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
                if args[:2] == ["api", "graphql"]:
                    raise pr_wait.GhError("gh: API rate limit exceeded for GraphQL", transient=True)
                if args == ["api", "repos/acme/widget/pulls/42"]:
                    return subprocess.CompletedProcess(args=args, returncode=0, stdout=rest_pr, stderr="")
                if args == ["api", "user", "--jq", ".login"]:
                    return subprocess.CompletedProcess(args=args, returncode=0, stdout="alice\n", stderr="")
                raise AssertionError(f"Unexpected gh call: {args}")

            with mock.patch.object(pr_wait, "gh", side_effect=fake_gh):
                pr = watcher.fetch_pr()
                self.assertEqual(pr["state"], "OPEN")
                self.assertEqual(pr["headRefOid"], "abc1234567890")
                self.assertEqual(pr["baseRefName"], "main")
                self.assertEqual(pr["mergeStateStatus"], "CLEAN")
                self.assertEqual(pr["viewer"], "alice")


class TestValidateSkillUnit(unittest.TestCase):
    def test_frontmatter_validation_accepts_valid_and_rejects_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            good = Path(tmpdir) / "GOOD.md"
            good.write_text(
                "---\n"
                "name: devskill\n"
                "description: Production software engineering skill.\n"
                "metadata:\n"
                '  version: "2.0.0"\n'
                "---\n# Title\n",
                encoding="utf-8",
            )
            self.assertEqual(validate_skill.validate_skill_frontmatter(good), [])

            bad = Path(tmpdir) / "BAD.md"
            bad.write_text(
                "---\n"
                "name: Bad_Name!\n"
                "description: ok\n"
                "metadata:\n"
                "  count: 42\n"
                "  enabled: true\n"
                "---\n",
                encoding="utf-8",
            )
            errs = validate_skill.validate_skill_frontmatter(bad)
            self.assertEqual(len(errs), 3)

    def test_strip_code_from_markdown_skips_fences_and_inline(self) -> None:
        sample = (
            "Real [link](valid.md)\n"
            "Inline `[not-a-link](missing.md)` here\n"
            "```markdown\n"
            "[fenced](also-missing.md)\n"
            "```\n"
            "After [second](valid2.md)\n"
        )
        cleaned = validate_skill.strip_code_from_markdown(sample)
        self.assertIn("[link](valid.md)", cleaned)
        self.assertIn("[second](valid2.md)", cleaned)
        self.assertNotIn("missing.md", cleaned)
        self.assertNotIn("also-missing.md", cleaned)

    def test_strip_jsonc_comments_preserves_urls_in_strings(self) -> None:
        jsonc = (
            "{\n"
            '  // top comment\n'
            '  "$schema": "https://json.schemastore.org/tsconfig",\n'
            '  /* block comment */\n'
            '  "strict": true\n'
            "}\n"
        )
        parsed = json.loads(validate_skill.strip_jsonc_comments(jsonc))
        self.assertEqual(parsed["$schema"], "https://json.schemastore.org/tsconfig")
        self.assertTrue(parsed["strict"])

    def test_parse_archetypes_counts_one_of_alternatives_as_one_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            routing_file = Path(tmpdir) / "ROUTING.md"
            routing_file.write_text(
                "### Archetype 1: Example\n"
                "| **Mandatory Reading List (In Order)** | "
                "1. [first](first.md)<br>"
                "2. [option-a](option-a.md) or [option-b](option-b.md) (choose exactly one)<br>"
                "3. [last](last.md) |\n",
                encoding="utf-8",
            )
            archetypes = validate_skill.parse_archetypes(routing_file)
            self.assertEqual(archetypes[0]["reading_list_file_count"], 3)

    def test_parse_rules_detects_duplicates_and_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            rules_file = Path(tmpdir) / "RULES.md"
            rules_file.write_text(
                "- **R-001 [First Rule]**: body\n"
                "- **R-003 [First Rule]**: duplicate title and missing R-002\n",
                encoding="utf-8",
            )
            rules, errs = validate_skill.parse_rules(rules_file)
            self.assertEqual(set(rules.keys()), {"R-001", "R-003"})
            self.assertTrue(any("duplicate rule title" in e for e in errs))
            self.assertTrue(any("R-002" in e for e in errs))

    def test_find_broken_links_catches_missing_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "exists.md").write_text("# Exists\n", encoding="utf-8")
            doc = root / "doc.md"
            doc.write_text(
                "Good: [ok](exists.md#section) and [ext](https://example.com)\n"
                "Bad: [broken](does-not-exist.md)\n",
                encoding="utf-8",
            )
            errs = validate_skill.find_broken_links(root, [doc, root / "exists.md"])
            self.assertEqual(len(errs), 1)
            self.assertIn("does-not-exist.md", errs[0])

    def test_case_insensitive_path_collision_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "AGENTS.md").write_text("Uppercase entrypoint\n", encoding="utf-8")
            (root / "agents.md").write_text("Lowercase protocol\n", encoding="utf-8")

            errors = validate_skill.find_case_insensitive_path_collisions(root)

            self.assertEqual(len(errors), 1)
            self.assertIn("AGENTS.md", errors[0])
            self.assertIn("agents.md", errors[0])


class TestCiGateScript(unittest.TestCase):
    GATE = REPO_ROOT / "scripts" / "ci-gate.sh"

    def test_ci_gate_script_is_executable(self) -> None:
        self.assertNotEqual(self.GATE.stat().st_mode & 0o111, 0)

    def _init_repo(self, root: Path) -> None:
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.email", "ci@example.org"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "CI"], cwd=root, check=True)

    def test_ci_gate_passes_on_clean_code_and_ignores_test_fixtures(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._init_repo(root)
            (root / "src").mkdir()
            (root / "tests").mkdir()
            (root / "src" / "math.ts").write_text(
                "export function add(a: number, b: number): number { return a + b; }\n",
                encoding="utf-8",
            )
            (root / "tests" / "math.test.ts").write_text(
                "const mockUser: any = { email: 'test@example.com' };\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            res = subprocess.run(["bash", str(self.GATE)], cwd=root, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_ci_gate_blocks_violations_in_repo_and_staged_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._init_repo(root)
            (root / "src").mkdir()
            marker = "TO" + "DO: implement"
            (root / "src" / "bad.ts").write_text(
                f"export function bad(x: any) {{ /* {marker} */ try {{ console.log(x); }} catch (e) {{}} }}\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True)

            res_repo = subprocess.run(["bash", str(self.GATE)], cwd=root, capture_output=True, text=True)
            self.assertEqual(res_repo.returncode, 1)
            self.assertIn("FAIL [R-001]", res_repo.stderr)
            self.assertIn("FAIL [R-034]", res_repo.stderr)
            self.assertIn("FAIL [R-046]", res_repo.stderr)
            self.assertIn("FAIL [R-142]", res_repo.stderr)

            res_staged = subprocess.run(
                ["bash", str(self.GATE), "--staged"], cwd=root, capture_output=True, text=True
            )
            self.assertEqual(res_staged.returncode, 1)
            self.assertIn("FAIL [R-001]", res_staged.stderr)

    def test_ci_gate_fails_closed_outside_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            res = subprocess.run(["bash", str(self.GATE)], cwd=tmpdir, capture_output=True, text=True)
            self.assertEqual(res.returncode, 2)


class TestReqLedgerScript(unittest.TestCase):
    SCRIPT = REPO_ROOT / "scripts" / "req-ledger.py"

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(self.SCRIPT), *args],
            capture_output=True,
            text=True,
        )

    def test_full_lifecycle_recitation_and_fail_closed_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger = str(Path(tmpdir) / ".devskill" / "requirements.json")

            res_init = self._run("init", ledger, "--title", "Webhook Hardening")
            self.assertEqual(res_init.returncode, 0, res_init.stderr)

            self.assertEqual(
                self._run(
                    "add",
                    ledger,
                    "--id",
                    "REQ-001",
                    "--category",
                    "api",
                    "--type",
                    "functional",
                    "--description",
                    "Verify HMAC-SHA256 signature on raw body",
                    "--criteria",
                    "Invalid signature returns 400",
                ).returncode,
                0,
            )
            self.assertEqual(
                self._run(
                    "add",
                    ledger,
                    "--id",
                    "REQ-002",
                    "--category",
                    "security",
                    "--type",
                    "negative",
                    "--protected",
                    "--description",
                    "MUST NOT log raw customer PII or webhook secrets",
                    "--criteria",
                    "Zero secret or email substrings in test logs",
                ).returncode,
                0,
            )
            self.assertEqual(
                self._run(
                    "add",
                    ledger,
                    "--id",
                    "REQ-003",
                    "--category",
                    "reliability",
                    "--type",
                    "edge_case",
                    "--description",
                    "Duplicate event.id delivery is idempotent",
                    "--criteria",
                    "Second POST returns 200 without duplicate ledger rows",
                ).returncode,
                0,
            )
            self.assertEqual(
                self._run(
                    "add",
                    ledger,
                    "--id",
                    "REQ-004",
                    "--category",
                    "ux",
                    "--type",
                    "non_functional",
                    "--description",
                    "Optional latency metric dashboard link",
                    "--criteria",
                    "Optional link renders cleanly",
                    "--optional",
                ).returncode,
                0,
            )

            # Gate rejects unfrozen ledger when --require-frozen is specified
            res_unfrozen = self._run("gate", ledger, "--require-frozen")
            self.assertEqual(res_unfrozen.returncode, 1)
            self.assertIn("NOT frozen", res_unfrozen.stderr)

            # Freeze specification
            res_freeze = self._run("freeze", ledger)
            self.assertEqual(res_freeze.returncode, 0, res_freeze.stderr)

            # Recitation pins negative constraints before next item
            res_recite = self._run("recite", ledger)
            self.assertEqual(res_recite.returncode, 0, res_recite.stderr)
            self.assertIn("[ACTIVE NEGATIVE CONSTRAINTS - NEVER VIOLATE]:", res_recite.stdout)
            self.assertLess(
                res_recite.stdout.index("REQ-002"),
                res_recite.stdout.index("[NEXT REQUIREMENT TO COMPLETE]:"),
            )

            # Audit-prompt emits SatisFix Objective-Aligned Deviation Elicitation and USER-PROTECTED marker
            res_audit = self._run("audit-prompt", ledger)
            self.assertEqual(res_audit.returncode, 0, res_audit.stderr)
            self.assertIn("SATISFIX DEVIATION CHECK", res_audit.stdout)
            self.assertIn("USER-PROTECTED", res_audit.stdout)

            # Verify all 3 required items (leave optional REQ-004 open)
            for rid in ("REQ-001", "REQ-002", "REQ-003"):
                res_v = self._run(
                    "verify",
                    ledger,
                    "--id",
                    rid,
                    "--files",
                    "src/webhook.py,tests/test_webhook.py",
                    "--command",
                    "pytest tests/test_webhook.py",
                    "--exit-code",
                    "0",
                    "--evidence",
                    f"{rid} verified with 3/3 assertions passing",
                )
                self.assertEqual(res_v.returncode, 0, res_v.stderr)

            # Gate passes once 100% required items have valid proof
            res_gate = self._run("gate", ledger, "--require-frozen")
            self.assertEqual(res_gate.returncode, 0, res_gate.stderr)
            self.assertIn("3/3 required verified", res_gate.stdout)

    def test_verify_rejects_nonzero_exit_code_and_blank_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger = str(Path(tmpdir) / "reqs.json")
            self._run("init", ledger, "--title", "Proof Enforcement")
            self._run(
                "add",
                ledger,
                "--id",
                "REQ-001",
                "--category",
                "core",
                "--type",
                "functional",
                "--description",
                "Reject invalid tokens",
                "--criteria",
                "401 returned",
            )
            self._run("freeze", ledger)

            res_bad_code = self._run(
                "verify",
                ledger,
                "--id",
                "REQ-001",
                "--command",
                "pytest",
                "--exit-code",
                "1",
                "--evidence",
                "1 failed",
            )
            self.assertEqual(res_bad_code.returncode, 1)
            self.assertIn("REFUSED", res_bad_code.stderr)

            res_blank_ev = self._run(
                "verify",
                ledger,
                "--id",
                "REQ-001",
                "--command",
                "pytest",
                "--exit-code",
                "0",
                "--evidence",
                "   ",
            )
            self.assertEqual(res_blank_ev.returncode, 1)
            self.assertIn("non-empty --evidence", res_blank_ev.stderr)

            # Gate must still fail closed because REQ-001 remains passes=false
            res_gate = self._run("gate", ledger, "--require-frozen")
            self.assertEqual(res_gate.returncode, 1)
            self.assertIn("[UNVERIFIED FUNCTIONAL] REQ-001", res_gate.stderr)

    def test_hash_mismatch_detection_and_audited_amendment(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger_path = Path(tmpdir) / "reqs.json"
            ledger = str(ledger_path)
            self._run("init", ledger, "--title", "Anti-Tamper Test")
            self._run(
                "add",
                ledger,
                "--id",
                "REQ-001",
                "--category",
                "auth",
                "--type",
                "functional",
                "--description",
                "Enforce tenant isolation on all queries",
                "--criteria",
                "Cross-tenant query returns 403",
            )
            self._run("freeze", ledger)

            # Adding without --amend --reason is refused while frozen
            res_unamended = self._run(
                "add",
                ledger,
                "--id",
                "REQ-002",
                "--category",
                "auth",
                "--type",
                "negative",
                "--description",
                "MUST NOT expose stack traces",
                "--criteria",
                "RFC 9457 error payload only",
            )
            self.assertEqual(res_unamended.returncode, 1)
            self.assertIn("FROZEN", res_unamended.stderr)

            # Authorized amendment succeeds and records audit trail
            res_amended = self._run(
                "add",
                ledger,
                "--id",
                "REQ-002",
                "--category",
                "auth",
                "--type",
                "negative",
                "--description",
                "MUST NOT expose stack traces",
                "--criteria",
                "RFC 9457 error payload only",
                "--amend",
                "--reason",
                "User requested strict RFC 9457 error scrubbing",
            )
            self.assertEqual(res_amended.returncode, 0, res_amended.stderr)
            payload = json.loads(ledger_path.read_text(encoding="utf-8"))
            self.assertEqual(len(payload["amendments"]), 1)
            self.assertEqual(payload["amendments"][0]["action"], "add:REQ-002")

            # Mutating description without updating the stored digest triggers a mismatch
            payload["requirements"][0]["description"] = "Weakened requirement"
            ledger_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

            res_tampered_gate = self._run("gate", ledger, "--require-frozen")
            self.assertEqual(res_tampered_gate.returncode, 1)
            self.assertIn("SPEC HASH MISMATCH", res_tampered_gate.stderr)

            res_tampered_verify = self._run(
                "verify",
                ledger,
                "--id",
                "REQ-001",
                "--command",
                "pytest",
                "--exit-code",
                "0",
                "--evidence",
                "passed",
            )
            self.assertEqual(res_tampered_verify.returncode, 1)
            self.assertIn("SPEC HASH MISMATCH", res_tampered_verify.stderr)


class TestRouteScript(unittest.TestCase):
    ROUTES = {
        "baseline": ["SKILL.md"],
        "stacks": [
            {"id": "typescript", "kind": "language", "guide": "languages/typescript.md", "files": ["tsconfig.json"]},
            {"id": "nextjs", "kind": "framework", "supersedes": ["react"],
             "guide": "frameworks/frontend/nextjs.md", "files": ["package.json", "*/package.json"], "contains": ['"next"']},
            {"id": "react", "kind": "framework",
             "guide": "frameworks/frontend/react.md", "files": ["package.json", "*/package.json"], "contains": ['"react"']},
            {"id": "fastapi", "kind": "framework",
             "guide": "frameworks/backend/fastapi.md", "files": ["requirements*.txt", "*/requirements*.txt"], "contains": ["fastapi"]},
        ],
        "topics": [
            {"id": "uploads", "keywords": ["upload", "object storage"], "guides": ["sections/backend/file-storage-uploads.md", "security.md"]},
            {"id": "forms", "keywords": ["form"], "guides": ["sections/frontend/forms-validation.md"]},
            {"id": "ci", "keywords": ["ci"], "guides": ["pipelines/github-actions.md"]},
        ],
    }

    def _project(self, tmp: str) -> Path:
        project = Path(tmp)
        (project / "web").mkdir()
        (project / "api").mkdir()
        (project / "web" / "package.json").write_text('{"dependencies": {"next": "1", "react": "1"}}', encoding="utf-8")
        (project / "api" / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
        (project / "tsconfig.json").write_text("{}", encoding="utf-8")
        ignored = project / "node_modules" / "pkg"
        ignored.mkdir(parents=True)
        (ignored / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
        return project

    def test_keywords_match_whole_words_plurals_and_phrases(self) -> None:
        ids = lambda task: [topic for topic, _, _ in route.match_topics(task, self.ROUTES)]
        self.assertEqual(ids("Handle avatar UPLOADS"), ["uploads"])
        self.assertEqual(ids("move files to object-storage"), ["uploads"])
        self.assertEqual(ids("reformat the platform"), [])
        self.assertEqual(ids("special pricing circuit"), [], "'ci' must not match inside other words")
        self.assertEqual(ids("set up CI"), ["ci"])

    def test_stack_detection_reads_manifests_and_skips_dependency_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = self._project(tmp)
            detected = {s["id"]: s["evidence"] for s in route.detect_stacks(project, self.ROUTES)}
            self.assertEqual(set(detected), {"typescript", "nextjs", "react", "fastapi"})
            self.assertEqual(detected["fastapi"], "api/requirements.txt mentions fastapi")
            self.assertEqual(route.detect_stacks(project / "missing", self.ROUTES), [])

    def test_selection_ranks_topic_first_and_filters_frameworks_by_surface(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = self._project(tmp)
            selected, overflow = route.select_guides("add avatar upload", project, self.ROUTES)
            paths = [item.path for item in selected]
            self.assertEqual(paths[0], "sections/backend/file-storage-uploads.md")
            self.assertIn("frameworks/backend/fastapi.md", paths)
            self.assertNotIn("frameworks/frontend/nextjs.md", paths, "off-surface frameworks are dropped")
            self.assertEqual(overflow, [])

            selected, _ = route.select_guides("build a settings form", project, self.ROUTES)
            paths = [item.path for item in selected]
            self.assertEqual(paths[:2], ["sections/frontend/forms-validation.md", "frameworks/frontend/nextjs.md"])
            self.assertNotIn("frameworks/frontend/react.md", paths, "react is superseded by nextjs")

            selected, overflow = route.select_guides("add avatar upload", project, self.ROUTES, max_guides=2)
            self.assertEqual(len(selected), 2)
            self.assertGreaterEqual(len(overflow), 1)

    def test_cli_exit_codes_and_json_shape(self) -> None:
        script = str(REPO_ROOT / "scripts" / "route.py")
        ok = subprocess.run(
            [sys.executable, script, "--no-detect", "--json", "add", "stripe", "subscription", "webhook"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        payload = json.loads(ok.stdout)
        self.assertEqual(payload["guides"][0]["path"], "sections/backend/payments-billing.md")
        self.assertTrue(all(isinstance(g["lines"], int) for g in payload["guides"]))
        self.assertEqual(payload["total_lines"], sum(g["lines"] for g in payload["guides"]))
        no_fit = subprocess.run(
            [sys.executable, script, "--no-detect", "write", "a", "haiku"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(no_fit.returncode, 1)
        self.assertIn("no-fit", no_fit.stdout)
        usage = subprocess.run([sys.executable, script], capture_output=True, text=True, check=False)
        self.assertEqual(usage.returncode, 2)

    def test_key_sections_finds_rule_pitfall_and_checklist_ranges(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "g.md").write_text(
                "# T\n\n## 1. Scope\nx\n\n## 2. Core Philosophy & Golden Rules\na\n### 2.1 Decision Table\nb\n\n"
                "## 3. Code\n```md\n## 6. Common Pitfalls inside a fence\n```\n\n"
                "## 6. Common Pitfalls & Anti-Patterns\nc\n\n## 7. Verification Checklist\nd\n",
                encoding="utf-8",
            )
            sections = route.key_sections("g.md", root)
            self.assertEqual(
                [(s["title"], s["start"], s["end"]) for s in sections],
                [
                    ("2. Core Philosophy & Golden Rules", 6, 10),
                    ("6. Common Pitfalls & Anti-Patterns", 16, 18),
                    ("7. Verification Checklist", 19, 20),
                ],
            )
            self.assertEqual(route.key_sections("missing.md", root), [])

    def test_validator_reports_missing_and_unreachable_guides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "sections").mkdir()
            (root / "SKILL.md").write_text("# s\n", encoding="utf-8")
            (root / "sections" / "orphan.md").write_text("# o\n", encoding="utf-8")
            (root / "scripts" / "routes.json").write_text(
                json.dumps({
                    "baseline": ["SKILL.md"],
                    "stacks": [],
                    "topics": [{"id": "x", "keywords": ["x"], "guides": ["sections/gone.md"]}],
                }),
                encoding="utf-8",
            )
            errors = validate_skill.validate_routes(root)
            self.assertEqual(len(errors), 2, errors)
            self.assertTrue(any("does not exist: sections/gone.md" in e for e in errors))
            self.assertTrue(any("unreachable" in e and "sections/orphan.md" in e for e in errors))


class TestCompoundSolutionScript(unittest.TestCase):
    FIELDS = {
        "keywords": "PgBouncer, postgresql, pgbouncer",
        "problem": "ERROR: prepared statement already exists",
        "root_cause": "Transaction pooling reassigns server connections.",
        "solution": "Disable named prepared statements on the pooled URL.",
        "prevention": "Integration test asserts the pooled URL flag.",
    }

    def test_slugify_is_filesystem_safe(self) -> None:
        self.assertEqual(compound_solution.slugify("../Etc/Passwd  & more!"), "etc-passwd-more")
        self.assertLessEqual(len(compound_solution.slugify("a" * 200)), 60)
        with self.assertRaises(compound_solution.SolutionError):
            compound_solution.slugify("///")

    def test_create_search_and_lint_roundtrip(self) -> None:
        import datetime

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "docs" / "solutions"
            path = compound_solution.create_solution(
                title="PgBouncer prepared statement mismatch",
                solutions_dir=directory,
                today=datetime.date(2001, 2, 3),
                **self.FIELDS,
            )
            self.assertEqual(path.name, "2001-02-03-pgbouncer-prepared-statement-mismatch.md")
            self.assertIn("**Keywords**: pgbouncer, postgresql\n", path.read_text(encoding="utf-8"))
            self.assertEqual(compound_solution.lint_solution(path), [])
            self.assertEqual(
                [m[1] for m in compound_solution.search_solutions(["PGBOUNCER", "pooling"], directory)],
                ["PgBouncer prepared statement mismatch"],
            )
            self.assertEqual(compound_solution.search_solutions(["absent-term"], directory), [])
            with self.assertRaises(compound_solution.SolutionError):
                compound_solution.create_solution(
                    title="PgBouncer prepared statement mismatch",
                    solutions_dir=directory,
                    today=datetime.date(2001, 2, 3),
                    **self.FIELDS,
                )

    def test_placeholders_and_incomplete_records_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            with self.assertRaises(compound_solution.SolutionError):
                compound_solution.create_solution(
                    title="Empty lesson",
                    solutions_dir=directory,
                    **{**self.FIELDS, "root_cause": "[Explain the technical root cause]"},
                )
            self.assertEqual(list(directory.glob("*.md")), [])
            broken = directory / "broken.md"
            broken.write_text(
                "# Solution: Broken\n\n> **Keywords**: x\n\n## 1. Problem Signature\nboom\n\n"
                "## 2. Root Cause\n[fill in]\n\n## 3. Verified Solution\nfix\n",
                encoding="utf-8",
            )
            self.assertEqual(
                compound_solution.lint_solution(broken),
                [f"{broken}: missing section '## 4. Anti-Recurrence Check'"],
            )
            broken.write_text(
                broken.read_text(encoding="utf-8") + "\n## 4. Anti-Recurrence Check\ntest\n",
                encoding="utf-8",
            )
            self.assertEqual(
                compound_solution.lint_solution(broken),
                [f"{broken}: section '## 2. Root Cause' contains only a placeholder"],
            )
            self.assertEqual(compound_solution.main(["--dir", str(directory), "check"]), 1)


class TestReadReceipt(unittest.TestCase):
    def _library(self, root: Path) -> None:
        for rel in read_receipt.CORE_FILES:
            (root / rel).write_text(f"# {rel}\n\nbody of {rel}\n", encoding="utf-8")
        (root / "guides").mkdir()
        (root / "guides" / "extra.md").write_text("# Extra\n", encoding="utf-8")

    def test_stamp_then_check_and_staleness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._library(root)
            self.assertEqual(len(read_receipt.check(root)), len(read_receipt.CORE_FILES) + 1)
            self.assertEqual(len(read_receipt.stamp(root)), len(read_receipt.CORE_FILES) + 1)
            self.assertEqual(read_receipt.check(root), [])
            self.assertEqual(read_receipt.stamp(root), [], "stamping is idempotent")
            last = (root / "RULES.md").read_text(encoding="utf-8").splitlines()[-1]
            self.assertRegex(last, r"^<!-- devskill:eof path=RULES.md read-check=[0-9a-f]{6} -->$")
            path = root / "guides" / "extra.md"
            body, _ = read_receipt.split_marker(path.read_text(encoding="utf-8"))
            path.write_text(body + "new rule\n" + path.read_text(encoding="utf-8").splitlines()[-1] + "\n", encoding="utf-8")
            self.assertTrue(any("stale" in e for e in read_receipt.check(root)))

    def test_verify_requires_every_file_with_correct_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._library(root)
            read_receipt.stamp(root)
            files = list(read_receipt.CORE_FILES) + ["guides/extra.md"]
            good = "\n".join(f"READ {rel} {read_receipt.expected_code(rel, root)}" for rel in files)
            self.assertEqual(read_receipt.verify(files, good, root), [])
            missing = "\n".join(good.splitlines()[1:])
            self.assertIn("START_HERE.md: NOT READ", read_receipt.verify(files, missing, root))
            wrong = good.replace(read_receipt.expected_code("RULES.md", root), "000000")
            self.assertTrue(any(e.startswith("RULES.md: read-check") for e in read_receipt.verify(files, wrong, root)))
            skipped = good.replace(
                f"READ guides/extra.md {read_receipt.expected_code('guides/extra.md', root)}",
                "SKIPPED guides/extra.md not a web project",
            )
            self.assertEqual(read_receipt.verify(files, skipped, root), [])
            core_skip = good.replace(
                f"READ SKILL.md {read_receipt.expected_code('SKILL.md', root)}", "SKIPPED SKILL.md too long"
            )
            self.assertIn("SKILL.md: core files cannot be skipped", read_receipt.verify(files, core_skip, root))
            self.assertTrue(read_receipt.verify(files, good + "\nnonsense line", root)[0].startswith("malformed"))

    def test_manifests_put_core_first_and_cover_the_library(self) -> None:
        self.assertEqual(read_receipt.manifest("core"), read_receipt.CORE_FILES)
        task = read_receipt.manifest("task", "add avatar upload to the profile page", None)
        self.assertEqual(task[: len(read_receipt.CORE_FILES)], read_receipt.CORE_FILES)
        self.assertIn("sections/backend/file-storage-uploads.md", task)
        self.assertEqual(len(task), len(set(task)))
        everything = read_receipt.manifest("all")
        self.assertEqual(sorted(everything), read_receipt.md_files())
        batched = [rel for group in read_receipt.batches(everything) for rel in group]
        self.assertEqual(batched, everything)

    def test_library_map_lists_every_file_and_router_is_uncapped(self) -> None:
        rendered = read_receipt.render_map(REPO_ROOT)
        for rel in read_receipt.md_files(REPO_ROOT):
            if rel != read_receipt.MAP_PATH:
                self.assertIn(f"[`{rel}`]({rel})", rendered)
        self.assertNotIn("top 10", rendered.lower())
        selected, overflow = route.select_guides("add avatar upload to the profile page", None, route.load_routes())
        self.assertEqual(overflow, [], "the default reading list is never cut to a budget")
        self.assertGreaterEqual(len(selected), 3)

    def test_repository_markers_are_current(self) -> None:
        self.assertEqual(read_receipt.check(REPO_ROOT), [])


class TestDoneGate(unittest.TestCase):
    def _project(self, root: Path, exit_code: int, max_blocks: int = 2) -> None:
        (root / ".devskill").mkdir()
        config = {
            "checks": [{"name": "tests", "command": [sys.executable, "-c", f"import sys; sys.exit({exit_code})"]}],
            "max_blocks": max_blocks,
        }
        (root / ".devskill" / "done.json").write_text(json.dumps(config), encoding="utf-8")

    def test_run_reports_pass_and_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self._project(Path(tmp), 0)
            self.assertEqual(done_gate.main(["run", "--project", tmp]), 0)
        with tempfile.TemporaryDirectory() as tmp:
            self._project(Path(tmp), 3)
            self.assertEqual(done_gate.main(["run", "--project", tmp]), 1)

    def test_hook_blocks_then_loop_guard_releases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._project(root, 1, max_blocks=2)
            self.assertEqual(done_gate.cmd_hook(root, "{}"), 2)
            self.assertEqual(done_gate.cmd_hook(root, '{"stop_hook_active": true}'), 2)
            self.assertEqual(done_gate.cmd_hook(root, '{"stop_hook_active": true}'), 0, "loop guard")
            self.assertEqual(done_gate.cmd_hook(root, "{}"), 2, "a fresh stop attempt resets the counter")

    def test_hook_allows_stop_only_with_a_valid_blocker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._project(root, 1, max_blocks=5)
            blocker = root / ".devskill" / "blocked.md"
            blocker.write_text("REASON: tired\nI want to stop\n", encoding="utf-8")
            self.assertEqual(done_gate.cmd_hook(root, "{}"), 2, "unknown reason is not accepted")
            blocker.write_text("REASON: missing-credentials\n", encoding="utf-8")
            self.assertEqual(done_gate.cmd_hook(root, "{}"), 2, "a reason needs evidence")
            blocker.write_text("REASON: missing-credentials\nNo Stripe test key; asked the user.\n", encoding="utf-8")
            self.assertEqual(done_gate.cmd_hook(root, "{}"), 0)

    def test_hook_without_config_never_traps_and_init_detects_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(done_gate.main(["hook", "--project", tmp]), 0)
            (root / "go.mod").write_text("module example.com/x\n", encoding="utf-8")
            self.assertEqual(done_gate.main(["init", "--project", tmp]), 0)
            config = json.loads((root / ".devskill" / "done.json").read_text(encoding="utf-8"))
            self.assertIn(["go", "test", "./..."], [c["command"] for c in config["checks"]])
            self.assertEqual(done_gate.main(["init", "--project", tmp]), 3, "init does not overwrite")


class TestDevSkillRepositoryIntegrity(unittest.TestCase):
    def test_repository_validates_with_zero_errors(self) -> None:
        errors = validate_skill.validate_repo(REPO_ROOT, write_index=False)
        self.assertEqual(errors, [], "Repository validation failed:\n" + "\n".join(errors))


if __name__ == "__main__":
    unittest.main()
