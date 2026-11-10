# Synthetic evidence for the roll-up of the safety concept

Test data for `tests/python/test_safety_rollup.py` (bms_core/safety_rollup.py; design 8.2, design 9.5 test 5,
static rule SR-14). Not evidence of any DUT: every suite in `rollup_cases.yaml` is made up to drive one rule of the
roll-up against the real safety concept and the real requirement sets.

| file | what it is |
|---|---|
| `rollup_cases.yaml` | named synthetic suites (results with their checks, written as `suite_result.json` into a temporary folder at test time, bound to the loaded sets by their sha256 unless a suite names other bytes) and the cases that combine them, each with the statuses, verdict counts, reasons, deviations and findings it expects |

What the cases cover: a FAIL is never hidden behind a status; the credited-only parent rule and the related block of
a goal; the recovery scope of a tier-2 row shown under its known deviation (DEV-01) and kept out of the goal; a FAIL
that a credited scope leaves out (a trip FAIL in a REC scenario, a recovery check, a late trip outside the
no-unintended-trip scope) counted in `fail_outside_scope` from the leaf up to the goal, never in its verdicts or
status; the v2_profile cap; an unbuilt new check; INCONCLUSIVE-only, plant-gated and declared-tier gaps; a DUT that
could not be judged in the trip scope; the early side of the no-unintended-trip scope (critique C12); a run outside a
row's applicability; unbound evidence (other bytes of a bound set, a set built from the setup table); setting-check
rows, which are never evidence; and the SR-14 cases (shared scenario ids of two sets, one key with two verdicts, one
scenario with two contents, several DUT builds, a run read once).

The real-evidence tests read committed files only (the Tier A suite of the shipped v2 DLL in `evidence/2026-11-06/`,
read only, and the closed-loop runs in `tests/fixtures/rejudge/closed_loop_3s4p/`), plus the Tier A suites of
REQSET-M50T-3S4P-V0 and of the safety set that the test module runs itself with the built v2 DLL (no git-ignored
output of an earlier run is read).
