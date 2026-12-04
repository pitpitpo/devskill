# 🔒 Production Security Standards (`security.md`)

> **Classification**: Production Security Baseline (evergreen)  
> **Applicability**: All services, APIs, web applications, database layers, CI/CD pipelines, and agentic AI systems  
> **Compliance Targets**: OWASP Top 10:2025, OWASP Top 10 for Agentic Applications (ASI01–ASI10), OWASP Agentic Skills Top 10 (AST10), NIST SP 800-63B-4 (2025), NIST PQC (FIPS 203/204/205), NIST SP 800-207 (Zero Trust), SOC 2 Type II, ISO 27001, GDPR  
> **Deep Dives**: [`sections/security/`](sections/security/README.md) (threat modeling, secrets & cryptography, supply chain, privacy) and [`sections/backend/auth-identity-iam.md`](sections/backend/auth-identity-iam.md) (authentication, authorization, tenant isolation)  
> **Version Policy**: Evergreen — verify current editions of cited standards (`R-281`, `R-282`)

---

## 1. Core Security Principles

1. **Zero Trust Architecture (NIST SP 800-207)**:
   - Never trust network locality. Authenticate and authorize every request, whether arriving from the public internet or an internal cluster mesh.
   - Enforce Mutual TLS (mTLS) with TLS 1.3 (hybrid post-quantum key exchange where supported) for all service-to-service traffic.
2. **Defense in Depth**:
   - Layer independent security controls across Edge (WAF, rate limits), Transport (TLS 1.3 + HSTS), Application (strict boundary schemas, RBAC/ABAC, CSP), Data (envelope encryption, PostgreSQL RLS, column masking), and Agentic Harness (`PreToolUse` / OAuth 2.1 RFC 8707 audience scoping).
   - Layers must be independent: a control that depends on the same check as the layer above it (for example a second `if` reading the same unverified header) adds no depth.
3. **Fail Closed (OWASP A10:2025 / R-232)**:
   - If an authorization service, signature verifier, rate limiter, schema parser, or dependency times out or throws an unexpected exception, the system MUST reject the request (`401`/`403`/`503`) and leave state unchanged — never fail open.
4. **Least Privilege & Least Agency (R-067, R-228)**:
   - Grant IAM roles, DB accounts, MCP servers, and autonomous agents the bare minimum permissions and tool capabilities needed for their exact task.
5. **Secure by Default**:
   - The safe behaviour requires no configuration: routes deny unless a policy is declared, schemas reject unknown fields, outbound fetches are blocked unless allowlisted, cookies are `Secure; HttpOnly` unless explicitly relaxed. Insecure options are opt-in, named so they stand out in review, and absent from production configuration.
6. **Verify the Control, Not the Intention**:
   - Every mitigation in this document should map to a test, CI check, or alert that fails when it is removed. See [`sections/security/threat-modeling.md`](sections/security/threat-modeling.md) for turning threats into tests.

---

## 2. OWASP Top 10:2025 Mitigation Matrix & Code Guidelines

### A01:2025 – Broken Access Control *(Includes SSRF)*
- **Risk**: Unauthorized users accessing objects belonging to other tenants/users (IDOR), privilege escalation, missing function-level access control, or Server-Side Request Forgery (SSRF) probing internal VPCs/metadata endpoints.
- **Rules**:
  - Verify ownership or tenant membership on every object lookup (`WHERE id = $1 AND tenant_id = $2` or PostgreSQL Row-Level Security) (R-063, R-075).
  - Deny by default: a route with no declared policy must fail at startup or in CI, not serve traffic.
  - Derive `tenant_id`, `user_id`, and role from the verified principal only — never from the request body, query string, or a client-settable header.
  - Return `404` for objects outside the caller's tenant so the response does not confirm that the ID exists.
  - Apply the same check on every path to the data: single-object, list, search, bulk, export, GraphQL resolvers, background jobs, and admin impersonation.
  - For any server-side outbound URL fetch, allowlist `https` scheme + explicit domains, resolve DNS prior to connect and connect to the resolved address (blocking DNS rebinding), and reject loopback (`127.0.0.0/8`, `::1`), RFC 1918 private networks (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), link-local/cloud metadata (`169.254.0.0/16`, `fe80::/10`), and IPv6 unique-local (`fc00::/7`) (R-073).
- **Pattern (IDOR)**:

```python
# BAD: IDOR vulnerability (no tenant check)
@app.get("/invoices/{invoice_id}")
async def get_invoice(invoice_id: str, db: Session = Depends(get_db)):
    return db.query(Invoice).filter(Invoice.id == invoice_id).first()

# GOOD: Tenant-scoped lookup failing closed with 404
@app.get("/invoices/{invoice_id}")
async def get_invoice(
    invoice_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    invoice = (
        db.query(Invoice)
        .filter(
            Invoice.id == invoice_id,
            Invoice.organization_id == current_user.org_id,
        )
        .first()
    )
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return invoice
```

- **Pattern (SSRF guard)**: validate the URL, resolve once, check every resolved address, then connect to the checked address so a second DNS answer cannot differ. Redirects are disabled and re-validated hop by hop if needed.

