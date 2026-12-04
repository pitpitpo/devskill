# 🧡 Svelte 5 Runes & SvelteKit 2 Full-Stack Production Architecture (`frameworks/frontend/sveltekit.md`)

> **Standard Identifier**: `FW-FRONTEND-SVELTE-001`  
> **Framework**: Svelte 5 (Runes + Snippets) & SvelteKit 2+  
> **Status**: Active / Production Standard  
> **Governing Rules**: **R-001**, **R-034**, **R-060**, **R-251–R-253**, **R-260**  
> **Version Policy**: Evergreen — resolve Svelte and SvelteKit versions from the lockfile (`R-281`, `R-282`)

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Svelte 5 compiles declarative components into surgical, zero-VDOM DOM updates powered by universal signal-based Runes (`$state`, `$derived`, `$effect`, `$props`). Combine Svelte 5 Runes and Snippets with SvelteKit 2 Server Loaders, Form Actions (`use:enhance`), and request-scoped `event.locals` for ultra-fast, progressively enhanced full-stack applications.*

---

## 2. Svelte 5 Runes & Modern Syntax Reference

| Rune / Feature | Purpose | Notes & Guardrails |
|---|---|---|
| **`$state(initial)`** | Deeply reactive fine-grained state | Works in `.svelte` AND plain `.svelte.ts` modules |
| **`$state.raw(initial)`** | Shallow reactive state (no deep proxy) | Use for large immutable arrays/API payloads (faster, lower memory) |
| **`$state.snapshot(val)`** | Plain non-proxied clone | Required before passing reactive objects to `structuredClone`, `postMessage`, or external SDKs |
| **`$derived(expr)` / `$derived.by(fn)`** | Lazily computed memoized value | Always prefer over `$effect` for computing values from state |
| **`$effect(() => { ... return cleanup })`** | Post-DOM side effects (auto-tracked) | Strictly for DOM sync, timers, subscriptions — never for syncing state |
| **`$props()` & `$bindable()`** | Typed component inputs & explicit two-way bindings | Replaces legacy `export let` |
| **`{#snippet name(args)} ... {@render name(args)}`** | Composable typed template fragments | Replaces legacy `<slot>` and `let:` directives |
| **`onclick={handler}`** | Standard HTML DOM event attributes | Replaces legacy `on:click` directive |

---

## 3. Universal Reactivity in `.svelte.ts` Modules

Never share mutable module-level `$state` singletons across SSR requests on the server. Instantiate reactive state classes inside Svelte context (`setContext`/`getContext`) so every SSR request stays strictly isolated:

```typescript
// src/lib/state/filter-state.svelte.ts
export class FilterState {
  search = $state('');
  priority = $state<'ALL' | 'LOW' | 'MEDIUM' | 'HIGH'>('ALL');

  readonly isFiltered = $derived(this.search.trim().length > 0 || this.priority !== 'ALL');

  reset(): void {
    this.search = '';
    this.priority = 'ALL';
  }
}
```

---

## 4. Production SvelteKit 2 Full-Stack Implementation

### 4.1 Request Auth & Security Hook (`src/hooks.server.ts`)
```typescript
import type { Handle } from '@sveltejs/kit';
import { verifySessionCookie } from '$lib/server/auth';

export const handle: Handle = async ({ event, resolve }) => {
  const sessionToken = event.cookies.get('session');
  event.locals.user = sessionToken ? await verifySessionCookie(sessionToken) : null;

  const response = await resolve(event);
  response.headers.set('X-Content-Type-Options', 'nosniff');
  response.headers.set('Referrer-Policy', 'strict-origin-when-cross-origin');
  return response;
};
```

