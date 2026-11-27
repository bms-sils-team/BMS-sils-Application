"""Who can reach the UI (review finding of 2026-11-08, high): app/run_app.ps1 started Streamlit without a server address, so
it listened on every interface ("Network URL" and "External URL"), and since the P0 work page ② compiles the C sources it
is given and loads the DLL into the server process, and reads folders of this PC by path. Anyone on the same network could
therefore run code as the user.

Now the UI serves this PC only: the launcher passes --server.address 127.0.0.1, app/.streamlit/config.toml sets the same
address for a direct `streamlit run`, and the app itself refuses a browser that connects from another address. LAN access
is the explicit opt-in `app/run_app.ps1 -Lan` (BMS_SILS_ALLOW_LAN=1, with a warning), and even then only a browser on this
PC can attach or build firmware or open a folder by path. The real-server tests bind to 127.0.0.1 only."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
LAUNCHER = ROOT / "app" / "run_app.ps1"
TEAM = "team firmware (your C sources and headers)"
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")
windows_only = pytest.mark.skipif(sys.platform != "win32" or POWERSHELL is None, reason="the launcher is a Windows PowerShell script")


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _launcher(*args: str) -> dict:
    """The launcher's -PrintCommand output as {key: value}."""
    r = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(LAUNCHER), "-PrintCommand", *args],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)


# ----------------------------------------------------------------------------- the launcher and the config file
@windows_only
def test_launcher_listens_on_localhost_unless_lan_is_switched_on():
    default = _launcher()
    assert default["address"] == "127.0.0.1" and default["port"] == "8501" and default["allow_lan"] == "0"
    cmd = default["command"].split()
    assert cmd[cmd.index("--server.address") + 1] == "127.0.0.1"
    assert cmd[cmd.index("--server.enableXsrfProtection") + 1] == "true"
    lan = _launcher("-Lan", "-Port", "8600")
    assert lan["address"] == "0.0.0.0" and lan["allow_lan"] == "1" and lan["port"] == "8600"
    assert "--server.address 0.0.0.0" in lan["command"] and "--server.port 8600" in lan["command"]


@windows_only
def test_launcher_documents_the_lan_opt_in_with_a_warning():
    text = LAUNCHER.read_text(encoding="ascii")          # Windows PowerShell 5.1 reads a script without a BOM as ANSI
    help_text = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                                f"Get-Help '{LAUNCHER}' -Detailed | Out-String -Width 200"],
                               capture_output=True, text=True, timeout=60).stdout
    for t in (text, help_text):
        assert "WARNING" in t and "127.0.0.1" in t and "-Lan" in t
    assert "Write-Warning" in text                       # printed when -Lan starts the UI


