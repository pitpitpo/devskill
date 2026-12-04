# 🧭 Threat Modeling: From Data-Flow Diagrams to Tests (`threat-modeling.md`)

> **Capability Focus**: STRIDE, Data-Flow Diagrams & Trust Boundaries, Attack Trees, Abuse Cases, LINDDUN (privacy), Risk Rating, Threat-to-Test Traceability, Per-PR Threat Modeling  
> **Version Policy**: Evergreen standard — methods are stable; verify current editions of OWASP/LINDDUN material and tool releases dynamically (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting Security Design Practice  
> **Applicability**: Architects, Backend/Platform Engineers, Reviewers, AI coding agents proposing design changes  
> **Governing Rules**: **R-060**, **R-062**, **R-063**, **R-067**, **R-068**, **R-073**, **R-075**, **R-083**, **R-232**  
> **Prerequisites**: Authentication and authorization models ([`../backend/auth-identity-iam.md`](../backend/auth-identity-iam.md)), the root baseline ([`../../security.md`](../../security.md))  

---

## 1. Title, Metadata & Scope

A threat model is a short, reviewable answer to four questions (the framing popularized by Adam Shostack):

1. **What are we working on?** A diagram of processes, data stores, external actors, and the flows between them.
2. **What can go wrong?** Threats enumerated systematically against that diagram.
3. **What are we going to do about it?** A decision per threat: mitigate, eliminate, transfer, or accept — with an owner.
4. **Did we do a good job?** Evidence: tests, CI checks, and alerts that would fail if a mitigation disappeared.

This document covers how to produce that answer at two sizes: a **full model** for a new system or a new trust boundary, and a **lightweight per-PR model** that takes minutes. It does not cover penetration testing, incident response, or compliance mapping.

**When a threat model is required** (if none applies, skip it and say so in the PR):

| Trigger | Size |
|---|---|
| New service, new externally reachable endpoint class, new data store holding customer data | Full |
| New trust boundary: third-party integration, webhook egress, file upload, plugin/agent tool execution | Full |
| Change to authn/authz, tenant isolation, session/token handling, crypto, or secrets flow | Per-PR at minimum; full if the mechanism changes |
| New field holding personal data, new export, new log sink | Per-PR + LINDDUN pass |
| Pure refactor with no change to flows, inputs, or permissions | None — state "no flow/permission change" |

---

## 2. Core Philosophy & Golden Rules

> **"Model the flows, not the features. A threat without a decision is a note; a mitigation without a test is a hope."**

1. **Diagram first, threats second.** Enumerating threats without a data-flow diagram produces a generic OWASP list. The diagram is what makes threats specific to this system, and drawing it is where most missed flows (the admin console, the cron job, the support export) are found.
2. **Trust boundaries are where threats concentrate.** A boundary exists wherever the level of trust changes: internet to edge, tenant to tenant, application to data store, your code to third-party code, staff to customer data. Every flow crossing a boundary needs authentication, authorization, input validation, and a decision about what is logged (`R-060`, `R-062`).
3. **The tenant boundary is logical and runs through every component.** It does not appear as a network line, so it is the one most often omitted. Draw it explicitly on any multi-tenant system (`R-075`).
4. **Enumerate systematically, then prioritize ruthlessly.** STRIDE-per-element gives coverage; a risk rating decides what gets built. Twenty unranked threats get ignored; five ranked ones get fixed.
5. **Every mitigated threat names its verification.** The register links each mitigation to a test ID, CI check, or alert. A mitigation that cannot be verified is recorded as "accepted risk" until it can.
6. **Accepting risk is legitimate; forgetting it is not.** An accepted risk has an owner, a rationale, and a review date.
7. **The model lives in the repository next to the code** and changes in the same PR as the design. A model in a slide deck is stale by the next sprint.
8. **Time-box.** A full model for one service is a 60–90 minute session plus write-up; a per-PR model is 5–15 minutes. These are starting points to tune — the failure mode to avoid is the model that never ships because it is trying to be complete.

---

## 3. Architecture & Method Selection (diagram)

### 3.1 Data-flow diagram notation

Four element types plus boundaries are enough:

| Element | Notation here | Examples |
|---|---|---|
| External entity (you do not control it) | `[Name]` | End user's browser, customer's webhook receiver, IdP, payment provider |
| Process (your code running) | `(Name)` | API service, worker, admin console |
| Data store | `[(Name)]` | PostgreSQL, object storage, queue, cache |
| Data flow | `--n-->` numbered arrow | HTTPS request, SQL, message publish |
| Trust boundary | `═══ TBn ═══` | Internet/edge, app/data, platform/third party |

### 3.2 Worked DFD: multi-tenant SaaS API

```
                         ═══════════════ TB1: Internet / Edge ═══════════════
 [Tenant user browser] --1 HTTPS--> (Edge: WAF + API gateway) <--JWKS 8-- [Identity Provider]
 [Tenant API client]   --1 HTTPS-->        │
                                            │ 2 HTTP + verified principal
                         ═══════════════ TB2: Edge / Application network ════
                                            ▼
 [Support staff] --9 SSO--> (Admin console) --10--> (API service) --4 publish--> [(Job queue)]
                 ═ TB6: Staff / Customer data ═        │                              │ 5 consume
                                                       │ 3 SQL (tenant-scoped tx)     ▼
                         ═══════════════ TB3: Application / Data ════════     (Worker)
                                                       ▼                         │ 6 put/get
                                              [(PostgreSQL + RLS)]               ▼
                                                                         [(Object storage)]
                         ═══════════════ TB5: Platform / Third party ════════
                                             (Worker) --7 HTTPS webhook--> [Customer endpoint]

 TB4: Tenant / Tenant — logical boundary INSIDE the API service, worker, queue,
      PostgreSQL, object storage, and cache. Every element above is crossed by it.
```

Numbered flows are the unit of analysis: each threat in the register cites a flow or element so a reader can find it on the diagram.

### 3.3 Which method for which question

| Method | Question it answers | Use when | Cost / limitation |
|---|---|---|---|
| **STRIDE-per-element** | "What classes of thing can go wrong at each element?" | Default for any new design; gives coverage | Produces volume; needs risk rating afterwards |
| **Attack tree** | "What are all the ways to reach this one bad outcome?" | A single high-value asset or goal (cross-tenant read, payout redirection) | Deep but narrow; one tree per goal |
| **Abuse cases** | "How would a legitimate, authenticated user misuse this feature?" | Business-logic features: trials, refunds, invites, quotas, referrals | Depends on domain knowledge; not systematic |
| **LINDDUN** | "What can go wrong for the people the data is about?" | Personal data is collected, linked, shared, or retained | Privacy only; run alongside STRIDE, not instead |
| **Per-PR checklist** | "Did this change move a boundary or add an input?" | Every change touching the triggers in §1 | Shallow by design; escalates to a full model |

Combine them: STRIDE for breadth, one attack tree for the asset whose loss would end the business, abuse cases for each money- or quota-bearing feature, LINDDUN wherever personal data flows.

### 3.4 STRIDE-per-element applicability

Not every category applies to every element type. Using this table avoids both gaps and noise:

| Category | Violated property | External entity | Process | Data store | Data flow |
|---|---|:-:|:-:|:-:|:-:|
| **S**poofing | Authenticity | ✓ | ✓ | | |
| **T**ampering | Integrity | | ✓ | ✓ | ✓ |
| **R**epudiation | Non-repudiation | ✓ | ✓ | ✓ (when the store is a log) | |
| **I**nformation disclosure | Confidentiality | | ✓ | ✓ | ✓ |
| **D**enial of service | Availability | | ✓ | ✓ | ✓ |
| **E**levation of privilege | Authorization | | ✓ | | |

Prompts that make each category concrete:

- **Spoofing** — How does this element know who is calling? What happens if the token is stolen, replayed, or issued for a different audience? Can an internal caller claim an arbitrary tenant ID?
- **Tampering** — Which fields does the server trust from the client (price, role, `tenant_id`, object key)? Can a queued message or stored file be altered between write and read?
- **Repudiation** — If a customer disputes an action, which record proves who did it, and can an administrator of the system alter that record? (`R-083`)
- **Information disclosure** — What appears in error bodies, logs, traces, caches, signed URLs, and backups? Do response time or status code differences reveal whether an object exists?
- **Denial of service** — Which single request is most expensive (unbounded export, regex on user input, large upload, fan-out)? What is the per-tenant limit, and can one tenant exhaust a shared pool? (`R-068`)
- **Elevation of privilege** — Where is authorization decided, and is there a path that reaches the handler without passing it (background job, bulk endpoint, GraphQL resolver, admin impersonation)?

### 3.5 LINDDUN categories for privacy

| Category | Meaning | Example in the SaaS above | Typical mitigation |
|---|---|---|---|
| **L**inking | Separate records or actions can be tied to the same person | Analytics events share a stable device ID across tenants | Per-tenant or per-purpose pseudonyms; rotate identifiers |
| **I**dentifying | A person can be singled out from supposedly non-identifying data | "Anonymous" usage export with postcode + birth date + job title | Generalize/suppress quasi-identifiers; aggregate with minimum group size |
| **N**on-repudiation | A person cannot deny an action when deniability is expected | Whistleblower form stores IP and signed submission | Do not collect; separate transport metadata from content |
| **D**etecting | Existence of data about a person leaks even without content | Password reset says "no account for this email" | Uniform responses and timing |
| **D**ata disclosure | More personal data is collected, stored, or shared than needed | Full customer record sent to the webhook when only an ID is needed | Minimization per flow; field-level encryption |
| **U**nawareness / unintervenability | People do not know what is processed or cannot act on it | No way to export or delete an account's data | Notice, consent records, export/erasure paths |
| **N**on-compliance | Processing deviates from policy, contract, or regulation | Retention schedule says 90 days; table has no purge job | Retention enforced in code with a test |

Implementation patterns for these mitigations are in [`privacy-data-protection.md`](privacy-data-protection.md).

### 3.6 Risk rating

Rate each threat on two axes with three levels. More granularity invites argument without changing decisions.

**Likelihood** — judge from exposure and effort, not from guesses about attacker motivation:

| Level | Criteria |
|---|---|
| High | Reachable unauthenticated from the internet, or by any signed-up tenant; no special knowledge; tooling exists |
| Medium | Requires a valid account with a non-default role, a specific misconfiguration, or a second weakness |
| Low | Requires internal network position, staff credentials, or chaining several independent failures |

**Impact**:

| Level | Criteria |
|---|---|
| High | Cross-tenant data exposure or modification, credential/key compromise, loss of funds, full outage |
| Medium | Single-tenant data exposure, integrity loss confined to the attacker's own tenant, degraded service for many |
| Low | Information of little value, degraded service for the attacker only |

**Response policy** (a starting point; adjust to the organization's risk appetite and record the adjusted policy in the repo):

| Likelihood ↓ / Impact → | Low | Medium | High |
|---|---|---|---|
| **High** | Fix in normal backlog | Fix before release | Fix before release; design change if a control alone is insufficient |
| **Medium** | Accept or backlog | Fix in normal backlog | Fix before release |
| **Low** | Accept | Accept or backlog | Backlog with owner + detection control |

Notes on other scoring systems: CVSS scores a known vulnerability in a specific product and is a poor fit for design-stage threats. DREAD's factors are subjective enough that two raters routinely disagree, which is why a coarse matrix with written criteria is preferred here. If the organization already runs a quantitative method, use it — consistency matters more than the scale.

---

## 4. Concrete Production Code & Patterns

### 4.1 Threat register as code

Keep the register in the repository (for example `docs/security/threats.yaml`) so it is diffed and reviewed like code. The fields are chosen so a script can check them.

```yaml
system: billing-api
diagram: docs/security/dfd.md
reviewed: 2026-11-28
threats:
  - id: T-001
    title: Cross-tenant invoice read via guessed ID
    element: flow-3
    stride: elevation_of_privilege
    scenario: >-
      Authenticated user of tenant A requests /invoices/{id} with an ID that
      belongs to tenant B; the handler loads by primary key only.
    likelihood: high
    impact: high
    decision: mitigate
    controls:
      - Service-layer tenant-scoped repository (lookup by id AND tenant_id)
      - PostgreSQL RLS policy with transaction-scoped tenant setting
    verification:
      - tests/security/test_tenant_isolation.py::test_cross_tenant_read_returns_404
      - tests/security/test_rls.py::test_query_without_tenant_setting_returns_no_rows
    owner: team-billing
  - id: T-007
    title: Webhook URL targets internal metadata endpoint
    element: flow-7
    stride: information_disclosure
    scenario: >-
      Tenant admin registers a webhook URL whose hostname resolves to a
      link-local or private address; the worker posts event data to it and
      returns the response body in the delivery log.
    likelihood: high
    impact: high
    decision: mitigate
    controls:
      - Resolve-then-connect egress guard rejecting non-public addresses
      - Egress proxy with network policy denying private ranges
      - Delivery log stores status code only, never response body
    verification:
      - tests/security/test_webhook_egress.py::test_private_address_rejected
      - tests/security/test_webhook_egress.py::test_redirect_to_private_address_rejected
    owner: team-integrations
  - id: T-012
    title: Support staff reads customer data without a ticket
    element: flow-10
    stride: repudiation
    scenario: >-
      Staff member impersonates a tenant user through the admin console and
      no durable record ties the access to a reason.
    likelihood: medium
    impact: medium
    decision: accept
    rationale: >-
      Impersonation is already audit-logged; mandatory ticket linkage is
      scheduled with the admin console rewrite.
    review_by: 2027-03-01
    owner: team-platform
```

### 4.2 CI check: every decision is complete and every verification exists

This script fails the build when a threat lacks a decision, a mitigated threat lacks a control or verification, a referenced test file is missing, or an accepted risk is past its review date. It checks the register's internal consistency; it cannot tell whether the threats listed are the right ones.

```python
"""Validate docs/security/threats.yaml. Exit non-zero on any inconsistency."""
from __future__ import annotations

import datetime as dt
import pathlib
import sys

import yaml

STRIDE = {
    "spoofing",
    "tampering",
    "repudiation",
    "information_disclosure",
    "denial_of_service",
    "elevation_of_privilege",
}
LEVELS = {"low", "medium", "high"}
DECISIONS = {"mitigate", "eliminate", "transfer", "accept"}


def as_date(value: object) -> dt.date | None:
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        return dt.date.fromisoformat(value)
    return None


def validate(register_path: pathlib.Path, repo_root: pathlib.Path) -> list[str]:
    data = yaml.safe_load(register_path.read_text(encoding="utf-8"))
    errors: list[str] = []
    seen: set[str] = set()

    for threat in data.get("threats", []):
        tid = str(threat.get("id", "<missing id>"))
        if tid in seen:
            errors.append(f"{tid}: duplicate id")
        seen.add(tid)

        if threat.get("stride") not in STRIDE:
            errors.append(f"{tid}: stride must be one of {sorted(STRIDE)}")
        for axis in ("likelihood", "impact"):
            if threat.get(axis) not in LEVELS:
                errors.append(f"{tid}: {axis} must be one of {sorted(LEVELS)}")
        if not threat.get("owner"):
            errors.append(f"{tid}: missing owner")

        decision = threat.get("decision")
        if decision not in DECISIONS:
            errors.append(f"{tid}: decision must be one of {sorted(DECISIONS)}")
            continue

        if decision == "mitigate":
            if not threat.get("controls"):
                errors.append(f"{tid}: mitigated threat lists no controls")
            refs = threat.get("verification") or []
            if not refs:
                errors.append(f"{tid}: mitigated threat lists no verification")
            for ref in refs:
                file_part = str(ref).split("::", 1)[0]
                if not (repo_root / file_part).is_file():
                    errors.append(f"{tid}: verification file not found: {file_part}")

        if decision == "accept":
            if not threat.get("rationale"):
                errors.append(f"{tid}: accepted risk has no rationale")
            review_by = as_date(threat.get("review_by"))
            if review_by is None:
                errors.append(f"{tid}: accepted risk has no review_by date")
            elif review_by < dt.date.today():
                errors.append(f"{tid}: accepted risk review date {review_by} has passed")

    return errors


def main() -> int:
    repo_root = pathlib.Path(__file__).resolve().parents[1]
    register = repo_root / "docs" / "security" / "threats.yaml"
    problems = validate(register, repo_root)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### 4.3 Turning threats into tests

Each high-rated threat becomes at least one **negative test**: the attack is attempted and must fail in the specified way. Name the test after the threat ID so traceability survives refactors. The tests below run against a deployed test environment with two seeded tenants whose tokens are injected by CI.

```python
"""Negative tests derived from the threat register (T-001, T-003, T-004)."""
from __future__ import annotations

import os
import uuid

import httpx
import pytest

BASE_URL = os.environ["API_BASE_URL"]
TENANT_A_TOKEN = os.environ["TENANT_A_TOKEN"]
TENANT_B_TOKEN = os.environ["TENANT_B_TOKEN"]


def client_for(token: str) -> httpx.Client:
    return httpx.Client(
        base_url=BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        timeout=10.0,
    )


@pytest.fixture()
def tenant_a() -> httpx.Client:
    with client_for(TENANT_A_TOKEN) as client:
        yield client


@pytest.fixture()
def tenant_b() -> httpx.Client:
    with client_for(TENANT_B_TOKEN) as client:
        yield client


@pytest.fixture()
def invoice_of_b(tenant_b: httpx.Client) -> str:
    response = tenant_b.post("/invoices", json={"amount_minor": 1200, "currency": "EUR"})
    assert response.status_code == 201
    return response.json()["id"]


def test_t001_cross_tenant_read_returns_404(tenant_a: httpx.Client, invoice_of_b: str) -> None:
    response = tenant_a.get(f"/invoices/{invoice_of_b}")
    # 404, not 403: a 403 would confirm that the ID exists in another tenant.
    assert response.status_code == 404


def test_t001_missing_and_foreign_ids_are_indistinguishable(
    tenant_a: httpx.Client, invoice_of_b: str
) -> None:
    foreign = tenant_a.get(f"/invoices/{invoice_of_b}")
    missing = tenant_a.get(f"/invoices/{uuid.uuid4()}")
    assert foreign.status_code == missing.status_code
    assert foreign.json().keys() == missing.json().keys()


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
def test_t001_cross_tenant_write_is_rejected(
    tenant_a: httpx.Client, tenant_b: httpx.Client, invoice_of_b: str, method: str
) -> None:
    response = tenant_a.request(method, f"/invoices/{invoice_of_b}", json={"amount_minor": 1})
    assert response.status_code == 404
    unchanged = tenant_b.get(f"/invoices/{invoice_of_b}")
    assert unchanged.status_code == 200
    assert unchanged.json()["amount_minor"] == 1200


def test_t003_client_supplied_tenant_id_is_ignored(
    tenant_a: httpx.Client, tenant_b: httpx.Client
) -> None:
    b_tenant_id = tenant_b.get("/me").json()["tenant_id"]
    created = tenant_a.post(
        "/invoices",
        json={"amount_minor": 500, "currency": "EUR", "tenant_id": b_tenant_id},
    )
    # Either reject the unknown field or ignore it; never honour it.
    assert created.status_code in (201, 422)
    if created.status_code == 201:
        assert created.json()["tenant_id"] != b_tenant_id


def test_t004_unauthenticated_request_fails_closed() -> None:
    with httpx.Client(base_url=BASE_URL, timeout=10.0) as anonymous:
        response = anonymous.get("/invoices")
    assert response.status_code == 401
```

Mapping from threat category to the kind of verification that actually detects regression:

| Threat category | Verification that fails when the control is removed |
|---|---|
| Spoofing | Negative auth tests: expired, wrong-audience, wrong-issuer, unsigned, and other-tenant tokens are rejected |
| Tampering | Tests sending server-owned fields (`tenant_id`, `role`, `price`) from the client; signature tests on webhooks and queued messages |
| Repudiation | Test asserting an audit event with actor, action, target, and outcome is emitted for the sensitive action |
| Information disclosure | Tests asserting error bodies carry no stack trace/SQL; log-capture tests asserting redaction; uniform-response tests |
| Denial of service | Tests asserting `429` after the limit, request-size rejection, pagination caps; load test on the most expensive endpoint |
| Elevation of privilege | Role × endpoint matrix test generated from the route table, so a new route without a declared policy fails |

### 4.4 Attack tree for the highest-value goal

Write one tree for the outcome that would be most damaging. Leaves are concrete attacker actions; each leaf is annotated with the control that blocks it and the threat ID that tracks it. A leaf with no control is a finding.

```text
GOAL: Read another tenant's invoices
├─ OR 1. Abuse the API as an authenticated tenant user
│   ├─ 1.1 Request a foreign object ID directly ........... [T-001: scoped repo + RLS]
│   ├─ 1.2 Supply tenant_id in body/query/header ......... [T-003: server derives tenant from token]
│   ├─ 1.3 Use a bulk/export/search endpoint that
│   │      skips the per-object check .................... [T-005: policy matrix test over all routes]
│   └─ 1.4 Read a cached response keyed without tenant ... [T-006: cache key includes tenant_id]
├─ OR 2. Reach the data store without the API
│   ├─ 2.1 Guess or leak an object-storage URL ........... [T-008: short-lived signed URLs, private bucket]
│   ├─ 2.2 AND
│   │   ├─ 2.2.1 Obtain SQL injection in any query ....... [T-009: parameterized queries]
│   │   └─ 2.2.2 App role bypasses RLS (owner/superuser) . [T-010: non-owner role, FORCE RLS]
│   └─ 2.3 Restore a backup into a shared environment .... [T-011: backups encrypted, restore access-controlled]
├─ OR 3. Become the other tenant
│   ├─ 3.1 Steal a session token via XSS ................. [T-013: HttpOnly cookie, CSP]
│   ├─ 3.2 Accept an invite intended for someone else .... [T-014: invite bound to email + single use]
│   └─ 3.3 Token issued for another audience is accepted . [T-015: strict aud/iss validation]
└─ OR 4. Use a privileged path
    ├─ 4.1 Support impersonation without justification ... [T-012: ACCEPTED, review 2027-03-01]
    └─ 4.2 Worker processes a job with a forged tenant_id  [T-016: tenant_id set by producer from principal,
                                                             job payload signed or queue write-restricted]
```

Reading the tree: an `OR` node is satisfied by any child, so every child needs a control; an `AND` node needs only one child blocked, but blocking both is the defense-in-depth position (2.2 is why RLS matters even with parameterized queries everywhere).

### 4.5 Abuse cases for business logic

STRIDE rarely surfaces misuse by a legitimate, authenticated customer. Write abuse cases in user-story form for every feature involving money, quotas, trust, or invitations:

| Abuse case | Control | Verification |
|---|---|---|
| As a trial user, I create a new tenant each time my trial expires to keep free usage | Trial eligibility keyed on verified payment instrument or domain, not account | Test: second trial with same instrument is refused |
| As a tenant admin, I downgrade the plan after bulk-creating resources beyond the lower plan's quota | Downgrade checks current usage against target plan limits | Test: downgrade with over-quota usage returns a conflict |
| As a user, I replay a "refund issued" request to receive it twice | Idempotency key + state machine (`paid → refunded` only once) + DB constraint | Test: duplicate request returns the original result; ledger has one entry |
| As a removed member, I keep using an API key I created while I was a member | Keys owned by the tenant with a creator reference; revoked or re-owned on member removal | Test: key fails after its creator is removed |
| As a tenant admin, I invite an address at a domain I do not control to phish them with a trusted sender | Rate limit invites per tenant; invite mail states the inviter; abuse reporting link | Test: invite rate limit returns `429` |
| As any user, I trigger the most expensive export repeatedly to degrade service for others | Per-tenant concurrency limit of one export; async job with queue quota | Test: second concurrent export is rejected |

### 4.6 Worked register: multi-tenant SaaS API

Applying STRIDE-per-element to the DFD in §3.2 and rating with §3.6. This is the condensed table a reviewer reads; the YAML in §4.1 is the source of truth.

| ID | Element | STRIDE | Scenario | L | I | Decision & control | Verification |
|---|---|---|---|:-:|:-:|---|---|
| T-001 | Flow 3 | E | Foreign invoice ID loaded by primary key | H | H | Tenant-scoped repository + RLS | Cross-tenant negative tests |
| T-002 | Flow 2 | S | API service trusts an `X-Tenant-Id` header that a client can set if it reaches the service directly | M | H | Gateway strips inbound identity headers; service verifies the token itself; network policy admits only the gateway | Test: direct request with forged header is rejected |
| T-003 | API service | T | `tenant_id` in request body honoured on create | H | H | Strict schema rejects unknown fields; tenant derived from principal | T-003 test in §4.3 |
| T-004 | Edge | S | Missing auth on a newly added route | M | H | Deny-by-default router: routes without a declared policy fail startup | Route-table policy test |
| T-005 | API service | E | Bulk export bypasses per-object authorization | M | H | Export query runs inside the same tenant-scoped transaction | Export test with two tenants |
| T-006 | Cache | I | Response cached under a key without the tenant | M | H | Cache key builder requires `tenant_id` argument | Unit test on key builder; cross-tenant cache test |
| T-007 | Flow 7 | I | Webhook SSRF to private/metadata address | H | H | Egress guard + proxy; no response body stored | Egress tests incl. redirect and DNS rebinding cases |
| T-008 | Object storage | I | Predictable or long-lived object URL | M | H | Private bucket; signed URL with short expiry; key prefix per tenant | Test: unsigned and expired URLs denied |
| T-016 | Queue / worker | T | Job payload carries attacker-chosen `tenant_id` | L | H | Only the API role can publish; worker re-validates resource ownership | Worker test with mismatched tenant |
| T-017 | Flow 1 | D | Unbounded list/export exhausts DB pool for all tenants | H | M | Per-tenant rate limit and concurrency cap; pagination maximum; statement timeout | `429` test; load test |
| T-018 | PostgreSQL | D | One tenant's heavy query starves shared connections | M | M | Per-tenant concurrency limit at the service; statement timeout | Load test with noisy tenant |
| T-019 | API service | I | Error response includes SQL or stack trace | M | M | Central error mapper to problem responses; details only in logs | Test: forced error body has no internals |
| T-020 | Audit log | R | Admin action cannot be attributed, or log is editable by the actor | M | M | Append-only audit store written by a separate role | Test: audit event emitted; app role cannot update/delete |
| T-012 | Flow 10 | R | Staff impersonation without recorded reason | M | M | **Accepted** until console rewrite; review date set | — |
| T-021 | Flow 8 | S | Gateway accepts a token from the right IdP but for another application | M | H | Validate `aud` and `iss`; pin algorithms | Wrong-audience token test |

### 4.7 Lightweight per-PR threat model

Add this block to the pull request template. Answering "no" to all five is a valid, fast outcome; a "yes" requires the three lines below it.

```markdown
## Security impact

- [ ] Adds or changes an input that crosses a trust boundary (endpoint, webhook, file, queue message, CLI arg from untrusted source)
- [ ] Adds or changes who can do what (route, role, permission, tenant scoping, impersonation)
- [ ] Adds or changes an outbound call, a stored secret, or a cryptographic operation
- [ ] Adds or changes storage, logging, or export of personal or tenant data
- [ ] Adds a dependency, build step, or CI permission

If any box is checked:

- **What can go wrong** (one line per threat, cite the flow):
- **What stops it** (control and where it lives in the diff):
- **What proves it** (test name / CI check / alert):
- Register updated: yes / not needed because ...
```

Escalate from per-PR to a full session when the change introduces a new element on the diagram, a new boundary, or when the author cannot name the control in one line.

---

## 5. Security & Performance Considerations

- **The threat model is sensitive but not secret.** It lists weaknesses and accepted risks. Keep it in the private repository with the code; do not paste it into public issue trackers. Do not treat secrecy of the model as a control — every mitigation must hold against an attacker who has read it.
- **Verification cost.** Negative tests against a deployed environment are slower than unit tests. Keep the cross-tenant suite small and deterministic (two seeded tenants, a handful of resource types) and run it on every PR; run the full role × endpoint matrix on merge to the main branch if it exceeds a few minutes.
- **Generated matrices beat hand-written lists.** Derive the role × endpoint authorization test from the route table at test time, so a route added without a policy fails the suite instead of silently lacking coverage.
- **Staleness is the main failure.** Re-review on the triggers in §1, and at a fixed interval for systems that rarely change (annually is a common starting point). The `reviewed` date in the register makes staleness visible.
- **Controls must fail closed** (`R-232`). For each mitigation, ask what happens when its dependency is down: an unreachable policy engine denies; an unreachable rate limiter is a decision to make explicitly per endpoint, with authentication endpoints denying.
- **AI agents and tool execution** add elements that classic DFDs lack: the model as a process whose instructions can be tampered with through any content it reads, and tools as flows with their own privileges. Model each tool as a flow crossing a boundary and ask the elevation-of-privilege question for it; see the agentic table in [`../../security.md`](../../security.md).

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Replacement |
|---|---|---|
| Listing the OWASP Top 10 as the "threat model" | Generic; misses system-specific flows such as the export job or admin console | DFD first, then STRIDE-per-element against numbered flows |
| Diagram with network boundaries only | Tenant boundary and staff boundary are invisible, so cross-tenant threats are never enumerated | Draw logical boundaries (tenant/tenant, staff/customer data) explicitly |
| Threats with no decision or owner | Nothing is built; the document becomes shelfware | Every row has mitigate/eliminate/transfer/accept plus owner |
| "Mitigated by code review" / "mitigated by WAF" | Unverifiable; regresses silently | Name a control in the code path and a test that fails without it |
| Only happy-path authorization tests | Proves allowed users can act, not that others cannot | Negative tests per threat; generated role × endpoint matrix |
| Returning `403` for objects in other tenants | Confirms the object exists, enabling enumeration | Return the same `404` as for a missing object |
| Rating everything High | Removes prioritization; team stops trusting the ratings | Written criteria per level; force a ranking |
| One large model at project start, never updated | Diverges from the system within weeks | Register in the repo; per-PR block; `reviewed` date checked |
| Modeling only external attackers | Misses malicious tenants, compromised dependencies, and staff misuse | Include authenticated tenant, insider, and supply-chain actors |
| Skipping privacy because "security covered it" | Linking, over-collection, and retention problems are not STRIDE findings | LINDDUN pass on every flow carrying personal data |

---

## 7. Verification Checklist

- [ ] A data-flow diagram exists in the repository with numbered flows and explicit trust boundaries, including logical ones (tenant/tenant, staff/customer data, platform/third party).
- [ ] STRIDE-per-element has been applied to every element and boundary-crossing flow; the applicability table was used to avoid gaps.
- [ ] An attack tree exists for the single most damaging outcome, and every leaf has a control or a recorded finding.
- [ ] Abuse cases are written for every feature involving money, quotas, trials, invites, or refunds.
- [ ] A LINDDUN pass was done for every flow carrying personal data.
- [ ] Every threat has likelihood, impact, a decision, and an owner; accepted risks have a rationale and a review date.
- [ ] Every mitigated threat links to a test, CI check, or alert, and the register validator passes in CI.
- [ ] Cross-tenant negative tests cover read, write, list/export, and cache paths, and return responses indistinguishable from "not found".
- [ ] The pull request template contains the security-impact block, and PRs touching the triggers in §1 fill it in.
- [ ] The register's `reviewed` date is within the agreed interval, and the diagram matches what is deployed.

<!-- devskill:eof path=sections/security/threat-modeling.md read-check=28762f -->