### 4.2 Server Loader (with Streaming) & Form Actions (`src/routes/items/+page.server.ts`)
```typescript
import { error, fail, redirect } from '@sveltejs/kit';
import type { Actions, PageServerLoad } from './$types';
import { db } from '$lib/server/db';
import { z } from 'zod';

const createItemSchema = z.object({
  title: z.string().trim().min(3, 'Title must be at least 3 characters').max(100),
  priority: z.enum(['LOW', 'MEDIUM', 'HIGH']),
});

export const load: PageServerLoad = async ({ locals }) => {
  if (!locals.user) throw redirect(303, '/login');

  // Critical data awaited for SSR; non-critical analytics streamed asynchronously
  const items = await db.item.findMany({
    where: { tenantId: locals.user.tenantId },
    orderBy: { createdAt: 'desc' },
  });

  return {
    items,
    streamedSummary: db.item.count({ where: { tenantId: locals.user.tenantId } }),
  };
};

export const actions: Actions = {
  create: async ({ request, locals }) => {
    if (!locals.user) throw error(401, 'Unauthorized');

    const formData = await request.formData();
    const raw = {
      title: String(formData.get('title') ?? ''),
      priority: String(formData.get('priority') ?? 'MEDIUM'),
    };
    const parsed = createItemSchema.safeParse(raw);

    if (!parsed.success) {
      return fail(400, {
        errors: parsed.error.flatten().fieldErrors,
        values: raw,
      });
    }

    try {
      await db.item.create({
        data: { ...parsed.data, tenantId: locals.user.tenantId },
      });
      return { success: true };
    } catch (err: unknown) {
      console.error('Failed to create item', err);
      return fail(500, { message: 'Database transaction failed' });
    }
  },
};
```

### 4.3 Svelte 5 Component with Runes, Snippets & `use:enhance` (`src/routes/items/+page.svelte`)
```svelte
<script lang="ts">
  import { enhance } from '$app/forms';
  import type { PageProps } from './$types';

  let { data, form }: PageProps = $props();

  let search = $state('');
  let isSubmitting = $state(false);

  const filteredItems = $derived(
    data.items.filter((item) => item.title.toLowerCase().includes(search.trim().toLowerCase()))
  );
</script>

{#snippet priorityBadge(priority: 'LOW' | 'MEDIUM' | 'HIGH')}
  <span class="rounded px-2 py-0.5 text-xs font-medium bg-slate-100 text-slate-700">
    {priority}
  </span>
{/snippet}

<main class="mx-auto max-w-2xl space-y-6 p-6">
  <header class="flex items-baseline justify-between">
    <h1 class="text-2xl font-bold">Project Items</h1>
    {#await data.streamedSummary then total}
      <span class="text-sm text-slate-500 tabular-nums">{total} total</span>
    {/await}
  </header>

  <form
    method="POST"
    action="?/create"
    use:enhance={() => {
      isSubmitting = true;
      return async ({ update }) => {
        await update();
        isSubmitting = false;
      };
    }}
    class="space-y-4 rounded-lg border p-4"
  >
    <div>
      <label for="title" class="block text-sm font-medium">Title</label>
      <input
        id="title"
        name="title"
        value={form?.values?.title ?? ''}
        required
        aria-invalid={Boolean(form?.errors?.title)}
        class="mt-1 w-full rounded border px-3 py-2"
      />
      {#if form?.errors?.title}
        <p role="alert" class="mt-1 text-sm text-red-600">{form.errors.title[0]}</p>
      {/if}
    </div>

    <select name="priority" aria-label="Priority" class="rounded border px-3 py-2">
      <option value="LOW">Low</option>
      <option value="MEDIUM" selected>Medium</option>
      <option value="HIGH">High</option>
    </select>

    <button
      type="submit"
      disabled={isSubmitting}
      class="rounded bg-blue-600 px-4 py-2 text-white hover:bg-blue-700 disabled:opacity-50"
    >
      {isSubmitting ? 'Adding...' : 'Add Item'}
    </button>
  </form>

  <input
    type="search"
    bind:value={search}
    placeholder="Filter items..."
    aria-label="Filter items"
    class="w-full rounded border px-3 py-2"
  />

  <ul class="divide-y rounded-lg border">
    {#each filteredItems as item (item.id)}
      <li class="flex items-center justify-between p-3">
        <span>{item.title}</span>
        {@render priorityBadge(item.priority)}
      </li>
    {:else}
      <li class="p-4 text-center text-slate-500">No matching items found.</li>
    {/each}
  </ul>
</main>
```

