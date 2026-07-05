"""Intake adapters (ARCHITECTURE.md section 5.1).

Three adapters, all deterministic — no judgment happens here, the agent decides
later which signals are worth compiling:

- static (default): scan declared-rule files inside the current project
  (CLAUDE.md, AGENTS.md, style guides) and split them into raw signals.
- history (opt-in): batch-scan a conversation history library and extract
  user utterances. The caller (the agent) must ask the user before running
  this adapter; the script itself just reads what it is pointed at.
- text: normalize ad-hoc rule texts handed to the agent directly (e.g.
  slash-command arguments), so they cross the same boundary as everything else.

Every emitted signal is redacted at this boundary (ARCHITECTURE.md section 10).

Output (stdout, JSON):
    {"signals": [{"text", "refs", "source", "context"}...],
     "redaction_count": int, "scanned_files": [...]}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from redact import redact

# Declared-rule files worth scanning, relative to the project root.
# Glob patterns are allowed. Kept small and explicit on purpose: intake must
# stay predictable, and the agent can always feed extra files by path.
DECLARED_SOURCE_PATTERNS = [
    "CLAUDE.md",
    "AGENTS.md",
    ".cursorrules",
    ".cursor/rules/*.mdc",
    ".github/copilot-instructions.md",
    "CONTRIBUTING.md",
    "STYLE*.md",
    "docs/STYLE*.md",
    "docs/style*.md",
]

# Deterministic noise filters. Judgment about signal QUALITY belongs to the
# agent; these only drop fragments too short to ever be a rule, and cap very
# long utterances so a pasted log cannot flood the agent's context.
MINIMUM_SIGNAL_LENGTH = 8
MAXIMUM_SIGNAL_LENGTH = 2000

_HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET_PATTERN = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+\S")
_FENCE_PATTERN = re.compile(r"^\s*(```|~~~)")
_SYSTEM_REMINDER_PATTERN = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)


def _normalize(lines: list[str]) -> str:
    """Collapse a block of markdown lines into one whitespace-normalized string."""
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def _clip(text: str) -> str:
    if len(text) > MAXIMUM_SIGNAL_LENGTH:
        return text[:MAXIMUM_SIGNAL_LENGTH] + " ...[truncated]"
    return text


def _make_signal(
    lines: list[str], start_line: int, end_line: int, relative_path: str, headings: list[str]
) -> dict | None:
    text = _normalize(lines)
    if len(text) < MINIMUM_SIGNAL_LENGTH:
        return None
    return {
        "text": _clip(text),
        "refs": [f"{relative_path}:L{start_line}-L{end_line}"],
        "source": f"static:{relative_path}",
        "context": " > ".join(headings),
    }


def parse_markdown_signals(content: str, relative_path: str) -> list[dict]:
    """Split a declared-rule markdown file into per-item raw signals.

    Each list item and each paragraph becomes one signal, tagged with its
    heading path as context. Fenced code blocks are skipped: they are examples,
    and the agent can open the file via refs when it needs them.
    """
    signals: list[dict] = []
    headings: list[str] = []
    block_lines: list[str] = []
    block_start = 0
    inside_fence = False

    def flush(end_line: int) -> None:
        nonlocal block_lines
        if block_lines:
            signal = _make_signal(block_lines, block_start, end_line, relative_path, headings)
            if signal:
                signals.append(signal)
            block_lines = []

    content_lines = content.splitlines()
    for line_number, line in enumerate(content_lines, start=1):
        if _FENCE_PATTERN.match(line):
            flush(line_number - 1)
            inside_fence = not inside_fence
            continue
        if inside_fence:
            continue

        heading_match = _HEADING_PATTERN.match(line)
        if heading_match:
            flush(line_number - 1)
            level = len(heading_match.group(1))
            del headings[level - 1 :]
            headings.extend([""] * (level - 1 - len(headings)))
            headings.append(heading_match.group(2).strip())
            continue

        if not line.strip():
            flush(line_number - 1)
            continue

        if _BULLET_PATTERN.match(line):
            # A new bullet starts its own signal; nested lines below it
            # (deeper indent, no bullet) stay attached as continuation.
            flush(line_number - 1)
            block_start = line_number
            block_lines = [line]
        else:
            if not block_lines:
                block_start = line_number
            block_lines.append(line)

    flush(len(content_lines))
    return signals


def collect_static_signals(project_root: Path) -> tuple[list[dict], list[str]]:
    signals: list[dict] = []
    scanned: list[str] = []
    seen: set[Path] = set()
    for pattern in DECLARED_SOURCE_PATTERNS:
        for path in sorted(project_root.glob(pattern)):
            if path in seen or not path.is_file():
                continue
            seen.add(path)
            relative_path = path.relative_to(project_root).as_posix()
            scanned.append(relative_path)
            signals.extend(parse_markdown_signals(path.read_text(errors="replace"), relative_path))
    return signals, scanned


# Claude Code's session library; the per-project subdirectory is the project
# path with '/' and '.' munged to '-'. Other hosts pass --history-root instead
# (the library location is a host-specific adapter detail, section 5.1). The
# JSONL entry shape parsed below is Claude Code's as well — supporting another
# host's format means extending _extract_message_text.
_CLAUDE_HISTORY_BASE = Path.home() / ".claude" / "projects"


def default_claude_history_root(project_root: Path) -> Path:
    munged = re.sub(r"[/.]", "-", project_root.resolve().as_posix())
    return _CLAUDE_HISTORY_BASE / munged


def _extract_message_text(message: dict) -> str | None:
    """Pull plain user-authored text out of one user entry's message.

    Tool results, slash-command echoes, and harness-injected reminders are
    data about the session, not user preference — drop them.
    """
    content = message.get("content")
    if isinstance(content, str):
        parts = [content]
    elif isinstance(content, list):
        parts = [
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        ]
    else:
        return None
    text = _SYSTEM_REMINDER_PATTERN.sub("", "\n".join(parts)).strip()
    if not text or "<command-name>" in text or text.startswith(("Caveat:", "[Request interrupted")):
        return None
    return text


def collect_history_signals(
    history_root: Path, session_limit: int | None
) -> tuple[list[dict], list[str]]:
    session_files = list(history_root.rglob("*.jsonl"))
    if session_limit is None:
        session_files.sort()
    else:
        # Most recently modified sessions first when a limit is requested.
        session_files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
        session_files = session_files[:session_limit]
    signals: list[dict] = []
    scanned: list[str] = []
    for session_file in session_files:
        scanned.append(session_file.as_posix())
        turn_index = 0
        # Streamed line by line: session files can be large.
        with session_file.open(errors="replace") as session_handle:
            for line in session_handle:
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict):
                    continue
                if entry.get("type") != "user" or entry.get("isMeta"):
                    continue
                turn_index += 1
                text = _extract_message_text(entry.get("message") or {})
                if text is None or len(text) < MINIMUM_SIGNAL_LENGTH:
                    continue
                signals.append(
                    {
                        "text": _clip(text),
                        "refs": [f"{session_file.stem}#turn{turn_index}"],
                        "source": f"history:{session_file.name}",
                        "context": "",
                    }
                )
    return signals, scanned


def collect_text_signals(texts: list[str], source: str) -> list[dict]:
    """Normalize ad-hoc rule texts (e.g. slash-command arguments) into signals.

    User-supplied text is an intake like any other: routing it through here
    (instead of the agent treating it informally) guarantees it crosses the
    same redaction boundary as file and history signals.
    """
    signals: list[dict] = []
    for index, text in enumerate(texts, start=1):
        normalized = re.sub(r"\s+", " ", text).strip()
        if len(normalized) < MINIMUM_SIGNAL_LENGTH:
            continue
        signals.append(
            {
                "text": _clip(normalized),
                "refs": [f"{source}#{index}"],
                "source": source,
                "context": "",
            }
        )
    return signals


def _redact_signals(signals: list[dict]) -> int:
    total = 0
    for signal in signals:
        signal["text"], count = redact(signal["text"])
        total += count
    return total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="adapter", required=True)

    static_parser = subparsers.add_parser("static", help="scan declared-rule files (default path)")
    static_parser.add_argument("--project", default=".", help="project root to scan")

    history_parser = subparsers.add_parser(
        "history", help="batch-scan conversation history (opt-in; ask the user first)"
    )
    history_parser.add_argument(
        "--history-root",
        default=None,
        help="directory containing session .jsonl files; defaults to Claude Code's"
        " session directory for --project (other hosts must pass this)",
    )
    history_parser.add_argument(
        "--project", default=".", help="project whose Claude Code history to scan"
    )
    history_parser.add_argument(
        "--limit-sessions", type=int, default=None, help="only scan the N most recent sessions"
    )

    text_parser = subparsers.add_parser(
        "text", help="normalize ad-hoc rule texts (e.g. slash-command arguments) into signals"
    )
    text_parser.add_argument("texts", nargs="+", help="one rule text per argument")
    text_parser.add_argument("--source", default="user:command", help="signal source label")

    args = parser.parse_args(argv)

    if args.adapter == "static":
        project_root = Path(args.project)
        if not project_root.is_dir():
            print(f"error: project root not found: {project_root}", file=sys.stderr)
            return 1
        signals, scanned = collect_static_signals(project_root)
    elif args.adapter == "history":
        history_root = (
            Path(args.history_root)
            if args.history_root
            else default_claude_history_root(Path(args.project))
        )
        if not history_root.is_dir():
            print(f"error: history root not found: {history_root}", file=sys.stderr)
            return 1
        signals, scanned = collect_history_signals(history_root, args.limit_sessions)
    else:
        signals, scanned = collect_text_signals(args.texts, args.source), []

    redaction_count = _redact_signals(signals)
    print(
        json.dumps(
            {"signals": signals, "redaction_count": redaction_count, "scanned_files": scanned},
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
