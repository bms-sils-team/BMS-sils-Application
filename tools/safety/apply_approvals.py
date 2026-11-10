"""Prepare and apply the D-12 approval entries of revision 3 to copies of the machine files (design 9.6 Phase 1 item 2).

Tool of the safety implementation run. It was first kept in the run's git-ignored work folder; on 2026-11-10 it moved
here together with its data file tools/safety/approvals_pending.yaml (review finding F16), so that the regeneration
that tests/fixtures/safety/approvals_pending/README.md and tests/fixtures/safety/approvals_applied/README.md document
needs only files of the repository. Its behaviour did not change; only the comment lines it writes now name this
path (the TEST FIXTURE note of a fixture and the header of approvals_pending.yaml). After the review of 2026-11-10
`apply` makes and checks both files before it writes either, and then writes them together (write_together), so a
failed text edit or check leaves the --out folder as it was: before, the set file was written first, and a concept
edit that failed left a new set file next to an old concept whose binding no longer named it.

The 189 approval entries of revision 3 (docs/safety/requirements_draft.yaml, commit 1b89c1e: 172 in Document 1, 17 in
Document 2) were transcribed by Claude and count as the team lead's entries only after the team lead has reviewed
them. The machine files requirements/safety/SC-M50T-3S4P-V0.yaml and requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml
were therefore first written with no entry and no status `approved` (the "no-entry form"). The team lead reviewed and
confirmed the entries on 2026-11-09 (docs/safety/decisions.md, "Team lead confirmation of 2026-11-09"); the approvals
step of 2026-11-10 applied them, dated 2026-11-09, with `apply` below and copied the result over the machine files.
The no-entry form is kept, byte for byte, as the test fixture tests/fixtures/safety/approvals_pending/ (the
approval-pending path) and is the source `apply` works on from then on.

    pending                 write tools/safety/approvals_pending.yaml (next to this file): one entry per item that
                            revision 3 approves, {scope, role, by: team lead, date: null, decision, concept_version |
                            reqset_version, content_sha256}, with the hash taken on the machine-file item AFTER the
                            statuses are set to approved (see below)
    check [--source DIR]    verify that approvals_pending.yaml still matches the files in DIR (default: the machine
                            files); the hashes ignore the top-level statuses, so the no-entry form and the applied form
                            both match (exit 1 if not)
    apply --date D --out DIR [--fixture] [--source DIR]
                            write copies of both files into DIR with the statuses set to approved and the entries
                            inserted, dated D (the date of the team lead's confirmation; both files are made and
                            checked first, then written together, so a failure writes nothing); the concept's
                            binding of the safety set is refilled with the sha256 of the new set file. The source
                            (default: the machine files) must be the no-entry form: a source that already carries
                            entries or an approved status is refused. --fixture marks the copies as a test fixture
                            (tests/fixtures/safety/approvals_applied/); without it the header says that the entries
                            are the team lead's confirmed entries (the form of the machine files). The concept also
                            gets the change-log entry of the approvals step (dated 2026-11-10, the day the step ran),
                            its header list of differences counts that entry, and the comment above threshold_setup
                            records the team lead's confirmation of the D-20 wording (2026-11-09); none of these is in
                            an approval scope, so no content hash changes (review of 2026-11-10).

What "set to approved" means (exactly the statuses revision 3 marks approved, no other):
  * the top-level `status` of every approved item (the 189 scopes);
  * the value statuses revision 3 marks approved inside approved goals: asil, detection_threshold, latch_threshold,
    ftti and each SG-OCUR detection_thresholds row (latent_sensing_faults.fdti stays assumed, as in revision 3);
  * safety_concept.timing.hold_exception (the structured form of the approved K = 1 exception of D-04);
  * the statuses of the hazardous events inside `hara` are the HE-xx items themselves.
Planned rows (v3) and the items revision 3 keeps assumed (FSR-SENS-03, TSR-SENS-03, SWSR-SENS-05, the concept header)
stay assumed.

content_sha256 (D-12, bms_core.requirements.content_sha256): sha256 over UTF-8 of json.dumps(item without its own
top-level `status` and `approvals`, sort_keys=True, separators=(",", ":"), ensure_ascii=False). Nested statuses are
content, so the hash of a goal, of `hara` and of `safety_concept.timing` is taken after the flips above (the
implementation plan: "compute concept hashes after the draft-to-approved flips"); for every other item the flip does
not change the hash.

The text of the files is edited in place (comments and layout stay); after every edit the result is parsed and
compared with the expected data, so a wrong text edit stops the tool.

Run from the repository root with the project Python (it needs PyYAML only; relative --source and --out folders are
taken from the repository root, whatever the working folder):
    python -P tools/safety/apply_approvals.py check
    python -P tools/safety/apply_approvals.py check --source tests/fixtures/safety/approvals_pending
    python -P tools/safety/apply_approvals.py apply --source tests/fixtures/safety/approvals_pending --date 2026-11-09 --out <folder>
    python -P tools/safety/apply_approvals.py apply --source tests/fixtures/safety/approvals_pending --date 2026-11-09 --out tests/fixtures/safety/approvals_applied --fixture
The first `apply` writes the machine files byte for byte into <folder>; the second writes the approvals-applied
fixture. tests/python/test_safety_data.py runs both into a temporary folder and compares the results with the files.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]          # the repository root (this file is tools/safety/apply_approvals.py)
# this tool as the notes it writes name it (repository-relative; tests/python/test_safety_data.py checks that it is)
TOOL = "tools/safety/apply_approvals.py"
REV3 = ROOT / "docs" / "safety" / "requirements_draft.yaml"
CONCEPT = ROOT / "requirements" / "safety" / "SC-M50T-3S4P-V0.yaml"
SAFETY = ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"
PENDING = Path(__file__).resolve().parent / "approvals_pending.yaml"
CONCEPT_ROLE = "safety-concept owner (team role)"
SET_ROLE = "requirements owner (team role)"
BY = "team lead"
BLOCK_SCOPES = ("safety_concept.timing", "safety_concept.status_words", "safety_concept.role_holders", "hara",
                "threshold_setup")
ID_LISTS = ("assumptions_of_use", "safety_goals", "functional_safety_requirements", "technical_safety_requirements",
            "software_safety_requirements")
GOAL_VALUE_KEYS = ("asil", "detection_threshold", "latch_threshold", "ftti")
# the approvals-applied test fixture (outside the git-ignored "data/" folders; 2026-11-09)
FIXTURE_DIR = "tests/fixtures/safety/approvals_applied/"
# the no-entry form of both files, byte for byte as transcribed on 2026-11-09 (kept as a fixture since 2026-11-10)
PENDING_FIXTURE_DIR = "tests/fixtures/safety/approvals_pending/"
CONCEPT_EMPTY = "  approvals: []                                   # D-12 entries; empty until the team lead's review (file header)\n"
SET_EMPTY = "  approvals: []                                  # D-12 entries are added after the team lead's review (file header)\n"
# the concept header's list of differences to revision 3: its approvals item once the entries are in
DIFF_EMPTY = "#   - every date is a quoted string; statuses as above; approvals in the header, empty for now;\n"
DIFF_FILLED = ("#   - every date is a quoted string; statuses as above; the approval entries in the header (not at\n"
               "#     the top level), dated {date}, with content_sha256 taken on the machine-file item;\n")
# the same list: the change log has one more entry once the entries are applied (review of 2026-11-10)
LOG_ONE = "#     unit_profile U1..U7 (design 7.7a, D-14) and one change-log entry;\n"
LOG_TWO = ("#     unit_profile U1..U7 (design 7.7a, D-14) and two change-log entries (the transcription and the\n"
           "#     approvals step);\n")
# the comment above threshold_setup: the team lead confirmed the D-20 wording with the entries (decisions.md)
D20_OPEN = ("# Text of record: decisions.md (D-20; the English wording was written by Claude from the team lead's\n"
            "# message 1, clarification Q3 and the D-03 notes, and its confirmation is open). The platform never\n")
D20_CONFIRMED = ("# Text of record: decisions.md (D-20; the English wording was written by Claude from the team lead's\n"
                 "# message 1, clarification Q3 and the D-03 notes, and the team lead confirmed it on 2026-11-09:\n"
                 "# decisions.md, \"Team lead confirmation of 2026-11-09\"). The platform never\n")
# the change-log entry of the approvals step (the step ran on 2026-11-10, local date; the entries carry the date of
# the team lead's confirmation). `changes` lies in no approval scope, so no content hash depends on it.
APPROVALS_STEP_DATE = "2026-11-10"
APPROVALS_STEP_BY = "Claude (safety implementation run, approvals step)"


def approvals_change(date: str, n_concept: int, n_set: int, version: str) -> dict:
    """The change-log entry that records the applied approval entries (critique of 2026-11-10: the change log must
    say what the file carries)."""
    return {"date": APPROVALS_STEP_DATE, "by": APPROVALS_STEP_BY, "ids": ["*"],
            "reason": (f"the team lead reviewed and confirmed the {n_concept + n_set} approval entries transcribed from "
                       f"revision 3 on {date} (decisions.md, Team lead confirmation of 2026-11-09)"),
            "impact": (f"{n_concept} entries in safety_concept.approvals and {n_set} in reqset.approvals of "
                       f"REQSET-M50T-3S4P-SAFETY-V0, dated {date}, bound to content_sha256 and version {version}; "
                       "every status that revision 3 approves is approved, and so is timing.hold_exception; the "
                       "binding of the safety set (reqsets) names the new set file; no value changed")}


def change_line(entry: dict) -> str:
    """One change-log entry as a flow mapping on one line, in the form of the file's other entries."""
    ids = ", ".join(json.dumps(i, ensure_ascii=False) for i in entry["ids"])
    return (f'  - {{date: "{entry["date"]}", by: {json.dumps(entry["by"], ensure_ascii=False)}, ids: [{ids}], '
            f'reason: {json.dumps(entry["reason"], ensure_ascii=False)}, '
            f'impact: {json.dumps(entry["impact"], ensure_ascii=False)}}}\n')


