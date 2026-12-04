# 🧩 Data Modeling & Multi-Tenancy (`data-modeling-multitenancy.md`)

> **Capability Focus**: Normalization decisions, key selection, constraints as invariants, money/time types, soft delete and audit history, tenancy isolation models, Row-Level Security, noisy-neighbor control
> **Version Policy**: Evergreen — SQL targets PostgreSQL; verify feature availability against the deployed major version (`R-281`, `R-282`)
> **Classification**: Cross-Cutting Data Architecture
> **Applicability**: Backend engineers, data architects, SaaS platform teams
> **Governing Rules**: **R-012**, **R-075**, **R-106**, **R-108**, **R-114**, **R-220**
> **Prerequisites**: [`postgresql-mastery.md`](postgresql-mastery.md), [`schema-migrations.md`](schema-migrations.md)

---

## 1. Title, Metadata & Scope

A schema outlives every service written against it. Four mistakes are expensive to reverse because they spread into every query and every row:

1. **Tenancy added later.** Retrofitting `tenant_id` means a backfill, new composite keys, and an audit of every query.
2. **Invariants kept only in application code.** Two concurrent requests both pass the check, then both write.
3. **Lossy types.** Floats for money, timestamps without a zone, free-text status columns.
4. **History overwritten.** Nobody can answer "what was the price when the order was placed?"

This guide covers logical modeling and isolation. Index and lock mechanics are in [`postgresql-mastery.md`](postgresql-mastery.md); changing a live schema is in [`schema-migrations.md`](schema-migrations.md).

---

## 2. Core Philosophy & Golden Rules

> **Make illegal states unrepresentable in the database, and make the tenant boundary part of the key.**

1. **Normalize until a measured read forces otherwise.** Every denormalized copy needs a named owner that keeps it correct.
2. **A rule that must hold under concurrency is a constraint**, not an `if` (`R-106`).
3. **Copy facts that were true at a moment** (unit price, tax rate, address) onto the transaction row. This is recording history, not denormalizing.
4. **Every tenant-owned table carries `tenant_id NOT NULL`**, and foreign keys between tenant-owned tables include it (`R-075`).
5. **Money is an integer of minor units or `numeric`, always beside a currency code** (`R-220`).
6. **Instants are `timestamptz`. Future local appointments also store the IANA zone**, because zone rules can change after the booking.

---

## 3. Architecture & Decision Tables

```text
request ── authenticate ──► verified tenant_id
                               │
            BEGIN; set_config('app.tenant_id', $1, true)   -- transaction-local
                               │
     query ──► RLS policy (tenant_id = current tenant) ──► rows
                               │
            composite FK (tenant_id, id) blocks cross-tenant references
```

### 3.1 Tenancy isolation model

| Model | Isolation | Migration cost | Per-tenant restore | Choose when | Avoid when |
|---|---|---|---|---|---|
| **Shared tables + `tenant_id` + RLS** | Logical | One migration | Hard: selective export | Default; many small tenants | A contract demands physical separation |
| **Schema per tenant** | Namespace | N migrations, partial-failure states | Moderate (`pg_dump -n`) | Tens to low hundreds of tenants with schema variation | Thousands of tenants: catalog growth slows planning and dumps |
| **Database per tenant** | Strong | N migrations + N pools | Easy | Regulated or very large tenants | Self-serve sign-up at scale |
| **Hybrid (shared + dedicated)** | Mixed | Two paths to test | Mixed | A few large customers pay for isolation | The team cannot staff both paths |

Keep a `tenant → placement` lookup from day one even if it always returns the same database. It makes moving to the hybrid model a data migration instead of a rewrite.

### 3.2 Primary keys

| Key | Strength | Weakness | Use for |
|---|---|---|---|
| `bigint` identity | 8 bytes, ordered, readable | Enumerable; needs the database to allocate | Internal tables, high-volume facts |
| UUIDv7 / ULID | Client-generated, roughly time-ordered inserts | 16 bytes; reveals creation time | Public IDs, offline creation, merging shards |
| UUIDv4 | Reveals nothing | Random inserts scatter B-tree pages | Low-volume or sensitive identifiers |
| Natural key | Meaningful | Changes when the business changes | ISO codes only |

An unguessable ID is not authorization. Always check ownership (`R-063`).

### 3.3 Fixed sets of values

