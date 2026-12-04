# 🔌 Enterprise Database Connection Pooling Architecture & Sizing

> **Standard Identifier**: `SEC-DATABASE-POOLING-001`  
> **Status**: Active / Production Standard  
> **Target Audience**: Database Administrators, Backend Architects, Infrastructure Engineers  
> **Classification**: Level 4 Core Systems Knowledge Base  
> **Version Policy**: Evergreen — pooler and driver option names and defaults change between releases; verify against the versions you deploy (`R-281`, `R-282`).  
> **Governing Rules**: **R-044**, **R-050**, **R-059**, **R-111**, **R-147**, **R-242**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *In PostgreSQL, a connection is a dedicated OS process with its own memory and scheduling cost. Oversizing connections degrades performance; undersizing induces connection starvation. Effective pooling with PgBouncer or HikariCP is mandatory for high-throughput production workloads.*

Many development teams mistakenly assume that handling 1,000 concurrent web requests requires 1,000 database connections. In reality, a database can only execute queries as fast as its CPU cores and storage allow. Running hundreds of *active* PostgreSQL backends on a few dozen cores produces context switching, lock contention, and cascading timeouts rather than more throughput.

Per-connection memory is not a fixed number: an idle backend costs a few megabytes, and it grows with catalog/plan caches (many tables, many prepared statements) and with `work_mem` allocations during queries. Budget from measurement on your own workload rather than a rule-of-thumb figure.

This guide codifies connection pool sizing reasoning, PgBouncer architectures, application-level pool tuning across stacks, the timeout hierarchy, serverless pooling, and exhaustion diagnostics.

---

## 2. Connection Pool Architectures & Sizing Mathematics

```
   ┌─────────────────────────────────────────────────────────┐
   │            50x API / Worker Pods (Node/Go/Python)       │
   │            (Up to 2,000 concurrent client threads)      │
   └────────────────────────────┬────────────────────────────┘
                                │ Client Connections
                                ▼
   ┌─────────────────────────────────────────────────────────┐
   │          PgBouncer Layer (Transaction Pooling Mode)     │
   │          Accepts 2,000 clients -> Multiplexes to 50     │
   └────────────────────────────┬────────────────────────────┘
                                │ Server Connections (50 max)
                                ▼
   ┌─────────────────────────────────────────────────────────┐
   │           PostgreSQL Primary Instance (16 vCPU)         │
   │           max_connections = 60                          │
   └─────────────────────────────────────────────────────────┘
```

### The Sizing Formula
A widely used starting heuristic, published on the PostgreSQL wiki and popularised by HikariCP's pool-sizing notes, for the number of *actively working* connections is:

$$\text{Optimal Connections} = ((\text{Core Count} \times 2) + \text{Effective Spindle Count})$$

*Example*: For a 16-vCPU database instance attached to fast NVMe SSD storage (effective spindle count $\approx 1$):
$$\text{Pool Size} = ((16 \times 2) + 1) = 33 \text{ connections}$$

It is a heuristic, not a law: the "× 2" assumes backends spend roughly half their time waiting on I/O. A fully cached, CPU-bound workload peaks nearer the core count; a workload dominated by slow network storage tolerates more. Treat the result as the first value to load-test, then move it while watching throughput and p99 latency.

### 2.1 Reasoning From Demand (Little's Law)

The formula bounds what the database can *usefully run*. What the application *needs* follows from arithmetic:

$$\text{Connections in use} \approx \text{Transactions per second} \times \text{Mean time a connection is held}$$

*Example*: 2,000 transactions/s, each holding a connection for 5 ms, keeps about $2000 \times 0.005 = 10$ connections busy on average. Allow headroom for bursts (two to three times the mean is a reasonable first guess) and the requirement is still below the 33 the database can serve. If the same arithmetic yields 400, the problem is the hold time — a slow query, or a connection held across an HTTP call — and no pool setting will fix it.

### 2.2 Budgeting Across the Whole Fleet

Every limit must be consistent with the one below it:

| Layer | Constraint | Worked example |
| :--- | :--- | :--- |
| PostgreSQL | `max_connections` ≥ pooler server connections + replication + admin/monitoring + `superuser_reserved_connections` | 40 (pool) + 5 (reserve pool) + 5 (replicas, backups) + 7 (admin, exporters) + 3 (reserved) = 60 |
| PgBouncer | `default_pool_size` per (database, user) pair; `max_db_connections` caps the sum across users | 40 for the app role, hard cap 50 |
| PgBouncer clients | `max_client_conn` ≥ app instances × app pool `max` (include surge pods during rollouts and the autoscaler maximum) | 100 pods × 20 = 2,000 → `max_client_conn = 5000` leaves room |
| App pool (direct to Postgres, no pooler) | instances × pool `max` ≤ `max_connections` − reserved | 6 instances × 8 = 48 ≤ 50 |

