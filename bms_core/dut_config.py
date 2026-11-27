"""Derive a DUT configuration (thresholds / delays) from a requirement set.

This is the UI's "apply recommended values" path: the DUT under test is configured to
exactly the values the requirement set states for the run conditions (temperature,
Np), so a conformant DUT must PASS the generated suite. The result is DUT data
(``dut_params*.json``); the oracle never reads it.

``canonical_config_sha256`` identifies a configuration by what the DUT receives only
(interface, thresholds, delays, tick period): a ``dut_params*.json`` file also holds a
comment and ``derived_from`` with its creation time, so its file hash changes with every
derivation. The safety concept binds configurations by this hash (``config_binding``,
static rule SR-11).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from bms_core.harness_a.dll_runner import CHANNELS_V1, CHANNELS_V2
from bms_core.requirements import RequirementSet, canonical_json


def _channel_slots(applicable, ch: str, temperature_c: float, np_cells: int) -> tuple:
    """(two thresholds, two delays, requirement id) of the one trip requirement of ``applicable`` for the channel.
    ValueError with a sentence when there is none, more than one, or one without a recovery threshold."""
    cands = [r for r in applicable if r.channel == ch and r.usable]
    if len(cands) != 1:
        raise ValueError(f"{ch}: expected exactly one applicable trip requirement at {temperature_c} C / Np={np_cells}, "
                         f"found {[r.id for r in cands]}")
    r = cands[0].data
    rec = r.get("recovery")
    if not rec:
        raise ValueError(f"{r['id']}: a DUT configuration needs a recovery threshold")
    return ([float(r["condition"]["threshold"]["value"]), float(rec["condition"]["threshold"]["value"])],
            [int(r["qualification"]["ticks"]), int(rec["ticks"])], r["id"])


def _config(rs: RequirementSet, channels: tuple, thresholds: list, delays: list, used: dict, temperature_c: float,
            np_cells: int) -> dict:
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


def derive_dut_config(rs: RequirementSet, *, temperature_c: float, np_cells: int,
                      channels: Iterable[str] = CHANNELS_V2) -> dict:
    channels = tuple(channels)
    thresholds: list[float] = []
    delays: list[int] = []
    used: dict[str, str] = {}
    applicable = rs.applicable_trips(temperature_c=temperature_c, np_cells=np_cells, tier="A")
    for ch in channels:
        thr, dly, req_id = _channel_slots(applicable, ch, temperature_c, np_cells)
        thresholds += thr
        delays += dly
        used[ch] = req_id
    return _config(rs, channels, thresholds, delays, used, temperature_c, np_cells)


def derive_partial_dut_config(rs: RequirementSet, *, temperature_c: float, np_cells: int,
                              channels: Iterable[str] = CHANNELS_V2) -> dict:
    """As derive_dut_config, for a pack the requirement set does not cover in every channel (addition of 2026-11-27).

    The two thresholds and the two delays of a channel without exactly one applicable trip requirement are None, and
    ``missing`` says why ({channel: the sentence of derive_dut_config}); ``derived_from.requirements`` names the
    requirements of the other channels. With nothing missing the result is the one of derive_dut_config plus an empty
    ``missing``.

    While a slot is None this is no DUT configuration: something else has to fill the slot. It is the base of a gauge
    export (bms_core.gauge_gg.gauge_settings), which holds the settings of the gauge IC whatever the requirement set
    covers: a pack whose parallel count the set has no over-current requirement for still has its gauge, and the
    export of that gauge is what its firmware runs with. A requirement that does not apply is not judged
    (bms_core/oracle/applicability.py), so such a channel is run and not judged."""
    channels = tuple(channels)
    thresholds: list = []
    delays: list = []
    used: dict[str, str] = {}
    missing: dict[str, str] = {}
    applicable = rs.applicable_trips(temperature_c=temperature_c, np_cells=np_cells, tier="A")
    for ch in channels:
        try:
            thr, dly, req_id = _channel_slots(applicable, ch, temperature_c, np_cells)
        except ValueError as e:
            thresholds += [None, None]
            delays += [None, None]
            missing[ch] = str(e)
            continue
        thresholds += thr
        delays += dly
        used[ch] = req_id
    return {**_config(rs, channels, thresholds, delays, used, temperature_c, np_cells), "missing": missing}


def write_dut_config(cfg: dict, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _delay(x) -> int:
    if isinstance(x, bool):
        raise ValueError(f"delay {x!r} is not an integer tick count")
    v = float(x)
    if v != int(v):
        raise ValueError(f"delay {x!r} is not an integer tick count")
    return int(v)


def canonical_config(cfg: dict) -> dict:
    """The part of a DUT configuration (a dut_params*.json dict or a derive_dut_config result) that the DUT receives:
    ``{"interface", "thresholds" [float], "delays" [int], "ts_s" float}``. The comment and ``derived_from`` (with its
    creation time) are left out. ValueError for a configuration without these keys or with a non-integer delay."""
    try:
        return {"interface": str(cfg["interface"]),
                "thresholds": [float(x) for x in cfg["thresholds"]],
                "delays": [_delay(x) for x in cfg["delays"]],
                "ts_s": float(cfg["ts_s"])}
    except (KeyError, TypeError) as e:
        raise ValueError(f"not a DUT configuration: {e!r}") from None


def canonical_config_sha256(cfg: dict) -> str:
    """sha256 (lower-case hex) of the canonical JSON (bms_core.requirements.canonical_json) of canonical_config(cfg)."""
    return hashlib.sha256(canonical_json(canonical_config(cfg)).encode("utf-8")).hexdigest()


__all__ = ["derive_dut_config", "derive_partial_dut_config", "write_dut_config", "canonical_config",
           "canonical_config_sha256", "CHANNELS_V1", "CHANNELS_V2"]
