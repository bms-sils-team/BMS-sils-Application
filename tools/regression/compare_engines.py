"""Back-to-back check of the Python closed-loop engine against recorded MATLAB runs (a RUN tool).

Every run folder of a fixture (default: tests/fixtures/closed_loop_baseline, the 24 runs of gate G-CL) is run again with
the Python engine from its own job.json, into ``--out``, and compared with the recording under the tolerances below,
which were fixed before the first comparison (plan of 2026-11-22):

* DUT inputs on every tick: group voltages within 1 mV, pack current within 1e-6 A, temperature equal;
* plant rows at the times both logs have: group voltages within 1 mV, currents within 1e-6 A;
* DUT outputs (status, trip states, enables, fault mask, counts) equal on every tick; a tick where they differ is
  listed, and it is an allowed exception only when a float32 input of that tick or the tick before differs and lies
  within 1 mV of a threshold of the job (target: none);
* telemetry, commands and report (when the run has them): equal on every tick (NaN equals NaN); since the first
  heat-model comparison (2026-11-22) a telemetry value may differ by one step of the firmware's measurement resolution
  at a tick whose inputs differ (compare_extra), each such tick listed;
* live.csv of a reference that ran in pieces (result.json ``live``; addition of 2026-11-22): the Python engine runs the
  job in pieces of the same length as fast as it can, and the two files have the same header, rows and times, values
  within the tolerances above and the firmware's enables and fault mask equal on every row (compare_live);
* the verdict, its checks and the plant envelope: the Python logs judged again (``bms_core.tier_b.judge_tier_b_full``,
  as ``compare_closed_loop.rejudge``) give the recorded verdict, the recorded checks (check id, requirement, verdict,
  reason code, basis, tolerance, in order) and the recorded status of the plant envelope. Fields that count the rows of
  plant.csv (``measured.samples``, ``n_samples``, ``n_outside`` and the sentences that quote them) depend on the log
  grid, which differs by design (MATLAB logs the steps of its variable-step solver, this engine a fixed grid of
  ts / 2): they are listed under ``grid_differences``, never hidden.

A noise fault cannot be reproduced (MATLAB randn); ``--noise-dir`` gives the noise sequences of the MATLAB runs
(``<run id>.json``: {signal: [values]}), which the injector then replays. A run with a noise fault and no sequence is
compared without its DUT inputs and outputs, and reported as such.

Usage (from the root of the working tree, Python 3.12 with -P and PYTHONPATH=<tree>):
    py -3.12 -P tools/regression/compare_engines.py --out <folder> [--fixture DIR] [--only RUN-...] [--noise-dir DIR]
        [--json report.json]
Exit code: 0 every run within the tolerances, 1 a difference, 2 a usage error.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import sys
import time
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEFAULT_FIXTURE = REPO / "tests" / "fixtures" / "closed_loop_baseline"
SCHEMA = "bms-sils/compare-engines/1"

TOL_V = 1e-3
TOL_I = 1e-6
TOL_T = 0.1                     # K: cell temperatures and the firmware's temperature of a run with a heat model
INPUTS_V = ("max_group_voltage_v", "min_group_voltage_v")
INPUT_I = "pack_current_a"
INPUT_T = "temperature_c"
OUTPUTS = ("status", "trip_cov", "trip_cuv", "trip_occ", "trip_ocd", "trip_ot", "trip_ut", "charge_enable",
           "discharge_enable", "fault_mask", "count_cov", "count_cuv", "count_occ", "count_ocd", "count_ot", "count_ut")
EXTRA_FILES = ("telemetry.csv", "commands.csv", "report.csv")
# one step of the measurement resolution of the shipped host examples (dut/*_example.json measurement_resolution)
QUANT_STEP = {"fw_max_group_voltage_v": 1e-3, "fw_min_group_voltage_v": 1e-3, "fw_pack_current_a": 1e-2,
              "fw_temperature_c": 0.1}


def read_csv(path: Path) -> tuple[list, list]:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    head = rows[0]
    return head, [[float(x) for x in r] for r in rows[1:]]


def _same(a: float, b: float) -> bool:
    return a == b or (math.isnan(a) and math.isnan(b))


def _diff(a: float, b: float) -> float:
    if _same(a, b):
        return 0.0
    if math.isnan(a) or math.isnan(b):
        return math.inf
    return abs(a - b)


def _f32(x: float) -> float:
    import numpy as np
    return float(np.float32(x))


def compare_signals(ref: Path, new: Path, thresholds: list, *, skip_inputs: bool = False, tol_t: float = 0.0) -> dict:
    """``tol_t``: 0 (the temperature input must be equal: a profile) or TOL_T for a run with a heat model, whose
    temperature input comes from the cell temperatures."""
    hr, rr = read_csv(ref / "signals.csv")
    hn, rn = read_csv(new / "signals.csv")
    out: dict = {"rows": [len(rr), len(rn)], "header_same": hr == hn, "max_dv": 0.0, "max_di": 0.0, "max_dt": 0.0,
                 "temperature_same": True, "output_ticks": [], "exceptions": []}
    if hr != hn or len(rr) != len(rn):
        out["ok"] = False
        return out
    col = {name: j for j, name in enumerate(hr)}
    times_same = all(_same(a[0], b[0]) for a, b in zip(rr, rn))
    out["times_same"] = times_same
    for k, (a, b) in enumerate(zip(rr, rn)):
        for name in INPUTS_V:
            out["max_dv"] = max(out["max_dv"], _diff(a[col[name]], b[col[name]]))
        out["max_di"] = max(out["max_di"], _diff(a[col[INPUT_I]], b[col[INPUT_I]]))
        out["max_dt"] = max(out["max_dt"], _diff(a[col[INPUT_T]], b[col[INPUT_T]]))
        if _diff(a[col[INPUT_T]], b[col[INPUT_T]]) > tol_t:
            out["temperature_same"] = False
        if any(not _same(a[col[o]], b[col[o]]) for o in OUTPUTS):
            out["output_ticks"].append(k)
    for k in out["output_ticks"]:
        near = []
        for kk in (k - 1, k):
            if kk < 0:
                continue
            for name in INPUTS_V:
                xa, xb = rr[kk][col[name]], rn[kk][col[name]]
                if _f32(xa) != _f32(xb) and any(abs(xa - th) <= TOL_V for th in thresholds):
                    near.append({"tick": kk, "input": name, "ref": xa, "new": xb})
            if tol_t > 0:
                xa, xb = rr[kk][col[INPUT_T]], rn[kk][col[INPUT_T]]
                if _f32(xa) != _f32(xb) and any(abs(xa - th) <= tol_t for th in thresholds):
                    near.append({"tick": kk, "input": INPUT_T, "ref": xa, "new": xb})
        if near:
            out["exceptions"].append({"tick": k, "near_threshold": near})
    unexplained = [k for k in out["output_ticks"] if not any(e["tick"] == k for e in out["exceptions"])]
    out["unexplained_output_ticks"] = unexplained[:50]
    if skip_inputs:
        out["ok"] = times_same
        out["note"] = "noise fault without a MATLAB sequence: DUT inputs and outputs not compared"
    else:
        out["ok"] = (times_same and out["max_dv"] <= TOL_V and out["max_di"] <= TOL_I and out["temperature_same"]
                     and not unexplained)
    return out


def compare_plant(ref: Path, new: Path) -> dict:
    hr, rr = read_csv(ref / "plant.csv")
    hn, rn = read_csv(new / "plant.csv")
    out: dict = {"header_same": hr == hn, "common_rows": 0, "max_dv": 0.0, "max_di": 0.0, "max_dt_cell": 0.0,
                 "max_dt_air": 0.0}
    cr = {name: j for j, name in enumerate(hr)}
    cn = {name: j for j, name in enumerate(hn)}
    by_t = {round(r[0], 9): r for r in rn}
    vcols = [c for c in hr if c.startswith("v_group_") and c in cn]
    tcols = [c for c in hr if c.startswith("temp_cell_") and c in cn]
    for a in rr:
        b = by_t.get(round(a[0], 9))
        if b is None:
            continue
        out["common_rows"] += 1
        for c in vcols:
            out["max_dv"] = max(out["max_dv"], _diff(a[cr[c]], b[cn[c]]))
        for c in ("i_pack_a", "i_cmd_a"):
            if c in cr and c in cn:
                out["max_di"] = max(out["max_di"], _diff(a[cr[c]], b[cn[c]]))
        for c in tcols:
            out["max_dt_cell"] = max(out["max_dt_cell"], _diff(a[cr[c]], b[cn[c]]))
        if "temp_amb_c" in cr and "temp_amb_c" in cn:
            out["max_dt_air"] = max(out["max_dt_air"], _diff(a[cr["temp_amb_c"]], b[cn["temp_amb_c"]]))
    out["ok"] = (out["header_same"] and out["common_rows"] > 0 and out["max_dv"] <= TOL_V and out["max_di"] <= TOL_I
                 and out["max_dt_cell"] <= TOL_T and out["max_dt_air"] <= TOL_T)
    return out


def _inputs_differ(sr: list, sn: list, k: int) -> bool:
    """True when a DUT input of tick k or k - 1 differs between the two signal logs."""
    for kk in (k - 1, k):
        if 0 <= kk < len(sr) and any(not _same(sr[kk][j], sn[kk][j]) for j in range(1, 5)):
            return True
    return False


def compare_extra(ref: Path, new: Path) -> dict:
    """telemetry.csv, commands.csv, report.csv: equal on every tick, with one listed exception for telemetry (addition
    of 2026-11-22, found on the first comparison of heat-model runs; telemetry is never judged): a value the firmware
    reads through its measurement resolution may differ by at most one step (QUANT_STEP) at a tick whose DUT inputs
    (or those of the tick before) differ, because an input within the tolerances can fall on the other side of a
    rounding edge of the firmware's own quantisation."""
    out: dict = {}
    _hs, sr = read_csv(ref / "signals.csv")
    _hs2, sn = read_csv(new / "signals.csv")
    for name in EXTRA_FILES:
        a, b = (ref / name).is_file(), (new / name).is_file()
        if not a and not b:
            continue
        if a != b:
            out[name] = {"ok": False, "note": "present in one run only"}
            continue
        hr, rr = read_csv(ref / name)
        hn, rn = read_csv(new / name)
        bad, exceptions = [], []
        for k, (x, y) in enumerate(zip(rr, rn)):
            cols = [j for j, (p, q) in enumerate(zip(x, y)) if not _same(p, q)]
            if not cols:
                continue
            step_ok = name == "telemetry.csv" and all(
                hr[j] in QUANT_STEP and abs(x[j] - y[j]) <= QUANT_STEP[hr[j]] * 1.001 for j in cols)
            if step_ok and _inputs_differ(sr, sn, k):
                exceptions.append({"tick": k, "columns": [hr[j] for j in cols],
                                   "ref": [x[j] for j in cols], "new": [y[j] for j in cols]})
            else:
                bad.append(k)
        out[name] = {"ok": hr == hn and len(rr) == len(rn) and not bad, "differing_ticks": bad[:20],
                     "quantisation_exceptions": exceptions[:50], "n_quantisation_exceptions": len(exceptions)}
    return out


