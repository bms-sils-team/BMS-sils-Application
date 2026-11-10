"""Initial SOC per group on page ① (decision of the team lead, 2026-11-10), headless with Streamlit AppTest.

The field "Initial SOC per group (comma separated, cycled over Ns)" repeated a list shorter than Ns and cut a longer one
without saying so, and an empty field stored an empty list, so _pack_section divided by zero: page ① failed at once, and
page ⑤ failed too. These tests pin the fix: the field keeps the text the user typed (a change of Ns never rewrites or
resizes it); when the number of values differs from Ns, page ① (right under the field) and page ⑤ (next to the caption of
the pack the closed-loop runs use) warn and list the initial SOC every series group gets, exactly as a queued closed-loop
job gets it; when the number equals Ns, neither page changes; an empty field keeps the previous values with an error, as
a non-number does. The MATLAB runner is replaced by a recorder, so no MATLAB starts."""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
EXAMPLES = ROOT / "scenarios" / "examples"
PAGES = ["① Pack & cell", "② Firmware (DUT)", "③ Requirements & thresholds", "④ Scenarios", "⑤ Run", "⑥ Results", "⑦ Report"]
LABEL = "Initial SOC per group (comma separated, cycled over Ns)"
DEFAULT_TEXT = "0.99,0.93,0.9"
DEFAULT_SOC = [0.99, 0.93, 0.9]
WARNING_START = "Initial SOC per group: "
PACK_CAPTION = "Closed-loop runs use the pack of page ①: "
NUMBERS_ERROR = "initial SOC must be numbers"          # the error a non-number gave before this change, kept as it was
WARNING_NS4 = ("Initial SOC per group: 3 values for Ns 4, so the values repeat from the first one. Closed-loop (Tier B) "
               "runs, which use the pack of page ①, start the series groups at G1 0.99, G2 0.93, G3 0.9, G4 0.99. Tier A "
               "runs do not use the initial SOC. Enter 4 values on page ① to set each group.")   # the default text at Ns 4


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _page(at, page: str):
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"
    return at


@pytest.fixture
def ui_dir(tmp_path, monkeypatch):
    """The app writes its own outputs (UI suites, saved DUT configuration, firmware copies) under BMS_SILS_UI_DIR."""
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


def _start(*scenarios: str) -> AppTest:
    """The app on page ①, with the given examples selected."""
    from bms_core.scenarios import ScenarioSpec

    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["selected_specs"] = [ScenarioSpec.load(EXAMPLES / f"{s}.yaml") for s in scenarios]
    at.run()
    assert not at.exception, at.exception
    return at


def _field(at):
    return at.text_input(key="pack_soc")


def _set_ns(at, ns: int) -> AppTest:
    next(n for n in at.number_input if n.label == "Ns (series groups)").set_value(ns).run()
    assert not at.exception, at.exception
    return at


def _type(at, text: str) -> AppTest:
    _field(at).set_value(text).run()
    assert not at.exception, at.exception
    return at


def _soc_warnings(at) -> list[str]:
    return [str(w.value) for w in at.warning if str(w.value).startswith(WARNING_START)]


def _soc_errors(at) -> list[str]:
    return [str(e.value) for e in at.error if "initial soc" in str(e.value).lower()]


def _groups(warning: str) -> list[tuple[int, float]]:
    """(group number, initial SOC) of the 'G1 0.99, G2 0.93' list of a warning."""
    return [(int(g), float(v)) for g, v in re.findall(r"\bG(\d+) (\d+(?:\.\d+)?)", warning)]


def _in_page_order(at) -> list:
    """The elements of the main area in the order the page shows them (columns and containers opened)."""
    out = []

    def walk(node):
        children = getattr(node, "children", None)
        if children is None:
            out.append(node)
            return
        for k in sorted(children):
            walk(children[k])

    walk(at.main)
    return out


def _elements_after(at, is_anchor) -> list:
    """The elements the page shows after the first element for which is_anchor holds."""
    els = _in_page_order(at)
    i = next(k for k, e in enumerate(els) if is_anchor(e))
    return els[i + 1:]


def _shown_after(at, is_anchor) -> list[tuple[str, str]]:
    """(type, text) of the elements the page shows after the first element for which is_anchor holds."""
    return [(e.type, str(e.value)) for e in _elements_after(at, is_anchor)]


def _is_field(e) -> bool:
    return getattr(e, "key", None) == "pack_soc"


def _closed_loop_column(at):
    return next(c for c in at.columns if any(str(s.value).startswith("Closed loop (") for s in c.subheader))


