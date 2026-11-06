"""Command-line entry point.

    python -m bms_core generate --reqset <set.yaml> [--req ID ...] [--families THR,TIM] [--out dir]
    python -m bms_core run <scenario.yaml|json> --reqset <set.yaml> [--dut-params <json>] [--dll <dll>] [--out runs/]
    python -m bms_core suite <dir|file ...> --reqset <set.yaml> [--dut-params] [--dll] [--out <json>]
    python -m bms_core mutants --reqset <set.yaml> [--scenarios dir] [--mutants dir] [--out reports/kill_matrix.json]
    python -m bms_core replay <signals.csv> --reqset <set.yaml> --req <REQ-ID> [--ts 0.1] [--tier B]

``run`` executes one Tier A scenario against the DUT DLL and writes a run record.
``suite`` runs a folder of scenarios and writes suite_result.json + .jsonl (one verdict per line).
``mutants`` runs the suite on the baseline DUT and every mutant DLL and writes the kill matrix.
``replay`` evaluates an existing tick log (e.g. exported by MATLAB) against one requirement.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from bms_core import __version__
from bms_core.oracle import aggregate, evaluate_trip_requirement
from bms_core.oracle.checks import SignalLog
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[1]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _git_commit() -> dict:
    try:
        h = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=5)
        d = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, timeout=5)
        return {"commit": h.stdout.strip() if h.returncode == 0 else None, "dirty": bool(d.stdout.strip())}
    except Exception:
        return {"commit": None, "dirty": None}


def _new_run_dir(out_root: Path) -> Path:
    """A new, empty RUN-<day>-<n> folder: one more than the highest number of the day in out_root and its
    _obsolete*/ folders, created exclusively, so an id is never reused (bms_core/run_ids.py)."""
    from bms_core.run_ids import new_run_dir
    return new_run_dir(out_root)


def _write_signals_csv(path: Path, log: dict) -> None:
    sigs = [c for c in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c") if c in log]
    chans = [c for c in ("cov", "cuv", "occ", "ocd", "ot", "ut") if f"trip_{c}" in log]
    cols = (["t"] + sigs + ["status"] + [f"trip_{c}" for c in chans]
            + ["charge_enable", "discharge_enable", "fault_mask"] + [f"count_{c}" for c in chans])
    floats = set(["t"] + sigs)
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(",".join(cols) + "\n")
        for k in range(len(log["t"])):
            fh.write(",".join(repr(float(log[c][k])) if c in floats else str(int(log[c][k])) for c in cols) + "\n")


def _dut(args):
    """DUT configuration + DLL path from the CLI arguments (DUT data: the oracle never sees it)."""
    from bms_core.harness_a import DutConfig
    from bms_core.harness_a.dll_runner import DEFAULT_DLL, DEFAULT_DLL_V2

    params_path = Path(args.dut_params) if getattr(args, "dut_params", None) else ROOT / "dut" / "dut_params.json"
    params = json.loads(params_path.read_text(encoding="utf-8"))
    cfg = DutConfig.from_flat(params["thresholds"], params["delays"])
    is_v2 = str(params.get("interface", "")).startswith("bms_dut_step_v2")
    dll_path = Path(args.dll) if getattr(args, "dll", None) else (DEFAULT_DLL_V2 if is_v2 else DEFAULT_DLL)
    if not dll_path.exists():
        raise SystemExit(f"DUT DLL not found: {dll_path} (run tools/build_dut_dll.ps1)")
    return cfg, dll_path, params_path


def _load_specs(paths) -> list[ScenarioSpec]:
    specs: list[ScenarioSpec] = []
    for p in paths:
        p = Path(p)
        files = sorted(list(p.glob("*.yaml")) + list(p.glob("*.yml")) + list(p.glob("*.json"))) if p.is_dir() else [p]
        for f in files:
            specs.append(ScenarioSpec.load(f))
    return specs


def _print_checks(checks) -> None:
    for c in checks:
        print(f"  {c.check_id:28s} {c.verdict:12s} {c.reason_code}")


def _print_engine_notes(eng: dict, indent: str = "  ") -> None:
    """Engine run information of a Tier B run (result.json from 2026-11-02 on; absent in older results): never verdicts."""
    from bms_core.adapters import engine_notes
    notes = engine_notes(eng)
    if notes["hyst_ignored"]:
        print(f"{indent}engine: pack.initial_hysteresis_state ignored (cell stage {(eng or {}).get('cell_stage', '?')} "
              f"has no hysteresis model)", flush=True)
    for w in notes["warnings"]:
        print(f"{indent}engine warning: {w}", flush=True)


# ---------------------------------------------------------------------------- commands
def cmd_run(args) -> int:
    from bms_core.evidence import evaluate_scenario
    from bms_core.harness_a import DutDll

    spec = ScenarioSpec.load(args.scenario)
    rs = load_requirement_set(args.reqset)
    req_by_id = {r.id: oracle_view(r) for r in rs.requirements}
    missing = [v for v in spec.verifies if v not in req_by_id]
    if missing:
        print(f"ERROR: scenario verifies unknown requirement ids {missing}", file=sys.stderr)
        return 2
    cfg, dll_path, params_path = _dut(args)
    dll = DutDll(dll_path, entry=args.entry)

    out_root = Path(args.out) if args.out else ROOT / "runs"
    out_dir = _new_run_dir(out_root)
    run_id = out_dir.name

    verdict, checks, log = evaluate_scenario(dll, cfg, spec, req_by_id, rs, ts_s=rs.ts_s)
    _write_signals_csv(out_dir / "signals.csv", log)
    build_rec = dll_path.parent / "build_record.json"
    record = {
        "run_id": run_id,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "tier": "A",
        "scenario": {"id": spec.id, "version": spec.version, "sha256": spec.sha256(), "path": str(Path(args.scenario)),
                     "ticks": int(len(log["t"])), "expect": spec.expect, "verifies": spec.verifies,
                     "generator": spec.generator},
        "reqset": rs.summary() | {"path": str(rs.path)},
        "dut": {"dll": str(dll_path), "dll_sha256": _sha(dll_path), "entry": args.entry,
                "build_record": json.loads(build_rec.read_text(encoding="utf-8-sig")) if build_rec.exists() else None,
                "params_path": str(params_path), "params_sha256": _sha(params_path),
                "git": _git_commit()},
        "harness": {"bms_core": __version__, "python": platform.python_version(), "numpy": np.__version__,
                    "ts_s": rs.ts_s, "host": platform.node(), "os": platform.platform()},
        "results": {"verdict": verdict,
                    "basis": sorted({c.basis for c in checks}),
                    "checks": [c.to_dict() for c in checks]},
        "artifacts": {"signals_csv": "signals.csv"},
    }
    (out_dir / "run_record.json").write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    print(f"{run_id}  {spec.id}  {verdict}")
    _print_checks(checks)
    print(f"  -> {out_dir / 'run_record.json'}")
    _shutdown_private_engine()
    return 0 if verdict == "PASS" else (1 if verdict == "FAIL" else 3)


def _shutdown_private_engine() -> None:
    """A private MATLAB engine started during this command must not outlive it (a shared one is left alone)."""
    try:
        from bms_core.adapters import shutdown_engine
        msg = shutdown_engine()
        if msg not in ("no engine",) and not msg.startswith("left"):
            print(f"  (private MATLAB engine: {msg})")
    except Exception:
        pass


def cmd_replay(args) -> int:
    rs = load_requirement_set(args.reqset)
    req = oracle_view(rs.by_id(args.req))
    slog = SignalLog.from_csv(args.signals, float(args.ts or rs.ts_s))
    checks = evaluate_trip_requirement(req, slog, tier=args.tier)
    verdict = aggregate(checks)
    print(f"{Path(args.signals).name}  {args.req}  {verdict}")
    for c in checks:
        print(f"  {c.check_id:28s} {c.verdict:12s} {c.reason_code}  expected={c.expected} measured={c.measured}")
    return 0 if verdict == "PASS" else (1 if verdict == "FAIL" else 3)


def cmd_generate(args) -> int:
    from bms_core.generator import generate

    rs = load_requirement_set(args.reqset)
    if args.req:
        reqs = [oracle_view(rs.by_id(i)) for i in args.req]
    else:
        reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=args.temperature, np_cells=args.np, tier="A")]
    # fail-safe requirements are not channel-specific: always offer them to the generator
    have = {r["id"] for r in reqs}
    reqs += [oracle_view(r) for r in rs.requirements
             if r.usable and r.id not in have and oracle_view(r).get("kind") == "fail_safe"]
    specs = generate(reqs, families=args.families.split(",") if args.families else None)
    out_dir = Path(args.out) if args.out else ROOT / "scenarios" / "generated" / rs.id
    out_dir.mkdir(parents=True, exist_ok=True)
    for s in specs:
        s.save(out_dir / f"{s.id}.yaml")
    fam: dict = {}
    for s in specs:
        fam[s.generator["family"]] = fam.get(s.generator["family"], 0) + 1
    print(f"generated {len(specs)} scenarios into {out_dir}  " + " ".join(f"{k}={v}" for k, v in sorted(fam.items())))
    return 0


def cmd_suite(args) -> int:
    from bms_core.evidence import run_suite

    rs = load_requirement_set(args.reqset)
    specs = _load_specs(args.scenarios)
    if not specs:
        print("ERROR: no scenarios found", file=sys.stderr)
        return 2
    cfg, dll_path, _ = _dut(args)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(args.out) if args.out else ROOT / "runs" / f"SUITE-{stamp}" / "suite_result.json"
    sr = run_suite(specs, rs, cfg, dll_path, out=out, entry=args.entry)
    jsonl = out.with_suffix(".jsonl")
    with jsonl.open("w", encoding="utf-8") as fh:
        for r in sr.results:
            fh.write(json.dumps({"scenario_id": r.scenario_id, "family": r.family, "variant": r.variant,
                                 "verifies": r.verifies, "expect": r.expect, "verdict": r.verdict,
                                 "reason_codes": r.reason_codes, "ticks": r.ticks}) + "\n")
    print(f"suite: {len(specs)} scenarios, DUT {dll_path.name} sha {sr.dut_dll_sha256[:12]}, reqset {rs.id}")
    print(f"  {'family':8s} {'PASS':>5s} {'FAIL':>5s} {'INCONCL':>8s}")
    for fam, c in sr.by_family().items():
        print(f"  {fam:8s} {c.get('PASS', 0):5d} {c.get('FAIL', 0):5d} {c.get('INCONCLUSIVE', 0):8d}")
    c = sr.counts
    print(f"  {'total':8s} {c.get('PASS', 0):5d} {c.get('FAIL', 0):5d} {c.get('INCONCLUSIVE', 0):8d}")
    for r in sr.results:
        if r.verdict != "PASS":
            print(f"  {r.verdict:12s} {r.scenario_id:34s} {','.join(r.reason_codes)}")
    print(f"  -> {out}")
    print(f"  -> {jsonl}")
    return 0 if c.get("FAIL", 0) == 0 else 1


def cmd_mutants(args) -> int:
    from bms_core.evidence import discover_mutants, run_kill_matrix, to_markdown

    rs = load_requirement_set(args.reqset)
    specs = _load_specs([args.scenarios or (ROOT / "scenarios" / "generated" / rs.id)])
    cfg, dll_path, _ = _dut(args)
    mutants = discover_mutants(Path(args.mutants))
    if not mutants:
        print(f"ERROR: no mutant DLLs under {args.mutants} (run tools/mutants/make_mutants.py)", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else ROOT / "reports" / "kill_matrix.json"
    rep = run_kill_matrix(specs, rs, cfg, dll_path, mutants, out_json=out, out_md=out.with_suffix(".md"), entry=args.entry)
    print(to_markdown(rep))
    print(f"-> {out}")
    print(f"-> {out.with_suffix('.md')}")
    return 0 if not rep["summary"]["survived"] else 1


def cmd_dut_config(args) -> int:
    """Derive a DUT configuration from the requirement set (the UI's 'apply recommended values')."""
    from bms_core.dut_config import derive_dut_config, write_dut_config
    from bms_core.harness_a.dll_runner import CHANNELS_V1, CHANNELS_V2

    rs = load_requirement_set(args.reqset)
    cfg = derive_dut_config(rs, temperature_c=args.temperature, np_cells=args.np,
                            channels=CHANNELS_V2 if args.interface == "v2" else CHANNELS_V1)
    write_dut_config(cfg, Path(args.out))
    print(f"wrote {args.out}: thresholds={cfg['thresholds']} delays={cfg['delays']}")
    print("  from " + ", ".join(f"{ch}:{rid}" for ch, rid in cfg["derived_from"]["requirements"].items()))
    return 0


def cmd_generate_b(args) -> int:
    from bms_core.generator_b import default_stage, generate_closed_loop, load_stage_plant, shipped_stage
    from bms_core.oracle.plant_validity import validity_text

    rs = load_requirement_set(args.reqset)
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=args.temperature, np_cells=args.np, tier="B")]
    reqs += [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "outcome"]
    stage = (args.cell_stage or default_stage()).upper()
    log: list[str] = []
    try:
        specs = generate_closed_loop(reqs, ns=args.ns, np_cells=args.np, temperature_c=args.temperature, cell_stage=stage, log=log)
    except ValueError as e:            # no design exists on this stage (e.g. no SOC reaches a voltage condition): nothing written
        print(f"ERROR: cell stage {stage}: no closed-loop scenarios generated, nothing written: {e}", file=sys.stderr)
        return 2
    out_dir = Path(args.out) if args.out else ROOT / "scenarios" / "generated_b" / rs.id
    out_dir.mkdir(parents=True, exist_ok=True)
    for s in specs:
        s.save(out_dir / f"{s.id}.yaml")
    shipped = shipped_stage()
    print(f"cell stage {stage}" + (" (given)" if args.cell_stage else
                                   " (default: " + ("shipped stage, engine/plant/shipped_stage.json"
                                                    if shipped and str(shipped["stage"]).upper() == stage else "fallback") + ")")
          + f": {validity_text(load_stage_plant(stage, temperature_c=args.temperature).validity)}")
    for msg in log:                      # e.g. whether the positive control of the plant validity gate was generated, and why not
        print(f"generator: {msg}")
    print(f"generated {len(specs)} closed-loop scenarios into {out_dir}: " + ", ".join(s.id for s in specs))
    stale = sorted(p.name for p in out_dir.glob("*.yaml") if p.stem not in {s.id for s in specs})
    if stale:                            # never deleted here: they may be hand-made; a stale generated file breaks the snapshot test
        print(f"WARNING: {len(stale)} scenario file(s) in {out_dir} were not written by this generation: {', '.join(stale)}")
    return 0


