# ⚡ Real-Time Systems: WebSockets, SSE & Streaming (`realtime-websockets-sse.md`)

> **Capability Focus**: WebSockets (RFC 6455), Server-Sent Events (SSE), gRPC Bidirectional Streaming, Redis/Valkey Pub/Sub & NATS JetStream  
> **Version Policy**: Evergreen standard — verify exact broker/runtime versions from project manifests or official docs (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting Real-Time & Event-Driven Backend Architecture  
> **Applicability**: Backend Engineers, Distributed Systems Architects, Frontend Real-Time Engineers  
> **Governing Rules**: **R-060**, **R-062**, **R-090**, **R-232**  
> **Prerequisites**: Async I/O Event Loops, Load Balancing & Sticky Sessions, Exponential Backoff with Jitter  

---

## 1. Title, Metadata & Scope

Real-time updates power live dashboards, collaborative editors, AI token streaming, notifications, and trading feeds. Because long-lived connections invert the traditional stateless request/response assumptions of HTTP servers, teams repeatedly hit five catastrophic production failures:
1. **Choosing WebSockets When SSE Suffices**: Deploying stateful bidirectional WebSockets through finicky corporate proxies just to push one-way server notifications or LLM streams.
2. **Thundering Herd Reconnection Storms**: After a server deploy or brief network blip, 100,000 clients reconnect simultaneously at `t = 1s`, DDoSing the auth and database layers.
3. **Slow Consumer OOM Crashes**: Buffering outbound frames indefinitely for stalled mobile clients exhausts server RAM and kills the entire gateway pod.
4. **Broken Horizontal Scaling**: Holding socket rooms in single-instance process memory fails silently the moment Kubernetes scales replicas from 1 to 2.
5. **Unauthenticated / Unbounded Sockets**: Checking auth only on initial handshake without revoking expired sessions, skipping `Origin` checks (Cross-Site WebSocket Hijacking), or omitting per-connection message rate limits.

This standard defines end-to-end production architecture for choosing, scaling, securing, and testing SSE, WebSockets, and gRPC streaming systems.

---

## 2. Core Philosophy & Golden Rules

> **"Default to SSE for Server-to-Client Streams; Reserve WebSockets for True Low-Latency Bidirectional Traffic; Bound Every Buffer; Jitter Every Reconnect; Fan Out Through a Shared Broker."**

1. **Protocol Selection Discipline**: Use **SSE (`text/event-stream`)** for one-way server push (AI token streaming, live feeds, notifications, build logs). Use **WebSockets** only when true full-duplex sub-100ms client-to-server messaging is required (collaborative CRDTs, chat, multiplayer). Use **gRPC Streaming** for internal service-to-service binary streams.
2. **Bounded Per-Connection Send Queues (Backpressure)**: Every socket MUST have a finite outbound buffer (e.g., max 64–256 messages or 512 KB). If a slow consumer fills its queue, drop/coalesce non-critical frames or disconnect with close code `1008`/`4008` so one slow client never OOMs the node.
3. **Stateless Gateway + Shared Pub/Sub Backplane**: Never assume publisher and subscriber live on the same pod. Fan out events horizontally via **Redis/Valkey Pub/Sub** (ephemeral) or **NATS JetStream / Redis Streams** (durable replay via `Last-Event-ID`).
4. **Heartbeats + Full-Jitter Exponential Backoff**: Implement server-initiated pings (every 15–30s) with dead-peer eviction, and client reconnect delays using `random(0, min(cap, base * 2^attempt))`.
5. **Secure Handshakes & Strict Input Validation**: Validate `Origin` header, authenticate via short-lived single-use ticket or `HttpOnly` cookie (never put long-lived Bearer JWTs in query strings that get logged by proxies!), enforce max payload size, and validate every inbound frame with a strict schema (Zod/Pydantic/Protobuf).

---

## 3. Architecture & Horizontal Fan-Out Topology

```
                  Horizontally Scaled Real-Time Architecture
┌───────────────┐       ┌───────────────┐       ┌───────────────┐
│ Client A (WS) │       │ Client B (SSE)│       │ Client C (WS) │
└───────┬───────┘       └───────┬───────┘       └───────┬───────┘
        │                       │                       │
        ▼                       ▼                       ▼
┌────────────────────────────────────────────────────────────────┐
│ L7 Load Balancer (Envoy / NGINX / ALB — HTTP/2 + WS Upgrade)   │
└───────────────┬───────────────────────────────┬────────────────┘
                ▼                               ▼
┌──────────────────────────────┐  ┌──────────────────────────────┐
│ Realtime Gateway Pod 1       │  │ Realtime Gateway Pod 2       │
│ ├─ Auth & Origin Check       │  │ ├─ Auth & Origin Check       │
│ ├─ Per-Conn Rate Limiter     │  │ ├─ Per-Conn Rate Limiter     │
│ ├─ Bounded Send Ring Buffer  │  │ ├─ Bounded Send Ring Buffer  │
│ └─ Heartbeat / Ping Timer    │  │ └─ Heartbeat / Ping Timer    │
└──────────────┬───────────────┘  └──────────────┬───────────────┘
               └──────────────┬──────────────────┘
                              ▼
┌────────────────────────────────────────────────────────────────┐
│ Distributed Backplane (NATS JetStream / Redis Streams / Valkey)│
│ └─ Topic/Channel Fan-Out + Durable Replay by Event Sequence ID │
└────────────────────────────────────────────────────────────────┘
```

### Protocol Decision Matrix

| Capability | Server-Sent Events (SSE) | WebSockets (RFC 6455) | gRPC Streaming |
|---|---|---|---|
| **Direction** | Server → Client (mutations via HTTP POST) | Full-duplex bidirectional | Unary / Server / Client / Bidi |
| **Multiplexing over HTTP/2** | Yes (1 TCP connection for many streams) | Requires RFC 8441 or separate TCP | Native HTTP/2 streams |
| **Auto-Reconnect & Replay** | Built-in (`EventSource` + `Last-Event-ID`) | Manual client implementation | Built-in channel backoff |
| **Firewall / Proxy Traversal** | Excellent (standard HTTP) | Occasional corporate proxy blocks | Internal / Envoy gRPC-Web |
| **Binary Frames** | UTF-8 text only (Base64 for binary) | Native binary (`ArrayBuffer`) | Native Protobuf binary |

---

## 4. Concrete Production Code & Patterns

### 4.1 Production SSE Endpoint with Heartbeat, `Last-Event-ID` Replay & Abort Cleanup (TypeScript)

```ts
export async function handleOrderEventsSSE(request: Request, tenantId: string): Promise<Response> {
  const lastEventId = request.headers.get('Last-Event-ID');
  const encoder = new TextEncoder();

  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      let closed = false;
      const safeEnqueue = (chunk: string) => {
        if (!closed) controller.enqueue(encoder.encode(chunk));
      };

      // 1. Replay missed events since Last-Event-ID (bounded window)
      if (lastEventId) {
        const missed = await eventStore.readAfter(tenantId, lastEventId, { limit: 100 });
        for (const evt of missed) {
          safeEnqueue(`id: ${evt.id}\nevent: ${evt.type}\ndata: ${JSON.stringify(evt.payload)}\n\n`);
        }
      }

      // 2. Subscribe to live broker channel
      const unsubscribe = await broker.subscribe(`tenant:${tenantId}:orders`, (evt) => {
        safeEnqueue(`id: ${evt.id}\nevent: ${evt.type}\ndata: ${JSON.stringify(evt.payload)}\n\n`);
      });

      // 3. Heartbeat comment every 20s prevents idle proxy timeouts (ALB/NGINX 60s default)
      const heartbeat = setInterval(() => safeEnqueue(': ping\n\n'), 20_000);

      // 4. Deterministic cleanup on client disconnect
      request.signal.addEventListener('abort', () => {
        closed = true;
        clearInterval(heartbeat);
        void unsubscribe();
        try {
          controller.close();
        } catch {
          // Stream already closed
        }
      });
    },
  });

  return new Response(stream, {
    headers: {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-cache, no-transform',
      'X-Accel-Buffering': 'no', // Critical: disables NGINX response buffering!
      Connection: 'keep-alive',
    },
  });
}
```

### 4.2 Bounded WebSocket Client Reconnection with Full Jitter

```ts
export function computeReconnectDelayMs(
  attempt: number,
  baseMs = 500,
  maxMs = 30_000
): number {
  const exponential = Math.min(maxMs, baseMs * Math.pow(2, Math.min(attempt, 10)));
  // Full jitter spreads 100k reconnecting clients uniformly across [0, exponential]
  return Math.floor(Math.random() * exponential);
}
```

### 4.3 WebSocket Short-Lived Ticket Auth (Zero JWTs in Access Logs)

```ts
// Step 1: Client calls authenticated POST /api/v1/ws-ticket (Bearer header / HttpOnly cookie)
// Server stores random 32-byte single-use ticket in Valkey/Redis with 30s TTL:
//   SET ws_ticket:<hash> '{"userId":"...","tenantId":"..."}' EX 30
// Step 2: Client opens wss://api.example.com/ws?ticket=<opaque-one-time-token>
// Step 3: Server atomically consumes ticket via `GETDEL ws_ticket:<hash>` + verifies `Origin`!
```

---

## 5. Security & Performance Considerations

- **Cross-Site WebSocket Hijacking (CSWSH)**: Browsers do NOT enforce CORS preflight on WebSocket upgrades and WILL attach cookies automatically. Always strictly validate the `Origin` header against an exact allowlist during handshake.
- **Reverse Proxy Buffering & Timeouts**: For SSE behind NGINX/Envoy, disable proxy buffering (`X-Accel-Buffering: no`) and raise `proxy_read_timeout` above the heartbeat interval (e.g., 90s timeout with 20s heartbeat).
- **Graceful Rolling Deployments**: On `SIGTERM`, stop accepting new upgrades, broadcast a `reconnect` control frame with a randomized jitter window (`0..15s`) so clients drain smoothly onto new pods before process exit.
- **Per-Connection Quotas**: Enforce max concurrent connections per user/tenant, max frame size (e.g., 64 KB), and token-bucket message rate limiting per socket.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| Putting JWT in `wss://...?token=eyJ...` | Leaks long-lived credentials into proxy/LB access logs | Single-use 30s `GETDEL` ticket or `HttpOnly` cookie + `Origin` check |
| Fixed `setTimeout(reconnect, 1000)` | Thundering herd DDoS after server restart | Exponential backoff with full jitter |
| Unbounded `ws.send()` without `bufferedAmount` check | Slow clients trigger gateway pod OOM | Check `bufferedAmount` / bounded queue; drop or close slow consumers |
| Missing `X-Accel-Buffering: no` on SSE | NGINX buffers events; client sees nothing until timeout | Set `X-Accel-Buffering: no` + `Cache-Control: no-cache, no-transform` |
| Storing rooms in in-memory `Map` only | Multi-replica deployments silently drop cross-pod events | Fan out via Valkey/Redis Pub/Sub or NATS JetStream |
| Ignoring `request.signal` / `close` events | Leaks Redis subscriptions and timers forever | Tear down intervals & broker subscriptions in `abort`/`close` |

---

## 7. Verification Checklist

- [ ] Protocol choice justified: SSE for server→client push, WebSockets only for bidirectional low-latency traffic.
- [ ] WebSocket handshakes validate `Origin` allowlist and authenticate without logging long-lived JWTs in URLs.
- [ ] Every inbound WS message is size-bounded, rate-limited, and parsed through a strict schema.
- [ ] Outbound per-connection queues are strictly bounded with slow-consumer eviction.
- [ ] Server sends heartbeats (`<= 25s`), cleans up subscriptions on disconnect, and handles `SIGTERM` drain gracefully.
- [ ] Client reconnection implements exponential backoff with full jitter and replays missed events via `Last-Event-ID` / sequence cursor.
- [ ] Multi-replica fan-out verified across >= 2 gateway instances connected via Redis/Valkey or NATS.

<!-- devskill:eof path=sections/backend/realtime-websockets-sse.md read-check=7e196d -->
