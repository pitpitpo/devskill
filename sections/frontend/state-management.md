# 🌐 Modern Frontend State Management Architecture

> **Standard Identifier**: `SEC-FRONTEND-STATE-001`  
> **Status**: Active / Production Standard  
> **Target Audience**: Frontend Architects, React / Next.js Engineers  
> **Classification**: Level 4 Frontend Engineering Guide  
> **Version Policy**: Evergreen — library APIs shown (TanStack Query, Zustand, XState) are illustrative of capabilities; verify the current stable major and its migration notes before copying (`R-281`, `R-282`).  
> **Governing Rules**: **R-032**, **R-040**, **R-110**, **R-141**, **R-217**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Distinguish rigorously between Server State and Client State. Server State is an asynchronous, remotely owned cache requiring deduplication and invalidation (TanStack Query). Client State is ephemeral, local, user-interface state (Zustand / Jotai). Never store remote API responses in global client stores.*

Legacy web applications stored everything in monolithic Redux stores, resulting in thousands of lines of boilerplate reducers, missing cache invalidation, out-of-date data, and complex synchronization bugs. Modern frontend engineering partitions state strictly by origin and lifecycle.

Three working rules follow from the golden rule and resolve most design arguments:

1. **Every piece of state has exactly one owner.** If the same fact lives in two places (a query cache and a store, a URL parameter and a `useState`), the two will disagree eventually and you will write synchronization code that is itself the bug. Pick the owner; everything else reads from it.
2. **Store the minimum; derive the rest.** Anything computable from other state (filtered lists, totals, "is the form dirty", "is anything selected") is a function, not a field (`R-032`).
3. **Choose the narrowest scope that works.** Component state before lifted state, lifted state before context, context before a global store. Widening scope later is a mechanical refactor; narrowing it is archaeology.

---

## 2. Frontend State Taxonomy

```
                   ┌────────────────────────────────────────────────────────┐
                   │                 FRONTEND STATE TAXONOMY                │
                   └──────────────────────────┬─────────────────────────────┘
                                              │
         ┌────────────────────────────────────┴────────────────────────────────────┐
         ▼                                                                         ▼
  ┌──────────────┐                                                          ┌──────────────┐
  │ SERVER STATE │                                                          │ CLIENT STATE │
  │ (Remote/Async│                                                          │ (Local/Sync) │
  ├──────────────┤                                                          ├──────────────┤
  │ Owned by DB  │                                                          │ Owned by UI  │
  │ • Stale-time │                                                          │ • Modal open │
  │ • Cache tags │                                                          │ • Form draft │
  │ • Retries    │                                                          │ • Dark mode  │
  ├──────────────┤                                                          ├──────────────┤
  │ Standard:    │                                                          │ Standard:    │
  │ TanStack Qry │                                                          │ Zustand      │
  └──────────────┘                                                          └──────────────┘
```

The two-way split above is the first cut. In practice client state subdivides further, and each kind has a different natural home.

### 2.1 Six Kinds of State and Where Each Lives

| Kind | Definition | Owner / source of truth | Default tool | Survives reload? | Shareable by link? |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Server state** | A local, possibly stale copy of data the backend owns | The backend | TanStack Query / SWR / RTK Query / framework loaders | Refetched | n/a |
| **URL state** | What the user is looking at: route, filters, sort, page, selected tab, open record | The address bar | Router search params (typed and validated) | Yes | Yes |
| **Form state** | In-progress, uncommitted input plus touched/dirty/error metadata | The form instance | Native form + `FormData`, or a form library | Only with explicit draft persistence | No |
| **Local UI state** | Ephemeral state of one component subtree: open/closed, hover, active index | The component | `useState` / `ref` / `$state` / `signal` | No | No |
| **Global client state** | Client-owned state read by distant parts of the tree: theme, sidebar, toasts, command palette, in-progress wizard | A store | Zustand / Jotai / Pinia / runes module / SignalStore | Opt-in | No |
| **Derived state** | Anything computable from the above | Nobody — it is not stored | Selector / `useMemo` / `computed` / `$derived` | n/a | n/a |

### 2.2 Decision Procedure

Ask the questions in order and stop at the first "yes":

```text
1. Does the backend own it (could another user/device/tab change it)?   -> server-state cache
2. Should Back/Forward, reload, or a pasted link reproduce it?          -> URL
3. Is it uncommitted user input that will be submitted?                 -> form state
4. Can it be computed from state you already have?                      -> derive it, do not store it
5. Is it read or written by only one component subtree?                 -> local component state
6. Is it a multi-step flow with illegal transitions to prevent?         -> state machine (local or global)
7. Otherwise (client-owned, read from distant parts of the tree)        -> global client store
```

Boundary cases that come up repeatedly:

| Case | Resolution | Reasoning |
| :--- | :--- | :--- |
| Selected row IDs in a table | Local state, or URL if selection must survive reload | Selection is client-owned; store IDs only and look rows up in the query cache |
| "Current user" object | Server state (a query with a long `staleTime`) | The backend owns it; roles change server-side |
| Shopping cart | Server state if carts are stored server-side; persisted client store for anonymous carts | Ownership decides; do not keep both without a defined merge at login |
| Draft of an edit form seeded from a query | Form state initialised once from the query | Copying is legitimate here because the draft is intentionally diverging; do not re-seed on background refetch |
| Auth token | Not frontend state at all | Keep it in an `HttpOnly` cookie behind a backend-for-frontend; see `frontend-security.md` in this directory |
| WebSocket-pushed updates | Write into the server-state cache (`setQueryData`) or invalidate | Keeps one source of truth for remote data |

