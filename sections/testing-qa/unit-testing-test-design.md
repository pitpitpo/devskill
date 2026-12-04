# 🎯 Unit Testing & Test Design (`unit-testing-test-design.md`)

> **Capability Focus**: Arrange/Act/Assert structure, behaviour-vs-implementation testing, equivalence partitioning and boundary analysis, table-driven tests, error-path tests, async and time control, hexagonal design for testability, snapshot discipline — in TypeScript (Vitest), Python (pytest), Go, and Rust  
> **Version Policy**: Evergreen standard — runner APIs and flags shown are illustrative; verify against the current stable release of each tool (`R-281`, `R-282`).  
> **Classification**: Testing & Quality Assurance — Test Design  
> **Applicability**: All engineers and coding agents writing or reviewing unit tests  
> **Governing Rules**: **R-005**, **R-031**, **R-040**, **R-041**, **R-085**, **R-086**, **R-087**, **R-089**, **R-090**, **R-091**, **R-092**, **R-095**, **R-096**, **R-097**, **R-101**  
> **Prerequisites**: Suite-level strategy in [`test-pyramid.md`](test-pyramid.md); boundary tests with real infrastructure in [`integration-contract.md`](integration-contract.md)  

---

## 1. Title, Metadata & Scope

This document covers the design of individual unit tests: what to assert, how to choose inputs, how to structure the test, and how to shape production code so that it can be tested without mocks. It does not cover suite shape or CI layering ([`test-pyramid.md`](test-pyramid.md)), database and service-boundary tests ([`integration-contract.md`](integration-contract.md)), browser tests ([`e2e-playwright.md`](e2e-playwright.md)), or generated-input techniques ([`property-mutation-fuzz-testing.md`](property-mutation-fuzz-testing.md)).

A **unit test** here means: a test of one behaviour through a public entry point, running in-process, with no network, disk, or database (**R-089**), fast enough that thousands run inside the suite's time budget (**R-095**). The "unit" is a unit of *behaviour*; it may span several collaborating classes or functions.

The recurring failures this standard addresses:

1. Tests that mirror the implementation and therefore break on every refactor while missing real bugs.
2. Tests with only happy-path examples chosen at random, leaving boundaries and error paths unexercised.
3. Tests that cannot fail: asserting on a mock's canned value, or having no meaningful assertion (**R-085**).
4. Tests that depend on wall-clock time, sleep, or execution order.
5. Production code with I/O tangled into logic, which forces heavy mocking.
6. Large snapshots approved without being read.

---

## 2. Core Philosophy & Golden Rules

> **"Test what the code promises, at the edges where the promise changes, through the door callers use — and design the code so that door needs no mocks."**

1. **Assert observable behaviour.** Return values, raised errors, state visible through the public API, and messages sent to external ports. Private methods, internal call counts, and field layout are implementation and are free to change.
2. **One behaviour per test, one reason to fail.** Several `expect` lines are fine when they describe one outcome. Two behaviours in one test hide the second when the first fails.
3. **Arrange / Act / Assert, visibly separated** (**R-097**). Exactly one Act. If the Arrange section is long, the design or the test data builders need work, not the test.
4. **Choose inputs by partition and boundary, not by imagination** (**R-092**). For each input, identify the classes that the code treats alike, test one representative of each, then test both sides of every boundary between classes.
5. **Error paths are first-class** (**R-091**). Every documented failure has a test that asserts the *specific* error type or code, not merely "something was thrown".
6. **A test must have been seen to fail.** Write it before the fix, or break the code on purpose once (**R-005**). A test never observed red is unverified.
7. **Tests are deterministic and independent** (**R-086**). No shared mutable state, no reliance on order, no real clock, no sleep (**R-087**).
8. **Push I/O to the edges** (**R-040**, **R-041**). Logic that takes values and returns values needs no doubles at all. Doubles are for ports at the system boundary (**R-090**).
9. **Test names state the rule.** `rejects withdrawal above balance` survives refactoring; `test_withdraw_2` and `calls repository.save` do not. A failing name should tell the reader which requirement broke without opening the file.
10. **Expected values are literals, not recomputed.** Asserting `expect(total).toBe(price * qty * 1.2)` re-implements the code under test and repeats its bugs. Write `toBe(2400)`.

---

## 3. Architecture & Testability Design

### 3.1 Functional Core, Imperative Shell (Hexagonal)

