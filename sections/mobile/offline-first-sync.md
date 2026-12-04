# 🔄 Offline-First & Sync (`offline-first-sync.md`)

> **Capability Focus**: Local-first storage, outbox with idempotent replay, pull protocols, conflict resolution, tombstones, on-device migrations, background limits
> **Version Policy**: Evergreen — verify platform background-execution rules (`R-281`, `R-282`)
> **Classification**: Cross-Cutting Mobile Architecture
> **Applicability**: Mobile engineers and backend engineers owning sync APIs
> **Governing Rules**: **R-110**, **R-184**, **R-187**, **R-258**
> **Prerequisites**: [`../backend/api-design.md`](../backend/api-design.md), [`../architecture-foundations/distributed-systems-reliability.md`](../architecture-foundations/distributed-systems-reliability.md)

---

## 1. Title, Metadata & Scope

An offline-first app is a distributed system whose nodes disappear for weeks and have wrong clocks. Four failures recur: lost writes when the process dies, duplicates when a response is lost, silent overwrites on conflict, and deleted records that come back.

---

## 2. Core Philosophy & Golden Rules

> **The UI reads the local database. The network only reconciles it.**

1. **Write the change and its outbox entry in one local transaction.**
2. **Every mutation has a client-generated ID, kept across retries** (`R-184`).
3. **The server assigns order.** Device clocks never decide correctness.
4. **Deletes are data**: send tombstones until every client could have seen them.
5. **Choose a conflict rule per field type**, and show the user conflicts that lose their work.
6. **Let one sync run at a time.**

---

## 3. Architecture & Decision Tables

```text
UI ◄─ observe ─ local DB ◄─ apply ─ pull(cursor) ◄─ server change log
UI ─ command ─► local DB + outbox (one txn) ─ push(mutation_id) ─► dedupe + apply
```

### 3.1 How much offline do you need?

| Level | Build | Choose when |
|---|---|---|
| Read cache | HTTP or query cache persisted | Content apps |
| Queued writes | Local DB + outbox | Forms, field work, messaging |
| Full sync | Change log, cursors, conflict rules | Notes, tasks, inventory |
| Collaborative | CRDT or operational transform | Concurrent text editing |

Adopt an existing sync engine when the data model fits it. Build your own when authorization is unusual or the model is small.

### 3.2 Conflict resolution

| Strategy | Loses data? | Choose when |
|---|---|---|
| Last write wins per record | Yes, whole record | Single-user preferences |
| Field-level merge | Only for the same field | Forms, profiles |
| Commutative operation (`+3`) | No | Counters, stock movements |
| Version check, reject and rebase | No; needs UI | Money, approvals |
| CRDT | No, though merged meaning may surprise | Collaborative text, sets |

---

## 4. Concrete Production Code & Patterns

### 4.1 On-device schema

```sql
CREATE TABLE tasks (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    done           INTEGER NOT NULL DEFAULT 0,
    server_version INTEGER,
    deleted        INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE outbox (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    mutation_id     TEXT NOT NULL UNIQUE,
    entity_id       TEXT NOT NULL,
    op              TEXT NOT NULL,
    payload         TEXT NOT NULL,
    base_version    INTEGER,
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_attempt_at INTEGER NOT NULL DEFAULT 0,
    state           TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'failed'))
);

CREATE TABLE sync_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
```

### 4.2 Outbox runner

```typescript
export interface Mutation {
  mutationId: string;
  entityId: string;
  op: string;
  payload: unknown;
  baseVersion: number | null;
  attempts: number;
}

export type PushResult =
  | { kind: 'applied'; version: number }
  | { kind: 'conflict'; serverVersion: number; serverState: unknown }
  | { kind: 'rejected'; reason: string }
  | { kind: 'retry'; afterMs?: number };

export interface OutboxStore {
  nextDue(nowMs: number): Promise<Mutation | null>;
  markApplied(mutation: Mutation, version: number): Promise<void>;
  markConflict(mutation: Mutation, serverVersion: number, serverState: unknown): Promise<void>;
  markFailed(mutation: Mutation, reason: string): Promise<void>;
  reschedule(mutation: Mutation, atMs: number): Promise<void>;
}

const BASE_MS = 1_000;
const CAP_MS = 5 * 60_000;

export function backoffMs(attempts: number, random: () => number): number {
  return Math.floor(random() * Math.min(CAP_MS, BASE_MS * 2 ** attempts));
}

export class OutboxRunner {
  private running: Promise<void> | null = null;

  constructor(
    private readonly store: OutboxStore,
    private readonly push: (mutation: Mutation) => Promise<PushResult>,
    private readonly now: () => number = Date.now,
    private readonly random: () => number = Math.random,
  ) {}

  /** Concurrent callers share one drain, so a mutation is never in flight twice. */
  drain(): Promise<void> {
    this.running ??= this.loop().finally(() => {
      this.running = null;
    });
    return this.running;
  }

  private async loop(): Promise<void> {
    for (;;) {
      const mutation = await this.store.nextDue(this.now());
      if (mutation === null) return;
      let result: PushResult;
      try {
        result = await this.push(mutation);
      } catch {
        // The outcome is unknown: retry with the same mutationId and let the server dedupe.
        result = { kind: 'retry' };
      }
      switch (result.kind) {
        case 'applied':
          await this.store.markApplied(mutation, result.version);
          break;
        case 'conflict':
          await this.store.markConflict(mutation, result.serverVersion, result.serverState);
          break;
        case 'rejected':
          await this.store.markFailed(mutation, result.reason);
          break;
        case 'retry':
          await this.store.reschedule(
            mutation,
            this.now() + (result.afterMs ?? backoffMs(mutation.attempts, this.random)),
          );
          return; // Preserve order: do not overtake a mutation that may be a dependency.
      }
    }
  }
}
```

