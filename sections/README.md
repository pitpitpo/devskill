# 🏗️ Cross-Cutting Architectural Sections (`sections/`)

This directory houses evergreen, end-to-end engineering domains that span across frameworks, runtimes, and programming languages.

> **Version Policy (`R-281`, `R-282`)**: Section guides capture timeless architectural invariants. Any version numbers or feature milestones mentioned inside examples are illustrative knowledge—never assume they are the latest release. Verify exact target versions from project manifests or official docs.

## Subdirectories

- [`architecture-foundations/`](architecture-foundations/):
  - [`README.md`](architecture-foundations/README.md): Canonical software engineering foundations overview and book mapping.
  - [`software-design-craft.md`](architecture-foundations/software-design-craft.md): Deep modules (Ousterhout), Tidy First (Beck), Legacy Code & Characterization Tests (Feathers), DDD (Evans/Vernon), Google Engineering laws.
  - [`distributed-systems-reliability.md`](architecture-foundations/distributed-systems-reliability.md): DDIA (Kleppmann), Release It! stability patterns (Nygard), Database Internals (Petrov), Google SRE SLOs & error budgets.
  - [`evolutionary-delivery-architecture.md`](architecture-foundations/evolutionary-delivery-architecture.md): Automated architectural fitness functions, connascence, Continuous Delivery, DORA metrics, Team Topologies.
- [`ai-ml/`](ai-ml/):
  - [`llm-integration.md`](ai-ml/llm-integration.md): Production LLM gateways, structured outputs, RAG, eval harnesses, MCP/A2A, OWASP Agentic guardrails, and OTel GenAI telemetry.
- [`backend/`](backend/):
  - [`api-design.md`](backend/api-design.md): REST (RFC 9457 Problem Details), GraphQL, gRPC, tRPC, keyset pagination, Stripe-grade idempotency, and HMAC webhooks.
  - [`auth-identity-iam.md`](backend/auth-identity-iam.md): OAuth + PKCE, OIDC, Passkeys/WebAuthn, NIST SP 800-63B, RBAC/ABAC/ReBAC (Zanzibar), asymmetric JWT rotation & reuse detection, and Multi-Tenant RLS.
  - [`realtime-websockets-sse.md`](backend/realtime-websockets-sse.md): SSE vs. WebSockets vs. gRPC streaming, Redis/Valkey & NATS JetStream fan-out, bounded backpressure queues, full-jitter reconnects, and CSWSH defense.
  - [`caching-strategies.md`](backend/caching-strategies.md): Valkey/Redis patterns, cache-aside, write-through, stampede protection, and TTL discipline.
  - [`background-jobs-queues.md`](backend/background-jobs-queues.md): Celery, BullMQ, Kafka, RabbitMQ, SQS, transactional outbox, DLQs, and exponential backoff retries.
  - [`microservices-vs-monolith.md`](backend/microservices-vs-monolith.md): Modular Monolith vs. Distributed Microservices decision framework, bounded contexts, and service decomposition.
  - [`payments-billing.md`](backend/payments-billing.md): PSP integration, webhooks, subscriptions, reconciliation.
  - [`file-storage-uploads.md`](backend/file-storage-uploads.md): Presigned and resumable uploads, validation, delivery.
  - [`search-indexing.md`](backend/search-indexing.md): Engine choice, index sync, reindexing, permission filtering.
  - [`email-notifications.md`](backend/email-notifications.md): Deliverability, multi-channel delivery, suppression.
  - [`resilience-rate-limiting.md`](backend/resilience-rate-limiting.md): Timeouts, retries, breakers, GCRA rate limiting, shutdown.
- [`database/`](database/):
  - [`postgresql-mastery.md`](database/postgresql-mastery.md): Modern PostgreSQL internals, `uuidv7()`, indexing, `EXPLAIN (ANALYZE, BUFFERS)`, MVCC, vacuuming, and lock safety.
  - [`schema-migrations.md`](database/schema-migrations.md): Zero-downtime Expand/Contract migrations, concurrent index builds, and reversible rollbacks.
  - [`connection-pooling.md`](database/connection-pooling.md): PgBouncer transaction pooling, pool sizing math, timeouts, and deadlock recovery.
  - [`nosql-redis-vector.md`](database/nosql-redis-vector.md): MongoDB, Valkey/Redis data structures, `pgvector` HNSW/IVFFlat, and DynamoDB single-table design.
  - [`data-modeling-multitenancy.md`](database/data-modeling-multitenancy.md): Keys, constraints, history, tenancy models, RLS.
  - [`backup-recovery-replication.md`](database/backup-recovery-replication.md): PITR, restore drills, failover, upgrades.