```
                  ┌───────────────────────────────────────────────┐
   HTTP / CLI ───►│  Driving adapter (controller, handler)        │   thin: parse, call, map errors
                  └──────────────────────┬────────────────────────┘
                                         ▼
                  ┌───────────────────────────────────────────────┐
                  │  Application service / use case               │   orchestrates ports,
                  │  (depends only on port interfaces)            │   owns the transaction
                  └───────┬──────────────────────────────┬────────┘
                          ▼                              ▼
          ┌──────────────────────────┐     ┌──────────────────────────────┐
          │  Domain core (pure)      │     │  Ports (interfaces)          │
          │  rules, calculations,    │     │  Repository, Gateway, Clock, │
          │  state transitions       │     │  IdGenerator, Publisher      │
          └──────────────────────────┘     └──────────────┬───────────────┘
                                                          ▼
                                           ┌──────────────────────────────┐
                                           │  Driven adapters             │
                                           │  Postgres, HTTP client,      │
                                           │  system clock, broker        │
                                           └──────────────────────────────┘

  Unit tests:        domain core (no doubles) + use cases (in-memory fakes of ports)
  Integration tests: each driven adapter against the real dependency
  Few E2E tests:     the wiring of everything together
```

The dependency rule (**R-031**): source dependencies point inward. The domain core imports nothing from frameworks, drivers, or the clock. That is what makes it testable with plain function calls.

### 3.2 Which Test Style for Which Code

| Code under test | Test style | Doubles | Assert on |
| :--- | :--- | :--- | :--- |
| Pure function (calculation, validation, parsing, mapping) | Table-driven / parametrized examples; add property tests for wide input spaces | None | Return value or error |
| Stateful domain object (aggregate, state machine) | Sequence of public calls | None | State through public getters; emitted domain events |
| Use case orchestrating ports | Sociable test with in-memory fakes | Fakes for repositories, clock, id generator; recording fake for outbound messages | Resulting state in the fake; messages recorded; returned result |
| Adapter (SQL repository, HTTP client) | **Not a unit test.** Integration test against the real dependency or a network-level stub | Real DB container / HTTP stub server | Round-trip behaviour |
| Controller / handler | Thin; cover through an in-process HTTP integration test | Real app wiring, fake ports | Status code, body, headers |
| Glue with no branching | Usually no dedicated unit test | — | Covered by the integration test that exercises it |

### 3.3 Behaviour vs Implementation: Deciding What to Assert

| Question | If yes | If no |
| :--- | :--- | :--- |
| Would a caller or user notice if this changed? | It is behaviour: assert it | It is implementation: do not assert it |
| Is the call to a collaborator itself the required outcome (email sent, event published, payment captured)? | Verify the message at the port, with a recording fake or spy | Assert on resulting state instead of the call |
| Could a correct refactor (inline, extract, cache, batch, reorder independent steps) make this assertion fail? | The assertion is over-specified: loosen it to the outcome | Keep it |
| Does the assertion need access to a private member or a test-only getter? | The behaviour is not observable; either it does not matter, or the public API is missing something | — |

State verification versus interaction verification: prefer **state** ("the order is stored as paid") because it is indifferent to how the result was reached. Use **interaction** verification only for commands leaving the system through a port, and verify the message content, not incidental call counts on queries.

### 3.4 Input Selection: Equivalence Partitioning and Boundary Value Analysis

Procedure for each parameter:

1. List the partitions: ranges or categories within which the specification says behaviour is the same, including invalid ones.
2. Pick one representative per partition.
3. For every boundary between partitions, test the last value on one side and the first on the other. Off-by-one errors (`<` vs `<=`) live exactly there.
4. Add the special values of the type: zero, empty, one element, maximum, negative, `null`/`None` where the type allows it, non-ASCII text, duplicates.
5. For multiple parameters, cover each partition of each parameter at least once; test combinations only where the parameters interact in the specification. Full cross-products explode and mostly re-test the same branch.

Worked example — discount rule: "orders under 50.00 get no discount; from 50.00 up to but not including 200.00 get 5%; 200.00 and above get 10%; members get an extra 2 percentage points; a negative or fractional-cent subtotal is invalid".

| Partition (subtotal in cents) | Representative | Boundary values to add |
| :--- | :--- | :--- |
| Invalid: negative | `-1` | `-1` (adjacent to 0) |
| Invalid: not an integer | `10.5` | — |
| No discount: 0 – 4999 | `2500` | `0`, `4999` |
| 5%: 5000 – 19999 | `10000` | `5000`, `19999` |
| 10%: 20000 and up | `50000` | `20000` |

That yields about ten cases, each justified, instead of three arbitrary ones. Section 4.1 implements exactly this table.

---

## 4. Concrete Production Code & Patterns

### 4.1 TypeScript (Vitest): AAA, Parametrized Boundaries, Error Paths

