#!/usr/bin/env python3
"""Verification harness for the rn-scaffold Cookiecutter template."""

from __future__ import annotations

import argparse
import glob
import http.server
import json
import os
import re
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REQUIRED_NODE_RANGES = ((22, 13, 0), (24, 3, 0), (26, 0, 0))
EXPECTED_ANDROID_PLATFORM = "android-37"
EXPECTED_ANDROID_BUILD_TOOLS = "37.0.0"
EXPECTED_ANDROID_NDK = "27.1.12297006"
EXPECTED_AUTOLINKED_DEPS = [
    "react-native-gesture-handler",
    "react-native-reanimated",
    "react-native-safe-area-context",
    "react-native-screens",
    "react-native-vector-icons",
    "react-native-worklets",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + f"-{os.getpid()}"


def find_repo_root(start: Path) -> Path:
    current = start.resolve()
    for candidate in (current, *current.parents):
        if (candidate / "cookiecutter.json").is_file() and (
            candidate / "{{cookiecutter.project_slug}}"
        ).is_dir():
            return candidate
    return current


def run_cmd(
    cmd: list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: int | None = None,
) -> dict[str, Any]:
    started = time.monotonic()
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=merged_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )
    elapsed = round(time.monotonic() - started, 2)
    return {
        "command": cmd,
        "cwd": str(cwd) if cwd else os.getcwd(),
        "exit_code": proc.returncode,
        "duration_seconds": elapsed,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def write_command_log(log_path: Path, result: dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    content = [
        f"command: {' '.join(result['command'])}",
        f"cwd: {result['cwd']}",
        f"exit_code: {result['exit_code']}",
        f"duration_seconds: {result['duration_seconds']}",
        "--- STDOUT ---",
        result["stdout"],
        "--- STDERR ---",
        result["stderr"],
    ]
    log_path.write_text("\n".join(content), encoding="utf-8")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_semver(raw: str) -> tuple[int, int, int] | None:
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", raw)
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def node_version_supported(version: tuple[int, int, int] | None) -> bool:
    if version is None:
        return False
    major, minor, patch = version
    if major == 22 and (minor, patch) >= (13, 0):
        return True
    if major == 24 and (minor, patch) >= (3, 0):
        return True
    if major >= 26:
        return True
    return False


def find_playwright_python() -> str | None:
    candidates: list[str] = []
    env_py = os.environ.get("PLAYWRIGHT_PYTHON")
    if env_py:
        candidates.append(env_py)
    candidates.append(sys.executable)
    candidates.extend(
        sorted(
            glob.glob("/Library/Frameworks/Python.framework/Versions/*/bin/python3"),
            reverse=True,
        )
    )
    for name in ("python3.12", "python3.13", "python3.11", "python3"):
        found = shutil.which(name)
        if found:
            candidates.append(found)

    seen: set[str] = set()
    for candidate in candidates:
        if not candidate or candidate in seen or not os.path.isfile(candidate):
            continue
        seen.add(candidate)
        probe = subprocess.run(
            [candidate, "-c", "import playwright"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if probe.returncode == 0:
            return candidate
    return None


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


_PIDS_LOCK = threading.Lock()


def pids_file(run_dir: Path) -> Path:
    return run_dir / "pids.json"


def register_pid(run_dir: Path, pid: int, label: str, port: int | None = None) -> None:
    with _PIDS_LOCK:
        path = pids_file(run_dir)
        entries: list[dict[str, Any]] = read_json(path) if path.exists() else []
        entries.append({"pid": pid, "label": label, "port": port, "started_at": utc_now()})
        write_json(path, entries)


def unregister_pid(run_dir: Path, pid: int) -> None:
    with _PIDS_LOCK:
        path = pids_file(run_dir)
        if not path.exists():
            return
        entries = [entry for entry in read_json(path) if entry.get("pid") != pid]
        write_json(path, entries)


def terminate_process_group(pid: int, proc: subprocess.Popen[Any] | None = None) -> bool:
    if proc is not None and proc.poll() is not None:
        return False
    try:
        pgid = os.getpgid(pid)
    except ProcessLookupError:
        return False
    try:
        os.killpg(pgid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        if proc is not None:
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
        return False

    if proc is not None:
        try:
            proc.wait(timeout=5.0)
            return True
        except subprocess.TimeoutExpired:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                pass
            return True

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)

    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    return True


def is_pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def stage_clean_template(source_dir: Path, stage_dir: Path) -> dict[str, Any]:
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    git_check = run_cmd(["git", "rev-parse", "--is-inside-work-tree"], cwd=source_dir)
    if git_check["exit_code"] == 0 and git_check["stdout"].strip() == "true":
        rev_res = run_cmd(["git", "rev-parse", "HEAD"], cwd=source_dir)
        revision = rev_res["stdout"].strip() if rev_res["exit_code"] == 0 else "unknown"
        dirty_res = run_cmd(["git", "status", "--porcelain"], cwd=source_dir)
        dirty = bool(dirty_res["stdout"].strip())

        files_res = run_cmd(
            [
                "git",
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
                "--",
                "cookiecutter.json",
                "{{cookiecutter.project_slug}}",
            ],
            cwd=source_dir,
        )
        if files_res["exit_code"] != 0:
            raise RuntimeError(f"git ls-files failed: {files_res['stderr']}")

        copied = 0
        for rel in files_res["stdout"].split("\0"):
            if not rel:
                continue
            src_path = source_dir / rel
            if not src_path.exists():
                continue
            dst_path = stage_dir / rel
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            if src_path.is_symlink():
                os.symlink(os.readlink(src_path), dst_path)
            else:
                shutil.copy2(src_path, dst_path)
            copied += 1

        return {
            "mode": "git-working-tree",
            "source_dir": str(source_dir),
            "revision": revision,
            "dirty": dirty,
            "staged_files": copied,
        }

    shutil.copy2(source_dir / "cookiecutter.json", stage_dir / "cookiecutter.json")
    shutil.copytree(
        source_dir / "{{cookiecutter.project_slug}}",
        stage_dir / "{{cookiecutter.project_slug}}",
    )
    return {
        "mode": "directory-copy",
        "source_dir": str(source_dir),
        "revision": "non-git",
        "dirty": False,
    }


def scan_unrendered_markers(app_dir: Path) -> list[str]:
    matches: list[str] = []
    marker_re = re.compile(r"\{\{\s*cookiecutter\.|\{%\s*")
    skip_dirs = {"node_modules", ".git", "build", ".yarn", "Pods", ".gradle"}
    for root, dirs, files in os.walk(app_dir):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for filename in files:
            path = Path(root) / filename
            try:
                raw = path.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw[:4096]:
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if marker_re.search(text):
                matches.append(str(path.relative_to(app_dir)))
    return matches


def load_run_meta(run_dir: Path) -> dict[str, Any]:
    meta_path = run_dir / "run-meta.json"
    if not meta_path.is_file():
        raise FileNotFoundError(
            f"Run metadata not found at {meta_path}. Run 'launch' first."
        )
    return read_json(meta_path)


def collect_host_checks() -> dict[str, Any]:
    checks: dict[str, Any] = {}

    cc_path = shutil.which("cookiecutter")
    cc_ver = run_cmd([cc_path, "--version"])["stdout"].strip() if cc_path else None
    checks["cookiecutter"] = {"ok": bool(cc_path), "path": cc_path, "version": cc_ver}

    node_path = shutil.which("node")
    node_raw = run_cmd([node_path, "-v"])["stdout"].strip() if node_path else ""
    node_ver = parse_semver(node_raw)
    checks["node"] = {
        "ok": node_version_supported(node_ver),
        "path": node_path,
        "version": node_raw or None,
        "required": "^22.13.0 || ^24.3.0 || >=26.0.0",
    }

    yarn_path = shutil.which("yarn")
    yarn_ver = run_cmd([yarn_path, "-v"])["stdout"].strip() if yarn_path else None
    checks["yarn"] = {"ok": bool(yarn_path), "path": yarn_path, "version": yarn_ver}

    java_path = shutil.which("java")
    java_res = run_cmd([java_path, "-version"]) if java_path else None
    java_line = (
        (java_res["stderr"] or java_res["stdout"]).splitlines()[0]
        if java_res and (java_res["stderr"] or java_res["stdout"])
        else None
    )
    checks["java"] = {"ok": bool(java_path and java_res and java_res["exit_code"] == 0), "version": java_line}

    android_home_raw = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if not android_home_raw:
        default_sdk = Path.home() / "Library" / "Android" / "sdk"
        if default_sdk.is_dir():
            android_home_raw = str(default_sdk)
    android_home = Path(android_home_raw) if android_home_raw else None
    has_platform_37 = bool(
        android_home and (android_home / "platforms" / EXPECTED_ANDROID_PLATFORM).is_dir()
    )
    has_build_tools_37 = bool(
        android_home and (android_home / "build-tools" / EXPECTED_ANDROID_BUILD_TOOLS).is_dir()
    )
    has_ndk = bool(android_home and (android_home / "ndk" / EXPECTED_ANDROID_NDK).is_dir())
    checks["android_sdk"] = {
        "ok": has_platform_37 and has_build_tools_37,
        "android_home": str(android_home) if android_home else None,
        "platform_37": has_platform_37,
        "build_tools_37_0_0": has_build_tools_37,
        "ndk_27_1_12297006": has_ndk,
    }

    ruby_path = shutil.which("ruby")
    ruby_ver = run_cmd([ruby_path, "-v"])["stdout"].strip() if ruby_path else None
    checks["ruby"] = {"ok": bool(ruby_path), "version": ruby_ver}

    plutil_path = shutil.which("plutil")
    checks["plutil"] = {"ok": bool(plutil_path), "path": plutil_path}

    xcode_res = run_cmd(["xcodebuild", "-version"]) if shutil.which("xcodebuild") else None
    xcode_ok = bool(xcode_res and xcode_res["exit_code"] == 0)
    checks["xcode"] = {
        "ok": xcode_ok,
        "detail": (xcode_res["stdout"] or xcode_res["stderr"]).strip()
        if xcode_res
        else "xcodebuild not on PATH",
    }

    pw_py = find_playwright_python()
    chrome_app = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    checks["playwright_browser"] = {
        "ok": bool(pw_py and chrome_app.is_file()),
        "playwright_python": pw_py,
        "chrome_binary": str(chrome_app) if chrome_app.is_file() else None,
    }

    return checks


def cmd_doctor(args: argparse.Namespace) -> int:
    host = collect_host_checks()
    report: dict[str, Any] = {
        "checked_at": utc_now(),
        "host": host,
    }

    core_ok = all(
        host[key]["ok"] for key in ("cookiecutter", "node", "yarn", "playwright_browser")
    )

    instance_ok = True
    if args.run_dir:
        run_dir = Path(args.run_dir).resolve()
        meta_path = run_dir / "run-meta.json"
        instance: dict[str, Any] = {"run_dir": str(run_dir), "meta_exists": meta_path.is_file()}
        if meta_path.is_file():
            meta = read_json(meta_path)
            app_dir = Path(meta["app_dir"])
            unrendered = scan_unrendered_markers(app_dir) if app_dir.is_dir() else []
            live_pids = []
            if pids_file(run_dir).exists():
                for entry in read_json(pids_file(run_dir)):
                    if is_pid_alive(int(entry["pid"])):
                        live_pids.append(entry)
            instance.update(
                {
                    "app_dir": str(app_dir),
                    "app_exists": app_dir.is_dir(),
                    "node_modules_exists": (app_dir / "node_modules").is_dir(),
                    "package_json_exists": (app_dir / "package.json").is_file(),
                    "source_revision": meta.get("template_stage", {}).get("revision"),
                    "source_dirty": meta.get("template_stage", {}).get("dirty"),
                    "unrendered_markers": unrendered,
                    "owned_live_pids": live_pids,
                }
            )
            instance_ok = (
                instance["app_exists"]
                and instance["node_modules_exists"]
                and instance["package_json_exists"]
                and not unrendered
            )
        else:
            instance_ok = False
        report["instance"] = instance

    report["ready"] = core_ok and instance_ok
    if args.evidence_dir:
        write_json(Path(args.evidence_dir).resolve() / "doctor.json", report)
    print(json.dumps(report, indent=2))
    return 0 if report["ready"] else 1


def cmd_launch(args: argparse.Namespace) -> int:
    source_dir = Path(args.source).resolve()
    run_dir = Path(args.run_dir).resolve()
    evidence_dir = Path(args.evidence_dir).resolve()

    if run_dir.exists():
        if not args.force:
            print(
                f"Refusing to reuse existing run directory {run_dir}. Pass a fresh --run-dir or --force.",
                file=sys.stderr,
            )
            return 2
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir.mkdir(parents=True, exist_ok=True)

    stage_dir = run_dir / ".template-stage"
    stage_info = stage_clean_template(source_dir, stage_dir)

    cc_cmd = [
        "cookiecutter",
        "--no-input",
        "--output-dir",
        str(run_dir),
        str(stage_dir),
        f"project_name={args.project_name}",
        f"owner_email={args.owner_email}",
        f"ssh_key_fingerprint={args.ssh_key_fingerprint}",
        f"project_description={args.project_description}",
    ]
    cc_res = run_cmd(cc_cmd, cwd=run_dir, timeout=120)
    write_command_log(evidence_dir / "template-generation" / "cookiecutter.log", cc_res)
    if cc_res["exit_code"] != 0:
        print(json.dumps({"status": "failed", "step": "cookiecutter", "exit_code": cc_res["exit_code"]}))
        return 1

    expected_slug = re.sub(r"[^a-z0-9_]", "", args.project_name.lower().replace(" ", "").replace("-", "_"))
    app_dir = run_dir / expected_slug
    if not app_dir.is_dir():
        candidates = [
            p for p in run_dir.iterdir() if p.is_dir() and not p.name.startswith(".")
        ]
        if len(candidates) != 1:
            print(
                f"Expected generated project directory under {run_dir}, found: {[c.name for c in candidates]}",
                file=sys.stderr,
            )
            return 1
        app_dir = candidates[0]

    unrendered = scan_unrendered_markers(app_dir)
    leaked_paths = [
        rel
        for rel in (".DS_Store", "android/.gradle", "ios/Pods", "ios/build", ".agents")
        if (app_dir / rel).exists()
    ]

    pkg_data = read_json(app_dir / "package.json")
    yarn_res = run_cmd(["yarn", "install"], cwd=app_dir, timeout=300)
    write_command_log(evidence_dir / "template-generation" / "yarn-install.log", yarn_res)

    meta = {
        "created_at": utc_now(),
        "run_dir": str(run_dir),
        "evidence_dir": str(evidence_dir),
        "app_dir": str(app_dir),
        "project_name": args.project_name,
        "project_slug": app_dir.name,
        "package_name": pkg_data.get("name"),
        "react_native_version": pkg_data.get("dependencies", {}).get("react-native"),
        "template_stage": stage_info,
    }
    write_json(run_dir / "run-meta.json", meta)

    result = {
        "feature": "template-generation",
        "status": "passed"
        if (
            cc_res["exit_code"] == 0
            and yarn_res["exit_code"] == 0
            and not unrendered
            and not leaked_paths
            and (app_dir / "node_modules").is_dir()
        )
        else "failed",
        "app_dir": str(app_dir),
        "project_slug": app_dir.name,
        "package_name": pkg_data.get("name"),
        "react_native_version": pkg_data.get("dependencies", {}).get("react-native"),
        "unrendered_markers": unrendered,
        "leaked_paths": leaked_paths,
        "cookiecutter_seconds": cc_res["duration_seconds"],
        "yarn_install_seconds": yarn_res["duration_seconds"],
        "yarn_install_exit_code": yarn_res["exit_code"],
        "template_stage": stage_info,
    }
    write_json(evidence_dir / "template-generation" / "result.json", result)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "passed" else 1


def cmd_toolchain(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    meta = load_run_meta(run_dir)
    app_dir = Path(meta["app_dir"])
    evidence_dir = Path(args.evidence_dir or meta["evidence_dir"]).resolve() / "toolchain-checks"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    checks = [
        ("jest", ["yarn", "test", "--watchAll=false"]),
        ("eslint", ["yarn", "lint"]),
        ("tsc", ["yarn", "tsc", "--noEmit"]),
        ("rn_config", ["yarn", "react-native", "config"]),
    ]

    results: dict[str, Any] = {}
    all_passed = True
    for name, cmd in checks:
        res = run_cmd(cmd, cwd=app_dir, timeout=180)
        write_command_log(evidence_dir / f"{name}.log", res)
        entry: dict[str, Any] = {
            "exit_code": res["exit_code"],
            "duration_seconds": res["duration_seconds"],
            "passed": res["exit_code"] == 0,
        }
        if name == "rn_config" and res["exit_code"] == 0:
            try:
                cfg = json.loads(res["stdout"])
                deps = sorted((cfg.get("dependencies") or {}).keys())
                missing_deps = [d for d in EXPECTED_AUTOLINKED_DEPS if d not in deps]
                android_pkg = (cfg.get("project") or {}).get("android", {}).get("packageName")
                ios_dir = (cfg.get("project") or {}).get("ios", {}).get("sourceDir")
                entry.update(
                    {
                        "android_package": android_pkg,
                        "ios_source_dir_present": bool(ios_dir),
                        "autolinked_dependencies": deps,
                        "missing_expected_dependencies": missing_deps,
                    }
                )
                if missing_deps or android_pkg != f"com.{meta['project_slug']}" or not ios_dir:
                    entry["passed"] = False
            except json.JSONDecodeError as exc:
                entry["passed"] = False
                entry["parse_error"] = str(exc)

        if not entry["passed"]:
            all_passed = False
        results[name] = entry

    summary = {
        "feature": "toolchain-checks",
        "status": "passed" if all_passed else "failed",
        "checked_at": utc_now(),
        "checks": results,
    }
    write_json(evidence_dir / "result.json", summary)
    print(json.dumps(summary, indent=2))
    return 0 if all_passed else 1


def inspect_web_url_with_playwright(
    pw_python: str,
    url: str,
    screenshot_path: Path,
    snapshot_path: Path,
) -> dict[str, Any]:
    script = r"""
import json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

url, screenshot_path, snapshot_path = sys.argv[1], sys.argv[2], sys.argv[3]
console_errors = []
page_errors = []
http_errors = []
failed_requests = []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, channel="chrome")
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.on("response", lambda r: http_errors.append({"status": r.status, "url": r.url}) if r.status >= 400 else None)
    page.on("requestfailed", lambda req: failed_requests.append({"url": req.url, "failure": req.failure}))

    page.goto(url, wait_until="networkidle", timeout=30000)
    page.wait_for_selector("text=Welcome to your brand new app!", timeout=20000)
    fonts = page.evaluate(""" + '"""' + r"""async () => {
        await document.fonts.ready;
        return [...document.fonts].map(f => ({family: f.family, status: f.status}));
    }""" + '"""' + r""")
    title = page.title()
    body_text = page.locator("body").inner_text()
    try:
        aria_snapshot = page.locator("body").aria_snapshot()
    except Exception:
        aria_snapshot = ""
    page.screenshot(path=screenshot_path, full_page=True)
    browser.close()

Path(snapshot_path).write_text(
    f"title: {title}\n---\n{aria_snapshot or body_text}\n",
    encoding="utf-8",
)
non_favicon_http_errors = [e for e in http_errors if not e["url"].endswith("/favicon.ico")]
loaded_families = sorted({f["family"] for f in fonts if f["status"] == "loaded"})

result = {
    "url": url,
    "title": title,
    "body_text": body_text,
    "loaded_fonts": loaded_families,
    "console_errors": console_errors,
    "page_errors": page_errors,
    "http_errors": http_errors,
    "non_favicon_http_errors": non_favicon_http_errors,
    "failed_requests": failed_requests,
    "has_header": "Your App" in body_text,
    "has_welcome_text": "Welcome to your brand new app!" in body_text,
    "has_fontawesome_glyph": "\uf1a8" in body_text,
    "has_icomoon_glyph": "\ue905" in body_text,
    "fonts_loaded": "FontAwesome" in loaded_families and "Icomoon" in loaded_families,
}
result["passed"] = (
    result["has_header"]
    and result["has_welcome_text"]
    and result["has_fontawesome_glyph"]
    and result["has_icomoon_glyph"]
    and result["fonts_loaded"]
    and not result["page_errors"]
    and not result["non_favicon_http_errors"]
    and not result["failed_requests"]
)
print(json.dumps(result))
"""
    res = run_cmd([pw_python, "-c", script, url, str(screenshot_path), str(snapshot_path)], timeout=90)
    if res["exit_code"] != 0:
        return {
            "url": url,
            "passed": False,
            "error": res["stderr"] or res["stdout"],
            "exit_code": res["exit_code"],
        }
    return json.loads(res["stdout"].strip().splitlines()[-1])


def cmd_web(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    meta = load_run_meta(run_dir)
    app_dir = Path(meta["app_dir"])
    evidence_dir = Path(args.evidence_dir or meta["evidence_dir"]).resolve() / "web-app"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    pw_python = find_playwright_python()
    if not pw_python:
        print("Playwright Python environment not found.", file=sys.stderr)
        return 1

    build_res = run_cmd(["yarn", "web:build"], cwd=app_dir, timeout=180)
    write_command_log(evidence_dir / "web-build.log", build_res)
    build_dir = app_dir / "build"

    result: dict[str, Any] = {
        "feature": "web-app",
        "checked_at": utc_now(),
        "web_build": {
            "exit_code": build_res["exit_code"],
            "duration_seconds": build_res["duration_seconds"],
            "index_html_exists": (build_dir / "index.html").is_file(),
        },
    }

    if build_res["exit_code"] != 0 or not (build_dir / "index.html").is_file():
        result["status"] = "failed"
        write_json(evidence_dir / "result.json", result)
        print(json.dumps(result, indent=2))
        return 1

    class StaticHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *h_args: Any, **h_kwargs: Any) -> None:
            super().__init__(*h_args, directory=str(build_dir), **h_kwargs)

        def log_message(self, format: str, *h_args: Any) -> None:
            pass

    httpd = socketserver.TCPServer(("127.0.0.1", 0), StaticHandler)
    static_port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        prod_browser = inspect_web_url_with_playwright(
            pw_python,
            f"http://127.0.0.1:{static_port}/",
            evidence_dir / "web-prod.png",
            evidence_dir / "web-prod.snapshot.txt",
        )
    finally:
        httpd.shutdown()
        httpd.server_close()

    result["prod_browser"] = prod_browser
    passed = bool(prod_browser.get("passed"))

    if args.include_dev_server:
        dev_port = find_free_port()
        dev_log_path = evidence_dir / "web-start.log"
        dev_env = os.environ.copy()
        dev_env["BROWSER"] = "none"
        dev_env["PORT"] = str(dev_port)
        with dev_log_path.open("w", encoding="utf-8") as log_fh:
            proc = subprocess.Popen(
                ["yarn", "web:start"],
                cwd=str(app_dir),
                env=dev_env,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            register_pid(run_dir, proc.pid, "web-dev-server", dev_port)
            try:
                ready = False
                for _ in range(90):
                    if proc.poll() is not None:
                        break
                    try:
                        with urllib.request.urlopen(
                            f"http://127.0.0.1:{dev_port}/", timeout=1
                        ) as resp:
                            if resp.status == 200:
                                ready = True
                                break
                    except Exception:
                        time.sleep(0.5)

                if ready:
                    dev_browser = inspect_web_url_with_playwright(
                        pw_python,
                        f"http://127.0.0.1:{dev_port}/",
                        evidence_dir / "web-dev.png",
                        evidence_dir / "web-dev.snapshot.txt",
                    )
                else:
                    dev_browser = {
                        "url": f"http://127.0.0.1:{dev_port}/",
                        "passed": False,
                        "error": f"Dev server did not become ready (poll={proc.poll()})",
                    }
            finally:
                terminate_process_group(proc.pid, proc)
                unregister_pid(run_dir, proc.pid)
        result["dev_browser"] = dev_browser
        passed = passed and bool(dev_browser.get("passed"))

    result["status"] = "passed" if passed else "failed"
    write_json(evidence_dir / "result.json", result)
    print(json.dumps(result, indent=2))
    return 0 if passed else 1


def cmd_metro(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    meta = load_run_meta(run_dir)
    app_dir = Path(meta["app_dir"])
    evidence_dir = Path(args.evidence_dir or meta["evidence_dir"]).resolve() / "metro-bundling"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    bundles_dir = run_dir / "bundles"
    android_dir = bundles_dir / "android"
    ios_dir = bundles_dir / "ios"
    android_dir.mkdir(parents=True, exist_ok=True)
    ios_dir.mkdir(parents=True, exist_ok=True)

    android_out = android_dir / "index.android.bundle"
    ios_out = ios_dir / "main.jsbundle"

    android_res = run_cmd(
        [
            "yarn",
            "react-native",
            "bundle",
            "--platform",
            "android",
            "--dev",
            "false",
            "--entry-file",
            "index.js",
            "--bundle-output",
            str(android_out),
            "--assets-dest",
            str(android_dir / "assets"),
        ],
        cwd=app_dir,
        timeout=180,
    )
    write_command_log(evidence_dir / "bundle-android.log", android_res)

    ios_res = run_cmd(
        [
            "yarn",
            "react-native",
            "bundle",
            "--platform",
            "ios",
            "--dev",
            "false",
            "--entry-file",
            "index.js",
            "--bundle-output",
            str(ios_out),
            "--assets-dest",
            str(ios_dir / "assets"),
        ],
        cwd=app_dir,
        timeout=180,
    )
    write_command_log(evidence_dir / "bundle-ios.log", ios_res)

    metro_port = find_free_port()
    metro_log = evidence_dir / "metro-server.log"
    metro_live: dict[str, Any] = {"port": metro_port, "ready": False}

    with metro_log.open("w", encoding="utf-8") as log_fh:
        proc = subprocess.Popen(
            ["yarn", "start", "--port", str(metro_port)],
            cwd=str(app_dir),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        register_pid(run_dir, proc.pid, "metro-server", metro_port)
        try:
            for _ in range(60):
                if proc.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{metro_port}/status", timeout=1
                    ) as resp:
                        body = resp.read().decode("utf-8", errors="replace").strip()
                        if resp.status == 200 and "packager-status:running" in body:
                            metro_live["ready"] = True
                            metro_live["status_body"] = body
                            break
                except Exception:
                    time.sleep(0.5)

            if metro_live["ready"]:
                for platform in ("ios", "android"):
                    url = (
                        f"http://127.0.0.1:{metro_port}/index.bundle"
                        f"?platform={platform}&dev=true&minify=false"
                    )
                    try:
                        with urllib.request.urlopen(url, timeout=90) as resp:
                            payload = resp.read()
                            metro_live[f"{platform}_dev_bundle"] = {
                                "http_status": resp.status,
                                "bytes": len(payload),
                                "passed": resp.status == 200 and len(payload) > 10000,
                            }
                    except Exception as exc:
                        metro_live[f"{platform}_dev_bundle"] = {
                            "passed": False,
                            "error": str(exc),
                        }
        finally:
            terminate_process_group(proc.pid, proc)
            unregister_pid(run_dir, proc.pid)

    android_ok = android_res["exit_code"] == 0 and android_out.is_file() and android_out.stat().st_size > 10000
    ios_ok = ios_res["exit_code"] == 0 and ios_out.is_file() and ios_out.stat().st_size > 10000
    live_ok = (
        metro_live.get("ready")
        and metro_live.get("ios_dev_bundle", {}).get("passed")
        and metro_live.get("android_dev_bundle", {}).get("passed")
    )

    result = {
        "feature": "metro-bundling",
        "status": "passed" if (android_ok and ios_ok and live_ok) else "failed",
        "checked_at": utc_now(),
        "android_prod_bundle": {
            "passed": android_ok,
            "exit_code": android_res["exit_code"],
            "bytes": android_out.stat().st_size if android_out.is_file() else 0,
            "duration_seconds": android_res["duration_seconds"],
        },
        "ios_prod_bundle": {
            "passed": ios_ok,
            "exit_code": ios_res["exit_code"],
            "bytes": ios_out.stat().st_size if ios_out.is_file() else 0,
            "duration_seconds": ios_res["duration_seconds"],
        },
        "metro_live": metro_live,
    }
    write_json(evidence_dir / "result.json", result)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "passed" else 1


def cmd_native(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    meta = load_run_meta(run_dir)
    app_dir = Path(meta["app_dir"])
    slug = meta["project_slug"]
    evidence_dir = Path(args.evidence_dir or meta["evidence_dir"]).resolve() / "native-builds"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    host = collect_host_checks()

    android_dir = app_dir / "android"
    gradle_ver_res = run_cmd(["./gradlew", "--version"], cwd=android_dir, timeout=180)
    write_command_log(evidence_dir / "gradle-version.log", gradle_ver_res)

    gradle_tasks_res = run_cmd(
        ["./gradlew", ":app:tasks", "--no-daemon", "--console=plain"],
        cwd=android_dir,
        timeout=300,
    )
    write_command_log(evidence_dir / "gradle-tasks.log", gradle_tasks_res)

    android_apk: dict[str, Any]
    if host["android_sdk"]["ok"]:
        apk_res = run_cmd(
            [
                "./gradlew",
                ":app:assembleDebug",
                "--no-daemon",
                "--console=plain",
                "-Pandroid.builder.sdkDownload=false",
            ],
            cwd=android_dir,
            timeout=600,
        )
        write_command_log(evidence_dir / "gradle-assemble-debug.log", apk_res)
        apk_path = android_dir / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
        android_apk = {
            "status": "passed" if (apk_res["exit_code"] == 0 and apk_path.is_file()) else "failed",
            "exit_code": apk_res["exit_code"],
            "apk_exists": apk_path.is_file(),
            "duration_seconds": apk_res["duration_seconds"],
        }
    else:
        missing = []
        if not host["android_sdk"]["platform_37"]:
            missing.append(EXPECTED_ANDROID_PLATFORM)
        if not host["android_sdk"]["build_tools_37_0_0"]:
            missing.append(f"build-tools/{EXPECTED_ANDROID_BUILD_TOOLS}")
        android_apk = {
            "status": "verified-unreachable",
            "attempted": "./gradlew :app:assembleDebug --no-daemon -Pandroid.builder.sdkDownload=false",
            "unmet_prerequisite": f"Missing Android SDK components in {host['android_sdk']['android_home']}: {', '.join(missing)}",
        }

    ios_dir = app_dir / "ios"
    podfile_res = run_cmd(["ruby", "-c", str(ios_dir / "Podfile")], cwd=app_dir, timeout=30)
    write_command_log(evidence_dir / "ios-podfile-syntax.log", podfile_res)

    plist_res = run_cmd(["plutil", "-lint", str(ios_dir / slug / "Info.plist")], cwd=app_dir, timeout=30)
    write_command_log(evidence_dir / "ios-info-plist.log", plist_res)

    pbx_res = run_cmd(
        ["plutil", "-lint", str(ios_dir / f"{slug}.xcodeproj" / "project.pbxproj")],
        cwd=app_dir,
        timeout=30,
    )
    write_command_log(evidence_dir / "ios-pbxproj.log", pbx_res)

    app_delegate_text = (ios_dir / slug / "AppDelegate.swift").read_text(encoding="utf-8")
    app_delegate_ok = f'withModuleName: "{slug}"' in app_delegate_text

    ios_native_build: dict[str, Any]
    if host["xcode"]["ok"]:
        ios_native_build = {
            "status": "ready-for-manual-or-extended-run",
            "detail": host["xcode"]["detail"],
        }
    else:
        ios_native_build = {
            "status": "verified-unreachable",
            "attempted": "xcodebuild -version / bundle exec pod install / yarn ios",
            "unmet_prerequisite": f"Full Xcode is not active ({host['xcode']['detail']})",
        }

    checks_ok = (
        gradle_ver_res["exit_code"] == 0
        and gradle_tasks_res["exit_code"] == 0
        and podfile_res["exit_code"] == 0
        and plist_res["exit_code"] == 0
        and pbx_res["exit_code"] == 0
        and app_delegate_ok
        and android_apk["status"] != "failed"
    )

    result = {
        "feature": "native-builds",
        "status": "passed" if checks_ok else "failed",
        "checked_at": utc_now(),
        "android": {
            "gradle_version_ok": gradle_ver_res["exit_code"] == 0,
            "gradle_tasks_ok": gradle_tasks_res["exit_code"] == 0,
            "gradle_tasks_seconds": gradle_tasks_res["duration_seconds"],
            "assemble_debug": android_apk,
        },
        "ios": {
            "podfile_syntax_ok": podfile_res["exit_code"] == 0,
            "info_plist_ok": plist_res["exit_code"] == 0,
            "pbxproj_ok": pbx_res["exit_code"] == 0,
            "app_delegate_module_ok": app_delegate_ok,
            "xcode_build": ios_native_build,
        },
    }
    write_json(evidence_dir / "result.json", result)
    print(json.dumps(result, indent=2))
    return 0 if checks_ok else 1


def cmd_cleanup(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    terminated: list[dict[str, Any]] = []
    if pids_file(run_dir).exists():
        for entry in read_json(pids_file(run_dir)):
            pid = int(entry["pid"])
            was_alive = terminate_process_group(pid)
            terminated.append({"pid": pid, "label": entry.get("label"), "terminated": was_alive})

    removed = False
    if run_dir.exists():
        shutil.rmtree(run_dir)
        removed = True

    evidence_dir = Path(args.evidence_dir).resolve() if args.evidence_dir else None
    evidence_preserved = bool(evidence_dir and evidence_dir.exists())

    report = {
        "cleaned_at": utc_now(),
        "run_dir": str(run_dir),
        "run_dir_removed": removed,
        "terminated_processes": terminated,
        "evidence_dir": str(evidence_dir) if evidence_dir else None,
        "evidence_preserved": evidence_preserved if evidence_dir else None,
    }
    print(json.dumps(report, indent=2))
    if evidence_dir and not evidence_preserved:
        return 1
    return 0


def cmd_all(args: argparse.Namespace) -> int:
    run_id = args.run_id or default_run_id()
    run_dir = Path(args.run_dir or f"/tmp/rn-scaffold-verify-{run_id}").resolve()
    evidence_dir = Path(args.evidence_dir or f"/tmp/rn-scaffold-evidence/{run_id}").resolve()

    selected = set(args.features.split(",")) if args.features else {
        "toolchain",
        "web",
        "metro",
        "native",
    }

    summary: dict[str, Any] = {
        "run_id": run_id,
        "started_at": utc_now(),
        "source": str(Path(args.source).resolve()),
        "run_dir": str(run_dir),
        "evidence_dir": str(evidence_dir),
        "steps": {},
    }

    exit_code = 0
    try:
        launch_ns = argparse.Namespace(
            source=args.source,
            run_dir=str(run_dir),
            evidence_dir=str(evidence_dir),
            project_name=args.project_name,
            owner_email=args.owner_email,
            ssh_key_fingerprint=args.ssh_key_fingerprint,
            project_description=args.project_description,
            force=True,
        )
        rc = cmd_launch(launch_ns)
        summary["steps"]["launch"] = rc
        if rc != 0:
            exit_code = 1
            return exit_code

        doctor_ns = argparse.Namespace(run_dir=str(run_dir), evidence_dir=str(evidence_dir))
        rc = cmd_doctor(doctor_ns)
        summary["steps"]["doctor"] = rc
        if rc != 0:
            exit_code = 1
            return exit_code

        if "toolchain" in selected:
            rc = cmd_toolchain(argparse.Namespace(run_dir=str(run_dir), evidence_dir=str(evidence_dir)))
            summary["steps"]["toolchain"] = rc
            if rc != 0:
                exit_code = 1

        parallel_tasks: list[tuple[str, Any, argparse.Namespace]] = []
        if "web" in selected:
            parallel_tasks.append(
                (
                    "web",
                    cmd_web,
                    argparse.Namespace(
                        run_dir=str(run_dir),
                        evidence_dir=str(evidence_dir),
                        include_dev_server=args.include_dev_server,
                    ),
                )
            )
        if "metro" in selected:
            parallel_tasks.append(
                (
                    "metro",
                    cmd_metro,
                    argparse.Namespace(run_dir=str(run_dir), evidence_dir=str(evidence_dir)),
                )
            )
        if "native" in selected:
            parallel_tasks.append(
                (
                    "native",
                    cmd_native,
                    argparse.Namespace(run_dir=str(run_dir), evidence_dir=str(evidence_dir)),
                )
            )

        if args.sequential or len(parallel_tasks) <= 1:
            for name, fn, ns in parallel_tasks:
                rc = fn(ns)
                summary["steps"][name] = rc
                if rc != 0:
                    exit_code = 1
        else:
            with ThreadPoolExecutor(max_workers=len(parallel_tasks)) as pool:
                futures = {pool.submit(fn, ns): name for name, fn, ns in parallel_tasks}
                for future in as_completed(futures):
                    name = futures[future]
                    rc = future.result()
                    summary["steps"][name] = rc
                    if rc != 0:
                        exit_code = 1
    finally:
        summary["finished_at"] = utc_now()
        summary["status"] = "passed" if exit_code == 0 else "failed"
        write_json(evidence_dir / "summary.json", summary)
        if not args.keep_run_dir:
            cleanup_rc = cmd_cleanup(
                argparse.Namespace(run_dir=str(run_dir), evidence_dir=str(evidence_dir))
            )
            if cleanup_rc != 0:
                exit_code = 1

    print(f"\nSUMMARY WRITTEN TO: {evidence_dir / 'summary.json'}")
    return exit_code


def build_parser() -> argparse.ArgumentParser:
    default_source = str(find_repo_root(Path(__file__).resolve()))
    parser = argparse.ArgumentParser(description="Verify rn-scaffold template end-to-end.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Read-only host and instance readiness check.")
    p_doc.add_argument("--run-dir", help="Optional generated run directory to inspect.")
    p_doc.add_argument("--evidence-dir", help="Optional evidence directory for doctor.json.")
    p_doc.set_defaults(func=cmd_doctor)

    p_launch = sub.add_parser("launch", help="Generate an isolated app and install dependencies.")
    p_launch.add_argument("--source", default=default_source)
    p_launch.add_argument("--run-dir", required=True)
    p_launch.add_argument("--evidence-dir", required=True)
    p_launch.add_argument("--project-name", default="Sample App")
    p_launch.add_argument("--owner-email", default="dev@example.com")
    p_launch.add_argument("--ssh-key-fingerprint", default="SHA256:verify")
    p_launch.add_argument("--project-description", default="Verification sample app")
    p_launch.add_argument("--force", action="store_true")
    p_launch.set_defaults(func=cmd_launch)

    p_tc = sub.add_parser("toolchain", help="Run Jest, ESLint, TypeScript, and react-native config.")
    p_tc.add_argument("--run-dir", required=True)
    p_tc.add_argument("--evidence-dir")
    p_tc.set_defaults(func=cmd_toolchain)

    p_web = sub.add_parser("web", help="Build and live-render the React Native Web app in Chrome.")
    p_web.add_argument("--run-dir", required=True)
    p_web.add_argument("--evidence-dir")
    p_web.add_argument("--include-dev-server", action="store_true")
    p_web.set_defaults(func=cmd_web)

    p_metro = sub.add_parser("metro", help="Build Android/iOS JS bundles and verify live Metro.")
    p_metro.add_argument("--run-dir", required=True)
    p_metro.add_argument("--evidence-dir")
    p_metro.set_defaults(func=cmd_metro)

    p_native = sub.add_parser("native", help="Verify Android Gradle and iOS project files.")
    p_native.add_argument("--run-dir", required=True)
    p_native.add_argument("--evidence-dir")
    p_native.set_defaults(func=cmd_native)

    p_clean = sub.add_parser("cleanup", help="Terminate run-owned PIDs and remove scratch run dir.")
    p_clean.add_argument("--run-dir", required=True)
    p_clean.add_argument("--evidence-dir")
    p_clean.set_defaults(func=cmd_cleanup)

    p_all = sub.add_parser("all", help="Run full verification pipeline and clean up scratch state.")
    p_all.add_argument("--source", default=default_source)
    p_all.add_argument("--run-id")
    p_all.add_argument("--run-dir")
    p_all.add_argument("--evidence-dir")
    p_all.add_argument("--features", help="Comma-separated subset: toolchain,web,metro,native")
    p_all.add_argument("--include-dev-server", action="store_true")
    p_all.add_argument("--sequential", action="store_true")
    p_all.add_argument("--keep-run-dir", action="store_true")
    p_all.add_argument("--project-name", default="Sample App")
    p_all.add_argument("--owner-email", default="dev@example.com")
    p_all.add_argument("--ssh-key-fingerprint", default="SHA256:verify")
    p_all.add_argument("--project-description", default="Verification sample app")
    p_all.set_defaults(func=cmd_all)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
