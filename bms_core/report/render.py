"""Build a self-contained HTML verification report.

Inputs are evidence files the platform already writes (nothing is re-judged here):
suite_result.json files (Tier A and Tier B suites), RUN-* folders (run_record.json +
signals.csv [+ plant.csv] for Tier A/B runs), the mutation kill matrix JSON, the plant
files and the requirement set the verdicts refer to. The traceability matrix is aggregated
per requirement from the stored check verdicts (bms_core/evidence/trace.py), so older
suite files render per requirement too. Plots are rendered with matplotlib and embedded
as base64.
"""

from __future__ import annotations

import base64
import collections
import io
import json
import os
import platform
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape

from bms_core import __version__

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIR = Path(__file__).parent / "templates"
VERDICT_ORDER = {"FAIL": 0, "INCONCLUSIVE": 1, "PASS": 2}


# ----------------------------------------------------------------------------- helpers
def _load_json(p: Path) -> dict:
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def _short(h: Optional[str], n: int = 12) -> str:
    return (h or "")[:n]


def _compact(obj, limit: int = 160) -> str:
    if obj is None:
        return ""
    s = json.dumps(obj, default=str, separators=(",", ":"))
    return s if len(s) <= limit else s[: limit - 3] + "..."


def _read_csv_columns(path: Path) -> dict:
    import csv
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return {}
    return {k: [float(r[k]) for r in rows] for k in rows[0].keys()}


COMMAND_RULES = ROOT / "contracts" / "signals_csv" / "1" / "commands_columns.yaml"
#: the report values the run plot draws as lines (column of report.csv, label) and as rows (column, label, top level)
REPORT_LINES = (("rpt_charge_voltage_v", "charge voltage asked of a charger [V]"),
                ("rpt_charge_current_a", "charge current asked of a charger [A]"),
                ("rpt_charge_limit_a", "charge limit [A]"), ("rpt_discharge_limit_a", "discharge limit [A]"))
REPORT_ROWS = (("rpt_fault_pin", "fault pin", 1.0), ("rpt_power_mode", "power mode", 2.0),
               ("rpt_heater_drive", "heater", 1.0), ("rpt_fan_drive", "fan", 1.0), ("rpt_balancing_active", "balancing", 1.0))
ROW_PITCH = 1.6     # a row is 1 high; the gap keeps a level of 1 apart from the 0 of the row above it
MAX_CELL_TEMPERATURE_LINES = 12     # a pack with more cell temperatures is drawn as their range, not a line per cell


def command_defaults() -> dict:
    """The default of each command column, from the column rules of commands.csv (contract C14, part 1.2). Empty when
    the rules cannot be read; the run plot then draws every command that has a value."""
    try:
        rules = yaml.safe_load(COMMAND_RULES.read_text(encoding="utf-8"))
        return {c["name"]: float(c["default"]) for c in rules["columns"] if "default" in c}
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        return {}


def _draw_rows(ax, x, rows) -> None:
    """Stacked rows, one per (label, values, top): a level between 0 and ``top`` gets a row of its own. With ``top``
    None a row whose values leave 0 .. 1 is scaled to its own range, and its label then names that range."""
    ticks, labels = [], []
    for j, (label, values, top) in enumerate(rows):
        low, high = 0.0, float(top or 1.0)
        finite = [v for v in values if v == v]
        if top is None and finite and (min(finite) < 0.0 or max(finite) > 1.0):
            low, high = min(finite), max(finite)
            label = f"{label} ({low:g} .. {high:g})"
        span = (high - low) or 1.0
        ax.step(x, [(v - low) / span + ROW_PITCH * j for v in values], where="post", lw=1.2, label=label)
        ticks.append(ROW_PITCH * j + 0.5)
        labels.append(label)
    ax.set_yticks(ticks)
    ax.set_yticklabels(labels, fontsize=7)
    ax.set_ylim(-0.2, ROW_PITCH * (len(ticks) - 1) + 1.2)       # every row shows its whole band, also at a constant level
    ax.grid(alpha=0.3)


# ----------------------------------------------------------------------------- requirement set
def reqset_context(reqset_path: Optional[Path]) -> Optional[dict]:
    if not reqset_path:
        return None
    from bms_core.requirements import load_requirement_set
    rs = load_requirement_set(reqset_path)
    rows = []
    for r in rs.requirements:
        d = r.data
        thr = ""
        if d.get("kind") == "trip":
            c = d["condition"]
            thr = f"{c['signal']} {c['operator']} {c['threshold']['value']} {c['threshold'].get('unit', '')}"
            if d.get("recovery"):
                rc = d["recovery"]["condition"]
                thr += f"; recover {rc['operator']} {rc['threshold']['value']} (N={d['qualification'].get('ticks')}, M={d['recovery'].get('ticks')})"
        elif d.get("kind") == "outcome" and d.get("bound"):
            b = d["bound"]
            thr = f"{b['signal']} {b['operator']} {b['value']} {b.get('unit', '')}"
        elif d.get("kind") == "fet":
            thr = "; ".join(f"{k} = {v}" for k, v in (d.get("formula") or {}).items())
        rows.append({"id": r.id, "title": d.get("title", ""), "channel": d.get("channel", ""), "kind": d.get("kind", ""),
                     "status": r.effective_status, "usable": r.usable, "spec": thr, "problems": "; ".join(r.problems)})
    summ = rs.summary()
    return {"id": rs.id, "version": rs.version, "sha256": rs.sha256, "path": str(rs.path), "ts_s": rs.ts_s,
            "count": summ["count"], "by_status": summ["by_status"], "rows": rows, "obj": rs}


def _thresholds_for(rs_ctx: Optional[dict], req_ids: Iterable[str]) -> dict:
    """{signal: [(label, value), ...]} for drawing threshold lines of the verified trip requirements."""
    out: dict = collections.defaultdict(list)
    if not rs_ctx:
        return out
    rs = rs_ctx["obj"]
    for rid in req_ids:
        try:
            d = rs.by_id(rid).data
        except KeyError:
            continue
        if d.get("kind") == "trip":
            c = d["condition"]
            out[c["signal"]].append((f"{d['channel']} trip", float(c["threshold"]["value"])))
            if d.get("recovery"):
                rc = d["recovery"]["condition"]
                out[rc["signal"]].append((f"{d['channel']} rec", float(rc["threshold"]["value"])))
        elif d.get("kind") == "outcome" and d.get("bound"):
            b = d["bound"]
            out[b["signal"]].append((f"bound {b['operator']} {b['value']}", float(b["value"])))
    return out


