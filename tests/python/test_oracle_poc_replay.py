"""Spike S6 part 2 / regression anchor.

Replays the four PoC closed-loop logs (exported by MATLAB, kept in tests/fixtures/spike_s6) through
the Python oracle using an INDEPENDENT requirement set written from the scenario
intent, and checks that the oracle reproduces the PoC's known results:

    COV trip 4.9 s (no recovery)      CUV trip 4.9 s, recovery 6.9 s
    OCC trip 1.9 s, recovery 2.9 s    OCD trip 1.9 s, recovery 2.9 s

The requirement values below are deliberately NOT read from meta_*.json (which holds
the DUT configuration); they are restated by hand from the scenario definitions.
A second test flips one requirement threshold to prove the oracle reacts.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from bms_core.oracle import FAIL, PASS, SignalLog, aggregate, evaluate_trip_requirement

HERE = Path(__file__).resolve().parents[2]
RUNS = HERE / "tests" / "fixtures" / "spike_s6"
TS = 0.1


def _req(rid, ch, signal, op, thr, n_s, rec_op=None, rec_thr=None, m_s=None, fet=None, bit=None):
    r = {
        "id": rid,
        "channel": ch,
        "kind": "trip",
        "status": "assumed",
        "condition": {"signal": signal, "operator": op,
                      "threshold": {"value": thr, "unit": "V" if "voltage" in signal else "A",
                                    "source": {"doc": "scenario intent"}, "derivation": "used directly"}},
        "qualification": {"time_s": n_s, "basis": "assumed-illustrative"},
        "tolerance": {"latency_ticks": 0, "threshold_abs_tierA": 0.0, "threshold_abs_tierB": 0.0},
        "expected_outputs": {"while_tripped": {fet: 0, "fault_mask_bit": bit}},
        "applicability": {"tiers": ["A", "B"]},
        "rationale": "PoC replay",
    }
    if rec_op:
        r["recovery"] = {"condition": {"signal": signal, "operator": rec_op,
                                       "threshold": {"value": rec_thr, "unit": r["condition"]["threshold"]["unit"],
                                                     "source": {"doc": "scenario intent"}, "derivation": "used directly"}},
                         "time_s": m_s, "basis": "assumed-illustrative"}
    return r


# Independent restatement of the four PoC scenarios (Scenarios/scenario_*.m)
REQS = {
    "COV": _req("REQ-COV-TRIP-01", "COV", "max_group_voltage_v", ">=", 4.20, 5.0,
                "<=", 4.10, 2.0, fet="charge_enable", bit=0),
    "CUV": _req("REQ-CUV-TRIP-01", "CUV", "min_group_voltage_v", "<=", 3.45, 5.0,
                ">=", 3.50, 2.0, fet="discharge_enable", bit=1),
    "OCC": _req("REQ-OCC-TRIP-01", "OCC", "pack_current_a", ">=", 40.0, 2.0,
                "<=", 5.0, 1.0, fet="charge_enable", bit=2),
    "OCD": _req("REQ-OCD-TRIP-01", "OCD", "pack_current_a", "<=", -40.0, 2.0,
                ">=", -5.0, 1.0, fet="discharge_enable", bit=3),
}

EXPECTED = {  # from the PoC's own PASS output (seconds)
    "COV": (4.9, None),
    "CUV": (4.9, 6.9),
    "OCC": (1.9, 2.9),
    "OCD": (1.9, 2.9),
}

needs_logs = pytest.mark.skipif(not RUNS.exists(), reason="run the MATLAB S6 export first")


@needs_logs
@pytest.mark.parametrize("scn", list(REQS))
def test_oracle_reproduces_poc_verdicts(scn):
    log = SignalLog.from_csv(RUNS / f"signals_{scn}.csv", TS)
    checks = evaluate_trip_requirement(REQS[scn], log)
    by_id = {c.check_id: c for c in checks}

    trip = by_id["CHK-TRIP-LATENCY"]
    assert trip.verdict == PASS, trip
    assert trip.measured["trip_time_s"] == pytest.approx(EXPECTED[scn][0], abs=1e-9)

    exp_rec = EXPECTED[scn][1]
    if exp_rec is None:
        # COV stays latched in the PoC: plant voltage never falls to 4.10 V after cutoff
        assert by_id["CHK-RECOVERY-COND"].verdict == "INCONCLUSIVE"
        assert by_id["CHK-RECOVERY-COND"].reason_code == "CONDITION_NEVER_MET"
    else:
        rec = by_id["CHK-RECOVERY-LATENCY"]
        assert rec.verdict == PASS, rec
        assert rec.measured["recovery_time_s"] == pytest.approx(exp_rec, abs=1e-9)

    # the inhibited FET must be 0 for the whole latched interval, and the mask bit set
    fet_checks = [c for c in checks if c.check_id.startswith("CHK-FET-")]
    assert fet_checks and all(c.verdict == PASS for c in fet_checks), fet_checks
    assert by_id["CHK-FAULTMASK"].verdict == PASS


@needs_logs
def test_oracle_detects_requirement_mismatch():
    """If the requirement demands a *different* threshold than the DUT used, the oracle must not PASS.

    COV log: the plant sits above 4.20 V from t=0. A requirement at 4.30 V is never
    reached, so the DUT trip at 4.9 s is a FALSE TRIP against that requirement.
    """
    log = SignalLog.from_csv(RUNS / "signals_COV.csv", TS)
    req = json.loads(json.dumps(REQS["COV"]))
    req["condition"]["threshold"]["value"] = 4.30
    checks = evaluate_trip_requirement(req, log)
    assert aggregate(checks) == FAIL
    assert any(c.reason_code == "FALSE_TRIP" for c in checks)


@needs_logs
def test_oracle_detects_wrong_delay():
    """A requirement demanding a 6.0 s qualification must not PASS a DUT configured for 5.0 s.

    In the closed-loop CUV log the under-voltage condition holds for exactly 50 ticks
    before the discharge FET opens and the voltage rebounds, so against a 60-tick
    requirement the condition never qualifies and the DUT's trip at tick 49 is a
    FALSE_TRIP (not merely early). Either reason proves the mismatch is caught.
    """
    log = SignalLog.from_csv(RUNS / "signals_CUV.csv", TS)
    req = json.loads(json.dumps(REQS["CUV"]))
    req["qualification"]["time_s"] = 6.0
    checks = evaluate_trip_requirement(req, log)
    assert aggregate(checks) == FAIL
    assert any(c.reason_code in ("EARLY_TRIP", "FALSE_TRIP") for c in checks), checks


@needs_logs
@pytest.mark.parametrize("scn, rid", [("COV", "REQ-COV-TRIP-01-ILL"), ("CUV", "REQ-CUV-TRIP-01-ILL"),
                                      ("OCC", "REQ-OCC-TRIP-01-ILL"), ("OCD", "REQ-OCD-TRIP-01-ILL")])
def test_oracle_with_loaded_yaml_requirement_set(scn, rid):
    """Same replay, but the requirement comes from the shipped YAML through the loader."""
    from bms_core.requirements import load_requirement_set, oracle_view

    rs = load_requirement_set(HERE / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml")
    req = oracle_view(rs.by_id(rid))
    log = SignalLog.from_csv(RUNS / f"signals_{scn}.csv", TS)
    checks = evaluate_trip_requirement(req, log)
    trip = next(c for c in checks if c.check_id == "CHK-TRIP-LATENCY")
    assert trip.verdict == PASS and trip.basis == "assumed"
    assert trip.measured["trip_time_s"] == pytest.approx(EXPECTED[scn][0], abs=1e-9)


# Independence guard (PROJECT_DIRECTION, design 8.5 and principle (1) of the safety implementation): the oracle reads
# requirement sets and logs only. It never imports DUT configuration code, the DUT harness or builder, and never the
# safety concept, the settings, the recommendation, the safety roll-up, the vocabulary or the report.
#
# The rule is an allow-list (contract A of the safety implementation plan): from outside its own package the oracle
# imports exactly one name, ``from bms_core.requirements import in_range`` (the loader's range rule). Any other
# bms_core module is refused, also inside a function (a lazy import), also a module that is harmless itself but loads
# banned ones (bms_core.evidence.suite loads the DUT harness), and so is any other name of bms_core.requirements (its
# concept loader load_concept_document, CONCEPT_SCHEMA_PATH, ROOT). Dynamic imports (importlib, __import__, exec,
# eval, compile, sys.modules), the DUT library ctypes, YAML parsing and subprocesses are refused as well, and so are
# string literals that name a bms_core module outside the oracle, the safety-concept folder or file, a YAML file or a
# DUT configuration path. ``_banned`` names the modules that must never even be loaded indirectly (subprocess check).
ORACLE_DIR = HERE / "bms_core" / "oracle"
ORACLE_PACKAGE = "bms_core.oracle"
BANNED_MODULES = ("bms_core.dut", "dut_params", "bms_core.harness_a", "bms_core.safety", "bms_core.safety_rollup",
                  "bms_core.safety_vocab", "bms_core.settings", "bms_core.recommend", "bms_core.report")
BANNED_PATH_FRAGMENTS = ("requirements/safety", "requirements\\safety", "SC-M50T")
#: The only names the oracle may import from outside bms_core.oracle, per module.
ALLOWED_OUTSIDE = {"bms_core.requirements": ("in_range",)}
#: bms_core modules that importing an oracle module may load (the package, the loader of in_range, the oracle).
ALLOWED_LOADED = ("bms_core", "bms_core.requirements")
#: Modules the oracle never imports: the import machinery (dynamic imports), the DUT library, YAML (requirement sets
#: reach the oracle as the loader's rows, never as files the oracle opens) and other processes.
FORBIDDEN_MODULES = ("importlib", "imp", "runpy", "pkgutil", "zipimport", "builtins", "ctypes", "yaml", "subprocess")
#: Built-in names that import or run code chosen at run time.
FORBIDDEN_NAMES = ("__import__", "exec", "eval", "compile", "__builtins__")
#: Attributes that import or load a module (importlib.import_module, a loader's exec_module, ...).
FORBIDDEN_ATTRIBUTES = ("import_module", "__import__", "exec_module", "load_module")
_MODULE_TEXT = re.compile(r"^bms_core(\.[A-Za-z_]\w*)*\.?$")             # 'bms_core.settings', 'bms_core.' (a prefix)
_SAFETY_FOLDER = re.compile(r"(^|[\\/])safety([\\/]|$)", re.IGNORECASE)  # 'safety', 'requirements/safety', 'safety/'
_CONCEPT_FILE = re.compile(r"(?<![A-Za-z0-9_])SC-")                     # 'SC-M50T-3S4P-V0.yaml', 'SC-*.yaml'
_YAML_FILE = re.compile(r"\.ya?ml\b", re.IGNORECASE)
_DUT_FOLDER = re.compile(r"(^|[\\/])dut([\\/]|$)")                       # 'dut', 'dut/', 'x/dut/y'


def _banned(module: str) -> bool:
    """bms_core.dut* (dut_config, dut_build, ...), dut_params, bms_core.harness_a and the safety-side modules, with
    their submodules."""
    for b in BANNED_MODULES:
        if module == b or module.startswith(b + ".") or (b == "bms_core.dut" and module.startswith("bms_core.dut")):
            return True
    return module.startswith("dut_params")


def _in_oracle(module: str) -> bool:
    return module == ORACLE_PACKAGE or module.startswith(ORACLE_PACKAGE + ".")


def _is_bms(module: str) -> bool:
    return module == "bms_core" or module.startswith("bms_core.")


def _forbidden_module(module: str) -> bool:
    return module.split(".")[0] in FORBIDDEN_MODULES


def _oracle_modules() -> list[tuple[Path, str]]:
    out = []
    for p in sorted(ORACLE_DIR.rglob("*.py")):
        rel = p.relative_to(HERE).with_suffix("")
        parts = list(rel.parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        out.append((p, ".".join(parts)))
    return out


def _absolute(node, module: str, is_package: bool) -> str:
    """The absolute module name of an ImportFrom node (relative imports resolved against the importing module)."""
    if not node.level:
        return node.module or ""
    base = module.split(".") if is_package else module.split(".")[:-1]
    base = base[: len(base) - (node.level - 1)]
    return ".".join(base + ([node.module] if node.module else []))


def _docstrings(tree) -> set:
    import ast

    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                ids.add(id(body[0].value))
    return ids


def _import_violations(node, module: str, is_package: bool) -> list[str]:
    """What one import statement of an oracle module breaks (the allow-list of the module comment above)."""
    import ast

    out: list[str] = []
    if isinstance(node, ast.Import):
        for a in node.names:
            n = a.name
            if _in_oracle(n):
                if a.asname is None:        # 'import bms_core.oracle.checks' binds the name bms_core: the whole package
                    out.append(f"imports {n} without 'as' (it binds the bms_core package; use a relative import)")
            elif _is_bms(n) or _banned(n) or _forbidden_module(n):
                out.append(f"imports {n}")
    elif isinstance(node, ast.ImportFrom):
        base = _absolute(node, module, is_package)
        if _in_oracle(base):
            return out
        if base in ALLOWED_OUTSIDE:
            out += [f"imports {base}.{a.name} (from {base} only {', '.join(ALLOWED_OUTSIDE[base])} may be imported)"
                    for a in node.names if a.name not in ALLOWED_OUTSIDE[base]]
        elif base == "bms_core":                                       # 'from bms_core import x' / 'from .. import x'
            out += [f"imports bms_core.{a.name}" for a in node.names if not _in_oracle(f"bms_core.{a.name}")]
        elif _is_bms(base) or _banned(base) or _forbidden_module(base):
            out.append(f"imports {base}")
    return out


def _static_violations(path: Path, module: str) -> list[str]:
    """Import statements (relative imports resolved, imports inside functions included), dynamic imports and string
    literals of one oracle source file that break the ban. Docstrings may *describe* the rule; every other string may
    not name a DUT configuration path, the safety concept folder or file (requirements/safety, SC-M50T, a folder
    named safety, SC-*), a YAML file or a bms_core module outside the oracle."""
    import ast

    out: list[str] = []
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        out += [f"{path.name} {v}" for v in _import_violations(node, module, path.name == "__init__.py")]
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            out.append(f"{path.name} uses {node.id} (a dynamic import or code run)")
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTRIBUTES:
            out.append(f"{path.name} uses .{node.attr} (a dynamic import)")
        elif isinstance(node, ast.Attribute) and node.attr == "modules" and isinstance(node.value, ast.Name) \
                and node.value.id == "sys":
            out.append(f"{path.name} uses sys.modules (a module looked up by name)")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr" \
                and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) \
                and node.args[1].value in FORBIDDEN_ATTRIBUTES + ("modules",):
            out.append(f"{path.name} uses getattr(..., {node.args[1].value!r}) (a dynamic import)")
    docs = _docstrings(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            s = node.value
            # the oracle must not open DUT config files or the safety concept either (string literals, not prose)
            if s.endswith("dut_params.json") or s.startswith("dut/"):
                out.append(f"{path.name} references a DUT config path: {s!r}")
            if id(node) in docs:
                continue
            if "dut_params" in s or _DUT_FOLDER.search(s):
                out.append(f"{path.name} references a DUT configuration file or folder: {s!r}")
            if any(f in s for f in BANNED_PATH_FRAGMENTS) or _SAFETY_FOLDER.search(s) or _CONCEPT_FILE.search(s):
                out.append(f"{path.name} references the safety concept: {s!r}")
            if _YAML_FILE.search(s):
                out.append(f"{path.name} names a YAML file (requirement sets reach the oracle through the loader): "
                           f"{s!r}")
            name = s.strip()
            if re.match(r"^[A-Za-z_]\w*(\.[A-Za-z_]\w*)+$", name) and (_banned(name) or _forbidden_module(name)):
                out.append(f"{path.name} names a banned module: {s!r}")
            elif _MODULE_TEXT.match(name) and not _in_oracle(name.rstrip(".")):
                out.append(f"{path.name} names a bms_core module outside the oracle: {s!r}")
    return out


def test_oracle_package_never_imports_dut():
    """Independence guard: bms_core.oracle must not import DUT configuration code, nor the safety concept, settings,
    recommendation, roll-up, vocabulary or report modules (see _static_violations)."""
    modules = _oracle_modules()
    assert {m for _, m in modules} >= {"bms_core.oracle", "bms_core.oracle.checks", "bms_core.oracle.applicability"}
    for p, mod in modules:
        assert not _static_violations(p, mod)


def test_the_import_ban_catches_direct_relative_lazy_and_string_references(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text('"""Docstrings may name requirements/safety/SC-M50T-3S4P-V0.yaml and bms_core.settings."""\n'
                   "import importlib\n"
                   "from ..dut_config import derive_dut_config\n"
                   "from .. import settings\n"
                   "import bms_core.safety_rollup\n"
                   "def f():\n"
                   "    from bms_core.recommend import recommend\n"
                   "    importlib.import_module('bms_core.safety')\n"
                   "    return open('requirements/safety/SC-M50T-3S4P-V0.yaml')\n"
                   "PARAMS = 'dut/dut_params_v2.json'\n", encoding="utf-8")
    v = _static_violations(bad, "bms_core.oracle.bad")
    assert "bad.py imports bms_core.dut_config" in v and "bad.py imports bms_core.settings" in v
    assert "bad.py imports bms_core.safety_rollup" in v and "bad.py imports bms_core.recommend" in v
    assert "bad.py names a banned module: 'bms_core.safety'" in v
    assert any(x.startswith("bad.py references the safety concept") for x in v)
    assert any(x.startswith("bad.py references a DUT config path") for x in v)
    assert not any("Docstrings" in x for x in v)                 # prose in a docstring is allowed
    ok = tmp_path / "ok.py"
    ok.write_text("from bms_core.requirements import in_range\nfrom .checks import CheckResult\n"
                  "from . import physical\nfrom bms_core.oracle.checks import PASS\nimport bms_core.oracle.checks as c\n"
                  "import numpy as np\nfrom pathlib import Path\nimport csv, math, re\n"
                  "MESSAGE = 'max/min_group_voltage_v; n/a; see the oracle checks'\n", encoding="utf-8")
    assert _static_violations(ok, "bms_core.oracle.ok") == []
    assert _banned("bms_core.dut_build") and _banned("bms_core.safety_vocab") and _banned("bms_core.report.render")
    assert not _banned("bms_core.requirements") and not _banned("bms_core.oracle.safety_checks")


# Ways around a deny-list (review of 2026-11-10): each must be caught by the allow-list rules. (source, a fragment of
# the expected violation)
ESCAPES = {
    "computed name for importlib": ("import importlib\ndef f():\n    return importlib.import_module('bms_core.' + "
                                    "'settings')\n", "imports importlib"),
    "__import__ with fromlist": ("def f():\n    return __import__('bms_core', fromlist=['settings']).settings\n",
                                 "uses __import__"),
    "lazy import of a module that loads the DUT harness": ("def f():\n    from bms_core.evidence.suite import "
                                                           "actuator_view\n    return actuator_view\n",
                                                           "imports bms_core.evidence.suite"),
    "lazy import of the closed loop": ("def f():\n    from bms_core.tier_b import hazard_limit_checks\n"
                                       "    return hazard_limit_checks\n", "imports bms_core.tier_b"),
    "module-level import of the evidence layer": ("from bms_core.evidence import trace\n",
                                                  "imports bms_core.evidence"),
    "lazy import of the CLI": ("def f():\n    import bms_core.cli as c\n    return c\n", "imports bms_core.cli"),
    "concept path built from parts": ("from bms_core.requirements import ROOT\nP = ROOT / 'requirements' / 'safety'\n"
                                      "import glob\nG = glob.glob(str(P / 'SC-*.yaml'))\n",
                                      "imports bms_core.requirements.ROOT"),
    "concept path from __file__": ("from pathlib import Path\nP = Path(__file__).parents[2] / 'requirements' / "
                                   "'safety'\n", "references the safety concept: 'safety'"),
    "concept file by pattern": ("import glob\nG = glob.glob('requirements/*/SC-*.yaml')\n",
                                "references the safety concept"),
    "concept loader by name": ("from bms_core.requirements import load_concept_document\n",
                               "imports bms_core.requirements.load_concept_document"),
    "concept loader through the module": ("from bms_core import requirements as R\ndef f(p):\n"
                                          "    return R.load_concept_document(p)\n", "imports bms_core.requirements"),
    "the whole loader module": ("import bms_core.requirements\n", "imports bms_core.requirements"),
    "the package bound by an oracle import": ("import bms_core.oracle.checks\n", "binds the bms_core package"),
    "sys.modules lookup": ("import sys\ndef f():\n    return sys.modules.get('bms_core.' 'settings')\n",
                           "uses sys.modules"),
    "getattr on sys": ("import sys\ndef f():\n    return getattr(sys, 'modules')\n", "uses getattr"),
    "a computed module name": ("M = 'bms_core.'\n", "names a bms_core module outside the oracle"),
    "exec": ("exec('from bms_core import settings')\n", "uses exec"),
    "eval": ("X = eval('1')\n", "uses eval"),
    "a YAML file of its own choosing": ("P = 'requirements/REQSET-X.yaml'\n", "names a YAML file"),
    "the YAML parser": ("def f(text):\n    import yaml\n    return yaml.safe_load(text)\n", "imports yaml"),
    "the DUT library": ("import ctypes\n", "imports ctypes"),
    "a subprocess": ("import subprocess\n", "imports subprocess"),
    "a DUT configuration by parts": ("from pathlib import Path\nP = Path('dut') / 'dut_params_safety_v2.json'\n",
                                     "references a DUT configuration file or folder"),
    "the DUT configuration module": ("from bms_core.dut_config import derive_dut_config\n",
                                     "imports bms_core.dut_config"),
    "the settings of a run, relative": ("def f():\n    from ..settings import resolve\n    return resolve\n",
                                        "imports bms_core.settings"),
}


@pytest.mark.parametrize("name", list(ESCAPES))
def test_the_import_ban_is_an_allow_list(tmp_path, name):
    source, fragment = ESCAPES[name]
    p = tmp_path / "escape.py"
    p.write_text(source, encoding="utf-8")
    v = _static_violations(p, "bms_core.oracle.escape")
    assert any(fragment in x for x in v), (name, v)


def test_oracle_modules_import_no_banned_module_even_indirectly():
    """Each bms_core.oracle module, imported alone in a fresh interpreter, leaves no banned module (and no
    bms_core.dut*) in sys.modules, and no bms_core module outside the allow-list (the package, the loader of in_range,
    the oracle itself): an indirect import through a permitted module would show here."""
    import os
    import subprocess
    import sys as _sys

    probe = ("import importlib, json, sys; importlib.import_module(sys.argv[1]); "
             "print(json.dumps(sorted(m for m in sys.modules if m.startswith(('bms_core', 'dut_params')))))")
    env = {**os.environ, "PYTHONPATH": str(HERE)}
    for _, mod in _oracle_modules():
        res = subprocess.run([_sys.executable, "-P", "-c", probe, mod], capture_output=True, text=True, env=env,
                             cwd=str(HERE), timeout=120)
        assert res.returncode == 0, f"importing {mod} failed: {res.stderr[-2000:]}"
        loaded = json.loads(res.stdout.strip().splitlines()[-1])
        bad = [m for m in loaded if _banned(m)]
        assert not bad, f"importing {mod} loads {bad}"
        outside = [m for m in loaded if not _in_oracle(m) and m not in ALLOWED_LOADED]
        assert not outside, f"importing {mod} loads {outside} (outside the oracle's allow-list)"
        assert mod in loaded
