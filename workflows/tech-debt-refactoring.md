# 🧹 Technical Debt Management & Safe Refactoring

> **Standard Identifier**: `WF-TECH-DEBT-REFACTOR-001`  
> **Status**: Active / Production Standard  
> **Target Audience**: All Engineers, Tech Leads, Engineering Managers, AI Coding Agents  
> **Classification**: Level 4 Workflow Standard  
> **Governing Rules**: **R-015**, **R-016**, **R-024**, **R-096**, **R-108**, **R-165**, **R-239**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Refactoring changes structure without changing behavior, and you can only claim "without changing behavior" if something would have told you otherwise. Pin behavior with tests first, move in steps small enough to revert individually, and keep the system shippable after every step.*

Technical debt is a useful metaphor only if both halves are kept: **principal** (the cost to fix) and **interest** (the recurring cost of not fixing). Debt in code nobody touches accrues almost no interest and can be left alone indefinitely. Debt in the path of every feature compounds weekly. Prioritization is therefore about interest, not about how ugly the code is.

Principles:

1. **Make debt visible and priced.** An unrecorded shortcut is not debt, it is a surprise.
2. **Pay where the interest is.** Refactor code you are about to change or that repeatedly causes incidents; leave stable ugliness alone.
3. **Separate structural changes from behavioral changes.** Never in the same commit; preferably not in the same PR.
4. **Incremental over big-bang.** Every intermediate state is deployable. Long-lived refactoring branches are how refactors die.
5. **Scope is a contract.** Unrequested refactoring inside an unrelated task is a defect in the PR, not a bonus (R-016).

---

## 2. Debt Taxonomy

### 2.1 By Origin (deliberate/inadvertent × prudent/reckless)

| | **Deliberate** | **Inadvertent** |
| :--- | :--- | :--- |
| **Prudent** | "Ship now with the simple design; we know the limit and have a ticket to revisit at N customers." Acceptable — record it. | "Now that it is built, we see how it should have been designed." Unavoidable learning — record it when discovered. |
| **Reckless** | "No time for tests or design." A decision to accept unpriced risk — escalate rather than normalize. | "What is layering?" A skills gap — address through review and training, not only a ticket. |

Only the prudent-deliberate quadrant is debt taken on purpose. The value of the classification is in the response: prudent debt gets a register entry and a trigger; reckless debt gets a process fix.

### 2.2 By Kind

| Kind | Symptoms | Typical interest |
| :--- | :--- | :--- |
| **Code** | Duplication, long functions, unclear names, dead code | Slower changes, more review time |
| **Design / architecture** | Wrong boundaries, cyclic dependencies, shared mutable state, leaky abstractions | Changes ripple across modules; parallel work conflicts |
| **Test** | Missing coverage on critical paths, flaky or slow suites, tests coupled to implementation | Fear of change; regressions reach production |
| **Dependency / platform** | Outdated frameworks, EOL runtimes, forks of upstream libraries | Security exposure; blocked upgrades (see [`dependency-upgrade-maintenance.md`](dependency-upgrade-maintenance.md)) |
| **Data / schema** | Overloaded columns, missing constraints, denormalized copies that disagree | Incorrect data; expensive migrations later |
| **Build / infrastructure** | Slow CI, manual deploy steps, snowflake environments | Every change pays the tax |
| **Documentation / knowledge** | Tribal knowledge, stale docs, no ADRs | Onboarding time; repeated mistakes (see [`documentation-adr-standards.md`](documentation-adr-standards.md)) |
| **Operational** | Noisy alerts, missing runbooks, no capacity headroom | On-call load; slow incident recovery |

---

## 3. Debt Register

One register per team or system, in the issue tracker (with a label) or as a file under version control. A register entry must be specific enough that someone else could act on it.