def test_default_values_give_no_warning(ui_dir):
    """3 values for the default 3S4P: nothing changes on page ① or page ⑤. The caption test_app_smoke pins stays, and
    nothing is added under the field or after that caption."""
    at = _start("SCN-COV-CL-301")
    assert _field(at).label == LABEL and _field(at).value == DEFAULT_TEXT
    assert at.session_state["pack"]["initial_soc"] == DEFAULT_SOC
    assert not _soc_warnings(at) and not _soc_errors(at)
    nxt = _elements_after(at, _is_field)[0]                  # right under the field: the next input, as before the change
    assert (nxt.type, nxt.label) == ("number_input", "Deviation seed")
    _page(at, "⑤ Run")
    assert not _soc_warnings(at)
    stage = at.session_state["pack"]["cell_stage"]
    caption = (f"{PACK_CAPTION}3S4P, cell stage {stage}, 25 °C, initial SOC per group 0.99, 0.93, 0.9, deviation seed 1. It "
               "replaces each scenario's own pack section (stage, SOCs, deviations, hysteresis state).")
    assert caption in _texts(at.caption)
    # right after the caption: the scenario's own-pack warning, as before the change
    nxt = _elements_after(at, lambda e: e.type == "caption" and str(e.value) == caption)[0]
    assert nxt.type == "warning" and str(nxt.value).startswith("SCN-COV-CL-301 pins its own pack, ")


def test_more_groups_than_values_warns_under_the_field_and_keeps_the_text(ui_dir):
    """Ns 4 with the default 3 values: group 4 starts at 0.99 again. The warning stands right under the field and lists
    every group; the field keeps the text and the stored values stay (nothing is resized to Ns)."""
    at = _set_ns(_start(), 4)
    assert _field(at).value == DEFAULT_TEXT
    assert at.session_state["pack"]["initial_soc"] == DEFAULT_SOC
    want = WARNING_NS4
    assert _soc_warnings(at) == [want]
    assert _shown_after(at, _is_field)[0] == ("warning", want)
    assert _groups(want) == [(1, 0.99), (2, 0.93), (3, 0.9), (4, 0.99)]
    # the pack section page ① shows under 'Resulting pack section' (_pack_section of the app state) has the same groups
    assert json.loads(at.json[0].value)["initial_soc"] == [[soc] * 4 for _, soc in _groups(want)]
    # page ⑤ shows it next to the pack caption also while no closed-loop scenario is selected
    _page(at, "⑤ Run")
    assert [str(w.value) for w in _closed_loop_column(at).warning if str(w.value).startswith(WARNING_START)] == [want]
    _page(at, "① Pack & cell")

    _set_ns(at, 16)
    assert _field(at).value == DEFAULT_TEXT
    (warn,) = _soc_warnings(at)
    assert _groups(warn) == [(k + 1, DEFAULT_SOC[k % 3]) for k in range(16)]
    assert "3 values for Ns 16" in warn and "Enter 16 values on page ① to set each group." in warn
    _set_ns(at, 3)
    assert _field(at).value == DEFAULT_TEXT and not _soc_warnings(at)
    assert at.session_state["pack"]["initial_soc"] == DEFAULT_SOC


def test_fewer_groups_than_values_says_which_values_are_not_used(ui_dir):
    at = _set_ns(_start(), 2)
    assert _field(at).value == DEFAULT_TEXT
    assert _soc_warnings(at) == [
        "Initial SOC per group: 3 values for Ns 2, so the last value is not used (0.9). Closed-loop (Tier B) runs, which "
        "use the pack of page ①, start the series groups at G1 0.99, G2 0.93. Tier A runs do not use the initial SOC. "
        "Enter 2 values on page ① to set each group."]
    _set_ns(at, 1)
    assert _soc_warnings(at) == [
        "Initial SOC per group: 3 values for Ns 1, so the last 2 values are not used (0.93, 0.9). Closed-loop (Tier B) "
        "runs, which use the pack of page ①, start the series group at G1 0.99. Tier A runs do not use the initial SOC. "
        "Enter 1 value on page ① to set the group."]
    assert _field(at).value == DEFAULT_TEXT and at.session_state["pack"]["initial_soc"] == DEFAULT_SOC
    assert json.loads(at.json[0].value)["initial_soc"] == [[0.99] * 4]
    # the empty-field error asks for the same as the warning: here one value for the one group
    _type(at, "")
    assert _soc_errors(at) == ["Initial SOC per group has no value, so the previous values stay in use: 0.99, 0.93, 0.9. "
                               "Enter 1 value to set the group."]
    assert at.session_state["pack"]["initial_soc"] == DEFAULT_SOC