---

## 3. Server State Architecture: TanStack Query (React Query)

The mental model: a query is a subscription to a keyed cache entry. Components do not "fetch"; they declare which key they need, and the cache decides whether a network request is necessary. Two timers govern behaviour and are frequently confused:

- **`staleTime`** — how long data is considered fresh. While fresh, mounting a new observer or refocusing the window does not refetch. The library default of zero means "always revalidate in the background", which is safe but chatty.
- **`gcTime`** — how long an entry with no observers stays in memory before garbage collection. It must be at least as long as any persistence `maxAge`, or restored entries are discarded immediately.

### 3.1 Query Key Factory Pattern
Query keys must be deterministic and centralized to prevent cache collisions and accidental invalidations:

```typescript
// features/orders/keys.ts
export const orderKeys = {
  all: ["orders"] as const,
  lists: () => [...orderKeys.all, "list"] as const,
  list: (filters: OrderFilters) => [...orderKeys.lists(), filters] as const,
  details: () => [...orderKeys.all, "detail"] as const,
  detail: (id: string) => [...orderKeys.details(), id] as const,
};
```

Rules for keys:

- **A key must contain every input the fetcher uses.** If the request depends on `tenantId`, `locale`, or a filter object, it belongs in the key; otherwise two different requests share one cache entry.
- **Order from general to specific.** Invalidation matches by prefix, so `["orders"]` invalidates everything, `["orders", "list"]` only lists, `["orders", "detail", id]` one record.
- **Keys are compared structurally**; object key order does not matter, but `undefined` vs. missing properties and `"1"` vs. `1` do. Normalise filters before building the key.

Co-locate the key with its fetcher and options so call sites cannot pair a key with the wrong function. The `queryOptions` helper gives one typed definition reusable by hooks, prefetching, and `setQueryData`:

```typescript
// features/orders/queries.ts
import { queryOptions } from "@tanstack/react-query";
import { orderKeys } from "./keys";
import { fetchJson } from "@/lib/http";
import type { Order, OrderFilters, Page } from "./types";

const ORDER_STALE_MS = 30_000; // starting point: orders change on the order of minutes; tune per resource

export const orderDetailOptions = (id: string) =>
  queryOptions({
    queryKey: orderKeys.detail(id),
    queryFn: ({ signal }) => fetchJson<Order>(`/api/orders/${encodeURIComponent(id)}`, { signal }),
    staleTime: ORDER_STALE_MS,
  });

export const orderListOptions = (filters: OrderFilters) =>
  queryOptions({
    queryKey: orderKeys.list(filters),
    queryFn: ({ signal }) =>
      fetchJson<Page<Order>>(`/api/orders?${new URLSearchParams(filters).toString()}`, { signal }),
    staleTime: ORDER_STALE_MS,
  });
```

Passing `signal` through to `fetch` matters: when a key changes or the last observer unmounts, the library aborts the in-flight request instead of letting an obsolete response land.

The fetcher must throw on non-2xx responses — the cache only knows a request failed if the promise rejects:

```typescript
// lib/http.ts
export class HttpError extends Error {
  constructor(readonly status: number, readonly body: unknown) {
    super(`HTTP ${status}`);
    this.name = "HttpError";
  }
}

export async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
    credentials: "same-origin",
  });
  const body: unknown = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) throw new HttpError(res.status, body);
  return body as T; // validate with a schema at this boundary when the API is not under your control
}
```

