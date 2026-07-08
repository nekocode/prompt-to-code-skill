"""Tests for emit.py — deterministic writes plus the guardrails that never bend."""

import json

import emit
import pytest
from emit import apply_manifest


def manifest(*operations):
    return {"operations": list(operations)}


def apply_one(tmp_path, operation, dry_run=False):
    report = apply_manifest(tmp_path, manifest(operation), dry_run)
    return report["results"][0]["result"], report["failed"]


class TestWrite:
    def test_writes_new_file_creating_parents(self, tmp_path):
        result, failed = apply_one(
            tmp_path, {"op": "write", "path": "eslint-rules/no-npm.js", "content": "module x\n"}
        )
        assert (result, failed) == ("written", False)
        assert (tmp_path / "eslint-rules/no-npm.js").read_text() == "module x\n"

    def test_existing_file_is_a_conflict_by_default(self, tmp_path):
        (tmp_path / "a.txt").write_text("original")
        result, failed = apply_one(tmp_path, {"op": "write", "path": "a.txt", "content": "new"})
        assert failed is True
        assert "surface the conflict" in result
        assert (tmp_path / "a.txt").read_text() == "original"

    def test_skip_leaves_existing_file(self, tmp_path):
        (tmp_path / "a.txt").write_text("original")
        result, failed = apply_one(
            tmp_path, {"op": "write", "path": "a.txt", "content": "new", "if_exists": "skip"}
        )
        assert (result, failed) == ("skipped: already exists", False)
        assert (tmp_path / "a.txt").read_text() == "original"

    def test_explicit_replace(self, tmp_path):
        (tmp_path / "a.txt").write_text("original")
        result, failed = apply_one(
            tmp_path, {"op": "write", "path": "a.txt", "content": "new", "if_exists": "replace"}
        )
        assert (result, failed) == ("replaced", False)
        assert (tmp_path / "a.txt").read_text() == "new"

    def test_valid_json_content_is_written(self, tmp_path):
        result, failed = apply_one(
            tmp_path, {"op": "write", "path": "config.json", "content": '{"a": 1}\n'}
        )
        assert (result, failed) == ("written", False)

    def test_malformed_json_content_is_refused(self, tmp_path):
        result, failed = apply_one(
            tmp_path, {"op": "write", "path": "config.json", "content": "{broken"}
        )
        assert failed is True
        assert "not valid JSON" in result
        assert not (tmp_path / "config.json").exists()


class TestPathSafety:
    def test_absolute_path_is_refused(self, tmp_path):
        result, failed = apply_one(tmp_path, {"op": "write", "path": "/etc/passwd", "content": "x"})
        assert failed is True
        assert "absolute paths" in result

    def test_escape_via_dotdot_is_refused(self, tmp_path):
        result, failed = apply_one(
            tmp_path, {"op": "write", "path": "../outside.txt", "content": "x"}
        )
        assert failed is True
        assert "escapes the project root" in result

    def test_write_under_git_directory_is_refused(self, tmp_path):
        result, failed = apply_one(
            tmp_path, {"op": "write", "path": ".git/hooks/pre-commit", "content": "x"}
        )
        assert failed is True
        assert "working-tree diff" in result

    def test_write_under_skill_owned_directory_is_refused(self, tmp_path):
        result, failed = apply_one(
            tmp_path, {"op": "write", "path": ".prompt-to-code/state.json", "content": "{}"}
        )
        assert failed is True
        assert "owns no directory" in result


class TestSecretGuard:
    def test_secret_content_is_refused(self, tmp_path):
        result, failed = apply_one(
            tmp_path,
            {"op": "write", "path": "config.js", "content": "key = 'AKIAIOSFODNN7EXAMPLE'"},
        )
        assert failed is True
        assert "secret pattern" in result
        assert not (tmp_path / "config.js").exists()


