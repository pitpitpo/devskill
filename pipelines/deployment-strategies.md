# 🚢 Production Deployment Strategies: Blue/Green, Canary & Progressive Delivery

> **Standard Identifier**: `PL-DEPLOY-STRATEGIES-001`  
> **Status**: Active / Production Standard  
> **Version Policy**: Evergreen — controller API versions, image tags and CLI flags below are illustrative; verify against the current stable release of each tool (`R-281`, `R-282`).  
> **Target Audience**: Platform Engineers, SREs, Release Architects  
> **Classification**: Level 4 Pipeline Engineering Guide  
> **Governing Rules**: **R-108**, **R-109**, **R-145**, **R-147**, **R-157**, **R-158**, **R-159**, **R-243**, **R-280**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Decouple deployment from release. Deploy new code to production infrastructure without exposing it, verify health, and progressively shift customer traffic using automated metric gates that abort on regression. Every version must be able to run next to the previous one.*

A "big bang" deployment (stop the old version, start the new one) has a downtime window by construction and exposes every user to a regression at once. The alternatives below trade infrastructure cost and tooling complexity for a smaller blast radius and a faster way back. Three ideas underlie all of them:

1. **Deployment ≠ release.** Deployment puts a version on servers; release exposes behavior to users. Traffic weights and feature flags are the release controls.
2. **Mixed-version operation is the normal state.** During any zero-downtime rollout, versions N and N+1 serve traffic simultaneously against the same database, caches, queues and clients. Anything that N cannot tolerate from N+1 (or the reverse) is an outage that only appears mid-rollout — and again during rollback.
3. **Rollback is a deployment too.** If going back requires a schema downgrade, a cache flush, or a manual step nobody has practiced, it is not a rollback plan.

---

## 2. Deployment Topology Comparison Matrix

```
                      ┌────────────────────────────────────────────────────────┐
                      │              DEPLOYMENT PATTERNS COMPARISON            │
                      └──────────────────────────┬─────────────────────────────┘
                                                 │
          ┌──────────────────────────────────────┼──────────────────────────────────────┐
          ▼                                      ▼                                      ▼
   ┌──────────────┐                       ┌──────────────┐                       ┌──────────────┐
   │ ROLLING      │                       │ BLUE / GREEN │                       │ CANARY       │
   │ UPDATE       │                       │ CUTOVER      │                       │ RELEASE      │
   ├──────────────┤                       ├──────────────┤                       ├──────────────┤
   │ Replace pods │                       │ Stand up 100%│                       │ Route 1% ->  │
   │ incrementally│                       │ parallel env │                       │ 5% -> 25%    │
   │ in place     │                       │ Switch router│                       │ -> 100%      │
   └──────────────┘                       └──────────────┘                       └──────────────┘
```

| Strategy | Zero Downtime? | Resource Overhead | Rollback Speed | Blast Radius | Complexity | Best For |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Recreate** | No | None | Slow (redeploy old version) | All users, with downtime | Lowest | Dev environments; workloads that cannot run two versions at once (single-writer legacy systems) inside a maintenance window |
| **Rolling Update** | Yes (if probes and draining are configured) | `maxSurge` worth of extra pods | Moderate (reverse rollout, minutes) | Grows with the rollout; no built-in metric gate | Low (native Kubernetes) | Default for stateless services where a brief partial regression is tolerable |
| **Blue/Green** | Yes | Up to 100% (second full fleet during cutover) | Fast (switch router back) while the old fleet is still running | All users at cutover, but pre-cutover verification on the idle fleet | Medium | Releases needing an atomic switch, pre-production verification on real infrastructure, or runtimes with slow warm-up |
| **Canary** | Yes | Small (canary replicas) | Fast (set canary weight to 0) | Limited to the canary share while it is being evaluated | High (weighted routing + metric analysis) | High-traffic services where a regression is expensive and there is enough traffic to measure |
| **Shadow (Mirroring)** | Yes (users never see responses) | Up to 100% of mirrored share, plus isolated dependencies | Not applicable (no user exposure) | None for users if side effects are isolated | High | Validating performance or correctness of a rewrite, new engine or migration against real traffic before any exposure |
| **Feature-Flag Release** | Yes | None | Fastest (flag off, no deploy) | Chosen cohort (internal, percentage, tenant) | Medium (flag service, flag hygiene) | Behavior changes inside a version; per-tenant or per-cohort release; operational kill switches |