```yaml
# docs/tech-debt.yaml
- id: TD-031
  title: Order pricing logic duplicated in API, worker and reporting job
  kind: design
  origin: prudent-deliberate
  location: ["services/api/pricing.py", "worker/tasks/reprice.py", "reports/revenue.py"]
  introduced: 2029-06-12
  owner: team-checkout
  interest:
    description: Every pricing rule change is made three times; two incidents from divergence in the last two quarters.
    change_frequency: high        # how often the affected code is touched
    drag: high                    # extra effort per change
    risk: medium                  # likelihood x impact of failure caused by the debt
    spread: growing               # is new code copying the pattern?
  principal:
    estimate: M                   # S (< 1 day), M (days), L (weeks), XL (months)
    approach: Extract pricing module with characterization tests; migrate callers one at a time.
  trigger: Before the tiered-discount feature (planned next quarter)
  status: scheduled
  links: ["INC-2291", "INC-2340"]

- id: TD-044
  title: Legacy CSV importer has no tests and uses string-built SQL
  kind: test
  origin: reckless-inadvertent
  location: ["legacy/importer/"]
  introduced: 2027-01-01
  owner: team-data
  interest:
    description: Untouched for two years; used by one internal customer monthly.
    change_frequency: low
    drag: low
    risk: medium
    spread: contained
  principal:
    estimate: L
    approach: Parameterize SQL now (security); defer structural refactor until the importer needs a feature.
  trigger: Any feature request touching the importer
  status: accepted
```

Register rules:

- **Created at the moment the shortcut is taken**, in the same PR, linked from the code at that location with the entry's id.
- **A `trigger` is mandatory**: the event or threshold at which the debt must be paid. "Someday" is not a trigger.
- **`accepted` is a valid terminal status.** Deciding not to fix low-interest debt is a correct outcome; record it so it is not re-debated quarterly.
- **Security-relevant items are not debt**; they follow the vulnerability process and its SLAs.
- **Review the register on a fixed cadence** (for example quarterly) and delete entries whose code has been removed.

---

## 4. Prioritization by Interest and Cost

Score each item on four interest factors and one cost factor. The scale is deliberately coarse; the goal is a defensible ordering, not false precision. Treat the weights as a starting point and adjust them to what has actually hurt your team.

| Factor | 1 | 3 | 5 |
| :--- | :--- | :--- | :--- |
| **Change frequency** (how often the area is modified) | Rarely / frozen | Monthly | Weekly or part of most features |
| **Drag** (extra effort the debt adds per change) | Negligible | Noticeable (hours) | Dominates the work (days) |
| **Risk** (likelihood × impact of a failure caused by it) | Cosmetic | Has caused bugs | Has caused incidents or data errors |
| **Spread** (is the pattern being copied?) | Contained | Occasionally copied | The de facto template for new code |
| **Cost to fix** (principal) | S: under a day | M: days | L/XL: weeks or more |

```text
interest  = change_frequency × drag  +  risk × 2  +  spread
priority  = interest / cost_to_fix
```

Multiplying frequency by drag reflects that drag is only paid when the code is touched: high drag in frozen code costs nothing. Risk is added independently because failures occur whether or not anyone is editing the code.

**Worked example:**

| Item | Freq | Drag | Risk | Spread | Interest | Cost | Priority | Decision |
| :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :--- |
| TD-031 duplicated pricing | 5 | 5 | 3 | 3 | 34 | 3 | 11.3 | Schedule now |
| Flaky integration suite | 5 | 3 | 3 | 1 | 22 | 1 | 22.0 | Do first: cheap and paid on every PR |
| TD-044 legacy importer | 1 | 1 | 3 | 1 | 8 | 5 | 1.6 | Accept; fix the SQL risk only |
| Framework two majors behind | 3 | 3 | 5 | 1 | 20 | 5 | 4.0 | Plan as a project before EOL |
| Inconsistent naming in utils | 1 | 1 | 1 | 1 | 4 | 1 | 4.0 | Opportunistic only |

**Decision rules on top of the score:**

| Condition | Action |
| :--- | :--- |
| High priority and in the path of planned work | Pay it as the first step of that work ("make the change easy, then make the easy change") |
| High risk regardless of score | Mitigate the risk portion now (add a test, a guard, a monitor) even if the structural fix waits |
| High spread | Stop the bleeding first: add a lint rule or review guideline so new code stops copying it, then burn down |
| Low priority, low risk | Mark `accepted`; do not schedule |
| Large cost, high interest | Break into independently shippable slices (§6–§9); never one PR |

**Evidence beats opinion.** Where available, back the scores with data: change frequency from version-control history, defect and incident links, review turnaround for the affected paths, CI time. Hotspot analysis (files that are both frequently changed and complex) is a cheap first pass for finding where interest concentrates.

**Capacity.** Two common funding models: a standing fraction of each iteration for the top of the register, or attaching debt work to the feature it unblocks. The second keeps prioritization honest because the payoff is immediate; the first is needed for debt no single feature owns (CI speed, test flakiness). Dedicated "cleanup sprints" tend to pick by annoyance rather than interest — use the register order if you run one.

