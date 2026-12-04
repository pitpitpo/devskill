# 🧭 Task Routing Matrix (`ROUTING.md`)

> **Classification**: Human-auditable task-routing reference
> **Status**: Prescribed reading lists apply after an archetype is selected; classification remains a judgment call.
> **Target Audience**: Autonomous AI Agents, LLM Orchestrator Engines, Engineering Leads  
> **Objective**: Reduce unnecessary context and make task preparation more repeatable by prescribing reading lists, invariants, and verification ideas for documented software task archetypes. The matrix does not guarantee correct classification, model compliance, or successful execution.
> **Version Policy**: Evergreen routing matrix — verify exact runtime/framework versions from project manifests or official stable/LTS docs (`R-281`, `R-282`).

---

## 1. How to Use This Matrix

> **Shortcut**: `python3 scripts/read-receipt.py manifest --tier task --project <target> "<task>"` prints the core tier plus every routed guide. Every listed file is mandatory reading ([`START_HERE.md`](START_HERE.md)). Use this matrix for invariants, prohibited actions and agent-process archetypes, and read your archetype's whole list.

When an autonomous agent receives an engineering instruction:
1. **Choose a primary task archetype** from the 36 categories below, based on the main behavior or surface being changed.
2. **Read its prescribed files** in order, each in full to its `devskill:eof` marker, after the core tier in [`START_HERE.md`](START_HERE.md), and apply the relevant invariants.
3. **Run relevant verification commands** and report the observed results; use the final evidence format required by the consuming project.

### Classification and Fallback Guidance

- If a task contains separable workstreams, split them and route each workstream independently.
- For coupled work, choose one primary archetype and at most one secondary archetype. Deduplicate their reading lists and read every file on them in full (R-283, [`START_HERE.md`](START_HERE.md)); never omit a required guide to meet a context budget.
- If two plausible archetypes imply materially different security, data-integrity, or verification requirements, state the ambiguity and ask for clarification before making the affected change. Otherwise, choose the closest fit and record the assumption.
- If no archetype fits, label the task **no-fit** instead of forcing a match. Use the relevant universal rules, security guidance when applicable, target language/framework documentation, and the project's tests; state the missing specialized guidance and define a task-specific verification plan.
- These steps make routing more auditable, not deterministic: the agent or user still chooses the archetype.

```
                          AGENT TASK ROUTING FLOW
                          
   [User Prompt Received] 
             │
             ▼
   [Choose Primary Archetype] (classification is a judgment call)
             │
             ▼
   [Consult ROUTING.md] ──► Use the selected archetype's reading list
             │
             ▼
   [Execute Phase 1-5 Lifecycle] 
             │
             ▼
   [Run Archetype-Specific Verification Commands] (Exit Code 0 Required)
             │
             ▼
   [Generate Scorecard against DEFINITION_OF_DONE.md]
```

---

## 2. Universal Pre-Flight Baseline (All Tasks)

Regardless of archetype, agents should use these as guidance; a prompt file alone cannot force compliance in every model or harness:
- [`RULES.md`](RULES.md) (Universal Invariants: R-001 No TODOs, R-002 No Mock Data, R-034 No Any, R-064 No Secrets, R-281/R-282 Evergreen Version Verification)
- [`agents/poteto-discipline.md`](agents/poteto-discipline.md) (Minimal surgical diffs, no conversational slop, concrete CLI execution proof)
- [`agents/zero-missed-requirements.md`](agents/zero-missed-requirements.md) *(Mandatory whenever a task has ≥ 4 requirements, spans multiple subsystems, or specifies strict negative constraints — R-261–R-265)*

---

## 3. Archetype Routing Catalog

---

### Archetype 1: Bug Fix & Defect Remediation

*Fixing a reported runtime error, crash, unexpected behavior, or logic flaw.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/tdd-reproduction.md`](agents/tdd-reproduction.md) *(TDD Bug Reproduction Protocol)*<br>2. [`MISTAKES.md`](MISTAKES.md) *(Known AI Pitfalls)*<br>3. Target Language Guide (e.g. [`languages/typescript.md`](languages/typescript.md) or [`languages/python.md`](languages/python.md))<br>4. Target failing test file and immediate source module |
| **Key Invariant Rules** | **R-005** & **R-183** (Red-Green TDD reproduction before editing source), **R-181** (Prove-It-Works proof), **R-182** (Minimal surgical diff), **R-086** (Test isolation & independence) |
| **Prohibited Actions** | ❌ Modifying production code before reproducing the bug with a failing test.<br>❌ Weakening test assertions or deleting existing tests to get a green exit code.<br>❌ Reformatting entire files or rewriting unrelated functions. |
| **Mandatory Verification** | 1. Reproduce Red: `npm test -- path/to/repro.test.ts` (Exit code != 0 observed)<br>2. Apply fix<br>3. Verify Green: `npm test -- path/to/repro.test.ts` (Exit code 0 observed)<br>4. Full Regression: `npm test` (All tests pass) |

---

### Archetype 2: New Backend API Endpoint / Webhook Handler

*Implementing a new REST route, GraphQL mutation, gRPC service, or external webhook receiver.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`sections/backend/api-design.md`](sections/backend/api-design.md) *(RFC 9457 errors, idempotency, webhooks)*<br>2. [`security.md`](security.md) and [`sections/backend/auth-identity-iam.md`](sections/backend/auth-identity-iam.md) *(auth, authorization, tenant isolation)*<br>3. Target backend framework guide: choose exactly one of [`frameworks/backend/fastapi.md`](frameworks/backend/fastapi.md), [`frameworks/backend/nestjs.md`](frameworks/backend/nestjs.md), [`frameworks/backend/hono-edge.md`](frameworks/backend/hono-edge.md), or [`frameworks/backend/laravel.md`](frameworks/backend/laravel.md)<br>4. [`sections/testing-qa/integration-contract.md`](sections/testing-qa/integration-contract.md) |
| **Key Invariant Rules** | **R-048** (RFC 9457 Problem Details error envelope), **R-060** (Zod/Pydantic schema parsing at ingress), **R-061** (Parameterized SQL queries), **R-105** & **R-186** (Keyset cursor pagination), **R-184** (Stripe-grade IETF Idempotency-Key on mutations per `api-design.md#81`), **R-185** (HMAC-SHA256 signature check for webhooks per `api-design.md#82`), **R-189** (Nominal branding for domain IDs) |
| **Prohibited Actions** | ❌ Returning 200 OK with `{ error: "..." }` body.<br>❌ Exposing raw database IDs or stack traces in error responses.<br>❌ Mutating state without atomic idempotency lock & payload hash verification.<br>❌ Using offset-based pagination (`OFFSET N`) on high-volume endpoints. |
| **Mandatory Verification** | 1. Unit & Schema Tests: `npm test -- tests/unit/api/`<br>2. Integration Tests with Testcontainers/DB: `npm test -- tests/integration/api/`<br>3. Security & Parameterization Scan: `git grep -EIn "(query\(\`.*\\\$\{)" src/` (Zero unparameterized queries) |

---

### Archetype 3: Frontend UI Component, Screen or Form

*Building or modifying user interfaces across Web (React, Next.js, Vue, Svelte, Angular), Mobile (Flutter, React Native/Expo, SwiftUI, Compose), Desktop (Tauri, Electron), or Terminal UI (Ratatui, Bubble Tea, Textual).*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`FRONTEND.md`](FRONTEND.md) *(Frontend Architecture & Core Web Vitals)*<br>2. [`sections/frontend/accessibility.md`](sections/frontend/accessibility.md) *(WCAG 2.2 AA, ARIA roles, Keyboard focus)*<br>3. Target Framework (e.g. [`frameworks/frontend/nextjs.md`](frameworks/frontend/nextjs.md) or [`frameworks/frontend/react.md`](frameworks/frontend/react.md))<br>4. [`sections/frontend/web-performance.md`](sections/frontend/web-performance.md) |
| **Key Invariant Rules** | **R-129** (WCAG 2.2 Level AA color contrast), **R-130** (Full keyboard operability), **R-131** (LCP ≤ 2.5s, INP ≤ 200ms, CLS ≤ 0.1), **R-135** (Native semantic HTML tags), **R-137** (Explicit label and error associations), **R-141** (SSR hydration hygiene, no client APIs in root render) |
| **Prohibited Actions** | ❌ Using `<div onClick={...}>` in place of `<button>`.<br>❌ Missing visible focus outlines for keyboard navigation (`outline: none` without focus ring).<br>❌ Using `'use client'` at layout or page roots when React Server Components can be used.<br>❌ Loading below-the-fold images without `loading="lazy"` or above-the-fold images without `fetchpriority="high"`. |
| **Mandatory Verification** | 1. Accessibility Tree & Unit Tests: `npm test -- tests/components/`<br>2. E2E Keyboard & Screen Reader Test: `npx playwright test tests/e2e/`<br>3. Static A11y Lint: `npx eslint --rule 'jsx-a11y/*: error' src/` |

---

### Archetype 4: Database Schema Alteration & Migration

