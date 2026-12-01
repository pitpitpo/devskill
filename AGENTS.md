# AGENTS.md — Universal Repository Instructions for AI Coding Agents

> **Standard**: Open `AGENTS.md` Specification (Linux Foundation Agentic AI Foundation / AAIF)  
> **Applies To**: Claude Code, OpenAI Codex, Cursor, GitHub Copilot, Gemini CLI, and all autonomous coding agents operating in this repository or consuming `devskill`.  
> **Skill Entrypoint**: [SKILL.md](SKILL.md) | **URL-Only Bootstrap**: [BOOTSTRAP.md](BOOTSTRAP.md) | **Detailed Agent Protocols**: [AGENT_PROTOCOLS.md](AGENT_PROTOCOLS.md)

> **⚡ Given Only a URL to This Skill?** Follow [BOOTSTRAP.md](BOOTSTRAP.md) first: use a unique temporary directory for a shallow clone (if shell/git is available) or resolve `<RAW_BASE>/` via HTTP, then follow the progressive-disclosure read order below (load only the guides relevant to the task; never commit DevSkill files into the user's project).

---

## 1. Progressive Disclosure Read Order

Load ONLY the files needed for your task archetype — do not dump the entire repository into context:

1. **Classify the task** using [ROUTING.md](ROUTING.md) (34 task archetypes → exact 3–5 file reading list + required verification commands).
2. **Enforce non-negotiable invariants** from [RULES.md](RULES.md) (R-001 through R-282) and [security.md](security.md) (OWASP Top 10, OWASP Agentic ASI01–ASI10, NIST SP 800-63B, NIST PQC).
3. **Locate domain guides fast** via [index.json](index.json) (machine-readable catalog with tags, archetypes, and exact paths).
4. **Reduce requirement-omission risk** using [agents/zero-missed-requirements.md](agents/zero-missed-requirements.md), [agents/software-factory.md](agents/software-factory.md), [agents/agentic-sdlc-harness-architecture.md](agents/agentic-sdlc-harness-architecture.md), and `scripts/req-ledger.py` for complex tasks. The ledger tracks identified requirements and attestations; it cannot guarantee completeness or independently verify evidence.
5. **Apply unified agent stack discipline** from [agents/unified-agent-stacks.md](agents/unified-agent-stacks.md) (`pstack`, `tstack`, `gstack`, `kstack`, `superpowers`, `compound-engineering`), [agents/code-forensics-interrogation.md](agents/code-forensics-interrogation.md), and [AGENT_PROTOCOLS.md](AGENT_PROTOCOLS.md) (Always/Ask/Never boundaries, 3-strike escalation).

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
| **Recite Open Requirements & Negative Rules** | `python3 scripts/req-ledger.py recite .devskill/requirements.json` |
| **Emit SatisFix Deviation & Fresh Audit Prompt** | `python3 scripts/req-ledger.py audit-prompt .devskill/requirements.json` |
| **Enforce Fail-Closed Requirement Ship Gate** | `python3 scripts/req-ledger.py gate .devskill/requirements.json --require-frozen` |
| **Watch a GitHub PR (Event-Driven)** | `python3 scripts/pr-wait.py <pr-num> --until ready` |

---

## 4. Ship Gate Threshold

Every completed task MUST satisfy the Dual-Threshold Ship Gate in [DEFINITION_OF_DONE.md](DEFINITION_OF_DONE.md):
- **Total Score ≥ 95 / 100** AND **Every individual category ≥ 9.0 / 10 relative**.
- All verification commands executed cleanly with **Exit Code 0**.
