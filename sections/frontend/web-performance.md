# ⚡ Web Performance & Core Web Vitals (CWV) Industrial Engineering

> **Standard Identifier**: `SEC-FRONTEND-PERF-001`  
> **Status**: Active / Production Standard  
> **Target Audience**: Frontend Engineers, Full-Stack Developers, Web Architects  
> **Classification**: Level 4 Core Systems Knowledge Base  
> **Version Policy**: Evergreen — metric definitions, thresholds, and browser API availability evolve; verify against current web.dev / MDN documentation and current tool releases before asserting support (`R-281`, `R-282`).  
> **Governing Rules**: **R-131**, **R-132**, **R-133**, **R-141**, **R-212**  

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *Web performance directly impacts conversion, user retention, and organic search rankings. Fast by default is not an afterthought—it requires strict architectural constraints on payload size, main-thread execution time, and layout stability.*

Google's Core Web Vitals (CWV) define the empirical thresholds for real-user experience (CrUX). Failing these metrics harms SEO visibility and user trust:
- **LCP (Largest Contentful Paint)**: Loading speed ($\le 2.5\text{s}$)
- **INP (Interaction to Next Paint)**: Interactivity & input responsiveness ($\le 200\text{ms}$)
- **CLS (Cumulative Layout Shift)**: Visual stability ($\le 0.1$)

This guide details optimization strategies, code splitting, asset pipelines, and automated CI auditing.

Each metric is assessed at the **75th percentile of real page views**, segmented by mobile and desktop (`R-131`). That detail drives method: a page that is fast on a developer laptop can fail because a quarter of visits come from mid-range phones on congested networks. The working discipline is therefore:

1. **Measure in the field first** to learn which metric fails, on which page type, for which device class.
2. **Reproduce in the lab** under throttling to find the cause.
3. **Fix the largest contributor**, not the easiest one.
4. **Confirm in the field**; lab improvement that does not move the field percentile was not the bottleneck (`R-212`).

| Metric | Good | Needs improvement | Poor | Lab proxy |
| :--- | :--- | :--- | :--- | :--- |
| LCP | ≤ 2.5 s | 2.5–4.0 s | > 4.0 s | LCP under throttling |
| INP | ≤ 200 ms | 200–500 ms | > 500 ms | Total Blocking Time (no real interactions in a lab load) |
| CLS | ≤ 0.1 | 0.1–0.25 | > 0.25 | CLS during load only (misses post-load shifts) |

Supporting diagnostics that are not Core Web Vitals but explain them: **TTFB** (server and network before the first byte; a commonly used "good" guide is under roughly 0.8 s) and **FCP** (first content painted).

---

## 2. Core Web Vitals Optimization Architecture

```
                    ┌────────────────────────────────────────────────────────┐
                    │               CORE WEB VITALS PILLARS                  │
                    └──────────────────────────┬─────────────────────────────┘
                                               │
          ┌────────────────────────────────────┼────────────────────────────────────┐
          ▼                                    ▼                                    ▼
   ┌──────────────┐                     ┌──────────────┐                     ┌──────────────┐
   │     LCP      │                     │     INP      │                     │     CLS      │
   │  (Loading)   │                     │(Interactivity│                     │ (Stability)  │
   ├──────────────┤                     ├──────────────┤                     ├──────────────┤
   │ Target:      │                     │ Target:      │                     │ Target:      │
   │ <= 2.5s      │                     │ <= 200ms     │                     │ <= 0.1       │
   ├──────────────┤                     ├──────────────┤                     ├──────────────┤
   │ • Priority   │                     │ • Yield to   │                     │ • Explicit   │
   │   Hints      │                     │   Main Thread│                     │   Dimensions │
   │ • AVIF/WebP  │                     │ • Debounce / │                     │ • CSS Aspect │
   │ • Font Pre-  │                     │   Throttle   │                     │   Ratio      │
   │   loading    │                     │ • Web Worker │                     │ • Font-      │
   │ • CDN Edge   │                     │   Offloading │                     │   Display    │
   └──────────────┘                     └──────────────┘                     └──────────────┘
```

### 2.1 Rendering Strategy Decision Table

The rendering strategy sets the ceiling for LCP and the floor for JavaScript cost before any tuning happens. Choose per route, not per application.

| Strategy | HTML produced | Best for | LCP profile | JS / INP profile | Main cost |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **SSG** (static generation) | At build | Marketing, docs, blogs; content identical for all users | Best: served from CDN edge | Depends on hydration size | Rebuild to update; build time grows with page count |
| **ISR / on-demand revalidation** | At build, regenerated in background or on a trigger | Catalogues, listings; content changes in minutes to hours | Same as SSG on a cache hit | Same as SSG | Some users see stale content; needs an invalidation design |
| **SSR** (per request) | On each request | Personalised or frequently changing pages that need SEO | Bounded by TTFB: slowest data dependency blocks the first byte | Full hydration cost | Server compute per request; requires caching discipline |
| **Streaming SSR** | Shell immediately, slow regions later | SSR pages with one or two slow data sources | Good if the LCP element is in the shell | Can hydrate progressively | Status code and headers are committed before late errors; harder error handling |
| **CSR** (client rendering / SPA) | Empty shell, rendered by JS | Authenticated dashboards, tools behind login, no SEO need | Worst: content waits for JS download, parse, execute, then data | All logic on the main thread | Blank or skeleton first paint on slow devices |
| **Islands / partial hydration** | Static HTML with isolated interactive components | Content-heavy pages with a few widgets | Like SSG | Best: only islands ship JS | Cross-island state sharing is more awkward |
| **Server components** | Server-rendered tree; only client-marked components ship JS | App-like sites wanting SSR without shipping all component code | Like SSR / streaming | Reduced: server-only components add no client JS | Framework coupling; a server/client boundary to reason about |

Decision shortcuts:

```text
Same content for everyone, changes rarely?            -> SSG
Same for everyone, changes often / too many pages?    -> ISR or CDN-cached SSR with revalidation
Per-user content that must be indexable or fast?      -> SSR, streamed if any data source is slow
Mostly static page with a few interactive widgets?    -> islands
Behind login, highly interactive, long sessions?      -> CSR is acceptable; invest in INP and code splitting
```

