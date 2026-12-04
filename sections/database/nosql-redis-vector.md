# 🧬 Polyglot Persistence: Redis, Vector Databases & NoSQL Mastery

> **Standard Identifier**: `SEC-DATABASE-POLYGLOT-001`  
> **Status**: Active / Production Standard  
> **Target Audience**: Data Engineers, AI Engineers, Backend Architects  
> **Classification**: Level 4 Core Systems Knowledge Base  
> **Version Policy**: Evergreen — command availability, extension parameters and service limits change; verify against the engine/extension versions you run (`R-281`, `R-282`).  
> **Governing Rules**: **R-044**, **R-050**, **R-061**, **R-068**, **R-075**, **R-110**, **R-116**, **R-241**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *No single database engine excels at relational transactions, sub-millisecond key-value caching, unstructured document hierarchies, and high-dimensional vector similarity simultaneously. Employ polyglot persistence based on explicit access patterns, indexing mechanisms, and consistency requirements — and only after the relational database you already operate has been shown not to fit.*

Modern cloud architectures offer specialized storage tiers:
1. **Relational (PostgreSQL)**: ACID transactions, relational integrity, complex multi-table joins.
2. **In-Memory (Redis / Valkey)**: Volatile caching, real-time counters, short-lived coordination, rate limiting.
3. **Vector (Pgvector / Qdrant / Pinecone)**: High-dimensional semantic search, embeddings, RAG pipelines.
4. **Document / Key-Value (MongoDB / DynamoDB)**: Flexible schema catalogs, single-table design for predictable high write throughput.

Each additional engine is a permanent cost: another backup and restore procedure, another failure mode, another on-call skill set, and a consistency boundary that no transaction spans. The default answer to "should we add a datastore?" is no until section 2.1 says otherwise.

---

## 2. Technology Selection & Trade-Off Matrix

```
                               ┌────────────────────────────────────────────────────────┐
                               │               DATA ACCESS PATTERN SELECTOR             │
                               └──────────────────────────┬─────────────────────────────┘
                                                          │
          ┌───────────────────────┬───────────────────────┼───────────────────────┬───────────────────────┐
          ▼                       ▼                       ▼                       ▼                       ▼
    ACID Relational       Sub-millisecond State        Semantic Search         High-Volume Catalog     Time-Series
     Transactions         & Distributed Primitives      & AI Embeddings        & Key-Value Lookups       Telemetry
          │                       │                       │                       │                       │
      PostgreSQL                Redis                  Pgvector                DynamoDB /              TimescaleDB
    (B-Tree, GIN)         (Hashes, Streams)          (HNSW / IVFFlat)          MongoDB Document         (Hypertables)
```

Latency depends on hardware, network distance, data size and query shape, so the table states relative characteristics rather than figures; measure on your own workload before quoting numbers.

| Engine | Primary Index Structure | Latency Profile | Consistency Model | Scaling Dimension |
| :--- | :--- | :--- | :--- | :--- |
| **PostgreSQL** | B-Tree, GiST, GIN, BRIN | Durable commit bounded by WAL flush; indexed reads fast when cached | ACID; isolation up to Serializable | Vertical scale-up, read replicas, partitioning |
| **Redis / Valkey** | In-memory hash table, skip list | Dominated by the network round trip, not the server | Single-node atomic commands; asynchronous replication (acknowledged writes can be lost on failover) | In-memory sharding, cluster slots |
| **Pgvector** | HNSW or IVFFlat (approximate) | Depends on index parameters and whether the index fits in memory | Same transaction as relational rows | Co-located with relational tables |
| **DynamoDB** | Partition hash + sort-key ordering | Consistent key lookups at any table size when keys are well distributed | Eventual or strong per read (base table); global secondary indexes are eventually consistent | Automatic horizontal partitioning |
| **MongoDB** | WiredTiger B-Tree | Indexed single-document reads/writes fast; cross-document work costs more | Configurable write/read concerns (`w: "majority"`) | Replica sets, sharded cluster |

### 2.1 When NOT to Leave PostgreSQL

