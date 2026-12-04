# 📦 Software Supply Chain Security (`supply-chain-security.md`)

> **Capability Focus**: Lockfiles & Pinning, SBOM (CycloneDX / SPDX), SLSA Provenance, Sigstore / Cosign Signing & Verification, Dependency Confusion & Typosquatting, Install-Script Risk, Vulnerability Triage (Reachability, VEX), CI Hardening, AI-Hallucinated Packages  
> **Version Policy**: Evergreen standard — tool flags, action versions, and spec revisions move quickly; verify current stable releases and current CLI syntax dynamically (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting Build & Release Security  
> **Applicability**: Every repository that installs a dependency, runs a CI workflow, or publishes an artifact  
> **Governing Rules**: **R-007**, **R-117**, **R-118**, **R-119**, **R-120**, **R-121**, **R-122**, **R-123**, **R-124**, **R-125**, **R-127**, **R-128**, **R-156**, **R-235**  
> **Prerequisites**: Workload identity / OIDC federation ([`secrets-management-cryptography.md`](secrets-management-cryptography.md)), container hardening ([`../devops-infrastructure/docker-containers.md`](../devops-infrastructure/docker-containers.md))  

---

## 1. Title, Metadata & Scope

Most of the code a service runs was written by someone else and arrives through package registries, base images, and CI actions. The supply chain is every step between a maintainer's keyboard and your production process, and each step can be substituted:

1. **Source** — a maintainer account is taken over, or a malicious contributor lands a change.
2. **Package** — the published artifact differs from the source; a look-alike name is registered; an internal name is claimed on a public registry.
3. **Install** — lifecycle scripts run arbitrary code on developer machines and CI runners at install time.
4. **Build** — a compromised CI action or workflow injection reads secrets or alters the artifact.
5. **Distribution** — a mutable tag is repointed; an unsigned artifact is swapped in the registry.
6. **Deploy** — the cluster runs whatever image reference it is given, without checking who built it.

This document gives controls for each step, a triage process for the vulnerabilities scanners report, and the checks to run before accepting a dependency an AI assistant suggested. It does not cover licence compliance beyond pointing at `R-126`.

---

## 2. Core Philosophy & Golden Rules

> **"Install exactly what was reviewed, build where secrets are scarce, sign what was built, and verify the signer before running it."**

1. **Reproducible inputs.** Lockfiles are committed and CI installs in frozen mode, so the build uses the versions and hashes that were reviewed (`R-117`, `R-118`).
2. **Immutable references.** Anything mutable — image tags, action tags, branch names, `latest` — is pinned to a content digest or commit SHA (`R-156`).
3. **Install is code execution.** Lifecycle scripts are disabled by default and allowlisted per package (`R-119`).
4. **Every new dependency is a decision** (`R-007`, `R-123`): does the standard library suffice, who maintains it, how old is it, what does it pull in?
5. **Names are resolved from exactly one intended registry** (`R-122`). Ambiguous resolution order is how dependency confusion works.
6. **CI gets the least privilege that lets the job finish.** Read-only tokens by default, secrets scoped to the job that needs them, untrusted code never in the same job as secrets.
7. **Artifacts are signed by the build identity and carry provenance** (`R-125`); deployment verifies *who* signed, not merely *that* something signed.
8. **An SBOM is generated at build time and stored with the artifact** (`R-124`), so "are we affected?" is a query, not an investigation.
9. **Triage by exploitability, not by count.** A scanner finding is an input. Reachability, exposure, and exploitation evidence decide urgency, and "not affected" is recorded as a VEX statement with a justification.
10. **A package name suggested by a model is unverified input.** Confirm it exists, is the intended project, and has history before installing it.

---

## 3. Architecture & Trust Chain (diagram)

```
        Source ──► Dependencies ──► Build ──► Artifact ──► Registry ──► Deploy
          │             │             │           │            │           │
 THREAT   │ malicious   │ confusion,  │ workflow  │ tampered   │ tag       │ unverified
          │ commit      │ typosquat,  │ injection,│ after      │ repointed │ image runs
          │             │ install     │ poisoned  │ build      │           │
          │             │ scripts     │ action    │            │           │
          ▼             ▼             ▼           ▼            ▼           ▼
 CONTROL  branch        lockfile +    SHA-pinned  SBOM +       digest      admission
          protection,   frozen        actions,    provenance   references  policy checks
          signed/       install,      read-only   attestation, only        signature +
          reviewed      scripts off,  token,      keyless                  signer identity
          commits       single        OIDC, no    signature                + provenance
                        registry      secrets on
                        per scope     PR builds

 EVIDENCE  review log   lockfile diff  workflow     attestations in registry /     policy
                        in PR          run + logs   transparency log               decision log
```

### 3.1 Control selection by maturity

Start at the top; each row assumes the ones above it.

| Stage | Controls | Cost | Stops |
|---|---|---|---|
| **Baseline** (every repo) | Committed lockfile, frozen CI install, scripts disabled, actions pinned by SHA, default read-only CI token, SCA scan | Hours | Silent version drift, most install-time malware, tag repointing of actions, token over-privilege |
| **Release hygiene** | Digest-pinned base images, SBOM per artifact, automated update PRs with a cooldown, single registry per scope | Days | Base-image drift, slow CVE response, dependency confusion |
| **Verifiable builds** | Keyless signing, provenance attestation, publish from CI only via OIDC trusted publishing | Days | Artifact tampering after build, stolen registry tokens |
| **Enforced verification** | Admission policy verifying signer identity + provenance, VEX-driven gating | Weeks | Unreviewed or out-of-pipeline images reaching production |

### 3.2 SBOM format decision

| | CycloneDX | SPDX |
|---|---|---|
| Origin / emphasis | OWASP; security use cases (vulnerabilities, VEX, services, crypto inventory) | Linux Foundation; licence compliance heritage, ISO-standardized |
| Choose when | Primary consumers are security scanners and vulnerability workflows | Customers, regulators, or legal tooling ask for SPDX specifically |
| Practical note | Both are accepted by common scanners; generators emit either from the same scan | Produce both if consumers differ — generation is cheap |

Generate from the **built artifact** (the image or the resolved lockfile), not from the manifest: the manifest states intent, the artifact states what shipped.

### 3.3 SLSA build levels

SLSA describes how much to trust the claim "this artifact was built from that source by that builder":

| Build level | Requirement in brief | What it buys |
|---|---|---|
| L0 | Nothing | — |
| L1 | Provenance exists describing how the artifact was built | Mistakes are traceable; trivially forgeable |
| L2 | Build runs on a hosted platform that signs the provenance | Tampering after the build is detectable |
| L3 | Hardened build platform: runs are isolated from each other and signing material is inaccessible to user-defined build steps | A compromised build step cannot forge provenance for another artifact |

Reaching L3 depends on the builder (for example an isolated reusable workflow or the platform's attestation service), not on adding a step to your own job. Describe the level you can evidence, not the level you aspire to.

---

## 4. Concrete Production Code & Patterns

### 4.1 Frozen installs per ecosystem

| Ecosystem | Lockfile | CI install (fails if lockfile and manifest disagree) | Script control |
|---|---|---|---|
| npm | `package-lock.json` | `npm ci --ignore-scripts` | `ignore-scripts=true` in `.npmrc`; run needed builds explicitly |
| pnpm | `pnpm-lock.yaml` | `pnpm install --frozen-lockfile` | Recent major versions block dependency build scripts unless allowlisted |
| Yarn (Berry) | `yarn.lock` | `yarn install --immutable` | `enableScripts: false` in `.yarnrc.yml` |
| Python (uv) | `uv.lock` | `uv sync --locked` | Prefer wheels; building sdists executes package build code |
| Python (pip) | hashed `requirements.txt` | `pip install --require-hashes --no-deps -r requirements.txt` | `--only-binary :all:` to refuse sdist builds |
| Go | `go.sum` | `go mod verify` and `go build -mod=readonly ./...` | No install scripts; `go generate` is explicit |
| Rust | `Cargo.lock` | `cargo build --locked` | `build.rs` and proc macros run at build time — review them for new crates |

```bash
set -euo pipefail

# Node: reproducible install without lifecycle scripts, then verify registry signatures.
npm ci --ignore-scripts
npm audit signatures

# Python: hash-pinned requirements compiled from the manifest, installed without sdist builds.
uv pip compile pyproject.toml --generate-hashes --output-file requirements.txt
pip install --require-hashes --no-deps --only-binary :all: -r requirements.txt
```

Version ranges belong in the manifest of a *library* (so consumers can deduplicate); *applications* get exactness from the lockfile. Never leave `*` or unbounded ranges in either (`R-121`).

### 4.2 Pin images and actions by digest

```dockerfile
# Tag kept for humans and update bots; the digest is what the builder resolves.
# The digest below is an illustrative placeholder — resolve the real one with
# `docker buildx imagetools inspect IMAGE:TAG` and let an update bot maintain it.
FROM python:3.13-slim@sha256:0000000000000000000000000000000000000000000000000000000000000000 AS runtime
```

A tag is a pointer the publisher can move; a digest is the content. Pinning without an update mechanism freezes vulnerabilities in place, so pair it with an update bot (Renovate or Dependabot both maintain digest and SHA pins).

### 4.3 Dependency confusion and typosquatting

**Dependency confusion**: the resolver is configured with a private and a public registry; an attacker publishes your internal package name publicly with a higher version; the resolver prefers it. Fix it structurally, by making resolution unambiguous:

```ini
; .npmrc — every package in the org scope resolves ONLY from the internal registry.
@acme:registry=https://npm.internal.acme.example/
//npm.internal.acme.example/:_authToken=${NPM_TOKEN}
ignore-scripts=true
```

```toml
# pyproject.toml (uv) — internal packages are pinned to the internal index explicitly;
# the internal index is not consulted for anything else, and PyPI is never consulted for them.
[[tool.uv.index]]
name = "internal"
url = "https://pypi.internal.acme.example/simple"
explicit = true

[tool.uv.sources]
acme-billing-core = { index = "internal" }
acme-auth-client = { index = "internal" }
```

Rules:

- **npm**: publish internal packages under an organization scope you own on the public registry (even if nothing public is published there) and map the scope to the internal registry.
- **pip**: avoid `--extra-index-url` for private packages — pip treats all configured indexes as equally trusted and picks the best version across them. Use a single index that proxies the public one with internal names blocked upstream, or a tool with explicit per-package index mapping as above.
- **Registry tokens** come from environment variables or OIDC trusted publishing, never from a committed config file (`R-127`).
- **Reserve names**: register internal package names (or the scope/namespace) on public registries where the ecosystem allows it.

**Typosquatting** and look-alikes rely on a human or model typing a near-miss. Controls: copy names from the project's own documentation or repository, review every lockfile diff for unexpected new packages, and run the pre-install check in §4.4.

### 4.4 AI-suggested and hallucinated packages

Language models sometimes produce plausible package names that do not exist. Attackers can register those names in advance (sometimes called slopsquatting), so "the install succeeded" proves nothing. Before adding a dependency proposed by an assistant — or by a tutorial, or a colleague:

1. **Existence and identity**: the registry page links to a source repository, and that repository's README names this package on this registry.
2. **Age and history**: more than a handful of releases over a meaningful period; a package first published days ago with one version warrants manual review.
3. **Maintainers and usage**: known maintainers or organization; dependents exist. Popularity metrics can be gamed — treat them as weak evidence.
4. **Contents**: inspect the published artifact (not just the repository) for install hooks, obfuscated code, and network calls at import time.
5. **Necessity** (`R-123`): confirm the standard library or an existing dependency does not already do this.

A CI check that fails a pull request introducing a package that is missing or younger than a threshold on PyPI:

```python
"""Fail when a newly added PyPI dependency does not exist or is very new.

Usage: python check_new_packages.py NAME [NAME ...]
Names are the packages added by the pull request (from the lockfile diff).
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import urllib.error
import urllib.request

MIN_AGE_DAYS = 30  # starting point: long enough for most malicious uploads to be reported
MIN_RELEASES = 3
TIMEOUT_SECONDS = 10


def fetch_metadata(name: str) -> dict | None:
    request = urllib.request.Request(
        f"https://pypi.org/pypi/{name}/json",
        headers={"Accept": "application/json", "User-Agent": "dependency-check"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def first_upload(metadata: dict) -> dt.datetime | None:
    uploads = [
        dt.datetime.fromisoformat(file["upload_time_iso_8601"].replace("Z", "+00:00"))
        for files in metadata.get("releases", {}).values()
        for file in files
    ]
    return min(uploads) if uploads else None


def check(name: str) -> list[str]:
    metadata = fetch_metadata(name)
    if metadata is None:
        return [f"{name}: not found on PyPI (hallucinated or private name?)"]

    problems: list[str] = []
    releases = [v for v, files in metadata.get("releases", {}).items() if files]
    if len(releases) < MIN_RELEASES:
        problems.append(f"{name}: only {len(releases)} release(s) published")

    created = first_upload(metadata)
    if created is None:
        problems.append(f"{name}: no uploaded files")
    else:
        age = (dt.datetime.now(dt.timezone.utc) - created).days
        if age < MIN_AGE_DAYS:
            problems.append(f"{name}: first published {age} day(s) ago")

    urls = metadata.get("info", {}).get("project_urls") or {}
    if not any("github.com" in u or "gitlab.com" in u or "codeberg.org" in u for u in urls.values()):
        problems.append(f"{name}: no source repository link in metadata")
    return problems


def main(names: list[str]) -> int:
    findings = [problem for name in names for problem in check(name)]
    for finding in findings:
        print(finding, file=sys.stderr)
    # Findings require a human decision; they are not proof of malice.
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
```

The same idea applies as a **cooldown** on updates: several package managers and update bots can refuse versions younger than a configured age, which avoids being among the first installers of a compromised release. Check the current option name for your tool, and exempt security fixes deliberately instead of disabling the cooldown.

### 4.5 Hardened CI workflow: build, SBOM, sign, attest

```yaml
name: release
on:
  push:
    tags: ["v*"]

# Default for every job: read-only. Jobs widen only what they need.
permissions:
  contents: read

concurrency:
  group: release-${{ github.ref }}
  cancel-in-progress: false

jobs:
  build:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    permissions:
      contents: read
      packages: write # push the image
      id-token: write # keyless signing identity
      attestations: write # store provenance attestation
    env:
      IMAGE: ghcr.io/acme-org/billing-api
    steps:
      # All action SHAs below are illustrative placeholders. Resolve and review real ones.
      - uses: actions/checkout@0000000000000000000000000000000000000000
        with:
          persist-credentials: false

      - uses: docker/login-action@1111111111111111111111111111111111111111
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - id: build
        uses: docker/build-push-action@2222222222222222222222222222222222222222
        with:
          context: .
          push: true
          tags: ${{ env.IMAGE }}:${{ github.ref_name }}

      - name: Generate SBOM from the pushed image
        env:
          DIGEST: ${{ steps.build.outputs.digest }}
        run: syft "${IMAGE}@${DIGEST}" -o cyclonedx-json=sbom.cdx.json

      - name: Scan the SBOM
        run: grype sbom:sbom.cdx.json --fail-on high --vex vex/openvex.json

      - name: Sign image and attach SBOM attestation (keyless)
        env:
          DIGEST: ${{ steps.build.outputs.digest }}
        run: |
          cosign sign --yes "${IMAGE}@${DIGEST}"
          cosign attest --yes --type cyclonedx --predicate sbom.cdx.json "${IMAGE}@${DIGEST}"

      - uses: actions/attest-build-provenance@3333333333333333333333333333333333333333
        with:
          subject-name: ${{ env.IMAGE }}
          subject-digest: ${{ steps.build.outputs.digest }}
          push-to-registry: true
```

Why each hardening line exists:

| Setting | Failure it prevents |
|---|---|
| Top-level `permissions: contents: read` | A compromised step using the job token to push commits, edit releases, or approve PRs |
| Actions pinned to commit SHA | A repointed tag (`v4`) silently running new code with your secrets |
| `persist-credentials: false` | The checkout token lingering in `.git/config` for later steps to read |
| Untrusted values passed through `env:` then quoted in the shell | Script injection: `${{ ... }}` expressions are substituted into the script text before the shell runs, so a PR title or branch name containing shell syntax executes |
| Signing by digest, never by tag | Signing a tag that is repointed between build and sign |
| `timeout-minutes` | A hung or hijacked job holding credentials for hours |
| Keyless signing via OIDC | A long-lived signing key to steal; the certificate records the workflow identity instead |

Additional rules for workflows that handle outside contributions:

- **`pull_request_target` and `workflow_run` run with the base repository's secrets.** Never check out and execute the pull request's head code in those workflows. Build untrusted code in a `pull_request` workflow (no secrets, read-only token) and do privileged follow-up in a separate workflow that consumes only inert outputs.
- **Caches and artifacts are shared state.** A job that runs untrusted code must not write to a cache that a release job restores.
- **Self-hosted runners** persist between jobs unless made ephemeral; do not attach non-ephemeral runners to repositories that accept outside pull requests.
- **Require approval** for first-time contributors' workflow runs, and protect workflow files with code-owner review.
- **Publish packages through trusted publishing (OIDC)** where the registry supports it, instead of a stored publish token.

### 4.6 Verifying before deploy

Verification must pin the **signer identity** and the **issuer**. Accepting "signed by anyone" verifies nothing, because anyone can obtain a keyless certificate for their own identity.

```bash
set -euo pipefail

IMAGE_REF="ghcr.io/acme-org/billing-api@${IMAGE_DIGEST}"
SIGNER="https://github.com/acme-org/billing-api/.github/workflows/release.yml@refs/tags/${RELEASE_TAG}"
ISSUER="https://token.actions.githubusercontent.com"

cosign verify "${IMAGE_REF}" \
  --certificate-identity "${SIGNER}" \
  --certificate-oidc-issuer "${ISSUER}" > /dev/null

cosign verify-attestation "${IMAGE_REF}" \
  --type cyclonedx \
  --certificate-identity "${SIGNER}" \
  --certificate-oidc-issuer "${ISSUER}" > /dev/null

gh attestation verify "oci://${IMAGE_REF}" --repo acme-org/billing-api
```

Enforce the same check at admission so that an image deployed outside the pipeline is rejected. Example with Kyverno (policy APIs evolve — confirm the current policy kind and fields for the installed version):

```yaml
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata:
  name: verify-image-signatures
spec:
  validationFailureAction: Enforce
  webhookTimeoutSeconds: 30
  rules:
    - name: require-release-workflow-signature
      match:
        any:
          - resources:
              kinds:
                - Pod
      verifyImages:
        - imageReferences:
            - "ghcr.io/acme-org/*"
          mutateDigest: true
          verifyDigest: true
          required: true
          attestors:
            - entries:
                - keyless:
                    issuer: https://token.actions.githubusercontent.com
                    subject: "https://github.com/acme-org/*/.github/workflows/release.yml@refs/tags/*"
```

Roll out in audit mode first, confirm every legitimate workload passes, then enforce. Decide the break-glass path (who may bypass, how it is logged) before an incident needs it.

### 4.7 Vulnerability triage with reachability and VEX

Scanner output is a list of *known vulnerabilities in components present*. Whether the product is exploitable depends on facts the scanner mostly lacks. Triage each finding in this order:

```text
1. Is the component actually in the shipped artifact?            no  → not_affected (component_not_present)
2. Is the vulnerable code present in the version/build we use?   no  → not_affected (vulnerable_code_not_present)
3. Is the vulnerable function reachable from our code paths?     no  → not_affected (vulnerable_code_not_in_execute_path)
4. Can an attacker control the input that reaches it?            no  → not_affected (vulnerable_code_cannot_be_controlled_by_adversary)
5. Does an existing control already block exploitation?          yes → not_affected (inline_mitigations_already_exist)
6. Otherwise                                                          → affected: prioritize below
```

Prioritizing what remains **affected**:

| Signal | Raises urgency when |
|---|---|
| Known exploitation | Listed in a known-exploited catalogue (for example CISA KEV) or exploit code is public |
| Exploit likelihood | High EPSS score (a probability estimate of exploitation activity, not severity) |
| Exposure | Component handles unauthenticated internet input, or runs with high privilege |
| Severity | CVSS base score — impact if exploited, in a generic deployment |
| Fix availability | A patched version exists and the upgrade is non-breaking |

Suggested response targets, as a starting point to align with your own policy and contracts:

| Class | Target |
|---|---|
| Affected + known exploited + internet-exposed | Mitigate or patch immediately; treat as an incident |
| Affected + critical/high severity, reachable | Days |
| Affected + medium, or high but unexposed | Next scheduled dependency update cycle |
| Not affected (with VEX statement) | Record; re-evaluate when code paths change |
| No fix available | Compensating control (disable feature, WAF rule, isolate) + tracked acceptance with review date |

A blanket "block on CVSS ≥ 7.0" gate (`R-120`) is a reasonable default; without VEX it eventually trains teams to add ignore entries with no justification. Record the decision in a machine-readable VEX document that the scanner consumes:

```json
{
  "@context": "https://openvex.dev/ns/v0.2.0",
  "@id": "https://security.acme.example/vex/billing-api/2026-11-0001",
  "author": "Acme Product Security",
  "timestamp": "2026-11-20T10:00:00Z",
  "version": 1,
  "statements": [
    {
      "vulnerability": { "name": "CVE-2099-00001" },
      "products": [
        { "@id": "pkg:oci/billing-api?repository_url=ghcr.io/acme-org" }
      ],
      "status": "not_affected",
      "justification": "vulnerable_code_not_in_execute_path",
      "impact_statement": "The affected XML parser entry point is never imported; the service only uses the JSON codec of this library."
    }
  ]
}
```

VEX statuses are `not_affected`, `affected`, `fixed`, and `under_investigation`. A `not_affected` statement needs a justification and a named reviewer; it is a claim customers and auditors may rely on, so the evidence (call-graph output, config, test) is linked from the PR that adds it.

Reachability tooling: language-aware scanners that analyse call graphs (for example `govulncheck` for Go) report only vulnerabilities whose affected symbols are called. Static reachability misses reflection and dynamic dispatch; treat "unreachable" as strong evidence, not proof, for dynamic languages.

### 4.8 Automated updates

- Run an update bot for dependencies, base-image digests, and action SHAs. Group low-risk updates; keep major versions separate.
- Apply a cooldown to non-security updates (§4.4) and let the test suite plus a canary decide merges.
- Auto-merge only patch/minor updates of dependencies with good test coverage on the paths that use them, and only when the lockfile diff shows no new transitive packages.
- Track deprecated and unmaintained dependencies as replacement work, not as noise (`R-128`).

---

## 5. Security & Performance Considerations

- **Signing proves origin, not safety.** A correctly signed artifact built from a malicious dependency is still malicious. Signing and provenance narrow *where* compromise can happen; scanning, review, and runtime least privilege handle the rest.
- **Transparency logs are public.** Keyless signing records the signing identity (for example a workflow path in a repository) in a public log. For private repositories where that metadata is sensitive, evaluate a private Sigstore deployment or key-based signing with a KMS-held key.
- **Verification is an availability dependency.** Admission-time verification that calls external services can block deploys during an outage. Decide fail-closed versus a documented, logged break-glass path, and cache trust roots according to the tool's guidance.
- **Scan cost.** Scanning an SBOM is much faster than re-scanning an image; generate the SBOM once at build, then re-scan stored SBOMs on a schedule so newly published vulnerabilities are found in already-deployed versions without rebuilding.
- **Frozen installs and caching.** Key CI caches on the lockfile hash. Never restore a dependency cache written by a job that ran untrusted code.
- **Disabling install scripts breaks some packages** (native addons, browser downloads). Allowlist those specific packages and run their build step explicitly, instead of re-enabling scripts globally.
- **Runtime containment is the backstop.** Assume a dependency will eventually be malicious: non-root containers, read-only filesystems, egress allowlists, and narrowly scoped workload credentials limit what it can reach. See [`../devops-infrastructure/docker-containers.md`](../devops-infrastructure/docker-containers.md).
- **Developer machines are part of the chain.** Install-time malware targets local credentials. Use the same script-disabling defaults locally, short-lived cloud sessions, and hardware-backed keys for publishing where possible.
- **Models, MCP servers, and agent skills are dependencies** (`R-235`): pin by version or digest, review what they execute, and scope the credentials they can reach.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Attack Vector / Failure Mode | Production Replacement |
|---|---|---|
| `npm install` / `pip install -r` unpinned in CI | Build picks up a version nobody reviewed | Frozen install from committed lockfile with hashes |
| Lockfile in `.gitignore` | Every build resolves differently; no diff to review | Commit it; review lockfile diffs |
| `uses: some/action@v3` or `@main` | Tag or branch repointed to malicious commit | Pin full commit SHA; bot-maintained |
| `FROM image:latest` | Unreviewed base changes; non-reproducible builds | Tag + digest, updated by bot |
| `--extra-index-url` for private packages | Dependency confusion via higher public version | Single proxying index or explicit per-package index mapping |
| Unscoped internal npm package names | Name claimed on the public registry | Owned scope mapped to the internal registry |
| Lifecycle scripts enabled everywhere | Arbitrary code at install on laptops and runners | Disabled by default; per-package allowlist |
| Workflow-wide write token and repo-wide secrets | Any compromised step can push code or exfiltrate everything | Read-only default; job-level permissions; environment-scoped secrets |
| Interpolating `${{ github.event.* }}` into `run:` | Script injection from PR title/branch/comment | Pass through `env:` and quote |
| `pull_request_target` + checkout of PR head | Untrusted code runs with base-repo secrets | Split unprivileged build from privileged follow-up |
| `cosign verify` without identity/issuer pinning | Any signer's signature is accepted | Pin certificate identity and OIDC issuer |
| Signing or deploying by tag | Tag repointed between steps | Digest everywhere after build |
| SBOM generated from the manifest | Omits transitive and OS packages actually shipped | Generate from the built image or resolved lockfile |
| Ignore file full of CVE IDs with no reason | Real exposure hidden; nobody remembers why | VEX statements with justification, reviewer, and evidence |
| Installing an assistant-suggested package unchecked | Hallucinated name registered by an attacker | Existence, age, source-link, and content checks first |
| Pinning with no update process | Known vulnerabilities frozen in place | Update bot + cooldown + tests |

---

## 7. Verification Checklist

- [ ] Lockfiles are committed; CI installs in frozen mode and fails when lockfile and manifest disagree.
- [ ] Dependency lifecycle scripts are disabled by default in CI and locally, with an explicit allowlist.
- [ ] Every CI action is pinned to a full commit SHA and every base image to a digest, maintained by an update bot.
- [ ] Each internal package resolves from exactly one registry; internal names or scopes are reserved publicly where possible.
- [ ] New dependencies pass an existence / age / source-link / necessity check, including those proposed by AI assistants.
- [ ] Workflows default to a read-only token; write permissions and secrets are granted per job; no untrusted code runs in a job with secrets.
- [ ] No workflow interpolates untrusted event fields directly into shell scripts.
- [ ] Cloud and registry access from CI uses OIDC federation or trusted publishing instead of stored long-lived tokens.
- [ ] Every release artifact has an SBOM generated from the built artifact, stored and attached as an attestation.
- [ ] Artifacts are signed by digest with the build identity and carry build provenance.
- [ ] Deployment (or admission control) verifies signature, signer identity, issuer, and provenance, and rejects on failure; break-glass is documented and logged.
- [ ] Scanner findings are triaged by reachability and exposure; "not affected" decisions are VEX statements with justification and reviewer.
- [ ] Stored SBOMs of deployed versions are re-scanned on a schedule, and response targets per class are written down.

<!-- devskill:eof path=sections/security/supply-chain-security.md read-check=1ad749 -->
