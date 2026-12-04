#!/usr/bin/env python3
"""read-receipt.py: Mandatory reading manifest and read-check receipts for DevSkill.

Agents have skimmed DevSkill: read the first screen of a guide, stopped at a tool's
line limit, or loaded only "the relevant sections" and missed the rule that mattered.
START_HERE.md makes full reading mandatory. This script makes that checkable:

  * Every Markdown file ends with a marker line:
        <!-- devskill:eof path=RULES.md read-check=3f9a1c -->
    The read-check code is derived from the file's content, so it changes whenever
    the file changes. An agent sees it only by reading to the last line.
  * `manifest` prints the files an agent must read in full, in order, per tier.
  * The agent records one receipt line per file it read to the end:
        READ RULES.md 3f9a1c
    or, for a routed guide it judged plainly irrelevant:
        SKIPPED frameworks/mobile/flutter.md project has no mobile app
  * `verify` checks the receipt against the manifest and fails on any missing,
    stale or wrong code.

Limits: a receipt proves the agent reached the end of each file, which catches
truncated and partial reads. It cannot prove the agent understood or applied the
text, and an agent that jumps straight to the last line can fake it.

Usage:
  python3 scripts/read-receipt.py manifest --tier core
  python3 scripts/read-receipt.py manifest --tier task --project ../app "add avatar upload"
  python3 scripts/read-receipt.py manifest --tier all            # whole library, in batches
  python3 scripts/read-receipt.py verify --tier task --project ../app "add avatar upload" receipt.txt
  python3 scripts/read-receipt.py map                            # print the library map
  python3 scripts/read-receipt.py stamp                          # maintainers: refresh map and markers
  python3 scripts/read-receipt.py check                          # CI: markers present and current

Exit codes: 0 ok, 1 verification or check failed, 2 usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

SKILL_ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".devskill", ".venv", "venv"}

# Tier 1: read in full before any task, every time, in this order.
CORE_FILES = [
    "START_HERE.md",
    "LIBRARY_MAP.md",
    "FIELD_MANUAL.md",
    "SKILL.md",
    "AGENT_PROTOCOLS.md",
    "MISTAKES.md",
    "RULES.md",
    "security.md",
    "DEFINITION_OF_DONE.md",
]

MAP_PATH = "LIBRARY_MAP.md"

# Sweep question per area: the agent asks it of every task, so no area is out of view.
AREA_SWEEP = {
    ".": "Rules, security, decisions, architecture, delivery and the agent operating code. Always in play.",
    "_coordination": "Governance status of this library. Relevant when changing DevSkill.",
    "agents": "Does an AI agent plan, delegate, review, run tools, hold secrets or loop on this task? These govern how you work, not only what you build.",
    "frameworks": "Which framework does the project already use? Its guide overrides generic advice.",
    "frameworks/backend": "Server frameworks: routing, validation, ORM, background work, deployment shape.",
    "frameworks/desktop": "Desktop shells: process isolation, IPC trust, auto-update, signing.",
    "frameworks/erp": "ERP platforms: module structure, access rules, upgrades.",
    "frameworks/frontend": "Web UI frameworks: rendering mode, data loading, state, forms, hydration.",
    "frameworks/mobile": "Mobile apps: lifecycle, offline, permissions, store release.",
    "frameworks/tui": "Terminal UIs: input handling, redraw, accessibility in the terminal.",
    "languages": "Which languages does the change touch? Each has its own traps (types, errors, concurrency, packaging).",
    "pipelines": "Does the change affect build, test, scan, release or deploy automation?",
    "scaffolding": "Is something new being created (service, repo, config)? Start from these templates.",
    "scaffolding/configs": "Ready-made tool configs: lint, types, hooks, editor, agent settings.",
    "scaffolding/templates": "Ready-made project and instruction templates.",
    "sections": "Domain deep dives. Ask the question for each subfolder below.",
    "sections/ai-ml": "Does the change call a model, build prompts, retrieve documents or evaluate outputs?",
    "sections/architecture-foundations": "Does it change module boundaries, coupling, distribution or long-term design?",
    "sections/backend": "Does it add or change an API, upload, job, cache, realtime channel or auth flow?",
    "sections/data-engineering": "Does it move, transform or report on data in bulk?",
    "sections/database": "Does it touch queries, schemas, indexes, transactions, migrations or pooling?",
    "sections/devops-infrastructure": "Does it change how the system is built, hosted, configured, scaled or observed?",
    "sections/erp-enterprise": "Does it touch accounting, inventory, HR or other enterprise records?",
    "sections/frontend": "Does a user see or interact with it: UI, accessibility, performance, forms, state?",
    "sections/mobile": "Does it run on a phone: offline sync, push, permissions, battery?",
    "sections/security": "Does it cross a trust boundary? (Almost every change does.)",
    "sections/systems-kernel": "Does it touch low-level code: memory, concurrency primitives, OS interfaces?",
    "sections/testing-qa": "How will this be proven? Unit, integration, end-to-end, load, contract.",
    "workflows": "Which process applies: review, debugging, incident, refactor, spec, handoff, release?",
    "workflows/scripts": "Helper scripts used by the workflows.",
}

TITLE_RE = re.compile(r"^#\s+(.*)$")


def doc_title(rel: str, root: Path = SKILL_ROOT) -> str:
    """Return a clean one-line title for a Markdown file."""
    in_fence = False
    for line in (root / rel).read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        match = None if in_fence else TITLE_RE.match(line)
        if match:
            title = re.sub(r"\s*\(`[^`]*`\)\s*$", "", match.group(1))
            title = re.sub(r"^[^\w`\[(]+", "", title).replace("`", "").strip()
            return title or rel
    return rel


def render_map(root: Path = SKILL_ROOT) -> str:
    """Render LIBRARY_MAP.md: every file in the library, grouped by folder, with its sweep question."""
    groups: dict[str, list[str]] = {}
    for rel in md_files(root):
        if rel == MAP_PATH:
            continue
        folder = rel.rsplit("/", 1)[0] if "/" in rel else "."
        groups.setdefault(folder, []).append(rel)
    out = [
        "# Library Map: Everything DevSkill Covers (`LIBRARY_MAP.md`)",
        "",
        "> **Core tier: read in full before every task** ([`START_HERE.md`](START_HERE.md)).",
        "> Generated by `python3 scripts/read-receipt.py map`; do not edit by hand.",
        "",
        "DevSkill is a reality check across the whole of software work, not a short list of",
        "favorite tips. This map shows all of it, so no area falls outside your view. For every",
        "task, walk every area below and answer its sweep question. Each \"yes\" adds that area's",
        "guides to your required reading, in full, on top of what the router suggested. Record",
        "the sweep in your plan (`START_HERE.md` Part III, phase 2).",
        "",
        f"{sum(len(v) for v in groups.values()) + 1} files in {len(groups)} areas.",
        "",
    ]
    for folder in sorted(groups, key=lambda f: (f != ".", f)):
        heading = "Root (core and cross-cutting)" if folder == "." else f"`{folder}/`"
        out += [f"## {heading}", ""]
        question = AREA_SWEEP.get(folder) or AREA_SWEEP.get(folder.split("/")[0], "")
        if question:
            out += [f"**Sweep:** {question}", ""]
        for rel in groups[folder]:
            link = rel if folder == "." else rel
            out.append(f"- [`{rel}`]({link}): {doc_title(rel, root)}")
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def manages_map(root: Path) -> bool:
    """True for a DevSkill checkout (scripts/ and LIBRARY_MAP.md present), false for bare test trees."""
    return (root / "scripts").is_dir() and (root / MAP_PATH).is_file()


def write_map(root: Path = SKILL_ROOT) -> bool:
    """Write LIBRARY_MAP.md if its body differs. Returns True when the file changed."""
    path = root / MAP_PATH
    body = render_map(root)
    if path.is_file() and split_marker(path.read_text(encoding="utf-8"))[0] == body:
        return False
    path.write_text(body, encoding="utf-8")
    return True


# Upper bound on lines per batch in `--tier all`, so each batch fits one fresh context.
BATCH_LINES = 4000

MARKER_RE = re.compile(
    r"^<!-- devskill:eof path=(?P<path>\S+) read-check=(?P<code>[0-9a-f]{6}) -->$"
)
RECEIPT_RE = re.compile(r"^\s*(?P<verb>READ|SKIPPED)\s+(?P<path>\S+)(?:\s+(?P<rest>.*?))?\s*$")


def md_files(root: Path = SKILL_ROOT) -> list[str]:
    """Return every Markdown file in the library as sorted POSIX paths relative to root."""
    found = []
    for path in root.rglob("*.md"):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        found.append(rel.as_posix())
    return sorted(found)


def split_marker(text: str) -> tuple[str, re.Match[str] | None]:
    """Split file text into (body, marker match). The body excludes the marker line."""
    stripped = text.rstrip("\n")
    head, _, last = stripped.rpartition("\n")
    match = MARKER_RE.match(last.strip())
    if match:
        return head.rstrip("\n") + "\n", match
    return stripped + "\n", None


def read_check(body: str) -> str:
    """Return the six-hex read-check code for a file body (content without the marker)."""
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:6]


def marker_line(rel: str, body: str) -> str:
    return f"<!-- devskill:eof path={rel} read-check={read_check(body)} -->"


def expected_code(rel: str, root: Path = SKILL_ROOT) -> str | None:
    path = root / rel
    if not path.is_file():
        return None
    body, _ = split_marker(path.read_text(encoding="utf-8"))
    return read_check(body)


def stamp(root: Path = SKILL_ROOT) -> list[str]:
    """Regenerate the library map, then add or refresh every end-of-file marker. Returns changed paths."""
    changed = []
    if manages_map(root):
        write_map(root)
    for rel in md_files(root):
        path = root / rel
        text = path.read_text(encoding="utf-8")
        body, _ = split_marker(text)
        updated = body + "\n" + marker_line(rel, body) + "\n"
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            changed.append(rel)
    return changed


def check(root: Path = SKILL_ROOT) -> list[str]:
    """Return one error per Markdown file whose marker is missing, misplaced or stale."""
    errors = []
    map_path = root / MAP_PATH
    if manages_map(root) and split_marker(map_path.read_text(encoding="utf-8"))[0] != render_map(root):
        errors.append(f"{MAP_PATH}: out of date (run read-receipt.py stamp)")
    for rel in md_files(root):
        text = (root / rel).read_text(encoding="utf-8")
        body, match = split_marker(text)
        if match is None:
            errors.append(f"{rel}: missing devskill:eof marker on the last line (run read-receipt.py stamp)")
        elif match.group("path") != rel:
            errors.append(f"{rel}: eof marker names {match.group('path')} (run read-receipt.py stamp)")
        elif match.group("code") != read_check(body):
            errors.append(f"{rel}: eof read-check is stale (run read-receipt.py stamp)")
    return errors


def line_count(rel: str, root: Path = SKILL_ROOT) -> int:
    path = root / rel
    return len(path.read_text(encoding="utf-8").splitlines()) if path.is_file() else 0


def _load_route() -> ModuleType:
    spec = importlib.util.spec_from_file_location("devskill_route", SKILL_ROOT / "scripts" / "route.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load scripts/route.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["devskill_route"] = module
    spec.loader.exec_module(module)
    return module


def task_files(task: str, project: Path | None) -> list[str]:
    """Return every guide the router matches for the task: selected and overflow alike."""
    route = _load_route()
    selected, overflow = route.select_guides(task, project, route.load_routes())
    ordered = [item.path for item in selected + overflow]
    return [path for path in dict.fromkeys(ordered) if path not in CORE_FILES]


def manifest(tier: str, task: str = "", project: Path | None = None) -> list[str]:
    """Return the ordered list of files the agent must read for the tier."""
    if tier == "core":
        return list(CORE_FILES)
    if tier == "task":
        return list(CORE_FILES) + task_files(task, project)
    if tier == "all":
        rest = [rel for rel in md_files() if rel not in CORE_FILES]
        return list(CORE_FILES) + rest
    raise ValueError(f"unknown tier: {tier}")


def batches(files: list[str], limit: int = BATCH_LINES) -> list[list[str]]:
    """Group files into batches of at most `limit` lines (a longer file gets its own batch)."""
    groups: list[list[str]] = []
    current: list[str] = []
    size = 0
    for rel in files:
        lines = line_count(rel)
        if current and size + lines > limit:
            groups.append(current)
            current, size = [], 0
        current.append(rel)
        size += lines
    if current:
        groups.append(current)
    return groups


def render_manifest(tier: str, files: list[str]) -> str:
    total = sum(line_count(rel) for rel in files)
    out = [
        f"DevSkill mandatory reading, tier '{tier}': {len(files)} files, {total} lines.",
        "Read every file to its last line. The last line holds its read-check code.",
        "Record one line per file in your receipt: READ <path> <code>",
        "If a read stops early (tool line limit, truncation), continue from where it stopped.",
        "",
    ]
    if tier == "all":
        for number, group in enumerate(batches(files), start=1):
            lines = sum(line_count(rel) for rel in group)
            out.append(f"Batch {number} ({len(group)} files, {lines} lines):")
            out += [f"  {rel}  ({line_count(rel)} lines)" for rel in group]
            out.append("")
        out.append("Read batches in order, or give each batch to a fresh subagent that returns its")
        out.append("receipt lines and notes; merge the receipts and run `verify --tier all`.")
    else:
        for number, rel in enumerate(files, start=1):
            label = "core" if rel in CORE_FILES else "task"
            out.append(f"  {number:>2}. [{label}] {rel}  ({line_count(rel)} lines)")
        if tier == "task":
            out += [
                "",
                "A routed [task] guide that is plainly irrelevant may be skipped only with a line:",
                "SKIPPED <path> <reason>. Core files cannot be skipped.",
            ]
    return "\n".join(out)


def parse_receipt(text: str) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """Return (read codes by path, skip reasons by path, malformed lines)."""
    read: dict[str, str] = {}
    skipped: dict[str, str] = {}
    bad: list[str] = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        match = RECEIPT_RE.match(raw)
        if not match:
            bad.append(raw.strip())
            continue
        path, rest = match.group("path"), (match.group("rest") or "").strip()
        if match.group("verb") == "READ":
            read[path] = rest.split()[0] if rest else ""
        else:
            skipped[path] = rest
    return read, skipped, bad


def verify(files: list[str], receipt_text: str, root: Path = SKILL_ROOT) -> list[str]:
    """Return one error per required file that the receipt does not prove was read in full."""
    read, skipped, bad = parse_receipt(receipt_text)
    errors = [f"malformed receipt line: {line}" for line in bad]
    for rel in files:
        want = expected_code(rel, root)
        if want is None:
            errors.append(f"{rel}: file missing from this checkout")
        elif rel in read:
            if read[rel] != want:
                errors.append(f"{rel}: read-check {read[rel] or '(none)'} is wrong; read the file to its last line")
        elif rel in skipped:
            if rel in CORE_FILES:
                errors.append(f"{rel}: core files cannot be skipped")
            elif not skipped[rel]:
                errors.append(f"{rel}: SKIPPED needs a reason")
        else:
            errors.append(f"{rel}: NOT READ")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DevSkill mandatory reading manifest and receipts.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("manifest", "verify"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--tier", choices=["core", "task", "all"], default="task")
        cmd.add_argument("--project", type=Path, default=None, help="Target project for stack detection")
        cmd.add_argument("--task", default="", help="Task description (tier task)")
        if name == "verify":
            cmd.add_argument("receipt", type=Path, help="Receipt file, or - for stdin")
        else:
            cmd.add_argument("words", nargs="*", help="Task description (alternative to --task)")
    sub.add_parser("stamp")
    sub.add_parser("map")
    sub.add_parser("check")
    args = parser.parse_args(argv)

    if args.command == "map":
        print(render_map(), end="")
        return 0
    if args.command == "stamp":
        changed = stamp()
        print(f"stamped {len(changed)} file(s)")
        return 0
    if args.command == "check":
        errors = check()
        for error in errors:
            print(error, file=sys.stderr)
        print("read-check markers: " + ("FAIL" if errors else f"OK ({len(md_files())} files)"))
        return 1 if errors else 0

    task = args.task or " ".join(getattr(args, "words", []) or []).strip()
    if args.tier == "task" and not task:
        print("error: tier 'task' needs a task description", file=sys.stderr)
        return 2
    files = manifest(args.tier, task, args.project)
    if args.command == "manifest":
        print(render_manifest(args.tier, files))
        return 0
    text = sys.stdin.read() if str(args.receipt) == "-" else args.receipt.read_text(encoding="utf-8")
    errors = verify(files, text)
    for error in errors:
        print(error)
    done = len(files) - sum(1 for e in errors if not e.startswith("malformed"))
    print(f"receipt: {done}/{len(files)} required files proven read" + (" — FAIL" if errors else " — OK"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
