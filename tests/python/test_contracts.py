"""The written contracts of contracts/ hold for the real files (design section 3, step S1; contracts/README.md).

Step S1 adds no product code, so the readers and validators of module CON live in this file until bms_core/contracts/
exists. The test only reads files: it runs no MATLAB, builds no DUT and writes only into pytest's tmp_path.

* Form: every schema of contracts/ is a valid JSON Schema (2020-12); every contract folder has a README with a Korean
  summary and a CHANGELOG; every file is UTF-8 with LF line ends; no text holds a D-17 forbidden word
  (bms_core.safety_vocab.find_forbidden), and neither do the other team documents of step S1 (CLAUDE.md,
  docs/architecture_modules.md, docs/architecture.md, the baseline fixture's README); the index lists C01..C33; the
  draft schemas accept their README examples; git ignores no file of contracts/ and tests/fixtures/ (where git runs).
* job/1: the schema accepts every job.json of tests/fixtures/rejudge, tests/fixtures/closed_loop_baseline and
  evidence/2026-11-06, the MATLAB smoke job and the job today's scenario_to_job builds from every committed Tier B
  scenario; all of them use only the documented keys and equal-length profiles; today's writer rebuilds every
  baseline job.json byte for byte.
* Logs: the column rules of signals.csv and plant.csv hold for every log next to those jobs (and the oracle's replay
  fixtures); every result.json validates against result_json/1 and agrees with its job and its logs.
* Check registry: it covers every check id the code can emit (string constants and the one f-string id family, by
  AST, plus a grep of every CHK- token) and every (check id, reason code, verdict) recorded in evidence/2026-11-06, the
  re-judge fixtures and the baseline; the reason codes it lists per id are exactly those the code can write (derived
  from the CheckResult calls by AST, with their verdicts where the code states both); no in-force id is stale; the
  reserved CHK-PACK is emitted nowhere.
* Initial state: the vectors of contracts/testvectors/initial_state_shapes.json match today's readers (the MATLAB
  reader through its pinned source text); canonical forms mean the same rows to every reader; every recorded and
  committed initial state is canonical except the one recorded per-group run of the capability check.
* Plant port: the reserved names equal the variables build_harness.m:assign_defaults sets and run_job.m overrides.
* Module map: every path and name of contracts/modules.yaml exists.
"""

from __future__ import annotations

import ast
import csv
import fnmatch
import json
import math
import re
from functools import lru_cache
from pathlib import Path

import jsonschema
import numpy as np
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
REJUDGE = ROOT / "tests" / "fixtures" / "rejudge"
BASELINE = ROOT / "tests" / "fixtures" / "closed_loop_baseline"
# the 11 closed-loop scenarios generated on stage S5 (generator 0.3.2) that suite 1 of the baseline ran: byte copies of
# scenarios/generated_b/REQSET-M50T-3S4P-V0 as it was until 2026-11-30, when that folder was regenerated on the shipped
# stage S7. The baseline's jobs and the S5 recordings of other tests belong to these files, not to the regenerated ones.
GENERATED_B_S5 = ROOT / "tests" / "fixtures" / "generated_b_s5"
EVIDENCE = ROOT / "evidence" / "2026-11-06"
SPIKE = ROOT / "tests" / "fixtures" / "spike_s6"
SMOKE_JOB = ROOT / "engine" / "tests" / "jobs" / "smoke_cov_3s4p.json"
RUN_JOB_M = ROOT / "engine" / "+bms_engine" / "run_job.m"
BUILD_HARNESS_M = ROOT / "engine" / "+bms_engine" / "build_harness.m"
V0 = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
CODE_DIRS = ("bms_core", "app", "tools")
# the frozen record sets: 17 re-judge runs, the 24 closed-loop baseline runs of 2026-11-10 (design section 8, G-CL),
# 67 jobs in the evidence snapshot; 12 committed Tier B scenarios under scenarios/ (3 examples and, since the
# regeneration on the shipped stage S7 of 2026-11-30, 9 generated ones: 14 with the 11 generated on S5 before it), the 9
# baseline extras and the 11 scenarios of GENERATED_B_S5
N_REJUDGE_JOBS, N_BASELINE_JOBS, N_EVIDENCE_JOBS = 17, 24, 67
N_COMMITTED_TIER_B, N_BASELINE_TIER_B, N_GENERATED_B_S5 = 12, 9, 11
CHECK_ID_RE = re.compile(r"CHK-[A-Z0-9_]+(?:-[A-Z0-9_]+)*")
VERDICTS = ("PASS", "FAIL", "INCONCLUSIVE")


# ----------------------------------------------------------------------------------------------- helpers
def _rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


@lru_cache(maxsize=None)
def _text(p: Path) -> str:
    return p.read_text(encoding="utf-8-sig")


def _json(p: Path):
    return json.loads(_text(p))


def _yaml(p: Path):
    return yaml.safe_load(_text(p))


@lru_cache(maxsize=None)
def _validator(rel: str):
    schema = _json(CONTRACTS / rel)
    return jsonschema.validators.validator_for(schema)(schema)


def _errors(rel: str, instance) -> list[str]:
    return [f"{'/'.join(str(x) for x in e.absolute_path) or '<root>'}: {e.message[:160]}"
            for e in _validator(rel).iter_errors(instance)]


def _job_files(root: Path) -> list[Path]:
    return sorted(root.rglob("job.json")) if root.is_dir() else []


def _recorded_jobs() -> list[Path]:
    return _job_files(REJUDGE) + _job_files(BASELINE) + _job_files(EVIDENCE)


def _csv(p: Path) -> tuple[list[str], list[list[str]]]:
    with open(p, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    return rows[0], rows[1:]


@lru_cache(maxsize=None)
def _tier_b_scenarios() -> tuple[Path, ...]:
    """Committed Tier B scenario files (scenarios/), the baseline's extra scenarios and the set generated on S5 that the
    baseline's suite 1 ran (GENERATED_B_S5), by their tier line."""
    files = sorted((ROOT / "scenarios").rglob("*.yaml")) + (sorted(BASELINE.rglob("*.yaml")) if BASELINE.is_dir() else [])
    files += sorted(GENERATED_B_S5.rglob("*.yaml")) if GENERATED_B_S5.is_dir() else []
    return tuple(f for f in files if re.search(r"(?m)^tier:\s*['\"]?B['\"]?\s*$", _text(f)))


def _ts_s() -> float:
    return float(_yaml(V0)["reqset"]["ts_s"])


@lru_cache(maxsize=None)
def _built_jobs() -> tuple[tuple[Path, dict], ...]:
    """(scenario file, job) for every Tier B scenario, built by today's writer with the shipped example DUT."""
    from bms_core.scenarios import ScenarioSpec
    from bms_core.tier_b import scenario_to_job

    desc = _json(ROOT / "dut" / "dut_v2_example.json")
    params = _json(ROOT / "dut" / "dut_params_v2.json")
    out = []
    for f in _tier_b_scenarios():
        job = scenario_to_job(ScenarioSpec.load(f), desc, params, ts_s=_ts_s(), coverage=True)
        out.append((f, json.loads(json.dumps(job))))
    return tuple(out)


def _undocumented(instance, schema: dict, root: dict, path: str = "") -> list[str]:
    """Keys of ``instance`` that the schema does not name, following local $ref, properties and items."""
    if "$ref" in schema:
        ref = schema["$ref"]
        assert ref.startswith("#/$defs/"), ref
        schema = {**root["$defs"][ref.rsplit("/", 1)[1]], **{k: v for k, v in schema.items() if k != "$ref"}}
    out: list[str] = []
    if isinstance(instance, dict) and "properties" in schema:
        props = schema["properties"]
        for k, v in instance.items():
            if k not in props:
                out.append(f"{path}.{k}")
            else:
                out += _undocumented(v, props[k], root, f"{path}.{k}")
    elif isinstance(instance, list) and isinstance(schema.get("items"), dict):
        for i, v in enumerate(instance):
            out += _undocumented(v, schema["items"], root, f"{path}[{i}]")
    return out


def _python_files() -> list[Path]:
    return sorted(p for d in CODE_DIRS for p in (ROOT / d).rglob("*.py") if "__pycache__" not in p.parts)


def _code_text_files() -> list[Path]:
    return sorted(p for d in CODE_DIRS for p in (ROOT / d).rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts and p.suffix in (".py", ".j2", ".md", ".yaml", ".json", ".ps1"))


def _top_level_names(p: Path) -> set[str]:
    out = set()
    for n in ast.parse(_text(p)).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, ast.Assign):
            out |= {t.id for t in n.targets if isinstance(t, ast.Name)}
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            out.add(n.target.id)
    return out