The common failure: the per-instance pool was sized when there were four instances, the autoscaler now runs forty, and a deploy doubles that momentarily. Size against the *maximum* instance count including rollout surge.

### 2.3 When Do You Need an External Pooler?

| Situation | Recommendation |
| :--- | :--- |
| A handful of long-lived app instances, total pool ≤ what Postgres can serve | App-side pool only. An extra hop adds latency and a failure point for no gain. |
| Many instances / autoscaling / process-per-worker runtimes (PHP, Ruby/Python prefork) | PgBouncer (or equivalent) in transaction mode. |
| Serverless or edge functions | Managed pooler or HTTP-based driver (section 4.4); never direct connections per invocation. |
| Application depends on session state (`LISTEN`, session advisory locks, temp tables) | Session-mode pool for that component, or a direct connection reserved for it; transaction mode for the rest. |
| Multi-tenant with per-tenant database users | Watch pool multiplication: pools are per (database, user), so 500 users × `default_pool_size` can exceed `max_connections`. Cap with `max_db_connections`. |

---

## 3. Pooling Modes: Session vs Transaction vs Statement

| Pooling Mode | Connection Bound | Prepared Statements Supported | Temp Tables Supported | SET Commands Supported | Best Suited For |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Session Pooling** | Entire client session lifetime | Yes | Yes | Yes | Long-running legacy apps, administrative consoles |
| **Transaction Pooling** | Duration of single transaction (`BEGIN` ... `COMMIT`) | Protocol-level only, with pooler support enabled; SQL `PREPARE` no | Only `ON COMMIT DROP` inside one transaction | Only `SET LOCAL` / `set_config(..., true)` inside a transaction | High-throughput web APIs, microservices (Recommended) |
| **Statement Pooling** | Single SQL statement | No | No | No | Autocommit-only workloads; multi-statement transactions are rejected |

> [!CAUTION]
> PgBouncer's built-in default is `session`; `transaction` must be configured explicitly and is the mode that provides real multiplexing. In **Transaction Pooling Mode**, consecutive transactions from one client may run on different server connections, so anything that lives on the *session* is lost or, worse, inherited by another client.

### 3.1 What Breaks in Transaction Mode (and the Replacement)

| Feature | Why it breaks | What to do instead |
| :--- | :--- | :--- |
| Session `SET search_path`, `SET statement_timeout`, `SET ROLE` | The setting stays on the server connection and applies to whichever client gets it next | `SET LOCAL` or `SELECT set_config(name, value, true)` inside the transaction; or per-role defaults via `ALTER ROLE ... SET` |
| Protocol-level prepared statements (what most drivers use implicitly) | The statement was prepared on a different server connection: `prepared statement "S_1" does not exist` | Enable the pooler's prepared-statement tracking (PgBouncer: `max_prepared_statements` > 0 on versions that support it), or disable driver-side statement caching |
| SQL-level `PREPARE` / `EXECUTE` / `DEALLOCATE` | Not tracked by the pooler | Use protocol-level prepares or plain parameterized queries |
| Session advisory locks (`pg_advisory_lock`) | Lock belongs to the server connection; unlock may hit another one | `pg_advisory_xact_lock` |
| `LISTEN` | Notifications are delivered to the server connection, which the client no longer holds | A dedicated direct (or session-mode) connection for the listener. `NOTIFY` itself is fine in transaction mode |
| Temporary tables | Session-scoped object on a connection you will not get back | `CREATE TEMP TABLE ... ON COMMIT DROP` within one transaction, or an unlogged/regular table |
| `WITH HOLD` cursors | Outlive the transaction on a specific connection | Keyset pagination; or fetch within one transaction |
| Session-level RLS context (`SET app.tenant_id = ...`) | Tenant id leaks to the next client — a cross-tenant data exposure | `SELECT set_config('app.tenant_id', $1, true)` inside the transaction |

Driver switches when the pooler cannot track prepared statements: asyncpg `statement_cache_size=0`; psycopg 3 `prepare_threshold=None`; JDBC `prepareThreshold=0`; Prisma `?pgbouncer=true` on the connection string. Verify each against the driver version in use.

