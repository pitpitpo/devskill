# 🛡️ Frontend Security (`frontend-security.md`)

> **Capability Focus**: XSS prevention, strict CSP, Trusted Types, CSRF, token handling, CORS, framing and `postMessage`, third-party scripts, secret leakage
> **Version Policy**: Evergreen — verify browser support and framework defaults (`R-281`, `R-282`)
> **Classification**: Cross-Cutting Frontend Security
> **Applicability**: Web engineers, full-stack teams, security reviewers
> **Governing Rules**: **R-069**, **R-070**, **R-072**, **R-260**, **R-064**
> **Prerequisites**: [`../../security.md`](../../security.md), [`../backend/auth-identity-iam.md`](../backend/auth-identity-iam.md)

---

## 1. Title, Metadata & Scope

The browser runs your code beside attacker-influenced data, third-party scripts and other sites' requests. The failures that matter:

1. **XSS**: attacker text becomes code with the user's full authority.
2. **CSRF**: another site triggers a request that carries the user's cookies.
3. **Leaks**: secrets compiled into bundles, tokens in storage or URLs.
4. **Over-trust**: wildcard origins, unchecked `postMessage`, unrestricted third-party scripts.

Client checks are for usability. Every security decision is repeated on the server.

---

## 2. Core Philosophy & Golden Rules

> **Data stays data. The browser never holds a credential that script can read.**

1. **Use the framework's text binding.** Raw-HTML APIs need a sanitizer and a reviewer.
2. **CSP is the second layer**, not a replacement for encoding (`R-070`).
3. **Sessions live in `HttpOnly; Secure; SameSite` cookies**, not in `localStorage`.
4. **Anything in the bundle is public**, including "public-prefixed" environment variables.
5. **Validate URL schemes** before placing user input in `href`, `src` or a redirect.
6. **Check both the origin and the shape of every message.**

---

## 3. Architecture & Decision Tables

```text
 untrusted data ─► text binding ─► DOM           default
                └► rich HTML ─► sanitizer ─► Trusted Types ─► DOM   exception
 browser ─ HttpOnly cookie ─► BFF ─ access token ─► APIs            token stays server-side
```

### 3.1 Output context

| Context | Safe method | Never |
|---|---|---|
| Text | Framework interpolation, `textContent` | `innerHTML` |
| Attribute | Framework binding, quoted | Unquoted concatenation |
| URL | Parse, then allowlist the scheme | Assume encoding blocks `javascript:` |
| Inline JSON | Escape `<`, U+2028, U+2029 | Plain `JSON.stringify` in a script tag |
| CSS | Custom property with a validated value | Style string concatenation |
| Rich HTML | Maintained sanitizer with an allowlist | Regular expressions |

### 3.2 Credential storage

| Location | Readable by XSS | CSRF exposure | Use |
|---|---|---|---|
| `HttpOnly` cookie (BFF) | No | Yes: needs defense | Default for web apps |
| In-memory variable | Yes, while the page runs | No | Short-lived access token if no BFF is possible |
| `localStorage` / `sessionStorage` | Yes | No | Never for credentials |
| URL | Yes; also logs and referrers | No | Never |

`HttpOnly` stops token theft, not abuse: injected script can still send requests as the user. Preventing XSS remains the main control.

### 3.3 CSRF defense

| Defense | Choose when |
|---|---|
| `SameSite=Lax` + `Origin` check on unsafe methods | Same-site app; baseline |
| Signed token bound to the session | Form apps, older clients, sibling subdomains not fully trusted |
| Required custom header on JSON APIs | API is never called by plain HTML forms |

`SameSite` treats sibling subdomains as same-site. If users can host content on one, use tokens. Never change state on `GET`.

---

## 4. Concrete Production Code & Patterns

### 4.1 Strict CSP with a nonce

