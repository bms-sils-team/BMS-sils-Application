"""The settings of one cycle are kept (asked for by the lead on 2026-11-24), headless with Streamlit AppTest.

Streamlit forgets the value of a widget that a run does not draw, so what was typed on a page was gone after a look at
another page: the notes of page ② were found empty. app/streamlit_app.py now keeps the value of every text, number,
choice and tick widget that has a key (_keep_settings at the end of a run, _hand_back_settings at the top of the next;
the comment "the settings of one cycle are kept" says why that works). Buttons, uploads and table editors are left
alone, and so are the widgets that are drawn from a model of the session.

AppTest reads the value the script gets. What a browser shows is another question: a widget that comes back shows its
default unless the script tells the browser the value (the field ``set_value`` of the element). So these tests check
both: the value, and that the browser is told it in the run in which the widget comes back, and only in that run.

Expectations:

* a new session starts with the defaults and is told nothing;
* page ②: the notes, the choice of where the draft is made and the consent are there after another page;
* page ①: the pack is there after another page, and it follows its model, not a widget value of before;
* page ④: the families, the load and the fault settings are there, and the run that is added is made from them;
* pages ③ and ⑤: the rule being typed, the engine, the compiler, the live tick and the speed are there;
* a part of a page that is folded away and shown again keeps its value;
* an upload is not kept, and the page says in one line that the file has to be chosen again; a file that was taken
  out by hand, or that the app holds itself by now, gets no such line;
* buttons still work after a page was left, and no key of a button, an upload or a table editor is ever kept;
* a value that a widget no longer takes stops the page once and never again;
* the two lists of the app are complete: every keyed button, upload and table editor is in KEPT_NEVER, no widget
  with a value is, every widget whose value is written straight into a model of the session is in KEPT_BY_MODEL, and
  every text, number, choice and tick widget of pages ① to ⑤ has a key.
"""

from __future__ import annotations

import ast
import io
import zipfile
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from test_app_adapter import TEAM, _attached, _button, _sha12, _team_folder, _texts, ui  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
FIXTURES = ROOT / "tests" / "fixtures" / "pack_layout"
P1, P2, P3, P4, P5 = "① Pack & cell", "② Firmware (DUT)", "③ Requirements & thresholds", "④ Scenarios", "⑤ Run"
VALUE_WIDGETS = {"text_input", "text_area", "number_input", "radio", "selectbox", "multiselect", "checkbox", "slider",
                 "toggle", "select_slider", "date_input", "time_input", "color_picker", "pills", "segmented_control"}
OTHER_WIDGETS = {"button", "download_button", "file_uploader", "data_editor", "form_submit_button", "chat_input",
                 "camera_input", "audio_input"}
API_CHOICE = "Claude API (an API key in ANTHROPIC_API_KEY)"
PYTHON_ENGINE = "Python engine (no MATLAB)"
AGAIN = "an uploaded file is not kept while its field is not shown"


def _app() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=240)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    assert not at.exception, at.exception
    return at


def _page(at, name: str) -> None:
    at.sidebar.radio[0].set_value(name).run()
    assert not at.exception, at.exception


def _widgets(at) -> dict:
    return {w.key: w for kind in VALUE_WIDGETS for w in getattr(at, kind, []) if w.key}


def _told(at) -> set:
    """The keys of the widgets whose value the browser is told in this run. A greyed widget is left out: AppTest sends
    a value for it with every run, which a browser cannot, and Streamlit answers that with the value it holds."""
    return {key for key, w in _widgets(at).items() if getattr(w.proto, "set_value", False) and not w.proto.disabled}


def _uploads(at):
    if not hasattr(at, "file_uploader"):
        pytest.skip("this Streamlit's AppTest cannot drive st.file_uploader")
    return at.file_uploader


# ----------------------------------------------------------------------------- the pages
def test_a_new_session_starts_with_the_defaults_and_is_told_nothing(ui):
    at = _app()
    for name in (P1, P2, P3, P4, P5):
        _page(at, name)
        assert _told(at) - {"load_id"} == set(), name       # the id of a load follows its shape: the page sets it itself
    _page(at, P4)
    w = _widgets(at)
    assert w["scenario_families"].value == ["THR", "TIM", "FS"]
    assert (w["load_shape"].value, w["load_direction"].value, w["load_level"].value) == ("constant", "discharge", 25.0)
    assert w["load_until_stop"].value is True and w["load_cap_min"].value == 60.0 and w["load_id"].value == "SCN-LOAD-CONSTANT-01"
    _page(at, P5)
    w = _widgets(at)
    assert w["run_live"].value is True and w["run_engine"].value == "MATLAB (Simulink with Simscape Battery)"
    assert w["run_speed"].value == "as fast as this PC simulates"
    assert at.session_state["_kept"]["refused"] == set()


