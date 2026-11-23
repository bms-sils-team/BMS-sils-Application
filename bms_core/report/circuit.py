"""The closed loop at one moment as a picture: the pack, the two FETs, the load, the firmware and a status board.

``circuit_svg`` draws one state in black and white: the voltage and the state of charge of every series group as a
cell symbol, the + rail with the charge and the discharge FET (each with its body diode) and their state, the load or
the charger with its request and the voltage at the terminals, what the firmware saw, and under the circuit a status
board that names every state the logs can show and marks the ones that are SET:

* protection: the six trip flags of the firmware. While the firmware gives no valid data (the fail-safe output of the
  contract: a status below 0 or the INVALID bit of the fault mask, with which every trip flag is set) the lamps hold
  the last valid state and NO DATA is set, instead of six lamps that the fail-safe output forces;
* pack state: NO DATA, and what the firmware reports about itself where it reports it: SHUT DOWN and SLEEP (report,
  power mode 2 and 1), MCU OFF (telemetry, supply hold 0), FAULT PIN (report);
* from outside: the commands of the system that the scenario gives: charger present, shutdown request, host lost
  (heartbeat 0), button.

A lamp whose value the logs do not hold is drawn as "not reported" (in a run that is still going on: "after the run",
because live.csv has neither telemetry nor report). A set lamp names the time since which it is set.

``load_run_view`` reads the logs of a finished closed-loop run folder and ``live_view`` the rows a run in pieces has
written so far (bms_core/adapters/live.py); ``state_at`` gives the state of one tick of either.

The picture shows logged values. It is run information: no check reads it, and a moment that looks wrong in it is a
reason to read the checks of the run, not a verdict. Three things in it are not logged by the plant and say so:

* the state of charge is counted from the pack current (shared equally by the Np cells) from the initial values of
  the job, the rule the plant validity gate uses (bms_core/oracle/plant_validity.py);
* the voltage at the terminals of a load is the pack voltage (the pack model has no wire and no FET resistance), and
  that of a charger is the nominal CELL_FULL_V per series group, a set value that is not simulated;
* the precharge and predischarge paths are drawn in grey: the pack model and the DUT contract do not have them. A
  FET that is off while the other one is on carries the current through its body diode, and the picture says so;
* a charge current that the open charge FET refuses simply does not flow in the pack model, which has no bus. The
  picture says that the request is refused and that a source that cannot stop (a regenerating load) would raise the
  bus voltage in a real system. Nothing of that voltage is simulated.
"""

from __future__ import annotations

import csv
import json
from html import escape
from pathlib import Path
from typing import Optional

import numpy as np

CHANNELS = ("COV", "CUV", "OCC", "OCD", "OT", "UT")       # bits 0..5 of the fault mask, the trip columns of signals.csv
INVALID = 1 << 31                                         # BMS_DUT_V2_FAULT_INVALID: the fail-safe output

#: the lamps of the status board next to the protection channels: (name, key of the value in the view, value that
#: sets the lamp). NO DATA, the first lamp of the pack state, comes from the fail-safe output and is not in this list.
PACK_STATES = (("SHUT DOWN", "power_mode", 2.0), ("SLEEP", "power_mode", 1.0), ("MCU OFF", "supply_hold", 0.0),
               ("FAULT PIN", "fault_pin", 1.0))
OUTSIDE = (("CHARGER", "charger_present", 1.0), ("SHUTDOWN REQ", "shutdown_request", 1.0),
           ("HOST LOST", "heartbeat", 0.0), ("BUTTON", "button", 1.0))
#: where a finished run folder holds those values: (file, column)
_SOURCES = {"power_mode": ("report.csv", "rpt_power_mode"), "fault_pin": ("report.csv", "rpt_fault_pin"),
            "supply_hold": ("telemetry.csv", "fw_supply_hold"), "status_word": ("telemetry.csv", "fw_status"),
            "charger_present": ("commands.csv", "cmd_charger_present"),
            "shutdown_request": ("commands.csv", "cmd_shutdown_request"),
            "heartbeat": ("commands.csv", "cmd_heartbeat"), "button": ("commands.csv", "cmd_button")}
#: what a command has while the schedule of a scenario does not name it (dut/interface/bms_dut_v2_command.h)
_COMMAND_DEFAULTS = {"charger_present": 0.0, "shutdown_request": 0.0, "heartbeat": 1.0, "button": 0.0}
CELL_FULL_V = 4.2            # the set voltage of a charger per series group in the picture: nominal, not simulated

INK = "#111111"
MID = "#6f6f6f"
SOFT = "#b4b4b4"
HAIR = "#dcdcdc"
WIDTH, HEIGHT = 1180, 680