A useful test: run the integration suite against PgBouncer with `default_pool_size = 1` *and again* with a larger pool under concurrency. Size 1 hides cross-connection bugs (state always comes back); the concurrent run exposes them.

---

## 4. Production Configurations

### 4.1 Production `pgbouncer.ini`
```ini
[databases]
* = host=127.0.0.1 port=5432 auth_user=pgbouncer

[pgbouncer]
logfile = /var/log/postgresql/pgbouncer.log
pidfile = /var/run/postgresql/pgbouncer.pid
listen_addr = *
listen_port = 6432
auth_type = scram-sha-256
auth_file = /etc/pgbouncer/userlist.txt

# Connection Limits
max_client_conn = 5000       ; Max incoming client connections from app pods
default_pool_size = 40       ; Max server connections to Postgres per DB/user
min_pool_size = 10           ; Minimum warm connections maintained
reserve_pool_size = 5        ; Emergency buffer when pool is exhausted
reserve_pool_timeout = 5.0   ; Wait 5s before drawing from reserve pool
max_db_connections = 60      ; Hard ceiling on PostgreSQL server connections

# Pooling Mode
pool_mode = transaction
max_prepared_statements = 200   ; Track protocol-level prepared statements (needs a version that supports it)

# Timeouts & Health Checks
server_idle_timeout = 600.0
server_lifetime = 3600.0        ; Recycle server connections so config/DNS/failover changes take effect
server_connect_timeout = 15.0
server_login_retry = 1.0
query_timeout = 30.0         ; Abort queries taking longer than 30s
query_wait_timeout = 10.0    ; Fail clients that waited this long for a server connection
idle_transaction_timeout = 60.0 ; Kill abandoned uncommitted transactions
client_idle_timeout = 0
client_login_timeout = 60.0
```

Notes on the values: `max_client_conn` needs a matching file-descriptor limit (`ulimit -n`) for the PgBouncer process — roughly client plus server connections plus a margin. `query_wait_timeout` is the queue bound: without it clients wait for the pooler's default, which is far longer than most request deadlines. `query_timeout` is a blunt backstop; prefer PostgreSQL's `statement_timeout` per role, which cancels cleanly, and set PgBouncer's slightly higher. PgBouncer is single-threaded: one process saturates one core, so at high connection rates run several processes behind `so_reuseport` or several instances behind a load balancer, and watch its CPU as a first-class metric. TLS on both client and server sides (`client_tls_sslmode`, `server_tls_sslmode`) is required when the pooler is not on the database host.

### 4.2 Application Client Configuration (Node.js / TypeScript `pg` + `pg-pool`)
```typescript
import { Pool, PoolClient, PoolConfig } from "pg";

const poolConfig: PoolConfig = {
  host: process.env.DB_HOST || "localhost",
  port: parseInt(process.env.DB_PORT || "6432", 10), // Point to PgBouncer port
  user: process.env.DB_USER,
  password: process.env.DB_PASSWORD,
  database: process.env.DB_NAME,
  
  // Application pool configuration when connecting through PgBouncer
  max: 20,                       // Max connections per container pod
  idleTimeoutMillis: 30000,      // Close connection after 30s idle
  connectionTimeoutMillis: 5000, // Error out if connection cannot be acquired in 5s
  maxUses: 7500,                 // Cycle connections periodically so load rebalances after failover/scale-out
  statement_timeout: 10000,      // Server-side cancel for runaway statements (ms)
  idle_in_transaction_session_timeout: 30000,
};

export const dbPool = new Pool(poolConfig);

dbPool.on("error", (err) => {
  console.error("[Database Pool Error] Unexpected error on idle client:", err);
});

// Always release, even on error (R-059). Prefer this helper over manual connect()/release().
export async function withTransaction<T>(work: (client: PoolClient) => Promise<T>): Promise<T> {
  const client = await dbPool.connect();
  try {
    await client.query("BEGIN");
    const result = await work(client);
    await client.query("COMMIT");
    return result;
  } catch (err) {
    await client.query("ROLLBACK");
    throw err;
  } finally {
    client.release();
  }
}
```

Startup parameters such as `statement_timeout` sent in the connection packet are only accepted by PgBouncer if listed in `ignore_startup_parameters` or tracked by the pooler; when in doubt set them with `ALTER ROLE app_rw SET statement_timeout = '10s'` on the server so they apply regardless of the path.

### 4.3 Application Pools in Other Stacks

**Java — HikariCP** (`application.yaml`, Spring Boot):

