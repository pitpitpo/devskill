# 📊 Analytics Warehouse Modeling & Product Analytics (`analytics-warehouse-modeling.md`)

> **Capability Focus**: OLTP vs OLAP, warehouse/lakehouse selection, dimensional modeling (grain, facts, dimensions, SCDs), dbt-style layered transformations with tests, incremental models, partitioning/clustering, metrics/semantic layer, product-analytics event schema and tracking plan, cost control, access governance  
> **Version Policy**: Evergreen standard — warehouse SQL dialects and transformation-tool YAML keys change between releases; inspect the project's manifests and verify current stable syntax dynamically (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting Analytics Engineering  
> **Applicability**: Analytics Engineers, Data Engineers, Backend/Product Engineers instrumenting events  
> **Governing Rules**: **R-063**, **R-077**, **R-100**, **R-115**, **R-144**  
> **Prerequisites**: SQL joins and window functions, relational modeling (`../database/postgresql-mastery.md`), pipeline idempotency ([`batch-streaming-pipelines.md`](batch-streaming-pipelines.md))  

---

## 1. Title, Metadata & Scope

Analytical systems rarely fail by crashing. They fail by returning two different answers to the same question. The recurring causes:

1. **Undeclared grain**: a fact table mixes order-level and line-level rows, so `SUM(amount)` double counts whenever someone joins it.
2. **Fan-out joins**: joining a fact to a non-unique dimension key silently multiplies rows.
3. **History overwritten**: a customer's segment is updated in place, so last year's revenue-by-segment report changes every time a customer upgrades.
4. **Metric drift**: "active user" is defined in four dashboards with four different filters.
5. **Analytics on the OLTP primary**: a dashboard query scans a production table and takes the application down with it.
6. **Unplanned event tracking**: `Button Clicked`, `button_click` and `clickedButton` all exist, with different properties, and none has an owner.
7. **Unbounded scans**: an unpartitioned multi-terabyte table is scanned in full by a scheduled query every five minutes.

This document covers choosing the analytical store, modeling it dimensionally, building it in tested layers, defining metrics once, designing product-analytics events, and controlling cost and access.

---

## 2. Core Philosophy & Golden Rules

> **"Declare the grain before writing the first column. One row means one thing, one metric has one definition, and history is never edited."**

1. **Grain first.** Write the sentence "one row per ___" for every table and enforce it with a uniqueness test. Every other modeling decision follows from it.
2. **Separate operational and analytical workloads.** Row stores serve point reads and writes; columnar stores serve scans and aggregates. Do not ask one engine to do both at scale.
3. **Facts are events or measurements; dimensions are context.** Facts are narrow, long and mostly additive numbers plus keys. Dimensions are wide, short and descriptive.
4. **Model history deliberately.** For each dimension attribute decide: overwrite (Type 1) or preserve (Type 2). The default "whatever the source does" is a decision made by accident.
5. **Layer transformations.** Raw is immutable; staging cleans one source at a time; intermediate composes; marts serve consumers. Business logic lives in exactly one layer.
6. **Test data like code.** Uniqueness, non-null and referential tests on every model's key; failures block deployment, not just alert.
7. **Define each metric once**, in a semantic layer or a single governed model, and have every dashboard read that definition.
8. **Events are an API.** A tracking plan specifies names, properties, types and owners; instrumentation is validated against it.
9. **Cost is a design input.** Partition and cluster to match query predicates; materialize what is read often; expire what is not read.

---

## 3. Architecture & Layered Model Flow

```
 SOURCES             RAW / BRONZE         STAGING / SILVER          MARTS / GOLD            CONSUMERS
┌───────────┐       ┌──────────────┐     ┌──────────────────┐     ┌────────────────────┐   ┌──────────────┐
│ OLTP (CDC)│──────▶│ Immutable,   │────▶│ stg_*: 1:1 with  │────▶│ dim_* (conformed)  │──▶│ BI dashboards│
│ Event log │──────▶│ source-shaped│     │ source; rename,  │     │ fct_* (declared    │   │ Notebooks    │
│ SaaS APIs │──────▶│ + load meta  │     │ cast, dedupe     │     │       grain)       │   │ Reverse ETL  │
└───────────┘       └──────────────┘     └────────┬─────────┘     └─────────┬──────────┘   │ ML features  │
                                                  ▼                         ▼              └──────▲───────┘
                                         ┌──────────────────┐     ┌────────────────────┐          │
                                         │ int_*: joins,    │────▶│ Semantic layer:    │──────────┘
                                         │ business logic   │     │ metrics, dims, ACL │
                                         └──────────────────┘     └────────────────────┘
        tests: source freshness ──▶ unique / not_null / relationships ──▶ metric reconciliation
```

