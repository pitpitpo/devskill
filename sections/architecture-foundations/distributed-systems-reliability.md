# 🌐 Distributed Systems, Storage Internals & Production Reliability (`distributed-systems-reliability.md`)

> **Standard Identifier**: `SEC-FOUNDATIONS-DISTRIBUTED-001`  
> **Status**: Active / Production Standard  
> **Canonical Sources**: Martin Kleppmann (*Designing Data-Intensive Applications*), Michael Nygard (*Release It!*, 2nd Ed.), Alex Petrov (*Database Internals*), Betsy Beyer et al. (*Site Reliability Engineering* and *The Site Reliability Workbook*, Google)  
> **Related Rules**: [`RULES.md`](../../RULES.md) (`R-050`–`R-052`, `R-054`, `R-103`, `R-110`, `R-112`, `R-116`, `R-186`, `R-193`, `R-241`–`R-243`)  
> **Attribution note**: concepts are paraphrased and credited to the book that develops them. Code is this library's illustration of the mechanism, sized to be read; production systems normally use a maintained resilience library with the same semantics. Numeric values are starting points to tune unless the arithmetic is shown.

---

## 1. Data Consistency & Distributed Invariants (*Designing Data-Intensive Applications* — Kleppmann)

A distributed system differs from a single machine in three ways Kleppmann treats at length: **partial failure** (some parts work while others do not, and you often cannot tell which), **unreliable networks** (a missing reply cannot distinguish a lost request, a slow callee, a crashed callee, or a lost response), and **unreliable clocks** (wall-clock time can jump; processes can pause for an arbitrary time at any line).

### 1.1 Mandatory Distributed System Realities
1. **Monotonic Clocks for Durations, Never Wall Clocks**: Measure elapsed time, timeouts, and lease durations with monotonic clocks (`performance.now()`, `time.monotonic()`, `Instant::now()`). Wall clocks (`Date.now()`, `time.time()`) can move backward or forward when synchronized and are for display timestamps only. Ordering events across machines by wall-clock timestamp silently drops writes when clocks disagree.
2. **Replication Lag Anomalies & Remedies**:
   - **Read-Your-Own-Writes**: After a user updates their profile or posts an order, route their immediate reads to the primary or wait for a replica to reach the write's log position so they never see their own write vanish.
   - **Monotonic Reads**: Pin a user's reads to one replica (or to a minimum log position) so time never appears to move backward across refreshes.
   - **Write Skew & Phantoms**: `READ COMMITTED` and snapshot isolation do NOT prevent write skew. Guard multi-row invariants with `SELECT ... FOR UPDATE`, `SERIALIZABLE` isolation, or materialized conflict rows with unique constraints (1.4).
3. **Fencing Tokens for Distributed Locks (`R-193`)**: A lease/lock (Redis `SET NX` with expiry, ZooKeeper, etcd) can expire during a GC pause or scheduling stall, so two writers can both believe they hold it. Every lock grant MUST issue a monotonically increasing **fencing token** that the storage layer checks (1.5).
4. **Transactional Outbox & Log-Based CDC (`R-241`)**: Never perform a dual-write across two independent systems (e.g., `INSERT INTO orders` followed by `kafka.publish(orderCreated)`). If the process crashes between the two calls, state diverges permanently. Write the domain row AND an `outbox_events` row in the **same local ACID transaction**, and relay events asynchronously via polling or change-data-capture, with idempotent consumers (1.6, 1.7).

```
   ❌ DUAL WRITE (Divergent State)             ✅ TRANSACTIONAL OUTBOX (Atomic)
   ┌───────────────────────────┐               ┌───────────────────────────────┐
   │ 1. DB COMMIT (succeeds)   │               │ BEGIN TRANSACTION             │
   │ 2. Process crashes / OOM  │               │   INSERT INTO orders ...      │
   │ 3. Broker publish LOST!   │               │   INSERT INTO outbox_events   │
   └───────────────────────────┘               │ COMMIT (atomic!)              │
                                               └───────────────┬───────────────┘
                                                               ▼
                                               CDC / Relay Worker ──► Broker (At-least-once)
                                                               ▼
                                               Idempotent Consumer (dedupe by event_id)
```

### 1.2 Consistency Models: What Each One Actually Promises

Two separate vocabularies are often confused. **Isolation levels** concern concurrent *transactions* on one database; **replication consistency** concerns what readers see across *replicas*.

