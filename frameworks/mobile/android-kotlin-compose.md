# 🤖 Native Android App Engineering: Kotlin 2.x & Jetpack Compose (`frameworks/mobile/android-kotlin-compose.md`)

> **Standard Identifier**: `FW-MOBILE-ANDROID-APP-001`  
> **Framework**: Kotlin 2.0/2.1+, Jetpack Compose (Material 3), Coroutines + StateFlow, Hilt, Room  
> **Status**: Active / Production Standard  
> **Governing Rules**: **R-001**, **R-033**, **R-046**, **R-064**, **R-258**, **R-281**, **R-282**  
> **Last Updated**: 2026-12-01

Version numbers below are capability references. Read the project's `gradle/libs.versions.toml` first and verify current stable AGP, Kotlin, Compose BOM, and AndroidX releases before pinning anything (R-281, R-282).

---

## 1. Core Philosophy & Golden Rule

> **Golden Rule**: *Model UI as an immutable `StateFlow<UiState>` emitted by a `ViewModel` and collected lifecycle-safely via `collectAsStateWithLifecycle()`. Keep Composables stateless and hoisted, run all I/O on `Dispatchers.IO` inside structured Coroutines, and enforce offline-first persistence with Room.*

*(For OS-level Android ROM, HAL, AIDL, and SELinux development, see [`frameworks/mobile/android-aosp.md`](android-aosp.md).)*

Three facts about the platform drive the rest of this guide:
- **The process can die at any time in the background** and be recreated with only the saved instance state. Anything not in `SavedStateHandle`, `rememberSaveable`, or disk is gone.
- **The Activity is recreated on configuration change** (rotation, locale, dark mode, window resize). The `ViewModel` survives this; composition state held with plain `remember` does not.
- **Composition can run a function many times, in any order, and skip it.** A composable must be a pure function of its parameters and the state it reads.

---

## 2. Unidirectional Data Flow (UDF) & Clean Architecture

```
Composable UI ──(User Intent / Callback)──► ViewModel (viewModelScope)
      ▲                                            │
      │ collectAsStateWithLifecycle()              ▼
  StateFlow<UiState> ◄──── Repository ◄── Room (SSOT) + Ktor/Retrofit API
```

### 2.1 Where does this state live?

| State | Owner | Survives config change | Survives process death |
|---|---|---|---|
| Scroll position, expanded/collapsed, text being typed in one field | `rememberSaveable` in the composable | Yes | Yes (Bundle-sized values only) |
| Animation progress, focus, transient hover/press | `remember` | No | No |
| Screen data, loading/error, form validation | `ViewModel` exposing `StateFlow<UiState>` | Yes | No — reload from repository |
| Navigation arguments, selected filter, search query | `SavedStateHandle` in the ViewModel | Yes | Yes |
| Domain data | Room / DataStore | Yes | Yes |

Decision rule: hoist state to the lowest common owner of everything that reads or writes it, and no higher. State that only one composable reads stays in that composable; state the business logic needs goes to the ViewModel.

### 2.2 Modularization

```text
:app                         # Application, NavHost, DI wiring only
:feature:orders              # Screens + ViewModels; depends on :core:* only
:feature:checkout
:core:model                  # Pure Kotlin domain types (no Android dependency)
:core:data                   # Repositories (interfaces + offline-first implementations)
:core:database               # Room entities, DAOs, migrations
:core:network                # Retrofit/Ktor services, DTOs
:core:datastore              # Preferences / Proto DataStore
:core:designsystem           # Theme, tokens, shared components
:core:testing                # Fakes, test rules, dispatchers
build-logic/                 # Convention plugins (included build)
```

- Feature modules never depend on each other; cross-feature navigation goes through route types in a shared module or lambdas supplied by `:app`. This keeps incremental builds parallel and prevents cycles.
- Mark everything `internal` by default; a module's public surface is its repository interfaces, route keys, and screen entry points.
- Do not modularize a small app up front. Split when build time or team ownership makes it pay — each module adds Gradle configuration cost.

---

## 3. Production ViewModel + Compose Pattern

```kotlin
// feature/orders/OrdersViewModel.kt
sealed interface OrdersUiState {
    data object Loading : OrdersUiState
    data class Success(
        val orders: ImmutableList<OrderItem>,
        val isRefreshing: Boolean = false,
        val refreshError: String? = null,
    ) : OrdersUiState
    data class Error(val message: String) : OrdersUiState
}

@HiltViewModel
class OrdersViewModel @Inject constructor(
    private val repository: OrderRepository,
    private val savedStateHandle: SavedStateHandle,
) : ViewModel() {

    private val query: StateFlow<String> = savedStateHandle.getStateFlow(KEY_QUERY, "")
    private val refresh = MutableStateFlow(RefreshState())

    val uiState: StateFlow<OrdersUiState> = query
        .debounce { if (it.isEmpty()) 0L else 300L }
        .flatMapLatest { repository.observeOrders(it) }
        .combine(refresh) { orders, refreshState ->
            OrdersUiState.Success(
                orders = orders.toImmutableList(),
                isRefreshing = refreshState.inProgress,
                refreshError = refreshState.error,
            ) as OrdersUiState
        }
        .catch { emit(OrdersUiState.Error(it.message ?: "Unable to load orders")) }
        .stateIn(
            scope = viewModelScope,
            started = SharingStarted.WhileSubscribed(stopTimeoutMillis = 5_000),
            initialValue = OrdersUiState.Loading,
        )

    fun onQueryChange(value: String) {
        savedStateHandle[KEY_QUERY] = value
    }

    fun refresh() {
        if (refresh.value.inProgress) return
        viewModelScope.launch {
            refresh.value = RefreshState(inProgress = true)
            refresh.value = try {
                repository.syncFromRemote()
                RefreshState()
            } catch (ce: CancellationException) {
                throw ce
            } catch (e: IOException) {
                RefreshState(error = "You appear to be offline. Showing saved orders.")
            }
        }
    }

    fun onRefreshErrorShown() {
        refresh.update { it.copy(error = null) }
    }

    private data class RefreshState(val inProgress: Boolean = false, val error: String? = null)

    private companion object {
        const val KEY_QUERY = "query"
    }
}
```

