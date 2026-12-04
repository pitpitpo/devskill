# ⚙️ Automated Software Factory Pipeline Blueprint (`pipelines/software-factory-pipeline.md`)

> **Classification**: Universal End-to-End CI/CD, Supply Chain & Progressive Delivery Pipeline Standard  
> **Applies To**: Any Language, Framework, Containerized Service, Library, Web/Mobile/Desktop App, or Infrastructure Repo  
> **Companion Architecture**: [`../agents/software-factory.md`](../agents/software-factory.md)  
> **Governing Rules**: **R-153**–**R-162**, **R-267**–**R-271**, **R-278**–**R-282**  
> **Version Policy**: Evergreen pipeline blueprint. Pin all CI actions to verified full commit SHAs and resolve runtime/tool versions dynamically from the project manifest or current stable/LTS releases (`R-281`, `R-282`).  

---

## 1. Purpose & Scope

A Software Factory succeeds or fails on its **deterministic pipeline backbone**. Whether code is authored by a senior engineer, a supervised PR agent, or a lights-out factory fleet, **every commit travels down the exact same automated assembly line** with zero manual snowflake steps, zero bypass flags, and cryptographic proof from source commit to live production traffic.

This blueprint specifies the complete, stack-agnostic production pipeline integrating:
1. **Spec & Governance Gate** (Frozen requirement ledger, static hygiene, rule-file change detection).
2. **Hermetic Build & Multi-Tier Verification** (Unit, Integration/Testcontainers, Digital Twin Universe, Isolated Holdout Scenarios, Browser/API QA).
3. **Supply Chain Security Factory** (SAST, Secrets, SCA, SBOM, SLSA Build Provenance, Cosign Keyless Signing, Policy-as-Code).
4. **GitOps Progressive Delivery & Self-Healing Rollback** (Pinned digest promotion, Canary/Blue-Green traffic shifting, real-time SLO telemetry gate).

---

## 2. Core Philosophy & Golden Rules

> **"One Paved Pipeline for Humans and Agents Alike: Fail Fast Locally, Verify Independently in Isolation, Sign Every Artifact Cryptographically, Promote Declaratively via GitOps, and Roll Back Automatically on Telemetry Drift."**

1. **Zero Manual ClickOps**: Production deployments occur ONLY when the pipeline commits a cryptographically signed, SHA-256-pinned artifact digest to the declarative GitOps repository.
2. **Pin CI Actions by Immutable Commit SHA**: Never reference third-party workflow actions by mutable branch/major tags (e.g., `@main` or unpinned tags) in security-sensitive workflows—pin exact commit SHAs with Renovate/Dependabot automated rotation.
3. **Least-Privilege Ephemeral Identity (OIDC)**: Use short-lived OIDC federation (GitHub/GitLab OIDC → Cloud IAM / Sigstore Fulcio) rather than static long-lived cloud access keys or signing keys.
4. **Fail-Closed Pipeline Stages**: Every stage exits non-zero on missing artifacts, scanner crashes, or policy violations—never wrap security gates in `continue-on-error: true`.
5. **Version-Agnostic Execution**: Resolve language toolchains from repo version files (`.tool-versions`, `mise.toml`, `.nvmrc`, `pyproject.toml`, `rust-toolchain.toml`, `go.mod`, `global.json`)—never hardcode stale tool versions in pipeline templates.

---

## 3. Pipeline Stage Topology & Latency Budgets

```
                         FACTORY PIPELINE STAGES
  [Push / PR / Factory Dispatch]
       │
       ├──► Stage 1: Fast Pre-Flight Gate (< 2 min)
       │     ├─ DevSkill CI Gate (`scripts/ci-gate.sh`) + Frozen Ledger Gate
       │     ├─ Secret Scan (Gitleaks) + Formatter / Linter / Strict Typecheck
       │     └─ Governance Guard (Flag sensitive paths for mandatory human sign-off)
       │
       ├──► Stage 2: Build & Deterministic Test Matrix (< 8 min, parallel)
       │     ├─ Hermetic Build (frozen lockfile, `--ignore-scripts` where supported)
       │     ├─ Unit + Property-Based + Mutation Gate (on changed modules)
       │     └─ Real-Dependency Integration (Testcontainers / Ephemeral DB)
       │
       ├──► Stage 3: Independent Evaluation Wall (< 12 min, isolated runner)
       │     ├─ Boot Digital Twin Universe (DTU) local behavioral clones
       │     ├─ Execute Isolated Holdout Scenarios (read-restricted suite)
       │     └─ Live Surface QA (Playwright E2E / API Contract / Perf Budgets)
       │
       ├──► Stage 4: Supply Chain & Artifact Factory (< 5 min)
       │     ├─ SAST (Semgrep / CodeQL) + Container/SCA Scan (Trivy, 0 Crit/High)
       │     ├─ Multi-Stage Rootless Container Build → Push Immutable Digest
       │     ├─ Generate SBOM (Syft CycloneDX) + Attest SLSA Provenance
       │     └─ Keyless Sign Digest & SBOM (Cosign / Sigstore) + OPA Policy Check
       │
       └──► Stage 5: GitOps Promotion & Progressive Delivery
             ├─ Open/Auto-Merge GitOps Manifest PR with `image@sha256:...`
             ├─ Cluster Admission Controller verifies Cosign Signature + Kyverno/OPA
             ├─ Canary Rollout (1% → 10% → 50% → 100%) with Automated Metric Analysis
             └─ Instant Auto-Rollback + Incident Ticket on Error/Latency SLO Burn
```

