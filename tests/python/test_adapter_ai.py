"""Host MCU adapter drafted by a language model (bms_core/adapter_ai.py).

Decision of the team lead of 2026-11-16: firmware that does not build on the PC as it is may get an adapter that a
language model drafts and a person approves; the platform keeps judging deterministically. No test calls a model: the
backends are replaced by canned answers, and the two real backends are tested up to the process and the client they
would call. Expectations:

* no source file leaves the PC without consent, and a backend that cannot be called stops the draft before anything is
  written;
* the request holds the rules, the contract headers, every firmware file, the control period and, after an answer
  that was not accepted, that answer with what was wrong with it;
* notes of the person who asks go into every request of a draft as they are and into its record; without notes the
  request is unchanged; notes that cannot be sent as they are (no text, a control character, the frame of a file, too
  long) stop the draft before anything is written;
* a folder that is too large to send is refused as a whole, never cut short;
* an answer is checked before it is written: its form, the file names, ASCII, no #pragma, nothing that reaches outside
  the program, no personal data, and only firmware .c files may be left out of the build (never all of them);
* lines of a drafted C file that compare something and name a contract input, the thresholds or the delays are listed
  for the person who reviews (comments and preprocessor lines are not);
* a draft that passes the check is built with the firmware; an answer that is refused or does not build goes back to
  the model with the reason, at most as often as allowed; the firmware files are never changed;
* an answer that the backend does not give is recorded as that, not as a draft;
* an approval names a person, is refused when a firmware file, a drafted file or the adapter folder changed since the
  draft was built, and leaves the DLL with its build record, the adapter record and a closed-loop descriptor;
* a DLL knows its adapter record only when the record names its SHA-256;
* firmware that did not build is judged like the reference firmware once the adapter stands in for the vendor header
  (the Tier A suite of the shipped requirement set: no FAIL);
* the command line backend gives the tool no tools, no session and no API key of the environment, runs it in an empty
  folder and reads the structured answer; the API backend asks for adaptive thinking, JSON of the schema and the
  refusal fallback, and reports a refusal as that;
* the commands adapter-draft and adapter-approve return 0, 2 and 3 as documented and run, suite and long-run name the
  adapter of a DUT that has one.

Builds need MSVC x64 (found with vswhere or BMS_VCVARS64); without it those tests are skipped, the others run.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from bms_core import adapter_ai as aa
from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from bms_core.cli import main
from bms_core.dut_build import verify_build_record

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "team_fw"
REQSET = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SCENARIOS = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")

HAL_HEADER = ("#ifndef ADAPTER_STM32F4XX_HAL_H\n#define ADAPTER_STM32F4XX_HAL_H\n\n#include <stdint.h>\n\n"
              "uint32_t HAL_GetTick(void);\n\n#endif\n")
HAL_SOURCE = ('#include "stm32f4xx_hal.h"\n\nstatic uint32_t s_tick_ms;\n\nuint32_t HAL_GetTick(void)\n{\n'
              "    s_tick_ms += 100U;\n    return s_tick_ms;\n}\n")
BRIDGE_SOURCE = (
    '#include "bms_dut_v2.h"\n#include "team_bms.h"\n\n'
    "int bms_dut_step_v2(float max_group_voltage_v, float min_group_voltage_v, float pack_current_a, float temperature_c,\n"
    "                    const float thresholds[BMS_DUT_V2_THRESHOLDS], const uint32_t delays[BMS_DUT_V2_THRESHOLDS],\n"
    "                    const uint32_t count_in[BMS_DUT_V2_CHANNELS], const int32_t tripped_in[BMS_DUT_V2_CHANNELS],\n"
    "                    uint32_t count_out[BMS_DUT_V2_CHANNELS], int32_t tripped_out[BMS_DUT_V2_CHANNELS],\n"
    "                    int32_t *charge_enable_out, int32_t *discharge_enable_out, uint32_t *fault_mask_out)\n{\n"
    "    return TeamBms_ProtectionStep(max_group_voltage_v, min_group_voltage_v, pack_current_a, temperature_c, thresholds,\n"
    "                                  delays, count_in, tripped_in, count_out, tripped_out, charge_enable_out,\n"
    "                                  discharge_enable_out, fault_mask_out);\n}\n")


def _mapping(**over) -> dict:
    m = {"step": "The firmware defines the entry itself.", "inputs": [], "outputs": [], "configuration": [],
         "state": "A tick counter in the stand-in.", "stand_ins": [], "excluded_sources": [], "assumptions": [],
         "open_questions": []}
    m.update(over)
    return m


def hal_draft() -> dict:
    """An adapter for broken_hal: a stand-in for the vendor header and the tick counter behind it."""
    return {"summary": "The firmware includes stm32f4xx_hal.h and calls HAL_GetTick; a stand-in replaces both.",
            "mapping": _mapping(stand_ins=[{"header": "stand_ins/stm32f4xx_hal.h", "provides": "HAL_GetTick",
                                            "why": "the vendor header does not exist on a PC"}]),
            "files": [{"path": "stand_ins/stm32f4xx_hal.h", "purpose": "stand-in for the vendor header", "content": HAL_HEADER},
                      {"path": "adapter_hal.c", "purpose": "the tick counter behind HAL_GetTick", "content": HAL_SOURCE}]}


def bridge_draft() -> dict:
    """An adapter for broken_noentry: the contract entry, calling the firmware's own step function."""
    return {"summary": "The firmware names its step TeamBms_ProtectionStep; the adapter defines the contract entry.",
            "mapping": _mapping(step="One call of the entry is one call of TeamBms_ProtectionStep."),
            "files": [{"path": "bridge/entry_bridge.c", "purpose": "the contract entry", "content": BRIDGE_SOURCE}]}


class Canned:
    """A backend that gives prepared answers and keeps what it was asked."""

    name = "canned"

    def __init__(self, answers, problem=None):
        self.answers, self.prompts, self._problem = list(answers), [], problem

    def problem(self):
        return self._problem

    def describe(self):
        return {"backend": "canned", "model": "none", "effort": "-", "account": "-"}

    def draft(self, system, prompt, schema):
        assert system == aa.SYSTEM_PROMPT and schema is aa.DRAFT_SCHEMA
        self.prompts.append(prompt)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return copy.deepcopy(answer), {"models": ["none"]}


