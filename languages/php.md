# 🐘 PHP Production Standard (`php.md`)

> **Capability Focus**: Modern Strictly Typed PHP (`declare(strict_types=1)`, Readonly Classes, Property Hooks, Asymmetric Visibility, Backed Enums, Fibers, Worker Safety)  
> **Version Policy**: Evergreen guide — resolve PHP & package constraints from `composer.json` / `composer.lock` or verify the current active supported PHP release (`R-281`, `R-282`).  
> **Tooling Stack**: Composer, PHPStan (Max Level) or Psalm, PHP-CS-Fixer / Pint, Pest / PHPUnit, OPcache + JIT, FrankenPHP / PHP-FPM  
> **Classification**: Enterprise Web Platforms, High-Throughput APIs, SaaS & E-Commerce Backends  
> **Applicability**: Backend Engineers, Laravel / Symfony Architects, Platform Engineers  
> **Prerequisites**: PHP Request Lifecycle (FPM vs. Worker Mode), PSR-4 Autoloading, PSR-7/15 HTTP Standards, PDO Prepared Statements  

---

## 1. Title, Metadata & Scope

Modern PHP 8.4/8.5 is a strictly typed, compiled-bytecode (OPcache) server language with `readonly` classes, property hooks, asymmetric visibility (`public private(set)`), backed enums, first-class callables, and high-concurrency worker runtimes (FrankenPHP, RoadRunner, Swoole). Production PHP incidents almost always stem from legacy untyped habits:
1. **Implicit Type Coercion Bugs**: Omitting `declare(strict_types=1)` or using loose equality (`==`, `in_array(..., false)`) causes silent type juggling (`"0e123" == "0e456"` in legacy code, `"12abc" == 12`).
2. **Untyped Associative Array Soup**: Passing `array` bags across service boundaries hides schema drift, defeats static analysis, and introduces undefined-key bugs.
3. **Classic Injection & Deserialization Vulnerabilities**: Interpolating SQL strings instead of PDO prepared statements, calling `unserialize()` on untrusted input (PHP Object Injection RCE), or passing user input to `exec()`/`shell_exec()`.
4. **Long-Lived Worker State Pollution**: When running under FrankenPHP/Octane/RoadRunner, storing request-scoped data in `static` properties leaks tenant data between HTTP requests.
5. **Missing Static Analysis**: Shipping PHP without PHPStan Level 9/Max lets null dereferences, dead branches, and mismatched types reach production.

This standard defines strict, modern PHP 8.4/8.5 engineering. Pair with [`../frameworks/backend/laravel.md`](../frameworks/backend/laravel.md) for Laravel 11/12 production architecture.

---

## 2. Core Philosophy & Golden Rules

> **"Strict Types on Line 2, Immutable Value Objects Over Untyped Arrays, Zero Loose Comparisons, and PHPStan Level 9+ Green in CI."**

1. **`declare(strict_types=1);` Mandatory**: Every single `.php` file MUST declare `declare(strict_types=1);` immediately after `<?php`.
2. **Strict Comparisons Only**: Always use `===`, `!==`, and `in_array($needle, $haystack, strict: true)`. Ban `==`, `!=`, and `empty()` on typed values.
3. **Typed DTOs, `readonly` Classes & Backed Enums**: Replace untyped associative arrays across service boundaries with `final readonly class` DTOs and backed `enum` types.
4. **Static Analysis Gate**: Enforce **PHPStan Level 9 (or `max`)** (or Psalm `errorLevel="1"`) with zero ignored baseline regressions in CI.
5. **Stateless Services for Worker Runtimes**: Design all services as immutable/stateless so code runs identically under PHP-FPM and long-lived worker runtimes (FrankenPHP / Octane) without cross-request tenant leakage.

---

## 3. Architecture & PHP 8.4+ Execution Runtimes

