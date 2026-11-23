"""The platform parts of today for a drafted adapter (bms_core.adapter_ai.refresh_platform_parts, command
adapter-refresh-parts).

An adapter builds with copies of the platform parts (the virtual gauge) as they were when it was drafted, so a
correction of the platform does not reach it. Taking the parts of today copies them again and builds the drafted
files with them, without asking a model. Expectations:

* nothing is taken while the copies are the platform's files of today;
* an approved adapter whose copies are older gets the files of today, builds, and is a draft again: the approval of
  before is kept as such, the refresh names every file with its SHA-256 before and after, and a person approves it
  again; the approved build of before keeps its record;
* a changed firmware or drafted file stops it, and so does a build that fails, which leaves the copies and the record
  as they were.

The drafts come from prepared answers (the invented IC of test_adapter_documents.py); the builds need MSVC.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from bms_core import dut_build_clang as dbc
from bms_core.cli import main
from bms_core.harness_a.dll_runner import DutConfig, DutDll, TickStepper
from test_adapter_documents import BASE, Canned, data_sheet, firmware, front_draft, needs_msvc  # noqa: E402

GAUGE = "virtual_gauge.c"


def _drafted(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    aa.draft_adapter(firmware(tmp_path), work, Canned([front_draft()]), consent=True, documents=[data_sheet()])
    assert aa.read_record(work)["status"] == "draft_built"
    return work


def _older_copy(work: Path) -> str:
    """Make the copy of the virtual gauge in the work folder one of an older platform: its bytes and the SHA-256 the
    record names for it are no longer those of the platform's file of today. Returns that SHA-256."""
    copy = work / aa.PLATFORM_DIR / GAUGE
    data = copy.read_bytes() + b"/* the copy of an older platform */\n"
    copy.write_bytes(data)
    record = aa.read_record(work)
    for part in record["draft"]["platform_parts"]:
        for f in part["files"]:
            if f["path"] == GAUGE:
                f["sha256"] = aa._sha256(data)
    (work / aa.RECORD_NAME).write_text(json.dumps(record, indent=2), encoding="utf-8")
    return aa._sha256(data)


@needs_msvc
def test_the_parts_of_today_are_taken_without_a_model_and_the_adapter_needs_a_new_approval(tmp_path, capsys):
    work = _drafted(tmp_path)
    with pytest.raises(aa.AdapterError, match="are the platform's files of today; there is nothing to refresh"):
        aa.refresh_platform_parts(work)
    old = _older_copy(work)
    today = aa._sha256((aa.ROOT / next(rel for rel in aa.PLATFORM_PARTS["virtual_gauge"]["files"] if rel.endswith(".c"))).read_bytes())
    assert aa.changes_since_draft(work) == [] and aa.platform_parts_behind(aa.read_record(work)) == [GAUGE]
    approved, built = aa.approve_build(work, "a person", out_dir=tmp_path / "build")
    assert approved["status"] == "approved"
    assert "take the parts of today (adapter-refresh-parts, no model is asked) and approve the adapter again" in aa.adapter_note(built.dll)
    drafted = {f["path"]: f["sha256"] for f in approved["draft"]["files"]}
    calls = []
    real = Canned.draft
    Canned.draft = lambda self, *a, **k: calls.append(a) or real(self, *a, **k)      # no model may be asked
    try:
        assert main(["adapter-refresh-parts", str(work)]) == 0
    finally:
        Canned.draft = real
    out = capsys.readouterr().out
    assert not calls
    assert f"  {GAUGE}: {old[:12]} -> {today[:12]}" in out
    assert "the approval of a person was for the parts of before: the adapter is a draft again" in out
    assert f"python -m bms_core adapter-approve {work} --by <name>" in out
    record = aa.read_record(work)
    assert record["status"] == "draft_built" and record["approval"] == {"approved": False, "by": None, "utc": None}
    before = record["approvals_before"][-1]
    assert before["by"] == "a person" and before["approved"] is True and before["superseded"].startswith("the platform parts were taken again on ")
    assert record["parts_refreshed"][-1]["files"] == [{"path": GAUGE, "before": old, "after": today}]
    assert record["parts_refreshed"][-1]["approved_before"] is True
    assert aa.platform_parts_behind(record) == [] and aa.changes_since_draft(work) == []
    assert {f["path"]: f["sha256"] for f in record["draft"]["files"]} == drafted          # the drafted files stay
    assert record["build"]["folder"].endswith(f"/{aa.DRAFT_BUILD_DIR}") and Path(record["build"]["dll_path"]).is_file()
    assert json.loads((work / aa.DRAFT_BUILD_DIR / aa.RECORD_NAME).read_text(encoding="utf-8"))["parts_refreshed"]
    # the approved build of before keeps its record, which names the older parts
    assert "approved by a person" in aa.adapter_note(built.dll) and "platform has changed virtual_gauge.c" in aa.adapter_note(built.dll)
    # a person approves it again; the build then has the parts of today and runs
    again, rebuilt = aa.approve_build(work, "a person", out_dir=tmp_path / "build_again")
    assert again["status"] == "approved" and aa.platform_parts_note(again) is None
    assert "platform has changed" not in aa.adapter_note(rebuilt.dll)
    stepper = TickStepper(DutDll(rebuilt.dll), DutConfig.from_flat(BASE["thresholds"], BASE["delays"]))
    assert [stepper.step(3.7, 3.7, 0.0, 25.0) for _ in range(3)] == [0, 0, 0]


