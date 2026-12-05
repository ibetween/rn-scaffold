# Template generation

Template generation lets a developer scaffold a new React Native project with Cookiecutter, derive clean slug identifiers across all platforms, and install dependencies with Yarn into a standard `node_modules` tree.

## Sub-features

- `template-render` generates a new project folder from `cookiecutter.json` prompts without leftover Jinja markers.
- `template-hygiene` excludes repo-level tooling and ignored build caches (`.agents/`, `.DS_Store`, `android/.gradle/`, `ios/Pods/`, `ios/build/`) from the generated app.
- `template-install` installs dependencies with `yarn install` (`.yarnrc.yml` `nodeLinker: node-modules`) and confirms default `npm install` resolves the peer dependency graph cleanly.

## How to get to it (user POV)

- Run `cookiecutter gh:IBetween/rn-scaffold` (or `cookiecutter <local-repo-path>`) and answer the `project_name`, `owner_email`, `ssh_key_fingerprint`, and `project_description` prompts.
- Enter the generated `<project_slug>/` directory and run `yarn install` or `npm install`.

## Driving it with verify_rn_scaffold

Preconditions:

- `cookiecutter`, `node` (`^22.13.0 || ^24.3.0 || >=26.0.0`), `yarn`, and `npm` are installed on `PATH`.
- `RUN_DIR` does not exist yet and `EVIDENCE_DIR` points outside `RUN_DIR`.

- **Generate and install.** Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py launch --source . --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR" --project-name "Sample App"`. Exit code `0` produces `$RUN_DIR/sampleapp/`, reports `"project_slug": "sampleapp"`, `"react_native_version": "0.88.1"`, `"unrendered_markers": []`, `"leaked_paths": []`, `"yarn_install_exit_code": 0`, and `"npm_peer_check_exit_code": 0`.
- **Confirm readiness.** Run `.agents/skills/verify-rn-scaffold/scripts/verify_rn_scaffold.py doctor --run-dir "$RUN_DIR" --evidence-dir "$EVIDENCE_DIR"`. Exit code `0` reports `"ready": true`, `"node_modules_exists": true`, and the target git revision.
- **Proof.** Inspect `$EVIDENCE_DIR/template-generation/result.json`, `cookiecutter.log`, `yarn-install.log`, `npm-install-check.log`, and `$EVIDENCE_DIR/doctor.json`.

## Gotchas

- Running `cookiecutter .` directly against a primary checkout with untracked/ignored `android/.gradle/`, `ios/Pods/`, `ios/build/`, or `.DS_Store` files copies those directories into the generated app. Always stage via `verify_rn_scaffold.py launch` (or a clean worktree).
- `android/gradle/wrapper/gradle-wrapper.jar` is binary and can match naive `grep` scans; template marker checks must skip binary files.