Why each piece is there:
- **`WhileSubscribed(5_000)`** keeps the upstream Room query alive for five seconds after the last collector leaves. A rotation re-subscribes well inside that window, so the query is not restarted; going to the background for longer stops it and frees the cursor. Five seconds is the commonly used starting value, not a magic number.
- **`runCatching` is not used around suspend calls**: it catches `CancellationException`, which breaks structured cancellation, and it makes it easy to drop the failure entirely (R-046). Catch the specific exceptions you can handle and rethrow cancellation.
- **One-off events are modelled as state** (`refreshError` + `onRefreshErrorShown()`), not as a `Channel` or `SharedFlow`. An event emitted while the UI is stopped can be lost; state is re-read after the UI returns and acknowledged explicitly.
- **`SavedStateHandle.getStateFlow`** restores the search query after process death at no extra cost.

```kotlin
// feature/orders/OrdersScreen.kt
@Composable
fun OrdersRoute(
    onOrderClick: (String) -> Unit,
    viewModel: OrdersViewModel = hiltViewModel(),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    OrdersScreen(state = state, onRefresh = viewModel::refresh, onOrderClick = onOrderClick)
}

@Composable
fun OrdersScreen(
    state: OrdersUiState,
    onRefresh: () -> Unit,
    onOrderClick: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    when (state) {
        OrdersUiState.Loading -> Box(modifier.fillMaxSize(), Alignment.Center) { CircularProgressIndicator() }
        is OrdersUiState.Error -> ErrorRetryView(message = state.message, onRetry = onRefresh)
        is OrdersUiState.Success -> LazyColumn(modifier = modifier.fillMaxSize()) {
            // Always supply stable `key` and `contentType` for smooth 120fps recycling
            items(items = state.orders, key = { it.id }, contentType = { "order_row" }) { order ->
                OrderRow(order = order, onClick = { onOrderClick(order.id) })
            }
        }
    }
}
```

The `Route`/`Screen` split is deliberate: `OrdersRoute` is the only composable that knows about the ViewModel; `OrdersScreen` takes plain state and lambdas, so it can be previewed, screenshot-tested, and UI-tested without Hilt.

### 3.1 Recomposition and stability rules

Compose skips a composable when all its parameters are *equal to last time*. How equality is checked depends on stability:

| Parameter type | With strong skipping (default in the Kotlin 2.x Compose compiler) | Consequence |
|---|---|---|
| Stable (`String`, primitives, `@Immutable`/`@Stable` classes, data classes of stable `val`s in a Compose-compiled module) | Compared with `equals()` | Skips when content is equal |
| Unstable (`List`, `Map`, classes with `var`, classes from modules not compiled by the Compose compiler) | Compared by instance identity (`===`) | Skips only when it is the same object; a new-but-equal list recomposes |
| Lambdas | Automatically remembered, keyed on their captures | A lambda capturing an unstable, changing value still changes |

Practical rules:
- Expose `ImmutableList` / `PersistentList` (`kotlinx.collections.immutable`) in UI state. A `List<T>` rebuilt by `map` on every emission is a new instance and recomposes every reader even when contents are identical.
- Domain models living in a pure-Kotlin module are unstable to the compiler. Either mark them in a stability configuration file or map them to UI models in the feature module.
- Do not sprinkle `@Stable` to silence the compiler: it is a promise that `equals` is consistent and that changes are notified through snapshot state. Breaking the promise yields UI that does not update.
- Read state as late and as low as possible. A value read in a parent's body recomposes the parent; the same value passed as a lambda (`() -> Float`) and read in a child's layout or draw phase recomposes nothing.

```kotlin
// build-logic or module build.gradle.kts — compiler reports + external stability declarations
composeCompiler {
    reportsDestination = layout.buildDirectory.dir("compose_compiler")
    metricsDestination = layout.buildDirectory.dir("compose_compiler")
    stabilityConfigurationFiles.add(rootProject.layout.projectDirectory.file("compose_stability.conf"))
}
```

```kotlin
// Deferring reads: scroll-driven header that never recomposes while scrolling
@Composable
fun CollapsingHeader(listState: LazyListState, modifier: Modifier = Modifier) {
    val showElevation by remember {
        derivedStateOf { listState.firstVisibleItemIndex > 0 } // changes rarely, though offset changes every frame
    }
    Surface(
        shadowElevation = if (showElevation) 4.dp else 0.dp,
        modifier = modifier.graphicsLayer {
            // Read in the draw phase: no recomposition, no relayout
            alpha = 1f - (listState.firstVisibleItemScrollOffset / 600f).coerceIn(0f, 0.4f)
        },
    ) { Text("Orders", style = MaterialTheme.typography.titleLarge) }
}
```

`derivedStateOf` is for converting a frequently changing state into a rarely changing one. Wrapping a cheap expression whose inputs change at the same rate as its output only adds overhead.

### 3.2 Side-effect APIs

| Need | API | Key rule |
|---|---|---|
| Run a suspend function when something enters composition or a key changes | `LaunchedEffect(key)` | Cancelled and relaunched when the key changes; never use `Unit` if the block reads a changing parameter |
| Launch from a click handler | `rememberCoroutineScope()` | Scope is cancelled when the composable leaves composition; business work still belongs in the ViewModel |
| Register/unregister a listener | `DisposableEffect(key) { onDispose { } }` | Always unregister in `onDispose` |
| Use the latest lambda inside a long-lived effect | `rememberUpdatedState(value)` | Avoids restarting the effect |
| Turn Compose state into a Flow | `snapshotFlow { }` | Combine with `distinctUntilChanged` / `debounce` for analytics on scroll |