def _matlab_function(p: Path, name: str) -> str:
    """The text of one MATLAB function of a file, from its 'function' line to the next one."""
    m = re.search(rf"(?ms)^function [^\n]*\b{name}\(.*?(?=^function |\Z)", _text(p))
    assert m, f"{_rel(p)} has no function {name}"
    return m.group(0)


# ----------------------------------------------------------------------------------------------- form of contracts/
SCHEMAS = {"job/1/job.schema.json": "bms-sils/job/1", "result_json/1/result.schema.json": "bms-sils/result-json/1",
           "pack_plugin/1/manifest.schema.json": "bms-sils/pack-plugin/1", "layout/1/layout.schema.json": "bms-sils/layout/1",
           "scenario/1/scenario.schema.json": "bms-sils/scenario/1",
           "plant_file/1/plant_file.schema.json": "bms-sils/plant-file/1"}
CONTRACT_FOLDERS = ("job/1", "signals_csv/1", "plant_csv/1", "result_json/1", "plant_port/1.0", "pack_plugin/1", "layout/1",
                    "modules/1", "scenario/1", "plant_file/1")


@pytest.mark.parametrize("rel", sorted(SCHEMAS))
def test_schemas_are_valid_json_schema_with_their_contract_id(rel):
    schema = _json(CONTRACTS / rel)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == SCHEMAS[rel]
    jsonschema.validators.validator_for(schema).check_schema(schema)


def test_every_contract_folder_has_readme_with_korean_summary_and_changelog():
    missing = []
    for folder in CONTRACT_FOLDERS:
        for name in ("README.md", "CHANGELOG.md"):
            p = CONTRACTS / folder / name
            if not p.is_file():
                missing.append(f"{folder}/{name}: missing")
            elif "\n## 한국어 요약\n" not in "\n" + _text(p):
                missing.append(f"{folder}/{name}: no '## 한국어 요약' section")
    if "\n## 한국어 요약\n" not in "\n" + _text(CONTRACTS / "README.md"):
        missing.append("README.md: no '## 한국어 요약' section")
    assert not missing, missing


def test_contract_files_are_utf8_with_lf_line_ends():
    bad = []
    for p in sorted(CONTRACTS.rglob("*")):
        if not p.is_file():
            continue
        raw = p.read_bytes()
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            bad.append(f"{_rel(p)}: not UTF-8")
        if b"\r" in raw:
            bad.append(f"{_rel(p)}: CR in the file")
        if raw.startswith(b"\xef\xbb\xbf"):
            bad.append(f"{_rel(p)}: byte-order mark")
        if not raw.endswith(b"\n"):
            bad.append(f"{_rel(p)}: no final line end")
    assert not bad, bad


def test_contract_texts_hold_no_forbidden_word():
    from bms_core.safety_vocab import exemptions_for, find_forbidden

    hits = []
    for p in sorted(CONTRACTS.rglob("*")):
        if p.is_file():
            for h in find_forbidden(_text(p), exemptions=exemptions_for(_rel(p))):
                hits.append(f"{_rel(p)}: {h['word']} ({h['context']})")
    assert not hits, hits


# the other team documents step S1 wrote or changed (decision D-17 applies to every text, CLAUDE.md "Language and
# wording"); their scan was a manual step before
S1_DOCUMENTS = ("CLAUDE.md", "docs/architecture_modules.md", "docs/architecture.md",
                "tests/fixtures/closed_loop_baseline/README.md")


@pytest.mark.parametrize("rel", S1_DOCUMENTS)
def test_s1_documents_hold_no_forbidden_word_and_have_a_korean_summary(rel):
    from bms_core.safety_vocab import exemptions_for, find_forbidden

    text = _text(ROOT / rel)
    hits = [f"{h['word']} ({h['context']})" for h in find_forbidden(text, exemptions=exemptions_for(rel))]
    assert not hits, hits
    assert "\n## 한국어 요약\n" in "\n" + text, f"{rel}: no '## 한국어 요약' section"


def test_git_ignores_no_file_of_contracts_or_fixtures():
    """A .gitignore rule (for example the root `runs/` or `data/`) would make `git add <folder>` leave a contract or
    fixture file out of a commit without a message; `git check-ignore --no-index` judges by the ignore rules alone."""
    import shutil
    import subprocess

    files = sorted(_rel(p) for base in (CONTRACTS, ROOT / "tests" / "fixtures") for p in base.rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts)
    assert files
    if shutil.which("git") is None:
        pytest.skip("git is not on PATH")
    top = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"], capture_output=True)
    if top.returncode != 0 or Path(top.stdout.decode("utf-8", "replace").strip()) != ROOT:
        pytest.skip("this folder is not the top of a git working tree (an exported copy)")
    res = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "--no-index", "--stdin", "-z"],
                         input=("\0".join(files) + "\0").encode("utf-8"), capture_output=True)
    ignored = [p for p in res.stdout.decode("utf-8", "replace").split("\0") if p]
    assert res.returncode == 1 and not ignored, (res.returncode, ignored[:5], res.stderr.decode("utf-8", "replace"))


def test_index_lists_every_contract_and_links_every_folder():
    text = _text(CONTRACTS / "README.md")
    rows = set(re.findall(r"(?m)^\| (C\d\d) \|", text))
    assert rows == {f"C{k:02d}" for k in range(1, 34)}, sorted(rows ^ {f"C{k:02d}" for k in range(1, 34)})
    for folder in CONTRACT_FOLDERS:
        assert f"]({folder}/README.md)" in text, folder


@pytest.mark.parametrize("folder, rel", [("pack_plugin/1", "pack_plugin/1/manifest.schema.json"),
                                         ("layout/1", "layout/1/layout.schema.json")])
def test_draft_schemas_accept_the_examples_of_their_readme(folder, rel):
    readme = _text(CONTRACTS / folder / "README.md")
    assert "**draft, not enforced" in readme
    blocks = re.findall(r"```json\n(.*?)```", readme, re.S)
    assert len(blocks) == 1, f"{folder}/README.md: expected one JSON example"
    example = json.loads(blocks[0])
    assert _errors(rel, example) == []
    if folder == "layout/1":   # the rule the schema cannot state: every (k, j) exactly once
        cells = sorted((c["k"], c["j"]) for c in example["cells"])
        assert cells == [(k, j) for k in range(1, example["ns"] + 1) for j in range(1, example["np"] + 1)]


# ----------------------------------------------------------------------------------------------- job/1
def test_the_record_sets_are_complete():
    assert len(_job_files(REJUDGE)) == N_REJUDGE_JOBS
    assert len(_job_files(EVIDENCE)) == N_EVIDENCE_JOBS
    assert len(_job_files(BASELINE)) == N_BASELINE_JOBS, (
        f"tests/fixtures/closed_loop_baseline must hold the {N_BASELINE_JOBS} run folders of 2026-11-10 (step S1)")
    tier_b = _tier_b_scenarios()
    assert sum(1 for f in tier_b if _rel(f).startswith("scenarios/")) == N_COMMITTED_TIER_B
    assert sum(1 for f in tier_b if f.is_relative_to(BASELINE)) == N_BASELINE_TIER_B
    assert sum(1 for f in tier_b if f.is_relative_to(GENERATED_B_S5)) == N_GENERATED_B_S5


def test_job_schema_accepts_every_recorded_job():
    bad = {}
    for f in _recorded_jobs() + [SMOKE_JOB]:
        errs = _errors("job/1/job.schema.json", _json(f))
        if errs:
            bad[_rel(f)] = errs[:3]
    assert not bad, bad


