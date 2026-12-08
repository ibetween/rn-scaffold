# rn-scaffold verification map

This directory is the maintained source for verifying the user-facing behavior of `rn-scaffold`. Read this index before driving the scaffold, then follow the matching feature file as the recipe.

## Baseline preconditions

- Set a unique `RUN_ID`, a disposable workspace `RUN_DIR=/tmp/rn-scaffold-verify-$RUN_ID`, and a separate proof directory `EVIDENCE_DIR=/tmp/rn-scaffold-evidence/$RUN_ID`.
- Run `verify_rn_scaffold.py launch --source . --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"` from the repo or worktree under test so Cookiecutter receives only tracked and non-ignored template files.
- Run `verify_rn_scaffold.py doctor --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"` and require `"ready": true` before driving features.
- Never drive an app directory, Metro server, web server, simulator, or emulator that was not launched or explicitly targeted by the current run.
- Keep all Metro/web servers on ephemeral `127.0.0.1` ports and Android emulators on free console ports (`5560..5584`) so parallel runs remain isolated.

## Driving conventions

- Start every feature recipe from a freshly launched and doctor-verified `$RUN_DIR`.
- Invoke `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py` with literal subcommands and flags.
- Assert user-visible text, accessibility/UIAutomator hierarchies, loaded icon fonts, live app processes, and screenshots rather than internal implementation details.
- Always run `verify_rn_scaffold.py cleanup --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"` after every run, including failed attempts, and confirm `$EVIDENCE_DIR` survives teardown.

## Proof and skip reporting

- Capture both the command/action and the resulting observable state.
- CLI proof includes the executed command, stdout/stderr logs, exit code, and generated file checks.
- Web UI proof includes full-page PNG screenshots, ARIA/text snapshots, loaded `@font-face` checks (`FontAwesome`, `Icomoon`), and zero uncaught page or non-favicon HTTP errors.
- Native iOS proof includes `pod install` and `xcodebuild` logs, Metro bundle fetch confirmation, live app PID check, simulator log check for absence of `RCTFatal`/`No script URL`, `ios-simulator.png`, and the text probe's `ios-text-probe.png` with its measured `letter_ink_share`.
- Native Android proof includes Gradle `:app:assembleDebug` logs, APK output check, live `uiautomator` XML hierarchy asserting `Your App`, `Welcome to your brand new app!`, `\uf1a8`, and `\ue905`, live `pidof`, and `android-emulator.png`.
- A command that runs past its timeout fails its feature. The feature's `result.json` gets `"status": "failed"`, an `error` naming the first timed-out command and its timeout, and a `command_timeouts` list; the command log starts with a `timed_out:` line and keeps the partial output. Timeouts in teardown and retried polls are listed with `"fails_feature": false` and leave the result to the feature's own checks. `all` carries on to the other features, `summary.json`, and `cleanup`.
- Record the source git revision from `$RUN_DIR/run-meta.json` (and `doctor.json`) alongside the evidence directory.
- Report an unreachable native build or simulator/emulator run (`verified-unreachable`) with the attempted command and exact unmet host prerequisite. Never report a skipped native run as verified via JS bundling or syntax checks.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing the user-visible behavior. It then uses exactly four H2 sections in this order:

1. `Sub-features` lists short IDs with one line for each behavior.
2. `How to get to it (user POV)` lists every user entry point.
3. `Driving it with verify_rn_scaffold` starts with `Preconditions:` and uses labeled bullets pairing each user action with an exact command and observable result.
4. `Gotchas` lists traps that can waste or invalidate a verification run.

## Features

- [Template generation](./template-generation.md) covers Cookiecutter scaffolding, slug derivation, template hygiene, and Yarn dependency installation.
- [Toolchain checks](./toolchain-checks.md) covers Jest tests, ESLint, TypeScript 6 type-checking, and React Native native autolinking discovery.
- [Web app](./web-app.md) covers React Native Web production builds, the dev server, live browser rendering, navigation header, welcome screen, and icon fonts.
- [Metro bundling](./metro-bundling.md) covers Android and iOS production JavaScript bundles and the live Metro dev server.
- [iOS app](./ios-app.md) covers CocoaPods installation, Xcode Simulator builds of patched React Native source, live iOS Simulator launch on an ephemeral Metro port, visual/log verification, and the lone letter "I" text probe.
- [Android app](./android-app.md) covers Gradle 9.4.1 and Android SDK 37.0 APK builds, headless AVD emulator boot, live Metro wiring, UIAutomator hierarchy assertions, and screenshots.
