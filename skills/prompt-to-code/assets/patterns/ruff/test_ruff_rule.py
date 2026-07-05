"""TEMPLATE: native test pair for a Ruff config rule (>=1 pass, >=1 fail).

Ruff rules are configuration, so the native test runs ruff itself against
inline fixtures using the PROJECT's config — which makes this test a drift
detector: a ruff upgrade or rule rename fails here first.

Place in the project's test directory; adapt PROJECT_ROOT depth, the rule
code, and the fixtures.
"""

import subprocess
import sys
from pathlib import Path

# Adjust to reach the project root (where pyproject.toml lives) from this file.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
RULE_CODE = "T201"  # the rule under test


def run_ruff_on(tmp_path: Path, code: str) -> subprocess.CompletedProcess:
    sample = tmp_path / "sample.py"
    sample.write_text(code)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--no-cache",
            "--config",
            str(PROJECT_ROOT / "pyproject.toml"),
            str(sample),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_rule_flags_violation(tmp_path):
    result = run_ruff_on(tmp_path, 'print("debug")\n')
    assert result.returncode != 0
    assert RULE_CODE in result.stdout


def test_rule_passes_clean_code(tmp_path):
    result = run_ruff_on(tmp_path, 'import logging\n\nlogging.getLogger(__name__).info("ok")\n')
    assert result.returncode == 0, result.stdout
