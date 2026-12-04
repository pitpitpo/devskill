# 📱 React Native 0.79–0.81+ (New Architecture) & Expo SDK 53/54+ Guide (`frameworks/mobile/react-native-expo.md`)

> **Standard Identifier**: `FW-MOBILE-EXPO-001`  
> **Framework**: React Native 0.79–0.81+ (Fabric, TurboModules, JSI, Bridgeless, Hermes) & Expo SDK 53/54+  
> **Status**: Active / Production Standard  
> **Governing Rules**: **R-001**, **R-034**, **R-060**, **R-064**, **R-257**, **R-281**, **R-282**  
> **Last Updated**: 2026-12-01

Version numbers in this guide are capability references, not pins. Before scaffolding or upgrading, read the project's `package.json` / `app.json` and verify the current stable Expo SDK and its matching React Native version (R-281, R-282); let `npx expo install` choose compatible dependency versions rather than hand-picking them.

---

## 1. Executive Summary & Core Philosophy

> **Golden Rule**: *React Native with Expo is a compiled native runtime running on Hermes over C++ JSI (Fabric + TurboModules + Bridgeless Mode). Treat the New Architecture as non-negotiable, keep animations on the UI thread with Reanimated worklets, persist offline data in hardware-keyed MMKV or `expo-sqlite` + Drizzle, and validate native health with `npx expo-doctor` in CI.*

Three threads matter for every decision in this guide:

| Thread | Runs | Blocked by | Symptom when blocked |
|---|---|---|---|
| **JS thread** (Hermes) | React render, business logic, TanStack Query, most event handlers | Large renders, JSON parsing of big payloads, synchronous storage reads in render | Taps register late, lists stop updating, JS FPS drops while scrolling still looks smooth |
| **UI (main) thread** | Native view mounting, scroll, Reanimated worklets, gesture recognition | Deep view hierarchies, heavy native modules called synchronously, oversized images decoded on main | Dropped frames in scroll and animations |
| **Background threads** | Yoga layout, image decoding, native module work, networking | Rarely the visible bottleneck | Late content, not jank |

The working rule: anything that must track a finger or run every frame belongs on the UI thread (worklets, native driver); everything else belongs on the JS thread and must be kept short.

### When to choose what

| Situation | Choice | Reason |
|---|---|---|
| New product app, iOS + Android, TypeScript team | Expo with Continuous Native Generation (CNG) + development builds | Native projects are regenerated from config, so SDK upgrades are a dependency bump rather than a manual Xcode/Gradle merge |
| Need a native SDK with no existing module | Still Expo: write a local Expo Module (§10) and a config plugin (§4) | Custom native code does not require leaving the managed workflow |
| Existing native app adding React Native screens | Brownfield integration; Expo modules can be installed into a bare project | CNG assumes it owns `ios/` and `android/`; a brownfield host does not fit that |
| Heavy custom rendering (games, canvas editors) or pixel-identical UI across platforms | Consider Flutter ([`flutter.md`](flutter.md)) or native | React Native renders platform views; per-pixel control is not its strength |
| Single-platform app with deep platform API use | Native ([`ios-swiftui.md`](ios-swiftui.md), [`android-kotlin-compose.md`](android-kotlin-compose.md)) | The cross-platform layer only adds cost |

---

## 2. New Architecture Stack (Fabric + TurboModules + Hermes)

```
┌─────────────────────────────────────────────────────────────────────────┐
│             REACT NATIVE 0.79–0.81+ / EXPO SDK 53–54+ (TS)              │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                  HERMES AOT BYTECODE JS ENGINE                          │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │ Direct C++ JSI (Zero JSON Bridge)
                 ┌─────────────────┴─────────────────┐
                 ▼                                   ▼
┌─────────────────────────────────┐ ┌─────────────────────────────────────┐
│        FABRIC RENDERER          │ │   TURBOMODULES / EXPO MODULES API   │
│ Synchronous Native Layout Tree  │ │ Typed Codegen + Swift/Kotlin Native │
└────────────────┬────────────────┘ └──────────────────┬──────────────────┘
                 ▼                                     ▼
       UIKit (iOS) / AndroidX              Keychain / KeyStore / Camera / SQLite
```

### Mandatory New Architecture Rules
- **No Legacy Bridge**: Keep `newArchEnabled: true` everywhere; audit third-party native packages with `npx expo-doctor@latest` before adding them.
- **Continuous Native Generation (CNG)**: Treat `ios/` and `android/` as ephemeral generated artifacts via `expo prebuild` + Expo Config Plugins rather than hand-editing Xcode/Gradle files.
- **Custom Native Code**: Write native bridges with the **Expo Modules API** (idiomatic Swift + Kotlin) instead of raw Objective-C/Java bridge boilerplate — it automatically compiles cleanly for Fabric & TurboModules.

### What the New Architecture changes in application code

- **Synchronous native calls exist.** JSI lets a module expose synchronous functions (MMKV reads, `measure`). That is why MMKV can be read during render without a loading state — and why a slow synchronous native call now blocks the JS thread directly. Keep synchronous module functions to memory-speed operations.
- **Synchronous layout.** `useLayoutEffect` plus a synchronous measure runs before paint under Fabric, so tooltips and popovers can be positioned without the one-frame flicker the old asynchronous bridge caused.
- **Concurrent React works.** `useTransition`, `useDeferredValue`, and Suspense behave as on the web. Use `useDeferredValue` for search-as-you-type filtering so keystrokes are not blocked by list re-rendering.
- **Libraries must be compatible.** A library that reaches into the removed bridge (`NativeModules` with legacy assumptions, `UIManager` commands, `setNativeProps` hacks) may work only through the interop layer or not at all. `expo-doctor` checks installed packages against the React Native Directory metadata; treat an "untested on New Architecture" result as a reason to pick another library or to test that module on a device before committing to it.
- **Bridgeless startup.** Native modules load lazily on first access. Importing a module at the top of a file no longer costs native initialization until a function is called, so prefer lazy feature entry points over eager "init everything in `App`" blocks.

---

## 3. Typed Navigation with Expo Router (v4 / v5)