def test_job_schema_accepts_the_job_built_from_every_committed_tier_b_scenario():
    bad = {}
    for f, job in _built_jobs():
        errs = _errors("job/1/job.schema.json", job)
        if errs:
            bad[_rel(f)] = errs[:3]
    assert not bad, bad


def test_every_job_uses_only_the_documented_keys():
    schema = _json(CONTRACTS / "job/1/job.schema.json")
    jobs = [(_rel(f), _json(f)) for f in _recorded_jobs() + [SMOKE_JOB]] + [(_rel(f), j) for f, j in _built_jobs()]
    bad = {name: extra for name, job in jobs if (extra := _undocumented(job, schema, schema))}
    assert not bad, bad


def test_every_job_has_equal_length_profiles():
    def n(x):
        return 1 if isinstance(x, (int, float)) else len(x)

    bad = []
    jobs = [(_rel(f), _json(f)) for f in _recorded_jobs() + [SMOKE_JOB]] + [(_rel(f), j) for f, j in _built_jobs()]
    for name, job in jobs:
        stim = job["stimulus"]
        for key, cols in (("request", ("t", "i_a")), ("synthetic", ("t", "vmax", "vmin", "i", "temp")), ("temperature", ("t", "c"))):
            if key in stim and len({n(stim[key][c]) for c in cols}) != 1:
                bad.append(f"{name}: stimulus.{key} lists differ in length")
        for k, fault in enumerate(job.get("faults") or []):
            if not fault["t0_s"] <= fault["t1_s"]:
                bad.append(f"{name}: faults[{k}] ends before it starts")
    assert not bad, bad


def test_todays_writer_rebuilds_every_baseline_job_byte_for_byte():
    """job/1 is what scenario_to_job writes: fed with the recorded DUT section, today's writer gives the recorded
    job.json of each of the 24 baseline runs (run_tier_b writes json.dumps(job, indent=2); Windows adds CR). The
    scenarios are the ones the baseline ran: the examples, its extra scenarios and the set generated on S5
    (GENERATED_B_S5). The files of scenarios/generated_b have the same ids, but they are regenerated on the shipped
    stage (S7 since 2026-11-30) and are not what the baseline recorded, so they are left out here."""
    from bms_core.scenarios import ScenarioSpec
    from bms_core.tier_b import scenario_to_job

    regenerated = ROOT / "scenarios" / "generated_b"
    specs = {}
    for f in _tier_b_scenarios():
        if f.is_relative_to(regenerated):
            continue
        spec = ScenarioSpec.load(f)
        assert spec.id not in specs, f"{_rel(f)}: the id {spec.id} is in two of the baseline's scenario sources"
        specs[spec.id] = spec
    files = _job_files(BASELINE)
    assert files
    bad = []
    for f in files:
        rec = _json(f)
        spec = specs[rec["id"][len("JOB-"):]]
        desc = {k: rec["dut"][k] for k in ("entry", "sources", "include_dirs")}
        job = scenario_to_job(spec, desc, rec["dut"]["params"], ts_s=rec["stimulus"]["ts_s"], coverage=rec["sim"]["coverage"])
        if job != rec or f.read_bytes().replace(b"\r\n", b"\n") != json.dumps(job, indent=2).encode("utf-8"):
            bad.append(_rel(f))
    assert not bad, bad


# ----------------------------------------------------------------------------------------------- logs
SIGNALS = _yaml(CONTRACTS / "signals_csv" / "1" / "columns.yaml")
PLANT = _yaml(CONTRACTS / "plant_csv" / "1" / "columns.yaml")


def _kind_ok(kind: str, v: str) -> bool:
    if kind in ("float", "float_or_nan"):
        try:
            x = float(v)
        except ValueError:
            return False
        return math.isfinite(x) or (kind == "float_or_nan" and math.isnan(x))
    if kind == "int":
        return re.fullmatch(r"-?\d+", v) is not None
    if kind == "flag":
        return v in ("0", "1")
    if kind == "uint32":
        return re.fullmatch(r"\d+", v) is not None and int(v) < 2 ** 32
    raise AssertionError(f"unknown kind {kind}")


def _signals_problems(p: Path, ts_s: float) -> list[str]:
    head, rows = _csv(p)
    layouts = {name: lay["columns"] for name, lay in SIGNALS["layouts"].items()}
    kinds = {c["name"]: c["kind"] for c in SIGNALS["columns"]}
    out = []
    if head not in layouts.values():
        return [f"{_rel(p)}: header is none of the layouts: {head}"]
    for k, r in enumerate(rows):
        if len(r) != len(head):
            out.append(f"{_rel(p)}: row {k} has {len(r)} fields")
            break
        if abs(float(r[0]) - k * ts_s) > 1e-9:
            out.append(f"{_rel(p)}: row {k}: t = {r[0]} is off the tick grid of {ts_s} s")
            break
        bad = [(name, v) for name, v in zip(head, r) if not _kind_ok(kinds[name], v)]
        if bad:
            out.append(f"{_rel(p)}: row {k}: {bad[:3]}")
            break
    return out


def _run_folders() -> list[Path]:
    return [f.parent for f in _recorded_jobs()]


def test_signals_csv_follow_the_column_rules():
    assert [c["name"] for c in SIGNALS["columns"]] == SIGNALS["layouts"]["tier_b"]["columns"]
    bad, n = [], 0
    for d in _run_folders():
        job = _json(d / "job.json")
        p = d / "signals.csv"
        if not p.is_file():
            continue
        n += 1
        ts, stop = float(job["stimulus"]["ts_s"]), float(job["stimulus"]["stop_time_s"])
        bad += _signals_problems(p, ts)
        head, rows = _csv(p)
        if head != SIGNALS["layouts"]["tier_b"]["columns"]:
            bad.append(f"{_rel(p)}: a Tier B log has the Tier B layout")
        if len(rows) != math.floor(stop / ts + 1e-9) + 1:
            bad.append(f"{_rel(p)}: {len(rows)} rows for stop_time_s {stop} and ts_s {ts}")
    for p in sorted(SPIKE.glob("signals_*.csv")):     # the oracle's replay fixtures (older v1 layout)
        n += 1
        bad += _signals_problems(p, float(_json(SPIKE / p.name.replace("signals_", "meta_").replace(".csv", ".json"))["ts_s"]))
    assert n >= N_REJUDGE_JOBS + N_BASELINE_JOBS + 4
    assert not bad, bad


def test_the_signal_reader_needs_exactly_the_required_columns(tmp_path):
    from bms_core.oracle.checks import SignalLog

    required = [c["name"] for c in SIGNALS["columns"] if c["required"]]
    assert required == ["t", "status", "charge_enable", "discharge_enable", "fault_mask"]

    def write(cols):
        p = tmp_path / "signals.csv"
        p.write_text(",".join(cols) + "\n" + ",".join("0" for _ in cols) + "\n" + ",".join(
            "0.1" if c == "t" else "0" for c in cols) + "\n", encoding="utf-8")
        return p

    log = SignalLog.from_csv(write(required), 0.1)
    assert log.signals == {} and log.tripped == {} and log.check_grid() is None
    for c in required:
        with pytest.raises(KeyError):
            SignalLog.from_csv(write([x for x in required if x != c]), 0.1)


def test_plant_csv_follow_the_column_rules():
    reserved = tuple(PLANT["reserved"]["prefixes"])
    bad, n = [], 0
    for d in _run_folders():
        p = d / "plant.csv"
        if not p.is_file():
            continue
        n += 1
        job = _json(d / "job.json")
        ns, stop = int(job["pack"]["ns"]), float(job["stimulus"]["stop_time_s"])
        head, rows = _csv(p)
        want = ["t"] + [f"v_group_{k}" for k in range(1, ns + 1)] + ["i_pack_a", "i_cmd_a"]
        if head != want:
            bad.append(f"{_rel(p)}: header {head}, expected {want}")
            continue
        if any(h.startswith(reserved) for h in head):
            bad.append(f"{_rel(p)}: a reserved 1.1 column in a job/1 run")
        if any(len(r) != len(head) for r in rows):
            bad.append(f"{_rel(p)}: a row without every column")
            continue
        vals = np.array([[float(v) for v in r] for r in rows])
        t = vals[:, 0]
        if not np.all(np.isfinite(vals)):
            bad.append(f"{_rel(p)}: a value that is not finite")
        if not (abs(t[0]) <= 1e-12 and abs(t[-1] - stop) <= 1e-9 and np.all(np.diff(t) > 0)):
            bad.append(f"{_rel(p)}: t does not increase strictly from 0 to stop_time_s {stop}")
    assert n >= N_REJUDGE_JOBS + N_BASELINE_JOBS
    assert not bad, bad