# ----------------------------------------------------------------------------------------- D-12 recipe
def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def content_sha256(item: dict) -> str:
    body = {k: v for k, v in item.items() if k not in ("status", "approvals")}
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------------------- items by scope
def concept_item(doc: dict, scope: str) -> dict:
    """The concept item an approval scope names: a block path, a list entry with that id, or a hazardous event."""
    if scope in BLOCK_SCOPES:
        node = doc
        for part in scope.split("."):
            node = node[part]
        return node
    for key in ID_LISTS:
        for it in doc.get(key, []):
            if it.get("id") == scope:
                return it
    for it in doc["hara"]["hazardous_events"]:
        if it["id"] == scope:
            return it
    raise KeyError(f"no concept item for scope {scope}")


def set_item(doc: dict, scope: str) -> dict:
    for r in doc["requirements"]:
        if r["id"] == scope:
            return r
    raise KeyError(f"no requirement {scope}")


def rev3_entries() -> tuple[list[dict], list[dict]]:
    d1, d2 = list(yaml.safe_load_all(REV3.read_text(encoding="utf-8")))
    return d1["approvals"], d2["reqset"]["approvals"]


def flip_concept_data(doc: dict, scopes: list[str]) -> dict:
    """Expected data after the flips (module docstring)."""
    out = copy.deepcopy(doc)
    for scope in scopes:
        item = concept_item(out, scope)
        item["status"] = "approved"
        if scope.startswith("SG-"):
            for key in GOAL_VALUE_KEYS:
                if isinstance(item.get(key), dict) and "status" in item[key]:
                    item[key]["status"] = "approved"
            for row in item.get("detection_thresholds", []):
                row["status"] = "approved"
        if scope == "safety_concept.timing":
            item["hold_exception"]["status"] = "approved"
    return out


