# ⚖️ Technology Selection & Architectural Decision Matrix (`decisions.md`)

> **Objective**: Replace arbitrary, hype-driven choices with explicit, trade-off-driven decisions. This file gives a repeatable decision method (Section 0), then decision trees and trade-off tables for the choices that recur in most projects. Every tree states its criteria and when to avoid each option.
>
> **How to read the trees**: they encode *defaults and the conditions that override them*, not universal truths. An existing codebase, an existing team skill set, or an explicit user instruction outranks every default here. Product names are examples of a category; versions are deliberately omitted — resolve the current stable/LTS release from the project manifest or the vendor's release page before pinning anything (`R-281`, `R-282`).

---

## 0. Decision Method (Use This Before Any Tree)

A decision tree only answers "which option fits these conditions". The method below establishes what the conditions actually are, how much rigor the decision deserves, and how it is recorded so it can be revisited.

### 0.1 The Eight Steps

| Step | Question | Output |
|---|---|---|
| 1. Requirements | What must the system do, and to what measurable level (latency, throughput, availability, data volume, compliance)? | 3–7 quality attributes with numbers or explicit "unknown" |
| 2. Constraints | What is already fixed? (existing code, team skills, budget, deadline, hosting contract, data residency, licensing) | List of non-negotiables; options violating one are eliminated, not scored |
| 3. Options | What are 2–4 genuinely different approaches, including "do nothing" and "use what is already in the repo"? | Short option list |
| 4. Score | How does each surviving option rate against weighted criteria? | Weighted matrix (0.3) |
| 5. Reversibility | Is this a one-way or two-way door? | Rigor level (0.4) |
| 6. Cost of delay | What does waiting a week to decide cost versus deciding wrongly today? | Decide now / spike first / defer |
| 7. Record | Why was this chosen, and what was rejected? | ADR (0.6) |
| 8. Revisit triggers | Which observable facts would make this decision wrong? | Triggers written into the ADR (0.7) |

**Rule of elimination before scoring**: a hard constraint is binary. If the system must run on-premises, a managed-only service is out regardless of how well it scores elsewhere. Scoring options that cannot be chosen wastes effort and produces misleading totals.

**Rule of the existing stack**: when working inside an existing project, the first option is always "what the project already uses". A second database, a second HTTP client, or a second state library needs a reason that the existing one demonstrably cannot satisfy — each additional technology adds upgrade, security-patching, and onboarding cost for the life of the project.

### 0.2 Requirements: Ask for Numbers, Record Unknowns

Vague requirements ("it must scale") cannot discriminate between options. Convert them:

| Vague | Usable |
|---|---|
| "Fast" | p95 API latency target under expected load; page LCP target on a mid-range phone |
| "Scalable" | Expected requests/sec and data size at launch and at 12 months; peak-to-average ratio |
| "Reliable" | Availability SLO and what users lose during an outage (see [`distributed-systems-reliability.md`](sections/architecture-foundations/distributed-systems-reliability.md)) |
| "Secure" | Data classification, regulatory regime, tenant isolation requirement |
| "Cheap" | Monthly budget ceiling and who operates it (engineer time is usually the larger cost) |

If the user cannot supply a number, write "unknown" and choose the option that is cheapest to change later. Do not invent a scale requirement to justify a more complex option.

### 0.3 Weighted Scoring Matrix (Worked Example)

Use a matrix when two or more options survive elimination and the choice is not obvious. Weights sum to 100 and are agreed *before* scoring; scores are 1 (poor) to 5 (excellent). The example chooses a compute platform for a small team shipping a web API.

| Criterion | Weight | Managed PaaS | Kubernetes | Serverless functions |
|---|---:|---:|---:|---:|
| Team familiarity | 25 | 4 | 2 | 3 |
| Operational burden (5 = least) | 25 | 5 | 1 | 4 |
| Fit to hard requirements | 20 | 4 | 5 | 3 |
| Cost at expected scale | 15 | 3 | 4 | 4 |
| Exit cost / reversibility | 15 | 4 | 4 | 2 |
| **Weighted total** (sum of weight x score / 100) | 100 | **4.10** | **2.95** | **3.25** |

Arithmetic for the PaaS column: (25x4 + 25x5 + 20x4 + 15x3 + 15x4) / 100 = 410 / 100 = 4.10.

**Sensitivity check (mandatory)**: change the one or two scores you are least sure of and see whether the winner flips. Here, if the team already operates Kubernetes in production (familiarity 5, operational burden 3), the Kubernetes total becomes (125 + 75 + 100 + 60 + 60) / 100 = 4.20 and it wins. That tells you the decision hinges on *existing operational capability*, which is the fact to verify before committing. If no plausible change flips the result, the decision is robust; if a small change flips it, the options are close and the more reversible one should win.

The matrix is a tool for exposing reasoning, not a calculator that produces truth. The scores are judgments; the value is that the weights and judgments are written down where a reviewer can disagree with a specific cell.

### 0.4 Reversibility: One-Way vs Two-Way Doors

The terminology comes from Jeff Bezos's shareholder letters: a two-way door can be walked back through cheaply; a one-way door cannot. Rigor should be proportional to the cost of reversal, not to how interesting the debate is.

| Door type | Examples | Appropriate process |
|---|---|---|
| **Two-way** (hours to days to reverse) | Internal library choice behind an interface, UI component library, lint rules, cache TTLs, feature-flagged behavior | Decide quickly, one-paragraph note in the PR, move on |
| **Costly two-way** (weeks to reverse) | Web framework, ORM, queue technology, CI system, hosting platform with standard containers | Scoring matrix, short ADR, optional time-boxed spike |
| **One-way** (months, data migration, or contractual) | Primary datastore and data model, public API shape and identifiers, tenancy isolation model, authentication identity model, programming language of the core system, event schema already consumed by others | Full ADR, prototype on the riskiest assumption, explicit sign-off from the user |

Techniques that convert one-way doors into two-way doors, and are often worth more than further analysis:
- Put the choice behind a narrow interface you own (repository/port, storage adapter, LLM client wrapper).
- Keep data in open, exportable formats; prefer wire-compatible standards (SQL, S3 API, OpenTelemetry, OIDC, containers).
- Use the expand/contract pattern for schema and API changes so old and new coexist during migration (see [`schema-migrations.md`](sections/database/schema-migrations.md)).
- Ship behind a feature flag so rollout and rollback are configuration changes (see [`feature-flags.md`](workflows/feature-flags.md)).

### 0.5 Cost of Delay

Deciding has a cost and so does waiting. Compare them explicitly:
- **Decide now** when the door is two-way, or when the team is blocked and the options score within noise of each other. Picking either and proceeding beats another week of analysis.
- **Spike first** when the door is one-way and one unverified assumption dominates the outcome (for example "the ORM can express our reporting queries" or "cold starts stay within the latency budget"). Time-box the spike, define the pass/fail observation before starting, and throw the spike code away.
- **Defer** when the decision is not yet needed and information is still arriving. Deferral is only legitimate if you name the *last responsible moment* — the point after which not deciding starts to block work or remove options — and build so that both options stay open until then.

Failure mode to avoid: treating deferral as free. An undecided tenancy model or identifier scheme tends to get decided implicitly by whichever code is written first.

### 0.6 Record the Decision (ADR Template)

Architecture Decision Records in the widely used format popularized by Michael Nygard are short, immutable once accepted, and superseded rather than edited. Store them in `docs/adr/NNNN-short-title.md` in the project being built (not in this library).

