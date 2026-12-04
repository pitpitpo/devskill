# 🔎 Search, Indexing & Relevance Engineering (`search-indexing.md`)

> **Capability Focus**: PostgreSQL full-text search vs dedicated engines (OpenSearch / Elasticsearch, Meilisearch, Typesense) vs vector / hybrid retrieval, index synchronization (outbox, CDC), zero-downtime reindexing with aliases, analyzers, typo tolerance, faceting, deep pagination, relevance tuning, tenant isolation and permission filtering  
> **Version Policy**: Evergreen standard — query DSL and settings shown are illustrative; engine defaults change between releases, so verify against current stable documentation (`R-281`, `R-282`).  
> **Classification**: Backend Data Retrieval & Derived-Data Engineering  
> **Applicability**: Backend Engineers, Search / Platform Teams, SaaS Architects  
> **Governing Rules**: **R-075**, **R-063**, **R-105**, **R-186**, **R-060**, **R-061**, **R-107**, **R-054**  
> **Prerequisites**: PostgreSQL indexing ([`../database/postgresql-mastery.md`](../database/postgresql-mastery.md)), vector search basics ([`../database/nosql-redis-vector.md`](../database/nosql-redis-vector.md)), queues and outbox delivery ([`background-jobs-queues.md`](background-jobs-queues.md)), pagination contracts ([`api-design.md`](api-design.md) §6)  

---

## 1. Title, Metadata & Scope

This standard covers application search: users typing into a search box, filtering and faceting a catalogue, autocomplete, and retrieval for LLM features. It does not cover log analytics or observability search, which have different ingestion and retention economics.

A search index is **derived data**: a denormalized, lossy, eventually consistent copy of the system of record, optimized for retrieval. Most search incidents come from forgetting one of those adjectives:

1. **Adopting a search cluster too early** — operating a distributed engine for a 50,000-row table that a PostgreSQL GIN index would serve.
2. **Dual writes** — the request handler writes to the database and then to the index; one succeeds, the other fails, and the two silently diverge.
3. **In-place mapping changes** — an analyzer or field type cannot be changed on existing data, so the "quick fix" becomes downtime or a corrupted index.
4. **Tenant and permission leaks** — the filter is applied by the client, or after the query, so counts, facets, or documents from other tenants appear.
5. **Deep pagination** — `page=5000` forces every shard to sort and discard hundreds of thousands of hits.
6. **Relevance by anecdote** — boosts are tweaked for one complaint and regress ten other queries, because there is no judged query set.

---

## 2. Core Philosophy & Golden Rules

> **"The database is the truth, the index is a rebuildable projection, and every query is filtered by tenant and permission on the server before it is ranked."**

1. **Start with the simplest engine that meets the requirement** (§3.1). Add a dedicated engine when a concrete capability or scale limit demands it, not in anticipation.
2. **Never dual-write from the request path.** Changes reach the index through a transactional outbox or change-data-capture stream, applied by an idempotent indexer.
3. **The index must be rebuildable from the source of truth at any time.** If losing the index would lose data, it has become a database without the guarantees of one.
4. **Applications talk to an alias, never to a concrete index name.** Schema changes are a new index plus an atomic alias swap.
5. **Index writes are versioned** so that out-of-order or replayed events can never regress a document to older content.
6. **Tenant and permission filters are constructed server-side from the authenticated principal** and applied as part of the query (not post-filtered), so hits, counts, facets, and suggestions are all scoped.
7. **Relevance changes are measured** against a judged query set before release and against behavioural metrics after.
8. **Search is a degradable feature.** When the engine is slow or down, the product returns a clear degraded response instead of failing unrelated pages (`R-054`).

---

## 3. Architecture & Indexing / Query Flow

```
        WRITE PATH (eventually consistent)                         READ PATH
┌──────────────┐  same DB transaction   ┌───────────────┐   ┌─────────────────────────────┐
│ Application  │──► domain tables       │ search_outbox │   │ Search API                  │
│ write        │──► search_outbox row ─►│ (entity, id,  │   │  1. authenticate principal  │
└──────────────┘                        │  version, op) │   │  2. validate + bound query  │
                                        └──────┬────────┘   │  3. build engine query with │
        (alternative: CDC from the WAL)        │            │     tenant + ACL filters    │
                                               ▼            │  4. timeout + fallback      │
                                        ┌───────────────┐   └──────────────┬──────────────┘
                                        │ Indexer       │                  ▼
                                        │  load current │        alias: products_read
                                        │  row, build   │                  │
                                        │  document,    │        ┌─────────┴─────────┐
                                        │  bulk upsert  │──────► │ products_v7       │ (live)
                                        │  w/ external  │  alias │ products_v8       │ (being built)
                                        │  version      │  write └───────────────────┘
                                        └───────────────┘
        Full rebuild: backfill job scans the source table into products_v8, indexer writes
        to both during the build, then one atomic alias swap moves reads to v8.
```

