"""Build a self-contained HTML verification report.

Inputs are evidence files the platform already writes (nothing is recomputed here):
suite_result.json files (Tier A suites), RUN-* folders (run_record.json + signals.csv
[+ plant.csv] for Tier A/B runs), the mutation kill matrix JSON, and the requirement
set the verdicts refer to. Plots are rendered with matplotlib and embedded as base64.
"""

from __future__ import annotations

import base64
import collections
import io
import json
import platform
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
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return None
    sig_path = run_dir / "signals.csv"
    if not sig_path.exists():
        return None
    sig = _read_csv_columns(sig_path)
    plant = _read_csv_columns(run_dir / "plant.csv") if (run_dir / "plant.csv").exists() else {}
    thr = _thresholds_for(rs_ctx, record.get("scenario", {}).get("verifies", []))
    faults = record.get("scenario", {}).get("faults", []) or []
    ts = record.get("harness", {}).get("ts_s", 0.1)

    fig, axes = plt.subplots(4, 1, figsize=(9.5, 8.2), sharex=True, constrained_layout=True)
    t = sig["t"]
    ax = axes[0]
    groups = sorted(k for k in plant if k.startswith("v_group_"))
    for g in groups:
        ax.plot(plant["t"], plant[g], lw=1.0, alpha=0.8, label=g.replace("v_group_", "group "))
    ax.step(t, sig["max_group_voltage_v"], where="post", lw=1.2, color="k", label="vmax seen by DUT")
    ax.step(t, sig["min_group_voltage_v"], where="post", lw=1.2, color="0.45", ls="--", label="vmin seen by DUT")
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
    for label, v in thr.get("pack_current_a", []):
        ax.axhline(v, color="r" if "trip" in label else "orange", ls=":", lw=1, label=label)
    ax.set_ylabel("A")
    ax.legend(fontsize=7, ncol=3, loc="best")
    ax.grid(alpha=0.3)
    ax = axes[2]
    chans = [c for c in ("cov", "cuv", "occ", "ocd", "ot", "ut") if f"trip_{c}" in sig]
    for j, c in enumerate(chans):
        ax.step(t, [v + 1.2 * j for v in sig[f"trip_{c}"]], where="post", lw=1.2, label=c.upper())
    ax.set_yticks([1.2 * j + 0.5 for j in range(len(chans))])
    ax.set_yticklabels([c.upper() for c in chans], fontsize=7)
    ax.set_ylabel("trip")
    ax.grid(alpha=0.3)
    ax = axes[3]
    ax.step(t, sig["charge_enable"], where="post", lw=1.2, label="charge_enable")
    ax.step(t, [v - 1.2 for v in sig["discharge_enable"]], where="post", lw=1.2, label="discharge_enable")
    ax.set_yticks([-0.7, 0.5])
    ax.set_yticklabels(["discharge", "charge"], fontsize=7)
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


