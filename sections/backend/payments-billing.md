# 💳 Payments, Billing & Subscription Architecture (`payments-billing.md`)

> **Capability Focus**: PSP integration models and PCI scope, idempotent money movement, webhook inbox processing, payment state machines, subscriptions / proration / dunning, usage metering, integer-minor-unit money, internal ledger + reconciliation, refunds / disputes, tax & invoicing, entitlement sync  
> **Version Policy**: Evergreen standard — PSP SDK calls shown here are illustrative; verify the current stable SDK, API version, and PCI DSS edition before implementing (`R-281`, `R-282`).  
> **Classification**: Backend Financial Integrity & Integration Engineering  
> **Applicability**: Backend Engineers, SaaS / Marketplace Teams, Finance-Systems Engineers  
> **Governing Rules**: **R-110**, **R-184**, **R-185**, **R-220**, **R-221**, **R-152**, **R-144**, **R-064**, **R-060**, **R-093**  
> **Prerequisites**: Idempotency keys and webhook signatures ([`api-design.md`](api-design.md) §8), queues and retries ([`background-jobs-queues.md`](background-jobs-queues.md)), double-entry accounting ([`../erp-enterprise/core-accounting-ledger.md`](../erp-enterprise/core-accounting-ledger.md)), PostgreSQL transactions ([`../database/postgresql-mastery.md`](../database/postgresql-mastery.md))  

---

## 1. Title, Metadata & Scope

This standard covers how an application takes money through a payment service provider (PSP — Stripe, Adyen, Braintree, Paddle, Mollie and similar), keeps its own records correct, and grants access based on what was actually paid. It does not cover becoming a payment facilitator, card-network rules in depth, or jurisdiction-specific legal advice; where those matter the text says so and tells you who to ask.

Payment code fails differently from other backend code. The recurring failure classes are:

1. **Duplicate money movement**: a timeout on "create charge" is retried without an idempotency key, and the customer is charged twice.
2. **Trusting the browser**: access is granted on the client-side redirect to `/success`, which a user can open directly, instead of on a verified server-side event.
3. **Webhook naivety**: handlers assume exactly-once, in-order delivery. Providers deliver at-least-once and do not promise ordering.
4. **Floating-point money**: `0.1 + 0.2` style drift, or treating every currency as having two decimal places.
5. **No independent record**: the PSP dashboard is the only source of truth, so nobody can tell whether payouts match what the application thinks it sold.
6. **Entitlement drift**: the subscription was cancelled or charged back at the PSP, but the local `plan = 'pro'` flag never changed.
7. **Accidental PCI scope**: raw card numbers pass through application servers or logs because a form posted to the wrong place.

Idempotency-key middleware and generic HMAC webhook verification are specified in [`api-design.md`](api-design.md) §8; this document builds on them rather than restating them.

---

## 2. Core Philosophy & Golden Rules

> **"The PSP moves the money; your ledger explains it; verified server-side events — never the browser — decide what the customer gets."**

1. **Keep card data off your servers.** Choose the integration model with the smallest PCI footprint that meets the product need (§3). Never log, store, or proxy primary account numbers (PAN) or CVC unless you have deliberately taken on that compliance burden.
2. **Every money-moving call carries an idempotency key derived from your own durable record**, not generated fresh per attempt. A key generated inside the retry loop protects nothing.
3. **Webhooks are an at-least-once, unordered event stream.** Verify the signature on the raw bytes, persist the event, acknowledge fast, process asynchronously, dedupe by event ID, and make every handler safe to run twice and out of order.
4. **Payment status is a state machine with guarded transitions.** A late `processing` event must never overwrite `succeeded`.
5. **Money is an integer count of minor units plus an ISO 4217 currency code.** No floats anywhere in the path, including JSON parsing and spreadsheet exports (`R-220`).
6. **Maintain an append-only internal ledger and reconcile it against PSP reports on a schedule.** Unexplained differences are incidents, not rounding noise.
7. **Entitlements are derived state.** Compute access from subscription/payment records, update them from events, and run a periodic reconciliation so a missed webhook heals itself.
8. **Refunds, disputes, and credits are new records, never edits.** Finalized invoices and posted ledger entries are immutable; corrections are compensating entries (`R-152`).

---

## 3. Architecture & Payment Flow

```
 Browser / App                 Your Backend                          PSP
┌──────────────┐   1. create   ┌─────────────────────────┐  2. create intent/session
│ Checkout UI  │──────────────►│ Orders API              │──────(Idempotency-Key)────►┌──────────┐
│ (hosted page │               │  order row = PENDING    │◄────── client secret ──────│          │
│  or PSP      │◄── 3. secret ─│                         │                            │   PSP    │
│  fields)     │               └─────────────────────────┘                            │          │
│              │── 4. card data goes DIRECTLY to PSP (never to your backend) ────────►│          │
└──────────────┘                                                                      └────┬─────┘
                               ┌─────────────────────────┐   5. signed webhook             │
                               │ Webhook endpoint        │◄────────────────────────────────┘
                               │  verify sig on raw body │
                               │  INSERT psp_events      │── 200 fast
                               │  (dedupe on event_id)   │
                               └───────────┬─────────────┘
                                           ▼
                               ┌─────────────────────────┐
                               │ Event worker (inbox)    │
                               │  guarded state change   │──► ledger entries (double-entry)
                               │  in ONE DB transaction  │──► entitlements upsert
                               └───────────┬─────────────┘──► outbox: receipt email, analytics
                                           ▼
                               ┌─────────────────────────┐
                               │ Scheduled reconciliation│◄── PSP balance / payout reports
                               │  ledger vs PSP vs bank  │
                               └─────────────────────────┘
```

### 3.1 Integration Model Decision Table (and what it does to PCI scope)

