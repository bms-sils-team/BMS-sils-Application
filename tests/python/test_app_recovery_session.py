"""Page ⑥: a tried recovery level becomes the session's own setting (the lead's go-ahead of 2026-11-24, 13:30),
headless with Streamlit AppTest.

The closed loop is the writer of made run folders of test_app_recovery_advice.py: a load to the CUV level, then a
charge, with the outputs of a DUT that does what the requirement set of the call says. So a run judged with the
shipped set does not recover, and a run judged with a copy that has a lower recovery level does.

Expectations:

* a finished trial shows "Use 2.650 V as the CUV recovery level of this session", on the card of the run it was tried
  for and on the view of the trial run itself;
* the button sets what the app reads: the session's requirement set is a copy under the app's own folder, the
  session's DUT configuration has the level in the CUV recovery slot, and the next run queued on page ⑤ gets both;
  the shipped set is the file it was and nothing is written next to it;
* the sidebar and page ③ say that the session runs with a copy, of which set, with which level instead of which, that
  it was chosen in this session, and how to go back; a visit of page ③ undoes nothing;
* "Back to <set>" and the choice of the set on page ③ both go back: the set, and the slot of the DUT configuration;
* twice: a trial of the session's copy is possible, and its level takes the place of the first one;
* a level that was tried with a copy of another set than the session's is not offered.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import pytest

from bms_core.requirements import load_requirement_set
from test_app_recovery_advice import (M50T, REQ, _first_run, _open, _page, _texts, _wait,  # noqa: F401
                                      fresh_runner, ui_dir, writer)                          # (three fixtures)

ROOT = Path(__file__).resolve().parents[2]
BASE_ID = "REQSET-M50T-3S4P-V0"
PAGE_3 = "③ Requirements & thresholds"


def _requirements_folder() -> list:
    return sorted((p.name, hashlib.sha256(p.read_bytes()).hexdigest()) for p in (ROOT / "requirements").rglob("*") if p.is_file())


def _copy_path(ui: Path, tail: str) -> Path:
    return ui / "session" / load_requirement_set(M50T).sha256[:12] / f"{BASE_ID}-SESSION-{tail}.yaml"


def _keep_key(run: Path) -> str:
    return f"recovery_keep_{run.name}_{REQ}"


def _trial(at, calls: list, run: Path, level: float, count: int) -> Path:
    """Queues a trial of ``level`` on the card of ``run`` and waits until the card offers the finished trial as the
    level of the session; the folder of the trial run."""
    key = f"{run.name}_{REQ}"
    at.number_input(key=f"recovery_trial_level_{key}").set_value(level).run()
    at.button(key=f"recovery_trial_run_{key}").click().run()
    assert not at.exception, at.exception
    _wait(calls, count)
    trial = calls[count - 1]["out_dir"]
    deadline, offered = time.time() + 60, False
    while not offered and time.time() < deadline:
        time.sleep(0.2)
        at.run()
        assert not at.exception, at.exception
        offered = any(b.key == _keep_key(trial) for b in at.button)
    assert offered, "the finished trial was not offered as the level of the session"
    return trial


def _queue_and_wait(at, calls: list, count: int) -> Path:
    """Queues the selected closed-loop scenario on page ⑤ and waits until its job shows as DONE; its run folder."""
    _page(at, "⑤ Run")
    next(b for b in at.button if b.label == "Start").click().run()
    _wait(calls, count)
    back = [b for b in at.button if b.label == "← Run settings"]       # Start opens the live view of page ⑤ (2026-12-03)
    if back:
        back[0].click().run()
    run = calls[count - 1]["out_dir"]
    deadline, done = time.time() + 60, False
    while not done and time.time() < deadline:
        at.run()
        table = next((d.value for d in at.dataframe if "job" in d.value.columns), None)
        done = table is not None and len(table[(table["run"] == run.name) & (table["status"] == "DONE")]) == 1
        if not done:
            time.sleep(0.1)
    assert done, f"{run.name} did not show as DONE on page ⑤"
    return run


def test_a_tried_level_becomes_the_level_of_the_session_and_page_3_goes_back(ui_dir, writer):
    shipped, folder = hashlib.sha256(M50T.read_bytes()).hexdigest(), _requirements_folder()
    at, run = _first_run(writer)
    trial = _trial(at, writer, run, 2.65, 2)
    keep = at.button(key=_keep_key(trial))
    assert keep.label == "Use 2.650 V as the CUV recovery level of this session"
    assert "The session's requirement set then becomes a copy with this level (now 2.7 V)" in _texts(at.caption)
    keep.click().run()
    assert not at.exception, at.exception
    # what the app itself reads: the session's requirement set and its DUT configuration
    copy_id, copy_path = f"{BASE_ID}-SESSION-CUV-REC-2650MV", _copy_path(ui_dir, "CUV-REC-2650MV")
    assert Path(at.session_state["reqset_path"]) == copy_path and copy_path.is_file()
    made = load_requirement_set(copy_path)
    assert made.id == copy_id and made.by_id(REQ).data["recovery"]["condition"]["threshold"]["value"] == 2.65
    params = at.session_state["dut_params"]
    assert params["thresholds"][3] == 2.65 and params["derived_from"]["reqset"] == copy_id
    assert params["derived_from"]["reqset_sha256"] == made.sha256
    # the card says what was changed and what was not
    said, note = _texts(at.success), _texts(at.caption)
    assert f"Changed: the requirement set of this session is {copy_id} (" in said
    assert f"a copy of {BASE_ID} in which the recovery level of {REQ} is 2.65 V instead of 2.7 V" in said
    assert "slot 3 of the session's DUT configuration (the CUV recovery level) is 2.65 V instead of 2.7 V" in said
    assert "The next runs queued on pages ④ and ⑤ use both." in said
    assert f"Not changed: no file of the repository ({BASE_ID} is the file it was), no gauge settings file and no firmware." in note
    assert "does not follow the DUT configuration" in note and "nothing here says that the level is right" in note
    # the sidebar says that the session runs with a copy
    assert f"**Requirement set:** {copy_id}" in _texts(at.sidebar.markdown)
    assert (f"A copy of this session: {BASE_ID} with CUV recovery 2.65 V (was 2.7 V), chosen on page ⑥. Page ③ goes back."
            in _texts(at.sidebar.caption))
    # no file of the repository changed
    assert hashlib.sha256(M50T.read_bytes()).hexdigest() == shipped and _requirements_folder() == folder
    # once it is the level of the session the card says so and offers it no more
    at.run()
    assert not [b for b in at.button if b.key == _keep_key(trial)]
    assert f"This session runs with 2.650 V as the CUV recovery level ({copy_id})." in _texts(at.caption)
    # the next run queued on page ⑤ gets the copy and the slot without another step
    again = _queue_and_wait(at, writer, 3)
    third = writer[2]
    assert third["rs"].id == copy_id and Path(third["rs"].path) == copy_path and third["params"]["thresholds"][3] == 2.65
    assert third["spec"].id == writer[0]["spec"].id and again.name == "RUN-T-2"
    assert f"Requirement set {copy_id}" in _texts(at.caption)
    # page ③: the copy is the chosen set, a visit undoes nothing, and the page says what the copy is
    _page(at, PAGE_3)
    choice = at.selectbox(key="reqset_select")
    # (since 2026-11-29 a choice says what its set is for in front of its file name)
    assert choice.value == copy_path.name and [o for o in choice.options if o.endswith(f" · {BASE_ID}.yaml")]
    assert list(choice.options)[-1] == (f"The copy of this session: {BASE_ID} with the recovery levels chosen on page ⑥ · "
                                        f"{copy_path.name}")
    assert Path(at.session_state["reqset_path"]) == copy_path
    told = _texts(at.info)
    assert f"This session runs with a copy of a requirement set. {copy_id} is {BASE_ID} v{made.version} (sha256 " in told
    assert f"in which the recovery level of {REQ} is 2.65 V instead of 2.7 V. This level was chosen on page ⑥ in this session" in told
    assert f"(tried in {trial.name})" in told and "not a requirement that was decided" in told
    assert "no file of the repository was changed. To go back, choose a requirement set above or press the button." in told
    assert at.session_state["dut_params"]["thresholds"][3] == 2.65
    back = at.button(key="recovery_keep_back")
    assert back.label == f"Back to {BASE_ID}"
    back.click().run()
    assert not at.exception, at.exception
    assert Path(at.session_state["reqset_path"]) == M50T and at.session_state["reqset_session"] is None
    assert at.session_state["dut_params"]["thresholds"][3] == 2.7
    assert at.session_state["dut_params"]["derived_from"]["reqset"] == BASE_ID
    choice = at.selectbox(key="reqset_select")
    assert choice.value == f"{BASE_ID}.yaml" and not [o for o in choice.options if copy_path.name in o]
    assert f"The session runs with {BASE_ID} again." in _texts(at.info) and "runs with a copy" not in _texts(at.info)
    assert "A copy of this session" not in _texts(at.sidebar.caption) and f"**Requirement set:** {BASE_ID}" in _texts(at.sidebar.markdown)
    assert copy_path.is_file()                                 # the copy stays: a run was judged with it


def test_twice_with_a_trial_of_the_sessions_copy_and_the_choice_of_a_set_goes_back(ui_dir, writer):
    at, run = _first_run(writer)
    first_trial = _trial(at, writer, run, 2.65, 2)
    # the view of the trial run itself offers the level too
    _open(at, first_trial)
    assert f"This run is a trial: it was judged with {BASE_ID}-TRIAL-CUV-REC-2650MV" in _texts(at.caption)
    keep = at.button(key=_keep_key(first_trial))
    assert keep.label == "Use 2.650 V as the CUV recovery level of this session"
    keep.click().run()
    assert not at.exception, at.exception
    first_copy = _copy_path(ui_dir, "CUV-REC-2650MV")
    assert Path(at.session_state["reqset_path"]) == first_copy
    # a run of the session's copy, and a trial of another level on it
    second = _queue_and_wait(at, writer, 3)
    assert writer[2]["rs"].id == f"{BASE_ID}-SESSION-CUV-REC-2650MV"
    _open(at, second)
    assert "**CUV recovered " in _texts(at.markdown)
    second_trial = _trial(at, writer, second, 2.60, 4)
    assert writer[3]["rs"].id == f"{BASE_ID}-SESSION-CUV-REC-2650MV-TRIAL-CUV-REC-2600MV"       # a trial like any other
    assert writer[3]["params"]["thresholds"][3] == 2.60
    keep = at.button(key=_keep_key(second_trial))
    assert keep.label == "Use 2.600 V as the CUV recovery level of this session"
    keep.click().run()
    assert not at.exception, at.exception
    # the session's copy holds what differs from the base set: the one level, with its value of now
    second_copy = _copy_path(ui_dir, "CUV-REC-2600MV")
    assert Path(at.session_state["reqset_path"]) == second_copy and first_copy.is_file() and second_copy.is_file()
    held = at.session_state["reqset_session"]
    assert [(c["req_id"], c["was"], c["level"]) for c in held["changes"]] == [(REQ, 2.7, 2.60)]
    assert held["dut_slots"] == {3: 2.7} and [e["level"] for e in held["log"]] == [2.65, 2.60]
    assert at.session_state["dut_params"]["thresholds"][3] == 2.60
    assert "slot 3 of the session's DUT configuration (the CUV recovery level) is 2.6 V instead of 2.65 V" in _texts(at.success)
    assert f"A copy of this session: {BASE_ID} with CUV recovery 2.6 V (was 2.7 V)" in _texts(at.sidebar.caption)
    # page ③: choosing the set the copy was made from goes back, the slot of the DUT configuration with it
    _page(at, PAGE_3)
    choice = at.selectbox(key="reqset_select")
    assert choice.value == second_copy.name
    assert f"(tried in {first_trial.name}, {second_trial.name})" in _texts(at.info)
    choice.set_value(f"{BASE_ID}.yaml").run()
    assert not at.exception, at.exception
    assert Path(at.session_state["reqset_path"]) == M50T and at.session_state["reqset_session"] is None
    assert at.session_state["dut_params"]["thresholds"][3] == 2.7
    at.run()
    assert not [o for o in at.selectbox(key="reqset_select").options if second_copy.name in o]
    assert "A copy of this session" not in _texts(at.sidebar.caption)


def test_a_level_tried_with_a_copy_of_another_set_is_not_offered(ui_dir, writer):
    at, run = _first_run(writer)
    trial = _trial(at, writer, run, 2.65, 2)
    _page(at, PAGE_3)
    at.selectbox(key="reqset_select").set_value("REQSET-POC-ILLUSTRATIVE.yaml").run()
    assert not at.exception, at.exception
    for folder in (run, trial):
        _open(at, folder)
        assert not [b for b in at.button if str(b.key).startswith("recovery_keep_")]
        assert (f"2.650 V was tried with a copy of {BASE_ID}, and this session runs with REQSET-POC-ILLUSTRATIVE: choose "
                f"{BASE_ID} on page ③ to make it the CUV recovery level of the session.") in _texts(at.caption)
    assert Path(at.session_state["reqset_path"]).name == "REQSET-POC-ILLUSTRATIVE.yaml"
