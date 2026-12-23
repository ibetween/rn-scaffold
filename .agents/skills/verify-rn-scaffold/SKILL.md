---
name: verify-rn-scaffold
description: "Verify the rn-scaffold Cookiecutter React Native template end-to-end across Web, iOS Simulator, and Android Emulator: generate an isolated project, install dependencies with Yarn, run Jest/ESLint/TypeScript/autolinking checks, render React Native Web in headless Chrome, serve live Metro bundles, build and launch on an iOS Simulator via CocoaPods/xcodebuild, and build and launch on a headless Android AVD via Gradle/ADB/UIAutomator. Use when verifying React Native upgrades, template edits, native config changes, or before merging a PR in rn-scaffold."
---

# Verify rn-scaffold

`rn-scaffold` is a Cookiecutter template that generates a React Native (`0.88.1`) project for Android, iOS, and React Native Web (Vite). Never verify directly inside `{{cookiecutter.project_slug}}/` — always generate a disposable app in `/tmp/rn-scaffold-verify-<run-id>/`, drive the generated project across Web, iOS Simulator, and Android Emulator, keep proof artifacts in `/tmp/rn-scaffold-evidence/<run-id>/`, and tear down the scratch workspace and any simulators/emulators or servers this run started.

Read [`features/README.md`](./features/README.md) before driving specific journeys.

## Launch

Prepare an isolated generated app from the current repository working tree (tracked and non-ignored files only, so local `android/.gradle/`, `ios/Pods/`, `ios/build/`, and `.DS_Store` never leak into Cookiecutter):

```bash
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
RUN_DIR="/tmp/rn-scaffold-verify-$RUN_ID"
EVIDENCE_DIR="/tmp/rn-scaffold-evidence/$RUN_ID"

.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py launch \
  --source . \
  --run-dir "$RUN_DIR" \
  --evidence-dir "$EVIDENCE_DIR" \
  --project-name "Sample App"
```

Ready means:
- `cookiecutter --no-input` exited `0` and produced `$RUN_DIR/sampleapp/`.
- Zero unrendered `{{cookiecutter.*` or `{%` tokens remain in generated text files.
- `yarn install` (using `.yarnrc.yml` `nodeLinker: node-modules`) exited `0` and populated `$RUN_DIR/sampleapp/node_modules/`.
- Default `npm install --package-lock-only --no-audit --no-fund` exited `0` with no peer-dependency conflicts.
- `$RUN_DIR/run-meta.json` records the git revision, dirty status, React Native version, and app path.

Isolation:
- Every Metro and web server binds to an ephemeral port on `127.0.0.1` (never default `8081` or `5173`).
- Live iOS Simulator launches pass `-RCT_jsLocation 127.0.0.1:<port>` so the Debug app connects to that run's ephemeral Metro instance.
- Live Android Emulator runs pick a free console port (`5560..5584`), boot headlessly (`-no-window -no-audio -no-boot-anim -no-snapshot-save`), wire `adb reverse tcp:<port> tcp:<port>`, and set `debug_http_host=localhost:<port>` in the app's `shared_prefs`.
- Every spawned server and emulator PID is tracked in `$RUN_DIR/pids.json`.

## Doctor

Run the read-only health check before driving features (and after any unexpected failure):

```bash
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py doctor \
  --run-dir "$RUN_DIR" \
  --evidence-dir "$EVIDENCE_DIR"
```

Doctor checks:
- Host core tools: `cookiecutter`, `node` (`^22.13.0 || ^24.3.0 || >=26.0.0`), `yarn`, Playwright Python + headless Chrome (`/Applications/Google Chrome.app`).
- Native iOS readiness: `xcodebuild -version`, `pod --version`, `ruby`, `plutil`, and available iPhone Simulators (`xcrun simctl list devices available --json`).
- Native Android readiness: JDK 17 (`java -version`), `ANDROID_HOME` (`platforms/android-37*`, `build-tools/37.0.0`, `ndk/27.1.12297006`), `adb`, `emulator`, configured AVDs (`emulator -list-avds`), and attached devices.
- Generated instance (when `--run-dir` is passed): `run-meta.json`, `package.json`, `node_modules/`, source git revision, zero unrendered markers, and any live PIDs owned by the run.