### 3.1 OLTP vs OLAP

| Aspect | OLTP (operational) | OLAP (analytical) |
|---|---|---|
| Typical query | Fetch/update a few rows by key | Scan and aggregate many rows, few columns |
| Storage layout | Row-oriented | Column-oriented, compressed |
| Schema style | Normalized (3NF) to protect writes | Denormalized star schema to simplify reads |
| Concurrency | Many short transactions | Fewer, long, resource-heavy queries |
| Freshness | Current state | Minutes to a day behind; keeps history |
| Constraints | Enforced (FK, unique) | Often declared but not enforced — test them yourself |

The last row matters: several columnar warehouses accept primary/foreign key declarations as metadata without enforcing them. Check your engine's documentation and rely on tests, not declarations, for uniqueness.

### 3.2 Analytical Store Decision Table

| Situation | Reasonable choice | Why | Watch for |
|---|---|---|---|
| Data fits comfortably on one node; team already runs PostgreSQL | Read replica + materialized views / rollup tables | No new system; SQL you already know | Row store scan cost grows linearly; replica lag; never run analytics on the primary |
| Single-analyst or embedded analytics over files | In-process columnar engine (DuckDB-style) over Parquet | No cluster to operate; fast on one machine | Single-writer; not a shared multi-user service |
| SQL-first team, mixed BI workloads, minimal ops | Managed cloud warehouse (BigQuery / Snowflake / Redshift-class) | Separation of storage and compute, governance built in | Billing model (scan-based vs compute-time) shapes how you must optimize |
| Large semi-structured data, ML + SQL on the same data, multiple engines | Lakehouse: open table format (Iceberg / Delta-style) on object storage + query engines | Open files, engine choice, cheap storage | You operate compaction, snapshot expiry and the catalog |
| User-facing analytics with sub-second latency at high concurrency | Real-time OLAP store (ClickHouse / Druid / Pinot-class) | Built for fast aggregations over fresh data | Limited joins and updates; model wide, pre-joined tables |

Decision rule: choose by team skills and workload shape, not by maximum theoretical scale. Stay on the existing relational database until a measured problem appears (dashboards affecting production, queries exceeding acceptable latency after indexing and rollups). Moving later is cheap if raw data has been kept.

---

## 4. Concrete Production Code & Patterns

### 4.1 Declaring Grain: Facts and Dimensions

| Fact table type | Grain | Example | Measures |
|---|---|---|---|
| **Transaction** | One row per event | One row per order line | Fully additive (`quantity`, `net_amount`) |
| **Periodic snapshot** | One row per entity per period | One row per account per day | Semi-additive (`balance` sums across accounts, not across days) |
| **Accumulating snapshot** | One row per process instance, updated as it progresses | One row per order with `placed_at`, `paid_at`, `shipped_at` | Durations between milestones |

Measures are **additive** (sum across every dimension), **semi-additive** (sum across some; balances and inventory levels do not sum over time) or **non-additive** (ratios, percentages, distinct counts). Store the additive components (numerator and denominator) and compute ratios at query time; a stored average cannot be re-aggregated correctly.

