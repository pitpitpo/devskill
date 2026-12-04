# 🛡️ Zero-Missed-Requirements, Context Engineering & Long-Horizon Completeness (`agents/zero-missed-requirements.md`)

> **Standard Identifier**: `AGENT-ZERO-OMISSION-001`  
> **Status**: Mandatory / Non-Negotiable Core Protocol for Multi-Requirement & Complex Tasks  
> **Research Foundations**: Work on context retrieval and specification compliance, including Liu et al. [*Lost in the Middle*](https://arxiv.org/abs/2307.03172), Wang & Zhang [*SatisFix*](https://arxiv.org/abs/2611.16289), and He et al. [*SWE-Gate*](https://arxiv.org/abs/2609.04167). These studies motivate traceability and evaluation; they do not prove that this ledger guarantees complete requirements or improve every model.
> **Governing Rules**: **R-001**, **R-004**, **R-181**, **R-248**, **R-261**, **R-262**, **R-263**, **R-264**, **R-265**, **R-266**  
> **Traceability Helper**: [`scripts/req-ledger.py`](../scripts/req-ledger.py); it does not execute commands or independently authenticate evidence.
> **Last Updated**: 2026-11-20

---

## 1. Core Philosophy & Golden Rule

> **Golden Rule**: *For complex work, record the requirements you have identified in a ledger, keep open constraints visible, and compare the final diff against that list. The ledger can block completion while listed items lack a passing attestation, but it cannot guarantee that the list is complete or that supplied evidence is truthful.*

---

## 2. Empirical Root Causes: Why AI Agents Drop Requirements

Research on long-context retrieval and coding-agent instruction following reports failure modes that motivate explicit requirement tracking. Effects vary across tasks, models, and harnesses; this guide presents mitigations, not guarantees:

| Failure Mode | Mechanism | How It Manifests in Coding Tasks |
|---|---|---|
| **1. Context Rot & Attention Dilution** | Retrieval and instruction-following can vary with context length, task structure, and distractors. There is no universal token threshold for every model or task. | Earlier constraints may become harder to retrieve as files and logs accumulate, so keeping a concise external checklist can help. |
| **2. Lost in the Middle (U-Shaped Attention)** | Liu et al. report position-sensitive retrieval effects in tested long-context models and tasks; magnitude varies by setup. | Important constraints buried in long context may be missed; place critical requirements where they are easy to re-check. |
| **3. Multi-Constraint Handling** | More constraints create more opportunities for trade-offs and omissions; no fixed failure threshold applies across models and tasks. | A checklist can make explicitly captured constraints easier to review, but does not guarantee complete extraction or compliance. |
| **4. Happy-Path-Only Verification** | A narrow test suite may pass while untested behavior remains incorrect, regardless of whether a model or person wrote the code. | Error handling, empty states, permissions, migrations, and secondary requirements need explicit checks when in scope. |
| **5. Checklist Drift** | Informal notes can be edited, merged, or overlooked during long tasks. | Keep acceptance criteria explicit and review changes to them; a hash alone is not an access-control or signature mechanism. |
| **6. Self-Evaluation Bias & Context Poisoning** | A builder reviewing its own work may miss constraints, especially without independent checks. | In SWE-Gate's specific benchmark, 221 of 644 repairs that passed functional tests failed review-constraint tests (34.3%); this is not a universal rate for all coding agents or projects. |
| **7. Specification Satisficing (`SatisFix`)** | Wang & Zhang describe cases where coding agents consider a compliant option and then select a weaker alternative; their reported results are bounded to their benchmark setups. | Agents can silently trade off a requirement; use explicit deviation review and independent tests as aids, not guarantees. |

---

## 3. The 6-Layer Anti-Omission Architecture

```
[Complex User Brief / Spec]
            │
            ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ LAYER 1: ATOMIC DECOMPOSITION & FROZEN JSON LEDGER (R-261)               │
│ Record identified explicit, edge-case & NEGATIVE ("MUST NOT")          │
│ requirements in a JSON ledger (`passes: false`).                         │
│ `freeze` stores a SHA-256 digest; it detects drift only while the        │
│ recorded digest is trusted (it is not a signature or access control).    │
└────────────────────────────────────┬─────────────────────────────────────┘
                                     │
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ LAYER 2: SINGLE-SLICE INCREMENTAL EXECUTION (R-262)                      │
│ Implement ONE cohesive requirement (or small tightly-coupled slice) at   │
│ a time. Never attempt to one-shot 15 requirements in a single pass.      │
└────────────────────────────────────┬─────────────────────────────────────┘
                                     │
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ LAYER 3: ATTENTION RECITATION & CONTEXT HYGIENE (R-263)                  │
│ Every milestone (5–8 tool calls), run `req-ledger.py recite` to pull     │
│ open NEGATIVE constraints + next `REQ-*` into the recency window.        │
│ Offload giant logs to disk; delegate research to isolated subagents.     │
└────────────────────────────────────┬─────────────────────────────────────┘
                                     │
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ LAYER 4: PROOF-BOUND DEFAULT-FAIL TRANSITIONS (R-264)                    │
│ `verify` records a command, exit code, and evidence string supplied by  │
│ the operator. It does not run the command or authenticate the evidence.  │
└────────────────────────────────────┬─────────────────────────────────────┘
                                     │
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ LAYER 5: FRESH-CONTEXT READ-ONLY EVALUATOR AUDIT (R-265)                 │
│ Independent critic (fresh context, zero write tools) compares every      │
│ `REQ-001..REQ-NNN` against `git diff` + test logs (Spec before Quality). │
└────────────────────────────────────┬─────────────────────────────────────┘
                                     │
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ LAYER 6: MECHANICAL FAIL-CLOSED COMPLETION GATE (`req-ledger.py gate`)   │
│ Exits 0 if the stored hash matches and every required row has a passing │
│ attestation. It cannot prove list completeness or evidence truth.       │
│ Hook/CI integration is optional and is not included in this repository.  │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## 4. Operational Protocol: Using `scripts/req-ledger.py`

Whenever a task contains **≥ 4 distinct requirements**, spans **multiple files/subsystems**, or contains **strict negative constraints** ("do not touch X", "must preserve Y"), execute this workflow before editing code:

### Step 1 — Extract & Freeze the Atomic Requirement Contract
Classify every requirement into one of four explicit types so edge cases and negative rules can never hide inside vague paragraphs:
- `functional`: Core user-facing or API behavior required.
- `negative`: Explicit prohibitions ("MUST NOT break X", "never store Y in localStorage", "do not add web server"). **Always highlighted first during recitation.**
- `edge_case`: Boundary inputs, empty states, concurrency races, failure/retry paths, null/Unicode/overflow handling.
- `non_functional`: Performance budgets, security/AuthZ/tenant isolation, WCAG 2.2 AA accessibility, migrations, backward compatibility.

```bash
# 1. Initialize ledger
python3 scripts/req-ledger.py init .devskill/requirements.json --title "Billing Webhook Idempotency & Refunds"

# 2. Add atomic requirements (every item starts with passes: false)
python3 scripts/req-ledger.py add .devskill/requirements.json \
  --id REQ-001 --category api --type functional \
  --description "Verify Stripe HMAC-SHA256 webhook signature on raw request body" \
  --criteria "Invalid or missing Stripe-Signature header returns HTTP 400 and performs zero DB writes"

python3 scripts/req-ledger.py add .devskill/requirements.json \
  --id REQ-002 --category security --type negative --protected \
  --description "MUST NOT log raw webhook payloads containing customer PII or secret headers" \
  --criteria "Log scan on webhook test run shows zero email/card/signature substrings"

python3 scripts/req-ledger.py add .devskill/requirements.json \
  --id REQ-003 --category reliability --type edge_case \
  --description "Duplicate webhook delivery with identical event.id is idempotent" \
  --criteria "Second POST with same event.id returns 200 OK without creating duplicate ledger rows"

# 3. Freeze spec (stores a SHA-256 digest of requirement fields)
python3 scripts/req-ledger.py freeze .devskill/requirements.json
```

> **Living Spec & Protected Blocks**: In Git-versioned specification files (`spec.md` / `plan.md`), wrap non-negotiable security, compliance, and scope exclusions (`DO NOT MODIFY` paths) inside `<!-- BEGIN USER-SPECIFIED --> ... <!-- END USER-SPECIFIED -->` fences and mark corresponding ledger items with `--protected`. Never allow autonomous refinement loops to overwrite protected blocks.  
> **Hash Integrity Note**: Editing requirement fields without updating `spec_hash` causes the gate to report a mismatch. The digest is stored in the same editable JSON file, so this is not adversarial tamper protection; use version control or an independently protected signature if that threat matters. For explicit scope changes, use `--amend --reason "<user directive>"` to record an amendment.

### Step 2 — Recite at Milestones (Attention Aid)
```bash
python3 scripts/req-ledger.py recite .devskill/requirements.json
```
This prints a status summary and the next open items for the operator or agent to review. The tool does not insert text into a model's context window:
1. Progress summary (for example, `1/8 required verified`).
2. **Open `negative` constraints** (prioritized for review; recitation cannot guarantee they will be followed).
3. The **next open requirement** with its recorded acceptance criteria.

### Step 3 — Bind Concrete Execution Proof (Default-FAIL Contract)
```bash
python3 scripts/req-ledger.py verify .devskill/requirements.json \
  --id REQ-001 \
  --files "src/webhooks/stripe.ts,tests/webhooks/stripe.test.ts" \
  --command "npx vitest run tests/webhooks/stripe.test.ts" \
  --exit-code 0 \
  --evidence "4/4 tests passed: valid signature accepted (200), tampered/missing rejected (400), 0 DB inserts"
```
If `--exit-code` is non-zero or `--evidence` is empty, `req-ledger.py` rejects the transition. The tool records the supplied exit code/evidence but does not run the command or validate the evidence; the operator must verify it independently.

### Step 4 — Deviation Review, Independent Audit, and Completion Attestation
Before claiming completion:
1. **Review Possible Specification Satisficing (`R-266`, `SatisFix`)**: Generate the structured audit prompt (`python3 scripts/req-ledger.py audit-prompt .devskill/requirements.json`) and review known deviations, simplifications, and edge cases against the frozen list. This can surface omissions but cannot prove none remain.
2. **Independent Read-Only Review (`R-248`, `R-265`)**: When a separate reviewer is available, compare the identified ledger items against `git diff` and actual test output. A fresh reviewer may catch issues; this process is not supplied or enforced by the ledger script.
3. **Run the Completion Attestation Gate (`R-264`)**:
```bash
python3 scripts/req-ledger.py gate .devskill/requirements.json --require-frozen
```
- **Exit Code `0`**: The stored hash matches and every non-optional ledger row has `passes: true` plus non-empty command/evidence fields and `exit_code == 0`. This does not prove the list is complete or that evidence is truthful.
- **Exit Code `1`**: Reports missing/unverified ledger rows or a hash mismatch; do not claim completion while required listed items remain open.

---

## 5. Context Engineering Hygiene (Reducing Retrieval Burden)

Loading large amounts of unrelated material can make task-relevant details harder to retrieve. These practices are intended to reduce context overhead; their effects vary across models and tasks:

1. **Mandatory DevSkill Reading & Retrieval-Based Spec Ingestion**: Read the DevSkill core tier and every routed guide in full per [`START_HERE.md`](../START_HERE.md), keeping notes per file, plus `.devskill/requirements.json`. Unrelated DevSkill guides are not loaded unless the user asks for a whole-library read. For large target-project specs, retrieve targeted sections on demand instead of monolithic prompt stuffing; avoid dense vector-store RAG over source code (Weller et al. sphere-packing recall limits)—prefer live `ripgrep`/AST/LSP queries.
2. **Stable Prefixes & Deferred Schemas**: Keep system prompts and tool definitions stable when practical; use deferred on-demand tool-schema loading where supported. Benefits depend on the model and harness.
3. **Structural Compaction & Durable Notes**: Redirect verbose logs to temporary files and inspect targeted excerpts. Summarize the current goal, verified facts, open requirements, and next steps within the target model's context budget; avoid assuming a universal token threshold.
4. **Subagent Isolation for Noisy Exploration**: Delegate broad codebase searches, log forensics, or interactive debugging (`Debug2Fix`) to read-only isolated subagents with fresh context windows that return compact structured digests (exact file paths, line numbers, verified facts).
5. **Keep Errors in Trace, Strip Failed Edits**: Leave tool error messages in conversation history so the model avoids repeating failed paths (Manus principle), but strip 100% of abandoned speculative code edits from `git diff` (`R-246`).
6. **Session Handoff**: For multi-session tasks, update the ledger and record verified changes before pausing so a later session can inspect recent history and recite open items. This reduces context loss but does not eliminate it.

---

## 6. Anti-Patterns & Remediations

| Anti-Pattern | Failure Mechanism | Remediated Standard |
|---|---|---|
| **Keeping many requirements only in chat** | Important items may be overlooked during a long task | Record identified requirements in `.devskill/requirements.json` and freeze the list |
| **Editing requirement fields after freeze** | Untracked changes can obscure scope drift | The gate detects a digest mismatch unless the stored digest is also changed; use version control or protected signatures for stronger integrity |
| **Dumping 2,000-line test logs into context** | Context rot buries negative constraints | Save raw log to file; inspect only failing lines + summary |
| **Marking done after happy-path passes** | Premature completion / self-evaluation bias | Explicit `edge_case` + `negative` REQ entries + fresh-context read-only audit + `req-ledger.py gate` |
| **Skimming required DevSkill guides, or stopping at a tool's line limit** | The rule that prevents the defect sits in the unread part | Read every required file to its `devskill:eof` marker and verify the receipt ([`START_HERE.md`](../START_HERE.md)) |

---

## 7. Verification Checklist

- [ ] Requirements identified during review, including relevant edge cases and negative constraints, are recorded in `.devskill/requirements.json` with unique `REQ-NNN` IDs. The ledger cannot prove that none were omitted.
- [ ] Specification frozen (`req-ledger.py freeze`) before implementation begins; any scope change recorded via audited `--amend`.
- [ ] `req-ledger.py recite` executed at milestone boundaries so open negative constraints stay in active attention.
- [ ] Each claimed-passing ledger row has a command, files, `exit_code == 0`, and evidence recorded with `req-ledger.py verify`; independently inspect that the command ran and evidence is accurate.
- [ ] Objective-aligned deviation elicitation (`req-ledger.py audit-prompt`) executed to catch rationalized shortcuts (`SatisFix`, `R-266`).
- [ ] Independent read-only diff-vs-ledger audit performed (Spec Compliance before Code Quality, `R-248`, `R-265`).
- [ ] `python3 scripts/req-ledger.py gate .devskill/requirements.json --require-frozen` exits with **Exit Code `0`**.

---

*See also*: [`agents/agentic-sdlc-harness-architecture.md`](agentic-sdlc-harness-architecture.md), [`agents/unified-agent-stacks.md`](unified-agent-stacks.md), [`agents/code-forensics-interrogation.md`](code-forensics-interrogation.md), [`scripts/req-ledger.py`](../scripts/req-ledger.py), and [`scaffolding/configs/.claude-settings.json`](../scaffolding/configs/.claude-settings.json) (`Stop` hook enforcement).

<!-- devskill:eof path=agents/zero-missed-requirements.md read-check=2bd6fa -->
