# 📈 Performance, Load Testing & Capacity Engineering (`performance-load-testing.md`)

> **Capability Focus**: Load / stress / soak / spike test design, open vs closed workload models, coordinated omission, percentile latency, k6 scripting with thresholds, capacity-planning arithmetic, CPU/heap profiling and flame graphs, benchmark hygiene, CI performance budgets, database query regression detection  
> **Version Policy**: Evergreen standard — k6 options, profiler flags and PostgreSQL view columns are illustrative of current stable tooling; verify against the versions you run (`R-281`, `R-282`).  
> **Classification**: Testing & Quality Assurance — Non-Functional Verification  
> **Applicability**: Backend, Platform and SRE engineers; any agent making or reviewing a performance claim  
> **Governing Rules**: **R-044**, **R-104**, **R-105**, **R-107**, **R-111**, **R-132**, **R-146**, **R-150**, **R-212**  
> **Prerequisites**: Golden-signal metrics and tracing in place ([`../devops-infrastructure/observability-telemetry.md`](../devops-infrastructure/observability-telemetry.md)); connection pooling basics ([`../database/connection-pooling.md`](../database/connection-pooling.md))  

---

## 1. Title, Metadata & Scope

Functional tests answer "is it correct for one request?". This document covers the questions they cannot answer: how the system behaves under concurrency, where it saturates, how latency is distributed, whether it degrades over hours, and whether a change made it slower.

In scope: choosing a test type, modelling the workload, generating load without measurement artefacts, reading latency distributions, a k6 reference script, sizing arithmetic, a profiling workflow, micro-benchmark discipline, CI budgets, and catching database query regressions. Out of scope: front-end Core Web Vitals measurement and suite-level test strategy ([`test-pyramid.md`](test-pyramid.md)).

Recurring failures this standard addresses:

1. **Reporting averages.** A mean hides the slow tail that users and upstream timeouts actually experience.
2. **Closed-loop load generators** that slow down when the system slows down, silently omitting the worst samples (coordinated omission).
3. **Unrepresentative workloads**: one endpoint, one user, an empty database, a warm cache, no think time.
4. **Optimising without a profile**, changing code that is not the limiter.
5. **Benchmarks that measure noise**: one run, a laptop on battery, dead-code-eliminated loops.
6. **No regression detection**, so an N+1 query or a lost index is found by customers.
7. **Load tests that become incidents** because they hit production dependencies or third parties without controls.

---

## 2. Core Philosophy & Golden Rules

> **"State the question and the pass criteria before generating load; model arrivals the way real users arrive; read the distribution, not the mean; find the limiter before changing code."**

1. **Every test has a hypothesis and thresholds written in advance.** "At 300 requests/s with the production data volume, p99 of `GET /search` stays under 800 ms and errors under 1%." A test without pass criteria produces a chart, not a result.
2. **Model arrivals as open unless users truly wait in line.** Internet traffic does not slow down because your server did. Use arrival-rate (open) executors for services exposed to independent clients (Section 3.3).
3. **Report percentiles with the sample count and the window**, at minimum p50, p95, p99 and max, plus error rate and achieved throughput. Never average percentiles across instances or intervals; merge histograms instead.
4. **Count errors and dropped work.** A fast error is not a fast response. Latency statistics are computed over successful requests *and* the failure rate is reported beside them.
5. **Name the limiter.** For every saturation point, identify what ran out: CPU, memory/GC, connection pool, lock, disk, downstream dependency, or the load generator itself (**R-212**).
6. **Test on production-shaped data and configuration.** Same pool sizes, timeouts, replicas-per-instance resource limits, indexes, and table cardinalities within an order of magnitude. A query that is instant on 1,000 rows tells nothing about 100 million.
7. **Change one thing, re-measure, keep a ledger.** Performance work is an experiment loop; unrecorded attempts get repeated.
8. **Budgets are ratchets.** Once a latency, allocation, query-count or bundle budget is met, CI keeps it from regressing.

---

## 3. Architecture & Workload Modelling

### 3.1 Test Topology

```
 ┌────────────────────┐   open-model arrivals    ┌──────────────────────────────┐
 │ Load generator(s)  │ ───────────────────────► │ System under test (SUT)      │
 │ k6 / Gatling /     │   scripted journeys,     │ same config, limits, data    │
 │ Locust / vegeta    │   weighted mix           │ volume as production         │
 │ separate hosts,    │ ◄─────────────────────── │                              │
 │ same region        │   responses + timings    │  ┌────────┐   ┌───────────┐  │
 └─────────┬──────────┘                          │  │ App    │──►│ DB/cache  │  │
           │ client-side metrics                 │  └───┬────┘   └───────────┘  │
           ▼                                     │      ▼                       │
 ┌────────────────────┐   server-side metrics    │  third parties: STUBBED      │
 │ Metrics / traces / │ ◄─────────────────────── │  with realistic latency      │
 │ profiles dashboard │   CPU, mem, GC, pools,   └──────────────────────────────┘
 └────────────────────┘   queue depth, DB stats
```

