# 🏭 Autonomous Software Factory Architecture (`agents/software-factory.md`)

> **Classification**: Reference Architecture for a Software Production Pipeline (Spec → Code → Evaluation → Release → Operations)
> **Applies To**: All Tech Stacks (Web, Mobile, Desktop, Backend, APIs, Data/ML, ERP, Infrastructure, CLI)  
> **Governing Rules**: **R-261**–**R-272**, **R-278**–**R-282**  
> **Version Policy**: Evergreen architectural blueprint. Verify specific tool/runtime versions against project manifests and current official stable/LTS releases (`R-281`, `R-282`).  

---

## 1. Purpose & Scope

Traditional CI/CD automates parts of testing and deployment. This guide describes a reference architecture for extending that pipeline from an intake signal through verification, artifact provenance, and progressive delivery. Those outcomes depend on implementing and validating the required services, policies, tests, and rollback controls; this document alone provides no quality, security, or rollback guarantee.

Common risks when scaling delivery without improving verification and isolation include:
1. **Unverified Agent Output ("PR Flood")**: Generating code faster than humans or CI can verify can create review backlogs and allow regressions to escape.
2. **Self-Grading & Reward Hacking**: When the same agent writes both implementation and acceptance tests, tests may be weakened, integrations over-mocked, or literal criteria satisfied while user intent is missed.
3. **Flaky Live-Dependency Testing**: Running high-frequency autonomous verification loops against live third-party SaaS APIs (payment processors, auth providers, messaging, storage) hits rate limits, incurs costs, and introduces non-deterministic flake.
4. **Shared-Workspace Collisions & Blast Radius**: Letting autonomous agents edit a shared mutable directory or access standing production credentials risks cross-task corruption and credential exfiltration.
5. **Ad-Hoc Scaffolding & Supply Chain Drift**: Without opinionated Golden Paths, SBOMs, cryptographic provenance, and Policy-as-Code gates, high-velocity output rapidly accumulates architectural drift and vulnerable dependencies.

This guide describes a stack-agnostic **six-stage reference architecture** that can inform human-governed or higher-autonomy delivery systems. Pair it with [`../pipelines/software-factory-pipeline.md`](../pipelines/software-factory-pipeline.md) for example CI/CD, supply-chain, and GitOps templates; deployment and enforcement require separate implementation and validation.

---

## 2. Core Philosophy & Golden Rules

> **"Treat Software Delivery as a Deterministic Assembly Line: Executable Specs In, Isolated Ephemeral Sandboxes, Independent Holdout Verification via Digital Twins, Cryptographically Proven Artifacts, and Self-Healing Progressive Rollout."**

1. **Deterministic Control Plane Over Prompt Hope (`R-267`, `R-278`)**: Stage transitions, retry budgets, security gates, merge eligibility, and rollout promotions MUST be enforced by deterministic non-LLM orchestration code—never by asking an LLM to self-certify.
2. **Separation of Builder and Evaluator (`R-265`, `R-279`)**: The agent that writes code MUST NOT hold exclusive authority to define or modify its final acceptance criteria. Separate visible unit/integration tests from **Holdout Scenarios** evaluated in an isolated verification stage.
3. **Golden Paths Are Agent Guardrails**: Standardized project templates (logging, auth, telemetry, migrations, CI, container hygiene) eliminate architectural entropy so both humans and agents focus exclusively on domain logic.
4. **Digital Twin Universe (DTU) for Deterministic Verification**: Mirror external third-party APIs and infrastructure dependencies with high-fidelity local behavioral twins/containers so autonomous pipelines can run thousands of reproducible E2E verification cycles with zero external rate limits or side effects.
5. **Fail-Closed Supply Chain & Transactional Production Safety (`R-271`, `R-280`)**: Every production artifact carries a verifiable SBOM, cryptographic build provenance (SLSA), and signature (Sigstore/Cosign), promotes declaratively via GitOps, and auto-rolls back on SLO burn.

---

## 3. Spectrum of Software Factory Autonomy

Choose the operating mode matching your blast radius, compliance regime, and verification maturity—never jump to lights-out autonomy before Stages 4–6 are provably airtight:

