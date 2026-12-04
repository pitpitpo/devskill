# 🛡️ Resilience, Overload Protection & Rate Limiting (`resilience-rate-limiting.md`)

> **Capability Focus**: Timeouts and deadline propagation, retries with jitter and retry budgets, circuit breakers, bulkheads, load shedding and backpressure, graceful degradation, rate-limit algorithms (token bucket, sliding window, GCRA) with an atomic Redis implementation, distributed quotas, `429` / `503` semantics and response headers, graceful shutdown and draining, liveness vs readiness probes, fault-injection testing  
> **Version Policy**: Evergreen standard — library and runtime APIs shown are illustrative; verify current stable releases, and re-check the status of the IETF rate-limit header draft before relying on its field names (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting Backend Reliability Engineering  
> **Applicability**: Backend Engineers, Platform / SRE Teams, API Owners  
> **Governing Rules**: **R-050**, **R-051**, **R-052**, **R-187**, **R-054**, **R-044**, **R-068**, **R-145**, **R-147**, **R-232**, **R-038**, **R-091**  
> **Prerequisites**: Stability patterns overview ([`../architecture-foundations/distributed-systems-reliability.md`](../architecture-foundations/distributed-systems-reliability.md)), idempotency ([`api-design.md`](api-design.md) §8), queue backpressure ([`background-jobs-queues.md`](background-jobs-queues.md)), telemetry ([`../devops-infrastructure/observability-telemetry.md`](../devops-infrastructure/observability-telemetry.md))  

---

## 1. Title, Metadata & Scope

This standard covers how a service behaves when something it depends on is slow or failing, and when it receives more work than it can do. [`api-design.md`](api-design.md) §10 shows rate-limit headers and a token-bucket script at the API-contract level, and `distributed-systems-reliability.md` lists the stability patterns; this document is the implementation reference for both.

Outages in distributed systems are rarely caused by the first failure. They are caused by how healthy components react to it:

1. **Missing or oversized timeouts**: one slow dependency holds every thread, connection, and request slot until the caller is down too.
2. **Retry amplification**: three layers each retrying three times turn one user request into 27 calls against a dependency that is already struggling.
3. **Synchronized retries**: fixed backoff makes every client retry at the same instants, producing load spikes that prevent recovery.
4. **Doing doomed work**: the service keeps processing requests whose callers gave up seconds ago.
5. **Unbounded queues**: load beyond capacity is accepted and queued; latency grows until everything times out, and no request succeeds even though the service is "up".
6. **Non-atomic or per-instance rate limiting**: a read-then-write counter race or an in-memory limiter behind ten replicas lets through many times the intended rate.
7. **Health checks that kill healthy pods**: liveness probes that check the database restart every instance during a database blip.
8. **Abrupt shutdown**: deploys drop in-flight requests because the process exits before the load balancer stops routing to it.

---

## 2. Core Philosophy & Golden Rules

> **"Every call has a deadline, every retry has a budget, every queue has a bound, and a service that cannot do the work says so quickly instead of failing slowly."**

1. **Every outbound call has an explicit timeout**, and the remaining request deadline propagates to downstream calls so nobody works past the point the caller stops listening (`R-050`).
2. **Retry only what is safe and likely to succeed**: idempotent operations, transient error classes, exponential backoff with full jitter, a small attempt cap, and a per-client retry budget that stops retries when the failure is systemic (`R-051`, `R-187`).
3. **Retry at one layer.** Pick the layer closest to the failure with knowledge of idempotency; other layers pass errors through.
4. **Stop calling what is failing.** Circuit breakers convert slow failures into fast ones and give the dependency room to recover (`R-052`).
5. **Isolate resources per dependency** (bulkheads) so one slow downstream cannot consume every connection or worker.
6. **Bound everything**: concurrency, queue length, queue wait time, payload size (`R-044`). When a bound is hit, reject immediately with a clear signal.
7. **Shed load early and cheaply**, before expensive work, preferring to drop low-priority traffic first.
8. **Degrade, do not collapse**: decide in advance what each feature returns when its dependency is unavailable — stale data, a default, a reduced response — and when failing is the only correct answer (`R-054`, `R-232`).
9. **Rate limit atomically and centrally enough**: the check-and-update is one atomic operation, and the limit means the same thing regardless of which replica handles the request.
10. **Coordinate with the platform**: readiness reflects ability to serve, liveness reflects only "this process is stuck", and shutdown drains before exiting.

---

## 3. Architecture & Request-Protection Flow

```
                         INBOUND                                              OUTBOUND (per dependency)
 client ─► edge / gateway ──────────────► service instance ───────────────────────────────────────────────► dependency
           │ coarse limits (IP, key)      │
           │ TLS, WAF, request size       │ 1. deadline: read propagated budget, cap to server max
           ▼                              │ 2. rate limit / quota (Redis GCRA) ──► 429 + Retry-After
        429 at the edge                   │ 3. load shed: in-flight cap + bounded wait ──► 503 + Retry-After
                                          │ 4. handler
                                          │      └─► bulkhead (max concurrent, bounded queue)
                                          │            └─► circuit breaker (closed / open / half-open)
                                          │                  └─► retry (jitter, attempt cap, retry budget)
                                          │                        └─► timeout = min(per-try timeout, remaining deadline)
                                          │ 5. fallback on failure: stale cache / default / partial response / error
                                          ▼
                              readiness probe ◄── can I serve?        SIGTERM ─► not ready ─► drain ─► close pools ─► exit
                              liveness probe  ◄── is the process stuck?
```

Ordering matters. Outside-in for outbound calls: bulkhead → breaker → retry → timeout. The timeout is innermost so each attempt is individually bounded; the breaker sits outside the retry loop so it counts a call as failed only after its retries are exhausted and so an open breaker short-circuits the whole loop.

### 3.1 Which Protection for Which Problem

| Symptom | Mechanism | Why |
|---|---|---|
| A dependency sometimes hangs | Timeout + deadline propagation | Bounds resource hold time |
| Occasional transient errors (connection reset, 503 from one replica) | Retry with full jitter, capped attempts | Independent failures are likely to succeed on retry |
| Dependency is down or saturated | Circuit breaker + retry budget | Retries cannot help and add load |
| One slow dependency starves unrelated endpoints | Bulkhead (per-dependency concurrency limit / pool) | Contains the blast radius |
| More requests than capacity | Load shedding (concurrency limit, bounded queue) → `503` | Protects goodput for the requests that are accepted |
| One client or tenant consumes a shared resource | Rate limit / quota per key → `429` | Fairness and abuse control |
| Producer faster than consumer in a pipeline | Backpressure (bounded buffers, pull-based consumption, credit) | Moves the wait to the producer instead of memory |
| Non-critical feature's dependency is unavailable | Graceful degradation (stale cache, default, omit) | Keeps the primary flow working |

### 3.2 Rate-Limit Algorithm Decision Table

| Algorithm | State per key | Burst behaviour | Accuracy | Choose when |
|---|---|---|---|---|
| **Fixed window counter** | 1 counter | Up to 2× the limit across a window boundary | Coarse | Simple quotas where boundary bursts are harmless (daily/monthly quotas) |
| **Sliding window log** | 1 timestamp per request | Exact | Exact | Low limits where exactness matters (5 login attempts per 15 minutes); memory grows with the limit |
| **Sliding window counter** (weighted previous + current window) | 2 counters | Smooths the boundary | Approximate — assumes the previous window's requests were evenly spread | General API limits at scale with small state |
| **Token bucket** | Tokens + last-refill time | Explicit burst capacity, then steady refill rate | Exact | APIs that should allow short bursts; maps directly to "rate + burst" in a contract |
| **Leaky bucket (as a queue)** | Queue | Smooths output to a constant rate by delaying | Exact | Shaping traffic toward a downstream with a strict rate; adds latency instead of rejecting |
| **GCRA** (generic cell rate algorithm) | 1 timestamp (theoretical arrival time) | Same rate + burst semantics as a token bucket | Exact | Default for distributed limiting: one value per key, one atomic compare-and-set, exact `Retry-After` |
| **Concurrency limit** (in-flight count) | 1 counter with leases | Not a rate at all | Exact | Expensive or long-running operations (exports, report generation, LLM calls) where cost is duration, not count |

Token bucket and GCRA accept and reject the same request sequences for equivalent parameters; GCRA stores only "the time at which the bucket would be full again", which removes the separate refill step. Choose by operational convenience.

### 3.3 Where to Enforce Limits

| Layer | Keyed by | Purpose | Notes |
|---|---|---|---|
| CDN / edge / WAF | IP, ASN, path | Volumetric abuse, credential stuffing | Cheap rejection far from origin; IP is a weak identity behind NAT and proxies |
| API gateway | API key, tenant, route | Plan quotas, per-route limits | Central policy; needs identity already resolved |
| Application | User, tenant, resource, operation cost | Business rules (invites/day, exports in flight), cost-weighted limits | Only layer that knows what a request costs |
| Client-side (outbound) | Dependency | Stay within a third-party API's limit; retry budgets | Prevents being rate limited rather than reacting to it |

Use more than one layer; they answer different questions.

---

## 4. Concrete Production Code & Patterns

### 4.1 Deadlines and Timeout Budgets (TypeScript)

```ts
import type { NextFunction, Request, Response } from 'express';

const DEADLINE_HEADER = 'x-request-timeout-ms';   // relative budget: immune to clock skew between hosts
const SERVER_MAX_BUDGET_MS = 10_000;              // upper bound regardless of what the caller asks for
const NETWORK_MARGIN_MS = 50;                     // reserved for the response to travel back

export class DeadlineExceededError extends Error {}

export class Deadline {
  private constructor(private readonly expiresAtMs: number, readonly signal: AbortSignal) {}

  static after(budgetMs: number): Deadline {
    return new Deadline(performance.now() + budgetMs, AbortSignal.timeout(budgetMs));
  }

  remainingMs(): number {
    return Math.max(0, this.expiresAtMs - performance.now());
  }

  /** Budget for one downstream attempt: never longer than what is left for the whole request. */
  attemptTimeoutMs(perTryMs: number): number {
    const remaining = this.remainingMs() - NETWORK_MARGIN_MS;
    if (remaining <= 0) throw new DeadlineExceededError('request deadline exhausted before downstream call');
    return Math.min(perTryMs, remaining);
  }

  /** Header to forward so the callee stops when we stop. */
  propagationHeaders(): Record<string, string> {
    return { [DEADLINE_HEADER]: String(Math.floor(this.remainingMs() - NETWORK_MARGIN_MS)) };
  }
}

export function deadlineMiddleware(req: Request, res: Response, next: NextFunction): void {
  const requested = Number(req.header(DEADLINE_HEADER));
  const budget = Number.isFinite(requested) && requested > 0
    ? Math.min(requested, SERVER_MAX_BUDGET_MS)
    : SERVER_MAX_BUDGET_MS;
  res.locals.deadline = Deadline.after(budget);
  next();
}

export async function fetchWithDeadline(url: string, deadline: Deadline, perTryMs: number, init: RequestInit = {}): Promise<Response> {
  const timeoutMs = deadline.attemptTimeoutMs(perTryMs);
  return fetch(url, {
    ...init,
    headers: { ...(init.headers as Record<string, string> | undefined), ...deadline.propagationHeaders() },
    signal: AbortSignal.any([deadline.signal, AbortSignal.timeout(timeoutMs)]),
  });
}
```

Timeout rules:

- **Set separate connect and request timeouts.** Connecting within a data centre takes milliseconds; a connect timeout of a few hundred milliseconds detects dead hosts quickly, while the request timeout reflects the operation.
- **Derive per-try timeouts from the callee's measured latency**, not from a round number: slightly above its high-percentile latency (p99–p99.9) under normal load. Much higher wastes capacity during incidents; lower turns normal tail latency into errors and retries.
- **Budgets nest**: the caller's timeout must exceed the callee's total (attempts × per-try timeout + backoff), otherwise the caller gives up while retries are still running. With deadline propagation this is enforced automatically.
- **Check the deadline before expensive steps** and pass the abort signal into database drivers and HTTP clients so cancelled requests release resources. gRPC propagates deadlines natively; for HTTP there is no standard header, so define one internally (as above) and strip it at the public edge.
- **Database timeouts are part of this**: statement timeout, lock timeout, and pool-acquire timeout (see [`../database/connection-pooling.md`](../database/connection-pooling.md)). A request waiting forever for a pooled connection has no timeout, whatever the query timeout says.

### 4.2 Retries with Full Jitter and a Retry Budget (Python)

```python
from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

RETRYABLE_STATUS = frozenset({429, 502, 503, 504})
IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "PUT", "DELETE", "OPTIONS"})


class RetryBudget:
    """Token bucket that limits retries to a fraction of normal traffic.

    Every first attempt deposits `ratio` tokens; every retry withdraws one. With ratio=0.1,
    retries can add at most ~10% extra load in steady state, so a hard outage sees roughly
    1.1x traffic instead of max_attempts-times traffic. The 10% figure follows the approach
    described in Google's SRE material and is a starting point to tune.
    """

    def __init__(self, ratio: float = 0.1, max_tokens: float = 10.0) -> None:
        self._ratio = ratio
        self._max = max_tokens
        self._tokens = max_tokens          # start full so cold starts can still retry
        self._lock = threading.Lock()

    def record_attempt(self) -> None:
        with self._lock:
            self._tokens = min(self._max, self._tokens + self._ratio)

    def try_spend(self) -> bool:
        with self._lock:
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return True
            return False


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 3                  # total tries including the first
    base_delay_s: float = 0.1
    max_delay_s: float = 2.0
    per_try_timeout_s: float = 1.0


def full_jitter_delay(policy: RetryPolicy, retry_number: int, rng: Callable[[], float] = random.random) -> float:
    """sleep = random(0, min(cap, base * 2^n)). Spreads clients across the whole interval."""
    ceiling = min(policy.max_delay_s, policy.base_delay_s * (2 ** retry_number))
    return rng() * ceiling


def parse_retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    try:
        return max(0.0, float(value))      # delta-seconds form; HTTP-date form is ignored here
    except ValueError:
        return None


class DeadlineExceeded(Exception):
    pass


def request_with_retries(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    deadline_monotonic: float,
    budget: RetryBudget,
    policy: RetryPolicy = RetryPolicy(),
    idempotency_key: str | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    """Issue a request, retrying only when it is safe, useful, affordable, and within the deadline."""
    retry_safe = method.upper() in IDEMPOTENT_METHODS or idempotency_key is not None
    headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
    budget.record_attempt()

    for attempt in range(policy.max_attempts):
        remaining = deadline_monotonic - time.monotonic()
        if remaining <= 0:
            raise DeadlineExceeded(f"deadline exhausted before attempt {attempt + 1}")

        response: httpx.Response | None = None
        error: httpx.TransportError | None = None
        try:
            response = client.request(
                method, url, headers=headers, timeout=min(policy.per_try_timeout_s, remaining)
            )
        except httpx.TransportError as exc:    # connect errors, read timeouts, resets
            error = exc

        if response is not None and response.status_code not in RETRYABLE_STATUS:
            return response                     # success or a non-retryable error: hand it to the caller

        last_attempt = attempt == policy.max_attempts - 1
        if last_attempt or not retry_safe or not budget.try_spend():
            if response is not None:
                return response
            assert error is not None
            raise error

        delay = full_jitter_delay(policy, attempt)
        server_hint = parse_retry_after(response) if response is not None else None
        if server_hint is not None:
            delay = max(delay, server_hint)     # never retry sooner than the server asked
        if time.monotonic() + delay >= deadline_monotonic:
            if response is not None:
                return response                 # not enough time left for another try
            assert error is not None
            raise error
        sleep(delay)

    raise AssertionError("unreachable: loop returns or raises on the final attempt")
```

Retry rules: `4xx` other than `408`/`429` are the caller's fault and never retried; a `POST` is retried only with an idempotency key the server honours; a timeout on a non-idempotent call is an *unknown* outcome, not a failure. Share one `RetryBudget` per downstream per process. If two layers could both retry, disable it in the outer one — the multiplication (3 × 3 × 3) is what turns a brown-out into an outage. Hedged requests (sending a second copy after a delay to cut tail latency) follow the same rules and must also be budgeted.

### 4.3 Circuit Breaker and Bulkhead (TypeScript)

```ts
export class CircuitOpenError extends Error {}
export class BulkheadRejectedError extends Error {}

type BreakerState = 'closed' | 'open' | 'half_open';

export interface BreakerOptions {
  readonly failureRateThreshold: number; // 0..1, e.g. 0.5
  readonly minimumCalls: number;         // do not judge on tiny samples, e.g. 20
  readonly windowMs: number;             // rolling window, e.g. 10_000
  readonly openDurationMs: number;       // cool-down before probing, e.g. 5_000
  readonly halfOpenMaxCalls: number;     // concurrent probes allowed, e.g. 3
  readonly isFailure?: (err: unknown) => boolean; // business errors (4xx) must not trip the breaker
}

export class CircuitBreaker {
  private state: BreakerState = 'closed';
  private outcomes: Array<{ at: number; ok: boolean }> = [];
  private openedAt = 0;
  private halfOpenInFlight = 0;
  private halfOpenSuccesses = 0;

  constructor(private readonly name: string, private readonly opts: BreakerOptions) {}

  async execute<T>(operation: () => Promise<T>): Promise<T> {
    const now = performance.now();
    if (this.state === 'open') {
      if (now - this.openedAt < this.opts.openDurationMs) {
        throw new CircuitOpenError(`circuit ${this.name} is open`);
      }
      this.state = 'half_open';
      this.halfOpenInFlight = 0;
      this.halfOpenSuccesses = 0;
    }
    if (this.state === 'half_open') {
      if (this.halfOpenInFlight >= this.opts.halfOpenMaxCalls) {
        throw new CircuitOpenError(`circuit ${this.name} is probing`);
      }
      this.halfOpenInFlight += 1;
    }

    try {
      const result = await operation();
      this.record(true);
      return result;
    } catch (err) {
      const counts = this.opts.isFailure ? this.opts.isFailure(err) : true;
      this.record(!counts);
      throw err;
    }
  }

  private record(ok: boolean): void {
    const now = performance.now();
    if (this.state === 'half_open') {
      this.halfOpenInFlight -= 1;
      if (!ok) {
        this.trip(now);
      } else if (++this.halfOpenSuccesses >= this.opts.halfOpenMaxCalls) {
        this.state = 'closed';
        this.outcomes = [];
      }
      return;
    }
    this.outcomes.push({ at: now, ok });
    const cutoff = now - this.opts.windowMs;
    while (this.outcomes.length > 0 && this.outcomes[0]!.at < cutoff) this.outcomes.shift();
    if (this.outcomes.length < this.opts.minimumCalls) return;
    const failures = this.outcomes.reduce((n, o) => n + (o.ok ? 0 : 1), 0);
    if (failures / this.outcomes.length >= this.opts.failureRateThreshold) this.trip(now);
  }

  private trip(now: number): void {
    this.state = 'open';
    this.openedAt = now;
    this.outcomes = [];
  }

  get currentState(): BreakerState {
    return this.state;
  }
}

/** Bulkhead: caps concurrent calls to one dependency and bounds how many may wait, and for how long. */
export class Bulkhead {
  private inFlight = 0;
  private readonly waiters: Array<{ resolve: () => void; reject: (err: Error) => void; timer: NodeJS.Timeout }> = [];

  constructor(
    private readonly name: string,
    private readonly maxConcurrent: number,
    private readonly maxQueue: number,
    private readonly maxWaitMs: number,
  ) {}

  async run<T>(operation: () => Promise<T>): Promise<T> {
    await this.acquire();
    try {
      return await operation();
    } finally {
      this.release();
    }
  }

  private acquire(): Promise<void> {
    if (this.inFlight < this.maxConcurrent) {
      this.inFlight += 1;
      return Promise.resolve();
    }
    if (this.waiters.length >= this.maxQueue) {
      return Promise.reject(new BulkheadRejectedError(`bulkhead ${this.name} queue full`));
    }
    return new Promise<void>((resolve, reject) => {
      const waiter = {
        resolve,
        reject,
        timer: setTimeout(() => {
          const index = this.waiters.indexOf(waiter);
          if (index >= 0) this.waiters.splice(index, 1);
          reject(new BulkheadRejectedError(`bulkhead ${this.name} wait timed out`));
        }, this.maxWaitMs),
      };
      this.waiters.push(waiter);
    });
  }

  private release(): void {
    const next = this.waiters.shift();
    if (next) {
      clearTimeout(next.timer);
      next.resolve(); // slot is handed over directly; inFlight stays the same
    } else {
      this.inFlight -= 1;
    }
  }
}
```

Tuning notes: the breaker threshold values in the comments are starting points — `minimumCalls` prevents tripping on two failures out of three calls at low traffic; `openDurationMs` should be long enough for a restart or failover to complete. Breaker state is per process: with many replicas each learns independently, which is usually acceptable and avoids a shared-state dependency in the failure path. Use one breaker per dependency *and* failure domain (per host or per shard where one bad shard should not block the rest). Emit state transitions as metrics and logs; a breaker that opens silently looks like a mystery outage. In production prefer a maintained library with this behaviour (for example opossum, cockatiel, Resilience4j, Polly, or a service mesh's outlier detection) — the code above defines the semantics to expect from it.

Bulkhead sizing: `maxConcurrent` ≈ the dependency's sustainable concurrency share for this caller; a short queue (a small multiple of the concurrency or zero) and a wait far below the request deadline. Separate connection pools per dependency are bulkheads too.

### 4.4 Atomic Distributed Rate Limiter: GCRA in Redis Lua

```lua
-- gcra.lua — atomic rate limit check.
-- KEYS[1]  limiter key, e.g. "rl:{tenant-42}:search"
-- ARGV[1]  emission interval in microseconds = period / limit   (60 req/min -> 1_000_000)
-- ARGV[2]  burst capacity in requests (>= 1): how many requests may arrive at once
-- ARGV[3]  cost of this request in requests (>= 1, <= burst)
-- Returns  { allowed (1|0), remaining, retry_after_us, reset_after_us }
local key = KEYS[1]
local emission_interval = tonumber(ARGV[1])
local burst = tonumber(ARGV[2])
local cost = tonumber(ARGV[3])

if not emission_interval or not burst or not cost
   or emission_interval <= 0 or burst < 1 or cost < 1 or cost > burst then
  return redis.error_reply('ERR invalid gcra arguments')
end

-- Server clock: all app instances share one time source, so client clock skew cannot corrupt state.
local time = redis.call('TIME')
local now = tonumber(time[1]) * 1000000 + tonumber(time[2])

local burst_offset = emission_interval * burst

-- TAT = theoretical arrival time: the instant at which the bucket is completely full again.
local tat = tonumber(redis.call('GET', key))
if not tat or tat < now then
  tat = now
end

local new_tat = tat + emission_interval * cost
local allow_at = new_tat - burst_offset

if allow_at > now then
  local remaining = math.floor((burst_offset - (tat - now)) / emission_interval)
  if remaining < 0 then remaining = 0 end
  return { 0, remaining, allow_at - now, tat - now }
end

-- Persist as an integer string; expire when the bucket would be full, so idle keys vanish.
local ttl_ms = math.ceil((new_tat - now) / 1000)
redis.call('SET', key, string.format('%.0f', new_tat), 'PX', ttl_ms)

local remaining = math.floor((burst_offset - (new_tat - now)) / emission_interval)
return { 1, remaining, 0, new_tat - now }
```

Why this is correct: the script runs atomically, so there is no read-modify-write race between replicas; a denied request does not modify state, so hammering a limited key does not extend the penalty; the first request on an empty key sees `tat = now` and is allowed for any `burst >= 1`; after `burst` immediate requests `tat = now + burst × interval` and the next one is denied with `retry_after = interval`; microsecond timestamps stay well inside the 2^53 exact-integer range of Lua numbers. The script touches one key, so it is Redis Cluster-safe; put the logical owner in a hash tag (`{tenant-42}`) only if several keys must be checked in one script. Calling `TIME` and then writing relies on effect-based script replication, which is the default in current Redis versions — verify on very old or Redis-compatible servers.

```ts
import type { Redis } from 'ioredis';
import { readFileSync } from 'node:fs';

const GCRA_SCRIPT = readFileSync(new URL('./gcra.lua', import.meta.url), 'utf8');
const MICROS_PER_SECOND = 1_000_000;

export interface RateLimitRule {
  readonly name: string;        // policy name, appears in headers and metrics
  readonly limit: number;       // requests per period
  readonly periodSeconds: number;
  readonly burst: number;       // max requests admitted at once
}

export interface RateLimitDecision {
  readonly allowed: boolean;
  readonly remaining: number;
  readonly retryAfterSeconds: number;
  readonly resetAfterSeconds: number;
}

export async function checkRateLimit(redis: Redis, key: string, rule: RateLimitRule, cost = 1): Promise<RateLimitDecision> {
  const emissionIntervalMicros = Math.round((rule.periodSeconds * MICROS_PER_SECOND) / rule.limit);
  // ioredis caches the script and uses EVALSHA when it is registered via defineCommand; plain eval is shown for clarity.
  const reply: unknown = await redis.eval(GCRA_SCRIPT, 1, key, emissionIntervalMicros, rule.burst, cost);
  if (!Array.isArray(reply) || reply.length !== 4 || !reply.every((v) => typeof v === 'number')) {
    throw new Error('unexpected reply from rate limit script');
  }
  const [allowed, remaining, retryAfterMicros, resetAfterMicros] = reply as [number, number, number, number];
  return {
    allowed: allowed === 1,
    remaining,
    retryAfterSeconds: Math.ceil(retryAfterMicros / MICROS_PER_SECOND),
    resetAfterSeconds: Math.ceil(resetAfterMicros / MICROS_PER_SECOND),
  };
}
```

**Sliding window counter** (when an approximate windowed count is enough): keep counters for the current and previous fixed windows; estimate `previous × (1 − elapsed_fraction_of_current_window) + current` and compare with the limit. Two `INCR`-style keys per identity; do the read, estimate, and increment in one script for the same atomicity reason.

**Sliding window log** (exact, small limits): a sorted set per key scored by timestamp; in one script remove entries older than the window, count, and add the new entry if under the limit. Memory is one entry per admitted request, so reserve it for limits in the tens, such as login attempts.

### 4.5 HTTP Semantics: `429`, `503`, and Headers (TypeScript)

```ts
import type { NextFunction, Request, Response } from 'express';
import type { Redis } from 'ioredis';
import type { Logger } from 'pino';
import { checkRateLimit, type RateLimitRule } from './rate-limit';

export interface LimiterOptions {
  readonly rule: RateLimitRule;
  readonly keyFor: (req: Request) => string;                 // authenticated identity first; IP only as fallback
  readonly onLimiterError: 'allow' | 'deny';                 // explicit fail-open / fail-closed choice per route
}

export function rateLimit(redis: Redis, logger: Logger, opts: LimiterOptions) {
  return async (req: Request, res: Response, next: NextFunction): Promise<void> => {
    let decision;
    try {
      decision = await checkRateLimit(redis, `rl:${opts.rule.name}:${opts.keyFor(req)}`, opts.rule);
    } catch (err) {
      logger.error({ err, policy: opts.rule.name }, 'rate limiter unavailable');
      if (opts.onLimiterError === 'allow') {
        next();
        return;
      }
      res.status(503).set('Retry-After', '5').json({ type: 'about:blank', title: 'Service Unavailable', status: 503 });
      return;
    }

    res.set('RateLimit-Limit', String(opts.rule.limit));
    res.set('RateLimit-Remaining', String(decision.remaining));
    res.set('RateLimit-Reset', String(decision.resetAfterSeconds)); // seconds until full quota, not an epoch timestamp

    if (decision.allowed) {
      next();
      return;
    }
    res
      .status(429)
      .set('Retry-After', String(Math.max(1, decision.retryAfterSeconds)))
      .json({
        type: 'https://errors.example.com/rate-limited',
        title: 'Too Many Requests',
        status: 429,
        detail: `Rate limit "${opts.rule.name}" exceeded. Retry after ${Math.max(1, decision.retryAfterSeconds)}s.`,
      });
  };
}
```

Status semantics:

| Situation | Status | Headers | Client behaviour |
|---|---|---|---|
| This client exceeded *its* quota | `429 Too Many Requests` | `Retry-After`, rate-limit fields | Wait at least `Retry-After`; slow down |
| The *server* is overloaded or shedding load, regardless of who is asking | `503 Service Unavailable` | `Retry-After` | Back off with jitter; honour `Retry-After` |
| Dependency timeout at a gateway | `504 Gateway Timeout` | — | Retry only if idempotent |
| Quota that will not replenish soon (plan limit, payment required) | `403` or `402` with a problem body, per API convention | — | Do not retry automatically |

Header notes:

- **`Retry-After`** is a standard HTTP field, valid on `429` and `503`, carrying either delay seconds or an HTTP date. Always send it on rejections; well-behaved clients (including the retry code in §4.2) use it, and it is how you spread a recovering herd — add small server-side jitter to the value under global overload.
- **`RateLimit-*` fields** come from an IETF HTTP working-group draft that has changed shape between revisions: earlier revisions define `RateLimit-Limit`, `RateLimit-Remaining`, and `RateLimit-Reset` (reset expressed as *seconds remaining*, not a Unix timestamp); later revisions move to structured `RateLimit` and `RateLimit-Policy` fields. Many existing APIs use `X-RateLimit-*` with an epoch reset. Pick one form, document it precisely (especially the unit of reset), and keep it stable.
- With several limits in force (per second and per day), report the one closest to exhaustion and name the policy in the error body.
- Use the problem-details error envelope from [`api-design.md`](api-design.md) §4 for both statuses.
- Do not disclose limits on unauthenticated abuse-sensitive endpoints (login, password reset) in a way that helps tuning an attack; a bare `429` with `Retry-After` is enough.

### 4.6 Distributed Quota Design

| Design | Accuracy | Latency / availability cost | Choose when |
|---|---|---|---|
| **Central atomic check per request** (§4.4) | Exact | One Redis round trip on every request; Redis is on the critical path | Default up to high request rates; limits that must be precise (billing-relevant, abuse) |
| **Local limiter per instance, limit ÷ replica count** | Poor — depends on even load balancing and a stable replica count | None | Coarse protection only; never for contractual quotas |
| **Leased tokens** (each instance takes a batch of N tokens from the central store and spends them locally) | Bounded over-admission ≤ batch size × instances | One round trip per batch | Very high request rates per key; tolerates small overshoot |
| **Asynchronous aggregation** (count locally, sync periodically, enforce on synced totals) | Eventually consistent; bursts pass before sync | None on the request path | Long-window quotas (monthly API calls) where a brief overshoot is acceptable |
| **Edge/gateway-provided limiter** | Vendor-defined, often approximate across PoPs | None for the origin | First line of defence; combine with an exact application-level limit where needed |

Design rules:

- **Key design**: `rl:{policy}:{identity}`. Identity is the most specific authenticated principal available (API key → user → tenant); fall back to IP only for unauthenticated routes, taking the client address from the trusted proxy hop — never from a raw `X-Forwarded-For` value the client can set.
- **Hierarchy**: check tenant-level and user-level limits; reject if either is exhausted. Evaluate both before consuming, or accept that a request denied by the second has consumed from the first.
- **Cost-weighted limits**: charge expensive operations more than one unit (`cost` in the script) so a bulk export is not priced like a `GET`.
- **Failure policy is explicit per route**: when the limiter store is unreachable, general API traffic usually fails *open* with a conservative in-process fallback limiter, because an unavailable limiter should not become a full outage; authentication, password reset, and costly or abuse-sensitive operations fail *closed* (`R-232`, `R-068`). Keep limiter timeouts very short (tens of milliseconds) so a slow Redis does not add latency to every request.
- **Operate it**: the limiter Redis is infrastructure with its own capacity plan; do not share it with a cache configured to evict keys (an evicted limiter key silently resets a client's quota).
- **Outbound quotas** (staying under a third party's limit) use the same script as a client-side limiter, plus honouring the provider's `Retry-After`.

### 4.7 Load Shedding, Backpressure, and Graceful Degradation

**Load shedding (inbound).** A service has a concurrency at which throughput peaks; beyond it, latency rises and useful throughput falls. Enforce an in-flight cap near that point with the `Bulkhead` from §4.3 as middleware (small queue, short wait) and reply `503` + `Retry-After` when it rejects.

- Shed **before** doing work: after authentication and cheap validation, before database calls.
- Shed **by priority**: health checks and operator endpoints are never shed; then paying/interactive traffic; batch, background sync, and speculative prefetch go first. Carry a criticality marker on internal requests so downstream services can apply the same order.
- **Bound the wait, not only the length**: a request that waited longer than its remaining deadline should be dropped from the queue, not served. Under sustained overload, serving the newest waiting request first (LIFO) answers clients that are still listening.
- **Adaptive limits**: a static cap is wrong after every hardware or code change. Adaptive concurrency limiters adjust the cap from observed latency (increase while latency is flat, decrease multiplicatively when it rises). Use a maintained implementation; start static and measured if none is available.
- Autoscaling complements shedding — it takes minutes; shedding takes effect on the next request.

**Backpressure (pipelines and streams).** Make the producer feel the consumer's speed: bounded in-memory buffers that block or reject when full; pull-based consumption (the consumer requests N more items) rather than push; respect `write()`/drain signals on streams and sockets instead of buffering without limit; for queues, bound queue depth or age and slow or reject producers at the API when lag exceeds a threshold ([`background-jobs-queues.md`](background-jobs-queues.md) covers lag monitoring). An unbounded buffer is not backpressure; it is a delayed out-of-memory failure.

**Graceful degradation.** Decide per feature, in advance, in code:

| Dependency failure | Acceptable degraded behaviour | Not acceptable |
|---|---|---|
| Recommendations / personalization service | Static popular list or omit the module | Failing the page |
| Search engine | Explicit "search unavailable" or simplified database-backed search | Empty results presented as "no matches" |
| Cache | Serve from origin with tighter concurrency limits | Stampeding the database unprotected ([`caching-strategies.md`](caching-strategies.md)) |
| Feature-flag / config service | Last known good values from local cache | Defaulting all flags to on |
| Analytics / audit *telemetry* sink | Buffer bounded, drop oldest, count drops | Blocking the request |
| Authorization / policy engine | **Deny** (fail closed) | Allowing by default |
| Payment provider | Queue the intent, tell the user it is pending | Marking the order paid |

A fallback is a second code path that only runs during incidents: keep it simple, test it (§4.9), and emit a metric whenever it serves, or it will be broken when needed. Stale-on-error caching is the most reliable fallback because it exercises the same path as normal operation.

### 4.8 Graceful Shutdown and Health Probes

```ts
import type { Server } from 'node:http';
import type { Pool } from 'pg';
import type { Logger } from 'pino';
import { setTimeout as sleep } from 'node:timers/promises';

const READINESS_PROPAGATION_MS = 5_000;  // time for the load balancer / endpoints controller to stop routing here
const DRAIN_TIMEOUT_MS = 20_000;         // must fit, with the line above, inside the platform's termination grace period

let shuttingDown = false;
export const isShuttingDown = (): boolean => shuttingDown;

export function installGracefulShutdown(server: Server, db: Pool, logger: Logger): void {
  const shutdown = async (signal: string): Promise<void> => {
    if (shuttingDown) return;
    shuttingDown = true;                                   // 1. readiness now returns 503
    logger.info({ signal }, 'shutdown started: failing readiness');

    await sleep(READINESS_PROPAGATION_MS);                 // 2. keep serving while traffic is routed away

    const closed = new Promise<void>((resolve) => server.close(() => resolve())); // 3. stop accepting
    server.closeIdleConnections();                         //    drop idle keep-alive sockets
    const forced = sleep(DRAIN_TIMEOUT_MS).then(() => {    // 4. bounded wait for in-flight requests
      logger.warn('drain timeout reached: closing remaining connections');
      server.closeAllConnections();
    });
    await Promise.race([closed, forced]);

    await db.end();                                        // 5. release pools after requests finish
    logger.info('shutdown complete');
    process.exit(0);
  };

  for (const signal of ['SIGTERM', 'SIGINT'] as const) {
    process.once(signal, () => {
      shutdown(signal).catch((err: unknown) => {
        logger.error({ err }, 'shutdown failed');
        process.exit(1);
      });
    });
  }
}

/** Liveness: only "is this process able to make progress". No dependency checks. */
export function livenessHandler(): { status: number; body: { status: string } } {
  return { status: 200, body: { status: 'alive' } };
}

/** Readiness: can this instance serve traffic right now. */
export async function readinessHandler(db: Pool): Promise<{ status: number; body: { status: string } }> {
  if (shuttingDown) return { status: 503, body: { status: 'draining' } };
  try {
    await db.query({ text: 'SELECT 1', query_timeout: 500 });
    return { status: 200, body: { status: 'ready' } };
  } catch {
    return { status: 503, body: { status: 'dependency_unavailable' } };
  }
}
```

```yaml
# Kubernetes container spec fragment
terminationGracePeriodSeconds: 45        # > preStop + READINESS_PROPAGATION_MS + DRAIN_TIMEOUT_MS
containers:
  - name: api
    image: registry.example.com/api:1.0.0
    ports:
      - containerPort: 8080
    lifecycle:
      preStop:
        exec:
          command: ["sleep", "5"]        # covers endpoint-removal propagation before SIGTERM reaches the app
    startupProbe:                        # gives slow boots time without loosening liveness
      httpGet: { path: /healthz, port: 8080 }
      periodSeconds: 2
      failureThreshold: 30
    livenessProbe:                       # restart only when the process itself is stuck
      httpGet: { path: /healthz, port: 8080 }
      periodSeconds: 10
      timeoutSeconds: 2
      failureThreshold: 3
    readinessProbe:                      # remove from load balancing when it cannot serve
      httpGet: { path: /readyz, port: 8080 }
      periodSeconds: 5
      timeoutSeconds: 2
      failureThreshold: 2
```

Probe and shutdown rules:

- **Liveness never checks dependencies.** If the database is down, restarting every application pod does not fix the database; it adds a restart storm and cold caches to the incident. Liveness answers "is the event loop / request thread responsive".
- **Readiness checks only what this instance needs to serve**, with short timeouts. Be careful with shared dependencies: if every replica marks itself unready at once, the load balancer has no backends — for a shared hard dependency it is often better to stay ready and return fast errors (or degrade) than to remove the whole fleet. Never include optional dependencies in readiness.
- **Startup probe** covers warm-up (migrations check, cache priming, JIT) so liveness can stay strict.
- **Shutdown sequence**: stop being ready → keep serving while routing updates propagate → stop accepting → finish in-flight work within a bound → close pools → exit `0`. On Kubernetes, endpoint removal and `SIGTERM` happen concurrently, which is why the delay exists; the same idea applies to any load balancer with deregistration delay.
- **Long-lived connections** (WebSocket, SSE, HTTP/2, gRPC streams) do not end by themselves: send a going-away signal (`GOAWAY`, close frame, or an application-level reconnect hint) and let clients reconnect elsewhere with jitter.
- **Workers** stop fetching new jobs, finish or release the current one within the grace period, and rely on visibility timeouts for anything cut short.
- The whole sequence must fit inside the platform's termination grace period (30 seconds by default on Kubernetes) or the process is killed mid-drain.

### 4.9 Chaos and Fault-Injection Testing

Resilience code is exercised only by failure, so failure must be produced deliberately.

```python
import httpx
import pytest

from resilience import DeadlineExceeded, RetryBudget, RetryPolicy, request_with_retries

FAR_FUTURE = float("inf")


def client_returning(statuses: list[int], calls: list[httpx.Request]) -> httpx.Client:
    remaining = iter(statuses)

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(next(remaining))

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_transient_failure_is_retried_then_succeeds() -> None:
    calls: list[httpx.Request] = []
    client = client_returning([503, 200], calls)
    response = request_with_retries(
        client, "GET", "https://inventory.internal/items/1",
        deadline_monotonic=FAR_FUTURE, budget=RetryBudget(), sleep=lambda _delay: None,
    )
    assert response.status_code == 200
    assert len(calls) == 2


def test_post_without_idempotency_key_is_never_retried() -> None:
    calls: list[httpx.Request] = []
    client = client_returning([503, 200], calls)
    response = request_with_retries(
        client, "POST", "https://inventory.internal/reservations",
        deadline_monotonic=FAR_FUTURE, budget=RetryBudget(), sleep=lambda _delay: None,
    )
    assert response.status_code == 503
    assert len(calls) == 1


def test_exhausted_budget_stops_retries_during_an_outage() -> None:
    calls: list[httpx.Request] = []
    budget = RetryBudget(ratio=0.1, max_tokens=2.0)
    client = client_returning([503] * 50, calls)
    for _ in range(10):
        request_with_retries(
            client, "GET", "https://inventory.internal/items/1",
            deadline_monotonic=FAR_FUTURE, budget=budget,
            policy=RetryPolicy(max_attempts=3), sleep=lambda _delay: None,
        )
    # 10 first attempts + only the retries the budget could pay for (2 initial tokens + 10 * 0.1 deposited).
    assert len(calls) == 13


def test_expired_deadline_fails_without_calling_downstream() -> None:
    calls: list[httpx.Request] = []
    client = client_returning([200], calls)
    with pytest.raises(DeadlineExceeded):
        request_with_retries(
            client, "GET", "https://inventory.internal/items/1",
            deadline_monotonic=0.0, budget=RetryBudget(), sleep=lambda _delay: None,
        )
    assert calls == []
```

Layers of fault injection:

| Level | Technique | Verifies |
|---|---|---|
| Unit | Injected transports/clocks as above; fake timers for breaker cool-downs | Retry classification, budget arithmetic, breaker state machine, deadline math |
| Integration | A fault-injecting TCP proxy (Toxiproxy or similar) between the service and real dependencies in containers: added latency, connection resets, blackholes, bandwidth limits | Timeouts actually fire, pools recover after resets, fallbacks return the intended response |
| Rate limiter | Real Redis in a container; concurrent callers against one key; assert admitted count ≤ burst + rate × elapsed | Atomicity under concurrency (`R-093`), `Retry-After` accuracy, key expiry |
| System | Mesh- or platform-level fault injection (HTTP aborts/delays for a percentage of calls), instance termination, dependency failover, zone evacuation in staging or a controlled production experiment | Breakers open, shedding engages, alerts fire, the user-visible degradation matches the design |
| Deploy | Rolling restart under steady synthetic load | Zero failed requests during shutdown/drain |
| Load | Ramp beyond capacity | Goodput plateaus instead of collapsing; `503`s carry `Retry-After`; recovery after load drops is prompt |

Run experiments with a written hypothesis ("if the recommendations service adds 2 s latency, home-page p99 stays under 800 ms and the module is omitted"), a bounded blast radius, an abort condition, and a record of the result. Tests use injected clocks and predicates rather than real sleeps so they stay fast and deterministic.

---

## 5. Security & Performance Considerations

- **Rate limiting is an abuse control, not only a fairness tool**: login, registration, password reset, OTP verification, invite, and message-sending endpoints need limits keyed on more than one dimension (account, IP, device/target address), because attackers rotate whichever single key is used (`R-068`). Credential-stuffing defence needs per-account limits that do not let an attacker lock out a victim indefinitely — prefer step-up challenges and progressive delays to hard lockouts.
- **Identity for limiting must be trustworthy**: derive client IP from the proxy chain your infrastructure controls; an attacker-supplied forwarding header otherwise gives unlimited identities. Prefer authenticated principals.
- **Do not leak through limiter responses**: identical `429` behaviour whether or not an account exists.
- **Amplification inside the system**: a public request that fans out to N internal calls multiplies load; limit fan-out, bound batch sizes, and make internal services enforce their own limits rather than trusting callers.
- **Resource-exhaustion inputs**: bounds on body size, JSON depth, pagination size, regex and query complexity are part of overload protection — a single request can be a denial of service.
- **Limiter overhead**: one script call is a single round trip with O(1) work. Use a dedicated connection pool with a short timeout; do not pipeline it behind slow cache calls. For hot keys at very high rates, switch to leased tokens (§4.6).
- **Retries cost capacity**: provision for the budgeted retry overhead, and remember that timeouts set too low create retries that did not need to exist.
- **Breakers and fallbacks hide failures**: every open breaker, shed request, fallback served, retry, and budget exhaustion needs a metric with bounded-cardinality labels (dependency, route, policy — not user IDs), and alerts on sustained non-zero rates.
- **Shutdown and probes affect availability during every deploy**, which is far more frequent than incidents; verify zero-error rolling restarts continuously.
- **Timeout defaults in libraries are often infinite** (many HTTP clients and database drivers). Audit every client construction; wrap client creation in a shared factory that requires timeouts.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| HTTP/DB client with default (infinite) timeout | One hung dependency exhausts all workers | Explicit connect + request timeouts via a shared client factory |
| Same timeout at every layer | Outer layer gives up while inner retries continue; wasted work | Deadline propagation; inner budgets smaller than outer |
| Retrying at every layer | Multiplicative load during partial outages | Retry at one layer; pass errors through elsewhere |
| Fixed or un-jittered backoff | Synchronized retry waves | Exponential backoff with full jitter |
| Retrying non-idempotent calls or all `4xx` | Duplicate side effects; pointless load | Retry only idempotent/keyed operations and transient classes |
| Unlimited retries "until it works" | Permanent overload after a blip | Attempt cap + retry budget + circuit breaker |
| Breaker counting business errors (`404`, validation) | Breaker opens on healthy dependency | Count only timeouts, connection errors, `5xx` |
| One breaker/pool for all dependencies | A slow optional service blocks critical ones | Per-dependency breakers and bulkheads |
| Unbounded queue or buffer "to absorb spikes" | Latency grows without limit; OOM | Bounded queue + wait limit + rejection |
| Accepting all load and autoscaling as the only defence | Collapse during the minutes scaling takes | Concurrency-based shedding with `503` + `Retry-After` |
| `GET` counter then `SET` for rate limiting | Race admits bursts above the limit | Atomic script (GCRA) or single atomic command |
| In-memory limiter per replica for a contractual quota | Effective limit scales with replica count | Central atomic limiter or leased tokens |
| Client-supplied timestamp in the limiter script | Skewed or malicious clocks corrupt state | Server-side `TIME` |
| Fixed-window limit for burst-sensitive resources | Double burst at window boundary | Token bucket / GCRA / sliding window |
| `429` without `Retry-After` | Clients guess, usually too aggressively | Always include `Retry-After` |
| Using `429` for server overload or `503` for client quota | Clients apply the wrong backoff; monitoring misreads incidents | `429` = caller's quota; `503` = server capacity |
| Limiter failure mode left implicit | Limiter outage becomes full outage, or protection silently vanishes on sensitive routes | Explicit fail-open/closed per route with local fallback |
| Liveness probe that queries the database | Dependency blip restarts the fleet | Liveness = process only; dependencies in readiness (carefully) |
| Exiting immediately on `SIGTERM` | Dropped requests on every deploy | Fail readiness → wait → drain → close → exit |
| Untested fallback path | Fallback itself fails during the incident | Fault-injection tests; fallback-served metric |
| Fail-open on authorization or payment errors | Security or financial incident during an outage | Fail closed for security- and money-critical decisions |

---

## 7. Verification Checklist

- [ ] Every outbound HTTP, RPC, database, cache, and queue client is constructed with explicit connect and request timeouts; no library default is relied upon.
- [ ] Request deadlines are established at the edge, capped server-side, propagated to downstream calls, and checked before expensive work; abort signals reach drivers.
- [ ] Retries apply only to idempotent or idempotency-keyed operations and transient error classes, use exponential backoff with full jitter, cap attempts, honour `Retry-After`, and are limited by a retry budget.
- [ ] Exactly one layer retries a given call path.
- [ ] Each remote dependency has its own circuit breaker (counting only infrastructure failures) and its own concurrency bound or pool; state changes are logged and exported as metrics.
- [ ] All in-memory queues and buffers are bounded; overflow results in immediate rejection, not growth.
- [ ] The service sheds load with `503` + `Retry-After` at a measured concurrency limit, before expensive work, with a defined priority order.
- [ ] Each feature has a documented and tested degraded behaviour; security- and money-critical paths fail closed.
- [ ] Rate limiting is atomic (single script/command), uses the store's clock, keys on trustworthy identity, expires idle keys, and is verified under concurrency against a real Redis.
- [ ] Limits are enforced at the appropriate layers (edge, gateway, application), with cost weighting where operations differ in expense.
- [ ] `429` responses include `Retry-After` and documented rate-limit fields with stated units; `429` and `503` are used for their distinct meanings; error bodies use the standard problem envelope.
- [ ] Limiter-store failure behaviour (fail open with local fallback vs fail closed) is explicit per route and tested.
- [ ] `/healthz` checks only process health; `/readyz` reflects ability to serve and returns `503` during shutdown; a startup probe covers warm-up.
- [ ] `SIGTERM` triggers readiness failure, a propagation delay, bounded draining of in-flight requests and long-lived connections, pool closure, and exit `0`, all within the termination grace period; a rolling restart under load produces zero failed requests.
- [ ] Fault-injection tests (latency, resets, blackholes, dependency outage) and an overload test run regularly, each with a stated hypothesis and recorded outcome.
- [ ] Metrics and alerts exist for timeouts, retries, budget exhaustion, breaker state, shed requests, rate-limited requests, and fallbacks served, with bounded label cardinality.

<!-- devskill:eof path=sections/backend/resilience-rate-limiting.md read-check=d389a8 -->
