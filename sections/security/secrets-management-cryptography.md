# 🔑 Secrets Management & Applied Cryptography (`secrets-management-cryptography.md`)

> **Capability Focus**: Secret Stores (Vault / Cloud KMS & Secret Managers / SOPS / Sealed Secrets), Envelope Encryption, Key Rotation, Workload Identity & OIDC Federation, Password Hashing, AEAD, TLS, Token Signing, Crypto-Agility  
> **Version Policy**: Evergreen standard — algorithm guidance and tool flags change; verify current NIST/OWASP recommendations and current stable tool releases dynamically (`R-281`, `R-282`).  
> **Classification**: Cross-Cutting Security Engineering  
> **Applicability**: Backend, Platform, and DevOps Engineers; anyone storing a credential or encrypting data  
> **Governing Rules**: **R-064**, **R-065**, **R-066**, **R-067**, **R-076**, **R-082**, **R-127**, **R-185**, **R-231**, **R-232**  
> **Prerequisites**: Token and session design ([`../backend/auth-identity-iam.md`](../backend/auth-identity-iam.md)), CI hardening ([`supply-chain-security.md`](supply-chain-security.md))  

---

## 1. Title, Metadata & Scope

This document covers where secrets live, how workloads obtain them, how data is encrypted, and which primitives to use for which job. Recurring failures it addresses:

1. **Static long-lived credentials** — a cloud access key in a CI variable or a `.env` file that never rotates and works from anywhere.
2. **Encryption without key management** — AES applied correctly, with the key stored beside the ciphertext or baked into the image.
3. **Rotation that has never been exercised** — a documented procedure that fails the first time it is needed, during an incident.
4. **Misused primitives** — fast hashes for passwords, unauthenticated cipher modes, reused nonces, signatures verified without pinning the algorithm.
5. **Hand-rolled constructions** — custom token formats, home-made key derivation, "encrypt then base64 then XOR".

Out of scope: protocol design, and login/session flows (see the IAM document linked above).

---

## 2. Core Philosophy & Golden Rules

> **"Prefer an identity to a secret, a short-lived secret to a long-lived one, and a managed key to a key you can read. Compose vetted primitives; never invent one."**

1. **No secret is better than a well-stored secret.** If the platform can prove a workload's identity (OIDC token from CI, Kubernetes service account token, instance role), federate that identity for short-lived credentials instead of storing a key.
2. **Secrets never enter source control, images, or logs** (`R-064`). Configuration references a secret by name; the value is injected at runtime.
3. **A leaked secret is rotated first and investigated second.** Removing it from git history does not un-leak it.
4. **Every secret has an owner, a scope, and a rotation path that has been run.** Scope means one environment, one service, minimum permissions (`R-067`).
5. **Keys are separated from the data they protect.** Data encryption keys (DEKs) are wrapped by a key encryption key (KEK) held in a KMS/HSM that the application can call but not export from.
6. **Authenticated encryption only** (`R-066`): AES-256-GCM or ChaCha20-Poly1305, with a unique nonce per encryption under a given key, and associated data binding the ciphertext to its context.
7. **Passwords are hashed with a memory-hard function** (`R-065`); general-purpose hashes are for integrity, not passwords.
8. **Pin algorithms on verification.** The verifier decides which algorithms are acceptable; the token or message header never does.
9. **Record algorithm and key version with every ciphertext and signature** so they can be migrated (`R-231`).
10. **Fail closed** (`R-232`): if the KMS, secret store, or JWKS endpoint is unreachable and no valid cached material exists, the operation fails.

---

## 3. Architecture & Secret / Key Flow (diagram)