| Isolation level | Prevents | Still allows | Notes |
|---|---|---|---|
| Read committed | Dirty reads, dirty writes | Non-repeatable reads, lost updates, write skew | Default in PostgreSQL |
| Snapshot isolation | The above + non-repeatable reads (each transaction reads a consistent snapshot) | Write skew, phantoms causing write skew | PostgreSQL names this `REPEATABLE READ`; naming differs between databases, so check what your engine's level actually implements |
| Serializable | All of the above; result is equivalent to some serial order | — | Implemented by actual serial execution, two-phase locking, or serializable snapshot isolation (optimistic: transactions may abort and must be retried) |

| Replication guarantee | Meaning | Typical cost |
|---|---|---|
| Linearizability | Behaves as if there is one copy and every operation is atomic; once a write completes, all later reads see it | Coordination on every operation; unavailable to clients cut off from a majority during a partition |
| Causal consistency | Operations that are causally related are seen in order; concurrent ones may be seen in any order | Tracking causality (version vectors or a total-order log) |
| Read-your-writes / monotonic reads | Per-session guarantees (1.1) | Session stickiness or log-position tracking |
| Eventual consistency | If writes stop, replicas converge — with no bound on when | Cheapest; application must tolerate stale and reordered reads |

Kleppmann's treatment of CAP is deliberately narrow: when a network partition occurs, a system must choose between linearizability and availability for the affected operations. It says nothing about latency or about systems that are neither. A more useful design question is **which specific invariants need linearizability** — uniqueness constraints, leader election, and "never oversell the last unit" do; a like counter or activity feed does not.

### 1.3 Quorum Arithmetic

For leaderless replication with `n` replicas, a write acknowledged by `w` nodes and a read that queries `r` nodes are guaranteed to overlap in at least one node when:

```text
w + r > n
```

| n | w | r | Overlap (w + r − n) | Writes survive losing | Reads survive losing |
|---:|---:|---:|---:|---:|---:|
| 3 | 2 | 2 | 1 | 1 node (n − w) | 1 node (n − r) |
| 5 | 3 | 3 | 1 | 2 nodes | 2 nodes |
| 3 | 3 | 1 | 1 | 0 nodes | 2 nodes |
| 3 | 1 | 1 | none (1 + 1 ≤ 3) | 2 nodes | 2 nodes — but reads may be stale |

For consensus-based systems (Raft, Paxos, ZAB) the quorum is a **majority**: `floor(n / 2) + 1`. Tolerating `f` crashed nodes therefore needs `n = 2f + 1`: three nodes tolerate one failure, five tolerate two. An even node count adds cost without adding tolerance (four nodes still tolerate only one), and two nodes tolerate none, which is worse than one for availability.

Caveats Kleppmann spells out — a satisfied quorum condition is not linearizability: concurrent writes still need a conflict rule (last-write-wins by timestamp discards data under clock skew); a write that succeeded on fewer than `w` nodes is not rolled back on the ones that accepted it; and "sloppy quorums" trade the overlap guarantee for availability.

### 1.4 Write Skew: The Invariant That Spans Rows

Kleppmann's example: at least one doctor must stay on call. Two doctors each check that two are on call, then each removes themselves. Under snapshot isolation both transactions see "2 on call", they update *different* rows, no write conflict is detected, and zero remain.

```sql
-- Broken under read committed and snapshot isolation: the check and the write race.
BEGIN;
SELECT count(*) FROM on_call WHERE shift_id = 42 AND active;   -- both transactions read 2
UPDATE on_call SET active = false WHERE shift_id = 42 AND doctor_id = 7;
COMMIT;

-- Fix A: lock the rows the decision depends on, so the second transaction waits and re-reads.
BEGIN;
SELECT doctor_id FROM on_call WHERE shift_id = 42 AND active FOR UPDATE;
UPDATE on_call SET active = false WHERE shift_id = 42 AND doctor_id = 7;   -- only if count was >= 2
COMMIT;

-- Fix B: run at SERIALIZABLE and retry the whole transaction on a serialization failure.
BEGIN ISOLATION LEVEL SERIALIZABLE;
SELECT count(*) FROM on_call WHERE shift_id = 42 AND active;
UPDATE on_call SET active = false WHERE shift_id = 42 AND doctor_id = 7;
COMMIT;
```

`FOR UPDATE` cannot lock rows that do not exist yet (booking a free slot, claiming a username). There, **materialize the conflict**: make the thing being claimed a row with a unique constraint, so the database rejects the second insert. Decision rule: single-row invariant → optimistic version column (`R-112`); invariant over existing rows → `FOR UPDATE` or serializable; invariant over the *absence* of rows → unique constraint or serializable.

### 1.5 Fencing Tokens