@needs_msvc
def test_a_changed_drafted_file_or_a_failed_build_keeps_what_was_there(tmp_path, monkeypatch):
    with pytest.raises(aa.AdapterError, match="holds no draft that built"):
        empty = tmp_path / "empty"
        empty.mkdir()
        (empty / aa.RECORD_NAME).write_text(json.dumps({"schema": aa.RECORD_SCHEMA, "status": "no_draft", "draft": None}),
                                            encoding="utf-8")
        aa.refresh_platform_parts(empty)
    work = _drafted(tmp_path)
    old = _older_copy(work)
    drafted = work / aa.ADAPTER_DIR / aa.read_record(work)["draft"]["files"][0]["path"]
    text = drafted.read_bytes()
    drafted.write_bytes(text + b"\n/* a change */\n")
    with pytest.raises(aa.AdapterError, match="is not the one that was drafted; the parts are taken again only for the files"):
        aa.refresh_platform_parts(work)
    drafted.write_bytes(text)
    before = (work / aa.RECORD_NAME).read_text(encoding="utf-8")

    class Failed:                                       # what build_dut returns for a build that fails
        ok, status, reason, dll, record = False, "build_failed", "a build that fails on purpose", None, {}

    monkeypatch.setattr(aa, "build_dut", lambda *a, **k: Failed())
    with pytest.raises(aa.AdapterError, match="the build with the platform parts of today ended with status build_failed"):
        aa.refresh_platform_parts(work)
    assert (work / aa.RECORD_NAME).read_text(encoding="utf-8") == before
    assert aa._sha256((work / aa.PLATFORM_DIR / GAUGE).read_bytes()) == old
    assert not (work / f"{aa.PLATFORM_DIR}_before_refresh").exists()
    assert main(["adapter-refresh-parts", str(work)]) == 2


