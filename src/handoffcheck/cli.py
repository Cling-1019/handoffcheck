"""Command-line interface: ``handoffcheck check <spec.yaml>``.

Exit codes: 0 = verdict PASS, 1 = verdict FAIL, 2 = usage/spec-read error
(missing file, invalid YAML).
"""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .checks import run_checks
from .models import Report
from .spec import SpecError, load_spec


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="handoffcheck",
        description="Verify that an agent's 'done' actually happened.",
    )
    parser.add_argument(
        "--version", action="version", version=f"handoffcheck {__version__}"
    )
    sub = parser.add_subparsers(dest="command")
    check = sub.add_parser("check", help="check a YAML delivery spec")
    check.add_argument("spec", help="path to the delivery spec YAML file")
    check.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="output format (default: text)",
    )
    group = check.add_mutually_exclusive_group()
    group.add_argument(
        "--evidence-log",
        dest="evidence_log",
        action="store_true",
        default=None,
        help="enforce the runtime-evidence-log rule (default: follow the spec)",
    )
    group.add_argument(
        "--no-evidence-log",
        dest="evidence_log",
        action="store_false",
        help="disable the runtime-evidence-log rule "
        "(case 6 is not caught without it)",
    )
    return parser


def render_text(report: Report) -> str:
    lines = [f"handoffcheck {__version__} — {report.spec_path}"]
    for c in report.checks:
        lines.append(f"[{c.status}] {c.id} {c.name}: {c.detail}")
    counts = report.counts
    lines.append(
        f"VERDICT: {report.verdict} — {counts['failed']} failed, "
        f"{counts['skipped']} skipped, {counts['passed']} passed"
    )
    return "\n".join(lines)


def render_json(report: Report) -> str:
    return json.dumps(
        {
            "tool": "handoffcheck",
            "version": __version__,
            "spec": report.spec_path,
            "deliverable": report.deliverable,
            "verdict": report.verdict,
            "evidence_log_required": report.evidence_log_required,
            "counts": report.counts,
            "checks": [
                {"id": c.id, "name": c.name, "status": c.status, "detail": c.detail}
                for c in report.checks
            ],
        },
        indent=2,
        ensure_ascii=False,
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command != "check":
        parser.print_help()
        return 2
    try:
        spec = load_spec(args.spec)
    except SpecError as exc:
        print(f"handoffcheck: error: {exc}", file=sys.stderr)
        return 2
    report = run_checks(spec, args.evidence_log)
    if args.format == "json":
        print(render_json(report))
    else:
        print(render_text(report))
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
