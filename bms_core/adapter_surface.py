"""What a firmware copy needs from its vendor library, read from the diagnostics of the bundled clang (2026-11-27).

Firmware written for a microcontroller includes headers of its vendor's library that a PC does not have. Which of
their functions, types, constants and struct members the firmware really uses is the work list of a host adapter.
The scan by name of bms_core.adapter_intake guesses it from the text; this module asks the compiler:

* :func:`left_out` names the files a host build leaves out by rule: the file that defines ``main`` (or ``hal_entry``
  of Renesas FSP), whose endless loop never returns (an adapter runs a copy of it split in two), and the start-up,
  interrupt, clock and system-call files a CubeMX project generates. These were the files that all 21 adapters a
  person approved until 2026-11-27 left out.
* :func:`library_needs` parses the files of the build (the file of ``main`` included, as its split copy is built)
  with ``clang -fsyntax-only``. A vendor header the copy does not hold is given as a stand-in in a temporary folder
  that is filled round by round: first empty, then with a placeholder for every type name the compiler did not know
  (``typedef int T;``) until no new type comes up, then with every other name it did not know (an enumerator) until
  no new name comes up. The types come first so that a local variable of a vendor type is declared before the
  identifiers are counted. The compiler then names the functions that are called and not declared, the type names,
  the other names (macros, constants, objects of the library) and the members of the vendor structs the firmware
  uses, each with its places.

Nothing is built, nothing is written into the firmware folder, and no model is asked. The placeholders serve the
parse only; what the stand-ins really declare comes from the tables of the platform (bms_core.adapter_rules). The
result is a work list for the person and for those tables, not a judgment: a name in a branch of ``#if`` that is
not compiled, and a macro that only ``#if`` reads, are not seen.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Mapping, Optional, Sequence

#: files of a CubeMX project that a host build leaves out (start-up glue, interrupt handlers, system calls)
GENERATED_LEFT_OUT = (
    (re.compile(r"(?i)^.*_hal_msp\.c$"), "the MSP initialisation of the HAL (pins, clocks and interrupts of the MCU)"),
    (re.compile(r"(?i)^.*_it\.c$"), "the interrupt handlers of the MCU (the platform calls the firmware's callbacks)"),
    (re.compile(r"(?i)^syscalls\.c$"), "the system calls of the C library of the MCU"),
    (re.compile(r"(?i)^sysmem\.c$"), "the heap of the C library of the MCU"),
    (re.compile(r"(?i)^system_\w+\.c$"), "the clock start-up of the MCU"),
)
#: the functions a firmware starts in; the file that defines one is left out and built as a split copy
ENTRY_FUNCTIONS = ("main", "hal_entry")
PLACES_KEPT = 3
MAX_ROUNDS = 12

_COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
_STRING = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'')
_DIAG = re.compile(r"^(?P<file>.*?):(?P<line>\d+):(?P<col>\d+): (?P<kind>fatal error|error): (?P<msg>.*)$")
_HEADER = re.compile(r"'([^']+)' file not found")
_FUNCTION = re.compile(r"call to undeclared (?:library )?function '(\w+)'")
_TYPE = re.compile(r"unknown type name '(\w+)'")
_IDENT = re.compile(r"use of undeclared identifier '(\w+)'")
_MEMBER = re.compile(r"member reference base type '(?:(?:const|volatile) )*(\w+)'")
_MEMBER_AT = re.compile(r"\s*(?:->|\.)\s*(\w+)")
#: an undeclared name that is a type by its form: a placeholder typedef, not an enumerator
_TYPE_LIKE = re.compile(r"(TypeDef|_t|_Type|_Regs)$")
#: what follows an undeclared name that begins a declaration (``Name var;``, ``Name *p = x;``, ``Name a[4];``):
#: in C only a type can stand there (2026-12-01)
_DECLARES = rb"\s*(?:\*\s*)*[A-Za-z_]\w*\s*(?:;|=(?!=)|\[|,)"
#: what may stand before such a name in its line: nothing, the end of a statement or of a block, or the opening of
#: a for statement, then storage classes and qualifiers
_DECLARATION_START = rb"(?:^|[{};]|\bfor\s*\()\s*(?:(?:static|const|volatile|extern|register|auto)\s+)*$"


class SurfaceError(Exception):
    """The scan could not run (no clang, a timeout, an unreadable file)."""


def _blank(text: str) -> str:
    """The text with comments and string literals blanked out (line numbers kept)."""
    keep_lines = lambda m: re.sub(r"[^\n]", " ", m.group(0))  # noqa: E731
    return _STRING.sub(keep_lines, _COMMENT.sub(keep_lines, text))


def entry_file(files: Mapping[str, str]) -> Optional[dict]:
    """The file that defines the function the firmware starts in: {"path", "function", "line"}, or None. ``files``
    maps the relative path of every .c and .h file to its text; the first file in sorted order wins."""
    for path in sorted(p for p in files if p.lower().endswith(".c")):
        text = _blank(files[path])
        for name in ENTRY_FUNCTIONS:
            m = re.search(rf"(?m)^[ \t]*(?:int|void)[ \t]+{name}[ \t]*\([^;{{]*\)\s*\{{", text)
            if m:
                return {"path": path, "function": name, "line": text.count("\n", 0, m.start()) + 1}
    return None


def left_out(files: Mapping[str, str]) -> list:
    """The firmware .c files a host build leaves out by rule, as [{"path", "why"}] in sorted order."""
    out = []
    entry = entry_file(files)
    for path in sorted(p for p in files if p.lower().endswith(".c")):
        name = path.replace("\\", "/").rsplit("/", 1)[-1]
        if entry and path == entry["path"]:
            out.append({"path": path, "why": f"defines {entry['function']}() with the endless loop of the firmware; the "
                                             "adapter builds a copy of it split into a start-up and one pass of the loop"})
            continue
        for rx, why in GENERATED_LEFT_OUT:
            if rx.match(name):
                out.append({"path": path, "why": why})
                break
    return out


def _declares(m, name: str, lines: dict) -> bool:
    """Whether the undeclared name of a diagnostic begins a declaration in its line (2026-12-01): a type the
    compiler took for an identifier, as for a local of a vendor type whose name has no suffix of a type
    (``DL_MCAN_TxBufElement tx_msg;`` of TI DriverLib). The column of clang counts bytes."""
    path = Path(m.group("file"))
    if path not in lines:
        try:
            lines[path] = path.read_bytes().splitlines()
        except OSError:
            lines[path] = []
    k, col = int(m.group("line")) - 1, int(m.group("col")) - 1
    text = lines[path][k] if 0 <= k < len(lines[path]) else b""
    if re.search(_DECLARATION_START, text[:col]) is None:
        return False
    return re.match(re.escape(name.encode("ascii", "replace")) + _DECLARES, text[col:]) is not None


def _clang_version(clang: Path) -> str:
    try:
        p = subprocess.run([str(clang), "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SurfaceError(f"the clang compiler did not start ({e})") from None
    return (p.stdout.splitlines() or ["clang"])[0].strip()


def _parse(clang: Path, sources: Sequence[Path], include_dirs: Sequence[Path], stubs: Path, timeout_s: float) -> str:
    cmd = [str(clang), "-fsyntax-only", "-std=c11", "-ferror-limit=0", "-fno-color-diagnostics",
           "-fno-caret-diagnostics", "-w", "-I", str(stubs)]
    for d in include_dirs:
        cmd += ["-I", str(d)]
    cmd += [str(s) for s in sources]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout_s)
    except subprocess.TimeoutExpired:
        raise SurfaceError(f"the scan with clang took longer than {timeout_s:.0f} s") from None
    except OSError as e:
        raise SurfaceError(f"the clang compiler did not start ({e})") from None
    return p.stderr


def _write_stubs(stubs: Path, headers: set, types: set, idents: set) -> None:
    if not headers:
        return
    first = sorted(headers)[0]
    body = "".join(f"typedef int {t};\n" for t in sorted(types))
    if idents:
        body += "enum {\n" + "".join(f"    {n},\n" for n in sorted(idents)) + "};\n"
    for h in headers:
        p = stubs / h
        p.parent.mkdir(parents=True, exist_ok=True)
        text = (f"#ifndef SURFACE_PLACEHOLDERS\n#define SURFACE_PLACEHOLDERS\n{body}#endif\n" if h == first
                else f'#include "{Path(first).name if Path(first).parent == Path(".") else first}"\n')
        p.write_text(text, encoding="ascii", newline="\n")


def library_needs(root, files: Sequence[str], *, clang=None, timeout_s: float = 120.0,
                  headers: Optional[Sequence[str]] = None) -> dict:
    """The names the .c files ``files`` (relative to ``root``) use and do not declare. The folders of ``headers``
    (relative paths) are on the include path; without ``headers``, every folder of ``root`` that holds a .h file.
    Returns::

        {"tool": "clang", "clang": <version line>, "files": [...], "missing_headers": [...],
         "functions":   [{"name", "calls", "where": ["path:line", ...]}],
         "types":       [{"name", "uses", "where"}],
         "identifiers": [{"name", "uses", "where"}],
         "members":     [{"type", "member", "uses"}],
         "unresolved":  ["path:line: message", ...],     # other errors of the last round (at most 20)
         "rounds": n, "seconds": t}

    SurfaceError when clang is not there or does not answer."""
    if clang is None:
        from bms_core import dut_build_clang
        clang = dut_build_clang.find_clang()
    if clang is None:
        raise SurfaceError("the bundled clang compiler is not on this PC (set BMS_CLANG_ROOT)")
    root = Path(root)
    sources = [root / f for f in files]
    for s in sources:
        if not s.is_file():
            raise SurfaceError(f"{s} is not a file")
    include_dirs = (sorted({(root / h).parent for h in headers}) if headers is not None
                    else sorted({p.parent for p in root.rglob("*.h")}))
    started = time.monotonic()
    version = _clang_version(Path(clang))
    headers: set = set()
    found = {"function": {}, "type": {}, "identifier": {}}

    def place_of(m) -> str:
        path = Path(m.group("file"))
        try:
            rel = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = path.name
        return f"{rel}:{m.group('line')}"

    def note(kind: str, name: str, place: str) -> None:
        entry = found[kind].setdefault(name, {"name": name, "uses": 0, "where": []})
        entry["uses"] += 1
        if len(entry["where"]) < PLACES_KEPT and place not in entry["where"]:
            entry["where"].append(place)

    rounds = 0
    lines: dict = {}
    with tempfile.TemporaryDirectory(prefix="bms_surface_") as tmp:
        stubs = Path(tmp)
        phase = "types"
        while True:
            rounds += 1
            if rounds > MAX_ROUNDS:
                break
            _write_stubs(stubs, headers, set(found["type"]), set(found["identifier"]))
            stderr = _parse(Path(clang), sources, include_dirs, stubs, timeout_s)
            known_types, known_idents = set(found["type"]), set(found["identifier"])
            new = 0
            for line in stderr.splitlines():
                m = _DIAG.match(line)
                if not m:
                    continue
                msg = m.group("msg")
                h = _HEADER.search(msg)
                if h:
                    new += h.group(1) not in headers
                    headers.add(h.group(1))
                    continue
                t = _TYPE.search(msg)
                i = _IDENT.search(msg)
                if t or (i and (_TYPE_LIKE.search(i.group(1)) or _declares(m, i.group(1), lines))):
                    name = (t or i).group(1)
                    if name not in known_types:            # counted in the round that first names it
                        new += name not in found["type"]
                        note("type", name, place_of(m))
                elif i and phase == "names" and i.group(1) not in known_idents:
                    new += i.group(1) not in found["identifier"]
                    note("identifier", i.group(1), place_of(m))
            if new:
                continue
            if phase == "types":
                phase = "names"
                continue
            break
        # the last round, read in full: the functions and the members
        _write_stubs(stubs, headers, set(found["type"]), set(found["identifier"]))
        stderr = _parse(Path(clang), sources, include_dirs, stubs, timeout_s)
    members: dict = {}
    unresolved = []
    texts: dict = {}
    for line in stderr.splitlines():
        m = _DIAG.match(line)
        if not m:
            continue
        path = Path(m.group("file"))
        place = place_of(m)
        msg = m.group("msg")
        g = _FUNCTION.search(msg)
        if g:
            note("function", g.group(1), place)
        else:
            g = _MEMBER.search(msg)
            if g:
                if path not in texts:
                    try:
                        texts[path] = path.read_text(encoding="utf-8", errors="replace").splitlines()
                    except OSError:
                        texts[path] = []
                lines = texts[path]
                k, col = int(m.group("line")) - 1, int(m.group("col")) - 1
                mm = _MEMBER_AT.match(lines[k][col:]) if 0 <= k < len(lines) else None
                key = (g.group(1), mm.group(1) if mm else "?")
                members[key] = members.get(key, 0) + 1
            elif len(unresolved) < 20:
                unresolved.append(f"{place}: {msg}")
    return {"tool": "clang", "clang": version, "files": [Path(f).as_posix() for f in files],
            "missing_headers": sorted(headers),
            "functions": [dict(v, calls=v.pop("uses")) for _, v in sorted(found["function"].items())],
            "types": [v for _, v in sorted(found["type"].items())],
            "identifiers": [v for _, v in sorted(found["identifier"].items())],
            "members": [{"type": t, "member": n, "uses": c} for (t, n), c in sorted(members.items())],
            "unresolved": unresolved, "rounds": rounds, "seconds": round(time.monotonic() - started, 2)}


def scan_copy(root, files: Mapping[str, str], *, clang=None, timeout_s: float = 120.0) -> dict:
    """:func:`left_out` and :func:`library_needs` for a firmware copy: the files that stay in the build and the file
    of the entry function are parsed, with the folders of the headers of ``files`` on the include path (a vendor
    library that ``files`` leaves out, as bms_core.dut_build.firmware_texts does for a workspace, is not found there).
    Returns {"left_out": [...], "entry": {...} | None, "needs": {...}}."""
    out = left_out(files)
    entry = entry_file(files)
    dropped = {o["path"] for o in out} - ({entry["path"]} if entry else set())
    parsed = [p for p in sorted(files) if p.lower().endswith(".c") and p not in dropped]
    headers = [p for p in files if p.lower().endswith(".h")]
    return {"left_out": out, "entry": entry,
            "needs": library_needs(root, parsed, clang=clang, timeout_s=timeout_s, headers=headers)}
