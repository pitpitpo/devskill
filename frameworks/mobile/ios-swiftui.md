# 🍎 Native iOS App Engineering: Swift 6 & SwiftUI (`frameworks/mobile/ios-swiftui.md`)

> **Standard Identifier**: `FW-MOBILE-IOS-SWIFTUI-001`  
> **Framework**: Swift 6 (Strict Concurrency), SwiftUI (iOS 17/18+), `@Observable` Observation, Swift Testing  
> **Status**: Active / Production Standard  
> **Governing Rules**: **R-001**, **R-033**, **R-046**, **R-064**, **R-258**, **R-281**, **R-282**  
> **Last Updated**: 2026-12-01

OS and toolchain versions named here are capability references. Read the project's deployment target, `Package.swift` tools version, and Xcode version first, and verify current stable releases before choosing APIs (R-281, R-282). APIs marked with an OS version need an `if #available` fallback when the deployment target is lower.

---

## 1. Core Philosophy & Golden Rule

> **Golden Rule**: *Embrace Swift 6 strict concurrency (`Sendable`, `@MainActor`, structured `async/await`), drive SwiftUI state with the `@Observable` macro instead of legacy `ObservableObject`/`@Published`, isolate domain logic behind protocol boundaries, and store all secrets exclusively in the iOS Keychain.*

Three properties of the platform shape the architecture:
- **A SwiftUI `View` is a cheap value describing UI, recreated constantly.** Its `init` and `body` run many times; anything expensive or stateful must live in state the framework owns (`@State`, the environment), not in the struct.
- **The system suspends and terminates apps freely.** Work that must finish needs a background task assertion or a system-scheduled task; in-memory state needs restoration.
- **The compiler can prove data-race safety** in Swift 6 language mode. Design isolation domains (main actor, service actors, `Sendable` values) deliberately rather than silencing diagnostics.

### Architecture at a glance

```
┌──────────────────────────── @MainActor ────────────────────────────┐
│  App (composition root) ── builds ──► AppDependencies               │
│     │ .environment(...)                                             │
│     ▼                                                               │
│  View (struct) ──reads──► @Observable Store ◄── Router (path)       │
│     │  .task { await store.load() }      │                          │
└─────┼────────────────────────────────────┼──────────────────────────┘
      │ user intent                        │ await (Sendable values only)
      ▼                                    ▼
┌──────────────────────── off the main actor ────────────────────────┐
│  Repository (protocol, Sendable)                                    │
│     ├─► actor APIClient ──► URLSession ──► actor TokenStore/Keychain│
│     └─► @ModelActor persistence (SwiftData) / GRDB                  │
└─────────────────────────────────────────────────────────────────────┘
```

Only `Sendable` values (structs, enums, identifiers) cross the boundary. Model objects from a persistence framework stay inside their own isolation domain.

---

## 2. Production `@Observable` + `@MainActor` SwiftUI Pattern

```swift
import Foundation
import Observation
import SwiftUI

struct OrderItem: Identifiable, Hashable, Sendable {
    let id: String
    let reference: String
    let totalCents: Int
}

protocol OrderRepository: Sendable {
    func fetchOrders() async throws -> [OrderItem]
}

@MainActor
@Observable
final class OrdersStore {
    enum LoadState: Equatable {
        case idle, loading
        case loaded([OrderItem])
        case failed(String)
    }

    private(set) var state: LoadState = .idle
    private let repository: any OrderRepository

    init(repository: any OrderRepository) {
        self.repository = repository
    }

    func load() async {
        if case .loaded = state {} else { state = .loading } // keep content visible during refresh
        do {
            let items = try await repository.fetchOrders()
            state = .loaded(items)
        } catch is CancellationError {
            return
        } catch {
            state = .failed(error.localizedDescription)
        }
    }
}

struct OrdersView: View {
    @State private var store: OrdersStore

    init(repository: any OrderRepository) {
        _store = State(initialValue: OrdersStore(repository: repository))
    }

    var body: some View {
        NavigationStack {
            Group {
                switch store.state {
                case .idle, .loading:
                    ProgressView("Loading orders...")
                case .failed(let message):
                    ContentUnavailableView {
                        Label("Unable to Load Orders", systemImage: "exclamationmark.triangle")
                    } description: {
                        Text(message)
                    } actions: {
                        Button("Retry") { Task { await store.load() } }
                    }
                case .loaded(let orders):
                    List(orders) { order in
                        NavigationLink(value: order) {
                            HStack {
                                Text(order.reference).font(.headline)
                                Spacer()
                                Text(Decimal(order.totalCents) / 100, format: .currency(code: "USD"))
                                    .monospacedDigit()
                            }
                        }
                    }
                    .refreshable { await store.load() }
                }
            }
            .navigationTitle("Orders")
            .navigationDestination(for: OrderItem.self) { order in
                OrderDetailView(order: order)
            }
            // `.task` automatically cancels in-flight async work when view disappears
            .task { await store.load() }
        }
    }
}
```

### 2.1 Observation state model: which wrapper, when

| You have | Use | Notes |
|---|---|---|
| A value the view owns (toggle, text, selection) | `@State private var` | Value types; reset when the view's identity changes |
| An `@Observable` object the view creates and owns | `@State private var store` | Lifetime tied to the view's identity |
| An `@Observable` object passed in, read only | plain `let store: Store` | No wrapper needed — reading a property in `body` registers the dependency |
| An `@Observable` object passed in, and you need `$store.field` bindings | `@Bindable var store` | Or `@Bindable var store = store` locally inside `body` |
| A shared object for a whole subtree | `.environment(store)` + `@Environment(Store.self)` | Crashes at runtime if not injected; inject at the root and in previews |
| A property that must not trigger view updates (caches, tasks) | `@ObservationIgnored` | Also required for property wrappers inside `@Observable` classes |
| Deployment target below iOS 17 | `ObservableObject` + `@StateObject` / `@ObservedObject` | Invalidates on every `@Published` change regardless of which property the view reads |

