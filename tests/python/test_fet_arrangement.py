"""The arrangement of the charge FET and the discharge FET of a pack (``pack.fet_arrangement``; asked for by the lead on
2026-11-24: a pack may have separate charge and discharge paths in parallel instead of two FETs back to back).

Expectations:

* the declaration is one of two words; a job carries it, checked, only when the scenario declares it, and a scenario
  that says nothing gives the job it gave before; "parallel" together with a body diode limit is refused before a
  job is written, and "series" without a limit is taken: it states the arrangement, and nothing is checked;
* the conditions of a run record it; with "parallel" the run has no body diode limit for the judge, whatever else its
  job holds, so it gets no CHK-BODY-DIODE;
* the advice file of such a run says nothing of a body diode: no sentence, no column of its table, no body diode use;
* the picture of such a run names no body diode: no lamp, no frame, no tag, no diode drawn at a FET, and no advice to
  declare one; a sentence for the page says why. A run that says "series" or nothing has the picture it had. For a
  pack of 2S2P and of 5S4P as for 3S4P.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from bms_core.oracle.applicability import body_diode_of, fets_in_parallel, tier_b_conditions
from bms_core.oracle.body_diode import FET_ARRANGEMENTS, fet_arrangement
from bms_core.recovery import advice_document, level_rows, sentences
from bms_core.report.circuit import DIODE_ADVICE, PARALLEL_NOTE, circuit_svg, diode_advice, paths_note, state_at
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import ScenarioSpec
from bms_core.tier_b import scenario_to_job
from test_circuit_diode import DIODE, SVG, _after_an_overvoltage_trip, _texts

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
EXAMPLE = ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
JOB_SCHEMA = json.loads((ROOT / "contracts" / "job" / "1" / "job.schema.json").read_text(encoding="utf-8"))


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def _job(pack: dict) -> dict:
    spec = ScenarioSpec.load(EXAMPLE)
    spec.pack = {**spec.pack, **pack}
    return scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=0.1, coverage=False)


# ----------------------------------------------------------------------------- the declaration and the job
def test_the_declaration_is_one_of_two_words():
    assert FET_ARRANGEMENTS == ("series", "parallel")
    assert [fet_arrangement(x) for x in (None, "series", "parallel")] == [None, "series", "parallel"]
    for bad in ("Parallel", "back_to_back", "", 1, True, ["parallel"], {"kind": "parallel"}):
        with pytest.raises(ValueError, match="^fet_arrangement must be one of series, parallel, not "):
            fet_arrangement(bad)


def test_a_job_carries_the_arrangement_only_when_the_scenario_declares_it():
    plain = _job({})
    assert "fet_arrangement" not in plain["pack"]
    validator = jsonschema.Draft202012Validator(JOB_SCHEMA)
    for word in FET_ARRANGEMENTS:
        job = _job({"fet_arrangement": word})
        assert job["pack"]["fet_arrangement"] == word and [e.message for e in validator.iter_errors(job)] == []
        assert {**job, "pack": {k: v for k, v in job["pack"].items() if k != "fet_arrangement"}} == plain     # nothing else differs
    assert [e.message for e in validator.iter_errors({**plain, "pack": {**plain["pack"], "fet_arrangement": "both"}})]
    # FETs in series with their limit: the declaration of before, with the arrangement said too
    both = _job({"fet_arrangement": "series", "body_diode": DIODE})
    assert both["pack"]["fet_arrangement"] == "series" and both["pack"]["body_diode"] == {**DIODE, "for_s": 0.0}
    # separate paths have no diode to check
    with pytest.raises(ValueError, match="SCN-COV-CL-301: pack.fet_arrangement is 'parallel' and pack.body_diode is declared"):
        _job({"fet_arrangement": "parallel", "body_diode": DIODE})
    with pytest.raises(ValueError, match="SCN-COV-CL-301: pack.fet_arrangement must be one of series, parallel, not 'crossed'"):
        _job({"fet_arrangement": "crossed"})


def test_the_conditions_of_a_run_record_it_and_a_parallel_pack_has_no_diode_for_the_judge():
    base = {"ns": 3, "np": 4, "initial_soc": 0.9, "temperature_c": 25.0}
    stimulus = {"mode": "plant", "ts_s": 0.1, "stop_time_s": 10.0, "request": {"t": [0.0], "i_a": [-5.0]}}
    plain = tier_b_conditions(base, stimulus)
    assert plain.fet_arrangement is None and "fet_arrangement" not in plain.to_dict() and not fets_in_parallel(plain)
    assert not fets_in_parallel(None)
    series = tier_b_conditions({**base, "fet_arrangement": "series", "body_diode": DIODE}, stimulus)
    assert series.to_dict()["fet_arrangement"] == "series" and series.source["fet_arrangement"] == "job.json pack.fet_arrangement"
    assert body_diode_of(series) == {**DIODE, "for_s": 0.0} and not fets_in_parallel(series)
    stated_only = tier_b_conditions({**base, "fet_arrangement": "series"}, stimulus)
    assert body_diode_of(stated_only) is None                            # the check needs the limit
    parallel = tier_b_conditions({**base, "fet_arrangement": "parallel"}, stimulus)
    assert parallel.to_dict()["fet_arrangement"] == "parallel" and fets_in_parallel(parallel) and body_diode_of(parallel) is None
    # a job that somebody wrote by hand with both: the judge still has no diode to judge
    by_hand = tier_b_conditions({**base, "fet_arrangement": "parallel", "body_diode": DIODE}, stimulus)
    assert fets_in_parallel(by_hand) and body_diode_of(by_hand) is None
    odd = tier_b_conditions({**base, "fet_arrangement": "crossed"}, stimulus)
    assert odd.fet_arrangement is None and "not read: fet_arrangement must be one of" in odd.not_declared["fet_arrangement"]


# ----------------------------------------------------------------------------- the advice file
def test_the_advice_of_a_parallel_pack_says_nothing_of_a_body_diode():
    rs = load_requirement_set(M50T)
    plain = advice_document(["REQ-COV-TRIP-01"], rs, RECORDED, scenario_id="SCN-COV-CL-301")
    assert plain is not None and plain["advice"] and all("diode" in e for e in plain["advice"])
    assert any(sentences(e)["diode"] for e in plain["advice"]) and "fet_arrangement" not in plain
    assert any("current through the body diode" in row for e in plain["advice"] for row in level_rows(e))
    parallel = advice_document(["REQ-COV-TRIP-01"], rs, RECORDED, scenario_id="SCN-COV-CL-301", parallel=True)
    assert parallel is not None and len(parallel["advice"]) == len(plain["advice"]) and parallel["fet_arrangement"] == "parallel"
    assert "body_diode_use" not in parallel and parallel["body_diode"] is None
    for e, was in zip(parallel["advice"], plain["advice"]):
        assert "diode" not in e and all("diode" not in level for level in e["levels"])
        said, before = sentences(e), sentences(was)
        assert said["diode"] == [] and (said["title"], said["figures"], said["levels"]) == (before["title"], before["figures"], before["levels"])
        assert all(set(row) == {"recovery level", "reached in this run"} for row in level_rows(e))
    assert "body diode" not in json.dumps(parallel["advice"]).lower()
    # a limit handed in with it changes nothing: there is no diode to speak of
    assert advice_document(["REQ-COV-TRIP-01"], rs, RECORDED, diode={**DIODE, "for_s": 0.0}, parallel=True)["advice"] == parallel["advice"]


# ----------------------------------------------------------------------------- the picture
def _diode_marks(svg: str) -> dict:
    root = ET.fromstring(svg)
    return {"lamps": [el for el in root.iter(f"{SVG}circle") if el.get("data-lamp") == "BODY DIODE"],
            "marks": [el.get("data-diode") for el in root.iter(f"{SVG}rect") if el.get("data-diode")],
            "triangles": [el for el in root.iter(f"{SVG}path") if (el.get("d") or "").endswith(" Z") and el.get("fill") and
                          (el.get("d") or "").count("L") == 2]}


@pytest.mark.parametrize("ns,np_cells", [(3, 4), (2, 2), (5, 4)])
def test_the_picture_of_a_parallel_pack_names_no_body_diode(ns, np_cells):
    kw = {"ns": ns}
    series = _after_an_overvoltage_trip(pack={"np": np_cells, "body_diode": DIODE}, **kw)       # 9.82 W against 2.5 W
    silent = _after_an_overvoltage_trip(pack={"np": np_cells}, **kw)
    stated = _after_an_overvoltage_trip(pack={"np": np_cells, "fet_arrangement": "series"}, **kw)
    parallel = _after_an_overvoltage_trip(pack={"np": np_cells, "fet_arrangement": "parallel"}, **kw)
    by_hand = _after_an_overvoltage_trip(pack={"np": np_cells, "fet_arrangement": "parallel", "body_diode": DIODE}, **kw)

    for view in (parallel, by_hand):
        assert view["fets_parallel"] is True and view["body_diode"] is None
        for k in (5, 11, 150, 199):
            state = state_at(view, k)
            assert state["diode"] is None and state["diode_exceeded"] is None and state["fets_parallel"] is True
            svg = circuit_svg(state)
            marks = _diode_marks(svg)
            assert marks == {"lamps": [], "marks": [], "triangles": []}, (ns, np_cells, k)
            texts = _texts(svg)
            assert "BODY DIODE" not in texts and not any("body diode" in t or "limit exceeded" in t or t.startswith("FAIL") for t in texts)
            assert f"Pack {ns}S{np_cells}P" in texts and "CHG FET" in texts and "DSG FET" in texts and "a hazard" in texts
        assert diode_advice(view) is None and paths_note(view) == PARALLEL_NOTE
    assert "separate charge and discharge paths in parallel" in PARALLEL_NOTE and "no body diode carries it" in PARALLEL_NOTE

    # a pack that says "series", or nothing, has the picture it had: two diodes drawn, the lamp, and the marks of a current
    for view, lamp_text in ((series, "FAIL at 1.1 s"), (silent, "heat not known"), (stated, "heat not known")):
        assert view["fets_parallel"] is False and paths_note(view) is None
        state = state_at(view, 150)
        assert state["diode"]["fet"] == "charge" and state["fets_parallel"] is False
        marks = _diode_marks(circuit_svg(state))
        assert len(marks["lamps"]) == 1 and len(marks["triangles"]) == 2 and sorted(marks["marks"]) == ["frame", "tag"]
        assert lamp_text in _texts(circuit_svg(state)) and "! body diode 9.82 A · 14.0 s" in _texts(circuit_svg(state))
    assert diode_advice(silent) == DIODE_ADVICE == diode_advice(stated) and diode_advice(series) is None
    # the picture of a state made by hand follows its own key
    by_hand_state = {"t_s": 30.0, "ns": ns, "np": np_cells, "v_group": [4.15] * ns, "soc_group": [0.99] * ns, "i_pack_a": -5.78,
                     "i_cmd_a": -5.78, "charge_enable": False, "discharge_enable": True, "trips": {"COV": True}, "seen": {}}
    assert len(_diode_marks(circuit_svg(by_hand_state))["lamps"]) == 1
    assert _diode_marks(circuit_svg({**by_hand_state, "fets_parallel": True})) == {"lamps": [], "marks": [], "triangles": []}
    assert np.isfinite(float(state_at(parallel, 150)["i_pack_a"]))
