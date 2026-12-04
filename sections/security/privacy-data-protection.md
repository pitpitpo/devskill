# 🕶️ Privacy & Data Protection Engineering (`privacy-data-protection.md`)

> **Capability Focus**: Data Classification, Minimization, PII Inventory, Consent Records, Retention & Deletion (incl. Backups), Data-Subject Export & Erasure, Pseudonymization vs Anonymization, Field-Level Encryption, Log Redaction, Cross-Border Data Flows  
> **Version Policy**: Evergreen standard — privacy law differs by jurisdiction and changes over time; this document teaches engineering mechanisms and is not legal advice. Confirm obligations with counsel or a privacy officer (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting Data Engineering & Security  
> **Applicability**: Any system that stores, processes, logs, or exports data about identifiable people  
> **Governing Rules**: **R-060**, **R-066**, **R-075**, **R-077**, **R-083**, **R-144**, **R-152**, **R-161**  
> **Prerequisites**: Envelope encryption and key management ([`secrets-management-cryptography.md`](secrets-management-cryptography.md)), LINDDUN threat categories ([`threat-modeling.md`](threat-modeling.md))  

---

## 1. Title, Metadata & Scope

Privacy failures are mostly engineering failures that were invisible until someone asked a question the system could not answer:

1. **"What do you hold about me?"** — personal data is spread across the primary database, search index, analytics warehouse, object storage, caches, logs, and three vendors, with no inventory.
2. **"Delete it."** — the row is soft-deleted; the copies in the warehouse, the search index, the email provider, and last night's backup remain.
3. **"Why do you still have this?"** — nothing ever expires because no table has a retention rule.
4. **"Who saw it?"** — support tools and logs expose full records to anyone with access, and nothing records reads.
5. **"It was anonymized."** — it was pseudonymized, and the join key was in the same warehouse.

This document provides the mechanisms to answer those questions: an inventory that lives with the schema, retention enforced by jobs, an export/erasure pipeline that reaches every store, and the encryption and redaction patterns that limit exposure meanwhile. Regulations (GDPR, CCPA/CPRA, LGPD, HIPAA, and others) differ in scope and detail; where a legal threshold matters, the text says "confirm with counsel" instead of asserting one.

---

## 2. Core Philosophy & Golden Rules

> **"Collect less, know where it is, keep it only as long as it has a purpose, and make deletion a tested code path."**

1. **Minimization is the strongest control.** Data that was never collected cannot be breached, subpoenaed, mis-joined, or forgotten in a backup. Every personal field needs a stated purpose; "might be useful later" is not one.
2. **Classification is declared at the schema, not in a wiki.** Each column carrying personal data is tagged where it is defined, so tooling (redaction, export, erasure, access control) reads the same source of truth.
3. **One identifier ties a person's data together.** Every store holding personal data keys it by a stable internal subject ID, never by email or name, so it can be found and removed.
4. **Retention is a property with an enforcing job.** A retention period without a scheduled purge and a test is a statement of intent.
5. **Deletion reaches derived data**: search indexes, caches, warehouses, vendor systems, and — on a defined schedule — backups.
6. **Pseudonymized data is still personal data.** Only data that cannot reasonably be re-linked to a person, by anyone, counts as anonymous; assume a dataset is personal until that has been argued and reviewed.
7. **Logs are a data store.** Personal data and secrets are redacted before emission (`R-144`), and logs have their own retention.
8. **Access to personal data is itself audited** (`R-083`, `R-152`): bulk exports, support impersonation, and administrative reads leave a record.
9. **Consent and purpose are recorded as data**, versioned and timestamped, and checked at the point of use — not inferred from the presence of a row.
10. **Non-production environments never receive real personal data** unless it has been masked or synthesized.

---

## 3. Architecture & Data Lifecycle (diagram)

```
   COLLECT ──────► STORE ───────────► USE ───────────► SHARE ─────────► EXPIRE / ERASE
   minimize        classify           purpose +        processors       retention job
   validate        encrypt fields     consent check    listed in        erasure pipeline
   record consent  key by subject_id  redact logs      inventory        crypto-shred

 ┌──────────────────────────────────────────────────────────────────────────────────────┐
 │                         Data inventory (schema-level tags)                           │
 │   table.column → classification, purpose, retention, subject key, processors         │
 └───────────────┬──────────────────────────────────────────────────────┬───────────────┘
                 │ drives                                               │ drives
                 ▼                                                      ▼
 ┌───────────────────────────────┐                     ┌────────────────────────────────┐
 │ Runtime controls              │                     │ Subject request pipeline       │
 │  • log redaction              │                     │  export:  fan-out → collect →  │
 │  • field encryption           │                     │           package → deliver    │
 │  • access policy / masking    │                     │  erasure: fan-out → delete →   │
 │  • retention purge jobs       │                     │           verify → record      │
 └───────────────────────────────┘                     └───────────────┬────────────────┘
                                                                       │ per-store handlers
          ┌───────────────┬────────────────┬───────────────┬───────────┴───┬──────────────┐
          ▼               ▼                ▼               ▼               ▼              ▼
     Primary DB      Search index     Object storage    Warehouse       Vendors       Backups
     (rows)          (documents)      (files)           (events)        (APIs)        (expiry +
                                                                                       replay log)
```

### 3.1 Data classification

Four levels are enough for most systems. The level determines handling; assign the highest level that applies.

| Class | Examples | Storage | Logs | Access | Non-prod |
|---|---|---|---|---|---|
| **Public** | Marketing copy, published docs | No special handling | Allowed | Open | Allowed |
| **Internal** | Feature flags, aggregate metrics, non-personal config | Encrypted at rest (platform default) | Allowed | Staff | Allowed |
| **Personal** | Name, email, phone, postal address, IP address, device ID, user-generated content tied to an account | Encrypted at rest; keyed by subject ID; retention defined | Redacted or tokenized | Role-based, need-to-know; bulk access audited | Masked or synthetic only |
| **Sensitive personal / restricted** | Government IDs, health data, precise location, financial account numbers, biometric templates, credentials, private message content | Field-level encryption with separate keys; shortest workable retention | Never | Named roles; every read audited; just-in-time access | Never; synthetic only |

Which categories count as "sensitive" or "special" is defined by the applicable law and contracts — confirm the list for your jurisdictions instead of relying on this table.

### 3.2 Pseudonymization vs anonymization

| | Pseudonymization | Anonymization |
|---|---|---|
| What it does | Replaces direct identifiers with a token; a separate key or mapping can re-link | Transforms data so individuals cannot reasonably be re-identified by anyone, including you |
| Still personal data? | **Yes** | No, if the claim holds — the burden is on you to show it |
| Typical techniques | Keyed HMAC tokens, tokenization vault, encrypted identifiers | Aggregation with minimum group sizes, generalization/suppression (k-anonymity style), noise addition (differential privacy) |
| Use for | Analytics joins, internal debugging, reducing exposure in secondary systems | Published statistics, long-term trend data kept beyond retention |
| Failure mode | Key or mapping stored beside the data; same token used across contexts enabling linkage | Quasi-identifiers (postcode + birth date + gender, rare attribute combinations, timestamps, free text) re-identify people |
| Erasure | Delete the mapping/key for that subject, or the rows | Not applicable once truly anonymous |

Decision rule: if any party could join the dataset back to a person using data that exists somewhere, treat it as pseudonymized and apply retention, access control, and erasure to it.

### 3.3 Deletion strategy decision table

| Strategy | Mechanism | Choose when | Caveat |
|---|---|---|---|
| **Hard delete** | `DELETE` rows; cascade to dependants | Default for personal data with no retention obligation | Leaves copies in replicas' WAL, backups, and derived stores until those expire |
| **Anonymize in place** | Overwrite identifying fields; keep the row for aggregate integrity | Financial or operational records that must remain (order totals, ledger entries) while the person is removed | Free-text and quasi-identifiers must also be cleared; verify no re-link path |
| **Crypto-shredding** | Destroy the per-subject or per-tenant data key; ciphertext becomes unreadable everywhere, including backups | Data spread across immutable stores (event logs, backups, object versions) | Only covers fields actually encrypted under that key; key deletion must itself be irreversible and audited |
| **Soft delete + scheduled purge** | Mark deleted, hide immediately, hard-delete after a short grace period | Account recovery windows, undo | The purge job must exist and be tested; soft delete alone is not deletion |
| **Retain under legal hold** | Exclude specific records from purge, with reason and expiry | Litigation, statutory retention | Restrict access to held data; lift the hold when it ends |

---

## 4. Concrete Production Code & Patterns

### 4.1 Data inventory as code

Tag every personal column where the schema is defined and keep a machine-readable inventory in the repository. A CI check fails when a migration adds a column that the inventory does not classify.

```yaml
# privacy/inventory.yaml — source of truth for redaction, export, erasure, and retention tooling
subject_key: user_id
stores:
  - name: primary-postgres
    tables:
      - name: users
        retention: account_lifetime_plus_30d
        columns:
          id: { class: internal, role: subject_key }
          email: { class: personal, purpose: login_and_notifications, export: true }
          full_name: { class: personal, purpose: display, export: true }
          phone_e164: { class: personal, purpose: mfa, export: true, encrypted: field }
          national_id: { class: sensitive, purpose: identity_verification, export: true, encrypted: field }
          created_at: { class: internal }
      - name: login_events
        retention: 90d
        columns:
          user_id: { class: internal, role: subject_key }
          ip_address: { class: personal, purpose: fraud_detection, export: true }
          user_agent: { class: personal, purpose: fraud_detection, export: true }
          occurred_at: { class: internal }
  - name: analytics-warehouse
    tables:
      - name: events
        retention: 13mo
        columns:
          subject_token: { class: personal, role: pseudonym, purpose: product_analytics }
          event_name: { class: internal }
          properties: { class: personal, purpose: product_analytics, export: true }
processors:
  - name: email-delivery-vendor
    data: [email, full_name]
    purpose: transactional_email
    erasure: api
  - name: error-tracking-vendor
    data: [user_id]
    purpose: diagnostics
    erasure: api
```

```python
"""CI check: every column in the live schema is classified in privacy/inventory.yaml."""
from __future__ import annotations

import os
import pathlib
import sys

import psycopg
import yaml

VALID_CLASSES = {"public", "internal", "personal", "sensitive"}


def load_inventory(path: pathlib.Path, store: str) -> dict[tuple[str, str], dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    tables = next(s for s in data["stores"] if s["name"] == store)["tables"]
    return {
        (table["name"], column): spec
        for table in tables
        for column, spec in table["columns"].items()
    }


def live_columns(dsn: str) -> set[tuple[str, str]]:
    query = """
        SELECT table_name, column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
    """
    with psycopg.connect(dsn) as conn:
        return {(row[0], row[1]) for row in conn.execute(query)}


def main() -> int:
    inventory = load_inventory(pathlib.Path("privacy/inventory.yaml"), "primary-postgres")
    errors: list[str] = []

    for table, column in sorted(live_columns(os.environ["DATABASE_URL"])):
        spec = inventory.get((table, column))
        if spec is None:
            errors.append(f"{table}.{column}: not classified in inventory")
            continue
        if spec.get("class") not in VALID_CLASSES:
            errors.append(f"{table}.{column}: invalid class {spec.get('class')!r}")
        if spec.get("class") in {"personal", "sensitive"} and not spec.get("purpose") and not spec.get("role"):
            errors.append(f"{table}.{column}: personal data without a stated purpose")
        if spec.get("class") == "sensitive" and spec.get("encrypted") != "field":
            errors.append(f"{table}.{column}: sensitive data must be field-encrypted")

    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### 4.2 Minimization at the boundary

Reject fields the feature does not need instead of storing them "just in case" (`R-060`). Strict schemas make over-collection a validation error:

```python
from datetime import date

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SignupRequest(BaseModel):
    # extra="forbid": a client sending date_of_birth, gender, or address gets a 422,
    # so the service never silently accumulates fields it has no purpose for.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: EmailStr
    display_name: str = Field(min_length=1, max_length=80)
    marketing_opt_in: bool = False


class AgeGateRequest(BaseModel):
    """Store the derived fact the feature needs, not the raw attribute."""

    model_config = ConfigDict(extra="forbid")

    date_of_birth: date

    def is_adult(self, today: date, threshold_years: int = 18) -> bool:
        years = today.year - self.date_of_birth.year
        if (today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day):
            years -= 1
        return years >= threshold_years
```

Minimization patterns: store a boolean or bucket instead of the raw value (over-18 flag, country instead of address); truncate what is only needed coarsely (drop the last octet of IPv4 addresses for geo analytics); keep identifiers out of URLs (they land in access logs, browser history, and referrers); send vendors an opaque ID and resolve details server-side.

### 4.3 Consent and purpose records

Consent is an append-only ledger. The current state is the latest entry per subject and purpose; history shows what the person agreed to, when, and under which wording.

```sql
CREATE TABLE consent_events (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         uuid        NOT NULL,
    purpose         text        NOT NULL,  -- e.g. 'marketing_email', 'product_analytics'
    granted         boolean     NOT NULL,
    policy_version  text        NOT NULL,  -- identifies the exact notice text shown
    source          text        NOT NULL,  -- 'signup_form', 'settings_page', 'api'
    recorded_at     timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX consent_events_lookup
    ON consent_events (user_id, purpose, recorded_at DESC);

-- Current state per purpose. Absence of a row means no consent: default deny.
CREATE VIEW current_consent AS
SELECT DISTINCT ON (user_id, purpose)
       user_id, purpose, granted, policy_version, recorded_at
FROM consent_events
ORDER BY user_id, purpose, recorded_at DESC;

-- The application role may append and read, never rewrite history.
REVOKE UPDATE, DELETE ON consent_events FROM app_rw;
```

Check consent where the processing happens (the job that sends the email, the collector that accepts the event), not only in the UI. If the consent store is unreachable, the optional processing does not run (`R-232`). Withdrawal must be as easy as granting and takes effect for future processing; whether consent is the appropriate basis for a given purpose at all is a legal determination, not an engineering one.

### 4.4 Retention enforced by jobs

```sql
-- Declarative retention table drives one generic purge job.
CREATE TABLE retention_policies (
    table_name     text PRIMARY KEY,
    timestamp_col  text     NOT NULL,
    keep_for       interval NOT NULL,
    batch_size     integer  NOT NULL DEFAULT 5000
);

INSERT INTO retention_policies (table_name, timestamp_col, keep_for) VALUES
    ('login_events',        'occurred_at', interval '90 days'),
    ('password_reset_tokens','created_at', interval '1 day'),
    ('webhook_deliveries',  'created_at',  interval '30 days');

-- Batched delete: bounded lock time and WAL volume per statement.
-- Run repeatedly until zero rows are affected.
DELETE FROM login_events
WHERE ctid IN (
    SELECT ctid
    FROM login_events
    WHERE occurred_at < now() - interval '90 days'
      AND NOT EXISTS (
          SELECT 1 FROM legal_holds h
          WHERE h.user_id = login_events.user_id AND h.released_at IS NULL
      )
    LIMIT 5000
);
```

Implementation notes:

- **Prefer time-partitioned tables** for high-volume event data: dropping an expired partition is near-instant and avoids delete bloat, at the cost of per-row legal-hold exceptions (move held rows elsewhere first).
- **Emit a metric** for rows purged and for the age of the oldest remaining row per table; alert when the oldest row exceeds the policy by a margin. That alert is the evidence that retention is enforced.
- **Stores with native expiry** (object-storage lifecycle rules, cache TTLs, log-platform retention, message-queue retention) should use it; record each setting in the inventory.
- **The periods above are illustrative.** Actual periods come from purpose, contracts, and statutory requirements (some records must be kept for a minimum time) — get them decided and written down, then encode them.

### 4.5 Subject export and erasure pipeline

One registry of per-store handlers serves both export and erasure, so adding a store without implementing both is a visible gap. Requests are processed asynchronously, idempotently, and with an audit trail.

```python
"""Data-subject request pipeline: export and erasure fan out to every registered store."""
from __future__ import annotations

import abc
import dataclasses
import datetime as dt
import enum
import logging
import uuid
from collections.abc import Iterable, Mapping

logger = logging.getLogger("privacy.dsr")


class RequestKind(enum.Enum):
    EXPORT = "export"
    ERASURE = "erasure"


@dataclasses.dataclass(frozen=True)
class SubjectRequest:
    request_id: uuid.UUID
    user_id: uuid.UUID
    kind: RequestKind
    verified_at: dt.datetime  # identity verification completed before enqueueing


@dataclasses.dataclass(frozen=True)
class StoreResult:
    store: str
    ok: bool
    detail: str
    records: tuple[Mapping[str, object], ...] = ()


class SubjectDataStore(abc.ABC):
    """One implementation per place personal data lives, including vendors."""

    name: str

    @abc.abstractmethod
    def export(self, user_id: uuid.UUID) -> Iterable[Mapping[str, object]]:
        """Return the subject's records in a portable shape."""

    @abc.abstractmethod
    def erase(self, user_id: uuid.UUID) -> int:
        """Delete or irreversibly anonymize; return the count affected. Must be idempotent."""

    @abc.abstractmethod
    def count_remaining(self, user_id: uuid.UUID) -> int:
        """Post-erasure check: records still attributable to the subject."""


class LegalHoldError(RuntimeError):
    pass


class RequestProcessor:
    def __init__(self, stores: list[SubjectDataStore], holds: "LegalHoldRegistry", audit: "AuditLog") -> None:
        self._stores = stores
        self._holds = holds
        self._audit = audit

    def process(self, request: SubjectRequest) -> list[StoreResult]:
        if request.kind is RequestKind.ERASURE and self._holds.is_held(request.user_id):
            self._audit.record("dsr.blocked_by_legal_hold", request_id=str(request.request_id))
            raise LegalHoldError("subject is under legal hold; route to privacy team")

        results = [self._run(store, request) for store in self._stores]
        self._audit.record(
            f"dsr.{request.kind.value}.completed" if all(r.ok for r in results) else f"dsr.{request.kind.value}.partial",
            request_id=str(request.request_id),
            stores={r.store: r.detail for r in results},
        )
        return results

    def _run(self, store: SubjectDataStore, request: SubjectRequest) -> StoreResult:
        try:
            if request.kind is RequestKind.EXPORT:
                records = tuple(store.export(request.user_id))
                return StoreResult(store.name, True, f"{len(records)} record(s)", records)

            affected = store.erase(request.user_id)
            remaining = store.count_remaining(request.user_id)
            if remaining:
                return StoreResult(store.name, False, f"{remaining} record(s) remain after erase")
            return StoreResult(store.name, True, f"{affected} record(s) erased")
        except Exception:
            # One failing store must not hide the others; the request stays open and is retried.
            logger.exception("dsr store handler failed", extra={"store": store.name})
            return StoreResult(store.name, False, "handler error; will retry")


class LegalHoldRegistry(abc.ABC):
    @abc.abstractmethod
    def is_held(self, user_id: uuid.UUID) -> bool: ...


class AuditLog(abc.ABC):
    @abc.abstractmethod
    def record(self, event: str, **fields: object) -> None: ...
```

Requirements around the pipeline:

- **Verify identity before acting.** An export delivered to an impostor is a breach; an erasure triggered by one is data loss. Require an authenticated session plus re-authentication, or an equivalent verified channel.
- **Export delivery**: a machine-readable archive (JSON/CSV) placed behind an authenticated, expiring download — not attached to an email.
- **Erasure order**: revoke sessions and credentials first, then primary data, then derived stores and vendors, then record completion. The audit record of the request itself is kept, containing only the request metadata needed to demonstrate it was fulfilled.
- **What erasure excludes** must be explicit: records under legal hold or statutory retention are anonymized where possible or retained with restricted access, and the response says so. Which records qualify is a legal question.
- **A completeness test**: seed a synthetic subject across every store, run erasure, and assert `count_remaining` is zero everywhere. Run it in CI against the integration environment so a new table or store without a handler fails the build.
- **Response deadlines** are set by the applicable regulation; track request age and alert well inside whatever deadline counsel confirms.

### 4.6 Backups and erasure

Backups are immutable by design, so erasure from them is handled by process:

1. **Bound backup retention** to a defined, documented period (`R-161`). After erasure in live systems, the data ages out of backups within that period; state this period in the erasure response if policy requires.
2. **Keep an erasure ledger outside the backups** (subject IDs and erasure timestamps, nothing else). After any restore, replay the ledger before the restored system serves traffic, so deleted people do not reappear.
3. **Crypto-shredding** makes backup copies unreadable immediately: encrypt personal fields under a per-subject or per-tenant key held in the KMS and destroy that key on erasure. Ensure the key store's own backups do not preserve the destroyed key beyond the stated window.
4. **Restore drills include the replay step**; an untested replay is the usual way erased data resurfaces.

### 4.7 Field-level encryption and blind indexes

Encrypt sensitive columns in the application with envelope encryption (code in [`secrets-management-cryptography.md`](secrets-management-cryptography.md)) so that database administrators, read replicas, backups, and SQL injection yield ciphertext. Equality lookup on an encrypted field uses a **blind index**: a keyed hash of the normalized value, stored in a separate indexed column.

```python
import hashlib
import hmac
import unicodedata


def normalize_email(value: str) -> str:
    # Normalize before indexing so lookups match regardless of case or Unicode form.
    return unicodedata.normalize("NFKC", value).strip().casefold()


def blind_index(index_key: bytes, value: str, *, context: str) -> bytes:
    """Deterministic keyed token for equality search over an encrypted column.

    index_key is a dedicated key from the KMS/secret store, distinct from the
    encryption key. `context` (table.column) prevents the same value producing
    the same token in different columns, which would enable cross-table linking.
    """
    message = context.encode() + b"\x00" + value.encode()
    return hmac.new(index_key, message, hashlib.sha256).digest()
```

Trade-offs to state when choosing this pattern: a blind index reveals which rows share a value (frequency analysis works on low-cardinality fields — do not index a boolean or a small enum this way); truncating the index adds deliberate collisions to reduce leakage at the cost of filtering after decrypt; range queries, sorting, and substring search are not supported and typically need a different design (search on a non-sensitive derived attribute, or a dedicated tokenization service).

For analytics, derive the pseudonymous `subject_token` the same way with a key the warehouse cannot read; use a different key per destination so two datasets cannot be joined on the token.

### 4.8 Log redaction

Redaction belongs in the logging pipeline so that a careless log call cannot leak (`R-144`). Two layers: an allowlist of field names that may be logged in clear, plus pattern scrubbing for free text as a backstop.

```python
"""structlog processor: redact by key, then scrub common identifier patterns from strings."""
from __future__ import annotations

import re
from collections.abc import MutableMapping

REDACTED = "[REDACTED]"

SENSITIVE_KEYS = frozenset(
    {
        "password", "passwd", "secret", "token", "access_token", "refresh_token",
        "authorization", "cookie", "set-cookie", "api_key", "email", "phone",
        "full_name", "address", "national_id", "card_number", "iban", "date_of_birth",
    }
)

PATTERNS = (
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),          # email
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE),        # bearer token
    re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*"),     # JWT-shaped
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),                                  # card-number-shaped
)