How Observation differs from `ObservableObject`, and the consequences:
- **Tracking is per property, per view.** A view is invalidated only when a property it actually read during its last `body` evaluation changes. Splitting a large store into several is no longer needed just to limit re-rendering; a view reading `store.title` ignores `store.items` changes.
- **A property read outside `body` is not tracked** (in a `Task`, a closure executed later, `onAppear`). To react to changes there, use `.onChange(of:)`, `.task(id:)`, or `withObservationTracking`.
- **`@State` with a reference type evaluates its initial value expression every time the view's `init` runs**, then discards the extra instance; only the first is kept. Unlike `@StateObject`, there is no autoclosure. Keep `@Observable` initializers trivial (no network, no subscriptions, no heavy allocation) and start work from `.task`.
- **Mutations must happen on the isolation the object declares.** Marking stores `@MainActor` makes "UI state changes on the main thread" a compile-time fact.

### 2.2 Task lifetime in views

```swift
struct OrderSearchView: View {
    @State private var query = ""
    @State private var results: [OrderItem] = []
    let search: @Sendable (String) async throws -> [OrderItem]

    var body: some View {
        List(results) { Text($0.reference) }
            .searchable(text: $query)
            // Restarts whenever `query` changes; the previous run is cancelled first.
            .task(id: query) {
                guard !query.isEmpty else { results = []; return }
                do {
                    try await Task.sleep(for: .milliseconds(300)) // debounce: cancelled by the next keystroke
                    results = try await search(query)
                } catch is CancellationError {
                    return
                } catch {
                    results = []
                }
            }
    }
}
```

`.task` and `.task(id:)` give structured lifetime for free. An unstructured `Task { }` in a button action is not cancelled when the view disappears; that is right for "submit this order" and wrong for "load this screen". Store the `Task` handle and cancel it when you need control. The 300 ms debounce is a conventional starting value.

---

## 3. Navigation with Typed Paths

```swift
// Navigation/Router.swift
import Observation
import SwiftUI

enum Route: Hashable, Codable, Sendable {
    case orderDetail(id: String)
    case orderTracking(id: String)
    case settings
}

@MainActor
@Observable
final class Router {
    var path: [Route] = []

    func push(_ route: Route) { path.append(route) }
    func popToRoot() { path.removeAll() }

    /// Deep links are untrusted input: accept only known shapes, reject everything else.
    func handle(url: URL) -> Bool {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.host == "shop.example.com" || components.scheme == "shopapp" else { return false }

        let parts = components.path.split(separator: "/").map(String.init)
        switch parts.first {
        case "orders" where parts.count == 2 && Self.isValidID(parts[1]):
            path = [.orderDetail(id: parts[1])]
            return true
        case "settings" where parts.count == 1:
            path = [.settings]
            return true
        default:
            return false
        }
    }

    private static func isValidID(_ value: String) -> Bool {
        (1...64).contains(value.count) && value.allSatisfy { $0.isLetter || $0.isNumber || $0 == "-" }
    }
}

struct OrdersTab: View {
    @State private var router = Router()
    @SceneStorage("orders.path") private var savedPath: Data?

    var body: some View {
        NavigationStack(path: $router.path) {
            OrdersList(onSelect: { router.push(.orderDetail(id: $0)) })
                .navigationDestination(for: Route.self) { route in
                    switch route {
                    case .orderDetail(let id): OrderDetailScreen(orderID: id)
                    case .orderTracking(let id): OrderTrackingScreen(orderID: id)
                    case .settings: SettingsScreen()
                    }
                }
        }
        .environment(router)
        .onOpenURL { url in _ = router.handle(url: url) }
        .task {
            if let savedPath, let restored = try? JSONDecoder().decode([Route].self, from: savedPath) {
                router.path = restored
            }
        }
        .onChange(of: router.path) { _, newPath in
            savedPath = try? JSONEncoder().encode(newPath)
        }
    }
}
```

Navigation rules:
- **Standardize on `NavigationStack` with a typed path**; `NavigationView` is deprecated. Prefer a `[Route]` array over the type-erased `NavigationPath` unless the stack must hold heterogeneous types from independent modules — an array is inspectable, `Codable`, and testable.
- **Routes carry identifiers, not models.** The destination loads fresh data by id; restoration and deep links then work with the same code path.
- **One stack per tab**, each with its own router. A single global path shared across tabs loses per-tab history.
- **Register `navigationDestination` once, on the stack's root content**, never inside a lazy container (`List`, `LazyVStack`) — destinations declared in rows that are not yet materialized are not found.
- **Sheets are state too**: model them as an optional `Identifiable` enum (`.sheet(item:)`) rather than several booleans that can disagree.
- **Universal Links** need the Associated Domains entitlement and an `apple-app-site-association` file on the domain; custom URL schemes can be claimed by any app, so never accept credentials or perform a state change straight from a URL.

---

## 4. End-to-End Networking, Keychain Security & SwiftData Persistence