LIVE_STATES = ("charge_enable", "discharge_enable", "fault_mask")


def _ref_live(ref: Path) -> Optional[dict]:
    """The ``live`` block of a reference that ran in pieces and kept its live.csv, else None. A reference that a stop
    request ended is not replayed (its stop came from a person, at a time the job does not hold)."""
    try:
        live = json.loads((ref / "result.json").read_text(encoding="utf-8-sig")).get("live")
    except (OSError, ValueError):
        return None
    if not isinstance(live, dict) or not (ref / "live.csv").is_file() or live.get("stopped_on_request"):
        return None
    return live


def compare_live(ref: Path, new: Path, *, tol_t: float = 0.0, allowed_ticks=()) -> dict:
    """live.csv of two runs in pieces (one row per tick): header, rows and times equal; voltages within TOL_V, currents
    within TOL_I, temperatures within ``tol_t`` (0: equal); the enables and the fault mask equal on every row except at
    ``allowed_ticks``, the ticks whose DUT outputs compare_signals explained."""
    hr, rr = read_csv(ref / "live.csv")
    hn, rn = read_csv(new / "live.csv")
    out: dict = {"rows": [len(rr), len(rn)], "header_same": hr == hn, "max_dv": 0.0, "max_di": 0.0, "max_dt": 0.0,
                 "state_rows": []}
    if hr != hn or len(rr) != len(rn):
        out["ok"] = False
        return out
    col = {name: j for j, name in enumerate(hr)}
    vcols = [col[c] for c in hr if c in INPUTS_V or c.startswith("v_group_")]
    icols = [col[c] for c in hr if c in (INPUT_I, "i_pack_a", "i_cmd_a")]
    tcols = [col[c] for c in hr if c == INPUT_T or c.startswith("temp_cell_")]
    scols = [col[c] for c in LIVE_STATES if c in col]
    out["times_same"] = all(_same(a[0], b[0]) for a, b in zip(rr, rn))
    for k, (a, b) in enumerate(zip(rr, rn)):
        out["max_dv"] = max([out["max_dv"]] + [_diff(a[j], b[j]) for j in vcols])
        out["max_di"] = max([out["max_di"]] + [_diff(a[j], b[j]) for j in icols])
        out["max_dt"] = max([out["max_dt"]] + [_diff(a[j], b[j]) for j in tcols])
        if any(not _same(a[j], b[j]) for j in scols):
            out["state_rows"].append(k)
    unexplained = [k for k in out["state_rows"] if k not in set(allowed_ticks)]
    out["state_rows"] = out["state_rows"][:50]
    out["ok"] = (out["times_same"] and out["max_dv"] <= TOL_V and out["max_di"] <= TOL_I and out["max_dt"] <= tol_t
                 and not unexplained)
    return out


