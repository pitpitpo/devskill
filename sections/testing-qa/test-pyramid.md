# 🧪 The Industrial Test Pyramid: Unit, Integration, Contract & E2E Strategies

> **Standard Identifier**: `SEC-TESTING-PYRAMID-001`  
> **Status**: Active / Production Standard  
> **Target Audience**: QA Architects, Software Engineers, Tech Leads  
> **Classification**: Level 4 Testing & Quality Assurance Guide  
> **Governing Rules**: **R-004**, **R-011**, **R-084** – **R-102**, **R-202**  
> **Related**: [`unit-testing-test-design.md`](unit-testing-test-design.md), [`integration-contract.md`](integration-contract.md), [`e2e-playwright.md`](e2e-playwright.md), [`property-mutation-fuzz-testing.md`](property-mutation-fuzz-testing.md), [`performance-load-testing.md`](performance-load-testing.md)  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Structure your test suite according to the Test Pyramid: 70% Unit, 20% Integration, 10% End-to-End. High test coverage with brittle, slow E2E tests creates a flaky deployment pipeline. Test business logic in pure unit tests, verify boundaries with real Testcontainers in integration tests, and reserve E2E tests for critical smoke paths.*

Flaky tests erode engineer confidence and slow down release velocity. A pyramid-shaped suite keeps the inner feedback loop short (the tests for the code you just touched finish in seconds; the whole unit suite stays inside the 60-second budget of **R-095**) while the slower layers supply environment parity in CI.

Three clarifications keep the golden rule from being applied mechanically:

1. **The ratio is a shape, not a quota.** 70/20/10 (**R-084**) is the default distribution for a service with real domain logic. It describes where *most of the assertions* should live, measured roughly by test count. Nobody should write or delete tests to hit a percentage. Section 2.1 states when a different shape is the honest answer and how to record that deviation.
2. **The pyramid is an economic argument.** A test is worth its cost when the bugs it catches are cheaper to catch there than anywhere else. Cost has four parts: time to run, time to write, time to diagnose a failure, and false-alarm rate. Lower layers win on all four *when the bug is expressible there*. A serialization mismatch between two services is not expressible in a unit test, so no number of unit tests covers it.
3. **Every test must be able to fail.** A green run only counts when the runner completed with real assertions executed (**R-004**), and a failing test is fixed by fixing the code or the requirement, never by weakening the assertion (**R-011**, **R-096**).

---

## 2. The Testing Pyramid Architecture

```
                               ┌─────────────┐
                               │     E2E     │  ~10% (Critical journeys, Playwright)
                               │   (Slow)    │
                               ├─────────────┤
                               │ INTEGRATION │  ~20% (Testcontainers, Real DB/Redis)
                               │  (Medium)   │
                               ├─────────────┤
                               │    UNIT     │  ~70% (Domain logic, pure functions,
                               │   (Fast)    │        fast, deterministic)
                               └─────────────┘
              Static analysis (types, lint) sits underneath all three: it is the
              cheapest check and removes whole bug classes before any test runs.
```

| Layer | Proportion | Execution Time | Environment Parity | Primary Focus | Tooling |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Unit** | ~70% | Milliseconds | Isolated / In-Memory | Pure domain logic, edge cases, algorithms | Vitest, Jest, Pytest, Go Test |
| **Integration** | ~20% | Seconds | High (Real containers) | Repositories, DB transactions, external APIs | Testcontainers, Supertest |
| **E2E** | ~10% | Minutes | Full production-like | Checkout flows, auth flows, critical user journeys | Playwright, Cypress |

### 2.1 Strategy Shapes: Pyramid vs Trophy vs Honeycomb

The three named shapes disagree less than they appear to; they mostly define "unit" and "integration" differently and target different kinds of systems. Pick by where the system's risk actually lives.

| Shape | Biggest layer | Fits when | Misfits when |
| :--- | :--- | :--- | :--- |
| **Pyramid** | Unit tests of isolated domain logic | The code has dense rules: pricing, scheduling, parsers, state machines, permission logic. Logic can be pulled into pure functions (**R-040**). | The code is mostly glue. Unit tests then assert that mocks were called, which proves nothing. |
| **Trophy** | Integration tests that render/exercise several real modules together, on top of a thick static-analysis base | UI applications and thin CRUD backends, where bugs live in wiring (props, routing, data fetching, form state) and a strong type system already removes many low-level errors. | Heavy algorithmic cores: integration-level tests cannot enumerate edge cases cheaply. |
| **Honeycomb** | Service-level integration tests: one service, real datastore, network-level stubs for its neighbours | Microservices where each service is small and the risk is at its boundaries (schemas, persistence, messaging). Pair with contract tests so neighbours are not stubbed on faith. | A monolith with deep domain logic; you would re-test the same rules through an expensive entry point. |

