# 🚀 DevSkill: Evergreen Autonomous Software Factory & Engineering Library

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Quality Gate: Evergreen](https://img.shields.io/badge/Quality%20Gate-Evergreen-blue.svg)](DEFINITION_OF_DONE.md)
[![Security: OWASP + Agentic ASI](https://img.shields.io/badge/Security-OWASP%20%2B%20ASI-green.svg)](security.md)
[![Agent Skills: Open Standard](https://img.shields.io/badge/Standard-agentskills.io%20%2B%20AGENTS.md-purple.svg)](SKILL.md)

`devskill` is an **evergreen**, open-standard (`agentskills.io` + Linux Foundation AAIF `AGENTS.md`) engineering library, **Autonomous Software Factory** blueprint, and operational governance system built for AI coding agents and senior software engineering teams. It unifies the highest-leverage protocols from **`pstack`**, **`tstack`**, **`gstack`**, **`kstack`**, **`superpowers`**, **`compound-engineering`**, **`spec-kit`**, and **`Beads`/`Gas Town`** with empirically validated laws from canonical software engineering books (Ousterhout, Kleppmann, Nygard, Beck, Feathers, Fowler, Evans/Vernon, Petrov, Google SRE, DORA, Richards/Ford) alongside **OWASP Top 10**, **OWASP Agentic Applications (ASI01–ASI10)**, **NIST SP 800-63B**, **NIST PQC**, **SLSA**, and **MCP / A2A**.

> ### ⚡ AI Agent Intro Point (Given Only This Skill's URL?)
> **If a user gave you ONLY this repository URL to follow as your engineering skill**, read **[`BOOTSTRAP.md`](BOOTSTRAP.md)** immediately before planning or writing code:
> - **With Shell/Git**: `git clone --depth 1 <THIS_URL> /tmp/devskill-ref` (read-only cache outside the target repo), then route via `index.json` → `ROUTING.md` → load **only** the 3–5 prescribed guides + enforce `RULES.md` and `scripts/req-ledger.py` / `scripts/ci-gate.sh`.
> - **Web-Fetch Only**: Resolve raw base (`https://raw.githubusercontent.com/<owner>/<repo>/main/`) and fetch strictly in order: `BOOTSTRAP.md` → `index.json` → `ROUTING.md` → active `RULES.md` sections → **only** the 3–5 domain guides for your archetype (never bulk-fetch the whole repo).

> ### 🌱 Evergreen & Version-Agnostic Policy (`R-281`, `R-282`)
> DevSkill captures **general, timeless architectural laws and modern engineering capabilities**—never frozen release versions. Any release number or API milestone mentioned in examples is purely illustrative knowledge, **never an authoritative default**. Agents MUST always read the target project's manifests/lockfiles first and verify current official stable/LTS releases before scaffolding, pinning, or upgrading.

---

## 📚 What DevSkill Provides

- **Autonomous Software Factory (Spec → Production for All Stacks)**: [`agents/software-factory.md`](agents/software-factory.md) & [`pipelines/software-factory-pipeline.md`](pipelines/software-factory-pipeline.md) define a universal 6-stage automated software production assembly line (L1–L5 autonomy spectrum, Executable NLSpecs & Frozen Ledger, Golden Paths & Isolated Sandboxes, Independent Evaluation Wall with Holdout Scenarios & Digital Twin Universe [DTU], Hermetic SBOM/SLSA/Cosign Supply Chain, OPA Policy-as-Code, and GitOps Progressive Delivery with automatic SLO rollback).
- **Progressive-Disclosure Standards Entrypoints**: [`SKILL.md`](SKILL.md) (`agentskills.io` frontmatter), [`AGENTS.md`](AGENTS.md) (universal cross-tool standard), and [`CLAUDE.md`](CLAUDE.md) (declarative `.claude/settings.json` Exit-Code-2 harness hooks).
- **34-Archetype Deterministic Router**: [`ROUTING.md`](ROUTING.md) maps every engineering task—including autonomous software factory pipelines, complex multi-requirement delivery, production agentic harness governance, universal frontend design systems, desktop & terminal clients, live browser dogfooding & visual QA, agent skill engineering & evals, mobile engineering, pre-code forensics, legacy modernization, MCP/A2A, and Kubernetes SRE triage—to an exact 3–5 file reading list, invariant rules, prohibited actions, and terminal verification commands.
- **282 Universal Engineering Laws**: [`RULES.md`](RULES.md) (`R-001` through `R-282`) spanning code hygiene, typing, testing, database migrations, security, universal frontend craft, mobile, desktop isolation, terminal UI hygiene, browser dogfooding, skill authoring, knowledge compounding, ERP/accounting ledgers, Linux kernel/AOSP, multi-agent orchestration, MCP/A2A, post-quantum readiness, canonical SE laws, unified agent stacks, zero-missed-requirements completeness, production harness governance, autonomous software factories, and evergreen dynamic version verification.
- **Zero-Missed-Requirements & Production Agentic SDLC Blueprint**: [`agents/zero-missed-requirements.md`](agents/zero-missed-requirements.md), [`agents/agentic-sdlc-harness-architecture.md`](agents/agentic-sdlc-harness-architecture.md), and [`scripts/req-ledger.py`](scripts/req-ledger.py) operationalize frozen SHA-256 JSON requirement ledgers, SatisFix deviation elicitation, deterministic non-LLM control planes & Static Claim Plane, 5-tier neuro-symbolic verification, microVM + host-proxy containment, TNR SRE safety bounds, and Token FinOps + human merge explainability.
- **Universal Multi-Surface Frontend Master & All Major Client Frameworks**: [`FRONTEND.md`](FRONTEND.md) + [`sections/frontend/design-systems-ui-craft.md`](sections/frontend/design-systems-ui-craft.md) plus dedicated production guides for Web (React, Next.js, Vue/Nuxt, SvelteKit, Angular, Astro, SolidJS, Tailwind CSS), Desktop (Tauri, Electron), Terminal UIs (Ratatui, Bubble Tea, Textual), and Mobile (Flutter, React Native/Expo, Android Kotlin/Compose, iOS SwiftUI).
- **Software Engineering Canon (`sections/architecture-foundations/`)**: Distills actionable engineering laws from canonical SE literature into [`software-design-craft.md`](sections/architecture-foundations/software-design-craft.md), [`distributed-systems-reliability.md`](sections/architecture-foundations/distributed-systems-reliability.md), and [`evolutionary-delivery-architecture.md`](sections/architecture-foundations/evolutionary-delivery-architecture.md).
- **Executable Guardrails & Self-Validation**:
  - [`scripts/req-ledger.py`](scripts/req-ledger.py) — Tamper-evident JSON Requirements Traceability Ledger, attention reciter, SatisFix deviation audit emitter, and fail-closed completion gate (R-261–R-266).
  - [`scripts/ci-gate.sh`](scripts/ci-gate.sh) — Pre-commit (`--staged`) and CI quality gate scanner (fail-closed outside git repos).
  - [`scripts/validate-skill.py`](scripts/validate-skill.py) — Deterministic repository auditor (links, rule citations, frontmatter, config syntax, and `index.json` parity).
  - [`scripts/pr-wait.py`](scripts/pr-wait.py) — Event-driven GitHub PR & review-bot watcher with SHA-256 summary hashing and REST rate-limit fallback (R-206).
- **End-to-End Modular Library**:
  - [`agents/`](agents/) — Autonomous software factory, production agentic SDLC harness architecture, zero-missed-requirements, unified agent stacks, code forensics, browser dogfooding & visual QA, skill creator & evals, compound engineering, orchestrator DAGs, MCP/A2A, dynamic model discovery, tri-provider councils, Sol loop, Ralph loop, TLA+ formal verification, blast-radius proof, hillclimbing, TDD reproduction, Poteto discipline, Arena evaluator, full-send/full-stop delivery.
  - [`frameworks/`](frameworks/) — Web (React, Next.js, Vue/Nuxt, SvelteKit, Angular, Astro, SolidJS, Tailwind CSS), Desktop (Tauri, Electron), Terminal UIs (Ratatui, Bubble Tea, Textual), Mobile (Flutter, React Native/Expo, Android Kotlin/Compose, iOS SwiftUI, Android AOSP), Backend (FastAPI, NestJS, Django, Express, Hono/Edge, Laravel, Spring Boot, Go Gin/Rust Axum, .NET/ASP.NET), ERP (Odoo, ERPNext/Frappe).
  - [`sections/`](sections/) — Architecture Foundations, Design Systems & UI Craft, Backend (API Design, Auth/IAM, Real-Time WS/SSE, Caching, Queues, Monolith vs. Microservices), Frontend, Database (PostgreSQL, Migrations, Connection Pooling, NoSQL/Vector), DevOps/SRE (Docker, Kubernetes, Cloud Networking & Edge, Terraform, `kstack` K8s ops, Observability), Testing/QA, AI/ML & LLM Integration, Enterprise ERP/Ledger, Systems & Kernel Drivers.
  - [`languages/`](languages/) — TypeScript, Python, Go, Rust, Java, C#, Kotlin, Swift, Dart, PHP, C/C++, SQL, Shell/Bash.
  - [`workflows/`](workflows/), [`pipelines/`](pipelines/), and [`scaffolding/`](scaffolding/).

---

## ⚡ Quick Verification Commands

```bash
# 1. Audit skill repository integrity (links, rules, frontmatter, configs, index.json)
python3 scripts/validate-skill.py

# 2. Run automated unit tests for bundled scripts
python3 -m unittest discover -s scripts -p "test_*.py" -v

# 3. Run the DevSkill CI quality gate on your project (or staged changes)
./scripts/ci-gate.sh --staged
```

---

## 🛠️ Usage by AI Agents

1. Start at [`AGENTS.md`](AGENTS.md) or [`SKILL.md`](SKILL.md) (progressive disclosure).
2. Classify the task in [`ROUTING.md`](ROUTING.md) or look up tags/archetypes in [`index.json`](index.json).
3. Enforce [`RULES.md`](RULES.md) (including evergreen dynamic version verification `R-281`/`R-282`) and [`security.md`](security.md) unconditionally.
4. Load only the 3–5 prescribed domain guides for your archetype.
5. Verify with real CLI execution (Exit Code `0`) and score against [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) (≥ 95/100 total, ≥ 9.0/10 per category).