*Adding tables, altering columns, adding indexes, or changing relational constraints.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`sections/database/schema-migrations.md`](sections/database/schema-migrations.md) *(Expand/Contract Pattern, Zero Downtime)*<br>2. [`sections/database/postgresql-mastery.md`](sections/database/postgresql-mastery.md) *(Index types, Locking mechanics, EXPLAIN)*<br>3. [`languages/sql.md`](languages/sql.md) *(ANSI SQL standards, Transactions)*<br>4. Target ORM config / migration directory |
| **Key Invariant Rules** | **R-103** (Mandatory atomic transactions), **R-106** (Database foreign key constraints), **R-107** (Index all query predicates), **R-108** (Zero-downtime Expand/Contract migrations), **R-109** (Non-blocking DDL operations, `CONCURRENTLY` for index creation) |
| **Prohibited Actions** | ❌ Renaming or dropping an active column in a single migration step (breaks running instances).<br>❌ Adding `NOT NULL` without a default value on populated production tables.<br>❌ Creating indexes without `CONCURRENTLY` in PostgreSQL (locks write traffic).<br>❌ Executing migrations without backwards-compatible rollback scripts. |
| **Mandatory Verification** | 1. Up & Down Migration Test: Run migration `up`, verify schema, run migration `down`, verify rollback.<br>2. Query Plan Verification: `EXPLAIN (ANALYZE, BUFFERS) SELECT ...` showing index scan rather than sequential scan. |

---

### Archetype 5: Distributed Observability & SRE Alerting

*Instrumenting telemetry, logging pipelines, Prometheus metrics, and Google SRE alerts.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`OBSERVABILITY.md`](OBSERVABILITY.md) *(Observability Architecture & Core Standards)*<br>2. [`sections/devops-infrastructure/observability-telemetry.md`](sections/devops-infrastructure/observability-telemetry.md) *(OTel, Google SRE 4 Golden Signals, Multi-Burn Alerts)*<br>3. [`RULES.md`](RULES.md) (Section 10 & Section 14) |
| **Key Invariant Rules** | **R-142** (Structured JSON logs to stdout), **R-143** (Distributed W3C Trace Context propagation), **R-144** (PII and secret log scrubbing), **R-145** (`/healthz` and `/readyz` probes), **R-146** (Four Golden Signals: Latency, Traffic, Errors, Saturation), **R-148** (Low-cardinality metric labels), **R-151** (OpenTelemetry semantic & GenAI conventions), **R-187** (Full jitter backoff), **R-188** (Goroutine lifecycle ownership) |
| **Prohibited Actions** | ❌ Emitting raw `console.log("here")` or unformatted multi-line strings.<br>❌ Injecting user IDs, emails, or unbounded UUIDs into Prometheus metric labels (cardinality explosion).<br>❌ Logging credit cards, passwords, or Authorization bearer tokens.<br>❌ Failing to propagate `traceparent` across asynchronous HTTP or queue boundaries. |
| **Mandatory Verification** | 1. Log Structure Check: Verify JSON schema compliance of stdout logs.<br>2. Trace Context Propagation Test: Verify downstream spans inherit parent `trace_id`.<br>3. Metric Cardinality Audit: Confirm label values are bounded enums. |

---

### Archetype 6: Performance & Memory Optimization

*Eliminating high p99 latency, fixing CPU spikes, resolving memory leaks or goroutine leaks.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. Target Language Guide (e.g. [`languages/golang.md`](languages/golang.md) or [`languages/typescript.md`](languages/typescript.md))<br>2. [`sections/database/connection-pooling.md`](sections/database/connection-pooling.md) *(Pool sizing, timeouts, deadlocks)*<br>3. [`agents/poteto-discipline.md`](agents/poteto-discipline.md) *(Measure, prove, minimal diff)* |
| **Key Invariant Rules** | **R-044** (Bounded resource allocation & memory ceilings), **R-111** (Connection pool sizing & lifecycle), **R-187** (Full jitter exponential backoff & circuit breakers), **R-188** (Goroutine lifecycle ownership & zero leaks), **R-212** (Scientific benchmark discipline) |
| **Prohibited Actions** | ❌ Optimizing without profiling evidence (use `pprof`, flamegraphs, or benchmark tests).<br>❌ Spawning unmonitored background tasks or detached goroutines.<br>❌ Increasing pool size blindly without considering database backend memory limits. |
| **Mandatory Verification** | 1. Benchmark Execution: `go test -bench=. -benchmem` or `node --prof`<br>2. Race & Leak Test: `go test -race` or memory heap dump comparison.<br>3. p99 Latency Verification: Demonstrable reduction in execution time or allocation bytes. |

---

### Archetype 7: Security Audit & Vulnerability Remediation

*Fixing OWASP Top 10:2025 & Agentic ASI01–ASI10 vulnerabilities, addressing CVEs, resolving secret leaks, hardening auth.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`security.md`](security.md) *(OWASP Top 10:2025, Agentic ASI01–ASI10, NIST 800-63B-4, PQC)*<br>2. [`sections/backend/auth-identity-iam.md`](sections/backend/auth-identity-iam.md) *(OAuth 2.1 + PKCE, Passkeys, RBAC/ABAC/ReBAC, JWT rotation, RLS)*<br>3. [`pipelines/security-scanning-sast.md`](pipelines/security-scanning-sast.md) *(SAST, DAST, Secret scanners)*<br>4. [`agents/tdd-reproduction.md`](agents/tdd-reproduction.md) *(Reproduction before patching)* |
| **Key Invariant Rules** | **R-060** (Strict schema parsing at boundaries), **R-061** (SQL parameterization), **R-064** (Zero secrets in repo), **R-065** (Argon2id password hashing), **R-076** (Timing attack defense: constant-time comparison), **R-185** (HMAC-SHA256 webhook signature verification), **R-230** (NIST SP 800-63B-4 auth), **R-231** (Post-quantum crypto-agility), **R-232** (Fail-closed exceptional handling) |
| **Prohibited Actions** | ❌ Committing mock secrets, real keys, or certificates into git history.<br>❌ Using `crypto.timingSafeEqual` with unequal buffer lengths (causes crash).<br>❌ Disabling security linters or suppressing SAST warnings with comments. |
| **Mandatory Verification** | 1. Security Scan: `./scripts/ci-gate.sh`<br>2. Dependency Audit: `npm audit --audit-level=high` or `govulncheck ./...` or `pip-audit`<br>3. SAST Scan: Verify clean scan with Semgrep or Trivy. |

---

### Archetype 8: CI/CD Pipeline, Cloud Networking & Deployment Automation

*Writing or modifying GitHub Actions, GitLab CI, Dockerfiles, reverse proxies, CDN/edge policies, shell scripts, or deployment manifests.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`DEPLOYMENT.md`](DEPLOYMENT.md) *(deployment and release strategy)*<br>2. CI provider guide: choose exactly one of [`pipelines/github-actions.md`](pipelines/github-actions.md) or [`pipelines/gitlab-ci.md`](pipelines/gitlab-ci.md)<br>3. [`sections/devops-infrastructure/docker-containers.md`](sections/devops-infrastructure/docker-containers.md)<br>4. [`sections/devops-infrastructure/cloud-networking-edge.md`](sections/devops-infrastructure/cloud-networking-edge.md) *(include only when changing network/edge policy)*<br>5. [`pipelines/deployment-strategies.md`](pipelines/deployment-strategies.md) |
| **Key Invariant Rules** | **R-153** (Twelve-Factor App compliance), **R-154** (Non-root container user), **R-155** (Multi-stage minimal builds), **R-156** (Base image pinned by SHA-256 digest), **R-157** (Zero-downtime rolling/canary deployments), **R-160** (Explicit CPU & memory requests/limits) |
| **Prohibited Actions** | ❌ Running containers as `root` (UID 0).<br>❌ Using mutable image tags like `:latest` in production manifests.<br>❌ Storing environment credentials directly inside Dockerfile `ENV` or workflow YAML. |
| **Mandatory Verification** | 1. Container Build Test: `docker build --tag test:local .`<br>2. Container Security Scan: `trivy image test:local` (Zero CRITICAL vulnerabilities)<br>3. Rootless Check: `docker run --rm test:local id` (UID != 0) |

---

### Archetype 9: Architecture Evaluation & System Design

*Designing new subsystems, picking frameworks/databases, or planning modular monoliths.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/arena-evaluator.md`](agents/arena-evaluator.md) *(Multi-Solution Arena Scoring)*<br>2. [`decisions.md`](decisions.md) *(Architecture Decision Trees)*<br>3. [`ARCHITECTURE.md`](ARCHITECTURE.md) *(Domain-Driven Design, Hexagonal Boundaries)*<br>4. [`specs.md`](specs.md) |
| **Key Invariant Rules** | **R-027** (Single Responsibility Principle), **R-031** (Dependency Inversion Principle), **R-041** (Separation of Concerns / Clean Architecture), **R-187** (Full jitter backoff & circuit breakers), **R-198** (Adversarial debate & Arena scorecard before implementation) |
| **Prohibited Actions** | ❌ Selecting a technology based on novelty without computing a 5-pillar Arena scorecard.<br>❌ Creating circular dependencies between domain modules.<br>❌ Mixing persistence infrastructure directly into domain entity models. |
| **Mandatory Verification** | 1. Arena Scorecard Table generated and checked into `decisions.md`.<br>2. Architecture Diagram (ASCII or Mermaid) verifying unidirectional dependency flow. |

---

### Archetype 10: Refactoring & Code Quality Modernization

*Restructuring code, eliminating technical debt, cleaning up types, or removing anti-patterns.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/poteto-discipline.md`](agents/poteto-discipline.md) *(Minimal diffs, zero commentary noise)*<br>2. [`RULES.md`](RULES.md) *(Universal Engineering Laws)*<br>3. Target Language Guide (e.g. [`languages/typescript.md`](languages/typescript.md))<br>4. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-001** (Zero deferred markers: TODO/FIXME), **R-034** (Zero `any` / `@ts-ignore`), **R-046** (No swallowed exceptions), **R-164** (Atomic commits), **R-182** (Minimal surgical diffs) |
| **Prohibited Actions** | ❌ Changing external public API signatures during internal refactors.<br>❌ Reformatting entire files unrelated to the refactored logic.<br>❌ Introducing any regressions in the test suite. |
| **Mandatory Verification** | 1. `git diff --stat` confirming small surgical scope.<br>2. Typecheck: `npx tsc --noEmit` or `mypy --strict .` (0 errors)<br>3. Regression Suite: Full test run passing with 100% green. |