Decision procedure:

```
Does the component contain branching business rules worth > a handful of cases?
├── Yes ─► extract them to pure code and unit test them heavily (pyramid base)
└── No  ─► is it mostly wiring between framework, DB, and other services?
          ├── UI / BFF wiring        ─► trophy: component-integration tests + types
          ├── Small service boundary ─► honeycomb: service tests + contract tests
          └── Thin script / adapter  ─► one integration test per behaviour is enough
```

Most real repositories are mixed: a billing module is a pyramid, the admin UI is a trophy, the notification relay is a honeycomb. Apply the shape per module. When a module deviates from **R-084**'s default, write the reason next to the test configuration (for example in the package README or test config comment) so the deviation is a recorded decision rather than drift.

### 2.2 What to Test at Which Level

Rule of thumb: **test each behaviour at the lowest level that can observe the bug, and test it there once.** Duplicating the same assertion at three levels triples maintenance without adding detection.

| Concern | Lowest level that can catch it | Why not lower / why not higher |
| :--- | :--- | :--- |
| Calculation, validation, state transition, parsing | Unit | Pure; hundreds of cases cost milliseconds. |
| Edge cases and boundaries (empty, zero, max, unicode) | Unit (plus property tests, **R-099**) | Enumerating boundaries through HTTP or a browser is slow and hides which boundary failed. |
| SQL correctness, constraints, migrations, transaction isolation, locking | Integration with the real engine (**R-088**) | A stubbed repository cannot violate a `CHECK` constraint or deadlock. |
| ORM mapping, N+1 behaviour, query counts | Integration | Needs the real driver and query log. |
| HTTP routing, middleware order, authn/authz wiring, serialization | Integration (in-process HTTP against the real app object) | Unit tests of a handler skip the middleware that enforces auth. |
| Compatibility between two services or with a public API consumer | Contract test (**R-100**) | E2E can catch it but only by deploying both sides; contracts fail at PR time on one side. |
| Third-party API behaviour (payments, email) | Contract/recorded tests against the vendor sandbox, run on a schedule | The vendor can change without your commit; a PR-time test cannot detect that. |
| Concurrency and races | Integration with real concurrency (**R-093**); model checking for protocols | Mocks serialize everything. |
| A full user journey across UI, API, DB (login, checkout) | E2E (**R-102**) | Only layer where the deployed pieces meet. Keep to the journeys whose breakage is an incident. |
| Visual layout, accessibility tree | Component tests / E2E with targeted checks | No lower layer renders. |
| Latency, throughput, saturation | Load tests in a production-like environment | Functional tests do not generate concurrency. |
| Config, secrets, infra wiring, real traffic shape | Post-deploy smoke checks, canaries, synthetic probes (Section 10) | Cannot be reproduced before deploy. |

Signals that a test is at the wrong level:

- **Too high**: the failure message does not tell you which rule broke; the test needs minutes of setup to reach one `if` statement; several E2E tests differ only in an input value. Push the variations down to unit level and keep one E2E happy path.
- **Too low**: the test passes while the feature is visibly broken; the test body is mostly mock setup; renaming a private method fails the test. Move up one level and assert on observable output.

---

## 3. Test Double Taxonomy: When to Mock vs Real

| Test Double | Definition | Usage Guideline |
| :--- | :--- | :--- |
| **Dummy** | Passed around but never actually used (e.g. empty string parameter) | Fill required method arguments |
| **Stub** | Provides canned answers to calls made during test | Unit tests needing static mock data |
| **Spy** | Records information about how it was called (arguments, count) | Verifying side effects (e.g., logger called) |
| **Mock** | Pre-programmed with expectations which form a specification | Strict protocol verification |
| **Fake** | Working implementation with a shortcut (e.g., in-memory repository) | Fast local integration tests |

> [!WARNING]
> Never mock the database in integration tests using in-memory SQLite when the production database is PostgreSQL. Differences in JSONB operators, concurrency locking, and dialect syntax create silent production bugs. Always use real PostgreSQL instances via **Testcontainers**.

### 3.1 Choosing a Double

