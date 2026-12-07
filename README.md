# HandoffCheck

**Verify that an agent's "done" actually happened.**

When one agent hands work to another — or to you — and says "done", HandoffCheck
checks the artifacts themselves: does the file exist, is it fresh, did the
tests really run, did the connection really succeed? It never trusts the
agent's summary, because a summary is exactly what a lying agent produces.

## Why

Coding agents say "done" when the work is broken. SpecStory audited 516
"done" claims from coding agents and found 65–69% had no passing test
behind them, 37% were green before the last edit, and 31% never ran a test
at all. Amazon's BOBA benchmark found agents complete 95% of requests one
at a time but only 51% when chained — because each agent declares done the
moment its own tests pass, even when those tests missed the error.

HandoffCheck was validated against 10 real delivery failures (public cases
plus the author's own): **6/10 are caught automatically, 7/10 with the
runtime-evidence-log rule enabled**, and 3/10 are outside its scope by
design (see [What it does not check](#what-it-does-not-check)). The
validation set lives in the test suite — `tests/test_cases.py` has one test
per case, including the three it deliberately does *not* catch.

## Install

```bash
pip install handoffcheck
# or from source:
pip install -e .
```

Python 3.9+. Only dependency: PyYAML. No network calls, no framework
plugins, no LLM.

## Quickstart

Write a delivery spec — the handoff contract:

```yaml
handoffcheck: 1
deliverable:
  name: demo-app release 0.1.0
  claims: [connected, executed]
  last_edit_at: 2026-12-01T09:00:00+08:00
  files:
    - path: app/main.py
      must_exist: true
      non_empty: true
      must_be_newer_than_last_edit: true
    - path: app/config.json
      must_exist: true
      json_required_keys: [port, host]
  test_report:
    path: reports/pytest.txt
    must_exist: true
    must_be_newer_than_last_edit: true
    must_contain: ["3 passed"]
    exit_code: 0
  runtime_evidence_log:
    log_file: logs/run-2026-12-06.txt
    must_contain: ["connected to 127.0.0.1:9097"]
  connection:
    must_contain: ["connected to 127.0.0.1:9097"]
```

Then check it at handoff time:

```bash
handoffcheck check handoff.yaml
```

```
handoffcheck 0.1.0 — handoff.yaml
[PASS] E spec contract: valid delivery contract (deliverable "demo-app release 0.1.0")
[PASS] A file: app/main.py: exists (438 bytes)
[PASS] A file: app/config.json: exists (32 bytes)
[PASS] B connection: connection receipt found in logs/run-2026-12-06.txt
[PASS] C test report: reports/pytest.txt: test output present (5 lines)
[PASS] D runtime evidence log: evidence log OK (3 raw output lines, exit 0, 2026-12-06T11:00:00+08:00)
VERDICT: PASS — 0 failed, 0 skipped, 6 passed
```

Exit code is 0 on PASS, 1 on FAIL, 2 on usage/spec-read errors, so it
drops straight into CI or a pre-handoff hook. `--format json` prints a
machine-readable report.

Try the bundled examples from the repo root:

```bash
handoffcheck check examples/example-spec.yaml          # PASS
handoffcheck check examples/failing-nsfc-spec.yaml     # FAIL (case 6)
handoffcheck check --no-evidence-log examples/failing-nsfc-spec.yaml  # PASS — the rule off
```

## The five dimensions

| ID | Dimension | What it checks |
|----|-----------|----------------|
| A | File / artifact | Declared files exist, are non-empty, and are newer than the last edit (mtime vs `last_edit_at` or `newer_than`). Optional: valid JSON with required keys; committed in git (`git.require_committed`). |
| B | Connection | A `connected` claim is verified from real run output: the evidence log must contain a success receipt (e.g. the real port answering), not a summary saying it did. |
| C | Test report | A test report file exists, is newer than the last edit, and contains actual test output — not just exit code 0, not a one-line summary. |
| D | Runtime evidence log | For `connected` / `deployed` / `executed` claims, a log file with `started_at` (ISO 8601), the `command` that ran, raw stdout, and `exit_code: 0` — newer than the last edit. |
| E | Spec contract | The YAML spec itself is valid: a `deliverable` with a name, known claims, parseable timestamps. |

## Anti-fake rules (hard requirements)

These are the whole point, and they are not configurable off except where
noted:

- **An agent's summary is not evidence.** The checker reads artifacts
  only, never the agent's report of its own work.
- **Exit code 0 alone is not evidence.** A wrapper can short-circuit a
  build and return 0 while the real artifact is hours stale (case 5).
- **Offline / mock / dry-run output is not a real run.** Logs containing
  `offline`, `mock`, `dry-run`, `simulated` (or a custom
  `forbidden_markers` list) fail dimensions B and D.
- **Evidence must be newer than the last edit.** A test report or log
  from before the last edit proves nothing about the current code.

The one deliberate switch is the evidence-log rule itself:
`--evidence-log` / `--no-evidence-log` on the CLI, or
`runtime_evidence_log.required` in the spec (default: on). With it off,
dimensions B and D are skipped — and case 6 (the NSFC node switch: files
and offline tests all present, real connection never made) slips through.
That is the 6/10 vs 7/10 difference, and the switch exists so the
validation can be reproduced, not so the rule can be quietly dropped.

## Spec format

```yaml
handoffcheck: 1
deliverable:
  name: <string, required>            # what was delivered
  claims: [connected, deployed, executed]  # optional; triggers B and D
  last_edit_at: <ISO 8601>            # reference time for freshness checks
  files:                              # dimension A, one entry per artifact
    - path: <relative to the spec file>
      must_exist: true                # default true
      non_empty: false                # default false
      must_be_newer_than_last_edit: false  # default false
      newer_than: <path>              # optional, overrides last_edit_at
      json_required_keys: [k1, k2]    # optional; file must be valid JSON
  test_report:                        # dimension C
    path: <path>
    must_exist: true
    must_be_newer_than_last_edit: false
    must_contain: ["3 passed"]        # receipt strings the report must contain
    exit_code: 0
  runtime_evidence_log:               # dimension D
    log_file: <path>
    required: true                    # the 6/10 -> 7/10 switch
    required_when_claims: [connected, deployed, executed]
    must_contain: ["connected to 127.0.0.1:9097"]
    forbidden_markers: [offline, mock]  # optional; overrides the defaults
  connection:                         # dimension B
    log_file: <path>                  # defaults to the evidence log file
    must_contain: ["connected to ..."]
  git:
    require_committed: false          # files must be committed in HEAD
```

An evidence log is a plain-text record of one real run:

```
started_at: 2026-12-06T11:00:00+08:00
command: clash-verge --list
node-a: latency 12ms
connected to 127.0.0.1:9097
exit_code: 0
```

## What it does not check

Honest limits, from the validation cases:

- **Content correctness** — whether a number, price, or convention in a
  file is right (cases 8, 9). A log proves something ran, not that it
  computed correctly.
- **Delivery to a person** — whether a file was actually sent to someone
  (case 7). Sending is not in the repository, so no log can prove it.
- **Memory / context continuity** — whether the next agent actually
  picked up where the last one left off.

## How it differs from nearby tools

The exact combination — arbitrary real handoffs + a YAML delivery spec +
a run-evidence log with anti-fake rules + connection verification — had no
existing implementation when this was built (researched 2026-12-07).
Closest relatives: the `verified-handoff` Claude Code skill (evidence
receipts, but a skill in a 9-star repo, not a standalone checker, no
connection checks, no anti-fake rules) and terminal-bench's pytest
verifier pattern (a benchmark harness, not a checker for arbitrary
handoffs). SpecStory records sessions but does not verify them. The
frameworks (OpenAI Agents SDK, CrewAI, LangGraph, AutoGen) orchestrate;
none of them verifies delivery.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"  # or: pip install pytest
.venv/bin/python -m pytest   # 40 tests, including one per validation case
```

## License

MIT. See [LICENSE](LICENSE).
