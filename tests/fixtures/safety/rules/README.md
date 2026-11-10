# Fixtures of the static rules of the safety concept

Test data for `tests/python/test_safety_rules.py` (bms_core/safety.py; design 8.4, design 9.5 tests 2, 4 and 11,
critique C14). Not an approval record and not a machine source: the platform never loads these files by default.

| file | what it is |
|---|---|
| `known_bad.yaml` | known-bad mutations of the two safety files: each case starts from a base form (`tests/fixtures/safety/approvals_pending/` or `tests/fixtures/safety/approvals_applied/`), applies its edits to the parsed YAML in a temporary folder, rebinds the edited set where the case says so, and names the findings the edits must add (one rule per case, apart from the documented overlap at the bound temperature 25 degC, which also breaks the configuration derivation (SR-11) and lets the 6.98 A row apply inside the mission envelope (SR-12)) |
| `expected_findings_real.json` | the findings of `static_rules` on the machine files (`requirements/safety/SC-M50T-3S4P-V0.yaml`, `requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml`, `requirements/REQSET-M50T-3S4P-V0.yaml`), which carry the approval entries the team lead confirmed on 2026-11-09: no problem, SR-03 information for the tier-1 rows ("not creditable"), SR-13 information for the four frozen V0 texts, the known deviations DEV-01 and DEV-02, no approval finding |
| `expected_findings_pending.json` | the findings on the no-entry form (`tests/fixtures/safety/approvals_pending/` with the committed V0): the same list plus one SR-08 information, "approval pending" for the D-04 hold exception, which is recorded but not approved there |

The two lists were reviewed before they were pinned (2026-11-10). They were written again the same day after a
review of the wording: the four SR-13 messages now say that REQSET-M50T-3S4P-V0 stays byte-identical until after the
demo (D-15), so the text is reported, not changed (D-15 schedules no text rework); nothing else changed. A change of a
finding's wording or of the data makes the pinned-list tests fail on purpose: review the new list, then write it again
from `bms_core.safety`:

    from bms_core import safety as S
    c = S.load_concept(); findings = [f.to_dict() for f in S.static_rules(c, S.load_reqsets(c))]

(JSON with `indent=1`, `sort_keys=True`, `ensure_ascii=False`, LF line ends). For the no-entry list, load the concept
and the safety set of `tests/fixtures/safety/approvals_pending/` instead
(`S.load_reqsets(c, paths={"REQSET-M50T-3S4P-SAFETY-V0": <that folder>/REQSET-M50T-3S4P-SAFETY-V0.yaml})`).
