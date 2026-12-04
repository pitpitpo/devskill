# 🛡️ Shift-Left Security: SAST, DAST, SCA & Container Scanning Automation

> **Standard Identifier**: `PL-SECURITY-SCANNING-001`  
> **Status**: Active / Production Standard  
> **Version Policy**: Evergreen — tool names, action versions, rulesets and CLI flags below are illustrative; verify against each tool's current stable release (`R-281`, `R-282`).  
> **Target Audience**: DevSecOps Engineers, Security Architects, CI/CD Engineers  
> **Classification**: Level 4 Pipeline Engineering Guide  
> **Governing Rules**: **R-064**, **R-117**, **R-120**, **R-124**, **R-125**, **R-126**, **R-128**, **R-156**, **R-232**, **R-269**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Shift security left into every pull request, and gate only on what is new, actionable and high-confidence. A finding caught in review is a small diff; the same flaw found after release is an incident, a patch release and possibly a disclosure. Block vulnerable dependencies, plain-text secrets, container CVEs, and insecure code patterns deterministically in CI.*

Automated scanning is a set of narrow detectors, not a security review. Each scanner class sees a different slice of the system, and none sees business-logic flaws such as missing authorization on an object (those need tests and review; see [security.md](../security.md)). A complete pipeline covers these domains:
1. **Secret Detection**: Block API keys, private certs, and credentials before they enter git history.
2. **SAST (Static Application Security Testing)**: AST-level and data-flow analysis of application source code.
3. **SCA (Software Composition Analysis)**: Open-source dependency vulnerability and license auditing.
4. **Container Image Scanning**: Base image OS vulnerabilities and misconfigurations.
5. **DAST (Dynamic Application Security Testing)**: Black-box runtime attack simulation against running preview environments.
6. **IaC Scanning**: Misconfiguration checks on Terraform, Kubernetes manifests, Dockerfiles and CI definitions.
7. **License Compliance**: Detection of dependency licenses incompatible with how the product is distributed.

Two failure modes destroy a scanning program more often than missing tools do: **noise** (a gate that fails on hundreds of pre-existing or irrelevant findings gets disabled or ignored) and **decoration** (scans that run with errors suppressed and results nobody reads). The design below is built around avoiding both.

---

## 2. Shift-Left Security Pipeline Architecture

```
   ┌─────────────────────────────────────────────────────────┐
   │                    DEVELOPER COMMIT                     │
   └────────────────────────────┬────────────────────────────┘
                                │ Pre-commit hook: Gitleaks (Blocks commit if secret detected)
                                ▼
   ┌─────────────────────────────────────────────────────────┐
   │                 PULL REQUEST CI WORKFLOW                │
   ├────────────────────────────┬────────────────────────────┤
   │ 1. Secret Scan             │ Gitleaks / TruffleHog      │
   │ 2. SAST Analysis           │ Semgrep / CodeQL / Sonar   │
   │ 3. SCA Dependency Audit    │ Trivy / OSV-Scanner / Snyk │
   │ 4. Container CVE Scan      │ Trivy / Grype              │
   │ 5. IaC Security Audit      │ Checkov / Trivy config     │
   └────────────────────────────┴────────────────────────────┘
                                │ Gates pass (no NEW fixable High/Critical)
                                ▼
   ┌─────────────────────────────────────────────────────────┐
   │                  MERGE & PREVIEW DEPLOY                 │
   └────────────────────────────┬────────────────────────────┘
                                │ 6. DAST Scan: OWASP ZAP Against Ephemeral URL
                                ▼
   ┌─────────────────────────────────────────────────────────┐
   │                  PRODUCTION RELEASE GATE                │
   └────────────────────────────┬────────────────────────────┘
                                │ 7. Nightly: full-history secrets, deep SAST,
                                ▼    rescan of deployed images, license audit
   ┌─────────────────────────────────────────────────────────┐
   │            CONTINUOUS RESCAN OF WHAT IS RUNNING         │
   └─────────────────────────────────────────────────────────┘
```

