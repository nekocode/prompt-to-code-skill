#!/usr/bin/env python3
"""TEMPLATE: project check script (reliability ladder rung 4 — last resort
before Tier C). Exit 0 = pass, exit 1 = violation, stdout names each violation
in human language.

Worked example: every TODO in source must reference a ticket (TODO(ABC-123)).
Adapt find_violations() and the message; keep the contract.

Provenance: <which correction / how many sessions this rule came from>.
"""

import re
import sys
from pathlib import Path

# Scope: never blanket. Narrowest globs the evidence supports.
SOURCE_GLOBS = ["src/**/*.py"]
TODO_PATTERN = re.compile(r"#\s*TODO(?!\(\w+-\d+\))")


def find_violations(project_root: Path) -> list[str]:
    violations = []
    for glob in SOURCE_GLOBS:
        for path in sorted(project_root.glob(glob)):
            for line_number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
                if TODO_PATTERN.search(line):
                    violations.append(f"{path.relative_to(project_root)}:{line_number}")
    return violations


def main() -> int:
    violations = find_violations(Path.cwd())
    for location in violations:
        print(
            "Violation: TODOs in this project must reference a ticket, "
            f"e.g. TODO(ABC-123). At {location}"
        )
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