| Option | Add value | Remove value | Extra attributes | Choose when |
|---|---|---|---|---|
| `text` + `CHECK` | Replace the constraint | Replace the constraint | No | Small set owned by code |
| Native enum | `ALTER TYPE ... ADD VALUE` | Not directly supported | No | Stable set, compact storage matters |
| Lookup table + FK | `INSERT` | Deactivate the row | Yes | Labels, ordering, or admin-managed values |

### 3.4 Soft delete

| Approach | Cost | Choose when |
|---|---|---|
| Hard delete + audit row | Cheap reads | Default; needed for erasure duties |
| `deleted_at` column | Every query and unique index must account for it | Users need undo |
| Move to archive table | Two schemas to migrate | Long retention, hot table must stay small |

A soft-deleted row is still personal data. Pair it with a purge job.

---

## 4. Concrete Production Code & Patterns

### 4.1 Tenant-safe schema

```sql
CREATE TABLE tenants (
    id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200)
);

CREATE TABLE customers (
    tenant_id  bigint NOT NULL REFERENCES tenants (id),
    id         bigint GENERATED ALWAYS AS IDENTITY,
    email      text NOT NULL,
    deleted_at timestamptz,
    PRIMARY KEY (tenant_id, id)
);

-- Uniqueness applies per tenant and only to live rows.
CREATE UNIQUE INDEX customers_live_email
    ON customers (tenant_id, lower(email)) WHERE deleted_at IS NULL;

CREATE TABLE invoices (
    tenant_id    bigint NOT NULL REFERENCES tenants (id),
    id           bigint GENERATED ALWAYS AS IDENTITY,
    customer_id  bigint NOT NULL,
    status       text NOT NULL DEFAULT 'draft'
                 CHECK (status IN ('draft', 'issued', 'paid', 'void')),
    amount_minor bigint NOT NULL CHECK (amount_minor >= 0),
    currency     char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    issued_at    timestamptz,
    PRIMARY KEY (tenant_id, id),
    -- The composite FK makes a cross-tenant reference impossible.
    FOREIGN KEY (tenant_id, customer_id) REFERENCES customers (tenant_id, id),
    CHECK (status = 'draft' OR issued_at IS NOT NULL)
);

CREATE INDEX invoices_tenant_recent ON invoices (tenant_id, issued_at DESC);
```

Lead tenant-scoped indexes with `tenant_id`: nearly every query filters on it.

### 4.2 Row-Level Security as a backstop

```sql
CREATE ROLE app_user NOLOGIN NOBYPASSRLS;
GRANT SELECT, INSERT, UPDATE, DELETE ON customers, invoices TO app_user;

ALTER TABLE customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE customers FORCE ROW LEVEL SECURITY;
ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices FORCE ROW LEVEL SECURITY;

CREATE POLICY customers_tenant ON customers
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint);

CREATE POLICY invoices_tenant ON invoices
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint);
```

- With no setting, the expression is `NULL`, no row matches, and the query **fails closed**.
- `NULLIF` matters: once a custom setting has been used in a session it reads back as an empty string, and `''::bigint` raises an error.
- Table owners skip RLS unless it is `FORCE`d. Superusers and `BYPASSRLS` roles always skip it, so the application must connect as neither.
- The third argument of `set_config` must be `true` (transaction-local). A session-level setting leaks to the next client through a transaction-mode pooler.

```python
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg


@contextmanager
def tenant_transaction(conn: psycopg.Connection, tenant_id: int) -> Iterator[psycopg.Cursor]:
    """Run one transaction scoped to a tenant ID taken from a verified credential."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),))
        yield cur
```

Keep the explicit `WHERE tenant_id = ...` in queries as well: it documents intent and helps the planner.

### 4.3 Preventing overlapping bookings without a race

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE bookings (
    tenant_id bigint NOT NULL REFERENCES tenants (id),
    room_id   bigint NOT NULL,
    during    tstzrange NOT NULL CHECK (NOT isempty(during)),
    EXCLUDE USING gist (tenant_id WITH =, room_id WITH =, during WITH &&)
);
```

A `SELECT` followed by an `INSERT` cannot guarantee this under concurrency; the exclusion constraint can. Half-open ranges (`[)`) allow back-to-back bookings.

### 4.4 Audit history

```sql
CREATE TABLE audit_log (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id  bigint NOT NULL,
    table_name text NOT NULL,
    action     text NOT NULL,
    actor      text,
    old_row    jsonb,
    new_row    jsonb,
    at         timestamptz NOT NULL DEFAULT now()
);

