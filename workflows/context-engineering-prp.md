# 📦 Context Engineering & PRP Packets (`workflows/context-engineering-prp.md`)

> **Classification**: Feature Planning Packets, Context Engineering, Greenfield Discovery-to-Build, Layered Validation Gates
> **Target Audience**: Agents and engineers planning features that one agent session should be able to build and verify
> **Sources**: Adapted from [coleam00/context-engineering-intro](https://github.com/coleam00/context-engineering-intro) (MIT, © Cole Medin) and [KhazP/vibe-coding-prompt-template](https://github.com/KhazP/vibe-coding-prompt-template) (MIT, © Alp Yalay). Both were surfaced by KDnuggets' "10 GitHub Repositories to Master Vibe Coding". Their promises ("works on the first try", "100% confidence") were dropped; their mechanics were kept and tightened.
> **Core Objective**: Put everything an agent needs into one reviewable packet before code starts: intent, context with reasons, gotchas, ordered tasks, and executable gates. State then moves between sessions through files, not chat history.

---

## 1. Metadata

| Attribute | Specification |
|---|---|
| **Applicability Scope** | Non-trivial features, multi-session work, greenfield MVPs, handing work to a fresh agent or subagent |
| **Related** | [`../specs.md`](../specs.md) (spec format), [`../agents/zero-missed-requirements.md`](../agents/zero-missed-requirements.md) (requirement ledger), [`session-handoff.md`](session-handoff.md), [`../scaffolding/templates/agent-instructions-kit.md`](../scaffolding/templates/agent-instructions-kit.md), [`../DEFINITION_OF_DONE.md`](../DEFINITION_OF_DONE.md) |
| **Not for** | One-line fixes and small, obvious edits. Planning must stay proportional (§2). |

---

## 2. Golden Rule

> **The implementing agent only knows what you put in the packet, plus its training data.** Write research findings *into* the packet: URLs with the specific section, real snippets, version quirks. A link list without reasons is not context.

Proportionality is what keeps this from becoming bureaucracy:

| Mode | When | Planning depth |
|---|---|---|
| **Quick** | A personal tool, a static page, or one clear change | One acceptance journey. No market study. No accounts, DB, paid services or AI unless they are needed. |
| **Guided** (default) | A normal feature | INITIAL → PRP → execute |
| **Deep** | Sensitive data, payments, multiple users, external actions, high uncertainty | Settle data boundaries, authorization and failure cases first. Get a design review before the PRP is executed. |

The stages below are a useful route, not a set of mandatory approval gates. An existing file does not prove its stage is complete. Work on an existing product does not require restarting discovery.

---

## 3. The PRP Flow (INITIAL → PRP → Execute)

A **PRP** (Product Requirements Prompt) is a PRD plus curated codebase intelligence plus a runbook. A PRD says *what*; a PRP also says *how*: file paths, library versions, patterns to mirror, test runners and gate commands.

```
INITIAL.md ──/generate-prp──► PRPs/<feature>.md ──/execute-prp──► code + green gates + report
 (human intent)     research: codebase + docs + clarify      plan → implement → validate → re-read PRP
```

### 3.1 `INITIAL.md`: the feature request

```markdown
## FEATURE:
<Specific behavior. Weak: "Build a web scraper". Strong: "Build an async scraper using
BeautifulSoup that extracts product data from e-commerce sites, handles rate limiting,
and stores results in PostgreSQL.">

## EXAMPLES:
<Files in examples/ (or existing code) to mirror. Say which aspects to copy and which not to:
"Don't copy these directly — different project. Use them for structure and error handling.">

## DOCUMENTATION:
<URLs with the specific sections, plus pasted docs under PRPs/ai_docs/>

## OTHER CONSIDERATIONS:
<Gotchas that agents keep missing in this project; constraints invisible in the code>
```

Add a section for each design surface of the domain. For example, an AI-agent feature adds `## TOOLS` (function, arguments, return value), `## DEPENDENCIES` (keys, connections, clients) and `## SYSTEM PROMPT(S)`.

### 3.2 `/generate-prp`: the research procedure

1. **Codebase analysis.** Find similar features and patterns, and the files to reference. Note naming, error-handling and test conventions. Use a read-only analyst subagent if the codebase is large (§3.5).
2. **External research.** Read library docs at specific URLs and sections, implementation examples, and known pitfalls and version quirks. Verify against the *installed* version.
3. **Clarify, only for consequential gaps.** Ask which pattern to mirror and where it integrates. Label reversible assumptions instead of asking about them.
4. **Plan before writing.** Think through the whole approach after researching and before filling the template.
5. **Write the PRP** from the template in §3.3 and save it as `PRPs/<feature-name>.md`.
6. **Quality check.** Is all the necessary context included? Are the gates executable by the agent? Does it reference existing patterns? Is the implementation path clear, and is error handling stated? End with a **Residual uncertainty** list naming what could still go wrong. Do not use a self-scored confidence number as a gate; an LLM's self-rating is not evidence.

### 3.3 PRP template

````markdown
# PRP: <feature>

## Goal
<Specific end state>

## Why
- <User and business value> - <How it integrates with existing features> - <Who has the problem>

## What
<User-visible behavior and technical requirements>

### Success Criteria
- [ ] <Observable, measurable outcome; each becomes a requirement-ledger row>

## All Needed Context
```yaml
# MUST READ — every entry says why
- url: <official API docs URL#section>
  why: <methods/sections needed>
- file: <path/to/similar_feature.py>
  why: <pattern to mirror; gotcha to avoid>
- doc: <library docs URL>
  section: <pitfalls section>
  critical: <the insight that prevents the common error>
- docfile: PRPs/ai_docs/<pasted-doc>.md
  why: <docs the user pasted into the repo>
```

### Current tree
<output of `tree -L 3` or `git ls-files` for the relevant area>

### Desired tree (each new file + its single responsibility)
```
src/feature/
  service.py      # business rules; no I/O
  repository.py   # parameterized queries only
  routes.py       # validation + auth + mapping to service
tests/feature/test_service.py
```

### Known gotchas & library quirks
```text
# CRITICAL: <library> requires <setup>, e.g. "this ORM rejects batch inserts over 1000 rows"
# CRITICAL: upstream API returns 429 above 10 req/s
```

## Implementation Blueprint

### Data models
<Types and schemas, with strict validation at the boundaries>

### Tasks (in dependency order)
```yaml
Task 1:
  MODIFY src/existing_module.py:
    - FIND pattern: "class OldImplementation"
    - INJECT after: "def __init__"
    - PRESERVE: existing public signatures
Task 2:
  CREATE src/feature/service.py:
    - MIRROR pattern from: src/similar_feature/service.py
    - KEEP: error-handling pattern identical
```

### Per-task pseudocode (critical details only; not the whole implementation)
```text
new_feature(param):
  # PATTERN: validate input first (see src/validators.py)
  # GOTCHA: client requires connection pooling
  # CRITICAL: retry 429 with jittered backoff, max 3
  # PATTERN: standard response envelope (see src/utils/responses.py)
```

### Integration points
```yaml
DATABASE: migration "<add column ... with default>", index "<...>"
CONFIG:   add FEATURE_TIMEOUT (env, default 30) to config/settings.py
ROUTES:   register feature_router under /feature in src/api/routes.py
```

## Validation Loop (run in order; fix before moving on)
- **L1 Syntax & style**: `<lint --fix> && <typecheck>`. Expected: no errors. Read each error and fix the cause.
- **L2 Unit**: happy path, invalid input, external failure (timeout, 429, malformed). If a test fails, find the root cause and fix the code. **Never mock to pass**, and never weaken an assertion.
- **L3 Integration**: start the service; `curl` the endpoint and compare against the expected JSON and status; check the logs at `<path>`.
- **L4 Domain** (where applicable): DB persistence verified by a query, a security probe (an unauthenticated or foreign-tenant request gets 401/403/404), a browser journey, or an agent eval.

## Final Checklist
- [ ] All gates pass, with observed output recorded
- [ ] Error cases handled; logs informative, no secrets
- [ ] Every success criterion is checked off with evidence
- [ ] Docs updated where behavior changed

## Anti-Patterns
- Don't create new patterns when existing ones work.
- Don't skip a gate because "it should work".
- Don't run sync I/O in an async context.
- Don't hardcode values that belong in config.
- Don't catch all exceptions; be specific.

## Residual Uncertainty
- <What could still go wrong, and how it will be checked>
````

### 3.4 `/execute-prp`: the execution procedure

1. **Load.** Read the whole PRP and the context it points to before writing any code. Extend the research where it is thin.
2. **Check preconditions.** Run `git status`. It should be clean; flag unrelated changes rather than overwriting them.
3. **Plan.** Turn the tasks into a todo list. Only one task is "in progress" at a time.
4. **Implement** task by task. Read each target file before editing it, and never edit blind. Run the typecheck after each file and fix type errors immediately rather than letting them accumulate.
5. **Validate** with L1 → L4. Fix and re-run until green. If the same error survives two attempts, stop guessing: research 3–5 candidate fixes from authoritative sources, compare them against the evidence, and pick one ([`../AGENT_PROTOCOLS.md`](../AGENT_PROTOCOLS.md) §7).
6. **Re-read the PRP** and tick each success criterion with evidence. A task moves to *done* only with test coverage. Otherwise it stays in *review* with a stated reason.
7. **Report** with a gate table:

```text
| Gate | Command | Result |
|---|---|---|
| L1 lint+types | ruff check . && mypy . | PASS (exit 0) |
| L2 unit | pytest tests/feature -q | PASS 14/14 |
| L3 integration | curl -s -w '%{http_code}' ... | PASS 201 + body matches |
| L4 security | curl as tenant B for tenant A id | PASS 404 |
Deviations from plan: <none | what changed and why>
Not checked: <e.g. Safari; production-size data>
```

### 3.5 Read-only codebase analyst (subagent output contract)

Start from the rule files (AGENTS.md, CLAUDE.md, `.cursorrules`), then the manifests. Point to exact files and line numbers. Extract runnable commands, not abstract descriptions. Look for *similar* code, not identical code.

```yaml
project:   { language, framework, structure }
patterns:
  naming:       { files, functions, classes }
  architecture: { services, models, api }
  testing:      { framework, structure, commands }
similar_implementations:
  - { file: <path:line>, relevance: <why>, pattern: <what to copy> }
libraries: [ { name, version, usage, patterns } ]
validation_commands: { syntax, test, run }
```

### 3.6 Generate a project-specific `validate` command

Write a project `validate` command once, then reuse it as the shared gate:
1. **Discover the real user workflows** from the README and docs. End-to-end tests should mirror documented journeys, not just internal APIs.
2. Include only the phases whose tooling exists in the repo: lint → types → format → unit → E2E.
3. The E2E ladder, from weakest to strongest:
   - internal API (stores a row);
   - external integration (a CLI or platform API round trip);
   - full user journey (issue → webhook → PR → comment).
4. Test setup and teardown: start the stack, poll health with a timeout, run the journeys, check error statuses (404/403), query the DB to verify persistence, then tear everything down (`docker compose down -v`).

A green `validate` is evidence that those checks passed. It does not mean "manual testing is unnecessary". Report what it does not cover.

---

## 4. Context Engineering: Write, Isolate, Select, Compress (WISC)

| Lever | Practice | Impact |
|---|---|---|
| **Write** | Externalize memory into files: plans, `MEMORY.md`, `HANDOFF.md`, commits with a `Context:` section | High |
| **Isolate** | Run research and review in subagents so their noise stays out of the main session; only conclusions come back | High |
| **Select** | Load only what the current task needs: tiered context and scoped prime commands | Multiplier |
| **Compress** | Run a focused compaction, or hand off to a fresh session | Safety net |

### 4.1 Three-tier context

| Tier | Where | Loaded | Content |
|---|---|---|---|
| 1 | `AGENTS.md` / `CLAUDE.md` | Always | Universal rules, gotchas, safety prohibitions. Keep it short: "if removing a line wouldn't cause mistakes, cut it". |
| 2 | Path-scoped rules (e.g. `.claude/rules/testing.md` with `paths: ["**/*.test.ts"]`, `.github/instructions/*.instructions.md` with `applyTo:`, Cursor `.mdc` globs) | When matching files are touched | Domain conventions, framework footguns |
| 3 | Deep docs (e.g. `.claude/docs/*.md`, 200–500 lines) | On demand | Architecture traces, references. Each doc opens with a **scout header** so a subagent can decide relevance cheaply. |

Scout header:

```markdown
# Architecture Deep Dive
> **Purpose**: End-to-end flow traces with file:line references.
> **When to use**: Cross-package data flow, debugging cross-system issues, onboarding.
> **Size**: ~500 lines — check relevance with a scout subagent before loading.
```

Never move a "never do X" rule into a tier that might not be loaded.

### 4.2 Scoped prime commands

A prime command replaces whole-repo exploration with a targeted orientation:

```markdown
# Prime <Subsystem>
## Objective
Orient on <paths> before working on <kinds of task>.
## Process
1. Structure: `ls <pkg>/src/`
2. Flow: read `<entry file>` lines 1–60 — notice <what>.
3. Contracts: read `<types file>` in full — key types <...>.
4. Recent activity: `git log -8 --oneline -- <paths>`
## Output
Under 250 words, under fixed headings: Purpose · Key files · Contracts · Conventions · Risks.
```

### 4.3 Plan in one session, execute in a fresh one

For large features:
1. **Research in parallel.** Up to four read-only subagents each cover one area: the affected packages, interfaces and types, test patterns, and related git history.
2. **Write the plan file.** The planning session writes `plans/<feature>.md`.
3. **Execute fresh.** A new session gets only the plan as context. This keeps the build session's context clean and makes the plan itself the reviewed artifact.

The planning checklist:
- **Placement**: where does the logic belong (single responsibility)? Dependency direction must not create cycles.
- **Interfaces**: add an interface method only if it has a concrete current caller.
- **Tests and lint**: the test-isolation strategy, and lint compliance.
- **Rollback and blast radius**: can the change be reverted without a DB migration?

Task-ordering rules:
- order by dependency;
- schema first;
- types and interfaces before implementations;
- tests alongside implementations;
- frontend after the API is stable.

---

## 5. Greenfield: Idea → Research → PRD → Tech Design → Agent Config → Build

Five stages, **chained by documents rather than chat history**. Each stage runs in a fresh session, reads the previous documents, and ends with a **Handoff Context** block. Do not auto-start the next stage; the user chooses when to continue.

| Stage | Input | Output (`docs/`) | Key rule |
|---|---|---|---|
| 1 Research | Idea, notes | `research-request-<app>.md`, run in a browsing tool → `research-<app>.md` | A *request* is not *findings*. Findings start with a status line: "Researched with sources / Partial research / Not researched — unverified hypotheses". Never invent citations, dates or prices. |
| 2 PRD | Findings | `PRD-<app>-MVP.md` | Features with acceptance criteria; mandatory **Out of Scope (Not in MVP)** heading; no invented market numbers |
| 3 Tech design | PRD | `TechDesign-<app>-MVP.md` | 2–3 alternatives with pros and cons per major decision; justify the choice; check stack against budget and timeline |
| 4 Agent config | PRD + design | `AGENTS.md`, `MEMORY.md`, review checklist, `agent_docs/` | See [`../scaffolding/templates/agent-instructions-kit.md`](../scaffolding/templates/agent-instructions-kit.md) |
| 5 Build | Repo + docs | Working code | Use the build prompt below. |

The build prompt:

> Read AGENTS.md, MEMORY.md, and the linked PRD and Tech Design. Propose the smallest useful first feature and how we will check it. Wait for my approval of that plan, then implement it and fix any failures in the agreed scope. Report what changed and what you actually checked.

### 5.1 Interview mechanics (discovery stages)

- **Extract first.** Restate what the attachments already answer, then ask only for what is missing ("slot-filling").
- **Ask unanswered questions one at a time** for non-technical users. Accept batched answers and never re-ask something already answered. On "I don't know", propose a default and confirm it.
- **Verification echo** (only when the brief came from conversation, not from a clear spec): restate Project, Users, Problem, 3–5 key features, Platform, Timeline and Budget, then ask "Is this accurate?". Re-echo after any correction.
- **Conflicts**: if the sources contradict the user's current instruction, show the conflict. Ask only when the choice would change the product.

### 5.2 Document guardrails (reuse these as they are)

- Replace every bracketed placeholder. If something is genuinely unknown, write **TBD** and list it under **Open Questions**.
- Never invent market sizes, user numbers, competitor claims, prices, benchmarks or performance figures. Label assumptions and estimates as such, and point to the vendor's current pricing page.
- Accounts, databases, payments, analytics, AI, multi-platform support and hosted deployment are **conditional requirements, not defaults to add because a template mentions them**. Omit them or mark them "Not applicable" with a reason.
- Code, schemas and folder trees in templates are illustrative. Never copy an example from a different stack into the final design.
- Finish with a **self-verification table** (Yes/No per required section). It validates the *document*; it is not evidence that the product was built or tested.
- Keep the enterprise add-ons (OKRs, risk matrix, growth metrics) in a collapsed "post-launch" block so the MVP template stays proportional.

### 5.3 PRD feature block

```markdown
#### Feature 1: <Name>
- **Description:** … - **User value:** … - **Business value:** …
- **Acceptance criteria:**
  - [ ] "Add 'Dune' with Enter: one entry appears and the input clears"
  - [ ] "Reload: 'Dune' remains"
  - [ ] "Submit only spaces: nothing is added; a title is requested"
  - [ ] "Tab through: inputs and buttons show visible focus and readable labels"
- **Dependencies:** … - **Effort:** <S/M/L>

## Out of Scope (Not in MVP)
- <Feature>: <why excluded> (this doubles as the v2 roadmap)

### AI / Automation Requirements (delete if no AI)
Surface · Provider strategy · Output contract · Action permissions (read / write / destructive /
external network / credential-bearing / production) · Data retention · Cost ceiling · Fallback ·
Eval set (direct, indirect-injection, negative, auth-required, failure-case, tool trajectory)
```

### 5.4 Handoff Context block (end of every stage document)

```markdown
## Handoff Context
- Stage: <research | prd | techdesign | config>
- App name: <name>
- Target platform: <platform>
- Budget / Timeline: <…>
- AI in product scope: <yes / no / undecided>
- Chosen stack: <components and deployment target; note absent components>
- Constraints: <product, technical, cost, privacy>
- Decisions: <agreed> | Recommended, not yet agreed: <…>
- Open questions: <… or none>
- Research status: <Researched with sources | Partial | Not researched>
- Source files: research-<app>.md → PRD-<app>-MVP.md → TechDesign-<app>-MVP.md
```

The next stage reads this block first and must not re-ask anything it already answers. An optional JSON twin (`schemaVersion`, `documentType`, `mustHave`, `notInMvp`, `commands`) lets tools parse it. Leave unknown commands empty rather than inventing them; commands in a plan are planning data, not evidence that they ran.

### 5.5 Builder exit review (prototype from a browser builder → owned repository)

- [ ] The source is exported and owned; local install, dev, test, typecheck and build all work.
- [ ] No secrets are committed, and the secrets live in the owner's accounts.
- [ ] Auth, row-level security, storage rules and public routes are reviewed (tested while logged out and as a second user).
- [ ] The database export and migration path is clear; deployment owner, preview protection, domain and rollback are defined.
- [ ] The vendor's data-retention terms are checked, and an exit plan is written.

Audit prompt: "Return blockers first, with file and evidence. Do not rewrite the app during the audit."

---

## 6. Pitfalls

| Pitfall | Correction |
|---|---|
| A PRP that is a link dump | Give every context entry a `why:`; paste critical snippets and quirks into the packet. |
| A confidence score used as a go/no-go gate | Replace it with a named residual-uncertainty list and executable gates. |
| Gates that need a human to interpret them | Every gate is a command with an expected result. |
| Mocking or weakening tests to reach green | Find the root cause, fix the code, and re-run. Record pre-existing failures separately. |
| Prompting for "production-ready" in the abstract | This tends to cause over-engineering. State the concrete requirements and the gates instead. |
| Preserving backward compatibility nobody asked for | Ask whether compatibility is required; agents tend to keep dead paths alive. |
| Shouted emphasis ("CRITICAL", "ULTRATHINK") as magic words | Write calm, specific instructions. Emphasis over-triggers on modern models. |
| A planning template applied to a one-line fix | Use Quick mode, or skip the packet entirely (§2). |
| Agent-written green reports with inflated numbers | Report only observed command output; numbers must match the raw test output. |
| Research request passed off as research findings | Check the research-status line. Ask for the actual findings, or label the hypotheses as unverified. |

## 7. Checklist

- [ ] The planning mode (Quick / Guided / Deep) is chosen and justified.
- [ ] The INITIAL brief names examples, docs and project gotchas.
- [ ] The PRP has a goal, why, success criteria, context entries with `why:`, desired tree, gotchas, ordered tasks and L1–L4 gates.
- [ ] Execution ran on a clean tree, one task at a time, with typechecks along the way.
- [ ] Every success criterion was ticked with observed evidence; deviations and unchecked items are reported.
- [ ] Multi-session state lives in files (Handoff Context, `MEMORY.md`, `HANDOFF.md`), not in chat.

<!-- devskill:eof path=workflows/context-engineering-prp.md read-check=f45269 -->
