# 🔧 Dependency Upgrades, Patch SLAs & Runtime Lifecycle Maintenance

> **Standard Identifier**: `WF-DEPENDENCY-UPGRADE-001`  
> **Status**: Active / Production Standard  
> **Target Audience**: All Engineers, Platform & Security Teams, AI Coding Agents performing upgrades  
> **Classification**: Level 4 Workflow Standard  
> **Governing Rules**: **R-117**, **R-118**, **R-120**, **R-121**, **R-123**, **R-128**, **R-281**, **R-282**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Upgrade continuously in small, reversible steps. A dependency that is one minor version behind is a routine pull request; one that is three majors behind is a project. Never assume which version is current — look it up.*

Upgrade cost is not linear in time skipped. Each skipped release adds its own breaking changes, and they interact; the debugging surface of a three-major jump is the product of the changes, not the sum. Staying close to current also keeps the security-patch path short: a fix released for the current major is one bump away instead of being blocked behind a migration.

Three principles:

1. **Small and frequent beats large and rare.** Automate the routine so humans only handle what needs judgment.
2. **Evidence before version numbers.** Read the manifest and lockfile to learn what the project uses; query the registry to learn what is current; read the changelog to learn what changed (R-281, R-282). Model memory and blog posts are not sources for "latest".
3. **Every upgrade is a deploy.** It goes through the same tests, canary and rollback path as a feature.

---

## 2. Upgrade Cadence

| Cadence | Activity | Owner | Output |
| :--- | :--- | :--- | :--- |
| **Continuous** | Vulnerability alerts opened as PRs outside any schedule | Bot + on-call/owning team | Patch PR within the SLA in §6 |
| **Weekly** | Grouped patch/minor PRs; automerge where policy allows | Bot + reviewer rotation | Merged or explicitly deferred with a reason |
| **Monthly** | Lockfile maintenance (refresh transitive versions); container base-image digest refresh | Bot | One PR per ecosystem |
| **Quarterly** | Review open major upgrades, deprecated/unmaintained dependencies, runtime EOL calendar | Tech lead | Prioritized upgrade tickets with dates |
| **Per runtime LTS release** | Plan adoption of the new LTS; test matrix adds it | Platform team | Migration scheduled before the old line's EOL |

The specific intervals are starting points. The invariant is that no category is left to "when someone notices".

### Upgrade Type Decision Table

| Update | Risk | Default handling |
| :--- | :--- | :--- |
| Patch, mature library (`>=1.0`) | Low | Group; automerge after CI and a release-age delay |
| Minor, mature library | Low–medium | Group; automerge for dev dependencies, review for runtime dependencies |
| Any bump of a `0.x` library | Medium–high | SemVer permits breaking changes in any `0.x` release; treat a `0.x` minor like a major |
| Major | High | Individual PR, changelog read, follows §5 playbook |
| Runtime / language version | High | Planned work item; CI matrix first |
| Framework major (web framework, ORM, build tool) | High | Project with branch-by-abstraction or codemods (§5) |
| Transitive-only (lockfile) | Low–medium | Monthly lockfile maintenance PR, full test suite |
| Security fix, any size | Driven by severity | Immediate PR; SLA in §6; never batched with unrelated updates |

---

## 3. Automated Update Bots: Grouping & Automerge Policy

Without grouping, bots produce more PRs than a team reviews, the PRs go stale and the automation is quietly ignored. Without a release-age delay, automerge pulls in a release minutes after publication — before the community has had any chance to notice a compromised or broken version. A delay of a few days is a common mitigation, traded off against slower pickup of legitimate fixes; security updates bypass the delay.

Option names below match the tools at the time of writing; both tools rename options between majors, so validate against current documentation and the tool's config validator.

### 3.1 Renovate-Style Configuration

