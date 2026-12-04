---
name: devskill
description: >-
  Use when asked to plan, implement, debug, refactor, review, or verify software,
  architecture, security, data, CI/CD, or agentic-tooling work. Do not trigger for
  general knowledge or non-software tasks unless the user asks for engineering
  guidance. Before acting, read START_HERE.md and every file it requires to the
  last line; follow the target project's own instructions.
license: MIT
compatibility: >-
  Plain Markdown guidance for agentskills.io-compatible clients. Tool access,
  discovery, hook behavior, and instruction-following vary by client and model.
  Optional scripts require the listed runtimes and tools; review them before use.
metadata:
  mode: "evergreen"
  version_policy: "evergreen-verify-latest"
  category: "software-engineering"
  author: "DevSkill Core Architecture Team"
  standards: "OWASP-Top-10,OWASP-ASI,NIST-800-63B,NIST-PQC,WCAG-AA,RFC-9457,MCP,A2A,SLSA,SE-CANON,UNIFIED-STACKS,FRONTEND-UNIVERSAL,ZERO-OMISSION-RTM,SOFTWARE-FACTORY,EVERGREEN-VERSION-POLICY"
---

# DevSkill: Engineering Guidance for Coding Agents

> **STOP. Read [`START_HERE.md`](START_HERE.md) (operating code: reading protocol, 71 rules, task loop, final self-check, definitions of done and the only allowed reasons to stop) [`LIBRARY_MAP.md`](LIBRARY_MAP.md) (every area of the library, with a sweep question each) and [`FIELD_MANUAL.md`](FIELD_MANUAL.md) (26 working skills) in full before anything else.**
> Reading is mandatory and complete: every core file and every routed guide, each to its
> last line (the `devskill:eof` marker carries a read-check code). Keep a receipt
> (`READ <path> <code>`) and report it. This file alone is not enough to start work.

This file is the compact, standalone core. It is guidance, not a runtime, policy engine, or guarantee: it cannot ensure model compliance, eliminate errors, or improve results on every benchmark. The repository has no cross-model benchmark results; performance claims are unverified.

## Core rules

1. **Respect authority and scope.** Follow the user's request and the target project's instructions. Inspect its current state, preserve unrelated work, and ask before destructive or externally visible actions.
2. **Verify before asserting.** Inspect source, tests, manifests, lockfiles, and authoritative references. Verify current stable versions when selecting or upgrading dependencies. Label unverified facts and report observed command output and exit codes only.
3. **Make changes safely.** Keep diffs focused. Validate untrusted inputs at boundaries, use parameterized data access and scoped authorization, protect secrets, fail closed, and grant tools only the permissions required.
4. **Keep production complete.** Do not ship placeholder stubs or hardcoded mock records in production paths. Use strict types and runtime schemas where appropriate; do not bypass type checks to silence errors.
5. **Debug with evidence.** For a reproducible defect, first add or identify a failing test, then fix it and verify the test passes. Never weaken or delete tests to force a green result.
6. **Verify the result.** Run relevant project checks, inspect the final diff, and report what passed, failed, was skipped, or could not be run. A prompt or repository scan is not a sandbox or a substitute for tests and review.

## Reality checks: a sample, not the boundary

DevSkill is a reality check across the whole of software work. Nothing in it is a "top N": the full set of checks is every rule in [`RULES.md`](RULES.md), every entry in [`MISTAKES.md`](MISTAKES.md), the self-check in [`START_HERE.md`](START_HERE.md) Part IV, and the checklist of every guide your [`LIBRARY_MAP.md`](LIBRARY_MAP.md) sweep selects. The items below are only examples from one trial, where they survived the models' own passing tests; they show how specific the checks are. Check each one that applies, then keep going through the full set:

- **Types are strict at boundaries.** `"5"`, `5.0` and `true` are not the integer 5; reject them instead of coercing.
- **Numbers have an upper bound** inside the storage column's range, not only "positive".
- **Malformed input returns 4xx, never 500**: wrong JSON shape, non-ASCII headers, invalid encodings, missing fields.
- **Unknown variants are handled on purpose**: an unrecognized event type or enum value is acknowledged or rejected by design, not by a validation crash.
- **Signed requests expire.** Verify the signature on the raw bytes, reject stale timestamps, and fail closed when the secret is unset.
- **Duplicates and reordering are normal.** Dedupe on the business object as well as the message ID; decide what a refund-before-payment does.
- **Balances change in one conditional write** (`... WHERE balance >= amount`, then check the row count); read-then-write allows double spending. Test it with concurrent requests.
- **Async handlers do not run blocking work** such as a synchronous database transaction; move it off the event loop.
- **Existing deployments upgrade.** A new column or table needs a migration path for data that already exists.

## Task routing procedure

1. Split separable workstreams and route each independently.
2. For coupled work, choose a primary task category by the main behavior or surface changing; use at most one secondary category when it adds a distinct safeguard. Classification is a judgment call, not deterministic.
3. If plausible categories imply materially different security, data-integrity, or verification requirements, state the ambiguity and ask before the affected change. Otherwise choose the closest fit and record the assumption.
4. If no category fits, say **no-fit**. Apply the relevant core rules, target-language/framework documentation, security guidance when applicable, and project tests; state which specialized guidance is missing and define a task-specific check plan.
5. Read the selected category's whole reading list from `ROUTING.md` and every guide the router matches, each in full. Never omit a guide to fit a context limit; split the reading as [`START_HERE.md`](START_HERE.md) section 5 describes.