---

## 4. End-to-End Persistence (Room SSOT), Networking & Hilt DI

```kotlin
// data/local/OrderEntity.kt — Room is the Single Source of Truth (SSOT)
@Entity(
    tableName = "orders",
    indices = [Index(value = ["updated_at_epoch_ms"])],
)
data class OrderEntity(
    @PrimaryKey val id: String,
    val reference: String,
    val totalCents: Long,
    @ColumnInfo(name = "updated_at_epoch_ms") val updatedAtEpochMs: Long,
)

@Dao
interface OrderDao {
    @Query("SELECT * FROM orders ORDER BY updated_at_epoch_ms DESC")
    fun observeAll(): Flow<List<OrderEntity>>

    @Query(
        "SELECT * FROM orders WHERE reference LIKE '%' || :query || '%' ORDER BY updated_at_epoch_ms DESC",
    )
    fun observeMatching(query: String): Flow<List<OrderEntity>>

    @Upsert
    suspend fun upsertAll(items: List<OrderEntity>)

    @Query("DELETE FROM orders WHERE id NOT IN (:keepIds)")
    suspend fun deleteAllExcept(keepIds: List<String>)
}

// data/repository/OfflineFirstOrderRepository.kt
class OfflineFirstOrderRepository @Inject constructor(
    private val database: AppDatabase,
    private val dao: OrderDao,
    private val api: OrdersRemoteDataSource,
    @IoDispatcher private val ioDispatcher: CoroutineDispatcher,
) : OrderRepository {

    override fun observeOrders(query: String): Flow<List<OrderItem>> =
        (if (query.isBlank()) dao.observeAll() else dao.observeMatching(query))
            .map { entities -> entities.map(OrderEntity::toDomain) }
            .flowOn(ioDispatcher)

    override suspend fun syncFromRemote() = withContext(ioDispatcher) {
        val remoteDtos = api.fetchOrders()
        database.withTransaction {
            dao.upsertAll(remoteDtos.map(OrderDto::toEntity))
            dao.deleteAllExcept(remoteDtos.map(OrderDto::id))
        }
    }
}
```

The UI only ever observes Room. The network writes into Room; it never feeds the UI directly. That single path is what makes offline mode, refresh, and background sync behave identically. The replace-set sync above is valid for a small, fully fetched collection (SQLite also limits the number of bound parameters in an `IN` clause); for large or paginated data use a server change feed with tombstones.

### 4.1 Room schema migrations

```kotlin
// core/database/AppDatabase.kt
@Database(
    entities = [OrderEntity::class],
    version = 3,
    exportSchema = true,
    autoMigrations = [AutoMigration(from = 1, to = 2)], // additive change: new nullable column
)
abstract class AppDatabase : RoomDatabase() {
    abstract fun orderDao(): OrderDao

    companion object {
        val MIGRATION_2_3 = object : Migration(2, 3) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE orders ADD COLUMN status TEXT NOT NULL DEFAULT 'open'")
                db.execSQL("CREATE INDEX IF NOT EXISTS index_orders_status ON orders(status)")
            }
        }
    }
}

// core/database/src/androidTest/.../MigrationTest.kt
@RunWith(AndroidJUnit4::class)
class MigrationTest {
    @get:Rule
    val helper = MigrationTestHelper(
        InstrumentationRegistry.getInstrumentation(),
        AppDatabase::class.java,
    )

    @Test
    fun migrate2To3_preservesRowsAndDefaultsStatus() {
        helper.createDatabase("migration-test", 2).use { db ->
            db.execSQL(
                "INSERT INTO orders (id, reference, totalCents, updated_at_epoch_ms) VALUES ('o1', 'ORD-1', 2500, 1)",
            )
        }
        helper.runMigrationsAndValidate("migration-test", 3, true, AppDatabase.MIGRATION_2_3).use { db ->
            db.query("SELECT status FROM orders WHERE id = 'o1'").use { cursor ->
                assertTrue(cursor.moveToFirst())
                assertEquals("open", cursor.getString(0))
            }
        }
    }
}
```

- Commit the exported schema JSON files (`room { schemaDirectory("$projectDir/schemas") }` with the Room Gradle plugin). They are the input for auto-migrations and migration tests; without them neither works.
- Auto-migrations handle additive changes; renames and deletes need an `AutoMigrationSpec`, and data transformations need a manual `Migration`.
- `fallbackToDestructiveMigration` deletes user data on any missed migration. It is acceptable only for a pure cache database that can be fully refetched, and that choice should be stated in code review.
- Users skip versions. Test the full chain from the oldest version still in the field to the newest, not only N-1 → N.

### 4.2 Hilt wiring

```kotlin
// core/common/Dispatchers.kt
@Qualifier @Retention(AnnotationRetention.BINARY) annotation class IoDispatcher
@Qualifier @Retention(AnnotationRetention.BINARY) annotation class DefaultDispatcher
@Qualifier @Retention(AnnotationRetention.BINARY) annotation class ApplicationScope

@Module
@InstallIn(SingletonComponent::class)
object CoroutineModule {
    @Provides @IoDispatcher fun ioDispatcher(): CoroutineDispatcher = Dispatchers.IO
    @Provides @DefaultDispatcher fun defaultDispatcher(): CoroutineDispatcher = Dispatchers.Default

    @Provides @Singleton @ApplicationScope
    fun applicationScope(@DefaultDispatcher dispatcher: CoroutineDispatcher): CoroutineScope =
        CoroutineScope(SupervisorJob() + dispatcher)
}

@Module
@InstallIn(SingletonComponent::class)
object DatabaseModule {
    @Provides @Singleton
    fun database(@ApplicationContext context: Context): AppDatabase =
        Room.databaseBuilder(context, AppDatabase::class.java, "app.db")
            .addMigrations(AppDatabase.MIGRATION_2_3)
            .build()

    @Provides fun orderDao(database: AppDatabase): OrderDao = database.orderDao()
}

@Module
@InstallIn(SingletonComponent::class)
abstract class RepositoryModule {
    @Binds @Singleton
    abstract fun orderRepository(impl: OfflineFirstOrderRepository): OrderRepository
}
```

