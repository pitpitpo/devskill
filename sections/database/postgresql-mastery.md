# 🐘 Enterprise PostgreSQL Mastery: Internals, Indexing & Query Tuning

> **Standard Identifier**: `SEC-DATABASE-PG-001`  
> **Status**: Active / Production Standard  
> **Target Audience**: Database Administrators, Backend Architects, SREs  
> **Classification**: Level 4 Database Mastery Guide  
> **Version Policy**: Evergreen — feature availability differs by major release; verify against the server you actually run (`SHOW server_version;`) and the current documentation (`R-281`, `R-282`).  
> **Governing Rules**: **R-061**, **R-067**, **R-075**, **R-103**, **R-105**, **R-106**, **R-107**, **R-109**, **R-112**, **R-186**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *PostgreSQL is a cost-based relational engine governed by MVCC and write-ahead logging (WAL). Master execution plans (`EXPLAIN ANALYZE`), align indexes to predicate selectivity, tune autovacuum to eliminate table bloat, and manage connections through PgBouncer.*

Production database outages rarely stem from engine crashes; they stem from unindexed sequential table scans, vacuum starvation leading to transaction ID wraparound, shared buffer contention, and lock starvation on large tables.

How to use this guide: sections 2–6 explain the mechanisms (storage, indexes, plans, vacuum, memory), sections 8–11 cover the decisions agents most often get wrong (locking DDL, isolation, queues, upserts, partitioning, RLS, JSONB), and section 12 is the measurement loop that should drive every tuning change. Related guides: [`schema-migrations.md`](schema-migrations.md) for expand/contract mechanics, [`connection-pooling.md`](connection-pooling.md) for pool sizing, [`data-modeling-multitenancy.md`](data-modeling-multitenancy.md) for schema design, and [`backup-recovery-replication.md`](backup-recovery-replication.md) for durability.

---

## 2. PostgreSQL Storage Engine & MVCC Internals

```
                       ┌────────────────────────────────────────────────────────┐
                       │                   SHARED BUFFERS (RAM)                 │
                       └──────────────────────────┬─────────────────────────────┘
                                                  │
                                ┌─────────────────┴─────────────────┐
                                │ Dirty Pages                       │
                                ▼                                   ▼
                     ┌───────────────────────┐           ┌───────────────────────┐
                     │ WRITE-AHEAD LOG (WAL) │           │    TABLE HEAP FILES   │
                     │ Sequential Disk Append│           │  8KB Pages on Disk    │
                     └───────────────────────┘           └───────────────────────┘
```

1. **Tuples and MVCC**: Every row insertion creates a physical tuple with an `xmin` (creating transaction ID) and `xmax` (deleting transaction ID).
2. **Updates as Delete + Insert**: An `UPDATE` does not overwrite data in place; it writes a new tuple and sets `xmax` on the old tuple. Old tuples become dead bloat until cleaned by `VACUUM`.
3. **Visibility Map (VM)**: Tracks whether all tuples on an 8KB data page are all-visible to all active transactions. When set, an `Index-Only Scan` satisfies queries without reading the table heap.

Consequences that follow directly from this design:

- **Every index is touched by a non-HOT update.** If an `UPDATE` changes no indexed column and the page has free space, PostgreSQL performs a heap-only tuple (HOT) update and skips index maintenance. Indexing a frequently-updated column (a `last_seen_at`, a counter) disables HOT for those updates and multiplies WAL volume. Leave headroom with `ALTER TABLE sessions SET (fillfactor = 85);` on update-heavy tables; treat 85 as a starting point and check `n_tup_hot_upd` vs `n_tup_upd` in `pg_stat_user_tables`.
- **Dead tuples are only removable once no snapshot can see them.** One long-running transaction, an `idle in transaction` session, an abandoned replication slot, or a forgotten prepared transaction holds back cleanup for the *whole cluster*, not just the tables it touched.
- **Durability is the WAL, not the heap.** A commit is durable once its WAL record is flushed; heap pages are written later by the checkpointer. This is why WAL throughput and `fsync` latency bound write performance, and why backups are built on WAL archiving.
- **Large values live out of line (TOAST).** Values beyond roughly 2 kB are compressed and/or moved to a side table. `SELECT *` on rows with big `jsonb`/`text` columns pays detoast cost even when the caller ignores the column.

---

## 3. Deep Indexing Strategies

| Index Type | Internal Mechanism | Optimal Workload | Syntax |
| :--- | :--- | :--- | :--- |
| **B-Tree** | Balanced multi-level tree | Equality (`=`), range (`<`, `>`, `BETWEEN`), sorting (`ORDER BY`) | `CREATE INDEX ON orders (created_at);` |
| **GIN** (Generalized Inverted) | Maps values/tokens to heap pointers | JSONB containment (`@>`), full-text search (`tsvector`), array inclusion | `CREATE INDEX ON products USING gin (tags);` |
| **GiST** (Generalized Search) | Lossy search tree for complex data | Geospatial coordinates (PostGIS), overlapping ranges (`tsrange`) | `CREATE INDEX ON bookings USING gist (during);` |
| **BRIN** (Block Range) | Min/max values per range of pages | Massive append-only time-series tables (100M+ rows) | `CREATE INDEX ON telemetry USING brin (recorded_at);` |

### 3.1 Partial and Expression Indexes
```sql
-- Partial Index: Only index active unhandled records (tiny index, blazing fast)
CREATE INDEX idx_orders_unprocessed 
ON orders (created_at) 
WHERE status = 'PENDING';

-- Expression Index: Fast case-insensitive email lookups
CREATE UNIQUE INDEX idx_users_lower_email 
ON users (LOWER(email));
```

A partial index is only usable when the planner can prove the query predicate implies the index predicate. `WHERE status = 'PENDING'` written as a literal matches; a bound parameter (`status = $1`) under a generic plan may not. An expression index is only used when the query repeats the *same expression* (`WHERE LOWER(email) = LOWER($1)`).

### 3.2 Index-Type Decision Table