---

## 5. The Safe Refactoring Loop

```
 ┌────────────────────────────────────────────────────────────────────────────┐
 │ 0. Clean baseline: tests green, working tree clean                         │
 └───────────────┬────────────────────────────────────────────────────────────┘
                 ▼
 ┌───────────────────────────────┐   no / weak tests
 │ 1. Is behavior pinned?        │──────────────────▶ write characterization tests (§5.1)
 └───────────────┬───────────────┘                    confirm they FAIL when behavior is broken
                 ▼ yes
 ┌───────────────────────────────┐
 │ 2. One small structural step  │  rename · extract · move · inline · introduce seam
 └───────────────┬───────────────┘
                 ▼
 ┌───────────────────────────────┐   red
 │ 3. Run tests + type check     │──────────▶ revert the step (do not debug forward), take a smaller one
 └───────────────┬───────────────┘
                 ▼ green
 ┌───────────────────────────────┐
 │ 4. Commit (structure only)    │──▶ repeat from 2 until the design supports the intended change
 └───────────────────────────────┘
```

Rules of the loop:

- **Tests are not edited during a structural step.** If a test must change for the refactor to pass, either the test was coupled to implementation (fix that in its own commit, first) or behavior changed (then it is not a refactor). Never weaken an assertion to get back to green (R-096).
- **Revert on red.** A failed step costs seconds to revert and minutes to hours to debug. If you cannot tell why it failed at a glance, the step was too big.
- **Use automated refactorings** (IDE or language-server rename/extract/move, codemods) where they exist; they are less error-prone than manual edits and produce reviewable mechanical diffs.
- **Commit structure and behavior separately**, labeled as such (`refactor:` versus `feat:`/`fix:`). Reviewers can then verify "no behavior change" on one and "correct behavior change" on the other.
- **Keep PRs within the size ceiling** (R-165). A mechanical rename across many files is the exception; send it alone with nothing else in it, and say how it was generated.

### 5.1 Characterization Tests (R-239)

A characterization test records what the code **currently does**, not what it should do. It is the safety net for code without tests or specifications. If the current behavior includes a bug, pin the bug and note it; fixing it is a separate, deliberate change.

```python
"""Characterization tests for legacy.pricing.quote_total.

These assertions were captured from the current implementation, not derived from a
specification. Do not "correct" an expected value here: a failure means behavior
changed, which a refactor must not do.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from legacy.pricing import quote_total

GOLDEN = Path(__file__).parent / "golden" / "quote_total.json"

CASES = [
    # (label, items, customer_tier, coupon)
    ("single_item_no_discount", [("SKU-1", 1, "19.99")], "standard", None),
    ("bulk_quantity_threshold", [("SKU-1", 10, "19.99")], "standard", None),
    ("gold_tier", [("SKU-1", 2, "19.99"), ("SKU-2", 1, "5.00")], "gold", None),
    ("coupon_and_tier_combined", [("SKU-1", 3, "19.99")], "gold", "WELCOME10"),
    ("zero_quantity_line", [("SKU-1", 0, "19.99")], "standard", None),
    ("unknown_coupon", [("SKU-1", 1, "19.99")], "standard", "NOPE"),
    ("empty_cart", [], "standard", None),
]


def _observe(items, tier, coupon) -> dict:
    """Capture result or raised exception type; both are behavior."""
    parsed = [(sku, qty, Decimal(price)) for sku, qty, price in items]
    try:
        return {"result": str(quote_total(parsed, tier=tier, coupon=coupon))}
    except Exception as exc:  # deliberately broad: we are recording, not judging
        return {"raises": type(exc).__name__}


@pytest.mark.parametrize("label,items,tier,coupon", CASES, ids=[c[0] for c in CASES])
def test_quote_total_matches_recorded_behavior(label, items, tier, coupon, request):
    observed = _observe(items, tier, coupon)

    if request.config.getoption("--update-golden", default=False):
        recorded = json.loads(GOLDEN.read_text()) if GOLDEN.exists() else {}
        recorded[label] = observed
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(json.dumps(recorded, indent=2, sort_keys=True) + "\n")
        pytest.skip("golden file updated")

    recorded = json.loads(GOLDEN.read_text())
    assert observed == recorded[label], (
        f"Behavior changed for {label!r}. If intentional, this is not a refactor: "
        "make the change in a separate commit and re-record deliberately."
    )
```