```sql
-- Dimension: one row per customer VERSION (Type 2). Surrogate key identifies the version.
CREATE TABLE dim_customer (
    customer_key    bigint PRIMARY KEY,          -- surrogate key
    customer_id     text        NOT NULL,        -- natural/business key from the source
    customer_name   text        NOT NULL,
    segment         text        NOT NULL,        -- Type 2: history preserved
    country_code    text        NOT NULL,        -- Type 2
    email_token     text,                        -- Type 1: overwritten; tokenized upstream
    row_hash        text        NOT NULL,        -- hash of Type 2 attributes for change detection
    valid_from      timestamptz NOT NULL,
    valid_to        timestamptz NOT NULL DEFAULT '9999-12-31',
    is_current      boolean     NOT NULL DEFAULT true
);

-- Fact: GRAIN = one row per order line.
CREATE TABLE fct_order_line (
    order_line_id   text PRIMARY KEY,            -- grain key; tested unique
    order_id        text        NOT NULL,        -- degenerate dimension (no dim table)
    customer_key    bigint      NOT NULL REFERENCES dim_customer (customer_key),
    product_key     bigint      NOT NULL,
    order_date_key  integer     NOT NULL,        -- yyyymmdd key into dim_date
    ordered_at      timestamptz NOT NULL,
    quantity        integer     NOT NULL,
    gross_amount    numeric(18, 2) NOT NULL,
    discount_amount numeric(18, 2) NOT NULL,
    net_amount      numeric(18, 2) NOT NULL,
    currency_code   text        NOT NULL
);
```

Modeling rules that prevent wrong numbers:

- **Never mix grains.** Order-level shipping cost does not belong on an order-line fact unless allocated; put it on a separate order-grain fact, or allocate it explicitly and document the rule.
- **Surrogate keys on dimensions** decouple the warehouse from source key reuse and make Type 2 possible (one natural key, many versions).
- **Conformed dimensions**: `dim_customer` and `dim_date` are shared by every fact so that cross-process metrics line up. Two "customer" dimensions with different filters is how reports disagree.
- **Unknown member row**: load a `customer_key = -1` "Unknown" row and point late-arriving or missing references at it, so inner joins do not silently drop facts.
- **Many-to-many** (an order with several promotions) goes through a bridge table; joining it directly to the fact multiplies measures.
- **Star over snowflake** for marts: flatten hierarchy attributes (category, department) into the dimension. Columnar compression makes the repetition cheap, and every extra join is another chance of fan-out.

### 4.2 Slowly Changing Dimensions

| Type | Behavior | History kept | Use for |
|---|---|---|---|
| **0** | Never changes after insert | Original only | Signup date, original acquisition channel |
| **1** | Overwrite in place | None | Corrections, attributes where history has no analytical meaning (typo in a name) |
| **2** | Close the current row, insert a new version | Full | Attributes you report "as of the time": segment, plan, region, owner |
| **3** | Keep `current_x` and `previous_x` columns | One prior value | A single planned reorganization where both views are needed briefly |

Decision rule: ask "if this attribute changes, should last year's report change?" If no, Type 2. If yes, Type 1. Type 2 on every column bloats the dimension with versions nobody queries; apply it per attribute.

**Type 1 (overwrite):**

```sql
UPDATE dim_customer d
   SET email_token = s.email_token
  FROM stg_customers s
 WHERE d.customer_id = s.customer_id
   AND d.email_token IS DISTINCT FROM s.email_token;
```

**Type 2 (close and insert), two statements in one transaction:**

```sql
BEGIN;

-- 1. Close current versions whose tracked attributes changed.
UPDATE dim_customer d
   SET valid_to = s.updated_at,
       is_current = false
  FROM stg_customers s
 WHERE d.customer_id = s.customer_id
   AND d.is_current
   AND d.row_hash <> s.row_hash;

-- 2. Insert a new current version for new customers and for those just closed.
INSERT INTO dim_customer
    (customer_key, customer_id, customer_name, segment, country_code,
     email_token, row_hash, valid_from)
SELECT nextval('dim_customer_key_seq'),
       s.customer_id, s.customer_name, s.segment, s.country_code,
       s.email_token, s.row_hash, s.updated_at
  FROM stg_customers s
  LEFT JOIN dim_customer d
         ON d.customer_id = s.customer_id AND d.is_current
 WHERE d.customer_id IS NULL;

COMMIT;
```

After step 1, changed customers have no current row, so step 2's anti-join picks up both brand-new and changed customers. `row_hash` is computed in staging over the Type 2 attributes only, with a delimiter between fields and nulls coalesced to a sentinel so `('ab','c')` and `('a','bc')` do not collide. Validity intervals are half-open `[valid_from, valid_to)`.

**Point-in-time join (the reason Type 2 exists):**