```
        PHP Execution Models: Classic FPM vs. Worker Mode
┌────────────────────────────────────────────────────────────────┐
│  Nginx / Caddy Edge (TLS 1.3, Static Assets, Rate Limits)      │
└──────────────┬────────────────────────────────┬────────────────┘
               │ Classic (Share-Nothing)        │ Persistent Worker (FrankenPHP / Octane)
               ▼                                ▼
┌──────────────────────────────┐  ┌──────────────────────────────┐
│  PHP-FPM Pool                │  │  In-Memory Worker Pool       │
│  ├─ OPcache bytecode cache   │  │  ├─ Bootstrapped ONCE        │
│  ├─ Fresh heap per request   │  │  ├─ Sub-5ms p99 latency      │
│  └─ Zero cross-req leak risk │  │  └─ RULE: Zero static state! │
└──────────────────────────────┘  └──────────────────────────────┘
```

### Production `php.ini` Hardening Essentials

```ini
expose_php = Off
display_errors = Off
display_startup_errors = Off
log_errors = On
error_reporting = E_ALL
zend.assertions = -1
opcache.enable = 1
opcache.validate_timestamps = 0   ; Immutable container deployments only
opcache.memory_consumption = 256
opcache.interned_strings_buffer = 32
opcache.max_accelerated_files = 20000
session.cookie_httponly = 1
session.cookie_secure = 1
session.cookie_samesite = Lax
```

---

## 4. Concrete Production Code & Patterns

### 4.1 PHP 8.4 Readonly Value Objects, Backed Enums & Asymmetric Visibility

```php
<?php

declare(strict_types=1);

namespace Acme\Billing\Domain;

use InvalidArgumentException;

enum Currency: string
{
    case USD = 'USD';
    case EUR = 'EUR';
    case GBP = 'GBP';
}

final readonly class Money
{
    public function __construct(
        public int $minorUnits,
        public Currency $currency,
    ) {
        if ($minorUnits < 0) {
            throw new InvalidArgumentException('Money minorUnits must be non-negative.');
        }
    }

    public function add(self $other): self
    {
        if ($this->currency !== $other->currency) {
            throw new InvalidArgumentException(
                sprintf('Currency mismatch: %s vs %s', $this->currency->value, $other->currency->value)
            );
        }

        return new self($this->minorUnits + $other->minorUnits, $this->currency);
    }
}

// PHP 8.4 Asymmetric Visibility + Property Hook
final class Invoice
{
    public private(set) string $status = 'draft';

    public bool $isPaid {
        get => $this->status === 'paid';
    }

    public function __construct(
        public readonly string $id,
        public readonly Money $total,
    ) {}

    public function markPaid(): void
    {
        if ($this->status !== 'draft') {
            throw new \DomainException("Cannot transition invoice {$this->id} from {$this->status} to paid.");
        }
        $this->status = 'paid';
    }
}
```

### 4.2 Safe Parameterized PDO Repository (Zero SQL Injection)

```php
<?php

declare(strict_types=1);

namespace Acme\Billing\Infrastructure;

use Acme\Billing\Domain\Currency;
use Acme\Billing\Domain\Money;
use PDO;

final readonly class PdoLedgerRepository
{
    public function __construct(private PDO $pdo) {}

    public function recordCredit(string $tenantId, string $entryId, Money $amount): void
    {
        // PDO::ATTR_EMULATE_PREPARES must be false on connection initialization
        $stmt = $this->pdo->prepare(
            'INSERT INTO ledger_entries (id, tenant_id, amount_minor, currency)
             VALUES (:id, :tenant_id, :amount_minor, :currency)'
        );

        $stmt->execute([
            ':id' => $entryId,
            ':tenant_id' => $tenantId,
            ':amount_minor' => $amount->minorUnits,
            ':currency' => $amount->currency->value,
        ]);
    }

    public function findBalanceMinor(string $tenantId, Currency $currency): int
    {
        $stmt = $this->pdo->prepare(
            'SELECT COALESCE(SUM(amount_minor), 0) AS total
             FROM ledger_entries
             WHERE tenant_id = :tenant_id AND currency = :currency'
        );

        $stmt->execute([
            ':tenant_id' => $tenantId,
            ':currency' => $currency->value,
        ]);

        /** @var int|string|false $total */
        $total = $stmt->fetchColumn();
        return $total === false ? 0 : (int) $total;
    }
}
```

