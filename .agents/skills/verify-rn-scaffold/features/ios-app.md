# iOS app

The iOS app journey proves that a generated project configures CocoaPods cleanly, compiles with Xcode for iOS Simulator, connects to Metro, and renders the starter screen with navigation and custom icon fonts on a real iOS Simulator without crashing.

## Sub-features

- `ios-config` validates `ios/Podfile` Ruby syntax, `Info.plist` and `project.pbxproj` plist integrity, that every target the shared Xcode scheme references exists in `project.pbxproj` (`missing_scheme_targets == []`), and `SceneDelegate.swift` module registration.
- `ios-pods` installs CocoaPods dependencies (`ReactNativeCore`, `ReactNativeDependencies`, Hermes, Codegen, and all seven autolinked native libraries).
- `ios-build` compiles `ios/<slug>.xcworkspace` for `iphonesimulator` using `xcodebuild`.
- `ios-simulator-launch` boots an iPhone Simulator, connects to an isolated ephemeral-port Metro server via `-RCT_jsLocation`, launches the built `.app`, confirms zero fatal log errors, and captures a screenshot.

## How to get to it (user POV)

- Inside the generated project, run `cd ios && pod install` (or `bundle install && bundle exec pod install`).
- Start Metro with `yarn start` and launch on an iOS Simulator with `yarn ios` (or open `ios/<slug>.xcworkspace` in Xcode and press Run).

## Driving it with verify_rn_scaffold

Preconditions:

- `launch` succeeded in `$RUN_DIR` and `doctor` reports `"ready": true`.
- Full Xcode (`xcodebuild -version`), CocoaPods (`pod --version`), and at least one available iPhone Simulator runtime are installed (`doctor.host.xcode.live_simulator_ready == true`).

- **Build and run on iOS Simulator.** Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py ios --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"`. Pass `--ios-udid <udid>` to target a specific simulator instead of the newest available iPhone.
- **Confirm observable state.** Exit code `0` confirms `config_checks.passed == true`, `pod_install.exit_code == 0`, `xcodebuild.exit_code == 0`, `live_simulator.simulator_fetched_metro_bundle == true`, `live_simulator.app_alive_after_render == true`, and `live_simulator.fatal_log_markers == []`.
- **Inspect screenshot and logs.** Open `$EVIDENCE_DIR/ios-app/ios-simulator.png` to verify the `Your App` header, `Welcome to your brand new app!`, FontAwesome `pied-piper-alt`, and Icomoon `bomb` icons rendered with no RedBox.
- **Proof.** Retain `$EVIDENCE_DIR/ios-app/result.json`, `ios-pod-install.log`, `ios-xcodebuild.log`, `ios-metro.log`, `ios-sim-launch.log`, `ios-sim-app.log`, and `ios-simulator.png`.

## Gotchas

- If `pod --version` or `pod install` fails with `linked to incompatible ... Ruby ... nkf.bundle`, rebuild the native gem for the active Ruby version (`gem pristine nkf --version 0.2.0` or reinstall `nkf`).
- Passing `RCT_METRO_PORT` to `xcodebuild` does not override `RCTBundleURLProvider` at runtime; the harness launches the simulator app with `-RCT_jsLocation 127.0.0.1:<port>` so it reaches the run's ephemeral Metro port without colliding with port `8081`.
- The harness shuts down the iOS Simulator during teardown only if this run booted it; an already-booted developer simulator is left running after terminating only the test app bundle ID.
- The template's pods all declare the React Native minimum, so the harness build does not exercise the Podfile's `raise_resource_bundle_deployment_targets`. To check it, add a pod whose podspec declares an older iOS target and a resource bundle (for example `yarn add @react-native-async-storage/async-storage@^3.1.1`), run `pod install`, and confirm `xcodebuild -project Pods/Pods.xcodeproj -target AsyncStorage-AsyncStorage_resources -showBuildSettings | grep ' IPHONEOS_DEPLOYMENT_TARGET ='` reports `15.1`. Without the hook it reports `13.0`, and Xcode 27 fails with `IPHONEOS_DEPLOYMENT_TARGET is set to 13.0, but the range of supported deployment target versions is 15.0 to 27.2.x`.
- Running `pod install` by hand from a shell with no UTF-8 locale fails with `Unicode Normalization not appropriate for ASCII-8BIT`; export `LANG=en_US.UTF-8` first. Harness runs are unaffected because Python passes `LC_CTYPE=UTF-8` to child processes when the shell locale is `C`.
- The first `pod install` downloads prebuilt `ReactNativeDependencies` tarballs into `~/Library/Caches/ReactNative`; subsequent runs reuse that shared cache.
