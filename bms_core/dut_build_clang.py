"""Firmware DLLs built with the bundled clang of llvm-mingw: the second toolchain of the DUT build (chosen by name).

The contract is the one of ``bms_core.dut_build``: the sources into ``<out>/<name>.dll`` and ``<out>/build_record.json``
(``bms_sils.dut_build_record/1``), with the same statuses, reason codes and checks in the same order (the inputs, a
modified copy of the interface header, the compile with the interface header force-included, the entry defined in the
objects, the internal state, the optional entries and their export file, the signature probe, the link, the exports).
The builder class is the platform's own; only the steps that call the compiler differ:

* compile: ``clang --target=x86_64-w64-mingw32`` with the warnings as errors that MSVC reports under ``/W4 /WX``
  too (WARNING_ERRORS, each with the MSVC warning it stands for; since builder 1.2.0, in place of ``-Wall -Wextra
  -Werror``): firmware that the MSVC build accepts builds here, and what only clang would report stays a warning in
  the log. The optimisation and floating-point rules are those of ``/O2 /fp:precise`` (``-O2 -ffp-contract=off
  -fno-fast-math``; no strict aliasing and wrapping signed overflow, which MSVC code relies on in practice), the
  interface header comes with ``-include`` (``/FI``) and the included headers are read from the dependency file
  (``-MD``, as ``/showIncludes``). MSVC warning pragmas in team sources are tolerated (clang does not know them and
  says nothing); a warning such a pragma hides from MSVC is still reported here;
* signature probe: every source preprocessed (``-E``) with the interface header included and its diagnostic pragmas
  removed (``#pragma clang|GCC diagnostic``, ``#pragma warning``, ``_Pragma``, ``__pragma``); an old-style (K&R)
  definition of the entry in that text fails, and the text must compile. A definition of the entry that conflicts with
  the header is a hard error of clang, which no pragma switches off;
* link: ``-shared -static`` with the export file (lld) and ``--no-insert-timestamp``: the DLL needs only KERNEL32 and the
  Windows C runtime (``api-ms-win-crt-*``), and two builds of the same inputs are byte-identical.
* a build with coverage (``coverage=True``, 2026-11-22; the Python engine asks for it when a job wants coverage and the
  firmware is built with clang): the sources compiled with ``-fprofile-instr-generate -fcoverage-mapping
  -fcoverage-mcdc`` and linked with the profile runtime of LLVM, without its start-up code (a one-line object defines
  ``__llvm_profile_runtime``, so the DLL writes no file when it is loaded or unloaded); the export file adds the three
  entries with which the caller resets the counters and writes the profile of one run (PROFILE_EXPORTS). The counters
  and records of the instrumentation are no internal state of the firmware and are not listed as such. The record
  holds the block ``coverage`` (tool, flags, exports); a build without coverage is unchanged.

The toolchain is named by ``tools/standalone/toolchain.json``; its folder is ``BMS_CLANG_ROOT``, else ``toolchain/<folder>``
next to the executable of a standalone bundle, else ``<parent of the repository>/_toolchains/<folder>``. The output
goes to folders of its own (default ``build/clang/<target>``), never to the MSVC build folders.

Command line: ``python -m bms_core.dut_build_clang build-examples [--out DIR] [--targets v2,afe_host_i2c]`` and
``python -m bms_core.dut_build_clang build --source F [--source F] [--include D] --out DIR [--entry E] [--name N]
[--coverage]``.
Exit codes as ``bms_core.dut_build``: 0 every build ok, 3 a build or interface check failed, 2 a usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence, Union

from . import dut_build as db

ROOT = db.ROOT
TOOLCHAIN_FILE = ROOT / "tools" / "standalone" / "toolchain.json"
ENV_CLANG_ROOT = "BMS_CLANG_ROOT"
#: 1.3.0 (2026-11-24): the firmware's own files of an adapter build are compiled with their warnings counted and none
#: of them an error (OWN_WARNING_FLAGS, record "warn_only"), as the platform builder does since 1.6.0; every other
#: build is what it was. 1.2.0 (2026-11-23): the warnings that are errors are those MSVC reports too (WARNING_ERRORS),
#: in place of -Wall -Wextra -Werror; the code a build makes is unchanged. 1.1.0 (2026-11-22): builds with coverage
BUILDER_VERSION = "1.3.0"
TARGET = "x86_64-w64-mingw32"
#: The warnings of clang that are errors of a build, each with the warning or error of MSVC under /W4 /WX /TC it
#: stands for. The rule (2026-11-23): what the MSVC build accepts, this build accepts too. Until then the build made
#: every warning of -Wall -Wextra an error. Measured on 217 small C constructs with MSVC 19.44 and clang 23.1.5, the
#: two builds then disagreed on 88: clang alone refused 43 (a static variable that is set and never read, an unused
#: static function, a switch that does not name every value of an enum, a byte built from two shifts, ...), so
#: firmware that builds with MSVC did not build here. Now a warning is an error only when MSVC refuses the same
#: construct: clang alone refuses 2 of the 217, both of them text that only MSVC knows (a warning pragma of MSVC
#: that hides a warning, __forceinline after static), and MSVC alone refuses 36, for which clang has no warning that
#: would not also refuse code MSVC takes (a narrowing conversion without a cast, an unused local, unreachable code,
#: a nameless struct, syntax of GCC). tests/fixtures/compiler_parity/cases.json holds the constructs with what each
#: compiler says, and tests/python/test_dut_build_clang.py compiles every one with both. What only clang would
#: report stays a warning in build.log. docs/standalone.md lists the differences that are left.
WARNING_ERRORS = (
    ("unused-parameter", "C4100"), ("unused-label", "C4102"), ("unused-value", "C4552"), ("unused-comparison", "C4553"),
    ("literal-conversion", "C4244"), ("constant-conversion", "C4305"), ("shorten-64-to-32", "C4244, C4267"),
    ("implicit-float-conversion", "C4244, C4305"),
    ("sign-compare", "C4018, C4389"), ("string-compare", "C4130"), ("enum-compare", "C5287"),
    ("pointer-integer-compare", "C4047"), ("parentheses", "C4706, C4554"), ("duplicate-decl-specifier", "C4114"),
    ("implicit-function-declaration", "C4013"), ("implicit-int", "C4431"), ("return-type", "C4715"),
    ("return-mismatch", "C4033, C4098"), ("sometimes-uninitialized", "C4701"), ("uninitialized", "C4700"),
    ("return-stack-address", "C4172"), ("pointer-sign", "C4057"), ("incompatible-pointer-types", "C4133"),
    ("incompatible-function-pointer-types", "C4113"), ("pointer-to-int-cast", "C4311"), ("int-to-pointer-cast", "C4312"),
    ("int-conversion", "C4047"), ("incompatible-pointer-types-discards-qualifiers", "C4090"),
    ("shift-count-overflow", "C4293"), ("shift-count-negative", "C4293"), ("integer-overflow", "C4307"),
    ("division-by-zero", "C2124"), ("macro-redefined", "C4005"), ("#warnings", "C1021"), ("format", "C4473, C4477"),
    ("zero-length-array", "C4200"), ("vla", "C2057"), ("pointer-arith", "C2036"), ("gnu-statement-expression", "C2059"),
)
#: Warnings inside those groups that MSVC does not report for the same construct: they stay warnings
WARNING_ONLY = ("logical-op-parentheses", "bitwise-op-parentheses", "logical-not-parentheses", "parentheses-equality",
                "dangling-else", "bitwise-conditional-parentheses", "bitfield-constant-conversion",
                "implicit-int-float-conversion", "format-security", "format-zero-length", "nonnull")
WARNING_FLAGS = tuple(f"-Werror={w}" for w, _msvc in WARNING_ERRORS) + tuple(f"-Wno-error={w}" for w in WARNING_ONLY)
#: The warning flags of a firmware source of an adapter build (``warn_only`` of the platform builder), in place of
#: WARNING_FLAGS: the same warnings are reported, so that they can be counted, and none of them is an error.
#: ``-Wno-error=`` also takes back the errors that clang makes of some of them by itself (a call of a function that
#: no header declares, an int where a pointer is meant), which MSVC without /WX only warns about: what the MSVC build
#: of an adapter accepts, this build accepts too.
OWN_WARNING_FLAGS = (tuple(f"-W{w}" for w, _msvc in WARNING_ERRORS)
                     + tuple(f"-Wno-error={w}" for w, _msvc in WARNING_ERRORS))
#: The warnings in the firmware's own files that a person reads first (bms_core.dut_build.WARNINGS_TO_READ_FIRST), by
#: the flag clang names them with
WARNINGS_TO_READ_FIRST = tuple(f"-W{w}" for w in (
    "implicit-function-declaration", "implicit-int", "int-conversion", "incompatible-pointer-types",
    "incompatible-function-pointer-types", "pointer-to-int-cast", "int-to-pointer-cast", "uninitialized",
    "sometimes-uninitialized", "return-type", "return-mismatch"))
FP_RULES = ("-ffp-contract=off", "-fno-fast-math", "-fno-strict-aliasing", "-fwrapv")
DEFAULT_OPT_FLAGS = ("-O2",) + FP_RULES
LINK_FLAGS = ("-shared", "-static", "-Wl,--no-insert-timestamp")
DEFAULT_OUT = ROOT / "build" / "clang"
# a build with coverage (module docstring)
COVERAGE_FLAGS = ("-fprofile-instr-generate", "-fcoverage-mapping", "-fcoverage-mcdc")
COVERAGE_LINK_FLAGS = ("-fprofile-instr-generate",)
PROFILE_EXPORTS = ("__llvm_profile_set_filename", "__llvm_profile_reset_counters", "__llvm_profile_write_file")
PROFILE_OBJECT_PREFIXES = ("__profc_", "__profd_", "__profbm_", "__profvp_", "__llvm_", "__covrec_")
PROFILE_RUNTIME_SOURCE = ("/* Written by bms_core/dut_build_clang.py for a build with coverage: defining this symbol leaves\n"
                          "   out the start-up code of the LLVM profile runtime, so the DLL writes no profile file by itself;\n"
                          "   the caller writes the profile of a run with __llvm_profile_write_file. */\n"
                          "int __llvm_profile_runtime = 0;\n")

_MARKER_FLAGS_RE = re.compile(r'^([ \t]*#[ \t]*\d+[ \t]+"(?:[^"\\]|\\.)*")(?:[ \t]+\d+)+[ \t]*$', re.M)
_DIAG_PRAGMA_RE = re.compile(r"^[ \t]*#[ \t]*pragma[ \t]+(?:clang|GCC)[ \t]+diagnostic\b.*$", re.M)
_CLANG_DIAG_RE = re.compile(r"^(?P<file>[A-Za-z]:[^:]*|[^:]+):(?P<line>\d+):(?:\d+:)?\s*(?P<sev>fatal error|error|warning):"
                            r"\s*(?P<msg>.*?)(?:\s*\[(?P<flag>-W[^\]]*)\])?\s*$")
_TOOL_DIAG_RE = re.compile(r"^(?P<file>(?:[A-Za-z]:)?[^:]*?(?:ld\.lld|lld|clang)(?:\.exe)?):\s*(?P<sev>error|warning):\s*(?P<msg>.*)$")


class ClangMissing(db.ToolchainMissing):
    """The clang of llvm-mingw was not found."""


def toolchain_info() -> dict:
    """tools/standalone/toolchain.json: the llvm-mingw release this build expects."""
    try:
        return json.loads(TOOLCHAIN_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def root_candidates() -> list[Path]:
    info = toolchain_info()
    folder = str(info.get("folder") or "")
    out = []
    if os.environ.get(ENV_CLANG_ROOT):
        out.append(Path(os.environ[ENV_CLANG_ROOT]))
    if folder:
        if getattr(sys, "frozen", False):
            out.append(Path(sys.executable).resolve().parent / "toolchain" / folder)
        out.append(ROOT.parent / "_toolchains" / folder)
    return out


def find_clang() -> Optional[Path]:
    """The clang executable of the first candidate folder that has one, or None."""
    for root in root_candidates():
        exe = root / "bin" / "clang.exe"
        if exe.is_file():
            return exe
    return None


@dataclass
class ClangToolchain:
    root: Path
    clang: Path
    version: str
    release: str
    env: dict

    @property
    def cl(self) -> Path:          # the attribute the platform builder calls its compiler by
        return self.clang

    def system_include_dirs(self) -> list[str]:
        dirs = [self.root / "include", self.root / TARGET / "include", self.root / "lib", self.root / "generic-w64-mingw32"]
        return [os.path.normcase(os.path.normpath(str(d))) for d in dirs]

    def describe(self) -> dict:
        return {"name": f"clang {self.version} (llvm-mingw {self.release}, {TARGET})", "path": db._posix(self.clang),
                "version": self.version, "release": self.release, "target": TARGET, "root": db._posix(self.root)}


_TOOLCHAIN: Optional[ClangToolchain] = None


def get_clang_toolchain(refresh: bool = False) -> ClangToolchain:
    """The clang toolchain (cached). Raises ClangMissing with the folders that were tried."""
    global _TOOLCHAIN
    if _TOOLCHAIN is not None and not refresh:
        return _TOOLCHAIN
    exe = find_clang()
    if exe is None:
        tried = ", ".join(db._posix(p) for p in root_candidates()) or "no folder (tools/standalone/toolchain.json unreadable)"
        raise ClangMissing(f"clang of llvm-mingw not found (tried {tried}); set {ENV_CLANG_ROOT} to the folder of the "
                           f"release that tools/standalone/toolchain.json names")
    root = exe.parent.parent
    env = dict(os.environ)
    env["PATH"] = str(exe.parent) + os.pathsep + env.get("PATH", "")
    rc, out = db._run([exe, "--version"], root, env)
    m = re.search(r"clang version (\d+\.\d+\.\d+)", out)
    if rc != 0 or not m:
        raise ClangMissing(f"{db._posix(exe)} does not run ({out.strip()[:200]})")
    _TOOLCHAIN = ClangToolchain(root=root, clang=exe, version=m.group(1),
                                release=str(toolchain_info().get("release") or "unknown"), env=env)
    return _TOOLCHAIN


def translate_flags(flags: Union[str, Sequence[str], None]) -> list[str]:
    """The optimisation flags of a build: the clang words of the MSVC flags a DUT descriptor may name (/O1 /O2 /Od,
    /fp:precise, /utf-8, /D...), plus the fixed floating-point rules. ValueError for any other flag, as the platform
    builder refuses the flags it sets itself."""
    if flags is None:
        return list(DEFAULT_OPT_FLAGS)
    words = flags.split() if isinstance(flags, str) else list(flags)
    out: list = []
    for w in words:
        if w in ("/O1", "-O1"):
            out.append("-O1")
        elif w in ("/O2", "-O2"):
            out.append("-O2")
        elif w in ("/Od", "-O0"):
            out.append("-O0")
        elif w in ("/fp:precise", "/utf-8"):
            continue                          # the rules of FP_RULES; clang reads UTF-8 sources
        elif re.fullmatch(r"[/-]D[A-Za-z_]\w*(=\S*)?", w):
            out.append("-D" + w[2:])
        else:
            raise ValueError(f"the flag {w!r} has no clang form in this builder (allowed: /O1 /O2 /Od /fp:precise "
                             f"/utf-8 /D<name>[=value])")
    return out + list(FP_RULES)


def parse_clang_diagnostics(text: str) -> list:
    """The diagnostics of clang and lld as Diagnostic records; ``code`` is the warning flag (-Wfoo) or "clang"/"lld"."""
    diags = []
    for ln in text.splitlines():
        ln = ln.rstrip()
        m = _CLANG_DIAG_RE.match(ln)
        if m:
            flag = (m.group("flag") or "").split(",")[-1]
            diags.append(db.Diagnostic(file=m.group("file"), line=int(m.group("line")), severity=m.group("sev"),
                                       code=flag or "clang", message=m.group("msg"), raw=ln))
            continue
        m = _TOOL_DIAG_RE.match(ln)
        if m:
            tool = "lld" if "lld" in m.group("file") else "clang"
            diags.append(db.Diagnostic(file=m.group("file"), line=None, severity=m.group("sev"), code=tool,
                                       message=m.group("msg"), raw=ln))
    return diags


def clang_text(d) -> str:
    """One English line for a clang or lld diagnostic (clang writes English, so its own text is kept)."""
    if d is None:
        return "see build.log"
    where = Path(d.file).name if d.file and d.code not in ("lld", "clang") or d.line else (Path(d.file).name if d.file else "")
    if d.line is not None:
        where = f"{where}({d.line})"
    sev = d.severity + (f" [{d.code}]" if d.code.startswith("-W") else "") + (" (treated as error)" if d.severity == "warning" else "")
    return db._one_line(f"{where + ': ' if where else ''}{sev}: {d.message}", 300)


def _first(diags) -> Optional[object]:
    diags = list(diags)
    errors = [d for d in diags if d.severity in ("error", "fatal error")]
    return (errors or diags or [None])[0]


class _ClangBuilder(db._Builder):
    """The platform builder with the compiler steps of clang (module docstring)."""

    read_first_codes = WARNINGS_TO_READ_FIRST

    def __init__(self, sources, include_dirs, out_dir, name, entry, interface_header, def_file, opt, coverage=False,
                 warn_only=None):
        super().__init__(sources, include_dirs, out_dir, name, entry, interface_header, def_file, list(opt),
                         warn_only=warn_only)
        self.coverage = bool(coverage)
        cov = COVERAGE_FLAGS if self.coverage else ()
        self.compile_flags = [f"--target={TARGET}", *WARNING_FLAGS, *opt, *cov] + (
            ["-include", str(self.ih)] if self.ih else [])
        self.clang_link_flags = LINK_FLAGS + (COVERAGE_LINK_FLAGS if self.coverage else ())
        self.rec["flags"] = " ".join(self.compile_flags[:-2] if self.ih else self.compile_flags) + (
            f" -include {db._posix(self.ih)}" if self.ih else "")
        if self.warn_only_dir is not None:
            own = self.own_flags(self.compile_flags)
            self.rec["warn_only"]["flags"] = " ".join(own[:-2] if self.ih else own) + (
                f" -include {db._posix(self.ih)}" if self.ih else "")
        self.rec["link_flags"] = " ".join(self.clang_link_flags) + (f" {db._posix(self.df)}" if self.df else "")
        self.rec["builder"] = {"module": "bms_core.dut_build_clang", "version": BUILDER_VERSION,
                               "platform_builder": db.BUILDER_VERSION}
        if self.coverage:
            self.rec["coverage"] = {"tool": "llvm", "flags": list(COVERAGE_FLAGS), "link_flags": list(COVERAGE_LINK_FLAGS),
                                    "exports": list(PROFILE_EXPORTS),
                                    "runtime": "LLVM profile runtime without its start-up code (__llvm_profile_runtime "
                                               "defined by the build); the caller writes the profile of a run"}

    # -- a build with coverage ---------------------------------------------------------------------------------
    def find_internal_state(self, objs: list) -> dict:
        """As the platform builder; the counters and records of the coverage instrumentation are left out."""
        found = super().find_internal_state(objs)
        if self.coverage:
            found["objects"] = [o for o in found["objects"] if not str(o.get("name", "")).startswith(PROFILE_OBJECT_PREFIXES)]
        return found

    def write_export_file(self) -> Optional[tuple]:
        """As the platform builder; a build with coverage then gets an export file of its own: the entries of the
        export file the build would use (the platform's, the one written for the optional entries or the caller's),
        and the three entries of the profile runtime (PROFILE_EXPORTS)."""
        problem = super().write_export_file()
        if problem is not None or not self.coverage:
            return problem
        path = self.out_dir / f"{self.name}.def"
        if self.df is not None:
            try:
                lines = Path(self.df).read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError as e:
                return (db.STATUS_BUILD_FAILED, f"build failed: the export file {db._posix(self.df)} could not be read "
                        f"({e.strerror or e})", db.DUT_BUILD_FAILED)
            if not any(re.match(r"\s*EXPORTS\b", ln) for ln in lines):
                lines.append("EXPORTS")
        else:
            lines = [f"LIBRARY {self.name}", "EXPORTS", f"    {self.entry}"]
        lines = ["; Export list written by bms_core/dut_build_clang.py for a build with coverage: the entries of the",
                 "; build's export file and the entries of the LLVM profile runtime the caller needs.",
                 *[ln for ln in lines if not ln.lstrip().startswith(";")], *[f"    {s}" for s in PROFILE_EXPORTS]]
        try:
            path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
        except OSError as e:
            return (db.STATUS_BUILD_FAILED, f"build failed: the export file {db._posix(path)} could not be written "
                    f"({e.strerror or e})", db.DUT_BUILD_FAILED)
        self.df = path
        self.rec["def_file"] = {"path": db._posix(self.df), "sha256": db._sha256_file(self.df), "generated": True}
        return None

    def profile_runtime_object(self, objdir: Path) -> Optional[Path]:
        """The one-line object of a build with coverage (PROFILE_RUNTIME_SOURCE), or None when it did not compile."""
        src = objdir / "zz_profile_runtime.c"
        obj = objdir / "zz_profile_runtime.o"
        src.write_text(PROFILE_RUNTIME_SOURCE, encoding="ascii", newline="\n")
        rc, _out = self.run_tool([self.tc.clang, f"--target={TARGET}", "-O2", "-c", str(src), "-o", str(obj)], objdir,
                                 "compile the profile runtime switch")
        return obj if rc == 0 and obj.is_file() else None

    # -- the compiler ------------------------------------------------------------------------------------------
    def own_flags(self, flags: list) -> list:
        """The compile flags of a firmware source of an adapter build: the warnings counted, none an error."""
        rest = [f for f in flags if f not in WARNING_FLAGS]
        return rest[:1] + list(OWN_WARNING_FLAGS) + rest[1:]

    def run_tool(self, args: list, cwd: Path, title: str) -> tuple[int, str]:
        rc, out = db._run(args, cwd, self.tc.env)
        shown = [ln for ln in out.splitlines()]
        self.log.append(f"$ {' '.join(str(a) for a in args)}\n" + "\n".join(shown) + f"\n[{title}: exit {rc}]")
        self.tool_output += [ln for ln in shown if ln.strip()]
        return rc, out

    def _read_deps(self, dep: Path) -> None:
        try:
            text = dep.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        body = text.split(":", 1)[1] if ":" in text.split("\n", 1)[0][2:] else text
        body = body.replace("\\\r\n", " ").replace("\\\n", " ")
        sysdirs = self.tc.system_include_dirs()
        for tok in re.findall(r"(?:[^\s\\]|\\ )+", body):
            p = tok.replace("\\ ", " ")
            if not p.lower().endswith((".h", ".hpp", ".inc")):
                continue
            norm = os.path.normcase(os.path.normpath(p))
            if not any(norm.startswith(s.rstrip("\\") + "\\") for s in sysdirs):
                self.included.setdefault(norm, p)

    def compile_all(self, force_include: bool, objdir: Path):
        objdir.mkdir(parents=True, exist_ok=True)
        flags = list(self.compile_flags)
        if not force_include and self.ih is not None:
            flags = flags[:-2]
        incs = [a for d in self.includes for a in ("-I", str(d))]
        ok, diags, objs = True, [], []
        for i, src in enumerate(self.sources):
            obj = objdir / f"{i:02d}_{src.stem}.o"
            dep = objdir / f"{i:02d}_{src.stem}.d"
            own = src in self.warn_only            # a firmware source of an adapter build: warnings counted, none an error
            rc, out = self.run_tool([self.tc.clang, *(self.own_flags(flags) if own else flags), *incs, "-MD", "-MF", str(dep),
                                     "-c", str(src), "-o", str(obj)],
                                    objdir, f"compile {src.name}" + ("" if force_include else " without -include"))
            found, stop = parse_clang_diagnostics(out), False
            if own:
                found, stop = self._count_own(src, found, force_include)
            diags += found
            if force_include and dep.is_file():
                self._read_deps(dep)
            if rc != 0 or not obj.is_file() or stop:
                ok = False
            objs.append(obj)
        return ok, diags, objs

    def preprocess(self, i: int, src: Path, pdir: Path, title: str) -> tuple:
        """``clang -E`` of one source with the interface header included: (unit, origin, pragmas removed, output),
        as the platform builder's preprocess gives them."""
        pdir.mkdir(parents=True, exist_ok=True)
        pre = pdir / f"{i:02d}_{src.stem}.i"
        incs = [a for d in self.includes for a in ("-I", str(d))]
        rc, out = self.run_tool([self.tc.clang, *self.compile_flags, *incs, "-E", str(src), "-o", str(pre)], pdir,
                                f"{title}: preprocess {src.name}")
        if rc != 0 or not pre.is_file():
            return None, [], 0, out
        text = pre.read_bytes().decode("latin-1").replace("\r\n", "\n")
        text = _MARKER_FLAGS_RE.sub(r"\1", text)
        unit, origin = db.preprocessed_line_map(text)
        n_diag = len(_DIAG_PRAGMA_RE.findall(unit))
        unit = _DIAG_PRAGMA_RE.sub("", unit)
        unit, removed = db.strip_warning_pragmas(unit)
        return unit, origin, removed + n_diag, out

    def classify_compile_failure(self, diags_fi: list) -> tuple:
        if self.ih is not None:
            entry_re = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(self.entry) + r"(?![A-Za-z0-9_])")
            for d in diags_fi:
                if "without a prototype" in d.message and entry_re.search(d.raw):
                    return self.old_style_failure(db._where(d.file, d.line))
            where = self.old_style_in_sources()
            if where:
                return self.old_style_failure(where)
            conflicts = [d for d in diags_fi if d.severity in ("error", "fatal error")
                         and re.search(r"conflicting types|redefinition|incompatible redeclaration", d.message)
                         and entry_re.search(d.message)]
            if conflicts:
                return (db.STATUS_INTERFACE_FAILED,
                        f"interface check failed: the definition of {self.entry} does not match its declaration in the "
                        f"platform interface header {self.ih.name}: {clang_text(conflicts[0])}", db.DUT_INTERFACE)
            plain_ok, diags_plain, _ = self.compile_all(False, self.tmp / "plain")
            if plain_ok:
                seen = {(os.path.normcase(d.file), d.line, d.message) for d in diags_plain}
                new = [d for d in diags_fi if (os.path.normcase(d.file), d.line, d.message) not in seen] or diags_fi
                return (db.STATUS_INTERFACE_FAILED,
                        f"interface check failed: the sources compile on their own but not against the platform "
                        f"interface header {self.ih.name} (force-included): {clang_text(_first(new))}", db.DUT_INTERFACE)
        return db.STATUS_BUILD_FAILED, "build failed: " + clang_text(_first(diags_fi)), db.DUT_BUILD_FAILED

    def interface_probe(self) -> Optional[tuple]:
        """Signature check that no pragma can switch off (module docstring)."""
        pdir = self.tmp / "probe"
        removed = 0
        for i, src in enumerate(self.sources):
            unit, origin, n_removed, out = self.preprocess(i, src, pdir, "interface probe")
            if unit is None:
                return (db.STATUS_INTERFACE_FAILED, f"interface check failed: {src.name} could not be preprocessed for "
                        f"the signature check: {clang_text(_first(parse_clang_diagnostics(out)))}", db.DUT_INTERFACE)
            removed += n_removed
            uses = db.find_symbol_uses(unit, self.entry)
            if uses["old_style"]:
                return self.old_style_failure(db._origin_where(origin, uses["old_style"][0], src.name))
            unit_path = pdir / f"{i:02d}_probe.c"
            unit_path.write_bytes(unit.encode("latin-1"))
            # a firmware source of an adapter build was compiled with what clang makes an error by itself as a warning
            # (OWN_WARNING_FLAGS), and the probe takes it the same way. A conflicting definition of the entry is no
            # warning of any group: it stays an error here
            own = [f for f in OWN_WARNING_FLAGS if f.startswith("-Wno-error=")] if src in self.warn_only else []
            rc, out = self.run_tool([self.tc.clang, f"--target={TARGET}", "-w", *own, *self.opt, "-c", unit_path.name, "-o",
                                     str(pdir / (unit_path.stem + ".o"))], pdir, f"interface probe: compile {src.name}")
            if rc != 0:
                d = _first(parse_clang_diagnostics(out))
                if d is not None and d.line and 0 < d.line <= len(origin) and origin[d.line - 1][0]:
                    d = db.Diagnostic(file=origin[d.line - 1][0], line=origin[d.line - 1][1], severity=d.severity,
                                      code=d.code, message=d.message, raw=d.raw)
                return (db.STATUS_INTERFACE_FAILED, f"interface check failed: the signature check could not compile "
                        f"{src.name} after its diagnostic pragmas were removed: {clang_text(d)}", db.DUT_INTERFACE)
        self.rec["interface_probe"] = {"sources": len(self.sources), "warning_pragmas_ignored": removed,
                                       "warnings_as_errors": [], "hidden_conflicts_elsewhere": [],
                                       "method": "clang -E with the interface header included, diagnostic pragmas "
                                                 "removed, old-style text check, the text recompiled; a conflicting "
                                                 "definition of the entry is a hard error of clang"}
        return None

    def classify_link_failure(self, out: str, objs: list) -> tuple:
        diags = parse_clang_diagnostics(out)
        for d in diags:
            m = re.search(r"undefined symbol:\s*(\S+)", d.message)
            if m and m.group(1) == self.entry:
                return (db.STATUS_INTERFACE_FAILED, f"interface check failed: the export file lists {self.entry}, but no "
                        f"source defines it ({clang_text(d)})", db.DUT_INTERFACE)
        return db.STATUS_BUILD_FAILED, "link failed: " + clang_text(_first(diags)), db.DUT_BUILD_FAILED

    # -- the build ---------------------------------------------------------------------------------------------
    def run(self):
        try:
            problem = self.clean_previous()
            if problem:
                return self.finish(db.STATUS_BUILD_FAILED, f"build failed: {problem}", db.DUT_BUILD_FAILED)
            problem = self.check_inputs()
            if problem:
                return self.finish(*problem)
            try:
                self.tc = get_clang_toolchain()
            except db.ToolchainMissing as e:
                return self.finish(db.STATUS_TOOLCHAIN_MISSING, f"C compiler not found: {e}", db.DUT_BUILD_FAILED)
            self.rec["compiler"] = self.tc.describe()
            if self.ih is not None:
                copies = db.modified_interface_copies(self.ih, self.headers)
                if copies:
                    return self.finish(db.STATUS_INTERFACE_FAILED,
                                       f"interface check failed: {db._posix(copies[0])} carries the include guard of the "
                                       f"platform interface header {self.ih.name} but differs from it in code; the build "
                                       f"force-includes the platform header, so make the copy identical or remove it",
                                       db.DUT_INTERFACE)
            self.tmp = Path(tempfile.mkdtemp(prefix=".dut_build_tmp_", dir=str(self.out_dir)))
            ok, diags, objs = self.compile_all(True, self.tmp / "obj")
            self.note_own_warnings()
            if not ok:
                return self.finish(*self.classify_compile_failure(diags))
            problem = self.check_entry_defined(objs)
            if problem:
                return self.finish(*problem)
            self.rec["internal_state"] = self.find_internal_state(objs)
            for check in (self.check_optional_entries, self.write_export_file):
                problem = check()
                if problem:
                    return self.finish(*problem)
            self.rec["link_flags"] = " ".join(self.clang_link_flags) + (f" {db._posix(self.df)}" if self.df else "")
            if self.ih is not None:
                problem = self.interface_probe()
                if problem:
                    return self.finish(*problem)
            link_dir = self.tmp / "link"
            link_dir.mkdir()
            tmp_dll = link_dir / self.dll_path.name
            link_objs = list(objs)
            if self.coverage:
                switch = self.profile_runtime_object(self.tmp / "obj")
                if switch is None:
                    return self.finish(db.STATUS_BUILD_FAILED, "build failed: the switch of the profile runtime of a build "
                                       "with coverage did not compile", db.DUT_BUILD_FAILED)
                link_objs.append(switch)
            args = [self.tc.clang, f"--target={TARGET}", *self.clang_link_flags, "-o", str(tmp_dll),
                    *[str(o) for o in link_objs]]
            if self.df is not None:
                args.append(str(self.df))
            rc, out = self.run_tool(args, link_dir, "link")
            if rc != 0 or not tmp_dll.is_file() or tmp_dll.stat().st_size == 0:
                return self.finish(*self.classify_link_failure(out, objs))
            problem = self.check_dll(tmp_dll)
            if problem:
                return self.finish(*problem)
            for key in self.optional:
                symbol = db.OPTIONAL_ENTRIES[key]["symbol"]
                if symbol not in self.exports:
                    return self.finish(db.STATUS_INTERFACE_FAILED, f"interface check failed: the DLL does not export the "
                                       f"{key} entry {symbol} (exports: {', '.join(self.exports) or 'none'})",
                                       db.DUT_INTERFACE)
            self.record_fault_entries()
            note = db.internal_state_note(self.rec["internal_state"] or {}, where="build")
            if note:
                self.notes.append(note)
            data = tmp_dll.read_bytes()
            self.rec["dll"] = {"path": db._posix(self.dll_path), "sha256": db._sha256_bytes(data), "size": len(data),
                               "machine": db.PE_MACHINES.get(self.machine, hex(self.machine)), "exports": self.exports}
            sig = (f"defined with the signature of {self.ih.name} and exported" if self.ih is not None
                   else "exported (signature not checked: no interface header)")
            result = self.finish(db.STATUS_OK, f"built {self.dll_path.name} from {len(self.sources)} source file(s) with "
                                 f"clang {self.tc.version}; {self.entry} is {sig}", None, dll=self.dll_path)
            try:
                os.replace(tmp_dll, self.dll_path)
            except OSError as e:
                self.rec["dll"] = None
                db._try_unlink(self.dll_path)
                return self.finish(db.STATUS_BUILD_FAILED, f"build failed: the new DLL could not be moved to "
                                   f"{db._posix(self.dll_path)} ({e.strerror or e})", db.DUT_BUILD_FAILED)
            return result
        except Exception as e:  # noqa: BLE001 - an internal error must still leave a record, never a DLL
            self.log.append(traceback.format_exc())
            self.rec["dll"] = None
            db._try_unlink(self.dll_path)
            return self.finish(db.STATUS_BUILD_FAILED, f"build failed: internal error of the DUT builder "
                               f"({type(e).__name__}: {e})", db.DUT_BUILD_FAILED)
        finally:
            if self.tmp is not None:
                shutil.rmtree(self.tmp, ignore_errors=True)


