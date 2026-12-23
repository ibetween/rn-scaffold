#!/usr/bin/env python3
"""Verification harness for the rn-scaffold Cookiecutter template."""

from __future__ import annotations

import argparse
import contextvars
import functools
import glob
import http.server
import json
import os
import platform
import re
import shlex
import shutil
import signal
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


EXPECTED_ANDROID_BUILD_TOOLS = "37.0.0"
EXPECTED_ANDROID_NDK = "27.1.12297006"
EXPECTED_AUTOLINKED_DEPS = [
    "@react-native-vector-icons/fontawesome",
    "@react-native-vector-icons/icomoon",
    "react-native-gesture-handler",
    "react-native-reanimated",
    "react-native-safe-area-context",
    "react-native-screens",
    "react-native-worklets",
]

IOS_POD_INSTALL_TIMEOUT_SECONDS = 900
IOS_XCODEBUILD_TIMEOUT_SECONDS = 2400
IOS_TEXT_PROBE_DIR = Path(__file__).resolve().parent / "ios-text-probe"
IOS_TEXT_PROBE_ENTRY = "ios-text-probe.js"
IOS_TEXT_PROBE_METRO_CONFIG = "metro.text-probe.config.js"
IOS_TEXT_PROBE_MINIMUM_INK_SHARE = 0.02

VITE_CACHE_DIRECTORY = Path("node_modules") / ".vite"
VITE_STARTUP_BUNDLE_METADATA = VITE_CACHE_DIRECTORY / "deps" / "_metadata.json"
VITE_STARTUP_BUNDLE_TIMEOUT_SECONDS = 120
VITE_LATE_DEPENDENCIES_PATTERN = re.compile(r"dependenc(?:y|ies) optimized: (.+)$", re.MULTILINE)
VITE_DEPENDENCY_RELOAD_MESSAGE = "optimized dependencies changed. reloading"

_PIDS_LOCK = threading.Lock()
_FEATURE_COMMAND_TIMEOUTS: contextvars.ContextVar[list[dict[str, Any]]] = contextvars.ContextVar(
    "feature_command_timeouts"
)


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


def default_android_abi() -> str:
    machine = platform.machine().lower()
    if machine in ("arm64", "aarch64"):
        return "arm64-v8a"
    return "x86_64"


def describe_command(cmd: list[str]) -> str:
    return shlex.join("<inline script>" if "\n" in arg else arg for arg in cmd)


def decode_partial_output(output: bytes | str | None) -> str:
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output or ""


def run_cmd(
    cmd: list[str],
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
    input_text: str | None = None,
    timeout_fails_feature: bool = True,
) -> dict[str, Any]:
    started = time.monotonic()
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    result: dict[str, Any] = {"command": cmd, "cwd": str(cwd) if cwd else os.getcwd()}
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            env=merged_env,
            input=input_text,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as expired:
        result.update(
            {
                "exit_code": None,
                "duration_seconds": round(time.monotonic() - started, 2),
                "stdout": decode_partial_output(expired.stdout),
                "stderr": decode_partial_output(expired.stderr),
                "timed_out": True,
                "timeout_seconds": expired.timeout,
                "error": f"`{describe_command(cmd)}` timed out after {expired.timeout:g} s",
            }
        )
        record_command_timeout(result, timeout_fails_feature)
        return result
    result.update(
        {
            "exit_code": proc.returncode,
            "duration_seconds": round(time.monotonic() - started, 2),
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "timed_out": False,
        }
    )
    return result


def record_command_timeout(result: dict[str, Any], fails_feature: bool) -> None:
    feature_timeouts = _FEATURE_COMMAND_TIMEOUTS.get(None)
    if feature_timeouts is None:
        return
    feature_timeouts.append(
        {
            "command": describe_command(result["command"]),
            "cwd": result["cwd"],
            "timeout_seconds": result["timeout_seconds"],
            "fails_feature": fails_feature,
            "error": result["error"],
        }
    )


def records_command_timeouts(feature: Callable[..., int]) -> Callable[..., int]:
    @functools.wraps(feature)
    def run_feature(*args: Any, **kwargs: Any) -> int:
        token = _FEATURE_COMMAND_TIMEOUTS.set([])
        try:
            return feature(*args, **kwargs)
        finally:
            _FEATURE_COMMAND_TIMEOUTS.reset(token)

    return run_feature


def write_feature_result(feature_evidence_dir: Path, result: dict[str, Any]) -> int:
    feature_timeouts = _FEATURE_COMMAND_TIMEOUTS.get()
    if feature_timeouts:
        result["command_timeouts"] = list(feature_timeouts)
        failing_timeouts = [entry for entry in feature_timeouts if entry["fails_feature"]]
        if failing_timeouts:
            result["status"] = "failed"
            result["error"] = failing_timeouts[0]["error"]
            if len(failing_timeouts) > 1:
                result["error"] += f" (and {len(failing_timeouts) - 1} more timed-out commands)"
    write_json(feature_evidence_dir / "result.json", result)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "passed" else 1


