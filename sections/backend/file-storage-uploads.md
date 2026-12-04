# 📦 File Storage, Uploads & Media Delivery (`file-storage-uploads.md`)

> **Capability Focus**: Direct-to-object-storage presigned uploads, multipart / resumable uploads, content sniffing and validation, quarantine + malware scanning, asynchronous image / video processing, CDN delivery with signed URLs, storage key design, lifecycle and retention, path-traversal and decompression-bomb defences, quotas  
> **Version Policy**: Evergreen standard — AWS SDK v3 calls are illustrative of an S3-compatible API; verify current stable SDKs and provider limits before implementing (`R-281`, `R-282`).  
> **Classification**: Backend Storage & Untrusted-Content Engineering  
> **Applicability**: Backend Engineers, Platform Teams, Security Engineers  
> **Governing Rules**: **R-074**, **R-063**, **R-075**, **R-060**, **R-044**, **R-073**, **R-067**, **R-077**  
> **Prerequisites**: Async job processing ([`background-jobs-queues.md`](background-jobs-queues.md)), object-level authorization ([`auth-identity-iam.md`](auth-identity-iam.md)), CDN and edge basics ([`../devops-infrastructure/cloud-networking-edge.md`](../devops-infrastructure/cloud-networking-edge.md))  

---

## 1. Title, Metadata & Scope

This standard covers accepting files from users, storing them in object storage (S3, GCS, Azure Blob, R2, MinIO), processing them, and serving them back. Examples use the S3 API because most providers offer a compatible surface; the patterns map directly to GCS signed URLs / resumable sessions and Azure SAS tokens / block blobs.

A user upload is attacker-controlled bytes with attacker-controlled metadata. The recurring failures are:

1. **Proxying large uploads through application servers**: request threads, memory, and timeouts are consumed by byte shuffling; one slow mobile client pins a worker for minutes.
2. **Trusting the declared `Content-Type` or file extension**: an HTML or SVG file labelled `image/png` is later served from the application's origin and executes script (stored XSS).
3. **User-controlled storage keys or filenames**: `../../` sequences, overwriting other tenants' objects, or header injection through `Content-Disposition`.
4. **Serving files before they are inspected**: malware distribution through your domain, or parser exploits in your own media pipeline.
5. **Decompression bombs**: a 40 KB zip or a small PNG that expands to gigabytes inside a worker.
6. **Public buckets and permanent URLs**: unguessable is not the same as authorized; links leak through referrers, logs, and chat history.
7. **Unbounded storage growth**: abandoned multipart uploads, orphaned objects with no database row, no retention policy, no per-tenant quota.

---

## 2. Core Philosophy & Golden Rules

> **"Bytes go straight to storage, nothing is served until it has been inspected, and the server — not the client — decides the key, the type, and who may read it."**

1. **Upload directly to object storage with a short-lived, narrowly scoped presigned request.** The API issues permission and records intent; it does not carry the bytes.
2. **The server generates the object key.** Keys contain tenant ID and a random identifier; the original filename is metadata in the database, never part of a path.
3. **Constrain the presigned request**: exact key, maximum size, expiry measured in minutes. Whatever is not constrained in the signature is attacker's choice.
4. **Quarantine first.** New objects land in a location that is never publicly served. They move to the clean location only after type sniffing, size verification, and malware scanning pass.
5. **Sniff content from bytes; allowlist types.** Declared MIME type and extension are hints for UX only.
6. **Process media asynchronously, in a sandboxed worker with resource limits**, and serve re-encoded derivatives rather than the original bytes where possible.
7. **Serve from a separate origin through a CDN with signed, expiring URLs** and defensive response headers. User content never shares an origin with your application cookies.
8. **Every object has an owner row, a lifecycle, and counts against a quota.** Storage without a database record is a leak; a database record without retention is a liability.

---

## 3. Architecture & Upload / Delivery Flow

