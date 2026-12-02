# rn-scaffold verification map

This directory is the maintained source for verifying the user-facing behavior of `rn-scaffold`. Read this index before driving the scaffold, then follow the matching feature file as the recipe.

## Baseline preconditions

- Set a unique `RUN_ID`, a disposable workspace `RUN_DIR=/tmp/rn-scaffold-verify-$RUN_ID`, and a separate proof directory `EVIDENCE_DIR=/tmp/rn-scaffold-evidence/$RUN_ID`.
- Run `verify_rn_scaffold.py launch --source . --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"` from the repo or worktree under test so Cookiecutter receives only tracked and non-ignored template files.
- Run `verify_rn_scaffold.py doctor --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"` and require `"ready": true` before driving features.
- Never drive an app directory or dev server that was not created by the current `RUN_ID`.
- Keep all dev servers (web static/dev and Metro) on ephemeral `127.0.0.1` ports so parallel runs remain isolated.

## Driving conventions

- Start every feature recipe from a freshly launched and doctor-verified `$RUN_DIR`.
- Invoke `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py` with literal subcommands and flags.
- Assert user-visible text, accessible snapshots, loaded web fonts, HTTP status codes, and generated file outputs rather than internal implementation details.
- Always run `verify_rn_scaffold.py cleanup --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"` after every run, including failed attempts, and confirm `$EVIDENCE_DIR` survives teardown.

## Proof and skip reporting

- Capture both the command/action and the resulting observable state.
- CLI proof includes the executed command, stdout/stderr logs, exit code, and generated file checks.
- Web UI proof includes a full-page PNG screenshot, an ARIA/text snapshot, loaded `@font-face` checks (`FontAwesome`, `Icomoon`), and zero uncaught page or non-favicon HTTP errors.
- Record the source git revision from `$RUN_DIR/run-meta.json` (and `doctor.json`) alongside the evidence directory.
- Report an unreachable native build (`verified-unreachable`) with the attempted command and exact unmet host prerequisite (such as missing Android SDK 37 or Xcode). Never report a skipped native build as verified via JS bundling or syntax checks.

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
- [Native builds](./native-builds.md) covers Android Gradle 9.4.1 configuration and debug APK builds, plus iOS Podfile, Xcode project, Info.plist, and AppDelegate verification.
