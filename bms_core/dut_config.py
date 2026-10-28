"""Derive a DUT configuration (thresholds / delays) from a requirement set.

This is the UI's "apply recommended values" path: the DUT under test is configured to
exactly the values the requirement set states for the run conditions (temperature,
Np), so a conformant DUT must PASS the generated suite. The result is DUT data
(``dut_params*.json``); the oracle never reads it.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from bms_core.harness_a.dll_runner import CHANNELS_V1, CHANNELS_V2
from bms_core.requirements import RequirementSet


def derive_dut_config(rs: RequirementSet, *, temperature_c: float, np_cells: int,
                      channels: Iterable[str] = CHANNELS_V2) -> dict:
    channels = tuple(channels)
    thresholds: list[float] = []
    delays: list[int] = []
    used: dict[str, str] = {}
    applicable = rs.applicable_trips(temperature_c=temperature_c, np_cells=np_cells, tier="A")
    for ch in channels:
        cands = [r for r in applicable if r.channel == ch and r.usable]
        if len(cands) != 1:
            raise ValueError(f"{ch}: expected exactly one applicable trip requirement at {temperature_c} C / Np={np_cells}, "
                             f"found {[r.id for r in cands]}")
        r = cands[0].data
        rec = r.get("recovery")
        if not rec:
            raise ValueError(f"{r['id']}: a DUT configuration needs a recovery threshold")
        thresholds += [float(r["condition"]["threshold"]["value"]), float(rec["condition"]["threshold"]["value"])]
        delays += [int(r["qualification"]["ticks"]), int(rec["ticks"])]
        used[ch] = r["id"]
    v2 = channels == tuple(CHANNELS_V2)
    return {
        "_comment": "DUT configuration derived from the requirement set (DUT data: the harness passes it to the "
                    "C code, the oracle NEVER reads it). Slot order: " + ", ".join(f"{c} trip/rec" for c in channels)
                    + "; delays in ticks of ts_s.",
        "interface": "bms_dut_step_v2/v2" if v2 else "bms_protection_caller_step/v1",
        "thresholds": thresholds,
        "delays": delays,
        "ts_s": rs.ts_s,
        "derived_from": {"reqset": rs.id, "reqset_version": rs.version, "reqset_sha256": rs.sha256,
                         "temperature_c": temperature_c, "np": np_cells, "requirements": used,
                         "created_utc": datetime.now(timezone.utc).isoformat()},
    }


def write_dut_config(cfg: dict, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


__all__ = ["derive_dut_config", "write_dut_config", "CHANNELS_V1", "CHANNELS_V2"]
