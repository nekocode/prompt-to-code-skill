"""TEMPLATE: native test pair for a gitleaks rule (>=1 pass, >=1 fail).

Builds the secret-shaped fixture AT RUNTIME by concatenation. Never write a
literal secret-shaped string into a committed test file: it would trip secret
scanners (including this very rule) and emit.py refuses such content anyway.

Place in the project's test directory; adapt PROJECT_ROOT depth and the fixture.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def run_gitleaks_on(tmp_path: Path, file_content: str) -> subprocess.CompletedProcess:
    (tmp_path / "sample.py").write_text(file_content)
    return subprocess.run(
        [
            "gitleaks",
            "detect",
            "--no-git",
            "--source",
            str(tmp_path),
            "--config",
            str(PROJECT_ROOT / ".gitleaks.toml"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.skipif(shutil.which("gitleaks") is None, reason="gitleaks not installed")
def test_rule_flags_service_token(tmp_path):
    # Assembled at runtime so no secret-shaped literal is committed.
    fake_token = "svc_" + "a1B2" * 8
    result = run_gitleaks_on(tmp_path, f'token = "{fake_token}"\n')
    assert result.returncode == 1


@pytest.mark.skipif(shutil.which("gitleaks") is None, reason="gitleaks not installed")
def test_clean_file_passes(tmp_path):
    result = run_gitleaks_on(tmp_path, 'greeting = "hello"\n')
    assert result.returncode == 0, result.stderr
