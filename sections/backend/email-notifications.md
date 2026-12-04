# ✉️ Email & Multi-Channel Notification Systems (`email-notifications.md`)

> **Capability Focus**: Transactional vs marketing stream separation, SPF / DKIM / DMARC authentication, provider abstraction and failover, queue-backed idempotent sending, templates and i18n, bounce / complaint webhooks and suppression lists, multi-channel notification service (email / push / SMS / in-app) with a preference center, digests and batching, rate limits, deliverability, testing  
> **Version Policy**: Evergreen standard — mailbox-provider sender requirements and provider APIs change; verify the current published requirements and SDK versions before implementing (`R-281`, `R-282`).  
> **Classification**: Backend Messaging & User-Communication Engineering  
> **Applicability**: Backend Engineers, Platform / Growth Teams, Security Engineers  
> **Governing Rules**: **R-054**, **R-110**, **R-185**, **R-050**, **R-187**, **R-077**, **R-144**, **R-064**, **R-069**, **R-068**  
> **Prerequisites**: Queues, retries and DLQs ([`background-jobs-queues.md`](background-jobs-queues.md)), webhook verification ([`api-design.md`](api-design.md) §8.2), rate limiting ([`resilience-rate-limiting.md`](resilience-rate-limiting.md)), DNS basics  

---

## 1. Title, Metadata & Scope

This standard covers sending messages from an application to its users: account email (verification, password reset, receipts), product notifications across email / mobile push / SMS / in-app, and the infrastructure that keeps those messages delivered and wanted. It does not cover building an SMTP server or running your own outbound mail infrastructure — use an email service provider (ESP) such as Amazon SES, Postmark, SendGrid, Mailgun, or Resend unless you have a dedicated deliverability team.

Notification systems fail in ways that are slow to notice and expensive to undo:

1. **Sending inline in the request**: the provider is slow or down, so signup fails — or the request succeeds, the send throws, and the user never gets the verification mail.
2. **Duplicate sends**: a job retry after a timeout sends the same receipt three times because nothing deduplicates.
3. **Shared reputation**: a marketing blast draws spam complaints and password-reset mail from the same domain and IP starts landing in spam.
4. **Ignoring feedback**: hard bounces and complaints are never processed, the sender keeps mailing dead addresses, and mailbox providers throttle or block the whole domain.
5. **Unauthenticated mail**: missing or misaligned SPF/DKIM/DMARC, so mail is rejected or the domain is trivially spoofed.
6. **Notification fatigue**: every event emits a message on every channel, with no preferences, batching, or caps — users disable everything, including the messages that matter.
7. **Leaky content**: reset tokens in logs, personal data in subject lines and push payloads, user-controlled text rendered unescaped into HTML mail.

---

## 2. Core Philosophy & Golden Rules

> **"A notification is a durable intent first and a delivery attempt second: record it, decide whether and where it should go, send it idempotently, and listen to what the receiving side tells you."**

1. **Never call a provider inside the user's request or database transaction.** Write the intent (outbox/queue) atomically with the business change; a worker delivers it (`R-054`).
2. **Every send has an idempotency key** derived from the business event (`password_reset:{request_id}`), checked before sending and passed to the provider when it supports one.
3. **Separate transactional and marketing streams** — different subdomains, different provider streams/IP pools, different unsubscribe semantics.
4. **Authenticate every sending domain** with SPF, DKIM, and an enforced DMARC policy, with alignment to the visible `From` domain.
5. **Process bounces and complaints automatically** into a suppression list that is consulted on every send. Suppression is a hard gate, not advice.
6. **Product code emits events, not channel calls.** A notification service owns routing: preferences, channel selection, batching, quiet hours, rate caps, and fallbacks.
7. **Users control non-essential messages** per category and channel; essential security and legal messages are clearly defined and exempt from marketing opt-out — and kept strictly to that purpose.
8. **Messages are an untrusted-output surface.** Escape interpolated data, keep secrets short-lived and single-use, and assume email, SMS, and lock-screen push previews are readable by others.

---

## 3. Architecture & Notification Flow

```
 Product code                                                       Channel adapters          Providers
┌──────────────┐  same DB tx    ┌─────────────────────────────────┐
│ domain change│──► outbox ────►│ Notification service            │   ┌─────────────┐
│ + event      │   (event,      │ 1. resolve recipients           │──►│ Email worker│──► ESP A ─(failover)─► ESP B
│ "invoice.paid"   idempotency  │ 2. category → policy            │   ├─────────────┤
└──────────────┘    key)        │ 3. preferences × channel        │──►│ Push worker │──► APNs / FCM
                                │ 4. suppression / consent check  │   ├─────────────┤
                                │ 5. dedupe, digest, quiet hours, │──►│ SMS worker  │──► SMS provider
                                │    per-recipient caps           │   ├─────────────┤
                                │ 6. render (template + locale)   │──►│ In-app      │──► notifications table + realtime
                                │ 7. enqueue per-channel delivery │   └──────┬──────┘
                                └────────────────▲────────────────┘          │ delivery log (status per attempt)
                                                 │                           ▼
                                   ┌─────────────┴───────────────┐   ┌───────────────────────────┐
                                   │ Feedback webhooks (signed)  │◄──│ bounces, complaints,      │
                                   │ → suppression list          │   │ delivered/opened,         │
                                   │ → token invalidation        │   │ unsubscribes, bad tokens  │
                                   └─────────────────────────────┘   └───────────────────────────┘
```

