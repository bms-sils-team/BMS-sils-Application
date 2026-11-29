"""The deviations with which the platform's pack stands for the cells of a measured module (command line).

The platform builds a pack from one cell file and per-cell deviations in percent. For the comparison "the platform's
pack as it is" (docs/module_blind_check.md, section 7) the deviations of the cells of a module come from their
single-cell records only, by two fixed rules:

* capacity: the capacity of the cell over the capacity of the cell file of the platform, minus one;
* R0: the mean, over the R0 points of the cell (one per 10 s discharge pulse), of the R0 of the cell over the R0 of the
  cell file at the SOC of that point, minus one. The cell file is looked up as the plant looks it up: linear in SOC,
  held beyond its ends, at the temperature given.

Every other deviation stays zero. The input is the summary that ``bms_engine.ident.run_piombo_cells`` writes
(``summary.json``: per cell its capacity and its R0 points); the output is a deviation file for
``tools/module_check/run_check.py --platform-stage ... --deviation ...``, with the cells in the order given here, which
has to be the order of the branch currents of the record.

Usage (from the root of the working tree, Python 3.12 with -P):
    py -3.12 -P tools/module_check/platform_deviation.py --summary <summary.json> --stage <cell file>
        --cells P7 P17 P19 P13 --out <deviation.json> [--temperature-c 25]
Exit code: 0 written, 2 an input the tool cannot use.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _folder in (str(REPO), str(HERE)):           # with -P neither the tree nor this folder is on sys.path by itself
    if _folder not in sys.path:
        sys.path.insert(0, _folder)

from bms_core.pyengine.cells import CellTables, load_cell  # noqa: E402

R0_COLUMN = 1                    # the column of R0 in ``CellTables.column`` (OCV, R0, R1, tau1, R2, tau2, ...)


class DeviationError(ValueError):
    """An input the tool cannot use (exit code 2)."""


def deviation_of(stage: CellTables, capacity_ah: float, r0_soc: Sequence[float], r0_ohm: Sequence[float], *,
                 temperature_k: float = 298.15) -> dict:
    """The two deviations of one cell in percent, with the numbers they come from."""
    soc = np.asarray(r0_soc, dtype=float).ravel()
    r0 = np.asarray(r0_ohm, dtype=float).ravel()
    if soc.size == 0 or soc.size != r0.size:
        raise DeviationError("a cell needs at least one R0 point, with one SOC per value")
    if not (np.all(np.isfinite(soc)) and np.all(np.isfinite(r0)) and np.all(r0 > 0)):
        raise DeviationError("the R0 points of a cell must be finite and positive")
    if not (np.isfinite(capacity_ah) and capacity_ah > 0):
        raise DeviationError("the capacity of a cell must be a positive number")
    bp = np.asarray(stage.soc_bp, dtype=float).ravel()
    table = np.asarray(stage.column(float(temperature_k)), dtype=float)[:, R0_COLUMN]
    r0_stage = np.interp(soc, bp, table)                 # linear in SOC, held beyond the ends: the plant's lookup
    ratio = r0 / r0_stage
    return {"capacity_pct": 100.0 * (float(capacity_ah) / float(stage.capacity_ah) - 1.0),
            "r0_pct": 100.0 * (float(np.mean(ratio)) - 1.0),
            "n_r0_points": int(soc.size), "r0_ratio_min": float(ratio.min()), "r0_ratio_max": float(ratio.max())}


def deviations(summary: dict, stage: CellTables, cells: Sequence[str], *, temperature_k: float = 298.15) -> tuple:
    """``(deviation, detail)``: the deviation file content for ``cells`` in that order, and per cell what it was
    computed from. ``summary`` is the content of the summary of the cell identification."""
    rows = {str(row.get("cell")): row for row in summary.get("cells", []) if isinstance(row, dict)}
    out = {"capacity_pct": [], "r0_pct": []}
    detail = []
    for name in cells:
        row = rows.get(str(name))
        if row is None:
            raise DeviationError(f"the summary holds no cell {name} (it holds {', '.join(sorted(rows)) or 'none'})")
        try:
            points = row["r0_points"]
            one = deviation_of(stage, float(row["capacity_ah"]), points["soc"], points["r0_ohm"],
                               temperature_k=temperature_k)
        except (KeyError, TypeError) as e:
            raise DeviationError(f"cell {name}: the summary lacks {e}") from None
        out["capacity_pct"].append(one["capacity_pct"])
        out["r0_pct"].append(one["r0_pct"])
        detail.append(dict(cell=str(name), capacity_ah=float(row["capacity_ah"]), **one))
    return out, detail


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--summary", required=True, help="summary.json of the cell identification")
    ap.add_argument("--stage", required=True, help="the cell file of the platform's pack")
    ap.add_argument("--cells", nargs="+", required=True, help="the cells in the order of the branch currents")
    ap.add_argument("--out", required=True, help="the deviation file to write (JSON)")
    ap.add_argument("--temperature-c", type=float, default=25.0, help="temperature of the table lookup, degC")
    a = ap.parse_args(argv)
    try:
        try:
            summary = json.loads(Path(a.summary).read_text(encoding="utf-8-sig"))
        except OSError as e:
            raise DeviationError(f"summary {a.summary}: {e.strerror or e}") from None
        except ValueError as e:
            raise DeviationError(f"summary {a.summary} is not JSON: {e}") from None
        if not isinstance(summary, dict):
            raise DeviationError(f"summary {a.summary} must be a JSON object")
        stage = load_cell(Path(a.stage).stem, Path(a.stage))
        dev, detail = deviations(summary, stage, a.cells, temperature_k=a.temperature_c + 273.15)
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes((json.dumps(dev, indent=2, allow_nan=False) + "\n").encode("utf-8"))
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"platform cell file {Path(a.stage).name}: capacity {float(stage.capacity_ah):.4f} Ah")
    for row in detail:
        print(f"  {row['cell']:<5} capacity {row['capacity_ah']:.4f} Ah -> {row['capacity_pct']:+.3f} %; R0 over "
              f"{row['n_r0_points']} points -> {row['r0_pct']:+.3f} % (ratio {row['r0_ratio_min']:.4f} to "
              f"{row['r0_ratio_max']:.4f})")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
