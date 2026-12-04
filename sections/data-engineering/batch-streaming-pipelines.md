# 🌊 Batch, Micro-Batch & Streaming Data Pipelines (`batch-streaming-pipelines.md`)

> **Capability Focus**: Latency-class selection, ELT vs ETL, orchestrated idempotent/backfillable tasks, CDC and transactional outbox, Kafka-compatible log semantics, event-time processing, idempotent sinks, data quality contracts, lineage, PII handling  
> **Version Policy**: Evergreen standard — orchestrator, client-library and broker APIs shift between majors; inspect the project's manifests first and verify current stable releases dynamically (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting Data Platform Engineering  
> **Applicability**: Data Engineers, Backend Engineers emitting events, Platform Teams  
> **Governing Rules**: **R-077**, **R-100**, **R-103**, **R-110**, **R-115**, **R-144**, **R-184**  
> **Prerequisites**: Transactions and upserts (`../database/postgresql-mastery.md`), job queues (`../backend/background-jobs-queues.md`), delivery guarantees (`../architecture-foundations/distributed-systems-reliability.md`)  

---

## 1. Title, Metadata & Scope

Data pipelines fail differently from request/response services: they usually fail **silently and late**. The job exits zero, the dashboard renders, and the number is wrong. The recurring defects:

1. **Non-idempotent loads**: a retried or backfilled task appends the same day twice, and revenue doubles.
2. **Wall-clock coupling**: a task computes "yesterday" from `now()`, so a re-run three days later processes the wrong day.
3. **Dual writes**: a service writes to its database and then publishes an event; a crash between the two loses or invents an event.
4. **Ordering assumptions**: consumers assume global ordering from a partitioned log that only orders within a partition.
5. **Processing-time aggregation**: events are bucketed by arrival time, so a mobile client that was offline shifts yesterday's activity into today.
6. **Unchecked schema drift**: a producer renames a field and every downstream table fills with nulls without an error.
7. **PII sprawl**: raw payloads containing emails and tokens are copied into five layers and three tools before anyone classifies them.

This document covers how to choose a latency class, how to structure orchestrated batch work, how to get changes out of an operational database safely, the log-broker semantics that actually affect correctness, and how to verify data on the way through. Warehouse modeling of the landed data is in [`analytics-warehouse-modeling.md`](analytics-warehouse-modeling.md).

---

## 2. Core Philosophy & Golden Rules

> **"Assume every message arrives twice, late and out of order, and every task runs again. A pipeline is correct when none of that changes the result."**

1. **Pick the slowest latency class the consumer can tolerate.** Each step toward real time adds state management, late-data policy and on-call burden. Ask what decision is made with the data and how often that decision is made.
2. **A task is a function of its partition.** Inputs are selected by an explicit interval parameter passed by the orchestrator; output for that interval is replaced atomically. Never derive the interval from the wall clock.
3. **Land raw, transform later (ELT) unless a constraint forbids it.** Immutable raw data makes every downstream bug recoverable by replay. Transform before load only when data must not land (PII, residency) or the destination cannot compute.
4. **Never dual-write.** State change and event publication share one transaction (outbox) or the event is derived from the commit log (CDC).
5. **Exactly-once is an effect, not a delivery mode.** Brokers give at-least-once in practice; the sink makes repeats harmless through keys, upserts or transactional offset storage.
6. **Time has two meanings.** Event time is when it happened; processing time is when you saw it. Business aggregates use event time and declare how long they wait for stragglers.
7. **Schemas and quality checks are gates, not reports.** A failing contract stops promotion of the bad partition; it does not email someone after the dashboard is already wrong.
8. **Classify PII at the first hop.** Drop, hash or tokenize before fan-out; every copy made before classification is a copy you must later find and delete.

---

## 3. Architecture & Pipeline Topology

