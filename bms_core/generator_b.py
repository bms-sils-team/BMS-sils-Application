"""Closed-loop (Tier B) scenario generator, aware of the cell parameter stage.

Derives demo-grade closed-loop scenarios from the applicable trip and outcome
requirements and a pack description. The cell parameter stage defaults to the shipped
stage (engine/plant/shipped_stage.json, rule 3 of 2026-11-02; fallback S3) and is read from
engine/plant/m50t_<stage>.json: capacity (C-rate -> current conversion), OCV(SOC) and
R0(SOC) at the pack temperature (initial SOC that reaches a voltage condition at t = 0)
and the declared validity (v2 per-bin map or v1 box: which SOC and currents keep a run
inside it). Without the file the S0 datasheet baseline is used for the design (linear OCV
2.5..4.2 V, R0 25 mOhm, 5.0 Ah); S0 declares no validity envelope, its datasheet operating
window only bounds the design currents.

Scenario families:
  * trip scenarios (COV-CHARGE, COV-NSNP-SPREAD, CUV-DISCHARGE, OCC-STEP, OCD-STEP,
    OT-RAMP, UT-RAMP) verify trip requirements only: DUT-behaviour verdicts, not gated by
    the plant validity;
  * outcome scenarios (COV-SAFE, CUV-SAFE) verify the outcome bounds (max / min group
    voltage). With a v2 map the generator looks for a rate (nominal first, then lower) and
    initial SOCs that keep every group in validated bins with the C-rate in their range;
    with a v1 box it uses the largest rate up to the nominal one the box allows. When the
    validity allows no such design the nominal rate is kept and the notes state that the
    claim will be INCONCLUSIVE;
  * the validity demo (OCC-VALIDITY-DEMO) verifies an outcome bound at a charge rate
    outside the stage's validity: expect out_of_validity (designed INCONCLUSIVE);
  * the positive control of the gate (OCD-VALIDITY-INSIDE, or OCC-VALIDITY-INSIDE when no
    OCD trip fits) verifies a trip requirement and the outcome bound of the same direction
    with the whole run predicted inside a validated bin of a non-empty v2 map, so the outcome
    claim is judged (the gate's "inside" path); expect and stop time as the STEP scenario.
    Generated only when such a design exists; otherwise nothing is generated and the
    generator log (and the validity demo's notes) say why.

The temperature *profile* is what the DUT's sensor sees; the plant stays at the fixed
pack temperature (no thermal model, decision 2).

On a stage with the one-state OCV hysteresis (S6) every design uses the hysteresis branch of
its current direction (rested voltage OCV + Mmax(SOC) when charging, OCV - Mmax(SOC) when
discharging) and writes that state into the job (pack.initial_hysteresis_state), so the run
starts where the design assumed; the charge or discharge current keeps it there (generator
0.3.2). Stages without hysteresis are designed and written as before.

The voltage-trip designs (COV / CUV and their outcome scenarios) raise their rate only up to
the current trip of their direction (OCC when charging, OCD when discharging, less twice its
Tier B tolerance; current_trip_limit): beyond it that trip would cut the current before the
voltage condition held for its N ticks, and the reference trace, which models only the
verified requirement, would report a correct DUT as FAIL. A channel whose condition no SOC
reaches at t = 0 below that limit (CUV on S6 at 25 degC: OCV - Mmax - R0*|I| needs 2C, the
OCD trip is at 1.35C) is left out, and the generator log says why.

On S7, the shipped stage since 2026-11-30, the CUV channel is left out as well, so the
generated set has 9 scenarios there (11 on S5): the OCV table of S7 goes through the rested
voltages and stands at 2.69 V at SOC 0 (S5: 2.54 V), and no SOC that leaves room for the
charge drawn in the run has OCV - R0*|I| 10 mV below the 2.5 V threshold at t = 0, not even
at the 2C the design stops at (the OCD trip allows 1.34C). This is the design rule, not the
cell: a design holds its condition at t = 0 from OCV and R0 alone, while in a run the RC
voltages and the falling SOC carry a discharged cell below the threshold later. On S7 the
CUV trip requirement therefore has no generated closed-loop scenario, and the CUV outcome
bound is verified by the positive control only (far from the bound); the Tier A scenarios
and the closed-loop baseline recorded on S5 still exercise the CUV trip.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from bms_core.oracle.plant_validity import in_map, map_bins, map_is_empty, map_violation, validity_kind
from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[1]
PLANT_DIR = ROOT / "engine" / "plant"
GEN_VERSION = "0.3.3"            # 0.3.2: hysteresis-aware designs (S6); voltage-trip designs kept below the current trip of
#                                  their direction (a channel that cannot be designed so is left out, with a log line);
#                                  output on the stages without hysteresis (S0..S5) unchanged
#                                  0.3.3 (2026-11-30): no design changed. The number marks the regeneration of
#                                  scenarios/generated_b on the shipped stage S7 (the repository's rule: a generated
#                                  set changes only after a version bump); a set written by 0.3.2 and one written by
#                                  0.3.3 on the same plant files differ in generator_version only
FALLBACK_STAGE = "S3"

MARGIN_V = 0.010                 # condition reached at t = 0 by at least this margin
COV_AWAY_V, CUV_AWAY_V = 0.10, 0.50   # the other groups stay this far from the threshold
NOMINAL_CHARGE_C, NOMINAL_DISCHARGE_C = 0.3, 0.5    # outcome scenarios (upper bound of the rate search)
TRIP_CHARGE_C, TRIP_DISCHARGE_C = 0.3, 1.0           # trip scenarios (not gated; 1C keeps the CUV group SOC off 0)
DEMO_CHARGE_C = 1.0                                   # validity demo: outside the stage's validity
MIN_ENVELOPE_C = 0.05            # a validity narrower than this in one direction "allows no current" there
RATE_STEP_C = 0.05               # map search: rates tried below the nominal one
STEP_STOP_S = 10.0               # OCC-STEP / OCD-STEP and the positive control: trip, cutoff, recovery and re-trip cycles
INSIDE_FACTOR = 1.05             # positive control: request 5 % beyond the trip threshold (as OCC-STEP) when that fits the bin
INSIDE_MARGIN_C = 0.005          # positive control: per-cell C-rate at least this far inside the bin's C-rate range
INSIDE_SOC_MARGIN = 0.01         # positive control: the SOC stays at least this far inside the bin's SOC edges over the run
DEVIATION_ZERO = {"capacity_pct": 0, "r0_pct": 0, "ocv_pct": 0, "rc_pct": 0, "tau_pct": 0}
S0_OPERATING_WINDOW = {"soc": [0.0, 1.0], "temperature_c": [25.0, 25.0], "current_c_rate": [-2.91, 0.679],
                       "basis": "S0: datasheet operating window at 25 C, used for the scenario design only; not a validity envelope"}
SPREAD_FALLBACK = {"capacity_pct_std": 0.39, "r0_pct_std": 1.58, "rc_pct_std": 2.86, "tau_pct_std": 2.75,
                   "source": "25-cell RPT0 spread of the Imperial M50T cells (run_m50t_spread, values of 2026-11-02), fallback "
                             "constants in bms_core/generator_b.py (engine/plant/m50t_spread.json missing)"}


# ----------------------------------------------------------------------------- stage plant
@dataclass
class StagePlant:
    """Cell parameters of one stage at the pack temperature (what the generator needs).

    With the one-state hysteresis (hysteresis.model "oneStateModel", S6) the rested cell voltage is the central OCV plus
    h * Mmax(SOC) (+ sign(I) * Minst(SOC), 0 on the identified stages), h in [-1, 1] the hysteresis state: h tends to +1
    while charging and to -1 while discharging (Simscape oneStateModel, bms_engine.ident.ecm_simulate) and holds at rest.
    The designs therefore use the branch of their current direction (``branch``) and write it into the job
    (pack.initial_hysteresis_state), so the simulated cell starts where the design assumed and stays there while the
    request flows; a stage without hysteresis has no such term (and gets no such field)."""
    stage: str
    source: str
    capacity_ah: float
    soc_bp: np.ndarray
    ocv_v: np.ndarray
    r0_ohm: np.ndarray
    validity: dict
    operating_window: Optional[dict] = None     # S0: datasheet window, design only
    n_rc: int = 0
    hyst_model: str = "none"                    # hysteresis.model of the plant file
    hyst_max_v: Optional[np.ndarray] = None     # Mmax over soc_bp [V]
    hyst_inst_v: Optional[np.ndarray] = None    # instantaneous term over soc_bp [V]
    hyst_initial_state: float = 0.0             # hysteresis.initial_state: the state of a job without pack.initial_hysteresis_state

    @property
    def has_hysteresis(self) -> bool:
        return (self.hyst_model not in ("", "none")
                and any(x is not None and bool(np.any(np.asarray(x) > 0)) for x in (self.hyst_max_v, self.hyst_inst_v)))

    def branch(self, direction: float) -> float:
        """Hysteresis state of a design driven in that direction (+1 charge, -1 discharge): the branch the one-state model
        settles on and keeps while that current flows; 0 (no term) on a stage without hysteresis."""
        return float(np.sign(direction)) if self.has_hysteresis else 0.0

    def hyst_v(self, soc, h: Optional[float] = None, i_cell: float = 0.0):
        """h * Mmax(SOC) + sign(I) * Minst(SOC); h None = the plant file's initial state; 0 without hysteresis."""
        if not self.has_hysteresis:
            return np.zeros(np.shape(soc)) if np.ndim(soc) else 0.0
        h = self.hyst_initial_state if h is None else float(h)
        v = h * np.interp(soc, self.soc_bp, self.hyst_max_v)
        if self.hyst_inst_v is not None and i_cell:
            v = v + float(np.sign(i_cell)) * np.interp(soc, self.soc_bp, self.hyst_inst_v)
        return v

    def v_load(self, soc, i_cell: float, h: Optional[float] = None):
        """Terminal voltage at t = 0: OCV(SOC) + hysteresis voltage (state h) + R0(SOC) * I (I per cell, + charge)."""
        return (np.interp(soc, self.soc_bp, self.ocv_v) + self.hyst_v(soc, h, i_cell)
                + np.interp(soc, self.soc_bp, self.r0_ohm) * i_cell)

    def ocv(self, soc, h: Optional[float] = None):
        """Rested voltage: OCV(SOC) + h * Mmax(SOC) (the state holds at rest)."""
        return np.interp(soc, self.soc_bp, self.ocv_v) + self.hyst_v(soc, h)