### 3.1 Transactional vs Marketing Separation

| Aspect | Transactional | Marketing / promotional |
|---|---|---|
| Trigger | A specific user action or account event (reset, receipt, security alert, invite) | Sender-initiated to an audience (newsletter, promotion, re-engagement) |
| Consent | Expected as part of the service; no marketing opt-in needed in most regimes, but content must stay non-promotional | Requires the legal basis of the recipient's jurisdiction (opt-in in many); always honours unsubscribe |
| Sending identity | `notify.example.com` (or similar) with its own DKIM key and provider stream | `news.example.com`, separate stream / IP pool |
| Unsubscribe | Not offered for essential mail; category-level preferences for non-essential product notifications | One-click unsubscribe headers plus a visible link, honoured promptly |
| Latency goal | Seconds — a reset mail that arrives after ten minutes is a failed login | Minutes to hours; throttled deliberately |
| Failure priority | Page on sustained failure | Retry later |

Why separate: mailbox providers build reputation per domain, DKIM identity, and IP. Complaints against promotional mail must not be able to delay a password reset. Subdomains of one organizational domain still share some reputation and can share one DMARC policy, which is why they are the usual compromise. "Product notifications" (comment replies, weekly summaries) are a third class: user-triggered but optional — send them through the transactional infrastructure or a stream of their own, with per-category preferences and unsubscribe headers.

### 3.2 Channel Selection Decision Table

| Channel | Good for | Limits | Consent & compliance notes |
|---|---|---|---|
| **Email** | Durable records (receipts, legal), long content, users not in the app | Seconds-to-minutes latency, spam filtering, low urgency | Authentication (SPF/DKIM/DMARC); marketing consent and unsubscribe rules by jurisdiction |
| **Mobile / web push** | Timely, glanceable prompts for engaged users | Requires OS permission and a valid device token; delivery is best-effort; payload size is small; content shows on lock screens | Permission prompt is one-shot on some platforms — ask in context, not at first launch |
| **SMS** | Reaches users without the app; urgent operational alerts | Per-message cost, carrier filtering, no rich content, weak as an authentication factor (SIM swap, interception) | Explicit opt-in, STOP/HELP keyword handling, sender registration requirements in several countries — check per destination |
| **In-app** (inbox / badge / toast) | Everything while the user is active; zero external dependency; the canonical history | Only seen when the app is opened | No external consent; still honour category preferences |
| **Chat / webhook integrations** (Slack, Teams) | Team-level operational notifications | Per-workspace install and permissions | Workspace admin consent |

Routing rule of thumb: in-app is the system of record for every notification; other channels are *escalations* chosen by urgency and preference. A typical fallback chain for an important but non-critical event: in-app immediately → push if the user is not currently active → email if still unread after a delay. Cancel later steps once the notification is read.

### 3.3 Build vs Buy

| Option | Choose when |
|---|---|
| ESP + thin provider abstraction (this document) | Email is the main channel and volume is modest; default |
| Notification infrastructure product (multi-channel routing, preferences, digests as a service) | Several channels, non-trivial preference/digest logic, and no appetite to maintain it |
| In-house notification service (this document, §4.5–§4.7) | Routing rules are product-critical, data must stay in-house, or cost at scale justifies it |
| Marketing automation platform | Campaigns, segmentation, and journeys owned by a marketing team; keep it away from transactional traffic |

---

## 4. Concrete Production Code & Patterns

### 4.1 DNS Authentication Records

```text
; SPF — which hosts may send for the envelope (Return-Path / bounce) domain
bounce.notify.example.com.   TXT   "v=spf1 include:spf.esp-provider.example -all"

; DKIM — public key for the selector the provider signs with (2048-bit RSA or stronger)
s2025a._domainkey.notify.example.com.   CNAME   s2025a.dkim.esp-provider.example.

; DMARC — policy for mail whose visible From is under example.com
_dmarc.example.com.   TXT   "v=DMARC1; p=reject; sp=reject; adkim=r; aspf=r; rua=mailto:dmarc-reports@example.com"

; Domains that never send mail — make spoofing them fail outright
parked-domain.example.   TXT   "v=spf1 -all"
_dmarc.parked-domain.example.   TXT   "v=DMARC1; p=reject"
```