| Collaborator | Preferred double | Reasoning |
| :--- | :--- | :--- |
| Pure in-process domain object or helper | **None: use the real one** (**R-090**) | It is fast and deterministic already. Replacing it only removes coverage of the interaction. |
| Clock, random source, ID generator | Injected fake (fixed clock, seeded RNG, sequence) | These are the main sources of nondeterminism; a fake makes the test a function of its inputs. |
| Repository / storage port in a *unit* test | In-memory fake that implements the same port | State-based assertions ("the order is now stored as paid") survive refactoring; call-count assertions do not. |
| Database in an *integration* test | Real engine in a container (**R-088**) | The point of the test is the engine's behaviour. |
| Outbound HTTP to a third party | Network-level stub (MSW, WireMock, `httptest.Server`, `respx`) fed with recorded or contract-verified responses | Exercises your real HTTP client, serialization, timeouts and retry code. |
| Message broker | Real broker in a container for integration; in-memory fake of the publisher port for unit | Ordering, redelivery and ack semantics are the bugs. |
| Outbound side effect with no return value (email, audit event) | Spy or fake outbox, asserting on the recorded message | The call *is* the observable behaviour here, so verifying it is legitimate. |

### 3.2 When Mocking Harms

Mocks are specifications of *how* code talks to a collaborator. That is useful at a true system boundary and harmful almost everywhere else. Failure modes to recognise:

- **Tautological tests.** The test stubs `repo.find` to return X and asserts the service returned X. The only code exercised is the mocking library (**R-085**).
- **Encoded assumptions.** A mock returns what the author *believes* the dependency returns. If the belief is wrong (field renamed, error shape different, pagination added), the test stays green and production fails. Every mocked boundary needs a second test that checks the assumption against the real thing: a contract test, a recorded-response refresh, or a fake that passes the same suite as the real adapter (below).
- **Refactoring lock-in.** Asserting `toHaveBeenCalledTimes(1)` on an internal collaborator fails when the implementation batches or caches, although behaviour is unchanged. Tests that fail on behaviour-preserving refactors train people to edit tests until green.
- **Mocking what you do not own.** Mocking a vendor SDK's classes couples tests to the SDK's shape. Wrap the SDK in a small adapter you own, fake the adapter in unit tests, and test the adapter itself against the vendor sandbox.
- **Deep mock chains.** `a.b().c().d()` stubs indicate the code under test reaches through several objects; fix the design (pass in what is needed) rather than deepening the mock.

A fake stays honest when the fake and the real adapter run the **same contract suite**:

```typescript
import { describe, expect, it } from "vitest";

export interface AccountRepository {
  save(account: { id: string; balanceCents: number }): Promise<void>;
  findById(id: string): Promise<{ id: string; balanceCents: number } | null>;
}

// Shared behavioural contract. Called once with the in-memory fake (unit lane)
// and once with the PostgreSQL adapter (integration lane).
export function accountRepositoryContract(
  name: string,
  makeRepo: () => Promise<AccountRepository>,
): void {
  describe(`AccountRepository contract: ${name}`, () => {
    it("returns null for an unknown id", async () => {
      const repo = await makeRepo();
      expect(await repo.findById("acc_missing")).toBeNull();
    });

    it("overwrites on save with the same id", async () => {
      const repo = await makeRepo();
      await repo.save({ id: "acc_1", balanceCents: 100 });
      await repo.save({ id: "acc_1", balanceCents: 250 });
      expect(await repo.findById("acc_1")).toEqual({ id: "acc_1", balanceCents: 250 });
    });
  });
}
```

If the fake diverges from PostgreSQL behaviour, the integration lane fails on the same test name, which points directly at the lie.

---

## 4. Production Integration Test with Testcontainers (Node / TypeScript)

The image tag below is illustrative; pin the same major version production runs and verify the current stable tag (**R-281**).

```typescript
import { test, beforeAll, afterAll, expect } from "vitest";
import { PostgreSqlContainer, StartedPostgreSqlContainer } from "@testcontainers/postgresql";
import { Pool } from "pg";

let container: StartedPostgreSqlContainer;
let pool: Pool;

beforeAll(async () => {
  // Spins up an ephemeral, real Docker container on-the-fly
  container = await new PostgreSqlContainer("postgres:16-alpine").start();

  pool = new Pool({
    connectionString: container.getConnectionUri(),
  });

  // Apply real migrations
  await pool.query(`
    CREATE TABLE accounts (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      balance NUMERIC(10, 2) NOT NULL CHECK (balance >= 0)
    );
  `);
}, 30000);

afterAll(async () => {
  await pool?.end();
  await container?.stop();
});

test("enforces atomic balance transfer without race conditions", async () => {
  const { rows } = await pool.query(
    "INSERT INTO accounts (balance) VALUES (100.00) RETURNING id"
  );
  const accountId = rows[0].id;

  // Attempt to deduct balance concurrently
  const deduct = async (amount: number) => {
    const client = await pool.connect();
    try {
      await client.query("BEGIN");
      const res = await client.query(
        "SELECT balance FROM accounts WHERE id = $1 FOR UPDATE",
        [accountId]
      );
      const current = parseFloat(res.rows[0].balance);
      if (current >= amount) {
        await client.query(
          "UPDATE accounts SET balance = balance - $1 WHERE id = $2",
          [amount, accountId]
        );
        await client.query("COMMIT");
        return true;
      }
      await client.query("ROLLBACK");
      return false;
    } finally {
      client.release();
    }
  };

  const [res1, res2] = await Promise.all([deduct(70.00), deduct(70.00)]);

  // Exactly one must succeed, one must fail due to insufficient balance
  expect(res1 !== res2).toBe(true);

  const finalRes = await pool.query("SELECT balance FROM accounts WHERE id = $1", [accountId]);
  expect(parseFloat(finalRes.rows[0].balance)).toBe(30.00);
});
```