```tsx
// app/(tabs)/orders/[id].tsx
import { Stack, useLocalSearchParams } from 'expo-router';
import { Text, View } from 'react-native';

export default function OrderDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();

  return (
    <View className="flex-1 p-4">
      <Stack.Screen options={{ title: `Order #${id}` }} />
      <Text>Viewing order {id}</Text>
    </View>
  );
}
```
- Enable `experiments: { typedRoutes: true }` in `app.json` for compile-time route path checking and automatic Universal Links / Android App Links deep linking.

### 3.1 File-based route conventions

```text
app/
├── _layout.tsx            # Root layout: providers, fonts, splash, auth gate
├── +not-found.tsx         # Unmatched deep links land here
├── +native-intent.tsx     # Rewrites incoming native URLs before routing
├── (auth)/                # Group: parentheses do not appear in the URL
│   ├── _layout.tsx
│   └── sign-in.tsx        # /sign-in
└── (app)/
    ├── _layout.tsx        # Tabs
    ├── index.tsx          # /
    └── orders/
        ├── _layout.tsx    # Stack nested inside the tab
        ├── index.tsx      # /orders
        └── [id].tsx       # /orders/123
```

Rules that prevent the common routing bugs:
- **Every file under `app/` is a route.** Keep components, hooks, and API code in `src/`; a helper file placed in `app/` becomes a navigable screen and a deep-link target.
- **One navigator per `_layout.tsx`.** A nested stack inside a tab keeps its own history, so switching tabs and returning restores the pushed detail screen.
- **Route params are strings from an untrusted source.** A deep link can put anything in `[id]`. Parse params with a schema before using them in a query (R-060).

### 3.2 Root layout with providers and an auth gate

```tsx
// app/_layout.tsx
import { Stack } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { useEffect } from 'react';
import { GestureHandlerRootView } from 'react-native-gesture-handler';

import { AppQueryProvider } from '@/lib/query';
import { SessionProvider, useSession } from '@/features/auth/session';

void SplashScreen.preventAutoHideAsync();

function RootNavigator() {
  const { status } = useSession(); // 'loading' | 'signedIn' | 'signedOut'

  useEffect(() => {
    if (status !== 'loading') void SplashScreen.hideAsync();
  }, [status]);

  if (status === 'loading') return null; // splash stays visible; no flash of the wrong screen

  return (
    <Stack screenOptions={{ headerShown: false }}>
      <Stack.Protected guard={status === 'signedIn'}>
        <Stack.Screen name="(app)" />
      </Stack.Protected>
      <Stack.Protected guard={status === 'signedOut'}>
        <Stack.Screen name="(auth)" />
      </Stack.Protected>
    </Stack>
  );
}

export default function RootLayout() {
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <AppQueryProvider>
        <SessionProvider>
          <RootNavigator />
        </SessionProvider>
      </AppQueryProvider>
    </GestureHandlerRootView>
  );
}
```

`Stack.Protected` is available in recent Expo Router versions; when a guard turns false the router removes those screens from history and redirects, which also covers deep links into protected routes. On older router versions, render `<Redirect href="/sign-in" />` from the protected group's `_layout.tsx` instead. Either way the guard is a UX convenience — the API must still authorize every request.

### 3.3 Typed navigation and validated params

```tsx
// src/features/orders/OrderLink.tsx
import { Link, type Href } from 'expo-router';
import { z } from 'zod';

const orderIdSchema = z.string().regex(/^[A-Za-z0-9_-]{1,64}$/);

export function parseOrderId(raw: string | string[] | undefined): string | null {
  const result = orderIdSchema.safeParse(Array.isArray(raw) ? raw[0] : raw);
  return result.success ? result.data : null;
}

export function orderHref(id: string): Href {
  return { pathname: '/orders/[id]', params: { id } };
}

export function OrderLink({ id, label }: { id: string; label: string }) {
  return <Link href={orderHref(id)}>{label}</Link>;
}
```

With typed routes enabled, a misspelled `pathname` fails `tsc`. The generated types live in `.expo/types`; run `npx expo customize tsconfig.json` once and make sure CI runs the dev server or `npx expo export` before `tsc --noEmit`, otherwise the route types are stale or missing.

### 3.4 Deep links: custom scheme vs verified links

| Mechanism | Config | Hijackable by another app? | Use for |
|---|---|---|---|
| Custom scheme (`myapp://orders/1`) | `scheme` in app config | Yes — any app can register the same scheme | OAuth redirects with PKCE, development, internal links |
| iOS Universal Links | `ios.associatedDomains: ["applinks:shop.example.com"]` + `apple-app-site-association` file on the domain | No — bound to your domain and team ID | Links in email, web, push |
| Android App Links | `android.intentFilters` with `autoVerify: true` + `assetlinks.json` on the domain | No, once verified | Same |

```json
{
  "expo": {
    "scheme": "shopapp",
    "ios": {
      "bundleIdentifier": "com.example.shop",
      "associatedDomains": ["applinks:shop.example.com"]
    },
    "android": {
      "package": "com.example.shop",
      "intentFilters": [
        {
          "action": "VIEW",
          "autoVerify": true,
          "data": [{ "scheme": "https", "host": "shop.example.com", "pathPrefix": "/orders" }],
          "category": ["BROWSABLE", "DEFAULT"]
        }
      ]
    },
    "experiments": { "typedRoutes": true }
  }
}
```

Associated domains and intent filters are native configuration: changing them requires a new build, not an OTA update. Test with `npx uri-scheme open "https://shop.example.com/orders/123" --ios` and on a physical device, because Android link verification depends on the installed signing certificate matching `assetlinks.json`. Never carry credentials or perform a state-changing action directly from a link's query string; route to a screen that asks the signed-in user to confirm.

---

## 4. Secure Hardware-Keyed Offline Storage (MMKV + `expo-secure-store` & `expo-sqlite`)

Never hardcode encryption keys in TypeScript source (violates **R-064**). Generate a random key once, store it in hardware-backed **`expo-secure-store`** (iOS Keychain / Android Keystore), and pass it to **MMKV** (a synchronous JSI key-value store, so reads do not need an `await` or a loading state as `AsyncStorage` does):

