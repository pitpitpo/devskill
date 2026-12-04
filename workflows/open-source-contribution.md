# Contributing to an Open-Source Project (`workflows/open-source-contribution.md`)

> **Use when:** you change a repository you do not own and will propose the change upstream as a pull request (or patch).
> **Goal:** a pull request a maintainer can review in minutes and merge without asking for rework: it follows the project's own rules, contains only the change, proves it works and explains itself.
> **Related:** [`FIELD_MANUAL.md`](../FIELD_MANUAL.md) S23 (the short version), [`git-branching-pr.md`](git-branching-pr.md) (in-team PRs), [`pr-lifecycle-babysitting.md`](pr-lifecycle-babysitting.md) (after opening), [`pr-modernize-takeover.md`](pr-modernize-takeover.md) (reviving a stale PR), [`code-review-standards.md`](code-review-standards.md).

---

## 1. Golden rules

1. **The project's rules beat yours.** `CONTRIBUTING.md`, the PR template, the code of conduct, the commit convention, the style guide and the maintainers' stated preferences decide. DevSkill's own preferences never justify deviating from them.
2. **Opening a PR, commenting on an issue and pushing to a fork are public actions.** Get the user's approval before each one (OC-05). Draft everything locally first and show it.
3. **One focused change per PR.** No drive-by reformatting, renames, dependency bumps or "while I was there" fixes. Put each extra finding in its own issue or PR.
4. **Respect the project's AI policy.** Some projects ban AI-generated contributions (Gentoo, NetBSD and QEMU have published such policies); others require disclosure. If the project bans them, stop and tell the user; do not submit. If it requires disclosure, disclose.
5. **Maintainer time is the scarcest resource.** Every minute a maintainer spends understanding, reproducing or reformatting your PR lowers its chance of merging.
6. **You must be able to explain and defend every line.** The user (or you on their behalf) will answer review questions; nothing goes in that cannot be justified.

---

## 2. Phase 1: Before writing code

### 2.1 Read the project's rules, completely

Read each of these that exists, to the end:

| File | What to extract |
|---|---|
| `CONTRIBUTING.md`, `docs/contributing*`, `.github/CONTRIBUTING.md` | Workflow, issue-first rule, branch naming, commit style, sign-off, test and lint commands, changelog rules |
| `.github/PULL_REQUEST_TEMPLATE.md` (or `.github/PULL_REQUEST_TEMPLATE/*`) | Required sections and checkboxes |
| `CODE_OF_CONDUCT.md` | Tone and conduct expectations |
| `AGENTS.md`, `CLAUDE.md`, `.cursor/rules`, `.github/copilot-instructions.md` | Explicit instructions for AI agents |
| `SECURITY.md` | Where vulnerabilities go. **Never** open a public issue or PR for an undisclosed vulnerability |
| `GOVERNANCE.md`, `MAINTAINERS`, `CODEOWNERS` | Who reviews what |
| `LICENSE`, `NOTICE`, CLA/DCO mentions | Legal requirements for contributions |
| `.editorconfig`, linter and formatter configs, `pre-commit-config.yaml` | Mechanical style |
| CI workflows (`.github/workflows/*`, `.gitlab-ci.yml`, etc.) | The exact checks your PR must pass |
| `CHANGELOG.md`, `.changeset/`, `changelog.d/`, `newsfragments/` | How user-facing changes are recorded |

Record what you found as a short **contribution profile** in your notes:

```markdown
Project: <name>   Default branch: <main>   Issue-first: <yes/no>
Commit style: <Conventional Commits / free-form / "area: summary">  Sign-off: <DCO -s / CLA / none>
Changelog: <changesets / towncrier fragment / CHANGELOG Unreleased / none>
Checks: <exact lint, type, test, build commands from CI>
AI policy: <none found / disclosure required / banned>
PR template sections: <list>
```

### 2.2 Find or open the issue

1. Search existing issues and PRs (open **and** closed) for the same problem or feature: `gh issue list --search "<terms>" --state all`, `gh pr list --search "<terms>" --state all`.
2. If a PR already exists, do not open a competing one. Review or help it, or follow [`pr-modernize-takeover.md`](pr-modernize-takeover.md) if it is abandoned and the project allows takeovers.
3. If a closed issue shows maintainers rejected the idea, tell the user before going further.
4. For anything beyond a small, obvious fix, or when `CONTRIBUTING.md` says so, the change needs an issue where maintainers agree on the approach **before** a PR. Draft the issue for the user to approve; wait for maintainer direction on design questions.
5. Check whether someone is assigned or has claimed the issue. Ask before taking it over.