# ----------------------------------------------------------------------------------------------------- reading a run
def _columns(path: Path) -> dict:
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        names = next(reader)
        rows = [r for r in reader if len(r) == len(names)]
    data = np.array(rows, dtype=float) if rows else np.zeros((0, len(names)))
    return {n: data[:, k] for k, n in enumerate(names)}


def _group_initial_soc(pack: dict, ns: int) -> Optional[np.ndarray]:
    """One initial state of charge per series group: a scalar for every group, a list per group (cycled over Ns) or
    Ns rows of Np cells (their mean). None when the pack section has no usable value."""
    raw = (pack or {}).get("initial_soc")
    try:
        if raw is None:
            return None
        if isinstance(raw, (int, float)):
            return np.full(ns, float(raw))
        rows = [float(np.mean(np.asarray(r, dtype=float))) for r in raw]
        if not rows:
            return None
        return np.array([rows[k % len(rows)] for k in range(ns)])
    except (TypeError, ValueError):
        return None


def _last_at(tv: np.ndarray, tt: np.ndarray) -> np.ndarray:
    """For each time of tt the index of the last sample of tv at or before it."""
    return np.clip(np.searchsorted(tv, tt + 1e-9, side="right") - 1, 0, max(len(tv) - 1, 0))


def _invalid(mask, status, n: int) -> np.ndarray:
    """The ticks at which the firmware gave its fail-safe output instead of a protection state: the INVALID bit of
    the fault mask, or a status below 0."""
    out = np.zeros(n, dtype=bool)
    if mask is not None and len(mask) == n:
        out |= (np.nan_to_num(np.asarray(mask, float)).astype(np.int64) & INVALID) != 0
    if status is not None and len(status) == n:
        out |= np.nan_to_num(np.asarray(status, float)) < 0
    return out


def _held_request(request, t: np.ndarray) -> Optional[np.ndarray]:
    """The current the scenario asks of the pack at each time of t, from its breakpoints ``{"t": [...], "i_a":
    [...]}`` (held from each breakpoint to the next); None when there are none."""
    try:
        rt, ri = np.asarray(request["t"], float), np.asarray(request["i_a"], float)
    except (TypeError, KeyError, ValueError):
        return None
    if rt.ndim != 1 or not len(rt) or len(rt) != len(ri):
        return None
    return ri[_last_at(rt, t)]


def _view(t, v_group, i_pack, i_cmd, charge, discharge, trips, seen, temp_max, temp_min, soc, ns, np_cells, *,
          invalid=None, extra=None, request=None, live=False) -> dict:
    t = np.asarray(t, float)
    return {"t": t, "v_group": np.asarray(v_group, float), "i_pack_a": np.asarray(i_pack, float),
            "i_cmd_a": np.asarray(i_cmd, float), "charge_enable": np.asarray(charge, float),
            "discharge_enable": np.asarray(discharge, float), "trips": np.asarray(trips, float), "seen": seen,
            "temp_max_c": temp_max, "temp_min_c": temp_min, "soc": soc, "ns": int(ns), "np": int(np_cells),
            "invalid": np.zeros(len(t), dtype=bool) if invalid is None else np.asarray(invalid, dtype=bool),
            "extra": dict(extra or {}), "request_a": request, "live": bool(live)}