Notes on what makes this test worth its seconds:

- It asserts a property only the real engine can provide (`FOR UPDATE` row locking). Remove the lock clause and the test fails intermittently, then the `CHECK` constraint catches the overdraft; a mocked repository would pass both versions.
- In a real project, replace the inline `CREATE TABLE` with the production migration runner so migrations are exercised on every run.
- Container start is the dominant cost. Start one container per test file or per worker, and isolate tests inside it with a transaction rolled back per test or a schema/database per worker (**R-086**, **R-098**). Deeper patterns are in [`integration-contract.md`](integration-contract.md).

---

## 5. Determinism: Time, Randomness, Network, Ordering

A test is deterministic when its result is a function of the commit only. Every other input must be pinned or injected.

| Source | How it leaks in | Control |
| :--- | :--- | :--- |
| **Wall-clock time** | `Date.now()`, `datetime.now()`, `time.Now()` inside logic; tests that pass except at midnight, month end, DST change, or 29 February | Inject a clock port; in tests use a fixed instant. Runner-level fake timers (`vi.useFakeTimers`, `freezegun`/`time-machine`, Go `testing/synctest` where available) are the fallback for code you cannot change. Run CI with `TZ=UTC` *and* keep at least one test that uses a non-UTC zone for date-boundary logic. |
| **Elapsed time** | `sleep(500)` waiting for async work; timeouts tuned on a fast laptop | Never sleep for a fixed duration (**R-087**). Await the actual condition: a promise, a channel, a polling assertion with a deadline. Advance fake timers explicitly for debounce/retry logic. |
| **Randomness** | Unseeded RNG, UUIDs, shuffled fixtures | Inject the RNG/ID generator; seed it. Where random inputs are the point (property tests), make the runner print the seed and re-run with it. |
| **Network** | Real DNS, vendor sandboxes, package registries during tests | Unit lane: no sockets at all (**R-089**); enforce with a blocker (`pytest-socket`, MSW `onUnhandledRequest: "error"`, `nock.disableNetConnect()`). Integration lane: only containers on localhost. Vendor sandboxes: separate scheduled job. |
| **Ordering and shared state** | Module-level singletons, leftover DB rows, tests that pass only after another test ran | Randomise order so hidden coupling fails early (commands below). Give each test its own data (**R-098**). |
| **Concurrency** | Parallel workers sharing a port, file, or DB schema | Allocate port `0`, use per-test temp dirs, per-worker schema names derived from the worker id. |
| **Iteration order** | Asserting on the order of a hash map, a `SELECT` without `ORDER BY`, a directory listing | Sort before comparing, or assert set equality. Add `ORDER BY` in the query if order is part of the contract. |
| **Locale and environment** | Number/date formatting, collation, env vars from the developer shell | Set locale explicitly in the code under test; construct config from a literal in the test rather than reading the ambient environment. |

Order-randomisation and repetition switches (verify flags against the tool version in use):

```bash
# Go: shuffle test order, bypass the result cache, enable the race detector
go test ./... -shuffle=on -count=1 -race

# pytest: random order via the pytest-randomly plugin; re-run a failing order by seed
pytest
pytest --randomly-seed=123456

# Vitest: shuffle tests and files; the seed is printed and can be replayed
npx vitest run --sequence.shuffle --sequence.seed=123456

# Jest
npx jest --randomize --seed=123456
```

Controlling time in an async TypeScript test without sleeping:

```typescript
import { afterEach, beforeEach, expect, it, vi } from "vitest";

function createDebouncedSaver(save: (value: string) => Promise<void>, waitMs: number) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  return (value: string): void => {
    if (timer !== undefined) clearTimeout(timer);
    timer = setTimeout(() => void save(value), waitMs);
  };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2024-02-29T23:59:59Z")); // leap day, end of day: deliberate
});

afterEach(() => {
  vi.useRealTimers();
});

it("saves only the last value after the quiet period", async () => {
  const save = vi.fn(async (_value: string) => undefined);
  const debounced = createDebouncedSaver(save, 300);

  debounced("a");
  await vi.advanceTimersByTimeAsync(299);
  debounced("ab");
  await vi.advanceTimersByTimeAsync(300);

  expect(save).toHaveBeenCalledTimes(1);
  expect(save).toHaveBeenCalledWith("ab");
});
```