```markdown
# ADR-0007: Use shared-schema multi-tenancy with row-level security

- Status: Accepted (supersedes ADR-0003)
- Date: YYYY-MM-DD
- Deciders: names or roles
- Door type: one-way (data model and isolation boundary)

## Context
What forces are at play: requirements with numbers, constraints, what is unknown.

## Options considered
1. Shared schema + tenant_id + RLS
2. Schema per tenant
3. Database per tenant

## Decision
The option chosen, stated in one or two sentences in active voice.

## Rationale
Why this option; the scoring matrix or the two or three deciding criteria.
Why each rejected option was rejected (one line each).

## Consequences
Positive, negative, and the new obligations this creates
(for example: every query path must set the tenant context; add a CI check).

## Revisit triggers
Observable conditions that reopen this decision
(for example: a customer contract requires physical isolation; one tenant exceeds N% of table rows).

## Verification
The fitness function or test that keeps the decision true in code.
```

An ADR that names no rejected option and no negative consequence is usually a justification written after the fact. The "Verification" line ties the record to an executable check (`R-244`; see [`evolutionary-delivery-architecture.md`](sections/architecture-foundations/evolutionary-delivery-architecture.md)).

### 0.7 Revisit Triggers

Decisions are correct for the conditions under which they were made. Write the triggers down so that revisiting is a response to evidence rather than to fashion:

| Trigger class | Examples |
|---|---|
| Scale | A measured metric crosses a stated threshold (p95 latency, table size, monthly bill, build time) |
| Organization | Team count changes such that independent deploys are now blocked by one another |
| Requirement | New compliance regime, new platform (mobile, offline), new tenant isolation demand |
| Ecosystem | The dependency is deprecated, relicensed, unmaintained, or has an unpatched security issue |
| Friction | The same workaround has been written a third time |

Absent a trigger, "a newer option exists" is not a reason to migrate.

### 0.8 Anti-Patterns in Decision Making

| Anti-pattern | Symptom | Correction |
|---|---|---|
| Resume-driven selection | Option chosen because it is new or interesting | Require a named requirement the incumbent cannot meet |
| Scale cosplay | Architecture sized for traffic the product does not have | Design for roughly one order of magnitude beyond measured need; write the trigger for the next step |
| Single-option "decision" | ADR lists only the chosen technology | List at least one real alternative, including the status quo |
| Averaging away a veto | A hard constraint treated as a low score | Eliminate before scoring (0.1) |
| Sunk-cost continuation | "We already built half of it" | Compare remaining cost of each path, ignoring spent effort |
| Analysis paralysis on a two-way door | Days of debate over a reversible choice | Time-box; pick the more familiar option |
| Silent decision | Choice exists only in code | Record it; the next engineer or agent cannot ask you why |

---

## 1. Architectural Pattern Decision Tree

```
Can one team build, test, and deploy the whole system without blocking itself?
 ├── YES ──► MODULAR MONOLITH (single deployable, enforced module boundaries, in-process calls)
 └── NO  ──► Is there a concrete forcing function for a network boundary?
             (divergent scaling profile, independent deploy cadence for separate teams,
              security/compliance isolation, different runtime or hardware)
              ├── NO  ──► MODULAR MONOLITH (fix build/test speed and module boundaries first)
              └── YES ──► EXTRACT ONLY THE SERVICE(S) THE FORCING FUNCTION NAMES
                          (keep the rest together; async messaging between them where possible)
```

Team size is a signal, not a threshold: a handful of engineers can run several services if they already have the platform, and a large organization can ship a well-modularized monolith. The reliable signals are the forcing functions in the tree.

### Trade-Off Comparison

| Metric | Monolith / Modular Monolith | Microservices | Serverless / Event-Driven |
|---|---|---|---|
| **Operational Complexity** | Low (one pipeline, one database, simple tracing) | High (orchestration, service discovery, distributed tracing, per-service pipelines) | Medium (little server management; vendor coupling, cold starts, harder local emulation) |
| **Development Velocity (Early)** | Fast: refactors are compiler-checked and atomic | Slower: network contracts, versioning, deployment overhead | Fast for event ingestion; slower for complex stateful applications |
| **Data Consistency** | ACID transactions across modules | Eventual consistency (sagas, outbox pattern) | Eventual consistency |
| **Team Autonomy** | Moderate (shared release train unless modules are well isolated) | High (independent deploy per service) | High per function |
| **Choose when** | **Default starting point**; domain boundaries still being discovered | Forcing functions above are present and the team can operate distributed systems | Webhooks, media processing, bursty or scheduled workloads |
| **Avoid when** | Separate teams are provably blocked on one another's releases despite modularization | Boundaries are unclear, or services would still need synchronous cross-service transactions | Long-running or latency-critical stateful workloads; heavy connection-oriented database use without a pooler |

Deep guides: [`microservices-vs-monolith.md`](sections/backend/microservices-vs-monolith.md), [`enterprise-modular-monolith.md`](scaffolding/templates/enterprise-modular-monolith.md), [`ARCHITECTURE.md`](ARCHITECTURE.md).

---

## 2. Database Selection Matrix

```
What is your primary data model & access pattern?
 ├── Relational, ACID, structured, financial, joins            ──► POSTGRESQL (the general-purpose default)
 ├── In-memory, sub-millisecond, session cache, rate limiting  ──► VALKEY / REDIS (as a cache, not the system of record)
 ├── Polymorphic documents, access always by whole document    ──► POSTGRESQL JSONB first; MONGODB if document-native tooling is needed
 ├── Very high write volume, known key-value access patterns   ──► DYNAMODB / SCYLLADB / CASSANDRA
 ├── Vector embeddings, semantic search, RAG                   ──► PGVECTOR (if already on Postgres) or a dedicated vector store
 ├── Time-series, metrics, analytical scans over many rows     ──► TIMESCALEDB / CLICKHOUSE
 └── Embedded, single-node, local-first, edge or CLI           ──► SQLITE
```

**Decision criteria**: (1) do invariants span multiple records (then you need transactions and constraints); (2) are the access patterns known in advance (wide-column and key-value stores require this; relational stores tolerate discovery); (3) who operates it; (4) does the workload read few rows by key or scan many rows by column.

### Deep Dive: PostgreSQL vs Document Stores

| Factor | PostgreSQL (Default) | MongoDB / Document DB |
|---|---|---|
| **Schema Evolution** | Explicit migrations; JSONB columns for the genuinely variable parts | Flexible schema; shape discipline moves into application code and validators |
| **Integrity & Joins** | Foreign keys, constraints, joins, composite indexes | Denormalized embedding; cross-document integrity is the application's job |
| **Ecosystem & Tooling** | Broad (migration tools, ORMs, poolers, extensions such as pgvector) | Mature drivers and ODMs; managed offerings |
| **Choose when** | Relationships and cross-entity invariants matter: commerce, SaaS, finance, multi-tenant apps | Aggregates are read and written whole, with little cross-document querying: content, catalogs, per-user blobs |
| **Avoid when** | Access patterns are fixed key lookups at a write volume a single primary cannot absorb even after partitioning | You need multi-entity transactions, ad-hoc reporting joins, or strict relational integrity |

Adding a second datastore is a costly two-way door at best: it introduces a dual-write problem (see the outbox pattern in [`distributed-systems-reliability.md`](sections/architecture-foundations/distributed-systems-reliability.md)). Exhaust Postgres features (JSONB, full-text search, partitioning, `LISTEN/NOTIFY`, extensions) before adding one.

Deep guides: [`postgresql-mastery.md`](sections/database/postgresql-mastery.md), [`nosql-redis-vector.md`](sections/database/nosql-redis-vector.md), [`schema-migrations.md`](sections/database/schema-migrations.md), [`connection-pooling.md`](sections/database/connection-pooling.md), [`sql.md`](languages/sql.md).

---

## 3. API Paradigm Decision Matrix

```
Who is the consumer and what are the bandwidth/latency requirements?
 ├── Public consumers, web/mobile apps, third-party developers  ──► REST (OpenAPI / JSON)
 ├── Many client types needing different shapes of nested data  ──► GRAPHQL
 ├── Internal service-to-service RPC with strict contracts      ──► gRPC (Protobuf over HTTP/2)
 ├── Fullstack TypeScript monorepo, one team owns both ends     ──► tRPC (or typed server functions)
 ├── Server-to-client push (notifications, token streaming)     ──► SSE
 └── Bidirectional low-latency messaging (chat, collaboration)  ──► WEBSOCKETS
```