```
 Client                    API                         Object storage                Workers
   │ 1. POST /uploads       │                                                          
   │  {name,size,type} ───► │ authz + quota reserve                                    
   │                        │ INSERT files(status=pending, key=server-generated)       
   │ ◄── presigned POST ─── │                                                          
   │ 2. upload bytes ───────────────────────────────► quarantine/ prefix or bucket     
   │ 3. POST /uploads/{id}/complete ► │ HEAD object: real size + checksum              
   │                        │ status=uploaded ─────────── enqueue scan job ──────────► │
   │                                                                                   │ 4. sniff magic bytes
   │                                                                                   │    malware scan
   │                                                  clean/ prefix or bucket ◄──copy──│    (reject → delete + status=rejected)
   │                                                                                   │ 5. derivatives: thumbnails,
   │                                                  derived/ ◄───────────────────────│    transcodes, EXIF strip
   │ 6. GET /files/{id} ──► │ authz → signed CDN URL (minutes)                         
   │ ◄── 302 / JSON url ─── │                                                          
   │ 7. GET https://usercontent-cdn.example/...  ──► CDN ──► private origin (clean/, derived/)
```

Steps 3 and 4 can also be driven by a storage event notification (object-created → queue) so that a client that never calls `complete` is still processed or cleaned up. Use both: the explicit call gives fast UX, the event is the safety net.

### 3.1 Upload Mechanism Decision Table

| Mechanism | Choose when | Server-enforced limits | Notes |
|---|---|---|---|
| **Proxy through the API** (multipart form to your server) | Files are small (roughly ≤ a few MB), you need synchronous inline validation, or the client cannot reach storage directly | Anything, since you see the stream | Must stream to storage — never buffer the whole body in memory; set body-size limits at the reverse proxy *and* the app |
| **Presigned POST (form policy)** | Browser uploads up to roughly 100 MB (a starting point — beyond that a failed upload costs too much to restart) | Key, `content-length-range`, content-type, expiry via the signed policy | Preferred single-shot option because the size range is enforced by storage |
| **Presigned PUT** | Simple clients/CLIs, server-to-server | Key and expiry; size only if the length header is part of the signature | A plain presigned PUT does not cap size by itself — verify after upload and rely on quarantine |
| **Multipart with presigned parts** | Large files, parallel upload, retry of individual parts | Per-part URLs; total size verified on completion | S3 semantics: parts are at least 5 MiB except the last, at most 10,000 parts per upload |
| **Resumable protocol (tus, GCS resumable session)** | Unreliable mobile networks, pause/resume UX, provider-agnostic clients | Depends on the server implementation | tus needs a tus server (or gateway) in front of storage; adds a component to operate |

### 3.2 Bucket / Container Layout Decision

| Layout | Isolation | Choose when |
|---|---|---|
| Separate quarantine and clean buckets | Strongest: CDN origin identity has no read permission on quarantine at all | Default for anything served to other users |
| One bucket, `quarantine/` and `clean/` prefixes with prefix-scoped IAM | Good if policies are correct; easier to operate | Small systems; internal tools |
| Bucket per tenant | Hard isolation, per-tenant keys/regions/retention | Enterprise or regulated tenants; watch provider bucket-count limits and operational overhead |

---

## 4. Concrete Production Code & Patterns

### 4.1 Metadata Schema and Storage Key Design

```sql
CREATE TABLE files (
  id              uuid PRIMARY KEY,
  tenant_id       uuid NOT NULL,
  owner_user_id   uuid NOT NULL,
  storage_key     text NOT NULL UNIQUE,          -- server-generated; never derived from user input
  original_name   text NOT NULL,                 -- display only; sanitized on output
  declared_type   text,                          -- what the client claimed
  detected_type   text,                          -- what the bytes say (set by the scan job)
  size_bytes      bigint NOT NULL CHECK (size_bytes > 0),
  sha256          bytea,
  status          text NOT NULL CHECK (status IN ('pending','uploaded','scanning','clean','rejected','deleted')),
  reject_reason   text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  expires_at      timestamptz                    -- retention deadline, NULL = keep until deleted
);
CREATE INDEX files_tenant_created ON files (tenant_id, created_at DESC);
CREATE INDEX files_pending_cleanup ON files (created_at) WHERE status = 'pending';
```

Key format: `t/{tenant_id}/{yyyy}/{mm}/{file_id}/original` and `t/{tenant_id}/{yyyy}/{mm}/{file_id}/{variant}.{ext}` for derivatives.

- **Tenant ID first** so IAM conditions, lifecycle rules, inventory reports, and per-tenant deletion can all operate on a prefix.
- **Random UUID, not a sequence or the filename**: no enumeration, no collisions, no encoding problems, no traversal.
- **Date segment** helps lifecycle and manual operations; it is not needed for performance — modern object stores partition by key automatically, so hashed prefixes are no longer required for throughput on the major providers.
- **Immutable keys**: a changed file is a new key. This allows long CDN cache lifetimes and removes invalidation from the normal path.
- The extension in a derivative key is chosen by the server from the *detected* type.