def test_one_value_per_group_clears_the_warning_and_is_stored(ui_dir):
    at = _set_ns(_start(), 4)
    assert _soc_warnings(at)
    _type(at, "0.99, 0.93, 0.9, 0.8")
    assert not _soc_warnings(at) and not _soc_errors(at)
    assert at.session_state["pack"]["initial_soc"] == [0.99, 0.93, 0.9, 0.8]
    assert json.loads(at.json[0].value)["initial_soc"] == [[v] * 4 for v in (0.99, 0.93, 0.9, 0.8)]
    _page(at, "⑤ Run")
    assert not _soc_warnings(at)
    assert "initial SOC per group 0.99, 0.93, 0.9, 0.8, deviation seed 1" in _texts(at.caption)
    _page(at, "① Pack & cell")
    assert _field(at).value == "0.99, 0.93, 0.9, 0.8"          # the text as typed, also after another page
    # one value for every group is cycled too, and the page says so
    _type(at, "0.5")
    assert _soc_warnings(at) == [
        "Initial SOC per group: 1 value for Ns 4, so the value repeats for every group. Closed-loop (Tier B) runs, which "
        "use the pack of page ①, start the series groups at G1 0.5, G2 0.5, G3 0.5, G4 0.5. Tier A runs do not use the "
        "initial SOC. Enter 4 values on page ① to set each group."]
    assert at.session_state["pack"]["initial_soc"] == [0.5]


def test_run_page_shows_the_same_warning_next_to_the_pack_caption(ui_dir):
    at = _set_ns(_start("SCN-COV-CL-301"), 4)
    (warn,) = _soc_warnings(at)
    _page(at, "⑤ Run")
    assert _soc_warnings(at) == [warn]
    assert [str(w.value) for w in _closed_loop_column(at).warning if str(w.value).startswith(WARNING_START)] == [warn]
    stage = at.session_state["pack"]["cell_stage"]
    caption = (f"{PACK_CAPTION}4S4P, cell stage {stage}, 25 °C, initial SOC per group 0.99, 0.93, 0.9, deviation seed 1. It "
               "replaces each scenario's own pack section (stage, SOCs, deviations, hysteresis state).")
    assert _shown_after(at, lambda e: e.type == "caption" and str(e.value) == caption)[0] == ("warning", warn)
    _page(at, "① Pack & cell")
    _set_ns(at, 3)
    _page(at, "⑤ Run")
    assert not _soc_warnings(at)


@pytest.mark.parametrize("text", ["", " , ,"])
def test_an_empty_field_keeps_the_previous_values(ui_dir, text):
    """An empty field (or only commas and spaces) stored an empty list, and _pack_section then divided by zero: page ①
    failed at once, and page ⑤ failed too. Now an error names the values that stay in use (as after a non-number) and
    asks for one value per group, the field keeps the text, and every page renders."""
    at = _start("SCN-COV-CL-301")
    _type(at, "0.8,0.7,0.6")
    _type(at, text)
    assert at.session_state["pack"]["initial_soc"] == [0.8, 0.7, 0.6]
    assert _field(at).value == text
    want = ("Initial SOC per group has no value, so the previous values stay in use: 0.8, 0.7, 0.6. Enter 3 values to set "
            "each group.")
    assert _soc_errors(at) == [want]
    assert _shown_after(at, _is_field)[0] == ("error", want)
    assert not _soc_warnings(at)                                 # 3 values in use for Ns 3
    for page in PAGES[1:]:
        _page(at, page)
        if page == "⑤ Run":
            assert "initial SOC per group 0.8, 0.7, 0.6, deviation seed 1" in _texts(at.caption)
    _page(at, PAGES[0])
    assert _field(at).value == text and _soc_errors(at) == [want]
    # with Ns 4 the values in use are cycled: the error (now asking for 4 values) and then the warning stand under the
    # field, and page ⑤ warns too
    _set_ns(at, 4)
    assert [kind for kind, _ in _shown_after(at, _is_field)[:2]] == ["error", "warning"]
    assert _soc_errors(at) == [want.replace("Enter 3 values", "Enter 4 values")]
    (warn,) = _soc_warnings(at)
    assert _groups(warn) == [(1, 0.8), (2, 0.7), (3, 0.6), (4, 0.8)]
    _page(at, "⑤ Run")
    assert _soc_warnings(at) == [warn]
    # entering what the error asks for clears the error and the warning
    _page(at, PAGES[0])
    _type(at, "0.8, 0.7, 0.6, 0.5")
    assert not _soc_errors(at) and not _soc_warnings(at)
    assert at.session_state["pack"]["initial_soc"] == [0.8, 0.7, 0.6, 0.5]