---

## 6. Flaky-Test Triage Protocol

A flaky test is one that both passes and fails on the same commit. Treat each one as a defect report whose cause is not yet known: the cause is in the test, the harness, or the product, and the third case is a real concurrency or timing bug that customers will also hit.

**Step 1: Record, do not retry-and-forget.** On first sighting, capture the test id, commit, seed, shard, runner image, and full output. If CI auto-retries, the retry must still report "passed on retry" as a tracked event; silent retries hide the trend.

**Step 2: Decide within one working day whether it blocks.** If the flake rate is high enough that most pipelines need a re-run, quarantine immediately (Step 5) so the mainline stays trustworthy. Otherwise leave it running while investigating; a quarantined test catches nothing.

**Step 3: Reproduce by repetition under stress.**

```bash
# Go: 500 runs, race detector, constrained CPU to widen timing windows
GOMAXPROCS=2 go test ./internal/ledger -run 'TestTransferConcurrent' -count=500 -race -failfast

# pytest with pytest-repeat; -x stops at first failure
pytest tests/test_ledger.py::test_transfer_concurrent --count=300 -x -p no:randomly

# Playwright: repeat one spec, single worker, keep the trace of the failing run
npx playwright test checkout.spec.ts --repeat-each=50 --workers=1 --trace=retain-on-failure

# Vitest: run the file alone, then with the rest of the suite and a fixed seed
npx vitest run src/ledger/transfer.test.ts
npx vitest run --sequence.shuffle --sequence.seed=123456
```

**Step 4: Classify using how it reproduces.**

| Observation | Likely cause | Fix |
| :--- | :--- | :--- |
| Fails alone, repeatedly, at a low rate | Race or unawaited async work in the test or product | Await the real completion signal; if the product races, that is a product bug: fix it and keep the test |
| Passes alone, fails only in the full suite or a specific order | Shared state / order dependence | Find the polluter by bisecting the test list with the failing seed; isolate state |
| Fails only under parallel workers | Shared port, file, schema, or rate-limited resource | Per-worker resources |
| Fails only in CI, never locally | Slower/smaller CPU, different TZ/locale, missing service readiness | Reproduce in the CI image with CPU limits; replace timeouts-as-synchronisation with readiness checks |
| Fails at certain times or dates | Clock dependence | Inject the clock |
| Fails when a remote host is slow | Real network in the test | Stub at the network layer; move the live check to a scheduled job |
| Assertion compares collections in order | Unordered iteration | Sort or compare as sets |

**Step 5: Quarantine with an owner and an expiry.** Quarantine means: the test still runs and reports, but does not gate merges. Each quarantined test carries an issue link, an owner, and a date. Past the date the choice is binary: fix it, or delete it and record what coverage was lost. A permanent quarantine list is a list of deleted tests that still cost CI minutes.

**Step 6: Fix the cause, then prove it.** Re-run the Step 3 loop with at least the repetition count that previously reproduced the failure several times over. "It passed three times" is not evidence for a failure that occurs once in fifty runs.

What not to do: raise a timeout without knowing what was slow; add a `sleep`; wrap the assertion in a retry; mark the test skipped with no issue. Each converts a visible signal into an invisible one (**R-011**).

---

## 7. Test Data Strategy: Builders, Factories, Fixtures

| Mechanism | What it is | Use for | Avoid when |
| :--- | :--- | :--- | :--- |
| **Inline literal** | Values written in the test | Small inputs where every value matters to the assertion | The object has many required fields irrelevant to the test |
| **Builder / factory function** | Function returning a valid object with defaults, accepting overrides | Default choice for domain objects and DB rows. The test states only the fields it cares about. | — |
| **Fixture (runner-managed setup)** | `beforeEach`, pytest fixtures, `t.Cleanup` resources | Lifecycle-bound resources: containers, connections, temp dirs, clocks | Hiding *data* the reader needs to understand the assertion |
| **Shared seed dataset** | SQL/JSON loaded once for all tests | Read-only reference data (countries, plans, permissions) | Mutable entities: tests begin to depend on each other's rows |
| **Sanitised production snapshot** | Masked copy of real data | Performance tests, migration rehearsal | Functional tests (slow, non-minimal) and anywhere masking is unverified |

Rules that keep data from becoming the flake source:

1. **Each test creates what it asserts on** and uses unique identifiers so parallel tests cannot collide (**R-098**).
2. **Defaults must be valid and boring.** A builder's default object passes all validation; a test for an invalid state overrides exactly one field, so the cause of the expected failure is visible in the test body.
3. **No assertions on defaults.** If the test asserts `status === "active"`, the test must set `status: "active"` itself. Otherwise changing a builder default breaks unrelated tests.
4. **Generated values are deterministic.** Use a counter or a seeded generator, not unseeded faker output, so a failure reproduces.
5. **Test credentials are obviously fake** and never valid in any real environment; fixtures never contain real customer data.

```typescript
interface Order {
  id: string;
  customerId: string;
  status: "pending" | "paid" | "cancelled";
  totalCents: number;
  createdAt: Date;
}

let orderSequence = 0;

export function buildOrder(overrides: Partial<Order> = {}): Order {
  orderSequence += 1;
  return {
    id: `ord_${orderSequence.toString().padStart(6, "0")}`,
    customerId: `cus_${orderSequence.toString().padStart(6, "0")}`,
    status: "pending",
    totalCents: 1_000,
    createdAt: new Date("2024-01-15T10:00:00Z"),
    ...overrides,
  };
}

// In a test, only the relevant facts appear:
// const order = buildOrder({ status: "paid", totalCents: 0 });
```

For database rows, layer a persistence helper on the builder (`await insertOrder(db, buildOrder({...}))`) instead of maintaining a second set of defaults in SQL.

---

## 8. Coverage and Mutation Testing: Signals, Not Targets

### 8.1 Coverage

Coverage answers one question reliably: **which code did no test execute?** It says nothing about whether executed code was *checked*. A test with no assertions produces the same coverage as a rigorous one.

| Use coverage for | Do not use coverage for |
| :--- | :--- |
| Finding untested modules, branches and error paths | Declaring a module "well tested" |
| A ratchet: the number must not fall in a PR (**R-094**) | A target people are rewarded for hitting |
| Diff coverage: are the *changed* lines exercised? | Comparing teams or codebases |
| Spotting dead code (never executed anywhere) | Justifying tests of trivial getters to move the number |

Practical settings: measure **branch** coverage, not only line coverage (an `if` without `else` is fully line-covered by one case); exclude generated code and migrations explicitly in config, not by annotation scattered through source; gate PRs on diff coverage so legacy gaps do not block unrelated work while new code cannot arrive untested. When a number becomes a target, the cheapest way to hit it is assertion-free tests, which is why the ratchet is paired with mutation testing below and with **R-085**.

### 8.2 Mutation Testing: Quality Beyond Line Coverage

High line coverage ($> 90\%$) often masks poor assertions where assertions are missing entirely. Employ **Stryker Mutator** (TypeScript) or **Mutmut** (Python) to inject intentional bugs ("mutants") into your code:
- If tests fail, the mutant is **killed** (good test suite).
- If tests pass despite the injected bug, the mutant **survived** (defective test suite).

Mutation runs are expensive (the suite runs once per mutant, minus optimisations), so scope them: critical modules only, incremental mode on PRs, full run on a schedule. Read survivors individually; some are equivalent mutants that no test can kill. Tooling, configuration and how to interpret the score are covered in [`property-mutation-fuzz-testing.md`](property-mutation-fuzz-testing.md).

---

## 9. CI Layering and Time Budgets

Order checks by cost and by how often they fail, so the common failure is reported first. The budgets below are starting points; the reasoning is that feedback slower than a short break causes the author to switch tasks, after which every failure costs a context switch as well as the fix.

| Lane | Trigger | Contents | Budget (starting point) | On failure |
| :--- | :--- | :--- | :--- | :--- |
| **L0 Local / pre-commit** | Save, commit | Format, lint, typecheck on changed files; related unit tests in watch mode | Seconds | Fix before commit |
| **L1 PR fast** | Every push | Full lint + typecheck, full unit suite, build | Under ~5 min wall clock; unit suite itself under 60 s per **R-095** | Blocks merge |
| **L2 PR integration** | Every push, in parallel with L1 | Integration tests with containers, contract tests, migration check | ~10–15 min | Blocks merge |
| **L3 Merge / pre-deploy** | Merge queue or main | E2E smoke of critical journeys (**R-102**), image scan | ~10–15 min | Blocks deploy; revert or fix forward |
| **L4 Post-deploy** | Each deploy | Smoke checks against the deployed environment, canary analysis | Minutes | Automated rollback (**R-158**) |
| **L5 Scheduled** | Nightly / weekly | Full E2E matrix, mutation testing, fuzzing, load and soak tests, vendor-sandbox contract checks | Hours | Opens an issue with owner; does not block unrelated PRs |

