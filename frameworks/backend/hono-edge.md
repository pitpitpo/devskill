# 🔥 Hono & Edge Runtime Production Standard (`hono-edge.md`)

> **Capability Focus**: Modern Hono on Web-Standard Runtimes (Cloudflare Workers, Bun, Deno, Node.js, AWS Lambda — Chained Typed RPC, Strict Schema Validation, Middleware)  
> **Version Policy**: Evergreen guide — resolve Hono, TypeScript, and runtime versions from `package.json` / `wrangler.toml` or verify current official stable releases (`R-281`, `R-282`).  
> **Tooling Stack**: Strict TypeScript, Zod / Valibot (`@hono/zod-validator`), Typed RPC (`hono/client`), Vitest (`@cloudflare/vitest-pool-workers`), Wrangler  
> **Classification**: Ultra-Low-Latency Edge APIs, BFFs, Serverless Microservices & End-to-End Type-Safe RPC  
> **Applicability**: Full-Stack TypeScript Engineers, Edge Platform Architects, API Developers  
> **Prerequisites**: Web Fetch API (`Request`/`Response`), TypeScript Strict Mode (`../../languages/typescript.md`), Stateless Edge Constraints  

---

## 1. Title, Metadata & Scope

Hono is the de facto 2026 Web-Standard TypeScript web framework—zero external dependencies, ~14 KB footprint, RegExpRouter/TrieRouter sub-millisecond dispatch, built-in middleware, and end-to-end compile-time RPC typing (`hc<AppType>`) across Cloudflare Workers, Bun, Deno, and Node.js. Despite its simplicity, edge Hono services commonly fail in production due to five runtime-specific traps:
1. **Breaking Chained Type Inference**: Calling `app.get(...)` as separate statements instead of chained routes (`const routes = new Hono().get(...).post(...)`) destroys `typeof routes` inference for `hc<AppType>` RPC clients.
2. **Using Node-Only APIs or Unbounded Global State on Edge Isolates**: Relying on `fs`, `Buffer`, or mutable module-level Maps leaks state between requests on the same isolate or crashes on Cloudflare Workers/Deno.
3. **Database Connection Exhaustion from Serverless/Edge**: Opening raw TCP Postgres connections per Worker invocation exhausts database max connections instantly (requires Hyperdrive, Neon/Supabase HTTP/WebSocket drivers, or PgBouncer).
4. **Missing `executionCtx.waitUntil()` for Background Work**: Firing unawaited promises (`fetch(webhookUrl)`) without `c.executionCtx.waitUntil(...)` terminates the work the microsecond the HTTP `Response` flushes.
5. **Permissive CORS & Missing Edge Rate Limiting**: Leaving `cors()` with default `*` origin on authenticated routes or omitting Durable Object / KV / Upstash rate limiters exposes edge endpoints to credential abuse and billing spikes.

This standard defines end-to-end production Hono v4+ engineering across Edge and Bun/Node runtimes.

---

## 2. Core Philosophy & Golden Rules

> **"Web Standards Only, Chain Routes for End-to-End Typed RPC, Validate Every Boundary with Zod/Valibot, and Treat Every Isolate as Stateless and Ephemeral."**

1. **Web-Standard Primitives First**: Use standard `Request`, `Response`, `Web Crypto API` (`crypto.subtle`), `URL`, and `AbortSignal.timeout(...)` so your service stays portable across Cloudflare Workers, Bun, Deno, and Node.js.
2. **Typed Bindings & Context Variables (`Env`)**: Always parameterize `new Hono<{ Bindings: Bindings; Variables: Variables }>()`—never access `process.env` directly inside Worker handlers.
3. **Chain Route Registrations for Typed RPC**: Export `export type AppType = typeof routes` from chained route trees so frontend/SDK callers get zero-codegen compile-time type safety via `hc<AppType>()`.
4. **Strict Boundary Validation + RFC 9457 Errors**: Validate `json`, `query`, `param`, and `header` inputs with `@hono/zod-validator` (or Valibot) and normalize all failures in `app.onError()` using RFC 9457 `application/problem+json`.
5. **Respect Edge Execution Budgets**: Keep CPU per request under budget, pool DB traffic via Hyperdrive/HTTP drivers, and wrap post-response telemetry/webhooks in `c.executionCtx.waitUntil(...)`.

---

## 3. Architecture & Edge Request Pipeline

