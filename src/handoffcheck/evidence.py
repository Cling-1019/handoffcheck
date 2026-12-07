"""Parsing and anti-fake rules for runtime evidence logs.

An evidence log is a plain-text record of one real run. It must contain:
``started_at`` (ISO 8601, with timezone), the ``command`` that ran, raw
stdout lines, and ``exit_code: 0``.

Hard rules (from the delivery-spec draft):
- a summary line alone is NOT evidence;
- exit code 0 alone is NOT evidence (wrappers can fake green);
- offline / mock / dry-run output is NOT a real run.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

# Markers that mean "this was not a real run" (draft spec: forbidden).
# A spec may override this list via runtime_evidence_log.forbidden_markers.
DEFAULT_FORBIDDEN_MARKERS = (
    "offline",
    "mock",
    "dry-run",
    "dry run",
    "simulated",
    "simulation",
)

_FIELD_RE = re.compile(r"^(started_at|command|exit_code)\s*:\s*(.*)$", re.IGNORECASE)


def parse_iso8601(value: str) -> datetime | None:
    """Parse an ISO 8601 timestamp. Accepts a trailing ``Z``.

    Returns an aware datetime, or None if the value does not parse.
    Naive values are assumed to be UTC.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


@dataclass
class EvidenceLog:
    """A parsed runtime-evidence log file."""

    path: str
    raw_text: str
    started_at: datetime | None = None
    started_at_raw: str | None = None
    command: str | None = None
    exit_code: int | None = None
    raw_output_lines: list[str] = field(default_factory=list)
    found_markers: list[str] = field(default_factory=list)

    @property
    def has_raw_output(self) -> bool:
        return len(self.raw_output_lines) > 0

    @property
    def is_summary_only(self) -> bool:
        """No raw output at all — only structured fields (or nothing)."""
        return not self.has_raw_output

    @property
    def is_exit_code_only(self) -> bool:
        """Only an exit code was recorded — no raw output."""
        return not self.has_raw_output and self.exit_code is not None


def parse_evidence_log(
    path: str,
    text: str,
    markers: tuple[str, ...] | list[str] = DEFAULT_FORBIDDEN_MARKERS,
) -> EvidenceLog:
    """Parse a log file's text into an :class:`EvidenceLog`.

    Lines of the form ``started_at: ...``, ``command: ...`` and
    ``exit_code: ...`` are treated as structured fields; every other
    non-blank line counts as raw output.
    """
    log = EvidenceLog(path=path, raw_text=text)
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        match = _FIELD_RE.match(stripped)
        if match:
            key, value = match.group(1).lower(), match.group(2).strip()
            if key == "started_at":
                log.started_at_raw = value
                log.started_at = parse_iso8601(value)
            elif key == "command":
                log.command = value
            elif key == "exit_code":
                try:
                    log.exit_code = int(value)
                except ValueError:
                    log.exit_code = None
        else:
            log.raw_output_lines.append(stripped)
    lowered = text.lower()
    for marker in markers:
        if re.search(r"\b" + re.escape(marker) + r"\b", lowered):
            log.found_markers.append(marker)
    return log
