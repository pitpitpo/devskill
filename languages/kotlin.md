# 🟣 Kotlin Production Standard (`kotlin.md`)

> **Capability Focus**: Modern Kotlin (K2 Compiler, Structured Concurrency, `Flow`/`StateFlow`, Inline Value Classes, Sealed Interfaces, Kotlin Multiplatform)  
> **Version Policy**: Evergreen guide — resolve Kotlin & JVM toolchain versions from `libs.versions.toml` / `build.gradle.kts` or verify current official stable releases (`R-281`, `R-282`).  
> **Tooling Stack**: Gradle Kotlin DSL, `ktlint`, `detekt`, `kotlinx.coroutines`, `kotlinx.serialization`, JUnit 5, Turbine  
> **Classification**: Android Apps, JVM Backend Services (Ktor / Spring Boot), & Kotlin Multiplatform (KMP)  
> **Applicability**: Mobile Engineers, JVM Backend Engineers, Multiplatform Architects  
> **Prerequisites**: JVM Memory Model, Coroutine Continuation Passing Style (CPS), Immutability & Functional Collections  

---

## 1. Title, Metadata & Scope

Kotlin 2.0+ with the K2 compiler provides strict null safety, first-class structured concurrency, expressive sealed hierarchies, and multi-target compilation (JVM, Android, Native/iOS, Wasm). Yet production Kotlin systems frequently fail from avoidable concurrency and type-safety mistakes:
1. **Unstructured Coroutine Leaks**: Launching coroutines on `GlobalScope` or unmanaged `CoroutineScope(Dispatchers.IO)` leaks work across screen lifecycles or server shutdowns.
2. **Swallowed `CancellationException`**: Catching `Exception` or `Throwable` inside `suspend` functions without rethrowing `CancellationException` breaks structured cancellation and hangs shutdowns.
3. **Blocking Calls on `Dispatchers.Default` or `Dispatchers.Main`**: Running synchronous JDBC, file I/O, or `Thread.sleep` on CPU/UI dispatchers causes ANRs (Android) and thread starvation (JVM servers).
4. **Java Interop Platform Type (`T!`) Crashes**: Treating unannotated Java return values as non-null causes surprise `NullPointerException` failures at runtime.
5. **Mutable State Exposure**: Exposing `MutableStateFlow` or `MutableList` directly from ViewModels or services breaks unidirectional state invariants.

This standard defines the production engineering contract for Kotlin 2.0+ across JVM backends, Android, and KMP. Pair with [`../frameworks/mobile/android-kotlin-compose.md`](../frameworks/mobile/android-kotlin-compose.md) for Jetpack Compose UI architecture.

---

## 2. Core Philosophy & Golden Rules

> **"Every Coroutine Belongs to a Bounded Scope, Every State Transition Is Exhaustive, and Nullability Is Never Bypassed with `!!`."**

1. **Zero `!!` and Zero `GlobalScope`**: Never use the non-null assertion operator (`!!`) in production code; use safe calls (`?.`), Elvis (`?:`), `requireNotNull()`, or domain validation. Never use `GlobalScope.launch`.
2. **Structured Concurrency Always**: Inject `CoroutineScope` or use `coroutineScope { }` / `supervisorScope { }` so parent cancellation deterministically cancels all children and surfaces failures.
3. **Never Swallow `CancellationException`**: When catching broad exceptions in `suspend` code, explicitly rethrow `CancellationException` (or use a `runCatchingCancellable` helper).
4. **Inject `CoroutineDispatcher`s**: Never hardcode `Dispatchers.IO` or `Dispatchers.Default` inside repositories or use cases—inject dispatchers so tests execute deterministically with `StandardTestDispatcher`.
5. **Sealed Interfaces & Immutable Data**: Model domain states, outcomes, and events with `sealed interface` and immutable `data class` / `data object` + `@JvmInline value class` wrappers.

---

## 3. Architecture & Coroutine Execution Model