def _hashes(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def _fw_files(variant: str) -> list:
    return aa.collect_sources(FIX / variant)


# ------------------------------------------------------------------------------------------- consent and backends
def test_no_source_leaves_the_pc_without_consent(tmp_path):
    backend = Canned([hal_draft()])
    before = _hashes(FIX / "broken_hal")
    with pytest.raises(aa.ConsentRequired, match="consent"):
        aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", backend)
    assert backend.prompts == [] and not (tmp_path / "work").exists()
    assert _hashes(FIX / "broken_hal") == before


def test_a_backend_that_cannot_be_called_stops_before_anything_is_written(tmp_path):
    backend = Canned([hal_draft()], problem="the tool is not installed")
    with pytest.raises(aa.BackendError, match="not installed"):
        aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", backend, consent=True)
    assert backend.prompts == [] and not (tmp_path / "work").exists()


def test_unknown_backend_name():
    assert isinstance(aa.backend_by_name("cli"), aa.ClaudeCliBackend)
    assert isinstance(aa.backend_by_name("api", model="claude-sonnet-5-5"), aa.AnthropicApiBackend)
    assert aa.backend_by_name("api", model="claude-sonnet-5-5").model == "claude-sonnet-5-5"
    with pytest.raises(aa.AdapterError, match="unknown backend"):
        aa.backend_by_name("other")


# ------------------------------------------------------------------------------------------- the request
def test_the_request_holds_the_rules_the_contract_and_every_firmware_file():
    prompt = aa.build_prompt(FIX / "broken_hal", None, control_period_ms=50)
    assert aa.RULES in prompt
    assert "BEGIN bms_dut_v2.h" in prompt and "BEGIN bms_dut_v2_reset.h" in prompt and "BEGIN example/v1_to_v2.c" in prompt
    assert "BEGIN Core/Src/team_bms_protect.c" in prompt and "g_last_step_ms = HAL_GetTick();" in prompt
    assert "once per control period of 50 ms" in prompt
    assert "stm32f4xx_hal.h" in prompt                      # what the platform found about the folder
    assert str(ROOT) not in prompt and ROOT.as_posix() not in prompt        # no path of this PC


def test_a_further_request_holds_the_previous_answer_and_its_problem():
    previous = {"problem": "The build with these files ended with status build_failed: C2143.", "files": hal_draft()["files"]}
    prompt = aa.build_prompt(FIX / "broken_hal", None, previous)
    assert "Your previous answer was not accepted. The build with these files ended with status build_failed: C2143." in prompt
    assert "BEGIN adapter_hal.c" in prompt and "s_tick_ms += 100U;" in prompt
    assert prompt.rstrip().endswith("Give the complete corrected set of files again.")


NOTES = ("1. Cells in series: 4.\n"
         "2. Shutdown request: call App_RequestShutdown() once on the tick in which the command changes from 0 to 1.")
NOTES_FRAME = f"----- BEGIN requester_notes.txt -----\n{NOTES}\n----- END requester_notes.txt -----\n"


def test_notes_of_the_requester_go_into_the_request_as_they_are():
    plain = aa.build_prompt(FIX / "broken_hal", None)
    # as an editor on Windows saves them: other line ends, blanks at the ends of lines, empty lines around
    prompt = aa.build_prompt(FIX / "broken_hal", None, notes="\r\n" + NOTES.replace("\n", "  \r\n") + "\t\n\n")
    part = "Notes of the person who asks for this adapter (rule 13):\n" + NOTES_FRAME
    assert prompt == plain + "\n" + part                     # the notes are added at the end, nothing else changes
    rules = " ".join(aa.RULES.split())
    assert "13. Notes of the requester." in rules and "A note lifts no rule" in rules
    assert 'list it in "assumptions", beginning with "requester note:"' in rules
    assert "unless a note of the requester says how it reaches the firmware (rule 13)" in rules
    assert "requester_notes.txt" not in plain.replace(aa.RULES, "")     # without notes only the rule names them
    # in a further request they stand before the previous answer
    previous = {"problem": "It did not build.", "files": hal_draft()["files"]}
    again = aa.build_prompt(FIX / "broken_hal", None, previous, notes=NOTES)
    assert again.index("BEGIN Core/Src/team_bms_protect.c") < again.index(NOTES_FRAME) < again.index("Your previous answer")
    assert again.rstrip().endswith("Give the complete corrected set of files again.")
    for nothing in (None, "", "  \n\t \r\n"):
        assert aa.requester_notes(nothing) is None
        assert aa.build_prompt(FIX / "broken_hal", None, notes=nothing) == plain


def test_the_limit_of_the_notes_counts_bytes_and_blanks_inside_stay():
    assert aa.requester_notes("x" * aa.MAX_NOTES_BYTES) == "x" * aa.MAX_NOTES_BYTES
    korean = "가" * (aa.MAX_NOTES_BYTES // 3)            # three bytes each in UTF-8
    assert aa.requester_notes(korean) == korean
    with pytest.raises(aa.AdapterError, match="at most"):
        aa.requester_notes(korean + "가")
    assert aa.requester_notes("a\tb  \n\n  c\t\n") == "a\tb\n\n  c"
    assert aa.requester_notes("a -----\n ----- BEGIN is no frame when it does not start the line") is not None


@pytest.mark.parametrize("notes, words", [
    (12, "are not text"),
    ("a bell \x07 and an escape \x1b in the text", r"hold a control character \(U\+0007, U\+001B\)"),
    ("ok\n----- BEGIN bms_dut_v2.h -----\nint x;", "begins like the frame of a file"),
    ("ok\n----- END requester_notes.txt -----", "begins like the frame of a file"),
    ("x" * (aa.MAX_NOTES_BYTES + 1), f"have {aa.MAX_NOTES_BYTES + 1} bytes; at most {aa.MAX_NOTES_BYTES} are sent"),
])
def test_notes_that_cannot_be_sent_as_they_are_stop_the_draft_before_anything_is_written(tmp_path, notes, words):
    backend = Canned([hal_draft()])
    with pytest.raises(aa.AdapterError, match=words):
        aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", backend, consent=True, notes=notes)
    assert backend.prompts == [] and not (tmp_path / "work").exists()
    with pytest.raises(aa.AdapterError, match=words):
        aa.build_prompt(FIX / "broken_hal", None, notes=notes)


def test_a_folder_too_large_to_send_is_refused_as_a_whole(tmp_path):
    with pytest.raises(aa.AdapterError, match="no .c or .h file"):
        aa.collect_sources(tmp_path)
    (tmp_path / "big.c").write_text("/* x */\n" + "int a;\n" * (aa.MAX_FILE_BYTES // 7 + 10), encoding="ascii")
    with pytest.raises(aa.AdapterError, match="more than"):
        aa.collect_sources(tmp_path)
    (tmp_path / "big.c").unlink()
    for k in range(aa.MAX_FILES + 1):
        (tmp_path / f"f{k}.h").write_text("#define X 1\n", encoding="ascii")
    with pytest.raises(aa.AdapterError, match="at most"):
        aa.collect_sources(tmp_path)


def test_collected_sources_carry_relative_paths_and_hashes():
    files = _fw_files("broken_noentry")
    by_path = {f["path"]: f for f in files}
    assert {"Core/Src/team_bms_protect.c", "Core/Inc/team_bms.h", "Core/Inc/bms_dut_v2.h"} <= set(by_path)
    src = FIX / "broken_noentry" / "Core" / "Src" / "team_bms_protect.c"
    assert by_path["Core/Src/team_bms_protect.c"]["sha256"] == hashlib.sha256(src.read_bytes()).hexdigest()
    assert aa.firmware_hashes(FIX / "broken_noentry") == {f["path"]: f["sha256"] for f in files}


# ------------------------------------------------------------------------------------------- checking an answer
def test_a_well_formed_answer_passes_the_check():
    assert aa.check_draft(hal_draft(), _fw_files("broken_hal")) is None
    assert aa.check_draft(bridge_draft(), _fw_files("broken_noentry")) is None


def _with_file(path="x.c", content="int adapter_x;\n", base=None) -> dict:
    d = base or hal_draft()
    d["files"] = [{"path": path, "purpose": "test", "content": content}]
    return d


@pytest.mark.parametrize("draft, words", [
    ({"summary": "x", "files": []}, "does not have the asked form"),
    (_with_file(path="../x.c"), "is not accepted"),
    (_with_file(path="C:/x.c"), "is not accepted"),
    (_with_file(path="a\\x.c"), "is not accepted"),
    (_with_file(path="a/b/c/x.c"), "is not accepted"),
    (_with_file(path="x.txt"), "is not accepted"),
    (_with_file(path="adapter/team_bms_protect.c"), "name of its own"),
    (_with_file(content="   \n"), "is empty"),
    (_with_file(content="/* caf\u00e9 */\nint a;\n"), "not ASCII"),
    (_with_file(content="#pragma warning(disable: 4100)\nint a;\n"), "#pragma"),
    (_with_file(content="int a;\n__pragma(warning(disable: 4100))\n"), "#pragma"),
    (_with_file(content='#include <stdio.h>\nint a;\n'), "system header"),
    (_with_file(content='void f(void) { fopen("x", "r"); }\n'), "reaches outside"),
    (_with_file(content="void f(void) { system (0); }\n"), "reaches outside"),
    (_with_file(content="/* ask someone@example.com */\nint a;\n"), "e-mail"),
    (_with_file(content="/* see C:\\\\Work\\\\x */\nint a;\n"), "absolute path"),
    (_with_file(content="/* see /home/someone/x */\nint a;\n"), "absolute path"),
])
def test_an_answer_that_breaks_a_rule_is_refused_with_a_sentence(draft, words):
    problem = aa.check_draft(draft, _fw_files("broken_hal"))
    assert problem is not None and words in problem


def test_a_comment_or_a_string_may_name_what_code_may_not_do():
    ok = _with_file(content='/* no #pragma and no fopen( here */\nstatic const char *s_note = "system(";\nint a;\n')
    assert aa.check_draft(ok, _fw_files("broken_hal")) is None


def test_the_same_path_twice_and_too_many_files_are_refused():
    twice = hal_draft()
    twice["files"].append(dict(twice["files"][1], path="ADAPTER_HAL.c"))
    assert "given twice" in aa.check_draft(twice, _fw_files("broken_hal"))
    many = hal_draft()
    many["files"] = [{"path": f"f{k}.h", "purpose": "x", "content": "#define X 1\n"} for k in range(aa.MAX_DRAFT_FILES + 1)]
    assert "at most" in aa.check_draft(many, _fw_files("broken_hal"))


def test_only_firmware_c_files_may_be_left_out_and_never_all_of_them():
    fw = _fw_files("broken_hal")
    d = hal_draft()
    d["mapping"]["excluded_sources"] = [{"path": "Core/Inc/bms_dut_v2.h", "why": "x"}]
    assert "no .c file of the firmware" in aa.check_draft(d, fw)
    d["mapping"]["excluded_sources"] = [{"path": "Core/Src/other.c", "why": "x"}]
    assert "no .c file of the firmware" in aa.check_draft(d, fw)
    d["mapping"]["excluded_sources"] = [{"path": "Core/Src/team_bms_protect.c", "why": "x"}]
    assert "no firmware is under test" in aa.check_draft(d, fw)
    nothing = hal_draft()
    nothing["files"] = []
    assert "neither adds a file nor leaves" in aa.check_draft(nothing, fw)


def test_lines_that_compare_a_contract_input_are_listed_for_the_reviewer():
    content = ("/* if (max_group_voltage_v > thresholds[0]) in a comment is not listed */\n"
               "#if BMS_DUT_V2_THRESHOLDS > 10\n#endif\n"
               "void f(float max_group_voltage_v, const float thresholds[12], int *out)\n{\n"
               "    if (max_group_voltage_v > thresholds[0]) { *out = 0; }\n"
               "    *out = (int)max_group_voltage_v;\n"
               "    for (int k = 0; k < 6; ++k) { out[k] = 0; }\n}\n")
    items = aa.review_items([{"path": "a.c", "content": content}, {"path": "a.h", "content": content}])
    assert [(i["path"], i["line"]) for i in items] == [("a.c", 6)]
    assert items[0]["text"] == "if (max_group_voltage_v > thresholds[0]) { *out = 0; }"
    assert aa.review_items(hal_draft()["files"]) == [] and aa.review_items(bridge_draft()["files"]) == []


# ------------------------------------------------------------------------------------------- drafting (needs MSVC)
@needs_msvc
def test_a_draft_that_builds_is_recorded_and_the_firmware_is_untouched(tmp_path):
    before = _hashes(FIX / "broken_hal")
    backend = Canned([hal_draft()])
    said = []
    record = aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", backend, consent=True, progress=said.append)
    assert _hashes(FIX / "broken_hal") == before
    assert record["status"] == "draft_built" and record["reason"] == "" and record["schema"] == aa.RECORD_SCHEMA
    assert record["firmware"]["plain_build"]["status"] == "build_failed"
    assert record["backend"]["backend"] == "canned" and record["consent"]["given"] is True
    assert [(a["number"], a["check"], a["build"]["status"]) for a in record["attempts"]] == [(1, None, "ok")]
    assert "draft" not in record["attempts"][0]              # the answers are kept in attempt_<n>.json, not in the record
    assert json.loads((tmp_path / "work" / "attempt_01.json").read_text(encoding="utf-8"))["draft"]["files"][1]["path"] == "adapter_hal.c"
    assert [f["path"] for f in record["draft"]["files"]] == ["stand_ins/stm32f4xx_hal.h", "adapter_hal.c"]
    assert (tmp_path / "work" / "adapter" / "stand_ins" / "stm32f4xx_hal.h").read_text(encoding="ascii") == HAL_HEADER
    dll = Path(record["build"]["dll_path"])
    assert dll.is_file() and dll.parent == tmp_path / "work" / "draft_build"
    assert [Path(s).name for s in record["build"]["sources"]] == ["team_bms_protect.c", "adapter_hal.c"]
    assert record["approval"] == {"approved": False, "by": None, "utc": None}
    assert json.loads((tmp_path / "work" / aa.RECORD_NAME).read_text(encoding="utf-8")) == record
    assert said[0] == "building the firmware alone" and any("asking canned" in s for s in said)
    # the draft DLL carries the record too: whoever runs it anyway is told that the adapter is not approved
    assert aa.adapter_of(dll)["matches_dll"] is True and "NOT approved" in aa.adapter_note(dll)


@needs_msvc
def test_an_answer_that_is_refused_goes_back_to_the_model_with_the_reason(tmp_path):
    bad = _with_file(path="adapter_hal.c", content="#pragma warning(disable: 4100)\n" + HAL_SOURCE)
    backend = Canned([bad, hal_draft()])
    record = aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", backend, consent=True)
    assert record["status"] == "draft_built" and len(backend.prompts) == 2
    assert "Your previous answer was not accepted. adapter_hal.c, line 1, holds a #pragma (rule 7)." in backend.prompts[1]
    assert "#pragma warning(disable: 4100)" in backend.prompts[1]
    assert [bool(a["check"]) for a in record["attempts"]] == [True, False]
    assert record["attempts"][0]["build"] is None and record["attempts"][1]["build"]["status"] == "ok"


@needs_msvc
def test_a_draft_that_does_not_build_goes_back_with_the_build_log(tmp_path):
    broken = hal_draft()
    broken["files"][1]["content"] = HAL_SOURCE.replace("return s_tick_ms;", "return s_tick_ms")      # no semicolon
    backend = Canned([broken, hal_draft()])
    record = aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", backend, consent=True)
    assert record["status"] == "draft_built"
    assert "The build with these files ended with status build_failed" in backend.prompts[1]
    assert "The end of the build log:" in backend.prompts[1] and "adapter_hal.c" in backend.prompts[1]
    assert [a["build"]["status"] for a in record["attempts"]] == ["build_failed", "ok"]


@needs_msvc
def test_no_draft_after_the_allowed_attempts(tmp_path):
    bad = _with_file(path="adapter_hal.c", content="#pragma once\n" + HAL_SOURCE)
    backend = Canned([bad, bad, bad])
    record = aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", backend, consent=True, max_attempts=2)
    assert record["status"] == "no_draft" and len(backend.prompts) == 2 and len(record["attempts"]) == 2
    assert record["reason"].startswith("attempt 2: adapter_hal.c, line 1, holds a #pragma")
    assert record["draft"] is None and record["build"] is None and not (tmp_path / "work" / "adapter").exists()
    with pytest.raises(aa.AdapterError, match="nothing to approve"):
        aa.approve(tmp_path / "work", "a person")


@needs_msvc
def test_an_answer_the_backend_does_not_give_is_recorded_as_that(tmp_path):
    backend = Canned([aa.BackendError("the model declined the request (stop reason refusal)")])
    record = aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", backend, consent=True)
    assert record["status"] == "backend_error" and "declined" in record["reason"]
    assert record["attempts"][0]["backend_error"] == record["reason"] and record["draft"] is None


@needs_msvc
def test_a_firmware_file_left_out_of_the_build(tmp_path):
    fw = tmp_path / "fw"
    shutil.copytree(FIX / "ok", fw)
    (fw / "Core" / "Src" / "main.c").write_text('#include "stm32f4xx_hal.h"\nint main(void) { HAL_Init(); for (;;) { } }\n',
                                                encoding="ascii")
    d = {"summary": "main.c is start-up code for the MCU; the protection file defines the entry itself.",
         "mapping": _mapping(excluded_sources=[{"path": "Core/Src/main.c", "why": "start-up code that only talks to hardware"}]),
         "files": []}
    before = _hashes(fw)
    record = aa.draft_adapter(fw, tmp_path / "work", Canned([d]), consent=True)
    assert record["status"] == "draft_built" and record["firmware"]["plain_build"]["status"] == "build_failed"
    assert record["draft"]["excluded_sources"] == ["Core/Src/main.c"] and record["draft"]["files"] == []
    assert [Path(s).name for s in record["build"]["sources"]] == ["team_bms_protect.c"]
    assert _hashes(fw) == before
    approved = aa.approve(tmp_path / "work", "a person")
    assert [Path(s).name for s in approved["build"]["sources"]] == ["team_bms_protect.c"]


@needs_msvc
def test_compiler_flags_reach_every_build_of_the_adapter(tmp_path, monkeypatch):
    """Sources saved as UTF-8 need /utf-8 on a Windows with another code page: the flags given to the draft are the
    flags of the build of the firmware alone, of every draft and of the approval, and the record names them."""
    seen = []
    real = aa.build_dut

    def build_dut(sources, include_dirs, out_dir, **kw):
        seen.append((Path(out_dir).name, kw.get("flags")))
        return real(sources, include_dirs, out_dir, **kw)

    monkeypatch.setattr(aa, "build_dut", build_dut)
    fw = tmp_path / "fw"
    shutil.copytree(FIX / "broken_hal", fw)
    src = fw / "Core" / "Src" / "team_bms_protect.c"
    src.write_bytes("/* \ubcf4\ud638 \ub85c\uc9c1: a comment saved as UTF-8 */\n".encode("utf-8") + src.read_bytes())
    flags = ["/O2", "/fp:precise", "/utf-8"]
    record = aa.draft_adapter(fw, tmp_path / "work", Canned([hal_draft()]), consent=True, flags=flags)
    assert record["status"] == "draft_built" and record["flags"] == flags
    aa.approve(tmp_path / "work", "a person")
    assert seen == [("plain_build", flags), ("draft_build", flags), ("build", flags)]
    built = json.loads((tmp_path / "work" / "build" / "build_record.json").read_text(encoding="utf-8"))
    assert "/utf-8" in built["flags"] and "/W4" in built["flags"] and "/WX" in built["flags"]
    seen.clear()
    plain = aa.draft_adapter(FIX / "broken_hal", tmp_path / "work2", Canned([hal_draft()]), consent=True)
    assert plain["flags"] is None and seen == [("plain_build", None), ("draft_build", None)]


@needs_msvc
def test_the_closed_loop_descriptor_names_the_compiler_flags_of_the_adapter(tmp_path):
    """The pre-flight of the closed loop builds the sources of the descriptor on the host. Firmware that needs a flag to
    compile at all (/utf-8) was built with it for Tier A and then refused by that pre-flight: the descriptor of an
    approved adapter now carries the flags of its builds. Without flags the descriptor is the one it was."""
    from bms_core import tier_b

    flags = ["/O2", "/fp:precise", "/utf-8"]
    aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", Canned([hal_draft()]), consent=True, flags=flags)
    record = aa.approve(tmp_path / "work", "a person")
    desc = json.loads((tmp_path / "work" / "build" / aa.DESCRIPTOR_NAME).read_text(encoding="utf-8"))
    assert desc["flags"] == flags and aa.closed_loop_descriptor(record)["flags"] == flags
    assert tier_b.descriptor_flags(desc) == (flags, None)
    aa.draft_adapter(FIX / "broken_hal", tmp_path / "work2", Canned([hal_draft()]), consent=True)
    plain = aa.approve(tmp_path / "work2", "a person")
    assert "flags" not in json.loads((tmp_path / "work2" / "build" / aa.DESCRIPTOR_NAME).read_text(encoding="utf-8"))
    assert sorted(aa.closed_loop_descriptor(plain)) == ["entry", "include_dirs", "name", "sources"]


@needs_msvc
def test_the_notes_are_in_every_request_of_a_draft_and_in_its_record(tmp_path):
    bad = _with_file(path="adapter_hal.c", content="#pragma once\n" + HAL_SOURCE)
    backend = Canned([bad, hal_draft()])
    record = aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", backend, consent=True, notes=NOTES + "\n")
    assert record["status"] == "draft_built" and len(backend.prompts) == 2
    assert all(NOTES_FRAME in prompt for prompt in backend.prompts)
    assert record["requester_notes"] == {"text": NOTES, "bytes": len(NOTES.encode("utf-8")),
                                         "sha256": hashlib.sha256(NOTES.encode("utf-8")).hexdigest()}
    # the approval keeps them: who approves, and who reads the record of the build later, sees what was asked for
    approved = aa.approve(tmp_path / "work", "a person")
    assert approved["requester_notes"] == record["requester_notes"]
    kept = json.loads((tmp_path / "work" / "build" / aa.RECORD_NAME).read_text(encoding="utf-8"))
    assert kept["requester_notes"]["text"] == NOTES and kept["approval"]["by"] == "a person"
    plain = aa.draft_adapter(FIX / "broken_hal", tmp_path / "work2", Canned([hal_draft()]), consent=True)
    assert plain["requester_notes"] is None


def test_a_flag_the_platform_sets_itself_is_refused(tmp_path):
    backend = Canned([hal_draft()])
    with pytest.raises(aa.AdapterError, match="'/W3' is set by the platform build rules"):
        aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", backend, consent=True, flags=["/O2", "/W3"])
    assert backend.prompts == []


# ------------------------------------------------------------------------------------------- approval (needs MSVC)
@pytest.fixture(scope="module")
def drafted(tmp_path_factory):
    """A drafted adapter for a copy of broken_hal in a folder of its own (the tests below change files of it)."""
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found")
    root = tmp_path_factory.mktemp("adapter_ai")
    shutil.copytree(FIX / "broken_hal", root / "fw")
    record = aa.draft_adapter(root / "fw", root / "work", Canned([hal_draft()]), consent=True)
    assert record["status"] == "draft_built"
    return root


def _copy(drafted: Path, tmp_path: Path) -> tuple[Path, Path]:
    """A private copy of the drafted state: (firmware folder, work folder), the record pointing at the copied firmware."""
    shutil.copytree(drafted / "fw", tmp_path / "fw")
    shutil.copytree(drafted / "work", tmp_path / "work")
    rec_path = tmp_path / "work" / aa.RECORD_NAME
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    rec["firmware"]["folder"] = (tmp_path / "fw").as_posix()
    rec_path.write_text(json.dumps(rec), encoding="utf-8")
    return tmp_path / "fw", tmp_path / "work"


def test_an_approval_builds_and_names_the_person(drafted, tmp_path):
    fw, work = _copy(drafted, tmp_path)
    record, built = aa.approve_build(work, "  Kim   Lead ")
    assert record["status"] == "approved" and record["approval"]["approved"] is True and record["approval"]["by"] == "Kim Lead"
    dll = Path(record["build"]["dll_path"])
    assert built.ok and dll == work / "build" / "bms_dut_v2.dll" and dll.is_file()
    ok, why = verify_build_record(dll)
    assert ok, why
    assert json.loads((work / aa.RECORD_NAME).read_text(encoding="utf-8")) == record
    assert json.loads((dll.parent / aa.RECORD_NAME).read_text(encoding="utf-8")) == record
    found = aa.adapter_of(dll)
    assert found["matches_dll"] is True and found["approval"]["by"] == "Kim Lead"
    note = aa.adapter_note(dll)
    assert note.startswith(aa.ADAPTER_NOTE) and "approved by Kim Lead" in note and "backend canned" in note
    desc = json.loads((dll.parent / aa.DESCRIPTOR_NAME).read_text(encoding="utf-8"))
    assert desc["entry"] == "bms_dut_step_v2" and desc["include_dirs"][-1] == (ROOT / "dut" / "interface").as_posix()
    assert [Path(s).name for s in desc["sources"]] == ["team_bms_protect.c", "adapter_hal.c"]
    assert all(Path(s).is_file() for s in desc["sources"]) and all(Path(i).is_dir() for i in desc["include_dirs"])
    assert {k: desc[k] for k in ("name", "entry", "sources", "include_dirs")} == aa.closed_loop_descriptor(record)


def test_an_approval_into_another_folder(drafted, tmp_path):
    _fw, work = _copy(drafted, tmp_path)
    record = aa.approve(work, "a person", out_dir=tmp_path / "elsewhere")
    assert Path(record["build"]["dll_path"]) == tmp_path / "elsewhere" / "bms_dut_v2.dll"
    assert (tmp_path / "elsewhere" / aa.RECORD_NAME).is_file() and not (work / "build").exists()


def test_an_approval_needs_a_name(drafted, tmp_path):
    _fw, work = _copy(drafted, tmp_path)
    with pytest.raises(aa.AdapterError, match="needs the name"):
        aa.approve(work, "   ")
    assert aa.read_record(work)["status"] == "draft_built"


def test_an_approval_is_refused_when_something_changed_since_the_draft(drafted, tmp_path):
    fw, work = _copy(drafted, tmp_path)
    src = work / "adapter" / "adapter_hal.c"
    original = src.read_bytes()
    src.write_bytes(original.replace(b"100U", b"200U"))
    with pytest.raises(aa.AdapterError, match="adapter_hal.c is not the one that was drafted"):
        aa.approve(work, "a person")
    src.write_bytes(original)
    (work / "adapter" / "extra.c").write_text("int extra_symbol;\n", encoding="ascii")
    with pytest.raises(aa.AdapterError, match="does not hold exactly the drafted files"):
        aa.approve(work, "a person")
    (work / "adapter" / "extra.c").unlink()
    fw_src = fw / "Core" / "Src" / "team_bms_protect.c"
    fw_src.write_bytes(fw_src.read_bytes() + b"\n/* changed */\n")
    with pytest.raises(aa.AdapterError, match="not those the adapter was drafted for"):
        aa.approve(work, "a person")
    assert aa.read_record(work)["status"] == "draft_built" and not (work / "build").exists()


def test_only_an_approved_adapter_gets_a_closed_loop_descriptor(drafted):
    with pytest.raises(aa.AdapterError, match="only an approved adapter"):
        aa.closed_loop_descriptor(aa.read_record(drafted / "work"))


def test_a_dll_knows_its_adapter_record_only_by_its_hash(drafted, tmp_path):
    _fw, work = _copy(drafted, tmp_path)
    dll = Path(aa.approve(work, "a person")["build"]["dll_path"])
    assert aa.adapter_of(dll)["matches_dll"] is True
    dll.write_bytes(dll.read_bytes() + b"\0")
    assert aa.adapter_of(dll)["matches_dll"] is False
    assert "describes another build" in aa.adapter_note(dll)
    assert aa.adapter_of(tmp_path / "nowhere" / "bms_dut_v2.dll") is None and aa.adapter_note(tmp_path / "x.dll") is None
    (dll.parent / aa.RECORD_NAME).write_text("{}", encoding="utf-8")
    assert aa.adapter_of(dll) is None
    with pytest.raises(aa.AdapterError, match="no adapter record"):
        aa.read_record(dll.parent)


@needs_msvc
def test_firmware_behind_the_adapter_is_judged_like_the_reference(drafted, tmp_path, capsys):
    """broken_hal is the reference logic plus one call into the vendor library: with the stand-in it gets the verdicts
    of the reference firmware (no FAIL), and the suite names the adapter."""
    _fw, work = _copy(drafted, tmp_path)
    dll = Path(aa.approve(work, "a person")["build"]["dll_path"])
    capsys.readouterr()
    out = tmp_path / "suite.json"
    code = main(["suite", str(SCENARIOS), "--reqset", str(REQSET), "--dut-params", str(ROOT / "dut" / "dut_params_v2.json"),
                 "--dll", str(dll), "--out", str(out)])
    printed = capsys.readouterr().out
    counts = json.loads(out.read_text(encoding="utf-8"))["counts"]
    assert code == 0 and counts.get("FAIL", 0) == 0 and counts["PASS"] >= 160, counts
    assert aa.ADAPTER_NOTE in printed and "approved by a person" in printed


@needs_msvc
def test_the_bridge_for_firmware_without_the_entry_builds(tmp_path):
    record = aa.draft_adapter(FIX / "broken_noentry", tmp_path / "work", Canned([bridge_draft()]), consent=True)
    assert record["status"] == "draft_built" and record["firmware"]["plain_build"]["status"] == "interface_failed"
    assert [Path(s).name for s in record["build"]["sources"]] == ["team_bms_protect.c", "entry_bridge.c"]


# ------------------------------------------------------------------------------------------- the command line backend
def _cli_answer(**over) -> bytes:
    answer = {"type": "result", "subtype": "success", "is_error": False, "duration_ms": 1200, "num_turns": 2,
              "result": "", "structured_output": hal_draft(), "total_cost_usd": 0.12,
              "usage": {"input_tokens": 3, "output_tokens": 400, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 9000},
              "modelUsage": {"claude-opus-5-5": {}}}
    answer.update(over)
    return json.dumps(answer).encode("utf-8")


def _fake_run(monkeypatch, stdout=b"", returncode=0, stderr=b"", raises=None) -> dict:
    seen = {}

    def run(cmd, **kw):
        seen.update(cmd=cmd, cwd_listing=sorted(p.name for p in Path(kw["cwd"]).iterdir()), **kw)
        if raises is not None:
            raise raises
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)

    monkeypatch.setattr(aa.subprocess, "run", run)
    return seen


def test_the_command_line_backend_gives_the_tool_no_tools_no_session_and_no_api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-key")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "token")
    seen = _fake_run(monkeypatch, _cli_answer())
    backend = aa.ClaudeCliBackend(executable="claude-test", model="opus")
    assert backend.problem() is None
    draft, info = backend.draft("the system text", "the prompt \u00e9", {"type": "object"})
    assert draft == hal_draft()
    assert info["models"] == ["claude-opus-5-5"] and info["estimated_cost_usd"] == 0.12 and info["usage"]["output_tokens"] == 400
    cmd = seen["cmd"]
    assert cmd[0] == "claude-test" and cmd[1] == "-p"
    for flag, value in (("--output-format", "json"), ("--model", "opus"), ("--tools", ""), ("--permission-mode", "dontAsk"),
                        ("--system-prompt", "the system text"), ("--json-schema", '{"type":"object"}')):
        assert cmd[cmd.index(flag) + 1] == value
    assert "--no-session-persistence" in cmd and "--safe-mode" in cmd and "--strict-mcp-config" in cmd
    assert "the prompt \u00e9" not in cmd and seen["input"] == "the prompt \u00e9".encode("utf-8")       # the prompt goes in by stdin
    assert "ANTHROPIC_API_KEY" not in seen["env"] and "ANTHROPIC_AUTH_TOKEN" not in seen["env"]
    assert seen["cwd_listing"] == [] and not Path(seen["cwd"]).exists()        # an empty folder, removed afterwards
    assert seen["timeout"] == aa.CLI_TIMEOUT_S and seen["capture_output"] is True


def test_the_command_line_backend_reports_what_went_wrong(monkeypatch):
    backend = aa.ClaudeCliBackend(executable="claude-test")
    _fake_run(monkeypatch, b"not json", returncode=1, stderr=b"Not logged in")
    with pytest.raises(aa.BackendError, match="exit code 1 and no JSON answer: Not logged in"):
        backend.draft("s", "p", {})
    _fake_run(monkeypatch, _cli_answer(is_error=True, result="Credit balance is too low"))
    with pytest.raises(aa.BackendError, match="reported an error: Credit balance is too low"):
        backend.draft("s", "p", {})
    _fake_run(monkeypatch, _cli_answer(structured_output=None, result="I cannot help with that."))
    with pytest.raises(aa.BackendError, match="no structured output"):
        backend.draft("s", "p", {})
    _fake_run(monkeypatch, raises=subprocess.TimeoutExpired("claude", 5))
    with pytest.raises(aa.BackendError, match="gave no answer within"):
        backend.draft("s", "p", {})
    _fake_run(monkeypatch, raises=OSError("cannot start"))
    with pytest.raises(aa.BackendError, match="could not be started"):
        backend.draft("s", "p", {})


def test_the_command_line_backend_reads_an_answer_given_as_text(monkeypatch):
    _fake_run(monkeypatch, _cli_answer(structured_output=None, result=json.dumps(hal_draft())))
    assert aa.ClaudeCliBackend(executable="claude-test").draft("s", "p", {})[0] == hal_draft()


def test_the_command_line_backend_says_when_the_tool_is_missing(monkeypatch):
    monkeypatch.setattr(aa.shutil, "which", lambda _name: None)
    backend = aa.ClaudeCliBackend()
    assert "not installed" in backend.problem()
    with pytest.raises(aa.BackendError, match="not installed"):
        backend.draft("s", "p", {})
    assert backend.describe()["backend"] == "claude_cli" and "logged in" in backend.describe()["account"]


# ----------------------------------------------------------------- a PDF as its pages for the command line backend
def _cli_stream(**over) -> bytes:
    """What the tool writes for a stream-json request: lines of its own, then the result."""
    lines = [{"type": "system", "subtype": "init", "model": "claude-opus-5-5"},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": "..."}]}},
             json.loads(_cli_answer(**over))]
    return ("\n".join(json.dumps(line) for line in lines) + "\n").encode("utf-8")


def _pdf_attachments() -> list:
    return [{"name": "documents/manual.pdf", "media_type": "application/pdf", "data": b"%PDF-1.7 the pages of a manual",
             "pages": 2, "sha256": "x"},
            {"name": "documents/errata.pdf", "media_type": "application/pdf", "data": b"%PDF-1.4 one more page",
             "pages": 1, "sha256": "y"}]


def test_the_command_line_backend_hands_a_pdf_over_as_a_document_of_the_user_message(monkeypatch):
    """Since 2026-11-23 the command line backend takes a PDF as its pages too, on the logged-in account: the request
    is one user message in the tool's stream-json form, a document block for every PDF in front of the text, and the
    answer is the result line of the tool's stream. The tool still gets no tools, no session and no API key."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-key")
    usage = {"input_tokens": 3, "output_tokens": 400, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 9000}
    seen = _fake_run(monkeypatch, _cli_stream(usage=usage))
    backend = aa.ClaudeCliBackend(executable="claude-test", model="opus")
    assert backend.takes_pdf_pages is True and backend.max_pdf_bytes == aa.CLI_MAX_PDF_BYTES
    attachments = _pdf_attachments()
    draft, info = backend.draft("the system text", "the prompt é", {"type": "object"}, attachments=attachments)
    assert draft == hal_draft() and info["pdf_pages"] == 3 and info["usage"]["cache_creation_input_tokens"] == 9000
    cmd = seen["cmd"]
    for flag, value in (("--input-format", "stream-json"), ("--output-format", "stream-json"), ("--model", "opus"),
                        ("--tools", ""), ("--permission-mode", "dontAsk"), ("--system-prompt", "the system text"),
                        ("--json-schema", '{"type":"object"}')):
        assert cmd[cmd.index(flag) + 1] == value
    assert "--verbose" in cmd and "--no-session-persistence" in cmd and "--safe-mode" in cmd and "--strict-mcp-config" in cmd
    assert cmd.count("--output-format") == 1 and "ANTHROPIC_API_KEY" not in seen["env"]
    assert seen["cwd_listing"] == [] and not Path(seen["cwd"]).exists()
    sent = seen["input"].decode("utf-8")
    assert sent.endswith("\n") and sent.count("\n") == 1                                  # one line, one message
    message = json.loads(sent)
    assert message["type"] == "user" and message["parent_tool_use_id"] is None and message["message"]["role"] == "user"
    first, second, text = message["message"]["content"]
    assert text == {"type": "text", "text": "the prompt é"}
    for block, attachment in zip((first, second), attachments):
        assert block == {"type": "document", "title": attachment["name"],
                         "source": {"type": "base64", "media_type": "application/pdf",
                                    "data": base64.standard_b64encode(attachment["data"]).decode("ascii")}}
    # a request without such a PDF goes as before: the prompt as text, one JSON object back
    seen = _fake_run(monkeypatch, _cli_answer())
    assert backend.draft("the system text", "the prompt", {"type": "object"})[0] == hal_draft()
    assert seen["input"] == b"the prompt" and "--input-format" not in seen["cmd"] and "--verbose" not in seen["cmd"]
    assert seen["cmd"][seen["cmd"].index("--output-format") + 1] == "json"


def test_the_command_line_backend_takes_no_answer_that_was_made_without_the_pages(monkeypatch):
    """The documentation of the tool does not describe documents in this input, so the backend checks what came back:
    a tool that counted fewer input tokens than the pages alone need did not hand them to the model, and a draft made
    without them would name registers from memory. Such an answer is refused, like a stream without a result."""
    backend = aa.ClaudeCliBackend(executable="claude-test")
    few = {"input_tokens": 3, "output_tokens": 400, "cache_read_input_tokens": 500, "cache_creation_input_tokens": 700}
    _fake_run(monkeypatch, _cli_stream(usage=few))
    with pytest.raises(aa.BackendError, match=r"counted 1203 input tokens for a request with 3 page\(s\) of PDF, fewer than "
                                              r"the pages alone need \(1000 a page\): the pages did not reach the model"):
        backend.draft("s", "p", {}, attachments=_pdf_attachments())
    enough = dict(few, cache_creation_input_tokens=aa.CLI_MIN_TOKENS_PER_PAGE * 3)
    _fake_run(monkeypatch, _cli_stream(usage=enough))
    assert backend.draft("s", "p", {}, attachments=_pdf_attachments())[0] == hal_draft()
    _fake_run(monkeypatch, b'{"type":"system","subtype":"init"}\nnot json\n', returncode=1, stderr=b"unknown content block")
    with pytest.raises(aa.BackendError, match="exit code 1 and no result for a request with PDF pages .*unknown content block"):
        backend.draft("s", "p", {}, attachments=_pdf_attachments())
    _fake_run(monkeypatch, _cli_stream(is_error=True, result="Prompt is too long"))
    with pytest.raises(aa.BackendError, match="reported an error: Prompt is too long"):
        backend.draft("s", "p", {}, attachments=_pdf_attachments())


def test_the_command_line_backend_takes_only_as_many_bytes_of_pdfs_as_go_through_its_input(monkeypatch):
    seen = _fake_run(monkeypatch, _cli_stream())
    backend = aa.ClaudeCliBackend(executable="claude-test")
    backend.max_pdf_bytes = 40
    with pytest.raises(aa.BackendError, match="the PDFs of the request hold 52 bytes, and the claude command line tool takes "
                                              "at most 40 as pages with one request"):
        backend.draft("s", "p", {}, attachments=_pdf_attachments())
    assert seen == {}                                                   # the tool was not started
    assert 7_000_000 <= aa.CLI_MAX_PDF_BYTES <= 7_500_000               # under the 10 MB of piped input, in base64


# ------------------------------------------------------------------------------------------- the API backend
class _Stream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def get_final_message(self):
        return self.message


class _Client:
    """Stands in for anthropic.Anthropic(): client.beta.messages.stream(**request)."""

    def __init__(self, message=None, raises=None):
        self.requests, self.message, self.raises = [], message, raises
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **request):
        self.requests.append(request)
        if self.raises is not None:
            raise self.raises
        return _Stream(self.message)


def _message(text: str, stop_reason: str = "end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, model="claude-opus-5-5",
                           content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
                           usage=SimpleNamespace(input_tokens=9000, output_tokens=500, cache_read_input_tokens=0,
                                                 cache_creation_input_tokens=0))


def test_the_api_backend_asks_for_adaptive_thinking_json_of_the_schema_and_the_refusal_fallback():
    client = _Client(_message(json.dumps(hal_draft())))
    backend = aa.AnthropicApiBackend(client=client)
    assert backend.problem() is None and backend.model == "claude-opus-5-5"
    draft, info = backend.draft("the system text", "the prompt", aa.DRAFT_SCHEMA)
    assert draft == hal_draft() and info["stop_reason"] == "end_turn" and info["usage"]["output_tokens"] == 500
    (request,) = client.requests
    assert request["model"] == "claude-opus-5-5" and request["system"] == "the system text"
    assert request["messages"] == [{"role": "user", "content": "the prompt"}]
    assert request["thinking"] == {"type": "adaptive"}
    assert request["output_config"] == {"effort": "high", "format": {"type": "json_schema", "schema": aa.DRAFT_SCHEMA}}
    assert request["betas"] == ["server-side-fallback-2026-07-01"] and request["fallbacks"] == "default"
    assert request["max_tokens"] == 64000 and "temperature" not in request and "budget_tokens" not in str(request)


def test_the_api_backend_reports_a_refusal_a_cut_off_answer_and_text_that_is_no_json():
    with pytest.raises(aa.BackendError, match="declined the request"):
        aa.AnthropicApiBackend(client=_Client(_message("", "refusal"))).draft("s", "p", {})
    with pytest.raises(aa.BackendError, match="cut off at 64000 output tokens"):
        aa.AnthropicApiBackend(client=_Client(_message("{", "max_tokens"))).draft("s", "p", {})
    with pytest.raises(aa.BackendError, match="no JSON object"):
        aa.AnthropicApiBackend(client=_Client(_message("Here is the adapter."))).draft("s", "p", {})


def test_the_api_backend_passes_on_errors_that_are_not_the_sdk_s():
    with pytest.raises(ZeroDivisionError):
        aa.AnthropicApiBackend(client=_Client(raises=ZeroDivisionError())).draft("s", "p", {})


def test_the_api_backend_says_what_is_missing(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(aa.Path, "home", classmethod(lambda cls: Path("Z:/no/such/home")))
    problem = aa.AnthropicApiBackend().problem()
    assert problem is not None and ("anthropic package is not installed" in problem or "no credentials" in problem)
    with pytest.raises(aa.BackendError):
        aa.AnthropicApiBackend().draft("s", "p", {})


# ------------------------------------------------------------------------------------------- the commands
def test_the_draft_command_does_not_start_without_consent(tmp_path, capsys, monkeypatch):
    backend = Canned([hal_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    code = main(["adapter-draft", str(FIX / "broken_hal"), "--work", str(tmp_path / "work")])
    err = capsys.readouterr().err
    assert code == 2 and "--send-sources" in err and "Anthropic" in err
    assert backend.prompts == [] and not (tmp_path / "work").exists()
    assert main(["adapter-draft", str(tmp_path / "missing"), "--send-sources"]) == 2
    assert "is not a folder" in capsys.readouterr().err


def test_the_draft_command_names_a_backend_that_cannot_be_used(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: Canned([], problem="the tool is not installed"))
    code = main(["adapter-draft", str(FIX / "broken_hal"), "--send-sources", "--work", str(tmp_path / "work")])
    assert code == 2 and "the backend 'cli' cannot be used: the tool is not installed" in capsys.readouterr().err


@needs_msvc
def test_the_draft_and_approve_commands(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: Canned([hal_draft()]))
    work = tmp_path / "work"
    code = main(["adapter-draft", str(FIX / "broken_hal"), "--send-sources", "--work", str(work), "--period-ms", "100",
                 "--flags", "/O2 /fp:precise /utf-8"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "a draft built" in out and "adapter-approve" in out and "stand-in stand_ins/stm32f4xx_hal.h: HAL_GetTick" in out
    assert "attempt 1: build ok" in out and "lines to read first" in out
    assert aa.read_record(work)["flags"] == ["/O2", "/fp:precise", "/utf-8"]
    code = main(["adapter-approve", str(work), "--by", "a person"])
    out = capsys.readouterr().out
    assert code == 0 and "adapter approved by a person" in out and "run-b" in out and aa.ADAPTER_NOTE in out
    assert (work / "build" / "bms_dut_v2.dll").is_file()
    assert main(["adapter-approve", str(tmp_path / "empty"), "--by", "a person"]) == 2
    assert "cannot be read as an adapter record" in capsys.readouterr().err


@needs_msvc
def test_the_draft_command_takes_notes_as_text_or_from_a_file(tmp_path, capsys, monkeypatch):
    backends = []

    def backend_by_name(name, model=None):
        backends.append(Canned([hal_draft()]))
        return backends[-1]

    monkeypatch.setattr(aa, "backend_by_name", backend_by_name)
    fw = str(FIX / "broken_hal")
    code = main(["adapter-draft", fw, "--send-sources", "--work", str(tmp_path / "w1"), "--notes", NOTES])
    out = capsys.readouterr().out
    assert code == 0, out
    assert f"notes of the requester in every request (rule 13): {len(NOTES)} bytes" in out
    assert aa.read_record(tmp_path / "w1")["requester_notes"]["text"] == NOTES and NOTES_FRAME in backends[-1].prompts[0]
    notes_file = tmp_path / "notes.txt"                      # with a byte order mark and the line ends of Windows
    notes_file.write_bytes(b"\xef\xbb\xbf" + NOTES.replace("\n", "\r\n").encode("utf-8") + b"\r\n")
    code = main(["adapter-draft", fw, "--send-sources", "--work", str(tmp_path / "w2"), "--notes-file", str(notes_file)])
    out = capsys.readouterr().out
    assert code == 0, out
    assert aa.read_record(tmp_path / "w2")["requester_notes"] == aa.read_record(tmp_path / "w1")["requester_notes"]
    assert NOTES_FRAME in backends[-1].prompts[0]
    # a file that is not there and notes that cannot be sent as they are: the command does not start
    code = main(["adapter-draft", fw, "--send-sources", "--work", str(tmp_path / "w3"), "--notes-file", str(tmp_path / "none.txt")])
    assert code == 2 and "cannot be read as UTF-8 text" in capsys.readouterr().err
    code = main(["adapter-draft", fw, "--send-sources", "--work", str(tmp_path / "w3"), "--notes", "a\x07b"])
    assert code == 2 and "control character" in capsys.readouterr().err
    assert not (tmp_path / "w3").exists() and backends[-1].prompts == []
    # without notes the command says nothing about them
    code = main(["adapter-draft", fw, "--send-sources", "--work", str(tmp_path / "w4")])
    out = capsys.readouterr().out
    assert code == 0 and "notes of the requester" not in out and aa.read_record(tmp_path / "w4")["requester_notes"] is None


@needs_msvc
def test_the_draft_command_chooses_the_flags_for_sources_saved_as_utf8(tmp_path, capsys, monkeypatch):
    """Without --flags the command looks at the encoding of the files: sources saved as UTF-8 with a character outside
    ASCII get /utf-8 for every build of the adapter, and the approval hands the flags on to the closed loop."""
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: Canned([hal_draft()]))
    fw = tmp_path / "fw"
    shutil.copytree(FIX / "broken_hal", fw)
    src = fw / "Core" / "Src" / "team_bms_protect.c"
    src.write_bytes("/* 보호 로직: a comment saved as UTF-8 */\n".encode("utf-8") + src.read_bytes())
    code = main(["adapter-draft", str(fw), "--send-sources", "--work", str(tmp_path / "work")])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "the sources are saved as UTF-8 with characters outside ASCII: every build uses /O2 /fp:precise /utf-8" in out
    assert aa.read_record(tmp_path / "work")["flags"] == ["/O2", "/fp:precise", "/utf-8"]
    assert main(["adapter-approve", str(tmp_path / "work"), "--by", "a person"]) == 0
    capsys.readouterr()
    desc = json.loads((tmp_path / "work" / "build" / aa.DESCRIPTOR_NAME).read_text(encoding="utf-8"))
    assert desc["flags"] == ["/O2", "/fp:precise", "/utf-8"]
    # flags given on the command line are taken as they are, and ASCII sources keep the builder's defaults
    code = main(["adapter-draft", str(fw), "--send-sources", "--work", str(tmp_path / "work2"), "--flags", "/O1 /utf-8"])
    out = capsys.readouterr().out
    assert code == 0 and "the sources are saved as UTF-8" not in out
    assert aa.read_record(tmp_path / "work2")["flags"] == ["/O1", "/utf-8"]
    code = main(["adapter-draft", str(FIX / "broken_hal"), "--send-sources", "--work", str(tmp_path / "work3")])
    out = capsys.readouterr().out
    assert code == 0 and "the sources are saved as UTF-8" not in out and aa.read_record(tmp_path / "work3")["flags"] is None


@needs_msvc
def test_the_draft_command_returns_3_when_no_draft_builds(tmp_path, capsys, monkeypatch):
    bad = _with_file(path="adapter_hal.c", content="#pragma once\n" + HAL_SOURCE)
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: Canned([bad]))
    code = main(["adapter-draft", str(FIX / "broken_hal"), "--send-sources", "--work", str(tmp_path / "work"), "--attempts", "1"])
    out = capsys.readouterr().out
    assert code == 3 and "no adapter: attempt 1: adapter_hal.c, line 1, holds a #pragma" in out
    assert "not a FAIL of the firmware" in out


def test_a_report_finds_the_record_of_drafted_files_kept_in_a_folder_named_like_the_adapter_folder(tmp_path):
    # a draft may keep its files in a folder of its own named adapter (two drafts of 2026-11-21 wrote adapter/adapter/):
    # the look-up of a closed-loop run goes on to the work folder above that folder instead of stopping at it
    work = tmp_path / "work"
    fw = tmp_path / "fw" / "pack_host.c"
    drafted = work / aa.ADAPTER_DIR / "adapter" / "dut_entry.c"
    for f in (fw, drafted):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("/* a source */\n", encoding="ascii")
    sources = [fw.as_posix(), drafted.as_posix()]
    record = {"schema": aa.RECORD_SCHEMA, "status": "approved",
              "approval": {"approved": True, "by": "a person", "utc": "2026-11-21T13:05:09+00:00"},
              "backend": {"backend": "claude_cli", "model": "opus"}, "draft": {"mapping": {}}, "build": {"sources": sources}}
    (work / aa.RECORD_NAME).write_text(json.dumps(record), encoding="utf-8")
    note = aa.report_note({"dll": None, "dll_sha256": None, "sources": sources})
    assert note is not None and note.startswith("firmware behind a host adapter that a language model drafted and a person "
                                                "approved on 2026-11-21 (backend claude_cli, model opus)")
    assert "This run compiled other sources" not in note
    # the nearest folder of that name with a record beside it is the one: a record of another work folder further up
    # is not taken while a nearer one exists, and without any record there is no note
    outer = dict(record, approval=dict(record["approval"], by="someone else"))
    (tmp_path / aa.RECORD_NAME).write_text(json.dumps(outer), encoding="utf-8")
    assert aa.report_note({"dll": None, "dll_sha256": None, "sources": sources}) == note
    (work / aa.RECORD_NAME).unlink()
    (tmp_path / aa.RECORD_NAME).unlink()
    assert aa.report_note({"dll": None, "dll_sha256": None, "sources": sources}) is None


# ------------------------------------------------------------------------------------------- the compiler of the builds
# Since 2026-11-23 the builds of an adapter are made with MSVC, as before, or with the clang of llvm-mingw
# (toolchain "clang"), for a PC without MSVC. Without the clang of llvm-mingw the tests that build with it skip.
HAVE_CLANG = dbc.find_clang() is not None
needs_clang = pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")


def _no_msvc(*_args, **_kwargs):
    raise AssertionError("a build of an adapter that is built with clang called the MSVC builder")


def _compiler(dll: Path) -> str:
    """The compiler the build record next to a DLL names."""
    return json.loads((Path(dll).parent / "build_record.json").read_text(encoding="utf-8"))["compiler"]["name"]


def test_rule_7_names_the_compiler_that_builds_the_draft(tmp_path):
    """The request of a draft that is built with clang differs from the request for MSVC in rule 7 and nowhere else;
    a compiler the platform does not have is refused before anything is sent or written."""
    assert aa.rules_for("msvc") is aa.RULES and aa.RULES.count(aa._RULE_7["msvc"]) == 1
    clang = aa.rules_for("clang")
    assert "7. C only, as clang compiles it for Windows" in clang and "as MSVC compiles it" not in clang
    assert "Write for MSVC as well: it compiles the same files with /W4 /WX /TC on another PC" in " ".join(clang.split())
    assert clang.replace(aa._RULE_7["clang"], aa._RULE_7["msvc"]) == aa.RULES
    plain = aa.build_prompt(FIX / "broken_hal", None)
    assert plain == aa.build_prompt(FIX / "broken_hal", None, toolchain="msvc") and aa.RULES in plain
    with_clang = aa.build_prompt(FIX / "broken_hal", None, toolchain="clang")
    assert clang in with_clang and with_clang.replace(aa._RULE_7["clang"], aa._RULE_7["msvc"]) == plain
    backend = Canned([hal_draft()])
    for call in (lambda: aa.rules_for("gcc"), lambda: aa.record_toolchain({"toolchain": "gcc"}),
                 lambda: aa.draft_adapter(FIX / "broken_hal", tmp_path / "never", backend, consent=True, toolchain="gcc")):
        with pytest.raises(aa.AdapterError, match="unknown toolchain 'gcc'"):
            call()
    assert backend.prompts == [] and not (tmp_path / "never").exists()
    assert aa.record_toolchain(None) == aa.record_toolchain({}) == aa.record_toolchain({"toolchain": None}) == "msvc"
    assert aa.record_toolchain({"toolchain": "clang"}) == "clang"


@needs_msvc
def test_the_record_of_a_draft_that_is_built_with_msvc_names_no_compiler(tmp_path):
    """A draft that is built with MSVC has the record it had: no new key, the keys in their order."""
    record = aa.draft_adapter(FIX / "broken_hal", tmp_path / "work", Canned([hal_draft()]), consent=True)
    assert record["status"] == "draft_built" and "toolchain" not in record and aa.record_toolchain(record) == "msvc"
    assert list(record)[-1] == "approval" and _compiler(record["build"]["dll_path"]).startswith("MSVC cl ")


@needs_clang
def test_a_draft_that_is_built_with_clang_is_approved_and_built_with_clang(tmp_path, monkeypatch):
    """Every build of an adapter whose draft is built with clang is made with clang: the firmware alone, the draft
    and the approval. The MSVC builder is not called, rule 7 of the request names clang, and the record keeps it."""
    monkeypatch.setattr(aa, "build_dut", _no_msvc)
    shutil.copytree(FIX / "broken_hal", tmp_path / "fw")
    before = _hashes(tmp_path / "fw")
    backend = Canned([hal_draft()])
    record = aa.draft_adapter(tmp_path / "fw", tmp_path / "work", backend, consent=True, toolchain="clang")
    assert record["status"] == "draft_built", record["reason"]
    assert record["toolchain"] == "clang" and list(record)[-1] == "toolchain" and aa.record_toolchain(record) == "clang"
    assert record["firmware"]["plain_build"]["status"] == "build_failed"      # the vendor header is missing for clang too
    assert aa._RULE_7["clang"] in backend.prompts[0] and aa._RULE_7["msvc"] not in backend.prompts[0]
    for folder in ("plain_build", "draft_build"):
        built = json.loads((tmp_path / "work" / folder / "build_record.json").read_text(encoding="utf-8"))
        assert built["builder"]["module"] == "bms_core.dut_build_clang" and built["compiler"]["name"].startswith("clang ")
    assert json.loads((tmp_path / "work" / aa.RECORD_NAME).read_text(encoding="utf-8")) == record
    record, built = aa.approve_build(tmp_path / "work", "a tester")
    assert built.ok and record["status"] == "approved" and record["toolchain"] == "clang"
    dll = Path(record["build"]["dll_path"])
    assert verify_build_record(dll)[0] and _compiler(dll).startswith("clang ")
    assert aa.adapter_of(dll)["matches_dll"] is True and "approved by a tester" in aa.adapter_note(dll)
    assert aa.closed_loop_descriptor(record)["sources"] == record["build"]["sources"]
    assert _hashes(tmp_path / "fw") == before


@needs_clang
@needs_msvc
def test_the_clang_build_of_a_drafted_adapter_logs_what_its_msvc_build_logs(tmp_path):
    """The same drafted files built with MSVC and with clang: the Tier A logs of generated scenarios of every channel
    are equal bit for bit (NaN equals NaN), as they were for the fourteen recorded drafts on 2026-11-23."""
    import numpy as np

    from bms_core.dut_config import derive_dut_config
    from bms_core.generator import generate
    from bms_core.harness_a import DutConfig, DutDll, run_sequence
    from bms_core.requirements import load_requirement_set, oracle_view
    from bms_core.scenarios import realise_tier_a
    dlls = {}
    for toolchain in ("msvc", "clang"):
        record = aa.draft_adapter(FIX / "broken_hal", tmp_path / toolchain, Canned([hal_draft()]), consent=True,
                                  **({} if toolchain == "msvc" else {"toolchain": toolchain}))
        assert record["status"] == "draft_built", record["reason"]
        dlls[toolchain] = DutDll(record["build"]["dll_path"], interface="v2")
    assert dlls["msvc"].sha256 != dlls["clang"].sha256
    rs = load_requirement_set(REQSET)
    cfg_dict = derive_dut_config(rs, temperature_c=25.0, np_cells=4)
    cfg = DutConfig.from_flat(cfg_dict["thresholds"], cfg_dict["delays"])
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")]
    reqs += [oracle_view(rs.by_id("REQ-FS-INPUT-01"))]
    by_id = {r["id"]: r for r in reqs}
    specs = generate(reqs)[::5]                      # every fifth generated scenario: each channel is among them
    assert len(specs) >= 30
    for spec in specs:
        stim = realise_tier_a(spec, by_id)
        a = run_sequence(dlls["msvc"], cfg, stim, ts_s=rs.ts_s)
        b = run_sequence(dlls["clang"], cfg, stim, ts_s=rs.ts_s)
        assert set(a) == set(b)
        for col in a:
            if a[col] is None or b[col] is None:
                assert a[col] is None and b[col] is None, (spec.id, col)
                continue
            x, y = np.asarray(a[col]), np.asarray(b[col])
            assert x.shape == y.shape, (spec.id, col)
            if x.dtype.kind == "f" or y.dtype.kind == "f":
                xf, yf = x.astype(np.float64), y.astype(np.float64)
                same = (np.isnan(xf) & np.isnan(yf)) | ((xf == yf) & (np.signbit(xf) == np.signbit(yf)))
                assert bool(np.all(same)), (spec.id, col)
            else:
                assert np.array_equal(x, y), (spec.id, col)


@needs_clang
def test_the_draft_and_approve_commands_build_with_clang_when_asked(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: Canned([hal_draft()]))
    monkeypatch.setattr(aa, "build_dut", _no_msvc)
    work = tmp_path / "work"
    code = main(["adapter-draft", str(FIX / "broken_hal"), "--send-sources", "--work", str(work), "--toolchain", "clang"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "every build of this adapter is made with clang" in out and "builds of this adapter: clang" in out
    assert "a draft built" in out and aa.read_record(work)["toolchain"] == "clang"
    code = main(["adapter-approve", str(work), "--by", "a person"])
    out = capsys.readouterr().out
    assert code == 0 and "adapter approved by a person" in out, out
    assert _compiler(work / "build" / "bms_dut_v2.dll").startswith("clang ")


# ------------------------------------------------------------------------------------------- a PDF for the API backend
def test_the_api_backend_sends_a_pdf_as_a_document_in_front_of_the_text():
    """The Claude API reads a PDF itself: a PDF that is sent as its pages is a document block in front of the text,
    in base64 and under the name the text gives it. Everything else of the request is what it is without one. (Until
    the evening of 2026-11-23 this test also said that the command line backend takes text only; it takes such a PDF
    too since then, and the tests of that backend say how.)"""
    client = _Client(_message(json.dumps(hal_draft())))
    backend = aa.AnthropicApiBackend(client=client)
    assert backend.takes_pdf_pages is True and getattr(backend, "max_pdf_bytes", None) is None
    pdf = b"%PDF-1.7 the pages of a manual"
    attachments = [{"name": "documents/manual.pdf", "media_type": "application/pdf", "data": pdf, "pages": 2, "sha256": "x"}]
    draft, _info = backend.draft("the system text", "the prompt", aa.DRAFT_SCHEMA, attachments=attachments)
    assert draft == hal_draft()
    (request,) = client.requests
    (message,) = request["messages"]
    document, text = message["content"]
    assert message["role"] == "user" and text == {"type": "text", "text": "the prompt"}
    assert document == {"type": "document", "title": "documents/manual.pdf",
                        "source": {"type": "base64", "media_type": "application/pdf",
                                   "data": base64.standard_b64encode(pdf).decode("ascii")}}
    plain = backend.request("the system text", "the prompt", aa.DRAFT_SCHEMA)
    assert plain["messages"] == [{"role": "user", "content": "the prompt"}]
    assert {k: v for k, v in request.items() if k != "messages"} == {k: v for k, v in plain.items() if k != "messages"}
