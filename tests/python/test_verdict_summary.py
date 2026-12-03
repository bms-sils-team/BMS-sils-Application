"""The verdict summary of a closed-loop run (bms_core.report.verdict_summary, 2026-12-03): the band and the four cards
that page ⑥ and the report show on top of a run, from the sample the lead chose.

Expectations:

* a run whose body diode carried a current above the declared limit: the first sentence of the band says so with the
  numbers of the check, card 1 gives the power, the heat and the current with V_SD × current, card 2 says that no
  recovery level fits and what would (the level with the shortest time through the diode, or a smaller current),
  card 3 the time from the trip to no current; the badge says that the run was outside the validated range;
* a regenerating load the run declares is the lower part of card 1, in ms to the V_DS limit; a run that declares none
  says so in one line, and a pack with separate paths checks neither;
* a fault switched on while the run went on (NaN, a lost bus) is card 4: when it came, when the firmware went to its
  safe state and when the current stopped, observed and not judged. The flags a firmware sets in its safe state are
  no trips of a protection;
* a run without a trip and without a fault folds the cards that do not apply into one line each;
* every value of a run is escaped, and no text of the summary uses a word the wording rule forbids;
* page ⑥ shows the summary on top of a closed-loop run and folds the rest under a switch; the report has the table
  of the runs on its first page and the summary on top of every closed-loop run.
"""

from __future__ import annotations

import pytest

from bms_core.report import verdict_summary as vs
from bms_core.safety_vocab import find_forbidden

DIODE = {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}
ENVELOPE = {"status": "outside", "stage": "S7", "measured": {"soc": [0.0203, 0.0408], "temperature_c": [25.0, 25.0]},
            "declared": {"map": [{"soc_lo": 0.3, "soc_hi": 0.4}, {"soc_lo": 0.4, "soc_hi": 0.5}]}}


def _signals(n: int, *, ts: float = 0.1, trips=None, safe_from=None, off_from=None) -> dict:
    t = [round(k * ts, 6) for k in range(n)]
    out = {"t": t, "status": [-1.0 if safe_from is not None and x >= safe_from - 1e-9 else 0.0 for x in t]}
    off = [off_from is not None and x >= off_from - 1e-9 for x in t]
    out["charge_enable"] = [0.0 if o else 1.0 for o in off]
    out["discharge_enable"] = [0.0 if o else 1.0 for o in off]
    for ch in vs.CHANNELS:
        at = (trips or {}).get(ch)
        out[f"trip_{ch.lower()}"] = [1.0 if at is not None and x >= at - 1e-9 else 0.0 for x in t]
    return out


def _record(checks, verdict, *, scenario="SCN-POSTER-CUV-RECOVERY-OFFICIAL-01", pack=None, faults=None, stimulus=None,
            envelope=ENVELOPE) -> dict:
    scenario_d = {"id": scenario, "verifies": ["REQ-CUV-TRIP-01"], "pack": pack or {}}
    if faults is not None:
        scenario_d["faults"] = faults
    if stimulus is not None:
        scenario_d["stimulus"] = stimulus
    return {"run_id": "RUN-20261201-0001", "tier": "B", "scenario": scenario_d, "engine": {"stop_time_s": 600.0},
            "results": {"verdict": verdict, "checks": checks, "plant_envelope": envelope}}


def _check(cid, verdict, code="OK", req="REQ-CUV-TRIP-01", measured=None, expected=None) -> dict:
    return {"check_id": cid, "req_id": req, "verdict": verdict, "reason_code": code, "measured": measured or {},
            "expected": expected or {}}


DIODE_USE = {"conducting_s": 22.0, "stretches": 1, "longest_stretch_s": 22.0, "first_time_s": 240.0, "peak_current_a": 4.0,
             "mean_current_a": 4.0, "peak_power_w": 4.0, "heat_j": 88.0, "over_limit_s": 22.0, "limit_exceeded": True}
CUV_CHECKS = [
    _check("CHK-ONSET", "INCONCLUSIVE", "ONSET_AMBIGUOUS"),
    _check("CHK-PHYS-CUTOFF", "PASS", measured={"max_current_a": 0.0}, expected={"direction": "discharge", "from_s": 27.3, "to_s": None}),
    _check("CHK-TRACE-REFMODEL", "PASS", req="REQ-CUV-TRIP-01"),
    _check("CHK-BODY-DIODE", "FAIL", "BODY_DIODE_OVER_LIMIT", measured={"by_fet": {"charge": {"conducting_s": 0.0}, "discharge": DIODE_USE}},
           expected={**DIODE, "current_at_the_limit_a": 2.5}),
]
LEVELS = [{"level": 3.05, "reached": True, "diode": {"conducting_s": 22.0, "heat_j": 88.0}, "present": True},
          {"level": 3.0, "reached": True, "diode": {"conducting_s": 5.0, "heat_j": 20.0}},
          {"level": 2.95, "reached": True, "diode": {"conducting_s": 0.0, "heat_j": 0.0}},
          {"level": 2.9, "reached": True, "diode": {"conducting_s": 0.0, "heat_j": 0.0}}]
