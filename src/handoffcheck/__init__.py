"""handoffcheck — verify that an agent's "done" actually happened.

A delivery checker for multi-agent handoffs. It reads a YAML delivery spec,
checks the artifacts themselves (never an agent's summary), and reports
PASS/FAIL per check dimension.
"""

__version__ = "0.1.0"
