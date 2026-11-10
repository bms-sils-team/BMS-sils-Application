"""The closed-loop baseline fixture (tests/fixtures/closed_loop_baseline) and its comparator
(tools/regression/compare_closed_loop.py), the reference and the tool of gate G-CL (docs/architecture_modules.md,
section 8; decision ARCH-03).

What is pinned here, without MATLAB:

* the fixture holds exactly the files of its MANIFEST.tsv, with the stored size and SHA-256 of each, byte copies equal
  to their originals, and no machine path; git ignores none of its files (the root .gitignore ignores runs/);
* the placeholder rule is deterministic and only replaces path roots and host names;
* the tool finds the fixture identical to itself and judges every stored folder again to its recorded checks;
* every must-match rule of G-CL reports its difference with exit 1 and names the file and the field: signals.csv,
  plant.csv and job.json bytes, a missing file, the evidence key, a top-level key on one side only, the verdict, a
  check field, plant_envelope, designed_outcome_met, applicability, the suite results (counts, traceability, checks),
  a candidate that judges otherwise (--rejudge) and a missing run; a run folder that holds another scenario under the
  same run id is never paired; listed-only fields (engine facts, times, paths, host) never fail;
* wrong inputs exit 2;
* ``--freeze`` rebuilds the stored bytes from a recording laid out as the 2026-11-10 one.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "regression" / "compare_closed_loop.py"
FIXTURE = ROOT / "tests" / "fixtures" / "closed_loop_baseline"
COLUMNS = ["path", "bytes", "sha256", "original_path", "original_bytes", "original_sha256", "rule"]
RUN_FILES = ("signals.csv", "plant.csv", "job.json", "result.json", "run_record.json")
PLACEHOLDERS = {"<repo>", "<out>", "<tmp>", "<home>", "<programfiles>", "<programfiles-x86>", "<host>"}
# fake machine roots for the round trip (JSON text: a backslash is written twice)
FAKE = {"<repo>": "D:\\\\fake\\\\repo", "<out>": "D:\\\\fake\\\\out",
        "<tmp>": "C:\\\\Users\\\\someone\\\\AppData\\\\Local\\\\Temp", "<home>": "C:\\\\Users\\\\someone",
        "<programfiles-x86>": "C:\\\\Program Files (x86)", "<programfiles>": "C:\\\\Program Files"}
FAKE_ROOTS = {"<repo>": "D:\\fake\\repo", "<out>": "D:\\fake\\out"}


def _load_tool():
    spec = importlib.util.spec_from_file_location("compare_closed_loop", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ccl = _load_tool()


def _manifest() -> list[dict]:
    lines = (FIXTURE / "MANIFEST.tsv").read_bytes().decode("utf-8").split("\n")
    assert lines[0].split("\t") == COLUMNS
    assert lines[-1] == "", "MANIFEST.tsv ends with a newline"
    return [dict(zip(COLUMNS, line.split("\t"))) for line in lines[1:-1]]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _run(argv: list, tmp_path: Path, name: str = "report.json") -> tuple[int, dict]:
    out = tmp_path / name
    code = ccl.main([*map(str, argv), "--json", str(out)])
    return code, json.loads(out.read_text(encoding="utf-8"))


def _expand(text: str) -> str:
    """Stored JSON text with its placeholders turned back into fake machine paths."""
    text = text.replace('"host": "<host>"', '"host": "SOMEHOST"')
    for ph, root in FAKE.items():
        text = text.replace(ph, root)
    return text


# ----------------------------------------------------------------------------- the fixture itself
def test_manifest_lists_every_data_file_and_its_hashes_hold():
    rows = _manifest()
    assert [r["path"] for r in rows] == sorted(r["path"] for r in rows)
    listed = {r["path"] for r in rows}
    on_disk = {p.relative_to(FIXTURE).as_posix() for p in FIXTURE.rglob("*") if p.is_file()}
    assert on_disk == listed | {"README.md", ".gitattributes", ".gitignore", "MANIFEST.tsv"}
    for r in rows:
        data = (FIXTURE / r["path"]).read_bytes()
        assert (len(data), _sha(data)) == (int(r["bytes"]), r["sha256"]), r["path"]
        assert re.fullmatch(r"[0-9a-f]{64}", r["original_sha256"]), r["path"]
        if r["rule"] == "byte-copy":
            assert (r["original_bytes"], r["original_sha256"]) == (r["bytes"], r["sha256"]), r["path"]
        else:
            assert r["rule"] == "paths-replaced" and r["path"].endswith(("result.json", "run_record.json")), r["path"]
            assert r["original_sha256"] != r["sha256"], r["path"]
        mapped = r["original_path"].replace("closed_loop/", "", 1).replace("scenarios_extra/", "scenarios/", 1)
        assert mapped == r["path"]
    # 24 run folders of five files each, 2 suite results, 9 extra scenarios; no coverage, no MATLAB log
    runs = sorted({r["path"].rsplit("/", 1)[0] for r in rows if r["path"].endswith("run_record.json")})
    assert len(runs) == 24
    assert Counter(p.split("/", 1)[0] for p in runs) == {"suite1": 14, "suite2": 9, "runb": 1}
    for folder in runs:
        files = {r["path"] for r in rows if r["path"].rsplit("/", 1)[0] == folder}
        assert files == {f"{folder}/{n}" for n in RUN_FILES}
    assert {r["path"] for r in rows if r["path"].endswith("suite_result.json")} == {"suite1/suite_result.json",
                                                                                      "suite2/suite_result.json"}
    assert len([r for r in rows if r["path"].startswith("scenarios/")]) == 9
    assert sum(r["rule"] == "paths-replaced" for r in rows) == 48 and len(rows) == 131
    assert not any("coverage" in r["path"] or r["path"].endswith(".log") for r in rows)
    # the bytes stay as stored: git never converts line endings in this folder; the logs are CRLF as recorded
    assert (FIXTURE / ".gitattributes").read_bytes() == b"* -text\n"
    # the root .gitignore ignores every runs/ folder; this one keeps suite1/runs/ and suite2/runs/ in a commit
    assert (FIXTURE / ".gitignore").read_bytes() == ccl.GITIGNORE.encode("ascii")
    assert (FIXTURE / ".gitignore").read_bytes().splitlines()[-1] == b"!runs/"
    assert b"\r\n" in (FIXTURE / "runb" / "RUN-20261110-0001" / "signals.csv").read_bytes()
    readme = (FIXTURE / "README.md").read_text(encoding="utf-8")
    assert "## 한국어 요약" in readme and "f43646a" in readme
    # the tool's own check agrees
    _, problems = ccl.check_manifest(FIXTURE)
    assert problems == []


def test_fixture_holds_no_machine_path():
    drive = re.compile(r"(?i)[a-z]:(?:\\\\|\\|/(?!/))")
    for r in _manifest():
        text = (FIXTURE / r["path"]).read_bytes().decode("utf-8")
        assert not drive.search(text), (r["path"], drive.search(text))
        assert not re.search(r"(?i)[\\/]Users[\\/]|AppData", text), r["path"]
        if r["rule"] == "paths-replaced":
            assert set(re.findall(r'"host": "([^"]*)"', text)) <= {"<host>"}, r["path"]
            found = set(re.findall(r"<[a-z][a-z0-9-]*>", text))
            assert found <= PLACEHOLDERS, (r["path"], found - PLACEHOLDERS)
            assert "<repo>" in found, r["path"]
            json.loads(text)


def _git_tree() -> str:
    """The reason to skip the git check, or "" when ROOT is the top of a git working tree and git runs."""
    if shutil.which("git") is None:
        return "git is not on PATH"
    top = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"], capture_output=True)
    if top.returncode != 0 or Path(top.stdout.decode("utf-8", "replace").strip()) != ROOT:
        return "this folder is not the top of a git working tree (an exported copy)"
    return ""


def test_git_ignores_no_fixture_file():
    """The root .gitignore ignores every folder named runs/ (run outputs). Without the fixture's own .gitignore
    (`!runs/`) git would leave suite1/runs/ and suite2/runs/ (115 of the 135 files, 23 of the 24 runs) out of a commit
    without a message, and every fresh clone would lack them. `git check-ignore --no-index` judges by the ignore rules
    alone, so the check holds before and after the files are committed."""
    files = sorted(p.relative_to(ROOT).as_posix() for p in FIXTURE.rglob("*") if p.is_file())
    assert len(files) == 135
    why = _git_tree()
    if why:
        pytest.skip(why)
    res = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "--no-index", "--stdin", "-z"],
                         input=("\0".join(files) + "\0").encode("utf-8"), capture_output=True)
    ignored = [p for p in res.stdout.decode("utf-8", "replace").split("\0") if p]
    assert res.returncode == 1 and not ignored, (res.returncode, ignored[:5], res.stderr.decode("utf-8", "replace"))


# ----------------------------------------------------------------------------- the placeholder rule
def test_placeholder_rule_replaces_only_path_roots_and_the_host_name():
    text = ('{"a": "C:\\\\Work\\\\tree\\\\engine\\\\plant\\\\m50t_s3.json", "b": "c:/work/tree/dut/x.c", '
            '"c": "C:\\\\Work\\\\tree2\\\\other", "d": "/W4 /FIC:\\\\Work\\\\tree\\\\dut\\\\h.h /LD", '
            '"e": "C:\\\\Users\\\\Some One\\\\AppData\\\\Local\\\\Temp\\\\b_1\\\\x.dll", '
            '"f": "C:/Users/someone/.matlab", '
            '"g": "vswhere: C:\\\\Program Files\\\\MSVC", "h": "D:/Program Files (x86)/Kits", '
            '"i": "https://doi.org/10.5281/zenodo.7235858", "env": {"host": "MYLAPTOP"}, '
            '"j": "file:C:\\\\Work\\\\tree"}')
    roots = {"<repo>": "C:\\Work\\tree"}
    want = ('{"a": "<repo>\\\\engine\\\\plant\\\\m50t_s3.json", "b": "<repo>/dut/x.c", '
            '"c": "C:\\\\Work\\\\tree2\\\\other", "d": "/W4 /FI<repo>\\\\dut\\\\h.h /LD", '
            '"e": "<tmp>\\\\b_1\\\\x.dll", "f": "<home>/.matlab", '
            '"g": "vswhere: <programfiles>\\\\MSVC", "h": "<programfiles-x86>/Kits", '
            '"i": "https://doi.org/10.5281/zenodo.7235858", "env": {"host": "<host>"}, "j": "file:<repo>"}')
    got = ccl.sanitise_text(text, roots)
    assert got == want
    assert ccl.sanitise_text(got, roots) == got                      # applying it twice changes nothing
    assert json.loads(got)["c"] == "C:\\Work\\tree2\\other"          # a sibling folder is not the root
    left = ccl.residual_paths(got)                                   # what the freeze would refuse
    assert len(left) == 1 and "tree2" in left[0]
    assert len(ccl.residual_paths(text)) == 11                       # 9 drive paths, 2 user folders; not the URL


def test_stored_json_is_exactly_the_rule_applied_to_its_paths():
    """Turning the placeholders back into any machine paths and applying the rule again gives the stored bytes."""
    rows = [r for r in _manifest() if r["rule"] == "paths-replaced"]
    assert len(rows) == 48
    for r in rows:
        stored = (FIXTURE / r["path"]).read_bytes().decode("utf-8")
        original_like = _expand(stored)
        assert ccl.residual_paths(original_like), r["path"]
        assert ccl.sanitise_text(original_like, FAKE_ROOTS) == stored, r["path"]


# ----------------------------------------------------------------------------- comparing
def test_the_fixture_matches_itself(tmp_path, capsys):
    code, rep = _run(["--candidate", FIXTURE, "--all"], tmp_path)
    assert code == 0
    assert rep["schema"] == "bms-sils/compare-closed-loop/1"
    assert rep["summary"]["runs_compared"] == 24 == rep["summary"]["runs_matching"]
    assert (rep["missing"], rep["no_baseline"], rep["unmatched_suites"]) == ([], [], [])
    assert [(s["group"], s["identical"], s["traceability_same"]) for s in rep["suites"]] == [("suite1", True, True),
                                                                                         ("suite2", True, True)]
    assert all(r["info"] == [] and r["mismatches"] == [] for r in rep["runs"])
    assert all(f["identical"] for r in rep["runs"] for f in r["files"].values())
    # the pack identity of both sides: today's built-in pack library
    assert {r["pack"]["baseline"]["library"] for r in rep["runs"]} == {"bms_pack_4p_rc2h", "bms_pack_2p_rc2h"}
    assert all(r["pack"]["baseline"] == r["pack"]["candidate"] and r["pack"]["candidate"]["source"] == "built-in"
               for r in rep["runs"])
    # a run-b candidate goes to the run-b baseline run, not to suite1's run of the same scenario
    runb = [r for r in rep["runs"] if r["group"] == "runb"]
    assert len(runb) == 1 and runb[0]["candidate"].endswith("RUN-20261110-0001")
    assert "24 of 24 compared runs match" in capsys.readouterr().out


def test_every_stored_run_judges_again_to_its_recorded_checks(tmp_path):
    code, rep = _run(["--rejudge"], tmp_path)
    assert code == 0
    rj = rep["rejudge"]
    assert len(rj["runs"]) == 24
    assert all(r["same_as_recorded"] and r["reqset_sha256_same"] for r in rj["runs"])
    assert {r["recorded_verdict"] for r in rj["runs"]} == {"PASS", "INCONCLUSIVE"}
    assert [(s["group"], s["traceability_same"], s["counts_same"]) for s in rj["suites"]] == [("suite1", True, True),
                                                                                          ("suite2", True, True)]
    assert rep["summary"]["rejudge_differences"] == 0


def test_an_edited_signals_value_is_a_mismatch(tmp_path, capsys):
    run = tmp_path / "RUN-X"
    shutil.copytree(FIXTURE / "runb" / "RUN-20261110-0001", run)
    lines = (run / "signals.csv").read_bytes().split(b"\r\n")
    assert lines[0].split(b",")[1] == b"max_group_voltage_v"
    cells = lines[3].split(b",")
    cells[1] = repr(float(cells[1]) + 0.001).encode()
    lines[3] = b",".join(cells)
    (run / "signals.csv").write_bytes(b"\r\n".join(lines))
    code, rep = _run(["--candidate", run], tmp_path)
    assert code == 1
    [r] = rep["runs"]
    assert not r["match"] and r["files"]["signals.csv"]["identical"] is False
    assert r["files"]["plant.csv"]["identical"] and r["files"]["job.json"]["identical"]
    [mm] = r["mismatches"]
    cols = mm["detail"]["differing_columns"]
    assert list(cols) == ["max_group_voltage_v"]
    assert cols["max_group_voltage_v"]["first_differing_row"] == 3
    assert cols["max_group_voltage_v"]["max_abs_diff"] == pytest.approx(0.001, rel=1e-6)
    out = capsys.readouterr().out
    assert "MISMATCH" in out and "max_group_voltage_v" in out


def test_an_edited_verdict_or_check_field_is_a_mismatch(tmp_path):
    src = FIXTURE / "suite1" / "runs" / "RUN-20261110-0006"
    rec = json.loads((src / "run_record.json").read_text(encoding="utf-8"))
    assert rec["scenario"]["id"] == "SCN-CL-OCC-STEP-01" and rec["results"]["verdict"] == "PASS"
    verdict = tmp_path / "verdict" / "RUN-X"
    shutil.copytree(src, verdict)
    edited = json.loads(json.dumps(rec))
    edited["results"]["verdict"] = "FAIL"
    (verdict / "run_record.json").write_text(json.dumps(edited, indent=2), encoding="utf-8")
    code, rep = _run(["--candidate", verdict], tmp_path, "verdict.json")
    assert code == 1
    [r] = rep["runs"]
    assert [(m["path"], m["base"], m["new"]) for m in r["mismatches"]] == [("results.verdict", "PASS", "FAIL")]
    # one field of one check
    check = tmp_path / "check" / "RUN-X"
    shutil.copytree(src, check)
    edited = json.loads(json.dumps(rec))
    c0 = edited["results"]["checks"][0]
    c0["reason"] = c0["reason"] + " (edited)"
    (check / "run_record.json").write_text(json.dumps(edited, indent=2), encoding="utf-8")
    code, rep = _run(["--candidate", check], tmp_path, "check.json")
    assert code == 1
    [r] = rep["runs"]
    [m] = r["mismatches"]
    assert (m["path"], m["check"]) == ("results.checks[].reason", f"{c0['check_id']} {c0['req_id']}")


def test_a_missing_run_is_reported(tmp_path, capsys):
    suite = tmp_path / "suite2"
    shutil.copytree(FIXTURE / "suite2", suite)
    shutil.rmtree(suite / "runs" / "RUN-20261110-0019")
    code, rep = _run(["--candidate", suite, "--repo-root", tmp_path], tmp_path)
    assert code == 1
    assert rep["summary"]["runs_matching"] == 8 == rep["summary"]["runs_compared"]
    [miss] = rep["missing"]
    assert (miss["group"], miss["scenario_id"]) == ("suite2", "SCN-FS-CL-TEMPNAN")
    assert "folder was not found" in miss["why"]
    assert "MISSING" in capsys.readouterr().out
    # --all: every baseline run needs a candidate (here the run-b run has none)
    code, rep = _run(["--candidate", FIXTURE / "suite1", "--candidate", FIXTURE / "suite2", "--all"], tmp_path,
                     "all.json")
    assert code == 1
    assert [(m["group"], m["scenario_id"]) for m in rep["missing"]] == [("runb", "SCN-COV-CL-301")]
    assert rep["summary"]["runs_matching"] == 23


# ----------------------------------------------------------------------------- every must-match rule of G-CL
R1, R6, R18, R20 = ("suite1/runs/RUN-20261110-0001", "suite1/runs/RUN-20261110-0006", "suite2/runs/RUN-20261110-0018",
                    "suite2/runs/RUN-20261110-0020")
RB1 = "runb/RUN-20261110-0001"


def _edit_csv(path: Path, row: int, col: str, delta: float) -> None:
    """Change one numeric cell (row 1 = the first data row), keeping the CRLF line ends."""
    lines = path.read_bytes().split(b"\r\n")
    ci = lines[0].split(b",").index(col.encode())
    cells = lines[row].split(b",")
    cells[ci] = repr(float(cells[ci]) + delta).encode()
    lines[row] = b",".join(cells)
    path.write_bytes(b"\r\n".join(lines))


def _edit_json(path: Path, fn) -> None:
    raw = path.read_bytes()
    obj = json.loads(raw.decode("utf-8"))
    fn(obj)
    text = json.dumps(obj, indent=2, ensure_ascii=False)
    path.write_bytes((text.replace("\n", "\r\n") if b"\r\n" in raw else text).encode("utf-8"))


def _set(key: str, value):
    def fn(obj):
        *parents, last = key.split(".")
        for k in parents:
            obj = obj[k]
        obj[last] = value
    return fn


def _replace(name: str, old: bytes, new: bytes):
    def edit(run: Path):
        data = (run / name).read_bytes()
        assert data.count(old) == 1, (name, old)
        (run / name).write_bytes(data.replace(old, new))
    return edit


# (run folder, edit of the candidate copy, the file and the path the mismatch must name)
MUST_MATCH = {
    "plant.csv value": (R20, lambda run: _edit_csv(run / "plant.csv", 40, "v_group_2", 1e-6), "plant.csv", "v_group_2"),
    "job.json bytes": (RB1, _replace("job.json", b'"ns": 3,', b'"ns":  3,'), "job.json", None),
    "scenario.sha256": (R1, lambda run: _edit_json(run / "run_record.json", _set("scenario.sha256", "0" * 64)),
                        "run_record.json", "scenario.sha256"),
    "top-level key on one side": (R6, lambda run: _edit_json(run / "run_record.json", _set("pack", {"plugin": "x"})),
                                  "run_record.json", "pack"),
    "results.plant_envelope": (R18, lambda run: _edit_json(run / "run_record.json",
                                                           _set("results.plant_envelope.status", "inside")),
                               "run_record.json", "results.plant_envelope.status"),
    "results.designed_outcome_met": (R18, lambda run: _edit_json(run / "run_record.json",
                                                                 _set("results.designed_outcome_met", True)),
                                     "run_record.json", "results.designed_outcome_met"),
    "results.applicability": (R18, lambda run: _edit_json(run / "run_record.json",
                                                          _set("results.applicability.conditions.ns", 4)),
                              "run_record.json", "results.applicability.conditions.ns"),
    "a file missing": (R6, lambda run: (run / "plant.csv").unlink(), "plant.csv", None),
}


@pytest.mark.parametrize("case", sorted(MUST_MATCH))
def test_every_must_match_rule_reports_its_difference(case, tmp_path):
    """Design section 8, G-CL: plant.csv and job.json byte-identical, the evidence key, the top-level key set and the
    whole results block (plant_envelope, designed_outcome_met, applicability) must match; each edit is exit 1 and
    names the file and the field."""
    rel, edit, what, path = MUST_MATCH[case]
    run = tmp_path / "cand" / "RUN-X"
    shutil.copytree(FIXTURE / rel, run)
    edit(run)
    code, rep = _run(["--candidate", run], tmp_path)
    assert code == 1, rep["summary"]
    [r] = rep["runs"]
    assert not r["match"] and r["baseline"] == rel
    named = [m for m in r["mismatches"] if m["what"] == what]
    assert len(named) == len(r["mismatches"]) == 1, r["mismatches"]
    [m] = named
    if what.endswith(".csv") and path:
        assert list(m["detail"]["differing_columns"]) == [path]
        assert m["detail"]["differing_columns"][path]["first_differing_row"] == 40
    elif what == "job.json":
        assert m["kind"] == "bytes differ" and "values are equal" in m["detail"]["note"]
    elif path is None:
        assert m["kind"] == "missing in the candidate folder"
    else:
        assert m["path"] == path, m
    assert r["info"] == []


def test_the_applicability_rule_text_is_listed_only(tmp_path):
    """The rule text of the applicability block is descriptive (bms_core.oracle.applicability.RULE); its wording changed
    with schema 1.1 (b6c25e8) while every decision stayed the same, and gate G-CL of 2026-11-11 found it as the only
    difference of all 24 baseline runs. Like compare_suites, a different text is never a mismatch; here it is listed as
    information. A changed decision in the same block still is one (the "results.applicability" case above)."""
    run = tmp_path / "cand" / "RUN-X"
    shutil.copytree(FIXTURE / R18, run)
    _edit_json(run / "run_record.json", _set("results.applicability.rule", "edited wording of the rule"))
    code, rep = _run(["--candidate", run], tmp_path)
    assert code == 0, rep["summary"]
    [r] = rep["runs"]
    assert r["match"] and r["mismatches"] == [], r["mismatches"]
    assert [(i["what"], i["path"]) for i in r["info"]] == [("run_record.json", "results.applicability.rule")]


def test_listed_only_fields_never_fail(tmp_path):
    """Another checkout folder, user, host, time and run id match; an engine fact (here the model hash) is listed as
    information with exit 0."""
    run = tmp_path / "cand" / "RUN-X"
    shutil.copytree(FIXTURE / R6, run)
    for name in ("result.json", "run_record.json"):        # the stored placeholders as another PC's paths
        (run / name).write_bytes(_expand((run / name).read_bytes().decode("utf-8")).encode("utf-8"))
    _edit_json(run / "run_record.json",
               lambda o: o.update(run_id="RUN-20991231-0001", created_utc="2099-12-31T00:00:00Z"))
    _edit_json(run / "result.json", lambda o: o.update(wall_s=1.0, sim_wall_s=0.5))
    code, rep = _run(["--candidate", run], tmp_path, "same.json")
    assert code == 0 and rep["runs"][0]["info"] == [], rep["runs"][0]["info"]
    _edit_json(run / "result.json", _set("model_sha256", "0" * 64))
    code, rep = _run(["--candidate", run], tmp_path, "info.json")
    assert code == 0
    assert [(i["what"], i["path"]) for i in rep["runs"][0]["info"]] == [("result.json", "model_sha256")]


SUITE_EDITS = {
    "counts": lambda o: o["counts"].__setitem__("PASS", o["counts"]["PASS"] + 1),
    "traceability": lambda o: o["traceability"].__setitem__("REQ-EXTRA-01", {"PASS": 1}),
    "a check field": lambda o: o["results"][0]["checks"][0].__setitem__("reason", "edited"),
}


@pytest.mark.parametrize("case", sorted(SUITE_EDITS))
def test_a_differing_suite_result_is_a_mismatch(case, tmp_path, capsys):
    """compare_suites.py on the suite results: counts, traceability and every check (the run records untouched)."""
    suite = tmp_path / "suite2"
    shutil.copytree(FIXTURE / "suite2", suite)
    _edit_json(suite / "suite_result.json", SUITE_EDITS[case])
    code, rep = _run(["--candidate", suite, "--repo-root", tmp_path], tmp_path)
    assert code == 1
    assert rep["summary"]["runs_matching"] == 9 == rep["summary"]["runs_compared"]
    assert rep["summary"]["suites_differing"] == 1 and rep["suites"][0]["identical"] is False
    assert "DIFFERENT" in capsys.readouterr().out


def test_rejudge_finds_a_candidate_that_judges_otherwise(tmp_path):
    """The candidate's own logs judged again must give its recorded checks: a halved cell capacity in result.json is
    only listed without --rejudge, and a re-judge difference (exit 1) with it."""
    run = tmp_path / "cand" / "RUN-X"
    shutil.copytree(FIXTURE / R18, run)
    _edit_json(run / "result.json", lambda o: o.__setitem__("cell_capacity_ah", o["cell_capacity_ah"] * 0.5))
    code, rep = _run(["--candidate", run], tmp_path, "plain.json")
    assert code == 0
    assert [(i["what"], i["path"]) for i in rep["runs"][0]["info"]] == [("result.json", "cell_capacity_ah")]
    code, rep = _run(["--candidate", run, "--rejudge", "--repo-root", ROOT], tmp_path, "rejudge.json")
    assert code == 1
    assert rep["summary"]["rejudge_differences"] == 1 and rep["summary"]["runs_differing"] == 0
    assert [c["same_as_recorded"] for c in rep["rejudge"]["candidates"]] == [False]
    assert all(r["same_as_recorded"] for r in rep["rejudge"]["runs"])


def test_a_run_folder_of_another_scenario_is_never_paired(tmp_path, capsys):
    """Run ids restart every day and in every runs folder: a folder of the named run id counts only when its run record
    names the scenario the suite lists; the right folder further down the search order is still found."""
    suite = tmp_path / "suite2"
    shutil.copytree(FIXTURE / "suite2", suite)
    shutil.rmtree(suite / "runs" / "RUN-20261110-0019")                 # SCN-FS-CL-TEMPNAN
    shutil.copytree(FIXTURE / RB1, suite / "runs" / "RUN-20261110-0019")  # SCN-COV-CL-301 under the same run id
    code, rep = _run(["--candidate", suite, "--repo-root", tmp_path], tmp_path)
    assert code == 1
    assert rep["summary"]["runs_compared"] == 8 == rep["summary"]["runs_matching"]
    [miss] = rep["missing"]
    assert miss["scenario_id"] == "SCN-FS-CL-TEMPNAN" and "holds SCN-COV-CL-301" in miss["why"]
    assert "MISMATCH" not in capsys.readouterr().out
    # the wrong folder first (--runs-root), the right one in <suite>/runs: the right one is taken
    other = tmp_path / "other_runs"
    shutil.copytree(FIXTURE / RB1, other / "RUN-20261110-0019")
    shutil.rmtree(suite / "runs" / "RUN-20261110-0019")
    shutil.copytree(FIXTURE / "suite2" / "runs" / "RUN-20261110-0019", suite / "runs" / "RUN-20261110-0019")
    code, rep = _run(["--candidate", suite, "--runs-root", other, "--repo-root", tmp_path], tmp_path, "right.json")
    assert code == 0 and rep["summary"]["runs_matching"] == 9


def test_wrong_inputs_exit_2(tmp_path, capsys):
    assert ccl.main(["--candidate", str(tmp_path / "nothing-here")]) == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert ccl.main(["--candidate", str(empty)]) == 2
    # a scenario the baseline does not hold
    other = tmp_path / "other" / "RUN-X"
    shutil.copytree(FIXTURE / "runb" / "RUN-20261110-0001", other)
    rec = json.loads((other / "run_record.json").read_text(encoding="utf-8"))
    rec["scenario"]["id"] = "SCN-NOT-IN-THE-BASELINE"
    (other / "run_record.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    code, rep = _run(["--candidate", other], tmp_path)
    assert code == 2 and rep["no_baseline"][0]["scenario_id"] == "SCN-NOT-IN-THE-BASELINE"
    # a fixture whose bytes differ from its MANIFEST.tsv is refused
    damaged = tmp_path / "damaged"
    shutil.copytree(FIXTURE, damaged)
    f = damaged / "suite2" / "runs" / "RUN-20261110-0015" / "plant.csv"
    f.write_bytes(f.read_bytes().replace(b"\r\n0,", b"\r\n0.0,", 1))
    assert ccl.main(["--fixture", str(damaged)]) == 2
    assert "differs from its MANIFEST.tsv" in capsys.readouterr().err
    (damaged / "suite2" / "runs" / "RUN-20261110-0015" / "plant.csv").write_bytes(
        (FIXTURE / "suite2" / "runs" / "RUN-20261110-0015" / "plant.csv").read_bytes())
    assert ccl.main(["--fixture", str(damaged)]) == 0
    (damaged / "suite1" / "runs" / "RUN-20261110-0001" / "matlab_batch.log").write_text("x", encoding="utf-8")
    assert ccl.main(["--fixture", str(damaged)]) == 2
    # option misuse
    assert ccl.main(["--freeze", str(tmp_path)]) == 2
    assert ccl.main(["--out", str(tmp_path)]) == 2
    assert ccl.main(["--all"]) == 2


def test_command_line_exit_codes(tmp_path):
    def run(*args):
        return subprocess.run([sys.executable, "-P", str(TOOL), *map(str, args)], capture_output=True, cwd=ROOT,
                              timeout=300)

    ok = run("--candidate", FIXTURE / "runb")
    assert ok.returncode == 0, ok.stderr.decode("utf-8", "replace")
    assert run("--candidate", tmp_path / "missing").returncode == 2
    assert run("--help").returncode == 0


# ----------------------------------------------------------------------------- freezing a recording
def _recording(tmp_path: Path) -> Path:
    """A recording folder laid out as the one of 2026-11-10 (suite2 and runb only), its machine paths made up."""
    rec = tmp_path / "recording"
    rows = [r for r in _manifest() if r["path"].startswith(("suite2/", "runb/", "scenarios/"))]
    listing = ["path\tbytes\tsha256"]
    for r in rows:
        data = (FIXTURE / r["path"]).read_bytes()
        if r["rule"] == "paths-replaced":
            data = _expand(data.decode("utf-8")).encode("utf-8")
        target = rec / r["original_path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        listing.append(f"{r['original_path']}\t{len(data)}\t{_sha(data)}")
    suite2 = json.loads((FIXTURE / "suite2" / "suite_result.json").read_text(encoding="utf-8"))
    suite = {"name": "suite2", "suite_result": {"path": "closed_loop/suite2/suite_result.json"},
             "runs": [{"folder": f"closed_loop/suite2/runs/{x['run_id']}"} for x in suite2["results"]]}
    run_b = {"runs": [{"folder": "closed_loop/runb/RUN-20261110-0001"}]}
    manifest = {"worktree": FAKE_ROOTS["<repo>"], "baseline_folder": FAKE_ROOTS["<out>"],
                "environment": {"commit": "f43646a39c8fbbfe636e3dad2081638f088e4366"},
                "closed_loop": {"suites": [suite], "run_b": run_b}}
    (rec / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (rec / "manifest_files.tsv").write_text("\n".join(listing) + "\n", encoding="utf-8")
    return rec


def test_freeze_rebuilds_the_stored_bytes(tmp_path):
    rec = _recording(tmp_path)
    out = tmp_path / "frozen"
    summary = ccl.freeze(rec, out)
    assert (summary["files"], summary["paths_replaced"]) == (9 + 1 + 10 * 5, 20)
    produced = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    assert {".gitattributes", ".gitignore", "MANIFEST.tsv"} <= produced
    for rel in produced - {"MANIFEST.tsv"}:
        assert (out / rel).read_bytes() == (FIXTURE / rel).read_bytes(), rel
    stored = {r["path"]: r for r in _manifest()}
    new_rows = [dict(zip(COLUMNS, line.split("\t")))
                for line in (out / "MANIFEST.tsv").read_text(encoding="utf-8").splitlines()[1:]]
    for r in new_rows:
        keep = ("path", "bytes", "sha256", "original_path", "rule")
        assert {k: r[k] for k in keep} == {k: stored[r["path"]][k] for k in keep}
    # refused: a non-empty target, a source whose bytes differ from the recording's file list, a path left over
    with pytest.raises(ccl.UsageError, match="already holds files"):
        ccl.freeze(rec, out)
    job = rec / "closed_loop" / "runb" / "RUN-20261110-0001" / "job.json"
    job.write_bytes(job.read_bytes() + b" ")
    with pytest.raises(ccl.UsageError, match="manifest_files.tsv"):
        ccl.freeze(rec, tmp_path / "frozen2")
    job.write_bytes(job.read_bytes()[:-1])
    res = rec / "closed_loop" / "runb" / "RUN-20261110-0001" / "result.json"
    data = res.read_bytes().replace(b'"job_id": ', b'"note": "E:\\\\elsewhere\\\\x",\n  "job_id": ', 1)
    res.write_bytes(data)
    listing = (rec / "manifest_files.tsv").read_text(encoding="utf-8").splitlines()
    listing = [f"closed_loop/runb/RUN-20261110-0001/result.json\t{len(data)}\t{_sha(data)}"
               if line.startswith("closed_loop/runb/RUN-20261110-0001/result.json\t") else line for line in listing]
    (rec / "manifest_files.tsv").write_text("\n".join(listing) + "\n", encoding="utf-8")
    with pytest.raises(ccl.UsageError, match="absolute path is left"):
        ccl.freeze(rec, tmp_path / "frozen3")
