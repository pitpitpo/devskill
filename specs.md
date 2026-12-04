# 📐 DevSkill Technical Specification (`specs.md`)

> **Edition**: Evergreen *(Timeless architecture; agents dynamically verify current stable/LTS versions per `R-281` & `R-282`)*  
> **Status**: Approved & Active  
> **Classification**: Core System Architecture Specification  
> **Target Audience**: AI Agents, System Architects, Principal Engineers, Platform Teams  

---

## 1. Executive Summary & Vision

Modern software engineering demands high-velocity delivery without sacrificing security, performance, or operational stability. AI agents possess immense coding capacity but frequently fail in production settings due to:
1. **Context fragmentation**: Inconsistent understanding of enterprise standards.
2. **Hallucinated or insecure defaults**: Permissive CORS, hardcoded credentials, plain-text secrets, missing rate limits.
3. **Suboptimal architectural choices**: Premature microservices, inappropriate database engines, unindexed relational queries, lack of idempotency.
4. **Flaky testing and unstandardized workflows**: Low test coverage, missing contract tests, untracked releases.

**DevSkill** is an industrial-grade engineering repository and cognitive skill library that bridges the gap between raw AI code generation and enterprise production requirements. It provides a deterministic, version-controlled knowledge base, decision engine, and operational playbook.

---

## 2. Core Pillars & Architecture

```
                    ┌──────────────────────────────────────────────┐
                    │               DEVSKILL CORE                  │
                    │   Cognitive & Operational Skill Framework    │
                    └──────────────────────┬───────────────────────┘
                                           │
         ┌───────────────────┬─────────────┴─────────────┬───────────────────┐
         ▼                   ▼                           ▼                   ▼
  ┌──────────────┐   ┌──────────────┐             ┌──────────────┐   ┌──────────────┐
  │   GOVERNANCE │   │  DECISION    │             │  STACK &     │   │  LIFECYCLE   │
  │   & SECURITY │   │  FRAMEWORK   │             │  FRAMEWORKS  │   │  & DEVOPS    │
  ├──────────────┤   ├──────────────┤             ├──────────────┤   ├──────────────┤
  │ RULES.md     │   │ decisions.md │             │ frameworks/  │   │ workflows/   │
  │ security.md  │   │              │             │ sections/    │   │ pipelines/   │
  │ AGENT_PROTOCOLS.md │   │ Trade-off    │             │ languages/   │   │ scaffolding/ │
  │              │   │ Matrices     │             │ Deep Guides  │   │ Automation   │
  └──────────────┘   └──────────────┘             └──────────────┘   └──────────────┘
```

The system is structured across four primary functional tiers:
1. **Tier 1: Governance & Security (The Guardrails)**:
   Absolute rules that cannot be violated under any circumstances. Covers secure coding, zero-trust design, agent behavior protocols, and non-negotiable code hygiene.
2. **Tier 2: Decision Engineering (The Polishing Engine)**:
   Deterministic decision trees and trade-off matrices preventing arbitrary technology selection. Guides choices across architecture, databases, state management, caching, and communication protocols.
3. **Tier 3: Domain & Language Mastery (The Technical Library)**:
   Exhaustive, framework-specific and language-specific production manuals. Each guide contains architectural blueprints, code conventions, anti-patterns, performance tuning, and idiomatic implementations.
4. **Tier 4: Lifecycle Automation (The Execution Engine)**:
   Real-world production CI/CD workflows, Git branching strategies, code review checklists, incident response runbooks, and reusable scaffolding configurations.

---

## 3. Directory Taxonomy & File Inventory

The repository adheres to a strict hierarchical directory structure:

