"""Closed-loop (Tier B) scenario generator.

Derives demo-grade closed-loop scenarios from the applicable trip requirements and a pack
description: one per protection channel plus a pack-spread (selectivity) case and a
plant-validity demonstration. Currents are expressed as C-rates of the nominal M50T cell
(5.0 Ah) times Np so that the request sits inside the declared plant validity window
except for the validity demo, which deliberately leaves it (expected INCONCLUSIVE).

The temperature *profile* is what the DUT's sensor sees; the plant stays at the fixed
pack temperature (no thermal model, decision 2).
"""

from __future__ import annotations

from typing import Iterable

import numpy as np

from bms_core.scenarios import ScenarioSpec

CELL_AH = 5.0          # M50T nominal capacity for the C-rate -> current conversion
GEN_VERSION = "0.1.0"


def _bound_ids(reqs: list[dict], signal: str) -> list[str]:
    return [r["id"] for r in reqs if r.get("kind") == "outcome" and (r.get("bound") or {}).get("signal") == signal]


def _soc_matrix(ns: int, np_cells: int, groups: list[float]) -> list[list[float]]:
    return [[float(groups[k % len(groups)])] * np_cells for k in range(ns)]


def _spec(ch: str, variant: str, verifies: list[str], expect: str, pack: dict, stimulus: dict, title: str, notes: str) -> ScenarioSpec:
    return ScenarioSpec(id=f"SCN-CL-{ch}-{variant}-01", tier="B", verifies=verifies, expect=expect, title=title,
                        pack=pack, stimulus=stimulus, notes=notes,
                        generator={"family": "CL", "variant": f"{ch}-{variant}", "seed": 0, "generator_version": GEN_VERSION})