### Comparison Matrix

| Protocol | Transport | Type Safety | Choose when | Avoid when |
|---|---|---|---|---|
| **REST (JSON)** | HTTP | Via OpenAPI schema and generated clients | Public or long-lived APIs; HTTP caching matters; unknown consumers | Clients need many round trips to assemble one screen and you control all clients |
| **tRPC** | HTTP/JSON | TypeScript inference end to end | Client and server deploy together from one repo | Non-TypeScript or third-party consumers; independently versioned clients (mobile apps in stores) |
| **gRPC** | HTTP/2, binary Protobuf | Generated from `.proto` | Internal services, streaming, polyglot backends | Direct browser consumers without a proxy layer; teams without schema-registry discipline |
| **GraphQL** | HTTP | Schema-first | Several frontends with divergent data needs; a graph-shaped domain | Simple CRUD with one client; no capacity to manage N+1 queries, query cost limits, and field-level authorization |
| **SSE** | HTTP streaming, server to client | Protocol-independent | One-way updates; works through most proxies; automatic reconnect | Client must send frequent messages on the same channel |
| **WebSocket** | Persistent, bidirectional | Protocol-independent | Chat, presence, collaborative editing | One-way push is sufficient (SSE is simpler to operate and scale) |

Deep guides: [`api-design.md`](sections/backend/api-design.md), [`realtime-websockets-sse.md`](sections/backend/realtime-websockets-sse.md), [`integration-contract.md`](sections/testing-qa/integration-contract.md).

---

## 4. Frontend & Fullstack Framework Selector

```
What are the SEO, performance, and application requirements?
 ├── Content-first site (docs, blog, marketing), little interactivity ──► ASTRO (islands, mostly static)
 ├── Public-facing app needing SEO + rich interactivity               ──► NEXT.JS / NUXT / SVELTEKIT (SSR + streaming)
 ├── Private dashboard or internal tool behind login                  ──► REACT + VITE (SPA) / VUE / ANGULAR
 ├── Small bundle and fine-grained reactivity are primary goals       ──► SVELTEKIT / SOLIDJS
 └── Cross-platform mobile (iOS + Android)                            ──► see Section 16
```

Within a tier the frameworks are close; **the team's existing framework wins** unless a requirement rules it out.

### Trade-Offs: SSR vs SPA

| Criteria | Server-Side Rendering (Next.js / Nuxt / SvelteKit) | Single Page Application (Vite + React/Vue) |
|---|---|---|
| **Initial Page Load** | HTML arrives rendered; less dependent on client CPU | Blank until the bundle downloads and executes; mitigated by code splitting |
| **SEO Indexability** | Content present in the initial HTML | Depends on crawlers executing JavaScript; unreliable for social previews |
| **Hosting** | Needs a server or edge runtime | Static files on any CDN or object store |
| **Secrets** | Server-only code can hold credentials | Everything shipped to the browser is public |
| **Choose when** | Public pages, SEO, slow devices, personalized first paint | Authenticated tools, long sessions, backend already exists in another language |
| **Avoid when** | App is entirely behind login and the team has no capacity to run a Node/edge tier | Landing pages and content that must be indexed or shared |

Deep guides: [`nextjs.md`](frameworks/frontend/nextjs.md), [`react.md`](frameworks/frontend/react.md), [`vue-nuxt.md`](frameworks/frontend/vue-nuxt.md), [`sveltekit.md`](frameworks/frontend/sveltekit.md), [`solidjs.md`](frameworks/frontend/solidjs.md), [`angular.md`](frameworks/frontend/angular.md), [`astro.md`](frameworks/frontend/astro.md), [`tailwindcss.md`](frameworks/frontend/tailwindcss.md), [`web-performance.md`](sections/frontend/web-performance.md), [`accessibility.md`](sections/frontend/accessibility.md), [`FRONTEND.md`](FRONTEND.md).

---

## 5. Backend Framework Decision Engine

```
What is the primary constraint?
 ├── Python ecosystem (AI/ML, data pipelines), typed async APIs     ──► FASTAPI
 ├── Batteries included: admin, ORM, auth, rapid CRUD               ──► DJANGO / LARAVEL
 ├── TypeScript team wanting structure (DI, modules)                ──► NESTJS
 ├── TypeScript, minimal surface, edge/serverless targets           ──► HONO (or EXPRESS for existing Node codebases)
 ├── High concurrency, small memory footprint, simple deploy binary ──► GO (net/http, chi, gin)
 ├── Tight latency/memory budgets, correctness-critical systems     ──► RUST (axum)
 └── Enterprise JVM / .NET estate, existing platform teams          ──► SPRING BOOT / ASP.NET CORE
```

| Framework family | Choose when | Avoid when |
|---|---|---|
| FastAPI | Python is required; schema-driven validation and OpenAPI generation wanted | CPU-bound request handling without offloading to workers or native code |
| Django / Laravel | CRUD-heavy product, admin UI needed early, small team | Service is a thin stateless proxy where the full framework is dead weight |
| NestJS | Larger TypeScript codebase needing enforced structure | Small service where the module/decorator ceremony exceeds the business logic |
| Hono / Express | Small APIs, edge runtimes, BFF layers | Large teams with no agreed structure (the framework will not supply one) |
| Go | Network services, CLIs, infrastructure tooling | Domain is heavy on dynamic data shaping and the team has no Go experience |
| Rust | Performance or memory safety is a top requirement | Deadline-driven CRUD with a team new to the language |
| Spring Boot / ASP.NET Core | Organization standard; deep integration ecosystem | Greenfield prototype by a team with no JVM/.NET background |

Deep guides: [`fastapi.md`](frameworks/backend/fastapi.md), [`django.md`](frameworks/backend/django.md), [`laravel.md`](frameworks/backend/laravel.md), [`nestjs.md`](frameworks/backend/nestjs.md), [`express.md`](frameworks/backend/express.md), [`hono-edge.md`](frameworks/backend/hono-edge.md), [`go-gin-axum.md`](frameworks/backend/go-gin-axum.md), [`spring-boot.md`](frameworks/backend/spring-boot.md), [`dotnet-aspnet.md`](frameworks/backend/dotnet-aspnet.md).

---

## 6. Frontend State Management Selector

```
What type of state are you handling?
 ├── Server-originated data (API responses, pagination)       ──► TANSTACK QUERY / SWR / framework loaders
 ├── URL-addressable state (filters, tabs, pagination cursor) ──► THE URL (search params), not a store
 ├── Form state                                               ──► A form library + schema validation
 ├── Local component state                                    ──► useState / signals in the component
 ├── Global client-only UI state (theme, modals, sidebars)    ──► ZUSTAND or equivalent small store
 ├── Atomic fine-grained derived state                        ──► JOTAI / SIGNALS
 └── Large event-driven client state with strict conventions  ──► REDUX TOOLKIT
```

> **Rule of thumb**: in most applications the majority of "state" is a cache of server data. Do not copy API data into a global client store; use a server-state library that owns caching, invalidation, and background revalidation. **Avoid** a global store when the state is only used by one subtree, and avoid server-state libraries for data that never leaves the client.

Deep guide: [`state-management.md`](sections/frontend/state-management.md).

---

## 7. Asynchronous Queues & Message Brokers

```
What does the message need?
 ├── Run a task later, must not be lost, already on Postgres    ──► POSTGRES-BACKED QUEUE (SKIP LOCKED based)
 ├── Background jobs with retries, schedules, rate limits       ──► REDIS-BACKED JOB QUEUE (BullMQ / Celery / Sidekiq class)
 ├── Routing by topic/header, per-message acknowledgement       ──► RABBITMQ
 ├── Ordered, replayable event log with many consumer groups    ──► KAFKA-COMPATIBLE LOG
 ├── Managed, no brokers to operate                             ──► SQS + SNS / PUB/SUB / equivalent
 └── Long-running multi-step workflows with human waits         ──► DURABLE WORKFLOW ENGINE (Temporal class)
```