def _column_at(table, temp_bp_k, temperature_c: float) -> np.ndarray:
    t = np.asarray(table, float)
    if t.ndim == 1:
        return t
    tk = temperature_c + 273.15
    bp = np.asarray(temp_bp_k, float)
    return np.array([np.interp(tk, bp, row) for row in t])


def load_stage_plant(stage: str = FALLBACK_STAGE, *, plant_dir: Optional[Path] = None, temperature_c: float = 25.0) -> StagePlant:
    """Read engine/plant/m50t_<stage>.json; fall back to the S0 datasheet baseline when it is missing
    (no validity envelope then: the datasheet window is kept as operating_window for the design)."""
    f = Path(plant_dir or PLANT_DIR) / f"m50t_{stage.lower()}.json"
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        n_rc = d.get("n_rc")
        n_rc = int(n_rc) if n_rc is not None else (1 if d.get("has_rc") else 0)
        soc_bp = np.asarray(d["soc_bp"], float).ravel()
        hy = d.get("hysteresis") if isinstance(d.get("hysteresis"), dict) else {}
        model = str(hy.get("model") or "none")

        def _vec(x) -> np.ndarray:                 # a scalar or 1 x N vector over soc_bp (as m50t_cell_params reads it)
            a = np.asarray(0.0 if x is None else x, float).ravel()
            return np.full(soc_bp.size, float(a[0])) if a.size == 1 else a
        return StagePlant(stage=stage, source=f.name, capacity_ah=float(d["capacity_ah"]), soc_bp=soc_bp,
                          ocv_v=_column_at(d["ocv_v"], d.get("temp_bp_k", [298.15]), temperature_c),
                          r0_ohm=_column_at(d["r0_ohm"], d.get("temp_bp_k", [298.15]), temperature_c),
                          validity=dict(d.get("validity") or {}), operating_window=d.get("operating_window"), n_rc=n_rc,
                          hyst_model=model,
                          hyst_max_v=_vec(hy.get("max_v")) if model != "none" else None,
                          hyst_inst_v=_vec(hy.get("instantaneous_v")) if model != "none" else None,
                          hyst_initial_state=float(hy.get("initial_state") or 0.0) if model != "none" else 0.0)
    src = "S0 datasheet baseline" if stage.upper() == "S0" else f"{f.name} missing, S0 datasheet baseline used for the design"
    return StagePlant(stage=stage, source=src, capacity_ah=5.0, soc_bp=np.array([0.0, 1.0]),
                      ocv_v=np.array([2.50, 4.20]), r0_ohm=np.array([0.025, 0.025]), validity={},
                      operating_window=dict(S0_OPERATING_WINDOW))


def available_stages(plant_dir: Optional[Path] = None) -> list[str]:
    """S0 (built into the engine) plus every stage with an engine/plant/m50t_s<k>.json file."""
    files = Path(plant_dir or PLANT_DIR).glob("m50t_*.json")
    found = {m.group(1).upper() for f in files if (m := re.fullmatch(r"m50t_(s\d+)\.json", f.name.lower()))}
    return sorted(found | {"S0"}, key=lambda s: int(s[1:]))


def shipped_stage(plant_dir: Optional[Path] = None) -> Optional[dict]:
    """engine/plant/shipped_stage.json or None. Written by bms_engine.ident.select_shipped_stage / run_m50t_study:
    {stage, validity_empty, coverage_by_stage, n_validated_bins_by_stage, h1_pass_stages, basis, rule, derived_by,
    rule4_sensitivity}; no creation time (the plant files are byte-reproducible; older files may carry created_utc)."""
    f = Path(plant_dir or PLANT_DIR) / "shipped_stage.json"
    if not f.exists():
        return None
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("stage") else None


def default_stage(plant_dir: Optional[Path] = None) -> str:
    """The shipped stage (shipped_stage.json, when its plant file exists), else S3 when its file
    exists (the first stage meeting the primary hold-out criteria), else S0."""
    stages = available_stages(plant_dir)
    shipped = shipped_stage(plant_dir)
    if shipped and str(shipped["stage"]).upper() in stages:
        return str(shipped["stage"]).upper()
    return FALLBACK_STAGE if FALLBACK_STAGE in stages else "S0"


def load_spread(plant_dir: Optional[Path] = None) -> dict:
    """Measured cell-to-cell spread (engine/plant/m50t_spread.json) or the fallback constants:
    capacity, R0, RC resistance (rc_pct_std or r1_pct_std) and RC time constant (tau_pct_std or tau1_pct_std)."""
    f = Path(plant_dir or PLANT_DIR) / "m50t_spread.json"
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        n = d.get("n_cells")
        src = str(d.get("source") or f.name) + (f" ({n} cells)" if n else "") + f", {f.name}"
        rc = d.get("rc_pct_std", d.get("r1_pct_std"))
        tau = d.get("tau_pct_std", d.get("tau1_pct_std"))
        return {"capacity_pct_std": float(d["capacity_pct_std"]), "r0_pct_std": float(d["r0_pct_std"]),
                "rc_pct_std": float(rc) if rc is not None else 0.0, "tau_pct_std": float(tau) if tau is not None else 0.0,
                "source": src + ("" if rc is not None and tau is not None else " (no RC / tau spread in the file: 0 used)")}
    return dict(SPREAD_FALLBACK)


def _grid() -> np.ndarray:
    return np.linspace(0.0, 1.0, 10001)


