# 🧬 Evolutionary Architecture, Continuous Delivery & Team Cognitive Load (`evolutionary-delivery-architecture.md`)

> **Standard Identifier**: `SEC-FOUNDATIONS-EVOLUTION-001`  
> **Status**: Active / Production Standard  
> **Canonical Sources**: Neal Ford, Rebecca Parsons & Patrick Kua (*Building Evolutionary Architectures*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*), Neal Ford, Mark Richards, Pramod Sadalage & Zhamak Dehghani (*Software Architecture: The Hard Parts*), Jez Humble & David Farley (*Continuous Delivery*), Nicole Forsgren, Jez Humble & Gene Kim (*Accelerate*), Matthew Skelton & Manuel Pais (*Team Topologies*), Fred Brooks (*The Mythical Man-Month*)  
> **Related Rules**: [`RULES.md`](../../RULES.md) (`R-018`, `R-038`, `R-108`, `R-157`, `R-158`, `R-164`, `R-165`, `R-182`, `R-194`, `R-236`, `R-244`)  
> **Attribution note**: ideas are paraphrased and credited to the book that develops them. Tool names are examples of a category; verify current syntax against each tool's documentation. Benchmarks from industry research change between report editions and are described qualitatively here.

---

## 1. Automated Architectural Fitness Functions (*Building Evolutionary Architectures* — Ford, Parsons, Kua)

The book's central claim is that architecture can support guided, incremental change if the properties you care about are protected by objective checks. It borrows the term from evolutionary computing: an **architectural fitness function** is any mechanism that gives an objective integrity assessment of one or more architectural characteristics. In practice that means an executable check — a test, a linter rule, a metric threshold, a monitor — rather than a diagram or a review comment (`R-244`).

| Architectural Characteristic | Concrete Automated Fitness Function |
| :--- | :--- |
| **Layer Isolation / No Circular Imports** | `dependency-cruiser` (TS/JS), `import-linter` (Python), `ArchUnit` (Java/Kotlin), `depguard` via `golangci-lint` (Go), or a small custom test (1.2) forbidding `domain/` from importing `infra/` or `http/` |
| **Frontend Bundle & Performance Budget** | CI fails if the main JS chunk exceeds an agreed budget or lab metrics (LCP, CLS) regress beyond tolerance |
| **API Backward Compatibility** | OpenAPI diff (`oasdiff breaking`) or `buf breaking` blocking removal/renaming of published fields (`R-018`) |
| **Database Migration Safety** | Migration linter (`squawk`, `strong_migrations`) blocking lock-heavy DDL (`R-108`) |
| **Security & Hygiene Invariants** | Secret scanning, dependency and image vulnerability scanning, pattern gates such as this repository's `scripts/ci-gate.sh` |
| **Resilience** | Scheduled fault-injection exercises verifying breakers trip and fallbacks keep responses within SLO |

> **Rule (`R-244`)**: Any architectural rule important enough to write in an ADR SHOULD be backed by an automated fitness function within the same milestone. An ADR without one describes an intention; with one, it describes the system.

### 1.1 Classifying Fitness Functions

The book classifies them along several axes; the classification tells you where each check should run.

| Axis | Options | Meaning | Where it runs |
|---|---|---|---|
| Scope | **Atomic** / **Holistic** | One characteristic in isolation vs several interacting (security *and* latency under load) | Atomic: unit-test stage. Holistic: integration or production-like environment |
| Cadence | **Triggered** / **Continual** | Runs on an event (commit, deploy) vs constantly (monitoring) | CI vs observability stack |
| Result | **Static** / **Dynamic** | Fixed pass/fail threshold vs threshold that depends on context (e.g., scale) | — |
| Invocation | **Automated** / **Manual** | Prefer automated; some (legal review, exploratory security testing) stay manual | Pipeline vs checklist |
| Time | **Temporal** | A check with a clock: "this must be removed/upgraded by a date" | Scheduled job |