---

### Archetype 11: Multi-Agent Orchestration & Workflow Automation

*Coordinating multi-agent swarms, dispatching parallel subagents, decomposing epics into DAGs, managing distributed Saga compensations, or orchestrating reconciler control loops.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/orchestrator.md`](agents/orchestrator.md) *(Topological DAGs, Fencing tokens, Saga rollback, Reconciler loop)*<br>2. [`AGENT_PROTOCOLS.md`](AGENT_PROTOCOLS.md) *(Persona boundaries, tool sandboxing, communication protocols)*<br>3. [`agents/arena-evaluator.md`](agents/arena-evaluator.md) *(Adversarial debate & arbiter scoring)*<br>4. [`agents/poteto-discipline.md`](agents/poteto-discipline.md) *(Surgical diffs & proof-of-work)*<br>5. [`RULES.md`](RULES.md) *(Section 14: R-191 to R-200)* |
| **Key Invariant Rules** | **R-191** (Orchestrator Role Isolation: orchestrator never directly implements), **R-192** (Pointer-based context handoffs, zero context tsunami), **R-193** (Martin Kleppmann fencing tokens on state writes), **R-194** (Saga compensating rollbacks on partial failure), **R-195** (Acyclic graph validation & $\le 3$ cycle ceiling), **R-196** (Unresponsive subagent & zombie reaping), **R-197** (Bounded worker concurrency $K \le 4$), **R-198** (Adversarial debate for high-stakes decisions), **R-199** (Reconciler desired-state convergence), **R-200** (Cryptographic HITL boundaries) |
| **Prohibited Actions** | ❌ Writing application source code directly inside the lead orchestrator context.<br>❌ Dumping raw multi-megabyte conversation transcripts into child agent prompts.<br>❌ Dispatching unbounded parallel workers without a semaphore pool ($K > 4$).<br>❌ Marking tasks complete without inspecting subagent terminal exit codes and assertion counts.<br>❌ Mutating distributed state without defining inverse Saga compensating rollbacks. |
| **Mandatory Verification** | 1. Graph Cycle Audit: Topological sort verification confirming acyclic DAG.<br>2. Fencing Token Assertion: Ensure epoch token is passed to all write operations.<br>3. Exit Code Verification: Inspect stdout/stderr of every child subagent (exit code 0).<br>4. Git Cleanliness: `git status -s` confirming 0 uncommitted or untracked changes. |
 
---
 
### Archetype 12: Enterprise ERP & Business Ledger Engineering
 
*Developing, customizing, or maintaining ERP systems (Odoo, ERPNext / Frappe), double-entry accounting ledgers, multi-currency transactions, FIFO inventory valuation, and supply chain automation.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`sections/erp-enterprise/core-accounting-ledger.md`](sections/erp-enterprise/core-accounting-ledger.md) *(ledger invariants, debit=credit, multi-currency, rounding)*<br>2. [`sections/erp-enterprise/inventory-supply-chain.md`](sections/erp-enterprise/inventory-supply-chain.md) *(FIFO layers, perpetual COGS, landed costs)*<br>3. Target ERP framework guide: choose exactly one of [`frameworks/erp/odoo.md`](frameworks/erp/odoo.md) or [`frameworks/erp/erpnext.md`](frameworks/erp/erpnext.md)<br>4. [`RULES.md`](RULES.md) *(financial data invariants and idempotency)*<br>5. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-001** (Zero deferred markers: TODO/FIXME), **R-002** (No mock/synthetic data in production), **R-075** (Multi-tenant / multi-company record rule isolation), **R-220** (Exact fixed-point Decimal arithmetic; IEEE-754 floats strictly prohibited for currency), **R-221** ($\sum \text{Debit} \equiv \sum \text{Credit}$ general ledger invariant), **R-222** (Append-only immutable posted journal entries), **R-223** (Perpetual inventory FIFO cost layer queue invariant) |
| **Prohibited Actions** | ❌ Using IEEE-754 floating point numbers (`float`) for monetary amounts or tax calculations.<br>❌ Executing direct SQL `UPDATE` or `DELETE` on posted journal entries (`account.move` / `GL Entry`) bypassing ORM cancel/reversal workflows.<br>❌ Allowing negative inventory quantities without explicit negative-stock policy configuration.<br>❌ Mutating submittable Frappe documents after submission (`docstatus == 1`) without amend workflow.<br>❌ Omitting record-level security rules (`ir.rule` / Permission Query conditions) in multi-company setups. |
| **Mandatory Verification** | 1. Ledger Balance Assertion: Verify $\sum \text{debits} - \sum \text{credits} = 0$ on all posted entries.<br>2. Decimal Precision Check: Verify all monetary values use `Decimal` with quantized precision.<br>3. Unit & Integration Suite: `python -m pytest tests/` or `bench run-tests --app <app>` / `odoo-bin -i <module> --test-enable` (100% pass).<br>4. Security / Access Audit: Verify unprivileged users cannot read or mutate cross-company journals. |
 
---
 
### Archetype 13: Systems Programming, Linux Kernel & AOSP Customization
 
*Developing Linux kernel modules, character/platform device drivers, eBPF tracepoints, Android AOSP HALs, Treble AIDL services, SELinux policies, or modern C23/C++23 systems software.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. Target Subsystem: [`sections/systems-kernel/linux-kernel-driver.md`](sections/systems-kernel/linux-kernel-driver.md) *(Linux 6.6+ drivers, Device Tree, atomic contexts, eBPF)* OR [`frameworks/mobile/android-aosp.md`](frameworks/mobile/android-aosp.md) *(Android 14/15/16 Treble, AIDL HAL, Soong, SELinux)*<br>2. [`languages/c-cpp.md`](languages/c-cpp.md) *(Modern ISO C23/C++23, RAII lifetimes, concurrency, sanitizers)*<br>3. [`RULES.md`](RULES.md) *(Section 17: R-224 to R-227)*<br>4. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-001** (Zero deferred markers: TODO/FIXME), **R-002** (Zero mock placeholders), **R-224** (RAII & bounded systems memory safety), **R-225** (Atomic context no-sleep invariant inside spinlocks/ISRs), **R-226** (Kernel-user boundary `copy_from_user`/`copy_to_user` verification), **R-227** (AOSP Treble `@VintfStability` & SELinux `neverallow` compliance) |
| **Prohibited Actions** | ❌ Dereferencing user-space pointers directly in kernel space without `copy_from_user` / `copy_to_user`.<br>❌ Calling sleeping functions (`msleep`, `mutex_lock`, `kmalloc(..., GFP_KERNEL)`) while holding spinlocks or in atomic/interrupt context.<br>❌ Bypassing Android Treble Stable AIDL boundaries using raw, unstabilized binder interfaces across `/system` and `/vendor`.<br>❌ Modifying AOSP SELinux policies by adding permissive domains or violating upstream `neverallow` assertions.<br>❌ Using unconstrained C-style casts or manual memory allocation (`malloc`/`free`) where RAII smart pointers or C23 bounds are available. |
| **Mandatory Verification** | 1. Compilation Cleanliness: Kernel module builds with zero warnings (`-Wall -Werror`); AOSP modules compile cleanly with `m <module_name>`.<br>2. Sanitizer / Dynamic Checks: Clang AddressSanitizer / UndefinedBehaviorSanitizer (`-fsanitize=address,undefined`) clean run.<br>3. SELinux Policy Validation: `checkpolicy` / `secilc` compiles sepolicy with zero `neverallow` failures.<br>4. Driver Lifecycle Test: Verification of `insmod` / `rmmod` clean unload with zero kernel memory leaks or dangling sysfs nodes. |
 
---
 
### Archetype 14: Autonomous PR Delivery & Full-Send Shipping
 
*Executing end-to-end hands-free PR delivery (`full-send` or `full-stop`), verifying direct session proof, filing problem-first PRs, babysitting CI and review bots, and automating merge gate evaluation.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/full-send-delivery.md`](agents/full-send-delivery.md) *(7-step delivery loop, 5-point merge gate, full-stop handoffs)*<br>2. [`workflows/pr-lifecycle-babysitting.md`](workflows/pr-lifecycle-babysitting.md) *(Event-driven watchers, rate limit partitioning, bot triage)*<br>3. [`agents/poteto-discipline.md`](agents/poteto-discipline.md) *(Surgical diffs, observable CLI proof)*<br>4. [`RULES.md`](RULES.md) *(Rules R-201, R-202, R-205, R-209)*<br>5. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-201** (5-point Merge Gate verification on latest head), **R-202** (Direct observable proof over mocked tests), **R-205** (Event-driven PR watchers; zero tight polling loops), **R-206** (REST quota fallback when GraphQL rates expire), **R-209** (Problem-first PR descriptions; zero implementation inventories) |
| **Prohibited Actions** | ❌ Ending turn while CI checks, review bots, or merge queues are pending.<br>❌ Running tight `while sleep; do ...` polling loops that exhaust GitHub rate limits.<br>❌ Merging through branch protection using administrative bypasses (`gh pr merge --admin`).<br>❌ Filing PRs that lead with file-by-file inventories instead of problem statements.<br>❌ Merging when the PR branch is BEHIND or DIRTY without rebasing first. |
| **Mandatory Verification** | 1. Direct Proof Assertion: Exit code 0 on reproduction test + real runtime check.<br>2. Merge Gate Evaluation: 100% checks green, bot findings triaged, 0 human blockers.<br>3. Base Synchronization: `git fetch origin && git status -uno` confirms 0 commits behind `main`.<br>4. Remote Status: Verify GitHub reports PR as `MERGED` (full-send) or `OPEN/READY` (full-stop). |
 