### 2.1 Scanner Categories and Tool Selection

| Category | What it finds | What it misses | Open-source options | Commercial/platform options | Selection notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Secrets** | Committed keys, tokens, private keys (regex + entropy; some verify liveness) | Secrets in non-text blobs, custom formats without a rule | Gitleaks, TruffleHog, detect-secrets | Platform push protection (e.g. GitHub secret scanning), GitGuardian | Run one in pre-commit and CI. A verifier (TruffleHog-style live check) reduces false positives. Platform push protection blocks at `git push`, before the secret reaches the remote. |
| **SAST** | Injection sinks, unsafe APIs, weak crypto usage, some taint flows | Business logic, authz gaps, anything needing runtime state | Semgrep (community rules), CodeQL (free for public repos), Bandit (Python), gosec (Go), Brakeman (Rails), ESLint security plugins | Semgrep platform (cross-file analysis), SonarQube, Snyk Code, Checkmarx | Pattern engines are fast enough for every PR; whole-program data-flow engines (CodeQL) are slower but find multi-hop flows. Many teams run a fast engine on PRs and a deep one on main/nightly. |
| **SCA** | Known CVEs in direct and transitive dependencies from lockfiles | Unknown vulnerabilities; malicious packages without an advisory | Trivy, Grype, OSV-Scanner, `npm audit`, `pip-audit`, `cargo audit`, `govulncheck` | Dependabot alerts, Snyk, Socket (behavioral package analysis) | Prefer tools that read lockfiles. Reachability-aware tools (`govulncheck`, some commercial SCA) cut noise by reporting only vulnerable functions that are actually called. |
| **Container image** | OS package CVEs, language packages inside the image, embedded secrets, image misconfiguration | Vulnerabilities in statically linked or vendored code without package metadata | Trivy, Grype, Syft (SBOM) | Docker Scout, registry-native scanning | Scan the final image by digest. Minimal base images reduce both findings and unfixable noise. |
| **IaC** | Public buckets, open security groups, privileged pods, missing encryption, over-broad IAM | Drift between code and real cloud state; effective permissions across accounts | Checkov, Trivy config (successor to tfsec), KICS, kube-linter, Kubescape | Cloud-provider posture tools (CSPM) | Scan the Terraform **plan** JSON when possible: it resolves variables and modules that static file scanning cannot. |
| **DAST** | Missing headers, reflected injection, exposed files, TLS issues, some auth/session flaws | Anything behind flows the crawler cannot reach; logic flaws | OWASP ZAP, Nuclei, Schemathesis (API fuzzing from OpenAPI) | Burp Suite Enterprise, StackHawk | Needs a running target and usually authentication scripting. Baseline (passive) scans fit pipelines; active scans belong on dedicated environments. |
| **License** | Dependency license identifiers and policy violations | License text edits, dual-licensing nuances | Trivy (`license` scanner), ScanCode, ORT, `cargo-deny`, `license-checker` | FOSSA, Snyk | Policy must come from legal/compliance; tooling only enforces it. |

**Selection rule**: start with one tool per category that the team will actually triage. Two overlapping scanners double the triage work unless results are deduplicated in one place (code scanning via SARIF, or a vulnerability-management system). A multi-purpose scanner (Trivy covers SCA, image, IaC, secrets and licenses) is a reasonable single starting point; add specialized tools where its coverage of your languages is weak.

### 2.2 Where Each Scan Runs