### 3.2 Optimistic Updates Implementation
```typescript
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { orderKeys } from "./keys";

export function useUpdateOrderStatus() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ orderId, status }: { orderId: string; status: string }) => {
      const res = await fetch(`/api/orders/${orderId}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      return res.json();
    },
    // Optimistic Update: Modify cache immediately before network completes
    onMutate: async ({ orderId, status }) => {
      await queryClient.cancelQueries({ queryKey: orderKeys.detail(orderId) });
      const previousOrder = queryClient.getQueryData(orderKeys.detail(orderId));

      queryClient.setQueryData<Order | undefined>(orderKeys.detail(orderId), (old) =>
        old ? { ...old, status } : old
      );

      return { previousOrder, orderId };
    },
    // Rollback if network fails
    onError: (_err, _vars, context) => {
      if (context?.previousOrder) {
        queryClient.setQueryData(
          orderKeys.detail(context.orderId),
          context.previousOrder
        );
      }
    },
    // Invalidate to guarantee synchronization with DB
    onSettled: (_data, _error, variables) => {
      queryClient.invalidateQueries({ queryKey: orderKeys.detail(variables.orderId) });
    },
  });
}
```

Why each step exists — skipping any one produces a specific bug:

| Step | Purpose | Bug if omitted |
| :--- | :--- | :--- |
| `cancelQueries` in `onMutate` | Stops an in-flight refetch from landing after the optimistic write | Old server data overwrites the optimistic value; the UI flickers back |
| Snapshot returned as context | Gives `onError` an exact value to restore | Rollback has to guess, or the wrong state stays on screen |
| `onError` restore | Reverts the UI when the server rejects | The UI shows a change that never happened |
| `onSettled` invalidate | Reconciles with server truth on success and failure | Server-computed fields (timestamps, totals, derived status) stay stale |

Production hardening for the mutation function above: send `Content-Type: application/json`, throw on `!res.ok` (as `fetchJson` does) so `onError` actually fires, and attach an `Idempotency-Key` header generated once per user intent so a retried request cannot apply twice (`R-110`).

**Concurrent mutations on one entity.** If the user toggles twice quickly, the first mutation's `onSettled` invalidation can refetch a value that predates the second mutation and briefly revert it. Guard the invalidation so only the last outstanding mutation for that key triggers it:

```typescript
onSettled: (_data, _error, variables) => {
  const stillMutating = queryClient.isMutating({ mutationKey: ["orders", "status", variables.orderId] });
  if (stillMutating === 1) {
    void queryClient.invalidateQueries({ queryKey: orderKeys.detail(variables.orderId) });
  }
},
```

(The count is `1` because the settling mutation is still registered while its own `onSettled` runs. This requires setting the same `mutationKey` on the mutation.)

**When not to be optimistic.** Use optimistic updates when the action nearly always succeeds and a wrong intermediate display is harmless (toggles, reorder, rename, like). Do not use them when failure is common or the result is server-computed (payments, inventory reservation, permission changes); show a pending state and wait.

**Optimistic list edits** follow the same shape but must update every cached list that could contain the item. `setQueriesData` with the list prefix does that, and `getQueriesData` captures the snapshot:

```typescript
onMutate: async ({ orderId, status }) => {
  await queryClient.cancelQueries({ queryKey: orderKeys.lists() });
  const snapshots = queryClient.getQueriesData<Page<Order>>({ queryKey: orderKeys.lists() });

  queryClient.setQueriesData<Page<Order>>({ queryKey: orderKeys.lists() }, (page) =>
    page
      ? { ...page, items: page.items.map((o) => (o.id === orderId ? { ...o, status } : o)) }
      : page
  );
  return { snapshots };
},
onError: (_err, _vars, context) => {
  context?.snapshots.forEach(([key, data]) => queryClient.setQueryData(key, data));
},
```

An alternative for simple cases is to leave the cache untouched and render the pending value from the mutation's own `variables` while `isPending` is true. Nothing needs rolling back because nothing was written.

### 3.3 Invalidation Strategy

| Situation | Action | Why |
| :--- | :--- | :--- |
| Mutation response contains the full updated entity | `setQueryData(detailKey, response)` then invalidate lists | Saves a round trip for the detail; lists may have changed order or membership |
| Mutation affects membership or ordering of lists | `invalidateQueries({ queryKey: keys.lists() })` | You cannot reliably patch every filtered and sorted list by hand |
| Entity deleted | `removeQueries` for its detail key, invalidate lists | Invalidating a deleted detail triggers a refetch that returns 404 |
| Server push says "order X changed" | Invalidate that key; or `setQueryData` if the event carries the full entity | Keeps one source of truth for remote data |
| User logs out or switches tenant | `queryClient.clear()` | Prevents the next principal from seeing cached data |

`invalidateQueries` marks matching entries stale and refetches only those with active observers; inactive entries refetch when next used. It is therefore cheap to invalidate broadly — prefer over-invalidating a prefix to under-invalidating a hand-picked set.

### 3.4 Pagination and Infinite Lists

For page-number pagination, put the page in the key and keep the previous page on screen while the next loads so the layout does not collapse into a spinner:

```tsx
import { keepPreviousData, useQuery } from "@tanstack/react-query";

export function useOrdersPage(filters: OrderFilters, page: number) {
  return useQuery({
    ...orderListOptions({ ...filters, page: String(page) }),
    placeholderData: keepPreviousData, // isPlaceholderData is true while the new page loads
  });
}
```

For "load more" and infinite scroll, use a cursor from the server rather than an offset: offsets skip or duplicate rows when items are inserted between requests.

```tsx
import { useInfiniteQuery } from "@tanstack/react-query";

interface CursorPage<T> {
  items: T[];
  nextCursor: string | null;
}

const MAX_PAGES_IN_MEMORY = 10; // bounds memory and refetch cost; a refetch re-requests every retained page

export function useOrderFeed(filters: OrderFilters) {
  return useInfiniteQuery({
    queryKey: [...orderKeys.lists(), "infinite", filters] as const,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) => {
      const params = new URLSearchParams(filters);
      if (pageParam) params.set("cursor", pageParam);
      return fetchJson<CursorPage<Order>>(`/api/orders?${params.toString()}`, { signal });
    },
    getNextPageParam: (lastPage) => lastPage.nextCursor ?? undefined,
    maxPages: MAX_PAGES_IN_MEMORY,
  });
}
```

Notes: render with `data.pages.flatMap((p) => p.items)`; trigger `fetchNextPage()` from an `IntersectionObserver` sentinel and guard with `hasNextPage && !isFetchingNextPage`; long lists additionally need windowing (virtualization) or the DOM, not the cache, becomes the bottleneck. When `maxPages` is set and the user can scroll back, also supply `getPreviousPageParam`.

### 3.5 Prefetching

Prefetch when intent is visible before navigation: hover or focus on a link, the next page of a table, the next wizard step. It reuses the same options object, so it cannot drift from the hook:

```tsx
function OrderLink({ id, children }: { id: string; children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const prefetch = () => void queryClient.prefetchQuery(orderDetailOptions(id));
  return (
    <a href={`/orders/${id}`} onMouseEnter={prefetch} onFocus={prefetch}>
      {children}
    </a>
  );
}
```

`prefetchQuery` does nothing if fresh data is already cached, so it is safe to call repeatedly. It only helps if `staleTime` is greater than zero; otherwise the destination refetches on mount anyway. Do not prefetch on hover for expensive endpoints or on touch devices where hover does not exist — use viewport-based or route-level prefetching there.

### 3.6 SSR, Hydration and Streaming

The rule that prevents cross-user data leaks: **one `QueryClient` per request on the server, one per browser session on the client** (`R-141`). A module-level client on the server is shared by every concurrent request.

```tsx
// app/get-query-client.ts
import { QueryClient, isServer } from "@tanstack/react-query";

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      // Above zero so the client does not immediately refetch what the server just rendered.
      queries: { staleTime: 60_000 },
    },
  });
}