```
                Hono v4 Web-Standard Edge Pipeline
┌──────────────────────────────────────────────────────────────────┐
│ Client / Frontend (Typed `hc<AppType>` RPC or REST Consumer)     │
└───────────────────────────────┬──────────────────────────────────┘
                                ▼
┌──────────────────────────────────────────────────────────────────┐
│ Edge PoP Isolate (Cloudflare Workers / Bun / Deno)               │
│  ├─ 1. requestId() + secureHeaders() + strict cors()             │
│  ├─ 2. Edge Rate Limiter (Durable Object / Valkey / Upstash)     │
│  ├─ 3. Auth Middleware (WebCrypto JWT JWKS / Session Cookie)     │
│  ├─ 4. @hono/zod-validator (json / query / param strict parse)   │
│  ├─ 5. Pure Service Layer (Hyperdrive PG / D1 / KV / R2)         │
│  └─ 6. app.onError() → RFC 9457 JSON + executionCtx.waitUntil()  │
└──────────────────────────────────────────────────────────────────┘
```

---

## 4. Concrete Production Code & Patterns

### 4.1 Typed Bindings, Security Middleware & RFC 9457 Error Handler (`src/app.ts`)

```ts
import { Hono } from 'hono';
import { cors } from 'hono/cors';
import { requestId } from 'hono/request-id';
import { secureHeaders } from 'hono/secure-headers';
import { timeout } from 'hono/timeout';
import { HTTPException } from 'hono/http-exception';
import { invoiceRoutes } from './routes/invoices';

export type Bindings = {
  DATABASE_URL: string;
  JWT_ISSUER: string;
  ALLOWED_ORIGINS: string;
  RATE_LIMIT_KV: KVNamespace;
};

export type Variables = {
  requestId: string;
  tenantId: string;
  userId: string;
};

export type AppEnv = {
  Bindings: Bindings;
  Variables: Variables;
};

const app = new Hono<AppEnv>();

app.use('*', requestId());
app.use('*', secureHeaders());
app.use('/api/*', timeout(10_000));
app.use('/api/*', async (c, next) => {
  const allowed = c.env.ALLOWED_ORIGINS.split(',').map((o) => o.trim());
  const middleware = cors({
    origin: (origin) => (allowed.includes(origin) ? origin : ''),
    allowMethods: ['GET', 'POST', 'PATCH', 'DELETE', 'OPTIONS'],
    allowHeaders: ['Authorization', 'Content-Type', 'Idempotency-Key'],
    credentials: true,
    maxAge: 600,
  });
  return middleware(c, next);
});

app.onError((err, c) => {
  const reqId = c.get('requestId');
  if (err instanceof HTTPException) {
    return c.json(
      {
        type: 'about:blank',
        title: err.message,
        status: err.status,
        requestId: reqId,
      },
      err.status,
      { 'Content-Type': 'application/problem+json' }
    );
  }

  console.error(JSON.stringify({ level: 'error', requestId: reqId, message: err.message }));
  return c.json(
    {
      type: 'about:blank',
      title: 'Internal Server Error',
      status: 500,
      requestId: reqId,
    },
    500,
    { 'Content-Type': 'application/problem+json' }
  );
});

// Chain `.route(...)` so `typeof routes` preserves full RPC type inference
const routes = app
  .get('/health', (c) => c.json({ status: 'ok' }))
  .route('/api/v1/invoices', invoiceRoutes);

export type AppType = typeof routes;
export default app;
```

### 4.2 Chained Validated Route Module (`src/routes/invoices.ts`)

```ts
import { Hono } from 'hono';
import { zValidator } from '@hono/zod-validator';
import { z } from 'zod';
import type { AppEnv } from '../app';
import { requireAuth } from '../middleware/auth';

const createInvoiceSchema = z.object({
  customerId: z.string().uuid(),
  amountMinor: z.number().int().positive().max(100_000_000),
  currency: z.enum(['USD', 'EUR', 'GBP']),
});

export const invoiceRoutes = new Hono<AppEnv>()
  .use('*', requireAuth)
  .post(
    '/',
    zValidator('json', createInvoiceSchema, (result, c) => {
      if (!result.success) {
        return c.json(
          {
            type: 'https://api.acme.dev/problems/validation',
            title: 'Validation Failed',
            status: 422,
            errors: result.error.flatten().fieldErrors,
          },
          422,
          { 'Content-Type': 'application/problem+json' }
        );
      }
    }),
    async (c) => {
      const input = c.req.valid('json');
      const tenantId = c.get('tenantId');

      const invoice = {
        id: crypto.randomUUID(),
        tenantId,
        customerId: input.customerId,
        amountMinor: input.amountMinor,
        currency: input.currency,
        createdAt: new Date().toISOString(),
      };

      // Non-blocking audit emission survives response flush on Workers
      c.executionCtx?.waitUntil(
        Promise.resolve().then(() => {
          console.log(JSON.stringify({ event: 'invoice.created', tenantId, invoiceId: invoice.id }));
        })
      );

      return c.json({ data: invoice }, 201);
    }
  );
```