def flip_set_data(doc: dict, scopes: list[str]) -> dict:
    out = copy.deepcopy(doc)
    for scope in scopes:
        set_item(out, scope)["status"] = "approved"
    return out


# ----------------------------------------------------------------------------------------- pending entries
def pending_entries(concept_path: Path = CONCEPT, set_path: Path = SAFETY) -> dict:
    a1, a2 = rev3_entries()
    concept_doc = yaml.safe_load(concept_path.read_text(encoding="utf-8"))
    set_doc = yaml.safe_load(set_path.read_text(encoding="utf-8"))
    cver = concept_doc["safety_concept"]["version"]
    sver = set_doc["reqset"]["version"]
    flipped_c = flip_concept_data(concept_doc, [a["scope"] for a in a1])
    flipped_s = flip_set_data(set_doc, [a["scope"] for a in a2])
    concept = [{"scope": a["scope"], "role": CONCEPT_ROLE, "by": BY, "date": None, "decision": list(a["decision"]),
                "concept_version": cver, "content_sha256": content_sha256(concept_item(flipped_c, a["scope"]))}
               for a in a1]
    reqset = [{"scope": a["scope"], "role": SET_ROLE, "by": BY, "date": None, "decision": list(a["decision"]),
               "reqset_version": sver, "content_sha256": content_sha256(set_item(flipped_s, a["scope"]))}
              for a in a2]
    for e, a in zip(concept + reqset, a1 + a2):
        assert e["role"] == a["role"] and e["by"] == a["by"], (e["scope"], a["role"], a["by"])
    return {"concept": concept, "reqset": reqset}


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_pending() -> None:
    entries = pending_entries()
    rel = lambda p: p.relative_to(ROOT).as_posix()  # noqa: E731
    head = (
        "# D-12 approval entries prepared for the team lead's review (design 9.6 Phase 1 item 2; D-12).\n"
        "# NOT an approval record: every date is null. One entry per item that revision 3 of\n"
        "# docs/safety/requirements_draft.yaml (commit 1b89c1e) approves; scope, role, by and decision as in revision 3,\n"
        "# content_sha256 taken on the item of the machine file after its statuses are set to approved\n"
        "# (" + TOOL + ", module docstring). Written by apply_approvals.py pending.\n")
    body = {
        "generated_utc": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "sources": {
            "revision3": {"path": rel(REV3), "sha256": sha_file(REV3)},
            "concept": {"path": rel(CONCEPT), "sha256": sha_file(CONCEPT)},
            "reqset": {"path": rel(SAFETY), "sha256": sha_file(SAFETY)},
        },
        "counts": {"concept": len(entries["concept"]), "reqset": len(entries["reqset"])},
        "concept_approvals": entries["concept"],
        "reqset_approvals": entries["reqset"],
    }
    text = head + yaml.safe_dump(body, sort_keys=False, allow_unicode=True, width=200)
    PENDING.write_bytes(text.encode("utf-8"))
    print(f"wrote {rel(PENDING)}: {len(entries['concept'])} concept + {len(entries['reqset'])} reqset entries")