```
 OPERATIONAL SIDE                    TRANSPORT                         ANALYTICAL SIDE
┌──────────────────┐   outbox / WAL   ┌────────────────────┐  consume  ┌───────────────────────┐
│ Service + OLTP DB│ ───────────────▶ │ CDC connector      │ ────────▶ │ Stream processor /    │
│  (single commit) │                  │ (log-based)        │           │ consumer w/ idempotent│
└──────────────────┘                  └─────────┬──────────┘           │ sink                  │
┌──────────────────┐   produce(key)             ▼                      └──────────┬────────────┘
│ Event producers  │ ───────────────▶ ┌────────────────────┐                      │
│ (apps, devices)  │                  │ Partitioned log    │──▶ DLQ topic         ▼
└──────────────────┘                  │ + schema registry  │           ┌───────────────────────┐
┌──────────────────┐   extract        └────────────────────┘           │ Raw / bronze (immut.) │
│ SaaS APIs, files │ ───────────────▶ ┌────────────────────┐   load    │  partitioned by date  │
└──────────────────┘                  │ Orchestrator (DAG, │ ────────▶ └──────────┬────────────┘
                                      │ partitions, retry) │                      ▼ quality gate
                                      └────────────────────┘           ┌───────────────────────┐
                                                                       │ Staged → marts        │
                                       lineage + run metadata ◀─────── │ (see modeling doc)    │
                                                                       └───────────────────────┘
```

### 3.1 Latency Class Decision Table

| Question | Batch (hourly/daily) | Micro-batch (1–15 min) | Streaming (seconds or less) |
|---|---|---|---|
| Who consumes it? | Reports, finance close, ML training | Operational dashboards, near-real-time sync | Fraud checks, alerting, user-facing features |
| Is a decision made faster than the batch interval? | No | Sometimes | Yes, automatically |
| Correction model | Re-run the partition | Re-run recent windows | Emit retractions/updates; replay from log |
| State to manage | None between runs | Checkpoint/high-water mark | Keyed state, watermarks, checkpoints |
| Late data | Absorbed by re-running or lookback window | Lookback window | Explicit allowed-lateness policy |
| Operational cost | Lowest; failures can wait for morning | Moderate | Highest; needs on-call and lag alerting |
| Typical tools | Orchestrator + SQL/warehouse | Incremental SQL, scheduled merges, structured-streaming style engines | Log consumers, Flink/Kafka Streams-style engines |

Decision rule: start with batch. Move to micro-batch when someone demonstrably waits on the data. Move to streaming only when a machine (not a person) acts on each event, or when the freshness target is under about a minute — below that, scheduler overhead and warehouse load latency dominate and micro-batch stops helping. That threshold is a rule of thumb; measure your own load path.

### 3.2 ELT vs ETL

| Factor | ELT (load raw, transform in destination) | ETL (transform before load) |
|---|---|---|
| Destination compute | Elastic warehouse/lakehouse | Limited or expensive destination |
| Replay after a logic bug | Re-run SQL over raw | Re-extract from source (may be gone) |
| Sensitive fields | Must be masked/governed in the destination | Can be removed before landing |
| Schema drift | Raw layer absorbs it; staging fails loudly | Extract job breaks at the source boundary |
| Choose when | Default for analytics | Data may not land raw (regulatory, residency), destination is an operational store or search index, or payload needs heavy decode (binary, media) |

A common hybrid is "EtLT": a small `t` at ingestion that only drops or tokenizes forbidden fields and normalizes encoding, then full transformation in the destination.

### 3.3 Getting Changes Out of an Operational Database

| Technique | Mechanism | Captures deletes | Load on source | Choose when |
|---|---|---|---|---|
| Full snapshot | `SELECT *` each run | Yes (by absence) | High, grows with table | Small tables, dimension-like data |
| Incremental by cursor | `WHERE updated_at > :last` | No | Low with an index | Append-mostly tables; accept missed hard deletes and same-timestamp races |
| Log-based CDC (Debezium-style) | Reads the replication log (WAL/binlog) | Yes | Low; holds a replication slot | Need every change, deletes, and low latency |
| Transactional outbox | App writes an event row in the same transaction; relay publishes | N/A (domain events) | One extra insert | You want intentional domain events, not table-shaped row changes |

CDC exposes your **physical schema** as a public contract: renaming a column becomes a breaking change for consumers. Outbox exposes a **designed event**. Prefer outbox for cross-team integration events and CDC for replication into analytics, where table shape is what you want.

Cursor-based extraction has a specific race: a transaction that started before your query but commits after it can carry an `updated_at` earlier than your saved cursor and is skipped forever. Mitigate by re-reading an overlap window (for example, the cursor minus a few minutes, sized to exceed your longest write transaction) and relying on an idempotent merge.

---

## 4. Concrete Production Code & Patterns

### 4.1 Idempotent, Backfillable, Partitioned Orchestrated Task

The pattern is orchestrator-neutral: the scheduler passes a data interval; the task extracts exactly that interval and replaces exactly that partition. The example uses Airflow's TaskFlow style; import paths have moved between major versions, so check the installed version's documentation.

