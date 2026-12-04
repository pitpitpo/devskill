# 🌳 Parallel Agent Orchestration with Git Worktrees (`agents/parallel-agent-worktrees.md`)

> **Classification**: Parallel Agent Runs, Worktree Lifecycle, Per-Turn Checkpoints, Review/Merge/PR Loop
> **Target Audience**: Harness builders and engineers running several coding agents at once (kanban-style orchestrators, CLI fan-out, IDE "background agents")
> **Sources**: Mechanisms adapted from [BloopAI/vibe-kanban](https://github.com/BloopAI/vibe-kanban) (Apache-2.0; paraphrased, with prompts quoted and modified). The weaknesses we found in it are listed in §6 and corrected throughout. Surfaced by KDnuggets' "10 GitHub Repositories to Master Vibe Coding". The project's README says it is sunsetting, so treat it as a reference design, not a dependency.
> **Core Objective**: Run N agents in parallel without them clobbering each other, without losing work when they crash, and with every change reaching the main branch through review.

---

## 1. Metadata

| Attribute | Specification |
|---|---|
| **Applicability Scope** | Two or more agents editing the same repository or repositories at once; agent dashboards; N-version attempts |
| **Related** | [`orchestrator.md`](orchestrator.md) §5A, [`unified-agent-stacks.md`](unified-agent-stacks.md) §4.2, [`agent-sandboxing-secret-redaction.md`](agent-sandboxing-secret-redaction.md), [`arena-evaluator.md`](arena-evaluator.md), [`../workflows/git-branching-pr.md`](../workflows/git-branching-pr.md) |
| **Governing Rules** | **R-247** (worktree isolation), **R-267** (deterministic control plane), **R-268** (no concurrent shared-filesystem writers) |

---

## 2. Golden Rule

> **The harness owns history; the agent is stateless.**
> - Each attempt gets its own worktree on its own branch.
> - Each turn is a ledger row holding the before/after commit for every repo.
> - Exactly one writer per worktree at a time.
> - The worktree is a disposable cache of the branch.
>
> A worktree isolates *git state*, not the *machine*. Without a sandbox, an agent running with skip-permissions can still read `~/.ssh` and reach the internet ([`agent-sandboxing-secret-redaction.md`](agent-sandboxing-secret-redaction.md)).

---

## 3. Data Model and State Machines

```
Project ─┬─ Repo { path, setup_script, cleanup_script, archive_script, dev_server_script,
         │         copy_files, parallel_setup: bool, default_target_branch }
         └─ Task { title, description, status, parent_workspace_id? }
               └─ Workspace { dir, branch, archived, worktree_deleted, setup_completed_at }
                    ├─ WorkspaceRepo { repo_id, target_branch }          (multi-repo)
                    └─ Session { executor, agent_session_id }            (conversation thread)
                         └─ ExecutionProcess { run_reason, status, exit_code, dropped }
                              ├─ RepoState { repo_id, before_head, after_head, merge_commit }
                              └─ AgentTurn { prompt, summary(≤4 KB), seen }
```

| Machine | States |
|---|---|
| Task | `todo → in_progress → in_review → done`, with `cancelled` reachable from any state |
| Execution process | `running → completed`, or `failed` or `killed` |
| Run reason | `setup_script`, `coding_agent`, `cleanup_script`, `archive_script`, `dev_server` |

Subtasks that an agent spawns from a workspace link back to it through `parent_workspace_id`, so follow-on work remains traceable to where it started.

---

## 4. Mechanisms

### 4.1 Layout and naming

- Base directory: an **app-owned subdirectory**, for example `<chosen>/.agent-workspaces/`. Orphan garbage collection only ever runs inside a directory the app owns, never in a folder the user picked.
- Workspace directory: `<id8>-<slug16>`, with one worktree per repo at `<workspace>/<repo-name>`.
- Branch: `<prefix>/<id8>-<slug>`. Use at least 8 hex characters for the id; 4 characters collide quickly. The slug is lowercase, with `[^a-z0-9]+` replaced by `-`, truncated to 16 characters. Validate with `git check-ref-format --branch`.
- Multi-repo workspace root: write a root `AGENTS.md`/`CLAUDE.md` that imports each repo's own instruction file (`@<repo>/AGENTS.md`), so an agent started at the root still gets every repo's rules.

### 4.2 Creating a worktree (idempotent and race-free)

1. Take a **per-path lock**. Creation and deletion share the same lock.
2. Check that it is set up properly: the path exists **and** is registered in `$(git rev-parse --git-common-dir)/worktrees/*/gitdir`. Compare canonical paths, because macOS aliases `/private`.
3. If it is not set up properly, do a full cleanup:
   - `git worktree remove --force <path>` (ignore errors);
   - delete the matching `worktrees/<name>` metadata;
   - `rm -rf <path>`;
   - `git worktree prune`.
4. Run `git worktree add -b <branch> <path> <base>` with the **git CLI**, because the CLI respects sparse checkout and hooks. Use a library only for reads and in-memory ref operations.
5. If that fails, clean up and **retry once**. Check that the path exists even after a reported success.
6. **Multi-repo creation is all or nothing.** On any failure, roll back the worktrees already created and remove the workspace directory.
7. Copy the files listed in `copy_files` (gitignored local config such as `.env.local`):
   - Reject sources that resolve outside the checkout, and skip symlink loops.
   - **Verify that each copied file is gitignored** before any automatic commit can run. Otherwise `git add -A` commits the secret.

### 4.3 Expiry, recreation and crash recovery

- **Expiry**: a sweep every 30 minutes removes worktrees idle for more than 72 hours (1 hour after archive), and never while a process is running. The branch is kept and `worktree_deleted=true` is set. Debounce "touch" updates (about 2 minutes).
- **Recreate on demand**: before any follow-up, review, rebase or PR step, call `ensure_worktree()`, which rebuilds the worktree from the branch and re-copies the files.
- **On startup**:
  - delete directories that the database does not reference, after a proper `git worktree` cleanup;
  - mark every database process still in `running` as `failed`, and record its current HEAD.

  This is the concrete guard against the "silent task drop" in [`orchestrator.md`](orchestrator.md) §6.

### 4.4 Execution chain: setup → agent → cleanup

```
setup(repo1) → setup(repo2) → coding_agent → cleanup(repo1) → cleanup(repo2)
```

| Script | When | Notes |
|---|---|---|
| `setup` | Before the first turn | Dependencies and codegen. Runs sequentially unless *every* repo opts into parallel setup. |
| `cleanup` | After each turn **that changed files** | Formatters and linters; idempotent. Skipped when HEAD is unchanged and the tree is clean. |
| `dev_server` | On demand | Long-lived. Never "finalizes". Must print its URL to stdout. Needs port allocation across parallel workspaces. |
| `archive` | On archive | Teardown. Stop dev servers first. |

For every process:
- Record `before_head` per repo **before spawning**.
- Inject `WORKSPACE_ID` and `WORKSPACE_BRANCH`; profile environment variables override them.
- Start in a process group with a start timeout (about 30 seconds). A missing executable becomes a "set up this agent" error, not a crash.
- To stop: cancel gracefully, wait 5 seconds, then kill the process group. Some agent CLIs signal completion without exiting, so the harness kills the group.
- Store the summary as the last assistant message, capped at 4 KB.

### 4.5 Commit discipline: pick one

- **Harness auto-commit**: after a successful turn, commit with a *bounded* message (the subject comes from the summary, truncated; no raw tool output). Do this only after the gitignore check in §4.2.
- **Stop hook**: block the agent from finishing while the tree is dirty. Respect the client's re-entry flag so the hook cannot loop:

  > "There are uncommitted changes. Please stage and commit them now with a descriptive commit message."

  Append the `git status --porcelain` output for each repo.

### 4.6 Per-turn checkpoints and rewind

A checkpoint is `(SHA per repo, agent transcript message id)`, captured by the harness before every turn. To rewind to turn *k*:
1. Stop the running non-dev processes.
2. For each repo, reset to `before_head` of turn *k*. Refuse if the tree is dirty unless the user forces it; in that case also clean and re-apply the sparse checkout.
3. Soft-drop turn *k* and every later turn (`dropped=true`). They stay in the audit log and disappear from the timeline.
4. Resume the agent conversation truncated at the matching message. Claude Code, for example, supports resuming a session at a given message, so files and conversation rewind together.

### 4.7 Follow-ups and sessions

- Messages typed while an agent runs are **queued**. They are delivered as the next turn on success, and dropped *with a visible notice* on failure.
- Sessions in one workspace share files but not conversation. **Never run two sessions in the same worktree at once** (R-268). Parallelism comes from separate workspaces.
- Open a new session when the context gauge is high, to try an alternative, or to switch agents. Continue the same session for review feedback and small follow-ups.

### 4.8 Review loop

The harness serializes inline diff comments into one follow-up message:

````markdown
## Review Comments (2)

**src/api/orders.ts** (Line 42)
`const total = items.reduce((s, i) => s + i.price, 0)`

> Ignores `quantity`; multiply by `i.qty`. Add a test in `tests/orders.test.ts`.

**src/db/schema.sql** (Line 7)
```sql
amount INTEGER
```

> Needs a CHECK (amount >= 0) and an upper bound.
````

If the code line contains a backtick, use a fenced block. Wrap path-like tokens in backticks.

For a separate review turn, the reviewing agent gets this prompt for each repo:

```text
Please review the code changes.
Repository: <repo>
Review all changes from base commit <fork-point> to HEAD.
Use `git diff <fork-point>..HEAD` to see the changes.
<inline review comments + reviewer instructions>
```

Refuse to start a review while a non-dev process is running. The diff is computed against the merge base and always excludes `.git/` and `node_modules/`.

### 4.9 Merge, rebase, conflicts and PRs

**Merge (local squash)**:
- **Refuse if the base has moved ahead** of the task branch: "base branch '<b>' is N commits ahead — rebase first."
- Refuse if the base checkout has staged changes.
- Squash-merge. If the base is not checked out anywhere, build the commit in memory and move the ref.
- Then **move the task branch to the squash commit**, so follow-up work continues without conflicts.

**Rebase**:
- Refuse on a dirty tracked tree, or while a rebase is already in progress. Never auto-abort; that can destroy the user's work mid-rebase.
- Fetch the remote base, then run:
  ```bash
  git rebase --onto <new_base> "$(git merge-base --fork-point <old_base> <task> || git merge-base <old_base> <task>)" <task>
  ```
  This also handles a change of target branch.
- Detect conflicts from git's state files (`.git/rebase-merge`, `MERGE_HEAD`) rather than English stderr text, which depends on the locale.

**Conflict hand-back prompt**:

```text
Rebase conflicts while rebasing '<source>' onto '<base>' in repository '<repo>'.

Files with conflicts:
- a.ts
- b.ts

Resolve each file carefully, run the tests, then continue. Ensure the rebase does not hang:
set `GIT_EDITOR=true` (or use a non-interactive editor) when running `git rebase --continue`.
```

The `GIT_EDITOR=true` line matters. Without it, agents hang on `git rebase --continue`.

**PR**:
- Preflight the steps and return typed errors for each: remote target branch exists, CLI installed, authenticated.
- Push and create the PR.
- Then ask **the agent that holds the task context** to rewrite the title and body: what changed, why (from the task), notable implementation details, and how it was verified. This beats a context-free summary of the diff.
- Monitor PR status and auto-archive the workspace once all its PRs are merged or closed.

### 4.10 Agent profiles and centralized MCP config

- **Profiles**: `executor × variant` (for example `CLAUDE_CODE.PLAN`, `CODEX.HIGH`). The user's file stores **only the differences from the defaults**; deep-merge it over the built-in defaults, and fall back to the defaults if the user file is invalid. One `ExecutorConfig {executor, variant, model, reasoning, permission_policy}` object flows through the API, the queue and the UI.
- **Permission policy**: `plan` routes only plan exit and questions to a human. `supervised` auto-approves only read-only tools (`Read|Grep|Glob|Task|TodoWrite`). `auto` must be **paired with a sandbox**. Ship `supervised`, not skip-permissions, as the default.
- **One canonical MCP server map, translated per client**. The config shapes differ: some clients want `httpUrl` plus an `Accept: application/json, text/event-stream` header, some use `type: local|remote` with a command array, and some support only stdio. Write per-workspace configs where the client allows it rather than mutating the user's global config. Pin server versions. See [`mcp-a2a-protocols.md`](mcp-a2a-protocols.md).

### 4.11 Securing a localhost control server

An agent dashboard or MCP-over-HTTP server on localhost usually has no auth of its own, so the following checks are what stop a web page from driving it:
- Bind to `127.0.0.1`.
- The `Host` header must be a loopback name, `*.localhost`, an IP literal or a configured hostname. This blocks DNS rebinding: after a rebind, both `Host` and `Origin` are the attacker's domain.
- A request carrying an `Origin` must be same-origin with the already-checked `Host`, or on an explicit allowlist.
- Reject `Origin: null` and unparseable origins with 403.

---

## 5. N-Version Attempts

Run the same plan in N workspaces, each on a different agent or variant. Each writes a `RESULTS.md`. Then run the **same** validation command in every workspace and pick the winner on the observed results ([`arena-evaluator.md`](arena-evaluator.md)). Delete the losing branches after the decision is recorded.

---

## 6. Pitfalls (including those found in the reference implementation)

| Pitfall | Correction |
|---|---|
| Every agent profile defaults to skip-permissions / YOLO / full access, with no sandbox | Default to `supervised`; allow `auto` only inside a sandbox with default-deny egress |
| Several sessions writing to the same worktree at once | One writer per worktree; queue follow-ups |
| Auto-commit with `git add -A` after copying `.env` into the worktree | Check that copied files are gitignored first; bound the commit message |
| The full last assistant message used as the commit message | Truncate to a subject line; never include tool output |
| Short ids in branch names | Use at least 8 hex characters and validate with `check-ref-format` |
| Conflicts detected from English stderr text | Read git's state files |
| Expiry comparing local time against UTC timestamps | Store and compare in UTC |
| Approvals that fail open (a tool call with no id is auto-allowed) | Fail closed: deny and surface the error |
| Unpinned `npx …@latest` for agents and MCP servers at every launch | Pin versions; update deliberately |
| Mutating the user's global agent configs | Write per-workspace configs where supported; back up and merge otherwise |

## 7. Checklist

- [ ] One workspace = one branch = one worktree per repo; at most one writer at a time.
- [ ] Create and delete are locked per path, idempotent, retried once and rolled back across repos.
- [ ] Before/after HEAD recorded per turn; rewind restores files and transcript together.
- [ ] Startup reconciles directories and marks orphaned running processes as failed.
- [ ] Copied local config verified as gitignored before any auto-commit.
- [ ] Merge refuses a moved base; rebase uses the fork point; conflict prompt sets `GIT_EDITOR=true`.
- [ ] Every change reaches main through a reviewed PR; workspaces are archived after merge.
- [ ] Agents run in a sandbox when permissions are skipped; the localhost server checks Host and Origin.

<!-- devskill:eof path=agents/parallel-agent-worktrees.md read-check=76f6db -->