def load_pending() -> dict:
    return yaml.safe_load(PENDING.read_text(encoding="utf-8"))


def source_files(source: Path | None) -> tuple[Path, Path]:
    """The concept and the safety set to read: the machine files, or the two files of the same names in ``source``."""
    if source is None:
        return CONCEPT, SAFETY
    return source / CONCEPT.name, source / SAFETY.name


def check_pending(source: Path | None = None) -> int:
    concept_path, set_path = source_files(source)
    what = "the machine files" if source is None else f"the files in {source}"
    pend = load_pending()
    fresh = pending_entries(concept_path, set_path)
    ok = pend["concept_approvals"] == fresh["concept"] and pend["reqset_approvals"] == fresh["reqset"]
    print(f"approvals_pending.yaml matches {what}" if ok else
          f"approvals_pending.yaml is STALE: {what} changed; run `pending` again and review the diff")
    return 0 if ok else 1


# ----------------------------------------------------------------------------------------- text edits
def flow(entry: dict, version_key: str) -> str:
    dec = ", ".join(entry["decision"])
    return (f'    - {{scope: {entry["scope"]}, role: "{entry["role"]}", by: "{entry["by"]}", date: "{entry["date"]}", '
            f'decision: [{dec}], {version_key}: {entry[version_key]}, content_sha256: "{entry["content_sha256"]}"}}\n')


