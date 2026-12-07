"""Unit tests for evidence-log parsing and the anti-fake rules."""
from datetime import timezone

from handoffcheck.evidence import parse_evidence_log, parse_iso8601

GOOD_LOG = """started_at: 2026-12-06T11:00:00+08:00
command: clash-verge --list
node-a: latency 12ms
connected to 127.0.0.1:9097
exit_code: 0
"""


def test_parse_iso8601_with_offset():
    dt = parse_iso8601("2026-12-06T10:00:00+08:00")
    assert dt is not None
    assert dt.utcoffset().total_seconds() == 8 * 3600


def test_parse_iso8601_with_z():
    dt = parse_iso8601("2026-12-06T02:00:00Z")
    assert dt is not None
    assert dt.tzinfo == timezone.utc


def test_parse_iso8601_invalid_returns_none():
    assert parse_iso8601("not a date") is None
    assert parse_iso8601("") is None
    assert parse_iso8601("2026-13-40T99:99:99") is None


def test_good_log_parses():
    log = parse_evidence_log("run.txt", GOOD_LOG)
    assert log.started_at is not None
    assert log.started_at_raw == "2026-12-06T11:00:00+08:00"
    assert log.command == "clash-verge --list"
    assert log.exit_code == 0
    assert log.has_raw_output
    assert not log.is_summary_only
    assert not log.is_exit_code_only
    assert log.found_markers == []


def test_summary_only_log():
    # Only a summary sentence: it counts as a raw output line, but it
    # carries none of the structured evidence (no started_at, command,
    # or exit code) — so dimension D still fails on those.
    log = parse_evidence_log("run.txt", "All tests pass. Done.\n")
    assert log.raw_output_lines == ["All tests pass. Done."]
    assert log.started_at is None
    assert log.command is None
    assert log.exit_code is None


def test_fields_only_log_is_summary_only():
    # Structured fields but no raw output at all: summary only.
    log = parse_evidence_log(
        "run.txt",
        "started_at: 2026-12-06T11:00:00+08:00\n"
        "command: app --list\n"
        "exit_code: 0\n",
    )
    assert log.is_summary_only
    assert log.is_exit_code_only
    assert log.started_at is not None
    assert log.command == "app --list"
    assert log.exit_code == 0


def test_exit_code_only_log():
    log = parse_evidence_log("run.txt", "exit_code: 0\n")
    assert log.is_exit_code_only
    assert log.exit_code == 0
    assert not log.has_raw_output


def test_offline_marker_detected():
    log = parse_evidence_log(
        "run.txt",
        "started_at: 2026-12-06T11:00:00+08:00\n"
        "command: app --list\n"
        "running in OFFLINE mode\n"
        "exit_code: 0\n",
    )
    assert "offline" in log.found_markers


def test_mock_marker_detected():
    log = parse_evidence_log(
        "run.txt",
        "started_at: 2026-12-06T11:00:00+08:00\n"
        "command: app --list\n"
        "mock server responded OK\n"
        "exit_code: 0\n",
    )
    assert "mock" in log.found_markers


def test_dry_run_marker_detected():
    log = parse_evidence_log(
        "run.txt",
        "started_at: 2026-12-06T11:00:00+08:00\n"
        "command: app --deploy\n"
        "dry-run: nothing was deployed\n"
        "exit_code: 0\n",
    )
    assert "dry-run" in log.found_markers


def test_missing_started_at():
    log = parse_evidence_log(
        "run.txt", "command: app --list\nconnected OK\nexit_code: 0\n"
    )
    assert log.started_at is None
    assert log.has_raw_output


def test_nonzero_exit_code_parsed():
    log = parse_evidence_log(
        "run.txt",
        "started_at: 2026-12-06T11:00:00+08:00\n"
        "command: app --list\n"
        "connection refused\n"
        "exit_code: 1\n",
    )
    assert log.exit_code == 1