```swift
// Infrastructure/APIClient.swift — Strict Sendable URLSession Networking
import Foundation

enum APIError: Error, Sendable {
    case httpStatus(Int)
    case decodingFailed
    case unauthorized
}

actor AuthenticatedAPIClient {
    private let session: URLSession
    private let baseURL: URL
    private let tokenProvider: any TokenProvider

    init(baseURL: URL, tokenProvider: any TokenProvider, session: URLSession = .shared) {
        self.baseURL = baseURL
        self.tokenProvider = tokenProvider
        self.session = session
    }

    func fetch<T: Decodable & Sendable>(path: String) async throws -> T {
        do {
            return try await perform(path: path)
        } catch APIError.unauthorized {
            // One refresh, one retry. A second 401 propagates and the app signs out.
            try await tokenProvider.refreshAccessToken()
            return try await perform(path: path)
        }
    }

    private func perform<T: Decodable & Sendable>(path: String) async throws -> T {
        var request = URLRequest(url: baseURL.appending(path: path))
        request.timeoutInterval = 15
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let token = try await tokenProvider.accessToken() {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }

        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw APIError.httpStatus(-1)
        }
        if http.statusCode == 401 { throw APIError.unauthorized }
        guard (200..<300).contains(http.statusCode) else {
            throw APIError.httpStatus(http.statusCode)
        }

        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        do {
            return try decoder.decode(T.self, from: data)
        } catch {
            throw APIError.decodingFailed
        }
    }
}
```

The 15-second request timeout is a starting point for interactive calls on mobile networks; uploads and long polls need their own values. `URLSession.data(for:)` honours task cancellation, so a view's `.task` going away cancels the request.

### 4.1 Token refresh under actor reentrancy

An actor serializes access to its state but **suspends at every `await`**, letting other calls interleave. Ten requests that all receive a 401 will each start a refresh unless the in-flight refresh is shared:

```swift
// Infrastructure/TokenStore.swift
protocol TokenProvider: Sendable {
    func accessToken() async throws -> String?
    func refreshAccessToken() async throws
}

actor TokenStore: TokenProvider {
    private let keychain: KeychainStore
    private let refresher: @Sendable (_ refreshToken: String) async throws -> TokenPair
    private var cachedAccessToken: String?
    private var refreshTask: Task<Void, Error>?

    init(keychain: KeychainStore, refresher: @escaping @Sendable (String) async throws -> TokenPair) {
        self.keychain = keychain
        self.refresher = refresher
    }

    func accessToken() async throws -> String? { cachedAccessToken }

    func refreshAccessToken() async throws {
        if let refreshTask { return try await refreshTask.value } // join the refresh already in flight

        let task = Task { [keychain, refresher] in
            guard let refreshToken = try keychain.read(account: "refresh-token") else {
                throw APIError.unauthorized
            }
            let pair = try await refresher(refreshToken)
            try keychain.write(pair.refreshToken, account: "refresh-token")
            await self.store(accessToken: pair.accessToken)
        }
        refreshTask = task
        defer { refreshTask = nil }
        try await task.value
    }

    private func store(accessToken: String) { cachedAccessToken = accessToken }
}

struct TokenPair: Sendable, Decodable {
    let accessToken: String
    let refreshToken: String
}
```

The general rule: after any `await` inside an actor, re-check assumptions about actor state — it may have changed. Either finish state mutations before suspending or, as here, store the in-flight `Task` so concurrent callers await the same work.

### 4.2 Keychain wrapper

```swift
// Infrastructure/KeychainStore.swift
import Foundation
import Security

struct KeychainError: Error, Sendable { let status: OSStatus }

struct KeychainStore: Sendable {
    let service: String

    private func baseQuery(account: String) -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
    }

    func write(_ value: String, account: String) throws {
        let data = Data(value.utf8)
        let attributes: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        var status = SecItemUpdate(baseQuery(account: account) as CFDictionary, attributes as CFDictionary)
        if status == errSecItemNotFound {
            let insert = baseQuery(account: account).merging(attributes) { _, new in new }
            status = SecItemAdd(insert as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw KeychainError(status: status) }
    }

    func read(account: String) throws -> String? {
        var query = baseQuery(account: account)
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne

        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = item as? Data else { throw KeychainError(status: status) }
        return String(data: data, encoding: .utf8)
    }

    func delete(account: String) throws {
        let status = SecItemDelete(baseQuery(account: account) as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw KeychainError(status: status) }
    }
}
```

| Accessibility class | Readable when | Use for |
|---|---|---|
| `…WhenUnlockedThisDeviceOnly` | Device unlocked | Secrets used only in the foreground |
| `…AfterFirstUnlockThisDeviceOnly` | After first unlock since boot, including while locked | Tokens needed by background refresh or push handling |
| `…WhenPasscodeSetThisDeviceOnly` (+ `SecAccessControl` with biometry) | Unlocked, passcode set, optional Face ID/Touch ID per read | High-value secrets; item is deleted if the passcode is removed |

`ThisDeviceOnly` keeps items out of backups and device migration. Keychain items can outlive app deletion: on first launch (detected with a `UserDefaults` flag, which *is* removed on uninstall) delete leftover items so a reinstall does not inherit an old session. Sharing with an extension or widget requires a Keychain access group in both targets' entitlements.

### SwiftData Offline Persistence & Environment Dependency Injection

```swift
// Persistence/CachedOrder.swift
import Foundation
import SwiftData

@Model
final class CachedOrder {
    @Attribute(.unique) var id: String
    var reference: String
    var totalCents: Int
    var syncedAt: Date

    init(id: String, reference: String, totalCents: Int, syncedAt: Date = .now) {
        self.id = id
        self.reference = reference
        self.totalCents = totalCents
        self.syncedAt = syncedAt
    }
}

// Injecting dependencies cleanly into SwiftUI Views via @Entry (Xcode 16+)
extension EnvironmentValues {
    @Entry var orderRepository: any OrderRepository = LiveOrderRepository()
}
```