```
        Workload identity → short-lived credential → secret / key use

 ┌──────────────────────────┐   1. platform-signed identity token (OIDC JWT:
 │ Workload                 │      issuer, subject = repo/branch or ns/serviceaccount,
 │ (CI job / pod / function)│      audience, short expiry)
 └────────────┬─────────────┘
              │ 2. exchange token
              ▼
 ┌──────────────────────────┐   Trust policy checks issuer + audience + subject.
 │ Cloud IAM / Vault auth   │   Returns credentials valid for minutes to an hour.
 └────────────┬─────────────┘
              │ 3. short-lived credential
      ┌───────┴────────────────────────────┐
      ▼                                    ▼
 ┌──────────────────────┐        ┌───────────────────────────────┐
 │ Secret store         │        │ KMS / HSM (KEK never leaves)  │
 │ get(secret, version) │        │ GenerateDataKey / Decrypt     │
 └──────────┬───────────┘        └───────────────┬───────────────┘
            │ 4a. secret value                   │ 4b. plaintext DEK + wrapped DEK
            ▼                                    ▼
 ┌─────────────────────────────────────────────────────────────────┐
 │ Application memory: use, cache briefly, never log, never persist│
 │ Ciphertext record = version ‖ key-id ‖ wrapped DEK ‖ nonce ‖ ct │
 └─────────────────────────────────────────────────────────────────┘
```

### 3.1 Secret store decision table

| Option | What it is | Choose when | Avoid when / cost |
|---|---|---|---|
| **Cloud secret manager** (AWS Secrets Manager, GCP Secret Manager, Azure Key Vault) | Managed store with IAM-based access, versioning, audit log, optional rotation hooks | Single-cloud workloads; default choice for application secrets | Multi-cloud needs one abstraction; per-secret and per-call pricing adds up with many secrets |
| **HashiCorp Vault** (or a compatible fork) | Self-run or hosted secrets platform: dynamic credentials, PKI, transit encryption, many auth methods | Multi-cloud/on-prem; need dynamic per-request DB credentials or an internal CA | You must operate it (HA, unseal, upgrades, backup) unless hosted; it becomes a tier-0 dependency |
| **Cloud KMS** | Key service: encrypt/decrypt/sign with non-exportable keys | Envelope encryption KEKs, signing keys, wrapping secrets for SOPS | Not a secret store — it holds keys, not arbitrary values; direct encrypt has small payload limits |
| **SOPS** (+ KMS or age) | Encrypts values inside YAML/JSON/env files; ciphertext committed to git | GitOps where config and secrets are reviewed together; small teams; bootstrap secrets | Rotation means re-encrypt and commit; no dynamic secrets; decrypt permission equals read on all values in the file |
| **Sealed Secrets** | Kubernetes controller; secrets encrypted to a cluster key, committed as `SealedSecret` | Kubernetes-only GitOps without an external store | Ciphertext is bound to one cluster's key (back up that key); no central audit of reads |
| **External Secrets Operator / CSI secrets driver** | Syncs or mounts values from an external store into the cluster | Kubernetes workloads with a cloud store or Vault as source of truth | Synced values land in Kubernetes `Secret` objects — enable encryption at rest for the cluster datastore and restrict RBAC |
| **CI platform secrets** | Encrypted variables exposed to jobs | Third-party tokens with no federation option | Cloud credentials — use OIDC federation instead; anything a fork-triggered job could reach |
| **`.env` file on a developer machine** | Local plaintext | Local development with non-production, low-value credentials only | Any shared, staging, or production use; never committed |

Decision order: (1) can the credential be eliminated with workload identity? (2) if not, can it be dynamic (issued per workload, expiring)? (3) if not, store it in a managed store with versioning and an exercised rotation; (4) use git-committed ciphertext (SOPS/Sealed Secrets) when GitOps review of secret *changes* matters more than central read auditing.

### 3.2 Primitive selection table

