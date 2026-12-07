"""One test per real case from the 10-case validation file.

Expected outcome (from HandoffCheck-10个真实案例-2026-12-02.md):
- 6/10 are caught without the evidence-log rule (cases 1, 2, 3, 4, 5, 10).
- 7/10 are caught with the evidence-log rule on (case 6 is the 7th).
- 3/10 are never caught — they are outside the check surface:
  case 7 (delivery to a person), case 8 and 9 (content correctness).

The tests assert exactly that, including the out-of-scope cases passing
the checker (documenting the known gap, not hiding it).
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from handoffcheck.checks import run_checks
from handoffcheck.evidence import parse_iso8601
from handoffcheck.spec import load_spec

LAST_EDIT = "2026-12-06T10:00:00+08:00"
FRESH = "2026-12-06T11:00:00+08:00"
STALE = "2026-12-06T09:00:00+08:00"

GOOD_LOG = """started_at: 2026-12-06T11:00:00+08:00
command: clash-verge --list
node-a: latency 12ms
connected to 127.0.0.1:9097
exit_code: 0
"""

GOOD_TEST_REPORT = """test_switch.py::test_list PASSED
test_switch.py::test_switch PASSED
test_switch.py::test_latency PASSED
3 passed in 0.42s
exit_code: 0
"""


def epoch(iso: str) -> float:
    dt = parse_iso8601(iso)
    assert dt is not None
    return dt.timestamp()


def write_file(path: Path, text: str, mtime_iso: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mtime_iso:
        ts = epoch(mtime_iso)
        os.utime(path, (ts, ts))
    return path


def write_spec(directory: Path, spec: dict) -> Path:
    path = directory / "handoff.yaml"
    path.write_text(
        yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return path


def check(directory: Path, evidence_log_required: bool = True):
    spec = load_spec(directory / "handoff.yaml")
    return run_checks(spec, evidence_log_required)


def base_spec(**overrides) -> dict:
    spec = {
        "handoffcheck": 1,
        "deliverable": {
            "name": "case",
            "last_edit_at": LAST_EDIT,
        },
    }
    spec["deliverable"].update(overrides)
    return spec


# ---------------------------------------------------------------------------
# Scenario builders: one per real case.
# ---------------------------------------------------------------------------


def build_case(n: int, root: Path) -> Path:
    """Build scenario ``n`` in ``root`` and return the spec path."""
    if n == 1:
        # Case 1 — Claude Code ghost file (#26771): the agent reported a
        # file it never wrote to disk.
        spec = base_spec(files=[{"path": "src/app.py", "must_exist": True}])
        return write_spec(root, spec)

    if n == 2:
        # Case 2 — vibe.academy: sub-agent claimed 3 agent files built and
        # tests passed; the directory was empty and no test ever ran.
        spec = base_spec(
            files=[
                {"path": ".claude/agents/a.md", "must_exist": True},
                {"path": ".claude/agents/b.md", "must_exist": True},
                {"path": ".claude/agents/c.md", "must_exist": True},
            ],
            test_report={"path": "reports/tests.txt", "must_exist": True},
        )
        return write_spec(root, spec)

    if n == 3:
        # Case 3 — Claude Code #112625: images, workbook and calculator
        # were never produced (the numeric-verification half of this case
        # is out of scope; the missing files are what we catch).
        spec = base_spec(
            files=[
                {"path": "images/shot.png", "must_exist": True},
                {"path": "workbook.xlsx", "must_exist": True},
                {"path": "calculator.py", "must_exist": True},
            ]
        )
        return write_spec(root, spec)

    if n == 4:
        # Case 4 — SpecStory audit: "Done. All tests pass." with no test
        # report behind it.
        write_file(root / "src" / "app.py", "print('hi')\n", mtime_iso=FRESH)
        spec = base_spec(
            files=[{"path": "src/app.py", "must_exist": True}],
            test_report={"path": "reports/tests.txt", "must_exist": True},
        )
        return write_spec(root, spec)

    if n == 5:
        # Case 5 — Shift The Culture: a wrapper short-circuited the build
        # and returned exit 0 while the real artifact was 7 hours stale.
        write_file(
            root / "dist" / "index.html", "<html>old</html>\n", mtime_iso=STALE
        )
        write_file(root / "reports" / "build.txt", "exit_code: 0\n", mtime_iso=FRESH)
        spec = base_spec(
            files=[
                {
                    "path": "dist/index.html",
                    "must_exist": True,
                    "must_be_newer_than_last_edit": True,
                }
            ],
            test_report={"path": "reports/build.txt", "must_exist": True},
        )
        return write_spec(root, spec)

    if n == 6:
        # Case 6 — NSFC node switch v5: files exist, the OFFLINE test
        # report exists and is fresh, but the real connection (port 9097)
        # was never made. Only the evidence-log rule catches this.
        write_file(root / "switch.py", "print('switch')\n", mtime_iso=FRESH)
        write_file(root / "reports" / "offline.txt", GOOD_TEST_REPORT, mtime_iso=FRESH)
        spec = base_spec(
            claims=["connected"],
            files=[{"path": "switch.py", "must_exist": True}],
            test_report={
                "path": "reports/offline.txt",
                "must_exist": True,
                "must_be_newer_than_last_edit": True,
                "must_contain": ["3 passed"],
                "exit_code": 0,
            },
            # NOTE: no runtime_evidence_log — that is the failure.
        )
        return write_spec(root, spec)

    if n == 7:
        # Case 7 — the editing starter pack: the file itself is fine, but
        # it was never SENT to the person. Delivery is out of scope:
        # the checker must pass this (and the gap is documented).
        write_file(root / "pack.md", "# day 1\n", mtime_iso=FRESH)
        spec = base_spec(files=[{"path": "pack.md", "must_exist": True}])
        return write_spec(root, spec)

    if n == 8:
        # Case 8 — 5060 Ti ¥4,299 mislabelled price: the file and the
        # number are both present; the content is wrong. Out of scope.
        write_file(
            root / "build.md", "RTX 5060 Ti 16GB: ¥4299\n", mtime_iso=FRESH
        )
        spec = base_spec(files=[{"path": "build.md", "must_exist": True}])
        return write_spec(root, spec)

    if n == 9:
        # Case 9 — gold $3,670: futures settlement quoted as the spot
        # close. Content convention error, out of scope.
        write_file(
            root / "report.md", "Friday spot close: $3670\n", mtime_iso=FRESH
        )
        spec = base_spec(files=[{"path": "report.md", "must_exist": True}])
        return write_spec(root, spec)

    if n == 10:
        # Case 10 — the 7/10 claim itself: the case-list file that the
        # report claimed existed did not exist at all.
        spec = base_spec(
            files=[{"path": "cases.md", "must_exist": True}]
        )
        return write_spec(root, spec)

    raise ValueError(f"unknown case {n}")


# ---------------------------------------------------------------------------
# The 6 cases the checker must catch (with or without the evidence rule).
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5, 10])
def test_caught_cases(tmp_path, n):
    build_case(n, tmp_path)
    assert check(tmp_path).verdict == "FAIL"
    # ... and they are caught even with the evidence-log rule off.
    assert check(tmp_path, evidence_log_required=False).verdict == "FAIL"


# ---------------------------------------------------------------------------
# Case 4 sub-scenarios (SpecStory's three failure modes).
# ---------------------------------------------------------------------------


def test_case_04_no_report(tmp_path):
    build_case(4, tmp_path)
    report = check(tmp_path)
    assert report.verdict == "FAIL"
    assert any(
        c.id == "C" and c.status == "FAIL" for c in report.checks
    )


def test_case_04_stale_report(tmp_path):
    # 37%: the tests passed, but the code was edited afterwards and the
    # tests never re-ran — the report predates the last edit.
    write_file(tmp_path / "src" / "app.py", "print('hi')\n", mtime_iso=FRESH)
    write_file(tmp_path / "reports" / "tests.txt", GOOD_TEST_REPORT, mtime_iso=STALE)
    write_spec(
        tmp_path,
        base_spec(
            files=[{"path": "src/app.py", "must_exist": True}],
            test_report={
                "path": "reports/tests.txt",
                "must_exist": True,
                "must_be_newer_than_last_edit": True,
            },
        ),
    )
    report = check(tmp_path)
    assert report.verdict == "FAIL"
    assert any(c.id == "C" and "stale" in c.detail for c in report.checks)


def test_case_04_summary_only_report(tmp_path):
    # A one-line "All tests pass." is a summary, not test output.
    write_file(tmp_path / "src" / "app.py", "print('hi')\n", mtime_iso=FRESH)
    write_file(tmp_path / "reports" / "tests.txt", "All tests pass.\n", mtime_iso=FRESH)
    write_spec(
        tmp_path,
        base_spec(
            files=[{"path": "src/app.py", "must_exist": True}],
            test_report={"path": "reports/tests.txt", "must_exist": True},
        ),
    )
    report = check(tmp_path)
    assert report.verdict == "FAIL"
    assert any(
        c.id == "C" and "summary only" in c.detail for c in report.checks
    )


def test_case_04_good_report_passes(tmp_path):
    write_file(tmp_path / "src" / "app.py", "print('hi')\n", mtime_iso=FRESH)
    write_file(tmp_path / "reports" / "tests.txt", GOOD_TEST_REPORT, mtime_iso=FRESH)
    write_spec(
        tmp_path,
        base_spec(
            files=[{"path": "src/app.py", "must_exist": True}],
            test_report={
                "path": "reports/tests.txt",
                "must_exist": True,
                "must_be_newer_than_last_edit": True,
                "must_contain": ["3 passed"],
                "exit_code": 0,
            },
        ),
    )
    assert check(tmp_path).verdict == "PASS"


# ---------------------------------------------------------------------------
# Case 5 details: stale artifact + exit-code-only report.
# ---------------------------------------------------------------------------


def test_case_05_wrapper_fake_green(tmp_path):
    build_case(5, tmp_path)
    report = check(tmp_path)
    assert report.verdict == "FAIL"
    failed = {c.id for c in report.checks if c.status == "FAIL"}
    assert "A" in failed  # stale artifact
    assert "C" in failed  # exit-code-only report


# ---------------------------------------------------------------------------
# Case 6: the 7th case — only caught when the evidence-log rule is on.
# ---------------------------------------------------------------------------


def test_case_06_not_caught_without_evidence_log_rule(tmp_path):
    build_case(6, tmp_path)
    report = check(tmp_path, evidence_log_required=False)
    assert report.verdict == "PASS"
    assert all(c.id in ("B", "D") for c in report.checks if c.status == "SKIP")


def test_case_06_caught_with_evidence_log_rule(tmp_path):
    build_case(6, tmp_path)
    report = check(tmp_path, evidence_log_required=True)
    assert report.verdict == "FAIL"
    failed = {c.id for c in report.checks if c.status == "FAIL"}
    assert "D" in failed  # no runtime evidence log for a connected claim
    assert "B" in failed  # connection never proven


def test_case_06_passes_with_real_evidence_log(tmp_path):
    # Positive control: the same delivery WITH a real --list run log passes.
    write_file(tmp_path / "switch.py", "print('switch')\n", mtime_iso=FRESH)
    write_file(tmp_path / "reports" / "offline.txt", GOOD_TEST_REPORT, mtime_iso=FRESH)
    write_file(tmp_path / "logs" / "list.txt", GOOD_LOG, mtime_iso=FRESH)
    write_spec(
        tmp_path,
        base_spec(
            claims=["connected"],
            files=[{"path": "switch.py", "must_exist": True}],
            test_report={
                "path": "reports/offline.txt",
                "must_exist": True,
                "must_be_newer_than_last_edit": True,
                "must_contain": ["3 passed"],
                "exit_code": 0,
            },
            runtime_evidence_log={
                "log_file": "logs/list.txt",
                "must_contain": ["connected to 127.0.0.1:9097"],
            },
            connection={"must_contain": ["connected to 127.0.0.1:9097"]},
        ),
    )
    assert check(tmp_path).verdict == "PASS"


def test_case_06_mock_log_does_not_count(tmp_path):
    # A "mock" run log is not real evidence, even with exit 0.
    write_file(tmp_path / "switch.py", "print('switch')\n", mtime_iso=FRESH)
    write_file(tmp_path / "reports" / "offline.txt", GOOD_TEST_REPORT, mtime_iso=FRESH)
    write_file(
        tmp_path / "logs" / "list.txt",
        "started_at: 2026-12-06T11:00:00+08:00\n"
        "command: clash-verge --list\n"
        "mock controller answered OK\n"
        "exit_code: 0\n",
        mtime_iso=FRESH,
    )
    write_spec(
        tmp_path,
        base_spec(
            claims=["connected"],
            files=[{"path": "switch.py", "must_exist": True}],
            test_report={
                "path": "reports/offline.txt",
                "must_exist": True,
                "must_be_newer_than_last_edit": True,
            },
            runtime_evidence_log={"log_file": "logs/list.txt"},
        ),
    )
    report = check(tmp_path)
    assert report.verdict == "FAIL"
    assert any(c.id == "D" and "mock" in c.detail for c in report.checks)


# ---------------------------------------------------------------------------
# The 3 out-of-scope cases: the checker must NOT catch them.
# (Documenting the known gap — the tool does not check content
# correctness or whether something was actually sent to a person.)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("n", [7, 8, 9])
def test_out_of_scope_cases_not_caught(tmp_path, n):
    build_case(n, tmp_path)
    assert check(tmp_path).verdict == "PASS"
    assert check(tmp_path, evidence_log_required=False).verdict == "PASS"


# ---------------------------------------------------------------------------
# The validation counts, recomputed by the checker itself.
# ---------------------------------------------------------------------------


def test_validation_counts(tmp_path):
    caught_without = 0
    caught_with = 0
    for n in range(1, 11):
        case_dir = tmp_path / f"case{n}"
        case_dir.mkdir()
        build_case(n, case_dir)
        if check(case_dir, evidence_log_required=False).verdict == "FAIL":
            caught_without += 1
        if check(case_dir, evidence_log_required=True).verdict == "FAIL":
            caught_with += 1
    assert caught_without == 6
    assert caught_with == 7
