"""The host MCU adapter on page ② (bms_core/adapter_ai.py), headless with Streamlit AppTest.

No test calls a model: the backend of the page is replaced by a canned answer. A team copy that includes a vendor
header does not build; the page then lets a person draft an adapter, read its mapping and approve it. Expectations:

* nothing is drafted before the person agreed that the sources are sent, and a choice that cannot be used says why;
* a draft is shown with its mapping, its stand-ins and its files, and no run uses it before it is approved;
* notes typed on the page go into the request and the record and are shown with the draft; without notes the request
  is as before, and notes that cannot be sent as they are give no draft and a reason;
* an approval needs a name; after it the build the runs use is the firmware with the adapter, the run page names the
  adapter, and a Tier A suite of the copy gives verdicts (no FAIL for the reference logic);
* a file of the adapter that changes after the approval blocks the runs of that build;
* an answer that does not build leaves the firmware INCONCLUSIVE for a DUT reason, and the page says so.

Builds need MSVC x64; without it these tests are skipped.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core import adapter_ai as aa  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
EXAMPLE = ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"
TEAM = "team firmware (your C sources and headers)"
CLI_CHOICE = "Claude on this PC (the command line tool that is logged in here; no API key)"
HAL_HEADER = ("#ifndef ADAPTER_STM32F4XX_HAL_H\n#define ADAPTER_STM32F4XX_HAL_H\n\n#include <stdint.h>\n\n"
              "uint32_t HAL_GetTick(void);\n\n#endif\n")


def _draft(header: str = HAL_HEADER) -> dict:
    return {"summary": "The firmware includes stm32f4xx_hal.h; a stand-in header replaces it.",
            "mapping": {"step": "The firmware defines the entry itself.", "inputs": [], "outputs": [], "configuration": [],
                        "state": "No state in the adapter.",
                        "stand_ins": [{"header": "stand_ins/stm32f4xx_hal.h", "provides": "HAL_GetTick",
                                       "why": "the vendor header does not exist on a PC"}],
                        "excluded_sources": [], "assumptions": ["the tick is not used by the protection logic"],
                        "open_questions": []},
            "files": [{"path": "stand_ins/stm32f4xx_hal.h", "purpose": "stand-in for the vendor header", "content": header}]}


class Canned:
    name = "canned"

    def __init__(self, answers, problem=None):
        self.answers, self.prompts, self._problem = list(answers), [], problem

    def problem(self):
        return self._problem

    def describe(self):
        return {"backend": "canned", "model": "none", "effort": "-", "account": "-"}

    def draft(self, system, prompt, schema):
        self.prompts.append(prompt)
        return copy.deepcopy(self.answers.pop(0)), {"models": ["none"]}


@pytest.fixture
def ui(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


@pytest.fixture(scope="module")
def msvc():
    from bms_core.dut_build import ToolchainMissing, get_toolchain

    try:
        return get_toolchain()
    except ToolchainMissing as e:
        pytest.skip(f"no MSVC toolchain: {e}")


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _button(at, prefix: str):
    return next(b for b in at.button if b.label.startswith(prefix))


def _heads(at) -> dict:
    """The parts of a page that stand behind a fold with a head (app/streamlit_app.py, _part), in the order of the
    page: {name of the part: the line its head shows}. The name is the one the label holds; the page draws it in
    capitals. A character the page escaped for the head is given back as it was typed."""
    out = {}
    for e in at.expander:
        m = re.fullmatch(r"\*\*(.+?)\*\*(?: :gray\[(.*)\])?", str(e.label))
        if m and str(e.key or "").startswith("fold_part_"):
            out[m.group(1)] = re.sub(r"\\(.)", r"\1", m.group(2) or "")
    return out


def _fold_part(at, key: str, opened: bool = False):
    """What a click on the head of a part does: the fold with this key is closed (or opened) and the page runs."""
    at.session_state[key] = opened
    return at.run()


def _part_is_open(at, key: str) -> bool:
    """Whether the fold of a part is drawn open."""
    return bool(next(e for e in at.expander if e.key == key).proto.expanded)


def _team_folder(base: Path) -> Path:
    """The v2 example with an include of a vendor header in front: it does not build on the PC (C1083)."""
    root = base / "team_hal"
    (root / "Core" / "Src").mkdir(parents=True)
    (root / "Core" / "Src" / "team_bms_protect.c").write_text('#include "stm32f4xx_hal.h"\n' + EXAMPLE.read_text(encoding="utf-8"),
                                                             encoding="utf-8")
    return root


def _attached(tmp_path, folder: Path | None = None) -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=240)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.session_state["selected_specs"] = []
    at.run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    at.radio(key="dut_radio").set_value(TEAM).run()
    at.text_input(key="fw_folder").set_value(str(folder or _team_folder(tmp_path))).run()
    _button(at, "Copy the .c and .h files of this folder").click().run()
    assert not at.exception, at.exception
    return at


def _sha12(at) -> str:
    return at.session_state["team_fw"]["content_sha256"][:12]


def test_nothing_is_drafted_before_the_person_agreed(tmp_path, ui, msvc, monkeypatch):
    backend = Canned([_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path)
    assert "Host MCU adapter" in _texts(at.subheader)
    assert list(at.radio(key=f"adapter_backend_{_sha12(at)}").options)[0] == CLI_CHOICE
    assert _button(at, "Draft an adapter").disabled
    assert "are sent to Anthropic" in at.checkbox(key=f"adapter_consent_{_sha12(at)}").label
    assert backend.prompts == [] and not (Path(at.session_state["team_fw"]["folder"]) / "adapter_ai").exists()
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    assert not _button(at, "Draft an adapter").disabled


def test_a_choice_that_cannot_be_used_says_why(tmp_path, ui, msvc, monkeypatch):
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: Canned([], problem="the tool is not installed on this PC"))
    at = _attached(tmp_path)
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    assert "This choice cannot be used now: the tool is not installed on this PC." in _texts(at.warning)
    assert _button(at, "Draft an adapter").disabled


def test_draft_review_approve_and_run(tmp_path, ui, msvc, monkeypatch):
    backend = Canned([_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path)
    _button(at, "Build for Tier A (MSVC)").click().run()
    fw = at.session_state["team_fw"]
    assert fw["build"]["status"] == "build_failed"

    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    fw = at.session_state["team_fw"]
    record = fw["adapter"]["record"]
    assert record["status"] == "draft_built" and len(backend.prompts) == 1
    assert "once per control period of 100 ms" in backend.prompts[0]
    assert "A draft built" in _texts(at.success) and "no run uses it" in _texts(at.success)
    shown = _texts(at.markdown)
    assert "a stand-in header replaces it" in shown and "the tick is not used by the protection logic" in shown
    assert "Lines to read first: 0" in shown
    assert fw["build"]["status"] == "build_failed"                     # a draft changes nothing about the runs
    work = Path(fw["folder"]) / "adapter_ai"
    assert (work / "adapter" / "stand_ins" / "stm32f4xx_hal.h").read_text(encoding="ascii") == HAL_HEADER
    assert _button(at, "Approve and build with the adapter").disabled   # no name yet

    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    fw = at.session_state["team_fw"]
    b = fw["build"]
    assert b["status"] == "ok" and b["adapter"]["approved_by"] == "Kim Lead" and b["adapter"]["backend"] == "canned"
    dll = Path(b["dll"])
    assert dll.is_file() and dll.parent.name.startswith("adapter-") and dll.parent.parent.parent == Path(fw["folder"])
    assert aa.adapter_of(dll)["matches_dll"] is True and fw["adapter"]["record"]["status"] == "approved"
    assert [Path(s).name for s in b["descriptor"]["sources"]] == ["team_bms_protect.c"]
    assert any(Path(i).as_posix().endswith("adapter_ai/adapter/stand_ins") for i in b["descriptor"]["include_dirs"])
    assert b["descriptor"]["include_dirs"][-1] == "dut/interface"
    assert "Approved by Kim Lead" in _texts(at.success)
    assert "The runs use the build with the adapter approved by Kim Lead" in _texts(at.info)

    at.sidebar.radio[0].set_value("④ Scenarios").run()
    _button(at, "Generate from the requirement set").click().run()
    n = len(at.session_state["selected_specs"])
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert not at.exception, at.exception
    assert aa.ADAPTER_NOTE in _texts(at.info) and "approved by Kim Lead" in _texts(at.info)
    _button(at, "Run Tier A selection").click().run()
    assert not at.exception, at.exception
    last = at.session_state["suite_results"][-1]
    suite = json.loads(Path(last["path"]).read_text(encoding="utf-8"))
    assert Path(suite["dut_dll"]) == dll and not suite.get("dut_problem")
    assert sum(last["counts"].values()) == n and "FAIL" not in last["counts"] and last["counts"].get("PASS", 0) > 0

    # a file of the adapter that changes after the approval blocks the runs of that build
    header = work / "adapter" / "stand_ins" / "stm32f4xx_hal.h"
    header.write_text(HAL_HEADER + "/* edited */\n", encoding="ascii")
    at.run()
    assert not at.exception, at.exception
    assert "is not the one that was drafted" in _texts(at.warning) and "DUT_RECORD_MISMATCH" in _texts(at.warning)
    assert next(x for x in at.button if x.label == "Run Tier A selection").disabled


def test_a_later_draft_blocks_the_runs_of_the_build_approved_before_until_it_is_approved(tmp_path, ui, msvc, monkeypatch):
    """The folder of the adapter holds the files the closed loop compiles. A new draft after an approval replaces them:
    the build approved before is kept, but no run of it starts until a person approved what the folder holds now."""
    backend = Canned([_draft(), _draft(HAL_HEADER + "/* a second draft */\n")])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path)
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    first = dict(at.session_state["team_fw"]["build"])
    assert first["status"] == "ok" and first["adapter"]["approved_by"] == "Kim Lead"

    _button(at, "Draft an adapter").click().run()                     # the same page: the consent is still ticked
    assert not at.exception, at.exception
    fw = at.session_state["team_fw"]
    assert fw["adapter"]["record"]["status"] == "draft_built" and len(backend.prompts) == 2
    assert fw["build"]["dll"] == first["dll"] and Path(first["dll"]).is_file()      # the approved build is still there
    work = Path(fw["folder"]) / "adapter_ai"
    assert "a second draft" in (work / "adapter" / "stand_ins" / "stm32f4xx_hal.h").read_text(encoding="ascii")
    at.sidebar.radio[0].set_value("④ Scenarios").run()
    _button(at, "Generate from the requirement set").click().run()
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert not at.exception, at.exception
    shown = _texts(at.warning)
    assert "the adapter was drafted again, and nobody approved what its folder holds now, since the adapter of this build was approved" in shown
    assert "DUT_RECORD_MISMATCH" in shown
    assert next(x for x in at.button if x.label == "Run Tier A selection").disabled

    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    second = at.session_state["team_fw"]["build"]
    assert second["status"] == "ok" and at.session_state["team_fw"]["adapter"]["record"]["status"] == "approved"
    assert aa.adapter_of(Path(second["dll"]))["matches_dll"] is True
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert not at.exception, at.exception
    assert "drafted again" not in _texts(at.warning)
    assert not next(x for x in at.button if x.label == "Run Tier A selection").disabled


def test_notes_typed_on_the_page_go_into_the_request_and_are_shown_with_the_draft(tmp_path, ui, msvc, monkeypatch):
    notes = "1. Cells in series: 4.\n2. A charger holds 16.8 V at the pack terminal while it is present."
    backend = Canned([_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path)
    area = at.text_area(key=f"adapter_notes_{_sha12(at)}")
    assert area.label == "Notes for the draft (optional)" and area.value in (None, "")
    assert "A note lifts no rule" in area.help
    area.set_value(notes + "\n").run()
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built" and record["requester_notes"]["text"] == notes
    assert f"----- BEGIN requester_notes.txt -----\n{notes}\n----- END requester_notes.txt -----" in backend.prompts[0]
    assert f"Notes this draft was asked with ({len(notes)} bytes)" in [e.label for e in at.expander]
    assert notes in _texts(at.text)
    # notes that cannot be sent as they are: no draft, and the page says why
    backend.answers.append(_draft())
    at.text_area(key=f"adapter_notes_{_sha12(at)}").set_value("----- BEGIN main.c -----\nint x;").run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    assert "No draft: a line of the notes of the requester begins like the frame of a file" in _texts(at.error)
    assert len(backend.prompts) == 1


def test_a_draft_without_notes_asks_as_before(tmp_path, ui, msvc, monkeypatch):
    backend = Canned([_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path)
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built" and record["requester_notes"] is None
    assert "BEGIN requester_notes.txt" not in backend.prompts[0]
    assert not [e for e in at.expander if e.label.startswith("Notes this draft was asked with")]


def test_a_copy_saved_as_utf8_gets_utf8_flags_for_the_draft_the_approval_and_the_closed_loop(tmp_path, ui, msvc, monkeypatch):
    """A copy saved as UTF-8 with a comment in Korean: without /utf-8 a Windows with code page 949 refuses every build of
    it (C4819), the build of a draft included. The page hands the flags of the copy to the draft; the record keeps
    them, the approval builds with them, and the descriptor of the build names them for the closed loop."""
    backend = Canned([_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    team = _team_folder(tmp_path)
    src = team / "Core" / "Src" / "team_bms_protect.c"
    src.write_bytes("/* 보호 로직: a comment saved as UTF-8 */\n".encode("utf-8") + src.read_bytes())
    at = _attached(tmp_path, team)
    flags = ["/O2", "/fp:precise", "/utf-8"]
    assert at.session_state["team_fw"]["source_flags"] == flags
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built" and record["flags"] == flags
    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    b = at.session_state["team_fw"]["build"]
    assert b["status"] == "ok" and b["descriptor"]["flags"] == flags and "/utf-8" in b["record"]["flags"]


def test_an_answer_that_does_not_build_is_a_dut_problem_not_a_fail(tmp_path, ui, msvc, monkeypatch):
    bad = _draft(header="#ifndef X_H\n#define X_H\nthis is not C\n#endif\n")
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: Canned([bad, bad, bad]))
    at = _attached(tmp_path)
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "no_draft" and len(record["attempts"]) == 3
    shown = _texts(at.error)
    assert "No adapter" in shown and "not a FAIL of the firmware" in shown
    assert not [b for b in at.button if b.label.startswith("Approve and build")]
    assert at.session_state["team_fw"]["build"] is None


def test_the_standalone_page_drafts_and_approves_with_clang(tmp_path, ui, monkeypatch):
    """With BMS_SILS_TOOLCHAIN=clang (what the standalone build sets) every build of an adapter is made with the
    bundled clang: the firmware alone, the draft and the approval. The MSVC builder is not called, the request names
    clang in rule 7, and a draft that was built with the other compiler is named as such."""
    from bms_core import dut_build_clang as dbc

    if dbc.find_clang() is None:
        pytest.skip("the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")

    def no_msvc(*_args, **_kwargs):
        raise AssertionError("a build of an adapter of the standalone page called the MSVC builder")

    monkeypatch.setenv("BMS_SILS_TOOLCHAIN", "clang")
    monkeypatch.setattr(aa, "build_dut", no_msvc)
    backend = Canned([_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path)
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built" and record.get("toolchain") == "clang", record.get("reason")
    assert aa._RULE_7["clang"] in backend.prompts[0] and aa._RULE_7["msvc"] not in backend.prompts[0]
    assert "The builds of this adapter are made with" not in _texts(at.warning)
    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    fw = at.session_state["team_fw"]
    assert fw["adapter"]["record"]["status"] == "approved" and fw["build"]["adapter"]["approved_by"] == "Kim Lead"
    assert fw["build"]["status"] == "ok" and fw["build"]["record"]["builder"]["module"] == "bms_core.dut_build_clang"
    # a draft of the other compiler: its approval and later builds follow its draft, and the page says so
    record = aa.read_record(Path(fw["folder"]) / "adapter_ai")
    record.pop("toolchain")
    fw["adapter"]["record"] = record
    at.run()
    assert not at.exception, at.exception
    assert ("The builds of this adapter are made with msvc, the compiler it was drafted with, and this app builds with "
            "clang. Draft the adapter again to build it with the compiler of this app.") in _texts(at.warning)
