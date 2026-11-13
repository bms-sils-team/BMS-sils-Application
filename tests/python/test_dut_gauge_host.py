"""The gauge IC + host MCU example (dut/examples/gauge_host) and its defective copy.

The example is a DUT of the type "gauge IC + host MCU" for a single pack, written for the v2 contract: a model of
the gauge IC (first-level protections, the gauge drives the FETs), the host application (the firmware under test)
and a bridge that wires both to bms_dut_step_v2. The gauge values are the values of the virtual pack (decision of
the team lead, 2026-11-13). Expectations:

* the folder is found by the platform's own description of a firmware folder and builds under the platform rules;
* gauge and host together behave exactly like the shipped native v2 example: on every generated M50T scenario and
  on long random sequences with invalid samples, every output of every tick is equal;
* the copy tests/fixtures/gauge_host_fw/temperature_policy_missing differs only in the host application. There the
  host leaves a temperature fault to the gauge, which disables only the direction in use: the oracle FAILs exactly
  the scenarios in which OT or UT trips, with FET_MISMATCH, and judges every other scenario as for the example;
* no part keeps state of its own (the v2 contract has no reset entry), and the bridge holds no protection logic.

Builds need MSVC x64 (found with vswhere or BMS_VCVARS64); without it those tests are skipped, the others run.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.dut_build import build_dut, describe_folder
from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "dut" / "examples" / "gauge_host"
DEFECT = ROOT / "tests" / "fixtures" / "gauge_host_fw" / "temperature_policy_missing"
DESCRIPTOR = ROOT / "dut" / "dut_gauge_host_example.json"
SOURCES = ("bridge/bridge_v2.c", "gauge/gauge_ic_model.c", "host/host_app.c")
HEADERS = ("gauge/gauge_ic.h", "host/host_app.h")
INCLUDES = ("gauge", "host")
TEMPERATURE_REQS = {"REQ-OT-TRIP-01", "REQ-UT-TRIP-01"}
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


def _build(folder: Path, out: Path):
    return build_dut([folder / s for s in SOURCES], [folder / d for d in INCLUDES], out)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    root = tmp_path_factory.mktemp("gauge_host")
    return {"example": _build(EXAMPLE, root / "example"), "defect": _build(DEFECT, root / "defect")}


@pytest.fixture(scope="module")
def reference_dll(tmp_path_factory) -> Path:
    """The shipped v2 example DLL when it is built, else the example built from dut/examples/protection_v2."""
    if DEFAULT_DLL_V2.exists():
        return DEFAULT_DLL_V2
    r = build_dut([ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"], [ROOT / "dut" / "interface"],
                  tmp_path_factory.mktemp("example_v2"))
    assert r.ok, r.reason
    return r.dll


@pytest.fixture(scope="module")
def m50t():
    """Requirement set, the DUT configuration derived from it, and all generated Tier A scenarios (3S4P, 25 degC)."""
    from bms_core.dut_config import derive_dut_config
    from bms_core.generator import generate
    from bms_core.requirements import load_requirement_set, oracle_view
    rs = load_requirement_set(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    cfg_dict = derive_dut_config(rs, temperature_c=25.0, np_cells=4)
    cfg = DutConfig.from_flat(cfg_dict["thresholds"], cfg_dict["delays"])
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")]
    reqs += [oracle_view(rs.by_id("REQ-FS-INPUT-01"))]
    specs = generate(reqs)
    assert len(specs) == 174
    return rs, cfg, {r.id: oracle_view(r) for r in rs.requirements}, specs


def _same_logs(a: dict, b: dict, what) -> None:
    assert set(a) == set(b), what
    for col in b:
        assert np.array_equal(np.asarray(a[col]), np.asarray(b[col]), equal_nan=True), (what, col)


# ----------------------------------------------------------------------------- the folder and the build
def test_the_platform_describes_the_folder_as_three_sources_and_two_include_folders():
    d = describe_folder(EXAMPLE)
    assert [Path(s).relative_to(EXAMPLE).as_posix() for s in d["sources"]] == list(SOURCES)
    assert [Path(s).relative_to(EXAMPLE).as_posix() for s in d["include_dirs"]] == list(INCLUDES)
    assert d["entry"] == "bms_dut_step_v2"


def test_the_descriptor_for_the_closed_loop_names_the_example():
    d = json.loads(DESCRIPTOR.read_text(encoding="utf-8"))
    assert d["entry"] == "bms_dut_step_v2"
    assert d["sources"] == [f"dut/examples/gauge_host/{s}" for s in SOURCES]
    assert d["include_dirs"] == [f"dut/examples/gauge_host/{i}" for i in INCLUDES] + ["dut/interface"]
    for rel in d["sources"] + d["include_dirs"]:
        assert (ROOT / rel).exists(), rel


@needs_msvc
def test_the_example_and_its_defective_copy_build_under_the_platform_rules(built):
    for name, r in built.items():
        assert r.status == "ok" and r.ok, (name, r.reason)
        dll = DutDll(r.dll)
        assert dll.interface == "v2" and dll.record_status == "ok", name


# ----------------------------------------------------------------------------- behaviour of the example
@needs_msvc
def test_the_example_behaves_like_the_native_v2_example_on_every_generated_scenario(built, reference_dll, m50t):
    from bms_core.scenarios import realise_tier_a
    rs, cfg, req_by_id, specs = m50t
    example, native = DutDll(built["example"].dll), DutDll(reference_dll)
    for spec in specs:
        stim = realise_tier_a(spec, req_by_id)
        _same_logs(run_sequence(example, cfg, stim, ts_s=rs.ts_s), run_sequence(native, cfg, stim, ts_s=rs.ts_s), spec.id)


def _random_sequence(rng: np.random.Generator, cfg_flat: list, n: int) -> np.ndarray:
    """Dwell segments that sit around the trip and recovery thresholds, with invalid samples in between."""
    thr = np.asarray(cfg_flat, dtype=np.float64).reshape(6, 2)          # [channel][trip, recovery]
    levels_vmax = [thr[0, 0] - 0.15, thr[0, 1], thr[0, 0] - 1e-4, thr[0, 0], thr[0, 0] + 0.02]
    levels_vmin = [thr[1, 0] + 0.6, thr[1, 1], thr[1, 0] + 1e-4, thr[1, 0], thr[1, 0] - 0.05]
    levels_i = [0.0, thr[2, 1], thr[2, 0], thr[2, 0] + 1.0, thr[3, 1], thr[3, 0], thr[3, 0] - 1.0, 0.5, -0.5]
    levels_t = [25.0, thr[4, 1], thr[4, 0], thr[4, 0] + 2.0, thr[5, 1], thr[5, 0], thr[5, 0] - 2.0]
    rows: list = []
    while len(rows) < n:
        row = [rng.choice(levels_vmax), rng.choice(levels_vmin), rng.choice(levels_i), rng.choice(levels_t)]
        kind = rng.integers(0, 40)
        if kind == 0:
            row[int(rng.integers(0, 4))] = np.nan                       # no measurement
        elif kind == 1:
            row[0], row[1] = row[1] - 0.5, row[0]                       # max below min
        elif kind == 2:
            row[3] = float(rng.choice([-150.0, 250.0]))                 # temperature out of range
        elif kind == 3:
            row[int(rng.integers(0, 2))] = -0.1                         # negative voltage
        elif kind == 4:
            row[int(rng.integers(0, 4))] = float(rng.choice([np.inf, -np.inf]))
        rows += [row] * int(rng.integers(1, 90))
    return np.asarray(rows[:n], dtype=np.float64)


@needs_msvc
def test_the_example_matches_the_native_v2_example_on_random_sequences(built, reference_dll, m50t):
    rs, cfg, _, _ = m50t
    example, native = DutDll(built["example"].dll), DutDll(reference_dll)
    from bms_core.dut_config import derive_dut_config
    flat = derive_dut_config(rs, temperature_c=25.0, np_cells=4)["thresholds"]
    seen = {"trip": 0, "invalid": 0}
    for seed in range(8):
        stim = _random_sequence(np.random.default_rng(1000 + seed), flat, 4000)
        a = run_sequence(example, cfg, stim, ts_s=rs.ts_s)
        _same_logs(a, run_sequence(native, cfg, stim, ts_s=rs.ts_s), f"seed {seed}")
        seen["trip"] += int(np.count_nonzero(np.asarray(a["fault_mask"]) & 0x3F))
        seen["invalid"] += int(np.count_nonzero(np.asarray(a["status"]) < 0))
    assert seen["trip"] > 1000 and seen["invalid"] > 100, seen       # the sequences do reach trips and invalid ticks


# ----------------------------------------------------------------------------- the defective copy
def test_the_defective_copy_differs_from_the_example_only_in_the_host_application():
    for rel in SOURCES + HEADERS:
        same = (EXAMPLE / rel).read_bytes() == (DEFECT / rel).read_bytes()
        assert same == (rel != "host/host_app.c"), rel
    good = (EXAMPLE / "host" / "host_app.c").read_text(encoding="utf-8").splitlines()
    bad = (DEFECT / "host" / "host_app.c").read_text(encoding="utf-8").splitlines()
    changed = sorted(set(good) ^ set(bad))
    assert 0 < len(changed) <= 10, changed
    assert any("DEFECT of this fixture" in line for line in changed)
    assert {p.relative_to(DEFECT).as_posix() for p in DEFECT.rglob("*") if p.is_file()} == set(SOURCES + HEADERS)


@needs_msvc
def test_the_oracle_fails_the_defective_copy_exactly_where_a_temperature_protection_trips(built, m50t):
    from bms_core.evidence import run_suite
    rs, cfg, _, specs = m50t
    good = {r.scenario_id: r for r in run_suite(specs, rs, cfg, built["example"].dll).results}
    bad = {r.scenario_id: r for r in run_suite(specs, rs, cfg, built["defect"].dll).results}
    assert not [s for s, r in good.items() if r.verdict == "FAIL"]
    fails = {s for s, r in bad.items() if r.verdict == "FAIL"}
    assert len(fails) == 38
    by_id = {s.id: s for s in specs}
    for sid in fails:
        assert TEMPERATURE_REQS & set(by_id[sid].verifies), sid
        assert "FET_MISMATCH" in bad[sid].reason_codes, (sid, bad[sid].reason_codes)
    for sid, r in bad.items():
        if sid not in fails:
            assert (r.verdict, list(r.reason_codes)) == (good[sid].verdict, list(good[sid].reason_codes)), sid
    # the gauge still trips in time and disables the direction in use; only the other FET is wrong
    checks = {c["check_id"]: c["verdict"] for c in bad["SCN-OT-THR-AT-01"].checks}
    assert checks["CHK-TRIP-LATENCY"] == "PASS" and checks["CHK-FAULTMASK"] == "PASS"
    assert sorted(v for k, v in checks.items() if k.startswith("CHK-FET-")) == ["FAIL", "PASS"]


# ----------------------------------------------------------------------------- structure of the sources
def _code(path: Path) -> str:
    return db.strip_c_comments(path.read_text(encoding="utf-8"))


def _file_scope_objects(code: str) -> list[str]:
    """The objects a source defines outside its functions, 'static const int TABLE[6] = {...}', and the objects
    it declares static inside a function ('in a function: static int calls'). Functions and types are left out.
    A small reader for these sources (comments already stripped): it follows the braces."""
    text = "\n".join(line for line in code.splitlines() if not line.lstrip().startswith("#"))
    out, head, i, n = [], "", 0, len(text)

    def skip_block(k: int) -> int:                 # k is at '{': return the index after its '}'
        depth = 0
        while k < n:
            depth += (text[k] == "{") - (text[k] == "}")
            k += 1
            if depth == 0:
                break
        return k

    while i < n:
        ch = text[i]
        if ch == "{":
            is_function = ")" in head and "=" not in head
            end = skip_block(i)
            if is_function:
                out += ["in a function: " + " ".join(m.group(0).split())
                        for m in re.finditer(r"\bstatic\b[^;{]*", text[i:end])]
                head = ""                           # a function definition ends with its body
            else:
                head += "{...}"                     # an initializer or a type body: the declaration goes on to ';'
            i = end
            continue
        if ch == ";":
            decl = " ".join(head.split())
            if decl and "(" not in decl and not decl.startswith(("typedef ", "struct ", "enum ", "union ")):
                out.append(decl)
            head = ""
        else:
            head += ch
        i += 1
    return out


@pytest.mark.parametrize("folder", [EXAMPLE, DEFECT], ids=["example", "defect"])
def test_no_part_keeps_state_of_its_own(folder):
    """The v2 contract has no reset entry, so a DUT must keep no state between calls: at file scope the sources
    define functions and constant tables only."""
    tables = 0
    for rel in SOURCES:
        for decl in _file_scope_objects(_code(folder / rel)):
            assert decl.startswith("static const "), (rel, decl)
            tables += 1
    assert tables == 2                               # the two tables of the gauge model


def test_the_file_scope_reader_sees_a_variable_that_keeps_state():
    code = ("#include <stdint.h>\nstatic const int T[2] = {1, 2};\nstatic uint32_t counter;\nint g_latched = 0;\n"
            "typedef struct { int a; } S;\nstatic S state = {0};\nint f(int x)\n{\n    static int calls;\n    return x;\n}\n")
    assert _file_scope_objects(code) == ["static const int T[2] = {...}", "static uint32_t counter", "int g_latched = 0",
                                         "static S state = {...}", "in a function: static int calls"]


def test_the_bridge_holds_no_protection_logic():
    """The bridge wires: it compares no measured value and no threshold. Its only comparisons are the null checks,
    the loop bound and tests of the flags it combines."""
    code = _code(EXAMPLE / "bridge" / "bridge_v2.c")
    body = "\n".join(line for line in code.splitlines() if not line.lstrip().startswith("#"))
    assert not re.search(r"<=|>=", body)
    relational = [m.group(0) for m in re.finditer(r"[^-<>=!]\s*[<>]\s*[^<>=]", body.replace("->", "."))]
    assert all("BMS_DUT_V2_CHANNELS" in body[body.find(r) - 40: body.find(r) + 40] for r in relational), relational
    for name in ("thresholds", "delays"):
        uses = re.findall(rf"[^\n]*\b{name}\[[^\n]*", body)
        assert uses and all(re.search(rf"=\s*{name}\[", u) for u in uses if "const" not in u), uses
    for word in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c"):
        for line in body.splitlines():
            if word in line and "float" not in line:
                assert re.search(rf"=\s*{word}\s*;", line), line


def test_the_gauge_model_uses_the_temperature_limits_of_the_contract():
    contract = (ROOT / "dut" / "interface" / "bms_dut_v2.h").read_text(encoding="utf-8")
    gauge = (EXAMPLE / "gauge" / "gauge_ic.h").read_text(encoding="utf-8")
    for ours, theirs in (("GAUGE_TEMP_MIN_C", "BMS_DUT_V2_TEMP_MIN_C"), ("GAUGE_TEMP_MAX_C", "BMS_DUT_V2_TEMP_MAX_C")):
        a = re.search(rf"#define\s+{ours}\s+\(([^)]+)\)", gauge)
        b = re.search(rf"#define\s+{theirs}\s+\(([^)]+)\)", contract)
        assert a and b and a.group(1) == b.group(1), (ours, theirs)
