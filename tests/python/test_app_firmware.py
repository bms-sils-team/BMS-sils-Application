"""Team firmware on page ② (gap G5), headless with Streamlit AppTest.

The capability check of 2026-11-03 found that the page offered only the two built-in DUTs and that its "entry found"
was a text search (a copy that does not compile and a copy whose entry name is only in a comment both showed
"entry found: yes"). These tests attach team sources from a folder and from a zip (only .c and .h are copied, unsafe zips
are refused), build them with bms_core.dut_build (MSVC; skipped when no compiler is installed), take the interface
status from the build result, and check what the run page then does: Tier A runs the team DLL, Tier B gets the team
descriptor (MATLAB is replaced by a recorder), and after a failed build every run is INCONCLUSIVE with a DUT_* reason,
never PASS. The variants are made here from the shipped v2 example, in a temporary folder."""

from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
EXAMPLE = ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"
INTERFACE = ROOT / "dut" / "interface" / "bms_dut_v2.h"
TEAM = "team firmware (your C sources and headers)"
SIGNATURE = "int bms_dut_step_v2(float max_group_voltage_v,"


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _team_folder(base: Path, variant: str = "ok") -> Path:
    """A team folder made from the v2 example: Core/Src/team_bms_protect.c plus files that must not be copied."""
    src = EXAMPLE.read_text(encoding="utf-8")
    assert src.count(SIGNATURE) == 1
    files: dict[str, str] = {}
    if variant == "broken_hal":                 # an MCU header the host does not have (C1083)
        src = '#include "stm32f4xx_hal.h"\n' + src
    elif variant == "noentry":                  # the entry name only in a comment
        src = src.replace(SIGNATURE, "/* wrapped by bms_dut_step_v2 in the platform build */\n"
                                     "int team_protect_step(float max_group_voltage_v,")
    elif variant == "sigmismatch":              # measurement input declared double, contract header not included
        hdr, n = re.subn(r"int\s+bms_dut_step_v2\s*\([^;]*\);", "", INTERFACE.read_text(encoding="utf-8").replace("BMS_DUT_V2_H", "TEAM_CFG_H"))
        assert n == 1
        files["Core/Inc/team_cfg.h"] = hdr
        src = src.replace('#include "bms_dut_v2.h"', '#include "team_cfg.h"')
        src = src.replace(SIGNATURE, "int bms_dut_step_v2(double max_group_voltage_v_d,")
        marker = "    ChannelConfig cfg[BMS_DUT_V2_CHANNELS];\n"
        assert src.count(marker) == 1
        src = src.replace(marker, "    float max_group_voltage_v = (float)max_group_voltage_v_d;\n" + marker)
    files["Core/Src/team_bms_protect.c"] = src
    files["README.md"] = "team notes\n"
    files["Debug/team_bms_protect.o"] = "not a source\n"
    files[".git/config"] = "[core]\n"
    root = base / f"team_{variant}"
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