| Stage | Budget | Scans | Scope | Blocking? |
| :--- | :--- | :--- | :--- | :--- |
| **Editor / pre-commit** | Seconds | Secrets on staged changes; fast lint-level SAST | Changed files only | Yes (local), but bypassable — CI must repeat it |
| **Pull request** | A few minutes | Secrets on the PR commit range; diff-aware SAST; SCA on lockfiles; IaC on changed stacks; image scan if the Dockerfile or dependencies changed | New findings versus the base branch | Yes, on new high-confidence High/Critical |
| **Merge to main** | Up to ~10 minutes | Full SAST with SARIF upload; build, scan, SBOM, sign the release image | Whole repository / final artifact | Yes for the release artifact |
| **Preview / staging deploy** | 5–30 minutes | DAST baseline, API fuzzing | Running application | Usually warn first, block once tuned |
| **Nightly / weekly** | Unbounded | Full-history secret scan; deep data-flow SAST; rescan of all deployed image digests against updated advisory data; license audit; active DAST | Everything, including unchanged code | Opens tickets/alerts, does not block merges |

The time budgets are starting points; the principle is that PR-blocking scans must be fast and diff-scoped, and anything slow or noisy moves to a scheduled job. Scheduled rescans are not optional: new advisories are published against code that has not changed, so a clean PR scan last month says nothing about today's exposure.

---

## 3. Production GitHub Actions Security Pipeline

Action references use version tags for readability; pin each to a full commit SHA in a real repository (see [github-actions.md](github-actions.md)). Scanner binaries and container images are pinned by version/digest for the same reason: a scanner runs with read access to the whole codebase.

```yaml
name: Security & Vulnerability Scan

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  schedule:
    - cron: "17 3 * * *"   # nightly full scan; off-peak minute to avoid queueing

permissions: {}

concurrency:
  group: security-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

jobs:
  secret-scan:
    name: Secret Detection
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
          persist-credentials: false
      - name: Run Gitleaks on the relevant commit range
        env:
          EVENT_NAME: ${{ github.event_name }}
          BASE_SHA: ${{ github.event.pull_request.base.sha }}
          HEAD_SHA: ${{ github.event.pull_request.head.sha }}
          GITLEAKS_IMAGE: ghcr.io/gitleaks/gitleaks:v8.21.2
        run: |
          # PRs: only commits introduced by the PR. Push/schedule: full history.
          if [ "$EVENT_NAME" = "pull_request" ]; then
            LOG_OPTS="${BASE_SHA}..${HEAD_SHA}"
          else
            LOG_OPTS="--all"
          fi
          docker run --rm -v "$PWD:/repo" "$GITLEAKS_IMAGE" \
            detect --source /repo --redact --log-opts="$LOG_OPTS" --exit-code 1

  sast-semgrep:
    name: SAST Semantic Code Analysis
    runs-on: ubuntu-latest
    timeout-minutes: 15
    container:
      image: semgrep/semgrep:latest   # pin by digest in real use
    permissions:
      contents: read
      security-events: write
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
          persist-credentials: false
      - name: Run Semgrep (diff-aware on PRs, full on main/nightly)
        env:
          EVENT_NAME: ${{ github.event_name }}
          BASE_SHA: ${{ github.event.pull_request.base.sha }}
        run: |
          git config --global --add safe.directory "$GITHUB_WORKSPACE"
          BASELINE_ARGS=""
          if [ "$EVENT_NAME" = "pull_request" ]; then
            BASELINE_ARGS="--baseline-commit=${BASE_SHA}"
          fi
          # shellcheck disable=SC2086
          semgrep scan \
            --config p/default \
            --config p/owasp-top-ten \
            --config .semgrep/ \
            --severity ERROR \
            --sarif --output semgrep.sarif \
            --error $BASELINE_ARGS
      - name: Upload SARIF to GitHub Code Scanning
        uses: github/codeql-action/upload-sarif@v3
        if: always() && github.event.pull_request.head.repo.fork != true
        with:
          sarif_file: semgrep.sarif
          category: semgrep

  dependency-sca:
    name: SCA Dependency Vulnerabilities
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - name: Run Trivy Vulnerability Scanner
        uses: aquasecurity/trivy-action@0.28.0
        with:
          scan-type: 'fs'
          scan-ref: '.'
          scanners: 'vuln'
          severity: 'CRITICAL,HIGH'
          exit-code: '1' # Fails CI if High or Critical found
          ignore-unfixed: true
          trivyignores: '.trivyignore.yaml'

  iac-scan:
    name: IaC Misconfiguration Scan
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - name: Scan Terraform, Kubernetes manifests and Dockerfiles
        uses: aquasecurity/trivy-action@0.28.0
        with:
          scan-type: 'config'
          scan-ref: '.'
          severity: 'CRITICAL,HIGH'
          exit-code: '1'

  container-scan:
    name: Container Image Scan
    runs-on: ubuntu-latest
    timeout-minutes: 20
    permissions:
      contents: read
      security-events: write
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - name: Build Local Container Image
        env:
          IMAGE_TAG: test-image:${{ github.sha }}
        run: docker build -t "$IMAGE_TAG" .
      - name: Scan Image with Trivy
        uses: aquasecurity/trivy-action@0.28.0
        with:
          image-ref: test-image:${{ github.sha }}
          format: 'sarif'
          output: 'trivy-image.sarif'
          exit-code: '1'
          severity: 'CRITICAL,HIGH'
          ignore-unfixed: true
      - name: Upload SARIF to GitHub Code Scanning
        uses: github/codeql-action/upload-sarif@v3
        if: always() && github.event.pull_request.head.repo.fork != true
        with:
          sarif_file: trivy-image.sarif
          category: trivy-image
```