def _item_end(text: str, start: int, indent: int) -> int:
    """Index of the first line after `start` whose content starts at `indent` spaces or less (the end of the item)."""
    pos = text.index("\n", start) + 1
    while pos < len(text):
        line_end = text.find("\n", pos)
        line = text[pos:line_end if line_end >= 0 else len(text)]
        stripped = line.lstrip(" ")
        if stripped and len(line) - len(stripped) <= indent:
            return pos
        if line_end < 0:
            return len(text)
        pos = line_end + 1
    return len(text)


def _replace_in(text: str, start: int, end: int, old: str, new: str, count: int | None = None) -> str:
    seg = text[start:end]
    n = seg.count(old)
    if n == 0 or (count is not None and n != count):
        raise SystemExit(f"text edit: {old!r} found {n} times in span {text[start:start + 60]!r}")
    return text[:start] + seg.replace(old, new) + text[end:]


def _flip_status_line(text: str, start: int, end: int, indent: int) -> str:
    """Set the one `status: assumed` line at exactly `indent` spaces in text[start:end] to approved; a trailing
    comment keeps its column."""
    seg = text[start:end]
    found = list(re.finditer(rf"^( {{{indent}}})status: assumed( *)(#.*)?$", seg, re.MULTILINE))
    if len(found) != 1:
        raise SystemExit(f"text edit: {len(found)} status lines at indent {indent} in {seg[:60]!r}")
    m = found[0]
    new = f"{m.group(1)}status: approved"
    if m.group(3):
        new += (m.group(2)[1:] or " ") + m.group(3)
    return text[:start] + seg[:m.start()] + new + seg[m.end():] + text[end:]


def flip_concept_text(text: str, scopes: list[str]) -> str:
    for scope in scopes:
        if scope in ("safety_concept.timing", "safety_concept.status_words", "safety_concept.role_holders"):
            start = text.index(f"\n  {scope.split('.')[1]}:") + 1
            text = _flip_status_line(text, start, _item_end(text, start, 2), 4)
            if scope == "safety_concept.timing":
                text = _replace_in(text, start, _item_end(text, start, 2), "hold_exception: {k_ticks: 1, status: assumed,",
                                   "hold_exception: {k_ticks: 1, status: approved,", 1)
            continue
        if scope in ("hara", "threshold_setup"):
            start = text.index(f"\n{scope}:\n") + 1
            text = _flip_status_line(text, start, _item_end(text, start, 0), 2)
            continue
        m = re.search(rf"^( *)- (\{{)?id: {re.escape(scope)}[,\n]", text, re.MULTILINE)
        if not m:
            raise SystemExit(f"text edit: item {scope} not found")
        start = m.start()
        end = _item_end(text, start, len(m.group(1)))
        if m.group(2):  # flow item: its own status is the only `status: assumed` of the item
            text = _replace_in(text, start, end, "status: assumed", "status: approved", 1)
        else:           # block item: its own status line, plus the goal value statuses
            text = _flip_status_line(text, start, end, 4)
            end = _item_end(text, start, len(m.group(1)))
            if scope.startswith("SG-"):
                seg = text[start:end]
                out = []
                for line in seg.splitlines(keepends=True):
                    if re.match(r"^    (asil|detection_threshold|latch_threshold|ftti): \{", line) or \
                            re.match(r"^      - \{direction: ", line):
                        if line.count("status: assumed") != 1:
                            raise SystemExit(f"text edit: unexpected value status in {line[:80]!r}")
                        line = line.replace("status: assumed", "status: approved")
                    out.append(line)
                text = text[:start] + "".join(out) + text[end:]
    return text


