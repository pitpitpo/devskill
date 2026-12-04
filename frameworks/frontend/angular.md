# 🅰️ Angular 19 / 20+ Signals-First & Zoneless Production Architecture (`frameworks/frontend/angular.md`)

> **Standard Identifier**: `FW-FRONTEND-ANGULAR-001`  
> **Framework**: Angular 19 / 20+ (Standalone-by-Default, Signals, Zoneless Change Detection)  
> **Status**: Active / Production Standard  
> **Governing Rules**: **R-001**, **R-034**, **R-060**, **R-251–R-253**, **R-260**  
> **Version Policy**: Evergreen — resolve the Angular version from the lockfile; newer APIs named here may be experimental in the installed release (`R-281`, `R-282`)

---

## 1. Core Philosophy & Golden Rule

> **Golden Rule**: *Modern Angular is Signals-first, Standalone-by-default, and Zoneless. Never introduce NgModules, Zone.js monkey-patching, or manual `BehaviorSubject` boilerplate where `signal()`, `computed()`, `linkedSignal()`, and `httpResource()` express reactive state cleanly with O(1) change detection.*

---

## 2. Modern Angular Paradigm Shift (Legacy vs. Angular 19/20)

| Concern | Legacy Angular (Avoid in New Code) | Modern Angular 19 / 20 Standard |
|---|---|---|
| **Component Declaration** | `NgModule` declarations | **Standalone by default** (`standalone: true` is implicit in v19+) |
| **Change Detection** | Zone.js global dirty-checking | **Zoneless** (`provideZonelessChangeDetection()` + `ChangeDetectionStrategy.OnPush`) |
| **Component I/O** | `@Input()`, `@Output()`, `EventEmitter` | Signal inputs/outputs: `input()`, `input.required()`, `output()`, `model()` |
| **Reactive State** | `BehaviorSubject` + manual `async` pipe | `signal()`, `computed()`, `linkedSignal()`, NgRx SignalStore |
| **Async Data Fetching** | Manual `ngOnInit` + `subscribe()` + leak bugs | `resource()` / `httpResource()` or RxJS `toSignal()` |
| **Template Control Flow** | `*ngIf`, `*ngFor`, `*ngSwitch` | Built-in `@if`, `@for (...; track item.id)`, `@switch`, `@defer` |
| **Dependency Injection** | Constructor parameter injection | Functional `inject()` (supports composable helpers and strict typing) |

---

## 3. Application Bootstrap (Zoneless + SSR + Incremental Hydration)

```typescript
// src/app/app.config.ts
import { ApplicationConfig, provideZonelessChangeDetection } from '@angular/core';
import { provideRouter, withComponentInputBinding, withViewTransitions } from '@angular/router';
import { provideHttpClient, withFetch, withInterceptors } from '@angular/common/http';
import { provideClientHydration, withEventReplay, withIncrementalHydration } from '@angular/platform-browser';
import { routes } from './app.routes';
import { authInterceptor } from './core/http/auth.interceptor';

export const appConfig: ApplicationConfig = {
  providers: [
    provideZonelessChangeDetection(),
    provideRouter(routes, withComponentInputBinding(), withViewTransitions()),
    provideHttpClient(withFetch(), withInterceptors([authInterceptor])),
    provideClientHydration(withEventReplay(), withIncrementalHydration()),
  ],
};
```

---

## 4. Production Signal Component with `httpResource`, `linkedSignal` & `@defer`

```typescript
// src/app/features/orders/order-list.component.ts
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  input,
  linkedSignal,
  output,
  signal,
} from '@angular/core';
import { httpResource } from '@angular/common/http';
import { CurrencyPipe } from '@angular/common';

export interface OrderSummary {
  readonly id: string;
  readonly reference: string;
  readonly status: 'draft' | 'paid' | 'shipped';
  readonly totalCents: number;
}

@Component({
  selector: 'app-order-list',
  imports: [CurrencyPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section aria-labelledby="orders-heading" class="space-y-4">
      <header class="flex flex-wrap items-center justify-between gap-3">
        <h1 id="orders-heading" class="text-xl font-semibold">Orders ({{ filteredOrders().length }})</h1>
        <select
          aria-label="Filter by status"
          [value]="selectedStatus()"
          (change)="onStatusChange($event)"
          class="rounded-md border px-3 py-1.5"
        >
          <option value="all">All</option>
          <option value="draft">Draft</option>
          <option value="paid">Paid</option>
          <option value="shipped">Shipped</option>
        </select>
      </header>

      @if (ordersResource.isLoading()) {
        <div role="status" aria-live="polite" class="h-32 animate-pulse rounded-lg bg-slate-100"></div>
      } @else if (ordersResource.error(); as err) {
        <div role="alert" class="rounded-md border border-red-300 bg-red-50 p-4 text-red-900">
          Failed to load orders.
          <button type="button" (click)="ordersResource.reload()" class="ml-3 underline">Retry</button>
        </div>
      } @else {
        <ul class="divide-y rounded-lg border">
          @for (order of filteredOrders(); track order.id) {
            <li class="flex items-center justify-between p-3">
              <button type="button" (click)="orderSelected.emit(order.id)" class="font-medium hover:underline">
                {{ order.reference }}
              </button>
              <span class="tabular-nums">{{ order.totalCents / 100 | currency:'USD' }}</span>
            </li>
          } @empty {
            <li class="p-6 text-center text-slate-500">No matching orders.</li>
          }
        </ul>
      }

      <!-- Defer heavy analytics chart until scrolled into viewport (with Incremental Hydration) -->
      @defer (on viewport; hydrate on viewport) {
        <app-order-analytics [customerId]="customerId()" />
      } @placeholder {
        <div class="h-48 rounded-lg border border-dashed"></div>
      }
    </section>
  `,
})
export class OrderListComponent {
  readonly customerId = input.required<string>();
  readonly defaultStatus = input<'all' | 'draft' | 'paid' | 'shipped'>('all');
  readonly orderSelected = output<string>();

