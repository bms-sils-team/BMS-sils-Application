"""The closed-loop engine of page ⑤ and the clang mode of page ② (the standalone work, 2026-11-22), headless with
Streamlit AppTest.

MATLAB stays the default engine and MSVC the default compiler: a page nobody switches queues its runs as before, and the
job runner passes no engine to tier_b.run_tier_b. The Python engine (bms_core/pyengine) queues runs without MATLAB. With
BMS_SILS_ENGINE=python and BMS_SILS_TOOLCHAIN=clang (what the standalone build sets) page ⑤ starts with the Python
engine and page ② builds the examples with the bundled clang, whose DLLs it looks for under build/clang.
"""

from __future__ import annotations

import ast
import json
import sys
import threading
import time
import types
from datetime import datetime
from pathlib import Path

import pytest

from bms_core import dut_build as db

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
EXAMPLES = ROOT / "scenarios" / "examples"
REQSET = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
MATLAB = "MATLAB (Simulink with Simscape Battery)"
PYTHON = "Python engine (no MATLAB)"
MSVC = "MSVC (Visual Studio Build Tools)"
CLANG = "clang (llvm-mingw)"

HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _start(tmp_path, monkeypatch, *scenarios: str) -> AppTest:
    from bms_core.scenarios import ScenarioSpec

    monkeypatch.setenv("BMS_SILS_UI_DIR", str(tmp_path / "ui"))
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.session_state["selected_specs"] = [ScenarioSpec.load(EXAMPLES / f"{s}.yaml") for s in scenarios or ("SCN-COV-CL-301",)]
    at.run()
    assert not at.exception, at.exception
    return at


def _page(at, page: str) -> None:
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, at.exception


def _queue(at):
    return next(b for b in at.button if b.label == "Queue closed-loop selection")


def _no_matlab(tmp_path, monkeypatch) -> None:
    import bms_core.adapters

    monkeypatch.setenv("BMS_MATLAB_EXE", str(tmp_path / "no_matlab" / "matlab.exe"))
    monkeypatch.setattr(bms_core.adapters, "shared_sessions", lambda: [])


def _recorder(tmp_path, monkeypatch) -> list:
    """tier_b.run_tier_b replaced by a recorder of its keyword arguments; run folders in tmp_path."""
    import bms_core.run_ids
    import bms_core.tier_b

    calls: list = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        calls.append({"spec": spec.id, "kw": kw})
        return {"engine": {"engine_status": "ok"}, "results": {"verdict": "PASS", "checks": []}}

    def fake_new_run_dir(root):
        d = tmp_path / "runs" / f"RUN-TEST-{len(list((tmp_path / 'runs').glob('RUN-*'))) + 1:04d}"
        d.mkdir(parents=True)
        return d

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", fake_new_run_dir)
    return calls


def _wait(calls: list, n: int) -> list:
    deadline = time.time() + 60
    while len(calls) < n and time.time() < deadline:
        time.sleep(0.1)
    return calls


def _clang_found(monkeypatch) -> None:
    from bms_core import dut_build_clang

    monkeypatch.setattr(dut_build_clang, "get_clang_toolchain",
                        lambda refresh=False: types.SimpleNamespace(version="21.1.5", release="20261104", root=Path("C:/x")))


def test_matlab_stays_the_default_and_its_jobs_get_no_engine_argument(tmp_path, monkeypatch):
    calls = _recorder(tmp_path, monkeypatch)
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists
    at = _start(tmp_path, monkeypatch)
    _page(at, "⑤ Run")
    assert at.radio(key="run_engine").value == MATLAB
    assert not [r for r in at.radio if r.key == "run_toolchain"]
    assert "engine: Python engine" not in _texts(at.caption)
    queue = _queue(at)
    assert not queue.disabled
    queue.click().run()
    assert not at.exception, at.exception
    assert len(_wait(calls, 1)) == 1
    assert not {"adapter", "toolchain"} & set(calls[0]["kw"]), calls[0]["kw"]