| Requirement | PostgreSQL feature that usually suffices | Signal that a dedicated engine has earned its place |
| :--- | :--- | :--- |
| Cache hot query results | Proper indexes, materialized views, application in-process cache | Read load cannot be served even from replicas, or the cached values are expensive computations rather than rows |
| Job queue | `SELECT ... FOR UPDATE SKIP LOCKED` (see [`postgresql-mastery.md`](postgresql-mastery.md)) | Queue churn dominates the database's write volume and vacuum work, or you need fan-out/pub-sub semantics |
| Flexible/sparse attributes | `jsonb` with GIN or expression indexes | The whole dataset is document-shaped, with no relational core and independent per-document access |
| Full-text search | `tsvector` + GIN, `pg_trgm` | Relevance tuning, faceting, typo tolerance or multi-language analysis become product features |
| Vector similarity | `pgvector` with HNSW | The index no longer fits in memory on a host you can afford, or you need capabilities the extension lacks |
| Rate limiting, ephemeral counters | Workable but wasteful (every increment is a durable WAL write) | Almost always: this is the legitimate first use of Redis |
| Session storage | A table with an expiry column | Session reads are on every request and must not load the primary |
| Time-series | Range partitioning + BRIN | Ingest rate or retention/compression needs exceed what partition management gives you |
| Pub/sub notifications | `LISTEN`/`NOTIFY` | Many subscribers, payloads beyond the notification size limit, or delivery guarantees are needed |
| Global multi-region writes | Not provided by a single primary | Genuine multi-region active-active requirement with a tolerance for the consistency model that comes with it |

Decision rule: add an engine when you can name the access pattern, show a measurement in which PostgreSQL fails it, and state who restores the new engine from backup. "It might not scale" is not a measurement.

---

## 3. High-Dimensional Vector Search: Pgvector Deep Dive

### 3.1 Index Types: HNSW vs IVFFlat
When storing embeddings (dimension is fixed by the embedding model, e.g. 1536 for a common hosted model):

- **IVFFlat (Inverted File Flat)**:
  - Partitions vectors into clusters (lists). Searches only vectors within nearest clusters.
  - *Pros*: Fast build time, small memory footprint.
  - *Cons*: Lower recall at a given speed; centroids are computed at build time, so the index must be built after representative data is loaded and rebuilt when the distribution drifts.
- **HNSW (Hierarchical Navigable Small World)**:
  - Builds a multi-layer graph of vectors. Searches from top sparse layer down to dense layer.
  - *Pros*: Better speed/recall trade-off for most workloads; can be created on an empty table and stays valid as rows arrive.
  - *Cons*: Slower index build time, higher RAM usage.

Both are *approximate*: they trade recall for speed, and recall is something you measure against an exact scan on a labelled sample, not something the index promises.

