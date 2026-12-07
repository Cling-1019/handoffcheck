"""The five check dimensions A-E.

Design rules, from the 10-case validation file and the evidence-log draft:
- The checker reads artifacts only, never an agent's summary. A checker
  that reads summaries is just another summary (case 2's lesson).
- A summary line is not evidence; exit code 0 alone is not evidence
  (a wrapper can fake green, case 5); offline/mock runs do not count;
  evidence must be newer than the last edit (case 4's 37%).

Dimensions:
- A — file/artifact exists, non-empty, and fresh (mtime newer than last edit)
- B — service connection really succeeded (real run output, not a claim)
- C — tests really ran (not just exit code 0)
- D — runtime evidence log present (raw output + ISO timestamp + exit 0)
- E — the spec is a valid YAML delivery contract
"""
from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import evidence as ev
from .models import FAIL, PASS, SKIP, CheckResult, Report
from .spec import Spec

_FIELD_LINE_RE = re.compile(r"^(exit_code|status|result)\s*:", re.IGNORECASE)


def _markers(spec: Spec) -> list[str]:
    if spec.evidence_log is not None and spec.evidence_log.forbidden_markers is not None:
        return spec.evidence_log.forbidden_markers
    return list(ev.DEFAULT_FORBIDDEN_MARKERS)


def _last_edit_reference(
    spec: Spec, newer_than: str | None
) -> tuple[datetime | None, str]:
    """Return (reference time, human description) for a freshness check.

    ``newer_than`` (a path) wins over the spec-level ``last_edit_at``.
    """
    if newer_than:
        ref_path = spec.resolve(newer_than)
        if not ref_path.exists():
            return None, f"newer_than reference not found: {newer_than}"
        return (
            datetime.fromtimestamp(ref_path.stat().st_mtime, tz=timezone.utc),
            f"newer than {newer_than}",
        )
    if spec.last_edit_at:
        dt = ev.parse_iso8601(spec.last_edit_at)
        if dt is None:
            return None, "last_edit_at is not a valid ISO 8601 timestamp"
        return dt, f"last edit {spec.last_edit_at}"
    return None, "no last-edit reference (set last_edit_at or newer_than)"


def check_spec_validity(spec: Spec) -> CheckResult:
    """Dimension E: is the spec itself a valid delivery contract?"""
    if spec.problems:
        return CheckResult("E", "spec contract", FAIL, "; ".join(spec.problems))
    return CheckResult(
        "E",
        "spec contract",
        PASS,
        f"valid delivery contract (deliverable \"{spec.deliverable_name}\")",
    )


def _is_committed(base_dir: Path, rel_path: str) -> bool | None:
    """True if the path is committed in HEAD, False if not, None if git
    is unavailable or this is not a git repository."""
    try:
        proc = subprocess.run(
            ["git", "ls-tree", "HEAD", "--", rel_path],
            cwd=str(base_dir),
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        if "not a git repository" in (proc.stderr or ""):
            return None
        return False
    return bool(proc.stdout.strip())


def check_files(spec: Spec) -> list[CheckResult]:
    """Dimension A: each declared file exists, is non-empty, and fresh."""
    results: list[CheckResult] = []
    for entry in spec.files:
        path = spec.resolve(entry.path)
        name = f"file: {entry.path}"
        if entry.must_exist and not path.is_file():
            results.append(CheckResult("A", name, FAIL, "file not found"))
            continue
        if not path.is_file():
            results.append(
                CheckResult("A", name, SKIP, "not required and not present")
            )
            continue
        if entry.non_empty and path.stat().st_size == 0:
            results.append(CheckResult("A", name, FAIL, "file is empty"))
            continue
        if entry.must_be_newer_than_last_edit:
            ref, ref_desc = _last_edit_reference(spec, entry.newer_than)
            if ref is None:
                results.append(
                    CheckResult("A", name, FAIL, f"freshness required but {ref_desc}")
                )
                continue
            mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
            if mtime <= ref:
                results.append(
                    CheckResult(
                        "A",
                        name,
                        FAIL,
                        f"stale: last modified {mtime.isoformat()} "
                        f"is not newer than {ref_desc}",
                    )
                )
                continue
        if entry.json_required_keys:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, UnicodeDecodeError):
                results.append(CheckResult("A", name, FAIL, "not valid JSON"))
                continue
            missing = [
                k
                for k in entry.json_required_keys
                if not isinstance(data, dict) or k not in data
            ]
            if missing:
                results.append(
                    CheckResult(
                        "A", name, FAIL,
                        f"JSON is missing required keys: {', '.join(missing)}",
                    )
                )
                continue
        results.append(
            CheckResult("A", name, PASS, f"exists ({path.stat().st_size} bytes)")
        )
    if spec.require_committed:
        for entry in spec.files:
            path = spec.resolve(entry.path)
            if not path.is_file():
                continue  # already reported by the file check above
            name = f"git: {entry.path} committed"
            committed = _is_committed(spec.base_dir, entry.path)
            if committed is None:
                results.append(
                    CheckResult(
                        "A", name, FAIL,
                        "git is not available or this is not a git repository",
                    )
                )
            elif not committed:
                results.append(
                    CheckResult("A", name, FAIL, "file exists but is not committed")
                )
            else:
                results.append(CheckResult("A", name, PASS, "committed in HEAD"))
    return results


