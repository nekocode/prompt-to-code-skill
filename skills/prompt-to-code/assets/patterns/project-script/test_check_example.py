"""TEMPLATE: golden test pair for a project check script (>=1 pass, >=1 fail).

Runs the script as a subprocess against fixture trees, exactly as pre-commit
or a hook would — which also makes it the drift detector for the script.

Place in the project's test directory; adapt paths and fixtures.
"""

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHECK_SCRIPT = PROJECT_ROOT / "scripts" / "check_example.py"


def run_check(tmp_path: Path, source_content: str) -> subprocess.CompletedProcess:
    source_directory = tmp_path / "src"
    source_directory.mkdir()
    (source_directory / "sample.py").write_text(source_content)
    return subprocess.run(
        [sys.executable, str(CHECK_SCRIPT)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )


def test_flags_todo_without_ticket(tmp_path):
    result = run_check(tmp_path, "# TODO fix this later\n")
    assert result.returncode == 1
    assert "Violation:" in result.stdout


def test_passes_todo_with_ticket(tmp_path):
    result = run_check(tmp_path, "# TODO(ABC-123) migrate to v2 client\n")
    assert result.returncode == 0, result.stdout