- [`devops-infrastructure/`](devops-infrastructure/):
  - [`docker-containers.md`](devops-infrastructure/docker-containers.md): Multi-stage builds, rootless non-root execution, digest pinning, layer caching, and distroless images.
  - [`kubernetes-cloud.md`](devops-infrastructure/kubernetes-cloud.md): Deployments, StatefulSets, HPA/KEDA, Gateway API/Ingress, health probes, PDBs, and resource limits.
  - [`cloud-networking-edge.md`](devops-infrastructure/cloud-networking-edge.md): TLS 1.3 & mTLS, Envoy/NGINX reverse proxy tuning, CDN edge caching & origin cloaking, WAF/rate limits, SSRF egress filtering, and zero-trust `NetworkPolicy`.
  - [`terraform-iac.md`](devops-infrastructure/terraform-iac.md): Terraform / OpenTofu modules, remote state locking, drift detection, and plan/apply CI gates.
  - [`kstack-cluster-operations.md`](devops-infrastructure/kstack-cluster-operations.md): Agentic Kubernetes forensics, 4-pillar cluster auditing, and zero-leak ephemeral debug cleanup (`kstack`).
  - [`observability-telemetry.md`](devops-infrastructure/observability-telemetry.md): OpenTelemetry (Traces, Metrics, Logs, GenAI), structured JSON logging, Four Golden Signals, and multi-burn SLO alerts.
  - [`disaster-recovery-business-continuity.md`](devops-infrastructure/disaster-recovery-business-continuity.md): DR tiers, topologies, failover.
  - [`finops-cost-engineering.md`](devops-infrastructure/finops-cost-engineering.md): Unit cost, rightsizing, budgets.
- [`erp-enterprise/`](erp-enterprise/):
  - [`README.md`](erp-enterprise/README.md): Enterprise financial, supply chain, and accounting invariants overview.
  - [`core-accounting-ledger.md`](erp-enterprise/core-accounting-ledger.md): Immutable double-entry bookkeeping ($\sum \text{Debit} \equiv \sum \text{Credit}$), fixed-point `Decimal` arithmetic, and multi-currency ledgers.
  - [`inventory-supply-chain.md`](erp-enterprise/inventory-supply-chain.md): Perpetual FIFO cost layers, atomic stock reservations, and landed cost distribution.
- [`frontend/`](frontend/):
  - [`design-systems-ui-craft.md`](frontend/design-systems-ui-craft.md): OKLCH design tokens, modern CSS (`@layer`, `@container`, Popover, View Transitions), headless primitives, and anti-slop UI craft.
  - [`accessibility.md`](frontend/accessibility.md): WCAG 2.2 AA compliance, semantic HTML, ARIA patterns, focus traps, and screen reader testing.
  - [`state-management.md`](frontend/state-management.md): Server vs. client state separation, TanStack Query, Zustand, Jotai, Signals, and URL state.
  - [`web-performance.md`](frontend/web-performance.md): Core Web Vitals (LCP, INP, CLS), code splitting, image/font optimization, and bundle budgets.
  - [`forms-validation.md`](frontend/forms-validation.md): Shared schemas, accessible errors, drafts.
  - [`internationalization-localization.md`](frontend/internationalization-localization.md): ICU messages, locale routing, RTL.
  - [`frontend-security.md`](frontend/frontend-security.md): XSS, CSP, CSRF, CORS, third-party scripts.
- [`security/`](security/): Threat modeling, secrets and cryptography, supply chain, privacy ([index](security/README.md)).
- [`data-engineering/`](data-engineering/): Pipelines and warehouse modeling ([index](data-engineering/README.md)).
- [`mobile/`](mobile/): Offline sync and store delivery ([index](mobile/README.md)).
- [`systems-kernel/`](systems-kernel/):
  - [`README.md`](systems-kernel/README.md): Ring 0 memory safety, atomic contexts, and hardware/kernel interface standards.
  - [`linux-kernel-driver.md`](systems-kernel/linux-kernel-driver.md): Linux 6.6+ character/platform drivers, Device Tree, spinlock/mutex concurrency, DMA safety, and eBPF.
- [`testing-qa/`](testing-qa/):
  - [`test-pyramid.md`](testing-qa/test-pyramid.md): Testing strategy (Unit / Integration / E2E), determinism, mutation/property testing, and anti-flake rules.
  - [`integration-contract.md`](testing-qa/integration-contract.md): Testcontainers, real database fixtures, and consumer-driven Pact contract tests.
  - [`e2e-playwright.md`](testing-qa/e2e-playwright.md): Playwright architecture, Page Object Model, visual regression, trace artifacts, and CI sharding.
  - [`unit-testing-test-design.md`](testing-qa/unit-testing-test-design.md): Test design and idioms.
  - [`performance-load-testing.md`](testing-qa/performance-load-testing.md): Workload models, percentiles, capacity.
  - [`property-mutation-fuzz-testing.md`](testing-qa/property-mutation-fuzz-testing.md): Laws, mutants, fuzzers.

<!-- devskill:eof path=sections/README.md read-check=60f0c2 -->
