# Native builds

Native build verification checks that the generated Android Gradle project and iOS Xcode/CocoaPods files are syntactically valid, wire up autolinking and module names correctly, and build natively whenever the required Android SDK 37 or Xcode toolchains are present on the host.

## Sub-features

- `native-android-gradle` boots Gradle `9.4.1` via `./gradlew --version` and configures `:app` plus all autolinked native Android projects via `./gradlew :app:tasks`.
- `native-android-apk` compiles the debug APK (`./gradlew :app:assembleDebug`) when Android SDK Platform `37` and Build-Tools `37.0.0` are installed.
- `native-ios-config` validates `ios/Podfile` Ruby syntax, `Info.plist` and `project.pbxproj` plist syntax, and the `AppDelegate.swift` React Native module name.
- `native-ios-xcode` reports whether full Xcode (`xcodebuild`) is available for CocoaPods and simulator builds, or marks native iOS compilation `verified-unreachable`.

## How to get to it (user POV)

- Android: run `yarn android` or `(cd android && ./gradlew :app:assembleDebug)` inside the generated project.
- iOS: run `bundle install && bundle exec pod install && yarn ios` inside the generated project on macOS with Xcode installed.

## Driving it with verify_rn_scaffold

Preconditions:

- `launch` succeeded in `$RUN_DIR` and `doctor` reports `"ready": true`.
- JDK 17 is on `PATH` for Gradle checks; `ruby` and `plutil` are on `PATH` for iOS file checks.

- **Run native verification.** Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py native --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"`. Exit code `0` confirms Gradle wrapper startup, `:app:tasks` configuration, `Podfile` syntax, `Info.plist` and `project.pbxproj` lint, and `AppDelegate.swift` module registration (`withModuleName: "sampleapp"`).
- **Inspect full native compile status.** Read `$EVIDENCE_DIR/native-builds/result.json`:
  - `android.assemble_debug.status` is `"passed"` when Android SDK 37 + Build-Tools 37.0.0 are installed and `app-debug.apk` is produced, or `"verified-unreachable"` with the missing SDK components listed.
  - `ios.xcode_build.status` is `"verified-unreachable"` when only Command Line Tools are active without full `Xcode.app`.
- **Proof.** Retain `$EVIDENCE_DIR/native-builds/result.json`, `gradle-version.log`, `gradle-tasks.log`, `ios-podfile-syntax.log`, `ios-info-plist.log`, `ios-pbxproj.log`, and `gradle-assemble-debug.log` (when SDK 37 is present).

## Gotchas

- Always pass `--no-daemon` to `./gradlew` during verification so no Gradle daemon outlives the disposable `$RUN_DIR` and holds file locks during cleanup.
- Pass `-Pandroid.builder.sdkDownload=false` on `:app:assembleDebug` so verification reports missing SDK 37 cleanly instead of downloading multi-gigabyte SDK packages implicitly.
- AGP 9 emits deprecation warnings about `android.builtInKotlin=false`, `android.newDsl=false`, and legacy variant APIs used by third-party React Native libraries; those warnings are expected while React Native ecosystem libraries complete AGP 9 migration.
- Passing `native` when Android SDK 37 or Xcode is absent proves Gradle configuration and iOS project file integrity, NOT full native compilation. Report both `verified-unreachable` items honestly in PR validation notes.