```swift
// Persistence/OrderCache.swift — background writes on a model actor
import SwiftData

@ModelActor
actor OrderCache {
    func replaceAll(with items: [OrderItem]) throws {
        let incoming = Set(items.map(\.id))
        for stale in try modelContext.fetch(FetchDescriptor<CachedOrder>()) where !incoming.contains(stale.id) {
            modelContext.delete(stale)
        }
        for item in items {
            // `.unique` on `id` turns an insert of an existing id into an update (upsert).
            modelContext.insert(CachedOrder(id: item.id, reference: item.reference, totalCents: item.totalCents))
        }
        try modelContext.save()
    }

    func allOrders() throws -> [OrderItem] {
        let descriptor = FetchDescriptor<CachedOrder>(sortBy: [SortDescriptor(\.syncedAt, order: .reverse)])
        return try modelContext.fetch(descriptor).map {
            OrderItem(id: $0.id, reference: $0.reference, totalCents: $0.totalCents)
        }
    }
}
```

`@Model` instances and `ModelContext` are not `Sendable`: never pass them between actors. Cross boundaries with `Sendable` snapshots (as `allOrders()` does) or with `PersistentIdentifier` values re-fetched on the other side. Views use `@Query` on the main context; bulk imports run on a `@ModelActor` so they do not block scrolling.

### 4.3 Choosing a persistence layer

| Option | Choose when | Be aware |
|---|---|---|
| **SwiftData** | New app, deployment target iOS 17+, model maps naturally to objects, wants `@Query` and CloudKit private-database sync | Younger framework: verify the features you need (complex predicates, batch operations, migration tooling) on your minimum OS; schema changes need `VersionedSchema` + `SchemaMigrationPlan` |
| **Core Data** | Must support older OS versions, need mature migration/batch APIs, `NSFetchedResultsController`, or shared CloudKit databases | More ceremony; contexts are thread-confined — use `perform` |
| **GRDB / SQLite directly** | You want SQL, explicit migrations, full-text search, precise performance control, or value-type records that are `Sendable` | You own the schema and observation wiring |
| **Files (`Codable` JSON)** | Small documents or settings loaded whole | No querying; write atomically |
| **`UserDefaults` / `@AppStorage`** | Non-sensitive preferences only | Never tokens or personal data |

Whatever you choose, declare versioned schemas from the first release. An unversioned store that needs a non-trivial change later forces a risky one-off migration.

### 4.4 Dependency injection

```swift
// App/ShopApp.swift — the composition root is the only place that constructs live dependencies
@main
struct ShopApp: App {
    private let dependencies = AppDependencies.live()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(\.orderRepository, dependencies.orderRepository)
        }
        .modelContainer(dependencies.modelContainer)
    }
}

struct AppDependencies {
    let orderRepository: any OrderRepository
    let modelContainer: ModelContainer

    @MainActor
    static func live() -> AppDependencies {
        do {
            let container = try ModelContainer(for: CachedOrder.self)
            let tokens = TokenStore(keychain: KeychainStore(service: "com.example.shop"), refresher: AuthAPI.refresh)
            let client = AuthenticatedAPIClient(baseURL: AppConfig.apiBaseURL, tokenProvider: tokens)
            return AppDependencies(
                orderRepository: LiveOrderRepository(client: client, cache: OrderCache(modelContainer: container)),
                modelContainer: container
            )
        } catch {
            fatalError("Unable to create the persistent store: \(error)")
        }
    }
}
```

- **Environment for view-facing dependencies, initializer injection everywhere else.** Stores, repositories, and clients take their collaborators in `init`; only views read the environment.
- **An `@Entry` default must be safe.** Because the default is used silently when injection is forgotten (and in previews), a live network client as default hides wiring mistakes in production code paths; prefer a default that fails loudly in debug or an in-memory fake, and inject the live implementation explicitly at the root.
- **No singletons with hidden state** (`static let shared`) in feature code: they cannot be replaced in tests and they hide isolation requirements from the compiler.
- A failed store creation at launch is unrecoverable for most apps; if the store is only a cache, delete it and recreate instead of crashing.

---

## 5. Concurrency, Security & Performance Rules