How the three mechanisms fit together:

- **SPF** authorizes sending IPs for the *envelope sender* domain (the bounce address), which users never see. It breaks on forwarding. Evaluation is limited to ten DNS-querying mechanisms; nested `include:` chains that exceed the limit cause a permanent error, so keep the record flat and remove providers you no longer use. One SPF record per name — two records is an error.
- **DKIM** signs selected headers and the body with a domain key; it survives forwarding as long as the content is not modified. Use provider-managed CNAME selectors where offered so keys can rotate without DNS changes; otherwise rotate by publishing a new selector, switching signing, then retiring the old one.
- **DMARC** ties them to the visible `From` domain: a message passes if SPF *or* DKIM passes **and** that mechanism's domain *aligns* with the `From` domain (same organizational domain under relaxed alignment). It also tells receivers what to do on failure and where to send aggregate reports.
- **Rollout**: publish `p=none` with a `rua` address, read aggregate reports until every legitimate source (ESP, CRM, support desk, invoicing tool) passes with alignment, then move to `quarantine` and finally `reject`. Jumping straight to `reject` blocks forgotten legitimate senders.
- Configure a **custom Return-Path / bounce domain** and custom DKIM domain at the ESP; the provider's shared defaults authenticate the *provider's* domain and fail alignment with yours.

Large mailbox providers publish bulk-sender requirements (authentication, alignment, one-click unsubscribe for promotional mail, and complaint-rate ceilings). Treat their current published documents as the specification; this section describes the mechanisms they build on.

### 4.2 Schema

```sql
CREATE TABLE notification_outbox (              -- written in the same transaction as the business change
  id               uuid PRIMARY KEY,
  idempotency_key  text NOT NULL UNIQUE,        -- e.g. 'invoice.paid:inv_8842'
  tenant_id        uuid NOT NULL,
  recipient_id     uuid NOT NULL,
  category         text NOT NULL,               -- 'security.password_reset', 'billing.receipt', 'social.comment'
  payload          jsonb NOT NULL,              -- template variables: IDs and display data, no secrets at rest
  created_at       timestamptz NOT NULL DEFAULT now(),
  dispatched_at    timestamptz
);

CREATE TABLE deliveries (                       -- one row per (notification, channel)
  id               uuid PRIMARY KEY,
  notification_id  uuid NOT NULL REFERENCES notification_outbox(id),
  channel          text NOT NULL CHECK (channel IN ('email','push','sms','in_app')),
  status           text NOT NULL CHECK (status IN ('queued','sent','delivered','bounced','complained','failed','suppressed','skipped')),
  provider         text,
  provider_message_id text,
  attempts         int NOT NULL DEFAULT 0,
  last_error       text,
  updated_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (notification_id, channel)             -- the dedupe guarantee for sends
);
CREATE INDEX deliveries_provider_msg ON deliveries (provider, provider_message_id);

CREATE TABLE suppressions (
  channel     text NOT NULL,
  address_hash bytea NOT NULL,                  -- SHA-256 of the normalized address / phone number
  reason      text NOT NULL CHECK (reason IN ('hard_bounce','complaint','unsubscribe','manual','invalid')),
  scope       text NOT NULL DEFAULT 'all',      -- 'all' or a category group such as 'marketing'
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (channel, address_hash, scope)
);

CREATE TABLE notification_preferences (
  user_id    uuid NOT NULL,
  category   text NOT NULL,                     -- preference category, coarser than the event type
  channel    text NOT NULL,
  enabled    boolean NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, category, channel)
);
```

Suppressions are keyed by a hash of the address so the list survives account deletion without retaining the address in clear (`R-077`), and so a re-registered address is still suppressed.

### 4.3 Provider Abstraction with Failover (TypeScript)

```ts
export interface EmailMessage {
  readonly idempotencyKey: string;
  readonly stream: 'transactional' | 'marketing';
  readonly from: string;
  readonly to: string;
  readonly subject: string;
  readonly html: string;
  readonly text: string;
  readonly headers?: Readonly<Record<string, string>>;
  readonly tags?: Readonly<Record<string, string>>; // low-cardinality: category, template version
}

export interface SendResult {
  readonly provider: string;
  readonly providerMessageId: string;
}

export class PermanentSendError extends Error {}  // bad address, rejected content: do not retry or fail over
export class TransientSendError extends Error {}  // timeout, 5xx, throttled: retry / fail over

export interface EmailProvider {
  readonly name: string;
  send(message: EmailMessage, signal: AbortSignal): Promise<SendResult>;
}

const PROVIDER_TIMEOUT_MS = 10_000; // starting point; above typical ESP API latency, below the job visibility timeout

export class FailoverEmailSender {
  constructor(private readonly providers: readonly EmailProvider[]) {
    if (providers.length === 0) throw new Error('at least one email provider is required');
  }

  async send(message: EmailMessage): Promise<SendResult> {
    let lastError: unknown;
    for (const provider of this.providers) {
      try {
        return await provider.send(message, AbortSignal.timeout(PROVIDER_TIMEOUT_MS));
      } catch (err) {
        if (err instanceof PermanentSendError) throw err; // a second provider will not fix a bad recipient
        lastError = err;
      }
    }
    throw new TransientSendError('all email providers failed', { cause: lastError });
  }
}
```

