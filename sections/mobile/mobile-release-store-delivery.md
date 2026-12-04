# 🚀 Mobile Release & Store Delivery (`mobile-release-store-delivery.md`)

> **Capability Focus**: Signing, build variants, CI/CD, phased rollout, OTA limits, minimum-version gates, old-client compatibility, crash monitoring, deep links, push, permissions and privacy declarations
> **Version Policy**: Evergreen — store policies and SDK requirements change; read the current store documentation before submission (`R-281`, `R-282`)
> **Classification**: Cross-Cutting Mobile Delivery
> **Applicability**: Mobile and release engineers; backend engineers serving mobile clients
> **Governing Rules**: **R-064**, **R-023**, **R-144**, **R-258**
> **Prerequisites**: [`../../workflows/release-versioning.md`](../../workflows/release-versioning.md), [`../../workflows/feature-flags.md`](../../workflows/feature-flags.md)

---

## 1. Title, Metadata & Scope

A web deploy can be undone in minutes. A mobile binary passes review, reaches users over days, and stays installed for years. Release engineering here means limiting exposure and keeping remote control over behavior.

---

## 2. Core Philosophy & Golden Rules

> **You cannot roll back an installed app. Ship features dark and control them from the server.**

1. **Gate risky features with a remote flag** whose default is safe when the network is down.
2. **The API supports every version above the published minimum.**
3. **Build once**: promote the tested artifact through tracks.
4. **Signing keys stay in a managed store**, with documented recovery.
5. **Roll out in phases with numeric halt criteria.**
6. **Build the forced-upgrade screen into version 1**; it cannot be added to clients already shipped.

---

## 3. Architecture & Decision Tables

```text
merge ─► CI build + sign ─► internal track ─► beta ─► phased production
                                                        │ halt if crash-free drops
server: flags · minimum version · compatible API ───────┘
```

### 3.1 Which lever fixes a production problem

| Lever | Speed | Works for |
|---|---|---|
| Server fix | Minutes | Backend faults, bad data |
| Remote flag off | Minutes to next fetch | Flagged features |
| OTA update | Hours | JavaScript or assets, where policy allows |
| Halt phased rollout | Minutes, new installs only | Any regression caught early |
| Expedited review + new binary | Hours to days | Native faults |
| Minimum-version gate | After a fix is live | Security, data loss |

### 3.2 OTA updates

| Allowed in general | Not suitable |
|---|---|
| Bug fixes and content in interpreted code | New native modules or permissions |
| Same purpose as the reviewed app | Changes that alter the app's primary purpose or evade review |

Both stores restrict downloaded code; read the current policy text. Tie each OTA bundle to a native runtime version so that incompatible bundles are never served, sign bundles, and keep automatic rollback on launch failure.

### 3.3 Version numbers

| Field | Rule |
|---|---|
| Marketing version | Human-facing; semantic |
| Build number / `versionCode` | Monotonic, from CI, never reused |
| Runtime version (OTA) | Changes with every native change |

---

## 4. Concrete Production Code & Patterns

### 4.1 Minimum-version endpoint

```json
{
  "ios": { "minimum": "4.2.0", "recommended": "5.0.0" },
  "android": { "minimum": "4.2.0", "recommended": "5.0.0" },
  "message_key": "upgrade.security_fix"
}
```

```typescript
export type Gate = 'ok' | 'recommend' | 'block';

function parse(version: string): number[] {
  const parts = version.split('.').map(Number);
  if (parts.length !== 3 || parts.some((n) => !Number.isInteger(n) || n < 0)) {
    throw new Error(`invalid version: ${version}`);
  }
  return parts;
}

export function compareVersions(a: string, b: string): number {
  const left = parse(a);
  const right = parse(b);
  for (let i = 0; i < 3; i += 1) {
    const difference = (left[i] ?? 0) - (right[i] ?? 0);
    if (difference !== 0) return difference;
  }
  return 0;
}

export function upgradeGate(current: string, minimum: string, recommended: string): Gate {
  if (compareVersions(current, minimum) < 0) return 'block';
  return compareVersions(current, recommended) < 0 ? 'recommend' : 'ok';
}
```

Compare numerically: as strings, `"4.10.0" < "4.9.0"`. If the endpoint fails, allow the app to open using the last cached answer. Raise the minimum only after the fixed version is fully available in every storefront, and leave a route to unsynced data.

### 4.2 API compatibility

