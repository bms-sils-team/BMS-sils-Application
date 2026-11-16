"""DUT build and load (gaps G1 and G2): bms_core.dut_build and the loading rules of bms_core.harness_a.dll_runner.

The team-firmware fixtures in tests/fixtures/team_fw (README there) are the variants of the capability check of
2026-11-03. Expectations:
* ok builds, exports bms_dut_step_v2 and behaves exactly like the shipped native v2 example;
* bad builds (its defect is logic: the oracle judges it FAIL, which is right for a well-formed DUT);
* broken_hal is build_failed, broken_noentry and sigmismatch are interface_failed (sigmismatch only because the
  interface header is force-included with /W4 /WX);
* sigmismatch_pragma, sigmismatch_kr and sigmismatch_kr_pragma are interface_failed whatever warning pragmas they
  hold (the interface probe; an old-style K&R definition of the entry is refused);
* only an ok build leaves a DLL, every build writes build_record.json, and a failed rebuild removes the old DLL;
* the loader raises DutLoadError with a DUT_* reason code for every unusable DLL and never falls back to the v1
  entry when v2 is expected.
Builds need MSVC x64 (found with vswhere or BMS_VCVARS64); without it those tests are skipped, the others run.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.dut_build import build_dut, describe_folder, verify_build_record
from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.harness_a.dll_runner import DEFAULT_DLL, DEFAULT_DLL_V2, DutLoadError

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "team_fw"
EXPECTED = {"ok": "ok", "bad": "ok", "broken_hal": "build_failed", "broken_noentry": "interface_failed",
            "sigmismatch": "interface_failed", "sigmismatch_pragma": "interface_failed",
            "sigmismatch_kr": "interface_failed", "sigmismatch_kr_pragma": "interface_failed"}
OLD_STYLE = ("the entry must be defined in prototype form; an old-style (K&R) definition is not checked against "
             "bms_dut_v2.h")
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
needs_v1_dll = pytest.mark.skipif(not DEFAULT_DLL.exists(), reason="v1 example DLL not built")


def _src(v: str) -> list[Path]:
    return [FIX / v / "Core" / "Src" / "team_bms_protect.c"]


def _inc(v: str) -> list[Path]:
    return [FIX / v / "Core" / "Inc"]


def _has_hangul(s: str) -> bool:
    return any("\uac00" <= ch <= "\ud7a3" for ch in s)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found")
    root = tmp_path_factory.mktemp("team_fw_builds")
    return {v: build_dut(_src(v), _inc(v), root / v) for v in EXPECTED}


# ------------------------------------------------------------------------------------------- fixture statuses
@needs_msvc
@pytest.mark.parametrize("variant", list(EXPECTED))
def test_every_fixture_variant_gives_its_status(built, variant):
    r = built[variant]
    assert r.status == EXPECTED[variant], r.reason
    out_dir = r.record_path.parent
    assert r.record_path == out_dir / "build_record.json" and r.record_path.is_file()
    on_disk = json.loads(r.record_path.read_text(encoding="utf-8"))
    assert on_disk == json.loads(json.dumps(r.record)) and on_disk["status"] == r.status
    assert r.reason and "\n" not in r.reason and not _has_hangul(r.reason), r.reason   # one English line
    assert on_disk["reason"] == r.reason and on_disk["log_tail"] == r.log_tail
    dll = out_dir / "bms_dut_v2.dll"
    if r.status == "ok":
        assert r.dll == dll and dll.is_file() and on_disk["dll"]["sha256"] == db._sha256_file(dll)
        assert "bms_dut_step_v2" in db.pe_info(dll)[1] and on_disk["dll"]["exports"] == ["bms_dut_step_v2"]
        assert r.reason_code is None and verify_build_record(dll)[0]
    else:
        assert r.dll is None and on_disk["dll"] is None
        assert not dll.exists(), "a failed build must not leave a DLL (not even a 0-byte one)"
        assert r.reason_code == {"build_failed": "DUT_BUILD_FAILED", "interface_failed": "DUT_INTERFACE"}[r.status]
        assert on_disk["reason_code"] == r.reason_code


@needs_msvc
def test_failure_reasons_name_the_cause(built):
    assert "C1083" in built["broken_hal"].reason and "stm32f4xx_hal.h" in built["broken_hal"].reason
    assert "no source file defines bms_dut_step_v2" in built["broken_noentry"].reason
    sig = built["sigmismatch"].reason
    assert "C4028" in sig and "bms_dut_v2.h" in sig and "formal parameter 1" in sig, sig
    # the compiler's own (localized) text stays in the log tail and build.log
    assert "C4028" in built["sigmismatch"].log_tail
    assert (built["broken_hal"].record_path.parent / "build.log").is_file()


@needs_msvc
def test_ok_record_has_the_contract_fields(built):
    r = built["ok"]
    rec = r.record
    for key in ("status", "created_utc", "name", "entry", "interface", "sources", "headers", "include_dirs", "compiler",
                "flags", "def_file", "dll", "log_tail", "reason", "descriptor_sha256"):
        assert key in rec, key
    assert rec["name"] == "bms_dut_v2" and rec["entry"] == "bms_dut_step_v2"
    assert rec["sources"] == [{"path": _src("ok")[0].as_posix(), "sha256": db._sha256_file(_src("ok")[0])}]
    team_header = (_inc("ok")[0] / "bms_dut_v2.h").as_posix()
    assert team_header in {h["path"] for h in rec["headers"]}, "every .h of the include dirs is hashed"
    assert team_header in {h["path"] for h in rec["included_headers"]}, "the headers the compiler opened are recorded"
    assert all(len(h["sha256"]) == 64 for h in rec["headers"] + rec["included_headers"])
    assert rec["compiler"]["path"].lower().endswith("cl.exe") and rec["compiler"]["version"][:2].isdigit()
    assert {"/W4", "/WX", "/TC", "/O2", "/fp:precise"} <= set(rec["flags"].split())
    assert any(f.startswith("/FI") and f.endswith("bms_dut_v2.h") for f in rec["flags"].split())
    assert rec["interface"]["sha256"] == db._sha256_file(db.DEFAULT_INTERFACE_HEADER)
    assert rec["def_file"]["sha256"] == db._sha256_file(db.DEFAULT_DEF_FILE)
    assert rec["builder"]["version"] == db.BUILDER_VERSION
    assert {"C4026", "C4028", "C4131"} <= set(rec["interface_probe"]["warnings_as_errors"])
    assert rec["include_dirs"][-1] == db.DEFAULT_INTERFACE_HEADER.parent.as_posix()
    # a build of describe_folder's proposal carries the proposal's descriptor hash
    prop = describe_folder(FIX / "ok")
    assert prop["sources"] == [s["path"] for s in rec["sources"]] and prop["include_dirs"] == [_inc("ok")[0].as_posix()]
    assert prop["descriptor_sha256"] == rec["descriptor_sha256"]


@needs_msvc
def test_same_sources_and_flags_give_the_same_dll(built, tmp_path):
    again = build_dut(_src("ok"), _inc("ok"), tmp_path / "again")
    assert again.ok and again.record["dll"]["sha256"] == built["ok"].record["dll"]["sha256"]
    rec_path = DEFAULT_DLL_V2.parent / "build_record.json"
    if DEFAULT_DLL_V2.exists() and rec_path.exists():
        shipped = json.loads(rec_path.read_text(encoding="utf-8-sig"))
        compiler = json.dumps(shipped.get("compiler"))
        if built["ok"].record["compiler"]["version"] in compiler and "/fp:precise" in str(shipped.get("flags")):
            # same compiler and flags: the renamed team copy of the v2 example is byte-identical to it (/Brepro)
            assert built["ok"].record["dll"]["sha256"] == db._sha256_file(DEFAULT_DLL_V2)


# ------------------------------------------------------------------------------------------- behaviour of the ok build
@pytest.fixture(scope="module")
def m50t_specs():
    from bms_core.dut_config import derive_dut_config
    from bms_core.generator import generate
    from bms_core.requirements import load_requirement_set, oracle_view
    rs = load_requirement_set(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    cfg_dict = derive_dut_config(rs, temperature_c=25.0, np_cells=4)
    cfg = DutConfig.from_flat(cfg_dict["thresholds"], cfg_dict["delays"])
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")]
    reqs += [oracle_view(rs.by_id("REQ-FS-INPUT-01"))]
    specs = generate(reqs)
    picked = [s for s in specs if s.id in {
        "SCN-COV-THR-AT-01", "SCN-COV-THR-JUSTBELOW-01", "SCN-COV-TIM-N-01", "SCN-COV-TIM-NM1-01", "SCN-CUV-REC-M-01",
        "SCN-OCC-CYCLE-X3-01", "SCN-OCD-INT-DUTY-01", "SCN-OT-SENS-FROZEN-01", "SCN-UT-THR-AT-01",
        "SCN-COMB-COV-OCC-01", "SCN-FS-INPUT-NAN-VMAX-01", "SCN-FS-INPUT-T-OUT-OF-RANGE-01"}]
    assert len(picked) == 12
    return rs, cfg, {r.id: oracle_view(r) for r in rs.requirements}, picked


def _reference_dll(tmp_path_factory) -> Path:
    """The shipped v2 example DLL when it is built, else the example built from dut/examples/protection_v2."""
    if DEFAULT_DLL_V2.exists():
        return DEFAULT_DLL_V2
    r = build_dut([ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"], [ROOT / "dut" / "interface"],
                  tmp_path_factory.mktemp("example_v2"))
    assert r.ok, r.reason
    return r.dll


@needs_msvc
def test_ok_build_behaves_like_the_shipped_example(built, m50t_specs, tmp_path_factory):
    from bms_core.scenarios import realise_tier_a
    rs, cfg, req_by_id, specs = m50t_specs
    team, example = DutDll(built["ok"].dll), DutDll(_reference_dll(tmp_path_factory))
    assert team.interface == example.interface == "v2" and team.record_status == "ok"
    for spec in specs:
        stim = realise_tier_a(spec, req_by_id)
        a, b = run_sequence(team, cfg, stim, ts_s=rs.ts_s), run_sequence(example, cfg, stim, ts_s=rs.ts_s)
        for col in b:
            assert np.array_equal(np.asarray(a[col]), np.asarray(b[col]), equal_nan=True), (spec.id, col)


@needs_msvc
def test_ok_and_bad_builds_are_judged_by_the_oracle(built, m50t_specs):
    """A well-formed DUT gets logic verdicts: the ok copy passes, the copy that trips COV one tick early FAILs."""
    from bms_core.evidence import run_suite
    rs, cfg, _, specs = m50t_specs
    cov_timing = [s for s in specs if s.id in ("SCN-COV-THR-AT-01", "SCN-COV-TIM-N-01")]
    ok = {r.scenario_id: r.verdict for r in run_suite(cov_timing, rs, cfg, built["ok"].dll).results}
    bad = {r.scenario_id: r.verdict for r in run_suite(cov_timing, rs, cfg, built["bad"].dll).results}
    assert set(ok.values()) == {"PASS"}, ok
    assert set(bad.values()) == {"FAIL"}, bad


# ------------------------------------------------------------------------------------------- stale DLLs and records
def _copy_build(src_dir: Path, dst_dir: Path) -> Path:
    dst_dir.mkdir(parents=True, exist_ok=True)
    for name in ("bms_dut_v2.dll", "build_record.json"):
        shutil.copy2(src_dir / name, dst_dir / name)
    return dst_dir / "bms_dut_v2.dll"


@needs_msvc
def test_failed_rebuild_removes_the_old_dll(tmp_path):
    out = tmp_path / "team"
    first = build_dut(_src("ok"), _inc("ok"), out)
    assert first.ok and first.dll.is_file()
    loaded = DutDll(first.dll)                      # loaded from a shadow copy: the build folder stays unlocked
    assert loaded.loaded_path != first.dll
    second = build_dut(_src("broken_hal"), _inc("broken_hal"), out)
    assert second.status == "build_failed"
    assert not (out / "bms_dut_v2.dll").exists() and not (out / "bms_dut_v2.lib").exists()
    assert json.loads((out / "build_record.json").read_text(encoding="utf-8"))["status"] == "build_failed"
    ok, why = verify_build_record(out / "bms_dut_v2.dll")
    assert not ok
    with pytest.raises(DutLoadError) as e:
        DutDll(out / "bms_dut_v2.dll")
    assert e.value.reason_code == "DUT_BUILD_FAILED" and "C1083" in e.value.reason


def _cov_trip_index(dll: DutDll) -> int:
    """Index of the first tick with COV tripped when max_group_voltage_v sits on the 4.20 V threshold (N = 50)."""
    cfg = DutConfig.from_flat([4.2, 4.1, 2.5, 2.8, 10.0, 5.0, -26.0, -5.0, 55.0, 50.0, -20.0, -15.0],
                              [50, 20, 50, 20, 20, 10, 20, 10, 50, 50, 50, 50])
    log = run_sequence(dll, cfg, np.array([[4.2, 3.7, 0.0, 25.0]] * 60))
    return int(np.argmax(log["trip_cov"] == 1))


@needs_msvc
def test_rebuild_while_another_loader_holds_the_dll(tmp_path):
    out = tmp_path / "team"
    first = build_dut(_src("ok"), _inc("ok"), out)
    held = DutDll(first.dll, shadow_copy=False)     # Windows locks a DLL loaded from its own path
    assert held.loaded_path == first.dll and _cov_trip_index(held) == 49
    second = build_dut(_src("bad"), _inc("bad"), out)
    assert second.ok, second.reason
    assert any("moved to" in n for n in second.record["notes"]), second.record["notes"]
    assert db._sha256_file(out / "bms_dut_v2.dll") == second.record["dll"]["sha256"] != first.record["dll"]["sha256"]
    # the rebuilt DLL at the same path is really loaded, although this process still holds the old module of that path
    fresh = DutDll(out / "bms_dut_v2.dll")
    assert fresh.sha256 == second.record["dll"]["sha256"] and _cov_trip_index(fresh) == 48
    assert _cov_trip_index(held) == 49


@needs_msvc
def test_verify_build_record_detects_a_swapped_dll(built, tmp_path):
    dll = _copy_build(built["ok"].record_path.parent, tmp_path / "swapped")
    assert verify_build_record(dll)[0]
    shutil.copy2(built["bad"].dll, dll)             # another DLL put in place after the build
    ok, why = verify_build_record(dll)
    assert not ok and "not the DLL its build record describes" in why, why
    with pytest.raises(DutLoadError) as e:
        DutDll(dll)
    assert e.value.reason_code == "DUT_RECORD_MISMATCH"


@needs_msvc
def test_build_records_that_cannot_vouch_for_the_dll_are_refused(built, tmp_path):
    dll = _copy_build(built["ok"].record_path.parent, tmp_path / "rec")
    rec_path = dll.parent / "build_record.json"
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    # failed record next to an old DLL
    rec_path.write_text(json.dumps({**rec, "status": "interface_failed", "dll": None, "reason": "x"}), encoding="utf-8")
    assert not verify_build_record(dll)[0]
    with pytest.raises(DutLoadError) as e:
        DutDll(dll)
    assert e.value.reason_code == "DUT_INTERFACE"
    # unreadable record
    rec_path.write_text("{not json", encoding="utf-8")
    with pytest.raises(DutLoadError) as e:
        DutDll(dll)
    assert e.value.reason_code == "DUT_RECORD_MISMATCH"
    # record of the build script before 2026-11-06: accepted only when its artifact hash matches, never when required
    legacy = {"target": "v2", "interface": "bms_dut_step_v2/v2",
              "artifacts": [{"path": "bms_dut_v2.dll", "sha256": rec["dll"]["sha256"]}]}
    rec_path.write_text(json.dumps(legacy), encoding="utf-8")
    assert DutDll(dll).record_status == "legacy"
    assert not verify_build_record(dll)[0]
    with pytest.raises(DutLoadError) as e:
        DutDll(dll, require_record=True)
    assert e.value.reason_code == "DUT_RECORD_MISMATCH"
    legacy["artifacts"][0]["sha256"] = "0" * 64
    rec_path.write_text(json.dumps(legacy), encoding="utf-8")
    with pytest.raises(DutLoadError) as e:
        DutDll(dll)
    assert e.value.reason_code == "DUT_RECORD_MISMATCH"
    # no record at all: loaded (provenance unknown) unless a record is required
    rec_path.unlink()
    assert DutDll(dll).record_status == "missing"
    with pytest.raises(DutLoadError) as e:
        DutDll(dll, require_record=True)
    assert e.value.reason_code == "DUT_RECORD_MISMATCH"


# ------------------------------------------------------------------------------------------- loader rules without a build
@needs_v1_dll
def test_no_silent_v1_fallback_when_v2_is_expected(tmp_path):
    v1_named_v2 = tmp_path / "v2name" / "bms_dut_v2.dll"
    v1_named_v2.parent.mkdir()
    shutil.copy2(DEFAULT_DLL, v1_named_v2)
    with pytest.raises(DutLoadError) as e:
        DutDll(v1_named_v2)                         # the file name says v2
    assert e.value.reason_code == "DUT_INTERFACE" and "bms_dut_step_v2" in e.value.reason
    with pytest.raises(DutLoadError) as e:
        DutDll(DEFAULT_DLL, interface="v2")         # the caller says v2
    assert e.value.reason_code == "DUT_INTERFACE"
    other = tmp_path / "other" / "bms_protection__copy.dll"
    other.parent.mkdir()
    shutil.copy2(DEFAULT_DLL, other)
    assert DutDll(other).interface == "v1"          # no expectation (like the mutant DLLs): auto-detected


def test_unusable_dll_files_are_dut_build_problems(tmp_path):
    with pytest.raises(DutLoadError) as e:
        DutDll(tmp_path / "missing" / "bms_dut_v2.dll")
    assert e.value.reason_code == "DUT_BUILD_FAILED" and "not found" in e.value.reason
    empty = tmp_path / "empty" / "bms_dut_v2.dll"
    empty.parent.mkdir()
    empty.write_bytes(b"")
    with pytest.raises(DutLoadError) as e:
        DutDll(empty)
    assert e.value.reason_code == "DUT_BUILD_FAILED" and "0 bytes" in e.value.reason
    text = tmp_path / "text" / "bms_dut_v2.dll"
    text.parent.mkdir()
    text.write_text("not a DLL")
    with pytest.raises(DutLoadError) as e:
        DutDll(text)
    assert e.value.reason_code == "DUT_BUILD_FAILED"
    assert isinstance(e.value, RuntimeError) and str(e.value).startswith("DUT_BUILD_FAILED: ")


# ------------------------------------------------------------------------------------------- other interface checks
@needs_msvc
def test_export_is_checked_after_linking(tmp_path):
    no_exports = tmp_path / "no_exports.def"
    no_exports.write_text("LIBRARY bms_dut_v2\nEXPORTS\n", encoding="utf-8")
    r = build_dut(_src("ok"), _inc("ok"), tmp_path / "out", def_file=no_exports)
    assert r.status == "interface_failed" and "does not export bms_dut_step_v2" in r.reason, r.reason
    assert not (tmp_path / "out" / "bms_dut_v2.dll").exists()
    team_def = build_dut(_src("broken_noentry"), _inc("broken_noentry"), tmp_path / "teamdef", name="team_bms",
                         def_file=FIX / "broken_noentry" / "team_bms.def")
    assert team_def.status == "interface_failed" and not (tmp_path / "teamdef" / "team_bms.dll").exists()


@needs_msvc
def test_modified_copy_of_the_interface_header_is_an_interface_failure(tmp_path):
    team = tmp_path / "hdr"
    shutil.copytree(FIX / "ok", team)
    header = team / "Core" / "Inc" / "bms_dut_v2.h"
    text = header.read_text(encoding="utf-8")
    header.write_text(text.replace("#define BMS_DUT_V2_H", "#define BMS_DUT_V2_H\n/* team note: copied 2026-11 */"),
                      encoding="utf-8")
    r = build_dut([team / "Core" / "Src" / "team_bms_protect.c"], [team / "Core" / "Inc"], tmp_path / "out")
    assert r.ok, "a copy that differs only in comments is the same contract"
    swapped = text.replace("#define BMS_DUT_V2_COV  0U", "#define BMS_DUT_V2_COV  1U").replace(
        "#define BMS_DUT_V2_CUV  1U", "#define BMS_DUT_V2_CUV  0U")
    assert swapped != text
    header.write_text(swapped, encoding="utf-8")
    r = build_dut([team / "Core" / "Src" / "team_bms_protect.c"], [team / "Core" / "Inc"], tmp_path / "out")
    assert r.status == "interface_failed" and "include guard" in r.reason, r.reason
    assert not (tmp_path / "out" / "bms_dut_v2.dll").exists(), "the earlier ok DLL is gone too"


@needs_msvc
def test_entry_redefined_with_another_return_type_is_an_interface_failure(tmp_path):
    src = tmp_path / "ret.c"
    src.write_text(_src("ok")[0].read_text(encoding="utf-8").replace(
        "int bms_dut_step_v2(float max_group_voltage_v,", "long long bms_dut_step_v2(float max_group_voltage_v,"),
        encoding="utf-8")
    r = build_dut([src], _inc("ok"), tmp_path / "out")
    assert r.status == "interface_failed" and "C2371" in r.reason, r.reason


def _copy_with(tmp_path: Path, base: str, edit) -> tuple[list[Path], list[Path]]:
    team = tmp_path / "team"
    shutil.copytree(FIX / base, team)
    src = team / "Core" / "Src" / "team_bms_protect.c"
    src.write_text(edit(src.read_text(encoding="utf-8")), encoding="utf-8")
    return [src], [team / "Core" / "Inc"]


def _sigmismatch_with(tmp_path: Path, edit) -> tuple[list[Path], list[Path]]:
    return _copy_with(tmp_path, "sigmismatch", edit)


def _before_entry(line: str):
    def edit(text: str) -> str:
        i = text.index("int bms_dut_step_v2(")
        return text[:i] + line + "\n" + text[i:]
    return edit


def _entry_through_macro(text: str) -> str:
    i = text.index("int bms_dut_step_v2(")
    return (text[:i] + "#define TEAM_ENTRY(name) __pragma(warning(disable: 4028)) int name\nTEAM_ENTRY(bms_dut_step_v2)"
            + text[text.index("(", i):])


@needs_msvc
@pytest.mark.parametrize("edit", [_before_entry("#pragma warning(push, 0)"), _before_entry("__pragma(warning(disable: 4028))"),
                                  _before_entry('_Pragma("warning(disable: 4028)")'),
                                  _before_entry("#  pragma   warning ( disable : 4028 4029 )"), _entry_through_macro],
                         ids=["push0", "__pragma", "_Pragma", "spaced", "macro"])
def test_a_warning_pragma_cannot_hide_a_signature_mismatch(tmp_path, edit):
    """Review of 2026-11-08: '#pragma warning(disable: 4028)' (the sigmismatch_pragma fixture) or 'push, 0' before the
    definition made the /W4 /WX build 'ok', and the double-input entry gave 170 false logic FAILs. The interface probe
    compiles the preprocessed source without its warning pragmas."""
    r = build_dut(*_sigmismatch_with(tmp_path, edit), tmp_path / "out")
    assert r.status == "interface_failed" and r.reason_code == "DUT_INTERFACE", r.reason
    assert "C4028" in r.reason and "warning pragma" in r.reason and "team_bms_protect.c(" in r.reason, r.reason
    assert not (tmp_path / "out" / "bms_dut_v2.dll").exists() and r.record["dll"] is None


@needs_msvc
def test_the_pragma_fixture_names_the_hidden_diagnostic(built):
    r = built["sigmismatch_pragma"]
    assert "team_bms_protect.c(119): warning C4028 (treated as error): formal parameter 1 different" in r.reason, r.reason


@needs_msvc
def test_own_warning_pragmas_of_a_correct_copy_are_fine(built, tmp_path):
    team = tmp_path / "team"
    shutil.copytree(FIX / "ok", team)
    src = team / "Core" / "Src" / "team_bms_protect.c"
    src.write_text(_before_entry("#pragma warning(disable: 4100 4189)")(src.read_text(encoding="utf-8")), encoding="utf-8")
    r = build_dut([src], [team / "Core" / "Inc"], tmp_path / "out")
    assert r.ok, r.reason
    assert r.record["dll"]["sha256"] == built["ok"].record["dll"]["sha256"], "a pragma line changes no code"
    probe = r.record["interface_probe"]
    assert probe["warning_pragmas_ignored"] >= 1 and probe["hidden_conflicts_elsewhere"] == []


# ------------------------------------------------------------------------------------------- old-style (K&R) entry
KR_FLOAT_HEAD = ("int bms_dut_step_v2(max_group_voltage_v, min_group_voltage_v, pack_current_a, temperature_c,\n"
                 "                    thresholds, delays, count_in, tripped_in, count_out, tripped_out,\n"
                 "                    charge_enable_out, discharge_enable_out, fault_mask_out)\n"
                 "    float max_group_voltage_v;\n    float min_group_voltage_v;\n    float pack_current_a;\n"
                 "    float temperature_c;\n    const float *thresholds;\n    const uint32_t *delays;\n"
                 "    const uint32_t *count_in;\n    const int32_t *tripped_in;\n    uint32_t *count_out;\n"
                 "    int32_t *tripped_out;\n    int32_t *charge_enable_out;\n    int32_t *discharge_enable_out;\n"
                 "    uint32_t *fault_mask_out;\n")


def _entry_head(text: str) -> tuple[int, int]:
    """(start of the entry's definition, its body's '{') in a fixture source."""
    i = text.index("int bms_dut_step_v2(")
    return i, text.index("{", i)


def _entry_defined_as(head: str):
    """The entry defined with another head and the body 'return 0;'; its old body stays behind '#if 0' (it reads the
    parameters)."""
    def edit(text: str) -> str:
        i, j = _entry_head(text)
        return text[:i] + head + "\n{\n    return 0;\n}\n#if 0\n" + text[j:] + "\n#endif\n"
    return edit


def _kr_float_entry(prefix: str):
    """The ok copy with its entry rewritten in the K&R style with the contract's own (float) types."""
    def edit(text: str) -> str:
        i, j = _entry_head(text)
        return text[:i] + prefix + KR_FLOAT_HEAD + text[j:]
    return edit