### 3.1 Engine Decision Table

| Option | Strengths | Limits | Choose when |
|---|---|---|---|
| **PostgreSQL FTS** (`tsvector` + GIN, `pg_trgm` for fuzzy/prefix) | Transactionally consistent with the data, no sync pipeline, RLS applies, one system to operate | Basic ranking (`ts_rank` has no corpus-wide term statistics the way BM25 does), limited typo tolerance, faceting is `GROUP BY` and gets expensive, ranking large result sets is CPU-heavy | Corpus up to roughly low millions of rows, search is a feature rather than the product, strict consistency or simple ops matter. Default starting point |
| **Meilisearch / Typesense** | Fast setup, typo tolerance, prefix search-as-you-type, facets, sensible relevance defaults, small operational surface | Fewer aggregation/analytics features, less control over scoring internals, scaling model is simpler than a sharded cluster — check dataset-size guidance for the engine | User-facing instant search over catalogues, docs, or app entities where out-of-the-box relevance is acceptable |
| **OpenSearch / Elasticsearch** | Full analyzer control, BM25 with rich query DSL, aggregations, sharding/replication, large corpora, hybrid lexical + vector | Real operational cost (shard sizing, JVM heap, upgrades, mapping discipline); easy to misconfigure | Large or fast-growing corpora, complex relevance, heavy faceting/aggregation, multi-language analysis, existing platform team |
| **Vector search** (`pgvector`, engine-native kNN, dedicated vector DB) | Semantic matching for natural-language queries, cross-lingual, "similar items" | Weak on exact tokens (SKUs, names, error codes), embedding cost and model versioning, approximate recall, harder to explain | Question-style queries, RAG retrieval, recommendations — see [`../database/nosql-redis-vector.md`](../database/nosql-redis-vector.md) |
| **Hybrid** (lexical + vector, fused) | Covers both exact-token and semantic queries | Two indexes to keep in sync, fusion and evaluation complexity | Mixed query populations (some users paste IDs, some ask questions); most RAG systems end up here |
| **Hosted search SaaS** | No cluster operations, strong defaults, analytics UI | Cost scales with records/operations, data leaves your infrastructure, vendor query model | Small team, search quality is important, data-residency constraints allow it |

Migration triggers from PostgreSQL FTS to a dedicated engine: p95 search latency cannot be held with indexes and query tuning; product needs typo tolerance, synonyms, per-field boosts, or facets with counts across many attributes; search load competes with OLTP load on the primary.

### 3.2 Index Sync Pattern Decision Table

| Pattern | Consistency | Complexity | Verdict |
|---|---|---|---|
| **Dual write in the request handler** (DB commit, then index call) | Diverges on any partial failure, crash between the two writes, or concurrent updates arriving in different orders | Low | Do not use. There is no retry policy that makes two independent writes atomic |
| **Transactional outbox + indexer** | Eventual; at-least-once; ordering restored by versioning | Medium (one table, one worker) | Default for a single service owning its data |
| **CDC from the database log** (logical replication / Debezium-style connector into a stream) | Eventual; captures every committed change including ones made outside the app | Higher (connector, stream, schema evolution, replication-slot monitoring) | Multiple writers, legacy code paths, or many downstream consumers |
| **Periodic batch reindex** (`updated_at > last_run` or full rebuild) | Stale by up to one interval; misses hard deletes unless tombstoned | Low | Small, slowly changing corpora; also the *repair* mechanism alongside the two above |
| **Engine-side connectors / managed sync** | Vendor-defined | Low to medium | When a hosted engine provides one and its lag and delete semantics are acceptable |

Whatever the primary pattern, keep a full-rebuild path and a periodic reconciliation (compare counts and sampled document versions between source and index). Streams lose events eventually; reconciliation is how you find out.

### 3.3 Tenant Isolation Model Decision Table

| Model | Isolation | Cost | Choose when |
|---|---|---|---|
| **Shared index, mandatory `tenant_id` filter** (+ routing by tenant where the engine supports it) | Logical — depends on every query carrying the filter | Lowest; relevance statistics are shared across tenants unless routed | Many small tenants. Enforce through a single query-builder choke point, filtered aliases, or engine-issued scoped keys/tenant tokens |
| **Index per tenant** | Strong; per-tenant settings, deletion is dropping an index | Shard/index overhead grows with tenant count; clusters degrade with very large numbers of small indexes | Fewer, larger tenants; per-tenant analyzers or languages; contractual isolation |
| **Cluster per tenant / dedicated deployment** | Strongest; separate resources and keys | Highest | Regulated or very large tenants; data-residency requirements |