| Level | Mode | Human Role | Machine Role | Required Verification Maturity |
|---|---|---|---|---|
| **L1–L2** | **Assisted Pipeline** | Author & Reviewer | Inline suggestions + standard CI | Unit + lint + manual PR review |
| **L3** | **Supervised PR Factory** | Specifier & Merge Governor | Scoped agent executes task in sandbox → opens CI-green PR | Frozen spec ledger + real-DB integration + SAST |
| **L4** | **Human-Governed Assembly Line** *(e.g., Minions / Fleet Factory)* | Intent Triage & Policy Owner | Async fleet runs Golden Path → sandbox → CI + AI reviewer → clean PR ready to merge | Ephemeral devboxes + bounded retries + Policy-as-Code + GitOps |
| **L5** | **Lights-Out ("Dark") Software Factory** | Spec Author, Scenario Curator & SLO Governor | End-to-end Spec → Build → Holdout Scenarios (DTU) → Signed Release → Canary → Self-Heal | Isolated Holdout Scenarios + DTU + SLSA Provenance + Automated Canary/TNR Rollback |

---

## 4. Reference Six-Stage Software Factory Architecture

```
                 REFERENCE 6-STAGE SOFTWARE FACTORY PIPELINE
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 1: SIGNAL INTAKE & EXECUTABLE SPECIFICATION                           │
│  [Issue / Ticket / Alert / Spec]                                            │
│   ├─ Ambiguity & Scope Gate (Reject or ask if acceptance criteria missing)  │
│   ├─ Compile Executable NLSpec + Non-Functional Constraints                 │
│   └─ Freeze hash-checked requirement ledger (`scripts/req-ledger.py`)       │
└────────────────────────────────────┬────────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 2: GOLDEN PATH & ISOLATED EXECUTION SANDBOX                           │
│   ├─ Provision Ephemeral Workspace (Git Worktree / Container / MicroVM)     │
│   ├─ Apply Golden Path Template (Repo layout, lint, types, OTel, Dockerfile)│
│   ├─ Inject Least-Privilege Tools via MCP Policy Gateway (Zero raw secrets) │
│   └─ Resolve Exact Runtime/Dep Versions from Manifest or Live LTS Registry  │
└────────────────────────────────────┬────────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 3: AUTONOMOUS BUILD & BOUNDED CONVERGENCE LOOP                        │
│   ├─ Execute One Atomic Slice at a Time (Red-Green TDD + Surgical Diffs)    │
│   ├─ Local Fast Feedback: Lint → Typecheck → Unit Tests → Build             │
│   ├─ Hard Budget Caps: Max Retry Ceiling (2–3 CI loops), Turn & Token Cap   │
│   └─ Fresh-Context Handoff + Claim Plane File Ownership (Reduce Collisions)│
└────────────────────────────────────┬────────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 4: THE EVALUATION WALL (INDEPENDENT VERIFICATION)                     │
│   ├─ Deterministic Gates: Full Regression Suite + Mutation/PBT + SAST/SCA   │
│   ├─ Digital Twin Universe (DTU): Local Behavioral Twins of External APIs   │
│   ├─ Holdout Scenarios: Hidden User-Story Acceptance Suite (Unseen by Coder)│
│   ├─ Live Runtime QA: Headless Browser / API / Contract / Performance Check │
│   └─ Satisfaction Gate: Binary Invariants (100%) + Behavioral Score >= Min  │
└────────────────────────────────────┬────────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 5: HERMETIC SUPPLY CHAIN & CRYPTOGRAPHIC ARTIFACT FACTORY             │
│   ├─ Reproducible Hermetic Build (Pinned Lockfiles + Base Image Digests)    │
│   ├─ Generate SBOM (CycloneDX / SPDX) + Vulnerability Gate (0 Critical/High)│
│   ├─ Emit SLSA Build Provenance + Sign Artifact & Attestations (Cosign)     │
│   └─ Policy-as-Code Admission Verification (OPA / Kyverno)                  │
└────────────────────────────────────┬────────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ STAGE 6: GITOPS PROGRESSIVE DELIVERY & SELF-HEALING FEEDBACK LOOP           │
│   ├─ Commit Signed Digest to Declarative GitOps Repo (ArgoCD / Flux)        │
│   ├─ Ephemeral Preview → Canary Traffic Shift (1% → 10% → 50% → 100%)       │
│   ├─ Continuous Telemetry Gate (Four Golden Signals + Error Budget Burn)    │
│   ├─ Test Auto-Rollback / FeatureOps Kill Switch against TNR safety bounds │
│   └─ Knowledge Compounding: Feed Incidents Back into Holdouts & Solutions   │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 5. Deep-Dive Factory Components & Contracts

### 5.1 Executable Specifications (`NLSpec`) & Frozen Ledgers
Every factory run starts with an unambiguous, machine-auditable specification artifact rather than a vague one-line prompt:
- **Functional Scenarios**: Concrete user-visible inputs, state transitions, and expected outputs.
- **Negative Constraints**: Explicit prohibitions (latency ceilings, forbidden dependencies, backward-compatibility guarantees, tenant isolation boundaries).
- **Acceptance Oracles**: Exact commands, HTTP contracts, database invariants, or UI journeys that prove correctness.
- **Immutable Contract**: Lock the spec into `.devskill/requirements.json` via `python3 scripts/req-ledger.py freeze` so downstream loops cannot silently drop or weaken criteria.

### 5.2 Holdout Scenarios & Satisfaction Evaluation
When autonomous pipelines ship high volumes of code, visible unit tests alone are vulnerable to overfitting ("teaching to the test"):
1. **Strict Read Isolation**: Store Holdout Scenarios in a separate repository, private CI artifact, or read-restricted directory that the code-generating sandbox **cannot mount or inspect**.
2. **End-to-End Behavioral Framing**: Write holdouts as black-box user journeys against public APIs, CLI outputs, or rendered UI accessibility trees—never coupled to private internal function names.
3. **Failure Feedback Without Leakage**: When a holdout fails during convergence, return a sanitized failure diagnostic (observed vs. expected user behavior) to the builder loop without leaking the full hidden scenario suite.
4. **Dual Gate Evaluation**:
   - **Hard Binary Gates (Must be 100%)**: Compilation, static types, zero regressions on existing tests, zero critical/high SAST/secret findings, zero schema/migration violations, and verified holdout invariants.
   - **Behavioral Satisfaction Score**: For probabilistic or UX-heavy scenarios (multi-step workflows, AI features, edge-case resilience), run multi-trial scenario evaluation and require meeting the declared satisfaction threshold (e.g., `>= 95%` pass rate across scenarios with `0` safety/data-loss failures).

### 5.3 Digital Twin Universe (DTU) Architecture
A Digital Twin Universe replaces fragile, rate-limited live external dependencies with deterministic, stateful local twins:

```
┌──────────────────────────────────────────────────────────────────┐
│ Application Under Test (Inside Isolated Factory Sandbox)         │
│  Config injected via env:                                        │
│   PAYMENTS_API_URL=http://dtu-payments:9001                      │
│   IDENTITY_ISSUER=http://dtu-oidc:9002                           │
│   OBJECT_STORAGE_URL=http://dtu-s3:9003                          │
│   WEBHOOK_SINK_URL=http://dtu-webhooks:9004                      │
└──────────────┬─────────────────┬─────────────────┬───────────────┘
               ▼                 ▼                 ▼
       [DTU: Payments]      [DTU: OIDC/IAM]   [DTU: S3 / Queue]
       • Real HTTP routes   • Real JWKS/JWT   • Real bucket ops
       • Stateful ledger    • Token rotation  • Chaos injection:
       • Webhook signing    • Expiry/revoked    503, 429, timeouts
