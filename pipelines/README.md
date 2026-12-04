# 🚀 CI/CD & Software Factory Pipelines (`pipelines/`)

This directory provides evergreen, production-grade CI/CD pipeline specifications, automated software factory assembly lines, supply-chain security scanners, and progressive deployment strategies.

> **Version Policy**: All pipeline blueprints are evergreen. Resolve language/tool versions from your repository's manifests and pin CI actions/base images to verified current commit SHAs and SHA-256 digests (`R-281`, `R-282`).

## Guides

- [`software-factory-pipeline.md`](software-factory-pipeline.md): End-to-end Automated Software Factory pipeline (Pre-Flight → Hermetic Build → Independent Holdout/DTU Evaluation Wall → SBOM/SLSA/Cosign Supply Chain → OPA Policy-as-Code → GitOps Canary + Auto-Rollback).
- [`github-actions.md`](github-actions.md): Complete enterprise GitHub Actions workflow (Lint → Typecheck → Test → Build → Scan → Deploy).
- [`gitlab-ci.md`](gitlab-ci.md): Multi-stage GitLab CI YAML, artifacts, cache keys, and environment deployments.
- [`security-scanning-sast.md`](security-scanning-sast.md): Integrating SAST/DAST/SCA, secret scanning, SBOMs, and artifact signing (Trivy, Gitleaks, Semgrep, Cosign, Syft).
- [`deployment-strategies.md`](deployment-strategies.md): Blue/Green, Canary, Rolling updates, and declarative GitOps (ArgoCD / Flux).

<!-- devskill:eof path=pipelines/README.md read-check=bf3b5c -->