def _scrub(value: object) -> object:
    if isinstance(value, str):
        for pattern in PATTERNS:
            value = pattern.sub(REDACTED, value)
        return value
    if isinstance(value, dict):
        return {k: (REDACTED if str(k).lower() in SENSITIVE_KEYS else _scrub(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(item) for item in value]
    return value


def redact_processor(_logger: object, _method: str, event: MutableMapping[str, object]) -> MutableMapping[str, object]:
    for key in list(event):
        event[key] = REDACTED if key.lower() in SENSITIVE_KEYS else _scrub(event[key])
    return event
```

Rules that matter more than the regexes:

- **Log identifiers, not attributes**: `user_id` and `tenant_id` allow correlation without exposing who the person is.
- **Never log request or response bodies wholesale**, nor full headers; log an allowlisted subset.
- **Pattern scrubbing is a backstop with false negatives.** A test should push known personal values through the real logger configuration and assert the captured output does not contain them.
- **Traces, metrics labels, error-tracker payloads, and analytics events are logs too**: apply the same processor, and keep personal values out of metric labels entirely.
- **Log retention** is set per sink and recorded in the inventory; security audit logs usually need longer retention than application debug logs, with tighter access.

### 4.9 Masking for non-production and support access

- **Non-production data** is generated synthetically or produced by a masking job that replaces personal fields with realistic fakes while preserving formats and referential integrity. Restoring a production backup into staging is a data transfer to a less-protected environment and requires the same masking.
- **Support tooling** shows masked values by default (for example only the last four characters of a phone number) with a per-field "reveal" action that requires a reason and writes an audit event.
- **Database-level column masking or views** restrict analysts to pseudonymized projections; direct access to base tables is the exception and is logged.

---

## 5. Security & Performance Considerations

- **Cross-border data flows.** Many jurisdictions restrict moving personal data to other countries or require specific safeguards when doing so, and some sectors impose data-residency requirements. Engineering consequences, independent of which law applies: know the region of every store and processor (record it in the inventory); make region a first-class tenant attribute if customers can choose; keep replicas, backups, logs, and support access within the promised region — remote access by staff in another country can itself count as a transfer; and treat adding a vendor or region as a change that needs privacy review. Which mechanisms satisfy the law is for counsel.
- **Vendors are stores.** Each processor in the inventory needs an erasure and export path (API or documented manual process), a known data region, and the minimum fields. Error trackers and session-replay tools are the usual source of unplanned personal data collection — configure their scrubbing and masking before enabling them.
- **Erasure cost.** Fan-out deletion across large event stores is expensive. Design for it: partition by time, key by subject ID with an index, or rely on crypto-shredding for immutable stores. A warehouse without a subject key makes erasure a full scan.
- **Encryption overhead.** Field-level encryption adds a KMS dependency and per-row CPU; cache data keys briefly in memory and encrypt only fields classified as sensitive, not whole rows.
- **Access auditing volume.** Auditing every read of sensitive fields can produce large logs; record at the granularity of "who accessed which subject's sensitive record and why", not every column fetch, and send it to the append-only audit store.
- **Inference and aggregation.** Small groups in dashboards and exports re-identify people. Enforce a minimum group size on aggregate queries exposed to customers or staff, and be cautious with free-text fields, which carry identifiers no schema tag captures.
- **AI and model training.** Sending personal data to a model provider is sharing with a processor; using it for training creates a copy that is hard to erase. Default to excluding personal data from prompts and training sets, or pseudonymize first, and record the flow in the inventory.
- **Breach readiness.** Notification duties and deadlines vary by jurisdiction; the engineering prerequisite is being able to say quickly which subjects and which fields were exposed — which again depends on the inventory and on access logs.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| Soft delete (`deleted_at`) treated as erasure | Data remains queryable, exported, and backed up indefinitely | Soft delete for a short grace period, then tested hard delete or anonymization |
| Email address as the primary key across systems | Cannot change email; erasure cannot find derived records; identifier leaks into URLs and logs | Opaque internal subject ID everywhere |
| Retention policy in a document only | Tables grow forever; policy and reality diverge | Purge jobs + oldest-row-age alert |
| Calling hashed emails "anonymous" | Unsalted hashes of low-entropy identifiers are reversible by dictionary; data is still personal | Keyed HMAC pseudonyms with per-destination keys, treated as personal data |
| Same pseudonym token across all datasets | Enables linking a person's activity across contexts | Per-purpose/per-destination keys |
| Production snapshot restored to staging | Real personal data in a weakly controlled environment | Masking pipeline or synthetic data |
| Logging request bodies / full user objects | Personal data and secrets in a long-lived, widely readable store | Allowlisted fields + redaction processor + log test |
| Erasure implemented for the main database only | Search index, warehouse, caches, and vendors keep the data | Handler registry covering every store; completeness test |
| Restoring a backup without replaying erasures | Deleted subjects reappear | Erasure ledger replay as a mandatory restore step |
| Blind index on a low-cardinality field | Frequency analysis reveals values | Do not index; or redesign the query |
| Collecting fields "for future analytics" | Larger breach impact and compliance scope with no benefit | Purpose required per field at schema review |
| Consent stored as one mutable boolean | No evidence of what was agreed or when; cannot show withdrawal | Append-only consent events with policy version |
| Personal identifiers in URLs or metric labels | Leak via access logs, referrers, and monitoring systems | Opaque IDs in paths; no personal values in labels |
| Support staff with unrestricted production reads | Unaudited browsing of customer data | Masked-by-default tooling, reason-gated reveal, audit events |

---

## 7. Verification Checklist

- [ ] Every column in every store is classified in a repository-held inventory with purpose and retention; CI fails on unclassified columns.
- [ ] Inbound schemas reject unknown fields, and each personal field has a stated purpose.
- [ ] All personal data is keyed by a stable internal subject ID; no store uses email or name as the join key.
- [ ] Sensitive fields are field-encrypted with keys separated from the data; blind indexes use a distinct key and are not applied to low-cardinality fields.
- [ ] Consent is an append-only, versioned record checked at the point of processing; missing consent means the processing does not run.
- [ ] Every table and sink with personal data has an enforced retention mechanism and an alert on oldest-record age.
- [ ] Export and erasure handlers exist for every store and vendor in the inventory; a seeded-subject completeness test passes in CI.
- [ ] Subject requests require verified identity, are idempotent and audited, and respect legal holds explicitly.
- [ ] Backup retention is bounded and documented; restores replay the erasure ledger, and the drill has been run.
- [ ] A logging test proves known personal values and tokens do not appear in logs, traces, or error-tracker payloads.
- [ ] Non-production environments contain only masked or synthetic data.
- [ ] Reads of sensitive data by staff and all bulk exports produce audit events in an append-only store.
- [ ] The region of each store and processor is recorded, and new vendors or regions go through privacy review.

<!-- devskill:eof path=sections/security/privacy-data-protection.md read-check=ad18af -->
