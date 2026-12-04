# 🐳 Production Docker Containerization & Security Hardening

> **Standard Identifier**: `SEC-DEVOPS-DOCKER-001`  
> **Status**: Active / Production Standard  
> **Version Policy**: Evergreen — image tags and tool versions below are illustrative; resolve current stable/LTS tags and pin by digest at authoring time (`R-281`, `R-282`).  
> **Target Audience**: DevOps Engineers, Security Architects, Backend Engineers  
> **Classification**: Level 4 Infrastructure Engineering Guide  
> **Governing Rules**: **R-064**, **R-118**, **R-119**, **R-124**, **R-125**, **R-147**, **R-154**, **R-155**, **R-156**, **R-160**, **R-162**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Containers are immutable, ephemeral, single-concern runtime environments. Never run containers as root, never include build toolchains in final runtime layers, and choose the smallest base image your runtime can actually tolerate (see the decision table in 2.1) to minimize the attack surface.*

A container that is compromised through the application is far more useful to an attacker when the image also ships a shell, a package manager, `curl`, and a writable filesystem: those are the tools used to fetch a second-stage payload and persist. Production Docker engineering therefore mandates:
- Multi-stage compilation separating build dependencies from the final image.
- Unprivileged user execution (`USER 10001:10001` or `nonroot`).
- Read-only root filesystems (`readOnlyRootFilesystem: true`).
- Dropped Linux capabilities (`ALL` dropped, adding back only what is required).

Three further properties decide whether an image is operable, not just secure:
- **Reproducible inputs**: lockfile-frozen installs and digest-pinned base images, so that the same commit produces the same dependency set next month.
- **Correct process model**: the application is PID 1 (or sits behind a minimal init), receives `SIGTERM`, and drains before the orchestrator's grace period ends.
- **Cache-aware layer order**: the things that change least are copied first, so an application-only change does not reinstall dependencies.

---

## 2. Multi-Stage Build Architecture

```
   ┌─────────────────────────────────────────────────────────┐
   │                  BUILDER STAGE                          │
   │  Base: full SDK image (compiler, package manager, git)  │
   │  • Compiles source code, installs dependencies          │
   │  • Typically hundreds of MB to more than 1 GB           │
   └────────────────────────────┬────────────────────────────┘
                                │ Copy ONLY compiled artifacts
                                ▼
   ┌─────────────────────────────────────────────────────────┐
   │                  RUNTIME STAGE                          │
   │  Base: distroless / slim / scratch (see 2.1)            │
   │  • No compiler; ideally no shell or package manager     │
   │  • Runs as unprivileged non-root user                   │
   │  • Size = base + runtime deps + your artifact           │
   └─────────────────────────────────────────────────────────┘
```

Sizes depend on the stack, so measure your own image (section 8) instead of trusting a rule of thumb. The mechanism is what matters: nothing from the builder stage reaches the final image unless a `COPY --from=` names it.

### 2.1 Base Image Decision Table

| Base family | libc | Shell / pkg manager | Choose when | Costs and caveats |
| :--- | :--- | :--- | :--- | :--- |
| **`scratch`** | none | none | Fully static binaries (Go with `CGO_ENABLED=0`, Rust on a musl target) | You must copy CA certificates, timezone data (`/usr/share/zoneinfo`) and any `/etc/passwd` entry yourself. No debugging tools at all. |
| **Distroless** (e.g. `gcr.io/distroless/*`) | glibc (Debian-based) | none (a `:debug` variant adds busybox) | Node, Python, Java, or dynamically linked Go/Rust where you want no shell | Cannot `RUN` anything in the final stage; everything arrives by `COPY --from`. Health checks must be an application binary or runtime one-liner, not `curl`. |
| **Hardened minimal images** (Chainguard/Wolfi-style) | glibc | usually none in runtime variants; `-dev` variants add them | You want frequently rebuilt images with a low known-CVE count and published SBOM/signatures | Vendor terms differ on which tags are free versus paid; check current terms before depending on version-pinned tags. Not Debian: package names differ in `-dev` builder stages. |
| **Debian/Ubuntu `-slim`** | glibc | `sh`, `apt` | You need OS packages at runtime (e.g. `libpq5`, `ffmpeg`, fonts) or broad wheel/binary compatibility | Larger; shell and `apt` remain. Compensate with non-root, read-only rootfs and regular rebuilds. |
| **Alpine** | **musl** | `sh` (busybox), `apk` | Small images with a shell, for software known to work on musl | See musl caveats below. |
| **Vendor enterprise bases** (e.g. UBI-style) | glibc | varies (`micro`/`minimal` variants) | Organizational or support-contract requirement | Larger; follow the vendor's patch cadence. |

