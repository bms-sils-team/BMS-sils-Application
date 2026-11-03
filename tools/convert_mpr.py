#!/usr/bin/env python3
"""Convert Bio-Logic .mpr files (EC-Lab / BT-Lab) into plain CSV plus a JSON sidecar.

Usage (from the repository root):
  python tools/convert_mpr.py <file.mpr> [<file.mpr> ...]
  python tools/convert_mpr.py --force "<data root>/zenodo_10637534/Expt 4 - .../Set 1/<name>.mpr"

Output: for a source file <data root>/<dataset>/<relative path>/<name>.mpr the converter writes
  <data root>/<dataset>/derived/<relative path>/<name>.csv    (the time series)
  <data root>/<dataset>/derived/<relative path>/<name>.json   (sidecar: provenance and filters)
The raw file is only read. A conversion is skipped when both outputs exist and the sidecar
records the same source SHA-256 and converter version (use --force to redo it). The data root
is --data-root, else the environment variable BMS_SILS_DATA when set and not empty, else
<repo>/../data.

CSV columns (header line, then one row per kept sample):
  t_s         time since the start of the file [s], rounded to 0.1 ms, strictly increasing
  i_a         current [A], +charge / -discharge (Bio-Logic "I/mA" / 1000; sign checked)
  v_v         cell voltage [V] (Bio-Logic "Ewe/V")
  temp_c      surface temperature [degC] ("Temperature/degC"; NaN when the file has none)
  ns          sequence (step) index "Ns" of the technique
  half_cycle  Bio-Logic "half cycle" counter
  flags       Bio-Logic flags byte (bits 0-1 mode, 2 ox/red, 3 error, 4 control changes,
              5 Ns changes, 7 counter increment)
  row         0-based row index of the sample in the .mpr data block

Row filters, applied in this order (a row is counted under the first rule that drops it):
  nan                  t, v or i is NaN
  v_out_of_range       v outside [--v-min, --v-max] = [2.0, 4.4] V by default. The cycler safety
                       limits of the Imperial Expt 4 program are 2.45 V / 4.25 V, so a reading
                       outside the widened window is not a cell voltage (lead fault readings
                       of -0.16 V and 10.16 V in Expt 4 cell D Set 1 part 1)
  fault_step           every remaining row of a step block (maximal run of rows with equal Ns)
                       in which at least --fault-fraction (0.5) of the rows failed
                       v_out_of_range: in-range readings interleaved with a lead fault are
                       noise, not cell data
  time_not_increasing  t (after rounding) not above the largest earlier kept t
The sidecar reports, per rule, the number of rows dropped and where they occur relative to the
step blocks (Ns, first/last row, time range, position in the block).

Requires galvani (pip install galvani); tested with galvani 0.5.0.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

CONVERTER_VERSION = "1.0.0"
REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_ROOT = REPO_ROOT.parent / "data"   # used when BMS_SILS_DATA is not set (default_data_root)
V_MIN = 2.0
V_MAX = 4.4
FAULT_FRACTION = 0.5
T_DECIMALS = 4
MAX_WHERE = 25
COLUMNS = ["t_s", "i_a", "v_v", "temp_c", "ns", "half_cycle", "flags", "row"]
CSV_FORMAT = "%.4f,%.7f,%.6f,%.3f,%d,%d,%d,%d"
RULES = {
    "nan": "t, v or i is NaN",
    "v_out_of_range": "cell voltage outside [v_min, v_max]; the cycler safety limits are 2.45/4.25 V, "
                      "so such a reading is a lead/sense fault, not a cell voltage",
    "fault_step": "remaining rows of a step block (run of equal Ns) in which at least fault_fraction of the "
                  "rows failed v_out_of_range (in-range readings interleaved with a lead fault)",
    "time_not_increasing": "time stamp (rounded to 0.1 ms) not above the largest earlier kept time stamp",
}


# ---------------------------------------------------------------- pure functions (unit tested)
def step_blocks(ns: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Start (inclusive) and end (exclusive) row indices of the maximal runs of equal Ns."""
    ns = np.asarray(ns)
    n = ns.size
    if n == 0:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    change = np.flatnonzero(ns[1:] != ns[:-1]) + 1
    starts = np.r_[0, change].astype(np.int64)
    ends = np.r_[change, n].astype(np.int64)
    return starts, ends