### 2.1 Choosing a strategy

```
Can versions N and N+1 run side by side (schema, messages, caches)?
├─ No  → fix that first (section 5). Until then: Recreate in a maintenance window.
└─ Yes
   ├─ Is the change a behavior switch that can sit behind a flag?
   │    └─ Yes → ship dark with rolling update, release by flag (section 7).
   ├─ Is there enough traffic to detect a regression at a small share
   │  within the bake time (section 4.2)?
   │    ├─ Yes → Canary with automated analysis.
   │    └─ No  → Blue/Green with pre-promotion smoke/synthetic tests,
   │             or rolling update with a manual hold after the first pods.
   ├─ Is the risk "does the new implementation behave the same / hold the load"?
   │    └─ Yes → Shadow first, then canary.
   └─ Low-risk internal service → Rolling update.
```

Strategies combine: a typical high-stakes change is deployed by canary with the new behavior flagged off, then released by flag to internal users, then by percentage.

---

## 3. Kubernetes Native Rolling Update Configuration

To achieve zero-downtime rolling updates in Kubernetes, configure `maxSurge`, `maxUnavailable`, readiness gating, and a termination sequence that outlasts load-balancer deregistration:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: api-gateway
spec:
  replicas: 10
  minReadySeconds: 10            # a pod must stay ready this long before it counts as available
  progressDeadlineSeconds: 600   # mark the rollout failed if it stalls for 10 minutes
  revisionHistoryLimit: 5
  selector:
    matchLabels:
      app: api-gateway
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxSurge: 25%        # Create up to 3 extra pods before killing old ones
      maxUnavailable: 0    # Never permit fewer than 10 available pods during rollout
  template:
    metadata:
      labels:
        app: api-gateway
    spec:
      terminationGracePeriodSeconds: 45   # must exceed preStop delay + application drain time
      containers:
      - name: api
        image: registry.internal/api:v2.4.0
        ports:
        - containerPort: 8080
        lifecycle:
          preStop:
            exec:
              # Keep serving for 15s while endpoints/load balancers stop sending new requests
              command: ["/bin/sh", "-c", "sleep 15"]
        startupProbe:
          httpGet:
            path: /healthz
            port: 8080
          periodSeconds: 2
          failureThreshold: 30    # up to 60s to start before liveness takes over
        readinessProbe:
          httpGet:
            path: /readyz
            port: 8080
          periodSeconds: 3
          failureThreshold: 2
        livenessProbe:
          httpGet:
            path: /healthz
            port: 8080
          periodSeconds: 10
          failureThreshold: 3
---
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: api-gateway
spec:
  maxUnavailable: 1
  selector:
    matchLabels:
      app: api-gateway