def _kr_entry_through_macro(text: str) -> str:
    """The identifier list written through a macro that also switches C4131 off (__pragma inside the macro)."""
    i = text.index("int bms_dut_step_v2(")
    j = text.index(")", i) + 1
    names = " ".join(text[text.index("(", i) + 1:j - 1].split())
    return (text[:i] + "#define TEAM_KR_ENTRY(name, args) __pragma(warning(disable: 4131)) int name args\n"
            + f"TEAM_KR_ENTRY(bms_dut_step_v2, ({names}))" + text[j:])


@needs_msvc
@pytest.mark.parametrize("variant, line", [("sigmismatch_kr", 118), ("sigmismatch_kr_pragma", 119)])
def test_an_old_style_definition_of_the_entry_is_an_interface_failure(built, tmp_path, capsys, variant, line):
    """Final check of 2026-11-09: the entry defined in the old (K&R) style, with an identifier list and the measurement
    inputs declared double, is not checked against the force-included prototype (MSVC reports no C4028, only C4131 at
    level 4). With '#pragma warning(disable: 4131)' (sigmismatch_kr_pragma) builder 1.1.0 built it 'ok' and the suite
    gave 170 logic FAILs; without the pragma (sigmismatch_kr) it was build_failed. Both are interface_failed now."""
    r = built[variant]
    assert r.status == "interface_failed" and r.reason_code == "DUT_INTERFACE", r.reason
    assert f"team_bms_protect.c({line}): bms_dut_step_v2 is defined in the old (K&R) style" in r.reason, r.reason
    assert OLD_STYLE in r.reason and r.dll is None and r.record["dll"] is None
    assert not (r.record_path.parent / "bms_dut_v2.dll").exists()
    assert db.main(["build", "--source", str(_src(variant)[0]), "--include", str(_inc(variant)[0]),
                    "--out", str(tmp_path / "cli")]) == 3
    assert "[interface_failed]" in capsys.readouterr().out