Failover caveats that the abstraction cannot hide: every provider needs its own DKIM selector and SPF include published in advance; the standby must carry a trickle of real traffic or its reputation is cold when you need it; feedback webhooks arrive in different formats and must all be mapped to the same internal events (§4.6); a timeout is an *unknown* outcome — failing over after a timeout can produce a duplicate, which is acceptable for a receipt and a reason to prefer the provider's own idempotency support where it exists. Wrap each adapter with a circuit breaker ([`resilience-rate-limiting.md`](resilience-rate-limiting.md)) so a failing primary is skipped quickly instead of timing out on every message.

### 4.4 Idempotent Email Delivery Worker (TypeScript)

```ts
import type { Pool } from 'pg';
import type { Logger } from 'pino';
import { createHash } from 'node:crypto';
import { FailoverEmailSender, PermanentSendError, type EmailMessage } from './email-provider';

export interface EmailJob {
  readonly deliveryId: string;
  readonly message: EmailMessage;
  readonly suppressionScope: 'all' | 'marketing';
}

const hashAddress = (address: string): Buffer =>
  createHash('sha256').update(address.trim().toLowerCase()).digest();

export async function handleEmailJob(db: Pool, sender: FailoverEmailSender, logger: Logger, job: EmailJob): Promise<void> {
  // 1. Claim: only a 'queued' delivery may be sent. A redelivered job for a finished row is a no-op.
  const claim = await db.query(
    `UPDATE deliveries SET attempts = attempts + 1, updated_at = now()
      WHERE id = $1 AND channel = 'email' AND status = 'queued'`,
    [job.deliveryId],
  );
  if (claim.rowCount !== 1) return;

  // 2. Suppression is checked at SEND time, not enqueue time: a bounce may have arrived in between.
  const suppressed = await db.query(
    `SELECT 1 FROM suppressions WHERE channel = 'email' AND address_hash = $1 AND scope IN ('all', $2) LIMIT 1`,
    [hashAddress(job.message.to), job.suppressionScope],
  );
  if (suppressed.rowCount && suppressed.rowCount > 0) {
    await db.query(`UPDATE deliveries SET status = 'suppressed', updated_at = now() WHERE id = $1`, [job.deliveryId]);
    return;
  }

  try {
    const result = await sender.send(job.message);
    await db.query(
      `UPDATE deliveries SET status = 'sent', provider = $2, provider_message_id = $3, updated_at = now() WHERE id = $1`,
      [job.deliveryId, result.provider, result.providerMessageId],
    );
  } catch (err) {
    if (err instanceof PermanentSendError) {
      await db.query(
        `UPDATE deliveries SET status = 'failed', last_error = $2, updated_at = now() WHERE id = $1`,
        [job.deliveryId, err.message.slice(0, 500)],
      );
      logger.warn({ deliveryId: job.deliveryId, err }, 'email permanently rejected');
      return; // do not retry
    }
    throw err; // transient: status stays 'queued'; the queue retries with exponential backoff + jitter, then DLQ
  }
}
```

Residual duplicate window: if the process dies after the provider accepted the message but before the `sent` update, the retry sends again. Close it by passing `idempotencyKey` to providers that support idempotent sends; otherwise accept at-least-once for email and make content safe to receive twice. `sent` means "accepted by the provider", not "in the inbox" — `delivered`, `bounced`, and `complained` arrive later via webhooks. Time-sensitive messages carry an expiry: a password-reset mail delayed past its token lifetime is dropped, not sent late.

### 4.5 Routing: Preferences, Quiet Hours, and Channel Policy (Python)

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from enum import Enum
from zoneinfo import ZoneInfo


class Channel(str, Enum):
    EMAIL = "email"
    PUSH = "push"
    SMS = "sms"
    IN_APP = "in_app"


@dataclass(frozen=True, slots=True)
class CategoryPolicy:
    """Static, code-reviewed policy per notification category."""

    preference_category: str            # what the user sees in the preference center
    default_channels: frozenset[Channel]
    mandatory_channels: frozenset[Channel] = frozenset()   # cannot be disabled (security / legal)
    respects_quiet_hours: bool = True
    digestible: bool = False