---

## 5. Data Loading, Auth and Rendering Decisions

### 5.1 Which `load` to write

| Need | Use | Why |
|---|---|---|
| Database, secrets, cookies | `+page.server.ts` / `+layout.server.ts` | Runs only on the server; result is serialized |
| Public API call that can also run in the browser | `+page.ts` (universal) | Runs on the server for the first request, then in the browser on navigation |
| Return a class instance or component | `+page.ts` | Server `load` output must be serializable |
| Both | Server `load` for private data, universal `load` receives it as `data` | Keeps secrets on the server |

Rules that prevent the common bugs:

- Use the `fetch` passed to `load`, not the global one: it forwards cookies, resolves relative URLs on the server, and inlines the response into the HTML so the browser does not fetch again.
- `await parent()` makes a waterfall. Start your own requests first, then await the parent only for the fields you need.
- A `load` reruns only when something it read changes (`params`, `url`, a `depends` key, or a fetched URL that was invalidated). After a mutation outside a form action, call `invalidate('app:items')` for a key registered with `depends('app:items')`, or `invalidateAll()`.
- Returning a promise that is not awaited streams it; the page renders with the awaited data first. Streaming needs a platform that does not buffer responses, and a streamed promise that rejects must be handled in the page.

### 5.2 Authorization does not belong in layout `load`

A layout `load` does not rerun on every navigation between its child pages, and `+server.ts` endpoints and form actions never pass through it. Treat layout checks as a way to shape the UI, not as access control.

```typescript
// src/hooks.server.ts
import { redirect, type Handle, type HandleServerError } from '@sveltejs/kit';
import { sequence } from '@sveltejs/kit/hooks';
import { findSession } from '$lib/server/sessions';

const PROTECTED_PREFIXES = ['/app', '/api/private'];

const session: Handle = async ({ event, resolve }) => {
  const token = event.cookies.get('session');
  event.locals.user = token ? await findSession(token) : null;
  return resolve(event);
};

const guard: Handle = async ({ event, resolve }) => {
  const needsUser = PROTECTED_PREFIXES.some((prefix) => event.url.pathname.startsWith(prefix));
  if (needsUser && event.locals.user === null) {
    redirect(303, `/login?next=${encodeURIComponent(event.url.pathname + event.url.search)}`);
  }
  return resolve(event);
};

export const handle = sequence(session, guard);

export const handleError: HandleServerError = ({ error, event }) => {
  const id = crypto.randomUUID();
  // Send `error` and `id` to the error tracker here; never return the raw error to the client.
  event.locals.errorId = id;
  return { message: 'Something went wrong', id };
};
```

The hook answers "is anyone signed in". Each server `load`, action and endpoint still checks that *this* user may touch *this* record, and validates the `next` parameter as a same-origin path before redirecting to it.

Set the session cookie with `event.cookies.set('session', token, { path: '/', httpOnly: true, secure: true, sameSite: 'lax', maxAge })`. `path` is required.

### 5.3 Expected and unexpected errors

| Kind | How | What the user sees |
|---|---|---|
| Expected (not found, forbidden) | `error(404, 'Not found')` | Nearest `+error.svelte` with your message |
| Invalid form input | `return fail(400, { values, errors })` | Same page, `form` prop populated; never redirect on failure |
| Unexpected | Any thrown exception | Generic message from `handleError`; details stay on the server |

`redirect` and `error` work by throwing. A `try/catch` around them must rethrow what it did not intend to handle.

### 5.4 Page options

| Option | Use for | Cost |
|---|---|---|
| `export const prerender = true` | Content identical for everyone | Stale until the next build; no access to cookies or request headers |
| Default SSR + hydration | Most application pages | Server work per request |
| `export const ssr = false` | Pages that only work in the browser (canvas editors, tools needing device APIs) | Blank first paint, weaker SEO |
| `export const csr = false` | Static documents that need no JavaScript | No client interactivity, forms still post |