- Inject dispatchers; never reference `Dispatchers.IO` inside a class. Tests then substitute a test dispatcher and run deterministically.
- The injected `@ApplicationScope` replaces `GlobalScope` for work that must outlive a screen (finishing a write after the user navigates away). It is still cancelled with the process — durable work belongs in WorkManager.
- Scope sparingly. `@Singleton` on everything turns the graph into global state; stateless classes need no scope.
- Use `@Binds` for interface bindings (no generated factory body) and `@Provides` only for types you do not own.

### Type-Safe Navigation (Navigation Compose 2.8+) & Background Sync

```kotlin
// navigation/AppRoutes.kt
@Serializable data object OrdersRouteKey
@Serializable data class OrderDetailRouteKey(val orderId: String)

// Background durable sync survives process death and network drops
@HiltWorker
class OrderSyncWorker @AssistedInject constructor(
    @Assisted context: Context,
    @Assisted params: WorkerParameters,
    private val repository: OrderRepository,
) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = try {
        repository.syncFromRemote()
        Result.success()
    } catch (ce: CancellationException) {
        throw ce
    } catch (_: IOException) {
        if (runAttemptCount < MAX_ATTEMPTS) Result.retry() else Result.failure()
    }

    companion object {
        private const val MAX_ATTEMPTS = 5
        private const val UNIQUE_NAME = "order-sync"

        fun schedule(workManager: WorkManager) {
            val request = PeriodicWorkRequestBuilder<OrderSyncWorker>(6, TimeUnit.HOURS)
                .setConstraints(
                    Constraints.Builder()
                        .setRequiredNetworkType(NetworkType.CONNECTED)
                        .setRequiresBatteryNotLow(true)
                        .build(),
                )
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
                .build()
            workManager.enqueueUniquePeriodicWork(UNIQUE_NAME, ExistingPeriodicWorkPolicy.KEEP, request)
        }
    }
}
```

```kotlin
// app/navigation/AppNavHost.kt
@Composable
fun AppNavHost(navController: NavHostController, modifier: Modifier = Modifier) {
    NavHost(navController = navController, startDestination = OrdersRouteKey, modifier = modifier) {
        composable<OrdersRouteKey> {
            OrdersRoute(onOrderClick = { id -> navController.navigate(OrderDetailRouteKey(id)) })
        }
        composable<OrderDetailRouteKey>(
            deepLinks = listOf(navDeepLink<OrderDetailRouteKey>(basePath = "https://shop.example.com/orders")),
        ) {
            OrderDetailRoute(onBack = navController::navigateUp)
        }
    }
}

// feature/orders/OrderDetailViewModel.kt
@HiltViewModel
class OrderDetailViewModel @Inject constructor(
    savedStateHandle: SavedStateHandle,
    repository: OrderRepository,
) : ViewModel() {
    private val route: OrderDetailRouteKey = savedStateHandle.toRoute()

    val order: StateFlow<OrderItem?> = repository.observeOrder(route.orderId)
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
}
```

Navigation rules:
- **Pass identifiers, not objects.** Route arguments are serialized into the back stack and saved state; pass an id and load the object from the repository. Large arguments risk `TransactionTooLargeException` and go stale.
- **Only `:app` (or a navigation module) holds the `NavController`.** Screens receive lambdas. A composable that takes a `NavController` cannot be previewed or tested in isolation.
- **Deep links are untrusted input.** The typed route gives you a `String`, not a valid order id; the ViewModel must handle "not found" and unauthorized results. Verified App Links additionally need `android:autoVerify="true"` on the intent filter and an `assetlinks.json` on the domain.
- A newer Navigation 3 library exposes the back stack as a plain snapshot list the app owns. Check its stability status before adopting it; the rules above apply to both.

WorkManager rules:
- Periodic work has a 15-minute minimum interval and runs *approximately* on schedule, subject to Doze and battery restrictions. The six-hour interval above is a starting point; choose it from how stale the data may be.
- Workers must be idempotent: the same work can run twice (retry after a crash between the side effect and `Result.success()`).
- Use unique work names so repeated scheduling on every app start does not pile up duplicates.
- For user-initiated work that must start immediately, use `setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)`; for exact alarms or long-running user-visible work, use the appropriate foreground-service type instead.
- `@HiltWorker` requires the `Application` to implement `Configuration.Provider` with the injected `HiltWorkerFactory`, and the default WorkManager initializer to be removed from the manifest.

### 4.3 DataStore for preferences

```kotlin
// core/datastore/UserPreferencesRepository.kt
private val Context.userPreferencesStore by preferencesDataStore(name = "user_preferences")

@Singleton
class UserPreferencesRepository @Inject constructor(@ApplicationContext context: Context) {
    private val store = context.userPreferencesStore

    val darkTheme: Flow<Boolean> = store.data
        .catch { e -> if (e is IOException) emit(emptyPreferences()) else throw e }
        .map { it[DARK_THEME] ?: false }

    suspend fun setDarkTheme(enabled: Boolean) {
        store.edit { it[DARK_THEME] = enabled }
    }

    private companion object {
        val DARK_THEME = booleanPreferencesKey("dark_theme")
    }
}
```

| Need | Use |
|---|---|
| A few flags and settings | Preferences DataStore |
| Typed settings object with schema evolution | Proto DataStore (or DataStore with a `kotlinx.serialization` serializer) |
| Queryable or relational data, lists | Room |
| Secrets | Keystore-wrapped encryption (§7.1), never plain DataStore or `SharedPreferences` |

