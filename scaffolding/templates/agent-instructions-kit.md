# 🧰 Agent-Ready Repository Kit (`scaffolding/templates/agent-instructions-kit.md`)

> **Classification**: Target-Project Agent Instructions, Cross-Tool Adapters, Permission Policy, Review Checklist
> **Target Audience**: Engineers and agents preparing a project for AI coding agents (Claude Code, Codex, Gemini CLI, Cursor, Copilot, OpenCode and others)
> **Sources**: Adapted from [KhazP/vibe-coding-prompt-template](https://github.com/KhazP/vibe-coding-prompt-template) (MIT, © Alp Yalay: AGENTS.md, MEMORY.md, the adapter pattern, the review checklist and the testing matrix), [coleam00/context-engineering-intro](https://github.com/coleam00/context-engineering-intro) (MIT, © Cole Medin: tiered context, subagent rules, the egress firewall) and [botingw/rulebook-ai](https://github.com/botingw/rulebook-ai) and [feiskyer/claude-code-settings](https://github.com/feiskyer/claude-code-settings) (MIT: multi-assistant sync and settings patterns; see [`../../agents/agent-config-portability.md`](../../agents/agent-config-portability.md)).
> **Core Objective**: Give a project one lean, authoritative set of agent instructions. Every assistant loads the same rules; nothing is duplicated, and safety prohibitions are never skipped.

These templates are for the **target project**. DevSkill's own `AGENTS.md`/`CLAUDE.md` describe the skill repository itself.

---

## 1. File Layout

```
AGENTS.md                         # canonical rules (Codex, OpenCode, Gemini CLI*, Cursor, Copilot read it natively or via adapter)
MEMORY.md                         # rolling progress — see workflows/session-handoff.md
CLAUDE.md                         # thin adapter: "@AGENTS.md" + Claude-only notes
GEMINI.md                         # optional thin adapter if the client does not load AGENTS.md
.cursor/rules/00-project.mdc      # optional adapter (alwaysApply: true) → points to AGENTS.md
.github/copilot-instructions.md   # optional adapter → points to AGENTS.md
.github/instructions/*.instructions.md   # path-scoped rules (applyTo: globs)
.claude/rules/*.md                # path-scoped rules (paths: globs)
agent_docs/                       # tier-3 references, loaded on demand
  project_brief.md  tech_stack.md  testing.md
REVIEW-CHECKLIST.md
```

\* Client support for `AGENTS.md` changes over time. Verify it in the client's current docs, and record which client and version you tested in `MEMORY.md`. A spec or a README claim is not evidence of client support.

**Adapter rule**: generate adapters only for the tools the team actually uses. Each adapter *points to* `AGENTS.md` and holds only tool-specific notes. Never copy the PRD, commands or rules into several adapters, because copies drift.

---

## 2. `AGENTS.md` Template

```markdown
# AGENTS.md — <App Name>

> Write only what an agent could NOT work out by reading the repo. Skip the directory tree,
> the dependency list, and generic advice ("write clean code"). Every line loads into every
> session. If you are describing the code, delete it. If you are describing something that
> once cost someone an afternoon, keep it.

## Project
- **What this is:** <one sentence>
- **Who it is for:** <users>

## Commands
Only non-guessable ones: non-standard scripts, required flags, env setup. Delete if `npm run dev` is all there is.
- `<command>` — <why it isn't obvious>

## Read first — when relevant
- Product scope / acceptance criteria: `<PRD path>`
- Architecture / integration choices: `<Tech Design path>`
- Stack setup: `agent_docs/tech_stack.md` · Checks: `agent_docs/testing.md`
Read only what the task needs. Current progress lives in `MEMORY.md`.

## Gotchas
The highest-value section. Things that look safe and aren't; conventions that differ from the
framework default (so surrounding code would teach the wrong pattern); failures that took real time.
- <e.g. "All types live in one `types.ts` — do not co-locate them.">
- <e.g. "The pre-commit hook reverts the working tree on failure.">
- <e.g. "Module mocks are process-global in this test runner; use spies for internal modules.">

## Protected areas & authorization
Keep secrets, credentials, private logs and production data out of commits and unapproved transmissions.
Preserve unrelated working-tree changes.

Within the requested scope, continue through local implementation, affected checks and fixes without
repeated approval. Changing auth, billing, infrastructure or migration *source* is distinct from
*applying* it to a live system. Before an external send, deployment, charge, production migration,
destructive data operation or access change, confirm the action AND target are covered by the user's
authorization. A multi-file edit alone is not an approval boundary.

Project exceptions: <which fixtures are disposable; which commands can reach production>.
Do not assume tests are isolated until their configuration proves it.

## AI features (delete unless the product uses AI)
- **Model can see:** <public / user-owned / private> · **Never send:** <secrets, tokens, prod exports>
- **AI can do:** <read / draft / write / destructive / external network> · **Needs approval:** <send, delete, deploy, charge>
- **How to verify:** <eval command> · **Fallback:** <what users see when AI fails>

## Done means
Complete the requested behavior, run checks appropriate to the changed area, fix failures caused by
the change, and exercise the user journey for runtime work when the environment allows. Report
**Changed / Checked (actual evidence) / Not checked / Next decision / Recovery**. If blocked, name
the blocker instead of presenting unchecked work as finished.

---
When this file gets long, split it: task procedures → skills (`.agents/skills/<name>/SKILL.md` or the
client's equivalent), directory conventions → `<subdir>/AGENTS.md` or path-scoped rules. Keep universal
constraints and safety prohibitions HERE — never move a "never do X" rule where it might not load.
```

---

## 3. Thin Adapters

### 3.1 `CLAUDE.md`

```markdown
@AGENTS.md

# CLAUDE.md — <App Name>
The import above loads the shared instructions. Keep Claude-specific guidance here.

## Operating notes
- Keep planning proportional to the change. A request for one planning stage ends with its handoff.
- Use the exact verification commands in `agent_docs/testing.md`; don't invent package scripts.
- One session is the default; use focused subagents only when the task justifies them.
- Use existing authorization for routine local edits and checks; ask when a new external send,
  paid service, production change or destructive action is outside it. Keep secrets out of output.

## Shared progress
`MEMORY.md` is the portable handoff. Update it at milestones by replacing stale progress.
Claude's private memory is separate and does not replace it.
```

The `@AGENTS.md` import is what actually loads the file. When a project `CLAUDE.md` exists, a sentence like "read AGENTS.md" in prose does not guarantee the file gets loaded.

### 3.2 Cursor, Copilot and others

```markdown
---
description: Project rules
alwaysApply: true
---
Follow AGENTS.md at the repository root; it is the single source of truth. Cursor-specific: <notes>.
```

```markdown
<!-- .github/instructions/backend.instructions.md -->
---
applyTo: "server/**/*.ts"
---
Backend conventions: <only what differs from AGENTS.md>.
```

Review bots: treat their findings as advisory until a human or the lead agent verifies them with tests and the source docs.

### 3.3 Path-scoped rule (tier 2)

```markdown
---
paths:
  - "**/*.test.ts"
  - "**/*.spec.ts"
---
# Testing Conventions
## CRITICAL: <framework footgun>
<rule> — CORRECT: `<snippet>` · WRONG: `<snippet>`
## Anti-patterns
- <…>
```

---

## 4. `agent_docs/testing.md`: What to Test

```markdown
## Required before completion
- [ ] Relevant tests pass · [ ] Typecheck/build passes
- [ ] User-visible changes checked in a browser/device when applicable
- [ ] No tests skipped or weakened without human approval
- [ ] Evidence reported in the final response

## Minimum check by change type
| Change type | Minimum check |
|---|---|
| Pure logic | Unit test |
| API / data flow | Integration test |
| UI behavior | Browser/device check |
| Auth, billing, migrations, deployment | Human review + focused test |
| AI / tool behavior | Prompt/tool eval + data-boundary check |

## AI checks (if applicable)
Direct prompt → <expected> · Indirect/injected prompt → <safe behavior> · Auth-required → <permission behavior>
Failure (timeout/quota/malformed) → <fallback> · Tool/action → <expected and blocked calls> · Data → <must not appear in output/logs>
```

`agent_docs/tech_stack.md` should start with a `Last verified: YYYY-MM` line. It holds a stack table (area, choice, why) and the exact setup, dev, test, typecheck, lint, build and browser-check commands.

---

## 5. `REVIEW-CHECKLIST.md`

```markdown
# Review Checklist — do not mark work complete until the relevant checks pass

## Basic
- [ ] Diff is focused on the requested task; no unrelated rewrites
- [ ] No secrets, tokens, private logs or production exports exposed
- [ ] Protected actions (if any) were covered by authorization per AGENTS.md
- [ ] Tests/typecheck/build passed, or failures are explained
- [ ] UI changes checked in a browser/device when applicable

## Security
- [ ] Dependencies audited; no unaddressed high-severity findings
- [ ] Input validated at the boundary (forms, payloads, URL params)
- [ ] Protected routes tested logged-out AND as a second user/tenant
- [ ] Abuse protection (rate limits) considered for public endpoints

## AI (only if AI, MCP, tools, RAG or builders are involved)
- [ ] Model-visible data documented; retrieved docs/web/issues/tool output treated as untrusted
- [ ] Direct, indirect, auth-required, failure and tool-trajectory checks passed
- [ ] Logs/traces free of secrets and customer data; provider retention settings checked

## Final evidence
Files changed · commands run · test/build/browser results · eval results · remaining risks
```

---

## 6. Subagents and Permissions

### 6.1 Minimal role subagents

The pattern is one specialty per agent, the minimum tools, and explicit non-goals. **The description is the routing contract**: it says when to call the agent *and what to give it*. A subagent receives one prompt, with no conversation history.

```markdown
---
name: code-reviewer
description: Reviews a finished diff for correctness, scope and security. Call after implementation; pass the changed files, the requirement, and the commands already run.
tools: Read, Grep, Glob, Bash
---
Read the actual diff and trace changed behavior into callers and tests. Report findings with
file:line, trigger, impact and suggested fix. Distinguish demonstrated defects from missing evidence.
If there are no findings, say so and list verification gaps. Do not edit code unless asked.
```

```markdown
---
name: researcher
description: Read-only research on APIs, docs or the codebase. Pass the exact question and versions.
tools: Read, Grep, Glob, WebSearch, WebFetch
---
Return concise findings with source paths/URLs, risks, and unanswered questions. Do not edit files.
```

```markdown
---
name: test-runner
description: Runs only the documented verification commands and reports observed results.
tools: Read, Bash
---
Run the commands in agent_docs/testing.md. Report command, exit code, and failing test names verbatim.
Never modify tests or source.
```

Tool names vary by client. Map them to your client's names, and give reviewers no write tools.

### 6.2 Tool-agnostic permission policy

```json
{
  "defaultPolicy": "ask-first",
  "protectedPaths": [".env*", ".git/**", "infrastructure/**", ".github/workflows/**", "migrations/**"],
  "toolClasses": {
    "readOnly": "allowed with authorized data",
    "write": "requires scoped task intent",
    "destructive": "requires explicit human approval",
    "externalNetwork": "requires allowlist + logging",
    "credentialBearing": "server-side authorization; secrets never shown to the model",
    "production": "explicit human approval + audit note"
  },
  "mcpServers": { "trustedOnly": true, "pinnedVersions": true, "remoteTransport": "streamable-http", "requireAuthReview": true }
}
```

When you translate this into a client's settings, use specific allow patterns such as `Bash(npm run test:*)`, never `Bash(*)`. Never allow arbitrary interpreters (`python:*`), `rm -rf`, or `WebFetch` for every domain. Keep personal settings files (for example `settings.local.json`) out of git. Merge example configs into the user's settings instead of copying them over the top.

### 6.3 Hooks: a safety net, not a sandbox

Useful deterministic hooks:
- **Before edits**: block writes to `.env*` (allow `.env.example`), `.git/` internals and lockfiles, with a reason such as "use the package manager". In Claude Code a hook blocks by exiting with code 2 and printing the reason on stderr. Check your client's current hook protocol.
- **Before shell commands**: block obviously catastrophic commands (`rm -rf /`, `git clean -f`, `DROP DATABASE`).
- **After edits**: run the project's local formatter. Pass the filename as its own argv entry (`execFile`), never through shell interpolation.
- **On stop**: print `git status --porcelain` so changes get reviewed.

Regex blocklists are trivially bypassed (`rm -r -f`, `find -delete`, `python -c`, variables). Present them as a net against accidents. Real isolation comes from a sandbox ([`../../agents/agent-sandboxing-secret-redaction.md`](../../agents/agent-sandboxing-secret-redaction.md)).

### 6.4 Devcontainer with default-deny egress (for unattended runs)

This follows Anthropic's reference devcontainer:
1. Flush the rules, then allow DNS, SSH and loopback.
2. Build an allowlist ipset from the published GitHub `/meta` CIDRs (validated) plus the resolved addresses of the package registry and the model API.
3. Allow the host subnet and established connections; set the default policy to DROP for INPUT, FORWARD and OUTPUT.
4. **Self-test**: the script must *fail* to reach `example.com` and *succeed* in reaching `api.github.com`, otherwise it exits non-zero.
5. Run as non-root, with only `NET_ADMIN`/`NET_RAW` for the firewall script, which is the single passwordless sudo entry.

---

## 7. Pitfalls & Checklist

| Pitfall | Correction |
|---|---|
| `AGENTS.md` that describes the directory tree and dependencies | Delete it; keep only gotchas, non-obvious commands and authorization |
| The same rules copied into five adapter files | One canonical `AGENTS.md`; adapters point to it |
| A safety rule moved into a path-scoped file | Universal prohibitions stay in the always-loaded file |
| Progress tracked inside `AGENTS.md` | Track it in `MEMORY.md` |
| `Bash(*)`, `python:*` or `WebFetch(domain:*)` allowed | Use specific command patterns; ask for everything else |
| Hook blocklists treated as the security boundary | Use a sandbox plus default-deny egress |
| Stale defaults in templates (WCAG 2.1, "80% coverage", "microservices at 10K users") | Use current standards (WCAG 2.2 AA) and requirement-driven targets |

- [ ] One canonical `AGENTS.md` under ~150 lines; gotchas filled from real incidents.
- [ ] Adapters exist only for the tools in use, and each points to `AGENTS.md`.
- [ ] `MEMORY.md`, `REVIEW-CHECKLIST.md` and `agent_docs/testing.md` exist.
- [ ] Permissions are specific; personal settings are untracked; hooks are documented as a safety net.
- [ ] Client support for `AGENTS.md` and imports was verified and recorded, with client and version.

<!-- devskill:eof path=scaffolding/templates/agent-instructions-kit.md read-check=e9dac5 -->