# ----------------------------------------------------------------------------- plots
def plot_run(run_dir: Path, record: dict, rs_ctx: Optional[dict]) -> Optional[str]:
    """Run plot (base64 PNG): group voltages and what the DUT saw, current, temperature, trips, FET permissions, and for a
    closed-loop run with a plant log a group-SOC panel. The SOC is not logged by the plant: it is derived from the logged
    pack current with the rule the plant validity gate uses (bms_core/oracle/plant_validity.py: Coulomb counting from the
    job's initial SOCs, pack current shared equally by the Np cells, stage capacity from result.json), and the panel says
    so.

    The temperature panel (for every log with a temperature column) draws the temperature the DUT saw and, in a
    closed-loop run, the temperature of the virtual pack: the columns a pack with a thermal model logs (plant.csv,
    ``temp_cell_<k>_<j>_c`` and ``temp_amb_c``, the names reserved by contracts/plant_csv/1), or without such columns the
    one fixed temperature of the job, labelled as fixed. Today's pack has no thermal model.

    A run of a DUT with the optional telemetry entry has a telemetry.csv (what the firmware itself has, for example the
    registers of a gauge IC it read over a bus). Its values are drawn over the DUT inputs, with a panel of the difference
    between both; in a closed-loop run the state of charge the firmware has is drawn in the SOC panel. The level of the
    supply-hold pin the firmware reports is drawn in the FET panel, whose title then names the first times at which it
    changes. These lines are run information: no check reads them.

    A run of a DUT with the optional command entry has a commands.csv (what reached the pack from outside), and a run of
    a DUT with the optional report entry a report.csv (what the firmware sent out). The commands that leave their default
    at some tick are drawn as rows; of the report, the requests and limits are drawn as lines and the flags as rows, with
    a row that shows whether the alive counter moves. No check reads these either."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return None
    run_dir = Path(run_dir)
    sig_path = run_dir / "signals.csv"
    if not sig_path.exists():
        return None
    sig = _read_csv_columns(sig_path)
    plant = _read_csv_columns(run_dir / "plant.csv") if (run_dir / "plant.csv").exists() else {}
    fw = _read_csv_columns(run_dir / "telemetry.csv") if (run_dir / "telemetry.csv").exists() else {}

    def _fw(name: str) -> Optional[list]:
        """A telemetry column, or None when the run has none or the firmware reported no value in it."""
        values = fw.get(name)
        if not values or "t" not in fw or all(v != v for v in values):
            return None
        return values

    def _pack_temperature() -> Optional[float]:
        """The fixed temperature of the virtual pack of a closed-loop run (job.pack.temperature_c); None for a host run."""
        if not plant:
            return None
        try:
            job = _load_json(run_dir / "job.json") if (run_dir / "job.json").exists() else {}
        except (OSError, ValueError):
            job = {}
        pack = job.get("pack") or (record.get("scenario") or {}).get("pack") or {}
        try:
            return float(pack.get("temperature_c"))
        except (TypeError, ValueError):
            return None

    thr = _thresholds_for(rs_ctx, record.get("scenario", {}).get("verifies", []))
    faults = record.get("scenario", {}).get("faults", []) or []
    ts = record.get("harness", {}).get("ts_s", 0.1)

    def _derived_group_soc() -> Optional[dict]:
        """Per-group SOC from the plant log with the validity gate's equal-sharing rule; None when the run has no plant
        current, no pack section or no stage capacity (Tier A runs, engine errors, records older than the capacity field)."""
        if not plant or "t" not in plant or "i_pack_a" not in plant or len(plant["t"]) < 2:
            return None
        try:
            job = _load_json(run_dir / "job.json") if (run_dir / "job.json").exists() else {}
            res = _load_json(run_dir / "result.json") if (run_dir / "result.json").exists() else {}
        except (OSError, ValueError):
            return None
        pack = job.get("pack") or (record.get("scenario") or {}).get("pack") or {}
        cap = res.get("cell_capacity_ah") or (record.get("engine") or {}).get("cell_capacity_ah")
        try:
            cap = float(cap)
            np_cells = int(pack.get("np") or 1)
        except (TypeError, ValueError):
            return None
        if not pack or not cap > 0 or np_cells < 1:
            return None
        try:        # the gate's own Coulomb counting, so the panel and the gate cannot drift apart
            from bms_core.oracle.plant_validity import _charge_fraction, group_initial_socs, unequal_cells
        except ImportError:
            return None
        dq = _charge_fraction(plant, cap, np_cells)
        groups = group_initial_socs(pack)
        lines = [(group, s0, [s0 + float(d) for d in dq]) for group, socs in groups for s0 in socs]
        circulating, split = unequal_cells(pack)
        return {"lines": lines, "capacity_ah": cap, "np": np_cells, "circulating": bool(circulating), "split": bool(split),
                "several_per_group": any(len(socs) > 1 for _, socs in groups)}

    soc = _derived_group_soc()
    fw_vmax, fw_vmin, fw_i = _fw("fw_max_group_voltage_v"), _fw("fw_min_group_voltage_v"), _fw("fw_pack_current_a")
    has_temp = "temperature_c" in sig
    fw_temp = _fw("fw_temperature_c") if has_temp else None
    fw_soc = _fw("fw_soc_pct") if soc else None
    # firmware value minus DUT input, in mV, mA and mK: the firmware's own measurement path (rounding, range, stale values)
    fw_diff = [(label, [1000.0 * (a - b) for a, b in zip(values, sig[col])])
               for label, values, col in (("vmax [mV]", fw_vmax, "max_group_voltage_v"), ("vmin [mV]", fw_vmin, "min_group_voltage_v"),
                                          ("current [mA]", fw_i, "pack_current_a"), ("temperature [mK]", fw_temp, "temperature_c"))
               if values is not None and col in sig and len(values) == len(sig[col])]

    def _valued(table: dict, name: str) -> bool:
        return "t" in table and any(v == v for v in table.get(name) or [])

    # what reached the pack from outside: the commands that leave their default at some tick
    cmd = _read_csv_columns(run_dir / "commands.csv") if (run_dir / "commands.csv").exists() else {}
    defaults = command_defaults()
    cmd_rows = [(name[4:], cmd[name], None) for name in cmd
                if name.startswith("cmd_") and _valued(cmd, name)
                and (name not in defaults or any(v == v and v != defaults[name] for v in cmd[name]))]
    # what the firmware sent out: requests and limits as lines, flags as rows
    rpt = _read_csv_columns(run_dir / "report.csv") if (run_dir / "report.csv").exists() else {}
    rpt_lines = [(label, rpt[col]) for col, label in REPORT_LINES if _valued(rpt, col)]
    rpt_rows = [(label, rpt[col], top) for col, label, top in REPORT_ROWS if _valued(rpt, col)]
    if _valued(rpt, "rpt_alive_counter"):
        counter = rpt["rpt_alive_counter"]
        moves = [1.0 if counter[0] == counter[0] else float("nan")]
        moves += [float("nan") if b != b else (1.0 if a != b else 0.0) for a, b in zip(counter, counter[1:])]
        rpt_rows.insert(0, ("alive", moves, 1.0))
    rpt_rows += [(name[4:].replace("_", " "), rpt[name], None) for name in rpt if name.startswith("rpt_spare_") and _valued(rpt, name)]
    n_ax = 4 + bool(has_temp) + bool(soc) + bool(fw_diff) + bool(cmd_rows) + bool(rpt_lines) + bool(rpt_rows)
    fig, axes = plt.subplots(n_ax, 1, figsize=(9.5, 8.2 + 1.9 * (n_ax - 4)), sharex=True, constrained_layout=True)
    t = sig["t"]
    ax = axes[0]
    groups = sorted((k for k in plant if k.startswith("v_group_")),
                    key=lambda k: (0, int(k[8:])) if k[8:].isdigit() else (1, k))      # group 2 before group 10
    for g in groups:
        ax.plot(plant["t"], plant[g], lw=1.0, alpha=0.8, label=g.replace("v_group_", "group "))
    ax.step(t, sig["max_group_voltage_v"], where="post", lw=1.2, color="k", label="vmax seen by DUT")
    ax.step(t, sig["min_group_voltage_v"], where="post", lw=1.2, color="0.45", ls="--", label="vmin seen by DUT")
    if fw_vmax is not None:
        ax.step(fw["t"], fw_vmax, where="post", lw=1.0, color="tab:green", ls=":", label="vmax as the firmware has it")
    if fw_vmin is not None:
        ax.step(fw["t"], fw_vmin, where="post", lw=1.0, color="tab:olive", ls=":", label="vmin as the firmware has it")
    for label, v in thr.get("max_group_voltage_v", []) + thr.get("min_group_voltage_v", []):
        ax.axhline(v, color="r" if "trip" in label or "bound" in label else "orange", ls=":", lw=1, label=label)
    ax.set_ylabel("V")
    ax.legend(fontsize=7, ncol=3, loc="best")
    ax.grid(alpha=0.3)
    ax = axes[1]
    if "i_pack_a" in plant:
        ax.plot(plant["t"], plant["i_pack_a"], lw=1.0, label="pack current (plant)")
    if "i_cmd_a" in plant:
        ax.step(plant["t"], plant["i_cmd_a"], where="post", lw=0.8, ls="--", label="applied command")
    ax.step(t, sig["pack_current_a"], where="post", lw=1.2, color="k", label="current seen by DUT")
    if fw_i is not None:
        ax.step(fw["t"], fw_i, where="post", lw=1.0, color="tab:green", ls=":", label="current as the firmware has it")
    for label, v in thr.get("pack_current_a", []):
        ax.axhline(v, color="r" if "trip" in label else "orange", ls=":", lw=1, label=label)
    ax.set_ylabel("A")
    ax.legend(fontsize=7, ncol=3, loc="best")
    ax.grid(alpha=0.3)
    k_ax = 2
    if has_temp:
        ax = axes[k_ax]
        k_ax += 1
        # the pack itself: what a pack with a thermal model logs, else the one fixed temperature of the job
        pack_columns = sorted(k for k in plant if k.startswith("temp_cell_") or k == "temp_amb_c")
        cell_columns = [k for k in pack_columns if k != "temp_amb_c"]
        if len(cell_columns) > MAX_CELL_TEMPERATURE_LINES:
            # a large pack: the range of the cell temperatures and its two edges instead of a line per cell
            import numpy as np
            stack = np.vstack([np.asarray(plant[k], dtype=float) for k in cell_columns])
            ax.fill_between(plant["t"], stack.min(axis=0), stack.max(axis=0), color="tab:blue", alpha=0.2,
                            label=f"range of the {len(cell_columns)} cell temperatures")
            ax.plot(plant["t"], stack.max(axis=0), lw=1.0, color="tab:red", label="hottest cell")
            ax.plot(plant["t"], stack.min(axis=0), lw=1.0, color="tab:blue", label="coldest cell")
            pack_columns = [k for k in pack_columns if k == "temp_amb_c"]
        for column in pack_columns:
            ax.plot(plant["t"], plant[column], lw=1.0, alpha=0.8, label=column)
        pack_temperature = None if pack_columns else _pack_temperature()
        if pack_temperature is not None:
            ax.plot([t[0], t[-1]], [pack_temperature, pack_temperature], lw=1.0, color="tab:blue",
                    label="pack temperature (fixed: no thermal model)")
        ax.step(t, sig["temperature_c"], where="post", lw=1.2, color="k", label="temperature seen by DUT")
        if fw_temp is not None:
            ax.step(fw["t"], fw_temp, where="post", lw=1.0, color="tab:green", ls=":", label="temperature as the firmware has it")
        for label, v in thr.get("temperature_c", []):
            ax.axhline(v, color="r" if "trip" in label else "orange", ls=":", lw=1, label=label)
        ax.set_ylabel("degC")
        ax.legend(fontsize=7, ncol=3, loc="best")
        ax.grid(alpha=0.3)
    if soc:
        ax = axes[k_ax]
        k_ax += 1
        for group, s0, values in soc["lines"]:
            ax.plot(plant["t"], values, lw=1.0,
                    label=f"group {group}" + (f" (cells from SOC {s0:g})" if soc["several_per_group"] else ""))
        if fw_soc is not None:
            ax.step(fw["t"], [v / 100.0 for v in fw_soc], where="post", lw=1.2, color="k", ls=":",
                    label="state of charge as the firmware has it")
        note = (f"group SOC: derived (equal current sharing), not logged by the plant; "
                f"stage capacity {soc['capacity_ah']:.3f} Ah x Np {soc['np']}")
        if soc["circulating"]:
            note += "; cells of a group differ in initial SOC or OCV, so currents circulate and this is no bound"
        elif soc["split"]:
            note += "; approximate: the cells differ in capacity / resistance / time constant"
        ax.set_title(note, fontsize=7, loc="left")
        ax.set_ylabel("SOC")
        ax.legend(fontsize=7, ncol=min(6, max(1, len(soc["lines"]))), loc="best")
        ax.grid(alpha=0.3)
    if fw_diff:
        ax = axes[k_ax]
        k_ax += 1
        for label, values in fw_diff:
            ax.step(fw["t"], values, where="post", lw=1.0, label=label)
        ax.set_title("value the firmware has minus the DUT input", fontsize=7, loc="left")
        ax.set_ylabel("mV, mA, mK")
        ax.legend(fontsize=7, ncol=4, loc="best")
        ax.grid(alpha=0.3)
    if cmd_rows:
        ax = axes[k_ax]
        k_ax += 1
        _draw_rows(ax, cmd["t"], cmd_rows)
        ax.set_title("what reached the pack from outside (the commands that leave their default)", fontsize=7, loc="left")
        ax.set_ylabel("command")
    if rpt_lines:
        ax = axes[k_ax]
        k_ax += 1
        for label, values in rpt_lines:
            ax.step(rpt["t"], values, where="post", lw=1.2, label=label)
        ax.set_title("what the firmware sent out: requests and limits", fontsize=7, loc="left")
        ax.set_ylabel("V, A")
        ax.legend(fontsize=7, ncol=2, loc="best")
        ax.grid(alpha=0.3)
    if rpt_rows:
        ax = axes[k_ax]
        k_ax += 1
        _draw_rows(ax, rpt["t"], rpt_rows)
        ax.set_title("what the firmware sent out: flags (alive: the alive counter moves; power mode: 0 run, 1 low power, 2 shut down)",
                     fontsize=7, loc="left")
        ax.set_ylabel("report")
    ax = axes[k_ax]
    chans = [c for c in ("cov", "cuv", "occ", "ocd", "ot", "ut") if f"trip_{c}" in sig]
    for j, c in enumerate(chans):
        ax.step(t, [v + 1.2 * j for v in sig[f"trip_{c}"]], where="post", lw=1.2, label=c.upper())
    ax.set_yticks([1.2 * j + 0.5 for j in range(len(chans))])
    ax.set_yticklabels([c.upper() for c in chans], fontsize=7)
    ax.set_ylabel("trip")
    ax.grid(alpha=0.3)
    ax = axes[k_ax + 1]
    ax.step(t, sig["charge_enable"], where="post", lw=1.2, label="charge_enable")
    ax.step(t, [v - 1.2 for v in sig["discharge_enable"]], where="post", lw=1.2, label="discharge_enable")
    fet_ticks, fet_labels = [-0.7, 0.5], ["discharge", "charge"]
    fw_hold = _fw("fw_supply_hold")
    if fw_hold is not None:
        # the level of the supply-hold pin as the firmware reports it: 0 once a board has let its own supply go
        ax.step(fw["t"], [v - 2.4 for v in fw_hold], where="post", lw=1.2, color="tab:green", ls=":",
                label="supply hold as the firmware has it")
        fet_ticks, fet_labels = [-1.9] + fet_ticks, ["supply hold"] + fet_labels
        changes = [f"{a:g} -> {b:g} at t = {tk:g} s" for a, b, tk in zip(fw_hold, fw_hold[1:], fw["t"][1:])
                   if a == a and b == b and a != b]
        if changes:
            ax.set_title("supply hold as the firmware has it: " + ", ".join(changes[:3]) + (", ..." if len(changes) > 3 else ""),
                         fontsize=7, loc="left")
    ax.set_yticks(fet_ticks)
    ax.set_yticklabels(fet_labels, fontsize=7)
    ax.set_ylabel("FET")
    ax.set_xlabel("time [s]")
    ax.grid(alpha=0.3)
    for f in faults:
        t0 = f.get("t0_s", f.get("t0_tick", 0) * ts)
        t1 = f.get("t1_s", f.get("t1_tick", 0) * ts)
        for a in axes:
            a.axvspan(t0, min(t1, t[-1]), color="purple", alpha=0.08)
        axes[0].text(t0, axes[0].get_ylim()[1], f" fault: {f.get('type')} on {f.get('signal')}", fontsize=7, va="top", color="purple")
    fig.suptitle(f"{record.get('scenario', {}).get('id', '')} ({record.get('run_id', '')}, tier {record.get('tier', '')})", fontsize=10)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=105)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


LLVM_METRICS = ("line", "region", "branch", "mcdc", "function")


def coverage_rows(cov: Optional[dict]) -> list[dict]:
    """Normalise a coverage block (engine result or union JSON) into rows with percentages. A block of LLVM coverage
    (``tool`` "llvm": the Python engine with a clang build, addition of 2026-11-22) gives rows of its own metrics, marked
    with the tool, since they are counted otherwise; a block of Simulink Coverage gives the rows it always gave."""
    if not cov or cov.get("status") != "ok":
        return []
    files = cov.get("files") or []
    if isinstance(files, dict):
        files = [files]
    llvm = cov.get("tool") == "llvm"
    rows = []
    for f in files:
        row = {"file": f.get("file", "")}
        for m in (LLVM_METRICS if llvm else ("statement", "decision", "condition", "mcdc")):
            v = f.get(m) or {}
            ex, tot = v.get("executed"), v.get("total")
            row[m] = f"{ex}/{tot} ({100 * ex / tot:.0f} %)" if tot else "n/a"
        if llvm:
            row["tool"] = "llvm"
        rows.append(row)
    return rows


def identification_context(study_json: Optional[Path]) -> Optional[dict]:
    """Stage table of the incremental identification study (+ overlay plot if present)."""
    if not study_json or not Path(study_json).exists():
        return None
    d = _load_json(Path(study_json))
    stages = _as_list(d.get("stages"))

    def _metrics(s: dict) -> dict:
        cap = s.get("capacity_error_pct")
        return {"rmse": f"{_num(s.get('rmse_mv')):.1f}", "max": f"{_num(s.get('max_abs_mv')):.1f}",
                "cap": "n/a" if cap is None else f"{cap:+.2f}", "pass": bool(s.get("pass"))}

    # study.holdouts (array form) or the legacy scalar study.holdout; the first one is the primary hold-out
    holdouts = _as_list(d.get("holdouts")) or _as_list(d.get("holdout"))
    for j, h in enumerate(holdouts, 1):
        h.setdefault("label", "holdout" if j == 1 else f"holdout_{j}")
        dur = h.get("duration_s")
        h["duration_txt"] = f"{float(dur):.0f}" if isinstance(dur, (int, float)) else "?"
        soc0 = h.get("soc0")
        h["soc0_txt"] = f"{float(soc0):.4g}" if isinstance(soc0, (int, float)) else "?"
    primary = holdouts[0] if holdouts else {}
    rows = []
    for s in stages:
        row = {"stage": s.get("stage"), "data_used": s.get("data_used", ""), "model": s.get("model", ""), **_metrics(s)}
        per = _as_list(s.get("holdouts"))
        row["holdouts"] = [{"label": h.get("label") or (holdouts[j]["label"] if j < len(holdouts) else f"holdout_{j + 1}"),
                            "id": h.get("id") or (holdouts[j].get("id") if j < len(holdouts) else None) or "",
                            "n_samples": h.get("n_samples"), **_metrics(h)} for j, h in enumerate(per)]
        rows.append(row)
    folder = Path(study_json).parent
    png = folder / "study_overlay.png"
    plot = base64.b64encode(png.read_bytes()).decode("ascii") if png.exists() else None
    extra_plots = []
    for j, h in enumerate(holdouts[1:], 2):
        p = folder / f"study_overlay_{j}.png"
        if p.exists():
            extra_plots.append({"label": h.get("label"), "plot": base64.b64encode(p.read_bytes()).decode("ascii")})
    c = d.get("criteria") or {}
    first_pass = d.get("first_stage_passing") or "none"
    # hold-outs the first passing stage does NOT meet (shown next to the tables and in the limitations)
    missed = [h["label"] for r in rows if r["stage"] == first_pass for h in r["holdouts"] if not h["pass"]]
    missed_by_stage = {r["stage"]: [h["label"] for h in r["holdouts"] if not h["pass"]] for r in rows}
    citations = _data_citations(folder / "provenance.json")
    return {"label": d.get("label", ""), "created": d.get("created_utc", ""), "rows": rows, "plot": plot, "extra_plots": extra_plots,
            "first_pass": first_pass, "path": str(study_json),
            "criteria": f"RMSE <= {c.get('rmse_mv')} mV, max |error| <= {c.get('max_abs_mv')} mV, |capacity error| <= {c.get('capacity_pct')} % (SOC 10-90 %)",
            "holdout": primary, "holdouts": holdouts, "n_holdouts": len(holdouts), "first_pass_missed": missed,
            "missed_by_stage": missed_by_stage,
            "citations": citations, "citation": " ".join(citations) or None,
            "licence_url": CC_BY_4_URL if any("CC BY 4.0" in c for c in citations) else "",
            "envelopes": _derived_envelopes(folder)}


def _derived_envelopes(folder: Path) -> list[dict]:
    """Validity envelopes written by bms_engine.ident.derive_envelope (envelope_s<k>.json next to the study), with the
    evidence pairs and, per SOC region, which counted hold-outs pass and fail (the rule is a union, so both are shown)."""
    out = []
    for f in sorted(folder.glob("envelope_s*.json")):
        try:
            e = _load_json(f)
        except (OSError, ValueError):
            continue
        evidence = []
        for v in _as_list(e.get("evidence")):
            evidence.append({"holdout": v.get("holdout", "?"), "region": v.get("region", "?"),
                             "rmse": f"{_num(v.get('rmse_mv')):.2f}", "max": f"{_num(v.get('max_abs_mv')):.2f}",
                             "duration": f"{_num(v.get('duration_s')):.0f}",
                             "c_rate": f"{_num(v.get('c_rate_min')):+.3f}..{_num(v.get('c_rate_max')):+.3f}"})
        regions = []
        for reg in ("bottom", "core", "top"):
            counted = [a for a in _as_list(e.get("assessed")) if a.get("region") == reg
                       and "no samples" not in str(a.get("reason", "")) and _num(a.get("duration_s")) >= 60]
            if not counted:
                continue
            regions.append({"region": reg, "n": len(counted),
                            "pass": [a.get("holdout", "?") for a in counted if a.get("passes")],
                            "fail": [a.get("holdout", "?") for a in counted if not a.get("passes")]})
        strict = [r["region"] for r in regions if not r["fail"]]
        out.append({"stage": e.get("stage", f.stem), "file": f.name, "empty": bool(e.get("empty")),
                    "soc": _fmt_range(e.get("soc")), "current": _fmt_range(e.get("current_c_rate")),
                    "temperature": _fmt_range(e.get("temperature_c")), "rule": e.get("rule", ""),
                    "evidence": evidence, "regions": regions, "strict_regions": strict,
                    "excluded": [f"{x.get('holdout', '?')} ({x.get('reason', '')})" for x in _as_list(e.get("excluded"))]})
    return out


# Data citations exactly as the engine writes them (bms_engine.data.citation without a role: authors, year, exact Zenodo record
# title, "[data set]. Zenodo.", DOI link, "Licence CC BY 4.0."), used only for a study whose provenance.json carries no
# datasets[].citation (studies written before 2026-11-02); otherwise the engine's own string (with the role) is shown as written.
_DATA_CITATIONS = {
    "10.5281/zenodo.7235858": (
        "Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: \"Lithium-ion battery degradation: "
        "measuring rapid loss of active silicon in silicon-graphite composite electrodes\" [data set]. Zenodo. "
        "https://doi.org/10.5281/zenodo.7235858. Licence CC BY 4.0."),
    "10.5281/zenodo.10637534": (
        "Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: \"Lithium-ion battery degradation: "
        "comprehensive cycle ageing data and analysis for commercial 21700 cells\" [data set]. Zenodo. "
        "https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0."),
    "10.5281/zenodo.23627601": (
        "Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed neural networks "
        "solving the Single Particle Model with Electrolyte [data set]. Zenodo. https://doi.org/10.5281/zenodo.23627601. "
        "Licence CC BY 4.0."),
    "10.5281/zenodo.4032561": (
        "Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E. (2020). Experimental data for "
        "\"Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models\" [data set]. "
        "Zenodo. https://doi.org/10.5281/zenodo.4032561. Licence CC BY 4.0."),
}
CC_BY_4_URL = "https://creativecommons.org/licenses/by/4.0/"


def _data_citations(provenance_json: Path) -> list[str]:
    """Citations of every measurement data set behind a study (CC BY 4.0 attribution), from the provenance.json next to it:
    its `datasets` array (one entry per DOI) or, for older studies, the single `doi`. An entry's `citation` (the engine's
    string, bms_engine.data.citation with the data set's role and paper DOI) is shown exactly as written; entries without one
    get the engine string of their DOI (_DATA_CITATIONS) or the fields they carry, plus what they were used for."""
    if not provenance_json.exists():
        return []
    p = _load_json(provenance_json)
    entries = _as_list(p.get("datasets")) or [{"doi": p.get("doi"), "paper_doi": p.get("paper_doi"), "dataset": p.get("dataset")}]
    out = []
    for ds in entries:
        doi = ds.get("doi")
        if isinstance(ds.get("citation"), str) and ds["citation"].strip():
            out.append(ds["citation"].strip())          # the engine string, role included: nothing appended
            continue
        if doi in _DATA_CITATIONS:
            txt = _DATA_CITATIONS[doi]
            if ds.get("paper_doi"):
                txt += f" Paper doi {ds['paper_doi']}."
        else:
            parts = [str(ds[k]) for k in ("dataset",) if ds.get(k)]
            if doi:
                parts.append(f"https://doi.org/{doi}")
            if ds.get("paper_doi"):
                parts.append(f"paper doi {ds['paper_doi']}")
            if ds.get("licence"):
                parts.append(f"Licence {ds['licence']}")
            txt = ". ".join(parts) + ("." if parts else "")
        if txt and ds.get("use"):
            txt += f" Used for: {ds['use']}."
        if txt:
            out.append(txt)
    return out


def _data_citation(provenance_json: Path) -> Optional[str]:
    """All data citations of a study as one string (kept for callers that expect a single text)."""
    return " ".join(_data_citations(provenance_json)) or None


def _as_list(x) -> list:
    """jsonencode writes a 1-element MATLAB struct array as an object: normalise to a list of dicts."""
    if x is None:
        return []
    if isinstance(x, dict):
        return [x]
    return [v for v in x if isinstance(v, dict)]


def _num(x) -> float:
    return float("nan") if x is None else float(x)


def _str_list(x) -> list[str]:
    """A string array as jsonencode may write it (a scalar string for one element, null or [] for none) -> list of strings."""
    if x is None:
        return []
    if isinstance(x, str):
        return [x] if x.strip() else []
    if isinstance(x, (list, tuple)):
        return [str(v) for v in x if v is not None and str(v).strip()]
    return [str(x)]


def _flag(x) -> bool:
    """A logical as jsonencode may write it (true/false, 0/1, a 1-element array); anything else is False
    (bms_core.adapters.flag, the reader of the engine result fields)."""
    from bms_core.adapters import flag
    return flag(x)


def _decimals_to_distinguish(values: Iterable, lo: int = 4, hi: int = 8) -> int:
    """Fewest decimals (lo..hi) that keep different values different when printed: two validity-map coverages that
    differ by 1e-6 (S5 0.2006697 and S6 0.2006687) would both print as 0.2007 with 4 decimals. Values within 1e-9
    (relative) of each other are the same number written twice (shipped_stage.json and the plant file's map)."""
    vals = sorted({float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v})
    reps: list[float] = []
    for v in vals:
        if not reps or v - reps[-1] > 1e-9 * max(1.0, abs(v)):
            reps.append(v)
    for d in range(lo, hi + 1):
        if len({f"{v:.{d}f}" for v in reps}) == len(reps):
            return d
    return hi


# ----------------------------------------------------------------------------- contexts
POSITIVE_CONTROL_LABEL = "positive control (gate inside path; bound far from the limit)"


def _positive_control(scenario: dict, variant: Optional[str] = None) -> bool:
    """A positive control of the plant validity gate (generator_b: SCN-CL-<ch>-VALIDITY-INSIDE-01, variant
    <ch>-VALIDITY-INSIDE): its outcome bound is judged inside the validated map, at mid SOC far from the voltage limits."""
    gen = scenario.get("generator") if isinstance(scenario.get("generator"), dict) else {}
    v = str(variant or gen.get("variant") or "")
    return (v.endswith("VALIDITY-INSIDE") or "positive control" in str(scenario.get("title") or "").lower()
            or bool(re.search(r"-VALIDITY-INSIDE-\d+$", str(scenario.get("id") or scenario.get("scenario_id") or ""))))


def _dut_note(dut_notes, dut: dict) -> str:
    """What the caller of the report knows about a DUT besides its records: ``dut_notes`` is a function of {"dll",
    "dll_sha256", "sources"} that returns the end of a sentence or None (the command line and the app pass the
    look-up of an adapter record; this module knows nothing about adapters). A look-up that fails is no reason to
    lose the report: the line then says that it failed."""
    if dut_notes is None:
        return ""
    try:
        return str(dut_notes(dut) or "")
    except Exception as e:  # noqa: BLE001 - whatever the caller's function raises
        return f"a DUT for which the look-up of an adapter record failed ({type(e).__name__})"


def _adapter_limitation(suites: list, runs: list) -> list:
    """One limitation line when a suite or a run of the report has a note about its DUT (:func:`_dut_note`)."""
    n = sum(1 for s in suites if s.get("adapter")) + sum(1 for r in runs if r.get("adapter"))
    if not n:
        return []
    return [f"Adapter: {n} suite(s) or run(s) of this report carry a note about an adapter behind their DUT (sections 3 and "
            "4). Their verdicts are verdicts of the firmware together with that adapter. The note is looked up when the "
            "report is built, next to the DLL or the sources that the record names: a suite or a run without a note had "
            "no adapter record there at that time, which is not a record that it ran without an adapter."]


def _suite_context(path: Path, dut_notes=None) -> dict:
    from bms_core.evidence.trace import names_a_requirement

    d = _load_json(path)
    rows = []
    results = [r for r in d.get("results") or [] if isinstance(r, dict)]
    # what the traceability matrix is recomputed from (per requirement, from the stored checks; see _traceability)
    trace_results = [{"scenario_id": r.get("scenario_id"), "verifies": r.get("verifies") or [], "checks": r.get("checks"),
                      "verdict": r.get("verdict")} for r in results]
    for r in results:
        trip = ""
        for c in _as_list(r.get("checks")):
            if c.get("check_id") == "CHK-TRIP-LATENCY" and isinstance(c.get("measured"), dict):
                m, e = c["measured"], c.get("expected") or {}
                trip = f"trip {m.get('trip_tick')} (expected {e.get('trip_tick')})"
        rows.append({**{k: r.get(k) for k in ("scenario_id", "family", "variant", "verifies", "expect", "verdict", "ticks")},
                     "reason_codes": ", ".join(_str_list(r.get("reason_codes"))), "trip": trip,
                     "run_id": r.get("run_id") or "", "positive_control": _positive_control(r, r.get("variant"))})
    rows.sort(key=lambda x: (VERDICT_ORDER.get(x["verdict"], 9), x["family"] or "", x["scenario_id"] or ""))
    fam_rows = [{"family": k, **{v: c.get(v, 0) for v in ("PASS", "FAIL", "INCONCLUSIVE")}} for k, c in sorted(d.get("by_family", {}).items())]
    return {"path": str(path), "created": d.get("created_utc", ""), "dut_dll": Path(d.get("dut_dll", "")).name, "dut_sha": _short(d.get("dut_dll_sha256")),
            "dut_entry": d.get("dut_entry", ""), "reqset_id": d.get("reqset_id", ""), "reqset_sha": _short(d.get("reqset_sha256")),
            "counts": {v: d.get("counts", {}).get(v, 0) for v in ("PASS", "FAIL", "INCONCLUSIVE")}, "n": len(rows),
            "by_family": fam_rows, "rows": rows, "traceability": d.get("traceability", {}),
            # recomputed per requirement from the stored checks when any result carries a check naming a requirement (req_id);
            # else (no checks, or checks without req_id) the stored matrix is used
            "trace_results": trace_results, "trace_from_checks": any(names_a_requirement(r["checks"]) for r in trace_results),
            # the executions this suite counts, to tell them from other RUN-* folders (_counted_by_suite): Tier B suite files
            # written from 2026-11-03 on name the run folder of every result; older files and Tier A suites name none
            "executions": [{"run_id": str(r.get("run_id") or ""), "scenario_id": r.get("scenario_id"),
                            "scenario_sha256": r.get("scenario_sha256") or "", "verdict": r.get("verdict")}
                           for r in results if r.get("scenario_id")],
            "dut_sha256": d.get("dut_dll_sha256") or "",
            "adapter": _dut_note(dut_notes, {"dll": d.get("dut_dll") or None, "dll_sha256": d.get("dut_dll_sha256") or None,
                                             "sources": None}),
            "resolution": _resolution_note(d.get("measurement_resolution"))}


def _resolution_note(resolution) -> str:
    """The measurement resolution a Tier A suite records (its DUT declares it), in words; "" when there is none."""
    if not isinstance(resolution, dict) or not resolution:
        return ""
    from bms_core.evidence.suite import resolution_text
    return (f"the DUT reads its inputs in steps of {resolution_text(resolution)}; a FAIL these steps explain is reported "
            "INCONCLUSIVE with BELOW_RESOLUTION")


def _counted_by_suite(run: dict, suites: list[dict]) -> bool:
    """True when a loaded suite already counts this very execution, so the report counts it once: `--latest` loads the
    latest suite and every RUN-* folder, which include that suite's own runs.

    A suite that names its run folders (Tier B suite files from 2026-11-03 on) counts a run only when the run's folder is
    one of them and the suite's result for it has the same scenario id, scenario sha256 and verdict (and the same DUT
    where both record one). A suite file without run ids (older files, Tier A suites) counts a run only when the scenario
    id, the scenario sha256, the DUT (the run's sources / DLL sha256 against the suite's dut_dll_sha256) and the verdict
    are all the same. A run with another verdict, another DUT or another scenario version is never taken for the suite's
    execution: it is counted on its own, so a later FAIL or engine error of a suite scenario always shows (top tiles,
    traceability)."""
    sc = run.get("scenario") or {}
    sid, sha = sc.get("id"), sc.get("sha256") or ""
    verdict, run_id, dut = run.get("verdict"), str(run.get("run_id") or ""), run.get("dut_sha256") or ""
    for s in suites:
        execs = s.get("executions") or []
        sdut = s.get("dut_sha256") or ""
        if any(e["run_id"] for e in execs):
            if dut and sdut and dut != sdut:
                continue
            if any(e["run_id"] == run_id and e["scenario_id"] == sid and e["scenario_sha256"] == sha and e["verdict"] == verdict
                   for e in execs if run_id):
                return True
            continue
        if not (sha and dut and dut == sdut):
            continue
        if any(e["scenario_id"] == sid and e["scenario_sha256"] == sha and e["verdict"] == verdict for e in execs):
            return True
    return False


def _run_envelope(rec: dict) -> Optional[dict]:
    """Plant envelope of a Tier B run record: results.plant_envelope, or (records written
    before the dependency-aware gate) the run-level CHK-PLANT-VALIDITY check."""
    from bms_core.oracle.plant_validity import envelope_summary

    if rec.get("tier") != "B":
        return None
    res = rec.get("results", {}) or {}
    env = res.get("plant_envelope")
    if env:
        fv = env.get("first_violation")
        first = (f"first sample outside the validity map: t = {_num(fv.get('t_s')):.2f} s, group {fv.get('group')}, "
                 f"SOC {_num(fv.get('soc')):.4f}, C-rate {_num(fv.get('c_rate')):+.3f} C ({fv.get('reason', '')})"
                 if isinstance(fv, dict) else None)
        return {"status": env.get("status", "?"), "stage": env.get("stage") or "", "summary": env.get("summary") or envelope_summary(env),
                "issues": env.get("issues") or [], "declared": env.get("declared"), "basis": env.get("basis", ""),
                "first_violation": first, "measured": env.get("measured") or {}}
    for c in res.get("checks", []):
        if c.get("check_id") == "CHK-PLANT-VALIDITY":
            status = "inside" if c.get("verdict") == "PASS" else ("outside" if c.get("reason_code") == "PLANT_OUT_OF_VALIDITY" else "unvalidated")
            env = {"status": status, "measured": c.get("measured") or {}, "issues": [c["reason"]] if status != "inside" and c.get("reason") else []}
            return {"status": status, "stage": "", "summary": envelope_summary(env) + " (older record: from CHK-PLANT-VALIDITY)",
                    "issues": env["issues"], "declared": c.get("expected"), "basis": c.get("basis", ""), "measured": env["measured"]}
    return {"status": "n/a", "stage": "", "summary": "n/a (no envelope recorded)", "issues": [], "declared": None, "basis": ""}


def _compiler_text(compiler) -> str:
    """The compiler of a build record as one line: a string in records of the build script before 2026-11-06, a dict
    {name, version, path, ...} in records of bms_core.dut_build (its name, e.g. 'MSVC cl 19.44.35215 (x64)')."""
    if isinstance(compiler, dict):
        return str(compiler.get("name") or compiler.get("version") or compiler.get("path") or "")
    return str(compiler or "")


#: the file a closed-loop run folder gets for its recovery advice and body diode use (contracts/recovery_advice/1, written
#: by bms_core/recovery.py; the report reads the file, it imports nothing of the runner)
RECOVERY_FILE, RECOVERY_SCHEMA = "recovery_advice.json", "bms-sils/recovery-advice/1"


def _run_recovery(run_dir: Path) -> Optional[dict]:
    """What the report shows of a run folder's recovery_advice.json: the sentences and tables the file carries, as they
    are. None for a run without the file (or with one that is not such a document): the report of that run does not
    change. It is information for a person, never a verdict."""
    try:
        doc = json.loads((run_dir / RECOVERY_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("schema") != RECOVERY_SCHEMA:
        return None
    advice = []
    for e in _as_list(doc.get("advice")):
        text = e.get("text") if isinstance(e.get("text"), dict) else {}
        table = [row for row in _as_list(e.get("table")) if isinstance(row, dict)]
        columns = []
        for row in table:
            columns += [c for c in row if c not in columns]
        advice.append({"req_id": e.get("req_id", ""), "title": text.get("title", ""), "figures": _as_list(text.get("figures")),
                       "lines": [*_str_list(text.get("diode")), *_str_list(text.get("levels")), *_str_list(text.get("other_side")),
                                 *_str_list(text.get("trips"))],
                       "table": table, "columns": columns})
    use = doc.get("body_diode_use") if isinstance(doc.get("body_diode_use"), dict) else {}
    lines = _str_list(use.get("text"))
    changes = _str_list(use.get("changes"))               # only in the file of a run whose declared diode limit was exceeded
    if changes:
        lines = [*lines, "What can be changed (information, not a verdict):", *changes]
    # since 2026-11-29: the charge a load asked for while the charge FET was off (refused_charge_use), with the same lines
    refused = doc.get("refused_charge_use") if isinstance(doc.get("refused_charge_use"), dict) else {}
    lines = [*lines, *_str_list(refused.get("text"))]
    if not advice and not lines and not doc.get("error"):
        return None
    return {"what_it_is": str(doc.get("what_it_is") or ""), "advice": advice, "diode_use": lines,
            "error": str(doc.get("error") or "")}


def _run_context(run_dir: Path, rs_ctx: Optional[dict], dut_notes=None) -> Optional[dict]:
    rec_path = run_dir / "run_record.json"
    if not rec_path.exists():
        return None
    rec = _load_json(rec_path)
    checks = [{"check_id": c.get("check_id"), "req_id": c.get("req_id"), "verdict": c.get("verdict"), "reason_code": c.get("reason_code"),
               "reason": c.get("reason", ""), "expected": _compact(c.get("expected")), "measured": _compact(c.get("measured")), "basis": c.get("basis", "")}
              for c in _as_list((rec.get("results") or {}).get("checks"))]
    dut = rec.get("dut", {})
    build = dut.get("build_record") or {}
    eng = rec.get("engine", {}) or {}
    env = eng.get("env", {}) or {}
    # engine facts that are run information, not verdicts (result.json written from 2026-11-02 on; absent in older records):
    # {"warnings": [str], "hyst_ignored": bool}, read tolerantly (one warning may be a plain string)
    from bms_core.adapters import engine_notes as _engine_notes
    engine_notes = _engine_notes(eng)
    # outcome bounds this run judged (PASS / FAIL, i.e. not gated): for the limitations line on claims judged inside the map
    judged = []
    for c in _as_list((rec.get("results") or {}).get("checks")):
        if c.get("check_id") == "CHK-OUTCOME-BOUND" and c.get("verdict") in ("PASS", "FAIL"):
            e, m = c.get("expected"), c.get("measured")
            judged.append({"req_id": c.get("req_id") or "", "verdict": c.get("verdict"),
                           "bound": str(e.get("always") or "") if isinstance(e, dict) else "",
                           "extreme_v": m.get("extreme_v") if isinstance(m, dict) else None})
    return {"run_id": rec.get("run_id") or run_dir.name, "tier": rec.get("tier"), "scenario": rec.get("scenario", {}),
            "verdict": rec.get("results", {}).get("verdict"),
            "dut_sha256": dut.get("dll_sha256") or dut.get("sources_sha256") or "",       # full sha (_counted_by_suite)
            "positive_control": _positive_control(rec.get("scenario") or {}), "judged_bounds": judged,
            "basis": ", ".join(rec.get("results", {}).get("basis", [])), "checks": checks, "created": rec.get("created_utc", ""),
            "dut": {"dll": Path(dut.get("dll", "")).name if dut.get("dll") else ", ".join(dut.get("sources", [])),
                    "sha": _short(dut.get("dll_sha256") or dut.get("sources_sha256")), "entry": dut.get("entry", ""),
                    "compiler": _compiler_text(build.get("compiler")) or _compiler_text(env.get("compiler")),
                    "flags": build.get("flags", "") if isinstance(build.get("flags", ""), str) else " ".join(map(str, build["flags"])),
                    "git": (dut.get("git") or {}).get("commit") or ""},
            "engine": {"status": eng.get("engine_status", ""), "model": eng.get("model", ""), "model_sha": _short(eng.get("model_sha256")),
                       "matlab": env.get("matlab_version", ""), "kernel": _kernel_text(eng.get("kernel")),
                       "sim_wall_s": eng.get("sim_wall_s"), "wall_s": eng.get("wall_s"),
                       "cell_stage": eng.get("cell_stage", ""), "ticks": eng.get("ticks"),
                       "toolchain": ((eng.get("kernel") or {}).get("dut_dll") or {}).get("toolchain", ""), **engine_notes},
            "adapter": _dut_note(dut_notes, {"dll": dut.get("dll") or None, "dll_sha256": dut.get("dll_sha256") or None,
                                             "sources": list(dut.get("sources") or []) or None}),
            "envelope": _run_envelope(rec), "designed_outcome_met": rec.get("results", {}).get("designed_outcome_met"),
            "reqset": rec.get("reqset", {}), "plot": plot_run(run_dir, rec, rs_ctx), "path": str(run_dir),
            "coverage": coverage_rows(eng.get("coverage")), "coverage_html": _coverage_html(run_dir, eng.get("coverage")),
            "recovery": _run_recovery(run_dir) if rec.get("tier") == "B" else None,
            **_run_summary(run_dir, rec)}


def _run_summary(run_dir: Path, rec: dict) -> dict:
    """The verdict summary of a closed-loop run (bms_core.report.verdict_summary, 2026-12-03) for the report: its band
    and cards as HTML that the module escaped, and its row of the table of runs on the first page. Nothing for a run
    of tier A, or when it cannot be worked out (the report of that run does not change)."""
    if rec.get("tier") != "B":
        return {"summary_html": None, "summary_row": None}
    from markupsafe import Markup
    from bms_core.report.verdict_summary import report_row, summary_html, summary_of_folder
    try:
        summary = summary_of_folder(run_dir, rec)
    except Exception:  # noqa: BLE001 - an old or foreign folder: the run is reported as before
        summary = None
    if summary is None:
        return {"summary_html": None, "summary_row": None}
    return {"summary_html": Markup(summary_html(summary, where="report")), "summary_row": report_row(summary)}


def _coverage_html(run_dir: Path, cov) -> str:
    """The coverage page of a run: Simulink Coverage's coverage/coverage.html, or the index page of LLVM coverage
    (``coverage.html`` of a block with ``tool`` "llvm"); "" when there is none."""
    simulink = run_dir / "coverage" / "coverage.html"
    if simulink.exists():
        return str(simulink)
    if isinstance(cov, dict) and cov.get("tool") == "llvm" and cov.get("html") and (run_dir / str(cov["html"])).is_file():
        return str(run_dir / str(cov["html"]))
    return ""


def _kernel_text(kernel) -> str:
    """'bms_pyengine 0.1.0' for a run of the Python engine (result.json ``kernel``, addition of 2026-11-22); "" for a run
    of the MATLAB engine, whose report line keeps its MATLAB version."""
    if not isinstance(kernel, dict) or not kernel.get("name"):
        return ""
    return f"{kernel['name']} {kernel.get('version', '')}".strip()


def _trace_scenarios(a: dict, positive_controls: Iterable[str] = ()) -> str:
    """'SCN-X (PASS), SCN-Y (not assessed)': the scenarios of one traceability row with this requirement's verdict in each;
    a positive control of the plant validity gate is marked as such (its bound is judged far from the voltage limit)."""
    labels: dict = {}
    for b in a.get("by_scenario") or []:
        lab = b.get("verdict", "?") if b.get("assessed", True) else "not assessed"
        labels.setdefault(str(b.get("scenario", "")), set()).add(lab)
    for sid in a.get("scenarios") or []:
        labels.setdefault(str(sid), set())
    pcs = set(positive_controls)

    def _one(sid: str, v: set) -> str:
        tags = sorted(v) + ([POSITIVE_CONTROL_LABEL] if sid in pcs else [])
        return f"{sid} ({'; '.join(tags) if sid in pcs else ', '.join(tags)})" if tags else sid
    return ", ".join(_one(sid, v) for sid, v in sorted(labels.items()))


def _trace_observed(a: dict) -> str:
    """Checks that name the requirement in scenarios that do not list it in verifies (observations, not counted)."""
    sc = sorted(set(a.get("observed_scenarios") or []))
    if not sc:
        return ""
    obs = a.get("observed") or {}
    verdicts = ", ".join(f"{obs[v]} {v}" for v in ("PASS", "FAIL", "INCONCLUSIVE") if obs.get(v))
    return (f"named by checks of {len(a.get('observed_scenarios') or [])} scenario run(s) that do not list it in verifies "
            f"({verdicts}; observations, not counted above): {', '.join(sc)}")


def _traceability(rs_ctx: Optional[dict], suites: list[dict], runs: list[dict]) -> list[dict]:
    """Requirement x scenario matrix, per requirement (bms_core/evidence/trace.py): a requirement's verdict in a scenario
    aggregates only the checks that name it. It is recomputed from the checks stored in every suite result and run record,
    so suite files written before this rule render per requirement too; a suite file without any checks falls back to its
    stored traceability. Runs that a loaded suite already counts are skipped (_counted_by_suite)."""
    from bms_core.evidence.trace import TraceMatrix

    tm = TraceMatrix()
    for s in suites:
        if s.get("trace_from_checks"):
            for res in s.get("trace_results") or []:
                tm.add(res["scenario_id"], res["verifies"], res["checks"], verdict=res["verdict"])
        else:
            tm.merge_stored(s.get("traceability"))
    for r in runs:
        if r.get("counted_by_suite"):
            continue
        tm.add((r.get("scenario") or {}).get("id", ""), (r.get("scenario") or {}).get("verifies", []), r.get("checks"),
               verdict=r.get("verdict"))
    agg = tm.to_dict()
    ids = [row["id"] for row in rs_ctx["rows"]] if rs_ctx else []
    ids += sorted(rid for rid in agg if rid not in ids)      # ids from other requirement sets (e.g. the illustrative suite)
    meta = {row["id"]: row for row in (rs_ctx["rows"] if rs_ctx else [])}
    pcs = {str(row.get("scenario_id")) for s in suites for row in s.get("rows") or [] if row.get("positive_control")}
    pcs |= {str((r.get("scenario") or {}).get("id")) for r in runs if r.get("positive_control") and not r.get("counted_by_suite")}
    out = []
    for rid in ids:
        a = agg.get(rid) or {"PASS": 0, "FAIL": 0, "INCONCLUSIVE": 0, "scenarios": []}
        m = meta.get(rid, {})
        total = a["PASS"] + a["FAIL"] + a["INCONCLUSIVE"]
        observed_fail = int((a.get("observed") or {}).get("FAIL", 0) or 0)
        state = ("FAIL" if a["FAIL"] else ("PASS" if a["PASS"] and not a["INCONCLUSIVE"] else ("INCONCLUSIVE" if total else
                 # no scenario verifies it, but a check of another scenario failed on it: shown, never hidden as "not covered"
                 ("FAIL (observed)" if observed_fail else "NOT COVERED"))))
        out.append({"id": rid, "title": m.get("title", ""), "kind": m.get("kind", ""), "status": m.get("status", ""), "state": state,
                    "badge": {"FAIL (observed)": "FAIL", "NOT COVERED": "NOTCOVERED"}.get(state, state),
                    "PASS": a["PASS"], "FAIL": a["FAIL"], "INCONCLUSIVE": a["INCONCLUSIVE"], "n": total,
                    "not_assessed": a.get("not_assessed", 0), "scenarios": _trace_scenarios(a, pcs), "observed": _trace_observed(a)})
    return out


def _kill_context(path: Optional[Path]) -> Optional[dict]:
    if not path or not Path(path).exists():
        return None
    d = _load_json(path)
    rows = [{"name": k, **{f: v.get(f) for f in ("description", "killed", "n_killers")}, "not_run": bool(v.get("not_run")),
             "families": ", ".join(f"{a} {b}" for a, b in sorted(v.get("families", {}).items())),
             "reason_codes": ", ".join(f"{a} {b}" for a, b in sorted(v.get("reason_codes", {}).items()))}
            for k, v in d.get("mutants", {}).items()]
    s = d.get("summary", {})
    b = d.get("baseline", {})
    # a mutant whose DLL could not be judged (not_run, kill matrices from 2026-11-09 on) is neither killed nor survived
    not_run = [f"{k} ({(d.get('mutants', {}).get(k) or {}).get('reason_code')})" for k in s.get("not_run") or []]
    return {"created": d.get("created_utc", ""), "mutants": s.get("judged", s.get("mutants")), "killed": s.get("killed"),
            "survived": s.get("survived", []), "not_run": not_run,
            "kill_rate": s.get("kill_rate"), "baseline": {"dll": Path(b.get("dll", "")).name, "sha": _short(b.get("sha256")), "n": b.get("n_scenarios"),
                                                            "entry": b.get("entry", ""), "counts": b.get("counts", {})}, "rows": rows}


def _fmt_range(v) -> str:
    try:
        return f"[{float(v[0]):g}, {float(v[1]):g}]"
    except (TypeError, ValueError, IndexError):
        return "?"


def _fmt_declared(stage: str, d: dict) -> str:
    """Declared validity of a stage as recorded in a run envelope: v2 map or v1 box."""
    from bms_core.oracle.plant_validity import validity_kind, validity_text
    if isinstance(d, dict) and validity_kind(d) == "map":
        return f"{stage} {validity_text(d)}"
    return (f"{stage} SOC {_fmt_range(d.get('soc'))}, current {_fmt_range(d.get('current_c_rate'))} C, "
            f"temperature {_fmt_range(d.get('temperature_c'))} C")


def _engine_bin(lo: float, hi: float) -> str:
    """A SOC bin as the identification assigns samples to it: [lo, hi), the last bin (hi = 1) closed."""
    return f"[{lo:.1f}, {hi:.1f}" + ("]" if hi >= 1.0 - 1e-9 else ")")


def _names(x) -> str:
    """A MATLAB string row as written by jsonencode (a string for one element, a list otherwise) -> "a, b"."""
    if x is None:
        return ""
    if isinstance(x, str):
        return x
    return ", ".join(str(v) for v in x)


RULE4_CASE_LABELS = {"as_decided": "as decided (rule 4 as recorded)", "no_oxford_counted": "no Oxford Brookes cell counted",
                     "all_oxford_counted": "all Oxford Brookes cells counted"}


def _stage_dict(x, value_key: Optional[str] = None) -> dict:
    """{stage: value} written as an object, or as a [{stage, <value_key>}] array (value_key None or absent:
    the entry's first field other than ``stage``)."""
    if isinstance(x, dict):
        return x
    out = {}
    for e in _as_list(x):
        key = value_key if value_key in e else next((k for k in e if k != "stage"), None)
        out[str(e.get("stage", "?"))] = e.get(key) if key else None
    return out


def rule4_sensitivity_context(raw) -> Optional[dict]:
    """rule4_sensitivity of engine/plant/shipped_stage.json: {"basis", "cases": [{case, oxford_counted, shipped_stage, empty,
    coverage {stage: num}, validated_bins {stage: [{soc_lo, soc_hi, c_rate_lo, c_rate_hi}]}}]}, read tolerantly (jsonencode
    writes a 1-element array as an object or a scalar). Shows how the shipped stage would change with another rule-4 cell
    classification; the decision itself is applied as recorded. None when the field is absent or has no usable case."""
    if not isinstance(raw, dict):
        return None
    rows = []
    for j, c in enumerate(_as_list(raw.get("cases")), 1):
        case = (_str_list(c.get("case")) or [f"case {j}"])[0]
        stage = (_str_list(c.get("shipped_stage")) or ["none"])[0].strip()
        cov = _stage_dict(c.get("coverage"), "coverage").get(stage)
        if isinstance(cov, list) and len(cov) == 1:      # a scalar written as a 1-element array
            cov = cov[0]
        bins = []
        for b in _as_list(_stage_dict(c.get("validated_bins"), "bins").get(stage)):
            try:
                bins.append(f"{_engine_bin(float(b['soc_lo']), float(b['soc_hi']))} "
                            f"{float(b['c_rate_lo']):+.3f}..{float(b['c_rate_hi']):+.3f} C")
            except (KeyError, TypeError, ValueError):
                continue
        rows.append({"case": case, "label": RULE4_CASE_LABELS.get(case, case),
                     "oxford": ", ".join(_str_list(c.get("oxford_counted"))) or "none", "stage": stage,
                     "empty": _flag(c.get("empty")) or not bins, "n_bins": len(bins),
                     "bins": "; ".join(bins) or "none (empty map)",
                     "coverage_value": float(cov) if isinstance(cov, (int, float)) and not isinstance(cov, bool) else None,
                     "as_decided": case == "as_decided"})
    if not rows:
        return None
    dec = _decimals_to_distinguish(r["coverage_value"] for r in rows)
    for r in rows:
        r["coverage"] = "n/a" if r["coverage_value"] is None else f"{r['coverage_value']:.{dec}f}"
    return {"basis": str(raw.get("basis") or ""), "rows": rows}


def _rule4_limitation(pv: Optional[dict]) -> Optional[str]:
    """Limitations line: the rule-4 decision is applied as fixed; how the shipped stage would change with the other cases."""
    shipped = (pv or {}).get("shipped") or {}
    sens = shipped.get("rule4_sensitivity")
    if not sens:
        return None

    def _what(r: dict) -> str:
        if r["empty"]:
            return f"{r['stage']} with an empty map (no validated SOC bin, every outcome claim INCONCLUSIVE)"
        return f"{r['stage']} ({r['n_bins']} validated SOC bin(s): {r['bins']}; coverage {r['coverage']})"

    decided = next((r for r in sens["rows"] if r["as_decided"]), None)
    others = [r for r in sens["rows"] if not r["as_decided"]]
    head = ("Plant identification, rule 4 (cell-type classification of the Oxford Brookes records): the recorded decision was "
            "applied as fixed" + (f" (Oxford Brookes cells counted: {decided['oxford']}; shipped stage {_what(decided)})" if decided else "")
            + "; the sensitivity cases (section 1c) are reported next to it and do not change it.")
    if decided and shipped.get("stage") and decided["stage"] != shipped.get("stage"):
        head += f" Note: the as-decided case names {decided['stage']}, shipped_stage.json names {shipped.get('stage')}."
    if others:
        def _case(r: dict) -> str:
            same = decided is not None and r["stage"] == decided["stage"] and r["bins"] == decided["bins"]
            return f"{r['label']}: " + ("unchanged, " if same else "") + _what(r)
        head += " With another classification the shipped stage would be: " + "; ".join(_case(r) for r in others) + "."
    return head


def plant_validity_context(plant_dir: Optional[Path] = None) -> Optional[dict]:
    """Validity maps of the identified stages (engine/plant/m50t_<stage>.json) and the shipped-stage
    decision (engine/plant/shipped_stage.json); None when there is neither."""
    from bms_core.oracle.plant_validity import TOL_TEXT, map_bins, map_coverage, map_is_empty, validity_kind

    folder = Path(plant_dir) if plant_dir else ROOT / "engine" / "plant"
    if not folder.exists():
        return None
    shipped = None
    sf = folder / "shipped_stage.json"
    if sf.exists():
        try:
            s = _load_json(sf)
        except (OSError, ValueError):
            s = {}
        # objects {stage: value} or [{stage, value}] arrays; created_utc is optional (plant files and shipped_stage.json are
        # written without wall-clock fields from 2026-11-02 on, so that they are byte-reproducible)
        cov = _stage_dict(s.get("coverage_by_stage") or {}, "coverage")
        nb = _stage_dict(s.get("n_validated_bins_by_stage") or {})
        shipped = {"stage": s.get("stage") or "none", "rule": s.get("rule", ""), "created": s.get("created_utc", ""),
                   "basis": s.get("basis", ""), "validity_empty": _flag(s.get("validity_empty")),
                   "rule4_sensitivity": rule4_sensitivity_context(s.get("rule4_sensitivity")),
                   # coverage strings are formatted below, with the decimals that keep different stage coverages apart
                   "coverage": [{"stage": k, "value": v if isinstance(v, (int, float)) and not isinstance(v, bool) else None,
                                 "n_bins": "" if nb.get(k) is None else nb[k]}
                                for k, v in sorted(cov.items(), key=lambda kv: (len(kv[0]), kv[0]))],
                   "path": str(sf)}
    stages = []
    # stage files only (m50t_s<k>.json, as generator_b.available_stages): m50t_spread.json also matches m50t_s*.json
    stage_files = [f for f in folder.glob("m50t_s*.json") if re.fullmatch(r"m50t_s\d+\.json", f.name.lower())]
    for f in sorted(stage_files, key=lambda p: (len(p.name), p.name)):
        try:
            d = _load_json(f)
        except (OSError, ValueError):
            continue
        v = d.get("validity") or {}
        kind = validity_kind(v)
        row = {"stage": d.get("stage") or f.stem.split("_")[-1].upper(), "file": f.name, "kind": kind,
               "source": d.get("source", ""), "rule": v.get("rule", ""), "basis": v.get("basis", ""),
               "temperature": _fmt_range(v.get("temperature_c")), "empty": False, "bins": [], "coverage": None,
               "legacy_box": None, "n_rc": d.get("n_rc", 1 if d.get("has_rc") else 0)}
        if kind == "map":
            bins = map_bins(v)
            key = lambda b: (round(_num(b.get("soc_lo")), 3), round(_num(b.get("soc_hi")), 3))
            # per-bin assessment written by derive_validity_map (validity.bins: every bin, with its failing hold-outs)
            info = {key(b): b for b in _as_list(v.get("bins"))}
            info.update({k: {**info.get(k, {}), **b} for k, b in ((key(b), b) for b in _as_list(v.get("map"))) if "failing" in b})
            rows = []
            for b in bins:
                extra = info.get((round(b["soc_lo"], 3), round(b["soc_hi"], 3)), {})
                rows.append({"soc": _engine_bin(b["soc_lo"], b["soc_hi"]), "lo": b["soc_lo"], "validated": True,
                             "c_rate": f"{b['c_rate_lo']:+.3f}..{b['c_rate_hi']:+.3f}", "n_counted": b["n_counted"],
                             "holdouts": ", ".join(b["holdouts"]), "failing": _names(extra.get("failing")),
                             "reason": str(extra.get("reason") or "")})
            for k in range(10):                     # rule 2 bins of width 0.1 that the map does not validate
                lo = k / 10
                if not any(b["soc_lo"] - 1e-9 <= lo + 0.05 <= b["soc_hi"] + 1e-9 for b in bins):
                    extra = info.get((round(lo, 3), round(lo + 0.1, 3)), {})
                    reason = str(extra.get("reason") or "")
                    failing = _names(extra.get("failing"))
                    if not failing and reason.startswith("failing:"):
                        # the plant file's validity.bins carry the failing hold-outs only inside `reason` ("failing: H1 (...); H2 (...)")
                        failing = ", ".join(re.findall(r"\b(H\d+) \(", reason))
                    rows.append({"soc": _engine_bin(lo, lo + 0.1), "lo": lo, "validated": False, "c_rate": "",
                                 "n_counted": extra.get("n_assessed", ""), "holdouts": _names(extra.get("holdouts")),
                                 "failing": failing, "reason": reason})
            row.update(bins=sorted(rows, key=lambda r: r["lo"]), empty=map_is_empty(v), coverage_value=map_coverage(v),
                       n_validated=len(bins))
            lb = v.get("legacy_union_box")
            if isinstance(lb, dict):
                row["legacy_box"] = f"SOC {_fmt_range(lb.get('soc'))}, current {_fmt_range(lb.get('current_c_rate'))} C"
            row["excluded"] = [f"{x.get('holdout', '?')} ({x.get('reason', '')})" for x in _as_list(v.get("excluded"))]
            if not row["excluded"]:
                # plant files list the hold-outs not counted only in `basis` ("... Not counted: H3 (aged, ...); H8 (...). Temperature ...")
                m = re.search(r"Not counted: (.*?)\. Temperature", str(v.get("basis") or ""))
                if m:
                    row["excluded"] = [m.group(1)]
        elif kind == "box":
            row.update(empty=bool(v.get("empty")),
                       box=f"SOC {_fmt_range(v.get('soc'))}, current {_fmt_range(v.get('current_c_rate'))} C")
        stages.append(row)
    if not stages and not shipped:
        return None
    # one number of decimals for every coverage of section 1c (4, or more when two different coverages would print alike)
    dec = _decimals_to_distinguish([c["value"] for c in (shipped or {}).get("coverage") or []]
                                   + [st["coverage_value"] for st in stages if st.get("coverage_value") is not None])
    for c in (shipped or {}).get("coverage") or []:
        c["coverage"] = "n/a" if c["value"] is None else f"{float(c['value']):.{dec}f}"
    for st in stages:
        if st.get("coverage_value") is not None:
            st["coverage"] = f"{st['coverage_value']:.{dec}f}"
    return {"shipped": shipped, "stages": stages, "folder": str(folder), "tol_text": TOL_TEXT}


def _envelope_limitation(runs: list[dict]) -> Optional[str]:
    """Limitations line on the plant validity envelope of the Tier B runs (None without Tier B runs)."""
    tb = [r for r in runs if r["tier"] == "B" and r.get("envelope")]
    if not tb:
        return None
    outside = [r for r in tb if r["envelope"]["status"] != "inside"]
    declared = {}
    for r in tb:
        e = r["envelope"]
        if e.get("declared") and (e.get("stage") or r["engine"].get("cell_stage")):
            declared.setdefault(e.get("stage") or r["engine"].get("cell_stage"), e["declared"])
    decl = "; ".join(_fmt_declared(st, d) for st, d in sorted(declared.items()))
    ids = lambda rs: ", ".join(r["scenario"].get("id", "?") for r in rs)
    # why each run is not inside, by envelope status (plant_validity: outside | unvalidated | unknown; n/a = none recorded)
    groups = [("outside", "outside a non-empty map or box (PLANT_OUT_OF_VALIDITY)"),
              ("unvalidated", "stage with an empty map or no envelope (PLANT_UNVALIDATED)"),
              ("unknown", "not shown inside, e.g. unequal cells of a parallel group whose currents plant.csv does not log "
                          "(PLANT_UNVALIDATED)"),
              ("n/a", "no envelope recorded")]
    parts = []
    for status, what in groups:
        rs = [r for r in outside if r["envelope"]["status"] == status]
        if rs:
            parts.append(f"{what}: {ids(rs)}")
    other = [r for r in outside if r["envelope"]["status"] not in {g[0] for g in groups}]
    if other:
        parts.append(f"other status: {ids(other)}")
    head = (f"Plant validity envelope{' (' + decl + ')' if decl else ''}: "
            + (f"{len(outside)} of {len(tb)} closed-loop run(s) left it or have no validated envelope ({'; '.join(parts)}). "
               if outside else f"all {len(tb)} closed-loop run(s) stayed inside it. "))
    return head + ("The envelope gates only plant-dependent claims: outcome bounds on true plant quantities are INCONCLUSIVE "
                   "(PLANT_OUT_OF_VALIDITY outside a non-empty map, PLANT_UNVALIDATED for a stage with an empty map or no "
                   "envelope and for a run that cannot be shown inside), while DUT-behaviour verdicts (trip and recovery "
                   "timing, FET and fault mask, fail-safe, reference trace), judged on the logged DUT inputs, and the physical "
                   "cutoff (actuator model) stand. Outside the envelope the simulated voltages are less accurate, so the DUT "
                   "inputs of those runs are a less faithful picture of a real pack, not wrongly judged.")


def _inside_outcome_limitation(runs: list[dict]) -> Optional[str]:
    """Limitations line on the outcome claims judged inside the validity map (envelope inside, bound PASS or FAIL): which
    runs they are, and that a positive control's bound lies far from the voltage limit (None when there is none)."""
    judged = [r for r in runs if r["tier"] == "B" and (r.get("envelope") or {}).get("status") == "inside" and r.get("judged_bounds")]
    if not judged:
        return None

    def _desc(r: dict) -> str:
        soc = (r["envelope"].get("measured") or {}).get("soc")
        where = f", SOC {float(soc[0]):.3f}..{float(soc[1]):.3f}" if isinstance(soc, (list, tuple)) and len(soc) == 2 else ""
        bounds = "; ".join(f"{b['req_id']} {b['verdict']}, extreme {_num(b['extreme_v']):.4f} V against {b['bound'] or 'its bound'}"
                           for b in r["judged_bounds"])
        return f"{r['scenario'].get('id', '?')} ({r['run_id']}{where}; {bounds})"

    pcs = [r for r in judged if r.get("positive_control")]
    others = [r for r in judged if not r.get("positive_control")]
    out = []
    if pcs:
        out.append(("The only outcome claim(s) judged inside the validity map are those of the positive control(s) " if not others
                    else "Outcome claims judged inside the validity map by positive control(s): ")
                   + "; ".join(_desc(r) for r in pcs)
                   + ": a positive control runs at mid SOC with the bound far from the cell voltage, so it shows the gate's inside "
                     "path, not margin at the voltage limit.")
    if others:
        out.append("Outcome claims judged inside the validity map: " + "; ".join(_desc(r) for r in others) + ".")
    return " ".join(out)


def _limitations(rs_ctx, suites, runs, kill, cov_union=None, ident=None, pv=None, cov_note: str = "") -> list[str]:
    out = []
    if rs_ctx:
        bs = rs_ctx["by_status"]
        n_approved = bs.get("approved", 0)
        out.append(f"Requirement basis: {rs_ctx['count']} requirements, {n_approved} approved, {bs.get('assumed', 0)} assumed, "
                   f"{bs.get('undefined', 0)} undefined. Verdicts against 'assumed' requirements verify the implementation against team "
                   f"assumptions, not against an approved specification.")
    stages = sorted({r["engine"].get("cell_stage") for r in runs if r["tier"] == "B" and r["engine"].get("cell_stage")})
    if stages:
        txt = f"Plant: Tier B runs use the M50T cell parameter stage(s) {', '.join(stages)}."
        if "S0" in stages:
            txt += (" S0 is a datasheet-only baseline (linear OCV, scalar R0) that is not identified or validated; voltage levels "
                    "and timings are indicative only.")
        if any(s != "S0" for s in stages):
            txt += (" The identified stages come from public LG M50T measurements at 25 C (docs/identification_m50t.md); the "
                    "temperature axis is not identified.")
        out.append(txt)
    env_line = _envelope_limitation(runs)
    if env_line:
        out.append(env_line)
    inside_line = _inside_outcome_limitation(runs)
    if inside_line:
        out.append(inside_line)
    if ident and "synthetic" in (ident.get("label") or "").lower():
        out.append("The identification study shown is the pipeline's self-validation on a synthetic cell with known parameters, "
                   "not an identification of the real M50T; it only demonstrates the method and the stage table format.")
    if ident and ident.get("first_pass_missed"):
        out.append(f"Plant identification: stage {ident['first_pass']} meets the criteria on the primary hold-out but not on "
                   f"{', '.join(ident['first_pass_missed'])}; the identified plant is not shown to meet the criteria on those records.")
    shipped_stage = ((pv or {}).get("shipped") or {}).get("stage")
    if ident and shipped_stage and shipped_stage != ident.get("first_pass") and (ident.get("missed_by_stage") or {}).get(shipped_stage):
        out.append(f"Plant identification: the shipped stage {shipped_stage} does not meet the criteria on "
                   f"{', '.join(ident['missed_by_stage'][shipped_stage])}; the closed-loop plant is not shown to meet the criteria on "
                   f"those records (whole-record metrics; the per-bin validity map is in section 1c).")
    map_stages = {st["stage"] for st in (pv or {}).get("stages") or [] if st["kind"] == "map"}
    out += _validity_map_limitations(pv, runs)
    r4 = _rule4_limitation(pv)
    if r4:
        out.append(r4)
    for env in (ident or {}).get("envelopes") or []:
        # the lenient union box of the study is superseded where the stage's plant file carries a v2 map
        if env.get("stage") != ident.get("first_pass") or not env.get("regions") or env.get("stage") in map_stages:
            continue
        per_region = "; ".join(f"{r['region']} {len(r['pass'])} of {r['n']} pass" + (f" (fail {', '.join(r['fail'])})" if r["fail"] else "")
                               for r in env["regions"])
        strict = ", ".join(env["strict_regions"]) or "none"
        out.append(f"Plant validity envelope {env['stage']} (SOC {env['soc']}, current {env['current']} C) is the union of passing "
                   f"(hold-out, SOC region) pairs, a lenient rule: counted hold-outs per region: {per_region}. SOC regions where every "
                   f"counted hold-out meets the criteria: {strict}. The C-rate bounds come from the passing pairs together, so a run "
                   f"'inside' the box can combine a SOC and a current that no single hold-out covered.")
    if any(r["tier"] == "B" for r in runs):
        out.append("Actuator: the harness applies FET permissions through an ideal switch one tick later (REQ-ACT-DELAY-01, team "
                   "assumption); real driver delays and residual currents are not modelled. Temperature is a fixed input (no thermal model).")
        out.append("Temperature protection uses one OT/UT pair with the discharge window for both directions (assumption A-OT/UT-1); "
                   "charge-specific windows are not enforced.")
    if cov_union:
        missing = cov_union.get("missing") or 0
        out.append(f"Structural coverage is the union over {cov_union.get('n_runs')} closed-loop run(s) of the DUT source instrumented by "
                   f"Simulink Coverage (custom-code analysis); Tier A runs are not instrumented, so the Tier A suites add no coverage here."
                   + (f" {missing} closed-loop run(s) of this report with coverage data are not in that union (merged before them "
                      f"or left out of it): python -m bms_core coverage --run <the runs of this report> merges every one."
                      if missing else ""))
    elif cov_note:
        out.append(f"Structural coverage of the DUT source is shown per closed-loop run only: {cov_note}.")
    else:
        out.append("Structural coverage of the DUT source is shown per closed-loop run only; no union over runs was merged for this report "
                   "(python -m bms_core coverage).")
    if any((r.get("engine") or {}).get("toolchain") == "clang" for r in runs):
        out.append("The DUT is compiled for the host (MSVC x64, /fp:precise; the closed-loop runs of the Python engine whose "
                   "firmware was built with clang: clang of llvm-mingw x64 with the same floating-point rules); target "
                   "compiler, timing and HAL behaviour are out of scope.")
    else:
        out.append("The DUT is compiled for the host (MSVC x64, /fp:precise); target compiler, timing and HAL behaviour are out of scope.")
    if kill and kill.get("survived"):
        out.append(f"Mutation testing: {len(kill['survived'])} mutant(s) survived ({', '.join(kill['survived'])}); the suite has blind spots there.")
    if kill and kill.get("not_run"):
        out.append(f"Mutation testing: {len(kill['not_run'])} mutant(s) not run because the DUT check refused their DLL "
                   f"({', '.join(kill['not_run'])}); they are left out of the kill rate.")
    return out


def _validity_map_limitations(pv: Optional[dict], runs: list[dict]) -> list[str]:
    """Limitations lines on the shipped-stage decision and the v2 validity maps (shipped stage and stages used by the runs)."""
    from bms_core.oracle.plant_validity import TOL_TEXT

    if not pv:
        return []
    out = []
    shipped = pv.get("shipped")
    if shipped:
        cov = ", ".join(f"{c['stage']} {c['coverage']}" for c in shipped["coverage"]) or "not recorded"
        out.append(f"Shipped plant stage {shipped['stage']} (engine/plant/shipped_stage.json, rule: {shipped['rule'] or 'not recorded'}); "
                   f"validity-map coverage by stage (sum of bin width x C-rate range): {cov}.")
    used = {r["engine"].get("cell_stage") for r in runs if r["tier"] == "B"}
    for st in pv.get("stages") or []:
        if st["kind"] != "map" or not (st["stage"] in used or (shipped and st["stage"] == shipped["stage"])):
            continue
        if st["empty"]:
            out.append(f"Plant validity map {st['stage']} ({st['rule']}) is empty: no SOC bin is validated by every counted hold-out, so "
                       f"every outcome claim on this stage is INCONCLUSIVE (PLANT_UNVALIDATED).")
            continue
        val = ", ".join(f"{b['soc']} {b['c_rate']} C" for b in st["bins"] if b["validated"])
        out.append(f"Plant validity map {st['stage']} ({st['rule']}): {st['n_validated']} validated SOC bin(s) (engine bins [lo, hi), "
                   f"last bin closed): {val}; temperature {st['temperature']} degC only. A bin is validated only when every counted "
                   f"hold-out with at least 60 s in it meets RMSE <= 20 mV and max |error| <= 50 mV there; a closed-loop run is inside "
                   f"only when every plant sample lies in a validated bin with its per-cell C-rate in that bin's range (the gate checks "
                   f"each validated bin as the closed interval [lo, hi]: SOC and C-rate edges inclusive within {TOL_TEXT}). Outcome "
                   f"claims elsewhere are INCONCLUSIVE.")
    return out


def _coverage_union(path: Path, runs: list) -> tuple:
    """(the coverage union the report shows or None, why it shows none: "" when there is no union to show). The union
    of ``path`` (coverage_union.json of ``python -m bms_core coverage``) is shown only when every run it merged is a
    closed-loop run of this report: merged over other runs, its numbers would not be those of the runs shown here.
    Runs of the report that have coverage data and are not in the union are counted ("missing")."""
    if not path.exists():
        return None, ""
    cu = _load_json(path)
    if cu.get("status") != "ok":
        return None, ""

    def folder(p) -> str:
        return os.path.normcase(os.path.abspath(str(p)))

    listed = cu.get("runs") or []
    listed = [listed] if isinstance(listed, str) else listed       # MATLAB writes one run as a string, not a list
    merged = {folder(Path(str(c)).parent.parent) for c in listed}   # <run folder>/coverage/coverage.cvt
    here = {folder(p) for p in runs}
    if not merged:
        return None, f"the union of {path} does not list the runs it merged"
    outside = merged - here
    if outside:
        return None, (f"the union of {path} was merged over other runs ({len(outside)} of its {len(merged)} run(s) are not "
                      "runs of this report); python -m bms_core coverage --run <the runs of this report> --out <folder> "
                      "merges theirs, and report --coverage-union <folder>/coverage_union.json shows it")
    with_data = {folder(p) for p in runs if (Path(p) / "coverage" / "coverage.cvt").exists()}
    return {"rows": coverage_rows(cu), "n_runs": cu.get("n_runs"), "created": cu.get("created_utc", ""), "path": str(path),
            "missing": len(with_data - merged)}, ""


def _llvm_limitation(cov_union_llvm: Optional[dict]) -> list[str]:
    """The limitation line of a shown union of LLVM coverage; none without it."""
    if not cov_union_llvm:
        return []
    missing = cov_union_llvm.get("missing") or 0
    return [f"Structural coverage of section 5c is the union over {cov_union_llvm.get('n_runs')} closed-loop run(s) of the "
            f"Python engine of one clang build with coverage (LLVM source-based coverage: line, region, branch, MC/DC, "
            f"function); it is counted otherwise than Simulink Coverage and never merged with it."
            + (f" {missing} closed-loop run(s) of this report with LLVM coverage data are not in that union." if missing else "")]


def _coverage_union_llvm(path: Path, runs: list) -> Optional[dict]:
    """The union of LLVM coverage the report shows (coverage_union_llvm.json of ``python -m bms_core coverage --tool
    llvm``, addition of 2026-11-22), or None. As for Simulink Coverage it is shown only when every run it merged is a
    closed-loop run of this report; it is never merged with Simulink Coverage."""
    if not path.exists():
        return None
    cu = _load_json(path)
    if cu.get("status") != "ok" or cu.get("tool") != "llvm":
        return None

    def folder(p) -> str:
        return os.path.normcase(os.path.abspath(str(p)))

    merged = {folder(p) for p in cu.get("runs") or []}
    here = {folder(p) for p in runs}
    if not merged or merged - here:
        return None
    with_data = {folder(p) for p in runs if (Path(p) / "coverage" / "dut.profdata").exists()}
    return {"rows": coverage_rows(cu), "n_runs": cu.get("n_runs"), "created": cu.get("created", ""), "path": str(path),
            "dll": str(cu.get("dll_sha256", ""))[:12], "missing": len(with_data - merged)}


# ----------------------------------------------------------------------------- entry point
def _summary_css():
    """The style of the verdict summaries, once in the head of the report (a text of the platform, not escaped)."""
    from markupsafe import Markup
    from bms_core.report.verdict_summary import SUMMARY_CSS
    return Markup(SUMMARY_CSS)


def build_report(*, out: Path, suites: Iterable[Path] = (), runs: Iterable[Path] = (), kill_matrix: Optional[Path] = None,
                 reqset: Optional[Path] = None, title: str = "BMS SILS verification report",
                 standards_map: Optional[Path] = None, direction_doc: Optional[Path] = None,
                 coverage_union: Optional[Path] = None, identification: Optional[Path] = None,
                 plant_dir: Optional[Path] = None, dut_notes=None, coverage_union_llvm: Optional[Path] = None) -> Path:
    rs_ctx = reqset_context(Path(reqset)) if reqset else None
    suite_ctx = [_suite_context(Path(p), dut_notes) for p in suites]
    run_pairs = [(Path(p), _run_context(Path(p), rs_ctx, dut_notes)) for p in runs]
    run_ctx = [c for _p, c in run_pairs if c]
    run_ctx.sort(key=lambda r: (VERDICT_ORDER.get(r["verdict"], 9), r["run_id"] or ""))
    for r in run_ctx:
        r["counted_by_suite"] = _counted_by_suite(r, suite_ctx)
    kill = _kill_context(Path(kill_matrix)) if kill_matrix else None
    std_path = Path(standards_map) if standards_map else ROOT / "docs" / "standards_evidence_map.yaml"
    standards = yaml.safe_load(std_path.read_text(encoding="utf-8")) if std_path.exists() else {"disclaimer": "", "items": []}
    cu_path = Path(coverage_union) if coverage_union else ROOT / "reports" / "coverage" / "coverage_union.json"
    cov_union, cov_note = _coverage_union(cu_path, [p for p, c in run_pairs if c])
    cul_path = Path(coverage_union_llvm) if coverage_union_llvm else ROOT / "reports" / "coverage" / "coverage_union_llvm.json"
    cov_union_llvm = _coverage_union_llvm(cul_path, [p for p, c in run_pairs if c])
    ident_path = Path(identification) if identification else ROOT / "reports" / "identification" / "study.json"
    ident = identification_context(ident_path if ident_path.exists() else None)
    pv = plant_validity_context(plant_dir)
    overall = collections.Counter()
    for s in suite_ctx:
        overall.update(s["counts"])
    for r in run_ctx:
        if not r["counted_by_suite"]:
            overall[r["verdict"]] += 1
    map_stages = {st["stage"] for st in (pv or {}).get("stages") or [] if st["kind"] == "map"}
    for e in (ident or {}).get("envelopes") or []:
        e["superseded"] = e.get("stage") in map_stages
    ctx = {
        "title": title, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool": {"bms_core": __version__, "python": platform.python_version(), "host": platform.node()},
        "reqset": rs_ctx, "suites": suite_ctx, "runs": run_ctx, "trace": _traceability(rs_ctx, suite_ctx, run_ctx),
        "kill": kill, "overall": {v: overall.get(v, 0) for v in ("PASS", "FAIL", "INCONCLUSIVE")},
        "limitations": (_limitations(rs_ctx, suite_ctx, run_ctx, kill, cov_union, ident, pv, cov_note)
                        + _llvm_limitation(cov_union_llvm) + _adapter_limitation(suite_ctx, run_ctx)),
        "standards": standards,
        "coverage_union": cov_union, "identification": ident, "plant_validity": pv, "pc_label": POSITIVE_CONTROL_LABEL,
        "coverage_union_llvm": cov_union_llvm,
        "summary_css": _summary_css(), "summary_rows": [r["summary_row"] for r in run_ctx if r.get("summary_row")],
    }
    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=select_autoescape(["html", "j2"]))
    html = env.get_template("report.html.j2").render(**ctx)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
