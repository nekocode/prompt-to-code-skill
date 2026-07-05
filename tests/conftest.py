"""Make scripts/ importable from tests.

The runtime scripts are standalone files (not a package) by design — they are
executed as `python3 scripts/<name>.py` on user machines. Tests import them as
modules, which needs the directory on sys.path.
"""

import sys
from pathlib import Path

SCRIPTS_DIRECTORY = Path(__file__).parent.parent / "skills" / "prompt-to-code" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIRECTORY))