def soc_reaching(plant: StagePlant, i_cell: float, target_v: float, *, above: bool, decimals: int = 3,
                 h: Optional[float] = None) -> Optional[float]:
    """SOC (rounded to ``decimals``) at which OCV + hysteresis (state h) + R0*I is >= target_v (above=True: the
    smallest such SOC, rounded up) or <= target_v (above=False: the largest, rounded down).
    None when no SOC in [0, 1] reaches it."""
    g = _grid()
    v = plant.v_load(g, i_cell, h)
    ok = v >= target_v if above else v <= target_v
    if not ok.any():
        return None
    k = 10 ** decimals
    if above:
        s = math.ceil(float(g[ok].min()) * k - 1e-6) / k
        while s <= 1.0 and plant.v_load(s, i_cell, h) < target_v:
            s = round(s + 1 / k, decimals)
        return s if s <= 1.0 else None
    s = math.floor(float(g[ok].max()) * k + 1e-6) / k
    while s >= 0.0 and plant.v_load(s, i_cell, h) > target_v:
        s = round(s - 1 / k, decimals)
    return s if s >= 0.0 else None


def _floor3(x: float) -> float:
    return math.floor(float(x) * 1000 + 1e-9) / 1000


def _envelope_rate(box: dict, nominal_c: float, direction: int) -> tuple[float, bool]:
    """Largest rate up to the nominal one that a v1 box (or the S0 operating window) allows in that
    direction (+1 charge, -1 discharge), rounded down to 0.001C; (nominal, False) when it allows no
    current there."""
    lo, hi = (box or {}).get("current_c_rate", [-np.inf, np.inf])
    lim = hi if direction > 0 else -lo
    if lim >= MIN_ENVELOPE_C:
        return min(nominal_c, _floor3(lim)), True
    return nominal_c, False


def _unvalidated_reason(plant: StagePlant) -> Optional[str]:
    """Why the stage has no validity to design against (None when it has one)."""
    kind = validity_kind(plant.validity)
    if kind == "none":
        extra = ("; the datasheet operating window is used for the scenario design only" if plant.operating_window else "")
        return f"stage {plant.stage} declares no validity envelope{extra}"
    if kind == "map" and map_is_empty(plant.validity):
        return f"the {plant.stage} validity map is empty: no SOC bin is validated by every counted hold-out"
    if kind == "box" and plant.validity.get("empty") is True:
        return f"the {plant.stage} validity envelope is empty"
    return None


def predict_envelope(plant: StagePlant, *, socs: Iterable[float], c_rate: float, stop_s: float,
                     temperature_c: float) -> tuple[str, list[str]]:
    """Predicted validity status of a run: (inside | outside | unvalidated, issues).

    Worst case: every group's SOC moves from its initial value by the full request over the
    whole run, at the requested per-cell C-rate and at rest (0 C, after a cutoff)."""
    why = _unvalidated_reason(plant)
    if why:
        return "unvalidated", [why]
    v = plant.validity
    socs = [float(s) for s in socs]
    issues = []
    t_lo, t_hi = v.get("temperature_c") or [-np.inf, np.inf]
    if temperature_c < t_lo - 1e-9 or temperature_c > t_hi + 1e-9:
        issues.append(f"temperature {temperature_c:g} C outside [{t_lo:g}, {t_hi:g}] C")
    drift = c_rate * stop_s / 3600.0
    if validity_kind(v) == "map":
        bins = map_bins(v)
        for s in sorted(set(socs)):
            traj = s + np.linspace(0.0, drift, 41)
            for c in (c_rate, 0.0):
                bad = ~in_map(bins, traj, c)
                if bad.any():
                    k = int(np.argmax(bad))
                    issues.append(f"group from SOC {s:.3f}: {map_violation(bins, float(traj[k]), c)}")
                    break
        return ("outside" if issues else "inside"), issues
    smin, smax = min(socs) + min(0.0, drift), max(socs) + max(0.0, drift)
    s_lo, s_hi = v.get("soc", [0.0, 1.0])
    if smin < s_lo - 1e-9 or smax > s_hi + 1e-9:
        issues.append(f"SOC {smin:.3f}..{smax:.3f} outside [{s_lo:g}, {s_hi:g}]")
    c_lo, c_hi = v.get("current_c_rate", [-np.inf, np.inf])
    if min(c_rate, 0.0) < c_lo - 1e-6 or max(c_rate, 0.0) > c_hi + 1e-6:
        issues.append(f"current {c_rate:+.2f} C outside [{c_lo:+g}, {c_hi:+g}] C")
    return ("outside" if issues else "inside"), issues


def _validity_word(plant: StagePlant) -> str:
    return "validity map" if validity_kind(plant.validity) == "map" else "envelope"


def _envelope_note(plant: StagePlant, pred: tuple[str, list[str]], gated: bool) -> str:
    status, issues = pred
    word = _validity_word(plant)
    if status == "inside":
        return (f"Predicted plant envelope status: inside the {plant.stage} {word}"
                + (", so the outcome bound is judged." if gated else "."))
    if status == "unvalidated":
        head = f"Predicted plant envelope status: unvalidated ({'; '.join(issues)})"
        if gated:
            return head + ", so the plant validity gate makes the outcome bound INCONCLUSIVE (PLANT_UNVALIDATED)."
        return head + "; recorded as run information only, the trip verdicts do not depend on it."
    head = f"Predicted plant envelope status: outside the {plant.stage} {word} ({'; '.join(issues)})"
    if gated:
        return head + ", so the plant validity gate makes the outcome bound INCONCLUSIVE (PLANT_OUT_OF_VALIDITY)."
    return head + "; recorded as run information only, the trip verdicts do not depend on it."


# ----------------------------------------------------------------------------- scenario helpers
def _bound_ids(reqs: list[dict], signal: str) -> list[str]:
    return [r["id"] for r in reqs if r.get("kind") == "outcome" and (r.get("bound") or {}).get("signal") == signal]


def _soc_matrix(ns: int, np_cells: int, groups: list[float]) -> list[list[float]]:
    return [[float(groups[k % len(groups)])] * np_cells for k in range(ns)]


def _v_label(plant: StagePlant, direction: int) -> str:
    """How the notes name the design voltage at t = 0: the loaded voltage on the branch of the request."""
    if not plant.has_hysteresis:
        return "OCV + R0*I" if direction > 0 else "OCV - R0*|I|"
    return "OCV + Mmax + R0*I" if direction > 0 else "OCV - Mmax - R0*|I|"


def _rest_label(plant: StagePlant, direction: int) -> str:
    """How the notes name the rested voltage after the cutoff (the hysteresis state holds at rest)."""
    if not plant.has_hysteresis:
        return "OCV"
    return "OCV + Mmax" if direction > 0 else "OCV - Mmax"


def _hyst_note(plant: StagePlant, h: float) -> str:
    """Notes sentence of a scenario on a stage with hysteresis: the initial state written into the job."""
    word = "charge" if h > 0 else "discharge"
    return (f" Hysteresis ({plant.hyst_model}): every cell starts on the {word} branch, pack.initial_hysteresis_state "
            f"{h:+g} (rested voltage OCV {'+' if h > 0 else '-'} Mmax(SOC), the state a cell {word}d before the run is in; the "
            f"plant file's default is {plant.hyst_initial_state:+g}); the design voltages above are on this branch, which the "
            f"{word} current keeps.")


def _spec(ch: str, variant: str, verifies: list[str], expect: str, pack: dict, stimulus: dict, title: str, notes: str,
          plant: StagePlant, *, direction: Optional[int] = None) -> ScenarioSpec:
    """``direction`` (+1 charge, -1 discharge): the sign of the scenario's current request. On a stage with hysteresis
    the job then starts every cell on that branch (pack.initial_hysteresis_state, as the design assumed); a stage
    without hysteresis gets no such field (the engine would only report it as ignored)."""
    if direction is not None and plant.has_hysteresis:
        h = plant.branch(direction)
        pack = {**pack, "initial_hysteresis_state": int(h)}
        notes = notes + _hyst_note(plant, h)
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


def _finish(plant: StagePlant, d: dict, soc: float, other: float, direction: int) -> dict:
    """Design record for the chosen top / bottom group SOC and the other groups' SOC (voltages on the design's
    hysteresis branch d["h"]; after the cutoff the state holds, so the rested voltage is OCV + h * Mmax)."""
    rec = _rec_thr(d["r"])
    ocv = float(plant.ocv(soc, d["h"]))
    latched = rec is not None and (ocv > rec + MARGIN_V if direction > 0 else ocv < rec - MARGIN_V)
    return {**d, "soc": soc, "other": other, "v0": float(plant.v_load(soc, d["i_cell"], d["h"])),
            "v_other": float(plant.v_load(other, d["i_cell"], d["h"])), "ocv": ocv, "rec": rec, "latched": latched}