class TestAppend:
    def test_creates_file_and_ensures_trailing_newline(self, tmp_path):
        result, _ = apply_one(tmp_path, {"op": "append", "path": "notes.txt", "content": "line"})
        assert result == "written"
        assert (tmp_path / "notes.txt").read_text() == "line\n"

    def test_appends_with_separator_when_missing_newline(self, tmp_path):
        (tmp_path / "notes.txt").write_text("first")
        result, _ = apply_one(tmp_path, {"op": "append", "path": "notes.txt", "content": "second"})
        assert result == "appended"
        assert (tmp_path / "notes.txt").read_text() == "first\nsecond\n"

    def test_append_to_newline_terminated_file(self, tmp_path):
        (tmp_path / "notes.txt").write_text("first\n")
        apply_one(tmp_path, {"op": "append", "path": "notes.txt", "content": "second\n"})
        assert (tmp_path / "notes.txt").read_text() == "first\nsecond\n"

    def test_rerun_is_idempotent(self, tmp_path):
        operation = {"op": "append", "path": "notes.txt", "content": "## generated section\n"}
        apply_one(tmp_path, operation)
        result, failed = apply_one(tmp_path, operation)
        assert (result, failed) == ("skipped: content already present", False)
        assert (tmp_path / "notes.txt").read_text().count("generated section") == 1

    def test_whitespace_only_content_is_appended_not_deduplicated(self, tmp_path):
        (tmp_path / "notes.txt").write_text("first\n")
        result, _ = apply_one(tmp_path, {"op": "append", "path": "notes.txt", "content": " \n"})
        assert result == "appended"

    def test_append_to_json_file_is_refused(self, tmp_path):
        (tmp_path / "settings.json").write_text("{}")
        result, failed = apply_one(
            tmp_path, {"op": "append", "path": "settings.json", "content": '{"a": 1}'}
        )
        assert failed is True
        assert "use json_merge" in result
        assert (tmp_path / "settings.json").read_text() == "{}"


class TestJsonMerge:
    def test_creates_new_json_file(self, tmp_path):
        result, _ = apply_one(
            tmp_path,
            {"op": "json_merge", "path": ".claude/settings.json", "value": {"hooks": {}}},
        )
        assert result == "merged"
        assert json.loads((tmp_path / ".claude/settings.json").read_text()) == {"hooks": {}}

    def test_deep_merge_dicts_and_lists(self, tmp_path):
        target = tmp_path / "settings.json"
        target.write_text(json.dumps({"hooks": {"PostToolUse": [{"matcher": "Edit"}]}, "a": 1}))
        result, failed = apply_one(
            tmp_path,
            {
                "op": "json_merge",
                "path": "settings.json",
                "value": {
                    "hooks": {"PostToolUse": [{"matcher": "Edit"}, {"matcher": "Write"}]},
                    "a": 1,
                },
            },
        )
        assert (result, failed) == ("merged", False)
        merged = json.loads(target.read_text())
        assert merged["hooks"]["PostToolUse"] == [{"matcher": "Edit"}, {"matcher": "Write"}]
        assert merged["a"] == 1

    def test_scalar_conflict_fails_and_keeps_existing(self, tmp_path):
        target = tmp_path / "settings.json"
        target.write_text(json.dumps({"model": "opus"}))
        result, failed = apply_one(
            tmp_path, {"op": "json_merge", "path": "settings.json", "value": {"model": "haiku"}}
        )
        assert failed is True
        assert "$.model" in result
        assert json.loads(target.read_text()) == {"model": "opus"}

    def test_invalid_existing_json_fails(self, tmp_path):
        (tmp_path / "broken.json").write_text("{nope")
        result, failed = apply_one(
            tmp_path, {"op": "json_merge", "path": "broken.json", "value": {"a": 1}}
        )
        assert failed is True
        assert "not valid JSON" in result

    def test_non_object_top_level_fails(self, tmp_path):
        (tmp_path / "list.json").write_text("[1]")
        result, failed = apply_one(
            tmp_path, {"op": "json_merge", "path": "list.json", "value": {"a": 1}}
        )
        assert failed is True
        assert "not a JSON object" in result

    def test_non_object_value_fails(self, tmp_path):
        result, failed = apply_one(
            tmp_path, {"op": "json_merge", "path": "x.json", "value": [1, 2]}
        )
        assert failed is True
        assert "must be an object" in result


class TestManifestHandling:
    def test_unknown_operation_fails(self, tmp_path):
        result, failed = apply_one(tmp_path, {"op": "delete", "path": "x"})
        assert failed is True
        assert "unknown operation" in result

    def test_manifest_without_operations_list_aborts(self, tmp_path):
        with pytest.raises(SystemExit):
            apply_manifest(tmp_path, {"operations": "nope"}, dry_run=False)

    def test_dry_run_validates_without_writing(self, tmp_path):
        result, failed = apply_one(
            tmp_path, {"op": "write", "path": "new.txt", "content": "safe"}, dry_run=True
        )
        assert (result, failed) == ("dry-run: validated", False)
        assert not (tmp_path / "new.txt").exists()

    def test_dry_run_still_catches_bad_paths(self, tmp_path):
        _, failed = apply_one(
            tmp_path, {"op": "write", "path": "../out.txt", "content": "x"}, dry_run=True
        )
        assert failed is True

    def test_dry_run_json_merge_has_no_content_to_guard(self, tmp_path):
        result, failed = apply_one(
            tmp_path, {"op": "json_merge", "path": "s.json", "value": {"a": 1}}, dry_run=True
        )
        assert (result, failed) == ("dry-run: validated", False)
        assert not (tmp_path / "s.json").exists()