def _zip(entries: dict) -> bytes:
    """entries: name -> bytes, or (bytes, external_attr)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            attr = None
            if isinstance(data, tuple):
                data, attr = data
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            if attr is not None:
                info.external_attr = attr
            zf.writestr(info, data)
    return buf.getvalue()


def _zip_folder(folder: Path) -> bytes:
    return _zip({p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()})


@pytest.fixture
def ui(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


def _firmware_page(selected=()) -> AppTest:
    from bms_core.scenarios import ScenarioSpec

    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.session_state["selected_specs"] = [ScenarioSpec.load(ROOT / "scenarios" / "examples" / f"{s}.yaml") for s in selected]
    at.run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    at.radio(key="dut_radio").set_value(TEAM).run()
    assert not at.exception, at.exception
    return at


def _button(at, prefix: str):
    return next(b for b in at.button if b.label.startswith(prefix))


def _attach_folder(at, folder: Path) -> AppTest:
    at.text_input(key="fw_folder").set_value(str(folder)).run()
    _button(at, "Copy the .c and .h files of this folder").click().run()
    assert not at.exception, at.exception
    return at


def _attach_zip(at, data: bytes, name: str = "team.zip") -> AppTest:
    if not hasattr(at, "file_uploader"):
        pytest.skip("this Streamlit's AppTest cannot drive st.file_uploader")
    at.radio(key="fw_kind").set_value("zip upload").run()
    at.file_uploader(key="fw_zip").set_value((name, data, "application/zip")).run()
    _button(at, "Copy the .c and .h files of this zip").click().run()
    assert not at.exception, at.exception
    return at


def _build(at) -> dict:
    _button(at, "Build for Tier A (MSVC)").click().run()
    assert not at.exception, at.exception
    return at.session_state["team_fw"]["build"]


@pytest.fixture(scope="module")
def msvc():
    from bms_core.dut_build import ToolchainMissing, get_toolchain

    try:
        return get_toolchain()
    except ToolchainMissing as e:
        pytest.skip(f"no MSVC toolchain: {e}")


# ----------------------------------------------------------------------------- intake (no compiler needed)
def test_folder_copy_takes_only_c_and_h_into_a_content_named_folder(tmp_path, ui):
    team = _team_folder(tmp_path, "sigmismatch")           # has a header too
    at = _attach_folder(_firmware_page(), team)
    fw = at.session_state["team_fw"]
    want = {"Core/Inc/team_cfg.h": (team / "Core/Inc/team_cfg.h").read_bytes(),
            "Core/Src/team_bms_protect.c": (team / "Core/Src/team_bms_protect.c").read_bytes()}
    assert [f["path"] for f in fw["files"]] == sorted(want)
    for f in fw["files"]:
        assert f["sha256"] == hashlib.sha256(want[f["path"]]).hexdigest() and f["size"] == len(want[f["path"]])
    shown = at.dataframe[0].value                            # the page's file list with the hashes
    assert list(shown["path"]) == sorted(want) and list(shown["sha256"]) == [hashlib.sha256(want[p]).hexdigest() for p in sorted(want)]
    content = hashlib.sha256("".join(f"{p}\t{hashlib.sha256(b).hexdigest()}\n" for p, b in sorted(want.items())).encode()).hexdigest()
    assert fw["content_sha256"] == content
    folder = ui / "fw" / content[:12]
    assert Path(fw["folder"]) == folder
    assert sorted(p.relative_to(folder / "src").as_posix() for p in (folder / "src").rglob("*") if p.is_file()) == sorted(want)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["content_sha256"] == content and manifest["origin"]["kind"] == "folder"
    skipped = {s["path"]: s["why"] for s in fw["skipped"]}
    assert skipped["README.md"] == "not a .c or .h file" and skipped["Debug/team_bms_protect.o"] == "not a .c or .h file"
    assert skipped[".git/"] == "hidden folder (not searched)"
    # the descriptor proposal of describe_folder, relative to the copy
    assert fw["proposal"]["sources"] == ["Core/Src/team_bms_protect.c"] and fw["proposal"]["include_dirs"] == ["Core/Inc"]
    assert fw["proposal"]["entry_defined"] is True
    assert "Copied 2 file(s)" in _texts(at.success)


def test_zip_copy_of_the_same_sources_gives_the_same_copy(tmp_path, ui):
    team = _team_folder(tmp_path, "ok")
    at = _attach_folder(_firmware_page(), team)
    by_folder = at.session_state["team_fw"]["content_sha256"]
    at = _attach_zip(_firmware_page(), _zip_folder(team))
    fw = at.session_state["team_fw"]
    assert fw["content_sha256"] == by_folder and fw["origin"]["kind"] == "zip" and fw["origin"]["name"] == "team.zip"
    assert {s["path"] for s in fw["skipped"]} >= {"README.md", "Debug/team_bms_protect.o", ".git/config"}
    assert [p.name for p in (ui / "fw").iterdir() if not p.name.startswith(".")] == [by_folder[:12]]


SYMLINK = (0o120777 << 16)
@pytest.mark.parametrize("entries, why", [
    ({"Core/Src/a.c": b"int x;", "../evil.c": b"int y;"}, "'..' in the path"),
    ({"Core/Src/a.c": b"int x;", "Core/../../evil.h": b""}, "'..' in the path"),
    ({"/abs/evil.c": b"int y;"}, "absolute path"),
    ({"C:/Windows/evil.c": b"int y;"}, "drive letter"),
    ({"D:evil.c": b"int y;"}, "drive letter"),
    ({"Core/Src/a.c": b"int x;", "Core/Src/link.c": (b"/etc/passwd", SYMLINK)}, "symbolic link"),
    ({"Core/Src/a.c": b"int x;", "Core/Src/A.C": b"int y;"}, "same name as"),
    ({"Core/Src/nul.c": b"int x;"}, "reserved Windows device name"),
])
def test_unsafe_zip_is_refused_as_a_whole(tmp_path, ui, entries, why):
    at = _attach_zip(_firmware_page(), _zip(entries))
    assert at.session_state["team_fw"] is None
    err = _texts(at.error)
    assert "Not copied: the zip was refused as a whole" in err and why in err, err
    assert not (ui / "fw").exists() or not [p for p in (ui / "fw").iterdir()]


@pytest.mark.parametrize("entries, why", [
    ({"Core/Src/big.c": b"\0" * (16 * 1024 * 1024 + 1)}, "more C sources and headers than the cap"),
    ({"README.md": b"x", "Core/Inc/only.h": b"#define X 1\n"}, "no .c source file found"),
    ({"notes.txt": b"x"}, "no .c source file found (no .c or .h file at all)"),
])
def test_zip_over_the_cap_or_without_sources_is_refused(tmp_path, ui, entries, why):
    at = _attach_zip(_firmware_page(), _zip(entries))
    assert at.session_state["team_fw"] is None
    assert why in _texts(at.error)


def _short_names_on(folder: Path) -> bool:
    """True when this volume gives a long file name an 8.3 short name too (the NTFS default on the system drive)."""
    folder.mkdir(parents=True, exist_ok=True)
    probe = folder / "SHORTNAME_PROBE.c"
    probe.write_bytes(b"")
    try:
        return (folder / "SHORTN~1.C").exists()
    finally:
        probe.unlink()


def test_zip_members_that_name_one_file_on_this_pc_refuse_the_copy(tmp_path, ui):
    """Review finding (2026-11-09): the clash check compared lower-case names only, so a zip holding PROTECTION_MAIN.c and
    PROTEC~1.C (its 8.3 short name on NTFS) was accepted: the manifest listed two files with two hashes, but the second
    member overwrote the first and the disk held one file. Every file is now created new, so such a zip is refused as a
    whole and nothing is stored; a volume without 8.3 names keeps two separate files, exactly as listed."""
    a, b = b"/* member A */\nint a(void) { return 1; }\n", b"/* member B */\nint b(void) { return 2; }\n"
    at = _attach_zip(_firmware_page(), _zip({"Core/Src/PROTECTION_MAIN.c": a, "Core/Src/PROTEC~1.C": b}))
    fw = at.session_state["team_fw"]
    if _short_names_on(tmp_path / "probe"):
        assert fw is None
        err = _texts(at.error)
        assert "Not copied: the copy was refused as a whole because 'Core/Src/PROTEC~1.C' names the same file on this PC" in err, err
        assert not (ui / "fw").exists() or not list((ui / "fw").iterdir())          # no copy and no incoming folder left
    else:
        src = Path(fw["src"])
        assert {f["path"]: f["sha256"] for f in fw["files"]} == {
            "Core/Src/PROTECTION_MAIN.c": hashlib.sha256(a).hexdigest(), "Core/Src/PROTEC~1.C": hashlib.sha256(b).hexdigest()}
        assert all(hashlib.sha256((src / f["path"]).read_bytes()).hexdigest() == f["sha256"] for f in fw["files"])


def test_not_a_zip_and_not_a_folder_are_refused(tmp_path, ui):
    at = _attach_zip(_firmware_page(), b"PK this is not a zip", name="broken.zip")
    assert "not a readable zip archive" in _texts(at.error) and at.session_state["team_fw"] is None
    at = _attach_folder(_firmware_page(), tmp_path / "does_not_exist")
    assert "not a folder" in _texts(at.error) and at.session_state["team_fw"] is None


def test_page_text_makes_no_false_claims(ui):
    """G6 on the page: it told teams to 'add a descriptor JSON like dut/dut_v2_example.json, and build it with the same
    script' and promised INCONCLUSIVE, which was not true. The text now describes the attach-and-build flow."""
    at = _firmware_page()
    text = _texts(at.info) + _texts(at.caption) + _texts(at.markdown)
    assert "build it with the same script" not in text and "add a descriptor JSON" not in text
    assert "INCONCLUSIVE" in _texts(at.info)
    at.radio(key="dut_radio").set_value("a shipped example (for a first try, and as a reference)").run()          # the examples stand behind one choice since 2026-11-24
    at.radio(key="dut_example").set_value("native v2 example (dut/examples/protection_v2)").run()
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert "entry `bms_dut_step_v2` found" not in labels and "Tier A DLL" in labels      # no text search any more


