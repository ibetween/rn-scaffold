# Web app

The web app lets a developer compile and run the generated React Native application in a browser via `react-native-web` and `react-app-rewired`, rendering the React Navigation stack, welcome screen, and custom icon fonts.

## Sub-features

- `web-prod-build` builds an optimized static bundle into `build/` via `yarn web:build`, including `FontAwesome` and `Icomoon` `.ttf` assets.
- `web-prod-render` serves `build/` and renders the header `Your App`, welcome message `Welcome to your brand new app!`, FontAwesome `pied-piper-alt`, and Icomoon `bomb` icons with both fonts loaded and zero runtime page errors.
- `web-dev-server` starts the interactive dev server via `yarn web:start` and renders the same screen live in the browser.

## How to get to it (user POV)

- Run `yarn web:build` inside the generated project and serve `build/`.
- Run `yarn web:start` inside the generated project and open `http://localhost:3000` (or `http://localhost:$PORT` when `PORT` is set).

## Driving it with verify_rn_scaffold

Preconditions:

- `launch` succeeded in `$RUN_DIR` and `doctor` reports `"ready": true` with `playwright_browser.ok: true`.

- **Build and verify production web render.** Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py web --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"`. Exit code `0` compiles `build/index.html`, serves it on an ephemeral `127.0.0.1` port, opens it in isolated headless Chrome, and verifies `"title": "Your App"`, `"has_header": true`, `"has_welcome_text": true`, `"has_fontawesome_glyph": true`, `"has_icomoon_glyph": true`, `"fonts_loaded": true`, and zero page or non-favicon HTTP errors.
- **Verify dev server too.** Add `--include-dev-server` to the same command. The harness starts `BROWSER=none PORT=<ephemeral> yarn web:start`, polls `http://127.0.0.1:<port>/` for HTTP `200`, verifies the live screen in headless Chrome, and terminates the dev server process group before returning.
- **Proof.** Inspect `$EVIDENCE_DIR/web-app/web-prod.png`, `web-prod.snapshot.txt`, `web-build.log`, `result.json` (plus `web-dev.png`, `web-dev.snapshot.txt`, and `web-start.log` when `--include-dev-server` is enabled).

## Gotchas

- `react-app-rewired start` defaults to port `3000` unless `PORT` is set, and attempts to open a desktop browser unless `BROWSER=none` is set.
- `react-native-gesture-handler` (`>=2.33.1`) probes `react-native-reanimated/src/createAnimatedComponent/AnimatedComponent`; `config-overrides.js` must rewrite `react-native-reanimated/src/` imports to `react-native-reanimated/lib/module/` or Webpack fails trying to parse TypeScript inside `node_modules`.
- `public/` does not ship a `favicon.ico`, so static servers may log a `404` for `/favicon.ico`. The harness ignores only `/favicon.ico` and fails on any other 4xx/5xx or failed asset request.
- `NavigationContainer` updates `document.title` to the active route title (`Your App`) after mount, overriding the initial HTML `<title>` (`Sample App`).
