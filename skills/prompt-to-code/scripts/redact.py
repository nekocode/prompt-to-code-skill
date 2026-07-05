"""Secret redaction at the intake boundary (ARCHITECTURE.md section 10).

Redaction runs where text enters the pipeline (intake) and again where text
leaves it (emit), so raw secrets can never reach generated code, tests,
commit messages, or logs. The bias is deliberate: over-redacting a benign
string is acceptable, leaking a credential is not.
"""

from __future__ import annotations

import re

# Order matters: multi-line blocks first, then provider-specific token shapes,
# then the generic assignment pattern (widest net, most false-positive prone).
# A provider token replaced early cannot be half-matched by a later pattern.
_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "private_key",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
    ),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    (
        "github_token",
        re.compile(
            r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{22,}\b"
        ),
    ),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    (
        "jwt",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b"),
    ),
    # user:password inside a URL authority, e.g. https://user:pass@host
    ("url_credentials", re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._+/=-]{16,}")),
    # `api_key = "...."` style assignments. Catches benign strings too
    # (e.g. `token = os.environ`); that trade-off is intentional, see module doc.
    (
        "assigned_secret",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|token|passwd|password|credential)s?"
            r"\s*[:=]\s*[\"']?[A-Za-z0-9._+/=-]{8,}[\"']?"
        ),
    ),
]


def redact(text: str) -> tuple[str, int]:
    """Replace secret-shaped substrings with [REDACTED:<kind>] markers.

    Returns the redacted text and the number of replacements made.
    """
    total_replacements = 0
    for kind, pattern in _SECRET_PATTERNS:
        text, count = pattern.subn(f"[REDACTED:{kind}]", text)
        total_replacements += count
    return text, total_replacements


def contains_secret(text: str) -> bool:
    """True if any secret pattern matches; used by emit as a final write guard."""
    return any(pattern.search(text) for _, pattern in _SECRET_PATTERNS)