def build_dut_clang(sources: Sequence[Union[str, Path]], include_dirs: Sequence[Union[str, Path]],
                    out_dir: Union[str, Path], *, name: str = db.DEFAULT_NAME, entry: str = db.DEFAULT_ENTRY,
                    interface_header: Union[str, Path, None] = db.DEFAULT_INTERFACE_HEADER,
                    def_file: Union[str, Path, None] = db.DEFAULT_DEF_FILE,
                    flags: Union[str, Sequence[str], None] = None, coverage: bool = False,
                    warn_only: Union[str, Path, None] = None) -> "db.BuildResult":
    """As ``bms_core.dut_build.build_dut``, with clang (module docstring). ``flags``: the MSVC flags of a DUT descriptor
    (translate_flags). ``coverage``: a build with the coverage instrumentation of LLVM (module docstring).
    ``warn_only``: as for ``build_dut``, the folder of the firmware's own files in the build of firmware with a drafted
    adapter; a source under it is compiled with OWN_WARNING_FLAGS and its warnings are counted in the record."""
    stem = db._check_name(name)
    if not re.fullmatch(r"[A-Za-z_]\w*", entry or ""):
        raise ValueError(f"entry must be a C identifier, got {entry!r}")
    if interface_header is None and entry == db.DEFAULT_ENTRY:
        raise ValueError(f"the v2 entry {db.DEFAULT_ENTRY} is always built against the platform interface header")
    opt = translate_flags(flags)
    if warn_only is not None and not Path(warn_only).is_dir():
        raise ValueError(f"warn_only names the folder of the firmware's own files; {db._posix(warn_only)} is no folder")
    out = Path(os.path.abspath(out_dir))
    if out.exists() and not out.is_dir():
        raise ValueError(f"the output folder {db._posix(out)} exists and is not a folder")
    out.mkdir(parents=True, exist_ok=True)
    with db._out_dir_lock(out):
        return _ClangBuilder(sources, include_dirs, out, stem, entry, interface_header, def_file, opt,
                             coverage=coverage, warn_only=warn_only).run()