```python
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx

ALLOWED_HOSTS = frozenset({"hooks.partner.example", "api.payments.example"})
NAT64 = ipaddress.ip_network("64:ff9b::/96")
MAX_RESPONSE_BYTES = 1_000_000  # bound memory; tune to the largest legitimate response


class EgressDenied(Exception):
    pass


def resolve_public_address(host: str, port: int) -> str:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise EgressDenied("host did not resolve")
    for raw in addresses:
        # is_global is False for loopback, private, link-local (incl. cloud metadata),
        # unique-local, CGNAT, and IPv4-mapped private addresses. It is True for multicast
        # and for NAT64 (64:ff9b::/96), which can embed a private IPv4, so reject those too.
        address = ipaddress.ip_address(raw)
        if not address.is_global or address.is_multicast or address in NAT64:
            raise EgressDenied("host resolves to a non-public address")
    return sorted(addresses)[0]


def fetch_external(url: str) -> bytes:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.username or parts.password:
        raise EgressDenied("only credential-free https URLs are allowed")
    host = parts.hostname or ""
    if host not in ALLOWED_HOSTS:
        raise EgressDenied("host is not allowlisted")
    port = parts.port or 443
    address = resolve_public_address(host, port)

    # Connect to the vetted IP; keep the hostname for TLS SNI and certificate checks.
    transport = httpx.HTTPTransport(retries=0)
    target = parts._replace(netloc=f"[{address}]:{port}" if ":" in address else f"{address}:{port}").geturl()
    with httpx.Client(transport=transport, follow_redirects=False, timeout=5.0) as client:
        request = client.build_request(
            "GET", target, headers={"Host": host}, extensions={"sni_hostname": host}
        )
        response = client.send(request, stream=True)
        try:
            if response.status_code != 200:
                raise EgressDenied(f"unexpected upstream status {response.status_code}")
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise EgressDenied("response exceeds size limit")
            return bytes(body)
        finally:
            response.close()
```

  Application-level checks are one layer. Add a network layer: route outbound fetches through an egress proxy and deny private ranges with network policy, and require session-token-based access to the cloud metadata service (for example IMDSv2 with a hop limit of 1 on AWS) so a simple SSRF `GET` cannot retrieve credentials. If user-supplied hosts must be allowed (webhooks), drop the allowlist check but keep every other check, and never return the upstream response body to the caller.

- **Authorization testing**: negative tests carry the evidence. For each resource type assert that another tenant's token receives `404` on read, update, delete, list, and export; generate a role × endpoint matrix from the route table so a new route without a policy fails the suite. Details in [`sections/backend/auth-identity-iam.md`](sections/backend/auth-identity-iam.md) and [`sections/security/threat-modeling.md`](sections/security/threat-modeling.md).

### A02:2025 – Security Misconfiguration
- **Mandatory HTTP Security Headers** (R-070, R-071):
  ```http
  Strict-Transport-Security: max-age=63072000; includeSubDomains; preload
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: geolocation=(), microphone=(), camera=()
  Content-Security-Policy: default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'
  ```
- Disable debug flags (`DEBUG=False`), directory listings, verbose error pages, and server version headers (`Server`, `X-Powered-By`). Never return `Access-Control-Allow-Origin: *` alongside `Access-Control-Allow-Credentials: true` (R-079).
- **Header notes**:
  - `Strict-Transport-Security` with `preload` commits every subdomain to HTTPS and is slow to undo; enable `includeSubDomains; preload` only after confirming that. `max-age=63072000` is two years.
  - `frame-ancestors 'none'` in CSP supersedes `X-Frame-Options` in current browsers; send both for older clients.
  - Add `Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Resource-Policy: same-origin` (or `same-site`) to isolate the browsing context and stop other origins embedding your resources.
  - For JSON APIs, a minimal `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` plus `X-Content-Type-Options: nosniff` is sufficient.
- **Content Security Policy in practice**: the static `script-src 'self'` policy above works only when no inline scripts exist and no user-controlled file is served from the same origin. Applications that need inline bootstrapping should use a per-response nonce with `'strict-dynamic'`:

```ts
import { randomBytes } from 'node:crypto';
import type { NextFunction, Request, Response } from 'express';

export function securityHeaders(req: Request, res: Response, next: NextFunction): void {
  // New nonce per response; a reused or guessable nonce defeats the policy.
  const nonce = randomBytes(16).toString('base64');
  res.locals.cspNonce = nonce;

  const csp = [
    "default-src 'self'",
    `script-src 'nonce-${nonce}' 'strict-dynamic'`,
    "style-src 'self'",
    "img-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    'report-to csp-endpoint',
  ].join('; ');

  res.setHeader('Content-Security-Policy', csp);
  res.setHeader('Reporting-Endpoints', 'csp-endpoint="/csp-reports"');
  res.setHeader('Strict-Transport-Security', 'max-age=63072000; includeSubDomains');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('X-Frame-Options', 'DENY');
  res.setHeader('Referrer-Policy', 'strict-origin-when-cross-origin');
  res.setHeader('Permissions-Policy', 'geolocation=(), microphone=(), camera=()');
  res.setHeader('Cross-Origin-Opener-Policy', 'same-origin');
  res.removeHeader('X-Powered-By');
  next();
}
```

  Roll out with `Content-Security-Policy-Report-Only` first, fix the reported violations, then enforce. Avoid `'unsafe-inline'` and `'unsafe-eval'` in `script-src`; host allowlists (`script-src https://cdn.example`) are weaker than nonces because any script on an allowlisted host becomes loadable. Add `require-trusted-types-for 'script'` where the framework supports Trusted Types to cut off DOM XSS sinks.