HOST_EXAMPLES = {
    "AFE IC + host MCU example (dut/examples/afe_host_i2c: a virtual TI BQ76952 over I2C, the host decides every "
    "protection and estimates the state of charge)": ("dut/dut_afe_host_i2c_example.json", "build/dut_afe_host_i2c"),
    "gauge IC + host MCU example (dut/examples/gauge_host_smbus: a virtual TI BQ41Z50 over SMBus, the gauge protects "
    "and reports the state of charge, the host adds its policy)": ("dut/dut_gauge_host_smbus_example.json",
                                                                   "build/dut_gauge_host_smbus"),
}


@pytest.mark.parametrize("label", list(HOST_EXAMPLES))
def test_page_2_offers_the_two_host_examples_with_their_descriptors(ui, label):
    """Requested on 2026-11-21 for the presentation: the AFE IC + host MCU and the gauge IC + host MCU example are
    chosen on page 2 like the native example. Their closed-loop runs take the example's descriptor, and their Tier A
    DLL is the one tools/build_dut_dll.ps1 writes (the button on the page runs it)."""
    at = _firmware_page()
    at.radio(key="dut_radio").set_value("a shipped example (for a first try, and as a reference)").run()          # the examples stand behind one choice since 2026-11-24
    assert label in at.radio(key="dut_example").options
    at.radio(key="dut_example").set_value(label).run()
    assert not at.exception, at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["sources present"] == "yes"
    desc, build = HOST_EXAMPLES[label]
    assert at.session_state["dut_choice"] == label
    text = _texts(at.caption) + _texts(at.info) + _texts(at.warning) + _texts(at.markdown)
    assert "Build the built-in DUT DLLs" in "".join(b.label for b in at.button) or "build" in text.lower()
    dll = ROOT / build / "bms_dut_v2.dll"
    assert metrics["Tier A DLL"] == ("judged" if dll.is_file() else metrics["Tier A DLL"])
    steps = "This firmware reads its inputs in steps of 1 mV (voltages), 10 mA (current), 0.1 degC (temperature)"
    assert (steps in _texts(at.caption)) == ("afe_host_i2c" in desc)     # the measurement resolution of its descriptor
    assert json.loads((ROOT / desc).read_text(encoding="utf-8"))["entry"] == "bms_dut_step_v2"


