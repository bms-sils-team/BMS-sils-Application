# No-entry fixture of the safety data (approval pending)

Test data for `tests/python/test_safety_data.py` and the static rules of the safety concept. Not an approval record
and not a machine source: no team decision rests on these files, and the platform never loads them by default.

| file | sha256 (LF bytes) | what it is |
|---|---|---|
| `SC-M50T-3S4P-V0.yaml` | `98365ced93108ba72f6ecbbe0bd73b4d3d1497096e38c1441ae76721b99de586` | `requirements/safety/SC-M50T-3S4P-V0.yaml` as transcribed from revision 3 on 2026-11-09, before the approval entries were applied: every item that revision 3 approves has status `assumed` and `safety_concept.approvals` is empty; its binding of the safety set names the set file below |
| `REQSET-M50T-3S4P-SAFETY-V0.yaml` | `d72699ed41b6c6f45e4c29efd9f23f5d234de88959e624ee1578a24bf2275e1f` | `requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml` in the same form: 17 rows with status `assumed`, `reqset.approvals: []` |

Both files are byte copies of the machine files as gate 1 of the implementation run checked them (2026-11-09). The
file headers still describe them as the machine form; this README is what makes them a fixture.

On 2026-11-09 the team lead reviewed and confirmed the 189 approval entries that Claude had transcribed from revision 3
(`docs/safety/decisions.md`, "Team lead confirmation of 2026-11-09"). On 2026-11-10 the entries were applied to the
machine files under `requirements/`, dated 2026-11-09, with the approvals tool `tools/safety/apply_approvals.py`. Run
from the repository root,

    python -P tools/safety/apply_approvals.py apply --source tests/fixtures/safety/approvals_pending --date 2026-11-09 --out <folder>

writes the machine files byte for byte from these two files into `<folder>`. The tool needs only files of the
repository: its data file `tools/safety/approvals_pending.yaml` (the prepared entries), these two files and
`docs/safety/requirements_draft.yaml`. It was first kept in the implementation run's git-ignored work folder and moved
to `tools/safety/` on 2026-11-10 (review finding F16). `tests/python/test_safety_data.py` runs this command into a
temporary folder and compares the result with the machine files, and checks that every file the command names exists
and is not ignored by git.

The fixture keeps the approval-pending path tested (every row usable with effective status `assumed`, no approval
entry, nothing approved). `test_pending_fixture_is_the_machine_files_without_the_entries` compares the parsed data, so
the header comments may differ; it fails when the machine files change in anything but the statuses, the entries, the
binding of the safety set and the change-log entry of the approvals step (dated 2026-11-10); then this fixture has to
be written again from them.

The folder is not named `data/`: the repository's `.gitignore` ignores every folder of that name (raw datasets).