Create exactly one `DataStore` instance per file per process (the property delegate at file top level ensures this); two instances on the same file throw or corrupt it. Never call `runBlocking { store.data.first() }` on the main thread — that is the ANR DataStore was designed to remove.

---

## 5. Build System: Version Catalogs, Convention Plugins, R8 & Baseline Profiles

### 5.1 Version catalog

```toml
# gradle/libs.versions.toml — versions are illustrative; verify current stable before pinning
[versions]
agp = "8.7.0"
kotlin = "2.1.0"
ksp = "2.1.0-1.0.29"
composeBom = "2024.12.01"
hilt = "2.52"
room = "2.6.1"
lifecycle = "2.8.7"

[libraries]
androidx-compose-bom = { group = "androidx.compose", name = "compose-bom", version.ref = "composeBom" }
androidx-compose-material3 = { group = "androidx.compose.material3", name = "material3" }
androidx-lifecycle-runtime-compose = { group = "androidx.lifecycle", name = "lifecycle-runtime-compose", version.ref = "lifecycle" }
hilt-android = { group = "com.google.dagger", name = "hilt-android", version.ref = "hilt" }
hilt-compiler = { group = "com.google.dagger", name = "hilt-compiler", version.ref = "hilt" }
room-runtime = { group = "androidx.room", name = "room-runtime", version.ref = "room" }
room-ktx = { group = "androidx.room", name = "room-ktx", version.ref = "room" }
room-compiler = { group = "androidx.room", name = "room-compiler", version.ref = "room" }

[plugins]
android-application = { id = "com.android.application", version.ref = "agp" }
android-library = { id = "com.android.library", version.ref = "agp" }
kotlin-android = { id = "org.jetbrains.kotlin.android", version.ref = "kotlin" }
kotlin-compose = { id = "org.jetbrains.kotlin.plugin.compose", version.ref = "kotlin" }
ksp = { id = "com.google.devtools.ksp", version.ref = "ksp" }
hilt = { id = "com.google.dagger.hilt.android", version.ref = "hilt" }
```

Use the Compose BOM so all Compose artifacts move together; individual Compose library versions then carry no `version.ref`. KSP versions are tied to the Kotlin version — upgrade them together. Use KSP, not kapt, for Room and Hilt where supported; kapt generates Java stubs and is markedly slower.

### 5.2 Convention plugin

```kotlin
// build-logic/convention/src/main/kotlin/AndroidFeatureConventionPlugin.kt
class AndroidFeatureConventionPlugin : Plugin<Project> {
    override fun apply(target: Project) = with(target) {
        val libs = extensions.getByType<VersionCatalogsExtension>().named("libs")

        pluginManager.apply("com.android.library")
        pluginManager.apply("org.jetbrains.kotlin.android")
        pluginManager.apply("org.jetbrains.kotlin.plugin.compose")
        pluginManager.apply("com.google.devtools.ksp")
        pluginManager.apply("com.google.dagger.hilt.android")

        extensions.configure<LibraryExtension> {
            compileSdk = 35
            defaultConfig { minSdk = 26 }
            buildFeatures { compose = true }
        }

        extensions.configure<KotlinAndroidProjectExtension> {
            compilerOptions {
                allWarningsAsErrors.set(true)
                freeCompilerArgs.add("-opt-in=kotlinx.coroutines.ExperimentalCoroutinesApi")
            }
        }

        dependencies {
            add("implementation", platform(libs.findLibrary("androidx-compose-bom").get()))
            add("implementation", libs.findLibrary("androidx-compose-material3").get())
            add("implementation", libs.findLibrary("androidx-lifecycle-runtime-compose").get())
            add("implementation", libs.findLibrary("hilt-android").get())
            add("ksp", libs.findLibrary("hilt-compiler").get())
        }
    }
}
```

A feature module's `build.gradle.kts` then shrinks to a plugin id, a namespace, and its own dependencies. Put shared configuration in convention plugins in an included `build-logic` build rather than in `subprojects {}` / `allprojects {}` blocks, which defeat configuration-on-demand and project isolation. The SDK levels shown are examples; take `compileSdk`/`targetSdk` from current Play requirements and `minSdk` from your user base.

### 5.3 Release build: R8

```kotlin
// app/build.gradle.kts
android {
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.getByName("release")
        }
    }
}
```

- R8 breaks code that is reached only by reflection. Libraries ship their own consumer rules; your own reflective code (serialization of classes by name, JNI entry points) needs explicit `-keep` rules. Keep rules narrow — `-keep class com.example.** { *; }` disables shrinking for the whole app.
- The release build is a different program from the debug build. Run the instrumented and E2E suites against a minified build before release; "works in debug" says nothing about R8.
- Upload `mapping.txt` for every release to the crash reporter in CI, or stack traces are unreadable.
- Signing keys and passwords come from CI secrets or a keystore outside the repository (R-064); use Play App Signing so the upload key can be rotated.

### 5.4 Baseline Profiles and startup measurement

Without a profile, code runs interpreted/JIT-compiled after install until the device compiles it in the background. A Baseline Profile lists the classes and methods on critical paths so they are compiled ahead of time at install.

```kotlin
// baselineprofile/src/main/kotlin/StartupBaselineProfile.kt
@RunWith(AndroidJUnit4::class)
class StartupBaselineProfile {
    @get:Rule val rule = BaselineProfileRule()

    @Test
    fun generate() = rule.collect(packageName = "com.example.shop", includeInStartupProfile = true) {
        pressHome()
        startActivityAndWait()
        device.wait(Until.hasObject(By.res("orders_list")), 5_000)
        device.findObject(By.res("orders_list")).fling(Direction.DOWN)
    }
}

// benchmark/src/main/kotlin/StartupBenchmark.kt
@RunWith(AndroidJUnit4::class)
class StartupBenchmark {
    @get:Rule val rule = MacrobenchmarkRule()

    @Test fun startupNoProfile() = measure(CompilationMode.None())
    @Test fun startupWithBaselineProfile() = measure(CompilationMode.Partial())

    private fun measure(mode: CompilationMode) = rule.measureRepeated(
        packageName = "com.example.shop",
        metrics = listOf(StartupTimingMetric(), FrameTimingMetric()),
        compilationMode = mode,
        startupMode = StartupMode.COLD,
        iterations = 10,
    ) {
        pressHome()
        startActivityAndWait()
    }
}
```

