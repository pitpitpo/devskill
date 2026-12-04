# 🔷 C# Production Standard (`csharp.md`)

> **Capability Focus**: Modern C# & .NET LTS (Nullable Reference Types, `Span<T>`, Primary Constructors, Collection Expressions, `Channel<T>`, Source Generators, NativeAOT)  
> **Version Policy**: Evergreen guide — resolve `<TargetFramework>` from the repo's `.csproj` / `global.json` or verify the latest official .NET LTS release (`R-281`, `R-282`).  
> **Tooling Stack**: `dotnet build -warnaserror`, Roslyn Analyzers (`AnalysisLevel=latest-recommended`), `dotnet test`, `BenchmarkDotNet`, `dotnet-trace`  
> **Classification**: Enterprise Cloud Services, High-Throughput APIs, Distributed Systems & Cross-Platform Apps  
> **Applicability**: Backend Engineers, Distributed Systems Architects, .NET Platform Developers  
> **Prerequisites**: CLR Managed Heap & Generational GC, `async`/`await` State Machines, Value vs. Reference Types, LINQ Deferred Execution  

---

## 1. Title, Metadata & Scope

Modern C# (13/14) on .NET 9/10 LTS combines high-level ergonomic syntax with low-level zero-allocation systems primitives (`Span<T>`, `Memory<T>`, `ReadOnlySequence<T>`, `System.Threading.Channels`, NativeAOT). Despite its strong type system, enterprise C# codebases routinely suffer from five recurring production failures:
1. **Sync-over-Async Deadlocks & ThreadPool Starvation**: Calling `.Result` or `.Wait()` on asynchronous `Task` operations exhausts the CLR ThreadPool under load and stalls HTTP/gRPC pipelines.
2. **Null Reference Dereferences**: Disabling `<Nullable>enable</Nullable>` or suppressing compiler warnings with the null-forgiving operator (`!`) reintroduces runtime `NullReferenceException` crashes.
3. **Unbounded Allocations & LOH Fragmentation**: Allocating large arrays (`>= 85,000` bytes) per request, materializing unbounded `IEnumerable<T>` chains, or boxing value types triggers Gen 2 / Large Object Heap (LOH) GC pauses.
4. **Missing Cancellation Propagation**: Ignoring `CancellationToken` on database queries, `HttpClient` calls, and background loops leaks resources after clients disconnect.
5. **Socket Exhaustion & Disposal Leaks**: Instantiating `new HttpClient()` per request exhausts OS ephemeral ports (`TIME_WAIT`), and omitting `await using` / `using` leaks unmanaged handles and DB connections.

This standard defines the end-to-end production discipline for writing strict, allocation-conscious, race-free C# 13/14 services on .NET 9/10. For ASP.NET Core & EF Core framework patterns, pair this guide with [`../frameworks/backend/dotnet-aspnet.md`](../frameworks/backend/dotnet-aspnet.md).

---

## 2. Core Philosophy & Golden Rules

> **"Make Illegal States Unrepresentable at Compile Time, Propagate Cancellation Everywhere, Never Block the ThreadPool, and Measure Allocations on Hot Paths."**

1. **Zero Warnings, Strict Nullability**: Every `.csproj` / `Directory.Build.props` MUST enable `<Nullable>enable</Nullable>`, `<TreatWarningsAsErrors>true</TreatWarningsAsErrors>`, and `<AnalysisLevel>latest-recommended</AnalysisLevel>`. Ban casual `!` null-forgiving operators outside test fixtures.
2. **Async All the Way Down**: Never call `.Result`, `.Wait()`, or `.GetAwaiter().GetResult()` inside request handlers or library code. Never use `async void` except for UI event handlers where required by the framework signature.
3. **Propagate `CancellationToken` Everywhere**: Every async I/O method MUST accept `CancellationToken ct = default` as its last parameter and forward it to every downstream async call.
4. **Zero-Allocation Hot Paths**: Use `Span<T>` / `ReadOnlySpan<T>`, `ArrayPool<T>.Shared`, `ValueTask<T>` (when synchronously completing most of the time), and `sealed` classes to enable JIT devirtualization.
5. **Immutable Domain Records & Explicit Errors**: Model DTOs, commands, and value objects as `sealed record` or `readonly record struct`. Avoid using exceptions for routine business control flow—return discriminated `Result<T, TError>` types.