An SLO burn-rate alert (see [`distributed-systems-reliability.md`](distributed-systems-reliability.md)) is a continual, holistic fitness function for availability; an import rule is a triggered, atomic one for modularity. Both are "architecture tests".

### 1.2 Structural Fitness Functions as Executable Tests

**Dependency-free version.** A layer rule needs nothing more than the language's own parser. This test fails the build when the domain layer imports outward:

```python
import ast
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[1] / "src" / "shop"

# layer directory -> module prefixes it must never import
FORBIDDEN_IMPORTS: dict[str, tuple[str, ...]] = {
    "domain": ("shop.infrastructure", "shop.api", "sqlalchemy", "fastapi", "httpx"),
    "application": ("shop.api", "fastapi"),
}


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module)
    return modules


def is_under(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(prefix + ".")


def test_layers_do_not_import_outward() -> None:
    violations: list[str] = []
    for layer, banned in FORBIDDEN_IMPORTS.items():
        for source_file in sorted((SOURCE_ROOT / layer).rglob("*.py")):
            for module in sorted(imported_modules(source_file)):
                if any(is_under(module, prefix) for prefix in banned):
                    violations.append(f"{source_file.relative_to(SOURCE_ROOT)} imports {module}")
    assert not violations, "Layer rule violated:\n" + "\n".join(violations)
```

**Tool-based versions** express the same rule declaratively and also catch cycles and transitive paths. Python with `import-linter`:

```toml
[tool.importlinter]
root_package = "shop"

[[tool.importlinter.contracts]]
name = "Layered architecture: api -> application -> domain"
type = "layers"
layers = [
    "shop.api",
    "shop.application",
    "shop.domain",
]

[[tool.importlinter.contracts]]
name = "Billing and catalog contexts are independent"
type = "independence"
modules = [
    "shop.billing",
    "shop.catalog",
]
```

TypeScript with `dependency-cruiser`:

```js
/** .dependency-cruiser.cjs */
module.exports = {
  forbidden: [
    {
      name: "domain-is-pure",
      severity: "error",
      comment: "Domain code must not depend on infrastructure or HTTP adapters.",
      from: { path: "^src/domain" },
      to: { path: "^src/(infrastructure|http)" },
    },
    {
      name: "no-circular",
      severity: "error",
      from: {},
      to: { circular: true },
    },
  ],
};
```

Java with ArchUnit:

```java
import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses;

import com.tngtech.archunit.junit.AnalyzeClasses;
import com.tngtech.archunit.junit.ArchTest;
import com.tngtech.archunit.lang.ArchRule;

@AnalyzeClasses(packages = "com.acme.shop")
class LayerRulesTest {

    @ArchTest
    static final ArchRule domainDoesNotDependOnInfrastructure =
        noClasses().that().resideInAPackage("..domain..")
            .should().dependOnClassesThat().resideInAnyPackage("..infrastructure..", "..web..");
}
```

**Contract compatibility** as a pipeline step (the base revision is whatever is currently published to consumers):

```bash
set -euo pipefail
BASE_REF="${BASE_REF:-origin/main}"

git show "${BASE_REF}:api/openapi.yaml" > "${RUNNER_TEMP:-/tmp}/openapi.base.yaml"
oasdiff breaking "${RUNNER_TEMP:-/tmp}/openapi.base.yaml" api/openapi.yaml --fail-on ERR

buf breaking --against ".git#ref=${BASE_REF}"
```

### 1.3 Ratchets: Adopting a Rule in a Codebase That Already Violates It

A rule that fails on day one gets disabled. Record the current violation count as a baseline, fail only when it *increases*, and lower the baseline as violations are fixed — the count can only move one way.

```python
import json
from pathlib import Path

BASELINE_FILE = Path(__file__).with_name("architecture_baseline.json")


def check_ratchet(rule: str, current_violations: int) -> None:
    baseline: dict[str, int] = json.loads(BASELINE_FILE.read_text(encoding="utf-8"))
    allowed = baseline[rule]
    assert current_violations <= allowed, (
        f"{rule}: {current_violations} violations, baseline allows {allowed}. "
        "New code must not add violations."
    )
    if current_violations < allowed:
        baseline[rule] = current_violations
        BASELINE_FILE.write_text(json.dumps(baseline, indent=2, sort_keys=True) + "\n", encoding="utf-8")
```

