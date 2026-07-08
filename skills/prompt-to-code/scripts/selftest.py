"""Run a compiled check's native test deterministically (SKILL.md step 5).

The agent generates the rule + test pair; whether the test passes is not a
model judgment — it is an exit code. This helper runs the project's own test
command and reports a structured pass/fail, so "self-test before emit" is
enforced by code rather than remembered. It never calls an LLM and never writes
anything (stdlib-only, runs on the python3 preinstalled on stock macOS).

    python3 selftest.py --project . --command "pytest tests/test_x.py::test_y"

Output (stdout, JSON): {command, exit_code, passed, output}. Exit 0 iff passed.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

# Keep the report bounded; on failure the tail is where the assertion lands.
_OUTPUT_TAIL_CHARS = 4000


def run_selftest(project_root: Path, command: str, timeout: float) -> dict:
    """Run `command` in `project_root`, returning a structured pass/fail record."""
    argv = shlex.split(command)
    if not argv:
        return _result(command, None, False, "error: empty command")
    try:
        completed = subprocess.run(
            argv,
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return _result(command, None, False, f"error: command not found: {argv[0]}")
    except subprocess.TimeoutExpired:
        return _result(command, None, False, f"error: timed out after {timeout}s")
    output = (completed.stdout + completed.stderr)[-_OUTPUT_TAIL_CHARS:]
    return _result(command, completed.returncode, completed.returncode == 0, output)


def _result(command: str, exit_code: int | None, passed: bool, output: str) -> dict:
    return {"command": command, "exit_code": exit_code, "passed": passed, "output": output}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".", help="project root to run the command in")
    parser.add_argument("--command", required=True, help="the test command to run")
    parser.add_argument(
        "--timeout", type=float, default=120.0, help="seconds before the run is aborted"
    )
    args = parser.parse_args(argv)

    project_root = Path(args.project)
    if not project_root.is_dir():
        print(f"error: project root not found: {project_root}", file=sys.stderr)
        return 1

    result = run_selftest(project_root, args.command, args.timeout)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