# ----------------------------------------------------------------------------- builds (MSVC)
def test_correct_team_copy_builds_and_tier_a_runs_its_dll(tmp_path, ui, msvc):
    at = _attach_folder(_firmware_page(), _team_folder(tmp_path, "ok"))
    b = _build(at)
    assert b["status"] == "ok", b["reason"]
    dll = Path(b["dll"])
    assert dll.is_file() and dll.parent.parent.parent == Path(at.session_state["team_fw"]["folder"])
    rec = json.loads((dll.parent / "build_record.json").read_text(encoding="utf-8"))
    assert rec["status"] == "ok" and rec["dll"]["sha256"] == hashlib.sha256(dll.read_bytes()).hexdigest()
    assert "Build ok" in _texts(at.success)
    rows = at.table[0].value
    assert list(rows["result"]) == ["passed", "passed"]
    assert json.loads((dll.parent / "descriptor.json").read_text(encoding="utf-8"))["sources"] == b["descriptor"]["sources"]

    at.sidebar.radio[0].set_value("④ Scenarios").run()
    _button(at, "Generate from the requirement set").click().run()
    assert not at.exception
    n = len(at.session_state["selected_specs"])
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert f"Tier A loads {dll.relative_to(ROOT).as_posix() if dll.is_relative_to(ROOT) else dll}" in _texts(at.caption)
    _button(at, "Run Tier A selection").click().run()
    assert not at.exception, at.exception
    last = at.session_state["suite_results"][-1]
    suite = json.loads(Path(last["path"]).read_text(encoding="utf-8"))
    assert Path(suite["dut_dll"]) == dll and suite["dut_dll_sha256"] == rec["dll"]["sha256"]
    assert sum(last["counts"].values()) == n and "FAIL" not in last["counts"] and last["counts"].get("PASS", 0) > 0
    assert not suite.get("dut_problem")