def filter_rows(t, v, i, ns, v_min: float = V_MIN, v_max: float = V_MAX,
                fault_fraction: float = FAULT_FRACTION, t_decimals: int = T_DECIMALS):
    """Apply the row filters. Returns (keep, reason, t_rounded).

    keep    bool mask of kept rows
    reason  array of rule names ('' for kept rows): the first rule that dropped the row
    t_rounded  t rounded to t_decimals (the value written to the CSV)
    """
    t = np.asarray(t, dtype=float)
    v = np.asarray(v, dtype=float)
    i = np.asarray(i, dtype=float)
    ns = np.asarray(ns)
    n = t.size
    if not (v.size == n and i.size == n and ns.size == n):
        raise ValueError("t, v, i and ns must have the same length")
    reason = np.full(n, "", dtype=object)

    bad_nan = np.isnan(t) | np.isnan(v) | np.isnan(i)
    reason[bad_nan] = "nan"

    with np.errstate(invalid="ignore"):
        bad_v = ((v < v_min) | (v > v_max)) & ~bad_nan
    reason[bad_v] = "v_out_of_range"

    starts, ends = step_blocks(ns)
    fault = np.zeros(n, dtype=bool)
    if starts.size:
        n_bad = np.add.reduceat(bad_v.astype(np.int64), starts)
        frac = n_bad / (ends - starts)
        for s, e, f in zip(starts, ends, frac):
            if f >= fault_fraction and f > 0:
                fault[s:e] = True
    fault &= (reason == "")
    reason[fault] = "fault_step"

    t_r = np.round(t, t_decimals)
    keep = reason == ""
    idx = np.flatnonzero(keep)
    if idx.size:
        tk = t_r[idx]
        prev_max = np.maximum.accumulate(np.r_[-np.inf, tk[:-1]])
        # a row is dropped when it does not exceed every earlier kept stamp. A dropped stamp is
        # <= the running maximum, so including it in the maximum changes nothing: one pass is exact
        drop = ~(tk > prev_max)
        reason[idx[drop]] = "time_not_increasing"
        keep[idx[drop]] = False
    return keep, reason, t_r


def describe_drops(reason: np.ndarray, rule: str, t: np.ndarray, ns: np.ndarray,
                   max_blocks: int = MAX_WHERE) -> dict:
    """Where the rows dropped by one rule occur, relative to the step blocks."""
    hit = reason == rule
    out = {"n_dropped": int(hit.sum()), "n_blocks": 0, "by_ns": {}, "position": {}, "blocks": [],
           "blocks_truncated": False}
    if not hit.any():
        return out
    starts, ends = step_blocks(ns)
    by_ns: dict[str, int] = {}
    pos_count: dict[str, int] = {}
    blocks = []
    for b, (s, e) in enumerate(zip(starts, ends)):
        h = np.flatnonzero(hit[s:e])
        if h.size == 0:
            continue
        nb = int(h.size)
        size = int(e - s)
        if nb == size:
            pos = "whole_block"
        elif h[-1] == size - 1 and np.all(np.diff(h) == 1):
            pos = "block_end"
        elif h[0] == 0 and np.all(np.diff(h) == 1):
            pos = "block_start"
        else:
            pos = "inside_block"
        key = str(int(ns[s]))
        by_ns[key] = by_ns.get(key, 0) + nb
        pos_count[pos] = pos_count.get(pos, 0) + 1
        if len(blocks) < max_blocks:
            first = int(s + h[0])
            last = int(s + h[-1])
            blocks.append({"block": b, "ns": int(ns[s]), "block_rows": [int(s), int(e - 1)], "block_size": size,
                           "n_dropped": nb, "first_row": first, "last_row": last,
                           "t_first_s": _num(t[first]), "t_last_s": _num(t[last]), "position": pos})
    out["n_blocks"] = int(sum(pos_count.values()))
    out["by_ns"] = by_ns
    out["position"] = pos_count
    out["blocks"] = blocks
    out["blocks_truncated"] = out["n_blocks"] > len(blocks)
    return out


