# 📚 Documentation Standards, Architecture Decision Records & Runbooks

> **Standard Identifier**: `WF-DOCS-ADR-001`  
> **Status**: Active / Production Standard  
> **Target Audience**: All Engineers, Tech Leads, Technical Writers, AI Coding Agents  
> **Classification**: Level 4 Workflow Standard  
> **Governing Rules**: **R-017**, **R-018**, **R-023**, **R-168**, **R-170**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Documentation lives next to the code it describes, changes in the same pull request, and is reviewed and tested like code. Write down decisions and their reasons; code already records what was done, but never why the alternatives were rejected.*

Documentation fails in two ways: it is missing, or it is wrong. Wrong is worse, because readers act on it. Every practice here aims at one of two outcomes — making the right document cheap to write at the moment the knowledge exists, or making a stale document detectable by a machine.

Principles:

1. **Docs as code**: plain-text formats in version control, reviewed in PRs, built and link-checked in CI.
2. **One source of truth per fact**: generate reference material from the artifact that defines it (schema, OpenAPI spec, CLI definition, config struct). Hand-copied facts drift.
3. **One document, one purpose**: a page that tries to teach, instruct, specify and justify at once does none of them well (Diátaxis, §3).
4. **Decisions are immutable records**: an ADR is superseded, never rewritten.
5. **Every document has an owner and a review signal**; unowned docs are deleted or adopted.

---

## 2. Docs-as-Code Layout

```text
repo/
├── README.md                    # Entry point: what, why, quickstart, links (see §4)
├── CHANGELOG.md                 # Human-readable release history (see §8)
├── CONTRIBUTING.md              # Dev setup, test commands, PR conventions
├── docs/
│   ├── tutorials/               # Learning-oriented
│   ├── how-to/                  # Task-oriented
│   ├── reference/               # Generated where possible (API, CLI, config)
│   ├── explanation/             # Architecture, concepts, trade-offs
│   ├── adr/                     # 0001-record-architecture-decisions.md, ...
│   ├── runbooks/                # One file per alert or operational procedure
│   └── diagrams/                # Text sources (Mermaid, etc.), not exported images only
├── openapi/openapi.yaml         # API source of truth (see §7)
└── .github/CODEOWNERS           # Docs paths mapped to owning teams
```

| Decision | Choose | When |
| :--- | :--- | :--- |
| Where does a doc live? | Same repository as the code | It describes that code's behavior, API, operation or decisions |
| | Central docs repo / handbook | It spans many repositories (org-wide standards, onboarding) |
| | Wiki / shared doc tool | Ephemeral or collaborative drafting (meeting notes, brainstorming); promote durable conclusions into the repo |
| Format | Markdown | Default; lowest friction, renders everywhere |
| | Richer markup (MDX, AsciiDoc, reStructuredText) | Published doc sites that need includes, tabs, cross-reference checking |
| Reference docs | Generated from source | Anything with a machine-readable definition |
| | Hand-written | Only when no definition exists; then add a test that fails on drift |

CI for documentation should at minimum: lint Markdown, check internal links and anchors, validate code blocks where feasible (compile or run snippets), build the site if one exists, and check that generated reference files are up to date (regenerate and fail on diff).

---

## 3. Diátaxis: Four Documentation Types

Diátaxis sorts documentation by what the reader is doing — studying or working — and what they need — practical steps or theoretical knowledge.

| Type | Reader's need | Oriented to | Form | Example title | Must not contain |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Tutorial** | "I am new; teach me" | Learning | A guided lesson with a guaranteed outcome | "Build your first webhook consumer" | Choices, alternatives, exhaustive options |
| **How-to guide** | "I need to accomplish X" | A task | Numbered steps for a competent user | "Rotate the signing key" | Teaching of concepts, long explanations |
| **Reference** | "What exactly is the behavior of Y?" | Information | Dry, complete, consistently structured | "Configuration options", "API reference" | Instructions, opinions |
| **Explanation** | "Why is it this way?" | Understanding | Discursive prose, context, trade-offs | "Why we use event sourcing for billing" | Step-by-step instructions |

Decision procedure for a new page:

1. Is the reader learning or doing their job? Learning → tutorial or explanation. Working → how-to or reference.
2. Do they need actions or knowledge? Actions → tutorial or how-to. Knowledge → reference or explanation.
3. If a draft answers two of these, split it and link the halves.

Practical consequences:

- A **tutorial** is tested end to end on a clean machine before each release; a tutorial that fails at step 4 teaches the reader not to trust the rest.
- A **how-to** states its preconditions at the top and ends with a verification step ("you should now see...").
- **Reference** mirrors the structure of the thing described (one section per endpoint/command/option) and is generated when possible.
- **Explanation** is where ADR context gets summarized for newcomers; link to the ADRs rather than duplicating them.

---

## 4. README Minimum Contents

A reader should be able to decide within a minute whether this repository is what they need, and run it within a few more.

| Section | Must answer | Notes |
| :--- | :--- | :--- |
| **Title + one-paragraph description** | What is this, who is it for, what problem does it solve? | State what it is not, if commonly confused |
| **Status** | Is it production, experimental, deprecated? Who owns it? | Team name/channel, not an individual |
| **Quickstart** | What is the shortest path to seeing it work? | Copy-pasteable commands, tested in CI where possible |
| **Prerequisites** | What must be installed/configured first? | Point to the toolchain file rather than restating versions |
| **Configuration** | Which environment variables/settings exist, which are required? | Link to generated reference; never include real secrets |
| **Development** | How do I run tests, lint, build? | The exact commands CI runs |
| **Architecture pointer** | Where do I read about how it works and why? | Link to `docs/explanation/` and `docs/adr/` |
| **Operations pointer** | Where are runbooks, dashboards, on-call info? | Link, do not inline |
| **Contributing / License** | How do I propose a change? What are the terms? | Link to `CONTRIBUTING.md`, `LICENSE` |

Keep the README short and link outward. Anything longer than a screen or two on a single topic belongs under `docs/`. Avoid stating version numbers of dependencies in prose; they go stale — reference the manifest.

---

## 5. Architecture Decision Records (ADRs)

### 5.1 When to Write One

Write an ADR when a decision is **costly to reverse**, **affects more than one team or component**, or **will be questioned later**. Typical triggers: choosing a datastore, framework, protocol or vendor; a service boundary; an authentication model; a consistency or tenancy strategy; adopting or abandoning a pattern repo-wide; deliberately accepting a known risk or debt.

Do not write one for choices that are local, cheap to change, or already dictated by an existing ADR or standard. A useful test: would a new senior engineer plausibly ask "why on earth did they do it this way?" If yes, write it.

### 5.2 Template

```markdown
# ADR-0007: Use PostgreSQL row-level security for tenant isolation

- **Status**: Accepted
- **Date**: 2030-02-14
- **Deciders**: Platform team, Security team
- **Supersedes**: —
- **Superseded by**: —
- **Related**: ADR-0003 (multi-tenancy model), ticket PLAT-412

## Context

What forces are at play? State the problem, the constraints (technical, regulatory,
team, time), and the facts known at decision time. A reader in two years has none of
today's context: include the numbers and links you relied on. Describe the situation,
not the solution.

## Decision Drivers

- Tenant data must be isolated even if an application query omits its tenant filter.
- No additional infrastructure for the current team size.
- Query latency on tenant-scoped endpoints must not regress measurably.

## Considered Options

1. Application-level filtering only (`WHERE tenant_id = ?` in every query)
2. Row-level security in the shared database
3. Schema per tenant
4. Database per tenant

## Decision

We will use option 2: one shared schema with row-level security policies keyed on a
session variable set per transaction. State the decision in full sentences, active
voice: "We will ...".

## Rationale

Why this option over each alternative. Be specific about the trade-off accepted.

| Option | Isolation strength | Operational cost | Why not chosen |
|---|---|---|---|
| 1. App-level only | Depends on every query being right | Lowest | One missed filter leaks data |
| 2. RLS (chosen) | Enforced by the database | Low | — |
| 3. Schema per tenant | Strong | Migrations multiply per tenant | Too costly at expected tenant count |
| 4. DB per tenant | Strongest | Highest | Not justified by current requirements |

## Consequences

**Positive**: what becomes easier or safer.
**Negative**: what becomes harder, slower or riskier; new failure modes.
**Follow-up work**: migrations, tests, tooling this decision obliges us to build.

## Validation

How we will know the decision is working, and what observation would make us revisit
it (for example: "revisit if a single tenant exceeds N% of table size" with the
reasoning for the threshold).
```

### 5.3 Lifecycle

```
            ┌──────────┐  review   ┌──────────┐
  draft ───▶│ Proposed │──────────▶│ Accepted │──────────────┐
            └────┬─────┘           └────┬─────┘              │
                 │ declined             │ new ADR replaces   │ no longer relevant
                 ▼                      ▼                    ▼
            ┌──────────┐          ┌────────────────────┐ ┌────────────┐
            │ Rejected │          │ Superseded by NNNN │ │ Deprecated │
            └──────────┘          └────────────────────┘ └────────────┘
```