```json
{
  "$schema": "https://docs.renovatebot.com/renovate-schema.json",
  "extends": ["config:recommended"],
  "timezone": "Etc/UTC",
  "schedule": ["before 6am on monday"],
  "minimumReleaseAge": "3 days",
  "prConcurrentLimit": 10,
  "dependencyDashboard": true,
  "rangeStrategy": "pin",
  "lockFileMaintenance": {
    "enabled": true,
    "schedule": ["before 6am on the first day of the month"]
  },
  "vulnerabilityAlerts": {
    "labels": ["security"],
    "schedule": ["at any time"],
    "minimumReleaseAge": null
  },
  "packageRules": [
    {
      "description": "Dev tooling: group and automerge patch/minor",
      "matchDepTypes": ["devDependencies"],
      "matchUpdateTypes": ["patch", "minor"],
      "matchCurrentVersion": "!/^0\\./",
      "groupName": "dev dependencies (non-major)",
      "automerge": true
    },
    {
      "description": "Runtime dependencies: group patch, automerge; minor needs review",
      "matchDepTypes": ["dependencies"],
      "matchUpdateTypes": ["patch"],
      "matchCurrentVersion": "!/^0\\./",
      "groupName": "runtime dependencies (patch)",
      "automerge": true
    },
    {
      "description": "Packages that must move together",
      "matchPackageNames": ["react", "react-dom", "@types/react", "@types/react-dom"],
      "groupName": "react"
    },
    {
      "description": "Majors: one PR each, never automerged",
      "matchUpdateTypes": ["major"],
      "automerge": false,
      "labels": ["upgrade:major"]
    }
  ]
}
```

### 3.2 Dependabot-Style Configuration

```yaml
# .github/dependabot.yml
version: 2
updates:
  - package-ecosystem: npm
    directory: "/"
    schedule:
      interval: weekly
      day: monday
    open-pull-requests-limit: 10
    groups:
      dev-non-major:
        dependency-type: development
        update-types: [minor, patch]
      runtime-patch:
        dependency-type: production
        update-types: [patch]
    labels: [dependencies]

  - package-ecosystem: github-actions
    directory: "/"
    schedule:
      interval: weekly
    groups:
      actions:
        patterns: ["*"]

  - package-ecosystem: docker
    directory: "/"
    schedule:
      interval: weekly
```

### 3.3 Automerge Policy

Automerge is acceptable only when **all** of these hold:

| Condition | Why |
| :--- | :--- |
| Required CI checks pass on the PR (tests, type check, build, SCA scan) | The test suite is the reviewer; if you do not trust it for this, fix the suite first |
| Update type is in the allowed set (see §2 table) | Majors and `0.x` bumps need a human reading the changelog |
| Release is older than the configured minimum age | Reduces exposure to freshly published malicious or broken releases |
| The package is not on a deny list | Auth, crypto, payment, ORM/migration and build-toolchain packages get human review regardless of bump size |
| Branch protection applies to the bot | The bot merges through the same gate as humans; it does not hold a bypass |
| Deployment has automated canary analysis or fast rollback | An automerged PR that reaches production needs an automated brake |

If the test suite cannot be trusted to catch a broken patch release, do not automerge runtime dependencies; group them into one weekly PR that a human smoke-tests.

---

## 4. Reading Changelogs & Verifying Current Stable Versions

### 4.1 Verification Order (R-282)

1. **Manifest and lockfile first**: what does this repository actually use, and what constraints (engines, peer dependencies, toolchain files) does it declare?
2. **Registry second**: what is the current stable release and which lines are still supported?
3. **Upstream notes third**: release notes, migration guide, changelog for every version between current and target.
4. **Decide**, then pin the exact resolved version in the lockfile.

```bash
# What the project uses today
npm ls --depth=0
npm outdated || true                 # exits non-zero when anything is outdated

# What the registry says is current (do not rely on memory)
npm view react version
npm view react dist-tags --json
npm view react time --json | tail -n 5

python -m pip index versions django  # or: uv pip compile / poetry show --outdated
cargo info serde
go list -m -versions golang.org/x/net
go list -m -u all

# Upstream release metadata
REPO="OWNER/REPO"
gh api "repos/${REPO}/releases/latest" --jq '.tag_name + "  " + .published_at'

# Why is this transitive dependency here, and who constrains it?
npm explain semver
```