def dropped_spans(keep: np.ndarray, t: np.ndarray, ns: np.ndarray, max_spans: int = MAX_WHERE) -> list:
    """Contiguous runs of dropped rows (any rule), largest first."""
    d = ~np.asarray(keep, dtype=bool)
    if not d.any():
        return []
    edges = np.flatnonzero(np.diff(np.r_[0, d.astype(np.int8), 0]))
    runs = edges.reshape(-1, 2)
    order = np.argsort(-(runs[:, 1] - runs[:, 0]), kind="stable")[:max_spans]
    spans = []
    for s, e in runs[order]:
        spans.append({"first_row": int(s), "last_row": int(e - 1), "n_rows": int(e - s),
                      "t_first_s": _num(t[s]), "t_last_s": _num(t[e - 1]),
                      "ns_values": sorted(int(x) for x in np.unique(ns[s:e])),
                      "kept_before_row": int(s - 1) if s > 0 else None})
    return spans


def sign_check(t, i, v, ns, min_duration_s: float = 60.0, min_current_a: float = 0.05) -> dict:
    """Constant-sign current steps: discharge (i < 0) must lower the voltage, charge must raise it."""
    starts, ends = step_blocks(ns)
    n_dis = n_dis_ok = n_chg = n_chg_ok = 0
    for s, e in zip(starts, ends):
        if e - s < 3 or t[e - 1] - t[s] < min_duration_s:
            continue
        seg = i[s:e]
        if np.all(seg < -min_current_a):
            n_dis += 1
            n_dis_ok += int(v[e - 1] < v[s])
        elif np.all(seg > min_current_a) and (np.max(v[s:e]) - np.min(v[s:e])) > 0.01:
            n_chg += 1
            n_chg_ok += int(v[e - 1] > v[s])
    ok = (n_dis + n_chg) > 0 and n_dis_ok >= 0.95 * n_dis and n_chg_ok >= 0.95 * n_chg
    return {"discharge_steps": n_dis, "discharge_steps_v_falling": n_dis_ok,
            "charge_steps": n_chg, "charge_steps_v_rising": n_chg_ok, "ok": bool(ok),
            "rule": f"steps of >= {min_duration_s:g} s with all |i| > {min_current_a:g} A: "
                    "voltage must fall over a discharge step and rise over a charge step (>= 95 %)"}


def _num(x):
    x = float(x)
    return None if not np.isfinite(x) else round(x, 6)


# ---------------------------------------------------------------- file handling
def default_data_root() -> Path:
    """BMS_SILS_DATA when set and not empty (as bms_engine.data.data_root), else <repo>/../data."""
    env = os.environ.get("BMS_SILS_DATA", "").strip()
    return Path(env) if env else DEFAULT_DATA_ROOT