---
 
### Archetype 15: Multi-Model Consensus, Tri-Provider Council & Adversarial Review
 
*Convening cross-provider frontier model councils (`council`) or deep iterative review loops (`sol-loop`), enforcing finding severity taxonomies, and defending against review-induced scope creep.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/multi-model-council.md`](agents/multi-model-council.md) *(Tri-model selection, 3-round budget ceiling, findings ledger)*<br>2. [`agents/arena-evaluator.md`](agents/arena-evaluator.md) *(Adversarial debate & arbiter scoring)*<br>3. [`agents/poteto-discipline.md`](agents/poteto-discipline.md) *(Surgical diffs, minimal intervention)*<br>4. [`RULES.md`](RULES.md) *(Rules R-198, R-203, R-204)*<br>5. Target language and framework guides |
| **Key Invariant Rules** | **R-198** (Adversarial debate for high-stakes modifications), **R-203** (Three frontier models from distinct independent providers), **R-204** (Review scope-creep defense; triage into blocker/should/nit), **R-182** (Minimal surgical diffs), **R-195** (Hard ceiling of $\le 3$ rounds; 5 for security/auth/concurrency) |
| **Prohibited Actions** | ❌ Appeasing reviewers by adding speculative helpers, extra adapters, or unneeded guards.<br>❌ Looping past 3 rounds (or 5 for auth/security) without escalating disputes to human decision.<br>❌ Fabricating numerical ratings or scores when delegates provided only qualitative feedback.<br>❌ Allowing reviewer subagents to mutate files directly or spawn nested child agents.<br>❌ Duplicating models from the same provider when three distinct providers were requested. |
| **Mandatory Verification** | 1. Provider Diversity Audit: Confirm 3 distinct AI provider models participated.<br>2. Budget Check: Verify round count $\le 3$ (or $\le 5$ for auth/data-loss/concurrency).<br>3. Scope-Creep Diff Check: `git diff --stat` confirms diff did not inflate by $>20\%$.<br>4. Ledger Reconciliation: 100% of blockers/shoulds resolved or declined with written evidence. |
 
---
 
### Archetype 16: Performance Hillclimbing & Scientific Optimization
 
*Sustained empirical optimization of latency, throughput, or resource consumption against a target, vetting benchmarks via the 7-Question Audit, freezing measurement harnesses, and maintaining decision ledgers.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/hillclimbing-optimization.md`](agents/hillclimbing-optimization.md) *(7-question audit, frozen harness, decision.tsv ledger)*<br>2. [`sections/frontend/web-performance.md`](sections/frontend/web-performance.md) OR target subsystem guide<br>3. [`agents/poteto-discipline.md`](agents/poteto-discipline.md) *(Surgical diffs, minimal intervention)*<br>4. [`RULES.md`](RULES.md) *(Rules R-202, R-212)*<br>5. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-212** (7-Question Benchmark Audit: limiter named, production tuning matched, Amdahl's law verified, $\ge 5$ alternating A/B runs), **R-164** (Atomic commits: 1 commit per accepted hypothesis), **R-202** (Direct proof over synthetic simulation), **R-015** (Surgical diffs: stage only touched files with `git add <file>`) |
| **Prohibited Actions** | ❌ Stacking multiple untested speculative optimizations into a single commit.<br>❌ Comparing untuned configurations or debug builds against optimized release builds.<br>❌ Claiming a performance win from code inspection without executing the frozen benchmark harness.<br>❌ Keeping optimizations that fail to exceed the statistical noise threshold of the benchmark.<br>❌ Discarding or ignoring regressions in the primary test gate. |
| **Mandatory Verification** | 1. 7-Question Benchmark Audit: All 7 questions answered with empirical data.<br>2. Baseline Comparison: Median of $\ge 5$ alternating A/B runs showing statistically significant gain.<br>3. Regression Gate: Full test suite passing with 0 errors.<br>4. Decision Ledger Audit: `decision.tsv` contains complete chronological trail of kept/reverted attempts. |
 
---
 
### Archetype 17: Blast-Radius Analysis & Cross-Boundary Verification
 
*Analyzing systemic impact of risky or cross-cutting changes, discovering hidden failure modes beyond symbol grep (wire formats, serialization schemas, DB columns, microtask lifecycles), and proving single safety facts.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/blast-radius-verification.md`](agents/blast-radius-verification.md) *(impact analysis and evidence limits)*<br>2. [`workflows/unslop-code-hygiene.md`](workflows/unslop-code-hygiene.md) *(structural encoding of invariants)*<br>3. Target architecture guide: choose exactly one of [`sections/backend/api-design.md`](sections/backend/api-design.md) or [`sections/database/schema-migrations.md`](sections/database/schema-migrations.md)<br>4. [`RULES.md`](RULES.md) *(R-211, R-213, R-214)*<br>5. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-211** (Single safety fact proof at Certainty Level $\ge 4$ via executable test), **R-213** (Encode constraints into types/schemas rather than comment warnings), **R-003** (Zero unverified assumptions), **R-018** (Backward compatibility of public/wire interfaces) |
| **Prohibited Actions** | ❌ Relying solely on raw symbol grep to claim a change is safe.<br>❌ Presenting convincing written blast-radius descriptions without executing standalone proof probes.<br>❌ Modifying wire-format serialization fields or database column types without checking external consumers.<br>❌ Adding defensive comments (`// do not remove`) instead of structural compiler/schema constraints. |
| **Mandatory Verification** | 1. Single-Fact Executable Probe: Standalone probe script exits with code 0 proving safety invariant.<br>2. Certainty Scale Assertion: Evidence reaches Level 4 (executed test) or Level 5 (live repro).<br>3. Wire & DB Contract Check: Validation of backward compatibility across serialization boundaries.<br>4. Clean Unslop Pass: 0 forbidden commentary sermons or workaround justifications in diff. |
 
---
 
### Archetype 18: The Ralph Reconciler Loop (Default Non-Stop Execution)
 
*Autonomous, non-stop closed-loop execution. Running continuously against a disk-backed task backlog until all tasks pass verification gates with Exit Code 0 and all changes are committed.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/ralph-reconciler-loop.md`](agents/ralph-reconciler-loop.md) *(Ralph Wiggum loop, fresh-context iteration, disk memory)*<br>2. [`agents/poteto-discipline.md`](agents/poteto-discipline.md) *(Minimal diffs, prove-it-works evidence)*<br>3. [`agents/tdd-reproduction.md`](agents/tdd-reproduction.md) *(Reproduction-first defect isolation)*<br>4. [`RULES.md`](RULES.md) *(Rules R-001, R-004, R-181, R-201, R-215)*<br>5. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-215** (Non-stop closed-loop execution until Exit Code 0 across all gates), **R-004** (Anti-Fake Green: never commit without passing tests), **R-164** (Atomic commits: 1 commit per completed checklist item), **R-001** (Zero TODOs/placeholders), **R-182** (Surgical minimal diffs) |
| **Prohibited Actions** | ❌ Stopping mid-task or asking the user to run tests when shell tools are available.<br>❌ Marking a task `[x]` in the backlog before running tests and observing Exit Code 0.<br>❌ Yielding execution with conversational excuses ("It should work now", "Try this").<br>❌ Leaving broken or dirty uncommitted changes across iteration cycles.<br>❌ Emitting unfinished stub functions or mock fallbacks. |
| **Mandatory Verification** | 1. Backlog Verification: 100% of tasks in `IMPLEMENTATION_PLAN.md` marked `[x]`.<br>2. Clean Git State: `git status --porcelain` is empty (all progress committed).<br>3. Quality Gate Scan: Strict typecheck (0 errors) + Linter (0 warnings) + Tests (100% pass).<br>4. Completion Sentinel: Terminal output concludes with `<promise>COMPLETE</promise>` and verbatim `prove-it-works` scorecard. |
 
---
 
### Archetype 19: Adversarial Single-Model Review Loop (Sol Loop)
 
*Tight, iterative code hardening using a single flagship reasoning model (OpenAI Sol/o1/o3-mini, Claude Opus, or Gemini Pro) across a strict 3-to-5 round budget with an immutable finding ledger.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/sol-loop.md`](agents/sol-loop.md) *(Adversarial review loop, budget cap, finding ledger)*<br>2. [`agents/poteto-discipline.md`](agents/poteto-discipline.md) *(Surgical diffs, anti-slop)*<br>3. [`RULES.md`](RULES.md) *(Rules R-204, R-216)*<br>4. Target domain or framework guide<br>5. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-216** (Max 3 rounds, extendable to 5 only for auth/data-loss/concurrency; immutable ledger; dedicated test per blocker), **R-204** (Scope-creep defense: reject speculative guards), **R-015** (Surgical diffs: stage only touched files) |
| **Prohibited Actions** | ❌ Exceeding round budgets without authorization.<br>❌ Blindly implementing speculative edge-case guards requested by the reviewer.<br>❌ Re-sending the entire repository on rounds 2 and 3 instead of delta diffs.<br>❌ Agreeing with reviewer hallucinations just to receive an `APPROVE` verdict.<br>❌ Allowing the review loop to expand the total diff size significantly. |
| **Mandatory Verification** | 1. Ledger Verification: All findings tracked with stable IDs and explicit outcomes (`fixed:`, `disagree:`, `declined:`).<br>2. Reproduction Proof: Failing-then-passing test added for every accepted blocker.<br>3. Diff Delta Check: `git diff --shortstat` verifies surgical containment.<br>4. PR Description Trailer: Verbatim note `Reviewed with sol-loop: <N> rounds with <model>. Sol verdict: approved`. |
 