```typescript
// discount.ts
export class InvalidOrderError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "InvalidOrderError";
  }
}

export interface DiscountInput {
  subtotalCents: number;
  isMember: boolean;
}

const TIER_ONE_MIN_CENTS = 5_000;
const TIER_TWO_MIN_CENTS = 20_000;
const TIER_ONE_BASIS_POINTS = 500;
const TIER_TWO_BASIS_POINTS = 1_000;
const MEMBER_BONUS_BASIS_POINTS = 200;
const BASIS_POINT_DIVISOR = 10_000;

export function discountCents({ subtotalCents, isMember }: DiscountInput): number {
  if (!Number.isInteger(subtotalCents) || subtotalCents < 0) {
    throw new InvalidOrderError(`subtotalCents must be a non-negative integer, got ${subtotalCents}`);
  }
  const tier =
    subtotalCents >= TIER_TWO_MIN_CENTS
      ? TIER_TWO_BASIS_POINTS
      : subtotalCents >= TIER_ONE_MIN_CENTS
        ? TIER_ONE_BASIS_POINTS
        : 0;
  const basisPoints = tier + (isMember ? MEMBER_BONUS_BASIS_POINTS : 0);
  return Math.floor((subtotalCents * basisPoints) / BASIS_POINT_DIVISOR);
}
```

```typescript
// discount.test.ts
import { describe, expect, it } from "vitest";
import { discountCents, InvalidOrderError } from "./discount";

describe("discountCents", () => {
  it.each([
    // partition: no discount
    { subtotalCents: 0, isMember: false, expected: 0, why: "lower bound of valid range" },
    { subtotalCents: 4_999, isMember: false, expected: 0, why: "last value below tier one" },
    // partition: 5%
    { subtotalCents: 5_000, isMember: false, expected: 250, why: "first value of tier one" },
    { subtotalCents: 19_999, isMember: false, expected: 999, why: "last value of tier one, rounds down" },
    // partition: 10%
    { subtotalCents: 20_000, isMember: false, expected: 2_000, why: "first value of tier two" },
    // member bonus interacts with every tier
    { subtotalCents: 4_999, isMember: true, expected: 99, why: "member below tier one gets bonus only" },
    { subtotalCents: 20_000, isMember: true, expected: 2_400, why: "member bonus adds to tier two" },
  ])("returns $expected for $subtotalCents (member=$isMember): $why", ({ subtotalCents, isMember, expected }) => {
    // Arrange: inputs come from the table row

    // Act
    const result = discountCents({ subtotalCents, isMember });

    // Assert
    expect(result).toBe(expected);
  });

  it.each([-1, 10.5, Number.NaN])("rejects invalid subtotal %s", (subtotalCents) => {
    expect(() => discountCents({ subtotalCents, isMember: false })).toThrow(InvalidOrderError);
  });
});
```

Points to copy: expected values are hand-computed literals; each row carries its reason; the error test asserts the error *class*, so an unrelated `TypeError` would not satisfy it; the `19_999 → 999` row pins the rounding direction, which is a business decision that would otherwise be accidental.

### 4.2 Python (pytest): Parametrize with IDs, `pytest.raises` with `match`

```python
# durations.py
import re
from datetime import timedelta

_TOKEN = re.compile(r"(\d+)([hms])")
_UNIT_SECONDS = {"h": 3600, "m": 60, "s": 1}
MAX_SECONDS = 24 * 3600


def parse_duration(text: str) -> timedelta:
    """Parse strings such as '90s' or '1h30m'. Each unit may appear once; maximum 24h."""
    if not text:
        raise ValueError("duration is empty")

    position = 0
    total_seconds = 0
    seen_units: set[str] = set()
    for match in _TOKEN.finditer(text):
        if match.start() != position:
            break
        value, unit = match.groups()
        if unit in seen_units:
            raise ValueError(f"unit {unit!r} repeated in {text!r}")
        seen_units.add(unit)
        total_seconds += int(value) * _UNIT_SECONDS[unit]
        position = match.end()

    if position != len(text):
        raise ValueError(f"invalid duration at offset {position}: {text!r}")
    if total_seconds > MAX_SECONDS:
        raise ValueError(f"duration exceeds 24h: {text!r}")
    return timedelta(seconds=total_seconds)
```