CREATE FUNCTION write_audit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    INSERT INTO audit_log (tenant_id, table_name, action, actor, old_row, new_row)
    VALUES (
        CASE WHEN TG_OP = 'DELETE' THEN OLD.tenant_id ELSE NEW.tenant_id END,
        TG_TABLE_NAME, TG_OP, current_setting('app.actor', true),
        CASE WHEN TG_OP = 'INSERT' THEN NULL ELSE to_jsonb(OLD) END,
        CASE WHEN TG_OP = 'DELETE' THEN NULL ELSE to_jsonb(NEW) END
    );
    RETURN NULL;
END $$;

CREATE TRIGGER invoices_audit AFTER INSERT OR UPDATE OR DELETE ON invoices
    FOR EACH ROW EXECUTE FUNCTION write_audit();
```

Grant the application no `UPDATE` or `DELETE` on `audit_log`. Full-row JSON copies personal data, so exclude sensitive columns and set a retention period.

### 4.5 Isolation test

```python
def test_tenant_cannot_see_or_write_other_tenant(conn, tenant_a, tenant_b, invoice_of_b):
    with tenant_transaction(conn, tenant_a) as cur:
        cur.execute("SELECT count(*) FROM invoices WHERE id = %s", (invoice_of_b,))
        assert cur.fetchone()[0] == 0
        cur.execute("UPDATE invoices SET status = 'void' WHERE id = %s", (invoice_of_b,))
        assert cur.rowcount == 0
```

Connect as the application role. The same test run as a superuser passes through RLS and proves nothing. Add a catalog test that reports every table with a `tenant_id` column lacking forced RLS. Run against the examples here it returns `bookings` and `audit_log`: the first needs the same policy, the second is an explicit allowlist entry if the app role cannot read it.

```sql
SELECT c.relname
FROM pg_class c
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'tenant_id' AND NOT a.attisdropped
WHERE c.relkind IN ('r', 'p') AND NOT (c.relrowsecurity AND c.relforcerowsecurity);
```

---

## 5. Security & Performance Considerations

- **RLS cost**: policies are predicates. Keep them to a simple indexed comparison; a subquery per row becomes the bottleneck.
- **Existence leaks**: unique and foreign-key checks bypass RLS. A *global* unique index on `email` reveals that another tenant uses it; scope uniqueness by tenant.
- **Views** run with their owner's rights unless created with `security_invoker` (PostgreSQL 15 or later), so a view can silently bypass RLS.
- **Noisy neighbors**: set `statement_timeout` for the app role, cap concurrency per tenant in the application, and put heavy exports on a replica or queue. Connection limits per role do not help when all tenants share a role.
- **Skew**: one tenant holding most rows gives poor generic plans. Inspect per-tenant row counts, and partition or relocate that tenant.
- **Caches and queues need the tenant too**: include `tenant_id` in cache keys, job payloads, object-storage prefixes and search filters. RLS protects only the database.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-pattern | Failure | Correct approach |
|---|---|---|
| Tenant ID read from a header or body | Caller chooses the tenant | Derive it from the verified session or token |
| `SET app.tenant_id` (session) with a pooler | Next request inherits the tenant | `set_config(..., true)` inside the transaction |
| Application connects as table owner, no `FORCE` | RLS silently skipped | Separate non-owner role |
| FK on `id` alone | Row can reference another tenant | Composite FK including `tenant_id` |
| `float` money | Rounding drift | Minor units or `numeric` |
| Assuming two decimals in every currency | Wrong by 100× for JPY | Use the ISO 4217 exponent |
| Plain unique index with soft delete | Cannot re-create a deleted email | Partial unique index |
| Entity-attribute-value tables | No types, constraints or usable plans | Columns, plus `jsonb` for truly open attributes |
| Polymorphic `owner_type` / `owner_id` | No foreign key possible | One nullable FK per type with `CHECK (num_nonnulls(...) = 1)` |

---

## 7. Verification Checklist

- [ ] The tenancy model is recorded as a decision with revisit triggers (`decisions.md`).
- [ ] Every tenant-owned table has `tenant_id NOT NULL` and composite foreign keys.
- [ ] RLS is enabled and forced; the app role is not owner, superuser or `BYPASSRLS`.
- [ ] Isolation tests cover read, update, delete and insert as the app role.
- [ ] The catalog check for missing RLS runs in CI.
- [ ] Uniqueness and concurrency invariants are constraints with a concurrent test.
- [ ] Money carries a currency; instants are `timestamptz`.
- [ ] Soft-deleted and audit data have a purge schedule.
- [ ] Cache keys, jobs, files and search include the tenant.

<!-- devskill:eof path=sections/database/data-modeling-multitenancy.md read-check=194c2c -->