| Question about the query | Choose | Why / caveat |
| :--- | :--- | :--- |
| Equality, range, `ORDER BY`, `LIKE 'abc%'`, uniqueness | **B-tree** | Default. The only type that enforces `UNIQUE` and returns sorted output. Prefix `LIKE` needs `text_pattern_ops` unless the collation is `C`. |
| "Does this array / JSONB / tsvector contain X?" | **GIN** | One index entry per element, so reads are fast and writes are expensive. Pending-list flushes can cause latency spikes on write-heavy tables. |
| `LIKE '%abc%'`, fuzzy match, similarity | **GIN or GiST with `pg_trgm`** | `CREATE INDEX ON customers USING gin (name gin_trgm_ops);` Useless for patterns shorter than three characters. |
| Overlap, containment, nearest-neighbour on ranges/geometry | **GiST** | Required for `EXCLUDE` constraints (with `btree_gist` when mixing scalar equality). Supports `ORDER BY point <-> $1` KNN. |
| Huge table, values correlate with physical insert order | **BRIN** | Tiny (kilobytes per GB). Worthless if rows are updated or inserted out of order; check `correlation` in `pg_stats` is near ±1 first. |
| Equality only on a very wide value | **Hash** | Smaller than B-tree for long keys; no range, no ordering, no uniqueness, single column. Rarely the right answer; measure before choosing it. |
| Queries always filter on a constant condition (queue states, `deleted_at IS NULL`) | **Partial** | Index size tracks the hot subset, not the table. |
| Query filters on `f(col)` | **Expression** | Stats are gathered on the expression after the next `ANALYZE`. |
| Query reads a few extra columns after an index lookup | **Covering (`INCLUDE`)** | Enables index-only scans; payload columns are not part of the key, so they do not help filtering or sorting. |

```sql
-- Composite B-tree: equality columns first, then the range/sort column.
CREATE INDEX CONCURRENTLY idx_orders_customer_created
    ON orders (customer_id, created_at DESC)
    INCLUDE (total_amount);              -- covering payload for index-only scans

-- JSONB containment only: the jsonb_path_ops operator class is smaller and faster for @>,
-- but does not support the key-existence operators (?, ?|, ?&).
CREATE INDEX CONCURRENTLY idx_events_payload ON events USING gin (payload jsonb_path_ops);

-- Full-text search over a stored generated column.
ALTER TABLE articles ADD COLUMN search tsvector
    GENERATED ALWAYS AS (to_tsvector('english', coalesce(title, '') || ' ' || coalesce(body, ''))) STORED;
CREATE INDEX CONCURRENTLY idx_articles_search ON articles USING gin (search);

-- No overlapping bookings per room (GiST + btree_gist for the scalar equality part).
CREATE EXTENSION IF NOT EXISTS btree_gist;
ALTER TABLE bookings ADD CONSTRAINT bookings_no_overlap
    EXCLUDE USING gist (room_id WITH =, during WITH &&);
```

### 3.3 Composite Index Rules

1. **Column order is: equality predicates, then one range or sort column.** After the first range column, later key columns no longer narrow the scan. `(tenant_id, status, created_at)` serves `tenant_id = ? AND status = ? ORDER BY created_at`; `(created_at, tenant_id)` does not serve it well.
2. **A leading-column prefix is reusable.** `(a, b)` makes a separate index on `(a)` redundant; it does not replace an index on `(b)`.
3. **Every index is a write tax.** Each one adds WAL, slows non-HOT updates and makes vacuum work longer. Drop indexes that are never scanned:

```sql
SELECT s.schemaname, s.relname, s.indexrelname, s.idx_scan,
       pg_size_pretty(pg_relation_size(s.indexrelid)) AS size
FROM pg_stat_user_indexes s
JOIN pg_index i ON i.indexrelid = s.indexrelid
WHERE s.idx_scan = 0 AND NOT i.indisunique AND NOT i.indisprimary
ORDER BY pg_relation_size(s.indexrelid) DESC;
-- idx_scan counts since the last statistics reset and is per-server:
-- check every replica before dropping, because a replica may be the only reader.
```

---

## 4. Query Plan Analysis with `EXPLAIN (ANALYZE, BUFFERS)`

Always analyze query performance with execution buffers enabled:

```sql
EXPLAIN (ANALYZE, BUFFERS, TIMING)
SELECT id, total_amount 
FROM orders 
WHERE customer_id = 'c101' 
  AND created_at >= NOW() - INTERVAL '30 days'
ORDER BY created_at DESC;
```

### Key Diagnostic Indicators:
- **`Buffers: shared hit=421 read=12`**: Measures cache efficiency. `shared hit` means data was found in shared buffers; `read` means the page came from the OS (page cache or physical disk — enable `track_io_timing` to see how long those reads took).
- **`Seq Scan on orders`**: Investigate when it appears on a large table *and* `Rows Removed by Filter` is large relative to rows returned. A sequential scan that returns a large fraction of the table is the correct plan, not a defect.
- **`Sort Method: external merge Disk: 18400kB`**: Work memory spill. Increase `work_mem` for the query session:
  ```sql
  SET work_mem = '64MB';
  ```

`EXPLAIN ANALYZE` executes the statement. For `INSERT`/`UPDATE`/`DELETE`, wrap it in `BEGIN; ... ROLLBACK;`.

### 4.1 Reading a Plan: Worked Example (illustrative output)

Plans are read inside-out: the most indented node runs first and feeds its parent. `cost` is the planner's estimate in arbitrary units; `actual time` is milliseconds *per loop*; `rows` is also per loop — multiply both by `loops`.

```text
Limit  (cost=48211.37..48211.42 rows=20 width=24) (actual time=412.118..412.124 rows=20 loops=1)
  Buffers: shared hit=1204 read=31877
  ->  Sort  (cost=48211.37..48236.91 rows=10216 width=24) (actual time=412.116..412.119 rows=20 loops=1)
        Sort Key: created_at DESC
        Sort Method: top-N heapsort  Memory: 27kB
        ->  Seq Scan on orders  (cost=0.00..47939.52 rows=10216 width=24) (actual time=0.041..409.870 rows=9874 loops=1)
              Filter: ((customer_id = 'c101'::text) AND (created_at >= (now() - '30 days'::interval)))
              Rows Removed by Filter: 1990126
Planning Time: 0.211 ms
Execution Time: 412.163 ms
```