| Job | Use | Do not use |
|---|---|---|
| Store user passwords | Argon2id; bcrypt or scrypt where Argon2id is unavailable | MD5/SHA-1/SHA-2 alone, unsalted hashes, reversible encryption |
| Encrypt data at rest | AES-256-GCM or ChaCha20-Poly1305 via envelope encryption | ECB, CBC without a MAC, a static IV, one key for everything |
| Many encryptions with random nonces under one key | XChaCha20-Poly1305 (192-bit nonce), or rotate DEKs so each encrypts few messages | AES-GCM with random 96-bit nonces under a single long-lived key at very high volume |
| Derive keys from a high-entropy secret | HKDF with a distinct `info` per purpose | Reusing one key for encryption and MAC; plain hash of key ‖ label |
| Derive a key from a password | Argon2id or scrypt with a per-user salt | A single hash iteration |
| Message authentication with a shared key | HMAC-SHA-256, constant-time compare (`R-076`, `R-185`) | `hash(key + message)`; `==` comparison |
| Signatures / tokens across services | Ed25519 (EdDSA) or ECDSA P-256; RSA ≥ 3072 for compatibility | HS256 where verifiers should not be able to mint; RSA PKCS#1 v1.5 encryption |
| Random tokens, nonces, salts | OS CSPRNG (`secrets`, `crypto.randomBytes`, `crypto/rand`) (`R-082`) | `random`, `Math.random`, timestamps, UUIDv1 |
| Transport | TLS 1.3 (1.2 minimum with ECDHE + AEAD suites) | Disabled certificate verification, self-managed cipher lists copied from old posts |
| Opaque lookup of a secret value (API key, reset token) | Store SHA-256 or HMAC of a ≥ 128-bit random token | Storing the raw token; slow password hashes for high-entropy tokens (unnecessary cost) |

---

## 4. Concrete Production Code & Patterns

### 4.1 Workload identity instead of static cloud keys (CI)

The CI platform issues a signed OIDC token describing the job; the cloud role's trust policy accepts only tokens whose subject matches a specific repository and ref. No cloud key is stored anywhere.

```yaml
name: deploy
on:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: production
    permissions:
      contents: read
      id-token: write # required to request the OIDC token; grants no repo access
    steps:
      # Pin third-party actions to a full commit SHA you have verified.
      # The SHAs below are illustrative placeholders, not real release commits.
      - uses: actions/checkout@0000000000000000000000000000000000000000
        with:
          persist-credentials: false
      - uses: aws-actions/configure-aws-credentials@1111111111111111111111111111111111111111
        with:
          role-to-assume: ${{ vars.DEPLOY_ROLE_ARN }}
          aws-region: eu-west-1
          role-session-name: deploy-${{ github.run_id }}
          role-duration-seconds: 900
      - run: ./scripts/deploy.sh
```

The trust policy is where the security lives. Restrict **audience** and **subject**; a policy that checks only the issuer lets any repository on the CI platform assume the role.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": "repo:acme-org/billing-api:environment:production"
        }
      }
    }
  ]
}
```

The same pattern applies at runtime: Kubernetes projected service account tokens federated to cloud IAM (IRSA / EKS Pod Identity, GKE Workload Identity, Azure Workload Identity), SPIFFE/SPIRE identities for service-to-service mTLS, and Vault's JWT/Kubernetes auth methods. In each case bind the role to one namespace + service account, not to the whole cluster.

### 4.2 Envelope encryption with a KMS-wrapped DEK (Python)

Each record (or each tenant, see §5) gets a DEK generated by the KMS. The plaintext DEK encrypts locally and is discarded; the wrapped DEK is stored with the ciphertext. The serialized format carries a version byte so the algorithm can change later.

```python
"""Envelope encryption: AES-256-GCM data keys wrapped by an AWS KMS key."""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass

import boto3
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT_V1 = 1  # v1 = AES-256-GCM, 96-bit random nonce, KMS-wrapped DEK
NONCE_LEN = 12