```python
# test_durations.py
from datetime import timedelta

import pytest

from durations import parse_duration


@pytest.mark.parametrize(
    ("text", "expected_seconds"),
    [
        pytest.param("90s", 90, id="seconds-only"),
        pytest.param("1h30m", 5400, id="two-units"),
        pytest.param("0s", 0, id="zero-is-valid"),
        pytest.param("24h", 86400, id="upper-boundary-inclusive"),
        pytest.param("23h59m60s", 86400, id="upper-boundary-via-sum"),
    ],
)
def test_parses_valid_durations(text: str, expected_seconds: int) -> None:
    assert parse_duration(text) == timedelta(seconds=expected_seconds)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        pytest.param("", "empty", id="empty-string"),
        pytest.param("h", "invalid duration at offset 0", id="unit-without-number"),
        pytest.param("15x", "invalid duration at offset 0", id="unknown-unit"),
        pytest.param("1h 30m", "invalid duration at offset 2", id="embedded-space"),
        pytest.param("-5m", "invalid duration at offset 0", id="negative"),
        pytest.param("1h1h", "repeated", id="repeated-unit"),
        pytest.param("24h1s", "exceeds 24h", id="just-over-upper-boundary"),
    ],
)
def test_rejects_invalid_durations(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_duration(text)
```

`pytest.raises(..., match=...)` matters: without `match`, any `ValueError` raised for the wrong reason (for example `int("")`) would pass the test. Explicit `id=` values make the failure line readable (`test_rejects_invalid_durations[embedded-space]`).

### 4.3 Go: Table-Driven Tests with Subtests and Sentinel Errors

```go
// ledger.go
package ledger

import (
	"errors"
	"fmt"
)

var (
	ErrInvalidAmount     = errors.New("amount must be positive")
	ErrInsufficientFunds = errors.New("insufficient funds")
)

type Account struct {
	balanceCents int64
}

func NewAccount(openingCents int64) *Account {
	return &Account{balanceCents: openingCents}
}

func (a *Account) BalanceCents() int64 { return a.balanceCents }

func (a *Account) Withdraw(amountCents int64) error {
	if amountCents <= 0 {
		return fmt.Errorf("withdraw %d: %w", amountCents, ErrInvalidAmount)
	}
	if amountCents > a.balanceCents {
		return fmt.Errorf("withdraw %d from %d: %w", amountCents, a.balanceCents, ErrInsufficientFunds)
	}
	a.balanceCents -= amountCents
	return nil
}
```

```go
// ledger_test.go
package ledger

import (
	"errors"
	"testing"
)

func TestAccountWithdraw(t *testing.T) {
	tests := []struct {
		name        string
		opening     int64
		amount      int64
		wantErr     error
		wantBalance int64
	}{
		{name: "partial withdrawal", opening: 1000, amount: 400, wantBalance: 600},
		{name: "exact balance empties account", opening: 1000, amount: 1000, wantBalance: 0},
		{name: "one cent over balance is rejected", opening: 1000, amount: 1001, wantErr: ErrInsufficientFunds, wantBalance: 1000},
		{name: "zero amount is rejected", opening: 1000, amount: 0, wantErr: ErrInvalidAmount, wantBalance: 1000},
		{name: "negative amount is rejected", opening: 1000, amount: -1, wantErr: ErrInvalidAmount, wantBalance: 1000},
		{name: "empty account rejects any withdrawal", opening: 0, amount: 1, wantErr: ErrInsufficientFunds, wantBalance: 0},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			account := NewAccount(tc.opening)

			err := account.Withdraw(tc.amount)

			if !errors.Is(err, tc.wantErr) {
				t.Fatalf("Withdraw(%d) error = %v, want %v", tc.amount, err, tc.wantErr)
			}
			if got := account.BalanceCents(); got != tc.wantBalance {
				t.Errorf("balance after Withdraw(%d) = %d, want %d", tc.amount, got, tc.wantBalance)
			}
		})
	}
}
```

`errors.Is(err, nil)` is true only when `err` is nil, so one comparison covers both success and failure rows. Each failing row also asserts the balance is **unchanged**, which is the half of an error path most often forgotten. Run one row with `go test -run 'TestAccountWithdraw/exact_balance'`.

### 4.4 Rust: Unit Tests Beside the Code, Typed Errors

```rust
// src/port.rs
#[derive(Debug, PartialEq, Eq)]
pub enum PortError {
    Empty,
    NotANumber,
    OutOfRange(u64),
    Reserved(u16),
}

const FIRST_UNPRIVILEGED_PORT: u16 = 1024;

pub fn parse_port(input: &str) -> Result<u16, PortError> {
    let trimmed = input.trim();
    if trimmed.is_empty() {
        return Err(PortError::Empty);
    }
    let value: u64 = trimmed.parse().map_err(|_| PortError::NotANumber)?;
    if value == 0 {
        return Err(PortError::OutOfRange(value));
    }
    let port = u16::try_from(value).map_err(|_| PortError::OutOfRange(value))?;
    if port < FIRST_UNPRIVILEGED_PORT {
        return Err(PortError::Reserved(port));
    }
    Ok(port)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_boundaries_of_the_unprivileged_range() {
        assert_eq!(parse_port("1024"), Ok(1024));
        assert_eq!(parse_port("65535"), Ok(65535));
        assert_eq!(parse_port("  8080\n"), Ok(8080));
    }

    #[test]
    fn rejects_each_invalid_class_with_a_specific_error() {
        let cases: [(&str, PortError); 7] = [
            ("", PortError::Empty),
            ("   ", PortError::Empty),
            ("http", PortError::NotANumber),
            ("-1", PortError::NotANumber),
            ("0", PortError::OutOfRange(0)),
            ("65536", PortError::OutOfRange(65536)),
            ("1023", PortError::Reserved(1023)),
        ];

        for (input, expected) in cases {
            assert_eq!(parse_port(input), Err(expected), "input: {input:?}");
        }
    }
}
```