def sha256_of(path: Path, chunk: int = 8 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def galvani_version() -> str:
    try:
        from importlib.metadata import version
        return version("galvani")
    except Exception:  # pragma: no cover - metadata missing
        return "unknown"


def derived_paths(src: Path, data_root: Path) -> tuple[Path, Path]:
    """<root>/<dataset>/<rel>/<name>.mpr -> <root>/<dataset>/derived/<rel>/<name>.csv / .json"""
    src = src.resolve()
    root = data_root.resolve()
    try:
        rel = src.relative_to(root)
    except ValueError as e:
        raise ValueError(f"{src} is not under the data root {root}; pass --data-root or --out") from e
    if len(rel.parts) < 2:
        raise ValueError(f"{src}: expected <data root>/<dataset>/.../<file>.mpr")
    if rel.parts[1] == "derived":
        raise ValueError(f"{src} is already inside a derived folder")
    out_csv = root / rel.parts[0] / "derived" / Path(*rel.parts[1:]).with_suffix(".csv")
    return out_csv, out_csv.with_suffix(".json")


def _pick(names, candidates, required=True):
    for c in candidates:
        if c in names:
            return c
    for c in candidates:            # prefix match, e.g. "Temperature/" + degree sign + "C"
        for n in names:
            if n.startswith(c):
                return n
    if required:
        raise KeyError(f"none of the columns {candidates} found; file has {list(names)}")
    return None


def read_mpr(src: Path):
    from galvani import BioLogic
    m = BioLogic.MPRfile(str(src))
    d = m.data
    names = d.dtype.names
    col = {
        "t": _pick(names, ["time/s"]),
        "i": _pick(names, ["I/mA", "<I>/mA"]),
        "v": _pick(names, ["Ewe/V", "<Ewe>/V"]),
        "temp": _pick(names, ["Temperature/"], required=False),
        "ns": _pick(names, ["Ns"]),
        "hc": _pick(names, ["half cycle"], required=False),
        "flags": _pick(names, ["flags"], required=False),
    }
    n = len(d)
    arr = {
        "t": np.asarray(d[col["t"]], dtype=float),
        "i": np.asarray(d[col["i"]], dtype=float) / 1000.0,
        "v": np.asarray(d[col["v"]], dtype=float),
        "temp": np.asarray(d[col["temp"]], dtype=float) if col["temp"] else np.full(n, np.nan),
        "ns": np.asarray(d[col["ns"]], dtype=np.int64),
        "hc": np.asarray(d[col["hc"]], dtype=np.int64) if col["hc"] else np.zeros(n, dtype=np.int64),
        "flags": np.asarray(d[col["flags"]], dtype=np.int64) if col["flags"] else np.zeros(n, dtype=np.int64),
    }
    ts = getattr(m, "timestamp", None)
    start = ts.isoformat() if ts is not None else None
    if start is None and getattr(m, "startdate", None) is not None:
        start = _dt.datetime.combine(m.startdate, _dt.time()).isoformat()
    meta = {"columns": list(names), "column_map": col, "start_datetime": start,
            "start_datetime_source": "galvani MPRfile.timestamp (log module)" if ts is not None else "startdate only"}
    return arr, meta


def convert(src: Path, out_csv: Path, out_json: Path, data_root: Path | None = None, force: bool = False,
            v_min: float = V_MIN, v_max: float = V_MAX, fault_fraction: float = FAULT_FRACTION,
            log=print) -> dict:
    src = Path(src)
    src_sha = sha256_of(src)
    if not force and out_csv.is_file() and out_json.is_file():
        try:
            old = json.loads(out_json.read_text(encoding="utf-8"))
            if old.get("source_sha256") == src_sha and old.get("converter_version") == CONVERTER_VERSION:
                log(f"up to date: {out_csv}")
                return old
        except (OSError, ValueError):
            pass
    arr, meta = read_mpr(src)
    keep, reason, t_r = filter_rows(arr["t"], arr["v"], arr["i"], arr["ns"], v_min, v_max, fault_fraction)
    n_total = int(keep.size)
    rules = []
    for name, desc in RULES.items():
        w = describe_drops(reason, name, arr["t"], arr["ns"])
        rules.append({"rule": name, "description": desc, **w})
    idx = np.flatnonzero(keep)
    if idx.size < 2:
        raise ValueError(f"{src}: fewer than 2 rows kept")
    tk = t_r[idx]
    assert np.all(np.diff(tk) > 0), "internal error: time not strictly increasing after filtering"
    sc = sign_check(tk, arr["i"][idx], arr["v"][idx], arr["ns"][idx])
    if not sc["ok"]:
        raise ValueError(f"{src}: sign check failed ({sc}); current sign convention unclear")

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    tmp_csv = out_csv.with_name(out_csv.name + ".tmp")
    table = np.column_stack([tk, arr["i"][idx], arr["v"][idx], arr["temp"][idx],
                             arr["ns"][idx], arr["hc"][idx], arr["flags"][idx], idx])
    with open(tmp_csv, "w", encoding="utf-8", newline="\n") as f:
        f.write(",".join(COLUMNS) + "\n")
        np.savetxt(f, table, fmt=CSV_FORMAT)
    os.replace(tmp_csv, out_csv)

    rel_src = None
    if data_root is not None:
        try:
            rel_src = src.resolve().relative_to(Path(data_root).resolve()).as_posix()
        except ValueError:
            rel_src = None
    temp_k = arr["temp"][idx]
    side = {
        "converter": "tools/convert_mpr.py",
        "converter_version": CONVERTER_VERSION,
        "created_utc": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "source_path": src.resolve().as_posix(),
        "source_relpath": rel_src,
        "source_size_bytes": src.stat().st_size,
        "source_sha256": src_sha,
        "galvani_version": galvani_version(),
        "numpy_version": np.__version__,
        "start_datetime": meta["start_datetime"],
        "start_datetime_source": meta["start_datetime_source"],
        "mpr_columns": meta["columns"],
        "column_map": meta["column_map"],
        "csv": out_csv.name,
        "csv_columns": COLUMNS,
        "csv_units": {"t_s": "s since file start", "i_a": "A, +charge/-discharge", "v_v": "V", "temp_c": "degC",
                      "ns": "-", "half_cycle": "-", "flags": "-", "row": "0-based row in the .mpr data"},
        "rows_total": n_total,
        "rows_kept": int(idx.size),
        "rows_dropped": int(n_total - idx.size),
        "parameters": {"v_min": v_min, "v_max": v_max, "fault_fraction": fault_fraction, "t_decimals": T_DECIMALS},
        "rules": rules,
        "dropped_spans": dropped_spans(keep, arr["t"], arr["ns"]),
        "kept": {"t_first_s": _num(tk[0]), "t_last_s": _num(tk[-1]),
                 "i_min_a": _num(arr["i"][idx].min()), "i_max_a": _num(arr["i"][idx].max()),
                 "v_min_v": _num(arr["v"][idx].min()), "v_max_v": _num(arr["v"][idx].max()),
                 "temp_min_c": _num(np.nanmin(temp_k)) if np.isfinite(temp_k).any() else None,
                 "temp_max_c": _num(np.nanmax(temp_k)) if np.isfinite(temp_k).any() else None,
                 "dt_min_s": _num(np.diff(tk).min()), "dt_max_s": _num(np.diff(tk).max())},
        "sign_check": sc,
    }
    tmp_json = out_json.with_name(out_json.name + ".tmp")
    tmp_json.write_text(json.dumps(side, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp_json, out_json)
    summary = ", ".join(f"{r['rule']} {r['n_dropped']}" for r in rules)
    log(f"wrote {out_csv} ({idx.size} of {n_total} rows kept; dropped: {summary})")
    return side


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("files", nargs="+", type=Path, help=".mpr file(s)")
    ap.add_argument("--data-root", type=Path, default=None,
                    help=f"public data root (default: BMS_SILS_DATA if set and not empty, else {DEFAULT_DATA_ROOT})")
    ap.add_argument("--out", type=Path, default=None, help="output CSV path (single input only)")
    ap.add_argument("--force", action="store_true", help="convert even when the outputs are up to date")
    ap.add_argument("--v-min", type=float, default=V_MIN)
    ap.add_argument("--v-max", type=float, default=V_MAX)
    ap.add_argument("--fault-fraction", type=float, default=FAULT_FRACTION)
    args = ap.parse_args(argv)
    if args.out is not None and len(args.files) != 1:
        ap.error("--out needs exactly one input file")
    data_root = args.data_root if args.data_root is not None else default_data_root()
    n_err = 0
    for src in args.files:
        try:
            if not src.is_file():
                raise FileNotFoundError(f"{src} not found")
            if args.out is not None:
                out_csv = args.out
                out_json = out_csv.with_suffix(".json")
            else:
                out_csv, out_json = derived_paths(src, data_root)
            convert(src, out_csv, out_json, data_root=data_root, force=args.force,
                    v_min=args.v_min, v_max=args.v_max, fault_fraction=args.fault_fraction)
        except Exception as e:  # report every file, fail at the end
            n_err += 1
            print(f"ERROR {src}: {e}", file=sys.stderr)
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