A common hybrid: shared index for the long tail, dedicated indexes for the largest tenants, both behind the same alias-naming convention so the query builder does not care.

---

## 4. Concrete Production Code & Patterns

### 4.1 PostgreSQL Full-Text Search (the default starting point)

```sql
CREATE EXTENSION IF NOT EXISTS pg_trgm;

ALTER TABLE articles
  ADD COLUMN search_vector tsvector
  GENERATED ALWAYS AS (
    setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
    setweight(to_tsvector('english', coalesce(summary, '')), 'B') ||
    setweight(to_tsvector('english', coalesce(body, '')), 'C')
  ) STORED;

-- Build without blocking writes (run outside a transaction block).
CREATE INDEX CONCURRENTLY articles_search_gin ON articles USING GIN (search_vector);
CREATE INDEX CONCURRENTLY articles_title_trgm ON articles USING GIN (title gin_trgm_ops);

-- Ranked query. websearch_to_tsquery accepts user syntax ("quoted phrase", -exclude, or)
-- and does not raise syntax errors on arbitrary input, unlike to_tsquery.
SELECT id, title,
       ts_rank_cd(search_vector, query) AS rank,
       ts_headline('english', summary, query, 'MaxFragments=1, MaxWords=30') AS snippet
FROM articles, websearch_to_tsquery('english', $1) AS query
WHERE tenant_id = $2
  AND search_vector @@ query
ORDER BY rank DESC, id DESC
LIMIT 20;

-- Typo-tolerant fallback on short fields when the FTS query returns nothing.
SELECT id, title, similarity(title, $1) AS sim
FROM articles
WHERE tenant_id = $2 AND title % $1
ORDER BY sim DESC, id DESC
LIMIT 20;
```

Notes: the generated column keeps the vector consistent with the row in the same transaction — no sync pipeline. The text-search configuration (`'english'`) must be identical at index and query time. `ts_headline` re-parses the document text and is expensive: apply it only to the final page of rows. Ranking sorts every matching row, so broad queries on large tables need a filter that narrows the candidate set first. With Row-Level Security enabled, search inherits tenant isolation for free — a real advantage over external engines.

### 4.2 Transactional Outbox and Versioned Indexer (Python)

```sql
CREATE TABLE search_outbox (
  id           bigserial PRIMARY KEY,
  entity_type  text NOT NULL,
  entity_id    uuid NOT NULL,
  op           text NOT NULL CHECK (op IN ('upsert', 'delete')),
  version      bigint NOT NULL,                 -- monotonically increasing per entity (row version counter)
  created_at   timestamptz NOT NULL DEFAULT now(),
  processed_at timestamptz
);
CREATE INDEX search_outbox_pending ON search_outbox (id) WHERE processed_at IS NULL;
-- The application inserts an outbox row in the SAME transaction as the domain change,
-- incrementing products.version in that transaction as well.
```

```python
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import httpx
import psycopg
from psycopg.rows import dict_row

logger = logging.getLogger(__name__)

BATCH_SIZE = 500                 # bounded batch keeps bulk bodies small; tune against document size
WRITE_ALIAS = "products_write"
BULK_TIMEOUT_SECONDS = 30.0
VERSION_CONFLICT = 409           # engine already holds an equal or newer version: safe to treat as done


@dataclass(frozen=True, slots=True)
class OutboxRow:
    outbox_id: int
    entity_id: str
    op: str
    version: int


def build_document(row: dict) -> dict:
    """Projection from the source row to the search document. Keep it pure and versioned in code."""
    return {
        "tenant_id": str(row["tenant_id"]),
        "name": row["name"],
        "description": row["description"],
        "category": row["category"],
        "price_minor": row["price_minor"],
        "allowed_principals": row["allowed_principals"],   # denormalized ACL tokens, see section 4.7
        "updated_at": row["updated_at"].isoformat(),
    }


def process_batch(conn: psycopg.Connection, http: httpx.Client, engine_url: str) -> int:
    """Claim a batch, index it, mark it processed. Returns the number of outbox rows handled."""
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """SELECT id, entity_id, op, version FROM search_outbox
               WHERE processed_at IS NULL AND entity_type = 'product'
               ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED""",
            (BATCH_SIZE,),
        )
        claimed = [OutboxRow(r["id"], str(r["entity_id"]), r["op"], r["version"]) for r in cur.fetchall()]
        if not claimed:
            return 0

        # Collapse to the newest event per entity; older ones are redundant.
        latest: dict[str, OutboxRow] = {}
        for item in claimed:
            if item.entity_id not in latest or item.version > latest[item.entity_id].version:
                latest[item.entity_id] = item

        # Load CURRENT state from the source of truth instead of trusting a payload in the event.
        cur.execute(
            "SELECT * FROM products WHERE id = ANY(%s::uuid[])", (list(latest.keys()),)
        )
        current = {str(r["id"]): r for r in cur.fetchall()}

        lines: list[str] = []
        for entity_id, item in latest.items():
            source = current.get(entity_id)
            if item.op == "delete" or source is None or source["deleted_at"] is not None:
                meta = {"delete": {"_index": WRITE_ALIAS, "_id": entity_id,
                                   "version": item.version, "version_type": "external"}}
                lines.append(json.dumps(meta))
            else:
                # Use the row's own version: it may be newer than the event that woke us up.
                meta = {"index": {"_index": WRITE_ALIAS, "_id": entity_id,
                                  "version": source["version"], "version_type": "external"}}
                lines.append(json.dumps(meta))
                lines.append(json.dumps(build_document(source)))

        response = http.post(
            f"{engine_url}/_bulk",
            content="\n".join(lines) + "\n",
            headers={"Content-Type": "application/x-ndjson"},
            timeout=BULK_TIMEOUT_SECONDS,
        )
        response.raise_for_status()

        # A bulk request returns 200 even when individual items fail: inspect every item.
        failed_ids: set[str] = set()
        for result in response.json()["items"]:
            action = result.get("index") or result.get("delete") or {}
            status = action.get("status", 500)
            if status >= 300 and status != VERSION_CONFLICT and not (status == 404 and "delete" in result):
                failed_ids.add(action.get("_id", ""))
                logger.error("bulk item failed", extra={"doc_id": action.get("_id"), "status": status})

        done = [item.outbox_id for item in claimed if item.entity_id not in failed_ids]
        cur.execute("UPDATE search_outbox SET processed_at = now() WHERE id = ANY(%s)", (done,))
        return len(done)
```