Some of these subcommands are recent or flagged experimental in their tools; if one is missing, check the installed tool version rather than concluding the package does not exist.

### 4.2 What to Look For in a Changelog

Read every entry between the installed and target versions, not only the target's.

| Signal | Action |
| :--- | :--- |
| "BREAKING", "Removed", "Renamed", "no longer" | Search the codebase for each affected API before bumping |
| Raised minimum runtime/engine/peer version | Confirm CI, production images and other dependencies satisfy it |
| Changed defaults (timeouts, strictness, TLS, serialization) | These compile fine and fail at runtime; add or locate a test that exercises the default |
| "Deprecated" | Record it in the deprecation register (§8) even if nothing breaks yet |
| Security fix reference (CVE/GHSA id) | Check whether the vulnerable code path is reachable; this sets urgency |
| New transitive dependencies or install scripts | Review them; new install-time code execution is a supply-chain change |
| License change | Route to whoever owns license policy before merging |
| No changelog at all | Read the commit diff between the two tags; treat the bump as higher risk |

A major version does not guarantee breakage for you, and a patch version does not guarantee safety. SemVer is the maintainer's claim; your test suite is the verification.

### 4.3 Rules for Agents

- Do not write a version number into a manifest, Dockerfile or CI file from memory. Resolve it with a command and quote the command output in the PR description.
- Do not upgrade beyond the task's scope: a bug-fix task does not include opportunistic bumps (see [`../agents/poteto-discipline.md`](../agents/poteto-discipline.md)).
- If the registry cannot be reached, say so and keep the existing pinned version; do not guess.
- Pre-release tags (`next`, `beta`, `rc`, `canary`) are not "latest stable" unless the project already tracks them.

---

## 5. Major-Upgrade Playbook

```
 1. Assess ──▶ 2. Prepare on OLD version ──▶ 3. Isolate ──▶ 4. Migrate ──▶ 5. Canary ──▶ 6. Clean up
   changelog     fix deprecation warnings      abstraction    codemods +      flag / %      remove shim,
   usage count   raise test coverage           or adapter     manual fixes    rollout       old version
```

**1. Assess.** Read the migration guide. Count usage sites of each breaking API (`rg` counts go in the ticket). Check that every other dependency supports the target major — one lagging plugin can block the whole upgrade. Decide the path:

| Situation | Path |
| :--- | :--- |
| Few usage sites, good tests | Direct bump in one PR |
| Many mechanical changes | Codemod, reviewed as generated diff + small manual follow-ups |
| Library used throughout, behavior changes | Branch by abstraction: route usage through your own interface, swap the implementation behind it |
| Old and new majors can be installed side by side (aliasing, separate module paths) | Incremental migration, module by module |
| Several majors behind | One major at a time; each step lands on main and deploys before the next |

**2. Prepare on the old version.** Most libraries ship deprecation warnings in the last release of the old major. Upgrade to that release first, turn deprecation warnings into test failures, and fix them. This moves most of the work onto a version that still runs in production.

**3. Isolate.** Wrap direct usage behind a thin module you own. The upgrade then touches one adapter instead of every call site, and the adapter can select an implementation by flag.

```python
from __future__ import annotations

import os
from typing import Protocol


class HttpClient(Protocol):
    def get_json(self, url: str, *, timeout_s: float) -> dict: ...


class LegacyClient:
    def get_json(self, url: str, *, timeout_s: float) -> dict:
        import requests

        resp = requests.get(url, timeout=timeout_s)
        resp.raise_for_status()
        return resp.json()


class NextClient:
    def get_json(self, url: str, *, timeout_s: float) -> dict:
        import httpx

        resp = httpx.get(url, timeout=timeout_s)
        resp.raise_for_status()
        return resp.json()


def make_http_client() -> HttpClient:
    """Single switch point; flip per environment, then delete LegacyClient."""
    if os.environ.get("HTTP_CLIENT_IMPL", "legacy") == "next":
        return NextClient()
    return LegacyClient()
```