The lock service hands out a number that increases with every grant; the resource rejects any write carrying a token older than the newest it has seen. The stale holder's write then fails instead of corrupting state.

```sql
-- Client holding token 34 (granted after the holder of token 33 was presumed dead).
UPDATE report_state
SET    payload       = :payload,
       fencing_token = :token
WHERE  report_id     = :report_id
  AND  fencing_token < :token;
-- 0 rows updated: this client's lease was superseded. Stop work; do not retry with the same token.
```

A lock with a time-to-live (`R-116`) is an *efficiency* optimization (avoid duplicate work) unless the protected resource itself checks a token. If correctness depends on mutual exclusion, the check must live in the storage layer, because only the storage layer sees both writers.

### 1.6 Transactional Outbox in Practice

```sql
CREATE TABLE outbox_events (
    event_id     uuid PRIMARY KEY,
    aggregate_id text        NOT NULL,
    event_type   text        NOT NULL,
    payload      jsonb       NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz
);
CREATE INDEX outbox_unpublished ON outbox_events (created_at) WHERE published_at IS NULL;

BEGIN;
INSERT INTO orders (order_id, customer_id, total_cents) VALUES (:order_id, :customer_id, :total_cents);
INSERT INTO outbox_events (event_id, aggregate_id, event_type, payload)
VALUES (:event_id, :order_id, 'order.created', :payload);
COMMIT;
```

A polling relay claims a batch, publishes, then marks it. Publishing happens before the mark commits, so a crash between the two causes a re-publish — the relay is **at-least-once by construction**:

```python
import json
from collections.abc import Callable

import psycopg

BATCH_SIZE = 100  # starting point; tune against broker latency and row size

CLAIM_SQL = """
    SELECT event_id, event_type, payload
    FROM outbox_events
    WHERE published_at IS NULL
    ORDER BY created_at
    LIMIT %s
    FOR UPDATE SKIP LOCKED
"""


def relay_once(conn: psycopg.Connection, publish: Callable[[str, str, bytes], None]) -> int:
    """Publish one batch. `publish(event_type, key, body)` must raise on failure."""
    with conn.transaction():
        rows = conn.execute(CLAIM_SQL, (BATCH_SIZE,)).fetchall()
        for event_id, event_type, payload in rows:
            publish(event_type, str(event_id), json.dumps(payload).encode())
            conn.execute(
                "UPDATE outbox_events SET published_at = now() WHERE event_id = %s",
                (event_id,),
            )
    return len(rows)
```

`SKIP LOCKED` lets several relays run without blocking each other, at the price of cross-relay ordering; if per-aggregate order matters, run a single relay per partition or use log-based CDC, which preserves commit order. Delete or archive published rows on a schedule so the table reaches a steady state (Section 2).

### 1.7 Idempotency and "Exactly-Once"

| Delivery semantic | Mechanism | Failure behavior |
|---|---|---|
| At-most-once | Send, do not retry | Messages can be lost |
| At-least-once | Retry until acknowledged | Messages can be duplicated and reordered |
| Exactly-once *delivery* | Not achievable across a network in general: the sender cannot distinguish a lost request from a lost acknowledgement | — |
| Exactly-once *effect* ("effectively once") | At-least-once delivery + idempotent processing | Duplicates arrive but change nothing |

Kleppmann's framing is the practical one: aim for the *effect* of exactly-once by making operations idempotent or by deduplicating. Some operations are naturally idempotent (`SET status = 'paid'`, `DELETE WHERE id = ...`, upsert by key); others (`balance = balance + 10`, send email, charge card) need a deduplication record. The rule that makes it correct: **the dedup record and the business effect commit in the same transaction.**

```python
import psycopg

CONSUMER_NAME = "ledger-projector"


def apply_payment_captured(conn: psycopg.Connection, event_id: str, account_id: str, cents: int) -> bool:
    """Returns True if applied, False if this event was already processed."""
    with conn.transaction():
        claimed = conn.execute(
            """
            INSERT INTO processed_events (consumer, event_id)
            VALUES (%s, %s)
            ON CONFLICT (consumer, event_id) DO NOTHING
            """,
            (CONSUMER_NAME, event_id),
        ).rowcount
        if claimed == 0:
            return False
        conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents + %s WHERE account_id = %s",
            (cents, account_id),
        )
    return True
```

If the transaction rolls back, the claim rolls back with it and redelivery will retry cleanly. Checking "already processed?" with a `SELECT` and inserting afterwards is the common broken variant: two concurrent deliveries both pass the check.

