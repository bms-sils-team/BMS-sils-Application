"""Run ids, the latest suite and the Tier B suite file (reviewer findings of 2026-11-03).

* run ids are one more than the highest number of the day in runs/ and runs/_obsolete*/, and a folder is created
  exclusively, so moving or deleting run folders never makes a later run reuse an id or write into another run's folder;
* report --latest picks the suite by its created_utc, not by folder name ("SUITE-B-..." sorts after every "SUITE-2026...");
* suite-b writes the run folder of every result into suite_result.json (the report counts a suite's own runs once by that
  id) and prints the engine's run information (warnings, ignored hysteresis state) as run-b does.
No MATLAB: the closed loop is replaced by a fake run_tier_b."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from bms_core import run_ids
from bms_core.evidence.suite import latest_suite_file

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"


def test_run_ids_are_never_reused(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    for p in ("RUN-20261103-0001", "RUN-20261103-0003", "_obsolete_S5_prefix_2026-11-03/RUN-20261103-0007",
              "RUN-20261102-0042", "RUN-20261103-0003-copy", "_obsolete/RUN-20261103-0005"):
        (runs / p).mkdir(parents=True)
    (runs / "RUN-20261103-0010.txt").write_text("not a run folder name", encoding="utf-8")
    # the highest number of the day in runs/ and runs/_obsolete*/ (other days and other names do not count)
    assert run_ids.highest_run_number(runs, "20261103") == 7
    assert run_ids.next_run_id(runs, "20261103") == "RUN-20261103-0008"
    assert run_ids.next_run_id(runs, "20261102") == "RUN-20261102-0043" and run_ids.next_run_id(runs, "20261104") == "RUN-20261104-0001"
    d = run_ids.new_run_dir(runs, "20261103")
    assert d.name == "RUN-20261103-0008" and d.is_dir() and not any(d.iterdir())
    # moving the newest run away (as the rerun procedure does) does not hand its id out again
    (runs / "_obsolete_prefix2").mkdir()
    d.rename(runs / "_obsolete_prefix2" / d.name)
    assert run_ids.new_run_dir(runs, "20261103").name == "RUN-20261103-0009"
    # a folder that appears between the scan and the creation (another writer) is never written into
    monkeypatch.setattr(run_ids, "highest_run_number", lambda root, day=None: 0)
    (runs / "RUN-20261103-0002").mkdir()
    d = run_ids.new_run_dir(runs, "20261103")
    assert d.name == "RUN-20261103-0004"                   # 0001, 0002, 0003 exist: skipped, never reused
    assert run_ids.new_run_dir(tmp_path / "fresh").name.startswith("RUN-") and (tmp_path / "fresh").is_dir()


def test_run_ids_of_today_by_default(tmp_path):
    day = time.strftime("%Y%m%d")
    assert run_ids.next_run_id(tmp_path) == f"RUN-{day}-0001"
    assert run_ids.new_run_dir(tmp_path).name == f"RUN-{day}-0001" and run_ids.next_run_id(tmp_path) == f"RUN-{day}-0002"


def _suite(folder: Path, created) -> Path:
    folder.mkdir(parents=True)
    p = folder / "suite_result.json"
    p.write_text(json.dumps({"created_utc": created, "results": [], "counts": {}}), encoding="utf-8")
    return p


def test_latest_suite_by_created_utc_not_by_folder_name(tmp_path):
    runs = tmp_path / "runs"
    assert latest_suite_file(runs) is None
    b = _suite(runs / "SUITE-B-20261102-182412", "2026-11-02T09:24:12.123456+00:00")
    a_old = _suite(runs / "SUITE-20261027-163708", "2026-10-27T07:37:08+00:00")
    assert sorted(p.parent.name for p in runs.glob("SUITE-*/suite_result.json"))[-1] == "SUITE-B-20261102-182412"
    assert latest_suite_file(runs) == b
    a_new = _suite(runs / "SUITE-20261103-120000", "2026-11-03T03:00:00Z")     # Tier A after the Tier B suite: sorts first by name
    assert latest_suite_file(runs) == a_new
    # an unreadable created_utc falls back to the file's modification time
    bad = _suite(runs / "SUITE-B-20261103-130000", "not a time")
    os.utime(bad, (time.time() + 60, time.time() + 60))
    assert latest_suite_file(runs) == bad
    assert a_old != latest_suite_file(runs)


def test_report_latest_uses_the_latest_suite(tmp_path, monkeypatch):
    import bms_core.cli as cli
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    _suite(tmp_path / "runs" / "SUITE-B-20261102-182412", "2026-11-02T09:24:12+00:00")
    newest = _suite(tmp_path / "runs" / "SUITE-20261103-120000", "2026-11-03T03:00:00+00:00")
    out = tmp_path / "r.html"
    assert cli.main(["report", "--latest", "--out", str(out)]) == 0
    html = out.read_text(encoding="utf-8")
    assert str(newest) in html and "SUITE-B-20261102-182412" not in html


def test_suite_b_records_run_ids_and_prints_the_engine_notes(tmp_path, monkeypatch, capsys):
    import bms_core.cli as cli
    import bms_core.tier_b as tier_b
    scen = tmp_path / "scen"
    scen.mkdir()
    for k in (1, 2):
        (scen / f"SCN-T-{k}.yaml").write_text(
            f"id: SCN-T-{k}\ntier: B\nverifies: [REQ-OCD-TRIP-01]\nexpect: trip\nversion: 1.0.0\n"
            "pack: {ns: 3, np: 4, cell_stage: S5, initial_soc: 0.6}\n"
            "stimulus: {mode: plant, stop_time_s: 10.0, request: {t: [0.0], i_a: [-30.0]}}\n", encoding="utf-8")
    (tmp_path / "runs" / "_obsolete_x" / f"RUN-{time.strftime('%Y%m%d')}-0004").mkdir(parents=True)
    seen = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, **kw):
        seen.append(Path(out_dir))
        assert Path(out_dir).is_dir() and not any(Path(out_dir).iterdir())          # a fresh, empty folder
        eng = {"ticks": 101, "cell_stage": "S5", "engine_status": "ok"}
        if spec.id == "SCN-T-2":
            eng.update(warnings=["Simscape: zero-crossing detection is disabled"], pack_initial_hysteresis_state_ignored=True)
        checks = [{"check_id": "CHK-TRIP-LATENCY", "req_id": "REQ-OCD-TRIP-01", "verdict": "PASS", "reason_code": "OK"}]
        return {"results": {"verdict": "PASS", "checks": checks}, "engine": eng, "dut": {"sources_sha256": "ab" * 32}}

    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(tier_b, "run_tier_b", fake_run_tier_b)
    rc = cli.main(["suite-b", str(scen), "--reqset", str(M50T), "--dut-params", str(ROOT / "dut" / "dut_params_v2.json"),
                   "--dut-desc", str(ROOT / "dut" / "dut_v2_example.json"), "--out", str(tmp_path / "SUITE-B-T"), "--no-coverage"])
    out = capsys.readouterr().out
    assert rc == 0
    day = time.strftime("%Y%m%d")
    assert [p.name for p in seen] == [f"RUN-{day}-0005", f"RUN-{day}-0006"]               # after the obsolete 0004
    d = json.loads((tmp_path / "SUITE-B-T" / "suite_result.json").read_text(encoding="utf-8"))
    assert [r["run_id"] for r in d["results"]] == [p.name for p in seen] and d["dut_dll_sha256"] == "ab" * 32
    lines = (tmp_path / "SUITE-B-T" / "suite_result.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["run_id"] for x in lines] == [p.name for p in seen]
    assert "engine warning: Simscape: zero-crossing detection is disabled" in out
    assert "engine: pack.initial_hysteresis_state ignored (cell stage S5 has no hysteresis model)" in out
    assert out.count("engine warning:") == 1