def test_every_result_json_validates_and_agrees_with_its_job_and_logs():
    bad, n = [], 0
    for d in _run_folders():
        p = d / "result.json"
        if not p.is_file():
            continue
        n += 1
        res, job = _json(p), _json(d / "job.json")
        errs = _errors("result_json/1/result.schema.json", res)
        if errs:
            bad.append(f"{_rel(p)}: {errs[:3]}")
        if res["job_id"] != job["id"]:
            bad.append(f"{_rel(p)}: job_id {res['job_id']} for job {job['id']}")
        if res["engine_status"] != "ok":
            continue
        if not (math.isclose(res["ts_s"], job["stimulus"]["ts_s"]) and math.isclose(res["stop_time_s"], job["stimulus"]["stop_time_s"])):
            bad.append(f"{_rel(p)}: ts_s or stop_time_s differ from the job")
        if (d / "signals.csv").is_file() and res["ticks"] != len(_csv(d / "signals.csv")[1]):
            bad.append(f"{_rel(p)}: ticks {res['ticks']} differ from the rows of signals.csv")
    assert n >= N_REJUDGE_JOBS + N_BASELINE_JOBS
    assert not bad, bad


# ----------------------------------------------------------------------------------------------- check registry
REGISTRY = _yaml(CONTRACTS / "check_registry.yaml")
IN_FORCE = {cid for cid, e in REGISTRY["checks"].items() if e["status"] == "in force"}
RESERVED = {cid for cid, e in REGISTRY["checks"].items() if e["status"] == "reserved"}
# the one check-id family built with an f-string: bms_core/oracle/checks.py, f"CHK-FET-{name.upper()}-DURING" for the
# two names its loop accepts (expected_outputs.while_tripped charge_enable / discharge_enable)
FSTRING_IDS = {("bms_core/oracle/checks.py", "CHK-FET-", "-DURING"): ("CHK-FET-CHARGE_ENABLE-DURING", "CHK-FET-DISCHARGE_ENABLE-DURING")}


def _string_constants(tree) -> dict[str, str]:
    """Module-level NAME = 'text' assignments of a file."""
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = n.value.value
    return out


def _emitted_check_ids() -> tuple[set, list]:
    """Every check id the code holds: string constants that are a whole check id, and the f-string family."""
    ids, fstrings = set(), []
    for p in _python_files():
        tree = ast.parse(_text(p))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and CHECK_ID_RE.fullmatch(node.value):
                ids.add(node.value)
            elif isinstance(node, ast.JoinedStr) and node.values and isinstance(node.values[0], ast.Constant) \
                    and str(node.values[0].value).startswith("CHK-"):
                parts = [v.value for v in node.values if isinstance(v, ast.Constant)]
                fstrings.append((_rel(p), parts[0], parts[-1]))
    return ids, fstrings


def test_check_registry_entries_are_well_formed():
    codes = set(REGISTRY["reason_codes"])
    used = set()
    bad = []
    for cid, e in REGISTRY["checks"].items():
        if not CHECK_ID_RE.fullmatch(cid):
            bad.append(f"{cid}: not a check id")
        if e["status"] not in ("in force", "reserved"):
            bad.append(f"{cid}: status {e['status']}")
        if not set(e["producers"]) <= set(REGISTRY["producers"]) or not set(e["tiers"]) <= {"A", "B"}:
            bad.append(f"{cid}: unknown producer or tier")
        for code, verdicts in e["reason_codes"].items():
            used.add(code)
            if code not in codes or not verdicts or not set(verdicts) <= set(VERDICTS):
                bad.append(f"{cid}: reason code {code} {verdicts}")
        if e["status"] == "in force" and not e["sources"]:
            bad.append(f"{cid}: an in-force id names no source")
        texts = []
        for src in e["sources"]:
            rel, func = src.split(":")
            p = ROOT / rel
            if not p.is_file() or func not in _top_level_names(p):
                bad.append(f"{cid}: source {src} does not exist")
                continue
            texts.append(_text(p))
            stems = [cid] + [stem for (f, stem, _), names in FSTRING_IDS.items() if f == rel and cid in names]
            if not any(s in texts[-1] for s in stems):
                bad.append(f"{cid}: not named in {rel}")
        missing = [c for c in e["reason_codes"] if not any(c in t for t in texts)]
        if e["status"] == "in force" and missing:
            bad.append(f"{cid}: reason codes {missing} appear in none of its sources")
    assert used == codes, sorted(used ^ codes)
    assert not bad, bad


def test_check_registry_covers_every_check_id_the_code_can_emit():
    ids, fstrings = _emitted_check_ids()
    expanded = set()
    for key in fstrings:
        assert key in FSTRING_IDS, f"a check id built at run time that the registry does not know: {key}"
        expanded |= set(FSTRING_IDS[key])
    emitted = ids | expanded
    assert emitted - IN_FORCE == set(), f"emitted but not registered (or only reserved): {sorted(emitted - IN_FORCE)}"
    assert IN_FORCE - emitted == set(), f"registered as in force but emitted nowhere: {sorted(IN_FORCE - emitted)}"
    assert RESERVED & emitted == set()
    # grep: every CHK- token in the code (comments, docstrings, templates) is a registered id or the stem of one
    stems = {cid.rsplit("-", k)[0] for cid in REGISTRY["checks"] for k in range(1, cid.count("-"))}
    unknown = sorted({f"{_rel(p)}: {tok}" for p in _code_text_files() for tok in CHECK_ID_RE.findall(_text(p))
                      if tok not in REGISTRY["checks"] and tok not in stems})
    assert not unknown, unknown


REASON_CODE_RE = re.compile(r"[A-Z][A-Z0-9_]+")


class _CallsInFunctions(ast.NodeVisitor):
    """Every call of a file with its innermost enclosing function (None at module level)."""

    def __init__(self):
        self.stack, self.calls = [None], []

    def visit_FunctionDef(self, node):
        self.stack.append(node)
        self.generic_visit(node)
        self.stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        self.calls.append((self.stack[-1], node))
        self.generic_visit(node)