| Requirement | Recommended Solution | Rationale | Avoid when |
|---|---|---|---|
| **Transactional job enqueue** | Postgres-backed queue | Job row commits atomically with business data; no dual write | Throughput exceeds what the primary can absorb alongside OLTP load |
| **Simple background tasks (emails, thumbnails)** | Redis-backed job queue | Low latency, rich job semantics, small footprint | Redis is configured as an evictable cache (jobs can be lost) |
| **Complex routing, per-message ack, dead-lettering** | RabbitMQ | Exchanges and bindings model routing explicitly | You need replay of historical messages |
| **Event streaming, replay, high throughput** | Kafka-compatible log | Partitioned append-only log; consumers track their own offsets | A handful of jobs per second; no team to operate or pay for it |
| **Cloud-native queuing** | SQS/SNS, Pub/Sub | Provider operates and scales it | Strict ordering across a large keyspace or portability across clouds is required |

All of these deliver at-least-once in practice, so consumers must be idempotent (see [`distributed-systems-reliability.md`](sections/architecture-foundations/distributed-systems-reliability.md)). Deep guide: [`background-jobs-queues.md`](sections/backend/background-jobs-queues.md).

---

## 8. Agentic AI Interoperability Protocol Selector

```
What boundary is your AI agent crossing?
 ├── Agent invoking external tools, APIs, or structured data sources ──► MCP (Model Context Protocol)
 ├── Agent delegating async multi-step tasks to opaque peer agents   ──► A2A (Agent2Agent)
 ├── Packaging portable procedural expertise & repo rules for agents ──► Agent Skills (SKILL.md) + AGENTS.md
 └── Single in-process model call with deterministic JSON extraction ──► Native structured outputs / direct tool calling
```

| Protocol | Best Fit | Security Baseline | Avoid When |
|---|---|---|---|
| **MCP** | Exposing typed tools/resources to multiple AI hosts and IDEs | OAuth-based authorization for remote servers with audience-bound tokens, schema-validated inputs, least-privilege tool scopes | A single app calling its own private helper function (a direct tool definition is simpler) |
| **A2A** | Cross-team or cross-vendor asynchronous agent delegation | Mutual authentication over TLS, hop limits, trace-context propagation | Tight synchronous low-latency call loops inside one process |
| **Agent Skills (`SKILL.md`)** | Reusable workflows, playbooks, and scripts loaded on demand | Progressive disclosure; review bundled scripts before execution | Runtime secrets or dynamic per-user state |

Both protocols evolve quickly; verify transport and authorization requirements against the current specification. Deep guides: [`mcp-a2a-protocols.md`](agents/mcp-a2a-protocols.md), [`llm-integration.md`](sections/ai-ml/llm-integration.md).

---

## 9. Hosting & Compute Platform

```
What are you deploying, and who will operate it?
 ├── Static site or SPA                                            ──► STATIC HOSTING + CDN
 ├── Standard web app/API, small team, no platform engineers       ──► MANAGED PAAS / MANAGED CONTAINER SERVICE
 ├── Spiky or infrequent event-driven work, short executions       ──► SERVERLESS FUNCTIONS
 ├── Latency-sensitive request shaping near users, light compute   ──► EDGE RUNTIME
 ├── Many services, custom networking, platform team exists        ──► KUBERNETES (managed control plane)
 └── Legacy software, special kernels/GPUs/licensing, full control ──► VIRTUAL MACHINES
```

| Option | Choose when | Avoid when | Main cost you accept |
|---|---|---|---|
| **Managed PaaS / container service** (run a container, platform handles the rest) | Default for a product team; twelve-factor style app; want deploys on push | You need custom networking, sidecars, or node-level control; unit pricing becomes dominant at sustained high load | Platform limits; price premium over raw compute |
| **Kubernetes** | Multiple teams and services; need for a uniform deployment API, autoscaling policies, operators | Nobody on the team has run it in production; one or two services | A permanent operational workload: upgrades, networking, security policy |
| **Serverless functions** | Bursty or scheduled workloads; glue between managed services; scale to zero matters | Steady high-throughput traffic; latency budgets intolerant of cold starts; long-running jobs; many direct database connections | Provider coupling; execution limits; harder local reproduction |
| **Edge runtime** | Auth checks, redirects, personalization, caching logic near the user | Code needs full Node/Python APIs, native modules, or chatty access to a single-region database | Restricted runtime APIs; data locality problem |
| **VMs** | Stateful legacy apps, licensing tied to hosts, specialized hardware | A container platform would do; no capacity for OS patching | You own the OS, patching, and scaling |

**Decision criteria**: operator capability first (the scoring example in 0.3), then traffic shape (steady vs bursty), statefulness, data locality, and exit cost. Packaging as a standard container image keeps PaaS, Kubernetes, and VM options open and makes this a two-way door.

**Database locality rule**: compute placed far from its database pays a network round trip per query. Edge and multi-region compute only help if the data is also near (replicas, caches) or the work needs no database.

Deep guides: [`docker-containers.md`](sections/devops-infrastructure/docker-containers.md), [`kubernetes-cloud.md`](sections/devops-infrastructure/kubernetes-cloud.md), [`kstack-cluster-operations.md`](sections/devops-infrastructure/kstack-cluster-operations.md), [`cloud-networking-edge.md`](sections/devops-infrastructure/cloud-networking-edge.md), [`terraform-iac.md`](sections/devops-infrastructure/terraform-iac.md), [`hono-edge.md`](frameworks/backend/hono-edge.md), [`DEPLOYMENT.md`](DEPLOYMENT.md).

---

## 10. Authentication: Build vs Buy vs Self-Hosted IdP

```
What identity features are required?
 ├── Enterprise SSO (SAML/OIDC), SCIM, org management, soon      ──► BUY (managed identity provider)
 ├── Email/password + social login, standard sessions             ──► FRAMEWORK-NATIVE AUTH or an AUTH LIBRARY
 │                                                                    (in your app, your database)
 ├── Data residency / air-gapped / no third-party identity data   ──► SELF-HOSTED IdP (Keycloak class)
 ├── Many internal apps needing one login                         ──► CENTRAL IdP (managed or self-hosted), apps are OIDC clients
 └── Machine-to-machine only                                      ──► OAuth client credentials or workload identity; no user IdP
```

| Option | Choose when | Avoid when | Hidden cost |
|---|---|---|---|
| **Buy (managed IdP)** | SSO/SCIM/MFA needed without a security team; time to market | Per-user pricing is incompatible with a large free tier; residency rules forbid it | Vendor coupling of the user table; migration requires password-hash export support |
| **Library / framework auth in-app** | Standard flows; you want users in your own database | Enterprise federation is a near-term requirement | You own session security, account recovery, rate limiting, and breach response |
| **Self-hosted IdP** | Regulatory or sovereignty constraints; many apps; want standard protocols without a vendor | Small team with no one to patch and operate a security-critical service | Upgrades, high availability, and hardening of the IdP itself |
| **Hand-rolled protocol or crypto** | Essentially never | Always: password hashing, token signing, and OAuth/OIDC flows should come from maintained libraries | Subtle vulnerabilities that surface only under attack |