PCI DSS applies to every merchant that accepts cards; the integration model changes *how much* of it you must evidence. The self-assessment questionnaire (SAQ) mapping below is the commonly cited one — **your acquirer or a Qualified Security Assessor decides your actual obligations**, and the mapping has shifted between PCI DSS editions, so confirm against the current documents.

| Model | How card data flows | Typical PCI burden | Choose when | Cost |
|---|---|---|---|---|
| **Hosted checkout / redirect** (PSP-hosted payment page, payment links) | Customer leaves your page; PSP serves the entire form | Smallest (commonly SAQ A) | Default for new products, B2B SaaS, low-volume, small teams | Limited UI control; redirect in the flow |
| **Embedded PSP fields** (iframe-based elements/drop-in/hosted fields) | Your page hosts PSP-served iframes; PAN goes browser → PSP | Small (commonly SAQ A), but *your page* loads the PSP script, so the integrity of that page and its scripts is in scope | You need the form inline in your own checkout | You own script hygiene on the payment page (CSP, dependency control, tamper detection) |
| **Your own form posting directly to the PSP** (client-side tokenization without PSP-served fields) | Your DOM elements touch the PAN before it is sent | Materially larger (commonly SAQ A-EP) | Rarely justified today | Your front-end is a card-data environment |
| **Direct API with raw PAN through your servers** | Browser → your backend → PSP | Largest (commonly SAQ D); network segmentation, scanning, audit | You are a platform with a specific need (custom vaulting, multi-PSP routing with your own vault) and a compliance team | Ongoing audit and engineering cost |
| **Merchant of record** (Paddle-style reseller) | Reseller sells to the customer; you receive payouts | Reseller carries card and much of the sales-tax burden | Small team selling software globally and unwilling to run tax compliance | Higher fees, less control over checkout, billing data lives with the reseller |

Decision rule: start with hosted checkout; move to embedded fields only when conversion or UX evidence justifies owning payment-page integrity; treat anything where your code can read a PAN as a separate, deliberately funded project.

### 3.2 Who Owns the Billing Logic?

| Option | You build | Provider owns | Choose when |
|---|---|---|---|
| PSP billing product (subscriptions, invoices, proration, dunning, tax) | Catalog mapping, webhooks, entitlements, ledger mirror | Schedules, invoices, retries, proration math | Standard seat/tier/usage pricing — the default |
| Dedicated billing system on top of a PSP | Integration + entitlements | Complex pricing, contracts, revenue recognition feeds | Sales-led deals, ramps, minimum commits, multi-entity |
| In-house billing engine, PSP only charges | Everything in §4.5–§4.8 | Card processing only | Pricing the vendors cannot express, or multi-PSP by requirement; budget for a permanent team |

When the provider computes invoices, **do not re-implement its proration or tax arithmetic** to "predict" amounts — call its invoice-preview API. Two implementations of the same rounding rule will eventually disagree by one minor unit.

### 3.3 Payment State Machine

```
 requires_payment_method ──► requires_action ──► processing ──► succeeded ──► partially_refunded ──► refunded
          │     ▲                  │                 │              │
          │     └──── (retry) ─────┘                 ▼              ▼
          └──────────────────────────────────────► failed        disputed ──► (won → succeeded | lost → charged_back)
          └──► canceled
```

- `requires_action` exists because of customer authentication (3-D Secure / SCA). Treat it as a normal state, not an error; off-session subscription renewals can land here and need a "come back and authenticate" email.
- `processing` can last days for bank debits (ACH, SEPA). Do not grant irrevocable goods while a delayed-notification method is still processing unless the business accepts that risk explicitly.
- Terminal success is not final: refunds and disputes arrive later, sometimes months later.

---

## 4. Concrete Production Code & Patterns

### 4.0 Inbound Webhook Without a Provider SDK (Python)

Prefer the provider's SDK verifier. Without one, every branch below is a failure that has reached production: a missing secret, a replayed request, a non-ASCII header, a body that is valid JSON but not an object, coerced amounts, and an unrecognized event type.

```python
import hashlib
import hmac
import json
import time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

TOLERANCE_SECONDS = 300  # bounds replay; allow for clock skew and delivery delay
HANDLED = {"payment.succeeded", "payment.refunded"}


class WebhookRejected(Exception):
    """Map to 400. Never log the signature or the body."""


class NotConfigured(Exception):
    """Map to 503 so that the provider retries once the secret is set."""


def verify(header: str | None, raw: bytes, secret: str, now: float | None = None) -> None:
    if not secret:
        raise NotConfigured  # an empty key would let anyone sign
    timestamp, signatures = "", []
    for item in (header or "").split(","):
        name, _, value = item.strip().partition("=")
        if name == "t":
            timestamp = value
        elif name == "v1":
            signatures.append(value)  # several during secret rotation
    if not (timestamp.isascii() and timestamp.isdigit() and len(timestamp) <= 12):
        raise WebhookRejected
    current = time.time() if now is None else now
    if abs(current - int(timestamp)) > TOLERANCE_SECONDS:
        raise WebhookRejected
    expected = hmac.new(secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256)
    digest = expected.hexdigest().encode()
    # Compare bytes: compare_digest raises TypeError on non-ASCII str.
    if not any(hmac.compare_digest(digest, s.encode("utf-8", "replace")) for s in signatures):
        raise WebhookRejected


class PaymentData(BaseModel):
    # strict: "5", 5.0 and true are rejected instead of being coerced to an integer
    model_config = ConfigDict(strict=True)
    payment_id: Annotated[str, Field(min_length=1, max_length=200)]
    user_id: Annotated[int, Field(gt=0, lt=2**63)]
    credits: Annotated[int, Field(gt=0, le=1_000_000_000)]  # business cap, inside the column range


class PaymentEvent(BaseModel):
    model_config = ConfigDict(strict=True)
    id: Annotated[str, Field(min_length=1, max_length=200)]
    type: Literal["payment.succeeded", "payment.refunded"]
    data: PaymentData


def parse(raw: bytes) -> PaymentEvent | None:
    """Return None for an event type we do not handle: acknowledge it with 200."""
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):  # ValueError covers bad JSON and bad UTF-8
        raise WebhookRejected from None
    if not isinstance(body, dict) or not isinstance(body.get("type"), str):
        raise WebhookRejected
    if body["type"] not in HANDLED:
        return None
    try:
        return PaymentEvent.model_validate(body)
    except ValidationError:
        raise WebhookRejected from None
```