The specific failure to avoid: SSR that awaits every data source before sending anything. One slow query then delays TTFB, FCP and LCP for the entire page. Stream it, cache it, or move that region to the client.

---

## 3. Pillar-by-Pillar Engineering Mitigations

### 3.1 Largest Contentful Paint (LCP) $\le 2.5\text{s}$
LCP measures when the largest visual element in the viewport renders (hero image, video poster, or large heading block).

#### Diagnosis workflow

LCP time decomposes into four consecutive phases. Find which one dominates before changing anything; the fixes do not overlap.

| Phase | What it is | Typical cause when large | Fix |
| :--- | :--- | :--- | :--- |
| **TTFB** | Navigation start to first byte of HTML | Slow origin, no CDN/HTML caching, redirect chains, blocking SSR data | Cache HTML at the edge, remove redirects, stream SSR, fix slow queries |
| **Resource load delay** | First byte until the browser *starts* fetching the LCP resource | Image is discovered late: set by CSS `background-image`, injected by JS, `loading="lazy"`, or queued behind other requests | Put the `<img>` in the initial HTML, `fetchpriority="high"`, preload if it must be a CSS background |
| **Resource load duration** | Time to download the LCP resource | Oversized image, wrong format, no CDN, cross-origin connection setup | Responsive `srcset`, AVIF/WebP, right-size, same-origin or `preconnect` |
| **Element render delay** | Download finished until painted | Render-blocking CSS/JS, a long task, hydration, web-font blocking for text LCP | Inline critical CSS, `defer` scripts, reduce main-thread work, `font-display` |

Steps: (1) from field data, identify the LCP element and the phase split (the attribution build of the `web-vitals` library reports both; see §5.1); (2) in the lab, record a throttled trace and confirm the same element; (3) if the element is an image, check its request row: when did it start, at what priority, how long did it take; (4) if the element is text, look at render-blocking resources and font loading.

A useful sanity ratio: on a well-optimised page most of the LCP budget is spent in TTFB and resource download; load delay and render delay should each be small. A large load delay nearly always means a discovery problem.

#### Mitigations:
1. **Priority Hints**: Tag hero images with `fetchpriority="high"` and `loading="eager"`:
   ```html
   <link rel="preload" as="image" href="/hero.avif" type="image/avif" fetchpriority="high" />
   <img src="/hero.avif" alt="Hero Banner" fetchpriority="high" loading="eager" decoding="async" />
   ```
2. **Next-Gen Formats**: Deliver AVIF (primary) and WebP (fallback) with responsive `srcset`:
   ```html
   <picture>
     <source srcset="/hero-800.avif 800w, /hero-1600.avif 1600w" type="image/avif" />
     <source srcset="/hero-800.webp 800w, /hero-1600.webp 1600w" type="image/webp" />
     <img src="/hero-800.jpg" alt="Hero Banner" width="1600" height="900" />
   </picture>
   ```
3. **Self-Hosted Zero-Shift Fonts**: Preload primary Latin font subsets with `font-display: swap`:
   ```html
   <link rel="preload" href="/fonts/inter-subset.woff2" as="font" type="font/woff2" crossorigin />
   ```

Notes on the above: a preload is only needed when the image is *not* discoverable in the HTML (CSS background, client-rendered); if the `<img>` is in the markup, `fetchpriority="high"` alone is sufficient and a redundant preload just adds bytes. Use `fetchpriority="high"` on one, at most two, images per page — raising everything raises nothing. When a responsive hero must be preloaded, mirror its candidates so the browser preloads the same file it will render:

```html
<link
  rel="preload"
  as="image"
  imagesrcset="/hero-800.avif 800w, /hero-1600.avif 1600w"
  imagesizes="100vw"
  type="image/avif"
  fetchpriority="high"
/>
```

---

### 3.2 Interaction to Next Paint (INP) $\le 200\text{ms}$
INP replaced FID (First Input Delay) to measure the overall responsiveness of a page to user interactions (clicks, taps, keypresses) throughout its full lifecycle.

#### Diagnosis workflow

Each interaction's latency has three phases; attribution data tells you which one to attack.

| Phase | What it is | Typical cause | Fix |
| :--- | :--- | :--- | :--- |
| **Input delay** | Input received until its handlers start | Main thread busy with something else: hydration, third-party script, timer, a previous interaction | Break up long tasks, defer or remove third-party work, reduce hydration |
| **Processing duration** | Time running event handlers | Expensive synchronous work in the handler; framework re-rendering a large subtree; layout thrashing | Do the visible update first and defer the rest; narrow re-renders; move computation to a worker |
| **Presentation delay** | Handlers finished until the next frame is painted | Large DOM, expensive style/layout, heavy `requestAnimationFrame` work | Shrink the DOM (virtualize), `content-visibility`, CSS containment, avoid forced synchronous layout |

Steps: (1) from field data, find the slow interactions' target selectors, interaction type, and whether they happened during or after load; (2) reproduce with CPU throttling (4× is a common approximation of a mid-range phone; 6× or more for low-end) and record a trace; (3) read the interaction track: which phase is wide, and which script owns the long task. The Long Animation Frames API (`long-animation-frame` performance entries, Chromium-based browsers) attributes slow frames to specific scripts in the field.

Slow interactions *during load* are usually input delay from hydration and third parties. Slow interactions *after load* are usually processing duration from your own handlers and rendering.

#### The Long Task Problem & Yielding to Main Thread:
JavaScript runs on a single main thread. Any task exceeding $50\text{ms}$ blocks user input handling.

```typescript
// Anti-Pattern: Monolithic blocking loop (> 250ms)
function processLargeDataset(items: DataItem[]) {
  for (const item of items) {
    expensiveComputation(item); // Freezes browser UI
  }
}

// Remediated Standard: Cooperative scheduling with scheduler.yield() (strictly typed)
interface SchedulerWithYield {
  yield?: () => Promise<void>;
}

async function yieldToMain(): Promise<void> {
  const sched = (globalThis as { scheduler?: SchedulerWithYield }).scheduler;
  if (typeof sched?.yield === 'function') {
    await sched.yield();
    return;
  }
  await new Promise<void>((resolve) => setTimeout(resolve, 0));
}

async function processLargeDatasetResponsive(items: DataItem[]): Promise<void> {
  for (let i = 0; i < items.length; i++) {
    expensiveComputation(items[i]);

    // Every 50 items or when execution exceeds frame budget, yield to browser
    if (i % 50 === 0) {
      await yieldToMain();
    }
  }
}
```

