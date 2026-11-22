"""bms_core/standalone.py, the launcher of the standalone bundle (M6 of 2026-11-22), run from the working tree; and the
files tools/standalone/bms_sils.spec puts into the bundle. The bundle itself is checked by
tools/standalone/smoke_standalone.py after a build."""

import ast
import inspect
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from bms_core import standalone

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _keep_argv(monkeypatch):
    monkeypatch.setattr(sys, "argv", list(sys.argv))


def test_app_options_are_no_child_process():
    assert standalone.child([]) is None
    assert standalone.child(["--port", "8600", "--no-browser"]) is None


def test_a_module_the_bundle_does_not_run_ends_with_2(capsys):
    assert standalone.child(["-P", "-m", "no.such.module"]) == 2
    assert "does not run -m no.such.module" in capsys.readouterr().err
    assert standalone.child(["-P"]) == 2
    assert standalone.child(["-m"]) == 2


def test_every_child_module_has_a_main_that_takes_argv():
    for name in standalone.CHILD_MODULES:
        fn = standalone.child_main(name)
        assert fn is not None and list(inspect.signature(fn).parameters)[:1] == ["argv"], name
    assert standalone.child_main("bms_core.adapters") is None


def test_a_child_process_runs_the_main_of_its_module(capsys):
    assert standalone.child(["-P", "-m", "bms_core.harness_a.worker", "--bogus"]) == 2
    assert "serves requests on stdin with --serve" in capsys.readouterr().err
    assert standalone.child(["-P", "-m", "bms_core.long_run"]) == 2
    assert standalone.child(["-m", "bms_core.dut_build_clang", "build-examples", "--targets", "nope"]) == 2
    assert "unknown target(s) nope" in capsys.readouterr().out


@pytest.mark.parametrize("module", ["bms_core.harness_a.worker", "bms_core.long_run"])
def test_the_command_lines_of_the_worker_and_the_long_run_are_unchanged(module):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    p = subprocess.run([sys.executable, "-P", "-m", module], cwd=str(ROOT), env=env, capture_output=True, timeout=120)
    assert p.returncode == 2, p.stderr


def test_free_port_passes_over_a_port_in_use():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        used = s.getsockname()[1]
        assert standalone.free_port(used, 5) != used


def test_the_files_of_the_spec_exist():
    tree = ast.parse((ROOT / "tools" / "standalone" / "bms_sils.spec").read_text(encoding="utf-8"))
    lists = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body
             if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
             and node.targets[0].id in ("DATA_TREES", "DATA_FILES")}
    assert set(lists) == {"DATA_TREES", "DATA_FILES"}
    for rel in lists["DATA_TREES"]:
        assert (ROOT / rel).is_dir(), rel
    for rel in lists["DATA_FILES"]:
        assert (ROOT / rel).is_file(), rel
    assert (ROOT / "app" / "streamlit_app.py").is_file() and "app" in lists["DATA_TREES"]


def test_the_launcher_serves_the_app_on_127_0_0_1(tmp_path):
    port = standalone.free_port(8790)
    env = dict(os.environ, PYTHONPATH=str(ROOT), BMS_SILS_UI_DIR=str(tmp_path / "ui"))
    log = open(tmp_path / "app.log", "wb")
    proc = subprocess.Popen([sys.executable, "-P", "-m", "bms_core.standalone", "--port", str(port), "--no-browser"],
                            cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        body, deadline = "", time.monotonic() + 120
        while time.monotonic() < deadline and body != "ok":
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=2) as r:
                    body = r.read().decode("ascii", errors="replace").strip()
            except OSError:
                time.sleep(0.5)
        assert body == "ok", (tmp_path / "app.log").read_text(encoding="utf-8", errors="replace")[-2000:]
    finally:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        proc.wait(timeout=30)
        log.close()
    text = (tmp_path / "app.log").read_text(encoding="utf-8", errors="replace")
    assert f"BMS SILS (standalone): http://127.0.0.1:{port}" in text
