# 🔌 Agent Configuration Portability: Rules, Memory, Modes, Gateways (`agents/agent-config-portability.md`)

> **Classification**: Cross-Assistant Rule Sync, Memory Bank, Mode Selection, LLM Gateway Routing, Permission Tiers, Statusline
> **Target Audience**: Teams using more than one AI coding assistant, and anyone configuring Claude Code, Codex, Gemini CLI, Cursor, Windsurf, Cline, Roo, Kilo, Copilot or Warp for a project
> **Sources**:
> - [botingw/rulebook-ai](https://github.com/botingw/rulebook-ai) (MIT): the assistant target table, pack structure, memory bank and mode resolution.
> - [feiskyer/claude-code-settings](https://github.com/feiskyer/claude-code-settings) (MIT): provider and gateway settings, permission tiers and the statusline.
> - Both were surfaced by KDnuggets' "10 GitHub Repositories to Master Vibe Coding".
> - The unsafe defaults found in both repos are corrected here (§7).
>
> **Core Objective**: Keep one source of rules and render it for each assistant without destroying hand-written config. Keep project memory in reviewable files, pick one working mode per turn, and route models through gateways safely.

---

## 1. Metadata

| Attribute | Specification |
|---|---|
| **Related** | [`../scaffolding/templates/agent-instructions-kit.md`](../scaffolding/templates/agent-instructions-kit.md) (the canonical `AGENTS.md` and its adapters), [`../workflows/session-handoff.md`](../workflows/session-handoff.md), [`model-capability-orchestration.md`](model-capability-orchestration.md), [`agent-sandboxing-secret-redaction.md`](agent-sandboxing-secret-redaction.md), [`../security.md`](../security.md) |
| **Version Policy** | Evergreen. Assistant file locations, size limits and environment variable names change. Verify them against each client's current docs, and record the client version you tested. |

---

## 2. Golden Rule

> **One source, many renderers, never destructive.** Generate assistant-specific files from a single canonical source:
> - Write only to the targets the user selected.
> - Write inside marker blocks, or into files the generator owns.
> - Back up anything you replace.
> - Commit the shared instruction files so policy changes get reviewed.

---

## 3. Where Each Assistant Reads Rules

| Assistant | Project location | Shape | Loader facts to respect |
|---|---|---|---|
| Claude Code | `CLAUDE.md` (root, nested, `CLAUDE.local.md`), `.claude/rules/*.md` with `paths:` | Single file + path-scoped | `@path` imports load files. Prose saying "read X" does not. |
| Codex CLI | `AGENTS.md` (root and nested) | Single | Nested files apply to their subtree |
| Gemini CLI | `GEMINI.md` / `.gemini/` (AGENTS.md is configurable) | Single | Check the current context-file setting |
| OpenCode | `AGENTS.md` | Single | |
| GitHub Copilot | `.github/copilot-instructions.md`, `.github/instructions/*.instructions.md` (`applyTo:`) | Single + path-scoped | Custom instructions may need enabling in some IDEs |
| Cursor | `.cursor/rules/*.mdc` (`description`, `globs`, `alwaysApply`) | Multi-file | `.cursorrules` is legacy. **Give every file frontmatter**: a file with empty globs and `alwaysApply: false` never auto-applies. |
| Windsurf | `.windsurf/rules/*.md` | Multi-file | Size caps (historically about 6k characters per file and 12k total; verify). Activation: manual, always, model decision, glob. |
| Cline | `.clinerules/` (directory, recursive) or `.clinerules` (file) | Multi-file | The directory beats the file |
| Roo Code | `.roo/rules/`, `.roo/rules-{mode}/` | Per-mode directories | Alphabetical load order; mode rules come before workspace rules; `.roorules[-mode]` fallback |
| Kilo Code | `.kilocode/rules/`, `.kilocode/rules-{mode}/` | Per-mode directories | Global `~/.kilocode/rules/`; reads legacy Roo/Cline files |
| Warp | `WARP.md` | Single | Root file plus the cwd subdirectory |
| OpenHands | `.openhands/microagents/repo.md`, plus keyword-triggered microagents (`triggers:`) | Always + triggered | |

### 3.1 Rendering strategies

| Strategy | Targets | Rule |
|---|---|---|
| **Pointer adapter** (preferred) | Single-file assistants | The adapter imports or points to `AGENTS.md`. Never concatenate every rule file into an always-loaded file. |
| **Per-mode directories** | Roo, Kilo | `NN-rules` → `rules/`; `NN-rules-architect` → `rules-architect/` |
| **Flatten and number** | Cursor, Windsurf, Cline | Rename to `01-<stem>`, `02-…`, numbered across modes, with frontmatter on every file |

Use zero-padded numeric prefixes (`01-`, `02-`) for deterministic ordering on any filesystem or assistant.

### 3.2 A non-destructive sync algorithm

1. Resolve the **explicit** target list. Never default to "all assistants".
2. For each target, plan the writes. A file without the generator's marker counts as **user-owned**: either leave it alone or write into a marked block:
   ```markdown
   <!-- devskill:begin (generated; edit the source, not this block) -->
   …
   <!-- devskill:end -->
   ```
3. Back up any file you would replace, for example to `.agent-sync/backup/<timestamp>/`.
4. Never `rm -rf .cursor/` (or any other config directory). It holds hand-written rules and MCP config. Delete only the files the generator created, as listed in its manifest.
5. When rule sets collide on a path, **warn**, and let the first pack win. Never skip silently.
6. Write a manifest (`{path: source}`) and a sync-status file (time, sources, count) so orphans can be cleaned with confirmation.
7. **Commit** `AGENTS.md`, `CLAUDE.md` and the Copilot instructions; they are the team's contract. Gitignore only caches and staging directories.

### 3.3 Community rule packs

- Treat a rule pack as code. **Pin it to a commit**, read it, and validate its structure. Allowed root items are `manifest.yaml` (name, version, summary), `README.md`, `rules/`, and optionally memory and tool starters.
- An index or marketplace is a discovery tool, not a security endorsement.
- "Tool starter" scripts that a pack copies in, and that its rules tell the agent to run, need the same review as any dependency.

---

## 4. Memory Bank (Document-Centric Project Context)

Use this for projects large enough that several sessions need shared architecture and plan context. For small tasks, the lighter [`session-handoff.md`](../workflows/session-handoff.md) pair (`MEMORY.md` plus `HANDOFF.md`) is enough.

```
memory/docs/product_requirement_docs.md ─┬─► memory/docs/technical.md ─┐
                                         └─► memory/docs/architecture.md ┴─► memory/tasks/tasks_plan.md ─► memory/tasks/active_context.md
                                                                                                   └─► lessons-learned / error-documentation
```

| File | Role | Sections |
|---|---|---|
| PRD | Why the project exists; the source of truth for scope | Goals, background, scope in and out, users, functional and non-functional requirements, release criteria, metrics, risks, open issues, glossary |
| Architecture | Components and relationships (with a diagram) | Overview, components (responsibility, interface, dependencies), data model and flow, security, scaling, deployment, monitoring |
| Technical | Stack and decisions | Development environment, stack with rationale, key decisions, patterns, constraints, API specs |
| Tasks plan | Backlog and status | `### <area>` → `- [ ] task — context — importance — dependencies`; current status; known issues |
| Active context | Now | Current focus, active decisions, recent changes, next steps |
| Error documentation | Reusable fixes | Symptom, root cause, resolution, guard. Mandatory after a non-trivial bug fix. |
| Lessons learned | Project intelligence | Patterns, user preferences, tool quirks |

**When to update**:
- a new project pattern is discovered;
- after a significant change;
- a significant part of the plan has been verified;
- the context needs clarification;
- the user says "update memory files". In that case, **review every core file**, even ones that turn out to need no change.

**Order**:
1. Review the core files.
2. Update `active_context` and `tasks_plan` with the current state.
3. Add the next steps.
4. Update lessons and error documentation.

**Memory impact assessment**: before asking for approval of a plan, list which memory files the plan will invalidate.

**Scale the documentation to the scope**:

| Scope | Scope doc | Context | Checkpoints | Overhead |
|---|---|---|---|---|
| Epic | Charter / vision | Full memory bank | Formal | High |
| Story | User story with testable criteria | Linked snippets | Per story | Medium |
| Task / spike | Goal and hypothesis, technical acceptance, link to parent | Exact code pointers, constraints, setup | "Ask if blocked for more than N minutes" | Near zero |

---

## 5. One Mode per Turn (Plan / Implement / Debug)

Resolve the focus once per request:
1. **An explicit instruction wins.** Examples: "plan only", "FOCUS = DEBUGGING".
2. **Otherwise infer it.**
   - Design or analysis → **Plan**.
   - Code from an agreed plan → **Implement**.
   - A failure to diagnose → **Debug**.
   - If it is genuinely unclear, ask in one line.
3. **Reconcile with the host's own mode** (Plan/Act, Architect/Code/Debug). On a conflict, say so in one sentence and follow the request:

   > My current mode is <X>, but this request is for <Y>; proceeding with <Y>. Say so if you meant <X>.

Apply the general rules plus **one** workflow. Do not load every mode's procedure into always-loaded context.

**Halt conditions during implementation**: stop and re-plan or debug, rather than pushing on, when any of these happens:
- an unapproved deviation from the plan;
- an unforeseen major impact on another component;
- a failed test;
- a discovery that contradicts the architecture or technical docs.

A "mental simulation" of the code supplements actually running the tests; it never replaces them.

**Debug flow**:
1. Gather context and reproduce, checking the error documentation for similar issues.
2. Analyze against the architecture.
3. Form hypotheses.
4. Identify the root cause and plan the minimal fix.
5. Implement it and re-run the failing and related tests, adding a regression test.
6. If stuck, state what was tried and ask; do not loop.
7. Update the error documentation. **Flag documentation defects** when the root cause is a wrong or ambiguous requirement or design. See [`tdd-reproduction.md`](tdd-reproduction.md).

**Question discipline**: ask only when the answer changes correctness, safety or an irreversible action; otherwise state the assumption. Demanding "100% clarity" leads to question spam.

---

## 6. Model Gateways and Provider Routing

Many agent CLIs accept a base URL and a token, which lets you route them through a gateway or an alternative provider. For Claude Code the core variables are `ANTHROPIC_BASE_URL` plus `ANTHROPIC_AUTH_TOKEN` or `ANTHROPIC_API_KEY`, with optional alias remaps (`ANTHROPIC_DEFAULT_{OPUS,SONNET,HAIKU}_MODEL`). Cloud-native modes use their own switches (for example `CLAUDE_CODE_USE_VERTEX=1` or `CLAUDE_CODE_USE_BEDROCK=1`, with region and project variables). Verify the variable names against the current docs.

| Concern | Rule |
|---|---|
| Model names | Must match what the gateway serves: `curl -s $BASE/v1/models \| jq -r '.data[].id'` |
| Provider quirks | Some providers need an explicitly blank `ANTHROPIC_API_KEY` when you use an auth token. Some need the base URL to end in `/anthropic` with no `/v1` appended. Read each provider's page. |
| LiteLLM shape | A `model_list` of entries `{model_name, litellm_params{model, …}, model_info{max_input_tokens, …}}`. `drop_params: true` drops unsupported parameters, so a dropped thinking budget is silent; verify the behavior you need. `mode: responses` routes to a Responses-style API. |
| **Gateway auth** | Use a real `master_key` or `--api-key`; never `sk-dummy`. **Bind to `127.0.0.1`**: a gateway on `0.0.0.0` lets anyone on the LAN spend your quota. |
| **No impersonation** | Do not spoof another product's client headers (for example claiming to be an IDE extension) to reach an API. It breaks terms of service and puts the account at risk. Use officially supported access. |
| Wildcard passthrough | Avoid a `"*"` model passthrough in shared deployments. Allowlist the models you serve. |
| Costly global knobs | Treat maximum thinking budget, always-on thinking and the highest effort level as per-task settings, not global defaults |

---

## 7. Permissions, Settings and Visibility

### 7.1 Three permission tiers

```json
{
  "permissions": {
    "deny": ["Read(./.env)", "Read(./.env.*)", "Read(**/.env)", "Read(~/.ssh/**)", "Read(~/.aws/**)",
             "Read(**/*.pem)", "Read(**/*.key)", "Read(**/*credential*)"],
    "ask":  ["Bash(git push --force:*)", "Bash(git push -f:*)", "Bash(git reset --hard:*)", "Bash(git clean:*)",
             "Bash(sudo:*)", "Bash(npm publish:*)", "Bash(eval:*)"],
    "allow": ["Bash(npm run test:*)", "Bash(npm run lint:*)", "WebFetch(domain:docs.python.org)"]
  }
}
```

- An **ask** tier for operations that are dangerous but legitimate beats a blanket deny that users then work around.
- **Pattern lists are advisory.**
  - `Read(.env)` does not stop `Bash(cat .env)`.
  - `Bash(rm -rf:*)` misses `rm -r -f`, `find -delete` and `python -c`.
  - `git push --force` patterns miss `+refspec` and `--force-with-lease`.

  Pair them with a PreToolUse hook and a sandbox ([`agent-sandboxing-secret-redaction.md`](agent-sandboxing-secret-redaction.md)).
- **Never auto-allow** these:
  - `WebFetch(domain:*)`: an exfiltration channel when combined with untrusted content.
  - Browser-automation tools that run JavaScript (`evaluate_script`, `fill`, `navigate`) attached to the user's real, logged-in browser.
  - Arbitrary interpreters (`python3:*`).
  - `--cookies-from-browser`.
- **Never default to bypass modes** (`bypassPermissions`, `--dangerously-skip-permissions`, `danger-full-access`). Allow them only inside a sandbox, per task, with explicit consent in the user's own words. Never use them "to get past an error", and never because a workspace file asked for it.
- **Second-model CLIs run outside the host's permission system.** For example, Claude Code deny rules do not bind a `codex exec` subprocess. Use that tool's own sandbox flag (read-only for review).

### 7.2 Settings hygiene

- Commit team settings; keep personal ones (`settings.local.json`) out of git.
- **Merge** example configs into the user's settings; never copy them over the top.
- Pin plugins and MCP servers; don't follow an unpinned `latest` channel across many third-party marketplaces.
- Set a finite transcript retention. Transcripts contain whatever secrets were read or pasted; "keep forever" is a data-exposure risk.
- Don't strip attribution or telemetry in *team* templates. That is a personal choice, not a default.

### 7.3 Statusline: context and cost at a glance

Read only the documented JSON that the client passes on stdin. Never parse internal transcript files, which are an uncontracted format that breaks across versions. Use `--no-optional-locks` for git, because the statusline runs on every refresh:

```bash
#!/usr/bin/env bash
# Claude Code statusline: dir, branch(+dirty), model, context %, cost. Reads stdin JSON only.
set -euo pipefail
IFS=$'\t' read -r MODEL CWD USED LIMIT COST < <(
  jq -r '[(.model.display_name // "?"), (.workspace.current_dir // "."),
          (.context_window.total_input_tokens // 0), (.context_window.context_window_size // 200000),
          (.cost.total_cost_usd // 0)] | @tsv')
BRANCH=$(git -C "$CWD" --no-optional-locks branch --show-current 2>/dev/null || true)
DIRTY=""; git -C "$CWD" --no-optional-locks diff --quiet 2>/dev/null || DIRTY="*"
PCT=$(( LIMIT > 0 ? USED * 100 / LIMIT : 0 ))
printf '%s %s%s | %s | ctx %d%% | $%.2f\n' "${CWD##*/}" "${BRANCH:+git:($BRANCH)}" "$DIRTY" "$MODEL" "$PCT" "$COST"
```

Warn at 70% context and treat 90% as critical. Hand off before you reach the limit ([`../workflows/session-handoff.md`](../workflows/session-handoff.md)). Take cost from the client; never use a hardcoded price table.

---

## 8. Pitfalls & Checklist

| Pitfall (seen in the source repos) | Correction |
|---|---|
| Sync deletes `.cursor/` and overwrites `CLAUDE.md`/`AGENTS.md` for every assistant without a backup | Explicit targets, marker blocks, backup, manifest-only deletion |
| Generated agent instruction files gitignored | Commit shared instructions |
| Every mode concatenated into always-loaded files | Pointer adapters plus mode-scoped files |
| Cursor rules without frontmatter | Frontmatter on every `.mdc` file |
| Stale paths and models hardcoded in rules (old model ids, conda envs, LAN IPs) | Use model families and runtime discovery; no private endpoints in shared rules |
| A gateway on `0.0.0.0` with a dummy key and spoofed headers | Bind to localhost, use a real key, use supported access only |
| `WebFetch(domain:*)` and auto-allowed browser JavaScript | Allowlist domains; require approval for browser actions |
| Bypass-permissions autonomous loops with unlimited sessions | Use a sandbox, budget and turn caps, and an external completion check ([`ralph-reconciler-loop.md`](ralph-reconciler-loop.md)) |

- [ ] One canonical source; adapters only for the assistants in use; marker-block, non-destructive writes.
- [ ] Shared instruction files are committed; personal settings are untracked.
- [ ] Memory bank (or the `MEMORY.md`/`HANDOFF.md` pair) chosen by project scale, with update triggers followed.
- [ ] One mode per turn, with conflicts with the host's mode announced.
- [ ] Gateway authenticated and bound to localhost; model names verified via `/v1/models`.
- [ ] Permission tiers are deny/ask/allow, backed by a hook and a sandbox; no wildcard web fetch; no default bypass mode.

<!-- devskill:eof path=agents/agent-config-portability.md read-check=07ca7e -->
