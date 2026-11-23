"""Smoke check of the standalone bundle (after tools/standalone/build_standalone.ps1): the bundle alone, as on a PC
without MATLAB, MSVC or Python.

    py -3.12 -P tools/standalone/smoke_standalone.py [--bundle dist/bms_sils | --zip FILE] [--port 8765] [--work DIR]

The bundle is first copied into the work folder, as onto another PC, so that the built bundle stays as it was built
and a bundle that depends on the folder it was built in shows up. With --zip the bundle is unpacked from the zip that
build_standalone.ps1 -Zip wrote, after its SHA-256 was compared with the .sha256 file next to it: the check is then
of what a receiver gets. Every step runs bms_sils.exe with PATH reduced to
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
8. the adapter draft without MSVC (since 2026-11-23): without credentials the Claude API backend of the bundle says
   that credentials are missing (its package is in the bundle); then ``adapter-draft --backend api --toolchain clang``
   for firmware that includes a vendor header, with two pages of a PDF, against a stand-in for the Claude API on
   127.0.0.1 that this script runs (the address the bundle is given in ANTHROPIC_BASE_URL; no key, nothing leaves the
   PC, no model is asked): the stand-in receives the two pages as a PDF document in front of the text, the bundle
   builds the firmware alone and the draft with its clang, and the record names clang and the PDF as it went. Then
   the same draft through the command line backend (``--backend cli``), with a stand-in for the ``claude`` tool that
   this script builds with the clang of the bundle and puts on the PATH: the tool is started with its stream-json
   input, gets the two pages as a document block of one user message, and its answer becomes the draft; an answer
   for which the tool counted fewer input tokens than the pages need is not taken;
9. the DLL of that draft runs one Tier A scenario and the run says that nobody approved the adapter. The smoke check
   approves nothing: the approval of an adapter is a person's step;
10. the folder that stood for the user's profile is still empty;
11. the notices (checked first, before a step writes into the bundle): NOTICE.md names every data source that a cell
    model file of the bundle names, the source that is derived from foxBMS and the terms of the data; licenses/ holds
    the licence of Python, of the toolchain and of the bootloader, and a licence file for every package of its index.
Exit code 0 when every step passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
               if k.upper() not in ("PYTHONPATH", "PYTHONHOME", "BMS_CLANG_ROOT", "BMS_SILS_UI_DIR", "ANTHROPIC_API_KEY",
                                    "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "ANTHROPIC_BASE_URL")}
        env.update({"PATH": str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"),
                    "BMS_MATLAB_EXE": str(self.work / "no_matlab" / "matlab.exe"),
                    "BMS_VCVARS64": str(self.work / "no_msvc" / "vcvars64.bat"),
                    "USERPROFILE": str(self.home), "HOME": str(self.home),
                    "APPDATA": str(self.home / "AppData" / "Roaming"), "LOCALAPPDATA": str(self.home / "AppData" / "Local"),
                    "TEMP": str(self.temp), "TMP": str(self.temp), "PYTHONIOENCODING": "utf-8"})
        return env

    def exe_run(self, *args, timeout: int = 900, extra_env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([str(self.exe), *map(str, args)], cwd=str(self.bundle), env={**self.env(), **(extra_env or {})},
                              capture_output=True, timeout=timeout)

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


# ---------------------------------------------------------------------------------------- the adapter draft (step 8)
#: the firmware of step 8: the reference logic with an include of a vendor header, which no PC has
ADAPTER_FIRMWARE = REPO / "tests" / "fixtures" / "team_fw" / "broken_hal"
#: the answer the stand-in gives: a stand-in for the vendor header and the tick counter behind it (the prepared draft
#: of tests/python/test_adapter_ai.py). No model wrote it and no model is asked.
ADAPTER_ANSWER = {
    "summary": "The firmware includes stm32f4xx_hal.h and calls HAL_GetTick; a stand-in replaces both.",
    "mapping": {"step": "The firmware defines the entry itself.", "inputs": [], "outputs": [], "configuration": [],
                "state": "A tick counter in the stand-in.",
                "stand_ins": [{"header": "stand_ins/stm32f4xx_hal.h", "provides": "HAL_GetTick",
                               "why": "the vendor header does not exist on a PC"}],
                "excluded_sources": [], "gauge_registers": [], "gauge_settings": [], "assumptions": [], "open_questions": []},
    "files": [{"path": "stand_ins/stm32f4xx_hal.h", "purpose": "stand-in for the vendor header",
               "content": "#ifndef ADAPTER_STM32F4XX_HAL_H\n#define ADAPTER_STM32F4XX_HAL_H\n\n#include <stdint.h>\n\n"
                          "uint32_t HAL_GetTick(void);\n\n#endif\n"},
              {"path": "adapter_hal.c", "purpose": "the tick counter behind HAL_GetTick",
               "content": '#include "stm32f4xx_hal.h"\n\nstatic uint32_t s_tick_ms;\n\nuint32_t HAL_GetTick(void)\n{\n'
                          "    s_tick_ms += 100U;\n    return s_tick_ms;\n}\n"}],
    "platform_parts": [],
}


def _blank_pdf(pages: int) -> bytes:
    """A PDF of ``pages`` empty pages, written by hand: the check needs no package to make one."""
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [" + b" ".join(f"{3 + k} 0 R".encode("ascii") for k in range(pages))
            + f"] /Count {pages} >>".encode("ascii")]
    objs += [b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>" for _ in range(pages)]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode("ascii") + b"0000000000 65535 f \n"
    out += b"".join(f"{o:010d} 00000 n \n".encode("ascii") for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    return out


def _sse(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n".encode("utf-8")


class _ApiStandIn(BaseHTTPRequestHandler):
    """Stands in for the Messages endpoint of the Claude API on 127.0.0.1: it keeps every request it gets and answers
    with the events of a streamed message whose text is ``server.answer``. It asks no model."""

    def log_message(self, *_args):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("content-length") or 0))
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        self.server.requests.append({"path": self.path, "beta": self.headers.get("anthropic-beta"), "body": body})
        text = self.server.answer
        half = len(text) // 2
        events = [
            _sse("message_start", {"type": "message_start", "message": {
                "id": "msg_stand_in", "type": "message", "role": "assistant", "model": "stand-in", "content": [],
                "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0,
                          "cache_read_input_tokens": 0}}}),
            _sse("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}),
            _sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                         "delta": {"type": "text_delta", "text": text[:half]}}),
            _sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                         "delta": {"type": "text_delta", "text": text[half:]}}),
            _sse("content_block_stop", {"type": "content_block_stop", "index": 0}),
            _sse("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                                   "usage": {"output_tokens": 0}}),
            _sse("message_stop", {"type": "message_stop"}),
        ]
        self.send_response(200)
        self.send_header("content-type", "text/event-stream; charset=utf-8")
        self.send_header("cache-control", "no-cache")
        self.end_headers()
        for event in events:
            self.wfile.write(event)
        self.wfile.flush()
        self.close_connection = True


#: a stand-in for the claude command line tool, built with the clang of the bundle (step 8c): it keeps its arguments
#: (each followed by a zero byte) and what it read from its standard input in the folder BMS_SMOKE_TOOL_DIR names, and
#: answers with the lines of answer.jsonl in that folder. It asks no model.
TOOL_STAND_IN_C = r'''#include <fcntl.h>
#include <io.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static FILE *open_in(const char *dir, const char *name, const char *mode)
{
    char path[2048];
    snprintf(path, sizeof path, "%s\\%s", dir, name);
    return fopen(path, mode);
}

int main(int argc, char **argv)
{
    const char *dir = getenv("BMS_SMOKE_TOOL_DIR");
    FILE *f;
    int c, k;
    if (dir == NULL) return 9;
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
    f = open_in(dir, "arguments.bin", "wb");
    if (f == NULL) return 8;
    for (k = 1; k < argc; k++) { fwrite(argv[k], 1, strlen(argv[k]), f); fputc(0, f); }
    fclose(f);
    f = open_in(dir, "input.bin", "wb");
    if (f == NULL) return 8;
    while ((c = getchar()) != EOF) fputc(c, f);
    fclose(f);
    f = open_in(dir, "answer.jsonl", "rb");
    if (f == NULL) return 7;
    while ((c = fgetc(f)) != EOF) putchar(c);
    fclose(f);
    return 0;
}
'''


def _tool_answer(input_tokens: int) -> bytes:
    """The stream the stand-in for the tool writes: a line of its own, then the result with the prepared draft and
    the input tokens it says it counted."""
    result = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 2, "result": "",
              "structured_output": ADAPTER_ANSWER, "modelUsage": {"stand-in": {}},
              "usage": {"input_tokens": 2, "output_tokens": 100, "cache_read_input_tokens": 0,
                        "cache_creation_input_tokens": int(input_tokens)}}
    return (json.dumps({"type": "system", "subtype": "init"}) + "\n" + json.dumps(result) + "\n").encode("utf-8")


def _adapter_cli_steps(s: Smoke, work: Path, fw: Path, manual: Path) -> None:
    """Steps 8c and 8d (module docstring): the command line backend of the bundle with a stand-in for the tool."""
    name = "8c adapter draft in the bundle through the command line tool: a PDF as its pages in the tool's input"
    tool_dir = work / "tool_stand_in"
    tool_dir.mkdir()
    source = tool_dir / "stand_in.c"
    source.write_text(TOOL_STAND_IN_C, encoding="ascii", newline="\n")
    clang = next(iter(sorted((s.bundle / "toolchain").glob("*/bin/clang.exe"))), None)
    built = None if clang is None else subprocess.run(
        [str(clang), "--target=x86_64-w64-mingw32", "-O1", "-static", str(source), "-o", str(tool_dir / "claude.exe")],
        capture_output=True, env=s.env(), cwd=str(tool_dir), timeout=300)
    if built is None or built.returncode != 0 or not (tool_dir / "claude.exe").is_file():
        s.check(name, False, "the stand-in for the tool was not built with the clang of the bundle: "
                + ("no clang.exe under toolchain" if built is None else " ".join(_text(built).split())[-300:]))
        return
    env = {"PATH": f"{tool_dir}{os.pathsep}{s.env()['PATH']}", "BMS_SMOKE_TOOL_DIR": str(tool_dir)}
    command = ["-m", "bms_core", "adapter-draft", fw, "--send-sources", "--backend", "cli", "--toolchain", "clang",
               "--doc", f"{manual}#2-3"]
    (tool_dir / "answer.jsonl").write_bytes(_tool_answer(40_000))
    cli_work = work / "adapter_cli_work"
    p = s.exe_run(*command, "--work", cli_work, timeout=900, extra_env=env)
    out = _text(p)
    record_file = cli_work / "adapter_record.json"
    record = json.loads(record_file.read_text(encoding="utf-8")) if record_file.is_file() else {}
    sent = (record.get("documents") or [{}])[0]
    kept = cli_work / str(sent.get("file") or "missing")
    kept_bytes = kept.read_bytes() if kept.is_file() else b""
    arguments = (tool_dir / "arguments.bin").read_bytes().split(b"\0") if (tool_dir / "arguments.bin").is_file() else []

    def after(flag: bytes):
        return arguments[arguments.index(flag) + 1] if flag in arguments[:-1] else None

    try:
        message = json.loads((tool_dir / "input.bin").read_bytes())
        content = message["message"]["content"]
    except (OSError, ValueError, KeyError, TypeError):
        message, content = {}, []
    document = content[0] if content and isinstance(content[0], dict) else {}
    carried = base64.standard_b64decode(((document.get("source") or {}).get("data") or "").encode("ascii"))
    ok = (p.returncode == 0 and record.get("status") == "draft_built" and record.get("toolchain") == "clang"
          and (record.get("backend") or {}).get("backend") == "claude_cli"
          and b"-p" in arguments and after(b"--input-format") == b"stream-json" and after(b"--output-format") == b"stream-json"
          and b"--verbose" in arguments and after(b"--tools") == b"" and b"--no-session-persistence" in arguments
          and message.get("type") == "user" and [b.get("type") for b in content] == ["document", "text"]
          and document.get("title") == "documents/manual.pdf"
          and sent.get("kind") == "pdf_pages" and sent.get("sent_pages") == 2 and kept_bytes[:5] == b"%PDF-"
          and carried == kept_bytes and hashlib.sha256(kept_bytes).hexdigest() == sent.get("sha256")
          and "a draft built" in out)
    s.check(name, ok,
            f"exit {p.returncode}, status {record.get('status')}, backend {(record.get('backend') or {}).get('backend')}, "
            f"input format {after(b'--input-format')}, content {[b.get('type') for b in content]}, the PDF the tool got is "
            f"the one kept: {carried == kept_bytes and bool(kept_bytes)}" + ("" if ok else f": {' '.join(out.split())[-400:]}"))

    (tool_dir / "answer.jsonl").write_bytes(_tool_answer(900))                 # fewer than 1,000 a page for two pages
    dropped = work / "adapter_cli_dropped"
    p = s.exe_run(*command, "--work", dropped, timeout=900, extra_env=env)
    out = _text(p)
    record_file = dropped / "adapter_record.json"
    record = json.loads(record_file.read_text(encoding="utf-8")) if record_file.is_file() else {}
    s.check("8d an answer for which the tool counted too few input tokens for the pages is not taken",
            p.returncode == 3 and record.get("status") == "backend_error"
            and "the pages did not reach the model" in str(record.get("reason")) and not (dropped / "draft_build").exists(),
            f"exit {p.returncode}, status {record.get('status')}: {' '.join(str(record.get('reason') or out).split())[:200]}")


def _adapter_draft_steps(s: Smoke, work: Path, scenario: Path | None) -> None:
    """Steps 8 and 9 (module docstring)."""
    fw = work / "adapter_fw"
    shutil.copytree(ADAPTER_FIRMWARE, fw)
    manual = work / "manual.pdf"
    manual.write_bytes(_blank_pdf(3))
    command = ["-m", "bms_core", "adapter-draft", fw, "--send-sources", "--backend", "api", "--toolchain", "clang",
               "--doc", f"{manual}#2-3"]
    p = s.exe_run(*command, "--work", work / "adapter_no_key", timeout=300)
    out = _text(p)
    s.check("8a the Claude API backend is in the bundle and asks for credentials", p.returncode == 2
            and "no credentials for the Claude API were found" in out and "anthropic package is not installed" not in out
            and "sent as PDF pages (2 page(s)," in out and not (work / "adapter_no_key").exists(),
            " ".join(out.split())[-260:])

    server = ThreadingHTTPServer(("127.0.0.1", 0), _ApiStandIn)
    server.requests, server.answer = [], json.dumps(ADAPTER_ANSWER)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    adapter_work = work / "adapter_work"
    try:
        p = s.exe_run(*command, "--work", adapter_work, timeout=900,
                      extra_env={"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_address[1]}",
                                 "ANTHROPIC_API_KEY": "no-key-the-stand-in-on-127.0.0.1-answers"})
    finally:
        server.shutdown()
    out = _text(p)
    record_file = adapter_work / "adapter_record.json"
    record = json.loads(record_file.read_text(encoding="utf-8")) if record_file.is_file() else {}
    sent = (record.get("documents") or [{}])[0]
    kept = adapter_work / str(sent.get("file") or "missing")
    kept_bytes = kept.read_bytes() if kept.is_file() else b""
    requests = [r for r in server.requests if r["body"] is not None]
    content = requests[0]["body"]["messages"][0]["content"] if requests else []
    document = content[0] if content and isinstance(content, list) and isinstance(content[0], dict) else {}
    carried = base64.standard_b64decode(((document.get("source") or {}).get("data") or "").encode("ascii"))
    builds = {}
    for folder in ("plain_build", "draft_build"):
        rec = adapter_work / folder / "build_record.json"
        builds[folder] = json.loads(rec.read_text(encoding="utf-8")) if rec.is_file() else {}
    ok = (p.returncode == 0 and record.get("status") == "draft_built" and record.get("toolchain") == "clang"
          and len(requests) == 1 and requests[0]["path"].startswith("/v1/messages")
          and [b.get("type") for b in content] == ["document", "text"] and document.get("title") == "documents/manual.pdf"
          and (document.get("source") or {}).get("media_type") == "application/pdf"
          and sent.get("kind") == "pdf_pages" and sent.get("pages") == "2-3" and sent.get("sent_pages") == 2
          and kept_bytes[:5] == b"%PDF-" and carried == kept_bytes and hashlib.sha256(kept_bytes).hexdigest() == sent.get("sha256")
          and builds["plain_build"].get("status") == "build_failed" and builds["draft_build"].get("status") == "ok"
          and all(str((b.get("compiler") or {}).get("name", "")).startswith("clang ") for b in builds.values())
          and "every build of this adapter is made with clang" in out and "a draft built" in out)
    s.check("8b adapter draft in the bundle: clang builds, the API backend, a PDF as its pages", ok,
            f"exit {p.returncode}, status {record.get('status')}, toolchain {record.get('toolchain')}, requests "
            f"{len(requests)}, content {[b.get('type') for b in content] if isinstance(content, list) else type(content).__name__}, "
            f"document {sent.get('kind')} pages {sent.get('pages')}, the PDF the stand-in got is the one kept: "
            f"{carried == kept_bytes and bool(kept_bytes)}, builds "
            f"{ {k: (v.get('status'), (v.get('compiler') or {}).get('name')) for k, v in builds.items()} }"
            + ("" if ok else f": {' '.join(out.split())[-400:]}"))

    _adapter_cli_steps(s, work, fw, manual)

    dll = adapter_work / "draft_build" / "bms_dut_v2.dll"
    if scenario is None or not dll.is_file():
        s.check("9 the draft DLL runs and says that nobody approved the adapter", False,
                "no scenario of step 4 or no draft DLL of step 8")
        return
    p = s.exe_run("-m", "bms_core", "run", scenario, "--reqset", REQSET, "--dut-params", "dut/dut_params_v2.json", "--dll",
                  dll, "--out", work / "adapter_run", timeout=300)
    out = _text(p)
    s.check("9 the draft DLL runs and says that nobody approved the adapter", p.returncode in (0, 1)
            and "NOT approved" in out and any(v in out for v in ("PASS", "FAIL", "INCONCLUSIVE")),
            f"exit {p.returncode}: " + " ".join(out.split())[:240])


_DOI = re.compile(r"10\.\d{4,9}/[A-Za-z0-9._/-]+")


def notice_problems(bundle: Path) -> list:
    """What is missing in the notices of a bundle (step 11), as sentences; [] when nothing is. NOTICE.md names every
    DOI that a cell model file of the bundle names, the source that is derived from foxBMS and the licence of the
    data; licenses/ holds the licence of Python, of the toolchain and of the bootloader; every package of the index
    has a licence file there, and the index says of none that it has no licence text."""
    problems = []
    notice = bundle / "NOTICE.md"
    text = notice.read_text(encoding="utf-8") if notice.is_file() else ""
    if not text:
        problems.append("no NOTICE.md in the bundle")
    named = {m.rstrip(".,)") for f in sorted((bundle / "engine" / "plant").glob("*.json"))
             for m in _DOI.findall(f.read_text(encoding="utf-8"))}
    if not named:
        problems.append("no cell model file with a data source in engine/plant")
    problems += [f"NOTICE.md does not name the source {doi} of a cell model file" for doi in sorted(named) if doi not in text]
    for words in ("foxBMS", "BSD-3-Clause", "CC BY 4.0", "creativecommons.org/licenses/by/4.0", "no licence file"):
        if text and words not in text:
            problems.append(f"NOTICE.md does not say {words!r}")
    licenses = bundle / "licenses"
    for name in ("Python-LICENSE.txt", "llvm-mingw-LICENSE.TXT", "THIRD_PARTY.md", "third_party.json"):
        if not (licenses / name).is_file():
            problems.append(f"licenses/{name} is missing")
    try:
        index = json.loads((licenses / "third_party.json").read_text(encoding="ascii"))
    except (OSError, ValueError):
        index = {"packages": [], "missing": ["the index"]}
    if len(index.get("packages") or []) < 20:
        problems.append(f"the index of the packages lists {len(index.get('packages') or [])} packages")
    if index.get("missing"):
        problems.append(f"the index says that these have no licence text: {', '.join(index['missing'])}")
    if not any(str(e.get("name", "")).lower() == "pyinstaller" for e in index.get("packages") or []):
        problems.append("the index does not list PyInstaller, whose bootloader starts the bundle")
    for entry in index.get("packages") or []:
        absent = [f for f in entry.get("files") or [] if not (licenses / f).is_file()]
        if absent or not entry.get("files"):
            problems.append(f"{entry.get('name')}: " + (f"{len(absent)} listed licence file(s) are not in licenses/" if absent
                                                        else "no licence file"))
    soc = bundle / "dut" / "examples" / "afe_host_i2c" / "firmware" / "soc_counting.c"
    if not soc.is_file() or "SPDX-License-Identifier: BSD-3-Clause" not in soc.read_text(encoding="utf-8", errors="replace"):
        problems.append("the source that is derived from foxBMS does not carry its licence notice")
    return problems


def _from_zip(zip_file: Path, work: Path) -> tuple:
    """(the bundle folder unpacked from ``zip_file`` into ``work``, a sentence about the hash check). The zip holds one
    folder bms_sils; the file <zip>.sha256 next to it names the SHA-256 the zip must have."""
    import zipfile

    digest = hashlib.sha256()
    with zip_file.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    side = Path(str(zip_file) + ".sha256")
    said = side.read_text(encoding="ascii").split()[0].lower() if side.is_file() else ""
    with zipfile.ZipFile(zip_file) as z:
        z.extractall(work)
    return work / "bms_sils", (digest.hexdigest() == said, f"SHA-256 {digest.hexdigest()[:16]}..., the .sha256 file says "
                               f"{said[:16] + '...' if said else 'nothing (no such file)'}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bundle", default=str(REPO / "dist" / "bms_sils"))
    ap.add_argument("--zip", default=None, help="check this zip of the bundle (build_standalone.ps1 -Zip) in place of the "
                                                "folder: its SHA-256 against the .sha256 file next to it, and the bundle "
                                                "as it comes out of the zip")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--work", default=None, help="a new folder for the outputs (default: a new temporary folder)")
    a = ap.parse_args(argv)
    work = Path(a.work).resolve() if a.work else Path(tempfile.mkdtemp(prefix="bms_sils_smoke_"))
    work.mkdir(parents=True, exist_ok=True)
    bundle = work / "bms_sils"
    if a.zip:
        source = Path(a.zip).resolve()
        if not source.is_file():
            print(f"[FAIL] zip: {source} is no file")
            return 1
        bundle, (same, said) = _from_zip(source, work)
        s = Smoke(bundle, work)
        s.check("the zip has the SHA-256 its .sha256 file names", same, said)
        s.check("bundle unpacked from the zip", s.exe.is_file(), f"{source} -> {bundle}")
    else:
        source = Path(a.bundle).resolve()
        if not (source / "bms_sils.exe").is_file():
            print(f"[FAIL] bundle: no bms_sils.exe in {source}")
            return 1
        shutil.copytree(source, bundle)
        s = Smoke(bundle, work)
        s.check("bundle copied to another folder", s.exe.is_file(), f"{source} -> {bundle}")
    print(f"work folder: {work}", flush=True)
    if not s.exe.is_file():
        return 1
    missing = notice_problems(bundle)                       # before any step writes into the bundle folder
    s.check("11 notices: NOTICE.md and the licence files of every part", not missing, "; ".join(missing[:6]))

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

    _adapter_draft_steps(s, work, next(iter(sorted(gen.rglob("*.yaml"))), None))

    left = [str(p.relative_to(s.home)) for p in s.home.rglob("*") if p.is_file()]
    s.check("10 nothing written into the user's profile", not left, ", ".join(left[:10]))
    failed = [n for n, ok, _ in s.results if not ok]
    print(f"{len(s.results) - len(failed)} / {len(s.results)} checks passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
    if not failed and not a.work:
        shutil.rmtree(work, ignore_errors=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
