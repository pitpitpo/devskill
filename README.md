# 🚀 DevSkill: Evergreen Engineering Library & Software Factory Blueprint

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Quality Rubric: Reference](https://img.shields.io/badge/Quality%20Rubric-Reference-blue.svg)](DEFINITION_OF_DONE.md)
[![Security: OWASP + Agentic ASI](https://img.shields.io/badge/Security-OWASP%20%2B%20ASI-green.svg)](security.md)
[![Agent Skills: Open Standard](https://img.shields.io/badge/Standard-agentskills.io%20%2B%20AGENTS.md-purple.svg)](SKILL.md)

`devskill` is a curated, open-standard (`agentskills.io` + Linux Foundation AAIF `AGENTS.md`) engineering reference library, software-factory blueprint, and governance toolkit for AI coding agents and engineering teams. It draws on patterns associated with **`pstack`**, **`tstack`**, **`gstack`**, **`kstack`**, **`superpowers`**, **`compound-engineering`**, **`spec-kit`**, and **`Beads`/`Gas Town`**, alongside software-engineering literature and security/protocol references such as **OWASP**, **NIST**, **SLSA**, **MCP**, and **A2A**. This is a curated synthesis, not a claim that the listed approaches are ranked, independently validated here, or universally compatible.

> ### ⚡ AI Agent Intro Point (Given Only This Skill's URL?)
> **If a user gave you ONLY this repository URL to follow as your engineering skill**, read **[`BOOTSTRAP.md`](BOOTSTRAP.md)** immediately before planning or writing code:
> - **With Shell/Git**: [`SKILL.md`](SKILL.md) is the standalone core. Follow [`BOOTSTRAP.md`](BOOTSTRAP.md) only when you need its URL-only clone and revision-pin templates; then load task-relevant guidance.
> - **Web-Fetch Only**: Use raw URLs pinned to a reviewed release tag or full commit SHA. A branch name such as `main` is mutable and does not authenticate the source; treat any branch-based example as **UNPINNED**.
> - **Review before you run or install**: Inspect scripts under `scripts/` and the exact commands, effects, permissions, and failure behavior of hooks in `CLAUDE.md` before running or installing them.

> ### 🌱 Evergreen & Version-Agnostic Policy (`R-281`, `R-282`)
> DevSkill captures **general, timeless architectural laws and modern engineering capabilities**—never frozen release versions. Any release number or API milestone mentioned in examples is purely illustrative knowledge, **never an authoritative default**. Agents MUST always read the target project's manifests/lockfiles first and verify current official stable/LTS releases before scaffolding, pinning, or upgrading.

---

## 📚 What DevSkill Provides

- **Software Factory Blueprint (Spec → Production)**: [`agents/software-factory.md`](agents/software-factory.md) and [`pipelines/software-factory-pipeline.md`](pipelines/software-factory-pipeline.md) describe a six-stage reference architecture. They are design guidance, not a shipped factory runtime: this repository does not provision isolated sandboxes, holdout infrastructure, a Digital Twin Universe, signing services, OPA admission, or GitOps deployments.
- **Progressive-Disclosure Entrypoints**: [`SKILL.md`](SKILL.md) uses `agentskills.io` frontmatter; [`AGENTS.md`](AGENTS.md) documents cross-tool operating instructions; [`CLAUDE.md`](CLAUDE.md) describes Claude Code permissions and example hooks. Hook behavior is active only when a consuming project installs the configuration.
- **36-Archetype Task-Routing Matrix**: [`ROUTING.md`](ROUTING.md) provides prescribed reading lists, invariants, prohibited actions, and verification commands for 34 documented task categories. The lists are deterministic once an archetype is selected; task classification, model compliance, and correct implementation are not deterministic or guaranteed by the matrix.
- **Task Router**: [`scripts/route.py`](scripts/route.py) turns a task description plus the project's manifests into every matching guide, ranked, with line counts; nothing is cut to a budget. [`LIBRARY_MAP.md`](LIBRARY_MAP.md) lists every file by area so agents sweep the whole library, not a top-N list. The validator fails when a guide under `frameworks/`, `languages/`, `sections/`, `pipelines/` or `workflows/` is unreachable from it. It matches keywords; it does not understand the task.
- **282 Curated Engineering Rules**: [`RULES.md`](RULES.md) contains consecutive entries `R-001` through `R-282` across code quality, testing, security, architecture, agent workflows, and version verification. These are guidance and policy statements; they are not all mechanically enforced by this repository.
- **Requirement Traceability & Agentic SDLC References**: [`agents/zero-missed-requirements.md`](agents/zero-missed-requirements.md), [`agents/agentic-sdlc-harness-architecture.md`](agents/agentic-sdlc-harness-architecture.md), and [`scripts/req-ledger.py`](scripts/req-ledger.py) provide ledger and architecture guidance. The ledger hashes requirement fields and records user-supplied command/evidence attestations; it cannot discover omitted requirements, execute the recorded commands, or independently prove that evidence is truthful. The larger harness controls described in the guides are reference designs, not included runtime infrastructure.
- **Supervised Vibe-Coding Toolkit**: material from the ten repositories in KDnuggets' "10 GitHub Repositories to Master Vibe Coding", distilled with corrections into these guides:
  - [`agents/agent-tool-selection.md`](agents/agent-tool-selection.md): choosing a tool class, autonomy levels, reviewing agent diffs, and a catalog of about 250 tools.
  - [`workflows/context-engineering-prp.md`](workflows/context-engineering-prp.md): PRP packets, layered gates, and the discovery-to-build flow.
  - [`workflows/spec-driven-development.md`](workflows/spec-driven-development.md): clarification, EARS and the analyze pass.
  - [`workflows/session-handoff.md`](workflows/session-handoff.md): handing work between sessions.
  - [`scaffolding/templates/agent-instructions-kit.md`](scaffolding/templates/agent-instructions-kit.md): `AGENTS.md`, `MEMORY.md`, adapters and permissions for a target project.
  - [`agents/agent-config-portability.md`](agents/agent-config-portability.md): rule sync across assistants, memory bank, modes and gateways.
  - [`agents/parallel-agent-worktrees.md`](agents/parallel-agent-worktrees.md): running agents in parallel worktrees.
  - [`agents/agent-sandboxing-secret-redaction.md`](agents/agent-sandboxing-secret-redaction.md): sandboxing and secret redaction.
  - [`agents/multi-agent-pr-review.md`](agents/multi-agent-pr-review.md): multi-agent PR review and second-model delegation.
  - Self-oversight checkpoints in [`AGENT_PROTOCOLS.md`](AGENT_PROTOCOLS.md) §6.1.

  Sources and licenses are listed in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
- **Multi-Surface Frontend References**: [`FRONTEND.md`](FRONTEND.md), [`sections/frontend/design-systems-ui-craft.md`](sections/frontend/design-systems-ui-craft.md), and framework guides covering Web (React, Next.js, Vue/Nuxt, SvelteKit, Angular, Astro, SolidJS, Tailwind CSS), Desktop (Tauri, Electron), Terminal UIs (Ratatui, Bubble Tea, Textual), and Mobile (Flutter, React Native/Expo, Android Kotlin/Compose, iOS SwiftUI).
- **Software Engineering References (`sections/architecture-foundations/`)**: Curates design, distributed-systems reliability, and evolutionary-delivery principles in [`software-design-craft.md`](sections/architecture-foundations/software-design-craft.md), [`distributed-systems-reliability.md`](sections/architecture-foundations/distributed-systems-reliability.md), and [`evolutionary-delivery-architecture.md`](sections/architecture-foundations/evolutionary-delivery-architecture.md).
- **Executable Guardrails & Self-Validation**:
  - [`scripts/req-ledger.py`](scripts/req-ledger.py) — SHA-256 hash-checked requirement ledger, recitation and deviation-prompt helpers, and a gate that checks user-supplied attestations (R-261–R-266). The hash is not a signature, and the gate does not execute commands or validate evidence truth.
  - [`scripts/ci-gate.sh`](scripts/ci-gate.sh) — Six focused, regex-based scans for selected source patterns, with repo and staged modes. It is not a general static analyzer, secret scanner, or substitute for tests and security review; it fails closed outside Git worktrees.
  - [`scripts/validate-skill.py`](scripts/validate-skill.py) — Deterministic repository auditor (links, rule citations, frontmatter, config syntax, and `index.json` parity).
  - [`scripts/pr-wait.py`](scripts/pr-wait.py) — GitHub CLI polling watcher that emits PR/review events, hashes review-summary text, and falls back to REST after GraphQL rate limiting (R-206); it requires authenticated `gh` access.
  - [`scripts/compound-solution.py`](scripts/compound-solution.py) — Creates, searches and lints solution records; refuses blank sections. It cannot judge whether a root cause is right.
  - [`scripts/dogfood-browser.ts`](scripts/dogfood-browser.ts) — Playwright smoke audit at four viewports (exceptions, console errors, failed requests, missing landmark, overflow). Requires Playwright in the target project.
- **Modular Reference Library** (these are primarily guides and templates, not tested production implementations):
  - [`agents/`](agents/) — Reference guides for software-factory design, agentic SDLC, requirement traceability, agent stacks, code forensics, browser QA, skill evaluation, compound engineering, orchestration, MCP/A2A, model selection, review loops, formal verification, and delivery discipline.
  - [`frameworks/`](frameworks/) — Web (React, Next.js, Vue/Nuxt, SvelteKit, Angular, Astro, SolidJS, Tailwind CSS), Desktop (Tauri, Electron), Terminal UIs (Ratatui, Bubble Tea, Textual), Mobile (Flutter, React Native/Expo, Android Kotlin/Compose, iOS SwiftUI, Android AOSP), Backend (FastAPI, NestJS, Django, Express, Hono/Edge, Laravel, Spring Boot, Go Gin/Rust Axum, .NET/ASP.NET), ERP (Odoo, ERPNext/Frappe).
  - [`sections/`](sections/) — Architecture Foundations, Design Systems & UI Craft, Backend (API Design, Auth/IAM, Real-Time WS/SSE, Caching, Queues, Monolith vs. Microservices), Frontend, Database (PostgreSQL, Migrations, Connection Pooling, NoSQL/Vector), DevOps/SRE (Docker, Kubernetes, Cloud Networking & Edge, Terraform, `kstack` K8s ops, Observability), Testing/QA, AI/ML & LLM Integration, Enterprise ERP/Ledger, Systems & Kernel Drivers.
  - [`languages/`](languages/) — TypeScript, Python, Go, Rust, Java, C#, Kotlin, Swift, Dart, PHP, Ruby, Elixir, C/C++, SQL, Shell/Bash.
  - [`workflows/`](workflows/), [`pipelines/`](pipelines/), and [`scaffolding/`](scaffolding/).

---

## Model Quality and Evaluation Limits

DevSkill is documentation plus helper scripts, not a model, runtime policy engine, or universal agent harness. Prompt instructions cannot guarantee that every model follows them, remove hallucinations, or outperform a benchmark. This checkout contains no model-invocation evaluation suite, so model quality and compatibility claims are **unverified**. One informal trial at commit `6ac337f` (one FastAPI payments-webhook task, 39 hidden checks written by the maintainers' agent, **one run per cell**, not reproducible from this checkout) gave: Beam Free 29 without / 33 with the skill, Big Pickle 31 / 34, DeepSeek V4.1 Flash Free 34 / 37, Gemini 4 Hydrogen (medium) 35 / 36. Several checks are variants of one behavior, and two with-skill runs failed checks that the plain run passed. Treat it as a hint, not a benchmark. To make a scoped performance claim, run a documented, held-out task set against named model versions and harnesses, report task-level results and costs, and retain reproducible artifacts.

---

## ⚡ Quick Verification Commands

```bash
# 0. What must the agent read in full for this task? (core tier + routed guides)
python3 scripts/read-receipt.py manifest --tier task --project . "add rate limiting to the login endpoint"

# 0b. Is the work actually done? (project checks + requirement ledger; usable as a Stop hook)
python3 scripts/done-gate.py run --project <target>

# 1. Audit skill repository integrity (links, rules, frontmatter, configs, index.json)
python3 scripts/validate-skill.py

# 2. Run automated unit tests for bundled scripts
python3 -m unittest discover -s scripts -p "test_*.py" -v

# 3. Run the DevSkill CI quality gate on your project (or staged changes)
./scripts/ci-gate.sh --staged
```

---

## 🛠️ Usage by AI Agents

1. **Start at [`START_HERE.md`](START_HERE.md).** Reading is mandatory and complete: the core tier ([`LIBRARY_MAP.md`](LIBRARY_MAP.md), [`FIELD_MANUAL.md`](FIELD_MANUAL.md), [`SKILL.md`](SKILL.md), [`AGENT_PROTOCOLS.md`](AGENT_PROTOCOLS.md), [`MISTAKES.md`](MISTAKES.md), [`RULES.md`](RULES.md), [`security.md`](security.md), [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md)) in full, every file to its `devskill:eof` read-check marker. Respect the target project's own instructions.
2. Run `python3 scripts/read-receipt.py manifest --tier task --project <target> "<task>"` and read every listed guide in full, plus the whole [`ROUTING.md`](ROUTING.md) reading list of your archetype.
3. When asked to read all of DevSkill, or when changing DevSkill itself, read the whole library: `manifest --tier all` (batched; subagents allowed if each returns receipt lines).
4. Record a receipt (`READ <path> <code>`), check it with `read-receipt.py verify`, and include it in your reports.
5. Run relevant project checks and report observed results. If the target project uses [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md), its score is a manual assessment, not automatically calculated or enforced by this repository.

<!-- devskill:eof path=README.md read-check=440030 -->