```

Why each setting exists:
- **`preStop` delay**: when a pod is deleted, `SIGTERM` delivery and removal from Service endpoints happen in parallel, and ingress controllers/cloud load balancers lag further behind. Without a delay, the pod stops accepting connections while it is still being sent traffic. The delay should cover the observed deregistration lag of your load balancer; 10–15 seconds is a common starting point, cloud load balancers with their own deregistration delay may need more. Images without a shell cannot run `sleep`; use the native `sleep` preStop action where the cluster version supports it, or implement the delay in the application's `SIGTERM` handler.
- **`terminationGracePeriodSeconds`** is the total budget: preStop time plus the application's drain timeout (R-147) must fit inside it, or the kubelet sends `SIGKILL` mid-request.
- **Readiness versus liveness** (R-145): readiness (`/readyz`) may check dependencies and gates traffic; liveness (`/healthz`) checks only the process and triggers restarts. Pointing both at the same dependency-checking endpoint converts a database blip into a restart storm.
- **`minReadySeconds`** slows the rollout enough that a pod which crashes shortly after becoming ready halts the rollout instead of being counted as available.
- **`maxUnavailable: 0`** preserves capacity but requires spare cluster capacity for the surge pods; if the cluster cannot schedule them the rollout stalls (and `progressDeadlineSeconds` reports it).
- **PodDisruptionBudget** protects capacity during node drains, which often coincide with deployments.

A native rolling update has no metric gate: it proceeds as long as pods become ready. It does not roll back on its own; `kubectl rollout undo` or a pipeline step that watches `kubectl rollout status` and post-deploy SLO signals must do that (R-158).

---

## 4. Canary Progressive Delivery with Argo Rollouts

The rollout below shifts traffic in steps, runs a background analysis for the whole rollout, and aborts (returning all traffic to stable) when the analysis fails.

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Rollout
metadata:
  name: billing-service
spec:
  replicas: 20
  workloadRef:               # reuse the existing Deployment's pod template
    apiVersion: apps/v1
    kind: Deployment
    name: billing-service
  strategy:
    canary:
      canaryService: billing-canary
      stableService: billing-stable
      trafficRouting:
        nginx:
          stableIngress: billing-ingress
      # Background analysis runs continuously from step 1 until promotion
      analysis:
        templates:
        - templateName: canary-health
        startingStep: 1
        args:
        - name: service-name
          value: billing
      # Automated traffic routing steps
      steps:
      - setWeight: 5
      - pause: { duration: 10m } # Bake for 10 minutes
      - setWeight: 25
      - pause: { duration: 30m }
      - setWeight: 50
      - pause: { duration: 15m }
      - setWeight: 100
---
apiVersion: argoproj.io/v1alpha1
kind: AnalysisTemplate
metadata:
  name: canary-health
spec:
  args:
  - name: service-name
  metrics:
  - name: success-rate
    interval: 60s
    initialDelay: 2m
    # Pass only with data: an empty or NaN result is inconclusive, not healthy
    successCondition: len(result) > 0 && !isNaN(result[0]) && result[0] >= 0.999
    failureLimit: 2
    inconclusiveLimit: 3
    provider:
      prometheus:
        address: http://prometheus.monitoring:9090
        query: |
          sum(rate(http_requests_total{service="{{args.service-name}}",track="canary",status!~"5.."}[2m]))
          /
          sum(rate(http_requests_total{service="{{args.service-name}}",track="canary"}[2m]))
  - name: latency-p99-vs-stable
    interval: 60s
    initialDelay: 2m
    # Canary p99 may be at most 20% worse than stable p99 measured over the same window
    successCondition: len(result) > 0 && !isNaN(result[0]) && result[0] <= 1.2
    failureLimit: 2
    provider:
      prometheus:
        address: http://prometheus.monitoring:9090
        query: |
          histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{service="{{args.service-name}}",track="canary"}[5m])))
          /
          histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{service="{{args.service-name}}",track="stable"}[5m])))
```

Requirements this manifest implies: metrics must carry a label distinguishing canary from stable pods (`track` here); a traffic router (ingress controller, service mesh, or Gateway API) must support weights — without one, the controller approximates weights by replica ratio, which is coarse at low replica counts; and the thresholds (`0.999`, `1.2`) must be derived from the service's SLO (R-243), not copied.

### 4.1 Blue/Green with pre-promotion analysis

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Rollout
metadata:
  name: checkout-service
spec:
  replicas: 12
  workloadRef:
    apiVersion: apps/v1
    kind: Deployment
    name: checkout-service
  strategy:
    blueGreen:
      activeService: checkout-active     # receives production traffic
      previewService: checkout-preview   # reaches the new version only
      autoPromotionEnabled: false        # promotion requires analysis success plus a human or pipeline step
      prePromotionAnalysis:
        templates:
        - templateName: smoke-tests
      scaleDownDelaySeconds: 600         # keep the old fleet 10 minutes for instant rollback