ADVICE = {"body_diode_use": {"declared": DIODE, "by_fet": {"discharge": DIODE_USE}},
          "advice": [{"req_id": "REQ-CUV-TRIP-01", "channel": "CUV", "unit": "V", "trips_in_run": 1,
                      "trip": {"level": 2.5, "time_s": 27.2}, "recovery": {"level": 3.05, "operator": ">=", "recovered": True, "at_s": 261.9},
                      "diode": {"direction": "charge", "declared": DIODE, "conducting_s": 22.0, "heat_j": 88.0, "peak_current_a": 4.0,
                                "peak_power_w": 4.0},
                      "levels": LEVELS, "return": {"cut_current_a": -25.0, "value": 2.952554, "still_moving": True}}]}


def _diode_run(pack=None, advice=ADVICE, checks=CUV_CHECKS) -> dict:
    return vs.summarize(_record(checks, "FAIL", pack={"body_diode": DIODE, **(pack or {})}), advice=advice,
                        signals=_signals(300, trips={"CUV": 27.2}))


def test_a_body_diode_above_its_limit_is_the_band_card_1_and_card_2():
    s = _diode_run()
    assert s["headline"] == "The body diode of the discharge FET carried 4.0 A for 22 s: 4.0 W, above your limit of 2.5 W."
    assert [c["text"] for c in s["chips"]] == ["바디 다이오드: 2.5 W 초과 22 s", "트립 시각: 판정 못 함",
                                               "CUV 트립 0.1 s 뒤 전류 차단", "기준 동작과 같음"]
    assert [c["tag"]["text"] for c in s["cards"]] == ["FAIL", "조언", "PASS", "해당 없음"]
    h = vs.summary_html(s)
    assert "검사 4개 중 1개 FAIL" in h and "검사 4개: PASS 2 · FAIL 1 · 판정 못 함 1" in h
    assert "<b>4.0 W</b><span>최대 · 한계 2.5 W</span>" in h and "<b>88 J</b><span>다이오드 발열</span>" in h
    assert "전력 = V<sub>SD</sub> × 전류 = 1 V × 4.0 A." in h
    assert "이 충전기로는" not in h and "이 전류로는 다이오드가 4.0 W를 받습니다. 한계 안 전류는 2.5 A까지입니다." in h
    # card 2: no level fits; the shortest time through the diode beyond the return, or a smaller current
    assert "이 실행에서는 한계 안에 드는 회복 전압이 없습니다." in h
    assert "셀 전압이 저절로 2.953 V까지 올라왔습니다(그 구간이 끝날 때도 움직이는 중)." in h
    assert "대안: 3.00 V + 한계 초과 5 s 허용, 또는 충전 전류 2.5 A 이하." in h
    assert '<span class="vs-mv">3.05 V 지금</span><span class="vs-md">22 s · 88 J</span>' in h
    # card 3: from the trip to no current; the time of the trip not judged
    assert "<b>0.1 s</b><span>트립 → 전류 0 A · 제어 주기 1번</span>" in h and "트립 시각은 판정 못 함" in h
    # the badge: outside the validated range
    assert "! outside" in h and "이 실행: SOC 2–4 % · 25 °C" in h and "셀 모델 S7 검증 구간: SOC 30–50 %" in h
    row = vs.report_row(s)
    assert row["diode"] == "22 s · 4.0 W · 88 J" and row["recovery"] == "CUV 3.05 V · 261.9 s에 회복" and row["reaction"] == "CUV 0.1 s"


def test_a_level_beyond_the_return_with_no_time_through_the_diode_fits_and_one_on_the_near_side_switches():
    fits = {**ADVICE["advice"][0], "levels": LEVELS + [{"level": 2.96, "reached": True, "diode": {"conducting_s": 0.0, "heat_j": 0.0}}]}
    h = vs.summary_html(_diode_run(advice={**ADVICE, "advice": [fits]}))
    assert "이 실행에서는 2.96 V가 맞습니다." in h and "대안:" not in h
    near = {**ADVICE["advice"][0], "levels": [r for r in LEVELS if r["level"] <= 2.95]}
    h = vs.summary_html(_diode_run(advice={**ADVICE, "advice": [near]}))
    assert "표의 회복 전압은 모두 되튄 전압 2.953 V 아래라, 저절로 켜졌다 꺼집니다." in h