```python
from __future__ import annotations

from datetime import datetime, timedelta

import pendulum
from airflow.decorators import dag, task

RAW_TABLE = "raw.orders"


@dag(
    schedule="@daily",
    start_date=pendulum.datetime(2024, 1, 1, tz="UTC"),
    catchup=True,                      # enables backfill of historical intervals
    max_active_runs=4,                 # bound concurrent backfill load on the source
    default_args={
        "retries": 3,
        "retry_delay": timedelta(minutes=5),
        "retry_exponential_backoff": True,
    },
    tags=["orders", "tier-1"],
)
def orders_daily():
    @task
    def extract_and_load(data_interval_start: datetime, data_interval_end: datetime) -> int:
        """Replace one day's partition. Safe to run any number of times."""
        import psycopg

        from pipelines.settings import SOURCE_DSN, WAREHOUSE_DSN

        with psycopg.connect(SOURCE_DSN) as src, psycopg.connect(WAREHOUSE_DSN) as dst:
            rows = src.execute(
                """
                SELECT id, customer_id, total_cents, currency, status, created_at
                FROM orders
                WHERE created_at >= %s AND created_at < %s
                """,
                (data_interval_start, data_interval_end),
            ).fetchall()

            with dst.transaction():
                # Delete-then-insert inside one transaction == atomic partition overwrite.
                dst.execute(
                    f"DELETE FROM {RAW_TABLE} WHERE created_at >= %s AND created_at < %s",
                    (data_interval_start, data_interval_end),
                )
                with dst.cursor() as cur:
                    cur.executemany(
                        f"""
                        INSERT INTO {RAW_TABLE}
                            (id, customer_id, total_cents, currency, status, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        rows,
                    )
        return len(rows)

    @task
    def check_quality(loaded: int, data_interval_start: datetime, data_interval_end: datetime) -> None:
        import psycopg

        from pipelines.quality import run_partition_checks  # defined in section 4.6
        from pipelines.settings import WAREHOUSE_DSN

        with psycopg.connect(WAREHOUSE_DSN) as conn:
            run_partition_checks(conn, data_interval_start, data_interval_end, expected_min_rows=1)

    check_quality(extract_and_load())


orders_daily()
```

What makes this backfillable:

- **Interval comes from the scheduler**, half-open `[start, end)`, so adjacent runs neither overlap nor leave gaps.
- **Overwrite, not append.** On file/lakehouse storage the equivalent is writing to a deterministic partition path (or a dynamic partition overwrite) and swapping atomically; never write files with random names into a live partition on retry.
- **Bounded concurrency** (`max_active_runs`) so a one-year backfill does not open hundreds of connections to the production replica. Throttle backfills that touch an operational database (R-115).
- **No cross-run state.** If a task needs yesterday's output, it depends on yesterday's partition explicitly.
- **The quality check is a downstream task**, so a bad partition blocks dependants instead of propagating.