Keeping lanes inside budget:

- **Shard by measured duration, not by file count.** Arithmetic: a 24-minute serial integration suite split over 6 balanced shards runs in about 4 minutes plus per-shard setup (checkout, install, container pull). If setup is 2 minutes, the lane takes ~6 minutes and further shards mostly buy setup overhead; at that point cache dependencies and images instead.
- **Run only what the change can affect** on PRs when the build graph supports it (Nx/Turborepo/Bazel affected targets, `go test` package selection, `pytest --lf` locally), and always run everything on main so selection bugs are caught.
- **Fail fast across lanes, not within a lane.** Cancel superseded runs on new pushes; inside a test lane let the suite finish so the author sees all failures in one round trip.
- **Track the slowest tests.** `pytest --durations=20`, `go test -json` timing, Vitest's reporter output. A unit test that takes over ~100 ms is usually doing I/O and belongs in L2.
- **Budget regressions are defects.** Record lane duration over time; when a lane exceeds its budget, the fix (parallelise, move, delete duplicates) is scheduled like a failing test.

```yaml
name: ci
on:
  pull_request:
  push:
    branches: [main]

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true

jobs:
  fast:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version-file: .nvmrc
          cache: npm
      - run: npm ci
      - run: npm run lint
      - run: npm run typecheck
      - run: npx vitest run --project unit --coverage

  integration:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    strategy:
      fail-fast: false
      matrix:
        shard: [1, 2, 3, 4]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version-file: .nvmrc
          cache: npm
      - run: npm ci
      - run: npx vitest run --project integration --shard=${{ matrix.shard }}/4

  e2e-smoke:
    if: github.ref == 'refs/heads/main'
    needs: [fast, integration]
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version-file: .nvmrc
          cache: npm
      - run: npm ci
      - run: npx playwright install --with-deps chromium
      - run: npx playwright test --grep @smoke
```

Action versions are illustrative; pin by commit SHA in real pipelines. Pipeline hardening is covered in [`../../pipelines/github-actions.md`](../../pipelines/github-actions.md).

---

## 10. Testing in Production

Pre-production tests cannot reproduce real traffic mix, data volume, configuration, or third-party behaviour. Production verification is a deliberate top layer, not a replacement for the pyramid: it shortens *time to detect*, while the lower layers reduce *how often there is something to detect*.

| Technique | What it detects | Mechanism | Guard rails |
| :--- | :--- | :--- | :--- |
| **Post-deploy smoke check** | Broken config, missing secret, failed migration, wrong image | A handful of scripted requests against the new version right after rollout | Read-only or uses a dedicated test tenant; failure triggers rollback |
| **Canary release** | Regressions visible only under real traffic | Route a small share of traffic to the new version; compare error rate and latency percentiles against the baseline running concurrently | Compare canary to a *simultaneous* baseline, not to yesterday; define abort thresholds before the rollout; ensure the canary receives enough requests for the comparison to mean anything |
| **Synthetic monitoring** | Journey breakage between deploys (expired certificate, vendor outage, data-dependent bug) | A scheduled probe performs a real journey (login, search, checkout in test mode) from outside the network | Dedicated synthetic accounts flagged in data; excluded from analytics, billing and emails; alert only after consecutive failures from more than one location |
| **Feature flags / dark launch** | Behaviour of new code under production data without exposing users | Ship code disabled; enable for staff, then a percentage | Flag has an owner and removal date; both flag states are tested before release |
| **Shadow (mirrored) traffic** | Correctness and performance of a rewrite | Duplicate real requests to the new implementation, discard its responses, diff results offline | The shadow path must not perform side effects (payments, emails, writes to shared stores) |

Decision guide: every service gets post-deploy smoke checks and synthetic probes on its critical journeys; add canary analysis when traffic volume is large enough to compare cohorts within the rollout window; use shadow traffic for risky rewrites of read paths; use flags when exposure, not deployment, is the risk. Rollout mechanics are in [`../../pipelines/deployment-strategies.md`](../../pipelines/deployment-strategies.md) and flag lifecycle in [`../../workflows/feature-flags.md`](../../workflows/feature-flags.md).

Synthetic-data hygiene is a correctness requirement: test tenants must be identifiable by a field the data pipeline filters on, synthetic orders must use the payment provider's test mode, and probe credentials are scoped to the test tenant only and stored in the secret manager.

---

## 11. Security & Performance Considerations