REFUSED = {"refused_s": 42.5, "peak_refused_a": 10.0, "refused_charge_as": 283.39,
           "declared": {"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0}}
REGEN = _check("CHK-REFUSED-CHARGE", "FAIL", "REFUSED_CHARGE_OVER_VOLTAGE", req="REQ-COV-TRIP-01",
               measured={"time_to_limit_s": 0.004049861, "peak_refused_a": 10.0},
               expected={"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0})


def test_a_regenerating_load_is_the_lower_part_of_card_1():
    s = _diode_run(pack={"regeneration": REFUSED["declared"]}, advice={**ADVICE, "refused_charge_use": REFUSED},
                   checks=CUV_CHECKS + [REGEN])
    assert "회생: V_DS 40 V까지 4.05 ms" in [c["text"] for c in s["chips"]]
    h = vs.summary_html(s)
    assert "<b>4.05 ms</b><span>V<sub>DS</sub> 한계 40 V까지 · 10.0 A를 막을 때</span>" in h
    assert "<b>1000 µF</b><span>단자 쪽 용량</span>" in h and "단자 쪽 1000 µF가 4.05 ms 만에 40 V에 닿습니다" in h
    assert "회생 부하: 선언 안 함." in vs.summary_html(_diode_run())          # the run declares no load that regenerates
    parallel = vs.summary_html(_diode_run(pack={"fet_arrangement": "parallel"}))
    assert "병렬 경로(In parallel)" in parallel and "병렬 경로: 회생 검사는 하지 않습니다." in parallel


def test_a_body_diode_without_a_declared_limit_gives_the_time_and_where_to_declare_it():
    use = {"discharge": {"conducting_s": 3.0, "first_time_s": 2.0, "peak_current_a": 5.0}}
    s = vs.summarize(_record([], "PASS"), advice={"body_diode_use": {"declared": None, "by_fet": use}},
                     signals=_signals(60))
    h = vs.summary_html(s)
    assert s["cards"][0]["tag"]["text"] == "정보" and "<b>3 s</b><span>통전 시간</span>" in h
    assert "V<sub>SD</sub>와 한계 W를 입력하면 전력·발열을 계산하고 판정합니다." in h


NAN = [{"signal": s, "type": "nan_dropout", "t0_s": 10.1, "t1_s": 3600.1} for s in ("vmax", "vmin", "current")]
FAILSAFE = [_check("CHK-COND-REACHED", "INCONCLUSIVE", "FAILSAFE_BEFORE_CONDITION", req=f"REQ-{ch}-TRIP-01") for ch in ("CUV", "OCD")]
CUTS = [_check("CHK-PHYS-CUTOFF", "PASS", req=f"REQ-{ch}-TRIP-01", expected={"from_s": 10.2}) for ch in ("CUV", "OCD")]


def _fault_run(**kw) -> dict:
    plant = {"t": [round(k * 0.05, 6) for k in range(400)]}
    plant["i_pack_a"] = [-25.0 if t < 10.2 - 1e-9 else 0.0 for t in plant["t"]]
    # in its safe state the firmware sets the flags of every channel: no trip of a protection
    signals = _signals(200, safe_from=10.1, off_from=10.1, trips={ch: 10.1 for ch in vs.CHANNELS})
    return vs.summarize(_record(FAILSAFE + CUTS, "INCONCLUSIVE", scenario="SCN-LOAD-CONSTANT-01", **kw), signals=signals,
                        plant=plant)


def test_a_fault_switched_on_is_card_4_observed_and_the_flags_of_the_safe_state_are_no_trips():
    s = _fault_run(faults=NAN)
    assert s["headline"] == "The firmware went to its safe state at 10.1 s, before any protection condition was reached."
    assert [c["text"] for c in s["chips"]] == ["보호 조건: 도달 안 함", "전류 차단 검사 2개 PASS"]
    diode, recovery, reaction, fault = s["cards"]
    assert not reaction["applies"] and fault["applies"] and fault["tag"]["text"] == "관찰"
    assert (fault["t0"], fault["safe_s"], fault["off_s"], fault["zero_s"], fault["before_a"]) == (10.1, 10.1, 10.1, 10.2, -25.0)
    h = vs.summary_html(s)
    assert "<b>10.1 s</b><span>측정값 NaN: 전류, 최고 셀 전압, 최저 셀 전압</span>" in h
    assert "<b>10.1 s</b><span>안전 상태, 두 FET 끔 · 같은 제어 주기</span>" in h
    assert "<b>10.2 s</b><span>단자 전류 0 A (그전 -25 A)</span>" in h
    assert "관찰이며 판정은 아닙니다" in h and '<div class="vs-minis">' in h and "Reaction · 트립된 보호 없음" in h
    assert vs.report_row(s)["fault"] == "10.1 s 결함 → 같은 제어 주기에 안전 상태 · 0.1 s 뒤 0 A"


def test_a_lost_bus_is_named_and_a_firmware_that_does_not_cut_is_said():
    s = _fault_run(stimulus={"bus_lost": [{"from_s": 2.05, "until_s": None}]})
    fault = s["cards"][3]
    assert fault["kinds"] == ["통신 버스 끊김 (COM BUS LOST)"] and fault["t0"] == 2.05
    plant = {"t": [k * 0.1 for k in range(100)], "i_pack_a": [-5.0] * 100}
    still = vs.summarize(_record([], "PASS", stimulus={"bus_lost": [{"from_s": 2.05}]}), signals=_signals(100), plant=plant)
    h = vs.summary_html(still)
    assert "안전 상태로 가지 않음, FET을 끄지 않음" in h and "전류 계속: 최대 5 A" in h


def test_a_run_without_a_trip_or_a_fault_folds_what_does_not_apply():
    checks = [_check("CHK-COND-REACHED", "PASS", "NOT_REACHED_BY_DESIGN"), _check("CHK-PHYS-CUTOFF", "PASS"),
              _check("CHK-TRACE-REFMODEL", "PASS")]
    s = vs.summarize(_record(checks, "PASS", envelope={"status": "inside", "stage": "S7", "measured": {"soc": [0.35, 0.45]},
                                                       "declared": {"map": [{"soc_lo": 0.3, "soc_hi": 0.5}]}}),
                     signals=_signals(60))
    assert s["headline"] == "No protection tripped; all 3 checks PASS."
    h = vs.summary_html(s)
    assert "검사 3개 모두 PASS" in h and "✓ inside" in h and "구간 밖이라" not in h
    assert h.count('class="vs-mini"') == 4 and "Fault response · 이 실행에는 결함을 켜지 않았습니다" in h


def test_every_value_is_escaped_and_no_text_uses_a_forbidden_word():
    s = _diode_run(pack={"regeneration": REFUSED["declared"]}, advice={**ADVICE, "refused_charge_use": REFUSED},
                   checks=CUV_CHECKS + [REGEN])
    s["scenario"] = "SCN-<b>X</b>"
    h = vs.summary_html(s)
    assert "SCN-&lt;b&gt;X&lt;/b&gt;" in h and "SCN-<b>X</b>" not in h
    for summary in (s, _fault_run(faults=NAN), _fault_run(stimulus={"bus_lost": [{"from_s": 1.0}]})):
        for where in ("app", "report"):
            assert find_forbidden(vs.summary_html(summary, where=where)) == []
        assert find_forbidden(" ".join(vs.report_row(summary).values())) == []
    assert find_forbidden(vs.SUMMARY_CSS) == []


def test_a_run_of_tier_a_or_a_folder_without_a_record_has_no_summary(tmp_path):
    assert vs.summary_of_folder(tmp_path) is None
    (tmp_path / "run_record.json").write_text('{"tier": "A", "results": {"verdict": "PASS", "checks": []}}', encoding="utf-8")
    assert vs.summary_of_folder(tmp_path) is None


# --------------------------------------------------------------------------------------- page ⑥ and the report
@pytest.fixture
def finished(tmp_path):
    from test_app_diode_caption import _finished_run
    return _finished_run(tmp_path / "RUN-20261110-0001", diode_current=True, pack={"body_diode": DIODE})


def test_page_6_shows_the_summary_on_top_and_folds_the_rest_under_a_switch(finished):
    from test_app_live import APP, AppTest, _page, _texts
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"
    at.run()
    _page(at, "⑥ Results")
    at.text_input(key="results_path").set_value(str(finished)).run()
    assert not at.exception, at.exception
    summary = [str(h.value) for h in at.get("html") if 'class="vs"' in str(h.value)]
    assert len(summary) == 1 and "What this app judges" in summary[0] and "Body diode load · V<sub>DS</sub>" in summary[0]
    fold = next(t for t in at.toggle if t.label == "Checks, picture and record")
    assert fold.value is False and "The closed loop at one moment" not in _texts(at.subheader)
    fold.set_value(True).run()
    assert not at.exception, at.exception
    assert "The closed loop at one moment" in _texts(at.subheader)


def test_the_report_has_the_table_of_the_runs_and_the_summary_on_top_of_each(finished, tmp_path):
    from bms_core.report.render import build_report
    out = build_report(out=tmp_path / "report.html", runs=[finished])
    text = out.read_text(encoding="utf-8")
    assert "Closed-loop runs at a glance" in text and text.count('<div class="vs report">') == 1
    assert "① 바디 다이오드 (시간 · 전력 · 발열)" in text and ".vs .vs-band" in text
    assert find_forbidden(text.split("Closed-loop runs at a glance")[1].split("<h2>")[0]) == []