- **CORS**: reflect only origins from an explicit allowlist, send `Vary: Origin`, and never echo the request's `Origin` header unconditionally. CORS relaxes the browser's same-origin policy; it does not authenticate anything and does not protect against non-browser clients.
- **Configuration drift**: defaults are validated at startup (R-060) — the process refuses to boot in production with debug enabled, a missing secret, a wildcard CORS origin, or a default admin credential. Scan IaC and manifests for public buckets, open security groups, and privileged containers in CI.

### A03:2025 – Software Supply Chain Failures
- **Risk**: Compromised transitive packages, malicious install hooks, slopsquatted AI-hallucinated packages, unverified container layers, and poisoned CI actions.
- **Rules**:
  - Commit lockfiles and enforce frozen installs (`npm ci --ignore-scripts`, `uv sync --locked`, `cargo build --locked`) (R-117–R-119).
  - Pin container base images and GitHub Actions by full **SHA-256 / commit SHA** digest rather than mutable tags (R-156).
  - Generate CycloneDX/SPDX SBOMs (`syft`), scan via `trivy`/`grype`/`cargo-audit`/`pip-audit` blocking CVSS ≥ 7.0, and sign release artifacts with **Cosign / Sigstore + SLSA Provenance Level 3** (R-120, R-124, R-125).
  - Verify package provenance, download velocity, maintainer reputation, and license before adding any dependency (R-007, R-126).
  - Resolve each package name from exactly one registry (scoped registries, explicit index mapping) to prevent dependency confusion (R-122).
  - Give CI workflows a read-only token by default, grant write scopes per job, and never run untrusted pull-request code in a job that holds secrets.
  - Verify the **signer identity** at deploy time, not merely the presence of a signature.
  - Triage findings by reachability and exposure; record "not affected" as a VEX statement with a justification instead of a bare ignore entry.
- Full treatment — install-script risk, hallucinated-package checks, workflow hardening, VEX triage — in [`sections/security/supply-chain-security.md`](sections/security/supply-chain-security.md).

### A04:2025 – Cryptographic Failures
- **Password Hashing**: **Argon2id** (RFC 9106: 64 MiB memory, 3 iterations, parallelism 4) or bcrypt (cost ≥ 12). MD5, SHA-1, SHA-256, and DES are strictly banned for password storage (R-065).
- **Symmetric Encryption**: Authenticated encryption only — **AES-256-GCM** or **ChaCha20-Poly1305** with unique CSPRNG nonces (R-066, R-082). Bind ciphertext to its context (tenant, table, record) through associated data so it cannot be moved between rows.
- **Asymmetric & Post-Quantum Readiness (NIST FIPS 203/204/205 & NISTIR 8547 / R-231)**:
  - Classical baseline: **Ed25519** / **ECDSA P-256+** / **RSA-3072+**.
  - **Hybrid Post-Quantum TLS**: Enable hybrid key exchange (`X25519MLKEM768` per FIPS 203 ML-KEM) on edge gateways, ingress controllers, and TLS 1.3 stacks to mitigate *harvest-now, decrypt-later* threats.
  - **Crypto-Agility**: Abstract cipher/key-exchange suites behind configuration interfaces and maintain a Cryptographic Bill of Materials (CBOM) tracking transition readiness toward FIPS 203 (ML-KEM), FIPS 204 (ML-DSA), and FIPS 205 (SLH-DSA).
- **Constant-Time Verification**: Always compare HMACs, API keys, and tokens using `crypto.timingSafeEqual` / `hmac.compare_digest` after checking equal byte lengths (R-076).
- **Transport**: TLS 1.3 preferred, TLS 1.2 minimum with ECDHE + AEAD suites; certificate verification is never disabled, including on database connections (`sslmode=verify-full`).
- **Never hand-roll** cipher modes, key derivation, token formats, or random number generation. Code for envelope encryption, rotation, and parameter selection is in [`sections/security/secrets-management-cryptography.md`](sections/security/secrets-management-cryptography.md).

### A05:2025 – Injection (SQL, NoSQL, Command, LDAP, Template, Prompt)
- **Rule**: 100% parameterized queries and safe structured templates (e.g., Python 3.14 PEP 750 `t`-strings with parameterized processors, prepared SQL statements). Zero string interpolation into interpreters or shells (R-061).
- **Pattern**:

```typescript
// BAD: SQL Injection
const user = await db.query(`SELECT * FROM users WHERE email = '${email}'`);

// GOOD: Parameterized query
const user = await db.query(
  "SELECT id, email, role FROM users WHERE email = $1",
  [email]
);
```

- **Per-interpreter mitigations**:

| Sink | Mitigation | Residual trap |
|---|---|---|
| SQL values | Bound parameters / prepared statements | Parameters cannot bind identifiers |
| SQL identifiers (`ORDER BY`, column, table) | Map user input to a hard-coded allowlist of identifiers | Quoting helpers alone still allow choosing unintended columns |
| NoSQL (document queries) | Validate that inputs are scalars of the expected type before building the query | JSON bodies turning a string into an operator object such as `{"$ne": null}` |
| OS commands | Avoid the shell: pass an argument vector (`subprocess.run([...], shell=False)`, `execFile`) | Option injection — user value starting with `-`; insert `--` before positional arguments |
| HTML output | Framework auto-escaping per context (R-069); sanitize rich text with a maintained allowlist sanitizer | `dangerouslySetInnerHTML`, `v-html`, `innerHTML`, template `safe` filters |
| Templates | Never render user input *as* a template; pass it as data | Server-side template injection leading to code execution |
| File paths | Resolve against a base directory and verify the result stays inside it | `..` segments, absolute paths, symlinks |
| LDAP / XPath | Library escaping functions for filter and DN contexts | Different escaping rules for filters vs distinguished names |
| HTTP headers / redirects | Reject CR/LF; redirect only to allowlisted or relative targets | Open redirects used for phishing and token theft |
| LLM prompts | Treat retrieved and user content as data; enforce authorization outside the model (R-078) | Indirect injection through documents, web pages, tool output |

```python
import subprocess
from pathlib import Path

UPLOAD_ROOT = Path("/var/app/uploads").resolve()
SORTABLE = {"created": "created_at", "amount": "amount_minor", "status": "status"}


def safe_order_by(user_choice: str) -> str:
    # Identifier allowlist: the returned string is never user-controlled text.
    return SORTABLE.get(user_choice, "created_at")


def resolve_upload(relative_name: str) -> Path:
    candidate = (UPLOAD_ROOT / relative_name).resolve()
    if not candidate.is_relative_to(UPLOAD_ROOT):
        raise PermissionError("path escapes upload root")
    return candidate


def make_thumbnail(source: Path, target: Path) -> None:
    # Argument vector, no shell; "--" ends option parsing so a filename cannot become a flag.
    subprocess.run(
        ["convert", "-thumbnail", "256x256", "--", str(source), str(target)],
        check=True,
        timeout=30,
        shell=False,
    )
```

- Input validation at the boundary (R-060) reduces attack surface but is not the injection defense; the defense is keeping data out of the code channel at each sink.

### A06:2025 – Insecure Design
- Perform **STRIDE** threat modeling (Spoofing, Tampering, Repudiation, Information Disclosure, Denial of Service, Elevation of Privilege) on every new architecture diagram or sensitive workflow. Method, worked example, and a per-PR template are in [`sections/security/threat-modeling.md`](sections/security/threat-modeling.md).
- Enforce distributed rate limiting (Redis Token/Leaky Bucket) on auth, password reset, OTP, and expensive endpoints (R-068).
- Design business invariants into database constraints, atomic transactions, idempotency keys, and state machines rather than relying on UI checks.
- **Rate limiting and abuse controls**:

| Endpoint class | Key the limit on | Why |
|---|---|---|
| Login, OTP verify | Account identifier **and** client IP, as separate limits | Per-IP alone misses distributed credential stuffing; per-account alone lets an attacker lock a victim out, so throttle with delays instead of hard lockout |
| Password reset, signup, invite | Target address + IP + tenant | Prevents using your mail system to spam or enumerate |
| Authenticated API | Tenant + user/API key | One tenant cannot exhaust shared capacity |
| Expensive operations (export, search, report) | Tenant, with a concurrency cap as well as a rate | A rate limit does not bound work in flight |
| Webhook / callback receivers | Source identity after signature check | Unsigned traffic is dropped before it costs anything |

  The limiter must be atomic across instances; a read-then-write pair lets concurrent requests all pass. A token bucket in one Redis script:

```python
import time

import redis

TOKEN_BUCKET_LUA = """
local key      = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill   = tonumber(ARGV[2])  -- tokens per second
local now      = tonumber(ARGV[3])
local state    = redis.call('HMGET', key, 'tokens', 'ts')
local tokens   = tonumber(state[1]) or capacity
local ts       = tonumber(state[2]) or now
tokens = math.min(capacity, tokens + (now - ts) * refill)
local allowed = 0
if tokens >= 1 then
  tokens = tokens - 1
  allowed = 1
end
redis.call('HSET', key, 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', key, math.ceil(capacity / refill) * 2)
return allowed
"""


class RateLimiter:
    def __init__(self, client: redis.Redis, capacity: int, refill_per_second: float) -> None:
        self._script = client.register_script(TOKEN_BUCKET_LUA)
        self._capacity = capacity
        self._refill = refill_per_second

    def allow(self, key: str, *, fail_open: bool) -> bool:
        try:
            result = self._script(keys=[f"rl:{key}"], args=[self._capacity, self._refill, time.time()])
            return int(result) == 1
        except redis.RedisError:
            # Decide per endpoint: authentication and OTP endpoints pass fail_open=False.
            return fail_open
```

  Return `429` with `Retry-After`. Complement rate limits with request size limits, pagination maximums, query/statement timeouts, GraphQL depth and cost limits, and bounded regular expressions (or a linear-time regex engine) on user input. Derive the client IP from the trusted proxy's header only; an unvalidated `X-Forwarded-For` lets the client choose its own rate-limit key.

