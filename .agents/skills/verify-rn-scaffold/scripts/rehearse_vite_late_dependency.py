#!/usr/bin/env python3
"""Show that the web dev check fails when Vite's startup scan misses react-native-web, then passes again."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import verify_rn_scaffold as harness

REACT_NATIVE_WEB_INCLUDE_LINE = re.compile(r"^[ \t]*include: \[reactNativeWebPackage\],\n", re.MULTILINE)


def run_web_dev_check(run_dir: Path, evidence_dir: Path) -> dict[str, Any]:
    subprocess.run(
        [
            sys.executable,
            str(Path(harness.__file__).resolve()),
            "web",
            "--run-dir",
            str(run_dir),
            "--evidence-dir",
            str(evidence_dir),
            "--include-dev-server",
        ],
        stdout=subprocess.DEVNULL,
        check=False,
    )
    result = json.loads((evidence_dir / "web-app" / "result.json").read_text(encoding="utf-8"))
    dev_browser = result.get("dev_browser", {})
    return {
        "evidence_dir": str(evidence_dir / "web-app"),
        "status": result.get("status"),
        "late_optimized_dependencies": dev_browser.get("late_optimized_dependencies"),
        "reloaded_for_optimized_dependencies": dev_browser.get("reloaded_for_optimized_dependencies"),
        "non_favicon_http_errors": dev_browser.get("non_favicon_http_errors"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Remove react-native-web from optimizeDeps.include in a launched app's vite.config.js, run the web "
            "dev check and expect it to fail on the late dependency, then restore the file and expect a pass."
        )
    )
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--evidence-dir", required=True)
    args = parser.parse_args()
    run_dir = Path(args.run_dir).resolve()
    evidence_dir = Path(args.evidence_dir).resolve()
    vite_config_path = Path(harness.load_run_meta(run_dir)["app_dir"]) / "vite.config.js"
    vite_config = vite_config_path.read_text(encoding="utf-8")
    vite_config_without_include, removed = REACT_NATIVE_WEB_INCLUDE_LINE.subn("", vite_config)
    if removed != 1:
        parser.error(f"{vite_config_path} has no single `include: [reactNativeWebPackage],` line to remove")

    vite_config_path.write_text(vite_config_without_include, encoding="utf-8")
    try:
        without_include = run_web_dev_check(run_dir, evidence_dir / "without-react-native-web-include")
    finally:
        vite_config_path.write_text(vite_config, encoding="utf-8")
    with_include = run_web_dev_check(run_dir, evidence_dir / "with-react-native-web-include")

    rehearsal = {
        "without_include_failed_on_late_dependency": without_include["status"] == "failed"
        and "react-native-web" in (without_include["late_optimized_dependencies"] or []),
        "with_include_passed": with_include["status"] == "passed",
        "without_include": without_include,
        "with_include": with_include,
    }
    print(json.dumps(rehearsal, indent=2))
    return 0 if rehearsal["without_include_failed_on_late_dependency"] and rehearsal["with_include_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
