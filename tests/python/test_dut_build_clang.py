"""bms_core/dut_build_clang.py: firmware DLLs built with the bundled clang of llvm-mingw.

The acceptance criteria of the plan of 2026-11-22 (decided before the first build): every example builds and its record
is verified; a DLL needs only KERNEL32 and the Windows C runtime; the same inputs give the same bytes; every team
firmware fixture gets the status and reason code of the MSVC build; the Tier A logs of the generated scenarios and the
outputs of at least 10^5 ticks of boundary inputs equal those of the MSVC DLLs bit for bit; the MSVC DLLs are untouched.

Without the clang of llvm-mingw these tests skip (the reason names BMS_CLANG_ROOT); with BMS_REQUIRE_CLANG=1 they fail.
"""

import json
import math
import os
import struct
from pathlib import Path

import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.harness_a.dll_runner import TickStepper

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "team_fw"
EXPECTED = {"ok": "ok", "bad": "ok", "broken_hal": "build_failed", "broken_noentry": "interface_failed",
            "sigmismatch": "interface_failed", "sigmismatch_pragma": "interface_failed",
            "sigmismatch_kr": "interface_failed", "sigmismatch_kr_pragma": "interface_failed",
            "static_state": None, "static_state_noreset": None}
V2_TARGETS = ("v2", "v1_as_v2", "afe_host_i2c", "gauge_host_smbus")
HAVE_CLANG = dbc.find_clang() is not None
HAVE_MSVC = db.find_vcvars()[0] is not None
if not HAVE_CLANG and os.environ.get("BMS_REQUIRE_CLANG", "").strip() == "1":
    raise RuntimeError("BMS_REQUIRE_CLANG=1 but the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
needs_clang = pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
pytestmark = needs_clang


@pytest.fixture(scope="module")
def examples(tmp_path_factory):
    root = tmp_path_factory.mktemp("clang_examples")
    return root, {t: dbc.build_example(t, root) for t in dbc.EXAMPLES}


def _msvc_dll(target: str) -> Path:
    return ROOT / "build" / dbc.EXAMPLES[target]["out"] / f"{dbc.EXAMPLES[target]['name']}.dll"


def test_every_example_builds_and_its_record_is_verified(examples):
    from bms_core.evidence.suite import interface_verification
    _root, res = examples
    for t, r in res.items():
        assert r.ok, (t, r.reason)
        rec = json.loads(r.record_path.read_text(encoding="utf-8"))
        assert rec["schema"] == db.RECORD_SCHEMA and rec["builder"]["module"] == "bms_core.dut_build_clang"
        assert rec["compiler"]["name"].startswith("clang ") and "interface_probe" in rec
        assert db.verify_build_record(r.dll)[0], t
        if dbc.EXAMPLES[t]["entry"] == db.DEFAULT_ENTRY:
            assert interface_verification(rec["status"], rec)[0] == "verified", t
            assert DutDll(r.dll, interface="v2", require_record=True).record_status == "ok"


def test_a_dll_needs_only_kernel32_and_the_c_runtime(examples):
    _root, res = examples
    for t, r in res.items():
        names = _imports(r.dll)
        assert names and all(n == "kernel32.dll" or n.startswith("api-ms-win-crt-") for n in names), (t, names)


def test_the_same_inputs_give_the_same_bytes(examples, tmp_path):
    _root, res = examples
    again = dbc.build_example("afe_host_i2c", tmp_path)
    assert again.ok and again.record["dll"]["sha256"] == res["afe_host_i2c"].record["dll"]["sha256"]


@pytest.mark.parametrize("variant", list(EXPECTED))
def test_a_team_firmware_fixture_gets_the_status_of_the_msvc_build(variant, tmp_path):
    src = [FIX / variant / "Core" / "Src" / "team_bms_protect.c"]
    inc = [FIX / variant / "Core" / "Inc"]
    r = dbc.build_dut_clang(src, inc, tmp_path / "clang")
    want = EXPECTED[variant]
    if want is not None:
        assert r.status == want, r.reason
    if HAVE_MSVC:
        m = db.build_dut(src, inc, tmp_path / "msvc")
        assert (r.status, r.reason_code) == (m.status, m.reason_code), (r.reason, m.reason)
        if r.ok:
            got = (r.record.get("internal_state") or {}).get("reset_entry")
            assert got == (m.record.get("internal_state") or {}).get("reset_entry")
    assert r.reason and "\n" not in r.reason


def test_a_descriptor_flag_without_a_clang_form_is_refused(tmp_path):
    with pytest.raises(ValueError):
        dbc.build_dut_clang([FIX / "ok" / "Core" / "Src" / "team_bms_protect.c"], [FIX / "ok" / "Core" / "Inc"],
                            tmp_path, flags=["/GL"])
    assert dbc.translate_flags(["/O2", "/utf-8", "/DFOO=1"])[:2] == ["-O2", "-DFOO=1"]


@pytest.fixture(scope="module")
def m50t():
    from bms_core.dut_config import derive_dut_config
    from bms_core.generator import generate
    from bms_core.requirements import load_requirement_set, oracle_view
    rs = load_requirement_set(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    cfg_dict = derive_dut_config(rs, temperature_c=25.0, np_cells=4)
    cfg = DutConfig.from_flat(cfg_dict["thresholds"], cfg_dict["delays"])
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")]
    reqs += [oracle_view(rs.by_id("REQ-FS-INPUT-01"))]
    return rs, cfg, {r["id"]: r for r in reqs}, generate(reqs)


@needs_msvc
@pytest.mark.parametrize("target", V2_TARGETS)
def test_tier_a_logs_equal_the_msvc_dll_bit_for_bit(examples, m50t, target):
    from bms_core.scenarios import realise_tier_a
    _root, res = examples
    msvc = _msvc_dll(target)
    assert msvc.is_file(), f"{msvc} is not built (tools/build_dut_dll.ps1)"
    rs, cfg, req_by_id, specs = m50t
    a, b = DutDll(res[target].dll, interface="v2"), DutDll(msvc, interface="v2")
    assert a.sha256 != b.sha256
    for spec in specs:
        stim = realise_tier_a(spec, req_by_id)
        la, lb = run_sequence(a, cfg, stim, ts_s=rs.ts_s), run_sequence(b, cfg, stim, ts_s=rs.ts_s)
        assert set(la) == set(lb)
        for col in lb:
            assert _same_bits(la[col], lb[col]), (target, spec.id, col)
    assert len(specs) >= 100


@needs_msvc
@pytest.mark.parametrize("target", V2_TARGETS)
def test_boundary_inputs_give_the_outputs_of_the_msvc_dll(examples, m50t, target):
    _root, res = examples
    _rs, cfg, _req, _specs = m50t
    msvc = _msvc_dll(target)
    a = TickStepper(DutDll(res[target].dll, interface="v2"), cfg)
    b = TickStepper(DutDll(msvc, interface="v2"), cfg)
    thresholds = list(cfg.as_flat()[0])
    ticks = 0
    for inputs, commands in _boundary_ticks(thresholds, n=100_000, seed=20261122):
        if commands is not None:
            a.set_commands(commands)
            b.set_commands(commands)
        sa, sb = a.step(*inputs), b.step(*inputs)
        assert (sa, a.charge_enable, a.discharge_enable, a.fault_mask) == (sb, b.charge_enable, b.discharge_enable,
                                                                           b.fault_mask), (target, ticks, inputs)
        assert a.tripped() == b.tripped() and a.counts() == b.counts(), (target, ticks, inputs)
        assert _same_bits(a.raw_telemetry(), b.raw_telemetry()) and _same_bits(a.raw_report(), b.raw_report()), (
            target, ticks, inputs)
        ticks += 1
    assert ticks >= 100_000


def test_the_msvc_dlls_are_untouched(examples):
    root, _res = examples
    for t in dbc.EXAMPLES:
        assert not str(_msvc_dll(t)).startswith(str(root))
        assert dbc.EXAMPLES[t]["out"] in str(_msvc_dll(t)) and "clang" not in str(_msvc_dll(t))


# ------------------------------------------------------------------------------------------------------- helpers
def _imports(dll: Path) -> list[str]:
    """The DLL names of the import directory (lower case), read from the PE file."""
    data = dll.read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    opt = pe + 24
    imp_rva = struct.unpack_from("<I", data, opt + 120)[0]
    sec_off = opt + struct.unpack_from("<H", data, pe + 20)[0]
    secs = [struct.unpack_from("<8sIIII", data, sec_off + 40 * i) for i in range(nsec)]

    def off(rva):
        for _n, vsize, va, rsize, raw in secs:
            if va <= rva < va + max(vsize, rsize):
                return rva - va + raw
        raise ValueError(rva)
    names, p = [], off(imp_rva)
    while True:
        name_rva = struct.unpack_from("<I", data, p + 12)[0]
        if name_rva == 0:
            break
        q = off(name_rva)
        names.append(data[q:data.index(b"\0", q)].decode("ascii").lower())
        p += 20
    return names


def _same_bits(x, y) -> bool:
    """Equal values; NaN equals NaN (its payload is not compared)."""
    if x is None or y is None:
        return x is None and y is None
    xa, ya = np.asarray(x), np.asarray(y)
    if xa.shape != ya.shape:
        return False
    if xa.dtype.kind == "f" or ya.dtype.kind == "f":
        xf, yf = xa.astype(np.float64), ya.astype(np.float64)
        both_nan = np.isnan(xf) & np.isnan(yf)
        same = (xf == yf) & (np.signbit(xf) == np.signbit(yf))
        return bool(np.all(both_nan | same))
    return bool(np.array_equal(xa, ya))


def _boundary_ticks(thresholds, n: int, seed: int):
    """n ticks of inputs that sit on the edges of what a firmware compares: every threshold and its float32
    neighbours (±1, ±2 ulp), NaN, ±Inf, subnormals, ±0 and ordinary values; now and then new command values."""
    rng = np.random.default_rng(seed)
    special = [math.nan, math.inf, -math.inf, 1e-45, -1e-45, 0.0, -0.0, 3.4e38, -3.4e38]
    edges = []
    for t in thresholds:
        t32 = np.float32(t)
        edges += [float(t32), float(np.nextafter(t32, np.float32(np.inf))), float(np.nextafter(t32, np.float32(-np.inf))),
                  float(np.nextafter(np.nextafter(t32, np.float32(np.inf)), np.float32(np.inf))),
                  float(np.nextafter(np.nextafter(t32, np.float32(-np.inf)), np.float32(-np.inf)))]
    ordinary = {"v": (2.4, 4.4), "i": (-40.0, 40.0), "t": (-30.0, 70.0)}
    for k in range(n):
        vals = []
        for kind in ("v", "v", "i", "t"):
            u = rng.random()
            if u < 0.4:
                vals.append(float(rng.choice(edges)))
            elif u < 0.45:
                vals.append(float(rng.choice(special)))
            else:
                lo, hi = ordinary[kind]
                vals.append(float(np.float32(rng.uniform(lo, hi))))
        commands = None
        if k % 997 == 0:
            commands = [float(rng.integers(0, 2)) for _ in range(10)] + [math.nan] * 6
        yield vals, commands


# ------------------------------------------------------------------------------------------- builds with coverage
COVERAGE_TARGETS = ("v2", "afe_host_i2c")          # afe_host_i2c keeps state between calls


@pytest.fixture(scope="module")
def coverage_builds(tmp_path_factory):
    root = tmp_path_factory.mktemp("clang_coverage")
    return {t: dbc.build_example(t, root, coverage=True) for t in COVERAGE_TARGETS}


@pytest.mark.parametrize("target", COVERAGE_TARGETS)
def test_a_build_with_coverage_adds_the_profile_entries_and_nothing_else(coverage_builds, examples, target):
    """The DLL of a build with coverage passes the checks of every build, exports the entries of the plain build and
    the three entries of the profile runtime, needs no other DLL, and reports the internal state of the plain build
    (the counters of the instrumentation are no state of the firmware). The plain build has no coverage block."""
    r, plain = coverage_builds[target], examples[1][target]
    assert r.ok, r.reason
    rec = json.loads(r.record_path.read_text(encoding="utf-8"))
    assert db.verify_build_record(r.dll)[0]
    assert DutDll(r.dll, interface="v2", require_record=True).record_status == "ok"
    assert rec["coverage"]["tool"] == "llvm" and rec["coverage"]["exports"] == list(dbc.PROFILE_EXPORTS)
    assert "-fcoverage-mcdc" in rec["flags"] and "-fprofile-instr-generate" in rec["link_flags"]
    assert set(rec["dll"]["exports"]) == set(plain.record["dll"]["exports"]) | set(dbc.PROFILE_EXPORTS)
    assert rec["internal_state"] == plain.record["internal_state"]
    assert "coverage" not in plain.record
    names = _imports(r.dll)
    assert all(n == "kernel32.dll" or n.startswith("api-ms-win-crt-") for n in names), names
    if target == "afe_host_i2c":
        assert rec["internal_state"]["objects"], "the AFE host example keeps state between calls"


def test_a_build_with_coverage_writes_its_profile_only_when_asked(coverage_builds, tmp_path, monkeypatch):
    """Without the start-up code of the profile runtime the DLL writes no file when it is loaded; the caller resets
    the counters and writes the profile where it says."""
    import ctypes
    import shutil

    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    copy = tmp_path / "copy" / "bms_dut_v2.dll"
    copy.parent.mkdir()
    shutil.copyfile(coverage_builds["v2"].dll, copy)
    lib = ctypes.CDLL(str(copy))
    assert not list(work.iterdir())
    lib.__llvm_profile_reset_counters()
    name = ctypes.create_string_buffer(str(tmp_path / "run.profraw").encode("mbcs"))
    lib.__llvm_profile_set_filename(name)
    assert lib.__llvm_profile_write_file() == 0 and (tmp_path / "run.profraw").stat().st_size > 0
    assert not list(work.iterdir())
