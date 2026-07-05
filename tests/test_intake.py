"""Tests for intake.py — static and history adapters, redaction at the boundary."""

import json
import os

import intake
import pytest
from intake import (
    collect_history_signals,
    collect_static_signals,
    default_claude_history_root,
    parse_markdown_signals,
)


def run_main(capsys, argv):
    exit_code = intake.main(argv)
    captured = capsys.readouterr()
    return exit_code, captured


class TestParseMarkdown:
    def test_bullets_paragraphs_and_heading_context(self):
        content = (
            "# Rules\n"
            "\n"
            "Intro paragraph about conventions in this repository.\n"
            "\n"
            "## Style\n"
            "- use pnpm, never npm\n"
            "- files must stay short\n"
            "  and focused on one concern\n"
        )
        signals = parse_markdown_signals(content, "CLAUDE.md")
        texts = [signal["text"] for signal in signals]
        assert texts == [
            "Intro paragraph about conventions in this repository.",
            "- use pnpm, never npm",
            "- files must stay short and focused on one concern",
        ]
        assert signals[0]["context"] == "Rules"
        assert signals[1]["context"] == "Rules > Style"
        assert signals[1]["refs"] == ["CLAUDE.md:L6-L6"]
        assert signals[2]["refs"] == ["CLAUDE.md:L7-L8"]
        assert signals[1]["source"] == "static:CLAUDE.md"

    def test_fenced_code_blocks_are_skipped(self):
        content = "Rule before the fence lives here.\n```js\nconst forbidden = 1\n```\n"
        signals = parse_markdown_signals(content, "AGENTS.md")
        assert len(signals) == 1
        assert "forbidden" not in signals[0]["text"]

    def test_short_fragments_are_dropped(self):
        signals = parse_markdown_signals("- ok\n", "CLAUDE.md")
        assert signals == []

    def test_long_text_is_truncated(self):
        content = "word " * 800
        signals = parse_markdown_signals(content, "CLAUDE.md")
        assert len(signals) == 1
        assert signals[0]["text"].endswith("...[truncated]")
        assert len(signals[0]["text"]) <= intake.MAXIMUM_SIGNAL_LENGTH + len(" ...[truncated]")

    def test_heading_level_jump_pads_context(self):
        content = "# Top\n### Deep\nA rule sitting under a skipped heading level.\n"
        signals = parse_markdown_signals(content, "CLAUDE.md")
        assert signals[0]["context"] == "Top >  > Deep"

    def test_deeper_heading_replaced_by_shallower(self):
        content = "# A\n## B\n# C\nRule text under the second top heading.\n"
        signals = parse_markdown_signals(content, "CLAUDE.md")
        assert signals[0]["context"] == "C"


class TestStaticAdapter:
    def test_scans_declared_files_in_order(self, tmp_path):
        (tmp_path / "CLAUDE.md").write_text("- always run the linter before finishing\n")
        (tmp_path / "AGENTS.md").write_text("- respond in English in code comments\n")
        rules_directory = tmp_path / ".cursor" / "rules"
        rules_directory.mkdir(parents=True)
        (rules_directory / "team.mdc").write_text("- avoid one-letter variable names\n")
        signals, scanned = collect_static_signals(tmp_path)
        assert scanned == ["CLAUDE.md", "AGENTS.md", ".cursor/rules/team.mdc"]
        assert len(signals) == 3

    def test_directory_matching_pattern_is_ignored(self, tmp_path):
        (tmp_path / "STYLE-GUIDE.md").mkdir()
        signals, scanned = collect_static_signals(tmp_path)
        assert scanned == []
        assert signals == []

    def test_duplicate_glob_matches_scanned_once(self, tmp_path, monkeypatch):
        monkeypatch.setattr(intake, "DECLARED_SOURCE_PATTERNS", ["CLAUDE.md", "CLAUDE*.md"])
        (tmp_path / "CLAUDE.md").write_text("- one single declared rule here\n")
        signals, scanned = collect_static_signals(tmp_path)
        assert scanned == ["CLAUDE.md"]
        assert len(signals) == 1


def write_session(path, entries):
    path.write_text("\n".join(json.dumps(entry) for entry in entries))


def user_entry(text, **extra):
    return {"type": "user", "message": {"role": "user", "content": text}, **extra}


