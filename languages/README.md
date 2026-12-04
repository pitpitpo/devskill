# 💻 Language Mastery Guides (`languages/`)

This directory provides evergreen, idiomatic conventions, strict type standards, concurrency models, memory safety guidelines, security defenses, and verification checklists across 13 major production programming languages.

> **Version Policy (`R-281`, `R-282`)**: Guides teach timeless idioms and modern language capabilities. Any version numbers mentioned inside examples are historical capability knowledge—never assume they are the latest release. Always check the project's toolchain manifest first, or verify the current official stable/LTS release.

## Language Standards

- [`typescript.md`](typescript.md): Strict TypeScript compiler discipline, nominal branding, exhaustive narrowing, boundary schema validation (Zod/Valibot), and monorepo hygiene.
- [`python.md`](python.md): Modern strictly typed Python, `mypy --strict`, `uv`, Ruff linter/formatter, safe string/template handling, and AsyncIO structured concurrency.
- [`golang.md`](golang.md): Idiomatic Go, GMP scheduler internals, deterministic goroutine lifetimes, `context.Context` propagation, `%w` error chains, and race-clean testing.
- [`rust.md`](rust.md): Modern Rust, ownership & lifetimes, zero-cost abstractions, `Result`/`Option` (`thiserror`/`anyhow`), async Tokio runtime, `clippy`, and memory-safe concurrency.
- [`java.md`](java.md): Modern LTS Java, Records, Sealed Classes, Pattern Matching, Virtual Threads, Structured Concurrency, and native-image readiness.
- [`csharp.md`](csharp.md): Modern C# & .NET, strict Nullable Reference Types, `Span<T>`/`Memory<T>`, Primary Constructors, bounded `Channel<T>`, `IAsyncEnumerable`, source-generated JSON/logging, and NativeAOT.
- [`kotlin.md`](kotlin.md): Modern Kotlin, Structured Concurrency, `Flow`/`StateFlow`, `CancellationException` hygiene, inline value classes, Sealed Interfaces, KMP, Detekt, and Turbine testing.
- [`swift.md`](swift.md): Strict-concurrency Swift (`Sendable`, `actor` reentrancy safety, `@MainActor`), Typed Throws, `TaskGroup`, noncopyable ownership, ARC hygiene, and Swift Testing.
- [`dart.md`](dart.md): Sound-null-safe Dart, `sealed class` exhaustive pattern matching, Records, Class Modifiers, `extension type` wrappers, `Isolate.run`, and strict static analysis.
- [`php.md`](php.md): Strictly typed PHP (`declare(strict_types=1)`), `readonly` DTOs, property hooks & asymmetric visibility, Backed Enums, PDO parameterization, worker-safe statelessness, static analysis (PHPStan/Psalm), and Pest/PHPUnit.
- [`ruby.md`](ruby.md): Modern Ruby, pattern matching, value objects, concurrency model, typing options, and security pitfalls.
- [`elixir.md`](elixir.md): BEAM processes, OTP supervision, tagged-tuple errors, ExUnit, and atom/mailbox hazards.
- [`c-cpp.md`](c-cpp.md): Modern ISO C & C++, RAII lifetimes, `std::span`/`std::expected`, lock-free/atomic concurrency, AddressSanitizer/UBSan, and systems memory safety.
- [`sql.md`](sql.md): ANSI SQL, CTEs, Window functions, index-friendly SARGable predicates, keyset pagination, and ACID transaction isolation & locking.
- [`shell-bash.md`](shell-bash.md): Strict Bash (`set -Eeuo pipefail`) & portable POSIX `sh`, safe quoting & array expansion, `mktemp` + `trap` cleanup, atomic writes, command injection defense, `shellcheck`, `shfmt`, and `bats-core`.

<!-- devskill:eof path=languages/README.md read-check=9dcab4 -->