For **HTTP APIs** (`R-110`) the same pattern uses a client-supplied idempotency key: store key + a hash of the request + the response in the transaction that performs the effect; on a repeat with the same key return the stored response; on the same key with a *different* request hash return a conflict error. For **effects outside your database** (card charge, email), pass your idempotency key to the provider if it supports one; otherwise record intent first, perform the call, record the result, and run a reconciliation job for intents with no recorded result — there is no way to make an external call atomic with a local commit.

---

## 2. Production Stability Patterns (*Release It!* 2nd Ed. — Michael Nygard)

Nygard's premise: every external call — database, cache, payment API, DNS, LLM gateway — is an **integration point**, and integration points are where failures enter and spread. Failures propagate as *cracks* through the coupling between layers; stability patterns are crack-stoppers. His most insidious failure is not the refused connection (which fails fast) but the **slow response**, which holds a thread, a connection, and memory in every caller.

### 2.1 Stability Anti-Patterns vs. Stability Patterns (`R-242`)

| Anti-Pattern (Crack Propagation) | Production Failure Mode | Stability Pattern |
| :--- | :--- | :--- |
| **Unbounded Waiting** (blocked threads) | A slow downstream ties up all worker threads/connections until the caller stops serving anything | **Timeouts** on connect, read, and total duration; deadlines propagated across hops (`R-050`) |
| **Retry Storms** | Clients retry in lockstep against a struggling service, multiplying load and preventing recovery | **Exponential Backoff + Full Jitter** (`R-051`) + **Retry Budget** |
| **Shared-Fate Pools** | A slow analytics endpoint exhausts the pool shared with checkout/auth | **Bulkheads** (separate pools, queues, and quotas per dependency or criticality tier) |
| **Unbounded Result Sets** | An unlimited query or unbounded in-memory queue exhausts memory under real data volume | **Bounded Queues, Keyset Pagination (`R-186`) & Load Shedding** |
| **Slow Failure** | Calling a known-dead dependency adds a full timeout to every user request | **Circuit Breaker** (`R-052`) + **Fail Fast** + **Graceful Fallback** (`R-054`) |
| **Unchecked Growth** (logs, disk, sessions) | Disk fills weeks after launch; tables grow until queries slow | **Steady State** (rotation, TTLs, archival, partition dropping — every accumulating resource has a mechanism that removes it) |
| **Dogpile / Self-Denial** | Cache expiry, cron alignment, or a marketing push sends synchronized load | Jittered TTLs and schedules, pre-warming, request coalescing |

### 2.2 Backpressure & Load Shedding
When ingress rate exceeds processing capacity ($\lambda > \mu$), an unbounded queue only converts overload into unbounded latency and then memory exhaustion — and the requests at the head of a long queue have usually been abandoned by their callers already. Enforce **bounded queues** at every ingress and worker boundary; when full, reject immediately with `503 Service Unavailable` / `429 Too Many Requests` and a `Retry-After` header so that accepted requests still complete within their SLO. Shed by priority where possible (health checks and checkout before reports), and do the rejection as early and cheaply as possible — before parsing, authentication lookups, or database work.

### 2.3 Timeouts and Deadline Propagation

Why a missing timeout takes down the caller: required concurrency is arrival rate times latency. At 200 requests/s and 50 ms per downstream call, about 10 calls are in flight. If the dependency slows to 5 s, 1,000 calls are in flight; a pool of 50 connections is exhausted in a quarter of a second and every other request queues behind it.

- **Derive the value**: set each timeout from the dependency's measured high-percentile latency plus margin, and never longer than the time the caller's own caller is still willing to wait.
- **Propagate a deadline, not a per-hop timeout**: three hops each with a 10 s timeout can spend 30 s on a request the user abandoned after 5.

```python
import time

import httpx


class DeadlineExceeded(Exception):
    pass


class Deadline:
    """Absolute time budget for one request, measured on the monotonic clock."""

    def __init__(self, budget_seconds: float) -> None:
        self._expires_at = time.monotonic() + budget_seconds

    def remaining(self) -> float:
        left = self._expires_at - time.monotonic()
        if left <= 0:
            raise DeadlineExceeded
        return left


CONNECT_TIMEOUT_SECONDS = 1.0   # starting point: connection setup inside one region is normally far faster
PER_CALL_CAP_SECONDS = 2.0      # starting point: set from the callee's measured p99 plus margin


def fetch_inventory(client: httpx.Client, sku: str, deadline: Deadline) -> dict[str, int]:
    budget = min(PER_CALL_CAP_SECONDS, deadline.remaining())
    response = client.get(
        f"/inventory/{sku}",
        timeout=httpx.Timeout(budget, connect=min(CONNECT_TIMEOUT_SECONDS, budget)),
        headers={"X-Request-Timeout-Ms": str(int(budget * 1000))},
    )
    response.raise_for_status()
    return response.json()
```

