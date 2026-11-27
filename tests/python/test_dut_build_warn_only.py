"""The firmware's own files of an adapter build are compiled as they are (bms_core/dut_build.py, ``warn_only``).

Firmware written for an MCU compiler does not pass /W4 /WX, and it is under test as it is: nobody edits it. In the
build of firmware with a drafted adapter the warnings of the firmware's own files are therefore counted and do not
stop the build (decision of the lead, 2026-11-24). Everything else keeps the platform rule: the drafted files and
the platform part, a warning in a drafted header that a firmware file includes, the signature check of the entry,
and every build that names no such folder.

The C files are made up for these tests. The builds need MSVC; the clang tests need the clang of llvm-mingw.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from bms_core import tier_b

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "team_fw"
HAVE_MSVC = db.find_vcvars()[0] is not None
HAVE_CLANG = dbc.find_clang() is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
needs_clang = pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")

FW_HEADER = """\
#ifndef FW_LOGIC_H
#define FW_LOGIC_H

int fw_count(int n);

#endif
"""
# what an MCU compiler lets pass: a comparison of a signed with an unsigned value (MSVC C4018, clang -Wsign-compare)
FW_WARNS = """\
#include "fw_logic.h"

int fw_count(int n)
{
    unsigned int limit = 10U;

    return (n < limit) ? 1 : 0;
}
"""
FW_CLEAN = """\
#include "fw_logic.h"

int fw_count(int n)
{
    return (n < 10) ? 1 : 0;
}
"""
# a call of a function that no header declares: the compiler guesses its declaration (MSVC C4013)
FW_GUESSED = """\
#include "fw_logic.h"

int fw_count(int n)
{
    return (board_read(n) < 5) ? 1 : 0;
}
"""
# the firmware includes a vendor header, which is a stand-in of the adapter here
FW_VENDOR = """\
#include "vendor_hal.h"
#include "fw_logic.h"

int fw_count(int n)
{
    return (hal_half(n) < 5) ? 1 : 0;
}
"""
VENDOR_STAND_IN = """\
#ifndef VENDOR_HAL_H
#define VENDOR_HAL_H

static int hal_half(int n)
{
    unsigned int limit = 10U;

    return (n < limit) ? (n / 2) : 0;
}

#endif
"""
ENTRY = """\
#include "bms_dut_v2.h"
#include "fw_logic.h"

int board_read(int n)
{
    return n;
}