let browserClient: QueryClient | undefined;

export function getQueryClient() {
  if (isServer) return makeQueryClient(); // never reuse across requests
  browserClient ??= makeQueryClient();
  return browserClient;
}
```

```tsx
// app/orders/[id]/page.tsx (React Server Component)
import { dehydrate, HydrationBoundary } from "@tanstack/react-query";
import { getQueryClient } from "@/app/get-query-client";
import { orderDetailOptions } from "@/features/orders/queries";
import { OrderDetail } from "./order-detail"; // client component calling useSuspenseQuery(orderDetailOptions(id))

export default async function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const queryClient = getQueryClient();
  await queryClient.prefetchQuery(orderDetailOptions(id));

  return (
    <HydrationBoundary state={dehydrate(queryClient)}>
      <OrderDetail id={id} />
    </HydrationBoundary>
  );
}
```

Decision: with a framework that already has loaders or server components, fetch read-only data there and pass it down; add the client cache only for data that needs client-side refetching, polling, optimistic mutation, or infinite pagination. Running both for the same data means two caches to invalidate.

Hydration-mismatch causes specific to state: reading `localStorage`, `window.matchMedia`, the time zone, or `Date.now()` during render. The server cannot know these values, so render a stable default and switch after mount (or carry the value in a cookie so the server can render it).

---

## 4. Global Client State Architecture: Zustand, Pinia & Signals

When state is strictly ephemeral and shared across multiple UI components (e.g., active modal state, user preferences, sidebar collapse):

- **React / Next.js**: Zustand (with atomic selectors) or Jotai.
- **Vue / Nuxt**: Pinia Setup Stores (`defineStore`).
- **Svelte (runes)**: Shared `.svelte.ts` Runes classes/modules (`$state` / `$derived`).
- **Angular (signals)**: NgRx SignalStore (`signalStore`, `withState`, `withComputed`, `withMethods`).
- **SolidJS**: `createStore` with `produce` / `reconcile`.
- **URL State (All Frameworks)**: Keep search filters, sort order, pagination, and active tab in URL query parameters (`nuqs`, router search params) so state survives reloads and link sharing.

```typescript
import { create } from "zustand";
import { devtools, persist } from "zustand/middleware";

interface UIState {
  isSidebarOpen: boolean;
  theme: "light" | "dark" | "system";
  toggleSidebar: () => void;
  setTheme: (theme: "light" | "dark" | "system") => void;
}

export const useUIStore = create<UIState>()(
  devtools(
    persist(
      (set) => ({
        isSidebarOpen: true,
        theme: "system",
        toggleSidebar: () => set((state) => ({ isSidebarOpen: !state.isSidebarOpen })),
        setTheme: (theme) => set({ theme }),
      }),
      { name: "ui-preferences-storage" }
    )
  )
);
```

### 4.1 Store Design and Selector Performance

A store notifies every subscriber on every change; the selector decides whether that subscriber re-renders, by comparing the selected value with the previous one using `Object.is`. Three consequences:

```tsx
import { useShallow } from "zustand/react/shallow";

// 1. Atomic selector: re-renders only when this one primitive changes.
const isSidebarOpen = useUIStore((s) => s.isSidebarOpen);

// 2. Selecting an action: actions are stable references, so this never causes a re-render.
const toggleSidebar = useUIStore((s) => s.toggleSidebar);

// 3. Selecting several fields: a fresh object literal fails Object.is every time,
//    so wrap the selector to compare field-by-field instead.
const { theme, setTheme } = useUIStore(
  useShallow((s) => ({ theme: s.theme, setTheme: s.setTheme }))
);
```

Design rules:

- **One store per concern, not one per app.** A UI-preferences store, a toast store, and a wizard store change for different reasons and persist differently. Small stores also make "subscribe to everything" less harmful when someone forgets a selector.
- **Never compute inside a selector in a way that allocates** (`s.items.filter(...)` returns a new array each call, which re-renders on every store change and can loop in strict subscription APIs). Select the raw inputs and derive with `useMemo`, or use a memoized selector.
- **Expose intent-named actions** (`dismissToast(id)`), not generic setters (`setState(partial)`). Actions are where invariants live and what shows up readable in devtools.
- **Keep non-serializable values out** (DOM nodes, class instances, promises) if the store is persisted or inspected.
- **React Context is dependency injection, not a store.** Every consumer re-renders when the context value changes, with no selector mechanism. It is appropriate for rarely-changing values (theme, locale, current tenant, a store instance) and wrong for fast-changing ones.

### 4.2 Per-Request Stores for SSR

A module-level `create()` store is a process-wide singleton. On a server that renders for many users it leaks one user's state into another's response. Create the store per request (and per provider on the client) and distribute it through context:

```tsx
"use client";
import { createContext, useContext, useState, type ReactNode } from "react";
import { createStore, useStore, type StoreApi } from "zustand";