### 4.2 Issuing a Presigned POST with Quota Reservation (TypeScript)

```ts
import { S3Client } from '@aws-sdk/client-s3';
import { createPresignedPost } from '@aws-sdk/s3-presigned-post';
import { randomUUID } from 'node:crypto';
import type { Pool } from 'pg';

const s3 = new S3Client({});
const QUARANTINE_BUCKET = process.env.UPLOAD_QUARANTINE_BUCKET!;
const PRESIGN_TTL_SECONDS = 300;                  // long enough to start an upload, short enough to limit replay
const MAX_SINGLE_UPLOAD_BYTES = 100 * 1024 * 1024;
const ALLOWED_DECLARED_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp', 'application/pdf']);

export interface UploadTicket {
  readonly fileId: string;
  readonly url: string;
  readonly fields: Record<string, string>;
  readonly expiresInSeconds: number;
}

export class QuotaExceededError extends Error {}
export class UnsupportedTypeError extends Error {}

export async function createUploadTicket(
  db: Pool,
  principal: { userId: string; tenantId: string },
  request: { originalName: string; sizeBytes: number; declaredType: string },
): Promise<UploadTicket> {
  if (!ALLOWED_DECLARED_TYPES.has(request.declaredType)) throw new UnsupportedTypeError(request.declaredType);
  if (!Number.isSafeInteger(request.sizeBytes) || request.sizeBytes <= 0 || request.sizeBytes > MAX_SINGLE_UPLOAD_BYTES) {
    throw new RangeError('sizeBytes outside permitted range');
  }

  const fileId = randomUUID();
  const now = new Date();
  const month = String(now.getUTCMonth() + 1).padStart(2, '0');
  const storageKey = `t/${principal.tenantId}/${now.getUTCFullYear()}/${month}/${fileId}/original`;

  const client = await db.connect();
  try {
    await client.query('BEGIN');
    // Atomic reservation: the WHERE clause is the quota check, so concurrent requests cannot both pass.
    const reserved = await client.query(
      `UPDATE tenant_storage
          SET reserved_bytes = reserved_bytes + $2
        WHERE tenant_id = $1 AND used_bytes + reserved_bytes + $2 <= quota_bytes`,
      [principal.tenantId, request.sizeBytes],
    );
    if (reserved.rowCount !== 1) throw new QuotaExceededError('storage quota exceeded');

    await client.query(
      `INSERT INTO files (id, tenant_id, owner_user_id, storage_key, original_name, declared_type, size_bytes, status)
       VALUES ($1, $2, $3, $4, $5, $6, $7, 'pending')`,
      [fileId, principal.tenantId, principal.userId, storageKey, request.originalName.slice(0, 255), request.declaredType, request.sizeBytes],
    );
    await client.query('COMMIT');
  } catch (err) {
    await client.query('ROLLBACK');
    throw err;
  } finally {
    client.release();
  }

  const { url, fields } = await createPresignedPost(s3, {
    Bucket: QUARANTINE_BUCKET,
    Key: storageKey,
    Expires: PRESIGN_TTL_SECONDS,
    Fields: { 'Content-Type': request.declaredType },
    Conditions: [
      ['content-length-range', 1, request.sizeBytes], // storage rejects anything larger than declared
      ['eq', '$Content-Type', request.declaredType],
      ['eq', '$key', storageKey],
    ],
  });

  return { fileId, url, fields, expiresInSeconds: PRESIGN_TTL_SECONDS };
}
```

On `complete`, the API issues a `HEAD` on the object, replaces `size_bytes` with the real size, moves the reservation into `used_bytes`, sets `status = 'uploaded'`, and enqueues the scan. A sweeper job deletes `pending` rows older than the presign TTL plus a margin and releases their reservations (the partial index in §4.1 exists for this).

### 4.3 Multipart Upload with Presigned Parts (TypeScript)

