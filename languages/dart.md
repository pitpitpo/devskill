# 🎯 Dart Production Standard (`dart.md`)

> **Capability Focus**: Modern Sound-Null-Safe Dart (Sealed Classes, Exhaustive Pattern Matching, Records, Class Modifiers, Extension Types, `Isolate.run`)  
> **Version Policy**: Evergreen guide — resolve SDK constraints from `pubspec.yaml` or verify the current official stable Dart SDK release (`R-281`, `R-282`).  
> **Tooling Stack**: `dart analyze --fatal-infos`, `dart format`, `dart test`, strict lints, DevTools  
> **Classification**: Cross-Platform Apps (Flutter), CLI Tools, & Server-Side Dart (Dart Frog / Shelf)  
> **Applicability**: Flutter Engineers, Cross-Platform Architects, Dart Tooling Developers  
> **Prerequisites**: Dart Event Loop (Microtask vs. Event Queue), Isolate Memory Isolation, Sound Type System  

---

## 1. Title, Metadata & Scope

Dart 3.x is a sound, null-safe, AOT-compiled language featuring algebraic data types (`sealed class`), structural `Record` tuples, exhaustive pattern matching, zero-cost `extension type` wrappers, and share-nothing `Isolate` concurrency. Production Dart applications frequently break down due to five predictable mistakes:
1. **Dynamic & Untyped JSON Propagation**: Letting `dynamic` or `Map<String, dynamic>` leak beyond serialization boundaries disables static analysis and causes runtime `TypeError` crashes.
2. **Main Isolate Starvation**: Parsing multi-megabyte JSON, running crypto hashes, or decoding images on the main UI isolate drops frames below 60/120 FPS (jank).
3. **Unawaited Futures & Unhandled Async Errors**: Calling async methods without `await` or explicit `unawaited()` causes race conditions and uncaught zone exceptions.
4. **StreamSubscription & Timer Leaks**: Failing to cancel `StreamSubscription`, `StreamController`, or `Timer` handles leaks memory and fires callbacks on disposed objects.
5. **Null Assertion (`!`) Abuse**: Peppering `!` across nullable fields defeats Dart's sound null safety.

This standard defines strict, idiomatic Dart 3.7+ engineering. Pair with [`../frameworks/mobile/flutter.md`](../frameworks/mobile/flutter.md) for Flutter UI, Riverpod/Bloc, and Impeller rendering.

---

## 2. Core Philosophy & Golden Rules

> **"Zero `dynamic` Beyond Boundaries, Exhaustive Sealed States Over Null Flags, Offload CPU Work to Isolates, and Zero Analyzer Infos."**

1. **Strict Type Mode Mandatory**: Enable `strict-casts: true`, `strict-inference: true`, and `strict-raw-types: true` in `analysis_options.yaml`. Run `dart analyze --fatal-infos --fatal-warnings` in CI.
2. **Exhaustive Algebraic Types (`sealed class`)**: Model UI states, API outcomes, and domain events with `sealed class` + `switch` expressions so adding a variant causes a compile-time error at every unhandled call site.
3. **Zero-Cost Domain Wrappers (`extension type`)**: Use `extension type` for IDs, validated emails, and currency codes to prevent primitive obsession with zero runtime heap overhead.
4. **Keep the Main Isolate Under 8ms (120Hz) / 16ms (60Hz)**: Offload CPU-heavy work (`jsonDecode` on large payloads, compression, crypto) to `Isolate.run(...)`.
5. **Explicit Async & Resource Lifetimes**: Enable `unawaited_futures` and `cancel_subscriptions` lints; close every `StreamController` and cancel every `StreamSubscription`.

---

## 3. Architecture & Dart Isolate + Event Loop Model

```
           Dart Single-Threaded Isolate & Event Loop
┌──────────────────────────────────────────────────────────┐
│  Main Isolate (UI / Primary Execution — Own Heap)        │
│   ├─ Microtask Queue (scheduleMicrotask, Future.sync)    │
│   │   └─ Drained COMPLETELY before next Event Queue item │
│   └─ Event Queue (I/O, Timers, Gestures, Isolate msgs)   │
└──────────────────────────┬───────────────────────────────┘
                           │ Immutable message / TransferableTypedData
                           ▼
┌──────────────────────────────────────────────────────────┐
│  Worker Isolate (`Isolate.run` — Separate Memory Heap)   │
│   ├─ Zero shared mutable memory (no mutexes/data races)  │
│   └─ Runs JSON decode, crypto, image/PDF processing      │
└──────────────────────────────────────────────────────────┘
```

### Strict `analysis_options.yaml` Baseline

```yaml
include: package:lints/recommended.yaml

analyzer:
  language:
    strict-casts: true
    strict-inference: true
    strict-raw-types: true
  errors:
    missing_required_param: error
    missing_return: error
    unawaited_futures: error
    cancel_subscriptions: error
    close_sinks: error

linter:
  rules:
    - always_declare_return_types
    - avoid_dynamic_calls
    - cancel_subscriptions
    - close_sinks
    - directives_ordering
    - prefer_const_constructors
    - prefer_final_locals
    - unawaited_futures
    - use_super_parameters
```

---

## 4. Concrete Production Code & Patterns

### 4.1 Zero-Cost `extension type`, `sealed class` Result & Pattern Matching