MAX_DESIGN_C = 2.0               # voltage-trip designs: the rate is raised in 0.1C steps at most to this


def current_trip_limit(trips: dict, direction: int, pack_ah: float) -> tuple[Optional[float], str]:
    """Largest per-cell C-rate a voltage-trip design (COV / CUV and their outcome scenarios) may draw in ``direction``
    (+1 charge, -1 discharge): below the current trip of that direction (OCC when charging, OCD when discharging) by twice
    its Tier B tolerance, i.e. outside the oracle's ambiguity band. Beyond it that trip would cut the current before the
    voltage condition held for its N ticks, and the scenario's reference trace, which models only the requirements the
    scenario verifies, would mismatch a DUT that trips correctly (a false FAIL). Returns (limit, text naming it), or
    (None, "") when the requirement set has no such trip."""
    ch = "OCC" if direction > 0 else "OCD"
    r = trips.get(ch)
    if r is None:
        return None, ""
    thr = abs(float(r["condition"]["threshold"]["value"]))
    tol = float((r.get("tolerance") or {}).get("threshold_abs_tierB", 0.0) or 0.0)
    lim_a = thr - 2.0 * tol
    return lim_a / pack_ah, (f"the {ch} trip {r['id']} ({'+' if direction > 0 else '-'}{thr:g} A; at most {lim_a:g} A = "
                             f"{lim_a / pack_ah:.3f}C per cell, 2 x its {tol:g} A Tier B tolerance inside it)")


def _rate_top(max_c: Optional[float]) -> float:
    return MAX_DESIGN_C if max_c is None else min(MAX_DESIGN_C, float(max_c))


def _no_soc_reaches(plant: StagePlant, ch: str, thr: float, sign: str, h: float, max_c: Optional[float] = None,
                    limit: str = "") -> str:
    branch = (f" on the {'charge' if h > 0 else 'discharge'} hysteresis branch (h = {h:+g})" if plant.has_hysteresis else "")
    top = _rate_top(max_c)
    rate = (f"<= {top:.3f}C, the highest rate below {limit}" if limit and top < MAX_DESIGN_C
            else f"<= {MAX_DESIGN_C:g}C")
    return f"stage {plant.stage}: no SOC reaches the {ch} threshold {thr} V {sign} {MARGIN_V} V at {rate}{branch}"


def _cov_design(plant: StagePlant, r: dict, c_rate: float, stop_s: float, *, max_c: Optional[float] = None,
                limit: str = "") -> dict:
    """Top-group SOC with OCV + R0*I >= thr + 10 mV at t = 0 (charge hysteresis branch on a stage with hysteresis);
    the rate is raised in 0.1C steps (up to 2C, and never beyond ``max_c``, the per-cell C-rate of the OCC trip less
    its margin: current_trip_limit) if no SOC below 1 - drift reaches it."""
    thr = float(r["condition"]["threshold"]["value"])
    h = plant.branch(+1)
    rate0 = c_rate
    while c_rate <= _rate_top(max_c) + 1e-9:
        i_cell = c_rate * plant.capacity_ah
        s = soc_reaching(plant, i_cell, thr + MARGIN_V, above=True, h=h)
        if s is not None and s + c_rate * stop_s / 3600.0 <= 1.0 - 0.002:
            other = soc_reaching(plant, i_cell, thr - COV_AWAY_V, above=False, decimals=2, h=h)
            other = min(other if other is not None else 0.5, round(s - 0.02, 2))
            d = {"r": r, "thr": thr, "c_rate": round(c_rate, 3), "raised_from": None if c_rate == rate0 else rate0, "i_cell": i_cell,
                 "h": h}
            return _finish(plant, d, s, other, +1)
        c_rate = round(c_rate + 0.1, 3)
    raise ValueError(_no_soc_reaches(plant, "COV", thr, "+", h, max_c, limit))


def _cuv_design(plant: StagePlant, r: dict, c_rate: float, stop_s: float, *, max_c: Optional[float] = None,
                limit: str = "") -> dict:
    """Bottom-group SOC with OCV - R0*|I| <= thr - 10 mV at t = 0 (discharge hysteresis branch on a stage with
    hysteresis), keeping the SOC above the charge drawn during the run (rate raised in 0.1C steps up to 2C otherwise,
    and never beyond ``max_c``, the per-cell C-rate of the OCD trip less its margin: current_trip_limit)."""
    thr = float(r["condition"]["threshold"]["value"])
    h = plant.branch(-1)
    rate0 = c_rate
    while c_rate <= _rate_top(max_c) + 1e-9:
        i_cell = -c_rate * plant.capacity_ah
        s = soc_reaching(plant, i_cell, thr - MARGIN_V, above=False, h=h)
        if s is not None and s - c_rate * stop_s / 3600.0 >= 0.002:
            other = soc_reaching(plant, i_cell, thr + CUV_AWAY_V, above=True, decimals=2, h=h)
            other = max(other if other is not None else 0.5, round(s + 0.02, 2))
            d = {"r": r, "thr": thr, "c_rate": round(c_rate, 3), "raised_from": None if c_rate == rate0 else rate0, "i_cell": i_cell,
                 "h": h}
            return _finish(plant, d, s, other, -1)
        c_rate = round(c_rate + 0.1, 3)
    raise ValueError(_no_soc_reaches(plant, "CUV", thr, "-", h, max_c, limit))


def _raised(d: dict) -> str:
    return f" (raised from {d['raised_from']:g}C: no SOC reached the condition with margin at that rate)" if d["raised_from"] else ""


def _place_in_map(plant: StagePlant, d: dict, direction: int, c_actual: float, stop_s: float) -> Optional[dict]:
    """Move the condition group's SOC (further into the condition) and the other groups' SOC (further
    away from it) until every group's trajectory, at the run's C-rate and at rest, lies in validated
    bins of the map; None when no placement exists."""
    bins = map_bins(plant.validity)
    drift = c_actual * stop_s / 3600.0

    def ok(s: float) -> bool:
        traj = s + np.linspace(0.0, drift, 41)
        return bool(in_map(bins, traj, c_actual).all() and in_map(bins, traj, 0.0).all())

    if direction > 0:
        target = d["thr"] + MARGIN_V
        tops = [round(d["soc"] + k / 1000, 3) for k in range(0, 1001) if d["soc"] + k / 1000 + drift <= 1.0 - 0.002]
        top = next((s for s in tops if plant.v_load(s, d["i_cell"], d["h"]) >= target and ok(s)), None)
        others = [round(d["other"] - k / 100, 2) for k in range(0, 101) if d["other"] - k / 100 >= 0.0]
    else:
        target = d["thr"] - MARGIN_V
        tops = [round(d["soc"] - k / 1000, 3) for k in range(0, 1001) if d["soc"] - k / 1000 + drift >= 0.002]
        top = next((s for s in tops if plant.v_load(s, d["i_cell"], d["h"]) <= target and ok(s)), None)
        others = [round(d["other"] + k / 100, 2) for k in range(0, 101) if d["other"] + k / 100 <= 1.0 - 0.002]
    if top is None:
        return None
    other = next((s for s in others if ok(s)), None)
    if other is None:
        return None
    return _finish(plant, d, top, other, direction)


def _rate_origin(d: dict, nominal: float, reduced_why: str) -> str:
    """Where the design rate comes from: raised (no SOC reached the condition), nominal, or reduced."""
    if d["raised_from"]:
        return f"raised from {d['raised_from']:g}C: no SOC reached the condition with margin at that rate"
    if d["c_rate"] >= nominal - 1e-12:
        return "the nominal rate"
    return f"reduced from the nominal {nominal:g}C {reduced_why}"


