# Metro bundling

Metro bundling compiles the generated app's JavaScript and assets for Android and iOS production builds and serves live development bundles over HTTP when running `yarn start`.

## Sub-features

- `metro-android-bundle` builds a standalone production bundle (`index.android.bundle`) and copies Android assets.
- `metro-ios-bundle` builds a standalone production bundle (`main.jsbundle`) and copies iOS assets.
- `metro-live-server` starts Metro on an isolated port, answers `/status` with `packager-status:running`, and serves valid development bundles for both `ios` and `android`.

## How to get to it (user POV)

- Run `yarn start` inside the generated project to launch Metro for Android Emulator, iOS Simulator, or device development.
- Run `yarn react-native bundle --platform android --dev false ...` or `--platform ios --dev false ...` (also invoked automatically by release native builds).

## Driving it with verify_rn_scaffold

Preconditions:

- `launch` succeeded in `$RUN_DIR` and `doctor` reports `"ready": true`.

- **Build production bundles and query live Metro.** Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py metro --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"`. Exit code `0` confirms:
  - Android production bundle exits `0` and writes a non-empty `index.android.bundle`.
  - iOS production bundle exits `0` and writes a non-empty `main.jsbundle`.
  - Live Metro starts on an ephemeral port, returns `packager-status:running` from `/status`, returns HTTP `200` with non-empty JS bundles from `/index.bundle?platform=ios&dev=true&minify=false` and `/index.bundle?platform=android&dev=true&minify=false`, and exits cleanly on teardown.
- **Proof.** Inspect `$EVIDENCE_DIR/metro-bundling/result.json`, `bundle-android.log`, `bundle-ios.log`, and `metro-server.log`.

## Gotchas

- Never bind Metro to default port `8081` during verification because another local React Native session may own it; the harness always picks an ephemeral port on `127.0.0.1`.
- Metro logs a known package-exports fallback warning for `react-native/src/private/featureflags/ReactNativeFeatureFlags`; this warning is non-fatal and does not prevent bundle output.
- The first dev bundle request on a freshly started Metro instance takes several seconds to transform the module graph; poll `/status` for readiness and allow up to 90 s for the first bundle HTTP response.