def test_the_python_engine_queues_without_matlab(tmp_path, monkeypatch):
    calls = _recorder(tmp_path, monkeypatch)
    _no_matlab(tmp_path, monkeypatch)
    monkeypatch.setattr(db, "find_vcvars", lambda: (Path("C:/stand-in/vcvars64.bat"), "a stand-in"))
    at = _start(tmp_path, monkeypatch)
    _page(at, "⑤ Run")
    assert _queue(at).disabled and "Closed-loop runs cannot start: MATLAB R2026a not found" in _texts(at.error)
    at.radio(key="run_engine").set_value(PYTHON).run()
    assert not at.exception, at.exception
    assert "Closed-loop runs cannot start" not in _texts(at.error)
    assert "engine: Python engine bms_pyengine" in _texts(at.caption)
    assert at.radio(key="run_toolchain").value == MSVC
    assert not [b for b in at.button if b.label.startswith("Stop private MATLAB engine")]
    queue = _queue(at)
    assert not queue.disabled
    queue.click().run()
    assert not at.exception, at.exception
    assert len(_wait(calls, 1)) == 1
    assert calls[0]["kw"]["adapter"] == "python" and calls[0]["kw"]["toolchain"] == "msvc"


def test_the_compiler_of_the_python_engine_defaults_to_one_that_is_found(tmp_path, monkeypatch):
    _no_matlab(tmp_path, monkeypatch)
    monkeypatch.setattr(db, "find_vcvars", lambda: (None, "no Visual Studio here"))
    _clang_found(monkeypatch)
    at = _start(tmp_path, monkeypatch)
    _page(at, "⑤ Run")
    at.radio(key="run_engine").set_value(PYTHON).run()
    assert at.radio(key="run_toolchain").value == CLANG
    assert "the firmware DLL is built with clang 21.1.5 of llvm-mingw 20261104" in _texts(at.caption)
    assert not _queue(at).disabled
    at.radio(key="run_toolchain").set_value(MSVC).run()
    assert "The Python engine cannot build the firmware DLL: MSVC x64 not found: no Visual Studio here." in _texts(at.error)
    assert _queue(at).disabled


def test_the_standalone_settings_choose_the_python_engine_and_the_clang_builds(tmp_path, monkeypatch):
    monkeypatch.setenv("BMS_SILS_ENGINE", "python")
    monkeypatch.setenv("BMS_SILS_TOOLCHAIN", "clang")
    _no_matlab(tmp_path, monkeypatch)
    _clang_found(monkeypatch)
    at = _start(tmp_path, monkeypatch)
    _page(at, "② Firmware (DUT)")
    labels = [b.label for b in at.button]
    assert "Build the example DLLs with the bundled clang (llvm-mingw)" in labels
    assert not [x for x in labels if x.startswith("Build the built-in DUT DLLs")]
    assert "build/clang/dut_v2/bms_dut_v2.dll" in _texts(at.caption) + _texts(at.warning)
    _page(at, "⑤ Run")
    assert at.radio(key="run_engine").value == PYTHON and at.radio(key="run_toolchain").value == CLANG


def _job_runner(run_tier_b):
    """The app's own JobRunner class (taken out by its syntax tree, as test_app_job_runner.py does) with stand-ins."""
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "JobRunner")
    namespace = {"threading": threading, "time": time, "datetime": datetime, "Path": Path, "ScenarioSpec": object,
                 "load_requirement_set": lambda path: {"path": path},
                 "run_ids": types.SimpleNamespace(new_run_dir=lambda root: Path(root) / "RUN-TEST-0001"),
                 "tier_b": types.SimpleNamespace(run_tier_b=run_tier_b), "_live_timeout_s": lambda spec, live: 60}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(APP), "exec"), namespace)
    return namespace["JobRunner"]()