class TestContract:
    """Opt-in product contract: a rule op must ship a paired test and a scope."""

    def _rule(self, **extra):
        return {"op": "write", "path": "rule.js", "content": "rule\n", "role": "rule", **extra}

    def _test(self):
        return {"op": "write", "path": "rule.test.js", "content": "test\n", "role": "test"}

    def test_rule_without_test_fails_and_writes_nothing(self, tmp_path):
        report = apply_manifest(
            tmp_path,
            {"operations": [self._rule(scope="**/*.js")], "contract": {}},
            dry_run=False,
        )
        assert report["failed"] is True
        assert "without a paired native test" in report["results"][0]["result"]
        assert not (tmp_path / "rule.js").exists()

    def test_rule_without_scope_fails(self, tmp_path):
        report = apply_manifest(
            tmp_path,
            {"operations": [self._rule(), self._test()], "contract": {}},
            dry_run=False,
        )
        assert report["failed"] is True
        assert "has no scope" in report["results"][0]["result"]
        assert not (tmp_path / "rule.js").exists()

    def test_rule_with_blank_scope_fails(self, tmp_path):
        report = apply_manifest(
            tmp_path,
            {"operations": [self._rule(scope="  "), self._test()], "contract": {}},
            dry_run=False,
        )
        assert report["failed"] is True
        assert "has no scope" in report["results"][0]["result"]

    def test_rule_with_test_and_scope_is_written(self, tmp_path):
        report = apply_manifest(
            tmp_path,
            {"operations": [self._rule(scope="**/*.js"), self._test()], "contract": {}},
            dry_run=False,
        )
        assert report["failed"] is False
        assert (tmp_path / "rule.js").read_text() == "rule\n"
        assert (tmp_path / "rule.test.js").read_text() == "test\n"

    def test_contract_without_rule_ops_passes(self, tmp_path):
        report = apply_manifest(
            tmp_path,
            {"operations": [{"op": "append", "path": "wire.txt", "content": "x"}], "contract": {}},
            dry_run=False,
        )
        assert report["failed"] is False
        assert (tmp_path / "wire.txt").exists()

    def test_role_ignored_without_contract_key(self, tmp_path):
        # No "contract" key → the contract check is skipped; role/scope are inert.
        report = apply_manifest(tmp_path, {"operations": [self._rule()]}, dry_run=False)
        assert report["failed"] is False
        assert (tmp_path / "rule.js").read_text() == "rule\n"

    def test_dry_run_still_catches_secrets(self, tmp_path):
        _, failed = apply_one(
            tmp_path,
            {"op": "append", "path": "a.txt", "content": "AKIAIOSFODNN7EXAMPLE"},
            dry_run=True,
        )
        assert failed is True


class TestMain:
    def test_manifest_from_file(self, tmp_path, capsys):
        manifest_file = tmp_path / "manifest.json"
        project = tmp_path / "project"
        project.mkdir()
        manifest_file.write_text(
            json.dumps(manifest({"op": "write", "path": "a.txt", "content": "hello\n"}))
        )
        exit_code = emit.main(["--project", str(project), "--manifest", str(manifest_file)])
        assert exit_code == 0
        report = json.loads(capsys.readouterr().out)
        assert report["results"][0]["result"] == "written"

    def test_manifest_from_stdin(self, tmp_path, monkeypatch):
        import io

        monkeypatch.setattr(
            "sys.stdin",
            io.StringIO(json.dumps(manifest({"op": "write", "path": "b.txt", "content": "x\n"}))),
        )
        exit_code = emit.main(["--project", str(tmp_path)])
        assert exit_code == 0
        assert (tmp_path / "b.txt").exists()

    def test_failed_operation_sets_exit_code(self, tmp_path):
        manifest_file = tmp_path / "manifest.json"
        manifest_file.write_text(json.dumps(manifest({"op": "nope", "path": "x"})))
        exit_code = emit.main(["--project", str(tmp_path), "--manifest", str(manifest_file)])
        assert exit_code == 1

    def test_invalid_manifest_json(self, tmp_path, capsys):
        manifest_file = tmp_path / "manifest.json"
        manifest_file.write_text("{broken")
        exit_code = emit.main(["--project", str(tmp_path), "--manifest", str(manifest_file)])
        assert exit_code == 1
        assert "not valid JSON" in capsys.readouterr().err

    def test_missing_project(self, tmp_path, capsys):
        exit_code = emit.main(["--project", str(tmp_path / "missing"), "--manifest", "x"])
        assert exit_code == 1
        assert "not found" in capsys.readouterr().err
