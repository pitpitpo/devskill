# Field Manual: Working Skills for Coding Agents (`FIELD_MANUAL.md`)

> **Core tier: read in full, to the last line, before every task** ([`START_HERE.md`](START_HERE.md)).
> These are the skills experienced engineers use every day, written as procedures you
> can follow step by step. Each skill has: when to use it, the procedure, a worked
> example, the warning signs that you are doing it wrong, and how you know you are done.
> The rules they implement are in `START_HERE.md` Part II (`OC-nn`) and [`RULES.md`](RULES.md) (`R-nnn`).

## Contents

| # | Skill | Use it when |
|---|---|---|
| S1 | Turning a request into acceptance criteria | Every task, first |
| S2 | Reading an unfamiliar codebase fast | Before changing code you did not write |
| S3 | Planning a change | Anything beyond a one-line fix |
| S4 | Reproducing and debugging | Any defect, failure or surprise |
| S5 | Writing tests that catch real bugs | Every change |
| S6 | Hardening input boundaries | Any new or changed input |
| S7 | Changing data and schemas safely | Any migration or data fix |
| S8 | Concurrency, money and idempotency | Shared state, payments, webhooks, queues |
| S9 | Calling other systems | HTTP clients, SDKs, queues, LLM APIs |
| S10 | Writing secure code | Every change that touches input, auth, files or secrets |
| S11 | Performance work | Something is slow or will be at scale |
| S12 | Legacy code and refactoring | Code without tests, or structure that blocks the change |
| S13 | Dependencies and versions | Adding, upgrading or removing a package |
| S14 | Running it for real | Before saying a feature works |
| S15 | Reviewing code, including your own | Before every "done", and when asked to review |
| S16 | Threat-modeling a diff in ten minutes | Any change near a trust boundary |
| S17 | Git as a safety tool | Every task |
| S18 | Production incidents | Something is broken for users now |
| S19 | Managing your own context and helpers | Long tasks, big repos, subagents |
| S20 | Reporting and asking | Every progress update and final report |
| S21 | Setting up and repairing the environment | Before the first build or test run; when tools are missing |
| S22 | Building a whole app to completion | The request is an app, service or tool, not an edit |
| S23 | Contributing to someone else's project | Any pull request to a repository you do not own |
| S24 | Working while the user is away | Long autonomous runs |
| S25 | The completion loop: not stopping early | Every task, at every point you feel "finished" |
| S26 | Documentation that matches reality | Every change with a user-visible or operator-visible effect |

---

## S1. Turning a request into acceptance criteria

**When:** every task, before reading code in depth.

**Procedure**
1. Write the request in one sentence in your own words. If you cannot, you do not understand it yet.
2. List the **outcomes**: what someone can observe afterwards (an endpoint responds, a page shows, a job runs, a bug no longer reproduces).
3. For each outcome, write an **acceptance criterion** that a test or a command can check. Use the form *given / when / then*.
4. List **non-goals**: things that look related but are not asked for. This protects scope.
5. List **constraints**: compatibility, performance, security, deadlines, things that must not change.
6. List **unknowns**. For each one, decide whether it changes the work (ask) or not (choose a default and record it).
7. Count the criteria. Four or more: track them in a ledger (`scripts/req-ledger.py`, [`agents/zero-missed-requirements.md`](agents/zero-missed-requirements.md)).

**Worked example.** Request: "Users should be able to cancel their subscription."

| Item | Content |
|---|---|
| Outcomes | A signed-in user can cancel; billing stops at period end; they get a confirmation email |
| AC1 | Given an active subscription, when the owner calls `POST /subscriptions/{id}/cancel`, then the status becomes `canceling` and `cancel_at` equals the current period end |
| AC2 | Given a subscription owned by another user, when called, then 404 (not 403, to avoid confirming existence) |
| AC3 | Given an already canceling subscription, when called again, then 200 with no second email (idempotent) |
| AC4 | Given the payment provider times out, then the API returns 503 and the local status is unchanged |
| Non-goals | Refunds, immediate cancellation, admin cancellation UI |
| Unknown (asks) | Immediate stop or end of period? Changes billing: ask |
| Unknown (default) | Email template wording: reuse the existing transactional layout; record it |

**Warning signs:** criteria that say "works correctly" or "handles errors"; no failure-path criteria; you start coding before AC exist; a criterion you cannot imagine testing.

**Done when:** every outcome has at least one testable criterion, including at least one failure path, and every unknown is asked or defaulted in writing.

---

## S2. Reading an unfamiliar codebase fast

**When:** before changing code you have not worked in this session.

**Procedure**
1. **Orient (2 minutes):** read the README, the project's agent instructions (`AGENTS.md`, `CLAUDE.md`, `.cursor/rules`, `CONTRIBUTING.md`) and the manifest (`package.json`, `pyproject.toml`, `go.mod`, `Cargo.toml`). Note the language version, framework, test runner, lint and type-check commands.
2. **Find how it runs:** scripts in the manifest, `Makefile`, `justfile`, `docker-compose.yml`, CI workflow files. The CI file is the most reliable statement of how the project checks itself.
3. **Find the entry point for your change:** the route, command, job or component. Search for a user-visible string, a URL path or an error message, not a guessed function name.
   ```bash
   rg -n "subscriptions/\{?id\}?/cancel|/cancel" --type-add 'web:*.{ts,tsx,py,go}' -t web
   rg -n "class .*Subscription|def .*subscription" -g '!**/node_modules/**'
   ```
