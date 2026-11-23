"""What the two DUT builds refuse: small C constructs compiled by MSVC and by clang (a DUT tool).

The MSVC build of DUT sources (bms_core/dut_build.py) makes every warning of level 4 an error; the clang build
(bms_core/dut_build_clang.py) makes those warnings errors that MSVC reports too, so that firmware the MSVC build
accepts builds with clang as well. That list was measured, construct by construct, and
tests/fixtures/compiler_parity/cases.json holds the measurement: each construct with the verdict of each compiler
and the warnings or errors it named. This tool compiles every construct again:

    py -3.12 -P tools/regression/compiler_parity.py                  compare with the fixture
    py -3.12 -P tools/regression/compiler_parity.py --write          write what was measured into the fixture
    py -3.12 -P tools/regression/compiler_parity.py --flags="..."    try other warning flags of clang (never written;
                                                                     with the equals sign, the flags begin with a dash)

Run it from the root of the working tree with PYTHONPATH set to it. Use --write after a compiler of the PC changed (a
new MSVC, another llvm-mingw release in tools/standalone/toolchain.json) or after constructs were added to the fixture
(a new entry needs "name", "source" and "header" only), then read the difference of the fixture: a construct that
only clang refuses is firmware the MSVC build takes and the clang build would not.

Exit code: 0 every verdict is the one of the fixture (with --write: the fixture was written), 1 a verdict differs,
2 a compiler is missing or the fixture cannot be read. A warning that a compiler names otherwise than the fixture is
printed and changes no exit code.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional, Sequence

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests" / "fixtures" / "compiler_parity" / "cases.json"
SCHEMA = "bms-sils/compiler-parity/1"
#: every construct is compiled after this line; a header of a construct is written next to it as probe.h
PREAMBLE = "#include <stdint.h>\n"
COMPILERS = ("msvc", "clang")
_MSVC_ID = re.compile(r"\b(?:warning|error) (C\d{4})")
_CLANG_ID = re.compile(r"\[(?:-Werror,)?(-W[\w#+-]+)\]")


def load(path: Path = FIXTURE) -> dict:
    """The fixture: {"schema", "about", "measured", "cases": [{"name", "source", "header", ...}]}."""
    doc = json.loads(Path(path).read_text(encoding="ascii"))
    if doc.get("schema") != SCHEMA or not isinstance(doc.get("cases"), list):
        raise ValueError(f"{path} is no fixture of {SCHEMA}")
    names = [c.get("name") for c in doc["cases"]]
    if len(set(names)) != len(names) or not all(isinstance(c.get("source"), str) for c in doc["cases"]):
        raise ValueError(f"{path}: every case needs a name of its own and a source")
    return doc


def _toolchain(compiler: str):
    """(the builder module of ``compiler``, its toolchain). Raises ToolchainMissing of bms_core.dut_build (ClangMissing
    is one) when the compiler is not on this PC."""
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from bms_core import dut_build as db
    if compiler == "msvc":
        return db, db.get_toolchain()
    if compiler != "clang":
        raise ValueError(f"compiler is one of {', '.join(COMPILERS)}, not {compiler!r}")
    from bms_core import dut_build_clang as dbc
    return dbc, dbc.get_clang_toolchain()


def command(compiler: str, flags: Optional[Sequence[str]] = None) -> tuple:
    """(the command that compiles probe.c in the current folder, its environment). ``flags`` replace the warning
    flags of the clang build; the MSVC build has the platform flags and nothing to choose."""
    module, tc = _toolchain(compiler)
    if compiler == "msvc":
        return [str(tc.cl), "/nologo", *module.PLATFORM_FLAGS, *module.DEFAULT_OPT_FLAGS, "/c", "/Foprobe.obj", "probe.c"], tc.env
    warn = list(module.WARNING_FLAGS) if flags is None else list(flags)
    return [str(tc.clang), f"--target={module.TARGET}", *warn, *module.DEFAULT_OPT_FLAGS, "-c", "probe.c", "-o", "probe.o"], tc.env


def says(compiler: str, text: str, accepted: bool) -> list:
    """The warnings and errors a compiler named in its output: C numbers of MSVC (without C2220, "warning treated as
    error"), -W flags of clang; for a refusal of clang without a flag, the beginning of its first error."""
    if compiler == "msvc":
        return sorted(set(_MSVC_ID.findall(text)) - {"C2220"})
    ids = sorted(set(_CLANG_ID.findall(text)))
    if not accepted and not ids:
        first = re.findall(r"error: (.*)", text)[:1]
        ids = ["error: " + " ".join(first).strip()[:70]]
    return ids


def compile_cases(cases: Sequence[dict], compiler: str, root: Path, flags: Optional[Sequence[str]] = None) -> dict:
    """{name: {"accepted", "says", "text"}} for every construct, each compiled in a folder of its own under
    ``root``/<compiler>. Raises what the toolchain lookup raises when the compiler is missing."""
    cmd, env = command(compiler, flags)
    encoding = "cp949" if compiler == "msvc" else "utf-8"

    def one(numbered) -> tuple:
        k, case = numbered
        folder = Path(root) / compiler / f"c{k:03d}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "probe.c").write_text(PREAMBLE + case["source"], encoding="ascii", newline="\n")
        if case.get("header") is not None:
            (folder / "probe.h").write_text(case["header"], encoding="ascii", newline="\n")
        done = subprocess.run(cmd, capture_output=True, env=env, cwd=str(folder))
        text = (done.stdout + done.stderr).decode(encoding, errors="replace")
        accepted = done.returncode == 0
        return case["name"], {"accepted": accepted, "says": says(compiler, text, accepted), "text": text[-800:]}

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(one, enumerate(cases)))