Three requirements follow from the diagram. The generator must not be the bottleneck: watch its CPU and its dropped-iteration counter, and scale it out before trusting any result. Client-side and server-side latency must both be recorded: a large gap between them means time is spent in queues, connection setup, or the network. Third-party dependencies are replaced with stubs that inject representative latency and error rates, both to protect the vendor and because their sandbox limits would otherwise be the thing you measure.

### 3.2 Test Types and When to Use Each

| Type | Load shape | Question answered | Typical duration (starting point) | Run when |
| :--- | :--- | :--- | :--- | :--- |
| **Smoke** | Minimal (1–5 VUs or a few req/s) | Does the script work and the system respond correctly under trivial load? | 1–2 min | Every script change; before any larger test |
| **Load (average/peak)** | Ramp to expected peak, hold | Does the system meet its SLOs at expected traffic? | Hold 15–30 min so caches, pools and autoscalers settle | Before releases that touch hot paths; on a schedule |
| **Stress** | Ramp beyond peak (e.g. 150–200%) and hold | How does it degrade past capacity: gracefully (shed load, stable latency for admitted work) or by collapse? Does it recover when load drops? | 20–40 min | Before high-traffic events; after architecture changes |
| **Breakpoint** | Slow continuous ramp until failure | Where is the knee, and what resource is the limiter? | Until thresholds abort | Capacity planning; after scaling changes |
| **Spike** | Near-instant jump to a multiple of normal, then drop | Do autoscaling, queues, connection pools and cold caches survive a sudden burst? | 5–10 min including recovery | Flash-sale, push-notification, retry-storm scenarios |
| **Soak (endurance)** | Moderate steady load (around typical, not peak) | Leaks and slow degradation: memory, file descriptors, connections, disk, table/index bloat, log volume | Hours; long enough to cover periodic jobs (often 4–24 h) | Before major releases; after runtime or dependency upgrades |

Decision guide:

```
What do you need to know?
├── "Will we meet the SLO at expected traffic?"         ─► Load test
├── "How many requests/s can one instance take?"        ─► Breakpoint test, then capacity arithmetic (4.2)
├── "What happens when we exceed capacity?"             ─► Stress test (watch recovery)
├── "Can we survive a sudden burst?"                    ─► Spike test
├── "Does anything leak or degrade over time?"          ─► Soak test
├── "Did this PR make a function slower?"               ─► Micro-benchmark with statistics (4.4)
└── "Did this PR add queries or a slow plan?"           ─► Query-count and plan checks (4.6)
```

### 3.3 Open vs Closed Workload Models

| | **Closed model** | **Open model** |
| :--- | :--- | :--- |
| Definition | A fixed number of virtual users; each sends a request, waits for the response, thinks, repeats | New requests arrive at a specified rate, independent of how fast responses return |
| Throughput | Emerges from response time: $X = N / (R + Z)$ for $N$ users, response time $R$, think time $Z$ | Is the input: you set arrivals per second |
| When the SUT slows down | Load automatically drops (users are stuck waiting) — the generator is "polite" | Load keeps arriving; in-flight requests pile up, as in production |
| Matches | Systems with a bounded client population that truly waits: internal batch workers, a connection-pooled upstream, a call-centre application | Public APIs and websites, webhooks, event ingestion, anything with many independent clients |
| k6 executors | `constant-vus`, `ramping-vus` | `constant-arrival-rate`, `ramping-arrival-rate` |

Default to the open model for internet-facing services. A closed-model test of an open system understates overload behaviour because it removes the pressure exactly when the system struggles. Use the closed-model formula to convert product numbers into a rate: 5,000 concurrent users with 30 s think time and 0.2 s response time generate $5000 / 30.2 \approx 166$ requests/s.

### 3.4 Coordinated Omission

Mechanism: a generator that waits for each response before sending the next request on that connection coordinates with the system's stalls. During a stall it sends nothing, so the requests that *would have* arrived and waited are never issued and never measured.

Worked example. Intended load: one request every 10 ms on a connection (100 req/s). The server freezes for 1 second, then resumes at 1 ms per request.