def flip_set_text(text: str, scopes: list[str]) -> str:
    for scope in scopes:
        m = re.search(rf"^  - id: {re.escape(scope)}\n", text, re.MULTILINE)
        if not m:
            raise SystemExit(f"text edit: row {scope} not found")
        text = _flip_status_line(text, m.start(), _item_end(text, m.start(), 2), 4)
    return text


def _status_note(kind: str, date: str) -> str:
    """The header paragraph of a machine file once it carries the confirmed entries (``kind``: "set" or "concept")."""
    if kind == "set":
        return ("# Status: the team lead decided the content of these rows on 2026-11-08 (decisions.md) and on\n"
                f"# {date} reviewed and confirmed the approval entries that Claude had transcribed from revision 3\n"
                "# (decisions.md, \"Team lead confirmation of 2026-11-09\"). Every row has status `approved` and\n"
                f"# exactly one entry in reqset.approvals: dated {date} (the confirmation), with the D-xx ids\n"
                "# of the decisions of 2026-11-08 in `decision`, bound to the set version and to the row's\n"
                "# content_sha256 (D-12: sha256 over UTF-8 of json.dumps(row without its own top-level `status`\n"
                "# and `approvals`, sort_keys=True, separators=(\",\", \":\"), ensure_ascii=False), taken on the row\n"
                "# as yaml.safe_load returns it). A row edited after its approval, or a new set version, makes the\n"
                "# approval stale: the row then counts as assumed, with a note, until the team lead adds a new\n"
                "# entry. No value of revision 3 is changed here.\n")
    return (f"# Status of the items. The team lead decided D-02..D-20 on 2026-11-08 and on {date} reviewed\n"
            "# and confirmed the approval entries that Claude had transcribed from revision 3 (decisions.md,\n"
            "# \"Team lead confirmation of 2026-11-09\"). Every item that revision 3 marks approved has status\n"
            "# `approved` here, with the value statuses inside it that revision 3 marks approved and\n"
            "# timing.hold_exception (the structured form of the approved K = 1 exception of D-04).\n"
            "# safety_concept.approvals holds exactly one entry per approved item {by, role, date, scope,\n"
            f"# concept_version, content_sha256, decision}}: dated {date} (the confirmation), with the D-xx\n"
            "# ids of the decisions of 2026-11-08 in `decision` and the hash taken with these statuses set,\n"
            "# because nested statuses are content (for example asil.status of a goal or the statuses of the\n"
            "# hazardous events inside `hara`). What revision 3 keeps assumed stays assumed: the header,\n"
            "# FSR-SENS-03, TSR-SENS-03, SWSR-SENS-05, the planned rows and SG-OVCH latent_sensing_faults.fdti.\n"
            "# An item edited after its approval, or a new concept version, makes the approval stale until the\n"
            "# team lead adds a new entry. The decided values themselves are the values of revision 3.\n")


def _status_paragraph(text: str, fixture: bool, date: str, where: str = FIXTURE_DIR, kind: str = "set") -> str:
    """Replace the "# Status ..." paragraph of the file header (up to the next "#" line or the closing rule).
    ``where`` names the fixture folder in the TEST FIXTURE note (the --out folder of ``apply --fixture``)."""
    start = text.index("\n# Status") + 1
    para_end = min(i for i in (text.find("\n#\n", start), text.find("\n# =====", start)) if i >= 0) + 1
    note = _status_note(kind, date)
    if fixture:
        note = ("# TEST FIXTURE (" + where + "): produced by " + TOOL + "\n"
                "# from the no-entry form (" + PENDING_FIXTURE_DIR + ") with the date " + date + ". It is\n"
                "# not an approval record and no team decision rests on it: the approval record is the machine\n"
                "# file under requirements/, which carries the same entries (the team lead's confirmation of\n"
                "# 2026-11-09, decisions.md).\n")
    return text[:start] + note + text[para_end:]