```

Blue/green hazards: the new fleet receives 100% of traffic at once, so caches, connection pools and JIT must be warm before the switch (drive synthetic load through the preview service); both fleets hold database connections simultaneously, so the pool budget must allow double the usual connections during cutover; long-lived connections (WebSockets, gRPC streams) stay on the old fleet until they are closed.

### 4.2 Automated canary analysis: what to measure and when it is meaningful

| Signal | Compare | Typical abort condition (derive from SLO) |
| :--- | :--- | :--- |
| Error ratio (5xx, failed RPCs, unhandled exceptions) | Canary vs stable over the same window, plus an absolute floor | Canary error ratio exceeds stable by more than an agreed margin, or breaches the SLO threshold |
| Latency (p95/p99) | Canary / stable ratio | Ratio above the agreed tolerance for consecutive intervals |
| Saturation (CPU, memory growth, restarts, OOM kills) | Canary pods vs stable pods | Any crash loop or OOM kill; sustained memory growth slope |
| Business/functional metric (orders completed, logins succeeded) | Canary vs stable per-request rate | Statistically clear drop; these catch "200 OK but wrong" |
| Dependency impact (DB connections, queue lag, downstream error ratio) | Before vs during | New saturation in a shared dependency |

Rules that keep the analysis honest:
- **Compare against a concurrent baseline**, not only a fixed threshold. A fixed threshold fails canaries during unrelated incidents and passes canaries that are much worse than stable but still under the threshold.
- **Check that the sample size can show the effect.** At 5% of 20 requests/second a 10-minute step sees about 600 requests; an error-ratio threshold of 0.1% corresponds to less than one expected error, so the step cannot distinguish healthy from broken. Either raise the weight, lengthen the step, add synthetic traffic, or accept that the early steps only catch gross failures (crashes, widespread 5xx).
- **No data is not success.** A query returning nothing (wrong label, no traffic) must be inconclusive or failing, never passing.
- **Bake long enough to cover periodic behavior**: cron-driven jobs, cache expiry cycles, connection recycling, and memory growth that only shows after tens of minutes.
- **Exclude client errors** you do not control (4xx) from the failure signal unless the release could plausibly cause them (then watch 4xx separately — a broken validation rule appears as a 400 spike).
- **Abort is automatic; promotion past the last step may be automatic.** A human approving every step under time pressure adds delay, not safety.

Rollback criteria should be written before the release, in the form "if X exceeds Y for Z minutes, abort" — tied to the SLO burn rate for the service — so that the decision during the rollout is mechanical.

---

## 5. Backward-Compatible Database Migrations (Expand/Contract)

Application deployments cannot roll out — or roll back — safely if database schema changes break a version that is still running.

```
   Phase 1: EXPAND
   • Add new nullable column or view (both old & new pods work)
   • Deploy code that writes to both old and new columns
               │
               ▼
   Phase 2: BACKFILL
   • Asynchronously migrate legacy data to new column
               │
               ▼
   Phase 3: CONTRACT
   • Deploy code that reads & writes exclusively from new column
   • Drop deprecated old column in subsequent migration
```

### 5.1 Compatibility contract

At every moment, the schema must work with **both** the currently deployed application version (N) and the one being rolled out (N+1), and — because rollback must stay possible — with N again after N+1 has written data.

| Change | Safe in one release? | Sequence across releases |
| :--- | :--- | :--- |
| Add nullable column / new table / new index (built concurrently) | Yes (expand) | Migration first, then code that uses it |
| Add `NOT NULL` column | No | Add nullable (or with a default that does not rewrite the table) → write from code → backfill → add constraint (validated without long locks) |
| Rename column or table | No | Add new → dual-write → backfill → switch reads → stop writing old → drop old |
| Change column type | No | Same as rename, with a new column of the new type |
| Drop column / table | No | Remove all reads and writes in release N → confirm no version in production (or in rollback range) references it → drop in release N+1 or later |
| Tighten a constraint / shrink an enum | No | Stop producing the now-invalid values → clean data → add constraint |

Worked example — renaming `users.fullname` to `users.display_name`:

| Release | Migration | Application behavior | Rollback to previous release safe? |
| :--- | :--- | :--- | :--- |
| R1 | Add nullable `display_name` | Reads `fullname`; writes both | Yes (old code ignores new column) |
| R2 | Backfill `display_name` in batches | Reads `display_name` with fallback to `fullname`; writes both | Yes (both columns current) |
| R3 | None | Reads and writes `display_name` only | Yes to R2; `fullname` is now stale for R1 |
| R4 | Drop `fullname` | No reference to `fullname` | Only to R3 (it never touches `fullname`) |

Operational rules:
- **Run migrations as a separate, single-executor pipeline step before the rollout**, not on application startup. Startup migrations race across replicas, tie pod readiness to migration duration, and make a canary pod change the schema for the whole fleet.
- **Schema rollback is not the rollback plan.** Down-migrations that drop columns destroy data written since the deploy. Design so that the application can be rolled back while the expanded schema stays.
- **Contract only after the rollback window closes.** Leave at least one full release (or a fixed soak period) between "no code uses it" and "drop it".
- **Lock behavior matters as much as compatibility** (R-109): a compatible `ALTER TABLE` that waits behind a long transaction blocks every query on the table. Use lock timeouts and concurrent index builds.

Mechanics (lock levels, batched backfills, tooling) are in [schema-migrations.md](../sections/database/schema-migrations.md).

### 5.2 The same contract applies beyond SQL

| Shared state | Mixed-version hazard | Rule |
| :--- | :--- | :--- |
| Message/event payloads | N+1 publishes a field or enum value N's consumer rejects; in-flight messages produced by N are consumed by N+1 after deploy (and vice versa on rollback) | Consumers tolerate unknown fields; add fields as optional; deploy consumers before producers for new message types |
| Caches | N+1 writes an entry N cannot deserialize | Version the cache key (`v2:user:42`) when the value shape changes |
| Public/internal APIs | Old clients (mobile apps, other services) call N+1 | Additive changes only within a version; removal follows a deprecation period |
| Background jobs | Jobs enqueued by N executed by N+1 with changed arguments | Keep old job signatures until the queue has drained past the rollback window |
| Sessions/tokens | N+1 changes claims or serialization | Accept both formats for at least one token lifetime |

---

## 6. Shadow Traffic (Mirroring)

Mirroring sends a copy of live requests to the new version and discards its responses. It answers "does it hold the load and produce the same results?" with zero user exposure.

```yaml
apiVersion: networking.istio.io/v1
kind: VirtualService
metadata:
  name: search