### A07:2025 – Authentication Failures (Aligned with NIST SP 800-63B-4, July 2025)
- **NIST SP 800-63B-4 Password Policy (R-230)**:
  - **Minimum length**: **≥ 15 characters** when used as a single factor; **≥ 8 characters** when combined with MFA.
  - **Maximum length**: Support **≥ 64 characters**, all printable ASCII, spaces, and Unicode (supporting passphrases and password managers).
  - **PROHIBITED**: Do NOT enforce arbitrary composition rules (mandatory uppercase/symbol mixes) and do NOT force periodic password rotation (e.g., every 90 days) absent compromise evidence.
  - **REQUIRED**: Screen every new/changed password against dynamic breach/compromised-credential blocklists and context-specific terms; allow copy-and-paste in password fields; cap consecutive failed attempts (max 100 with exponential throttling).
- **Phishing-Resistant MFA (AAL2+)**: Offer **WebAuthn / FIDO2 Passkeys** as a primary phishing-resistant authenticator alongside TOTP.
- **Sessions & JWTs**:
  - Cookies: `HttpOnly; Secure; SameSite=Strict` (or `Lax` where cross-site GET navigation requires it); explicit idle + absolute expiration (R-080).
  - JWTs: Asymmetric signing (`EdDSA`/`RS256`), explicitly reject `alg: none`, short-lived access tokens (5–15 min), and hashed single-use rotating refresh tokens with reuse detection.
- **Enumeration resistance**: login, signup, and reset return the same message and comparable timing whether or not the account exists (run a dummy hash verification for unknown accounts).
- **Session lifecycle**: issue a new session ID at login and at every privilege change; invalidate server-side on logout, password change, and MFA reset; re-authenticate before sensitive actions (changing email, adding an authenticator, exporting data).
- **CSRF**: cookie-authenticated state-changing requests need `SameSite` cookies plus a token or `Origin`/`Sec-Fetch-Site` verification (R-072); never perform state changes on `GET`.
- **Recovery is part of authentication**: the reset flow must not be weaker than login — single-use, short-lived, hashed tokens; no security questions; notify the account on reset and on authenticator changes.
- Flows, token verification code, and authorization models: [`sections/backend/auth-identity-iam.md`](sections/backend/auth-identity-iam.md).

### A08:2025 – Software or Data Integrity Failures
- Ban unsafe deserialization (`pickle.loads`, `yaml.load`, Java native serialization, `eval()`). Use strictly validated JSON or Protocol Buffers (R-081).
- Verify webhook HMAC-SHA256 signatures with a ≤ 300s timestamp replay window (R-185).
- Verify artifact digests and Cosign signatures before production deployment.
- **Deserialization specifics**:

| Format / API | Why it is dangerous | Safe replacement |
|---|---|---|
| Python `pickle`, `marshal`, `shelve`; `joblib`/`torch.load` on untrusted files | Loading executes attacker-chosen callables | JSON/Protobuf with schema validation; `safetensors` for model weights; `weights_only` loading where available |
| `yaml.load` with a full loader | Constructs arbitrary Python objects | `yaml.safe_load` |
| Java native serialization, .NET `BinaryFormatter` | Gadget chains in the classpath lead to code execution | JSON with explicit DTOs; allowlisting deserialization filters if legacy formats cannot be removed |
| JSON libraries with polymorphic type hints (class name in the payload) | Attacker selects the class to instantiate | Disable default typing; closed set of subtypes |
| XML parsers with DTD/external entities | XXE: file read, SSRF, entity-expansion DoS | Disable DTDs and external entities; `defusedxml` in Python |
| JavaScript object merge of parsed JSON | Prototype pollution via `__proto__` / `constructor` keys | Schema validation rejecting unknown keys; `Object.create(null)` maps |
| Archives (zip, tar) | Path traversal on extract, symlink entries, decompression bombs | Validate each entry's resolved path; cap entry count, per-entry and total size |

```python
import hashlib
import hmac
import json

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError


class JobPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    job_id: str
    tenant_id: str
    action: str


def load_config(text: str) -> dict:
    data = yaml.safe_load(text)  # never yaml.load with a full loader on untrusted input
    if not isinstance(data, dict):
        raise ValueError("configuration root must be a mapping")
    return data


def parse_signed_job(raw: bytes, signature_hex: str, key: bytes) -> JobPayload:
    """Authenticate first, then parse, then validate. Reject on any failure."""
    expected = hmac.new(key, raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature_hex):
        raise PermissionError("job signature mismatch")
    try:
        return JobPayload.model_validate(json.loads(raw))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ValueError("malformed job payload") from exc
```

- Signing a serialized blob does not make an unsafe format safe if the key leaks or the signer can be influenced; prefer a data-only format and signing together.
- **File upload handling** (R-074) — uploads are untrusted data that the system stores and later serves, so every step is a control point:
  1. **Limit size** at the proxy and in the application before buffering; stream to storage.
  2. **Identify type from content** (magic bytes) and check it against an allowlist; treat the client's `Content-Type` and extension as hints only.
  3. **Generate the stored name** (random ID); never use the client filename in a path. Keep the original name as metadata, sanitized for display.
  4. **Store outside the web root**, in object storage on a separate origin (a distinct domain, not a sibling path) so an uploaded HTML or SVG file cannot run script in the application's origin.
  5. **Serve with** `Content-Disposition: attachment` (unless the type is a vetted inline type), an explicit `Content-Type`, and `X-Content-Type-Options: nosniff`.
  6. **Process in isolation**: image/document/video transcoding runs in a sandboxed worker with CPU, memory, and time limits, because parsers for complex formats are a frequent source of memory-safety bugs. Re-encoding images also strips embedded metadata and active content.
  7. **Scan for malware** asynchronously where users can share files with others; quarantine until scanned.
  8. **Authorize downloads** per object with short-lived signed URLs scoped to the tenant.