```sql
SELECT d.segment, sum(f.net_amount) AS revenue
  FROM stg_order_lines f
  JOIN dim_customer d
    ON d.customer_id = f.customer_id
   AND f.ordered_at >= d.valid_from
   AND f.ordered_at <  d.valid_to
 GROUP BY d.segment;
```

Resolve this join once, when loading the fact, and store `customer_key`. Queries then use a plain equality join and get the as-of-the-time attributes for free. For "as currently classified" reporting, join through the natural key to the `is_current` row instead.

Invariants to test on every Type 2 dimension: exactly one `is_current` row per natural key; no overlapping intervals per natural key; no gaps between consecutive versions.

**Type 3:**

```sql
UPDATE dim_sales_rep
   SET previous_region = current_region,
       current_region  = 'EMEA-North',
       region_changed_at = now()
 WHERE sales_rep_id = 'rep_1042';
```

### 4.3 dbt-Style Layered Transformations with Tests

The layout below is tool-neutral in intent; file and key names follow dbt conventions. YAML keys for tests have been renamed across versions (for example `tests` and `data_tests`), so match the project's installed version.

```text
models/
├── staging/            stg_<source>__<entity>.sql   views; 1:1 with source; rename, cast, dedupe only
│   └── shop/
├── intermediate/       int_<entity>_<verb>.sql      joins and business rules; not exposed to BI
└── marts/
    ├── core/           dim_*.sql, fct_*.sql         conformed, tested, documented
    └── finance/        domain-specific rollups
```

```sql
-- models/staging/shop/stg_shop__order_lines.sql
with source as (
    select * from {{ source('shop', 'order_lines') }}
),

deduplicated as (
    select
        *,
        row_number() over (partition by id order by _loaded_at desc) as _rn
    from source
)

select
    cast(id as varchar)                as order_line_id,
    cast(order_id as varchar)          as order_id,
    cast(customer_id as varchar)       as customer_id,
    cast(product_id as varchar)        as product_id,
    cast(quantity as integer)          as quantity,
    cast(unit_price_cents as numeric) / 100 as unit_price,
    cast(discount_cents as numeric) / 100   as discount_amount,
    upper(currency)                    as currency_code,
    cast(created_at as timestamp)      as ordered_at,
    _loaded_at
from deduplicated
where _rn = 1
```

```yaml
# models/marts/core/_core__models.yml
version: 2

sources:
  - name: shop
    schema: raw_shop
    loaded_at_field: _loaded_at
    freshness:
      warn_after: {count: 6, period: hour}
      error_after: {count: 24, period: hour}
    tables:
      - name: order_lines
      - name: customers

models:
  - name: fct_order_line
    description: "One row per order line. Net amount excludes tax and shipping."
    config:
      contract:
        enforced: true
    columns:
      - name: order_line_id
        data_type: varchar
        description: "Grain key."
        data_tests:
          - unique
          - not_null
      - name: customer_key
        data_type: bigint
        data_tests:
          - not_null
          - relationships:
              to: ref('dim_customer')
              field: customer_key
      - name: currency_code
        data_type: varchar
        data_tests:
          - accepted_values:
              values: ['USD', 'EUR', 'GBP']
      - name: net_amount
        data_type: numeric
        data_tests:
          - not_null
```

The freshness thresholds are examples: set `warn_after` to roughly twice the expected load interval and `error_after` to the point where consumers are materially affected.

A custom (singular) test is a query that must return zero rows. This one guards the Type 2 invariant:

```sql
-- tests/assert_dim_customer_single_current_row.sql
select customer_id, count(*) as current_rows
from {{ ref('dim_customer') }}
where is_current
group by customer_id
having count(*) <> 1
```

And a reconciliation test, which catches fan-out and dropped rows that column tests cannot:

```sql
-- tests/assert_fct_order_line_reconciles_to_staging.sql
with mart as (select sum(net_amount) as total from {{ ref('fct_order_line') }}),
     stg  as (select sum(quantity * unit_price - discount_amount) as total
              from {{ ref('stg_shop__order_lines') }})
select mart.total as mart_total, stg.total as staging_total
from mart cross join stg
where abs(mart.total - stg.total) > 0.01
```