- **Language Foundation**: Pair with [`../../languages/swift.md`](../../languages/swift.md) for Swift 6 strict concurrency, actor reentrancy guards, `Sendable`, and ARC hygiene.
- **Swift 6 Concurrency**: Enable `StrictConcurrency = complete`. Annotate UI stores with `@MainActor`, mark DTOs/repositories `Sendable`, and use `.task(id:)` in SwiftUI views so async work automatically cancels on disappear or parameter change.
- **Navigation**: Standardize on `NavigationStack` + typed `NavigationPath` + `.navigationDestination(for:)`; never use deprecated `NavigationView`.
- **Secrets & Storage**: Store tokens exclusively in Keychain (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly` or `WhenUnlockedThisDeviceOnly`) — NEVER in `UserDefaults` or `@AppStorage`. Enforce App Transport Security (ATS — no `NSAllowsArbitraryLoads`) and Privacy Manifest (`PrivacyInfo.xcprivacy`).
- **Accessibility & Performance**: Support Dynamic Type (never hardcode fixed frame heights around text), add `.accessibilityLabel` / `.accessibilityHint` on icon-only controls, keep `body` evaluation pure and O(1) (no allocations/sorting inside `body`), and verify VoiceOver navigation.

### 5.1 Strict concurrency in app architecture

| Isolation choice | Use for | Why |
|---|---|---|
| `@MainActor` class | Stores, routers, anything a view reads | UI state mutations are compile-time main-thread |
| `actor` | Shared mutable state off the main thread: token cache, in-memory caches, clients with mutable config | Serialized access without locks; mind reentrancy (§4.1) |
| `Sendable` struct / enum | DTOs, domain values, routes, errors | Freely crosses isolation boundaries |
| `nonisolated` / `@concurrent` async function | CPU-heavy pure work (parsing, image processing) | Runs off the caller's actor so the main actor is not blocked |
| `@unchecked Sendable` | Wrapping a type you have made thread-safe with a lock | An unverified promise — requires a comment stating the invariant, and review |

Rules:
- **Fix the design, do not silence the diagnostic.** `@preconcurrency import`, `nonisolated(unsafe)`, and `@unchecked Sendable` are migration tools for code you do not own; each use is a place the compiler no longer protects.
- **Know where an `async` function runs.** Newer toolchains offer build settings that make the main actor the default isolation for a module and make `nonisolated async` functions run on the caller's actor. Under those settings, work is on the main actor unless you explicitly move it (`@concurrent`, or a call into an actor). Check the target's settings before assuming a function is in the background.
- **Prefer structured concurrency.** `async let` and `withThrowingTaskGroup` propagate cancellation and errors; `Task { }` and especially `Task.detached` do not inherit cancellation and should be the exception.
- **Long loops check cancellation** (`try Task.checkCancellation()`); cancellation in Swift is cooperative.
- **Bridge callbacks once** with `withCheckedThrowingContinuation` (resume exactly once) or `AsyncStream` (set `onTermination` to unregister the delegate/observer), then expose only async APIs upward.
- **Never block a cooperative thread**: no semaphores, `sleep()`, or synchronous file/network I/O inside async code. The pool is small; blocking a few threads stalls unrelated tasks.

```swift
// Structured fan-out with bounded concurrency and cancellation
func loadThumbnails(for ids: [String], using loader: any ThumbnailLoading) async throws -> [String: Data] {
    try await withThrowingTaskGroup(of: (String, Data).self) { group in
        var results: [String: Data] = [:]
        var pending = ids.makeIterator()
        let maxConcurrent = 4 // starting point: bounded by connection limits per host and memory per image

        for _ in 0..<maxConcurrent {
            guard let id = pending.next() else { break }
            group.addTask { (id, try await loader.thumbnail(id: id)) }
        }
        while let (id, data) = try await group.next() {
            results[id] = data
            if let next = pending.next() {
                group.addTask { (next, try await loader.thumbnail(id: next)) }
            }
        }
        return results
    }
}
```

### 5.2 Background tasks

```swift
// App/ShopApp+Background.swift
import BackgroundTasks
import SwiftUI

extension ShopApp {
    static let refreshTaskID = "com.example.shop.refresh" // must be listed in BGTaskSchedulerPermittedIdentifiers

    static func scheduleRefresh() {
        let request = BGAppRefreshTaskRequest(identifier: refreshTaskID)
        request.earliestBeginDate = Date(timeIntervalSinceNow: 4 * 60 * 60)
        do {
            try BGTaskScheduler.shared.submit(request)
        } catch {
            AppLog.background.error("Unable to schedule refresh: \(error.localizedDescription, privacy: .public)")
        }
    }
}

// In the App's Scene body:
//   WindowGroup { RootView() }
//       .backgroundTask(.appRefresh(ShopApp.refreshTaskID)) {
//           ShopApp.scheduleRefresh()                     // re-arm first; each request fires once
//           await dependencies.orderSync.syncIfNeeded()   // cancelled automatically when time expires
//       }
```

| Need | Mechanism | Guarantees |
|---|---|---|
| Finish a short save/upload when the user leaves | `UIApplication.beginBackgroundTask` (with expiration handler) | Tens of seconds at most; end the task promptly |
| Periodic content refresh | `BGAppRefreshTask` / `.backgroundTask(.appRefresh)` | None on timing — the system decides from usage patterns, battery, and network; `earliestBeginDate` is a lower bound |
| Longer maintenance (DB cleanup, ML) | `BGProcessingTask`, optionally requiring power/network | Runs when the device is idle, typically charging |
| Large transfers | Background `URLSession` configuration | Continues while the app is suspended or terminated by the system; relaunches the app to deliver events |
| Server-triggered refresh | Silent push (`content-available`) | Throttled and best-effort; never the only path to correctness |

Design sync so that it is correct when background execution never happens: refresh on foreground as the primary path and treat background runs as an optimization. Test by triggering the task from the debugger (the `_simulateLaunchForTaskWithIdentifier:` LLDB command documented by Apple) on a device.

### 5.3 Widgets and App Intents (brief)

```swift
import AppIntents

struct ReorderIntent: AppIntent {
    static let title: LocalizedStringResource = "Reorder Last Order"
    static let openAppWhenRun = false

    @Dependency private var orders: OrderActions

    func perform() async throws -> some IntentResult & ProvidesDialog {
        let reference = try await orders.reorderLast()
        return .result(dialog: "Reordered \(reference).")
    }
}

struct ShopShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: ReorderIntent(), phrases: ["Reorder with \(.applicationName)"], systemImageName: "arrow.clockwise")
    }
}
```

- App Intents are the single entry point for Siri, Shortcuts, Spotlight, interactive widgets, and controls; put the logic in a shared package so the app and extensions run the same code. Register intent dependencies at launch with `AppDependencyManager.shared.add`.
- A widget is a separate process with a timeline of pre-rendered entries; it cannot run arbitrary code on demand. Share data through an App Group container (and a Keychain access group for credentials), and call `WidgetCenter.shared.reloadTimelines(ofKind:)` after the app changes relevant data. Reloads are budgeted by the system.
- Extensions have tight memory limits; do not link the whole app. This is a main reason to modularize (§8).

### 5.4 Accessibility

```swift
struct OrderRow: View {
    let order: OrderItem
    let statusText: String
    @ScaledMetric(relativeTo: .body) private var iconSize: CGFloat = 20
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        // Switch to a vertical layout at accessibility sizes instead of truncating.
        let layout = typeSize.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading)) : AnyLayout(HStackLayout())
        layout {
            Image(systemName: "shippingbox")
                .resizable().scaledToFit()
                .frame(width: iconSize, height: iconSize)
                .accessibilityHidden(true)
            Text(order.reference).font(.headline)
            if !typeSize.isAccessibilitySize { Spacer() }
            Text(statusText).font(.subheadline).foregroundStyle(.secondary)
        }
        .accessibilityElement(children: .combine)
        .accessibilityHint("Opens order details")
        .accessibilityAction(named: "Reorder") { /* invoke the same closure the swipe action uses */ }
        .animation(reduceMotion ? nil : .default, value: statusText)
    }
}
```

- **Dynamic Type**: use text styles (`.font(.body)`), never fixed point sizes; scale non-text metrics with `@ScaledMetric`; avoid fixed heights and `lineLimit(1)` on content text. Capping with `.dynamicTypeSize(...DynamicTypeSize.accessibility2)` is a last resort for genuinely constrained chrome, not a way to avoid fixing layouts.
- **VoiceOver**: combine rows into one element; label icon-only buttons; expose swipe actions and other hidden gestures as `accessibilityAction`s; set `.accessibilityAddTraits(.isHeader)` on section titles; move focus after major changes with `@AccessibilityFocusState`.
- **Other settings**: respect Reduce Motion, Increase Contrast (`colorSchemeContrast`), Differentiate Without Color, and Bold Text. Do not convey status by colour alone.
- **Verification**: Accessibility Inspector audits plus a manual VoiceOver pass on a device for each critical flow; UI tests can run `try app.performAccessibilityAudit()` to catch regressions such as missing labels, clipped text, and low contrast.

### 5.5 Performance with Instruments

| Symptom | Instrument / tool | Typical cause → fix |
|---|---|---|
| Scroll hitches, slow interactions | Time Profiler, Hangs, Animation Hitches | Main-actor work in `body` or in a store method → move parsing/formatting off the main actor; precompute display strings |
| A view updates far too often | SwiftUI instrument; `let _ = Self._printChanges()` in `body` (debug only) | Reading a broad property, unstable identity → read narrower state, extract subviews, fix `id` |
| Memory growth across navigation | Allocations, Leaks, Memory Graph debugger | Retain cycle through a stored closure or un-cancelled `Task` capturing `self` → `[weak self]` in long-lived closures, cancel tasks |
| Slow launch | App Launch template | Work in `App.init` / first view `init`, eager dependency construction → defer until first use |
| Field regressions | MetricKit, Xcode Organizer metrics | Compare hang rate, launch time, and memory per release |

SwiftUI-specific rules:
- **Identity drives everything.** `ForEach` needs stable, unique ids from the data; `id: \.self` on non-unique values or array indices causes wrong animations and state attached to the wrong row. A changing `.id()` on a view destroys and recreates its state.
- **Keep `body` cheap and pure**: no sorting, filtering, date formatting, or object creation there — derive in the store when data changes.
- **Extract subviews** so a state change invalidates a small `body`. A helper that returns `some View` from a computed property does not create an invalidation boundary; a separate `View` struct does.
- **Avoid `AnyView` in lists** (it erases identity and defeats diffing); use `@ViewBuilder` and `switch`. `AnyLayout` is fine — it preserves child identity.
- **Lazy containers for long content**: `List` (cell reuse) or `LazyVStack`; a plain `VStack` in a `ScrollView` builds every row up front.
- **Images**: downsample to display size before showing (`preparingThumbnail(of:)` or ImageIO); decoding full-resolution photos into small cells is the usual cause of memory spikes.
- Profile Release builds on a device; debug builds and simulators misrepresent both CPU and rendering cost. Use `os_signpost` / `OSSignposter` intervals to mark your own operations in traces.

### 5.6 Privacy manifest and transport security

```xml
<!-- PrivacyInfo.xcprivacy (one per app target and per SDK that needs it) -->
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>NSPrivacyTracking</key>
    <false/>
    <key>NSPrivacyTrackingDomains</key>
    <array/>
    <key>NSPrivacyCollectedDataTypes</key>
    <array>
        <dict>
            <key>NSPrivacyCollectedDataType</key>
            <string>NSPrivacyCollectedDataTypeEmailAddress</string>
            <key>NSPrivacyCollectedDataTypeLinked</key>
            <true/>
            <key>NSPrivacyCollectedDataTypeTracking</key>
            <false/>
            <key>NSPrivacyCollectedDataTypePurposes</key>
            <array>
                <string>NSPrivacyCollectedDataTypePurposeAppFunctionality</string>
            </array>
        </dict>
    </array>
    <key>NSPrivacyAccessedAPITypes</key>
    <array>
        <dict>
            <key>NSPrivacyAccessedAPIType</key>
            <string>NSPrivacyAccessedAPICategoryUserDefaults</string>
            <key>NSPrivacyAccessedAPITypeReasons</key>
            <array>
                <string>CA92.1</string>
            </array>
        </dict>
    </array>
