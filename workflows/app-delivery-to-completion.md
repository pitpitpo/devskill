# Building an App to Completion (`workflows/app-delivery-to-completion.md`)

> **Use when:** the user asks for a whole application, service, tool or substantial feature set, not a single edit.
> **Goal:** an app that a stranger can clone, install, run and use for every requested feature, with real data flows, tests, and honest documentation. Not a scaffold, not a demo with fake data, not "the core is done, you can add the rest".
> **Related:** [`START_HERE.md`](../START_HERE.md) Part V (definitions of done, stop rules), [`FIELD_MANUAL.md`](../FIELD_MANUAL.md) S22 and S25, [`spec-driven-development.md`](spec-driven-development.md), [`context-engineering-prp.md`](context-engineering-prp.md), [`session-handoff.md`](session-handoff.md), [`../agents/zero-missed-requirements.md`](../agents/zero-missed-requirements.md), [`../scaffolding/README.md`](../scaffolding/README.md).

---

## 1. Golden rules

1. **Completion is defined before building starts**: a feature list with acceptance criteria, frozen in a ledger. Done means every item is verified, not that the code compiles.
2. **Vertical slices, not layers.** Build one feature end to end (UI → API → data → test) before starting the next, so something works at every point and nothing is half-built at the end.
3. **Real from the first slice**: real database, real auth, real validation. No mock data in application paths, no hardcoded users, no "TODO: connect backend".
4. **Every slice ends green**: it runs, its tests pass, it is committed.
5. **You do not stop at "it compiles", "the scaffold is ready" or "the main feature works".** You stop when the completion gate (section 7) passes or an allowed stop reason applies ([`START_HERE.md`](../START_HERE.md) Part V).
6. **The fresh-clone test is the final judge.** If a new checkout cannot be installed and run by following the README, the app is not done.

---

## 2. Phase 1: Define the app