```
devskill/
│
├── BOOTSTRAP.md                      # URL-Only Agent Intro Point & Remote 4-Hop Activation Protocol
├── SKILL.md                          # Top-level agentskills.io Skill Specification (Evergreen)
├── AGENTS.md                         # Universal Open-Standard AAIF Entrypoint for Coding Agents
├── CLAUDE.md                         # Claude Code Harness & Declarative Hook Configuration
├── README.md                         # Main Documentation, Quick Start & Verification Commands
├── specs.md                          # Complete System Specification (This Document)
├── RULES.md                          # Non-Negotiable Universal Engineering Rules (R-001–R-283)
├── ROUTING.md                        # 34-Archetype Task-Routing Reference
├── security.md                       # OWASP Top 10, Agentic ASI01–ASI10, NIST 800-63B, NIST PQC
├── AGENT_PROTOCOLS.md               # Detailed Autonomous Agent Protocols & Boundaries
├── decisions.md                      # Tech Stack, Architecture & MCP/A2A Decision Matrices
├── DEFINITION_OF_DONE.md             # 100-Point Dual-Threshold Ship Gate Rubric
├── ARCHITECTURE.md                   # System Design & Architecture Principles
├── FRONTEND.md                       # Universal Multi-Surface Frontend Master (Web, Mobile, Desktop, TUI)
├── DEPLOYMENT.md                     # Production Deployment & Infrastructure Guide
├── OBSERVABILITY.md                  # Monitoring, Logging, Tracing & Alerting
├── MISTAKES.md                       # Living AI Failure Catalog & Automated Guards (#1–#36)
├── index.json                        # Machine-Readable Catalog with Tags, Archetypes & Line Counts
│
├── agents/                           # Autonomous Agent Sub-Skills & Execution Protocols
│   ├── software-factory.md           # 6-Stage Automated Software Factory, Holdout Scenarios & Digital Twin Universe
│   ├── zero-missed-requirements.md   # 6-Layer Anti-Omission, SatisFix & Context Rot Defense
│   ├── agentic-sdlc-harness-architecture.md # 5-Layer Production Harness, MicroVM Isolation, TNR SRE & FinOps
│   ├── unified-agent-stacks.md       # Synthesizes pstack, tstack, gstack, kstack, superpowers, spec-kit, Beads
│   ├── code-forensics-interrogation.md # Pre-Code Forensics, Architectural Interrogation & Legacy Mapping
│   ├── orchestrator.md               # Multi-Agent DAGs, Fencing Leases, Sagas & Reconciler Loops
│   ├── mcp-a2a-protocols.md          # Stateless Streamable HTTP MCP, OAuth + RFC 8707 & A2A
│   ├── full-send-delivery.md         # Autonomous End-to-End PR Delivery, Merge Gates & Full-Stop Handoff
│   ├── multi-model-council.md        # Tri-Provider Flagship Council, Review Loops & Scope-Creep Defense
│   ├── blast-radius-verification.md  # Systemic Impact Analysis, Single-Fact Proof & Dark Blast Radius
│   ├── hillclimbing-optimization.md  # Performance Hillclimbing, 7-Question Benchmark Audit & Ledgers
│   ├── poteto-discipline.md          # Minimal Diff, Surgical Engineering & Evidence Standards
│   ├── tdd-reproduction.md           # Reproduction-First TDD, Defect Localization & Isolation
│   ├── arena-evaluator.md            # Multi-Solution Arena Scoring & Architectural Trade-offs
│   ├── ralph-reconciler-loop.md      # The Ralph Loop, Fresh-Context Iteration & Non-Stop Reconciler
│   ├── sol-loop.md                   # Adversarial Single-Model Review Loop & Sol Protocol
│   ├── formal-verification-statecharts.md # Formal Verification, Statecharts & TLA+ Invariant Checking
│   ├── model-capability-orchestration.md  # Dynamic Model Discovery, Capability Profiling & Routing
│   ├── browser-qa-dogfooding.md      # Autonomous Browser Dogfooding, Visual QA & Playwright Synthesis
│   ├── skill-creator-evaluator.md    # Agent Skill Engineering, Progressive Disclosure & Eval Benchmarks
│   └── compound-engineering-knowledge.md # Institutional Memory Compounding, Solution Docs & ADRs
│
├── frameworks/                       # Framework-Specific Deep Mastery Guides (Evergreen Capability Focus)
│   ├── README.md                     # Directory index and framework selection guidance
│   ├── frontend/
│   │   ├── nextjs.md                 # Next.js App Router, RSC, Explicit Cache Components, Streaming, Server Actions
│   │   ├── react.md                  # Modern React Core, Server/Client Boundaries, Transitions, Compiler
│   │   ├── vue-nuxt.md               # Vue Composition API & Nuxt Hybrid SSR, Pinia, Nitro
│   │   ├── sveltekit.md              # Svelte Runes Reactivity & SvelteKit Form Actions, Loaders, Adapters
│   │   ├── angular.md                # Modern Angular Signals-First, Zoneless, Deferred Hydration, SignalStore
│   │   ├── astro.md                  # Astro Zero-JS Content Layer, Server Islands & Multi-Framework Islands
│   │   ├── solidjs.md                # SolidJS / SolidStart Fine-Grained Signals without VDOM
│   │   └── tailwindcss.md            # Modern Tailwind CSS, CSS-First @theme OKLCH Tokens & Container Queries
│   ├── desktop/
│   │   ├── tauri.md                  # Tauri Desktop, Rust Core, Capability Manifests, Scoped IPC & System Tray
│   │   └── electron.md               # Hardened Electron Desktop, contextIsolation, sandbox, contextBridge
│   ├── tui/
│   │   └── terminal-ui.md            # Modern Terminal UIs: Ratatui (Rust), Bubble Tea (Go), Textual (Python)
│   ├── backend/
│   │   ├── fastapi.md                # Python FastAPI, Strict Schema Validation, AsyncIO, DI, ASGI Workers
│   │   ├── nestjs.md                 # Enterprise NestJS, Modular Hexagonal Architecture, Guards, CQRS
│   │   ├── django.md                 # Modern Django & DRF, ORM Optimization, Async Tasks, Security Hardening
│   │   ├── express.md                # TypeScript Express, Middleware Chains, Error Boundaries, Rate Limits
│   │   ├── hono-edge.md              # TypeScript Hono Web-Standard Edge Runtime (Workers/Bun/Deno), Typed RPC
│   │   ├── laravel.md                # Modern PHP Laravel, Strict Eloquent, Policies, Queues/Horizon, Worker Mode
│   │   ├── rails.md                  # Rails Architecture, Active Record, Hotwire
│   │   ├── phoenix.md                # Contexts, Ecto, LiveView, Oban
│   │   ├── spring-boot.md            # Modern Java Spring Boot, Spring Security, JPA, Virtual Threads
│   │   ├── go-gin-axum.md            # Go (Gin/Echo/Chi) & Rust (Axum/Actix-web) High-Throughput Services
│   │   └── dotnet-aspnet.md          # C# .NET Minimal APIs, EF Core, Resilience Pipelines, Native AOT
│   ├── erp/
│   │   ├── README.md                 # ERP Ecosystem Taxonomy, Selection Matrix & Common Ledger Invariants
│   │   ├── odoo.md                   # Modern Odoo Architecture, Models/ORM, Computed Fields, OWL, Record Rules
│   │   └── erpnext.md                # Frappe Framework & ERPNext, DocType Lifecycle, Query Builder & Submittables
│   └── mobile/
│       ├── react-native-expo.md      # React Native New Architecture (Fabric/JSI/Hermes) & Expo Router
│       ├── flutter.md                # Dart & Flutter, Impeller, Riverpod/Bloc, Local SQLite & Platform Channels
│       ├── ios-swiftui.md            # Native iOS Strict Concurrency, SwiftUI, Observation, SwiftData, Keychain
│       ├── android-kotlin-compose.md # Native Android Kotlin, Jetpack Compose, StateFlow, Hilt, Room
│       └── android-aosp.md           # Android AOSP, Project Treble, Stable AIDL HAL, Soong & SELinux
│
├── sections/                         # Domain-Specific Cross-Cutting Architectural Layers
│   ├── README.md                     # Directory index and domain taxonomy
│   ├── architecture-foundations/
│   │   ├── README.md                 # Canonical SE Foundations overview
│   │   ├── software-design-craft.md  # Deep modules, Tidy First, Characterization Tests, DDD
│   │   ├── distributed-systems-reliability.md # DDIA, Release It!, Database Internals, Google SRE
│   │   └── evolutionary-delivery-architecture.md # Fitness Functions, Connascence, CD, DORA, Team Topologies
│   ├── ai-ml/
│   │   └── llm-integration.md        # Production LLM Gateways, Structured Outputs, Evals, MCP & OTel GenAI
│   ├── backend/
│   │   ├── api-design.md             # REST (RFC 9457), GraphQL, gRPC, tRPC, Idempotency, Webhooks
│   │   ├── auth-identity-iam.md      # OAuth + PKCE, OIDC, Passkeys, RBAC/ABAC/ReBAC, JWT Rotation, RLS
│   │   ├── realtime-websockets-sse.md # SSE, WebSockets, gRPC Streaming, Backpressure, Pub/Sub Fan-Out
│   │   ├── microservices-vs-monolith.md # Modular Monolith vs Distributed Microservices, DDD
│   │   ├── caching-strategies.md     # Valkey/Redis, Cache-Aside, Write-Through, Stampede Protection
│   │   └── background-jobs-queues.md # Celery, BullMQ, Kafka, RabbitMQ, SQS, DLQs, Backoffs
│   │   # also: payments-billing, file-storage-uploads, search-indexing, email-notifications, resilience-rate-limiting
│   ├── frontend/
│   │   ├── design-systems-ui-craft.md # OKLCH Tokens, Modern CSS (@layer/@container/Popover), Anti-Slop UI
│   │   ├── state-management.md       # Client vs Server State, TanStack Query, Zustand, Jotai, Signals
│   │   ├── accessibility.md          # WCAG AA Compliance, ARIA Roles, Focus Trap, Screen Readers
│   │   └── web-performance.md        # Core Web Vitals (LCP, INP, CLS), Bundle Splitting, Asset Perf
│   │   # also: forms-validation, internationalization-localization, frontend-security
│   ├── database/
│   │   ├── postgresql-mastery.md     # Modern PostgreSQL Internals, EXPLAIN ANALYZE, Indexing, MVCC, UUIDv7
│   │   ├── schema-migrations.md      # Zero-Downtime Migrations, Expand/Contract Pattern
│   │   ├── nosql-redis-vector.md     # MongoDB, Valkey/Redis Data Structures, pgvector, DynamoDB
│   │   └── connection-pooling.md     # PgBouncer, Connection Sizing, Timeouts, Deadlock Handling
│   │   # also: data-modeling-multitenancy, backup-recovery-replication
│   ├── security/                     # Threat Modeling, Secrets & Crypto, Supply Chain, Privacy
│   ├── data-engineering/             # Batch/Streaming Pipelines, Warehouse Modeling
│   ├── mobile/                       # Offline Sync, Store Delivery
│   ├── erp-enterprise/
│   │   ├── README.md                 # Enterprise Financial, Supply Chain & Accounting Invariants
│   │   ├── core-accounting-ledger.md # Double-Entry Bookkeeping Invariants, Immutability & Multi-Currency
│   │   └── inventory-supply-chain.md # FIFO Inventory Queues, Landed Cost Distribution & Perpetual Valuation
│   ├── systems-kernel/
│   │   ├── README.md                 # Systems & Kernel Overview, Ring 0 Memory Safety & Atomic Contexts
│   │   └── linux-kernel-driver.md    # Modern Linux Character & Platform Drivers, Device Tree & eBPF
│   ├── devops-infrastructure/
│   │   ├── docker-containers.md      # Multi-Stage Builds, Rootless Execution, Distroless, Digest Pinning
│   │   ├── kubernetes-cloud.md       # Deployments, StatefulSets, HPA, Gateway API/Ingress, Probes, Limits
│   │   ├── cloud-networking-edge.md  # TLS/mTLS, Envoy/NGINX, CDN Caching, WAF, Zero-Trust NetworkPolicy
│   │   ├── kstack-cluster-operations.md # Agentic K8s Forensics, 4-Pillar Audits & Zero-Leak Debug Cleanup
│   │   ├── terraform-iac.md          # IaC, State Locking, Module Structure, Drift Control
│   │   └── observability-telemetry.md # OpenTelemetry (Traces, Metrics, Logs, GenAI), Prometheus, SLOs
│   │   # also: disaster-recovery-business-continuity, finops-cost-engineering
│   └── testing-qa/
│       ├── test-pyramid.md           # Unit (70%), Integration (20%), E2E (10%), Mocks vs Real
│       ├── integration-contract.md   # Testcontainers, Database Fixtures, Consumer-Driven Pact Testing
│       └── e2e-playwright.md         # Playwright Framework, Page Object Model, CI Parallelization
│       # also: unit-testing-test-design, performance-load-testing, property-mutation-fuzz-testing
│
├── languages/                        # Deep Idiomatic Language Standards (15 Languages, Evergreen)
│   ├── README.md                     # Directory overview and language standards index
│   ├── typescript.md                 # Modern Strict TypeScript, Nominal Branding, Boundary Schema Validation
│   ├── python.md                     # Modern Strict Python, AsyncIO, uv, Ruff, Mypy
│   ├── golang.md                     # Modern Idiomatic Go, GMP Concurrency, Context Propagation, Race Safety
│   ├── rust.md                       # Modern Rust, Ownership/Lifetimes, Error Handling, Async Tokio
│   ├── java.md                       # Modern LTS Java, Records, Sealed Classes, Pattern Matching, Virtual Threads
│   ├── csharp.md                     # Modern C# & .NET, Strict Nullability, Span<T>, Channel<T>, NativeAOT
│   ├── kotlin.md                     # Modern Kotlin, Structured Concurrency, StateFlow, Value Classes, KMP
│   ├── swift.md                      # Modern Strict-Concurrency Swift, Actors, Sendable, ARC Hygiene, Testing
│   ├── dart.md                       # Modern Sound-Null-Safe Dart, Sealed Classes, Pattern Matching, Isolates
│   ├── php.md                        # Modern Strict PHP, Readonly DTOs, Enums, Static Analysis, Worker Safety
│   ├── ruby.md                       # Modern Ruby Idioms, Concurrency, Security
│   ├── elixir.md                     # BEAM, OTP, Supervision
│   ├── c-cpp.md                      # Modern ISO C & C++, RAII Lifetimes, Memory Safety, Sanitizers
│   ├── sql.md                        # ANSI SQL, CTEs, Window Functions, Index-Friendly Queries
│   └── shell-bash.md                 # Strict Bash & POSIX sh, Safe Quoting, trap/mktemp, shellcheck
│
├── workflows/                        # Development & Operational Workflows
│   ├── README.md                     # Directory overview
│   ├── WORKFLOW.md                   # 8-Phase Engineering Lifecycle & Systematic Debugging Protocol
│   ├── pr-lifecycle-babysitting.md   # PR Monitoring, Bot Triage, Modernization & Comment Attribution
│   ├── pr-modernize-takeover.md      # PR Modernization, Stale Branch Triage & Contributor Takeover
│   ├── git-branching-pr.md           # Trunk-Based Development, Conventional Commits, PR Hygiene
│   ├── release-versioning.md         # Semantic Versioning, Changelogs, Automation
│   ├── code-review-standards.md      # Senior PR Review Checklist, Blocking vs Non-Blocking Comments
│   ├── incident-response.md          # Severity Tiers (P0–P4), On-Call Runbooks, Blameless Post-Mortems
│   ├── feature-flags.md              # Trunk Development, Dark Launches, Flag Lifecycles, Kill Switches
│   ├── unslop-code-hygiene.md        # Comment Elimination, Anti-Slop Discipline & Structural Encoding
│   ├── dependency-upgrade-maintenance.md, documentation-adr-standards.md, tech-debt-refactoring.md
│   └── scripts/pr-wait               # Executable wrapper delegating to scripts/pr-wait.py
│
├── scripts/                          # Repository Validation, Focused Scans & Watcher Utilities
│   ├── route.py + routes.json        # Task + Stack to Short Reading List
│   ├── compound-solution.py          # Solution Records: new, search, check
│   ├── dogfood-browser.ts            # Multi-Viewport Browser Smoke Audit
│   ├── req-ledger.py                 # Hash-Checked Requirement Traceability & Attestation Gate
│   ├── ci-gate.sh                    # Focused Source-Pattern Scan (repo and staged modes)
│   ├── validate-skill.py             # Deterministic Skill Integrity Auditor & index.json Generator
│   ├── pr-wait.py                    # Standalone Headless GitHub PR & Review Bot Watcher (with REST fallback)
│   └── test_devskill.py              # Automated Unit Test Suite for Bundled Scripts
│
├── pipelines/                        # CI/CD & Software Factory Automation Specifications
│   ├── README.md                     # Pipeline architectures, software factory & security scanning
│   ├── software-factory-pipeline.md  # Universal Automated Software Factory Pipeline (Holdouts/DTU/SLSA/GitOps)
│   ├── github-actions.md             # Production Workflow: Lint → Typecheck → Test → Build → Scan → Deploy
│   ├── gitlab-ci.md                  # Multi-Stage YAML, Artifacts, Cache Keys, Environment Deployments
│   ├── security-scanning-sast.md     # SAST/DAST/SCA Tooling: Trivy, Gitleaks, Semgrep, Cosign, Syft
│   └── deployment-strategies.md      # Blue/Green, Canary Deployments, Rolling Updates, GitOps ArgoCD
│
└── scaffolding/                      # Battle-Tested Configurations & Templates
    ├── README.md                     # Scaffolding instructions
    ├── configs/
    │   ├── .claude-settings.json     # Production Claude Code PreToolUse/PostToolUse/Stop Hooks
    │   ├── .editorconfig             # Universal code styling
    │   ├── tsconfig.base.json        # Enterprise TypeScript 6/7 base compiler options
    │   ├── ruff.toml                 # Ultra-fast Python 3.13/3.14 linter and formatter config
    │   ├── docker-compose.yml        # Production-like local dev stack (PG 18, Valkey/Redis, Mailpit, MinIO)
    │   └── .github-ci-template.yml   # Hardened Universal GitHub Actions workflow
    └── templates/
        ├── api-microservice.md           # Production API Microservice blueprint
        ├── enterprise-modular-monolith.md # Modular Monolith domain scaffolding
        ├── fullstack-nextjs-fastapi.md   # Next.js 16 + FastAPI architecture blueprint
        └── saas-multi-tenant.md          # Multi-Tenant SaaS RLS & isolation blueprint
```