int bms_dut_step_v2(float max_group_voltage_v, float min_group_voltage_v, float pack_current_a, float temperature_c,
                    const float thresholds[BMS_DUT_V2_THRESHOLDS], const uint32_t delays[BMS_DUT_V2_THRESHOLDS],
                    const uint32_t count_in[BMS_DUT_V2_CHANNELS], const int32_t tripped_in[BMS_DUT_V2_CHANNELS],
                    uint32_t count_out[BMS_DUT_V2_CHANNELS], int32_t tripped_out[BMS_DUT_V2_CHANNELS],
                    int32_t *charge_enable_out, int32_t *discharge_enable_out, uint32_t *fault_mask_out)
{
    uint32_t i;

    (void)min_group_voltage_v;
    (void)pack_current_a;
    (void)temperature_c;
    (void)thresholds;
    (void)delays;
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        count_out[i] = count_in[i];
        tripped_out[i] = tripped_in[i];
    }
    *charge_enable_out = fw_count((int)max_group_voltage_v);
    *discharge_enable_out = 1;
    *fault_mask_out = 0UL;
    return 0;
}
"""
# the same entry with a comparison that warns: a drafted file keeps warnings as errors
ENTRY_WARNS = ENTRY.replace("    *discharge_enable_out = 1;\n",
                            "    *discharge_enable_out = (fw_count(0) < (unsigned int)delays[0]) ? 1 : 0;\n")


def _tree(tmp_path: Path, firmware: str, entry: str = ENTRY, stand_in: str = "") -> tuple:
    """A firmware folder and, next to it, the folder of an adapter: (firmware folder, sources, include folders)."""
    fw, ad = tmp_path / "fw", tmp_path / "ad"
    fw.mkdir(parents=True)
    ad.mkdir(parents=True)
    (fw / "fw_logic.h").write_text(FW_HEADER, encoding="ascii", newline="\n")
    (fw / "fw_logic.c").write_text(firmware, encoding="ascii", newline="\n")
    (ad / "entry.c").write_text(entry, encoding="ascii", newline="\n")
    if stand_in:
        (ad / "vendor_hal.h").write_text(stand_in, encoding="ascii", newline="\n")
    return fw, [fw / "fw_logic.c", ad / "entry.c"], [fw, ad]


def _log(result) -> str:
    return (Path(result.record_path).parent / db.LOG_NAME).read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------------------- MSVC
@needs_msvc
def test_a_warning_of_a_firmware_file_is_counted_and_does_not_stop_the_build_of_an_adapter(tmp_path):
    fw, sources, includes = _tree(tmp_path, FW_WARNS)
    strict = db.build_dut(sources, includes, tmp_path / "strict")
    assert strict.status == "build_failed" and "fw_logic.c(7): warning C4018 (treated as error)" in strict.reason
    assert "warn_only" not in strict.record                    # no other build has the block
    built = db.build_dut(sources, includes, tmp_path / "out", warn_only=fw)
    assert built.ok, built.reason
    block = built.record["warn_only"]
    assert block["folder"] == fw.as_posix() and block["sources"] == [(fw / "fw_logic.c").as_posix()]
    assert block["warnings"] == 1 and block["by_code"] == {"C4018": 1} and block["read_first"] == {}
    assert block["by_file"] == [{"path": (fw / "fw_logic.c").as_posix(), "warnings": 1, "by_code": {"C4018": 1}}]
    # the flags of the record are those of every other source; the block names the flags of the firmware's own files
    assert "/W4 /WX /TC" in built.record["flags"] and "/WX" not in block["flags"] and "/W4 /TC" in block["flags"]
    lines = [ln for ln in _log(built).splitlines() if ln.startswith("$ ") and " /c " in ln and "/showIncludes" in ln]
    assert len(lines) == 2 and "/WX" not in lines[0] and "fw_logic.c" in lines[0]
    assert "/WX" in lines[1] and "entry.c" in lines[1]
    assert built.record["builder"]["version"] == db.BUILDER_VERSION == "1.6.0"
    note = db.warn_only_note(built.record)
    assert note.startswith("The firmware's own files gave 1 compiler warning (C4018 x1; fw_logic.c 1). In the build of an "
                           "adapter they are counted and do not stop the build")
    assert "The drafted files and the platform part were compiled with warnings as errors." in note
    assert "Read these" not in note
    assert db.warn_only_note(strict.record) is None and db.warn_only_note(None) is None


@needs_msvc
def test_firmware_without_a_warning_gives_the_same_dll_with_and_without_the_rule(tmp_path):
    """Leaving out /WX changes no code: the DLL of firmware that has no warning is the DLL of a build without the
    rule, byte for byte, and only the record says that the rule was asked for."""
    fw, sources, includes = _tree(tmp_path, FW_CLEAN)
    plain = db.build_dut(sources, includes, tmp_path / "plain")
    ruled = db.build_dut(sources, includes, tmp_path / "ruled", warn_only=fw)
    assert plain.ok and ruled.ok
    assert plain.record["dll"]["sha256"] == ruled.record["dll"]["sha256"]
    assert plain.dll.read_bytes() == ruled.dll.read_bytes()
    assert "warn_only" not in plain.record and ruled.record["warn_only"]["warnings"] == 0
    assert ruled.record["warn_only"]["by_file"] == [] and db.warn_only_note(ruled.record) is None
    assert plain.record["inputs_sha256"] != ruled.record["inputs_sha256"]      # which sources lose /WX is an input
    # a folder that holds none of the sources changes nothing but the record
    other = tmp_path / "elsewhere"
    other.mkdir()
    none = db.build_dut(sources, includes, tmp_path / "none", warn_only=other)
    assert none.ok and none.record["warn_only"]["sources"] == [] and none.record["dll"]["sha256"] == plain.record["dll"]["sha256"]


@needs_msvc
def test_a_drafted_file_and_a_drafted_header_keep_warnings_as_errors(tmp_path):
    fw, sources, includes = _tree(tmp_path / "a", FW_CLEAN, entry=ENTRY_WARNS)
    built = db.build_dut(sources, includes, tmp_path / "a" / "out", warn_only=fw)
    assert built.status == "build_failed" and "entry.c" in built.reason and "(treated as error)" in built.reason
    assert built.record["warn_only"]["warnings"] == 0          # the firmware's own file gave none
    # a stand-in header of the adapter that only a firmware file includes: its warning is no warning of the firmware
    fw, sources, includes = _tree(tmp_path / "b", FW_VENDOR, stand_in=VENDOR_STAND_IN)
    built = db.build_dut(sources, includes, tmp_path / "b" / "out", warn_only=fw)
    assert built.status == "build_failed", built.reason
    assert "vendor_hal.h(8): warning C4018 (treated as error)" in built.reason
    assert built.record["warn_only"]["warnings"] == 0 and built.record["dll"] is None


@needs_msvc
def test_a_guessed_declaration_is_counted_and_named_to_be_read_first(tmp_path):
    fw, sources, includes = _tree(tmp_path, FW_GUESSED)
    built = db.build_dut(sources, includes, tmp_path / "out", warn_only=fw)
    assert built.ok, built.reason
    block = built.record["warn_only"]
    assert block["by_code"] == {"C4013": 1} and block["read_first"] == {"C4013": 1}
    note = db.warn_only_note(built.record)
    assert "Read these in build.log before anything else: C4013 x1." in note
    assert "such a warning can change what the firmware does on the PC" in note
    assert "C4013" in db.WARNINGS_TO_READ_FIRST and "C4244" not in db.WARNINGS_TO_READ_FIRST


@needs_msvc
@pytest.mark.parametrize("fixture", ["sigmismatch", "sigmismatch_kr", "sigmismatch_pragma", "sigmismatch_kr_pragma"])
def test_the_signature_check_does_not_depend_on_which_file_defines_the_entry(tmp_path, fixture):
    """Firmware that defines the entry itself, with a signature that is not the contract's: the build is
    interface_failed with the rule as without it, for the same reason, whether a pragma hides the warning or not."""
    fw = tmp_path / "fw"
    shutil.copytree(FIX / fixture, fw)
    d = db.describe_folder(fw)
    strict = db.build_dut(d["sources"], d["include_dirs"], tmp_path / "strict")
    ruled = db.build_dut(d["sources"], d["include_dirs"], tmp_path / "ruled", warn_only=fw)
    assert strict.status == ruled.status == "interface_failed"
    assert strict.reason == ruled.reason and ruled.reason.startswith("interface check failed: ")
    assert ruled.record["dll"] is None and ruled.record["reason_code"] == "DUT_INTERFACE"


@needs_msvc
def test_only_a_folder_can_be_named_and_only_by_a_caller_in_python(tmp_path, capsys):
    fw, sources, includes = _tree(tmp_path, FW_WARNS)
    with pytest.raises(ValueError, match="warn_only names the folder of the firmware's own files"):
        db.build_dut(sources, includes, tmp_path / "out", warn_only=fw / "fw_logic.c")
    assert not (tmp_path / "out").exists()                      # refused before the output folder is touched
    # the command line of the builder has no word for the rule, and a flag that takes /WX back is refused as before
    code = db.main(["build", "--source", str(sources[0]), "--source", str(sources[1]), "--include", str(fw),
                    "--out", str(tmp_path / "cli")])
    assert code == 3 and "[build_failed]" in capsys.readouterr().out
    for flag in ("/WX-", "/w", "/wd4018", "/W3"):
        with pytest.raises(ValueError, match="is set by the platform build rules"):
            db.build_dut(sources, includes, tmp_path / "flags", flags=["/O2", flag])


# ------------------------------------------------------------------------------------------------------- clang
@needs_clang
def test_the_clang_builder_counts_the_warnings_of_the_firmware_files_too(tmp_path):
    fw, sources, includes = _tree(tmp_path, FW_WARNS)
    strict = dbc.build_dut_clang(sources, includes, tmp_path / "strict")
    assert strict.status == "build_failed" and "-Wsign-compare" in strict.reason and "warn_only" not in strict.record
    built = dbc.build_dut_clang(sources, includes, tmp_path / "out", warn_only=fw)
    assert built.ok, built.reason
    block = built.record["warn_only"]
    assert block["warnings"] == 1 and block["by_code"] == {"-Wsign-compare": 1}
    assert block["by_file"] == [{"path": (fw / "fw_logic.c").as_posix(), "warnings": 1, "by_code": {"-Wsign-compare": 1}}]
    assert "-Werror=sign-compare" in built.record["flags"] and "-Werror=" not in block["flags"]
    assert "-Wsign-compare" in block["flags"] and "-Wno-error=sign-compare" in block["flags"]
    assert built.record["builder"] == {"module": "bms_core.dut_build_clang", "version": "1.3.0", "platform_builder": "1.6.0"}
    assert "(-Wsign-compare x1; fw_logic.c 1)" in db.warn_only_note(built.record)
    # a drafted file keeps warnings as errors, and so does a drafted header that only a firmware file includes
    fw2, sources2, includes2 = _tree(tmp_path / "b", FW_CLEAN, entry=ENTRY_WARNS)
    assert dbc.build_dut_clang(sources2, includes2, tmp_path / "b" / "out", warn_only=fw2).status == "build_failed"
    fw3, sources3, includes3 = _tree(tmp_path / "c", FW_VENDOR, stand_in=VENDOR_STAND_IN)
    refused = dbc.build_dut_clang(sources3, includes3, tmp_path / "c" / "out", warn_only=fw3)
    assert refused.status == "build_failed" and "vendor_hal.h(8)" in refused.reason


@needs_clang
def test_clang_takes_what_msvc_takes_in_a_firmware_file_and_gives_the_same_bytes_without_a_warning(tmp_path):
    # a call of a function that no header declares is an error of clang by itself; MSVC without /WX only warns
    fw, sources, includes = _tree(tmp_path / "a", FW_GUESSED)
    assert dbc.build_dut_clang(sources, includes, tmp_path / "a" / "strict").status == "build_failed"
    built = dbc.build_dut_clang(sources, includes, tmp_path / "a" / "out", warn_only=fw)
    assert built.ok, built.reason
    assert built.record["warn_only"]["read_first"] == {"-Wimplicit-function-declaration": 1}
    assert "Read these in build.log before anything else: -Wimplicit-function-declaration x1." in db.warn_only_note(built.record)
    fw, sources, includes = _tree(tmp_path / "b", FW_CLEAN)
    plain = dbc.build_dut_clang(sources, includes, tmp_path / "b" / "plain")
    ruled = dbc.build_dut_clang(sources, includes, tmp_path / "b" / "ruled", warn_only=fw)
    assert plain.ok and ruled.ok and plain.dll.read_bytes() == ruled.dll.read_bytes()
    assert "warn_only" not in plain.record and ruled.record["warn_only"]["warnings"] == 0


@needs_clang
@pytest.mark.parametrize("fixture", ["sigmismatch", "sigmismatch_kr", "sigmismatch_pragma", "sigmismatch_kr_pragma"])
def test_the_signature_check_of_the_clang_builder_does_not_depend_on_the_rule_either(tmp_path, fixture):
    fw = tmp_path / "fw"
    shutil.copytree(FIX / fixture, fw)
    d = db.describe_folder(fw)
    strict = dbc.build_dut_clang(d["sources"], d["include_dirs"], tmp_path / "strict")
    ruled = dbc.build_dut_clang(d["sources"], d["include_dirs"], tmp_path / "ruled", warn_only=fw)
    assert strict.status == ruled.status == "interface_failed"
    assert strict.reason == ruled.reason and ruled.record["dll"] is None


# ------------------------------------------------------------------------------------------------------- the closed loop
def test_the_host_check_of_the_closed_loop_names_the_folder_only_when_it_is_given_one(tmp_path, monkeypatch):
    """The pre-flight hands the folder to the builder for firmware with a drafted adapter and nothing for any other
    DUT, so a stand-in for the builder that does not know the word keeps working."""
    seen = []

    def fake_build(sources, include_dirs, out_dir, **kw):
        seen.append(dict(kw))
        return SimpleNamespace(status="build_failed", reason="stopped by the test", record={}, log_tail="", dll=None)

    monkeypatch.setattr(tier_b, "_HOST_CHECKS", {})
    monkeypatch.setattr(db, "build_dut", fake_build)
    fw, sources, includes = _tree(tmp_path, FW_WARNS)
    tier_b.host_compile_check(sources, includes, "bms_dut_step_v2")
    tier_b.host_compile_check(sources, includes, "bms_dut_step_v2", warn_only=fw.as_posix())
    assert seen == [{"entry": "bms_dut_step_v2"}, {"entry": "bms_dut_step_v2", "warn_only": fw.as_posix()}]
    # sources that no adapter record vouches for get the rules of every other DUT
    assert tier_b.adapter_firmware_folder(sources) is None and tier_b.adapter_firmware_folder([]) is None
    desc = {"name": "made up", "entry": "bms_dut_step_v2", "sources": [str(s) for s in sources],
            "include_dirs": [str(i) for i in includes], "warn_only": fw.as_posix()}     # a descriptor cannot ask for it
    seen.clear()
    monkeypatch.setattr(tier_b, "_HOST_CHECKS", {})
    pf = tier_b.preflight_dut(desc)
    assert seen == [{"entry": "bms_dut_step_v2"}] and pf.problem is not None and pf.problem.reason_code == "DUT_BUILD_FAILED"


def test_the_python_engine_keeps_the_build_with_the_rule_apart(tmp_path):
    from bms_core.pyengine import adapter as py

    fw, sources, includes = _tree(tmp_path, FW_CLEAN)
    job = {"dut": {"entry": "bms_dut_step_v2", "sources": [str(s) for s in sources],
                   "include_dirs": [str(i) for i in includes]}}
    plain, ruled = py.dll_key(job, "msvc"), py.dll_key(job, "msvc", warn_only=fw.as_posix())
    assert plain != ruled and plain == py.dll_key(job, "msvc", None, False, None)
    assert json.dumps(job)                                      # the job itself carries no word of the rule