```
           Kotlin Structured Concurrency Tree
┌─────────────────────────────────────────────────────────┐
│  Parent Scope (viewModelScope / Application Lifecycle)  │
│  Job + CoroutineExceptionHandler + CoroutineName        │
└───────────────────────────┬─────────────────────────────┘
                            │ cancels all children on teardown
          ┌─────────────────┴─────────────────┐
          ▼                                   ▼
┌───────────────────┐               ┌───────────────────┐
│ Child Coroutine A │               │ Child Coroutine B │
│ (Dispatchers.IO)  │               │ (Dispatchers.CPU) │
│ DB / HTTP I/O     │               │ Parsing / Crypto  │
└─────────┬─────────┘               └─────────┬─────────┘
          │                                   │
          ▼                                   ▼
  StateFlow<UiState>  ──(unidirectional)──►  Consumers / UI
```

### Kotlin 2.0+ Compiler Discipline (`build.gradle.kts`)

```kotlin
kotlin {
    jvmToolchain(21)
    compilerOptions {
        allWarningsAsErrors.set(true)
        freeCompilerArgs.addAll(
            "-Xjsr305=strict",            // Enforce Java @Nullable/@Nonnull strictly
            "-Xcontext-parameters"        // Enable when adopting Kotlin 2.2+ context params
        )
    }
}
```

---

## 4. Concrete Production Code & Patterns

### 4.1 Value Classes, Exhaustive Sealed Results & Safe Cancellation

```kotlin
package com.acme.billing.domain

import kotlinx.coroutines.CancellationException

@JvmInline
value class TenantId(val raw: String) {
    init {
        require(raw.isNotBlank() && raw.length <= 64) { "Invalid TenantId" }
    }
}

sealed interface ChargeOutcome {
    data class Captured(val receiptId: String, val amountMinor: Long) : ChargeOutcome
    data class Declined(val reasonCode: String) : ChargeOutcome
    data class TransientFailure(val retryAfterSeconds: Long) : ChargeOutcome
}

// Safe alternative to stdlib runCatching (which swallows CancellationException!)
inline fun <T> runSuspendCatching(block: () -> T): Result<T> =
    try {
        Result.success(block())
    } catch (ce: CancellationException) {
        throw ce
    } catch (e: Throwable) {
        Result.failure(e)
    }
```

### 4.2 Structured Concurrency with Parallel `async` + Injected Dispatchers

```kotlin
package com.acme.billing.application

import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import kotlin.time.Duration.Companion.seconds

class AccountSummaryService(
    private val ledgerRepo: LedgerRepository,
    private val limitsClient: CreditLimitClient,
    private val ioDispatcher: CoroutineDispatcher
) {
    suspend fun loadSummary(tenantId: TenantId): AccountSummary =
        withContext(ioDispatcher) {
            withTimeout(5.seconds) {
                coroutineScope {
                    // Structured fan-out: if either fails, the sibling is cancelled automatically
                    val balanceDeferred = async { ledgerRepo.fetchBalance(tenantId) }
                    val limitDeferred = async { limitsClient.fetchLimit(tenantId) }

                    AccountSummary(
                        tenantId = tenantId,
                        balanceMinor = balanceDeferred.await(),
                        creditLimitMinor = limitDeferred.await()
                    )
                }
            }
        }
}
```

### 4.3 Encapsulated `StateFlow` & One-Shot Event Streams

```kotlin
package com.acme.billing.presentation

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

sealed interface BillingUiState {
    data object Loading : BillingUiState
    data class Ready(val balanceMinor: Long, val isRefreshing: Boolean = false) : BillingUiState
    data class Error(val message: String) : BillingUiState
}

sealed interface BillingEffect {
    data class ShowToast(val message: String) : BillingEffect
}

class BillingController(
    private val scope: CoroutineScope,
    private val summaryService: AccountSummaryService
) {
    private val _state = MutableStateFlow<BillingUiState>(BillingUiState.Loading)
    val state: StateFlow<BillingUiState> = _state.asStateFlow()

    // Buffered Channel guarantees one-shot effects are not dropped during brief unsubscriptions
    private val _effects = Channel<BillingEffect>(capacity = Channel.BUFFERED)
    val effects = _effects.receiveAsFlow()

    fun refresh(tenantId: TenantId) {
        scope.launch {
            _state.update { current ->
                if (current is BillingUiState.Ready) current.copy(isRefreshing = true)
                else BillingUiState.Loading
            }

            runSuspendCatching { summaryService.loadSummary(tenantId) }
                .onSuccess { summary ->
                    _state.value = BillingUiState.Ready(balanceMinor = summary.balanceMinor)
                }
                .onFailure { err ->
                    _state.value = BillingUiState.Error(err.message ?: "Unable to load balance")
                    _effects.send(BillingEffect.ShowToast("Refresh failed"))
                }
        }
    }
}
```

