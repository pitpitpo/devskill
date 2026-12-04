# 💰 FinOps & Cost Engineering (`finops-cost-engineering.md`)

> **Capability Focus**: Cost allocation, unit economics, rightsizing, commitments vs on-demand vs spot, storage and egress, observability and LLM spend, budgets and anomaly alerts, cost review in pull requests
> **Version Policy**: Evergreen — prices, discount terms and service names change; read the provider's current pricing (`R-281`, `R-282`)
> **Classification**: Cross-Cutting Infrastructure Economics
> **Applicability**: Platform teams, architects, engineering leads
> **Governing Rules**: **R-160**, **R-272**, **R-146**
> **Prerequisites**: [`terraform-iac.md`](terraform-iac.md), [`kubernetes-cloud.md`](kubernetes-cloud.md), [`observability-telemetry.md`](observability-telemetry.md)

---

## 1. Title, Metadata & Scope

Cost is a non-functional requirement with a feedback loop of weeks: the bill arrives long after the merge. The aim is to show spend to the person who can change it, early enough to change it. No prices appear here because they go stale; the methods do not.

---

## 2. Core Philosophy & Golden Rules

> **Optimize cost per unit of value, not the bill.**

1. **Allocate before optimizing.** Spend without an owner does not shrink.
2. **Track a unit cost** (per request, tenant or document). A bill that doubles while usage triples is an improvement.
3. **Remove waste, then rightsize, then commit.** Committing first locks in the waste.
4. **Architecture dominates tuning.** Data movement, idle capacity and retention usually outweigh instance choice.
5. **Put a ceiling on everything that scales automatically.**
6. **Compare saving with engineering cost and added risk.**

---

## 3. Architecture & Decision Tables

```text
tags ─► allocation ─► unit cost ─► budget + anomaly alert ─► owner
PR ─► cost estimate ─► reviewer                                │
            ▲──────────────── backlog of reductions ◄──────────┘
```

### 3.1 Compute purchasing

| Option | Choose when | Avoid when |
|---|---|---|
| On-demand | New or unpredictable load | Stable load for months |
| Commitment (reserved, savings plan) | Baseline is measured and stable after rightsizing | Architecture may change within the term |
| Spot / preemptible | Interruptible and checkpointed: CI, batch, stateless replicas | Single replica, long non-resumable work |
| Scale-to-zero serverless | Bursty, low duty cycle | Sustained high utilization |

Commit to the measured minimum, not the average, and let on-demand absorb the rest.

### 3.2 Serverless vs always-on break-even

```text
break_even_requests = monthly_fixed_cost / cost_per_request
```

Illustration with invented numbers: a fixed service at 60/month versus 0.000004 per request breaks even at 15,000,000 requests a month. Include the load balancer, NAT and minimum replicas in the fixed side, and gateway, logging and cold-start mitigation in the per-request side.

### 3.3 Where spend hides

| Area | Typical cause | First check |
|---|---|---|
| Egress | Cross-zone chatter, NAT, no CDN | Bytes by path |
| Storage | Old snapshots, incomplete multipart uploads | Lifecycle rules |
| Logs and metrics | Debug logs, high-cardinality labels | Ingest by service |
| Databases | Peak-sized all month | CPU and IOPS over 30 days |
| Kubernetes | Requests far above usage | Requested vs used |
| Non-production | Running nights and weekends | Schedule |
| LLM calls | Long contexts, retries, oversized model | Tokens by feature |

---

## 4. Concrete Production Code & Patterns

### 4.1 Enforce allocation tags

```hcl
variable "owner" {
  type = string
  validation {
    condition     = length(var.owner) > 0
    error_message = "owner is required for cost allocation."
  }
}

variable "environment" {
  type = string
  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be dev, staging or prod."
  }
}

provider "aws" {
  default_tags {
    tags = {
      owner       = var.owner
      service     = var.service
      environment = var.environment
    }
  }
}

variable "service" {
  type = string
}
```

Tags usually apply only from activation onward. Split shared costs by a measured driver such as requests, not evenly.

### 4.2 Unit cost

```sql
SELECT c.month,
       c.service,
       c.amount                                AS cost,
       u.requests,
       c.amount * 1000 / NULLIF(u.requests, 0) AS cost_per_1k_requests
FROM monthly_cost c
JOIN monthly_usage u USING (month, service)
ORDER BY c.service, c.month;
```

Alert on a change in unit cost: it separates growth from regression.

### 4.3 Kubernetes rightsizing signal

```yaml
groups:
  - name: rightsizing
    rules:
      - record: namespace:cpu_request_utilization:ratio
        expr: |
          sum by (namespace) (rate(container_cpu_usage_seconds_total{container!=""}[1h]))
            /
          sum by (namespace) (kube_pod_container_resource_requests{resource="cpu"})
      - alert: CpuRequestsMostlyUnused
        expr: avg_over_time(namespace:cpu_request_utilization:ratio[7d]) < 0.2
        for: 1d
        labels:
          severity: ticket
        annotations:
          summary: "Namespace {{ $labels.namespace }} uses under 20% of requested CPU over 7 days"
```