def load_run_view(run_dir) -> Optional[dict]:
    """What a finished closed-loop run folder logged, on the tick grid of signals.csv: the plant values are those of
    plant.csv at each tick (its last sample at or before the tick), and the values of the status board those of
    telemetry.csv, report.csv and commands.csv where the folder has them. None when the folder has no signals.csv
    and plant.csv with a group voltage (a Tier A run, a run that did not simulate)."""
    run_dir = Path(run_dir)
    try:
        sig = _columns(run_dir / "signals.csv")
        plant = _columns(run_dir / "plant.csv")
    except (OSError, ValueError, StopIteration):
        return None
    groups = sorted((n for n in plant if n.startswith("v_group_")), key=lambda n: int(n.rsplit("_", 1)[1]))
    if not groups or "t" not in sig or "t" not in plant or not len(sig["t"]) or not len(plant["t"]):
        return None
    try:
        job = json.loads((run_dir / "job.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        job = {}
    try:
        result = json.loads((run_dir / "result.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        result = {}
    pack = job.get("pack") or {}
    ns = len(groups)
    np_cells = int(pack.get("np") or 1)
    at = _last_at(plant["t"], sig["t"])
    cells = [n for n in plant if n.startswith("temp_cell_")]
    temp_max = np.max(np.column_stack([plant[n] for n in cells]), axis=1)[at] if cells else None
    temp_min = np.min(np.column_stack([plant[n] for n in cells]), axis=1)[at] if cells else None
    soc = None
    soc0 = _group_initial_soc(pack, ns)
    capacity = result.get("cell_capacity_ah")
    if soc0 is not None and isinstance(capacity, (int, float)) and capacity > 0 and "i_pack_a" in plant:
        i, tt = plant["i_pack_a"], plant["t"]
        dq = np.concatenate([[0.0], np.cumsum(0.5 * (i[1:] + i[:-1]) * np.diff(tt))]) / (float(capacity) * np_cells * 3600.0)
        soc = soc0[None, :] + dq[at][:, None]
    zeros = np.zeros(len(sig["t"]))
    trips = np.column_stack([sig.get(f"trip_{c.lower()}", zeros) for c in CHANNELS])
    seen = {n: sig[n] for n in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c") if n in sig}
    extra, tables = {}, {}
    for key, (name, column) in _SOURCES.items():
        if name not in tables:
            try:
                tables[name] = _columns(run_dir / name)
            except (OSError, ValueError, StopIteration):
                tables[name] = {}
        tab = tables[name]
        if column in tab and "t" in tab and len(tab["t"]):
            extra[key] = tab[column][_last_at(tab["t"], sig["t"])]
    stimulus = job.get("stimulus") if isinstance(job.get("stimulus"), dict) else {}
    return _view(sig["t"], np.column_stack([plant[n] for n in groups])[at], plant.get("i_pack_a", zeros)[at] if "i_pack_a" in plant else zeros,
                 plant["i_cmd_a"][at] if "i_cmd_a" in plant else zeros, sig.get("charge_enable", zeros),
                 sig.get("discharge_enable", zeros), trips, seen, temp_max, temp_min, soc, ns, np_cells,
                 invalid=_invalid(sig.get("fault_mask"), sig.get("status"), len(sig["t"])), extra=extra,
                 request=_held_request(stimulus.get("request"), sig["t"]))


def live_view(rows: Optional[dict], pack: Optional[dict] = None, capacity_ah: Optional[float] = None, *,
              request: Optional[dict] = None, commands: Optional[dict] = None) -> Optional[dict]:
    """The same view from the rows of live.csv (bms_core.adapters.read_live). ``pack`` (the pack section of the job)
    and ``capacity_ah`` (of one cell) give the counted state of charge; without them the view has none.

    live.csv has no telemetry and no report, so the lamps SHUT DOWN, SLEEP, MCU OFF and FAULT PIN of such a view have
    no value until the run has ended. ``request`` (the breakpoints of the requested current, ``{"t", "i_a"}``) and
    ``commands`` (the command schedule of the scenario, ``{"t", "values"}``; {} for a scenario without one, whose
    commands keep their defaults) are what the caller knows of the scenario: with them the picture names the request
    of a load that is cut off and the commands from outside."""
    if not rows or "t" not in rows or not len(rows["t"]):
        return None
    groups = sorted((n for n in rows if n.startswith("v_group_")), key=lambda n: int(n.rsplit("_", 1)[1]))
    if not groups:
        return None
    ns = len(groups)
    np_cells = int((pack or {}).get("np") or 1)
    t = rows["t"]
    zeros = np.zeros(len(t))
    mask = rows.get("fault_mask", zeros).astype(np.int64)
    trips = np.column_stack([(mask >> k) & 1 for k in range(len(CHANNELS))])
    soc = None
    soc0 = _group_initial_soc(pack or {}, ns)
    i = rows.get("i_pack_a", zeros)
    if soc0 is not None and capacity_ah and capacity_ah > 0:
        dq = np.concatenate([[0.0], np.cumsum(0.5 * (i[1:] + i[:-1]) * np.diff(t))]) / (float(capacity_ah) * np_cells * 3600.0)
        soc = soc0[None, :] + dq[:, None]
    seen = {n: rows[n] for n in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c") if n in rows}
    extra = {}
    if isinstance(commands, dict):
        try:
            ct = np.asarray(commands.get("t") or [0.0], float)
            values = commands.get("values") or {}
            for name, default in _COMMAND_DEFAULTS.items():
                series = values.get(name)
                extra[name] = (np.asarray(series, float)[_last_at(ct, np.asarray(t, float))]
                               if series is not None and len(series) == len(ct) else np.full(len(t), default))
        except (TypeError, ValueError, AttributeError):
            extra = {}
    return _view(t, np.column_stack([rows[n] for n in groups]), i, rows.get("i_cmd_a", zeros), rows.get("charge_enable", zeros),
                 rows.get("discharge_enable", zeros), trips, seen, rows.get("temp_cell_max_c"), rows.get("temp_cell_min_c"),
                 soc, ns, np_cells, invalid=_invalid(rows.get("fault_mask"), None, len(t)), extra=extra,
                 request=_held_request(request, np.asarray(t, float)), live=True)


# ------------------------------------------------------------------------------------------------- the status board
def _run_start(on: np.ndarray, k: int) -> int:
    """The first tick of the run of true values of ``on`` that ends at tick k."""
    off = np.flatnonzero(~on[:k + 1])
    return int(off[-1] + 1) if len(off) else 0


def _board(view: dict, k: int) -> dict:
    """The lamps of the status board at tick k: for each one whether it is set (None: the logs do not hold its value)
    and since when."""
    t = view["t"]
    n = len(t)
    invalid = view.get("invalid")
    invalid = np.zeros(n, dtype=bool) if invalid is None or len(invalid) != n else np.asarray(invalid, dtype=bool)
    extra = view.get("extra") or {}
    trips = np.asarray(view["trips"], float)
    no_data = bool(invalid[k])
    valid = np.flatnonzero(~invalid[:k + 1])
    kv = int(valid[-1]) if len(valid) else None            # the last tick with a protection state of the firmware
    protection = {}
    for j, c in enumerate(CHANNELS):
        on = kv is not None and trips[kv, j] > 0.5
        since = None
        if on:
            tripped = trips[:kv + 1, j] > 0.5
            start = _run_start(tripped | invalid[:kv + 1], kv)        # a fail-safe tick in between holds the lamp
            since = float(t[start + int(np.argmax(tripped[start:] & ~invalid[start:kv + 1]))])
        protection[c] = (bool(on), since)

    def lamp(key: str, value: float):
        a = extra.get(key)
        if a is None or len(a) != n:
            return None, None
        a = np.asarray(a, float)
        known = np.isfinite(a[:k + 1])
        if not known.any():
            return None, None
        kf = int(np.flatnonzero(known)[-1])                # a value that is not reported any more holds its last one
        if a[kf] != value:
            return False, None
        same = a[:kf + 1] == value
        start = _run_start(same | ~known[:kf + 1], kf)
        return True, float(t[start + int(np.argmax(same[start:]))])

    word = extra.get("status_word")
    word = None if word is None or len(word) != n or not np.isfinite(word[k]) else int(word[k])
    return {"no_data": (no_data, float(t[_run_start(invalid, k)]) if no_data else None),
            "last_valid_t": float(t[kv]) if no_data and kv is not None else None,
            "protection": protection,
            "pack_state": [(name,) + lamp(key, value) for name, key, value in PACK_STATES],
            "outside": [(name,) + lamp(key, value) for name, key, value in OUTSIDE],
            "status_word": word, "live": bool(view.get("live"))}


def state_at(view: dict, k: int) -> dict:
    """The state of tick index ``k`` of a view (negative: from the end), as circuit_svg takes it."""
    n = len(view["t"])
    k = int(np.clip(k if k >= 0 else n + k, 0, n - 1))
    seen = {name: float(values[k]) for name, values in (view.get("seen") or {}).items()}
    request = view.get("request_a")
    return {
        "t_s": float(view["t"][k]), "tick": k, "ns": view["ns"], "np": view["np"],
        "v_group": [float(v) for v in view["v_group"][k]],
        "soc_group": None if view.get("soc") is None else [float(s) for s in view["soc"][k]],
        "i_pack_a": float(view["i_pack_a"][k]), "i_cmd_a": float(view["i_cmd_a"][k]),
        "request_a": None if request is None or len(request) != n else float(request[k]),
        "charge_enable": bool(view["charge_enable"][k] > 0.5), "discharge_enable": bool(view["discharge_enable"][k] > 0.5),
        "trips": {c: bool(view["trips"][k][j] > 0.5) for j, c in enumerate(CHANNELS)},
        "seen": seen,
        "temp_max_c": None if view.get("temp_max_c") is None else float(view["temp_max_c"][k]),
        "temp_min_c": None if view.get("temp_min_c") is None else float(view["temp_min_c"][k]),
        "board": _board(view, k),
    }


def first_change(view: dict) -> Optional[int]:
    """The first tick index at which a FET permission or a protection channel differs from the tick before: the moment
    most runs are looked at for. None when nothing changes."""
    flags = np.column_stack([view["charge_enable"], view["discharge_enable"], view["trips"]])
    changed = np.flatnonzero(np.any(np.diff(flags, axis=0) != 0, axis=1))
    return int(changed[0] + 1) if len(changed) else None


# ----------------------------------------------------------------------------------------------------- the picture
RAIL, BYPASS, BOTTOM = 150, 104, 424                 # the + rail, the precharge branch over it, the - rail
PACK_X, LOAD_X, CHG_X, DSG_X = 330, 1090, 640, 860


def _num(x, digits: int) -> str:
    if x is None or x != x:
        return "-"
    text = f"{x:.{digits}f}"
    if float(text) == 0:
        text = text.lstrip("-")
    return text.replace("-", "−")                    # a real minus sign


def _text(x, y, s, *, size=13, fill=INK, anchor="start", weight="normal", spacing=None, upper=False, tail="") -> str:
    """One text of the picture. ``upper`` shows it in capitals without changing what it says; ``tail`` is a part in
    the smaller, grey style after it (a unit, words of explanation)."""
    style = ' style="text-transform:uppercase"' if upper else ""
    extra = f' letter-spacing="{spacing}"' if spacing else ""
    rest = f'<tspan dx="6" font-size="{max(10, round(size * 0.46))}" fill="{MID}" font-weight="normal">{escape(tail)}</tspan>' if tail else ""
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}"{extra}{style}>'
            f"{escape(str(s))}{rest}</text>")


def _line(x1, y1, x2, y2, *, stroke=INK, width=2.0, dash=None) -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{width}" stroke-linecap="square"{d}/>'


def _readout(y, label, value, note="", note_tail="") -> str:
    out = [_text(28, y, label, size=11, fill=MID, weight="600", spacing="0.8", upper=True),
           _text(28, y + 36, value, size=30, weight="600")]
    if note:
        out.append(_text(28, y + 54, note, size=11, fill=MID, tail=note_tail))
    out.append(_line(28, y + 66, 228, y + 66, stroke=HAIR, width=1))
    return "".join(out)


def _fet(cx, name, on: bool, diode_to_right: bool, diode_current=None) -> str:
    """A series FET of the + rail with its body diode. Its state is the tag under it and the weight of its channel;
    ``diode_current`` is the pack current when this FET is off and the current passes through its body diode."""
    y = RAIL
    p = [_line(cx - 40, y, cx - 16, y), _line(cx + 16, y, cx + 40, y),
         _line(cx - 16, y, cx - 16, y + 13), _line(cx + 16, y, cx + 16, y + 13),
         _line(cx - 16, y + 13, cx + 16, y + 13, stroke=INK if on else SOFT, width=3.5 if on else 2, dash=None if on else "5 5"),
         _line(cx - 13, y + 21, cx + 13, y + 21), _line(cx, y + 21, cx, y + 40),
         _line(cx - 16, y, cx - 16, y - 16, width=1.5), _line(cx + 16, y, cx + 16, y - 16, width=1.5),
         _line(cx - 16, y - 16, cx - 6, y - 16, width=1.5), _line(cx + 6, y - 16, cx + 16, y - 16, width=1.5)]
    if diode_to_right:
        p += [f'<path d="M{cx - 6} {y - 22} L{cx + 5} {y - 16} L{cx - 6} {y - 10} Z" fill="{INK}"/>', _line(cx + 6, y - 22, cx + 6, y - 10, width=1.5)]
    else:
        p += [f'<path d="M{cx + 6} {y - 22} L{cx - 5} {y - 16} L{cx + 6} {y - 10} Z" fill="{INK}"/>', _line(cx - 6, y - 22, cx - 6, y - 10, width=1.5)]
    p += [_text(cx + 14, y + 44, name, size=12, fill=MID, weight="600", spacing="0.6"),
          f'<rect x="{cx + 13}" y="{y + 52}" width="{46 if on else 50}" height="22" rx="2" fill="{INK if on else "#ffffff"}" stroke="{INK}" stroke-width="1.5"/>',
          _text(cx + (36 if on else 38), y + 68, "ON" if on else "OFF", size=13, fill="#ffffff" if on else INK, anchor="middle",
                weight="700", spacing="1")]
    if diode_current is not None:
        p.append(_text(cx + 13, y + 92, f"body diode: {_num(diode_current, 2)} A", size=11, weight="600"))
    return "".join(p)


def _bypass(cx, name) -> str:
    """The precharge / predischarge path around a main FET, in grey: the pack model does not have it."""
    y, by = RAIL, BYPASS
    zig = f"M{cx - 34} {by} " + " ".join(f"L{cx - 34 + 4 + 8 * k} {by + (-6 if k % 2 == 0 else 6)}" for k in range(4)) + f" L{cx + 2} {by}"
    grey = f'stroke="{SOFT}" stroke-width="1.5" fill="none"'
    return "".join([
        f'<circle cx="{cx - 58}" cy="{y}" r="3" fill="{SOFT}"/>', f'<circle cx="{cx + 58}" cy="{y}" r="3" fill="{SOFT}"/>',
        f'<path d="M{cx - 58} {y} V{by} H{cx - 34}" {grey}/>', f'<path d="{zig}" {grey}/>',
        f'<path d="M{cx + 2} {by} H{cx + 14}" {grey}/>', f'<path d="M{cx + 14} {by} L{cx + 34} {by - 10}" {grey}/>',
        f'<circle cx="{cx + 14}" cy="{by}" r="2.5" fill="#ffffff" stroke="{SOFT}" stroke-width="1.5"/>',
        f'<circle cx="{cx + 36}" cy="{by}" r="2.5" fill="#ffffff" stroke="{SOFT}" stroke-width="1.5"/>',
        f'<path d="M{cx + 38} {by} H{cx + 58} V{y}" {grey}/>',
        _text(cx - 12, by - 14, name, size=11, fill=SOFT, anchor="middle", weight="600", spacing="0.6"),
    ])


def _lamp(x, y, name, state, since, missing: str) -> str:
    """One lamp of the status board: filled when set (with the time since when), empty when clear, dashed when the
    logs do not hold its value (``missing`` says why)."""
    if state is None:
        return "".join([f'<rect x="{x}" y="{y - 12}" width="14" height="14" fill="#ffffff" stroke="{SOFT}" stroke-width="1.2" stroke-dasharray="3 3"/>',
                        _text(x + 24, y, name, size=12.5, fill=SOFT, spacing="0.6"), _text(x + 24, y + 15, missing, size=10.5, fill=SOFT)])
    if not state:
        return "".join([f'<rect x="{x}" y="{y - 12}" width="14" height="14" fill="#ffffff" stroke="{MID}" stroke-width="1.5"/>',
                        _text(x + 24, y, name, size=12.5, fill=MID, spacing="0.6")])
    return "".join([f'<rect x="{x}" y="{y - 12}" width="14" height="14" fill="{INK}" stroke="{INK}" stroke-width="1.5"/>',
                    _text(x + 24, y, name, size=12.5, weight="700", spacing="0.6"),
                    _text(x + 24, y + 15, "SET" + (f" since {_num(since, 1)} s" if since is not None else ""), size=10.5, weight="600")])


def circuit_svg(state: dict, *, title: str = "", note: str = "") -> str:
    """The picture of one state (state_at) as an SVG text of WIDTH x HEIGHT; ``title`` and ``note`` go into the head.
    A state without ``board`` (made by hand) gets the protection lamps from its ``trips`` and no other lamp."""
    ns = int(state.get("ns") or len(state.get("v_group") or []) or 1)
    v_group = list(state.get("v_group") or [])
    soc = state.get("soc_group")
    i_pack, i_cmd = float(state.get("i_pack_a") or 0.0), float(state.get("i_cmd_a") or 0.0)
    request = state.get("request_a")
    request = i_cmd if request is None else float(request)
    seen = state.get("seen") or {}
    trips = state.get("trips") or {}
    charge_on, discharge_on = bool(state.get("charge_enable")), bool(state.get("discharge_enable"))
    v_pack = float(sum(v_group)) if v_group else None
    board = state.get("board") or {"no_data": (False, None), "last_valid_t": None,
                                    "protection": {c: (bool(trips.get(c)), None) for c in CHANNELS},
                                    "pack_state": [(name, None, None) for name, _, _ in PACK_STATES],
                                    "outside": [(name, None, None) for name, _, _ in OUTSIDE], "status_word": None, "live": False}
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" '
         f'font-family="Segoe UI, system-ui, sans-serif">',
         f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#ffffff"/>',
         _text(28, 34, title or "Closed loop", size=17, weight="700"),
         _text(WIDTH - 28, 34, (note + "   " if note else "") + f"t = {_num(state.get('t_s'), 1)} s", size=17, anchor="end",
               weight="700"),
         _line(0, 52, WIDTH, 52, width=1.5)]

    # ---- left: the four values of the pack
    if soc:
        soc_text = _num(100.0 * float(np.mean(soc)), 1)
        spread = max(soc) - min(soc) >= 0.0005
        soc_note, soc_tail = (f"{_num(100 * min(soc), 1)} .. {_num(100 * max(soc), 1)}", "% over the groups") if spread else ("", "")
    else:
        soc_text, soc_note, soc_tail = "-", "not counted", ""
    if state.get("temp_max_c") is not None:
        temp_text, temp_note = _num(state["temp_max_c"], 1), f"coldest cell {_num(state.get('temp_min_c'), 1)}"
        temp_label = "T hottest cell [°C]"
    else:
        temp_text, temp_note, temp_label = _num(seen.get("temperature_c"), 1), "as the firmware gets it", "T [°C]"
    p += [_readout(84, "V pack [V]", _num(v_pack, 3)),
          _readout(172, "I pack [A]  (+ charge)", _num(i_pack, 2)),
          _readout(260, "SOC [%]", soc_text, soc_note, soc_tail),
          _readout(348, temp_label, temp_text, temp_note)]

    # ---- the pack: one cell symbol per series group, the highest group at the + end
    top, bottom = 190, 398
    pitch = (bottom - top) / ns
    small = pitch < 36
    plate, gap = ((20, 11), 6) if not small else ((12, 7), min(3.0, pitch / 4))
    p += [_line(PACK_X, RAIL, PACK_X, top), _line(PACK_X, bottom, PACK_X, BOTTOM),
          _text(PACK_X - 16, top - 8, "+", size=18, anchor="middle", weight="700"),
          _text(PACK_X - 16, bottom + 20, "−", size=18, anchor="middle", weight="700"),
          _text(PACK_X + 34, top - 8, f"Pack {ns}S{int(state.get('np') or 1)}P", size=11, fill=MID, weight="600", spacing="0.8", upper=True)]
    for row in range(ns):
        g = ns - 1 - row                                  # group index from 0; drawn from the + end down
        cy = top + pitch * (row + 0.5)
        v = v_group[g] if g < len(v_group) else None
        p += [_line(PACK_X, f"{top + pitch * row:.1f}", PACK_X, f"{cy - gap:.1f}"), _line(PACK_X, f"{cy + gap:.1f}", PACK_X, f"{top + pitch * (row + 1):.1f}"),
              _line(PACK_X - plate[0], f"{cy - gap:.1f}", PACK_X + plate[0], f"{cy - gap:.1f}", width=2 if not small else 1.5),
              _line(PACK_X - plate[1], f"{cy + gap:.1f}", PACK_X + plate[1], f"{cy + gap:.1f}", width=5 if not small else 3)]
        ty = f"{cy + (1 if not small else 3.5):.1f}"
        p += [_text(PACK_X + 34, ty, f"G{g + 1}", size=12 if not small else 10, fill=MID, weight="600"),
              _text(PACK_X + 62, ty, f"{_num(v, 3)} V", size=15 if not small else 10.5, weight="600")]
        if soc and g < len(soc):
            if small:
                p.append(_text(PACK_X + 184, ty, f"{_num(100 * soc[g], 0)}%", size=10, fill=MID, anchor="end"))
            else:
                frac = float(np.clip(soc[g], 0.0, 1.0))
                p += [_text(PACK_X + 184, ty, f"{_num(100 * soc[g], 1)} %", size=12, fill=MID, anchor="end"),
                      f'<rect x="{PACK_X + 34}" y="{cy + 10:.1f}" width="150" height="3" fill="{HAIR}"/>',
                      f'<rect x="{PACK_X + 34}" y="{cy + 10:.1f}" width="{150 * frac:.1f}" height="3" fill="{INK}"/>']

    # ---- the power path: + rail with the two FETs and the paths around them, the load, the - rail
    flowing = abs(i_pack) >= 0.005
    p += [_line(a, RAIL, b, RAIL) for a, b in ((PACK_X, CHG_X - 40), (CHG_X + 40, DSG_X - 40), (DSG_X + 40, LOAD_X))]
    p += [_line(LOAD_X, RAIL, LOAD_X, 240), _line(LOAD_X, 340, LOAD_X, BOTTOM), _line(PACK_X, BOTTOM, LOAD_X, BOTTOM),
          _bypass(CHG_X, "PCHG"), _bypass(DSG_X, "PDSG"),
          _fet(CHG_X, "CHG FET", charge_on, True, i_pack if flowing and i_pack < 0 and not charge_on else None),
          _fet(DSG_X, "DSG FET", discharge_on, False, i_pack if flowing and i_pack > 0 and not discharge_on else None)]
    direction = "discharge" if i_pack < 0 else "charge"
    if flowing:
        x1, x2 = (366, 430) if i_pack < 0 else (430, 366)
        tip = x2 - 11 if i_pack < 0 else x2 + 11
        p += [_line(x1, RAIL - 16, x2, RAIL - 16, width=1.5), f'<path d="M{x2} {RAIL - 16} L{tip} {RAIL - 21} L{tip} {RAIL - 11} Z" fill="{INK}"/>']
    p.append(_text(444 if flowing else 366, RAIL - 11, f"{_num(i_pack, 2)} A" + (f" ({direction})" if flowing else " (no current)"),
                   size=12, fill=INK if flowing else MID, weight="600"))
    kind = "Load" if request < -0.0005 else ("Charger" if request > 0.0005 else "No request")
    if kind == "Load":
        terminals = f"{_num(v_pack, 3)} V at the terminals" if discharge_on else "cut off by the DSG FET"
    elif kind == "Charger":
        terminals = f"{_num(CELL_FULL_V * ns, 1)} V set ({CELL_FULL_V:g} V × Ns)" if charge_on else "refused by the CHG FET"
    else:
        terminals = f"{_num(v_pack, 3)} V at the terminals" if discharge_on else ""
    p += [f'<rect x="{LOAD_X - 76}" y="240" width="152" height="100" fill="#ffffff" stroke="{INK}" stroke-width="2"/>',
          _text(LOAD_X, 274, kind, size=14, anchor="middle", weight="700", spacing="1.2", upper=True),
          _text(LOAD_X, 298, f"request {_num(request, 2)} A", size=12, fill=MID, anchor="middle")]
    if terminals:
        p.append(_text(LOAD_X, 320, terminals, size=10.5, anchor="middle", weight="600"))

    # ---- the firmware: what it saw
    fx, fy, fw, fh = 572, 268, 400, 124
    word = board.get("status_word")
    p += [f'<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" fill="#ffffff" stroke="{INK}" stroke-width="2"/>',
          _text(fx + 18, fy + 24, "BMS firmware (DUT)", size=12, weight="700", spacing="1.2", upper=True),
          _text(fx + fw - 18, fy + 24, "status word " + (str(word) if word is not None else "-"), size=11.5, fill=MID, anchor="end"),
          _line(fx, fy + 36, fx + fw, fy + 36, width=1),
          _line(CHG_X, RAIL + 40, CHG_X, fy, stroke=MID, width=1.2, dash="4 4"), _line(DSG_X, RAIL + 40, DSG_X, fy, stroke=MID, width=1.2, dash="4 4"),
          _line(PACK_X + 196, fy + 64, fx, fy + 64, stroke=MID, width=1.2, dash="4 4"),
          _text((PACK_X + 196 + fx) / 2, fy + 56, "V, I, T", size=11, fill=MID, anchor="middle")]
    cells = (("V max seen", seen.get("max_group_voltage_v"), 3, "V"), ("I seen", seen.get("pack_current_a"), 2, "A"),
             ("V min seen", seen.get("min_group_voltage_v"), 3, "V"), ("T seen", seen.get("temperature_c"), 1, "°C"))
    for k, (label, value, digits, unit) in enumerate(cells):
        x0, y = fx + 18 + (k % 2) * 196, fy + 66 + (k // 2) * 32
        p += [_text(x0, y, label, size=12, fill=MID), _text(x0 + 168, y, f"{_num(value, digits)} {unit}", size=15, anchor="end", weight="600")]

    # ---- the status board: every state the logs can show, and which of them is set
    by = 452
    no_data, since_no_data = board["no_data"]
    protection = board["protection"]
    tripped = [c for c in CHANNELS if protection.get(c, (False, None))[0]]
    missing = "after the run" if board.get("live") else "not reported"
    p += [_line(0, by, WIDTH, by, width=1.5), _text(28, by + 26, "Status", size=12, weight="700", spacing="1.4", upper=True),
          _text(WIDTH - 28, by + 26, ("tripped: " + ", ".join(tripped)) if tripped else "no protection channel tripped", size=12,
                fill=INK if tripped else MID, anchor="end", weight="600" if tripped else "normal")]
    rows = (("Protection", [(c,) + tuple(protection.get(c, (False, None))) for c in CHANNELS]),
            ("Pack state", [("NO DATA", no_data, since_no_data)] + [tuple(x) for x in board["pack_state"]]),
            ("From outside", [tuple(x) for x in board["outside"]]))
    for r, (group, lamps) in enumerate(rows):
        y = by + 62 + r * 52
        p.append(_text(28, y, group, size=11, fill=MID, weight="600", spacing="0.8", upper=True))
        if r:
            p.append(_line(28, y - 28, WIDTH - 28, y - 28, stroke=HAIR, width=1))
        p += [_lamp(190 + k * 164, y, name, on, since, missing) for k, (name, on, since) in enumerate(lamps)]
    foot = "A filled lamp is set. PCHG / PDSG (grey): not in the pack model."
    if kind == "Charger" and not charge_on:
        # the pack model lets a refused current vanish: say what that leaves out, so the picture is not read as "all is well"
        foot = ("The open CHG FET refuses the charge current. The pack model has no bus: a source that cannot stop "
                "(regeneration) would raise the bus voltage here.   ") + foot
    if no_data:
        held = (f" the protection lamps hold their state of t = {_num(board['last_valid_t'], 1)} s."
                if board.get("last_valid_t") is not None else "")
        foot = "No valid data from the firmware (for example no answer from the gauge):" + held + "   " + foot
    p += [_text(28, HEIGHT - 14, foot, size=10.5, fill=MID), "</svg>"]
    return "".join(p)
