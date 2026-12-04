# 📱 Mobile Delivery & Sync (`sections/mobile/`)

Cross-framework mobile concerns. Framework specifics live in `frameworks/mobile/`.

| Document | Open when |
|---|---|
| [`offline-first-sync.md`](offline-first-sync.md) | The app must work without a connection, queue writes, or resolve conflicts |
| [`mobile-release-store-delivery.md`](mobile-release-store-delivery.md) | Signing, store submission, phased rollout, OTA updates, forced upgrades, old-client compatibility |

Framework guides: [React Native / Expo](../../frameworks/mobile/react-native-expo.md), [Flutter](../../frameworks/mobile/flutter.md), [Android](../../frameworks/mobile/android-kotlin-compose.md), [iOS](../../frameworks/mobile/ios-swiftui.md).

## Shared Invariants

1. **Shipped clients cannot be recalled.** Every API change must work with versions already installed.
2. **The network is optional and the process can die at any moment.** Persist intent before acting on it.
3. **The device belongs to the user.** Treat the binary and local storage as readable; enforce authorization on the server.
4. **Background execution is a request, not a guarantee.**

<!-- devskill:eof path=sections/mobile/README.md read-check=92bfd9 -->
