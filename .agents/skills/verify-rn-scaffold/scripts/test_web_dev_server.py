#!/usr/bin/env python3
"""Tests for how verify_rn_scaffold.py starts and reads the Vite dev server."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

import verify_rn_scaffold as harness


class ViteStartupDependencyBundleWaitTests(unittest.TestCase):
    def test_returns_once_vite_writes_the_dependency_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as app_dir, subprocess.Popen(["sleep", "30"]) as proc:
            metadata_path = Path(app_dir) / harness.VITE_STARTUP_BUNDLE_METADATA
            metadata_path.parent.mkdir(parents=True)
            metadata_path.write_text("{}", encoding="utf-8")
            try:
                self.assertTrue(harness.wait_for_vite_startup_dependency_bundle(Path(app_dir), proc, 5))
            finally:
                proc.kill()

    def test_gives_up_when_the_dev_server_exits_before_bundling(self) -> None:
        with tempfile.TemporaryDirectory() as app_dir, subprocess.Popen(["true"]) as proc:
            proc.wait()
            self.assertFalse(harness.wait_for_vite_startup_dependency_bundle(Path(app_dir), proc, 5))

    def test_gives_up_after_the_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as app_dir, subprocess.Popen(["sleep", "30"]) as proc:
            try:
                self.assertFalse(harness.wait_for_vite_startup_dependency_bundle(Path(app_dir), proc, 0.3))
            finally:
                proc.kill()


class ViteFirstLoadReoptimizationTests(unittest.TestCase):
    def test_reports_a_dependency_found_on_first_load_and_the_forced_reload(self) -> None:
        log = (
            "  VITE v8.4.1  ready in 261 ms\n\n"
            "  ➜  Local:   http://127.0.0.1:51905/\n"
            "5:46:31 PM [vite] (client) [optimizer] bundling dependencies...\n"
            "5:46:32 PM [vite] (client) dependency optimized: react-native-web\n"
            "5:46:32 PM [vite] (client) optimized dependencies changed. reloading\n"
        )

        self.assertEqual(
            harness.find_vite_first_load_reoptimization(log),
            {
                "late_optimized_dependencies": ["react-native-web"],
                "reloaded_for_optimized_dependencies": True,
            },
        )

    def test_lists_every_dependency_optimized_after_startup_without_a_reload(self) -> None:
        log = "5:54:55 PM [vite] (client) dependencies optimized: react-native-web, axios\n"

        self.assertEqual(
            harness.find_vite_first_load_reoptimization(log),
            {
                "late_optimized_dependencies": ["react-native-web", "axios"],
                "reloaded_for_optimized_dependencies": False,
            },
        )

    def test_reports_nothing_when_the_startup_scan_found_every_dependency(self) -> None:
        log = "  VITE v8.4.1  ready in 161 ms\n\n  ➜  Local:   http://127.0.0.1:60137/\n"

        self.assertEqual(
            harness.find_vite_first_load_reoptimization(log),
            {
                "late_optimized_dependencies": [],
                "reloaded_for_optimized_dependencies": False,
            },
        )


if __name__ == "__main__":
    unittest.main()
