# iOS app

The iOS app journey proves that a generated project configures CocoaPods cleanly, compiles React Native from its patched source with Xcode for iOS Simulator, connects to Metro, renders the starter screen with navigation and custom icon fonts on a real iOS Simulator without crashing, and draws a lone letter "I" that follows an empty `Text` in the same style.

## Sub-features

- `ios-config` validates `ios/Podfile` Ruby syntax, `Info.plist` and `project.pbxproj` plist integrity, that every target the shared Xcode scheme references exists in `project.pbxproj` (`missing_scheme_targets == []`), and `SceneDelegate.swift` module registration.
- `ios-pods` installs CocoaPods dependencies (React Native core from `node_modules/react-native`, `ReactNativeDependencies`, Hermes, Codegen, and all seven autolinked native libraries). The `Podfile` stops here if `TextLayoutManager.mm` lacks the text measurement fix from `.yarn/patches/`.
- `ios-build` compiles `ios/<slug>.xcworkspace` for `iphonesimulator` using `xcodebuild`, including React Native itself because the `Podfile` sets `RCT_USE_PREBUILT_RNCORE` to `0`.
- `ios-simulator-launch` boots an iPhone Simulator, connects to an isolated ephemeral-port Metro server via `-RCT_jsLocation`, launches the built `.app`, confirms zero fatal log errors, and captures a screenshot.
- `ios-text-probe` relaunches the app against a second Metro server that serves `scripts/ios-text-probe/ios-text-probe.js` in place of `index.js`. The probe renders a cyan tile holding an empty `Text`, then a magenta tile holding `I` in the same `Text` style. The harness screenshots it, finds both tiles by colour, and measures the share of white glyph pixels in the middle 40% of each tile.

## How to get to it (user POV)

- Inside the generated project, run `yarn install` with Yarn 2 or later, then `cd ios && pod install` (or `bundle install && bundle exec pod install`).
- Start Metro with `yarn start` and launch on an iOS Simulator with `yarn ios` (or open `ios/<slug>.xcworkspace` in Xcode and press Run).

## Driving it with verify_rn_scaffold

Preconditions:

- `launch` succeeded in `$RUN_DIR` and `doctor` reports `"ready": true`.
- Full Xcode (`xcodebuild -version`), CocoaPods (`pod --version`), and at least one available iPhone Simulator runtime are installed (`doctor.host.xcode.live_simulator_ready == true`).

- **Build and run on iOS Simulator.** Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py ios --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"`. Pass `--ios-udid <udid>` to target a specific simulator instead of the newest available iPhone.
- **Confirm observable state.** Exit code `0` confirms `config_checks.passed == true`, `pod_install.exit_code == 0`, `xcodebuild.exit_code == 0`, `live_simulator.simulator_fetched_metro_bundle == true`, `live_simulator.app_alive_after_render == true`, `live_simulator.fatal_log_markers == []`, and `live_simulator.text_probe.status == "passed"`.
- **Check the lone letter I.** `live_simulator.text_probe.letter_ink_share` must be at least `minimum_letter_ink_share` (`0.02`) and `empty_tile_ink_share` below it. A visible bold "I" measures about `0.2`. Without the React Native patch the letter tile measures `0.0` and the run fails with `The lone letter I rendered blank`.
- **Inspect screenshots and logs.** Open `$EVIDENCE_DIR/ios-app/ios-simulator.png` to verify the `Your App` header, `Welcome to your brand new app!`, FontAwesome `pied-piper-alt`, and Icomoon `bomb` icons rendered with no RedBox. Open `ios-text-probe.png` to see a white "I" on the magenta tile under the empty cyan tile.
- **Proof.** Retain `$EVIDENCE_DIR/ios-app/result.json`, `ios-pod-install.log`, `ios-xcodebuild.log`, `ios-metro.log`, `ios-sim-launch.log`, `ios-sim-app.log`, `ios-simulator.png`, `ios-text-probe-metro.log`, `ios-text-probe-launch.log`, and `ios-text-probe.png`.

## Gotchas

- If `pod --version` or `pod install` fails with `linked to incompatible ... Ruby ... nkf.bundle`, rebuild the native gem for the active Ruby version (`gem pristine nkf --version 0.2.0` or reinstall `nkf`).
- Passing `RCT_METRO_PORT` to `xcodebuild` does not override `RCTBundleURLProvider` at runtime; the harness launches the simulator app with `-RCT_jsLocation 127.0.0.1:<port>` so it reaches the run's ephemeral Metro port without colliding with port `8081`.
- The harness shuts down the iOS Simulator during teardown only if this run booted it; an already-booted developer simulator is left running after terminating only the test app bundle ID.
- The template's pods all declare the React Native minimum, so the harness build does not exercise the Podfile's `raise_resource_bundle_deployment_targets`. To check it, add a pod whose podspec declares an older iOS target and a resource bundle (for example `yarn add @react-native-async-storage/async-storage@^3.1.1`), run `pod install`, and confirm `xcodebuild -project Pods/Pods.xcodeproj -target AsyncStorage-AsyncStorage_resources -showBuildSettings | grep ' IPHONEOS_DEPLOYMENT_TARGET ='` reports `15.1`. Without the hook it reports `13.0`, and Xcode 27 fails with `IPHONEOS_DEPLOYMENT_TARGET is set to 13.0, but the range of supported deployment target versions is 15.0 to 27.2.x`.
- Running `pod install` by hand from a shell with no UTF-8 locale fails with `Unicode Normalization not appropriate for ASCII-8BIT`; export `LANG=en_US.UTF-8` first. Harness runs are unaffected because Python passes `LC_CTYPE=UTF-8` to child processes when the shell locale is `C`.
- The first `pod install` downloads prebuilt `ReactNativeDependencies` tarballs into `~/Library/Caches/ReactNative`; subsequent runs reuse that shared cache.
- Every run generates a fresh app, so `xcodebuild` always compiles React Native from source. That takes about 5 minutes on an Apple M2 Mac when nothing else is building (about 2.5 minutes with the prebuilt core), and about twice as long while another build runs at the same time. The harness allows `pod install` 900 seconds and `xcodebuild` 2400 seconds.
- Run one iOS harness run at a time. Two runs that compiled React Native at once made `simctl launch` (60 s) and `simctl terminate` (20 s) time out on a freshly booted Simulator. The harness records a timed-out command as a failure: `result.json` gets `"status": "failed"` and an `error` such as ``"`xcrun simctl launch ...` timed out after 60 s"``, and the command log ends with the partial output. Teardown commands in the `finally` block (`simctl terminate`, `simctl shutdown`) are listed under `command_timeouts` with `"fails_feature": false` and never change the result.
- The text probe copies `ios-text-probe.js` and `metro.text-probe.config.js` into the generated app only while it runs and deletes them afterwards. Its Metro config extends the app's `metro.config.js` and rewrites `/index.bundle` and `/index.map` requests with `server.rewriteRequestUrl`, so the Debug app loads the probe without a rebuild.
- To prove the probe still catches the bug, run `all --features ios --source <dir>` against a template without the patch, `resolutions` entry and `RCT_USE_PREBUILT_RNCORE` line (for example `git archive` of a commit before the fix). The run must fail with `letter_ink_share` near `0.0`.