```typescript
import { randomBytes } from 'node:crypto';
import type { NextFunction, Request, Response } from 'express';

export function securityHeaders(_req: Request, res: Response, next: NextFunction): void {
  const nonce = randomBytes(16).toString('base64');
  res.locals.cspNonce = nonce;
  res.setHeader(
    'Content-Security-Policy',
    [
      "default-src 'self'",
      `script-src 'nonce-${nonce}' 'strict-dynamic'`,
      "style-src 'self'",
      "img-src 'self' data:",
      "connect-src 'self'",
      "object-src 'none'",
      "base-uri 'none'",
      "form-action 'self'",
      "frame-ancestors 'none'",
      "require-trusted-types-for 'script'",
    ].join('; '),
  );
  res.setHeader('Strict-Transport-Security', 'max-age=31536000; includeSubDomains');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Referrer-Policy', 'strict-origin-when-cross-origin');
  res.setHeader('Permissions-Policy', 'camera=(), microphone=(), geolocation=()');
  next();
}
```

- The nonce is new for every response, so a page cached with its nonce defeats the policy. Static pages use hashes.
- `'strict-dynamic'` lets nonced scripts load others; host allowlists are then ignored, which is the point: they are frequently bypassable.
- Roll out with `Content-Security-Policy-Report-Only`, fix violations, then enforce.
- `'unsafe-inline'` for scripts removes most of the value. `'unsafe-eval'` usually means a build setting needs changing.
- Set `includeSubDomains` only after confirming every subdomain serves HTTPS.

### 4.2 Safe URLs and redirects

```typescript
const SAFE_SCHEMES = new Set(['https:', 'http:', 'mailto:']);

export function safeHref(input: string, base: string): string | null {
  try {
    const url = new URL(input, base);
    return SAFE_SCHEMES.has(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

export function safeRedirect(input: string | null, origin: string): string {
  const home = new URL('/', origin).href;
  if (input === null) return home;
  try {
    const url = new URL(input, origin);
    // Return the absolute URL: "/..//evil.example" is same-origin, but its pathname alone
    // is "//evil.example", which a browser treats as another host.
    return url.origin === origin ? url.href : home;
  } catch {
    return home;
  }
}
```

Parsing matters: `//evil.example` and `/\evil.example` pass a "starts with `/`" check and leave the site.

### 4.3 Rendering user HTML

```typescript
import DOMPurify from 'dompurify';

const policy = window.trustedTypes?.createPolicy('rich-text', {
  createHTML: (dirty: string) =>
    DOMPurify.sanitize(dirty, {
      ALLOWED_TAGS: ['p', 'br', 'strong', 'em', 'ul', 'ol', 'li', 'a', 'code', 'pre'],
      ALLOWED_ATTR: ['href'],
    }),
});

export function renderRichText(target: Element, dirty: string): void {
  if (policy === undefined) {
    // No Trusted Types support: degrade to text rather than bypass the single sanitizing path.
    target.textContent = dirty;
    return;
  }
  target.innerHTML = policy.createHTML(dirty) as unknown as string;
}
```

Sanitize at output: sanitizer rules improve, and stored "clean" HTML does not. A Markdown renderer's output needs sanitizing too. Degrading to text is the conservative choice; a product that must render rich text everywhere can call the sanitizer directly instead.

### 4.4 Origin check for state-changing requests

```typescript
import type { NextFunction, Request, Response } from 'express';

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS']);

export function requireSameOrigin(allowed: ReadonlySet<string>) {
  return (req: Request, res: Response, next: NextFunction): void => {
    if (SAFE_METHODS.has(req.method)) {
      next();
      return;
    }
    const origin = req.get('origin');
    if (origin === undefined || !allowed.has(origin)) {
      res.status(403).json({ title: 'Cross-origin request rejected' });
      return;
    }
    next();
  };
}
```

Apply it only to cookie-authenticated routes. Webhooks and bearer-token clients have no `Origin` and authenticate differently.

### 4.5 `postMessage` and embedded frames

```typescript
import { z } from 'zod';

const ResizeMessage = z.object({ type: z.literal('resize'), height: z.number().int().min(0).max(5000) });

export function listenForResize(frame: HTMLIFrameElement, expectedOrigin: string): () => void {
  const onMessage = (event: MessageEvent<unknown>): void => {
    if (event.origin !== expectedOrigin || event.source !== frame.contentWindow) return;
    const parsed = ResizeMessage.safeParse(event.data);
    if (parsed.success) frame.style.height = `${parsed.data.height}px`;
  };
  window.addEventListener('message', onMessage);
  return () => window.removeEventListener('message', onMessage);
}
```