```python
import secrets
from typing import BinaryIO

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # product decision; enforce the same cap at the proxy
CHUNK = 64 * 1024

# Magic-byte signatures for the allowlisted types.
SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "application/pdf": (b"%PDF-",),
}
EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "application/pdf": "pdf"}


class UploadRejected(Exception):
    pass


def sniff_type(head: bytes) -> str:
    for mime, prefixes in SIGNATURES.items():
        if any(head.startswith(prefix) for prefix in prefixes):
            return mime
    raise UploadRejected("file type is not allowed")


def store_upload(stream: BinaryIO, tenant_id: str, sink: BinaryIO) -> tuple[str, str, int]:
    """Copy at most MAX_UPLOAD_BYTES to sink. Return (object_key, mime_type, size)."""
    head = stream.read(16)
    mime = sniff_type(head)
    sink.write(head)
    size = len(head)
    while chunk := stream.read(CHUNK):
        size += len(chunk)
        if size > MAX_UPLOAD_BYTES:
            raise UploadRejected("file exceeds size limit")
        sink.write(chunk)
    # Server-generated key under a tenant prefix; the client filename is never part of it.
    key = f"tenants/{tenant_id}/uploads/{secrets.token_urlsafe(24)}.{EXTENSIONS[mime]}"
    return key, mime, size
```

  Magic bytes show what a file claims to be at its start; polyglot files satisfy several parsers at once. That is why the separate origin, `nosniff`, attachment disposition, and sandboxed re-encoding remain necessary after the type check passes.

### A09:2025 – Security Logging and Alerting Failures
- Emit immutable, append-only structured JSON audit logs for auth successes/failures, MFA changes, privilege escalations, administrative actions, and bulk exports (R-083, R-142, R-152).
- Scrub all PII, passwords, Bearer tokens, and secrets prior to emission (R-144).
- Route security logs to a SIEM with automated symptom-based alerting on credential stuffing, impossible travel, or authorization spike anomalies.
- **Audit event shape**: who (actor ID, tenant, session, on-behalf-of when impersonating), what (action, target type and ID), outcome (allowed/denied + reason code), where (source IP from the trusted proxy, user agent), when (UTC timestamp), and correlation (`trace_id`). Log identifiers, not attributes.
- **Separation**: the application role can append audit events and cannot update or delete them; retention and access for audit logs are managed apart from debug logs.
- **Signals worth alerting on**: spike in `401`/`403` per principal or per IP, many distinct accounts tried from one source, access-denied events on sequential object IDs, a new admin grant, MFA disabled, bulk export volume above a tenant's norm, secrets-store reads from an unexpected principal, and audit log gaps.
- **Sanitize log input**: encode CR/LF and control characters in user-supplied values so entries cannot be forged; structured JSON logging handles this when values are never concatenated into the message.
- Redaction processor and a test pattern for proving personal data stays out of logs: [`sections/security/privacy-data-protection.md`](sections/security/privacy-data-protection.md).

### A10:2025 – Mishandling of Exceptional Conditions
- **Risk**: Catch blocks that silently return `true`, bypass auth checks, leak stack traces/SQL schemas, leave partial uncommitted transactions, or crash without releasing locks/connections.
- **Rules (R-046, R-057, R-059, R-232)**:
  - Every `try/catch` MUST fail closed, preserve root causes (`cause` / `%w`), release resources deterministically (`finally`/`defer`/`using`), and return standardized RFC 9457 `application/problem+json` without internal traces.
  - Never fall back to permissive defaults when a policy engine, feature flag store, or JWT JWKS endpoint is unreachable.
- **Pattern**: the decision variable starts at "deny", and only an explicit, successful positive answer changes it.

```python
import logging

import httpx

logger = logging.getLogger("authz")


class PolicyUnavailable(Exception):
    pass


def is_allowed(client: httpx.Client, principal_id: str, action: str, resource: str) -> bool:
    try:
        response = client.post(
            "/v1/check",
            json={"principal": principal_id, "action": action, "resource": resource},
            timeout=0.5,  # budget for an inline authorization call; tune to the service SLO
        )
        response.raise_for_status()
        decision = response.json().get("allowed")
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("policy check failed", extra={"action": action, "error": type(exc).__name__})
        # Surface as 503 upstream. Do not convert an outage into "allowed".
        raise PolicyUnavailable("authorization service unavailable") from exc
    # Only the literal boolean True grants access; missing, null, or "true" do not.
    return decision is True
```

- **Typical fail-open bugs to grep for**: a default of `True`/`allow` in a flag or policy lookup; an exception handler that returns the "success" value; a timeout treated as "no objection"; signature verification wrapped so that a parsing error skips the check; integer overflow or `NaN` in a limit comparison; a retry that repeats a non-idempotent side effect after a partial failure.
- Error responses carry a stable error code and a correlation ID; stack traces, SQL, file paths, and dependency versions go to logs only.

---

## 3. OWASP Top 10 for Agentic Applications (ASI01–ASI10) & Skills (AST10)