Prefer returning and asserting typed `Result` errors over `#[should_panic]`; a panic test passes for *any* panic, including an unrelated index-out-of-bounds. A loop over a case table is the idiomatic std-only form; the custom message (`"input: {input:?}"`) replaces the per-case name that subtests give in other runners. Crates such as `rstest` provide named parametrized cases if that is preferred.

### 4.5 Hexagonal Use Case with Fakes and an Injected Clock (TypeScript)

```typescript
// confirm-order.ts
export interface Clock {
  now(): Date;
}

export interface Order {
  id: string;
  status: "pending" | "confirmed" | "expired";
  totalCents: number;
  createdAt: Date;
  confirmedAt?: Date;
}

export interface OrderRepository {
  findById(id: string): Promise<Order | null>;
  save(order: Order): Promise<void>;
}

export interface PaymentGateway {
  capture(orderId: string, amountCents: number): Promise<{ captured: boolean }>;
}

export type ConfirmResult =
  | { ok: true; order: Order }
  | { ok: false; reason: "not_found" | "expired" | "payment_declined" };

const RESERVATION_WINDOW_MS = 15 * 60 * 1000;

export async function confirmOrder(
  deps: { orders: OrderRepository; payments: PaymentGateway; clock: Clock },
  orderId: string,
): Promise<ConfirmResult> {
  const order = await deps.orders.findById(orderId);
  if (order === null) return { ok: false, reason: "not_found" };

  const now = deps.clock.now();
  if (now.getTime() - order.createdAt.getTime() > RESERVATION_WINDOW_MS) {
    await deps.orders.save({ ...order, status: "expired" });
    return { ok: false, reason: "expired" };
  }

  const payment = await deps.payments.capture(order.id, order.totalCents);
  if (!payment.captured) return { ok: false, reason: "payment_declined" };

  const confirmed: Order = { ...order, status: "confirmed", confirmedAt: now };
  await deps.orders.save(confirmed);
  return { ok: true, order: confirmed };
}
```

```typescript
// confirm-order.test.ts
import { expect, it } from "vitest";
import { confirmOrder, type Clock, type Order, type OrderRepository, type PaymentGateway } from "./confirm-order";

class InMemoryOrders implements OrderRepository {
  private readonly rows = new Map<string, Order>();
  constructor(seed: Order[] = []) {
    for (const order of seed) this.rows.set(order.id, order);
  }
  async findById(id: string): Promise<Order | null> {
    return this.rows.get(id) ?? null;
  }
  async save(order: Order): Promise<void> {
    this.rows.set(order.id, order);
  }
}

class RecordingPayments implements PaymentGateway {
  readonly captures: Array<{ orderId: string; amountCents: number }> = [];
  constructor(private readonly outcome: boolean) {}
  async capture(orderId: string, amountCents: number): Promise<{ captured: boolean }> {
    this.captures.push({ orderId, amountCents });
    return { captured: this.outcome };
  }
}

const fixedClock = (iso: string): Clock => ({ now: () => new Date(iso) });

const pendingOrder: Order = {
  id: "ord_1",
  status: "pending",
  totalCents: 4_200,
  createdAt: new Date("2024-03-01T12:00:00Z"),
};

it("confirms and captures the full amount inside the reservation window", async () => {
  const orders = new InMemoryOrders([pendingOrder]);
  const payments = new RecordingPayments(true);

  const result = await confirmOrder({ orders, payments, clock: fixedClock("2024-03-01T12:15:00Z") }, "ord_1");

  expect(result.ok).toBe(true);
  expect(await orders.findById("ord_1")).toMatchObject({
    status: "confirmed",
    confirmedAt: new Date("2024-03-01T12:15:00Z"),
  });
  expect(payments.captures).toEqual([{ orderId: "ord_1", amountCents: 4_200 }]);
});

it("expires the order one millisecond after the window and never charges", async () => {
  const orders = new InMemoryOrders([pendingOrder]);
  const payments = new RecordingPayments(true);

  const result = await confirmOrder({ orders, payments, clock: fixedClock("2024-03-01T12:15:00.001Z") }, "ord_1");

  expect(result).toEqual({ ok: false, reason: "expired" });
  expect((await orders.findById("ord_1"))?.status).toBe("expired");
  expect(payments.captures).toEqual([]);
});

it("leaves the order pending when payment is declined", async () => {
  const orders = new InMemoryOrders([pendingOrder]);

  const result = await confirmOrder(
    { orders, payments: new RecordingPayments(false), clock: fixedClock("2024-03-01T12:05:00Z") },
    "ord_1",
  );

  expect(result).toEqual({ ok: false, reason: "payment_declined" });
  expect((await orders.findById("ord_1"))?.status).toBe("pending");
});
```