def test_app_config_file_keeps_the_server_on_localhost():
    cfg = tomllib.loads((ROOT / "app" / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert cfg["server"]["address"] == "127.0.0.1" and cfg["server"]["enableXsrfProtection"] is True


# ----------------------------------------------------------------------------- a real server: reachable on loopback only
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _lan_ip() -> str | None:
    """This PC's address on its outgoing interface (no packet is sent), or None without a network."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    return None if ip.startswith("127.") or ip == "0.0.0.0" else ip


def _connects(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=3):
            return True
    except OSError:
        return False


def _serve(cmd: list[str], port: int, cwd: Path) -> tuple[bool, bool | None, list[str]]:
    """Start a UI process tree, wait until Streamlit says where it serves, then (connects on 127.0.0.1, connects on the
    LAN address or None without one, output lines); the process tree is ended in every case."""
    env = {k: v for k, v in os.environ.items() if k != "BMS_SILS_ALLOW_LAN"}
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace")
    lines: list[str] = []
    ready = threading.Event()

    def pump():
        for line in p.stdout:
            lines.append(line.rstrip())
            if "URL:" in line:
                ready.set()

    threading.Thread(target=pump, daemon=True).start()
    try:
        assert ready.wait(120), "\n".join(lines)
        time.sleep(1.0)
        lan = _lan_ip()
        return _connects("127.0.0.1", port), (None if lan is None else _connects(lan, port)), lines
    finally:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
        p.wait(timeout=60)


@windows_only
@pytest.mark.skipif(shutil.which("py") is None, reason="the launcher starts Streamlit with the py launcher")
def test_launcher_serves_this_pc_and_not_the_network(tmp_path):
    port = _free_port()
    local, lan, lines = _serve([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(LAUNCHER), "-Port", str(port)],
                               port, tmp_path)
    out = "\n".join(lines)
    assert local, out
    assert f"started on 127.0.0.1:{port}" in out and "Network URL" not in out and "External URL" not in out, out
    assert lan in (None, False), f"the UI answered on the LAN address:\n{out}"


@windows_only
def test_streamlit_run_without_the_launcher_reads_the_app_config(tmp_path):
    """`streamlit run app/streamlit_app.py` from any folder (here a temporary one, so no project config applies) takes the
    address from app/.streamlit/config.toml, which Streamlit reads next to the main script."""
    port = _free_port()
    local, lan, lines = _serve([sys.executable, "-m", "streamlit", "run", str(APP), "--server.port", str(port),
                                "--server.headless", "true"], port, tmp_path)
    out = "\n".join(lines)
    assert local and f"started on 127.0.0.1:{port}" in out and "Network URL" not in out, out
    assert lan in (None, False), f"the UI answered on the LAN address:\n{out}"


# ----------------------------------------------------------------------------- the app's own guard (AppTest, faked peer)
@pytest.fixture
def peer(monkeypatch, tmp_path):
    """Pretend the session's browser connects from ``ip`` (None: a loopback peer, as st.context reports it) with the Host
    header ``host``; AppTest itself has no browser connection."""
    from streamlit.runtime.context import ContextProxy

    monkeypatch.setenv("BMS_SILS_UI_DIR", str(tmp_path / "ui"))
    monkeypatch.delenv("BMS_SILS_ALLOW_LAN", raising=False)

    def set_peer(ip, host):
        monkeypatch.setattr(ContextProxy, "ip_address", property(lambda self: ip))
        monkeypatch.setattr(ContextProxy, "headers", property(lambda self: {"Host": host}))
    return set_peer


def _start() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    assert not at.exception, at.exception
    return at


def _refused(at) -> bool:
    return "This UI serves only browsers on the PC it runs on" in _texts(at.error) and not at.sidebar.radio


def test_browser_on_another_computer_is_refused(peer):
    peer("192.168.10.20", "192.168.10.5:8501")
    at = _start()
    assert _refused(at)
    assert "this browser connects from 192.168.10.20" in _texts(at.error) and "run_app.ps1 -Lan" in _texts(at.error)


def test_a_page_that_rebinds_its_name_to_this_pc_is_refused(peer):
    """DNS rebinding: a page of another site whose name now resolves to 127.0.0.1 connects from loopback, but its Host
    header carries the site's name."""
    peer(None, "attacker.example:8501")
    assert _refused(_start())
    peer("127.0.0.1", "attacker.example:8501")
    at = _start()
    assert _refused(at) and "opened as 'attacker.example'" in _texts(at.error)


@pytest.mark.parametrize("ip, host", [(None, "localhost:8501"), (None, "127.0.0.1:8501"), ("::1", "[::1]:8501"),
                                      ("127.0.0.1", "LOCALHOST:8501")])
def test_browser_on_this_pc_gets_the_whole_ui(peer, ip, host):
    peer(ip, host)
    at = _start()
    assert not _refused(at) and at.sidebar.radio
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    at.radio(key="dut_radio").set_value(TEAM).run()
    assert not at.exception
    assert [b for b in at.button if b.label.startswith("Copy the .c and .h files")]
    assert not [w for w in at.warning if "cannot be attached or built from this browser" in str(w.value)]


def test_lan_opt_in_lets_other_computers_look_but_not_attach_build_or_read_paths(peer, monkeypatch):
    monkeypatch.setenv("BMS_SILS_ALLOW_LAN", "1")
    peer("192.168.10.20", "192.168.10.5:8501")
    at = _start()
    assert not _refused(at)
    assert "LAN access is on" in _texts(at.sidebar.warning)
    assert "this browser connects from 192.168.10.20" in _texts(at.sidebar.caption)
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    build = next(b for b in at.button if b.label.startswith("Build the built-in DUT DLLs"))
    assert build.disabled                                            # tools/build_dut_dll.ps1 runs only for this PC
    at.radio(key="dut_radio").set_value(TEAM).run()
    assert not at.exception
    assert "Team firmware cannot be attached or built from this browser" in _texts(at.warning)
    assert not [b for b in at.button if b.label.startswith(("Copy the .c and .h files", "Build for Tier A"))]
    assert not [t for t in at.text_input if t.key == "fw_folder"] and not at.get("file_uploader")
    at.sidebar.radio[0].set_value("⑥ Results").run()
    assert not at.exception
    assert not [t for t in at.text_input if t.key == "results_path"]          # no host path from another computer
    assert "Runs of runs/ only" in _texts(at.caption)
