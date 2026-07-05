"""Tests for redact.py — every secret pattern must be caught."""

import pytest
from redact import contains_secret, redact


@pytest.mark.parametrize(
    ("kind", "sample"),
    [
        (
            "private_key",
            "-----BEGIN RSA PRIVATE KEY-----\nMIIEow...\n-----END RSA PRIVATE KEY-----",
        ),
        ("aws_access_key", "key AKIAIOSFODNN7EXAMPLE in config"),
        ("github_token", "ghp_abcdefghijklmnopqrstuvwxyz0123456789"),
        ("github_token", "github_pat_11ABCDEFG0123456789abcdef"),
        ("slack_token", "xoxb-123456789012-abcdefghij"),
        ("anthropic_key", "sk-ant-api03-abcdefghijklmnopqrst"),
        ("openai_key", "sk-abcdefghijklmnopqrstuvwxyz"),
        ("jwt", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.SflKxwRJSMeKKF2QT4"),
        ("url_credentials", "postgres://admin:hunter22@db.example.com/app"),
        ("bearer_token", "Authorization: Bearer abcdef1234567890XYZ"),
        ("assigned_secret", 'api_key = "0123456789abcdef"'),
        ("assigned_secret", "password: supersecret99"),
    ],
)
def test_redacts_each_secret_kind(kind, sample):
    redacted, count = redact(sample)
    assert count >= 1
    assert f"[REDACTED:{kind}]" in redacted


def test_clean_text_passes_through_unchanged():
    text = "Always use pnpm instead of npm for installing dependencies."
    redacted, count = redact(text)
    assert redacted == text
    assert count == 0


def test_multiple_secrets_are_all_counted():
    text = "AKIAIOSFODNN7EXAMPLE and xoxb-123456789012-abcdefghij"
    redacted, count = redact(text)
    assert count == 2
    assert "AKIA" not in redacted
    assert "xoxb" not in redacted


def test_contains_secret():
    assert contains_secret("token = deadbeef1234")
    assert not contains_secret("use tabs, not spaces")
