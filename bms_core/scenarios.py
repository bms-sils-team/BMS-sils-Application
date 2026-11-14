"""Scenario specifications (SCN-*) and their Tier A realisation.

A scenario is data: which requirements it verifies, the stimulus the DUT receives,
optional sensor faults, and what outcome class is expected. Tier A scenarios are
realised as a (N, 4) tick array of [max_group_voltage_v, min_group_voltage_v,
pack_current_a, temperature_c] (a v1 DUT ignores the 4th column); Tier B scenarios
are handed to the MATLAB engine (engine/).

Symbolic values are resolved here, in float32, so that "thr+1ulp" means exactly one
representable float32 step above the requirement threshold the DUT compares against.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np
import yaml

NOMINAL = {"max_group_voltage_v": 3.70, "min_group_voltage_v": 3.70, "pack_current_a": 0.0, "temperature_c": 25.0}
SIGNALS = ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c")


@dataclass
class Segment:
    ticks: int
    values: dict          # signal -> number or symbolic string ("thr", "thr+1ulp", "rec-1ulp", "nan", "nominal")
    # what reaches the pack from outside in this segment, for a DUT with the command entry: command name -> number
    # (dut/interface/bms_dut_v2_command.h). A command left out has its default; an empty dict is not written.
    commands: dict = field(default_factory=dict)


@dataclass
class Fault:
    type: str             # offset | noise | frozen | dropout_nan | quantize | intermittent
    signal: str
    t0_tick: int
    t1_tick: int
    value: float = 0.0    # offset amount, quantisation step, noise sigma
    seed: int = 0
    period_ticks: int = 0
    duty: float = 0.5


@dataclass
class ScenarioSpec:
    id: str
    tier: str                         # "A" | "B"
    verifies: list[str]
    expect: str                       # trip | no_trip | fail_safe | cycles
    segments: list[Segment] = field(default_factory=list)
    faults: list[Fault] = field(default_factory=list)
    generator: dict = field(default_factory=dict)
    title: str = ""
    notes: str = ""
    version: str = "1.0.0"
    pack: dict = field(default_factory=dict)      # Tier B: ns, np, cell_stage, initial_soc, temperature_c, deviation
    stimulus: dict = field(default_factory=dict)  # Tier B: mode plant|synthetic, stop_time_s, request{t,i_a} | synthetic{...}

    def to_dict(self) -> dict:
        d = asdict(self)
        # Tier A specs carry no pack/stimulus: leave them out so their sha256 stays stable
        for key in ("pack", "stimulus"):
            if not d.get(key):
                d.pop(key, None)
        for seg in d.get("segments", []):       # a segment without commands keeps the form and the sha256 it had
            if not seg.get("commands"):
                seg.pop("commands", None)
        return d

    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")).hexdigest()

    @classmethod
    def from_dict(cls, d: dict) -> "ScenarioSpec":
        segs = [Segment(**s) for s in d.get("segments", [])]
        faults = [Fault(**f) for f in d.get("faults", [])]
        return cls(id=d["id"], tier=d["tier"], verifies=list(d["verifies"]), expect=d["expect"],
                   segments=segs, faults=faults, generator=d.get("generator", {}),
                   title=d.get("title", ""), notes=d.get("notes", ""), version=d.get("version", "1.0.0"),
                   pack=dict(d.get("pack") or {}), stimulus=dict(d.get("stimulus") or {}))

    @classmethod
    def load(cls, path: str | Path) -> "ScenarioSpec":
        p = Path(path)
        text = p.read_text(encoding="utf-8")
        d = yaml.safe_load(text) if p.suffix in (".yaml", ".yml") else json.loads(text)
        return cls.from_dict(d)

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix in (".yaml", ".yml"):
            p.write_text(yaml.safe_dump(self.to_dict(), sort_keys=False, allow_unicode=True), encoding="utf-8")
        else:
            p.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")


# ------------------------------------------------------------------ symbolic resolution
def _ulp_step(x: float, direction: float) -> float:
    x32 = np.float32(x)
    return float(np.nextafter(x32, np.float32(direction)))


def resolve_value(v: Any, signal: str, req: Optional[dict]) -> float:
    """Resolve a literal or symbolic segment value to a float (float32-exact for symbols)."""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower()
    if s == "nominal":
        return NOMINAL[signal]
    if s in ("nan", "inf", "-inf"):
        return float(s)
    if req is None:
        raise ValueError(f"symbolic value {v!r} needs a requirement")
    cond = req["condition"]
    thr = float(cond["threshold"]["value"])
    rec = req.get("recovery")
    rec_thr = float(rec["condition"]["threshold"]["value"]) if rec else None
    toward_trip = np.inf if cond["operator"] == ">=" else -np.inf   # direction that makes the trip condition "more true"
    if s == "thr":
        return float(np.float32(thr))
    if s == "thr+1ulp":          # one step further INTO the tripping side
        return _ulp_step(thr, toward_trip)
    if s == "thr-1ulp":          # one step on the NON-tripping side
        return _ulp_step(thr, -toward_trip)
    if s.startswith("thr") and ("+" in s or "-" in s) and "ulp" not in s:
        return float(np.float32(thr + float(s[3:])))
    if rec_thr is None:
        raise ValueError(f"{v!r}: requirement {req['id']} has no recovery")
    toward_rec = np.inf if rec["condition"]["operator"] == ">=" else -np.inf
    if s == "rec":
        return float(np.float32(rec_thr))
    if s == "rec+1ulp":          # one step further INTO the recovering side
        return _ulp_step(rec_thr, toward_rec)
    if s == "rec-1ulp":          # one step on the NON-recovering side
        return _ulp_step(rec_thr, -toward_rec)
    if s.startswith("rec") and ("+" in s or "-" in s):
        return float(np.float32(rec_thr + float(s[3:])))
    raise ValueError(f"unknown symbolic value {v!r}")


def realise_tier_a(spec: ScenarioSpec, req_by_id: dict[str, dict]) -> np.ndarray:
    """Build the (N, 4) float64 tick array for a Tier A scenario, faults applied."""
    primary = req_by_id.get(spec.verifies[0]) if spec.verifies else None
    rows = []
    for seg in spec.segments:
        vals = []
        for sig in SIGNALS:
            raw = seg.values.get(sig, "nominal")
            vals.append(resolve_value(raw, sig, primary))
        rows += [vals] * int(seg.ticks)
    arr = np.array(rows, dtype=np.float64)
    for f in spec.faults:
        col = SIGNALS.index(f.signal)
        k0, k1 = max(0, f.t0_tick), min(len(arr), f.t1_tick)
        if k1 <= k0:
            continue
        if f.type == "offset":
            arr[k0:k1, col] += f.value
        elif f.type == "noise":
            rng = np.random.default_rng(f.seed)
            arr[k0:k1, col] += rng.normal(0.0, f.value, k1 - k0)
        elif f.type == "frozen":
            arr[k0:k1, col] = arr[k0 - 1, col] if k0 > 0 else arr[0, col]
        elif f.type == "dropout_nan":
            arr[k0:k1, col] = np.nan
        elif f.type == "quantize":
            arr[k0:k1, col] = np.round(arr[k0:k1, col] / f.value) * f.value
        elif f.type == "intermittent":
            # alternate between the faulted (offset) and clean value with the given duty cycle
            period = max(1, f.period_ticks)
            for k in range(k0, k1):
                if ((k - k0) % period) < duty_ticks(period, f.duty):
                    arr[k, col] += f.value
        else:
            raise ValueError(f"unknown fault type {f.type}")
    return arr


def duty_ticks(period: int, duty: float) -> int:
    return int(round(period * duty))
