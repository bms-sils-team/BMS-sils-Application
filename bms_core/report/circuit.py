"""The closed loop at one moment as a picture: the pack, the two FETs, the load and the firmware.

``circuit_svg`` draws one state: the voltage and the state of charge of every series group, the pack current and its
direction, the temperature, what the firmware saw, the two FET permissions it gave and the protection channels that
are tripped. ``load_run_view`` reads the logs of a finished closed-loop run folder and ``live_view`` the rows a run in
pieces has written so far (bms_core/adapters/live.py); ``state_at`` gives the state of one tick of either.

The picture shows logged values. It is run information: no check reads it, and a moment that looks wrong in it is a
reason to read the checks of the run, not a verdict. The state of charge is not logged by the plant: it is counted
from the pack current (shared equally by the Np cells) from the initial values of the job, the rule the plant
validity gate uses (bms_core/oracle/plant_validity.py), and the caption of the picture says so.
"""

from __future__ import annotations

import csv
import json
from html import escape
from pathlib import Path
from typing import Optional

import numpy as np

CHANNELS = ("COV", "CUV", "OCC", "OCD", "OT", "UT")       # bits 0..5 of the fault mask, the trip columns of signals.csv

BLUE = "#0B4EA2"
PALE = "#EAF2FB"
LINE = "#B7C9E2"
INK = "#16202E"
MUTED = "#5A6B85"
GREEN = "#1E9E5A"
GREY = "#9AA7B8"
RED = "#C8372D"
WIDTH, HEIGHT = 1000, 470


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


def _view(t, v_group, i_pack, i_cmd, charge, discharge, trips, seen, temp_max, temp_min, soc, ns, np_cells) -> dict:
    return {"t": np.asarray(t, float), "v_group": np.asarray(v_group, float), "i_pack_a": np.asarray(i_pack, float),
            "i_cmd_a": np.asarray(i_cmd, float), "charge_enable": np.asarray(charge, float),
            "discharge_enable": np.asarray(discharge, float), "trips": np.asarray(trips, float), "seen": seen,
            "temp_max_c": temp_max, "temp_min_c": temp_min, "soc": soc, "ns": int(ns), "np": int(np_cells)}


def load_run_view(run_dir) -> Optional[dict]:
    """What a finished closed-loop run folder logged, on the tick grid of signals.csv: the plant values are those of
    plant.csv at each tick (its last sample at or before the tick). None when the folder has no signals.csv and
    plant.csv with a group voltage (a Tier A run, a run that did not simulate)."""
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
    return _view(sig["t"], np.column_stack([plant[n] for n in groups])[at], plant.get("i_pack_a", zeros)[at] if "i_pack_a" in plant else zeros,
                 plant["i_cmd_a"][at] if "i_cmd_a" in plant else zeros, sig.get("charge_enable", zeros),
                 sig.get("discharge_enable", zeros), trips, seen, temp_max, temp_min, soc, ns, np_cells)


def live_view(rows: Optional[dict], pack: Optional[dict] = None, capacity_ah: Optional[float] = None) -> Optional[dict]:
    """The same view from the rows of live.csv (bms_core.adapters.read_live). ``pack`` (the pack section of the job)
    and ``capacity_ah`` (of one cell) give the counted state of charge; without them the view has none."""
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
    return _view(t, np.column_stack([rows[n] for n in groups]), i, rows.get("i_cmd_a", zeros), rows.get("charge_enable", zeros),
                 rows.get("discharge_enable", zeros), trips, seen, rows.get("temp_cell_max_c"), rows.get("temp_cell_min_c"),
                 soc, ns, np_cells)


def state_at(view: dict, k: int) -> dict:
    """The state of tick index ``k`` of a view (negative: from the end), as circuit_svg takes it."""
    n = len(view["t"])
    k = int(np.clip(k if k >= 0 else n + k, 0, n - 1))
    seen = {name: float(values[k]) for name, values in (view.get("seen") or {}).items()}
    return {
        "t_s": float(view["t"][k]), "tick": k, "ns": view["ns"], "np": view["np"],
        "v_group": [float(v) for v in view["v_group"][k]],
        "soc_group": None if view.get("soc") is None else [float(s) for s in view["soc"][k]],
        "i_pack_a": float(view["i_pack_a"][k]), "i_cmd_a": float(view["i_cmd_a"][k]),
        "charge_enable": bool(view["charge_enable"][k] > 0.5), "discharge_enable": bool(view["discharge_enable"][k] > 0.5),
        "trips": {c: bool(view["trips"][k][j] > 0.5) for j, c in enumerate(CHANNELS)},
        "seen": seen,
        "temp_max_c": None if view.get("temp_max_c") is None else float(view["temp_max_c"][k]),
        "temp_min_c": None if view.get("temp_min_c") is None else float(view["temp_min_c"][k]),
    }


