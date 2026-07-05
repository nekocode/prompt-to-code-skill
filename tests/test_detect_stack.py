"""Tests for detect_stack.py — every detector branch against fixture projects."""

import json

import detect_stack
from detect_stack import (
    build_report,
    detect_hook_layers,
    detect_languages,
    detect_native_linters,
    detect_package_managers,
    detect_test_setup,
    detect_toolbelt,
)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


class TestLanguagesAndPackageManagers:
    def test_all_languages(self, tmp_path):
        (tmp_path / "package.json").write_text("{}")
        (tmp_path / "tsconfig.json").write_text("{}")
        (tmp_path / "pyproject.toml").write_text("")
        (tmp_path / "Cargo.toml").write_text("")
        (tmp_path / "go.mod").write_text("module example\n")
        assert detect_languages(tmp_path) == ["javascript", "typescript", "python", "rust", "go"]

    def test_empty_project(self, tmp_path):
        assert detect_languages(tmp_path) == []
        assert detect_package_managers(tmp_path) == {}

    def test_lockfiles_map_to_managers(self, tmp_path):
        (tmp_path / "pnpm-lock.yaml").write_text("")
        (tmp_path / "uv.lock").write_text("")
        assert detect_package_managers(tmp_path) == {"node": "pnpm", "python": "uv"}

    def test_first_matching_lock_wins(self, tmp_path):
        (tmp_path / "yarn.lock").write_text("")
        (tmp_path / "package-lock.json").write_text("")
        (tmp_path / "requirements.txt").write_text("")
        assert detect_package_managers(tmp_path) == {"node": "yarn", "python": "pip"}


