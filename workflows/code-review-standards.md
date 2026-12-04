# 🔍 Senior Engineering Code Review Standards & PR Hygiene

> **Standard Identifier**: `WF-CODE-REVIEW-001`  
> **Status**: Active / Production Standard  
> **Target Audience**: Software Engineers, Tech Leads, Engineering Managers  
> **Classification**: Level 4 Workflow Standard  
> **Governing Rules**: **R-004**, **R-005**, **R-007**, **R-011**, **R-021**, **R-096**, **R-165**, **R-168**, **R-169**, **R-181**, **R-182**, **R-204**, **R-211**  
> **Related**: [`git-branching-pr.md`](git-branching-pr.md), [`unslop-code-hygiene.md`](unslop-code-hygiene.md), [`../pipelines/security-scanning-sast.md`](../pipelines/security-scanning-sast.md), [`../sections/testing-qa/test-pyramid.md`](../sections/testing-qa/test-pyramid.md)  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Code review is a critical engineering quality gate, collective code ownership mechanism, and architecture alignment checkpoint. It is not a forum for subjective style debates or nitpicking formatting. Automate syntax in CI; focus human reviews on system architecture, security invariants, data modeling, and failure modes.*

High-velocity engineering teams maintain high code quality by enforcing clear review SLAs, structured comment conventions, and small batch sizes (< 400 lines of diff per PR).

What review is for, in priority order:

1. **Catch defects that tooling cannot**: wrong behaviour that type-checks, missing authorization, unsafe migrations, unhandled failure modes, a design that cannot evolve.
2. **Confirm the evidence**: the change does what the description says, and the tests would fail if it did not.
3. **Spread knowledge**: a second person can now maintain this code.
4. **Keep the codebase coherent**: the change uses existing patterns, or deliberately replaces one.

The approval standard: **approve when the change clearly improves the overall health of the codebase and has no blocking finding, even if it is not how the reviewer would have written it.** Holding a PR for perfection has a cost (stale branches, rebases, context loss) that is usually larger than the cost of a follow-up. Conversely, "it works on my machine" is not a reason to wave through a blocking finding.

---

## 2. The Conventional Comments Standard

Reviewers must prefix comments with conventional labels to indicate severity and actionability:

| Label | Meaning | Blocking? | Example |
| :--- | :--- | :--- | :--- |
| **`issue`** | A critical bug, security vulnerability, data race, or logic error | **Yes (Blocking)** | `issue: This query is vulnerable to SQL injection because raw user input is concatenated.` |
| **`suggestion`** | A cleaner or more idiomatic alternative implementation | **Optional** | `suggestion: We could use a Set lookup here to reduce time complexity from O(N^2) to O(N).` |
| **`question`** | Seeking clarification on intent or requirement | **Requires Reply** | `question: How does this endpoint handle concurrent updates from multiple browser tabs?` |
| **`nitpick`** | Minor polish (naming, comment wording) | **No** | `nitpick: Consider renaming 'data' to 'activeCustomers' for clarity.` |
| **`praise`** | Commending clean abstractions, thorough tests, or performance wins | **No** | `praise: Great job covering the edge case where the webhook arrives before the order row exists!` |

### 2.1 Comment Anatomy

```text
<label> (<decorations>): <subject>

<discussion: the evidence, the failure scenario, and a proposed fix>
```

- **Decorations** make blocking status explicit so the author never has to guess: `(blocking)`, `(non-blocking)`, `(if-minor)` (fix it only if the change is small, otherwise open a follow-up). Add a domain tag when useful: `(security)`, `(performance)`, `(test)`.
- Additional labels from the convention that are worth adopting: `thought` (an idea, never blocking), `chore` (a process step required before merge, such as updating the changelog), `note` (information the author should be aware of).
- **Subject states the problem, the body states the failure scenario.** "This can double-charge" is weak; "If the client retries after a timeout, `charge()` runs twice because the idempotency key is generated inside the handler" is reviewable.
- Comment on the code, not the person: "this function reads the clock twice" rather than "you forgot". Ask a `question` when you are not sure; assert an `issue` only when you can describe the failing case.
- One finding per comment thread. Batch all comments into a single review submission so the author gets one notification and one coherent pass.

### 2.2 Severity Taxonomy: What Blocks and What Does Not

Labels describe the *kind* of comment; severity decides whether merge waits. The three-way triage follows **R-204**.