Reading it: the estimate (10216) matches reality (9874), so statistics are fine. The problem is `Rows Removed by Filter: 1990126` — two million rows read to keep under ten thousand — plus `read=31877` pages (about 250 MB at 8 kB per page) pulled from outside shared buffers. The fix is the composite index from 3.2, after which the same query reports:

```text
Limit  (cost=0.43..2.71 rows=20 width=24) (actual time=0.031..0.058 rows=20 loops=1)
  Buffers: shared hit=5
  ->  Index Only Scan using idx_orders_customer_created on orders  (cost=0.43..1164.20 rows=10216 width=24) (actual time=0.030..0.054 rows=20 loops=1)
        Index Cond: ((customer_id = 'c101'::text) AND (created_at >= (now() - '30 days'::interval)))
        Heap Fetches: 0
Planning Time: 0.187 ms
Execution Time: 0.079 ms
```

The sort node disappeared because the index already yields `created_at DESC`, and `Heap Fetches: 0` confirms the visibility map let the scan skip the heap.

### 4.2 Symptom → Cause → Fix

| What the plan shows | Likely cause | Fix |
| :--- | :--- | :--- |
| Estimated `rows=1`, actual `rows=48000` on a join input, with a `Nested Loop` above it | Stale statistics, or correlated columns the planner assumes independent | `ANALYZE tbl;` then `CREATE STATISTICS s (dependencies, ndistinct) ON city, postcode FROM addresses;` and re-analyze |
| `Index Scan` with a `Filter:` line removing most rows | Index matches only part of the predicate | Extend the composite index or add a partial index |
| `Index Only Scan` with high `Heap Fetches` | Visibility map not set (table recently modified, vacuum behind) | Make autovacuum more aggressive for that table (section 5) |
| `Bitmap Heap Scan` with `Heap Blocks: lossy=` | Bitmap exceeded `work_mem` and degraded to page granularity | Raise `work_mem` for that query, or make the index more selective |
| `Sort Method: external merge` or `Hash ... Batches: 8` with temp buffers | Sort/hash spilled to disk | Session-level `work_mem`, or an index that provides the order |
| Index ignored when the column is wrapped: `WHERE created_at::date = $1` | Expression on the column defeats the index | Rewrite as a range: `created_at >= $1 AND created_at < $1 + 1` |
| Index ignored with a type mismatch (`bigint` column compared to `numeric` parameter) | Implicit cast applied to the column side | Bind the parameter with the column's type |
| `loops=50000` on an inner index scan | Row-by-row nested loop (often an ORM N+1 expressed as a join or a correlated subquery) | Rewrite to a set-based join; check row estimates |
| Fast in `psql`, slow from the application | Generic plan for a prepared statement with skewed data | Compare with `EXPLAIN (ANALYZE) EXECUTE ...`; consider `plan_cache_mode = force_custom_plan` for that role |
| `Planning Time` exceeds `Execution Time` | Many partitions or many joins | Ensure partition pruning applies; reduce partition count |

Do not "fix" plans with `SET enable_seqscan = off` in application code. Use it interactively to learn what the alternative plan would cost, then fix statistics, the query, or the index.

---

## 5. Autovacuum Tuning & Maintenance

Default PostgreSQL autovacuum settings are conservative for high-throughput write workloads, and on large tables they allow substantial bloat to accumulate before a vacuum starts (the default trigger is 20% of the table being dead):

```ini
# postgresql.conf - Production Autovacuum Settings (starting points; tune from the queries below)
autovacuum = on
autovacuum_max_workers = 6
autovacuum_naptime = 15s

# Trigger vacuum when 5% of rows are dead (default is 20%)
autovacuum_vacuum_scale_factor = 0.05
autovacuum_analyze_scale_factor = 0.02

# Give autovacuum enough I/O budget to keep up with writes
autovacuum_vacuum_cost_limit = 2000
autovacuum_vacuum_cost_delay = 2ms
```

Reasoning behind the knobs: the scale factor is a *fraction of the table*, so 20% of a 500 GB table is 100 GB of dead rows before the first pass. Global values are a compromise; set per-table overrides on the few large, hot tables instead of making every small table vacuum constantly. The cost limit is shared across all active workers, so adding workers without raising the limit makes each one slower.

```sql
ALTER TABLE events SET (
    autovacuum_vacuum_scale_factor = 0.01,
    autovacuum_vacuum_threshold    = 10000,
    autovacuum_analyze_scale_factor = 0.005
);
```

### 5.1 Bloat and Vacuum-Health Monitoring

```sql
-- Tables with the most dead tuples and when they were last vacuumed.
SELECT relname, n_live_tup, n_dead_tup,
       round(100.0 * n_dead_tup / greatest(n_live_tup + n_dead_tup, 1), 1) AS dead_pct,
       last_autovacuum, last_autoanalyze
FROM pg_stat_user_tables
ORDER BY n_dead_tup DESC
LIMIT 20;

-- What is holding back the cleanup horizon? Any of these pins dead rows cluster-wide.
SELECT pid, state, now() - xact_start AS xact_age, age(backend_xmin) AS xmin_age, left(query, 80) AS query
FROM pg_stat_activity
WHERE backend_xmin IS NOT NULL
ORDER BY age(backend_xmin) DESC
LIMIT 10;

SELECT slot_name, active, age(xmin) AS xmin_age, age(catalog_xmin) AS catalog_xmin_age,
       pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)) AS retained_wal
FROM pg_replication_slots;

SELECT gid, prepared, age(transaction) AS xid_age FROM pg_prepared_xacts;
```