| | Samples recorded for the stall | What the percentiles show |
| :--- | :--- | :--- |
| Closed-loop generator, latency = response − actual send | 1 sample of ~1000 ms, then fast ones | One outlier among thousands; p99 looks healthy |
| Open-loop schedule, latency = response − *intended* send | ~100 samples: ~1000 ms, ~990 ms, … ~10 ms | The stall occupies its true share of the distribution |

Controls:

- Use an arrival-rate executor (k6), an open injection profile (Gatling), or a constant-rate tool (wrk2, vegeta), and confirm the tool measures from the scheduled start.
- Provision enough virtual users/connections that the generator can keep its schedule; in k6, treat a non-zero `dropped_iterations` count as an invalid run.
- Compare achieved request rate with intended rate. If achieved is lower, the latency numbers are optimistic.

### 3.5 Percentiles and Why Averages Mislead

- **Latency distributions are skewed and often multi-modal** (cache hit vs miss, fast path vs lock wait). Example: 98 requests at 20 ms and 2 at 2,000 ms have a mean of 59.6 ms. No request took anything near 59.6 ms, the median is 20 ms, and the p99 is 2,000 ms. The mean describes nobody's experience.
- **Tails compound under fan-out.** If a page issues 30 backend calls and each has a 1% chance of exceeding the p99, the chance that at least one does is $1 - 0.99^{30} \approx 26\%$. Backend p99 is therefore close to a typical *page* experience, which is why tail latency gets SLOs.
- **Percentiles do not average.** The mean of five instances' p99 values is not the fleet p99. Aggregate raw histograms (Prometheus histogram buckets, HDR histograms) and compute the quantile from the merged data.
- **A percentile needs enough samples beyond it.** With 1,000 samples, p99.9 is determined by a single request. As a working rule, have at least on the order of ten samples above the percentile you report: p99 needs thousands of samples in the window, p99.9 tens of thousands.
- **Always report max** alongside percentiles for the run; it is noisy, but a 30 s max next to a 200 ms p99 reveals a timeout path worth investigating.
- **Histogram bucket boundaries bound the precision.** A p99 computed from buckets at 500 ms and 1,000 ms can only be interpolated between them; put bucket edges at your SLO thresholds.

---

## 4. Concrete Production Code & Patterns

### 4.1 k6 Script: Open Model, Weighted Journeys, Thresholds

```javascript
// perf/checkout-load.js
import http from "k6/http";
import { check, group } from "k6";
import { SharedArray } from "k6/data";
import { Counter } from "k6/metrics";

const BASE_URL = __ENV.BASE_URL;
const AUTH_TOKEN = __ENV.LOAD_TEST_TOKEN;
if (!BASE_URL || !AUTH_TOKEN) {
  throw new Error("BASE_URL and LOAD_TEST_TOKEN must be provided via -e or the environment");
}

// Loaded once and shared between VUs; avoids every VU holding a copy.
const searchTerms = new SharedArray("search-terms", () => JSON.parse(open("./data/search-terms.json")));

const businessErrors = new Counter("business_errors");

export const options = {
  discardResponseBodies: false,
  scenarios: {
    // ~90% of traffic: read-heavy browsing, arrival-rate (open model)
    browse: {
      executor: "ramping-arrival-rate",
      exec: "browse",
      startRate: 10,
      timeUnit: "1s",
      preAllocatedVUs: 200,
      maxVUs: 1000,
      stages: [
        { target: 270, duration: "5m" }, // ramp to expected peak
        { target: 270, duration: "20m" }, // hold: caches, pools, autoscaler settle
        { target: 0, duration: "2m" },
      ],
    },
    // ~10% of traffic: write path
    checkout: {
      executor: "ramping-arrival-rate",
      exec: "checkout",
      startRate: 1,
      timeUnit: "1s",
      preAllocatedVUs: 100,
      maxVUs: 500,
      stages: [
        { target: 30, duration: "5m" },
        { target: 30, duration: "20m" },
        { target: 0, duration: "2m" },
      ],
    },
  },
  thresholds: {
    // Pass/fail criteria, decided before the run. k6 exits non-zero if any fails.
    http_req_failed: [{ threshold: "rate<0.01", abortOnFail: true, delayAbortEval: "1m" }],
    "http_req_duration{endpoint:search}": ["p(95)<300", "p(99)<800"],
    "http_req_duration{endpoint:checkout}": ["p(95)<800", "p(99)<2000"],
    checks: ["rate>0.99"],
    business_errors: ["count<10"],
    // A non-zero value means the generator could not keep its schedule: the run is invalid.
    dropped_iterations: ["count<1"],
  },
  summaryTrendStats: ["min", "med", "p(90)", "p(95)", "p(99)", "p(99.9)", "max", "count"],
};

const authHeaders = { Authorization: `Bearer ${AUTH_TOKEN}`, "Content-Type": "application/json" };

export function browse() {
  const term = searchTerms[Math.floor(Math.random() * searchTerms.length)];
  const res = http.get(`${BASE_URL}/api/search?q=${encodeURIComponent(term)}&limit=20`, {
    headers: authHeaders,
    tags: { endpoint: "search" },
    timeout: "10s",
  });
  check(res, {
    "search: status 200": (r) => r.status === 200,
    "search: returns a result array": (r) => Array.isArray(r.json("items")),
  });
}

export function checkout() {
  group("checkout journey", () => {
    const cart = http.post(`${BASE_URL}/api/carts`, JSON.stringify({ sku: "SKU-LOADTEST-001", quantity: 1 }), {
      headers: authHeaders,
      tags: { endpoint: "cart" },
    });
    if (!check(cart, { "cart: status 201": (r) => r.status === 201 })) {
      businessErrors.add(1);
      return;
    }

    const order = http.post(
      `${BASE_URL}/api/orders`,
      JSON.stringify({ cartId: cart.json("id"), paymentMethod: "test-card" }),
      {
        headers: { ...authHeaders, "Idempotency-Key": `${__VU}-${__ITER}-${Date.now()}` },
        tags: { endpoint: "checkout" },
        timeout: "15s",
      },
    );
    const ok = check(order, {
      "checkout: status 201": (r) => r.status === 201,
      "checkout: order is confirmed": (r) => r.json("status") === "confirmed",
    });
    if (!ok) businessErrors.add(1);
  });
}
```