| Rule | Reason |
| :--- | :--- |
| Sequential, zero-padded numbers; never reused | Stable references from code and tickets |
| File name `NNNN-short-imperative-title.md` | Sortable, searchable |
| Proposed via PR; merge is acceptance | The review thread is part of the record; link it |
| Accepted ADRs are immutable except for status and "Superseded by" links | The record must show what was believed at the time |
| Changing a decision = new ADR that supersedes the old one, linking both ways | Preserves the chain of reasoning |
| Rejected ADRs are kept | They stop the same proposal being re-litigated without new information |
| Keep an index (`docs/adr/README.md`) listing number, title, status | One place to scan; can be generated |
| Link from code at the point where the decision surprises a reader | A short comment such as "see ADR-0007" is enough |

Keep ADRs short — one to two pages. If the context needs more, link a design document and let the ADR record only the decision and trade-off.

---

## 6. Runbook Template

A runbook is read by someone under stress, possibly unfamiliar with the service, possibly at night. Optimize for that reader: commands they can copy, expected outputs, and explicit stop conditions. See [`incident-response.md`](incident-response.md) for the surrounding process.

```markdown
# Runbook: API p99 latency above SLO

- **Alert**: `api_latency_p99_high` (links to alert definition and dashboard)
- **Service / Owner**: checkout-api / team-checkout (escalation: on-call rotation link)
- **Severity guidance**: P1 if checkout error rate also elevated, otherwise P2
- **Last reviewed**: 2030-01-10 by team-checkout
- **Last exercised**: 2029-11-22 (game day)

## Symptoms and impact

What the user sees, which SLO is burning, what downstream systems are affected.

## Immediate mitigation (do these first)

1. Check for a deploy in the last hour: `kubectl rollout history deploy/checkout-api -n prod`
   - If yes: roll back with `kubectl rollout undo deploy/checkout-api -n prod`.
     Expected: latency recovers within about five minutes. If it does, stop and open a ticket.
2. Check database saturation on the linked dashboard (connections, CPU, lock waits).
   - If connections are at the pool limit: go to "Connection exhaustion" below.
3. If neither applies: enable the degraded-mode flag `ops_checkout_skip_recommendations`.

## Diagnosis

| Observation | Likely cause | Go to |
|---|---|---|
| Latency rose at deploy time | Regression | Rollback (step 1) |
| DB lock waits elevated | Long transaction or migration | "Blocking queries" |
| One upstream dependency slow | Third-party degradation | "Dependency fallback" |

## Procedures

### Connection exhaustion
Numbered steps, each with the exact command, the expected output, and what to do
if the output differs.

## Do NOT

- Do not restart the database primary; failover is a separate runbook and needs the
  incident commander's approval.
- Do not scale replicas past the connection budget noted on the dashboard.

## Verification

How to confirm recovery: which graph, which threshold, for how long.

## Escalation

Who to page next, after how long without progress, and what information to hand over.

## After the incident

Update this runbook with anything that was missing or wrong. Link the post-mortem.
```

Runbook rules:

- **Every paging alert links to exactly one runbook.** An alert without a runbook is not ready to page.
- **Commands are complete and safe to paste**: no placeholders that silently do something else, destructive commands marked as such, read-only checks before mutating steps.
- **Mitigation before diagnosis**, matching the incident process.
- **Exercise them.** A runbook that has never been followed by someone other than its author is a draft; record the last exercise date.
- **Automate the stable ones.** When a procedure has been followed unchanged several times, turn it into a script or automated remediation and reduce the runbook to "run this; if it fails, do that".

---

## 7. API Documentation from a Source of Truth (OpenAPI)

The specification is the contract; documentation, client SDKs, server validation and mock servers are derived from it. Hand-written endpoint docs are not acceptable for anything with external consumers, because nothing fails when they diverge.

| Approach | How it works | Choose when | Drift control |
| :--- | :--- | :--- | :--- |
| **Spec-first** | Write `openapi.yaml`, generate server interfaces/validators, clients and docs from it | Multiple consumers, public APIs, contract agreed before implementation | Server validates requests/responses against the spec in tests |
| **Code-first** | Annotate code or typed route definitions; generate the spec from it | Single team, framework with strong typed-schema support | Commit the generated spec; CI regenerates and fails on diff |