### 4.3 Secure Cryptography, Constant-Time Verification & Strict JSON

```php
<?php

declare(strict_types=1);

namespace Acme\Security;

use JsonException;

final readonly class WebhookVerifier
{
    /**
     * @return array<string, mixed>
     * @throws JsonException
     */
    public function verifyAndDecode(string $rawBody, string $signatureHeader, string $secret): array
    {
        $expected = hash_hmac('sha256', $rawBody, $secret);
        if (!hash_equals($expected, $signatureHeader)) {
            throw new \RuntimeException('Invalid webhook HMAC signature.');
        }

        /** @var mixed $decoded */
        $decoded = json_decode($rawBody, associative: true, depth: 32, flags: JSON_THROW_ON_ERROR);
        if (!is_array($decoded)) {
            throw new \RuntimeException('Expected JSON object payload.');
        }

        /** @var array<string, mixed> $decoded */
        return $decoded;
    }

    public static function generateToken(int $bytes = 32): string
    {
        return bin2hex(random_bytes($bytes));
    }
}
```

---

## 5. Security & Performance Considerations

- **Banned Dangerous Sinks**: Never call `unserialize()` on untrusted data (use `json_decode(..., JSON_THROW_ON_ERROR)`), never use `eval()`, `extract($_POST)`, or unescaped `shell_exec()` (use `Symfony\Component\Process\Process` with array arguments).
- **Password Hashing**: Use `password_hash($password, PASSWORD_ARGON2ID)` and `password_verify()`, never `md5()`/`sha1()`/`sha256()`.
- **PDO Hardening**: Always configure `PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION`, `PDO::ATTR_EMULATE_PREPARES => false`, and `PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC`.
- **Composer Production Autoloader**: Build production images with `composer install --no-dev --optimize-autoloader --classmap-authoritative` to eliminate filesystem `stat()` calls per class load.
- **OPcache Preloading**: For high-traffic services, configure `opcache.preload` and keep `opcache.validate_timestamps = 0` in immutable container images.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| Omitting `declare(strict_types=1);` | Silent type coercion bugs | Add `declare(strict_types=1);` to every file |
| `==` / `!=` / `in_array($a, $b)` | Type juggling auth bypasses | `===` / `!==` / `in_array($a, $b, true)` |
| `unserialize($userInput)` | PHP Object Injection (RCE) | `json_decode(..., flags: JSON_THROW_ON_ERROR)` |
| `json_decode()` without `JSON_THROW_ON_ERROR` | Silently returns `null` on syntax error | Always pass `JSON_THROW_ON_ERROR` |
| Static mutable caches in worker mode | Cross-tenant data leak under Octane/FrankenPHP | Request-scoped DI or Redis/Valkey |
| `PDO::ATTR_EMULATE_PREPARES => true` | Edge-case SQLi & wrong integer types | `PDO::ATTR_EMULATE_PREPARES => false` |
| `rand()` / `mt_rand()` for secrets | Predictable PRNG tokens | `random_bytes()` / `Random\Randomizer` |

---

## 7. Verification Checklist

- [ ] Every PHP file starts with `declare(strict_types=1);`.
- [ ] `vendor/bin/phpstan analyse --level=max` (or level 9) passes with 0 errors.
- [ ] `vendor/bin/pint --test` (or `php-cs-fixer --dry-run`) passes with 0 formatting diffs.
- [ ] `vendor/bin/pest` (or `phpunit`) passes with deterministic fixtures and zero skipped failures.
- [ ] `composer audit` reports zero unpatched security advisories.
- [ ] Zero occurrences of `unserialize(`, `eval(`, `extract(`, `md5(` (for passwords), or loose `==` comparisons in production code.
- [ ] `composer.lock` is committed and production images build with `--no-dev --classmap-authoritative`.

<!-- devskill:eof path=languages/php.md read-check=aca509 -->