```bash
# Smoke first: prove the script and the environment before spending 27 minutes.
k6 run --vus 2 --duration 30s -e BASE_URL="${STAGING_URL}" -e LOAD_TEST_TOKEN="${LOAD_TEST_TOKEN}" perf/smoke.js

# Full run; export the end-of-test summary for the CI artifact and trend tracking.
k6 run -e BASE_URL="${STAGING_URL}" -e LOAD_TEST_TOKEN="${LOAD_TEST_TOKEN}" \
  --summary-export "results/checkout-load-$(date +%Y%m%dT%H%M%S).json" \
  perf/checkout-load.js
```

Design notes:

- **Thresholds per endpoint via tags.** A single global latency threshold lets a fast, high-volume endpoint mask a slow, low-volume one.
- **Threshold numbers come from the SLO**, not from what the system happened to do last time. The values above are placeholders for the service's own targets.
- **`check` does not fail the test by itself**; the `checks` rate threshold does. Assert on body content as well as status so a fast error page does not count as success.
- **`abortOnFail` with a delay** stops a run that is clearly harming the environment while ignoring the first minute of ramp-up noise.
- **Arrival-rate scenarios have no `sleep`** in the function; pacing is the executor's job. Adding think time there only consumes VUs.
- **Rate arithmetic**: 270 + 30 = 300 arrivals/s at peak. `preAllocatedVUs` must cover rate × expected iteration duration (for browse at ~0.3 s: 270 × 0.3 ≈ 81 VUs; 200 leaves headroom; `maxVUs` covers degradation).

Spike and soak variants change only the `stages`: spike is `{ target: 1500, duration: "10s" }` held for a few minutes then dropped, with the assertion focused on error rate and time-to-recover; soak is a constant moderate rate for hours, with the pass criteria on server-side trends (resident memory, open connections, GC pause, disk) rather than on request latency alone.

### 4.2 Capacity Planning: Worked Arithmetic

Inputs (from product forecasts and a breakpoint test; all numbers are an example to show the method):

| Input | Value | Source |
| :--- | :--- | :--- |
| Forecast peak arrival rate | 1,200 req/s | Traffic history × growth assumption |
| Per-instance sustainable rate at SLO | 150 req/s | Breakpoint test: latency knee near 190 req/s; 150 keeps CPU around 65% |
| Mean service time per request | 80 ms | Load-test trace data |
| Mean DB connection hold time per request | 15 ms | Span data for DB calls |
| Availability zones | 3 | Deployment topology |

**Step 1 — instances for peak.** $1200 / 150 = 8$ instances.

**Step 2 — failure headroom.** The fleet must still carry peak with one zone lost. With 3 zones, the surviving two hold $2/3$ of capacity, so required total $= 8 / (2/3) = 12$ instances (4 per zone). Rolling deploys that take instances out of service need the same margin or a surge allowance.