---
 
### Archetype 20: Formal Verification & State Machine Model Checking
 
*Formally verifying mission-critical distributed systems, concurrent protocols, financial ledgers, and complex state machines over bounded state spaces using TLA+ and TLC, extracting shortest-path counterexamples and Mermaid statecharts.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/formal-verification-statecharts.md`](agents/formal-verification-statecharts.md) *(TLA+ specs and statecharts)*<br>2. [`agents/tdd-reproduction.md`](agents/tdd-reproduction.md) *(replaying counterexamples as tests)*<br>3. [`RULES.md`](RULES.md) *(R-003, R-188, R-217)*<br>4. Target language guide: choose exactly one of [`languages/golang.md`](languages/golang.md) or [`languages/rust.md`](languages/rust.md)<br>5. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-217** (Mathematical verification over bounded state space; shortest-path counterexample extraction; replayable code test), **R-003** (Zero unverified assumptions), **R-188** (Goroutine and async lifecycle bounding) |
| **Prohibited Actions** | ❌ Weakening an invariant when TLC surfaces a counterexample trace.<br>❌ Declaring a model verified without first proving that mutating the invariant causes TLC to fail.<br>❌ Using unbounded integer ranges or sets that cause TLC memory exhaustion.<br>❌ Disconnecting TLA+ variable names from actual source code symbol identifiers. |
| **Mandatory Verification** | 1. Falsification Verification: Invariant proven capable of failing on a broken variant.<br>2. TLC Clean Pass: Model checker evaluates $\ge 10$ distinct states with 0 errors.<br>3. Replayable Test: Extracted counterexample trace verified as a real test in codebase.<br>4. Mermaid Statechart: Clean state diagram generated and rendered. |
 
---
 
### Archetype 21: PR Modernization, Triage & Contributor Takeover
 
*Auditing, rebasing, and taking over stale branches or existing PRs; establishing a formal disposition (MODERNIZE, REWORK, or CLOSE); preserving human contributor credit and verifying intent via git range-diff.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`workflows/pr-modernize-takeover.md`](workflows/pr-modernize-takeover.md) *(Tri-disposition, range-diff, author attribution)*<br>2. [`workflows/pr-lifecycle-babysitting.md`](workflows/pr-lifecycle-babysitting.md) *(PR babysitting, bot triage)*<br>3. [`RULES.md`](RULES.md) *(Rules R-207, R-208, R-218)*<br>4. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-218** (Mandatory disposition selection: `MODERNIZE`, `REWORK`, or `CLOSE`; `git range-diff` validation), **R-208** (Preserve original Git author and `Co-authored-by:` trailers), **R-207** (Push exclusively with `--force-with-lease` tied to pre-rebase head SHA) |
| **Prohibited Actions** | ❌ Mechanically rebasing a stale branch without checking what landed on `main` since divergence.<br>❌ Replacing human author identities with AI agent model names in Git commits.<br>❌ Using unqualified `git push --force` that overwrites upstream progress.<br>❌ Closing another contributor's PR without human authorization and documented evidence.<br>❌ Re-introducing deleted or superseded code through careless merge conflict resolution. |
| **Mandatory Verification** | 1. Disposition Justification: Documented rationale for `MODERNIZE`, `REWORK`, or `CLOSE`.<br>2. Authorship Audit: `git log -1` verifies original contributor identity and co-author trailers.<br>3. Range-Diff Check: `git range-diff` confirms commit series integrity.<br>4. Leased Push: Successful push with `--force-with-lease` matching recorded pre-rebase SHA. |
 
---
 
### Archetype 22: Dynamic Model Discovery & Multi-Provider Workload Orchestration
 
*Discovering runtime model capabilities, profiling empirical strengths, routing DAG subtasks to optimal models (Deep Reasoning, Architectural, High-Context, Fast Runner), and ensuring transparent Git commit attribution.*
 
| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/model-capability-orchestration.md`](agents/model-capability-orchestration.md) *(Model discovery, capability matrix, task routing)*<br>2. [`agents/orchestrator.md`](agents/orchestrator.md) *(Multi-agent DAGs, fencing leases)*<br>3. [`agents/multi-model-council.md`](agents/multi-model-council.md) *(Tri-provider council)*<br>4. [`RULES.md`](RULES.md) *(Rules R-203, R-208, R-219)*<br>5. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-219** (Mandatory pre-flight discovery via `orchestrator_capabilities` or provider API; workload-strength matching; model commit disclosure), **R-208** (Preserve human author identity), **R-173** (Workspace directory sandboxing), **R-228** (OWASP Agentic AI least agency) |
| **Prohibited Actions** | ❌ Hardcoding model IDs without querying live orchestrator capabilities.<br>❌ Attempting to delegate tasks to disabled or constrained provider instances.<br>❌ Assigning high-reasoning models to mechanical styling edits, or low-tier models to formal concurrency proofs.<br>❌ Erasing human contributor identities in favor of AI model names in Git history. |
| **Mandatory Verification** | 1. Discovery Verification: Pre-flight capability scan successfully evaluated active providers.<br>2. Strength Alignment: Concurrency/security tasks routed to Reasoning tier; refactors to Architectural tier; tests to High-Throughput tier.<br>3. Clean Execution: All subagent delegate tasks completed with Exit Code 0.<br>4. Commit Attribution: Git commit message contains verified model and human co-authorship trailers. |
 
---

### Archetype 23: MCP Server, A2A Agent Interoperability & Agentic AI Systems