The header name is illustrative; gRPC carries deadlines natively. The callee should read the remaining budget and stop work when it is exhausted.

### 2.4 Retries: Backoff, Jitter, Budget

Retry only when all three hold: the failure is plausibly **transient** (timeout, connection reset, `503`, `429`), the operation is **idempotent** (naturally or by key, 1.7), and **time remains** in the deadline. Do not retry validation or authorization errors.

- **Backoff** spaces attempts out; **jitter** de-synchronizes clients that failed at the same instant. "Full jitter" picks uniformly from zero to the exponential ceiling.
- **Amplification**: retries multiply through layers. Three attempts at each of three layers is up to 3 × 3 × 3 = 27 calls at the bottom for one user request. Retry at **one** layer (usually the one closest to the failure), or use a budget.
- **Retry budget**: cap retries as a fraction of normal traffic so that, when everything is failing, the extra load stays bounded. The Google SRE book describes a per-client budget of this kind with 10% as its example ratio; treat that as a starting point.

```python
import random
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

BASE_DELAY_SECONDS = 0.1
MAX_DELAY_SECONDS = 5.0
MAX_ATTEMPTS = 3


class TransientError(Exception):
    """Raised by callers for failures that are safe and sensible to retry."""


class RetryBudget:
    """Token bucket: each first attempt earns `ratio` tokens; each retry spends one."""

    def __init__(self, ratio: float = 0.1, max_tokens: float = 10.0) -> None:
        self._ratio = ratio
        self._max = max_tokens
        self._tokens = max_tokens

    def record_request(self) -> None:
        self._tokens = min(self._max, self._tokens + self._ratio)

    def try_spend(self) -> bool:
        if self._tokens < 1.0:
            return False
        self._tokens -= 1.0
        return True


def call_with_retry(operation: Callable[[], T], budget: RetryBudget, remaining: Callable[[], float]) -> T:
    """`operation` must be idempotent. `remaining()` returns seconds left in the caller's deadline."""
    budget.record_request()
    for attempt in range(MAX_ATTEMPTS):
        try:
            return operation()
        except TransientError:
            is_last = attempt == MAX_ATTEMPTS - 1
            delay = random.uniform(0, min(MAX_DELAY_SECONDS, BASE_DELAY_SECONDS * 2**attempt))
            if is_last or delay >= remaining() or not budget.try_spend():
                raise
            time.sleep(delay)
    raise AssertionError("unreachable")
```

A shared `RetryBudget` needs a lock in threaded code; the arithmetic is the point here. When a server sends `Retry-After`, honor it instead of the computed delay.

### 2.5 Circuit Breaker

A breaker stops calling a dependency that is failing, so callers fail in microseconds instead of after a timeout, and the dependency gets room to recover.

```
            failures >= threshold                 reset timeout elapsed
  CLOSED ───────────────────────────► OPEN ───────────────────────────► HALF-OPEN
    ▲        (calls pass through)      (calls rejected immediately)       (one trial call)
    │                                    ▲                                    │
    └──────── trial succeeds ────────────┼────────── trial fails ─────────────┘
```

```python
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


class CircuitOpenError(Exception):
    pass


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, reset_timeout_seconds: float = 30.0) -> None:
        self._failure_threshold = failure_threshold      # starting points; tune per dependency
        self._reset_timeout = reset_timeout_seconds
        self._consecutive_failures = 0
        self._opened_at: float | None = None
        self._trial_in_flight = False

    def call(self, operation: Callable[[], T]) -> T:
        if self._opened_at is not None:
            if time.monotonic() - self._opened_at < self._reset_timeout or self._trial_in_flight:
                raise CircuitOpenError
            self._trial_in_flight = True                  # half-open: admit exactly one trial
        try:
            result = operation()
        except Exception:
            self._consecutive_failures += 1
            if self._opened_at is not None or self._consecutive_failures >= self._failure_threshold:
                self._opened_at = time.monotonic()        # open, or re-open after a failed trial
            self._trial_in_flight = False
            raise
        self._consecutive_failures = 0
        self._opened_at = None
        self._trial_in_flight = False
        return result
```

Design decisions that matter more than the class: count **timeouts and 5xx** as failures but not 4xx caused by the caller; keep **one breaker per dependency (or per host)**, never one global; prefer a failure *rate* over a rolling window for high-volume calls so a few errors among thousands do not trip it; emit a metric and log line on every state change; and decide the **fallback** at design time — cached value, default, degraded response, or an honest error. A breaker without a fallback decision merely converts slow errors into fast ones (still an improvement).