Exit `0` means core tools and the generated instance are healthy. Check `host.xcode.live_simulator_ready` and `host.android_sdk.live_emulator_ready` to confirm full native live runs are available on the host; missing native SDK/simulator prerequisites are reported honestly as `verified-unreachable`.

## Drive

Run the full cross-platform verification pipeline (runs `launch`, `doctor`, `toolchain`, then `web`, `metro`, `ios`, and `android` concurrently, then `cleanup`):

```bash
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py all \
  --source . \
  --include-dev-server
```

Run a fast JS/web/config-only subset during tight iteration (skips native Xcode/APK compilation and emulator boot):

```bash
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py all \
  --source . \
  --include-dev-server \
  --features toolchain,web,metro,native
```

Or drive individual mapped features against a launched `$RUN_DIR`:

```bash
# 1. Jest, ESLint, TypeScript 6, and React Native autolinking config
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py toolchain \
  --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"

# 2. React Native Web production build + dev server live render in headless Chrome
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py web \
  --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR" --include-dev-server

# 3. Android/iOS production JS bundles + live Metro dev server
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py metro \
  --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"

# 4. Native iOS: Podfile/plist/pbxproj checks, pod install, xcodebuild, live Simulator launch + screenshot, lone letter I text probe
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py ios \
  --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"

# 5. Native Android: Gradle 9.4.1, assembleDebug APK, headless AVD boot, live UIAutomator assertions + screenshot
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py android \
  --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"
```

Pass `--ios-udid <udid>`, `--android-avd <name>`, `--android-serial <serial>`, `--android-abi <abi|all>`, `--sequential`, or `--keep-run-dir` when targeting specific devices or debugging.

## Evidence

Proof artifacts are written outside `$RUN_DIR` under `$EVIDENCE_DIR` (default `/tmp/rn-scaffold-evidence/<run-id>/`):

- `doctor.json`, `summary.json` — host readiness, git revision, and per-feature exit codes.
- Each feature's `result.json` lists commands that ran past their timeout under `command_timeouts`. A timeout outside teardown and retried polls sets `"status": "failed"` and an `error` such as ``"`xcrun simctl launch ...` timed out after 60 s"``; the matching command log keeps the partial output.
- `template-generation/` — `cookiecutter.log`, `yarn-install.log`, `result.json`.
- `toolchain-checks/` — `jest.log`, `eslint.log`, `tsc.log`, `rn_config.log`, `result.json`.
- `web-app/` — `web-build.log`, `web-prod.png`, `web-prod.snapshot.txt`, plus `web-start.log`, `web-dev.png`, and `web-dev.snapshot.txt` when `--include-dev-server` is set, and `result.json`.
- `metro-bundling/` — `bundle-android.log`, `bundle-ios.log`, `metro-server.log`, `result.json`.
- `ios-app/` — `ios-podfile-syntax.log`, `ios-info-plist.log`, `ios-pbxproj.log`, `ios-pod-install.log`, `ios-xcodebuild.log`, `ios-sim-boot.log`, `ios-metro.log`, `ios-sim-launch.log`, `ios-sim-app.log`, `ios-simulator.png`, `ios-text-probe-metro.log`, `ios-text-probe-launch.log`, `ios-text-probe.png`, `result.json`.
- `android-app/` — `gradle-version.log`, `gradle-tasks.log`, `gradle-assemble-debug.log`, `android-emulator.log`, `android-metro.log`, `android-launch.log`, `android-ui.xml`, `android-emulator.png`, `android-reopen-launch.log`, `android-reopen-logcat.log`, `android-reopen-ui.xml`, `android-reopen-after-background-kill.png`, `result.json`.