```typescript
// src/lib/storage.ts
import * as Crypto from 'expo-crypto';
import * as SecureStore from 'expo-secure-store';
import { MMKV } from 'react-native-mmkv';

const KEY_ALIAS = 'mmkv.storage.master.key';
const SECURE_OPTIONS: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY,
};

async function getOrCreateEncryptionKey(): Promise<string> {
  const existing = await SecureStore.getItemAsync(KEY_ALIAS, SECURE_OPTIONS);
  if (existing) return existing;

  // 12 random bytes -> 16 hex-free base64 characters. See the key-length note below.
  const bytes = await Crypto.getRandomBytesAsync(12);
  const generated = btoa(String.fromCharCode(...bytes));
  await SecureStore.setItemAsync(KEY_ALIAS, generated, SECURE_OPTIONS);
  return generated;
}

let instance: MMKV | null = null;

export async function initEncryptedStorage(): Promise<MMKV> {
  if (instance) return instance;
  const encryptionKey = await getOrCreateEncryptionKey();
  instance = new MMKV({ id: 'app-encrypted-cache', encryptionKey });
  return instance;
}

export function storage(): MMKV {
  if (!instance) throw new Error('storage() called before initEncryptedStorage() resolved');
  return instance;
}
```
- For structured relational offline-first data (sync queues, orders, catalogs), use **`expo-sqlite`** paired with **Drizzle ORM** instead of stuffing large JSON blobs into key-value storage.

Notes on this pattern:
- **Key length.** MMKV documents a maximum encryption key length of 16 bytes; a longer string is not a stronger key. Treat MMKV encryption as at-rest protection for cached data, not as the vault for credentials. Verify the constructor API for the installed major version — newer `react-native-mmkv` majors replace `new MMKV(...)` with a factory function.
- **Tokens go directly in SecureStore**, not in MMKV. SecureStore values are small (keep each item to a couple of kilobytes; larger values are rejected or warned about on some platforms), so store the refresh token there and keep the access token in memory.
- **`AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY`** lets background tasks and push handlers read the key while the device is locked after first unlock, and keeps it out of device-to-device backups. Use `WHEN_UNLOCKED_THIS_DEVICE_ONLY` when nothing in the background needs the value.
- **Reinstall behaviour differs.** iOS Keychain items can survive an uninstall; Android Keystore entries do not. On first launch after install, detect a fresh app sandbox (no MMKV marker) and clear stale SecureStore items so a previous user's session is not resurrected.

### Storage decision table

| Data | Store | Why |
|---|---|---|
| Refresh token, API credentials, biometric-gated secrets | `expo-secure-store` | Hardware-backed keystore; supports `requireAuthentication` |
| Flags, preferences, small cached JSON, query cache | MMKV | Synchronous, fast, simple; whole value rewritten per write |
| Lists you filter, sort, join, or paginate; outbox of pending writes | `expo-sqlite` (+ Drizzle) | Indexed queries, transactions, schema migrations |
| Downloaded media and documents | `expo-file-system` in the document or cache directory | Blobs do not belong in a database or key-value store |
| Anything in `AsyncStorage` | Migrate | Unencrypted, asynchronous, and slower for the same job |

---

## 5. 60/120 FPS UI-Thread Gestures & High-Throughput Lists

### 5.1 Reanimated Worklets + Gesture Handler
```tsx
// src/components/SwipeableCard.tsx
import type { ReactNode } from 'react';
import { Dimensions, StyleSheet } from 'react-native';
import { Gesture, GestureDetector } from 'react-native-gesture-handler';
import Animated, { runOnJS, useAnimatedStyle, useSharedValue, withSpring } from 'react-native-reanimated';

const SCREEN_WIDTH = Dimensions.get('window').width;
const SWIPE_THRESHOLD = SCREEN_WIDTH * 0.3;

export function SwipeableCard({ onDismiss, children }: { onDismiss: () => void; children: ReactNode }) {
  const translateX = useSharedValue(0);

  const panGesture = Gesture.Pan()
    .activeOffsetX([-12, 12]) // let vertical list scrolling win until the drag is clearly horizontal
    .onChange((event) => {
      'worklet';
      translateX.value = event.translationX;
    })
    .onEnd(() => {
      'worklet';
      if (Math.abs(translateX.value) > SWIPE_THRESHOLD) {
        translateX.value = withSpring(Math.sign(translateX.value) * SCREEN_WIDTH, {}, () => {
          runOnJS(onDismiss)();
        });
      } else {
        translateX.value = withSpring(0);
      }
    });

  const animatedStyle = useAnimatedStyle(() => ({
    transform: [{ translateX: translateX.value }],
  }));

  return (
    <GestureDetector gesture={panGesture}>
      <Animated.View style={[styles.card, animatedStyle]}>{children}</Animated.View>
    </GestureDetector>
  );
}

const styles = StyleSheet.create({
  card: { width: '100%', borderRadius: 16, backgroundColor: '#ffffff', elevation: 3 },
});
```

