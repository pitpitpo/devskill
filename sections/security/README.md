# 🛡️ Security Engineering Deep Dives (`sections/security/`)

> **Classification**: Cross-Cutting Security Engineering Standard  
> **Baseline**: The root guide [`../../security.md`](../../security.md) holds the per-category OWASP mitigations; these documents go deeper on four areas that need design work, not just a checklist.  
> **Applicability Scope**: Any service, pipeline, or data store that handles credentials, third-party code, or personal data  

---

## 1. Directory Overview

```
sections/security/
├── README.md                            # This index
├── threat-modeling.md                   # STRIDE, DFDs + trust boundaries, attack trees, LINDDUN, per-PR modeling
├── secrets-management-cryptography.md   # Secret stores, envelope encryption, rotation, workload identity, AEAD, TLS
├── supply-chain-security.md             # Lockfiles, SBOM, SLSA provenance, cosign, triage/VEX, CI hardening
└── privacy-data-protection.md           # Classification, retention/deletion, DSAR, pseudonymization, log redaction
```

## 2. Which Document to Open

| Situation | Start here |
|---|---|
| New service, new trust boundary, new data flow, or a PR touching authn/authz | [`threat-modeling.md`](threat-modeling.md) |
| Storing a credential, encrypting a column, signing a token, configuring TLS | [`secrets-management-cryptography.md`](secrets-management-cryptography.md) |
| Adding a dependency, building a release artifact, editing a CI workflow, triaging a CVE | [`supply-chain-security.md`](supply-chain-security.md) |
| Adding a field that describes a person, building export/delete, writing logs | [`privacy-data-protection.md`](privacy-data-protection.md) |
| Login, sessions, OAuth/OIDC, RBAC/ABAC/ReBAC, tenant isolation | [`../backend/auth-identity-iam.md`](../backend/auth-identity-iam.md) |

## 3. Shared Invariants

1. **Controls are verified, not asserted**: every mitigation named in a threat model, key policy, or retention schedule maps to a test, a CI check, or an alert that fails when the control is removed.
2. **Fail closed** (`R-232`): an unreachable KMS, policy engine, signature verifier, or consent store results in a rejected operation, never a permissive default.
3. **No long-lived static credentials where an identity can be federated** (`R-064`, `R-067`): workloads prove who they are and receive short-lived, scoped credentials.
4. **Data you do not hold cannot leak** (`R-077`): minimization and deletion are security controls, not only compliance tasks.

<!-- devskill:eof path=sections/security/README.md read-check=dd8de4 -->
