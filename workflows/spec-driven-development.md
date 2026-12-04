# 📐 Spec-Driven Development: Specify → Clarify → Plan → Tasks → Analyze → Implement (`workflows/spec-driven-development.md`)

> **Classification**: Specification Workflow, Clarification Algorithm, EARS Requirements, Cross-Artifact Consistency, Design Gates, Domain Glossary
> **Target Audience**: Agents and engineers turning a feature request into an approved spec, plan and task list before writing code
> **Sources**:
> - Workflow mechanics distilled from [feiskyer/claude-code-settings](https://github.com/feiskyer/claude-code-settings) (MIT). That repo carried a port of [github/spec-kit](https://github.com/github/spec-kit) (MIT) plus a Kiro-style requirements → design → tasks flow, and later "brainstorming" and "grill-me" skills.
> - Also [botingw/rulebook-ai](https://github.com/botingw/rulebook-ai) (MIT): plan-review questions.
> - Kiro-specific prompt text is not reproduced; the workflow is described in our own words.
> - EARS patterns follow Mavin et al.'s canonical forms.
> - Surfaced by KDnuggets' "10 GitHub Repositories to Master Vibe Coding".
>
> **Core Objective**: Make the requirements testable and the open questions explicit, and keep the spec, plan and tasks consistent, before implementation begins. Planning stays proportional to the change.

---

## 1. Metadata

| Attribute | Specification |
|---|---|
| **Related** | [`../specs.md`](../specs.md) (DevSkill spec format), [`context-engineering-prp.md`](context-engineering-prp.md) (the PRP execution packet), [`../agents/zero-missed-requirements.md`](../agents/zero-missed-requirements.md) (the requirement ledger and RTM), [`documentation-adr-standards.md`](documentation-adr-standards.md), [`../agents/unified-agent-stacks.md`](../agents/unified-agent-stacks.md) §6.3 |
| **When** | A new feature, a cross-cutting change, unclear requirements, or several stakeholders |
| **When not** | A bug with a clear reproduction (use [`../agents/tdd-reproduction.md`](../agents/tdd-reproduction.md)), or a trivial edit |

---

## 2. Golden Rule

> **No implementation before an approved design. The design may be three sentences, but it must exist and be approved.** "Too simple to need a design" is exactly where unexamined assumptions waste the most work. A user can explicitly waive the gate ([`../agents/full-send-delivery.md`](../agents/full-send-delivery.md)); the agent cannot waive it on its own.

---

## 3. The Flow and Its Artifacts

```
constitution.md ─► specs/NNN-feature/spec.md ─► (clarify) ─► plan.md + research.md + data-model.md + contracts/ + quickstart.md
                                                                   └─► tasks.md ─► (analyze, read-only) ─► implement, one task at a time
```

| Phase | Output | Gate |
|---|---|---|
| 0 Constitution | `memory/constitution.md`: non-negotiable project principles (test-first, simplicity, security baseline) | Every plan is checked against it |
| 1 Specify | `spec.md`: *what* and *why*, no *how* | No `[NEEDS CLARIFICATION]` markers left after clarification |
| 2 Clarify | A `## Clarifications` section in the spec | At most 5 questions (§5) |
| 3 Plan | `plan.md`, `research.md`, `data-model.md`, `contracts/`, `quickstart.md`, failing contract tests | Constitution check before and after design; complexity justified |
| 4 Tasks | `tasks.md` | Every requirement maps to at least one task, and every task to a requirement |
| 5 Analyze | A consistency report (read-only) | No CRITICAL findings |
| 6 Implement | Code, with tasks ticked off | Tests first; halt on a failed sequential task |

**Detect the phase from files, deterministically**:

| What is on disk | Next phase |
|---|---|
| No constitution | Constitution |
| No `spec.md` | Specify |
| Unresolved markers, or clarification not recorded | Clarify |
| No `plan.md` | Plan |
| No `tasks.md` | Tasks |
| Any unchecked task | Implement |
| Otherwise | Complete |

Record "clarification skipped: <reason>" explicitly, so a skipped clarification is not mistaken for a missing one.

Do not create or check out branches as a side effect of writing a spec unless the user asked for that.

---

## 4. Specify: `spec.md`

````markdown
# Feature Specification: <name>
**Status**: Draft | **Created**: <date> | **Input**: "<user request, verbatim>"

## User Scenarios & Testing (mandatory)
### Primary user story
### Acceptance scenarios (Given / When / Then)
1. **Given** a signed-in member, **When** they export orders, **Then** a CSV with their orders only is downloaded.
### Edge cases
- Empty result? Concurrent export? 10× normal volume? Revoked access mid-export?

## Requirements (mandatory)
- **FR-001**: The system shall export a member's orders as CSV.
- **FR-002**: When an export exceeds 50 000 rows, the system shall generate it asynchronously and notify the member.
- **FR-003**: The system shall authenticate users via [NEEDS CLARIFICATION: SSO, email+password, or both?]
### Key entities (if data is involved)

## Review & Acceptance Checklist
- [ ] No implementation details (stack, APIs, code structure)
- [ ] No [NEEDS CLARIFICATION] markers remain
- [ ] Every requirement is testable and unambiguous; success criteria are measurable
- [ ] Scope is bounded; dependencies and assumptions listed
````

Rules for the AI author:
- **Mark ambiguities instead of guessing.** "Login system" without an auth method becomes a `[NEEDS CLARIFICATION]` marker.
- Think like a tester: any vague requirement must fail the "testable and unambiguous" check.
- Areas that are commonly underspecified:
  - user types and permissions
  - data retention and deletion
  - performance and scale targets
  - error behavior
  - integrations
  - security and compliance

### 4.1 EARS requirement patterns (canonical)

| Pattern | Template | Example |
|---|---|---|
| Ubiquitous | The `<system>` shall `<response>`. | The API shall return RFC 9457 problem details for errors. |
| Event-driven | When `<trigger>`, the `<system>` shall `<response>`. | When a payment webhook arrives, the service shall verify its signature before parsing. |
| State-driven | While `<state>`, the `<system>` shall `<response>`. | While the account is suspended, the system shall reject new orders. |
| Optional feature | Where `<feature is included>`, the `<system>` shall `<response>`. | Where SSO is enabled, the system shall disable password login. |
| Unwanted behavior | If `<trigger>`, then the `<system>` shall `<response>`. | If the signature timestamp is older than 5 minutes, then the service shall reject the request with 400. |
| Complex | A combination of the above | While in maintenance mode, when a write arrives, the system shall return 503 with Retry-After. |

`WHEN … THEN … SHALL` is one tool's dialect, not canonical EARS; either works if the team uses it consistently. Number the criteria (`1.1`, `1.2`) so tasks can cite them.

---

## 5. Clarify: the Algorithm

1. **Scan the taxonomy.** Mark each category Clear, Partial or Missing:
   - functional scope
   - domain and data model
   - interaction and UX
   - non-functional (performance, scale, reliability, observability, security, compliance)
   - integrations
   - edge cases and failure handling
   - constraints and trade-offs
   - terminology
   - completion signals
   - leftover placeholders
2. **Build a queue of at most 5 questions** for the whole session, ranked by *impact × uncertainty*. Don't ask about things the codebase or the docs can answer; look those up.
3. **Ask exactly one question at a time.** Never reveal the queued questions. Each one must be answerable by:
   - a multiple-choice pick from 2–5 mutually exclusive options, with **your recommended option marked**; or
   - a short answer of 5 words or fewer.
4. **Integrate each answer immediately.**
   - Append `- Q: <question> → A: <answer>` under `## Clarifications / ### Session <date>`.
   - Apply the answer to the right section, *replacing* any contradicted text rather than duplicating it.
   - Save after every integration.
5. **Finish with a coverage table**: Resolved / Deferred (with reason) / Clear / Outstanding.

### 5.1 Grilling a design (deeper variant for important decisions)

- Walk the decision tree, resolving dependencies between decisions in order. Ask **one question at a time, with your recommended answer**.
- Facts come from the code; decisions come from the user.
- Challenge terminology against the glossary: "Your glossary defines *cancel* as X, but you seem to mean Y; which is it?" Sharpen vague words: "*account*: Customer or User?"
- Stress-test with concrete boundary scenarios, and cross-check the user's claims against the code: "The code cancels the whole Order, but you said partial cancel is allowed."
- Keep a **`CONTEXT.md` glossary**: project-specific terms only, no implementation detail, updated immediately.

  ```markdown
  **Order**: A confirmed request by a Customer to buy one or more Products at fixed prices.
  _Avoid_: Purchase, transaction
  ```

  Be opinionated: one term wins. For multi-context systems, add a `CONTEXT-MAP.md`.
- **Write an ADR only when all three hold**: the decision is hard to reverse, it would confuse a reader without context, and it was a real trade-off.
  - An ADR can be one paragraph (`docs/adr/NNNN-slug.md`).
  - Good topics: architecture shape, integration between contexts, lock-in technology choices, ownership boundaries, deliberate deviations from the obvious path ("so future readers don't 'fix' it"), constraints invisible in the code, and non-obvious rejections.
  - See [`documentation-adr-standards.md`](documentation-adr-standards.md).

---

## 6. Plan: `plan.md` and Companions

1. **Technical context.** Language and version, primary dependencies, storage, testing, target platform, performance goals, constraints and scale. Each item has a value or `NEEDS CLARIFICATION`.
2. **Constitution check (a gate).** Every violation goes into a *Complexity Tracking* table, `| Violation | Why needed | Simpler alternative rejected because |`, or the design changes.
3. **Phase 0, `research.md`.** For each unknown: Decision / Rationale / Alternatives considered. All `NEEDS CLARIFICATION` items are resolved here.
4. **Phase 1, design.**
   - `data-model.md`: entities, fields, relationships, validation rules, state transitions.
   - `contracts/`: OpenAPI, GraphQL or event schemas, plus **contract tests that fail now**, because there is no implementation yet.
   - `quickstart.md`: the steps that validate the primary user story end to end.
5. **Design for isolation.** For every unit, answer three questions: what does it do, how is it used, and what does it depend on? If someone cannot understand a unit without reading its internals, redraw the boundary. Smaller units are also easier for a model to reason about and edit reliably.
6. **Re-check the constitution** after the design. Stop: tasks are a separate step.

If the request describes several independent subsystems, **decompose first**. Each subsystem gets its own spec → plan → tasks cycle.

### 6.1 Spec and plan self-review

Before showing the spec or plan to the user, fix these inline:
- leftover placeholders (TBD, TODO, `???`);
- internal contradictions;
- scope bigger than one plan;
- ambiguity: pick one reading and write it down.

Optionally run a reviewer subagent that checks completeness, consistency, clarity, scope and YAGNI. Have it flag only issues that would produce a flawed plan, and return `Approved` or `Issues Found` (each issue as `[section]: issue → impact`).

When a second model reviews a **plan**, tell it explicitly: "The code described does NOT exist yet; do not report missing implementation. Validate the plan against the current repository and return: blocking risks, ordering problems, missing steps or edge cases, open questions."

---

## 7. Tasks: `tasks.md`

```markdown
## Format: `[ID] [P?] Description (file path) — _Requirements: 1.1, 2.3_`
[P] = can run in parallel: different files, no dependency.

## Phase 1: Setup
- [ ] T001 Create module skeleton in src/exports/ — _Req: 1.1_
## Phase 2: Tests first (must FAIL before Phase 3)
- [ ] T002 [P] Contract test POST /exports in tests/contract/test_exports.py — _Req: 1.1, 1.2_
- [ ] T003 [P] Integration test "member exports own orders only" in tests/integration/test_export_scope.py — _Req: 1.3_
## Phase 3: Core implementation (only after tests fail)
- [ ] T004 [P] Export model in src/exports/models.py — _Req: 1.1_
- [ ] T005 Export service in src/exports/service.py (depends on T004) — _Req: 1.1, 1.2_
## Phase 4: Integration
- [ ] T006 Async job + notification for >50k rows — _Req: 1.2_
## Phase 5: Polish
- [ ] T007 Docs + quickstart run — _Req: all_
## Dependencies
T004 → T005 → T006
```

Generation rules:
- each contract → a contract-test task `[P]`;
- each entity → a model task `[P]`;
- each endpoint or handler → an implementation task, sequential if it shares a file;
- the same file → sequential;
- each task is **specific enough to complete without extra context**.

The tasks are a series of small, test-driven steps with no big jumps in complexity. Each builds on the previous one and ends wired in; **no orphaned code** that nothing calls.

Exclude from coding tasks anything an agent cannot do in the repository, such as user acceptance testing, production rollout or business metrics. List those separately for humans.

---

## 8. Analyze: a Read-Only Consistency Pass

Run this after tasks and before implementing. It is **strictly read-only**.

| Pass | Finds |
|---|---|
| Duplication | Near-duplicate requirements |
| Ambiguity | Vague adjectives without metrics ("fast", "scalable", "secure", "intuitive", "robust"); leftover placeholders |
| Underspecification | Requirements without measurable outcomes; tasks that reference undefined components |
| Constitution | Conflicts with a MUST principle (always **CRITICAL**) |
| Coverage | Requirements with no task, tasks with no requirement, non-functional requirements not reflected in any task |
| Inconsistency | Terminology drift, entity mismatches, contradictory ordering |

| Severity | Examples |
|---|---|
| CRITICAL | A constitution violation, a missing core artifact, a requirement with zero coverage that blocks the baseline |
| HIGH | Conflicting requirements, ambiguous security or performance requirements, untestable acceptance criteria |
| MEDIUM | Terminology drift, a missing NFR task |
| LOW | Wording |

Output a findings table `| ID | Category | Severity | Location | Summary | Recommendation |`, a coverage table (requirement → tasks), and metrics (coverage %, counts by severity). Keep at most 50 findings. Make the output **deterministic**: rerun on unchanged inputs and you get the same IDs and counts. The coverage table is the pre-implementation RTM gate in [`../agents/zero-missed-requirements.md`](../agents/zero-missed-requirements.md).

A cohesion question worth adding at the end: "What are the 3–5 most critical changes to these documents before coding starts?"

---

## 9. Implement

- Work phase by phase. Write the tests first and confirm they fail for the right reason. Then implement and tick `[X]`.
- **Run the tests.** Never adopt a rule like "only run tests if the user asks"; verification is mandatory ([`../SKILL.md`](../SKILL.md) core rule 6).
- **Halt** on a failed sequential task, or on any deviation from the approved plan. Re-plan rather than improvise.
- In interactive mode, do one task at a time and then stop for review. In an approved autonomous run, do one task at a time with external verification after each ([`../agents/ralph-reconciler-loop.md`](../agents/ralph-reconciler-loop.md)).
- In an existing codebase, follow the existing patterns. Fold in only targeted improvements to the code you touch.

---

## 10. Pitfalls & Checklist

| Pitfall | Correction |
|---|---|
| A spec full of stack choices | Specs say what and why; the plan says how |
| An agent guessing past ambiguity | Use `[NEEDS CLARIFICATION]` markers and the clarify algorithm |
| Twenty questions up front | At most 5, one at a time, multiple choice with a recommendation |
| Templates containing pseudo-code ("ERROR", `main()`) that models then execute literally | Use plain checklists and examples |
| Writing a spec silently creates and switches branches | Only branch when the user asked |
| Tasks with no requirement IDs | Cite `_Requirements: x.y_` on every task |
| "Write only the absolute minimal code" with no validation | Minimal *scope*, complete error handling and tests |
| Kiro- or vendor-specific identity text copied into prompts | Describe the workflow in your own words |
| Contract tests generated per endpoint for non-REST systems | Generate per contract type (events, RPC, CLI) |

- [ ] Constitution exists, and the plan passed its check before and after design.
- [ ] Spec uses EARS (or a consistent dialect), and no clarification markers remain.
- [ ] Clarifications recorded with dates, with at most 5 questions asked.
- [ ] Research decisions have rationale and alternatives; contracts have failing tests.
- [ ] Tasks are ordered, `[P]`-marked and requirement-linked, with no orphaned code.
- [ ] Analyze shows no CRITICAL findings, and coverage is 100% or the gaps are deferred explicitly.
- [ ] Implementation ran the tests, halted on deviations, and reported observed results.

<!-- devskill:eof path=workflows/spec-driven-development.md read-check=1e3ea5 -->