Commit the baseline file; a lowered number shows up in review as progress, and raising it by hand is a visible, reviewable act.

### 1.4 Temporal Fitness Functions

Temporary decisions (a compatibility shim, a pinned dependency, a migration flag) become permanent because nothing forces the follow-up. Give them a clock. Because a date-dependent check makes a build non-reproducible, run it in a scheduled job that opens an issue rather than in the merge gate:

```python
import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# (path that must be gone, date after which its presence is a failure) — dates are illustrative
EXPIRING_ARTIFACTS: list[tuple[str, datetime.date]] = [
    ("src/shop/checkout/legacy_tax_adapter.py", datetime.date(2030, 3, 31)),
]


def test_temporary_code_is_removed_on_schedule() -> None:
    today = datetime.date.today()
    overdue = [
        f"{relative_path} (due {due.isoformat()})"
        for relative_path, due in EXPIRING_ARTIFACTS
        if today > due and (REPO_ROOT / relative_path).exists()
    ]
    assert not overdue, "Temporary code past its removal date: " + ", ".join(overdue)
```

### 1.5 Choosing and Maintaining Fitness Functions

| Decision | Heuristic |
|---|---|
| Which characteristics to guard | The three to five that an ADR names as reasons for the architecture. Guarding everything produces noise and gets ignored. |
| Threshold value | Start from the current measured value (ratchet), not an aspirational one |
| Gate or report | Deterministic, fast checks gate merges. Noisy or environment-sensitive ones (latency, lab performance scores) report trends and gate only on large regressions measured over several runs |
| Suppressions | Allowed only inline, with a reason and an owner; an unexplained exclude list is the rule quietly being deleted |

Failure modes: a check that is flaky is soon bypassed; a check nobody understands is deleted in the first refactor that trips it (link each one to its ADR); a metric proxy (coverage percentage, cyclomatic threshold) gets optimized instead of the property it stood for.

---

## 2. Managing Coupling & Distributed Trade-Offs (*Fundamentals of Software Architecture*; *Software Architecture: The Hard Parts*)

Richards and Ford open *Fundamentals* with two "laws": everything in software architecture is a trade-off, and *why* is more important than *how*. *The Hard Parts* applies that to distributed architectures, where the trade-offs have no best-practice answer and must be analyzed per case.

### 2.1 Connascence Taxonomy (Measure & Reduce Coupling)

Connascence was defined by Meilir Page-Jones and is presented in *Fundamentals of Software Architecture* as a finer-grained vocabulary than "coupling": two components are **connascent** if a change in one requires a change in the other to keep the system correct. **Static** connascence is visible in source code; **dynamic** connascence exists only at runtime and is therefore harder to detect. Listed from weakest to strongest:

| Kind | Form | Components must agree on | Example | Refactor toward |
|---|---|---|---|---|
| Static | **Name** | The name of an entity | Calling `order.total()` | — (the baseline; unavoidable) |
| Static | **Type** | The type of an entity | A parameter must be `Money` | — (checked by the compiler/type checker) |
| Static | **Meaning** (Convention) | The meaning of particular values | `status == 2` means "shipped"; `-1` means "not found" | Named constants/enums (`R-038`) → Name |
| Static | **Position** | The order of values | `create_user("ann", "lee", True, False)` | Keyword/named arguments or a parameter object → Name |
| Static | **Algorithm** | A particular algorithm | Client and server each implement the same checksum or hashing scheme | One shared implementation, or a published spec with conformance tests |
| Dynamic | **Execution** | The order of execution | `set_recipient()` must be called before `send()` | An API where the wrong order cannot be expressed |
| Dynamic | **Timing** | The timing of execution | Two threads racing on shared state | Synchronization, or remove the sharing |
| Dynamic | **Value** | Values that must change together | Two services' records that must be updated in one distributed transaction | Put the related values in one component/transaction |
| Dynamic | **Identity** | Referencing the same instance | Two components must use the same queue or cache instance | Pass the instance explicitly; single owner |