def first_change(view: dict) -> Optional[int]:
    """The first tick index at which a FET permission or a protection channel differs from the tick before: the moment
    most runs are looked at for. None when nothing changes."""
    flags = np.column_stack([view["charge_enable"], view["discharge_enable"], view["trips"]])
    changed = np.flatnonzero(np.any(np.diff(flags, axis=0) != 0, axis=1))
    return int(changed[0] + 1) if len(changed) else None


# ----------------------------------------------------------------------------------------------------- the picture
def _num(x, digits: int) -> str:
    if x is None or x != x:
        return "-"
    text = f"{x:.{digits}f}"
    if float(text) == 0:
        text = text.lstrip("-")
    return text.replace("-", "−")                    # a real minus sign


def _text(x, y, s, *, size=13, fill=INK, anchor="start", weight="normal") -> str:
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">'
            f"{escape(str(s))}</text>")


def _tile(x, y, label, value, note="") -> str:
    out = [f'<rect x="{x}" y="{y}" width="160" height="62" rx="3" fill="{PALE}" stroke="{LINE}"/>',
           _text(x + 10, y + 18, label, size=11, fill=MUTED),
           _text(x + 10, y + 44, value, size=22, weight="600")]
    if note:
        out.append(_text(x + 150, y + 56, note, size=10, fill=MUTED, anchor="end"))
    return "".join(out)


def _fet(cx, y, label, closed: bool) -> str:
    colour = BLUE if closed else GREY
    lever = (f'<line x1="{cx - 24}" y1="{y}" x2="{cx + 24}" y2="{y}" stroke="{BLUE}" stroke-width="3"/>' if closed else
             f'<line x1="{cx - 24}" y1="{y}" x2="{cx + 18}" y2="{y - 24}" stroke="{RED}" stroke-width="3"/>')
    return "".join([
        f'<rect x="{cx - 30}" y="{y - 4}" width="60" height="8" fill="#FFFFFF"/>', lever,
        f'<circle cx="{cx - 24}" cy="{y}" r="5" fill="#FFFFFF" stroke="{colour}" stroke-width="2"/>',
        f'<circle cx="{cx + 24}" cy="{y}" r="5" fill="#FFFFFF" stroke="{colour}" stroke-width="2"/>',
        _text(cx, y - 32, label, size=12, anchor="middle", weight="600"),
        f'<circle cx="{cx - 16}" cy="{y + 24}" r="7" fill="{GREEN if closed else GREY}" stroke="#FFFFFF" stroke-width="1.5"/>',
        _text(cx - 4, y + 29, "ON" if closed else "OFF", size=12, fill=GREEN if closed else RED, weight="700"),
    ])