| Dimension | Focus | Standard Protocol |
| :--- | :--- | :--- |
| **Test Secret Hygiene** | Credential Exposure | Never hardcode production API credentials in fixtures; use mocked keys |
| **Parallel Execution** | Pipeline Speed | Shard test suites across CI worker containers using Vitest/Playwright sharding |
| **Deterministic Isolation** | Flakiness | Ensure each test run utilizes isolated database schemas or transactions that roll back |
| **Fork PR Isolation** | Secret exfiltration through test code | Test jobs for untrusted forks run without repository secrets; lanes that need secrets run only after a maintainer approves |
| **Production Data in Tests** | Privacy | Functional tests use generated data. Snapshots used for performance work are masked, and the masking is itself tested |
| **Security Behaviour as Tests** | Regression of authz | Negative tests prove a user cannot read another tenant's object and that unauthenticated calls are rejected (**R-091**) |
| **Artifact Leakage** | Traces, screenshots, logs uploaded from CI | Scrub tokens from recorded HTTP fixtures and Playwright traces; set retention on CI artifacts |
| **Container Reuse** | Integration lane speed | One container per worker with per-test transactions; cache images in CI; avoid one container per test |

---

## 12. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Testing Implementation Details** | Asserting private class methods or state | Brittle tests that break on refactoring even when behavior is unchanged | Test public interface contracts and observable behavior |
| **In-Memory SQLite for Postgres** | Using SQLite in tests while running Postgres in prod | Misses dialect-specific query bugs, JSONB errors, and locking anomalies | Use real PostgreSQL containers via Testcontainers |
| **Excessive Mocking** | Mocking every collaborator in integration tests | Tests pass with 100% coverage, yet real system fails on deployment | Mock only external third-party network boundaries (e.g. Stripe, Twilio) |
| **Ice-Cream Cone** | Most checks are manual or browser-driven because logic is not separable from UI | Hour-long pipelines, frequent flakes, slow diagnosis | Extract logic; push input variations down to unit level; keep one E2E per journey |
| **Ratio Worship** | Treating 70/20/10 as a quota | Trivial unit tests written for glue code while boundary bugs ship | Choose the shape per module (Section 2.1); record deviations |
| **Coverage as Target** | Percentage tied to approval or reward | Assertion-free tests inflate the number | Ratchet + diff coverage + mutation checks on critical modules |
| **Retry Until Green** | CI auto-retry with no tracking | Real races are masked and reach customers | Record every retry; triage per Section 6 |
| **Permanent Quarantine** | Skipped tests with no owner or date | Coverage silently disappears | Owner + expiry; fix or delete |
| **Sleep-Based Synchronisation** | Fixed delays for async work | Slow suite that still flakes on a loaded runner | Await conditions; fake timers (**R-087**) |
| **Shared Mutable Fixtures** | One seed dataset mutated by many tests | Order-dependent failures that appear only in parallel runs | Per-test data via builders; unique ids |
| **Duplicated Assertions Across Levels** | Same rule checked in unit, API and E2E tests | One behaviour change requires three test edits | Test once at the lowest level that can observe it |

---

## 13. Verification Checklist & Production Audit

- [ ] Suite shape is chosen per module (pyramid/trophy/honeycomb) and any deviation from the 70/20/10 default is written down with its reason.
- [ ] Unit test suite executes locally in under 60 seconds (**R-095**); the tests related to a single change finish in a few seconds.
- [ ] Unit lane performs no network or disk I/O and a socket blocker enforces it.
- [ ] Database integration tests run against real PostgreSQL containers via Testcontainers.
- [ ] Mocks are strictly forbidden for database and external queue boundaries in integration tests.
- [ ] Every mocked external boundary has a contract test, recorded-response refresh, or shared contract suite that checks the mock's assumptions.
- [ ] Clock, randomness and ID generation are injected; no test contains a fixed-duration sleep.
- [ ] Test order is randomised in CI and the seed is printed on failure.
- [ ] Flaky tests are recorded on first sighting; quarantined tests have an owner, issue link and expiry date.
- [ ] Test data comes from builders/factories with deterministic, unique identifiers; no test asserts on a builder default.
- [ ] Coverage is a non-regressing ratchet with diff coverage on PRs; nobody is asked to hit a coverage target with assertion-free tests.
- [ ] Mutation testing runs on critical modules on a schedule; the score is ratcheted from the measured baseline and surviving mutants are reviewed, not just counted.
- [ ] E2E tests in Playwright are restricted to critical path smoke tests ($\le 20$ scenarios as a starting ceiling) on the merge path; the broader matrix runs on a schedule.
- [ ] CI lanes have written time budgets and lane duration is tracked.
- [ ] Each deploy runs post-deploy smoke checks; critical journeys have synthetic probes using flagged test tenants.

<!-- devskill:eof path=sections/testing-qa/test-pyramid.md read-check=d08945 -->