*Building Model Context Protocol (MCP) tool servers, Agent2Agent (A2A) peer services, LLM gateways, RAG pipelines, or hardening autonomous agentic workflows against OWASP ASI01–ASI10 & AST10.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/mcp-a2a-protocols.md`](agents/mcp-a2a-protocols.md) *(MCP 2026 Stateless Streamable HTTP, OAuth 2.1 + RFC 8707, A2A Agent Cards)*<br>2. [`sections/ai-ml/llm-integration.md`](sections/ai-ml/llm-integration.md) *(LLM Gateway, structured outputs, evals, OTel GenAI telemetry)*<br>3. [`security.md`](security.md) *(Section 3: OWASP Agentic ASI01–ASI10 & AST10)*<br>4. [`RULES.md`](RULES.md) *(Section 18: R-228, R-229, R-232, R-233, R-234, R-235)*<br>5. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-060** (Strict tool argument schema validation), **R-078** (Prompt injection defense & untrusted output quarantine), **R-151** (OpenTelemetry GenAI semantic conventions), **R-228** (OWASP Agentic least agency & tool sandboxing), **R-229** (Stateless MCP Streamable HTTP & OAuth 2.1 RFC 8707 audience scoping), **R-232** (Fail-closed exception handling), **R-235** (MCP & model supply chain provenance) |
| **Prohibited Actions** | ❌ Exposing generic raw-SQL or arbitrary shell execution tools over remote MCP endpoints.<br>❌ Passing through ambient broad user JWTs without RFC 8707 `resource`/`aud` validation.<br>❌ Pinning MCP servers to stateful in-memory local sessions behind multi-replica load balancers.<br>❌ Concatenating untrusted RAG/tool output raw into privileged system instructions.<br>❌ Allowing unbounded A2A agent recursion without hop limits or cost/time ceilings. |
| **Mandatory Verification** | 1. AuthZ Contract Test: Token with mismatched `aud` or missing scope rejected fail-closed (`401`/`403`).<br>2. Schema Fuzzing: Malformed/extra tool parameters rejected by strict Zod/Pydantic schemas.<br>3. Stateless Replay Test: Identical MCP requests succeed across independent stateless worker instances.<br>4. Telemetry Audit: Verify OTel `gen_ai.*` spans emitted with scrubbed secrets and propagated `traceparent`. |

---

### Archetype 24: Pre-Code Discovery, Codebase Forensics & Architecture Review (`/how`, `/why`, `/interrogate`, `/architect`)

*Investigating unfamiliar subsystems, tracing execution paths, verifying Chesterton's Fence via git archaeology, grilling ambiguous product specs, and locking down module boundaries before writing code.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/code-forensics-interrogation.md`](agents/code-forensics-interrogation.md) *(`/how`, `/why`, `/interrogate`, `/architect`, `file-pr`, failed-theory cleanup)*<br>2. [`agents/unified-agent-stacks.md`](agents/unified-agent-stacks.md) *(`gstack` scope modes, `superpowers` two-stage review, `compound-engineering` loop)*<br>3. [`sections/architecture-foundations/software-design-craft.md`](sections/architecture-foundations/software-design-craft.md) *(Ousterhout deep modules, Beck Tidy First, Hyrum's Law)*<br>4. [`decisions.md`](decisions.md) *(Trade-off matrices)* |
| **Key Invariant Rules** | **R-003** (Zero unverified assumptions), **R-236** (Deep modules over shallow wrappers), **R-245** (Chesterton's Fence git archaeology before deletion), **R-248** (Two-stage review: spec compliance before code quality), **R-249** (Explicit scope mode & problem-first PR narrative), **R-250** (Compound lessons into repo memory) |
| **Prohibited Actions** | ❌ Editing source files during read-only `/how` or `/why` forensics.<br>❌ Deleting guards, locks, or shims without checking `git log -S` / `git blame -w -C -C`.<br>❌ Writing implementation bodies before settling types, boundaries, and explicit scope mode.<br>❌ Submitting PRs that list raw modified files instead of explaining the problem and CLI proof. |
| **Mandatory Verification** | 1. Trace Brief: Exact file paths + line numbers mapped from ingress to storage sink.<br>2. Archaeology Proof: Relevant commit SHAs cited when altering/removing legacy guards.<br>3. Scope & Spec Sign-off: Explicit scope mode declared and 6 forcing questions answered.<br>4. Clean Tree: `git status --short` confirms zero edits during read-only discovery phase. |

---

### Archetype 25: Legacy System Modernization, Safe Refactoring & Architectural Fitness

*Modernizing untested legacy codebases, separating structural tidying from behavioral changes, replacing brittle mocks with characterization tests, migrating via Strangler Fig / Branch by Abstraction, and adding CI fitness functions.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`sections/architecture-foundations/software-design-craft.md`](sections/architecture-foundations/software-design-craft.md) *(Feathers characterization tests & seams, Beck Tidy First, Fowler Strangler Fig & Mikado Method)*<br>2. [`sections/architecture-foundations/evolutionary-delivery-architecture.md`](sections/architecture-foundations/evolutionary-delivery-architecture.md) *(Automated architectural fitness functions, connascence, DORA)*<br>3. [`agents/blast-radius-verification.md`](agents/blast-radius-verification.md) *(Caller & contract blast-radius check)*<br>4. [`agents/code-forensics-interrogation.md`](agents/code-forensics-interrogation.md) *(Chesterton's Fence & failed-theory cleanup)* |
| **Key Invariant Rules** | **R-015** (Surgical diff discipline), **R-236** (Deep modules), **R-237** (Separate structural tidying commits from behavioral commits), **R-239** (Characterization tests before legacy edits), **R-240** (Test public behavior, not internal mocks), **R-244** (Automated architectural fitness functions), **R-246** (Failed-theory diff cleanup), **R-247** (Git worktree isolation) |
| **Prohibited Actions** | ❌ Mixing structural refactoring and behavioral bug fixes in the same commit.<br>❌ Editing untested legacy functions without first writing passing characterization tests.<br>❌ Attempting a big-bang rewrite instead of Strangler Fig or Branch by Abstraction.<br>❌ Writing brittle change-detector tests tightly coupled to private method call order. |
| **Mandatory Verification** | 1. Characterization Baseline: New characterization tests pass on unmodified legacy code (Exit Code 0).<br>2. Commit Separation: `git log --stat` confirms structural tidying commit(s) separated from behavioral commit(s).<br>3. Fitness Gate: Layer/boundary/API compatibility fitness check passes in CI.<br>4. Full Regression: Complete test suite green with zero weakened assertions (`R-011`). |

---

### Archetype 26: Kubernetes Cluster Forensics, Auditing & SRE Operations (`kstack`)

*Diagnosing live Kubernetes outages, CrashLoopBackOff/OOMKilled pods, RBAC/Pod Security posture, NetworkPolicies, resource right-sizing/FinOps cost audits, deprecated API scans, and distributed reliability reviews.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`sections/devops-infrastructure/kstack-cluster-operations.md`](sections/devops-infrastructure/kstack-cluster-operations.md) *(Read-only `/cluster-status`, `/investigate`, 4-pillar audits, zero-leak `/cleanup`)*<br>2. [`sections/architecture-foundations/distributed-systems-reliability.md`](sections/architecture-foundations/distributed-systems-reliability.md) *(Bulkheads, load shedding, retry budgets, SLI/SLO error budgets, Transactional Outbox)*<br>3. [`sections/devops-infrastructure/kubernetes-cloud.md`](sections/devops-infrastructure/kubernetes-cloud.md) *(K8s manifests, PDBs, HPA, securityContext)*<br>4. [`workflows/incident-response.md`](workflows/incident-response.md) *(SEV triage & blameless postmortems)* |
| **Key Invariant Rules** | **R-153**–**R-162** (Deployment & infrastructure resilience), **R-200** (Human confirmation for mutating/destructive prod actions), **R-232** (Fail-closed defaults), **R-241** (Transactional Outbox / zero dual-writes), **R-242** (Bulkheads, load shedding & retry budgets), **R-243** (SLI/SLO error budgets & burn-rate alerts) |
| **Prohibited Actions** | ❌ Running `kubectl` without first verifying `kubectl config current-context`.<br>❌ Deleting crashing pods before capturing `describe`, Warning `events`, and `--previous` logs.<br>❌ Leaving ephemeral debug pods/jobs running after troubleshooting (must run `/cleanup`).<br>❌ Running mutating cluster patches or `--profile=sysadmin` shells without operator confirmation (`R-200`). |
| **Mandatory Verification** | 1. Context Confirmation: `kubectl config current-context` recorded in forensic log.<br>2. Correlated Evidence: Pod conditions, Warning events, `--previous` logs, metrics, and rollout history correlated.<br>3. Audit Report: Security (RBAC/PSS), NetworkPolicies, Resource requests/limits, and Pluto/Trivy findings documented.<br>4. Zero-Leak Check: `kubectl get all -A -l app.kubernetes.io/managed-by=devskill-debug` returns empty. |

---

### Archetype 27: Universal Frontend Design Systems, Multi-Framework Web UI & Styling

*Designing or building production web UIs, design systems, and token architectures across React 19.2 / Next.js 16, Vue 3.5 / Nuxt 4, Svelte 5 / SvelteKit 2, Angular 19/20 Zoneless, Astro 5 Server Islands, SolidJS / SolidStart, and Tailwind CSS v4.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`FRONTEND.md`](FRONTEND.md) *(Universal Frontend Constitution & Framework Selection Matrix)*<br>2. [`sections/frontend/design-systems-ui-craft.md`](sections/frontend/design-systems-ui-craft.md) *(OKLCH Tokens, Modern CSS `@layer`/`@container`/Popover/View Transitions, Headless Primitives, Anti-Slop Rubric)*<br>3. Target Framework Guide in [`frameworks/frontend/`](frameworks/frontend/) (`react.md`, `nextjs.md`, `vue-nuxt.md`, `sveltekit.md`, `angular.md`, `astro.md`, `solidjs.md`, `tailwindcss.md`)<br>4. [`sections/frontend/accessibility.md`](sections/frontend/accessibility.md) & [`sections/frontend/web-performance.md`](sections/frontend/web-performance.md) |
| **Key Invariant Rules** | **R-129**–**R-141** (Frontend, a11y & Core Web Vitals), **R-251** (Semantic design tokens & zero-slop UI craft), **R-252** (Web platform first & zero-JS default), **R-253** (Framework-native reactivity & zero SSR request leaks), **R-259** (Tailwind CSS v4 CSS-first tokenization), **R-260** (Frontend security hardening) |
| **Prohibited Actions** | ❌ Hardcoding hex colors, magic pixels, or dynamic Tailwind template strings (`bg-${color}-500`).<br>❌ Storing session JWTs/tokens in `localStorage` or duplicating remote server data into client stores.<br>❌ Declaring mutable module-scoped user/request singletons on SSR servers.<br>❌ Shipping unverified UIs with missing focus rings, `axe-core` WCAG 2.2 AA violations, or horizontal overflow. |
| **Mandatory Verification** | 1. Type & Lint: Strict framework checker (`tsc --noEmit` / `svelte-check` / `astro check` / `ng build`) exits `0`.<br>2. Accessibility & E2E: Playwright + `axe-core` verifies 0 WCAG 2.2 AA violations and 0 console/network errors.<br>3. Performance Budget: Lighthouse Performance ≥ 90, LCP ≤ 2.5s, INP ≤ 200ms, CLS ≤ 0.1.<br>4. Responsive Check: Visual layout verified at 320px, 768px, and 1280px with dark mode & reduced motion. |

---

### Archetype 28: Cross-Platform & Native Mobile Engineering (Flutter, React Native/Expo, Android Kotlin/Compose, iOS SwiftUI)

*Building production mobile applications using Flutter 3.35+ (Impeller/Riverpod 3), React Native 0.79–0.81+ New Architecture / Expo SDK 53–54+, Native Android (Kotlin 2.x + Jetpack Compose), or Native iOS (Swift 6 + SwiftUI).*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. Target mobile guide: choose exactly one of [`frameworks/mobile/flutter.md`](frameworks/mobile/flutter.md), [`frameworks/mobile/react-native-expo.md`](frameworks/mobile/react-native-expo.md), [`frameworks/mobile/android-kotlin-compose.md`](frameworks/mobile/android-kotlin-compose.md), or [`frameworks/mobile/ios-swiftui.md`](frameworks/mobile/ios-swiftui.md)<br>2. [`security.md`](security.md) *(device secrets, transport security, OAuth PKCE)*<br>3. [`RULES.md`](RULES.md) *(R-256–R-258 and R-064)*<br>4. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-064** (Zero hardcoded keys; Keychain/KeyStore only), **R-256** (Flutter Impeller, Riverpod 3 `Ref.mounted` & `Isolate.run`), **R-257** (React Native New Architecture, Reanimated UI-thread & FlashList), **R-258** (Swift 6 `@MainActor`/Sendable & Kotlin `collectAsStateWithLifecycle`) |
| **Prohibited Actions** | ❌ Storing auth tokens or database encryption keys in `SharedPreferences`, `UserDefaults`, or `AsyncStorage`.<br>❌ Blocking the UI thread with heavy JSON parsing, image processing, or JS-thread animations.<br>❌ Using unbounded `ScrollView`/`Column` for large lists or ignoring async lifecycle cancellation (`Ref.mounted`, `.task`, `collectAsStateWithLifecycle`).<br>❌ Shipping release binaries without obfuscation/R8/symbol uploads or running `expo-doctor` / `flutter analyze`. |
| **Mandatory Verification** | 1. Static Gate: `flutter analyze` / `npx expo-doctor && tsc --noEmit` / `./gradlew lint` / `xcodebuild` Swift 6 clean (Exit `0`).<br>2. Automated Tests: Unit + Widget/Component + Golden/Snapshot + E2E (Maestro / Integration / XCUITest) pass.<br>3. Frame & Startup Profile: 60/120fps verified in release/profile build with zero frame drops > 16ms.<br>4. Security Audit: Confirm zero plaintext credentials on device storage and valid Universal/App Links. |