Prerendered pages cannot use form actions, and personalised content in a prerendered page leaks one user's HTML to everyone.

### 5.5 Adapter choice

| Adapter | Choose when | Watch for |
|---|---|---|
| `adapter-node` | Containers, long-lived connections, WebSockets through a custom server | Set `ORIGIN` (or the protocol and host header variables) behind a proxy, or form posts fail the CSRF origin check |
| `adapter-static` | Fully prerendered site | Every route must be prerenderable, or configure a SPA fallback |
| Platform adapters (Cloudflare, Vercel, Netlify) | Deploying to that platform | Edge runtimes lack Node APIs; check each dependency |
| `adapter-auto` | Trying things out | Pin the real adapter before production so builds are reproducible |

### 5.6 Testing

- **`load` functions and actions** are plain functions: call them with a constructed event object in Vitest and assert on the return value, `fail` payload or thrown redirect.
- **Runes logic** in `.svelte.ts` modules is tested without a DOM. Effects need a root: wrap the test body in `$effect.root` and call `flushSync()` before asserting.
- **Components** with `@testing-library/svelte`; **journeys** with Playwright against `vite preview`, including one run with JavaScript disabled to prove forms still work.

---

## 6. Security & Performance Considerations

| Dimension | Risk / Vector | Mitigation Protocol |
|---|---|---|
| **Secret Exposure** | Leaking private API keys to browser | Import secrets strictly from `$env/static/private` or `$env/dynamic/private` |
| **Action CSRF** | Cross-Site Request Forgery | SvelteKit enforces origin verification by default; never disable `csrf.checkOrigin` |
| **SSR Cross-User State Leak** | Module-scoped `$state` or writable store on server | Keep per-request data strictly in `event.locals` and `setContext()` per component tree |
| **XSS via `{@html}`** | Unsanitized user markup | Sanitize with DOMPurify before `{@html}`; prefer plain text interpolation |
| **Large Proxy Overhead** | Deep proxying 10,000+ table rows with `$state` | Use `$state.raw()` for large immutable lists/datasets |

---

## 7. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Remediated Standard |
|---|---|---|
| **Using `$effect` to compute derived values** | Carrying over React `useEffect` habits | Replace with `$derived(...)` or `$derived.by(...)` |
| **Mixing Svelte 4 (`export let`, `$:`, `on:click`, `<slot>`) with Svelte 5 Runes** | Partial migration syntax drift | Standardize on Runes (`$props`, `$derived`, `onclick`, `{#snippet}`/`{@render}`) |
| **Shared global state in `+page.server.ts`** | Module-level `let currentUser` | Store request-scoped auth and tenant state strictly in `event.locals` |
| **Catching `redirect()` or `error()` inside `try/catch`** | Swallowing SvelteKit control-flow throws | Check `isRedirect(err)` / `isHttpError(err)` or place `throw redirect(...)` outside `try` |

---

## 8. Verification Checklist & Production Audit

- [ ] Every server `load`, action and `+server.ts` endpoint authorizes the record it touches; no access rule lives only in a layout `load`.
- [ ] Forms work with JavaScript disabled, and failed submissions return `fail(...)` with the entered values.
- [ ] `svelte-check --tsconfig ./tsconfig.json` exits with `0` errors and `0` warnings.
- [ ] Zero legacy Svelte 4 reactive labels (`$:`) or untyped `any` catches in new code.
- [ ] All forms use progressive `<form method="POST">` + `use:enhance` + server-side Zod validation returning `fail(...)`.
- [ ] Private credentials imported exclusively via `$env/*/private`; zero SSR module-scoped user singletons.
- [ ] Production adapter configured (`@sveltejs/adapter-node`, `adapter-cloudflare`, or `adapter-vercel`).
- [ ] Vitest component tests (`@testing-library/svelte`) and Playwright E2E journeys pass with Exit Code `0`.

<!-- devskill:eof path=frameworks/frontend/sveltekit.md read-check=2d6041 -->