| Severity | Definition | Typical findings | Merge? | Comment form |
| :--- | :--- | :--- | :--- | :--- |
| **Blocker** | The intended behaviour is broken, or the change creates a security, data-loss, or irreversible-operation risk | Wrong result on the main path; injection; missing authz check; secret in the diff; destructive migration without expand/contract; test that cannot fail; build or contract break for consumers | **No** until fixed or disproved | `issue (blocking):` |
| **Should** | A real bug or operational gap that callers will hit, but outside the main path or with bounded impact | Unhandled error path; missing timeout; N+1 on a list endpoint; missing test for a branch the PR added; misleading name on a public API | Fix in this PR by default. A follow-up is acceptable only with a linked issue and the reviewer's agreement | `issue (non-blocking):` or `suggestion:` with rationale |
| **Nit** | Preference, polish, rare hypotheticals, extra performance with no measured need, guards for states that cannot occur | Naming taste; alternative but equivalent structure; "what if this is called with a negative page size" when the type forbids it | **Yes**; author's choice | `nitpick (non-blocking):` |

Rules for using the taxonomy:

- **A blocker needs a failure scenario or a violated rule.** If the reviewer cannot state the input, state, or sequence that goes wrong, it is a `question`, not an `issue`.
- **Scope-creep defence.** A request for extra options, speculative edge cases, or unrelated cleanup is at most a nit. Authors may decline nits with one sentence of rationale; reviewers should not re-litigate declined nits (**R-204**).
- **Pre-existing problems** the PR did not introduce are not blockers for it, unless the PR makes them reachable or worse. File an issue instead.
- **Style that a tool could decide is not a review comment at all.** If it matters, add the lint rule (Section 8); if it does not merit a lint rule, it does not merit blocking a human.
- **Disagreement on a blocker** is resolved by evidence first (a failing test, a reproduction, a doc reference), then by the code owner of the affected area. Do not resolve it by attrition.

---

## 3. Senior Reviewer Comprehensive Checklist

### 3.0 Risk Tiers: How Much Review a Change Needs

Review depth should track blast radius, not line count. Classify the PR first; when a PR spans tiers, the highest tier applies. The reviewer counts and evidence requirements are a starting policy to adapt.

| Tier | Change touches | Reviewers | Reviewer must | Evidence required from author |
| :--- | :--- | :--- | :--- | :--- |
| **T0 Trivial** | Docs, comments, copy, test-only additions, dependency patch bumps with a green pipeline | 1 (any engineer) | Skim the diff; confirm nothing executable is hidden in it | CI green |
| **T1 Standard** | Feature or fix inside one module; internal refactor with tests | 1 code owner | Read every changed line; run Sections 3.1 and 3.5 | Tests for new behaviour; for a bug fix, a test that failed before the fix (**R-005**) |
| **T2 Elevated** | Shared libraries, public API or event schemas, database schema, caching, concurrency, performance-critical paths, feature-flag removal | 1 code owner + 1 engineer from an affected consumer | All of Section 3; read the callers, not just the diff; check backwards compatibility and rollout order | Above, plus rollout/rollback plan, migration plan, and measurements for performance claims |
| **T3 Critical** | Authentication/authorization, payments and money movement, cryptography, PII handling, CI/CD and infrastructure definitions, destructive migrations, new third-party dependencies with runtime access | 2, including the security or platform owner | All of Section 3 and Section 6; check out the branch and exercise it; verify the single safety fact the change depends on with an executable test (**R-211**) | Above, plus threat notes, negative tests (unauthorized, cross-tenant, replay), and a tested rollback |

Two escalators that raise the tier regardless of path: the diff changes **tests and the code they cover in ways that loosen assertions**, or the diff is **larger than the description explains**.

### 3.1 Architecture & Design
- [ ] Does the change adhere to the single-responsibility principle?
- [ ] Are domain boundaries respected without cyclic dependencies between modules?
- [ ] Is there an existing utility or library that already solves this problem?
- [ ] Does the PR do one thing (**R-021**)? Refactors and behaviour changes in the same diff hide each other.
- [ ] Is every new abstraction used by at least two real call sites, or is it speculative?
- [ ] Is the change reversible? If not (data deletion, published API, sent emails), is that called out?

### 3.2 Security & Data Integrity
- [ ] Are all database queries parameterized? Zero raw string interpolations.
- [ ] Are authorization checks performed at the object level (BOLA / IDOR protection)?
- [ ] Are sensitive fields (passwords, tokens, PII) excluded from logs and error traces?
- [ ] Is all external input validated at the boundary, with size limits?
- [ ] Do new dependencies exist in the official registry under that exact name, with a plausible history (**R-007**)?

