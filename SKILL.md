---
name: devskill
description: >-
  Evergreen, industry-grade software engineering skill, autonomous software factory
  blueprint, and operational governance library for AI coding agents and senior
  engineers. Trigger whenever designing architectures, running automated
  spec-to-production software factories, implementing or refactoring
  backend/frontend/mobile/desktop/TUI/ERP/kernel code, fixing bugs with Red-Green
  TDD, conducting security or blast-radius audits, writing database migrations,
  building MCP/A2A agentic systems, optimizing performance, configuring CI/CD
  pipelines, or shipping pull requests.
license: MIT
compatibility: >-
  Portable across Claude Code, OpenAI Codex, Cursor, GitHub Copilot, Gemini CLI,
  and agentskills.io-compliant harnesses. Optional helper scripts require Python 3,
  Git, Bash, and GitHub CLI (gh) for PR watching.
metadata:
  mode: "evergreen"
  version_policy: "evergreen-verify-latest"
  category: "software-engineering"
  author: "DevSkill Core Architecture Team"
  standards: "OWASP-Top-10,OWASP-ASI,NIST-800-63B,NIST-PQC,WCAG-AA,RFC-9457,MCP,A2A,SLSA,SE-CANON,UNIFIED-STACKS,FRONTEND-UNIVERSAL,ZERO-OMISSION-RTM,SOFTWARE-FACTORY,EVERGREEN-VERSION-POLICY"
---

# DevSkill: Evergreen Industry-Grade Engineering & Software Factory Library

`devskill` is an evergreen, open-standard (`agentskills.io` + Linux Foundation AAIF `AGENTS.md`) engineering library, autonomous Software Factory blueprint, and operational governance system for AI agents and engineering teams. It uses **progressive disclosure** (`BOOTSTRAP.md` → `AGENTS.md` → `ROUTING.md` → `index.json` → targeted domain guides) so agents load only the exact rules, threat models, and blueprints needed for the active task without bloating context windows.

> **⚡ URL-Only Activation**: If the user provided you **only the URL** of this skill, follow **[`BOOTSTRAP.md`](BOOTSTRAP.md)** first (shallow-clone to `/tmp/devskill-ref` if shell/git is available, or fetch `<RAW_BASE>/index.json` → `<RAW_BASE>/ROUTING.md` → only the 3–5 prescribed guides via HTTP—never scrape all files and never commit DevSkill into the user's repo).

> **🌱 Evergreen Version Policy (`R-281`, `R-282`)**: DevSkill teaches timeless architectural invariants and modern engineering capabilities—NOT frozen release pins. Any version numbers appearing in domain guides are purely illustrative capability knowledge—**never assume a version mentioned here is the latest**. Always read the target repository's manifests/lockfiles first, and verify current official stable/LTS releases from live registries/docs before scaffolding or upgrading.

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
2. Load & Enforce Core Constraints:
   ├── RULES.md       (Non-negotiable engineering law: R-001 through R-282)
   ├── security.md    (OWASP Top 10, OWASP Agentic ASI01–ASI10, NIST 800-63B, PQC)
   ├── agents/zero-missed-requirements.md (Freeze JSON ledger via req-ledger.py when >= 4 requirements)
   └── AGENTS.md / agents.md (Execution safety, Always/Ask/Never boundaries, 3-strike triage)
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
6. Verify & Audit (Exit Code 0 Required):
   ├── ./scripts/ci-gate.sh & project test/typecheck/lint suite
   ├── python3 scripts/req-ledger.py gate .devskill/requirements.json --require-frozen (when ledger active)
   ├── python3 scripts/validate-skill.py (when modifying skill artifacts)
   └── Score against DEFINITION_OF_DONE.md (>= 95/100 total, >= 9.0/10 per category)
```

---

## 📂 Core Navigation Map

| Section | Location | Description |
|---|---|---|
| **URL-Only Agent Bootstrap** | [`BOOTSTRAP.md`](BOOTSTRAP.md) | Intro point for agents given only this skill's URL (git shallow-cache & raw-HTTP 4-hop protocol) |
| **Universal Agent Entrypoint** | [`AGENTS.md`](AGENTS.md) | Concise cross-tool `AGENTS.md` open standard (AAIF) |
| **Claude Code Harness Config** | [`CLAUDE.md`](CLAUDE.md) | Claude Code Plan Mode, permissions, and `settings.json` Exit-Code-2 hooks |
| **Deterministic Routing** | [`ROUTING.md`](ROUTING.md) | 34-archetype routing matrix prescribing exact reading lists and test commands |
| **Engineering Rules** | [`RULES.md`](RULES.md) | Universal laws of architecture, security, SE canon, frontend, mobile, desktop, TUI, ERP, kernel, completeness, software factory, and evergreen version verification (R-001–R-282) |
| **Autonomous Software Factory** | [`agents/software-factory.md`](agents/software-factory.md) & [`pipelines/software-factory-pipeline.md`](pipelines/software-factory-pipeline.md) | End-to-end automated spec-to-production assembly line (L1–L5 autonomy, Golden Paths, isolated sandboxes, Holdout Scenarios, Digital Twin Universe, SBOM/SLSA/Cosign, OPA, GitOps progressive rollback) |
| **Zero-Missed-Requirements** | [`agents/zero-missed-requirements.md`](agents/zero-missed-requirements.md) | 6-layer anti-omission, SatisFix & Context Rot defense (`req-ledger.py` frozen SHA-256 JSON ledger, recitation, deviation audit, fail-closed gate) |
| **Agentic SDLC Harness Blueprint** | [`agents/agentic-sdlc-harness-architecture.md`](agents/agentic-sdlc-harness-architecture.md) | 5-layer production architecture, deterministic control planes, MAST & Static Claim Plane, neuro-symbolic oracles, microVM isolation, TNR SRE, FinOps |
| **Universal Frontend Master** | [`FRONTEND.md`](FRONTEND.md) | Universal frontend constitution across ALL surfaces: Web, Mobile, Desktop, and Terminal UIs |
| **Security Standards** | [`security.md`](security.md) | OWASP Top 10, Agentic ASI01–ASI10 & AST10, NIST SP 800-63B, NIST PQC |
| **Unified Agent Stacks** | [`agents/unified-agent-stacks.md`](agents/unified-agent-stacks.md) & [`agents/`](agents/) | Synthesizes `pstack`, `tstack`, `gstack`, `kstack`, `superpowers`, `compound-engineering`, `spec-kit`, `Beads`/`Gas Town`, MCP/A2A, councils, TLA+ |
| **SE Foundations Canon** | [`sections/architecture-foundations/`](sections/architecture-foundations/) | Distilled laws from Ousterhout, Kleppmann, Nygard, Beck, Feathers, Fowler, Evans/Vernon, Petrov, Google SRE, DORA, Team Topologies |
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