def test_a_copy_saved_as_utf8_builds_with_utf8_flags_and_names_them(tmp_path, ui, msvc):
    """Sources saved as UTF-8 with a comment in Korean gave C4819 under the platform flags on a Windows with code page
    949: the copy did not build although its code was correct. The page chooses /utf-8 for such a copy: the descriptor
    names the flags, the build uses them, and the Tier B descriptor next to the DLL carries them (the pre-flight of the
    closed loop builds with them). An ASCII copy keeps the builder's defaults."""
    team = _team_folder(tmp_path, "ok")
    src = team / "Core" / "Src" / "team_bms_protect.c"
    src.write_bytes("/* 보호 로직: a comment saved as UTF-8 */\n".encode("utf-8") + src.read_bytes())
    at = _attach_folder(_firmware_page(), team)
    flags = ["/O2", "/fp:precise", "/utf-8"]
    assert at.session_state["team_fw"]["source_flags"] == flags
    assert "uses the compiler flags `/O2 /fp:precise /utf-8`" in _texts(at.caption)
    b = _build(at)
    assert b["status"] == "ok", b["reason"]
    assert b["descriptor"]["flags"] == flags
    dll = Path(b["dll"])
    rec = json.loads((dll.parent / "build_record.json").read_text(encoding="utf-8"))
    assert "/utf-8" in rec["flags"] and "/W4" in rec["flags"]
    assert json.loads((dll.parent / "descriptor.json").read_text(encoding="utf-8"))["flags"] == flags

    at = _attach_folder(_firmware_page(), _team_folder(tmp_path / "plain", "ok"))
    assert at.session_state["team_fw"]["source_flags"] is None
    assert "uses the compiler flags" not in _texts(at.caption)
    assert "flags" not in _build(at)["descriptor"]


@pytest.mark.parametrize("variant, status, code, why, title", [
    ("broken_hal", "build_failed", "DUT_BUILD_FAILED", "stm32f4xx_hal.h", "Build failed"),
    ("noentry", "interface_failed", "DUT_INTERFACE", "bms_dut_step_v2", "Interface check failed"),
    ("sigmismatch", "interface_failed", "DUT_INTERFACE", "bms_dut_v2.h", "Interface check failed"),
])
def test_failed_build_makes_every_run_inconclusive(tmp_path, ui, msvc, variant, status, code, why, title):
    """K2: broken_hal and broken_noentry showed 'sources present: yes, entry found: yes' and a wrong signature ran as
    170 logic FAILs. Now the build result is the interface status, and every run of such a DUT is INCONCLUSIVE.
    Review finding (2026-11-08): the messages said the status twice ('Build result build_failed: build failed: ...') and
    the compiler output, MSVC's own text (Korean on the demo laptop), opened by itself under the English reason."""
    at = _attach_folder(_firmware_page(["SCN-COV-CL-301"]), _team_folder(tmp_path, variant))
    if variant == "noentry":
        assert at.session_state["team_fw"]["proposal"]["entry_defined"] is False
        assert "`bms_dut_step_v2` is NOT defined" in _texts(at.caption)
    b = _build(at)
    assert b["status"] == status and b["reason_code"] == code and why in b["reason"], b["reason"]
    assert b["dll"] is None and not (Path(b["build_dir"]) / "bms_dut_v2.dll").exists()
    err = _texts(at.error)
    assert f"Runs of this firmware are INCONCLUSIVE ({code}), never PASS or FAIL" in err
    reason = b["reason"].split(":", 1)[1].strip()                      # the builder's reason without its leading status
    assert f"{title}: {reason}" in err, err
    assert "Build result" not in err and "failed: build failed" not in err and "failed: interface check failed" not in err
    assert "failed" in list(at.table[0].value["result"])
    assert b["log_tail"] and b["log_tail"] in [c.value for c in at.code]          # the compiler's own output is shown
    output = [e for e in at.expander if e.label.startswith("Compiler and linker output")]
    assert len(output) == 1 and not output[0].proto.expanded                       # folded under the English reason
    assert json.loads(Path(b["record_path"]).read_text(encoding="utf-8"))["status"] == status

    at.sidebar.radio[0].set_value("④ Scenarios").run()
    _button(at, "Generate from the requirement set").click().run()
    at.sidebar.radio[0].set_value("⑤ Run").run()
    err = _texts(at.error)
    assert f"Every run of this firmware is INCONCLUSIVE ({code}), never PASS or FAIL" in err
    assert f"{title.lower()}: {reason}" in err and "its build ended with" not in err, err
    assert next(b for b in at.button if b.label == "Start").disabled
    run_a = next(b for b in at.button if b.label == "Run Tier A selection")
    assert not run_a.disabled
    run_a.click().run()
    assert not at.exception, at.exception
    last = at.session_state["suite_results"][-1]
    assert set(last["counts"]) == {"INCONCLUSIVE"}
    assert all(r["verdict"] == "INCONCLUSIVE" and code in r["reasons"] for r in last["rows"] if r["id"] != "SCN-COV-CL-301")
    suite = json.loads(Path(last["path"]).read_text(encoding="utf-8"))
    assert suite["dut_problem"]["reason_code"] == code