Generate profiles with the `androidx.baselineprofile` Gradle plugin on a release-like build, regenerate when startup or the main scroll path changes materially, and judge the result with the Macrobenchmark comparison above on a physical device — set your own startup budget from those measurements rather than adopting a number from elsewhere. `By.res("orders_list")` requires `Modifier.testTag("orders_list")` plus `testTagsAsResourceId = true` in the root semantics.

---

## 6. Coroutines & Flow: Structured Concurrency Rules

| Rule | Mechanism |
|---|---|
| Every coroutine has an owner scope | `viewModelScope` (screen logic), `lifecycleScope` (UI glue), injected application scope (must outlive screen), WorkManager (must outlive process). `GlobalScope` has no owner and no cancellation |
| Suspend functions are main-safe | The function that blocks is the one that switches dispatcher (`withContext(ioDispatcher)`); callers never need to know |
| Cancellation is cooperative | Long CPU loops call `ensureActive()`; blocking calls are wrapped in `runInterruptible`. Never catch `CancellationException` without rethrowing |
| Parallel decomposition is scoped | `coroutineScope { val a = async { }; val b = async { }; a.await() to b.await() }` — one failure cancels the sibling. Use `supervisorScope` only when children are independent |
| Collect in the UI only while visible | `collectAsStateWithLifecycle()` in Compose; `repeatOnLifecycle(Lifecycle.State.STARTED)` in non-Compose code |
| Expose `StateFlow`, keep `MutableStateFlow` private | Update with `update { it.copy(...) }` — atomic under concurrent writers, unlike `value = value.copy(...)` |
| Cold flows from the data layer, hot at the ViewModel | Repositories return cold `Flow`; the ViewModel converts once with `stateIn` |

```kotlin
// Non-Compose collection (e.g. an Activity bridging to a legacy View or system API)
lifecycleScope.launch {
    repeatOnLifecycle(Lifecycle.State.STARTED) {
        viewModel.uiState.collect { state -> render(state) }
    }
}
```

`collectAsState()` and a bare `lifecycleScope.launch { flow.collect { } }` keep collecting while the app is in the background: the upstream query stays active, wasting battery, and `WhileSubscribed` never triggers because the subscriber never leaves.

---

## 7. Security, Performance & Anti-Patterns

- **Language Foundation**: Pair with [`../../languages/kotlin.md`](../../languages/kotlin.md) for K2 strict nullability, structured concurrency, and `CancellationException` hygiene.
- **Strong Skipping Mode (Kotlin 2.0+)**: Enabled by default in the Compose Compiler plugin; still prefer immutable data models (`kotlinx.collections.immutable` / `@Immutable`) so equal content skips recomposition (§3.1).
- **Encrypted Credentials & Network Security**: Store auth tokens in Android Keystore-backed DataStore encrypted with Google Tink AEAD—never plaintext `SharedPreferences`. Enforce `network_security_config.xml` (`cleartextTrafficPermitted="false"`) and certificate pinning for sensitive financial APIs.
- **Compose Performance**: Avoid reading fast-changing scroll offsets inside Composition—defer reads to Layout/Draw phases via lambda modifiers (`Modifier.offset { ... }`, `drawBehind { ... }`). Always specify `key` and `contentType` on `LazyColumn`/`LazyRow`.
- **Release Optimization**: Enable R8 full mode (`isMinifyEnabled = true`, `isShrinkResources = true`), generate **Baseline Profiles** and verify the cold-start improvement with Macrobenchmark (§5.4), and upload ProGuard/R8 mapping files to Crashlytics/Sentry in CI.
- **Anti-Patterns**: Never use `GlobalScope.launch`, never pass a `ViewModel` down into reusable leaf Composables, never call `collectAsState()` instead of `collectAsStateWithLifecycle()` on Android, and never trigger side effects directly inside a Composable body (use `LaunchedEffect` / `DisposableEffect`).

### 7.1 Keystore-backed encryption

```kotlin
// core/security/TokenCipher.kt
@Singleton
class TokenCipher @Inject constructor() {
    private val keyStore = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }

    private fun key(): SecretKey {
        (keyStore.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
            .apply { init(spec) }
            .generateKey()
    }

    fun encrypt(plaintext: ByteArray): ByteArray {
        val cipher = Cipher.getInstance(TRANSFORMATION).apply { init(Cipher.ENCRYPT_MODE, key()) }
        return cipher.iv + cipher.doFinal(plaintext) // Keystore generates a fresh 12-byte IV per encryption
    }

    fun decrypt(blob: ByteArray): ByteArray {
        val iv = blob.copyOfRange(0, IV_BYTES)
        val cipher = Cipher.getInstance(TRANSFORMATION)
            .apply { init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(TAG_BITS, iv)) }
        return cipher.doFinal(blob, IV_BYTES, blob.size - IV_BYTES)
    }

    private companion object {
        const val ANDROID_KEYSTORE = "AndroidKeyStore"
        const val ALIAS = "auth_token_key_v1"
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val IV_BYTES = 12
        const val TAG_BITS = 128
    }
}
```