</dict>
</plist>
```

- Declare every "required reason" API the target uses (UserDefaults, file timestamps, system boot time, disk space, active keyboards) with an approved reason code from Apple's current list; missing declarations are flagged at upload. Third-party SDKs on Apple's commonly-used-SDK list must ship their own manifest and signature — check this when adding a dependency.
- The manifest must match reality and the App Store privacy "nutrition label". Generate the aggregated privacy report from the Xcode archive and review it each release.
- If `NSPrivacyTracking` is true, list tracking domains and gate tracking behind App Tracking Transparency consent.
- **ATS**: keep the default (HTTPS with modern TLS). An `NSExceptionDomains` entry needs a documented reason; `NSAllowsArbitraryLoads` is not acceptable in a release build.
- **Usage descriptions** (`NS…UsageDescription`) must say specifically why the app needs each permission; request permission at the moment of use, not at launch.
- **Logging**: use `Logger` with privacy annotations — interpolated values are redacted in release logs unless marked `.public`. Never log tokens or personal data.

---

## 6. Testing with Swift Testing (`import Testing`)

```swift
import Testing
@testable import MyApp

@Suite("OrdersStore Tests")
struct OrdersStoreTests {
    @Test("transitions to loaded state on repository success")
    @MainActor
    func loadsOrdersSuccessfully() async {
        let stub = StubOrderRepository(result: .success([OrderItem(id: "1", reference: "ORD-1", totalCents: 2500)]))
        let store = OrdersStore(repository: stub)
        await store.load()
        #expect(store.state == .loaded([OrderItem(id: "1", reference: "ORD-1", totalCents: 2500)]))
    }
}
```

### 6.1 Which framework for which test

| Test type | Framework | Reason |
|---|---|---|
| Unit and integration logic | Swift Testing (`@Test`, `#expect`, `#require`) | Parameterized tests, parallel by default, readable failure output |
| UI automation | XCTest (`XCUIApplication`) | Swift Testing does not drive UI tests |
| Performance measurement | XCTest (`measure(metrics:)`) | Metrics APIs live in XCTest |
| Existing XCTest suites | Leave in place; both frameworks run in the same target | Migrate opportunistically |