interface CartUIState {
  drawerOpen: boolean;
  openDrawer: () => void;
  closeDrawer: () => void;
}

const createCartUIStore = (initial: Pick<CartUIState, "drawerOpen">) =>
  createStore<CartUIState>()((set) => ({
    ...initial,
    openDrawer: () => set({ drawerOpen: true }),
    closeDrawer: () => set({ drawerOpen: false }),
  }));

const CartUIContext = createContext<StoreApi<CartUIState> | null>(null);

export function CartUIProvider({ children }: { children: ReactNode }) {
  const [store] = useState(() => createCartUIStore({ drawerOpen: false }));
  return <CartUIContext.Provider value={store}>{children}</CartUIContext.Provider>;
}

export function useCartUI<T>(selector: (s: CartUIState) => T): T {
  const store = useContext(CartUIContext);
  if (!store) throw new Error("useCartUI must be used inside CartUIProvider");
  return useStore(store, selector);
}
```

### 4.3 URL as State

If the user would expect Back, reload, or a pasted link to restore it, it belongs in the URL. Treat search params as untrusted external input: parse and validate them through a schema with defaults, and never let an invalid value throw during render.

```typescript
// features/orders/search-params.ts — framework-agnostic
import { z } from "zod";

const ORDER_STATUSES = ["open", "paid", "shipped", "cancelled"] as const;
const DEFAULT_PAGE_SIZE = 25;
const MAX_PAGE_SIZE = 100; // cap so a hand-edited URL cannot request an unbounded page

export const orderSearchSchema = z.object({
  q: z.string().trim().max(200).catch(""),
  status: z.enum(ORDER_STATUSES).optional().catch(undefined),
  sort: z.enum(["created_desc", "created_asc", "total_desc"]).catch("created_desc"),
  page: z.coerce.number().int().min(1).catch(1),
  size: z.coerce.number().int().min(1).max(MAX_PAGE_SIZE).catch(DEFAULT_PAGE_SIZE),
});

export type OrderSearch = z.infer<typeof orderSearchSchema>;

export function parseOrderSearch(params: URLSearchParams): OrderSearch {
  return orderSearchSchema.parse(Object.fromEntries(params));
}

/** Serialise omitting defaults so URLs stay short and canonical. */
export function toOrderSearchParams(search: OrderSearch): URLSearchParams {
  const defaults = orderSearchSchema.parse({});
  const out = new URLSearchParams();
  for (const [key, value] of Object.entries(search)) {
    if (value !== undefined && value !== defaults[key as keyof OrderSearch]) out.set(key, String(value));
  }
  out.sort(); // stable order -> stable cache keys and shareable links
  return out;
}
```

Operational rules:

- **Push vs. replace.** Push a history entry for discrete navigations (changing page, opening a record). Replace for continuous input (typing in a search box, dragging a slider) or Back becomes unusable.
- **Debounce the URL write, not the input.** Keep the text box controlled by local state for immediate feedback; write to the URL after a short pause (a few hundred milliseconds is a common starting point), and let the URL drive the query key.
- **Reset dependent params.** Changing a filter must reset `page` to 1, in the same navigation.
- **The URL is public.** It lands in browser history, server logs, analytics, and `Referer` headers. No tokens, no personal data, no large blobs. Keep it well under a couple of thousand characters; beyond that, persist the view server-side and put its ID in the URL.

### 4.4 State Machines for Complex Flows

Boolean flags multiply: `isLoading`, `isError`, `isSuccess`, and `isRetrying` give sixteen combinations of which perhaps five are legal. Model the flow as a finite set of named states with explicit transitions instead, so illegal states cannot be represented (`R-217`).

Use a machine when at least one holds: the flow has more than three or four steps; transitions depend on guards ("only if payment authorised"); there are timeouts, retries, or cancellation; or the same event means different things in different states. For a simple fetch or a toggle, a machine is overhead.

**Level 1 — discriminated union + pure reducer** (no library; often sufficient):

```typescript
type UploadState =
  | { status: "idle" }
  | { status: "uploading"; file: File; progress: number }
  | { status: "failed"; file: File; message: string; attempts: number }
  | { status: "done"; url: string };

type UploadEvent =
  | { type: "SELECT"; file: File }
  | { type: "PROGRESS"; progress: number }
  | { type: "FAIL"; message: string }
  | { type: "RETRY" }
  | { type: "SUCCEED"; url: string }
  | { type: "RESET" };

const MAX_UPLOAD_ATTEMPTS = 3;

export function uploadReducer(state: UploadState, event: UploadEvent): UploadState {
  switch (state.status) {
    case "idle":
      return event.type === "SELECT" ? { status: "uploading", file: event.file, progress: 0 } : state;
    case "uploading":
      if (event.type === "PROGRESS") return { ...state, progress: event.progress };
      if (event.type === "SUCCEED") return { status: "done", url: event.url };
      if (event.type === "FAIL") return { status: "failed", file: state.file, message: event.message, attempts: 1 };
      return state;
    case "failed":
      if (event.type === "RETRY" && state.attempts < MAX_UPLOAD_ATTEMPTS) {
        return { status: "uploading", file: state.file, progress: 0 };
      }
      return event.type === "RESET" ? { status: "idle" } : state;
    case "done":
      return event.type === "RESET" ? { status: "idle" } : state;
  }
}
```

Events that are not valid in the current state are ignored rather than half-applied, and the reducer is a pure function that can be tested exhaustively without rendering anything (`R-040`).

**Level 2 — statechart library (XState-style)** when you need invoked async work, delayed transitions, hierarchical or parallel states, or a visualisable definition:

```typescript
import { assign, fromPromise, setup } from "xstate";

