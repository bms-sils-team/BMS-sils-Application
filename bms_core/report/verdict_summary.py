"""The verdict summary of a closed-loop run: one band and four cards that page 6 and the report show on top (2026-12-03).

The lead asked for it on 2026-12-03 from the samples of that day, for a demo in a room: the verdict of a run was hard
to tell from the many lines of page 6. Nothing here judges anything. Every number comes from what a run folder already
holds: the checks of its record, its recovery advice (bms_core.recovery: the body diode use, the refused charge, the
advice of a tripped voltage protection), its job (what the run declared and the faults switched on) and its logs.

* The band: the verdict, the counts, one sentence on why (English, as the rest of the app), at most four short lines
  on the checks (Korean) and a badge of the model range (the plant envelope of the record).
* Card 1, "Body diode load · V_DS": what passed a body diode, with the power and the heat from the forward voltage the
  run declared (CHK-BODY-DIODE), and below it what a regenerating load would have built across the open charge FET
  (CHK-REFUSED-CHARGE). Both are the numbers of the data sheet of a FET: V_SD and a power, and V_DS.
* Card 2, "Recovery level": advice, no verdict. Where the cells came back by themselves after the trip (a level on
  that side switches the pack on and off), and how long the diode carries the current for the levels beyond it.
* Card 3, "Reaction": from the trip to no current (CHK-PHYS-CUTOFF) and the time of the trip (CHK-TRIP-LATENCY).
* Card 4, "Fault response": observed, not judged: a fault the run had (NaN, a lost bus), when the firmware went to its
  safe state and when the current stopped. A fault switched on while a run goes on is in no requirement the scenario
  verifies; a scenario of its own judges an invalid input (CHK-FS-ON-INVALID), and the card then names that verdict.

The smaller sentences are in Korean, as the lead asked for the demo; titles, the verdict and the first sentence of the
band are in English. ``summary_of_folder`` reads a run folder, ``summarize`` works on what was read (the tests),
``summary_html`` writes the HTML with its style (SUMMARY_CSS), and ``report_row`` gives one row of the report's table.
"""

from __future__ import annotations

import csv
import html
import json
import math
from pathlib import Path
from typing import Optional

RED, GREEN, YELLOW, BLUE, GREY = "#da1e28", "#24a148", "#f1c21b", "#0f62fe", "#8d8d8d"
VERDICT_COLOUR = {"PASS": GREEN, "FAIL": RED, "INCONCLUSIVE": YELLOW}
MARK = {"FAIL": "✕", "INCONCLUSIVE": "?", "PASS": "✓"}
CHANNELS = ("COV", "CUV", "OCC", "OCD", "OT", "UT")
RESIDUAL_A = 0.05                  # below this the current at the terminals counts as stopped (card 4)
MAX_CHIPS = 4
FET_KO = {"charge": "충전", "discharge": "방전"}
FAULT_KO = {"dropout_nan": "측정값 NaN", "nan_dropout": "측정값 NaN"}
SIGNAL_KO = {"vmax": "최고 셀 전압", "vmin": "최저 셀 전압", "current": "전류", "i": "전류", "temperature": "온도", "temp": "온도",
             "t": "온도", "max_group_voltage_v": "최고 셀 전압", "min_group_voltage_v": "최저 셀 전압",
             "pack_current_a": "전류", "temperature_c": "온도"}
_e = html.escape


# ------------------------------------------------------------------------------------------------------ reading
def _num(x) -> Optional[float]:
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _g(x, digits: int = 3) -> str:
    """A number as a short text (no trailing zeros)."""
    v = _num(x)
    return "?" if v is None else f"{v:.{digits}g}" if abs(v) >= 1e-3 or v == 0 else f"{v:.2e}"


def _f1(x) -> str:
    v = _num(x)
    return "?" if v is None else f"{v:.1f}"