### 4.4 Deterministic Coroutine & Flow Testing (`kotlinx-coroutines-test` + Turbine)

```kotlin
import app.cash.turbine.test
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test

@OptIn(ExperimentalCoroutinesApi::class)
class BillingControllerTest {
    @Test
    fun `refresh emits Ready state with fetched balance`() = runTest {
        val dispatcher = StandardTestDispatcher(testScheduler)
        val service = AccountSummaryService(
            ledgerRepo = FakeLedgerRepository(balance = 42_000L),
            limitsClient = FakeCreditLimitClient(limit = 100_000L),
            ioDispatcher = dispatcher
        )
        val controller = BillingController(backgroundScope, service)

        controller.state.test {
            assertEquals(BillingUiState.Loading, awaitItem())
            controller.refresh(TenantId("tenant-1"))
            advanceUntilIdle()
            assertEquals(BillingUiState.Ready(balanceMinor = 42_000L), awaitItem())
            cancelAndIgnoreRemainingEvents()
        }
    }
}
```

---

## 5. Security & Performance Considerations

- **Serialization Security**: Prefer compile-time `kotlinx.serialization` (`@Serializable`) over reflection-based serializers or Java's insecure `ObjectInputStream`. Configure `ignoreUnknownKeys = true` explicitly for forward-compatible API evolution.
- **SQL & Shell Safety**: Use parameterized queries (Exposed, jOOQ, Room, SQLDelight); never concatenate user strings into raw SQL.
- **Sequence vs. Eager Collection Chains**: For multi-step transformations over large collections (`> 1,000` elements), use `.asSequence()` to eliminate intermediate `ArrayList` allocations; for small collections (`< 100`), standard inline collection ops avoid sequence iterator overhead.
- **Immutable Collections in Compose / Shared State**: Use `kotlinx.collections.immutable` (`ImmutableList`, `PersistentMap`) across UI state boundaries so Jetpack Compose can skip recompositions reliably.
- **Java Interop Hardening**: Always declare explicit types on values crossing from unannotated Java APIs (`val header: String? = servletReq.getHeader("X-Trace")`) so platform types `String!` never leak into Kotlin internals.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| `runCatching { suspendCall() }` | Swallows `CancellationException`, breaks cancellation | `runSuspendCatching` (rethrows `CancellationException`) |
| `GlobalScope.launch { ... }` | Unbounded coroutine leak surviving teardown | Scoped `viewModelScope`, `lifecycleScope`, or injected `CoroutineScope` |
| `val x = nullable!!` | Production `NullPointerException` crash | Safe call + Elvis, `requireNotNull()`, or sealed state |
| `data class` with `var` or `Array<T>` | Broken `equals`/`hashCode` in `Set`/`Map` keys | Immutable `val` + `List<T>` / `ImmutableList<T>` |
| Blocking I/O on `Dispatchers.Default` | Starves CPU pool / causes UI jank | Move blocking calls to `Dispatchers.IO` (injected) |
| Exposing `MutableStateFlow` publicly | External callers mutate state out-of-band | Expose `val state: StateFlow<T> = _state.asStateFlow()` |
| `Thread.sleep()` in tests | Slow, flaky CI runs | `runTest` + `StandardTestDispatcher` + virtual time |

---

## 7. Verification Checklist

- [ ] K2 compiler (`Kotlin 2.0+`) enabled with `allWarningsAsErrors = true` and `-Xjsr305=strict`.
- [ ] Zero occurrences of `!!`, `GlobalScope`, or `runBlocking` inside production `suspend` paths.
- [ ] Every broad `catch` inside `suspend` code explicitly rethrows `CancellationException`.
- [ ] All `CoroutineDispatcher` dependencies are injected and tested with `kotlinx-coroutines-test`.
- [ ] `detekt` and `ktlintCheck` pass with 0 violations.
- [ ] Flow state transitions are verified using Turbine (`app.cash.turbine`) without real wall-clock sleeps.
- [ ] Dependency vulnerability audit (`dependencyCheckAnalyze` or OWASP/Trivy scan) passes cleanly.

<!-- devskill:eof path=languages/kotlin.md read-check=f9fa16 -->