Either way, the generated or authored spec file is committed, reviewed and diffed.

```yaml
openapi: 3.1.0
info:
  title: Orders API
  version: 2.3.0
  description: Create and retrieve orders. Versioning policy is described in the release standard.
servers:
  - url: https://api.example.com/v2
paths:
  /orders/{orderId}:
    get:
      operationId: getOrder
      summary: Retrieve an order
      description: Returns the order if it belongs to the caller's tenant.
      tags: [Orders]
      security:
        - bearerAuth: []
      parameters:
        - name: orderId
          in: path
          required: true
          schema:
            type: string
            format: uuid
      responses:
        "200":
          description: The order.
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/Order"
              examples:
                paid:
                  value:
                    id: 7f3c2b1a-0d4e-4c6f-9a8b-1e2d3c4b5a69
                    status: paid
                    total_cents: 4999
                    currency: EUR
        "404":
          description: No such order for this tenant.
          content:
            application/problem+json:
              schema:
                $ref: "#/components/schemas/Problem"
components:
  securitySchemes:
    bearerAuth:
      type: http
      scheme: bearer
  schemas:
    Order:
      type: object
      required: [id, status, total_cents, currency]
      properties:
        id: {type: string, format: uuid}
        status: {type: string, enum: [pending, paid, cancelled]}
        total_cents: {type: integer, minimum: 0}
        currency: {type: string, pattern: "^[A-Z]{3}$"}
    Problem:
      type: object
      required: [type, title, status]
      properties:
        type: {type: string}
        title: {type: string}
        status: {type: integer}
        detail: {type: string}
```

Quality bar for a spec that will be published:

- Every operation has `operationId`, `summary`, at least one success and the documented error responses, and an example.
- Every schema property has a type; required fields are listed; enums are closed deliberately.
- Auth requirements are declared per operation or globally.
- CI runs a spec linter with a shared ruleset and a **breaking-change diff** against the base branch; a breaking diff requires the version/deprecation process in [`release-versioning.md`](release-versioning.md) (R-018).
- Examples are validated against their schemas; an invalid example is worse than none.
- The same principle applies beyond REST: GraphQL schema, protobuf files, AsyncAPI for events, JSON Schema for configuration. Generate reference pages from each.

---

## 8. Changelog Conventions

A changelog is for humans deciding whether and how to upgrade. It is not the commit log. Follow the *Keep a Changelog* structure (R-170):

```markdown
# Changelog

All notable changes to this project are documented in this file.
This project adheres to Semantic Versioning.

## [Unreleased]

### Added
- Bulk export endpoint `POST /v2/exports` (#812).

## [2.3.0] - 2030-02-14

### Added
- `currency` filter on `GET /v2/orders` (#790).

### Changed
- Default page size reduced from 100 to 50; pass `limit=100` to keep the old behavior (#795).

### Deprecated
- `GET /v2/orders?state=`; use `status=`. Removal planned for 3.0.0 (#801).

### Fixed
- Refund totals rounded incorrectly for zero-decimal currencies (#799).

### Security
- Upgraded XML parser to a release that disables external entity resolution by default (#803).

## [2.2.1] - 2030-01-20

### Fixed
- Webhook retries no longer reuse an expired signature timestamp (#780).
```

| Rule | Detail |
| :--- | :--- |
| Newest first, ISO 8601 dates | Unambiguous ordering and dates |
| Fixed categories | Added, Changed, Deprecated, Removed, Fixed, Security |
| Written for the consumer | Describe the effect and the action required, not the internal refactor |
| Breaking changes are impossible to miss | Lead the entry with what breaks and the migration step |
| Link PRs/issues | Traceability without bloating the entry |
| Generated entries are edited | Automation from Conventional Commits produces a draft; a human or agent rewrites entries that would not make sense to a consumer |
| Internal-only changes are omitted | Refactors, CI changes and test changes do not belong unless they affect consumers |

Tooling options for generating the draft are compared in [`release-versioning.md`](release-versioning.md).

---

## 9. Diagrams as Code

Diagrams stored only as exported images cannot be diffed, reviewed or updated by the next person. Keep the text source in the repository and render it in the docs build or natively in the Markdown viewer.

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant A as Orders API
    participant D as Database
    participant Q as Outbox Relay
    C->>A: POST /orders (Idempotency-Key)
    A->>D: BEGIN; insert order; insert outbox row; COMMIT
    A-->>C: 201 Created
    Q->>D: Poll unpublished outbox rows
    Q-->>Q: Publish order.placed