No mocking library is involved. The window boundary is tested on both sides (exactly 15:00.000 succeeds, 15:00.001 expires) because the clock is a value. The payment assertion is a legitimate interaction check: charging the card is the externally visible command. The fakes are a few lines each and should pass the same contract suite as the real adapters (see the contract pattern in [`test-pyramid.md`](test-pyramid.md)).

### 4.6 Testing Async Code and Time

Decision table for time-dependent code:

| Situation | Technique | Reason |
| :--- | :--- | :--- |
| Logic reads "now" (expiry, scheduling, age) | Inject a clock port; pass a fixed instant | Boundaries become literal values; no global patching |
| Logic waits (retry backoff, debounce, timeout) | Inject the sleep function, or use the runtime's virtual time (Vitest fake timers, Tokio paused time, Go `testing/synctest` where your Go version provides it) | The test runs in microseconds and asserts the exact delays |
| Code you cannot change reads the system clock | Runner-level clock freezing (`vi.setSystemTime`, `freezegun` / `time-machine`) | Fallback only; global patching can leak between tests if not restored |
| Waiting for a background task to finish | Await its completion handle (promise, `JoinHandle`, channel, `WaitGroup`); bound the wait with a deadline that fails the test | A fixed sleep is both too slow and not long enough (**R-087**) |

**Python — retry with injected sleep (pytest-asyncio or anyio plugin required for async tests):**

```python
# retry.py
import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


class TransientError(Exception):
    """Raised by operations that may succeed if retried."""


async def retry(
    operation: Callable[[], Awaitable[T]],
    *,
    attempts: int,
    base_delay_seconds: float,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    for attempt in range(1, attempts + 1):
        try:
            return await operation()
        except TransientError:
            if attempt == attempts:
                raise
            await sleep(base_delay_seconds * 2 ** (attempt - 1))
    raise RuntimeError("retry loop exited without returning or raising")
```

```python
# test_retry.py
import pytest

from retry import TransientError, retry


class FlakyOperation:
    def __init__(self, failures_before_success: int) -> None:
        self.calls = 0
        self._failures = failures_before_success

    async def __call__(self) -> str:
        self.calls += 1
        if self.calls <= self._failures:
            raise TransientError(f"attempt {self.calls} failed")
        return "ok"


class RecordingSleep:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)


@pytest.mark.asyncio
async def test_retries_with_exponential_backoff_until_success() -> None:
    operation = FlakyOperation(failures_before_success=2)
    sleep = RecordingSleep()

    result = await retry(operation, attempts=5, base_delay_seconds=0.1, sleep=sleep)

    assert result == "ok"
    assert operation.calls == 3
    assert sleep.delays == [0.1, 0.2]


@pytest.mark.asyncio
async def test_raises_last_error_and_does_not_sleep_after_final_attempt() -> None:
    operation = FlakyOperation(failures_before_success=10)
    sleep = RecordingSleep()

    with pytest.raises(TransientError, match="attempt 3 failed"):
        await retry(operation, attempts=3, base_delay_seconds=0.1, sleep=sleep)

    assert sleep.delays == [0.1, 0.2]
```

**Go — waiting for asynchronous completion with a deadline instead of a sleep:**

```go
package worker

import (
	"context"
	"testing"
	"time"
)

type Job struct{ ID string }

// Run processes jobs until the context is cancelled, reporting each finished ID.
func Run(ctx context.Context, jobs <-chan Job, done chan<- string) {
	for {
		select {
		case <-ctx.Done():
			return
		case job := <-jobs:
			done <- job.ID
		}
	}
}

func TestRunReportsFinishedJob(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	t.Cleanup(cancel)

	jobs := make(chan Job, 1)
	done := make(chan string, 1)
	go Run(ctx, jobs, done)

	jobs <- Job{ID: "job-1"}

	select {
	case id := <-done:
		if id != "job-1" {
			t.Fatalf("finished job = %q, want %q", id, "job-1")
		}
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for job to finish")
	}
}
```

