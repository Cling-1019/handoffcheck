"""CLI tests: exit codes, output formats, and the evidence-log flag."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from handoffcheck.cli import main

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_cli_passes_on_example_spec(capsys):
    assert main(["check", str(PROJECT_ROOT / "examples" / "example-spec.yaml")]) == 0
    out = capsys.readouterr().out
    assert "VERDICT: PASS" in out


def test_cli_fails_on_failing_example(capsys):
    code = main(["check", str(PROJECT_ROOT / "examples" / "failing-nsfc-spec.yaml")])
    assert code == 1
    out = capsys.readouterr().out
    assert "VERDICT: FAIL" in out
    assert "[FAIL] D" in out


def test_cli_no_evidence_log_flag_flips_case_6(capsys):
    spec = PROJECT_ROOT / "examples" / "failing-nsfc-spec.yaml"
    assert main(["check", "--no-evidence-log", str(spec)]) == 0
    out = capsys.readouterr().out
    assert "VERDICT: PASS" in out
    assert "[SKIP] D" in out


def test_cli_missing_spec_file(capsys):
    assert main(["check", "does-not-exist.yaml"]) == 2
    assert "error" in capsys.readouterr().err


def test_cli_invalid_yaml(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("deliverable: [unclosed\n", encoding="utf-8")
    assert main(["check", str(bad)]) == 2
    assert "error" in capsys.readouterr().err


def test_cli_invalid_spec_contract_is_fail_not_error(tmp_path, capsys):
    # YAML parses, but the contract is broken (no deliverable name):
    # dimension E fails, exit code 1 — not a usage error.
    spec = tmp_path / "spec.yaml"
    spec.write_text("handoffcheck: 1\ndeliverable:\n  claims: [connected]\n",
                    encoding="utf-8")
    assert main(["check", str(spec)]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] E" in out
    assert "VERDICT: FAIL" in out


def test_cli_json_output(tmp_path, capsys):
    spec = tmp_path / "spec.yaml"
    spec.write_text(
        "handoffcheck: 1\n"
        "deliverable:\n"
        "  name: x\n"
        "  files:\n"
        "    - path: missing.txt\n",
        encoding="utf-8",
    )
    assert main(["check", "--format", "json", str(spec)]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == "FAIL"
    assert data["counts"]["failed"] >= 1
    assert any(c["id"] == "A" and c["status"] == "FAIL" for c in data["checks"])


def test_cli_version():
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0


def test_console_script_entry_point():
    # `python -m handoffcheck check ...` works end to end.
    proc = subprocess.run(
        [sys.executable, "-m", "handoffcheck", "check",
         str(PROJECT_ROOT / "examples" / "example-spec.yaml")],
        cwd=str(PROJECT_ROOT),
        env={"PYTHONPATH": str(PROJECT_ROOT / "src"), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert "VERDICT: PASS" in proc.stdout