def _outcome_design(plant: StagePlant, r: dict, nominal: float, direction: int, stop_s: float, actual_c, *,
                    max_c: Optional[float] = None, limit: str = "") -> tuple[dict, str]:
    """Design of an outcome scenario (COV-SAFE: direction +1, CUV-SAFE: -1) and the text that says
    why this rate was used. ``actual_c(c_signed)`` is the per-cell C-rate of the rounded pack current.
    The text never claims "inside": the predicted status is stated separately by _envelope_note.
    ``max_c`` / ``limit``: the current trip limit of the direction (current_trip_limit), as for the trip design."""
    base = _cov_design if direction > 0 else _cuv_design

    def design(p: StagePlant, rr: dict, rate: float, s: float) -> dict:
        return base(p, rr, rate, s, max_c=max_c, limit=limit)
    word = "charge" if direction > 0 else "discharge"
    kind = validity_kind(plant.validity)
    why_unvalidated = _unvalidated_reason(plant)
    if why_unvalidated:
        rate = nominal
        if plant.operating_window:
            rate, _ = _envelope_rate(plant.operating_window, nominal, direction)
        d = design(plant, r, rate, stop_s)
        origin = _rate_origin(d, nominal, "to the datasheet operating window")
        return d, (f"{d['c_rate']:g}C {word} ({origin}; {why_unvalidated}, so the outcome claim will be INCONCLUSIVE "
                   f"(PLANT_UNVALIDATED))")
    if kind == "box":
        rate, inside = _envelope_rate(plant.validity, nominal, direction)
        d = design(plant, r, rate, stop_s)
        origin = _rate_origin(d, nominal, f"to the {word} limit of the {plant.stage} envelope")
        if not inside:
            origin += f"; the {plant.stage} envelope allows no {word} current"
        elif not d["raised_from"] and d["c_rate"] >= nominal:
            origin += f", within the {word} limit of the {plant.stage} envelope"
        return d, f"{d['c_rate']:g}C {word} ({origin})"
    # v2 map: nominal first, then each bin's limit and lower rates in RATE_STEP_C steps
    bins = map_bins(plant.validity)
    lims = [b["c_rate_hi"] if direction > 0 else -b["c_rate_lo"] for b in bins]
    cands = [nominal]
    for lim in sorted(lims, reverse=True):
        if lim >= MIN_ENVELOPE_C and lim < nominal:
            cands += [_floor3(lim), round(_floor3(lim) - 0.001, 3)]
    k = 1
    while nominal - k * RATE_STEP_C >= MIN_ENVELOPE_C - 1e-9:
        cands.append(round(nominal - k * RATE_STEP_C, 3))
        k += 1
    seen = set()
    for rate in sorted(set(cands), reverse=True):
        try:
            d = design(plant, r, rate, stop_s)
        except ValueError:
            continue
        if d["c_rate"] in seen:
            continue
        seen.add(d["c_rate"])
        placed = _place_in_map(plant, d, direction, actual_c(direction * d["c_rate"]), stop_s)
        if placed is None:
            continue
        moved = placed["soc"] != d["soc"] or placed["other"] != d["other"]
        origin = _rate_origin(d, nominal, f"to fit the {plant.stage} validity map")
        return placed, (f"{d['c_rate']:g}C {word} ({origin}; rate and initial SOCs chosen so that every group stays in "
                        f"validated bins of the {plant.stage} validity map with its C-rate in the bin's range"
                        + (", initial SOCs moved into validated bins" if moved else "") + ")")
    d = design(plant, r, nominal, stop_s)
    return d, (f"{d['c_rate']:g}C {word} ({_rate_origin(d, nominal, '')}; no rate up to {nominal:g}C with initial SOCs "
               f"meeting the design keeps every group in validated bins of the {plant.stage} validity map, so the outcome "
               f"claim will be INCONCLUSIVE (PLANT_OUT_OF_VALIDITY))")


def _demo_rate(plant: StagePlant) -> float:
    """Charge rate of the validity demo: DEMO_CHARGE_C, raised above the largest validated charge rate."""
    v = plant.validity
    kind = validity_kind(v)
    hi = 0.0
    if kind == "map" and not map_is_empty(v):
        hi = max(b["c_rate_hi"] for b in map_bins(v))
    elif kind == "box" and not v.get("empty"):
        hi = float((v.get("current_c_rate") or [0.0, 0.0])[1])
    return DEMO_CHARGE_C if hi < DEMO_CHARGE_C - 0.2 else math.ceil((hi + 0.2) * 10) / 10


def _bin_label(b: dict) -> str:
    """SOC bin as the identification assigns samples: [lo, hi), the last bin closed."""
    return f"[{b['soc_lo']:.1f}, {b['soc_hi']:.1f}" + ("]" if b["soc_hi"] >= 1.0 - 1e-9 else ")")


def _inside_bins(plant: StagePlant) -> list[dict]:
    """Validated bins of the map, nearest SOC 0.5 first (ties: lower SOC first): mid SOC keeps the voltage trips away."""
    return sorted(map_bins(plant.validity),
                  key=lambda b: (round(abs(0.5 * (b["soc_lo"] + b["soc_hi"]) - 0.5), 6), b["soc_lo"]))


def _voltage_clear(plant: StagePlant, trips: dict, socs: Iterable[float], i_cell: float, h: float = 0.0) -> Optional[str]:
    """None when the loaded and the rested voltage (OCV + R0*I and OCV) at every given SOC stay COV_AWAY_V below the
    COV threshold and CUV_AWAY_V above the CUV threshold, so no voltage trip interferes with the current trip; else why not."""
    vs = [float(plant.v_load(s, i, h)) for s in socs for i in (i_cell, 0.0)]
    if "COV" in trips:
        lim = float(trips["COV"]["condition"]["threshold"]["value"]) - COV_AWAY_V
        if max(vs) > lim:
            return f"voltage up to {max(vs):.3f} V, above {lim:.3f} V (COV threshold - {COV_AWAY_V:g} V)"
    if "CUV" in trips:
        lim = float(trips["CUV"]["condition"]["threshold"]["value"]) + CUV_AWAY_V
        if min(vs) < lim:
            return f"voltage down to {min(vs):.3f} V, below {lim:.3f} V (CUV threshold + {CUV_AWAY_V:g} V)"
    return None


def _inside_design(plant: StagePlant, r: dict, direction: int, pack_ah: float, stop_s: float, temperature_c: float,
                   trips: dict) -> tuple[Optional[dict], str]:
    """Positive control of the plant validity gate for the trip requirement ``r`` (OCD: direction -1, OCC: +1).

    Takes the first validated bin (nearest SOC 0.5 first) whose C-rate limit in that direction admits a request
    beyond the trip threshold by more than the Tier-B threshold tolerance (twice it) with the per-cell C-rate at
    least INSIDE_MARGIN_C inside the bin's range. The request is INSIDE_FACTOR x the threshold when that fits,
    else the middle of the admissible window. Every group starts at the bin centre (or, if the SOC change does
    not fit there, so that the SOC trajectory is centred in the bin), INSIDE_SOC_MARGIN inside the SOC edges for
    the whole run; no voltage trip may interfere (_voltage_clear); and predict_envelope must find the whole run
    inside: the request for the whole stop time (worst-case SOC change) and 0 A at every SOC on the way (the
    cutoff after the trip and the rest of each recovery / re-trip cycle; a current between 0 and the request lies
    in the bin's range too, the range being an interval that contains 0). Returns (design, "") or (None, why not)."""
    thr = float(r["condition"]["threshold"]["value"])
    tol = float((r.get("tolerance") or {}).get("threshold_abs_tierB", 0.0) or 0.0)
    word = "discharge" if direction < 0 else "charge"
    h = plant.branch(direction)                                # hysteresis branch of the request (0 without hysteresis)
    lo_mag = direction * thr + 2.0 * tol                       # |request| at least this: beyond the threshold by 2 x tolerance
    need_c = direction * (lo_mag / pack_ah + INSIDE_MARGIN_C)  # signed per-cell C-rate a bin must allow
    short, other = [], []
    for b in _inside_bins(plant):
        lim_c = b["c_rate_lo"] if direction < 0 else b["c_rate_hi"]
        hi_mag = (direction * lim_c - INSIDE_MARGIN_C) * pack_ah   # |request| at most this (C-rate inside the range with margin)
        where = f"bin {_bin_label(b)}"
        if hi_mag < lo_mag:
            short.append((lim_c, where))
            continue
        mag = round(direction * INSIDE_FACTOR * thr, 3)
        factor = lo_mag - 1e-9 <= mag <= hi_mag + 1e-9
        if not factor:
            mag = round(0.5 * (lo_mag + hi_mag), 3)
        i_a = round(direction * mag, 3)
        c = i_a / pack_ah
        i_cell = c * plant.capacity_ah
        drift = c * stop_s / 3600.0
        centre = 0.5 * (b["soc_lo"] + b["soc_hi"])
        soc = next((s for s in (round(centre, 3), round(centre - 0.5 * drift, 3))
                    if min(s, s + drift) >= b["soc_lo"] + INSIDE_SOC_MARGIN - 1e-9
                    and max(s, s + drift) <= b["soc_hi"] - INSIDE_SOC_MARGIN + 1e-9), None)
        if soc is None:
            other.append(f"{where}: the SOC change {drift:+.4f} over {stop_s:g} s does not fit {INSIDE_SOC_MARGIN:g} inside its edges")
            continue
        volt = _voltage_clear(plant, trips, (soc, soc + drift), i_cell, h)
        if volt:
            other.append(f"{where}: {volt}")
            continue
        pred = predict_envelope(plant, socs=[soc], c_rate=c, stop_s=stop_s, temperature_c=temperature_c)
        if pred[0] != "inside":
            other.append(f"{where}: predicted {pred[0]} ({'; '.join(pred[1])})")
            continue
        return {"r": r, "thr": thr, "tol": tol, "i_a": i_a, "c_rate": c, "soc": soc, "bin": b, "factor": factor,
                "pred": pred, "drift": drift, "i_cell": i_cell, "h": h, "v0": float(plant.v_load(soc, i_cell, h))}, ""
    parts = []
    if short:
        best_c, best_where = max(short, key=lambda x: direction * x[0])
        parts.append(f"{len(short)} validated bin(s) allow too little {word} (at most {best_c:+.3f} C per cell, {best_where}; "
                     f"the request needs {need_c:+.3f} C: the threshold plus twice the Tier-B tolerance {tol:g} A, plus "
                     f"{INSIDE_MARGIN_C:g} C to the bin edge)")
    parts += other
    return None, f"{r['id']} ({word} threshold {thr:g} A = {thr / pack_ah:+.3f} C per cell): " + ("; ".join(parts) or "no validated bin")