CI pattern: build changed models and their downstream dependants into an isolated schema, run tests there, and only then deploy. Running only the changed model misses the breakage it causes downstream.

### 4.4 Incremental Models

Full rebuild is the simplest correct strategy; keep it until the table is too large or slow to rebuild on schedule. Then:

| Strategy | Mechanism | Choose when | Risk |
|---|---|---|---|
| **Full refresh** | Recreate the table | Small/medium tables; logic changes often | Cost grows with history |
| **Append** | Insert new rows only | Immutable event logs with guaranteed no duplicates/late rows | Duplicates on re-run |
| **Merge on unique key** | Upsert by key | Mutable entities (orders that change status) | Merge scans the target unless pruned by partition |
| **Partition overwrite** (`insert_overwrite` / delete+insert) | Recompute and replace whole partitions | Event data partitioned by date with late arrivals | Must recompute a lookback window |

```sql
-- models/marts/core/fct_order_line.sql
{{
  config(
    materialized='incremental',
    unique_key='order_line_id',
    incremental_strategy='merge',
    on_schema_change='append_new_columns'
  )
}}

with lines as (
    select * from {{ ref('stg_shop__order_lines') }}
    {% if is_incremental() %}
    -- Reprocess a trailing window so late-arriving and corrected rows are merged.
    where _loaded_at >= (
        select coalesce(max(_loaded_at), cast('1970-01-01' as timestamp)) from {{ this }}
    ) - interval '3' day
    {% endif %}
)

select
    l.order_line_id,
    l.order_id,
    coalesce(c.customer_key, -1)                              as customer_key,
    cast(to_char(l.ordered_at, 'YYYYMMDD') as integer)        as order_date_key,
    l.ordered_at,
    l.quantity,
    l.quantity * l.unit_price                                 as gross_amount,
    l.discount_amount,
    l.quantity * l.unit_price - l.discount_amount             as net_amount,
    l.currency_code,
    l._loaded_at
from lines l
left join {{ ref('dim_customer') }} c
       on c.customer_id = l.customer_id
      and l.ordered_at >= c.valid_from
      and l.ordered_at <  c.valid_to
```

Rules for incremental models:

- **Filter on load time, not event time**, when selecting new rows; a late event has an old event time but a new load time. The three-day lookback here is an example — size it from the observed lateness of the source.
- **The model must produce the same result incremental or full.** Schedule a periodic full refresh (or a comparison job) to detect drift; an incremental model that cannot be rebuilt from raw is a liability.
- **Date/interval SQL is dialect-specific**; the expressions above need adapting per warehouse. Use the tool's cross-database macros where available.
- **Logic change means backfill.** Changing a column's formula in an incremental model only affects new rows unless you full-refresh or backfill the affected partitions.

### 4.5 Partitioning and Clustering

| Mechanism | What it does | Choose the column by |
|---|---|---|
| **Partitioning** | Physically splits the table so whole partitions are skipped | The predicate present in nearly every query — almost always a date |
| **Clustering / sort keys** | Orders data within partitions so blocks are skipped by min/max statistics | High-cardinality columns used in filters and joins (`customer_id`, `tenant_id`) |

- Partition at day granularity by default. Finer partitions multiply metadata and small files; engines have limits on partition count per table, so check before choosing hourly.
- Do not partition by a high-cardinality column such as `user_id`; cluster by it instead.
- Pruning only works when the filter is applied to the partition column directly. Wrapping it in a function or casting it often disables pruning; filter on the raw column.
- Some engines can require a partition filter on a table. Turn that on for large fact tables so an unfiltered scan is an error instead of a bill.
- Lakehouse tables need maintenance: compaction of small files and expiry of old snapshots, on a schedule.

### 4.6 Metrics / Semantic Layer

A metric is a name, an aggregation, a base table at a known grain, allowed dimensions, and filters. Define it once; generate SQL from the definition. The YAML below is tool-neutral and illustrative — map it to your semantic layer's actual schema.

