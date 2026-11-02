"""Closed-loop (Tier B) scenario generator, aware of the cell parameter stage.

Derives demo-grade closed-loop scenarios from the applicable trip and outcome
requirements and a pack description. The cell parameter stage (default S3) is read from
engine/plant/m50t_<stage>.json: capacity (C-rate -> current conversion), OCV(SOC) and
R0(SOC) at the pack temperature (initial SOC that reaches a voltage condition at t = 0)
and the validity envelope (which currents keep a run inside it). Without the file the S0
datasheet baseline is used (linear OCV 2.5..4.2 V, R0 25 mOhm, 5.0 Ah).

Scenario families:
  * trip scenarios (COV-CHARGE, COV-NSNP-SPREAD, CUV-DISCHARGE, OCC-STEP, OCD-STEP,
    OT-RAMP, UT-RAMP) verify trip requirements only: DUT-behaviour verdicts, not gated by
    the plant envelope;
  * outcome scenarios (COV-SAFE, CUV-SAFE) verify the outcome bounds (max / min group
    voltage) with currents inside the stage envelope when it allows them; otherwise the
    nominal current is used and the plant validity gate makes the bound INCONCLUSIVE
    (stated in the notes);
  * the validity demo (OCC-VALIDITY-DEMO) verifies an outcome bound at a 1C charge, outside
    any envelope: expect out_of_validity (designed INCONCLUSIVE).

The temperature *profile* is what the DUT's sensor sees; the plant stays at the fixed
pack temperature (no thermal model, decision 2).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[1]
PLANT_DIR = ROOT / "engine" / "plant"
GEN_VERSION = "0.2.0"

MARGIN_V = 0.010                 # condition reached at t = 0 by at least this margin
COV_AWAY_V, CUV_AWAY_V = 0.10, 0.50   # the other groups stay this far from the threshold
NOMINAL_CHARGE_C, NOMINAL_DISCHARGE_C = 0.3, 0.5    # outcome scenarios when the envelope allows no current
TRIP_CHARGE_C, TRIP_DISCHARGE_C = 0.3, 1.0           # trip scenarios (not gated; 1C keeps the CUV group SOC off 0)
DEMO_CHARGE_C = 1.0                                   # validity demo: outside any stage envelope
MIN_ENVELOPE_C = 0.05            # an envelope narrower than this in one direction "allows no current" there
S0_VALIDITY = {"soc": [0.0, 1.0], "temperature_c": [25.0, 25.0], "current_c_rate": [-2.91, 0.679],
               "basis": "S0: datasheet operating window at 25 C; not validated against measurements"}
SPREAD_FALLBACK = {"capacity_pct_std": 0.37, "r0_pct_std": 1.03,
                   "source": "17-cell RPT0 spread of the Imperial M50T cells (run_m50t_spread), fallback constants "
                             "in bms_core/generator_b.py (engine/plant/m50t_spread.json missing)"}


# ----------------------------------------------------------------------------- stage plant
@dataclass
class StagePlant:
    """Cell parameters of one stage at the pack temperature (what the generator needs)."""
    stage: str
    source: str
    capacity_ah: float
    soc_bp: np.ndarray
    ocv_v: np.ndarray
    r0_ohm: np.ndarray
    validity: dict

    def v_load(self, soc, i_cell: float):
        """Terminal voltage at t = 0: OCV(SOC) + R0(SOC) * I (I per cell, + charge)."""
        return np.interp(soc, self.soc_bp, self.ocv_v) + np.interp(soc, self.soc_bp, self.r0_ohm) * i_cell

    def ocv(self, soc):
        return np.interp(soc, self.soc_bp, self.ocv_v)


def _column_at(table, temp_bp_k, temperature_c: float) -> np.ndarray:
    t = np.asarray(table, float)
    if t.ndim == 1:
        return t
    tk = temperature_c + 273.15
    bp = np.asarray(temp_bp_k, float)
    return np.array([np.interp(tk, bp, row) for row in t])


def load_stage_plant(stage: str = "S3", *, plant_dir: Optional[Path] = None, temperature_c: float = 25.0) -> StagePlant:
    """Read engine/plant/m50t_<stage>.json; fall back to the S0 datasheet baseline when it is missing."""
    f = Path(plant_dir or PLANT_DIR) / f"m50t_{stage.lower()}.json"
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        return StagePlant(stage=stage, source=f.name, capacity_ah=float(d["capacity_ah"]),
                          soc_bp=np.asarray(d["soc_bp"], float).ravel(),
                          ocv_v=_column_at(d["ocv_v"], d.get("temp_bp_k", [298.15]), temperature_c),
                          r0_ohm=_column_at(d["r0_ohm"], d.get("temp_bp_k", [298.15]), temperature_c),
                          validity=dict(d.get("validity") or {}))
    src = "S0 datasheet baseline" if stage.upper() == "S0" else f"{f.name} missing, S0 datasheet baseline used for the design"
    return StagePlant(stage=stage, source=src, capacity_ah=5.0, soc_bp=np.array([0.0, 1.0]),
                      ocv_v=np.array([2.50, 4.20]), r0_ohm=np.array([0.025, 0.025]), validity=dict(S0_VALIDITY))


def available_stages(plant_dir: Optional[Path] = None) -> list[str]:
    """S0 (built into the engine) plus every stage with an engine/plant/m50t_s<k>.json file."""
    files = Path(plant_dir or PLANT_DIR).glob("m50t_*.json")
    found = {m.group(1).upper() for f in files if (m := re.fullmatch(r"m50t_(s\d+)\.json", f.name.lower()))}
    return sorted(found | {"S0"}, key=lambda s: int(s[1:]))


def default_stage(plant_dir: Optional[Path] = None) -> str:
    """S3 when its file exists (the first stage meeting the primary hold-out criteria), else S0."""
    return "S3" if "S3" in available_stages(plant_dir) else "S0"


def load_spread(plant_dir: Optional[Path] = None) -> dict:
    """Measured cell-to-cell spread (engine/plant/m50t_spread.json) or the 17-cell fallback."""
    f = Path(plant_dir or PLANT_DIR) / "m50t_spread.json"
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        n = d.get("n_cells")
        src = str(d.get("source") or f.name) + (f" ({n} cells)" if n else "") + f", {f.name}"
        return {"capacity_pct_std": float(d["capacity_pct_std"]), "r0_pct_std": float(d["r0_pct_std"]), "source": src}
    return dict(SPREAD_FALLBACK)


def _grid() -> np.ndarray:
    return np.linspace(0.0, 1.0, 10001)


def soc_reaching(plant: StagePlant, i_cell: float, target_v: float, *, above: bool, decimals: int = 3) -> Optional[float]:
    """SOC (rounded to ``decimals``) at which OCV + R0*I is >= target_v (above=True: the
    smallest such SOC, rounded up) or <= target_v (above=False: the largest, rounded down).
    None when no SOC in [0, 1] reaches it."""
    g = _grid()
    v = plant.v_load(g, i_cell)
    ok = v >= target_v if above else v <= target_v
    if not ok.any():
        return None
    k = 10 ** decimals
    if above:
        s = math.ceil(float(g[ok].min()) * k - 1e-6) / k
        while s <= 1.0 and plant.v_load(s, i_cell) < target_v:
            s = round(s + 1 / k, decimals)
        return s if s <= 1.0 else None
    s = math.floor(float(g[ok].max()) * k + 1e-6) / k
    while s >= 0.0 and plant.v_load(s, i_cell) > target_v:
        s = round(s - 1 / k, decimals)
    return s if s >= 0.0 else None


def _envelope_rate(validity: dict, nominal_c: float, direction: int) -> tuple[float, bool]:
    """Largest rate up to the nominal one that the envelope allows in that direction (+1 charge,
    -1 discharge); (nominal, False) when the envelope allows no current there."""
    lo, hi = (validity or {}).get("current_c_rate", [-np.inf, np.inf])
    lim = hi if direction > 0 else -lo
    if lim >= MIN_ENVELOPE_C:
        return round(min(nominal_c, float(lim)), 3), True
    return nominal_c, False


def predict_envelope(plant: StagePlant, *, soc_lo: float, soc_hi: float, c_rate: float, stop_s: float,
                     temperature_c: float) -> list[str]:
    """Worst-case envelope issues of a run (full request for the whole run, rest included)."""
    v = plant.validity or {}
    issues = []
    drift = c_rate * stop_s / 3600.0
    smin, smax = soc_lo + min(0.0, drift), soc_hi + max(0.0, drift)
    s_lo, s_hi = v.get("soc", [0.0, 1.0])
    if smin < s_lo - 1e-9 or smax > s_hi + 1e-9:
        issues.append(f"SOC {smin:.3f}..{smax:.3f} outside [{s_lo:g}, {s_hi:g}]")
    c_lo, c_hi = v.get("current_c_rate", [-np.inf, np.inf])
    if min(c_rate, 0.0) < c_lo - 1e-9 or max(c_rate, 0.0) > c_hi + 1e-9:
        issues.append(f"current {c_rate:+.2f} C outside [{c_lo:+g}, {c_hi:+g}] C")
    t_lo, t_hi = v.get("temperature_c", [-np.inf, np.inf])
    if temperature_c < t_lo - 1e-9 or temperature_c > t_hi + 1e-9:
        issues.append(f"temperature {temperature_c:g} C outside [{t_lo:g}, {t_hi:g}] C")
    return issues


def _envelope_note(plant: StagePlant, issues: list[str], gated: bool) -> str:
    if not issues:
        return (f"Predicted plant envelope status: inside the {plant.stage} envelope"
                + (", so the outcome bound is judged." if gated else "."))
    head = f"Predicted plant envelope status: outside the {plant.stage} envelope ({'; '.join(issues)})"
    if gated:
        return head + ", so the plant validity gate makes the outcome bound INCONCLUSIVE (PLANT_OUT_OF_VALIDITY)."
    return head + "; recorded as run information only, the trip verdicts do not depend on it."


# ----------------------------------------------------------------------------- scenario helpers
def _bound_ids(reqs: list[dict], signal: str) -> list[str]:
    return [r["id"] for r in reqs if r.get("kind") == "outcome" and (r.get("bound") or {}).get("signal") == signal]


def _soc_matrix(ns: int, np_cells: int, groups: list[float]) -> list[list[float]]:
    return [[float(groups[k % len(groups)])] * np_cells for k in range(ns)]


def _spec(ch: str, variant: str, verifies: list[str], expect: str, pack: dict, stimulus: dict, title: str, notes: str,
          plant: StagePlant) -> ScenarioSpec:
    return ScenarioSpec(id=f"SCN-CL-{ch}-{variant}-01", tier="B", verifies=verifies, expect=expect, title=title,
                        pack=pack, stimulus=stimulus, notes=notes,
                        generator={"family": "CL", "variant": f"{ch}-{variant}", "seed": 0, "generator_version": GEN_VERSION,
                                   "plant": {"stage": plant.stage, "source": plant.source,
                                             "capacity_ah": round(plant.capacity_ah, 4)}})


def _rec_thr(r: dict) -> Optional[float]:
    rec = r.get("recovery") or {}
    try:
        return float(rec["condition"]["threshold"]["value"])
    except (KeyError, TypeError):
        return None


def _cov_design(plant: StagePlant, r: dict, c_rate: float, stop_s: float) -> dict:
    """Top-group SOC with OCV + R0*I >= thr + 10 mV at t = 0; the rate is raised in 0.1C steps
    (up to 2C) if no SOC below 1 - drift reaches it."""
    thr = float(r["condition"]["threshold"]["value"])
    rate0 = c_rate
    while c_rate <= 2.0 + 1e-9:
        i_cell = c_rate * plant.capacity_ah
        s = soc_reaching(plant, i_cell, thr + MARGIN_V, above=True)
        if s is not None and s + c_rate * stop_s / 3600.0 <= 1.0 - 0.002:
            other = soc_reaching(plant, i_cell, thr - COV_AWAY_V, above=False, decimals=2)
            other = min(other if other is not None else 0.5, round(s - 0.02, 2))
            rec = _rec_thr(r)
            latched = rec is not None and float(plant.ocv(s)) > rec + MARGIN_V
            return {"thr": thr, "c_rate": round(c_rate, 3), "raised_from": None if c_rate == rate0 else rate0,
                    "i_cell": i_cell, "soc": s, "other": other, "v0": float(plant.v_load(s, i_cell)),
                    "v_other": float(plant.v_load(other, i_cell)), "ocv": float(plant.ocv(s)), "rec": rec, "latched": latched}
        c_rate = round(c_rate + 0.1, 3)
    raise ValueError(f"stage {plant.stage}: no SOC reaches the COV threshold {thr} V + {MARGIN_V} V at <= 2C")


def _cuv_design(plant: StagePlant, r: dict, c_rate: float, stop_s: float) -> dict:
    """Bottom-group SOC with OCV - R0*|I| <= thr - 10 mV at t = 0, keeping the SOC above the
    charge drawn during the run (rate raised in 0.1C steps up to 2C otherwise)."""
    thr = float(r["condition"]["threshold"]["value"])
    rate0 = c_rate
    while c_rate <= 2.0 + 1e-9:
        i_cell = -c_rate * plant.capacity_ah
        s = soc_reaching(plant, i_cell, thr - MARGIN_V, above=False)
        if s is not None and s - c_rate * stop_s / 3600.0 >= 0.002:
            other = soc_reaching(plant, i_cell, thr + CUV_AWAY_V, above=True, decimals=2)
            other = max(other if other is not None else 0.5, round(s + 0.02, 2))
            rec = _rec_thr(r)
            latched = rec is not None and float(plant.ocv(s)) < rec - MARGIN_V
            return {"thr": thr, "c_rate": round(c_rate, 3), "raised_from": None if c_rate == rate0 else rate0,
                    "i_cell": i_cell, "soc": s, "other": other, "v0": float(plant.v_load(s, i_cell)),
                    "v_other": float(plant.v_load(other, i_cell)), "ocv": float(plant.ocv(s)), "rec": rec, "latched": latched}
        c_rate = round(c_rate + 0.1, 3)
    raise ValueError(f"stage {plant.stage}: no SOC reaches the CUV threshold {thr} V - {MARGIN_V} V at <= 2C")


def _raised(d: dict) -> str:
    return f" (raised from {d['raised_from']:g}C: no SOC reached the condition with margin at that rate)" if d["raised_from"] else ""


# ----------------------------------------------------------------------------- generator
def generate_closed_loop(reqs: Iterable[dict], *, ns: int = 3, np_cells: int = 4, temperature_c: float = 25.0,
                         cell_stage: str = "S3", seed: int = 1, plant_dir: Optional[Path] = None) -> list[ScenarioSpec]:
    reqs = list(reqs)
    trips = {}
    for r in reqs:
        if r.get("kind") == "trip" and r["channel"] not in trips:
            trips[r["channel"]] = r
    plant = load_stage_plant(cell_stage, plant_dir=plant_dir, temperature_c=temperature_c)
    cap = plant.capacity_ah
    stage_txt = f"Stage {plant.stage} ({plant.source}, {cap:.3f} Ah per cell, Np = {np_cells})"
    pack_base = {"ns": ns, "np": np_cells, "cell_stage": cell_stage, "temperature_c": temperature_c,
                 "deviation": {"capacity_pct": 0, "r0_pct": 0, "ocv_pct": 0}}
    amps = lambda c_rate: round(c_rate * cap * np_cells, 3)
    predict = lambda lo, hi, c, stop: predict_envelope(plant, soc_lo=lo, soc_hi=hi, c_rate=c, stop_s=stop, temperature_c=temperature_c)
    out: list[ScenarioSpec] = []
    cov_bounds, cuv_bounds = _bound_ids(reqs, "max_group_voltage_v"), _bound_ids(reqs, "min_group_voltage_v")

    if "COV" in trips:
        r = trips["COV"]
        stop = 12.0
        d = _cov_design(plant, r, TRIP_CHARGE_C, stop)
        expect = "trip_latched" if d["latched"] else "trip"
        latch_txt = (f"after the cutoff the top group relaxes to OCV {d['ocv']:.4f} V, above the {d['rec']:g} V recovery level "
                     f"(latched by design)" if d["latched"] else "after the cutoff the top group relaxes below the recovery level, "
                     "so the channel recovers and re-trips")
        out.append(_spec("COV", "CHARGE", [r["id"]], expect,
                         {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [d["soc"]] + [d["other"]] * (ns - 1))},
                         {"mode": "plant", "stop_time_s": stop, "request": {"t": [0.0], "i_a": [amps(d["c_rate"])]}},
                         f"closed loop: top group above the COV threshold while charging at {d['c_rate']:g}C, charge FET cut",
                         f"{stage_txt}. The top group starts at SOC {d['soc']:.3f}: OCV + R0*I = {d['v0']:.4f} V at t = 0 "
                         f"(>= {d['thr']:g} V + {MARGIN_V * 1000:.0f} mV) at {d['c_rate']:g}C{_raised(d)}; the other groups at SOC "
                         f"{d['other']:.2f} ({d['v_other']:.3f} V); {latch_txt}. Verifies the trip requirement only (DUT behaviour); "
                         f"the outcome bound is verified by SCN-CL-COV-SAFE-01. "
                         + _envelope_note(plant, predict(d["other"], d["soc"], d["c_rate"], stop), gated=False), plant))

        spread = load_spread(plant_dir)
        rng = np.random.default_rng(seed)
        cap_dev = np.round(rng.normal(0.0, spread["capacity_pct_std"], (ns, np_cells)), 2).tolist()
        r0_dev = np.round(rng.normal(0.0, spread["r0_pct_std"], (ns, np_cells)), 2).tolist()
        i_cell = d["c_rate"] * cap
        lower = []
        for k in range(1, ns):
            s_k = soc_reaching(plant, i_cell, d["thr"] - 0.03 * k, above=False)
            lower.append(min(s_k if s_k is not None else 0.5, round(d["soc"] - 0.005 * k, 3)))
        groups = [d["soc"]] + lower
        out.append(_spec("COV", "NSNP-SPREAD", [r["id"]], expect,
                         {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, groups),
                          "deviation": {"capacity_pct": cap_dev, "r0_pct": r0_dev, "ocv_pct": 0}},
                         {"mode": "plant", "stop_time_s": stop, "request": {"t": [0.0], "i_a": [amps(d["c_rate"])]}},
                         f"closed loop: measured cell-to-cell spread (capacity {spread['capacity_pct_std']:g} %, R0 "
                         f"{spread['r0_pct_std']:g} % sigma) and unequal group SOC; COV trips on the highest group only",
                         f"{stage_txt}. Selectivity of the max-group measurement: group SOCs "
                         f"{', '.join(f'{g:.3f}' for g in groups)} (top group as in SCN-CL-COV-CHARGE-01, the others 30 mV "
                         f"per step below the threshold at t = 0); the per-group plant log shows which group crossed it. "
                         f"Per-cell deviations drawn with seed {seed} from the measured spread: {spread['source']}. "
                         + _envelope_note(plant, predict(min(groups), max(groups), d["c_rate"], stop), gated=False), plant))

        if cov_bounds:
            rate, inside = _envelope_rate(plant.validity, NOMINAL_CHARGE_C, +1)
            ds = _cov_design(plant, r, rate, stop)
            issues = predict(ds["other"], ds["soc"], ds["c_rate"], stop)
            why = (f"{ds['c_rate']:g}C charge, the largest rate up to {NOMINAL_CHARGE_C:g}C inside the {plant.stage} envelope"
                   if inside else f"nominal {NOMINAL_CHARGE_C:g}C charge: the {plant.stage} envelope allows no charge current")
            out.append(_spec("COV", "SAFE", list(cov_bounds), "bound_holds",
                             {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [ds["soc"]] + [ds["other"]] * (ns - 1))},
                             {"mode": "plant", "stop_time_s": stop, "request": {"t": [0.0], "i_a": [amps(ds["c_rate"])]}},
                             "closed loop: charging with the top group above the COV threshold; the max group voltage must stay "
                             "within the outcome bound (system-level claim, plant-dependent)",
                             f"{stage_txt}. Outcome claim on the continuous plant log at {why}{_raised(ds)}: the top group starts at "
                             f"SOC {ds['soc']:.3f} (OCV + R0*I = {ds['v0']:.4f} V at t = 0), the others at {ds['other']:.2f}; "
                             f"the COV trip and the actuator must keep the group voltage within the bound. "
                             + _envelope_note(plant, issues, gated=True), plant))

    if "CUV" in trips:
        r = trips["CUV"]
        stop = 10.0
        d = _cuv_design(plant, r, TRIP_DISCHARGE_C, stop)
        expect = "trip_latched" if d["latched"] else "trip"
        latch_txt = (f"after the cutoff the bottom group relaxes to OCV {d['ocv']:.4f} V, below the {d['rec']:g} V recovery "
                     f"level (latched by design)" if d["latched"] else "after the cutoff the bottom group relaxes above the "
                     "recovery level, so the channel recovers and re-trips")
        out.append(_spec("CUV", "DISCHARGE", [r["id"]], expect,
                         {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [d["soc"]] + [d["other"]] * (ns - 1))},
                         {"mode": "plant", "stop_time_s": stop, "request": {"t": [0.0], "i_a": [amps(-d["c_rate"])]}},
                         f"closed loop: lowest group below the CUV threshold while discharging at {d['c_rate']:g}C, discharge FET cut",
                         f"{stage_txt}. The bottom group starts at SOC {d['soc']:.3f}: OCV - R0*|I| = {d['v0']:.4f} V at t = 0 "
                         f"(<= {d['thr']:g} V - {MARGIN_V * 1000:.0f} mV) at {d['c_rate']:g}C{_raised(d)}; the other groups at SOC "
                         f"{d['other']:.2f} ({d['v_other']:.3f} V); {latch_txt}. Verifies the trip requirement only (DUT behaviour); "
                         f"the outcome bound is verified by SCN-CL-CUV-SAFE-01. "
                         + _envelope_note(plant, predict(d["soc"], d["other"], -d["c_rate"], stop), gated=False), plant))
        if cuv_bounds:
            rate, inside = _envelope_rate(plant.validity, NOMINAL_DISCHARGE_C, -1)
            ds = _cuv_design(plant, r, rate, stop)
            issues = predict(ds["soc"], ds["other"], -ds["c_rate"], stop)
            why = (f"{ds['c_rate']:g}C discharge, the largest rate up to {NOMINAL_DISCHARGE_C:g}C inside the {plant.stage} envelope"
                   if inside else f"nominal {NOMINAL_DISCHARGE_C:g}C discharge: the {plant.stage} envelope allows no discharge current")
            out.append(_spec("CUV", "SAFE", list(cuv_bounds), "bound_holds",
                             {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [ds["soc"]] + [ds["other"]] * (ns - 1))},
                             {"mode": "plant", "stop_time_s": stop, "request": {"t": [0.0], "i_a": [amps(-ds["c_rate"])]}},
                             "closed loop: discharging with the bottom group below the CUV threshold; the min group voltage must "
                             "stay within the outcome bound (system-level claim, plant-dependent)",
                             f"{stage_txt}. Outcome claim on the continuous plant log at {why}{_raised(ds)}: the bottom group starts "
                             f"at SOC {ds['soc']:.3f} (OCV - R0*|I| = {ds['v0']:.4f} V at t = 0), the others at {ds['other']:.2f}; "
                             f"the CUV trip and the actuator must keep the group voltage within the bound. "
                             + _envelope_note(plant, issues, gated=True), plant))

    if "OCC" in trips:
        r = trips["OCC"]
        thr = float(r["condition"]["threshold"]["value"])
        i_a = round(1.05 * thr, 3)
        out.append(_spec("OCC", "STEP", [r["id"]], "trip",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 10.0, "request": {"t": [0.0], "i_a": [i_a]}},
                         "closed loop: charge current 5 % above the OCC threshold, trip, cutoff, recovery and resume cycles",
                         f"{stage_txt}. After the cutoff the current is zero, which satisfies the recovery condition; the pending "
                         "request then flows again and the loop re-trips (trip/recover cycles, followed by the reference trace). "
                         + _envelope_note(plant, predict(0.5, 0.5, i_a / (cap * np_cells), 10.0), gated=False), plant))
    if cov_bounds:
        occ = [trips["OCC"]["id"]] if "OCC" in trips else []
        out.append(_spec("OCC", "VALIDITY-DEMO", occ + list(cov_bounds), "out_of_validity",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 6.0, "request": {"t": [0.0], "i_a": [amps(DEMO_CHARGE_C)]}},
                         f"closed loop: {DEMO_CHARGE_C:g}C charge request, outside the plant's validated current window; the "
                         "outcome bound is INCONCLUSIVE by design",
                         f"{stage_txt}. Demonstrates the dependency-aware plant validity gate: the DUT-behaviour checks"
                         + (" of the OCC trip" if occ else "") + " are judged on the logged DUT inputs and keep their verdicts, "
                         f"while the plant-dependent outcome bound ({', '.join(cov_bounds)}) is INCONCLUSIVE "
                         f"(PLANT_OUT_OF_VALIDITY) because the cell parameters are not validated for a {DEMO_CHARGE_C:g}C charge. "
                         + _envelope_note(plant, predict(0.5, 0.5, DEMO_CHARGE_C, 6.0), gated=True), plant))
    if "OCD" in trips:
        r = trips["OCD"]
        thr = float(r["condition"]["threshold"]["value"])
        i_a = round(1.15 * thr, 3)
        out.append(_spec("OCD", "STEP", [r["id"]], "trip",
                         {**pack_base, "initial_soc": 0.6},
                         {"mode": "plant", "stop_time_s": 10.0, "request": {"t": [0.0], "i_a": [i_a]}},
                         "closed loop: discharge current 15 % beyond the OCD threshold, trip, cutoff, recovery and resume cycles",
                         f"{stage_txt}. Same cycle as the OCC case in the discharge direction. "
                         + _envelope_note(plant, predict(0.6, 0.6, i_a / (cap * np_cells), 10.0), gated=False), plant))
    if "OT" in trips:
        r = trips["OT"]
        thr = float(r["condition"]["threshold"]["value"])
        out.append(_spec("OT", "RAMP", [r["id"]], "trip_latched",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 16.0, "request": {"t": [0.0], "i_a": [amps(0.3)]},
                          "temperature": {"t": [0.0, 2.0, 4.0, 6.0, 8.0], "c": [temperature_c, thr - 20, thr - 10, thr + 0.5, thr + 5.0]}},
                         "closed loop: temperature sensor ramps through the OT threshold while charging at 0.3C; both FETs cut",
                         f"{stage_txt}. The temperature profile is what the DUT sees (the plant stays at the pack temperature); OT "
                         "must trip N ticks after the step above the threshold and inhibit both directions; it stays latched. "
                         + _envelope_note(plant, predict(0.5, 0.5, 0.3, 16.0), gated=False), plant))
    if "UT" in trips:
        r = trips["UT"]
        thr = float(r["condition"]["threshold"]["value"])
        out.append(_spec("UT", "RAMP", [r["id"]], "trip_latched",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 16.0, "request": {"t": [0.0], "i_a": [amps(-0.5)]},
                          "temperature": {"t": [0.0, 2.0, 4.0, 6.0, 8.0], "c": [temperature_c, thr + 20, thr + 10, thr - 0.5, thr - 5.0]}},
                         "closed loop: temperature sensor ramps below the UT threshold while discharging at 0.5C; both FETs cut",
                         f"{stage_txt}. Mirror of the OT case in the cold direction. "
                         + _envelope_note(plant, predict(0.5, 0.5, -0.5, 16.0), gated=False), plant))
    seen = set()
    for s in out:
        assert s.id not in seen, f"duplicate id {s.id}"
        seen.add(s.id)
    return out