def _has_approvals(concept_doc: dict, set_doc: dict) -> list[str]:
    """Why a source is not the no-entry form: entries present or a status `approved` anywhere."""
    why = []
    if concept_doc["safety_concept"].get("approvals"):
        why.append("safety_concept.approvals is not empty")
    if set_doc["reqset"].get("approvals"):
        why.append("reqset.approvals is not empty")

    def walk(obj):
        if isinstance(obj, dict):
            if obj.get("status") == "approved":
                yield obj
            for v in obj.values():
                yield from walk(v)
        elif isinstance(obj, list):
            for v in obj:
                yield from walk(v)

    for name, doc in (("concept", concept_doc), ("safety set", set_doc)):
        n = sum(1 for _ in walk(doc))
        if n:
            why.append(f"{n} statuses `approved` in the {name}")
    return why


def _fixture_where(out_dir: Path) -> str:
    """The --out folder as the TEST FIXTURE note names it: repository-relative with a trailing slash."""
    try:
        return out_dir.resolve().relative_to(ROOT).as_posix() + "/"
    except ValueError:
        return out_dir.as_posix() + "/"


def apply(date: str, out_dir: Path, fixture: bool, source: Path | None = None) -> None:
    dt.date.fromisoformat(date)
    concept_path, set_path = source_files(source)
    pend = load_pending()
    fresh = pending_entries(concept_path, set_path)
    if pend["concept_approvals"] != fresh["concept"] or pend["reqset_approvals"] != fresh["reqset"]:
        raise SystemExit("approvals_pending.yaml is stale: run `pending` first and review the diff")
    concept_text = concept_path.read_text(encoding="utf-8")
    set_text = set_path.read_text(encoding="utf-8")
    concept_doc = yaml.safe_load(concept_text)
    set_doc = yaml.safe_load(set_text)
    why = _has_approvals(concept_doc, set_doc)
    if why:
        raise SystemExit(f"the source is not the no-entry form ({'; '.join(why)}): apply works on the files of "
                         f"{PENDING_FIXTURE_DIR} (--source)")
    c_scopes = [e["scope"] for e in pend["concept_approvals"]]
    s_scopes = [e["scope"] for e in pend["reqset_approvals"]]

    # 1. safety set: statuses, entries; its new sha256
    new_set = flip_set_text(set_text, s_scopes)
    entries = [dict(e, date=date) for e in pend["reqset_approvals"]]
    new_set = new_set.replace(SET_EMPTY, "  approvals:                                     # D-12 entries (one per row)\n"
                              + "".join(flow(e, "reqset_version") for e in entries), 1)
    where = _fixture_where(out_dir)
    new_set = _status_paragraph(new_set, fixture, date, where, kind="set")
    expect_set = flip_set_data(set_doc, s_scopes)
    expect_set["reqset"]["approvals"] = entries
    got_set = yaml.safe_load(new_set)
    if got_set != expect_set:
        raise SystemExit("the edited safety set does not parse to the expected data")
    for e in entries:
        assert content_sha256(set_item(got_set, e["scope"])) == e["content_sha256"], e["scope"]

    # 2./3. concept: binding of the new set file (its sha256 taken on the bytes it will be written with), statuses,
    # entries; nothing is written before both files are complete and checked (step 4)
    new_set_bytes = new_set.encode("utf-8")
    new_set_sha = hashlib.sha256(new_set_bytes).hexdigest()
    old_set_sha = concept_doc["safety_concept"]["reqsets"][1]["sha256"]
    assert concept_doc["safety_concept"]["reqsets"][1]["id"] == "REQSET-M50T-3S4P-SAFETY-V0"
    new_concept = concept_text.replace(f'sha256: "{old_set_sha}", role: tier2_safety_calibration_profile',
                                       f'sha256: "{new_set_sha}", role: tier2_safety_calibration_profile', 1)
    new_concept = flip_concept_text(new_concept, c_scopes)
    centries = [dict(e, date=date) for e in pend["concept_approvals"]]
    new_concept = new_concept.replace(CONCEPT_EMPTY, "  approvals:                                      # D-12 entries (one per approved item)\n"
                                      + "".join(flow(e, "concept_version") for e in centries), 1)
    new_concept = _status_paragraph(new_concept, fixture, date, where, kind="concept")
    new_concept = _replace_in(new_concept, 0, len(new_concept), DIFF_EMPTY, DIFF_FILLED.format(date=date), 1)
    new_concept = _replace_in(new_concept, 0, len(new_concept), LOG_ONE, LOG_TWO, 1)
    new_concept = _replace_in(new_concept, 0, len(new_concept), D20_OPEN, D20_CONFIRMED, 1)
    # the change log is the last block of the file: the entry of this step goes after its last line
    if not re.search(r"\nchanges:\n(  - \{[^\n]*\}\n)+\Z", new_concept):
        raise SystemExit("text edit: the concept does not end with its change log")
    change = approvals_change(date, len(centries), len(entries), concept_doc["safety_concept"]["version"])
    new_concept += change_line(change)
    expect_c = flip_concept_data(concept_doc, c_scopes)
    expect_c["safety_concept"]["reqsets"][1]["sha256"] = new_set_sha
    expect_c["safety_concept"]["approvals"] = centries
    expect_c["changes"].append(change)
    got_c = yaml.safe_load(new_concept)
    if got_c != expect_c:
        raise SystemExit("the edited concept does not parse to the expected data")
    for e in centries:
        assert content_sha256(concept_item(got_c, e["scope"])) == e["content_sha256"], e["scope"]

    # 4. both files are complete and checked: write them now, together (a failed edit or check above has written
    # nothing, so the --out folder, which may be the committed fixture folder, stays as it was)
    out_dir.mkdir(parents=True, exist_ok=True)
    set_out, concept_out = out_dir / SAFETY.name, out_dir / CONCEPT.name
    write_together([(set_out, new_set_bytes), (concept_out, new_concept.encode("utf-8"))])
    print(f"wrote {set_out} (sha256 {new_set_sha}) and {concept_out} (sha256 {sha_file(concept_out)}): "
          f"{len(entries)} + {len(centries)} entries dated {date}")