A fixed item count yields too rarely on slow devices and too often on fast ones. Yield on elapsed time instead; `scheduler.yield()` resumes ahead of other queued tasks where supported, so yielding is cheap:

```typescript
const SLICE_BUDGET_MS = 40; // stay under the 50 ms long-task threshold with headroom for the yield itself

export async function processInSlices<T>(items: readonly T[], work: (item: T) => void): Promise<void> {
  let sliceStart = performance.now();
  for (const item of items) {
    work(item);
    if (performance.now() - sliceStart >= SLICE_BUDGET_MS) {
      await yieldToMain();
      sliceStart = performance.now();
    }
  }
}
```

#### Scheduling toolbox — which mechanism for which job

| Need | Mechanism | Note |
| :--- | :--- | :--- |
| Let the browser paint feedback before continuing a handler | Update the UI, then `await yieldToMain()`, then do the rest | Highest-leverage INP fix: the paint no longer waits for the slow part |
| Split a long loop | Time-sliced yielding (above) | Keeps input responsive throughout |
| Low-urgency framework re-render (filtering a big list while typing) | The framework's transition / deferred-value API | Keeps the input itself urgent and lets the list lag |
| Non-urgent work (analytics, cache warming, pre-computation) | `requestIdleCallback` with a `timeout`, or `scheduler.postTask` at background priority | Idle callbacks are not available in every browser; fall back to `setTimeout` |
| Visual updates tied to frames | `requestAnimationFrame` | Read layout first, then write; never interleave |
| CPU-bound work over a few tens of milliseconds (parsing, search indexing, image processing) | Web Worker | Data is copied unless transferred; keep messages coarse |
| High-frequency events (scroll, resize, pointermove) | Passive listeners plus rAF throttling; `IntersectionObserver`/`ResizeObserver` instead of polling | Avoids handler work on every event |
| Off-screen sections that are expensive to lay out | `content-visibility: auto` with `contain-intrinsic-size` | Skips rendering work until near the viewport; the intrinsic size prevents scroll-height jumps |

Handler pattern — paint first, work after:

```typescript
async function onAddToCart(button: HTMLButtonElement, productId: string): Promise<void> {
  button.disabled = true;
  button.setAttribute("aria-busy", "true"); // immediate visual feedback, painted on the next frame
  await yieldToMain();
  await addToCart(productId); // network and state update no longer block that paint
  trackAddToCart(productId); // analytics last; schedule at idle priority if it is heavy
  button.disabled = false;
  button.removeAttribute("aria-busy");
}
```

Forced synchronous layout ("layout thrashing") is the classic processing-duration cost: reading a layout property (`offsetHeight`, `getBoundingClientRect()`) after writing styles forces the browser to recalculate layout immediately; doing so in a loop repeats it per iteration. Batch all reads, then all writes.

---

### 3.3 Cumulative Layout Shift (CLS) $\le 0.1$
CLS measures unexpected layout movements caused by asynchronous content loading above existing content.

Two definitions that change how you debug: shifts within 500 ms of a user input are excluded (they are expected), and the reported value is the worst *burst* of shifts (a session window), not a lifetime sum — so a page can fail from one bad moment long after load, which lab tools that only observe loading will not show.

#### Diagnosis workflow

1. From field data, get the largest shift's target element and when it occurred (during load or later).
2. In the lab, enable the rendering panel's layout-shift regions and reload with throttling; then scroll and interact, because lazy-loaded content and late banners shift after load.
3. For the shifting element, ask what was inserted or resized *above or before* it.

| Cause | How to recognise | Fix |
| :--- | :--- | :--- |
| Images, video, iframes without dimensions | Content jumps when media loads | `width`/`height` attributes or `aspect-ratio` |
| Late-injected content (consent banner, promo bar, ads, embeds) | Whole page moves down | Reserve the slot with `min-height`; or overlay instead of pushing content |
| Web-font swap | Text reflows, lines rewrap | Metric-matched fallback (`size-adjust`, overrides); preload; or `font-display: optional` |
| Client-rendered content replacing a skeleton of a different size | Shift on hydration or data arrival | Make the skeleton the same size; render on the server |
| Animating layout properties (`top`, `height`, `margin`) | Shifts during animation | Animate `transform` and `opacity` only |
| Dynamic content inserted above the viewport on infinite or reverse scroll | Shift on scroll | Rely on scroll anchoring; insert below, or reserve space |

#### Mitigations:
1. **Explicit Dimensions & Aspect Ratios**: Always supply `width` and `height` attributes or modern CSS `aspect-ratio`:
   ```css
   .card-media {
     width: 100%;
     aspect-ratio: 16 / 9;
     background-color: var(--skeleton-bg); /* Placeholder visual cue */
   }
   ```
2. **Reserved Ad & Dynamic Component Slots**: Never insert banners or ad units without pre-reserving minimum height in CSS.
3. **Font Fallback Matching**: Use `@font-face` metric overrides (`size-adjust`, `ascent-override`, `descent-override`) to ensure fallback system fonts occupy identical vertical height as web fonts, preventing layout shift on font swap.

---

## 4. Modern Bundle & Resource Optimization

### 4.1 Route & Component-Level Code Splitting (Dynamic Imports)
Heavy client libraries (e.g., chart rendering, rich text editors) must never be bundled into the initial vendor chunk:

```tsx
import dynamic from 'next/dynamic';

// Heavy chart library loaded lazily only when scrolled into view or tab activated
const DynamicAnalyticsChart = dynamic(() => import('@/components/AnalyticsChart'), {
  loading: () => <div className="h-64 animate-pulse bg-slate-100 rounded-lg" />,
  ssr: false, // Disables server rendering if canvas-dependent
});
```

The fallback must reserve the final component's height (as `h-64` does above) or the lazy load converts a JavaScript saving into a layout shift.

#### JavaScript budget

