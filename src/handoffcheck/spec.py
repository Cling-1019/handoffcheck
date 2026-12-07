"""Loading and validating a YAML delivery spec (dimension E).

The spec is the handoff contract: what was delivered, what the agent
claims, and where the evidence lives. Paths in a spec are resolved
relative to the spec file's directory.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from . import evidence as ev

VALID_CLAIMS = ("connected", "deployed", "executed")


class SpecError(Exception):
    """The spec file cannot be read or parsed at all (CLI exit code 2)."""


@dataclass
class FileEntry:
    path: str
    must_exist: bool = True
    non_empty: bool = False
    must_be_newer_than_last_edit: bool = False
    newer_than: str | None = None
    json_required_keys: list[str] = field(default_factory=list)


@dataclass
class TestReport:
    path: str
    must_exist: bool = True
    must_be_newer_than_last_edit: bool = False
    must_contain: list[str] = field(default_factory=list)
    exit_code: int = 0


@dataclass
class EvidenceLogSpec:
    log_file: str | None = None
    # The evidence-log rule itself: when False, dimensions B and D are
    # skipped. This is the switch behind the 6/10 -> 7/10 validation
    # story (case 6, the NSFC node switch, is only caught with it on).
    required: bool = True
    required_when_claims: list[str] = field(default_factory=lambda: list(VALID_CLAIMS))
    must_contain: list[str] = field(default_factory=list)
    # None means "use the built-in offline/mock markers".
    forbidden_markers: list[str] | None = None


@dataclass
class ConnectionSpec:
    log_file: str | None = None
    must_contain: list[str] = field(default_factory=list)


@dataclass
class Spec:
    path: Path
    base_dir: Path
    deliverable_name: str
    claims: list[str] = field(default_factory=list)
    last_edit_at: str | None = None
    files: list[FileEntry] = field(default_factory=list)
    test_report: TestReport | None = None
    evidence_log: EvidenceLogSpec | None = None
    connection: ConnectionSpec | None = None
    require_committed: bool = False
    # Dimension E failures: problems with the contract itself.
    problems: list[str] = field(default_factory=list)

    def resolve(self, rel: str) -> Path:
        """Resolve a spec-relative path (absolute paths pass through)."""
        p = Path(rel)
        return p if p.is_absolute() else self.base_dir / p


def _parse_files(raw, problems: list[str]) -> list[FileEntry]:
    entries: list[FileEntry] = []
    if raw is None:
        return entries
    if not isinstance(raw, list):
        problems.append("'files' must be a list")
        return entries
    for i, item in enumerate(raw):
        if not isinstance(item, dict) or "path" not in item:
            problems.append(f"files[{i}] must be a mapping with a 'path'")
            continue
        keys = item.get("json_required_keys") or []
        if not isinstance(keys, list):
            problems.append(f"files[{i}].json_required_keys must be a list")
            keys = []
        entries.append(
            FileEntry(
                path=str(item["path"]),
                must_exist=bool(item.get("must_exist", True)),
                non_empty=bool(item.get("non_empty", False)),
                must_be_newer_than_last_edit=bool(
                    item.get("must_be_newer_than_last_edit", False)
                ),
                newer_than=(
                    str(item["newer_than"])
                    if item.get("newer_than") is not None
                    else None
                ),
                json_required_keys=[str(k) for k in keys],
            )
        )
    return entries


def _parse_test_report(raw, problems: list[str]) -> TestReport | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or "path" not in raw:
        problems.append("'test_report' must be a mapping with a 'path'")
        return None
    must_contain = raw.get("must_contain") or []
    if not isinstance(must_contain, list):
        problems.append("test_report.must_contain must be a list")
        must_contain = []
    return TestReport(
        path=str(raw["path"]),
        must_exist=bool(raw.get("must_exist", True)),
        must_be_newer_than_last_edit=bool(
            raw.get("must_be_newer_than_last_edit", False)
        ),
        must_contain=[str(s) for s in must_contain],
        exit_code=int(raw.get("exit_code", 0)),
    )


def _parse_evidence_log(raw, problems: list[str]) -> EvidenceLogSpec | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        problems.append("'runtime_evidence_log' must be a mapping")
        return None
    required_when = raw.get(
        "required_when_claims", list(VALID_CLAIMS)
    )
    if not isinstance(required_when, list):
        problems.append("runtime_evidence_log.required_when_claims must be a list")
        required_when = list(VALID_CLAIMS)
    must_contain = raw.get("must_contain") or []
    if not isinstance(must_contain, list):
        problems.append("runtime_evidence_log.must_contain must be a list")
        must_contain = []
    markers = raw.get("forbidden_markers")
    if markers is not None and not isinstance(markers, list):
        problems.append("runtime_evidence_log.forbidden_markers must be a list")
        markers = None
    return EvidenceLogSpec(
        log_file=str(raw["log_file"]) if raw.get("log_file") is not None else None,
        required=bool(raw.get("required", True)),
        required_when_claims=[str(c) for c in required_when],
        must_contain=[str(s) for s in must_contain],
        forbidden_markers=[str(m) for m in markers] if markers is not None else None,
    )


def _parse_connection(raw, problems: list[str]) -> ConnectionSpec | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        problems.append("'connection' must be a mapping")
        return None
    must_contain = raw.get("must_contain") or []
    if not isinstance(must_contain, list):
        problems.append("connection.must_contain must be a list")
        must_contain = []
    return ConnectionSpec(
        log_file=str(raw["log_file"]) if raw.get("log_file") is not None else None,
        must_contain=[str(s) for s in must_contain],
    )


def load_spec(path: str | Path) -> Spec:
    """Read and validate a spec file.

    Raises :class:`SpecError` only when the file cannot be read or is not
    YAML at all. Structural problems (missing name, bad claim, ...) are
    collected into ``Spec.problems`` and reported as a dimension-E FAIL.
    """
    p = Path(path)
    if not p.is_file():
        raise SpecError(f"spec file not found: {path}")
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise SpecError(f"cannot read spec file: {exc}")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise SpecError(f"spec is not valid YAML: {exc}")
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise SpecError("spec must be a YAML mapping at the top level")

    problems: list[str] = []
    version = data.get("handoffcheck", 1)
    if version != 1:
        problems.append(
            f"unsupported handoffcheck version: {version!r} "
            "(this checker supports version 1)"
        )

    deliverable = data.get("deliverable")
    name = ""
    claims: list[str] = []
    last_edit_at: str | None = None
    files: list[FileEntry] = []
    test_report: TestReport | None = None
    evidence_log: EvidenceLogSpec | None = None
    connection: ConnectionSpec | None = None
    require_committed = False

    if not isinstance(deliverable, dict):
        problems.append("missing or invalid 'deliverable' mapping")
    else:
        raw_name = deliverable.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            problems.append("deliverable.name is required and must be a non-empty string")
        else:
            name = raw_name.strip()

        raw_claims = deliverable.get("claims", [])
        if not isinstance(raw_claims, list) or any(
            not isinstance(c, str) for c in raw_claims
        ):
            problems.append("deliverable.claims must be a list of strings")
        else:
            unknown = [c for c in raw_claims if c not in VALID_CLAIMS]
            if unknown:
                problems.append(
                    f"unknown claim(s): {', '.join(unknown)} "
                    f"(valid: {', '.join(VALID_CLAIMS)})"
                )
            claims = [c for c in raw_claims if c in VALID_CLAIMS]

        raw_last = deliverable.get("last_edit_at")
        if raw_last is not None:
            if isinstance(raw_last, datetime):
                last_edit_at = raw_last.isoformat()
            elif isinstance(raw_last, str) and ev.parse_iso8601(raw_last) is not None:
                last_edit_at = raw_last
            else:
                problems.append(
                    "deliverable.last_edit_at must be an ISO 8601 timestamp"
                )

        files = _parse_files(deliverable.get("files", []), problems)
        test_report = _parse_test_report(deliverable.get("test_report"), problems)
        evidence_log = _parse_evidence_log(
            deliverable.get("runtime_evidence_log"), problems
        )
        connection = _parse_connection(deliverable.get("connection"), problems)

        git = deliverable.get("git")
        if git is not None:
            if not isinstance(git, dict):
                problems.append("'git' must be a mapping")
            else:
                require_committed = bool(git.get("require_committed", False))

    return Spec(
        path=p,
        base_dir=p.resolve().parent,
        deliverable_name=name,
        claims=claims,
        last_edit_at=last_edit_at,
        files=files,
        test_report=test_report,
        evidence_log=evidence_log,
        connection=connection,
        require_committed=require_committed,
        problems=problems,
    )