def test_page_2_keeps_the_notes_the_choice_and_the_consent(tmp_path, ui):
    at = _attached(tmp_path)
    sha = _sha12(at)
    notes, backend, consent = f"adapter_notes_{sha}", f"adapter_backend_{sha}", f"adapter_consent_{sha}"
    typed = "1. Cells in series: 4.\n2. The charger holds 16.8 V."
    at.text_area(key=notes).set_value(typed)
    at.radio(key=backend).set_value(API_CHOICE)
    at.checkbox(key=consent).check().run()
    assert not at.exception, at.exception
    folder = at.text_input(key="fw_folder").value
    for away in ((P1,), (P3, P4, P5)):                      # one run away, then three
        for name in away:
            _page(at, name)
        _page(at, P2)
        w = _widgets(at)
        assert (w[notes].value, w[backend].value, w[consent].value) == (typed, API_CHOICE, True)
        assert w["fw_folder"].value == folder and w["fw_kind"].value == "folder on this PC"
        assert {notes, backend, consent, "fw_folder"} <= _told(at)       # the browser shows them, not the defaults
        at.run()
        assert not at.exception, at.exception
        w = _widgets(at)
        assert (w[notes].value, w[backend].value, w[consent].value) == (typed, API_CHOICE, True)
        assert _told(at) == set()                           # a widget that stays on the page is handed nothing

    at.text_area(key=notes).set_value(typed + "\n3. Typed and left at once.")       # what a click on the menu sends
    at.sidebar.radio[0].set_value(P5).run()
    _page(at, P2)
    assert at.text_area(key=notes).value == typed + "\n3. Typed and left at once."
    assert at.session_state["team_fw"]["content_sha256"][:12] == sha


def test_page_1_follows_its_pack_and_page_4_keeps_the_families_the_load_and_the_fault(ui):
    at = _app()
    _page(at, P1)
    at.number_input(key="pack_ns").set_value(4).run()
    at.number_input(key="pack_temperature").set_value(31.0).run()
    _page(at, P4)
    at.multiselect(key="scenario_families").set_value(["THR"])
    at.selectbox(key="load_shape").set_value("square").run()
    at.radio(key="load_direction").set_value("charge")
    at.number_input(key="load_level").set_value(10.0)
    at.number_input(key="load_frequency").set_value(0.1)
    at.slider(key="load_duty").set_value(0.25)
    at.checkbox(key="load_until_stop").uncheck().run()
    at.number_input(key="load_duration").set_value(120.0)
    at.text_input(key="load_id").set_value("SCN-LOAD-MINE-01")
    at.selectbox(key="fault_type").set_value("frozen")
    at.number_input(key="fault_from").set_value(3.0)
    at.number_input(key="fault_to").set_value(7.0).run()
    assert not at.exception, at.exception
    want = {"scenario_families": ["THR"], "load_shape": "square", "load_direction": "charge", "load_level": 10.0,
            "load_frequency": 0.1, "load_duty": 0.25, "load_until_stop": False, "load_duration": 120.0,
            "load_id": "SCN-LOAD-MINE-01", "fault_type": "frozen", "fault_from": 3.0, "fault_to": 7.0}
    assert {k: _widgets(at)[k].value for k in want} == want

    _page(at, P1)                                           # the pack is its model: there as before, and told by no one
    w = _widgets(at)
    assert (w["pack_ns"].value, w["pack_temperature"].value) == (4, 31.0) and _told(at) == set()
    _page(at, P5)
    at.session_state["pack"]["temperature_c"] = 35.0        # the model changes while page ① is not shown
    _page(at, P1)
    assert _widgets(at)["pack_temperature"].value == 35.0   # the page follows the model, not a widget value of before
    known = at.session_state["_kept"]["known"]              # every kept widget with the page that drew it last
    assert not [k for k in known if k.startswith(("pack_", "dut_radio", "reqset_select"))]
    assert known["load_shape"] == P4 and known["run_engine"] == P5

    _page(at, P4)
    assert {k: _widgets(at)[k].value for k in want} == want
    assert set(want) <= _told(at)
    at.run()
    assert {k: _widgets(at)[k].value for k in want} == want and _told(at) == set()
    at.button(key="load_add").click().run()                 # the run that is added is made from the kept settings
    assert not at.exception, at.exception
    spec = at.session_state["selected_specs"][-1]
    assert spec.id == "SCN-LOAD-MINE-01" and spec.stimulus["stop_time_s"] == 120.0 and spec.generator["variant"] == "square"
    assert max(spec.stimulus["request"]["i_a"]) == 10.0