Why this shape is correct: the indexer is **idempotent** (replaying an event re-indexes the same or a newer version); **order-insensitive** (external versioning makes the engine reject writes older than what it holds, and a rejected stale write is success); **self-healing** (it reads current state, so a missed event is repaired by the next event for that entity or by the reconciliation job). Failed items stay unprocessed and are retried on the next pass; add an attempt counter and dead-letter threshold as in [`background-jobs-queues.md`](background-jobs-queues.md). Deletes use tombstones (`op = 'delete'` or soft-delete column) — a hard `DELETE` with no outbox row leaves a ghost document forever. Engines without external versioning need the equivalent guard in the indexer (compare a stored `version` field before writing, or serialize writes per entity).

Indexing cost is dominated by denormalization: when a parent changes (category renamed), every child document embedding it must be re-indexed. Enqueue a fan-out job that emits outbox rows for the children in bounded batches rather than doing it in the request.

### 4.3 Index Settings: Analyzers, Autocomplete, Synonyms

```json
{
  "settings": {
    "number_of_shards": 1,
    "number_of_replicas": 1,
    "analysis": {
      "filter": {
        "autocomplete_edge": { "type": "edge_ngram", "min_gram": 2, "max_gram": 15 },
        "product_synonyms": { "type": "synonym_graph", "synonyms": ["tv, television", "laptop, notebook"] }
      },
      "analyzer": {
        "text_index": { "type": "custom", "tokenizer": "standard", "filter": ["lowercase", "asciifolding"] },
        "text_search": { "type": "custom", "tokenizer": "standard", "filter": ["lowercase", "asciifolding", "product_synonyms"] },
        "autocomplete_index": { "type": "custom", "tokenizer": "standard", "filter": ["lowercase", "asciifolding", "autocomplete_edge"] }
      }
    }
  },
  "mappings": {
    "dynamic": "strict",
    "properties": {
      "tenant_id": { "type": "keyword" },
      "name": {
        "type": "text",
        "analyzer": "text_index",
        "search_analyzer": "text_search",
        "fields": {
          "autocomplete": { "type": "text", "analyzer": "autocomplete_index", "search_analyzer": "text_index" },
          "raw": { "type": "keyword", "ignore_above": 256 }
        }
      },
      "description": { "type": "text", "analyzer": "text_index", "search_analyzer": "text_search" },
      "category": { "type": "keyword" },
      "price_minor": { "type": "long" },
      "allowed_principals": { "type": "keyword" },
      "updated_at": { "type": "date" }
    }
  }
}
```

Decision rules encoded here:

- **`dynamic: strict`**: unknown fields are rejected instead of being auto-mapped. Dynamic mapping guesses types from the first document seen and leads to mapping explosions and type conflicts.
- **`text` vs `keyword`**: analyzed `text` for matching; `keyword` for filters, facets, sorting, and exact IDs. A field needed for both gets a multi-field (`name` + `name.raw`).
- **Edge n-grams at index time only**, with a plain search analyzer — otherwise the query is also n-grammed and "lap" matches everything containing "la".
- **Synonyms at search time** (`synonym_graph` in the search analyzer): changing the list does not require reindexing, and multi-word synonyms are handled correctly in phrase queries. Index-time synonyms are faster per query but freeze the list into the index.
- **Language analysis**: stemming and stop words are language-specific. For multilingual content use one field per language (`title_en`, `title_de`) or one index per language, selected by a stored language code; a single stemmer over mixed languages degrades all of them. CJK text needs a dedicated tokenizer.
- **Shard count is fixed at creation** (changing it means reindex or split). Start with one primary shard per index unless the data is expected to exceed a few tens of gigabytes — the engine vendors' sizing guidance of tens of gigabytes per shard is the reference to check — because many small shards cost more than they return.

### 4.4 Zero-Downtime Reindexing with Aliases

A mapping or analyzer change on existing fields is not possible in place. Procedure:

1. Create `products_v8` with the new settings.
2. Add `products_v8` as a second write target so live changes reach both versions (indexer writes to each index in the write set; or pause the indexer, and replay the outbox from a recorded checkpoint after the backfill).
3. Backfill `products_v8` from the **source of truth** (keyset-paginated table scan through the same `build_document`), using external versions so that live updates arriving during the backfill win over older backfilled copies. The engine's own reindex API is acceptable when the new index can be derived from the old documents; it cannot add data the old index never had.
4. Verify: document counts by tenant, sampled document diffs, and the judged query set (§4.8) against the new index.
5. Swap the read alias atomically:

```json
{
  "actions": [
    { "remove": { "index": "products_v7", "alias": "products_read" } },
    { "add": { "index": "products_v8", "alias": "products_read" } },
    { "remove": { "index": "products_v7", "alias": "products_write" } },
    { "add": { "index": "products_v8", "alias": "products_write", "is_write_index": true } }
  ]
}
```

6. Keep `products_v7` for a rollback window (re-swap the alias), then delete it.

All actions in one alias request are applied atomically, so no query observes a moment with zero or two read indexes. During bulk backfill, temporarily setting replicas to zero and lengthening the refresh interval on the *new* index speeds loading; restore both before the swap. Meilisearch and Typesense provide equivalent mechanisms (index swap / collection aliases) — the procedure is the same.

### 4.5 Server-Side Query Construction with Mandatory Scope (TypeScript)

```ts
export interface Principal {
  readonly userId: string;
  readonly tenantId: string;
  readonly groupIds: readonly string[];
}

export interface SearchRequest {
  readonly q: string;
  readonly categories?: readonly string[];
  readonly limit?: number;
  readonly cursor?: string; // opaque, produced by a previous response
}

type SortValues = ReadonlyArray<string | number>;

const MAX_QUERY_LENGTH = 256;
const DEFAULT_LIMIT = 20;
const MAX_LIMIT = 100;
const SEARCH_TIMEOUT = '800ms'; // engine-side budget; pair with a slightly larger client timeout

function decodeCursor(cursor: string): SortValues {
  const parsed: unknown = JSON.parse(Buffer.from(cursor, 'base64url').toString('utf8'));
  if (!Array.isArray(parsed) || !parsed.every((v) => typeof v === 'string' || typeof v === 'number')) {
    throw new RangeError('invalid cursor');
  }
  return parsed;
}

export function encodeCursor(sort: SortValues): string {
  return Buffer.from(JSON.stringify(sort), 'utf8').toString('base64url');
}

export function buildProductQuery(principal: Principal, req: SearchRequest): Record<string, unknown> {
  const q = req.q.trim().slice(0, MAX_QUERY_LENGTH);
  const limit = Math.min(Math.max(req.limit ?? DEFAULT_LIMIT, 1), MAX_LIMIT);

  // Scope filters come ONLY from the authenticated principal. Nothing in `req` can remove them.
  const scopeFilters: Record<string, unknown>[] = [
    { term: { tenant_id: principal.tenantId } },
    { terms: { allowed_principals: [`user:${principal.userId}`, ...principal.groupIds.map((g) => `group:${g}`), 'tenant:all'] } },
  ];

  const facetFilters: Record<string, unknown>[] = [];
  if (req.categories && req.categories.length > 0) {
    facetFilters.push({ terms: { category: req.categories.slice(0, 50) } });
  }

  return {
    size: limit,
    timeout: SEARCH_TIMEOUT,
    track_total_hits: 10_000, // exact counts beyond this are rarely worth their cost
    query: {
      bool: {
        must: q.length === 0
          ? [{ match_all: {} }]
          : [{
              multi_match: {
                query: q,
                type: 'best_fields',
                fields: ['name^3', 'name.autocomplete', 'description'],
                fuzziness: 'AUTO',
                prefix_length: 1,
                operator: 'and',
              },
            }],
        filter: scopeFilters, // filter context: not scored, cacheable
      },
    },
    // Facet counts are computed over the scoped query BEFORE the user's facet selection...
    aggs: { categories: { terms: { field: 'category', size: 30 } } },
    // ...and the selection is applied afterwards, so sibling values keep their counts.
    ...(facetFilters.length > 0 ? { post_filter: { bool: { filter: facetFilters } } } : {}),
    sort: [{ _score: 'desc' }, { updated_at: 'desc' }, { _id: 'asc' }], // unique tiebreaker last
    ...(req.cursor ? { search_after: decodeCursor(req.cursor) } : {}),
    _source: ['name', 'category', 'price_minor', 'updated_at'],
    highlight: { fields: { name: {}, description: { fragment_size: 120, number_of_fragments: 1 } } },
  };
}
```