class TestHistoryAdapter:
    def test_extracts_user_text_and_turn_refs(self, tmp_path):
        session = tmp_path / "session-a.jsonl"
        write_session(
            session,
            [
                user_entry("please always use uv for python dependency management"),
                {"type": "assistant", "message": {"content": "ok"}},
                user_entry(
                    [
                        {"type": "text", "text": "no, run the tests before you claim success"},
                        {"type": "tool_result", "content": "ignored tool payload"},
                    ]
                ),
            ],
        )
        signals, scanned = collect_history_signals(tmp_path, None)
        assert scanned == [session.as_posix()]
        assert [signal["refs"] for signal in signals] == [
            ["session-a#turn1"],
            ["session-a#turn2"],
        ]
        assert signals[1]["text"] == "no, run the tests before you claim success"
        assert signals[0]["source"] == "history:session-a.jsonl"

    def test_noise_entries_are_dropped_but_still_count_turns(self, tmp_path):
        write_session(
            tmp_path / "s.jsonl",
            [
                user_entry("<command-name>/clear</command-name>"),
                user_entry("Caveat: local command output below"),
                user_entry("[Request interrupted by user]"),
                user_entry("meta text that is long enough", isMeta=True),
                user_entry({"unexpected": "shape"}),
                user_entry("short"),
                user_entry("<system-reminder>injected</system-reminder>"),
                {"type": "user", "message": {}},
                user_entry("real preference: keep functions under forty lines"),
            ],
        )
        signals, _ = collect_history_signals(tmp_path, None)
        assert len(signals) == 1
        # All non-isMeta user entries advance the turn count, even discarded ones.
        assert signals[0]["refs"] == ["s#turn8"]

    def test_broken_and_non_dict_lines_are_skipped(self, tmp_path):
        session = tmp_path / "s.jsonl"
        session.write_text('not json\n[1, 2]\n"a string"\n')
        signals, scanned = collect_history_signals(tmp_path, None)
        assert signals == []
        assert scanned == [session.as_posix()]

    def test_session_limit_takes_most_recent(self, tmp_path):
        old = tmp_path / "old.jsonl"
        new = tmp_path / "new.jsonl"
        write_session(old, [user_entry("older preference about formatting")])
        write_session(new, [user_entry("newer preference about naming")])
        os.utime(old, (1000, 1000))
        os.utime(new, (2000, 2000))
        signals, scanned = collect_history_signals(tmp_path, 1)
        assert scanned == [new.as_posix()]
        assert len(signals) == 1


class TestTextAdapter:
    def test_normalizes_and_indexes_texts(self):
        signals = intake.collect_text_signals(["always  use\tuv for python", "no"], "user:command")
        assert len(signals) == 1
        assert signals[0] == {
            "text": "always use uv for python",
            "refs": ["user:command#1"],
            "source": "user:command",
            "context": "",
        }

    def test_main_text_run_redacts(self, capsys):
        exit_code, captured = run_main(
            capsys, ["text", "--source", "user:chat", "enforce that token = abcd1234efgh5678"]
        )
        assert exit_code == 0
        report = json.loads(captured.out)
        assert report["redaction_count"] == 1
        assert report["signals"][0]["source"] == "user:chat"
        assert report["scanned_files"] == []


class TestMain:
    def test_static_run_redacts_and_reports(self, tmp_path, capsys):
        (tmp_path / "CLAUDE.md").write_text("- deploy token = abcd1234efgh5678 stays out\n")
        exit_code, captured = run_main(capsys, ["static", "--project", str(tmp_path)])
        assert exit_code == 0
        report = json.loads(captured.out)
        assert report["redaction_count"] == 1
        assert "[REDACTED:assigned_secret]" in report["signals"][0]["text"]

    def test_static_missing_project_fails(self, tmp_path, capsys):
        exit_code, captured = run_main(capsys, ["static", "--project", str(tmp_path / "missing")])
        assert exit_code == 1
        assert "not found" in captured.err

    def test_history_run(self, tmp_path, capsys):
        write_session(tmp_path / "s.jsonl", [user_entry("always write commit messages in English")])
        exit_code, captured = run_main(capsys, ["history", "--history-root", str(tmp_path)])
        assert exit_code == 0
        report = json.loads(captured.out)
        assert len(report["signals"]) == 1

    def test_history_missing_root_fails(self, tmp_path, capsys):
        exit_code, captured = run_main(
            capsys, ["history", "--history-root", str(tmp_path / "missing")]
        )
        assert exit_code == 1
        assert "not found" in captured.err

    def test_history_root_defaults_to_claude_sessions_directory(
        self, tmp_path, capsys, monkeypatch
    ):
        project = tmp_path / "work" / "my.app"
        project.mkdir(parents=True)
        history_base = tmp_path / "claude-projects"
        monkeypatch.setattr(intake, "_CLAUDE_HISTORY_BASE", history_base)
        derived_root = default_claude_history_root(project)
        derived_root.mkdir(parents=True)
        write_session(derived_root / "s.jsonl", [user_entry("prefer explicit variable names")])
        exit_code, captured = run_main(capsys, ["history", "--project", str(project)])
        assert exit_code == 0
        assert len(json.loads(captured.out)["signals"]) == 1

    def test_default_history_root_munges_slashes_and_dots(self, tmp_path, monkeypatch):
        monkeypatch.setattr(intake, "_CLAUDE_HISTORY_BASE", tmp_path)
        derived_root = default_claude_history_root(tmp_path / "work" / "my.app")
        assert derived_root.parent == tmp_path
        assert "/" not in derived_root.name
        assert "." not in derived_root.name
        assert derived_root.name.endswith("-work-my-app")

    def test_adapter_argument_is_required(self):
        with pytest.raises(SystemExit):
            intake.main([])
