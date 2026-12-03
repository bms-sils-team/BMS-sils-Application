"""Pages ⑤ and ⑥: the sentence under the picture of a run in which a current passed a body diode that is not declared
(sample approved by the lead on 2026-11-24), headless with Streamlit AppTest.

Expectations:

* a live run whose charge FET is off while the pack discharges, with the pack of page ① as it starts (no body diode
  declared): the picture has the lamp BODY DIODE with "heat not known", and the page says once where to declare the
  diode. With the diode declared (on page ⑤ since 2026-11-29, on page ① before) the lamp names the power against the
  limit and the page says nothing;
* a finished run on page ⑥: the same sentence for a run without a declaration, none for a run with one, and none for a
  run in which no diode carried a current.
"""

from __future__ import annotations

import csv
import json
import shutil

from bms_core.adapters.live import LIVE_CSV
from bms_core.report.circuit import DIODE_ADVICE, HAZARD, WARN
from test_app_live import ADD, APP, RECORDED, AppTest, _button, _page, _start, _svg_pictures, _texts, _wait, ui_dir  # noqa: F401
from test_app_source_panel import MATLAB, _queued, _settings_again, held  # noqa: F401
from test_app_live import _details  # noqa: E402  page ⑥ folds under its verdict summary

DIODE_ROWS = ("0.2,3.898,3.798,-25,25,0,1,1,3.798,3.848,3.898,-25,-25\n"      # the charge FET goes off: this current flowed before
              "0.3,3.897,3.797,-25,25,0,1,1,3.797,3.847,3.897,-25,-25\n"      # and from here on it passes the body diode
              "0.4,3.896,3.796,-25,25,0,1,1,3.796,3.846,3.896,-25,-25\n")


def _lamp_fill(svg: str) -> str:
    import xml.etree.ElementTree as ET
    return next(el.get("fill") for el in ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}circle") if el.get("data-lamp") == "BODY DIODE")


def test_a_live_run_says_where_to_declare_the_diode_and_stops_saying_it_once_it_is_declared(ui_dir, held):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held, engine=MATLAB)
    assert DIODE_ADVICE not in _texts(at.caption)                    # both FETs on: no diode carries the current
    with (call["out_dir"] / LIVE_CSV).open("a", encoding="utf-8") as fh:
        fh.write(DIODE_ROWS)
    at.run()
    assert not at.exception, at.exception
    (picture,) = _svg_pictures(at)
    assert ">! body diode 25.00 A · 0.2 s<" in picture and ">heat not known<" in picture and _lamp_fill(picture) == WARN
    assert _texts(at.caption).count(DIODE_ADVICE) == 1
    next(b for b in at.button if b.label == "Stop").click().run()
    _wait(lambda: call.get("returned") is True)
    _wait(lambda: "Live: SCN-LOAD-CONSTANT-01" not in _texts(at.run().subheader), 30)
    # the same run with the diode declared in the fold of page ⑤ (on page ① until 2026-11-29): 25 W against the 2.5 W
    # of the fold, and nothing to say
    _page(at, "⑤ Run")
    _settings_again(at)
    at.radio(key="pack_fet_arrangement").set_value("In series, back to back: one path with both FETs (their body diodes are checked)").run()
    call = _queued(at, held, engine=MATLAB)
    with (call["out_dir"] / LIVE_CSV).open("a", encoding="utf-8") as fh:
        fh.write(DIODE_ROWS)
    at.run()
    assert not at.exception, at.exception
    (picture,) = _svg_pictures(at)
    # above the declared limit the lamp says FAIL with the time the limit was exceeded (the first tick through the diode)
    assert ">FAIL at 0.3 s<" in picture and ">25.0 W &gt; limit 2.5 W<" in picture
    assert ">heat not known<" not in picture and _lamp_fill(picture) == HAZARD
    assert DIODE_ADVICE not in _texts(at.caption)
    held.release()
    _wait(lambda: call.get("returned") is True)


def _finished_run(folder, *, diode_current: bool, pack: dict):
    """The recorded run with, from tick 20 on, its charge FET off and its discharge FET on, and (``diode_current``) a
    discharge of 5 A in the plant log from there."""
    shutil.copytree(RECORDED, folder)
    with (folder / "signals.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for k, row in enumerate(rows):
        if k >= 20:
            row["charge_enable"], row["discharge_enable"] = "0", "1"
    with (folder / "signals.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    t20 = float(rows[20]["t"])
    with (folder / "plant.csv").open(newline="", encoding="utf-8") as fh:
        plant = list(csv.DictReader(fh))
    for row in plant:
        row["i_pack_a"] = "-5" if diode_current and float(row["t"]) >= t20 - 1e-9 else "0"
    with (folder / "plant.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(plant[0]))
        writer.writeheader()
        writer.writerows(plant)
    job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
    job["pack"].update(pack)
    (folder / "job.json").write_text(json.dumps(job), encoding="utf-8")
    record = {"run_id": folder.name, "tier": "B", "created_utc": "2026-11-10T00:00:00+00:00",
              "scenario": {"id": "SCN-COV-CL-301", "verifies": ["REQ-COV-TRIP-01"], "expect": "trip", "pack": job["pack"], "faults": []},
              "engine": json.loads((folder / "result.json").read_text(encoding="utf-8")),
              "harness": {"ts_s": 0.1}, "results": {"verdict": "PASS", "basis": ["assumed"], "checks": []}}
    (folder / "run_record.json").write_text(json.dumps(record), encoding="utf-8")
    return folder


def test_the_results_page_says_it_for_a_finished_run_without_a_declared_diode(ui_dir, tmp_path):  # noqa: F811
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _page(at, "⑥ Results")
    plain = _finished_run(tmp_path / "RUN-20261110-0001", diode_current=True, pack={})
    at.text_input(key="results_path").set_value(str(plain)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not at.exception, at.exception
    assert "The closed loop at one moment" in _texts(at.subheader) and _texts(at.caption).count(DIODE_ADVICE) == 1
    at.slider(key=f"circuit_t_{plain.name}").set_value(5.0).run()               # tick 50: the diode has carried 5 A for 3.0 s
    (picture,) = _svg_pictures(at)
    assert ">! body diode 5.00 A · 3.0 s<" in picture and ">heat not known<" in picture
    at.slider(key=f"circuit_t_{plain.name}").set_value(0.0).run()               # a moment without a diode current: the run still had one
    assert DIODE_ADVICE in _texts(at.caption) and "! body diode" not in _svg_pictures(at)[0]
    declared = _finished_run(tmp_path / "RUN-20261110-0002", diode_current=True,
                             pack={"body_diode": {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}})
    at.text_input(key="results_path").set_value(str(declared)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    at.slider(key=f"circuit_t_{declared.name}").set_value(5.0).run()
    assert not at.exception, at.exception
    assert ">FAIL at 2.1 s<" in _svg_pictures(at)[0] and ">5.0 W &gt; limit 2.5 W<" in _svg_pictures(at)[0]
    assert DIODE_ADVICE not in _texts(at.caption)
    quiet = _finished_run(tmp_path / "RUN-20261110-0003", diode_current=False, pack={})
    at.text_input(key="results_path").set_value(str(quiet)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not at.exception, at.exception
    assert DIODE_ADVICE not in _texts(at.caption) and "! body diode" not in _svg_pictures(at)[0]