How to build a useful net:

1. **Find a seam**: a point where you can call the code and observe its output without editing it. If none exists (hidden database calls, global state, the clock), make the smallest dependency-breaking change — pass the dependency as a parameter with the old value as default — using automated refactoring, then test.
2. **Choose inputs by reading the branches**, not by guessing: one case per conditional path, plus boundaries and the error paths. Coverage tooling shows which branches the net misses.
3. **Record, then verify the net catches things**: deliberately break the code (flip a comparison, change a constant) and confirm a test fails. A net that stays green under mutation is not a net.
4. **Remove non-determinism** from observations (timestamps, ids, ordering) by injecting or normalizing them; otherwise the tests are flaky and will be ignored.
5. **For large output surfaces** (reports, rendered documents, API responses), golden-file/approval tests capture the entire output at once; review the first recording by eye.
6. Once the design has improved, replace characterization tests with intention-revealing tests over time. They are scaffolding.

---

## 6. Strangler Fig

Replace a legacy system incrementally by routing through a facade and moving one capability at a time to the new implementation until the old one has no traffic.

```
          BEFORE                     DURING                              AFTER
 clients ──▶ legacy        clients ──▶ facade/router ──▶ legacy (shrinking)   clients ──▶ new
                                            │
                                            └──────────▶ new (growing)
```

1. **Insert the facade** (reverse proxy, API gateway route table, or an in-process router) with 100% of traffic still going to legacy. This step alone must be a no-op in behavior; deploy and verify it.
2. **Pick a thin slice** with clear boundaries and low coupling — ideally one that also delivers value, so the migration is not pure cost.
3. **Build the slice in the new system**; route a small percentage or a specific cohort; compare (see §8 for shadow comparison).
4. **Shift to 100%, then delete the legacy code for that slice.** Deletion is part of the slice's definition of done; otherwise two systems persist.
5. **Repeat.** Track progress as legacy routes remaining (§9).

Where it works: systems with a routable interface (HTTP endpoints, message types, CLI subcommands, UI pages). Where it is hard: a shared database written by both sides. Options there are to keep legacy as the system of record for not-yet-migrated entities and have the new system call it, or to synchronize data during the transition with one side clearly authoritative per entity. Two writers with no declared owner is the failure mode to avoid.

---

## 7. Branch by Abstraction

Use when the thing being replaced is **inside** the codebase (a library, a persistence layer, a module used from many places) and there is no external interface at which to route. All work lands on the main branch; no long-lived feature branch.

1. **Introduce an abstraction** over the current implementation. Callers still get the old behavior.
2. **Migrate callers** to the abstraction, a few at a time. Deployable after each PR.
3. **Add the new implementation** behind the same abstraction, selected by configuration or flag, off by default.
4. **Switch** progressively (per environment, per tenant, percentage) with the ability to switch back.
5. **Remove the old implementation**, the flag, and — if it no longer earns its keep — the abstraction itself.

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Receipt:
    order_id: str
    storage_key: str


class ReceiptStore(Protocol):
    """Step 1: the abstraction. Shaped by what callers need, not by either backend."""

    def save(self, order_id: str, pdf: bytes) -> Receipt: ...
    def load(self, receipt: Receipt) -> bytes: ...


class LocalDiskReceiptStore:
    """Existing behavior, moved behind the interface unchanged."""

    def __init__(self, root: str) -> None:
        self._root = root

    def save(self, order_id: str, pdf: bytes) -> Receipt:
        path = f"{self._root}/{order_id}.pdf"
        with open(path, "wb") as fh:
            fh.write(pdf)
        return Receipt(order_id, path)

    def load(self, receipt: Receipt) -> bytes:
        with open(receipt.storage_key, "rb") as fh:
            return fh.read()