def _check_key(c: dict) -> tuple:
    return (c.get("check_id"), c.get("req_id"), c.get("verdict"), c.get("reason_code"), c.get("basis"),
            json.dumps(c.get("tolerance"), sort_keys=True))


def judge_again(api, folder: Path, ref: Path) -> dict:
    """The run folder judged again with the scenario and requirement set of the reference's run record, compared
    with what the reference recorded."""
    from compare_closed_loop import read_json, results_difference

    def _plain(obj):
        return json.loads(json.dumps(obj, default=str))
    rec = read_json(ref / "run_record.json")
    sc, rq = rec.get("scenario") or {}, rec.get("reqset") or {}
    rel = str(rq.get("path") or "").replace("<repo>", str(REPO)).replace("\\", "/")
    rs_path = Path(rel) if Path(rel).is_absolute() else REPO / rel
    key = str(rs_path.resolve())
    if key not in api.sets:
        api.sets[key] = api.load_requirement_set(rs_path)
    spec = api.ScenarioSpec(id=sc["id"], tier="B", verifies=list(sc["verifies"]), expect=sc["expect"])
    verdict, checks, env = api.judge_tier_b_full(spec, api.sets[key], Path(folder))
    res = rec.get("results") or {}
    new_checks = _plain([c.to_dict() for c in checks])
    new_env = _plain(env) or {}
    rec_env = res.get("plant_envelope") or {}
    same = {"verdict": verdict == res.get("verdict"),
            "checks": [_check_key(c) for c in res.get("checks") or []] == [_check_key(c) for c in new_checks],
            "plant_envelope_status": rec_env.get("status") == new_env.get("status")}
    diffs = results_difference({"verdict": res.get("verdict"), "checks": res.get("checks"), "plant_envelope": rec_env},
                               {"verdict": verdict, "checks": new_checks, "plant_envelope": new_env})
    return {"same": same, "ok": all(same.values()), "verdict": verdict, "recorded_verdict": res.get("verdict"),
            "envelope_status": new_env.get("status"), "recorded_envelope_status": rec_env.get("status"),
            "grid_differences": diffs[:20], "n_grid_differences": len(diffs)}