`n_dead_tup` is an estimate. For an exact measurement on a suspect table use the `pgstattuple` extension (`SELECT * FROM pgstattuple_approx('events');`), which scans the relation and should be run off-peak. Plain `VACUUM` makes space reusable but does not return it to the OS; `VACUUM FULL` does, under an `ACCESS EXCLUSIVE` lock for the whole rewrite. For online compaction use `pg_repack` or `REINDEX INDEX CONCURRENTLY` for index-only bloat.

### 5.2 Transaction ID Wraparound

Transaction IDs are 32-bit and compared circularly, so rows older than about two billion transactions must be *frozen* by vacuum. Autovacuum forces an anti-wraparound vacuum when a table's age passes `autovacuum_freeze_max_age` (default 200 million). If freezing cannot complete, PostgreSQL eventually refuses to assign new transaction IDs to protect data, which is a full write outage.

```sql
-- Database-level headroom. Alert well before 1 billion; investigate the blockers above first.
SELECT datname, age(datfrozenxid) AS xid_age,
       round(100.0 * age(datfrozenxid) / 2147483647, 1) AS pct_to_wraparound
FROM pg_database
ORDER BY xid_age DESC;

-- Which tables are oldest.
SELECT c.oid::regclass AS table_name, age(c.relfrozenxid) AS xid_age,
       pg_size_pretty(pg_total_relation_size(c.oid)) AS size
FROM pg_class c
WHERE c.relkind IN ('r', 'm', 't')
ORDER BY age(c.relfrozenxid) DESC
LIMIT 20;
```

The alert threshold is a judgement call: the default forced-vacuum point is 200 million, so a database sitting persistently above several hundred million means anti-wraparound vacuums are failing or blocked, long before the hard limit.

---

## 6. Process Architecture (Postmaster & Background Workers)

```
                  ┌────────────────────────────────────────────────────────┐
                  │                 POSTGRESQL POSTMASTER                  │
                  │             (Main Coordinator Process)                 │
                  └──────────────────────────┬─────────────────────────────┘
                                             │ Forks per client connection
                                             ▼
                  ┌────────────────────────────────────────────────────────┐
                  │            BACKEND WORKER PROCESSES (RAM)              │
                  │  work_mem • maintenance_work_mem • temp_buffers        │
                  └──────────────────────────┬─────────────────────────────┘
                                             │ Reads / Writes
                                             ▼
                  ┌────────────────────────────────────────────────────────┐
                  │                  SHARED BUFFERS (RAM)                  │
                  │             Buffer Table • Clock-Sweep LRU             │
                  └──────────┬───────────────────────────────────┬─────────┘
                             │                                   │
                             ▼                                   ▼
                  ┌────────────────────┐               ┌────────────────────┐
                  │  WAL BUFFERS &     │               │ TABLE HEAP & INDEX │
                  │  WAL WRITER        │               │ Checkpointer / OS  │
                  └──────────┬─────────┘               └─────────┬──────────┘
                             │                                   │
                             ▼                                   ▼
                  ┌────────────────────┐               ┌────────────────────┐
                  │ WAL Disk Files     │               │ 8KB Data Pages     │
                  │ (pg_wal / SSD)     │               │ (base/oid / SSD)   │
                  └────────────────────┘               └────────────────────┘
```

### 6.1 Key Configuration Knobs and the Reasoning Behind Them

All values are starting points to validate with section 12, not targets.

| Setting | Starting point | Reasoning |
| :--- | :--- | :--- |
| `shared_buffers` | ~25% of RAM on a dedicated host | PostgreSQL also relies on the OS page cache; giving it most of the RAM double-buffers and starves the OS. |
| `effective_cache_size` | 50–75% of RAM | Not an allocation. Tells the planner how much data is probably cached, which shifts it towards index scans. |
| `work_mem` | Low globally (a few MB to tens of MB); raise per session/role for analytics | Applies *per sort or hash node, per backend*, and hash nodes may use `hash_mem_multiplier` times more. Worst case is roughly connections × nodes × `work_mem`, so a large global value is an out-of-memory risk. |
| `maintenance_work_mem` | Hundreds of MB to a few GB | Used by `VACUUM`, `CREATE INDEX`, `ALTER TABLE ADD FOREIGN KEY`. Few run concurrently, so it can be much larger than `work_mem`. |
| `random_page_cost` | ~1.1 on SSD/NVMe (default 4.0) | The default models spinning disks where random reads cost far more than sequential ones; on SSD it makes the planner avoid index scans it should use. |
| `max_wal_size` / `checkpoint_timeout` | Large enough that checkpoints are time-driven, not size-driven | Frequent checkpoints cause full-page-write storms. Check `pg_stat_checkpointer` (or `pg_stat_bgwriter` on older releases) for requested vs timed checkpoints. |
| `statement_timeout` | Per role: seconds for OLTP roles, unset/high for migration and reporting roles | Bounds the damage of a runaway query. Set with `ALTER ROLE app_rw SET statement_timeout = '5s';`, not globally. |
| `lock_timeout` | A few seconds for DDL sessions | Prevents a waiting DDL statement from queueing every other query behind it (section 8). |
| `idle_in_transaction_session_timeout` | 30–60 s for application roles | A transaction left open pins the vacuum horizon and holds locks. |
| `max_connections` | Low hundreds at most, with a pooler in front | Each connection is a process; see [`connection-pooling.md`](connection-pooling.md). |
| `track_io_timing`, `shared_preload_libraries = 'pg_stat_statements'` | On | Required for the workflow in section 12. `track_io_timing` has small overhead on platforms with slow clock sources; `pg_test_timing` measures it. |

Changing `shared_buffers`, `max_connections` or `shared_preload_libraries` requires a restart; most others apply on `SELECT pg_reload_conf();`. Check `pg_settings.context` before promising a no-downtime change.

---

## 7. Capabilities Added in Recent Major Releases (Verify Against Your Server)

New deployments should target the current stable major release after confirming extension and managed-service support. The items below arrived in recent major versions (the 17–18 era at time of writing); treat the list as "check whether your server has this", not as a baseline you can assume:

- **Asynchronous I/O (`io_method`)**: Recent releases add an asynchronous I/O subsystem (worker-based by default, `io_uring` on supporting Linux kernels) that can speed up sequential scans, bitmap heap scans, and `VACUUM` on fast storage. The gain is workload- and hardware-dependent; benchmark it, and confirm `io_uring` is permitted by your container seccomp policy before enabling.
- **Native Time-Ordered `uuidv7()`**: Where available, prefer `DEFAULT uuidv7()` over random `gen_random_uuid()` (UUIDv4) for primary keys. Time-ordered values keep inserts on the right-hand edge of the B-tree, reducing page splits and full-page WAL writes while keeping global uniqueness. On older servers, generate UUIDv7 in the application.
- **`VIRTUAL` Generated Columns**: Generated columns can be computed on read without heap storage (`col TYPE GENERATED ALWAYS AS (...) VIRTUAL`); `STORED` remains necessary when the column must be indexed directly or is expensive to compute.
- **B-Tree Skip Scan**: Multi-column B-tree indexes such as `(tenant_id, status, created_at)` can satisfy some predicates that omit a low-cardinality leading column — still verify with `EXPLAIN (ANALYZE, BUFFERS)` rather than assuming it applies.
- **OAuth Authentication & `OLD`/`NEW` in `RETURNING`**: Token-based OAuth authentication can be configured in `pg_hba.conf` in place of static passwords, and `RETURNING OLD.balance, NEW.balance` returns before/after values from a single statement, which simplifies writing audit rows in the same transaction.
- **Upgrades Preserving Planner Statistics**: Newer `pg_upgrade` versions carry over most planner statistics, shortening the post-upgrade window of poor plans. Still run `ANALYZE` (extended statistics are not transferred).

---

## 8. Lock Levels & Safe DDL

Table-level locks conflict by mode. The ones that matter operationally:

| Operation | Lock mode acquired | Blocks reads? | Blocks writes? |
| :--- | :--- | :--- | :--- |
| `SELECT` | `ACCESS SHARE` | No | No |
| `INSERT` / `UPDATE` / `DELETE` | `ROW EXCLUSIVE` | No | No |
| `VACUUM`, `ANALYZE`, `CREATE INDEX CONCURRENTLY`, `VALIDATE CONSTRAINT` | `SHARE UPDATE EXCLUSIVE` | No | No (blocks other DDL/vacuum) |
| `CREATE INDEX` (non-concurrent) | `SHARE` | No | **Yes** |
| `ADD FOREIGN KEY`, `CREATE TRIGGER` | `SHARE ROW EXCLUSIVE` (on both tables for an FK) | No | **Yes** |
| Most `ALTER TABLE` forms, `DROP`, `TRUNCATE`, `VACUUM FULL`, `REINDEX` (non-concurrent) | `ACCESS EXCLUSIVE` | **Yes** | **Yes** |

**The lock queue is the real hazard.** An `ALTER TABLE` that needs `ACCESS EXCLUSIVE` waits behind any open transaction that touched the table — and every later query, including plain `SELECT`s, queues *behind the waiting ALTER*. A metadata-only change that would take milliseconds becomes an outage because one analytics query was still running. Always bound the wait and retry:

```sql
SET lock_timeout = '3s';          -- give up rather than queue traffic behind us
SET statement_timeout = '15min';  -- generous, for the validation steps below

-- Fast: metadata-only on modern releases when the default is a constant.
ALTER TABLE orders ADD COLUMN source text DEFAULT 'web';

-- NOT NULL without a long exclusive lock: prove it with a validated CHECK first.
ALTER TABLE orders ADD CONSTRAINT orders_source_not_null CHECK (source IS NOT NULL) NOT VALID;
ALTER TABLE orders VALIDATE CONSTRAINT orders_source_not_null;   -- scans without blocking writes
ALTER TABLE orders ALTER COLUMN source SET NOT NULL;             -- uses the CHECK as proof, no scan
ALTER TABLE orders DROP CONSTRAINT orders_source_not_null;

-- Foreign key in two steps.
ALTER TABLE orders ADD CONSTRAINT orders_customer_fk
    FOREIGN KEY (customer_id) REFERENCES customers (id) NOT VALID;
ALTER TABLE orders VALIDATE CONSTRAINT orders_customer_fk;

-- Unique constraint from a concurrently built index.
CREATE UNIQUE INDEX CONCURRENTLY orders_external_ref_key ON orders (external_ref);
ALTER TABLE orders ADD CONSTRAINT orders_external_ref_key UNIQUE USING INDEX orders_external_ref_key;
```

`CREATE INDEX CONCURRENTLY` cannot run inside a transaction block, and if it fails it leaves an `INVALID` index that still costs writes: find it with `SELECT indexrelid::regclass FROM pg_index WHERE NOT indisvalid;`, drop it, and retry. Operations that still rewrite the table (most column type changes, adding a column with a volatile default) need the expand/contract approach in [`schema-migrations.md`](schema-migrations.md).

```sql
-- Who is blocking whom, right now.
SELECT blocked.pid AS blocked_pid, left(blocked.query, 60) AS blocked_query,
       blocking.pid AS blocking_pid, blocking.state, now() - blocking.xact_start AS blocking_xact_age,
       left(blocking.query, 60) AS blocking_query
FROM pg_stat_activity blocked
JOIN LATERAL unnest(pg_blocking_pids(blocked.pid)) AS b(pid) ON true
JOIN pg_stat_activity blocking ON blocking.pid = b.pid
WHERE blocked.wait_event_type = 'Lock';
```

---

## 9. Isolation Levels, Concurrency Patterns & Upserts

### 9.1 Isolation Levels and the Anomalies They Permit