```

**DTU Engineering Rules**:
- **Protocol Fidelity**: Twins speak the exact wire protocol (HTTP status codes, headers, HMAC webhook signatures, pagination cursors, idempotency semantics) of the real service—not trivial hardcoded `200 OK` stubs.
- **Fault & Chaos Injection**: Every twin exposes a control endpoint (`POST /__dtu/fault`) allowing holdout scenarios to inject `429 Too Many Requests`, `503 Service Unavailable`, network timeouts, clock skew, and duplicate webhook deliveries.
- **Contract Drift Auditing**: Periodically validate each twin against official OpenAPI/Protobuf schemas or recorded live-sandbox contract tests so twins never drift from upstream reality.

### 5.4 Declarative Factory Manifest (`factory.yaml`)

Standardize every repository's factory entrypoints in a single machine-readable manifest checked into repo root so any CI runner or autonomous agent knows the exact paved road:

```yaml
# factory.yaml — Universal Software Factory Contract
schema: devskill-factory
autonomy_level: L4 # L3 (supervised PR) | L4 (governed assembly line) | L5 (lights-out)

intake:
  require_frozen_ledger: true
  ledger_path: .devskill/requirements.json
  block_on_ambiguity: true

sandbox:
  isolation: microvm # worktree | container | microvm
  egress_policy: default-deny
  allow_standing_secrets: false
  max_ci_retries: 3
  max_wall_minutes: 30

golden_path:
  verify_manifest_versions: true # R-282: never assume hardcoded skill versions
  commands:
    install: "<repo-frozen-install-command>"
    lint: "<repo-lint-command>"
    typecheck: "<repo-typecheck-command>"
    unit_test: "<repo-unit-test-command>"
    integration_test: "<repo-integration-test-command>"
    build: "<repo-build-command>"