Notes on the workflow:
- **Diff-aware SAST**: `--baseline-commit` reports only findings not present at the base commit, so a PR is judged on what it introduces. The full scan on `main` and on the schedule still records everything.
- **`--error`** makes Semgrep exit non-zero when it reports findings; without it the step is decorative. `--severity ERROR` limits the blocking set to the rules the team has agreed are high-confidence; lower severities are reported by the non-blocking nightly run.
- **`ignore-unfixed: true`** removes findings with no available fix from the *gate* (nobody can act on them in a PR). They remain a risk: track them through the nightly report and reconsider the base image or dependency if they persist.
- **Fork pull requests** receive a read-only token, so SARIF upload is skipped for them; the job's exit code still gates the PR.
- **The newer Gitleaks CLI** names the history scan `gitleaks git`; `detect` is the long-standing form. Check the help output of the version you pin.
- Language-ecosystem auditors (`npm audit --audit-level=high`, `pip-audit`, `cargo audit`, `govulncheck ./...`) can replace or complement the generic SCA job; `govulncheck` in particular reports only vulnerabilities in functions the code actually calls.

### 3.1 Pre-commit Hooks

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/gitleaks/gitleaks
    rev: v8.21.2
    hooks:
      - id: gitleaks
  - repo: https://github.com/semgrep/pre-commit
    rev: v1.96.0
    hooks:
      - id: semgrep
        args: ["--config", ".semgrep/", "--error", "--skip-unknown-extensions"]
```

Pre-commit hooks are a convenience, not a control: they can be skipped with `--no-verify` and are absent on fresh clones until installed. CI repeats every check. Keep local hooks under a few seconds (local custom rules only, not the full registry rulesets) or developers will disable them.

### 3.2 When a Secret Is Found

Removing the line in a follow-up commit does not help; the value is in history and possibly in forks, clones, CI logs and caches. The order is: **revoke/rotate the credential first**, then review access logs for use during the exposure window, then (optionally) rewrite history. A secret that reached a remote is treated as compromised regardless of repository visibility (R-064).

### 3.3 DAST Against a Preview Environment

```bash
# Passive baseline scan (spider + passive rules, no active attacks). Exit code is non-zero on WARN/FAIL.
TARGET_URL="https://pr-1234.preview.internal.example"
docker run --rm -v "$PWD/zap:/zap/wrk:rw" ghcr.io/zaproxy/zaproxy:stable \
  zap-baseline.py -t "$TARGET_URL" -c zap-rules.tsv -r zap-report.html -m 5