```

| Need | Diagram type | Guidance |
| :--- | :--- | :--- |
| System in its environment | Context diagram (C4 level 1) | Users and external systems only; no internals |
| Deployable units and how they talk | Container diagram (C4 level 2) | The most useful level for onboarding; keep it current |
| Request or event flow over time | Sequence diagram | One scenario per diagram; include the failure path separately |
| Lifecycle of an entity | State diagram | Derive from, or check against, the code's state enum |
| Data model | ER diagram | Prefer generating from the schema |

Rules: one idea per diagram; a title and a legend if notation is not obvious; label every arrow with what flows; do not rely on color alone; store the source next to the document that uses it; if an image must be committed (complex layout tools), commit the editable source beside it. Generate diagrams from the system (schema, infrastructure definitions, dependency graph) whenever a generator exists — a generated diagram cannot be stale.

---

## 10. Documentation Review & Staleness Detection

### 10.1 Review

| Check in PR review | Question |
| :--- | :--- |
| Behavior change | Did the user-facing docs, reference and changelog change in the same PR? |
| New config/flag/endpoint | Is it in the generated reference (regenerated) and described? |
| New alert | Does it link to a runbook? |
| Significant decision | Is there an ADR, or a link to the existing one? |
| Accuracy | Did the reviewer run the commands in the doc, or does CI? |
| Type | Is the page one Diátaxis type, in the right directory? |

Map documentation paths to owning teams in `CODEOWNERS` so doc changes get an informed reviewer and every page has an owner by construction.

### 10.2 Staleness Signals

No single signal is reliable; combine cheap ones.

| Signal | How to detect | Limitation |
| :--- | :--- | :--- |
| Broken links/anchors | Link checker in CI | Finds only structural rot |
| Review date exceeded | `last_reviewed` front matter + interval, checked by script | Depends on honest reviews |
| Code changed, doc did not | Compare last-commit dates of a doc and the source paths it declares | Heuristic; noisy for stable docs |
| Snippets no longer run | Execute or compile code blocks in CI | Not all snippets are runnable |
| Generated reference differs | Regenerate and diff in CI | Only for generated docs |
| Nobody reads it | Page analytics / search logs | Requires a published site |

```python
#!/usr/bin/env python3
"""Report docs whose review date has lapsed or whose covered source changed more recently.

Front matter contract (YAML between leading '---' lines):
    owner: team-checkout
    last_reviewed: 2030-01-10
    review_interval_days: 180
    covers: ["src/checkout/", "openapi/openapi.yaml"]
"""
from __future__ import annotations

import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

DEFAULT_INTERVAL_DAYS = 180  # starting point; shorten for runbooks, lengthen for stable explanation


def front_matter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end == -1:
        return {}
    data = yaml.safe_load(text[4:end])
    return data if isinstance(data, dict) else {}


def last_commit(paths: list[str]) -> datetime | None:
    out = subprocess.run(
        ["git", "log", "-1", "--format=%cI", "--", *paths],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return datetime.fromisoformat(out) if out else None


def audit(docs_root: Path, today: date) -> list[str]:
    problems: list[str] = []
    for doc in sorted(docs_root.rglob("*.md")):
        meta = front_matter(doc)
        if not meta.get("owner"):
            problems.append(f"{doc}: no owner")
        reviewed = meta.get("last_reviewed")
        if not isinstance(reviewed, date):
            problems.append(f"{doc}: missing or invalid last_reviewed")
            continue
        interval = timedelta(days=int(meta.get("review_interval_days", DEFAULT_INTERVAL_DAYS)))
        if reviewed + interval < today:
            problems.append(f"{doc}: review overdue since {reviewed + interval}")
        covers = [p for p in meta.get("covers", []) if Path(p).exists()]
        if covers:
            changed = last_commit(covers)
            reviewed_at = datetime.combine(reviewed, datetime.max.time(), tzinfo=timezone.utc)
            if changed and changed > reviewed_at:
                problems.append(f"{doc}: covered source changed {changed.date()} after last review")
    return problems


if __name__ == "__main__":
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "docs")
    found = audit(root, date.today())
    print("\n".join(found) if found else "all docs within review policy")
    sys.exit(1 if found else 0)
