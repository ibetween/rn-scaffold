# Web app

The web app lets a developer compile and run the generated React Native application in a browser via Vite and `react-native-web`, rendering the React Navigation stack, welcome screen, and custom icon fonts.

## Sub-features

- `web-prod-build` builds an optimized static bundle into `dist/` via `yarn web:build`, including `FontAwesome` and `Icomoon` `.ttf` assets.
- `web-prod-render` serves `dist/` and renders the header `Your App`, welcome message `Welcome to your brand new app!`, FontAwesome `pied-piper-alt`, and Icomoon `bomb` icons with both fonts loaded and zero runtime page errors.
- `web-dev-server` starts the interactive Vite dev server via `yarn web:start` with no dependency cache and renders the same screen on the first page load, without Vite finding a dependency late and reloading the page.

## How to get to it (user POV)

- Run `yarn web:build` inside the generated project and serve `dist/` (or run `yarn web:preview`).
- Run `yarn web:start` inside the generated project and open `http://localhost:5173` (or pass `--port <port>`).

## Driving it with verify_rn_scaffold

Preconditions:

- `launch` succeeded in `$RUN_DIR` and `doctor` reports `"ready": true` with `playwright_browser.ok: true`.

- **Build and verify production web render.** Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py web --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"`. Exit code `0` compiles `dist/index.html`, serves it on an ephemeral `127.0.0.1` port, opens it in isolated headless Chrome, and verifies `"title": "Your App"`, `"has_header": true`, `"has_welcome_text": true`, `"has_fontawesome_glyph": true`, `"has_icomoon_glyph": true`, `"fonts_loaded": true`, and zero page or non-favicon HTTP errors.
- **Verify dev server too.** Add `--include-dev-server` to the same command. The harness deletes the generated app's `node_modules/.vite` so every run is a first `yarn web:start`, starts `yarn web:start --host 127.0.0.1 --port <ephemeral> --strictPort`, and waits up to 120 s for Vite to finish its startup dependency bundle (`node_modules/.vite/deps/_metadata.json`) before sending any request, the way a developer opens the page after the server is up. It then polls `http://127.0.0.1:<port>/` for HTTP `200`, verifies the live screen in headless Chrome, and terminates the dev server process group. Finally it reads `web-start.log` and fails the dev check when Vite optimized any dependency after startup (`dev_browser.late_optimized_dependencies` is not empty) or reloaded the page for one (`dev_browser.reloaded_for_optimized_dependencies` is `true`).
- **Prove the late-dependency check still fails.** Run `.agents/skills/verify-rn-scaffold/scripts/rehearse_vite_late_dependency.py --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR/rehearsal"` after changing `vite.config.js` or the dev check. It removes `react-native-web` from `optimizeDeps.include` in the launched app, expects the dev check to fail with `"late_optimized_dependencies": ["react-native-web"]`, restores the file, and expects a pass. Exit code `0` means both happened; it takes about 20 s.
- **Proof.** Inspect `$EVIDENCE_DIR/web-app/web-prod.png`, `web-prod.snapshot.txt`, `web-build.log`, `result.json` (plus `web-dev.png`, `web-dev.snapshot.txt`, and `web-start.log` when `--include-dev-server` is enabled).

## Gotchas

- `vite` defaults to port `5173`; always pass `--host 127.0.0.1 --port <ephemeral> --strictPort` during verification so parallel runs stay isolated.
- `vite.config.js` includes a lightweight `importGlobMetaPlugin` that rewrites `import <id> from '<glob>'` in `src/` to `import.meta.glob(..., {eager: true})` so module/screen/options/store discovery matches Metro's `babel-plugin-import-glob-meta`. The same plugin also runs in `optimizeDeps.rolldownOptions.plugins`, so Vite's startup dependency scan follows those glob imports into every screen and module folder.
- Vite's startup scan skips anything in `optimizeDeps.exclude` before it applies aliases, so the excluded `react-native` import never leads it to `react-native-web`. `optimizeDeps.include` lists `react-native-web` directly. When the scan misses a package, Vite finds it on the first page load, re-bundles, and reloads the page. Requests still loading the old bundle get `504 Outdated Optimize Dep`, which only shows when the machine is busy (for example while the `ios` feature runs `pod install` alongside it in `all`). The late-optimization check catches the missed package on every run, busy or not.
- A request that reaches Vite before its startup bundle finishes folds any package it finds into that first bundle, with no log line and no reload, which hides a missed package. That is why the harness waits for `node_modules/.vite/deps/_metadata.json` before its first request instead of polling the dev server as soon as it starts.
- No `favicon.ico` ships in the template, so static servers may log a `404` for `/favicon.ico`. The harness ignores only `/favicon.ico` and fails on any other 4xx/5xx or failed asset request.
- `NavigationContainer` updates `document.title` to the active route title (`Your App`) after mount, overriding the initial HTML `<title>` (`Sample App`).