4. **Trace one request end to end:** entry → validation → business logic → data access → response. Write the chain down with file:line.
5. **Read the tests for that area.** They show intended behavior, fixtures and the test style you must match.
6. **Read the history:** `git log --oneline -15 -- <file>` and `git blame -L <start>,<end> <file>` on the lines you will change. Recent commits reveal active work and past bug fixes you must not undo.
7. **Find the conventions:** how errors are returned, how config is read, how logging works, how IDs and time are handled. Copy them.
8. **Run the existing tests once before changing anything** so you know the baseline (and which failures are pre-existing).

**Warning signs:** you are editing a file you have not read end to end; you invented a helper the codebase already has; your error format differs from its neighbors; you did not know the tests were already failing.

**Done when:** you can name the files you will change, the callers affected, the test file you will extend and the command that runs it, and you have a baseline test result.

---

## S3. Planning a change

**When:** more than one file, any data or security change, any public interface.

**Procedure**
1. Start from the acceptance criteria (S1) and the trace (S2).
2. Choose the approach. If there are two reasonable designs, write one line each on cost, risk and reversibility; pick one; record why ([`decisions.md`](decisions.md)).
3. List the steps so that **each step leaves the build green**. Order: types and schemas → data layer and migration → logic → interface → wiring → docs.
4. For each step, name the test that proves it.
5. Write the **blast radius**: who calls the changed code, what data it touches, what breaks if it is wrong.
6. Write the **rollback**: revert the commit? Need a down-migration? Feature flag?
7. Cross-check the plan against your reading notes: every applicable checklist item from the routed guides and every applicable `MISTAKES.md` entry is either covered by a step or marked N/A.

**Plan template**
```markdown
Goal: <one sentence>
Approach: <chosen design> (rejected: <alternative> because <reason>)
Steps:
1. <step> — test: <test name / command>
2. ...
Data: <migrations, backfills, none>
Interfaces: <new/changed endpoints, events, CLI flags; compatibility>
Blast radius: <callers, data, users>
Rollback: <how>
Risks / open questions: <list>
```

**Warning signs:** a step that cannot be tested alone; "refactor X" with no reason tied to the goal; no rollback for a data change; the plan does not mention failure paths.

**Done when:** the plan covers every criterion, every step has a test, and a reviewer could execute it without asking you anything.

---

## S4. Reproducing and debugging

**When:** a bug report, a failing test, a crash, or anything that surprises you.

**Procedure: the debugging loop**
1. **Reproduce first.** Get a command or test that shows the failure every time. No reproduction, no fix: you will not know whether you fixed it.
2. **Read the whole error.** Full stack trace, the first error (not the last), the exact input. Many bugs are explained by the line the trace points at.
3. **Shrink it.** Remove inputs, steps and code until removing anything else makes the bug disappear. The minimal case usually names the cause.
4. **Form one hypothesis** that explains *all* the symptoms. Write it down: "The handler reads `amount` as a string because the schema allows coercion."
5. **Design a test of the hypothesis** that would come out differently if it were wrong: a log line, a debugger breakpoint, an assertion, a changed input.
6. **Run it and believe the result.** If the hypothesis is wrong, discard it fully. Do not patch around evidence.
7. **Fix the cause, not the symptom.** Then convert the reproduction into a regression test that fails without the fix.
8. **Look for siblings.** The same mistake is often repeated: `rg` for the pattern across the codebase and report the other instances.

**Techniques by situation**

| Situation | Technique |
|---|---|
| It worked before | `git bisect start; git bisect bad; git bisect good <sha>; git bisect run <test-cmd>` |
| Works locally, fails in CI | Diff environments: versions, env vars, timezone, locale, file system case sensitivity, parallelism, missing services |
| Fails sometimes (flaky) | Run it 50–200 times (`pytest -x --count=100` with pytest-repeat, `go test -count=100 -race`); look for shared state, time, ordering, network, randomness without a seed |
| Wrong value somewhere in a pipeline | Binary-search the pipeline with assertions or logs at the midpoint |
| Performance bug | Measure, do not guess (S11) |
| Error swallowed | Search for broad `except`/`catch` and empty handlers on the path; temporarily log and re-raise |
| Heisenbug that vanishes under the debugger | Timing or concurrency: add structured logs with timestamps and thread/task IDs instead |

**Worked example.** Symptom: "Refunds sometimes exceed the charge." Reproduce: a test fires two refund requests of 60 for a 100 charge concurrently; both succeed. Hypothesis: the service reads `refunded_total`, checks it, then writes, so the two requests both read 0. Test of hypothesis: add a sleep between read and write in a test build; the failure becomes deterministic. Fix: one conditional update (`UPDATE charges SET refunded = refunded + :amt WHERE id = :id AND refunded + :amt <= amount`, check the row count). Regression test: the concurrent test now gets one 201 and one 409. Siblings: `rg "refunded_total\s*\+"` finds the same pattern in partial captures; reported.

**Warning signs:** changing code before you can reproduce; three fixes in a row that "should work"; a fix that adds a retry, sleep or `try/except` without explaining the cause; the bug "went away" and you do not know why.

**Done when:** a test reproduces the bug, fails without the fix, passes with it, and you can explain the cause in one sentence.

---

## S5. Writing tests that catch real bugs

**When:** every change.

**Procedure**
1. **Choose the level.** Pure logic: unit test. Anything with a database, queue, file system or HTTP contract: integration test against the real thing (a container or embedded engine). User-visible flows: a small number of end-to-end tests.
2. **Build the case table** for each input and each dependency before writing tests:

   | Dimension | Cases |
   |---|---|
   | Value | empty, zero, min, min−1, max, max+1, negative, huge, unicode, whitespace, null |
   | Type | wrong type (`"5"`, `5.0`, `true` for an int), array vs object, missing field, extra field |
   | Format | malformed JSON, invalid UTF-8, wrong content type, truncated body |
   | Identity | own object, other user's object, other tenant's object, nonexistent ID, malformed ID |
   | Time | expired, not yet valid, clock skew, DST boundary, leap day, end of month |
   | Order | duplicate, out of order, replay, concurrent pair |
   | Dependency | slow (timeout), down (connection refused), error response, malformed response |