The two-second value is a failure deadline, not a wait: the passing path returns as soon as the result arrives. Run concurrent tests with `go test -race`.

**Rust — Tokio virtual time (`tokio` with the `test-util` feature):**

```rust
use std::future::Future;
use std::time::Duration;
use tokio::time::timeout;

pub async fn with_deadline<F, T>(operation: F, limit: Duration) -> Option<T>
where
    F: Future<Output = T>,
{
    timeout(limit, operation).await.ok()
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::time::{sleep, Instant};

    #[tokio::test(start_paused = true)]
    async fn returns_none_when_the_operation_outlives_the_deadline() {
        let started = Instant::now();
        let slow = async {
            sleep(Duration::from_secs(30)).await;
            42
        };

        let result = with_deadline(slow, Duration::from_secs(5)).await;

        assert_eq!(result, None);
        // Virtual clock: about 5 simulated seconds passed, almost no real time.
        let elapsed = started.elapsed();
        assert!(elapsed >= Duration::from_secs(5) && elapsed < Duration::from_secs(6));
    }

    #[tokio::test(start_paused = true)]
    async fn returns_the_value_when_the_operation_is_fast_enough() {
        let fast = async {
            sleep(Duration::from_secs(1)).await;
            42
        };

        assert_eq!(with_deadline(fast, Duration::from_secs(5)).await, Some(42));
    }
}
```

With the clock paused, the runtime advances virtual time to the next pending timer whenever all tasks are idle, so the test is exact and instantaneous.

### 4.7 Snapshot-Test Discipline

A snapshot asserts "the output is the same as last time". It is appropriate when the *whole* output is the contract and is small enough to review; it is harmful when it stands in for thinking about what should be asserted (**R-101**).

| Use a snapshot | Use explicit assertions instead |
| :--- | :--- |
| Serialized formats that must not drift: error payload shape, generated SQL, CLI help text, code-generator output | Business values (totals, statuses, permissions) |
| Small, stable, deterministic output (tens of lines) | Large rendered component trees where most of the content is irrelevant to the behaviour |
| Characterisation tests before refactoring legacy code (temporary safety net) | Anything containing timestamps, random ids, or ordering that is not part of the contract |

Rules:

1. **Prefer inline snapshots** so the expected value sits in the test and appears in the PR diff next to the code.
2. **Neutralise volatile fields** with property matchers or by normalising before the snapshot; never accept a snapshot that changes on every run.
3. **Never bulk-update.** `-u` / `--snapshot-update` / `cargo insta accept` / `-update` flags rewrite expectations to whatever the code now does. Update one test at a time and read the diff as you would a production change.
4. **CI must not write snapshots.** Configure the runner so a missing or mismatched snapshot fails in CI rather than being created (Vitest and Jest do this when the `CI` environment variable is set; verify for your runner).
5. **Delete obsolete snapshots** when tests are removed; orphaned files hide what is actually asserted.

```typescript
import { expect, it } from "vitest";

function toProblemDetails(error: { code: string; message: string }, requestId: string) {
  return {
    type: `https://errors.example.com/${error.code}`,
    title: error.message,
    status: 409,
    requestId,
  };
}