class ObjectStorageReceiptStore:
    """Step 3: the replacement, built and tested on main while unused in production."""

    def __init__(self, client, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    def save(self, order_id: str, pdf: bytes) -> Receipt:
        key = f"receipts/{order_id}.pdf"
        self._client.put_object(Bucket=self._bucket, Key=key, Body=pdf, ContentType="application/pdf")
        return Receipt(order_id, key)

    def load(self, receipt: Receipt) -> bytes:
        return self._client.get_object(Bucket=self._bucket, Key=receipt.storage_key)["Body"].read()


def build_receipt_store(settings, object_client=None) -> ReceiptStore:
    """Step 4: the single switch point. Deleted in step 5 along with the losing branch."""
    if settings.receipt_store_backend == "object_storage":
        return ObjectStorageReceiptStore(object_client, settings.receipt_bucket)
    return LocalDiskReceiptStore(settings.receipt_root)
```

Run the **same contract test suite against both implementations**; that suite is the definition of the abstraction. Existing data written by the old implementation needs a migration or a read-fallback before step 5 — plan that at step 1, not at the end.

| Technique | Replace what | Routing point | Choose when |
| :--- | :--- | :--- | :--- |
| **Strangler fig** | A whole system or service | External interface (proxy/gateway) | Legacy is a separate deployable or has routable entry points |
| **Branch by abstraction** | An internal component | Interface inside the codebase | Component is called from many places in one codebase |
| **Parallel change** | A single interface, signature or schema | The interface itself, temporarily supporting both forms | A contract changes and callers cannot all move at once |

---

## 8. Parallel Change (Expand → Migrate → Contract)

For changing an interface without a coordinated cutover: function signatures, API fields, message schemas, database columns (R-108).

| Phase | Action | Deployable? | Exit criterion |
| :--- | :--- | :--- | :--- |
| **Expand** | Add the new form alongside the old. Writers produce both; readers accept both. | Yes | New form is present and populated everywhere, including backfilled history |
| **Migrate** | Move every consumer to the new form, one at a time. | Yes, after each | Measured zero use of the old form (logs, metrics, query stats) — not assumed |
| **Contract** | Remove the old form. | Yes | Old code, columns and compatibility shims deleted |

Each phase is a separate deploy, and between any two adjacent phases a rollback of the most recent deploy must still work. That constraint is what determines the order.

Example — renaming a column `users.fullname` to `display_name`:

```sql
-- EXPAND (deploy 1): add the new column; application writes both, reads old.
ALTER TABLE users ADD COLUMN display_name text;

-- Backfill in batches to avoid long locks (repeat until zero rows updated).
UPDATE users
   SET display_name = fullname
 WHERE id IN (
       SELECT id FROM users
        WHERE display_name IS NULL AND fullname IS NOT NULL
        LIMIT 1000
       );

-- MIGRATE (deploy 2): application reads display_name, still writes both.
-- MIGRATE (deploy 3): application stops writing fullname, after verifying no reader remains.

-- CONTRACT (deploy 4): only after the previous deploy has baked.
ALTER TABLE users DROP COLUMN fullname;
```

The batch size is a starting point; size it so each statement holds locks briefly on your table and pause between batches if replication lag grows. See [`../sections/database/schema-migrations.md`](../sections/database/schema-migrations.md) for locking details.

**Shadow comparison** strengthens the migrate phase when replacing logic rather than shape: run old and new implementations on the same input, serve the old result, and record differences.

```python
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")
log = logging.getLogger("shadow")


def shadowed(
    name: str,
    control: Callable[[], T],
    candidate: Callable[[], T],
    *,
    enabled: bool,
    equal: Callable[[T, T], bool] = lambda a, b: a == b,
) -> T:
    """Return control's result always; run candidate for comparison when enabled.

    Only safe when candidate has no side effects (or writes to an isolated target).
    """
    result = control()
    if not enabled:
        return result
    try:
        shadow = candidate()
    except Exception:
        log.exception("shadow.%s candidate raised", name)
        return result
    if not equal(result, shadow):
        log.warning("shadow.%s mismatch", name, extra={"control": repr(result)[:200], "candidate": repr(shadow)[:200]})
    return result
```

Sample the comparison if the candidate is expensive, never shadow an operation with external side effects (payments, emails), and scrub sensitive values before logging mismatches. Switch over when the mismatch rate has been zero, or fully explained, across a period that includes your traffic's normal variety (for example a full weekly cycle).

---

## 9. Tracking Large-Scale Migrations

A migration spread across hundreds of call sites fails in a predictable way: it reaches most of the way, the remaining cases are the hard ones, attention moves on, and the codebase permanently has two ways of doing the thing — worse than either alone. Prevent this with four mechanisms.

**1. A measurable definition of done.** A count that reaches zero: usages of the old API, files importing the old module, routes still served by legacy.

```bash
#!/usr/bin/env bash
# migration-status.sh — count remaining usages of the old pattern and fail CI if it grows.
set -euo pipefail

OLD_PATTERN='from legacy\.http import|legacy_http\.'
BASELINE_FILE=".migration/legacy-http.count"

current=$(git grep -E -c "$OLD_PATTERN" -- '*.py' ':!tests/legacy' | awk -F: '{s += $NF} END {print s + 0}')
baseline=$(cat "$BASELINE_FILE")

echo "legacy-http usages: current=${current} baseline=${baseline}"

if [ "$current" -gt "$baseline" ]; then
  echo "New usages of the deprecated API were added. Use the replacement instead." >&2
  exit 1
fi

if [ "$current" -lt "$baseline" ]; then
  echo "Progress: lower the baseline by committing ${current} to ${BASELINE_FILE}."
fi
```

**2. A ratchet.** The count may go down, never up. The script above is the simplest form; a lint rule with a per-file allowlist that only shrinks is the more precise one. The ratchet matters more than the burn-down rate: it guarantees the problem stops growing on day one.

**3. A visible tracker.** One issue or document with the goal, the count over time, the owner, the per-team breakdown, a target date and the list of known hard cases. Assign remaining work by code owner, not to "everyone".

**4. An explicit end.** The migration is finished when the old path is deleted and the ratchet, allowlist and compatibility shims are removed. Schedule the last 10% as deliberately as the first; if the tail is truly not worth migrating, isolate it behind a named adapter and record that decision in an ADR instead of leaving it ambiguous.

Mechanical portions should be done by codemod, in batches sized for review, each batch independently revertible. Mark codemod PRs as generated and include the exact command so reviewers verify the transform rather than every line.

---

## 10. When Is a Rewrite Justified?

A rewrite discards working, production-hardened behavior — including the bug fixes and edge cases nobody remembers — and must reach parity before delivering anything new, while the old system keeps changing underneath it. The default answer is incremental replacement (§6–§8). A rewrite is the exception and needs to clear a high bar.

| Question | Points toward incremental refactor | Points toward rewrite |
| :--- | :--- | :--- |
| Is the current behavior understood and specified? | No — behavior lives only in the code; a rewrite would have to rediscover it | Yes — specs, tests or a small enough surface to enumerate |
| Can the system be changed safely in place? | Yes, with characterization tests and seams | No — platform is unsupported/EOL, cannot be built, or cannot be tested at any reasonable cost |
| Is the problem the code or the architecture's fundamental model? | Code quality, local design | The core model is wrong for current requirements (e.g. single-tenant design, required scale or consistency model it cannot reach) |
| Can it be replaced slice by slice? | Yes — routable interface exists | No seam can be created at acceptable cost |
| Size | Large | Small enough to rewrite and verify in weeks, not quarters |
| Will feature work stop during the effort? | Cannot stop | Can be frozen, or the system is already frozen |
| Does the team know the domain? | Either | Must be yes; a rewrite by people who do not know why the old system does what it does repeats its history |
| Is the driver technical or aesthetic? | "We don't like it", unfamiliar language, not-invented-here | Demonstrated, measured blocker tied to a business outcome |

**Decision rule**: rewrite only when (a) in-place change is demonstrably infeasible or the core model is wrong, **and** (b) the behavior to preserve is known, **and** (c) the scope is small or can be cut over in slices. If (c) can be satisfied by slicing, you are doing a strangler fig and should plan it as one.

If a rewrite proceeds anyway:

- Write the ADR with the evidence for each row above and the expected parity date.
- Build the comparison harness first: replay production inputs through old and new and diff outputs (§8).
- Migrate users in cohorts with the ability to move them back.
- Set a kill criterion in advance (date or budget at which the effort stops and reverts to incremental).
- Freeze or strictly dual-implement features on the old system; an unfrozen old system is a moving target that the rewrite never catches.

---

## 11. Boy-Scout Scope Limits vs Minimal-Diff Discipline

"Leave the code better than you found it" and "change only what the task requires" pull in opposite directions. Both are right about different things. Unbounded opportunistic cleanup makes diffs unreviewable, hides behavior changes among formatting noise, causes merge conflicts for others, and — for AI agents especially — is the most common form of scope creep. See [`../agents/poteto-discipline.md`](../agents/poteto-discipline.md) and [`unslop-code-hygiene.md`](unslop-code-hygiene.md).

The resolution is a strict boundary on what counts as acceptable in-task cleanup:

| Cleanup | In the task's PR? | Rule |
| :--- | :--- | :--- |
| Preparatory refactor required to make the change (extract the function you must modify) | Yes — as a **separate preceding commit** | It is part of the task; keep it structure-only |
| Renaming a variable inside a function you are already rewriting | Yes | Within lines you would touch anyway |
| Removing dead code your change made dead | Yes | You created it; you clean it |
| Fixing an adjacent typo/comment on a line you are editing | Yes | Zero added review burden |
| Reformatting a file, reordering imports, changing quote style | **No** | Formatting belongs to the formatter and its own commit (R-016) |
| Refactoring neighboring functions you noticed but did not need to change | **No** | Record it (register entry or issue); do it separately |
| Renaming across files, moving modules | **No** | Own PR, mechanical, nothing else in it |
| Upgrading a dependency you happened to see is outdated | **No** | Own PR via the upgrade workflow |
| Fixing an unrelated bug you discovered | **No** — report it | Separate issue/PR; if severe, escalate immediately (R-024) |
| "Improving" tests unrelated to the change | **No** | Especially not alongside a behavior change |

Operating rules:

- **Default for agents: minimal diff.** Without explicit instruction to refactor, an agent changes only what the task requires and lists observed debt in the PR description or as register entries. Noticing is valuable; acting on it unasked is not.
- **When refactoring is the task**, the same discipline applies in mirror image: no behavior changes or fixes slipped in. Found a bug mid-refactor? Pin it with a characterization test, finish the refactor, fix it in a separate change.
- **A reviewer must be able to answer "does this change behavior?" per commit.** If the honest answer for a commit is "mostly not", split it.
- **Time-box preparatory refactoring.** If making the change easy turns out to be larger than the change, stop, record the debt, and discuss scope before continuing.

---

## 12. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Refactoring without a safety net** | "It's just a cleanup" | Silent behavior change shipped as a refactor | Characterization tests first; prove they fail under mutation |
| **Structure and behavior in one commit** | Convenience | Reviewers cannot verify either; bisect is useless | Separate commits, labeled |
| **Long-lived refactor branch** | Wanting to finish before merging | Unmergeable conflicts; abandoned work | Branch by abstraction on main; small PRs |
| **Half-finished migration** | No ratchet, no owner for the tail | Two patterns forever; new code copies the old one | Count, ratchet, tracker, explicit deletion |
| **Editing tests to make the refactor pass** | Tests coupled to implementation, or behavior changed | Net removed exactly when needed | Decouple tests first, in their own commit |
| **Prioritizing by ugliness** | No interest measurement | Effort spent on stable code; painful hotspots remain | Score by frequency × drag, risk, spread |
| **Debt register as a graveyard** | Entries without triggers or owners | Nobody trusts or reads it | Mandatory trigger and owner; periodic pruning; `accepted` status |
| **Speculative abstraction** | Refactoring toward imagined future needs | More indirection, same duplication | Refactor toward the change you are about to make |
| **Big-bang rewrite** | Underestimating embedded behavior | Parity never reached; two systems maintained | Strangler fig; rewrite only per §10 |
| **Drive-by cleanup in feature PRs** | Boy-scout rule without limits | Noisy diffs, hidden regressions, review fatigue | §11 boundary; record and defer |

---

## 13. Verification Checklist & Production Audit

- [ ] Known debt is recorded in a register with kind, location, owner, interest description, cost estimate and trigger.
- [ ] Prioritization uses change frequency, drag, risk and spread against cost — backed by version-control and incident data where available.
- [ ] Before a refactor, tests pin current behavior on the affected paths, and a deliberate break was shown to fail them.
- [ ] Each refactoring commit is structure-only; tests and type checks pass at every commit; no test assertions were weakened.
- [ ] Behavior changes and fixes are in separate commits or PRs from structural changes.
- [ ] Replacements use strangler fig, branch by abstraction or parallel change; no long-lived divergent branch exists.
- [ ] Interface and schema changes follow expand → migrate → contract, with measured zero usage before contraction.
- [ ] Each large migration has a count-to-zero metric, a CI ratchet, an owner, and a tracked plan for the tail and for deleting the old path.
- [ ] Any rewrite has an ADR addressing the §10 questions, a comparison harness, cohort cutover and a kill criterion.
- [ ] Feature and fix PRs contain no unrelated refactoring, reformatting or dependency bumps; observed debt is recorded instead.

<!-- devskill:eof path=workflows/tech-debt-refactoring.md read-check=154345 -->