  // linkedSignal resets automatically whenever defaultStatus input changes
  readonly selectedStatus = linkedSignal(() => this.defaultStatus());

  // Reactive HTTP resource cancels in-flight requests when customerId changes
  readonly ordersResource = httpResource<OrderSummary[]>(() =>
    `/api/v1/customers/${encodeURIComponent(this.customerId())}/orders`
  );

  readonly filteredOrders = computed(() => {
    const items = this.ordersResource.value() ?? [];
    const status = this.selectedStatus();
    return status === 'all' ? items : items.filter((item) => item.status === status);
  });

  onStatusChange(event: Event): void {
    const value = (event.target as HTMLSelectElement).value as 'all' | 'draft' | 'paid' | 'shipped';
    this.selectedStatus.set(value);
  }
}
```

---

## 5. Enterprise State with NgRx SignalStore & Functional Guards

```typescript
// src/app/core/auth/auth.guard.ts
import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthStore } from './auth.store';

export const requireAuthGuard: CanActivateFn = () => {
  const auth = inject(AuthStore);
  const router = inject(Router);
  return auth.isAuthenticated() ? true : router.createUrlTree(['/login']);
};
```

- **State Rule**: Use component-local `signal()`/`computed()` first. Promote shared feature state to **NgRx SignalStore** (`signalStore`, `withState`, `withComputed`, `withMethods`, `rxMethod`). Reserve RxJS strictly for true event streams (WebSockets, debounced typeahead, complex cancellation pipelines) and bridge into templates via `toSignal()`.

---

## 6. Reactivity, Forms, HTTP, Routing and Tests

### 6.1 Signal, RxJS or store

| Situation | Use | Avoid |
|---|---|---|
| Value owned by one component | `signal()` | A service for state nobody else reads |
| Value computed from other values | `computed()` | `effect()` that writes another signal |
| Editable copy that resets when its source changes | `linkedSignal()` | Manual reset in an effect |
| Events over time: debounce, cancel previous, retry, WebSocket | RxJS, converted at the edge with `toSignal()` | Re-implementing `switchMap` by hand |
| Server data tied to parameters | A resource API (check its stability in the installed version) or `HttpClient` + `toSignal()` | `subscribe()` in `ngOnInit` writing to fields |
| State shared across a feature | A service holding signals, or a signal store | A global store for everything |

`effect()` is for talking to things outside Angular's reactivity: the DOM, storage, logging. Reads inside an effect are tracked, so wrap incidental reads in `untracked()`.

### 6.2 Typed reactive forms

```typescript
import { ChangeDetectionStrategy, Component, inject, output } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';

export interface InviteRequest {
  email: string;
  role: 'viewer' | 'editor';
}