For mutable sources (orders change status after creation), partitioning by `created_at` alone misses updates. Either extract by `updated_at` and `MERGE` on the primary key, or re-load a trailing window (for example, the last N days where N covers the business's maximum mutation age).

### 4.2 Transactional Outbox

```sql
CREATE TABLE outbox (
    id             uuid PRIMARY KEY,
    aggregate_type text        NOT NULL,   -- routes to topic, e.g. 'order'
    aggregate_id   text        NOT NULL,   -- becomes the message key (ordering scope)
    event_type     text        NOT NULL,   -- 'order.placed'
    schema_version integer     NOT NULL,
    payload        jsonb       NOT NULL,
    occurred_at    timestamptz NOT NULL DEFAULT now(),
    published_at   timestamptz
);

CREATE INDEX outbox_unpublished_idx ON outbox (occurred_at) WHERE published_at IS NULL;
```

The service inserts the business row and the outbox row in one transaction. A relay then publishes. Two relay options: a log-based CDC connector tailing the outbox table (no polling, ordering from the log), or a polling relay like the one below.

```python
import json
import logging

import psycopg
from confluent_kafka import Producer

log = logging.getLogger("outbox_relay")

CLAIM_SQL = """
    SELECT id, aggregate_type, aggregate_id, event_type, schema_version, payload
    FROM outbox
    WHERE published_at IS NULL
    ORDER BY occurred_at
    LIMIT %s
    FOR UPDATE SKIP LOCKED
"""


def relay_batch(conn: psycopg.Connection, producer: Producer, batch_size: int = 200) -> int:
    """Publish one batch. At-least-once: a crash after flush and before commit republishes."""
    failures: list[str] = []

    def on_delivery(err, msg) -> None:
        if err is not None:
            failures.append(f"{msg.key()!r}: {err}")

    with conn.transaction():
        rows = conn.execute(CLAIM_SQL, (batch_size,)).fetchall()
        for row_id, agg_type, agg_id, event_type, version, payload in rows:
            producer.produce(
                topic=f"{agg_type}.events",
                key=agg_id.encode(),
                value=json.dumps(payload).encode(),
                headers={
                    "event_id": str(row_id),          # consumers dedupe on this
                    "event_type": event_type,
                    "schema_version": str(version),
                },
                on_delivery=on_delivery,
            )
        producer.flush(30)
        if failures:
            # Raising rolls back the claim; rows stay unpublished and are retried.
            raise RuntimeError(f"{len(failures)} deliveries failed: {failures[:3]}")
        conn.execute(
            "UPDATE outbox SET published_at = now() WHERE id = ANY(%s)",
            ([r[0] for r in rows],),
        )
    return len(rows)
```

Notes: `FOR UPDATE SKIP LOCKED` lets multiple relays run without double-claiming, but multiple relays break per-aggregate ordering unless you shard by aggregate; one relay per shard is the simple answer. The relay is at-least-once by construction, which is why `event_id` travels in the headers. Delete or archive published rows on a schedule so the table stays small.

### 4.3 Log-Broker Fundamentals That Affect Correctness

| Concept | What it actually guarantees | Consequence for design |
|---|---|---|
| **Partition** | Total order only inside one partition | Anything that must be ordered together must share a key |
| **Key** | Default partitioner hashes the key to pick a partition | Choose the key as the ordering scope (`order_id`, `account_id`). A null key spreads messages with no ordering |
| **Partition count** | Changing it changes the key→partition mapping for new messages | Size up front for expected consumer parallelism; repartitioning breaks per-key ordering across the change |
| **Consumer group** | Each partition is assigned to at most one member of a group at a time | Max useful parallelism per group = partition count |
| **Offset** | Position per (group, topic, partition), committed by the consumer | Commit position decides the delivery semantic |
| **Rebalance** | Partitions move between members on join/leave/timeout | A slow handler that exceeds the poll interval is evicted and its work is redelivered to another member |
| **Retention / compaction** | Time/size retention deletes old segments; compaction keeps the latest value per key | Compacted topics model "current state"; a null value (tombstone) deletes the key |

**Delivery semantics come from the order of two operations:**

| Semantic | Order | Failure result |
|---|---|---|
| At-most-once | Commit offset, then process | Crash loses the message |
| At-least-once | Process, then commit offset | Crash reprocesses the message |
| Effectively-once | Process and record progress atomically in the sink, or make processing idempotent | Crash reprocesses, effect is unchanged |

Broker transactions give exactly-once for consume-transform-produce loops that stay **inside the log** (offsets and output records commit together). The moment the side effect is an external database, an email or an HTTP call, the broker cannot include it in its transaction; you need an idempotent sink.

Producer settings that matter: `acks=all` with the idempotent producer enabled prevents duplicates and reordering caused by producer retries within a session. Many current clients enable idempotence by default; confirm for the client version you run rather than assuming.

**Schema registry compatibility modes** (the registry rejects a new schema version that violates the subject's mode):

| Mode | New schema can... | Safe changes | Deploy order |
|---|---|---|---|
| `BACKWARD` | read data written with the previous schema | Delete fields; add fields that have defaults | Consumers first |
| `FORWARD` | be read by consumers on the previous schema | Add fields; delete fields that had defaults | Producers first |
| `FULL` | both | Add or delete only fields with defaults | Either order |
| `NONE` | anything | — | Coordinated; avoid |

The `*_TRANSITIVE` variants check against all prior versions instead of only the latest; use them when consumers may replay old data from the start of a topic. `BACKWARD` suits topics where you control consumers and replay history; `FORWARD`/`FULL` suit topics with consumers you cannot upgrade on demand. Renaming a field is a delete plus an add: do it as add-new, dual-populate, migrate consumers, remove-old.

### 4.4 At-Least-Once Consumer with Idempotent Sink and Dead-Letter Queue

The sink stores the business row **and** the dedupe key in one database transaction, then the offset is committed. A crash anywhere replays the message and the insert is a no-op.

```python
import json
import logging
import signal

import psycopg
from confluent_kafka import Consumer, KafkaError, KafkaException, Message, Producer

log = logging.getLogger("payments_consumer")

UPSERT_SQL = """
    INSERT INTO payments (payment_id, order_id, amount_cents, currency, occurred_at, source_event_id)
    VALUES (%(payment_id)s, %(order_id)s, %(amount_cents)s, %(currency)s, %(occurred_at)s, %(event_id)s)
    ON CONFLICT (payment_id) DO UPDATE
       SET amount_cents = EXCLUDED.amount_cents,
           occurred_at  = EXCLUDED.occurred_at,
           source_event_id = EXCLUDED.source_event_id
     WHERE payments.occurred_at < EXCLUDED.occurred_at
"""
REQUIRED = ("payment_id", "order_id", "amount_cents", "currency", "occurred_at")


class PoisonMessage(Exception):
    """The message can never succeed; retrying is pointless."""


def decode(msg: Message) -> dict:
    try:
        body = json.loads(msg.value())
    except (TypeError, ValueError) as exc:
        raise PoisonMessage(f"invalid JSON: {exc}") from exc
    missing = [f for f in REQUIRED if f not in body]
    if missing:
        raise PoisonMessage(f"missing fields: {missing}")
    headers = dict(msg.headers() or [])
    raw_id = headers.get("event_id")
    body["event_id"] = raw_id.decode() if raw_id else f"{msg.topic()}:{msg.partition()}:{msg.offset()}"
    return body


def to_dlq(producer: Producer, msg: Message, reason: str, dlq_topic: str) -> None:
    producer.produce(
        dlq_topic,
        key=msg.key(),
        value=msg.value(),
        headers={
            "dlq_reason": reason[:500],
            "source_topic": msg.topic(),
            "source_partition": str(msg.partition()),
            "source_offset": str(msg.offset()),
        },
    )
    producer.flush(10)  # the DLQ write must be durable before the offset moves on


def run(bootstrap: str, dsn: str, topic: str = "payment.events") -> None:
    consumer = Consumer({
        "bootstrap.servers": bootstrap,
        "group.id": "payments-sink-v1",
        "enable.auto.commit": False,          # commit only after the sink transaction
        "auto.offset.reset": "earliest",
        "max.poll.interval.ms": 300000,       # must exceed worst-case handler time
    })
    producer = Producer({"bootstrap.servers": bootstrap, "acks": "all", "enable.idempotence": True})
    running = True

    def stop(*_args) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    consumer.subscribe([topic])
    try:
        with psycopg.connect(dsn) as conn:
            while running:
                msg = consumer.poll(1.0)
                if msg is None:
                    continue
                if msg.error():
                    if msg.error().code() == KafkaError._PARTITION_EOF:
                        continue
                    raise KafkaException(msg.error())
                try:
                    event = decode(msg)
                    with conn.transaction():
                        conn.execute(UPSERT_SQL, event)
                except PoisonMessage as exc:
                    log.warning("dead-lettering offset=%s reason=%s", msg.offset(), exc)
                    to_dlq(producer, msg, str(exc), f"{topic}.dlq")
                # Transient errors (psycopg.OperationalError etc.) propagate: the process
                # exits without committing and the message is redelivered after restart.
                consumer.commit(message=msg, asynchronous=False)
    finally:
        consumer.close()
```

Design points:

- **Two failure classes.** Poison messages (undecodable, contract-violating) go to the DLQ so the partition keeps moving. Transient failures (database down) must **not** go to the DLQ; crash or back off and retry, otherwise an outage drains the whole topic into the DLQ.
- **The `WHERE payments.occurred_at < EXCLUDED.occurred_at` guard** makes the upsert order-insensitive: an older event replayed after a newer one cannot overwrite it. Idempotent is not the same as commutative; you need both when partitions are reprocessed or keys were not chosen for ordering.
- **Per-message commit** is the simplest correct form and costs a round trip each time. Batch by processing N messages in one sink transaction and committing the last offset; a crash then replays up to N messages, which the upsert absorbs.
- **Alternative: offsets in the sink.** Store `(topic, partition, next_offset)` in the same database transaction as the data and seek to it on assignment. That gives effectively-once without relying on a natural business key.
- **A DLQ nobody reads is a delete.** Alert on DLQ rate, keep source coordinates in headers, and have a documented replay command.

### 4.5 Event Time, Watermarks and Late Data

A **watermark** is the processor's claim "I have probably seen everything with event time ≤ W". A window closes when the watermark passes its end; events that arrive after that are *late*. The usual heuristic is `W = max_event_time_seen - allowed_out_of_orderness`. The dependency-free sketch below shows the mechanism that stream engines implement for you.

```python
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


@dataclass
class TumblingCounter:
    window: timedelta
    out_of_orderness: timedelta          # how far behind max event time the watermark trails
    allowed_lateness: timedelta          # extra time a closed window still accepts updates
    _max_event_time: datetime = datetime.min.replace(tzinfo=timezone.utc)
    _open: dict[datetime, int] = field(default_factory=lambda: defaultdict(int))
    _emitted: dict[datetime, int] = field(default_factory=dict)
    dropped_late: int = 0

    def _window_start(self, ts: datetime) -> datetime:
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        return epoch + ((ts - epoch) // self.window) * self.window

    @property
    def watermark(self) -> datetime:
        return self._max_event_time - self.out_of_orderness

    def process(self, event_time: datetime) -> list[tuple[datetime, int, str]]:
        """Returns (window_start, count, kind) emissions; kind is 'final' or 'update'."""
        out: list[tuple[datetime, int, str]] = []
        start = self._window_start(event_time)

        if start in self._emitted:
            if start + self.window + self.allowed_lateness > self.watermark:
                self._emitted[start] += 1
                out.append((start, self._emitted[start], "update"))   # retraction/upsert downstream
            else:
                self.dropped_late += 1                                # count it; route to a side output
            return out

        self._open[start] += 1
        self._max_event_time = max(self._max_event_time, event_time)

        for ws in sorted(w for w in self._open if w + self.window <= self.watermark):
            self._emitted[ws] = self._open.pop(ws)
            out.append((ws, self._emitted[ws], "final"))
        return out
```

Policy decisions this forces you to make explicitly:

| Setting | Too small | Too large |
|---|---|---|
| Out-of-orderness bound | Windows close early; many late events | Results delayed by that amount for everyone |
| Allowed lateness | Late events dropped (undercount) | State retained longer; downstream must accept updates |

Derive the bound from the observed distribution of `ingest_time - event_time` for the source (server events are typically tight; mobile/offline clients have a long tail), and always count dropped-late events as a metric. A sink that receives "update" emissions must upsert by window key, which is the same idempotent-sink requirement again. An idle partition stalls a watermark computed as the minimum across partitions; engines offer idleness timeouts for that case.

Batch pipelines face the same problem under a different name: partition by event date, and re-process a trailing lookback window so late arrivals are folded in on the next runs.

### 4.6 Data Quality Checks and Data Contracts

A contract is a versioned, machine-checked statement by the producer: schema, semantics, freshness and ownership.

```yaml
# contracts/payment_events.yaml
dataset: payment.events
owner: team-payments
version: 3
compatibility: BACKWARD
freshness:
  max_delay_minutes: 30
fields:
  - name: payment_id
    type: string
    required: true
    unique: true
  - name: order_id
    type: string
    required: true
  - name: amount_cents
    type: integer
    required: true
    min: 0
  - name: currency
    type: string
    required: true
    allowed: [USD, EUR, GBP]
  - name: customer_email
    type: string
    required: false
    classification: pii
    handling: tokenize
```

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import psycopg


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    observed: object
    severity: str  # "block" stops promotion; "warn" only alerts


class DataQualityError(RuntimeError):
    pass


def run_partition_checks(
    conn: psycopg.Connection,
    start: datetime,
    end: datetime,
    expected_min_rows: int,
    trailing_avg_rows: float | None = None,
) -> list[CheckResult]:
    params = {"start": start, "end": end}
    where = "occurred_at >= %(start)s AND occurred_at < %(end)s"

    def scalar(sql: str):
        return conn.execute(sql, params).fetchone()[0]

    rows = scalar(f"SELECT count(*) FROM staging.payments WHERE {where}")
    dupes = scalar(
        f"SELECT count(*) FROM (SELECT payment_id FROM staging.payments WHERE {where} "
        "GROUP BY payment_id HAVING count(*) > 1) d"
    )
    null_orders = scalar(f"SELECT count(*) FROM staging.payments WHERE {where} AND order_id IS NULL")
    negative = scalar(f"SELECT count(*) FROM staging.payments WHERE {where} AND amount_cents < 0")
    orphans = scalar(
        f"SELECT count(*) FROM staging.payments p WHERE {where} "
        "AND NOT EXISTS (SELECT 1 FROM staging.orders o WHERE o.id = p.order_id)"
    )

    results = [
        CheckResult("row_count_min", rows >= expected_min_rows, rows, "block"),
        CheckResult("unique_payment_id", dupes == 0, dupes, "block"),
        CheckResult("not_null_order_id", null_orders == 0, null_orders, "block"),
        CheckResult("amount_non_negative", negative == 0, negative, "block"),
        CheckResult("orders_fk", orphans == 0, orphans, "warn"),  # may resolve when orders land
    ]
    if trailing_avg_rows:
        ratio = rows / trailing_avg_rows
        results.append(CheckResult("volume_vs_trailing_avg", 0.5 <= ratio <= 2.0, round(ratio, 2), "warn"))

    blocking = [r for r in results if not r.passed and r.severity == "block"]
    if blocking:
        raise DataQualityError(f"blocking checks failed: {[(r.name, r.observed) for r in blocking]}")
    return results
```

The volume band (`0.5`–`2.0`) is a starting point; tune it to the dataset's real variance (weekday seasonality usually requires comparing against the same weekday). The pattern that makes checks useful is **write–audit–publish**: load into a staging location, audit, and only then swap or merge into the table consumers read.

Check categories to cover per dataset: schema (types, required), uniqueness of the declared key, referential integrity, accepted values/ranges, volume, freshness, and reconciliation against the source (row counts or a sum of a monetary column for the same interval).

### 4.7 Lineage

Lineage answers two questions: "this number is wrong — what fed it?" (upstream) and "I am changing this column — what breaks?" (downstream). Minimum viable implementation:

1. Every run records: job name, code version (commit SHA), input datasets with partition/snapshot, output datasets, row counts, start/end, status.
2. Every landed row carries load metadata columns: `_loaded_at`, `_source`, `_run_id`. These cost little and turn "where did this row come from" into a query.
3. Dataset-level lineage is emitted by the orchestrator or transformation tool (OpenLineage-style events are a common interchange format); column-level lineage usually comes from SQL parsing in the transformation tool.
4. Before a breaking change to a dataset, query downstream lineage and notify owners; treat it like a public API change (R-100).

### 4.8 PII Handling at Ingestion

```python
import hashlib
import hmac
import os
from collections.abc import Mapping

DROP = {"password", "card_number", "cvv", "auth_token"}
TOKENIZE = {"email", "phone", "ip_address"}


def pseudonymize(value: str, key: bytes) -> str:
    """Keyed hash: stable for joins, not reversible without the key, not rainbow-table-able."""
    return hmac.new(key, value.strip().lower().encode(), hashlib.sha256).hexdigest()


def scrub(record: Mapping[str, object], key: bytes) -> dict[str, object]:
    out: dict[str, object] = {}
    for name, value in record.items():
        if name in DROP:
            continue
        if name in TOKENIZE and isinstance(value, str):
            out[f"{name}_token"] = pseudonymize(value, key)
            continue
        out[name] = value
    return out


def load_key() -> bytes:
    return bytes.fromhex(os.environ["PII_PSEUDONYM_KEY_HEX"])
```

- An **unkeyed** hash of an email is not anonymization: the input space is small enough to enumerate. Use a keyed hash (HMAC) with the key held in a secret manager, or a tokenization service when you need reversibility.
- Pseudonymized data is generally still personal data under privacy regulation because it can be re-linked; it reduces exposure, it does not remove obligations.
- **Deletion requests versus immutable logs**: you cannot delete one record from an append-only log. Options are short retention on PII-bearing topics, compaction with tombstones for keyed data, or crypto-shredding (encrypt per-subject, delete the key). Decide this before the first PII event is published (R-077).
- Keep raw PII, if it must exist, in one restricted zone with its own access policy; downstream layers get tokens. Never log message payloads at info level in consumers (R-144).

---

## 5. Security & Performance Considerations

**Security**

- **Least privilege per pipeline**: extract credentials are read-only and scoped to the tables extracted; load credentials can write only their target schema. A CDC user needs replication privileges — scope its publication to the required tables rather than all tables.
- **Broker ACLs per principal and topic**; producers cannot read, consumers cannot write, DLQ topics inherit the sensitivity of their source.
- **Encrypt in transit** between every hop; pipelines routinely cross network boundaries that request traffic never does.
- **Secrets from the orchestrator's secret backend**, never in DAG code, task parameters or rendered logs. Orchestrator UIs display rendered templates; treat them as readable by everyone with UI access.
- **Untrusted payloads**: data from external producers is input. Parameterize SQL built from it, cap message size, and validate before deserializing into rich objects.

**Performance**

- **Consumer lag is the primary streaming SLI.** Alert on lag expressed as time (age of the oldest unprocessed message), not message count, because count means nothing without throughput.
- **Parallelism ceiling is the partition count.** Adding consumers beyond it adds idle members. Hot keys cap throughput of one partition regardless of group size; salt or sub-key a hot key only if per-key ordering is not needed.
- **Batch the sink, not the semantics**: multi-row upserts or bulk-load (`COPY`-style) into a staging table followed by one `MERGE` is typically far cheaper than row-at-a-time writes into a columnar warehouse, which is built for bulk loads.
- **Small files** degrade lakehouse reads: streaming writers that flush every few seconds create many tiny files. Schedule compaction or write with larger commit intervals.
- **CDC replication slots retain log until consumed.** A stopped connector makes the source database's disk fill. Monitor slot lag and set a retention cap where the database supports one, accepting that the cap forces a re-snapshot when hit.
- **Backfills compete with production**: run against a replica or snapshot, throttle concurrency, and schedule large ones outside peak (R-115).

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Why it fails | Do instead |
|---|---|---|
| `INSERT` append in a retried task | Each retry or backfill duplicates the partition | Partition overwrite or `MERGE` on a declared key |
| Interval computed from `now()` | Re-runs and delayed runs process the wrong window | Use the orchestrator-provided data interval |
| Write to DB, then publish event | Crash between them loses or fabricates an event | Outbox or CDC |
| Auto-commit offsets with slow handlers | Offset committed before the work is durable; crash loses messages | Manual commit after the sink transaction |
| Retrying a poison message forever | One bad record blocks its partition indefinitely | Classify errors; DLQ the non-retryable ones with source coordinates |
| Sending transient failures to the DLQ | A downstream outage drains the topic into the DLQ | Back off and retry or crash; DLQ only what can never succeed |
| Assuming cross-partition ordering | Events for related entities interleave arbitrarily | Key by the ordering scope; make sinks order-insensitive |
| Aggregating by arrival time | Late and replayed data lands in the wrong bucket | Event-time windows with a stated lateness policy |
| "Exactly-once" enabled on the broker, non-idempotent external sink | Broker transactions do not cover the external write | Idempotent upsert or offsets stored with the data |
| Schema change without compatibility check | Consumers fail to deserialize, or silently read nulls | Registry compatibility mode enforced in producer CI |
| Quality checks that only alert | Bad data is already published when the alert fires | Write–audit–publish; blocking severity for key invariants |
| Using a naive local timestamp | DST and timezone ambiguity shift or duplicate an hour | Store UTC instants; convert at presentation |
| One giant DAG task | Any failure reruns everything; no partial retry | Small tasks with explicit, idempotent outputs |
| CDC connector with unmonitored slot | Source disk fills while the connector is down | Alert on slot lag; cap retained log |

---

## 7. Verification Checklist

- [ ] The latency class is justified by a named consumer and decision frequency; streaming is not the default.
- [ ] Every scheduled task takes its interval from the orchestrator and overwrites or merges its output; running it twice yields identical data (verified by actually re-running a partition).
- [ ] A backfill of a historical range has been executed in a non-production environment with bounded concurrency.
- [ ] Events derived from database state use an outbox or log-based CDC; no code path writes to a database and a broker in separate, uncoordinated steps.
- [ ] Message keys are chosen deliberately and documented as the ordering scope.
- [ ] Consumers disable auto-commit (or otherwise commit only after durable processing) and sinks are idempotent on a declared key.
- [ ] Poison and transient failures are handled differently; the DLQ has an alert, an owner and a replay procedure.
- [ ] Each topic/subject has a schema with an enforced compatibility mode, checked in the producer's CI.
- [ ] Windowed aggregates use event time; out-of-orderness and allowed-lateness values are documented with the data they were derived from; dropped-late events are counted.
- [ ] Each dataset has blocking checks for key uniqueness, required fields and volume, plus a freshness alert.
- [ ] Runs record code version, inputs and outputs; landed rows carry load metadata columns.
- [ ] PII fields are classified in the contract and dropped or tokenized at the first hop; a deletion path exists for every store that holds personal data.
- [ ] Consumer lag (as time), CDC slot lag and pipeline freshness are monitored with alerts routed to an owner.

<!-- devskill:eof path=sections/data-engineering/batch-streaming-pipelines.md read-check=4acbae -->