Then apply the event in **one** transaction, off the event loop:

| Situation | Rule |
|---|---|
| Same event ID again | Return 200, change nothing |
| New event ID, same `payment_id` already applied | Return 200, change nothing: dedupe on the business object too |
| Refund arrives before its payment | Record the refund against `payment_id` so the later payment nets to zero, or return 409 without recording the event so that the provider retries |
| Refund amount | Use the amount stored for the payment, not the one in the refund event |
| Unknown user | Do not raise 500. Return a non-2xx without recording the event if a retry could succeed; otherwise record it for reconciliation and return 200 |
| Spending a balance | `UPDATE ... SET balance = balance - n WHERE id = ? AND balance >= n` and check the row count; a separate read first allows double spending |

### 4.1 Schema (PostgreSQL)

```sql
CREATE TABLE payments (
  id                 uuid PRIMARY KEY,
  tenant_id          uuid NOT NULL,
  order_id           uuid NOT NULL REFERENCES orders(id),
  psp                text NOT NULL,                    -- 'stripe', 'adyen', ...
  psp_payment_id     text,                             -- NULL until the PSP call returns
  idempotency_key    text NOT NULL UNIQUE,             -- derived from order_id + attempt_no
  amount_minor       bigint NOT NULL CHECK (amount_minor > 0),
  currency           char(3) NOT NULL,                 -- ISO 4217, upper-case
  refunded_minor     bigint NOT NULL DEFAULT 0 CHECK (refunded_minor >= 0 AND refunded_minor <= amount_minor),
  status             text NOT NULL,
  last_event_at      timestamptz,                      -- PSP event creation time of last applied event
  created_at         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (psp, psp_payment_id)
);

-- Webhook inbox: the UNIQUE constraint is the dedupe mechanism.
CREATE TABLE psp_events (
  event_id      text PRIMARY KEY,                      -- provider's event ID
  psp           text NOT NULL,
  type          text NOT NULL,
  payload       jsonb NOT NULL,
  received_at   timestamptz NOT NULL DEFAULT now(),
  processed_at  timestamptz,
  attempts      int NOT NULL DEFAULT 0,
  last_error    text
);
CREATE INDEX psp_events_unprocessed ON psp_events (received_at) WHERE processed_at IS NULL;
```

`bigint` minor units avoid both float drift and 32-bit overflow (2^31 minor units is only about 21 million in a two-decimal currency).

### 4.2 Creating a Payment with a Durable Idempotency Key (TypeScript)

The key is stored *before* the network call. If the process dies between the PSP call and the DB update, the retry reuses the same key and the PSP returns the original result instead of creating a second charge.

```ts
import Stripe from 'stripe';
import type { Pool } from 'pg';
import { randomUUID } from 'node:crypto';

const stripe = new Stripe(process.env.STRIPE_SECRET_KEY!, {
  maxNetworkRetries: 2, // SDK retries reuse the idempotency key passed per request
  timeout: 10_000,      // starting point; PSP calls can legitimately take seconds
});

export interface CheckoutIntent {
  readonly paymentId: string;
  readonly clientSecret: string;
}

export async function createPaymentForOrder(db: Pool, orderId: string, attemptNo: number): Promise<CheckoutIntent> {
  // 1. Amount comes from the server-side order, never from the request body.
  const { rows } = await db.query<{ tenant_id: string; total_minor: string; currency: string; customer_ref: string }>(
    'SELECT tenant_id, total_minor, currency, customer_ref FROM orders WHERE id = $1 AND status = $2',
    [orderId, 'pending_payment'],
  );
  const order = rows[0];
  if (!order) throw new Error('Order not payable');

  // 2. Persist the attempt and its key first. Same (order, attempt) => same key => same PSP object.
  const idempotencyKey = `order:${orderId}:attempt:${attemptNo}`;
  const paymentId = randomUUID();
  await db.query(
    `INSERT INTO payments (id, tenant_id, order_id, psp, idempotency_key, amount_minor, currency, status)
     VALUES ($1, $2, $3, 'stripe', $4, $5, $6, 'requires_payment_method')
     ON CONFLICT (idempotency_key) DO NOTHING`,
    [paymentId, order.tenant_id, orderId, idempotencyKey, order.total_minor, order.currency],
  );

  // 3. Call the PSP. pg returns bigint as string; convert explicitly and refuse unsafe values.
  const amount = Number(order.total_minor);
  if (!Number.isSafeInteger(amount)) throw new Error('Amount exceeds safe integer range');

  const intent = await stripe.paymentIntents.create(
    {
      amount,
      currency: order.currency.toLowerCase(),
      customer: order.customer_ref,
      automatic_payment_methods: { enabled: true },
      metadata: { order_id: orderId, tenant_id: order.tenant_id }, // lets webhooks find the order
    },
    { idempotencyKey },
  );

  await db.query(
    'UPDATE payments SET psp_payment_id = $1 WHERE idempotency_key = $2 AND psp_payment_id IS NULL',
    [intent.id, idempotencyKey],
  );
  if (!intent.client_secret) throw new Error('PSP returned no client secret');

  const existing = await db.query<{ id: string }>('SELECT id FROM payments WHERE idempotency_key = $1', [idempotencyKey]);
  return { paymentId: existing.rows[0]!.id, clientSecret: intent.client_secret };
}
```