# Property-based API fuzzing from the OpenAPI document
schemathesis run "${TARGET_URL}/openapi.json" --checks all
```

DAST rules of engagement: scan only environments you own and that hold no production data; run active scans (which submit attack payloads and can create or delete data) on dedicated environments, never against production without explicit approval; give the scanner an authenticated session, otherwise it tests only the login page; rate-limit and WAF rules may need an allowlist for the scanner or it measures the WAF, not the application.

---

## 4. Triage SLAs & Security Policy Standards

| Finding Severity | CVSS Score | Remediation SLA | CI Blocking Behavior |
| :--- | :--- | :--- | :--- |
| **Critical** | 9.0 - 10.0 | $\le 24\text{ hours}$ | Hard Block (PR cannot merge; production deployment blocked) |
| **High** | 7.0 - 8.9 | $\le 7\text{ days}$ | Hard Block (PR cannot merge unless a time-boxed, approved exemption is recorded) |
| **Medium** | 4.0 - 6.9 | $\le 30\text{ days}$ | Warning (PR permitted, tickets generated automatically) |
| **Low** | 0.1 - 3.9 | $\le 90\text{ days}$ | Informational (Tracked in monthly security review) |

The SLA durations are a common starting policy, not a standard; set them with the security owner and adjust for exposure. CVSS base score measures intrinsic severity, not the risk to *this* system, so prioritize within a band using context:

| Signal | Effect on priority |
| :--- | :--- |
| Listed as known-exploited (e.g. the CISA KEV catalog) or a high exploit-prediction score (EPSS) | Raise: treat as urgent irrespective of band |
| Vulnerable function is reachable from application code; component is internet-facing | Raise |
| Dev/test-only dependency, not shipped in the runtime artifact | Lower (still fix; build-time compromise matters) |
| Vulnerable code path not reachable, or mitigated by configuration | Lower, with a recorded justification (a VEX statement is the machine-readable form) |
| No fix available | Cannot gate; decide between mitigation, replacement and accepted risk with an expiry |

### 4.1 Baseline Strategy for Adopting a Scanner on an Existing Codebase

Turning on a blocking gate against years of existing findings fails every PR and teaches the team to bypass it. Adopt in stages:

1. **Observe**: run the scanner on `main` non-blocking, upload results (SARIF), and measure volume and false-positive rate per rule.
2. **Prune rules**: disable rules that are noisy for this codebase; keep the set small and high-confidence. A rule that is wrong more often than right costs more than it finds.
3. **Baseline**: record existing findings (the platform's alert state, a baseline file, or diff-aware mode against the base commit). The gate applies to **new** findings only.
4. **Block new High/Critical** on PRs. Announce the date in advance.
5. **Burn down the backlog** by SLA, starting with reachable and internet-facing findings; ratchet the gate (add Medium, add rules) only as the backlog shrinks.
6. **Review the ignore list** on a schedule: every suppression has an owner, a reason and an expiry.

### 4.2 False-Positive Handling

| Mechanism | Scope | Use when | Requirements |
| :--- | :--- | :--- | :--- |
| Inline suppression (`# nosemgrep: rule-id`, `// nosemgrep: rule-id`) | One line | The code is safe for a reason visible at that line | Rule ID named explicitly (no blanket suppressions) and a justification comment; reviewed like code |
| Path exclusion (`.semgrepignore`, scanner `--skip-dirs`) | Directory | Generated code, vendored third-party code, test fixtures with deliberate bad examples | Never exclude application source directories wholesale |
| Rule tuning (`pattern-not`, sanitizers, `paths.exclude` in the rule) | All matches of a rule | The rule misunderstands an idiom used across the codebase | Preferred over many inline suppressions: fix the rule once |
| Vulnerability ignore file with expiry | One CVE (optionally one package) | Not exploitable in context, or no fix and risk accepted | Reason and expiry date; expiry forces re-evaluation |
| Alert dismissal in the platform ("false positive", "won't fix", "used in tests") | One alert | Triage decisions made in the code-scanning UI | Dismissal reason required; periodic audit of dismissals |

