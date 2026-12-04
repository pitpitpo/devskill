# AGENTS.md — Universal Repository Instructions for AI Coding Agents

> **Standard**: Open `AGENTS.md` Specification (Linux Foundation Agentic AI Foundation / AAIF)  
> **Applies To**: Claude Code, OpenAI Codex, Cursor, GitHub Copilot, Gemini CLI, and all autonomous coding agents operating in this repository or consuming `devskill`.  
> **Skill Entrypoint**: [SKILL.md](SKILL.md) | **URL-Only Bootstrap**: [BOOTSTRAP.md](BOOTSTRAP.md) | **Detailed Agent Protocols**: [AGENT_PROTOCOLS.md](AGENT_PROTOCOLS.md)

> **🛑 Mandatory first read: [START_HERE.md](START_HERE.md).** Every agent reads the core tier and every routed guide in full, to each file's `devskill:eof` marker, and reports a reading receipt. Partial reads count as not read.

> **⚡ Given Only a URL to This Skill?** Follow [BOOTSTRAP.md](BOOTSTRAP.md) first: use a unique temporary directory for a shallow clone (if shell/git is available) or resolve `<RAW_BASE>/` via HTTP, then follow the mandatory read order below (never commit DevSkill files into the user's project).

---

## 1. Mandatory Read Order

Reading is complete or it does not count. See [START_HERE.md](START_HERE.md) for the full protocol.

1. **Read the core tier in full**: [START_HERE.md](START_HERE.md), [LIBRARY_MAP.md](LIBRARY_MAP.md), [FIELD_MANUAL.md](FIELD_MANUAL.md), [SKILL.md](SKILL.md), [AGENT_PROTOCOLS.md](AGENT_PROTOCOLS.md), [MISTAKES.md](MISTAKES.md), [RULES.md](RULES.md), [security.md](security.md), [DEFINITION_OF_DONE.md](DEFINITION_OF_DONE.md). `python3 scripts/read-receipt.py manifest --tier core` prints the list.
2. **Classify the task** with the routing procedure in `SKILL.md`. Run `python3 scripts/read-receipt.py manifest --tier task --project <target> "<task>"`; read every listed guide and the whole [ROUTING.md](ROUTING.md) reading list of the archetype you pick, each in full.
3. **Whole library on request**: when the user asks you to read all of DevSkill, or you are changing DevSkill itself, read every file (`manifest --tier all`, in batches; subagents allowed if each returns receipt lines).
4. **Verify the receipt** with `python3 scripts/read-receipt.py verify ...` and include it in your reports.
5. **Apply supporting protocols when their subjects apply** (and read them in full): [agents/zero-missed-requirements.md](agents/zero-missed-requirements.md) and `scripts/req-ledger.py` for complex tasks; [agents/software-factory.md](agents/software-factory.md) or [agents/agentic-sdlc-harness-architecture.md](agents/agentic-sdlc-harness-architecture.md) for factory/harness work; [agents/unified-agent-stacks.md](agents/unified-agent-stacks.md), [agents/code-forensics-interrogation.md](agents/code-forensics-interrogation.md), or [AGENT_PROTOCOLS.md](AGENT_PROTOCOLS.md) when their subjects apply. The ledger tracks identified requirements and attestations; it cannot guarantee completeness or independently verify evidence.

---

## 2. Non-Negotiable Engineering Invariants

- **Evergreen Guidance — Verify Versions Dynamically**: DevSkill teaches timeless architecture and modern idioms, not frozen release pins. Any version numbers in domain examples are illustrative capability references only; always read the target repo's manifests/lockfiles first and verify current official stable/LTS releases before scaffolding or upgrading (R-281, R-282).
- **Zero Placeholders & Zero Mock Data in Production**: Never ship `TODO`/`FIXME`/`TBD` stubs (R-001) or hardcoded mock records in production paths (R-002).
- **Direct Execution Proof**: Never claim tests, builds, or linters passed without executing them and verifying Exit Code `0` (R-004, R-181, R-202).
- **Red-Green TDD on Bug Fixes**: Reproduce defects with a failing test before modifying production code (R-005, R-183).
- **Strict Static Typing & Boundary Validation**: Ban `any` / `@ts-ignore` / `# type: ignore` (R-034). Validate every external boundary with strict runtime schemas (R-060).
- **Security by Default**: Parameterized queries only (R-061), tenant-scoped AuthZ / zero IDOR (R-063), zero secrets in git (R-064), fail-closed error handling (R-232), and least-agency tool permissions (R-228).
- **Surgical Diffs**: Modify only lines required for the task (R-015, R-182). Never weaken or delete tests to force green (R-011, R-096).
- **Software Factory & Zero-Missed-Requirements Discipline**: For complex tasks (≥ 4 requirements), freeze requirements in JSON (`req-ledger.py freeze`), recite constraints at milestones, audit from fresh context, and pass `req-ledger.py gate --require-frozen` (R-261–R-266). For automated production pipelines, enforce isolated sandboxes, independent Holdout Scenarios + Digital Twin Universes, SBOM/SLSA/Cosign provenance, and GitOps progressive rollback (R-278–R-280).

---

## 3. Repository Commands & Quality Gates

| Task | Command |
|---|---|
| **Validate DevSkill Integrity & Index Parity** | `python3 scripts/validate-skill.py` |
| **Regenerate `index.json` Deterministically** | `python3 scripts/validate-skill.py --write-index` |
| **Run DevSkill Script Unit Tests** | `python3 -m unittest discover -s scripts -p "test_*.py" -v` |
| **Run CI Quality Gate Scan (Repo)** | `./scripts/ci-gate.sh` |
| **Run CI Quality Gate Scan (Staged)** | `./scripts/ci-gate.sh --staged` |
| **Select Guides for a Task** | `python3 scripts/route.py --project <target> "<task>"` |
| **Print Mandatory Reading List** | `python3 scripts/read-receipt.py manifest --tier core\|task\|all [--project <target>] "<task>"` |
| **Verify a Reading Receipt** | `python3 scripts/read-receipt.py verify --tier task --project <target> --task "<task>" receipt.txt` |
| **Propose / Run the Done Gate** | `python3 scripts/done-gate.py init --project <target>` (review `.devskill/done.json`) / `python3 scripts/done-gate.py run --project <target>` |
| **Block Stopping Until Done (Claude Code Stop hook)** | `python3 "$DEVSKILL_DIR/scripts/done-gate.py" hook` (see [START_HERE.md](START_HERE.md) Part V §4) |
| **Refresh / Check Read-Check Markers** | `python3 scripts/read-receipt.py stamp` / `python3 scripts/read-receipt.py check` |
| **File / Search / Lint Solution Records** | `python3 scripts/compound-solution.py new\|search\|check` |
| **Recite Open Requirements & Negative Rules** | `python3 scripts/req-ledger.py recite .devskill/requirements.json` |
| **Emit SatisFix Deviation & Fresh Audit Prompt** | `python3 scripts/req-ledger.py audit-prompt .devskill/requirements.json` |
| **Enforce Fail-Closed Requirement Ship Gate** | `python3 scripts/req-ledger.py gate .devskill/requirements.json --require-frozen` |
| **Watch a GitHub PR (Event-Driven)** | `python3 scripts/pr-wait.py <pr-num> --until ready` |

---

## 4. Ship Gate Threshold

Every completed task MUST satisfy the Dual-Threshold Ship Gate in [DEFINITION_OF_DONE.md](DEFINITION_OF_DONE.md):
- **Total Score ≥ 95 / 100** AND **Every individual category ≥ 9.0 / 10 relative**.
- All verification commands executed cleanly with **Exit Code 0**.

<!-- devskill:eof path=AGENTS.md read-check=0416b2 -->
