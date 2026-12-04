# 🏛️ Software Design Craft, Legacy Modernization & Google-Scale Engineering (`software-design-craft.md`)

> **Standard Identifier**: `SEC-FOUNDATIONS-CRAFT-001`  
> **Status**: Active / Production Standard  
> **Canonical Sources**: John Ousterhout (*A Philosophy of Software Design*), Kent Beck (*Tidy First?*), Michael Feathers (*Working Effectively with Legacy Code*), Martin Fowler (*Refactoring*, 2nd Ed.), Eric Evans (*Domain-Driven Design*) & Vaughn Vernon (*Implementing Domain-Driven Design*), Andrew Hunt & David Thomas (*The Pragmatic Programmer*), Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*)  
> **Related Rules**: [`RULES.md`](../../RULES.md) (`R-015`, `R-016`, `R-018`, `R-037`, `R-038`, `R-088`, `R-090`, `R-236`–`R-240`, `R-245`)  
> **Attribution note**: ideas are paraphrased and credited to the book that develops them; nothing here is a verbatim quotation unless marked, and code examples are this library's own illustrations rather than reproductions from the books.

---

## 1. Managing Complexity: *A Philosophy of Software Design* (John Ousterhout)

Ousterhout defines complexity operationally: anything about a system's structure that makes it hard to understand and modify. It shows up as three symptoms — **change amplification** (a simple change requires edits in many places), **cognitive load** (how much a developer must know to make a change safely), and **unknown unknowns** (it is not obvious what must be changed or known; the worst of the three because you cannot plan for it). He traces these to two causes: **dependencies** (code that cannot be understood or changed in isolation) and **obscurity** (important information that is not obvious). Complexity is incremental: it accumulates from many small decisions, which is why "just this once" matters.

### 1.1 Deep Modules Over Shallow Modules (`R-236`)

A module's *interface* is its cost to users; its *implementation* is the benefit it provides. A deep module offers a lot of functionality behind a small interface; a shallow one has an interface nearly as complicated as what it hides.

```
   DEEP MODULE                            SHALLOW MODULE
  ┌─────────────────┐                 ┌───────────────────────────────────┐
  │ Narrow Interface│                 │ Wide, Leaky Interface (12 params) │
  ├─────────────────┤                 ├───────────────────────────────────┤
  │                 │                 │ Thin pass-through delegation      │
  │ Rich, Hidden    │                 └───────────────────────────────────┘
  │ Implementation  │                 (Interface complexity ≈ Implementation)
  │ (I/O, buffering,│
  │  locking,       │
  │  retries)       │
  └─────────────────┘
```

Ousterhout's own example of depth is the Unix file I/O interface: a handful of calls (`open`, `read`, `write`, `lseek`, `close`) hide file systems, block allocation, caching, and device drivers.

**Before — shallow.** The class mirrors the storage protocol one-to-one. Every caller must know the part-size rule, the ordering rule, and that an abandoned upload must be aborted:

```python
from typing import Protocol


class MultipartTransport(Protocol):
    def start(self, key: str) -> str: ...
    def upload_part(self, key: str, upload_id: str, number: int, data: bytes) -> str: ...
    def complete(self, key: str, upload_id: str, etags: list[str]) -> None: ...
    def abort(self, key: str, upload_id: str) -> None: ...


class ShallowBlobClient:
    """Adds a class but hides nothing: four methods in, four methods out."""

    def __init__(self, transport: MultipartTransport) -> None:
        self._transport = transport

    def start_upload(self, key: str) -> str:
        return self._transport.start(key)

    def upload_part(self, key: str, upload_id: str, number: int, data: bytes) -> str:
        return self._transport.upload_part(key, upload_id, number, data)

    def complete_upload(self, key: str, upload_id: str, etags: list[str]) -> None:
        self._transport.complete(key, upload_id, etags)

    def abort_upload(self, key: str, upload_id: str) -> None:
        self._transport.abort(key, upload_id)
```

**After — deep.** One method; chunking, ordering, and cleanup are decided once, inside:

```python
from typing import BinaryIO, Protocol

PART_SIZE_BYTES = 8 * 1024 * 1024  # illustrative; set from the storage provider's documented minimum


class MultipartTransport(Protocol):
    def start(self, key: str) -> str: ...
    def upload_part(self, key: str, upload_id: str, number: int, data: bytes) -> str: ...
    def complete(self, key: str, upload_id: str, etags: list[str]) -> None: ...
    def abort(self, key: str, upload_id: str) -> None: ...


class BlobStore:
    """Store a stream under a key. Callers never see parts, upload ids, or cleanup."""

    def __init__(self, transport: MultipartTransport) -> None:
        self._transport = transport

    def put(self, key: str, stream: BinaryIO) -> None:
        upload_id = self._transport.start(key)
        etags: list[str] = []
        try:
            number = 1
            while chunk := stream.read(PART_SIZE_BYTES):
                etags.append(self._transport.upload_part(key, upload_id, number, chunk))
                number += 1
            self._transport.complete(key, upload_id, etags)
        except BaseException:
            self._transport.abort(key, upload_id)
            raise
```

The second version has *more* implementation and a far smaller interface, which is the point. Tests for depth: could a caller use the module correctly after reading only its signature and one sentence? Does a change in the hidden decision (part size, retry policy) touch one file?

### 1.2 Red Flags and Their Remedies