@needs_msvc
@pytest.mark.parametrize("base, edit", [
    ("sigmismatch_kr", _before_entry("#pragma warning(push, 0)")),
    ("sigmismatch_kr", _before_entry("__pragma(warning(disable: 4131))")),
    ("sigmismatch_kr", _kr_entry_through_macro),
    ("ok", _kr_float_entry("#pragma warning(disable: 4131)\n")),
    ("ok", _entry_defined_as("int bms_dut_step_v2()")),
    ("ok", _entry_defined_as("#pragma warning(push, 0)\nint bms_dut_step_v2()")),
], ids=["push0", "__pragma", "macro", "float_types_pragma", "empty_parens", "empty_parens_push0"])
def test_no_pragma_lets_an_old_style_entry_through(tmp_path, base, edit):
    """Other ways to write or hide an old-style entry: 'push, 0', __pragma, a macro that writes the identifier list,
    the contract's own float types (the build fails on C4244 in the body, since K&R float parameters are promoted to
    double), and empty parentheses (an empty identifier list; with 'push, 0' builder 1.1.0 built it 'ok', a DLL
    whose entry reads none of its inputs)."""
    r = build_dut(*_copy_with(tmp_path, base, edit), tmp_path / "out")
    assert r.status == "interface_failed" and r.reason_code == "DUT_INTERFACE", r.reason
    assert "bms_dut_step_v2 is defined in the old (K&R) style" in r.reason and OLD_STYLE in r.reason, r.reason
    assert "team_bms_protect.c(" in r.reason and not (tmp_path / "out" / "bms_dut_v2.dll").exists()