def _value_codes(expr) -> set[str] | None:
    """Reason codes an assigned value can hold: a string, both branches of a conditional, or the string values and the
    default of a dict lookup ({...}.get(key, "DEFAULT")); None when the value comes from elsewhere."""
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return {expr.value}
    if isinstance(expr, ast.IfExp):
        a, b = _value_codes(expr.body), _value_codes(expr.orelse)
        return None if a is None or b is None else a | b
    if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr == "get" \
            and isinstance(expr.func.value, ast.Dict):
        found = [n.value for n in ast.walk(expr) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        return {s for s in found if REASON_CODE_RE.fullmatch(s)}
    return None


def _written_reason_codes() -> tuple[dict, list]:
    """{check id: reason codes} every CheckResult call of the code can write (and the reaction-budget wrapper ``result``
    of bms_core/oracle/safety_checks.py), with the problems found: a code given as a literal, a module constant, a
    conditional, or a local variable assigned between the previous such call and this one; (verdict, code) pairs where
    both are literal or assigned together (``verdict, code = FAIL, "MISSED_TRIP"``)."""
    written: dict = {}
    pairs: list = []
    for p in _python_files():
        tree = ast.parse(_text(p))
        consts = _string_constants(tree)
        visitor = _CallsInFunctions()
        visitor.visit(tree)

        def resolve(expr, fn, line, prev):
            if isinstance(expr, ast.Name) and expr.id not in consts and fn is not None:
                codes, verdicts = set(), {}
                for node in ast.walk(fn):
                    if not (isinstance(node, ast.Assign) and prev < node.lineno < line):
                        continue
                    for t in node.targets:
                        if isinstance(t, ast.Name) and t.id == expr.id:
                            got = _value_codes(node.value)
                            if got is None:
                                return None, {}
                            codes |= got
                        elif isinstance(t, ast.Tuple) and isinstance(node.value, ast.Tuple):
                            names = [e.id if isinstance(e, ast.Name) else None for e in t.elts]
                            if expr.id in names:
                                v = node.value.elts[names.index(expr.id)]
                                got = _value_codes(v)
                                if got is None:
                                    return None, {}
                                codes |= got
                                others = [n for n in names if n != expr.id]
                                for other, val in zip(names, node.value.elts):
                                    if other in others and isinstance(val, ast.Name) and val.id in VERDICTS:
                                        verdicts.setdefault(other, set()).update((val.id, c) for c in got)
                return (codes or None), verdicts
            if isinstance(expr, ast.Name):
                return ({consts[expr.id]} if expr.id in consts else None), {}
            return _value_codes(expr), {}

        uses: dict = {}                       # (function, variable) -> lines of the CheckResult calls writing it as a code
        for fn, call in visitor.calls:
            kw = {k.arg: k.value for k in call.keywords}
            if getattr(call.func, "id", None) == "CheckResult" and isinstance(kw.get("reason_code"), ast.Name):
                uses.setdefault((fn, kw["reason_code"].id), []).append(call.lineno)
        for fn, call in visitor.calls:
            name = call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, "attr", None)
            kw = {k.arg: k.value for k in call.keywords}
            if name == "CheckResult" and call.args:
                head = call.args[0]
                if isinstance(head, ast.JoinedStr):
                    parts = [v.value for v in head.values if isinstance(v, ast.Constant)]
                    cids = FSTRING_IDS.get((_rel(p), parts[0], parts[-1]), ())
                elif isinstance(head, ast.Constant):
                    cids = (head.value,)
                elif isinstance(head, ast.Name) and head.id in consts:
                    cids = (consts[head.id],)
                else:
                    continue
                code_expr = kw.get("reason_code", ast.Constant("OK"))
                verdict_expr = call.args[2] if len(call.args) > 2 else kw.get("verdict")
            elif name == "result" and _rel(p) == "bms_core/oracle/safety_checks.py" and len(call.args) >= 2:
                cids, verdict_expr, code_expr = (consts["CHECK_ID"],), call.args[0], call.args[1]
            else:
                continue
            if isinstance(code_expr, ast.Name) and (fn, code_expr.id) in uses:
                prev = max([ln for ln in uses[(fn, code_expr.id)] if ln < call.lineno], default=0)
            else:
                prev = 0
            codes, assigned_pairs = resolve(code_expr, fn, call.lineno, prev)
            if codes is None:
                continue                  # a code computed elsewhere (a DutProblem): checked through its constants
            for cid in cids:
                written.setdefault(cid, set()).update(codes)
                if isinstance(verdict_expr, ast.Name) and verdict_expr.id in VERDICTS:
                    pairs += [(f"{_rel(p)}:{call.lineno}", cid, c, verdict_expr.id) for c in codes]
                elif isinstance(verdict_expr, ast.Name) and verdict_expr.id in assigned_pairs:
                    pairs += [(f"{_rel(p)}:{call.lineno}", cid, c, v) for v, c in assigned_pairs[verdict_expr.id]]
    return written, pairs


def test_registry_reason_codes_equal_those_the_code_can_write():
    """Both directions: every reason code a CheckResult call can write is registered for its check id (with its verdict
    where the code states both), and every registered code of an in-force id is one the code can write: directly, as a
    DUT problem code (CHK-DUT), as the designed-outcome rewrite of reconcile (NOT_REACHED_BY_DESIGN), through the plant
    validity gate on the gated outcome bounds, or as the rewrite of a FAIL a declared measurement resolution explains
    (BELOW_RESOLUTION, suite.RESOLUTION_CHECKS; added on 2026-11-21)."""
    from bms_core.evidence import suite
    from bms_core.oracle import plant_validity

    written, pairs = _written_reason_codes()
    extra: dict = {suite.DUT_CHECK_ID: set(suite.DUT_REASON_CODES)}
    for by_check in suite.DESIGNED_INCONCLUSIVE.values():
        for cid in by_check:
            extra.setdefault(cid, set()).add("NOT_REACHED_BY_DESIGN")
    for cid in plant_validity.GATED_CHECKS:
        extra.setdefault(cid, set()).update({"PLANT_OUT_OF_VALIDITY", "PLANT_UNVALIDATED"})
    for cid in suite.RESOLUTION_CHECKS:
        extra.setdefault(cid, set()).add("BELOW_RESOLUTION")
    bad = []
    for cid in sorted(IN_FORCE | set(written)):
        registered = set(REGISTRY["checks"].get(cid, {}).get("reason_codes", {}))
        can = written.get(cid, set()) | extra.get(cid, set())
        if registered != can:
            bad.append(f"{cid}: registered but never written {sorted(registered - can)}; written but not registered "
                       f"{sorted(can - registered)}")
    for where, cid, code, verdict in pairs:
        if verdict not in REGISTRY["checks"].get(cid, {}).get("reason_codes", {}).get(code, []):
            bad.append(f"{where}: {cid} {code} {verdict} is not registered")
    assert len(pairs) >= 40, len(pairs)
    assert not bad, bad


def _recorded_checks():
    files = sorted(p for root in (EVIDENCE, REJUDGE, BASELINE) for p in root.rglob("*")
                   if p.suffix in (".json", ".jsonl") and p.is_file())
    for p in files:
        text = _text(p)
        docs = [json.loads(line) for line in text.splitlines() if line.strip()] if p.suffix == ".jsonl" else [json.loads(text)]
        stack = list(docs)
        while stack:
            v = stack.pop()
            if isinstance(v, dict):
                if isinstance(v.get("check_id"), str):
                    yield p, v["check_id"], v.get("reason_code"), v.get("verdict")
                stack.extend(v.values())
            elif isinstance(v, list):
                stack.extend(v)


def test_check_registry_covers_every_recorded_check():
    seen, bad = set(), set()
    for p, cid, code, verdict in _recorded_checks():
        seen.add(cid)
        allowed = REGISTRY["checks"].get(cid, {}).get("reason_codes", {})
        if cid not in IN_FORCE or code not in allowed or verdict not in allowed[code]:
            bad.add(f"{_rel(p)}: {cid} {code} {verdict}")
    assert len(seen) >= 15, sorted(seen)     # 19 distinct ids are recorded at S1
    assert not bad, sorted(bad)[:20]


