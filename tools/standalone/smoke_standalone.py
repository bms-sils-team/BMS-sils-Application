"""Smoke check of the standalone bundle (after tools/standalone/build_standalone.ps1): the bundle alone, as on a PC
without MATLAB, MSVC or Python.

    py -3.12 -P tools/standalone/smoke_standalone.py [--bundle dist/bms_sils] [--port 8765] [--work DIR]

The bundle is first copied into the work folder, as onto another PC, so that the built bundle stays as it was built
and a bundle that depends on the folder it was built in shows up. Every step runs bms_sils.exe with PATH reduced to
C:\\Windows\\System32 (no MATLAB, no Visual Studio, no Python
launcher), BMS_MATLAB_EXE and BMS_VCVARS64 pointing to files that do not exist, and USERPROFILE, HOME, APPDATA and
LOCALAPPDATA pointing to an empty folder, which must stay empty: the bundle writes into its own folder and the
temporary folder only. The steps:

1. a child the bundle does not run (``-m unknown``) ends with 2 and starts no app;
2. healthcheck: the rows of the Python engine and of clang say OK;
3. the example DLLs built with the bundled clang, every record verified;
4. Tier A: the scenarios generated from REQSET-M50T-3S4P-V0 against the clang build of the v2 example give the
   verdict of every scenario that the MSVC build of the working tree gives;
5. closed loop: run-b of scenarios/examples/SCN-COV-CL-301.yaml with the Python engine: engine ok, LLVM coverage ok,
   and the verdict and signals.csv of the same run made from the working tree with Python;
6. the report of that run names the engine;
7. the app: ``bms_sils.exe --port P --no-browser`` answers /_stcore/health with "ok" on 127.0.0.1, serves its page,
   and the port is closed on the other addresses of the PC; with Microsoft Edge on the PC, the rendered page shows the
   seven pages of the app (headless Edge, read through its DevTools protocol once the app has drawn them);
8. the folder that stood for the user's profile is still empty.
Exit code 0 when every step passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REQSET = "requirements/REQSET-M50T-3S4P-V0.yaml"
SCENARIO = "scenarios/examples/SCN-COV-CL-301.yaml"
PAGES = ("① Pack & cell", "② Firmware (DUT)", "③ Requirements & thresholds", "④ Scenarios", "⑤ Run", "⑥ Results",
         "⑦ Report")
EDGE = (Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application"
        / "msedge.exe")


class Smoke:
    def __init__(self, bundle: Path, work: Path):
        self.bundle, self.work = bundle, work
        self.exe = bundle / "bms_sils.exe"
        self.home = work / "profile"
        self.temp = work / "temp"
        for d in (self.home / "AppData" / "Roaming", self.home / "AppData" / "Local", self.temp):
            d.mkdir(parents=True, exist_ok=True)
        self.results: list = []

    def env(self) -> dict:
        env = {k: v for k, v in os.environ.items()
               if k.upper() not in ("PYTHONPATH", "PYTHONHOME", "BMS_CLANG_ROOT", "BMS_SILS_UI_DIR")}
        env.update({"PATH": str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"),
                    "BMS_MATLAB_EXE": str(self.work / "no_matlab" / "matlab.exe"),
                    "BMS_VCVARS64": str(self.work / "no_msvc" / "vcvars64.bat"),
                    "USERPROFILE": str(self.home), "HOME": str(self.home),
                    "APPDATA": str(self.home / "AppData" / "Roaming"), "LOCALAPPDATA": str(self.home / "AppData" / "Local"),
                    "TEMP": str(self.temp), "TMP": str(self.temp), "PYTHONIOENCODING": "utf-8"})
        return env

    def exe_run(self, *args, timeout: int = 900) -> subprocess.CompletedProcess:
        return subprocess.run([str(self.exe), *map(str, args)], cwd=str(self.bundle), env=self.env(), capture_output=True,
                              timeout=timeout)

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.results.append((name, ok, detail))
        print(f"[{'ok' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""), flush=True)
        return ok


def _text(p: subprocess.CompletedProcess) -> str:
    return (p.stdout + p.stderr).decode("utf-8", errors="replace")


def _run_dir(root: Path) -> Path | None:
    runs = sorted(root.glob("RUN-*"))
    return runs[-1] if runs else None


def _wait_health(port: int, timeout_s: float = 180.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=2) as r:
                if r.read().decode("ascii", errors="replace").strip() == "ok":
                    return True
        except OSError:
            pass
        time.sleep(1.0)
    return False


def _verdicts(path: Path) -> dict:
    """{scenario: verdict} of a suite result (suite command, --out <file>)."""
    d = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return {f"{r.get('scenario_id')}|{r.get('variant')}|{i}": r.get("verdict") for i, r in enumerate(d.get("results") or [])}


def _rendered_text(url: str, profile: Path, timeout_s: float = 90.0) -> str:
    """The text of ``url`` once it shows the seven pages of the app (or at the timeout): headless Edge, 1600 x 1000 so
    that the sidebar is open, read through its DevTools protocol with the client of ``websockets`` (a package that
    streamlit installs). "" without that package."""
    try:
        import asyncio

        from websockets.asyncio.client import connect
    except ImportError:
        return ""
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        dport = sk.getsockname()[1]
    edge = subprocess.Popen([str(EDGE), "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                             f"--remote-debugging-port={dport}", "--remote-allow-origins=*", "--window-size=1600,1000", url],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    async def read() -> str:
        deadline, ws_url, text = time.monotonic() + timeout_s, None, ""
        while ws_url is None and time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{dport}/json", timeout=2) as r:
                    pages = [g for g in json.loads(r.read()) if g.get("type") == "page" and g.get("url", "").startswith(url)]
                ws_url = pages[0]["webSocketDebuggerUrl"] if pages else None
            except (OSError, ValueError):
                pass
            if ws_url is None:
                await asyncio.sleep(0.5)
        if ws_url is None:
            return ""
        async with connect(ws_url, max_size=64 * 1024 * 1024) as conn:
            n = 0
            while time.monotonic() < deadline:
                n += 1
                await conn.send(json.dumps({"id": n, "method": "Runtime.evaluate", "params": {
                    "expression": "document.body ? document.body.innerText : ''", "returnByValue": True}}))
                while True:
                    reply = json.loads(await conn.recv())
                    if reply.get("id") == n:
                        break
                text = ((reply.get("result") or {}).get("result") or {}).get("value") or ""
                if all(p in text for p in PAGES):
                    break
                await asyncio.sleep(1.0)
        return text

    try:
        return asyncio.run(read())
    finally:
        subprocess.run(["taskkill", "/PID", str(edge.pid), "/T", "/F"], capture_output=True)


def _other_addresses() -> list:
    try:
        return sorted({a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)} - {"127.0.0.1"})
    except OSError:
        return []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bundle", default=str(REPO / "dist" / "bms_sils"))
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--work", default=None, help="a new folder for the outputs (default: a new temporary folder)")
    a = ap.parse_args(argv)
    source = Path(a.bundle).resolve()
    work = Path(a.work).resolve() if a.work else Path(tempfile.mkdtemp(prefix="bms_sils_smoke_"))
    work.mkdir(parents=True, exist_ok=True)
    if not (source / "bms_sils.exe").is_file():
        print(f"[FAIL] bundle: no bms_sils.exe in {source}")
        return 1
    bundle = work / "bms_sils"
    shutil.copytree(source, bundle)
    s = Smoke(bundle, work)
    s.check("bundle copied to another folder", s.exe.is_file(), f"{source} -> {bundle}")
    print(f"work folder: {work}", flush=True)

    p = s.exe_run("-P", "-m", "unknown.module", timeout=120)
    s.check("1 unknown child ends with 2", p.returncode == 2, _text(p).strip()[:200])

    p = s.exe_run("-m", "bms_core", "healthcheck", timeout=300)
    out = _text(p)
    s.check("2 healthcheck: Python engine and clang", "[OK] Python closed-loop engine" in out and "[OK] clang (llvm-mingw)" in out,
            " | ".join(ln.strip() for ln in out.splitlines() if "Python closed-loop" in ln or "clang (llvm" in ln))

    p = s.exe_run("-m", "bms_core.dut_build_clang", "build-examples", timeout=900)
    recs = sorted((bundle / "build" / "clang").glob("*/build_record.json"))
    s.check("3 example DLLs built with the bundled clang", p.returncode == 0 and len(recs) == 5,
            f"exit {p.returncode}, {len(recs)} record(s)" + ("" if p.returncode == 0 else f": {_text(p)[-400:]}"))

    gen = work / "tier_a"
    p = s.exe_run("-m", "bms_core", "generate", "--reqset", REQSET, "--out", gen, timeout=600)
    n_gen = len(list(gen.rglob("*.yaml")))
    suite_b, suite_t = work / "suite_bundle.json", work / "suite_tree.json"
    p2 = s.exe_run("-m", "bms_core", "suite", gen, "--reqset", REQSET, "--dut-params", "dut/dut_params_v2.json", "--dll",
                   "build/clang/dut_v2/bms_dut_v2.dll", "--out", suite_b, timeout=900)
    msvc_dll = REPO / "build" / "dut_v2" / "bms_dut_v2.dll"
    subprocess.run([sys.executable, "-P", "-m", "bms_core", "suite", str(gen), "--reqset", str(REPO / REQSET), "--dut-params",
                    str(REPO / "dut" / "dut_params_v2.json"), "--dll", str(msvc_dll), "--out", str(suite_t)], cwd=str(REPO),
                   env=dict(os.environ, PYTHONPATH=str(REPO)), capture_output=True, timeout=900)
    vb, vt = _verdicts(suite_b), _verdicts(suite_t)
    counts = json.loads(suite_b.read_text(encoding="utf-8")).get("counts") if suite_b.is_file() else None
    s.check("4 Tier A suite against the clang DLL", p.returncode == 0 and n_gen > 0 and p2.returncode in (0, 1)
            and bool(vb) and vb == vt,
            f"{n_gen} scenario(s), exit {p2.returncode}, counts {counts}, the verdicts of the MSVC build of the working tree "
            f"{'equal' if vb == vt else 'DIFFERENT'} ({len(vt)} scenario(s))" + ("" if suite_b.is_file() else f": {_text(p2)[-400:]}"))

    p = s.exe_run("-m", "bms_core", "run-b", SCENARIO, "--reqset", REQSET, "--adapter", "python", "--toolchain", "clang",
                  "--out", work / "runs_bundle", timeout=900)
    run = _run_dir(work / "runs_bundle")
    rec = json.loads((run / "run_record.json").read_text(encoding="utf-8")) if run else {}
    eng = rec.get("engine") or {}
    cov = eng.get("coverage") or {}
    tree_env = dict(os.environ, PYTHONPATH=str(REPO))
    tree = subprocess.run([sys.executable, "-P", "-m", "bms_core", "run-b", str(REPO / SCENARIO), "--reqset",
                           str(REPO / REQSET), "--adapter", "python", "--toolchain", "clang", "--out",
                           str(work / "runs_tree")], cwd=str(REPO), env=tree_env, capture_output=True, timeout=900)
    run_t = _run_dir(work / "runs_tree")
    rec_t = json.loads((run_t / "run_record.json").read_text(encoding="utf-8")) if run_t else {}
    same_log = bool(run and run_t) and (run / "signals.csv").read_bytes() == (run_t / "signals.csv").read_bytes()
    verdict, verdict_t = (rec.get("results") or {}).get("verdict"), (rec_t.get("results") or {}).get("verdict")
    s.check("5 closed loop with the Python engine", eng.get("engine_status") == "ok"
            and (eng.get("solver") or {}).get("name") == "bms_pyengine" and cov.get("tool") == "llvm"
            and cov.get("status") == "ok" and verdict is not None and verdict == verdict_t and same_log,
            f"verdict {verdict} (working tree {verdict_t}), coverage {cov.get('status')}/{cov.get('tool')}, "
            f"signals.csv equal {same_log}" + ("" if run else f": {_text(p)[-400:]}") + ("" if run_t else f"; tree: {_text(tree)[-300:]}"))

    report = work / "report.html"
    p = s.exe_run("-m", "bms_core", "report", "--run", run or work, "--reqset", REQSET, "--out", report, timeout=600)
    html = report.read_text(encoding="utf-8") if report.is_file() else ""
    s.check("6 report of the run", p.returncode == 0 and "engine bms_pyengine" in html, f"exit {p.returncode}, {len(html)} chars")

    port = a.port
    app = subprocess.Popen([str(s.exe), "--port", str(port), "--no-browser"], cwd=str(bundle), env=s.env(),
                           stdout=open(work / "app.log", "wb"), stderr=subprocess.STDOUT)
    try:
        healthy = _wait_health(port)
        page = ""
        if healthy:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as r:
                page = r.read().decode("utf-8", errors="replace")
        lan_open = []
        for addr in _other_addresses():
            with socket.socket() as sk:
                sk.settimeout(1.0)
                if sk.connect_ex((addr, port)) == 0:
                    lan_open.append(addr)
        s.check("7 app on 127.0.0.1 only", healthy and "<html" in page.lower() and not lan_open,
                f"health {healthy}, open on {lan_open or 'no other address'}")
        if healthy and EDGE.is_file():
            text = _rendered_text(f"http://127.0.0.1:{port}/", work / "edge")
            missing = [p for p in PAGES if p not in text]
            s.check("7b the rendered app lists its seven pages (headless Edge)", not missing,
                    f"missing {missing}; page text {text[:200]!r}" if missing else "")
    finally:
        subprocess.run(["taskkill", "/PID", str(app.pid), "/T", "/F"], capture_output=True)

    left = [str(p.relative_to(s.home)) for p in s.home.rglob("*") if p.is_file()]
    s.check("8 nothing written into the user's profile", not left, ", ".join(left[:10]))
    failed = [n for n, ok, _ in s.results if not ok]
    print(f"{len(s.results) - len(failed)} / {len(s.results)} checks passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
    if not failed and not a.work:
        shutil.rmtree(work, ignore_errors=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
