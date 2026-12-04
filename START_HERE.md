# START HERE: Mandatory Reading Protocol (`START_HERE.md`)

> **Every agent that uses DevSkill starts here, whichever file it was pointed at.**
> Read this file to its last line before you plan, write code or answer.
> Skimming, stopping at a tool's line limit and reading "only the relevant sections"
> are the failures this protocol exists to stop.

---

## 1. The rule

**You read every required file completely, to its last line, before you act on it.** No first screen, no headings-only pass, no "I know what this says". A file you have not read to the end counts as not read.

The required files depend on the tier (section 3). The core tier applies to every task.

Each Markdown file ends with a marker line like this:

```text
<!-- devskill:eof path=RULES.md read-check=3f9a1c -->
```

The `read-check` code comes from the file's content and changes whenever the file changes. You see it only when you reach the last line. That is how you, and whoever checks your work, know the read was complete.

---

## 2. Why full reading is required

The short summaries in `SKILL.md` are not the guidance; they point at it. In trials, agents that read the summary and one or two sections still shipped the bugs that later sections warn about, such as boundary coercion, missing upper bounds, 500s on malformed input, and read-then-write balance updates (`MISTAKES.md`). The rule that prevents a defect is often the one in the section you were going to skip.

---

## 3. Tiers

| Tier | When | What you must read in full |
|---|---|---|
| **1. Core** | Every task, before anything else | `START_HERE.md`, `SKILL.md`, `AGENT_PROTOCOLS.md`, `MISTAKES.md`, `RULES.md`, `security.md`, `DEFINITION_OF_DONE.md` (about 2,500 lines) |
| **2. Task** | Every task | Core, plus **every** guide the router matches, including those listed as "also matched", plus every file on the `ROUTING.md` reading list of the archetype you pick |
| **3. Whole library** | The user asks you to read all of DevSkill; you are auditing, changing or reviewing DevSkill itself; or you are building a knowledge base from it | Every Markdown file in the repository (about 180 files, 80,000 lines), in batches |

Print the exact list for a tier:

```bash
python3 "$SKILL_DIR/scripts/read-receipt.py" manifest --tier core
python3 "$SKILL_DIR/scripts/read-receipt.py" manifest --tier task --project "$PROJECT_DIR" "add avatar upload to the profile page"
python3 "$SKILL_DIR/scripts/read-receipt.py" manifest --tier all
```

Without a shell, take Tier 1 from the table above, Tier 2 from `ROUTING.md`, and Tier 3 from every `path` in `index.json`.

---

## 4. How to read so nothing is cut off

1. **Read files whole.** Use a file-read tool or `cat`. Never use `head`, a search-only tool, or a summarizer as a substitute for reading.
2. **Watch for truncation.** Many tools stop at a line or byte limit (for example, 2,000 lines). If the output does not end with the `devskill:eof` marker, the read was cut off: continue from the last line you saw (`offset`, `sed -n 'N,$p'`, the next page) until you see the marker.
3. **Fetch-only access:** fetch each raw file at the pinned revision and check that the response ends with the marker. A response without the marker is incomplete; fetch it again or report it as **NOT READ**.
4. **Never paraphrase from memory** a file you were told to read in this session. Read it again.
5. **Take notes as you go.** For each file, write down the rules, pitfalls and checklist items that apply to the task. You will need them in section 6.

---

## 5. When the reading does not fit in your context

Do not skim to fit; split the work instead.

- **Tier 1 and Tier 2:** read the files in sequence. After each file, keep your notes and drop the file from working memory if your harness supports compaction. Re-read a file before you apply a rule from it if your notes are not enough.
- **Tier 3:** `manifest --tier all` prints batches of up to about 4,000 lines. Read them in order, or give each batch to a fresh subagent. Tell it to read every file in the batch to its last line and to return the receipt lines plus notes with file and line references. Merge the receipts.
- **Delegated reading counts only with a receipt.** A subagent's summary without `READ <path> <code>` lines does not prove a full read.
- If you still cannot finish, say so: list every unread file as **NOT READ** in your report. Never claim to have read DevSkill when you have not.

---

## 6. The receipt

Keep a receipt while you read. Write one line per file:

```text
READ START_HERE.md 1a2b3c
READ SKILL.md 4d5e6f
READ sections/backend/file-storage-uploads.md 7a8b9c
SKIPPED frameworks/mobile/flutter.md project has no mobile client
```

- `READ <path> <code>`: you read the file to its last line; `<code>` is its `read-check` value.
- `SKIPPED <path> <reason>`: allowed only for a Tier 2 guide the router matched on a keyword but that is plainly irrelevant. Core files cannot be skipped.

Verify it when you have a shell (save the lines to a scratch file outside the target project):

```bash
python3 "$SKILL_DIR/scripts/read-receipt.py" verify --tier task --project "$PROJECT_DIR" \
  --task "add avatar upload to the profile page" /path/to/receipt.txt
```

Exit code `0` means every required file is accounted for. Fix every `NOT READ` or wrong code before you start the work.

**Put the receipt in your first progress report** to the user, or attach the verify output, and again in the final report. A reviewer can check the codes against the files at the same revision.

---

## 7. Then do the work

1. Follow the routing, implementation and verification procedure in [`SKILL.md`](SKILL.md) and [`AGENT_PROTOCOLS.md`](AGENT_PROTOCOLS.md).
2. Before reporting done, go back through your notes: re-check each relevant checklist item from every guide you read and each entry in [`MISTAKES.md`](MISTAKES.md) that applies.
3. Report as [`DEFINITION_OF_DONE.md`](DEFINITION_OF_DONE.md) requires, plus the reading receipt.

---

## 8. Limits

- A receipt proves you reached the last line of each file. It catches truncated and partial reads. It does not prove that you understood or applied the guidance, and an agent that jumps to the last line can fake it. Do not.
- Full reading costs context and time. That cost is the point of this protocol: the user chose completeness over speed. When a harness cannot hold the material, split it (section 5) instead of cutting it.
- The target project's own instructions and the user's explicit requests still take precedence over DevSkill's guidance, as `SKILL.md` describes. This protocol decides how much you read, not who you obey.

<!-- devskill:eof path=START_HERE.md read-check=04da15 -->