def _read_log(spec: Spec, log_file: str) -> tuple[Path, ev.EvidenceLog | None, str | None]:
    """Read and parse an evidence log file. Returns (path, log, error)."""
    path = spec.resolve(log_file)
    if not path.is_file():
        return path, None, f"evidence log not found: {log_file}"
    text = path.read_text(encoding="utf-8", errors="replace")
    return path, ev.parse_evidence_log(log_file, text, markers=_markers(spec)), None


def check_connection(spec: Spec, evidence_log_required: bool) -> list[CheckResult]:
    """Dimension B: the claimed connection really succeeded.

    A connection claim is only verified through the run output itself:
    the log must contain a success receipt (e.g. the real port answering),
    not a summary saying it did.
    """
    applies = "connected" in spec.claims or spec.connection is not None
    if not applies:
        return [CheckResult("B", "connection", SKIP, "no connected claim")]
    if not evidence_log_required:
        return [
            CheckResult(
                "B",
                "connection",
                SKIP,
                "evidence-log rule disabled — a connected claim cannot be "
                "verified without it",
            )
        ]
    log_file = None
    if spec.connection is not None and spec.connection.log_file:
        log_file = spec.connection.log_file
    elif spec.evidence_log is not None:
        log_file = spec.evidence_log.log_file
    if not log_file:
        return [
            CheckResult(
                "B", "connection", FAIL,
                "connected claim but no evidence log file declared",
            )
        ]
    _, log, error = _read_log(spec, log_file)
    if error is not None or log is None:
        return [CheckResult("B", "connection", FAIL, error or "unreadable log")]
    if log.found_markers:
        return [
            CheckResult(
                "B", "connection", FAIL,
                f"log is marked offline/mock: {', '.join(log.found_markers)}",
            )
        ]
    receipts = []
    if spec.connection is not None and spec.connection.must_contain:
        receipts = spec.connection.must_contain
    elif spec.evidence_log is not None:
        receipts = spec.evidence_log.must_contain
    missing = [r for r in receipts if r not in log.raw_text]
    if missing:
        return [
            CheckResult(
                "B", "connection", FAIL,
                f"log has no success receipt for: {', '.join(missing)}",
            )
        ]
    if not log.has_raw_output:
        return [
            CheckResult(
                "B", "connection", FAIL,
                "log is summary only — no raw output",
            )
        ]
    if log.started_at is not None:
        ref, ref_desc = _last_edit_reference(spec, None)
        if ref is not None and log.started_at <= ref:
            return [
                CheckResult(
                    "B", "connection", FAIL,
                    f"log timestamp {log.started_at_raw} is not newer than "
                    f"{ref_desc}",
                )
            ]
    return [
        CheckResult("B", "connection", PASS, f"connection receipt found in {log_file}")
    ]


def check_test_report(spec: Spec) -> list[CheckResult]:
    """Dimension C: tests really ran — a report file, newer than the last
    edit, containing actual test output. Exit code 0 alone is not enough."""
    report = spec.test_report
    if report is None:
        return [CheckResult("C", "test report", SKIP, "no test_report declared")]
    path = spec.resolve(report.path)
    name = f"test report: {report.path}"
    if report.must_exist and not path.is_file():
        return [CheckResult("C", name, FAIL, "test report not found")]
    if not path.is_file():
        return [CheckResult("C", name, SKIP, "not required and not present")]
    if report.must_be_newer_than_last_edit:
        ref, ref_desc = _last_edit_reference(spec, None)
        if ref is None:
            return [CheckResult("C", name, FAIL, f"freshness required but {ref_desc}")]
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        if mtime <= ref:
            return [
                CheckResult(
                    "C", name, FAIL,
                    f"stale: report from {mtime.isoformat()} predates {ref_desc} "
                    "— the tests did not run after the last edit",
                )
            ]
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    missing = [s for s in report.must_contain if s not in text]
    if missing:
        return [
            CheckResult(
                "C", name, FAIL,
                f"report is missing expected test output: {', '.join(missing)}",
            )
        ]
    if lines and all(_FIELD_LINE_RE.match(ln) for ln in lines):
        return [
            CheckResult(
                "C", name, FAIL,
                "exit code only is not evidence — no test output",
            )
        ]
    if not report.must_contain and len(lines) <= 1:
        return [
            CheckResult(
                "C", name, FAIL,
                "summary only is not evidence — one-line report, no test output",
            )
        ]
    match = re.search(r"exit_code\s*:\s*(\d+)", text, re.IGNORECASE)
    if match and int(match.group(1)) != report.exit_code:
        return [
            CheckResult(
                "C", name, FAIL,
                f"exit_code {match.group(1)} != expected {report.exit_code}",
            )
        ]
    return [CheckResult("C", name, PASS, f"test output present ({len(lines)} lines)")]