```ts
import {
  AbortMultipartUploadCommand, CompleteMultipartUploadCommand, CreateMultipartUploadCommand,
  S3Client, UploadPartCommand,
} from '@aws-sdk/client-s3';
import { getSignedUrl } from '@aws-sdk/s3-request-presigner';

const s3 = new S3Client({});
const BUCKET = process.env.UPLOAD_QUARANTINE_BUCKET!;
const PART_SIZE_BYTES = 16 * 1024 * 1024;   // >= 5 MiB S3 minimum; larger parts = fewer requests, costlier retries
const MAX_PARTS = 10_000;                   // S3 limit per upload
const PART_URL_TTL_SECONDS = 900;

export async function startMultipart(storageKey: string, declaredType: string, sizeBytes: number) {
  const partCount = Math.ceil(sizeBytes / PART_SIZE_BYTES);
  if (partCount > MAX_PARTS) throw new RangeError('file too large for configured part size');

  const created = await s3.send(new CreateMultipartUploadCommand({
    Bucket: BUCKET, Key: storageKey, ContentType: declaredType, ChecksumAlgorithm: 'SHA256',
  }));
  if (!created.UploadId) throw new Error('storage did not return an upload id');
  return { uploadId: created.UploadId, partSizeBytes: PART_SIZE_BYTES, partCount };
}

// Issue URLs lazily in small batches so they can be short-lived even for multi-hour uploads.
export async function presignParts(storageKey: string, uploadId: string, partNumbers: readonly number[]) {
  return Promise.all(partNumbers.map(async (partNumber) => ({
    partNumber,
    url: await getSignedUrl(
      s3,
      new UploadPartCommand({ Bucket: BUCKET, Key: storageKey, UploadId: uploadId, PartNumber: partNumber }),
      { expiresIn: PART_URL_TTL_SECONDS },
    ),
  })));
}

export async function completeMultipart(
  storageKey: string, uploadId: string, parts: ReadonlyArray<{ partNumber: number; etag: string }>,
) {
  const ordered = [...parts].sort((a, b) => a.partNumber - b.partNumber);
  await s3.send(new CompleteMultipartUploadCommand({
    Bucket: BUCKET, Key: storageKey, UploadId: uploadId,
    MultipartUpload: { Parts: ordered.map((p) => ({ PartNumber: p.partNumber, ETag: p.etag })) },
  }));
}

export async function abortMultipart(storageKey: string, uploadId: string) {
  await s3.send(new AbortMultipartUploadCommand({ Bucket: BUCKET, Key: storageKey, UploadId: uploadId }));
}
```

Operational requirements: the bucket CORS configuration must expose the `ETag` response header or the browser cannot read part ETags; the client uploads a bounded number of parts in parallel (3–6 is a reasonable starting range) and retries individual parts with backoff; the server stores `upload_id` on the `files` row so a resumed session can list already-uploaded parts; the total size is verified with `HEAD` after completion because per-part URLs do not cap it. Incomplete multipart uploads are billed and invisible in normal listings — the lifecycle rule in §4.7 aborts them.

### 4.4 Content Sniffing and Validation (Python)

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import BinaryIO

SNIFF_BYTES = 8192


@dataclass(frozen=True, slots=True)
class Signature:
    mime: str
    extension: str
    offset: int
    magic: bytes


# Allowlist: only formats the product needs. Extend deliberately, never with a catch-all.
SIGNATURES: tuple[Signature, ...] = (
    Signature("image/jpeg", "jpg", 0, b"\xff\xd8\xff"),
    Signature("image/png", "png", 0, b"\x89PNG\r\n\x1a\n"),
    Signature("image/gif", "gif", 0, b"GIF87a"),
    Signature("image/gif", "gif", 0, b"GIF89a"),
    Signature("application/pdf", "pdf", 0, b"%PDF-"),
    Signature("application/zip", "zip", 0, b"PK\x03\x04"),
)