spec:
  hosts:
  - search.internal
  http:
  - route:
    - destination:
        host: search-stable
      weight: 100
    mirror:
      host: search-candidate
    mirrorPercentage:
      value: 10.0
```

Hazards:
- **Side effects are real.** Mirrored writes, emails, payments, and third-party calls execute twice unless the candidate runs against isolated dependencies or with side effects stubbed. Mirror read-only endpoints first; for write paths, give the candidate its own datastore copy.
- **Shared dependencies see extra load**: a 100% mirror doubles traffic to any database or downstream service both versions share.
- **Correctness needs a diff**, not just dashboards: log or sample response pairs (stable vs candidate) and compare them offline, excluding non-deterministic fields.
- **Mirrored traffic is production data**; the candidate environment needs the same data-protection controls as production.

---

## 7. Feature-Flag Release

A flag moves the release decision from deploy time to run time. The deployment strategy still matters (the code with the flag off must be safe to roll out), but exposure is controlled per user, tenant or percentage, and reverting is a configuration change.

```ts
import { createHash } from 'node:crypto';

export interface FlagRule {
  readonly enabled: boolean;            // global kill switch
  readonly allowTenants: readonly string[];
  readonly rolloutPercent: number;      // 0..100
}

/** Deterministic bucketing: the same subject always lands in the same bucket for a given flag. */
export function isEnabled(flagKey: string, rule: FlagRule, tenantId: string, subjectId: string): boolean {
  if (!rule.enabled) return false;
  if (rule.allowTenants.includes(tenantId)) return true;
  const digest = createHash('sha256').update(`${flagKey}:${subjectId}`).digest();
  const bucket = digest.readUInt32BE(0) % 100;
  return bucket < rule.rolloutPercent;
}
```

| Flag type | Lifetime | Owner | Removal rule |
| :--- | :--- | :--- | :--- |
| Release flag (hide unfinished or risky change) | Days to weeks | Feature team | Delete flag and dead branch once at 100% and past the rollback window |
| Ops flag / kill switch (shed load, disable expensive feature) | Long-lived | Service owner / on-call | Keep; test it periodically |
| Experiment flag (A/B) | Until the experiment concludes | Product/analytics | Delete with the losing variant |
| Permission/entitlement flag (plan features) | Permanent | Product | Belongs in entitlement configuration, not the release-flag system |

Rules: bucket on a stable identifier and include the flag key in the hash so cohorts differ between flags; evaluate once per request and pass the decision down, so a request never sees both branches; define the behavior when the flag service is unreachable (cached last-known value, then a safe default per flag); test both branches in CI while the flag exists; a flag does not make a destructive data change reversible — schema and data migrations still follow section 5. Every release flag needs an owner and a removal date, because each one doubles a code path that must keep working.

---

## 8. GitOps Delivery

In a GitOps model the desired state of each environment is a Git repository, and an in-cluster controller continuously reconciles the cluster toward it. The CI pipeline's last step is a commit (or pull request) that changes an image digest, not a `kubectl apply`.

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: billing-production
  namespace: argocd
spec:
  project: payments
  source:
    repoURL: https://git.internal.example/platform/deploy-config.git
    targetRevision: main
    path: apps/billing/overlays/production
  destination:
    server: https://kubernetes.default.svc
    namespace: billing
  syncPolicy:
    automated:
      prune: true      # delete resources removed from Git
      selfHeal: true   # revert manual drift
    syncOptions:
    - CreateNamespace=false
```