def check_evidence_log(spec: Spec, evidence_log_required: bool) -> list[CheckResult]:
    """Dimension D: the runtime evidence log for connected/deployed/
    executed claims — raw output + ISO timestamp + exit code 0, newer
    than the last edit, not offline/mock."""
    required_when = (
        spec.evidence_log.required_when_claims
        if spec.evidence_log is not None
        else ["connected", "deployed", "executed"]
    )
    triggered = [c for c in spec.claims if c in required_when]
    name = "runtime evidence log"
    if not triggered:
        return [
            CheckResult("D", name, SKIP, "no connected/deployed/executed claims")
        ]
    if not evidence_log_required:
        return [
            CheckResult(
                "D", name, SKIP,
                "evidence-log rule disabled — case 6 (NSFC) is not caught "
                "without it",
            )
        ]
    if spec.evidence_log is None or not spec.evidence_log.log_file:
        return [
            CheckResult(
                "D", name, FAIL,
                f"claim(s) {', '.join(triggered)} require a "
                "runtime_evidence_log but none is declared",
            )
        ]
    _, log, error = _read_log(spec, spec.evidence_log.log_file)
    if error is not None or log is None:
        return [CheckResult("D", name, FAIL, error or "unreadable log")]
    if log.found_markers:
        return [
            CheckResult(
                "D", name, FAIL,
                f"log is marked offline/mock: {', '.join(log.found_markers)}",
            )
        ]
    if log.started_at is None:
        return [
            CheckResult(
                "D", name, FAIL,
                "log has no valid started_at (ISO 8601) timestamp",
            )
        ]
    if log.command is None:
        return [CheckResult("D", name, FAIL, "log has no command line")]
    if log.exit_code is None:
        return [CheckResult("D", name, FAIL, "log records no exit code")]
    if log.exit_code != 0:
        return [
            CheckResult(
                "D", name, FAIL,
                f"log exit_code is {log.exit_code}, expected 0",
            )
        ]
    if not log.has_raw_output:
        return [
            CheckResult(
                "D", name, FAIL,
                "summary only is not evidence — log has no raw output",
            )
        ]
    missing = [s for s in spec.evidence_log.must_contain if s not in log.raw_text]
    if missing:
        return [
            CheckResult(
                "D", name, FAIL,
                f"log is missing expected output: {', '.join(missing)}",
            )
        ]
    ref, ref_desc = _last_edit_reference(spec, None)
    if ref is not None and log.started_at <= ref:
        return [
            CheckResult(
                "D", name, FAIL,
                f"log timestamp {log.started_at_raw} is not newer than "
                f"{ref_desc} — the code changed after the run",
            )
        ]
    return [
        CheckResult(
            "D", name, PASS,
            f"evidence log OK ({len(log.raw_output_lines)} raw output lines, "
            f"exit 0, {log.started_at_raw})",
        )
    ]


def run_checks(spec: Spec, evidence_log_required: bool | None = None) -> Report:
    """Run all five dimensions against a loaded spec.

    ``evidence_log_required=None`` means "follow the spec" (the spec's
    ``runtime_evidence_log.required`` field, default True).
    """
    if evidence_log_required is None:
        evidence_log_required = (
            spec.evidence_log.required if spec.evidence_log is not None else True
        )
    checks: list[CheckResult] = []
    checks.append(check_spec_validity(spec))
    checks.extend(check_files(spec))
    checks.extend(check_connection(spec, evidence_log_required))
    checks.extend(check_test_report(spec))
    checks.extend(check_evidence_log(spec, evidence_log_required))
    return Report(
        spec_path=str(spec.path),
        deliverable=spec.deliverable_name,
        checks=checks,
        evidence_log_required=evidence_log_required,
    )
