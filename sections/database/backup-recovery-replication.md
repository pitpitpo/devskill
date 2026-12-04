# 💾 Backup, Recovery & Replication (`backup-recovery-replication.md`)

> **Capability Focus**: RPO/RTO-driven design, physical and logical backups, point-in-time recovery, restore drills, streaming and logical replication, failover fencing, replica lag, major-version upgrades
> **Version Policy**: Evergreen — examples target PostgreSQL; verify flags and view columns against the deployed major version (`R-281`, `R-282`)
> **Classification**: Cross-Cutting Data Reliability
> **Applicability**: Backend, platform and SRE teams
> **Governing Rules**: **R-113**, **R-161**, **R-108**
> **Prerequisites**: [`postgresql-mastery.md`](postgresql-mastery.md), [disaster recovery](../devops-infrastructure/disaster-recovery-business-continuity.md)

---

## 1. Title, Metadata & Scope

Replication and backup solve different failures. A replica protects against losing a machine, and it faithfully copies a bad `DELETE` within milliseconds. A backup protects against losing *correctness*. Production data needs both, plus evidence that the restore works.

Scope: choosing a method from recovery objectives, configuring point-in-time recovery (PITR), running drills, failing over without two primaries, and reading from replicas safely.

---

## 2. Core Philosophy & Golden Rules

> **A backup is a hypothesis until a timed restore proves it.**

1. **Start from RPO (data you may lose) and RTO (time you may be down)**, agreed with the business.
2. **Monitor the last *successful restore*, not only the last backup job.**
3. **Keep one copy that production credentials cannot delete**: another account, with object lock or equivalent.
4. **Never promote a replica without fencing the old primary.**
5. **Replica reads are stale by default.** Each query must be shown to tolerate that.
6. **Back up what the restore depends on**: roles, extensions, configuration, and the decryption keys, stored separately.

---

## 3. Architecture & Decision Tables

```text
 primary ── WAL stream ──► standby (HA)        machine loss
    ├────── WAL archive ─► object storage ──┐
    └────── base backup ─► object storage ──┴─► PITR    bad write, ransomware
 isolated account: immutable copy                       credential compromise
```

### 3.1 Which protection covers which failure

| Failure | Replica | PITR | Immutable copy | Logical dump |
|---|---|---|---|---|
| Disk or node loss | Yes | Slower | Slower | Slower |
| Accidental `DELETE` / bad deploy | No | Yes | Yes | To dump time |
| Compromised admin credentials | No | Only if isolated | Yes | Only if isolated |
| Region loss | If cross-region | If copied cross-region | If cross-region | If cross-region |
| Restore one table | No | Via a side restore | Via a side restore | Yes |

### 3.2 Physical vs logical backup

| | Physical + WAL | Logical (`pg_dump`) |
|---|---|---|
| Granularity | Whole cluster, any moment | Database or table, one snapshot |
| Restore speed | Copy files, replay WAL | Reload and rebuild indexes |
| Cross-major-version | No | Yes |
| Typical RPO | Seconds to minutes | Interval between dumps |
| Use for | Production recovery | Small databases, migration, table rescue |

### 3.3 Synchronous vs asynchronous replication

| Mode | Loss on failover | Cost | Choose when |
|---|---|---|---|
| Asynchronous | Unreplicated tail | None on commit | Default; RPO of seconds is acceptable |
| Synchronous, one named standby | None for acknowledged commits | Network round trip; **writes stall if it dies** | Rarely alone |
| Synchronous quorum (`ANY 1 (a, b)`) | None for acknowledged commits | Round trip to the fastest | RPO must be zero and you run two or more standbys |

Managed services provide automated PITR and failover. Self-host only when a needed extension, cost or regulatory constraint rules them out, and staff the drills.

---

## 4. Concrete Production Code & Patterns

### 4.1 WAL archiving

```ini
# postgresql.conf
wal_level = replica
archive_mode = on
archive_command = 'pgbackrest --stanza=main archive-push %p'
archive_timeout = 60        # forces a segment switch; bounds RPO on quiet systems
max_wal_senders = 10
```

`archive_command` must return zero only after the segment is durable. If it keeps failing, WAL accumulates until the disk fills, so alert on it:

```sql
SELECT archived_count, failed_count, last_archived_time, last_failed_time,
       now() - last_archived_time AS since_last_archive
FROM pg_stat_archiver;
```

Use a maintained tool (pgBackRest, Barman, WAL-G) rather than a hand-written copy command: they handle checksums, retention, parallelism and partial uploads.

### 4.2 Point-in-time recovery

Restore into a **new** instance. Never overwrite the damaged one; it is evidence and a fallback.

```bash
set -euo pipefail
# TARGET is just before the bad change, with an explicit offset.
pgbackrest --stanza=main --type=time --target="$TARGET" \
  --target-action=pause --pg1-path="$RESTORE_DIR" restore
pg_ctl -D "$RESTORE_DIR" -o "-p 5544" -w start
```

```sql
SELECT pg_is_in_recovery(), pg_last_xact_replay_timestamp();
-- Inspect the data while paused, then promote only when it is right:
-- SELECT pg_wal_replay_resume();
```

To rescue one table, recover to the side, then export that table and merge it with reviewed SQL. Rolling the whole database back discards every valid write made since.

### 4.3 Automated restore drill