### 4.3 End-to-End Type-Safe RPC Client (`hc<AppType>`) & Vitest Verification

```ts
// Frontend / SDK consumer — zero GraphQL/OpenAPI codegen needed
import { hc } from 'hono/client';
import type { AppType } from '../server/src/app';

export function createApiClient(baseUrl: string, token: string) {
  return hc<AppType>(baseUrl, {
    headers: { Authorization: `Bearer ${token}` },
  });
}

// Usage: fully type-checked path, payload, status, and response JSON!
// const res = await client.api.v1.invoices.$post({
//   json: { customerId: '...', amountMinor: 2500, currency: 'USD' },
// });
```

```ts
// tests/invoices.test.ts — fast zero-network in-process execution via app.request()
import { describe, expect, it } from 'vitest';
import app from '../src/app';

describe('POST /api/v1/invoices', () => {
  it('returns 422 Problem Details on negative amount', async () => {
    const res = await app.request(
      '/api/v1/invoices',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: 'Bearer test-valid-token',
        },
        body: JSON.stringify({
          customerId: '550e8400-e29b-41d4-a716-446655440000',
          amountMinor: -10,
          currency: 'USD',
        }),
      },
      {
        DATABASE_URL: 'postgres://test',
        JWT_ISSUER: 'https://auth.test',
        ALLOWED_ORIGINS: 'https://app.test',
      } as never
    );

    expect(res.status).toBe(422);
    expect(res.headers.get('content-type')).toContain('application/problem+json');
  });
});
```

---

## 5. Security & Performance Considerations

- **Web Crypto JWT Verification**: Use `jose` (Web Crypto compliant) or `hono/jwt` with explicit `alg` allowlists (e.g., `RS256` / `ES256` / `EdDSA` via JWKS) and verify `iss`, `aud`, and `exp`. Never accept `alg: none` or unsigned tokens.
- **Database Pooling on Edge**: Use Cloudflare Hyperdrive, Neon serverless driver, or HTTP/WebSocket SQL adapters—never open unpooled raw TCP sockets per request.
- **Body Size & Timeout Guards**: Apply `bodyLimit({ maxSize: 1024 * 1024 })` (`hono/body-limit`) and `timeout(...)` (`hono/timeout`) on all mutation endpoints to prevent slowloris and memory-exhaustion DoS.
- **Zero Isolate State Leakage**: Never store request-scoped user/tenant data or mutable caches in module-global variables unless explicitly keyed by `tenantId` with strict TTL and size bounds.
- **Streaming & SSE**: Use `streamSSE(c, async (stream) => { ... })` from `hono/streaming` for real-time AI token streaming and event feeds with `stream.onAbort(...)` cleanup.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| `app.get(...); app.post(...);` unchained | Breaks `hc<AppType>` RPC type inference | Chain `const routes = app.get(...).post(...).route(...)` |
| `cors()` with default `*` + `credentials: true` | Cross-origin credential theft / browser rejection | Explicit allowlist from `c.env.ALLOWED_ORIGINS` |
| Unawaited `fetch()` for webhooks/telemetry | Edge runtime kills promise immediately after response | Wrap in `c.executionCtx.waitUntil(...)` |
| Reading `process.env` inside Worker handlers | Undefined on Cloudflare Workers / Deno | Read typed `c.env` bindings via `AppEnv` |
| Passing raw `c.req.json()` without schema | Untrusted types & mass-assignment vulnerabilities | `@hono/zod-validator` + `c.req.valid('json')` |
| Unbounded request body parsing | Edge isolate OOM crash (128MB limit) | Apply `hono/body-limit` middleware |

---

## 7. Verification Checklist

- [ ] `AppEnv` strictly types all `Bindings` and `Variables` with zero `any`.
- [ ] `secureHeaders()`, `requestId()`, `timeout()`, `bodyLimit()`, and allowlisted `cors()` are registered globally.
- [ ] Every mutation route validates input via `@hono/zod-validator` (or Valibot) and returns RFC 9457 `application/problem+json` on failure.
- [ ] Routes are chained and `export type AppType` compiles cleanly with `hc<AppType>` consumers.
- [ ] Post-response tasks use `c.executionCtx.waitUntil(...)` and SSE streams handle `stream.onAbort(...)`.
- [ ] `tsc --noEmit` and `vitest run` pass with 0 errors using `app.request()` / Workers pool tests.

<!-- devskill:eof path=frameworks/backend/hono-edge.md read-check=86dd6c -->
