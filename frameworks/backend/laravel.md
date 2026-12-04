# 🔴 Laravel Production Standard (`laravel.md`)

> **Capability Focus**: Modern Laravel & Strictly Typed PHP (Strict Eloquent, Form Requests, Policies, Action Classes, Queues/Horizon, Sanctum, Worker Mode / Octane, Larastan)  
> **Version Policy**: Evergreen guide — resolve Laravel & PHP versions from `composer.json` or verify the current official stable release (`R-281`, `R-282`).  
> **Tooling Stack**: Composer, Larastan (PHPStan), Laravel Pint, Pest PHP, Laravel Horizon, FrankenPHP / Octane, Telescope (Dev Only)  
> **Classification**: Full-Stack Web Platforms, Enterprise SaaS APIs, Modular Monoliths & High-Throughput Backends  
> **Applicability**: PHP / Laravel Engineers, SaaS Architects, Backend Platform Developers  
> **Prerequisites**: Modern Strict PHP (`../../languages/php.md`), Relational SQL & Indexing, Redis/Valkey Queues, PSR-4  

---

## 1. Title, Metadata & Scope

Laravel 11/12 offers exceptional developer velocity through Eloquent ORM, first-party queues (Horizon), authentication (Sanctum/Fortify), and FrankenPHP Octane workers. Yet unguarded Laravel apps consistently run into five enterprise production failures:
1. **Silent N+1 Queries & Missing Attribute Guards**: Lazy-loading Eloquent relationships inside loops or silently discarding mass-assigned attributes corrupts data and overwhelms PostgreSQL/MySQL.
2. **Fat Controllers & Untyped Request Bags**: Validating inline with `$request->all()` and burying transactions inside controllers makes business logic untestable and vulnerable to mass-assignment / IDOR.
3. **Synchronous I/O Inside Web Requests**: Sending emails, generating PDFs, or calling third-party webhooks inside HTTP requests exhausts FPM/Octane workers and causes 504 gateway timeouts.
4. **Octane / FrankenPHP Memory & Tenant Leaks**: Holding request-specific state inside `singleton()` bindings or static caches leaks authenticated tenant context across concurrent users.
5. **Unprotected Queues & Unhandled Retries**: Jobs without idempotency keys, `$tries`, `$backoff`, or `ShouldBeUnique` double-charge customers or pile up forever in Redis.

This standard defines end-to-end Laravel 11/12 production engineering. Pair with [`../../languages/php.md`](../../languages/php.md) for strict PHP 8.4 language invariants.

---

## 2. Core Philosophy & Golden Rules

> **"Strict Eloquent Always, Thin Controllers + Form Requests + Policies + Action Classes, Async Every Slow Side Effect, and Zero Unscoped Tenant Queries."**

1. **Enable Eloquent Strict Mode in `AppServiceProvider`**: Call `Model::shouldBeStrict(!app()->isProduction())` plus `Model::preventLazyLoading()` (logging violations in prod, throwing in dev/test) and `DB::prohibitDestructiveCommands(app()->isProduction())`.
2. **Thin Controllers, Dedicated Action/Service Classes**: Controllers ONLY accept a typed `FormRequest`, authorize via a `Policy`, invoke a single-purpose `Action` class, and return an `ApiResource` / typed JSON response.
3. **Never Trust `$request->all()`**: Always validate with explicit `FormRequest` rules and pass `$request->validated()` into typed `readonly` DTOs. Never set `protected $guarded = [];` blindly—declare explicit `$fillable` or strictly validated DTO mapping.
4. **Idempotent, Bounded Background Jobs**: Every queued job MUST specify `$tries`, `$backoff`, `$timeout`, and idempotency guards (plus `afterCommit()` when dispatched inside a database transaction!).
5. **Enforce Tenant Isolation & Authorization Everywhere**: Every resource route MUST authorize via Policy (`$this->authorize(...)` / `Gate::authorize(...)`) and scope queries by `tenant_id` (Global Scope or explicit tenant repository boundary).

---

## 3. Architecture & Modular Request Lifecycle

```
                Laravel 11/12 Request & Worker Pipeline
┌─────────────────────────────────────────────────────────────────┐
│ HTTP Request → Middleware (Auth / Sanctum / RateLimiter / Org)  │
└───────────────────────────────┬─────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│ Thin Controller                                                 │
│  ├─ 1. FormRequest (Input Validation → Typed DTO)               │
│  ├─ 2. Policy / Gate (Tenant & Role AuthZ — Zero IDOR)          │
│  ├─ 3. Action Class (DB::transaction + Domain Invariants)       │
│  │      └─ Dispatches Job::dispatch(...)->afterCommit()         │
│  └─ 4. JsonResource (Explicit Output Serialization — Zero Leaks)│
└───────────────────────────────┬─────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│ Laravel Horizon / Redis Queue Workers                           │
│  └─ Idempotent Jobs ($tries, $backoff, $timeout, Failed DLQ)    │
└─────────────────────────────────────────────────────────────────┘
```