---

## 4. Concrete Universal Pipeline Blueprints

### 4.1 Stack-Agnostic Software Factory Workflow Skeleton (GitHub Actions)

*(Replace `<PINNED_COMMIT_SHA>` with verified current commit SHAs from official action repositories per `R-282`; resolve language toolchains from your repository's version manifest.)*

```yaml
# .github/workflows/software-factory.yml
name: Software Factory Production Pipeline

on:
  pull_request:
    branches: [main]
  push:
    branches: [main]

permissions:
  contents: read

concurrency:
  group: factory-${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}

jobs:
  preflight_and_governance:
    name: "1. Pre-Flight, Hygiene & Ledger Gate"
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<PINNED_COMMIT_SHA>
        with:
          fetch-depth: 0

      - name: Run DevSkill Static Quality Gate
        run: ./scripts/ci-gate.sh

      - name: Enforce Frozen Requirement Ledger (When Present)
        run: |
          if [ -f .devskill/requirements.json ]; then
            python3 scripts/req-ledger.py gate .devskill/requirements.json --require-frozen
          fi

      - name: Scan for Committed Secrets
        run: gitleaks detect --source . --no-banner --redact

      - name: Flag High-Blast-Radius Paths for Human Governance
        run: |
          git diff --name-only origin/main...HEAD | grep -E \
            '^(AGENTS\.md|CLAUDE\.md|SKILL\.md|\.mcp\.json|\.github/workflows/|infra/|migrations/)' \
            && echo "HIGH_RISK_CHANGE=true" >> "$GITHUB_ENV" || true

  build_and_test:
    name: "2. Hermetic Build, Typecheck & Integration"
    needs: preflight_and_governance
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<PINNED_COMMIT_SHA>
      # Configure toolchain strictly from repository manifest (.tool-versions / mise.toml / lockfile)
      - name: Execute Repository Golden Path Verification
        run: |
          make install-frozen
          make lint
          make typecheck
          make test-unit
          make test-integration
          make build

  evaluation_wall:
    name: "3. Independent Holdout Scenarios & Digital Twin Universe"
    needs: build_and_test
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<PINNED_COMMIT_SHA>
        with:
          path: app

      # Holdout suite is fetched ONLY in this isolated evaluation job — never in builder sandboxes
      - name: Checkout Isolated Holdout Scenarios
        uses: actions/checkout@<PINNED_COMMIT_SHA>
        with:
          repository: ${{ vars.HOLDOUT_SCENARIOS_REPO }}
          token: ${{ secrets.HOLDOUT_READ_TOKEN }}
          path: holdouts

      - name: Boot Digital Twin Universe & Run Holdouts
        run: |
          docker compose -f app/tests/dtu/compose.yaml up -d --wait
          trap 'docker compose -f app/tests/dtu/compose.yaml down -v' EXIT
          ./holdouts/run-scenarios.sh --target http://127.0.0.1:8080

  supply_chain_and_sign:
    name: "4. Build Image, SBOM, SLSA Provenance & Cosign"
    needs: evaluation_wall
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
      id-token: write        # Required for keyless Sigstore/Cosign & SLSA OIDC
      attestations: write
    outputs:
      image_digest: ${{ steps.build.outputs.digest }}
    steps:
      - uses: actions/checkout@<PINNED_COMMIT_SHA>

      - name: Build, Scan & Push Rootless Image by Digest
        id: build
        run: |
          IMAGE="${{ vars.REGISTRY_IMAGE }}"
          docker build --provenance=mode=max --sbom=true -t "${IMAGE}:sha-${GITHUB_SHA}" .
          trivy image --exit-code 1 --severity CRITICAL,HIGH --ignore-unfixed "${IMAGE}:sha-${GITHUB_SHA}"
          docker push "${IMAGE}:sha-${GITHUB_SHA}"
          DIGEST="$(docker inspect --format='{{index .RepoDigests 0}}' "${IMAGE}:sha-${GITHUB_SHA}")"
          echo "digest=${DIGEST}" >> "$GITHUB_OUTPUT"

      - name: Generate CycloneDX SBOM & Keyless Cosign Sign
        run: |
          syft "${{ steps.build.outputs.digest }}" -o cyclonedx-json=sbom.cdx.json
          cosign sign --yes "${{ steps.build.outputs.digest }}"
          cosign attest --yes --predicate sbom.cdx.json --type cyclonedx "${{ steps.build.outputs.digest }}"

      - name: Evaluate OPA Policy-as-Code Release Gate
        run: opa eval --fail-defined -d policy/release.rego -i sbom.cdx.json "data.release.deny[msg]"

  gitops_promote:
    name: "5. Declarative GitOps Promotion (Signed Digest Only)"
    needs: supply_chain_and_sign
    runs-on: ubuntu-latest
    steps:
      - name: Update GitOps Manifest with Immutable Digest
        run: |
          echo "Promoting verified signed artifact: ${{ needs.supply_chain_and_sign.outputs.image_digest }}"
          # Update Kustomize/Helm values with exact @sha256 digest and commit to GitOps repo
```

### 4.2 Policy-as-Code Admission Gate (OPA Rego)

```rego
# policy/release.rego — Fail-closed deployment admission policy
package release

deny[msg] {
  some container in input.spec.template.spec.containers
  not contains(container.image, "@sha256:")
  msg := sprintf("Container '%s' must pin an immutable @sha256 digest (no mutable tags)", [container.name])
}

deny[msg] {
  some container in input.spec.template.spec.containers
  not container.securityContext.runAsNonRoot
  msg := sprintf("Container '%s' must enforce securityContext.runAsNonRoot = true", [container.name])
}

deny[msg] {
  some container in input.spec.template.spec.containers
  not container.resources.limits.memory
  msg := sprintf("Container '%s' must declare explicit memory limits", [container.name])
}
```

### 4.3 Self-Healing Progressive Canary Rollout (Argo Rollouts)

```yaml
# gitops/rollout.yaml — Automated progressive traffic shift + SLO auto-rollback
apiVersion: argoproj.io/v1alpha1
kind: Rollout
metadata:
  name: core-api
spec:
  replicas: 6
  strategy:
    canary:
      analysis:
        templates:
          - templateName: golden-signals-slo
        startingStep: 1
      steps:
        - setWeight: 5
        - pause: { duration: 5m }
        - setWeight: 25
        - pause: { duration: 5m }
        - setWeight: 50
        - pause: { duration: 5m }
---
apiVersion: argoproj.io/v1alpha1
kind: AnalysisTemplate
metadata:
  name: golden-signals-slo
spec:
  metrics:
    - name: http-5xx-error-rate
      interval: 1m
      failureLimit: 2
      successCondition: result[0] < 0.005
      provider:
        prometheus:
          address: http://prometheus.monitoring.svc:9090
          query: |
            sum(rate(http_requests_total{app="core-api",status=~"5.."}[2m]))
            /
            clamp_min(sum(rate(http_requests_total{app="core-api"}[2m])), 1)
```

---

## 5. Multi-Ecosystem Golden Path Adaptation

Every project plugs into the exact same 5-stage factory pipeline by implementing six standard `Makefile` (or `justfile` / `Taskfile`) targets:

| Standard Target | Purpose | Examples by Ecosystem |
|---|---|---|
| `install-frozen` | Hermetic dependency install from committed lockfile | `npm ci --ignore-scripts`, `uv sync --frozen`, `cargo fetch --locked`, `go mod download`, `composer install --no-interaction`, `dotnet restore --locked-mode` |
| `lint` | Static style + security lint | `eslint`, `ruff check`, `golangci-lint`, `cargo clippy -- -D warnings`, `phpstan`, `detekt`, `shellcheck` |
| `typecheck` | Strict compile-time verification | `tsc --noEmit`, `mypy --strict`, `go vet ./...`, `swift build`, `dart analyze --fatal-infos` |
| `test-unit` | Fast deterministic isolated tests | `vitest run`, `pytest tests/unit`, `go test -race ./...`, `cargo test`, `dotnet test`, `pest` |
| `test-integration` | Real DB/broker tests via Testcontainers | `pytest tests/integration`, `npm run test:integration`, `cargo test --test '*'` |
| `build` | Production release artifact | `npm run build`, `cargo build --release`, `go build`, `dotnet publish`, `flutter build` |

---

## 6. Verification Checklist

- [ ] Every repository defines deterministic `install-frozen`, `lint`, `typecheck`, `test-unit`, `test-integration`, and `build` entrypoints.
- [ ] All third-party CI actions are pinned to immutable commit SHAs and OIDC replaces static cloud/signing keys.
- [ ] Builder sandboxes cannot read or alter Holdout Scenarios; DTU twins are used for external SaaS/API verification.
- [ ] Production container images are rootless, pinned by `@sha256` digest, scanned (0 Critical/High), accompanied by an SBOM + SLSA provenance, and signed with Cosign.
- [ ] Cluster admission enforces OPA/Kyverno policies and rejects unsigned or mutable-tag deployments.
- [ ] Progressive delivery runs automated Prometheus/OTel Golden-Signal analysis and triggers automatic rollback on SLO breach.

<!-- devskill:eof path=pipelines/software-factory-pipeline.md read-check=cb8211 -->