def coverage_rows(cov: Optional[dict]) -> list[dict]:
    """Normalise a coverage block (engine result or union JSON) into rows with percentages."""
    if not cov or cov.get("status") != "ok":
        return []
    files = cov.get("files") or []
    if isinstance(files, dict):
        files = [files]
    rows = []
    for f in files:
        row = {"file": f.get("file", "")}
        for m in ("statement", "decision", "condition", "mcdc"):
            v = f.get(m) or {}
            ex, tot = v.get("executed"), v.get("total")
            row[m] = f"{ex}/{tot} ({100 * ex / tot:.0f} %)" if tot else "n/a"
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
    citations = _data_citations(folder / "provenance.json")
    return {"label": d.get("label", ""), "created": d.get("created_utc", ""), "rows": rows, "plot": plot, "extra_plots": extra_plots,
            "first_pass": first_pass, "path": str(study_json),
            "criteria": f"RMSE <= {c.get('rmse_mv')} mV, max |error| <= {c.get('max_abs_mv')} mV, |capacity error| <= {c.get('capacity_pct')} % (SOC 10-90 %)",
            "holdout": primary, "holdouts": holdouts, "n_holdouts": len(holdouts), "first_pass_missed": missed,
            "citations": citations, "citation": " ".join(citations) or None,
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


# Full citations (authors, title, DOI, licence) of the datasets an identification study may cite; docs/references.md is the source.
_DATA_CITATIONS = {
    "10.5281/zenodo.7235858": (
        "Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: \"Lithium-ion battery degradation: "
        "measuring rapid loss of active silicon in silicon-graphite composite electrodes\" [data set]. Zenodo. "
        "doi 10.5281/zenodo.7235858, licence CC BY 4.0. Paper: Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., "
        "\"Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes\", "
        "ACS Applied Energy Materials 5 (2022) 13367-13376, doi 10.1021/acsaem.2c02047."),
    "10.5281/zenodo.10637534": (
        "Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., data of \"Lithium-ion battery degradation: comprehensive "
        "cycle ageing data and analysis for commercial 21700 cells\" [data set]. Zenodo. doi 10.5281/zenodo.10637534, licence "
        "CC BY 4.0. Paper: Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., \"Lithium-ion battery degradation: "
        "comprehensive cycle ageing data and analysis for commercial 21700 cells\", Journal of Power Sources 603 (2024) 234185, "
        "doi 10.1016/j.jpowsour.2024.234185."),
}


def _data_citations(provenance_json: Path) -> list[str]:
    """Citations of every measurement data set behind a study (CC BY 4.0 attribution), from the provenance.json next to it:
    its `datasets` array (one entry per DOI, with what it was used for) or, for older studies, the single `doi`."""
    if not provenance_json.exists():
        return []
    p = _load_json(provenance_json)
    entries = _as_list(p.get("datasets")) or [{"doi": p.get("doi"), "paper_doi": p.get("paper_doi"), "dataset": p.get("dataset")}]
    out = []
    for ds in entries:
        doi = ds.get("doi")
        if doi in _DATA_CITATIONS:
            txt = _DATA_CITATIONS[doi]
        else:
            parts = [str(ds[k]) for k in ("dataset",) if ds.get(k)]
            if doi:
                parts.append(f"doi {doi}")
            if ds.get("paper_doi"):
                parts.append(f"paper doi {ds['paper_doi']}")
            if ds.get("licence"):
                parts.append(f"licence {ds['licence']}")
            txt = ", ".join(parts)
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


# ----------------------------------------------------------------------------- contexts
def _suite_context(path: Path) -> dict:
    d = _load_json(path)
    rows = []
    for r in d.get("results", []):
        trip = ""
        for c in r.get("checks", []):
            if c.get("check_id") == "CHK-TRIP-LATENCY" and isinstance(c.get("measured"), dict):
                m, e = c["measured"], c.get("expected") or {}
                trip = f"trip {m.get('trip_tick')} (expected {e.get('trip_tick')})"
        rows.append({**{k: r.get(k) for k in ("scenario_id", "family", "variant", "verifies", "expect", "verdict", "ticks")},
                     "reason_codes": ", ".join(r.get("reason_codes", [])), "trip": trip})
    rows.sort(key=lambda x: (VERDICT_ORDER.get(x["verdict"], 9), x["family"] or "", x["scenario_id"]))
    fam_rows = [{"family": k, **{v: c.get(v, 0) for v in ("PASS", "FAIL", "INCONCLUSIVE")}} for k, c in sorted(d.get("by_family", {}).items())]
    return {"path": str(path), "created": d.get("created_utc", ""), "dut_dll": Path(d.get("dut_dll", "")).name, "dut_sha": _short(d.get("dut_dll_sha256")),
            "dut_entry": d.get("dut_entry", ""), "reqset_id": d.get("reqset_id", ""), "reqset_sha": _short(d.get("reqset_sha256")),
            "counts": {v: d.get("counts", {}).get(v, 0) for v in ("PASS", "FAIL", "INCONCLUSIVE")}, "n": len(rows),
            "by_family": fam_rows, "rows": rows, "traceability": d.get("traceability", {})}


def _run_envelope(rec: dict) -> Optional[dict]:
    """Plant envelope of a Tier B run record: results.plant_envelope, or (records written
    before the dependency-aware gate) the run-level CHK-PLANT-VALIDITY check."""
    from bms_core.oracle.plant_validity import envelope_summary

    if rec.get("tier") != "B":
        return None
    res = rec.get("results", {}) or {}
    env = res.get("plant_envelope")
    if env:
        return {"status": env.get("status", "?"), "stage": env.get("stage") or "", "summary": env.get("summary") or envelope_summary(env),
                "issues": env.get("issues") or [], "declared": env.get("declared"), "basis": env.get("basis", "")}
    for c in res.get("checks", []):
        if c.get("check_id") == "CHK-PLANT-VALIDITY":
            status = "inside" if c.get("verdict") == "PASS" else ("outside" if c.get("reason_code") == "PLANT_OUT_OF_VALIDITY" else "unvalidated")
            env = {"status": status, "measured": c.get("measured") or {}, "issues": [c["reason"]] if status != "inside" and c.get("reason") else []}
            return {"status": status, "stage": "", "summary": envelope_summary(env) + " (older record: from CHK-PLANT-VALIDITY)",
                    "issues": env["issues"], "declared": c.get("expected"), "basis": c.get("basis", "")}
    return {"status": "n/a", "stage": "", "summary": "n/a (no envelope recorded)", "issues": [], "declared": None, "basis": ""}


def _run_context(run_dir: Path, rs_ctx: Optional[dict]) -> Optional[dict]:
    rec_path = run_dir / "run_record.json"
    if not rec_path.exists():
        return None
    rec = _load_json(rec_path)
    checks = [{"check_id": c.get("check_id"), "req_id": c.get("req_id"), "verdict": c.get("verdict"), "reason_code": c.get("reason_code"),
               "reason": c.get("reason", ""), "expected": _compact(c.get("expected")), "measured": _compact(c.get("measured")), "basis": c.get("basis", "")}
              for c in rec.get("results", {}).get("checks", [])]
    dut = rec.get("dut", {})
    build = dut.get("build_record") or {}
    eng = rec.get("engine", {}) or {}
    env = eng.get("env", {}) or {}
    return {"run_id": rec.get("run_id"), "tier": rec.get("tier"), "scenario": rec.get("scenario", {}), "verdict": rec.get("results", {}).get("verdict"),
            "basis": ", ".join(rec.get("results", {}).get("basis", [])), "checks": checks, "created": rec.get("created_utc", ""),
            "dut": {"dll": Path(dut.get("dll", "")).name if dut.get("dll") else ", ".join(dut.get("sources", [])),
                    "sha": _short(dut.get("dll_sha256") or dut.get("sources_sha256")), "entry": dut.get("entry", ""),
                    "compiler": build.get("compiler") or env.get("compiler", ""), "flags": build.get("flags", ""),
                    "git": (dut.get("git") or {}).get("commit") or ""},
            "engine": {"status": eng.get("engine_status", ""), "model": eng.get("model", ""), "model_sha": _short(eng.get("model_sha256")),
                       "matlab": env.get("matlab_version", ""), "sim_wall_s": eng.get("sim_wall_s"), "wall_s": eng.get("wall_s"),
                       "cell_stage": eng.get("cell_stage", ""), "ticks": eng.get("ticks")},
            "envelope": _run_envelope(rec), "designed_outcome_met": rec.get("results", {}).get("designed_outcome_met"),
            "reqset": rec.get("reqset", {}), "plot": plot_run(run_dir, rec, rs_ctx), "path": str(run_dir),
            "coverage": coverage_rows(eng.get("coverage")), "coverage_html": str(run_dir / "coverage" / "coverage.html") if (run_dir / "coverage" / "coverage.html").exists() else ""}


def _traceability(rs_ctx: Optional[dict], suites: list[dict], runs: list[dict]) -> list[dict]:
    agg: dict = collections.defaultdict(lambda: {"PASS": 0, "FAIL": 0, "INCONCLUSIVE": 0, "scenarios": set()})
    for s in suites:
        for rid, t in s["traceability"].items():
            for v in ("PASS", "FAIL", "INCONCLUSIVE"):
                agg[rid][v] += t.get(v, 0)
            agg[rid]["scenarios"].update(t.get("scenarios", []))
    for r in runs:
        for rid in r["scenario"].get("verifies", []):
            agg[rid][r["verdict"]] += 1
            agg[rid]["scenarios"].add(r["scenario"].get("id", ""))
    ids = [row["id"] for row in rs_ctx["rows"]] if rs_ctx else []
    ids += sorted(rid for rid in agg if rid not in ids)      # ids from other requirement sets (e.g. the illustrative suite)
    meta = {row["id"]: row for row in (rs_ctx["rows"] if rs_ctx else [])}
    out = []
    for rid in ids:
        a = agg.get(rid, {"PASS": 0, "FAIL": 0, "INCONCLUSIVE": 0, "scenarios": set()})
        m = meta.get(rid, {})
        total = a["PASS"] + a["FAIL"] + a["INCONCLUSIVE"]
        state = "FAIL" if a["FAIL"] else ("PASS" if a["PASS"] and not a["INCONCLUSIVE"] else ("INCONCLUSIVE" if total else "NOT COVERED"))
        out.append({"id": rid, "title": m.get("title", ""), "kind": m.get("kind", ""), "status": m.get("status", ""), "state": state,
                    "PASS": a["PASS"], "FAIL": a["FAIL"], "INCONCLUSIVE": a["INCONCLUSIVE"], "n": total,
                    "scenarios": ", ".join(sorted(a["scenarios"]))})
    return out


def _kill_context(path: Optional[Path]) -> Optional[dict]:
    if not path or not Path(path).exists():
        return None
    d = _load_json(path)
    rows = [{"name": k, **{f: v.get(f) for f in ("description", "killed", "n_killers")},
             "families": ", ".join(f"{a} {b}" for a, b in sorted(v.get("families", {}).items())),
             "reason_codes": ", ".join(f"{a} {b}" for a, b in sorted(v.get("reason_codes", {}).items()))}
            for k, v in d.get("mutants", {}).items()]
    s = d.get("summary", {})
    b = d.get("baseline", {})
    return {"created": d.get("created_utc", ""), "mutants": s.get("mutants"), "killed": s.get("killed"), "survived": s.get("survived", []),
            "kill_rate": s.get("kill_rate"), "baseline": {"dll": Path(b.get("dll", "")).name, "sha": _short(b.get("sha256")), "n": b.get("n_scenarios"),
                                                            "entry": b.get("entry", ""), "counts": b.get("counts", {})}, "rows": rows}


def _fmt_range(v) -> str:
    try:
        return f"[{float(v[0]):g}, {float(v[1]):g}]"
    except (TypeError, ValueError, IndexError):
        return "?"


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
    decl = "; ".join(f"{st} SOC {_fmt_range(d.get('soc'))}, current {_fmt_range(d.get('current_c_rate'))} C, "
                     f"temperature {_fmt_range(d.get('temperature_c'))} C" for st, d in sorted(declared.items()))
    head = (f"Plant validity envelope{' (' + decl + ')' if decl else ''}: "
            + (f"{len(outside)} of {len(tb)} closed-loop run(s) left it or have no validated envelope "
               f"({', '.join(r['scenario'].get('id', '?') for r in outside)}). " if outside
               else f"all {len(tb)} closed-loop run(s) stayed inside it. "))
    return head + ("The envelope gates only plant-dependent claims: outcome bounds on true plant quantities are INCONCLUSIVE "
                   "(PLANT_OUT_OF_VALIDITY) outside it, while DUT-behaviour verdicts (trip and recovery timing, FET and fault "
                   "mask, fail-safe, reference trace), judged on the logged DUT inputs, and the physical cutoff (actuator model) "
                   "stand. Outside the envelope the simulated voltages are less accurate, so the DUT inputs of those runs are "
                   "a less faithful picture of a real pack, not wrongly judged.")


def _limitations(rs_ctx, suites, runs, kill, cov_union=None, ident=None) -> list[str]:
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
    if ident and "synthetic" in (ident.get("label") or "").lower():
        out.append("The identification study shown is the pipeline's self-validation on a synthetic cell with known parameters, "
                   "not an identification of the real M50T; it only demonstrates the method and the stage table format.")
    if ident and ident.get("first_pass_missed"):
        out.append(f"Plant identification: stage {ident['first_pass']} meets the criteria on the primary hold-out but not on "
                   f"{', '.join(ident['first_pass_missed'])}; the identified plant is not shown to meet the criteria on those records.")
    for env in (ident or {}).get("envelopes") or []:
        if env.get("stage") != ident.get("first_pass") or not env.get("regions"):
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
        out.append(f"Structural coverage is the union over {cov_union.get('n_runs')} closed-loop run(s) of the DUT source instrumented by "
                   f"Simulink Coverage (custom-code analysis); Tier A runs are not instrumented, so the Tier A suites add no coverage here.")
    else:
        out.append("Structural coverage of the DUT source is shown per closed-loop run only; no union over runs was merged for this report "
                   "(python -m bms_core coverage).")
    out.append("The DUT is compiled for the host (MSVC x64, /fp:precise); target compiler, timing and HAL behaviour are out of scope.")
    if kill and kill.get("survived"):
        out.append(f"Mutation testing: {len(kill['survived'])} mutant(s) survived ({', '.join(kill['survived'])}); the suite has blind spots there.")
    return out


# ----------------------------------------------------------------------------- entry point
def build_report(*, out: Path, suites: Iterable[Path] = (), runs: Iterable[Path] = (), kill_matrix: Optional[Path] = None,
                 reqset: Optional[Path] = None, title: str = "BMS SILS verification report",
                 standards_map: Optional[Path] = None, direction_doc: Optional[Path] = None,
                 coverage_union: Optional[Path] = None, identification: Optional[Path] = None) -> Path:
    rs_ctx = reqset_context(Path(reqset)) if reqset else None
    suite_ctx = [_suite_context(Path(p)) for p in suites]
    run_ctx = [c for c in (_run_context(Path(p), rs_ctx) for p in runs) if c]
    run_ctx.sort(key=lambda r: (VERDICT_ORDER.get(r["verdict"], 9), r["run_id"] or ""))
    kill = _kill_context(Path(kill_matrix)) if kill_matrix else None
    std_path = Path(standards_map) if standards_map else ROOT / "docs" / "standards_evidence_map.yaml"
    standards = yaml.safe_load(std_path.read_text(encoding="utf-8")) if std_path.exists() else {"disclaimer": "", "items": []}
    cov_union = None
    cu_path = Path(coverage_union) if coverage_union else ROOT / "reports" / "coverage" / "coverage_union.json"
    if cu_path.exists():
        cu = _load_json(cu_path)
        if cu.get("status") == "ok":
            cov_union = {"rows": coverage_rows(cu), "n_runs": cu.get("n_runs"), "created": cu.get("created_utc", ""), "path": str(cu_path)}
    ident_path = Path(identification) if identification else ROOT / "reports" / "identification" / "study.json"
    ident = identification_context(ident_path if ident_path.exists() else None)
    overall = collections.Counter()
    for s in suite_ctx:
        overall.update(s["counts"])
    for r in run_ctx:
        overall[r["verdict"]] += 1
    ctx = {
        "title": title, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool": {"bms_core": __version__, "python": platform.python_version(), "host": platform.node()},
        "reqset": rs_ctx, "suites": suite_ctx, "runs": run_ctx, "trace": _traceability(rs_ctx, suite_ctx, run_ctx),
        "kill": kill, "overall": {v: overall.get(v, 0) for v in ("PASS", "FAIL", "INCONCLUSIVE")},
        "limitations": _limitations(rs_ctx, suite_ctx, run_ctx, kill, cov_union, ident), "standards": standards, "coverage_union": cov_union,
        "identification": ident,
    }
    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=select_autoescape(["html", "j2"]))
    html = env.get_template("report.html.j2").render(**ctx)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