def circuit_svg(state: dict, *, title: str = "", note: str = "") -> str:
    """The picture of one state (state_at) as an SVG text of WIDTH x HEIGHT; ``title`` and ``note`` go into the bar."""
    ns = int(state.get("ns") or len(state.get("v_group") or []) or 1)
    v_group = list(state.get("v_group") or [])
    soc = state.get("soc_group")
    i_pack, i_cmd = float(state.get("i_pack_a") or 0.0), float(state.get("i_cmd_a") or 0.0)
    seen = state.get("seen") or {}
    trips = state.get("trips") or {}
    charge_on, discharge_on = bool(state.get("charge_enable")), bool(state.get("discharge_enable"))
    v_pack = float(sum(v_group)) if v_group else None
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" '
         f'font-family="Segoe UI, system-ui, sans-serif">',
         f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{HEIGHT - 1}" fill="#FFFFFF" stroke="{LINE}"/>',
         f'<rect x="0" y="0" width="{WIDTH}" height="36" fill="{BLUE}"/>',
         _text(14, 24, title or "Closed loop", size=15, fill="#FFFFFF", weight="600"),
         _text(WIDTH - 14, 24, (note + "   " if note else "") + f"t = {_num(state.get('t_s'), 1)} s", size=15, fill="#FFFFFF",
               anchor="end", weight="600")]

    # ---- left: the four values of the pack
    if soc:
        soc_text, soc_note = _num(100.0 * float(np.mean(soc)), 1), (f"{_num(100 * min(soc), 1)} .. {_num(100 * max(soc), 1)}"
                                                                     if max(soc) - min(soc) >= 0.0005 else "")
    else:
        soc_text, soc_note = "-", "not counted"
    if state.get("temp_max_c") is not None:
        temp_text, temp_note = _num(state["temp_max_c"], 1), f"coldest cell {_num(state.get('temp_min_c'), 1)}"
        temp_label = "T hottest cell [°C]"
    else:
        temp_text, temp_note, temp_label = _num(seen.get("temperature_c"), 1), "as the firmware gets it", "T [°C]"
    p += [_tile(16, 56, "V pack [V]", _num(v_pack, 3)),
          _tile(16, 126, "I pack [A]  (+ charge)", _num(i_pack, 2)),
          _tile(16, 196, "SOC [%]", soc_text, soc_note),
          _tile(16, 266, temp_label, temp_text, temp_note)]

    # ---- the pack: one box per series group, the highest group at the + end
    top, bottom, rail_top, rail_bottom = 112, 400, 84, 430
    p += [f'<rect x="210" y="{top}" width="160" height="{bottom - top}" rx="6" fill="#F7FAFE" stroke="{BLUE}" stroke-width="2"/>',
          f'<rect x="274" y="{top - 10}" width="32" height="10" fill="{BLUE}"/>',
          _text(318, top - 2, "+", size=18, fill=BLUE, weight="700"),
          _text(318, bottom + 16, "−", size=18, fill=BLUE, weight="700"),
          _text(290, 62, f"Pack {ns}S{int(state.get('np') or 1)}P", size=12, anchor="middle", weight="600")]
    gap = 6 if ns <= 8 else 3
    h = min(58.0, (bottom - top - 16 - gap * (ns - 1)) / ns)
    block = ns * h + gap * (ns - 1)
    y0 = top + (bottom - top - block) / 2
    small = h < 30
    for row in range(ns):
        g = ns - 1 - row                                  # group index from 0; drawn from the + end down
        y = y0 + row * (h + gap)
        p.append(f'<rect x="222" y="{y:.1f}" width="136" height="{h:.1f}" rx="3" fill="#FFFFFF" stroke="{LINE}"/>')
        v = v_group[g] if g < len(v_group) else None
        label = f"G{g + 1}"
        size = 10 if small else 12
        ty = y + h / 2 + (3.5 if small else -2)
        p.append(_text(230, f"{ty:.1f}", label, size=size, fill=MUTED, weight="600"))
        p.append(_text(350 if small or not soc else 300, f"{ty:.1f}", f"{_num(v, 3)} V", size=size + (0 if small else 1),
                       anchor="end", weight="600"))
        if soc and g < len(soc):
            if small:
                p.append(_text(296, f"{ty:.1f}", f"{_num(100 * soc[g], 0)}%", size=size, fill=MUTED, anchor="end"))
            else:
                p.append(_text(350, f"{ty:.1f}", f"{_num(100 * soc[g], 1)} %", size=11, fill=MUTED, anchor="end"))
                frac = float(np.clip(soc[g], 0.0, 1.0))
                p.append(f'<rect x="230" y="{y + h - 12:.1f}" width="120" height="6" rx="2" fill="{PALE}"/>')
                p.append(f'<rect x="230" y="{y + h - 12:.1f}" width="{120 * frac:.1f}" height="6" rx="2" fill="{BLUE}"/>')

    # ---- the power path: + rail with the two FETs, the load, the - rail
    wire = f'stroke="{BLUE}" stroke-width="3" fill="none"'
    p += [f'<path d="M290 {top - 10} V{rail_top} H860 V190" {wire}/>',
          f'<path d="M290 {bottom} V{rail_bottom} H860 V300" {wire}/>',
          _fet(505, rail_top, "Charge FET", charge_on), _fet(645, rail_top, "Discharge FET", discharge_on)]
    flowing = abs(i_pack) >= 0.005
    direction = "discharge" if i_pack < 0 else "charge"
    if flowing:
        x1, x2 = (345, 425) if i_pack < 0 else (425, 345)
        tip = x2 - 12 if i_pack < 0 else x2 + 12
        p += [f'<line x1="{x1}" y1="{rail_top - 14}" x2="{x2}" y2="{rail_top - 14}" stroke="{INK}" stroke-width="2"/>',
              f'<path d="M{x2} {rail_top - 14} L{tip} {rail_top - 20} L{tip} {rail_top - 8} Z" fill="{INK}"/>']
    p.append(_text(385, rail_top + 22, f"{_num(i_pack, 2)} A" + (f" ({direction})" if flowing else " (no current)"), size=12,
                   anchor="middle", weight="600"))
    kind = "Load" if i_cmd < -0.0005 else ("Charger" if i_cmd > 0.0005 else "No request")
    p += [f'<rect x="790" y="190" width="140" height="110" rx="4" fill="#FFFFFF" stroke="{BLUE}" stroke-width="2"/>',
          _text(860, 236, kind, size=17, anchor="middle", weight="700"),
          _text(860, 262, f"request {_num(i_cmd, 2)} A", size=12, fill=MUTED, anchor="middle")]

    # ---- the firmware: what it saw, what it allows, what is tripped
    fx, fy, fw, fh = 440, 178, 290, 200
    p += [f'<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="4" fill="{PALE}" stroke="{BLUE}" stroke-width="2"/>',
          f'<rect x="{fx}" y="{fy}" width="{fw}" height="26" rx="4" fill="{BLUE}"/>',
          _text(fx + fw / 2, fy + 18, "BMS firmware (DUT)", size=13, fill="#FFFFFF", anchor="middle", weight="600"),
          f'<path d="M505 {fy} V{rail_top + 36}" stroke="{MUTED}" stroke-width="1.5" stroke-dasharray="5 4" fill="none"/>',
          f'<path d="M645 {fy} V{rail_top + 36}" stroke="{MUTED}" stroke-width="1.5" stroke-dasharray="5 4" fill="none"/>',
          f'<path d="M370 {fy + 60} H{fx}" stroke="{MUTED}" stroke-width="1.5" stroke-dasharray="5 4" fill="none"/>',
          _text(405, fy + 54, "V, I, T", size=11, fill=MUTED, anchor="middle")]
    rows = (("V max seen", seen.get("max_group_voltage_v"), 3, "V"), ("V min seen", seen.get("min_group_voltage_v"), 3, "V"),
            ("I seen", seen.get("pack_current_a"), 2, "A"), ("T seen", seen.get("temperature_c"), 1, "°C"))
    for k, (label, value, digits, unit) in enumerate(rows):
        y = fy + 50 + k * 24
        p += [_text(fx + 16, y, label, size=12, fill=MUTED), _text(fx + fw - 16, y, f"{_num(value, digits)} {unit}", size=14,
                                                                 anchor="end", weight="600")]
    chip_w = (fw - 32 - 5 * 6) / 6
    for k, name in enumerate(CHANNELS):
        on = bool(trips.get(name))
        x = fx + 16 + k * (chip_w + 6)
        p += [f'<rect x="{x:.1f}" y="{fy + fh - 40}" width="{chip_w:.1f}" height="24" rx="3" fill="{RED if on else "#FFFFFF"}" '
              f'stroke="{RED if on else LINE}"/>',
              _text(f"{x + chip_w / 2:.1f}", fy + fh - 23, name, size=11, fill="#FFFFFF" if on else GREY, anchor="middle", weight="700")]
    tripped = [c for c in CHANNELS if trips.get(c)]
    p.append(_text(fx + fw / 2, fy + fh + 18, ("tripped: " + ", ".join(tripped)) if tripped else "no protection channel tripped",
                   size=12, fill=RED if tripped else MUTED, anchor="middle", weight="600" if tripped else "normal"))
    p.append("</svg>")
    return "".join(p)