def groups(cases: Sequence[dict], msvc: dict, clang: dict) -> dict:
    """The names of the constructs by what the two compilers did with them."""
    out = {"both accept": [], "both refuse": [], "only clang refuses": [], "only MSVC refuses": []}
    for c in cases:
        m, k = msvc[c["name"]]["accepted"], clang[c["name"]]["accepted"]
        out["both accept" if m and k else "both refuse" if not m and not k else
            "only clang refuses" if m else "only MSVC refuses"].append(c["name"])
    return out


def moved(cases: Sequence[dict], compiler: str, got: dict) -> list:
    """The constructs whose verdict of ``compiler`` is not the one of the fixture, as (name, fixture, now)."""
    out = []
    for c in cases:
        now = "accept" if got[c["name"]]["accepted"] else "refuse"
        if c.get(compiler) != now:
            out.append((c["name"], c.get(compiler), now))
    return out


def named_otherwise(cases: Sequence[dict], compiler: str, got: dict) -> list:
    """The constructs for which ``compiler`` names other warnings or errors than the fixture, as (name, fixture, now).
    The verdict can be the same: another release of a compiler may give a warning another name."""
    key = f"{compiler}_says"
    return [(c["name"], c.get(key), got[c["name"]]["says"]) for c in cases if c.get(key) != got[c["name"]]["says"]]


def measured(doc: dict, msvc: dict, clang: dict, described: dict) -> dict:
    """The fixture with the verdicts and names of this measurement (``described``: {"date", "msvc", "clang",
    "clang_builder"})."""
    cases = [{"name": c["name"], "source": c["source"], "header": c.get("header"),
              "msvc": "accept" if msvc[c["name"]]["accepted"] else "refuse", "msvc_says": msvc[c["name"]]["says"],
              "clang": "accept" if clang[c["name"]]["accepted"] else "refuse", "clang_says": clang[c["name"]]["says"]}
             for c in doc["cases"]]
    return {"schema": SCHEMA, "about": doc.get("about"), "measured": described, "cases": cases}


def main(argv: Optional[list] = None) -> int:
    import tempfile
    from datetime import date

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--fixture", default=str(FIXTURE))
    ap.add_argument("--write", action="store_true", help="write what was measured into the fixture")
    ap.add_argument("--flags", default=None, help="warning flags of clang to try in place of those of the builder, "
                                                  "written with the equals sign: --flags=\"-Wall -Werror\"")
    a = ap.parse_args(argv)
    if a.write and a.flags is not None:
        print("--write measures the flags of the builder: it does not go with --flags", file=sys.stderr)
        return 2
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from bms_core.dut_build import ToolchainMissing

    try:
        doc = load(Path(a.fixture))
        with tempfile.TemporaryDirectory(prefix="bms_compiler_parity_") as tmp:
            msvc = compile_cases(doc["cases"], "msvc", Path(tmp))
            clang = compile_cases(doc["cases"], "clang", Path(tmp), None if a.flags is None else a.flags.split())
            described = {"date": date.today().isoformat(), "msvc": _toolchain("msvc")[1].describe()["name"],
                         "clang": _toolchain("clang")[1].describe()["name"],
                         "clang_builder": _toolchain("clang")[0].BUILDER_VERSION}
    except (OSError, ValueError, ToolchainMissing) as e:        # a fixture that cannot be read, a compiler that is absent
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    by_group = groups(doc["cases"], msvc, clang)
    for name, members in by_group.items():
        print(f"{name}: {len(members)}")
        if name.startswith("only"):
            for m in members:
                print(f"   {m}: MSVC {', '.join(msvc[m]['says']) or '-'}; clang {', '.join(clang[m]['says']) or '-'}")
    changes = [("msvc", *row) for row in moved(doc["cases"], "msvc", msvc)]
    changes += [("clang", *row) for row in moved(doc["cases"], "clang", clang)]
    for compiler, name, was, now in changes:
        print(f"moved: {compiler} now says {now} to {name!r} (the fixture: {was})")
    if a.flags is None:                                         # with other flags the names differ by design
        for compiler, got in (("msvc", msvc), ("clang", clang)):
            for name, was, now in named_otherwise(doc["cases"], compiler, got):
                print(f"named otherwise: {compiler} names {', '.join(now) or '-'} for {name!r} (the fixture: "
                      f"{', '.join(was or []) or '-'})")
    if a.write:
        Path(a.fixture).write_text(json.dumps(measured(doc, msvc, clang, described), indent=1, ensure_ascii=True) + "\n",
                                   encoding="ascii", newline="\n")
        print(f"written: {a.fixture}")
        return 0
    return 1 if changes else 0


if __name__ == "__main__":
    sys.exit(main())