```yaml
spring:
  datasource:
    hikari:
      maximum-pool-size: 10        # fixed-size pool: leave minimum-idle unset so it equals the maximum
      connection-timeout: 3000     # ms to wait for a connection before failing the request
      max-lifetime: 1500000        # 25 min; keep below any firewall/pooler/server connection lifetime
      keepalive-time: 120000       # ping idle connections so NAT/LB idle timers do not drop them silently
      leak-detection-threshold: 20000  # log a stack trace when a connection is held longer than 20 s
```

**Python — SQLAlchemy 2.x with psycopg 3**:

```python
import os

from sqlalchemy import create_engine, text

engine = create_engine(
    os.environ["DATABASE_URL"],          # postgresql+psycopg://user:pass@pgbouncer:6432/app
    pool_size=5,                         # steady-state connections per process
    max_overflow=5,                      # temporary extras under burst; hard cap = pool_size + max_overflow
    pool_timeout=3,                      # seconds to wait for a connection before raising
    pool_recycle=1500,                   # seconds; below server_lifetime / LB idle limits
    pool_pre_ping=True,                  # validate on checkout; survives failover and idle drops
    connect_args={
        "connect_timeout": 5,
        "prepare_threshold": None,       # disable server-side prepares if the pooler does not track them
        "options": "-c statement_timeout=10000 -c idle_in_transaction_session_timeout=30000",
    },
)


def fetch_order_total(order_id: int) -> int | None:
    with engine.begin() as conn:         # commits or rolls back, then returns the connection
        row = conn.execute(
            text("SELECT total_cents FROM orders WHERE id = :id"), {"id": order_id}
        ).one_or_none()
        return row.total_cents if row else None
```

With a prefork server (gunicorn, uWSGI) the pool is *per worker process*: 8 workers × (5 + 5) = 80 potential connections per host. Create the engine after the fork, never before, or child processes share sockets.

**Go — `database/sql`** (the same reasoning applies to `pgxpool`):

```go
package storage

import (
	"context"
	"database/sql"
	"time"

	_ "github.com/jackc/pgx/v5/stdlib"
)

func Open(ctx context.Context, dsn string) (*sql.DB, error) {
	db, err := sql.Open("pgx", dsn)
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(10)                  // default is unlimited: always set it
	db.SetMaxIdleConns(10)                  // equal to max open to avoid connect/close churn
	db.SetConnMaxLifetime(25 * time.Minute) // below pooler/server lifetime
	db.SetConnMaxIdleTime(5 * time.Minute)

	pingCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	if err := db.PingContext(pingCtx); err != nil {
		return nil, err
	}
	return db, nil
}
```

In Go, pool acquisition honours the context deadline, so every query must be called with a context carrying the request deadline (`QueryContext`, `ExecContext`); a background context waits indefinitely.

### 4.4 Serverless & Edge Pooling

Functions scale by adding instances, each with its own pool, and frozen instances keep sockets open without using them. The database sees connection count proportional to *concurrency*, not load.