### 2.3 Reproduce on the latest code

1. Fork and clone, add `upstream`, and branch from the latest upstream default branch:
   ```bash
   gh repo fork <owner>/<repo> --clone --remote   # creates origin (fork) and upstream
   git fetch upstream
   git switch -c fix/<short-topic> upstream/<default-branch>
   ```
2. Set up the development environment exactly as the project documents (dev container, `make dev`, `uv sync`, `pnpm install --frozen-lockfile`, `cargo build`). See [`FIELD_MANUAL.md`](../FIELD_MANUAL.md) S21.
3. Run the project's full check set **before** changing anything and record the baseline. Pre-existing failures are not yours to fix in this PR; note them.
4. For a bug: reproduce it on the latest default branch. It may already be fixed. Write the failing test now.

---

## 3. Phase 2: Making the change

1. **Match the surrounding code**: naming, error handling, logging, test style, file layout, comment density. Read two neighboring files of the same kind before writing a new one.
2. **Use the project's existing helpers and dependencies.** Adding a dependency to someone else's project needs explicit maintainer agreement.
3. **Keep public API compatible** unless the issue agreed on a breaking change. Follow the project's deprecation process.
4. **Tests in the project's framework and style**, next to the existing tests for the area. A bug fix includes a regression test that fails without the fix.
5. **Docs with the change**: update the docs, docstrings, README, examples and type stubs the change affects, in the project's doc format.
6. **Changelog entry** in the project's mechanism, if it has one:
   - Changesets: `npx changeset` (choose the bump the project's semver rules require).
   - Towncrier: a fragment such as `changelog.d/1234.bugfix.md` or `newsfragments/1234.bugfix`.
   - Keep a Changelog: a line under `## [Unreleased]` in the right section.
7. **Cross-platform care**: paths (`pathlib`, `path.join`), line endings (respect `.gitattributes`), case-sensitive file names, shell portability in scripts. Many projects test on Windows and macOS in CI.
8. **No generated churn**: do not commit regenerated lockfiles, snapshots, build output or formatted files outside your change unless the change requires it and the project expects it.
9. **Licensing**: never paste code from another project, Stack Overflow or a model's memory of another codebase unless its license is compatible and the project accepts it with attribution. Write it yourself.
10. **No telemetry, tracking, ads, affiliate links or promotional text**, ever.

---

## 4. Phase 3: Making it clean

### 4.1 Run exactly what CI runs

Run every command from the project's CI workflow that applies to your change, locally, with the same tool versions where possible: formatter check, linter, type checker, tests (relevant suites and the full suite when feasible), build, docs build, and any license or spelling check. All must pass. Record each command and exit code.

### 4.2 Audit the diff

```bash
git fetch upstream && git rebase upstream/<default-branch>     # current with upstream
git diff --stat upstream/<default-branch>...HEAD               # only intended files?
git diff upstream/<default-branch>...HEAD                      # every line justified?
```

Remove: debug output, commented-out code, unrelated whitespace or formatting, editor files, local config, secrets, absolute paths from your machine, and any file not needed for the change.

### 4.3 Shape the commits

- Follow the project's commit convention exactly (Conventional Commits, `area: summary`, issue references like `Fixes #123`).
- **DCO**: if the project requires the Developer Certificate of Origin, every commit needs `Signed-off-by:` from the person submitting, added with `git commit -s`. Only the user can certify the DCO; ask them, and use their identity, never an invented one.
- **CLA**: if a CLA bot is used, the user must sign it themselves. Tell them before opening the PR.
- Squash fix-up commits ("fix typo", "address lint") before opening, unless the project prefers to squash on merge. Each remaining commit builds and passes tests.
- Attribution trailers (for example `Co-Authored-By`) follow the project's rules and the user's wishes.

---

## 5. Phase 4: The pull request

### 5.1 Title and description

- **Title** in the project's style, specific: `fix(parser): reject unterminated string literals` rather than `Fix bug`.
- **Description** fills every section of the project's PR template. If there is no template, use:

```markdown
## What
<One paragraph: what this changes, from a user's point of view.>

## Why
Fixes #<issue>. <The problem, with a reproduction if it is a bug.>

## How
<The approach, and any alternative considered and why it was not chosen. Point reviewers to the one or two places that need the most attention.>

## Testing
- `<exact command>` → passes (<n> tests)
- New test: `<test name>` fails on <default-branch>, passes with this change
- Manually verified: <what, how>

## Notes
<Breaking changes, follow-ups deliberately left out, AI-assistance disclosure if the project requires it.>
```

- Keep it factual: no marketing language, no claims you did not verify, no emoji unless the project uses them.

### 5.2 Opening it

1. Show the user the final diff, the title, the description and the target repository and branch. Get approval (OC-05).
2. Push to the fork and open the PR against upstream:
   ```bash
   git push -u origin fix/<short-topic>
   gh pr create --repo <owner>/<repo> --base <default-branch> --head <fork-owner>:fix/<short-topic> \
     --title "<title>" --body-file /path/to/pr-body.md          # add --draft if the work is not ready
   ```
3. Leave "Allow edits by maintainers" on (the GitHub default for forks) unless the user objects.
4. Link the issue (`Fixes #123` in the body closes it on merge, if the project uses that).

---

## 6. Phase 5: Until merged or closed

1. **CI**: first-time contributors' workflows may wait for maintainer approval; that is normal. When CI runs and fails, read the log, reproduce locally, fix and push. Never disable or skip a check. See [`pr-lifecycle-babysitting.md`](pr-lifecycle-babysitting.md).
2. **Review comments**: address every one. For each, either change the code or reply with a reason; resolve threads only if the project expects the author to. Verify a suggestion against the code before applying it.
3. **Pushing after review**: follow the project's preference. Many prefer new commits during review (easier to re-review) and squash at merge; some want a rebased, force-pushed branch. When force-pushing your own fork branch, use `--force-with-lease`.
4. **Staying current**: rebase or merge from upstream only when there are conflicts or the maintainers ask.
5. **Patience and tone**: do not ping maintainers repeatedly; one polite follow-up after a week or two of silence is acceptable unless the project says otherwise. Be courteous in every reply; disagree with evidence, not insistence.
6. **If the PR is declined**: accept it, thank the maintainers, and tell the user. Do not reopen or resubmit the same change.

---

## 7. Common pitfalls

| Pitfall | Why it fails | Do instead |
|---|---|---|
| Opening a large PR without an issue | Maintainers disagree with the design; the work is wasted | Issue first; agree on approach |
| Reformatting whole files | The real change is invisible in the diff | Format only the lines you changed (or none, if the formatter is not enforced) |
| Ignoring the PR template | Looks careless; bots may auto-close | Fill every section |
| Missing DCO sign-off | The DCO check blocks merge | `git commit -s` with the user's identity, then `git rebase --signoff` to fix existing commits |
| Fixing three unrelated things | Hard to review; one objection blocks all | One PR per change |
| Tests only for the happy path | Maintainers must write the edge cases themselves | Regression test plus edge cases (S5) |
| Claims like "fully tested" | Unverifiable; erodes trust | List the commands you ran and their results |
| Public issue for a security bug | Discloses a vulnerability | Follow `SECURITY.md` (private reporting) |
| Submitting AI-generated code to a project that bans it | Violates the project's rules; may get the user banned | Check the AI policy first |
| Bumping dependencies "while there" | Out of scope; risky | Separate PR, if wanted |
| Leaving the PR after CI fails | Stale PRs are closed | Watch CI and reviews until merged or closed |

---

## 8. Pre-submit checklist

- [ ] Contribution profile written; `CONTRIBUTING.md`, PR template, AI policy and `SECURITY.md` read in full.
- [ ] An issue exists and maintainers agree with the approach (when required or when the change is non-trivial); no duplicate PR exists.
- [ ] Branch is based on the latest upstream default branch.
- [ ] The change is focused: every file and line in the diff is needed.
- [ ] Code follows the surrounding conventions; no new dependency without agreement.
- [ ] Regression or feature tests added in the project's style; seen failing before the change.
- [ ] Every CI command that applies was run locally and passed (commands and exit codes recorded).
- [ ] Docs and changelog updated per the project's mechanism.
- [ ] Commits follow the project's convention; DCO sign-off or CLA handled by the user if required.
- [ ] PR title and description follow the template, link the issue, list exact verification, and disclose AI assistance if required.
- [ ] The user approved opening the PR and every public comment.
- [ ] After opening: CI and reviews are watched and answered until the PR is merged or closed.

<!-- devskill:eof path=workflows/open-source-contribution.md read-check=0d43b8 -->