@dataclass(frozen=True)
class EncryptionContext:
    """Bound into both the KMS call and the AEAD associated data."""

    tenant_id: str
    table: str
    column: str
    record_id: str

    def as_kms(self) -> dict[str, str]:
        return {"tenant_id": self.tenant_id, "table": self.table, "column": self.column}

    def as_aad(self) -> bytes:
        return "|".join((self.tenant_id, self.table, self.column, self.record_id)).encode()


class EnvelopeCipher:
    def __init__(self, kms_key_id: str, region: str) -> None:
        self._kms = boto3.client("kms", region_name=region)
        self._key_id = kms_key_id

    def encrypt(self, plaintext: bytes, ctx: EncryptionContext) -> bytes:
        data_key = self._kms.generate_data_key(
            KeyId=self._key_id,
            KeySpec="AES_256",
            EncryptionContext=ctx.as_kms(),
        )
        wrapped: bytes = data_key["CiphertextBlob"]
        nonce = os.urandom(NONCE_LEN)
        ciphertext = AESGCM(data_key["Plaintext"]).encrypt(nonce, plaintext, ctx.as_aad())
        # version (1 byte) | wrapped-DEK length (2 bytes) | wrapped DEK | nonce | ciphertext+tag
        return struct.pack(">BH", FORMAT_V1, len(wrapped)) + wrapped + nonce + ciphertext

    def decrypt(self, blob: bytes, ctx: EncryptionContext) -> bytes:
        version, wrapped_len = struct.unpack(">BH", blob[:3])
        if version != FORMAT_V1:
            raise ValueError(f"unsupported ciphertext format version {version}")
        wrapped = blob[3 : 3 + wrapped_len]
        nonce = blob[3 + wrapped_len : 3 + wrapped_len + NONCE_LEN]
        ciphertext = blob[3 + wrapped_len + NONCE_LEN :]
        # KMS rejects the call if the encryption context differs from encrypt time.
        dek = self._kms.decrypt(
            CiphertextBlob=wrapped,
            EncryptionContext=ctx.as_kms(),
        )["Plaintext"]
        # Raises cryptography.exceptions.InvalidTag on tampering or wrong context.
        return AESGCM(dek).decrypt(nonce, ciphertext, ctx.as_aad())
```

Why the associated data matters: without it, an attacker with write access to the table can copy tenant B's ciphertext into tenant A's row and have the application decrypt it for tenant A. Binding tenant, table, column, and record ID makes that swap fail authentication.

### 4.3 Key rotation

Three different operations are all called "rotation"; know which one is needed:

| Operation | What changes | Cost | When |
|---|---|---|---|
| **KEK version rotation** | KMS creates a new key version; new DEKs are wrapped with it; old versions still unwrap old DEKs | None for the application | Scheduled (managed KMS rotation); a common starting point is yearly |
| **Re-wrap** | Each stored wrapped DEK is unwrapped and re-wrapped under the new KEK; data ciphertext untouched | One KMS call per DEK | Retiring a KEK, moving key region/account |
| **Re-encrypt** | Data is decrypted and encrypted under a new DEK | Full rewrite of the data | Suspected DEK/plaintext exposure, algorithm migration |

For application secrets (API keys, DB passwords, signing keys), rotate with an **overlap window** so nothing breaks:

1. **Add** the new credential while the old one remains valid (two DB users/passwords, two keys in the JWKS, two webhook secrets accepted).
2. **Deploy** consumers to use the new one; verifiers accept both.
3. **Observe** that use of the old credential has reached zero (metric or log on which key ID authenticated).
4. **Revoke** the old one.
5. **Record** the rotation; a rotation that needs a deploy freeze or manual edits is a defect to fix.

Verifier accepting current and previous webhook secrets, with constant-time comparison:

```python
import hashlib
import hmac
import os
import time

MAX_SKEW_SECONDS = 300  # replay window; matches the webhook rule in the root baseline


def active_secrets() -> list[bytes]:
    current = os.environ["WEBHOOK_SECRET_CURRENT"].encode()
    previous = os.environ.get("WEBHOOK_SECRET_PREVIOUS", "")
    return [current] + ([previous.encode()] if previous else [])