POLICIES: dict[str, CategoryPolicy] = {
    "security.password_reset": CategoryPolicy(
        "security", frozenset({Channel.EMAIL}), mandatory_channels=frozenset({Channel.EMAIL}),
        respects_quiet_hours=False,
    ),
    "billing.receipt": CategoryPolicy(
        "billing", frozenset({Channel.EMAIL, Channel.IN_APP}), mandatory_channels=frozenset({Channel.EMAIL}),
    ),
    "social.comment": CategoryPolicy(
        "activity", frozenset({Channel.IN_APP, Channel.PUSH, Channel.EMAIL}), digestible=True,
    ),
}


@dataclass(frozen=True, slots=True)
class Recipient:
    user_id: str
    timezone: str                                   # IANA name, e.g. 'Europe/Berlin'
    quiet_start: time | None
    quiet_end: time | None
    reachable: frozenset[Channel]                   # verified email, valid push token, opted-in phone
    preferences: dict[tuple[str, Channel], bool]    # (preference_category, channel) -> enabled


@dataclass(frozen=True, slots=True)
class RoutingDecision:
    send_now: frozenset[Channel]
    deferred: frozenset[Channel]                    # held until quiet hours end
    skipped: dict[Channel, str]                     # channel -> reason, recorded for support and audits


INTERRUPTING = frozenset({Channel.PUSH, Channel.SMS})


def in_quiet_hours(recipient: Recipient, now_utc: datetime) -> bool:
    if recipient.quiet_start is None or recipient.quiet_end is None:
        return False
    local = now_utc.astimezone(ZoneInfo(recipient.timezone)).time()
    start, end = recipient.quiet_start, recipient.quiet_end
    if start <= end:
        return start <= local < end
    return local >= start or local < end            # window wraps midnight, e.g. 22:00-07:00


def route(category: str, recipient: Recipient, now_utc: datetime) -> RoutingDecision:
    policy = POLICIES.get(category)
    if policy is None:
        raise KeyError(f"unknown notification category {category!r}")  # fail closed: no policy, no send

    send_now: set[Channel] = set()
    deferred: set[Channel] = set()
    skipped: dict[Channel, str] = {}
    quiet = policy.respects_quiet_hours and in_quiet_hours(recipient, now_utc)

    for channel in policy.default_channels | policy.mandatory_channels:
        mandatory = channel in policy.mandatory_channels
        if channel not in recipient.reachable:
            skipped[channel] = "unreachable"
            continue
        enabled = recipient.preferences.get((policy.preference_category, channel), True)
        if not enabled and not mandatory:
            skipped[channel] = "user_preference"
            continue
        if quiet and channel in INTERRUPTING and not mandatory:
            deferred.add(channel)
            continue
        send_now.add(channel)

    return RoutingDecision(frozenset(send_now), frozenset(deferred), skipped)
```

Preference-center rules: preferences are per *category* × *channel*, with a handful of categories users can understand (not one toggle per event type); new categories need an explicit default decided in review; mandatory categories are few, named in policy code, and never used to carry promotion; every non-mandatory email links to the preference center and carries unsubscribe headers; preference changes take effect on the next routing decision — do not cache them beyond seconds. Record `skipped` reasons: "why didn't I get the email?" is the most common support question for this system.

### 4.6 Bounce, Complaint, and Token Feedback Handling (Python)

```python
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from enum import Enum

import psycopg

SOFT_BOUNCE_SUPPRESS_THRESHOLD = 3   # consecutive soft bounces before treating the address as dead; tune per audience


class FeedbackType(str, Enum):
    DELIVERED = "delivered"
    HARD_BOUNCE = "hard_bounce"      # permanent: mailbox does not exist, domain invalid
    SOFT_BOUNCE = "soft_bounce"      # temporary: mailbox full, greylisting, message too large
    COMPLAINT = "complaint"          # recipient pressed "report spam"
    UNSUBSCRIBE = "unsubscribe"      # one-click / list-unsubscribe via the provider


@dataclass(frozen=True, slots=True)
class Feedback:
    """Provider-neutral event. Each provider adapter maps its webhook format to this."""

    provider: str
    provider_event_id: str
    provider_message_id: str
    type: FeedbackType
    address: str


def verify_signature(secret: bytes, raw_body: bytes, signature_hex: str) -> bool:
    """Generic HMAC check; use the provider's documented scheme (some sign timestamp + body)."""
    expected = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_hex)


def address_hash(address: str) -> bytes:
    return hashlib.sha256(address.strip().lower().encode("utf-8")).digest()