class TestNativeLinters:
    def test_eslint_flat_config(self, tmp_path):
        (tmp_path / "eslint.config.js").write_text("export default []\n")
        assert detect_native_linters(tmp_path) == [
            {"backend": "eslint", "config": "eslint.config.js", "flat": True}
        ]

    def test_eslint_legacy_config(self, tmp_path):
        (tmp_path / ".eslintrc.json").write_text("{}")
        assert detect_native_linters(tmp_path) == [
            {"backend": "eslint", "config": ".eslintrc.json", "flat": False}
        ]

    def test_biome(self, tmp_path):
        (tmp_path / "biome.json").write_text("{}")
        assert detect_native_linters(tmp_path)[0]["backend"] == "biome"

    def test_ruff_via_pyproject(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text("[tool.ruff]\nline-length = 100\n")
        assert detect_native_linters(tmp_path) == [{"backend": "ruff", "config": "pyproject.toml"}]

    def test_ruff_via_own_config_file(self, tmp_path):
        (tmp_path / "ruff.toml").write_text("")
        assert detect_native_linters(tmp_path) == [{"backend": "ruff", "config": "ruff.toml"}]

    def test_flake8(self, tmp_path):
        (tmp_path / ".flake8").write_text("[flake8]\n")
        assert detect_native_linters(tmp_path) == [{"backend": "flake8", "config": ".flake8"}]

    def test_clippy_with_and_without_config(self, tmp_path):
        (tmp_path / "Cargo.toml").write_text("[package]\nname = 'x'\n")
        assert detect_native_linters(tmp_path) == [{"backend": "clippy", "config": "Cargo.toml"}]
        (tmp_path / "clippy.toml").write_text("")
        assert detect_native_linters(tmp_path) == [{"backend": "clippy", "config": "clippy.toml"}]

    def test_golangci_preferred_over_go_vet(self, tmp_path):
        (tmp_path / "go.mod").write_text("module example\n")
        assert detect_native_linters(tmp_path) == [{"backend": "go_vet", "config": "go.mod"}]
        (tmp_path / ".golangci.yml").write_text("")
        assert detect_native_linters(tmp_path) == [
            {"backend": "golangci_lint", "config": ".golangci.yml"}
        ]

    def test_invalid_pyproject_is_tolerated(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text("not [valid toml")
        assert detect_native_linters(tmp_path) == []

    def test_header_scan_fallback_without_tomllib(self, tmp_path, monkeypatch):
        # Simulate Python < 3.11 where the tomllib import failed.
        monkeypatch.setattr(detect_stack, "tomllib", None)
        (tmp_path / "pyproject.toml").write_text(
            "[project]\nname = 'x'\n\n[tool.ruff]\nline-length = 100\n[tool.pytest.ini_options]\n"
        )
        assert detect_native_linters(tmp_path) == [{"backend": "ruff", "config": "pyproject.toml"}]
        assert "pytest" in detect_stack.detect_test_setup(tmp_path)["frameworks"]

    def test_header_scan_of_toolless_pyproject(self, tmp_path, monkeypatch):
        monkeypatch.setattr(detect_stack, "tomllib", None)
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
        assert detect_native_linters(tmp_path) == []

    def test_pyproject_with_non_dict_tool_section(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text('tool = "oops"\n')
        assert detect_native_linters(tmp_path) == []


class TestToolbelt:
    def test_empty(self, tmp_path):
        assert detect_toolbelt(tmp_path) == []

    def test_config_file_detection(self, tmp_path):
        (tmp_path / "sgconfig.yml").write_text("")
        (tmp_path / ".semgrep.yml").write_text("")
        (tmp_path / ".gitleaks.toml").write_text("")
        (tmp_path / ".secrets.baseline").write_text("{}")
        (tmp_path / ".dependency-cruiser.js").write_text("")
        (tmp_path / ".importlinter").write_text("")
        tool_names = [entry["tool"] for entry in detect_toolbelt(tmp_path)]
        assert tool_names == [
            "ast_grep",
            "semgrep",
            "gitleaks",
            "detect_secrets",
            "dependency_cruiser",
            "import_linter",
        ]

    def test_dependency_declaration_detection(self, tmp_path):
        write_json(
            tmp_path / "package.json",
            {
                "devDependencies": {"@ast-grep/cli": "^0.30.0"},
                "dependencies": {"dependency-cruiser": "^16.0.0"},
            },
        )
        (tmp_path / "pyproject.toml").write_text("[tool.importlinter]\nroot_package = 'app'\n")
        tool_names = [entry["tool"] for entry in detect_toolbelt(tmp_path)]
        assert tool_names == ["ast_grep", "dependency_cruiser", "import_linter"]

    def test_invalid_package_json_is_tolerated(self, tmp_path):
        (tmp_path / "package.json").write_text("{broken")
        assert detect_toolbelt(tmp_path) == []

    def test_non_dict_package_json_is_tolerated(self, tmp_path):
        (tmp_path / "package.json").write_text("[]")
        assert detect_toolbelt(tmp_path) == []

    def test_non_dict_dependencies_section_is_tolerated(self, tmp_path):
        write_json(tmp_path / "package.json", {"dependencies": ["not-a-dict"]})
        assert detect_toolbelt(tmp_path) == []


class TestHookLayers:
    def test_all_layers_absent(self, tmp_path):
        layers = detect_hook_layers(tmp_path)
        assert layers == {"agent_hooks": None, "pre_commit": None, "ci": []}

    def test_pre_commit_framework(self, tmp_path):
        (tmp_path / ".pre-commit-config.yaml").write_text("repos: []\n")
        assert detect_hook_layers(tmp_path)["pre_commit"] == {
            "framework": "pre-commit",
            "config": ".pre-commit-config.yaml",
        }

    def test_husky(self, tmp_path):
        (tmp_path / ".husky").mkdir()
        assert detect_hook_layers(tmp_path)["pre_commit"]["framework"] == "husky"

    def test_lefthook(self, tmp_path):
        (tmp_path / "lefthook.yml").write_text("")
        assert detect_hook_layers(tmp_path)["pre_commit"]["framework"] == "lefthook"

    def test_claude_agent_hooks(self, tmp_path):
        write_json(tmp_path / ".claude" / "settings.json", {"hooks": {"PostToolUse": []}})
        agent_hooks = detect_hook_layers(tmp_path)["agent_hooks"]
        assert agent_hooks["hooks_configured"] is True

    def test_claude_settings_without_hooks(self, tmp_path):
        write_json(tmp_path / ".claude" / "settings.json", {})
        assert detect_hook_layers(tmp_path)["agent_hooks"]["hooks_configured"] is False

    def test_ci_systems(self, tmp_path):
        workflows = tmp_path / ".github" / "workflows"
        workflows.mkdir(parents=True)
        (workflows / "test.yml").write_text("")
        (tmp_path / ".gitlab-ci.yml").write_text("")
        (tmp_path / ".circleci").mkdir()
        (tmp_path / ".circleci" / "config.yml").write_text("")
        (tmp_path / "Jenkinsfile").write_text("")
        assert detect_hook_layers(tmp_path)["ci"] == [
            "github_actions",
            "gitlab_ci",
            "circleci",
            "jenkins",
        ]

    def test_empty_workflows_directory_is_not_ci(self, tmp_path):
        (tmp_path / ".github" / "workflows").mkdir(parents=True)
        assert detect_hook_layers(tmp_path)["ci"] == []


class TestTestSetup:
    def test_node_test_script_and_framework(self, tmp_path):
        write_json(
            tmp_path / "package.json",
            {"scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "^2"}},
        )
        setup = detect_test_setup(tmp_path)
        assert setup == {"frameworks": ["vitest"], "commands": ["npm test"]}

    def test_non_string_test_script_yields_no_command(self, tmp_path):
        write_json(tmp_path / "package.json", {"scripts": {"test": {"cmd": "x"}}})
        assert detect_test_setup(tmp_path)["commands"] == []

    def test_test_command_uses_detected_package_manager(self, tmp_path):
        write_json(tmp_path / "package.json", {"scripts": {"test": "vitest run"}})
        (tmp_path / "yarn.lock").write_text("")
        assert detect_test_setup(tmp_path)["commands"] == ["yarn test"]

    def test_pytest_via_tool_section(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\n")
        setup = detect_test_setup(tmp_path)
        assert setup == {"frameworks": ["pytest"], "commands": ["pytest"]}

    def test_pytest_via_tests_directory(self, tmp_path):
        (tmp_path / "pyproject.toml").write_text("")
        (tmp_path / "tests").mkdir()
        assert "pytest" in detect_test_setup(tmp_path)["frameworks"]

    def test_cargo_and_go(self, tmp_path):
        (tmp_path / "Cargo.toml").write_text("")
        (tmp_path / "go.mod").write_text("module example\n")
        setup = detect_test_setup(tmp_path)
        assert setup["frameworks"] == ["cargo_test", "go_test"]
        assert setup["commands"] == ["cargo test", "go test ./..."]

    def test_empty_project(self, tmp_path):
        assert detect_test_setup(tmp_path) == {"frameworks": [], "commands": []}


class TestMain:
    def test_full_report(self, tmp_path, capsys):
        (tmp_path / "eslint.config.js").write_text("export default []\n")
        write_json(tmp_path / "package.json", {})
        exit_code = detect_stack.main(["--project", str(tmp_path)])
        assert exit_code == 0
        report = json.loads(capsys.readouterr().out)
        assert report["languages"] == ["javascript"]
        assert report["native_linters"][0]["backend"] == "eslint"
        assert report["project_root"] == tmp_path.resolve().as_posix()

    def test_missing_project_fails(self, tmp_path, capsys):
        exit_code = detect_stack.main(["--project", str(tmp_path / "missing")])
        assert exit_code == 1
        assert "not found" in capsys.readouterr().err

    def test_build_report_shape(self, tmp_path):
        report = build_report(tmp_path)
        assert set(report) == {
            "project_root",
            "languages",
            "package_managers",
            "native_linters",
            "toolbelt",
            "hook_layers",
            "tests",
        }