| Level (PostgreSQL behaviour) | Snapshot taken | Non-repeatable read | Lost update | Write skew | Failure mode to handle |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `READ COMMITTED` (default; `READ UNCOMMITTED` behaves the same) | Per statement | Possible | Possible in read-modify-write code | Possible | None raised — anomalies are silent |
| `REPEATABLE READ` (snapshot isolation) | First statement of the transaction | Prevented (phantoms too) | Prevented — the second writer gets a serialization error | **Possible** | `SQLSTATE 40001`; retry the whole transaction |
| `SERIALIZABLE` (SSI) | As above, plus predicate tracking | Prevented | Prevented | Prevented | `40001` more often; retry the whole transaction |

**Lost update under `READ COMMITTED`** — two sessions both read `stock = 5`, both compute `4`, both write `4`. Three correct fixes, in order of preference:

```sql
-- 1. Make the write atomic and conditional; check the affected row count.
UPDATE inventory SET stock = stock - 1 WHERE sku = $1 AND stock >= 1;

-- 2. Optimistic concurrency for read-modify-write through an API (R-112).
UPDATE documents SET body = $2, version = version + 1
WHERE id = $1 AND version = $3;          -- 0 rows updated => someone else won; return 409

-- 3. Pessimistic row lock when the decision needs application logic between read and write.
BEGIN;
SELECT stock FROM inventory WHERE sku = $1 FOR UPDATE;
-- application decides
UPDATE inventory SET stock = $2 WHERE sku = $1;
COMMIT;
```

**Write skew** — the invariant spans rows neither transaction writes. Two doctors each check "at least two on call", each sees two, each removes themselves; both commit under `REPEATABLE READ` because they updated *different* rows. Fixes: run the transaction at `SERIALIZABLE` and retry on `40001`; or lock a common parent row (`SELECT ... FROM shifts WHERE id = $1 FOR UPDATE`) so the checks serialize; or express the invariant as a constraint (unique, exclusion) so the database rejects the second commit.

Retry rules: retry the *entire* transaction from `BEGIN`, re-reading everything; bound the attempts and add jittered backoff; never retry after the commit outcome is unknown unless the operation is idempotent. `SERIALIZABLE` only protects when every transaction participating in the invariant uses it.

### 9.2 Job Queue with `FOR UPDATE SKIP LOCKED`

```sql
CREATE TABLE jobs (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    queue       text        NOT NULL,
    payload     jsonb       NOT NULL,
    status      text        NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    priority    int         NOT NULL DEFAULT 0,
    run_at      timestamptz NOT NULL DEFAULT now(),
    attempts    int         NOT NULL DEFAULT 0,
    locked_by   text,
    locked_at   timestamptz
);
CREATE INDEX jobs_claim_idx ON jobs (queue, priority DESC, run_at) WHERE status = 'queued';

-- Claim a batch: concurrent workers skip rows another worker has locked instead of waiting.
WITH next AS (
    SELECT id FROM jobs
    WHERE queue = $1 AND status = 'queued' AND run_at <= now()
    ORDER BY priority DESC, run_at
    LIMIT 10
    FOR UPDATE SKIP LOCKED
)
UPDATE jobs j
SET status = 'running', locked_by = $2, locked_at = now(), attempts = j.attempts + 1
FROM next
WHERE j.id = next.id
RETURNING j.id, j.payload, j.attempts;

-- Reaper: return jobs whose worker died. The interval must exceed the longest legitimate job.
UPDATE jobs SET status = 'queued', locked_by = NULL, locked_at = NULL
WHERE status = 'running' AND locked_at < now() - interval '10 minutes';
```

Design notes: claim-and-commit (above) keeps transactions short but gives at-least-once delivery, so handlers must be idempotent. Holding the row lock for the whole job gives automatic release on crash but keeps a transaction open, which pins the vacuum horizon and occupies a pooled connection. The table churns heavily: give it aggressive per-table autovacuum settings and delete or partition away finished rows. This pattern works well until claim throughput is limited by a single table's write rate; at that point move to a dedicated broker.

### 9.3 Advisory Locks

Application-defined locks keyed by a 64-bit integer (or two 32-bit integers), with no row required.

```sql
-- Transaction-scoped: released automatically at COMMIT/ROLLBACK. Safe behind a transaction pooler.
BEGIN;
SELECT pg_advisory_xact_lock(hashtextextended('billing-close:' || $1, 0));
-- single-flight critical section for this tenant/period
COMMIT;

-- Non-blocking variant for "only one instance should run this cron".
SELECT pg_try_advisory_lock(727001) AS acquired;   -- session-scoped; release with pg_advisory_unlock
```

Rules: prefer the `_xact_` variants. Session-level advisory locks belong to the *server connection*, so behind PgBouncer transaction pooling the lock and the unlock can land on different connections — the lock then leaks until that server connection is recycled. Hash collisions between unrelated keys cause false contention, not incorrectness; namespace keys by purpose. Advisory locks are per database and are not replicated, so they do not coordinate across a failover.

### 9.4 Upsert Pitfalls

```sql
INSERT INTO account_balances (account_id, currency, balance)
VALUES ($1, $2, $3)
ON CONFLICT (account_id, currency)
DO UPDATE SET balance = account_balances.balance + EXCLUDED.balance,
              updated_at = now()
RETURNING balance;
```

- **A matching unique index is mandatory.** The conflict target is inferred from a unique index or constraint; for a partial unique index the target must repeat its predicate: `ON CONFLICT (email) WHERE deleted_at IS NULL`.
- **`DO NOTHING ... RETURNING` returns no row for a conflict.** Code that expects an id back gets nothing. Either follow with a `SELECT`, or use `DO UPDATE SET col = EXCLUDED.col` deliberately (accepting the row write).
- **Only the named constraint is handled.** A violation of a *different* unique index still raises an error.
- **One statement cannot upsert the same key twice.** A multi-row `VALUES` list with duplicate keys fails with "command cannot affect row a second time"; deduplicate the batch first.
- **Sequences advance on conflict.** Identity/serial values are consumed even when the insert loses, so heavy upsert traffic leaves gaps and can exhaust a 32-bit `integer` key. Use `bigint`.
- **Deadlocks in batches.** Two transactions upserting overlapping key sets in different orders can deadlock; sort each batch by key.
- **A no-op update is still a write.** `DO UPDATE` creates a new tuple and WAL even if values are unchanged; add `WHERE target.col IS DISTINCT FROM EXCLUDED.col` to skip it.
- `MERGE` (available on newer releases) is more expressive but does not give the same concurrent-insert guarantee as `ON CONFLICT`; under concurrency it can still raise a unique violation.

