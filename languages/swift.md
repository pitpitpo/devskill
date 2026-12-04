# 🦅 Swift Production Standard (`swift.md`)

> **Capability Focus**: Modern Strict-Concurrency Swift (Compile-Time Data-Race Safety, Actors, `Sendable`, Typed Throws, `~Copyable` Noncopyable Types, Swift Testing)  
> **Version Policy**: Evergreen guide — resolve Swift tools-version and deployment targets from `Package.swift` / Xcode project or verify the current official stable toolchain (`R-281`, `R-282`).  
> **Tooling Stack**: SwiftPM (`swift build`, `swift test`), `SwiftLint`, `swift-format`, Thread Sanitizer (TSan), Instruments  
> **Classification**: iOS / macOS / visionOS Apps, Cross-Platform Systems & Server-Side Swift (Vapor / Hummingbird)  
> **Applicability**: Apple Platform Engineers, Systems Developers, Server-Side Swift Engineers  
> **Prerequisites**: ARC (Automatic Reference Counting), Value vs. Reference Semantics, Cooperative Thread Pool, Actor Isolation  

---

## 1. Title, Metadata & Scope

Swift 6.0+ enforces **compile-time data-race safety** by default, elevating concurrency correctness from runtime luck to static type verification. Combined with value semantics, zero-cost generics, typed `throws(E)`, and noncopyable (`~Copyable`) ownership types, Swift delivers predictable memory behavior without a tracing garbage collector. Production failures in Swift codebases typically stem from:
1. **ARC Strong Reference Cycles**: Capturing `self` strongly inside escaping closures, delegates, or long-lived `Task` streams leaks view models, network clients, and memory until OS Jetsam terminates the process.
2. **Force Unwrapping (`!`) & Force Casts (`as!`)**: Treating external JSON, URLs, or dictionary lookups as guaranteed causes immediate `SIGTRAP` crashes in production.
3. **Actor Reentrancy Bugs**: Assuming state checked *before* an `await` inside an `actor` remains unchanged *after* the `await` causes duplicate charges, race conditions, and stale cache overwrites.
4. **Blocking the Swift Cooperative Thread Pool**: Calling `DispatchSemaphore.wait()`, `Thread.sleep()`, or synchronous locks across `await` boundaries deadlocks Swift's limited cooperative executor.
5. **Unstructured `Task.detached` Leaks**: Spawning untracked tasks without cancellation handles leaks network requests and writes stale UI state after view dismissal.

This standard defines end-to-end Swift 6+ production engineering. Pair with [`../frameworks/mobile/ios-swiftui.md`](../frameworks/mobile/ios-swiftui.md) for SwiftUI, SwiftData, and iOS app architecture.

---

## 2. Core Philosophy & Golden Rules

> **"Value Types by Default, Compile-Time Data-Race Safety Under Swift 6, Guard Against Actor Reentrancy, and Never Force-Unwrap Untrusted Data."**

1. **Swift 6 Language Mode Everywhere**: Enable `.swiftLanguageMode(.v6)` (or `SWIFT_STRICT_CONCURRENCY = complete`). Never silence concurrency errors with `@unchecked Sendable` unless protected by a verified internal lock (`Mutex<T>` from `Synchronization`).
2. **Value Semantics First**: Prefer `struct` and `enum` over `class`. Use `actor` exclusively for isolated mutable shared state and `@MainActor` exclusively for UI-bound state.
3. **Zero Force-Unwraps (`!`) in Production**: Ban `!`, `try!`, and `as!` in non-test production code. Use `guard let`, `if let`, typed `throws(DomainError)`, or `Result<Success, Failure>`.
4. **Prevent Actor Reentrancy**: Re-validate actor invariants after every `await` suspension point, or deduplicate in-flight `Task` handles inside the actor's dictionary.
5. **Structured Concurrency & Cancellation**: Prefer `async let` and `withThrowingTaskGroup` over unstructured `Task { }`. Always check `Task.isCancelled` / `try Task.checkCancellation()` inside CPU loops.

---

## 3. Architecture & Swift 6 Concurrency + ARC Model

