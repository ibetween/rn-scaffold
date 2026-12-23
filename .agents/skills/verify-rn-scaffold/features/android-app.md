# Android app

The Android app journey proves that a generated project configures Gradle 9.4.1 with Android SDK 37.0, compiles a debug APK with all autolinked native libraries, boots a headless Android Virtual Device (AVD), connects to Metro, and renders the starter screen and icon fonts with verified UIAutomator nodes.

## Sub-features

- `android-gradle-config` starts Gradle `9.4.1` via `./gradlew --version` and configures `:app` plus all autolinked Android libraries via `./gradlew :app:tasks`.
- `android-apk-build` compiles `android/app/build/outputs/apk/debug/app-debug.apk` with `compileSdkVersion = 37` and `buildToolsVersion = "37.0.0"`.
- `android-emulator-launch` boots an AVD headlessly on a free console port, wires `adb reverse` and `debug_http_host` to an ephemeral Metro port, installs and starts `com.<slug>/.MainActivity`, asserts visible UI text and icon glyphs via `uiautomator dump`, captures a screenshot, and then backgrounds the app until `mHaveState=true` and `state=STOPPED`, kills the process with `adb shell am kill com.<slug>`, relaunches via the launcher intent without `FLAG_ACTIVITY_CLEAR_TASK`, and asserts the app reopens cleanly on the first tap with zero `AndroidRuntime` or `ReactNativeJS` errors in `logcat`.

## How to get to it (user POV)

- Inside the generated project, start Metro with `yarn start` and run `yarn android` with an Android Emulator or connected device.
- Or compile the APK directly with `cd android && ./gradlew :app:assembleDebug`.

## Driving it with verify_rn_scaffold

Preconditions:

- `launch` succeeded in `$RUN_DIR` and `doctor` reports `"ready": true`.
- JDK 17 is active and `$ANDROID_HOME` contains `platforms/android-37.0` (or `android-37`), `build-tools/37.0.0`, `ndk/27.1.12297006`, `adb`, `emulator`, and at least one configured AVD (for example `rn_scaffold_api33`) or attached ADB device (`doctor.host.android_sdk.live_emulator_ready == true`).

- **Build APK and run on Android Emulator.** Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py android --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"`. Pass `--android-avd <name>`, `--android-serial <serial>`, or `--android-abi all` to override defaults (default ABI matches the host architecture for fast single-ABI native builds).
- **Confirm observable state.** Exit code `0` confirms `assemble_debug.status == "passed"`, `live_emulator.status == "passed"`, `app_pid` is non-empty, `has_header == true` (`Your App`), `has_welcome_text == true` (`Welcome to your brand new app!`), `has_fontawesome_glyph == true` (`\uf1a8`), `has_icomoon_glyph == true` (`\ue905`), `has_redbox == false`, and `reopen_after_background_kill.status == "passed"` (new PID after `am kill`, welcome text rendered on first launch, empty `fatal_errors`).
- **Inspect screenshot and hierarchy.** Open `$EVIDENCE_DIR/android-app/android-emulator.png`, `$EVIDENCE_DIR/android-app/android-ui.xml`, `$EVIDENCE_DIR/android-app/android-reopen-after-background-kill.png`, and `$EVIDENCE_DIR/android-app/android-reopen-ui.xml`.
- **Proof.** Retain `$EVIDENCE_DIR/android-app/result.json`, `gradle-version.log`, `gradle-tasks.log`, `gradle-assemble-debug.log`, `android-emulator.log`, `android-metro.log`, `android-launch.log`, `android-ui.xml`, `android-emulator.png`, `android-reopen-launch.log`, `android-reopen-logcat.log`, `android-reopen-ui.xml`, and `android-reopen-after-background-kill.png`.

## Gotchas

- The Android SDK package name for API 37 is `platforms;android-37.0` (installed under `$ANDROID_HOME/platforms/android-37.0`) alongside `build-tools;37.0.0`.
- On an Android Emulator, React Native defaults to `10.0.2.2:8081` (bypassing `adb reverse tcp:8081`). The harness writes `debug_http_host=localhost:<ephemeral-port>` to `shared_prefs/com.<slug>_preferences.xml` via `run-as` and reverses `tcp:<ephemeral-port>` so parallel runs never collide on port `8081`.
- Always pass `--no-daemon` to `./gradlew` and `-Pandroid.builder.sdkDownload=false` so no Gradle daemon outlives `$RUN_DIR` and missing SDK packages fail explicitly instead of silently downloading.
- If no AVD exists yet, install modern command-line tools under `$ANDROID_HOME/cmdline-tools/latest` and create one from an installed ARM64/x86_64 system image (for example `echo no | "$ANDROID_HOME/cmdline-tools/latest/bin/avdmanager" create avd --force -n rn_scaffold_api33 -k "system-images;android-33;google_apis;arm64-v8a" --device "pixel_6"`).
- A Gradle step that runs past its timeout (`./gradlew --version` 180 s, `:app:tasks` 300 s, `:app:assembleDebug` 600 s) fails the feature with an `error` naming the command and its timeout, and `all` still runs `cleanup` and writes `summary.json`. Timeouts in retried polls (`getprop sys.boot_completed`, `uiautomator dump`, `pull`) and in teardown (`am force-stop`, `emu kill`) are listed under `command_timeouts` with `"fails_feature": false`; the UI and process checks decide the result.
- AGP 9 emits deprecation warnings about `android.builtInKotlin=false`, `android.newDsl=false`, and legacy variant APIs used by third-party libraries; those warnings are expected and non-fatal.