def cmd_suite_b(args) -> int:
    """Run a folder of closed-loop scenarios sequentially (MATLAB batch) and write a Tier B suite result."""
    from bms_core.evidence.suite import ScenarioResult, SuiteResult
    from bms_core.tier_b import run_tier_b

    rs = load_requirement_set(args.reqset)
    specs = [s for s in _load_specs(args.scenarios) if s.tier == "B"]
    if not specs:
        print("ERROR: no Tier B scenarios found", file=sys.stderr)
        return 2
    params_path = Path(args.dut_params) if args.dut_params else ROOT / "dut" / "dut_params_v2.json"
    desc_path = Path(args.dut_desc) if args.dut_desc else ROOT / "dut" / "dut_v2_example.json"
    dut_params = json.loads(params_path.read_text(encoding="utf-8"))
    dut_desc = json.loads(desc_path.read_text(encoding="utf-8"))
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_root = Path(args.out) if args.out else ROOT / "runs" / f"SUITE-B-{stamp}"
    out_root.mkdir(parents=True, exist_ok=True)
    sr = SuiteResult(created_utc=datetime.now(timezone.utc).isoformat(), dut_dll=", ".join(dut_desc["sources"]),
                     dut_dll_sha256="", reqset_id=rs.id, reqset_sha256=rs.sha256, dut_entry=dut_desc["entry"])
    for k, spec in enumerate(specs, 1):
        run_dir = _new_run_dir(ROOT / "runs")
        print(f"[{k}/{len(specs)}] {spec.id} ...", flush=True)
        rec = run_tier_b(spec, rs, dut_desc, dut_params, out_dir=run_dir, timeout_s=args.timeout, coverage=not args.no_coverage,
                         adapter=args.adapter)
        checks = rec["results"]["checks"]
        sr.results.append(ScenarioResult(
            scenario_id=spec.id, family=spec.generator.get("family", "CL"), variant=spec.generator.get("variant", "?"),
            verifies=list(spec.verifies), expect=spec.expect, verdict=rec["results"]["verdict"],
            ticks=int(rec["engine"].get("ticks") or 0), reason_codes=sorted({c["reason_code"] for c in checks if c["reason_code"] != "OK"}),
            checks=checks, scenario_sha256=spec.sha256(), run_id=run_dir.name))
        sr.dut_dll_sha256 = rec["dut"].get("sources_sha256", "")
        print(f"      {rec['results']['verdict']}  ({run_dir.name}, {', '.join(sr.results[-1].reason_codes) or 'all checks OK'})", flush=True)
        _print_engine_notes(rec["engine"], indent="      ")
    sr.save(out_root / "suite_result.json")
    with (out_root / "suite_result.jsonl").open("w", encoding="utf-8") as fh:
        for r in sr.results:
            fh.write(json.dumps({"scenario_id": r.scenario_id, "variant": r.variant, "verifies": r.verifies, "expect": r.expect,
                                 "verdict": r.verdict, "reason_codes": r.reason_codes, "ticks": r.ticks, "run_id": r.run_id}) + "\n")
    print(f"suite-b: {sr.counts}  -> {out_root / 'suite_result.json'}")
    _shutdown_private_engine()
    return 0 if sr.counts.get("FAIL", 0) == 0 else 1