---

## 4. Markdown Document Schema Standards

New guides follow this anatomy. Older guides, indexes, root references and some framework guides use their own structure; the validator does not check it:

1. **Frontmatter / Title & Metadata**: Clear purpose, applicability scope, and prerequisites.
2. **Core Philosophy / Golden Rule**: Single-sentence foundational imperative.
3. **Architecture & Design Patterns**: ASCII or Mermaid structural diagrams illustrating data flow.
4. **Concrete Code Examples**: Complete, non-stubbed, idiomatic code snippets (Good vs Bad comparisons).
5. **Security & Performance Considerations**: Attack vectors, mitigation steps, latency/memory footprint.
6. **Common Pitfalls & Anti-Patterns**: Explicit list of practices to avoid.
7. **Verification Checklist**: Quantifiable verification criteria for automated or manual auditing.

---

## 5. Machine-Readable Semantic Index (`index.json`)

`index.json` is generated by `python3 scripts/validate-skill.py --write-index` and records, per document: path, title, line count and inferred tags; plus archetypes, configs, scripts and totals. It is a catalog, not a router.

`scripts/routes.json` is the hand-curated routing table used by `scripts/route.py`:
- **Stacks**: manifest files and required substrings mapped to a framework or language guide.
- **Topics**: lowercase keywords mapped to guides, primary guide first.

The validator fails when a routed guide is missing or a guide under `frameworks/`, `languages/`, `sections/`, `pipelines/` or `workflows/` is unreachable.

---

## 6. Maintenance, Quality Control & Extension Process

1. **Verification-First**: Verify commands, package names, configuration keys, and code snippets against project files or authoritative current sources; label unverified details instead of presenting them as facts.
2. **Immutable Commit Standards**: All additions must follow Conventional Commits (`feat(frameworks): add nextjs-15 guide`).
3. **Continuous Review**: Quarterly audits to prune deprecated practices, update security baselines, and integrate emerging LTS software releases.

<!-- devskill:eof path=specs.md read-check=b04ee1 -->
