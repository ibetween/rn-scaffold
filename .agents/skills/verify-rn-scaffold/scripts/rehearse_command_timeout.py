#!/usr/bin/env python3
"""Run a verify_rn_scaffold.py subcommand with a short timeout forced on chosen commands."""

from __future__ import annotations

import argparse
import contextlib
import shlex
from collections.abc import Iterator
from typing import Any

import verify_rn_scaffold as harness


@contextlib.contextmanager
def forced_command_timeouts(command_prefixes: list[list[str]], timeout_seconds: float) -> Iterator[None]:
    original_run_cmd = harness.run_cmd

    def run_cmd_with_forced_timeout(cmd: list[str], *args: Any, **kwargs: Any) -> dict[str, Any]:
        if any(cmd[: len(prefix)] == prefix for prefix in command_prefixes):
            kwargs["timeout"] = timeout_seconds
        return original_run_cmd(cmd, *args, **kwargs)

    harness.run_cmd = run_cmd_with_forced_timeout
    try:
        yield
    finally:
        harness.run_cmd = original_run_cmd


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Rehearse a timed-out command in a real verify_rn_scaffold.py run. Every command that starts "
            "with a --command prefix gets --timeout-seconds instead of its usual timeout."
        ),
        usage="%(prog)s --command PREFIX [--command PREFIX ...] [--timeout-seconds N] -- SUBCOMMAND [ARGS ...]",
    )
    parser.add_argument(
        "--command",
        action="append",
        required=True,
        help='Command prefix to time out, for example "xcrun simctl launch". Repeat for several commands.',
    )
    parser.add_argument("--timeout-seconds", type=float, default=1.0)
    parser.add_argument("harness_args", nargs=argparse.REMAINDER, help="verify_rn_scaffold.py arguments after --")
    args = parser.parse_args()
    harness_args = args.harness_args[1:] if args.harness_args[:1] == ["--"] else args.harness_args
    if not harness_args:
        parser.error("pass the verify_rn_scaffold.py subcommand after --")
    with forced_command_timeouts([shlex.split(prefix) for prefix in args.command], args.timeout_seconds):
        return harness.main(harness_args)


if __name__ == "__main__":
    raise SystemExit(main())