| Aspect | Push-based CD (pipeline applies) | Pull-based GitOps (controller reconciles) |
| :--- | :--- | :--- |
| Cluster credentials | Held by CI (mitigate with OIDC and narrow roles) | Stay inside the cluster; CI needs only Git write access |
| Audit trail / rollback | Pipeline logs; rollback is a re-run | Git history; rollback is `git revert` of the promotion commit |
| Drift | Undetected until next deploy | Detected continuously and optionally auto-corrected |
| Ordering and gates | Easy to script in the pipeline | Needs sync waves/hooks or a progressive-delivery controller |
| Good fit | Few services, serverless/PaaS targets | Many services or clusters on Kubernetes |

Practices: keep environment configuration in a repository (or directory) separate from application source so that a config change does not rebuild images; promote by pull request that changes one digest per environment; pin digests, not tags; never store plaintext secrets in the config repository (use an external-secrets or sealed-secrets mechanism); and remember that `git revert` rolls back manifests only — data and schema follow section 5. GitOps and progressive delivery compose: the controller applies the new Rollout spec, and the rollout controller performs the canary. Infrastructure outside the cluster follows the same reviewed-change model in [terraform-iac.md](../sections/devops-infrastructure/terraform-iac.md).

---

## 9. Rollback vs Roll-Forward

| Situation | Prefer | Reason |
| :--- | :--- | :--- |
| Regression detected during canary/bake, previous version still deployed | **Rollback** (abort) | Fastest return to a known-good state; diagnose afterwards |
| Regression after full rollout, change was code-only and compatible | **Rollback** to previous artifact | Known-good artifact exists; no new code under pressure |
| Fault is behind a feature flag | **Flag off** | No deploy needed |
| New version has written data the old version cannot read, or a contract step already ran | **Roll forward** with a fix | Rolling back would crash or corrupt; this is why contract steps wait |
| Bad configuration or infrastructure change, not code | **Revert that change** | Redeploying application code does not help |
| Fix is a one-line, well-understood change and rollback is slow or risky | Roll forward, through the normal pipeline | Only when the pipeline is fast enough and the fix is certain; otherwise roll back first |

Mitigate first, diagnose second: restore service with the fastest safe lever (abort, flag, rollback), then investigate. To keep rollback real: retain the previous N artifacts and manifests, rehearse rollback as part of regular releases (for example, roll back in staging on every release train), and record for every release whether it is "rollback-safe" or "roll-forward-only" and why.

---

## 10. Serverless, Edge and Mobile Variants

### 10.1 Serverless functions

Function platforms version code immutably and shift traffic between versions with weighted aliases or revisions, which gives canary and blue/green behavior without a cluster.

```yaml
# AWS SAM: weighted alias shift with alarm-based automatic rollback
AWSTemplateFormatVersion: "2010-09-09"
Transform: AWS::Serverless-2016-10-31
Resources:
  ApiFunction:
    Type: AWS::Serverless::Function
    Properties:
      CodeUri: dist/
      Handler: handler.main
      Runtime: nodejs22.x
      AutoPublishAlias: live
      DeploymentPreference:
        Type: Canary10Percent5Minutes
        Alarms:
        - Ref: ApiErrorsAlarm
  ApiErrorsAlarm:
    Type: AWS::CloudWatch::Alarm
    Properties:
      Namespace: AWS/Lambda
      MetricName: Errors
      Dimensions:
      - Name: FunctionName
        Value:
          Ref: ApiFunction
      Statistic: Sum
      Period: 60
      EvaluationPeriods: 2
      Threshold: 5
      ComparisonOperator: GreaterThanOrEqualToThreshold
      TreatMissingData: notBreaching
```