def apply_feedback(conn: psycopg.Connection, event: Feedback) -> None:
    with conn.transaction():
        # Dedupe: providers redeliver webhooks.
        seen = conn.execute(
            "INSERT INTO provider_feedback_events (provider, event_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (event.provider, event.provider_event_id),
        )
        if seen.rowcount == 0:
            return

        hashed = address_hash(event.address)

        if event.type is FeedbackType.DELIVERED:
            conn.execute(
                "UPDATE deliveries SET status = 'delivered', updated_at = now()"
                " WHERE provider = %s AND provider_message_id = %s AND status = 'sent'",
                (event.provider, event.provider_message_id),
            )
            conn.execute("DELETE FROM soft_bounce_counters WHERE address_hash = %s", (hashed,))
            return

        if event.type is FeedbackType.SOFT_BOUNCE:
            row = conn.execute(
                """INSERT INTO soft_bounce_counters (address_hash, consecutive) VALUES (%s, 1)
                   ON CONFLICT (address_hash) DO UPDATE SET consecutive = soft_bounce_counters.consecutive + 1
                   RETURNING consecutive""",
                (hashed,),
            ).fetchone()
            if row is None or row[0] < SOFT_BOUNCE_SUPPRESS_THRESHOLD:
                return
            reason, scope, status = "hard_bounce", "all", "bounced"
        elif event.type is FeedbackType.HARD_BOUNCE:
            reason, scope, status = "hard_bounce", "all", "bounced"
        elif event.type is FeedbackType.COMPLAINT:
            # Suppress everything optional immediately. Essential security mail stays possible
            # only if policy explicitly allows it; default here is to stop all mail.
            reason, scope, status = "complaint", "all", "complained"
        else:
            reason, scope, status = "unsubscribe", "marketing", "delivered"

        conn.execute(
            """INSERT INTO suppressions (channel, address_hash, reason, scope) VALUES ('email', %s, %s, %s)
               ON CONFLICT (channel, address_hash, scope) DO NOTHING""",
            (hashed, reason, scope),
        )
        conn.execute(
            "UPDATE deliveries SET status = %s, updated_at = now() WHERE provider = %s AND provider_message_id = %s",
            (status, event.provider, event.provider_message_id),
        )
```

Operational rules: the webhook endpoint verifies signatures on the raw body and persists before acknowledging, exactly as for payment webhooks ([`payments-billing.md`](payments-billing.md) §4.3). A **hard bounce** suppresses immediately — repeatedly mailing non-existent addresses is one of the clearest negative reputation signals. A **complaint** suppresses immediately and is a product signal: a rising complaint rate on one category means that category is unwanted. Mark the user's email as unverified after a hard bounce so the UI can ask for a new address. Removing a suppression is a deliberate, audited action (user re-confirms the address), never an automatic expiry for complaints. Provider-side suppression lists exist too; keep your own as the source of truth so it survives a provider change.

Other channels have the same loop: **push** — when APNs or FCM reports a token as unregistered/invalid, delete that token immediately; continuing to send to dead tokens degrades delivery and wastes quota. **SMS** — process STOP/opt-out keywords from inbound messages or provider events into the suppression list, and treat permanent carrier errors like hard bounces.

### 4.7 Digests, Batching, and Per-Recipient Caps

```
 event ──► digestible? ──no──► send now (subject to caps)
              │yes
              ▼
     pending_digest_items (user, digest_key, item, created_at)
              │
     scheduler: flush when  window elapsed (e.g. 15 min since FIRST item)
                        OR  item count reached (e.g. 20)
                        OR  user's scheduled digest time (daily 09:00 local)
              ▼
     ONE notification summarizing N items ──► normal routing