**Decision criteria**: required protocols (SAML, OIDC, passkeys), who the users are (consumers vs workforce vs tenants' workforces), pricing model against expected user counts, residency, and exit path. Keep an internal `users` table keyed by your own identifier and map external subject identifiers to it; that keeps provider replacement feasible. Authorization (what a user may do) remains your application's job in every option.

Deep guides: [`auth-identity-iam.md`](sections/backend/auth-identity-iam.md), [`security.md`](security.md).

---

## 11. Data-Access Layer: ORM vs Query Builder vs Raw SQL

```
What dominates the data access?
 ├── CRUD over entities with relations, frequent schema change   ──► ORM (with an escape hatch to SQL)
 ├── Complex, hand-shaped queries; want compile-time checking    ──► TYPED QUERY BUILDER or SQL-FIRST CODEGEN
 ├── Reporting, analytics, bulk operations, database-specific    ──► RAW SQL (parameterized), kept in named queries
 └── Mixed (the usual case)                                      ──► ORM or builder for CRUD + raw SQL for the hard 10–20 queries
```

| Option | Examples (category, not endorsement) | Choose when | Avoid when |
|---|---|---|---|
| **ORM** | Django ORM, SQLAlchemy ORM, Prisma, Hibernate/JPA, EF Core, Eloquent | Productivity on CRUD; migrations and models in one place | Team treats it as a reason not to learn SQL; hot paths with lazy-loading N+1 risk left unmonitored |
| **Query builder / SQL-first codegen** | Drizzle, Kysely, SQLAlchemy Core, jOOQ, sqlc | You want to see and control the SQL with types checked against the schema | Very simple CRUD where the extra mapping code adds nothing |
| **Raw SQL** | Driver + parameterized statements | Window functions, CTEs, bulk upserts, vendor features | Queries are assembled by string concatenation, or raw SQL is scattered through handlers |

**Decision criteria**: query complexity, need for type checking against the schema, team SQL fluency, and how migrations are managed. Rules that hold for all three: parameterize every value, keep data access behind a repository or query module so the choice is reversible, log slow queries, and review generated SQL for hot paths. The labels are not exclusive — most mature codebases use two of the three.

Deep guides: [`postgresql-mastery.md`](sections/database/postgresql-mastery.md), [`schema-migrations.md`](sections/database/schema-migrations.md), [`sql.md`](languages/sql.md), [`connection-pooling.md`](sections/database/connection-pooling.md).

---

## 12. Multi-Tenancy Isolation Model

```
What isolation do tenants require, and how many tenants are expected?
 ├── Many tenants, similar size, no contractual isolation        ──► SHARED SCHEMA + tenant_id + ROW-LEVEL SECURITY
 ├── Moderate tenant count, per-tenant customization or restore  ──► SCHEMA PER TENANT
 ├── Few large tenants, contractual/regulatory physical isolation,
 │   per-tenant region or encryption keys                        ──► DATABASE (or cluster) PER TENANT
 └── Mostly small tenants plus a few very large or regulated     ──► HYBRID: shared pool by default, dedicated tier on demand
```

| Model | Isolation | Operational cost | Choose when | Avoid when |
|---|---|---|---|---|
| **Shared schema + RLS** | Logical, enforced by the database on every query | Lowest: one schema, one migration run | SaaS with many tenants; cross-tenant analytics needed | A customer contract demands separate storage; one tenant's volume degrades everyone ("noisy neighbor") and cannot be partitioned away |
| **Schema per tenant** | Namespace-level; per-tenant backup/restore is feasible | Migrations run once per schema; catalog size and connection routing grow with tenant count | Tens to low thousands of tenants needing some customization | Tenant count is large or unbounded — migration time and catalog overhead scale linearly |
| **Database per tenant** | Strongest; independent keys, regions, versions, restore | Highest: provisioning, pooling, monitoring, and migrations per database | Enterprise or regulated tenants paying for isolation | Self-serve signups at volume; no automation for provisioning and fleet migrations |

**Decision criteria**: contractual isolation, tenant count and size distribution, per-tenant restore or residency, and migration fleet tooling. This is a one-way door: moving from shared to dedicated requires data extraction per tenant, so include `tenant_id` in every table and key from day one even if you start shared — it makes later extraction possible.

**RLS mechanics that must be right** (PostgreSQL): the application role must not own the tables or have `BYPASSRLS`, or policies are skipped (use `FORCE ROW LEVEL SECURITY` if the owner must be subject to them); the tenant context must be set per transaction (`SET LOCAL` or `set_config(..., true)`) when using a transaction-mode pooler, because a session-level setting can leak to the next client of the pooled connection; background jobs and admin paths need an explicit tenant context too.

Deep guides: [`saas-multi-tenant.md`](scaffolding/templates/saas-multi-tenant.md), [`postgresql-mastery.md`](sections/database/postgresql-mastery.md), [`connection-pooling.md`](sections/database/connection-pooling.md), [`auth-identity-iam.md`](sections/backend/auth-identity-iam.md).

---

## 13. Caching Layer Placement

First question: **is a cache needed at all?** Measure, then fix the query, index, or payload. A cache adds an invalidation problem and a second source of truth.

```
What is being cached, and for whom?
 ├── Immutable, fingerprinted assets (JS/CSS/images)             ──► BROWSER + CDN, long max-age, immutable
 ├── Public responses identical for all users                    ──► CDN / REVERSE PROXY (s-maxage, stale-while-revalidate)
 ├── Per-user responses                                          ──► BROWSER (private) or APPLICATION CACHE keyed by user; never a shared cache
 ├── Expensive computation reused across instances               ──► DISTRIBUTED CACHE (Redis/Valkey class)
 ├── Small, rarely changing reference data                       ──► IN-PROCESS CACHE with short TTL
 └── Expensive aggregate queries, staleness acceptable           ──► MATERIALIZED VIEW / PRECOMPUTED TABLE
```

| Layer | Choose when | Avoid when | Invalidation |
|---|---|---|---|
| **Browser / HTTP** | Assets and safe GETs | Responses vary by auth without correct `Cache-Control: private` / `Vary` | Versioned URLs; validators (ETag) |
| **CDN / edge** | Public, cacheable content with global audience | Personalized content without careful cache keys | Purge API, surrogate keys, short TTL + revalidation |
| **In-process** | Tiny hot datasets; avoiding even a network hop | Multiple instances must agree immediately; memory is constrained | TTL; pub/sub notification |
| **Distributed cache** | Shared across instances; sessions, rate limits, computed results | It would become the only copy of data that matters | Explicit delete on write + TTL as a backstop |
| **Database-level** | Heavy aggregates; reporting | Freshness requirement is tighter than the refresh interval | Scheduled or triggered refresh |

**Decision criteria**: who shares the result (everyone, one tenant, one user), tolerable staleness in seconds, invalidation trigger, and what happens on a miss storm. Place the cache at the outermost layer that can still be invalidated correctly; every cache entry needs a TTL even when explicitly invalidated, and tenant or user identifiers must be part of the key for non-public data.

Deep guides: [`caching-strategies.md`](sections/backend/caching-strategies.md), [`nosql-redis-vector.md`](sections/database/nosql-redis-vector.md), [`cloud-networking-edge.md`](sections/devops-infrastructure/cloud-networking-edge.md), [`web-performance.md`](sections/frontend/web-performance.md).

---

## 14. Search: Postgres FTS vs Dedicated Engine vs Vector/Hybrid

```
What kind of search do users need?
 ├── Keyword search over your own rows, moderate corpus, already on Postgres ──► POSTGRES FTS (tsvector + GIN; pg_trgm for fuzzy)
 ├── Typo tolerance, facets, synonyms, relevance tuning, instant-search UX   ──► DEDICATED SEARCH ENGINE
 ├── "Find things that mean the same" / retrieval for an LLM                 ──► VECTOR SEARCH (pgvector first, dedicated store at scale)
 └── Exact terms (names, codes) AND semantic similarity both matter          ──► HYBRID (lexical + vector, fused and optionally reranked)
```

| Option | Choose when | Avoid when | Cost you accept |
|---|---|---|---|
| **Postgres full-text search** | Search is a feature, not the product; results must be transactionally consistent with data and permission filters | You need BM25-style relevance, rich faceting, or per-language analyzers beyond the built-in configurations | Built-in ranking does not use corpus-wide term statistics; tuning options are limited |
| **Dedicated engine** (Elasticsearch/OpenSearch, Meilisearch, Typesense class) | Search quality is a product differentiator; large corpus; aggregations and facets | Small corpus with simple needs; no plan for keeping the index in sync | A second datastore: indexing pipeline, eventual consistency, reindexing on mapping changes |
| **Vector search** | Semantic similarity, recommendations, RAG retrieval | Users search for exact identifiers, SKUs, or rare terms (embeddings handle these poorly) | Embedding cost, re-embedding when the model changes, approximate-index recall tuning |
| **Hybrid** | Mixed queries; RAG where exact terms matter | You cannot evaluate relevance — two retrievers without measurement is just more moving parts | Two indexes and a fusion step (reciprocal rank fusion is a common, tuning-light choice) |

**Decision criteria**: query type (lexical vs semantic), corpus size, required relevance features, consistency with the source of truth, and permission filtering (filters must be applied in the search query, not after retrieval, or result counts and security both break). Start with the option that lives in the existing database; the index is derived data and can be rebuilt elsewhere later, which makes this a two-way door if the source of truth stays in the primary store.

Deep guides: [`postgresql-mastery.md`](sections/database/postgresql-mastery.md), [`nosql-redis-vector.md`](sections/database/nosql-redis-vector.md), [`llm-integration.md`](sections/ai-ml/llm-integration.md).

---

## 15. Repo Strategy & Build Tooling: Monorepo vs Polyrepo

```
How do the codebases relate?
 ├── Shared types/contracts, changes often span components, one org ──► MONOREPO
 │    ├── One language ecosystem (JS/TS)                              ──► package-manager workspaces + task runner with caching
 │    └── Polyglot, very large, hermeticity required                  ──► Bazel/Pants-class build system (only with dedicated ownership)
 ├── Independent products, different owners, different release rules ──► POLYREPO
 └── Open-source library consumed by others                          ──► OWN REPO (independent versioning and issue tracking)
```

| Strategy | Choose when | Avoid when | Must-have tooling |
|---|---|---|---|
| **Monorepo** | Atomic cross-cutting changes; shared libraries without publishing; one set of lint/test conventions | Access control must differ sharply per component; CI cannot be made incremental | Affected-only builds and tests, remote or local build cache, code-owner rules, enforced dependency boundaries |
| **Polyrepo** | Teams are autonomous with stable, versioned interfaces between them | Changes routinely require coordinated PRs across repos; shared code is copied instead of published | Package registry, contract tests, automated dependency updates, a template for consistent CI |

**Decision criteria**: frequency of cross-component changes, sharing of code and types, access-control needs, and CI budget. A monorepo is not a monolith: it is a source-control layout and says nothing about how many deployables exist. The failure mode of a monorepo is CI that rebuilds everything; the failure mode of polyrepo is version drift and multi-repo change choreography.

Deep guides: [`git-branching-pr.md`](workflows/git-branching-pr.md), [`github-actions.md`](pipelines/github-actions.md), [`gitlab-ci.md`](pipelines/gitlab-ci.md), [`typescript.md`](languages/typescript.md), [`scaffolding/README.md`](scaffolding/README.md).

---

## 16. Mobile & Desktop Approach

```
MOBILE
 ├── Content/forms app, no store presence needed, reach matters    ──► RESPONSIVE WEB / PWA
 ├── iOS + Android, team knows React/TypeScript                    ──► REACT NATIVE (Expo)
 ├── iOS + Android, custom-rendered UI consistency is the priority ──► FLUTTER
 ├── Deep platform integration, newest OS APIs, top-tier feel      ──► NATIVE (Swift/SwiftUI, Kotlin/Compose)
 └── Native UIs with shared business logic                         ──► KOTLIN MULTIPLATFORM shared core

DESKTOP
 ├── Web app is enough                                             ──► BROWSER / PWA
 ├── Small binary, low memory, Rust backend acceptable             ──► TAURI
 ├── Full Node/Chromium APIs, identical rendering everywhere       ──► ELECTRON
 └── Platform-specific look, heavy OS integration                  ──► NATIVE TOOLKIT
```

| Approach | Choose when | Avoid when |
|---|---|---|
| **PWA / web** | Fast iteration, link-based distribution, no app-store review | You depend on background execution, rich push, or device APIs that browsers restrict (support differs by platform — verify current behavior) |
| **React Native (Expo)** | Sharing skills and some code with a React web app; over-the-air updates for JS changes | Heavy custom native modules with no one able to maintain native code |
| **Flutter** | Pixel-identical branded UI on both platforms; single codebase including desktop targets | App must look and behave exactly like stock platform controls; team is invested in a JS/TS codebase |
| **Native** | Performance-critical, platform-first features (widgets, wearables, AR), accessibility polish | Two small teams cannot sustain two codebases |
| **Tauri** | Lightweight desktop shell using the OS webview | UI depends on a specific browser engine's behavior (the system webview differs across operating systems) |
| **Electron** | Mature ecosystem, consistent Chromium rendering, Node integration | Binary size and memory footprint are hard constraints |

**Decision criteria**: required device/OS APIs, team skills, number of codebases the team can sustain, distribution channel (store review, enterprise deployment, auto-update), and offline requirements.

Deep guides: [`react-native-expo.md`](frameworks/mobile/react-native-expo.md), [`flutter.md`](frameworks/mobile/flutter.md), [`ios-swiftui.md`](frameworks/mobile/ios-swiftui.md), [`android-kotlin-compose.md`](frameworks/mobile/android-kotlin-compose.md), [`tauri.md`](frameworks/desktop/tauri.md), [`electron.md`](frameworks/desktop/electron.md), [`terminal-ui.md`](frameworks/tui/terminal-ui.md).

---

## 17. Language & Runtime Selection

```
What constrains the language?
 ├── An existing codebase or team standard exists                 ──► USE IT (strongest criterion by far)
 ├── Web product, shared code between browser and server          ──► TYPESCRIPT
 ├── ML/data/scientific libraries are central                     ──► PYTHON
 ├── Network services, CLIs, infrastructure tools, simple deploys ──► GO
 ├── Hard latency/memory limits, no GC pauses, safety-critical    ──► RUST (C/C++ when the platform or ecosystem requires it)
 ├── Enterprise platforms, large integration ecosystems           ──► JAVA / KOTLIN / C#
 ├── CMS/commerce ecosystems, conventional hosting                ──► PHP
 └── Platform-bound                                               ──► SWIFT (Apple), KOTLIN (Android), DART (Flutter)
```

| Criterion | Why it matters | How to evaluate |
|---|---|---|
| Team fluency | A team fluent in language A usually ships better software in A than in a nominally "better" B | Count engineers who have run it in production |
| Ecosystem fit | Missing libraries become code you must write and maintain | List the five most important integrations and check maintained client libraries |
| Runtime profile | GC behavior, startup time, concurrency model, memory | Match to latency and deployment targets (serverless favors fast startup) |
| Hiring and longevity | The code will outlive the current team | Local hiring market; language and toolchain stability |
| Type safety and tooling | Catches classes of defect before runtime | Strict type checker, formatter, linter available and adopted |

**Avoid** introducing a second backend language until there is a forcing function (a library that exists only there, or a measured performance limit). Each language multiplies build tooling, CI images, dependency scanning, and review expertise. **Avoid** rewriting for performance before profiling: the bottleneck is frequently I/O or query design, which a language change does not fix.

Deep guides: [`typescript.md`](languages/typescript.md), [`python.md`](languages/python.md), [`golang.md`](languages/golang.md), [`rust.md`](languages/rust.md), [`java.md`](languages/java.md), [`kotlin.md`](languages/kotlin.md), [`csharp.md`](languages/csharp.md), [`php.md`](languages/php.md), [`swift.md`](languages/swift.md), [`dart.md`](languages/dart.md), [`c-cpp.md`](languages/c-cpp.md), [`shell-bash.md`](languages/shell-bash.md).

---

## 18. Testing-Tool Selection

Choose by the *kind of risk* being covered, then pick the idiomatic tool for the language. One runner per layer per language; do not mix two unit-test runners in one package.

```
What failure are you trying to catch?
 ├── Logic error in a function or module                 ──► UNIT TEST (the language's standard runner)
 ├── Wrong SQL, serialization, or framework wiring       ──► INTEGRATION TEST against real dependencies (containers)
 ├── Provider and consumer disagree about an API         ──► CONTRACT TEST (consumer-driven or schema-diff)
 ├── A user journey breaks across the stack              ──► E2E BROWSER TEST (few, on critical paths)
 ├── Edge cases you did not think of                     ──► PROPERTY-BASED TEST
 ├── Regression in rendering                             ──► VISUAL/SNAPSHOT TEST (sparingly)
 └── Collapse under load                                 ──► LOAD TEST against a production-like environment
```

| Layer | Typical tools (category examples) | Choose when | Avoid when |
|---|---|---|---|
| Unit | Vitest/Jest, pytest, `go test`, JUnit, xUnit, `cargo test` | Pure logic, fast feedback | Used to assert mock call sequences instead of behavior |
| Integration | Testcontainers-style real databases/brokers, framework test clients | Anything touching SQL, queues, caches | Replaced by an in-memory substitute with different semantics from production |
| Contract | Pact-style consumer-driven contracts; OpenAPI/Protobuf breaking-change diff | Separately deployed consumers and providers | Client and server always ship together from one repo with shared types |
| E2E | Playwright-class browser automation | Checkout, signup, auth, the few flows that must never break | Used as the primary test layer (slow, flaky, expensive to diagnose) |
| Property-based | Hypothesis, fast-check, and equivalents | Parsers, serializers, money and date math, state machines | The property is just a restatement of the implementation |
| Load | k6, Locust, Gatling class | Before launch and before capacity-affecting changes | Run against shared production dependencies without coordination |

**Decision criteria**: which risk dominates, feedback time budget in CI, flakiness tolerance, and whether dependencies can be run locally. The proportions between layers follow the architecture: logic-heavy libraries skew to unit tests; CRUD services skew to integration tests against a real database.

Deep guides: [`test-pyramid.md`](sections/testing-qa/test-pyramid.md), [`integration-contract.md`](sections/testing-qa/integration-contract.md), [`e2e-playwright.md`](sections/testing-qa/e2e-playwright.md), [`tdd-reproduction.md`](agents/tdd-reproduction.md), [`browser-qa-dogfooding.md`](agents/browser-qa-dogfooding.md).

---

## 19. Observability Stack: Managed vs Self-Hosted

Decide instrumentation and backend separately. **Instrumentation**: use OpenTelemetry SDKs and export via the collector in all cases — it keeps the backend choice a two-way door.

```
Who will operate the telemetry backend?
 ├── No dedicated platform/SRE capacity                           ──► MANAGED SaaS (vendor backend, OTLP ingest)
 ├── Platform team exists; data volume makes SaaS pricing dominant;
 │   or data must stay in your network                            ──► SELF-HOSTED (metrics + logs + traces stores, dashboards, alerting)
 ├── Already inside one cloud, modest needs                       ──► CLOUD PROVIDER'S NATIVE TOOLING
 └── Mixed                                                        ──► HYBRID: self-host high-volume signals, buy alerting/APM
```

| Option | Choose when | Avoid when | Cost driver |
|---|---|---|---|
| **Managed SaaS** | Small team; want correlation, alerting, and on-call integration working immediately | Telemetry contains data that cannot leave your boundary; volume is high and unsampled | Ingest volume, cardinality, hosts/seats |
| **Self-hosted open-source stack** | Existing Kubernetes and platform skills; cost or sovereignty pressure | Nobody is assigned to run it — an unmonitored monitoring stack fails during the incident it is needed for | Engineer time, storage, retention, upgrades |
| **Cloud-native tooling** | Single cloud; infrastructure metrics and logs are most of the need | Multi-cloud or strong need for cross-signal correlation and custom SLO tooling | Per-GB logs and custom metrics |

**Decision criteria**: operator capacity, data residency, telemetry volume and cardinality, and required features (SLO burn alerts, trace-to-log correlation, profiling). Whichever is chosen: control cost at the source with sampling, bounded label cardinality, and log levels; and host alerting somewhere that does not share fate with the system it watches.

Deep guides: [`observability-telemetry.md`](sections/devops-infrastructure/observability-telemetry.md), [`OBSERVABILITY.md`](OBSERVABILITY.md), [`incident-response.md`](workflows/incident-response.md), [`distributed-systems-reliability.md`](sections/architecture-foundations/distributed-systems-reliability.md).

---

## 20. CI/CD & Deployment Strategy Selection

**CI system**: use the one integrated with where the code is hosted unless a requirement rules it out (self-hosted runners for private networks, specific compliance controls). Migrating CI is a costly two-way door; pipeline logic kept in scripts or a task runner that the CI merely invokes keeps it cheaper.

```
How should a new version reach users?
 ├── Stateless service, backward-compatible change               ──► ROLLING UPDATE (default)
 ├── Need instant switch and instant rollback; can run 2x briefly ──► BLUE/GREEN
 ├── Risky change, enough traffic to measure a difference        ──► CANARY with automated metric analysis
 ├── Decouple release from deploy; per-user or per-tenant rollout ──► FEATURE FLAGS (on top of any of the above)
 ├── Single instance, downtime acceptable, or incompatible versions ──► RECREATE (with a maintenance window)
 └── Kubernetes fleet, auditability and drift correction required  ──► GITOPS (pull-based reconciliation) as the delivery mechanism
```

| Strategy | Choose when | Avoid when | Precondition |
|---|---|---|---|
| **Rolling** | Most services | Old and new versions cannot run side by side | Readiness probes; schema changes follow expand/contract |
| **Blue/green** | Rollback must be near-instant; release needs pre-switch verification | Doubling capacity is unaffordable; database changes are not backward compatible | Both versions work against the same database |
| **Canary** | High-traffic services where errors show up in metrics quickly | Traffic is too low for a canary to produce a meaningful signal | Good SLIs and automated promotion/abort |
| **Feature flags** | Gradual exposure, kill switches, trunk-based development | Flags are never removed (permanent branching in production) | Flag ownership and expiry discipline |
| **Recreate** | Internal tools, batch systems | User-facing availability matters | Communicated window |

**Decision criteria**: version compatibility (above all, database schema compatibility), traffic volume, rollback time objective, and infrastructure cost. For every strategy: build the artifact once and promote the same digest through environments, and make the database migration independently deployable from the code change.

Deep guides: [`deployment-strategies.md`](pipelines/deployment-strategies.md), [`github-actions.md`](pipelines/github-actions.md), [`gitlab-ci.md`](pipelines/gitlab-ci.md), [`security-scanning-sast.md`](pipelines/security-scanning-sast.md), [`software-factory-pipeline.md`](pipelines/software-factory-pipeline.md), [`feature-flags.md`](workflows/feature-flags.md), [`release-versioning.md`](workflows/release-versioning.md), [`schema-migrations.md`](sections/database/schema-migrations.md), [`DEPLOYMENT.md`](DEPLOYMENT.md).

---

## 21. LLM Integration: Direct API vs Gateway vs RAG vs Fine-Tune

Two independent decisions: *how you reach the model* and *how you give it knowledge or behavior*.

```
ACCESS PATH
 ├── One provider, one or two call sites                          ──► DIRECT PROVIDER SDK behind your own thin client interface
 ├── Several providers/models, central budgets, logging, fallback ──► LLM GATEWAY (self-hosted or managed)
 └── Data may not leave your environment                          ──► PROVIDER VIA YOUR CLOUD ACCOUNT, or SELF-HOSTED OPEN-WEIGHT MODEL

ADAPTATION (try in this order; stop at the first that meets the evaluation target)
 1. Better prompt + examples + structured output schema
 2. Tool use (let the model call your APIs for live or exact data)
 3. RAG (retrieve relevant private/fresh documents into the context)
 4. Fine-tuning (change style/format/behavior, or distill to a smaller cheaper model)
```

| Option | Choose when | Avoid when |
|---|---|---|
| **Direct API** | Simplicity; you want new provider features as they ship | Many teams call models independently with no shared cost or policy control |
| **Gateway** | Central keys, rate limits, spend tracking, routing, fallback, audit logging | A single application with one provider (an extra hop and an extra failure point for no benefit) |
| **RAG** | Answers depend on private, large, or frequently changing knowledge; citations needed | The knowledge fits in the prompt (just include it, with prompt caching where available); the failure is reasoning, not missing knowledge |
| **Fine-tuning** | Consistent format or tone that prompting cannot reach; latency/cost reduction via a smaller specialized model; you have a labeled dataset and an evaluation suite | The goal is adding facts that change (retrain per change); no evaluation set exists to prove improvement |
| **Self-hosted model** | Hard data-boundary requirements; predictable high volume that justifies GPUs | No one to operate inference infrastructure; quality of available open-weight models does not meet the evaluation target |

**Decision criteria**: an evaluation set comes first — without one, none of these choices can be compared. Then: data sensitivity, freshness of knowledge, latency and cost budget per request, and volume. Wrap the provider call in an interface you own so model and provider are replaceable; treat model output as untrusted input to the rest of the system.

Deep guides: [`llm-integration.md`](sections/ai-ml/llm-integration.md), [`mcp-a2a-protocols.md`](agents/mcp-a2a-protocols.md), [`model-capability-orchestration.md`](agents/model-capability-orchestration.md), [`nosql-redis-vector.md`](sections/database/nosql-redis-vector.md).

---

## 22. Build vs Buy (General)

```
Is this capability what customers pay you for (core differentiator)?
 ├── YES ──► BUILD (own the roadmap); buy only the commodity parts underneath it
 └── NO  ──► Does a maintained product or library cover the real requirements?
              ├── YES ──► Is the exit cost acceptable (data export, standard protocols, pricing at 10x)?
              │            ├── YES ──► BUY / ADOPT
              │            └── NO  ──► ADOPT OPEN SOURCE (self-host) or BUY BEHIND AN ADAPTER
              └── NO  ──► BUILD THE SMALLEST VERSION that meets the need; revisit when the market catches up
```

| Factor | Favors build | Favors buy / adopt |
|---|---|---|
| Strategic value | Differentiates the product | Commodity (auth, payments, email delivery, search infrastructure, observability) |
| Requirements fit | Unusual requirements no product meets | Standard requirements; you would otherwise reimplement a known design |
| Total cost | Team has capacity to maintain it indefinitely | Engineering time is the scarcest resource |
| Risk domain | Low consequence of defects | Security-, money-, or compliance-critical (use audited, widely deployed implementations) |
| Control | Need to change behavior weekly | Vendor roadmap is acceptable |
| Exit | n/a | Data export and standard interfaces exist |

**Decision criteria and arithmetic**: compare *total cost of ownership over the expected life*, not initial cost. Build cost = initial build + ongoing maintenance, on-call, security patching, and the opportunity cost of features not built. Buy cost = license at projected scale + integration + the cost of the eventual exit. Estimate both at current scale and at roughly ten times it; a pricing model that is cheap now and prohibitive later is a revisit trigger to record, not necessarily a reason to build today.

**Avoid building when** the domain is security-sensitive with established solutions (cryptography, password storage, payment card handling), or when the motivation is that the existing product "looks simple". **Avoid buying when** the product becomes the system of record for data you cannot export, or when the integration requires bending the core domain model around the vendor's.

**For dependencies (libraries)** apply the same test at smaller scale: maintenance activity, license compatibility, transitive dependency weight, security history, and whether the needed function is small enough to write and own. A few lines of code do not justify a dependency; a parser, protocol, or crypto primitive almost always does.

---

## 23. Default Stack When the User Gives No Constraints

Use this only after checking for constraints: an existing repository, a stated team skill, a named platform, or a compliance requirement overrides the corresponding line. State the default you are assuming and why, so the user can redirect before work begins.

| Concern | Default | Deviate when |
|---|---|---|
| Architecture | Modular monolith, one deployable | Forcing functions in Section 1 are present |
| Language | TypeScript for web products | Python when ML/data libraries are central; the team's language otherwise (Section 17) |
| Web frontend | An SSR-capable React framework for public apps; SPA for tools behind login | Content-only site (static generator); team uses another framework (Section 4) |
| Backend | The fullstack framework's server layer for simple products; a separate API service when multiple clients or a non-JS backend is needed | Section 5 constraints |
| Database | PostgreSQL, managed | Section 2 access patterns; embedded/local-first use (SQLite) |
| Data access | ORM or typed query builder, raw SQL for complex queries | Section 11 |
| API style | REST with an OpenAPI description; typed RPC inside a single TypeScript repo | Section 3 |
| Auth | Maintained auth library or managed IdP; never hand-rolled | Section 10 |
| Background work | Postgres-backed or Redis-backed job queue | Section 7 |
| Cache | None until measured; then HTTP/CDN, then a distributed cache | Section 13 |
| Search | Postgres full-text | Section 14 |
| Tenancy (if SaaS) | Shared schema with `tenant_id` and row-level security | Section 12 |
| Hosting | Container image on a managed PaaS/container service | Section 9 |
| CI/CD | The code host's native CI; rolling deploys; feature flags for risky changes | Section 20 |
| Observability | OpenTelemetry instrumentation, managed backend, structured logs | Section 19 |
| Testing | Unit + integration against a real database + a few E2E journeys | Section 18 |
| Repo | Single repository | Section 15 |
| LLM features | Direct provider SDK behind an owned interface; prompt and tools before RAG; RAG before fine-tuning | Section 21 |

**Why this default**: every element is widely documented, has a large hiring pool, runs on any major cloud, and is reversible at moderate cost because the pieces are joined by standards (SQL, HTTP, containers, OIDC, OTLP). It optimizes for a small team shipping and changing a product, not for peak performance or minimal cost at very large scale.

**Explicit conditions to deviate** (any one is sufficient; record it in an ADR):
1. An existing codebase or team standard differs — follow it.
2. A hard constraint eliminates a default (on-premises, air-gapped, residency, licensing, device targets).
3. A measured or contractually specified requirement exceeds what the default delivers (latency budget, write volume, isolation).
4. The product is not a web application (CLI, embedded, mobile-only, data pipeline, ML training) — choose from Sections 16–17 instead.
5. The user states a preference. Raise material risks once, then follow it.

Starter layouts: [`fullstack-nextjs-fastapi.md`](scaffolding/templates/fullstack-nextjs-fastapi.md), [`api-microservice.md`](scaffolding/templates/api-microservice.md), [`saas-multi-tenant.md`](scaffolding/templates/saas-multi-tenant.md), [`enterprise-modular-monolith.md`](scaffolding/templates/enterprise-modular-monolith.md). Multi-option evaluation procedure: [`arena-evaluator.md`](agents/arena-evaluator.md).

---

## 24. Decision Quality Checklist

- [ ] Requirements are stated with numbers or explicitly marked unknown (0.2).
- [ ] Hard constraints eliminated options before any scoring (0.1).
- [ ] The existing stack was considered as an option.
- [ ] At least two real alternatives were compared; weights were set before scores (0.3).
- [ ] A sensitivity check shows which assumption the outcome depends on.
- [ ] Door type identified; rigor matches reversibility (0.4).
- [ ] One-way doors have an ADR with rejected options, negative consequences, and revisit triggers (0.6, 0.7).
- [ ] The choice sits behind an interface or standard that keeps the exit affordable.
- [ ] A fitness function or test guards the decision where one is possible (`R-244`).
- [ ] No version number was assumed from memory; current stable/LTS was verified (`R-281`, `R-282`).

<!-- devskill:eof path=decisions.md read-check=dde912 -->