---

## 3. Architecture & CLR Runtime Internals

Understanding the .NET CLR memory and execution pipeline prevents latency tail spikes under high concurrency:

```
              .NET CLR Execution & Memory Pipeline
┌─────────────────────────────────────────────────────────────┐
│  Managed ThreadPool (Hill-Climbing Work-Stealing Queues)    │
│   ├─ Async State Machine (IAsyncStateMachine struct)        │
│   ├─ IO Completion Ports (IOCP) / epoll / kqueue            │
│   └─ Never block worker threads on I/O (.Result / .Wait())  │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  Generational Garbage Collector (DATAS / Server GC)         │
│   ├─ Stack / Ref Structs: Span<T>, ReadOnlySpan<T> (0 GC)   │
│   ├─ Gen 0 (Ephemeral, fast bump-pointer allocation)        │
│   ├─ Gen 1 (Buffer between short-lived & long-lived)        │
│   ├─ Gen 2 (Full GC, expensive — keep steady-state lean)    │
│   ├─ LOH (>= 85 KB objects, non-compacted by default)       │
│   └─ POH (Pinned Object Heap — native interop buffers)      │
└─────────────────────────────────────────────────────────────┘
```

### Compiler & Project Baseline (`Directory.Build.props`)

Enforce invariants repository-wide via a root `Directory.Build.props`:

```xml
<Project>
  <PropertyGroup>
    <TargetFramework>net9.0</TargetFramework>
    <LangVersion>latest</LangVersion>
    <Nullable>enable</Nullable>
    <ImplicitUsings>enable</ImplicitUsings>
    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>
    <AnalysisLevel>latest-recommended</AnalysisLevel>
    <EnforceCodeStyleInBuild>true</EnforceCodeStyleInBuild>
    <Deterministic>true</Deterministic>
    <InvariantGlobalization>false</InvariantGlobalization>
  </PropertyGroup>
</Project>
```

---

## 4. Concrete Production Code & Patterns

### 4.1 Immutable Value Objects, Primary Constructors & Result Pattern

```csharp
// BAD: Mutable DTOs, nullables unchecked, exceptions for control flow
public class TransferRequest
{
    public string FromAccount { get; set; } // CS8618 nullable hazard
    public decimal Amount { get; set; }
}

// GOOD: Strongly typed value objects, sealed records, explicit Result<T>
namespace Ledger.Domain;

public readonly record struct AccountId(Guid Value)
{
    public static AccountId New() => new(Guid.CreateVersion7());
}

public readonly record struct Money
{
    public decimal Amount { get; }
    public string Currency { get; }

    private Money(decimal amount, string currency)
    {
        Amount = amount;
        Currency = currency;
    }

    public static Result<Money> Create(decimal amount, string currency)
    {
        if (amount <= 0m)
            return Result<Money>.Failure("money.invalid_amount", "Amount must be positive.");
        if (string.IsNullOrWhiteSpace(currency) || currency.Length != 3)
            return Result<Money>.Failure("money.invalid_currency", "Currency must be 3-letter ISO-4217.");

        return Result<Money>.Success(new Money(decimal.Round(amount, 4, MidpointRounding.ToEven), currency.ToUpperInvariant()));
    }
}

public sealed record Result<T>
{
    public bool IsSuccess { get; }
    public T? Value { get; }
    public string? ErrorCode { get; }
    public string? ErrorMessage { get; }

    private Result(bool isSuccess, T? value, string? errorCode, string? errorMessage) =>
        (IsSuccess, Value, ErrorCode, ErrorMessage) = (isSuccess, value, errorCode, errorMessage);

    public static Result<T> Success(T value) => new(true, value, null, null);
    public static Result<T> Failure(string code, string message) => new(false, default, code, message);
}
```