```yaml
metrics:
  - name: net_revenue
    label: Net Revenue
    owner: team-finance-analytics
    description: Sum of order-line net amount, excluding tax, shipping and cancelled orders.
    model: fct_order_line
    aggregation: sum
    expression: net_amount
    time_dimension: ordered_at
    filters:
      - "order_status <> 'cancelled'"
    dimensions: [customer_segment, country_code, product_category]

  - name: weekly_active_users
    label: Weekly Active Users
    owner: team-product-analytics
    description: Distinct identified users with at least one qualifying event in a trailing 7-day window.
    model: fct_product_event
    aggregation: count_distinct
    expression: user_id
    time_dimension: occurred_at
    window: {count: 7, period: day}
    filters:
      - "event_name in ('Document Created', 'Document Edited', 'Comment Added')"
    non_additive: true

  - name: average_order_value
    label: Average Order Value
    owner: team-finance-analytics
    type: ratio
    numerator: net_revenue
    denominator: order_count
```

Rules: ratio metrics reference their component metrics so they re-aggregate correctly at any grain; distinct counts are flagged non-additive so nobody sums daily actives into a weekly number; every metric has an owner and a prose definition that states what is excluded. Changing a metric definition is a breaking change for its consumers — version it or announce it.

### 4.7 Product Analytics Event Schema and Tracking Plan

**Naming**: `Object Action` in past tense with one casing convention for the whole plan (`Order Completed`, `Invite Sent`). Properties in `snake_case`. Never encode variable data in the event name (`Clicked Pricing Button Blue`); it belongs in properties.

**Envelope** (same for every event) versus **properties** (per event):

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Order Completed",
  "type": "object",
  "required": ["event", "message_id", "anonymous_id", "timestamp", "schema_version", "properties"],
  "additionalProperties": false,
  "properties": {
    "event": {"const": "Order Completed"},
    "message_id": {"type": "string", "format": "uuid", "description": "Client-generated; warehouse dedupes on it"},
    "anonymous_id": {"type": "string", "description": "Device/browser id assigned before login"},
    "user_id": {"type": ["string", "null"], "description": "Stable internal id once identified; never an email"},
    "timestamp": {"type": "string", "format": "date-time", "description": "Client event time, UTC"},
    "sent_at": {"type": "string", "format": "date-time", "description": "Client clock at flush; used to correct skew"},
    "schema_version": {"type": "integer", "minimum": 1},
    "context": {
      "type": "object",
      "properties": {
        "app_version": {"type": "string"},
        "platform": {"enum": ["web", "ios", "android", "server"]},
        "locale": {"type": "string"}
      }
    },
    "properties": {
      "type": "object",
      "required": ["order_id", "revenue_cents", "currency", "item_count"],
      "additionalProperties": false,
      "properties": {
        "order_id": {"type": "string"},
        "revenue_cents": {"type": "integer", "minimum": 0},
        "currency": {"type": "string", "pattern": "^[A-Z]{3}$"},
        "item_count": {"type": "integer", "minimum": 1},
        "coupon_code": {"type": ["string", "null"]}
      }
    }
  }
}
```

**Tracking plan** (the reviewed source of truth; schemas and typed client code are generated from it):

```yaml
events:
  - name: Order Completed
    owner: team-checkout
    status: live
    schema_version: 2
    trigger: Server confirms payment capture. Emitted server-side, once per order.
    source: server
    answers: ["Checkout conversion", "Revenue by acquisition channel"]
    properties:
      order_id: {type: string, required: true}
      revenue_cents: {type: integer, required: true, note: "Net of discounts, before tax"}
      currency: {type: string, required: true}
      item_count: {type: integer, required: true}
      coupon_code: {type: string, required: false}
    pii: none

  - name: Checkout Started
    owner: team-checkout
    status: live
    schema_version: 1
    trigger: User lands on the first checkout step with a non-empty cart.
    source: client
    answers: ["Checkout funnel entry"]
    properties:
      cart_id: {type: string, required: true}
      item_count: {type: integer, required: true}
    pii: none