@needs_msvc
def test_the_compiler_also_refuses_an_old_style_entry(tmp_path, monkeypatch):
    """The old-style check has two parts: the text of the preprocessed sources, and the compiler (the interface probe
    raises C4131 to level 1 and makes it an error; the /W4 /WX build reports it unless a pragma hides it). With the
    text part switched off, the compiler part alone gives the same result."""
    monkeypatch.setattr(db, "_KR_DECLARATIONS_RE", re.compile(r"(?!)"))      # the text check never finds a K&R list
    for variant, line in (("sigmismatch_kr", 118), ("sigmismatch_kr_pragma", 119)):
        r = build_dut(_src(variant), _inc(variant), tmp_path / variant)
        assert r.status == "interface_failed", r.reason
        assert f"team_bms_protect.c({line}): bms_dut_step_v2 is defined in the old (K&R) style" in r.reason, r.reason


@needs_msvc
def test_a_void_entry_hidden_by_a_pragma_is_an_interface_failure(tmp_path):
    """'(void)' is a prototype, not an old-style list, but it contradicts the 13 parameters of the contract: C4026 (level
    1), which '#pragma warning(push, 0)' hid from builder 1.1.0 (it built 'ok'). The probe makes C4026 an error."""
    r = build_dut(*_copy_with(tmp_path, "ok", _entry_defined_as("#pragma warning(push, 0)\nint bms_dut_step_v2(void)")),
                  tmp_path / "out")
    assert r.status == "interface_failed" and r.reason_code == "DUT_INTERFACE", r.reason
    assert "C4026" in r.reason and "warning pragma" in r.reason and "old (K&R) style" not in r.reason, r.reason