def _inside_control(plant: StagePlant, trips: dict, bounds: dict, pack_ah: float, stop_s: float,
                    temperature_c: float) -> tuple[Optional[dict], str, str]:
    """The positive-control design: OCD with the min-group-voltage bound(s) first, then OCC with the max-group-voltage
    bound(s). ``bounds``: signal -> outcome requirement ids. Returns (design, "", "") or (None, why none fits for the
    generator log, the same in short for the scenario notes)."""
    v = plant.validity
    if validity_kind(v) != "map" or map_is_empty(v):
        why = _unvalidated_reason(plant) or f"the {plant.stage} validity is a v1 box, not a v2 map"
        return None, f"no positive control of the plant validity gate: {why}", why
    reasons = []
    for ch, direction, signal in (("OCD", -1, "min_group_voltage_v"), ("OCC", +1, "max_group_voltage_v")):
        if ch not in trips:
            reasons.append(f"no applicable {ch} trip requirement")
            continue
        if not bounds.get(signal):
            reasons.append(f"no outcome requirement bounding {signal}")
            continue
        d, why = _inside_design(plant, trips[ch], direction, pack_ah, stop_s, temperature_c, trips)
        if d:
            return ({**d, "ch": ch, "direction": direction, "signal": signal, "bounds": list(bounds[signal]),
                     "not_used": list(reasons)}, "", "")
        reasons.append(why)
    return (None, (f"no positive control of the plant validity gate: no OCD or OCC trip fits in a validated bin of the "
                   f"{plant.stage} validity map (" + "; ".join(reasons) + ")"),
            f"no OCD or OCC trip current fits in a validated bin of the {plant.stage} validity map; the generator log lists why")


def _inside_spec(plant: StagePlant, ctrl: dict, pack_base: dict, stage_txt: str, outcome_reqs: dict) -> ScenarioSpec:
    """Scenario of the positive control designed by _inside_control: expect and stop time as SCN-CL-<ch>-STEP-01."""
    assert ctrl["pred"][0] == "inside", ctrl["pred"]      # designs are accepted only when the whole run is predicted inside
    ch, r, b, direction = ctrl["ch"], ctrl["r"], ctrl["bin"], ctrl["direction"]
    word = "discharge" if direction < 0 else "charge"
    bound_ch = "CUV" if ctrl["signal"] == "min_group_voltage_v" else "COV"
    pct = (ctrl["i_a"] / ctrl["thr"] - 1.0) * 100.0
    v_txt = _v_label(plant, direction)
    bound_txt = []
    for rid in ctrl["bounds"]:
        bd = (outcome_reqs.get(rid) or {}).get("bound") or {}
        try:
            bound_txt.append(f"{rid}: {bd['signal']} {bd['operator']} {float(bd['value']):g} V, "
                             f"{abs(ctrl['v0'] - float(bd['value'])):.2f} V from it")
        except (KeyError, TypeError, ValueError):
            bound_txt.append(rid)
    origin = (f"{INSIDE_FACTOR:g} x the threshold" if ctrl["factor"]
              else "the middle of the window between the threshold plus twice the tolerance and the bin's limit")
    notes = (f"{stage_txt}. This is a positive control of the plant validity gate: it shows an outcome claim being judged when "
             f"the run stays inside the validated map (the gate's inside path). Every group starts at SOC {ctrl['soc']:.3f} in "
             f"the validated bin {_bin_label(b)} of the {plant.stage} map ({b['c_rate_lo']:+.3f}..{b['c_rate_hi']:+.3f} C per cell; "
             f"counted hold-outs {', '.join(b['holdouts']) or 'n/a'}); over the {STEP_STOP_S:g} s run the SOC changes by at most "
             f"{ctrl['drift']:+.4f}, so it stays at least {INSIDE_SOC_MARGIN:g} SOC inside the bin's edges. The {word} request "
             f"{ctrl['i_a']:g} A ({origin}) is {abs(ctrl['i_a'] - ctrl['thr']):.3f} A ({abs(pct):.1f} %) beyond the {ch} threshold "
             f"{ctrl['thr']:g} A, more than the Tier-B threshold tolerance {ctrl['tol']:g} A, at {ctrl['c_rate']:+.3f} C per cell, "
             f"inside the bin's C-rate range; after the trip the FETs cut the current to 0 A, which is inside the range too (it "
             f"includes 0). Expect and stop time are those of SCN-CL-{ch}-STEP-01, so the trip, cutoff, recovery and re-trip "
             f"cycles and the trip checks are judged as there. At SOC {b['soc_lo']:.1f}..{b['soc_hi']:.1f} the {bound_ch} bound is "
             f"far away ({v_txt} = {ctrl['v0']:.3f} V at t = 0; {'; '.join(bound_txt)}), so a PASS here is not evidence about "
             f"the bound near the voltage limits. " + _envelope_note(plant, ctrl["pred"], gated=True))
    return _spec(ch, "VALIDITY-INSIDE", [r["id"]] + list(ctrl["bounds"]), "trip",
                 {**pack_base, "initial_soc": ctrl["soc"]},
                 {"mode": "plant", "stop_time_s": STEP_STOP_S, "request": {"t": [0.0], "i_a": [ctrl["i_a"]]}},
                 f"closed loop: positive control of the plant validity gate, {word} {abs(pct):.0f} % beyond the {ch} threshold "
                 f"inside the validated SOC bin {_bin_label(b)} of {plant.stage}; the {bound_ch} outcome bound is judged",
                 notes, plant, direction=direction)