`R-132` sets the critical-path budget at roughly 170 KB compressed. The reasoning behind a number of that order: compressed JavaScript expands several-fold when decompressed, and every byte must then be parsed, compiled, and executed on the main thread — work that is several times slower on a mid-range phone than on a development machine. Transfer size is therefore a proxy; the real constraint is main-thread time before the page responds. Treat the figure as a default to tune against your own field data.

| Technique | What it removes | When to apply |
| :--- | :--- | :--- |
| Route-level splitting | Other routes' code | Always; most meta-frameworks do this by default |
| Component-level `import()` | Below-the-fold or behind-interaction code (modals, editors, charts, maps) | Component is not needed for first paint and is over a few tens of KB |
| Load on interaction or visibility | Code for features most visitors never touch | Chat widgets, video players, comment forms |
| Tree shaking | Unused exports | Requires ES modules and side-effect-free packages; prefer named, deep, or per-function imports |
| Dependency replacement | Whole libraries | Date, utility, and animation libraries often have platform or much smaller equivalents (`Intl`, CSS) |
| Modern-only output | Polyfills and transpilation overhead | Set the build target to your supported-browser baseline instead of legacy defaults |
| Server-only rendering (server components, islands) | Component code that never needs to run in the browser | Static or data-display regions |

Splitting has a cost: each lazy chunk is a later request. Do not split below the size where the request overhead exceeds the saving, and avoid import waterfalls (a chunk that, once loaded, discovers it needs another chunk) — preload the dependency or merge the chunks.

Audit workflow: generate a bundle treemap on every substantial dependency change; look for (1) duplicated packages at different versions, (2) a large library imported for one function, (3) locale or icon packs imported wholesale, (4) server-only code (validation schemas with heavy dependencies, markdown parsers, SDKs) leaking into client chunks.

### 4.2 Modern Compression & Caching Headers
Configure reverse proxies (Nginx / Cloudflare) for modern compression:
- **Brotli (`br`)**: Level 4–6 for dynamic responses, Level 11 for pre-compressed static assets.
- **Cache-Control**:
  - Hashed static assets (`/_next/static/*`): `Cache-Control: public, max-age=31536000, immutable`
  - HTML pages / dynamic routes: `Cache-Control: public, max-age=0, must-revalidate`

The split in compression levels exists because the highest Brotli levels are slow to compress: affordable once at build time, too expensive per dynamic response.

#### Caching header decision table

| Resource | `Cache-Control` | Reasoning |
| :--- | :--- | :--- |
| Content-hashed JS/CSS/fonts/images | `public, max-age=31536000, immutable` | The URL changes when content changes, so it can never be stale; `immutable` skips revalidation on reload |
| HTML documents | `no-cache` (equivalently `max-age=0, must-revalidate`) with an `ETag` | Must revalidate so users get new asset URLs after a deploy; a 304 is cheap |
| HTML that is identical for all users, behind a CDN | `public, max-age=0, s-maxage=300, stale-while-revalidate=600` | Browser always revalidates; the CDN serves from cache and refreshes in the background. The durations are examples to tune against how stale the page may be |
| Un-hashed static files (`/favicon.ico`, `/robots.txt`) | A short `max-age` such as an hour to a day | No fingerprint, so long caching would pin old versions |
| Personalised or authenticated API responses | `private, no-cache` or `no-store` for sensitive data | Must never be stored by a shared cache |
| Public, slowly changing API responses | `public, max-age=60, stale-while-revalidate=300` | Absorbs bursts while bounding staleness |

Rules: `no-cache` means "store but revalidate before use"; `no-store` means "do not store at all". Use `no-store` only where required (sensitive data), because it can also make a page ineligible for the back/forward cache in some browsers. Set `Vary` for anything that changes the response body (`Accept-Encoding`, and `Accept` if negotiating image formats at the same URL); never `Vary: Cookie` or `Vary: User-Agent` on cacheable content, which fragments the cache into near-uselessness. Keep the previous deploy's hashed assets available for a while after release: users with an old HTML page or a long-lived tab will still request them.

#### Service worker caching strategies

A service worker is a programmable cache in front of the network. It improves repeat visits and offline behaviour, not the first visit, and a bug in it is served from the user's device until the worker updates — so adopt it deliberately.

| Strategy | Behaviour | Use for |
| :--- | :--- | :--- |
| **Cache-first** | Serve from cache; network only on a miss | Content-hashed assets, fonts |
| **Stale-while-revalidate** | Serve cache immediately, refresh in the background | Avatars, non-critical API reads, un-hashed assets where slightly stale is fine |
| **Network-first with timeout** | Try the network; fall back to cache on failure or timeout | HTML navigations, data that should be fresh but must work offline |
| **Network-only** | Never cached | Mutations, auth, payments, analytics |
| **Cache-only** | Only precached content | The offline fallback page |

```javascript
// sw.js — minimal, dependency-free routing; a library such as Workbox provides the same strategies with more safeguards
const VERSION = "v42"; // bump per deploy (inject from the build) to retire old caches
const STATIC_CACHE = `static-${VERSION}`;
const PAGE_CACHE = `pages-${VERSION}`;
const OFFLINE_URL = "/offline.html";
const NAVIGATION_TIMEOUT_MS = 3000; // starting point: beyond this a cached page beats waiting

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(STATIC_CACHE).then((cache) => cache.addAll([OFFLINE_URL])));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keep = new Set([STATIC_CACHE, PAGE_CACHE]);
      const names = await caches.keys();
      await Promise.all(names.filter((name) => !keep.has(name)).map((name) => caches.delete(name)));
      if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();
    })()
  );
});

async function cacheFirst(request) {
  const cache = await caches.open(STATIC_CACHE);
  const hit = await cache.match(request);
  if (hit) return hit;
  const response = await fetch(request);
  if (response.ok) await cache.put(request, response.clone());
  return response;
}

async function networkFirstPage(event) {
  const cache = await caches.open(PAGE_CACHE);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), NAVIGATION_TIMEOUT_MS);
  try {
    const preloaded = await event.preloadResponse;
    const response = preloaded ?? (await fetch(event.request, { signal: controller.signal }));
    if (response.ok) await cache.put(event.request, response.clone());
    return response;
  } catch (error) {
    const cached = await cache.match(event.request);
    return cached ?? (await caches.match(OFFLINE_URL)) ?? Response.error();
  } finally {
    clearTimeout(timer);
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return; // let the browser handle it
  if (url.pathname.startsWith("/api/")) return; // network-only: never cache authenticated data here

  if (request.mode === "navigate") {
    event.respondWith(networkFirstPage(event));
  } else if (url.pathname.startsWith("/assets/")) {
    event.respondWith(cacheFirst(request)); // content-hashed, immutable
  }
});
```

