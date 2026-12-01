---
name: devskill
description: >-
  Curated, version-aware software engineering guidance, software factory
  blueprint, and governance references for AI coding agents and engineering
  teams. Trigger whenever designing architectures or software-factory
  workflows, implementing or refactoring
  backend/frontend/mobile/desktop/TUI/ERP/kernel code, fixing bugs with Red-Green
  TDD, conducting security or blast-radius audits, writing database migrations,
  building MCP/A2A agentic systems, optimizing performance, configuring CI/CD
  pipelines, or shipping pull requests.
license: MIT
compatibility: >-
  Plain Markdown guidance intended for agentskills.io-compatible clients. Skill
  discovery, tool access, hook behavior, and instruction-following vary by client
  and model; cross-client behavior has not been benchmarked. Optional helper
  scripts require Python 3, Git, Bash, and GitHub CLI (gh) for PR watching.
metadata:
  mode: "evergreen"
  version_policy: "evergreen-verify-latest"
  category: "software-engineering"
  author: "DevSkill Core Architecture Team"
  standards: "OWASP-Top-10,OWASP-ASI,NIST-800-63B,NIST-PQC,WCAG-AA,RFC-9457,MCP,A2A,SLSA,SE-CANON,UNIFIED-STACKS,FRONTEND-UNIVERSAL,ZERO-OMISSION-RTM,SOFTWARE-FACTORY,EVERGREEN-VERSION-POLICY"
---

# DevSkill: Evergreen Engineering References & Software Factory Blueprint

`devskill` is a curated engineering reference library and software-factory blueprint for AI agents and engineering teams. It uses **progressive disclosure** (`BOOTSTRAP.md` → `AGENTS.md` → `ROUTING.md` → `index.json` → targeted domain guides) to help agents load task-relevant material and reduce unnecessary context. Routing and instruction-following still depend on the selected model, client, and available tools.