| Runtime constraint | Approach |
| :--- | :--- |
| One request per instance (classic function-as-a-service) | App pool `max = 1`, created outside the handler so warm invocations reuse it; all instances connect to a pooler in transaction mode. Total client connections = peak concurrency, so set the pooler's client limit from the platform's concurrency cap. |
| Managed database proxy (for example a cloud provider's RDS-style proxy) | Works without code change, but session state causes *pinning*: the proxy holds a server connection for that client until it disconnects, silently removing the multiplexing. Monitor the proxy's pinned-session metric. |
| Edge runtimes without raw TCP, or with very short lifetimes | HTTP/WebSocket database drivers or a regional connection-caching service offered by the platform or database vendor. Each query is a stateless request; interactive transactions may be limited or cost extra round trips. |
| High fan-out bursts | Cap function concurrency at the platform level. A pooler queues clients; it does not make the database faster, and an unbounded queue just converts a spike into timeouts. |

Close or idle-out connections quickly in functions (`idleTimeoutMillis` of a few seconds) so frozen instances do not hold pooler slots, and never run schema migrations through the transaction-mode pooler if the migration tool uses session advisory locks — give it a direct connection.

---

## 5. Security & Operational Diagnostics

### 5.0 The Timeout Hierarchy

Timeouts must nest so that the innermost fires first and the caller always gets an answer before its own deadline. Values are illustrative starting points; the ordering is the rule.

| # | Timeout | Where set | Example | Must be |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `lock_timeout` | Postgres role/session | 2 s | < statement timeout |
| 2 | `statement_timeout` | Postgres role | 5 s | < request deadline minus acquire time |
| 3 | Pool acquire timeout (`connectionTimeoutMillis`, `connection-timeout`, `pool_timeout`) | App pool | 3 s | Small: waiting longer rarely helps and hides saturation |
| 4 | Pooler queue (`query_wait_timeout`) | PgBouncer | 10 s | ≥ app acquire timeout so the app fails first with a clear error |
| 5 | Request deadline | App server / gateway | 10 s | > 2 + 3 |
| 6 | Upstream proxy / load balancer timeout | Edge | 15 s | > request deadline |
| 7 | `idle_in_transaction_session_timeout` | Postgres role | 30 s | > longest legitimate gap between statements in a transaction |
| 8 | Connection max lifetime | App pool | 25 min | < pooler `server_lifetime` and < any network idle cutoff |
| 9 | TCP connect timeout + keepalives | Driver / OS | 5 s connect | Detects dead peers after failover instead of hanging on a half-open socket |

If (3) is longer than (5), requests die at the gateway while still queued for a connection, and the application logs show nothing useful. If (2) is missing, a cancelled HTTP request leaves its query running and its connection occupied.

### 5.1 Monitoring Connection Saturation & Leaks
Execute diagnostic queries to detect leaked connections holding locks:

```sql
-- Find active vs idle connections in transaction
SELECT 
    pid, 
    usename, 
    client_addr, 
    state, 
    now() - state_change AS duration, 
    query 
FROM pg_stat_activity 
WHERE state = 'idle in transaction'
ORDER BY duration DESC;

-- Terminate rogue connection blocking transactions > 5 minutes
SELECT pg_terminate_backend(pid) 
FROM pg_stat_activity 
WHERE state = 'idle in transaction' 
  AND now() - state_change > interval '5 minutes';
```

### 5.2 Diagnosing Pool Exhaustion

Symptom: "timeout acquiring connection" / "remaining connection slots are reserved" / rising p99 with a flat database CPU. Work from the outside in.

```sql
-- 1. What are the server connections doing?
SELECT state, wait_event_type, wait_event, count(*)
FROM pg_stat_activity
WHERE backend_type = 'client backend'
GROUP BY 1, 2, 3
ORDER BY count(*) DESC;

-- 2. Headroom against the hard limit.
SELECT count(*) AS used,
       current_setting('max_connections')::int AS max_connections
FROM pg_stat_activity;
```

```text
-- 3. On the PgBouncer admin console (psql -p 6432 pgbouncer):
SHOW POOLS;    -- cl_waiting > 0 and maxwait climbing = clients queued for a server connection
SHOW STATS;    -- avg_xact_time vs avg_query_time: a large gap means time spent idle inside transactions
SHOW SERVERS;  -- which server connections are active and for how long
```

| Observation | Diagnosis | Fix |
| :--- | :--- | :--- |
| Most backends `idle in transaction` | Connection held while the app does something else (HTTP call, queue publish, slow serialization) or a transaction was never closed | Move external calls outside the transaction; ensure release in `finally`; enable leak detection |
| Most backends `active` with `wait_event_type = Lock` | Lock pile-up behind one blocker (often DDL or a long transaction) | Find the head blocker with `pg_blocking_pids`; add `lock_timeout` to DDL |
| Most backends `active` on CPU/IO, a few distinct queries | Slow query consuming hold time | `pg_stat_statements`, fix the query ([`postgresql-mastery.md`](postgresql-mastery.md)) |
| Backends mostly `idle`, app still times out acquiring | App-side pool too small for its concurrency, or leak in the app (connections checked out but unused) | Check app pool metrics: in-use, idle, pending waiters |
| `cl_waiting` high, server connections all `active` | Demand exceeds the pool; database is the bottleneck | Reduce hold time first; raise pool only if the database has CPU/IO headroom |
| Exhaustion appears only during deploys | Old and new instances overlap; pools double | Budget for surge (2.2); shut pools down on `SIGTERM` before exit |
| Sudden errors after a database failover | Pools hold dead sockets | Pre-ping/validation, TCP keepalives, bounded max lifetime |

Raising pool sizes is the last step, not the first: it increases concurrent work on a database that is already slow and usually makes latency worse. Export pool metrics (in-use, idle, pending acquires, acquire wait time) from every application instance; acquire wait time is the earliest saturation signal and should alert well before errors begin.

### 5.3 Security Notes

- Use `auth_type = scram-sha-256` end to end; with `auth_query`, the lookup role needs access to password hashes only through a `SECURITY DEFINER` function, not broad catalog rights (R-067).
- The pooler sees every query in plaintext: place it inside the same trust boundary as the database, enable TLS on both legs, and restrict the admin console (`admin_users`, `stats_users`) to local or tightly scoped access.
- Database credentials come from the environment or a secret manager, never from the image or repository (R-064). Rotating a password requires updating the pooler's auth source as well as the application.
- Keep one database role per service so `pg_stat_activity`, per-role timeouts and per-user pool limits can attribute and contain load.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Max Connections Set to 2000 in postgresql.conf** | Attempting to solve connection errors by raising server limits | Memory pressure and OOM risk; throughput falls as active backends outnumber cores | Keep `max_connections` modest (low hundreds at most); place PgBouncer in front |
| **Unclosed Leaked Connections** | Missing `try ... finally { client.release() }` | Pool starvation; app stops serving requests once the pool drains | Always use automated pool checkout helpers or ORM transaction scopes |
| **Session State in Transaction Mode** | Using `SET search_path` or temp tables inside PgBouncer transaction mode | State leaks into subsequent queries run by completely different users | Use `SET LOCAL` / `set_config(..., true)`, explicit table qualification (`schema.table`), or a session pool |
| **Overly Long Connection Timeouts** | Setting connection timeout to 60s | Web requests hang for 60s, exhausting upstream reverse proxy (Nginx) workers | Fail fast: 3–5 second connection timeout |
| **External I/O Inside a Transaction** | Calling a payment API or publishing to a broker between `BEGIN` and `COMMIT` | Connection hold time becomes the remote service's latency; one slow dependency drains the pool | Do remote calls before or after the transaction; use an outbox for publish-after-commit |
| **Pool Per Request / Per Module** | Constructing a new pool object in a handler or in several modules | Connection count multiplies invisibly; connect storms | One pool per process, created at startup, injected |
| **Sizing for Average Instance Count** | Ignoring autoscaler maximum and rollout surge | Exhaustion exactly during traffic peaks and deploys | Budget table in 2.2 |
| **Pooler on Top of Pooler With Mismatched Limits** | App pool `max` × instances > pooler client limit, or pooler pool > `max_connections` | Errors surface at the wrong layer with misleading messages | Make every layer's limit consistent top to bottom |
| **Migrations Through the Transaction Pooler** | Tool relies on session advisory locks or session `SET` | Concurrent migrations run without mutual exclusion; lock leaks | Direct connection for migrations |
| **No Validation After Failover** | Pool trusts sockets forever | First requests after failover fail until each dead connection is discovered | Pre-ping or keepalive, bounded lifetime |

---

## 7. Verification Checklist & Production Audit

- [ ] PostgreSQL `max_connections` is derived from the budget in 2.2 (pool + reserve + replication + admin), not raised to silence errors.
- [ ] PgBouncer is deployed between stateless app tiers and PostgreSQL in `transaction` pooling mode, with `pool_mode` set explicitly.
- [ ] `idle_transaction_timeout` (pooler) and `idle_in_transaction_session_timeout` (server) are configured to prevent abandoned transactions from holding locks.
- [ ] Application client pool specifies an acquire timeout (< 5000ms), a maximum size, and a connection lifetime/recycle bound.
- [ ] Instances × per-instance pool maximum (at autoscaler maximum plus rollout surge) fits within the pooler's `max_client_conn`.
- [ ] No session-scoped feature (session `SET`, `LISTEN`, session advisory locks, temp tables, SQL `PREPARE`) is used through the transaction-mode pool; prepared-statement handling is configured on the pooler or disabled in the driver.
- [ ] Timeouts nest as in 5.0: lock < statement < request deadline < proxy timeout, and acquire timeout < request deadline.
- [ ] Metric alarms monitor `pg_stat_database.numbackends` (alert at a chosen fraction of capacity, 80% is a common starting point), PgBouncer `cl_waiting`/`maxwait`, and app-side acquire wait time.
- [ ] Unclosed connection leaks are caught via integration test assertions verifying pool cleanups, and leak detection is enabled where the pool supports it.
- [ ] Pools are closed during graceful shutdown (`SIGTERM`) after in-flight requests drain.
- [ ] Serverless workloads connect through a pooler or HTTP driver with platform concurrency capped.

<!-- devskill:eof path=sections/database/connection-pooling.md read-check=1bf74f -->