def cmd_run_b(args) -> int:
    """Tier B: closed-loop scenario through MATLAB (batch adapter), judged by the oracle."""
    from bms_core.tier_b import run_tier_b

    spec = ScenarioSpec.load(args.scenario)
    rs = load_requirement_set(args.reqset)
    params_path = Path(args.dut_params) if args.dut_params else ROOT / "dut" / "dut_params_v2.json"
    desc_path = Path(args.dut_desc) if args.dut_desc else ROOT / "dut" / "dut_v2_example.json"
    dut_params = json.loads(params_path.read_text(encoding="utf-8"))
    dut_desc = json.loads(desc_path.read_text(encoding="utf-8"))
    out_root = Path(args.out) if args.out else ROOT / "runs"
    out_dir = _new_run_dir(out_root)
    record = run_tier_b(spec, rs, dut_desc, dut_params, out_dir=out_dir, scenario_path=Path(args.scenario),
                        timeout_s=args.timeout, coverage=not args.no_coverage, adapter=args.adapter)
    verdict = record["results"]["verdict"]
    eng = record["engine"]
    print(f"{out_dir.name}  {spec.id}  {verdict}   ({eng.get('adapter', 'batch')}: {eng.get('engine_status')}, "
          f"{eng.get('ticks', '?')} ticks, sim {eng.get('sim_wall_s', float('nan')):.1f} s, total {eng.get('wall_s', float('nan')):.1f} s)")
    for c in record["results"]["checks"]:
        print(f"  {c['check_id']:28s} {c['verdict']:12s} {c['reason_code']}")
    env = record["results"].get("plant_envelope")
    if env:
        print(f"  plant envelope: {env.get('summary', env.get('status'))}")
    _print_engine_notes(eng)                       # run information, not verdicts (absent in older engine results)
    print(f"  -> {out_dir / 'run_record.json'}")
    return 0 if verdict == "PASS" else (1 if verdict == "FAIL" else 3)


