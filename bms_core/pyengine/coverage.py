"""Code coverage of the firmware in a run of the Python engine: LLVM source-based coverage of a DLL built with clang for
coverage (bms_core.dut_build_clang, ``coverage=True``).

The engine sets the counters of the DLL to zero before the run (Firmware.coverage_start) and has it write its profile
after the last tick. ``measure`` turns the profile into the ``coverage`` block of result.json with the tools of the same
llvm-mingw release:

* ``llvm-profdata merge -sparse``: ``coverage/dut.profdata``;
* ``llvm-cov export -summary-only`` over the job's sources: per source file the executed and total lines, regions,
  branches (each condition taken true and taken false), MC/DC conditions and functions;
* ``llvm-cov show -format=html``: ``coverage/llvm/index.html``, the sources with their counts;
* the DLL itself is copied to ``coverage/dut.dll``: the profile describes that binary, so the run folder keeps what a
  union of several runs needs (``union``).

The block names its tool (``"tool": "llvm"``): these numbers are counted otherwise than those of Simulink Coverage
(statement, decision, condition, MC/DC) and are never merged with them. A run whose DLL has no instrumentation (a build
with MSVC) gets a block with the status ``error`` that says so; the coverage is information, never part of a verdict.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

TOOL = "llvm"
METRICS = (("line", "lines"), ("region", "regions"), ("branch", "branches"), ("mcdc", "mcdc"), ("function", "functions"))
METRICS_TEXT = ("LLVM source-based coverage (clang -fprofile-instr-generate -fcoverage-mapping -fcoverage-mcdc): line, "
                "region, branch (each condition taken true and taken false), MC/DC, function")
UNION_FILE = "coverage_union_llvm.json"
TIMEOUT_S = 300


class CoverageError(RuntimeError):
    """A step of the coverage tools failed."""


def _tools() -> tuple:
    from bms_core.dut_build_clang import get_clang_toolchain
    bindir = Path(get_clang_toolchain().clang).parent
    tools = (bindir / "llvm-profdata.exe", bindir / "llvm-cov.exe")
    for p in tools:
        if not p.is_file():
            raise CoverageError(f"{p.name} is not in {bindir}")
    return tools


def _run(args: list, cwd: Path) -> str:
    try:
        proc = subprocess.run([str(a) for a in args], cwd=str(cwd), capture_output=True, timeout=TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CoverageError(f"{Path(str(args[0])).name} did not run: {e}") from None
    if proc.returncode != 0:
        lines = (proc.stderr or proc.stdout).decode("utf-8", errors="replace").strip().splitlines()
        raise CoverageError(f"{Path(str(args[0])).name} {args[1]} failed (exit {proc.returncode})"
                            + (f": {lines[-1]}" if lines else ""))
    return proc.stdout.decode("utf-8", errors="replace")


def _norm(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def file_rows(export: dict, sources: list) -> list:
    """The rows of the coverage block from ``llvm-cov export -summary-only``: one per source of the job that the profile
    covers, in the order of the sources, each metric as {"executed", "total"}."""
    by_path = {}
    for f in ((export.get("data") or [{}])[0].get("files") or []):
        by_path[_norm(f.get("filename", ""))] = f.get("summary") or {}
    rows = []
    for src in sources:
        summary = by_path.get(_norm(src))
        if summary is None:
            continue
        row = {"file": Path(src).name}
        for key, name in METRICS:
            m = summary.get(name) or {}
            row[key] = {"executed": int(m.get("covered", 0)), "total": int(m.get("count", 0))}
        rows.append(row)
    return rows


def summarise(cov_dir: Path, sources: list, profiles: list, *, prefix: str) -> dict:
    """Merge ``profiles`` (raw or indexed) into ``cov_dir/dut.profdata`` and describe them against ``cov_dir/dut.dll``:
    the rows of the sources and the HTML pages in ``cov_dir/llvm``. ``prefix``: the path of ``cov_dir`` in the block."""
    profdata_exe, cov_exe = _tools()
    cov_dir = Path(cov_dir)
    profdata, dll = cov_dir / "dut.profdata", cov_dir / "dut.dll"
    _run([profdata_exe, "merge", "-sparse", *profiles, "-o", profdata], cov_dir)
    srcs = [str(Path(s)) for s in sources]
    export = json.loads(_run([cov_exe, "export", "-format=text", "-summary-only", "-instr-profile", profdata, dll, *srcs],
                             cov_dir))
    rows = file_rows(export, srcs)
    if not rows:
        raise CoverageError("the profile covers none of the job's sources")
    html = cov_dir / "llvm"
    shutil.rmtree(html, ignore_errors=True)
    _run([cov_exe, "show", "-format=html", "-output-dir", html, "-show-branches=count", "-show-mcdc", "-instr-profile",
          profdata, dll, *srcs], cov_dir)
    return {"status": "ok", "tool": TOOL, "files": rows, "html": f"{prefix}llvm/index.html",
            "profile": f"{prefix}dut.profdata", "binary": f"{prefix}dut.dll", "metrics": METRICS_TEXT}


def measure(fw, dll: Path, out_dir: Path, sources: list, toolchain: str) -> dict:
    """The ``coverage`` block of a run whose job wants coverage (module docstring); never raises."""
    if not fw.instrumented:
        return {"status": "error", "tool": TOOL,
                "error": f"not measured: the firmware DLL of this run ({toolchain} build) has no coverage "
                         f"instrumentation; the Python engine measures code coverage with the clang build (toolchain "
                         f"clang)"}
    cov_dir = Path(out_dir) / "coverage"
    try:
        raw = cov_dir / "dut.profraw"
        if not fw.coverage_write(raw):
            raise CoverageError("the profile runtime of the DLL did not write the profile of the run")
        shutil.copyfile(dll, cov_dir / "dut.dll")
        block = summarise(cov_dir, sources, [raw], prefix="coverage/")
        raw.unlink()
        return block
    except (CoverageError, OSError, ValueError) as e:
        return {"status": "error", "tool": TOOL, "error": str(e)}


def _sha_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def union(run_dirs: list, out: Path) -> dict:
    """The union of the LLVM coverage of several runs of one firmware build: ``out/coverage_union_llvm.json`` and the
    HTML pages in ``out/llvm``. Runs without LLVM coverage are left out and counted; runs of other DLLs are refused,
    since a profile describes one binary. Raises CoverageError."""
    used, skipped = [], []
    for d in (Path(p) for p in run_dirs):
        try:
            res = json.loads((d / "result.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            skipped.append(d.name)
            continue
        cov = res.get("coverage") or {}
        if (cov.get("tool") == TOOL and cov.get("status") == "ok" and (d / "coverage" / "dut.profdata").is_file()
                and (d / "coverage" / "dut.dll").is_file()):
            used.append((d, res))
        else:
            skipped.append(d.name)
    if not used:
        raise CoverageError("none of the given runs has LLVM coverage (Python engine runs of a clang build with coverage)")
    shas = sorted({_sha_file(d / "coverage" / "dut.dll") for d, _ in used})
    if len(shas) > 1:
        raise CoverageError(f"the runs called {len(shas)} different firmware DLLs (sha256 "
                            f"{', '.join(s[:12] for s in shas)}): a union needs runs of one build")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(used[0][0] / "coverage" / "dut.dll", out / "dut.dll")
    sources = [str(s) for s in (used[0][1].get("dut") or {}).get("sources") or []]
    block = summarise(out, sources, [d / "coverage" / "dut.profdata" for d, _ in used], prefix="")
    block.update({"runs": [str(d.resolve()) for d, _ in used], "n_runs": len(used), "skipped_runs": skipped,
                  "dll_sha256": shas[0], "created": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    (out / UNION_FILE).write_text(json.dumps(block, indent=2), encoding="utf-8")
    return block


def union_file(out: Path) -> Optional[Path]:
    p = Path(out) / UNION_FILE
    return p if p.is_file() else None