def test_tier_b_runs_get_the_team_descriptor(tmp_path, ui, msvc, monkeypatch):
    """After a successful build the closed-loop jobs carry the team sources (copied under runs/ui/fw) and the
    platform's interface folder, the include path the Tier A build used; MATLAB is replaced by a recorder."""
    import bms_core.run_ids
    import bms_core.tier_b

    calls: list[dict] = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        calls.append({"spec": spec, "dut_desc": dut_desc})
        return {"engine": {"engine_status": "ok"}, "results": {"verdict": "PASS", "checks": []}}

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", lambda root: Path(str(tmp_path / "runs" / f"RUN-{len(calls)}")))
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists
    at = _attach_folder(_firmware_page(["SCN-COV-CL-301", "SCN-COV-TIM-INTERRUPT-01"]), _team_folder(tmp_path, "ok"))
    b = _build(at)
    assert b["status"] == "ok", b["reason"]
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert not next(x for x in at.button if x.label == "Run Tier A selection").disabled
    queue = next(x for x in at.button if x.label == "Start")
    assert not queue.disabled
    queue.click().run()
    deadline = time.time() + 60
    while not calls and time.time() < deadline:
        time.sleep(0.1)
    assert len(calls) == 1
    desc = calls[0]["dut_desc"]
    src = Path(at.session_state["team_fw"]["src"])
    assert desc == b["descriptor"] and desc["entry"] == "bms_dut_step_v2"
    assert [ROOT / s for s in desc["sources"]] == [src / "Core" / "Src" / "team_bms_protect.c"] or \
        [Path(s) for s in desc["sources"]] == [src / "Core" / "Src" / "team_bms_protect.c"]
    assert desc["include_dirs"][-1] == "dut/interface"

    # a copy edited after it was made no longer holds the content it is named after: no run of either tier
    team_c = src / "Core" / "Src" / "team_bms_protect.c"
    team_c.write_text(team_c.read_text(encoding="utf-8") + "\n/* edited in place */\n", encoding="utf-8")
    back = [b for b in at.button if b.label == "← Run settings"]       # Start opens the live view of page ⑤ (2026-12-03)
    if back:
        back[0].click().run()
    at.run()
    assert "changed: Core/Src/team_bms_protect.c since it was made (DUT_RECORD_MISMATCH)" in _texts(at.warning)
    assert next(x for x in at.button if x.label == "Start").disabled
    assert next(x for x in at.button if x.label == "Run Tier A selection").disabled