---

## 4. Concrete Production Code & Patterns

### 4.1 Bootstrapping Strict Eloquent & Safety Guards (`AppServiceProvider.php`)

```php
<?php

declare(strict_types=1);

namespace App\Providers;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use Illuminate\Support\ServiceProvider;

final class AppServiceProvider extends ServiceProvider
{
    public function boot(): void
    {
        $isProduction = $this->app->isProduction();

        // Catch N+1 lazy loading, silently discarded attributes, and missing columns
        Model::shouldBeStrict(!$isProduction);

        if ($isProduction) {
            Model::handleLazyLoadingViolationUsing(static function (Model $model, string $relation): void {
                Log::warning('Eloquent lazy loading detected in production', [
                    'model' => $model::class,
                    'relation' => $relation,
                ]);
            });
        }

        // Prevent accidental migrate:fresh / db:wipe in production
        DB::prohibitDestructiveCommands($isProduction);
    }
}
```

### 4.2 FormRequest + Policy + Transactional Action + `afterCommit()` Job

```php
<?php

declare(strict_types=1);

namespace App\Http\Requests;

use Illuminate\Foundation\Http\FormRequest;

final class CreateInvoiceRequest extends FormRequest
{
    public function authorize(): bool
    {
        return $this->user()?->can('create', \App\Models\Invoice::class) ?? false;
    }

    /** @return array<string, mixed> */
    public function rules(): array
    {
        return [
            'customer_id' => ['required', 'uuid'],
            'amount_minor' => ['required', 'integer', 'min:100', 'max:100000000'],
            'currency' => ['required', 'string', 'in:USD,EUR,GBP'],
            'idempotency_key' => ['required', 'string', 'max:64'],
        ];
    }
}
```

```php
<?php

declare(strict_types=1);

namespace App\Actions\Billing;

use App\Jobs\DispatchInvoiceReceiptJob;
use App\Models\Invoice;
use Illuminate\Support\Facades\DB;

final readonly class CreateInvoiceAction
{
    public function execute(
        string $tenantId,
        string $customerId,
        int $amountMinor,
        string $currency,
        string $idempotencyKey,
    ): Invoice {
        return DB::transaction(static function () use (
            $tenantId,
            $customerId,
            $amountMinor,
            $currency,
            $idempotencyKey,
        ): Invoice {
            $existing = Invoice::query()
                ->where('tenant_id', $tenantId)
                ->where('idempotency_key', $idempotencyKey)
                ->first();

            if ($existing !== null) {
                return $existing;
            }

            $invoice = Invoice::query()->create([
                'tenant_id' => $tenantId,
                'customer_id' => $customerId,
                'amount_minor' => $amountMinor,
                'currency' => $currency,
                'idempotency_key' => $idempotencyKey,
                'status' => 'issued',
            ]);

            // Guaranteed NOT to run if the DB transaction rolls back!
            DispatchInvoiceReceiptJob::dispatch($invoice->id, $tenantId)->afterCommit();

            return $invoice;
        });
    }
}
```

### 4.3 Resilient, Idempotent Queued Job

```php
<?php

declare(strict_types=1);

namespace App\Jobs;

use App\Models\Invoice;
use Illuminate\Contracts\Queue\ShouldBeUnique;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Queue\Queueable;
use Illuminate\Queue\Middleware\WithoutOverlapping;

final class DispatchInvoiceReceiptJob implements ShouldQueue, ShouldBeUnique
{
    use Queueable;

    public int $tries = 5;
    public int $timeout = 30;
    public int $uniqueFor = 300;

    /** @return list<int> */
    public function backoff(): array
    {
        return [5, 15, 60, 180];
    }

    public function __construct(
        public readonly string $invoiceId,
        public readonly string $tenantId,
    ) {}

    public function uniqueId(): string
    {
        return "{$this->tenantId}:{$this->invoiceId}";
    }

    /** @return list<object> */
    public function middleware(): array
    {
        return [new WithoutOverlapping($this->uniqueId())];
    }

    public function handle(): void
    {
        $invoice = Invoice::query()
            ->where('tenant_id', $this->tenantId)
            ->findOrFail($this->invoiceId);

        if ($invoice->receipt_sent_at !== null) {
            return; // Idempotent exit
        }

        // Send receipt via transactional mailer, then atomically record timestamp
        $invoice->forceFill(['receipt_sent_at' => now()])->save();
    }
}
```