Proof standards:
- Drive real user entry points across all three target platforms (`cookiecutter`, `yarn`, Chrome, iOS Simulator, Android Emulator) — never stub Webpack, Metro, Xcode, or Gradle.
- On web, the dev server must render on the first page load from an empty Vite cache, with no dependency optimized late and no forced reload (see [`features/web-app.md`](./features/web-app.md)).
- Confirm observable end states: visible header (`Your App`), welcome text (`Welcome to your brand new app!`), FontAwesome (`\uf1a8`) and Icomoon (`\ue905`) icons, live process health, zero RedBox/fatal errors, screenshots, and on iOS a visible lone letter "I" after an empty `Text` in the same style (see [`features/ios-app.md`](./features/ios-app.md)).
- When host SDKs or virtual devices are absent, report `verified-unreachable` with the attempted command and missing prerequisite; never claim full native build or runtime coverage from syntax checks alone.

## Cleanup

Always clean up `$RUN_DIR` after both passing and failed runs:

```bash
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py cleanup \
  --run-dir "$RUN_DIR" \
  --evidence-dir "$EVIDENCE_DIR"
```

Each platform command terminates only the servers, apps, simulators, and emulators it started. Cleanup sends `SIGTERM` (then `SIGKILL` after 5 s) only to process groups recorded in `$RUN_DIR/pids.json` — never kills by process name — removes `$RUN_DIR`, preserves `$EVIDENCE_DIR`, and fails if `$EVIDENCE_DIR` is missing after teardown.

## Helpers

- [`scripts/ios-text-probe/`](./scripts/ios-text-probe/) — the probe screen and Metro config that the `ios` feature copies into the generated app to check the lone letter "I".
- [`scripts/verify_rn_scaffold.py`](./scripts/verify_rn_scaffold.py) — executable Python 3 harness (`chmod +x`) implementing `launch`, `doctor`, `toolchain`, `web`, `metro`, `ios`, `android`, `native`, `cleanup`, and `all`.
  - Uses standard library Python 3 for all CLI, Metro, iOS Simulator, and Android Emulator checks, and automatically locates a Python interpreter with `playwright` installed (override with `PLAYWRIGHT_PYTHON=/path/to/python3`) for live Chrome checks.
  - Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py --help` or `<subcommand> --help` for full flags.
- [`scripts/test_verify_rn_scaffold.py`](./scripts/test_verify_rn_scaffold.py) — unit tests that force one-second command timeouts and check the partial command log, the failed feature `result.json`, and that `all` still writes `summary.json` and cleans up. Run them in about 10 seconds with `python3 -m unittest discover -s .agents/skills/verify-rn-scaffold/scripts` after changing `run_cmd`, result writing, or teardown.
- [`scripts/rehearse_command_timeout.py`](./scripts/rehearse_command_timeout.py) — runs any harness subcommand with a short timeout forced on chosen command prefixes, to rehearse a slow Simulator or Gradle step in a real run:

  ```bash
  .agents/skills/verify-rn-scaffold/scripts/rehearse_command_timeout.py \
    --command "xcrun simctl launch" --command "xcrun simctl terminate" --timeout-seconds 0.01 -- \
    all --source . --features ios
  ```

  Expect exit code `1`, `ios-app/result.json` with `"status": "failed"` and an `error` naming `xcrun simctl launch`, the teardown `simctl terminate` listed with `"fails_feature": false`, and `summary.json` with `"ios": 1`.
- [`features/README.md`](./features/README.md) — maintained user-facing feature map covering all six verification journeys.
- [`scripts/rehearse_vite_late_dependency.py`](./scripts/rehearse_vite_late_dependency.py) — proves in a launched app that the web dev check fails when Vite's startup scan misses `react-native-web`, then passes once `vite.config.js` is restored (see [`features/web-app.md`](./features/web-app.md)).
- [`scripts/test_web_dev_server.py`](./scripts/test_web_dev_server.py) — unit tests for the `web` feature's wait for Vite's startup dependency bundle and its check of the Vite dev server log for dependencies optimized after startup. The same `unittest discover` command runs them; run it after changing either.
- [`scripts/test_android_reopen.py`](./scripts/test_android_reopen.py) — unit tests for the `android` feature's background-kill reopen check (`read_main_activity_record`, `read_android_fatal_lines`, and `verify_android_reopen_after_background_kill`). Run with the same `unittest discover` command.