# ---------------------------------------------------------------------------------------------- the examples
EXAMPLES = {
    "v1": {"out": "dut", "name": "bms_protection", "entry": "bms_protection_caller_step", "def": "tools/bms_protection.def",
           "header": "dut/Core/Inc/bms_protection.h", "sources": ["dut/Core/Src/bms_protection.c"],
           "includes": ["dut/Core/Inc"]},
    "v2": {"out": "dut_v2", "name": "bms_dut_v2", "entry": "bms_dut_step_v2", "def": "tools/bms_dut_v2.def",
           "header": "dut/interface/bms_dut_v2.h", "sources": ["dut/examples/protection_v2/bms_protection_v2.c"],
           "includes": ["dut/interface"]},
    "v1_as_v2": {"out": "dut_v1_as_v2", "name": "bms_dut_v2", "entry": "bms_dut_step_v2", "def": "tools/bms_dut_v2.def",
                 "header": "dut/interface/bms_dut_v2.h", "sources": ["dut/Core/Src/bms_protection.c", "dut/adapters/v1_to_v2.c"],
                 "includes": ["dut/Core/Inc", "dut/interface"]},
    "afe_host_i2c": {"out": "dut_afe_host_i2c", "name": "bms_dut_v2", "entry": "bms_dut_step_v2",
                     "def": "tools/bms_dut_v2.def", "header": "dut/interface/bms_dut_v2.h",
                     "desc": "dut/dut_afe_host_i2c_example.json"},
    "gauge_host_smbus": {"out": "dut_gauge_host_smbus", "name": "bms_dut_v2", "entry": "bms_dut_step_v2",
                         "def": "tools/bms_dut_v2.def", "header": "dut/interface/bms_dut_v2.h",
                         "desc": "dut/dut_gauge_host_smbus_example.json"},
}