interface CheckoutContext {
  cartId: string;
  orderId: string | null;
  attempts: number;
}

type CheckoutEvent =
  | { type: "NEXT" }
  | { type: "BACK" }
  | { type: "SUBMIT" }
  | { type: "RETRY" };

const MAX_SUBMIT_ATTEMPTS = 3;

export const checkoutMachine = setup({
  types: {
    context: {} as CheckoutContext,
    events: {} as CheckoutEvent,
    input: {} as { cartId: string },
  },
  actors: {
    placeOrder: fromPromise<{ orderId: string }, { cartId: string }>(async ({ input }) => {
      const res = await fetch("/api/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": input.cartId },
        body: JSON.stringify({ cartId: input.cartId }),
      });
      if (!res.ok) throw new Error(`Order failed with status ${res.status}`);
      return (await res.json()) as { orderId: string };
    }),
  },
  guards: {
    canRetry: ({ context }) => context.attempts < MAX_SUBMIT_ATTEMPTS,
  },
}).createMachine({
  id: "checkout",
  initial: "shipping",
  context: ({ input }) => ({ cartId: input.cartId, orderId: null, attempts: 0 }),
  states: {
    shipping: { on: { NEXT: "payment" } },
    payment: { on: { NEXT: "review", BACK: "shipping" } },
    review: { on: { SUBMIT: "submitting", BACK: "payment" } },
    submitting: {
      invoke: {
        src: "placeOrder",
        input: ({ context }) => ({ cartId: context.cartId }),
        onDone: {
          target: "confirmed",
          actions: assign({ orderId: ({ event }) => event.output.orderId }),
        },
        onError: {
          target: "failed",
          actions: assign({ attempts: ({ context }) => context.attempts + 1 }),
        },
      },
    },
    failed: { on: { RETRY: { target: "submitting", guard: "canRetry" }, BACK: "review" } },
    confirmed: { type: "final" },
  },
});
```

Note what the structure makes impossible: there is no `SUBMIT` transition out of `submitting`, so a double click cannot place two orders; the idempotency key covers the network-retry case. Keep the machine as the owner of *flow* state only — field values remain form state, and the order itself becomes server state once created.

### 4.5 Signals and Fine-Grained Reactivity Across Frameworks

Signals are reactive values that track their readers automatically. Updating a signal re-runs only the computations and DOM bindings that read it, instead of re-rendering a component subtree and diffing. The vocabulary differs per framework but the three primitives are the same:

| Framework | Writable state | Derived (cached, lazy) | Side effect | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **SolidJS** | `createSignal` / `createStore` | `createMemo` | `createEffect` | Components run once; do not destructure props (it breaks tracking) |
| **Vue** | `ref` / `reactive` | `computed` | `watch` / `watchEffect` | Destructuring a `reactive` object loses reactivity; use `toRefs` or `storeToRefs` |
| **Svelte (runes)** | `$state` | `$derived` | `$effect` | Shared state lives in `.svelte.ts` modules; export an object or accessor, not a reassigned primitive |
| **Angular** | `signal` | `computed` | `effect` | `effect` is for bridging to non-reactive APIs, not for propagating state |
| **Preact / standalone** | `signal` | `computed` | `effect` | Usable outside components |
| **React** | `useState` / external store via `useSyncExternalStore` | `useMemo` / selector | `useEffect` | No built-in signals; granularity comes from selectors and, where enabled, an optimizing compiler |

Rules that hold in every signals system:

1. **Derivations are pure.** A `computed` must not write to other signals; it should only read and return.
2. **Effects are for the outside world** (DOM APIs, storage, network, analytics), not for copying one signal into another. If an effect's only job is to set state, it should have been a derivation.
3. **Read inside the reactive scope.** A value read outside a tracking context (destructured at module top level, read before an `await`) is a one-time snapshot.
4. **Batch related writes** where the framework does not do it automatically, so dependents recompute once.

A cross-framework standard for signals has been proposed at TC39; treat it as a direction to watch and verify its current stage before depending on it.

### 4.6 Persistence and Cross-Tab Synchronisation

Persist only what the user would be annoyed to lose and what is safe to store in plaintext on a shared machine. Web storage is readable by any script running on the origin, including injected ones.

| Data | Persist? | Where |
| :--- | :--- | :--- |
| Theme, density, sidebar, dismissed hints | Yes | `localStorage` (or a cookie if the server must render it without a flash) |
| Unsaved form drafts | Yes, with expiry and a visible "restored draft" notice | `localStorage` for small drafts; IndexedDB for large or structured ones |
| Server data for offline use | Sometimes | IndexedDB via the query cache's persistence plugin, with a `maxAge` and a cache-busting version string |
| Tokens, personal data, anything regulated | No | Server session; see `frontend-security.md` in this directory |

Persisted state is a schema that old clients will hand back to new code. Version it and migrate it, and persist a whitelist rather than the whole store:

```typescript
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