### 4.4 Explicit `JsonResource` & Pest Feature Test

```php
<?php

declare(strict_types=1);

namespace App\Http\Resources;

use App\Models\Invoice;
use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

/** @mixin Invoice */
final class InvoiceResource extends JsonResource
{
    /** @return array<string, mixed> */
    public function toArray(Request $request): array
    {
        return [
            'id' => $this->id,
            'customer_id' => $this->customer_id,
            'amount_minor' => $this->amount_minor,
            'currency' => $this->currency,
            'status' => $this->status,
            'created_at' => $this->created_at?->toIso8601String(),
        ];
    }
}
```

```php
<?php

declare(strict_types=1);

use App\Jobs\DispatchInvoiceReceiptJob;
use App\Models\User;
use Illuminate\Support\Facades\Queue;

it('enforces idempotency and tenant scoping when creating an invoice', function (): void {
    Queue::fake();
    $user = User::factory()->create();

    $payload = [
        'customer_id' => fake()->uuid(),
        'amount_minor' => 2500,
        'currency' => 'USD',
        'idempotency_key' => 'idem-001',
    ];

    $first = $this->actingAs($user)->postJson('/api/v1/invoices', $payload)->assertCreated();
    $second = $this->actingAs($user)->postJson('/api/v1/invoices', $payload)->assertOk();

    expect($first->json('data.id'))->toBe($second->json('data.id'));
    Queue::assertPushed(DispatchInvoiceReceiptJob::class, 1);
});
```

---

## 5. Security & Performance Considerations

- **Zero Raw Eloquent Serialization**: Never `return $model;` directly from an API endpoint—always wrap output in a `JsonResource` so internal columns (`password`, `stripe_secret`, `internal_notes`) can never leak.
- **Octane / FrankenPHP Hygiene**: Never bind request-scoped objects (`Request`, `Auth::user()`, current tenant) inside `$this->app->singleton(...)` without resetting them via `Octane::tick` / `scoped()` container bindings.
- **Config, Route & View Caching**: In production container startup, execute `php artisan config:cache`, `php artisan route:cache`, `php artisan event:cache`, and `php artisan view:cache`. Never call `env()` outside `config/*.php` files (`config()` only!).
- **Rate Limiting & Brute-Force Defense**: Define named `RateLimiter::for('api', ...)` and `RateLimiter::for('auth', ...)` in `AppServiceProvider` backed by Redis/Valkey.
- **Database Performance**: Always eager-load relationships with column constraints (`with(['customer:id,name'])`), paginate with `cursorPaginate()` for large tables, and stream bulk exports with `lazyById()`.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Failure Mode | Production Replacement |
|---|---|---|
| Calling `env('KEY')` in app code | Returns `null` once `config:cache` runs | Read via `config('services.stripe.key')` |
| `protected $guarded = [];` + `$request->all()` | Mass-assignment privilege escalation (`is_admin=1`) | Explicit `FormRequest::validated()` + `$fillable` |
| Dispatching Jobs inside `DB::transaction` without `afterCommit()` | Worker queries uncommitted row → `ModelNotFoundException` | Chain `->afterCommit()` or set `after_commit => true` |
| `Model::all()` or unbounded `->get()` | OOM crashes on growing tables | `cursorPaginate(50)` or `chunkById()` / `lazyById()` |
| `DB::raw("... $userInput ...")` | SQL injection | Parameter bindings `whereRaw('amount > ?', [$min])` |
| Exposing Telescope / Horizon without Gate | Public leak of tokens, queries, and payloads | Guard with strict admin `Gate` and disable Telescope in prod |
| Returning Eloquent models directly | Leaks hidden/future sensitive columns | Always return explicit `JsonResource` |

---

## 7. Verification Checklist

- [ ] `Model::shouldBeStrict(!app()->isProduction())` and `DB::prohibitDestructiveCommands(app()->isProduction())` are active.
- [ ] Zero `env()` calls exist outside `config/*.php`.
- [ ] Every API mutation uses a `FormRequest`, a `Policy` authorization check, and returns an explicit `JsonResource`.
- [ ] All queued jobs define `$tries`, `$backoff`, `$timeout`, idempotency checks, and `afterCommit()`.
- [ ] `vendor/bin/phpstan analyse` (Larastan Level 8–9) passes with 0 errors.
- [ ] `vendor/bin/pint --test` and `vendor/bin/pest --parallel` pass with exit code 0.
- [ ] Production build caches config/routes/events/views and runs `composer audit` clean.

<!-- devskill:eof path=frameworks/backend/laravel.md read-check=cc7e17 -->