**musl caveats (Alpine)** — the reasons "just use Alpine" fails in practice:
- **Binary compatibility**: anything compiled against glibc will not load on musl. Prebuilt Node native addons, Python wheels tagged `manylinux`, and vendor-supplied `.so` files are affected. Python needs `musllinux` wheels; when a package does not publish one, pip/uv compiles from source, which needs a compiler toolchain in the builder and makes builds slow.
- **Never mix libcs across stages**: a `node_modules` tree or virtualenv built in an Alpine stage must not be copied into a glibc runtime stage (distroless, slim), and vice versa. Build and run on the same libc family.
- **DNS resolver differences**: musl's resolver behaves differently from glibc's (search-domain handling, parallel A/AAAA queries, historically limited TCP fallback in older releases). Symptoms are intermittent resolution failures under Kubernetes `ndots:5` search paths. Test name resolution in the real cluster before standardizing.
- **Allocator and threading performance**: musl's malloc is simpler than glibc's; allocation-heavy multi-threaded workloads can be measurably slower. Benchmark your own workload rather than assuming either way.
- **Locale/`iconv` gaps**: musl has minimal locale support; software that depends on glibc locales or `getaddrinfo` extensions may misbehave.

**Decision rule**: static binary → `scratch` or distroless `static`; managed runtime without OS packages → distroless or a hardened minimal image; needs OS packages or broad wheel compatibility → `-slim`; Alpine only when every native dependency is verified on musl.

### 2.2 Tags, Digests and Rebuild Cadence

A tag is a mutable pointer; a digest is content-addressed. Pin by digest for reproducibility and let an update bot (Renovate or Dependabot) raise PRs that move the digest, so patching is a reviewed change instead of a silent one.

```bash
# Resolve the multi-arch index digest for a tag, then pin: FROM image:tag@sha256:DIGEST
IMAGE_REF="node:22-bookworm-slim"
docker buildx imagetools inspect "$IMAGE_REF" --format '{{json .Manifest.Digest}}'
```

Digest pinning without a rebuild cadence freezes vulnerabilities in place. Rebuild and redeploy on a schedule (weekly is a common starting point) even when application code has not changed, because base-image fixes only reach production through a rebuild.

---

## 3. Industrial-Grade Production Dockerfiles

All examples assume BuildKit (the default builder in current Docker Engine and required for `RUN --mount`). The first line `# syntax=docker/dockerfile:1` selects the current stable Dockerfile frontend. Version tags are illustrative.

Two BuildKit mounts carry most of the value:
- `--mount=type=cache,target=...` persists a package-manager cache directory **across builds** without ever writing it into a layer. It speeds up rebuilds when the dependency layer is invalidated; it does not replace correct layer ordering.
- `--mount=type=secret,id=...` exposes a credential to a single `RUN` step as a file (or environment variable) that is never written to a layer or to `docker history`. `ARG` and `ENV` are not secret: both are recoverable from image metadata.

### 3.1 Node.js / Next.js Production Dockerfile (Standalone)

Build and runtime stages share the same libc family (Debian glibc): native addons compiled in an Alpine builder do not load in a glibc distroless runtime.

```dockerfile
# syntax=docker/dockerfile:1
ARG NODE_MAJOR=22

# 1. Dependency Resolution Stage (cached until the lockfile changes)
FROM node:${NODE_MAJOR}-bookworm-slim AS deps
WORKDIR /app
COPY package.json package-lock.json ./
# Private registry token is mounted for this step only; it never lands in a layer.
RUN --mount=type=cache,target=/root/.npm \
    --mount=type=secret,id=npmrc,target=/root/.npmrc \
    npm ci --ignore-scripts

# 2. Builder Stage
FROM node:${NODE_MAJOR}-bookworm-slim AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
ENV NODE_ENV=production
RUN --mount=type=cache,target=/app/.next/cache npm run build

# 3. Minimal Production Runtime Stage (entrypoint of this image is the node binary)
FROM gcr.io/distroless/nodejs${NODE_MAJOR}-debian12:nonroot AS runner
WORKDIR /app

ENV NODE_ENV=production
ENV PORT=3000
ENV HOSTNAME="0.0.0.0"

# Copy standalone build output and static public files
COPY --from=builder --chown=nonroot:nonroot /app/public ./public
COPY --from=builder --chown=nonroot:nonroot /app/.next/standalone ./
COPY --from=builder --chown=nonroot:nonroot /app/.next/static ./.next/static

USER nonroot
EXPOSE 3000

CMD ["server.js"]
```