type Theme = "light" | "dark" | "system";
type Density = "comfortable" | "compact";

interface PreferencesState {
  theme: Theme;
  density: Density;
  commandPaletteOpen: boolean; // transient: must not be persisted
  setTheme: (theme: Theme) => void;
  setDensity: (density: Density) => void;
}

const PREFERENCES_VERSION = 2;

export const usePreferences = create<PreferencesState>()(
  persist(
    (set) => ({
      theme: "system",
      density: "comfortable",
      commandPaletteOpen: false,
      setTheme: (theme) => set({ theme }),
      setDensity: (density) => set({ density }),
    }),
    {
      name: "app.preferences",
      version: PREFERENCES_VERSION,
      storage: createJSONStorage(() => localStorage),
      partialize: (s) => ({ theme: s.theme, density: s.density }),
      migrate: (persisted, fromVersion) => {
        const state = persisted as { theme?: Theme; compact?: boolean; density?: Density };
        if (fromVersion < 2) {
          // v1 stored a boolean `compact`; v2 stores a `density` enum.
          return { theme: state.theme ?? "system", density: state.compact ? "compact" : "comfortable" };
        }
        return state;
      },
    }
  )
);
```

Storage access can throw (private browsing modes, quota exceeded, storage disabled by policy). Wrap raw `localStorage` calls, and treat a read failure as "no persisted state" rather than an application error.

**Cross-tab sync.** Two mechanisms exist and they solve different problems:

- The `storage` event fires in *other* same-origin tabs when `localStorage` changes. It is enough to keep persisted preferences aligned: on the event, rehydrate the store.
- `BroadcastChannel` carries arbitrary messages between same-origin contexts and does not require persisting anything. Use it for "logged out", "cart changed, refetch", or "tenant switched".

```typescript
// lib/cross-tab.ts
import type { QueryClient } from "@tanstack/react-query";
import { usePreferences } from "@/stores/preferences";

type TabMessage = { type: "signed-out" } | { type: "invalidate"; queryKey: readonly unknown[] };

const CHANNEL_NAME = "app.sync";

export function startCrossTabSync(queryClient: QueryClient, onSignedOut: () => void): () => void {
  const channel = new BroadcastChannel(CHANNEL_NAME);

  channel.onmessage = (event: MessageEvent<TabMessage>) => {
    const message = event.data;
    if (message.type === "signed-out") {
      queryClient.clear();
      onSignedOut();
    } else if (message.type === "invalidate") {
      void queryClient.invalidateQueries({ queryKey: message.queryKey });
    }
  };

  const onStorage = (event: StorageEvent) => {
    if (event.key === "app.preferences") void usePreferences.persist.rehydrate();
  };
  window.addEventListener("storage", onStorage);

  return () => {
    channel.close();
    window.removeEventListener("storage", onStorage);
  };
}

