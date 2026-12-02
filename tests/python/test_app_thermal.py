"""The cell layout and the heat model on page ① (bms_core/pack_thermal.py), headless with Streamlit AppTest.

Decision of the team lead of 2026-11-16: the layout of the cells is given by numbers (no drag and drop) and shown as
a picture; the heat model gives every cell a temperature of its own. MATLAB is replaced by a recorder. Expectations:

* the heat model is off until it is switched on, and a closed-loop run then gets the pack section it got before:
  no thermal key, so its scenario keeps its evidence key;
* the layout is drawn for the Ns, the Np and the options of the page, with the heat model on or off;
* with the heat model on, the page shows the resistance of every cell to the air (Ns rows of Np) and says what the
  numbers are; the options of the page (layout, gap, cooling, an h and an ambient of one's own, the temperature the
  firmware gets) reach the closed-loop run as the options of its pack, and the job built from them holds the numbers;
* switching the heat model off again gives the pack section without it;
* the run page says that the heat model is on, and a scenario whose own pack has none is listed as different.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core import pack_thermal  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
PNG = b"\x89PNG\r\n\x1a\n"
HOTTEST = "the hottest cell of the pack"


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _page(at, page: str):
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"
    return at


@pytest.fixture
def ui_dir(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


@pytest.fixture
def recorder(tmp_path, monkeypatch):
    """Closed-loop runs end in a list instead of MATLAB: [{"spec", "dut_desc", "dut_params"}]."""
    import bms_core.run_ids
    import bms_core.tier_b

    calls: list[dict] = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        calls.append({"spec": spec, "dut_desc": dut_desc, "dut_params": dut_params})
        return {"engine": {"engine_status": "ok"}, "results": {"verdict": "PASS", "checks": []}}

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", lambda root: Path(str(tmp_path / "runs" / f"RUN-{len(calls)}")))
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists
    return calls


def _start() -> AppTest:
    """The app on page ①, with one closed-loop example selected."""
    from bms_core.scenarios import ScenarioSpec

    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.session_state["selected_specs"] = [ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml")]
    at.run()
    assert not at.exception, at.exception
    return _page(at, "① Pack & cell")


def _queued_spec(at, calls):
    _page(at, "⑤ Run")
    queue = next(x for x in at.button if x.label == "Start")
    assert not queue.disabled
    before = len(calls)
    queue.click().run()
    deadline = time.time() + 60
    while len(calls) == before and time.time() < deadline:
        time.sleep(0.1)
    assert len(calls) == before + 1
    back = [b for b in at.button if b.label == "← Run settings"]       # Start opens the live view of page ⑤ (2026-12-03)
    if back:
        back[0].click().run()
    return calls[-1]


def test_the_heat_model_is_off_until_it_is_switched_on(ui_dir, recorder):
    at = _start()
    assert "Cell layout and heat model" in _texts(at.subheader)
    assert at.checkbox(key="pack_thermal_on").value is False
    assert at.selectbox(key="pack_topology").value == "square" and at.number_input(key="pack_spacing").value == 2.0
    assert "Heat model off: every cell stays at the cell temperature above" in _texts(at.caption)
    assert not [w for w in at.selectbox if w.key in ("pack_cooling", "pack_temperature_source")]
    assert at.session_state["pack"]["thermal"]["thermal_model"] == "none"
    call = _queued_spec(at, recorder)
    assert "thermal" not in call["spec"].pack                      # the pack section a run got before
    assert "heat model" not in _texts(at.caption)


def test_the_layout_is_drawn_for_the_numbers_of_the_page(ui_dir, monkeypatch):
    drawn: list[tuple] = []
    real = pack_thermal.layout_png

    def layout_png(ns, np_cells, options, parameters=None, *, temperatures_c=None):
        drawn.append((ns, np_cells, dict(options)))
        return real(ns, np_cells, options, parameters, temperatures_c=temperatures_c)

    monkeypatch.setattr(pack_thermal, "layout_png", layout_png)
    at = _start()
    at.number_input(key="pack_spacing").set_value(3.5).run()         # a value no other test draws: the picture is cached
    at.selectbox(key="pack_topology").set_value("hexagonal").run()
    assert not at.exception, at.exception
    ns, np_cells, options = drawn[-1]
    assert (ns, np_cells) == (3, 4) and options["topology"] == "hexagonal" and options["cell_spacing_mm"] == 3.5
    assert options["thermal_model"] == "none"                        # the layout is drawn with the heat model off too
    picture = real(3, 4, options)
    assert picture is None or picture.startswith(PNG)


def test_the_options_of_the_page_reach_the_closed_loop_run(ui_dir, recorder):
    from bms_core.tier_b import scenario_to_job

    at = _start()
    at.checkbox(key="pack_thermal_on").check().run()
    assert not at.exception, at.exception
    # by its columns: since 2026-11-29 the table of the cells' capacities stands above the heat model on the page
    table = next(d.value for d in at.dataframe if str(d.value.columns[0]).endswith("to air [K/W]"))
    assert table.shape == (3, 4) and list(table.index) == ["group 1", "group 2", "group 3"]
    assert table.iloc[1, 1] > table.iloc[0, 1] > table.iloc[0, 0] > 0          # inner, edge, corner cell
    assert "was not compared with a measured pack" in _texts(at.caption)
    assert "8 heat path(s) between groups" in _texts(at.caption)
    at.selectbox(key="pack_topology").set_value("hexagonal").run()
    at.number_input(key="pack_spacing").set_value(4.0).run()
    at.selectbox(key="pack_cooling").set_value("forced").run()
    at.checkbox(key="pack_h_own").check().run()
    at.number_input(key="pack_h").set_value(20.0).run()
    at.checkbox(key="pack_ambient_same").uncheck().run()
    at.number_input(key="pack_ambient").set_value(40.0).run()
    at.selectbox(key="pack_temperature_source").set_value(HOTTEST).run()
    assert not at.exception, at.exception
    options = {"thermal_model": "lumped", "topology": "hexagonal", "cell_spacing_mm": 4.0, "cooling": "forced",
               "h_w_per_m2k": 20.0, "ambient_c": 40.0, "temperature_source": "pack_max"}
    assert at.session_state["pack"]["thermal"] == options
    call = _queued_spec(at, recorder)
    assert call["spec"].pack["thermal"] == options
    assert f"heat model on (hexagonal layout, gap 4 mm, forced cooling; the firmware gets {HOTTEST})" in _texts(at.caption)
    assert "heat model off (page ①: on)" in _texts(at.caption) + _texts(at.warning) + _texts(at.markdown)
    job = scenario_to_job(call["spec"], call["dut_desc"], call["dut_params"], ts_s=0.1)
    section = job["pack"]["thermal"]
    assert section == pack_thermal.job_thermal_section(options, 3, 4, job["pack"]["temperature_c"])
    assert section["model"] == "lumped" and section["h_w_per_m2k"] == 20.0 and section["ambient_c"] == 40.0
    assert section["temperature_source"] == "pack_max" and len(section["intergroup_paths"]) == 14


def test_switching_the_heat_model_off_gives_the_pack_section_without_it(ui_dir, recorder):
    at = _start()
    at.checkbox(key="pack_thermal_on").check().run()
    at.selectbox(key="pack_temperature_source").set_value(HOTTEST).run()
    assert at.session_state["pack"]["thermal"]["temperature_source"] == "pack_max"
    at.checkbox(key="pack_thermal_on").uncheck().run()
    assert not at.exception, at.exception
    stored = at.session_state["pack"]["thermal"]
    assert stored["thermal_model"] == "none" and stored["temperature_source"] == "stimulus"
    assert "thermal" not in _queued_spec(at, recorder)["spec"].pack


def test_one_cell_per_group_says_that_it_has_no_path_between_cells(ui_dir):
    at = _start()
    at.number_input(key="pack_np").set_value(1).run()
    at.checkbox(key="pack_thermal_on").check().run()
    assert not at.exception, at.exception
    assert "One cell per group: this model has no heat path between the cells of such a pack" in _texts(at.caption)
    assert "0 heat path(s) between groups" in _texts(at.caption)