3. **One behavior per test, named for the behavior**: `test_refund_above_remaining_amount_returns_409`, not `test_refund_2`.
4. **Arrange, act, assert.** Assert on observable results (status, body, stored rows, emitted events), not on private calls.
5. **Prove the test can fail.** Break the code (or invert the condition) and watch it go red. A test that never failed proves nothing.
6. **Concurrency tests** run the operation in parallel for real:
   ```python
   import asyncio, httpx

   async def test_concurrent_refunds_never_exceed_charge(client: httpx.AsyncClient, charge_id: str) -> None:
       results = await asyncio.gather(*[
           client.post(f"/charges/{charge_id}/refunds", json={"amount": 60}) for _ in range(5)
       ])
       assert sorted(r.status_code for r in results) == [201, 409, 409, 409, 409]
       charge = (await client.get(f"/charges/{charge_id}")).json()
       assert charge["refunded"] == 60
   ```
7. **Property-based tests** for parsers, serializers and math: round-trip (`decode(encode(x)) == x`), invariants (`0 <= refunded <= amount`), idempotence (`f(f(x)) == f(x)`). Use Hypothesis, fast-check, proptest or the language's equivalent.
8. **Keep tests deterministic**: fixed seeds, injected clocks, no real network, no order dependence. Freeze time instead of sleeping.

**Warning signs:** only happy-path tests; mocks that return what the code expects; assertions like `assert response is not None`; tests that pass with the feature deleted; `sleep` in tests; snapshot tests nobody reads.

**Done when:** each acceptance criterion and each row of the case table that applies has a test; each new test was seen failing; the suite is deterministic over repeated runs.

---

## S6. Hardening input boundaries

**When:** any new or changed input: HTTP, CLI, file, env, queue, webhook, LLM output.

**Procedure**
1. **Define the schema at the edge**, strict by default: no coercion, extra fields forbidden or ignored on purpose, every field typed and bounded.
2. **Bound everything**: numeric ranges from the business rule and storage type; string lengths; list lengths; body size at the server; upload size and type; pagination limits; nesting depth.
3. **Normalize deliberately**: trim, case-fold and Unicode-normalize only where the domain says so (emails, usernames), and do it once.
4. **Map every parse failure to a stable 4xx** with a machine-readable error (RFC 9457 `application/problem+json` is a good default). Never let a validation exception become a 500.
5. **Handle unknown variants**: unknown event types, enum values and versions get an explicit branch.
6. **Test with the case table** from S5.

**Example (Python, Pydantic v2)**
```python
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictInt

MAX_REFUND_MINOR = 10_000_000  # 100,000.00 in minor units; within BIGINT and the business cap

class RefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    amount: Annotated[StrictInt, Field(ge=1, le=MAX_REFUND_MINOR)]
    reason: Literal["duplicate", "fraudulent", "requested_by_customer"]
    note: Annotated[str, Field(max_length=500)] | None = None
```

**Example (TypeScript, Zod)**
```ts
import { z } from "zod";

export const RefundRequest = z.object({
  amount: z.number().int().min(1).max(10_000_000),
  reason: z.enum(["duplicate", "fraudulent", "requested_by_customer"]),
  note: z.string().max(500).optional(),
}).strict();

const parsed = RefundRequest.safeParse(body);
if (!parsed.success) return problem(422, "invalid-request", parsed.error.issues);
```

**Webhook boundary**
1. Read the **raw body bytes** before any JSON parsing.
2. If the signing secret is unset, reject (fail closed) and log a configuration error.
3. Verify the HMAC with a constant-time comparison; check the timestamp is within a tolerance (for example five minutes) to stop replays.
4. Parse into a schema with a discriminated union on the event type, plus an explicit "unknown type" branch that returns 2xx and logs.
5. Dedupe on the event ID **and** on the business object (one payment ID processed once).
6. Return quickly; do heavy work in a queue.

**Warning signs:** `int(request.json["amount"])`; validation inside business logic; `extra="allow"` by default; 500s in the logs with `ValidationError`; webhook handlers that parse JSON before verifying.

**Done when:** every input has a strict, bounded schema, every rejection path has a test returning a 4xx, and unknown variants are handled on purpose.

---

## S7. Changing data and schemas safely

**When:** migrations, backfills, data fixes, changing column meaning.

**Procedure: expand and contract**
1. **Expand:** add new structures in a backward-compatible way (new nullable column, new table, new index created concurrently). Old code keeps working.
2. **Dual-write / backfill:** new code writes both; a backfill job fills history in batches, resumable and idempotent.
3. **Switch reads** to the new structure, behind a flag when risky.
4. **Contract:** after a full deploy cycle and verification, remove the old structure in a separate migration.

**Rules for each migration**
- Runs on existing data. A `NOT NULL` column needs a default or a backfill first.
- Bounded locks: create indexes concurrently (PostgreSQL `CREATE INDEX CONCURRENTLY`), avoid table rewrites on large tables, set a `lock_timeout`.
- Batched backfills: `UPDATE ... WHERE id BETWEEN :a AND :b`, commit per batch, record progress, safe to rerun.
- A rollback path exists and is tested, or the migration is documented as forward-only with a reason.
- Tested against a copy or realistic fixture of production data shape, not only an empty database.

**Data fixes**
1. Write the `SELECT` that finds the affected rows first; count them; save the IDs.
2. Back up the affected rows (a table copy or an export).
3. Apply the fix in a transaction with a row-count check that aborts if the count differs.
4. Verify with the same `SELECT`, and keep the record of what changed.

