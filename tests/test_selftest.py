"""Tests for selftest.py — deterministic pass/fail from a real subprocess."""

import shlex
import sys

import selftest
from selftest import run_selftest

PY = shlex.quote(sys.executable)


class TestRunSelftest:
    def test_passing_command(self, tmp_path):
        result = run_selftest(tmp_path, f"{PY} -c \"print('hi')\"", timeout=30)
        assert result["passed"] is True
        assert result["exit_code"] == 0
        assert "hi" in result["output"]

    def test_failing_command_captures_output(self, tmp_path):
        result = run_selftest(
            tmp_path, f"{PY} -c \"import sys; sys.stderr.write('boom'); sys.exit(1)\"", timeout=30
        )
        assert result["passed"] is False
        assert result["exit_code"] == 1
        assert "boom" in result["output"]

    def test_empty_command(self, tmp_path):
        result = run_selftest(tmp_path, "   ", timeout=30)
        assert result == {
            "command": "   ",
            "exit_code": None,
            "passed": False,
            "output": "error: empty command",
        }

    def test_command_not_found(self, tmp_path):
        result = run_selftest(tmp_path, "prompt-to-code-no-such-binary-xyz", timeout=30)
        assert result["passed"] is False
        assert "command not found" in result["output"]

    def test_timeout(self, tmp_path):
        result = run_selftest(tmp_path, f'{PY} -c "import time; time.sleep(3)"', timeout=0.3)
        assert result["passed"] is False
        assert "timed out" in result["output"]


class TestMain:
    def test_project_root_missing(self, tmp_path, capsys):
        exit_code = selftest.main(["--project", str(tmp_path / "nope"), "--command", "true"])
        assert exit_code == 1
        assert "project root not found" in capsys.readouterr().err

    def test_main_returns_zero_on_pass(self, tmp_path, capsys):
        exit_code = selftest.main(["--project", str(tmp_path), "--command", f"{PY} -c pass"])
        assert exit_code == 0
        assert '"passed": true' in capsys.readouterr().out

    def test_main_returns_one_on_fail(self, tmp_path):
        exit_code = selftest.main(
            ["--project", str(tmp_path), "--command", f'{PY} -c "import sys; sys.exit(2)"']
        )
        assert exit_code == 1