def _columns(path: Path, names) -> Optional[dict]:
    """The columns ``names`` of a csv file as lists of floats (a column the file lacks is left out); None when the
    file cannot be read."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            keep = [n for n in names if n in (reader.fieldnames or [])]
            out = {n: [] for n in keep}
            for row in reader:
                for n in keep:
                    v = _num(row.get(n))
                    out[n].append(float("nan") if v is None else v)
    except (OSError, ValueError, csv.Error):
        return None
    return out


SIGNAL_COLUMNS = ("t", "status", "charge_enable", "discharge_enable", *[f"trip_{c.lower()}" for c in CHANNELS])
PLANT_COLUMNS = ("t", "i_pack_a")


RECOVERY_FILE, RECOVERY_SCHEMA = "recovery_advice.json", "bms-sils/recovery-advice/1"   # as bms_core/report/render.py


def _advice_file(run_dir: Path) -> Optional[dict]:
    """The recovery advice a run folder holds (recovery_advice.json), read as it is; None without one."""
    try:
        doc = json.loads((run_dir / RECOVERY_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("schema") == RECOVERY_SCHEMA else None


def summary_of_folder(run_dir, record: Optional[dict] = None, advice: Optional[dict] = None) -> Optional[dict]:
    """The summary of a closed-loop run folder; None for a run of tier A, or a folder without a record. ``advice``:
    the recovery advice of the run when the caller has it (page ⑥ works it out for a folder written before the file
    existed, bms_core.recovery.advice_of_folder); else the file of the folder, as the report reads it."""
    run_dir = Path(run_dir)
    try:
        if record is None:
            record = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or record.get("tier") != "B":
        return None
    if advice is None:
        advice = _advice_file(run_dir)
    try:
        job = json.loads((run_dir / "job.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        job = None
    return summarize(record, advice=advice, job=job if isinstance(job, dict) else None,
                     signals=_columns(run_dir / "signals.csv", SIGNAL_COLUMNS),
                     plant=_columns(run_dir / "plant.csv", PLANT_COLUMNS), run_dir=run_dir)


# ------------------------------------------------------------------------------------------------------ helpers
def _checks(record: dict) -> list:
    return [c for c in ((record.get("results") or {}).get("checks") or []) if isinstance(c, dict)]


def _channel(req_id) -> Optional[str]:
    parts = str(req_id or "").split("-")
    return parts[1] if len(parts) > 2 and parts[1] in CHANNELS else None


def _pack(record: dict, job: Optional[dict]) -> dict:
    pack = (record.get("scenario") or {}).get("pack")
    if not isinstance(pack, dict) or not pack:
        pack = (job or {}).get("pack")
    return pack if isinstance(pack, dict) else {}


def _first_at(t, values, test, after: float = -math.inf) -> Optional[float]:
    for tk, v in zip(t or [], values or []):
        if tk >= after - 1e-9 and v == v and test(v):
            return float(tk)
    return None


def _trips(signals: Optional[dict]) -> list:
    """[(time, channel)] of the first trip of every channel the logs show before the firmware went to its safe state,
    earliest first. A firmware in its safe state may set the flags of every channel (the fail-safe outputs of
    REQ-FS-INPUT-01): those are not trips of a protection."""
    out = []
    if not signals or "t" not in signals:
        return out
    safe = _first_at(signals["t"], signals.get("status"), lambda v: v == -1) if signals.get("status") else None
    for ch in CHANNELS:
        col = signals.get(f"trip_{ch.lower()}")
        at = _first_at(signals["t"], col, lambda v: v >= 0.5) if col else None
        if at is not None and (safe is None or at < safe - 1e-9):
            out.append((at, ch))
    return sorted(out)


def _tick(signals: Optional[dict]) -> Optional[float]:
    t = (signals or {}).get("t") or []
    return float(t[1] - t[0]) if len(t) > 1 else None


# ------------------------------------------------------------------------------------------------------ the band
def _headline(record: dict, checks: list, signals: Optional[dict]) -> str:
    verdict = (record.get("results") or {}).get("verdict")
    order = ("CHK-TRIP-LATENCY", "CHK-PHYS-CUTOFF", "CHK-PACK-RESPONSE", "CHK-BODY-DIODE", "CHK-REFUSED-CHARGE",
             "CHK-FS-ON-INVALID", "CHK-RECOVERY-LATENCY", "CHK-REACTION-BUDGET", "CHK-OUTCOME-BOUND")

    def first(v):
        found = [c for c in checks if c.get("verdict") == v]
        found.sort(key=lambda c: order.index(c["check_id"]) if c.get("check_id") in order else len(order))
        return found[0] if found else None

    if verdict == "FAIL" and first("FAIL"):
        return _fail_sentence(first("FAIL"))
    if verdict == "INCONCLUSIVE" and first("INCONCLUSIVE"):
        return _inconclusive_sentence(first("INCONCLUSIVE"), signals)
    trips = _trips(signals)
    if verdict == "PASS":
        if not trips:
            return f"No protection tripped; all {len(checks)} checks PASS."
        return f"{', '.join(ch for _, ch in trips)} tripped; all {len(checks)} checks PASS."
    return f"Verdict {verdict}."


def _fail_sentence(c: dict) -> str:
    cid, m, x = c.get("check_id"), c.get("measured") or {}, c.get("expected") or {}
    ch = _channel(c.get("req_id")) or "the protection"
    if cid == "CHK-BODY-DIODE":
        fet, use = _worst_fet((m or {}).get("by_fet"))
        if use:
            return (f"The body diode of the {fet} FET carried {_f1(use.get('peak_current_a'))} A for "
                    f"{_g(use.get('conducting_s'))} s: {_f1(use.get('peak_power_w'))} W, above your limit of "
                    f"{_g(x.get('max_power_w'))} W.")
    if cid == "CHK-REFUSED-CHARGE" and _num(m.get("time_to_limit_s")) is not None:
        return (f"The open charge FET refused {_f1(m.get('peak_refused_a'))} A of a regenerating load: "
                f"{_g(x.get('max_fet_voltage_v'))} V across it within {_g(1000 * m['time_to_limit_s'])} ms.")
    if cid == "CHK-TRIP-LATENCY":
        window = x.get("trip_time_s") or [None, None]
        if c.get("reason_code") == "MISSED_TRIP":
            return f"{ch} never tripped: it was expected between {_g(window[0])} and {_g(window[1])} s."
        late = c.get("reason_code") == "LATE_TRIP"
        return (f"{ch} tripped {'late' if late else 'early'}: at {_g(m.get('trip_time_s'))} s, expected "
                f"{'by' if late else 'from'} {_g(window[1] if late else window[0])} s.")
    if cid == "CHK-PHYS-CUTOFF":
        return (f"The current was not cut after the {ch} trip: up to {_g(m.get('max_current_a'))} A from "
                f"{_g(x.get('from_s'))} s.")
    reason = str(c.get("reason") or c.get("reason_code") or "")
    return f"{cid} FAIL: {reason[:160]}"


def _inconclusive_sentence(c: dict, signals: Optional[dict]) -> str:
    code = c.get("reason_code")
    ch = _channel(c.get("req_id")) or "a protection"
    if code == "FAILSAFE_BEFORE_CONDITION":
        at = _first_at((signals or {}).get("t"), (signals or {}).get("status"), lambda v: v == -1)
        when = f" at {_g(at)} s" if at is not None else ""
        return f"The firmware went to its safe state{when}, before any protection condition was reached."
    if code == "ONSET_AMBIGUOUS":
        return f"The start of the {ch} condition is not certain: the signal stayed inside the tolerance band of its trip level."
    if code == "CONDITION_NEVER_MET":
        return f"The condition for the {ch} recovery never held within the run."
    if code in ("PLANT_OUT_OF_VALIDITY", "PLANT_UNVALIDATED"):
        return "The run left the range the cell model was checked in, so its outcome bounds are not judged."
    if code == "RESPONSE_PENDING":
        return "The run ended before the pack had to answer."
    reason = str(c.get("reason") or code or "")
    return f"{c.get('check_id')} not judged: {reason[:160]}"


def _chip_text(c: dict, trips: dict) -> Optional[str]:
    """A short Korean line for a check, or None for a check that needs no line of its own."""
    cid, v, code = c.get("check_id"), c.get("verdict"), c.get("reason_code")
    m, x = c.get("measured") or {}, c.get("expected") or {}
    ch = _channel(c.get("req_id"))
    if cid == "CHK-BODY-DIODE":
        if v == "FAIL":
            _, use = _worst_fet(m.get("by_fet"))
            return f"바디 다이오드: {_g(x.get('max_power_w'))} W 초과 {_g((use or {}).get('over_limit_s'))} s"
        conducted = any(_num((u or {}).get("conducting_s")) for u in (m.get("by_fet") or {}).values())
        return "바디 다이오드: 한계 안" if conducted else "바디 다이오드: 전류 없음"
    if cid == "CHK-REFUSED-CHARGE":
        if v == "FAIL":
            t_lim = _num(m.get("time_to_limit_s"))
            return f"회생: V_DS {_g(x.get('max_fet_voltage_v'))} V까지 {_g(1000 * t_lim) if t_lim is not None else '?'} ms"
        return "회생: 한계 안"
    if cid == "CHK-PHYS-CUTOFF":
        if v == "FAIL":
            return f"{ch or '보호'} 트립 뒤 전류 안 끊김"
        if ch in trips and _num(x.get("from_s")) is not None:
            return f"{ch} 트립 {_f1(_num(x['from_s']) - trips[ch])} s 뒤 전류 차단"
        return None                                  # the checks of channels that did not trip: one line in _chips
    if cid == "CHK-TRIP-LATENCY":
        if v == "PASS":
            return f"{ch} 트립 시각: 범위 안"
        return {"LATE_TRIP": f"{ch} 트립: 늦음", "EARLY_TRIP": f"{ch} 트립: 이름", "MISSED_TRIP": f"{ch} 트립: 안 함"}.get(
            code, f"{ch} 트립 시각: 판정 못 함")
    if cid == "CHK-ONSET":
        return "트립 시각: 판정 못 함"
    if cid == "CHK-COND-REACHED":
        return "보호 조건: 도달 안 함" if v == "INCONCLUSIVE" else None
    if cid == "CHK-TRACE-REFMODEL":
        return "기준 동작과 같음" if v == "PASS" else "기준 동작과 다름" if v == "FAIL" else "기준 동작: 판정 못 함"
    if cid in ("CHK-RECOVERY-LATENCY", "CHK-RECOVERY-COND"):
        return {"PASS": f"{ch} 회복: 범위 안", "FAIL": f"{ch} 회복: 어긋남"}.get(v, f"{ch} 회복 조건: 도달 안 함")
    if cid == "CHK-PACK-RESPONSE":
        return {"PASS": "팩 응답: 제때", "FAIL": "팩 응답: 늦음"}.get(v, "팩 응답: 판정 못 함")
    if cid in ("CHK-OUTCOME-BOUND", "CHK-PLANT-VALIDITY"):
        return {"PASS": "결과 한계: 안", "FAIL": "결과 한계: 넘음"}.get(v, "모델 구간 밖: 판정 못 함")
    if cid == "CHK-REACTION-BUDGET":
        return {"PASS": "반응 예산: 안", "FAIL": "반응 예산: 넘음"}.get(v, "반응 예산: 판정 못 함")
    if cid == "CHK-FS-ON-INVALID":
        return {"PASS": "무효 입력: 안전 상태", "FAIL": "무효 입력: 안전 상태 아님"}.get(v, "무효 입력: 판정 못 함")
    if cid in ("CHK-FAULTMASK",) or str(cid).startswith("CHK-FET-"):
        return None if v == "PASS" else ("FET 허용·결함 표시: 어긋남" if v == "FAIL" else "FET 허용: 판정 못 함")
    return f"{cid}"


def _chips(checks: list, signals: Optional[dict]) -> list:
    trips = {ch: at for at, ch in _trips(signals)}
    seen, chips = set(), []
    quiet = [c for c in checks if c.get("check_id") == "CHK-PHYS-CUTOFF" and c.get("verdict") == "PASS"
             and _channel(c.get("req_id")) not in trips]
    for verdict in ("FAIL", "INCONCLUSIVE", "PASS"):
        for c in checks:
            if c.get("verdict") != verdict:
                continue
            text = _chip_text(c, trips)
            if not text or (text, verdict) in seen:
                continue
            seen.add((text, verdict))
            chips.append({"mark": MARK[verdict], "text": text, "colour": VERDICT_COLOUR[verdict]})
        if verdict == "PASS" and quiet:
            chips.append({"mark": MARK["PASS"], "text": f"전류 차단 검사 {len(quiet)}개 PASS", "colour": GREEN})
    if len(chips) > MAX_CHIPS:
        rest = len(chips) - (MAX_CHIPS - 1)
        chips = chips[:MAX_CHIPS - 1] + [{"mark": "+", "text": f"외 {rest}개", "colour": GREY}]
    return chips


def _envelope(record: dict) -> Optional[dict]:
    env = (record.get("results") or {}).get("plant_envelope")
    if not isinstance(env, dict) or not env.get("status"):
        return None
    measured, declared = env.get("measured") or {}, env.get("declared") or {}
    bins = [b for b in (declared.get("map") or []) if isinstance(b, dict)]
    if bins:
        validated = [min(float(b["soc_lo"]) for b in bins), max(float(b["soc_hi"]) for b in bins)]
    elif isinstance(declared.get("soc"), (list, tuple)) and len(declared["soc"]) == 2:
        validated = [float(declared["soc"][0]), float(declared["soc"][1])]
    else:
        validated = None
    soc = measured.get("soc") if isinstance(measured.get("soc"), (list, tuple)) and len(measured.get("soc")) == 2 else None
    temp = measured.get("temperature_c") if isinstance(measured.get("temperature_c"), (list, tuple)) else None
    return {"status": str(env["status"]), "stage": str(env.get("stage") or ""), "soc": soc, "validated_soc": validated,
            "temperature_c": temp[0] if temp else None}


# ------------------------------------------------------------------------------------------------------ the cards
def _worst_fet(by_fet) -> tuple:
    """(fet, use) of the FET whose body diode carried most: the longest time above the limit, else the longest time."""
    best = (None, None)
    for fet, use in (by_fet or {}).items():
        if not isinstance(use, dict) or not _num(use.get("conducting_s")):
            continue
        key = (_num(use.get("over_limit_s")) or 0.0, _num(use.get("conducting_s")) or 0.0)
        if best[1] is None or key > ((_num(best[1].get("over_limit_s")) or 0.0), (_num(best[1].get("conducting_s")) or 0.0)):
            best = (fet, use)
    return best


def _check(checks: list, cid: str, req: Optional[str] = None) -> Optional[dict]:
    return next((c for c in checks if c.get("check_id") == cid and (req is None or c.get("req_id") == req)), None)


def _tag(verdicts: list, info: bool) -> dict:
    vs = [v for v in verdicts if v]
    if "FAIL" in vs:
        return {"text": "FAIL", "colour": RED}
    if "PASS" in vs and "INCONCLUSIVE" not in vs:
        return {"text": "PASS", "colour": GREEN}
    if vs:
        return {"text": "판정 못 함", "colour": "#8e6a00"}
    return {"text": "정보", "colour": BLUE} if info else {"text": "해당 없음", "colour": GREY}


def _diode_card(checks: list, advice: Optional[dict], pack: dict) -> dict:
    parallel = pack.get("fet_arrangement") == "parallel"
    use_doc = (advice or {}).get("body_diode_use") if isinstance((advice or {}).get("body_diode_use"), dict) else {}
    chk = _check(checks, "CHK-BODY-DIODE")
    declared = use_doc.get("declared") or pack.get("body_diode") or ((chk or {}).get("expected") if chk else None)
    declared = declared if isinstance(declared, dict) and _num(declared.get("forward_voltage_v")) else None
    fet, use = _worst_fet(use_doc.get("by_fet") or ((chk or {}).get("measured") or {}).get("by_fet"))
    card = {"title": "Body diode load · V_DS", "parallel": parallel, "declared": declared, "fet": fet, "use": use,
            "verdict": (chk or {}).get("verdict")}
    # what a regenerating load would have built across the open charge FET
    rchk = _check(checks, "CHK-REFUSED-CHARGE")
    refused = (advice or {}).get("refused_charge_use") if isinstance((advice or {}).get("refused_charge_use"), dict) else None
    regen = pack.get("regeneration") if isinstance(pack.get("regeneration"), dict) else None
    card["regen"] = {"declared": regen or (refused or {}).get("declared"), "use": refused, "check": rchk}
    card["tag"] = _tag([(chk or {}).get("verdict"), (rchk or {}).get("verdict")], info=bool(use or refused))
    card["applies"] = bool(use or refused or chk or rchk)
    return card


def _recovery_card(advice: Optional[dict]) -> dict:
    entries = [e for e in ((advice or {}).get("advice") or []) if isinstance(e, dict)]
    if not entries:
        return {"title": "Recovery level", "applies": False, "tag": _tag([], False)}
    e = entries[0]
    up = (e.get("recovery") or {}).get("operator", ">=") == ">="
    ret = e.get("return") if isinstance(e.get("return"), dict) else None
    diode = e.get("diode") if isinstance(e.get("diode"), dict) else {}
    declared = diode.get("declared") if isinstance(diode.get("declared"), dict) else None
    peak_w = _num(diode.get("peak_power_w"))
    levels = sorted([r for r in (e.get("levels") or []) if isinstance(r, dict) and _num(r.get("level")) is not None],
                    key=lambda r: float(r["level"]))
    rows = []
    for r in levels:
        lv = float(r["level"])
        d = (r.get("diode") or {})
        cond = _num(d.get("conducting_s")) or 0.0
        chatter = ret is not None and _num(ret.get("value")) is not None and (
            lv <= float(ret["value"]) if up else lv >= float(ret["value"]))
        over = bool(declared and peak_w is not None and cond > 0 and peak_w > float(declared["max_power_w"])
                    and cond > (_num(declared.get("for_s")) or 0.0))
        fits = bool(r.get("reached")) and not chatter and not over
        rows.append({"level": lv, "reached": bool(r.get("reached")), "conducting_s": cond, "heat_j": _num(d.get("heat_j")),
                     "present": bool(r.get("present")), "chatter": chatter, "over": over, "fits": fits})
    fit = [r for r in rows if r["fits"]]
    alternative = None
    if not fit and declared:
        beyond = sorted((r for r in rows if r["reached"] and not r["chatter"] and r["conducting_s"] > 0),
                        key=lambda r: r["conducting_s"])
        if beyond:
            alternative = beyond[0]
    return {"title": "Recovery level", "applies": True, "tag": {"text": "조언", "colour": BLUE}, "entry": e, "up": up,
            "return": ret, "declared": declared, "peak_w": peak_w, "peak_a": _num(diode.get("peak_current_a")),
            "direction": diode.get("direction"), "rows": rows, "fit": fit, "alternative": alternative,
            "unit": str(e.get("unit") or "V"), "channel": str(e.get("channel") or "")}


def _reaction_card(checks: list, signals: Optional[dict]) -> dict:
    trips = _trips(signals)
    if not trips:
        return {"title": "Reaction", "applies": False, "tag": _tag([], False)}
    at, ch = trips[0]
    req = next((c.get("req_id") for c in checks if _channel(c.get("req_id")) == ch and c.get("check_id") == "CHK-PHYS-CUTOFF"),
               None)
    cut = _check(checks, "CHK-PHYS-CUTOFF", req) if req else None
    latency = _check(checks, "CHK-TRIP-LATENCY", req) if req else None
    onset = _check(checks, "CHK-ONSET", req) if req else None
    verdicts = [(cut or {}).get("verdict"), (latency or {}).get("verdict")]
    tag = _tag([v for v in verdicts if v], info=True)
    return {"title": "Reaction", "applies": True, "tag": tag, "channel": ch, "trip_s": at, "cut": cut, "latency": latency,
            "onset": onset, "tick_s": _tick(signals)}


def _fault_card(checks: list, record: dict, job: Optional[dict], signals: Optional[dict], plant: Optional[dict]) -> dict:
    scenario = record.get("scenario") or {}
    faults = scenario.get("faults") if isinstance(scenario.get("faults"), list) else (job or {}).get("faults") or []
    stim = scenario.get("stimulus") if isinstance(scenario.get("stimulus"), dict) else (job or {}).get("stimulus") or {}
    events = []
    for f in faults:
        if not isinstance(f, dict):
            continue
        t0 = _num(f.get("t0_s"))
        if t0 is None and _num(f.get("k0")) is not None and _tick(signals):
            t0 = float(f["k0"]) * _tick(signals)
        if t0 is None:
            continue
        kind = str(f.get("type") or f.get("kind") or "")
        events.append((t0, FAULT_KO.get(kind, kind or "결함"), SIGNAL_KO.get(str(f.get("signal") or ""), str(f.get("signal") or ""))))
    for w in (stim.get("bus_lost") or []) if isinstance(stim.get("bus_lost"), list) else []:
        t0 = _num((w or {}).get("from_s"))
        if t0 is not None:
            events.append((t0, "통신 버스 끊김 (COM BUS LOST)", ""))
    fs = _check(checks, "CHK-FS-ON-INVALID")
    if not events:
        return {"title": "Fault response", "applies": False, "tag": _tag([], False)}
    t0 = min(ev[0] for ev in events)
    kinds = []
    for _, kind, _sig in sorted(events):
        if kind not in kinds:
            kinds.append(kind)
    sigs = sorted({ev[2] for ev in events if ev[2] and ev[0] == t0})
    t = (signals or {}).get("t")
    safe = _first_at(t, (signals or {}).get("status"), lambda v: v == -1, after=t0)
    off = None
    if t and (signals or {}).get("charge_enable") and (signals or {}).get("discharge_enable"):
        for tk, c, d in zip(t, signals["charge_enable"], signals["discharge_enable"]):
            if tk >= t0 - 1e-9 and c == 0 and d == 0:
                off = float(tk)
                break
    pt, pi = (plant or {}).get("t"), (plant or {}).get("i_pack_a")
    zero = _first_at(pt, [abs(v) for v in (pi or [])], lambda v: v < RESIDUAL_A, after=t0) if pt and pi else None
    before = None
    if pt and pi:
        prior = [i for tk, i in zip(pt, pi) if tk < t0 - 1e-9 and i == i]
        before = prior[-1] if prior else None
    after_max = None
    if pt and pi and zero is None:
        later = [abs(i) for tk, i in zip(pt, pi) if tk >= t0 - 1e-9 and i == i]
        after_max = max(later) if later else None
    tag = ({"text": fs["verdict"], "colour": VERDICT_COLOUR.get(fs["verdict"], GREY)} if fs and fs.get("verdict") in VERDICT_COLOUR
           else {"text": "관찰", "colour": BLUE})
    return {"title": "Fault response", "applies": True, "tag": tag, "t0": t0, "kinds": kinds, "signals": sigs,
            "safe_s": safe, "off_s": off, "zero_s": zero, "before_a": before, "after_max_a": after_max, "fs": fs}


def summarize(record: dict, *, advice: Optional[dict] = None, job: Optional[dict] = None, signals: Optional[dict] = None,
              plant: Optional[dict] = None, run_dir=None) -> dict:
    """The summary of one closed-loop run from what was read of its folder (summary_of_folder)."""
    checks = _checks(record)
    results = record.get("results") or {}
    counts = {v: sum(1 for c in checks if c.get("verdict") == v) for v in ("PASS", "FAIL", "INCONCLUSIVE")}
    pack = _pack(record, job)
    t = (signals or {}).get("t") or []
    end = _num((record.get("engine") or {}).get("stop_time_s")) or (float(t[-1]) if t else None)
    return {"run_id": str(record.get("run_id") or (Path(run_dir).name if run_dir else "")),
            "scenario": str((record.get("scenario") or {}).get("id") or ""), "verdict": str(results.get("verdict") or ""),
            "counts": counts, "total": len(checks), "end_s": end, "headline": _headline(record, checks, signals),
            "chips": _chips(checks, signals), "envelope": _envelope(record),
            "cards": [_diode_card(checks, advice, pack), _recovery_card(advice), _reaction_card(checks, signals),
                      _fault_card(checks, record, job, signals, plant)]}


# ------------------------------------------------------------------------------------------------------ HTML
SUMMARY_CSS = """
.vs { font-size: 1.2rem; line-height: 1.38; color: #161616; font-family: inherit; }
.vs.report { font-size: 0.95rem; }
.vs * { box-sizing: border-box; }
.vs .vs-band { display: grid; grid-template-columns: 12em 1fr 17em; background: #f4f4f4; }
.vs .vs-vbox { color: #fff; padding: 1em 0.9em; display: flex; flex-direction: column; justify-content: center; }
.vs .vs-vword { font-size: 1.8em; font-weight: 700; line-height: 1.05; hyphens: manual; }
.vs .vs-vsub { font-size: 1em; margin-top: 0.4em; }
.vs .vs-vbody { padding: 0.7em 0.9em 0.6em; min-width: 0; }
.vs .vs-scn { font-size: 1.3em; font-weight: 600; overflow-wrap: anywhere; }
.vs .vs-rid { font-size: 0.95em; color: #525252; margin-top: 0.1em; }
.vs .vs-head { font-size: 1.15em; margin: 0.4em 0 0.5em; }
.vs .vs-chips { display: flex; flex-wrap: wrap; gap: 0.4em; }
.vs .vs-chip { background: #fff; border-left: 0.2em solid; padding: 0.25em 0.5em; font-size: 1em; }
.vs .vs-chip i { font-style: normal; font-weight: 700; margin-right: 0.35em; }
.vs .vs-foot { font-size: 0.92em; color: #525252; margin-top: 0.4em; }
.vs .vs-badge { background: #fff; margin: 0.5em 0.5em 0.5em 0; border-left: 0.25em solid; padding: 0.5em 0.65em;
  display: flex; flex-direction: column; gap: 0.1em; font-size: 0.92em; color: #393939; }
.vs .vs-badge b { font-size: 1.45em; color: #161616; }
.vs .vs-badge .vs-note { color: #6f6f6f; }
.vs .vs-h3 { border-top: 1px solid #e0e0e0; margin: 0.8em 0 0.5em; padding-top: 0.5em; font-size: 1.2em; font-weight: 600; }
.vs .vs-h3 span { font-size: 0.82em; font-weight: 400; color: #525252; margin-left: 0.5em; }
.vs .vs-cards { display: grid; grid-template-columns: 1fr 1fr; gap: 0.65em; }
.vs .vs-card { background: #f4f4f4; border-top: 0.2em solid; padding: 0.65em 0.8em 0.75em; min-width: 0; }
.vs .vs-card.vs-muted { color: #525252; }
.vs .vs-card p { margin: 0.35em 0; }
.vs .vs-small { font-size: 0.92em; color: #525252; }
.vs .vs-take { font-weight: 700; background: #fff; padding: 0.35em 0.5em; border-left: 0.16em solid #0f62fe; }
.vs .vs-title { font-size: 1.2em; font-weight: 600; display: flex; align-items: center; gap: 0.45em; margin-bottom: 0.3em; }
.vs .vs-cn { display: inline-flex; width: 1.4em; height: 1.4em; align-items: center; justify-content: center; background: #161616;
  color: #fff; font-size: 0.8em; font-weight: 700; flex: none; }
.vs .vs-tag { margin-left: auto; color: #fff; font-size: 0.72em; font-weight: 700; padding: 0.15em 0.45em; }
.vs .vs-big { display: flex; align-items: baseline; gap: 0.5em; margin: 0.2em 0; flex-wrap: wrap; }
.vs .vs-big b { font-size: 1.9em; font-family: "IBM Plex Mono", Consolas, monospace; font-weight: 600; }
.vs .vs-big span { font-size: 0.95em; color: #525252; }
.vs .vs-meter { position: relative; height: 0.5em; background: #e0e0e0; margin: 0.2em 0 0.45em; }
.vs .vs-meter .vs-fill { position: absolute; left: 0; top: 0; bottom: 0; }
.vs .vs-meter .vs-lim { position: absolute; top: -0.25em; bottom: -0.25em; width: 0.12em; background: #161616; }
.vs .vs-figs { display: grid; grid-template-columns: repeat(3, 1fr); gap: 0.3em; margin: 0.25em 0; }
.vs .vs-figs div { background: #fff; padding: 0.3em 0.45em; min-width: 0; }
.vs .vs-figs b { display: block; font-size: 1.2em; font-family: Consolas, monospace; }
.vs .vs-figs span { font-size: 0.9em; color: #525252; }
.vs .vs-sep { display: flex; align-items: center; gap: 0.4em; border-top: 0.08em solid #c6c6c6; margin-top: 0.6em; padding-top: 0.5em;
  font-size: 1.02em; font-weight: 600; }
.vs .vs-scale { position: relative; height: 5.4em; margin: 1.5em 0.2em 0.4em; }
.vs .vs-zone { position: absolute; top: 0; height: 2.3em; font-size: 0.85em; color: #393939; display: flex; align-items: center;
  justify-content: center; text-align: center; line-height: 1.1; overflow: hidden; }
.vs .vs-zone.self { background: repeating-linear-gradient(135deg, #e0e0e0 0 0.3em, #f4f4f4 0.3em 0.6em); }
.vs .vs-zone.hot { background: linear-gradient(90deg, #ffd7d9, #da1e28); color: #161616; }
.vs .vs-zone.calm { background: #d0e2ff; }
.vs .vs-ret { position: absolute; top: -0.25em; height: 2.8em; width: 0.12em; background: #161616; }
.vs .vs-ret span { position: absolute; top: -1.25em; left: -1.8em; font-size: 0.85em; font-weight: 700; white-space: nowrap; }
.vs .vs-mk { position: absolute; top: 2.45em; width: 0.09em; height: 0.55em; background: #161616; }
.vs .vs-mk span { position: absolute; left: -1.4em; font-size: 0.82em; white-space: nowrap; }
.vs .vs-mk .vs-mv { top: 0.6em; font-weight: 600; }
.vs .vs-mk .vs-md { top: 1.75em; color: #525252; }
.vs .vs-mk.now { background: #0f62fe; width: 0.15em; }
.vs .vs-mk.now .vs-mv { color: #0f62fe; }
.vs .vs-v2 { font-size: 1.05em; font-weight: 700; }
.vs .vs-tl { display: flex; align-items: stretch; gap: 0.3em; margin: 0.2em 0 0.35em; }
.vs .vs-tl .vs-ev { background: #fff; padding: 0.3em 0.45em; flex: 1; min-width: 0; }
.vs .vs-tl .vs-ev b { display: block; font-size: 1.2em; font-family: Consolas, monospace; }
.vs .vs-tl .vs-ev span { font-size: 0.9em; color: #525252; }
.vs .vs-tl .vs-ar { align-self: center; font-size: 1.15em; color: #525252; }
.vs .vs-row { margin: 0.25em 0; padding-left: 1.25em; text-indent: -1.25em; }
.vs .vs-row i { font-style: normal; font-weight: 700; display: inline-block; width: 1.25em; text-indent: 0; }
.vs .vs-minis { display: flex; flex-direction: column; gap: 0.4em; }
.vs .vs-mini { background: #f4f4f4; color: #6f6f6f; padding: 0.5em 0.6em; border-top: 0.12em solid #c6c6c6; display: flex;
  align-items: center; gap: 0.45em; }
.vs .vs-mini .vs-cn { background: #8d8d8d; }
@media (max-width: 900px) { .vs .vs-band { grid-template-columns: 1fr; } .vs .vs-cards { grid-template-columns: 1fr; } }
"""


def _chip_html(c: dict) -> str:
    return (f'<span class="vs-chip" style="border-left-color:{c["colour"]}"><i style="color:{c["colour"]}">{_e(c["mark"])}</i>'
            f'{_e(c["text"])}</span>')


def _badge_html(env: Optional[dict]) -> str:
    if not env:
        return '<div></div>'
    inside = env["status"] == "inside"
    colour = GREEN if inside else YELLOW
    lines = []
    if env.get("soc"):
        temp = f" · {_g(env['temperature_c'])} °C" if env.get("temperature_c") is not None else ""
        lines.append(f"이 실행: SOC {100 * env['soc'][0]:.0f}–{100 * env['soc'][1]:.0f} %{temp}")
    if env.get("validated_soc"):
        lines.append(f"셀 모델 {_e(env['stage'])} 검증 구간: SOC {100 * env['validated_soc'][0]:.0f}–{100 * env['validated_soc'][1]:.0f} %")
    elif env["status"] == "unvalidated":
        lines.append(f"셀 모델 {_e(env['stage'])}: 검증 구간 없음")
    note = "" if inside else "구간 밖이라 셀 전압은 참고용 모델 값"
    return (f'<div class="vs-badge" style="border-left-color:{colour}"><span>모델 구간</span>'
            f'<b>{"✓" if inside else "!"} {_e(env["status"])}</b>' + "".join(f"<span>{x}</span>" for x in lines)
            + (f'<span class="vs-note">{note}</span>' if note else "") + "</div>")


def _band_html(s: dict) -> str:
    v = s["verdict"]
    colour = VERDICT_COLOUR.get(v, GREY)
    c = s["counts"]
    if v == "FAIL":
        sub = f"검사 {s['total']}개 중 {c['FAIL']}개 FAIL"
    elif v == "INCONCLUSIVE":
        sub = f"검사 {s['total']}개 중 {c['INCONCLUSIVE']}개 판정 못 함"
    else:
        sub = f"검사 {s['total']}개 모두 PASS" if c["PASS"] == s["total"] else f"검사 {s['total']}개"
    ink = "#161616" if v == "INCONCLUSIVE" else "#fff"
    end = f" · {_g(s['end_s'], 6)} s" if s.get("end_s") is not None else ""
    return (f'<div class="vs-band"><div class="vs-vbox" style="background:{colour};color:{ink}">'
            f'<div class="vs-vword">{_e(MARK.get(v, ""))} {_e(v).replace("INCONCLUSIVE", "INCON&shy;CLUSIVE")}</div>'
            f'<div class="vs-vsub">{sub}</div></div>'
            f'<div class="vs-vbody"><div class="vs-scn">{_e(s["scenario"])}</div><div class="vs-rid">{_e(s["run_id"])}{end}</div>'
            f'<div class="vs-head">{_e(s["headline"])}</div><div class="vs-chips">{"".join(_chip_html(x) for x in s["chips"])}</div>'
            f'<div class="vs-foot">검사 {s["total"]}개: PASS {c["PASS"]} · FAIL {c["FAIL"]} · 판정 못 함 {c["INCONCLUSIVE"]}</div>'
            f'</div>{_badge_html(s.get("envelope"))}</div>')


def _title_html(n: int, title: str, tag: dict) -> str:
    return (f'<div class="vs-title"><span class="vs-cn">{n}</span><span>{title}</span>'
            f'<span class="vs-tag" style="background:{tag["colour"]}">{_e(tag["text"])}</span></div>')


def _diode_html(card: dict) -> str:
    out = [_title_html(1, "Body diode load · V<sub>DS</sub>", card["tag"])]
    declared, use, fet = card["declared"], card["use"], card["fet"]
    if card["parallel"]:
        out.append('<p class="vs-small">병렬 경로(In parallel): 팩 전류가 바디 다이오드를 지나지 않아 다이오드는 검사하지 않습니다.</p>')
    elif not use:
        lim = (f" · ⑤에 입력한 한계 {_g(declared['max_power_w'])} W, V<sub>SD</sub> {_g(declared['forward_voltage_v'])} V"
               if declared else "")
        out.append(f"<p>바디 다이오드로 흐른 전류가 없습니다{lim}.</p>")
    else:
        cur = _num(use.get("peak_current_a")) or 0.0
        through = "방전" if fet == "charge" else "충전"
        first = _num(use.get("first_time_s"))
        when = (f"처음 {_g(first)} s, " if first is not None else "") + f"모두 {_g(use.get('conducting_s'))} s"
        if declared:
            p, lim = _num(use.get("peak_power_w")) or float(declared["forward_voltage_v"]) * cur, float(declared["max_power_w"])
            scale = max(p, lim) * 1.25
            over = _num(use.get("over_limit_s")) or 0.0
            out.append(f'<div class="vs-big"><b>{_f1(p)} W</b><span>최대 · 한계 {_g(lim)} W</span></div>')
            out.append(f'<div class="vs-meter"><div class="vs-fill" style="width:{100 * p / scale:.1f}%;'
                       f'background:{RED if p > lim else GREEN}"></div><div class="vs-lim" style="left:{100 * lim / scale:.1f}%"></div></div>')
            heat = _num(use.get("heat_j"))
            out.append('<div class="vs-figs">'
                       f'<div><b>{_g(over if over else use.get("conducting_s"))} s</b><span>{"한계 초과 시간" if over else "통전 시간"}</span></div>'
                       f'<div><b>{_g(heat) if heat is not None else "?"} J</b><span>다이오드 발열</span></div>'
                       f'<div><b>{_f1(cur)} A</b><span>다이오드 전류</span></div></div>')
            out.append(f"<p>{FET_KO.get(fet, fet)} FET이 꺼진 동안 {through} 전류 최대 {_f1(cur)} A가 그 바디 다이오드로 흘렀습니다 ({when}).</p>")
            out.append(f'<p class="vs-small">전력 = V<sub>SD</sub> × 전류 = {_g(declared["forward_voltage_v"])} V × {_f1(cur)} A. '
                       f'⑤에 입력한 데이터시트 값: V<sub>SD</sub> {_g(declared["forward_voltage_v"])} V, 한계 {_g(lim)} W, '
                       f'초과 허용 {_g(declared.get("for_s") or 0)} s.</p>')
            limit_a = lim / float(declared["forward_voltage_v"])
            if card["verdict"] == "FAIL":
                out.append(f'<p class="vs-take">이 전류로는 다이오드가 {_f1(p)} W를 받습니다. 한계 안 전류는 {_g(limit_a)} A까지입니다.</p>')
            else:
                out.append(f'<p class="vs-take">한계 안: 최대 {_f1(p)} W / {_g(lim)} W.</p>')
        else:
            out.append(f'<div class="vs-big"><b>{_g(use.get("conducting_s"))} s</b><span>통전 시간</span></div>')
            out.append(f"<p>{FET_KO.get(fet, fet)} FET이 꺼진 동안 {through} 전류 최대 {_f1(cur)} A가 그 바디 다이오드로 흘렀습니다 ({when}).</p>")
            out.append('<p class="vs-small">⑤ "Body diodes and regeneration"에 V<sub>SD</sub>와 한계 W를 입력하면 전력·발열을 계산하고 판정합니다.</p>')
    out.append(_regen_html(card))
    return "".join(out)


def _regen_html(card: dict) -> str:
    regen = card["regen"]
    head = '<div class="vs-sep"><span>회생 · 꺼진 충전 FET에 걸리는 전압 (V<sub>DS</sub>)</span>'
    chk = regen.get("check")
    if card["parallel"]:
        return head + '</div><p class="vs-small">병렬 경로: 회생 검사는 하지 않습니다.</p>'
    declared = regen.get("declared") if isinstance(regen.get("declared"), dict) else None
    if not declared:
        return head + '</div><p class="vs-small">회생 부하: 선언 안 함.</p>'
    tag = VERDICT_COLOUR.get((chk or {}).get("verdict"), GREY)
    head += (f'<span class="vs-tag" style="background:{tag}">{_e((chk or {}).get("verdict") or "정보")}</span></div>')
    use = regen.get("use") or {}
    vmax, cap = _num(declared.get("max_fet_voltage_v")), _num(declared.get("bus_capacitance_f"))
    refused = _num(use.get("refused_s")) or 0.0
    if refused <= 0:
        return head + f'<p class="vs-small">충전 FET이 회생 전류를 막은 적이 없습니다 · V<sub>DS</sub> 한계 {_g(vmax)} V.</p>'
    m = (chk or {}).get("measured") or {}
    t_lim = _num(m.get("time_to_limit_s"))
    peak = _num(use.get("peak_refused_a")) or _num(m.get("peak_refused_a")) or 0.0
    cap_uf = cap * 1e6 if cap else None
    out = [head]
    if t_lim is not None:
        out.append(f'<div class="vs-big"><b>{_g(1000 * t_lim)} ms</b><span>V<sub>DS</sub> 한계 {_g(vmax)} V까지 · {_f1(peak)} A를 막을 때</span></div>')
    out.append('<div class="vs-figs">'
               f'<div><b>{_g(refused)} s</b><span>막은 시간</span></div><div><b>{_f1(peak)} A</b><span>막은 전류</span></div>'
               f'<div><b>{_g(cap_uf, 6) if cap_uf else "?"} µF</b><span>단자 쪽 용량</span></div></div>')
    if t_lim is not None and (chk or {}).get("verdict") == "FAIL":
        out.append(f"<p>부하가 되돌린 전류를 꺼진 충전 FET이 막아, 단자 쪽 {_g(cap_uf, 6)} µF가 {_g(1000 * t_lim)} ms 만에 {_g(vmax)} V에 "
                   "닿습니다 (계산값: 버스는 시뮬레이션하지 않음).</p>")
    else:
        q = _num(use.get("refused_charge_as"))
        out.append(f'<p>막은 전하 {_g(q)} A·s, 한계 {_g((cap or 0) * (vmax or 0))} A·s 안 (계산값: 버스는 시뮬레이션하지 않음).</p>')
    return "".join(out)


def _recovery_html(card: dict, where: str) -> str:
    out = [_title_html(2, "Recovery level", card["tag"])]
    rows, ret, up, unit = card["rows"], card["return"], card["up"], card["unit"]
    retv = _num((ret or {}).get("value"))
    near = sorted(rows, key=lambda r: (not r["present"], abs(r["level"] - (retv if retv is not None else r["level"]))))
    shown = sorted(near[:5], key=lambda r: r["level"])
    if shown:
        lo = min([r["level"] for r in shown] + ([retv] if retv is not None else []))
        hi = max([r["level"] for r in shown] + ([retv] if retv is not None else []))
        pad = max((hi - lo) * 0.08, 0.01)
        lo, hi = lo - pad, hi + pad

        def x(v):
            return 100.0 * (v - lo) / (hi - lo)

        scale = ['<div class="vs-scale">']
        conducts = any(r["conducting_s"] > 0 for r in rows)
        beyond = "충전 전류가 다이오드로 흐름" if conducts else "저절로 켜지지 않음"

        def zone(kind: str, left: float, width: float, words: str) -> str:
            said = f"<span>{words}</span>" if width >= 22.0 else ""      # a narrow zone keeps its colour, not its words
            return f'<div class="vs-zone {kind}" style="left:{left:.1f}%;width:{width:.1f}%">{said}</div>'

        if retv is not None:
            at = x(retv)
            if up:
                scale.append(zone("self", 0.0, at, "저절로 회복:<br>켜졌다 꺼짐"))
                scale.append(zone("hot" if conducts else "calm", at, 100.0 - at, beyond))
            else:
                scale.append(zone("hot" if conducts else "calm", 0.0, at, beyond))
                scale.append(zone("self", at, 100.0 - at, "저절로 회복:<br>켜졌다 꺼짐"))
            scale.append(f'<div class="vs-ret" style="left:{at:.1f}%"><span>{retv:.3f} {_e(unit)}</span></div>')
        for r in shown:
            now = " now" if r["present"] else ""
            if not r["reached"]:
                md = "도달 안 함"
            elif r["conducting_s"] <= 0:
                md = "0 s"
            else:
                md = f"{_g(r['conducting_s'])} s" + (f" · {_g(r['heat_j'])} J" if r["heat_j"] else "")
            scale.append(f'<div class="vs-mk{now}" style="left:{x(r["level"]):.1f}%"><span class="vs-mv">{r["level"]:.2f} {_e(unit)}'
                         f'{" 지금" if r["present"] else ""}</span><span class="vs-md">{md}</span></div>')
        scale.append("</div>")
        out.append("".join(scale))
    fit, declared = card["fit"], card["declared"]
    side = "위" if up else "아래"
    reached = [r for r in rows if r["reached"]]
    if fit:
        a, b = min(r["level"] for r in fit), max(r["level"] for r in fit)
        span = f"{a:.2f} {unit}" if abs(a - b) < 1e-9 else f"{a:.2f}–{b:.2f} {unit}"
        out.append(f'<p class="vs-v2">이 실행에서는 {span}가 맞습니다.</p>')
    elif reached and all(r["chatter"] for r in reached):
        out.append(f'<p class="vs-v2">표의 회복 전압은 모두 되튄 전압 {retv:.3f} {_e(unit)} {"아래" if up else "위"}라, '
                   "저절로 켜졌다 꺼집니다.</p>")
    elif declared:
        out.append('<p class="vs-v2">이 실행에서는 한계 안에 드는 회복 전압이 없습니다.</p>')
    else:
        out.append('<p class="vs-v2">표의 회복 전압은 모두 저절로 켜졌다 꺼지는 쪽이거나 이 실행에서 닿지 않았습니다.</p>')
    words = []
    if retv is not None:
        moving = "(그 구간이 끝날 때도 움직이는 중)" if (ret or {}).get("still_moving") else ""
        words.append(f"트립이 {_g(abs(_num(ret.get('cut_current_a')) or 0))} A를 끊은 뒤 셀 전압이 저절로 {retv:.3f} {_e(unit)}까지 "
                     f"{'올라' if up else '내려'}왔습니다{moving}.")
    if declared and card["peak_w"] is not None and card["peak_w"] > float(declared["max_power_w"]):
        through = "충전" if card.get("direction") == "charge" else "방전"
        words.append(f"그 {side}로는 {through} 전류 {_f1(card['peak_a'])} A가 다이오드로 흘러 {_f1(card['peak_w'])} W, 한계 "
                     f"{_g(declared['max_power_w'])} W를 넘습니다.")
    if words:
        out.append(f"<p>{' '.join(words)}</p>")
    alt = card["alternative"]
    if alt and declared:
        limit_a = float(declared["max_power_w"]) / float(declared["forward_voltage_v"])
        through = "충전" if card.get("direction") == "charge" else "방전"
        out.append(f'<p class="vs-take">대안: {alt["level"]:.2f} {_e(unit)} + 한계 초과 {_g(alt["conducting_s"])} s 허용, '
                   f'또는 {through} 전류 {_g(limit_a)} A 이하.</p>')
    if where == "app":
        out.append('<p class="vs-small">다른 회복 전압 시험: 아래 "Checks, picture and record"를 펼쳐 회복 카드에서 합니다.</p>')
    return "".join(out)


def _reaction_html(card: dict) -> str:
    out = [_title_html(3, "Reaction", card["tag"])]
    cut, lat, onset, ch, trip = card["cut"], card["latency"], card["onset"], card["channel"], card["trip_s"]
    x = (cut or {}).get("expected") or {}
    m = (cut or {}).get("measured") or {}
    from_s = _num(x.get("from_s"))
    direction = {"discharge": "방전 방향", "charge": "충전 방향", "both": "양방향"}.get(str(x.get("direction")), "")
    if from_s is not None:
        out.append(f'<div class="vs-tl"><div class="vs-ev"><b>{_g(trip, 6)} s</b><span>{ch} 트립</span></div><div class="vs-ar">→</div>'
                   f'<div class="vs-ev"><b>{_g(from_s, 6)} s</b><span>{direction} {_g(m.get("max_current_a"))} A</span></div></div>')
        dt = from_s - trip
        tick = card.get("tick_s")
        n = f" · 제어 주기 {round(dt / tick)}번" if tick else ""
        out.append(f'<div class="vs-big"><b>{dt:.1f} s</b><span>트립 → 전류 0 A{n}</span></div>')
    else:
        out.append(f'<div class="vs-big"><b>{_g(trip, 6)} s</b><span>{ch} 트립</span></div>')
    if cut:
        until = x.get("to_s")
        keep = "실행이 끝날 때까지" if until is None else f"{_g(until, 6)} s까지"
        if cut.get("verdict") == "PASS":
            out.append(f'<div class="vs-row"><i style="color:{GREEN}">✓</i>트립 뒤 전류를 끊었고, {keep} {_g(m.get("max_current_a"))} A를 유지했습니다.</div>')
        elif cut.get("verdict") == "FAIL":
            out.append(f'<div class="vs-row"><i style="color:{RED}">✕</i>트립 뒤에도 전류가 최대 {_g(m.get("max_current_a"))} A 흘렀습니다.</div>')
    if lat:
        lx, lm = lat.get("expected") or {}, lat.get("measured") or {}
        w = lx.get("trip_time_s") or [None, None]
        code = lat.get("reason_code")
        if lat.get("verdict") == "PASS":
            out.append(f'<div class="vs-row"><i style="color:{GREEN}">✓</i>트립 시각 {_g(lm.get("trip_time_s"), 6)} s: 기대 범위 안.</div>')
        elif code == "MISSED_TRIP":
            out.append(f'<div class="vs-row"><i style="color:{RED}">✕</i>트립 안 함: 기대 {_g(w[0], 6)}–{_g(w[1], 6)} s.</div>')
        elif code in ("LATE_TRIP", "EARLY_TRIP"):
            late = code == "LATE_TRIP"
            out.append(f'<div class="vs-row"><i style="color:{RED}">✕</i>트립이 {"늦음" if late else "이름"}: {_g(lm.get("trip_time_s"), 6)} s, '
                       f'기대 {_g(w[1] if late else w[0], 6)} s{"까지" if late else "부터"}.</div>')
    elif onset and onset.get("verdict") == "INCONCLUSIVE":
        out.append(f'<div class="vs-row"><i style="color:#8e6a00">?</i>트립 시각은 판정 못 함: 신호가 트립 값의 허용 오차 띠 안에만 있어, '
                   "조건이 시작된 시각이 확실하지 않습니다.</div>")
    return "".join(out)


def _fault_html(card: dict) -> str:
    out = [_title_html(4, "Fault response", card["tag"])]
    sig = f": {', '.join(card['signals'])}" if card["signals"] else ""
    ev = [f'<div class="vs-ev"><b>{_g(card["t0"], 6)} s</b><span>{_e(" · ".join(card["kinds"]))}{_e(sig)}</span></div>']
    safe = card["safe_s"] if card["safe_s"] is not None else card["off_s"]
    if safe is not None:
        same = " · 같은 제어 주기" if abs(safe - card["t0"]) < 1e-6 else ""
        what = "안전 상태, 두 FET 끔" if card["safe_s"] is not None and card["off_s"] is not None else (
            "안전 상태" if card["safe_s"] is not None else "두 FET 끔")
        ev.append(f'<div class="vs-ev"><b>{_g(safe, 6)} s</b><span>{what}{same}</span></div>')
    else:
        ev.append('<div class="vs-ev"><b>—</b><span>안전 상태로 가지 않음, FET을 끄지 않음</span></div>')
    if card["zero_s"] is not None:
        before = f" (그전 {_g(card['before_a'])} A)" if card["before_a"] is not None else ""
        ev.append(f'<div class="vs-ev"><b>{_g(card["zero_s"], 6)} s</b><span>단자 전류 0 A{before}</span></div>')
    elif card["after_max_a"] is not None:
        ev.append(f'<div class="vs-ev"><b>—</b><span>전류 계속: 최대 {_g(card["after_max_a"])} A</span></div>')
    out.append('<div class="vs-tl">' + '<div class="vs-ar">→</div>'.join(ev) + "</div>")
    if card.get("fs"):
        out.append(f'<p class="vs-small">무효 입력 요구사항(REQ-FS-INPUT-01) 판정: {_e(card["fs"].get("verdict"))}.</p>')
    else:
        out.append('<p class="vs-small">관찰이며 판정은 아닙니다: 이 시나리오의 요구사항에는 무효 입력이 없습니다. '
                   "REQ-FS-INPUT-01은 전용 시나리오(SCN-FS-INPUT-…)에서 판정합니다.</p>")
    return "".join(out)


MUTED = {1: "바디 다이오드 전류 없음", 2: "트립된 전압 보호 없음", 3: "트립된 보호 없음", 4: "이 실행에는 결함을 켜지 않았습니다"}
TITLES = {1: "Body diode load · V<sub>DS</sub>", 2: "Recovery level", 3: "Reaction", 4: "Fault response"}


def _card_html(n: int, card: dict, where: str) -> str:
    colour = card["tag"]["colour"]
    if not card.get("applies"):
        hint = ('<p class="vs-small">실행 화면에서 결함(NaN, 버스 끊김 …)을 켜면, 이 카드에 결함이 들어온 시각, 안전 상태가 된 시각, '
                "전류가 멈춘 시각이 나옵니다.</p>" if n == 4 else "")
        return (f'<div class="vs-card vs-muted" style="border-top-color:{GREY}">{_title_html(n, TITLES[n], card["tag"])}'
                f"<p>{MUTED[n]}.</p>{hint}</div>")
    body = {1: _diode_html, 3: _reaction_html, 4: _fault_html}.get(n)
    inner = _recovery_html(card, where) if n == 2 else body(card)
    return f'<div class="vs-card" style="border-top-color:{colour}">{inner}</div>'


def summary_html(s: dict, *, where: str = "app") -> str:
    """The band and the cards of a summary as HTML (with the style when ``where`` is "app"; the report has it once in
    its head). Every value of a run is escaped."""
    cards = s["cards"]
    applies = [c.get("applies") for c in cards]
    if sum(applies) >= 3:                     # two by two, a card that does not apply in grey
        grid = "".join(_card_html(n, c, where) for n, c in enumerate(cards, 1))
    else:                                     # the cards that apply, and one line for each of the others
        full = "".join(_card_html(n, c, where) for n, c in enumerate(cards, 1) if c.get("applies"))
        minis = "".join(f'<div class="vs-mini"><span class="vs-cn">{n}</span>{TITLES[n]} · {MUTED[n]}</div>'
                        for n, c in enumerate(cards, 1) if not c.get("applies"))
        span = "" if full else ' style="grid-column: 1 / -1"'
        grid = full + f'<div class="vs-minis"{span}>{minis}</div>'
    style = f"<style>{SUMMARY_CSS}</style>" if where == "app" else ""
    sub = "이 실행의 기록과 ⑤에 입력한 숫자로 계산"
    return (f'{style}<div class="vs{" report" if where == "report" else ""}">{_band_html(s)}'
            f'<div class="vs-h3">What this app judges<span>{sub}</span></div><div class="vs-cards">{grid}</div></div>')


def report_row(s: dict) -> dict:
    """One row of the report's table of runs: short texts for the four cards and the model range."""
    d, r, a, f = s["cards"]
    use, declared = d.get("use") or {}, d.get("declared")
    if not d.get("applies") or not use:
        diode = "전류 없음"
    elif declared:
        diode = f"{_g(use.get('conducting_s'))} s · {_f1(use.get('peak_power_w'))} W · {_g(use.get('heat_j'))} J"
    else:
        diode = f"{_g(use.get('conducting_s'))} s · {_f1(use.get('peak_current_a'))} A"
    if r.get("applies"):
        e = r["entry"]
        rec = e.get("recovery") or {}
        trips = int(_num(e.get("trips_in_run")) or 0)
        recovery = (f"{trips}번 트립: 저절로 켜졌다 꺼짐" if trips > 1 else
                    f"{_g(rec.get('at_s'), 6)} s에 회복" if rec.get("recovered") else "회복 안 함")
        recovery = f"{e.get('channel')} {_g(rec.get('level'))} {r['unit']} · {recovery}"
    else:
        recovery = "트립 없음"
    if a.get("applies") and _num(((a.get("cut") or {}).get("expected") or {}).get("from_s")) is not None:
        reaction = f"{a['channel']} {float(a['cut']['expected']['from_s']) - a['trip_s']:.1f} s"
    else:
        reaction = "트립 없음" if not a.get("applies") else f"{a['channel']} 트립 {_g(a['trip_s'], 6)} s"
    if f.get("applies"):
        safe = f["safe_s"] if f["safe_s"] is not None else f["off_s"]
        fault = (f"{_g(f['t0'], 6)} s 결함 → " + ("안전 상태 없음" if safe is None else
                 ("같은 제어 주기에 안전 상태" if abs(safe - f["t0"]) < 1e-6 else f"{safe - f['t0']:.1f} s 뒤 안전 상태"))
                 + (f" · {f['zero_s'] - f['t0']:.1f} s 뒤 0 A" if f["zero_s"] is not None else ""))
    else:
        fault = "없음"
    env = s.get("envelope")
    model = (f"{env['status']} · SOC {100 * env['soc'][0]:.0f}–{100 * env['soc'][1]:.0f} %" if env and env.get("soc")
             else (env or {}).get("status", ""))
    return {"run_id": s["run_id"], "scenario": s["scenario"], "verdict": s["verdict"], "diode": diode,
            "diode_tag": d["tag"]["text"], "recovery": recovery, "reaction": reaction, "fault": fault, "model": model}