def test_pages_3_and_5_keep_the_rule_being_typed_and_the_choices_of_a_run(ui):
    at = _app()
    _page(at, P3)
    at.text_input(key="response_id").set_value("LOW-VOLTAGE-CUT")
    at.number_input(key="response_within").set_value(1.5)
    at.checkbox(key="response_shut_down").check().run()
    assert not at.exception, at.exception
    _page(at, P5)
    at.radio(key="run_engine").set_value(PYTHON_ENGINE).run()
    at.radio(key="run_toolchain").set_value("clang (llvm-mingw)")
    at.selectbox(key="run_speed").set_value("10 times real time").run()
    at.checkbox(key="run_live").uncheck().run()             # the speed is greyed from here on, and keeps its value
    assert not at.exception, at.exception
    _page(at, P3)
    w = _widgets(at)
    assert (w["response_id"].value, w["response_within"].value, w["response_shut_down"].value) == ("LOW-VOLTAGE-CUT", 1.5, True)
    assert {"response_id", "response_within", "response_shut_down"} <= _told(at)
    _page(at, P5)
    w = _widgets(at)
    assert (w["run_engine"].value, w["run_toolchain"].value) == (PYTHON_ENGINE, "clang (llvm-mingw)")
    assert w["run_live"].value is False and w["run_speed"].value == "10 times real time"
    assert {"run_engine", "run_toolchain", "run_live"} <= _told(at)


def test_a_part_of_a_page_that_is_not_drawn_for_a_while_keeps_its_value(ui):
    at = _app()
    _page(at, P4)
    at.selectbox(key="load_shape").set_value("step").run()
    at.number_input(key="load_start").set_value(12.0).run()
    at.selectbox(key="load_shape").set_value("sine").run()  # the start time is not drawn for a sine
    at.run()
    assert "load_start" not in _widgets(at)
    at.selectbox(key="load_shape").set_value("step").run()
    assert _widgets(at)["load_start"].value == 12.0 and "load_start" in _told(at)


# ----------------------------------------------------------------------------- what is left alone
def test_an_upload_is_not_kept_and_the_page_says_that_the_file_has_to_be_chosen_again(tmp_path, ui):
    at = _attached(tmp_path)
    sha = _sha12(at)
    docs = f"adapter_docs_{sha}"
    _uploads(at)(key=docs).set_value(("ic_notes.txt", b"Register 0x09 holds the voltage in mV.\n", "text/plain")).run()
    assert not at.exception, at.exception
    assert len(_uploads(at)(key=docs).value) == 1 and AGAIN not in _texts(at.caption)
    _page(at, P1)
    _page(at, P2)
    assert not _uploads(at)(key=docs).value                 # the upload is gone, and nothing pretends otherwise
    said = [c for c in _texts(at.caption).split("\n") if AGAIN in c]
    assert said == [f"Choose ic_notes.txt again to use it: {AGAIN}. A draft is asked with the documents that are attached "
                    "when the button is pressed."]
    at.run()
    assert AGAIN in _texts(at.caption)                      # it stays until a file is chosen
    _uploads(at)(key=docs).set_value(("ic_notes.txt", b"Register 0x09 holds the voltage in mV.\n", "text/plain")).run()
    assert AGAIN not in _texts(at.caption)
    _uploads(at)(key=docs).set_value([]).run()              # taken out by hand: nothing has to be chosen again
    assert not at.exception, at.exception
    assert AGAIN not in _texts(at.caption)

    _page(at, P1)                                           # a layout file of page ①
    # (the layout of another pack: the page reads it and draws nothing, so the picture of a layout, which the app
    # caches for the whole process and tests/python/test_app_pack_layout.py counts, is not made here)
    name = "4s3p_staggered.layout.json"
    _uploads(at)(key="pack_layout_file").set_value((name, (FIXTURES / name).read_bytes(), "application/json")).run()
    assert not at.exception, at.exception
    _page(at, P3)
    _page(at, P1)
    assert f"Choose {name} again to use it: {AGAIN}." in _texts(at.caption)