Three properties decide how much a given connascence costs: **strength** (the table's order — stronger forms are harder to discover and refactor), **locality** (how far apart the connascent elements are), and **degree** (how many elements are involved). The guidelines attributed to Page-Jones, as the book presents them: minimize overall connascence by breaking the system into encapsulated elements; minimize what crosses encapsulation boundaries; maximize connascence *within* them. Two derived rules of thumb: convert strong forms to weaker ones, and the further apart two elements are, the weaker the connascence between them should be.

```python
# Position + Meaning: the reader cannot tell what True/False mean; swapping them still type-checks.
def create_user_positional(first: str, last: str, is_admin: bool, send_welcome: bool) -> dict[str, object]:
    return {"first": first, "last": last, "is_admin": is_admin, "send_welcome": send_welcome}


# Refactored to Name: keyword-only arguments make call sites self-describing and order-independent.
def create_user(*, first: str, last: str, is_admin: bool = False, send_welcome: bool = True) -> dict[str, object]:
    return {"first": first, "last": last, "is_admin": is_admin, "send_welcome": send_welcome}


# Execution order: the caller can forget connect() or call send() first.
class FragileMailer:
    def __init__(self) -> None:
        self._connected = False
        self._recipient: str | None = None

    def connect(self) -> None:
        self._connected = True

    def set_recipient(self, address: str) -> None:
        self._recipient = address

    def send(self, body: str) -> str:
        if not self._connected or self._recipient is None:
            raise RuntimeError("connect() and set_recipient() must be called before send()")
        return f"to={self._recipient} body={body}"


# Refactored: one call carries everything it needs, so no order exists to get wrong.
class Mailer:
    def send(self, *, recipient: str, body: str) -> str:
        return f"to={recipient} body={body}"
```

**Across service boundaries** only Name and Type (a versioned schema) are cheap. A shared database table is Identity connascence between services; a synchronous multi-service transaction is Value connascence; "call A before B" protocols are Execution connascence. Each is a sign the boundary is in the wrong place or the contract is incomplete. Practical heuristic for signatures: beyond about three positional parameters, switch to named parameters or an options object.

### 2.2 Modularity Before Microservices (The Decomposition Checklist)

*The Hard Parts* frames service granularity as a balance of forces rather than a size target. **Granularity disintegrators** are reasons to split a service; **granularity integrators** are reasons to keep (or put) things together. Split only when a disintegrator outweighs the integrators and the distributed-systems cost (latency, partial failure, eventual consistency, operational overhead).

| Disintegrators — reasons to split | Integrators — reasons to keep together |
|---|---|
| **Service scope and function**: the service does several unrelated things | **Database transactions**: the operations need one ACID transaction |
| **Code volatility**: one part changes far more often than the rest | **Workflow and choreography**: the parts constantly call each other |
| **Scalability and throughput**: parts have very different load | **Shared code**: they share substantial domain logic (not just utilities) |
| **Fault tolerance**: a crash in one part should not take down the other | **Data relationships**: the data is tightly related and queried together |
| **Security**: parts need different access levels or isolation | |
| **Extensibility**: new variants are expected and should plug in separately | |

- **Not disintegrators**: "microservices are modern", team preference, or a desire for a rewrite. If a proposed split leaves the two halves needing a distributed transaction or chatty synchronous calls, the integrators have won.
- **Architecture quantum**: the books' term for an independently deployable artifact with high functional cohesion and its synchronous dependencies. Services that must call each other synchronously to function are, for availability and scaling purposes, one quantum — which is a useful test of whether a split bought any independence.
- **Sequence**: modularize in place first (enforce module boundaries with 1.2), then separate the data ownership, and only then extract a deployable. Extraction with a still-shared database is the most common way to get the costs of both architectures.

**Distributed workflows (sagas)**. When a workflow genuinely spans data owners, the book analyzes sagas along three dimensions — communication (synchronous/asynchronous), consistency (atomic/eventual), and coordination (orchestrated/choreographed) — giving eight named combinations, from the "Epic Saga" (synchronous, atomic, orchestrated: closest to a traditional transaction and the most coupled) to the "Anthology Saga" (asynchronous, eventual, choreographed: the least coupled and the hardest to reason about). The coordination choice is the one made most often:

| | Orchestration | Choreography |
|---|---|---|
| Mechanism | A coordinator invokes each step and owns the workflow state | Each service reacts to events and emits its own |
| Choose when | Multi-step business workflows with error handling, compensation (`R-194`), timeouts, and a need to answer "where is order 123?" | Simple fan-out reactions where steps are independent and adding a consumer should not touch the producer |
| Avoid when | The orchestrator starts absorbing domain logic that belongs to the services | The workflow has many failure branches — the state machine then exists only implicitly, spread across services |
| Main cost | Coordinator is a coupling point and must be highly available | Hard to see, test, and change the end-to-end flow |

Either way, every step needs an idempotent implementation and a defined compensation or forward-recovery action.

---

## 3. High-Velocity Delivery: *Continuous Delivery* (Humble & Farley) & *Accelerate* (Forsgren, Humble & Kim)

### 3.1 The Deployment Pipeline

Humble and Farley's core construct is the **deployment pipeline**: an automated implementation of the path from commit to release, in which every change produces a release candidate that is progressively given more evidence or rejected.

```
commit ─► COMMIT STAGE ──────► ACCEPTANCE STAGE ─────► LATER STAGES ───────► RELEASE
          compile, unit tests,  deploy to prod-like     capacity, security,   push-button or
          static analysis,      env, automated          exploratory/manual    automatic, same
          BUILD ARTIFACT ONCE   acceptance tests        as required           artifact + scripts
          (minutes)             (longer)
```

Principles from the book that carry the most weight:
- **Build binaries once**: promote the same immutable artifact (for containers, the same image digest) through every environment; never rebuild per environment. Environment differences live in configuration, not in the artifact.
- **Deploy the same way to every environment**, so the deployment process itself is tested many times before production.
- **Keep `main` releasable**: when the pipeline fails, fixing or reverting takes priority over new work. A red pipeline that people work around stops carrying information.
- **If it hurts, do it more frequently, and bring the pain forward**: integration, deployment, and migration get easier when done in small increments often.
- **Done means released**: work that is merged but not deployable is inventory, not progress.
- **Separate deployment from release**: ship code dark behind a flag and expose it later (see [`feature-flags.md`](../../workflows/feature-flags.md), [`deployment-strategies.md`](../../pipelines/deployment-strategies.md)).

### 3.2 The Four Key Metrics (DORA)

*Accelerate* reports survey-based research finding that software delivery performance can be measured with four metrics, and that higher-performing organizations do well on throughput *and* stability together — the two are not a trade-off, because small batches make both faster delivery and easier recovery possible.

| DORA Metric | Kind | Definition | Primary Engineering Enablers |
| :--- | :--- | :--- | :--- |
| **Deployment Frequency** | Throughput | How often the organization deploys to production | Small changes (`R-165`), feature flags, automated pipeline |
| **Lead Time for Changes** | Throughput | Time from a change being committed to it running in production | Trunk-based development with short-lived branches, fast and reliable tests |
| **Change Failure Rate** | Stability | Share of production deployments that cause degraded service and need remediation (rollback, hotfix, patch) | Tests before merge, contract tests, progressive rollout (`R-157`), expand/contract migrations |
| **Failed Deployment Recovery Time** (originally "time to restore service") | Stability | How long it takes to restore service after a failed change | Fast rollback of immutable artifacts (`R-158`), kill switches, observability |

The research groups teams into performance clusters and publishes the cluster boundaries annually; the top cluster has consistently been characterized by on-demand deployment, lead and recovery times measured in hours or less rather than weeks, and a low change failure rate. The exact thresholds and even the metric set have been revised across report editions, so compare against the current report rather than a remembered number, and above all against your own trend.

### 3.3 Measuring the Metrics

Sources: the deploy system (one record per production deployment with timestamp, service, commit range, outcome), version control (commit timestamps), and the incident tracker (incident linked to the deployment that caused it).

```sql
-- Deployment frequency: successful production deployments per service per week.
SELECT service, date_trunc('week', deployed_at) AS week, count(*) AS deployments
FROM   deployments
WHERE  environment = 'production' AND status = 'succeeded'
GROUP  BY service, week;

-- Lead time for changes: median hours from commit to production, per service, last 90 days.
SELECT d.service,
       percentile_cont(0.5) WITHIN GROUP (
           ORDER BY extract(epoch FROM d.deployed_at - c.committed_at) / 3600.0
       ) AS median_lead_time_hours
FROM   deployment_commits c
JOIN   deployments d ON d.deployment_id = c.deployment_id
WHERE  d.environment = 'production' AND d.status = 'succeeded'
  AND  d.deployed_at >= now() - interval '90 days'
GROUP  BY d.service;

-- Change failure rate: share of deployments linked to an incident, rollback, or hotfix.
SELECT service,
       round(100.0 * count(*) FILTER (WHERE caused_failure) / count(*), 1) AS change_failure_pct
FROM   deployments
WHERE  environment = 'production' AND deployed_at >= now() - interval '90 days'
GROUP  BY service;

-- Failed deployment recovery time: median hours from failure start to restoration.
SELECT d.service,
       percentile_cont(0.5) WITHIN GROUP (
           ORDER BY extract(epoch FROM i.resolved_at - i.started_at) / 3600.0
       ) AS median_recovery_hours
FROM   incidents i
JOIN   deployments d ON d.deployment_id = i.caused_by_deployment_id
WHERE  i.resolved_at IS NOT NULL AND i.started_at >= now() - interval '90 days'
GROUP  BY d.service;
```

Measurement rules:
- Use **medians or percentiles**, not means; lead-time distributions have long tails.
- Decide once what counts: is a config or flag change a deployment? Is a rollback a failure? (It is, under the definition above.) Record the definitions next to the queries.
- "Lead time for changes" starts at commit, not at ticket creation; time spent before coding is a separate (product) lead time.
- Measure **per service or team, as a trend**. The metrics describe a delivery system; using them to rank individuals or teams invites gaming — splitting deploys to inflate frequency, or not recording incidents.
- Read the four together. Frequency rising while change failure rate also rises is not improvement.

### 3.4 What Moves the Metrics

*Accelerate* identifies capabilities associated with better delivery performance. Those most directly under an engineer's or agent's control:

| Capability | Mechanism by which it helps |
|---|---|
| **Trunk-based development** (short-lived branches merged at least daily, few active branches) | Smaller merges, fewer conflicts, integration problems found within a day |
| **Small batch size** (`R-164`, `R-165`) | Less to review, test, and roll back; a failure implicates few changes |
| **Comprehensive, fast automated tests** owned by developers | Confidence to deploy without manual regression phases |
| **Deployment automation** | Removes manual steps as a source of delay and error |
| **Loosely coupled architecture** | A team can test and deploy its part without coordinating with others — the research found this to be among the strongest predictors |
| **Version control for everything** (code, config, infrastructure, migrations) | Reproducible environments and auditable change |
| **Monitoring and proactive notification** | Shorter detection time, hence shorter recovery |

Batch-size intuition: if each change independently has a small probability `p` of causing a failure, a release of `n` changes fails with probability `1 − (1 − p)^n` and, when it fails, any of the `n` may be the cause. With `p = 2%`, one change fails 2% of the time and a batch of 30 fails about 45% of the time (`1 − 0.98^30 ≈ 0.455`). The numbers are illustrative; the shape — risk and diagnosis cost grow with batch size — is the argument for deploying small changes often.

---

## 4. Conceptual Integrity & Cognitive Load (*The Mythical Man-Month* — Brooks; *Team Topologies* — Skelton & Pais)

### 4.1 Brooks

- **Essential vs. Accidental Complexity** ("No Silver Bullet", included in the anniversary edition):
  - *Essential complexity* is inherent in the problem (tax law, double-entry accounting, clinical safety rules). It can be organized but not removed.
  - *Accidental complexity* comes from the tools and the way we chose to build (over-engineered abstractions, boilerplate, flaky builds, inconsistent conventions). Brooks argued no single technique would give an order-of-magnitude gain precisely because most remaining difficulty is essential; the practical consequence is to remove accidental complexity relentlessly (`R-182`) and spend design effort on the essential part.
- **Conceptual Integrity**: Brooks called it the most important consideration in system design — a system that reflects one coherent set of design ideas is easier to learn and extend than one with many good but uncoordinated ideas. In a codebase: one error envelope (for HTTP, RFC 9457 problem details), one authentication pattern, one logging schema, one way to access data. For agents this is concrete: follow the pattern already present even when another is equally valid.
- **Brooks's Law**: adding people to a late software project makes it later. New people need training from the existing team, and communication paths grow as `n(n − 1) / 2`: 5 people have 10 pairwise channels, 10 have 45, 20 have 190. The work must be partitionable into pieces with narrow interfaces before more hands help — which is an architectural property.
- **Second-System Effect**: the successor to a lean first system tends to be overloaded with every feature deferred the first time. A reason to distrust big-bang rewrites (see [`software-design-craft.md`](software-design-craft.md)).

### 4.2 Team Topologies

**Conway's Law** (Melvin Conway): organizations produce designs that copy their communication structures. The **Inverse Conway Maneuver** uses this deliberately: shape teams to match the architecture you want, because the architecture will drift toward the team structure regardless.

Skelton and Pais propose four team types and three interaction modes, with **team cognitive load** as the sizing constraint.

| Team type | Purpose |
|---|---|
| **Stream-aligned** | Owns a flow of work end to end for a slice of the business domain; the primary type — the others exist to reduce its load |
| **Platform** | Provides internal services that stream-aligned teams consume self-service, so they do not need to build or understand the underlying detail |
| **Enabling** | Specialists who help stream-aligned teams acquire a capability, then step away |
| **Complicated-subsystem** | Owns a part that needs deep specialist knowledge (a pricing engine, a codec, a model-serving core) |

| Interaction mode | What it is | Use when | Smell if misused |
|---|---|---|---|
| **Collaboration** | Two teams work closely together for a period | Discovery: a new boundary, technology, or API is still being figured out | Permanent collaboration — the boundary is wrong or responsibilities are blurred |
| **X-as-a-Service** | One team consumes what another provides with minimal interaction | The boundary is well understood and the provided thing is reliable and documented | Consumers file tickets and wait — it is a dependency with a queue, not a service |
| **Facilitating** | One team helps another learn or remove an obstacle | Capability gaps; adoption of a new practice | The enabling team ends up doing the work permanently |

Interaction modes are meant to change over time: collaborate to discover an interface, then move to X-as-a-Service once it is stable.

**Cognitive load** (the book applies John Sweller's categories to teams): *intrinsic* (inherent to the task — the language, the fundamentals), *extraneous* (imposed by the environment — cryptic build scripts, undocumented setup, bespoke deploy steps), and *germane* (the business domain itself, where attention is valuable). Design goal: minimize extraneous load, train to reduce intrinsic load, and leave capacity for germane load. Limit the number and complexity of domains one team owns; when a team cannot keep up with its domains, split along a **fracture plane** — a natural seam such as a bounded context, regulatory boundary, change cadence, risk profile, or technology.

**Platform as product**: a platform reduces load only if it is easier to use than doing without it. The book's term is the **thinnest viable platform** — possibly just documented conventions and templates (in this library, [`scaffolding/`](../../scaffolding/README.md) plays that role) — grown when stream-aligned teams demonstrably need more.

### 4.3 Architecture and Team Decisions Together

| Observation | Likely cause | Response |
|---|---|---|
| Most changes need PRs in several teams' code | Boundaries cut across the flow of change | Re-draw module ownership along bounded contexts; measure with co-change analysis of version-control history |
| A team waits on another for every release | Hidden X-as-a-Service with a queue | Make it self-service, or move the capability into the stream-aligned team |
| One module is edited by everyone | No owner; it has become a shared kernel by accident | Assign ownership (code-owner rules) and a narrow interface |
| Services always deploy together | Split without real independence (one architecture quantum, 2.2) | Merge them, or fix the synchronous coupling |
| Onboarding takes weeks | High extraneous load | Golden-path templates, one-command setup, documented conventions |

---

## 5. Decision Heuristics & Failure Modes

| Failure mode | Mechanism | Prevention |
|---|---|---|
| Architecture rule exists only in a document | Nothing fails when it is broken; drift is discovered months later | Fitness function in the same milestone (1.2) |
| Fitness function introduced as a hard gate on a violating codebase | Immediately red, immediately disabled | Ratchet from the current baseline (1.3) |
| Metric becomes the goal | Coverage or deploy counts are gamed; the property they stood for does not improve | Pair each metric with a counter-metric; review trends, not targets |
| "Temporary" shim outlives its purpose | No forcing function for removal | Temporal fitness function (1.4); flag expiry dates |
| Service split by noun ("User service", "Order service") | Every use case spans several services; chatty calls and distributed transactions | Split by disintegrators and data ownership (2.2), not by entity |
| Shared database between services | Identity/Value connascence across a boundary; schema changes need multi-team coordination | One owner per table; others use its API or its events |
| Choreography for a complex workflow | No single place shows or tests the flow | Orchestrate workflows that have compensation and timeouts |
| Long-lived feature branches | Large merges, late integration failures, long lead time | Trunk-based development plus flags |
| Rebuilding the artifact per environment | What was tested is not what ships | Build once, promote by digest |
| Adding people to speed up a tightly coupled codebase | Communication overhead outgrows capacity (Brooks's Law) | Decouple first so work can proceed in parallel |
| Platform team as a ticket queue | Stream-aligned teams blocked; shadow tooling appears | Self-service interfaces; treat the platform as a product |

Quick selection guide:

| You need to... | Use |
|---|---|
| Keep a boundary from eroding | A structural fitness function in CI (1.2) |
| Judge whether two components are too entangled | Connascence strength × locality × degree (2.1) |
| Decide whether to extract a service | Disintegrators vs integrators, then the quantum test (2.2) |
| Know whether delivery is improving | Four key metrics as a trend, read together (3.2–3.3) |
| Reduce lead time | Smaller batches and trunk-based development before any tooling purchase (3.4) |
| Decide how two teams should work together | Interaction mode by maturity of the boundary (4.2) |

---

## 6. Verification Checklist

- [ ] Key architectural boundaries (layer isolation, API compatibility, migration safety) are checked by automated fitness functions, each traceable to an ADR (`R-244`).
- [ ] New rules on existing code were introduced with a ratchet baseline rather than a blanket exclusion.
- [ ] Temporary shims and flags have an expiry that something checks.
- [ ] Cross-service interfaces rely only on weak static connascence (named, versioned schemas); no shared mutable database tables.
- [ ] Functions with more than about three positional parameters use named parameters or a parameter object.
- [ ] Any proposed service extraction names its disintegrator and shows the halves do not need a distributed transaction.
- [ ] Multi-step cross-service workflows have explicit coordination, idempotent steps, and compensations (`R-194`).
- [ ] The delivery pipeline builds one immutable, digest-pinned artifact and promotes it across environments.
- [ ] Branches are short-lived (about a day or two) and incomplete capabilities are hidden behind feature flags.
- [ ] The four delivery metrics are computed from deploy and incident records with written definitions, and reviewed as trends.
- [ ] Accidental complexity and redundant abstractions are pruned before merging (`R-182`, `R-236`).

<!-- devskill:eof path=sections/architecture-foundations/evolutionary-delivery-architecture.md read-check=f63e12 -->