Send with an explicit target origin, never `'*'`. Sandbox untrusted frames and do not combine `allow-scripts` with `allow-same-origin` for content on your own origin: the frame could remove its own sandbox. Serve user-uploaded HTML or SVG from a separate registrable domain.

### 4.6 CORS

```typescript
const ALLOWED_ORIGINS = new Set(['https://app.example.com', 'https://admin.example.com']);

export function corsHeaders(origin: string | undefined): Record<string, string> {
  if (origin === undefined || !ALLOWED_ORIGINS.has(origin)) return { Vary: 'Origin' };
  return {
    'Access-Control-Allow-Origin': origin,
    'Access-Control-Allow-Credentials': 'true',
    Vary: 'Origin',
  };
}
```

CORS relaxes the same-origin policy; it does not protect the API from non-browser clients. Reflecting any origin with credentials gives every site access. Suffix matches such as `endsWith('example.com')` accept `evilexample.com`.

### 4.7 Third-party scripts

| Control | Use for |
|---|---|
| Self-host a pinned copy | Libraries |
| Subresource Integrity | Fixed-version CDN files |
| Sandboxed iframe on another origin | Widgets, ads |
| Server-side forwarding | Analytics without page script |

SRI cannot protect a script the vendor changes in place. On login and payment pages, allow no third-party script you cannot isolate.

### 4.8 Build-time leakage check

```bash
set -euo pipefail
# Fail the build when a server-only value or a private key marker reaches the client bundle.
if grep -rEl -e 'BEGIN [A-Z ]*PRIVATE KEY' -e "$SERVER_SECRET_CANARY" "$BUNDLE_DIR"; then
  printf 'server secret found in client bundle\n' >&2
  exit 1
fi
```

Build CI with canary values in server-only variables, then search for them. Upload source maps to the error tracker rather than serving them publicly.

---

## 5. Security & Performance Considerations

- Server rendering: never put per-user state in module scope; a concurrent request can read it (`R-253`).
- Serialize only the fields the client needs. Passing a whole database row to a client component publishes it.
- Mark authenticated HTML `Cache-Control: private, no-store` so a shared cache cannot serve it to another user.
- On logout, clear client caches and service-worker data; consider `Clear-Site-Data`.
- Service workers persist. A compromised one outlives the fix, so keep a kill switch that unregisters it.
- Sanitizing large HTML blocks the main thread; do it once on the server or cache by content hash.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-pattern | Failure | Correct approach |
|---|---|---|
| Raw-HTML escape hatch with API data | Stored XSS | Text binding or sanitizer |
| `javascript:` URL in a link prop | Script runs on click | `safeHref` |
| JWT in `localStorage` | Any XSS exfiltrates it | BFF with `HttpOnly` cookie |
| CSP host allowlist with a public CDN | Bypass via hosted libraries | Nonce plus `strict-dynamic` |
| Hiding admin UI as access control | API still callable | Server authorization |
| API secret in a client-exposed variable | Published to everyone | Server proxy |
| Origin compared by substring | Look-alike domain accepted | Exact match |
| Rendering uploaded SVG inline | Script execution | Separate origin or image tag |
| `target="_blank"` to untrusted site in old browsers | Opener access | `rel="noopener"` |

---

## 7. Verification Checklist

- [ ] Every raw-HTML sink is listed and goes through one sanitizer.
- [ ] CSP is enforced with nonces or hashes and without `'unsafe-inline'` scripts.
- [ ] An automated test injects a script payload in each rich field and asserts that it does not run.
- [ ] Sessions use `HttpOnly; Secure; SameSite`; no credentials in web storage or URLs.
- [ ] Unsafe methods reject a foreign `Origin`.
- [ ] CORS uses exact origins; credentials are never combined with reflection.
- [ ] Message handlers check origin, source and schema.
- [ ] Redirect targets are parsed and same-origin.
- [ ] The bundle secret scan runs in CI; authenticated HTML is not publicly cached.

<!-- devskill:eof path=sections/frontend/frontend-security.md read-check=8c9044 -->