def generate_closed_loop(reqs: Iterable[dict], *, ns: int = 3, np_cells: int = 4, temperature_c: float = 25.0,
                         cell_stage: str = "S0", seed: int = 1) -> list[ScenarioSpec]:
    reqs = list(reqs)
    trips = {}
    for r in reqs:
        if r.get("kind") == "trip" and r["channel"] not in trips:
            trips[r["channel"]] = r
    pack_base = {"ns": ns, "np": np_cells, "cell_stage": cell_stage, "temperature_c": temperature_c,
                 "deviation": {"capacity_pct": 0, "r0_pct": 0, "ocv_pct": 0}}
    amps = lambda c_rate: round(c_rate * CELL_AH * np_cells, 3)
    out: list[ScenarioSpec] = []

    if "COV" in trips:
        r = trips["COV"]
        out.append(_spec("COV", "CHARGE", [r["id"]] + _bound_ids(reqs, "max_group_voltage_v"), "trip_latched",
                         {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [0.99] + [0.93] * (ns - 1))},
                         {"mode": "plant", "stop_time_s": 12.0, "request": {"t": [0.0], "i_a": [amps(0.4)]}},
                         "closed loop: top group above the COV threshold while charging at 0.4C, charge FET cut",
                         "The top group starts near full so OCV + R0*I exceeds the COV threshold from t=0; after the "
                         "cutoff the voltage stays above the recovery level (latched by design)."))
        rng = np.random.default_rng(seed)
        cap = np.round(rng.normal(0.0, 1.0, (ns, np_cells)), 2).tolist()
        r0 = np.round(rng.normal(0.0, 2.0, (ns, np_cells)), 2).tolist()
        out.append(_spec("COV", "NSNP-SPREAD", [r["id"]], "trip_latched",
                         {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [0.985, 0.975, 0.965]),
                          "deviation": {"capacity_pct": cap, "r0_pct": r0, "ocv_pct": 0}},
                         {"mode": "plant", "stop_time_s": 12.0, "request": {"t": [0.0], "i_a": [amps(0.4)]}},
                         "closed loop: cell-to-cell spread (capacity 1 %, R0 2 % sigma) and unequal group SOC; COV trips on the highest group only",
                         "Selectivity of the max-group measurement: the per-group plant log shows which group crossed the threshold."))
    if "CUV" in trips:
        r = trips["CUV"]
        out.append(_spec("CUV", "DISCHARGE", [r["id"]] + _bound_ids(reqs, "min_group_voltage_v"), "trip_latched",
                         {**pack_base, "initial_soc": _soc_matrix(ns, np_cells, [0.02] + [0.12] * (ns - 1))},
                         {"mode": "plant", "stop_time_s": 10.0, "request": {"t": [0.0], "i_a": [amps(-1.0)]}},
                         "closed loop: lowest group below the CUV threshold while discharging at 1C, discharge FET cut",
                         "The lowest group starts nearly empty; the ohmic drop at 1C pulls it below the threshold until the cutoff."))
    if "OCC" in trips:
        r = trips["OCC"]
        thr = float(r["condition"]["threshold"]["value"])
        out.append(_spec("OCC", "STEP", [r["id"]], "trip",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 10.0, "request": {"t": [0.0], "i_a": [round(1.05 * thr, 3)]}},
                         "closed loop: charge current 5 % above the OCC threshold, trip, cutoff, recovery and resume cycles",
                         "After the cutoff the current is zero, which satisfies the recovery condition; the pending request then "
                         "flows again and the loop re-trips (trip/recover cycles, followed by the reference trace)."))
        out.append(_spec("OCC", "VALIDITY-DEMO", [r["id"]], "out_of_validity",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 6.0, "request": {"t": [0.0], "i_a": [amps(1.0)]}},
                         "closed loop: 1C charge request, outside the plant's validated current window -> INCONCLUSIVE by design",
                         "Demonstrates the plant validity gate: the DUT trips OCC correctly, but the verdict is INCONCLUSIVE "
                         "(PLANT_OUT_OF_VALIDITY) because the cell parameters are not validated for a 1C charge."))
    if "OCD" in trips:
        r = trips["OCD"]
        thr = float(r["condition"]["threshold"]["value"])
        out.append(_spec("OCD", "STEP", [r["id"]], "trip",
                         {**pack_base, "initial_soc": 0.6},
                         {"mode": "plant", "stop_time_s": 10.0, "request": {"t": [0.0], "i_a": [round(1.15 * thr, 3)]}},
                         "closed loop: discharge current 15 % beyond the OCD threshold, trip, cutoff, recovery and resume cycles",
                         "Same cycle as the OCC case in the discharge direction."))
    if "OT" in trips:
        r = trips["OT"]
        thr = float(r["condition"]["threshold"]["value"])
        out.append(_spec("OT", "RAMP", [r["id"]], "trip_latched",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 16.0, "request": {"t": [0.0], "i_a": [amps(0.3)]},
                          "temperature": {"t": [0.0, 2.0, 4.0, 6.0, 8.0], "c": [temperature_c, thr - 20, thr - 10, thr + 0.5, thr + 5.0]}},
                         "closed loop: temperature sensor ramps through the OT threshold while charging; both FETs cut",
                         "The temperature profile is what the DUT sees (the plant stays at the pack temperature); OT must trip "
                         "N ticks after the step above the threshold and inhibit both directions; it stays latched."))
    if "UT" in trips:
        r = trips["UT"]
        thr = float(r["condition"]["threshold"]["value"])
        out.append(_spec("UT", "RAMP", [r["id"]], "trip_latched",
                         {**pack_base, "initial_soc": 0.5},
                         {"mode": "plant", "stop_time_s": 16.0, "request": {"t": [0.0], "i_a": [amps(-0.5)]},
                          "temperature": {"t": [0.0, 2.0, 4.0, 6.0, 8.0], "c": [temperature_c, thr + 20, thr + 10, thr - 0.5, thr - 5.0]}},
                         "closed loop: temperature sensor ramps below the UT threshold while discharging; both FETs cut",
                         "Mirror of the OT case in the cold direction."))
    seen = set()
    for s in out:
        assert s.id not in seen, f"duplicate id {s.id}"
        seen.add(s.id)
    return out