The key never leaves the Keystore (hardware-backed where the device supports it); only ciphertext is written to DataStore. Tink's `Aead` with an Android Keystore master key wraps the same mechanism with key rotation support and is the better choice when you need more than one key or algorithm agility. Handle `KeyPermanentlyInvalidatedException` and decryption failures by clearing the stored blob and forcing re-authentication — Keystore keys can be lost on restore to a new device or after some lock-screen changes. The older `EncryptedSharedPreferences` (`androidx.security:security-crypto`) has been deprecated; do not start new work on it.

### 7.2 Network security configuration

```xml
<!-- res/xml/network_security_config.xml, referenced by android:networkSecurityConfig in the manifest -->
<network-security-config>
    <base-config cleartextTrafficPermitted="false">
        <trust-anchors>
            <certificates src="system" />
        </trust-anchors>
    </base-config>
    <domain-config>
        <domain includeSubdomains="true">api.example.com</domain>
        <pin-set expiration="2027-06-30">
            <pin digest="SHA-256">PRIMARY_KEY_SPKI_HASH_BASE64=</pin>
            <pin digest="SHA-256">BACKUP_KEY_SPKI_HASH_BASE64=</pin>
        </pin-set>
    </domain-config>
    <debug-overrides>
        <trust-anchors>
            <certificates src="user" />
        </trust-anchors>
    </debug-overrides>
</network-security-config>
```

Pinning trades interception resistance for an operational risk: if both pinned keys are lost or rotated without an app update, the app cannot connect. Always ship a backup pin for a key held offline, set an `expiration` so a stale build degrades to normal CA validation instead of failing forever, and pin only when the threat model calls for it. `debug-overrides` applies only to debuggable builds, so proxy tools work in development without weakening release.

### 7.3 Security checklist items specific to Android

| Area | Rule |
|---|---|
| Components | `android:exported="false"` unless the component must be reachable; validate every `Intent` extra of exported components |
| PendingIntent | `FLAG_IMMUTABLE` unless mutation is required; explicit target component |
| Backups | Exclude token and key-dependent files via `android:dataExtractionRules`; restored ciphertext without its Keystore key is undecryptable |
| WebView | No `addJavascriptInterface` for untrusted content; `allowFileAccess = false`; load only https origins you control |
| Sensitive screens | `WindowManager.LayoutParams.FLAG_SECURE` on payment/credential screens |
| Logging | No tokens or personal data in Logcat; strip verbose logging from release |
| Device integrity | Play Integrity verdicts are verified on the server; client-side root checks are advisory |
| Secrets | API secrets do not belong in `BuildConfig` or resources — the APK is trivially unpacked. Keep them server-side |

### 7.4 Accessibility

```kotlin
@Composable
fun OrderRow(order: OrderItem, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier = modifier
            .fillMaxWidth()
            .clickable(onClickLabel = "Open order", role = Role.Button, onClick = onClick)
            .heightIn(min = 48.dp) // minimum touch target
            .padding(horizontal = 16.dp, vertical = 12.dp)
            .semantics(mergeDescendants = true) {
                stateDescription = order.statusLabel
            },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(order.reference, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
        Text(order.totalLabel)
        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = null) // decorative
    }
}
```

- Merge a row into one focusable node so TalkBack reads it as a single item with one action, instead of three stops.
- `contentDescription = null` for decorative icons; a meaningful description for icon-only buttons. A description that repeats adjacent text is noise.
- Text sizes in `sp`, containers that grow with content (`heightIn(min = …)`, not fixed `height`). Test at the largest font scale and display size; the system applies non-linear font scaling at large sizes.
- Mark section titles with `Modifier.semantics { heading() }`; announce asynchronous results with `liveRegion = LiveRegionMode.Polite`.
- Do not encode state by colour alone; meet contrast requirements for text and for meaningful icons.
- Verify with TalkBack and Switch Access on a device, and run Accessibility Scanner; automated checks find missing labels and small targets but not confusing reading order.

---

## 8. Testing

| Layer | Runs on | Tools | Covers |
|---|---|---|---|
| Unit (ViewModel, repository, mappers) | JVM | JUnit, `kotlinx-coroutines-test`, Turbine, hand-written fakes | State transitions, error mapping, sync logic |
| DAO & migration | Device/emulator or Robolectric | Room in-memory DB, `MigrationTestHelper` | SQL correctness, schema upgrades |
| Compose UI (stateless screens) | JVM via Robolectric or device | `createComposeRule`, semantics matchers | Rendering per state, callbacks, semantics |
| Screenshot | JVM | Roborazzi or Paparazzi, or the Compose Preview Screenshot Testing plugin | Visual regressions across themes, font scales, sizes |
| End-to-end | Device | Hilt test runner, UI Automator / Macrobenchmark | Critical journeys on a minified build |

Prefer fakes (a working in-memory implementation of the repository interface) over mocking frameworks: a fake exercises real Flow behaviour and survives refactors.

```kotlin
// feature/orders/src/test/.../OrdersViewModelTest.kt
class MainDispatcherRule(
    val dispatcher: TestDispatcher = StandardTestDispatcher(),
) : TestWatcher() {
    override fun starting(description: Description) = Dispatchers.setMain(dispatcher)
    override fun finished(description: Description) = Dispatchers.resetMain()
}

class OrdersViewModelTest {
    @get:Rule val mainDispatcherRule = MainDispatcherRule()

    private val repository = FakeOrderRepository()
    private fun viewModel() = OrdersViewModel(repository, SavedStateHandle())

    @Test
    fun `emits loading then orders from the database`() = runTest {
        viewModel().uiState.test {
            assertEquals(OrdersUiState.Loading, awaitItem())
            repository.emit(listOf(OrderItem(id = "o1", reference = "ORD-1", totalCents = 2500)))
            val success = awaitItem() as OrdersUiState.Success
            assertEquals(listOf("o1"), success.orders.map { it.id })
        }
    }

    @Test
    fun `refresh failure keeps cached orders and surfaces a message`() = runTest {
        repository.emit(listOf(OrderItem(id = "o1", reference = "ORD-1", totalCents = 2500)))
        repository.syncFailure = IOException("offline")
        val viewModel = viewModel()

        viewModel.uiState.test {
            skipItems(2) // Loading, then first Success
            viewModel.refresh()
            val states = buildList { repeat(2) { add(awaitItem() as OrdersUiState.Success) } }
            assertTrue(states.first().isRefreshing)
            assertNotNull(states.last().refreshError)
            assertEquals(1, states.last().orders.size)
        }
    }
}
```