| Parameter | Index | Effect | Starting point (from the extension's documentation; tune by measuring recall) |
| :--- | :--- | :--- | :--- |
| `m` | HNSW (build) | Graph connections per node. Higher: better recall, larger index, slower build | Default 16 |
| `ef_construction` | HNSW (build) | Candidate list during build. Higher: better graph quality, slower build | Default 64; raise when recall plateaus |
| `hnsw.ef_search` | HNSW (query) | Candidate list during search. Higher: better recall, slower queries. Must be ≥ `LIMIT` | Default 40; set per query with `SET LOCAL` |
| `lists` | IVFFlat (build) | Number of clusters | About rows / 1000 up to ~1M rows; about √rows beyond |
| `ivfflat.probes` | IVFFlat (query) | Clusters searched. `probes = lists` degenerates to an exact scan | About √lists |

| Situation | Choose |
| :--- | :--- |
| Up to a few tens of thousands of vectors per filter scope | No ANN index: an exact scan is simple and has perfect recall |
| General-purpose semantic search, data arriving continuously | HNSW |
| Memory-constrained, bulk-loaded, rarely changing corpus | IVFFlat |
| Index cannot fit in RAM even with reduced-precision types | Reduce dimensions/precision, partition by tenant, or move to a dedicated vector store |

### 3.2 Production Pgvector Schema & Query
```sql
-- Enable extension
CREATE EXTENSION IF NOT EXISTS vector;

-- Table definition with 1536-dimensional vector column
CREATE TABLE document_embeddings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INT NOT NULL,
    chunk_text TEXT NOT NULL,
    chunk_tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', chunk_text)) STORED,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding_model TEXT NOT NULL,          -- which model/version produced this vector (see 3.5)
    embedding vector(1536) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (document_id, chunk_index, embedding_model)
);

-- HNSW Cosine Distance Index
-- m: max number of connections per layer
-- ef_construction: size of dynamic candidate list during construction
CREATE INDEX idx_doc_embeddings_hnsw 
ON document_embeddings 
USING hnsw (embedding vector_cosine_ops) 
WITH (m = 16, ef_construction = 128);

-- Filter and lexical indexes
CREATE INDEX idx_doc_embeddings_tenant ON document_embeddings (tenant_id);
CREATE INDEX idx_doc_embeddings_metadata ON document_embeddings USING gin (metadata);
CREATE INDEX idx_doc_embeddings_tsv ON document_embeddings USING gin (chunk_tsv);

-- Filtered semantic query. $1 is the query embedding bound as a parameter (R-061);
-- it must have the column's dimension and come from the same model as the stored vectors.
BEGIN;
SET LOCAL hnsw.ef_search = 100;
SELECT 
    id, 
    chunk_text, 
    1 - (embedding <=> $1::vector) AS similarity_score
FROM document_embeddings
WHERE tenant_id = $2
  AND embedding_model = $3
  AND metadata @> '{"public": true}'
ORDER BY embedding <=> $1::vector
LIMIT 5;
COMMIT;
```

The operator must match the index operator class or the index is not used: `<=>` cosine distance (`vector_cosine_ops`), `<->` Euclidean (`vector_l2_ops`), `<#>` negative inner product (`vector_ip_ops`). The `ORDER BY distance LIMIT k` shape is required; wrapping the distance in an expression in `ORDER BY` disables the index.

### 3.3 Filtering With Approximate Indexes

An ANN index returns its nearest candidates *first*, and the `WHERE` clause is applied afterwards. With a selective filter (one tenant among thousands) most candidates are discarded and the query returns fewer than `LIMIT` rows, or none, even though matches exist.

| Filter selectivity | Technique |
| :--- | :--- |
| Filter matches a large share of rows | Plain filtered query; raise `hnsw.ef_search` |
| Filter matches few rows (small tenant, rare category) | Let the planner use the B-tree on the filter and do an exact distance sort; verify with `EXPLAIN` |
| A small fixed set of filter values | Partial HNSW index per value: `... USING hnsw (embedding vector_cosine_ops) WHERE embedding_model = 'model-v2'` |
| Many tenants of uneven size | Partition by tenant (list or hash) so each partition has its own index |
| Extension version supports iterative index scans | Enable the iterative scan setting so the index keeps scanning until `LIMIT` is satisfied; check the documentation for your version |

Test tenant isolation explicitly: a vector query that forgets the tenant predicate is a cross-tenant data leak (R-075). Row-level security applies to vector queries like any other and is the backstop.

### 3.4 Hybrid Search With Reciprocal Rank Fusion (RRF)

Embeddings miss exact tokens (part numbers, error codes, surnames); lexical search misses paraphrase. RRF merges the two ranked lists using ranks only, so the incomparable score scales never need normalising: each document scores the sum of `1 / (k + rank)` over the lists it appears in. `k = 60` is the conventional constant from the original RRF paper; it damps the influence of top ranks and is rarely worth tuning first.

```sql
-- $1 = query embedding, $2 = raw query text, $3 = tenant id, $4 = embedding model
WITH semantic AS (
    SELECT id, row_number() OVER (ORDER BY embedding <=> $1::vector) AS rank
    FROM document_embeddings
    WHERE tenant_id = $3 AND embedding_model = $4
    ORDER BY embedding <=> $1::vector
    LIMIT 50
),
lexical AS (
    SELECT d.id, row_number() OVER (ORDER BY ts_rank_cd(d.chunk_tsv, q.query) DESC) AS rank
    FROM document_embeddings d
    CROSS JOIN websearch_to_tsquery('english', $2) AS q(query)
    WHERE d.tenant_id = $3 AND d.embedding_model = $4 AND d.chunk_tsv @@ q.query
    ORDER BY ts_rank_cd(d.chunk_tsv, q.query) DESC
    LIMIT 50
)
SELECT d.id, d.chunk_text,
       coalesce(1.0 / (60 + s.rank), 0) + coalesce(1.0 / (60 + l.rank), 0) AS rrf_score
FROM semantic s
FULL OUTER JOIN lexical l USING (id)
JOIN document_embeddings d USING (id)
ORDER BY rrf_score DESC
LIMIT 10;
```

The candidate depth (50 here) bounds what fusion can recover: a document ranked 51st in both lists is invisible. Choose it from an offline evaluation set, and add a cross-encoder re-ranker over the fused top results only if evaluation shows it pays for its latency.

### 3.5 Embedding Versioning

Vectors from different models, or different versions of one model, live in unrelated spaces; a distance between them is meaningless but will not raise an error. Rules:

1. **Record the producing model on every row** (`embedding_model`), and filter on it in every query. Record chunking parameters too if they change.
2. **Never mix models under one index scope.** Use a partial index per model, or a separate column/table when the dimension changes (the column type fixes the dimension).
3. **Migrate by dual-write, backfill, switch, drop**: write new rows with both models; backfill old rows in throttled batches (R-115); evaluate the new model on a fixed query set; switch readers by changing the model filter; drop the old vectors and index after a rollback window.
4. **The query embedding must use the same model as the rows it is compared against** — make the model identifier a single configuration value read by both the indexing and query paths.
5. **Keep the source text.** Embeddings are derived data; with `chunk_text` stored they can always be regenerated, and without it a model deprecation becomes data loss.

---

## 4. Advanced Redis Data Structures

Beyond simple key-value strings, production Redis patterns leverage specialized primitives. Everything here applies equally to Valkey, the community fork that speaks the same protocol; check command availability against the server version.

### 4.1 Redis Streams for Event Sourcing
```text
# Append event to stream (cap length approximately so the stream cannot grow without bound)
XADD orders:events MAXLEN ~ 1000000 * event_type "OrderPlaced" order_id "ord_101" amount "199.99"

# Create Consumer Group
XGROUP CREATE orders:events inventory_workers $ MKSTREAM

# Worker Read (">" = messages never delivered to this group)
XREADGROUP GROUP inventory_workers worker_1 COUNT 10 BLOCK 2000 STREAMS orders:events >

# Acknowledge processed event
XACK orders:events inventory_workers 1718000000000-0
```

A consumer group gives **at-least-once** delivery: a message read but not acknowledged stays in the group's pending list forever unless another consumer claims it. A complete worker therefore needs three things the commands above do not show — claiming messages abandoned by dead consumers, a delivery-count limit with a dead-letter stream, and an idempotent handler.

```python
import os

import redis

STREAM = "orders:events"
GROUP = "inventory_workers"
DEAD_LETTER = "orders:events:dead"
CLAIM_IDLE_MS = 60_000      # reclaim messages unacknowledged for 60 s; must exceed the slowest handler
MAX_DELIVERIES = 5          # after this many attempts, park the message for a human

client = redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True, socket_timeout=5)


def ensure_group() -> None:
    try:
        client.xgroup_create(STREAM, GROUP, id="$", mkstream=True)
    except redis.ResponseError as exc:
        if "BUSYGROUP" not in str(exc):   # group already exists: fine
            raise


def handle(message_id: str, fields: dict[str, str]) -> None:
    """Apply the event idempotently, e.g. INSERT ... ON CONFLICT (event_id) DO NOTHING."""
    raise NotImplementedError


def process(consumer: str, message_id: str, fields: dict[str, str]) -> None:
    pending = client.xpending_range(STREAM, GROUP, min=message_id, max=message_id, count=1)
    deliveries = pending[0]["times_delivered"] if pending else 1
    if deliveries > MAX_DELIVERIES:
        client.xadd(DEAD_LETTER, {**fields, "original_id": message_id}, maxlen=100_000, approximate=True)
        client.xack(STREAM, GROUP, message_id)
        return
    handle(message_id, fields)
    client.xack(STREAM, GROUP, message_id)   # only after the side effect is durable


def run(consumer: str) -> None:
    ensure_group()
    while True:
        # 1. Recover work abandoned by crashed consumers.
        _next_id, claimed, *_rest = client.xautoclaim(
            STREAM, GROUP, consumer, min_idle_time=CLAIM_IDLE_MS, start_id="0-0", count=10
        )
        for message_id, fields in claimed:
            process(consumer, message_id, fields)
        # 2. Then take new messages.
        for _stream, messages in client.xreadgroup(GROUP, consumer, {STREAM: ">"}, count=10, block=2000):
            for message_id, fields in messages:
                process(consumer, message_id, fields)
```

Streams live in memory and inherit Redis's durability (section 4.5). If losing the last second of events on a crash or failover is unacceptable, the stream is the wrong system of record: write the event to the relational outbox first and treat the stream as transport.

### 4.2 HyperLogLog for Unique Cardinality
Counting unique visitors without storing millions of UUIDs:
```text
# Add elements (memory usage capped at about 12KB per key regardless of entries)
PFADD daily_visitors:2030-01-15 "user_101" "user_102" "user_103"

# Retrieve approximate cardinality (0.81% standard error)
PFCOUNT daily_visitors:2030-01-15
```

Use it only where an approximate count is acceptable (dashboards); it cannot list members or answer "has this user visited?", and it must not feed billing.

### 4.3 Atomic Rate Limiter (Token Bucket in Lua)

A check-then-increment issued as two commands races under concurrency. A Lua script runs atomically on the server, and using the server clock (`TIME`) removes clock skew between application hosts.

```lua
-- KEYS[1] = bucket key
-- ARGV[1] = capacity (burst size), ARGV[2] = refill rate (tokens per second), ARGV[3] = cost of this request
local capacity = tonumber(ARGV[1])
local refill_per_sec = tonumber(ARGV[2])
local cost = tonumber(ARGV[3])

local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000

local state = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(state[1])
local ts = tonumber(state[2])
if tokens == nil then
  tokens = capacity
  ts = now
end

tokens = math.min(capacity, tokens + math.max(0, now - ts) * refill_per_sec)

local allowed = 0
local retry_after = 0
if tokens >= cost then
  tokens = tokens - cost
  allowed = 1
else
  retry_after = math.ceil((cost - tokens) / refill_per_sec)
end

redis.call('HSET', KEYS[1], 'tokens', tokens, 'ts', now)
-- Expire idle buckets: after capacity/refill seconds a bucket is full again, so its state is redundant.
redis.call('EXPIRE', KEYS[1], math.ceil(capacity / refill_per_sec) * 2)
return { allowed, retry_after }
```

```python
import os
from pathlib import Path

import redis

client = redis.Redis.from_url(
    os.environ["REDIS_URL"], socket_timeout=0.2, socket_connect_timeout=0.2
)
token_bucket = client.register_script(Path("token_bucket.lua").read_text(encoding="utf-8"))


def allow_request(subject: str, route: str, capacity: int, refill_per_sec: float,
                  fail_open: bool) -> tuple[bool, int]:
    """Return (allowed, retry_after_seconds). `subject` is a user id, API key id, or client IP."""
    key = f"ratelimit:{{{subject}}}:{route}"      # hash tag keeps one subject on one cluster slot
    try:
        allowed, retry_after = token_bucket(keys=[key], args=[capacity, refill_per_sec, 1])
    except redis.RedisError:
        # Decide per endpoint: availability-first routes fail open; login, password reset and
        # other abuse-sensitive routes fail closed (R-232).
        return fail_open, 0
    return bool(allowed), int(retry_after)
```

The 200 ms socket timeout is a starting point chosen so a degraded limiter cannot add more than that to every request; set it from your latency budget. Return `429` with a `Retry-After` header from `retry_after`.

### 4.4 Distributed Lock — and Its Limits

```python
import os
import secrets

import redis

client = redis.Redis.from_url(os.environ["REDIS_URL"], socket_timeout=1)

RELEASE_IF_OWNER = client.register_script(
    "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) else return 0 end"
)


def acquire(resource: str, ttl_ms: int) -> str | None:
    """Return an ownership token if the lock was acquired, else None. The TTL is mandatory (R-116)."""
    token = secrets.token_hex(16)
    if client.set(f"lock:{resource}", token, nx=True, px=ttl_ms):
        return token
    return None


def release(resource: str, token: str) -> bool:
    """Delete the lock only if we still own it; a plain DEL could remove another holder's lock."""
    return RELEASE_IF_OWNER(keys=[f"lock:{resource}"], args=[token]) == 1
```

What this lock does **not** provide:

- **Mutual exclusion under pauses.** If the holder stalls (GC pause, VM freeze, slow network) past the TTL, the lock expires, a second holder acquires it, and the first resumes still believing it holds the lock. No TTL value removes this; it only changes the odds.
- **Durability across failover.** Replication is asynchronous: a primary can acknowledge the `SET`, crash before replicating it, and the promoted replica hands the same lock to someone else. Multi-node quorum algorithms (Redlock) narrow this window but still depend on bounded clock drift and pauses, which is why their safety for correctness is disputed.

Decision rule: use a Redis lock for **efficiency** (avoid duplicate work that would be merely wasteful — cache regeneration, a cron running twice). For **correctness** (double charging, overselling), the protected resource must enforce the invariant itself: a unique constraint, a conditional/versioned write, a database row lock, or a *fencing token* — a monotonically increasing number issued with the lock that the resource checks and rejects when stale.

### 4.5 Persistence & Eviction Configuration

```ini
# redis.conf / valkey.conf — cache instance: bounded memory, evict freely, persistence optional
maxmemory 4gb
maxmemory-policy allkeys-lfu
save ""
appendonly no
```

```ini
# redis.conf / valkey.conf — state instance (queues, streams, locks, rate-limit counters you cannot lose)
maxmemory 4gb
maxmemory-policy noeviction
appendonly yes
appendfsync everysec
```

| Setting | Options and consequence |
| :--- | :--- |
| `maxmemory` | Always set it. Unset on a shared host, the process grows until the OS kills it. Leave headroom for replication buffers and fork copy-on-write during snapshots/rewrites. |
| `maxmemory-policy` | `allkeys-lru` / `allkeys-lfu`: pure cache. `volatile-*`: evicts only keys with a TTL (keys without one are never evicted and can fill memory). `noeviction`: writes fail when full — correct for data that must not vanish silently. |
| RDB snapshots (`save`) | Compact point-in-time file; loses everything since the last snapshot. Fork-based, so memory can spike under write load. |
| AOF (`appendonly yes`) | `appendfsync everysec` loses up to about one second on a crash; `always` syncs every write at a large throughput cost; `no` leaves it to the OS. |
| Replication | Asynchronous. `WAIT` reduces but does not eliminate loss on failover. |

Do not mix cache and durable state in one instance: they need opposite eviction policies, and an eviction policy that is right for cache entries will silently delete your queue. Give every cache key a TTL with jitter so entries written together do not all expire together.

---

## 5. MongoDB Schema Design Patterns

Model for the application's queries, not for the entities: data that is read together should be stored together, subject to the document size limit (16 MB) and the fact that an unbounded array is a document that grows until it hits it.

| Decision | Embed | Reference |
| :--- | :--- | :--- |
| Relationship cardinality | One-to-few, bounded (addresses, line items) | One-to-many unbounded, many-to-many |
| Read pattern | Child always read with parent | Child queried independently |
| Update pattern | Child rarely changes | Child updated frequently or by many writers |
| Duplication | Acceptable copy of slow-changing fields | Single source of truth required |

| Pattern | Problem it solves | Sketch |
| :--- | :--- | :--- |
| **Extended reference** | A join (`$lookup`) on every read for a few fields | Copy `customer.name` into the order; accept staleness or update asynchronously |
| **Subset** | Huge embedded arrays loaded but rarely shown | Keep the latest N reviews in the product; the rest in a `reviews` collection |
| **Bucket** | One document per measurement creates enormous collections and indexes | One document per device per hour holding an array of readings (or use native time-series collections) |
| **Computed** | Aggregation repeated on every read | Maintain `review_count`/`rating_sum` on write |
| **Outlier** | A few documents exceed the normal shape (a celebrity's followers) | Flag `has_overflow: true` and spill into extra documents |
| **Schema versioning** | Shapes evolve without a migration window | `schema_version` field; readers handle N and N−1; lazy or batched upgrade |

```javascript
// Enforce the shape the application depends on; "flexible schema" does not mean "no schema".
db.createCollection("orders", {
  validator: {
    $jsonSchema: {
      bsonType: "object",
      required: ["tenant_id", "status", "items", "total_minor", "currency", "created_at"],
      properties: {
        tenant_id: { bsonType: "string" },
        status: { enum: ["pending", "paid", "shipped", "cancelled"] },
        total_minor: { bsonType: "long", minimum: 0 },
        currency: { bsonType: "string", minLength: 3, maxLength: 3 },
        items: { bsonType: "array", minItems: 1, maxItems: 500 }
      }
    }
  },
  validationAction: "error"
});

// Compound index order: Equality fields, then Sort fields, then Range fields (the "ESR" guideline).
db.orders.createIndex({ tenant_id: 1, status: 1, created_at: -1 });

// Atomic conditional update of a single document; no multi-document transaction required.
db.orders.updateOne(
  { _id: orderId, tenant_id: tenantId, status: "pending" },
  { $set: { status: "paid", paid_at: new Date() } }
);
```

Operational rules: use write concern `majority` for anything you cannot lose (a write acknowledged by the primary alone can be rolled back after a failover); single-document operations are atomic, so design aggregates to fit in one document before reaching for multi-document transactions, which exist but cost throughput; choose a shard key with high cardinality that appears in most queries, because a monotonically increasing key concentrates writes on one shard and a query without the key fans out to all of them. Confirm index use with `explain("executionStats")` and compare documents examined against documents returned.

---

## 6. DynamoDB Single-Table Design: Worked Example

DynamoDB has no joins and efficient access only by key, so the design starts from an **exhaustive list of access patterns** and works backwards to keys. If the access patterns are not known or will change often, that is a reason to prefer a relational database, not to guess.

Access patterns for a small commerce service:

| # | Access pattern | Operation |
| :--- | :--- | :--- |
| 1 | Get customer profile by id | `GetItem` `PK=CUSTOMER#c1, SK=PROFILE` |
| 2 | List a customer's orders, newest first | `Query` `PK=CUSTOMER#c1, SK begins_with ORDER#`, descending |
| 3 | Get an order with all its line items | `Query` `PK=ORDER#o9` |
| 4 | Look up a customer by email | `Query` GSI1 `GSI1PK=EMAIL#a@b.test` |
| 5 | List orders in a given status, by date (back-office) | `Query` GSI2 `GSI2PK=STATUS#PAID#2030-01`, `GSI2SK` range |

Resulting items (generic key names let one table and a few "overloaded" indexes hold every entity):

| PK | SK | GSI1PK | GSI2PK | GSI2SK | Other attributes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `CUSTOMER#c1` | `PROFILE` | `EMAIL#a@b.test` | | | name, created_at |
| `CUSTOMER#c1` | `ORDER#2030-01-15T10:22:05Z#o9` | | | | order_id, total_minor, status (summary copy) |
| `ORDER#o9` | `META` | | `STATUS#PAID#2030-01` | `2030-01-15T10:22:05Z#o9` | customer_id, total_minor, currency |
| `ORDER#o9` | `ITEM#0001` | | | | sku, qty, unit_price_minor |

Design notes:
- The sort key embeds an ISO-8601 timestamp so lexical order equals chronological order; pattern 2 is one `Query` with a limit and no filter.
- The order summary under the customer partition is a deliberate duplicate of `ORDER#o9/META`; both are written in one transaction so they cannot diverge.
- `GSI2PK` includes the month so one busy status does not become a single unbounded, hot partition. A back-office query spanning months issues one query per month.
- Uniqueness of email is enforced by a conditional put on a dedicated item, because global secondary indexes do not enforce uniqueness.

```python
import os

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

TABLE_NAME = os.environ["COMMERCE_TABLE"]
dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)


def list_customer_orders(customer_id: str, limit: int = 20, start_key: dict | None = None) -> dict:
    """Access pattern 2. Query (never Scan); paginate with the returned LastEvaluatedKey."""
    kwargs = {
        "KeyConditionExpression": Key("PK").eq(f"CUSTOMER#{customer_id}") & Key("SK").begins_with("ORDER#"),
        "ScanIndexForward": False,
        "Limit": limit,
    }
    if start_key:
        kwargs["ExclusiveStartKey"] = start_key
    page = table.query(**kwargs)
    return {"orders": page["Items"], "next_key": page.get("LastEvaluatedKey")}


def register_customer(customer_id: str, email: str, name: str) -> bool:
    """Create the profile and claim the email atomically. Returns False if the email is taken."""
    client = dynamodb.meta.client
    try:
        client.transact_write_items(
            TransactItems=[
                {"Put": {
                    "TableName": TABLE_NAME,
                    "Item": {"PK": f"EMAIL#{email}", "SK": "UNIQUE", "customer_id": customer_id},
                    "ConditionExpression": "attribute_not_exists(PK)",
                }},
                {"Put": {
                    "TableName": TABLE_NAME,
                    "Item": {"PK": f"CUSTOMER#{customer_id}", "SK": "PROFILE",
                             "GSI1PK": f"EMAIL#{email}", "GSI1SK": "PROFILE", "name": name},
                    "ConditionExpression": "attribute_not_exists(PK)",
                }},
            ]
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "TransactionCanceledException":
            return False
        raise
    return True
```

Limits that shape the design (verify current values in the service documentation): an item has a maximum size (400 KB at time of writing), so unbounded lists become separate items under the same partition key; a `Query` returns at most 1 MB per page; a `FilterExpression` is applied *after* items are read and billed, so it is not a substitute for a key design; strongly consistent reads are available on the base table and local secondary indexes but not on global secondary indexes; a `Scan` reads the whole table and belongs only in offline jobs. Throttling on one partition key while the table has spare capacity means a hot key — fix the key design (add a suffix/shard, or a time bucket) rather than raising capacity.

---

## 7. Security & Consistency Considerations

1. **Dual-Write Consistency**: Writing to Postgres and Redis/Vector in separate uncoordinated operations invites consistency drift. Use the **Transactional Outbox Pattern** to reliably sync changes (R-241).
2. **Vector Dimension Mismatch**: Enforce strict dimension constraints (`vector(1536)`) at the database schema level, and record the producing model per row (3.5).
3. **NoSQL Injection**: Always sanitize and parameterize document queries (MongoDB `$where` or `$regex` clauses must never interpolate raw user strings). Reject request bodies where a field expected to be a string arrives as an object: `{"password": {"$ne": null}}` is the classic operator-injection payload.
4. **Redis Is Not Authenticated or Encrypted by Default in Many Setups**: Require ACL users with least-privilege command sets, TLS in transit, and no exposure outside the private network. Disable or rename administrative commands (`FLUSHALL`, `KEYS`, `CONFIG`) for application users through ACLs.
5. **Tenant Isolation in Every Store**: Prefix or partition every key by tenant (`tenant:{id}:...`, `PK=TENANT#id#...`) and derive the tenant from the authenticated principal, never from request input (R-075). A cache key missing the tenant component serves one tenant's data to another.
6. **Derived Stores Are Rebuildable or They Are Not Derived**: For each non-relational store, write down whether it can be rebuilt from the system of record and how long that takes. If the answer is "it cannot", it needs the same backup, restore-drill and retention discipline as the primary database (see [`backup-recovery-replication.md`](backup-recovery-replication.md)).
7. **Embeddings Are Sensitive**: Vectors can leak information about the text they encode. Apply the same access control, retention and deletion rules to embeddings as to their source text, including deleting chunks when the source document is erased.

---

## 8. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Blocking Commands on Redis** | Running `KEYS *` or `FLUSHALL` in production | Blocks the single command-execution thread; cascades timeouts | Use `SCAN` with bounded `COUNT` parameters |
| **Unindexed Vector Columns** | Executing semantic search without HNSW/IVFFlat on a large table | Exact scan cost grows linearly with row count | Create an HNSW index with calibrated `m` and `ef_construction`; small scopes may legitimately stay exact |
| **Dual-Write Drift** | Writing to Postgres and Vector DB without outbox | Eventual inconsistency between relational truth and vector index | Use the Transactional Outbox pattern or CDC pipeline |
| **Redis Lock Guarding Money** | Treating a TTL lock as mutual exclusion | Double execution after a pause or failover | Enforce the invariant at the resource: constraint, conditional write, fencing token |
| **Cache and Queue in One Instance** | One eviction policy for opposite needs | Eviction deletes queued work, or `noeviction` makes the cache fail writes | Separate instances with separate policies |
| **Keys Without TTL in a Cache** | No expiry discipline | Memory fills with stale entries; `volatile-*` policies cannot evict them | TTL with jitter on every cache key |
| **Unacknowledged Stream Messages** | No reclaim logic for crashed consumers | Pending list grows; messages never processed | `XAUTOCLAIM`, delivery limit, dead-letter stream |
| **Selective Filter on ANN Query** | Post-filtering discards the candidates | Empty or short result sets although matches exist | Partial/partitioned indexes, exact scan for small scopes, iterative scan where supported |
| **Mixed Embedding Models** | Model upgraded without re-embedding | Meaningless distances, silently poor relevance | `embedding_model` column, filter, dual-write migration |
| **Unbounded Arrays in Documents** | Embedding a one-to-many that keeps growing | Document size limit hit; every update rewrites a large document | Subset/bucket pattern or reference |
| **DynamoDB `Scan` + Filter in Request Path** | Access pattern not designed into keys | Cost and latency grow with table size | Add a key/GSI for the pattern |
| **Low-Cardinality Partition Key** | `PK=STATUS` or `PK=date` | Hot partition throttles while the table is idle overall | Composite keys with tenant/time bucket/shard suffix |

---

## 9. Verification Checklist & Production Audit

- [ ] Each non-PostgreSQL store has a written justification: the access pattern, the measurement showing PostgreSQL did not fit, and the owner of its backup/rebuild procedure.
- [ ] Pgvector tables use HNSW indexes for latency-sensitive search paths, with recall measured against an exact scan on a sample query set.
- [ ] Embeddings dimensionality matches the model architecture exactly, and every row records the producing model.
- [ ] Vector and cache queries always carry the tenant predicate/prefix; an automated test asserts cross-tenant queries return nothing.
- [ ] Redis memory usage is monitored with alerting on eviction rate spikes; `maxmemory` and an explicit `maxmemory-policy` are set per instance role.
- [ ] Rate limiting uses an atomic server-side script, and the fail-open/fail-closed choice is explicit per endpoint.
- [ ] Every distributed lock has a TTL and owner-checked release, and nothing that must be exactly-once relies on the lock alone.
- [ ] Stream consumers acknowledge after the side effect, reclaim stale pending messages, cap deliveries, and are idempotent.
- [ ] Outbox pattern or Change Data Capture (Debezium) is employed when syncing data between relational and vector/search stores.
- [ ] DynamoDB/NoSQL tables have explicitly defined partition keys avoiding hot partitions, and every request-path read is a `GetItem`/`Query`, not a `Scan`.
- [ ] MongoDB collections that the application depends on have schema validation, `majority` write concern for durable data, and bounded arrays.

<!-- devskill:eof path=sections/database/nosql-redis-vector.md read-check=b5be07 -->