@needs_msvc
def test_an_old_style_helper_function_is_only_noted(tmp_path):
    """Only the entry must be in prototype form: an old-style helper of the team's own code, with its C4131 switched
    off by a pragma, builds; the record notes it."""
    helper = "static int team_helper(a, b)\n    int a;\n    int b;\n{\n    return a + b;\n}\n\n"

    def edit(text: str) -> str:
        i, _ = _entry_head(text)
        text = text[:i] + "#pragma warning(disable: 4131)\n" + helper + text[i:]
        return text.replace("    uint32_t mask = 0U;\n", "    uint32_t mask = 0U;\n    (void)team_helper(1, 2);\n", 1)
    r = build_dut(*_copy_with(tmp_path, "ok", edit), tmp_path / "out")
    assert r.ok, r.reason
    hidden = r.record["interface_probe"]["hidden_conflicts_elsewhere"]
    assert len(hidden) == 1 and "C4131" in hidden[0] and "team_helper" in hidden[0], hidden
    assert any("old-style definition outside the entry" in n and "team_helper" in n for n in r.record["notes"])


def test_find_symbol_uses_tells_old_style_definitions_apart():
    e = "bms_dut_step_v2"
    cases = {   # text: (definitions, old_style)
        "int bms_dut_step_v2(float a, float b)\n{\n    return 0;\n}\n": ([1], []),
        "int bms_dut_step_v2(void) { return 0; }\n": ([1], []),
        "int bms_dut_step_v2( void )\n{\n    return 0;\n}\n": ([1], []),
        "int bms_dut_step_v2()\n{\n    return 0;\n}\n": ([1], [1]),
        "int bms_dut_step_v2(a, b)\n    double a;\n    const float *b;\n{\n    return 0;\n}\n": ([1], [1]),
        "int bms_dut_step_v2(a, b)      /* implicit int */\n{\n    return a + b;\n}\n": ([1], [1]),
        "int bms_dut_step_v2(a, cb)\n    double a;\n    int (*cb)(int);\n{\n    return 0;\n}\n": ([1], [1]),
        "int bms_dut_step_v2(/* x */ a, b) // y\n    double a, b;\n{\n    return 0;\n}\n": ([1], [1]),
        "int bms_dut_step_v2(float a, float b);\nint bms_dut_step_v2();\n": ([], []),
        "int team(void)\n{\n    return bms_dut_step_v2(a, b);\n}\n": ([], []),
    }
    for text, (defs, old) in cases.items():
        uses = db.find_symbol_uses(text, e)
        assert (uses["definitions"], uses["old_style"]) == (defs, old), (text, uses)
    kr = db.find_symbol_uses("int bms_dut_step_v2(a, b)\n    double a;\n    double b;\n{\n    return 0;\n}\n", e)
    assert kr["spans"] == [(1, 4)] and kr["uses"] == [] and kr["declarations"] == []     # from the name to the '{'