When building AI agents, tool servers (MCP), or multi-agent pipelines (A2A), enforce [`agents/mcp-a2a-protocols.md`](agents/mcp-a2a-protocols.md) and these controls:

| ID | Risk | Mandatory Mitigation |
|---|---|---|
| **ASI01** | Agent Goal Hijack | Separate untrusted user/document data from system instructions; enforce authorization deterministically outside the LLM. |
| **ASI02** | Tool Misuse & Exploitation | Narrow domain-specific tool schemas (Zod/Pydantic `.strict()`); ban generic raw-SQL/shell tools on remote MCP servers. |
| **ASI03** | Identity & Privilege Abuse | Enforce **OAuth 2.1 + RFC 8707 Resource Indicators** per MCP server; never pass through ambient user admin tokens (R-229). |
| **ASI04** | Agentic Supply Chain Vulnerabilities | Pin MCP servers, model endpoints, and `SKILL.md` dependencies by immutable hash/version; audit scripts (AST10) before running. |
| **ASI05** | Unexpected Code Execution | Sandbox all dynamic code execution in ephemeral, non-root, network-isolated containers/microVMs with CPU/RAM/timeout bounds. |
| **ASI06** | Memory & Context Poisoning | Isolate RAG/vector indexes by `tenant_id`, track source provenance, expire stale memory with TTLs, and sanitize retrieved text. |
| **ASI07** | Insecure Inter-Agent Communication | Authenticate A2A peers via mTLS or OAuth 2.1, verify `/.well-known/agent-card.json` over TLS 1.3, propagate `traceparent`. |
| **ASI08** | Cascading Failures | Bound worker fan-out ($K \le 4$), cycle ceilings ($\le 3$ rounds), hop limits, timeouts, and Saga rollbacks (R-194–R-197). |
| **ASI09** | Human-Agent Trust Exploitation | Display raw diffs, exact target commands, and concrete blast radius in HITL prompts — never persuasive summaries alone. |
| **ASI10** | Rogue Agents | Enforce deterministic harness hooks (`PreToolUse`/`Stop` Exit Code 2), immutable tool-call audit logs, and instant token revocation. |

**Design consequence**: text the model reads — web pages, documents, tool results, other agents' messages — can carry instructions. Treat model output as untrusted input to every tool: validate arguments against strict schemas, authorize each tool call against the *end user's* permissions in deterministic code, and require human confirmation for irreversible or high-impact actions. An agent that can read untrusted content, access private data, and send data outward in the same session has an exfiltration path; remove one of the three or gate it.

---

## 4. Secrets Management, Cryptography & Container Hardening

1. **Centralized Vault & KMS**: Never commit secrets to git or `.env` files in VCS. Use AWS Secrets Manager, GCP Secret Manager, or HashiCorp Vault with automated rotation and short-lived OIDC workload identities (zero static CI cloud keys).
2. **Envelope Encryption**: Encrypt sensitive columns (PII, payment tokens, PHI) with per-record/per-tenant DEKs wrapped by cloud HSM KEKs.
3. **Environment Isolation**: Development and staging MUST NEVER connect to production databases or use real customer PII.
4. **Hardened Non-Root Containers (R-154–R-156, R-162)**:
   ```dockerfile
   # Pin base images by immutable SHA-256 digest in production
   FROM cgr.dev/chainguard/static:latest@sha256:<pinned-digest>
   USER 10001:10001
   COPY --from=builder --chown=10001:10001 /app/service /service
   EXPOSE 8080
   ENTRYPOINT ["/service"]
   ```
   Mount root filesystem read-only (`readOnlyRootFilesystem: true`), drop all Linux capabilities (`capabilities.drop: ["ALL"]`), and disallow privilege escalation (`allowPrivilegeEscalation: false`).
5. **Rotation with overlap**: add the new credential, deploy consumers, confirm the old one is unused, then revoke. Verifiers accept current and previous during the window. A rotation that has never been executed is assumed broken.
6. **Leak response**: rotate first, review the provider's audit log for use since exposure, then clean history. Removing a secret from git does not invalidate it.
7. **Federation trust policies** pin audience and subject (repository + environment, or namespace + service account); a policy that checks only the issuer admits every tenant of that identity provider.
8. **Runtime containment**: pair the image with a pod security context (`runAsNonRoot`, `seccompProfile: RuntimeDefault`, no automounted service account token unless needed), explicit resource limits (R-160), and a default-deny `NetworkPolicy` allowing only required egress. Manifests are in [`sections/devops-infrastructure/kubernetes-cloud.md`](sections/devops-infrastructure/kubernetes-cloud.md).

Store selection, envelope-encryption code, password-hash calibration, and TLS/token-signing guidance: [`sections/security/secrets-management-cryptography.md`](sections/security/secrets-management-cryptography.md). Classification, retention, erasure, and redaction of personal data: [`sections/security/privacy-data-protection.md`](sections/security/privacy-data-protection.md).

---

## 5. Security Verification Checklist

