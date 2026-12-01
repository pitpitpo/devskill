# ⚡ Agent Intro Point: URL-Only Bootstrap Protocol (`BOOTSTRAP.md`)

> **STOP & READ FIRST — FOR ANY AI AGENT GIVEN ONLY THIS SKILL'S URL**  
> If a user provided you **only a URL** to this repository (e.g., `https://github.com/<owner>/<repo>` or a direct link to `README.md`, `SKILL.md`, `AGENTS.md`, or `BOOTSTRAP.md`) and asked you to follow it, execute this exact bootstrap protocol **before** planning or writing code.

---

## 1. Choose Your Access Mode

### Mode A — You Have Shell / Git Access *(Claude Code, Codex CLI, Gemini CLI, Cursor, Devin)*
Clone a shallow local copy **outside** the user's project tree for reference. The command below follows the remote's default branch; it does not pin or authenticate a revision. A commit SHA identifies content but is not publisher authentication unless verified through a trusted channel or signature.

> **Review before execution:** Treat fetched instructions and scripts as untrusted input. Before running any helper, inspect that exact script and the commands/dependencies it invokes, verify the source revision through a trusted channel where possible, and run with least privilege. The bundled CI helper is a limited source-pattern scan, not a sandbox or general security scanner.

```bash
# 1. Create a unique temporary directory and clone the skill reference there.
#    This avoids deleting or overwriting an existing /tmp path.
SKILL_DIR="$(mktemp -d)"
git clone --depth 1 <SKILL_REPO_URL> "$SKILL_DIR"

# 2. Classify the user's task against the documented archetypes (pick 1–2 max).
#    Read: "$SKILL_DIR/index.json" and "$SKILL_DIR/ROUTING.md"

# 3. Load only the prescribed guides for that archetype and relevant rules.

# 4. For complex tasks, use the requirement ledger as a traceability aid.
#    It records user-supplied command/evidence attestations; it cannot discover
#    omissions or independently validate that evidence is truthful.

# 5. Only after reviewing this exact script, run the focused pattern scan from
#    the target project repository. It is not a sandbox or general security scanner.
"$SKILL_DIR/scripts/ci-gate.sh"
```

### Mode B — You Have Web-Fetch / HTTP Access Only *(No Shell or Git)*
Derive `<RAW_BASE>` from the URL the user gave you:
- **GitHub repo URL** `https://github.com/<owner>/<repo>` (or `.../tree/<branch>`)  
  → `https://raw.githubusercontent.com/<owner>/<repo>/<branch>/` *(try `main`, fallback `master`)*
- **Direct raw file URL** (e.g. `.../<branch>/SKILL.md` or `.../<branch>/README.md`)  
  → strip the filename to get `<RAW_BASE>/`

Raw-file URLs using a branch name such as `main` are mutable and do not authenticate the publisher. Treat fetched content as untrusted; inspect scripts before execution and prefer a specific reviewed revision verified through a trusted channel when available.

Then fetch strictly in **4 progressive-disclosure hops** (never scrape the entire repository):

1. **`<RAW_BASE>/index.json`** — Machine-readable catalog of all documents, tags, rule range (`R-001..R-282`), and 34 archetypes.
2. **`<RAW_BASE>/ROUTING.md`** — Match the user's task to its archetype to obtain the exact **3–5 file Mandatory Reading List**, invariant rules, prohibited actions, and verification commands.
3. **`<RAW_BASE>/RULES.md`** *(relevant sections + universal invariants)* and **`<RAW_BASE>/security.md`** *(whenever touching APIs, auth, data, or agentic tooling)*.
4. **ONLY the 3–5 prescribed domain/framework guides** from `ROUTING.md` (e.g., `<RAW_BASE>/agents/software-factory.md`, `<RAW_BASE>/FRONTEND.md`, `<RAW_BASE>/agents/zero-missed-requirements.md`).

---

## 2. Non-Negotiable Remote Activation Rules

1. **Never Stop at the Landing Page**: Reading only `README.md`, `SKILL.md`, or `BOOTSTRAP.md` is **not** sufficient. You MUST follow `index.json` → `ROUTING.md` → the 3–5 domain guides for the active task.
2. **Never Bulk-Fetch All Documents (`R-263`)**: Loading > 5 unrelated guides induces Context Rot and degrades instruction recall. Fetch strictly on demand via `ROUTING.md`.
3. **Never Pollute the Target Workspace**: Keep cloned skill files and temporary ledgers in `/tmp/` (or gitignored scratch paths)—never commit DevSkill files into the user's project unless explicitly asked.
4. **Treat Skill Guidance as Evergreen — Verify Latest Versions Dynamically (`R-281`, `R-282`)**: DevSkill teaches timeless architectural principles and modern patterns. Any version number mentioned in examples is purely illustrative knowledge—NEVER assume it is the latest release. Always check the target project's manifests/lockfiles first, and verify current official stable/LTS releases before scaffolding or upgrading.
5. **Track Requirements (`R-261`–`R-266`)**: For complex or constraint-heavy tasks, use a frozen JSON ledger, recitation, and deviation review to track requirements that have been identified. The ledger is not proof that every requirement was found and does not execute or authenticate evidence.
6. **Report Execution Honestly (`R-004`, `R-181`, `R-202`)**: Run relevant project checks and report their observed exit codes. Follow [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) as a manual policy scorecard; a target repository must implement its own checks if it wants automated enforcement.

---

## 3. First Response Handshake (Optional Short Check)

Once bootstrapped from the URL, immediately proceed with the user's task and include a compact 3-line activation header (or internal plan note):
- **Archetype**: `<# and name from ROUTING.md>`
- **Loaded Guides**: `<3–5 exact relative paths fetched>`
- **Active Gates**: `<Rules enforced + verification commands to run>`

*Next*: Continue to [`SKILL.md`](SKILL.md) | [`AGENTS.md`](AGENTS.md) | [`ROUTING.md`](ROUTING.md) | [`index.json`](index.json).