def test_describe_folder_flags_an_old_style_entry():
    for variant, line in (("sigmismatch_kr", 118), ("sigmismatch_kr_pragma", 119)):
        d = describe_folder(FIX / variant)
        assert d["entry_defined"] is True and [x["line"] for x in d["entry_definitions"]] == [line]
        assert [x["line"] for x in d["entry_old_style_definitions"]] == [line]
        assert any("old (K&R) style" in n and "interface_failed" in n for n in d["notes"]), d["notes"]
    assert describe_folder(FIX / "ok")["entry_old_style_definitions"] == []


@needs_msvc
def test_a_def_symbol_that_no_source_defines_is_an_interface_failure(tmp_path):
    """The v1 example built with another entry against the v2 export file: LNK2001 on the .def is an interface problem
    whatever symbol it names (it gave build_failed when the symbol was not the entry)."""
    r = build_dut([ROOT / "dut" / "Core" / "Src" / "bms_protection.c"], [ROOT / "dut" / "Core" / "Inc"], tmp_path / "out",
                  entry="bms_protection_caller_step")
    assert r.status == "interface_failed" and r.reason_code == "DUT_INTERFACE", r.reason
    assert "LNK2001" in r.reason and "bms_dut_v2.def" in r.reason, r.reason


@needs_msvc
def test_a_failed_build_with_another_name_removes_the_old_dll(tmp_path):
    """Review of 2026-11-08 ('rename'): bad built as bms_dut_v2, then broken_hal built as team_bms into the same folder
    left the old bms_dut_v2.dll, which was then judged (23 FAIL). The previous record's DLL is deleted now, and a DLL
    whose folder record names another DLL is refused."""
    out = tmp_path / "team"
    assert build_dut(_src("bad"), _inc("bad"), out).ok
    second = build_dut(_src("broken_hal"), _inc("broken_hal"), out, name="team_bms")
    assert second.status == "build_failed"
    assert not (out / "bms_dut_v2.dll").exists() and not (out / "bms_dut_v2.lib").exists()
    assert any("bms_dut_v2.dll" in n and "deleted" in n for n in second.record["notes"]), second.record["notes"]
    ok, why = verify_build_record(out / "bms_dut_v2.dll")
    assert not ok and "team_bms.dll" in why, why
    # an old DLL that could not be deleted (e.g. copied back): the folder's record vouches for another DLL
    shutil.copy2(DEFAULT_DLL_V2 if DEFAULT_DLL_V2.exists() else _reference_dll_for_copy(tmp_path), out / "bms_dut_v2.dll")
    ok, why = verify_build_record(out / "bms_dut_v2.dll")
    assert not ok and "team_bms.dll" in why and "left over" in why, why
    with pytest.raises(DutLoadError) as e:
        DutDll(out / "bms_dut_v2.dll")
    assert e.value.reason_code == "DUT_RECORD_MISMATCH" and "team_bms.dll" in e.value.reason


def _reference_dll_for_copy(tmp_path: Path) -> Path:
    r = build_dut([ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"], [ROOT / "dut" / "interface"],
                  tmp_path / "example_v2")
    assert r.ok, r.reason
    return r.dll


@needs_msvc
def test_sources_changed_after_the_build_are_refused(tmp_path):
    """Review of 2026-11-08 ('stale_src'): an ok build whose source was later replaced by the bad variant was judged as
    ok (167 PASS) although Tier B compiles the current source. The record's sources and opened headers are re-hashed."""
    team = tmp_path / "team"
    shutil.copytree(FIX / "ok", team)
    src, inc = team / "Core" / "Src" / "team_bms_protect.c", team / "Core" / "Inc"
    r = build_dut([src], [inc], tmp_path / "out")
    assert r.ok and verify_build_record(r.dll)[0]
    assert DutDll(r.dll).record_status == "ok"
    src.write_bytes(_src("bad")[0].read_bytes())
    ok, why = verify_build_record(r.dll)
    assert not ok and "team_bms_protect.c changed after the build" in why and "rebuild" in why, why
    with pytest.raises(DutLoadError) as e:
        DutDll(r.dll)
    assert e.value.reason_code == "DUT_RECORD_MISMATCH"
    changed, missing = db.stale_build_inputs(r.record)
    assert changed == [src.as_posix()] and missing == []
    # a header the compiler opened counts too
    src.write_bytes(_src("ok")[0].read_bytes())
    assert verify_build_record(r.dll)[0]
    header = inc / "bms_dut_v2.h"
    header.write_text(header.read_text(encoding="utf-8") + "\n/* edited after the build */\n", encoding="utf-8")
    ok, why = verify_build_record(r.dll)
    assert not ok and "bms_dut_v2.h" in why, why


def test_verify_of_a_folder_whose_last_build_failed_quotes_its_record(tmp_path, capsys):
    out = tmp_path / "out"
    out.mkdir()
    (out / "build_record.json").write_text(json.dumps({
        "status": "build_failed", "name": "bms_dut_v2", "entry": "bms_dut_step_v2", "dll": None,
        "reason": "build failed: team_bms_protect.c(7): fatal error C1083: cannot open include file 'stm32f4xx_hal.h'"}),
        encoding="utf-8")
    ok, why = verify_build_record(out / "bms_dut_v2.dll")
    assert not ok and "the last build in this folder ended with build_failed" in why and "C1083" in why, why
    assert db.main(["verify", str(out / "bms_dut_v2.dll")]) == 3
    assert "ended with build_failed" in capsys.readouterr().out


def test_bad_output_paths_and_unchecked_v2_builds_are_usage_errors(tmp_path, capsys):
    a_file = tmp_path / "a_file.txt"
    a_file.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="not a folder"):
        build_dut(_src("ok"), _inc("ok"), a_file)
    assert a_file.read_text(encoding="utf-8") == "x"
    assert db.main(["build", "--source", str(_src("ok")[0]), "--out", str(a_file)]) == 2
    with pytest.raises(ValueError, match="interface header"):
        build_dut(_src("sigmismatch"), _inc("sigmismatch"), tmp_path / "noih", interface_header=None)
    assert db.main(["build", "--source", str(_src("sigmismatch")[0]), "--include", str(_inc("sigmismatch")[0]),
                    "--out", str(tmp_path / "noih"), "--interface-header", "none"]) == 2
    assert not (tmp_path / "noih").exists(), "a refused build touches nothing"
    assert capsys.readouterr().out.count("ERROR:") == 2


