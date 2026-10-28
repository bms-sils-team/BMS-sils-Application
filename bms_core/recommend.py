"""Recommended protection thresholds for the LG INR21700-M50T, derived from the
product specification with explicit, recorded margins.

Every value returned carries its source (document + page), the derivation formula
and the assumptions used, and is marked ``status: assumed`` until a human approves
it in the requirement set. The UI applies these only to fields the user left empty.

Reference: references/M50T_SPEC_REFERENCE.md (LRB-PS-CY18.2Wh-M50T Rev.0, 2018-07-16).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

SPEC_DOC = "LG Chem INR21700 M50T Product Specification Rev.0 (2018-07-16)"

# --- cell-level operating limits (spec pages 4-5) ---------------------------------
MAX_CHARGE_VOLTAGE_V = 4.20          # p.4 "Maximum charge voltage"
OV_PROTECTION_REFERENCE_V = 4.25     # p.4 "Over-voltage protection reference" (outcome bound, not a trip level)
MIN_DISCHARGE_VOLTAGE_V = 2.50       # p.4-5 "Minimum discharge voltage"
UV_PROTECTION_REFERENCE_V = 2.00     # p.5 "Under-voltage protection reference" (outcome bound)

# Continuous current limits by cell temperature region, single cell (spec p.4-5)
CHARGE_LIMITS_A = [   # (t_min_c, t_max_c, amps, label)
    (0.0, 25.0, 1.455, "0.3C"),
    (25.0, 45.0, 3.395, "0.7C"),
]
DISCHARGE_LIMITS_A = [
    (-20.0, 10.0, 2.425, "0.5C"),
    (10.0, 25.0, 14.550, "3.0C"),
    (25.0, 55.0, 7.275, "1.5C"),
]

# --- team assumptions (NOT in the datasheet; must be approved) ---------------------
DEFAULT_HYSTERESIS_V = {"COV": 0.10, "CUV": 0.20}
DEFAULT_RECOVERY_CURRENT_A = 1.0
DEFAULT_SHARING_FACTOR = 0.90        # equal-sharing derating for Np parallel cells
DEFAULT_TEMPERATURE_HYSTERESIS_C = 5.0
DEFAULT_QUALIFICATION_S = {"COV": 5.0, "CUV": 5.0, "OCC": 2.0, "OCD": 2.0, "OT": 5.0, "UT": 5.0}
DEFAULT_RECOVERY_S = {"COV": 2.0, "CUV": 2.0, "OCC": 1.0, "OCD": 1.0, "OT": 5.0, "UT": 5.0}
# Boundary rule: a temperature exactly on a region edge belongs to the UPPER region
# (e.g. 25 C -> 25-45 C charge, 25-55 C discharge). This removes the spec's ambiguity.
BOUNDARY_RULE = "temperature on a region boundary belongs to the upper region"


@dataclass
class Recommendation:
    channel: str
    trip: float
    recovery: float
    unit: str
    qualification_s: float
    recovery_s: float
    source: dict
    derivation: str
    assumptions: list = field(default_factory=list)
    status: str = "assumed"

    def to_requirement_fields(self) -> dict:
        """Fields in the shape of the requirement-set schema (threshold objects)."""
        return {
            "condition_threshold": {"value": self.trip, "unit": self.unit, "source": self.source,
                                    "derivation": self.derivation, "assumptions": list(self.assumptions)},
            "recovery_threshold": {"value": self.recovery, "unit": self.unit, "source": self.source,
                                   "derivation": f"trip {'-' if self.channel in ('COV','OT') else '+'} hysteresis",
                                   "assumptions": list(self.assumptions)},
            "qualification": {"time_s": self.qualification_s, "basis": "assumed"},
            "recovery_time_s": self.recovery_s,
            "status": self.status,
        }


def _region(limits, temperature_c: float):
    """Pick the (t_min, t_max, amps, label) region for a temperature using BOUNDARY_RULE."""
    chosen = None
    for t_min, t_max, amps, label in limits:
        if t_min <= temperature_c <= t_max:
            chosen = (t_min, t_max, amps, label)  # keep iterating: a later (upper) region wins on a boundary
    return chosen


def recommend(
    channel: str,
    *,
    temperature_c: float = 25.0,
    np_cells: int = 4,
    hysteresis_v: Optional[float] = None,
    sharing_factor: float = DEFAULT_SHARING_FACTOR,
) -> Recommendation:
    """Return the recommended trip/recovery pair for one channel.

    Raises ValueError when the temperature lies outside every spec region for that
    direction; the caller should then report INCONCLUSIVE rather than guess.
    """
    ch = channel.upper()
    if ch == "COV":
        h = DEFAULT_HYSTERESIS_V["COV"] if hysteresis_v is None else hysteresis_v
        return Recommendation(
            ch, MAX_CHARGE_VOLTAGE_V, round(MAX_CHARGE_VOLTAGE_V - h, 6), "V",
            DEFAULT_QUALIFICATION_S[ch], DEFAULT_RECOVERY_S[ch],
            {"doc": SPEC_DOC, "page": 4, "item": "Maximum charge voltage"},
            "used directly (operating limit); 4.25 V protection reference is tracked as REQ-COV-SAFE-01",
            ["A-COV-1: no sensor-error or overshoot margin applied", f"A-COV-2: hysteresis {h} V (team value)",
             f"A-DLY: qualification {DEFAULT_QUALIFICATION_S[ch]} s / recovery {DEFAULT_RECOVERY_S[ch]} s are team assumptions"])
    if ch == "CUV":
        h = DEFAULT_HYSTERESIS_V["CUV"] if hysteresis_v is None else hysteresis_v
        return Recommendation(
            ch, MIN_DISCHARGE_VOLTAGE_V, round(MIN_DISCHARGE_VOLTAGE_V + h, 6), "V",
            DEFAULT_QUALIFICATION_S[ch], DEFAULT_RECOVERY_S[ch],
            {"doc": SPEC_DOC, "page": 5, "item": "Minimum discharge voltage"},
            "used directly (operating limit); 2.00 V protection reference is tracked as REQ-CUV-SAFE-01",
            ["A-CUV-1: no sensor-error margin applied", f"A-CUV-2: hysteresis {h} V (team value)",
             f"A-DLY: qualification {DEFAULT_QUALIFICATION_S[ch]} s / recovery {DEFAULT_RECOVERY_S[ch]} s are team assumptions"])
    if ch in ("OCC", "OCD"):
        limits = CHARGE_LIMITS_A if ch == "OCC" else DISCHARGE_LIMITS_A
        reg = _region(limits, temperature_c)
        if reg is None:
            raise ValueError(f"{ch}: temperature {temperature_c} C is outside the spec regions {limits}")
        t_min, t_max, amps, label = reg
        trip = round(np_cells * amps * sharing_factor, 2)
        sign = 1.0 if ch == "OCC" else -1.0
        page = 4 if ch == "OCC" else 5
        return Recommendation(
            ch, sign * trip, sign * DEFAULT_RECOVERY_CURRENT_A, "A",
            DEFAULT_QUALIFICATION_S[ch], DEFAULT_RECOVERY_S[ch],
            {"doc": SPEC_DOC, "page": page, "item": f"continuous {'charge' if ch=='OCC' else 'discharge'} current {label} at {t_min:g}-{t_max:g} C"},
            f"Np({np_cells}) x I_cell({amps} A, {t_min:g}-{t_max:g} C) x k_share({sharing_factor})",
            [f"A-{ch}-1: equal current sharing minus {round((1-sharing_factor)*100):d} % derating (team value)",
             f"A-{ch}-2: no sensor margin", f"A-{ch}-3: {BOUNDARY_RULE}",
             f"A-{ch}-4: recovery at {DEFAULT_RECOVERY_CURRENT_A} A (team value)",
             f"A-DLY: qualification {DEFAULT_QUALIFICATION_S[ch]} s / recovery {DEFAULT_RECOVERY_S[ch]} s are team assumptions"])
    if ch in ("OT", "UT"):
        # Charge/discharge temperature windows from the spec current tables (p.4-5)
        if ch == "OT":
            trip, rec = 55.0, 55.0 - DEFAULT_TEMPERATURE_HYSTERESIS_C
            item = "upper bound of discharge temperature range (25-55 C); charge upper bound is 45 C"
        else:
            trip, rec = -20.0, -20.0 + DEFAULT_TEMPERATURE_HYSTERESIS_C
            item = "lower bound of discharge temperature range (-20-10 C); charge lower bound is 0 C"
        return Recommendation(
            ch, trip, rec, "degC", DEFAULT_QUALIFICATION_S[ch], DEFAULT_RECOVERY_S[ch],
            {"doc": SPEC_DOC, "page": 4, "item": item},
            "used directly (operating temperature range); charge-specific window (0-45 C) is a stretch item",
            [f"A-{ch}-1: hysteresis {DEFAULT_TEMPERATURE_HYSTERESIS_C} C (team value)",
             f"A-{ch}-2: single OT/UT pair for both directions in v1 (charge window not separately enforced)",
             f"A-DLY: qualification {DEFAULT_QUALIFICATION_S[ch]} s / recovery {DEFAULT_RECOVERY_S[ch]} s are team assumptions"])
    raise ValueError(f"unknown channel {channel!r}")


def recommend_all(temperature_c: float = 25.0, np_cells: int = 4) -> dict[str, Recommendation]:
    return {ch: recommend(ch, temperature_c=temperature_c, np_cells=np_cells) for ch in ("COV", "CUV", "OCC", "OCD", "OT", "UT")}


if __name__ == "__main__":  # quick human check
    for ch, r in recommend_all().items():
        print(f"{ch:3s} trip={r.trip:>8} recovery={r.recovery:>7} {r.unit:4s} N={r.qualification_s}s M={r.recovery_s}s | {r.derivation}")