| Change | Safe for old clients? |
|---|---|
| Add optional response field | Yes, if clients ignore unknown fields |
| Add enum value | Only if clients have an unknown case |
| Add required request field | No |
| Remove or rename field | No, until traffic from older versions ends |
| Change meaning of a field | No; add a new field |

Send app version and platform on each request, chart traffic by version, and replay recorded requests from supported old versions as contract tests.

### 4.3 CI release lane

```ruby
# fastlane/Fastfile
default_platform(:ios)

platform :ios do
  desc "Build once and upload to TestFlight"
  lane :beta do
    setup_ci
    match(type: "appstore", readonly: true)
    increment_build_number(build_number: ENV.fetch("BUILD_NUMBER"))
    build_app(scheme: "App", export_method: "app-store")
    upload_to_testflight(skip_waiting_for_build_processing: true)
    upload_symbols_to_crashlytics if ENV["UPLOAD_SYMBOLS"] == "1"
  end
end

platform :android do
  desc "Build a bundle and start a staged rollout"
  lane :production do
    gradle(task: "bundle", build_type: "Release")
    upload_to_play_store(track: "production", rollout: "0.01", release_status: "inProgress")
  end
end
```

Run release lanes only from protected branches or tags, with credentials unavailable to pull requests from forks. Upload symbols for every build; unsymbolicated crashes cannot be triaged.

### 4.4 Rollout stages

| Stage | Hold at least | Continue when |
|---|---|---|
| Internal | One day | Smoke suite passes |
| Beta | A few days | No new top crash |
| 1% → 5% → 20% | A day each, covering a weekday peak | Crash-free and ANR within the baseline band; business metrics steady |
| 100% | — | Nothing new in support tickets |

Set the band from your own history. At 1%, check that enough sessions exist to detect the regression you care about. Apple's phased release follows a fixed schedule that can be paused; Google Play lets you choose percentages. Users can still update manually.

### 4.5 Deep links and push

- Use verified Universal Links and App Links. Any app can claim a custom scheme, so never carry tokens in one.
- Treat link parameters as untrusted: validate, require auth, and confirm before acting.
- Push payloads may be dropped, delayed, duplicated and shown on a lock screen. Send an identifier and fetch content; never send secrets.
- Delete tokens the provider reports as invalid, and unlink tokens on logout.

### 4.6 Permissions and privacy declarations

Ask in context, explain first, and keep the app usable after refusal. Inventory what each SDK collects; store privacy answers and iOS privacy manifests must match actual behavior. Account creation usually obliges in-app account deletion: check current store rules.

---

## 5. Security & Performance Considerations

- Anything in the binary can be extracted. Keep privileged keys on the server and restrict client keys by bundle ID and signature.
- Enroll in store-managed signing where available. Back up upload keys; losing a self-managed Android signing key prevents updates.
- Certificate pinning needs a backup pin and a remote disable, or a certificate rotation bricks the app.
- Root or jailbreak detection and attestation are signals for the server, not access control.
- Track startup time, app size, ANR or hang rate, and memory per release; block on regressions beyond the band.
- Scrub personal data and tokens from crash reports and breadcrumbs (`R-144`).

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-pattern | Failure | Correct approach |
|---|---|---|
| Straight to 100% | Everyone gets the crash | Phased rollout |
| No forced-upgrade path | Vulnerable clients forever | Gate in version 1 |
| Strict decoding of enums | New server value crashes old apps | Unknown case |
| Flag defaults to on when offline | Cannot disable | Safe default |
| Rebuilding between beta and production | Untested binary ships | Promote the artifact |
| OTA without runtime version | Crash on launch | Runtime matching |
| Review account missing | Rejection | Supply credentials and steps |
| Release on Friday evening | Nobody watches | Release when staffed |

---

## 7. Verification Checklist

- [ ] CI signs from a protected ref; keys are stored and recoverable.
- [ ] Build numbers are unique and monotonic.
- [ ] The minimum-version gate works online, offline and with a malformed response.
- [ ] Contract tests replay the oldest supported client.
- [ ] Rollout has written halt criteria, an owner and a dashboard by version.
- [ ] Symbols are uploaded; a test crash is symbolicated.
- [ ] Remote flags have safe defaults and were exercised off in the release build.
- [ ] OTA bundles are signed, runtime-matched and roll back on failure.
- [ ] Privacy declarations match the SDK inventory.
- [ ] Links are verified and their parameters validated.

<!-- devskill:eof path=sections/mobile/mobile-release-store-delivery.md read-check=12fad6 -->