| Security Gate | Criteria | Verification Tool |
|---|---|---|
| **Static Code Analysis (SAST)** | Zero High/Critical findings | Semgrep / CodeQL |
| **Supply Chain & SCA (A03:2025)** | Zero CVSS ≥ 7.0 vulns; CycloneDX SBOM + Cosign attestation | Trivy / Grype / Syft / Cosign |
| **Secret Detection** | Zero credentials or private keys in git history or diff | Gitleaks / TruffleHog / `./scripts/ci-gate.sh` |
| **Container Image Hardening** | Non-root UID, digest-pinned, read-only rootfs, 0 Critical CVEs | Trivy image / Kube-linter / Checkov |
| **Dynamic API Scan (DAST)** | Input fuzzing, IDOR/SSRF/injection checks, RFC 9457 error hygiene | OWASP ZAP / Nuclei |
| **Auth & Crypto Compliance** | NIST SP 800-63B-4 blocklist + 15-char single-factor, Argon2id, TLS 1.3 hybrid PQC | Auth integration suite / `testssl.sh` |
| **Agentic & MCP Audit (ASI/AST10)** | RFC 8707 audience check, strict tool schemas, sandboxed execution | MCP contract tests / prompt-injection evals |
| **Authorization Regression** | Cross-tenant read/write/list/export return `404`; every route has a declared policy | Negative integration tests / generated role × endpoint matrix |
| **Security Headers & CSP** | Headers present on every response class; CSP enforced without `'unsafe-inline'` scripts | Header assertion tests / browser CSP reports |
| **Abuse Controls** | `429` after limit on auth and expensive endpoints; size, depth, and timeout caps active | Integration tests / load test |
| **Privacy Controls** | Known personal values absent from captured logs; erasure completeness test passes | Log-capture test / seeded-subject erasure test |
| **Threat Model Currency** | Register reviewed within the agreed interval; every mitigation links to a test | Register validator in CI |

Scanner gates detect known patterns; they do not show that authorization logic is correct. The negative tests and the threat register carry that evidence.

---

## 6. Secure-by-Default Review Checklist

Use during code review of any change touching a request path, a data store, or a pipeline. Each line is a question whose wrong answer is a finding.

**Inputs & boundaries**
- [ ] Every new external input (body, query, header, file, queue message, env var) is validated by a strict schema that rejects unknown fields (R-060).
- [ ] No user-controlled value reaches SQL, a shell, a template, a file path, a redirect target, or an HTTP header without the sink-specific control from A05.
- [ ] Size, count, depth, and time limits exist for every input that can grow: bodies, uploads, arrays, pagination, query cost, regex input.

**Identity & access**
- [ ] The route declares an authorization policy, and the handler loads objects scoped to the caller's tenant.
- [ ] Tenant, user, and role come from the verified principal; nothing identity-bearing is read from client-controlled fields.
- [ ] List, search, bulk, export, and background-job paths enforce the same rule as the single-object path.
- [ ] A negative test proves another tenant or a lower role is refused.

**Outbound & integrity**
- [ ] Outbound requests to user-influenced URLs pass the SSRF guard and an egress allowlist; redirects are not followed blindly.
- [ ] Nothing untrusted is deserialized with a code-executing format; webhooks and queued jobs are authenticated before parsing.
- [ ] Uploaded files are type-checked by content, renamed, stored off-origin, and served as attachments.

**Secrets & crypto**
- [ ] No credential, key, or token is added to source, config, image layers, or logs; new secrets come from the secret store with a rotation path.
- [ ] Cryptography uses library AEAD/KDF/signature APIs with pinned algorithms; comparisons of secrets are constant-time; randomness is from the CSPRNG.

**Failure & observability**
- [ ] Every new error path denies by default, rolls back partial state, and returns a problem response without internals.
- [ ] Security-relevant actions emit an audit event; no personal data or secret is logged.
- [ ] New auth-adjacent or expensive endpoints have rate limits keyed appropriately.

**Supply chain & configuration**
- [ ] New dependencies are justified, exist on the intended registry, and appear in the lockfile diff with no unexpected transitive additions.
- [ ] CI changes keep actions SHA-pinned and tokens least-privilege; no untrusted code runs with secrets.
- [ ] New configuration defaults are the safe value; headers, CORS, and cookie attributes are unchanged or tightened.

**Design**
- [ ] If the change adds a trust boundary, data flow, or personal-data field, the threat register and data inventory were updated in the same PR.

---

## 7. Deep-Dive References

| Topic | Document |
|---|---|
| Threat modeling: STRIDE, DFDs, attack trees, LINDDUN, per-PR template, worked SaaS example | [`sections/security/threat-modeling.md`](sections/security/threat-modeling.md) |
| Secret stores, envelope encryption, rotation, workload identity, password hashing, AEAD, TLS, token signing | [`sections/security/secrets-management-cryptography.md`](sections/security/secrets-management-cryptography.md) |
| Lockfiles, SBOM, SLSA, cosign, dependency confusion, VEX triage, CI hardening, hallucinated packages | [`sections/security/supply-chain-security.md`](sections/security/supply-chain-security.md) |
| Classification, minimization, retention, export/erasure, pseudonymization, field encryption, log redaction | [`sections/security/privacy-data-protection.md`](sections/security/privacy-data-protection.md) |
| OAuth/OIDC, passkeys, sessions, JWT verification, RBAC/ABAC/ReBAC, PostgreSQL RLS | [`sections/backend/auth-identity-iam.md`](sections/backend/auth-identity-iam.md) |
| MCP / A2A protocol security | [`agents/mcp-a2a-protocols.md`](agents/mcp-a2a-protocols.md) |

<!-- devskill:eof path=security.md read-check=7334c0 -->
