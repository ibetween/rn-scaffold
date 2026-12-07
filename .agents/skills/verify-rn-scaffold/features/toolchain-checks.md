# Toolchain checks

Toolchain checks confirm that a newly generated project passes its bundled unit test suite, linter, TypeScript compiler check, and React Native native autolinking configuration out of the box.

## Sub-features

- `toolchain-jest` runs the starter Jest suites: `src/__tests__/App-test.tsx` confirms `Welcome to your brand new app!` renders cleanly with timers torn down, `src/__tests__/store-test.js` confirms a Redux Toolkit 2 `createSlice` result passes the store's slice check, and `scripts/jestGlobTransformer.test.js` confirms Jest's cache key changes when a folder matched by a glob import is added or renamed.
- `toolchain-eslint` lints the generated workspace with `@react-native/eslint-config`.
- `toolchain-tsc` type-checks `App.tsx`, tests, and path aliases (`@modules`, `@screens`, `@options`, `@store`) under TypeScript 6.
- `toolchain-autolink` resolves Android and iOS project metadata and autolinks all seven bundled native libraries via `yarn react-native config`.

## How to get to it (user POV)

- Run `yarn test` inside the generated project.
- Run `yarn lint` inside the generated project.
- Run `yarn tsc --noEmit` inside the generated project.
- Run `yarn react-native config` inside the generated project.

## Driving it with verify_rn_scaffold

Preconditions:

- `launch` succeeded in `$RUN_DIR`.
- `verify_rn_scaffold.py doctor --run-dir "$RUN_DIR"` returned `"ready": true`.

- **Run all four checks.** Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py toolchain --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"`. Exit code `0` confirms `jest`, `eslint`, `tsc`, and `rn_config` all passed.
- **Verify autolinking payload.** Check `$EVIDENCE_DIR/toolchain-checks/result.json` for `"android_package": "com.sampleapp"`, `"ios_source_dir_present": true`, `"missing_expected_dependencies": []`, and all seven native packages (`@react-native-vector-icons/fontawesome`, `@react-native-vector-icons/icomoon`, `react-native-gesture-handler`, `react-native-reanimated`, `react-native-safe-area-context`, `react-native-screens`, `react-native-worklets`).
- **Proof.** Retain `$EVIDENCE_DIR/toolchain-checks/jest.log`, `eslint.log`, `tsc.log`, `rn_config.log`, and `result.json`.

## Gotchas

- Always pass `--watchAll=false` to Jest in non-interactive runs (handled by the harness) so Jest does not wait on watch input.
- Jest emits non-fatal deprecation warnings from `react-native-gesture-handler` (`DrawerLayoutAndroid`) and `react-native-vector-icons` (legacy JSX transform); verify exit code `0` and `Test Suites: 3 passed` rather than asserting empty stderr.
- Run `toolchain` before or isolated from generated `build/` artifacts if modifying `.eslintrc.js`; `.eslintrc.js` ignores `build/` and `coverage/`.