# ---------------------------------------------------------------------------------------------- the compiler of a draft
@pytest.mark.skipif(dbc.find_clang() is None, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
def test_every_later_build_of_an_adapter_is_made_with_the_compiler_of_its_draft(tmp_path, monkeypatch):
    """A draft that was built with clang (toolchain "clang", for a PC without MSVC): the approval, the refresh of the
    platform parts, the approval after it and the build with the data flash of a gauge are made with clang too. The
    MSVC builder is never called, and the record keeps the compiler through every step."""
    from bms_core import gauge_gg

    def no_msvc(*_args, **_kwargs):
        raise AssertionError("a build of an adapter that is built with clang called the MSVC builder")

    def compiler(dll) -> str:
        return json.loads((Path(dll).parent / "build_record.json").read_text(encoding="utf-8"))["compiler"]["name"]

    monkeypatch.setattr(aa, "build_dut", no_msvc)
    work = tmp_path / "work"
    record = aa.draft_adapter(firmware(tmp_path), work, Canned([front_draft()]), consent=True, documents=[data_sheet()],
                              toolchain="clang")
    assert record["status"] == "draft_built" and record["toolchain"] == "clang", record["reason"]
    old = _older_copy(work)
    approved, built = aa.approve_build(work, "a person", out_dir=tmp_path / "build")
    assert approved["status"] == "approved" and approved["toolchain"] == "clang" and compiler(built.dll).startswith("clang ")
    refreshed = aa.refresh_platform_parts(work)
    assert refreshed["status"] == "draft_built" and refreshed["toolchain"] == "clang"
    assert refreshed["parts_refreshed"][-1]["files"][0]["before"] == old
    assert compiler(refreshed["build"]["dll_path"]).startswith("clang ")
    again, rebuilt = aa.approve_build(work, "a person", out_dir=tmp_path / "build_again")
    assert again["status"] == "approved" and compiler(rebuilt.dll).startswith("clang ")
    export = aa.ROOT / "dut" / "data_flash" / "m50t_3s4p_test.gg.csv"
    text = export.read_text(encoding="utf-8-sig")
    gg = {**gauge_gg.parse_gg(text), "file": export.name, "sha256": aa._sha256(export.read_bytes())}
    flashed_record, flashed = aa.gauge_build(work, gauge_gg.build_file(gg))
    assert flashed.ok and flashed_record["toolchain"] == "clang" and compiler(flashed.dll).startswith("clang ")
    assert flashed_record["gauge_flash"]["file"] == export.name and aa.read_record(work)["status"] == "approved"
    stepper = TickStepper(DutDll(flashed.dll), DutConfig.from_flat(BASE["thresholds"], BASE["delays"]))
    assert [stepper.step(3.7, 3.7, 0.0, 25.0) for _ in range(3)] == [0, 0, 0]


# ---------------------------------------------------------------------------------------------- page 2 of the app
st_testing = pytest.importorskip("streamlit.testing.v1")


def test_page_two_offers_the_parts_of_today_and_the_runs_wait_for_a_new_approval(tmp_path, monkeypatch):
    from test_app_adapter import _attached, _button, _sha12, _texts, msvc as _msvc  # noqa: F401
    from bms_core.dut_build import ToolchainMissing, get_toolchain

    try:
        get_toolchain()
    except ToolchainMissing as e:
        pytest.skip(f"no MSVC toolchain: {e}")
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(tmp_path / "ui"))
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: Canned([front_draft()]))
    at = _attached(tmp_path, firmware(tmp_path))
    from test_app_adapter_documents import _consent, _uploader
    from test_adapter_documents import DATA_SHEET, DATA_SHEET_NAME

    _uploader(at).set_value([(DATA_SHEET_NAME, DATA_SHEET.encode("utf-8"), "text/plain")]).run()
    _consent(at).check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    work = Path(at.session_state["team_fw"]["folder"]) / "adapter_ai"           # the work folder of the app (_adapter_work)
    assert not [b for b in at.button if b.key == f"adapter_refresh_parts_{_sha12(at)}"]      # the copies are of today
    old = _older_copy(work)
    at.session_state["team_fw"]["adapter"]["record"] = aa.read_record(work)
    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    assert at.session_state["team_fw"]["adapter"]["record"]["status"] == "approved"
    assert "the platform has changed virtual_gauge.c since" in _texts(at.warning)
    at.button(key=f"adapter_refresh_parts_{_sha12(at)}").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built" and record["parts_refreshed"][-1]["files"][0]["before"] == old
    assert "approved_build" not in at.session_state["team_fw"]
    assert not [b for b in at.button if b.key == f"adapter_refresh_parts_{_sha12(at)}"]
    assert "the platform has changed" not in _texts(at.warning)
    # the runs of the build that was approved before wait for a new approval
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert not at.exception, at.exception
    assert "the platform parts of the adapter were taken again, and nobody approved the build with them yet" in (
        _texts(at.error) + _texts(at.warning) + _texts(at.caption))