Operational rules: serve `sw.js` itself with `Cache-Control: no-cache` so updates are picked up; never cache authenticated HTML or API responses in a cache that survives logout without clearing it on sign-out; enable navigation preload (as above) so the worker's start-up time is not added to every navigation; and keep a tested kill switch — a no-op worker that unregisters itself and clears caches — for the day a bad worker ships.

### 4.3 Resource Hints and Fetch Priority

| Hint | Effect | Use when | Cost of misuse |
| :--- | :--- | :--- | :--- |
| `<link rel="preconnect" href>` | DNS + TCP + TLS in advance | A critical cross-origin resource is fetched early (font host, image CDN, API) | Each idle connection costs CPU and battery; keep to a handful of origins |
| `<link rel="dns-prefetch" href>` | DNS only | Likely-but-not-certain origins; fallback alongside preconnect | Negligible |
| `<link rel="preload" as>` | Fetch now at high priority for *this* page | Late-discovered critical resources: fonts referenced from CSS, a CSS-background hero | Competes with truly critical requests; unused preloads waste bandwidth and raise a console warning |
| `<link rel="modulepreload" href>` | Fetch, parse, and compile an ES module and optionally its dependencies | Flattening an import waterfall on the critical path | Same as preload |
| `<link rel="prefetch" href>` | Low-priority fetch for a *future* navigation | Next-page assets with high probability | Wasted data on metered connections; respect data-saver signals |
| `fetchpriority="high|low"` | Adjusts priority of a resource the browser already discovered | Raise the LCP image; lower carousel images and non-critical scripts | Raising many things cancels the benefit |
| Speculation rules (`<script type="speculationrules">`) | Prefetch or prerender whole next pages | Predictable next navigations; support is not universal, so treat as progressive enhancement | Prerendering runs the page's code: side effects and analytics must be prerender-aware |
| `103 Early Hints` | Server sends preload/preconnect hints before the final response | Slow-to-generate HTML behind a CDN that supports it | Requires infrastructure support end to end |

```html
<head>
  <!-- 1. Connections needed for critical resources -->
  <link rel="preconnect" href="https://img.cdn.example" crossorigin />
  <!-- 2. Critical CSS: inline the above-the-fold rules, load the rest normally -->
  <link rel="stylesheet" href="/assets/app.3f9a1c.css" />
  <!-- 3. The one or two fonts used above the fold -->
  <link rel="preload" href="/assets/inter-latin.woff2" as="font" type="font/woff2" crossorigin />
  <!-- 4. Application code: deferred, never render-blocking -->
  <script type="module" src="/assets/app.81bd02.js"></script>
  <!-- 5. Non-critical third parties last, async -->
  <script async src="https://analytics.vendor.example/a.js"></script>
</head>
```

Script loading semantics: a plain `<script>` blocks HTML parsing; `defer` downloads in parallel and executes in order after parsing; `async` executes whenever it arrives (order not guaranteed — only for independent scripts); `type="module"` is deferred by default. Stylesheets block rendering, so keep render-critical CSS small and avoid `@import` chains inside CSS, which serialise downloads.

**Back/forward cache.** Pages restored from the bfcache appear instantly on Back/Forward. Common eligibility blockers are `unload` event listeners (use `pagehide` instead) and, in some browsers, `Cache-Control: no-store` on the document. Check eligibility in the browser's application tooling; refresh time-sensitive data in a `pageshow` handler where `event.persisted` is true.

### 4.4 Image, Font and Video Strategy

**Images** (`R-133`). The complete pattern for a content image: modern formats with fallback, candidate widths, an accurate `sizes`, intrinsic dimensions, and lazy loading only when below the fold.

```html
<picture>
  <source
    type="image/avif"
    srcset="/img/product-480.avif 480w, /img/product-960.avif 960w, /img/product-1440.avif 1440w"
    sizes="(min-width: 1024px) 33vw, (min-width: 640px) 50vw, 100vw"
  />
  <source
    type="image/webp"
    srcset="/img/product-480.webp 480w, /img/product-960.webp 960w, /img/product-1440.webp 1440w"
    sizes="(min-width: 1024px) 33vw, (min-width: 640px) 50vw, 100vw"
  />
  <img
    src="/img/product-960.jpg"
    alt="Blue ceramic mug on a wooden table"
    width="960"
    height="720"
    loading="lazy"
    decoding="async"
  />
</picture>
```

- `sizes` must describe the rendered width. The default of `100vw` makes the browser download a full-viewport-width candidate for a thumbnail.
- `width`/`height` give the aspect ratio before load (no CLS); CSS `height: auto` keeps it responsive.
- Never `loading="lazy"` on the LCP candidate or anything in the first viewport; lazy-loaded images are not fetched until layout proves they are near the viewport.
- Use SVG for icons and logos; raster formats for photographs. Cap delivered pixel density at about 2× — higher densities add bytes for little visible gain on most content.
- An image CDN or framework image component that negotiates format and width automatically removes most hand-written `srcset`; verify its output URLs are cacheable.

**Fonts.**

```css
@font-face {
  font-family: "Inter";
  src: url("/assets/inter-latin-var.woff2") format("woff2");
  font-weight: 100 900; /* one variable file instead of several static weights */
  font-display: swap;
  unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+2000-206F; /* Latin subset; other scripts load separate files on demand */
}

/* Metric-compatible fallback: tune the percentages per font with a fallback-metrics tool */
@font-face {
  font-family: "Inter Fallback";
  src: local("Arial");
  size-adjust: 107%;
  ascent-override: 90%;
  descent-override: 22%;
  line-gap-override: 0%;
}

body {
  font-family: "Inter", "Inter Fallback", system-ui, sans-serif;
}
```