`nextDue` must return the oldest pending mutation, or `null` if that one is not yet due; `reschedule` increments `attempts`. Validation failures become `failed` and visible. Retrying them forever blocks the queue.

Strict global order is simple but lets one stuck entity block the rest. When entities are independent, order per `entity_id` instead.

### 4.3 Server: idempotent apply

```sql
CREATE TABLE applied_mutations (
    user_id     bigint NOT NULL,
    mutation_id uuid NOT NULL,
    result      jsonb NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, mutation_id)
);
```

In one transaction: insert the mutation ID; if it already exists, return the stored result; otherwise check authorization and version, apply, append to the change log, and store the result. Insert first, so that two concurrent retries serialize on the key. Keep these rows longer than any client may stay offline.

### 4.4 Pull protocol

```text
GET /sync?cursor=C&limit=500
200 { "changes": [ {id, version, deleted, fields} ], "cursor": "C2", "has_more": true }
410 cursor expired: discard synced rows, keep the outbox, full resync
```

- Apply a page and save its cursor in one local transaction.
- The cursor must never skip a row that commits late. A plain sequence can: a transaction takes number 10, another takes 11 and commits, a reader advances to 11, then 10 commits. Serialize writers per sync scope (for example, lock a per-tenant counter row) or read only below the oldest in-flight transaction.
- Losing access to a record must reach the client as a removal. It is the case most often forgotten.
- Do not overwrite rows with pending outbox entries: update the base, then reapply pending changes on top.

### 4.5 Field-level three-way merge

```typescript
type Fields = Record<string, string | number | boolean | null>;

export function mergeFields(base: Fields, local: Fields, server: Fields) {
  const merged: Fields = { ...server };
  const conflicts: string[] = [];
  for (const key of Object.keys(local)) {
    const localChanged = local[key] !== base[key];
    const serverChanged = server[key] !== base[key];
    if (!localChanged) continue;
    if (serverChanged && server[key] !== local[key]) {
      conflicts.push(key);
    } else {
      merged[key] = local[key] ?? null;
    }
  }
  return { merged, conflicts };
}
```

Conflicting fields keep the server value and are reported, so the UI can offer the local one. Independent field merges can still break a rule that spans fields (start before end), so validate the result.

### 4.6 On-device migrations

Users skip versions: test upgrades from every schema still in the field, in one transaction. Outbox payloads were written by old code, so version them and keep the decoders. If migration fails, keep the old file and report; never delete unsynced work silently.

### 4.7 Background limits

| Platform | Mechanism | Reality |
|---|---|---|
| iOS | `BGTaskScheduler`, background `URLSession`, silent push | System chooses when; may not run; stops after a user force-quit |
| Android | WorkManager with constraints | Deferred by Doze and vendor battery managers |

Sync on foreground, on connectivity regained, and after each write. Treat background runs as a bonus.

---

## 5. Security & Performance Considerations

- Encrypt sensitive local data with a key in Keychain or Keystore; exclude it from cloud backup when required.
- On logout, wipe data and outbox, after warning about unsynced changes. Scope the database to the account so a second user never sees the first user's data.
- The server reauthorizes every replayed mutation: permissions may have changed while offline.
- Page pulls and bound transactions so that the UI thread and database stay responsive. Coalesce repeated edits of one field before pushing.
- Uploads are separate, resumable jobs; the record syncs first and references the file.
- Add jitter to reconnects: a regional outage ending brings every client back at once.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-pattern | Failure | Correct approach |
|---|---|---|
| New ID on each retry | Duplicates | Stable mutation ID |
| Optimistic UI without an outbox row | Write lost on kill | Same-transaction outbox |
| Client timestamps decide the winner | Wrong clock always wins | Server versions |
| Physical deletes | Records return | Tombstones and 410 resync |
| `updated_at > last` cursor | Skips ties and late commits | Commit-safe change sequence |
| Retrying a 4xx forever | Queue blocked | Fail visibly |
| "Online" flag trusted | Captive portals lie | Attempt and handle failure |

---

## 7. Verification Checklist

- [ ] Killing the app right after a write keeps the write.
- [ ] Dropping the response after the server commits yields one record.
- [ ] Two devices editing the same and different fields match the documented rule.
- [ ] Delete and revoked access both remove the record from an offline device.
- [ ] A device offline past the retention window resyncs without losing its outbox.
- [ ] Upgrades from the oldest supported schema keep pending mutations.
- [ ] A permanently rejected mutation is visible and does not block others.
- [ ] Account switching shows no previous user's data.
- [ ] Clock skew of days changes no result.

<!-- devskill:eof path=sections/mobile/offline-first-sync.md read-check=a3a359 -->