# ----------------------------------------------------------------------------- generator
def generate_closed_loop(reqs: Iterable[dict], *, ns: int = 3, np_cells: int = 4, temperature_c: float = 25.0,
                         cell_stage: Optional[str] = None, seed: int = 1, plant_dir: Optional[Path] = None,
                         log: Optional[list] = None) -> list[ScenarioSpec]:
    """cell_stage None = the shipped stage (default_stage). ``log`` (a list) receives generator messages, e.g. whether
    the positive control of the plant validity gate was generated and, if not, why."""
    reqs = list(reqs)
    cell_stage = (cell_stage or default_stage(plant_dir)).upper()
    trips = {}
    for r in reqs:
        if r.get("kind") == "trip" and r["channel"] not in trips:
            trips[r["channel"]] = r
    plant = load_stage_plant(cell_stage, plant_dir=plant_dir, temperature_c=temperature_c)
    cap = plant.capacity_ah
    stage_txt = f"Stage {plant.stage} ({plant.source}, {cap:.3f} Ah per cell, Np = {np_cells})"
    pack_base = {"ns": ns, "np": np_cells, "cell_stage": cell_stage, "temperature_c": temperature_c,
                 "deviation": dict(DEVIATION_ZERO)}
    amps = lambda c_rate: round(c_rate * cap * np_cells, 3)
    c_of = lambda i_a: i_a / (cap * np_cells)                 # per-cell C-rate of a pack current
    actual_c = lambda c_rate: c_of(amps(c_rate))              # per-cell C-rate after rounding the pack current
    predict = lambda socs, i_a, stop: predict_envelope(plant, socs=socs, c_rate=c_of(i_a), stop_s=stop, temperature_c=temperature_c)
    out: list[ScenarioSpec] = []
    cov_bounds, cuv_bounds = _bound_ids(reqs, "max_group_voltage_v"), _bound_ids(reqs, "min_group_voltage_v")

    # voltage-trip designs (COV, CUV): never beyond the current trip of their direction (current_trip_limit). A channel whose
    # condition no SOC reaches at t = 0 below that limit gets no scenario (its trip would be cut short by the current trip
    # and the reference trace would fail a correct DUT); the log says why, after the positive control line.
    chg_c, chg_lim = current_trip_limit(trips, +1, cap * np_cells)
    dis_c, dis_lim = current_trip_limit(trips, -1, cap * np_cells)
    designs: dict = {}
    left_out: list[str] = []
    for ch, design, rate0, stop_ch, lim_c, lim_txt, bounds in (
            ("COV", _cov_design, TRIP_CHARGE_C, 12.0, chg_c, chg_lim, cov_bounds),
            ("CUV", _cuv_design, TRIP_DISCHARGE_C, 10.0, dis_c, dis_lim, cuv_bounds)):
        if ch not in trips:
            continue
        try:
            designs[ch] = design(plant, trips[ch], rate0, stop_ch, max_c=lim_c, limit=lim_txt)
        except ValueError as e:
            left_out.append(f"no {ch} scenarios ({', '.join([trips[ch]['id']] + list(bounds))} not covered by the closed loop on "
                            f"{plant.stage}): {e}")

    if "COV" in designs:
        r = trips["COV"]
        stop = 12.0
        d = designs["COV"]
        expect = "trip_latched" if d["latched"] else "trip"
        latch_txt = (f"after the cutoff the top group relaxes to {_rest_label(plant, +1)} {d['ocv']:.4f} V, above the "
                     f"{d['rec']:g} V recovery level (latched by design)" if d["latched"] else
                     "after the cutoff the top group relaxes below the recovery level, so the channel recovers and re-trips")
        i_a = amps(d["c_rate"])
        out.append(_spec("COV", "CHARGE", [r["id"]], expect,
                         {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [d["soc"]] + [d["other"]] * (ns - 1))},
                         {"mode": "plant", "stop_time_s": stop, "request": {"t": [0.0], "i_a": [i_a]}},
                         f"closed loop: top group above the COV threshold while charging at {d['c_rate']:g}C, charge FET cut",
                         f"{stage_txt}. The top group starts at SOC {d['soc']:.3f}: {_v_label(plant, +1)} = {d['v0']:.4f} V at t = 0 "
                         f"(>= {d['thr']:g} V + {MARGIN_V * 1000:.0f} mV) at {d['c_rate']:g}C{_raised(d)}; the other groups at SOC "
                         f"{d['other']:.2f} ({d['v_other']:.3f} V); {latch_txt}. Verifies the trip requirement only (DUT behaviour); "
                         f"the outcome bound is verified by SCN-CL-COV-SAFE-01. "
                         + _envelope_note(plant, predict([d["soc"], d["other"]], i_a, stop), gated=False), plant, direction=+1))

        spread = load_spread(plant_dir)
        rng = np.random.default_rng(seed)
        draw = lambda sigma: np.round(rng.normal(0.0, sigma, (ns, np_cells)), 2).tolist()
        cap_dev, r0_dev = draw(spread["capacity_pct_std"]), draw(spread["r0_pct_std"])
        rc_dev, tau_dev = draw(spread["rc_pct_std"]), draw(spread["tau_pct_std"])
        i_cell = d["c_rate"] * cap
        lower = []
        for k in range(1, ns):
            s_k = soc_reaching(plant, i_cell, d["thr"] - 0.03 * k, above=False, h=d["h"])
            lower.append(min(s_k if s_k is not None else 0.5, round(d["soc"] - 0.005 * k, 3)))
        groups = [d["soc"]] + lower
        rc_txt = (f"; the RC deviations apply to every RC pair of the stage (n_rc = {plant.n_rc})" if plant.n_rc
                  else "; the stage has no RC pair, so the RC and tau deviations have no effect")
        out.append(_spec("COV", "NSNP-SPREAD", [r["id"]], expect,
                         {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, groups),
                          "deviation": {"capacity_pct": cap_dev, "r0_pct": r0_dev, "ocv_pct": 0, "rc_pct": rc_dev, "tau_pct": tau_dev}},
                         {"mode": "plant", "stop_time_s": stop, "request": {"t": [0.0], "i_a": [i_a]}},
                         f"closed loop: measured cell-to-cell spread (capacity {spread['capacity_pct_std']:.2g} %, R0 "
                         f"{spread['r0_pct_std']:.3g} %, RC {spread['rc_pct_std']:.3g} %, tau {spread['tau_pct_std']:.3g} % sigma) "
                         f"and unequal group SOC; COV trips on the highest group only",
                         f"{stage_txt}. Selectivity of the max-group measurement: group SOCs "
                         f"{', '.join(f'{g:.3f}' for g in groups)} (top group as in SCN-CL-COV-CHARGE-01, the others 30 mV "
                         f"per step below the threshold at t = 0); the per-group plant log shows which group crossed it. "
                         f"Per-cell deviations of capacity, R0, RC resistance (rc_pct) and RC time constant (tau_pct) drawn in that "
                         f"order with seed {seed} from the measured spread{rc_txt}: {spread['source']}. "
                         + _envelope_note(plant, predict(groups, i_a, stop), gated=False), plant, direction=+1))

        if cov_bounds:
            ds, why = _outcome_design(plant, r, NOMINAL_CHARGE_C, +1, stop, actual_c, max_c=chg_c, limit=chg_lim)
            i_s = amps(ds["c_rate"])
            out.append(_spec("COV", "SAFE", list(cov_bounds), "bound_holds",
                             {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [ds["soc"]] + [ds["other"]] * (ns - 1))},
                             {"mode": "plant", "stop_time_s": stop, "request": {"t": [0.0], "i_a": [i_s]}},
                             "closed loop: charging with the top group above the COV threshold; the max group voltage must stay "
                             "within the outcome bound (system-level claim, plant-dependent)",
                             f"{stage_txt}. Outcome claim on the continuous plant log at {why}: the top group starts at "
                             f"SOC {ds['soc']:.3f} ({_v_label(plant, +1)} = {ds['v0']:.4f} V at t = 0), the others at {ds['other']:.2f}; "
                             f"the COV trip and the actuator must keep the group voltage within the bound. "
                             + _envelope_note(plant, predict([ds["soc"], ds["other"]], i_s, stop), gated=True), plant, direction=+1))

    if "CUV" in designs:
        r = trips["CUV"]
        stop = 10.0
        d = designs["CUV"]
        expect = "trip_latched" if d["latched"] else "trip"
        latch_txt = (f"after the cutoff the bottom group relaxes to {_rest_label(plant, -1)} {d['ocv']:.4f} V, below the "
                     f"{d['rec']:g} V recovery level (latched by design)" if d["latched"] else
                     "after the cutoff the bottom group relaxes above the recovery level, so the channel recovers and re-trips")
        i_a = amps(-d["c_rate"])
        out.append(_spec("CUV", "DISCHARGE", [r["id"]], expect,
                         {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [d["soc"]] + [d["other"]] * (ns - 1))},
                         {"mode": "plant", "stop_time_s": stop, "request": {"t": [0.0], "i_a": [i_a]}},
                         f"closed loop: lowest group below the CUV threshold while discharging at {d['c_rate']:g}C, discharge FET cut",
                         f"{stage_txt}. The bottom group starts at SOC {d['soc']:.3f}: {_v_label(plant, -1)} = {d['v0']:.4f} V at t = 0 "
                         f"(<= {d['thr']:g} V - {MARGIN_V * 1000:.0f} mV) at {d['c_rate']:g}C{_raised(d)}; the other groups at SOC "
                         f"{d['other']:.2f} ({d['v_other']:.3f} V); {latch_txt}. Verifies the trip requirement only (DUT behaviour); "
                         f"the outcome bound is verified by SCN-CL-CUV-SAFE-01. "
                         + _envelope_note(plant, predict([d["soc"], d["other"]], i_a, stop), gated=False), plant, direction=-1))
        if cuv_bounds:
            ds, why = _outcome_design(plant, r, NOMINAL_DISCHARGE_C, -1, stop, actual_c, max_c=dis_c, limit=dis_lim)
            i_s = amps(-ds["c_rate"])
            out.append(_spec("CUV", "SAFE", list(cuv_bounds), "bound_holds",
                             {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [ds["soc"]] + [ds["other"]] * (ns - 1))},
                             {"mode": "plant", "stop_time_s": stop, "request": {"t": [0.0], "i_a": [i_s]}},
                             "closed loop: discharging with the bottom group below the CUV threshold; the min group voltage must "
                             "stay within the outcome bound (system-level claim, plant-dependent)",
                             f"{stage_txt}. Outcome claim on the continuous plant log at {why}: the bottom group starts "
                             f"at SOC {ds['soc']:.3f} ({_v_label(plant, -1)} = {ds['v0']:.4f} V at t = 0), the others at {ds['other']:.2f}; "
                             f"the CUV trip and the actuator must keep the group voltage within the bound. "
                             + _envelope_note(plant, predict([ds["soc"], ds["other"]], i_s, stop), gated=True), plant, direction=-1))

    # positive control of the plant validity gate: an outcome claim judged inside a validated bin (needs a non-empty v2 map);
    # designed here so that the validity demo can name it, appended after OCD-STEP
    ctrl, why_not, why_not_short = _inside_control(plant, trips, {"min_group_voltage_v": cuv_bounds, "max_group_voltage_v": cov_bounds},
                                                   cap * np_cells, STEP_STOP_S, temperature_c)
    ctrl_id = f"SCN-CL-{ctrl['ch']}-VALIDITY-INSIDE-01" if ctrl else None
    if "OCC" in trips:
        r = trips["OCC"]
        thr = float(r["condition"]["threshold"]["value"])
        i_a = round(1.05 * thr, 3)
        out.append(_spec("OCC", "STEP", [r["id"]], "trip",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": STEP_STOP_S, "request": {"t": [0.0], "i_a": [i_a]}},
                         "closed loop: charge current 5 % above the OCC threshold, trip, cutoff, recovery and resume cycles",
                         f"{stage_txt}. After the cutoff the current is zero, which satisfies the recovery condition; the pending "
                         "request then flows again and the loop re-trips (trip/recover cycles, followed by the reference trace). "
                         + _envelope_note(plant, predict([0.5], i_a, STEP_STOP_S), gated=False), plant, direction=+1))
    if cov_bounds:
        occ = [trips["OCC"]["id"]] if "OCC" in trips else []
        demo_c = _demo_rate(plant)
        i_a = amps(demo_c)
        partner = (f" The gate's inside path is shown by the positive control {ctrl_id}." if ctrl_id else
                   f" No positive control of the gate's inside path was generated ({why_not_short}).")
        out.append(_spec("OCC", "VALIDITY-DEMO", occ + list(cov_bounds), "out_of_validity",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 6.0, "request": {"t": [0.0], "i_a": [i_a]}},
                         f"closed loop: {demo_c:g}C charge request, outside the plant's validated current range; the "
                         "outcome bound is INCONCLUSIVE by design",
                         f"{stage_txt}. Demonstrates the dependency-aware plant validity gate: the DUT-behaviour checks"
                         + (" of the OCC trip" if occ else "") + " are judged on the logged DUT inputs and keep their verdicts, "
                         f"while the plant-dependent outcome bound ({', '.join(cov_bounds)}) is INCONCLUSIVE "
                         f"(PLANT_OUT_OF_VALIDITY) because the cell parameters are not validated for a {demo_c:g}C charge. "
                         + _envelope_note(plant, predict([0.5], i_a, 6.0), gated=True) + partner, plant, direction=+1))
    if "OCD" in trips:
        r = trips["OCD"]
        thr = float(r["condition"]["threshold"]["value"])
        i_a = round(1.15 * thr, 3)
        out.append(_spec("OCD", "STEP", [r["id"]], "trip",
                         {**pack_base, "initial_soc": 0.6},
                         {"mode": "plant", "stop_time_s": STEP_STOP_S, "request": {"t": [0.0], "i_a": [i_a]}},
                         "closed loop: discharge current 15 % beyond the OCD threshold, trip, cutoff, recovery and resume cycles",
                         f"{stage_txt}. Same cycle as the OCC case in the discharge direction. "
                         + _envelope_note(plant, predict([0.6], i_a, STEP_STOP_S), gated=False), plant, direction=-1))
    if ctrl:
        out.append(_inside_spec(plant, ctrl, pack_base, stage_txt, {r["id"]: r for r in reqs if r.get("kind") == "outcome"}))
        assert out[-1].id == ctrl_id, (out[-1].id, ctrl_id)
        if log is not None:
            log.append(f"positive control of the plant validity gate: {ctrl_id} ({ctrl['i_a']:g} A = {ctrl['c_rate']:+.3f} C per cell, "
                       f"every group from SOC {ctrl['soc']:.3f} in bin {_bin_label(ctrl['bin'])} of {plant.stage}; whole run "
                       f"predicted inside)" + (f"; not used: {'; '.join(ctrl['not_used'])}" if ctrl["not_used"] else ""))
    elif log is not None:
        log.append(why_not)
    if log is not None:
        log.extend(left_out)
    if "OT" in trips:
        r = trips["OT"]
        thr = float(r["condition"]["threshold"]["value"])
        i_a = amps(0.3)
        out.append(_spec("OT", "RAMP", [r["id"]], "trip_latched",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 16.0, "request": {"t": [0.0], "i_a": [i_a]},
                          "temperature": {"t": [0.0, 2.0, 4.0, 6.0, 8.0], "c": [temperature_c, thr - 20, thr - 10, thr + 0.5, thr + 5.0]}},
                         "closed loop: temperature sensor ramps through the OT threshold while charging at 0.3C; both FETs cut",
                         f"{stage_txt}. The temperature profile is what the DUT sees (the plant stays at the pack temperature); OT "
                         "must trip N ticks after the step above the threshold and inhibit both directions; it stays latched. "
                         + _envelope_note(plant, predict([0.5], i_a, 16.0), gated=False), plant, direction=+1))
    if "UT" in trips:
        r = trips["UT"]
        thr = float(r["condition"]["threshold"]["value"])
        i_a = amps(-0.5)
        out.append(_spec("UT", "RAMP", [r["id"]], "trip_latched",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 16.0, "request": {"t": [0.0], "i_a": [i_a]},
                          "temperature": {"t": [0.0, 2.0, 4.0, 6.0, 8.0], "c": [temperature_c, thr + 20, thr + 10, thr - 0.5, thr - 5.0]}},
                         "closed loop: temperature sensor ramps below the UT threshold while discharging at 0.5C; both FETs cut",
                         f"{stage_txt}. Mirror of the OT case in the cold direction. "
                         + _envelope_note(plant, predict([0.5], i_a, 16.0), gated=False), plant, direction=-1))
    seen = set()
    for s in out:
        assert s.id not in seen, f"duplicate id {s.id}"
        seen.add(s.id)
    return out