def test_the_job_runner_passes_an_engine_only_when_one_is_chosen(tmp_path):
    seen: list = []

    def run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel, **kw):
        seen.append(kw)
        return {"engine": {"engine_status": "ok"}, "results": {"verdict": "PASS", "checks": []}}

    runner = _job_runner(run_tier_b)
    spec = types.SimpleNamespace(id="SCN-X")
    jobs = [runner.submit(spec, tmp_path / "r.yaml", {}, {}, tmp_path),
            runner.submit(spec, tmp_path / "r.yaml", {}, {}, tmp_path, engine={"adapter": "python", "toolchain": "clang"})]
    deadline = time.time() + 10
    while any(j["status"] in ("QUEUED", "RUNNING") for j in jobs) and time.time() < deadline:
        time.sleep(0.02)
    assert [j["status"] for j in jobs] == ["DONE", "DONE"]
    assert seen == [{}, {"adapter": "python", "toolchain": "clang"}]


def test_the_healthcheck_lists_the_python_engine_and_clang_as_rows_never_required(monkeypatch):
    from bms_core import cli, dut_build_clang

    rows = cli.standalone_rows()
    assert [r[0] for r in rows] == ["Python closed-loop engine", "clang (llvm-mingw)"]
    assert rows[0][1] is True and "bms_pyengine" in rows[0][2]
    # cmd_healthcheck marks a failed row as blocking only for these names
    assert not [name for name, _, _ in rows if name.startswith(("DUT DLL", "reqset", "MATLAB R2026a", "MSVC"))]

    def missing(refresh=False):
        raise dut_build_clang.ClangMissing("clang of llvm-mingw not found (tried C:/nowhere)")

    monkeypatch.setattr(dut_build_clang, "get_clang_toolchain", missing)
    assert cli.standalone_rows()[1] == ("clang (llvm-mingw)", False, "not found: clang of llvm-mingw not found (tried C:/nowhere)")


@needs_msvc
def test_a_python_engine_run_queued_on_page_five_is_judged_and_reported(tmp_path, monkeypatch):
    """The whole path without MATLAB: page ⑤ queues the run on the Python engine, tier_b judges it, the report names
    the engine instead of a MATLAB version."""
    import bms_core.run_ids
    from bms_core.report import build_report

    run_dir = tmp_path / "runs" / "RUN-TEST-0001"

    def new_run_dir(root):
        run_dir.mkdir(parents=True)
        return run_dir

    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", new_run_dir)
    _no_matlab(tmp_path, monkeypatch)
    at = _start(tmp_path, monkeypatch)
    _page(at, "⑤ Run")
    at.radio(key="run_engine").set_value(PYTHON).run()
    at.radio(key="run_toolchain").set_value(MSVC).run()
    at.checkbox(key="run_live").uncheck().run()
    _queue(at).click().run()
    assert not at.exception, at.exception
    rec = None
    deadline = time.time() + 600
    while rec is None and time.time() < deadline:
        try:
            rec = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            time.sleep(0.5)
    assert rec is not None, "no run record"
    eng = rec["engine"]
    assert eng["engine_status"] == "ok", eng.get("error_reason") or eng.get("error")
    assert eng["solver"]["name"] == "bms_pyengine" and eng["kernel"]["dut_dll"]["toolchain"] == "msvc"
    checks = rec["results"]["checks"]
    assert checks and not [c for c in checks if c.get("reason_code") == "SIMULATION_ERROR"]
    html = Path(build_report(out=tmp_path / "report.html", runs=[run_dir], reqset=REQSET)).read_text(encoding="utf-8")
    assert "engine bms_pyengine 0.1.0" in html and "· MATLAB  ·" not in html


def test_the_report_of_a_matlab_run_keeps_its_matlab_line(tmp_path):
    run = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "suite1" / "runs" / "RUN-20261110-0002"
    from bms_core.report import build_report

    html = Path(build_report(out=tmp_path / "report.html", runs=[run], reqset=REQSET)).read_text(encoding="utf-8")
    assert " · MATLAB " in html and "engine bms_pyengine" not in html