### 2.6 Bulkheads

Named for the watertight compartments of a ship's hull: partition capacity so one flooded compartment does not sink the vessel. Give each dependency its own concurrency limit, and reject when it is full instead of queueing indefinitely.

```python
import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


class BulkheadFullError(Exception):
    pass


class Bulkhead:
    """At most `max_concurrent` calls in flight; excess callers are rejected, not queued."""

    def __init__(self, max_concurrent: int) -> None:
        self._semaphore = asyncio.Semaphore(max_concurrent)

    async def run(self, operation: Callable[[], Awaitable[T]]) -> T:
        if self._semaphore.locked():
            raise BulkheadFullError
        async with self._semaphore:
            return await operation()


reports_bulkhead = Bulkhead(max_concurrent=5)     # slow, low priority: may use at most 5 slots
checkout_bulkhead = Bulkhead(max_concurrent=40)   # critical path keeps its own capacity
```

Size a bulkhead from the same arithmetic as 2.3 (expected rate × expected latency, plus headroom) and from what the *callee* can absorb. Other forms of the same pattern: separate database pools or roles for OLTP and reporting, separate worker queues per job class, per-tenant rate limits, and separate deployments for critical and non-critical endpoints.

### 2.7 How the Patterns Compose

Order from the outside in: **bulkhead → circuit breaker → retry → timeout → call**. The timeout bounds each attempt; retry handles transient failures within the deadline; the breaker sees the outcome of the whole retried operation and stops hopeless calls; the bulkhead bounds how much of the caller can be consumed in the meantime. Nygard also stresses testing these paths deliberately — with a harness that misbehaves at the network level (accepts connections and never answers, answers one byte per second, resets mid-response) — because a resilience path that has never executed is an assumption, not a control.

---

## 3. Storage Engine Trade-Offs (*Database Internals* — Alex Petrov)

Petrov presents the **RUM conjecture** (from Athanassoulis et al.): an access method can be optimized for at most two of **R**ead overhead, **U**pdate overhead, and **M**emory/space overhead, at the expense of the third. Storage engines are positions in that triangle.

| Engine Family | Representative Systems | Read Path | Write Path | Optimal Workload |
| :--- | :--- | :--- | :--- | :--- |
| **B-Tree (page-oriented, in-place update + WAL)** | PostgreSQL, MySQL InnoDB, SQLite | Few page reads from root to leaf; efficient range scans; predictable latency | Modify the page in place; random keys dirty pages across the whole tree and cause page splits (sequential keys such as time-ordered UUIDs or integers keep inserts on the right-most pages) | OLTP, transactional ledgers, relational queries with secondary indexes |
| **LSM-Tree (memtable + immutable sorted files + compaction)** | RocksDB, Cassandra, ScyllaDB; ClickHouse MergeTree is a related merge-based design | May consult the memtable and several files; Bloom filters skip files that cannot contain the key | Append to the WAL and an in-memory table; flush and merge sequentially in the background | High-ingest telemetry, time-series, write-heavy key-value stores |

| Amplification | Meaning | B-Tree tendency | LSM tendency |
|---|---|---|---|
| **Write** | Bytes written to storage per byte of user data | Whole page (plus WAL) per small change | Data rewritten at each compaction level |
| **Read** | Storage reads per query | Low and stable | Higher for point misses and ranges; depends on compaction state |
| **Space** | Bytes on disk per byte of live data | Partially filled pages, fragmentation | Obsolete versions awaiting compaction; lower with leveled, higher with size-tiered compaction |

- **Durability**: a write is not durable until its log record has been flushed to stable storage (`fsync` of the write-ahead log), and a commit should not be acknowledged before that. Engines batch concurrent commits into one flush (group commit) to make this affordable. Any setting that acknowledges before the flush trades a bounded window of committed-data loss for throughput; make that an explicit decision per workload.
- **Background work is part of the latency budget**: PostgreSQL's MVCC keeps old row versions in the table until `VACUUM` reclaims them, so update-heavy tables bloat if autovacuum cannot keep up or a long-running transaction holds back cleanup. LSM engines defer the cost to compaction, which competes with foreground I/O; a write rate that outruns compaction leads to stalls. Both need headroom and monitoring (dead-tuple counts and oldest transaction age; pending compaction bytes).
- **Decision rule**: default to a B-tree relational engine. Move a specific dataset to an LSM or columnar engine when measured write volume or scan-heavy analytics exceeds what the primary handles, and that dataset tolerates the weaker transactional features. See [`decisions.md`](../../decisions.md) Section 2 and [`postgresql-mastery.md`](../database/postgresql-mastery.md).