```
           Swift 6 Isolation & Memory Architecture
┌──────────────────────────────────────────────────────────┐
│  @MainActor (UI Thread)                                  │
│   └─ @Observable ViewModels, SwiftUI Views               │
└──────────────────────────┬───────────────────────────────┘
                           │ Sendable value types only
                           ▼
┌──────────────────────────────────────────────────────────┐
│  Swift Cooperative Thread Pool (CPU Core Count Threads)  │
│   ├─ Custom `actor` (Serial isolated mutable state)      │
│   ├─ `withThrowingTaskGroup` (Structured child tasks)    │
│   └─ Non-isolated async functions (Network / Decoding)   │
│                                                          │
│  RULE: Never block cooperative threads with semaphores!  │
└──────────────────────────┬───────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────┐
│  Memory Management: Deterministic ARC (No GC Pauses)     │
│   ├─ `struct` / `enum` / `~Copyable`: Stack / CoW        │
│   └─ `class` / `actor`: Reference counted (`weak self`)  │
└──────────────────────────────────────────────────────────┘
```

---

## 4. Concrete Production Code & Patterns

### 4.1 Typed Throws, `Sendable` Value Domain & Safe Decoding

```swift
import Foundation

public enum PaymentError: Error, Sendable, Equatable {
    case invalidAmount(minorUnits: Int64)
    case unsupportedCurrency(String)
    case networkFailure(statusCode: Int)
    case cancelled
}

public struct Money: Sendable, Equatable, Codable {
    public let minorUnits: Int64
    public let currency: String

    public init(minorUnits: Int64, currency: String) throws(PaymentError) {
        guard minorUnits > 0 else {
            throw .invalidAmount(minorUnits: minorUnits)
        }
        let normalized = currency.uppercased()
        guard normalized.count == 3 else {
            throw .unsupportedCurrency(currency)
        }
        self.minorUnits = minorUnits
        self.currency = normalized
    }
}
```

### 4.2 Reentrancy-Safe `actor` with In-Flight Request Coalescing

```swift
// BAD: Actor reentrancy allows duplicate network fetches for the same key
actor BrokenCache {
    private var entries: [String: Data] = [:]
    func fetch(_ key: String, loader: @Sendable () async throws -> Data) async throws -> Data {
        if let cached = entries[key] { return cached }
        let data = try await loader() // Another caller enters here while suspended!
        entries[key] = data
        return data
    }
}

// GOOD: Coalesce in-flight Tasks so concurrent callers share a single upstream request
public actor CoalescingCache<Key: Hashable & Sendable, Value: Sendable> {
    private enum Entry {
        case inProgress(Task<Value, Error>)
        case ready(Value)
    }

    private var storage: [Key: Entry] = [:]

    public func value(
        for key: Key,
        loader: @escaping @Sendable () async throws -> Value
    ) async throws -> Value {
        if let existing = storage[key] {
            switch existing {
            case .ready(let value):
                return value
            case .inProgress(let task):
                return try await task.value
            }
        }

        let task = Task<Value, Error> {
            try await loader()
        }
        storage[key] = .inProgress(task)

        do {
            let resolved = try await task.value
            storage[key] = .ready(resolved)
            return resolved
        } catch {
            // Clear failed/cancelled entry so subsequent calls can retry
            storage[key] = nil
            throw error
        }
    }
}
```

### 4.3 Structured Fan-Out with `withThrowingTaskGroup` & Bounded Concurrency

```swift
public func fetchProfiles(
    ids: [UUID],
    maxConcurrency: Int = 6,
    fetcher: @escaping @Sendable (UUID) async throws -> UserProfile
) async throws -> [UUID: UserProfile] {
    try await withThrowingTaskGroup(of: (UUID, UserProfile).self) { group in
        var iterator = ids.makeIterator()
        var results: [UUID: UserProfile] = Dictionary(minimumCapacity: ids.count)

        // Seed initial bounded window
        for _ in 0..<min(maxConcurrency, ids.count) {
            if let id = iterator.next() {
                group.addTask {
                    try Task.checkCancellation()
                    return (id, try await fetcher(id))
                }
            }
        }

        // As each finishes, enqueue next item (backpressure)
        for try await (id, profile) in group {
            results[id] = profile
            if let nextId = iterator.next() {
                group.addTask {
                    try Task.checkCancellation()
                    return (nextId, try await fetcher(nextId))
                }
            }
        }

        return results
    }
}
```