Never forward a client-supplied query DSL or filter expression to the engine: it lets the caller drop the tenant filter, run expensive scripts or regexes, or read arbitrary fields. The API accepts a small validated schema (`R-060`) and builds the engine query itself. For browser-direct search with Meilisearch or Typesense, issue per-user **tenant tokens / scoped API keys** that embed the filter server-side; never ship an unscoped search key to a client.

### 4.6 Pagination, Typo Tolerance, and Faceting Rules

**Pagination.**

| Technique | Use for | Limit |
|---|---|---|
| `from` + `size` (offset) | First few pages of a UI | Cost grows with offset on every shard; OpenSearch/Elasticsearch cap `from + size` (10,000 by default via `index.max_result_window`). Do not raise the cap; change technique |
| `search_after` with a deterministic sort and unique tiebreaker | Infinite scroll, API cursors, deep iteration | Forward-only; results can shift if the index changes between pages |
| `search_after` + point-in-time (PIT) snapshot | Consistent multi-page iteration, exports | PIT holds resources; set a short keep-alive and close it |
| Scroll API | Legacy bulk export | Superseded by PIT + `search_after` for most uses in current engine versions |

Expose the cursor as an opaque token (as in §4.5) and cap `limit` (`R-105`). Users who page past a few hundred results almost always need better filters, not deeper pages. Sorting on `_score` alone is not deterministic — ties reorder between requests and across replicas — so always append a unique field.

**Typo tolerance.**