Notes:
- `output: "standalone"` must be set in the Next.js config, otherwise `.next/standalone` does not exist.
- `--ignore-scripts` (R-119) blocks dependency install scripts. If a dependency genuinely needs its build step (native addons), run `npm rebuild PACKAGE_NAME` for that named package in the builder stage instead of enabling scripts globally.
- For a plain Node service (no Next.js) add a production-only prune stage: `npm ci --omit=dev --ignore-scripts`, copy that `node_modules` plus `dist/` into the runtime stage, and set `CMD ["dist/server.js"]`.
- Never use `npm start` as the container command: `npm` becomes PID 1 and signal delivery to the Node process is unreliable (section 5).

### 3.2 Go High-Performance Microservice Dockerfile (Scratch Base)

The builder runs on the build machine's native architecture and cross-compiles for the target, which avoids slow QEMU emulation in multi-arch builds (section 7).

```dockerfile
# syntax=docker/dockerfile:1
# 1. Compiler Stage
FROM --platform=$BUILDPLATFORM golang:1.24-alpine AS builder
RUN apk add --no-cache ca-certificates tzdata
WORKDIR /build

COPY go.mod go.sum ./
RUN --mount=type=cache,target=/go/pkg/mod go mod download

COPY . .
ARG TARGETOS TARGETARCH
# CGO_ENABLED=0 builds a completely static Linux ELF binary
RUN --mount=type=cache,target=/go/pkg/mod \
    --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build \
    -trimpath -ldflags="-s -w" \
    -o /build/api-service ./cmd/api

# Create non-root user credentials to copy into scratch
RUN echo "appuser:x:10001:10001:App User:/:/sbin/nologin" > /etc/passwd_app

# 2. Ultra-Minimal Runtime (no shell, no libc, no package manager)
FROM scratch
WORKDIR /

# Copy SSL root certificates, timezone data and user credentials
COPY --from=builder /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/
COPY --from=builder /usr/share/zoneinfo /usr/share/zoneinfo
COPY --from=builder /etc/passwd_app /etc/passwd
COPY --from=builder /build/api-service /api-service

USER 10001:10001
EXPOSE 8080

ENTRYPOINT ["/api-service"]
```

If the service needs cgo (for example a C-backed SQLite driver), a static `scratch` image no longer works without extra effort: build on a Debian-based Go image and run on distroless `base`/`cc`, keeping libc consistent between stages.

### 3.3 Python Service Dockerfile (uv, locked, virtualenv copy)

The dependency layer is keyed on `uv.lock` + `pyproject.toml` only, so source edits do not reinstall packages. The project is installed non-editable, so the runtime stage needs only the virtualenv.

```dockerfile
# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13

FROM python:${PYTHON_VERSION}-slim-bookworm AS builder
# Pin the uv image by version and digest in real use.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# 1. Third-party dependencies only (cached until the lockfile changes)
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

# 2. The project itself, installed into the venv (not editable)
COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

FROM python:${PYTHON_VERSION}-slim-bookworm AS runner
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home app
WORKDIR /app
COPY --from=builder --chown=10001:10001 /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

Notes:
- `UV_LINK_MODE=copy` is required because the cache mount and the venv are on different filesystems (hardlinks cannot cross them). `UV_COMPILE_BYTECODE=1` moves `.pyc` generation to build time, which matters with a read-only root filesystem.
- The virtualenv's interpreter is a symlink to the base image's Python, so builder and runner **must** use the same base image and the venv must live at the same path in both.
- Runtime OS libraries (for example `libpq5`) go in the runner stage via `apt-get install --no-install-recommends`; their `-dev` headers and compilers stay in the builder.
- The same shape works for pip: `RUN --mount=type=cache,target=/root/.cache/pip pip install --require-hashes -r requirements.txt` into a venv, then copy the venv.

### 3.4 Rust Service Dockerfile (cache mounts, distroless `cc`)

```dockerfile
# syntax=docker/dockerfile:1
FROM rust:1-bookworm AS builder
WORKDIR /src
COPY . .
# target/ is a cache mount, so the binary must be copied out within the same RUN.
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/usr/local/cargo/git \
    --mount=type=cache,target=/src/target \
    cargo build --locked --release \
 && cp target/release/api /usr/local/bin/api

FROM gcr.io/distroless/cc-debian12:nonroot AS runner
COPY --from=builder /usr/local/bin/api /api
USER nonroot
EXPOSE 8080
ENTRYPOINT ["/api"]
```

Notes:
- `--locked` fails the build when `Cargo.lock` is out of date instead of silently resolving new versions (R-118).
- The `cc` distroless variant carries glibc and `libgcc`, which a default dynamically linked Rust binary needs. Verify the binary's dynamic dependencies in the builder with `ldd`; prefer `rustls` over a system OpenSSL dependency so the runtime image needs no extra shared libraries.
- For `scratch`, build a static binary against a musl target (`x86_64-unknown-linux-musl` / `aarch64-unknown-linux-musl`) and benchmark allocation-heavy paths, per the musl caveats in 2.1.
- Cache mounts are local to a builder. On ephemeral CI runners without a persisted BuildKit cache they start empty; `cargo-chef` (a dependency-only layer) plus a registry or CI layer cache is the usual alternative there.

### 3.5 Java (JVM) Service Dockerfile (Maven, distroless Java)

```dockerfile
# syntax=docker/dockerfile:1
ARG JAVA_VERSION=21