```swift
// Parameterized + error-path + networking stubbed at URLProtocol level
import Foundation
import Testing
@testable import MyApp

struct StubOrderRepository: OrderRepository {
    let result: Result<[OrderItem], APIError>
    func fetchOrders() async throws -> [OrderItem] { try result.get() }
}

@Suite("Router deep links")
@MainActor
struct RouterTests {
    @Test("accepts only well-formed order links", arguments: [
        ("https://shop.example.com/orders/ORD-1001", true),
        ("https://shop.example.com/orders/../admin", false),
        ("https://evil.example.net/orders/ORD-1001", false),
        ("https://shop.example.com/orders/", false),
    ])
    func handlesLinks(link: String, accepted: Bool) throws {
        let router = Router()
        let url = try #require(URL(string: link))
        #expect(router.handle(url: url) == accepted)
        #expect(router.path.isEmpty == !accepted)
    }
}

@Suite("OrdersStore failure handling")
@MainActor
struct OrdersStoreFailureTests {
    @Test("surfaces a failure state when the repository throws")
    func reportsFailure() async {
        let store = OrdersStore(repository: StubOrderRepository(result: .failure(.httpStatus(503))))
        await store.load()
        guard case .failed = store.state else {
            Issue.record("Expected .failed, got \(store.state)")
            return
        }
    }
}
```

```swift
// UITests/OrderFlowUITests.swift — XCTest drives the UI
import XCTest

final class OrderFlowUITests: XCTestCase {
    @MainActor
    func testOpenOrderFromList() throws {
        let app = XCUIApplication()
        app.launchArguments = ["-uiTesting", "-stubServer", "orders-happy-path"]
        app.launch()

        let row = app.staticTexts["ORD-1001"]
        XCTAssertTrue(row.waitForExistence(timeout: 5))
        row.tap()
        XCTAssertTrue(app.navigationBars["Order ORD-1001"].waitForExistence(timeout: 5))

        try app.performAccessibilityAudit()
    }
}
```

Testing rules:
- **Swift Testing runs tests in parallel by default**, including within a suite. Tests must not share mutable global state; give each test its own store, in-memory `ModelContainer` (`ModelConfiguration(isStoredInMemoryOnly: true)`), and stub. Use `.serialized` only for suites that truly cannot be isolated.
- **Stub at the boundary you own.** Protocol stubs for repositories in store tests; a custom `URLProtocol` registered on an ephemeral `URLSessionConfiguration` for client tests, so request building, status handling, and decoding are all exercised.
- **Test async state transitions deterministically**: await the method under test rather than sleeping; for callback-style events use `confirmation { }`. Inject a clock (`any Clock<Duration>`) wherever code waits.
- **UI tests are for a few critical journeys.** Launch against a stubbed backend selected by launch argument, find elements by accessibility label/identifier, and never depend on live network data.
- **CI**: `xcodebuild test` with a pinned simulator destination and a test plan; treat warnings as errors in the app target; run on the oldest supported OS as well as the newest.

---

## 7. Modularization with Swift Package Manager

```swift
// swift-tools-version: 6.0
// Packages/ShopKit/Package.swift
import PackageDescription

let package = Package(
    name: "ShopKit",
    defaultLocalization: "en",
    platforms: [.iOS(.v17)],
    products: [
        .library(name: "OrdersFeature", targets: ["OrdersFeature"]),
        .library(name: "ShopCore", targets: ["Domain", "Networking", "Persistence"]),
        .library(name: "DesignSystem", targets: ["DesignSystem"]),
    ],
    targets: [
        .target(name: "Domain"),
        .target(name: "Networking", dependencies: ["Domain"]),
        .target(name: "Persistence", dependencies: ["Domain"]),
        .target(name: "DesignSystem", resources: [.process("Resources")]),
        .target(name: "OrdersFeature", dependencies: ["Domain", "DesignSystem"]),
        .testTarget(name: "OrdersFeatureTests", dependencies: ["OrdersFeature"]),
        .testTarget(name: "NetworkingTests", dependencies: ["Networking"]),
    ],
    swiftLanguageModes: [.v6]
)
```