def write_together(files: list[tuple[Path, bytes]]) -> None:
    """Write every (path, bytes) through a temporary file in the same folder; the temporary files are renamed over
    their targets (os.replace, one rename per file) only once all of them are written, so an error while writing
    leaves every target as it was. The temporary files are removed whatever happens (review of 2026-11-10)."""
    staged: list[tuple[Path, Path]] = []
    try:
        for target, data in files:
            tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
            staged.append((tmp, target))
            tmp.write_bytes(data)
        for tmp, target in staged:
            os.replace(tmp, target)
    finally:
        for tmp, _ in staged:
            if tmp.exists():
                tmp.unlink()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pending")
    c = sub.add_parser("check")
    c.add_argument("--source", type=Path, help="folder with the two files (default: the machine files)")
    a = sub.add_parser("apply")
    a.add_argument("--date", required=True, help="date of the team lead's confirmation (YYYY-MM-DD)")
    a.add_argument("--out", required=True, type=Path)
    a.add_argument("--fixture", action="store_true")
    a.add_argument("--source", type=Path, help="folder with the two files in the no-entry form (default: the machine "
                                               "files; since 2026-11-10 " + PENDING_FIXTURE_DIR + ")")
    ns = ap.parse_args(argv)
    absolute = lambda p: None if p is None else (p if p.is_absolute() else ROOT / p)  # noqa: E731
    if ns.cmd == "pending":
        write_pending()
        return 0
    if ns.cmd == "check":
        return check_pending(absolute(ns.source))
    apply(ns.date, absolute(ns.out), ns.fixture, absolute(ns.source))
    return 0


if __name__ == "__main__":
    sys.exit(main())