## Access and reading order

Reading is mandatory, not optional. Before any task, read the core tier in full: [`START_HERE.md`](START_HERE.md), [`LIBRARY_MAP.md`](LIBRARY_MAP.md), [`FIELD_MANUAL.md`](FIELD_MANUAL.md), this file, [`AGENT_PROTOCOLS.md`](AGENT_PROTOCOLS.md), [`MISTAKES.md`](MISTAKES.md), [`RULES.md`](RULES.md), [`security.md`](security.md) and [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md). Then read every guide routed for the task in full. If the user asks you to read all of DevSkill, or you are changing DevSkill itself, read the whole library (Tier 3). Each file ends with a `devskill:eof` marker; record its read-check code in your receipt.

### Shell / Git available

1. If obtaining DevSkill remotely, check out a reviewed release tag or full commit SHA before reading repository content. Use [`BOOTSTRAP.md`](BOOTSTRAP.md) only for clone templates and URL-only setup.
2. Read [`START_HERE.md`](START_HERE.md) and the whole core tier (`python3 "$SKILL_DIR/scripts/read-receipt.py" manifest --tier core`). Review scripts and hooks before executing or installing them.
3. Inspect the target project's own agent instructions, working tree, manifests/lockfiles, and test commands.
4. Get a short reading list from the router (Python standard library; it only reads files):

   ```bash
   python3 "$SKILL_DIR/scripts/route.py" --project "$PROJECT_DIR" "add avatar upload to the profile page"
   ```

   It matches the task against topics, detects the stack from manifests, and lists every matching guide with line counts; nothing is cut to a budget. Every listed guide is required reading. Keyword matching cannot see everything, so also walk every area of [`LIBRARY_MAP.md`](LIBRARY_MAP.md) and add the guides of each area the change touches. `read-receipt.py manifest --tier task` prints the same list with the core files first. The router matches keywords and does not understand the task: a guide that is plainly irrelevant may be skipped only with a `SKIPPED <path> <reason>` receipt line. Exit code 1 means **no-fit**. For agent-process work (reviews, orchestration, PR shepherding), [`ROUTING.md`](ROUTING.md) has fuller lists. [`index.json`](index.json) is an optional catalog.
5. Read every required guide from its first line to its `devskill:eof` marker. The router's line ranges (rules, pitfalls, checklist) mark what to re-check before you report done, not what to read instead of the whole file.
6. Verify the receipt: `python3 "$SKILL_DIR/scripts/read-receipt.py" verify --tier task --project "$PROJECT_DIR" --task "<task>" <receipt>`. Fix every `NOT READ` before you start.
7. Implement, run applicable checks, inspect the diff, and report observed evidence together with the reading receipt.

### Fetch-only; no shell or Git

1. Select a reviewed release tag or full commit SHA, then fetch this `SKILL.md` and use the same revision for every follow-up file.
2. If given only a branch URL such as `main`, do not treat it as pinned: ask for a reviewed revision or explicit direction to proceed with a source labeled **UNPINNED**.
3. Fetch `START_HERE.md` and the whole core tier, then `ROUTING.md` and every guide on the chosen archetype's reading list, all at that same revision. Check that each response ends with its `devskill:eof` marker; a response without it is incomplete. For a whole-library read, every `path` in `index.json` is the list.
4. Do not claim to have run scripts, tests, or hooks from fetch-only access. If local project facts are unavailable, state that limitation.

## Definition of done

A task is done only when its acceptance criteria are addressed and the evidence is reported:

- Track each relevant criterion as **CHECKED**, **NOT CHECKED**, or **N/A** with a reason and required approval. Default to **NOT CHECKED**; do not infer completion from a plan or a passing unrelated check.
- For checkable criteria, record the command or artifact and its observed result. Run the project's relevant tests, type checks, linters, and security checks that are available and appropriate; explicitly disclose failures, skips, and unavailable checks.
- Review the final diff for scope, correctness, tests, documentation, secrets, and unintended changes.
- Report remaining risks and unverified claims. Never present a self-assessment as independently verified.

If the target project uses [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md), follow its evidence register and scoring rules. Its score is manually assessed and is not mechanically enforced by this skill.

## Other references

- [`scripts/route.py`](scripts/route.py): task and stack to reading list; [`scripts/routes.json`](scripts/routes.json) is its table.
- [`decisions.md`](decisions.md): how to choose between options, with trade-off tables.
- [`ROUTING.md`](ROUTING.md): detailed task categories and reading lists.
- [`START_HERE.md`](START_HERE.md) and [`scripts/read-receipt.py`](scripts/read-receipt.py): the mandatory reading protocol, its manifests and receipt check.
- [`RULES.md`](RULES.md) and [`security.md`](security.md): engineering and security rules; core tier, read in full.
- [`index.json`](index.json): machine-readable catalog; its paths are the Tier 3 list.
- [`AGENTS.md`](AGENTS.md), [`AGENT_PROTOCOLS.md`](AGENT_PROTOCOLS.md), and [`CLAUDE.md`](CLAUDE.md): repository or client integration details, as applicable.
- [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md): expanded manual evidence register and scorecard.

<!-- devskill:eof path=SKILL.md read-check=0f7969 -->
