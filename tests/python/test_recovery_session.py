"""A tried recovery level as the session's own setting (the lead's go-ahead of 2026-11-24, 13:30):
bms_core.recovery.session_inputs and session_back.

After a trial of a recovery level (bms_core.recovery.trial_inputs), a person can make that level the one the session
runs with. The session's requirement set then is a copy of the set it started from with every level chosen so far, and
the session's DUT configuration has the level in the slot of the channel. It is the person's choice of a level; nothing
in it says that the level is right.

Expectations:

* the copy differs from the base set in the chosen levels only, says what it is in its id and its note, and lies in the
  folder of the caller; the base set and every file next to it are the files they were;
* twice: a second requirement, the same requirement with another value, and a value back at the base's own; when no
  level differs any more, the base set itself is the result;
* the same choices give the same bytes, and the file is not written again;
* the DUT configuration gets the level in its slot and names the resulting set, or says why its slot was left alone;
* a trial of the session's copy is a trial like any other, a trial of a trial copy stays refused, and a copy is no
  base for a session copy;
* a run judged with the copy names it in its record like any requirement set, and the record keeps its keys;
* with the shipped DUT and pack model (Python engine): a level of the table, made the session's level, recovers on the
  predicted tick.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from bms_core import dut_build as db
from bms_core import recovery
from bms_core.dut_config import derive_dut_config
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import ScenarioSpec
from test_recovery_advice_closed_loop import _run, _scenario, base  # noqa: F401  (base is a fixture)
from test_tier_b_optional_entries import NATIVE, SCENARIO, fake_engine  # noqa: F401  (a fixture)

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SAFETY = ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"
BASE_ID = "REQSET-M50T-3S4P-V0"
CUV, COV = "REQ-CUV-TRIP-01", "REQ-COV-TRIP-01"
OLD_RECORD_KEYS = {"run_id", "created_utc", "tier", "scenario", "reqset", "dut", "engine", "harness", "results", "artifacts"}


def _sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _files(folder: Path) -> list:
    return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*") if p.is_file())


@pytest.fixture
def params() -> dict:
    return derive_dut_config(load_requirement_set(M50T), temperature_c=25.0, np_cells=4)


def _but_recovery_level(view: dict) -> str:
    d = copy.deepcopy(view)
    d.pop("status", None)
    d.pop("approvals", None)
    d["recovery"]["condition"]["threshold"] = None
    return json.dumps(d, sort_keys=True, default=str)


def _differs_only_in(made_path: Path, levels: dict) -> None:
    """The set at ``made_path`` is the shipped one except for the recovery levels of ``levels`` ({requirement id: level})."""
    made, shipped = load_requirement_set(made_path), load_requirement_set(M50T)
    assert [r.id for r in made.requirements] == [r.id for r in shipped.requirements]
    for r in made.requirements:
        mine, theirs = oracle_view(r), oracle_view(shipped.by_id(r.id))
        if r.id in levels:
            assert mine["recovery"]["condition"]["threshold"]["value"] == levels[r.id]
            assert _but_recovery_level(mine) == _but_recovery_level(theirs), r.id
        else:
            assert json.dumps(mine, sort_keys=True, default=str) == json.dumps(theirs, sort_keys=True, default=str), r.id


def test_a_chosen_level_makes_a_copy_of_the_set_and_goes_into_its_slot(tmp_path, params):
    shipped, before, given = load_requirement_set(M50T), _files(ROOT / "requirements"), copy.deepcopy(params)
    sha = _sha(M50T)
    res = recovery.session_inputs(M50T, [], params, CUV, 2.8, tmp_path)
    assert res["reqset_id"] == f"{BASE_ID}-SESSION-CUV-REC-2800MV" and res["is_copy"]
    assert res["reqset_path"] == tmp_path / shipped.sha256[:12] / f"{BASE_ID}-SESSION-CUV-REC-2800MV.yaml"
    assert _files(tmp_path) == [f"{shipped.sha256[:12]}/{BASE_ID}-SESSION-CUV-REC-2800MV.yaml"]
    made = load_requirement_set(res["reqset_path"])
    assert (made.id, made.sha256, made.version) == (res["reqset_id"], res["reqset_sha256"], shipped.version)
    assert not made.meta.get("derived_from") and not made.meta.get("safety_concept")
    assert made.meta["note"] == res["note"] and res["note"].startswith(f"SESSION COPY of {BASE_ID} {shipped.version} (sha256 ")
    assert f"the recovery level of {CUV} is 2.8 V instead of 2.7 V" in res["note"] and "a person chose" in res["note"]
    _differs_only_in(res["reqset_path"], {CUV: 2.8})
    assert res["base"] == {"id": BASE_ID, "version": shipped.version, "sha256": shipped.sha256, "path": str(M50T)}
    assert res["changes"] == [{"req_id": CUV, "channel": "CUV", "unit": "V", "was": 2.7, "level": 2.8, "slot": 3}]
    assert (res["channel"], res["unit"], res["level"], res["was"], res["slot"]) == ("CUV", "V", 2.8, 2.7, 3)
    # the DUT configuration: the level in the recovery slot of CUV, nothing else, and it names the copy
    dut = res["dut_params"]
    assert res["slot_changed"] and res["slot_was"] == 2.7 and res["slot_unchanged_because"] == ""
    assert dut["thresholds"] == [*params["thresholds"][:3], 2.8, *params["thresholds"][4:]] and dut["delays"] == params["delays"]
    assert dut["derived_from"] == {**params["derived_from"], "reqset": made.id, "reqset_version": made.version,
                                   "reqset_sha256": made.sha256}
    assert dut["thresholds"] == derive_dut_config(made, temperature_c=25.0, np_cells=4)["thresholds"]   # what the copy gives
    assert params == given                                                   # the configuration handed in is not changed
    # no file of the repository changed: the shipped set is the file it was, and nothing was written next to it
    assert _sha(M50T) == sha and _files(ROOT / "requirements") == before
    # the same choice again gives the same bytes, and the file is not written again
    stamp = res["reqset_path"].stat().st_mtime_ns
    again = recovery.session_inputs(M50T, [], params, CUV, 2.8, tmp_path)
    assert again["reqset_sha256"] == res["reqset_sha256"] and again["reqset_path"].stat().st_mtime_ns == stamp
    assert recovery.level_change_text(res["changes"][0]) == f"the recovery level of {CUV} is 2.8 V instead of 2.7 V"


def test_twice_and_back_the_copy_holds_every_level_that_differs_from_the_base(tmp_path, params):
    first = recovery.session_inputs(M50T, [], params, CUV, 2.8, tmp_path)
    # a second requirement: the copy holds both, in the order of the set, and its id names both
    both = recovery.session_inputs(M50T, first["changes"], first["dut_params"], COV, 4.05, tmp_path)
    assert both["reqset_id"] == f"{BASE_ID}-SESSION-COV-REC-4050MV-CUV-REC-2800MV"
    assert [(c["req_id"], c["was"], c["level"], c["slot"]) for c in both["changes"]] == [(COV, 4.1, 4.05, 1), (CUV, 2.7, 2.8, 3)]
    assert both["dut_params"]["thresholds"][1] == 4.05 and both["dut_params"]["thresholds"][3] == 2.8
    assert (both["was"], both["slot_was"]) == (4.1, 4.1)
    _differs_only_in(both["reqset_path"], {COV: 4.05, CUV: 2.8})
    # the same requirement with another value: it takes the place of the earlier choice
    other = recovery.session_inputs(M50T, both["changes"], both["dut_params"], CUV, 2.75, tmp_path)
    assert other["reqset_id"] == f"{BASE_ID}-SESSION-COV-REC-4050MV-CUV-REC-2750MV"
    assert (other["was"], other["slot_was"], other["level"]) == (2.8, 2.8, 2.75)          # the level of the session until now
    assert [(c["req_id"], c["was"], c["level"]) for c in other["changes"]] == [(COV, 4.1, 4.05), (CUV, 2.7, 2.75)]
    _differs_only_in(other["reqset_path"], {COV: 4.05, CUV: 2.75})
    # a value back at the base's own is no change any more
    one = recovery.session_inputs(M50T, other["changes"], other["dut_params"], CUV, 2.7, tmp_path)
    assert one["reqset_id"] == f"{BASE_ID}-SESSION-COV-REC-4050MV" and [c["req_id"] for c in one["changes"]] == [COV]
    assert one["dut_params"]["thresholds"][3] == 2.7
    # and when no level differs, the base set itself is the result: no copy, nothing written
    written = _files(tmp_path)
    none = recovery.session_inputs(M50T, one["changes"], one["dut_params"], COV, 4.1, tmp_path)
    assert not none["is_copy"] and none["reqset_path"] == M50T and none["reqset_id"] == BASE_ID and none["changes"] == []
    assert none["dut_params"]["thresholds"] == params["thresholds"]
    assert none["dut_params"]["derived_from"]["reqset_sha256"] == load_requirement_set(M50T).sha256
    assert _files(tmp_path) == written and len(written) == 4       # every copy that was in use is still there


@pytest.mark.parametrize("req_id, level, words", [
    (CUV, 2.4, "must be above its trip level 2.5 V, not 2.4 V"),
    (CUV, 2.5, "must be above its trip level 2.5 V"),
    (COV, 4.3, "must be below its trip level 4.2 V, not 4.3 V"),
    (CUV, float("nan"), "must be above its trip level"),
    (CUV, "a lot", "a recovery level must be a number"),
    ("REQ-NOPE-01", 2.6, "holds no REQ-NOPE-01"),
    ("REQ-FET-LOGIC-01", 2.6, "is no trip requirement with a recovery level"),
])
def test_what_cannot_be_the_level_of_a_session_is_refused_and_writes_nothing(tmp_path, params, req_id, level, words):
    with pytest.raises(ValueError, match=words):
        recovery.session_inputs(M50T, [], params, req_id, level, tmp_path)
    assert _files(tmp_path) == []


def test_a_copy_or_a_derived_profile_is_no_base_and_a_trial_of_the_sessions_copy_is_a_trial(tmp_path, params):
    kept = recovery.session_inputs(M50T, [], params, CUV, 2.8, tmp_path / "session")
    # a trial of the session's copy is a trial like any other
    trial = recovery.trial_inputs(kept["reqset_path"], kept["dut_params"], COV, 4.0, tmp_path / "trial", of_run="RUN-9")
    assert trial["reqset_id"] == f"{BASE_ID}-SESSION-CUV-REC-2800MV-TRIAL-COV-REC-4000MV"
    made = load_requirement_set(trial["reqset_path"])
    assert made.by_id(COV).data["recovery"]["condition"]["threshold"]["value"] == 4.0
    assert made.by_id(CUV).data["recovery"]["condition"]["threshold"]["value"] == 2.8      # the session's level stays in it
    assert trial["dut_params"]["thresholds"][1] == 4.0 and trial["dut_params"]["thresholds"][3] == 2.8
    # a trial of a trial copy stays refused
    with pytest.raises(ValueError, match="is a trial copy already"):
        recovery.trial_inputs(trial["reqset_path"], trial["dut_params"], COV, 4.05, tmp_path / "trial2")
    # the copy of a session is made from the set the session started from, not from a copy or a derived profile
    for path, words in ((kept["reqset_path"], "is a copy already"), (trial["reqset_path"], "is a copy already"),
                        (SAFETY, "is a derived safety profile")):
        with pytest.raises(ValueError, match=words):
            recovery.session_inputs(path, [], params, CUV, 2.75, tmp_path / "no")
    with pytest.raises(ValueError, match="holds no REQ-GONE-01"):                           # an earlier choice the set does not hold
        recovery.session_inputs(M50T, [{"req_id": "REQ-GONE-01", "level": 2.6}], params, CUV, 2.75, tmp_path / "no")
    assert not (tmp_path / "no").exists() and not (tmp_path / "trial2").exists()


def test_the_slot_of_the_dut_configuration_is_left_alone_when_it_is_not_this_requirements(tmp_path, params):
    none = recovery.session_inputs(M50T, [], None, CUV, 2.8, tmp_path)                      # a session without a configuration
    assert none["dut_params"] is None and not none["slot_changed"] and none["is_copy"]
    short = recovery.session_inputs(M50T, [], {"thresholds": [4.2, 4.1], "delays": [1, 1]}, CUV, 2.8, tmp_path)
    assert not short["slot_changed"] and short["dut_params"]["thresholds"] == [4.2, 4.1]
    assert short["slot_unchanged_because"] == "the DUT configuration has no recovery slot for CUV (2 thresholds)"
    assert "derived_from" not in short["dut_params"]
    elsewhere = copy.deepcopy(params)
    elsewhere["derived_from"]["requirements"]["CUV"] = "REQ-CUV-TRIP-02"
    res = recovery.session_inputs(M50T, [], elsewhere, CUV, 2.8, tmp_path)
    assert not res["slot_changed"] and res["dut_params"]["thresholds"] == params["thresholds"]
    assert res["slot_unchanged_because"] == f"the DUT configuration takes its CUV levels from REQ-CUV-TRIP-02, not from {CUV}"
    assert res["dut_params"]["derived_from"]["reqset"] == res["reqset_id"]                  # it is still the session's set
    # what a person put into the configuration stays: an edit, a gauge settings file
    edited = {**copy.deepcopy(params), "edited_in_ui": "2026-11-24T13:40:00", "gauge_file": {"file": "pack.gg.csv"}}
    edited["thresholds"][5] = -30.0
    res = recovery.session_inputs(M50T, [], edited, CUV, 2.8, tmp_path)
    assert res["slot_changed"] and res["dut_params"]["thresholds"][5] == -30.0 and res["dut_params"]["thresholds"][3] == 2.8
    assert res["dut_params"]["edited_in_ui"] == "2026-11-24T13:40:00" and res["dut_params"]["gauge_file"] == {"file": "pack.gg.csv"}


def test_the_way_back_puts_the_slots_back_and_names_the_base_set(tmp_path, params):
    first = recovery.session_inputs(M50T, [], params, CUV, 2.8, tmp_path)
    both = recovery.session_inputs(M50T, first["changes"], first["dut_params"], COV, 4.05, tmp_path)
    edited = {**both["dut_params"], "edited_in_ui": "2026-11-24T13:45:00"}
    edited["thresholds"] = [*edited["thresholds"][:5], -30.0, *edited["thresholds"][6:]]
    back = recovery.session_back(M50T, edited, {first["slot"]: first["slot_was"], both["slot"]: both["slot_was"]})
    assert back["thresholds"] == [*params["thresholds"][:5], -30.0, *params["thresholds"][6:]]      # the two slots, nothing else
    shipped = load_requirement_set(M50T)
    assert (back["derived_from"]["reqset"], back["derived_from"]["reqset_sha256"]) == (BASE_ID, shipped.sha256)
    assert back["edited_in_ui"] == "2026-11-24T13:45:00" and edited["thresholds"][3] == 2.8          # the input is not changed
    assert recovery.session_back(M50T, None, {3: 2.7}) is None


def test_a_run_judged_with_the_copy_names_it_like_any_requirement_set(tmp_path, params, fake_engine):  # noqa: F811
    """run_tier_b with the recorded engine result of SCN-COV-CL-301 and the session's copy: the record names the copy
    (id, sha256, path) in the block every record has, and keeps its keys; the advice of the run is that of a run, not of
    a trial."""
    from bms_core.tier_b import run_tier_b

    kept = recovery.session_inputs(M50T, [], params, COV, 4.05, tmp_path / "session")
    rs = load_requirement_set(kept["reqset_path"])
    rec = run_tier_b(ScenarioSpec.load(SCENARIO), rs, json.loads(NATIVE.read_text(encoding="utf-8")), kept["dut_params"],
                     out_dir=tmp_path / "RUN-S", coverage=True)
    assert rec["engine"]["engine_status"] == "ok" and set(rec) == OLD_RECORD_KEYS
    assert rec["reqset"]["id"] == f"{BASE_ID}-SESSION-COV-REC-4050MV" and rec["reqset"]["sha256"] == kept["reqset_sha256"]
    assert Path(rec["reqset"]["path"]) == kept["reqset_path"]
    assert json.loads((tmp_path / "RUN-S" / "job.json").read_text(encoding="utf-8"))["dut"]["params"]["thresholds"][1] == 4.05
    doc = recovery.read_advice(tmp_path / "RUN-S")
    assert doc["reqset"]["id"] == rec["reqset"]["id"] and doc["reqset"]["trial"] is False
    assert doc["advice"][0]["recovery"]["level"] == 4.05


@pytest.mark.skipif(db.find_vcvars()[0] is None, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
def test_with_the_shipped_dut_a_level_made_the_sessions_recovers_on_the_predicted_tick(tmp_path, base):  # noqa: F811
    """The Python engine, the shipped v2 DUT and pack model: CUV does not recover with 2.95 V; a level of the table is
    made the level of the session, and the next run of the scenario, with the session's set and DUT configuration,
    recovers on the tick the table gave."""
    spec = _scenario("SCN-ADVICE-CUV-01", 0.010, [-25.0, 0.0, 4.0], [CUV])
    _, doc = _run(spec, base["rs"], base["params"], base["desc"], tmp_path / "first")
    (e,) = doc["advice"]
    row = next(r for r in e["levels"] if r["reached"] and not r.get("present") and not r.get("highest"))
    kept = recovery.session_inputs(base["path"], [], base["params"], CUV, row["level"], tmp_path / "session")
    assert kept["is_copy"] and recovery.SESSION_MARK in kept["reqset_id"] and kept["slot_changed"]
    rec2, doc2 = _run(spec, load_requirement_set(kept["reqset_path"]), kept["dut_params"], base["desc"], tmp_path / "second")
    assert rec2["reqset"]["id"] == kept["reqset_id"] and doc2["reqset"]["trial"] is False
    (e2,) = doc2["advice"]
    assert e2["recovery"]["recovered"] and e2["recovery"]["level"] == row["level"] and e2["recovery"]["tick"] == row["recovery_tick"]
    assert e2["diode"]["conducting_s"] == row["diode"]["conducting_s"]