class RejectedUpload(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def sniff(stream: BinaryIO) -> Signature:
    """Identify a file from its leading bytes. Raises RejectedUpload for anything off the allowlist."""
    head = stream.read(SNIFF_BYTES)
    stream.seek(0)
    for sig in SIGNATURES:
        if head[sig.offset : sig.offset + len(sig.magic)] == sig.magic:
            return sig
    # RIFF container: bytes 0-3 'RIFF', bytes 8-11 identify the payload (WEBP here).
    if head[0:4] == b"RIFF" and head[8:12] == b"WEBP":
        return Signature("image/webp", "webp", 0, b"RIFF")
    raise RejectedUpload("unrecognized_or_disallowed_type")


def validate_declared_type(declared: str | None, detected: Signature) -> None:
    """A mismatch is suspicious in itself: reject rather than silently 'fixing' it."""
    if declared and declared.split(";")[0].strip().lower() != detected.mime:
        raise RejectedUpload(f"declared_type_mismatch:{declared}->{detected.mime}")
```

Magic bytes prove very little on their own: polyglot files are valid as two formats at once (a GIF header followed by script, a PDF that is also a zip). The layered defence is: allowlist by magic bytes → fully parse/re-encode with a hardened library (which drops trailing payloads) → serve with a fixed `Content-Type` chosen by the server plus `X-Content-Type-Options: nosniff`. For broad format coverage use a maintained detector (libmagic bindings or an equivalent library) instead of a hand-rolled table, but keep the allowlist.

Formats needing special handling: **SVG** is an XML document that can carry script — rasterize it, sanitize with a dedicated SVG sanitizer, or serve only as a download; never inline from your app origin. **HTML/XML** uploads are downloads only. **Office documents** are zip containers — apply the archive checks below and treat macro-enabled variants as a policy decision. **Text/CSV** has no magic bytes: validate encoding, cap size, and guard spreadsheet formula injection on export (cells starting with `=`, `+`, `-`, `@`).

### 4.5 Archive Safety: Zip Bombs and Path Traversal (Python)

```python
import os
import stat
import zipfile
from pathlib import Path

MAX_ARCHIVE_MEMBERS = 2_000
MAX_TOTAL_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
MAX_MEMBER_BYTES = 100 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100          # starting point; legitimate text compresses ~3-20x
COPY_CHUNK_BYTES = 64 * 1024


class UnsafeArchiveError(Exception):
    pass


def safe_extract_zip(archive_path: Path, dest_dir: Path) -> list[Path]:
    """Extract a zip with member-count, size, ratio, traversal, and symlink defences.

    Declared sizes in the central directory are attacker-controlled, so limits are enforced
    twice: once on the declared metadata (cheap early reject) and again on the bytes
    actually produced while streaming.
    """
    dest_root = dest_dir.resolve()
    extracted: list[Path] = []
    total_written = 0

    with zipfile.ZipFile(archive_path) as zf:
        members = zf.infolist()
        if len(members) > MAX_ARCHIVE_MEMBERS:
            raise UnsafeArchiveError("too_many_members")
        if sum(m.file_size for m in members) > MAX_TOTAL_UNCOMPRESSED_BYTES:
            raise UnsafeArchiveError("declared_size_exceeds_limit")

        for member in members:
            if member.is_dir():
                continue
            mode = member.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise UnsafeArchiveError(f"symlink_member:{member.filename}")
            if member.compress_size > 0 and member.file_size / member.compress_size > MAX_COMPRESSION_RATIO:
                raise UnsafeArchiveError(f"suspicious_ratio:{member.filename}")

            target = (dest_root / member.filename).resolve()
            if not target.is_relative_to(dest_root):          # blocks ../ and absolute paths
                raise UnsafeArchiveError(f"path_traversal:{member.filename}")

            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with zf.open(member) as src, open(target, "xb") as dst:   # 'x': never overwrite
                while chunk := src.read(COPY_CHUNK_BYTES):
                    written += len(chunk)
                    total_written += len(chunk)
                    if written > MAX_MEMBER_BYTES or total_written > MAX_TOTAL_UNCOMPRESSED_BYTES:
                        dst.close()
                        os.unlink(target)
                        raise UnsafeArchiveError("actual_size_exceeds_limit")
                    dst.write(chunk)
            extracted.append(target)
    return extracted
```

Do not recursively extract nested archives without a depth limit (1 is usually enough). The same double-enforcement principle applies to tar (also reject device files and hard links; in Python use the `tarfile` extraction filters) and to gzip streams (cap bytes produced, not bytes consumed). Run extraction in a worker with a memory limit, a scratch volume with a size cap, and no network access.

### 4.6 Scan and Processing Pipeline

State machine per file: `pending → uploaded → scanning → clean | rejected`, with `deleted` reachable from any state.

1. **Verify**: `HEAD` the quarantine object; reject if size exceeds the reservation; compute or read the SHA-256 (S3 can compute object checksums at upload when requested — verify what your provider supports).
2. **Sniff** (§4.4) from a ranged read of the first bytes; reject on allowlist miss or declared/detected mismatch.
3. **Malware scan**: stream the object through a scanner (ClamAV's `clamd` over its stream protocol, or a commercial/managed scanning service). Treat scanner *errors and timeouts* as "not clean" and retry — a scan that did not complete is not a pass (`R-232`). Signature-based scanning catches known malware only; it is one layer, not a guarantee.
4. **Promote**: server-side copy from quarantine to the clean location, set `detected_type`, `status = 'clean'`, delete the quarantine object. Rejected files are deleted (or retained in a locked evidence bucket if policy requires) and the reservation is released.
5. **Derive** (separate jobs, each idempotent on `(file_id, variant)`): image resize/re-encode, video transcode, document preview, text extraction.

Image processing rules: decode with pixel-count limits before allocating (Pillow raises on images above its `MAX_IMAGE_PIXELS` safeguard — keep it enabled; libvips and ImageMagick have equivalent resource policies that must be configured); re-encode to a small set of output formats; strip metadata (EXIF carries GPS coordinates and device identifiers) unless the product needs it, then keep only an allowlist; apply EXIF orientation before stripping. Video rules: transcode with wall-clock and CPU limits, restrict the demuxers/protocols the transcoder may use so that playlist-style inputs cannot make it fetch local files or internal URLs (an SSRF vector, `R-73` in spirit — see `R-073`), and prefer a managed transcoding service for anything beyond simple renditions.

Job mechanics (retries, DLQ, idempotency) follow [`background-jobs-queues.md`](background-jobs-queues.md). Media libraries have a long history of memory-safety bugs: run workers as non-root in a container with a read-only root filesystem, seccomp defaults, no credentials beyond the two bucket prefixes they need, and keep the libraries patched.

### 4.7 Lifecycle and Retention (S3 lifecycle configuration)

```json
{
  "Rules": [
    {
      "ID": "abort-stale-multipart",
      "Status": "Enabled",
      "Filter": { "Prefix": "" },
      "AbortIncompleteMultipartUpload": { "DaysAfterInitiation": 2 }
    },
    {
      "ID": "expire-quarantine-leftovers",
      "Status": "Enabled",
      "Filter": { "Prefix": "t/" },
      "Expiration": { "Days": 7 }
    },
    {
      "ID": "expire-noncurrent-versions",
      "Status": "Enabled",
      "Filter": { "Prefix": "" },
      "NoncurrentVersionExpiration": { "NoncurrentDays": 30 }
    }
  ]
}
```

This configuration is for the *quarantine* bucket: anything still there after a week was never promoted. For the clean bucket, typical rules are transition of originals to an infrequent-access class after a period with no reads, expiry of regenerable derivatives, and non-current version expiry. Storage-class transitions have minimum-duration and retrieval charges — model them before enabling.

Retention rules of thumb:

- **Database is the source of truth for deletion.** User deletes → row `status = 'deleted'` immediately (stops serving) → async job deletes all keys under the file prefix → hard-delete or tombstone the row. A periodic job compares a storage inventory listing with the `files` table to find orphans in both directions.
- **Versioning + delete markers** protect against accidental overwrite/deletion; they also mean "deleted" data still exists until non-current versions expire. For privacy erasure requests (`R-077`), the erasure is complete only when versions, derivatives, CDN caches, and backups have aged out — document that window.
- **Legal hold / compliance retention** uses the provider's object-lock features and overrides user deletion; model it as an explicit flag, not an ad-hoc exception.

### 4.8 Delivery: Signed CDN URLs and Response Headers (TypeScript)

```ts
import { getSignedUrl } from '@aws-sdk/cloudfront-signer';
import type { Pool } from 'pg';

const CDN_BASE_URL = process.env.USERCONTENT_CDN_BASE_URL!;     // e.g. https://usercontent-cdn.example
const CDN_KEY_PAIR_ID = process.env.CDN_SIGNING_KEY_PAIR_ID!;
const CDN_PRIVATE_KEY = process.env.CDN_SIGNING_PRIVATE_KEY!;   // injected from a secret manager
const DOWNLOAD_URL_TTL_MS = 5 * 60 * 1000;

export class FileNotAvailableError extends Error {}

export async function getDownloadUrl(
  db: Pool, principal: { userId: string; tenantId: string }, fileId: string, variant: string,
): Promise<string> {
  // Tenant predicate in the query + a domain-level permission check: unguessable IDs are not authorization.
  const { rows } = await db.query<{ storage_key: string; status: string }>(
    'SELECT storage_key, status FROM files WHERE id = $1 AND tenant_id = $2',
    [fileId, principal.tenantId],
  );
  const file = rows[0];
  if (!file || file.status !== 'clean') throw new FileNotAvailableError(fileId);

  const prefix = file.storage_key.slice(0, file.storage_key.lastIndexOf('/'));
  const safeVariant = /^[a-z0-9_]{1,32}\.[a-z0-9]{2,5}$/.test(variant) ? variant : 'original';
  return getSignedUrl({
    url: `${CDN_BASE_URL}/${prefix}/${safeVariant}`,
    keyPairId: CDN_KEY_PAIR_ID,
    privateKey: CDN_PRIVATE_KEY,
    dateLessThan: new Date(Date.now() + DOWNLOAD_URL_TTL_MS).toISOString(),
  });
}
```

Delivery rules:

- **Separate registrable domain for user content** (not a subdomain of the app when avoidable), no application cookies scoped to it. If an HTML-like file is ever served by mistake, it executes in an origin with nothing to steal.
- **Origin is private**: the bucket blocks public access; only the CDN's origin identity may read, and only the clean/derived locations.
- **Headers set by the server/CDN, not from upload metadata**: `Content-Type` from `detected_type`; `X-Content-Type-Options: nosniff`; `Content-Disposition: attachment` for anything not on an inline-safe list (images, video, audio, and PDF only if you accept the risk); `Content-Security-Policy: default-src 'none'; sandbox` on the user-content origin.
- **`Content-Disposition` filename**: strip control characters, quotes, and path separators from the original name, and emit both an ASCII fallback and the RFC 5987-style `filename*=UTF-8''...` form. Unsanitized filenames enable header injection.
- **Signed URL vs signed cookie**: URLs for individual downloads; cookies when a page loads many protected assets (HLS segments, image galleries) from one path scope.
- **TTL**: minutes for downloads; long enough to cover playback for streaming or re-issue during playback. Signed URLs are bearer tokens — keep them out of logs and analytics, and set `Referrer-Policy` so they do not leak in referrers.
- **Caching**: immutable keys allow `Cache-Control: public, max-age=31536000, immutable` at the CDN for non-sensitive derivatives; for private content make sure the signature parameters are not part of the cache key in a way that defeats caching (CDN-native signing is validated at the edge before the cache lookup).
- **Public content** (avatars, marketing assets) can skip signing, but still flows through quarantine and re-encoding.

### 4.9 Quotas

- Enforce at three points: reservation at ticket issue (§4.2), storage-side size condition in the presigned policy, and verification of the real size on completion.
- Track `used_bytes` transactionally with file state changes; recompute from the `files` table (and periodically from the storage inventory) to correct drift.
- Decide whether derivatives count against the customer's quota (usually not) and document it.
- Add rate limits on ticket issuance per user/tenant ([`resilience-rate-limiting.md`](resilience-rate-limiting.md)): storage quota bounds bytes at rest, not request floods or scan-pipeline cost.
- Per-file caps by type (for example, an avatar endpoint accepting 5 MB images) are stricter than the global cap and belong in the endpoint's schema.

---

## 5. Security & Performance Considerations

- **Authorization on every access path** (`R-063`): issuing an upload ticket, completing, listing, downloading, deleting. Test that tenant A receives `404` for tenant B's file IDs.
- **Least-privilege credentials** (`R-067`): the API role can presign for the quarantine location and read metadata; the scan worker can read quarantine and write clean; the CDN identity can only read clean/derived. No component needs `s3:*`.
- **Presigned request scope**: the signature binds bucket, key, method, expiry, and whichever headers/conditions you include. A presigned URL remains valid until expiry even if the user's session is revoked — keep TTLs short. The URL is signed by the issuing role's credentials; if those are temporary credentials, the URL dies with them, whichever comes first.
- **Bucket CORS**: allow only your application origins and the methods/headers the upload needs; expose `ETag` for multipart. A wildcard origin on a bucket that accepts presigned writes is unnecessary exposure.
- **Encryption**: enable server-side encryption by default; use customer-managed keys where tenants or regulation require key control. Encryption at rest does not replace access control.
- **Server-side fetch-by-URL ("import from link")** is an SSRF surface: resolve and validate the destination against private/link-local ranges, pin the resolved address for the connection, cap redirects and response size, and feed the result through the same quarantine pipeline (`R-073`).
- **Never build a filesystem path from user input.** If local disk is unavoidable (scratch space in workers), generate names server-side and verify the resolved path stays under the intended root, as in §4.5.
- **Throughput**: direct-to-storage upload removes the API from the data path; API cost per upload is two or three small requests. For downloads, redirecting to the CDN (or returning the URL as JSON) keeps app servers out of the byte path as well.
- **Client-side efficiency**: parallel parts, per-part retry, and client-side checksums; resize images on the client before upload when the product only needs a bounded resolution (still re-validate server-side).
- **Cost controls**: abort-incomplete-multipart rule, derivative expiry, storage-class transitions, CDN cache-hit ratio monitoring, and egress awareness when storage and compute are in different regions or providers.
- **Observability**: metrics for upload-ticket issuance vs completion ratio, time in `uploaded`/`scanning` (pipeline lag), rejection reasons by type, scanner error rate, and orphan counts from the inventory comparison.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| Buffering uploads in app-server memory | OOM and worker starvation under a few concurrent large uploads | Presigned direct upload, or streamed proxy with hard size limits |
| Storage key built from the user's filename | Traversal, overwrite, encoding bugs, enumeration | Server-generated `tenant/uuid` key; filename only in the database |
| Trusting `Content-Type` / extension | Stored XSS, executable content served as "image" | Magic-byte allowlist + re-encode + server-chosen type + `nosniff` |
| Presigned PUT with no size control and a one-day expiry | Quota bypass; URL shared and reused | Presigned POST with `content-length-range`, minutes-long TTL, post-upload verification |
| Serving straight from the upload location | Unscanned malware and unparsed payloads reach users | Quarantine → scan → promote; only clean location is an origin |
| Scan timeout treated as a pass | Malicious file promoted during scanner outage | Fail closed; retry; alert on scanner error rate |
| User content on the application's origin | Any served HTML/SVG runs with session cookies | Separate domain, sandbox CSP, attachment disposition |
| Public bucket with "unguessable" URLs | Links leak via logs/referrers; no revocation | Private origin + signed, expiring CDN URLs |
| Trusting zip central-directory sizes | Decompression bomb fills disk/memory | Enforce limits on bytes actually written; ratio and member caps |
| `extractall` on untrusted archives | Files written outside the destination; symlink tricks | Per-member path resolution check; reject links and special files |
| Synchronous thumbnailing in the request | Latency spikes; parser exploit runs in the API process | Async sandboxed workers with resource limits |
| No rule for incomplete multipart uploads | Silent, growing storage bill | `AbortIncompleteMultipartUpload` lifecycle rule |
| Deleting the DB row but not the object (or vice versa) | Orphans; "deleted" data still retrievable | Status-first deletion + async purge + inventory reconciliation |
| Quota checked with read-then-write | Concurrent uploads exceed the quota | Single conditional `UPDATE` reservation |
| Original filename echoed into `Content-Disposition` unsanitized | Header injection; broken downloads | Sanitize + `filename*` encoding |

---

## 7. Verification Checklist

- [ ] Uploads go directly to object storage via presigned requests that bind the exact key, a maximum size, and an expiry of minutes; app servers never buffer whole files.
- [ ] Storage keys are server-generated (`tenant/…/uuid/…`); no user-supplied string is used in any key or filesystem path.
- [ ] New objects land in a quarantine location that no CDN or public policy can read.
- [ ] Completion verifies real object size (and checksum where available) against the reservation before any processing.
- [ ] File type is determined from content against an allowlist; declared/detected mismatches are rejected; SVG/HTML are never served inline from an authenticated origin.
- [ ] Malware scanning runs before promotion, and scanner errors or timeouts fail closed.
- [ ] Archive handling enforces member count, per-member and total decompressed size on actual bytes, compression ratio, traversal, and link checks.
- [ ] Image/video processing is asynchronous, idempotent per `(file, variant)`, sandboxed with memory/CPU/time limits, and strips metadata by default.
- [ ] Downloads require an authorization check and return short-lived signed CDN URLs; cross-tenant access tests return `404`/`403`.
- [ ] User content is served from a separate origin with `nosniff`, a sandboxing CSP, and `attachment` disposition for non-allowlisted types.
- [ ] Buckets block public access, enforce encryption, use least-privilege roles per component, and have a restrictive CORS policy.
- [ ] Lifecycle rules abort incomplete multipart uploads, expire quarantine leftovers, and manage non-current versions; retention and erasure windows are documented.
- [ ] Per-tenant quotas are reserved atomically, reconciled against storage inventory, and ticket issuance is rate limited.
- [ ] Orphan detection (objects without rows, rows without objects) runs on a schedule and is monitored.

<!-- devskill:eof path=sections/backend/file-storage-uploads.md read-check=666667 -->
