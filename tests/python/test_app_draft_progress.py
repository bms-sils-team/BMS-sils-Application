"""The draft of an adapter runs beside page ② and the page shows the step it is in (asked for by the lead on 2026-11-24),
headless with Streamlit AppTest.

The page used to stand still behind a spinner that said "one to three minutes"; a draft of real firmware took a
quarter of an hour. The draft now runs in a thread of the server, and the tab "Host MCU adapter" shows the step the
draft is in, the attempt as "attempt k of n", the time since the start and since the step began, and the steps before
it. It shows no percentage, because how long the model takes is not known. No test calls a model: the backend is a
canned answer that waits at one of its calls until the test lets it go.

A script that runs without a browser (AppTest) has nothing that draws a fragment again, so a page run that finds a
draft running waits for its end there; that is what tests/python/test_app_adapter.py and the other files of the page
run with. The tests of this file set BMS_SILS_DRAFT_WAIT=0, which is what a browser gets.

Expectations:

* a click starts the draft and the page comes back at once: the step in words, "attempt 1 of 3", both times, the
  steps before, no percentage, the button greyed, nothing of a draft or an approval, and the head of part 4 of the
  page says that a draft is being made (the line of the four parts said it until 2026-12-02);
* no second draft of the copy can be started, in this session or in another one of the server, another page can be
  opened while the draft runs, and the tab shows the draft again afterwards;
* when the draft has ended the page shows what it showed before this change: the draft, its mapping and the approval;
* a draft that needs two attempts names the first one as not accepted, with the reason;
* a draft that fails after its last attempt, and one that cannot be asked at all, end with the reason and no adapter;
* while an adapter is drafted again, the runs of the build approved before are blocked and the run page says why.

Builds need MSVC x64; without it these tests are skipped.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core import adapter_ai as aa  # noqa: E402
from test_app_adapter import (HAL_HEADER, Canned, _attached, _button, _draft, _heads, _sha12, _team_folder, _texts,  # noqa: E402,F401
                              msvc, ui)

NOT_C = "#ifndef X_H\n#define X_H\nthis is not C\n#endif\n"
PATIENCE_S = 180.0                    # the longest a test waits for a build or for a thread


class Held(Canned):
    """A canned backend that waits at its call number ``hold_at`` until the test lets it go."""

    def __init__(self, answers, hold_at: int = 1):
        super().__init__(answers)
        self.hold_at, self.calls = hold_at, 0
        self.entered, self.release = threading.Event(), threading.Event()

    def draft(self, system, prompt, schema):
        self.calls += 1
        if self.calls == self.hold_at:
            self.entered.set()
            self.release.wait(PATIENCE_S)
        return super().draft(system, prompt, schema)


@pytest.fixture
def held(monkeypatch):
    """Makes the backend of the page a Held one; whatever a test leaves waiting is let go and ended afterwards."""
    monkeypatch.setenv("BMS_SILS_DRAFT_WAIT", "0")
    made = []

    def make(answers, hold_at: int = 1) -> Held:
        backend = Held(answers, hold_at)
        made.append(backend)
        monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
        return backend

    yield make
    for backend in made:
        backend.release.set()
    for thread in threading.enumerate():
        if thread.name == "adapter-draft":
            thread.join(PATIENCE_S)


def _job(at) -> dict | None:
    work = str(Path(at.session_state["team_fw"]["folder"]) / "adapter_ai")
    return at.session_state["adapter_drafts"].get(work)


def _steps_before(at) -> list[str]:
    tables = [d.value for d in at.dataframe if "step before" in getattr(d.value, "columns", [])]
    return [str(s) for s in tables[0]["step before"]] if tables else []


def _click_draft(at) -> None:
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception


def _end(at, backend) -> None:
    """Let the draft go on, wait for its thread and draw the page again."""
    job = _job(at)
    backend.release.set()
    job["thread"].join(PATIENCE_S)
    assert job["done"]
    at.run()
    assert not at.exception, at.exception


def test_a_running_draft_shows_its_step_and_the_time_and_the_page_is_free(tmp_path, ui, msvc, held):
    backend = held([_draft()])
    folder = _team_folder(tmp_path)
    at = _attached(tmp_path, folder)
    _click_draft(at)                                        # comes back while the draft runs
    job = _job(at)
    assert job is not None and not job["done"]
    assert at.session_state["team_fw"]["adapter"]["record"] is None
    assert backend.entered.wait(PATIENCE_S)                 # the firmware alone is built and the model is asked
    at.run()
    assert not at.exception, at.exception
    shown = _texts(at.info)
    assert "**A draft is being made.** Started at " in shown and " ago." in shown
    assert "Now: attempt 1 of 3: asking canned (none) (for " in shown
    assert "%" not in shown and "No percentage is shown" in _texts(at.caption)
    before = _steps_before(at)
    assert before[0] == "getting the files of the copy ready"
    assert before[1] == "building the firmware alone (what it lacks on a PC goes into the request)" and len(before) == 2
    assert _button(at, "Draft an adapter").disabled
    assert not [b for b in at.button if b.label.startswith("Approve and build")]
    assert "A draft built" not in _texts(at.success) and not _texts(at.error)
    assert _heads(at)["4 · Check and build"] == "a draft is being made"

    other = _attached(tmp_path, folder)                     # another session with the same copy finds the draft
    assert _job(other) is job and "Now: attempt 1 of 3: asking canned (none) (for " in _texts(other.info)
    assert _button(other, "Draft an adapter").disabled      # and can start no second one into the same folder
    assert backend.calls == 1 and [t.name for t in threading.enumerate()].count("adapter-draft") == 1

    at.sidebar.radio[0].set_value("① Pack & cell").run()    # another page: the draft goes on
    assert not at.exception, at.exception
    assert _job(at) is job and not job["done"] and "A draft is being made." not in _texts(at.info)
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    assert not at.exception, at.exception
    assert "Now: attempt 1 of 3: asking canned (none) (for " in _texts(at.info)
    assert _button(at, "Draft an adapter").disabled

    _end(at, backend)                                       # the page of before this change: the draft and the approval
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built" and len(record["attempts"]) == 1 and backend.calls == 1
    assert "A draft built" in _texts(at.success) and "A draft is being made." not in _texts(at.info)
    assert "a stand-in header replaces it" in _texts(at.markdown)
    assert _button(at, "Approve and build with the adapter").disabled          # no name yet
    assert at.session_state["adapter_drafts"] == {}
    assert _heads(at)["4 · Check and build"] == "a draft built: read it, then approve it"


def test_a_draft_that_needs_two_attempts_names_the_first_one_with_its_reason(tmp_path, ui, msvc, held):
    backend = held([_draft(header=NOT_C), _draft()], hold_at=2)
    at = _attached(tmp_path)
    _click_draft(at)
    assert backend.entered.wait(PATIENCE_S)                 # the first answer did not build; the model is asked again
    at.run()
    assert not at.exception, at.exception
    assert "Now: attempt 2 of 3: asking canned (none) (for " in _texts(at.info)
    before = _steps_before(at)
    assert before[2:4] == ["attempt 1 of 3: asking canned (none)", "attempt 1 of 3: building the firmware with the draft"]
    assert before[4].startswith("attempt 1 of 3: not accepted: the build with the draft ended with status build_failed: ")
    assert len(before) == 5 and len(before[4]) <= len("attempt 1 of 3: not accepted: ") + 300

    _end(at, backend)
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built" and len(record["attempts"]) == 2 and backend.calls == 2
    assert "A draft built (canned, model none, 2 attempts)" in _texts(at.success)
    work = Path(at.session_state["team_fw"]["folder"]) / "adapter_ai"
    assert (work / "adapter" / "stand_ins" / "stm32f4xx_hal.h").read_text(encoding="ascii") == HAL_HEADER


def test_a_draft_that_fails_ends_with_the_reason_and_no_adapter(tmp_path, ui, msvc, held):
    bad = _draft(header=NOT_C)
    backend = held([bad, bad, bad], hold_at=3)
    at = _attached(tmp_path)
    _click_draft(at)
    assert backend.entered.wait(PATIENCE_S)
    at.run()
    assert not at.exception, at.exception
    assert "Now: attempt 3 of 3: asking canned (none) (for " in _texts(at.info)
    refused = [s for s in _steps_before(at) if ": not accepted: " in s]
    assert [s[:12] for s in refused] == ["attempt 1 of", "attempt 2 of"]

    _end(at, backend)
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "no_draft" and len(record["attempts"]) == 3
    shown = _texts(at.error)
    assert "No adapter" in shown and "not a FAIL of the firmware" in shown
    assert not [b for b in at.button if b.label.startswith("Approve and build")]
    assert at.session_state["team_fw"]["build"] is None and at.session_state["adapter_drafts"] == {}
    assert "A draft is being made." not in _texts(at.info)


def test_a_draft_that_cannot_be_asked_ends_at_once_with_the_reason(tmp_path, ui, msvc, held):
    backend = held([_draft()], hold_at=0)                   # never held: nothing is asked
    at = _attached(tmp_path)
    at.text_area(key=f"adapter_notes_{_sha12(at)}").set_value("----- BEGIN main.c -----\nint x;").run()
    _click_draft(at)
    job = _job(at)
    if job is not None:                                     # the thread may have ended before the page looked
        job["thread"].join(PATIENCE_S)
        at.run()
    assert not at.exception, at.exception
    assert "No draft: a line of the notes of the requester begins like the frame of a file" in _texts(at.error)
    assert backend.calls == 0 and at.session_state["adapter_drafts"] == {}
    assert at.session_state["team_fw"]["adapter"]["record"] is None
    assert not _button(at, "Draft an adapter").disabled


def test_the_runs_of_the_build_approved_before_are_blocked_while_the_adapter_is_drafted_again(tmp_path, ui, msvc, held):
    backend = held([_draft(), _draft(HAL_HEADER + "/* a second draft */\n")], hold_at=2)
    at = _attached(tmp_path)
    _click_draft(at)
    job = _job(at)
    if job is not None:
        job["thread"].join(PATIENCE_S)
        at.run()
    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    first = dict(at.session_state["team_fw"]["build"])
    assert first["status"] == "ok" and first["adapter"]["approved_by"] == "Kim Lead"

    at.sidebar.radio[0].set_value("④ Scenarios").run()
    _button(at, "Generate from the requirement set").click().run()
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert not at.exception, at.exception
    assert not next(x for x in at.button if x.label == "Run Tier A selection").disabled

    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    assert backend.entered.wait(PATIENCE_S)
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert not at.exception, at.exception
    shown = _texts(at.warning)
    assert ("the adapter is being drafted again at this moment, and nobody approved what its folder will hold, since the "
            "adapter of this build was approved (DUT_RECORD_MISMATCH)") in shown
    assert next(x for x in at.button if x.label == "Run Tier A selection").disabled

    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    _end(at, backend)
    fw = at.session_state["team_fw"]
    assert fw["adapter"]["record"]["status"] == "draft_built" and backend.calls == 2
    assert fw["build"]["dll"] == first["dll"] and "approved_build" not in fw
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert ("the adapter was drafted again, and nobody approved what its folder holds now, since the adapter of this build "
            "was approved") in _texts(at.warning)
