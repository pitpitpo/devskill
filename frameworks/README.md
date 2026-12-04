# 🚀 Frameworks Directory (`frameworks/`)

This directory contains curated framework reference guides across **Frontend (Web, Mobile, Desktop, TUI)**, **Backend**, and **Enterprise ERP** platforms. The documents are guidance, not tested production implementations.

> **Version Policy (`R-281`, `R-282`)**: Framework guides focus on architectural invariants and modern idioms. Any version milestones cited inside guides are illustrative capability knowledge—never assume they are the latest release. Always check the target repository's manifest/lockfile first or verify the current official stable/LTS release.
>
> For the universal, framework-agnostic frontend constitution (surface selection matrix, design tokens, native platform APIs, rendering spectrum, frame budgeting, Core Web Vitals, accessibility, and security), start at [`../FRONTEND.md`](../FRONTEND.md) and [`../sections/frontend/design-systems-ui-craft.md`](../sections/frontend/design-systems-ui-craft.md).

## Directory Structure

### Web Frontend (`frameworks/frontend/`)
- [`react.md`](frontend/react.md): Modern React, Compiler-friendly rendering, Actions & optimistic updates, Suspense, and strict component architecture.
- [`nextjs.md`](frontend/nextjs.md): Next.js App Router, React Server Components (RSC), explicit Cache Components, streaming Suspense, Server Actions, and Auth/DAL isolation.
- [`vue-nuxt.md`](frontend/vue-nuxt.md): Vue Composition API & Nuxt Hybrid SSR, Pinia state management, Nitro server routes, and reactivity discipline.
- [`sveltekit.md`](frontend/sveltekit.md): Svelte Runes reactivity & SvelteKit Form Actions, typed Loaders, SSR/CSR boundaries, and Adapters.
- [`angular.md`](frontend/angular.md): Modern Angular Signals-First architecture, Zoneless change detection, deferred hydration, and SignalStore.
- [`astro.md`](frontend/astro.md): Astro Zero-JS Content Layer, Server Islands, Actions, View Transitions, and multi-framework islands.
- [`solidjs.md`](frontend/solidjs.md): SolidJS & SolidStart fine-grained Signals without Virtual DOM (`createSignal`, `createStore`, `splitProps`, server functions).
- [`tailwindcss.md`](frontend/tailwindcss.md): Modern Tailwind CSS, CSS-first `@theme` OKLCH design tokens, `@utility`, native `@container` queries, and composable variant APIs.

### Mobile Frontend (`frameworks/mobile/`)
- [`flutter.md`](mobile/flutter.md): Dart & Flutter, Impeller rendering, Riverpod/Bloc architecture, typed platform channels, local SQLite persistence, and golden testing.
- [`react-native-expo.md`](mobile/react-native-expo.md): React Native New Architecture (Fabric, TurboModules, JSI, Hermes), Expo Router, Reanimated, FlashList, encrypted storage, and EAS builds.
- [`android-kotlin-compose.md`](mobile/android-kotlin-compose.md): Native Android App Engineering with Kotlin, Jetpack Compose, Coroutines/StateFlow, Hilt DI, Room offline SSOT, WorkManager, and Baseline Profiles.
- [`ios-swiftui.md`](mobile/ios-swiftui.md): Native iOS App Engineering with strict-concurrency Swift, SwiftUI, `@Observable`, `NavigationStack`, SwiftData, Keychain, and Swift Testing.
- [`android-aosp.md`](mobile/android-aosp.md): Android Open Source Project (AOSP), Soong (`Android.bp`), Stable AIDL HALs, Binder IPC, SELinux, and GKI.

### Desktop Frontend (`frameworks/desktop/`)
- [`tauri.md`](desktop/tauri.md): Tauri Desktop Engineering with Rust core, JSON capability manifests, least-privilege IPC, system tray, multi-window, and OS keyring persistence.
- [`electron.md`](desktop/electron.md): Hardened Electron Desktop Engineering, `contextIsolation`, `sandbox`, `contextBridge`, CSP injection, and secure OS integration.

### Terminal UI (TUI) Frontend (`frameworks/tui/`)
- [`terminal-ui.md`](tui/terminal-ui.md): Modern Terminal User Interfaces with Ratatui (Rust), Bubble Tea (Go), Textual (Python), alternate screen buffers, double-buffered diff rendering, raw mode lifecycle, and ANSI injection defense.

### Backend (`frameworks/backend/`)
- [`fastapi.md`](backend/fastapi.md): Python FastAPI, strict Pydantic schema validation, AsyncIO, Lifespan management, Async SQLAlchemy/Asyncpg, OAuth/JWT, and ASGI worker tuning.
- [`nestjs.md`](backend/nestjs.md): TypeScript NestJS, Enterprise Hexagonal Architecture, Dynamic Modules, CQRS, Guards, Pipes, Interceptors, and Microservices.
- [`django.md`](backend/django.md): Modern Django & DRF, ORM optimization (`select_related`, `prefetch_related`), atomic transactions, async task queues, and security hardening.
- [`go-gin-axum.md`](backend/go-gin-axum.md): High-Throughput Microservices in Go (Gin/Chi) and Rust (Axum), zero-allocation handlers, connection pooling, and graceful shutdown.
- [`dotnet-aspnet.md`](backend/dotnet-aspnet.md): C# .NET Minimal APIs, EF Core DbContext pooling, resilience pipelines, rate limiting, Kestrel tuning, and Native AOT.
- [`express.md`](backend/express.md): TypeScript Express, middleware composition, strict schema validation, error boundaries, and multi-stage rootless Docker.
- [`hono-edge.md`](backend/hono-edge.md): TypeScript Hono on Web-Standard Edge & Server Runtimes (Cloudflare Workers, Bun, Deno, Node), chained end-to-end typed RPC (`hc`), schema validation, RFC 9457 errors, and `waitUntil` hygiene.
- [`laravel.md`](backend/laravel.md): Modern PHP Laravel, strict Eloquent (`Model::shouldBeStrict`), Form Requests, Policies, Action classes, `afterCommit()` Horizon queues, worker-mode safety, and strict static analysis.
- [`rails.md`](backend/rails.md): Rails architecture, Active Record performance, safe migrations, policies, jobs, and Hotwire decisions.
- [`phoenix.md`](backend/phoenix.md): Phoenix contexts, Ecto, LiveView, Oban, scopes, and releases.
- [`spring-boot.md`](backend/spring-boot.md): Modern Java Spring Boot, Virtual Threads, Spring Security, and JPA/Hibernate performance.

### Enterprise ERP (`frameworks/erp/`)
- [`odoo.md`](erp/odoo.md): Modern Odoo Enterprise Modules, ORM & computed fields, OWL components, API key hygiene, and multi-company record rules.
- [`erpnext.md`](erp/erpnext.md): Frappe Framework & ERPNext, DocType lifecycle, Query Builder (`frappe.qb`), submittable accounting invariants, and patch migrations.

<!-- devskill:eof path=frameworks/README.md read-check=1c77f8 -->
