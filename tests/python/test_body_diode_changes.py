"""When a declared body diode limit is exceeded, the results say what can be changed (the lead's words of 2026-11-24:
a FAIL of the body diode limit should come with a direction for an improvement in the results).

CHK-BODY-DIODE is the verdict and is not touched. bms_core.oracle.body_diode.body_diode_use says, per FET, which
protection flags were set while its diode carried the current and whether the limit was exceeded as the check counts it;
bms_core.recovery.diode_change_lines makes the sentences: the facts of the run, then the current, the FET, the state
and the part. run-b, the report and page ⑥ show them under the body diode line.

Expectations:

* a run whose declared limit was exceeded: the facts with its numbers, the four places, no place called the right one;
  the protection that held the FET off is named from the flags of the log, or said to be unknown when none was set;
* "exceeded" is what the check counts (consecutive ticks that span more than for_s): the block and the verdict agree;
* a run without a declaration, or within its limit, has no block, no new key of the sentences, and the lines it had;
* the file follows its contract, and a file written before the new fields still gives the sentences;
* run-b prints the block, the report shows it, and page ⑥ shows it under "Body diodes in this run".
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from bms_core import recovery
from bms_core.oracle.body_diode import body_diode_check, body_diode_limit, body_diode_use
from bms_core.oracle.recovery_advice import advice_of_run
from bms_core.requirements import load_requirement_set, oracle_view
from test_recovery_advice import _dut, _inputs, _plant, _two_stretches
from test_recovery_run import _write_run
from test_app_live import _details  # noqa: E402  page ⑥ folds under its verdict summary

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SCHEMA = ROOT / "contracts" / "recovery_advice" / "1" / "recovery_advice.schema.json"
COV = "REQ-COV-TRIP-01"
DIODE = {"forward_voltage_v": 1.0, "max_power_w": 2.5}
N = 400
CLOSING = "These are the places where this run can change. None of them is called the right one here, and nothing is promised by them."


def _cov_then_two_discharges():
    """A charge takes the highest cell above its COV level until the shipped COV trips and the charge FET goes off; the
    cell stays above the recovery level, and 10 A of discharge then pass the body diode of the charge FET in two
    stretches (ticks 200 to 299 and 330 to 399) with a rest between them."""
    rs = load_requirement_set(M50T)
    vmax = np.full(N, 4.15)
    vmax[5:150] = 4.23
    vmax[150:] = 4.18
    current = np.zeros(N)
    current[0:60] = 8.0
    current[200:300] = -10.0
    current[330:] = -10.0
    req = oracle_view(rs.by_id(COV))
    log = _dut(_inputs(N, vmax=vmax, current=current), [req])
    assert log.tripped["COV"][199] == 1 and log.charge_enable[199] == 0 and log.discharge_enable[199] == 1
    return rs, req, log, current


def test_a_run_over_its_limit_gets_the_facts_and_the_four_places_from_its_numbers():
    rs, req, log, current = _cov_then_two_discharges()
    limit, plant = body_diode_limit(DIODE), _plant(N, current)
    use = body_diode_use(log, plant, limit)
    e = use["by_fet"]["charge"]
    assert e["tripped_while"] == ["COV"] and e["limit_exceeded"] is True and e["longest_over_limit_s"] == 10.0
    assert (e["conducting_s"], e["longest_stretch_s"], e["stretches"], e["peak_current_a"], e["heat_j"]) == (17.0, 10.0, 2, 10.0, 170.0)
    assert body_diode_check(log, plant, limit, COV).verdict == "FAIL"              # the verdict the block goes with
    lines = recovery.diode_change_lines(use, advice_of_run([req], log, plant, limit))
    assert lines == [
        "The charge FET was off (COV held it off), and a discharge current of up to 10.00 A passed its body diode for 17 s "
        "in all, 10 s in the longest stretch: up to 10.0 W against the declared limit of 2.5 W, 170 J of heat.",
        "The current: with the declared forward voltage of 1 V, a discharge current of up to 2.50 A stays within the limit; "
        "this run had 10.00 A.",
        "The FET: closing the charge FET again while a discharge current flows takes the current out of its diode, where "
        "the gauge IC or the firmware can do that. The platform does not model such a function, and whether this IC has "
        "one is for the person to read in its data sheet.",
        "The state: ending it sooner is a matter of the recovery level of the protection that holds the charge FET off "
        "(COV): the recovery card of COV of this run shows what other recovery levels would have done.",
        "The part: a FET whose body diode takes 10.0 W, the largest power of this run, or a declaration with the time the "
        "diode may be above the limit (for_s), if the data sheet of the FET gives one.",
        CLOSING]
    # a scenario that does not verify the requirement has no card to point at
    alone = recovery.diode_change_lines(use, [])
    assert alone[3] == ("The state: ending it sooner is a matter of the recovery level of the protection that holds the "
                        "charge FET off (COV); this run has no recovery card for it, because its scenario does not verify "
                        "that requirement.")
    assert alone[:3] == lines[:3] and alone[4:] == lines[4:]


def test_without_a_protection_flag_the_block_says_that_the_log_does_not_tell_why_the_fet_was_off():
    log, current = _two_stretches()                       # the charge FET off by its enable alone: no flag is set
    use = body_diode_use(log, _plant(len(current), current), body_diode_limit(DIODE))
    assert use["by_fet"]["charge"]["tripped_while"] == [] and use["by_fet"]["charge"]["limit_exceeded"] is True
    lines = recovery.diode_change_lines(use, [])
    assert lines[0].startswith("The charge FET was off (which protection held it off is not known from the log: no "
                               "protection flag was set), and a discharge current of up to 10.00 A passed its body diode for "
                               "49.6 s in all, 24.8 s in the longest stretch: up to 10.0 W against the declared limit of 2.5 W")
    assert lines[3] == ("The state: ending it sooner is a matter of the recovery level of the protection that holds the "
                        "charge FET off; the log does not say which protection that is.")
    assert len(lines) == 6 and lines[-1] == CLOSING


@pytest.mark.parametrize("declared, verdict, block", [
    (None, None, False),                                                           # no declaration: nothing is judged
    ({"forward_voltage_v": 1.0, "max_power_w": 20.0}, "PASS", False),              # 10 W within 20 W
    ({"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 30.0}, "PASS", False),   # above it, but never for longer than 30 s
    ({"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 20.0}, "FAIL", True),    # 24.8 s without a break
    ({"forward_voltage_v": 1.0, "max_power_w": 2.5}, "FAIL", True),
])
def test_the_block_goes_with_the_verdict_of_the_check_and_with_nothing_else(declared, verdict, block):
    log, current = _two_stretches()
    limit, plant = body_diode_limit(declared), _plant(len(current), current)
    use = body_diode_use(log, plant, limit)
    lines = recovery.diode_change_lines(use, [])
    assert bool(lines) == block
    if limit is None:
        assert "limit_exceeded" not in use["by_fet"]["charge"] and "longest_over_limit_s" not in use["by_fet"]["charge"]
        return
    assert body_diode_check(log, plant, limit, COV).verdict == verdict
    assert use["by_fet"]["charge"]["limit_exceeded"] is (verdict == "FAIL")
    if block and limit["for_s"] > 0:
        assert "against the declared limit of 2.5 W (which the power may exceed for 20 s)" in lines[0]
        assert ("a declaration with a longer time above the limit than the 20 s of this run's declaration (the longest "
                "stretch above the limit was 24.8 s)") in lines[4]


def _folder(tmp_path: Path, name: str, body_diode) -> Path:
    rs, req, log, current = _cov_then_two_discharges()
    run = _write_run(tmp_path / name, log, current, rs_path=M50T, verifies=[COV], body_diode=body_diode, scenario_id="SCN-MADE-DIODE")
    recovery.run_advice([COV], rs, run, diode=body_diode_limit(body_diode), scenario_id="SCN-MADE-DIODE")
    return run


def test_the_file_the_command_line_and_the_report_carry_the_block_only_for_a_run_over_its_limit(tmp_path):
    over = _folder(tmp_path, "RUN-OVER", DIODE)
    within = _folder(tmp_path, "RUN-WITHIN", {"forward_voltage_v": 1.0, "max_power_w": 20.0})
    undeclared = _folder(tmp_path, "RUN-UNDECLARED", None)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    docs = {run.name: recovery.read_advice(run) for run in (over, within, undeclared)}
    for doc in docs.values():
        assert [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(doc)] == []
    changes = docs["RUN-OVER"]["body_diode_use"]["changes"]
    assert changes[0].startswith("The charge FET was off (COV held it off), and a discharge current of up to 10.00 A")
    assert "the recovery card of COV of this run" in changes[3] and changes[-1] == CLOSING
    assert "changes" not in docs["RUN-WITHIN"]["body_diode_use"] and "changes" not in docs["RUN-UNDECLARED"]["body_diode_use"]
    # the command line: the block after the body diode line, and the lines of the other runs as they were
    printed = recovery.advice_lines(docs["RUN-OVER"])
    at = printed.index("  What can be changed (information, not a verdict):")
    assert printed[at - 1].startswith("  body diode of the charge FET: 17 s in all, 10 s without a break, up to 10.00 A")
    assert printed[at + 1:] == [f"    {line}" for line in changes]
    for name in ("RUN-WITHIN", "RUN-UNDECLARED"):
        lines = recovery.advice_lines(docs[name])
        assert lines[-1].startswith("  body diode of the charge FET: 17 s in all") and not [x for x in lines if "can be changed" in x]
    # a file written before the new fields gives the same sentences (the advice of the run names the protection)
    old = json.loads(json.dumps(docs["RUN-OVER"]))
    del old["body_diode_use"]["changes"]
    for key in ("tripped_while", "longest_over_limit_s", "limit_exceeded"):
        del old["body_diode_use"]["by_fet"]["charge"][key]
    assert recovery.advice_lines(old) == printed
    # the report
    from bms_core.report import build_report
    html = {}
    for run in (over, within):
        build_report(out=tmp_path / f"{run.name}.html", runs=[run])
        html[run.name] = (tmp_path / f"{run.name}.html").read_text(encoding="utf-8")
    assert "What can be changed (information, not a verdict):" in html["RUN-OVER"]
    assert "a discharge current of up to 2.50 A stays within the limit; this run had 10.00 A." in html["RUN-OVER"]
    assert "can be changed" not in html["RUN-WITHIN"] and "body diode of the charge FET: 17 s in all" in html["RUN-WITHIN"]


def test_page_6_shows_the_block_under_the_body_diodes_of_a_run_over_its_limit(tmp_path, monkeypatch):
    st_testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(tmp_path / "ui"))
    over = _folder(tmp_path, "RUN-OVER", DIODE)
    within = _folder(tmp_path, "RUN-WITHIN", {"forward_voltage_v": 1.0, "max_power_w": 20.0})
    (over / "recovery_advice.json").unlink()              # a folder of before the file: the page works it out from the logs
    at = st_testing.AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=300)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    at.sidebar.radio[0].set_value("⑥ Results").run()
    at.text_input(key="results_path").set_value(str(over)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not at.exception, at.exception
    said = "\n".join(str(m.value) for m in at.markdown)
    assert "Body diodes in this run" in "\n".join(str(s.value) for s in at.subheader)
    assert "**What can be changed**" in said
    assert ("- The charge FET was off (COV held it off), and a discharge current of up to 10.00 A passed its body diode for "
            "17 s in all, 10 s in the longest stretch: up to 10.0 W against the declared limit of 2.5 W, 170 J of heat.") in said
    assert "- The current: with the declared forward voltage of 1 V, a discharge current of up to 2.50 A stays within the limit" in said
    assert "- The FET: closing the charge FET again" in said and "The platform does not model such a function" in said
    assert "- The state: ending it sooner" in said and "the recovery card of COV of this run" in said
    assert "- The part: a FET whose body diode takes 10.0 W" in said
    notes = "\n".join(str(c.value) for c in at.caption)
    assert CLOSING in notes and "It is not a verdict (CHK-BODY-DIODE of this run is)" in notes
    assert "**COV did not recover in this run**" in said               # the card the state points at
    assert not (over / "recovery_advice.json").exists()                # opening a folder writes nothing into it
    at.text_input(key="results_path").set_value(str(within)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not at.exception, at.exception
    said = "\n".join(str(m.value) for m in at.markdown)
    assert "body diode of the charge FET: 17 s in all" in said and "What can be changed" not in said
