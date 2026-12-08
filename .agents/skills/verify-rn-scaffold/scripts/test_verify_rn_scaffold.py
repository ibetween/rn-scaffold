#!/usr/bin/env python3
"""Tests for how verify_rn_scaffold.py records commands that exceed their timeout."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import verify_rn_scaffold as harness
from rehearse_command_timeout import forced_command_timeouts


def quietly(function: Any, *args: Any) -> Any:
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args)


class CommandTimeoutTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)

    def test_run_cmd_returns_partial_output_when_the_command_times_out(self) -> None:
        result = harness.run_cmd(["sh", "-c", "echo partial; exec sleep 5"], timeout=1)

        self.assertTrue(result["timed_out"])
        self.assertIsNone(result["exit_code"])
        self.assertEqual(result["timeout_seconds"], 1)
        self.assertEqual(result["stdout"], "partial\n")
        self.assertEqual(result["error"], "`sh -c 'echo partial; exec sleep 5'` timed out after 1 s")
        self.assertLess(result["duration_seconds"], 4)

        log_path = self.scratch / "slow.log"
        harness.write_command_log(log_path, result)
        log = log_path.read_text(encoding="utf-8")
        self.assertIn("timed_out: `sh -c 'echo partial; exec sleep 5'` timed out after 1 s", log)
        self.assertIn("--- STDOUT ---\npartial\n", log)

    def test_all_writes_a_failed_feature_result_and_summary_when_a_command_times_out(self) -> None:
        run_dir = self.scratch / "run"
        evidence_dir = self.scratch / "evidence"
        app_dir = run_dir / "sampleapp"
        fake_bin = self.scratch / "bin"
        fake_bin.mkdir()
        fake_yarn = fake_bin / "yarn"
        fake_yarn.write_text('#!/bin/sh\necho "yarn $*"\nexec sleep 5\n', encoding="utf-8")
        fake_yarn.chmod(0o755)

        def launch_generated_app(launch_args: Any) -> int:
            app_dir.mkdir(parents=True)
            harness.write_json(
                run_dir / "run-meta.json",
                {"app_dir": str(app_dir), "project_slug": "sampleapp", "evidence_dir": str(evidence_dir)},
            )
            return 0

        all_args = harness.build_parser().parse_args(
            ["all", "--run-dir", str(run_dir), "--evidence-dir", str(evidence_dir), "--features", "toolchain"]
        )
        with (
            mock.patch.object(harness, "cmd_launch", launch_generated_app),
            mock.patch.object(harness, "cmd_doctor", lambda doctor_args: 0),
            mock.patch.dict(os.environ, {"PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}"}),
            forced_command_timeouts([["yarn"]], 1),
        ):
            exit_code = quietly(harness.cmd_all, all_args)

        self.assertEqual(exit_code, 1)
        feature_result = json.loads((evidence_dir / "toolchain-checks" / "result.json").read_text())
        self.assertEqual(feature_result["status"], "failed")
        self.assertEqual(
            feature_result["error"],
            "`yarn test --watchAll=false` timed out after 1 s (and 3 more timed-out commands)",
        )
        self.assertEqual(
            [entry["command"] for entry in feature_result["command_timeouts"]],
            ["yarn test --watchAll=false", "yarn lint", "yarn tsc --noEmit", "yarn react-native config"],
        )
        self.assertIsNone(feature_result["checks"]["jest"]["exit_code"])
        jest_log = (evidence_dir / "toolchain-checks" / "jest.log").read_text()
        self.assertIn("timed out after 1 s; the output below is partial", jest_log)
        self.assertIn("yarn test --watchAll=false", jest_log.split("--- STDOUT ---")[1])

        summary = json.loads((evidence_dir / "summary.json").read_text())
        self.assertEqual(summary["status"], "failed")
        self.assertEqual(summary["steps"], {"launch": 0, "doctor": 0, "toolchain": 1})
        self.assertFalse(run_dir.exists())

    def test_cleanup_timeout_keeps_the_feature_result(self) -> None:
        @harness.records_command_timeouts
        def feature_with_slow_cleanup(main_command: list[str]) -> int:
            try:
                main_res = harness.run_cmd(main_command, timeout=1)
                result = {"feature": "cleanup-check", "status": "passed" if main_res["exit_code"] == 0 else "failed"}
            finally:
                harness.run_cmd(["sleep", "5"], timeout=1, timeout_fails_feature=False)
            return harness.write_feature_result(self.scratch, result)

        self.assertEqual(quietly(feature_with_slow_cleanup, ["true"]), 0)
        passed_result = json.loads((self.scratch / "result.json").read_text())
        self.assertEqual(passed_result["status"], "passed")
        self.assertNotIn("error", passed_result)
        self.assertEqual(
            passed_result["command_timeouts"],
            [
                {
                    "command": "sleep 5",
                    "cwd": os.getcwd(),
                    "timeout_seconds": 1,
                    "fails_feature": False,
                    "error": "`sleep 5` timed out after 1 s",
                }
            ],
        )

        self.assertEqual(quietly(feature_with_slow_cleanup, ["sleep", "4"]), 1)
        failed_result = json.loads((self.scratch / "result.json").read_text())
        self.assertEqual(failed_result["status"], "failed")
        self.assertEqual(failed_result["error"], "`sleep 4` timed out after 1 s")
        self.assertEqual(
            [entry["fails_feature"] for entry in failed_result["command_timeouts"]],
            [True, False],
        )


if __name__ == "__main__":
    unittest.main()