| `font-display` | Behaviour | Choose when |
| :--- | :--- | :--- |
| `swap` | Fallback text immediately; swap whenever the font arrives | Body text where brand typography matters; pair with a metric-matched fallback to avoid CLS |
| `optional` | Very short block; use the web font only if it is available almost immediately (else next visit) | Stability and speed matter more than first-visit typography; no swap shift at all |
| `fallback` | Short block, limited swap window | A compromise between the two |
| `block` | Invisible text for a noticeable period | Icon fonts only (and prefer SVG icons instead) |

Self-host fonts: a third-party font origin costs a connection and, with partitioned browser caches, is no longer shared across sites. Preload only fonts used above the fold, with `crossorigin` (font fetches are always CORS-mode; without the attribute the preload is fetched twice). The override percentages above are illustrative and must be computed for the actual font pair.

**Video.**

```html
<!-- Below-the-fold player: fetch nothing until the user asks -->
<video controls preload="none" poster="/img/demo-poster.avif" width="1280" height="720">
  <source src="/video/demo.av1.mp4" type='video/mp4; codecs="av01.0.05M.08"' />
  <source src="/video/demo.h264.mp4" type="video/mp4" />
  <track kind="captions" src="/video/demo.en.vtt" srclang="en" label="English" default />
</video>

<!-- Decorative loop replacing an animated GIF -->
<video autoplay muted loop playsinline width="640" height="360" poster="/img/loop-poster.avif">
  <source src="/video/loop.webm" type="video/webm" />
  <source src="/video/loop.mp4" type="video/mp4" />
</video>
```

Use `preload="none"` (or `metadata`) so off-screen video does not compete with critical resources. If a video's poster is the LCP element, treat the poster exactly like a hero image (preload it, high priority). Replace animated GIFs with muted looping video, which is typically far smaller for the same content. For third-party embeds (video, maps, chat), render a static facade — poster plus play button — and load the real embed on click.

### 4.5 Third-Party Script Control

Third-party code runs on your main thread with your origin's privileges, and you do not control when it changes. Govern it explicitly:

1. **Inventory and owner.** Every tag has a named owner, a purpose, and a removal date or review date. Tags added through a tag manager bypass code review, so restrict who can publish and audit the container regularly.
2. **Load order.** Nothing third-party in the critical path. Load with `async`/`defer`, after first render, on interaction (chat, video), on visibility, or at idle. Framework script components expose these as strategies (for example after-interactive and lazy-onload).
3. **Isolation.** Where the vendor supports it, run the tag in a sandboxed iframe or a web worker; proxy or self-host stable vendor scripts to avoid extra connections (accepting that you then own updates).
4. **Budget.** Track third-party main-thread time and transfer size as their own budget line, separate from first-party code, and fail CI when they grow.
5. **Consent and privacy.** Do not load tags before consent where the law requires it; this also removes their cost for users who decline.
6. **Integrity and CSP.** Allow-list script origins in the Content Security Policy and use Subresource Integrity for version-pinned files; see `frontend-security.md` in this directory.

---

## 5. Automated CI Audit & Continuous Monitoring

Integrate **Lighthouse CI (LHCI)** into GitHub Actions to fail PRs that regress performance budgets:

```json
{
  "ci": {
    "collect": {
      "startServerCommand": "npm run start",
      "url": ["http://localhost:3000/", "http://localhost:3000/products/sample"],
      "numberOfRuns": 5
    },
    "assert": {
      "assertions": {
        "categories:performance": ["warn", {"minScore": 0.90}],
        "first-contentful-paint": ["error", {"maxNumericValue": 1800}],
        "largest-contentful-paint": ["error", {"maxNumericValue": 2500}],
        "total-blocking-time": ["error", {"maxNumericValue": 200}],
        "cumulative-layout-shift": ["error", {"maxNumericValue": 0.1}],
        "resource-summary:script:size": ["error", {"maxNumericValue": 174080}],
        "resource-summary:third-party:size": ["warn", {"maxNumericValue": 102400}],
        "unused-javascript": ["warn", {"maxLength": 0}],
        "uses-responsive-images": "warn"
      }
    },
    "upload": {
      "target": "temporary-public-storage"
    }
  }
}
```

Save the configuration as `.lighthouserc.json` at the repository root. Notes on the choices:

- **Total Blocking Time replaces the retired Time to Interactive audit** as the lab responsiveness assertion; a lab page load contains no real interactions, so INP itself cannot be asserted here. The 200 ms figure mirrors Lighthouse's "good" TBT band on its mobile profile — a starting point.
- **`numberOfRuns: 5`** because single Lighthouse runs vary; LHCI asserts on the median run. Run on consistent hardware — shared CI runners add noise, which is why the overall score is a warning and the specific metrics are errors.
- **`resource-summary:*:size` values are in bytes** (174080 is 170 KiB, matching `R-132`). The third-party figure is an example to replace with your own baseline.
- **Test more than the home page**: one URL per template (listing, detail, checkout, article).
- **Ratchet, do not aspire**: set budgets just above current values and tighten them as you improve, so the gate catches regressions without being permanently red.

```yaml
# .github/workflows/lighthouse.yml
name: lighthouse
on:
  pull_request:
    branches: [main]
permissions:
  contents: read
jobs:
  lhci:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version-file: .nvmrc
          cache: npm
      - run: npm ci
      - run: npm run build
      - run: npx --no-install lhci autorun
```

(Action versions are illustrative; pin to current releases, preferably by commit SHA. `--no-install` requires `@lhci/cli` in `devDependencies` so the version comes from the lockfile.)

### 5.1 Field Measurement (RUM) vs Lab Measurement

| | Lab (Lighthouse, WebPageTest, DevTools) | Field / RUM (`web-vitals`, CrUX, vendor RUM) |
| :--- | :--- | :--- |
| Conditions | One device, one network profile, cold cache, no interaction | Every real device, network, cache state, and user behaviour |
| Answers | "Why is it slow?" and "did this change regress?" | "Is it slow for users, where, and for whom?" |
| INP | Not measurable (TBT as proxy) | Measured |
| CLS | Load-time shifts only | Whole page lifetime |
| Latency of feedback | Minutes, per commit | Hours to weeks (public CrUX data is a 28-day rolling window) |
| Use as | CI regression gate and debugging tool | Source of truth and prioritisation |

