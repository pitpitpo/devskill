# 🐚 Shell & Bash Production Standard (`shell-bash.md`)

> **Capability Focus**: Modern Strict Bash & Portable POSIX `sh` (Container Entrypoints, CI/CD Automation, Hooks & SRE Runbooks)  
> **Version Policy**: Evergreen guide — verify local Bash/POSIX shell capabilities on target hosts/images (`R-281`, `R-282`).  
> **Tooling Stack**: `shellcheck`, `shfmt`, `bats-core` (Bash Automated Testing System), `bash -n`  
> **Classification**: CI/CD Automation, Container Entrypoints, SRE Runbooks, Pre-Commit/Agent Hooks & Infrastructure Glue  
> **Applicability**: Platform Engineers, DevOps/SREs, Backend Engineers, Security Engineers  
> **Prerequisites**: POSIX Process Model, Exit Codes & Signals, File Descriptors (`stdin`/`stdout`/`stderr`), Quoting & Word Splitting  

---

## 1. Title, Metadata & Scope

Shell scripts hold together CI/CD pipelines, Docker entrypoints, database backup cronjobs, deployment rollbacks, and autonomous agent safety hooks. Because shells silently ignore failures and split unquoted strings on whitespace by default, sloppy shell scripts cause catastrophic production outages:
1. **Silent Partial Failure**: Without `set -euo pipefail`, a failed `cd` or failed build command continues blindly—executing destructive commands like `rm -rf /` or shipping broken artifacts.
2. **Word Splitting & Glob Expansion Bugs**: Unquoted variables (`rm -rf $BUILD_DIR/*`) shatter on filenames with spaces or expand `*` unpredictably.
3. **Command Injection via `eval` or Unsanitized Input**: Passing untrusted PR titles, branch names, or filenames into `eval`, `bash -c`, or unquoted pipelines leads directly to CI/CD secret exfiltration and RCE.
4. **Leaked Temp Files & Partial Writes**: Writing directly to target files corrupts config/state on crash; omitting `trap` cleanup fills `/tmp` disks.
5. **Non-Idempotent Automation**: Scripts that fail or corrupt state when re-run after a transient network error cannot safely operate in automated pipelines.

This standard defines fail-closed, `shellcheck`-clean production shell engineering for both Bash 5.x and portable POSIX `sh`.

---

## 2. Core Philosophy & Golden Rules

> **"Fail Fast with `set -euo pipefail`, Quote Every Expansion, Never `eval` Untrusted Input, Clean Up with `trap`, and Know When to Switch to Python/Go."**

1. **Strict Mode Mandatory**: Every Bash script MUST open with `#!/usr/bin/env bash` and `set -Eeuo pipefail` (plus `IFS=$'\n\t'` where appropriate). Every POSIX `sh` script MUST open with `#!/bin/sh` and `set -eu`.
2. **Quote Every Variable Expansion**: Write `"${var}"` and `"${array[@]}"`—never bare `$var` or `$*`.
3. **Zero `eval` / Zero Injection**: Never pass external or user-controlled data to `eval`, `sh -c`, or unquoted SSH commands. Use Bash arrays for dynamic argument lists and `--` to terminate option parsing (`rm -rf -- "${dir}"`).
4. **Complexity Ceiling (~150 Lines)**: If a script requires nested JSON mutation, complex retries, concurrent workers, or non-trivial data structures, **stop writing Bash** and implement it in Python or Go.
5. **Lint & Test Every Script**: Every script MUST pass `bash -n`, `shellcheck -S warning`, `shfmt -d`, and `bats` unit tests in CI.

---

## 3. Architecture & Safe Script Lifecycle

```
             Production Shell Script Execution Lifecycle
┌────────────────────────────────────────────────────────────────┐
│ 1. Shebang + Strict Mode (`set -Eeuo pipefail`)                │
│ 2. Constant Definitions (`readonly SCRIPT_DIR=...`)            │
│ 3. Cleanup Trap (`trap cleanup EXIT` — deletes `mktemp` dirs)  │
│ 4. Dependency & Arg Validation (`command -v jq`, `--` guards)  │
│ 5. Structured Logging (status → stderr; data output → stdout)  │
│ 6. Atomic Mutations (`mktemp` → write → `mv -f` same FS)       │
│ 7. Deterministic Exit Code (0 = success, non-zero = failure)   │
└────────────────────────────────────────────────────────────────┘
```

### Bash vs. POSIX `sh` Decision Matrix

| Context | Choice | Rationale |
|---|---|---|
| Minimal Alpine / Distroless container entrypoints | **POSIX `sh`** (`#!/bin/sh`) | `bash` is often absent in minimal images |
| CI scripts, hooks, dev tooling (macOS/Linux) | **Bash** (`#!/usr/bin/env bash`) | Arrays, `pipefail`, `[[ ... ]]`, local vars |
| Complex API calls, JSON parsing, retries, >150 LOC | **Python 3 / Go** | Type safety, structured errors, unit testability |

---

## 4. Concrete Production Code & Patterns

### 4.1 Production Bash Script Template (Strict, Atomic, Trap-Safe)