```dart
// Zero runtime allocation wrapper preventing ID mixups at compile time
extension type const AccountId._(String value) {
  factory AccountId.parse(String raw) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty || trimmed.length > 64) {
      throw FormatException('Invalid AccountId: "$raw"');
    }
    return AccountId._(trimmed);
  }
}

sealed class Result<T, E> {
  const Result();
}

final class Ok<T, E> extends Result<T, E> {
  const Ok(this.value);
  final T value;
}

final class Err<T, E> extends Result<T, E> {
  const Err(this.error);
  final E error;
}

sealed class ApiFailure {
  const ApiFailure();
}

final class NetworkOffline extends ApiFailure {
  const NetworkOffline();
}

final class HttpFailure extends ApiFailure {
  const HttpFailure({required this.statusCode, required this.message});
  final int statusCode;
  final String message;
}

final class ParseFailure extends ApiFailure {
  const ParseFailure(this.reason);
  final String reason;
}

// Exhaustive switch expression: compiler enforces every variant is handled
String formatFailure(ApiFailure failure) => switch (failure) {
      NetworkOffline() => 'No internet connection. Changes will sync when online.',
      HttpFailure(statusCode: 401 || 403) => 'Session expired. Please sign in again.',
      HttpFailure(:final statusCode, :final message) => 'Request failed ($statusCode): $message',
      ParseFailure(:final reason) => 'Unexpected server payload: $reason',
    };
```

### 4.2 Boundary JSON Validation with Pattern Matching (No Blind Casts)

```dart
final class LedgerEntry {
  const LedgerEntry({
    required this.id,
    required this.accountId,
    required this.amountMinor,
    required this.currency,
  });

  final String id;
  final AccountId accountId;
  final int amountMinor;
  final String currency;

  // Dart 3 JSON destructuring pattern — sound, zero runtime dynamic leaks
  static Result<LedgerEntry, ParseFailure> fromJson(Object? raw) => switch (raw) {
        {
          'id': final String id,
          'accountId': final String accountRaw,
          'amountMinor': final int amountMinor,
          'currency': final String currency,
        }
            when id.isNotEmpty && currency.length == 3 =>
          Ok(
            LedgerEntry(
              id: id,
              accountId: AccountId.parse(accountRaw),
              amountMinor: amountMinor,
              currency: currency.toUpperCase(),
            ),
          ),
        _ => const Err(ParseFailure('Missing or malformed LedgerEntry fields')),
      };
}
```

### 4.3 CPU Offloading with `Isolate.run` & Parallel Records (`Future.wait` / `.wait`)

```dart
import 'dart:convert';
import 'dart:isolate';

// Offload heavy JSON decoding off the main UI isolate
Future<List<LedgerEntry>> parseLedgerPayload(String rawJson) async {
  return Isolate.run(() {
    final decoded = jsonDecode(rawJson);
    if (decoded is! List<Object?>) {
      throw const FormatException('Expected top-level JSON array');
    }

    final entries = <LedgerEntry>[];
    for (final item in decoded) {
      switch (LedgerEntry.fromJson(item)) {
        case Ok(:final value):
          entries.add(value);
        case Err(:final error):
          throw FormatException(error.reason);
      }
    }
    return entries;
  });
}

// Dart 3 typed parallel await using Records — preserves exact types!
Future<(int balanceMinor, List<LedgerEntry> recent)> loadDashboardData(
  Future<int> Function() fetchBalance,
  Future<List<LedgerEntry>> Function() fetchEntries,
) async {
  return (fetchBalance(), fetchEntries()).wait;
}
```

---

## 5. Security & Performance Considerations

- **Cryptographically Secure Randomness**: Always use `Random.secure()` from `dart:math` for tokens, salts, or PKCE verifiers—never `Random()`.
- **Avoid Microtask Starvation**: Never chain recursive `scheduleMicrotask` calls; microtasks starve UI rendering and I/O event processing.
- **Class Modifiers for API Integrity**: Use `final class` for domain entities not meant for subclassing, `interface class` for pure contracts, and `sealed class` for closed union hierarchies.
- **Tree-Shaking & AOT Size**: Avoid `dart:mirrors` (unsupported in Flutter AOT); use compile-time code generation (`json_serializable`, `freezed`, `build_runner`) or Dart 3 pattern-matching parsers.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| `dynamic` / `json['x'] as String` | Unchecked runtime `TypeError` crashes | Dart 3 pattern matching (`switch (raw)`) + strict casts |
| Large `jsonDecode` on main isolate | Dropped UI frames / jank | `await Isolate.run(() => ...)` |
| `Future.wait([a, b])` losing types | Returns `List<Object?>` requiring casts | `(a, b).wait` Record extension |
| Unawaited fire-and-forget futures | Silent race conditions & unhandled errors | `await` or explicit `unawaited(...)` with error handler |
| Leaked `StreamSubscription` / `Timer` | Memory leak + callbacks after dispose | Store handles and cancel in `dispose()` / `close()` |
| Recursive `scheduleMicrotask` | Freezes event loop & UI gestures | `Future.delayed(Duration.zero)` or `Isolate.run` |

---

## 7. Verification Checklist

- [ ] `analysis_options.yaml` enables `strict-casts`, `strict-inference`, `strict-raw-types`, `unawaited_futures`, and `cancel_subscriptions`.
- [ ] `dart analyze --fatal-infos --fatal-warnings` exits with code 0.
- [ ] `dart format --output=none --set-exit-if-changed .` exits with code 0.
- [ ] Zero `dynamic` types leak past deserialization boundaries; all state machines use `sealed class` + exhaustive `switch`.
- [ ] CPU-intensive work (> 4ms) executes inside `Isolate.run`.
- [ ] `dart test --concurrency=4` passes with zero flaky wall-clock sleeps.

<!-- devskill:eof path=languages/dart.md read-check=cce7fc -->