Collect your own field data; public CrUX data only covers pages with enough traffic, only Chromium-based browsers, and has no attribution detail.

```typescript
// lib/vitals.ts
import { onCLS, onINP, onLCP, onTTFB, type MetricWithAttribution } from "web-vitals/attribution";

const VITALS_ENDPOINT = "/api/rum/vitals";
const SAMPLE_RATE = 1; // lower on very high-traffic sites; keep 100% while investigating

function report(metric: MetricWithAttribution): void {
  if (Math.random() >= SAMPLE_RATE) return;

  const body = JSON.stringify({
    name: metric.name,
    value: metric.value,
    rating: metric.rating, // "good" | "needs-improvement" | "poor"
    id: metric.id, // unique per page load; lets the backend deduplicate updates
    navigationType: metric.navigationType,
    page: document.body.dataset.pageTemplate ?? "unknown", // group by template, not raw URL
    connection: (navigator as Navigator & { connection?: { effectiveType?: string } }).connection?.effectiveType,
    deviceMemory: (navigator as Navigator & { deviceMemory?: number }).deviceMemory,
    attribution: metric.attribution, // LCP phase breakdown, INP target and phases, CLS shift source
  });

  // sendBeacon survives page unload; keepalive fetch is the fallback.
  if (!navigator.sendBeacon?.(VITALS_ENDPOINT, body)) {
    void fetch(VITALS_ENDPOINT, { method: "POST", body, keepalive: true });
  }
}

export function startVitalsReporting(): void {
  onLCP(report);
  onINP(report);
  onCLS(report);
  onTTFB(report);
}
```

Analysis rules: aggregate at the 75th percentile, never the mean; segment by page template, device class, and connection type; store attribution fields as dimensions so "which element" and "which phase" are queryable; and remember that the metric callbacks can fire more than once per page (final values are reported when the page is hidden) — deduplicate by `id`. The shape of `attribution` differs between major versions of the library; check the version you install. Strip or hash anything in selectors or URLs that could contain personal data before sending.

### 5.2 Memory Leaks

Leaks degrade long-lived sessions (dashboards, editors, single-page apps left open all day): growing heap means longer garbage-collection pauses, which appear as INP regressions that worsen with session length and vanish on reload — the signature to look for in field data.

| Leak source | Mechanism | Fix |
| :--- | :--- | :--- |
| Event listeners on `window`/`document`/long-lived nodes | The listener closure retains the component and everything it references | Remove on teardown; one `AbortController` signal can remove many listeners |
| Timers and intervals | `setInterval` callback keeps running and retaining | Clear in cleanup |
| Observers and subscriptions | `IntersectionObserver`, `ResizeObserver`, `MutationObserver`, store/WebSocket/event-emitter subscriptions | `disconnect()` / unsubscribe in cleanup |
| Detached DOM | Removed nodes still referenced from JS (a cached element, a closure, a map keyed by element) | Drop references; key metadata with `WeakMap`/`WeakRef` |
| Unbounded caches | Module-level `Map` memoisation or a query cache that never evicts | Size or time bounds (LRU); `gcTime`; `WeakMap` when keyed by object |
| Blob/object URLs | `URL.createObjectURL` results live until revoked | `URL.revokeObjectURL` when done |
| In-flight async work | A promise resolves after unmount and writes to state or retains the tree | Abort on cleanup |
| Third-party widgets | A library initialised on an element is never destroyed | Call its destroy/dispose API on teardown |

One cleanup handle for everything a component registers:

```typescript
export function mountLiveRegion(root: HTMLElement, feedUrl: string): () => void {
  const controller = new AbortController();
  const { signal } = controller;

  // Listeners registered with a signal are all removed by a single abort().
  window.addEventListener("resize", () => layout(root), { signal, passive: true });
  document.addEventListener("visibilitychange", () => toggleUpdates(root), { signal });

  const observer = new ResizeObserver(() => layout(root));
  observer.observe(root);

  const timer = window.setInterval(() => refresh(root), 30_000);

  // The same signal cancels the in-flight request.
  fetch(feedUrl, { signal })
    .then((res) => res.json())
    .then((data: unknown) => render(root, data))
    .catch((error: unknown) => {
      if (!signal.aborted) reportError(error);
    });

  return () => {
    controller.abort();
    observer.disconnect();
    window.clearInterval(timer);
  };
}
```

Diagnosis (three-snapshot technique): take a heap snapshot; perform the suspect action and undo it several times (open and close the modal, navigate to the route and back); force garbage collection and take a second snapshot; repeat for a third. Objects allocated between snapshots one and two that still exist in snapshot three are leak candidates — filter for detached DOM nodes and inspect the retainer chain to find what holds them. In automated tests, repeating a navigation loop and asserting that the heap after forced GC stops growing catches regressions; assert on a trend across iterations, not a single absolute number.

---

## 6. Security & Performance Considerations

| Area | Risk / Focus | Standard Guideline |
| :--- | :--- | :--- |
| **Third-Party Script Bloat** | Tag Manager / Analytics | Load non-critical analytics with `async`/`defer` or `next/script` `strategy="lazyOnload"` |
| **Font Blocking** | Render Delay | Preload subsetted web fonts (`woff2`) with `font-display: swap` |
| **CSP Restrictions** | Script Injection | Enforce strict Content Security Policy with nonces; ban `unsafe-inline` |
| **Shared-Cache Leakage** | Personalised responses cached publicly | `private` or `no-store` on anything user-specific; never `public` on responses that depend on a session cookie |
| **Service Worker Persistence** | Stale or sensitive data outliving the session | Do not cache authenticated responses without clearing on sign-out; keep a tested kill switch |
| **Speculative Loading** | Prefetch/prerender triggering side effects | Only speculate safe, idempotent `GET` navigations; never sign-out, add-to-cart, or other state-changing URLs |
| **RUM Payload Privacy** | Selectors and URLs can carry personal data | Scrub attribution and URLs before beaconing; sample; document the data collected |
| **Timing Precision** | High-resolution timers and memory APIs are restricted | Some measurement APIs require cross-origin isolation; do not weaken isolation headers to obtain metrics |
| **Inline Critical CSS vs CSP** | Inline styles conflict with a strict style policy | Use a nonce or hash for inlined critical CSS rather than relaxing the policy |

