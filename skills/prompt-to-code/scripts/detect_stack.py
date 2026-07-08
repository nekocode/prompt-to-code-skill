"""Detect the target project's stack, on the spot, never persisted (ARCHITECTURE.md section 9.1).

Reads the project's own config files to answer: which languages, which native
linters, which toolbelt tools are already dependencies, which hook layers and
CI exist, which test setup. The agent uses this to pick a compile backend on
the reliability ladder (section 5.4) and to know what "reuse before generate"
and "ask before introducing a new tool" mean for THIS project.

Output (stdout, JSON): see build_report().
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover — dev env is 3.11+; the fallback
    # path itself is covered via monkeypatching tomllib to None in tests.
    tomllib = None


def _first_existing(project_root: Path, candidates: list[str]) -> str | None:
    for candidate in candidates:
        if (project_root / candidate).exists():
            return candidate
    return None


def _load_json(path: Path) -> dict:
    try:
        loaded = json.loads(path.read_text(errors="replace"))
    except (OSError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _scan_toml_tool_table(text: str) -> dict:
    """Header-only TOML fallback for interpreters without tomllib.

    Recovers just the tool names under [tool.*] — which is all stack detection
    reads from pyproject.toml — so the script stays runnable on the python3
    (3.9) preinstalled on stock macOS and older Linux.
    """
    tool_table: dict = {}
    for match in re.finditer(r"^\s*\[\[?\s*tool\.([A-Za-z0-9_-]+)", text, re.MULTILINE):
        tool_table.setdefault(match.group(1), {})
    return {"tool": tool_table} if tool_table else {}


def _load_toml(path: Path) -> dict:
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return {}
    if tomllib is None:
        return _scan_toml_tool_table(text)
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return {}


def _package_json(project_root: Path) -> dict:
    return _load_json(project_root / "package.json")


# Files whose presence marks a Python project.
_PYTHON_PROJECT_MARKERS = ["pyproject.toml", "setup.py", "setup.cfg", "requirements.txt"]

# Lock files mapping to the package manager that owns them, per ecosystem.
# Dict order is the detection priority.
_LOCK_FILE_MANAGERS: dict[str, dict[str, str]] = {
    "node": {
        "pnpm-lock.yaml": "pnpm",
        "yarn.lock": "yarn",
        "bun.lockb": "bun",
        "bun.lock": "bun",
        "package-lock.json": "npm",
    },
    "python": {
        "uv.lock": "uv",
        "poetry.lock": "poetry",
        "Pipfile.lock": "pipenv",
        "requirements.txt": "pip",
    },
}


# Where each agent host keeps its project-level hook config.
_AGENT_HOST_HOOK_CONFIGS = {"claude-code": ".claude/settings.json"}


def _python_tools(project_root: Path) -> dict:
    """The [tool] table of pyproject.toml, or {} when absent or invalid."""
    tool_section = _load_toml(project_root / "pyproject.toml").get("tool")
    return tool_section if isinstance(tool_section, dict) else {}


def _all_node_dependencies(package_data: dict) -> set[str]:
    names: set[str] = set()
    for key in ("dependencies", "devDependencies"):
        section = package_data.get(key)
        if isinstance(section, dict):
            names.update(section)
    return names


def detect_languages(project_root: Path) -> list[str]:
    languages = []
    if (project_root / "package.json").exists():
        languages.append("javascript")
    if _first_existing(project_root, ["tsconfig.json", "tsconfig.base.json"]):
        languages.append("typescript")
    if _first_existing(project_root, _PYTHON_PROJECT_MARKERS):
        languages.append("python")
    if (project_root / "Cargo.toml").exists():
        languages.append("rust")
    if (project_root / "go.mod").exists():
        languages.append("go")
    return languages


def detect_package_managers(project_root: Path) -> dict[str, str]:
    managers: dict[str, str] = {}
    for ecosystem, lock_managers in _LOCK_FILE_MANAGERS.items():
        for lock_file, manager in lock_managers.items():
            if (project_root / lock_file).exists():
                managers[ecosystem] = manager
                break
    return managers


def detect_native_linters(project_root: Path) -> list[dict]:
    """Native linters already configured in the project (ladder step 1 and 2)."""
    linters: list[dict] = []
    python_tools = _python_tools(project_root)

    flat_config = _first_existing(
        project_root,
        ["eslint.config.js", "eslint.config.mjs", "eslint.config.cjs", "eslint.config.ts"],
    )
    legacy_config = _first_existing(
        project_root,
        [".eslintrc", ".eslintrc.json", ".eslintrc.js", ".eslintrc.cjs", ".eslintrc.yml"],
    )
    if flat_config or legacy_config:
        linters.append(
            {"backend": "eslint", "config": flat_config or legacy_config, "flat": bool(flat_config)}
        )

    biome_config = _first_existing(project_root, ["biome.json", "biome.jsonc"])
    if biome_config:
        linters.append({"backend": "biome", "config": biome_config})

    ruff_config = _first_existing(project_root, ["ruff.toml", ".ruff.toml"])
    if ruff_config or "ruff" in python_tools:
        linters.append({"backend": "ruff", "config": ruff_config or "pyproject.toml"})

    flake8_config = _first_existing(project_root, [".flake8"])
    if flake8_config:
        linters.append({"backend": "flake8", "config": flake8_config})

    if (project_root / "Cargo.toml").exists():
        clippy_config = _first_existing(project_root, ["clippy.toml", ".clippy.toml"])
        # Clippy ships with cargo, so a Rust project always has it available.
        linters.append({"backend": "clippy", "config": clippy_config or "Cargo.toml"})

    golangci_config = _first_existing(
        project_root, [".golangci.yml", ".golangci.yaml", ".golangci.toml", ".golangci.json"]
    )
    if golangci_config:
        linters.append({"backend": "golangci_lint", "config": golangci_config})
    elif (project_root / "go.mod").exists():
        # go vet ships with the Go toolchain itself.
        linters.append({"backend": "go_vet", "config": "go.mod"})

    return linters


def detect_toolbelt(project_root: Path) -> list[dict]:
    """Generic deterministic tools already present (ladder step 3).

    Presence here means "reuse freely"; absence means "introducing it is a
    project-level decision — ask the user first" (section 5.4 step 2, rung 3).
    """
    tools: list[dict] = []
    node_dependencies = _all_node_dependencies(_package_json(project_root))
    python_tools = _python_tools(project_root)

    ast_grep_config = _first_existing(project_root, ["sgconfig.yml", "sgconfig.yaml"])
    if ast_grep_config or "@ast-grep/cli" in node_dependencies:
        tools.append({"tool": "ast_grep", "config": ast_grep_config})

    semgrep_config = _first_existing(project_root, [".semgrep.yml", ".semgrep.yaml", ".semgrep"])
    if semgrep_config:
        tools.append({"tool": "semgrep", "config": semgrep_config})

    gitleaks_config = _first_existing(project_root, [".gitleaks.toml", "gitleaks.toml"])
    if gitleaks_config:
        tools.append({"tool": "gitleaks", "config": gitleaks_config})

    if (project_root / ".secrets.baseline").exists():
        tools.append({"tool": "detect_secrets", "config": ".secrets.baseline"})

    dependency_cruiser_config = _first_existing(
        project_root,
        [".dependency-cruiser.js", ".dependency-cruiser.cjs", ".dependency-cruiser.json"],
    )
    if dependency_cruiser_config or "dependency-cruiser" in node_dependencies:
        tools.append({"tool": "dependency_cruiser", "config": dependency_cruiser_config})

    import_linter_config = _first_existing(project_root, [".importlinter"])
    if import_linter_config or "importlinter" in python_tools:
        tools.append({"tool": "import_linter", "config": import_linter_config or "pyproject.toml"})

    return tools


def detect_hook_layers(project_root: Path) -> dict:
    """Enforcement layers the project already has (section 5.6)."""
    pre_commit_framework = None
    pre_commit_config = _first_existing(
        project_root, [".pre-commit-config.yaml", ".pre-commit-config.yml"]
    )
    if pre_commit_config:
        pre_commit_framework = {"framework": "pre-commit", "config": pre_commit_config}
    elif (project_root / ".husky").is_dir():
        pre_commit_framework = {"framework": "husky", "config": ".husky"}
    else:
        lefthook_config = _first_existing(
            project_root, ["lefthook.yml", "lefthook.yaml", ".lefthook.yml"]
        )
        if lefthook_config:
            pre_commit_framework = {"framework": "lefthook", "config": lefthook_config}

    # Agent hooks: detected for dedupe/informational use only. pre-commit is the
    # primary wall (section 5.6) because it is git-native and host-agnostic;
    # agent hooks are host-tied, so this skill no longer generates them. Existing
    # ones are still surfaced so a re-run does not collide with them.
    agent_hooks = None
    for host, config_relative_path in _AGENT_HOST_HOOK_CONFIGS.items():
        config_path = project_root / config_relative_path
        if config_path.exists():
            settings = _load_json(config_path)
            agent_hooks = {
                "host": host,
                "config": config_relative_path,
                "hooks_configured": bool(settings.get("hooks")),
            }
            break

    ci_systems = []
    workflows_directory = project_root / ".github" / "workflows"
    if workflows_directory.is_dir() and any(workflows_directory.glob("*.y*ml")):
        ci_systems.append("github_actions")
    if (project_root / ".gitlab-ci.yml").exists():
        ci_systems.append("gitlab_ci")
    if (project_root / ".circleci" / "config.yml").exists():
        ci_systems.append("circleci")
    if (project_root / "Jenkinsfile").exists():
        ci_systems.append("jenkins")

    return {"agent_hooks": agent_hooks, "pre_commit": pre_commit_framework, "ci": ci_systems}


def detect_test_setup(project_root: Path) -> dict:
    frameworks: list[str] = []
    commands: list[str] = []
    package_data = _package_json(project_root)
    scripts_section = package_data.get("scripts")
    if isinstance(scripts_section, dict) and isinstance(scripts_section.get("test"), str):
        node_manager = detect_package_managers(project_root).get("node", "npm")
        commands.append(f"{node_manager} test")
    node_dependencies = _all_node_dependencies(package_data)
    for framework in ("jest", "vitest", "mocha"):
        if framework in node_dependencies:
            frameworks.append(framework)

    has_python_tests_directory = (project_root / "tests").is_dir() and _first_existing(
        project_root, _PYTHON_PROJECT_MARKERS
    )
    if "pytest" in _python_tools(project_root) or has_python_tests_directory:
        frameworks.append("pytest")
        commands.append("pytest")

    if (project_root / "Cargo.toml").exists():
        frameworks.append("cargo_test")
        commands.append("cargo test")
    if (project_root / "go.mod").exists():
        frameworks.append("go_test")
        commands.append("go test ./...")

    return {"frameworks": frameworks, "commands": commands}


def build_report(project_root: Path) -> dict:
    return {
        "project_root": project_root.resolve().as_posix(),
        "languages": detect_languages(project_root),
        "package_managers": detect_package_managers(project_root),
        "native_linters": detect_native_linters(project_root),
        "toolbelt": detect_toolbelt(project_root),
        "hook_layers": detect_hook_layers(project_root),
        "tests": detect_test_setup(project_root),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".", help="project root to inspect")
    args = parser.parse_args(argv)
    project_root = Path(args.project)
    if not project_root.is_dir():
        print(f"error: project root not found: {project_root}", file=sys.stderr)
        return 1
    print(json.dumps(build_report(project_root), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