---

## 4. Reliability Engineering (*Site Reliability Engineering* & *The Site Reliability Workbook* — Google)

### 4.1 SLIs, SLOs & Error Budgets (`R-243`)
100% is the wrong reliability target for almost every system: users cannot perceive the difference beyond the reliability of their own network and device, and each additional "nine" costs more while slowing delivery. Define quantitative targets for every Tier-1 service:
- **SLI (Service Level Indicator)**: a measured ratio of good events to valid events (e.g., *proportion of valid HTTP requests answered without a 5xx within 300 ms*), measured as close to the user as practical.
- **SLO (Service Level Objective)**: a target for the SLI over a window (e.g., *99.9% over a rolling 28 days*).
- **Error budget**: `1 − SLO` — the amount of unreliability the service is allowed to spend on releases, experiments, and incidents.
- **Error Budget Policy**: agreed in advance with product owners.
  - **Budget remaining**: ship at normal velocity.
  - **Budget exhausted**: pause risky launches; direct engineering capacity to reliability work until the budget recovers.
- **Burn-Rate Alerts**: page on the *rate of budget consumption* rather than on raw resource metrics such as CPU (see [`OBSERVABILITY.md`](../../OBSERVABILITY.md)).

### 4.2 Error-Budget Arithmetic (Worked Example)

**Time-based budget** = window × (1 − SLO):

| SLO | Budget per 30 days (43,200 min) | Budget per 28 days (40,320 min) |
|---:|---:|---:|
| 99% | 432 min (7.2 h) | 403.2 min |
| 99.9% | 43.2 min | 40.32 min |
| 99.95% | 21.6 min | 20.16 min |
| 99.99% | 4.32 min | 4.03 min |

At 99.99% a single incident that takes longer than about four minutes to detect and mitigate spends the month's budget, which is why that target implies automated detection and rollback rather than a human response.

**Request-based budget.** A checkout API serves 2,000,000 requests per day, with a 99.9% SLO over 30 days:

```text
valid requests in window = 2,000,000 x 30          = 60,000,000
error budget             = 60,000,000 x (1 - 0.999) = 60,000 failed requests

Incident: 20 minutes at a 30% error rate, traffic assumed uniform
requests during incident = 2,000,000 / 1,440 x 20   = about 27,778
failed requests          = 27,778 x 0.30            = about 8,333
budget consumed          = 8,333 / 60,000           = about 13.9%
```

**Burn rate** is how fast the budget is being spent relative to exactly exhausting it at the end of the window:

```text
burn rate           = observed error rate / (1 - SLO)
time to exhaustion  = window / burn rate

Incident above: 0.30 / 0.001 = 300   ->  720 h / 300 = 2.4 hours to spend the entire 30-day budget
```

The *Site Reliability Workbook* recommends multi-window, multi-burn-rate alerts. Its example thresholds for a 30-day window (budget consumed = burn rate × alert window / total window):

| Budget consumed | Long window | Burn rate | Check | Action |
|---:|---:|---:|---|---|
| 2% | 1 hour | 14.4 | 14.4 × 1 h / 720 h = 2% | Page |
| 5% | 6 hours | 6 | 6 × 6 / 720 = 5% | Page |
| 10% | 3 days | 1 | 1 × 72 / 720 = 10% | Ticket |

Each alert also requires a **short window** (the Workbook uses one twelfth of the long window, e.g. 5 minutes alongside 1 hour) to be over the same threshold, so the alert stops firing soon after the problem stops.

```yaml
groups:
  - name: checkout-slo-burn
    rules:
      - alert: CheckoutErrorBudgetFastBurn
        expr: |
          (
            sum(rate(http_requests_total{job="checkout", code=~"5.."}[1h]))
              / sum(rate(http_requests_total{job="checkout"}[1h])) > (14.4 * 0.001)
          )
          and
          (
            sum(rate(http_requests_total{job="checkout", code=~"5.."}[5m]))
              / sum(rate(http_requests_total{job="checkout"}[5m])) > (14.4 * 0.001)
          )
        labels:
          severity: page
        annotations:
          summary: "Checkout is burning its 30-day error budget at more than 14.4x"
```