**4. Migrate.** Run official codemods where they exist; commit their output separately from manual fixes so review can treat generated changes differently. Keep the bump PR free of unrelated edits. Do not weaken or delete failing tests to get the upgrade green (R-096); a test that fails after an upgrade is the information you were looking for.

**5. Canary.** Deploy behind the flag or to a small traffic slice, compare error rate, latency and resource usage against the baseline, then widen. See [`../pipelines/deployment-strategies.md`](../pipelines/deployment-strategies.md) and [`feature-flags.md`](feature-flags.md). Watch for differences that tests rarely cover: memory, connection handling, default timeouts, serialization of edge values.

**6. Clean up.** Remove the old implementation, the flag and the old dependency. An upgrade that leaves both versions installed indefinitely has doubled the attack surface and the bundle.

---

## 6. Security Patch SLAs by Severity

The windows below are a commonly used starting point, not a regulatory requirement; align them with your own compliance obligations and document the policy you actually adopt.

| Severity (after triage) | Remediate in production within | Process |
| :--- | :--- | :--- |
| **Critical**, exploitable in your deployment, or known to be exploited in the wild | 24–72 hours | Treat as an incident ([`incident-response.md`](incident-response.md)); hotfix path; mitigate first if a patch is not available |
| **High** | 7 days | Dedicated PR, expedited review |
| **Medium** | 30 days | Next scheduled dependency batch |
| **Low** | 90 days or next routine upgrade | Routine batch |

**Triage before applying the clock.** Scanner severity describes the vulnerability in general; your urgency depends on:

| Question | Effect |
| :--- | :--- |
| Is the vulnerable function reachable from your code? | Not reachable lowers urgency (record the analysis); it does not remove the need to upgrade |
| Is the component exposed to untrusted input or the network? | Internet-facing raises urgency |
| Is exploitation known or likely? | Known-exploited lists and exploit-probability scores raise urgency above the base score |
| Is it a dev/build-only dependency? | Lower runtime risk, but build-time compromise still reaches artifacts |

**When no fixed version exists**: apply a compensating control (disable the feature, input filter, WAF rule, network restriction), pin away from affected versions if only some are, and record an expiry date on the exception. Suppressing a finding requires a written reason, an owner and an expiry — never a permanent ignore entry.

```bash
# Run in CI on every PR and on a schedule against the default branch (R-120).
npm audit --audit-level=high
pip-audit --strict
cargo audit
govulncheck ./...
osv-scanner scan --lockfile package-lock.json
```

Scanner invocation syntax differs between versions; confirm flags with each tool's help output. Scheduled scans matter because new advisories are published against versions you already merged.

---

## 7. Lockfile Hygiene

| Rule | Reason |
| :--- | :--- |
| Lockfile is committed for applications and services (R-117) | Reproducible builds; the reviewed dependency set is the deployed one |
| CI installs in frozen mode (R-118) | A drifting lockfile fails the build instead of silently resolving new versions |
| One package manager per project, declared in the manifest | Two lockfiles disagree; the one not used by CI rots |
| Lockfile changes are reviewed | A lockfile diff is where an unexpected new package or registry URL shows up |
| Never hand-edit; regenerate with the package manager | Hand edits break integrity hashes |
| Resolve merge conflicts by re-running the resolver, not by picking sides line-by-line | Mixed halves produce an inconsistent tree |
| Overrides/resolutions for transitive pins carry a comment and a removal condition | Forgotten overrides hold back security fixes later |
| Libraries declare ranges; applications pin | A library that pins exact versions forces duplicates on its consumers |

```bash
# Frozen installs: fail if the lockfile and manifest disagree.
npm ci
pnpm install --frozen-lockfile
yarn install --immutable
uv sync --locked
poetry install --sync
cargo build --locked
go mod verify
```

Checks worth automating on lockfile diffs: new package names (typosquat review), resolved URLs pointing outside the approved registry, removed integrity hashes, and unexpected major jumps in transitive dependencies. Refresh the whole lockfile on the monthly cadence so transitive fixes arrive in a reviewed batch rather than as a surprise during an unrelated change.

---

## 8. Deprecation Tracking

Deprecations are advance notice of a future breaking change; the cheapest time to act is while the old path still works.

