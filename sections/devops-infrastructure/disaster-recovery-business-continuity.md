# 🧯 Disaster Recovery & Business Continuity (`disaster-recovery-business-continuity.md`)

> **Capability Focus**: RTO/RPO tiering, DR topologies (backup-restore, pilot light, warm standby, active-active), multi-AZ vs multi-region, dependency mapping, failover/failback runbooks, restore drills and game days, DNS/traffic management  
> **Version Policy**: Evergreen standard — provider service names, CLI flags and Terraform resource schemas are illustrative; verify against current provider documentation (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting Infrastructure Resilience Engineering  
> **Applicability**: Platform Engineers, SREs, Backend Architects, Engineering Managers accountable for availability commitments  
> **Governing Rules**: **R-113**, **R-159**, **R-161**, **R-171**, **R-172**, **R-243**  
> **Prerequisites**: Infrastructure as Code ([terraform-iac.md](terraform-iac.md)), PostgreSQL replication and PITR ([postgresql-mastery.md](../database/postgresql-mastery.md)), DNS and load balancing ([cloud-networking-edge.md](cloud-networking-edge.md)), SLOs ([observability-telemetry.md](observability-telemetry.md))  

---

## 1. Title, Metadata & Scope

Disaster recovery (DR) is the engineered ability to restore a service after an event that the normal high-availability mechanisms cannot absorb. Business continuity (BC) is the wider plan for how the organization keeps operating while that happens (people, communication, manual fallbacks, vendors). This standard covers the engineering side and the points where it must connect to the business side.

Three terms are routinely conflated and must be kept apart:

| Term | Protects against | Typical mechanism | Does **not** protect against |
|---|---|---|---|
| **High availability (HA)** | Failure of an instance, node, or availability zone | Redundant replicas, health-checked load balancing, automatic database failover within a region | Region loss, data corruption, account compromise |
| **Disaster recovery (DR)** | Region loss, destroyed or corrupted data, compromised account, catastrophic operator error | Backups, cross-region replication, standby environment, rehearsed failover | Nothing by itself — it only works if exercised |
| **Backup** | Data loss and corruption, including logical errors replicated everywhere | Point-in-time recovery, immutable copies in a separate account/region | Downtime (a backup has a restore time) |

Failure scenarios this standard designs for:
1. **Zone failure** — one data center (availability zone) lost or partitioned.
2. **Region failure** — a whole region, or a regional control plane/service dependency, unavailable.
3. **Data destruction or corruption** — bad migration, buggy code writing wrong values, accidental `DELETE`/`DROP`, storage bug. Replication propagates all of these.
4. **Security disaster** — ransomware, malicious insider, or stolen credentials deleting resources *and* their backups.
5. **Dependency disaster** — an identity provider, DNS provider, payment processor, CI/CD system, or container registry is down or has terminated the account.
6. **Operational disaster** — a bad deploy or configuration push applied everywhere at once (handled first by [deployment-strategies.md](../../pipelines/deployment-strategies.md); DR is the backstop).

Out of scope: per-request resilience patterns (timeouts, retries, circuit breakers) and in-cluster HA configuration, which are covered in [kubernetes-cloud.md](kubernetes-cloud.md).

---

## 2. Core Philosophy & Golden Rules

> **"Recovery objectives are a business decision with a price; recovery capability is whatever you last proved in a drill."**

1. **RTO and RPO are set per service tier by the business, then engineered and priced.** *Recovery Time Objective* is the maximum tolerable time from disruption to restored service. *Recovery Point Objective* is the maximum tolerable window of lost data, measured backwards from the disruption. Lower numbers cost more (section 3.2); "zero and zero for everything" is a budget request, not a requirement.
2. **An untested backup is an assumption.** The only evidence that a backup works is a restore into a clean environment followed by validation of the data, on a schedule (R-113, R-161). Measured restore time is the real RTO floor.
3. **Replication is not backup.** Replicas faithfully copy deletions, corruption and ransomware encryption within seconds. Every data store needs point-in-time recovery or versioned, immutable copies in addition to replicas.
4. **Backups must survive the compromise of the primary account.** Store copies in a separate account/project (and region) with write-once retention, where production credentials cannot delete them.
5. **The DR environment is built from the same code as production** (R-159). A hand-built standby drifts; on the day it is needed it lacks the last six months of changes.
6. **Recovery must not depend on what just failed.** If the failover procedure needs the failed region's control plane, the down identity provider, the CI system hosted in the lost region, or a runbook stored in the wiki that is offline, there is no procedure.
7. **Failover is a decision with a named owner and explicit criteria.** Failing over has its own risks (data loss up to the replication lag, split-brain, cold capacity). The criteria, the authority to declare, and the steps are written down in advance.
8. **Plan failback before failing over.** Returning to the original region is a second migration under less time pressure but with diverged data; it needs the same rigor.
9. **Prefer designs that need no action to survive the common failures** (static stability): capacity already running in the surviving zones, health-check-driven routing, no API calls required during the event.

---

## 3. Architecture & DR Topology Decision Flow

```
                    Disruption
                        │
   ◄──── RPO ──────────►│◄────────────── RTO ───────────────────►
   last recoverable     │  detect → decide → fail over → verify  │ service
   data point           │                                        │ restored
────────┬───────────────┴──────┬──────────┬──────────────┬───────┴──────────►
        │                      │          │              │              time
   data written here      detection   declaration   traffic on
   is lost                (alerts)    (owner decides) recovery site

   RTO budget = detection + decision + execution + verification
   (the first two are often larger than the technical failover itself)

┌──────────────────┬──────────────────┬──────────────────┬──────────────────┐
│ BACKUP & RESTORE │ PILOT LIGHT      │ WARM STANDBY     │ ACTIVE-ACTIVE    │
├──────────────────┼──────────────────┼──────────────────┼──────────────────┤
│ Data copies only │ Data replicated  │ Full stack runs  │ All sites serve  │
│ in second region │ live; compute    │ scaled down;     │ traffic; data    │
│ Infra built from │ defined but off  │ scale up on      │ replicated both  │
│ IaC on demand    │ or minimal       │ failover         │ ways or sharded  │
├──────────────────┼──────────────────┼──────────────────┼──────────────────┤
│ RTO: hours-day+  │ RTO: tens of min │ RTO: minutes     │ RTO: ~seconds-   │
│ RPO: backup      │ to hours         │ RPO: replication │ minutes (routing)│
│ interval / PITR  │ RPO: replication │ lag              │ RPO: lag, or 0   │
│                  │ lag              │                  │ with sync writes │
└──────────────────┴──────────────────┴──────────────────┴──────────────────┘
   lowest cost  ───────────────────────────────────────────►  highest cost
                                                              and complexity
```

The RTO/RPO ranges in the diagram are orders of magnitude for orientation; the real values for a system are the ones measured in its drills.

### 3.1 Service Tiering (RTO/RPO Tiers)

Assign every service a tier; the tier fixes the minimum topology and drill frequency. The numbers below are an illustrative starting catalog — replace them with values agreed with the business owners, derived from the cost of downtime and of lost data for each service.

| Tier | Meaning | Example services | RTO target | RPO target | Minimum topology | Drill cadence |
|---|---|---|---|---|---|---|
| **0** | Shared foundations everything else needs | DNS, identity/SSO, secrets management, network, artifact registry, observability | At or below the tightest Tier 1 RTO | Near zero for config/state | Multi-region or provider-redundant; break-glass path | Quarterly |
| **1** | Revenue- or safety-critical, customer-facing | Checkout, auth API, core transaction store | Minutes to 1 hour | Seconds to minutes | Multi-AZ + warm standby or active-active | Quarterly failover; monthly restore test |
| **2** | Important, degraded operation acceptable for hours | Search, notifications, reporting API, admin tools | Hours | Minutes to 1 hour | Multi-AZ + pilot light | Semi-annual |
| **3** | Deferrable | Batch analytics, internal dashboards, dev tooling | 1 day or more | Up to 24 hours | Multi-AZ optional; backup & restore | Annual restore test |

Rules for tiering:
- **A service cannot have a better tier than its hard dependencies.** A Tier 1 API that needs a Tier 2 database to answer requests is Tier 2 in practice. Either raise the dependency or make it soft (cache, queue, degrade).
- **Tier 0 is usually forgotten.** Recovery of everything else needs DNS changes, credentials, images and dashboards; these must be reachable when the primary region and the corporate SSO are down.
- **RPO applies per data store**, and derived stores (search indexes, caches, analytics) can often have a looser RPO if they can be rebuilt from the source of truth — as long as the rebuild time fits the RTO.

### 3.2 DR Topology Decision Table

| Topology | What runs in the recovery site | Cost reasoning (relative to single-region production) | Failover work | Choose when |
|---|---|---|---|---|
| **Backup & restore** | Nothing; only backup copies and IaC | Storage for backups plus cross-region transfer. No idle compute. | Provision infrastructure from IaC, restore data, deploy, repoint traffic. RTO dominated by restore time, which grows with data size. | Tier 3; small datasets; RTO of many hours is acceptable |
| **Pilot light** | Data layer replicating continuously; network, IAM and base infrastructure in place; application compute at zero or minimal | Backup costs + an always-on replica database (often the largest line item) + minimal core. Compute is paid only during failover and drills. | Promote replica, scale application from zero, repoint traffic. Depends on capacity being obtainable at that moment. | Tier 2; data too large to restore within RTO, but minutes-to-hours of downtime is acceptable |
| **Warm standby** | Complete stack running at reduced capacity, receiving replicated data, continuously deployed | Pilot light + a fraction of production compute (sized to pass health checks and carry a defined minimum load) | Promote replica, scale up, shift traffic. Stack is already proven to start. | Tier 1 with RTO in minutes; when "will it even boot?" risk must be removed |
| **Active-active (multi-site)** | Every site serves production traffic | Each site must be able to absorb the others' load: two sites each sized for 100% is roughly double; three sites each sized for 50% is roughly one and a half times. Plus cross-region data transfer and significant engineering cost for data design. | Remove the failed site from routing; remaining sites already serve. | Tier 1 where RTO must be near zero **and** the data model tolerates multi-writer or per-region ownership |

Selection logic:

```
Is the dataset restorable from backup within the RTO?
├─ Yes, and RTO ≥ many hours ───────────────► Backup & restore
└─ No
   ├─ RTO in hours, capacity can be created on demand ─► Pilot light
   ├─ RTO in minutes ──────────────────────────────────► Warm standby
   └─ RTO near zero
        ├─ Data can be partitioned by region/tenant, or conflicts
        │  are resolvable (idempotent, commutative, last-writer-wins
        │  is acceptable) ──────────────────────────────► Active-active
        └─ Single-writer relational data with strong consistency
           ─► Active-passive warm standby with fast promotion
              (or a database built for multi-region consensus,
               accepting its write-latency cost)
```

Active-active is not "warm standby but better": it moves the hard problem from failover procedure to data consistency in normal operation. Choose it for the requirement, not for the diagram.

### 3.3 Multi-AZ vs Multi-Region

| Question | Multi-AZ (single region) | Multi-region |
|---|---|---|
| Failures covered | Instance, rack, data-center, zonal network | Regional outage, regional service/control-plane failure, some large-scale operator errors if regions are deployed independently |
| Replication | Synchronous is practical (low inter-zone latency), so zero-RPO failover is common in managed databases | Usually asynchronous (RPO = lag); synchronous cross-region adds round-trip latency to every commit |
| Complexity | Mostly configuration: spread replicas, enable multi-AZ on data stores | Architecture: data replication strategy, global routing, per-region deploys, config and secrets in each region, quotas |
| Cost drivers | Extra replicas, cross-zone data transfer | Duplicate infrastructure, cross-region transfer, engineering and drill time |
| Does not cover | Region loss, data corruption, account compromise | Data corruption, account compromise, a bad global deploy or global dependency |

Decision rule: **multi-AZ is the default for every production service** (it is the HA baseline, R-157 territory). Add multi-region when a stated RTO/RPO, contractual commitment, or regulatory requirement cannot be met by "restore in another region from backups", and only after multi-AZ, backups and restore drills are solid. Neither replaces immutable backups: both replicate logical damage.

Capacity note for multi-AZ: to survive the loss of one of N zones without overload, the remaining zones must carry full load. With three zones that means running at no more than about two-thirds utilization at peak, or accepting degraded performance until autoscaling adds capacity (which may itself be constrained during a zonal event).

### 3.4 Dependency Mapping

A recovery plan is only as good as its dependency map. For each Tier 0/1 service, record every dependency and classify it:

| Dependency class | Examples | Question to answer |
|---|---|---|
| **Data stores** | Databases, object storage, queues, search, caches | Where is the replica/backup? Who promotes it? What is the measured restore time? |
| **Platform** | Cluster, load balancers, DNS zones, certificates, secrets, KMS keys | Do they exist in the recovery region now, or only in code? Are keys available there? |
| **Internal services** | Auth, config, feature flags, service discovery | Same tier or better? Hard or soft dependency? |
| **Third parties** | Payment, email/SMS, identity provider, CDN, LLM/API vendors | Is there a status feed, a fallback provider, or a degraded mode? IP allowlists that include the recovery region's egress addresses? |
| **Delivery tooling** | Git hosting, CI/CD, artifact/container registry, IaC state backend | Can you deploy to the recovery region if the primary region (or the vendor) is down? Are images replicated? |
| **People and access** | On-call roster, break-glass credentials, runbooks, chat/paging | Reachable without SSO and without the primary region? |

Derive the map from evidence (traces, network flow logs, IaC references), not from memory, and re-derive it periodically; undeclared dependencies are the usual cause of failed drills. Circular dependencies (the secrets manager needs the cluster, the cluster needs the secrets manager to start) must be broken with a documented cold-start order.

---

## 4. Concrete Production Code & Patterns

### 4.1 Service Recovery Catalog (source of truth for tiers)

```yaml
# dr/catalog.yaml — reviewed in pull requests; consumed by drill automation and dashboards
services:
  - name: checkout-api
    tier: 1
    owner: payments-team
    rto_minutes: 30
    rpo_minutes: 5
    topology: warm-standby
    primary_region: eu-west-1
    recovery_region: eu-central-1
    data_stores:
      - name: checkout-postgres
        kind: postgresql
        replication: async-cross-region
        pitr_retention_days: 14
        last_restore_drill: 2026-01-15
        measured_restore_minutes: 22
    hard_dependencies: [auth-api, payments-gateway, secrets-manager]
    soft_dependencies: [recommendations, email-notifications]
    runbook: dr/runbooks/checkout-api-failover.md
    last_failover_drill: 2026-02-10
    measured_failover_minutes: 18

  - name: reporting-api
    tier: 3
    owner: analytics-team
    rto_minutes: 1440
    rpo_minutes: 1440
    topology: backup-restore
    primary_region: eu-west-1
    recovery_region: eu-central-1
    data_stores:
      - name: reporting-warehouse
        kind: object-storage
        replication: versioned-cross-region-copy
    hard_dependencies: [auth-api]
    soft_dependencies: []
    runbook: dr/runbooks/reporting-restore.md
```

Dates and durations above are sample values. A CI check should fail when `measured_restore_minutes` exceeds `rto_minutes`, when a drill date is older than the tier's cadence, or when a hard dependency has a worse tier than the service.

### 4.2 Immutable, Cross-Region, Cross-Account Backups (Terraform, AWS example)

```hcl
# Vault in the recovery region, owned by a dedicated backup account.
resource "aws_backup_vault" "dr" {
  provider    = aws.backup_account_recovery_region
  name        = "dr-vault"
  kms_key_arn = aws_kms_key.backup_recovery.arn
}

# Write-once retention: after the cooling-off period nobody, including the
# account root user, can shorten retention or delete recovery points early.
resource "aws_backup_vault_lock_configuration" "dr" {
  provider            = aws.backup_account_recovery_region
  backup_vault_name   = aws_backup_vault.dr.name
  min_retention_days  = 14
  max_retention_days  = 400
  changeable_for_days = 7
}

resource "aws_backup_plan" "tier1" {
  name = "tier1-continuous-and-daily"

  rule {
    rule_name                = "continuous-pitr"
    target_vault_name        = aws_backup_vault.primary.name
    schedule                 = "cron(0 * * * ? *)"
    enable_continuous_backup = true

    lifecycle {
      delete_after = 14
    }
  }

  rule {
    rule_name         = "daily-with-dr-copy"
    target_vault_name = aws_backup_vault.primary.name
    schedule          = "cron(15 2 * * ? *)"

    lifecycle {
      delete_after = 35
    }

    copy_action {
      destination_vault_arn = aws_backup_vault.dr.arn

      lifecycle {
        delete_after = 90
      }
    }
  }
}

# Select resources by tag so new Tier 1 data stores are covered automatically.
resource "aws_backup_selection" "tier1" {
  name         = "tier1-by-tag"
  plan_id      = aws_backup_plan.tier1.id
  iam_role_arn = aws_iam_role.backup.arn

  selection_tag {
    type  = "STRINGEQUALS"
    key   = "dr-tier"
    value = "1"
  }
}
```

Retention values are illustrative: choose PITR retention to exceed your longest plausible time-to-detect for silent corruption, and long-term retention from compliance requirements. The properties that matter are structural: (1) copies leave the production account and region, (2) retention is enforced by a lock that production credentials cannot lift, (3) the encryption key for the copies lives in the recovery region/account — a backup encrypted with a key that only exists in the failed region is unreadable, and (4) coverage is tag-driven and an alert fires for Tier 1/2 resources that have no recent recovery point.

### 4.3 Automated Restore Drill (PostgreSQL PITR on a managed service)

Run on a schedule; the script fails loudly if the restore does not complete, exceeds the RTO budget, or the restored data fails validation. It records measured duration as evidence.

```bash
#!/usr/bin/env bash
set -euo pipefail

SOURCE_DB="${SOURCE_DB:?source instance identifier required}"
RTO_BUDGET_SECONDS="${RTO_BUDGET_SECONDS:-1800}"
DRILL_DB="drill-${SOURCE_DB}-$(date -u +%Y%m%d%H%M)"
DRILL_SUBNET_GROUP="${DRILL_SUBNET_GROUP:?isolated subnet group required}"
DRILL_SECURITY_GROUP="${DRILL_SECURITY_GROUP:?isolated security group required}"
MAX_STALENESS_SECONDS="${MAX_STALENESS_SECONDS:-900}"

cleanup() {
  aws rds delete-db-instance --db-instance-identifier "$DRILL_DB" \
    --skip-final-snapshot --delete-automated-backups >/dev/null 2>&1 || true
}
trap cleanup EXIT

START_EPOCH="$(date +%s)"

# Restore into an isolated network so the copy can never be reached by production clients.
aws rds restore-db-instance-to-point-in-time \
  --source-db-instance-identifier "$SOURCE_DB" \
  --target-db-instance-identifier "$DRILL_DB" \
  --use-latest-restorable-time \
  --db-subnet-group-name "$DRILL_SUBNET_GROUP" \
  --vpc-security-group-ids "$DRILL_SECURITY_GROUP" \
  --no-publicly-accessible \
  --tags Key=purpose,Value=dr-drill >/dev/null

aws rds wait db-instance-available --db-instance-identifier "$DRILL_DB"

DRILL_HOST="$(aws rds describe-db-instances --db-instance-identifier "$DRILL_DB" \
  --query 'DBInstances[0].Endpoint.Address' --output text)"

# Validation: the data must be present, recent, and internally consistent.
# PGUSER / PGPASSWORD / PGDATABASE are injected by the scheduler from the secrets manager.
STALENESS_SECONDS="$(psql --host "$DRILL_HOST" --no-psqlrc --tuples-only --no-align \
  --command "SELECT COALESCE(EXTRACT(EPOCH FROM (now() - max(created_at)))::bigint, 999999999) FROM orders")"
ORPHAN_ROWS="$(psql --host "$DRILL_HOST" --no-psqlrc --tuples-only --no-align \
  --command "SELECT count(*) FROM order_items oi LEFT JOIN orders o ON o.id = oi.order_id WHERE o.id IS NULL")"

ELAPSED_SECONDS="$(( $(date +%s) - START_EPOCH ))"
echo "restore_seconds=${ELAPSED_SECONDS} staleness_seconds=${STALENESS_SECONDS} orphan_rows=${ORPHAN_ROWS}"

if [ "$STALENESS_SECONDS" -gt "$MAX_STALENESS_SECONDS" ]; then
  echo "FAIL: newest restored row is older than the allowed staleness (RPO evidence)" >&2
  exit 1
fi
if [ "$ORPHAN_ROWS" -ne 0 ]; then
  echo "FAIL: referential integrity check failed on restored data" >&2
  exit 1
fi
if [ "$ELAPSED_SECONDS" -gt "$RTO_BUDGET_SECONDS" ]; then
  echo "FAIL: restore took longer than the RTO budget" >&2
  exit 1
fi
echo "PASS: restore drill completed within budget"
```

Notes: the staleness check assumes the table receives writes continuously (pick a table that does, or write a heartbeat row on a schedule); the validation queries must be specific to the schema — row counts against a recorded baseline, checksums of critical tables, and an application smoke test against the restored instance are stronger evidence than "the instance started". Restore duration grows with data size, so the measured number must be re-taken as the dataset grows.

### 4.4 Health-Check-Driven DNS Failover (Terraform, AWS example)

```hcl
resource "aws_route53_health_check" "primary" {
  fqdn              = "origin-primary.example.com"
  port              = 443
  type              = "HTTPS"
  resource_path     = "/readyz"
  request_interval  = 10
  failure_threshold = 3

  tags = {
    Name = "checkout-primary"
  }
}

resource "aws_route53_record" "api_primary" {
  zone_id         = aws_route53_zone.public.zone_id
  name            = "api.example.com"
  type            = "A"
  set_identifier  = "primary"
  health_check_id = aws_route53_health_check.primary.id

  failover_routing_policy {
    type = "PRIMARY"
  }

  alias {
    name                   = aws_lb.primary.dns_name
    zone_id                = aws_lb.primary.zone_id
    evaluate_target_health = true
  }
}

resource "aws_route53_record" "api_secondary" {
  zone_id        = aws_route53_zone.public.zone_id
  name           = "api.example.com"
  type           = "A"
  set_identifier = "secondary"

  failover_routing_policy {
    type = "SECONDARY"
  }

  alias {
    name                   = aws_lb.recovery.dns_name
    zone_id                = aws_lb.recovery.zone_id
    evaluate_target_health = true
  }
}
```

With `request_interval = 10` and `failure_threshold = 3`, detection takes on the order of 30 seconds, after which resolvers still serve the old answer until their cached record expires. These values trade detection speed against flapping on transient errors; tune them from observed false-positive rates.

### 4.5 DNS and Traffic Management Options

| Mechanism | Failover speed | Strengths | Weaknesses |
|---|---|---|---|
| **DNS failover records** (health-checked primary/secondary) | Detection time + record TTL + client caching | Simple, provider-agnostic, works for any protocol | Some clients and resolvers cache beyond TTL; long-lived connections do not re-resolve; very low TTLs raise query volume and resolver dependence |
| **Weighted / latency DNS** (active-active) | Same as above for removal of a site | Gradual shifts, per-region steering | Same caching limits; weights are approximate |
| **Anycast / global load balancer / accelerator** (fixed IPs, routing changes at the network edge) | Seconds; no DNS propagation | Not subject to DNS caching; connection-level health steering | Provider-specific; the global service itself is a dependency |
| **CDN / edge origin failover** | Per-request, on origin error or health check | Transparent to clients; can serve stale content during failover | Only for HTTP; origin failover rules must cover non-idempotent requests carefully |
| **Client-side endpoint lists** (SDK/mobile app knows several endpoints) | Immediate per client | No shared routing dependency | Requires client updates; policy lives in shipped binaries |

Rules:
- **Make the automatic path depend on the data plane, not the control plane.** Health-check-driven failover keeps working when a provider's management API is impaired; a runbook step that says "edit the DNS record through the console/API" may not. Where a manual switch is wanted, implement it as something the data plane already evaluates (for example a health check whose target you control), and verify with your provider's guidance which operations are data-plane.
- **DNS TTL**: 30–60 seconds on failover records is a common starting point. Lower the TTL well before a planned migration, because the previous TTL governs existing caches.
- **Automatic failover of traffic is safe only when the data layer in the recovery site is already writable or the application can run read-only.** If the database needs promotion, traffic failover must be sequenced with it (4.6), otherwise users reach a healthy stack that cannot write.
- **Decide deliberately between automatic and manual declaration** for regional failover. Automatic minimizes RTO; manual avoids failing over (and losing the replication-lag window of data) on a transient or partial event. A common compromise is automatic for stateless and read paths, human-approved for database promotion.

### 4.6 Failover Runbook (active-passive, asynchronous replication)

Store runbooks where they are readable during the disaster (replicated repository, printed copy or offline export for Tier 0), and write each step as a command or a checkable condition.

| # | Step | Detail and verification |
|---|---|---|
| 1 | **Declare** | Incident commander confirms the declaration criteria are met (for example: primary region unable to serve Tier 1 traffic for longer than the agreed threshold with no recovery estimate inside the RTO). Record the time. Start stakeholder and status-page communication. |
| 2 | **Freeze change** | Stop deployments, migrations and scheduled jobs in both regions. |
| 3 | **Fence the old primary** | Prevent writes to the old primary: remove it from routing, scale writers to zero or revoke the application's database credentials/network path. If the primary region is unreachable, apply fencing that takes effect when it returns (it must come back **unable to accept writes**). |
| 4 | **Record replication position** | Capture replica lag/last-applied position. This is the actual data-loss window (achieved RPO). If the old primary is reachable and healthy enough, let the replica catch up first. |
| 5 | **Promote the recovery data stores** | Promote the replica database; switch queues, object-storage replication and caches according to their own procedures. Verify the promoted database accepts writes. |
| 6 | **Scale the recovery stack** | Scale application and worker capacity to production levels; confirm capacity was actually obtained (quotas, instance availability). Warm caches/pools if required. |
| 7 | **Point configuration at the new primary** | Connection strings, secrets and feature flags in the recovery region reference the promoted stores. Ideally this is already true through a stable writer endpoint. |
| 8 | **Shift traffic** | Flip the routing control (health check, weight, or global load balancer). Start with a small share if the mechanism allows, then all. |
| 9 | **Verify** | Synthetic end-to-end transactions pass; error ratio and latency within SLO; background jobs running exactly once; third parties accept calls from recovery-region egress addresses. |
| 10 | **Reconcile lost writes** | Identify transactions accepted by the old primary but not replicated (from its logs/WAL when it returns, from payment-provider records, from client retries). Decide re-apply, compensate, or notify. |
| 11 | **Stabilize** | Re-establish backups and a new replica for the now-primary region: until then the system has no DR. Record achieved RTO and RPO. |

### 4.7 Failback Procedure

Failback is a planned migration, done when the original region is healthy and the team is rested:

1. **Do not reuse the old primary's data as-is.** It may contain writes that were never replicated (diverged timeline). Rebuild it as a fresh replica of the current primary, or rewind it using the database's supported mechanism, after extracting unreplicated transactions for reconciliation.
2. **Re-establish replication** from the current primary to the original region and wait until lag is consistently low.
3. **Restore full capacity** in the original region and verify it with synthetic traffic.
4. **Schedule the switchover** in a low-traffic window. Use a *planned* switchover: stop or drain writes briefly, let the replica reach the same position (zero data loss), promote, repoint, resume. This is the same procedure as a no-loss drill.
5. **Shift traffic gradually**, verify, then re-establish the recovery region as the standby and confirm backups and replication are healthy.
6. **Review**: update the runbook with everything that was improvised.

It is legitimate to decide **not** to fail back and to redesignate the regions; what is not acceptable is running indefinitely without a standby.

### 4.8 Game Days and Drill Program

| Drill type | What it proves | Blast radius | Cadence (starting point) |
|---|---|---|---|
| **Tabletop** | People know roles, criteria, and where runbooks are; gaps in dependencies and access surface | None | Twice a year; whenever the on-call rotation changes substantially |
| **Restore test** (4.3) | Backups are restorable, complete, and within the time budget | None (isolated) | Automated monthly or weekly for Tier 1; at least annually for every tier |
| **Component failover** | Database promotion, zone evacuation, cache loss behave as designed | Limited; run in staging first, then production off-peak | Quarterly for Tier 1 |
| **Regional failover game day** | The end-to-end runbook works with real traffic; measured RTO/RPO | High; announced, staffed, with abort criteria | At least annually for Tier 1; more often as confidence grows |
| **Dependency-loss exercise** | Behavior when SSO, CI/CD, registry, or a third-party API is unavailable | Varies | Annually |

A game-day plan states: hypothesis ("failing over checkout takes under 30 minutes and loses under 5 minutes of data"), scope and exclusions, steady-state metrics to watch, abort conditions and the rollback step, roles (commander, operator, observer/scribe, communications), and customer-communication plan. Afterwards, record achieved RTO/RPO in the catalog (4.1), file every surprise as a tracked action, and repeat the drill after the fixes. Rotate the operator role so the procedure does not depend on one person, and periodically run a drill with the usual expert unavailable.

---

## 5. Security & Performance Considerations

### 5.1 Data-consistency hazards

| Hazard | Mechanism | Mitigation |
|---|---|---|
| **Lost writes on failover** | Asynchronous replication: commits acknowledged by the primary but not yet shipped are absent on the promoted replica | Monitor and alert on replication lag against the RPO; choose synchronous replication for the stores where zero loss is required and its latency is acceptable; idempotency keys so clients can safely retry |
| **Split-brain** | Old primary returns (or was only partitioned) and accepts writes while the new primary is live | Fencing before promotion; a single authoritative writer endpoint; quorum-based leader election with an odd number of voters across failure domains |
| **Cross-store inconsistency** | Database, object storage, search index and queue each restore/replicate to a different point in time | Define a source of truth; make derived stores rebuildable; store references so that "row exists, object missing" is detectable; reconcile after failover |
| **Duplicate or lost messages** | Queue replication lag, consumer offsets not replicated, or replay after failover | Idempotent consumers, deduplication keys, and the transactional outbox so that messages can be regenerated from the database |
| **Duplicate side effects** | Scheduled jobs or workers running in both regions; retries of non-idempotent external calls | Single-active scheduling with a lease in the primary data store; idempotency keys with external providers |
| **Sequence and ID collisions** | Sequences replicated asynchronously or independently per region | Globally unique IDs (UUID/ULID-style) or per-region ID ranges; after promotion, advance sequences past any possibly-used value |
| **Silent corruption replicated everywhere** | Logical error or bug propagates through replication | PITR with retention longer than time-to-detect; periodic data-integrity checks; delayed replica where supported |
| **Multi-writer conflicts (active-active)** | Concurrent writes to the same record in two regions | Avoid by design (region- or tenant-pinned writes); otherwise explicit conflict resolution (CRDTs, version vectors, application merge); last-writer-wins silently discards data |
| **Clock dependence** | Conflict resolution or "newest wins" logic uses wall-clock time across regions | Do not order events across regions by wall clock unless the system provides bounded clock uncertainty; use logical versions |

### 5.2 Security

- **Backup isolation and immutability**: separate account/project, write-once retention lock, MFA or multi-party approval for any backup-policy change, and alerts on deletion attempts. Backups hold the same sensitive data as production and need the same encryption and access controls.
- **Keys and secrets in the recovery site**: encryption keys, TLS certificates, and application secrets must be present and current in the recovery region. Test decryption of a restored backup, not just its existence.
- **Break-glass access**: a small number of emergency credentials that work without the primary identity provider, stored offline or in a separate system, with hardware-backed MFA, alerting on every use, and a periodic test.
- **Equal controls**: the recovery environment enforces the same network policy, logging, and access controls as production. A standby with relaxed security is a standing backdoor into replicated production data.
- **Data residency**: the recovery region must satisfy the same legal constraints on data location as the primary; this can restrict region choice.
- **Restore safety**: restored environments must not send real emails, charge cards, or call production webhooks; isolate their network and neutralize outbound integrations (R-171, R-172 apply to drill automation that deletes resources).

### 5.3 Performance and capacity

- **Replication lag is the live RPO.** Export it as a metric per data store and alert when it approaches the objective. Lag spikes during bulk writes and migrations; schedule those with DR in mind.
- **Recovery-region capacity is not guaranteed on demand.** During a regional event many tenants request capacity in the same neighboring regions. For Tier 1, hold quotas at production level, keep warm capacity or reservations sized for the minimum viable load, and test scale-up time.
- **Cold-start effects**: empty caches, cold connection pools, and unwarmed JIT make the recovery site slower exactly when it receives full load. Include pre-warming or load shedding in the runbook, and make sure the database behind it can take the cache-miss storm.
- **Synchronous replication cost**: every commit waits for the remote acknowledgement; cross-region round trips add directly to write latency and couple availability to the link. Measure before choosing it.
- **Backup windows**: snapshot and export jobs consume I/O; schedule and throttle them, and prefer continuous log archiving over frequent full dumps for large databases.
- **Detection and decision time dominate short RTOs.** Symptom-based alerting (R-243) and pre-agreed declaration criteria usually save more minutes than faster promotion tooling.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| Backups exist but have never been restored | Corrupt, incomplete, or unusably slow restore discovered during the disaster | Scheduled automated restore drills with data validation and timing |
| "We have replicas, so we have backups" | A bad `DELETE` or ransomware is replicated in seconds | PITR plus immutable, versioned copies |
| Backups in the same account and region as production | One compromised credential or regional event destroys both | Cross-account, cross-region copies with retention lock |
| RTO/RPO declared without measurement or cost | Objectives that the architecture cannot meet; surprise during an incident | Tiered objectives agreed with the business; measured values recorded from drills |
| Standby environment built by hand | Drift: missing services, old versions, wrong config at failover | Same IaC and deployment pipeline for both regions; standby deployed on every release |
| Failover depends on the failed region | Runbook needs its control plane, registry, CI, or secrets | Replicate delivery tooling and Tier 0; data-plane failover paths |
| Promotion without fencing | Split-brain: two primaries accept divergent writes | Fence first; single writer endpoint; quorum |
| Reusing the old primary after failover without rebuild | Diverged timeline corrupts or blocks replication | Rebuild as a replica or use a supported rewind; reconcile lost writes |
| No plan for failback | Weeks without a standby; rushed, risky return | Documented planned-switchover procedure |
| Only the expert can run the failover | Recovery time depends on one person's availability | Written runbooks, rotated drill operators |
| Capacity assumed available in the recovery region | Scale-up fails on quotas or stock-outs | Pre-raised quotas, warm capacity, tested scale-up |
| Encryption keys or secrets only in the primary region | Backups and replicas unreadable; services cannot start | Multi-region keys and replicated secrets, verified by restore tests |
| DNS failover with long TTLs or pinned clients | Traffic keeps going to the dead site well past the cutover | Short TTLs on failover records, anycast/global LB for strict RTOs, client re-resolution |
| Third-party allowlists cover only primary egress IPs | Recovery site healthy but payment/email calls rejected | Register recovery-region egress addresses in advance; verify in drills |
| DR drills only in staging | Production-only differences (data size, quotas, integrations) untested | Production game days with controlled blast radius |
| Active-active adopted without a data-conflict design | Silent data loss through last-writer-wins | Region-pinned writes or explicit conflict resolution; otherwise active-passive |

---

## 7. Verification Checklist

- [ ] Every production service has a tier, owner, RTO and RPO recorded in a reviewed catalog, agreed with the business owner.
- [ ] No service has a hard dependency with a worse tier than itself; the dependency map is derived from traces/IaC and refreshed on a schedule.
- [ ] All production data stores have point-in-time recovery enabled, with retention longer than the plausible time-to-detect corruption.
- [ ] Backup copies exist in a separate account and region with enforced immutable retention; deletion attempts alert.
- [ ] Restore drills run automatically, validate data, and record measured restore time; the latest measurement is within the RTO.
- [ ] Replication lag is monitored per data store with alerts tied to the RPO.
- [ ] The recovery environment is created and updated by the same IaC and delivery pipeline as production.
- [ ] Encryption keys, secrets, certificates, container images and IaC state are available in the recovery region without the primary.
- [ ] Failover and failback runbooks exist as step-by-step procedures, are stored where they are reachable during an outage, and name the declaration authority and criteria.
- [ ] Fencing of the old primary is an explicit, tested runbook step before promotion.
- [ ] Traffic failover uses health-check-driven or data-plane mechanisms; DNS TTLs on failover records are short and verified.
- [ ] Recovery-region quotas and minimum warm capacity are sized for Tier 1 load and tested.
- [ ] Break-glass access works without the primary identity provider and is tested and audited.
- [ ] A failover game day for Tier 1 services has been executed within the agreed cadence, and achieved RTO/RPO are recorded.
- [ ] Post-drill actions are tracked to completion and the drill is repeated after significant fixes.
- [ ] Third-party integrations accept traffic from the recovery site, and a degraded mode exists for each critical vendor outage.

<!-- devskill:eof path=sections/devops-infrastructure/disaster-recovery-business-continuity.md read-check=eb4989 -->