Key rules: (a) a *new* attempt after a definitive decline needs a new key (`attemptNo + 1`), otherwise the PSP replays the stored failure; (b) providers expire stored keys after a retention window (Stripe documents at least 24 hours), so keys are a retry-safety tool, not a permanent uniqueness guarantee — your own `UNIQUE` constraints provide that; (c) reusing a key with different parameters is rejected by the provider, which is the behaviour you want.

### 4.3 Webhook Endpoint: Verify, Persist, Acknowledge (TypeScript)

```ts
import express, { type Request, type Response } from 'express';
import Stripe from 'stripe';
import type { Pool } from 'pg';
import type { Logger } from 'pino';

const stripe = new Stripe(process.env.STRIPE_SECRET_KEY!);
const WEBHOOK_SECRET = process.env.STRIPE_WEBHOOK_SECRET!;

export function stripeWebhookRouter(db: Pool, logger: Logger): express.Router {
  const router = express.Router();

  // express.raw: the signature covers the exact bytes. A JSON body parser mounted earlier
  // re-serializes the payload and verification fails (or is "fixed" by disabling it).
  router.post('/webhooks/stripe', express.raw({ type: 'application/json', limit: '1mb' }), async (req: Request, res: Response) => {
    const signature = req.header('stripe-signature');
    if (!signature) {
      res.status(400).json({ error: 'missing_signature' });
      return;
    }

    let event: Stripe.Event;
    try {
      // Verifies HMAC + timestamp tolerance (default 5 minutes) in constant time.
      event = stripe.webhooks.constructEvent(req.body as Buffer, signature, WEBHOOK_SECRET);
    } catch (err) {
      logger.warn({ err }, 'stripe webhook signature verification failed');
      res.status(400).json({ error: 'invalid_signature' });
      return;
    }

    // Dedupe: a redelivered event hits the primary key and inserts nothing.
    await db.query(
      `INSERT INTO psp_events (event_id, psp, type, payload) VALUES ($1, 'stripe', $2, $3)
       ON CONFLICT (event_id) DO NOTHING`,
      [event.id, event.type, JSON.stringify(event)],
    );

    // 2xx for duplicates too. Returning an error for a duplicate makes the provider retry forever.
    res.status(200).json({ received: true });
  });

  return router;
}
```

If the `INSERT` throws, the handler returns a 5xx (via the framework error handler) and the provider retries later — that is the correct behaviour. Never acknowledge before the event is durable.

### 4.4 Inbox Worker: Guarded Transitions and Out-of-Order Events (TypeScript)

Two complementary defences against reordering: an **allowed-transition guard** in the `UPDATE` itself, and **refetching the authoritative object** from the PSP when the guard rejects an event, so the row converges regardless of delivery order.

```ts
import type { PoolClient } from 'pg';

type PaymentStatus =
  | 'requires_payment_method' | 'requires_action' | 'processing' | 'succeeded'
  | 'failed' | 'canceled' | 'partially_refunded' | 'refunded' | 'disputed' | 'charged_back';

// For each target status: the statuses it may legally be reached FROM.
const ALLOWED_FROM: Readonly<Record<PaymentStatus, readonly PaymentStatus[]>> = {
  requires_payment_method: ['requires_action', 'failed'],
  requires_action: ['requires_payment_method'],
  processing: ['requires_payment_method', 'requires_action'],
  succeeded: ['requires_payment_method', 'requires_action', 'processing', 'disputed'],
  failed: ['requires_payment_method', 'requires_action', 'processing'],
  canceled: ['requires_payment_method', 'requires_action'],
  partially_refunded: ['succeeded', 'partially_refunded'],
  refunded: ['succeeded', 'partially_refunded'],
  disputed: ['succeeded', 'partially_refunded'],
  charged_back: ['disputed'],
};

export type TransitionResult = 'applied' | 'already_applied' | 'rejected_stale_or_illegal';

export async function transitionPayment(
  tx: PoolClient,
  pspPaymentId: string,
  target: PaymentStatus,
  eventCreatedAt: Date,
): Promise<TransitionResult> {
  const updated = await tx.query(
    `UPDATE payments
        SET status = $2, last_event_at = GREATEST(COALESCE(last_event_at, $3), $3)
      WHERE psp = 'stripe' AND psp_payment_id = $1 AND status = ANY($4::text[])`,
    [pspPaymentId, target, eventCreatedAt, ALLOWED_FROM[target]],
  );
  if (updated.rowCount === 1) return 'applied';

  const current = await tx.query<{ status: PaymentStatus }>(
    "SELECT status FROM payments WHERE psp = 'stripe' AND psp_payment_id = $1",
    [pspPaymentId],
  );
  return current.rows[0]?.status === target ? 'already_applied' : 'rejected_stale_or_illegal';
}
```

Worker loop contract (one database transaction per event):

1. `SELECT ... FROM psp_events WHERE processed_at IS NULL ORDER BY received_at FOR UPDATE SKIP LOCKED LIMIT n` so parallel workers never process the same event.
2. Apply `transitionPayment`. On `applied`, in the *same transaction* post ledger entries (§4.6), upsert entitlements (§4.9), and enqueue side effects (receipt email) through an outbox — never call the email provider inside the transaction.
3. On `rejected_stale_or_illegal`, fetch the payment from the PSP API and reconcile the row to what the PSP reports; log at `warn` with both statuses. Event timestamps alone are not a safe ordering key — many providers use one-second resolution.
4. On an event referencing an object you do not have yet (e.g. `invoice.paid` before `customer.subscription.created`), throw so the event is retried with backoff rather than dropped; after a bounded number of attempts, park it for a human (dead-letter semantics from [`background-jobs-queues.md`](background-jobs-queues.md)).
5. Set `processed_at`. Unknown event types are marked processed and ignored — do not fail on types you did not subscribe to deliberately.

