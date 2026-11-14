"""The overview plot of a long run (bms_core/long_run.py): the sparse log and the events of days of simulated time on
one page. Run information only: a long run is not judged."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Optional

from bms_core.report.render import _draw_rows

PLOT_NAME = "long_run.png"
#: the first change of these signals is marked in the plot, in this order
MARKED = ("fw_supply_hold", "charge_enable", "discharge_enable", "fault_mask", "rpt_power_mode", "status", "pack_empty",
          "pack_full")


def _columns(path: Path) -> dict:
    """The columns of the sparse log as lists of numbers (a last line that was not written to its end is left out)."""
    text = path.read_text(encoding="utf-8")
    rows = list(csv.DictReader(text[:text.rfind("\n") + 1].splitlines()))
    names = [k for k in (rows[0] if rows else {}) if k is not None]
    try:
        return {k: [float(r[k]) for r in rows] for k in names}
    except (TypeError, ValueError):
        return {}


def time_axis(seconds: float) -> tuple[float, str]:
    """(divisor, unit) of the time axis for a run of this length: minutes, hours or days."""
    if seconds <= 2 * 3600:
        return 60.0, "min"
    if seconds <= 3 * 86400:
        return 3600.0, "h"
    return 86400.0, "d"


def plot_long_run(run_dir) -> Optional[Path]:
    """Draw long_run.png into the folder of a long run: group voltages, pack current, state of charge and the outputs
    of the firmware over the whole run, with the first change of the marked signals. Returns the file, or None when
    matplotlib is missing or the folder holds no sparse log."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return None
    run_dir = Path(run_dir)
    record_file, log_file, events_file = run_dir / "long_run.json", run_dir / "signals_sparse.csv", run_dir / "events.csv"
    if not (record_file.is_file() and log_file.is_file()):
        return None
    record = json.loads(record_file.read_text(encoding="utf-8"))
    log = _columns(log_file)
    if not log or not log.get("t"):
        return None
    events = []
    if events_file.is_file():
        with open(events_file, newline="", encoding="utf-8") as fh:
            events = list(csv.DictReader(fh))
    divisor, unit = time_axis(log["t"][-1])
    t = [x / divisor for x in log["t"]]

    rows = [("charge FET", log["charge_enable"], 1.0), ("discharge FET", log["discharge_enable"], 1.0)]
    for column, label, top in (("fw_supply_hold", "supply hold", 1.0), ("rpt_fault_pin", "fault pin", 1.0),
                               ("rpt_power_mode", "power mode", 2.0)):
        if any(v == v for v in log.get(column, [])):
            rows.append((label, log[column], top))
    fig, axes = plt.subplots(4, 1, figsize=(9.5, 9.0), sharex=True, constrained_layout=True)
    ax = axes[0]
    ax.step(t, log["max_group_voltage_v"], where="post", lw=1.2, color="k", label="highest group")
    ax.step(t, log["min_group_voltage_v"], where="post", lw=1.2, color="0.45", ls="--", label="lowest group")
    ax.set_ylabel("V")
    ax.legend(fontsize=7, loc="best")
    ax.grid(alpha=0.3)
    axes[1].step(t, log["pack_current_a"], where="post", lw=1.2, color="k", label="pack current (+ charge)")
    axes[1].set_ylabel("A")
    axes[1].legend(fontsize=7, loc="best")
    axes[1].grid(alpha=0.3)
    axes[2].step(t, [100.0 * v for v in log["soc_max"]], where="post", lw=1.2, color="k", label="highest group")
    axes[2].step(t, [100.0 * v for v in log["soc_min"]], where="post", lw=1.2, color="0.45", ls="--", label="lowest group")
    axes[2].set_ylabel("state of charge [%]")
    axes[2].legend(fontsize=7, loc="best")
    axes[2].grid(alpha=0.3)
    _draw_rows(axes[3], t, rows)
    axes[3].set_title("outputs of the firmware (power mode: 0 run, 1 low power, 2 shut down)", fontsize=7, loc="left")
    axes[3].set_ylabel("firmware")
    axes[3].set_xlabel(f"time [{unit}]")

    marked = []
    for signal in MARKED:
        first = next((e for e in events if e["signal"] == signal), None)
        if first is not None:
            marked.append(first)
    for e in marked:
        x = float(e["t"]) / divisor
        for a in axes:
            a.axvline(x, color="tab:red", ls=":", lw=0.9)
    if marked:
        text = "; ".join(f"{e['signal']} {e['from']} -> {e['to']} after {e['after']}" for e in marked[:3])
        axes[0].set_title("first changes: " + text + (" ..." if len(marked) > 3 else ""), fontsize=7, loc="left")
    model, problem = record.get("pack_model", {}), record.get("dut_problem")
    if problem:                                        # where the run ended: the last tick whose calls returned
        for a in axes:
            a.axvline(t[-1], color="tab:red", lw=1.4)
        axes[3].set_title(f"the run ended with a DUT problem ({problem.get('reason_code', '')}) at the red line", fontsize=7,
                          loc="right", color="tab:red")
    fig.suptitle(f"{record.get('id', '')}: long run, {record.get('run', {}).get('simulated', '')} simulated, quasi-static pack "
                 f"({model.get('stage', '')}, {model.get('ns', '')}S{model.get('np', '')}P); not judged", fontsize=10)
    out = run_dir / PLOT_NAME
    fig.savefig(out, format="png", dpi=105)
    plt.close(fig)
    return out