def test_check_registry_agrees_with_the_constants_of_the_code():
    from bms_core import safety
    from bms_core.evidence import suite
    from bms_core.oracle import applicability, plant_validity, safety_checks
    from bms_core.oracle.checks import FAIL, INCONCLUSIVE, PASS, CheckResult
    from bms_core import settings, tier_b

    reg = REGISTRY["checks"]
    assert set(reg[suite.DUT_CHECK_ID]["reason_codes"]) == set(suite.DUT_REASON_CODES)
    assert reg[settings.CHECK_ID]["reason_codes"] == {settings.REASON_CODE: ["FAIL"]} == {suite.SETTING_REASON_CODE: ["FAIL"]}
    assert reg[applicability.CHECK_ID]["reason_codes"] == {applicability.NOT_APPLICABLE: ["INCONCLUSIVE"]}
    assert safety_checks.CHECK_ID == "CHK-REACTION-BUDGET"
    assert reg["CHK-SCENARIO"]["reason_codes"] == {tier_b.SCENARIO_INVALID: ["INCONCLUSIVE"]}
    for table, verdict in ((suite.DESIGNED_INCONCLUSIVE, "PASS"), (suite.DESIGNED_INCONCLUSIVE_KEPT, None)):
        for expect, by_check in table.items():
            for cid, codes in by_check.items():
                for code in codes:
                    assert "INCONCLUSIVE" in reg[cid]["reason_codes"][code], (expect, cid, code)
                if verdict:
                    assert reg[cid]["reason_codes"]["NOT_REACHED_BY_DESIGN"] == ["PASS"], (expect, cid)
    # the plant validity gate: the codes it writes on the run-level check and on the gated outcome bounds
    for status, code in ((plant_validity.OUTSIDE, "PLANT_OUT_OF_VALIDITY"), (plant_validity.UNVALIDATED, "PLANT_UNVALIDATED"),
                         (plant_validity.UNKNOWN, "PLANT_UNVALIDATED"), (plant_validity.INSIDE, "OK")):
        out = plant_validity.gate_plant_dependent([CheckResult("CHK-OUTCOME-BOUND", "R1", PASS)], {"status": status}, ["R1"])
        for c in out:
            assert c.verdict in reg[c.check_id]["reason_codes"][c.reason_code], (status, c)
        assert out[-1].check_id == "CHK-PLANT-VALIDITY" and out[-1].reason_code == code
    assert set(plant_validity.GATED_CHECKS) == {"CHK-OUTCOME-BOUND"}
    assert (PASS, FAIL, INCONCLUSIVE) == tuple(REGISTRY["verdicts"])
    # the safety layer's rule ids are findings, never checks
    assert REGISTRY["static_rules"]["ids"] == sorted(set(safety.ALL_RULES) | {"SR-14"})
    assert not set(REGISTRY["static_rules"]["ids"]) & set(reg)


# ----------------------------------------------------------------------------------------------- initial state
VECTORS = _json(CONTRACTS / "testvectors" / "initial_state_shapes.json")
NOT_SAME_NUMEL = {"error": "MATLAB:getReshapeDims:notSameNumel"}
# engine/+bms_engine/run_job.m:expand_pack as it stands; the emulation below follows it (S1 runs no MATLAB, so the
# MATLAB reader is checked through its text; the MATLAB test of the vectors comes with the seam, S3)
EXPAND_PACK_M = ["function m = expand_pack(v, ns, np)", "if isscalar(v)", "m = v * ones(ns, np);", "else",
                 "m = reshape(v, ns, np);", "end", "end"]


def _expand_pack(v, ns: int, np_: int):
    """MATLAB expand_pack after jsondecode: a one-element list is a scalar; reshape reads column by column."""
    a = np.asarray(v, dtype=float)
    if a.size == 1:
        return np.full((ns, np_), float(a.ravel()[0])).tolist()
    if a.size != ns * np_:
        return NOT_SAME_NUMEL
    return a.reshape((ns, np_), order="F").tolist()


@lru_cache(maxsize=None)
def _app_functions() -> dict:
    """_as_matrix and _group_socs of app/streamlit_app.py, executed alone (importing the app would run Streamlit)."""
    tree = ast.parse(_text(ROOT / "app" / "streamlit_app.py"))
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("_as_matrix", "_group_socs")]
    assert len(body) == 2
    ns: dict = {}
    exec(compile(ast.Module(body=body, type_ignores=[]), "app/streamlit_app.py", "exec"), ns)   # noqa: S102 - two pure functions
    return ns


def _init_rule(value, ns: int, np_: int, key: str) -> dict:
    """The draft INIT rule of the vectors (``init_rule``), for checking the vectors' decisions."""
    lo, hi = (0.0, 1.0) if key == "initial_soc" else (-1.0, 1.0)

    def num(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)

    if num(value):
        rows, canonical = [[float(value)] * np_ for _ in range(ns)], True
    elif isinstance(value, list) and value and all(num(x) for x in value):
        if len(value) == ns:
            rows, canonical = [[float(x)] * np_ for x in value], False
        else:
            return {"accept": False, "refusal": "flat_list" if len(value) == ns * np_ else "wrong_length"}
    elif isinstance(value, list) and value and all(isinstance(r, list) and r and all(num(x) for x in r) for r in value):
        if len(value) == ns and all(len(r) == np_ for r in value):
            rows, canonical = [[float(x) for x in r] for r in value], True
        elif ns != np_ and len(value) == np_ and all(len(r) == ns for r in value):
            return {"accept": False, "refusal": "transposed"}
        else:
            return {"accept": False, "refusal": "wrong_length"}
    else:
        return {"accept": False, "refusal": "wrong_length"}
    if not all(math.isfinite(x) and lo <= x <= hi for r in rows for x in r):
        return {"accept": False, "refusal": "out_of_range"}
    return {"accept": True, "canonical": canonical, "rows": rows}


def _todays_readers(case: dict) -> dict:
    from bms_core.generator_b import _soc_matrix
    from bms_core.oracle.applicability import _values
    from bms_core.oracle.plant_validity import _cell_rows, group_initial_socs

    ns, np_, v = case["ns"], case["np"], case["value"]
    out = {"expand_pack": _expand_pack(v, ns, np_)}
    if case["key"] == "initial_hysteresis_state":
        ep = out["expand_pack"]
        out["hysteresis_range"] = ("not_reached" if ep == NOT_SAME_NUMEL
                                   else "accepted" if bool(np.all(np.abs(np.asarray(ep)) <= 1)) else "refused")
        return out
    app = _app_functions()
    cr = _cell_rows(v, ns, np_)
    out["cell_rows"] = None if cr is None else np.asarray(cr).tolist()
    out["group_initial_socs"] = [[k, s] for k, s in group_initial_socs({"ns": ns, "np": np_, "initial_soc": v})]
    out["values"] = _values(v)
    out["as_matrix"] = app["_as_matrix"](v, ns, np_)
    if isinstance(v, list) and all(isinstance(x, (int, float)) for x in v):
        out["group_socs"] = app["_group_socs"](v, ns)
        out["soc_matrix"] = _soc_matrix(ns, np_, v)
    return out


def test_the_matlab_reader_of_the_vectors_is_the_one_emulated_here():
    lines = [ln.strip() for ln in _matlab_function(RUN_JOB_M, "expand_pack").splitlines() if ln.strip()]
    assert lines == EXPAND_PACK_M
    text = _text(RUN_JOB_M)
    for applied in ("soc = expand_pack(job.pack.initial_soc, ns, np);",
                    "hyst0 = expand_pack(job.pack.initial_hysteresis_state, ns, np);",
                    'assert(all(abs(hyst0(:)) <= 1), "bms_engine:runJob:hysteresis"'):
        assert applied in text, applied


@pytest.mark.parametrize("case", VECTORS["cases"], ids=[c["id"] for c in VECTORS["cases"]])
def test_initial_state_vectors_match_todays_readers(case):
    assert _todays_readers(case) == case["today"]


@pytest.mark.parametrize("case", VECTORS["cases"], ids=[c["id"] for c in VECTORS["cases"]])
def test_initial_state_vectors_follow_the_init_rule_and_canonical_forms_agree(case):
    init = case["init"]
    assert _init_rule(case["value"], case["ns"], case["np"], case["key"]) == init
    today = case["today"]
    if not init["accept"]:
        assert init["refusal"] == case["form"] or init["refusal"] == "out_of_range"
        return
    rows = init["rows"]
    if init["canonical"]:            # canonical input means the same cells to every reader of today
        assert today["expand_pack"] == rows
        if case["key"] == "initial_soc":
            assert today["cell_rows"] == rows and today["as_matrix"] == rows
            assert today["group_initial_socs"] == [[k + 1, sorted(set(r))] for k, r in enumerate(rows)]
            assert today["values"] == sorted({x for r in rows for x in r})
    else:                            # a per-group list: the Python readers agree, MATLAB needs rows when Np > 1
        assert case["form"] == "per_group"
        assert today["expand_pack"] == (rows if case["np"] == 1 else NOT_SAME_NUMEL)
        if case["key"] == "initial_soc":
            assert today["cell_rows"] == today["as_matrix"] == today["soc_matrix"] == rows