| Red flag (Ousterhout's term) | What it looks like | Remedy |
|---|---|---|
| **Shallow module / classitis** | Many tiny classes each doing little; reading a feature means opening ten files | Merge pieces that are always used together; size is not the metric, interface-to-functionality ratio is |
| **Pass-through method** | A method that only forwards its arguments to another with the same signature | Remove the layer, or give it a distinct abstraction ("different layer, different abstraction") |
| **Information leakage** | The same design decision (file format, cache key scheme, wire encoding) is known to several modules | Put the decision in one module; if two modules must share it, consider merging them |
| **Temporal decomposition** | Code structured by order of operations (read file, then parse, then write) so one format's knowledge is split across steps | Structure around the knowledge being hidden, not the execution sequence |
| **Overexposure / configuration push-up** | Callers must pass flags for cases the module could decide itself | Pull complexity downward (1.3); provide sensible defaults |
| **Special-general mixture** | A general mechanism contains code for one specific caller | Keep the mechanism "somewhat general-purpose"; move the special case up into the caller |
| **Comment repeats the code** | Comment restates the identifier in other words | Comments should record what is not obvious from the code: intent, units, invariants, why |

### 1.3 Pull Complexity Downward

When complexity is unavoidable, it is better absorbed by the module's implementer once than pushed to every user. A typical push-up is a configuration parameter exported because the author did not want to decide:

```python
import random

BASE_DELAY_SECONDS = 0.2
MAX_DELAY_SECONDS = 10.0


def backoff_delay(attempt: int) -> float:
    """Callers ask for 'the delay for attempt N'; jitter and capping are decided here."""
    ceiling = min(MAX_DELAY_SECONDS, BASE_DELAY_SECONDS * (2 ** attempt))
    return random.uniform(0, ceiling)
```

The alternative — `backoff_delay(attempt, base, cap, jitter_mode, rng)` at fifty call sites — forces fifty decisions by people with less context than the author. The heuristic has a limit: pull down only complexity that is closely related to the module's existing responsibility and that simplifies the callers; otherwise you leak in the other direction.

### 1.4 Define Errors Out of Existence (`R-238`)

Exception handling is a major source of complexity because handlers are rarely exercised. Before adding an error case, ask whether the operation's *definition* can make the case normal.

```python
# Before: the "already gone" case becomes every caller's problem.
def remove_member_strict(members: set[str], user_id: str) -> None:
    if user_id not in members:
        raise KeyError(f"user {user_id} is not a member")
    members.remove(user_id)


# After: the postcondition is "user_id is not a member". Calling it twice is fine,
# which also makes the operation idempotent and therefore safe to retry.
def remove_member(members: set[str], user_id: str) -> None:
    members.discard(user_id)
```

Related techniques from the same chapter: **mask** exceptions at a low level when the lower layer can fully recover (a transport retrying a dropped packet), and **aggregate** handling in one place rather than at every call site. The boundary: this is for cases that are genuinely harmless. Invalid money amounts, failed authorization, and corrupted input must still fail loudly at ingress; defining those "out of existence" hides bugs.

### 1.5 Strategic vs Tactical Programming

Tactical programming optimizes for finishing the current task; each shortcut is rational locally and the sum is a system nobody can change. Strategic programming treats working code as necessary but not sufficient, and continuously invests a modest share of effort in design — Ousterhout suggests on the order of 10–20% of development time as a rough guide, repaid by faster later work. Two practices from the book that fit agent workflows well:

- **Design it twice.** Sketch two materially different interfaces before implementing; comparing them reveals trade-offs that a single design hides. For a module boundary this costs minutes.
- **Write the interface comment first.** If the interface cannot be described simply and completely, the abstraction is wrong; find out before writing the body.

---

## 2. Economics of Change: *Tidy First?* (Kent Beck)

Beck's working maxim, which predates the book: make the change easy (this may be the hard part), then make the easy change.

### 2.1 Separate Structural Changes from Behavioral Changes (`R-237`)

A **structure** change alters how code is organized without altering what it computes; a **behavior** change alters what it computes. Mixed in one diff, a reviewer cannot tell which lines are meant to be semantically inert. Kept apart:
1. **Structural commit(s)**: behavior unchanged; existing tests pass unmodified. Cheap to review and to revert.
2. **Behavioral commit**: a small diff on top of the tidied structure, with its test.

```bash
git add -p                      # stage only the tidying hunks
git commit -m "refactor: extract price rounding helper (no behavior change)"
git add -p                      # stage the behavior change and its test
git commit -m "fix: round half-even for JPY invoices"
```

### 2.2 The Tidyings (Small, Safe, Structure-Only Moves)

Beck catalogs deliberately tiny moves. The most frequently useful:

| Tidying | Before → After |
|---|---|
| **Guard clauses** | Nested `if` pyramid → early returns for preconditions, main path unindented |
| **Dead code** | Unused branches/functions → deleted (version control remembers) |
| **Normalize symmetries** | Same idea written three ways → one way throughout the file |
| **Explaining variable / constant** | Dense expression or magic literal → named intermediate (`R-038`) |
| **Chunk statements** | Wall of code → blank lines between logical steps |
| **Extract helper** | Block with an obvious purpose → named function |
| **Reading order / cohesion order** | Reader must jump around → elements arranged in the order a reader needs them, coupled elements adjacent |
| **New interface, old implementation** | Awkward call signature → wrapper with the interface you wish you had, delegating to the old one |
| **One pile** | Over-fragmented code that cannot be understood in pieces → inline it back into one place, then re-extract along better lines |
| **Explicit parameters** | Function reads values from a passed-in map or global → values passed explicitly |

```python
# Before
def shipping_cost(order: dict[str, object]) -> int:
    if order.get("items"):
        if not order.get("is_digital"):
            if order.get("country") == "US":
                return 500
            else:
                return 1500
        else:
            return 0
    else:
        return 0


# After: guard clauses + explaining constants. Same outputs for every input.
DOMESTIC_CENTS = 500
INTERNATIONAL_CENTS = 1500


def shipping_cost_tidied(order: dict[str, object]) -> int:
    if not order.get("items"):
        return 0
    if order.get("is_digital"):
        return 0
    if order.get("country") == "US":
        return DOMESTIC_CENTS
    return INTERNATIONAL_CENTS
```

### 2.3 When to Tidy: First, After, Later, Never

| Choice | Choose when | Avoid when |
|---|---|---|
| **Tidy first** | The tidying makes *this* behavior change clearly easier or safer, and pays off immediately | The tidying is larger than the change it enables; no tests cover the code being moved (get characterization tests first, Section 3) |
| **Tidy after** | You understand the right structure only now that the change works, and you will be back in this code soon | The change is urgent and unrelated work is queued behind it |
| **Tidy later** | A larger cleanup is valuable but not on today's path; record it as an explicit backlog item | "Later" has no owner or ticket — then it means never, and you should say so |
| **Never** | The code will not change again, or nobody learns anything from improving it | — |

For agents this maps directly onto diff discipline: tidy only on the path of the assigned task, keep it in a separate commit, and do not start repo-wide cleanups uninvited (`R-015`, `R-016`).

### 2.4 Why Structure Matters Economically

Beck's argument combines two financial ideas. **Time value of money** says a unit of value earned sooner is worth more than one earned later, and cost deferred is cheaper than cost paid now — which argues for shipping behavior first. **Optionality** says the ability to choose later has value that grows with uncertainty — which argues for keeping the structure easy to change. Tidying is the purchase of options; the judgment is whether a given option is worth its price today.

The cost side comes from **coupling** (he credits Constantine and Yourdon's *Structured Design*): two elements are coupled *with respect to a particular change* if changing one requires changing the other. The cost of software is approximately the cost of changing it, and the cost of change is dominated by the large cascading changes that coupling causes. **Cohesion** is the remedy at hand: put coupled elements together in one place so a change touches one container. Decoupling has its own cost, so the goal is not zero coupling but coupling that matches the changes you actually make.

---

## 3. Safe Legacy Modernization: *Working Effectively with Legacy Code* (Feathers) & *Refactoring* (Fowler)

Feathers defines **legacy code** as code without tests: without them there is no way to know whether a change made things better or worse. Fowler defines **refactoring** as changing the internal structure of software to make it easier to understand and cheaper to modify *without changing its observable behavior* — a sequence of small behavior-preserving steps, not a synonym for "rewrite".

The central dilemma Feathers names: to change code safely you need tests, but to get tests in place you often must change the code. The way out is to make a minimal set of very conservative changes to get tests in, then proceed.

### 3.1 The Legacy Change Algorithm (`R-239`)

1. **Identify change points**: where the change must be made.
2. **Find test points**: where behavior can be observed. Look for **seams**.
3. **Break dependencies**: just enough to get the code into a test harness, using conservative, preferably tool-automated moves.
4. **Write characterization tests**: tests that pin down what the code *actually does today*, quirks included.
5. **Make changes and refactor** under that safety net.

### 3.2 Seams

A **seam** is a place where you can alter behavior without editing the code at that place; every seam has an **enabling point** where you choose which behavior runs.

| Seam type | Mechanism | Enabling point | Use when |
|---|---|---|---|
| **Object seam** | Polymorphism: pass a different implementation | Where the object is created or injected | Default in object-oriented and dynamically typed code |
| **Link seam** | Substitute a different module/library at link or import time | Build configuration, import path, classpath | Cannot change the call site's source; C/C++, or module replacement in tests |
| **Preprocessing seam** | Macros or conditional compilation | Preprocessor definitions | C/C++ only, last resort |

Dependency-breaking techniques Feathers catalogs that cover most cases: **Parameterize Constructor / Parameterize Method** (accept the collaborator as an argument, defaulting to the old one), **Extract Interface**, **Extract and Override** (move the awkward call into an overridable method and override it in a test subclass), and **Sprout Method / Sprout Class** and **Wrap Method / Wrap Class** (put *new* behavior in new, tested code and call it from the untested code, when you cannot afford to get the old code under test yet).

### 3.3 Worked Example: From Untestable to Characterized

**Before.** Hidden dependencies on the clock and a module-level database handle; calling it in a test hits production infrastructure:

```python
import datetime

import billing_db  # module-level connection created at import time


def late_fee_cents(invoice_id: int) -> int:
    invoice = billing_db.fetch_invoice(invoice_id)
    days_late = (datetime.date.today() - invoice["due_date"]).days
    if days_late <= 0:
        return 0
    fee = int(invoice["amount_cents"] * 0.015 * (days_late // 30 + 1))
    return min(fee, 5000)
```

**Step 1 — introduce object seams with Parameterize Method.** Defaults preserve every existing caller, so this is a structure-only commit:

```python
import datetime
from collections.abc import Callable
from typing import TypedDict


class Invoice(TypedDict):
    amount_cents: int
    due_date: datetime.date


def _fetch_from_billing_db(invoice_id: int) -> Invoice:
    import billing_db  # deferred so tests never open the real connection

    return billing_db.fetch_invoice(invoice_id)


def late_fee_cents(
    invoice_id: int,
    *,
    fetch_invoice: Callable[[int], Invoice] = _fetch_from_billing_db,
    today: Callable[[], datetime.date] = datetime.date.today,
) -> int:
    invoice = fetch_invoice(invoice_id)
    days_late = (today() - invoice["due_date"]).days
    if days_late <= 0:
        return 0
    fee = int(invoice["amount_cents"] * 0.015 * (days_late // 30 + 1))
    return min(fee, 5000)
```

**Step 2 — characterization tests.** Write an assertion you expect to fail, run it, and paste in the value the code actually produced. The expected values below are records of current behavior, not a specification:

```python
import datetime

import pytest

from billing.fees import late_fee_cents

DUE = datetime.date(2024, 1, 1)


@pytest.mark.parametrize(
    ("amount_cents", "today", "expected"),
    [
        (10_000, datetime.date(2024, 1, 1), 0),       # due today: not late
        (10_000, datetime.date(2024, 1, 2), 150),     # 1 day late already charges a full period
        (10_000, datetime.date(2024, 1, 31), 300),    # day 30 rolls into a second period
        (10_001, datetime.date(2024, 1, 2), 150),     # truncates, does not round
        (900_000, datetime.date(2024, 1, 2), 5000),   # cap applies
    ],
)
def test_late_fee_current_behavior(amount_cents: int, today: datetime.date, expected: int) -> None:
    fee = late_fee_cents(
        1,
        fetch_invoice=lambda _id: {"amount_cents": amount_cents, "due_date": DUE},
        today=lambda: today,
    )
    assert fee == expected
```

The second and third rows may well be bugs. A characterization test does not judge; it makes the behavior visible so that changing it becomes a deliberate, reviewed decision (and Hyrum's Law, Section 5, says someone may depend on it). For code with large or structured output, the same idea scales as **golden master / approval testing**: capture the output for many inputs, store it, and diff on every run.

**Step 3** — only now make the behavioral change, as its own commit, updating exactly the rows whose behavior is meant to change.

### 3.4 Refactoring Discipline (Fowler)

- **Two hats** (a metaphor Fowler credits to Kent Beck): at any moment you are either adding behavior or refactoring, never both. Same idea as 2.1.
- **Small steps, tests after each.** If a step breaks tests, revert the step rather than debugging forward; the step was too big.
- **Rule of three** (credited in *Refactoring* to Don Roberts): tolerate duplication the second time; refactor when you see it the third time. Extracting an abstraction from two examples usually guesses the variation points wrong.
- **Smells are prompts, not verdicts.** The catalog entries most worth recognizing: Long Function, Long Parameter List, Divergent Change (one module changes for many reasons), Shotgun Surgery (one change touches many modules), Feature Envy, Data Clumps, Primitive Obsession, Message Chains, and Speculative Generality.
- Prefer the IDE's or language server's automated refactorings (rename, extract, inline, move) over manual edits; they are the "conservative" moves Feathers relies on before tests exist.

### 3.5 Large-Scale Safe Migration Patterns

| Pattern | Mechanism | Choose when | Avoid when |
|---|---|---|---|
| **Strangler Fig** (named by Fowler) | A facade or router in front of the legacy system sends chosen routes to the new implementation; coverage grows until the old system can be removed | Replacing a system with a request boundary (HTTP routes, message types) | No interception point exists; the pieces share one database with entangled writes that cannot be split yet |
| **Branch by Abstraction** | Introduce an interface over the component, move callers to it, build the new implementation behind it, switch by flag, delete the old one — all on the main branch | Replacing an internal library, ORM, or client used across the codebase | The component has no coherent interface to abstract; first refactor toward one |
| **Parallel Change (expand / contract)** | Add the new form alongside the old, migrate users, then remove the old | Changing a published interface, column, or event schema with consumers you cannot update atomically | Never skip the contract step — a permanent "both forms" state is its failure mode |
| **Mikado Method** (Ellnestam & Brolund) | Attempt the goal; when it breaks, record each prerequisite as a node in a graph, **revert to green**, and work from the leaves inward | A refactor triggers cascading breakages and you keep ending up with a huge unmergeable diff | The change is small enough to do directly |
| **Big-bang rewrite** | Build the replacement separately and cut over | The system is small, well specified, and can be verified by replaying real inputs against both | Almost everywhere else: the old system keeps changing during the rewrite and undocumented behavior is lost |

For Strangler and Branch by Abstraction, run old and new side by side on real traffic and compare results before switching ("shadow" or "dark" comparison) whenever outputs are deterministic enough to diff.

---

## 4. Domain Modeling: *Domain-Driven Design* (Evans) & *Implementing DDD* (Vernon)

### 4.1 Strategic Design: Where the Boundaries Go

- **Ubiquitous Language**: the same terms in conversation with domain experts, in the code, and in the schema (`R-037`). When the expert says "credit memo" and the code says `NegativeInvoice`, every discussion pays a translation cost and bugs hide in the gap.
- **Subdomains**: classify as **core** (the competitive advantage; deserves the best modeling effort), **supporting** (necessary, specific to the business, not differentiating), or **generic** (solved problems such as identity or payments; buy or adopt). This classification drives build-vs-buy — see [`decisions.md`](../../decisions.md).
- **Bounded Context**: the boundary within which a model and its language are consistent. "Customer" in Billing (payer, tax id, terms) and in Support (contact, entitlements) are different models that share an identifier. Forcing one universal `Customer` class produces a model that serves no context well and couples every team to every change.
- **Context Map**: the explicit relationship between contexts.

| Relationship | Meaning | Choose when |
|---|---|---|
| **Partnership / Shared Kernel** | Two teams co-own a small shared model | Teams are close and can coordinate every change; keep the kernel tiny |
| **Customer–Supplier** | Downstream's needs feed upstream's planning | Upstream is willing to prioritize downstream requests |
| **Conformist** | Downstream adopts upstream's model as is | Upstream will not adapt and its model is good enough |
| **Anti-Corruption Layer (ACL)** | Downstream translates upstream's model at an adapter | Upstream's model is foreign, legacy, or unstable — the default for third-party APIs and ERPs |
| **Open Host Service + Published Language** | Upstream offers a stable, documented protocol for many consumers | You are the upstream with several consumers |
| **Separate Ways** | No integration | Integration cost exceeds its value |

An ACL is a concrete module, not a diagram label: it owns the foreign client, maps foreign payloads to domain types, and is the only place foreign field names appear.

### 4.2 Tactical Design: Aggregates

Building blocks: **Entity** (identity persists through change), **Value Object** (defined by its attributes, immutable, replaceable), **Aggregate** (a cluster of objects treated as one unit for data changes, entered only through its root), **Repository** (collection-like persistence of whole aggregates), **Domain Service** (domain logic that belongs to no single entity), **Domain Event** (a fact that happened, named in the past tense).

Vernon's aggregate design rules of thumb:
1. Model true invariants inside consistency boundaries — an invariant is a rule that must hold at the end of every transaction.
2. Design small aggregates. Large ones cause lock contention, concurrency conflicts, and heavy loads.
3. Reference other aggregates by identity, not by object reference.
4. Use eventual consistency outside the boundary: one aggregate per transaction; others react to domain events (delivered via an outbox, see [`distributed-systems-reliability.md`](distributed-systems-reliability.md)).

```python
from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class Money:
    """Value object: immutable, compared by value, refuses mixed currencies."""

    amount: Decimal
    currency: str

    def __add__(self, other: "Money") -> "Money":
        if other.currency != self.currency:
            raise ValueError("currency mismatch")
        return Money(self.amount + other.amount, self.currency)


@dataclass(frozen=True)
class OrderLine:
    product_id: str          # reference to another aggregate by identity (rule 3)
    quantity: int
    unit_price: Money


class OrderLimitExceeded(Exception):
    pass


@dataclass
class Order:
    """Aggregate root. The only way to change lines is through methods that keep the invariant."""

    order_id: str
    customer_id: str
    limit: Money
    version: int = 0         # optimistic concurrency token
    _lines: list[OrderLine] = field(default_factory=list)

    def total(self) -> Money:
        total = Money(Decimal("0"), self.limit.currency)
        for line in self._lines:
            total = total + Money(line.unit_price.amount * line.quantity, line.unit_price.currency)
        return total

    def add_line(self, line: OrderLine) -> None:
        if line.quantity <= 0:
            raise ValueError("quantity must be positive")
        prospective = self.total() + Money(line.unit_price.amount * line.quantity, line.unit_price.currency)
        if prospective.amount > self.limit.amount:
            raise OrderLimitExceeded(self.order_id)
        self._lines.append(line)
```

The repository saves the whole aggregate and enforces rule 2's concurrency story with a version check — zero rows updated means another transaction won, and the caller must reload and retry or report a conflict:

```sql
UPDATE orders
SET    total_cents = :total_cents,
       version     = version + 1
WHERE  order_id = :order_id
  AND  version  = :expected_version;
```

**How to find the boundary**: list the rules that must never be observed broken, even momentarily. Objects involved in the same such rule belong in one aggregate. Rules that may be true "within a few seconds" (stock reservation after order placement, loyalty points) cross aggregates via events. If the business answers "what if these are briefly inconsistent?" with "that's fine", you have found an aggregate boundary.

### 4.3 When Not to Apply It

Tactical DDD has a cost: more types, mapping between persistence and domain objects, and eventual consistency to reason about. Use it in the **core** subdomain where rules are intricate and change often. For supporting CRUD (settings pages, lookup tables), a framework's models-and-forms approach is the simpler correct design; wrapping it in aggregates and repositories yields shallow modules (1.2). Strategic DDD — language and context boundaries — is cheap and useful almost everywhere.

---

## 5. Engineering at Scale: *Software Engineering at Google* (Winters, Manshreck & Wright) & *The Pragmatic Programmer* (Hunt & Thomas)

*Software Engineering at Google* frames software engineering as programming integrated over time: the questions that matter are how code survives changes to its dependencies, its team, and its scale.

| Law / Principle | Definition | Concrete Engineering Practice |
| :--- | :--- | :--- |
| **Hyrum's Law** | With enough users of an API, every observable behavior — ordering, error text, timing — will be depended on by somebody, regardless of what the contract promises. | Treat observable behavior as a de facto contract; check callers before changing output shape; version breaking changes (`R-018`); deliberately randomize what you do not promise (as some hash-map implementations do with iteration order). |
| **Chesterton's Fence** (`R-245`) | Do not remove a fence until you know why it was built. (A general principle from G. K. Chesterton, not from either book.) | Run `git log -S` / `git blame -w -C -C` before deleting guards, retries, or compatibility shims. |
| **Test Behavior, Not Implementation** (`R-240`) | Tests coupled to private methods or mock call order fail on harmless refactors; the book calls these brittle or "change-detector" tests. | Test via public APIs; prefer state verification over interaction verification; prefer real implementations, then fakes, and mocks only at external boundaries (`R-088`, `R-090`). |
| **Test Size** | Classify tests by resources used, not by "unit vs integration": *small* (single process, no I/O, no sleep), *medium* (single machine, localhost only), *large* (multi-machine). | Keep most tests small so they are fast and deterministic; flakiness grows with size. |
| **DAMP over DRY in tests** | Test code should favor "Descriptive And Meaningful Phrases": some duplication is acceptable if each test reads completely on its own. | Avoid logic (loops, conditionals) and deep shared helpers that hide what a test asserts. |
| **Shift Left** | A defect found earlier in the workflow (editor, type checker, pre-submit) is cheaper to fix than one found in production, because less has been built on top of it and the author still has context. | Encode invariants in types, schemas, and CI checks rather than relying on reviewers remembering them. |
| **Beyoncé Rule** | Google's informal rule that if you care about a behavior, it should have an automated test; infrastructure teams are entitled to make changes that pass all existing tests. | Behavior without a test is not protected from the next dependency upgrade or large-scale change. |
| **DRY** (*Pragmatic Programmer*) | Every piece of *knowledge* should have a single authoritative representation. It is about knowledge and intent, not textual similarity. | Do not merge two code fragments that merely look alike but change for different reasons — that creates coupling, not reuse. |
| **Orthogonality** (*Pragmatic Programmer*) | Components are orthogonal when changing one does not affect others. | Ask: "if this requirement changes dramatically, how many modules are affected?" The target answer is one. |
| **Tracer Bullets** (*Pragmatic Programmer*) | A thin end-to-end slice (UI → API → DB → deploy) that is real, kept code — distinct from a **prototype**, which is disposable and explores one risk. | Prove the architecture end to end before filling in features; label throwaway prototypes as such. |
| **Broken Windows** (*Pragmatic Programmer*) | Visible neglect — a disabled lint rule, a flaky test left red — signals that neglect is acceptable and invites more. | Fix or explicitly quarantine with an owner; do not let ignored failures become background noise. |
| **Programming by Coincidence** (*Pragmatic Programmer*) | Code that works without the author knowing why. | Know why it works; if a fix was found by trial and error, find the mechanism before merging. |

Hyrum's Law in miniature: a function returns matches in insertion order by accident of its implementation; a caller takes `results[0]` as "the newest". An optimization that changes iteration order is now a breaking change, although no documented contract was violated. Defenses are to specify and test the ordering, or to make it visibly unordered.

---

## 6. Decision Heuristics & Failure Modes

### 6.1 Which Technique for Which Situation

| Situation | Reach for | Section |
|---|---|---|
| A change needs edits in many files | Find the leaked design decision; consolidate it in one module | 1.2 |
| An API needs many flags to use correctly | Pull complexity downward; choose defaults | 1.3 |
| Code is hard to change but has tests | Tidy first in a separate commit, then change | 2 |
| Code is hard to change and has no tests | Seams → characterization tests → then tidy → then change | 3.1–3.3 |
| No time to get the old code under test | Sprout Method/Class: new behavior in new tested code | 3.2 |
| Replacing a subsystem | Strangler Fig or Branch by Abstraction; never a silent big-bang | 3.5 |
| Two teams keep breaking each other's model | Separate bounded contexts with an explicit relationship | 4.1 |
| Business rule violated under concurrency | Put the rule's data in one aggregate; version-checked writes | 4.2 |
| Tests break on every refactor | Move assertions to public behavior; replace mocks with fakes | 5 |

### 6.2 Common Misapplications

| Misapplication | Why it fails | Correction |
|---|---|---|
| "Deep module" used to justify a god object | Depth is a *small interface* over large functionality, not large size alone; a 3,000-line class with fifty public methods is wide, not deep | Count what a caller must know, not lines |
| "Clean code means small functions" taken to an extreme | Excessive fragmentation creates shallow units and forces readers to chase calls (Ousterhout's critique; Beck's "one pile" tidying exists for this) | Extract when the piece has a nameable purpose and a simpler interface than its body |
| DRY applied to coincidental duplication | Couples things that change independently | Wait for the third occurrence; ask whether they change for the same reason |
| Refactoring without tests, called "cleanup" | Behavior changes silently; nobody can tell | Characterization tests first, or restrict to tool-automated refactorings |
| Characterization tests "fixed" to match the spec before the change | The safety net no longer describes reality | Pin actual behavior; change behavior later in its own commit |
| Mixed structural + behavioral PR | Reviewer cannot verify inertness; revert removes both | Split commits (2.1) |
| Aggregates sized to match the UI screen | Giant transactions, lock contention | Size by invariants (4.2) |
| A single canonical data model across all contexts | Every change needs cross-team agreement | Per-context models, translated at the boundary |
| Defining real errors out of existence | Invalid states are silently accepted | Only for harmless cases; validate strictly at trust boundaries |
| Abstraction added "for future flexibility" | Speculative generality: cost now, benefit hypothetical, and the guess is usually wrong | Add the seam when the second real use appears, or when a test needs it |

---

## 7. Verification Checklist

- [ ] New modules expose narrow, deep interfaces that hide internal complexity; no pass-through layers (`R-236`).
- [ ] A design decision (format, key scheme, policy) is known to exactly one module.
- [ ] Structural tidying commits are separated from behavioral bug-fix/feature commits (`R-237`).
- [ ] Tidying stayed on the path of the task; no unsolicited wide refactors (`R-015`, `R-016`).
- [ ] Unnecessary error branches are designed out where semantically safe; invalid domain/security inputs fail fast (`R-238`).
- [ ] Untested legacy code is locked down with characterization tests, via seams, before behavioral edits (`R-239`).
- [ ] Subsystem replacements use an incremental pattern (strangler, branch by abstraction, expand/contract) with a removal step planned.
- [ ] Domain terms in code match the domain experts' vocabulary within each bounded context (`R-037`).
- [ ] Each transaction modifies one aggregate; cross-aggregate effects flow through events; writes are version-checked.
- [ ] Tests verify observable public behavior rather than private implementation calls (`R-240`).
- [ ] Existing guards/workarounds were audited via git archaeology before removal (`R-245`).

<!-- devskill:eof path=sections/architecture-foundations/software-design-craft.md read-check=cfb5eb -->