def _noise_faults(job: dict) -> list:
    return [f for f in (job.get("faults") or []) if str(f.get("type")) == "noise"]


def run_one(ref: Path, out: Path, *, noise_dir: Optional[Path], api, toolchain: str = "msvc") -> dict:
    sys.path.insert(0, str(REPO))
    from bms_core.pyengine.adapter import run_job_python
    job = json.loads((ref / "job.json").read_text(encoding="utf-8-sig"))
    run_id = ref.name
    noise = None
    nf = _noise_faults(job)
    if nf and noise_dir is not None and (noise_dir / f"{run_id}.json").is_file():
        data = json.loads((noise_dir / f"{run_id}.json").read_text(encoding="utf-8"))
        noise = data.get("noise", data) if isinstance(data, dict) else None
        noise = {s: v for s, v in (noise or {}).items() if s in {str(f.get("signal")) for f in nf}} or None
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copyfile(ref / "job.json", out / "job.json")
    ref_live = _ref_live(ref)
    t0 = time.perf_counter()
    res = run_job_python(out / "job.json", out, in_process=True, noise_override=noise, toolchain=toolchain,
                         **({"live": {"chunk_s": float(ref_live["chunk_s"]), "pace": 0.0}} if ref_live else {}))
    rep: dict = {"run": str(ref.relative_to(ref.parents[2])) if len(ref.parents) > 2 else str(ref),
                 "job_id": job.get("id"), "engine_status": res.get("engine_status"),
                 "wall_s": round(time.perf_counter() - t0, 3), "sim_wall_s": res.get("sim_wall_s"),
                 "noise": "none" if not nf else ("replayed" if noise else "not reproduced")}
    if res.get("engine_status") != "ok":
        rep.update({"ok": False, "error": res.get("error_reason") or res.get("error")})
        return rep
    shutil.copyfile(ref / "run_record.json", out / "run_record.json")
    thresholds = [float(x) for x in job["dut"]["params"]["thresholds"]]
    heat = bool((job.get("pack") or {}).get("thermal"))
    rep["signals"] = compare_signals(ref, out, thresholds, skip_inputs=bool(nf) and noise is None,
                                     tol_t=TOL_T if heat else 0.0)
    rep["plant"] = compare_plant(ref, out)
    rep["extra"] = compare_extra(ref, out)
    if ref_live:
        explained = {e["tick"] for e in rep["signals"].get("exceptions", [])}
        rep["live"] = compare_live(ref, out, tol_t=TOL_T if heat else 0.0, allowed_ticks=explained)
    try:
        rep["judge"] = judge_again(api, out, ref)
    except Exception as e:  # noqa: BLE001 - reported as a difference, never a traceback
        rep["judge"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    rep["ok"] = bool(rep["signals"]["ok"] and rep["plant"]["ok"] and all(v["ok"] for v in rep["extra"].values())
                     and rep.get("live", {"ok": True})["ok"] and rep["judge"]["ok"])
    return rep


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True, help="folder for the Python runs (created; one sub-folder per run)")
    ap.add_argument("--fixture", default=str(DEFAULT_FIXTURE))
    ap.add_argument("--only", nargs="*", default=None, help="run ids to compare (default: every run)")
    ap.add_argument("--noise-dir", default=None, help="noise sequences of the MATLAB runs (<run id>.json)")
    ap.add_argument("--json", default=None, help="write the report as JSON")
    ap.add_argument("--toolchain", choices=["msvc", "clang"], default="msvc",
                    help="compiler of the firmware DLL the Python engine calls")
    a = ap.parse_args(argv)
    fixture = Path(a.fixture)
    refs = sorted(p.parent for p in fixture.rglob("job.json") if (p.parent / "signals.csv").is_file())
    if a.only:
        refs = [r for r in refs if r.name in set(a.only)]
    if not refs:
        print(f"no run folders in {fixture}", file=sys.stderr)
        return 2
    sys.path.insert(0, str(HERE))
    from compare_closed_loop import judge_api  # noqa: E402
    api = judge_api(REPO)
    out_root = Path(a.out)
    reports = []
    for ref in refs:
        rel = ref.relative_to(fixture)
        rep = run_one(ref, out_root / rel, noise_dir=Path(a.noise_dir) if a.noise_dir else None, api=api,
                      toolchain=a.toolchain)
        reports.append(rep)
        sig, pl = rep.get("signals", {}), rep.get("plant", {})
        print(f"{'ok  ' if rep['ok'] else 'DIFF'} {rel}  {rep.get('job_id')}  status {rep['engine_status']}  "
              f"dV {sig.get('max_dv', float('nan')):.2e}  dI {sig.get('max_di', float('nan')):.1e}  "
              f"dT {sig.get('max_dt', float('nan')):.1e}  out-ticks {len(sig.get('output_ticks', []))}  "
              f"plant dV {pl.get('max_dv', float('nan')):.2e} dTcell {pl.get('max_dt_cell', float('nan')):.1e}  "
              f"verdict {rep.get('judge', {}).get('verdict')}/{rep.get('judge', {}).get('recorded_verdict')} "
              f"checks {rep.get('judge', {}).get('same', {}).get('checks')}  "
              f"envelope {rep.get('judge', {}).get('envelope_status')}/{rep.get('judge', {}).get('recorded_envelope_status')}"
              f"  grid-diffs {rep.get('judge', {}).get('n_grid_differences')}  noise {rep['noise']}  "
              f"sim {round(rep.get('sim_wall_s') or 0, 2)}"
              + (f"  ERROR {rep.get('error') or rep.get('judge', {}).get('error')}"
                 if rep.get("error") or rep.get("judge", {}).get("error") else ""))
    summary = {"schema": SCHEMA, "fixture": str(fixture), "runs": len(reports),
               "ok": sum(1 for r in reports if r["ok"]), "tolerances": {"v": TOL_V, "i": TOL_I}, "reports": reports}
    if a.json:
        Path(a.json).write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(f"{summary['ok']} / {summary['runs']} runs within the tolerances")
    return 0 if summary["ok"] == summary["runs"] else 1


if __name__ == "__main__":
    sys.exit(main())