### 3.3 Concurrency & Distributed Systems
- [ ] Are race conditions possible in concurrent write paths?
- [ ] Are distributed locks, atomic database operations, or idempotency keys utilized where needed?
- [ ] What happens if an external network dependency (Stripe, Twilio) experiences 10-second latency? Are timeouts bounded?
- [ ] Is the operation safe to retry? What happens on the second delivery of the same message?
- [ ] Does every spawned task or goroutine have an owner that cancels and awaits it?

### 3.4 Performance & Database
- [ ] Are database foreign keys indexed?
- [ ] Are there hidden N+1 queries in serializers or entity mappers?
- [ ] Is data fetching paginated with reasonable max bounds?
- [ ] Does the migration avoid long locks on large tables, and is it compatible with the previous application version during rollout?
- [ ] Are in-memory collections and queues bounded?

### 3.5 Testing & Verification
- [ ] Does the PR include automated tests proving the bug is fixed or feature functions?
- [ ] Are edge cases tested (empty arrays, boundary numbers, null values)?
- [ ] Are integration tests running against realistic test containers rather than excessive mocks?
- [ ] Would each new test fail if the production change were reverted? (Mentally delete the fix; if the test still passes, it tests nothing.)
- [ ] Were any existing assertions removed, loosened, skipped, or were snapshots regenerated? If so, is the requirement change stated (**R-096**)?
- [ ] Are error paths asserted, not only the happy path?

### 3.6 Operability
- [ ] Will on-call be able to tell this is failing? (Structured log with correlation id, metric, or alert on the new path.)
- [ ] Is new configuration validated at startup, with a safe default, and documented?
- [ ] Is the feature behind a flag when exposure needs to be decoupled from deploy, and does the flag have an owner and removal plan?

### 3.7 Reading Order for an Efficient Review

1. Description and linked issue: what problem, what is out of scope.
2. Tests first: they state the intended behaviour. Missing behaviours here are the first findings.
3. Public surface: API routes, schemas, exported types, migrations.
4. Core logic, then wiring.
5. Everything else, including files that seem unrelated to the description. Unexplained files are where surprises live.

---

## 4. Reviewer & Author Responsibilities and SLAs

```
   ┌─────────────────────────────────────────────────────────┐
   │                    REVIEW TIMELINE                      │
   └────────────────────────────┬────────────────────────────┘
                                │
     Author: Creates PR < 400 lines with description & test evidence
                                ▼
     CI: Automated lint, typecheck, tests, and security scans (< 5m)
                                ▼
     Reviewer SLA: First substantive review within 4 business hours
                                ▼
     Resolution: Author resolves blocking issues; Reviewer re-reviews
```

- **PR Batch Size**: Under 400 lines of diff (excluding lockfiles and generated fixtures). Large features must be broken into stacked PRs.
- **Review SLA**: First response within 4 hours during business days.
- **Approval Policy**: Minimum of 1 approved review from a code owner; zero unresolved blocking `issue` comments.

### 4.1 Author Responsibilities

The author is the first reviewer. A PR is ready for someone else's time when:

- [ ] **Self-review is done.** The author has read the full diff in the review UI, removed debug output, stray files, and unrelated formatting changes (**R-182**).
- [ ] **CI is green** before requesting review. Reviewers should not be the linter.
- [ ] **The description is complete** (**R-168**): problem and context, the approach and alternatives rejected, test plan with real results, breaking changes, rollout/rollback. Lead with the problem, not the implementation.
- [ ] **Evidence is real.** Test output, screenshots, or command transcripts come from an actual run of this commit (**R-004**, **R-181**). "Should work" is not a test plan.
- [ ] **The risk tier is stated** and the right reviewers are requested (code owners are routed automatically; add consumers for T2+).
- [ ] **Reviewer guidance is given** for anything non-obvious: where to start, which files are mechanical, which decision the author is least sure about.
- [ ] **The PR is one concern** and within the size limit, or the description explains why not.

During review the author: replies to every blocking comment and question (fix, or explain with evidence); pushes fixes as new commits while review is in progress so the reviewer can see the delta, squashing at merge; does not resolve a reviewer's blocking thread themselves unless team convention says the author resolves after fixing; re-requests review explicitly when ready.

### 4.2 Reviewer Responsibilities