evaluation_wall:
  holdout_suite_ref: "external://org-holdouts/<service-name>"
  dtu_compose_file: "tests/dtu/compose.yaml"
  min_mutation_score: 0.80
  require_zero_regressions: true
  require_browser_qa: false # set true for web/frontend surfaces

supply_chain:
  sbom_format: cyclonedx-json
  require_slsa_provenance: true
  require_cosign_signature: true
  policy_engine: opa
  block_severities: [CRITICAL, HIGH]

delivery:
  strategy: gitops-canary # pr-only | gitops-canary | gitops-blue-green
  canary_steps_percent: [1, 10, 50, 100]
  soak_minutes_per_step: 5
  auto_rollback_on:
    error_rate_delta_pct: 0.5
    p99_latency_multiplier: 1.5
```

---

## 6. Governance, Security & Human-in-the-Loop Boundaries

Even in an L4/L5 Software Factory, certain **high-blast-radius domains** MUST enforce mandatory human approval gates unless explicitly exempted by organizational policy:
- Authentication, authorization, cryptography, and tenant-isolation boundary changes.
- Destructive or irreversible database schema migrations (contract phase drops).
- Infrastructure IAM permissions, network egress policy changes, and secret-management topology.
- Governance/harness modifications (`.github/workflows/`, `factory.yaml`, `AGENTS.md`, `CLAUDE.md`, `SKILL.md`, `.mcp.json`, policy rules).
- Billing, financial ledger invariants, and regulatory compliance controls.

**Anti-Amplification Principle**: A Software Factory amplifies your existing engineering discipline. Before raising autonomy from L3 → L4 → L5, verify that:
1. Your build and test suite is deterministic (< 1% flake rate).
2. Your deployment pipeline rolls back in < 2 minutes automatically.
3. Your observability stack detects regressions via SLO burn rates within minutes.

---

## 7. Common Factory Anti-Patterns

| Anti-Pattern | Failure Mode | Remediated Factory Standard |
|---|---|---|
| **Auto-Merging on Visible Unit Tests Alone** | Agents overfit tests or mock away real failures | Separate Evaluation Wall with isolated Holdout Scenarios + DTU |
| **Unbounded Retry Loops** | Infinite token burn & runaway CI bills on broken specs | Hard cap (`<= 3` CI retries) → fail closed & escalate to human triage |
| **Shared Mutable Build Runner** | Concurrent agents corrupt git index & leak env vars | Ephemeral isolated worktrees / containers / microVMs per task |
| **Standing Secrets Inside Agent Sandbox** | Prompt injection or rogue tool call exfiltrates prod keys | Host-side proxy credential injection + short-lived workload identity |
| **Mutable `:latest` Tags in GitOps** | Non-reproducible rollbacks & supply-chain tampering | Immutable SHA-256 image digests + Cosign signature + SLSA provenance |
| **Hardcoded Tool/Framework Versions in Templates** | Factory scaffolds EOL runtimes or breaks upgrades | Read project manifests + query live official LTS releases (`R-281`, `R-282`) |
| **Skipping Post-Incident Feedback** | Factory repeats identical production failures | Every rollback/incident MUST add a permanent Holdout Scenario + solution doc |

---

## 8. Factory Readiness Verification Checklist

- [ ] **Executable Intake**: Every automated task compiles into a frozen spec ledger (`req-ledger.py freeze`) with explicit negative constraints.
- [ ] **Isolated Execution**: Every run executes inside a clean, ephemeral sandbox with default-deny egress and zero standing credentials.
- [ ] **Golden Path Compliance**: Repository declares deterministic install, lint, typecheck, test, and build commands in `factory.yaml` / CI config.
- [ ] **Independent Evaluation Wall**: Holdout Scenarios are unreadable by the builder agent; external APIs run against a deterministic DTU with chaos fault injection.
- [ ] **Supply Chain Integrity**: Pipeline emits CycloneDX/SPDX SBOM, SLSA provenance, Cosign signature, and passes OPA/Kyverno policy admission.
- [ ] **Self-Healing Rollout**: GitOps controller deploys pinned digests via progressive Canary/Blue-Green with automated SLO-based rollback verified via drill.
- [ ] **Compounding Loop**: Every escaped defect produces both a new regression/holdout scenario and an updated institutional knowledge doc.

<!-- devskill:eof path=agents/software-factory.md read-check=3bd61b -->