### 4.2 Bounded Producer-Consumer Pipelines with `Channel<T>` & `IAsyncEnumerable<T>`

```csharp
using System.Runtime.CompilerServices;
using System.Threading.Channels;

namespace Ledger.Workers;

public sealed class EventIngestionPipeline(
    IEventSink sink,
    ILogger<EventIngestionPipeline> logger)
{
    // Bounded channel applies deterministic backpressure instead of OOMing the heap
    private readonly Channel<DomainEvent> _channel = Channel.CreateBounded<DomainEvent>(
        new BoundedChannelOptions(capacity: 4_096)
        {
            FullMode = BoundedChannelFullMode.Wait,
            SingleReader = true,
            SingleWriter = false
        });

    public ValueTask EnqueueAsync(DomainEvent evt, CancellationToken ct) =>
        _channel.Writer.WriteAsync(evt, ct);

    public void Complete() => _channel.Writer.TryComplete();

    public async Task ProcessAsync(CancellationToken ct)
    {
        var batch = new List<DomainEvent>(capacity: 128);

        await foreach (var item in ReadBatchesAsync(_channel.Reader, batch, 128, ct))
        {
            await sink.PersistBatchAsync(item, ct).ConfigureAwait(false);
            logger.LogInformation("Persisted batch of {Count} events", item.Count);
        }
    }

    private static async IAsyncEnumerable<IReadOnlyList<DomainEvent>> ReadBatchesAsync(
        ChannelReader<DomainEvent> reader,
        List<DomainEvent> buffer,
        int maxBatchSize,
        [EnumeratorCancellation] CancellationToken ct)
    {
        while (await reader.WaitToReadAsync(ct).ConfigureAwait(false))
        {
            buffer.Clear();
            while (buffer.Count < maxBatchSize && reader.TryRead(out var evt))
            {
                buffer.Add(evt);
            }

            if (buffer.Count > 0)
                yield return buffer;
        }
    }
}
```

### 4.3 Zero-Allocation Parsing with `ReadOnlySpan<char>` & `SearchValues<char>`

```csharp
using System.Buffers;

namespace Ledger.Parsing;

public static class ReferenceCodeParser
{
    // SIMD-accelerated lookup table in .NET 8/9+
    private static readonly SearchValues<char> AllowedChars =
        SearchValues.Create("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-");

    // Zero heap allocations — no string.Split(), no Regex backtracking
    public static bool TryParsePrefixAndSequence(
        ReadOnlySpan<char> input,
        out ReadOnlySpan<char> prefix,
        out long sequence)
    {
        prefix = default;
        sequence = 0;

        if (input.IsEmpty || input.Length > 32 || input.ContainsAnyExcept(AllowedChars))
            return false;

        int dashIndex = input.IndexOf('-');
        if (dashIndex <= 0 || dashIndex == input.Length - 1)
            return false;

        prefix = input[..dashIndex];
        return long.TryParse(input[(dashIndex + 1)..], out sequence) && sequence > 0;
    }
}
```

### 4.4 High-Performance Source-Generated JSON & Structured Logging (NativeAOT-Ready)

```csharp
using System.Text.Json.Serialization;

namespace Ledger.Contracts;

public sealed record PaymentAuthorizedEvent(
    Guid EventId,
    Guid TenantId,
    decimal Amount,
    string Currency,
    DateTimeOffset OccurredAtUtc);

// Zero runtime reflection: faster startup, lower memory, NativeAOT compatible
[JsonSourceGenerationOptions(
    PropertyNamingPolicy = JsonKnownNamingPolicy.CamelCase,
    DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull)]
[JsonSerializable(typeof(PaymentAuthorizedEvent))]
public sealed partial class LedgerJsonContext : JsonSerializerContext;

// Zero-allocation compile-time structured logging
public static partial class LedgerLog
{
    [LoggerMessage(
        EventId = 1001,
        Level = LogLevel.Information,
        Message = "Authorized payment {EventId} for tenant {TenantId} ({Amount} {Currency})")]
    public static partial void PaymentAuthorized(
        this ILogger logger,
        Guid eventId,
        Guid tenantId,
        decimal amount,
        string currency);
}
```