```bash
#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

readonly SCRIPT_NAME="${0##*/}"
TMP_DIR=""

log_info()  { printf '[%s] [INFO]  %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }
log_error() { printf '[%s] [ERROR] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }

cleanup() {
  local exit_code=$?
  if [[ -n "${TMP_DIR}" && -d "${TMP_DIR}" ]]; then
    rm -rf -- "${TMP_DIR}"
  fi
  exit "${exit_code}"
}
trap cleanup EXIT

require_cmd() {
  local cmd="$1"
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    log_error "Missing required command: ${cmd}"
    exit 127
  fi
}

atomic_write() {
  local target_path="$1"
  local content="$2"
  local target_dir
  target_dir="$(dirname -- "${target_path}")"

  local staging_file
  staging_file="$(mktemp "${target_dir}/.tmp.${SCRIPT_NAME}.XXXXXX")"
  printf '%s\n' "${content}" > "${staging_file}"
  chmod 0644 -- "${staging_file}"
  mv -f -- "${staging_file}" "${target_path}"
}

main() {
  local output_file="${1:-}"
  if [[ -z "${output_file}" ]]; then
    log_error "Usage: ${SCRIPT_NAME} <output-file>"
    exit 2
  fi

  require_cmd jq
  TMP_DIR="$(mktemp -d)"

  # Build dynamic arguments safely via Bash array (never string concatenation!)
  local -a curl_args=(
    --fail
    --silent
    --show-error
    --location
    --connect-timeout 5
    --max-time 20
  )

  log_info "Prepared temporary workspace at ${TMP_DIR}"
  atomic_write "${output_file}" '{"status":"ok"}'
  log_info "Atomically updated ${output_file} (curl args ready: ${#curl_args[@]})"
}

main "$@"
```

### 4.2 Safe File Iteration, Option Terminators & Subshell Gotchas

```bash
# BAD: Breaks on filenames containing spaces, newlines, or leading dashes
for f in $(find src -name "*.log"); do
  rm $f
done

# GOOD: Null-delimited safe iteration with `--` option terminator
while IFS= read -r -d '' file; do
  rm -f -- "${file}"
done < <(find src -type f -name '*.log' -print0)

# BAD: `local x=$(failing_cmd)` masks the non-zero exit code under `set -e`!
# GOOD: Declare `local` separately from command substitution
local version
version="$(git describe --tags --always)"
```

### 4.3 Handling Intentional Non-Zero Exit Codes Under `set -e`

```bash
# BAD: `grep` returning 1 (no matches) aborts the entire script under `set -e`
matches="$(grep -c 'ERROR' app.log)"

# GOOD: Explicit conditional or guarded default
matches=0
if matches="$(grep -c 'ERROR' app.log)"; then
  :
else
  rc=$?
  if [[ "${rc}" -ne 1 ]]; then
    log_error "grep failed unexpectedly with exit code ${rc}"
    exit "${rc}"
  fi
  matches=0
fi
```

### 4.4 Container Entrypoint Pattern (`exec "$@"` for Signal Forwarding)

```sh
#!/bin/sh
set -eu

# Run idempotent startup checks without spawning zombie subshells
if [ -z "${APP_ENV:-}" ]; then
  printf 'ERROR: APP_ENV must be set\n' >&2
  exit 1
fi

# `exec` replaces PID 1 so SIGTERM reaches the application directly for graceful shutdown
exec "$@"
```

---

## 5. Security & Performance Considerations

- **Never Leak Secrets to `ps` or `set -x`**: Never pass passwords/tokens as CLI flags (`curl -u user:$PASS` is visible in `ps aux` and shell traces). Pass secrets via stdin, `--config -` (or `--netrc-file` with `chmod 0600`), or environment variables read inside the tool. Never enable `set -x` in CI steps holding secrets.
- **Prevent Argument Injection with `--`**: Any filename or user-supplied argument starting with `-` (e.g., `-rf`) can be interpreted as a flag by `rm`, `mv`, `cp`, `grep`, or `git`. Always insert `--` before positional operands (`grep -F -- "${pattern}" "${file}"`).
- **GitHub Actions Script Injection Defense**: Never interpolate `${{ github.event.pull_request.title }}` directly into a `run:` shell block—pass it through an `env:` variable and quote `"${PR_TITLE}"`.
- **Avoid Useless Subshells in Hot Loops**: Use Bash parameter expansion (`${path##*/}`, `${file%.tar.gz}`) instead of spawning `basename`/`sed`/`awk` inside tight loops.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| `cd "$DIR"; rm -rf *` | Deletes current directory if `cd` fails | `cd -- "${DIR}" || exit 1` + `set -e` |
| `local x=$(cmd)` | Swallows `cmd` non-zero exit code! | `local x; x="$(cmd)"` |
| `for f in $(ls *.txt)` | Word splitting & glob expansion bugs | `for f in ./*.txt` or `find -print0` + `read -d ''` |
| `echo "$var"` on arbitrary text | Interprets `-n`/`-e` or backslashes | `printf '%s\n' "${var}"` |
| `cat file \| grep foo` | Useless process + hides upstream errors without `pipefail` | `grep -- 'foo' file` |
| `rm -rf "${DIR}/"` with empty `DIR` | Evaluates to `rm -rf /`! | Guard `[[ -n "${DIR}" ]]` or `${DIR:?must be set}` |
| Missing `exec "$@"` in Docker entrypoint | Container ignores `SIGTERM`, gets `SIGKILL`ed after 10s | End entrypoint with `exec "$@"` |

---

## 7. Verification Checklist

- [ ] Every Bash script opens with `#!/usr/bin/env bash` and `set -Eeuo pipefail` (POSIX scripts with `#!/bin/sh` and `set -eu`).
- [ ] `bash -n <script>` passes syntax validation for all scripts.
- [ ] `shellcheck -S warning <script>` passes with 0 warnings and 0 errors.
- [ ] `shfmt -i 2 -ci -d <script>` passes formatting checks.
- [ ] Every temporary file/directory is created via `mktemp` and cleaned up in a `trap ... EXIT` handler.
- [ ] Zero `eval` invocations on external data, zero unquoted variable expansions, and `--` guards before dynamic operands.
- [ ] Critical scripts have automated `bats-core` unit tests covering both success and error exit codes.

<!-- devskill:eof path=languages/shell-bash.md read-check=9122c8 -->