```yaml
# .trivyignore.yaml — every entry carries a reason and an expiry
vulnerabilities:
  - id: CVE-2024-00000
    paths:
      - "package-lock.json"
    statement: "Vulnerable parser function is not reachable; input is produced only by our build. Reassess on expiry."
    expired_at: 2027-01-31
misconfigurations:
  - id: AVD-AWS-0089
    paths:
      - "infra/modules/static-site/main.tf"
    statement: "Bucket access logging intentionally disabled for the public static-asset bucket; CDN logs cover it."
```

A suppressed finding is a decision with an owner. If more than a handful of suppressions accumulate for one rule, the rule is wrong for this codebase: tune or remove it. The CVE and check identifiers above are placeholders showing the file shape.

### 4.3 SARIF Upload and Result Aggregation

SARIF is the interchange format most scanners can emit and code-scanning platforms ingest. Uploading everything to one place gives deduplication, PR annotations, dismissal workflow and history.

- Give each tool (and each scan target) a distinct `category`; uploads with the same category replace each other for a given ref, and different categories coexist.
- The upload step needs `security-events: write` and should run with `if: always()` so results are recorded even when the scan step fails the job.
- Results are matched across commits by fingerprint, so an alert is "fixed" when it disappears from the default branch scan — which requires the scan to run on every push to the default branch, not only on PRs.
- Platforms impose limits on SARIF file size and results per run; a scan that exceeds them is a sign the ruleset needs pruning, not that the limit needs working around.
- To make code-scanning results merge-blocking independent of the job's exit code, use the platform's branch ruleset for code scanning (threshold by severity) where available.

---

## 5. Custom Semgrep Rule Examples

Registry rulesets catch generic flaws. The highest-value rules are usually organization-specific: "never call X without Y", "use our wrapper instead of the raw client", "this deprecated helper is banned". Custom rules live in the repository (here `.semgrep/`) and are reviewed and tested like code.

### 5.1 Pattern rule: SQL built by string formatting (Python)

```yaml
rules:
  - id: python-sql-string-built-query
    languages: [python]
    severity: ERROR
    message: >-
      SQL statement is built with string formatting. Use a parameterized query:
      cursor.execute("SELECT ... WHERE id = %s", (value,)).
    metadata:
      category: security
      cwe: "CWE-89: SQL Injection"
      confidence: HIGH
    pattern-either:
      - pattern: $CURSOR.execute(f"...", ...)
      - pattern: $CURSOR.execute("..." % $ARGS, ...)
      - pattern: $CURSOR.execute("...".format(...), ...)
      - pattern: $CURSOR.execute("..." + $VALUE, ...)
```

### 5.2 Taint rule: request data reaching a shell command (JavaScript/TypeScript)

```yaml
rules:
  - id: express-request-to-shell
    mode: taint
    languages: [javascript, typescript]
    severity: ERROR
    message: >-
      HTTP request data flows into a shell command. Use execFile/spawn with an
      argument array and validate the value against an allowlist.
    metadata:
      category: security
      cwe: "CWE-78: OS Command Injection"
    pattern-sources:
      - pattern-either:
          - pattern: $REQ.query
          - pattern: $REQ.body
          - pattern: $REQ.params
          - pattern: $REQ.headers
    pattern-sanitizers:
      - pattern: allowlistedCommandArg(...)
    pattern-sinks:
      - pattern-either:
          - pattern: child_process.exec(...)
          - pattern: child_process.execSync(...)
          - pattern: exec(...)
          - pattern: execSync(...)
```

### 5.3 Organization rule: enforce the tenant-scoped data-access wrapper

```yaml
rules:
  - id: require-tenant-scoped-query
    languages: [typescript]
    severity: ERROR
    message: >-
      Direct db.query() bypasses tenant scoping. Use tenantDb(ctx).query(), which
      sets the tenant for row-level security before running the statement.
    metadata:
      category: security
      cwe: "CWE-639: Authorization Bypass Through User-Controlled Key"
    patterns:
      - pattern: db.query(...)
      - pattern-not-inside: |
          function runMigration(...) { ... }
    paths:
      include:
        - "src/**"
      exclude:
        - "src/db/tenant-db.ts"
        - "**/*.test.ts"
```