```

- **Digest key** groups what a user would consider one thread: `(user, category, object)` — "5 new comments on *Q3 plan*" rather than five mails.
- **Leading-edge vs trailing-edge**: send the first event immediately and batch followers for a window (responsive, at most one extra message), or hold everything for the window (fewest messages, adds delay). Pick per category.
- **Flush from the first item's timestamp**, not the last; a window that resets on every event never closes during a busy thread.
- **Cancel on read**: if the user viewed the item in-app before the flush, drop it from the digest.
- **Per-recipient frequency caps** (for example, at most N non-essential pushes per hour and M emails per day — product decisions, enforced with the limiter in [`resilience-rate-limiting.md`](resilience-rate-limiting.md)) apply after digesting. Over-cap messages downgrade to in-app only rather than being queued for later, which would just move the flood.
- **Collapse on the device**: push providers support collapse/thread identifiers so a newer notification replaces an older one for the same subject.

### 4.8 Templates, i18n, and Message Content

- **Templates live in the repository**, are versioned, reviewed, and rendered by the notification service — not edited ad hoc in a provider dashboard for transactional mail. Each send records the template ID and version.
- **Typed template inputs**: every template declares a schema for its variables; rendering fails (and alerts) on missing fields instead of sending "Hello {{first_name}}".
- **Auto-escape by default** (`R-069`). Display names, team names, and comment excerpts are attacker-controlled; unescaped, they inject links and markup into mail sent from your domain. Strip line breaks from anything placed in a header such as the subject.
- **Always send a `text/plain` alternative** alongside HTML; it helps accessibility, some clients, and spam scoring.
- **HTML email is its own platform**: table-based or framework-generated layouts (MJML, React Email and similar compile to client-safe HTML), inline styles, no JavaScript, absolute HTTPS image URLs, meaningful `alt` text, and a design that survives blocked images and dark mode.
- **Locale resolution**: explicit user preference → account/tenant default → fallback locale. Never infer from the IP at send time. Missing translation keys fall back per key and are reported.
- **Use a message-format library with plural and gender rules** (ICU MessageFormat or equivalent) instead of concatenating fragments; word order and plural categories differ across languages.
- **Localize dates, times, numbers, and currency** in the recipient's locale and time zone, stating the zone when a time matters. Right-to-left locales need `dir="rtl"` on the layout.
- **Links**: built from a configured canonical base URL, never from the incoming request's `Host` header (host-header injection yields password-reset links pointing at an attacker's domain). Action links carry single-use, short-lived, hashed-at-rest tokens.
- **Headers for optional mail**: `List-Unsubscribe` with an HTTPS URL plus `List-Unsubscribe-Post: List-Unsubscribe=One-Click`, and the endpoint must unsubscribe on a POST without requiring login. Use a stable `From` address and a monitored `Reply-To` (avoid no-reply where a reply is plausible).

### 4.9 Testing

- **Local and CI**: point the SMTP/API adapter at a capture tool (Mailpit, MailHog, or a provider sandbox) and assert on the captured message — recipients, subject, links, both MIME parts. No test may be able to reach a real recipient: non-production environments enforce a recipient allowlist or rewrite all recipients to a sink address at the adapter level.
- **Unit**: routing (`route` in §4.5) is pure — table-test preference combinations, mandatory categories, and quiet-hour windows that wrap midnight and cross DST changes. Template rendering tests cover missing variables, escaping of hostile input, every supported locale, and long strings.
- **Idempotency**: run the same job twice and assert a single provider call; deliver the same feedback webhook twice and assert one suppression row.
- **Feedback loop**: use the provider's simulator addresses (most ESPs offer addresses that generate bounces and complaints) in a staging environment to exercise the webhook path end to end.
- **Rendering**: snapshot the compiled HTML and review diffs; spot-check real clients or a rendering-preview service for layout-sensitive templates.
- **Deliverability checks before launch**: send to seed mailboxes at the major providers and inspect the `Authentication-Results` header for `spf=pass`, `dkim=pass`, `dmarc=pass` with your domain aligned.
- **Load**: verify that a burst (bulk invite, incident broadcast) is throttled to provider limits and does not starve password-reset traffic — separate queues or priorities per stream.

---

## 5. Security & Performance Considerations

- **Secrets and tokens**: provider API keys from a secret manager, scoped to sending only (`R-064`). Reset/verification tokens are random, single-use, short-lived, stored hashed, and never logged; log the delivery ID, not the rendered body (`R-144`).
- **Account enumeration**: "forgot password" and "resend verification" return the same response whether or not the address exists; send a "someone tried to reset" notice only to registered addresses.
- **Abuse as a mail cannon**: any endpoint that sends a message to a caller-supplied address or phone number (signup, invite, share-by-email, OTP) is an abuse vector — email bombing of a victim, SMS cost pumping. Rate limit per sender, per recipient, and per IP (`R-068`); cap invites per account age; require verification before allowing outbound invitations at volume; restrict SMS destinations to countries you serve.
- **Sensitive content**: email and SMS are not confidential channels and push previews appear on lock screens. Send a prompt and a link to authenticated content rather than the sensitive data itself; keep personal data out of subject lines and push titles.
- **Webhook endpoints** for provider feedback verify signatures, tolerate replays, and are rate limited; an unauthenticated bounce webhook lets anyone suppress arbitrary users' mail.
- **Tracking**: open tracking (pixels) is unreliable because of client-side image proxying and prefetching, and click tracking rewrites links through a redirect domain. Disable both on security mail; where used, serve the tracking domain under your own authenticated domain and account for privacy-consent requirements.
- **Throughput and fairness**: providers enforce per-second send rates and daily quotas; mailbox providers additionally throttle senders whose volume jumps. Use a rate-limited worker pool per provider and per stream, respect `429`/throttle responses with backoff, and give transactional queues strict priority over bulk.
- **Warm-up**: a new sending domain or dedicated IP has no reputation. Ramp volume gradually over days to weeks, starting with the most engaged recipients; shared IP pools avoid IP warm-up but not domain warm-up.
- **List hygiene**: confirm addresses at signup (double opt-in for marketing lists), suppress on hard bounce, and stop mailing long-unengaged recipients — sustained sending to inactive mailboxes drags reputation down and can hit recycled spam-trap addresses.
- **Monitoring**: per stream and per provider, track accepted, delivered, bounce rate, complaint rate, deferral rate, queue age, and time-to-send for transactional mail; alert on queue age for the transactional stream and on step changes in bounce/complaint rates. Use mailbox-provider postmaster tooling and DMARC aggregate reports as external views of reputation.
- **Retention**: delivery logs contain personal data; define retention (long enough for support and audit, not indefinite) and include them in erasure requests.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| `await sendEmail()` inside the request handler / DB transaction | Provider latency or outage fails signups; rollback after send leaves a mail about something that never happened | Outbox in the same transaction + worker |
| Retrying sends with no idempotency | Duplicate receipts and alerts | `UNIQUE (notification_id, channel)` claim + provider idempotency key |
| Marketing and transactional on one domain/IP/stream | Complaints push password resets into spam | Separate subdomains, DKIM identities, and provider streams |
| Provider default (shared) DKIM/Return-Path | DMARC alignment fails; mail rejected or spoofable | Custom DKIM and bounce domains aligned to `From` |
| DMARC left at `p=none` indefinitely | Domain remains spoofable | Monitor reports, then enforce `quarantine` → `reject` |
| Multiple SPF records or more than ten lookups | SPF permanent error; authentication fails intermittently | One flat record; prune unused includes |
| Ignoring bounce/complaint webhooks | Reputation decay, throttling, blocklisting | Automatic suppression list checked at send time |
| Suppression checked only at enqueue | Mail sent to an address that bounced minutes earlier | Check in the delivery worker |
| Product code calls channel APIs directly | No preferences, caps, digests, or audit; every team reinvents routing | Emit events to a notification service with category policies |
| One global "notifications on/off" switch | Users turn off everything, including useful mail | Category × channel preference matrix; mandatory set kept minimal |
| Promotional content inside "transactional" mail | Legal exposure; complaints against the critical stream | Keep streams' content pure |
| Unsubscribe requiring login or multiple steps | Users press "spam" instead | One-click header + POST endpoint without authentication |
| Reset link built from the request `Host` header | Token sent to the user inside an attacker-controlled URL | Canonical base URL from configuration |
| User-controlled text unescaped in templates | Phishing content and links sent from your domain | Auto-escaping templates; strip newlines in headers |
| Non-production environment with live provider keys and real addresses | Test mail reaches customers | Sandbox keys, recipient allowlist or sink rewrite |
| Sending to dead push tokens / opted-out phone numbers forever | Wasted quota, degraded delivery, compliance issues | Delete invalid tokens; honour STOP into suppressions |
| Digest window that resets on each event | Digest never sends during active threads | Fixed window from the first item + max item count |
| SMS OTP as the only second factor | SIM-swap and interception account takeover | Passkeys/TOTP first ([`auth-identity-iam.md`](auth-identity-iam.md)); SMS as fallback only |

---

## 7. Verification Checklist

- [ ] No provider call happens in a request handler or inside a database transaction; notifications are written to an outbox atomically with the business change.
- [ ] Each delivery is claimed through a unique `(notification, channel)` row and a business-derived idempotency key; a replayed job produces no second send.
- [ ] Transactional and marketing mail use separate subdomains, DKIM identities, and provider streams; transactional queues have priority.
- [ ] SPF (single record, within the lookup limit), DKIM (custom domain, rotatable selector), and DMARC (aligned, at `quarantine` or `reject`, with reports monitored) are in place for every sending domain; non-sending domains publish reject policies.
- [ ] Bounce, complaint, and unsubscribe webhooks are signature-verified, deduplicated, and feed a suppression list that the worker checks immediately before sending.
- [ ] Invalid push tokens are removed on provider feedback; SMS opt-out keywords are honoured.
- [ ] Product code emits categorized events; routing applies category policy, user preferences, reachability, quiet hours, and per-recipient caps, and records skip reasons.
- [ ] The preference center exposes category × channel controls; mandatory categories are minimal and contain no promotional content.
- [ ] Optional email carries `List-Unsubscribe` and `List-Unsubscribe-Post` headers with a working one-click endpoint.
- [ ] Digestible categories batch by a stable key with a fixed window and item cap, and drop items already read.
- [ ] Templates are versioned in the repository, auto-escaped, schema-validated, localized with plural-aware formatting, and include a plain-text part.
- [ ] Links use a configured canonical base URL; action tokens are single-use, short-lived, hashed at rest, and never logged.
- [ ] Endpoints that trigger messages to arbitrary addresses or numbers are rate limited per sender, recipient, and IP, and do not reveal whether an account exists.
- [ ] Non-production environments cannot deliver to real recipients; tests assert on captured messages and exercise the bounce/complaint path.
- [ ] Dashboards and alerts cover queue age, send latency, bounce rate, complaint rate, and provider errors per stream.

<!-- devskill:eof path=sections/backend/email-notifications.md read-check=c6cb97 -->