```bash
# Cloud Run: deploy a revision with no traffic, then shift 10%
SERVICE_NAME="api"
IMAGE_REF="REGION-docker.pkg.dev/PROJECT_ID/apps/api@sha256:REPLACE_WITH_DIGEST"
gcloud run deploy "$SERVICE_NAME" --image "$IMAGE_REF" --no-traffic --tag candidate
gcloud run services update-traffic "$SERVICE_NAME" --to-tags candidate=10
```

Serverless specifics: the alarm threshold above is illustrative and should come from normal error volume; alarm on the alias/version being shifted, not only the function total, so that stable-version noise does not mask or trigger the rollback; cold starts make the first minutes of a new version slower, so do not gate on latency without a warm-up allowance; event-source consumers (queues, streams) are not "traffic" in the HTTP sense — a new version starts consuming the whole stream unless the platform supports weighted aliases for that event source, so protect those with flags and idempotent handlers.

### 10.2 Edge functions, CDN and static front ends

- **Version skew is the dominant failure**: a browser holding HTML from version N requests a JavaScript chunk that version N+1 no longer serves. Use content-hashed, immutable asset filenames; keep assets of the previous releases available for at least the HTML cache lifetime plus typical session length; cache HTML briefly and assets long.
- **Rollout is global and fast**: propagation happens across all edge locations within seconds to minutes, so a bad edge deploy has a global blast radius. Use the platform's gradual/percentage deployment feature where available, and keep one-command rollback to the previous deployment.
- **Purge is not instant or atomic** on every CDN; a deploy that depends on purging to be correct will be briefly incorrect. Prefer new URLs over purging.
- **API compatibility**: the edge tier and origin deploy independently, so the section 5.2 rules apply between them.

### 10.3 Mobile and desktop clients

A shipped binary cannot be rolled back; users update on their own schedule, and store review adds delay to fixes.

| Control | Purpose |
| :--- | :--- |
| Staged/phased store rollout (percentage of users over days) | Limits exposure to a bad build; a rollout can be halted, but users who already updated keep the build |
| Server-side feature flags / remote config | The real kill switch: disable a faulty feature without a new binary |
| Backward-compatible APIs for all supported app versions | Old clients keep working for months; breaking API changes require a new versioned endpoint and a deprecation timeline driven by client-version telemetry |
| Minimum-supported-version check (forced upgrade prompt) | Last resort to retire versions with security or data-integrity bugs; must itself ship early, before it is needed |
| Crash-free rate and client error telemetry per app version | The canary signal for clients; gate widening the staged rollout on it |
| Over-the-air updates for interpreted layers (where store policies permit) | Faster fixes for JavaScript/asset bundles; native code still needs a store release |

---

## 11. Release Checklists

**Before**
- [ ] Change is classified: rollback-safe or roll-forward-only, with the reason recorded.
- [ ] Migrations are expand-only for this release and have been run against a production-sized copy to measure lock time and duration.
- [ ] Abort criteria are written down (metric, threshold, duration) and wired into automated analysis or alerts.
- [ ] Dashboards distinguish new from old version (version label on metrics, logs and traces).
- [ ] Feature flags for new behavior default to off in production; kill switch verified in staging.
- [ ] Previous artifact digest and the exact rollback command are recorded in the release notes.
- [ ] Dependencies' owners know about changes to shared contracts (API, events, schema).
- [ ] Capacity check: surge pods or the second fleet fit in cluster and database connection budgets.

**During**
- [ ] Migration step completed before any new-version pod receives traffic.
- [ ] First exposure step (canary share, first pods, internal cohort) observed for the planned bake time.
- [ ] No manual promotion while any abort criterion is firing or inconclusive.

**After**
- [ ] Post-deploy smoke tests and synthetic checks pass against production.
- [ ] SLO burn rate is normal for the soak period; error tracking shows no new issue class for the release.
- [ ] Old fleet/revision scaled down only after the rollback window.
- [ ] Follow-ups scheduled: flag removal, contract migration, deprecated-path cleanup.

---

## 12. Security & Performance Considerations