def build_example(target: str, out_root: Path = DEFAULT_OUT, *, coverage: bool = False):
    """One example of EXAMPLES into ``<out_root>/<out>``; ``coverage``: a build with coverage (module docstring)."""
    spec = EXAMPLES[target]
    flags = None
    if spec.get("desc"):
        desc = json.loads((ROOT / spec["desc"]).read_text(encoding="utf-8"))
        sources, includes = desc["sources"], desc.get("include_dirs", [])
        flags = desc.get("flags")
    else:
        sources, includes = spec["sources"], spec["includes"]
    return build_dut_clang([ROOT / s for s in sources], [ROOT / d for d in includes], Path(out_root) / spec["out"],
                           name=spec["name"], entry=spec["entry"], interface_header=ROOT / spec["header"],
                           def_file=ROOT / spec["def"], flags=flags, coverage=coverage)


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bms_core.dut_build_clang", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("build-examples", help="build the example DUTs of the platform with clang")
    ex.add_argument("--out", default=str(DEFAULT_OUT))
    ex.add_argument("--targets", default=",".join(EXAMPLES))
    b = sub.add_parser("build", help="build sources into a DUT DLL with clang")
    b.add_argument("--source", action="append", required=True)
    b.add_argument("--include", action="append", default=[])
    b.add_argument("--out", required=True)
    b.add_argument("--entry", default=db.DEFAULT_ENTRY)
    b.add_argument("--name", default=db.DEFAULT_NAME)
    b.add_argument("--flags", default=None, help="the MSVC flags of a descriptor, as one string")
    b.add_argument("--coverage", action="store_true", help="a build with the coverage instrumentation of LLVM")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "build-examples":
            targets = [t.strip() for t in a.targets.split(",") if t.strip()]
            unknown = [t for t in targets if t not in EXAMPLES]
            if unknown:
                print(f"unknown target(s) {', '.join(unknown)} ({', '.join(EXAMPLES)})")
                return 2
            results = [(t, build_example(t, Path(a.out))) for t in targets]
        else:
            results = [("build", build_dut_clang(a.source, a.include, a.out, entry=a.entry, name=a.name, flags=a.flags,
                                                 coverage=a.coverage))]
    except ValueError as e:
        print(f"usage error: {e}")
        return 2
    code = 0
    for t, res in results:
        print(f"[{'ok' if res.ok else res.status}] {t}: {res.reason}")
        if res.ok:
            print(f"  dll: {db._posix(res.dll)}  sha256 {res.record['dll']['sha256']}")
        else:
            code = 3
    return code


if __name__ == "__main__":
    sys.exit(main())