---

## 10. Partitioning, Row-Level Security & JSONB

### 10.1 Declarative Partitioning

Partition when you need to **drop data by range cheaply** (retention), keep indexes and vacuum work bounded per chunk, or guarantee pruning on a key that nearly every query supplies. Do not partition merely because a table is large: a well-indexed table of hundreds of millions of rows is routine, and partitioning adds constraints on keys and planning overhead.

```sql
CREATE TABLE events (
    id          bigint GENERATED ALWAYS AS IDENTITY,
    tenant_id   uuid        NOT NULL,
    occurred_at timestamptz NOT NULL,
    payload     jsonb       NOT NULL,
    PRIMARY KEY (id, occurred_at)            -- unique keys must include the partition key
) PARTITION BY RANGE (occurred_at);

CREATE TABLE events_2030_01 PARTITION OF events
    FOR VALUES FROM ('2030-01-01') TO ('2030-02-01');
CREATE INDEX ON events (tenant_id, occurred_at DESC);   -- cascades to every partition

-- Retention: detach, then drop. No row-by-row DELETE, no bloat.
ALTER TABLE events DETACH PARTITION events_2030_01 CONCURRENTLY;
DROP TABLE events_2030_01;
```

Rules: every primary key and unique constraint must contain the partition key, so global uniqueness on `id` alone is not enforceable. Queries that omit the partition key scan every partition. Create future partitions ahead of time (a scheduled job or `pg_partman`) — an insert with no matching partition fails unless a default partition exists, and a populated default partition makes adding new partitions slow because it must be scanned. Keep partition counts in the tens to low hundreds; thousands inflate planning time and lock-table usage.

### 10.2 Row-Level Security (RLS)

```sql
ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices FORCE ROW LEVEL SECURITY;      -- apply to the table owner too

CREATE POLICY tenant_isolation ON invoices
    USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
    WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

-- Per request, inside the transaction (transaction-local, so safe with pooling):
-- SELECT set_config('app.tenant_id', $1, true);
```

- Superusers and roles with `BYPASSRLS` ignore policies, and the table owner does too unless `FORCE` is set. The application must connect as a dedicated non-owner role (R-067).
- When the setting is absent, `current_setting(..., true)` returns `NULL`, the comparison is not true, and no rows are visible — the policy fails closed.
- `USING` filters rows read (and rows targeted by `UPDATE`/`DELETE`); `WITH CHECK` validates rows written. Omitting `WITH CHECK` on a policy that has `USING` reuses the `USING` expression, but write it explicitly.
- Policies are extra predicates: lead tenant-scoped indexes with `tenant_id`, and confirm with `EXPLAIN` under the application role, not as a superuser.
- Views execute with their owner's privileges by default and can bypass RLS; on releases that support it create them `WITH (security_invoker = true)`.

The full tenancy decision (shared schema vs schema-per-tenant vs database-per-tenant) is in [`data-modeling-multitenancy.md`](data-modeling-multitenancy.md).

### 10.3 JSONB Usage Rules

1. **Columns for anything you filter, join, sort, constrain or aggregate on; JSONB for genuinely variable attributes** (integration payloads, user-defined fields, sparse settings). A JSONB key has no type, no `NOT NULL`, no foreign key, and the planner has almost no statistics about it, so selectivity estimates for JSONB predicates are crude.
2. **Updating one key rewrites the whole value.** Large documents that change frequently generate WAL and TOAST churn; split hot fields out.
3. **Index by access pattern.** Containment across arbitrary keys: GIN (`jsonb_path_ops` if only `@>`). One hot key: a B-tree expression index, or a generated column.
4. **Constrain the shape you depend on.**

```sql
ALTER TABLE integrations
    ADD CONSTRAINT settings_is_object CHECK (jsonb_typeof(settings) = 'object'),
    ADD CONSTRAINT settings_has_region CHECK (settings ? 'region');

-- Promote a hot key to a typed, indexable column without changing writers.
ALTER TABLE integrations
    ADD COLUMN region text GENERATED ALWAYS AS (settings ->> 'region') STORED;
CREATE INDEX CONCURRENTLY idx_integrations_region ON integrations (region);

-- Containment uses the GIN index; ->> equality does not (it needs the expression/generated column).
SELECT id FROM integrations WHERE settings @> '{"features": {"sso": true}}';
```

Use `jsonb`, not `json`, unless you must preserve exact input text (key order, duplicates, whitespace).

---

## 11. Diagnostics Quick Reference

| Question | Where to look |
| :--- | :--- |
| What is running / waiting right now? | `pg_stat_activity` (`state`, `wait_event_type`, `wait_event`, `xact_start`) |
| Who blocks whom? | `pg_blocking_pids(pid)` — query in section 8 |
| Which statements cost the most overall? | `pg_stat_statements` — section 12 |
| Is a table being scanned sequentially too often? | `pg_stat_user_tables.seq_scan`, `seq_tup_read` vs `idx_scan` |
| Is an index used? | `pg_stat_user_indexes.idx_scan` — query in section 3.3 |
| Is vacuum keeping up? | Section 5.1 queries; `pg_stat_progress_vacuum` for a running vacuum |
| How far along is a long index build? | `pg_stat_progress_create_index` |
| How far behind are replicas? | `pg_stat_replication` — see [`backup-recovery-replication.md`](backup-recovery-replication.md) |

---

## 12. The `pg_stat_statements` Workflow

Tune from aggregate evidence, not from the one slow query someone noticed.