it("serializes a conflict as a stable problem+json shape", () => {
  const body = toProblemDetails({ code: "order-already-confirmed", message: "Order already confirmed" }, "req_8f2c");

  expect(body).toMatchInlineSnapshot(
    { requestId: expect.any(String) },
    `
    {
      "requestId": Any<String>,
      "status": 409,
      "title": "Order already confirmed",
      "type": "https://errors.example.com/order-already-confirmed",
    }
  `,
  );
});
```

Equivalents: `syrupy` (pytest), `insta` (Rust), golden files under `testdata/` with an explicit `-update` flag (Go).

---

## 5. Security & Performance Considerations

**Security**

- **Security rules are behaviour and get unit tests.** Authorization predicates (`can(actor, action, resource)`), input validators, redaction functions, and token-expiry logic are pure and cheap to test exhaustively at their boundaries, including the deny cases (**R-091**).
- **Test the negative space of validators** with hostile partitions: oversized input, control characters, mixed encodings, path separators, leading/trailing whitespace. Generated-input techniques extend this ([`property-mutation-fuzz-testing.md`](property-mutation-fuzz-testing.md)).
- **No real secrets or personal data in test code or snapshots.** Use obviously synthetic values; snapshots are committed and widely readable.
- **Test-only backdoors do not ship.** If a test needs access, add a port or constructor parameter rather than an environment flag that disables a check in production code.
- **Assert that errors do not leak internals**: a unit test on the error mapper should confirm stack traces and SQL text are absent from client-facing messages.

**Performance of the suite**

- The unit suite's budget is 60 seconds (**R-095**). A single unit test that needs more than roughly 100 ms is usually doing hidden I/O or real waiting; find it with the runner's slow-test report (`pytest --durations=10`, `go test -v` timings, Vitest reporter output).
- Virtual time and injected sleep remove real waiting entirely; they are the main lever for async-heavy suites.
- Expensive immutable setup (parsing a large schema, compiling a regex set) can be shared per file or per process; anything mutable must be per-test (**R-086**).
- Run tests in parallel by default (Vitest workers, `pytest -n auto` with pytest-xdist, `t.Parallel()`, Cargo's default threads). A suite that only passes serially has shared state that will surface later as flakiness.
- Unit tests are not benchmarks. Do not assert on elapsed wall time in a unit test; use the benchmark tooling in [`performance-load-testing.md`](performance-load-testing.md).

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Replacement |
| :--- | :--- | :--- |
| Asserting internal calls (`repo.find` called once) for a query | Refactor to caching or batching breaks the test with no behaviour change | Assert on returned result or resulting state |
| Stub returns X, test asserts X came back | Tests the mocking library; passes with the implementation deleted | Use a fake with real behaviour, or test at the level where logic exists |
| Expected value recomputed with the same formula as the code | Shared bug in both; test can never disagree | Hand-computed literal |
| Only happy-path examples | Off-by-one and error handling untested | Partition table + both sides of each boundary + each error |
| `expect(fn).toThrow()` / bare `pytest.raises(Exception)` / `#[should_panic]` | Passes on any failure, including a typo-induced one | Assert the specific error type, code, or message |
| Error-path test that does not check state afterwards | Partial mutation on failure goes unnoticed | Assert state is unchanged (or correctly rolled back) |
| Multiple Acts in one test ("and then...") | First failure hides the rest; unclear which step is under test | Split into tests with the earlier steps as Arrange |
| Logic in tests (loops with conditionals, computed expectations) | The test needs its own tests | Flat table of inputs and literal outputs |
| Shared mutable fixture or module-level state | Order-dependent failures under parallelism | Fresh objects per test via builders |
| `sleep` to wait for async work | Slow and still flaky on a loaded runner | Await completion; virtual time; deadline as failure bound only |
| Patching the global clock/module without restore | Leaks into later tests | Inject a clock; if patching, restore in teardown |
| Mocking types you do not own (SDK classes, ORM sessions) | Mock drifts from the real library; false green | Wrap in an adapter you own; fake the adapter; integration-test the adapter |
| Giant snapshot of a whole page or response | Reviewers approve unread diffs; real regressions slip through | Small inline snapshot of the contractual part, or explicit assertions |
| Test names like `test1`, `works`, `handles edge case` | Failure report conveys nothing | Name the rule and the condition |
| Skipping or deleting a failing test to get green | Loss of the only detector for that behaviour (**R-096**) | Fix the code, or change the test with the requirement change stated |
| Testing private methods via reflection or export-for-test | Couples tests to structure | Test through the public entry point; if that is too hard, extract a pure function with its own public contract |
| 100% coverage of trivial accessors | Effort spent where no bug can hide | Spend it on boundaries and error paths |

---

## 7. Verification Checklist

- [ ] Each test has visibly separated Arrange / Act / Assert with exactly one Act.
- [ ] Test names state the business rule and condition; a failure is understandable from the name alone.
- [ ] Assertions target observable behaviour (results, public state, messages at ports), not private members or incidental call counts.
- [ ] Inputs were chosen from an explicit partition list; both sides of every boundary are covered.
- [ ] Every documented error has a test asserting the specific error type/code and that state is unchanged afterwards.
- [ ] Expected values are literals, not recomputed with the production formula.
- [ ] Parametrized/table-driven form is used wherever three or more cases share a shape, and each case is named.
- [ ] No test sleeps, reads the real clock, uses unseeded randomness, or touches network, disk, or database.
- [ ] Time-dependent logic receives a clock or sleep function, or uses the runtime's virtual time.
- [ ] Domain logic is pure and tested without doubles; use cases are tested with in-memory fakes of owned ports.
- [ ] No mocks of internal collaborators or of third-party types; third-party APIs are wrapped in owned adapters.
- [ ] Snapshots are small, inline where possible, free of volatile fields, and were updated one at a time after reading the diff.
- [ ] Each new test was observed failing (before the fix, or by temporarily breaking the code).
- [ ] The suite passes in random order and in parallel, inside the 60-second unit budget.

<!-- devskill:eof path=sections/testing-qa/unit-testing-test-design.md read-check=21fa31 -->