- Give the first response inside the turnaround window, even if it is "I can review this at 15:00" or a hand-off to a better reviewer.
- Review the whole PR in one pass where possible, and classify every comment (Section 2). Drip-fed rounds of new nits after each fix are the main cause of slow reviews.
- Read what the change *does not* contain: missing tests, missing error handling, missing migration for a model change, missing docs for a new config key.
- For T2+ changes, check out the branch or read the callers; the diff view hides the code that was not changed but is now wrong.
- Approve with non-blocking comments rather than withholding approval for nits ("approve with nits").
- State what was and was not reviewed when it is partial: "Reviewed the SQL and migration only; I did not review the React changes."

### 4.3 Turnaround Norms

The values are starting points. The reasoning: review latency is usually the largest component of a small PR's cycle time, and an author who waits more than a working session starts another branch, which increases work in progress and merge conflicts.

| Event | Norm | Rationale / escalation |
| :--- | :--- | :--- |
| First substantive response | Within 4 business hours; never more than one business day | If unavailable, reassign rather than let the PR age |
| Re-review after author addresses comments | Same business day | The reviewer already has context; delay wastes it |
| T3 critical or incident fix | Paged or synchronous review | A hotfix still gets a second pair of eyes; if merged under emergency policy, review happens within one business day after |
| PR with no author activity for several days | Reviewer asks once, then the PR is closed or handed over | Stale PRs rot; see [`pr-modernize-takeover.md`](pr-modernize-takeover.md) |
| More than two review rounds without convergence | Move to a call or pairing session, then record the outcome in the PR | Long comment threads are a signal that the design discussion should have happened earlier |

Reviews are interrupt-driven work scheduled at natural breaks (start of day, after lunch, between tasks); the norm does not require dropping focused work within minutes.

### 4.4 PR Size Limits and Stacking

The 400-line ceiling (**R-165**) counts added plus removed lines of hand-written code. It is a proxy for "one reviewer can hold the whole change in their head in one sitting". The limit matters less than the property it protects, so apply it with these rules:

| Situation | Guidance |
| :--- | :--- |
| Feature larger than the limit | Split into a stack: each PR compiles, passes CI, and is safe to merge alone (dark code behind a flag is fine) |
| Mechanical change (rename, codemod, formatter, generated code, vendored update) | Its own PR, any size, containing *only* the mechanical change, with the command that produced it in the description so the reviewer can re-run and compare |
| Refactor needed before a behaviour change | Two PRs: refactor with no behaviour change first, then the behaviour change on top |
| Pure deletion of dead code | May exceed the limit; reviewer verifies no remaining references |
| Schema migration plus code | Separate PRs ordered for expand/contract: add column → write both → backfill → read new → drop old |
| Change is over the limit and cannot be split | State why in the description and walk the reviewer through it; expect T2 treatment |

Typical stack order for a vertical feature: (1) schema/migration, (2) domain logic with unit tests, (3) API endpoint with integration tests, (4) UI behind a flag, (5) flag enablement. Each layer is reviewable by the person who owns that layer. Stack mechanics (rebasing, tooling, merge order) are in [`git-branching-pr.md`](git-branching-pr.md).

Counting script, usable locally or as a CI step (lockfiles, snapshots and generated paths excluded; adjust the patterns to the repository):

```bash
#!/usr/bin/env bash
set -euo pipefail

BASE_REF="${BASE_REF:-origin/main}"
LIMIT="${PR_SIZE_LIMIT:-400}"

changed=$(git diff --numstat "${BASE_REF}...HEAD" -- . \
  ':(exclude)*.lock' \
  ':(exclude)**/package-lock.json' \
  ':(exclude)**/__snapshots__/**' \
  ':(exclude)**/generated/**' \
  | awk '$1 != "-" { total += $1 + $2 } END { print total + 0 }')

echo "Hand-written lines changed: ${changed} (limit ${LIMIT})"
if [ "${changed}" -gt "${LIMIT}" ]; then
  echo "PR exceeds the size guideline. Split it, or justify the size in the description." >&2
  exit 1
fi
```

Prefer running this as a warning label rather than a hard failure until the team has agreed on the exclusion list; a hard gate that people route around with `--no-verify` or by hiding code in excluded paths is worse than none.

---

## 5. Reviewing AI-Generated Code