### 4.4 Noncopyable (`~Copyable`) Ownership & Modern Swift Testing

```swift
// Guarantees a file/lock token is consumed or closed exactly once at compile time
public struct ScopedLease: ~Copyable {
    private let releaseHandler: @Sendable () -> Void

    public init(onRelease: @escaping @Sendable () -> Void) {
        self.releaseHandler = onRelease
    }

    public consuming func release() {
        releaseHandler()
        discard self
    }

    deinit {
        releaseHandler()
    }
}
```

```swift
import Testing

@Suite("Money Validation & Cache Coalescing")
struct PaymentCoreTests {
    @Test("Rejects non-positive minor units with typed error")
    func rejectsZeroAmount() {
        #expect(throws: PaymentError.invalidAmount(minorUnits: 0)) {
            _ = try Money(minorUnits: 0, currency: "USD")
        }
    }

    @Test("Coalesces concurrent cache misses into a single loader invocation")
    func coalescesConcurrentLoads() async throws {
        let counter = InvocationCounter()
        let cache = CoalescingCache<String, String>()

        async let first = cache.value(for: "k1") {
            await counter.increment()
            try await Task.sleep(for: .milliseconds(25))
            return "payload"
        }
        async let second = cache.value(for: "k1") {
            await counter.increment()
            return "payload"
        }

        let (a, b) = try await (first, second)
        #expect(a == "payload")
        #expect(b == "payload")
        #expect(await counter.value == 1)
    }
}

private actor InvocationCounter {
    private(set) var value = 0
    func increment() { value += 1 }
}
```

---

## 5. Security & Performance Considerations

- **Keychain & Sensitive Storage**: Never store auth tokens, encryption keys, or PII in `UserDefaults` or unencrypted SQLite files. Use Security framework Keychain with `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly` (or `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` for foreground-only secrets) and `CryptoKit` (`AES.GCM`, `ChaChaPoly`, `HMAC<SHA256>`).
- **Synchronization Without Blocking**: For short, non-async critical sections inside `Sendable` classes, use `Synchronization.Mutex<State>` (Swift 6 / macOS 15+ / iOS 18+) instead of `NSLock` or `DispatchQueue.sync`. Never hold a mutex across an `await`.
- **Copy-on-Write (CoW) & Collection Capacity**: Pre-allocate arrays/dictionaries with `reserveCapacity(_:)` when size is known. Mark classes `final` to enable static dispatch and whole-module optimization (WMO).
- **Safe Weak Captures**: Use `[weak self]` in escaping closures, Combine sinks, and long-running `AsyncStream` tasks to prevent retain cycles.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| `value!`, `try!`, `as!` | Immediate `SIGTRAP` production crash | `guard let`, `throws`, or `Result` |
| `DispatchSemaphore.wait()` in `async` | Deadlocks Swift cooperative thread pool | `async`/`await`, `CheckedContinuation`, or `AsyncStream` |
| `@unchecked Sendable` on mutable class | Silent data races bypassed compiler | Convert to `actor` or protect state with `Mutex<T>` |
| Mutating actor state across `await` blindly | Actor reentrancy corrupts invariants | Re-check state after `await` or coalesce `Task` |
| Storing tokens in `UserDefaults` | Plaintext plist extraction on device | Keychain (`SecItemAdd`) + Data Protection |
| `Task.detached { ... }` everywhere | Drops actor context, priority, and cancellation | Structured `async let` / `TaskGroup` or tracked `Task` |

---

## 7. Verification Checklist

- [ ] Project compiles cleanly under Swift 6 language mode (`.swiftLanguageMode(.v6)`) with zero concurrency warnings.
- [ ] Zero `!`, `try!`, or `as!` force operations in production targets.
- [ ] Every `actor` method with an internal `await` is audited for reentrancy safety.
- [ ] Escaping closures and observers verified for zero ARC retain cycles (Instruments Leaks / Allocations).
- [ ] `swift test --sanitize=thread` passes with zero data races and zero flaky timing waits.
- [ ] `SwiftLint` and `swift-format` pass in CI with strict rules enabled.
- [ ] All secrets use Keychain / `CryptoKit` with zero plaintext credential persistence.

<!-- devskill:eof path=languages/swift.md read-check=cc8aa7 -->