@Component({
  selector: 'app-invite-form',
  imports: [ReactiveFormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <form [formGroup]="form" (ngSubmit)="submit()" novalidate>
      <label for="email">Email</label>
      <input id="email" type="email" formControlName="email" autocomplete="email"
             [attr.aria-invalid]="showError('email')" aria-describedby="email-error" />
      @if (showError('email')) {
        <p id="email-error" role="alert">Enter a valid email address.</p>
      }
      <label for="role">Role</label>
      <select id="role" formControlName="role">
        <option value="viewer">Viewer</option>
        <option value="editor">Editor</option>
      </select>
      <button type="submit" [disabled]="form.pending">Send invite</button>
    </form>
  `,
})
export class InviteFormComponent {
  private readonly fb = inject(NonNullableFormBuilder);
  readonly invited = output<InviteRequest>();

  readonly form = this.fb.group({
    email: ['', [Validators.required, Validators.email]],
    role: this.fb.control<'viewer' | 'editor'>('viewer'),
  });

  showError(name: 'email' | 'role'): boolean {
    const control = this.form.controls[name];
    return control.invalid && (control.touched || control.dirty);
  }

  submit(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    this.invited.emit(this.form.getRawValue());
  }
}
```

`NonNullableFormBuilder` makes `reset()` return to the initial value instead of `null`, which keeps the value type honest. Use `getRawValue()` when disabled controls must be included. The server validates again.

### 6.3 Functional interceptor

```typescript
import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, throwError } from 'rxjs';

const API_ORIGIN = 'https://api.example.com';

export const apiInterceptor: HttpInterceptorFn = (req, next) => {
  const router = inject(Router);
  // Attach credentials only to our own API, never to third-party URLs.
  const request = req.url.startsWith(API_ORIGIN) ? req.clone({ withCredentials: true }) : req;
  return next(request).pipe(
    catchError((error: unknown) => {
      if (error instanceof HttpErrorResponse && error.status === 401) {
        void router.navigate(['/login'], { queryParams: { next: router.url } });
      }
      return throwError(() => error);
    }),
  );
};
```

Retry only idempotent requests, with a cap and backoff. With cookie sessions, keep HttpClient's XSRF support enabled; it sends the token header only for same-origin, mutating requests.

### 6.4 Routes

```typescript
import { inject } from '@angular/core';
import { CanMatchFn, ResolveFn, Router, Routes } from '@angular/router';
import { AuthStore } from './core/auth/auth.store';
import { Project, ProjectsApi } from './projects/projects.api';

const signedIn: CanMatchFn = () =>
  inject(AuthStore).isAuthenticated() ? true : inject(Router).createUrlTree(['/login']);

const projectResolver: ResolveFn<Project> = (route) =>
  inject(ProjectsApi).get(route.paramMap.get('id') ?? '');

export const routes: Routes = [
  {
    path: 'projects/:id',
    canMatch: [signedIn],
    resolve: { project: projectResolver },
    loadComponent: () => import('./projects/project.page').then((m) => m.ProjectPage),
  },
  { path: '**', loadComponent: () => import('./not-found.page').then((m) => m.NotFoundPage) },
];
```

`canMatch` stops the lazy chunk from downloading for users who may not see it. Guards improve the experience; the API enforces access. With component input binding enabled, the resolved `project` and the `id` parameter arrive as inputs.

### 6.5 Server rendering

- Browser-only APIs (`window`, `localStorage`, measuring layout) go in `afterNextRender` or behind a platform check, not in constructors.
- Do not keep per-user state in root-level singletons that outlive a request on the server.
- Requests made with `HttpClient` during rendering are replayed from the transfer cache in the browser; requests made with bare `fetch` run twice.
- Hydration mismatches come from invalid HTML nesting, direct DOM manipulation, and output that differs between server and browser (dates, random IDs).

### 6.6 Tests

```typescript
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ProjectsApi } from './projects.api';

describe('ProjectsApi', () => {
  let api: ProjectsApi;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    api = TestBed.inject(ProjectsApi);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('requests one project by id', () => {
    let name = '';
    api.get('p1').subscribe((project) => (name = project.name));
    http.expectOne('/api/projects/p1').flush({ id: 'p1', name: 'Apollo' });
    expect(name).toBe('Apollo');
  });
});
```

For components, set inputs with `fixture.componentRef.setInput(...)` and `await fixture.whenStable()` before asserting; avoid forcing `detectChanges()` in zoneless tests, because it hides missing change notifications. Query by role and label as a user would.

---

## 7. Security, Performance & Anti-Patterns

| Anti-Pattern | Root Cause | Remediated Standard |
|---|---|---|
| **Mutating state inside `effect()`** | Synchronizing derived values imperatively | Use `computed()` or `linkedSignal()`; keep `effect()` strictly for DOM/logging side effects |
| **Missing `track` key in `@for`** | Tracking by `$index` on reorderable lists | Always track by stable unique identity (`track item.id`) |
| **Unchecked `DomSanitizer.bypassSecurityTrustHtml`** | Rendering user HTML directly (XSS) | Sanitize via DOMPurify + Angular's built-in sanitization and Trusted Types |
| **Unsubscribed RxJS streams** | Calling `.subscribe()` in components without teardown | Use `takeUntilDestroyed()` (`@angular/core/rxjs-interop`) or `toSignal()` |
| **Importing `zone.js` in polyfills** | Keeping legacy change detection active | Remove `zone.js` from `angular.json` polyfills once `provideZonelessChangeDetection()` is verified |

---

## 8. Verification Checklist

- [ ] No `effect()` writes state that a `computed()` or `linkedSignal()` could derive.
- [ ] Guards are backed by server-side authorization; credentials are attached only to first-party API requests.
- [ ] The server-rendered build runs without touching browser-only APIs during render.
- [ ] `strictTemplates`, `strictInjectionParameters`, and TypeScript `strict: true` enabled in `tsconfig.json`.
- [ ] All components are standalone with `ChangeDetectionStrategy.OnPush` and Zoneless bootstrap verified.
- [ ] Zero raw `.subscribe()` leaks (all subscriptions use `toSignal()` or `takeUntilDestroyed()`).
- [ ] Heavy below-the-fold widgets wrapped in `@defer (on viewport)` with incremental hydration.
- [ ] Unit/component tests (`ng test` / Vitest + `@testing-library/angular`) and Playwright E2E pass with Exit Code `0`.

<!-- devskill:eof path=frameworks/frontend/angular.md read-check=21b157 -->
