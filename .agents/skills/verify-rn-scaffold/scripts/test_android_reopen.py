#!/usr/bin/env python3
"""Tests for the Android background-kill reopen check in verify_rn_scaffold.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import verify_rn_scaffold as harness


class AndroidReopenParsingTests(unittest.TestCase):
    def test_extracts_main_activity_record_without_bleeding_into_next_record(self) -> None:
        dump = (
            "  * Hist  #0: ActivityRecord{abc u0 com.sampleapp/.MainActivity}\n"
            "      mActivityComponent=com.sampleapp/.MainActivity\n"
            "      mHaveState=true mIcicle=Bundle[mParcelledData.dataSize=4148]\n"
            "      state=STOPPED stopped=true\n"
            "  * Task{def #2 type=home}\n"
            "      state=RESUMED\n"
        )
        record = harness.read_main_activity_record(dump, "com.sampleapp")
        self.assertIn("mHaveState=true", record)
        self.assertIn("state=STOPPED", record)
        self.assertNotIn("state=RESUMED", record)

    def test_filters_android_runtime_and_react_native_fatal_lines(self) -> None:
        logcat = (
            "--------- beginning of crash\n"
            "12-23 05:33:16.514  7051  7051 E AndroidRuntime: FATAL EXCEPTION: main\n"
            "12-23 05:33:16.514  7051  7051 I ReactNative: ignoring info line\n"
            "12-23 05:33:16.515  7051  7051 E ReactNativeJS: Error: boom\n"
        )
        self.assertEqual(
            harness.read_android_fatal_lines(logcat),
            [
                "12-23 05:33:16.514  7051  7051 E AndroidRuntime: FATAL EXCEPTION: main",
                "12-23 05:33:16.515  7051  7051 E ReactNativeJS: Error: boom",
            ],
        )


def cmd_result(cmd: list[str], stdout: str = "", exit_code: int = 0) -> dict[str, object]:
    return {
        "command": cmd,
        "cwd": ".",
        "exit_code": exit_code,
        "duration_seconds": 0.1,
        "timed_out": False,
        "stdout": stdout,
        "stderr": "",
    }


class AndroidReopenFlowTests(unittest.TestCase):
    def test_fails_fast_when_screen_fragment_restoration_crashes_on_relaunch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            evidence_dir = Path(tmp)
            killed = {"value": False}

            def fake_run_cmd(cmd: list[str], **_kwargs: object) -> dict[str, object]:
                args = " ".join(cmd)
                if "logcat -c" in args or "category.HOME" in args or "category.LAUNCHER" in args:
                    return cmd_result(cmd)
                if "dumpsys window" in args:
                    return {
                        "exit_code": 0,
                        "stdout": "  mCurrentFocus=Window{1 u0 com.google.android.apps.nexuslauncher/.NexusLauncherActivity}\n",
                        "stderr": "",
                        "duration_seconds": 0.1,
                    }
                if "dumpsys activity activities" in args:
                    return {
                        "exit_code": 0,
                        "stdout": (
                            "mActivityComponent=com.sampleapp/.MainActivity\n"
                            "mHaveState=true mIcicle=Bundle[dataSize=4096]\n"
                            "state=STOPPED stopped=true\n"
                        ),
                        "stderr": "",
                        "duration_seconds": 0.1,
                    }
                if "am kill" in args:
                    killed["value"] = True
                    return {"exit_code": 0, "stdout": "", "stderr": "", "duration_seconds": 0.1}
                if "pidof com.sampleapp" in args:
                    return {
                        "exit_code": 0 if not killed["value"] else 1,
                        "stdout": "" if killed["value"] else "6838\n",
                        "stderr": "",
                        "duration_seconds": 0.1,
                    }
                if "logcat -d" in args:
                    return {
                        "exit_code": 0,
                        "stdout": (
                            "12-23 05:33:16.514  7051  7051 E AndroidRuntime: "
                            "Caused by: java.lang.IllegalStateException: Screen fragments should never be restored.\n"
                        ),
                        "stderr": "",
                        "duration_seconds": 0.1,
                    }
                raise AssertionError(f"Unexpected command: {args}")

            with mock.patch.object(harness, "run_cmd", side_effect=fake_run_cmd):
                result = harness.verify_android_reopen_after_background_kill(
                    "adb", "emulator-5554", "com.sampleapp", "6838", evidence_dir
                )

            self.assertEqual(result["status"], "failed")
            self.assertTrue(result["saved_state_confirmed"])
            self.assertTrue(result["process_killed"])
            self.assertIn("Screen fragments should never be restored", result["error"])
            self.assertTrue((evidence_dir / "android-reopen-logcat.log").is_file())

    def test_passes_when_app_reopens_with_fresh_pid_and_no_fatal_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            evidence_dir = Path(tmp)
            state = {"killed": False, "relaunched": False}

            def fake_run_cmd(cmd: list[str], **_kwargs: object) -> dict[str, object]:
                args = " ".join(cmd)
                if "logcat -c" in args or "category.HOME" in args or "screencap" in args:
                    return {"exit_code": 0, "stdout": "", "stderr": "", "duration_seconds": 0.1}
                if "category.LAUNCHER" in args:
                    state["relaunched"] = True
                    return cmd_result(cmd, stdout="Status: ok\n")
                if "dumpsys window" in args:
                    focus = (
                        "com.sampleapp/com.sampleapp.MainActivity"
                        if state["relaunched"]
                        else "com.google.android.apps.nexuslauncher/.NexusLauncherActivity"
                    )
                    return {
                        "exit_code": 0,
                        "stdout": f"  mCurrentFocus=Window{{1 u0 {focus}}}\n",
                        "stderr": "",
                        "duration_seconds": 0.1,
                    }
                if "dumpsys activity activities" in args:
                    return {
                        "exit_code": 0,
                        "stdout": (
                            "mActivityComponent=com.sampleapp/.MainActivity\n"
                            "mHaveState=true mIcicle=Bundle[dataSize=4096]\n"
                            "state=STOPPED stopped=true\n"
                        ),
                        "stderr": "",
                        "duration_seconds": 0.1,
                    }
                if "dumpsys activity top" in args:
                    return {
                        "exit_code": 0,
                        "stdout": "ScreenFragment{123}\nReactTextView{456}\n",
                        "stderr": "",
                        "duration_seconds": 0.1,
                    }
                if "am kill" in args:
                    state["killed"] = True
                    return {"exit_code": 0, "stdout": "", "stderr": "", "duration_seconds": 0.1}
                if "pidof com.sampleapp" in args:
                    pid = "7100\n" if state["relaunched"] else ("" if state["killed"] else "6838\n")
                    return {"exit_code": 0 if pid else 1, "stdout": pid, "stderr": "", "duration_seconds": 0.1}
                if "logcat -d" in args:
                    return {"exit_code": 0, "stdout": "", "stderr": "", "duration_seconds": 0.1}
                if "pull /sdcard/rn-scaffold-reopen.png" in args:
                    Path(cmd[-1]).write_bytes(b"0" * 20000)
                    return {"exit_code": 0, "stdout": "", "stderr": "", "duration_seconds": 0.1}
                raise AssertionError(f"Unexpected command: {args}")

            with (
                mock.patch.object(harness, "run_cmd", side_effect=fake_run_cmd),
                mock.patch.object(
                    harness,
                    "dump_android_ui_texts",
                    return_value=["Your App", "Welcome to your brand new app!"],
                ),
            ):
                result = harness.verify_android_reopen_after_background_kill(
                    "adb", "emulator-5554", "com.sampleapp", "6838", evidence_dir
                )

            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["initial_pid"], "6838")
            self.assertEqual(result["reopened_pid"], "7100")
            self.assertTrue(result["has_welcome_text"])
            self.assertFalse(result["has_redbox"])
            self.assertEqual(result["fatal_errors"], [])


if __name__ == "__main__":
    unittest.main()