1. **Make warnings visible**: run tests with deprecation warnings promoted to errors, with an explicit allowlist for known ones.
2. **Register each one**: a tracked item per deprecation with the removal version/date, usage count and owner.
3. **Burn down before the major**: the major upgrade should find zero remaining usages.
4. **Track dependency health, not just versions**: archived repository, no releases for a long period, deprecated-on-registry flag, or a maintainer announcement all trigger a replacement plan (R-128).

```toml
# pyproject.toml — fail tests on new deprecation warnings; allowlist known ones with a ticket.
[tool.pytest.ini_options]
filterwarnings = [
    "error::DeprecationWarning",
    "error::PendingDeprecationWarning",
    "ignore:pkg_resources is deprecated:DeprecationWarning",
]
```

```yaml
# docs/deprecations.yaml — reviewed quarterly
- id: DEP-014
  dependency: sqlalchemy
  deprecated_api: "Query.get()"
  replacement: "Session.get()"
  removed_in: "next major"
  usage_count: 37
  owner: team-platform
  ticket: PLAT-2291
  due: 2030-03-31
- id: DEP-015
  dependency: left-pad-like-utility
  reason: "Repository archived upstream"
  replacement: "Standard library equivalent"
  usage_count: 4
  owner: team-web
  ticket: WEB-880
  due: 2030-01-31
```

---

## 9. Runtime / LTS End-of-Life Calendar Discipline

Runtimes, base images, databases and managed-service versions have published support windows. After EOL, security fixes stop, and — often sooner — libraries drop support, which blocks unrelated upgrades.

- Maintain one inventory of every runtime line in use (language runtimes, OS base images, database engines, Kubernetes minor, CI runner images) with its EOL date and owner.
- Source dates from the vendor's lifecycle page or an aggregator, by script, on a schedule. Do not hardcode them from memory.
- **Start migration when the successor LTS is released, finish before the current line's EOL** with a buffer; the buffer should cover at least one full release cycle of your slowest-moving service.
- Declare the runtime in exactly one place per project (toolchain file) and have CI, Docker images and local tooling read it, so "which version do we run" has one answer.
- Add the next runtime version to the CI matrix as non-blocking as soon as it is available; promote it to blocking when green.

```python
#!/usr/bin/env python3
"""Fail CI when a pinned runtime line is at or near end of life.

Reads lifecycle data from the endoflife.date public API. Dates are fetched at run time
(R-282); nothing here encodes which versions are current.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from datetime import date, timedelta

# product slug -> release cycle this repository pins (read these from toolchain files in real use)
PINNED = {"nodejs": "22", "python": "3.12", "postgresql": "16"}
WARN_WITHIN = timedelta(days=180)   # starting point: long enough to schedule a migration


def fetch_cycles(product: str) -> list[dict]:
    url = f"https://endoflife.date/api/{product}.json"
    with urllib.request.urlopen(url, timeout=10) as resp:
        return json.load(resp)


def check(product: str, cycle: str, today: date) -> tuple[str, str]:
    for entry in fetch_cycles(product):
        if str(entry.get("cycle")) != cycle:
            continue
        eol = entry.get("eol")
        if eol is True:
            return "fail", f"{product} {cycle}: already end-of-life"
        if eol is False or eol is None:
            return "ok", f"{product} {cycle}: no EOL date published"
        eol_date = date.fromisoformat(eol)
        if eol_date <= today:
            return "fail", f"{product} {cycle}: EOL since {eol_date}"
        if eol_date - today <= WARN_WITHIN:
            return "warn", f"{product} {cycle}: EOL on {eol_date} ({(eol_date - today).days} days)"
        return "ok", f"{product} {cycle}: supported until {eol_date}"
    return "fail", f"{product} {cycle}: cycle not found in lifecycle data"


def main() -> int:
    today = date.today()
    worst = "ok"
    for product, cycle in PINNED.items():
        try:
            status, message = check(product, cycle, today)
        except OSError as exc:
            status, message = "warn", f"{product}: lifecycle lookup failed ({exc})"
        print(f"[{status.upper()}] {message}")
        if status == "fail" or (status == "warn" and worst == "ok"):
            worst = status
    return 1 if worst == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
```