```

Design rules:

- **Emit business-critical events server-side.** Client events are lost to ad blockers, closed tabs and offline devices; revenue and conversion events should come from the system of record. Use client events for UI interaction.
- **Three timestamps**: client `timestamp`, client `sent_at`, server `received_at`. Corrected event time is `received_at - (sent_at - timestamp)`, which removes client clock error. Keep all three.
- **Identity**: assign `anonymous_id` before login, attach `user_id` on identification, and record the link so pre-login activity can be stitched. Keep an identity-mapping table instead of rewriting historical events.
- **Deduplicate on `message_id`** in staging; client SDKs retry.
- **Every event answers a named question** (`answers:`). Events without one are not instrumented. This is the main defense against tracking sprawl.
- **Validate in CI and at ingestion**: reject or quarantine events that fail the schema instead of landing them in the main table; report violation counts by event and app version.
- **No PII in properties**: ids, not emails or names. Free-text fields (search queries, form inputs) routinely contain personal data — exclude them or route them to a restricted table (R-077).
- **Evolve additively**: add optional properties; never repurpose a property name with a new meaning. A meaning change is a new event or a new `schema_version` with both handled downstream.
- **Respect consent state**: the client must not emit analytics events before the applicable consent is given, and consent status should travel in `context` so the warehouse can filter.

### 4.8 Access Governance

```sql
-- Role-per-purpose, least privilege. Syntax shown is PostgreSQL-style; adapt per warehouse.
CREATE ROLE analyst_core NOLOGIN;
CREATE ROLE analyst_restricted_pii NOLOGIN;

REVOKE ALL ON SCHEMA raw, staging FROM PUBLIC;
GRANT USAGE ON SCHEMA marts TO analyst_core;
GRANT SELECT ON ALL TABLES IN SCHEMA marts TO analyst_core;
ALTER DEFAULT PRIVILEGES IN SCHEMA marts GRANT SELECT ON TABLES TO analyst_core;

-- Column-level protection via a masking view for general analysts.
CREATE VIEW marts.dim_customer_masked AS
SELECT customer_key, customer_id, segment, country_code, valid_from, valid_to, is_current
  FROM marts.dim_customer;

REVOKE SELECT ON marts.dim_customer FROM analyst_core;
GRANT SELECT ON marts.dim_customer_masked TO analyst_core;
GRANT SELECT ON marts.dim_customer TO analyst_restricted_pii;

-- Row-level security for multi-tenant or regional restrictions.
ALTER TABLE marts.fct_order_line ENABLE ROW LEVEL SECURITY;
CREATE POLICY region_scope ON marts.fct_order_line
    FOR SELECT TO analyst_core
    USING (region_code = current_setting('app.region_code', true));