def test_vectors_cover_every_form_and_both_keys():
    forms = {(c["key"], c["form"]) for c in VECTORS["cases"]}
    for form in ("scalar", "rows", "per_group", "wrong_length", "flat_list", "transposed"):
        assert ("initial_soc", form) in forms, form
    assert {c["init"].get("refusal") for c in VECTORS["cases"]} >= {"wrong_length", "flat_list", "transposed", "out_of_range"}
    assert {c["key"] for c in VECTORS["cases"]} == {"initial_soc", "initial_hysteresis_state"}


def test_recorded_and_committed_initial_states_are_canonical():
    """All committed Tier B scenarios (the 12 of scenarios/ and the 11 of GENERATED_B_S5), the baseline extras and every
    re-judge and baseline job use a scalar or Ns rows of Np; in the evidence snapshot the one exception is the
    capability-check run K1-T-4S2P-SOCLIST (gap G15)."""
    def non_canonical(pack: dict) -> list[str]:
        out = []
        for key in ("initial_soc", "initial_hysteresis_state"):
            if key in pack and not _init_rule(pack[key], int(pack["ns"]), int(pack["np"]), key).get("canonical"):
                out.append(key)
        return out

    bad = [f"{_rel(f)}: {k}" for f, job in _built_jobs() for k in non_canonical(job["pack"])]
    bad += [f"{_rel(f)}: {k}" for f in _job_files(REJUDGE) + _job_files(BASELINE) for k in non_canonical(_json(f)["pack"])]
    assert not bad, bad
    evidence = sorted(_rel(f.parent) for f in _job_files(EVIDENCE) if non_canonical(_json(f)["pack"]))
    assert evidence == ["evidence/2026-11-06/capability_check/_capcheck_k1/K1-T-4S2P-SOCLIST"]


# ----------------------------------------------------------------------------------------------- plant port
def _assignin_names(fn_text: str, call: str) -> set[str]:
    """Variable names a MATLAB function sets with ``call(<target>, "name", ...)`` or ``call(<target>, sprintf("...", k|n)``;
    %d (the series group) becomes <k>, %s takes every value of the function's ``for n = [...]`` / ``names = [...]``."""
    loops = set()
    for lst in re.findall(r'(?:for n =|names =) \[([^\]]*)\]', fn_text):
        loops |= set(re.findall(r'"([a-z]+)"', lst))
    out = set(re.findall(rf'{call}\(\w+, "([A-Za-z0-9_]+)"', fn_text))
    for pat in re.findall(rf'{call}\(\w+, sprintf\("([A-Za-z0-9_%]+)"', fn_text):
        if "%s" in pat:
            out |= {pat.replace("%s", n) for n in loops}
        else:
            out.add(pat.replace("%d", "<k>"))
    return out


def test_plant_port_reserved_names_equal_todays_loop_and_pack_variables():
    names = _yaml(CONTRACTS / "plant_port" / "1.0" / "reserved_names.yaml")
    defaults = _assignin_names(_matlab_function(BUILD_HARNESS_M, "assign_defaults"), "assignin")
    overrides = _assignin_names(_matlab_function(RUN_JOB_M, "run_job"), "sv")
    # a variable only the harness of a DUT with the command entry has: its default is set where that harness is built
    conditional = {v for group in names["conditional_variables"].values() for v in group}
    assert conditional == _assignin_names(_matlab_function(BUILD_HARNESS_M, "build_model"), "assignin") == {"dut_commands_ts"}
    assert not conditional & defaults and all(v.startswith(tuple(names["reserved_prefixes"])) for v in conditional)
    assert defaults | conditional == overrides, sorted((defaults | conditional) ^ overrides)   # every default is set per job, and nothing else
    ref = names["reference_plugin_variables"]
    pack = set(ref["names"]) | set(ref["per_group"])
    loop = {v for group in names["loop_variables"].values() for v in group}
    assert defaults - pack == loop, sorted((defaults - pack) ^ loop)
    assert pack <= defaults
    assert not any(v.startswith(tuple(names["reserved_prefixes"])) for v in pack)
    logged = set(re.findall(r'log_signal\(model, [^;]*?"(log_[a-z_]+)"', _text(BUILD_HARNESS_M)))
    logged |= {f"log_{n}" for n in ("vmax", "vmin", "i", "temp")} if 'sprintf("log_%s", n)' in _text(BUILD_HARNESS_M) else set()
    assert logged == set(names["logged_signals"]) == set(re.findall(r'out\.get\("(log_[a-z_]+)"\)', _text(RUN_JOB_M)))


# ----------------------------------------------------------------------------------------------- scenarios (C04)
SCENARIO_SCHEMA = "scenario/1/scenario.schema.json"


@lru_cache(maxsize=None)
def _scenario_files() -> tuple[Path, ...]:
    """Every committed scenario file: scenarios/**/*.yaml, the baseline's extra scenarios and the set generated on S5
    that the baseline's suite 1 ran (GENERATED_B_S5)."""
    return tuple(sorted((ROOT / "scenarios").rglob("*.yaml")) + sorted((BASELINE / "scenarios").glob("*.yaml"))
                 + sorted(GENERATED_B_S5.rglob("*.yaml")))


def _sub_errors(root_rel: str, ref: str, instance) -> list[str]:
    """Errors of ``instance`` against ``#/$defs/<ref>`` of a contract schema."""
    schema = _json(CONTRACTS / root_rel)
    sub = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": f"#/$defs/{ref}"}
    return [f"{'/'.join(str(x) for x in e.absolute_path) or '<root>'}: {e.message[:160]}"
            for e in jsonschema.validators.validator_for(sub)(sub).iter_errors(instance)]


def test_every_committed_scenario_follows_scenario_1():
    files = _scenario_files()
    assert any(f.is_relative_to(ROOT / "scenarios") for f in files) and any(f.is_relative_to(BASELINE) for f in files)
    bad = {_rel(f): errs for f in files if (errs := _errors(SCENARIO_SCHEMA, _yaml(f)))}
    assert not bad, dict(list(bad.items())[:5])


def test_scenario_open_sections_use_only_documented_keys():
    """generator: the keys of scenario/1; pack and stimulus (Tier B): the keys of job/1 (C06, C07, C08)."""
    scenario_schema, job_schema = _json(CONTRACTS / SCENARIO_SCHEMA), _json(CONTRACTS / "job" / "1" / "job.schema.json")
    generator = scenario_schema["$defs"]["generator"]
    bad = []
    for f in _scenario_files():
        d = _yaml(f)
        bad += [f"{_rel(f)}: generator{k}" for k in _undocumented(d.get("generator") or {}, generator, scenario_schema)]
        for section in ("pack", "stimulus"):
            keys = _undocumented(d.get(section) or {}, {"$ref": f"#/$defs/{section}"}, job_schema)
            bad += [f"{_rel(f)}: {section}{k}" for k in keys]
    assert not bad, bad[:10]


def test_every_scenario_loads_and_its_record_keeps_the_evidence_key():
    """The reader loads every file; the record as save() would write it (to_dict) validates too and reads back to the
    same SHA-256 (the evidence key does not depend on the file's layout or on defaults written out)."""
    from bms_core.scenarios import ScenarioSpec

    bad = []
    for f in _scenario_files():
        spec = ScenarioSpec.load(f)
        record = json.loads(json.dumps(spec.to_dict()))
        if _errors(SCENARIO_SCHEMA, record):
            bad.append(f"{_rel(f)}: to_dict() breaks the schema: {_errors(SCENARIO_SCHEMA, record)[:2]}")
        if ScenarioSpec.from_dict(record).sha256() != spec.sha256():
            bad.append(f"{_rel(f)}: the evidence key moves through to_dict/from_dict")
    assert not bad, bad[:10]