```python
"""Restore the newest backup into a scratch instance, verify it, and record timings."""
import json
import subprocess
import sys
import time
from datetime import datetime, timezone

CHECKS = {
    # name: (query returning one boolean, why it matters)
    "recent_data": (
        "SELECT max(created_at) > now() - interval '25 hours' FROM orders",
        "backup is fresh",
    ),
    "no_orphans": (
        "SELECT NOT EXISTS (SELECT 1 FROM order_lines l LEFT JOIN orders o"
        " ON o.id = l.order_id WHERE o.id IS NULL)",
        "relational integrity",
    ),
}


def run(command: list[str]) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def main(restore_command: list[str], dsn: str) -> int:
    started = time.monotonic()
    run(restore_command)
    restore_seconds = round(time.monotonic() - started, 1)
    results = {}
    for name, (query, _reason) in CHECKS.items():
        output = run(["psql", dsn, "-XAtq", "-v", "ON_ERROR_STOP=1", "-c", query])
        results[name] = output == "t"
    report = {
        "at": datetime.now(timezone.utc).isoformat(),
        "restore_seconds": restore_seconds,
        "checks": results,
        "ok": all(results.values()),
    }
    sys.stdout.write(json.dumps(report) + "\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[2:], sys.argv[1]))
```

Publish `restore_seconds` as a metric and compare it with the RTO. Restore time grows with data size, so a target met last year can fail silently. Restored data is production data: same access controls, destroyed after the drill.

### 4.4 Replication health

```sql
-- On the primary
SELECT application_name, state, sync_state,
       pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS replay_lag_bytes, replay_lag
FROM pg_stat_replication;

-- Inactive slots retain WAL until the disk fills
SELECT slot_name, active,
       pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)) AS retained
FROM pg_replication_slots ORDER BY restart_lsn;
```

Set `max_slot_wal_keep_size`: a dead consumer should lose its slot rather than take down the primary. On a standby, `now() - pg_last_xact_replay_timestamp()` also grows when the primary is idle, so judge lag by bytes or use a heartbeat row.

### 4.5 Read-your-writes with replicas

```python
import psycopg


def write_and_get_token(primary: psycopg.Connection, sql: str, params: tuple) -> str:
    """Commit a write and return a WAL position the caller can wait for."""
    with primary.transaction():
        primary.execute(sql, params)
    return primary.execute("SELECT pg_current_wal_lsn()::text").fetchone()[0]


def replica_has_caught_up(replica: psycopg.Connection, token: str) -> bool:
    row = replica.execute(
        "SELECT pg_last_wal_replay_lsn() >= %s::pg_lsn", (token,)
    ).fetchone()
    return bool(row[0])
```

Store the token in the session and read from the primary until the replica catches up. The simpler option, pinning a user to the primary for a few seconds after a write, works only while lag stays under that window.

### 4.6 Failover sequence

1. Confirm the primary is unreachable from more than one vantage point.
2. **Fence it**: revoke its lease, power it off, or cut its network. If you cannot fence, do not promote.
3. Pick the most advanced standby; record the LSN gap as the possible data loss.
4. Promote, repoint clients, verify a write.
5. Rebuild the old primary with `pg_rewind` or a new base backup. Never let it rejoin as it was.

Use a consensus-backed manager (Patroni with etcd, a Kubernetes operator, or the managed service). A script that promotes on a failed ping produces two primaries during a network partition.

### 4.7 Major-version upgrades

| Method | Downtime | Rollback | Choose when |
|---|---|---|---|
| `pg_upgrade --link` | Minutes | Not after the new cluster starts; restore from backup | Window available, large data |
| `pg_upgrade` copy mode | Proportional to size | Old cluster intact | Space and time available |
| Logical replication to a new cluster | Seconds at cutover | Possible with reverse replication | Minimal downtime required |

Logical replication does not carry DDL or sequence values in many versions, and needs a replica identity on each table. Check the deployed version's restrictions, advance sequences at cutover, and run `ANALYZE` before sending traffic.

---

## 5. Security & Performance Considerations

- Encrypt backups with a key held outside the backup account, and drill using that key: losing it equals losing the backup.
- Use separate write-only (backup) and read (restore) credentials.
- Erasure requests also apply to backups. Document the expiry window, and reapply deletions after any restore.
- Take base backups from a standby to spare the primary; throttle network use.
- Long queries on a standby conflict with replay. `hot_standby_feedback` avoids cancellations at the cost of bloat on the primary.
- Data checksums detect corrupt pages; without them corruption is copied into every backup.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-pattern | Consequence | Correct approach |
|---|---|---|
| Replica counted as a backup | Bad delete replicated instantly | PITR plus isolated copy |
| Alert only on job failure | A job that never ran is silent | Alert on age of last success |
| Never-timed restore | RTO is fiction | Scheduled, measured drill |
| Backups deletable by production role | Ransomware removes both | Separate account, object lock |
| One synchronous standby | Standby outage stops writes | Quorum of two or more |
| Auto-promotion without fencing | Split brain | Lease-based manager |
| Abandoned replication slot | Primary disk fills | `max_slot_wal_keep_size` and alert |
| `pg_dump` without `pg_dumpall --globals-only` | Roles missing after restore | Dump globals too |
| Filesystem copy of a running data directory | Inconsistent backup | `pg_basebackup` or an atomic snapshot |

---

## 7. Verification Checklist

- [ ] RPO and RTO are written down per database and owned by someone.
- [ ] Continuous WAL archiving is on; archive age is alerted below the RPO.
- [ ] A restore drill runs on a schedule and its duration is under the RTO.
- [ ] Drill checks cover freshness and integrity, not only "the server started".
- [ ] One copy is immutable and in a separate account and region.
- [ ] Decryption keys, roles, extensions and configuration are recoverable.
- [ ] Failover fences the old primary and has been rehearsed.
- [ ] Slot retention, replica lag and archive failures page someone.
- [ ] Each replica read path documents its staleness tolerance.
- [ ] Deletions are reapplied after restore.

<!-- devskill:eof path=sections/database/backup-recovery-replication.md read-check=1cbec8 -->