### 4.5 Money: Integer Minor Units, Allocation, and Proration (Python)

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal

# ISO 4217 minor-unit exponents. Load the full table from a maintained source in production;
# the point is that it is NOT always 2.
MINOR_UNIT_EXPONENT: dict[str, int] = {"USD": 2, "EUR": 2, "GBP": 2, "JPY": 0, "KRW": 0, "KWD": 3, "BHD": 3}


@dataclass(frozen=True, slots=True)
class Money:
    amount_minor: int
    currency: str

    def __post_init__(self) -> None:
        if not isinstance(self.amount_minor, int) or isinstance(self.amount_minor, bool):
            raise TypeError("amount_minor must be an int")
        if self.currency not in MINOR_UNIT_EXPONENT:
            raise ValueError(f"unsupported currency {self.currency!r}")

    def __add__(self, other: Money) -> Money:
        self._require_same_currency(other)
        return Money(self.amount_minor + other.amount_minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._require_same_currency(other)
        return Money(self.amount_minor - other.amount_minor, self.currency)

    def _require_same_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise ValueError(f"currency mismatch: {self.currency} vs {other.currency}")

    @classmethod
    def from_decimal_string(cls, value: str, currency: str) -> Money:
        """Parse a human/major-unit string such as '19.99'. Never parse through float."""
        exponent = MINOR_UNIT_EXPONENT[currency]
        scaled = Decimal(value).scaleb(exponent)
        if scaled != scaled.to_integral_value():
            raise ValueError(f"{value!r} has more precision than {currency} allows")
        return cls(int(scaled), currency)


def allocate(total: Money, weights: list[int]) -> list[Money]:
    """Split `total` proportionally so that the parts sum EXACTLY to the total.

    Largest-remainder method: floor each share, then hand the leftover minor units
    to the shares with the largest fractional remainders. Use for splitting a
    discount across line items, marketplace fee splits, and instalments.
    """
    if not weights or any(w < 0 for w in weights) or sum(weights) == 0:
        raise ValueError("weights must be non-negative and not all zero")
    if total.amount_minor < 0:
        raise ValueError("allocate expects a non-negative total")
    weight_sum = sum(weights)
    floors = [total.amount_minor * w // weight_sum for w in weights]
    remainders = [total.amount_minor * w % weight_sum for w in weights]
    leftover = total.amount_minor - sum(floors)
    order = sorted(range(len(weights)), key=lambda i: (-remainders[i], i))
    for i in order[:leftover]:
        floors[i] += 1
    return [Money(part, total.currency) for part in floors]


def prorate_plan_change(
    old_price: Money, new_price: Money, period_start: datetime, period_end: datetime, change_at: datetime
) -> Money:
    """Net amount due now when switching plans mid-period (negative = credit).

    credit  = old_price * unused_fraction
    charge  = new_price * unused_fraction
    Rounded half-even once, on the net. Only use this if YOU are the billing engine;
    if the PSP issues the invoice, ask the PSP for an invoice preview instead.
    """
    if not (period_start <= change_at <= period_end) or period_start == period_end:
        raise ValueError("change_at must fall inside a non-empty billing period")
    total_seconds = Decimal((period_end - period_start).total_seconds())
    unused_seconds = Decimal((period_end - change_at).total_seconds())
    net = Decimal((new_price - old_price).amount_minor) * unused_seconds / total_seconds
    return Money(int(net.quantize(Decimal(1), rounding=ROUND_HALF_EVEN)), new_price.currency)
```

Rules that follow from this: store and transmit `{amount_minor, currency}` together; format for display only at the edge with a locale-aware formatter; JSON amounts are integers (or strings for values that could exceed 2^53 in JavaScript clients); percentages (tax, discounts) are applied with `Decimal` and rounded exactly once at a documented point (per line vs per invoice — tax authorities differ, so make it configuration).

### 4.6 Internal Ledger and Reconciliation (Python)

A minimal double-entry ledger gives every minor unit a source and a destination. Example accounts: `psp_clearing` (money the PSP holds for you), `revenue`, `tax_payable`, `psp_fees`, `refunds`, `dispute_losses`, `bank`.

```sql
CREATE TABLE ledger_transactions (
  id               uuid PRIMARY KEY,
  idempotency_key  text NOT NULL UNIQUE,        -- e.g. 'psp_event:evt_123:capture'
  kind             text NOT NULL,               -- capture | refund | fee | payout | dispute | adjustment
  psp_reference    text,                        -- balance-transaction / settlement line ID
  occurred_at      timestamptz NOT NULL,
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE ledger_entries (
  transaction_id   uuid NOT NULL REFERENCES ledger_transactions(id),
  account          text NOT NULL,
  direction        char(1) NOT NULL CHECK (direction IN ('D', 'C')),
  amount_minor     bigint NOT NULL CHECK (amount_minor > 0),
  currency         char(3) NOT NULL
);
-- No UPDATE/DELETE grants on either table for the application role: corrections are new transactions.
```

```python
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

import psycopg


@dataclass(frozen=True, slots=True)
class Entry:
    account: str
    direction: str  # 'D' or 'C'
    amount_minor: int
    currency: str


class UnbalancedTransactionError(ValueError):
    pass


def post_transaction(
    conn: psycopg.Connection, *, idempotency_key: str, kind: str, psp_reference: str | None,
    occurred_at: datetime, entries: list[Entry],
) -> bool:
    """Post a balanced transaction. Returns False if the idempotency key was already posted."""
    balance: dict[str, int] = defaultdict(int)
    for e in entries:
        if e.direction not in ("D", "C") or e.amount_minor <= 0:
            raise ValueError(f"invalid entry {e!r}")
        balance[e.currency] += e.amount_minor if e.direction == "D" else -e.amount_minor
    if len(entries) < 2 or any(v != 0 for v in balance.values()):
        raise UnbalancedTransactionError(f"debits != credits per currency: {dict(balance)}")

    with conn.transaction():
        txn_id = uuid.uuid4()
        inserted = conn.execute(
            """INSERT INTO ledger_transactions (id, idempotency_key, kind, psp_reference, occurred_at)
               VALUES (%s, %s, %s, %s, %s) ON CONFLICT (idempotency_key) DO NOTHING""",
            (txn_id, idempotency_key, kind, psp_reference, occurred_at),
        )
        if inserted.rowcount == 0:
            return False
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO ledger_entries (transaction_id, account, direction, amount_minor, currency)"
                " VALUES (%s, %s, %s, %s, %s)",
                [(txn_id, e.account, e.direction, e.amount_minor, e.currency) for e in entries],
            )
    return True


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    missing_in_ledger: list[str]      # PSP moved money we never recorded
    missing_at_psp: list[str]         # we recorded money the PSP never reported
    amount_mismatches: list[tuple[str, int, int]]  # (reference, psp_net_minor, ledger_net_minor)

    @property
    def clean(self) -> bool:
        return not (self.missing_in_ledger or self.missing_at_psp or self.amount_mismatches)


def reconcile(psp_lines: dict[str, int], ledger_lines: dict[str, int]) -> ReconciliationReport:
    """Compare net movement on the psp_clearing account per PSP reference for one closed day.

    psp_lines:    reference -> net minor units from the PSP balance/settlement report
    ledger_lines: reference -> net minor units posted to psp_clearing in the ledger
    """
    psp_refs, ledger_refs = set(psp_lines), set(ledger_lines)
    return ReconciliationReport(
        missing_in_ledger=sorted(psp_refs - ledger_refs),
        missing_at_psp=sorted(ledger_refs - psp_refs),
        amount_mismatches=sorted(
            (ref, psp_lines[ref], ledger_lines[ref])
            for ref in psp_refs & ledger_refs
            if psp_lines[ref] != ledger_lines[ref]
        ),
    )
```

A successful card capture of 100.00 with a 3.20 fee and 16.67 included tax posts as: `D psp_clearing 10000`, `C revenue 8333`, `C tax_payable 1667`; then `D psp_fees 320`, `C psp_clearing 320`. A payout posts `D bank`, `C psp_clearing`. Reconciliation is then three-way: ledger ↔ PSP report (per transaction), and PSP payouts ↔ bank statement (per payout). Run it per closed UTC day (or the PSP's reporting day), page on a non-clean report that persists past one retry cycle, and keep an `adjustment` transaction kind so humans resolve differences with an audited entry rather than an `UPDATE`.

### 4.7 Subscriptions, Proration, and Dunning

Subscription lifecycle to model locally (mirror the provider's vocabulary rather than inventing your own): `trialing → active → past_due → (active | canceled | unpaid)`, plus `paused` and `incomplete` (first payment needs authentication). Persist `current_period_start`, `current_period_end`, `cancel_at_period_end`, and the price/plan IDs — these drive entitlements.

| Decision | Options | Rule of thumb |
|---|---|---|
| Upgrade mid-cycle | Prorate and charge now / prorate onto next invoice / no proration | Charge now for upgrades so access and payment move together |
| Downgrade mid-cycle | Immediate with credit / at period end | Apply at period end; avoids refund-shaped credits and abuse by toggling |
| Cancel | Immediately (optionally refund) / at period end | At period end is the default; access continues until `current_period_end` |
| Billing anchor | Signup date / fixed day of month | Fixed anchors simplify finance reporting but create a prorated first invoice |
| Failed renewal | Hard cut-off / grace period | Grace period with degraded access; see dunning |

**Dunning** (recovering failed renewals) is a state machine, not a cron job that retries daily:

1. Distinguish decline classes if the PSP exposes them. Soft declines (insufficient funds, issuer unavailable) are worth retrying; hard declines (stolen card, account closed) are not — retrying them wastes attempts and can count against you with the card networks.
2. Retry on a spaced schedule (for example days 1, 3, 5, 7 after failure as a starting point; many PSPs offer adaptive scheduling that is usually better than a fixed table). Card networks limit how often a declined transaction may be retried — follow the PSP's guidance rather than inventing an aggressive schedule.
3. Notify the customer at each step with a link to a hosted "update payment method" page; handle `requires_action` by asking them to authenticate.
4. During the retry window keep the subscription `past_due` with a defined entitlement policy (full access, read-only, or banner-only). At the end, move to `canceled`/`unpaid` and revoke.
5. Card-expiry reminders and network account-updater services reduce failures before they happen; enable them if the PSP offers them.

### 4.8 Usage-Based Metering

```
 product code ──► usage_events (append-only, UNIQUE event_id) ──► aggregator ──► period usage ──► invoice line / PSP meter API
```

- **Events are immutable facts with a client-generated ID**: `(event_id, tenant_id, meter, quantity, occurred_at)`. `UNIQUE (event_id)` makes ingestion idempotent under retries.
- **Aggregate from events, never increment a counter as the system of record.** A counter cannot be audited or recomputed after a pricing bug; an event log can. Counters are fine as a derived cache.
- **Use event time with a lateness window.** Decide how long after period end late events are still accepted into that period (for example one hour — a product decision); later events roll into the next period or an adjustment line. Close the period only after the window passes.
- **Report to the PSP idempotently** (deterministic key per `(tenant, meter, period, batch)`), and reconcile your aggregated totals against what the PSP invoiced.
- **Show customers their usage before the invoice does** (dashboard, threshold alerts, optional hard caps). Surprise invoices become disputes.
- For high-volume meters, buffer through a queue and write in batches; the metering path must not add latency to, or fail, the product request (`R-054`).

### 4.9 Entitlement Sync

```sql
CREATE TABLE entitlements (
  tenant_id     uuid NOT NULL,
  feature       text NOT NULL,                 -- 'seats', 'sso', 'api_calls_monthly'
  limit_value   bigint,                        -- NULL = boolean feature
  source        text NOT NULL,                 -- 'subscription:sub_123' | 'manual_grant:ticket-881'
  valid_until   timestamptz,                   -- period end + grace; NULL = until revoked
  updated_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, feature, source)
);
```

- The request path reads `entitlements` (cacheable — see [`caching-strategies.md`](caching-strategies.md)), never the PSP API. A PSP outage must not lock paying customers out.
- The plan → feature mapping lives in code or config under version control, not scattered `if (plan === 'pro')` checks.
- `valid_until` makes access fail closed if events stop arriving: a renewal extends it; nothing else needs to happen for an unpaid subscription to lapse.
- A scheduled job lists active subscriptions from the PSP and repairs local rows that disagree. This is the safety net for missed or mis-handled webhooks; alert when it finds drift, because drift means a handler bug.
- Manual grants (support comps, enterprise contracts) are separate `source` rows so the sync job never deletes them.

### 4.10 Refunds, Disputes, Tax, and Invoices

**Refunds.** A refund is its own row with its own idempotency key (`refund:{payment_id}:{request_id}`). Enforce `refunded_minor + new_refund <= amount_minor` in the same transaction with `SELECT ... FOR UPDATE` on the payment (the `CHECK` constraint in §4.1 is the backstop). Refunds can fail or stay pending; update the payment status from the refund *event*, not from the API call returning. PSP fees on the original charge are often not returned — post that as a cost. Authorisation to refund is a permission with limits and an audit entry (`R-152`).

**Disputes (chargebacks).** On dispute opened: the PSP usually withdraws the disputed amount plus a fee — post both; mark the payment `disputed`; apply the entitlement policy; start the evidence clock (deadlines are set by the card network and surfaced by the PSP; missing them loses by default). Keep evidence retrievable: signed-in IP/device history, delivery or usage logs, accepted terms version, communication history. Refunding a payment that is already disputed risks paying twice. Card networks run monitoring programmes for merchants with high dispute ratios, so track the ratio as a metric with an alert well below the provider's stated threshold.

**Tax.** Sales tax / VAT / GST generally depends on the *customer's* location and status, the product category, and your registration footprint. Engineering rules: (1) use a tax engine (the PSP's tax product or a specialist) instead of a hand-maintained rate table; (2) collect and validate the evidence the engine needs — billing address, business tax ID where applicable; (3) store the tax breakdown returned at the time of sale (jurisdiction, rate, taxable amount, tax amount) on the invoice line — never recompute historical tax from today's rates; (4) decide tax-inclusive vs tax-exclusive pricing per market and make it explicit in the price model. Where to register and what to charge is a question for a tax adviser, not for code.

**Invoices.** Finalized invoices are immutable legal documents in many jurisdictions: gapless sequential numbering per legal entity is a common requirement, corrections are made with credit notes, and seller/buyer identity fields must be the values at issue time (snapshot them; do not join to the live customer row when rendering an old invoice). Generate the PDF once and store it, or store a fully denormalized snapshot that renders deterministically.

### 4.11 Testing with Provider Test Modes

- **Separate credentials per environment**: test-mode keys and webhook secrets in non-production; assert at startup that a production deployment is not holding a test key and vice versa. Store the event's live/test flag and reject mismatches.
- **Provider test instruments**: documented test card numbers trigger specific outcomes (success, decline codes, authentication required, dispute creation). Use them in integration tests against the PSP sandbox for a small set of end-to-end journeys.
- **Local webhooks**: use the provider's CLI or a tunnel to forward sandbox events to a developer machine; record real sandbox payloads as fixtures for handler unit tests.
- **Time travel**: subscription logic needs simulated clocks (several providers offer test clocks) to exercise trial end, renewal, failed renewal, and dunning without waiting.
- **Tests you must have**: same event delivered twice → one state change, one ledger transaction; events delivered in reverse order → correct final status; concurrent duplicate "pay" clicks → one PSP object (`R-093`); refund exceeding remaining amount → rejected; property-based tests that `allocate` always sums to the total and `prorate_plan_change` is zero for equal prices (`R-099`).
- Unit tests stub the PSP client at your own interface boundary; do not hit the sandbox from the unit suite.

---

## 5. Security & Performance Considerations

- **Secrets**: API keys and webhook signing secrets come from a secret manager (`R-064`). Use restricted/scoped keys where the PSP supports them — the webhook worker rarely needs permission to create payouts. Rotate webhook secrets with an overlap window (accept old and new during rotation).
- **Log hygiene**: never log full webhook payloads or PSP responses at `info`; they contain names, emails, addresses, and partial card details (`R-144`). Log event ID, type, object ID, and outcome. The `psp_events.payload` column is sensitive data: restrict access and set a retention period.
- **Amount and currency integrity**: the server computes the amount from its own catalog and order rows. A client-supplied amount, price ID from an unvalidated list, or currency is a price-tampering vulnerability. In the webhook handler, compare the paid amount and currency with the order before fulfilling.
- **Fulfil only on verified events** (or a server-side API fetch of the payment), never on the browser reaching a success URL. The success page should poll your API for the order status.
- **Webhook endpoint hardening**: signature verification is the authentication; additionally cap body size, rate limit, and keep the endpoint free of session/CSRF middleware that would reject provider calls. IP allowlists are optional defence-in-depth and break when the provider changes ranges.
- **Fraud and card testing**: unauthenticated endpoints that create payment attempts are used to validate stolen cards. Rate limit by IP/account/card fingerprint (see [`resilience-rate-limiting.md`](resilience-rate-limiting.md)), require an account or CAPTCHA for anonymous checkout bursts, and enable the PSP's risk tooling.
- **Latency budget**: PSP API calls take hundreds of milliseconds to seconds. Do not hold a database transaction or row lock open across them (§4.2 commits before and after the call). Set explicit timeouts and treat a timeout as *unknown outcome* — retry with the same idempotency key or fetch the object; never assume failure.
- **Throughput**: webhook bursts (bulk renewals at the start of a month) are absorbed by the inbox table; scale workers, not the HTTP handler. Index only unprocessed rows (partial index in §4.1) so the inbox stays fast as history grows; archive processed events on a schedule.
- **Auditability**: every refund, manual adjustment, entitlement override, and plan change records actor, reason, and before/after values in an append-only audit trail.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| Idempotency key generated inside the retry loop | Each retry is a new charge | Persist the key with the attempt row before the first call |
| Granting access on the `/success` redirect | Free access by visiting the URL; lost fulfilment when the tab closes | Fulfil from verified webhook / server-side fetch; success page polls |
| Parsing JSON before verifying the webhook signature | Verification fails or is disabled "temporarily" | Raw-body route, verify, then parse |
| Doing all work inside the webhook request | Provider timeouts → retries → duplicated side effects | Persist to inbox, return 2xx, process asynchronously |
| `UPDATE payments SET status = $event_status` unconditionally | Late `processing` overwrites `succeeded`; refunded order re-fulfilled | Guarded transition + refetch on rejection |
| Returning 4xx/5xx for duplicate events | Endless redelivery, endpoint eventually disabled by the provider | Dedupe on event ID and return 2xx |
| `amount * 100` on a float, or assuming two decimals | Off-by-one minor units; JPY charged 100× | Integer minor units + per-currency exponent |
| Accepting amount/currency from the client | Price tampering | Server-side price lookup; verify paid amount on fulfilment |
| PSP dashboard as the only financial record | Cannot explain payouts, fees, or missing money | Internal double-entry ledger + scheduled reconciliation |
| Editing a paid invoice or deleting a ledger row | Broken audit trail, tax non-compliance | Credit notes and compensating ledger transactions |
| Checking the PSP API on every request for plan status | PSP latency/outage becomes your outage | Local `entitlements` table + event updates + periodic repair job |
| Recomputing the provider's proration locally for display | One-minor-unit disagreements with the real invoice | Provider invoice-preview API |
| Retrying hard declines on a tight loop | Network penalties, higher decline rates | Classify declines; spaced schedule; stop on hard declines |
| One webhook secret/key shared across environments | Test events mutate production data | Per-environment secrets; verify live/test flag |
| Holding a DB transaction open across the PSP call | Lock contention, pool exhaustion during PSP slowness | Commit attempt row → call PSP → short follow-up transaction |
| Async webhook handler (needed for the raw body) runs a synchronous DB transaction on the event loop | A second delivery blocks the loop waiting for a lock whose holder needs that same loop to commit: concurrent deliveries hang | `await request.body()`, then run the whole transaction, including commit, in a worker thread or with an async driver |
| Amount or ID validated only as "positive integer" | A huge integer overflows the column and returns 500, which the provider retries | Set an upper bound within the column range; reject booleans, strings and fractions |
| Strict schema applied before checking the event type | New event types fail validation and are redelivered | Read the type first; acknowledge unknown types, then validate the known payload |

---

## 7. Verification Checklist

- [ ] Tests send the same event concurrently, an unknown event type, and out-of-range amounts; none hang or return 500.
- [ ] Integration model chosen deliberately from §3.1; no application code path, log, or analytics tool can observe a PAN or CVC; PCI obligations confirmed with the acquirer/QSA.
- [ ] Every PSP mutation (payment, refund, subscription change, usage report) sends an idempotency key that is persisted before the call and reused on retry.
- [ ] Webhook route verifies the signature on the raw body, rejects stale timestamps, dedupes on event ID with a unique constraint, and returns 2xx for duplicates.
- [ ] Event processing is asynchronous, transactional (state + ledger + entitlements + outbox together), and covered by duplicate-delivery and reverse-order tests.
- [ ] Payment and subscription status changes go through a guarded transition; rejected transitions trigger a refetch from the PSP.
- [ ] All amounts are integer minor units with a currency code end to end; zero- and three-decimal currencies are tested; no float appears in money code paths.
- [ ] Amount and currency are computed server-side and re-checked against the order before fulfilment.
- [ ] Internal ledger is append-only and balanced per transaction; daily reconciliation against PSP reports runs and alerts on unexplained differences.
- [ ] Refund total cannot exceed the captured amount under concurrency; refunds and disputes create ledger entries and update entitlements.
- [ ] Dunning distinguishes soft and hard declines, follows a spaced schedule, notifies the customer, and ends in a defined entitlement outcome.
- [ ] Usage events are idempotent, append-only, and aggregated with a documented lateness window; customer-visible usage matches invoiced usage.
- [ ] Entitlements are read locally, expire via `valid_until`, and a scheduled job repairs drift against the PSP.
- [ ] Tax amounts and invoice party details are snapshotted at issue time; finalized invoices are immutable and corrected only by credit notes.
- [ ] Test-mode and live-mode credentials are isolated per environment, and subscription lifecycle tests use simulated clocks.

<!-- devskill:eof path=sections/backend/payments-billing.md read-check=99c9e1 -->