```

- Raw and staging are for pipelines and a small set of engineers; consumers read marts and the semantic layer.
- Tag columns with a classification (`pii`, `financial`, `public`) in model metadata and drive masking policies from the tags, so a new PII column is masked by default rather than by someone remembering.
- BI tools that connect with a single service account bypass per-user policies. Either pass user identity through to the warehouse or enforce the restriction in the semantic layer (R-063).
- Enable and retain query audit logs; they answer both "who accessed this" and "is this table used at all".
- Retention is part of governance: set expiry on raw event partitions and honor deletion requests in every layer, including derived tables and extracts.

---

## 5. Security & Performance Considerations

**Security**

- **Exports are the usual leak**: scheduled CSV extracts, notebook outputs and spreadsheet syncs copy governed data to ungoverned places. Inventory them and prefer live governed connections.
- **Service-account sprawl**: one credential per tool with the minimum schemas, rotated, rather than one shared admin credential in every integration.
- **Non-production copies** of the warehouse must be masked or synthetic; analysts' sandboxes are production data unless proven otherwise.
- **Small-cell disclosure**: aggregates over very small groups can identify individuals. Suppress or bucket groups below a minimum size in externally shared reports; the minimum is a policy choice for your data, not a universal constant.

**Performance and cost**

Know the billing model before optimizing, because the levers differ:

| Billing model | You pay for | Primary levers |
|---|---|---|
| Scan-based (on-demand) | Bytes read by each query | Partition pruning, clustering, selecting fewer columns, materializing repeated aggregates |
| Compute-time (virtual warehouse / cluster) | Time compute is running, by size | Auto-suspend, right-sizing, workload separation, query queuing, avoiding always-on schedules |
| Provisioned capacity | Reserved slots/nodes | Scheduling to flatten peaks, workload priorities |

- `SELECT *` on a columnar store reads every column; name the columns. On scan-billed engines a `LIMIT` generally does not reduce bytes scanned for a full-table read.
- **Materialization ladder**: view → table → incremental table → pre-aggregated rollup. Move a model up only when measured read cost or latency justifies it.
- **Per-team attribution**: label queries/jobs with team and model name so cost reports can be grouped; unowned cost is never optimized.
- **Guardrails**: per-query byte or time limits, per-user quotas and budget alerts. These convert a runaway query from an invoice into an error.
- **Dashboards refresh more often than data changes**: align BI refresh schedules with pipeline cadence and cache results.
- **Approximate distinct counts** (HyperLogLog-style functions) are much cheaper than exact ones on large tables; use them where a small error is acceptable and say so in the metric definition.
- **Find dead models** from query logs and delete them; every scheduled model nobody reads costs compute on every run.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Why it fails | Do instead |
|---|---|---|
| Fact table without a declared grain | Measures double count as soon as it is joined | State "one row per ___" and test the key unique |
| Joining facts to facts directly | Many-to-many multiplication | Aggregate each to a shared grain first, then join (drill-across) |
| Storing ratios/averages as measures | Cannot be re-aggregated | Store numerator and denominator |
| Type 1 on attributes used for historical reporting | Past reports change retroactively | Type 2 on those attributes |
| Type 2 on everything | Dimension explodes with meaningless versions | Choose per attribute |
| Natural keys as fact foreign keys with Type 2 dims | Join returns every version (fan-out) | Resolve to surrogate key at load |
| Inner join to a dimension with missing members | Facts silently disappear | Unknown-member row and `coalesce(key, -1)` |
| Business logic in the BI tool | Same metric defined differently per dashboard | Semantic layer or governed mart |
| Incremental model never full-refreshed | Drifts from what raw would produce | Scheduled rebuild or comparison check |
| Filtering incremental loads on event time | Late events permanently missed | Filter on load time with a lookback |
| Trusting declared-but-unenforced constraints | Duplicates exist despite a "primary key" | Uniqueness tests in the pipeline |
| Function on the partition column in `WHERE` | Pruning disabled; full scan | Filter the raw partition column |
| Event names with embedded variables | Unbounded distinct events, unusable funnels | Fixed name + properties |
| Emails or names as `user_id` | PII in every table and every tool | Opaque stable id; PII only in a restricted dimension |
| Timezone-naive timestamps | Daily numbers shift with the viewer's or server's zone | Store UTC; define the reporting timezone per metric |
| Dashboards on the OLTP primary | Analytical scans degrade production | Replica or warehouse |

---

## 7. Verification Checklist

- [ ] Every fact and dimension has a written grain statement and a passing uniqueness test on its key.
- [ ] Analytical queries do not run against the operational primary database.
- [ ] Each dimension attribute has an explicit SCD type; Type 2 dimensions pass single-current-row and no-overlap tests.
- [ ] Facts reference dimensions by surrogate key resolved at load time; an unknown-member row exists.
- [ ] Models are layered (raw → staging → intermediate → marts); staging models are 1:1 with sources and contain no business logic.
- [ ] Keys have `unique` + `not_null` tests, foreign keys have relationship tests, and at least one reconciliation test compares marts to source totals.
- [ ] Source freshness thresholds are defined and alert an owner.
- [ ] CI builds and tests changed models plus downstream dependants in an isolated schema before deployment.
- [ ] Incremental models select by load time with a documented lookback and are periodically verified against a full rebuild.
- [ ] Large tables are partitioned on the dominant filter column and, where supported, require a partition filter.
- [ ] Each shared metric is defined once with an owner, exclusions and additivity noted.
- [ ] A tracking plan exists; every event has an owner, trigger, schema and the question it answers; events are validated against schemas in CI and at ingestion.
- [ ] Events carry `message_id`, anonymous and identified ids, and client/server timestamps; revenue-critical events are emitted server-side.
- [ ] PII columns are classified and masked by default; consumers have no access to raw/staging; audit logging is on.
- [ ] Cost guardrails (query limits, budget alerts, auto-suspend or equivalent) are configured, and cost is attributable per team or model.

<!-- devskill:eof path=sections/data-engineering/analytics-warehouse-modeling.md read-check=736871 -->