def test_a_zip_that_was_copied_needs_no_choosing_again(tmp_path, ui):
    folder = _team_folder(tmp_path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(folder.rglob("*.c")):
            zf.write(f, f.relative_to(folder).as_posix())
    at = _app()
    _page(at, P2)
    at.radio(key="dut_radio").set_value(TEAM).run()
    at.radio(key="fw_kind").set_value("zip upload").run()
    _uploads(at)(key="fw_zip").set_value(("team_hal.zip", buf.getvalue(), "application/zip")).run()
    _page(at, P1)                                           # left before the copy was made: the zip has to be chosen again
    _page(at, P2)
    assert at.radio(key="fw_kind").value == "zip upload"    # the choice is kept, the upload is not
    assert f"Choose team_hal.zip again to use it: {AGAIN}." in _texts(at.caption)
    _uploads(at)(key="fw_zip").set_value(("team_hal.zip", buf.getvalue(), "application/zip")).run()
    _button(at, "Copy the .c and .h files of this zip").click().run()
    assert not at.exception, at.exception
    assert at.session_state["team_fw"]["origin"]["name"] == "team_hal.zip"
    _page(at, P1)
    _page(at, P2)
    assert AGAIN not in _texts(at.caption)                  # the copy is there: nothing to choose again


def test_buttons_work_after_a_page_was_left_and_nothing_of_them_is_kept(ui):
    at = _app()
    for _ in range(2):                                      # every widget is drawn once and then not drawn
        for name in (P1, P2, P3, P4, P5, "⑥ Results", "⑦ Report"):
            _page(at, name)
    kept = at.session_state["_kept"]
    never = _tuple_of_the_app("KEPT_NEVER") + _tuple_of_the_app("KEPT_BY_MODEL")
    assert kept["known"] and not [k for k in kept["known"] if k.startswith(never)]
    assert kept["refused"] == set() and "load_add" not in kept["known"]
    _page(at, P4)
    at.button(key="load_add").click().run()
    assert not at.exception, at.exception
    assert [s.id for s in at.session_state["selected_specs"]] == ["SCN-LOAD-CONSTANT-01"]
    _page(at, P5)
    _page(at, P4)
    at.button(key="load_add").click().run()                 # the same id again: it replaces the run, as before
    assert not at.exception, at.exception
    assert [s.id for s in at.session_state["selected_specs"]] == ["SCN-LOAD-CONSTANT-01"]


def test_a_value_that_a_widget_no_longer_takes_stops_the_page_once_and_never_again(ui):
    """A button that KEPT_NEVER misses stands for any value a widget refuses: the page fails in the run in which the
    value is handed back, the values of the widgets it had not drawn yet are dropped, and the next run is whole. The
    values that other pages keep are not touched."""
    at = _app()
    _page(at, P4)
    at.number_input(key="load_level").set_value(40.0).run()
    _page(at, P5)
    at.radio(key="run_engine").set_value(PYTHON_ENGINE).run()
    at.session_state["load_add"] = False                    # as if the mechanism had kept the key of the button
    at.session_state["_kept"]["known"]["load_add"] = P4
    at.session_state["_kept"]["absent"].add("load_add")
    at.sidebar.radio[0].set_value(P4).run()
    assert at.exception and "load_add" in str(at.exception[0].value)
    assert at.session_state["_kept"]["refused"] == {"load_add"}
    at.run()
    assert not at.exception, at.exception
    assert _widgets(at)["load_level"].value == 40.0         # drawn before the page failed: kept
    at.button(key="load_add").click().run()
    assert not at.exception, at.exception
    assert [s.id for s in at.session_state["selected_specs"]] == ["SCN-LOAD-CONSTANT-01"]
    _page(at, P5)                                           # what another page keeps was not touched by the failure
    assert _widgets(at)["run_engine"].value == PYTHON_ENGINE and "run_engine" in _told(at)
    _page(at, P4)                                           # and the page fails no second time
    assert _widgets(at)["load_level"].value == 40.0


# ----------------------------------------------------------------------------- the lists of the app are complete
def _calls():
    """Every widget call of the app: (line, kind, the fixed start of its key, the function it stands in, label, whether
    its value is written straight into a dict or an attribute). The start is None for a widget without a key and ""
    for a key that begins with a variable part (an f-string that starts with a value)."""
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    inside, into_a_model = {}, set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for call in ast.walk(node):
                if isinstance(call, ast.Call):
                    inside.setdefault(id(call), node.name)      # the outermost function that holds the call
        if isinstance(node, ast.Assign) and any(isinstance(t, (ast.Subscript, ast.Attribute)) for t in node.targets):
            into_a_model.update(id(call) for call in ast.walk(node.value) if isinstance(call, ast.Call))
    out = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        kind = node.func.attr
        if kind not in VALUE_WIDGETS | OTHER_WIDGETS:
            continue
        key = next((kw.value for kw in node.keywords if kw.arg == "key"), None)
        if key is None:
            start = None
        elif isinstance(key, ast.Constant) and isinstance(key.value, str):
            start = key.value
        elif isinstance(key, ast.JoinedStr):
            start = str(key.values[0].value) if key.values and isinstance(key.values[0], ast.Constant) else ""
        else:
            raise AssertionError(f"line {node.lineno}: the key of this {kind} is neither a text nor an f-string")
        label = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else ""
        out.append((node.lineno, kind, start, inside.get(id(node), ""), str(label), id(node) in into_a_model))
    return out


def _tuple_of_the_app(name: str) -> tuple:
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return tuple(ast.literal_eval(node.value))
    raise AssertionError(f"{name} is not assigned at the top level of the app")


def test_every_keyed_button_upload_and_table_editor_is_never_kept_and_no_widget_with_a_value_is():
    never, by_model = _tuple_of_the_app("KEPT_NEVER"), _tuple_of_the_app("KEPT_BY_MODEL")
    calls = _calls()
    others = [(line, kind, key) for line, kind, key, _fn, _label, _model in calls if kind in OTHER_WIDGETS and key is not None]
    assert len(others) >= 18
    missed = [c for c in others if not c[2] or not c[2].startswith(never)]
    assert not missed, ("give these keys a fixed start and add it to KEPT_NEVER (a value that is handed back to a button, "
                        f"an upload or a table editor stops the page): {missed}")
    values = [(line, kind, key) for line, kind, key, _fn, _label, _model in calls if kind in VALUE_WIDGETS and key]
    assert len(values) >= 90
    wrong = [c for c in values if c[2].startswith(never) or any(n.startswith(c[2]) for n in never)]
    assert not wrong, f"these widgets with a value would not be kept, or their keys begin like a key of KEPT_NEVER: {wrong}"
    # a key of the mechanism itself is never one of a widget
    assert not [c for c in calls if c[2] and c[2].startswith("_")]
    assert not set(never) & set(by_model)


def test_a_widget_whose_value_goes_straight_into_a_model_is_left_to_that_model():
    """``model[x] = st.number_input(..., value=model[x], key=...)`` is how a widget is drawn from a model of the session.
    Such a widget needs no keeping, and a kept value would win over a model that another page changed meanwhile, so its
    key must begin like an entry of KEPT_BY_MODEL. A key that begins with a variable part cannot be told to be one."""
    by_model = _tuple_of_the_app("KEPT_BY_MODEL")
    drawn_from_a_model = [(line, kind, key) for line, kind, key, _fn, _label, model in _calls()
                          if kind in VALUE_WIDGETS and model and key is not None]
    assert len(drawn_from_a_model) >= 20
    missed = [c for c in drawn_from_a_model if not c[2] or not c[2].startswith(by_model)]
    assert not missed, ("the value of these widgets is written straight into a dict or an attribute: give their keys a fixed "
                        f"start and add it to KEPT_BY_MODEL, or they come back with a value of before: {missed}")


def test_every_text_number_choice_and_tick_widget_of_pages_1_to_5_has_a_key():
    without = sorted((fn, kind, label[:20]) for _line, kind, key, fn, label, _model in _calls()
                     if kind in VALUE_WIDGETS and key is None)
    expected = [("", "radio", "Page"),                                  # the menu: always drawn
                ("_show_run", "selectbox", "Run"),                      # page ⑥
                ("page_report", "checkbox", ""),                        # page ⑦
                ("page_report", "multiselect", "Tier A suites of thi"),
                ("page_report", "slider", "Most recent runs to ")]
    assert without == expected, "a widget with a value on pages ① to ⑤ needs a key, or its value is gone after another page"
