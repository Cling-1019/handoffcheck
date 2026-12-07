"""Result types for handoffcheck."""
from __future__ import annotations

from dataclasses import dataclass, field

PASS = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"


@dataclass
class CheckResult:
    """One check outcome. ``id`` is the dimension letter (A-E)."""

    id: str
    name: str
    status: str  # PASS | FAIL | SKIP
    detail: str = ""

    @property
    def passed(self) -> bool:
        return self.status == PASS


@dataclass
class Report:
    """The full result of checking one spec file."""

    spec_path: str
    deliverable: str
    checks: list[CheckResult] = field(default_factory=list)
    evidence_log_required: bool = True

    @property
    def verdict(self) -> str:
        return FAIL if any(c.status == FAIL for c in self.checks) else PASS

    @property
    def counts(self) -> dict[str, int]:
        return {
            "passed": sum(1 for c in self.checks if c.status == PASS),
            "failed": sum(1 for c in self.checks if c.status == FAIL),
            "skipped": sum(1 for c in self.checks if c.status == SKIP),
        }

    @property
    def exit_code(self) -> int:
        return 0 if self.verdict == PASS else 1
