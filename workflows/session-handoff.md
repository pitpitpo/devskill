# 🔁 Session Continuity & Handoff (`workflows/session-handoff.md`)

> **Classification**: Agent Memory, Session Handoff, Context Reset, Commit-as-Memory
> **Target Audience**: Agents working across sessions, context compactions or handoffs between agents and humans
> **Sources**: Adapted from [coleam00/context-engineering-intro](https://github.com/coleam00/context-engineering-intro) (MIT, © Cole Medin: the HANDOFF.md template and enriched commits) and [KhazP/vibe-coding-prompt-template](https://github.com/KhazP/vibe-coding-prompt-template) (MIT, © Alp Yalay: MEMORY.md and the compact report format).
> **Core Objective**: A fresh agent can continue without asking clarifying questions, without repeating dead ends, and without reversing decisions it never saw.

---

## 1. Metadata

| Attribute | Specification |
|---|---|
| **Applicability Scope** | Ending a session, approaching context limits, switching from research to implementation, handing work to another agent, a long-running feature |
| **Related** | [`context-engineering-prp.md`](context-engineering-prp.md), [`../agents/compound-engineering-knowledge.md`](../agents/compound-engineering-knowledge.md) (durable lessons), [`git-branching-pr.md`](git-branching-pr.md), [`../AGENT_PROTOCOLS.md`](../AGENT_PROTOCOLS.md) §10 |

---

## 2. Golden Rule

> **State lives in files, not in chat.** There are two complementary artifacts:
> - **`MEMORY.md`** is the *rolling* project state: current task, decisions, known issues.
> - **`HANDOFF.md`** is a *point-in-time* transfer for the next session.
>
> Neither may claim a check that was not actually run.

| Artifact | Lifetime | Content | Update rule |
|---|---|---|---|
| `AGENTS.md` | Stable | Rules, gotchas, authorization boundaries | Change only when a rule changes |
| `MEMORY.md` | Rolling | Current state, dated decisions with *why*, known issues and guard rules, milestones | **Replace stale progress**; don't append an endless log |
| `HANDOFF.md` | One transfer | Goal, done, next, decisions, dead ends, files, current gate state, first action | Overwrite on each handoff; under ~100 lines |
| Commit messages | Permanent | *Why* plus a `Context:` section for AI-context changes | Every commit |
| Solution records | Permanent | Root cause and verified fix for recurring problems | Per [`compound-engineering-knowledge.md`](../agents/compound-engineering-knowledge.md) |

A tool's private automatic memory supplements the shared repository files; it does not replace them. Other people and other tools cannot see it.

---

## 3. When to Write a Handoff

- Before ending a session with work still open.
- **Proactively** before the context limit, not after quality has already degraded.
- At a phase switch, such as from research to implementation (§5 of [`context-engineering-prp.md`](context-engineering-prp.md)).
- Instead of a generic compaction for critical work: a written handoff loses less than a summary does.
- Before delegating to a subagent or another provider. The subagent gets a single prompt; it has no conversation history.

---

## 4. Templates

### 4.1 `HANDOFF.md`

Gather the facts first:

```bash
git status --short
git diff --stat HEAD
git log --oneline -5
git branch --show-current
```

Then write the file:

```markdown
# Handoff: <brief task description>

**Date:** <YYYY-MM-DD>  **Branch:** <branch>  **Last commit:** <hash + subject, or "uncommitted changes">

## Goal
<1–2 sentences. Quote the original user request or link the plan.>

## Completed
- [x] <task — what was done>
  - <non-obvious sub-detail>

## In Progress / Next Steps
- [ ] <next task, with file paths and the specific area to focus on>
- [ ] <blocked item — the blocker and who can unblock it>

## Key Decisions
- **<Decision>**: <what was chosen> — <why; alternatives rejected>

## Dead Ends (Don't Repeat These)
- <approach tried> — <why it failed / evidence>
- <investigation that proved irrelevant> — <what was found instead>

## Files Changed
- `path/to/file.ts` — <what and why, one line>
- `path/to/new.ts` — NEW: <purpose>
- `path/to/old.ts` — DELETED: <why>

## Current State (observed, with commands)
- **Tests:** <passing / failing — which, and why> (`<command>`, exit <n>)
- **Types:** <clean / N errors>   **Lint:** <clean / N warnings>   **Build:** <ok / broken>
- **Manual verification:** <what was exercised, result>
- **Not checked:** <what was not run, and why>

## Context for Next Session
<2–4 sentences: the single most important thing to know, the biggest risk, what to do first.>

**Recommended first action:** <exact command or step>
```

Writing rules:
- **No full file contents and no transcripts.** Point to paths and line ranges instead.
- **Be specific.** "Fix the bug" is useless. Write: "Fix SSE reconnection in `useSSE.ts` by adding exponential backoff in the `onclose` handler."
- **Never skip Dead Ends or Key Decisions.** Without them the next agent retries failed approaches or reverses deliberate choices.
- **No secrets, tokens or customer data.**
- **Do not infer that checks passed.** Do not commit uncommitted work just to make the handoff look tidy.

### 4.2 `MEMORY.md`

```markdown
# Memory

Update after major decisions, completed phases, or bugs future agents must know about. Keep it short.
Replace stale progress. This shared file is separate from any tool's private memory.

## Current State
- Current task: <task>
- Current phase: <phase>
- Next step: <step>
- Blocked by: <none | blocker>

## Decisions
- <YYYY-MM-DD> <decision> — <why>  (e.g. "All scraping runs in the service worker, not the popup: popups die when they lose focus.")

## AI / Tooling Decisions
- <YYYY-MM-DD> <provider, model family, MCP/tool permission, eval, retention decision>

## Known Issues
- <issue> — <workaround / guard rule>  (e.g. "Keep the copy-prompt fallback working before touching aiPaster.js.")

## Completed
- [x] <milestone, date, evidence pointer>
```

### 4.3 Commit message with a `Context:` section

Git history is long-term memory. If a change to the AI context assets (rules, commands, skills, `AGENTS.md`, docs) never reaches a commit, the evolution of the AI layer becomes invisible.

```text
feat(orchestrator): add retry logic for session recovery

Added exponential backoff when the SDK subprocess crashes mid-session.
Previously a single crash failed the whole workflow.

Context:
- Updated .claude/rules/orchestrator.md with retry conventions
- Added .claude/commands/debug-session.md for session-state inspection
- Surfaced issue: module mocks in retry tests need an isolated test batch

Fixes #482
```

Never stage `.env` files, large binaries, personal settings (for example `.claude/settings.local.json`) or unrelated files.

### 4.4 Compact status report (routine tasks)

Use this for routine work. Use the full report in [`../AGENT_PROTOCOLS.md`](../AGENT_PROTOCOLS.md) §10 for large deliveries.

```text
Changed:       <files/behaviors>
Checked:       <command → observed result; journey exercised → observed result>
Not checked:   <what and why>
Next decision: <the one thing the user must decide, or none>
Recovery:      <commit/branch/backup to return to, or "none recorded">
```

### 4.5 Continuation prompt (for the user to start the next session)

> Continue this project. Read AGENTS.md, MEMORY.md and HANDOFF.md, then summarize the current behavior and pending checks before editing. My next change is: <describe it>. Preserve the agreed scope, and report only the checks you actually perform.

---

## 5. Context Reset Strategy

| Signal | Action |
|---|---|
| Re-reading the same files, forgetting earlier decisions, contradicting step N−10 | Write `HANDOFF.md`, then start a fresh session from it |
| A large side investigation needed | Delegate it to a subagent; only its conclusion returns |
| Research finished, implementation next | Write the plan file, then execute it in a fresh session ([`context-engineering-prp.md`](context-engineering-prp.md) §4.3) |
| A recurring problem was solved | Write a solution record, not just a memory line |

---

## 6. Pitfalls

| Pitfall | Correction |
|---|---|
| `MEMORY.md` grows into an endless diary | Replace stale state; move durable lessons to solution records |
| A handoff says "tests pass" without a command or exit code | Record the command and the observed result, or write "Not checked" |
| Progress written into `AGENTS.md` | `AGENTS.md` holds stable rules only; progress goes in `MEMORY.md` |
| Relying on private tool memory for team handoff | Put shared state in the repository |
| A handoff that pastes transcripts or file bodies | Use paths, line ranges and one-line summaries |
| Waiting until context has already degraded | Hand off proactively at phase boundaries |

## 7. Checklist

- [ ] Goal quoted or linked; Completed and Next are specific, with paths.
- [ ] Key Decisions (with why) and Dead Ends recorded.
- [ ] Current State lists commands and observed results, plus Not checked.
- [ ] Exact first action stated.
- [ ] No secrets, transcripts or file bodies.
- [ ] `MEMORY.md` updated by replacement; commit carries a `Context:` section if AI assets changed.

<!-- devskill:eof path=workflows/session-handoff.md read-check=ebc06d -->