---

### Archetype 29: Complex Multi-Requirement Delivery, Long-Horizon Execution & Context Engineering

*Executing complex, detail-dense, or multi-session tasks (≥ 4 requirements, cross-cutting constraints, strict negative rules) without silent requirement omission, Context Rot, checklist tampering, or premature happy-path completion.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/zero-missed-requirements.md`](agents/zero-missed-requirements.md) *(6-Layer Anti-Omission Architecture, frozen JSON ledger, SatisFix deviation check, attention recitation, context hygiene)*<br>2. [`agents/unified-agent-stacks.md`](agents/unified-agent-stacks.md) *(Two-stage review, worktree isolation, compound engineering)*<br>3. [`MISTAKES.md`](MISTAKES.md) *(Failure modes #31–#36: Silent Omission, Premature Victory, Checklist Tampering, Specification Satisficing)*<br>4. [`RULES.md`](RULES.md) *(Section 21: R-261 to R-266; R-248 Two-Stage Review)*<br>5. Target domain/framework guide for the implementation slice |
| **Key Invariant Rules** | **R-248** (Two-stage review: spec compliance before code quality), **R-261** (Frozen atomic JSON requirement ledger with SHA-256 `spec_hash`), **R-262** (Single-slice incremental execution), **R-263** (Attention recitation & Context Rot hygiene), **R-264** (Proof-bound Default-FAIL completion gate), **R-265** (Fresh-context read-only evaluator audit), **R-266** (Objective-aligned deviation elicitation against specification satisficing) |
| **Prohibited Actions** | ❌ Holding ≥ 4 requirements solely in chat prose or mutable Markdown checkboxes.<br>❌ Editing, weakening, or deleting frozen requirements without `--amend --reason`.<br>❌ Flipping `passes: true` without concrete command, `exit_code == 0`, and non-empty observed evidence.<br>❌ Flooding context with > 150-line raw logs or loading > 5 unrelated DevSkill guides.<br>❌ Declaring completion while `req-ledger.py gate --require-frozen` exits non-zero. |
| **Mandatory Verification** | 1. Frozen Spec Contract: `python3 scripts/req-ledger.py status .devskill/requirements.json --json` shows `frozen: true` and `integrity_errors: []`.<br>2. Milestone Recitation: `python3 scripts/req-ledger.py recite .devskill/requirements.json` confirms all `negative` constraints respected.<br>3. SatisFix & Fresh-Context Audit: Run `python3 scripts/req-ledger.py audit-prompt .devskill/requirements.json` and verify every `REQ-001..REQ-NNN` against `git diff` and execution logs.<br>4. Mechanical Gate: `python3 scripts/req-ledger.py gate .devskill/requirements.json --require-frozen` exits `0`. |

---

### Archetype 30: Production Agentic Harness Engineering, Zero-Trust Containment & SDLC Governance

*Designing, deploying, or auditing production AI coding harnesses, deterministic blueprint factories, neuro-symbolic verification stacks, microVM/sandbox containment, autonomous SRE safety bounds, and token portfolio FinOps.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/agentic-sdlc-harness-architecture.md`](agents/agentic-sdlc-harness-architecture.md) *(5-layer architecture, Factored POMDP, Twin Absence, MAST & Static Claim Plane, 5-tier verification, microVMs, TNR SRE, FinOps)*<br>2. [`agents/zero-missed-requirements.md`](agents/zero-missed-requirements.md) *(Living Specs, protected blocks, SatisFix, structural compaction)*<br>3. [`agents/mcp-a2a-protocols.md`](agents/mcp-a2a-protocols.md) *(MCP Policy Gateway, OAuth 2.1 + RFC 8707, A2A)*<br>4. [`security.md`](security.md) *(OWASP Top 10:2025 + Agentic ASI01–ASI10 + supply chain)*<br>5. [`RULES.md`](RULES.md) *(Section 22: R-267 to R-272; R-228, R-229)* |
| **Key Invariant Rules** | **R-228** (OWASP Agentic least agency), **R-229** (MCP OAuth 2.1 + RFC 8707), **R-267** (Deterministic non-LLM control plane), **R-268** (Minimal single-agent & read-parallel topology over swarms), **R-269** (Mutation/PBT/hybrid SAST & regression preservation), **R-270** (MicroVM/OS sandboxing, host-proxy secrets, SPIFFE/WIMSE, rule-file peer review), **R-271** (Read-only SRE & Transactional No-Regression), **R-272** (Token portfolio FinOps & human merge explainability) |
| **Prohibited Actions** | ❌ Enforcing authorization, scope locks, or retry caps solely via LLM prompts.<br>❌ Deploying uncoordinated peer-agent swarms, > 4 sequential handoffs, or concurrent shared-filesystem writers.<br>❌ Placing standing API/DB/Git secrets inside agent sandbox memory or skipping peer review on `.mcp.json` / `AGENTS.md` / `SKILL.md` diffs.<br>❌ Granting AI SRE agents unsupervised production write authority without deterministic undo operators (`TNR`).<br>❌ Relying solely on LLM-generated coverage tests or functional checks without regression/mutation/SAST gates. |
| **Mandatory Verification** | 1. Control-Plane Enforcement: Deterministic phase gates, turn/retry caps, and worktree/Claim-Plane locks verified in non-LLM code.<br>2. Isolation & Egress Audit: Local OS sandbox (`srt`) or Firecracker/Kata v4.3+ microVM verified with default-deny egress and zero in-sandbox credentials.<br>3. Neuro-Symbolic Gate: 100% pass-to-pass regressions + mutation/PBT tests + SAST (`CodeQL`/`Semgrep`) pass cleanly.<br>4. Governance & FinOps: Tiered model routing active, Living Spec + audit logs persisted, and human merge explainability enforced. |

---

### Archetype 31: Desktop & Terminal Frontend Engineering (Tauri v2, Electron 33+, Ratatui, Bubble Tea, Textual)

*Building production cross-platform desktop applications (Tauri v2, Electron 33+) or high-performance Terminal User Interfaces (Ratatui, Bubble Tea, Textual).*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`FRONTEND.md`](FRONTEND.md) *(multi-surface design guidance)*<br>2. Target Desktop/TUI guide: choose exactly one of [`frameworks/desktop/tauri.md`](frameworks/desktop/tauri.md), [`frameworks/desktop/electron.md`](frameworks/desktop/electron.md), or [`frameworks/tui/terminal-ui.md`](frameworks/tui/terminal-ui.md)<br>3. [`RULES.md`](RULES.md) *(R-273, R-274, R-060, R-064, R-251)*<br>4. [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) |
| **Key Invariant Rules** | **R-060** (Principle of least privilege), **R-064** (Zero hardcoded secrets; OS keyring/Keychain only), **R-251** (Semantic design tokens & UI craft), **R-273** (Desktop client security, IPC isolation & capability scoping), **R-274** (Terminal UI event loop, render diffing & terminal hygiene) |
| **Prohibited Actions** | ❌ Enabling `nodeIntegration: true` or disabling `contextIsolation` / `sandbox` in Electron.<br>❌ Using wildcard permissions (`"permissions": ["*"]`) in Tauri v2 capabilities.<br>❌ Blocking UI/event threads with synchronous file/CPU operations.<br>❌ Leaving terminal in raw mode upon panic or crash without an un-raw restoration hook.<br>❌ Rendering unsanitized external strings containing raw ANSI escape sequences. |
| **Mandatory Verification** | 1. Static Gate: `cargo clippy --all-targets -- -D warnings` (Tauri/Ratatui), `tsc --noEmit` (Electron), or `go vet` (Bubble Tea) exits `0`.<br>2. Security & Capability Audit: Confirm strict capability scoping in `capabilities/*.json` or hardened Electron webPreferences.<br>3. Frame & Idle Efficiency: Verify 60 FPS rendering and < 1% idle CPU in TUI/desktop monitor.<br>4. Teardown & Lifecycle Test: Verify clean exit and cooked-mode terminal restoration across `SIGINT` / panic. |

---

### Archetype 32: Live Browser Dogfooding, Visual QA & Screenshot Regression Auditing