- **Dependency direction**: features depend on `Domain` (protocols and value types) and `DesignSystem`; they never import `Networking` or `Persistence`. The app target is the composition root that links concrete implementations to protocols.
- **Features do not depend on each other.** Cross-feature navigation goes through routes or closures supplied by the app.
- **What it buys**: `internal` becomes a real boundary; strict concurrency can be adopted one target at a time; package tests run with `swift test` or a package scheme without launching the app host; widgets and intents link only the modules they need.
- **What it costs**: resources and localization must be declared per target (`Bundle.module`); SwiftUI previews need their dependencies available in the package; too many tiny modules slow down resolution and add friction. Start with a handful of modules along team and feature lines.
- **Third-party dependencies**: commit `Package.resolved`, review updates, and wrap each dependency behind a protocol in one module so replacing it touches one place.

---

## 8. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure mode | Fix |
|---|---|---|
| Heavy work in an `@Observable` initializer held by `@State` | Initializer runs on every parent re-render; extra instances are created and discarded | Trivial `init`; start work in `.task` |
| `ObservableObject` + `@Published` in new iOS 17+ code | Every published change invalidates every observing view | `@Observable` with per-property tracking |
| `Task { }` in `onAppear` for screen loading | Not cancelled on disappear; duplicates on re-appear | `.task` / `.task(id:)` |
| Swallowing errors with `try?` on user-initiated actions | Failure is invisible to the user and to logs (R-046) | Catch, map to state, log with `Logger` |
| Catching `CancellationError` as a failure | Flashes an error when the user simply navigated away | Handle cancellation separately and return quietly |
| Passing `@Model` objects or `ModelContext` across actors | Data races or crashes; diagnostics under strict concurrency | Pass `PersistentIdentifier` or `Sendable` snapshots |
| Assuming actor methods are atomic across `await` | Reentrancy: duplicate refreshes, lost updates | Share the in-flight `Task`; re-check state after suspension |
| `@unchecked Sendable` / `nonisolated(unsafe)` to make errors go away | Compiler no longer checks the real race | Redesign isolation; document any unavoidable use |
| `DispatchQueue.main.async` sprinkled in async code | Bypasses isolation checking; ordering bugs | `@MainActor` functions and `await` |
| Semaphores or blocking I/O inside async functions | Starves the cooperative thread pool; deadlocks | Async APIs; move blocking work to a dedicated executor or queue behind a continuation |
| Tokens in `UserDefaults` / `@AppStorage` | Plaintext in backups and on disk | Keychain with a `ThisDeviceOnly` class |
| `NavigationLink(destination:)` building heavy destinations eagerly; booleans per sheet | Wasted work, inconsistent navigation state | Value-based links + typed path; `.sheet(item:)` with an enum |
| `ForEach(items.indices, id: \.self)` or non-unique ids | Wrong row state and animations after insert/delete | Stable ids from the model |
| Sorting/filtering/formatting inside `body` | Repeated on every invalidation; scroll hitches | Derive once in the store |
| `AnyView` and `GeometryReader` as default layout tools | Lost identity, extra layout passes | `@ViewBuilder`, `ViewThatFits`, `Layout` protocol, `containerRelativeFrame` |
| Fixed frames around text; `lineLimit(1)` everywhere | Truncation at large Dynamic Type sizes | Flexible layouts that reflow at accessibility sizes |
| Correctness that depends on background refresh running | The system may never run it | Foreground refresh is primary; background is an optimization |
| Live dependency as the silent environment default | Missing injection goes unnoticed; previews hit the network | Explicit injection at the root; safe default |
| No privacy manifest entry for a required-reason API or SDK | Upload warnings or rejection | Maintain `PrivacyInfo.xcprivacy`; review the archive's privacy report |

---

## 9. Verification Checklist

- [ ] Swift 6 language mode with zero concurrency data-race warnings.
- [ ] `@Observable` used for all iOS 17+ state models; `.task(id:)` handles lifecycle cancellation with zero retain cycles.
- [ ] Zero tokens/PII stored in `UserDefaults` or `@AppStorage` (Keychain + ATS + `PrivacyInfo.xcprivacy` verified).
- [ ] Offline persistence (SwiftData / GRDB) and typed `URLSession` networking tested with protocol stubs.
- [ ] Dynamic Type, Dark Mode, and VoiceOver verified on physical device / Simulator.
- [ ] `xcodebuild test` (Swift Testing + XCUITest) passes with Exit Code `0`.
- [ ] No `@unchecked Sendable`, `nonisolated(unsafe)`, or `@preconcurrency` without a comment stating the invariant.
- [ ] Token refresh is single-flight; a second 401 after refresh signs the user out cleanly.
- [ ] Navigation uses typed routes carrying ids; deep-link parsing rejects unknown hosts and shapes and is covered by parameterized tests.
- [ ] Persistence schema is versioned with a migration plan; model objects never cross actor boundaries.
- [ ] Background task identifiers registered in `Info.plist`; sync is correct when background execution never occurs.
- [ ] Layouts verified at the largest accessibility text size; `performAccessibilityAudit()` runs in UI tests.
- [ ] Release build profiled on a device with Instruments for launch, scrolling, and memory on the main flows.
- [ ] Composition root is the only place constructing live dependencies; feature modules depend on protocols only.

<!-- devskill:eof path=frameworks/mobile/ios-swiftui.md read-check=b744c2 -->