def test_toolchain_missing_is_shown_from_the_build_result(tmp_path, ui, monkeypatch):
    """Without MSVC the builder says toolchain_missing; the page shows that result (not a text search) and the run page
    says that runs of this firmware are INCONCLUSIVE (DUT_BUILD_FAILED)."""
    import bms_core.dut_build as dut_build

    def fake_build_dut(sources, include_dirs, out_dir, **kw):
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        rec = {"status": "toolchain_missing", "reason": "MSVC x64 C compiler not found: test", "reason_code": "DUT_BUILD_FAILED",
               "dll": None}
        (out / "build_record.json").write_text(json.dumps(rec), encoding="utf-8")
        return dut_build.BuildResult(status="toolchain_missing", dll=None, record_path=out / "build_record.json", record=rec,
                                     log_tail="", reason=rec["reason"])

    monkeypatch.setattr(dut_build, "build_dut", fake_build_dut)
    at = _attach_folder(_firmware_page(["SCN-COV-CL-301"]), _team_folder(tmp_path, "ok"))
    b = _build(at)
    assert b["status"] == "toolchain_missing" and b["reason_code"] == "DUT_BUILD_FAILED"
    assert list(at.table[0].value["result"]) == ["not run: MSVC was not found", "not reached"]
    # review finding (2026-11-08): the advice was 'fix the sources and build again', but nothing was compiled
    err = _texts(at.error)
    assert "No C compiler found: MSVC x64 C compiler not found: test" in err
    assert "install Visual Studio 2022 Build Tools" in err and "BMS_VCVARS64" in err and "fix the sources" not in err
    at.sidebar.radio[0].set_value("⑤ Run").run()
    err = _texts(at.error)
    assert "Every run of this firmware is INCONCLUSIVE (DUT_BUILD_FAILED), never PASS or FAIL" in err
    # and the closed loop waits for the reason it really waits for: only the host build checks the entry signature
    assert "only this host build checks the entry signature" in err and "would compile the same sources" not in err
    assert next(x for x in at.button if x.label == "Start").disabled


def test_page_names_the_copy_it_builds_and_says_when_the_folder_changed(tmp_path, ui, monkeypatch):
    """Review finding (2026-11-08): the proposal showed the name 'src' (the copy's folder) next to the descriptor the build
    uses, and nothing told a teammate who edited the original sources and clicked only Build that the old copy was built.
    The proposal now carries the name the runs use, the page says which copy the build compiles, and a build after the
    folder changed says so (no compiler needed: the builder is replaced)."""
    import bms_core.dut_build as dut_build

    def fake_build_dut(sources, include_dirs, out_dir, **kw):
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        rec = {"status": "toolchain_missing", "reason": "MSVC x64 C compiler not found: test", "dll": None}
        (out / "build_record.json").write_text(json.dumps(rec), encoding="utf-8")
        return dut_build.BuildResult(status="toolchain_missing", dll=None, record_path=out / "build_record.json", record=rec,
                                     log_tail="", reason=rec["reason"])

    monkeypatch.setattr(dut_build, "build_dut", fake_build_dut)
    team = _team_folder(tmp_path, "ok")
    at = _attach_folder(_firmware_page(), team)
    fw = at.session_state["team_fw"]
    proposal = json.loads(at.json[0].value)
    assert proposal["name"] == f"team firmware {fw['content_sha256'][:12]} (team_ok)" and proposal["name"] != "src"
    caps = _texts(at.caption)
    assert f"The build compiles the copy {Path(fw['folder']).as_posix()}" in caps.replace("\\", "/")
    assert "after editing your sources, copy them again" in caps
    assert not _build(at).get("origin_note")                       # the folder still holds what was copied

    src_c = team / "Core" / "Src" / "team_bms_protect.c"
    src_c.write_text(src_c.read_text(encoding="utf-8") + "\n/* edited after the copy */\n", encoding="utf-8")
    (team / "Core" / "Inc").mkdir(parents=True, exist_ok=True)
    (team / "Core" / "Inc" / "team_cfg.h").write_text("#define TEAM_X 1\n", encoding="utf-8")
    note = _build(at).get("origin_note")
    assert note and "has changed since the copy was made" in note and "1 changed, 1 added" in note, note
    assert "this build compiled the copy, not your edits" in note and note in _texts(at.warning)


def test_unattached_or_unbuilt_team_firmware_starts_no_run(tmp_path, ui):
    at = _firmware_page(["SCN-COV-CL-301"])
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert "No run is started: no team firmware is attached" in _texts(at.warning)
    assert next(x for x in at.button if x.label == "Start").disabled
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    _attach_folder(at, _team_folder(tmp_path, "ok"))
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert "the team firmware is not built yet" in _texts(at.warning)
    assert "**DUT:** team firmware" in _texts(at.sidebar.markdown) and "(not built)" in _texts(at.sidebar.markdown)