**Step 3 — why not run instances at 95%?** Queueing delay grows non-linearly with utilisation. In the simplest single-server model (M/M/1) mean response time is $S / (1 - \rho)$ for service time $S$ and utilisation $\rho$:

| Utilisation $\rho$ | Response time multiple of $S$ |
| :--- | :--- |
| 0.50 | 2× |
| 0.70 | 3.3× |
| 0.80 | 5× |
| 0.90 | 10× |
| 0.95 | 20× |

Real services have multiple workers and non-exponential service times, so treat the table as the *shape* of the curve, not a prediction. The practical consequence holds generally: plan peak utilisation well below saturation (the 65% above), and expect tail latency to rise sharply before throughput stops rising.

**Step 4 — concurrency (Little's law, $L = \lambda W$).** In-flight requests at peak: $1200 \times 0.080 = 96$ across the fleet, about 8 per instance at 12 instances. This sizes worker pools and per-instance concurrency limits (**R-044**).

**Step 5 — database connections.** Concurrently busy connections on average: $1200 \times 0.015 = 18$ fleet-wide. Averages hide bursts, so apply a burst factor (2–3× is a common starting point to validate under a spike test): 36–54 connections, i.e. 3–5 per instance at 12 instances. Check the total against the database's connection limit including other clients and deploy overlap (**R-111**). If hold time triples during a slow query, demand triples; this is why pool wait time must be a monitored metric.

**Step 6 — validate.** Run a load test at the planned peak with one zone's worth of instances removed. The plan is accepted when thresholds pass in that degraded configuration. Re-run the arithmetic when service time, traffic mix, or instance size changes.

### 4.3 Profiling Workflow

Profile only after measurement has shown *where* the time or memory goes at the system level.

```
1. Reproduce under representative load (not idle, not a unit test).
2. Classify the limiter with system metrics:
   ├── CPU saturated on app instances            ─► CPU profile
   ├── Memory climbing / GC time high            ─► heap + allocation profile
   ├── CPU idle but latency high                 ─► off-CPU: locks, pool waits, I/O, downstream (traces first)
   └── DB CPU/IO saturated                       ─► query statistics and plans (4.6)
3. Capture a profile during the steady-state phase (30–60 s is usually enough for CPU).
4. Read the flame graph; form one hypothesis.
5. Change one thing; re-run the same load; compare percentiles and the profile.
6. Record the attempt and outcome, kept or reverted.
```

Reading a flame graph: the x-axis is **share of samples, not time order**; width is how often that function was on the stack. The y-axis is stack depth. Look for wide plateaus at the top (functions burning CPU themselves) and wide towers that should be narrow (serialization, regex, logging, hashing, ORM hydration). A differential flame graph (before vs after) is the fastest way to confirm a change did what was intended.

```bash
# Go: 30 s CPU profile and a heap profile from a service exposing net/http/pprof on a private port
go tool pprof -http=:8081 "http://localhost:6060/debug/pprof/profile?seconds=30"
go tool pprof -http=:8081 "http://localhost:6060/debug/pprof/heap"

# Python: sampling profiler attached to a running process, no code change
py-spy record --pid "${APP_PID}" --duration 30 --output profile.svg
py-spy dump --pid "${APP_PID}"

# Node.js: V8 CPU profile written on exit; heap snapshot on signal
node --cpu-prof --cpu-prof-dir=./profiles dist/server.js
node --heapsnapshot-signal=SIGUSR2 dist/server.js

# Native binaries (Rust, C, C++): Linux perf sampled at 99 Hz, folded into a flame graph
perf record -F 99 -g -p "${APP_PID}" -- sleep 30
perf script | inferno-collapse-perf | inferno-flamegraph > flame.svg
```

Practical requirements: build with symbols (for Rust, `debug = true` in the release profile; frame pointers improve stack quality); expose profiling endpoints only on an internal interface; heap analysis for leaks needs **two** snapshots taken some time apart under load, compared by retained size growth; sampling profilers have low overhead but confirm it before attaching to production.

### 4.4 Benchmark Hygiene (Micro-Benchmarks)

```go
// codec_bench_test.go
package codec

import "testing"

var sink []byte // package-level sink prevents the compiler from eliminating the call

func BenchmarkEncodeOrder(b *testing.B) {
	order := sampleOrder(50) // realistic size: 50 line items
	b.ReportAllocs()
	b.ResetTimer() // exclude setup from the measurement

	for i := 0; i < b.N; i++ {
		buf, err := EncodeOrder(order)
		if err != nil {
			b.Fatal(err)
		}
		sink = buf
	}
}
```

```bash
# Ten samples per variant, then a statistical comparison.
# old.txt was produced by the same command on the baseline commit, in the same session.
go test -run '^$' -bench 'BenchmarkEncodeOrder' -benchmem -count=10 ./internal/codec > new.txt
benchstat old.txt new.txt
```

Rules, each tied to the artefact it prevents:

| Rule | Prevents |
| :--- | :--- |
| Multiple runs per variant (≥ 5, commonly 10); compare with a statistical tool (`benchstat`, Criterion's report, `hyperfine` for CLIs) | Mistaking run-to-run noise for a change |
| Alternate baseline and candidate runs on the same machine in the same session | Thermal drift, background load, and machine differences |
| Quiet machine: mains power, no other heavy processes; on Linux consider pinning CPUs and a fixed frequency governor | Frequency scaling and scheduler noise |
| Warm up before measuring (JIT runtimes especially); frameworks such as JMH, Criterion and BenchmarkDotNet do this for you | Measuring interpreter/JIT warm-up instead of steady state |
| Consume the result (sink variable, `std::hint::black_box` in Rust) | Dead-code elimination producing impossibly fast numbers |
| Input sizes and distributions from production | Optimising a case that does not occur |
| Report allocations and bytes, not only time | Missing GC cost that only appears under load |
| Freeze the harness before optimising; commit one accepted change at a time | Moving goalposts; unattributable gains (**R-212**) |
| State the limiter and check Amdahl's bound: speeding up a part that is 5% of the request cannot improve the request by more than 5% | Large effort on irrelevant code |
| Confirm the micro-benchmark gain in a load test | Wins that vanish under contention or cache pressure |

### 4.5 Performance Budgets in CI

| Budget | Where it runs | Gate | Notes |
| :--- | :--- | :--- | :--- |
| Query count per endpoint/use case | PR, integration lane | Block | Deterministic; the best cost/benefit regression check (4.6) |
| Allocation count / instruction count of hot functions | PR | Block or warn | More stable than wall time on shared runners |
| Micro-benchmark wall time vs base branch | PR, both variants in the same job | Warn; block only for large, statistically significant regressions | Shared CI runners are noisy; never compare against numbers from a different machine |
| JS bundle size | PR | Block over budget (**R-132**) | Deterministic |
| k6 load test with thresholds | Nightly or pre-release against a dedicated environment | Block release / open issue | Needs stable infrastructure and production-shaped data |
| Soak test | Weekly / pre-major-release | Open issue | Evaluate server-side trends |

```yaml
name: perf-nightly
on:
  schedule:
    - cron: "0 2 * * *"
  workflow_dispatch:

concurrency:
  group: perf-environment
  cancel-in-progress: false

jobs:
  load-test:
    runs-on: ubuntu-latest
    timeout-minutes: 45
    environment: perf
    steps:
      - uses: actions/checkout@v4
      - name: Smoke (script and environment sanity)
        env:
          BASE_URL: ${{ vars.PERF_BASE_URL }}
          LOAD_TEST_TOKEN: ${{ secrets.PERF_LOAD_TEST_TOKEN }}
        run: |
          docker run --rm -i -e BASE_URL -e LOAD_TEST_TOKEN \
            -v "$PWD/perf:/perf" grafana/k6 run --vus 2 --duration 30s /perf/smoke.js
      - name: Load test with thresholds
        env:
          BASE_URL: ${{ vars.PERF_BASE_URL }}
          LOAD_TEST_TOKEN: ${{ secrets.PERF_LOAD_TEST_TOKEN }}
        run: |
          mkdir -p results
          docker run --rm -i -e BASE_URL -e LOAD_TEST_TOKEN \
            -v "$PWD/perf:/perf" -v "$PWD/results:/results" --user "$(id -u)" \
            grafana/k6 run --summary-export /results/summary.json /perf/checkout-load.js
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: k6-summary
          path: results/summary.json
```

The `concurrency` group ensures two runs never share the environment, which would invalidate both. Pin the k6 image and actions to exact versions or digests in a real pipeline. Store each run's summary so trends, not just pass/fail, are visible; a metric that creeps 3% per week never trips a threshold until it does.

### 4.6 Database Query Regression Detection

Most application performance regressions are query regressions: an added N+1, a missing index, a plan change after data growth. Detect them at three levels.

**Level 1 — query-count assertions in integration tests (PR time).** The key assertion is that the count does **not grow with the number of rows**, which catches N+1 regardless of the absolute number (**R-104**).

```python
# tests/support/query_counter.py
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine


class QueryCounter:
    def __init__(self) -> None:
        self.statements: list[str] = []

    @property
    def count(self) -> int:
        return len(self.statements)


@contextmanager
def count_queries(engine: Engine) -> Iterator[QueryCounter]:
    counter = QueryCounter()

    def record(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
    ) -> None:
        counter.statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield counter
    finally:
        event.remove(engine, "before_cursor_execute", record)
```

```python
# tests/test_order_listing_queries.py
from tests.support.factories import create_orders_with_items
from tests.support.query_counter import count_queries


def test_order_listing_query_count_is_independent_of_row_count(engine, client) -> None:
    create_orders_with_items(engine, orders=3, items_per_order=2)
    with count_queries(engine) as small:
        assert client.get("/api/orders?limit=50").status_code == 200

    create_orders_with_items(engine, orders=30, items_per_order=2)
    with count_queries(engine) as large:
        assert client.get("/api/orders?limit=50").status_code == 200

    assert large.count == small.count, "\n".join(large.statements)
    assert large.count <= 3, "orders + items + count query expected"
```

Framework equivalents exist (for example Django's `assertNumQueries` and pytest-django's `django_assert_num_queries`); the same two-size comparison applies.

**Level 2 — statement statistics around a load test.** Reset `pg_stat_statements` before the run, then rank by total time. Compare with the previous run's ranking: a new entry near the top, or a statement whose calls-per-request rose, is a regression even if latency thresholds still pass.

```sql
-- Before the run (requires the pg_stat_statements extension and suitable privileges)
SELECT pg_stat_statements_reset();

-- After the run: where did database time go?
SELECT
  queryid,
  calls,
  round(total_exec_time::numeric, 1)            AS total_ms,
  round(mean_exec_time::numeric, 2)             AS mean_ms,
  round((100 * total_exec_time / sum(total_exec_time) OVER ())::numeric, 1) AS pct_of_total,
  rows,
  left(query, 100)                              AS query_text
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 20;
```

**Level 3 — plan inspection on production-shaped data.** For each query on a hot path, capture the plan with realistic table sizes and statistics, and review it when the query or schema changes.

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT o.id, o.status, o.total_cents
FROM orders AS o
WHERE o.customer_id = 'c3b0c4e2-5a0e-4a53-9d0f-2f1f7a9f0b11'
ORDER BY o.created_at DESC
LIMIT 20;
```

Red flags: a sequential scan on a large table for a selective predicate (**R-107**); estimated rows far from actual rows (stale or missing statistics); a sort that spills to disk; nested loops over large outer sets; high shared-buffer reads for a query that should touch a few pages; no `LIMIT` on a list query (**R-105**). In staging and production, `auto_explain` with a duration threshold and the slow-query log capture plans for statements that exceed the budget without manual work. Deeper tuning is in [`../database/postgresql-mastery.md`](../database/postgresql-mastery.md).

---

## 5. Security & Performance Considerations

**Safety of the test itself**

- **Only load systems you own or are explicitly authorised to test.** A load test is indistinguishable from a denial-of-service attack to anyone not expecting it. Announce runs to the owning teams and check the cloud/CDN provider's policy for traffic tests.
- **Never drive load into third parties** (payment, email, SMS, identity providers). Stub them with realistic latency. Sandbox quotas are not capacity signals, and the bill or a ban is real.
- **Prefer a dedicated environment.** If production must be tested (to validate real capacity), do it off-peak, with a ramp, automated abort thresholds, a human watching, a kill switch, and synthetic tenants only.
- **Synthetic data must be identifiable and removable**: dedicated tenant/accounts, flagged orders, payment test mode, exclusion from analytics, emails, and billing.
- **Credentials**: load-test tokens come from the environment or a secret store, are scoped to the synthetic tenant, are short-lived, and never appear in scripts, summaries or uploaded artefacts.
- **Production snapshots used for volume** must be masked before leaving the production boundary; verify the masking.
- **Edge protections distort results.** WAF, bot detection and rate limits may throttle the generator. Decide deliberately whether the test includes them (allow-list the generator and say so in the report) rather than discovering it in the numbers.
- **Profiling endpoints and heap dumps are sensitive**: heap snapshots contain secrets and personal data in memory. Restrict access and treat dumps as confidential.

**Validity of the measurement**

- Generator in the same region/network as real clients would be, on separate hosts from the SUT; monitor generator CPU, memory and network.
- Same resource limits, replica counts per test design, pool sizes, timeouts, TLS and compression settings as production.
- Warm-up and ramp phases excluded from pass/fail, or thresholds evaluated on the hold phase.
- Autoscaling either disabled (to measure per-instance capacity) or deliberately included (to test scaling behaviour) — never ambiguous.
- Caches in a stated condition: a cold-cache run and a warm-cache run answer different questions.
- Cost guard: bound duration and maximum rate in the script, and tear down temporary infrastructure automatically.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Replacement |
| :--- | :--- | :--- |
| Reporting mean latency | Tail invisible; SLO breaches go unnoticed | p50/p95/p99/max with sample count and error rate |
| Averaging percentiles across instances or time buckets | Mathematically meaningless figure, usually optimistic | Merge histograms, then compute the quantile |
| Fixed-VU closed model for a public API | Load backs off when the system slows; overload never observed | Arrival-rate (open) executors |
| Ignoring dropped iterations / achieved rate | Coordinated omission; results look better than reality | Treat non-zero drops as an invalid run; add VUs/generators |
| No pass/fail thresholds | Subjective reading of charts; regressions argued away | Thresholds from SLOs, set before the run |
| Single endpoint, single user, same parameters | Cache makes everything fast; lock contention never appears | Weighted journey mix, parameterised data, many identities |
| Empty or tiny database | Plans and cache behaviour unlike production | Production-order-of-magnitude volumes and distributions |
| Load generator on the same host as the SUT | They compete for CPU; results reflect the contention | Separate hosts; monitor the generator |
| Two-minute "load test" | Pools, caches, GC and autoscaling never reach steady state | Hold phase of 15–30 min; soak for leaks |
| Counting fast errors as fast responses | A failing system appears to speed up | Checks on body content; error-rate threshold |
| Optimising before profiling | Effort spent on code that is not the limiter | Classify the limiter, profile, then change one thing |
| One benchmark run, or comparing against numbers from another machine | Noise reported as a result | Repeated alternating runs, statistical comparison |
| Benchmark result unused | Compiler removes the work | Sink / `black_box` |
| Wall-time gates on shared CI runners | Flaky pipeline or thresholds too loose to catch anything | Deterministic proxies (query, allocation, instruction counts) on PRs; load tests on dedicated infra |
| Load testing through real third-party APIs | Vendor rate limits, charges, account suspension | Stub with injected latency |
| Stress test without watching recovery | Miss the system that never recovers after overload (retry storms, stuck pools) | Include a ramp-down and assert return to baseline |
| Sizing to average traffic | Peak and failure of one zone cause overload | Size for peak with N-1 zone headroom |
| Unbounded queues "to handle bursts" | Latency grows without limit; memory exhaustion | Bounded queues and load shedding (**R-044**) |

---

## 7. Verification Checklist

- [ ] The test's question, workload model, and numeric pass criteria were written before the run.
- [ ] Test type (smoke / load / stress / breakpoint / spike / soak) matches the question being asked.
- [ ] Open (arrival-rate) model is used for independently arriving clients; any closed-model choice is justified.
- [ ] Achieved request rate equals intended rate and dropped iterations are zero; generator resources were monitored.
- [ ] Results report p50, p95, p99, max, error rate, throughput, sample count and duration; no averaged percentiles.
- [ ] Thresholds are defined per endpoint from SLOs and the tool's exit code gates the pipeline.
- [ ] Workload mix, data volume, configuration and resource limits are production-shaped; cache state is stated.
- [ ] Third-party dependencies are stubbed; synthetic tenants and tokens are scoped and identifiable.
- [ ] The saturation limiter is named with supporting metrics or a profile.
- [ ] Capacity plan shows the arithmetic: per-instance rate, peak, zone-loss headroom, concurrency, connection budget; validated by a degraded-configuration load test.
- [ ] Performance claims in PRs include the command, environment, run count and statistical comparison (**R-212**).
- [ ] Micro-benchmarks consume results, use realistic inputs, and alternate baseline/candidate on one machine.
- [ ] Hot endpoints have query-count tests proving the count does not grow with row count.
- [ ] `pg_stat_statements` (or equivalent) rankings are compared between load-test runs; hot-path plans were reviewed on realistic data.
- [ ] Budgets (query count, bundle size, load-test thresholds) run in CI on the lane appropriate to their stability, and run summaries are retained for trend review.
- [ ] Soak runs evaluate memory, connection, descriptor and disk trends, not only request latency.

<!-- devskill:eof path=sections/testing-qa/performance-load-testing.md read-check=16dc3f -->