> **⚡ URL-Only Activation**: If the user provided you **only the URL** of this skill, follow **[`BOOTSTRAP.md`](BOOTSTRAP.md)** first (use a unique temporary directory for a shallow clone if shell/git is available, or fetch `<RAW_BASE>/index.json` → `<RAW_BASE>/ROUTING.md` → only the prescribed guides via HTTP—never scrape all files and never commit DevSkill into the user's repo).

> **🌱 Evergreen Version Policy (`R-281`, `R-282`)**: DevSkill teaches architectural principles and engineering patterns, not authoritative release pins. Treat version examples as illustrative; read the target repository's manifests/lockfiles and verify current official releases before scaffolding or upgrading.

> **Model and harness limits**: DevSkill is guidance and helper scripts, not a model or enforcement layer. It cannot guarantee that every model follows instructions, eliminate hallucinations, or improve performance on every benchmark. This repository currently ships no model-invocation evaluation suite or cross-model benchmark results; behavioral performance is unverified.

---

## 🎯 Progressive Disclosure Execution Flow

When tasked with designing, architecting, implementing, auditing, operating a software factory, or refactoring code:

```
[Agent Activated]
       │
       ▼
1. Classify Task Archetype via ROUTING.md (34 archetypes) or query index.json
       │
       ▼
├── Consult core constraints and apply those relevant to the task:
   ├── RULES.md       (Engineering policies and guidance: R-001 through R-282)
   ├── security.md    (OWASP Top 10, OWASP Agentic ASI01–ASI10, NIST 800-63B, PQC)
   ├── agents/zero-missed-requirements.md (Freeze JSON ledger via req-ledger.py when >= 4 requirements)
   └── AGENTS.md / AGENT_PROTOCOLS.md (Execution safety, Always/Ask/Never boundaries, 3-strike triage)
       │
       ▼
3. Consult Decision Matrix (decisions.md) & Arena Evaluator (agents/arena-evaluator.md)
   ├── Evaluate trade-offs before choosing frameworks, databases, or agent protocols
   └── Verify exact runtime/framework versions from project manifests or live LTS registries (R-282)
       │
       ▼
4. Load ONLY Target Domain Guides (3–5 files max):
   ├── languages/<language>.md
   ├── frameworks/<category>/<framework>.md
   ├── sections/<domain>/<topic>.md
   ├── agents/<protocol>.md  (including agents/software-factory.md)
   └── pipelines/<ci-provider-or-factory>.md
       │
       ▼
5. Scaffold & Implement (scaffolding/)
   ├── Apply strict static typing, boundary schemas, container & hook hygiene
   └── Write complete, deterministic, test-covered code with surgical diffs
       │
       ▼
6. Verify & Report (run relevant checks and report observed exit codes):
   ├── ./scripts/ci-gate.sh & project test/typecheck/lint suite
   ├── python3 scripts/req-ledger.py gate .devskill/requirements.json --require-frozen (when ledger active)
   ├── python3 scripts/validate-skill.py (when modifying skill artifacts)
   ├── Self-assess against DEFINITION_OF_DONE.md; this repository does not automatically compute or enforce the score
```

---

## 📂 Core Navigation Map

| Section | Location | Description |
|---|---|---|
| **URL-Only Agent Bootstrap** | [`BOOTSTRAP.md`](BOOTSTRAP.md) | Intro point for agents given only this skill's URL (git shallow-cache & raw-HTTP 4-hop protocol) |
| **Repository Agent Entrypoint** | [`AGENTS.md`](AGENTS.md) | Repository-level agent instructions using the AAIF `AGENTS.md` format |
| **Claude Code Guidance** | [`CLAUDE.md`](CLAUDE.md) | Plan Mode, permissions, and example `settings.json` hooks; hooks require installation in the consuming project |
| **Task Routing** | [`ROUTING.md`](ROUTING.md) | 34-archetype matrix with prescribed reading lists and verification suggestions |
| **Engineering Rules** | [`RULES.md`](RULES.md) | Curated engineering policies and guidance across architecture, security, client platforms, agent workflows, and version verification (R-001–R-282) |
| **Software Factory Reference Architecture** | [`agents/software-factory.md`](agents/software-factory.md) & [`pipelines/software-factory-pipeline.md`](pipelines/software-factory-pipeline.md) | Design guidance for staged spec-to-production workflows; runtime infrastructure must be implemented separately |
| **Requirement Traceability** | [`agents/zero-missed-requirements.md`](agents/zero-missed-requirements.md) | Process guidance and a hash-checked ledger for identified requirements; neither completeness nor evidence truth is guaranteed |
| **Agentic SDLC Harness Blueprint** | [`agents/agentic-sdlc-harness-architecture.md`](agents/agentic-sdlc-harness-architecture.md) | Reference architecture for control planes, verification, sandboxing, safety bounds, and FinOps; not a deployed harness |
| **Frontend Guidance** | [`FRONTEND.md`](FRONTEND.md) | Cross-surface design guidance for web, mobile, desktop, and terminal UI projects |
| **Security Standards** | [`security.md`](security.md) | OWASP Top 10, Agentic ASI01–ASI10 & AST10, NIST SP 800-63B, NIST PQC |
| **Unified Agent Stacks** | [`agents/unified-agent-stacks.md`](agents/unified-agent-stacks.md) & [`agents/`](agents/) | Synthesizes `pstack`, `tstack`, `gstack`, `kstack`, `superpowers`, `compound-engineering`, `spec-kit`, `Beads`/`Gas Town`, MCP/A2A, councils, TLA+ |
| **Engineering References** | [`sections/architecture-foundations/`](sections/architecture-foundations/) | Curated principles attributed to software-engineering literature and operational practice |
| **Decision Trees** | [`decisions.md`](decisions.md) | Trade-off matrices for databases, architecture, APIs, state, queues, and MCP/A2A |
| **Fast Semantic Index** | [`index.json`](index.json) | Machine-readable catalog with tags, archetypes, line counts, and rule summaries |
| **Repository Specification** | [`specs.md`](specs.md) | System taxonomy, document anatomy, and governance rules |
| **Definition of Done** | [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) | 100-point Dual-Threshold Ship Gate rubric |
| **Frameworks** | [`frameworks/`](frameworks/) | Web (React, Next.js, Vue/Nuxt, SvelteKit, Angular, Astro, SolidJS, Tailwind CSS), Desktop (Tauri, Electron), TUI (Ratatui, Bubble Tea, Textual), Mobile (Flutter, React Native/Expo, Android Compose, iOS SwiftUI, AOSP), Backend (FastAPI, NestJS, Django, Express, Hono/Edge, Laravel, Spring Boot, Go Gin/Rust Axum, .NET/ASP.NET), ERP (Odoo, ERPNext/Frappe) |
| **Sections** | [`sections/`](sections/) | Architecture Foundations, Design Systems & UI Craft, Backend (API, Auth/IAM, Real-Time WS/SSE, Caching, Queues, Monolith/Microservices), Frontend, Database (PostgreSQL, Migrations, Pooling, NoSQL/Vector), DevOps/SRE (Docker, K8s, Cloud Networking/Edge, Terraform, kstack, OTel), Testing/QA, AI/ML, ERP/Ledger, Systems/Kernel |
| **Languages** | [`languages/`](languages/) | TypeScript, Python, Go, Rust, Java, C#, Kotlin, Swift, Dart, PHP, C/C++, SQL, Shell/Bash |
| **Workflows** | [`workflows/`](workflows/) | 8-phase lifecycle, PR babysitting, modernization/takeover, Git, SemVer, Incidents, Anti-Slop |
| **Pipelines** | [`pipelines/`](pipelines/) | Automated Software Factory pipeline, GitHub Actions, GitLab CI, SAST/DAST/SCA, and progressive deployments |
| **Scaffolding** | [`scaffolding/`](scaffolding/) | Production configs (`.claude-settings.json`, `tsconfig`, `ruff`, Docker Compose, CI) & templates |
| **Executable Scripts** | [`scripts/`](scripts/) | `req-ledger.py`, `ci-gate.sh`, `validate-skill.py`, `pr-wait.py`, and automated unit tests |

---

## ⚡ Prime Directives for Agents

1. **Stay evergreen & verify live versions**: Treat skill guidance as timeless principles; inspect repo manifests first and verify current official stable/LTS releases before pinning or upgrading (R-281, R-282).
2. **Validate every boundary**: Parse all external inputs through strict runtime schemas and reject unknown fields (R-060).
3. **Never commit secrets**: Zero credentials, API keys, or private tokens in code, commits, or logs (R-064).
4. **Prove every claim with execution**: Run real commands and observe Exit Code `0`; write a failing test first on bug fixes (R-004, R-005, R-181, R-202).
5. **Enforce strict typing & zero placeholders**: Zero `any`/`@ts-ignore`/`# type: ignore`, zero `TODO`/`FIXME` stubs, zero mock data in production paths (R-001, R-002, R-033, R-034).
6. **Fail closed & enforce least agency**: Never swallow errors, never return stack traces to clients, enforce OWASP + Agentic least-privilege boundaries, and log structured JSON with W3C `traceparent` correlation (R-046, R-057, R-142, R-228, R-232).