---

## 5. Security & Performance Considerations

- **Cryptography & Constant-Time Comparisons**: Use `System.Security.Cryptography.RandomNumberGenerator.GetBytes()` (never `System.Random` for tokens/nonces) and `CryptographicOperations.FixedTimeEquals()` for HMAC/signature checks. Never use `BinaryFormatter` (permanently removed/insecure RCE sink).
- **Regex ReDoS Prevention**: Prefer `[GeneratedRegex("...", RegexOptions.NonBacktracking, matchTimeoutMilliseconds: 250)]` on every regular expression parsing untrusted input.
- **SQL & Command Injection**: Always pass parameterized queries (`SqlParameter`, Dapper anonymous objects, or EF Core interpolated `FromSql`) and never interpolate user strings into `ProcessStartInfo.Arguments`—use `ProcessStartInfo.ArgumentList.Add(...)`.
- **`IHttpClientFactory` & Resilience**: Register typed `HttpClient` instances via `AddHttpClient<T>().AddStandardResilienceHandler()` (`Microsoft.Extensions.Http.Resilience`) for automatic connection pooling, DNS refresh, timeouts, retries with jitter, and circuit breaking.
- **JIT Devirtualization & Sealing**: Mark concrete non-inherited classes `sealed` so the RyuJIT compiler can devirtualize and inline virtual/interface dispatch on hot paths.
- **Testability with `TimeProvider`**: Inject .NET's built-in `TimeProvider` instead of calling `DateTimeOffset.UtcNow` directly, allowing deterministic `FakeTimeProvider` unit tests without `Task.Delay` flakiness.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| `task.Result` / `task.Wait()` | ThreadPool starvation & deadlocks | `await task` end-to-end |
| `async void Handler()` | Uncatchable exception crashes process | `async Task` with explicit error boundary |
| `new HttpClient()` per call | OS socket exhaustion (`TIME_WAIT`) | `IHttpClientFactory` or singleton `SocketsHttpHandler` |
| `catch (Exception ex) { throw ex; }` | Resets stack trace, hides root cause | Bare `throw;` or wrap with inner exception |
| `List<T>` inside `lock` with `await` | Compiler error / cross-thread lock corruption | `SemaphoreSlim` (`WaitAsync(ct)`) or `Channel<T>` |
| `IEnumerable<T>` multiple enumeration | Re-executes DB queries / pipelines silently | Materialize once to `IReadOnlyList<T>` or `ImmutableArray<T>` |
| `DateTime.Now` in backend logic | DST bugs and timezone corruption | `TimeProvider.GetUtcNow()` / `DateTimeOffset` |
| `string +=` inside loops | $O(N^2)$ heap allocations | `StringBuilder`, `string.Create`, or `DefaultInterpolatedStringHandler` |

---

## 7. Verification Checklist

- [ ] `<Nullable>enable</Nullable>` and `<TreatWarningsAsErrors>true</TreatWarningsAsErrors>` are enforced across all projects.
- [ ] Zero occurrences of `.Result`, `.Wait()`, `.GetAwaiter().GetResult()`, or `async void` in non-UI production code.
- [ ] Every async I/O method accepts and forwards `CancellationToken`.
- [ ] All `IDisposable` / `IAsyncDisposable` resources use `using` / `await using` declarations.
- [ ] JSON serialization uses `System.Text.Json` with `[JsonSerializable]` source generators on hot paths; zero `BinaryFormatter` usage.
- [ ] `dotnet build --configuration Release` passes with 0 warnings and 0 errors.
- [ ] `dotnet test --collect:"XPlat Code Coverage"` passes deterministically without wall-clock `Thread.Sleep` waits.
- [ ] `dotnet list package --vulnerable --include-transitive` reports zero unpatched Critical/High CVEs.

<!-- devskill:eof path=languages/csharp.md read-check=b2bb1c -->