### 5.4 Organization rule: TLS verification disabled (Python)

```yaml
rules:
  - id: python-requests-verify-disabled
    languages: [python]
    severity: ERROR
    message: TLS certificate verification is disabled. Remove verify=False and trust the CA bundle instead.
    metadata:
      category: security
      cwe: "CWE-295: Improper Certificate Validation"
    pattern-either:
      - pattern: requests.$METHOD(..., verify=False, ...)
      - pattern: httpx.$METHOD(..., verify=False, ...)
      - pattern: httpx.Client(..., verify=False, ...)
```

### 5.5 Testing rules

A rule without tests silently stops matching when someone edits it. Semgrep's test mode reads annotated fixtures placed next to the rule file (`.semgrep/python-sql-string-built-query.py` beside `.semgrep/python-sql-string-built-query.yaml`):

```python
def find_user(cursor, user_id: str, table_suffix: str):
    # ruleid: python-sql-string-built-query
    cursor.execute(f"SELECT * FROM users WHERE id = {user_id}")

    # ruleid: python-sql-string-built-query
    cursor.execute("SELECT * FROM users_" + table_suffix)

    # ok: python-sql-string-built-query
    cursor.execute("SELECT * FROM users WHERE id = %s", (user_id,))
```

```bash
# Fails if any `ruleid:` line is not matched or any `ok:` line is matched
semgrep scan --test .semgrep/
# Validate rule syntax
semgrep scan --validate --config .semgrep/
```

Rule-writing guidance: start from a real bug or review comment; write the `ok:` cases first (they define the false-positive boundary); prefer taint mode when the danger is "untrusted data reaches sink" and plain patterns when the API call itself is always wrong; keep the message actionable by stating the replacement; set new rules to non-blocking for a week and review matches before promoting them to the gate.

---

## 6. License Compliance

License obligations attach to **distribution**, so the same dependency can be acceptable in an internal service and a problem in shipped software. The policy belongs to legal/compliance; the pipeline's job is to detect and enforce it (R-126). The table is a typical engineering starting point, not legal advice.

| License class | Examples | Typical policy for proprietary products | Why |
| :--- | :--- | :--- | :--- |
| Permissive | MIT, BSD-2/3-Clause, Apache-2.0, ISC | Allowed; preserve notices (Apache-2.0 also has NOTICE-file and patent terms) | Few obligations beyond attribution |
| Weak copyleft | LGPL, MPL-2.0, EPL | Allowed with conditions; review linking/modification | Obligations apply to the library (or modified files), not usually the whole product, depending on how it is combined |
| Strong copyleft | GPL-2.0/3.0 | Blocked in distributed binaries unless approved | Distribution of a combined work can require releasing source under the same license |
| Network copyleft | AGPL-3.0 | Blocked by default, including for SaaS | Obligations can be triggered by offering the software over a network, without distribution |
| Source-available / non-commercial / custom | BUSL, SSPL, Commons Clause, "non-commercial" terms | Case-by-case legal review | Usage restrictions (competing services, production use) vary by text |
| No license / unknown | Missing `LICENSE`, unrecognized text | Blocked until clarified | No license means no grant of rights |

```bash
# Fail on licenses the default policy classifies as forbidden/restricted; tune the classification in trivy.yaml
trivy fs --scanners license --severity HIGH,CRITICAL --exit-code 1 .

# Rust: policy as code (allow/deny lists, exceptions) checked in CI
cargo deny check licenses
```

Practices: scan the resolved dependency tree from lockfiles (a permissive direct dependency can pull in a copyleft transitive one); distinguish runtime dependencies from dev-only tooling in policy; generate the attribution/NOTICE file from the SBOM (R-124) at release; re-check on dependency updates, because projects do relicense between versions; and record approved exceptions with scope and owner in the same reviewed ignore mechanism used for vulnerabilities.

