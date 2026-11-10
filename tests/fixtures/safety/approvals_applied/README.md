# Approvals-applied fixture of the safety data

Test data for `tests/python/test_safety_data.py` and the static rules of the safety concept. Not an approval record:
no team decision rests on these files. The approval record is the pair of machine files under `requirements/`.

| file | what it is |
|---|---|
| `SC-M50T-3S4P-V0.yaml` | the no-entry form `tests/fixtures/safety/approvals_pending/SC-M50T-3S4P-V0.yaml` with the 172 approval entries of revision 3 applied: every item that revision 3 of `docs/safety/requirements_draft.yaml` approves has status `approved` and one entry `{scope, role, by, date, decision, concept_version, content_sha256}` in `safety_concept.approvals`; the binding of the safety set names the fixture set below |
| `REQSET-M50T-3S4P-SAFETY-V0.yaml` | the no-entry form of the safety set with the 17 row entries applied (`reqset.approvals`, `reqset_version` 0.3.0, `content_sha256`) |

Both are written by the approvals tool `tools/safety/apply_approvals.py`, run from the repository root:

    python -P tools/safety/apply_approvals.py apply --source tests/fixtures/safety/approvals_pending --date 2026-11-09 --out tests/fixtures/safety/approvals_applied --fixture

The command needs only files of the repository: the tool, its data file `tools/safety/approvals_pending.yaml` (the
prepared entries), the no-entry form in `tests/fixtures/safety/approvals_pending/` and
`docs/safety/requirements_draft.yaml`. Run again, it writes these two files byte for byte. The TEST FIXTURE note names
the `--out` folder, so a run into another folder differs in that note and, through the sha256 of the set file, in the
concept's binding of the set. `tests/python/test_safety_data.py` runs the command into a temporary folder and compares
the result with these files (the same data, the same content_sha256 of every entry, the same bytes apart from the
note), and checks that every file the command names exists and is not ignored by git. The tool makes and checks both
files before it writes either and then writes them together, so a run that fails leaves this folder as it was (review
of 2026-11-10; `test_a_failed_apply_leaves_the_out_folder_as_it_was`).

Since 2026-11-10 the machine files carry the same entries (the team lead confirmed them on 2026-11-09,
`docs/safety/decisions.md`, "Team lead confirmation of 2026-11-09"). This fixture is therefore the machine files with
another header note: its data equal the machine files except the binding of the safety set, which names the fixture
set (whose bytes differ only in that note). `test_approvals_fixture_equals_the_machine_files_but_for_its_note` pins
this; the fixture can be retired once no test or tool names this folder.

The same command was run again on 2026-11-10 after a review: the tool now also writes the change-log entry of the
approvals step (dated 2026-11-10) and records the team lead's confirmation of the D-20 wording in the comment above
`threshold_setup`, so the concept file of this fixture and the machine concept both changed in exactly these places;
the set file of this fixture was then byte for byte the one before (its note changed later, with the move described
next).

Until 2026-11-10 the tool lived in the implementation run's work folder, which `.gitignore` hides, so the command
above could not be repeated from a clone (review finding F16). It moved to `tools/safety/` with its data file, and
the same command was run with it on 2026-11-10: the TEST FIXTURE note of both files now names
`tools/safety/apply_approvals.py`, and with the new sha256 of the set file the concept's binding of the set changed
too. No other byte changed: every value, status, approval entry and content_sha256 is the one before.

The folder is not named `data/`: the repository's `.gitignore` ignores every folder of that name (raw datasets).