FROM eclipse-temurin:${JAVA_VERSION}-jdk AS builder
WORKDIR /src
COPY mvnw pom.xml ./
COPY .mvn ./.mvn
# Resolve dependencies in their own layer (cached until pom.xml changes)
RUN --mount=type=cache,target=/root/.m2 ./mvnw -B -ntp dependency:go-offline
COPY src ./src
# Assumes the build produces exactly one runnable jar in target/
RUN --mount=type=cache,target=/root/.m2 ./mvnw -B -ntp package -DskipTests \
 && cp target/*.jar /src/app.jar

# Entrypoint of this image is `java -jar`
FROM gcr.io/distroless/java${JAVA_VERSION}-debian12:nonroot AS runner
WORKDIR /app
COPY --from=builder --chown=nonroot:nonroot /src/app.jar /app/app.jar
# Size the heap from the container memory limit instead of a fixed -Xmx.
ENV JAVA_TOOL_OPTIONS="-XX:MaxRAMPercentage=75.0 -XX:+ExitOnOutOfMemoryError"
USER nonroot
EXPOSE 8080
CMD ["/app/app.jar"]
```

Notes:
- Tests are skipped here only because CI runs them in a separate job before the image build; do not skip them if the Dockerfile is the only place the build runs.
- `MaxRAMPercentage=75` is a starting point: the remainder covers metaspace, thread stacks, direct buffers and the code cache. Raise or lower it after observing resident memory against the container limit. `ExitOnOutOfMemoryError` converts a wedged JVM into a restart (R-055 style crash-and-restart).
- The JVM writes temporary files; with a read-only root filesystem mount a `tmpfs` at `/tmp`.
- Frameworks that support layered jars or class-data sharing can split dependencies from application classes into separate layers to improve push/pull deduplication; follow the framework's current documentation for the exact extraction command.

### 3.6 Passing Build Secrets Correctly

```bash
# File-based secret (matches --mount=type=secret,id=npmrc in 3.1)
docker buildx build --secret id=npmrc,src="$HOME/.npmrc" -t api:dev .

# Environment-based secret: the value of NPM_TOKEN in the calling shell is exposed
# to the RUN step at /run/secrets/NPM_TOKEN
docker buildx build --secret id=NPM_TOKEN,env=NPM_TOKEN -t api:dev .

# Private git dependencies over SSH without copying keys into the image
# (Dockerfile step uses: RUN --mount=type=ssh go mod download)
docker buildx build --ssh default -t api:dev .
```

Inside the Dockerfile, read the mounted file in the same `RUN` step and do not echo it:

```dockerfile
RUN --mount=type=secret,id=NPM_TOKEN \
    NPM_TOKEN="$(cat /run/secrets/NPM_TOKEN)" npm ci --ignore-scripts
```

Runtime secrets (database passwords, API keys) are a separate concern: they are injected by the orchestrator at start time (Kubernetes Secrets, a secrets manager, workload identity) and never baked in (R-064).

### 3.7 `.dockerignore`

The build context is sent to the builder before any instruction runs, and `COPY . .` copies whatever is in it. A missing `.dockerignore` is the most common way credentials and multi-gigabyte directories end up in images.

```text
# VCS and CI metadata
.git
.github
# Local secrets and environment files
.env
.env.*
*.pem
*.key
# Dependencies and build outputs (always rebuilt inside the image)
node_modules
.next
dist
target
.venv
__pycache__
*.pyc
# Tooling and editor noise
.vscode
.idea
coverage
# Container files themselves
Dockerfile*
compose*.yaml
```

For a strict posture, invert it: start with `*` (ignore everything) and re-include only what the build needs using `!src`, `!package.json`, and so on. New files are then excluded by default.

---

## 4. Container Security Hardening Matrix

| Security Control | Purpose | Implementation |
| :--- | :--- | :--- |
| **Non-Root Execution** | Limits what a compromised process can do inside the container and removes the easiest breakout preconditions | `USER 10001:10001` in Dockerfile; `runAsNonRoot: true` in Kubernetes |
| **Read-Only Root Filesystem** | Stops attackers from dropping executables or modifying application code; forces writable paths to be explicit | `readOnlyRootFilesystem: true` plus `emptyDir`/`tmpfs` mounts for `/tmp` and caches |
| **Drop Linux Capabilities** | Strips kernel capabilities the default set still grants (e.g. `CAP_NET_RAW`, `CAP_CHOWN`, `CAP_SETUID`) | `securityContext.capabilities.drop: ["ALL"]` |
| **No New Privileges** | Disallows `setuid` binaries from gaining root | `allowPrivilegeEscalation: false` / `--security-opt=no-new-privileges` |
| **Seccomp Profile** | Blocks rarely needed, historically exploitable syscalls | Docker applies its default profile unless disabled; in Kubernetes set `seccompProfile.type: RuntimeDefault` explicitly |
| **Resource Constraints** | Prevents one container's leak or fork bomb from starving the node | Explicit memory/CPU requests and limits (R-160); `--pids-limit` |
| **No Host Access** | Avoids handing over the node | Never `--privileged`, never mount the Docker socket, no `hostNetwork`/`hostPID`, no `hostPath` to sensitive directories |

### 4.1 Hardened `docker run`

```bash
IMAGE_REF="registry.internal/api@sha256:REPLACE_WITH_DIGEST"

docker run --rm \
  --user 10001:10001 \
  --read-only \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --cap-drop=ALL \
  --security-opt=no-new-privileges \
  --pids-limit=256 \
  --memory=512m --cpus=1 \
  --publish 127.0.0.1:8080:8080 \
  "$IMAGE_REF"
```

The numeric limits are starting points: size memory from observed resident set plus headroom, and the PID limit from the process/thread count under load.

### 4.2 Kubernetes Equivalent

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: api
spec:
  securityContext:
    runAsNonRoot: true
    runAsUser: 10001
    runAsGroup: 10001
    fsGroup: 10001
    seccompProfile:
      type: RuntimeDefault
  containers:
    - name: api
      image: registry.internal/api@sha256:REPLACE_WITH_DIGEST
      securityContext:
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities:
          drop: ["ALL"]
      resources:
        requests: { cpu: 250m, memory: 256Mi }
        limits: { memory: 512Mi }
      volumeMounts:
        - { name: tmp, mountPath: /tmp }
  volumes:
    - name: tmp
      emptyDir: { medium: Memory, sizeLimit: 64Mi }
```

Capability notes: a service that listens on a port above 1023 needs no capabilities at all, so listen on a high port and let the Service/ingress map 80/443. Add back a single capability (for example `NET_BIND_SERVICE`) only with a written reason. A memory-backed `emptyDir` counts against the container's memory limit. Cluster-level policy for these settings is covered in [kubernetes-cloud.md](kubernetes-cloud.md).

### 4.3 Image Scanning, SBOM and Signing

Scan the exact artifact that will be deployed (by digest), generate an SBOM (R-124), and sign the digest (R-125). Scanner selection, severity gates and triage are covered in [security-scanning-sast.md](../../pipelines/security-scanning-sast.md).

```bash
IMAGE_DIGEST_REF="registry.internal/api@sha256:REPLACE_WITH_DIGEST"

# 1. Vulnerability gate: fail on fixable High/Critical findings
trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 "$IMAGE_DIGEST_REF"

# 2. SBOM for the image (CycloneDX JSON)
syft "$IMAGE_DIGEST_REF" -o cyclonedx-json > sbom.cdx.json

# 3. Keyless signature bound to the CI workload identity (requires an OIDC token in CI)
cosign sign --yes "$IMAGE_DIGEST_REF"

# 4. Verification at deploy/admission time: pin WHO may have signed, not just "is signed"
cosign verify \
  --certificate-identity-regexp '^https://github\.com/ORG_NAME/REPO_NAME/\.github/workflows/release\.yml@refs/heads/main$' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  "$IMAGE_DIGEST_REF"
```

Rules of thumb:
- Sign and verify **digests**, never tags: a tag can be moved after signing.
- A signature proves origin, not safety. Verification is only meaningful when the expected identity (workflow path and ref) is pinned, and when an admission controller actually rejects unsigned images.
- BuildKit can attach SBOM and provenance attestations at build time (`docker buildx build --sbom=true --provenance=mode=max --push`); attestations are stored alongside the image in the registry.
- A scan result is a snapshot. New CVEs are published against old images, so rescan images that are running in production on a schedule, not only at build.

---

## 5. PID 1, Signals and Graceful Shutdown

The kernel treats PID 1 in a PID namespace specially: signals whose disposition is the default action are not delivered to it. A process that has not installed a `SIGTERM` handler therefore ignores `docker stop` and is `SIGKILL`ed when the grace period ends (10 seconds by default for `docker stop`; `terminationGracePeriodSeconds`, default 30, in Kubernetes). PID 1 is also responsible for reaping orphaned child processes; if it does not, zombies accumulate.

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| Container always takes the full grace period to stop; in-flight requests are cut | Shell-form `CMD node server.js` runs `/bin/sh -c`, so the shell is PID 1 and does not forward signals | Exec form: `CMD ["node", "server.js"]` |
| Entrypoint script starts the app but signals never reach it | Script launched the app as a child | End the script with `exec "$@"` so the app replaces the shell |
| App is PID 1 but still ignores `SIGTERM` | No handler registered; default action is suppressed for PID 1 | Register a `SIGTERM` handler that stops accepting work, drains, and exits (R-147) |
| Zombie processes pile up (app spawns subprocesses) | PID 1 does not reap children | Use a minimal init: `docker run --init`, or `tini` as `ENTRYPOINT ["/sbin/tini", "--"]` |
| Process manager (`npm`, `pm2`, `gunicorn` wrapper script) swallows signals | Extra parent between runtime and app | Run the runtime binary directly; let the orchestrator do restarts |

A correct entrypoint wrapper, when one is unavoidable (requires a base image with a shell):

```bash
#!/bin/sh
set -eu
# One-time setup that must happen at start (never secrets fetched into files on a read-only rootfs)
umask 027
# Replace the shell with the application so it becomes PID 1 and receives signals.
exec "$@"
```

Shutdown budget: the application's drain timeout must be shorter than the orchestrator's grace period, and in Kubernetes the load balancer keeps sending traffic briefly after `SIGTERM` because endpoint removal is asynchronous. The sequencing (preStop delay, readiness flip, drain) is detailed in [deployment-strategies.md](../../pipelines/deployment-strategies.md). If the runtime expects a different signal (for example nginx prefers `SIGQUIT` for graceful shutdown), declare it with `STOPSIGNAL`.

---

## 6. Health Checks

- Kubernetes **ignores** the Dockerfile `HEALTHCHECK`; it uses its own liveness/readiness/startup probes (R-145). `HEALTHCHECK` matters for plain Docker, Compose (`depends_on.condition: service_healthy`), and platforms that read the Docker health state (check your platform's documentation).
- Minimal images have no `curl` or `wget`. Do not add them just for a probe: give the application a `healthcheck` subcommand, or use the language runtime.
- Liveness must be cheap and local (is the process able to serve?). Checking the database in a liveness probe converts a database blip into a fleet-wide restart storm; dependency checks belong in readiness.

```dockerfile
# Go / Rust: the service binary implements `healthcheck` (GET http://127.0.0.1:8080/healthz, exit 0/1)
HEALTHCHECK --interval=10s --timeout=2s --start-period=20s --retries=3 \
  CMD ["/api-service", "healthcheck"]
```

```dockerfile
# Node on distroless (no shell): exec-form with the absolute node path of that image
HEALTHCHECK --interval=10s --timeout=2s --start-period=20s --retries=3 \
  CMD ["/nodejs/bin/node", "-e", "fetch('http://127.0.0.1:3000/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
```

`--start-period` should cover the slowest observed cold start; `--timeout` must be lower than `--interval`. The values above are starting points.

---

## 7. Multi-Architecture Builds

Build `linux/amd64` and `linux/arm64` when developers use ARM laptops or production runs on ARM instances (often cheaper per unit of compute; verify for your workload). A multi-arch image is a manifest list pointing at one image per platform; the runtime pulls the matching one.

```bash
IMAGE_TAG="registry.internal/api:1.4.2"

docker buildx create --name multiarch --use
docker buildx build \
  --platform linux/amd64,linux/arm64 \
  --sbom=true --provenance=mode=max \
  --cache-from "type=registry,ref=registry.internal/api:buildcache" \
  --cache-to "type=registry,ref=registry.internal/api:buildcache,mode=max" \
  --tag "$IMAGE_TAG" --push .

# Confirm both platforms are present in the pushed manifest list
docker buildx imagetools inspect "$IMAGE_TAG"
```

| Approach | How | Choose when |
| :--- | :--- | :--- |
| **Cross-compile in the builder** | `FROM --platform=$BUILDPLATFORM` + `TARGETOS`/`TARGETARCH` build args (see 3.2) | Go, Rust with cross toolchains, anything with a real cross-compiler. Fastest. |
| **QEMU emulation** | `docker buildx build --platform ...` with binfmt emulators installed | Interpreted stacks with few native builds. Simple, but emulated compilation can be many times slower. |
| **Native runner per architecture** | Build each platform on a matching runner, push by digest, then `docker buildx imagetools create` to assemble the manifest list | Heavy native compilation (C extensions, JVM native image) where emulation is too slow. |

Hazards: a `--load` into the local Docker image store historically supports a single platform only (push to a registry for multi-arch); tests executed during an emulated build prove little about real hardware, so run the test suite on at least one native runner per architecture you ship.

---

## 8. Image-Size and Layer-Cache Diagnosis

### 8.1 Where did the size go?

```bash
IMAGE_TAG="api:dev"

# Per-layer size and the instruction that created it
docker history --no-trunc --format '{{.Size}}\t{{.CreatedBy}}' "$IMAGE_TAG"

# Total size and configured user/entrypoint
docker image inspect "$IMAGE_TAG" \
  --format 'size={{.Size}} user={{.Config.User}} entrypoint={{.Config.Entrypoint}}'

# Interactive per-layer file diff (third-party tool); flags files added then deleted in later layers
dive "$IMAGE_TAG"

# Build cache disk usage on the builder
docker buildx du
```

Common causes: a file deleted in a later layer still occupies the earlier layer (delete in the same `RUN` that created it, or keep it in the builder stage); dev dependencies copied into the runtime stage; `COPY . .` in the runtime stage dragging in sources, tests and `.git`; package-manager caches written into a layer because no cache mount or cleanup was used; `chown -R` in a separate `RUN`, which duplicates every file it touches (use `COPY --chown`).

### 8.2 Why did the cache miss?

BuildKit reuses a layer when the instruction text, its parent layer, and (for `COPY`/`ADD`) the content checksums of the copied files are unchanged. Once one layer misses, every later layer in that stage rebuilds.

| Observation | Cause | Fix |
| :--- | :--- | :--- |
| Dependencies reinstall on every source edit | `COPY . .` placed before the install step | Copy manifests + lockfile, install, then copy sources |
| Everything rebuilds on every commit | A build arg that changes per commit (`GIT_SHA`, build date) declared early | Declare volatile `ARG`s as late as possible, ideally in the final stage only |
| Cache never hits on CI but hits locally | Ephemeral runners start with an empty builder | Export/import cache: `--cache-to/--cache-from` with `type=registry` or the CI provider's cache backend, `mode=max` to include intermediate stages |
| `apt-get install` installs stale or missing packages | `apt-get update` cached in an earlier, separate layer | Always `apt-get update && apt-get install` in one `RUN` |
| Context upload is slow before step 1 | Huge build context | Fix `.dockerignore` (3.7) |

```bash
# See exactly which steps were CACHED and full step output
docker buildx build --progress=plain -t api:dev . 2>&1 | grep -E 'CACHED|^#[0-9]+ \['

# Rebuild one stage without discarding the rest of the cache
docker buildx build --no-cache-filter builder -t api:dev .

# Static checks: Dockerfile lint
hadolint Dockerfile
docker buildx build --check .
```

---

## 9. Compose for Local Development

Compose is a development and integration-test tool here; production orchestration is covered in [kubernetes-cloud.md](kubernetes-cloud.md). Keep one Dockerfile with a `dev` target stage rather than a separate dev Dockerfile, so dev and production share the same base and dependency layers.

```yaml
# compose.yaml
name: myapp

services:
  api:
    build:
      context: .
      target: dev
    command: ["npm", "run", "dev"]
    environment:
      DATABASE_URL: postgres://app:${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD in .env}@db:5432/app
      REDIS_URL: redis://cache:6379/0
    ports:
      - "127.0.0.1:3000:3000"
    depends_on:
      db:
        condition: service_healthy
      cache:
        condition: service_started
    develop:
      watch:
        - action: sync
          path: ./src
          target: /app/src
        - action: rebuild
          path: package-lock.json
    init: true

  db:
    image: postgres:17
    environment:
      POSTGRES_USER: app
      POSTGRES_DB: app
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD in .env}
    volumes:
      - db-data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U app -d app"]
      interval: 5s
      timeout: 3s
      retries: 10
    ports:
      - "127.0.0.1:5432:5432"

  cache:
    image: redis:7
    command: ["redis-server", "--save", "", "--appendonly", "no"]

  mailpit:
    image: axllent/mailpit
    profiles: ["mail"]
    ports:
      - "127.0.0.1:8025:8025"

volumes:
  db-data:
```

Decisions encoded above:
- **Bind ports to `127.0.0.1`**. A bare `"5432:5432"` publishes on all interfaces, and Docker's port publishing typically bypasses host firewall rules managed by tools such as `ufw`.
- **`depends_on` with `condition: service_healthy`** waits for the database to accept connections; plain `depends_on` only waits for the container to start. The application should still retry connections, because dependencies restart.
- **`develop.watch`** (run with `docker compose up --watch`) syncs source edits and rebuilds on lockfile changes; it avoids bind-mounting `node_modules` from a host with a different OS/architecture.
- **`${VAR:?message}`** fails fast when a required variable is missing. The `.env` file is for local development only, is git-ignored, and is excluded by `.dockerignore`.
- **`profiles`** keep optional services out of the default `up`.
- The data-directory path and image majors are illustrative; check the image's documentation when changing major versions, as mount paths can change between them.

---

## 10. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Running as Root** | Missing `USER` directive in Dockerfile | A process compromise starts with root inside the container, which is the precondition for most container-escape techniques | Always specify unprivileged user (`USER 10001:10001` or `nonroot`) |
| **Including Build Tools in Runtime** | Single-stage Dockerfile containing gcc/npm/git | Large image and a wide vulnerability and post-exploitation surface | Multi-stage build with a minimal runtime stage |
| **Baking Secrets into Image** | `ENV SECRET=xyz`, `ARG TOKEN`, or `COPY .env .` in Dockerfile | Secret is recoverable from layers or `docker history` by anyone who can pull the image | BuildKit secret mounts for build time; orchestrator-injected secrets at runtime |
| **Using Latest Tag** | `FROM node:latest` | Non-deterministic builds; upstream breaking changes break CI | Pin base images to immutable SHA digests and update them through reviewed PRs |
| **Mixing libc Between Stages** | Alpine builder, glibc runtime (or the reverse) | Native modules fail at load time with missing-symbol or "not found" errors | Same libc family in build and runtime stages (2.1) |
| **Shell-Form `CMD` / `npm start`** | Extra process as PID 1 | `SIGTERM` never reaches the app; every deploy cuts in-flight requests after the grace period | Exec-form command running the runtime binary directly (section 5) |
| **`curl` Installed Only for Health Checks** | Probe written as a shell one-liner | Re-adds a download tool the minimal base was chosen to remove | Application `healthcheck` subcommand or orchestrator HTTP probe |
| **Database Check in Liveness Probe** | Liveness and readiness conflated | A dependency outage restarts every replica simultaneously | Liveness local-only; dependencies in readiness |
| **Writable Paths Discovered in Production** | Read-only rootfs enabled without testing | Crash on first write to `/tmp`, cache dir or PID file | Run the test suite with `--read-only` locally/CI and mount explicit `tmpfs` paths |
| **Signing or Deploying by Tag** | Tag treated as an identity | Tag is re-pointed after scan/sign; deployed bits differ from verified bits | Scan, sign, and deploy the same digest |
| **Digest Pinned, Never Rebuilt** | Pinning without an update bot or schedule | Known CVEs stay in production indefinitely | Automated digest-bump PRs plus scheduled rebuilds |
| **Mounting the Docker Socket** | "Docker-in-Docker" convenience for CI or sidecars | Any process with socket access controls the host as root | Rootless/daemonless builders (BuildKit, Kaniko-style) or isolated ephemeral build VMs |

---

## 11. Verification Checklist & Production Audit

- [ ] All Dockerfiles use multi-stage builds separating compilation from runtime.
- [ ] Base images specify immutable digests (e.g., `node:22-bookworm-slim@sha256:...`), and an update bot or schedule moves them.
- [ ] Build and runtime stages use the same libc family; Alpine is used only where every native dependency is verified on musl.
- [ ] No container runs with `USER root`; `docker image inspect` shows a non-root `Config.User`.
- [ ] Package managers (`apk`, `apt-get`) and shells are absent from the final runtime image, or their presence is a documented decision.
- [ ] Dependency installs are lockfile-frozen (`npm ci`, `uv sync --locked`, `cargo build --locked`) and install scripts are disabled unless justified.
- [ ] No secret appears in `docker history --no-trunc` or in any layer; build credentials use `--mount=type=secret`.
- [ ] `.dockerignore` excludes `.git`, env files, keys, dependencies and build outputs.
- [ ] The command is exec-form, the application handles `SIGTERM`, and `docker stop` returns in well under the grace period.
- [ ] The container starts and passes its tests with `--read-only --cap-drop=ALL --security-opt=no-new-privileges`.
- [ ] Health checks do not depend on tools absent from the image; liveness does not call downstream dependencies.
- [ ] Vulnerability scan of the deployable digest passes the agreed gate (no fixable High/Critical), and running images are rescanned on a schedule.
- [ ] An SBOM is generated and the image digest is signed; deploy-time verification pins the expected signer identity.
- [ ] Multi-arch images list every intended platform in `docker buildx imagetools inspect`.
- [ ] Container configuration has been checked against the CIS Docker Benchmark (for example with `docker-bench-security`) and deviations are recorded.

<!-- devskill:eof path=sections/devops-infrastructure/docker-containers.md read-check=826648 -->