**Dependencies bound your SLO.** If a request needs three dependencies that each meet 99.9% and fail independently, the best achievable availability is `0.999 × 0.999 × 0.999 ≈ 0.997` — roughly 130 minutes of budget per 30 days instead of 43. To promise more than your dependencies, remove them from the critical path (cache, fallback, async) or add redundancy: two independent replicas at 99.9% give `1 − 0.001² = 99.9999%` in theory, though real failures are correlated (shared region, shared deploy, shared configuration), so treat that as an upper bound.

### 4.3 Eliminating Toil & Blameless Postmortems
- **Toil**: the SRE book's definition is work that is manual, repetitive, automatable, tactical, without enduring value, and that scales linearly as the service grows. Google's stated goal is to keep toil below 50% of each SRE's time, leaving the rest for engineering work that reduces future toil.
- **Blameless Postmortems**: assume people acted reasonably given the information they had. Treat human error as a **symptom of missing guardrails** (missing canary check, missing confirmation gate, ambiguous CLI flag) and fix the system. A postmortem is complete when its action items have owners and at least one makes the same failure harder to repeat. Process detail: [`incident-response.md`](../../workflows/incident-response.md).

---

## 5. Decision Heuristics & Failure Modes

| Question | Heuristic |
|---|---|
| Does this invariant need strong consistency? | Yes if violating it briefly loses money, breaks uniqueness, or cannot be compensated. Otherwise prefer asynchronous propagation and say how stale it may be. |
| Lock, version column, or serializable? | One row → version column. Several existing rows → `FOR UPDATE` in a consistent order. Absence of rows → unique constraint. Complex predicates → serializable with retry. |
| Should this call be retried? | Only if transient + idempotent + deadline remains, and only at one layer. |
| What should the timeout be? | Measured high percentile of the callee plus margin, capped by the caller's remaining deadline. Not a round number chosen by habit. |
| Breaker or just timeouts? | Add a breaker when the dependency can be down for longer than a timeout and callers have a useful fallback or would otherwise pile up. |
| Is a distributed lock needed? | Usually a database constraint or a queue with a single consumer per key is simpler and correct. If a lock is used for correctness, it needs fencing. |
| What SLO to set? | Start from what users currently experience and what dependencies allow; tighten only when the budget is consistently unspent and users would notice. |

| Failure mode | Mechanism | Prevention |
|---|---|---|
| Retrying a non-idempotent write | Timeout hid a success; the retry applies it twice | Idempotency key committed with the effect (1.7) |
| Dedup check outside the transaction | Two deliveries pass the check concurrently | Unique constraint + same-transaction insert |
| Outbox table grows forever | No steady-state mechanism | Scheduled deletion/partition drop of published rows |
| Breaker shared across dependencies | One bad host opens the circuit for healthy ones | One breaker per dependency or host |
| Timeout longer than the caller's | Work continues for a caller that already gave up | Deadline propagation (2.3) |
| Health check depends on a downstream | A dependency outage marks every instance unhealthy and the orchestrator restarts the fleet | Liveness checks only the process; readiness reflects only what this instance needs to serve |
| Reading from a replica right after a write | Replication lag returns the old value | Read-your-writes routing (1.1) |
| Wall-clock ordering | Clock skew makes a later write look earlier and it is discarded | Logical versions or database-assigned sequence |
| Alerting on causes (CPU, memory) | Pages without user impact; misses real impact | Burn-rate alerts on SLIs (4.2) |
| Unbounded queue as "buffer" | Latency grows until memory is exhausted | Bounded queue + shedding (2.2) |

---

## 6. Verification Checklist

- [ ] No dual-writes across DB + message broker without Transactional Outbox / CDC (`R-241`).
- [ ] Every consumer and every retried mutation is idempotent; dedup records commit with the effect (`R-110`).
- [ ] Multi-row invariants are protected by locks, serializable isolation, or unique constraints — not by a read-then-write under snapshot isolation (`R-103`, `R-112`).
- [ ] Every external integration point enforces explicit timeouts, jittered retries with a budget, circuit breakers, and isolated bulkheads (`R-242`).
- [ ] Retries happen at one layer only and respect the caller's deadline.
- [ ] Bounded queues and explicit load-shedding (`429`/`503`) protect ingress against overload cascades.
- [ ] Distributed locks issue monotonically increasing fencing tokens checked at the storage boundary (`R-193`).
- [ ] Every accumulating resource (logs, outbox, sessions, dedup tables) has a retention mechanism.
- [ ] Tier-1 services define measurable SLIs, SLOs, error budgets, and burn-rate alerting (`R-243`).
- [ ] Durations and timeouts use monotonic clocks exclusively (never wall-clock subtraction).

<!-- devskill:eof path=sections/architecture-foundations/distributed-systems-reliability.md read-check=42d33d -->