# ------------------------------------------------------------------------------------------- inputs and toolchain
def test_missing_source_is_reported_with_its_own_reason_code(tmp_path):
    r = build_dut([tmp_path / "team_bms_protekt.c"], [tmp_path], tmp_path / "out")
    assert r.status == "build_failed" and r.reason_code == "DUT_MISSING_SOURCE" and r.dll is None
    rec = json.loads(r.record_path.read_text(encoding="utf-8"))
    assert rec["status"] == "build_failed" and rec["reason_code"] == "DUT_MISSING_SOURCE"
    assert rec["sources"] == [{"path": (tmp_path / "team_bms_protekt.c").as_posix(), "sha256": None}]
    assert build_dut([], [], tmp_path / "none").reason_code == "DUT_MISSING_SOURCE"


def test_toolchain_missing_writes_a_record_and_removes_the_old_dll(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (out / "bms_dut_v2.dll").write_bytes(b"MZ old build")
    (out / "build_record.json").write_text(json.dumps({"status": "ok", "name": "bms_dut_v2"}), encoding="utf-8")
    monkeypatch.setattr(db, "find_vcvars", lambda: (None, "test: no Visual Studio"))
    r = build_dut(_src("ok"), _inc("ok"), out)
    assert r.status == "toolchain_missing" and r.dll is None and r.reason_code == "DUT_BUILD_FAILED"
    assert "MSVC x64 C compiler not found: test: no Visual Studio" in r.reason and db.ENV_VCVARS in r.reason
    assert not (out / "bms_dut_v2.dll").exists()
    assert json.loads((out / "build_record.json").read_text(encoding="utf-8"))["status"] == "toolchain_missing"


def test_platform_flags_cannot_be_overridden(tmp_path):
    for bad in ("/WX-", "/W0", "/TP", "/FIother.h", "/link", "/c"):
        with pytest.raises(ValueError):
            build_dut(_src("ok"), _inc("ok"), tmp_path / "out", flags=f"/O2 {bad}")
    with pytest.raises(ValueError):
        build_dut(_src("ok"), _inc("ok"), tmp_path / "out", name="..\\escape")


# ------------------------------------------------------------------------------------------- describe_folder
def test_describe_folder_finds_the_entry_definition():
    d = describe_folder(FIX / "ok")
    assert d["entry_defined"] is True and d["entry"] == "bms_dut_step_v2"
    assert d["sources"] == [(FIX / "ok" / "Core" / "Src" / "team_bms_protect.c").as_posix()]
    assert d["include_dirs"] == [(FIX / "ok" / "Core" / "Inc").as_posix()]
    assert d["descriptor"] == {k: d[k] for k in ("name", "entry", "sources", "include_dirs")}
    assert {f["kind"] for f in d["files"]} == {"source", "header"} and all(len(f["sha256"]) == 64 for f in d["files"])
    assert [x["line"] for x in d["entry_definitions"]] == [118]


def test_describe_folder_ignores_comment_only_entries():
    d = describe_folder(FIX / "broken_noentry")
    assert d["entry_defined"] is False and d["entry_definitions"] == []
    assert [Path(x["path"]).name for x in d["entry_declarations"]] == ["bms_dut_v2.h"]   # a prototype is no definition
    assert any(Path(x["path"]).name == "team_bms_protect.c" for x in d["entry_mentions"])  # the comment
    assert [Path(p).name for p in d["ignored"]] == ["team_bms.def"]                         # not a .c or .h file
    assert any("not defined" in n for n in d["notes"])
    assert describe_folder(FIX / "broken_hal")["host_hints"][0]["include"] == "stm32f4xx_hal.h"


def test_describe_folder_on_comments_strings_and_dead_code(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "README.txt").write_text("bms_dut_step_v2(...) { }", encoding="utf-8")
    (tmp_path / "build.o").write_bytes(b"\0")
    c = tmp_path / "src" / "team.c"
    c.write_text(
        '#include "bms_dut_v2.h"\n'
        "// int bms_dut_step_v2(float a) { return 0; }\n"
        "/* int bms_dut_step_v2(float a)\n   { return 0; } */\n"
        'static const char *k = "int bms_dut_step_v2(void) {";\n'
        "#if 0\nint bms_dut_step_v2(float a) { return 0; }\n#endif\n"
        "#define CALL bms_dut_step_v2(0)\n"
        "int team_step(void)\n{\n    return bms_dut_step_v2(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0);\n}\n",
        encoding="utf-8")
    d = describe_folder(tmp_path)
    assert d["entry_defined"] is False, d["entry_definitions"]
    assert sorted(Path(p).name for p in d["ignored"]) == ["README.txt", "build.o"]
    c.write_text(c.read_text(encoding="utf-8") + "\n__declspec(dllexport) int bms_dut_step_v2(float a, float b,\n"
                 "    float c, float d, const float *t, const uint32_t *dl, const uint32_t *ci, const int32_t *ti,\n"
                 "    uint32_t *co, int32_t *to, int32_t *ce, int32_t *de, uint32_t *fm)\n{\n    return 0;\n}\n",
                 encoding="utf-8")
    d = describe_folder(tmp_path)
    assert d["entry_defined"] is True and [x["line"] for x in d["entry_definitions"]] == [15]


def test_describe_folder_rejects_a_missing_folder(tmp_path):
    with pytest.raises(FileNotFoundError):
        describe_folder(tmp_path / "nope")


# ------------------------------------------------------------------------------------------- sources saved as UTF-8
KOREAN_COMMENT = "/* 보호 로직: a comment in Korean */\n"       # the words for "protection logic"


def test_flags_for_sources_saved_as_utf8(tmp_path):
    """Files saved as UTF-8 with a character outside ASCII need /utf-8 on a Windows with another code page (C4819 under
    the platform flags otherwise). The flags are chosen for a set of files: /utf-8 when one of them has such a character
    and all of them are UTF-8; the builder's defaults (None) for ASCII files, for a set with a file in another encoding
    and for a file that cannot be read."""
    ascii_c, utf8_c, utf8_h = tmp_path / "plain.c", tmp_path / "korean.c", tmp_path / "korean.h"
    bom_c, cp949_c = tmp_path / "bom.c", tmp_path / "cp949.c"
    ascii_c.write_bytes(b"int plain(void) { return 0; }\n")
    utf8_c.write_bytes(KOREAN_COMMENT.encode("utf-8") + b"int korean(void) { return 0; }\n")
    utf8_h.write_bytes(KOREAN_COMMENT.encode("utf-8"))
    bom_c.write_bytes(b"\xef\xbb\xbfint with_mark(void) { return 0; }\n")
    cp949_c.write_bytes(KOREAN_COMMENT.encode("cp949") + b"int legacy(void) { return 0; }\n")
    with_utf8 = [*db.DEFAULT_OPT_FLAGS, "/utf-8"]
    assert db.utf8_source_flags([]) is None and db.utf8_source_flags([ascii_c]) is None
    assert db.utf8_source_flags([ascii_c, utf8_c]) == with_utf8 and db.utf8_source_flags([str(utf8_h)]) == with_utf8
    assert db.utf8_source_flags([bom_c, ascii_c]) == with_utf8                  # a byte order mark is such a character too
    assert db.utf8_source_flags([cp949_c]) is None and db.utf8_source_flags([utf8_c, cp949_c, ascii_c]) is None
    assert db.utf8_source_flags([utf8_c, tmp_path / "missing.c"]) is None
    assert db.utf8_source_flags(iter([ascii_c, utf8_c])) == with_utf8          # any iterable of paths
    # the fixtures of the repository are ASCII: their builds keep the default flags
    assert db.utf8_source_flags([f["path"] for f in describe_folder(FIX / "ok")["files"]]) is None


@pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
def test_a_utf8_source_builds_with_the_flags_chosen_for_it(tmp_path):
    fw = tmp_path / "fw"
    shutil.copytree(FIX / "ok", fw)
    src = fw / "Core" / "Src" / "team_bms_protect.c"
    src.write_bytes(KOREAN_COMMENT.encode("utf-8") + src.read_bytes())
    d = describe_folder(fw)
    flags = db.utf8_source_flags([f["path"] for f in d["files"]])
    assert flags == [*db.DEFAULT_OPT_FLAGS, "/utf-8"]
    r = build_dut(d["sources"], d["include_dirs"], tmp_path / "out", flags=flags)
    assert r.ok, (r.reason, r.log_tail)
    assert "/utf-8" in r.record["flags"] and verify_build_record(r.dll)[0]


# ------------------------------------------------------------------------------------------- diagnostics in English
def test_localized_diagnostics_become_one_english_line():
    korean = [
        r"C:\t\team_bms_protect.c(7): fatal error C1083: 포함 파일을 열 수 없습니다. 'stm32f4xx_hal.h': No such file or directory",
        r"C:\t\team_bms_protect.c(118): error C2220: 다음 경고는 오류로 처리됩니다.",
        r"C:\t\team_bms_protect.c(118): warning C4028: 정식 매개 변수 1이(가) 선언과 다릅니다.",
        "bms_dut_v2.def : error LNK2001: 확인할 수 없는 외부 기호 bms_dut_step_v2",
    ]
    diags = db.parse_diagnostics("\n".join(korean))
    assert [d.code for d in diags] == ["C1083", "C2220", "C4028", "LNK2001"]
    lines = [db.english_diagnostic(d) for d in diags]
    assert lines[0] == "team_bms_protect.c(7): fatal error C1083: cannot open include file 'stm32f4xx_hal.h'"
    assert lines[2] == "team_bms_protect.c(118): warning C4028 (treated as error): formal parameter 1 different from declaration"
    assert lines[3] == "bms_dut_v2.def: error LNK2001: unresolved external symbol bms_dut_step_v2"
    assert db._first_problem(diags[1:3]).code == "C4028"
    assert not any(_has_hangul(x) for x in lines)


def test_include_guard_and_modified_copies(tmp_path):
    iface = db.DEFAULT_INTERFACE_HEADER
    assert db.include_guard(iface.read_text(encoding="utf-8")) == "BMS_DUT_V2_H"
    same = tmp_path / "same.h"
    same.write_text(iface.read_text(encoding="utf-8").replace("\n", "\r\n") + "/* trailing comment */\n", encoding="utf-8")
    other_guard = tmp_path / "team_cfg.h"
    other_guard.write_text("#ifndef TEAM_CFG_H\n#define TEAM_CFG_H\n#define BMS_DUT_V2_COV 7U\n#endif\n", encoding="utf-8")
    changed = tmp_path / "changed.h"
    changed.write_text(iface.read_text(encoding="utf-8").replace("(200.0f)", "(150.0f)"), encoding="utf-8")
    assert db.modified_interface_copies(iface, [iface, same, other_guard, changed]) == [changed]


# ------------------------------------------------------------------------------------------- command line and script
@needs_msvc
def test_cli_exit_codes(tmp_path, capsys):
    assert db.main(["build", "--source", str(_src("broken_hal")[0]), "--include", str(_inc("broken_hal")[0]),
                    "--out", str(tmp_path / "hal")]) == 3
    assert db.main(["build", "--source", str(_src("ok")[0]), "--include", str(_inc("ok")[0]),
                    "--out", str(tmp_path / "ok")]) == 0
    assert db.main(["verify", str(tmp_path / "ok" / "bms_dut_v2.dll")]) == 0
    assert db.main(["verify", str(tmp_path / "hal" / "bms_dut_v2.dll")]) == 3
    assert db.main(["describe", str(FIX / "ok")]) == 0
    assert db.main(["build", "--source", str(_src("ok")[0]), "--out", str(tmp_path / "x"), "--flags", "/WX-"]) == 2
    out = capsys.readouterr().out
    assert "[build_failed]" in out and "[ok]" in out


@needs_msvc
@pytest.mark.skipif(shutil.which("powershell") is None, reason="Windows PowerShell not available")
def test_build_script_named_target_uses_the_same_rules(tmp_path, built):
    script = ROOT / "tools" / "build_dut_dll.ps1"
    env = {**os.environ, "BMS_PYTHON": sys.executable}
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Targets", "v2",
                        "-OutRoot", str(tmp_path)], capture_output=True, text=True, errors="replace", env=env, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr
    rec = json.loads((tmp_path / "dut_v2" / "build_record.json").read_text(encoding="utf-8"))
    assert rec["status"] == "ok" and rec["entry"] == "bms_dut_step_v2" and "/FI" in rec["flags"]
    assert rec["dll"]["sha256"] == built["ok"].record["dll"]["sha256"], "example and renamed team copy: same bytes"
    bad = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Targets", "nope",
                          "-OutRoot", str(tmp_path)], capture_output=True, text=True, errors="replace", env=env, timeout=120)
    assert bad.returncode == 2