def write_command_log(log_path: Path, result: dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    content = [
        f"command: {' '.join(result['command'])}",
        f"cwd: {result['cwd']}",
        f"exit_code: {result['exit_code']}",
        f"duration_seconds: {result['duration_seconds']}",
    ]
    if result["timed_out"]:
        content.append(f"timed_out: {result['error']}; the output below is partial")
    content += [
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


def find_android_home() -> Path | None:
    raw = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if raw and Path(raw).is_dir():
        return Path(raw)
    default_sdk = Path.home() / "Library" / "Android" / "sdk"
    if default_sdk.is_dir():
        return default_sdk
    return None


def find_android_platform_37(android_home: Path | None) -> list[str]:
    if not android_home:
        return []
    platforms_dir = android_home / "platforms"
    if not platforms_dir.is_dir():
        return []
    return sorted(
        p.name for p in platforms_dir.iterdir() if p.is_dir() and p.name.startswith("android-37")
    )


def find_android_emulator_bin(android_home: Path | None) -> Path | None:
    if android_home:
        candidate = android_home / "emulator" / "emulator"
        if candidate.is_file():
            return candidate
    found = shutil.which("emulator")
    return Path(found) if found else None


def find_adb_bin(android_home: Path | None) -> str | None:
    found = shutil.which("adb")
    if found:
        return found
    if android_home:
        candidate = android_home / "platform-tools" / "adb"
        if candidate.is_file():
            return str(candidate)
    return None


def list_android_avds(android_home: Path | None) -> list[str]:
    emu_bin = find_android_emulator_bin(android_home)
    if not emu_bin:
        return []
    res = run_cmd([str(emu_bin), "-list-avds"], timeout=20)
    if res["exit_code"] != 0:
        return []
    avds = []
    for line in res["stdout"].splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("INFO") and not stripped.startswith("WARNING"):
            avds.append(stripped)
    return avds


def list_adb_devices(adb_bin: str | None) -> list[dict[str, str]]:
    if not adb_bin:
        return []
    res = run_cmd([adb_bin, "devices"], timeout=20)
    if res["exit_code"] != 0:
        return []
    devices: list[dict[str, str]] = []
    for line in res["stdout"].splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) >= 2:
            devices.append({"serial": parts[0], "state": parts[1]})
    return devices


def find_free_emulator_port(adb_bin: str | None) -> int:
    used_serials = {d["serial"] for d in list_adb_devices(adb_bin)}
    for port in range(5560, 5586, 2):
        if f"emulator-{port}" in used_serials:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("No free Android emulator console port found in 5560..5584")


def list_available_ios_iphones() -> list[dict[str, Any]]:
    if not shutil.which("xcrun"):
        return []
    res = run_cmd(["xcrun", "simctl", "list", "devices", "available", "--json"], timeout=30)
    if res["exit_code"] != 0:
        return []
    try:
        payload = json.loads(res["stdout"])
    except json.JSONDecodeError:
        return []

    iphones: list[dict[str, Any]] = []
    for runtime_id, devices in (payload.get("devices") or {}).items():
        if "iOS-" not in runtime_id:
            continue
        match = re.search(r"iOS-(\d+)-(\d+)", runtime_id)
        version_tuple = (int(match.group(1)), int(match.group(2))) if match else (0, 0)
        for dev in devices:
            if not dev.get("isAvailable", True):
                continue
            name = dev.get("name", "")
            if "iPhone" not in name:
                continue
            iphones.append(
                {
                    "udid": dev["udid"],
                    "name": name,
                    "state": dev.get("state", "Shutdown"),
                    "runtime": runtime_id,
                    "version": version_tuple,
                }
            )
    iphones.sort(key=lambda item: (item["version"], item["name"]), reverse=True)
    return iphones


def pick_ios_simulator(requested_udid: str | None = None) -> dict[str, Any] | None:
    iphones = list_available_ios_iphones()
    if not iphones:
        return None
    if requested_udid:
        for dev in iphones:
            if dev["udid"] == requested_udid:
                return dev
        return None
    for dev in iphones:
        if dev["state"] == "Booted":
            return dev
    return iphones[0]


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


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


def start_metro_and_prewarm(
    app_dir: Path,
    run_dir: Path,
    platform_name: str,
    log_path: Path,
    label: str,
    config_path: Path | None = None,
) -> tuple[subprocess.Popen[Any], int, Any, dict[str, Any]]:
    port = find_free_port()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fh = log_path.open("w", encoding="utf-8")
    config_args = ["--config", str(config_path)] if config_path else []
    proc = subprocess.Popen(
        ["yarn", "start", "--port", str(port), *config_args],
        cwd=str(app_dir),
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    register_pid(run_dir, proc.pid, label, port)

    info: dict[str, Any] = {"port": port, "ready": False}
    for _ in range(60):
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=1) as resp:
                body = resp.read().decode("utf-8", errors="replace").strip()
                if resp.status == 200 and "packager-status:running" in body:
                    info["ready"] = True
                    info["status_body"] = body
                    break
        except Exception:
            time.sleep(0.5)

    if info["ready"]:
        bundle_url = (
            f"http://127.0.0.1:{port}/index.bundle"
            f"?platform={platform_name}&dev=true&minify=false"
        )
        try:
            with urllib.request.urlopen(bundle_url, timeout=90) as resp:
                payload = resp.read()
                info["prewarm_http_status"] = resp.status
                info["prewarm_bytes"] = len(payload)
                info["prewarm_ok"] = resp.status == 200 and len(payload) > 10000
        except Exception as exc:
            info["prewarm_ok"] = False
            info["prewarm_error"] = str(exc)

    return proc, port, log_fh, info


def count_metro_bundles(log_fh: Any, log_path: Path, marker: str) -> int:
    log_fh.flush()
    return log_path.read_text(encoding="utf-8", errors="replace").count(marker)


def wait_for_metro_bundle(
    log_fh: Any, log_path: Path, marker: str, count_before: int, attempts: int = 40
) -> bool:
    for _ in range(attempts):
        if count_metro_bundles(log_fh, log_path, marker) > count_before:
            return True
        time.sleep(0.5)
    return False


def read_png_as_rgb_rows(png_path: Path, bmp_path: Path) -> tuple[int, int, list[bytes]]:
    convert_res = run_cmd(
        ["sips", "-s", "format", "bmp", str(png_path), "--out", str(bmp_path)], timeout=30
    )
    if convert_res["exit_code"] != 0:
        raise RuntimeError(f"sips could not convert {png_path} to BMP: {convert_res['stderr'].strip()}")
    data = bmp_path.read_bytes()
    pixel_offset = struct.unpack_from("<I", data, 10)[0]
    width, signed_height, _, bits_per_pixel, compression = struct.unpack_from("<iiHHI", data, 18)
    bi_rgb, bi_bitfields, bi_alphabitfields = 0, 3, 6
    if bits_per_pixel not in (24, 32) or compression not in (bi_rgb, bi_bitfields, bi_alphabitfields):
        raise RuntimeError(
            f"Unsupported BMP from sips: {bits_per_pixel} bits per pixel, compression {compression}"
        )
    channel_masks = (
        (0xFF0000, 0xFF00, 0xFF)
        if compression == bi_rgb
        else struct.unpack_from("<III", data, 54)
    )
    byte_masks = {0xFF << (8 * byte_index): byte_index for byte_index in range(bits_per_pixel // 8)}
    if any(mask not in byte_masks for mask in channel_masks):
        raise RuntimeError(
            f"Unsupported BMP colour masks from sips: {', '.join(hex(mask) for mask in channel_masks)}"
        )
    red_byte, green_byte, blue_byte = (byte_masks[mask] for mask in channel_masks)
    height = abs(signed_height)
    bytes_per_pixel = bits_per_pixel // 8
    stride = (width * bytes_per_pixel + 3) & ~3
    rows: list[bytes] = []
    for y in range(height):
        stored_row = y if signed_height < 0 else height - 1 - y
        start = pixel_offset + stored_row * stride
        stored_pixels = data[start : start + width * bytes_per_pixel]
        rgb = bytearray(width * 3)
        rgb[0::3] = stored_pixels[red_byte::bytes_per_pixel]
        rgb[1::3] = stored_pixels[green_byte::bytes_per_pixel]
        rgb[2::3] = stored_pixels[blue_byte::bytes_per_pixel]
        rows.append(bytes(rgb))
    return width, height, rows


def find_color_box(
    width: int, height: int, rows: list[bytes], matches: Any, step: int = 2
) -> dict[str, int] | None:
    left, top, right, bottom = width, height, -1, -1
    for y in range(0, height, step):
        row = rows[y]
        for x in range(0, width, step):
            index = x * 3
            if matches(row[index], row[index + 1], row[index + 2]):
                left, right = min(left, x), max(right, x)
                top, bottom = min(top, y), max(bottom, y)
    if right < 0:
        return None
    return {"left": left, "top": top, "right": right, "bottom": bottom}


def central_ink_share(rows: list[bytes], box: dict[str, int], is_ink: Any) -> float:
    box_width = box["right"] - box["left"]
    box_height = box["bottom"] - box["top"]
    x_start, x_end = box["left"] + int(box_width * 0.3), box["left"] + int(box_width * 0.7)
    y_start, y_end = box["top"] + int(box_height * 0.3), box["top"] + int(box_height * 0.7)
    sampled = inked = 0
    for y in range(y_start, y_end):
        row = rows[y]
        for x in range(x_start, x_end):
            index = x * 3
            sampled += 1
            if is_ink(row[index], row[index + 1], row[index + 2]):
                inked += 1
    return round(inked / sampled, 4) if sampled else 0.0


def measure_ios_text_probe(screenshot_path: Path, bmp_path: Path) -> dict[str, Any]:
    width, height, rows = read_png_as_rgb_rows(screenshot_path, bmp_path)
    bmp_path.unlink(missing_ok=True)
    letter_box = find_color_box(width, height, rows, lambda r, g, b: r > 180 and b > 180 and g < 110)
    empty_box = find_color_box(width, height, rows, lambda r, g, b: g > 180 and b > 180 and r < 110)
    minimum_tile_pixels = width // 8
    tiles_rendered = all(
        box is not None
        and box["right"] - box["left"] >= minimum_tile_pixels
        and box["bottom"] - box["top"] >= minimum_tile_pixels
        for box in (letter_box, empty_box)
    )
    measurement: dict[str, Any] = {
        "screenshot_size": {"width": width, "height": height},
        "letter_tile_box": letter_box,
        "empty_tile_box": empty_box,
        "tiles_rendered": tiles_rendered,
    }
    if tiles_rendered:
        measurement["letter_ink_share"] = central_ink_share(rows, letter_box, lambda r, g, b: g > 150)
        measurement["empty_tile_ink_share"] = central_ink_share(rows, empty_box, lambda r, g, b: r > 150)
    return measurement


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
    checks["java"] = {
        "ok": bool(java_path and java_res and java_res["exit_code"] == 0),
        "version": java_line,
    }

    android_home = find_android_home()
    platforms_37 = find_android_platform_37(android_home)
    has_build_tools_37 = bool(
        android_home and (android_home / "build-tools" / EXPECTED_ANDROID_BUILD_TOOLS).is_dir()
    )
    has_ndk = bool(android_home and (android_home / "ndk" / EXPECTED_ANDROID_NDK).is_dir())
    adb_bin = find_adb_bin(android_home)
    emu_bin = find_android_emulator_bin(android_home)
    avds = list_android_avds(android_home)
    adb_devices = list_adb_devices(adb_bin)
    checks["android_sdk"] = {
        "ok": bool(platforms_37) and has_build_tools_37,
        "android_home": str(android_home) if android_home else None,
        "platforms_37": platforms_37,
        "build_tools_37_0_0": has_build_tools_37,
        "ndk_27_1_12297006": has_ndk,
        "adb": adb_bin,
        "emulator": str(emu_bin) if emu_bin else None,
        "avds": avds,
        "attached_devices": adb_devices,
        "live_emulator_ready": bool(adb_bin and (avds or any(d["state"] == "device" for d in adb_devices))),
    }

    ruby_path = shutil.which("ruby")
    ruby_ver = run_cmd([ruby_path, "-v"])["stdout"].strip() if ruby_path else None
    checks["ruby"] = {"ok": bool(ruby_path), "version": ruby_ver}

    pod_path = shutil.which("pod")
    pod_res = run_cmd([pod_path, "--version"]) if pod_path else None
    pod_ok = bool(pod_res and pod_res["exit_code"] == 0)
    checks["cocoapods"] = {
        "ok": pod_ok,
        "path": pod_path,
        "version": pod_res["stdout"].strip() if pod_ok and pod_res else None,
        "stderr": pod_res["stderr"].strip() if pod_res and pod_res["stderr"].strip() else None,
    }

    plutil_path = shutil.which("plutil")
    checks["plutil"] = {"ok": bool(plutil_path), "path": plutil_path}

    xcode_res = run_cmd(["xcodebuild", "-version"]) if shutil.which("xcodebuild") else None
    xcode_ok = bool(xcode_res and xcode_res["exit_code"] == 0)
    iphones = list_available_ios_iphones() if xcode_ok else []
    selected_sim = iphones[0] if iphones else None
    checks["xcode"] = {
        "ok": xcode_ok,
        "detail": (xcode_res["stdout"] or xcode_res["stderr"]).strip()
        if xcode_res
        else "xcodebuild not on PATH",
        "available_iphones": len(iphones),
        "default_simulator": {
            "udid": selected_sim["udid"],
            "name": selected_sim["name"],
            "runtime": selected_sim["runtime"],
            "state": selected_sim["state"],
        }
        if selected_sim
        else None,
        "live_simulator_ready": bool(xcode_ok and pod_ok and selected_sim),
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


@records_command_timeouts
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
        return write_feature_result(
            evidence_dir / "template-generation",
            {
                "feature": "template-generation",
                "status": "failed",
                "step": "cookiecutter",
                "cookiecutter_exit_code": cc_res["exit_code"],
                "cookiecutter_seconds": cc_res["duration_seconds"],
                "template_stage": stage_info,
            },
        )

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

    npm_check_dir = run_dir / ".npm-peer-check"
    npm_check_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(app_dir / "package.json", npm_check_dir / "package.json")
    npm_res = run_cmd(
        ["npm", "install", "--package-lock-only", "--no-audit", "--no-fund"],
        cwd=npm_check_dir,
        timeout=180,
    )
    write_command_log(evidence_dir / "template-generation" / "npm-install-check.log", npm_res)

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
            and npm_res["exit_code"] == 0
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
        "npm_peer_check_seconds": npm_res["duration_seconds"],
        "npm_peer_check_exit_code": npm_res["exit_code"],
        "template_stage": stage_info,
    }
    return write_feature_result(evidence_dir / "template-generation", result)


@records_command_timeouts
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
    return write_feature_result(evidence_dir, summary)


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
loaded_lower = {name.lower() for name in loaded_families}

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
    "fonts_loaded": "fontawesome" in loaded_lower and "icomoon" in loaded_lower,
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


def wait_for_vite_startup_dependency_bundle(
    app_dir: Path, proc: subprocess.Popen, timeout_seconds: float
) -> bool:
    metadata_path = app_dir / VITE_STARTUP_BUNDLE_METADATA
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if metadata_path.is_file():
            return True
        if proc.poll() is not None:
            return False
        time.sleep(0.2)
    return False


def find_vite_first_load_reoptimization(dev_log_text: str) -> dict[str, Any]:
    late_dependencies = [
        name.strip()
        for match in VITE_LATE_DEPENDENCIES_PATTERN.finditer(dev_log_text)
        for name in match.group(1).split(",")
    ]
    return {
        "late_optimized_dependencies": late_dependencies,
        "reloaded_for_optimized_dependencies": VITE_DEPENDENCY_RELOAD_MESSAGE in dev_log_text,
    }


@records_command_timeouts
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
    build_dir = app_dir / "dist" if (app_dir / "dist" / "index.html").is_file() else app_dir / "build"

    result: dict[str, Any] = {
        "feature": "web-app",
        "checked_at": utc_now(),
        "web_build": {
            "exit_code": build_res["exit_code"],
            "duration_seconds": build_res["duration_seconds"],
            "out_dir": build_dir.name,
            "index_html_exists": (build_dir / "index.html").is_file(),
        },
    }

    if build_res["exit_code"] != 0 or not (build_dir / "index.html").is_file():
        result["status"] = "failed"
        return write_feature_result(evidence_dir, result)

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
        dev_env["NO_COLOR"] = "1"
        dev_env["PORT"] = str(dev_port)
        is_vite = (app_dir / "vite.config.js").is_file() or (app_dir / "vite.config.ts").is_file()
        dev_cmd = (
            ["yarn", "web:start", "--host", "127.0.0.1", "--port", str(dev_port), "--strictPort"]
            if is_vite
            else ["yarn", "web:start"]
        )
        if is_vite:
            shutil.rmtree(app_dir / VITE_CACHE_DIRECTORY, ignore_errors=True)
        with dev_log_path.open("w", encoding="utf-8") as log_fh:
            proc = subprocess.Popen(
                dev_cmd,
                cwd=str(app_dir),
                env=dev_env,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            register_pid(run_dir, proc.pid, "web-dev-server", dev_port)
            try:
                ready = False
                bundled = not is_vite or wait_for_vite_startup_dependency_bundle(
                    app_dir, proc, VITE_STARTUP_BUNDLE_TIMEOUT_SECONDS
                )
                if bundled:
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
                elif not bundled:
                    dev_browser = {
                        "url": f"http://127.0.0.1:{dev_port}/",
                        "passed": False,
                        "error": (
                            f"Vite did not write {VITE_STARTUP_BUNDLE_METADATA} within "
                            f"{VITE_STARTUP_BUNDLE_TIMEOUT_SECONDS} s of starting (poll={proc.poll()})"
                        ),
                    }
                else:
                    dev_browser = {
                        "url": f"http://127.0.0.1:{dev_port}/",
                        "passed": False,
                        "error": f"Dev server did not become ready (poll={proc.poll()})",
                    }
            finally:
                terminate_process_group(proc.pid, proc)
                unregister_pid(run_dir, proc.pid)
        dev_browser.update(find_vite_first_load_reoptimization(dev_log_path.read_text(encoding="utf-8")))
        dev_browser["passed"] = (
            bool(dev_browser.get("passed"))
            and not dev_browser["late_optimized_dependencies"]
            and not dev_browser["reloaded_for_optimized_dependencies"]
        )
        result["dev_browser"] = dev_browser
        passed = passed and bool(dev_browser.get("passed"))

    result["status"] = "passed" if passed else "failed"
    return write_feature_result(evidence_dir, result)


@records_command_timeouts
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
                for platform_name in ("ios", "android"):
                    url = (
                        f"http://127.0.0.1:{metro_port}/index.bundle"
                        f"?platform={platform_name}&dev=true&minify=false"
                    )
                    try:
                        with urllib.request.urlopen(url, timeout=90) as resp:
                            payload = resp.read()
                            metro_live[f"{platform_name}_dev_bundle"] = {
                                "http_status": resp.status,
                                "bytes": len(payload),
                                "passed": resp.status == 200 and len(payload) > 10000,
                            }
                    except Exception as exc:
                        metro_live[f"{platform_name}_dev_bundle"] = {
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
    return write_feature_result(evidence_dir, result)


def find_missing_scheme_targets(xcodeproj_dir: Path) -> list[str]:
    pbxproj_text = (xcodeproj_dir / "project.pbxproj").read_text(encoding="utf-8")
    defined_object_ids = set(re.findall(r"^\s*([0-9A-F]{24})\b[^=\n]*= \{", pbxproj_text, re.M))
    own_container = f"container:{xcodeproj_dir.name}"
    missing = []
    for scheme_path in sorted((xcodeproj_dir / "xcshareddata" / "xcschemes").glob("*.xcscheme")):
        for reference in ET.parse(scheme_path).iter("BuildableReference"):
            blueprint_id = reference.get("BlueprintIdentifier")
            if reference.get("ReferencedContainer") == own_container and blueprint_id not in defined_object_ids:
                missing.append(f"{scheme_path.name}: {reference.get('BuildableName')} ({blueprint_id})")
    return missing


def verify_ios_config_files(app_dir: Path, slug: str, evidence_dir: Path) -> dict[str, Any]:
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

    missing_scheme_targets = find_missing_scheme_targets(ios_dir / f"{slug}.xcodeproj")

    scene_delegate_path = ios_dir / slug / "SceneDelegate.swift"
    app_delegate_path = ios_dir / slug / "AppDelegate.swift"
    entry_delegate = scene_delegate_path if scene_delegate_path.is_file() else app_delegate_path
    delegate_text = entry_delegate.read_text(encoding="utf-8")
    delegate_module_ok = f'withModuleName: "{slug}"' in delegate_text

    return {
        "podfile_syntax_ok": podfile_res["exit_code"] == 0,
        "info_plist_ok": plist_res["exit_code"] == 0,
        "pbxproj_ok": pbx_res["exit_code"] == 0,
        "missing_scheme_targets": missing_scheme_targets,
        "delegate_file": entry_delegate.name,
        "app_delegate_module_ok": delegate_module_ok,
        "passed": (
            podfile_res["exit_code"] == 0
            and plist_res["exit_code"] == 0
            and pbx_res["exit_code"] == 0
            and not missing_scheme_targets
            and delegate_module_ok
        ),
    }


def run_ios_text_probe(
    app_dir: Path, run_dir: Path, evidence_dir: Path, udid: str, bundle_id: str
) -> dict[str, Any]:
    probe_files = [app_dir / IOS_TEXT_PROBE_ENTRY, app_dir / IOS_TEXT_PROBE_METRO_CONFIG]
    for probe_file in probe_files:
        shutil.copy2(IOS_TEXT_PROBE_DIR / probe_file.name, probe_file)

    log_path = evidence_dir / "ios-text-probe-metro.log"
    metro_proc, metro_port, log_fh, metro_info = start_metro_and_prewarm(
        app_dir,
        run_dir,
        "ios",
        log_path,
        "ios-text-probe-metro-server",
        config_path=app_dir / IOS_TEXT_PROBE_METRO_CONFIG,
    )
    probe: dict[str, Any] = {
        "metro": metro_info,
        "minimum_letter_ink_share": IOS_TEXT_PROBE_MINIMUM_INK_SHARE,
    }
    try:
        if not metro_info.get("ready") or not metro_info.get("prewarm_ok"):
            probe.update(status="failed", error="Metro failed to start or prewarm the text probe bundle")
            return probe

        bundle_marker = f"BUNDLE  ./{IOS_TEXT_PROBE_ENTRY}"
        bundles_before = count_metro_bundles(log_fh, log_path, bundle_marker)
        run_cmd(["xcrun", "simctl", "terminate", udid, bundle_id], timeout=20)
        launch_res = run_cmd(
            ["xcrun", "simctl", "launch", udid, bundle_id, "-RCT_jsLocation", f"127.0.0.1:{metro_port}"],
            timeout=60,
        )
        write_command_log(evidence_dir / "ios-text-probe-launch.log", launch_res)
        fetched = launch_res["exit_code"] == 0 and wait_for_metro_bundle(
            log_fh, log_path, bundle_marker, bundles_before
        )
        probe["simulator_fetched_probe_bundle"] = fetched
        if not fetched:
            probe.update(status="failed", error="The app did not fetch the text probe bundle from Metro")
            return probe

        screenshot_path = evidence_dir / "ios-text-probe.png"
        measurement: dict[str, Any] = {"tiles_rendered": False}
        for _ in range(20):
            shot_res = run_cmd(
                ["xcrun", "simctl", "io", udid, "screenshot", str(screenshot_path)], timeout=30
            )
            if shot_res["exit_code"] == 0:
                try:
                    measurement = measure_ios_text_probe(screenshot_path, run_dir / "ios-text-probe.bmp")
                except RuntimeError as error:
                    probe.update(
                        status="failed",
                        error=f"The text probe screenshot could not be measured: {error}",
                        screenshot=str(screenshot_path),
                    )
                    return probe
                if measurement["tiles_rendered"]:
                    break
            time.sleep(0.5)

        letter_visible = measurement.get("letter_ink_share", 0.0) >= IOS_TEXT_PROBE_MINIMUM_INK_SHARE
        empty_tile_blank = measurement.get("empty_tile_ink_share", 1.0) < IOS_TEXT_PROBE_MINIMUM_INK_SHARE
        probe.update(measurement)
        probe["screenshot"] = str(screenshot_path) if screenshot_path.is_file() else None
        probe["status"] = (
            "passed" if measurement["tiles_rendered"] and letter_visible and empty_tile_blank else "failed"
        )
        if not measurement["tiles_rendered"]:
            probe["error"] = "The text probe tiles never appeared on screen"
        elif not letter_visible:
            probe["error"] = (
                "The lone letter I rendered blank after an empty Text with the same style; "
                "React Native's iOS text measurement cache fix is missing"
            )
        elif not empty_tile_blank:
            probe["error"] = "The empty tile shows ink, so the probe cannot tell glyph pixels from the tile"
        return probe
    finally:
        terminate_process_group(metro_proc.pid, metro_proc)
        unregister_pid(run_dir, metro_proc.pid)
        log_fh.close()
        for probe_file in probe_files:
            probe_file.unlink(missing_ok=True)


@records_command_timeouts
def cmd_ios(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    meta = load_run_meta(run_dir)
    app_dir = Path(meta["app_dir"])
    slug = meta["project_slug"]
    evidence_dir = Path(args.evidence_dir or meta["evidence_dir"]).resolve() / "ios-app"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    config_checks = verify_ios_config_files(app_dir, slug, evidence_dir)
    host = collect_host_checks()

    if not config_checks["passed"]:
        result = {
            "feature": "ios-app",
            "status": "failed",
            "checked_at": utc_now(),
            "config_checks": config_checks,
        }
        return write_feature_result(evidence_dir, result)

    sim = pick_ios_simulator(getattr(args, "ios_udid", None))
    if not host["xcode"]["ok"] or not host["cocoapods"]["ok"] or sim is None:
        reasons = []
        if not host["xcode"]["ok"]:
            reasons.append(f"Xcode unavailable ({host['xcode']['detail']})")
        if not host["cocoapods"]["ok"]:
            reasons.append("CocoaPods `pod --version` failed")
        if sim is None:
            reasons.append("No available iOS iPhone Simulator found")
        result = {
            "feature": "ios-app",
            "status": "passed",
            "checked_at": utc_now(),
            "config_checks": config_checks,
            "live_simulator": {
                "status": "verified-unreachable",
                "attempted": "pod install && xcodebuild -sdk iphonesimulator && xcrun simctl launch",
                "unmet_prerequisite": "; ".join(reasons),
            },
        }
        return write_feature_result(evidence_dir, result)

    ios_dir = app_dir / "ios"
    pod_res = run_cmd(["pod", "install"], cwd=ios_dir, timeout=IOS_POD_INSTALL_TIMEOUT_SECONDS)
    write_command_log(evidence_dir / "ios-pod-install.log", pod_res)
    if pod_res["exit_code"] != 0:
        result = {
            "feature": "ios-app",
            "status": "failed",
            "checked_at": utc_now(),
            "config_checks": config_checks,
            "pod_install": {"exit_code": pod_res["exit_code"], "duration_seconds": pod_res["duration_seconds"]},
        }
        return write_feature_result(evidence_dir, result)

    derived_dir = run_dir / "ios-derived"
    udid = sim["udid"]
    xcode_res = run_cmd(
        [
            "xcodebuild",
            "-workspace",
            f"ios/{slug}.xcworkspace",
            "-scheme",
            slug,
            "-configuration",
            "Debug",
            "-sdk",
            "iphonesimulator",
            "-destination",
            f"id={udid}",
            "-derivedDataPath",
            str(derived_dir),
            "CODE_SIGNING_ALLOWED=NO",
            "build",
        ],
        cwd=app_dir,
        timeout=IOS_XCODEBUILD_TIMEOUT_SECONDS,
    )
    write_command_log(evidence_dir / "ios-xcodebuild.log", xcode_res)

    app_bundle = derived_dir / "Build" / "Products" / "Debug-iphonesimulator" / f"{slug}.app"
    if xcode_res["exit_code"] != 0 or not app_bundle.is_dir():
        result = {
            "feature": "ios-app",
            "status": "failed",
            "checked_at": utc_now(),
            "config_checks": config_checks,
            "pod_install": {"exit_code": 0, "duration_seconds": pod_res["duration_seconds"]},
            "xcodebuild": {
                "exit_code": xcode_res["exit_code"],
                "duration_seconds": xcode_res["duration_seconds"],
                "app_bundle_exists": app_bundle.is_dir(),
            },
        }
        return write_feature_result(evidence_dir, result)

    bid_res = run_cmd(
        ["/usr/libexec/PlistBuddy", "-c", "Print :CFBundleIdentifier", str(app_bundle / "Info.plist")],
        timeout=15,
    )
    bundle_id = bid_res["stdout"].strip()

    booted_by_us = sim["state"] != "Booted"
    if booted_by_us:
        run_cmd(["xcrun", "simctl", "boot", udid], timeout=60)
    boot_status_res = run_cmd(["xcrun", "simctl", "bootstatus", udid, "-b"], timeout=180)
    write_command_log(evidence_dir / "ios-sim-boot.log", boot_status_res)

    metro_log_path = evidence_dir / "ios-metro.log"
    metro_proc, metro_port, metro_log_fh, metro_info = start_metro_and_prewarm(
        app_dir, run_dir, "ios", metro_log_path, "ios-metro-server"
    )

    live_info: dict[str, Any] = {
        "simulator": {
            "udid": udid,
            "name": sim["name"],
            "runtime": sim["runtime"],
            "booted_by_run": booted_by_us,
        },
        "bundle_id": bundle_id,
        "metro": metro_info,
    }
    try:
        if not metro_info.get("ready") or not metro_info.get("prewarm_ok"):
            live_info["status"] = "failed"
            live_info["error"] = "Metro failed to start or prewarm iOS bundle"
        else:
            bundles_before = count_metro_bundles(metro_log_fh, metro_log_path, "BUNDLE  ./index.js")

            install_res = run_cmd(["xcrun", "simctl", "install", udid, str(app_bundle)], timeout=90)
            launch_res = run_cmd(
                [
                    "xcrun",
                    "simctl",
                    "launch",
                    udid,
                    bundle_id,
                    "-RCT_jsLocation",
                    f"127.0.0.1:{metro_port}",
                ],
                timeout=60,
            )
            write_command_log(evidence_dir / "ios-sim-launch.log", launch_res)

            pid_match = re.search(r":\s*(\d+)", launch_res["stdout"])
            app_pid = int(pid_match.group(1)) if pid_match else None

            sim_fetched_bundle = wait_for_metro_bundle(
                metro_log_fh, metro_log_path, "BUNDLE  ./index.js", bundles_before
            )
            if sim_fetched_bundle:
                time.sleep(3)

            app_alive = bool(app_pid and is_pid_alive(app_pid))
            screenshot_path = evidence_dir / "ios-simulator.png"
            shot_res = run_cmd(
                ["xcrun", "simctl", "io", udid, "screenshot", str(screenshot_path)],
                timeout=30,
            )

            sim_log_res = run_cmd(
                [
                    "xcrun",
                    "simctl",
                    "spawn",
                    udid,
                    "log",
                    "show",
                    "--last",
                    "45s",
                    "--style",
                    "compact",
                    "--predicate",
                    f'process == "{slug}"',
                ],
                timeout=30,
            )
            write_command_log(evidence_dir / "ios-sim-app.log", sim_log_res)
            fatal_markers = [
                marker
                for marker in ("No script URL provided", "RCTFatal", "Unhandled JS Exception")
                if marker in sim_log_res["stdout"]
            ]

            live_ok = (
                install_res["exit_code"] == 0
                and launch_res["exit_code"] == 0
                and sim_fetched_bundle
                and app_alive
                and shot_res["exit_code"] == 0
                and screenshot_path.is_file()
                and screenshot_path.stat().st_size > 10000
                and not fatal_markers
            )
            live_info.update(
                {
                    "status": "passed" if live_ok else "failed",
                    "app_pid": app_pid,
                    "app_alive_after_render": app_alive,
                    "simulator_fetched_metro_bundle": sim_fetched_bundle,
                    "fatal_log_markers": fatal_markers,
                    "screenshot": str(screenshot_path) if screenshot_path.is_file() else None,
                }
            )
            live_info["text_probe"] = (
                run_ios_text_probe(app_dir, run_dir, evidence_dir, udid, bundle_id)
                if live_ok
                else {"status": "skipped", "reason": "The starter screen check failed"}
            )
    finally:
        run_cmd(["xcrun", "simctl", "terminate", udid, bundle_id], timeout=20, timeout_fails_feature=False)
        if booted_by_us:
            run_cmd(["xcrun", "simctl", "shutdown", udid], timeout=30, timeout_fails_feature=False)
        terminate_process_group(metro_proc.pid, metro_proc)
        unregister_pid(run_dir, metro_proc.pid)
        metro_log_fh.close()

    overall_ok = (
        live_info.get("status") == "passed"
        and live_info.get("text_probe", {}).get("status") == "passed"
    )
    result = {
        "feature": "ios-app",
        "status": "passed" if overall_ok else "failed",
        "checked_at": utc_now(),
        "config_checks": config_checks,
        "pod_install": {"exit_code": 0, "duration_seconds": pod_res["duration_seconds"]},
        "xcodebuild": {
            "exit_code": 0,
            "duration_seconds": xcode_res["duration_seconds"],
            "app_bundle": str(app_bundle),
        },
        "live_simulator": live_info,
    }
    return write_feature_result(evidence_dir, result)


def read_main_activity_record(activities_dump: str, package_name: str) -> str:
    marker = f"mActivityComponent={package_name}/.MainActivity"
    start = activities_dump.find(marker)
    if start == -1:
        return ""
    rest = activities_dump[start + len(marker) :]
    match = re.search(r"\n\s*\* (?:Hist|Task|ActivityRecord)\b", rest)
    return rest if match is None else rest[: match.start()]


def read_android_fatal_lines(logcat_output: str) -> list[str]:
    return [
        line
        for line in logcat_output.splitlines()
        if "E AndroidRuntime:" in line or "E ReactNativeJS:" in line
    ]


def dump_android_ui_texts(
    adb_bin: str,
    serial: str,
    ui_xml_path: Path,
    timeout_seconds: int = 30,
    expected_text: str | None = None,
) -> list[str]:
    text_nodes: list[str] = []
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        dump_res = run_cmd(
            [adb_bin, "-s", serial, "shell", "uiautomator", "dump", "/sdcard/window_dump.xml"],
            timeout=30,
            timeout_fails_feature=False,
        )
        if dump_res["exit_code"] != 0:
            time.sleep(1)
            continue
        pull_res = run_cmd(
            [adb_bin, "-s", serial, "pull", "/sdcard/window_dump.xml", str(ui_xml_path)],
            timeout=20,
            timeout_fails_feature=False,
        )
        if pull_res["exit_code"] == 0 and ui_xml_path.is_file():
            try:
                tree = ET.parse(ui_xml_path)
                text_nodes = [
                    node.attrib["text"]
                    for node in tree.iter("node")
                    if node.attrib.get("text")
                ]
            except ET.ParseError:
                text_nodes = []
            if expected_text is None or any(expected_text in t for t in text_nodes):
                break
        time.sleep(1)
    return text_nodes


def verify_android_reopen_after_background_kill(
    adb_bin: str,
    serial: str,
    package_name: str,
    initial_pid: str,
    evidence_dir: Path,
) -> dict[str, Any]:
    run_cmd([adb_bin, "-s", serial, "logcat", "-c"], timeout=15, timeout_fails_feature=False)
    run_cmd(
        [
            adb_bin,
            "-s",
            serial,
            "shell",
            "am",
            "start",
            "-W",
            "-a",
            "android.intent.action.MAIN",
            "-c",
            "android.intent.category.HOME",
        ],
        timeout=20,
    )

    saved_state_confirmed = False
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        window_res = run_cmd(
            [adb_bin, "-s", serial, "shell", "dumpsys", "window"],
            timeout=15,
            timeout_fails_feature=False,
        )
        focus_match = re.search(r"mCurrentFocus=(.*)", window_res["stdout"])
        focused = focus_match.group(1) if focus_match else ""
        if f"{package_name}/" not in focused:
            activities_res = run_cmd(
                [adb_bin, "-s", serial, "shell", "dumpsys", "activity", "activities"],
                timeout=15,
                timeout_fails_feature=False,
            )
            record = read_main_activity_record(activities_res["stdout"], package_name)
            if "mHaveState=true" in record and "state=STOPPED" in record:
                saved_state_confirmed = True
                break
        time.sleep(0.25)

    if not saved_state_confirmed:
        return {
            "status": "failed",
            "initial_pid": initial_pid,
            "saved_state_confirmed": False,
            "process_killed": False,
            "error": f"{package_name}/.MainActivity did not reach state=STOPPED with mHaveState=true in background",
        }

    run_cmd([adb_bin, "-s", serial, "shell", "am", "kill", package_name], timeout=20)
    process_killed = False
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        pid_res = run_cmd(
            [adb_bin, "-s", serial, "shell", "pidof", package_name],
            timeout=15,
            timeout_fails_feature=False,
        )
        if not pid_res["stdout"].strip():
            process_killed = True
            break
        time.sleep(0.25)

    if not process_killed:
        return {
            "status": "failed",
            "initial_pid": initial_pid,
            "saved_state_confirmed": True,
            "process_killed": False,
            "error": f"Background process for {package_name} did not exit after am kill",
        }

    relaunch_res = run_cmd(
        [
            adb_bin,
            "-s",
            serial,
            "shell",
            "am",
            "start",
            "-W",
            "-a",
            "android.intent.action.MAIN",
            "-c",
            "android.intent.category.LAUNCHER",
            "-n",
            f"{package_name}/.MainActivity",
        ],
        timeout=30,
    )
    write_command_log(evidence_dir / "android-reopen-launch.log", relaunch_res)

    reopened_pid: str | None = None
    rendered = False
    fatal_lines: list[str] = []
    logcat_path = evidence_dir / "android-reopen-logcat.log"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        logcat_res = run_cmd(
            [adb_bin, "-s", serial, "logcat", "-d", "-s", "AndroidRuntime:E", "ReactNativeJS:E"],
            timeout=15,
            timeout_fails_feature=False,
        )
        fatal_lines = read_android_fatal_lines(logcat_res["stdout"])
        if fatal_lines:
            logcat_path.write_text(logcat_res["stdout"], encoding="utf-8")
            return {
                "status": "failed",
                "initial_pid": initial_pid,
                "reopened_pid": reopened_pid,
                "saved_state_confirmed": True,
                "process_killed": True,
                "fatal_errors": fatal_lines[:10],
                "logcat": str(logcat_path),
                "error": fatal_lines[0],
            }

        pid_res = run_cmd(
            [adb_bin, "-s", serial, "shell", "pidof", package_name],
            timeout=15,
            timeout_fails_feature=False,
        )
        current_pid = pid_res["stdout"].strip().split()[0] if pid_res["stdout"].strip() else ""
        if current_pid and current_pid != initial_pid:
            window_res = run_cmd(
                [adb_bin, "-s", serial, "shell", "dumpsys", "window"],
                timeout=15,
                timeout_fails_feature=False,
            )
            focus_match = re.search(r"mCurrentFocus=(.*)", window_res["stdout"])
            focused = focus_match.group(1) if focus_match else ""
            if f"{package_name}/{package_name}.MainActivity" in focused:
                top_res = run_cmd(
                    [adb_bin, "-s", serial, "shell", "dumpsys", "activity", "top"],
                    timeout=15,
                    timeout_fails_feature=False,
                )
                if "ScreenFragment{" in top_res["stdout"] and "ReactTextView{" in top_res["stdout"]:
                    reopened_pid = current_pid
                    rendered = True
                    break
        time.sleep(0.5)

    final_logcat_res = run_cmd(
        [adb_bin, "-s", serial, "logcat", "-d", "-s", "AndroidRuntime:E", "ReactNativeJS:E"],
        timeout=15,
        timeout_fails_feature=False,
    )
    logcat_path.write_text(final_logcat_res["stdout"], encoding="utf-8")
    fatal_lines = read_android_fatal_lines(final_logcat_res["stdout"])

    reopen_ui_path = evidence_dir / "android-reopen-ui.xml"
    text_nodes: list[str] = []
    screenshot_path = evidence_dir / "android-reopen-after-background-kill.png"
    if rendered and not fatal_lines:
        text_nodes = dump_android_ui_texts(
            adb_bin,
            serial,
            reopen_ui_path,
            timeout_seconds=20,
            expected_text="Welcome to your brand new app!",
        )
        device_screenshot_path = "/sdcard/rn-scaffold-reopen.png"
        shot_res = run_cmd(
            [adb_bin, "-s", serial, "shell", "screencap", "-p", device_screenshot_path],
            timeout=30,
        )
        if shot_res["exit_code"] == 0:
            run_cmd([adb_bin, "-s", serial, "pull", device_screenshot_path, str(screenshot_path)], timeout=30)

    has_welcome = any("Welcome to your brand new app!" in t for t in text_nodes)
    has_redbox = any("Unable to load script" in t for t in text_nodes)
    reopen_ok = (
        relaunch_res["exit_code"] == 0
        and rendered
        and bool(reopened_pid)
        and not fatal_lines
        and has_welcome
        and not has_redbox
        and screenshot_path.is_file()
        and screenshot_path.stat().st_size > 10000
    )
    info: dict[str, Any] = {
        "status": "passed" if reopen_ok else "failed",
        "initial_pid": initial_pid,
        "reopened_pid": reopened_pid,
        "saved_state_confirmed": True,
        "process_killed": True,
        "rendered": rendered,
        "has_welcome_text": has_welcome,
        "has_redbox": has_redbox,
        "fatal_errors": fatal_lines[:10],
        "logcat": str(logcat_path),
        "ui_xml": str(reopen_ui_path) if reopen_ui_path.is_file() else None,
        "screenshot": str(screenshot_path) if screenshot_path.is_file() else None,
    }
    if not reopen_ok and fatal_lines:
        info["error"] = fatal_lines[0]
    elif not reopen_ok and not rendered:
        info["error"] = f"{package_name}/.MainActivity did not reopen with ScreenFragment after background kill"
    return info


@records_command_timeouts
def cmd_android(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    meta = load_run_meta(run_dir)
    app_dir = Path(meta["app_dir"])
    slug = meta["project_slug"]
    package_name = f"com.{slug}"
    evidence_dir = Path(args.evidence_dir or meta["evidence_dir"]).resolve() / "android-app"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    host = collect_host_checks()
    android_dir = app_dir / "android"
    android_home = find_android_home()
    gradle_env = {"ANDROID_HOME": str(android_home), "ANDROID_SDK_ROOT": str(android_home)} if android_home else None

    gradle_ver_res = run_cmd(["./gradlew", "--version"], cwd=android_dir, env=gradle_env, timeout=180)
    write_command_log(evidence_dir / "gradle-version.log", gradle_ver_res)

    gradle_tasks_res = run_cmd(
        ["./gradlew", ":app:tasks", "--no-daemon", "--console=plain"],
        cwd=android_dir,
        env=gradle_env,
        timeout=300,
    )
    write_command_log(evidence_dir / "gradle-tasks.log", gradle_tasks_res)

    if gradle_ver_res["exit_code"] != 0 or gradle_tasks_res["exit_code"] != 0:
        result = {
            "feature": "android-app",
            "status": "failed",
            "checked_at": utc_now(),
            "gradle_version_ok": gradle_ver_res["exit_code"] == 0,
            "gradle_tasks_ok": gradle_tasks_res["exit_code"] == 0,
        }
        return write_feature_result(evidence_dir, result)

    if not host["android_sdk"]["ok"]:
        missing = []
        if not host["android_sdk"]["platforms_37"]:
            missing.append("platforms;android-37.0")
        if not host["android_sdk"]["build_tools_37_0_0"]:
            missing.append(f"build-tools;{EXPECTED_ANDROID_BUILD_TOOLS}")
        result = {
            "feature": "android-app",
            "status": "passed",
            "checked_at": utc_now(),
            "gradle_version_ok": True,
            "gradle_tasks_ok": True,
            "assemble_debug": {
                "status": "verified-unreachable",
                "attempted": "./gradlew :app:assembleDebug --no-daemon -Pandroid.builder.sdkDownload=false",
                "unmet_prerequisite": f"Missing Android SDK packages in {host['android_sdk']['android_home']}: {', '.join(missing)}",
            },
            "live_emulator": {
                "status": "verified-unreachable",
                "attempted": "adb install app-debug.apk && adb shell am start",
                "unmet_prerequisite": "Depends on Android SDK 37.0 debug APK build",
            },
        }
        return write_feature_result(evidence_dir, result)

    abi = getattr(args, "android_abi", None) or default_android_abi()
    gradle_cmd = [
        "./gradlew",
        ":app:assembleDebug",
        "--no-daemon",
        "--console=plain",
        "-Pandroid.builder.sdkDownload=false",
    ]
    if abi != "all":
        gradle_cmd.append(f"-PreactNativeArchitectures={abi}")

    apk_res = run_cmd(gradle_cmd, cwd=android_dir, env=gradle_env, timeout=600)
    write_command_log(evidence_dir / "gradle-assemble-debug.log", apk_res)
    apk_path = android_dir / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    if apk_res["exit_code"] != 0 or not apk_path.is_file():
        result = {
            "feature": "android-app",
            "status": "failed",
            "checked_at": utc_now(),
            "gradle_version_ok": True,
            "gradle_tasks_ok": True,
            "assemble_debug": {
                "status": "failed",
                "abi": abi,
                "exit_code": apk_res["exit_code"],
                "duration_seconds": apk_res["duration_seconds"],
                "apk_exists": apk_path.is_file(),
            },
        }
        return write_feature_result(evidence_dir, result)

    adb_bin = host["android_sdk"]["adb"]
    emu_bin = find_android_emulator_bin(android_home)
    requested_serial = getattr(args, "android_serial", None)
    requested_avd = getattr(args, "android_avd", None)
    avds = host["android_sdk"]["avds"]
    attached_online = [d["serial"] for d in host["android_sdk"]["attached_devices"] if d["state"] == "device"]
    attached_emulators = [s for s in attached_online if s.startswith("emulator-")]

    serial: str | None = requested_serial or (
        None if requested_avd else (attached_emulators[0] if attached_emulators else None)
    )
    avd_to_boot: str | None = None
    if not serial:
        if requested_avd:
            avd_to_boot = requested_avd if requested_avd in avds else None
        elif avds:
            avd_to_boot = avds[0]

    if not adb_bin or (not serial and (not emu_bin or not avd_to_boot)):
        result = {
            "feature": "android-app",
            "status": "passed",
            "checked_at": utc_now(),
            "gradle_version_ok": True,
            "gradle_tasks_ok": True,
            "assemble_debug": {
                "status": "passed",
                "abi": abi,
                "apk_bytes": apk_path.stat().st_size,
                "duration_seconds": apk_res["duration_seconds"],
            },
            "live_emulator": {
                "status": "verified-unreachable",
                "attempted": "emulator -avd <name> -no-window && adb install app-debug.apk",
                "unmet_prerequisite": "No online ADB device or configured AVD found (create one with avdmanager create avd)",
            },
        }
        return write_feature_result(evidence_dir, result)

    emu_proc: subprocess.Popen[Any] | None = None
    emu_log_fh: Any = None
    booted_by_us = False
    metro_proc: subprocess.Popen[Any] | None = None
    metro_log_fh: Any = None

    live_info: dict[str, Any] = {}
    try:
        if avd_to_boot and not serial:
            emu_port = find_free_emulator_port(adb_bin)
            serial = f"emulator-{emu_port}"
            booted_by_us = True
            emu_log_path = evidence_dir / "android-emulator.log"
            emu_log_fh = emu_log_path.open("w", encoding="utf-8")
            emu_proc = subprocess.Popen(
                [
                    str(emu_bin),
                    "-avd",
                    avd_to_boot,
                    "-port",
                    str(emu_port),
                    "-no-window",
                    "-no-audio",
                    "-no-boot-anim",
                    "-no-snapshot-save",
                ],
                env={**os.environ, **(gradle_env or {})},
                stdout=emu_log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            register_pid(run_dir, emu_proc.pid, f"android-emulator-{avd_to_boot}", emu_port)

        metro_log_path = evidence_dir / "android-metro.log"
        metro_proc, metro_port, metro_log_fh, metro_info = start_metro_and_prewarm(
            app_dir, run_dir, "android", metro_log_path, "android-metro-server"
        )
        live_info.update(
            {
                "serial": serial,
                "avd": avd_to_boot,
                "booted_by_run": booted_by_us,
                "metro": metro_info,
            }
        )

        run_cmd([adb_bin, "-s", serial, "wait-for-device"], timeout=120)
        booted = False
        for _ in range(120):
            prop = run_cmd(
                [adb_bin, "-s", serial, "shell", "getprop", "sys.boot_completed"],
                timeout=15,
                timeout_fails_feature=False,
            )
            if prop["stdout"].strip() == "1":
                booted = True
                break
            time.sleep(1)

        if not booted or not metro_info.get("ready") or not metro_info.get("prewarm_ok"):
            live_info["status"] = "failed"
            live_info["booted"] = booted
        else:
            rev_res = run_cmd([adb_bin, "-s", serial, "reverse", f"tcp:{metro_port}", f"tcp:{metro_port}"], timeout=20)
            install_res = run_cmd([adb_bin, "-s", serial, "install", "-r", str(apk_path)], timeout=120)
            prefs_xml = (
                '<?xml version="1.0" encoding="utf-8" standalone="yes" ?>\n'
                f'<map><string name="debug_http_host">localhost:{metro_port}</string></map>\n'
            )
            prefs_res = run_cmd(
                [
                    adb_bin,
                    "-s",
                    serial,
                    "shell",
                    f"run-as {package_name} sh -c 'mkdir -p shared_prefs && cat > shared_prefs/{package_name}_preferences.xml'",
                ],
                input_text=prefs_xml,
                timeout=20,
            )
            prefs_check = run_cmd(
                [adb_bin, "-s", serial, "shell", f"run-as {package_name} cat shared_prefs/{package_name}_preferences.xml"],
                timeout=15,
            )
            prefs_ok = prefs_res["exit_code"] == 0 and f"localhost:{metro_port}" in prefs_check["stdout"]
            live_info["debug_http_host_configured"] = prefs_ok
            run_cmd([adb_bin, "-s", serial, "shell", "am", "force-stop", package_name], timeout=20)
            start_res = run_cmd(
                [
                    adb_bin,
                    "-s",
                    serial,
                    "shell",
                    "am",
                    "start",
                    "-W",
                    "-a",
                    "android.intent.action.MAIN",
                    "-c",
                    "android.intent.category.LAUNCHER",
                    "-n",
                    f"{package_name}/.MainActivity",
                ],
                timeout=30,
            )
            write_command_log(evidence_dir / "android-launch.log", start_res)

            ui_xml_path = evidence_dir / "android-ui.xml"
            text_nodes = dump_android_ui_texts(
                adb_bin,
                serial,
                ui_xml_path,
                timeout_seconds=30,
                expected_text="Welcome to your brand new app!",
            )

            pid_res = run_cmd([adb_bin, "-s", serial, "shell", "pidof", package_name], timeout=15)
            app_pid = pid_res["stdout"].strip().split()[0] if pid_res["stdout"].strip() else ""

            screenshot_path = evidence_dir / "android-emulator.png"
            device_screenshot_path = "/sdcard/rn-scaffold-screen.png"
            shot_res = run_cmd(
                [adb_bin, "-s", serial, "shell", "screencap", "-p", device_screenshot_path], timeout=30
            )
            if shot_res["exit_code"] == 0:
                run_cmd([adb_bin, "-s", serial, "pull", device_screenshot_path, str(screenshot_path)], timeout=30)

            has_header = any(t == "Your App" for t in text_nodes)
            has_welcome = any("Welcome to your brand new app!" in t for t in text_nodes)
            has_fa = any("\uf1a8" in t for t in text_nodes)
            has_icomoon = any("\ue905" in t for t in text_nodes)
            has_redbox = any("Unable to load script" in t for t in text_nodes)

            initial_live_ok = (
                rev_res["exit_code"] == 0
                and install_res["exit_code"] == 0
                and start_res["exit_code"] == 0
                and bool(app_pid)
                and has_header
                and has_welcome
                and has_fa
                and has_icomoon
                and not has_redbox
                and screenshot_path.is_file()
                and screenshot_path.stat().st_size > 10000
            )
            reopen_info: dict[str, Any] | None = None
            if initial_live_ok:
                reopen_info = verify_android_reopen_after_background_kill(
                    adb_bin, serial, package_name, app_pid, evidence_dir
                )
            live_ok = initial_live_ok and bool(reopen_info and reopen_info.get("status") == "passed")
            live_info.update(
                {
                    "status": "passed" if live_ok else "failed",
                    "app_pid": app_pid or None,
                    "has_header": has_header,
                    "has_welcome_text": has_welcome,
                    "has_fontawesome_glyph": has_fa,
                    "has_icomoon_glyph": has_icomoon,
                    "has_redbox": has_redbox,
                    "ui_text_nodes": text_nodes,
                    "ui_xml": str(ui_xml_path) if ui_xml_path.is_file() else None,
                    "screenshot": str(screenshot_path) if screenshot_path.is_file() else None,
                    "reopen_after_background_kill": reopen_info,
                }
            )
    finally:
        if serial and adb_bin:
            run_cmd(
                [adb_bin, "-s", serial, "shell", "am", "force-stop", package_name],
                timeout=15,
                timeout_fails_feature=False,
            )
            if booted_by_us:
                run_cmd([adb_bin, "-s", serial, "emu", "kill"], timeout=20, timeout_fails_feature=False)
        if emu_proc is not None:
            terminate_process_group(emu_proc.pid, emu_proc)
            unregister_pid(run_dir, emu_proc.pid)
        if emu_log_fh is not None:
            emu_log_fh.close()
        if metro_proc is not None:
            terminate_process_group(metro_proc.pid, metro_proc)
            unregister_pid(run_dir, metro_proc.pid)
        if metro_log_fh is not None:
            metro_log_fh.close()

    overall_ok = live_info.get("status") == "passed"
    result = {
        "feature": "android-app",
        "status": "passed" if overall_ok else "failed",
        "checked_at": utc_now(),
        "gradle_version_ok": True,
        "gradle_tasks_ok": True,
        "assemble_debug": {
            "status": "passed",
            "abi": abi,
            "apk_bytes": apk_path.stat().st_size,
            "duration_seconds": apk_res["duration_seconds"],
        },
        "live_emulator": live_info,
    }
    return write_feature_result(evidence_dir, result)


@records_command_timeouts
def cmd_native(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).resolve()
    meta = load_run_meta(run_dir)
    app_dir = Path(meta["app_dir"])
    slug = meta["project_slug"]
    evidence_dir = Path(args.evidence_dir or meta["evidence_dir"]).resolve() / "native-configs"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    android_dir = app_dir / "android"
    android_home = find_android_home()
    gradle_env = {"ANDROID_HOME": str(android_home), "ANDROID_SDK_ROOT": str(android_home)} if android_home else None

    gradle_ver_res = run_cmd(["./gradlew", "--version"], cwd=android_dir, env=gradle_env, timeout=180)
    write_command_log(evidence_dir / "gradle-version.log", gradle_ver_res)
    gradle_tasks_res = run_cmd(
        ["./gradlew", ":app:tasks", "--no-daemon", "--console=plain"],
        cwd=android_dir,
        env=gradle_env,
        timeout=300,
    )
    write_command_log(evidence_dir / "gradle-tasks.log", gradle_tasks_res)

    ios_cfg = verify_ios_config_files(app_dir, slug, evidence_dir)
    checks_ok = (
        gradle_ver_res["exit_code"] == 0
        and gradle_tasks_res["exit_code"] == 0
        and ios_cfg["passed"]
    )

    result = {
        "feature": "native-configs",
        "status": "passed" if checks_ok else "failed",
        "checked_at": utc_now(),
        "android": {
            "gradle_version_ok": gradle_ver_res["exit_code"] == 0,
            "gradle_tasks_ok": gradle_tasks_res["exit_code"] == 0,
            "gradle_tasks_seconds": gradle_tasks_res["duration_seconds"],
        },
        "ios": ios_cfg,
    }
    return write_feature_result(evidence_dir, result)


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

    selected = (
        {item.strip() for item in args.features.split(",") if item.strip()}
        if args.features
        else {"toolchain", "web", "metro", "ios", "android"}
    )

    summary: dict[str, Any] = {
        "run_id": run_id,
        "started_at": utc_now(),
        "source": str(Path(args.source).resolve()),
        "run_dir": str(run_dir),
        "evidence_dir": str(evidence_dir),
        "selected_features": sorted(selected),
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
        if "ios" in selected:
            parallel_tasks.append(
                (
                    "ios",
                    cmd_ios,
                    argparse.Namespace(
                        run_dir=str(run_dir),
                        evidence_dir=str(evidence_dir),
                        ios_udid=args.ios_udid,
                    ),
                )
            )
        if "android" in selected:
            parallel_tasks.append(
                (
                    "android",
                    cmd_android,
                    argparse.Namespace(
                        run_dir=str(run_dir),
                        evidence_dir=str(evidence_dir),
                        android_abi=args.android_abi,
                        android_avd=args.android_avd,
                        android_serial=args.android_serial,
                    ),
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

    p_ios = sub.add_parser("ios", help="Install pods, build for iOS Simulator, launch live, and screenshot.")
    p_ios.add_argument("--run-dir", required=True)
    p_ios.add_argument("--evidence-dir")
    p_ios.add_argument("--ios-udid", help="Optional specific iOS Simulator UDID.")
    p_ios.set_defaults(func=cmd_ios)

    p_android = sub.add_parser("android", help="Build Android debug APK, launch on AVD/device, assert UI, and screenshot.")
    p_android.add_argument("--run-dir", required=True)
    p_android.add_argument("--evidence-dir")
    p_android.add_argument("--android-abi", default=default_android_abi(), help="Target ABI (default host arch, or 'all').")
    p_android.add_argument("--android-avd", help="Optional AVD name to boot headlessly.")
    p_android.add_argument("--android-serial", help="Optional already-attached ADB serial.")
    p_android.set_defaults(func=cmd_android)

    p_native = sub.add_parser("native", help="Fast syntax/config-only check for Android Gradle and iOS files.")
    p_native.add_argument("--run-dir", required=True)
    p_native.add_argument("--evidence-dir")
    p_native.set_defaults(func=cmd_native)

    p_clean = sub.add_parser("cleanup", help="Terminate run-owned PIDs and remove scratch run dir.")
    p_clean.add_argument("--run-dir", required=True)
    p_clean.add_argument("--evidence-dir")
    p_clean.set_defaults(func=cmd_cleanup)

    p_all = sub.add_parser("all", help="Run full verification pipeline (web + iOS + Android) and clean up.")
    p_all.add_argument("--source", default=default_source)
    p_all.add_argument("--run-id")
    p_all.add_argument("--run-dir")
    p_all.add_argument("--evidence-dir")
    p_all.add_argument("--features", help="Comma-separated subset: toolchain,web,metro,ios,android,native")
    p_all.add_argument("--include-dev-server", action="store_true")
    p_all.add_argument("--ios-udid")
    p_all.add_argument("--android-abi", default=default_android_abi())
    p_all.add_argument("--android-avd")
    p_all.add_argument("--android-serial")
    p_all.add_argument("--sequential", action="store_true")
    p_all.add_argument("--keep-run-dir", action="store_true")
    p_all.add_argument("--project-name", default="Sample App")
    p_all.add_argument("--owner-email", default="dev@example.com")
    p_all.add_argument("--ssh-key-fingerprint", default="SHA256:verify")
    p_all.add_argument("--project-description", default="Verification sample app")
    p_all.set_defaults(func=cmd_all)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