*Conducting end-to-end browser dogfooding, visual QA, screenshot regression audits, and synthesizing automated Playwright regression specs.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/browser-qa-dogfooding.md`](agents/browser-qa-dogfooding.md) *(Dogfooding loop, console/network taps, multi-viewport audit, regression synthesis)*<br>2. [`FRONTEND.md`](FRONTEND.md) *(Universal Frontend Constitution & Core Web Vitals)*<br>3. [`sections/testing-qa/e2e-playwright.md`](sections/testing-qa/e2e-playwright.md) *(Playwright selectors, test fixtures, trace debugging)*<br>4. [`RULES.md`](RULES.md) *(Section 24: R-275; Section 9: R-129–R-141; R-202, R-251)* |
| **Key Invariant Rules** | **R-131** (Core Web Vitals budgets), **R-202** (Real execution over conversational claims), **R-251** (Design tokens & zero-slop UI craft), **R-275** (Autonomous browser dogfooding & visual QA verification) |
| **Prohibited Actions** | ❌ Declaring frontend work complete based solely on unit/component tests in jsdom.<br>❌ Ignoring 4xx/5xx network errors, asset 404s, or browser console exceptions.<br>❌ Testing exclusively on desktop screens without mobile viewport (320px/390px) verification.<br>❌ Using arbitrary sleep timeouts (`waitForTimeout`) instead of deterministic state assertions. |
| **Mandatory Verification** | 1. Real Browser Traversal: Core user journey executed in real browser/headless context.<br>2. Telemetry Cleanliness: Zero uncaught exceptions in console stream and zero failed network requests.<br>3. Viewport & Layout Audit: Desktop (1280px) and Mobile (390px) screenshots captured with zero horizontal overflow.<br>4. Regression Synthesis: Discovered bugs codified into a passing Playwright `.spec.ts` test. |

---

### Archetype 33: Agent Skill Engineering, Progressive Disclosure & Evaluation Benchmarks

*Authoring, evaluating, benchmark testing, and validating Agent Skills according to agentskills.io and AAIF AGENTS.md standards.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/skill-creator-evaluator.md`](agents/skill-creator-evaluator.md) *(agentskills.io format, YAML frontmatter, progressive disclosure, evaluation design)*<br>2. [`agents/compound-engineering-knowledge.md`](agents/compound-engineering-knowledge.md) *(Institutional memory compounding, docs/solutions/ schema)*<br>3. [`specs.md`](specs.md) *(7-section document standard, repository taxonomy)*<br>4. [`RULES.md`](RULES.md) *(Section 24: R-276, R-277; Section 14: R-181, R-190)* |
| **Key Invariant Rules** | **R-181** (Zero conversational slop in prompt rules), **R-190** (Deterministic routing matrix compliance), **R-276** (Standardized agent skill authoring & progressive disclosure), **R-277** (Modular solution compounding & institutional memory architecture) |
| **Prohibited Actions** | ❌ Authoring skills with conversational fluff, pleasantries, or generic advice.<br>❌ Exceeding 500 lines in root `SKILL.md` (must offload deep references to `references/`).<br>❌ Claiming measured model behavior or cross-model compatibility without task-specific evaluation results and lint/format validation.<br>❌ Omitting explicit failure modes, negative constraints, and verification checklists. |
| **Verification** | 1. Syntax & Frontmatter: Validate YAML frontmatter with `name` and `description`.<br>2. Line Audit: Keep root `SKILL.md` under 500 lines.<br>3. Repository Quality: Run `python3 scripts/validate-skill.py` and report its exit code.<br>4. Behavioral Evaluation: If making model-behavior claims, run a task-specific eval against named model/harness versions and retain results. If no model runner is available, label behavioral performance UNVERIFIED; this repository does not ship a model-eval runner or benchmark results. |

### Archetype 34: Autonomous Software Factory & End-to-End Automated Production Pipeline

*Building, operating, or auditing a fully automated spec-to-production software factory (intake → isolated sandbox & Golden Path → bounded convergence → Holdout Scenarios & Digital Twin Universe → SBOM/SLSA/Cosign supply chain → GitOps progressive delivery & auto-rollback).*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`agents/software-factory.md`](agents/software-factory.md) *(6-stage assembly line, L1–L5 autonomy spectrum, Holdout Scenarios, Digital Twin Universe, `factory.yaml`, governance boundaries)*<br>2. [`pipelines/software-factory-pipeline.md`](pipelines/software-factory-pipeline.md) *(Universal CI/CD, SBOM/SLSA/Cosign supply chain, OPA Policy-as-Code, GitOps Canary & auto-rollback)*<br>3. [`agents/zero-missed-requirements.md`](agents/zero-missed-requirements.md) *(Frozen JSON spec ledger & SatisFix deviation audit)*<br>4. [`agents/agentic-sdlc-harness-architecture.md`](agents/agentic-sdlc-harness-architecture.md) *(Deterministic control plane, microVM isolation, TNR SRE)*<br>5. [`RULES.md`](RULES.md) *(Section 25 & 26: R-278 to R-282; R-261–R-272)* |
| **Key Invariant Rules** | **R-267** (Deterministic non-LLM control plane), **R-270** (MicroVM/OS sandbox & host-proxy secrets), **R-271** (TNR auto-rollback safety), **R-278** (Executable spec-to-production factory pipeline), **R-279** (Holdout scenario isolation & Digital Twin Universe), **R-280** (SBOM/SLSA provenance, Cosign signing, Policy-as-Code & GitOps progressive delivery), **R-281** (Evergreen guidance), **R-282** (Manifest-first & live LTS version resolution) |
| **Prohibited Actions** | ❌ Auto-merging or deploying based solely on unit tests visible to or authored by the builder agent.<br>❌ Running unbounded CI retry loops (> 3 attempts) or giving builder sandboxes live third-party credentials.<br>❌ Shipping container images without immutable `@sha256` digests, SBOM, SLSA provenance, and cryptographic signatures.<br>❌ Hardcoding stale runtime/framework/action versions instead of reading repo manifests or verifying current official LTS releases.<br>❌ Bypassing Policy-as-Code or human governance on auth, migrations, IAM, billing, or harness-config diffs. |
| **Mandatory Verification** | 1. Spec & Ledger Gate: `python3 scripts/req-ledger.py gate .devskill/requirements.json --require-frozen` exits `0`.<br>2. Golden Path & Isolation Gate: Repo deterministic `install-frozen`, `lint`, `typecheck`, `test-unit`, `test-integration`, and `build` pass inside clean sandbox.<br>3. Evaluation Wall: Isolated Holdout Scenarios pass against Digital Twin Universe (DTU) with zero regressions.<br>4. Supply Chain & Rollout Gate: SBOM + SLSA + Cosign signature + OPA admission pass; GitOps Canary auto-rollback tested against simulated SLO breach. |


### Archetype 35: Open-Source Contribution & Upstream Pull Request

*Changing a repository the user does not own and proposing it upstream: issue triage, fork workflow, the project's conventions, DCO/CLA, changelog fragments, PR template, CI and maintainer review until merged.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`workflows/open-source-contribution.md`](workflows/open-source-contribution.md) *(contribution profile, issue-first, AI policy, fork workflow, pre-submit checklist)*<br>2. [`workflows/git-branching-pr.md`](workflows/git-branching-pr.md) *(branching and commit hygiene)*<br>3. [`workflows/pr-lifecycle-babysitting.md`](workflows/pr-lifecycle-babysitting.md) *(CI and review until merged)*<br>4. [`workflows/code-review-standards.md`](workflows/code-review-standards.md) *(self-review before submitting)* |
| **Key Invariant Rules** | **R-287** (Upstream contribution conformance), **R-284** (Completion before stopping), **R-286** (Pre-existing failure proof), **R-015** (Surgical diffs) |
| **Prohibited Actions** | ❌ Opening a PR, issue or comment without the user's approval.<br>❌ Submitting to a project whose policy bans AI-generated contributions.<br>❌ Reformatting, dependency bumps or unrelated fixes in the same PR.<br>❌ Signing the DCO or a CLA on the user's behalf.<br>❌ Public issues for undisclosed security vulnerabilities. |
| **Mandatory Verification** | 1. Every CI command that applies, run locally, exit `0`.<br>2. Regression test fails on the upstream default branch and passes with the change.<br>3. `git diff --stat upstream/<default>...HEAD` lists only intended files.<br>4. Pre-submit checklist in `workflows/open-source-contribution.md` §8 complete. |

---

### Archetype 36: Whole Application Build to Completion

*Building a complete application, service or tool from a description: spec and ledger, scaffold with quality tools, vertical slices with real data paths, hardening, and the completion gate with a fresh-clone test.*

| Dimension | Specification |
|---|---|
| **Mandatory Reading List (In Order)** | 1. [`workflows/app-delivery-to-completion.md`](workflows/app-delivery-to-completion.md) *(vertical slices, real-app requirements, completion gate)*<br>2. [`workflows/spec-driven-development.md`](workflows/spec-driven-development.md) *(spec, clarify, plan, tasks)*<br>3. [`agents/zero-missed-requirements.md`](agents/zero-missed-requirements.md) *(frozen ledger and gate)*<br>4. [`decisions.md`](decisions.md) *(stack selection)*<br>5. [`workflows/session-handoff.md`](workflows/session-handoff.md) *(multi-session continuity)* |
| **Key Invariant Rules** | **R-288** (Whole-app completion gate), **R-284** (Completion before stopping), **R-285** (Observed working behavior), **R-002** (Zero mock data), **R-282** (Live version resolution) |
| **Prohibited Actions** | ❌ Reporting a scaffold or partial feature set as the app.<br>❌ Hardcoded or mock data in application paths.<br>❌ Postponing auth, validation or migrations to "later".<br>❌ Stopping on one blocked feature while others are unblocked. |
| **Mandatory Verification** | 1. `python3 scripts/req-ledger.py gate .devskill/requirements.json --require-frozen` exits `0`.<br>2. Lint, types, all test suites and the production build exit `0`.<br>3. Fresh-clone test: a new clone set up only from the README installs, migrates, runs and passes tests.<br>4. `python3 scripts/done-gate.py run` exits `0` when configured. |
---

## 4. Conflict Resolution Protocol

If two guides or rules appear to conflict in a specific context:
1. **Security & Data Integrity ALWAYS Wins**: `RULES.md` and `security.md` override any framework-specific convenience.
2. **Standard Library Over Third-Party**: When functionality exists natively in the target runtime (e.g., Node.js `crypto.timingSafeEqual` or Go `net/http`), prefer native implementation over adding an unverified micro-package.
3. **Explicit Typing Over Implicit Inference**: When type inference produces `unknown` or loose types, provide explicit schema parsing.
4. **Escalation**: If a genuine contradiction between project constraints is detected, invoke the **3-Strike Escalation Protocol** in [`AGENT_PROTOCOLS.md`](AGENT_PROTOCOLS.md) Section 7.

<!-- devskill:eof path=ROUTING.md read-check=1d1107 -->
