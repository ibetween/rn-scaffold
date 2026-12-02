---
name: verify-rn-scaffold
description: "Verify the rn-scaffold Cookiecutter React Native template (iOS, Android, and Web) end-to-end by generating an isolated project, installing dependencies with Yarn, running Jest/ESLint/TypeScript/autolinking checks, rendering the React Native Web app in headless Chrome, serving live Metro bundles, and validating native Gradle/iOS project files. Use when verifying React Native upgrades, template edits, Webpack/Metro/Babel changes, or before merging a PR in rn-scaffold."
---

# Verify rn-scaffold

`rn-scaffold` is a Cookiecutter template that generates a React Native (`0.87.1`) project with Android, iOS, and React Native Web support. Never verify directly inside `{{cookiecutter.project_slug}}/` — always generate a disposable app in `/tmp/rn-scaffold-verify-<run-id>/`, drive the generated project the way a user does, keep proof artifacts in `/tmp/rn-scaffold-evidence/<run-id>/`, and tear down the scratch workspace afterwards.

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
- `$RUN_DIR/run-meta.json` records the git revision, dirty status, React Native version, and app path.

Short-lived servers started during verification (static web server, `yarn web:start`, and Metro `yarn start`) bind to ephemeral ports on `127.0.0.1` so multiple verification runs can execute side by side without port or directory collisions. Each spawned server PID is recorded in `$RUN_DIR/pids.json` and stopped before that command returns.

## Doctor

Run the read-only health check before driving features (and after any unexpected failure):

```bash
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py doctor \
  --run-dir "$RUN_DIR" \
  --evidence-dir "$EVIDENCE_DIR"
```

Doctor checks:
- Host tools: `cookiecutter`, `node` (`^22.13.0 || ^24.3.0 || >=26.0.0`), `yarn`, `java`, `ruby`, `plutil`, Playwright Python + headless Chrome (`/Applications/Google Chrome.app`), Android SDK (`platforms/android-37`, `build-tools/37.0.0`, `ndk/27.1.12297006`), and full Xcode (`xcodebuild -version`).
- Generated instance (when `--run-dir` is passed): `run-meta.json`, generated `package.json`, `node_modules/`, source git revision, zero unrendered Cookiecutter markers, and any live PIDs owned by the run.

Exit `0` means core prerequisites (`cookiecutter`, `node`, `yarn`, Playwright Chrome) and the generated instance are healthy. Missing Android SDK 37 or Xcode is reported explicitly in the JSON output so native compile steps report `verified-unreachable` instead of failing silently or claiming coverage.

## Drive

Run the full verification pipeline in one continuous pass (runs `launch`, `doctor`, `toolchain`, then `web`, `metro`, and `native` concurrently, then `cleanup`):

```bash
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py all \
  --source . \
  --include-dev-server
```

Or drive individual mapped features against a launched `$RUN_DIR`:

```bash
# 1. Jest, ESLint, TypeScript 6, and React Native autolinking config
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py toolchain \
  --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"

# 2. React Native Web production build + live headless Chrome render (add --include-dev-server for yarn web:start)
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py web \
  --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR" --include-dev-server

# 3. Android/iOS production JS bundles + live Metro dev server (/status + dev bundles)
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py metro \
  --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"

# 4. Android Gradle 9.4.1 configuration/APK and iOS Podfile/pbxproj/Info.plist/AppDelegate checks
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py native \
  --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"
```

Select a subset in `all` with `--features toolchain,web`, disable concurrency with `--sequential`, or retain `$RUN_DIR` for debugging with `--keep-run-dir`.

## Evidence

Proof artifacts are written outside `$RUN_DIR` under `$EVIDENCE_DIR` (default `/tmp/rn-scaffold-evidence/<run-id>/`):

- `doctor.json` — host tool versions, SDK availability, and generated instance revision.
- `summary.json` — consolidated exit codes and timestamps (written by `all`).
- `template-generation/` — `cookiecutter.log`, `yarn-install.log`, `result.json`.
- `toolchain-checks/` — `jest.log`, `eslint.log`, `tsc.log`, `rn_config.log`, `result.json`.
- `web-app/` — `web-build.log`, `web-prod.png`, `web-prod.snapshot.txt`, plus `web-start.log`, `web-dev.png`, and `web-dev.snapshot.txt` when `--include-dev-server` is set, and `result.json`.
- `metro-bundling/` — `bundle-android.log`, `bundle-ios.log`, `metro-server.log`, `result.json`.
- `native-builds/` — `gradle-version.log`, `gradle-tasks.log`, optional `gradle-assemble-debug.log`, `ios-podfile-syntax.log`, `ios-info-plist.log`, `ios-pbxproj.log`, `result.json`.

Proof standards:
- Drive real user entry points (`cookiecutter`, `yarn` scripts, live HTTP/Metro servers, real Chrome rendering) — never stub Webpack, Metro, or React Navigation.
- Verify observable state and side effects: rendered DOM text, loaded `FontAwesome` and `Icomoon` `@font-face` fonts, screenshot + ARIA/text snapshot, zero uncaught page errors, non-empty bundle files, and exit codes.
- Playwright launches Chrome with an isolated temporary user data directory (`channel="chrome"`, `headless=True`) and never touches any shared personal Chrome profile.
- When native Android APK compilation or iOS Xcode builds cannot run on the host, record `verified-unreachable` with the attempted command and missing prerequisite; never claim full native build coverage from syntax/config checks alone.

## Cleanup

Always clean up `$RUN_DIR` after both passing and failed runs:

```bash
.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py cleanup \
  --run-dir "$RUN_DIR" \
  --evidence-dir "$EVIDENCE_DIR"
```

Cleanup sends `SIGTERM` (then `SIGKILL` after 5 s) only to process groups recorded in `$RUN_DIR/pids.json` — never kills by process name — deletes `$RUN_DIR`, leaves `$EVIDENCE_DIR` intact, and fails if `$EVIDENCE_DIR` does not exist after teardown.

## Helpers

- [`scripts/verify_rn_scaffold.py`](./scripts/verify_rn_scaffold.py) — executable Python 3 harness (`chmod +x`) implementing `launch`, `doctor`, `toolchain`, `web`, `metro`, `native`, `cleanup`, and `all`.
  - Runs with standard library Python 3 for all CLI/server checks and automatically discovers a Python binary with `playwright` installed (override with `PLAYWRIGHT_PYTHON=/path/to/python3`) for live Chrome checks.
  - Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py --help` or `<subcommand> --help` for full flags.
- [`features/README.md`](./features/README.md) — maintained user-facing feature map covering all five verification journeys.
