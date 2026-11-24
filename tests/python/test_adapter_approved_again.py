"""The approval a work folder holds, read by someone who did not give it (bms_core.adapter_ai.approved_build_of).

A new session of the app takes the build of an adapter that a person approved earlier, without a new approval. The
reader approves nothing and builds nothing; it refuses whatever is not the approved state.

Needs MSVC x64 (the fixture of test_adapter_ai.py drafts and builds).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from test_adapter_ai import _copy, drafted  # noqa: F401  (the module fixture of a drafted adapter, and a private copy of it)


def test_a_draft_that_nobody_approved_has_no_approved_build(drafted, tmp_path):  # noqa: F811
    _fw, work = _copy(drafted, tmp_path)
    with pytest.raises(aa.AdapterError, match="not approved"):
        aa.approved_build_of(work)
    assert aa.read_record(work)["status"] == "draft_built" and not (work / "build").exists()


def test_the_build_of_an_approval_is_read_and_nothing_is_approved_or_built(drafted, tmp_path):  # noqa: F811
    _fw, work = _copy(drafted, tmp_path)
    approved = aa.approve(work, "Kim Lead")
    record_bytes = (work / aa.RECORD_NAME).read_bytes()
    dll = Path(approved["build"]["dll_path"])
    dll_bytes, built_at = dll.read_bytes(), dll.stat().st_mtime_ns
    record, srcs, incs, found = aa.approved_build_of(work)
    assert record == approved and record["approval"] == approved["approval"]         # the person and the time of the approval
    assert found == dll and [Path(s).name for s in srcs] == ["team_bms_protect.c", "adapter_hal.c"]
    assert all(Path(i).is_dir() for i in incs)
    assert (work / aa.RECORD_NAME).read_bytes() == record_bytes                       # the record is not written
    assert dll.read_bytes() == dll_bytes and dll.stat().st_mtime_ns == built_at       # and nothing is built


def test_what_is_not_the_approved_state_is_refused(drafted, tmp_path):  # noqa: F811
    fw, work = _copy(drafted, tmp_path)
    approved = aa.approve(work, "a person")
    dll = Path(approved["build"]["dll_path"])
    original = dll.read_bytes()
    dll.write_bytes(original + b"\0")                                   # another file under the name of the approved DLL
    with pytest.raises(aa.AdapterError, match="not the file that was approved"):
        aa.approved_build_of(work)
    dll.unlink()                                                        # the DLL is gone
    with pytest.raises(aa.AdapterError, match="not there any more"):
        aa.approved_build_of(work)
    dll.write_bytes(original)
    assert aa.approved_build_of(work)[3] == dll
    src = work / "adapter" / "adapter_hal.c"                            # a drafted file changed after the approval
    kept = src.read_bytes()
    src.write_bytes(kept.replace(b"100U", b"200U"))
    with pytest.raises(aa.AdapterError, match="adapter_hal.c is not the one that was drafted"):
        aa.approved_build_of(work)
    src.write_bytes(kept)
    fw_src = fw / "Core" / "Src" / "team_bms_protect.c"                 # a firmware file changed after the approval
    fw_src.write_bytes(fw_src.read_bytes() + b"\n/* changed */\n")
    with pytest.raises(aa.AdapterError, match="not those the adapter was drafted for"):
        aa.approved_build_of(work)