def verify_webhook(body: bytes, timestamp: str, signature_hex: str) -> bool:
    try:
        sent_at = int(timestamp)
    except ValueError:
        return False
    if abs(time.time() - sent_at) > MAX_SKEW_SECONDS:
        return False
    signed = timestamp.encode() + b"." + body
    matched = False
    for secret in active_secrets():
        expected = hmac.new(secret, signed, hashlib.sha256).hexdigest()
        # Evaluate every candidate; do not short-circuit on the first match.
        matched |= hmac.compare_digest(expected, signature_hex)
    return matched
```

### 4.4 Password hashing parameters

```python
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# memory_cost is in KiB. 64 MiB / 3 passes / 4 lanes is one of the RFC 9106
# recommended parameter sets and matches R-065. Treat it as a starting point.
hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=4)


def hash_password(password: str) -> str:
    # Output is a self-describing string: algorithm, version, parameters, salt, hash.
    return hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> tuple[bool, str | None]:
    """Return (is_valid, upgraded_hash_or_None)."""
    try:
        hasher.verify(stored_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False, None
    # Parameters were raised since this hash was created: upgrade on successful login.
    upgraded = hasher.hash(password) if hasher.check_needs_rehash(stored_hash) else None
    return True, upgraded
```

Choosing parameters:

- **Memory is the parameter that hurts attackers**; raise it first. OWASP's published minimum for Argon2id is lower (19 MiB, 2 iterations, 1 lane) for memory-constrained deployments; RFC 9106's second recommended set is 64 MiB, 3 iterations, 4 lanes. Pick the highest memory the login service can sustain at peak concurrent logins: peak concurrency × memory per hash must fit in the container limit with headroom.
- **Calibrate on production-class hardware** to a per-hash latency the login flow tolerates (a few hundred milliseconds is a common target) and re-check when hardware changes.
- **bcrypt**: cost ≥ 12 (`R-065`), and note that it ignores input beyond 72 bytes — do not silently truncate; either enforce a byte-length limit or use Argon2id. Pre-hashing to work around the limit introduces its own pitfalls (null bytes in raw digests); prefer Argon2id.
- **Cap password length** server-side (for example a few hundred bytes — NIST guidance requires accepting at least 64 characters) so hashing cannot be used for resource exhaustion.
- **Rate-limit and bound concurrency** on the hashing endpoint: memory-hard hashing is deliberately expensive and is itself a DoS lever (`R-068`).
- **Pepper** (a server-side secret mixed in via HMAC before hashing, or by encrypting the hash) is optional defense in depth; if used, keep it in the KMS/secret store, version it, and plan its rotation before shipping.

### 4.5 AEAD usage rules

- **Nonce uniqueness is the one rule that cannot be broken.** Reusing a nonce under the same key with AES-GCM reveals the XOR of the plaintexts and enables forgery.
- **Random 96-bit nonces** are safe only for a bounded number of encryptions per key; NIST's guidance for random GCM nonces caps a key at 2^32 encryptions. Envelope encryption with a fresh DEK per record or per batch stays far below it. For a long-lived key with high volume, use a counter-based nonce with persisted state, or XChaCha20-Poly1305 whose 192-bit nonce makes random collisions negligible.
- **Always pass associated data** naming the context (tenant, purpose, record). Use the same construction on decrypt.
- **Never release plaintext before the tag verifies.** Library one-shot APIs do this; streaming large files requires a chunked construction that authenticates each chunk and its position (use a library's streaming AEAD — do not design one).
- **Do not compress secret-bearing data together with attacker-influenced data before encrypting**; ciphertext length then leaks content.

Node.js, using the built-in module, same record layout idea:

```ts
import { createCipheriv, createDecipheriv, randomBytes } from 'node:crypto';

const NONCE_LEN = 12;
const TAG_LEN = 16;

export function seal(key: Buffer, plaintext: Buffer, aad: Buffer): Buffer {
  if (key.length !== 32) throw new Error('AES-256-GCM requires a 32-byte key');
  const nonce = randomBytes(NONCE_LEN);
  const cipher = createCipheriv('aes-256-gcm', key, nonce, { authTagLength: TAG_LEN });
  cipher.setAAD(aad);
  const body = Buffer.concat([cipher.update(plaintext), cipher.final()]);
  return Buffer.concat([nonce, body, cipher.getAuthTag()]);
}

export function open(key: Buffer, sealed: Buffer, aad: Buffer): Buffer {
  if (sealed.length < NONCE_LEN + TAG_LEN) throw new Error('ciphertext too short');
  const nonce = sealed.subarray(0, NONCE_LEN);
  const tag = sealed.subarray(sealed.length - TAG_LEN);
  const body = sealed.subarray(NONCE_LEN, sealed.length - TAG_LEN);
  const decipher = createDecipheriv('aes-256-gcm', key, nonce, { authTagLength: TAG_LEN });
  decipher.setAAD(aad);
  decipher.setAuthTag(tag);
  // final() throws if the tag does not verify; no plaintext is returned in that case.
  return Buffer.concat([decipher.update(body), decipher.final()]);
}
```

Always pass `authTagLength` explicitly on decrypt: without it, some runtime versions accept truncated tags, which weakens forgery resistance.

### 4.6 TLS

- **Versions**: TLS 1.3 preferred; TLS 1.2 as the floor only with ECDHE key exchange and AEAD cipher suites. Disable everything older. Use the platform's or a maintained generator's "modern/intermediate" profile instead of hand-curating suites.
- **Verification is never disabled** in any environment that handles real data. `verify=False`, `rejectUnauthorized: false`, and `InsecureSkipVerify: true` in a repository are findings. For private CAs, add the CA to the trust store.
- **Certificates are issued and renewed automatically** (ACME, cert-manager, cloud-managed certificates, or a mesh CA). Alert on expiry well before it happens as a backstop for broken automation.
- **Service-to-service**: mTLS with workload identities (mesh or SPIFFE) so the caller is authenticated by certificate, then authorized by policy — a valid certificate alone is not authorization.
- **HSTS** on public web origins once every subdomain serves HTTPS; `preload` is hard to undo, so enable it deliberately.
- **Post-quantum**: enable hybrid key exchange where the TLS stack and peers support it, and track readiness in the crypto inventory (`R-231`).
- **Database and cache connections** use TLS with server certificate verification (`sslmode=verify-full` for PostgreSQL); `require` alone encrypts without authenticating the server.

### 4.7 Token signing and verification

- Sign with asymmetric keys held in a KMS/HSM where latency allows, so the private key is not exportable; otherwise load from the secret store into memory only.
- Publish verification keys as a JWKS with a `kid` per key. **Rotation**: publish the new key in the JWKS *before* signing with it (at least one JWKS cache TTL earlier), keep the old key published until every token it signed has expired, then remove it.
- Verifiers pin the algorithm allowlist, issuer, and audience; unknown `kid` triggers at most one rate-limited JWKS refresh; failures reject (`R-232`). Verification code is in [`../backend/auth-identity-iam.md`](../backend/auth-identity-iam.md).
- Use HMAC (`HS256`) only when issuer and verifier are the same trust domain, because every verifier can also mint.
- Keep tokens short-lived; a signature proves who issued the token, not that it is still valid.

### 4.8 Git-committed ciphertext: SOPS and Sealed Secrets

SOPS configuration encrypting only secret-bearing keys, with different KMS keys per environment so staging credentials cannot decrypt production files:

```yaml
creation_rules:
  - path_regex: deploy/production/.*\.secrets\.ya?ml$
    encrypted_regex: ^(data|stringData)$
    kms: arn:aws:kms:eu-west-1:111122223333:alias/sops-production
  - path_regex: deploy/staging/.*\.secrets\.ya?ml$
    encrypted_regex: ^(data|stringData)$
    kms: arn:aws:kms:eu-west-1:444455556666:alias/sops-staging
```

```bash
# Encrypt in place, edit through SOPS (decrypts to a temp buffer), never leave plaintext on disk.
sops --encrypt --in-place deploy/production/api.secrets.yaml
sops deploy/production/api.secrets.yaml

# Sealed Secrets: encrypt a Secret manifest to the cluster's public key, commit only the output.
kubectl create secret generic api-credentials \
  --namespace billing \
  --from-literal=DATABASE_PASSWORD="${DATABASE_PASSWORD}" \
  --dry-run=client -o yaml \
  | kubeseal --format yaml --controller-namespace kube-system \
  > deploy/production/api-credentials.sealed.yaml
```

Syncing from an external store with External Secrets Operator (check the operator's current API version before applying):

```yaml
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: api-credentials
  namespace: billing
spec:
  refreshInterval: 15m
  secretStoreRef:
    kind: ClusterSecretStore
    name: aws-secrets-manager
  target:
    name: api-credentials
    creationPolicy: Owner
  data:
    - secretKey: DATABASE_PASSWORD
      remoteRef:
        key: prod/billing/database
        property: password
```

### 4.9 Detecting and responding to leaked secrets

```bash
# Pre-commit and CI: scan the diff and full history for credential patterns.
gitleaks git --redact --verbose
gitleaks dir . --redact
```

When a secret is found in a commit, a log, a ticket, or a chat:

1. **Revoke/rotate it immediately** using the overlap procedure in §4.3 (skip the overlap if abuse is suspected).
2. **Review the provider's audit log** for use of that credential since the earliest exposure time.
3. **Then** remove it from history if the repository is or may become shared, knowing clones and caches may retain it.
4. **Add a detection rule** for that secret's format so recurrence is caught pre-commit.

---

## 5. Security & Performance Considerations

- **DEK granularity is a trade-off.** Per-record DEKs minimize blast radius and stay far from nonce limits, but cost one KMS call per read unless cached. Per-tenant DEKs allow caching and enable crypto-shredding a tenant (destroy the wrapped DEK) at the cost of more data per key. Per-table keys are simplest and weakest. A common design: per-tenant DEK, cached in memory for a short TTL (minutes), re-generated on a schedule.
- **KMS is a latency and availability dependency.** Cache plaintext DEKs in process memory with a short TTL and a size bound; never write them to disk or a shared cache. Decide in advance what happens when KMS is down: with no cached key, fail the request.
- **Secret caching.** Fetch secrets at startup and refresh on a timer or on authentication failure, so rotation propagates without a deploy. Mounting as files that the platform updates is preferable to environment variables, which are fixed at process start and are exposed through process listings, crash dumps, and child processes.
- **Blast radius of the secret store's own credentials.** The role that can read every secret is the real crown jewel. Scope read access per service and per environment; alert on bulk reads and on reads from unexpected principals.
- **Encrypted fields are not queryable.** Equality lookup needs a blind index (keyed HMAC of the normalized value, with a separate key); range and substring search generally mean redesign. See [`privacy-data-protection.md`](privacy-data-protection.md).
- **Signing throughput.** KMS-held signing keys add a network round trip per signature; for high-volume token issuance, sign with an in-memory key that is itself short-lived and certified/rotated frequently, or use the KMS only for a longer-lived intermediate.
- **Crypto-agility.** Keep an inventory (a CBOM) of where each algorithm and key is used: TLS endpoints, token signing, data at rest, password hashing, artifact signing. Migration is then: add the new algorithm as a new format version, write new, read both, re-encrypt in the background, remove old. The version byte in §4.2 and the self-describing Argon2 string in §4.4 are what make this possible.
- **Memory hygiene** is best-effort in garbage-collected languages; reduce exposure by limiting lifetime and scope instead of relying on zeroing. Disable core dumps for processes holding keys.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Attack Vector / Failure Mode | Production Replacement |
|---|---|---|
| Cloud access key stored as a CI secret | Exfiltrated by any compromised action or log; valid from anywhere indefinitely | OIDC federation with audience + subject conditions |
| OIDC trust policy checking issuer only | Any repository on the CI platform can assume the role | Pin `aud` and exact `sub` (repo + environment/branch) |
| Secret in a Docker `ENV`/`ARG` or image layer | Recoverable from image history by anyone with pull access | Runtime injection; build secrets via secret mounts |
| Key stored in the same database as the ciphertext | One SQL injection or backup leak yields both | KEK in KMS; only wrapped DEKs stored with data |
| AES-GCM with a fixed or counter-reset nonce | Nonce reuse breaks confidentiality and authenticity | Fresh random nonce per encryption with bounded key usage, or XChaCha20-Poly1305 |
| No associated data | Ciphertext can be moved between rows/tenants and still decrypt | Bind tenant/table/column/record as AAD |
| `SHA-256(password + salt)` | Fast hashes allow high-rate offline guessing | Argon2id with calibrated memory cost |
| Comparing MACs/tokens with `==` | Timing side channel | `hmac.compare_digest` / `timingSafeEqual` |
| Trusting the token header's `alg` | `none` or key-confusion forgery | Verifier-side algorithm allowlist |
| Rotation procedure never executed | Fails during an incident; old secret cannot be revoked without outage | Dual-credential overlap, exercised on a schedule |
| Deleting a leaked secret from git and moving on | The secret remains valid and copied | Rotate first; then clean history |
| Disabling TLS verification "temporarily" | Silent man-in-the-middle; setting survives to production | Trust the private CA explicitly |
| One KMS key and one role for every environment | Staging compromise decrypts production | Keys, roles, and accounts per environment |
| Custom "encryption" (XOR, base64, home-made KDF) | No security margin; fails review and audit | Library AEAD + HKDF + KMS |

**Never hand-roll**: block cipher modes, padding, key derivation, random number generation, signature schemes, token formats, password hashing, TLS handshakes, constant-time comparison, or a secret-sharing scheme. Use the platform's maintained library and its high-level API.

---

## 7. Verification Checklist

- [ ] No static cloud credentials exist in CI or workloads; identities are federated with audience- and subject-restricted trust policies.
- [ ] Secret scanning runs pre-commit and in CI over diff and history; the repository and its history are clean.
- [ ] Every secret has an owner, a single environment scope, least-privilege permissions, and a rotation procedure that has been executed end to end.
- [ ] Verifiers accept current + previous credentials during rotation, and usage of the old credential is observable before revocation.
- [ ] Sensitive fields use envelope encryption: KEK in KMS/HSM, wrapped DEK stored with a versioned ciphertext, associated data binding context.
- [ ] No nonce is reused under a key; per-key encryption counts are bounded by design.
- [ ] Passwords are hashed with Argon2id (or bcrypt cost ≥ 12) using calibrated parameters, with rehash-on-login when parameters increase.
- [ ] All MAC/token comparisons are constant-time; all randomness for tokens, nonces, and salts comes from the OS CSPRNG.
- [ ] TLS 1.2+ (1.3 preferred) everywhere including database connections, with certificate verification enabled and automated renewal plus expiry alerting.
- [ ] Token verifiers pin algorithms, issuer, and audience; signing keys rotate through JWKS with an overlap window.
- [ ] A test proves that decrypting with the wrong tenant/record context fails, and that a KMS/secret-store outage results in a rejected operation.
- [ ] A cryptographic inventory lists algorithms, key locations, and owners, and every ciphertext/signature format carries a version.

<!-- devskill:eof path=sections/security/secrets-management-cryptography.md read-check=06da1d -->