---

## 10. Rollback

An upgrade that cannot be rolled back is a migration and needs a migration plan.

| Situation | Rollback method |
| :--- | :--- |
| Upgrade PR merged, not yet deployed | Revert the commit (manifest and lockfile together) |
| Deployed, no persistent side effects | Redeploy the previous artifact; do not rebuild from source — rebuilding may resolve different versions if anything is unpinned |
| Behind a flag / adapter (§5) | Flip the flag; fix forward at leisure |
| New version wrote data in a new format (cache entries, serialized sessions, queue messages, on-disk indexes) | Old version must be able to read or ignore it: version the keys/namespaces, drain queues, or flush caches as part of rollback |
| Database driver/ORM upgrade that ran a schema or metadata migration | Expand/contract: the schema must stay compatible with the previous version until the upgrade is confirmed (R-108) |
| Database engine or runtime major | Usually not reversible in place; rehearse on a restored copy and keep the pre-upgrade snapshot until confirmed |

Rules:

- Revert the lockfile with the manifest. Reverting only the manifest leaves the new versions resolved.
- Keep the previous deployable artifact available for at least as long as the canary/bake period.
- After a rollback, pin or block the bad version in the bot configuration with a comment linking the issue, so automation does not reopen the same PR next week.
- Record what failed in the upgrade ticket; the next attempt starts from that note.

---

## 11. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Upgrade amnesty once a year** | No routine cadence | Multi-major jumps with interacting breaking changes | Weekly grouped PRs, quarterly major review |
| **Bot PR graveyard** | Ungrouped PRs exceed review capacity | Alerts ignored, including security ones | Grouping, concurrency limit, automerge policy |
| **Version from memory** | Assuming a remembered version is current | Pins to stale or nonexistent releases | Resolve from the registry; quote the output |
| **Bump mixed with feature work** | Convenience | Regressions cannot be attributed or reverted cleanly | One upgrade concern per PR |
| **Editing tests to pass after a bump** | Pressure to get green | Behavior change shipped unnoticed | Investigate; change tests only when the new behavior is intended and documented |
| **Permanent audit ignore** | Suppressing noise | Real exposure hidden indefinitely | Suppressions carry reason, owner, expiry |
| **Wildcard or unbounded ranges in applications** | Wanting "always latest" | Unreviewed versions reach production | Pin via lockfile; bot proposes changes |
| **Automerge with a weak test suite** | Trusting green CI that tests little | Broken release deployed automatically | Tighten the suite or require human smoke test |
| **Manifest-only revert** | Forgetting the lockfile | Rollback does not roll back | Revert both; redeploy prior artifact |
| **Running past runtime EOL** | No lifecycle inventory | No security patches; libraries drop support | EOL check in CI, migration scheduled at successor release |

---

## 12. Verification Checklist & Production Audit

- [ ] An update bot is configured for every ecosystem in the repository, including CI actions and container base images.
- [ ] Bot PRs are grouped, concurrency-limited, and have an explicit automerge policy with a release-age delay and a deny list.
- [ ] Vulnerability scanning runs on every PR and on a schedule against the default branch.
- [ ] A written patch SLA by severity exists, and open findings older than their SLA are visible on a dashboard or report.
- [ ] Every suppression of a finding has a reason, an owner and an expiry date.
- [ ] Lockfiles are committed; CI uses frozen/immutable install commands.
- [ ] Version numbers introduced in a PR are backed by registry or release-page evidence in the PR description.
- [ ] Major upgrades have a ticket with usage counts, chosen path, canary plan and rollback method.
- [ ] Deprecation warnings fail the test run unless allowlisted with a ticket.
- [ ] A runtime/platform EOL inventory exists and is checked automatically; nothing in production is past EOL.
- [ ] The previous deployable artifact is retained through the bake period of each upgrade.

<!-- devskill:eof path=workflows/dependency-upgrade-maintenance.md read-check=e61683 -->