def test_scenario_schema_lists_equal_the_code():
    from bms_core import scenarios
    from bms_core.evidence.suite import DESIGNED_INCONCLUSIVE, DESIGNED_INCONCLUSIVE_KEPT

    schema = _json(CONTRACTS / SCENARIO_SCHEMA)
    assert schema["$defs"]["signal"]["enum"] == list(scenarios.SIGNALS) == list(scenarios.NOMINAL)
    realise = _text(ROOT / "bms_core" / "scenarios.py").split("def realise_tier_a", 1)[1].split("\ndef ", 1)[0]
    fault_types = set(schema["$defs"]["fault"]["properties"]["type"]["enum"])
    assert fault_types == set(re.findall(r'f\.type == "(\w+)"', realise))
    expect = schema["properties"]["expect"]["enum"]
    assert set(DESIGNED_INCONCLUSIVE) | set(DESIGNED_INCONCLUSIVE_KEPT) <= set(expect)
    readme = _text(CONTRACTS / "scenario" / "1" / "README.md")
    assert set(re.findall(r"(?m)^\| `([a-z_]+)` \| (?:none|[A-Z])", readme)) == set(expect)
    fault_fields = {k for k in scenarios.Fault.__dataclass_fields__}
    assert fault_fields == set(schema["$defs"]["fault"]["properties"])
    assert {k for k in scenarios.Segment.__dataclass_fields__} == set(schema["$defs"]["segment"]["properties"])
    assert {k for k in scenarios.ScenarioSpec.__dataclass_fields__} == set(schema["properties"])


# ----------------------------------------------------------------------------------------------- plant files (C03)
PLANT_SCHEMA = "plant_file/1/plant_file.schema.json"
PLANT_DIR = ROOT / "engine" / "plant"
STAGE_FILES = tuple(sorted(PLANT_DIR.glob("m50t_s[0-9]*.json")))


def test_the_plant_folder_holds_the_documented_files():
    names = {p.name for p in PLANT_DIR.glob("*.json")}
    assert names == {f"m50t_s{k}.json" for k in range(1, 8)} | {"m50t_spread.json", "shipped_stage.json"}
    assert "m50t_s0.json" not in names            # S0 is built into m50t_cell_params and never shipped


def test_plant_files_follow_plant_file_1():
    bad = {p.name: errs for p in STAGE_FILES if (errs := _errors(PLANT_SCHEMA, _json(p)))}
    for name, ref in (("m50t_spread.json", "spread"), ("shipped_stage.json", "shipped_stage")):
        errs = _sub_errors(PLANT_SCHEMA, ref, _json(PLANT_DIR / name))
        if errs:
            bad[name] = errs
    assert not bad, bad


def test_plant_tables_agree_with_their_breakpoints():
    """What the MATLAB reader asserts and the schema cannot state: table sizes and the RC and hysteresis rules."""
    for p in STAGE_FILES:
        d = _json(p)
        n, m, n_rc = len(d["soc_bp"]), len(d["temp_bp_k"]), d["n_rc"]
        assert d["stage"] == p.stem.split("_")[1].upper(), p.name
        for key in ("ocv_v", "r0_ohm"):
            assert len(d[key]) == n and all(len(row) == m for row in d[key]), (p.name, key)
        for key in ("r_rc_ohm", "tau_rc_s"):
            assert len(d[key]) == n_rc and all(len(row) == n and min(row) > 0 for row in d[key]), (p.name, key)
        assert d["has_rc"] == (n_rc >= 1), p.name
        if n_rc >= 1:
            assert (d["r1_ohm"], d["tau1_s"]) == (d["r_rc_ohm"][0], d["tau_rc_s"][0]), p.name
        assert d["soc_bp"] == sorted(d["soc_bp"]) and d["temp_bp_k"] == sorted(d["temp_bp_k"]), p.name
        assert d["validity"]["empty"] == (d["validity"]["map"] == []), p.name
        hy = d.get("hysteresis") or {}
        for key in ("max_v", "instantaneous_v", "rate"):
            v = hy.get(key, 0)
            assert isinstance(v, (int, float)) or len(v) == n, (p.name, key)
    shipped = _json(PLANT_DIR / "shipped_stage.json")["stage"]
    assert (PLANT_DIR / f"m50t_{shipped.lower()}.json").is_file()


def test_the_python_reader_loads_every_stage():
    from bms_core.generator_b import available_stages, default_stage, load_spread, load_stage_plant, shipped_stage

    stages = [p.stem.split("_")[1].upper() for p in STAGE_FILES]
    assert available_stages() == ["S0", *stages]
    for s in stages:
        plant = load_stage_plant(s)
        d = _json(PLANT_DIR / f"m50t_{s.lower()}.json")
        assert (plant.stage, plant.capacity_ah, plant.n_rc) == (s, d["capacity_ah"], d["n_rc"])
        assert plant.validity == d["validity"]
    assert default_stage() == shipped_stage()["stage"] == _json(PLANT_DIR / "shipped_stage.json")["stage"]
    assert load_spread()["capacity_pct_std"] == _json(PLANT_DIR / "m50t_spread.json")["capacity_pct_std"]


# ----------------------------------------------------------------------------------------------- module map
MODULES = _yaml(CONTRACTS / "modules.yaml")


def _files_under(base: str) -> list[str]:
    d = ROOT / base
    if d.is_file():
        return [base]
    return [p.relative_to(ROOT).as_posix() for p in d.rglob("*") if p.is_file() and "__pycache__" not in p.parts] if d.is_dir() else []


def _matches(pattern: str) -> list[str]:
    if not any(c in pattern for c in "*?["):
        return _files_under(pattern.rstrip("/"))
    base = pattern.split("*")[0].split("?")[0].rsplit("/", 1)[0]
    return [f for f in _files_under(base) if fnmatch.fnmatchcase(f, pattern)]


def test_module_map_paths_and_names_exist():
    bad = []
    for pattern in MODULES["files"]:
        if not _matches(pattern):
            bad.append(f"files: {pattern} matches no file")
    for pattern in MODULES["planned_files"]:
        if _matches(pattern):
            bad.append(f"planned_files: {pattern} exists, so it belongs in files")
    for rel, per_module in MODULES["names"].items():
        defined = _top_level_names(ROOT / rel)
        for module, names in per_module.items():
            bad += [f"names: {rel}: {n} ({module}) is not defined" for n in names if n not in defined]
    for s in MODULES["split"]:
        rel, name = s["name"].split(":")
        if name not in _top_level_names(ROOT / rel):
            bad.append(f"split: {s['name']} is not defined")
    for mid, mod in MODULES["modules"].items():
        for entry in (mod.get("today") or []) + (mod.get("tested_against_vectors") or []):
            head, _, tail = str(entry).partition(": ")
            path = head.split(" (")[0].strip()
            if path.startswith("the ") or " " in path or "," in path:
                continue                                  # free text, for example "the DUT names of ..."
            if not _matches(path):
                bad.append(f"{mid}: {path} does not exist")
                continue
            if tail.startswith("the ") or not tail:
                continue
            if path.endswith(".py"):
                defined = _top_level_names(ROOT / path)
                bad += [f"{mid}: {path}: {n} is not defined" for n in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", tail.split(" (")[0])
                        if n not in defined]
            elif path.endswith(".m"):
                text = _text(ROOT / path)
                n_lines = text.count("\n") + 1
                bad += [f"{mid}: {path}: no function {f}" for f in re.findall(r"\b([a-z]+(?:_[a-z0-9]+)+)\b", tail)
                        if not re.search(rf"(?m)^function [^\n]*\b{f}\(", text)]
                bad += [f"{mid}: {path}: line {b} beyond the file" for a, b in re.findall(r"l\.(\d+)(?:-(\d+))?", tail)
                        if int(b or a) > n_lines]
    for owner, paths in MODULES["other_paths"].items():
        for entry in paths if isinstance(paths, list) else []:
            path = str(entry).split(" (")[0].strip()
            if not _matches(path):
                bad.append(f"other_paths.{owner}: {path} does not exist")
    ids = [d["id"] for d in MODULES["debt"]]
    assert sorted(ids) == [f"DEBT-{k:02d}" for k in range(1, 21)], ids
    for d in MODULES["debt"]:
        f = (d.get("match") or {}).get("file") or d.get("file")
        if f and not (ROOT / f).is_file():
            bad.append(f"{d['id']}: {f} does not exist")
    layered = {m for mods in MODULES["layers"].values() for m in mods}
    assert set(MODULES["modules"]) == layered | set(MODULES["outside_python"])
    assert not bad, bad