```

Run it on a schedule and open one issue per owning team rather than failing unrelated PRs; reserve PR-blocking checks for deterministic ones (links, generated-file diff, snippet execution). When a stale doc has no owner willing to review it, delete it — version control keeps the history, and a missing page misleads nobody.

---

## 11. What Agents Should Write Down After a Task

An agent's context is discarded at the end of a session. Anything learned and not written into the repository or the PR is lost and will be rediscovered at cost. Equally, an agent that writes documents nobody asked for creates noise and stale pages. The rule: **record what a future reader could not recover from the diff, in the place that reader will look, and nothing else.**

| Learned or produced | Write it in | Not in |
| :--- | :--- | :--- |
| What changed and why, how it was verified, what was not verified | PR description (R-168) | A new summary file in the repo |
| A user-visible behavior change | Changelog entry / changeset; affected how-to or reference page | Commit message only |
| A non-obvious constraint in the code ("must stay sorted; binary search below") | A short comment at that line | A separate document |
| A decision between real alternatives with lasting consequences | ADR (proposed status, for human acceptance) | Buried in PR discussion |
| A new operational procedure or alert | Runbook, linked from the alert | Chat |
| A reusable fix for a recurring failure | The project's solutions/knowledge base (see [`../agents/compound-engineering-knowledge.md`](../agents/compound-engineering-knowledge.md)) | The agent's private notes |
| Setup or command that turned out to be required | README / CONTRIBUTING, replacing the wrong instruction | An extra "notes" file |
| Work deliberately left undone, with the reason | PR description and a tracked issue | A marker comment in code with no issue |
| Assumptions that could not be verified | PR description, stated as assumptions | Presented as facts |

Constraints on agents:

- Do not create documentation files unless the task asks for them or one of the rows above applies; prefer editing the existing page.
- Preserve existing comments and docstrings that remain true (R-017); update the ones the change made false.
- Report honestly: state what was run and its result. "Tests pass" requires having run them; otherwise write "not run" and why.
- Do not restate the diff in prose. Describe intent, risk and verification.
- Never write secrets, tokens, personal data or internal hostnames into docs, examples or PR text.
- An ADR written by an agent is a proposal. Acceptance is a human decision.

---

## 12. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Docs in a separate wiki** | Lower friction to start | Diverges from code; no review; no versioning | Docs in the repo, changed in the same PR |
| **Hand-maintained API reference** | No generation pipeline | Consumers integrate against behavior that does not exist | Generate from OpenAPI/schema; diff in CI |
| **The everything page** | Mixing tutorial, how-to, reference and rationale | Nobody finds what they need | Split by Diátaxis type |
| **Editing an accepted ADR** | Treating ADRs as living design docs | History of reasoning lost | Supersede with a new ADR |
| **ADR for every choice** | Process zeal | Signal buried; ADRs stop being read | Reserve for costly-to-reverse decisions |
| **Runbook that says "investigate"** | Written by the expert for the expert | On-call cannot act | Concrete commands, expected output, stop conditions |
| **Changelog = git log** | Fully automated, never edited | Consumers cannot tell what affects them | Curated entries in fixed categories |
| **Image-only diagrams** | Drawn in a GUI tool, exported | Cannot be updated; silently wrong | Text source in repo, rendered in build |
| **Stale but confident** | No owner, no review signal | Readers act on wrong instructions | Owner + review date + staleness audit; delete the unowned |
| **Agent-generated doc sprawl** | Summaries written to files after every task | Repository fills with unmaintained notes | Write only to the destinations in §11 |

---

## 13. Verification Checklist & Production Audit

- [ ] Documentation lives in the repository and is changed in the same PR as the behavior it describes.
- [ ] CI lints Markdown, checks internal links, and fails when generated reference docs are out of date.
- [ ] Each page is one Diátaxis type and sits in the matching directory.
- [ ] The README covers description, status/owner, quickstart, prerequisites, configuration, development commands and pointers to architecture and operations docs.
- [ ] Decisions that are costly to reverse have ADRs with context, options, decision and consequences; superseded ADRs link forward.
- [ ] Every paging alert links to a runbook with mitigation steps, verification and escalation; runbooks record a last-exercised date.
- [ ] The API specification is committed, linted, checked for breaking changes in CI, and is the source for published reference docs.
- [ ] `CHANGELOG.md` follows fixed categories, newest first, with breaking changes and migration steps called out.
- [ ] Diagrams have text sources in the repository.
- [ ] Every doc has an owner; a scheduled staleness audit runs and its findings are triaged.
- [ ] Agent-produced PRs state what was verified and what was not, and add no unrequested documentation files.

<!-- devskill:eof path=workflows/documentation-adr-standards.md read-check=f59f34 -->
