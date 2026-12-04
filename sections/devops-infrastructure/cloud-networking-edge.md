# 🌐 Cloud Networking, Edge & Zero-Trust Mesh (`cloud-networking-edge.md`)

> **Capability Focus**: Modern TLS / HTTP/3 (QUIC), mTLS (SPIFFE/SPIRE), Envoy / NGINX / Caddy Reverse Proxies, CDN Edge Caching, WAF & Zero-Trust Egress  
> **Version Policy**: Evergreen standard — verify current proxy, Gateway API, and TLS cipher recommendations dynamically (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting DevOps, Edge & Infrastructure Networking Standard  
> **Applicability**: SREs, Platform Engineers, Cloud Architects, Security Engineers  
> **Governing Rules**: **R-060**, **R-065**, **R-090**, **R-232**  
> **Prerequisites**: TCP/TLS Handshakes, DNS Records & TTLs, HTTP Caching Headers (`Cache-Control`, `Vary`, `ETag`), Kubernetes Ingress/Gateway API  

---

## 1. Title, Metadata & Scope

Even impeccably written application code fails in production if the network edge, TLS configuration, proxy timeouts, CDN caching, or east-west service boundaries are misconfigured. Common production networking incidents include:
1. **CDN Private Data Cache Poisoning**: Caching personalized responses (`Authorization` / `Set-Cookie`) at the edge CDN because `Cache-Control: private, no-store` or `Vary` was omitted—exposing User A's account to User B.
2. **Mismatched Timeout Cascades**: Load balancer idle timeout (`60s`) shorter than upstream keep-alive (`65s`), producing mysterious intermittent HTTP `502 Bad Gateway` errors under load.
3. **Flat Internal VPCs (Zero East-West Isolation)**: Allowing compromised edge containers unrestricted egress to cloud metadata endpoints (`169.254.169.254`), internal admin APIs, or production databases.
4. **SSRF & Unvalidated Proxy Forwarding**: Trusting spoofable `X-Forwarded-For` headers from untrusted clients (bypassing IP rate limits) or allowing outbound HTTP fetches to private RFC 1918 / link-local ranges.
5. **TLS / Certificate Expiry Outages**: Manual TLS cert renewals expiring at 03:00 UTC or weak TLS 1.0/1.1 cipher suites failing compliance scans.

This standard defines end-to-end cloud networking, edge caching, reverse-proxy hardening, rate limiting, and zero-trust mesh practices.

---

## 2. Core Philosophy & Golden Rules

> **"Encrypt Every Hop (TLS 1.3 / mTLS), Explicitly Classify Every Response's Cacheability, Align Proxy Timeouts Strictly Upstream-Longer-Than-Downstream, and Deny All Egress by Default."**

1. **Automated TLS 1.3 Everywhere**: Enforce TLS 1.3 (TLS 1.2 minimum with AEAD ciphers only), HSTS (`max-age=63072000; includeSubDomains; preload`), and automated certificate lifecycle via ACME / `cert-manager`. Never rely on manual cert renewal.
2. **Zero-Trust East-West & Egress Deny-by-Default**: Enforce Kubernetes `NetworkPolicy` / Cilium / Envoy mTLS (SPIFFE) so pods can only talk to explicitly declared dependencies. Block cloud metadata (`169.254.169.254`) via IMDSv2 + egress rules.
3. **Explicit Edge Cache Discipline**: Authenticated or user-specific responses MUST emit `Cache-Control: private, no-store`. Public cacheable assets MUST use content-hashed URLs (`immutable, max-age=31536000`) or `s-maxage` + `stale-while-revalidate` + explicit `Vary`.
4. **Aligned Keep-Alive & Timeout Budgets**: Upstream server `keepAliveTimeout` MUST be **strictly greater** than the downstream LB/CDN idle timeout (e.g., ALB idle `60s` → app keep-alive `65s`, headers timeout `66s`) to eliminate race-condition `502`s.
5. **Trusted Proxy Boundaries Only**: Never trust `X-Forwarded-For` / `X-Real-IP` unless stripped and re-injected by your controlled edge proxy/LB; configure explicit `trustedProxies` CIDR ranges.

---

## 3. Architecture & End-to-End Traffic Path

```
                     Defense-in-Depth Cloud Traffic Path
┌──────────────────────────────────────────────────────────────────────┐
│ 1. Global Anycast DNS + Edge CDN / WAF (Cloudflare / CloudFront)     │
│    ├─ DDoS L3/L4/L7 mitigation + Bot/WAF ruleset + TLS 1.3 / HTTP/3  │
│    ├─ Static / Public SWR Cache (`s-maxage`, `stale-while-revalidate`)│
│    └─ Edge Token-Bucket Rate Limiting (by IP + API key + ASN)        │
└──────────────────────────────────┬───────────────────────────────────┘
                                   │ Origin mTLS / Private Link (No public bypass!)
                                   ▼
┌──────────────────────────────────────────────────────────────────────┐
│ 2. Ingress / Gateway API (Envoy / NGINX / Caddy)                     │
│    ├─ Strips spoofed X-Forwarded-* headers; injects X-Request-ID     │
│    ├─ Enforces max body size, request timeouts, circuit breakers     │
│    └─ Routes via Kubernetes Gateway API (`HTTPRoute`)                │
└──────────────────────────────────┬───────────────────────────────────┘
                                   │ East-West mTLS (Cilium / Istio Ambient / Linkerd)
                                   ▼
┌──────────────────────────────────────────────────────────────────────┐
│ 3. Private Subnet Workloads (Default-Deny NetworkPolicy)             │
│    ├─ App Keep-Alive (65s) > LB Idle Timeout (60s)                   │
│    └─ Egress Proxy / Allowlist (Blocks RFC 1918 & 169.254.169.254)   │
└──────────────────────────────────────────────────────────────────────┘
```

---

## 4. Concrete Production Configurations & Patterns

### 4.1 Hardened NGINX / Reverse Proxy Edge Configuration

```nginx
# /etc/nginx/conf.d/api-gateway.conf
limit_req_zone $binary_remote_addr zone=api_per_ip:20m rate=20r/s;
limit_conn_zone $binary_remote_addr zone=conn_per_ip:10m;

upstream app_backend {
    server 10.0.12.10:8080 max_fails=3 fail_timeout=15s;
    server 10.0.12.11:8080 max_fails=3 fail_timeout=15s;
    keepalive 64;
    keepalive_timeout 55s; # Strictly < backend keep-alive (65s) to prevent 502 races
}

server {
    listen 443 ssl;
    listen [::]:443 ssl;
    http2 on;
    server_name api.example.com;

    ssl_protocols TLSv1.3 TLSv1.2;
    ssl_prefer_server_ciphers off;
    ssl_session_tickets off;

    # Security Headers
    add_header Strict-Transport-Security "max-age=63072000; includeSubDomains; preload" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    server_tokens off;

    client_max_body_size 2m;
    client_body_timeout 10s;
    client_header_timeout 10s;

    location /api/ {
        limit_req zone=api_per_ip burst=40 nodelay;
        limit_conn conn_per_ip 30;

        proxy_pass http://app_backend;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Request-ID $request_id;

        proxy_connect_timeout 3s;
        proxy_send_timeout 15s;
        proxy_read_timeout 30s;
    }
}
```

### 4.2 Kubernetes Default-Deny Zero-Trust `NetworkPolicy`

```yaml
# k8s/network-policy-zero-trust.yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny-all
  namespace: production
spec:
  podSelector: {}
  policyTypes:
    - Ingress
    - Egress
---
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: api-allow-explicit-deps
  namespace: production
spec:
  podSelector:
    matchLabels:
      app: billing-api
  policyTypes:
    - Ingress
    - Egress
  ingress:
    - from:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: ingress-gateway
      ports:
        - protocol: TCP
          port: 8080
  egress:
    - to:
        - podSelector:
            matchLabels:
              app: pgbouncer
      ports:
        - protocol: TCP
          port: 6432
    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: kube-system
          podSelector:
            matchLabels:
              k8s-app: kube-dns
      ports:
        - protocol: UDP
          port: 53
```

### 4.3 Cache-Control Header Decision Table

| Resource Class | Exact `Cache-Control` Header | Notes |
|---|---|---|
| Authenticated API / User PII | `private, no-store` | Never stored in shared CDN or browser disk |
| Content-Hashed Static Assets (`app.9f3a1c.js`) | `public, max-age=31536000, immutable` | Safe to cache forever; filename changes on edit |
| Public Semi-Dynamic API / Catalog | `public, max-age=0, s-maxage=60, stale-while-revalidate=300` | Edge caches 60s, serves stale while refreshing |
| HTML Document Shell | `public, max-age=0, must-revalidate` | Always revalidates ETag/Last-Modified |

---

## 5. Security & Performance Considerations

- **Origin Cloaking (Prevent CDN/WAF Bypass)**: Restrict origin load balancers via security groups, PrivateLink, or Cloudflare Authenticated Origin Pulls (mTLS) so attackers cannot hit origin IPs directly and bypass WAF/rate limits.
- **DNS Failover & TTL Discipline**: Keep production record TTLs at `60s–300s` (never 24h) before migrations so DNS failover converges quickly, and enable DNSSEC + CAA records restricting which Certificate Authorities can issue certs for your domain.
- **SSRF Defense on Outbound Webhooks**: Route customer-configured webhook fetches through an isolated egress proxy (e.g., Smokescreen) that resolves DNS once and blocks loopback (`127.0.0.0/8`, `::1`), RFC 1918 (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), and link-local (`169.254.0.0/16`) IPs to prevent DNS rebinding.
- **Compression & HTTP/3**: Enable Brotli (`br`) + Zstd for text/JSON/SVG responses (`>= 1 KB`) at the edge and keep HTTP/3 (QUIC) enabled to cut mobile tail latencies on lossy networks.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| App `keepAliveTimeout` (5s) < LB idle (60s) | Intermittent `502 Bad Gateway` race conditions | Set app `keepAliveTimeout` strictly > LB idle (e.g., 65s vs 60s) |
| Caching `GET /api/me` without `private, no-store` | Edge CDN serves User A's profile to User B | Emit `Cache-Control: private, no-store` on all auth responses |
| Direct public IP on origin behind CDN | Attackers bypass WAF & DDoS protection directly | Authenticated Origin Pulls (mTLS) + private origin SG |
| Trusting raw `X-Forwarded-For` header | Attackers spoof IP to bypass rate limits | Strip untrusted headers at edge; trust only known proxy CIDRs |
| Flat VPC with `0.0.0.0/0` egress | Compromised pod exfiltrates secrets / hits IMDS | Default-deny `NetworkPolicy` + IMDSv2 + egress allowlist |
| Manual TLS certificate renewals | Guaranteed production outage at cert expiration | Automated ACME / `cert-manager` + expiry alerting (< 14 days) |

---

## 7. Verification Checklist

- [ ] TLS 1.3 enabled, TLS < 1.2 disabled, HSTS + CAA records configured, and automated cert renewal verified.
- [ ] Origin servers reject direct public traffic bypassing the CDN/WAF (origin cloaking verified).
- [ ] Upstream `keepAliveTimeout` is strictly greater than downstream LB/proxy idle timeout across all hops.
- [ ] Authenticated responses emit `Cache-Control: private, no-store`; static hashed bundles emit `immutable`.
- [ ] Default-deny Kubernetes `NetworkPolicy` (or security group isolation) restricts both ingress and egress.
- [ ] Edge rate limits, `client_max_body_size`, and proxy read/connect timeouts are explicitly configured and load-tested.
- [ ] Outbound user-supplied URL fetches (webhooks/imports) pass through SSRF-hardened egress filtering.

<!-- devskill:eof path=sections/devops-infrastructure/cloud-networking-edge.md read-check=b96f22 -->