---

## 7. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Non-Blocking Security Scans** | Running scans with `continue-on-error: true` | Critical vulnerabilities merge to main unaddressed | Configure scanners with a failing exit code on new High/Critical findings |
| **Ignoring Transitive Dependencies** | Scanning only direct dependencies in `package.json` | Vulnerable transitive packages go undetected | Always scan full lockfiles (`package-lock.json`, `uv.lock`, `poetry.lock`) |
| **Scanning Without Secret Detection** | Relying only on SAST and omitting secret scanners | API keys and private certs leaked into git history | Mandate Gitleaks or TruffleHog in pre-commit and CI, plus platform push protection |
| **Big-Bang Gate on Legacy Code** | Enabling a blocking scanner without a baseline | Every PR fails on old findings; the gate is disabled within days | Baseline first, block only new findings, ratchet over time |
| **Unpinned Scanner** | `uses: vendor/scanner-action@master` or `:latest` images | A compromised or changed scanner runs with full source access; results change between runs | Pin actions by SHA and images by digest; update through reviewed PRs |
| **Suppressions Without Expiry or Reason** | Quick unblock under deadline | Ignore file grows into a permanent blind spot | Reason, owner and expiry on every suppression; scheduled review |
| **Deleting a Leaked Secret Instead of Rotating** | Treating the commit as the problem | Credential remains valid and exposed in history | Revoke and rotate first, then clean up |
| **Scan Only at Build Time** | No scheduled rescan | Newly disclosed CVEs in deployed images go unnoticed | Nightly rescan of running digests against fresh advisory data |
| **Gating on Unfixable Findings** | Severity gate without `ignore-unfixed` or triage path | Builds blocked on issues no PR can resolve; pressure to disable the gate | Gate on fixable findings; track unfixed ones with an explicit risk decision |
| **Active DAST Against Shared or Production Data** | Convenience target | Data corruption, mass emails, lockouts | Dedicated environment with synthetic data and an authenticated test user |
| **Treating a Green Scan as "Secure"** | Scanner coverage mistaken for assurance | Authorization and business-logic flaws ship | Pair scanning with negative authorization tests and review (R-269) |
| **Two Scanners, Zero Triage** | Tool sprawl | Duplicate findings nobody owns | One aggregation point (SARIF/code scanning) and a named triage owner |

---

## 8. Verification Checklist & Production Audit

- [ ] Secret detection (Gitleaks or equivalent) runs in pre-commit hooks and on every PR commit range, with a scheduled full-history scan.
- [ ] A documented procedure exists for leaked credentials: revoke/rotate, audit usage, then clean history.
- [ ] SAST scanning (Semgrep or equivalent) runs diff-aware on PRs and in full on the default branch, with SARIF output uploaded under a distinct category.
- [ ] SCA tools scan lockfiles and block merges on new fixable High and Critical CVEs.
- [ ] Container images are scanned by digest before pushing to production registries, and deployed digests are rescanned on a schedule.
- [ ] IaC (Terraform, Kubernetes manifests, Dockerfiles) is scanned on change, preferably against the rendered plan.
- [ ] DAST baseline runs against preview or staging environments with an authenticated session; active scans are confined to dedicated environments.
- [ ] Every scanner action and image is pinned to an immutable reference.
- [ ] Each suppression (inline, ignore file, dismissal) names the rule or CVE, has a reason and an expiry, and is reviewed periodically.
- [ ] Custom rules have `ruleid`/`ok` test fixtures and `semgrep scan --test` runs in CI.
- [ ] Severity SLAs are agreed with the security owner and overdue findings are reported.
- [ ] License policy is defined by the responsible function and enforced from lockfiles in CI.
- [ ] Dependencies are kept up to date via automated Renovate or Dependabot PRs.
- [ ] No scan step uses `continue-on-error` without a compensating blocking control.

<!-- devskill:eof path=pipelines/security-scanning-sast.md read-check=aa8be0 -->