Worklet rules that explain most Reanimated bugs:
- A worklet is copied to the UI runtime. It captures the *values* of outer variables at creation time; mutating a captured plain object on the JS side is not visible on the UI thread. Share state through `useSharedValue`.
- Calling a regular JS function from a worklet crashes or silently does nothing. Cross back with `runOnJS(fn)(args)` (newer Reanimated majors move this to a `scheduleOnRN` helper in the separate worklets package — check the installed version's API).
- Reading `sharedValue.value` during React render ties render to an animation value and triggers warnings; read it only inside `useAnimatedStyle`, `useDerivedValue`, or gesture callbacks.
- Animate `transform` and `opacity`. Animating `width`, `height`, `margin`, or `top` forces layout every frame; it works for a single element and falls apart in lists.
- Honour reduced motion: `useReducedMotion()` from Reanimated returns the system setting; replace springs and parallax with instant or fade transitions when it is true.
- The 30%-of-width dismiss threshold above is a starting point; add a velocity check (`event.velocityX`) so a short fast flick also dismisses.

### 5.2 Virtualized Lists (`@shopify/flash-list`)
Use **`@shopify/flash-list`** (or `LegendList`) instead of `ScrollView` / `FlatList` for large dynamic feeds, providing `keyExtractor`, `getItemType`, and calibrated `estimatedItemSize` (in FlashList v1) so recycled native views match the incoming item and blank cells during fast scrolls are minimized.

```tsx
// src/features/orders/OrderList.tsx
import { FlashList, type ListRenderItem } from '@shopify/flash-list';
import { memo, useCallback } from 'react';
import { Pressable, Text } from 'react-native';

type Row =
  | { kind: 'header'; id: string; title: string }
  | { kind: 'order'; id: string; reference: string; totalLabel: string };

const OrderRow = memo(function OrderRow({ row, onPress }: { row: Extract<Row, { kind: 'order' }>; onPress: (id: string) => void }) {
  return (
    <Pressable accessibilityRole="button" onPress={() => onPress(row.id)} style={{ padding: 16 }}>
      <Text>{row.reference}</Text>
      <Text>{row.totalLabel}</Text>
    </Pressable>
  );
});

export function OrderList({ rows, onOpen, onEndReached }: { rows: Row[]; onOpen: (id: string) => void; onEndReached: () => void }) {
  const renderItem = useCallback<ListRenderItem<Row>>(
    ({ item }) =>
      item.kind === 'header' ? (
        <Text accessibilityRole="header" style={{ padding: 16, fontWeight: '600' }}>{item.title}</Text>
      ) : (
        <OrderRow row={item} onPress={onOpen} />
      ),
    [onOpen],
  );

  return (
    <FlashList
      data={rows}
      renderItem={renderItem}
      keyExtractor={(item) => item.id}
      getItemType={(item) => item.kind}
      onEndReached={onEndReached}
      onEndReachedThreshold={0.5}
    />
  );
}
```

List rules:
- **Recycling reuses component instances.** Local `useState` inside a row survives into the next item rendered in that cell. Derive row state from props, or reset it keyed on the item id.
- **`getItemType`** keeps headers and rows in separate recycle pools; without it a header cell gets reused for a row and must be fully re-laid out.
- **Do the formatting upstream.** Format currency and dates in a `select` on the query (§7), not in the row component, so scrolling does not run `Intl` on every recycle.
- **Stable `renderItem` and callbacks.** An inline arrow recreated each render defeats `memo` on rows. The React Compiler, when enabled, handles this automatically; do not mix it with manual memoization habits blindly — measure.
- **Under roughly a screen or two of static content, use `ScrollView`.** Virtualization has overhead and complicates layout; it pays off when item count is unbounded.

### 5.3 Images

Use `expo-image` rather than the core `Image` for anything fetched from the network: it provides a disk cache, placeholders, and priority control.

```tsx
// src/components/ProductImage.tsx
import { Image } from 'expo-image';

export function ProductImage({ uri, blurhash, id }: { uri: string; blurhash?: string; id: string }) {
  return (
    <Image
      source={{ uri }}
      placeholder={blurhash ? { blurhash } : undefined}
      contentFit="cover"
      transition={150}
      cachePolicy="memory-disk"
      recyclingKey={id}
      accessibilityIgnoresInvertColors
      style={{ width: 96, height: 96, borderRadius: 8 }}
    />
  );
}
```

- `recyclingKey` clears the previous bitmap when a recycled cell receives a new item, so the wrong image never flashes.
- Request images at display size from the CDN (width × pixel ratio). Decoding a multi-megapixel photo into a 96-point thumbnail is the most common cause of memory pressure and scroll jank in feeds.
- Always give images explicit dimensions or an aspect ratio; unknown sizes cause layout shifts that defeat list size estimation.

---

## 6. EAS Build, Submit & Safe OTA Updates (`eas.json`)

- **Native changes (new SDK, Expo Module, permissions)** → **EAS Build** (`eas build --platform all --profile production`).
- **Pure JS/TS/Asset fixes** → **EAS Update** (`eas update --branch production`) guarded by strict `runtimeVersion: { policy: "appVersion" }` in `app.json` so JS bundles never load onto incompatible native binaries.

### 6.1 Development builds vs Expo Go

| | Expo Go | Development build (`expo-dev-client`) |
|---|---|---|
| Native code included | Fixed set bundled in the store app | Exactly your app's native dependencies and config plugins |
| Custom native modules, config plugins, app-specific entitlements | Not possible | Yes |
| Push notifications, verified deep links, your bundle identifier | Limited or unavailable | Yes |
| Matches production binary | No | Yes, plus the dev launcher |
| Use for | Tutorials, quick prototypes | Every real project from day one |

Create one with `eas build --profile development` and rebuild only when native dependencies or config change; JS iteration then works against the dev server exactly as in Expo Go.

### 6.2 `eas.json` profiles

```json
{
  "cli": { "version": ">= 12.0.0", "appVersionSource": "remote" },
  "build": {
    "development": {
      "developmentClient": true,
      "distribution": "internal",
      "channel": "development",
      "env": { "APP_VARIANT": "development" }
    },
    "preview": {
      "distribution": "internal",
      "channel": "preview",
      "env": { "APP_VARIANT": "preview" }
    },
    "production": {
      "autoIncrement": true,
      "channel": "production",
      "env": { "APP_VARIANT": "production" }
    }
  },
  "submit": {
    "production": {
      "ios": { "ascAppId": "0000000000" },
      "android": { "track": "internal", "releaseStatus": "draft" }
    }
  }
}
```

The CLI version constraint is illustrative — set it to the range your team has verified. Use `APP_VARIANT` in `app.config.ts` to give each profile its own bundle identifier and name so development, preview, and production builds install side by side.

### 6.3 Config plugins

A config plugin is a function that edits the generated native project during `expo prebuild`. It is the only durable place for native tweaks under CNG; a manual edit in `ios/` or `android/` is erased by the next clean prebuild.

```typescript
// plugins/withBackgroundSync.ts
import { AndroidConfig, type ConfigPlugin, withAndroidManifest, withInfoPlist } from 'expo/config-plugins';

type Props = { taskIdentifier: string };

const withBackgroundSync: ConfigPlugin<Props> = (config, { taskIdentifier }) => {
  config = withInfoPlist(config, (mod) => {
    const existing = mod.modResults.BGTaskSchedulerPermittedIdentifiers;
    const identifiers = new Set<string>(Array.isArray(existing) ? existing : []);
    identifiers.add(taskIdentifier);
    mod.modResults.BGTaskSchedulerPermittedIdentifiers = [...identifiers];
    return mod;
  });

  config = withAndroidManifest(config, (mod) => {
    const permissions = mod.modResults.manifest['uses-permission'] ?? [];
    const name = 'android.permission.RECEIVE_BOOT_COMPLETED';
    if (!permissions.some((p) => p.$['android:name'] === name)) {
      permissions.push({ $: { 'android:name': name } });
    }
    mod.modResults.manifest['uses-permission'] = permissions;
    AndroidConfig.Manifest.getMainApplicationOrThrow(mod.modResults);
    return mod;
  });

  return config;
};

export default withBackgroundSync;
```

Plugins must be idempotent (prebuild may run them more than once) and must merge with, not overwrite, existing values. Prefer the typed `with*` mods; `withDangerousMod` edits raw files and breaks when the template changes. Verify with `npx expo prebuild --clean` followed by a build, and keep `ios/` and `android/` in `.gitignore` so nobody is tempted to hand-edit them.

### 6.4 Build → submit → update pipeline

```yaml
# .github/workflows/mobile.yml
name: mobile
on:
  push:
    branches: [main]
  pull_request:

jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version-file: .nvmrc
          cache: npm
      - run: npm ci
      - run: npx expo-doctor@latest
      - run: npx tsc --noEmit
      - run: npx jest --ci

  ship:
    needs: verify
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version-file: .nvmrc
          cache: npm
      - run: npm ci
      - uses: expo/expo-github-action@v8
        with:
          eas-version: latest
          token: ${{ secrets.EXPO_TOKEN }}
      - name: Fingerprint decides between OTA update and native build
        run: bash scripts/ship.sh
```

```bash
#!/usr/bin/env bash
# scripts/ship.sh — build natively only when the native fingerprint changed.
set -euo pipefail

CURRENT_FINGERPRINT="$(npx @expo/fingerprint@latest fingerprint:generate | node -e 'process.stdin.on("data", d => process.stdout.write(JSON.parse(d).hash))')"
LAST_BUILT_FINGERPRINT="$(cat .eas/last-native-fingerprint 2>/dev/null || true)"

if [[ "${CURRENT_FINGERPRINT}" != "${LAST_BUILT_FINGERPRINT}" ]]; then
  eas build --platform all --profile production --non-interactive --auto-submit
else
  eas update --channel production --message "$(git log -1 --pretty=%s)" --non-interactive
fi
```

How the last-built fingerprint is stored (a committed file, a CI cache, or EAS build metadata) is a project choice; the principle is that the *native fingerprint*, not a human, decides whether an OTA update is safe.

### 6.5 OTA update safety

| Runtime version policy | Behaviour | Choose when |
|---|---|---|
| `appVersion` | Updates target binaries with the same `version` string | Simple; you bump `version` whenever native code changes and accept the manual discipline |
| `fingerprint` | Runtime version is a hash of native-affecting inputs | CI-driven releases; removes the "forgot to bump" failure |
| Manual string | You set it | Rarely; only with a documented compatibility scheme |

- **A mismatched update is the worst failure mode**: JS that calls a native module the installed binary lacks crashes on launch for every user who receives it. The runtime version is what prevents the update from being delivered to that binary — never work around it.
- **Roll out gradually.** Publish to a percentage of users first (EAS Update supports percentage rollouts; check `eas update --help` for the current flags), watch crash-free rate, then widen. Keep the previous update available so a rollback is a republish, not a store release.
- **Decide when updates apply.** The default loads a downloaded update on the next cold start. Forcing `Updates.reloadAsync()` mid-session discards in-memory state; only do it at a safe point (after sign-in, on an explicit "Update now" tap).
- **Store policy.** OTA updates may change JS and assets within the app's reviewed purpose. Shipping a materially different feature set through OTA risks store rejection; send those through review.
- **Updates are code delivery.** Protect `EXPO_TOKEN` like a signing key and consider EAS Update code signing so devices verify update manifests against a certificate embedded in the build.

---

## 7. Data Layer: TanStack Query with Offline Persistence

Server state lives in TanStack Query; local UI state lives in component state or a small store (Zustand). Do not copy server data into a global store — two sources of truth drift.

```tsx
// src/lib/query.tsx
import NetInfo from '@react-native-community/netinfo';
import { createSyncStoragePersister } from '@tanstack/query-sync-storage-persister';
import { focusManager, onlineManager, QueryClient } from '@tanstack/react-query';
import { PersistQueryClientProvider } from '@tanstack/react-query-persist-client';
import { type ReactNode, useEffect } from 'react';
import { AppState, type AppStateStatus } from 'react-native';

import { storage } from '@/lib/storage';

const DAY_MS = 24 * 60 * 60 * 1000;

onlineManager.setEventListener((setOnline) =>
  NetInfo.addEventListener((state) => setOnline(state.isConnected === true && state.isInternetReachable !== false)),
);

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,          // starting point: tune per query to how fast the data really changes
      gcTime: DAY_MS,             // must be >= persister maxAge or restored entries are collected immediately
      retry: 2,
      networkMode: 'offlineFirst', // serve cache when offline; pause the fetch instead of failing it
    },
    mutations: { networkMode: 'offlineFirst', retry: 3 },
  },
});

const persister = createSyncStoragePersister({
  storage: {
    getItem: (key) => storage().getString(key) ?? null,
    setItem: (key, value) => storage().set(key, value),
    removeItem: (key) => storage().delete(key),
  },
  throttleTime: 1_000,
});

export function AppQueryProvider({ children }: { children: ReactNode }) {
  useEffect(() => {
    const onChange = (status: AppStateStatus) => focusManager.setFocused(status === 'active');
    const subscription = AppState.addEventListener('change', onChange);
    return () => subscription.remove();
  }, []);

  return (
    <PersistQueryClientProvider
      client={queryClient}
      persistOptions={{
        persister,
        maxAge: DAY_MS,
        buster: 'schema-v3', // bump when cached response shapes change so stale shapes are discarded
        dehydrateOptions: { shouldDehydrateQuery: (query) => query.meta?.persist === true },
      }}
      onSuccess={() => void queryClient.resumePausedMutations()}
    >
      {children}
    </PersistQueryClientProvider>
  );
}
```

`initEncryptedStorage()` from §4 must resolve before this provider mounts (await it while the splash screen is visible). Persist only queries that opt in through `meta.persist`; never persist responses containing secrets or data another user of the device must not see, and clear the persisted cache on sign-out.

### 7.1 Validated fetch, query keys, optimistic mutation

```typescript
// src/features/orders/api.ts
import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';

import { apiFetch } from '@/lib/http';

const orderSchema = z.object({
  id: z.string(),
  reference: z.string(),
  totalCents: z.number().int(),
  status: z.enum(['open', 'cancelled', 'fulfilled']),
});
export type Order = z.infer<typeof orderSchema>;

export const orderKeys = {
  all: ['orders'] as const,
  list: () => [...orderKeys.all, 'list'] as const,
  detail: (id: string) => [...orderKeys.all, 'detail', id] as const,
};

export const ordersQuery = queryOptions({
  queryKey: orderKeys.list(),
  queryFn: async ({ signal }) => z.array(orderSchema).parse(await apiFetch('/orders', { signal })),
  meta: { persist: true },
});

export function useCancelOrder() {
  const client = useQueryClient();
  return useMutation({
    mutationKey: ['orders', 'cancel'],
    mutationFn: (id: string) =>
      apiFetch(`/orders/${encodeURIComponent(id)}/cancel`, {
        method: 'POST',
        headers: { 'Idempotency-Key': `cancel-${id}` },
      }),
    onMutate: async (id) => {
      await client.cancelQueries({ queryKey: orderKeys.list() });
      const previous = client.getQueryData<Order[]>(orderKeys.list());
      client.setQueryData<Order[]>(orderKeys.list(), (orders) =>
        orders?.map((order) => (order.id === id ? { ...order, status: 'cancelled' } : order)),
      );
      return { previous };
    },
    onError: (_error, _id, context) => {
      if (context?.previous) client.setQueryData(orderKeys.list(), context.previous);
    },
    onSettled: () => client.invalidateQueries({ queryKey: orderKeys.all }),
  });
}
```

Offline mutation rules:
- A mutation paused offline is persisted as data only; its `mutationFn` is not serializable. After an app restart it can resume only if `queryClient.setMutationDefaults(['orders', 'cancel'], { mutationFn })` was registered at startup for the same `mutationKey`.
- A replayed mutation may be sent twice (the first attempt may have reached the server before connectivity dropped). Every offline-capable write needs an idempotency key the server honours.
- For writes that must survive days offline, be ordered, or be conflict-resolved, a persisted TanStack mutation queue is not enough — use a SQLite outbox table drained by a sync routine.
- Validate every response at the boundary (R-060). A TypeScript generic on `fetch` is an assertion, not a check; a changed API shape then fails deep inside a component instead of at the parse.

---

## 8. Push Notifications

```typescript
// src/features/notifications/register.ts
import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import { Platform } from 'react-native';

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: false,
    shouldSetBadge: false,
  }),
});

export type PushRegistration =
  | { status: 'granted'; token: string }
  | { status: 'denied' | 'unsupported' };

export async function registerForPush(): Promise<PushRegistration> {
  if (!Device.isDevice) return { status: 'unsupported' };

  if (Platform.OS === 'android') {
    // The channel must exist before the Android 13+ permission prompt can appear.
    await Notifications.setNotificationChannelAsync('orders', {
      name: 'Order updates',
      importance: Notifications.AndroidImportance.DEFAULT,
    });
  }

  const current = await Notifications.getPermissionsAsync();
  const settled = current.granted ? current : await Notifications.requestPermissionsAsync();
  if (!settled.granted) return { status: 'denied' };

  const projectId = Constants.expoConfig?.extra?.eas?.projectId as string | undefined;
  if (!projectId) throw new Error('EAS projectId missing from app config');

  const { data: token } = await Notifications.getExpoPushTokenAsync({ projectId });
  return { status: 'granted', token };
}
```

- **Ask in context.** iOS shows the system prompt once; request permission after the user does something that makes notifications obviously useful, not on first launch.
- **Tokens rotate.** Send the token to your backend on every launch with the device id and user id; delete it server-side on sign-out and when the push service reports the device as unregistered.
- **Route taps through the same validation as deep links.** Handle `Notifications.addNotificationResponseReceivedListener` for a running app and `Notifications.getLastNotificationResponseAsync()` for a cold start; parse the payload with a schema and navigate with a typed `Href`. A push payload is external input.
- **No sensitive content in the payload.** It transits Apple/Google infrastructure and appears on the lock screen. Send an identifier and fetch details after the app opens.
- **Test on physical devices with a development build.** Remote push does not work in simulators in general, and Expo Go does not support it on all platforms.
- The handler field names (`shouldShowBanner` / `shouldShowList`) follow recent `expo-notifications` versions; older versions used `shouldShowAlert`. Check the installed version's types.

---

## 9. Native Modules with the Expo Modules API

Generate a local module with `npx create-expo-module@latest --local`; it lands in `modules/` and is autolinked into development and production builds.

```swift
// modules/device-integrity/ios/DeviceIntegrityModule.swift
import ExpoModulesCore
import UIKit

public class DeviceIntegrityModule: Module {
  public func definition() -> ModuleDefinition {
    Name("DeviceIntegrity")

    Events("onScreenCaptureChange")

    AsyncFunction("isScreenCaptured") { () -> Bool in
      await MainActor.run { UIScreen.main.isCaptured }
    }

    OnStartObserving {
      NotificationCenter.default.addObserver(
        self,
        selector: #selector(self.captureChanged),
        name: UIScreen.capturedDidChangeNotification,
        object: nil
      )
    }

    OnStopObserving {
      NotificationCenter.default.removeObserver(self)
    }
  }

  @objc private func captureChanged() {
    sendEvent("onScreenCaptureChange", ["captured": UIScreen.main.isCaptured])
  }
}
```

```kotlin
// modules/device-integrity/android/src/main/java/expo/modules/deviceintegrity/DeviceIntegrityModule.kt
package expo.modules.deviceintegrity

import android.view.WindowManager
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class DeviceIntegrityModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("DeviceIntegrity")

    Events("onScreenCaptureChange")

    AsyncFunction("setSecureScreen") { enabled: Boolean ->
      val activity = appContext.currentActivity ?: throw Exceptions.MissingActivity()
      activity.runOnUiThread {
        if (enabled) {
          activity.window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        } else {
          activity.window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
        }
      }
    }
  }
}
```

```typescript
// modules/device-integrity/index.ts
import { NativeModule, requireNativeModule } from 'expo';

type DeviceIntegrityEvents = {
  onScreenCaptureChange: (event: { captured: boolean }) => void;
};

declare class DeviceIntegrityModule extends NativeModule<DeviceIntegrityEvents> {
  isScreenCaptured(): Promise<boolean>;
  setSecureScreen(enabled: boolean): Promise<void>;
}

export default requireNativeModule<DeviceIntegrityModule>('DeviceIntegrity');
```

Module design rules:
- Keep the TypeScript surface identical across platforms; when a capability exists on one platform only, expose it and return a typed "unsupported" result on the other rather than omitting the function.
- Use `AsyncFunction` by default. A synchronous `Function` blocks the JS thread for its full duration; reserve it for memory-speed getters.
- Throw typed exceptions from native code; they arrive in JS as rejected promises with a `code`. Do not return error strings.
- A new or changed module changes the native fingerprint: it requires a new build and must never be delivered behind an OTA update to older binaries (§6.5).

---

## 10. Testing & CI Diagnostics

- **Dependency & Architecture Gate**: `npx expo-doctor@latest` (must exit 0 in CI).
- **Unit & Component**: Jest (`jest-expo`) + `@testing-library/react-native`.
- **Native E2E**: **Maestro** (`maestro test .maestro/flows/`) for declarative YAML user-journey flows on iOS Simulator & Android Emulator with less setup than Appium/Detox.

| Layer | Tool | Covers | Does not cover |
|---|---|---|---|
| Pure logic (formatters, reducers, schemas) | Jest | Fast, exhaustive cases | Rendering |
| Component and screen behaviour | Jest + RNTL, `expo-router/testing-library` | User-visible behaviour with native modules mocked | Real native modules, layout, gestures |
| User journeys on a real binary | Maestro (or Detox) | Navigation, permissions, deep links, native modules | Edge-case permutations — too slow |
| Native compatibility | `expo-doctor`, a preview build per PR | Dependency/SDK mismatches | Runtime behaviour |

```tsx
// src/features/orders/__tests__/OrdersScreen.test.tsx
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, userEvent, waitFor } from '@testing-library/react-native';
import type { ReactNode } from 'react';

import { OrdersScreen } from '../OrdersScreen';
import * as http from '@/lib/http';

jest.mock('@/lib/http');
const apiFetch = jest.mocked(http.apiFetch);

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe('OrdersScreen', () => {
  it('shows orders and opens one when pressed', async () => {
    apiFetch.mockResolvedValueOnce([{ id: 'o1', reference: 'ORD-1001', totalCents: 2500, status: 'open' }]);
    const onOpen = jest.fn();
    const user = userEvent.setup();

    render(<OrdersScreen onOpen={onOpen} />, { wrapper });

    await user.press(await screen.findByRole('button', { name: /ORD-1001/ }));
    expect(onOpen).toHaveBeenCalledWith('o1');
  });

  it('offers a retry when the request fails', async () => {
    apiFetch.mockRejectedValueOnce(new Error('network down'));
    render(<OrdersScreen onOpen={jest.fn()} />, { wrapper });

    await waitFor(() => expect(screen.getByRole('button', { name: 'Retry' })).toBeOnTheScreen());
  });
});
```

Query by role and accessible name, as a screen-reader user would; a test that needs `testID` to find a button is also reporting a missing accessibility label. Mock at the network boundary (the `http` module or MSW), not at the hook, so query keys, caching, and schema parsing are exercised.

```yaml
# .maestro/flows/cancel-order.yaml
appId: com.example.shop
---
- launchApp:
    clearState: true
- tapOn: "Email"
- inputText: ${E2E_EMAIL}
- tapOn: "Password"
- inputText: ${E2E_PASSWORD}
- tapOn: "Sign in"
- assertVisible: "Orders"
- tapOn: "ORD-1001"
- tapOn: "Cancel order"
- assertVisible: "Cancelled"
- openLink: "https://shop.example.com/orders/ORD-1001"
- assertVisible: "Order #ORD-1001"
```

Run E2E against a release-like build (preview profile) pointed at a seeded test backend, pass credentials with `maestro test -e E2E_EMAIL="$E2E_EMAIL"`, and keep the suite to the handful of journeys whose failure would block a release.

---

## 11. Performance Profiling & Security

### 11.1 Profiling workflow

1. **Measure a release build on a low-end physical device.** Development mode disables optimizations and adds checks; numbers from it are not representative.
2. **Find the thread.** The in-app performance monitor shows JS and UI frame rates separately. JS low, UI fine → React work (go to step 3). UI low → native views, images, or layout (go to step 4).
3. **JS thread**: React DevTools Profiler (opened from React Native DevTools) to find components that re-render without prop changes; the Hermes sampling profiler for long functions. Typical fixes: move derived data into a query `select`, split context so unrelated consumers do not re-render, defer non-urgent updates with `useDeferredValue`.
4. **UI thread**: Xcode Instruments (Time Profiler, Hangs) and Android Studio Profiler / Perfetto system traces. Typical fixes: smaller images, flatter view trees, fewer overdrawn translucent layers, list virtualization.
5. **Startup**: measure time to first meaningful screen. Reduce the work in the root layout, load fonts/assets needed for the first screen only, and inspect the bundle with Expo Atlas (`EXPO_UNSTABLE_ATLAS=true npx expo export`, or the current invocation in the Expo docs) to find large dependencies pulled into the initial bundle.
6. **Memory**: watch for growth across repeated navigation to the same screen; leaked subscriptions and oversized image caches are the usual sources.

Set budgets the team agrees on (for example cold start and list scroll frame rate on a named reference device) and track them per release; a budget nobody measures is not a budget.

### 11.2 Security

| Risk | Control |
|---|---|
| Secrets in the bundle | Anything in JS — including every `EXPO_PUBLIC_*` variable — ships to users and is extractable. Only public identifiers belong there; real secrets stay on a server. Build-time secrets go in EAS environment variables/secrets, not in `eas.json` or the repo (R-064) |
| Token theft from storage | Refresh token in `expo-secure-store`; access token in memory; nothing in `AsyncStorage` |
| Malicious deep link or push payload | Schema-validate params; no state changes or credential handling directly from link parameters |
| OAuth interception via custom scheme | Authorization Code flow with PKCE through `expo-auth-session` using the system browser; prefer verified https redirects |
| Network interception | HTTPS only (leave iOS ATS and Android cleartext defaults in place). Add certificate pinning for high-risk APIs, with a backup pin and a rotation plan — a pinned app with an expired pin is bricked until a store release |
| Sensitive screens in screenshots / app switcher | `FLAG_SECURE` on Android and a privacy overlay on background on iOS (e.g. `expo-screen-capture`) |
| Local data after sign-out | Clear SecureStore items, MMKV instances, persisted query cache, and SQLite user tables |
| Rooted / jailbroken devices | Detection is advisory and bypassable; use platform attestation (Play Integrity, App Attest) verified server-side when the threat model needs it |
| Compromised OTA channel | Restrict `EXPO_TOKEN`, enable update code signing, review who can publish to the production channel |
| Logging | No tokens or personal data in logs or crash breadcrumbs; route logs through one logger that strips them in production builds |

The device is not a trusted environment: all authorization decisions are made by the API. Client checks only shape the UI.

---

## 12. Common Pitfalls & Anti-Patterns

| Anti-Pattern | Root Cause | Remediated Standard |
|---|---|---|
| **Animating with React `useState`** | Drives layout recalculations on the JS thread | Use `react-native-reanimated` `useSharedValue` + worklets on UI thread |
| **Hardcoded MMKV encryption key or `AsyncStorage` tokens** | Plaintext key in bundle or unencrypted disk file (R-064) | Store secrets and encryption keys exclusively in `expo-secure-store` |
| **Unbounded `ScrollView` for 500+ items** | Mounts every native view simultaneously (OOM crash) | Use `@shopify/flash-list` with `keyExtractor` and `getItemType` |
| **OTA bundle/native mismatch** | Shipping JS requiring a newly installed native module via OTA | Pin `runtimeVersion: { policy: "appVersion" }` and cut an EAS Build for native changes |
| **Hand-editing `ios/` or `android/` under CNG** | Edits vanish on the next `expo prebuild --clean` | Express the change as a config plugin (§6.3) |
| **Developing only in Expo Go** | The app later needs a native module or entitlement Expo Go cannot provide | Use a development build from the start (§6.1) |
| **Secrets in `EXPO_PUBLIC_*` variables** | These are inlined into the shipped bundle | Keep secrets server-side; proxy third-party APIs that need a secret key |
| **Trusting route params or push payloads** | Deep links are attacker-controlled input | Parse with a schema; never act on a link without user confirmation |
| **Copying server data into a global store** | Two caches drift; invalidation is forgotten | Server state stays in TanStack Query; derive with `select` |
| **Persisting every query** | Cache contains another user's or sensitive data; restores stale shapes | Opt-in `meta.persist`, a `buster`, and clearing on sign-out |
| **Local state inside recycled list rows** | FlashList reuses instances, so state leaks between items | Derive from props or reset by item id |
| **Installing packages with `npm install` directly** | Picks versions incompatible with the SDK's native code | `npx expo install`, then `npx expo-doctor` |
| **`runOnJS` on every frame of a gesture** | Reintroduces a JS-thread round trip per frame | Keep per-frame logic in the worklet; cross to JS once at gesture end |
| **Profiling in development mode** | Dev mode is far slower and misattributes cost | Profile release builds on a low-end device |

---

## 13. Verification Checklist

- [ ] New Architecture (Fabric + TurboModules + Hermes) active and `npx expo-doctor@latest` passes with 0 errors.
- [ ] Zero secrets or hardcoded encryption keys in source; credentials stored in `expo-secure-store`.
- [ ] Large lists virtualized via `@shopify/flash-list`; gestures/animations execute on UI thread via Reanimated.
- [ ] Expo Router typed routes and Universal/App Links configured and tested on physical devices.
- [ ] `tsc --noEmit`, Jest/RNTL tests, and Maestro E2E flows pass cleanly in CI.
- [ ] Development builds (not Expo Go) are used for day-to-day work; `ios/` and `android/` are git-ignored and every native tweak lives in a config plugin.
- [ ] Runtime version policy set; native-affecting changes go through EAS Build, and OTA updates roll out gradually with a tested rollback.
- [ ] Route params, push payloads, and API responses are schema-validated at the boundary.
- [ ] Persisted query cache is opt-in, versioned with a `buster`, and cleared with all other local data on sign-out.
- [ ] Offline-capable mutations carry idempotency keys and have `setMutationDefaults` registered at startup.
- [ ] Push permission requested in context; tokens registered per launch and removed on sign-out.
- [ ] Performance measured on a release build on a low-end device; reduced-motion setting respected.

<!-- devskill:eof path=frameworks/mobile/react-native-expo.md read-check=6690c6 -->
