# 🔐 Authentication, Authorization & Identity Architecture (`auth-identity-iam.md`)

> **Capability Focus**: Modern OAuth + PKCE, OIDC, WebAuthn / Passkeys (FIDO2), NIST SP 800-63B, RBAC / ABAC / ReBAC (Zanzibar), Multi-Tenant RLS  
> **Version Policy**: Evergreen standard — verify current RFC/NIST/OWASP editions and IdP SDK releases dynamically (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting Backend Security & Identity Engineering  
> **Applicability**: Backend Architects, Security Engineers, Platform & SaaS Teams  
> **Governing Rules**: **R-062**, **R-063**, **R-064**, **R-231**, **R-234**  
> **Prerequisites**: Asymmetric Cryptography (Ed25519 / ES256 / RS256), HTTP Cookies & CSRF, PostgreSQL Row-Level Security (`../database/postgresql-mastery.md`)  

---

## 1. Title, Metadata & Scope

Broken Access Control (OWASP A01:2025) and Authentication Failures (OWASP A07:2025) remain the #1 root causes of enterprise data breaches. AI agents and product teams repeatedly ship subtle identity flaws:
1. **IDOR / BOLA (Broken Object Level Authorization)**: Verifying that a user is logged in (`401`) without verifying that the user/tenant owns the specific target object (`403`).
2. **Insecure Token Storage & Long-Lived JWTs**: Putting bearer JWTs in `localStorage` (trivial XSS exfiltration) or issuing 30-day non-revocable access tokens.
3. **OAuth 2.0 Legacy Vulnerabilities**: Using Implicit Flow (`response_type=token`), omitting PKCE (`S256`), skipping `state`/`nonce` validation, or allowing open `redirect_uri` wildcards.
4. **Password Hashing & MFA Weaknesses**: Hashing with fast digests (SHA-256/MD5), enforcing counterproductive composition rules instead of NIST SP 800-63B-4 length + breached-password checks, or offering SMS OTP as sole phishing defense.
5. **Cross-Tenant Data Leaks**: Relying solely on developers remembering `WHERE tenant_id = $1` on every query instead of enforcing database-level Row-Level Security (RLS) + service-layer tenant guards.

This standard defines the end-to-end production architecture for Authentication (AuthN), Session & Token Management, Authorization (AuthZ), and Multi-Tenant Isolation.

---

## 2. Core Philosophy & Golden Rules

> **"Authenticate at the Edge, Authorize Every Object at the Domain & Database Layers, Never Store Tokens in `localStorage`, and Fail Closed on Every Unknown Claim."**

1. **OAuth 2.1 + PKCE (`S256`) Only**: Ban Implicit Flow and Resource Owner Password Credentials (ROPC). Require exact `redirect_uri` matching, cryptographic `state` (CSRF), `nonce` (OIDC replay), and PKCE `S256` on every client (including confidential clients).
2. **Short-Lived Asymmetric Access Tokens + Rotating Refresh Tokens**: Sign JWTs with asymmetric keys (`EdDSA` / `ES256` / `RS256`) via JWKS rotation; enforce `<= 15 minute` access token TTLs, opaque/rotating refresh tokens with reuse detection, and strict `iss`, `aud`, `exp`, `alg` verification.
3. **Browser Sessions via `HttpOnly` Cookies (BFF Pattern)**: For web apps, store sessions/tokens in `HttpOnly; Secure; SameSite=Lax` (or `Strict`) cookies with `__Host-` prefix—never in `localStorage` or `sessionStorage`.
4. **NIST SP 800-63B-4 Passwords & Passkeys First**: Prefer **Passkeys (WebAuthn / FIDO2)** for phishing-resistant MFA/passwordless login. For passwords, hash with **Argon2id** (minimum 19 MiB RAM, 2 iterations, 1 parallelism — OWASP baseline), require >= 15 characters (or >= 8 with MFA), allow 64+ chars & Unicode, check against breached-password corpuses (HIBP k-anonymity), and ban arbitrary periodic rotation.
5. **Defense-in-Depth Authorization (Zero IDOR)**: Enforce authorization at the domain boundary (`can(actor, action, resource)`) AND backstop multi-tenant isolation with PostgreSQL Row-Level Security (RLS).

---

## 3. Architecture & Token / AuthZ Flow

```
              End-to-End AuthN + AuthZ Defense-in-Depth
┌───────────────────────────────────────────────────────────────────┐
│ 1. Identity Provider (Passkeys / OIDC / OAuth 2.1 + PKCE S256)    │
│    └─ Issues short-lived JWT (10-15m, EdDSA/ES256) + Refresh Tok  │
└───────────────────────────────┬───────────────────────────────────┘
                                ▼
┌───────────────────────────────────────────────────────────────────┐
│ 2. API Gateway / BFF Boundary                                     │
│    ├─ Validates signature via cached JWKS (explicit alg allowlist)│
│    ├─ Verifies `iss`, `aud`, `exp`, `nbf`, revocation list        │
│    └─ Extracts verified immutable `Principal { sub, tenantId }`   │
└───────────────────────────────┬───────────────────────────────────┘
                                ▼
┌───────────────────────────────────────────────────────────────────┐
│ 3. Domain Policy Engine (RBAC / ABAC / ReBAC Zanzibar)            │
│    └─ `authorize(principal, "invoice:approve", invoice)` → Deny!  │
└───────────────────────────────┬───────────────────────────────────┘
                                ▼
┌───────────────────────────────────────────────────────────────────┐
│ 4. Database Multi-Tenant Guard (PostgreSQL RLS)                   │
│    └─ `SET LOCAL app.tenant_id = $1` enforces isolation in SQL    │
└───────────────────────────────────────────────────────────────────┘
```

### Authorization Model Selection Matrix

| Model | Best For | Example Policy |
|---|---|---|
| **RBAC** (Role-Based) | Simple org tiers (Owner, Admin, Member, Viewer) | `role in ['admin', 'billing_manager']` |
| **ABAC** (Attribute-Based) | Contextual rules (amount limits, region, business hours) | `actor.dept == doc.dept && amount < actor.limit` |
| **ReBAC** (Relationship-Based / Zanzibar / OpenFGA / SpiceDB) | Nested documents, folders, teams, sharing links | `user:42#editor@doc:99` via folder inheritance |

---

## 4. Concrete Production Code & Patterns

### 4.1 Strict Asymmetric JWT Verification & Fail-Closed Principal Extraction (TypeScript)

```ts
import { createRemoteJWKSet, jwtVerify } from 'jose';

export interface VerifiedPrincipal {
  readonly userId: string;
  readonly tenantId: string;
  readonly roles: readonly string[];
  readonly sessionId: string;
}

const JWKS = createRemoteJWKSet(new URL(process.env.OIDC_JWKS_URI!));
const ALLOWED_ALGS = ['EdDSA', 'ES256'] as const;

export async function verifyAccessToken(rawToken: string): Promise<VerifiedPrincipal> {
  const { payload, protectedHeader } = await jwtVerify(rawToken, JWKS, {
    issuer: process.env.OIDC_ISSUER!,
    audience: process.env.API_AUDIENCE!,
    algorithms: [...ALLOWED_ALGS],
    clockTolerance: 5, // max 5s skew
  });

  if (!ALLOWED_ALGS.includes(protectedHeader.alg as (typeof ALLOWED_ALGS)[number])) {
    throw new Error('Disallowed JWT signing algorithm');
  }

  const userId = payload.sub;
  const tenantId = typeof payload['tenant_id'] === 'string' ? payload['tenant_id'] : null;
  const sessionId = typeof payload['sid'] === 'string' ? payload['sid'] : null;
  const roles = Array.isArray(payload['roles'])
    ? payload['roles'].filter((r): r is string => typeof r === 'string')
    : [];

  if (!userId || !tenantId || !sessionId) {
    throw new Error('Token missing mandatory identity claims');
  }

  return Object.freeze({ userId, tenantId, roles, sessionId });
}
```

### 4.2 Refresh Token Rotation with Reuse Detection (Compromise Revocation)

```ts
// Every refresh token belongs to a `family_id`. If an already-rotated token is presented
// again, an attacker or victim reused a stolen token -> IMMEDIATELY revoke the entire family!
export async function rotateRefreshToken(rawToken: string, db: Database): Promise<TokenPair> {
  const tokenHash = sha256Hex(rawToken); // Never store raw refresh tokens in DB

  return db.transaction(async (tx) => {
    const record = await tx.refreshTokens.findByHashForUpdate(tokenHash);
    if (!record) {
      throw new AuthError('INVALID_REFRESH_TOKEN');
    }

    if (record.revokedAt !== null || record.replacedById !== null) {
      // Reuse detected! Revoke all active sessions in this token family immediately
      await tx.refreshTokens.revokeFamily(record.familyId, new Date());
      await tx.auditLogs.record('security.refresh_token_reuse_detected', {
        userId: record.userId,
        familyId: record.familyId,
      });
      throw new AuthError('TOKEN_REUSE_DETECTED');
    }

    if (record.expiresAt <= new Date()) {
      throw new AuthError('REFRESH_TOKEN_EXPIRED');
    }

    const nextPair = await issueTokenPair(record.userId, record.tenantId, record.familyId);
    await tx.refreshTokens.markReplaced(record.id, nextPair.refreshTokenId);
    return nextPair;
  });
}
```

### 4.3 Multi-Tenant PostgreSQL Row-Level Security (RLS) Backstop

```sql
-- Enable RLS AND force it even for the table owner (use a dedicated non-superuser app role)
ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_invoices ON invoices
  USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

-- Inside every request transaction (works safely with PgBouncer transaction pooling!):
-- BEGIN;
-- SELECT set_config('app.tenant_id', $1, true); -- `true` scopes strictly to current tx!
-- SELECT * FROM invoices WHERE id = $2;
-- COMMIT;
```

---

## 5. Security & Performance Considerations

- **Zero Credential Enumeration**: Login, password reset, and registration endpoints MUST return uniform error messages and constant-time response timing (always run dummy Argon2id verification on unknown emails).
- **Session Fixation & Logout**: Always regenerate session IDs on privilege escalation (login, MFA step-up, password change) and immediately invalidate server-side refresh families on logout.
- **API Keys & Machine-to-Machine (M2M)**: Prefer OAuth 2.1 Client Credentials / Workload Identity (SPIFFE/SPIRE, AWS IRSA, GCP Workload Identity) over static keys. When issuing customer API keys, prefix them (`sk_live_...`), store only `SHA-256` / `HMAC` hashes, scope permissions tightly, and support dual-key zero-downtime rotation.
- **JWKS Caching**: Cache JWKS responses with bounded TTL + automatic single-flight refresh on unknown `kid` (rate-limited to prevent JWKS-flood DoS).

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Attack Vector / Failure Mode | Production Replacement |
|---|---|---|
| Storing JWTs in `localStorage` | Any XSS steals persistent account access | `__Host-` `HttpOnly; Secure; SameSite=Lax` cookie |
| Verifying JWT without `algorithms` allowlist | `alg: none` or RS256→HS256 key confusion | Explicit `algorithms: ['EdDSA', 'ES256']` |
| Checking `if (user)` without object ownership | IDOR / BOLA cross-tenant data theft | Explicit Policy check + PostgreSQL RLS |
| Storing plaintext refresh tokens / API keys | DB read leak compromises every active user | Store SHA-256 / HMAC-SHA256 hashes only |
| `SET app.tenant_id = ...` without `LOCAL` | Leaks tenant ID across PgBouncer pooled sessions | `SELECT set_config('app.tenant_id', $1, true)` inside TX |
| Decoding JWT via `jwt.decode()` without verify | Forged claims bypass auth completely | Always verify signature + `iss`/`aud`/`exp` |

---

## 7. Verification Checklist

- [ ] OAuth 2.1 flows enforce PKCE (`S256`), `state`, `nonce`, and exact `redirect_uri` matching.
- [ ] Access tokens expire in `<= 15m`, use asymmetric signing (`EdDSA`/`ES256`/`RS256`), and verify `alg`/`iss`/`aud`/`exp`.
- [ ] Refresh tokens rotate on every use, store only hashes in DB, and revoke the entire token family on reuse detection.
- [ ] Passwords use Argon2id + NIST SP 800-63B-4 rules; Passkeys/WebAuthn supported for MFA/passwordless login.
- [ ] Automated negative tests prove Tenant A receives `403`/`404` when requesting Tenant B's resource IDs (zero IDOR).
- [ ] Multi-tenant PostgreSQL tables enforce `ENABLE ROW LEVEL SECURITY` with transaction-scoped `set_config(..., true)`.

<!-- devskill:eof path=sections/backend/auth-identity-iam.md read-check=b3c1e2 -->