**Warning signs:** a migration that has only been run on an empty test database; `ALTER TABLE` on a big table during peak hours; a backfill in one transaction; dropping a column in the same release that stops writing it.

**Done when:** the migration runs on realistic data, the app works at every intermediate step, and rollback is tested or explicitly declined with a reason.

---

## S8. Concurrency, money and idempotency

**When:** balances, inventory, counters, status machines, payments, webhooks, queues, anything retried.

**Procedure**
1. **Name the invariant** in one line: "refunded never exceeds amount", "stock never below zero", "an order is fulfilled at most once".
2. **Enforce it where the data lives**, in one atomic step:
   ```sql
   UPDATE accounts
      SET balance_minor = balance_minor - :amount
    WHERE id = :account_id AND balance_minor >= :amount;
   -- affected rows = 0 → insufficient funds (or missing account): return 409/404
   ```
   Back it with a database constraint (`CHECK (balance_minor >= 0)`) as a second line of defense.
3. **State machines move with compare-and-set**: `UPDATE orders SET status='shipped' WHERE id=:id AND status='paid'`.
4. **Idempotency keys** for client-retryable operations: store `(key, request_hash, response)` with a unique constraint; on repeat with the same hash, return the stored response; with a different hash, return 422.
5. **Consumers dedupe**: a processed-messages table keyed by message ID, inserted in the same transaction as the effect; plus a business-level guard (one shipment per order).
6. **Out-of-order events**: decide explicitly. A refund event before its payment event is parked and retried, or rejected and alerted; never silently dropped.
7. **Side effects after commit**: use the transactional outbox (write the event row in the same transaction; a relay publishes it). Do not call external systems inside a database transaction.
8. **Money**: integer minor units or a decimal type; currency stored with every amount; rounding rule written down (banker's or half-up) and applied in one place.

**Warning signs:** `balance = get_balance(); if balance >= x: set_balance(balance - x)`; floats for money; "we have a lock in the app" across multiple instances; external API calls inside a transaction; no unique constraint behind a dedupe check.

**Done when:** each invariant is enforced by an atomic statement or constraint and a concurrent test shows it holds; retries and duplicates are tested.

---

## S9. Calling other systems

**When:** HTTP APIs, SDKs, databases over the network, queues, LLM providers.

**Procedure**
1. **Timeouts on every call**: connect and read timeouts, plus an overall deadline. Defaults in many clients are infinite.
2. **Retries only for idempotent operations**, with a small maximum (for example three), exponential backoff and full jitter, and only on retryable errors (timeouts, 429, 502/503/504). Respect `Retry-After`.
3. **Validate responses** with a schema like any other input (S6). Providers change.
4. **Circuit-break or shed load** when a dependency is failing, so you do not pile up threads and connections.
5. **Decide the failure behavior** per call: fail the request (503), degrade (cached or partial data), or queue for later. Write it in the code where it happens.
6. **Pool and reuse clients**; do not create a client per request.
7. **Log the call** with dependency name, operation, duration, outcome and a correlation ID; never the secrets or full personal payloads.
8. **Test the failures** with a fake server or fault injection: timeout, connection refused, 500, malformed body, slow response.

**Example (Python, httpx)**
```python
import httpx, random, asyncio

RETRYABLE = {429, 502, 503, 504}

async def get_rate(client: httpx.AsyncClient, currency: str) -> Rate:
    for attempt in range(3):
        try:
            resp = await client.get(f"/rates/{currency}", timeout=httpx.Timeout(2.0, connect=1.0))
        except (httpx.TimeoutException, httpx.ConnectError):
            if attempt == 2:
                raise DependencyUnavailable("rates")
        else:
            if resp.status_code not in RETRYABLE:
                resp.raise_for_status()
                return Rate.model_validate(resp.json())
            if attempt == 2:
                raise DependencyUnavailable("rates")
        await asyncio.sleep(random.uniform(0, 0.2 * 2**attempt))
    raise AssertionError("unreachable")
```

**LLM calls specifically:** treat the output as untrusted input; validate structured output against a schema; set token and time limits; never execute model output as code, shell or SQL without a sandbox and allowlist; log prompts and outputs only with redaction ([`sections/ai-ml/llm-integration.md`](sections/ai-ml/llm-integration.md)).

**Warning signs:** `requests.get(url)` with no timeout; retrying POSTs without an idempotency key; `except Exception: return None`; trusting a provider's JSON shape.

**Done when:** every call has a timeout, a failure behavior and a test for its failure modes.

---

## S10. Writing secure code

**When:** any change touching input, auth, files, queries, secrets, rendering or tools. The full catalog is [`security.md`](security.md); this is the working procedure.

**Procedure: the eight questions for every change**
1. **Who can call this?** Authentication required? Which roles?
2. **Which objects can they touch?** Authorization per object and tenant, enforced in the query (`WHERE tenant_id = :tenant AND id = :id`).
3. **What do they control?** Every field they send, every header, every file name, every URL. Validate it (S6).
4. **Where does their input go?** SQL (parameterize), shell (avoid; else argument arrays, never strings), file paths (resolve and check under a base directory), HTML (framework escaping; no raw HTML sinks), URLs fetched by the server (allowlist hosts; block private ranges to prevent SSRF), templates, logs (strip control characters), LLM prompts (mark as data).
5. **What secrets are involved?** Loaded from env or a secret manager, never logged, never sent to the client, rotated if exposed.
6. **What can go wrong at scale?** Rate limits on login, password reset, signup, expensive endpoints; size limits everywhere.
7. **What is the failure mode?** Errors deny; error messages do not leak internals or existence of other users' objects.
8. **What does the audit trail show?** Security-relevant actions (login, permission changes, money movement, exports) are logged with actor, target and outcome.

**Common sinks and their fixes**

| Sink | Wrong | Right |
|---|---|---|
| SQL | `f"... WHERE email = '{email}'"` | `cursor.execute("... WHERE email = %s", (email,))` |
| Shell | `os.system(f"convert {name}")` | `subprocess.run(["convert", "--", path], check=True)` with a validated path |
| Path | `open(base + user_path)` | `p = (base / user_path).resolve(); p.relative_to(base.resolve())` |
| HTML | `el.innerHTML = comment` | `el.textContent = comment`, or a sanitizer for rich text |
| Redirect | `redirect(request.args["next"])` | Allow only relative paths or an allowlist of hosts |
| Fetch URL | `httpx.get(user_url)` | Allowlist schemes and hosts; resolve DNS and block private/link-local ranges |
| Deserialize | `pickle.loads(data)` / `yaml.load` | JSON with a schema / `yaml.safe_load` |
| Compare secrets | `token == expected` | `hmac.compare_digest(token, expected)` |
| Passwords | SHA-256 | Argon2id or bcrypt via a maintained library |

**Warning signs:** authorization only in the UI; IDs from the client used without an ownership check; secrets in `.env.example`; error responses with stack traces; "admin" checked by a client-sent flag.

**Done when:** all eight questions have answers in the code, and tests cover the other-user, other-tenant, unauthenticated and malicious-input cases.

---

## S11. Performance work

**When:** something is slow, or a change will run on large data or high traffic.

**Procedure**
1. **Define the target**: "p95 under 200 ms at 50 requests/second with 1 M rows", not "faster".
2. **Measure the baseline** on realistic data: a benchmark, a load test, or production metrics. Record the numbers.
3. **Profile before changing anything**: `py-spy`, `cProfile`, `pprof`, Chrome performance panel, `EXPLAIN (ANALYZE, BUFFERS)` for queries. Find where the time actually goes.
4. **Fix the biggest cost first.** The usual suspects, in order of frequency:
   - N+1 queries: load related data in one query (`JOIN`, `IN (...)`, `select_related`/`prefetch_related`, DataLoader).
   - Missing index: check the plan for sequential scans on large tables; index the filter and sort columns in the right order.
   - Unbounded result sets: paginate (keyset pagination for deep pages).
   - Work in loops that could be done once: hoist, batch, or cache.
   - Serialization of large payloads: select only needed fields.
   - Blocking calls on an event loop (OC-32).
5. **Measure again** with the same method. Keep the change only if it helps meaningfully.
6. **Guard it**: a test or benchmark that would catch a regression (for example, an assertion on query count for a list endpoint).
7. **Caching last**, with a named invalidation rule and a TTL. A cache without an invalidation plan is a correctness bug waiting.

**Warning signs:** optimizing without a profile; micro-optimizing code that runs once; adding a cache to hide an N+1; benchmarks on 10 rows.

**Done when:** before/after numbers on realistic data meet the target, and a guard prevents regression.

---

## S12. Legacy code and refactoring

**When:** changing code without tests, or code whose structure blocks the change.

**Procedure**
1. **Characterization tests first**: capture what the code does now (including odd behavior) with tests on its inputs and outputs. They protect behavior while you change structure.
2. **Find a seam**: a place where you can change behavior without editing much (a function parameter, an interface, a dependency you can inject).
3. **Refactor in tiny steps**, each behavior-preserving and committed separately: rename, extract function, move, inline. Run tests after every step.
4. **Separate refactor from behavior change**: one commit restructures (tests unchanged and passing), the next changes behavior (tests change with it).
5. **Strangle, do not rewrite**: route new behavior through a new path and move callers over gradually; delete the old path at the end.
6. **Stop when the change is easy.** Refactoring beyond what the task needs is scope creep (OC-13); note further ideas in the report.

**Warning signs:** "I rewrote the module"; refactor and feature in one diff; changing tests to match a refactor that was supposed to preserve behavior.

**Done when:** behavior is pinned by tests, the structural change is in its own commits, and the feature change is small on top of it.

---

## S13. Dependencies and versions

**When:** adding, upgrading or removing a package, image or action.

**Procedure**
1. **Do you need it?** Prefer the standard library or an existing dependency. A dependency is code you now maintain and trust.
2. **Check it**: maintained (recent releases, responsive issues), widely used, license compatible, no known vulnerabilities (`npm audit`, `pip-audit`, `osv-scanner`, `cargo audit`, `govulncheck`), exact name spelled correctly (typosquats exist).
3. **Look up the current stable version** from the registry or official docs at the time of the change (R-282). Never trust a version from memory.
4. **Add it with the project's package manager** so the lockfile updates; commit manifest and lockfile together.
5. **Read the changelog** for upgrades across a major version; search the codebase for every API that changed.
6. **Run the full check set**; upgrades break at runtime as often as at compile time.
7. **Ask first** if the project's instructions require approval for new dependencies.

**Warning signs:** a dependency for a ten-line function; editing the lockfile by hand; `latest` tags in production images; a major upgrade mixed into a feature PR.

**Done when:** manifest and lockfile changed together, the version was verified live, audits are clean or exceptions are reported, and checks pass.

---

## S14. Running it for real

**When:** before claiming a feature works, especially UI, CLI and integration work.

**Procedure**
1. **Start the real thing** the way a user would: the dev server, the CLI binary, the worker. Use the project's documented commands.
2. **Exercise the acceptance criteria by hand**, including at least one failure path (bad input, missing permission).
3. **For UI:** load the page in a browser, use the feature with keyboard and mouse, check the console and network tabs for errors, check a narrow (phone) width and dark mode if the app supports it ([`agents/browser-qa-dogfooding.md`](agents/browser-qa-dogfooding.md)). Without a browser tool, drive the page with a headless browser script (for example Playwright: load the page, perform the action, assert on visible text, capture console errors and a screenshot). If neither is possible, the UI criteria are NOT CHECKED; say so.
4. **For APIs:** call them with `curl` or `httpie` and check status, headers and body against the contract.
5. **For jobs and CLIs:** run with real-shaped input, check exit codes and output, run twice to confirm idempotence.
6. **Read the logs** produced by your run. Warnings you introduced count as defects.
7. **Stop what you started** (OC-56).

**Warning signs:** "tests pass, so it works" for a UI change; never having seen the page render; ignoring console errors because "they were there before" without checking.

**Done when:** you observed each criterion working in the running system and wrote down how.

---

## S15. Reviewing code, including your own

**When:** before every "done" (your own diff), and when asked to review a PR.

**Procedure: four passes over the diff**
1. **Intent pass:** does the diff do what the request asked, all of it, and nothing else? List any line you cannot justify.
2. **Correctness pass:** for each changed function, walk the edge cases from S5. Check error paths, null/empty handling, off-by-one, concurrency (S8), resource cleanup, and that callers still work.
3. **Safety pass:** the eight questions of S10 and the data rules of S7.
4. **Maintainability pass:** names say what things are; no duplication of an existing helper; tests are readable; no dead code, debug output or commented-out code.

**Commands**
```bash
git diff --stat <base>...HEAD          # scope at a glance
git diff <base>...HEAD                 # every line
rg -n "console\.log|print\(|debugger|TODO|FIXME|XXX" $(git diff --name-only <base>...HEAD)
```

**Writing review findings** (for others' code): each finding has the location, what is wrong, a concrete failure scenario (input → wrong outcome), severity, and a suggested fix. Separate blocking issues from suggestions. Do not report style nits the linter would catch. For high-stakes reviews use [`agents/multi-agent-pr-review.md`](agents/multi-agent-pr-review.md).

**Receiving review:** verify each point against the code before agreeing or disagreeing; fix or explain; never silently ignore.

**Warning signs:** reviewing only the files you remember changing; approving because tests pass; findings without a failure scenario.

**Done when:** every line of the diff is justified and every finding is fixed or explicitly reported.

---

## S16. Threat-modeling a diff in ten minutes

**When:** any change near authentication, authorization, payments, file handling, external input, tools or agents.

**Procedure**
1. **Draw the flow in one line**: `browser → API (auth) → service → DB / S3 / payment provider`.
2. **Mark the trust boundaries** where data crosses from less trusted to more trusted.
3. **At each boundary, ask STRIDE briefly**: can someone **S**poof an identity, **T**amper with data, **R**epudiate an action, read data they should not (**I**nformation disclosure), exhaust it (**D**enial of service), or gain privileges (**E**levation)?
4. **For each credible threat**, name the control in the code (or add it) and the test that proves it.
5. **For agentic features**, add: can untrusted content reach the model and cause a tool call? Which tools can it call? What is the worst action within those permissions? ([`agents/agent-sandboxing-secret-redaction.md`](agents/agent-sandboxing-secret-redaction.md)).

**Output (put it in the PR or report)**
```markdown
Flow: client → POST /uploads (session auth) → API → S3 presigned PUT → worker → image resize
Threats and controls:
- Oversized upload (DoS): size limit in presign policy + server check — test_upload_over_limit_rejected
- Malicious file type (XSS via SVG): content-type allowlist, re-encode images, serve from separate domain — test_svg_rejected
- Other user's object key (IDOR): key derived server-side from user ID — test_cannot_presign_other_users_key
```

**Done when:** every boundary in the change has its threats named, a control and a test, or an explicit accepted-risk note.

---

## S17. Git as a safety tool

**When:** every task.

**Practices**
- **Start clean**: `git status` and `git stash list` before editing; note others' uncommitted work and do not touch it.
- **Branch for the task** unless told otherwise; never commit directly to the default branch without permission.
- **Small commits**, each building and passing tests, with messages that say *why* (Conventional Commits if the project uses them).
- **Stage precisely**: `git add -p` or named paths; never `git add -A` without reviewing `git status`.
- **Inspect before committing**: `git diff --staged`.
- **Recover, do not destroy**: `git reflog` finds lost commits; prefer `git revert` over rewriting shared history; never force-push a shared branch without approval; use `--force-with-lease` when you must.
- **Bisect regressions** (S4).
- **Never commit** secrets, large binaries, generated files the project ignores, or local config.

**Done when:** history tells the story of the change in reviewable steps, and nothing outside the task is included.

---

## S18. Production incidents

**When:** users are affected now.

**Procedure**
1. **Stabilize first, diagnose second.** The fastest safe mitigation wins: roll back the last deploy, turn off the feature flag, scale up, fail over, block the abusive client. Root cause can wait an hour; users cannot.
2. **Communicate**: who is affected, what is known, what is being done, when the next update comes. Facts only.
3. **Collect evidence before it disappears**: logs, metrics, traces, error samples, the deploy and config change timeline.
4. **Change one thing at a time** and watch the metrics after each change. Write each action and time in an incident log.
5. **Ask before risky actions** in production (OC-05): data changes, restarts of stateful systems, anything irreversible.
6. **After recovery**: a blameless review with timeline, root cause, contributing factors, what detection missed, and concrete follow-ups with owners ([`workflows/incident-response.md`](workflows/incident-response.md), [`OBSERVABILITY.md`](OBSERVABILITY.md)).

**Warning signs:** debugging live in production while users wait and a rollback is available; several simultaneous changes; no written timeline.

**Done when:** users are no longer affected, the timeline is written, and follow-ups exist to prevent recurrence.

---

## S19. Managing your own context and helpers

**When:** long tasks, large repositories, many files, subagents.

**Practices**
- **Write things down outside your context**: a plan file, a requirements ledger, notes per guide read, a progress log. Assume your context will be compacted.
- **Keep raw output out of context**: redirect long logs to a file and read the relevant part (`cmd > /tmp/x.log 2>&1; tail -50 /tmp/x.log; rg -n "ERROR|FAIL" /tmp/x.log`).
- **Search before you read, then read fully**: use search to find the right files, then read those files completely; never decide from search snippets alone.
- **Delegate wide, shallow work**: broad searches, batch reading of many files, independent investigations. Brief the helper fully: goal, what you already know, files, exact output format, and what not to do.
- **Verify helpers' claims**: a subagent's report is a claim. Re-check anything you will act on, especially "no issues found".
- **Do not parallelize coupled edits**: two agents editing the same files conflict; split by file or by contract first ([`agents/parallel-agent-worktrees.md`](agents/parallel-agent-worktrees.md)).
- **Hand off cleanly**: before context runs out, write what is done, what is verified, what is next and how to recover ([`workflows/session-handoff.md`](workflows/session-handoff.md)).
- **Recite constraints at milestones**: re-read the acceptance criteria and negative constraints every few steps so they stay in recent context.

**Done when:** a fresh agent could pick up your work from your notes alone.

---

## S20. Reporting and asking

**When:** every progress update, question and final report.

**Final report template**
```markdown
**Outcome:** <done / partly done / blocked — one sentence on what is true now>

**What changed:** <files or areas, one line each, why>

**Evidence:**
- `pytest tests/refunds -q` → exit 0, 24 passed
- `mypy src` → exit 0
- Manual: POST /refunds with amount above charge → 409 (observed)

**Acceptance criteria:**
- AC1 CHECKED — test_refund_happy_path
- AC2 CHECKED — test_refund_other_user_404
- AC3 NOT CHECKED — provider sandbox unavailable; needs a run with credentials

**Not checked / risks:** <list with reasons>
**Found, not fixed:** <pre-existing issues with evidence>
**Reading receipt:** verify --tier task → OK (12/12)
**Next decision for you:** <the one thing the user needs to decide or do>
```

**Asking a question**
- State what you found that raises the question, the options, your recommendation and what each option changes.
- Ask all blocking questions together.
- Keep working on everything the answer does not affect.

**Warning signs:** reports that list activity instead of outcomes; "should work"; hiding a failing check at the bottom; numbers you did not observe.

**Done when:** the reader knows what is true, how you know it, what is not known, and what they need to decide, from the first screen.

---

## S21. Setting up and repairing the environment

**When:** before the first build or test run in a project, and whenever a command fails because something is missing.

**Procedure**
1. **Use the project's own setup, in this order of preference:** dev container (`.devcontainer/`), `docker compose` file for services, a documented setup script (`make setup`, `just bootstrap`, `script/bootstrap`), the README, CI's setup steps (the most reliable record of what is needed).
2. **Match versions** from `.nvmrc`, `.node-version`, `.python-version`, `.tool-versions`, `rust-toolchain.toml`, `go.mod`'s `go` line, `engines` in `package.json`. Use the version manager the project uses (`mise`, `asdf`, `nvm`, `pyenv`, `uv`, `rustup`).
3. **Install from the lockfile, frozen:** `npm ci`, `pnpm install --frozen-lockfile`, `yarn install --immutable`, `uv sync --frozen`, `poetry install --sync`, `pip install -r requirements.txt` with hashes when present, `cargo fetch --locked`, `go mod download`, `bundle install` with `--frozen` or `BUNDLE_FROZEN=true`.
4. **Start required services** (database, cache, queue) with the project's compose file or test containers, never by pointing at a shared or production instance.
5. **Configuration:** copy `.env.example` to `.env` with development values; never invent real secrets; leave a credential that only the user can provide as a named blocker (OC-60).
6. **When a step fails:** read the whole error, then check in order: wrong tool version, missing system library (install via the package manager the environment uses), network or registry access, platform difference (architecture, OS), stale cache (`rm -rf node_modules/.cache`, `cargo clean -p <crate>`). Fix the cause; do not skip the step.
7. **Record what you did** in your notes so the report (and the README, if it was wrong) can say it.
8. **If it truly cannot be set up** (no network, no permission to install, platform unsupported): say so, list the exact steps tried and their errors, mark every check that depends on it as NOT CHECKED, and continue with work that does not depend on it.

**Warning signs:** "tests could not be run" without the error; installing globally with `sudo`; upgrading the project's toolchain to make setup easier; editing the lockfile to get past an install error.

**Done when:** the project's own test, lint and build commands run (pass or fail on their merits), and you can state how you set it up.

---

## S22. Building a whole app to completion

**When:** the request is an application, service, CLI tool or set of features, not a single edit. The full procedure is [`workflows/app-delivery-to-completion.md`](workflows/app-delivery-to-completion.md); read it in full for these tasks. The core:

1. **Spec and ledger first**: features with acceptance criteria, plus the requirements every real app has (configuration, secrets, migrations, auth, validation, error and empty states, logging, accessibility, tests, README). Freeze them (`scripts/req-ledger.py`).
2. **Scaffold with quality tools from the first commit**: formatter, linter, types, tests, one command each for dev, test and build.
3. **Vertical slices**: each feature end to end (data → logic → API → UI), with tests, manual verification and a commit, before the next.
4. **Real everything**: real database, real auth, real validation from the first slice that needs them. Seed scripts for development data; no mock arrays in application paths.
5. **Keep going through blockers**: a blocked feature is recorded and asked about; the other features continue.
6. **Harden**: walk every screen and endpoint as a new user; close the real-app requirement gaps; security and performance pass; remove scaffold leftovers.
7. **Completion gate**: ledger gate, all checks, production build, journey test, and the **fresh-clone test** (clone into a temp directory, follow only the README, everything works).

**Warning signs:** a "foundation" with features to "add later"; UI wired to hardcoded data; auth postponed; the README never tested; one giant commit.

**Done when:** the completion gate of the workflow passes and the report lists every feature with its evidence.

---

## S23. Contributing to someone else's project

**When:** any pull request or patch to a repository you do not own. The full procedure is [`workflows/open-source-contribution.md`](workflows/open-source-contribution.md); read it in full for these tasks. The core:

1. **Read their rules completely**: `CONTRIBUTING.md`, PR template, code of conduct, `SECURITY.md`, agent instruction files, CI workflows. Write a contribution profile (commit style, sign-off, changelog mechanism, checks, AI policy).
2. **Respect the AI policy**: if the project bans AI-generated contributions, stop and tell the user; if it requires disclosure, disclose.
3. **Issue first** when the project asks or the change is not small; never duplicate an open PR; security bugs go through `SECURITY.md`, never a public issue.
4. **Branch from the latest upstream default branch**; reproduce the bug there first.
5. **Match their code, tests and docs**; add the changelog entry in their format; no new dependencies, reformatting or unrelated fixes.
6. **Run exactly what their CI runs**, locally, all green.
7. **Commits in their convention**; DCO sign-off or CLA only by the user, with the user's identity.
8. **PR description fills their template** with exact verification commands; the user approves before anything public happens.
9. **Stay with it**: watch CI and answer every review comment until it is merged or closed.

**Done when:** the workflow's pre-submit checklist is complete, the user approved, and the PR is being watched (or handed to the user with its link and state).

---

## S24. Working while the user is away

**When:** the user started a long task and is not watching, or said "don't ask, just do it".

**Procedure**
1. **Separate decisions into three kinds** at the start:
   - *Reversible and in scope* (naming, structure, library choice within the stack, UI details): decide, record in a decision log (`decisions` section of your notes or `.devskill/decisions.md`), continue.
   - *Needs the user* (OC-05 actions, credentials, scope or cost changes): prepare everything up to that point, add it to one batched question list, and continue with other work.
   - *Dangerous if wrong* (data deletion, security model, money flows): take the most conservative option that keeps work moving (feature flag off, dry-run mode, sandbox keys), and flag it.
2. **Leave a trail**: commit at each green milestone with clear messages; keep the handoff note current.
3. **Do not widen permissions or bypass guards** to avoid waiting (OC-06).
4. **When the user returns**, lead with: what is done and verified, the batched questions, and the decisions you made on their behalf (so they can reverse any).

**Warning signs:** stopping after the first question; making an irreversible choice silently; a decision log the user cannot find.

**Done when:** the work is either done (Part V) or stopped only on batched questions, with every autonomous decision recorded.

---

## S25. The completion loop: not stopping early

**When:** every task, every time you feel "finished".

**Procedure: before you write the final report**
1. **Re-read the original request** word by word. List every noun and verb that asks for something. Check each against what exists now.
2. **Re-read the acceptance criteria and the ledger.** Every item is CHECKED with evidence, or blocked with an allowed reason.
3. **Find the Part V §1 row** for this task type and check every line.
4. **Read your draft report's "next steps" and "limitations".** For each line, ask: could I do this now, within scope and permissions? If yes, go do it and remove the line.
5. **Scan your diff and output for unfinished-work tells:** `TODO`, `FIXME`, `not implemented`, `placeholder`, `mock`, `for now`, `simplified`, `left as an exercise`, `you can add`, `in a real app`, `would need to`. Each one is either removed by finishing the work or justified in the report.
6. **Run the done gate** (`scripts/done-gate.py run`) or the full check set by hand.
7. **Only then write the report.** If any step above failed, you are not finished: go back to work.

**Tells that you are stopping early**

| You are about to write | What it usually means | Do instead |
|---|---|---|
| "The core functionality is in place" | Some functionality is not | Finish it |
| "You can now extend this to…" | The request included that extension | Build it |
| "For brevity, I…" | Work was skipped | Do it; length is not a reason |
| "Tests should pass" | They were not run | Run them |
| "This is a simplified version" | The real version was asked for | Build the real version, or ask if the simplification was intended |
| "Due to the complexity…" | It is hard, not impossible | Break it down (S3) and continue |
| "In a production app you would…" | The user asked for a production app | Do what a production app does |

**Done when:** all seven steps pass. Then, and only then, report done.

---

## S26. Documentation that matches reality

**When:** any change that a user, operator or developer would notice: new feature, changed behavior, new configuration, new command, removed option, new dependency on a service.

**Procedure**
1. **Find the docs the change affects:** README, `docs/`, API reference (OpenAPI, docstrings, JSDoc, rustdoc), CLI `--help` text, configuration references, `.env.example`, examples, migration and upgrade guides, changelog.
2. **Update them in the same change**, in the project's format and voice.
3. **Make examples runnable**: every command and code sample you add or touch is run once as written.
4. **Changelog**: user-visible changes go in the project's changelog mechanism, written for users ("Invoices can now be deleted"), not as commit messages.
5. **Remove stale docs**: documentation of removed behavior is deleted, not left to mislead.
6. **Decision records**: a significant architectural choice gets an ADR when the project uses them ([`workflows/documentation-adr-standards.md`](workflows/documentation-adr-standards.md)).

**Warning signs:** a new environment variable missing from `.env.example`; a README command that fails; API docs describing the old response shape.

**Done when:** a reader who only has the docs would set up, configure and use the changed behavior correctly.

<!-- devskill:eof path=FIELD_MANUAL.md read-check=b606fd -->