```kotlin
// feature/orders/src/test/.../OrdersScreenTest.kt
@RunWith(AndroidJUnit4::class)
class OrdersScreenTest {
    @get:Rule val composeRule = createComposeRule()

    @Test
    fun errorState_showsRetry_andInvokesCallback() {
        var retried = false
        composeRule.setContent {
            AppTheme {
                OrdersScreen(
                    state = OrdersUiState.Error("Unable to load orders"),
                    onRefresh = { retried = true },
                    onOrderClick = {},
                )
            }
        }

        composeRule.onNodeWithText("Unable to load orders").assertIsDisplayed()
        composeRule.onNodeWithText("Retry").assertHasClickAction().performClick()
        assertTrue(retried)
    }
}
```

Testing rules:
- `runTest` skips delays using virtual time; a `StateFlow` built with `WhileSubscribed` only starts its upstream while something collects, which is why the tests collect with Turbine instead of reading `.value`.
- Find nodes by text, content description, or role first; `testTag` is for nodes with no user-visible identity. A node you cannot find by semantics is one TalkBack users cannot find either.
- Screenshot-test the stateless `Screen` composables across the matrix that actually breaks layouts: light/dark, largest font scale, a narrow phone and a tablet width, and a right-to-left locale. Review golden-image diffs like code.
- CI gate: `./gradlew lint testDebugUnitTest` on every PR; instrumented and macrobenchmark suites on a managed-device or device-farm job where their runtime is acceptable.

---

## 9. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure mode | Fix |
|---|---|---|
| `GlobalScope.launch` | Work leaks past its owner, is never cancelled, and cannot be tested | Owner scope: `viewModelScope`, injected application scope, or WorkManager |
| `collectAsState()` / bare `lifecycleScope.launch { collect }` | Upstream stays active in the background | `collectAsStateWithLifecycle()` / `repeatOnLifecycle` |
| `runCatching { suspendCall() }` or `catch (e: Exception)` without rethrowing cancellation | Cancelled coroutines keep running; failures vanish | Catch specific types; rethrow `CancellationException` |
| Passing a `ViewModel` or `NavController` into leaf composables | Untestable, unpreviewable, hidden coupling | Pass state and lambdas |
| Side effect in a composable body (network call, analytics, navigation) | Runs on every recomposition | `LaunchedEffect` with correct keys, or handle in the ViewModel |
| `mutableStateOf` holding a mutable collection that is mutated in place | No recomposition — the reference did not change | Immutable collections replaced on change, or `mutableStateListOf` |
| `List<T>` in UI state rebuilt on every emission | Readers recompose on equal content | `ImmutableList`; map once in the ViewModel |
| `LazyColumn` without `key` | Item state and animations attach to positions; inserts recompose everything below | Stable `key` and `contentType` |
| Nested same-direction scrolling (`LazyColumn` inside `verticalScroll`) | Crash on infinite height constraints, or no virtualization | One lazy list with multiple item types |
| One-off events over `Channel`/`SharedFlow` | Events lost while UI is stopped | Model as state with explicit acknowledgement |
| Heavy work in `Application.onCreate` or eager singletons | Slow cold start for every launch, including background starts | Lazy injection, App Startup library, defer to first use |
| `fallbackToDestructiveMigration` on user data | Silent data loss on upgrade | Exported schemas, migrations, migration tests |
| Object arguments in navigation routes | Stale data, transaction-size crashes | Pass ids |
| Network result returned straight to the UI alongside Room | Two sources of truth disagree offline | Network writes to Room; UI observes Room only |
| Testing only the debug build | R8 removes reflectively used code in release | Run E2E against the minified build |

---

## 10. Verification Checklist

- [ ] Kotlin 2.x Gradle Kotlin DSL (`build.gradle.kts`) with Version Catalog (`libs.versions.toml`) and strict warnings enabled.
- [ ] All flows collected via `collectAsStateWithLifecycle()` with `WhileSubscribed(5_000)` and zero `CancellationException` swallowing.
- [ ] Room acts as Single Source of Truth with WorkManager for durable offline sync.
- [ ] Every `LazyColumn`/`LazyRow` provides stable `key` and `contentType`.
- [ ] Zero plaintext secrets in `SharedPreferences`; `cleartextTrafficPermitted="false"` verified in `network_security_config.xml`.
- [ ] R8 minification + Baseline Profiles verified on release build; `./gradlew testDebugUnitTest connectedAndroidTest lint` exits `0`.
- [ ] UI state uses immutable collections; Compose compiler reports reviewed for unexpectedly unstable parameters on hot screens.
- [ ] Screen-level composables are stateless (`Route`/`Screen` split) and covered by Compose UI and screenshot tests.
- [ ] Room schemas exported and committed; every migration has a `MigrationTestHelper` test; no destructive fallback on user data.
- [ ] Dispatchers and application scope are injected; no `GlobalScope`, no `runBlocking` on the main thread.
- [ ] Workers are idempotent, uniquely named, and constrained; periodic intervals justified by data-staleness needs.
- [ ] Exported components, `PendingIntent` flags, backup rules, and pin expiration/backup pins reviewed.
- [ ] TalkBack pass completed on critical flows; layouts verified at maximum font scale and in RTL.
- [ ] Startup measured with Macrobenchmark on a physical device, with and without the Baseline Profile.

<!-- devskill:eof path=frameworks/mobile/android-kotlin-compose.md read-check=827712 -->