Performance and security interact in both directions: a strict CSP and Subresource Integrity constrain how third-party code can be loaded (good for both), while cache misconfiguration is simultaneously a performance tool and a data-exposure risk. Review caching headers with the same care as access control.

---

## 7. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Production Consequence | Remediated Standard |
| :--- | :--- | :--- | :--- |
| **Unsized Media Elements** | Missing `width`/`height` on `<img>` | Massive layout shifts (CLS > 0.25) when image loads | Always declare explicit dimensions or CSS `aspect-ratio` |
| **Monolithic JS Bundles** | Importing heavy libraries at root | High TBT and INP; users on mobile devices experience unresponsive UI | Use dynamic `import()` / route code-splitting to lazy load heavy components |
| **Lazy Loading Hero Image** | Setting `loading="lazy"` on above-the-fold hero | Severely regresses LCP score (> 3.5s) | Set `fetchpriority="high"` and `loading="eager"` on hero image |
| **Optimising the Lab Score Only** | Treating the Lighthouse number as the goal | Green CI while field p75 fails; effort spent on audits that are not the bottleneck | Field data decides priorities; lab is for diagnosis and regression gating |
| **Hero as CSS Background or JS-Injected** | LCP image not discoverable by the preload scanner | Large resource-load-delay phase | Real `<img>` in server HTML, or an explicit preload |
| **Preloading Everything** | Adding `preload`/`fetchpriority="high"` to many resources | Critical requests compete with each other; LCP unchanged or worse | Reserve for one or two late-discovered critical resources; verify in the network waterfall |
| **Blocking SSR on All Data** | Awaiting every query before the first byte | TTFB dominated by the slowest dependency | Stream; render the shell first; cache; move slow regions client-side |
| **Hydrating the Whole Page** | Every component shipped and hydrated for a mostly static page | Long tasks during load; poor INP for early interactions | Islands, server components, or lazy hydration for below-the-fold regions |
| **Work Before Feedback in Handlers** | Analytics, validation, and state updates run before the UI acknowledges the click | Long processing duration; the interface feels frozen | Paint feedback, yield, then do the rest |
| **Layout Thrashing** | Interleaved DOM reads and writes in a loop | Repeated forced synchronous layout | Batch reads then writes; use observers |
| **Unvirtualized Long Lists** | Thousands of DOM nodes rendered | Slow style/layout on every interaction; high memory | Windowing; `content-visibility: auto` for static long content |
| **Skeleton of the Wrong Size** | Placeholder dimensions differ from the loaded content | Shift when real content arrives | Match skeleton geometry to final layout |
| **Long-Cache Without Hashing** | `max-age` of a year on `/app.js` | Users stuck on old code after a deploy | Content-hash filenames; `no-cache` on HTML |
| **`Vary: Cookie` on Cacheable Pages** | Framework or proxy default | CDN hit ratio collapses | Separate personalised fragments from the cacheable shell |
| **Unbounded Third-Party Tags** | Tag manager with open publishing | Main-thread time grows with every campaign; nobody removes old tags | Ownership, budget line, periodic audit, load on interaction |
| **Barrel-File Imports of Large Libraries** | `import { x } from "big-lib"` where tree shaking fails | Whole library in the bundle | Deep or per-module imports; check the treemap |
| **Listeners Never Removed** | No cleanup in SPA components | Heap growth, slower GC, INP degrading over session length | Cleanup functions; `AbortController` signal |
| **`unload` Handlers** | Legacy analytics or cleanup code | Page excluded from the back/forward cache | `pagehide` / `visibilitychange` |

---

## 8. Verification Checklist & Production Audit

- [ ] LCP target ($\le 2.5\text{s}$) verified on simulated mobile 4G network via Chrome DevTools.
- [ ] Hero visual has `fetchpriority="high"` and is not lazy loaded.
- [ ] All images specify explicit `width`/`height` or CSS `aspect-ratio`.
- [ ] Font subsets are self-hosted with `font-display: swap` and preloaded.
- [ ] Long tasks (> 50ms) yield periodically to the main thread via `scheduler.yield()`.
- [ ] Vendor bundles are audited with `@next/bundle-analyzer`, `rollup-plugin-visualizer`, or `source-map-explorer`.
- [ ] Static assets are delivered with `immutable` caching headers and Brotli compression.
- [ ] Field data (RUM) is collected with attribution, aggregated at p75, and segmented by page template and device class; it, not the lab score, drives priorities.
- [ ] Each route has a deliberate rendering strategy; no SSR route blocks its first byte on a slow, uncached dependency.
- [ ] The LCP element is identified per template, is discoverable in the initial HTML, and its four-phase breakdown has been inspected.
- [ ] Slow interactions are identified from field data by target and phase; handlers paint feedback before doing heavy work.
- [ ] CLS has been checked after load (scrolling, consent banner, lazy content), not only during load.
- [ ] Responsive images provide an accurate `sizes`; below-the-fold media is lazy; video uses `preload="none"` or `metadata` with a poster.
- [ ] Fallback fonts are metric-matched; only above-the-fold fonts are preloaded, with `crossorigin`.
- [ ] Critical-path JavaScript is within budget (`R-132`), enforced by a CI assertion that ratchets from the current baseline.
- [ ] Every third-party script has an owner, a loading strategy outside the critical path, and a place in the budget.
- [ ] HTML revalidates on every load; hashed assets are immutable; personalised responses are `private` or `no-store`; previous-deploy assets remain available.
- [ ] If a service worker exists: strategies are chosen per resource class, old caches are purged on activate, `sw.js` is not long-cached, and a kill switch is tested.
- [ ] Pages are back/forward-cache eligible (no `unload` handlers) where the content allows.
- [ ] Long-lived views pass a repeat-navigation heap check; every listener, timer, observer, and subscription has a cleanup path.

<!-- devskill:eof path=sections/frontend/web-performance.md read-check=f4d2af -->