| Area | Focus | Standard Guideline |
| :--- | :--- | :--- |
| **Zero-Downtime Drainage** | Traffic Loss Prevention | Configure a `preStop` delay sized to load-balancer deregistration lag, within `terminationGracePeriodSeconds` |
| **Automated Metric Rollback** | Outage Containment | Abort the rollout automatically when canary signals breach SLO-derived thresholds or diverge from the stable baseline |
| **RBAC Deployment Gate** | Unauthorized Deployments | Restrict production deployment to protected branches/tags and approved environments; verify artifact signature/provenance before admission |
| **Least-Privilege Deployers** | Credential Blast Radius | Pipeline or GitOps controller identities are scoped to their namespaces; humans do not hold standing production write access |
| **Capacity During Cutover** | Overload | Budget surge pods, doubled connection pools (blue/green), and mirrored load (shadow) before the release |
| **Warm-Up** | Latency Spikes | Gate readiness on warmed caches/pools/JIT; ramp traffic rather than switching cold instances to full load |
| **Preview/Canary Exposure** | Data Leakage | Preview services and candidate environments carry production data controls and are not publicly routable unless intended |

---

## 13. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Dropping Capacity During Rollout** | Setting `maxUnavailable: 25%` on small fleet | Remaining pods are overloaded, causing cascading HTTP 503 errors | Configure `maxUnavailable: 0` and `maxSurge: 25%` |
| **Breaking DB Migrations** | Renaming database column in same release | Old pods fail on every query touching the column while the rollout is in progress, and rollback is impossible | Always use the multi-phase Expand/Contract migration pattern |
| **Missing Readiness Probes** | Pod declared ready before warming cache/connections | User traffic routed to cold pod, causing timeout spikes | Configure a real `readinessProbe` plus `startupProbe` for slow starts |
| **Migrations on App Startup** | Convenience | Replicas race; a canary pod migrates the schema for everyone; slow migration blocks readiness | Separate single-run migration step before rollout |
| **Canary Without Traffic or Labels** | Analysis query matches no series | "No data" passes; broken build promoted | Treat empty/NaN results as inconclusive or failed; label metrics by version |
| **Fixed-Threshold-Only Analysis** | No baseline comparison | Canary fails during unrelated incidents, or passes while clearly worse than stable | Compare canary to concurrent stable baseline |
| **Blue/Green With Immediate Scale-Down** | Saving cost | No fast rollback target when a regression appears minutes later | Keep the old fleet for a defined rollback window |
| **Shadowing Write Paths Against Shared State** | Mirror configured without isolating side effects | Duplicate orders, emails, charges | Mirror reads first; isolate datastores and stub outbound effects |
| **Permanent Release Flags** | No owner or removal date | Combinatorial untested paths; stale flag flipped by accident | Flag registry with owner and expiry; remove at 100% |
| **Rollback Never Rehearsed** | Assumed to work | First rollback attempt happens during an incident and fails | Exercise rollback in staging every release |
| **Deploying by Mutable Tag** | `image: api:latest` or re-pushed tags | Rollback "to the previous tag" pulls different bits; nodes run mixed images | Deploy by digest |
| **Same Endpoint for Liveness and Readiness** | One health handler that checks dependencies | Dependency blip restarts the whole fleet | Liveness local-only, readiness dependency-aware |

---

## 14. Verification Checklist & Production Audit

- [ ] Deployments configure `maxUnavailable: 0` (or a justified value) to prevent a drop in capacity during rollout.
- [ ] Container pods define a `preStop` delay (10–15s as a starting point, tuned to the load balancer) and a `terminationGracePeriodSeconds` that covers delay plus drain.
- [ ] Readiness, liveness and startup probes are distinct and liveness does not call dependencies.
- [ ] Canary deployments abort automatically based on error-ratio and latency signals compared against the stable version.
- [ ] Analysis treats missing data as inconclusive, and step durations are long enough for the traffic volume to be meaningful.
- [ ] Database migrations strictly follow the Expand/Contract multi-phase methodology and run as a separate step before rollout.
- [ ] Message, cache, job and API formats are compatible across versions N and N+1 in both directions.
- [ ] Automated smoke tests execute against newly deployed preview pods before opening customer traffic.
- [ ] Every release records its rollback target (digest) and whether it is rollback-safe.
- [ ] Rollback has been exercised recently in a non-production environment.
- [ ] Release flags have owners and removal dates; kill switches are tested.
- [ ] Production deploys use immutable digests and pass signature/provenance verification.

<!-- devskill:eof path=pipelines/deployment-strategies.md read-check=0efdc2 -->