The 20% threshold is a starting point. Size CPU requests near sustained use and memory requests near observed peak: CPU shortage throttles, memory shortage kills. Savings appear only when nodes are removed, so check that the cluster autoscaler consolidates.

### 4.4 Storage lifecycle

```hcl
resource "aws_s3_bucket_lifecycle_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  rule {
    id     = "abort-incomplete"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  rule {
    id     = "tier-and-expire-exports"
    status = "Enabled"
    filter {
      prefix = "exports/"
    }
    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }
    expiration {
      days = 180
    }
  }
}
```

Colder tiers add retrieval fees, minimum durations and minimum object sizes. Moving many tiny objects can raise the bill.

### 4.5 LLM budget guard

```python
from dataclasses import dataclass


class BudgetExceeded(Exception):
    """Raised before a call that would pass the tenant's limit."""


@dataclass(frozen=True)
class Price:
    input_micros_per_token: int   # millionths of a currency unit, from the provider's current price list
    output_micros_per_token: int


def worst_case_micros(price: Price, input_tokens: int, max_output_tokens: int) -> int:
    return (
        price.input_micros_per_token * input_tokens
        + price.output_micros_per_token * max_output_tokens
    )


def authorize(spent_micros: int, limit_micros: int, worst_case: int) -> None:
    if spent_micros + worst_case > limit_micros:
        raise BudgetExceeded("tenant token budget would be exceeded")
```

Prices can be fractions of a micro-unit per token; pick a smaller base unit if so. Reserve the worst case atomically before the call and reconcile with actual usage afterward, or parallel calls overspend. The largest savings usually come from shorter context, caching stable prefixes, routing easy work to a smaller model, and bounding retries and agent steps. Verify quality with evals after each change: [LLM integration](../ai-ml/llm-integration.md).

### 4.6 Cost in pull requests

Estimate the infrastructure diff in CI (for example with Infracost) and post the monthly delta. Require approval above a team-chosen amount instead of failing automatically. Estimators cannot see usage-based charges without a usage file, so state the assumed volume in the PR.

### 4.7 Budgets and anomalies

| Alert | Reaches |
|---|---|
| Forecast above budget | Service owner |
| Daily spend well above the same weekday | Owner and platform |
| Untagged spend above a small share | Platform |
| New region or service in use | Security as well: a common sign of stolen credentials |

Billing data lags by hours, so alerts do not stop runaway spend. Quotas, concurrency limits and maximum replica counts do.

---

## 5. Security & Performance Considerations

- Never save by removing backups, audit logs, encryption or a needed availability zone without a recorded risk decision.
- Sample traces and drop debug logs; keep errors and security events complete.
- Lower headroom raises saturation risk. Re-run the load test after rightsizing: [performance testing](../testing-qa/performance-load-testing.md).
- Unbounded public endpoints that trigger paid work (email, SMS, LLM, image processing) are denial-of-wallet targets; authenticate, rate limit and cap them.
- Give billing read access to engineers, and write access to few.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-pattern | Failure | Correct approach |
|---|---|---|
| Commit before rightsizing | Pays for waste for the term | Measure, trim, commit |
| Optimize the smallest line item | No effect | Sort by spend |
| Average CPU for sizing | Peaks throttle | Percentiles over a full cycle |
| NAT for object-storage traffic | Per-byte fees | Private endpoint |
| Unique ID as metric label | Cardinality explosion | Put it in logs or traces |
| Autoscaler without a maximum | Unlimited bill | Cap and alert at the cap |
| Multi-region "just in case" | Cost without an RTO | Derive from [DR tiers](disaster-recovery-business-continuity.md) |
| Cost saving without follow-up | Regresses in weeks | Unit-cost alert |

---

## 7. Verification Checklist

- [ ] At least the agreed share of spend is tagged with owner, service and environment.
- [ ] Unit cost is charted for top services and alerts on regression.
- [ ] Every autoscaler, queue consumer and paid API has a hard ceiling.
- [ ] Storage has lifecycle rules, including incomplete uploads and snapshots.
- [ ] Log and metric ingest is attributed by service.
- [ ] Commitments cover only a measured baseline, with expiry tracked.
- [ ] Non-production is scheduled off or scales to zero.
- [ ] LLM features have per-tenant budgets reserved before calls.
- [ ] Infrastructure PRs show a cost delta with stated assumptions.
- [ ] Each saving was checked against reliability and quality.

<!-- devskill:eof path=sections/devops-infrastructure/finops-cost-engineering.md read-check=8151b6 -->