```sql
-- Once: add pg_stat_statements to shared_preload_libraries (restart), then
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

-- 1. Rank by total time: a 2 ms query called 50,000 times a minute outweighs a 3 s nightly report.
SELECT queryid, calls,
       round(total_exec_time::numeric, 0)                         AS total_ms,
       round(mean_exec_time::numeric, 2)                          AS mean_ms,
       round((100 * total_exec_time / sum(total_exec_time) OVER ())::numeric, 1) AS pct_of_total,
       rows / greatest(calls, 1)                                  AS rows_per_call,
       shared_blks_read / greatest(calls, 1)                      AS blks_read_per_call,
       temp_blks_written,
       left(query, 100)                                           AS query
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 15;
```

1. **Rank** by `total_exec_time`; also scan the top by `calls` (N+1 patterns show as huge call counts with one row per call) and by `temp_blks_written` (sorts/hashes spilling to disk).
2. **Reproduce** the top entry with representative parameters under `EXPLAIN (ANALYZE, BUFFERS)`. The view stores normalized text (`$1`), so take real parameter values from application logs or `auto_explain` (`auto_explain.log_min_duration` with `log_analyze` on a sample).
3. **Hypothesize one change** using the table in 4.2: an index, a rewrite, fresher statistics, or removing the query entirely (caching, batching).
4. **Apply and compare** the same `queryid` over an equivalent traffic window. Snapshot the view into a table on a schedule, or call `SELECT pg_stat_statements_reset();` right after deploying so before/after are not mixed.
5. **Record** the plan before and after in the pull request. A tuning change with no measurement is a guess.

Column names differ slightly across major versions (older servers expose `total_time` instead of `total_exec_time`); check `\d pg_stat_statements` on your server.

---

## 13. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Unindexed Foreign Keys** | Creating `REFERENCES` without index (PostgreSQL does not create one on the referencing side) | Full table scans during cascades and child lookups; parent deletes hold locks while scanning | Explicitly index all foreign key columns |
| **Random UUIDv4 Primary Keys** | Inserting non-monotonic UUIDv4 into huge B-Trees | Random page splits, poor buffer cache hit ratio, extra full-page WAL writes | Use time-ordered UUIDv7 (native `uuidv7()` where available, otherwise application-generated) or `BIGINT GENERATED ALWAYS AS IDENTITY` |
| **Massive Offset Pagination** | `OFFSET 500000 LIMIT 20` | Database scans 500,020 rows, wasting memory and CPU | Use Keyset (cursor) pagination: `WHERE id > :last_id ORDER BY id LIMIT 20` |
| **DDL Table Locking in Peak Hours** | Running `ALTER TABLE ADD COLUMN ...` with volatile defaults or non-concurrent index | Exclusive table lock queues all web requests behind it | Use `CREATE INDEX CONCURRENTLY`, lock timeouts (`lock_timeout = '3s'`), and expand/contract migrations |
| **Idle in Transaction Connections** | Unclosed transactions held by application threads | Prevents autovacuum from cleaning dead tuples; leads to freeze risk | Set `idle_in_transaction_session_timeout = '60s'` |
| **Read-Modify-Write Without Protection** | Reading a value, computing in the app, writing it back at `READ COMMITTED` | Silent lost updates under concurrency | Atomic conditional `UPDATE`, version column, or `SELECT ... FOR UPDATE` (9.1) |
| **`NOT IN (subquery)` With Nullable Column** | SQL three-valued logic: one `NULL` makes the predicate never true | Query silently returns zero rows; also plans poorly | `NOT EXISTS (...)` |
| **`timestamp` Without Time Zone** | Storing local wall-clock time | Ambiguous instants around DST changes; wrong comparisons across regions | `timestamptz` everywhere; convert at the presentation edge |
| **Large Global `work_mem`** | Treating it as a per-connection budget | Memory exhaustion under concurrent complex queries | Low global value; raise per role or per session |
| **Everything in JSONB** | Avoiding migrations | No constraints, poor estimates, whole-document rewrites | Columns for queried fields; JSONB for variable remainder (10.3) |
| **Session Advisory Locks Behind a Transaction Pooler** | Lock owned by a server connection the client no longer holds | Lock leaks; unrelated clients blocked | `pg_advisory_xact_lock` (9.3) |

---

## 14. Verification Checklist & Production Audit

- [ ] All foreign keys have explicit supporting B-Tree indexes.
- [ ] Primary keys use monotonic `BIGINT` identity or time-ordered UUIDv7 (avoid random UUIDv4 on high-write tables).
- [ ] Large tables with append-only timeseries data use BRIN indexes or range partitioning.
- [ ] No `SELECT *` appears in latency-sensitive application queries.
- [ ] Autovacuum scale factors are calibrated per large table; dead-tuple and XID-age queries (5.1, 5.2) are wired to alerts.
- [ ] `EXPLAIN (ANALYZE, BUFFERS)` output for critical queries is recorded, shows no unexpected `Rows Removed by Filter`, disk sorts, or row-estimate errors of an order of magnitude.
- [ ] Table alterations on live production systems use `CREATE INDEX CONCURRENTLY`, `NOT VALID` + `VALIDATE`, and strict `lock_timeout`.
- [ ] No invalid indexes exist (`pg_index.indisvalid`), and never-scanned indexes are reviewed for removal.
- [ ] Application roles carry `statement_timeout` and `idle_in_transaction_session_timeout`; migration roles carry `lock_timeout`.
- [ ] Read-modify-write paths use atomic updates, version checks, or row locks; `SERIALIZABLE`/`REPEATABLE READ` transactions retry on `40001`.
- [ ] Upsert statements name a conflict target backed by a unique index and deduplicate batches.
- [ ] Tenant-scoped tables have RLS enabled *and forced*, and the application connects as a non-owner role without `BYPASSRLS`.
- [ ] `pg_stat_statements` is installed and the top statements by total time are reviewed on a schedule.
- [ ] No inactive replication slots or stale prepared transactions are retaining WAL or pinning the vacuum horizon.

<!-- devskill:eof path=sections/database/postgresql-mastery.md read-check=375a47 -->