def cmd_report(args) -> int:
    """Self-contained HTML report from suite results, run folders and the kill matrix."""
    from bms_core.report import build_report

    from bms_core.evidence.suite import latest_suite_file

    suites = [Path(p) for p in (args.suite or [])]
    runs = [Path(p) for p in (args.run or [])]
    if args.latest:
        latest = latest_suite_file(ROOT / "runs")         # by created_utc, not by folder name (SUITE-B-* sorts last)
        if latest:
            suites.append(latest)
        runs += sorted(p for p in (ROOT / "runs").glob("RUN-*") if (p / "run_record.json").exists())
    kill = Path(args.kill) if args.kill else (ROOT / "reports" / "kill_matrix.json" if args.latest else None)
    out = Path(args.out) if args.out else ROOT / "reports" / f"report_{datetime.now().strftime('%Y%m%d-%H%M%S')}.html"
    path = build_report(out=out, suites=suites, runs=runs, kill_matrix=kill, reqset=args.reqset, title=args.title,
                        identification=Path(args.identification) if args.identification else None)
    print(f"report: {len(suites)} suite(s), {len(runs)} run(s), kill matrix {'yes' if kill and kill.exists() else 'no'} -> {path} ({path.stat().st_size // 1024} kB)")
    return 0


def cmd_coverage(args) -> int:
    """Union of the per-run coverage data (.cvt) through MATLAB; writes coverage_union.json + cvhtml."""
    from bms_core.adapters.batch import matlab_exe

    runs = [Path(p) for p in (args.run or [])] or sorted(p for p in (ROOT / "runs").glob("RUN-*"))
    cvts = [p / "coverage" / "coverage.cvt" for p in runs if (p / "coverage" / "coverage.cvt").exists()]
    if not cvts:
        print("ERROR: no coverage/coverage.cvt in the given runs (run Tier B scenarios with coverage first)", file=sys.stderr)
        return 2
    sources: list[str] = []
    for p in runs:
        rec = p / "run_record.json"
        if rec.exists():
            for s in json.loads(rec.read_text(encoding="utf-8-sig")).get("dut", {}).get("sources", []):
                name = Path(s).name
                if name not in sources:
                    sources.append(name)
    out = Path(args.out) if args.out else ROOT / "reports" / "coverage"
    out.mkdir(parents=True, exist_ok=True)
    cvt_list = "{" + ",".join(f"'{c.resolve().as_posix()}'" for c in cvts) + "}"
    src_list = "{" + ",".join(f"'{s}'" for s in sources) + "}"
    cmd = (f"cd('{ROOT.as_posix()}'); addpath('engine'); "
           f"r = bms_engine.merge_coverage({cvt_list}, '{out.resolve().as_posix()}', {src_list}); exit(0);")
    # MATLAB prints console messages in the OEM code page on Windows (Korean locale here): decode with it
    import locale
    from bms_core.adapters.batch import kill_tree
    enc = locale.getpreferredencoding(False)
    log_path = out / "matlab_merge.log"
    with open(log_path, "wb") as log:
        proc = subprocess.Popen([str(matlab_exe()), "-batch", cmd], stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
        t0 = time.monotonic()
        while proc.poll() is None:
            if time.monotonic() - t0 > 900:
                kill_tree(proc)
                print(f"ERROR: coverage merge exceeded 900 s; MATLAB process tree killed; see {log_path}", file=sys.stderr)
                return 1
            time.sleep(0.5)
    try:
        (out / "matlab_merge.log").write_text(log_path.read_bytes().decode(enc, errors="replace"), encoding="utf-8")
    except Exception:
        pass
    class _P:  # keeps the result handling below unchanged
        returncode = proc.returncode
    proc = _P()
    res = out / "coverage_union.json"
    d = json.loads(res.read_text(encoding="utf-8", errors="replace")) if res.exists() else {}
    if proc.returncode != 0 or d.get("status") != "ok":
        print(f"ERROR: merge failed (matlab exit {proc.returncode}): {d.get('error', 'no coverage_union.json')}; see {out / 'matlab_merge.log'}", file=sys.stderr)
        return 1
    from bms_core.report.render import coverage_rows
    print(f"coverage union over {len(cvts)} run(s):")
    for row in coverage_rows(d):
        print(f"  {row['file']}: " + ", ".join(f"{m} {row[m]}" for m in ("statement", "decision", "condition", "mcdc")))
    if d.get("html_error"):
        print(f"  (merged cvhtml not available: {d['html_error']}; per-run cvhtml reports are in each RUN-*/coverage/)")
    print(f"  -> {res}")
    return 0


def cmd_healthcheck(args) -> int:
    """Demo pre-flight: DLLs, requirement sets, MATLAB, shared session, harness cache, latest evidence."""
    from bms_core.adapters import engine_available, shared_sessions
    from bms_core.adapters.batch import DEFAULT_MATLAB
    from bms_core.harness_a.dll_runner import DEFAULT_DLL, DEFAULT_DLL_V1_AS_V2, DEFAULT_DLL_V2

    rows: list[tuple[str, bool, str]] = []
    for name, path in (("DUT DLL v1", DEFAULT_DLL), ("DUT DLL v2", DEFAULT_DLL_V2), ("DUT DLL v1-as-v2", DEFAULT_DLL_V1_AS_V2)):
        rows.append((name, path.exists(), f"{path} sha {_sha(path)[:12]}" if path.exists() else f"missing: run tools/build_dut_dll.ps1 ({path})"))
    for f in sorted((ROOT / "requirements").glob("REQSET-*.yaml")):
        try:
            rs = load_requirement_set(f)
            summ = rs.summary()
            rows.append((f"reqset {rs.id}", summ["usable"] == summ["count"] - summ["by_status"].get("undefined", 0),
                         f"{summ['count']} requirements, usable {summ['usable']}, status {summ['by_status']}"))
        except Exception as e:  # noqa: BLE001
            rows.append((f"reqset {f.name}", False, f"{type(e).__name__}: {e}"))
    rows.append(("MATLAB R2026a", DEFAULT_MATLAB.exists(), str(DEFAULT_MATLAB)))
    rows.append(("MATLAB engine package", engine_available(), "importable (PYTHONPATH or engine dist)" if engine_available() else "not importable: closed loop falls back to matlab -batch"))
    sess = shared_sessions()
    rows.append(("shared MATLAB session", bool(sess), ", ".join(sess) if sess else "none (run matlab.engine.shareEngine('BMS_SILS') in MATLAB for fast runs)"))
    harness = sorted((ROOT / "engine" / "harness").glob("bms_harness_*.slx"))
    rows.append(("harness cache", bool(harness), ", ".join(h.name for h in harness) if harness else "none yet (first closed-loop run builds it, ~2 min)"))
    runs = sorted(p for p in (ROOT / "runs").glob("RUN-*") if (p / "run_record.json").exists())
    rows.append(("evidence on disk", bool(runs), f"{len(runs)} run folder(s), latest {runs[-1].name}" if runs else "no runs yet"))
    rows.append(("kill matrix", (ROOT / "reports" / "kill_matrix.json").exists(), str(ROOT / "reports" / "kill_matrix.json")))
    ok_all = True
    for name, ok, detail in rows:
        hard = name.startswith(("DUT DLL", "reqset", "MATLAB R2026a"))
        ok_all &= ok or not hard
        print(f"  [{'OK' if ok else ('!!' if hard else '--')}] {name:24s} {detail}")
    print("healthcheck:", "ready" if ok_all else "NOT ready (fix the !! lines)")
    return 0 if ok_all else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="bms_core")
    sub = p.add_subparsers(dest="cmd", required=True)

    rpt = sub.add_parser("report", help="build the HTML verification report from existing evidence")
    rpt.add_argument("--reqset", help="requirement set the verdicts refer to (adds the requirement table + threshold lines)")
    rpt.add_argument("--suite", nargs="*", help="suite_result.json file(s)")
    rpt.add_argument("--run", nargs="*", help="RUN-* folder(s) with run_record.json")
    rpt.add_argument("--kill", help="kill_matrix.json")
    rpt.add_argument("--latest", action="store_true", help="add the latest suite (by its created_utc, Tier A or B), every RUN-* folder "
                     "and reports/kill_matrix.json; runs that the suite executed itself are counted once")
    rpt.add_argument("--identification", help="study.json of the identification study (default reports/identification/study.json)")
    rpt.add_argument("--title", default="BMS SILS verification report")
    rpt.add_argument("--out")
    rpt.set_defaults(fn=cmd_report)

    gb = sub.add_parser("generate-b", help="generate closed-loop (Tier B) scenarios from a requirement set")
    gb.add_argument("--reqset", required=True)
    gb.add_argument("--ns", type=int, default=3)
    gb.add_argument("--np", type=int, default=4)
    gb.add_argument("--temperature", type=float, default=25.0)
    gb.add_argument("--cell-stage", default=None, help="cell parameter stage (engine/plant/m50t_<stage>.json; S0 = datasheet baseline); "
                    "default: the shipped stage of engine/plant/shipped_stage.json, fallback S3")
    gb.add_argument("--out")
    gb.set_defaults(fn=cmd_generate_b)

    sb = sub.add_parser("suite-b", help="run a folder of closed-loop scenarios sequentially and write a Tier B suite result")
    sb.add_argument("scenarios", nargs="+")
    sb.add_argument("--reqset", required=True)
    sb.add_argument("--dut-params")
    sb.add_argument("--dut-desc")
    sb.add_argument("--out")
    sb.add_argument("--timeout", type=int, default=1200)
    sb.add_argument("--no-coverage", action="store_true")
    sb.add_argument("--adapter", choices=["auto", "batch", "engine"], default="auto",
                    help="as for run-b; engine = one private MATLAB engine for the whole suite (shut down at the end)")
    sb.set_defaults(fn=cmd_suite_b)

    rb = sub.add_parser("run-b", help="run one Tier B (closed-loop MATLAB) scenario and write a run record")
    rb.add_argument("scenario")
    rb.add_argument("--reqset", required=True)
    rb.add_argument("--dut-params", help="DUT thresholds/delays JSON (default dut/dut_params_v2.json)")
    rb.add_argument("--dut-desc", help="DUT descriptor JSON: entry + sources (default dut/dut_v2_example.json)")
    rb.add_argument("--out")
    rb.add_argument("--timeout", type=int, default=1200, help="MATLAB batch timeout in seconds")
    rb.add_argument("--no-coverage", action="store_true", help="skip Simulink Coverage instrumentation of the DUT source")
    rb.add_argument("--adapter", choices=["auto", "batch", "engine"], default="auto",
                    help="auto = shared MATLAB session if one is running (matlab.engine.shareEngine('BMS_SILS')), else matlab -batch")
    rb.set_defaults(fn=cmd_run_b)

    cv = sub.add_parser("coverage", help="merge the Simulink Coverage of Tier B runs (union) into reports/coverage")
    cv.add_argument("--run", nargs="*", help="RUN-* folders with coverage/coverage.cvt (default: all)")
    cv.add_argument("--out", help="output folder (default reports/coverage)")
    cv.set_defaults(fn=cmd_coverage)

    dc = sub.add_parser("dut-config", help="derive dut_params JSON from a requirement set at given run conditions")
    dc.add_argument("--reqset", required=True)
    dc.add_argument("--temperature", type=float, default=25.0)
    dc.add_argument("--np", type=int, default=4)
    dc.add_argument("--interface", choices=["v2", "v1"], default="v2")
    dc.add_argument("--out", required=True)
    dc.set_defaults(fn=cmd_dut_config)

    g = sub.add_parser("generate", help="generate Tier A scenarios from a requirement set")
    g.add_argument("--reqset", required=True)
    g.add_argument("--req", nargs="*", help="explicit requirement ids (default: applicable trips + fail-safe)")
    g.add_argument("--temperature", type=float, default=25.0)
    g.add_argument("--np", type=int, default=4)
    g.add_argument("--families", help="comma list, e.g. THR,TIM,FS")
    g.add_argument("--out")
    g.set_defaults(fn=cmd_generate)

    r = sub.add_parser("run", help="run one Tier A scenario against the DUT DLL and write a run record")
    r.add_argument("scenario")
    r.add_argument("--reqset", required=True)
    r.add_argument("--dut-params")
    r.add_argument("--dll")
    r.add_argument("--entry", choices=["caller", "step"], default="caller", help="DUT entry point (caller = the Simulink C Caller path)")
    r.add_argument("--out")
    r.set_defaults(fn=cmd_run)

    s = sub.add_parser("suite", help="run a folder of Tier A scenarios and write suite_result.json/.jsonl")
    s.add_argument("scenarios", nargs="+", help="directories and/or scenario files")
    s.add_argument("--reqset", required=True)
    s.add_argument("--dut-params")
    s.add_argument("--dll")
    s.add_argument("--entry", choices=["caller", "step"], default="caller", help="DUT entry point (caller = the Simulink C Caller path)")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_suite)

    m = sub.add_parser("mutants", help="mutation kill matrix: suite vs baseline DUT and every mutant DLL")
    m.add_argument("--reqset", required=True)
    m.add_argument("--scenarios", help="scenario folder (default: scenarios/generated/<reqset id>)")
    m.add_argument("--mutants", default=str(ROOT / "build" / "mutants"))
    m.add_argument("--dut-params")
    m.add_argument("--dll")
    m.add_argument("--entry", choices=["caller", "step"], default="caller", help="DUT entry point (caller = the Simulink C Caller path)")
    m.add_argument("--out")
    m.set_defaults(fn=cmd_mutants)

    hc = sub.add_parser("healthcheck", help="demo pre-flight: DLLs, requirement sets, MATLAB, shared session, evidence")
    hc.set_defaults(fn=cmd_healthcheck)

    rp = sub.add_parser("replay", help="evaluate an existing tick log against one requirement")
    rp.add_argument("signals")
    rp.add_argument("--reqset", required=True)
    rp.add_argument("--req", required=True)
    rp.add_argument("--ts", type=float)
    rp.add_argument("--tier", default="B")
    rp.set_defaults(fn=cmd_replay)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