export function announce(message: TabMessage): void {
  const channel = new BroadcastChannel(CHANNEL_NAME);
  channel.postMessage(message);
  channel.close();
}
```

Send *signals to refetch*, not payloads: each tab then reads authoritative data from the server, and a tab running older code cannot be handed a shape it does not understand. A sender does not receive its own `BroadcastChannel` messages, so there is no echo loop to guard against.

---

## 5. Security & Performance Considerations

| Area | Focus | Standard Guideline |
| :--- | :--- | :--- |
| **Sensitive State Storage** | Token Protection | Never persist authentication tokens or PII in unencrypted `localStorage` |
| **Selector Subscriptions** | Render Performance | Always pass atomic selector functions (`useStore(s => s.item)`) to prevent full-tree re-renders |
| **Query Deduplication** | Network Saturation | Configure `staleTime: 60000` to prevent redundant network fetches on tab focus |
| **SSR Store Isolation** | Multi-User Leaks | Never use module-scoped singleton client stores on the server; create per-request instances |
| **Cache Lifetime on Sign-Out** | Data Remanence | Call `queryClient.clear()`, reset stores, and delete persisted caches on logout and tenant switch; broadcast the event to other tabs |
| **Dehydrated State in HTML** | Over-Exposure | Everything prefetched on the server is serialized into the page; prefetch only what this user may see and never fields the UI merely "hides" |
| **URL Parameters** | Injection / Leakage | Validate search params with a schema; never place secrets or personal data in the URL |
| **Persisted State Trust** | Tampering | Treat rehydrated state as user-editable input; never read authorization decisions (roles, feature entitlements) from it |
| **Devtools in Production** | Information Disclosure | Gate store/query devtools behind a development build check so they are not shipped to users |

The `staleTime: 60000` figure is a starting point, not a constant: choose per resource from how quickly the data changes and what a stale read costs. Reference data (countries, plans) can be fresh for hours; a collaborative document or a stock level may need seconds plus server push. Set a conservative global default and override in each `queryOptions` definition.

**Render performance diagnosis order**: (1) record with the framework profiler and find which components re-render on the interaction; (2) check whether they subscribe too broadly (whole store, whole context, un-memoized selector); (3) only then add memoization. Memoizing without step 2 hides a subscription problem behind comparison cost.

---

## 6. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Duplicating Server Data in Client Store** | Copying TanStack Query data into Zustand/Pinia | Out-of-sync state, double rendering, cache invalidation bugs | Read directly from server cache; use client store only for UI state |
| **Missing Selector Optimization** | Calling `const store = useStore()` | Component re-renders on ANY store update, even unrelated fields | Use precise selectors: `const isSidebarOpen = useStore(s => s.isSidebarOpen)` |
| **Zero Stale-Time Default** | Leaving `staleTime: 0` in TanStack Query | Unnecessary network requests triggered on every window focus | Set default `staleTime` to at least 30–60 seconds for general resources |
| **Effect-Synced Derived State** | Using `useEffect`/`watch` to mirror state into another state | Extra render pass, race conditions, stale intermediate frames | Compute derived values directly (`computed`, `$derived`, `createMemo`) |
| **Derived Values Stored in the Store** | Keeping `filteredItems`, `total`, or `isValid` as fields updated by every action | One forgotten update path leaves the field stale; bugs appear only on rare action orders | Store inputs only; expose derivations as selectors or computed values |
| **Effects as a Data-Flow Mechanism** | Chains of effects where A sets B, B's effect sets C | Cascading renders, order-dependent bugs, infinite loops under strict mode | Compute in the event handler that caused the change, or derive during render |
| **Fetch-in-Effect Without Cancellation** | `useEffect(() => { fetch(...).then(setData) }, [id])` | A slow response for an old `id` overwrites the newer one; no dedup, retry, or cache | Use the server-state cache; if you must hand-roll, abort on cleanup |
| **Incomplete Query Keys** | A variable used by `queryFn` is absent from the key | Changing the variable shows the previous variable's data | Key includes every fetcher input; enable the query lint plugin's exhaustive-deps rule |
| **Copying Props into State** | `useState(props.value)` to "initialise" | Later prop changes are silently ignored | Use the prop directly; if a resettable draft is intended, reset it with a `key` |
| **Boolean Flag Soup** | Independent `isLoading`/`isError`/`isOpen` flags for one flow | Impossible combinations render (spinner plus error plus stale data) | A single `status` union or a state machine |
| **Persisting the Whole Store** | `persist` without `partialize`/`version` | Transient UI reopens after reload; a deploy that changes the shape crashes returning users | Whitelist fields, version the payload, write `migrate` |
| **Context as a High-Frequency Store** | Rapidly changing value placed in a React context | Every consumer re-renders on every change | A store with selectors, or split contexts by change rate |
| **Two-Way URL/State Sync** | An effect copies URL to state and another copies state to URL | Loops, lost history entries, Back button that does nothing | The URL is the owner; components read it and navigate to change it |
| **Optimistic Update Without Rollback** | `setQueryData` in `onMutate` with no `onError` | UI permanently shows a change the server rejected | Snapshot, restore on error, invalidate on settle |

Worked example of the most common one — derived state mirrored through an effect, and its fix:

```tsx
// Anti-pattern: a second state kept "in sync" by an effect.
// Renders once with a stale `visible`, then again after the effect runs.
function OrderTableSynced({ orders, status }: { orders: Order[]; status: string | null }) {
  const [visible, setVisible] = useState<Order[]>([]);
  useEffect(() => {
    setVisible(status ? orders.filter((o) => o.status === status) : orders);
  }, [orders, status]);
  return <OrderRows rows={visible} />;
}

// Remediated: derive during render; memoize only if profiling shows the filter is expensive.
function OrderTable({ orders, status }: { orders: Order[]; status: string | null }) {
  const visible = useMemo(
    () => (status ? orders.filter((o) => o.status === status) : orders),
    [orders, status]
  );
  return <OrderRows rows={visible} />;
}
```

---

## 7. Verification Checklist & Production Audit

- [ ] All remote server data is managed via server cache (TanStack Query / framework loaders); no API data duplicated in client stores.
- [ ] Query keys use the centralized Query Key Factory (`queryOptions`) pattern.
- [ ] Mutations with user-visible effects employ optimistic updates with rollback guards.
- [ ] Filters, pagination, and sort order are persisted in URL search parameters.
- [ ] State selector hooks (`useUIStore(state => state.isSidebarOpen)`) prevent unnecessary re-renders.
- [ ] Zero SSR module-level singleton stores leaking state across requests.
- [ ] Every query key contains every variable its fetcher reads; fetchers throw on non-2xx and forward the abort `signal`.
- [ ] Each resource has a deliberate `staleTime`; `gcTime` is not shorter than any persistence `maxAge`.
- [ ] Optimistic mutations cancel in-flight queries, snapshot, roll back on error, and invalidate on settle; non-idempotent ones send an idempotency key.
- [ ] Infinite lists use server cursors, bound retained pages, and virtualize long DOM lists.
- [ ] URL search params are parsed through a schema with safe defaults; continuous inputs replace rather than push history.
- [ ] Flows with more than a few steps or guarded transitions are modelled as a status union or state machine, with reducer/machine unit tests covering illegal events.
- [ ] No store field is computable from other fields; no effect exists whose only job is to set state from other state.
- [ ] Persisted stores whitelist fields, carry a version, and have a tested migration from the previous version.
- [ ] Sign-out and tenant switch clear the query cache, reset stores, purge persisted caches, and notify other tabs.
- [ ] No tokens, personal data, or authorization decisions live in web storage, the URL, or dehydrated HTML beyond what the user may see.
- [ ] Server and first client render agree: no browser-only values (storage, time zone, media queries) read during the initial render.

<!-- devskill:eof path=sections/frontend/state-management.md read-check=289b95 -->