@pytest.mark.parametrize("text", ["abc", "0.99, abc"])
def test_a_non_number_keeps_the_existing_error_and_the_values(ui_dir, text):
    at = _start("SCN-COV-CL-301")
    _type(at, text)
    assert _soc_errors(at) == [NUMBERS_ERROR]
    assert at.session_state["pack"]["initial_soc"] == DEFAULT_SOC
    assert _field(at).value == text
    for page in PAGES[1:]:
        _page(at, page)
    _page(at, PAGES[0])
    assert _field(at).value == text and _soc_errors(at) == [NUMBERS_ERROR]
    assert at.session_state["pack"]["initial_soc"] == DEFAULT_SOC
    # with Ns 4 the values in use are cycled: the error and then the warning stand under the field, and page ⑤ warns too
    _set_ns(at, 4)
    assert _field(at).value == text
    assert _shown_after(at, _is_field)[:2] == [("error", NUMBERS_ERROR), ("warning", WARNING_NS4)]
    _page(at, "⑤ Run")
    assert _soc_warnings(at) == [WARNING_NS4]


def test_numbers_are_written_like_the_page_and_never_rounded(ui_dir):
    """The warning and the error write a value as the page ⑤ caption does (1, not 1.0), but never round it: a value with
    more than 6 significant digits stays as typed, since the list must be exactly what a queued job gets."""
    at = _start("SCN-COV-CL-301")
    _type(at, "1, 0.5")
    want = ("Initial SOC per group: 2 values for Ns 3, so the values repeat from the first one. Closed-loop (Tier B) runs, "
            "which use the pack of page ①, start the series groups at G1 1, G2 0.5, G3 1. Tier A runs do not use the "
            "initial SOC. Enter 3 values on page ① to set each group.")
    assert _soc_warnings(at) == [want]
    _type(at, "")
    assert _soc_errors(at) == [
        "Initial SOC per group has no value, so the previous values stay in use: 1, 0.5. Enter 3 values to set each group."]
    _page(at, "⑤ Run")
    assert _soc_warnings(at) == [want]
    assert "initial SOC per group 1, 0.5, deviation seed 1" in _texts(at.caption)
    _page(at, "① Pack & cell")
    _type(at, "0.9999999, 0.1234567")
    (warn,) = _soc_warnings(at)
    assert "start the series groups at G1 0.9999999, G2 0.1234567, G3 0.9999999. " in warn
    assert json.loads(at.json[0].value)["initial_soc"] == [[0.9999999] * 4, [0.1234567] * 4, [0.9999999] * 4]
    _type(at, " , ,")
    assert _soc_errors(at) == [
        "Initial SOC per group has no value, so the previous values stay in use: 0.9999999, 0.1234567. Enter 3 values to "
        "set each group."]


@pytest.mark.parametrize(("text", "ns"), [(DEFAULT_TEXT, 4), (DEFAULT_TEXT, 2), ("0.9999999, 0.5", 3)])
def test_a_queued_closed_loop_job_gets_the_groups_of_the_warning(ui_dir, tmp_path, monkeypatch, text, ns):
    """The list in the warning is what a closed-loop job queued on page ⑤ gets (_closed_loop_spec -> _pack_section),
    to the last digit; MATLAB is replaced by a recorder."""
    import bms_core.run_ids
    import bms_core.tier_b

    calls: list = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        calls.append(spec)
        return {"engine": {"engine_status": "ok"}, "results": {"verdict": "PASS", "checks": []}}

    def fake_new_run_dir(root):
        d = tmp_path / "runs" / f"RUN-TEST-{len(list((tmp_path / 'runs').glob('RUN-*'))) + 1:04d}"
        d.mkdir(parents=True)
        return d

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", fake_new_run_dir)
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists
    at = _set_ns(_start("SCN-COV-CL-301"), ns)
    if text != DEFAULT_TEXT:
        _type(at, text)
    (warn,) = _soc_warnings(at)
    _page(at, "⑤ Run")
    assert _soc_warnings(at) == [warn]
    queue = next(b for b in at.button if b.label == "Queue closed-loop selection")
    assert not queue.disabled
    queue.click().run()
    assert not at.exception, at.exception
    deadline = time.time() + 60
    while not calls and time.time() < deadline:
        time.sleep(0.1)
    assert len(calls) == 1, calls
    pack = calls[0].pack
    assert calls[0].id == "SCN-COV-CL-301" and pack["ns"] == ns and pack["np"] == 4
    assert [(k + 1, row[0]) for k, row in enumerate(pack["initial_soc"])] == _groups(warn)
    assert all(row == [row[0]] * 4 for row in pack["initial_soc"])
    assert len(_groups(warn)) == ns