- OpenSearch/Elasticsearch `fuzziness: "AUTO"` scales allowed edits with term length (no edits for very short terms, one edit for medium, two for longer terms). Add `prefix_length: 1` or more so the first characters must match — it cuts the candidate expansion sharply and avoids absurd matches.
- Meilisearch and Typesense enable typo tolerance by default with length-based thresholds; both let you disable it per attribute. Disable it for identifiers (SKU, order number, email) where a near-match is a wrong answer.
- Fuzzy matching is not a substitute for synonyms ("couch"/"sofa") or for stemming; use each tool for its own problem.
- Rank exact matches above fuzzy matches (a `should` clause with an exact `match_phrase` boost, or the engine's ranking rules) so tolerance widens recall without burying the precise hit.

**Faceting.**

- Facet on `keyword`/numeric fields only. Counts on high-cardinality fields are approximate in sharded engines unless you raise the per-shard candidate size.
- Multi-select facets ("brand A OR brand B") need counts computed *without* that facet's own filter — the `post_filter` plus per-facet filtered aggregations pattern — otherwise selecting one value zeroes out its siblings.
- Facets must be computed inside the tenant/permission scope. A facet count is data: "3 documents in category *Layoffs*" leaks even when the documents themselves are hidden.
- Cap the number of facet values returned and provide facet-value search for long lists.

### 4.7 Permission Filtering Strategies

| Strategy | How | Trade-off | Choose when |
|---|---|---|---|
| **Index-time ACL tokens** (`allowed_principals: ["user:42", "group:eng", "tenant:all"]`) + `terms` filter | Denormalize who may read onto each document | Fast, correct counts and facets; permission changes require re-indexing affected documents (group membership is resolved at query time, so only *document* sharing changes trigger reindex) | Default. Sharing changes are much rarer than searches |
| **Query-time allowlist of container IDs** (filter by project/folder IDs the user can access) | Resolve the user's accessible containers, filter `container_id` | No reindex on membership change; the ID list can grow large — engines cap clause counts and large lists hurt latency | Permissions are coarse (workspace/project level) and the per-user list is bounded (hundreds, not hundreds of thousands) |
| **Post-filtering** (search, then check each hit against the authorization service) | Over-fetch and discard | Broken pagination, wrong totals, facet and suggestion leakage, latency proportional to discarded hits | Only as a *second* check on top of one of the above when ACL staleness is unacceptable (defence in depth for revocations) |
| **Engine document-level security** | Role-bound queries enforced by the engine | Solid for a small number of static roles; awkward for per-user dynamic ACLs | Internal tools with role-based access |

Revocation lag: with index-time ACLs a revoked user can still find a document until the reindex lands. For sensitive content, do a late authoritative check when the document is *opened* (always) and optionally on the result page (post-filter as a second layer), and prioritize ACL-change events in the indexing queue. Also scope autocomplete/suggestions, "did you mean", and highlight snippets — each is a separate endpoint that can leak.

### 4.8 Relevance Tuning Method

1. **Build a judged query set**: 50–200 real queries sampled from logs across head (frequent), torso, and tail, each with graded relevant documents. The size is a pragmatic starting point — enough to detect regressions, small enough to maintain.
2. **Measure offline** with rank-aware metrics: nDCG@10 for graded judgments, MRR for navigational queries (one right answer), recall@k for retrieval feeding a re-ranker or LLM. Track zero-result rate separately.
3. **Change one thing at a time**: field boosts, phrase/proximity boost, minimum-should-match, recency or popularity functions (bounded — a multiplicative popularity boost without a ceiling turns every query into "most popular"), synonyms.
4. **Use the engine's explain output** to see why a document scored as it did before changing boosts.
5. **Validate online**: click-through rate at position, reformulation rate, zero-result rate, time-to-first-click; A/B test material changes. Clicks are position-biased — they confirm or refute, they do not replace judgments.
6. **Regression-gate**: run the judged set in CI against a seeded index for any change to analyzers, mappings, or query construction.

BM25 basics that explain most surprises: scores reward rare terms and penalize long fields, so a match in a short `name` outranks the same match in a long `description` even before boosts; scores are computed per shard, so small multi-shard indexes can rank inconsistently — one more reason to start with a single shard.

### 4.9 Hybrid Retrieval with Reciprocal Rank Fusion (Python)

Lexical (BM25) and vector scores are on unrelated scales, so adding them directly is unreliable. Reciprocal Rank Fusion combines *ranks*, needs no score normalization, and is a strong baseline before attempting learned re-ranking.

```python
from collections import defaultdict
from collections.abc import Sequence

RRF_K = 60  # conventional constant from the original RRF paper; dampens the weight of top ranks


def reciprocal_rank_fusion(
    ranked_lists: Sequence[Sequence[str]], *, k: int = RRF_K, limit: int = 20
) -> list[tuple[str, float]]:
    """Fuse several ranked lists of document IDs (best first) into one ranking.

    score(d) = sum over lists of 1 / (k + rank_of_d_in_list), rank starting at 1.
    Documents missing from a list simply contribute nothing for that list.
    """
    if k <= 0:
        raise ValueError("k must be positive")
    scores: dict[str, float] = defaultdict(float)
    for ranking in ranked_lists:
        seen: set[str] = set()
        for rank, doc_id in enumerate(ranking, start=1):
            if doc_id in seen:          # guard against duplicates within one list
                continue
            seen.add(doc_id)
            scores[doc_id] += 1.0 / (k + rank)
    fused = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    return fused[:limit]
```

Hybrid rules: apply the **same tenant and permission filters to both retrievers** — a vector index queried without the filter leaks exactly like a lexical one; fetch more candidates per retriever than the final page (for example 50–100 each for a page of 20) so fusion has overlap to work with; store the embedding model identifier with each vector and treat a model change as a reindex (§4.4); filtered approximate-nearest-neighbour search can lose recall when the filter is very selective — verify how your engine combines filters with kNN and test with small tenants.

---

## 5. Security & Performance Considerations

- **Engine exposure**: search clusters are never reachable from the public internet. Require authentication and TLS, restrict network access to the indexer and search API, and use separate credentials for read (search API) and write (indexer) with least privilege.
- **Query cost control**: cap query length, clause count, `limit`, facet sizes, and aggregation depth; set an engine-side `timeout` and a client timeout; reject or rewrite leading-wildcard and regex queries from users; rate limit search and autocomplete per user ([`resilience-rate-limiting.md`](resilience-rate-limiting.md)).
- **Injection**: with PostgreSQL FTS pass the user string as a bound parameter to `websearch_to_tsquery` (`R-061`). With HTTP engines build the request as structured JSON — never interpolate user text into a query-string DSL where operators and field names can be injected.
- **Sensitive data in the index**: the index is a second copy of the data with weaker access controls and its own backups/snapshots. Index only fields needed for matching, filtering, and display; keep secrets and unnecessary PII out; include the index in data-deletion and retention procedures.
- **Highlighting and snippets** return raw stored text — escape on output and request highlights only from fields the caller may read.
- **Refresh vs latency**: near-real-time engines make writes searchable after a refresh interval (around a second by default in OpenSearch/Elasticsearch). Forcing a refresh per write to get read-your-writes is expensive; instead show the user's own change optimistically from the primary store, or use a wait-for-refresh option on the few writes that need it.
- **Bulk indexing**: batch writes (hundreds to low thousands of documents or a few megabytes per request as a starting point), bound concurrency, and back off on `429`/rejection responses rather than retrying immediately — the engine is telling you its write queue is full.
- **Memory and shards**: heap pressure from too many shards or unbounded aggregations is the most common cluster failure. Monitor heap, rejected thread-pool tasks, search and indexing latency, and shard counts.
- **Degradation**: wrap search calls in a timeout and circuit breaker; on failure return an explicit "search temporarily unavailable" or a reduced PostgreSQL-backed result, never an empty list that looks like "no results".
- **Indexing lag as an SLI**: measure the age of the oldest unprocessed outbox row and the time from commit to searchable; alert on lag, not just on errors.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| Dual write to DB and index in the handler | Silent divergence after partial failure or reordered concurrent writes | Transactional outbox or CDC + idempotent, versioned indexer |
| Indexing the event payload instead of current state | Out-of-order events regress documents | Load current row; external versioning |
| App queries a concrete index name | Reindex requires a deploy and a visible outage | Read/write aliases with atomic swap |
| Changing analyzers "in place" by close/update/open | Old documents keep old tokens; inconsistent matching | New index, backfill, alias swap |
| Dynamic mapping in production | Type conflicts, field explosion, rejected documents | `dynamic: strict` with explicit mappings |
| Tenant filter supplied by the client or omitted on one endpoint | Cross-tenant leak via results, counts, facets, or suggestions | Single server-side query builder; scoped keys/filtered aliases; cross-tenant tests |
| Post-filtering permissions as the only control | Wrong totals, short pages, leaked facets | Filter inside the query; post-check only as a second layer |
| `from`/`size` deep pagination or raising `max_result_window` | Latency and heap spikes | `search_after` (+ PIT) with opaque cursors |
| Sorting only by `_score` | Duplicates and gaps across pages | Append a unique tiebreaker |
| Edge n-gram analyzer at search time too | Everything matches everything | N-gram at index time, standard analyzer at search time |
| Hard deletes with no tombstone event | Ghost documents that 404 on click | Outbox delete events or soft-delete; reconciliation job |
| Using the search index as the primary store | Data loss on mapping mistakes or cluster failure | Rebuildable projection from the database |
| Forcing refresh after every write | Indexing throughput collapse | Optimistic UI or selective wait-for-refresh |
| Tuning boosts from a single complaint | Regressions elsewhere, unnoticed | Judged query set + offline metrics in CI |
| Fuzzy matching on IDs, SKUs, emails | Wrong record returned confidently | Exact `keyword` match for identifiers |
| Adding raw BM25 and vector scores | One retriever dominates arbitrarily | Rank-based fusion (RRF) or a calibrated re-ranker |

---

## 7. Verification Checklist

- [ ] Engine choice is justified against §3.1; PostgreSQL FTS was considered first and rejected for a stated capability or scale reason.
- [ ] No request handler writes to the search engine directly; changes flow through an outbox or CDC stream.
- [ ] The indexer is idempotent, reads current source state, uses external versioning (or an equivalent guard), inspects per-item bulk results, and handles deletes via tombstones.
- [ ] A full rebuild from the source of truth exists, is documented, and has been exercised; a scheduled reconciliation compares source and index.
- [ ] Applications reference read/write aliases only; reindexing follows create → dual-write/replay → backfill → verify → atomic swap → retain for rollback.
- [ ] Mappings are explicit (`dynamic: strict`), with `keyword` fields for filters/facets/sort and separate index-time and search-time analyzers where n-grams or synonyms are used.
- [ ] Every query path — search, autocomplete, facets, suggestions, similar-items, vector retrieval — applies tenant and permission filters built server-side from the authenticated principal.
- [ ] Automated tests prove tenant A cannot retrieve, count, or facet tenant B's documents, and that a revoked permission is enforced at document open.
- [ ] Pagination uses `search_after` with a unique tiebreaker and opaque cursors; `limit` is capped; offset depth is bounded.
- [ ] Typo tolerance is disabled for identifier fields and exact matches outrank fuzzy ones.
- [ ] Query inputs are validated and bounded; engine timeouts, client timeouts, and rate limits are set; raw client DSL is never forwarded.
- [ ] A judged query set with offline metrics gates changes to analyzers, mappings, and query construction; online metrics (CTR, zero-result rate, reformulations) are tracked.
- [ ] Indexing lag and search latency are monitored with alerts; search failures degrade gracefully with an explicit message.
- [ ] The search cluster is private, authenticated, TLS-protected, uses separate read/write credentials, and stores no fields the product does not need.

<!-- devskill:eof path=sections/backend/search-indexing.md read-check=3499c5 -->