1. Turn the request into a short spec ([`spec-driven-development.md`](spec-driven-development.md)): users, problems, the feature list, non-goals, constraints (platform, hosting, budget, data sensitivity).
2. For each feature, acceptance criteria in *given / when / then* form, including failure paths (FIELD_MANUAL S1).
3. Add the **non-feature requirements every real app needs** (section 4) as ledger items. They are as mandatory as features.
4. Ask only the questions whose answers change the architecture or scope (platform, auth model, data storage, hosting, payments). Default the rest and record the defaults.
5. Freeze the ledger:
   ```bash
   L=.devskill/requirements.json
   python3 "$SKILL_DIR/scripts/req-ledger.py" init "$L" --title "Invoicing app"
   python3 "$SKILL_DIR/scripts/req-ledger.py" add "$L" --id REQ-004 --category invoices \
     --description "Create, list and delete invoices" \
     --criteria "Given a signed-in user, creating an invoice shows it in the list; deleting removes it; another user's invoice returns 404"
   python3 "$SKILL_DIR/scripts/req-ledger.py" freeze "$L"
   ```
   (Keep `.devskill/` out of the user's commits unless they want it: add it to `.git/info/exclude`.)

---

## 3. Phase 2: Choose the stack and scaffold

1. Use the user's stated stack; otherwise choose with [`decisions.md`](../decisions.md), favoring boring, well-documented tools the user can maintain.
2. Look up current stable versions live (R-282); scaffold with the official generator where one exists.
3. From the first commit, set up: formatter, linter, type checker, test runner, a `README.md` with run instructions, `.gitignore`, `.env.example` (names only, no secrets), and one command each for dev, test and build (`make`, `just`, `package.json` scripts or the ecosystem's equivalent).
4. Set up CI that runs lint, types, tests and build on every push, if the user wants a hosted repository.
5. Commit: "chore: scaffold <app> with lint, types, tests and CI".

---

## 4. Requirements every real app has

Add each that applies to the ledger. Skipping one needs a reason in the report.

| Area | Requirement |
|---|---|
| Configuration | All config from environment or config files; documented in `.env.example`; app refuses to start with a clear message when required config is missing |
| Secrets | Never in the repo; loaded from env or a secret manager |
| Data | Schema managed by migrations; seed script for development data, clearly separated from production paths |
| Auth | If users exist: secure sign-up/sign-in (or an identity provider), password hashing with Argon2id/bcrypt, session or token expiry, per-object authorization |
| Validation | Every input validated with strict schemas (S6) |
| Errors | User-facing error states (UI shows a helpful message, not a blank screen); API returns structured errors; no stack traces to users |
| Empty and loading states | Every list and screen handles no data, loading and failure |
| Logging and health | Structured logs; a health endpoint for services |
| Security headers / CORS | Set deliberately for web apps |
| Accessibility | Keyboard navigation, labels, contrast for UI ([`sections/frontend/accessibility.md`](../sections/frontend/accessibility.md)) |
| Responsiveness | Usable at phone width for web UIs |
| Tests | Unit tests for logic, integration tests for data and API, at least one end-to-end test per critical user journey |
| Docs | README: what it is, requirements, setup, configuration, run, test, deploy, known limitations |
| Deployment | A documented way to run it in production (container, platform config) if the user wants it deployed |

---

## 5. Phase 3: Build in vertical slices

For each feature, in priority order:

1. Re-read its acceptance criteria and the ledger's negative constraints.
2. Write the first acceptance test (it fails).
3. Build the slice through every layer it needs: schema and migration → data access → domain logic → API → UI.
4. Add edge and failure tests (S5).
5. Run the app and exercise the feature by hand (S14), including one failure path.
6. Run the full check set; fix everything red.
7. Mark the ledger item verified with evidence:
   ```bash
   python3 "$SKILL_DIR/scripts/req-ledger.py" verify .devskill/requirements.json --id REQ-004 \
     --command "pnpm test -- invoices" --exit-code 0 --evidence "12 passed; manual: create/list/delete invoice"
   ```
8. Commit the slice: `feat(invoices): create, list and delete invoices`.
9. Every three to five slices, or before context runs low, recite the ledger and update the handoff note ([`session-handoff.md`](session-handoff.md)).

When a slice is blocked (missing credential, unclear requirement), record the blocker, ask if it needs the user, and **continue with the next unblocked slice**. Blocked items do not stop the whole build.

---

## 6. Phase 4: Harden and polish

After all slices:

1. Walk every screen and endpoint as a new user would, start to finish, including error paths. Fix what feels broken or confusing.
2. Run the section 4 table again; close the gaps.
3. Security pass: the eight questions of FIELD_MANUAL S10 for every endpoint; dependency audit.
4. Performance sanity: no N+1 queries on list pages; pagination on unbounded lists; reasonable bundle size for web.
5. Remove leftover scaffolding: example pages, unused components, placeholder text, default favicons and titles.
6. Update the README to match reality, including known limitations.

---

## 7. Phase 5: The completion gate

All must hold. Record the evidence for each in the final report.

1. **Ledger gate**: `python3 "$SKILL_DIR/scripts/req-ledger.py" gate .devskill/requirements.json --require-frozen` exits 0 (every requirement verified or explicitly waived by the user).
2. **Checks**: lint, types, unit, integration and end-to-end tests, and the production build all exit 0.
3. **Fresh-clone test**: in a new temporary directory, clone the repository (or copy without ignored files), follow only the README, and confirm that install, migrate, seed, run and test all work.
   ```bash
   tmp="$(mktemp -d)" && git clone "$PWD" "$tmp/app" && cd "$tmp/app"
   # follow README steps exactly; note every step that is missing or wrong, fix the README, repeat
   ```
4. **Journey test**: every feature in the spec exercised in the running app, at least one failure path each.
5. **No placeholders**: `rg -n "TODO|FIXME|XXX|lorem ipsum|placeholder|mock" --glob '!**/test*/**'` shows nothing in application paths (review each hit; some are legitimate words).
6. **Clean state**: no stray processes, containers or temp files left running; the working tree is committed.
7. **Done gate**: if the project uses [`scripts/done-gate.py`](../scripts/done-gate.py), it passes.

---

## 8. Common pitfalls

| Pitfall | Do instead |
|---|---|
| Scaffold, then "the rest is straightforward" | Build every feature as a vertical slice until the ledger is green |
| UI wired to hardcoded arrays | Real API and database from slice one; seed data through a seed script |
| Auth "to be added later" | Auth in the first slice that needs a user |
| Everything in one giant commit at the end | One commit per green slice |
| README written from memory | README verified by the fresh-clone test |
| Stopping when context runs low | Handoff note and ledger update, then continue in a fresh session |
| Blocked on one feature, so stopping everything | Record the blocker, ask, continue with the other slices |

---

## 9. Checklist

- [ ] Spec and ledger frozen, including the real-app requirements from section 4.
- [ ] Every feature built as a vertical slice, each with passing tests and manual verification evidence.
- [ ] No mock data, placeholders or scaffold leftovers in application paths.
- [ ] All checks and the production build pass.
- [ ] Fresh-clone test passes by following only the README.
- [ ] Ledger gate passes; every waived item was waived by the user.
- [ ] Final report lists each feature with its evidence, known limitations and the next decision for the user.

<!-- devskill:eof path=workflows/app-delivery-to-completion.md read-check=afa66f -->