Code written by an agent or with heavy assistant use fails differently from human code. It is fluent, consistently formatted, and confident, so the usual reviewer heuristics ("this looks careful, so it probably is") give false comfort. Review it at one tier higher than its path alone would suggest until the evidence in the PR earns the lower tier, and look specifically for the following.

| Failure mode | What it looks like | How to check |
| :--- | :--- | :--- |
| **Hallucinated APIs** | A method, option, flag, config key, or env var that does not exist in the installed version; an import path from an older or newer major version | Open the dependency's type definitions or source at the version in the lockfile; run the code path. A type checker catches some of this, but not string-keyed options, CLI flags, or dynamically typed languages |
| **Invented or look-alike packages** | A dependency whose name is plausible but unknown; a typo-distance name | Confirm the package exists in the official registry, check its repository, age, and maintainers before it is installed anywhere (**R-007**) |
| **Plausible-but-wrong logic** | Code that reads correctly and handles the example in the prompt, but has an off-by-one at a boundary, an inverted condition, wrong units (ms vs s, cents vs dollars), a missing `await`, or timezone-naive date math | Do not review by reading alone. Pick two boundary inputs and trace them by hand, or ask for tests at those boundaries. Compare against the requirement, not against what the code "obviously intends" |
| **Over-broad diffs** | Unrequested refactors, reformatted files, renamed variables, upgraded dependencies, new abstraction layers, changed defaults far from the task | Compare the file list to the task. Every file must be explained by the description; ask for unrelated hunks to be reverted (**R-182**, **R-021**) |
| **Test tampering** | Assertions deleted or loosened (`toEqual` → `toBeDefined`), expected values edited to match new output, tests skipped or marked expected-failure, snapshots regenerated wholesale, the unit under test itself mocked, thresholds lowered | Diff test files separately and read every removed assertion (commands below). Any weakened test needs a requirement change stated in the description (**R-011**, **R-096**) |
| **Tests that cannot fail** | New tests that assert on mock return values, assert only that no exception was thrown, or duplicate the implementation's formula in the expectation | Ask: which line of production code, if deleted, makes this test fail? Revert the fix locally and confirm the test goes red (**R-005**) |
| **Unverified claims** | "All tests pass", "verified manually", benchmark numbers with no command or output | Require the command and its output for this commit (**R-004**, **R-181**). Re-run the cheapest one yourself |
| **Error-handling theatre** | Broad catch blocks that log and continue, default values returned on failure, fallbacks that hide a broken primary path | For each catch: what does the caller observe when this fires? Silent degradation on a money or data path is a blocker |
| **Reinvented helpers** | A new utility that duplicates one already in the repository, because the agent did not search | Search the codebase for the concept before accepting a new helper |
| **Stale or mismatched idioms** | Deprecated API usage, patterns from a different framework version, conventions that differ from the surrounding code | Compare with neighbouring files; check the framework's current migration notes |
| **Narrative noise** | Comments that restate the code, change-log comments, apologies, leftover scaffolding | Remove; see [`unslop-code-hygiene.md`](unslop-code-hygiene.md) |
| **Security regressions by convenience** | Disabled TLS verification, wildcard CORS, widened IAM policy, auth check removed "to make the test pass" | Run Section 6 on any diff touching these areas regardless of stated intent |

Commands that surface test tampering and over-broad diffs quickly:

```bash
BASE_REF="${BASE_REF:-origin/main}"

# 1. Which test and snapshot files changed, and by how much?
git diff --stat "${BASE_REF}...HEAD" -- '*test*' '*spec*' '*__snapshots__*'

# 2. Every assertion line that was REMOVED from a test file
git diff "${BASE_REF}...HEAD" -- '*test*' '*spec*' \
  | grep -nE '^-[^-].*(expect\(|assert|require\.|should)' || true

# 3. Tests newly skipped, focused, or marked expected-to-fail
git diff "${BASE_REF}...HEAD" \
  | grep -nE '^\+.*(\.skip\(|\.only\(|xit\(|xdescribe\(|pytest\.mark\.(skip|xfail)|t\.Skip\(|#\[ignore\])' || true

# 4. Lint/type suppressions and coverage exclusions added by the change
git diff "${BASE_REF}...HEAD" \
  | grep -nE '^\+.*(eslint-disable|noqa|nolint|pragma: no cover|istanbul ignore|allow\(clippy)' || true

# 5. Files touched, to compare against the task description
git diff --name-status "${BASE_REF}...HEAD"
```

Process rules for agent-authored PRs:

- **A human is accountable for every merged line.** The person who opens or approves the PR owns it as if they had typed it; "the agent wrote it" is not a review outcome.
- **The author of the PR must have run it.** Agent-reported verification is re-executed by the human author or by CI before review is requested.
- **An agent reviewing an agent is a filter, not an approval.** Automated review can pre-screen and reduce human load; the required approval from a code owner (**R-169**) still comes from someone who read the diff. If an AI reviewer is used, give it the diff and the requirement, not the author's summary, so its read is independent.
- **Ask for the smaller diff.** When an agent PR is over-broad, the cheapest fix is regenerating with a narrower instruction, not reviewing the excess.

---

### 5.1 Four Checks for Every Agent Diff, and the Multi-Agent Protocol

For each agent-written diff, check:
1. **Scope**: did it touch only what the task required?
2. **Missing edge cases**: what is absent (empty, failure, concurrency, malformed input)?
3. **Baked-in assumptions**: did it guess an API shape, config value or business rule?
4. **Tests**: do they exercise the changed behavior, or restate the implementation?

Run the code path yourself. When something is off, ask the agent to explain its reasoning before fixing it silently. The answer exposes the wrong assumption at its source.

For a rigorous review, use [`../agents/multi-agent-pr-review.md`](../agents/multi-agent-pr-review.md):
- seven review angles;
- consistency obligations;
- a skeptic per finding;
- separate confidence and severity scores, reporting only confidence ≥75 at P0/P1;
- policy read at the base SHA;
- "not covered" never counted as "clean".

## 6. Security Review Prompts

Use these as questions to ask of the diff. They are prompts for a reviewer's attention on T2/T3 changes and whenever the listed area is touched; they do not replace scanners (Section 8) or a threat model. Reference material: [`../security.md`](../security.md).

| Area touched | Ask |
| :--- | :--- |
| **Any new endpoint or handler** | Who may call this? Where is authentication enforced, and is it enforced by default (deny unless declared public)? Is authorization checked against *this object and tenant*, not only "is logged in"? What is the rate limit? |
| **Input handling** | What is the largest and strangest input this accepts? Is it validated by schema at the boundary? Does any input reach SQL, a shell, a file path, a template, a regex, a URL fetch, or a deserializer without parameterization or allow-listing? |
| **Output and rendering** | Is user-controlled content encoded for its sink (HTML, attribute, URL, JSON-in-script)? Does the response include fields the caller is not entitled to (over-fetching from the ORM model)? |
| **Authentication and sessions** | Are tokens compared in constant time? Is the session rotated on privilege change? Are error messages and timing uniform for unknown vs known accounts? |
| **Secrets and configuration** | Is any credential, key, or token in the diff, a fixture, a log line, or an error message? Are new secrets read from the secret manager, and is there a rotation path? |
| **Data and privacy** | Does this add or expose personal data? Is it logged, cached, sent to a third party, or included in analytics? Is there a retention and deletion path? |
| **Files and uploads** | Are type, size, and name validated server-side? Can the stored path be influenced by the user? Is the content served from an origin that cannot execute it? |
| **Outbound requests** | Can a user control the destination (SSRF)? Are redirects followed? Are timeouts and response size bounded? Are webhooks' signatures verified before parsing? |
| **Dependencies** | Why this package? Who maintains it? Does it run install scripts? Is the version pinned in the lockfile, and is the licence acceptable? |
| **Cryptography** | Is a vetted library primitive used as intended, with no custom construction? Are random values from a CSPRNG? Are algorithms allow-listed rather than taken from the input? |
| **CI/CD and infrastructure** | Does this widen a permission (IAM, token scope, workflow `permissions`)? Can untrusted PR code reach secrets? Are third-party actions/images pinned? Is the change reversible? |
| **Error handling** | On failure, does this fail closed? Does the error path leak stack traces, queries, or internal hostnames to the client? |
| **Multi-tenancy** | Is every query scoped by tenant, and is there a negative test proving tenant A cannot read tenant B's object by id? |

For T3 changes, require at least one **negative test per trust boundary** the diff touches (unauthenticated → 401, wrong tenant → 403/404, tampered signature → rejected, replayed request → no second effect). A security property with no failing-case test is an assumption.

---

## 7. Concrete Code Examples: High-Impact Review Patterns

### 7.1 Flagging SQL Vulnerabilities (Blocking Issue)

Review comment:

> **issue (security, blocking)**: User input is concatenated into SQL.
> `input.email` reaches the query string unescaped, so a value containing a quote changes the statement (for example it can make the `WHERE` clause always true and return another user's row). Use a parameterized query; the driver then sends the value separately from the statement text.

```typescript
// ❌ BAD: SQL Injection risk
const user = await db.query(`SELECT * FROM users WHERE email = '${input.email}'`);

// ✅ GOOD: Parameterized prepared statement
const user = await db.query('SELECT * FROM users WHERE email = $1', [input.email]);
```

### 7.2 Recommending O(1) Data Structures (Suggestion)

Review comment:

> **suggestion (performance, non-blocking)**: `allowedIds.includes()` inside `.filter()` is $O(N \times M)$.
> With the current page size this is small, so this does not block. If `allowedIds` can grow to thousands, building a `Set` first makes each lookup $O(1)$ on average.

```typescript
// ✅ GOOD: Optimized Set lookup
const allowedIdSet = new Set(allowedIds);
return items.filter(item => allowedIdSet.has(item.id));
```

### 7.3 Catching a Weakened Test (Blocking Issue)

Review comment:

> **issue (test, blocking)**: The assertion on the refund amount was replaced with an existence check.
> Before this PR the test asserted `refund.amountCents === 1250`; it now asserts only that `refund` is defined, and the description does not mention a requirement change. With this assertion the test passes for any amount, including zero. Either restore the exact assertion, or state the new expected amount and why the requirement changed (**R-096**).

```typescript
// ❌ BAD: passes for any refund object
expect(refund).toBeDefined();

// ✅ GOOD: asserts the business outcome
expect(refund).toEqual({ orderId: "ord_1", amountCents: 1250, reason: "duplicate_charge" });
```

### 7.4 Missing Object-Level Authorization (Blocking Issue)

Review comment:

> **issue (security, blocking)**: The handler checks that the caller is logged in but not that the invoice belongs to the caller's tenant.
> Any authenticated user can read any invoice by iterating ids. Scope the lookup by tenant and return 404 when it is not found, and add a test where tenant B requests tenant A's invoice id.

```typescript
// ❌ BAD: authenticated, but not authorized for this object
const invoice = await invoices.findById(req.params.id);

// ✅ GOOD: ownership is part of the query
const invoice = await invoices.findByIdForTenant(req.params.id, principal.tenantId);
if (invoice === null) {
  return res.status(404).json({ type: "about:blank", title: "Not Found", status: 404 });
}
```

### 7.5 Declining a Nit with Rationale (Author Reply)

> Reviewer — **nitpick (non-blocking)**: Could add a `maxRetries` option here in case callers want to tune it.
>
> Author — Declining for now: there is one caller and it wants the default. Adding the option means a new public parameter to document and test with no current user. Happy to add it when a second caller needs it.

---

## 8. Automated Checks to Delegate to Tooling

Anything a machine can decide deterministically should never consume a reviewer's attention. If a recurring review comment could be a rule, write the rule.

| Concern | Delegate to | Gate |
| :--- | :--- | :--- |
| Formatting, import order | Formatter (Prettier, Ruff format, gofmt, rustfmt) in pre-commit and CI | Block |
| Style and common bug patterns | Linter (ESLint, Ruff, golangci-lint, Clippy) with warnings as errors in CI | Block |
| Type errors | Type checker in strict mode | Block |
| Unit/integration tests | CI test lanes (see [`../sections/testing-qa/test-pyramid.md`](../sections/testing-qa/test-pyramid.md)) | Block |
| Coverage regression on changed lines | Diff-coverage tool | Block or warn, per team policy |
| Secrets in the diff | Secret scanner (gitleaks, platform push protection) | Block |
| Vulnerable or unlicensed dependencies | SCA and licence scanners | Block on high severity |
| Injection and unsafe API patterns | SAST (Semgrep, CodeQL) | Block on high-confidence rules; route the rest to triage |
| Infrastructure misconfiguration | IaC scanners (Checkov, tfsec/Trivy config) | Block on high severity |
| Unsafe migrations (locking DDL, non-concurrent index) | Migration linter (for PostgreSQL, tools such as Squawk) | Block |
| Breaking API/schema changes | OpenAPI diff, `buf breaking`, GraphQL schema check | Block unless labelled as intentional |
| Commit/PR title format | commitlint or equivalent | Block |
| PR size | Script in Section 4.4 or a size labeller | Warn |
| Reviewer routing | `CODEOWNERS` + branch protection (**R-169**) | Required approval |
| Bundle size / performance budgets | Budget check in CI | Block over budget |
| Dead code, unused exports and dependencies | Knip, `ts-prune`, `vulture`, `cargo udeps`, linters' unused rules | Warn, then ratchet to block |
| Skipped/focused tests committed | Lint rule (`no-only-tests`, `no-skipped-tests`) or a grep step | Block `.only`; warn on new skips |

Scanner setup is covered in [`../pipelines/security-scanning-sast.md`](../pipelines/security-scanning-sast.md).

What remains for humans after automation: whether the change solves the right problem; whether the design fits; whether the tests check the right behaviour; authorization logic; failure modes and rollout; naming of public concepts; and whether the PR is honest about what it does.

Code-owner routing example (paths and team handles are illustrative and written in backticks-free plain form because this file is read by the platform, not rendered):

```text
# CODEOWNERS: last matching pattern wins
*                         @acme/engineering
/apps/web/                @acme/frontend
/services/billing/        @acme/payments
/services/auth/           @acme/security @acme/platform
/db/migrations/           @acme/data-platform
/.github/workflows/       @acme/platform
/infra/                   @acme/platform
```

---

## 9. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Monolithic Mega-PRs** | Submitting > 1,000 lines of diff in a single PR | Review fatigue; bugs approved without proper inspection | Break into Stacked PRs (< 400 lines each) |
| **Subjective Style Debates** | Debating formatting or import orders in review comments | Wastes senior engineering hours; delays delivery | Automate formatting and linting via CI tools (Prettier, Ruff) |
| **Silent LGTM Approvals** | Rubber-stamping PRs without inspecting logic or tests | Production outages from uninspected edge cases | Enforce mandatory review checklists on critical paths |
| **Unlabelled Comments** | Reviewer does not state whether a comment blocks | Author fixes nits and misses the real issue, or stalls on optional feedback | Conventional labels with `(blocking)` / `(non-blocking)` |
| **Drip-Feed Reviewing** | New rounds of unrelated comments after each fix | PR takes days; author stops trusting the process | One complete pass; later rounds only verify fixes |
| **Scope Creep by Review** | Reviewer requests unrelated improvements | PR grows past reviewable size; original fix is delayed | Classify as nit or file a follow-up issue (**R-204**) |
| **Reviewing the Diff Only** | Never opening callers or running the branch on elevated-risk changes | Breakage in unchanged code that depended on old behaviour | Tiered depth (Section 3.0); read callers for T2+ |
| **Trusting Fluent Code** | AI-generated diff looks polished | Nonexistent APIs, edge-case logic errors, or weakened tests merge | Section 5 checks; trace boundary inputs; re-run evidence |
| **Green by Tampering** | Tests edited until CI passes | Suite no longer detects the regression it was written for | Review test diffs separately; blocker without stated requirement change |
| **Approval as Courtesy** | Approving because the author is senior or the PR is old | Accountability without inspection | State what was reviewed; partial reviews say so |
| **Author Self-Merge** | Bypassing required approval "because it is small" | Unreviewed change in production; audit gap | Branch protection; emergency path with post-merge review |
| **Stale Approval** | Significant commits pushed after approval | Unreviewed code rides on an old approval | Dismiss approvals on new commits for T2+ paths |

---

## 10. Verification Checklist & Production Audit

- [ ] Automated linters and formatters pass in CI before review begins.
- [ ] All comments use Conventional Comments syntax.
- [ ] PR description includes motivation, architectural summary, and reproduction/verification steps.
- [ ] Author never merges their own PR without required peer approval.
- [ ] Every comment states whether it is blocking; blockers include a failure scenario or a violated rule.
- [ ] The PR's risk tier is stated and the reviewer set matches the tier.
- [ ] PR is within the size guideline, or is a declared mechanical change, or the description justifies the size.
- [ ] Test-file changes were reviewed separately; no assertion was removed or loosened without a stated requirement change.
- [ ] For AI-assisted changes: referenced APIs and packages were confirmed to exist at the pinned versions, and verification output comes from a real run of this commit.
- [ ] Security prompts were applied to every touched area in Section 6; T3 changes include negative tests per trust boundary.
- [ ] First review response arrived within the team's turnaround norm; stalled threads were moved to a synchronous discussion and the outcome recorded.
- [ ] Recurring review comments from this PR were turned into a lint rule, template item, or check where possible.

<!-- devskill:eof path=workflows/code-review-standards.md read-check=917e03 -->
