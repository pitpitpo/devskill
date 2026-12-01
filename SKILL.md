---
name: devskill
description: >-
  Use when asked to plan, implement, debug, refactor, review, or verify software,
  architecture, security, data, CI/CD, or agentic-tooling work. Do not trigger for
  general knowledge or non-software tasks unless the user asks for engineering
  guidance. Follow the target project's own instructions and apply only relevant
  references.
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

This file is the compact, standalone core. It is guidance, not a runtime, policy engine, or guarantee: it cannot ensure model compliance, eliminate errors, or improve results on every benchmark. The repository has no cross-model benchmark results; performance claims are unverified.

## Core rules

1. **Respect authority and scope.** Follow the user's request and the target project's instructions. Inspect its current state, preserve unrelated work, and ask before destructive or externally visible actions.
2. **Verify before asserting.** Inspect source, tests, manifests, lockfiles, and authoritative references. Verify current stable versions when selecting or upgrading dependencies. Label unverified facts and report observed command output and exit codes only.
3. **Make changes safely.** Keep diffs focused. Validate untrusted inputs at boundaries, use parameterized data access and scoped authorization, protect secrets, fail closed, and grant tools only the permissions required.
4. **Keep production complete.** Do not ship placeholder stubs or hardcoded mock records in production paths. Use strict types and runtime schemas where appropriate; do not bypass type checks to silence errors.
5. **Debug with evidence.** For a reproducible defect, first add or identify a failing test, then fix it and verify the test passes. Never weaken or delete tests to force a green result.
6. **Verify the result.** Run relevant project checks, inspect the final diff, and report what passed, failed, was skipped, or could not be run. A prompt or repository scan is not a sandbox or a substitute for tests and review.

## Checks agents most often miss

In a trial of this skill, these were the failures that survived the models' own passing tests. Before reporting done, check each one that applies and test it:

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
5. Use the selected category's reading list when `ROUTING.md` is available. Do not omit a safety-critical guide to satisfy a context limit; explain when more reading is necessary.

## Access and reading order

The core rules above are enough to begin an ordinary task. Other files are conditional references, not a mandatory preload chain.

### Shell / Git available

1. If obtaining DevSkill remotely, check out a reviewed release tag or full commit SHA before reading repository content. Use [`BOOTSTRAP.md`](BOOTSTRAP.md) only for clone templates and URL-only setup.
2. Read this `SKILL.md` as the core. Review scripts and hooks before executing or installing them.
3. Inspect the target project's own agent instructions, working tree, manifests/lockfiles, and test commands.
4. Get a short reading list from the router (Python standard library; it only reads files):

   ```bash
   python3 "$SKILL_DIR/scripts/route.py" --project "$PROJECT_DIR" "add avatar upload to the profile page"
   ```

   It matches the task against topics, detects the stack from manifests, and prints at most six guides with line counts. It matches keywords and does not understand the task: drop guides that are plainly irrelevant. Exit code 1 means **no-fit**. For agent-process work (reviews, orchestration, PR shepherding), [`ROUTING.md`](ROUTING.md) has fuller lists. [`index.json`](index.json) is an optional catalog.
5. In a long guide, read "Golden Rules", "Common Pitfalls" and "Verification Checklist" first, then only the sections the task needs. Read those guides plus relevant sections of [`RULES.md`](RULES.md) and [`security.md`](security.md) when the task involves security, identity, data, or agentic tooling.
6. Implement, run applicable checks, inspect the diff, and report observed evidence.

### Fetch-only; no shell or Git

1. Select a reviewed release tag or full commit SHA, then fetch this `SKILL.md` and use the same revision for every follow-up file.
2. If given only a branch URL such as `main`, do not treat it as pinned: ask for a reviewed revision or explicit direction to proceed with a source labeled **UNPINNED**.
3. Consult `ROUTING.md` for the task-specific guide list if needed. `index.json` is optional. Then fetch only relevant `RULES.md`/`security.md` sections and the selected guides, all at that same revision.
4. Do not claim to have run scripts, tests, or hooks from fetch-only access. If local project facts are unavailable, state that limitation.

## Definition of done

A task is done only when its acceptance criteria are addressed and the evidence is reported:

- Track each relevant criterion as **CHECKED**, **NOT CHECKED**, or **N/A** with a reason and required approval. Default to **NOT CHECKED**; do not infer completion from a plan or a passing unrelated check.
- For checkable criteria, record the command or artifact and its observed result. Run the project's relevant tests, type checks, linters, and security checks that are available and appropriate; explicitly disclose failures, skips, and unavailable checks.
- Review the final diff for scope, correctness, tests, documentation, secrets, and unintended changes.
- Report remaining risks and unverified claims. Never present a self-assessment as independently verified.

If the target project uses [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md), follow its evidence register and scoring rules. Its score is manually assessed and is not mechanically enforced by this skill.

## Optional references

- [`scripts/route.py`](scripts/route.py): task and stack to reading list; [`scripts/routes.json`](scripts/routes.json) is its table.
- [`decisions.md`](decisions.md): how to choose between options, with trade-off tables.
- [`ROUTING.md`](ROUTING.md): detailed task categories and reading lists.
- [`RULES.md`](RULES.md) and [`security.md`](security.md): deeper engineering and security guidance; load relevant parts only.
- [`index.json`](index.json): optional machine-readable catalog.
- [`AGENTS.md`](AGENTS.md), [`AGENT_PROTOCOLS.md`](AGENT_PROTOCOLS.md), and [`CLAUDE.md`](CLAUDE.md): repository or client integration details, as applicable.
- [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md): expanded manual evidence register and scorecard.
