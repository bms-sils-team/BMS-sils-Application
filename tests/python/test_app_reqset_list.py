"""Page ③ offers stand-alone requirement sets only.

The safety core added requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml, a tier-2 safety calibration profile derived from
REQSET-M50T-3S4P-V0 (reqset.derived_from). It is judged as the tier-2 pass of the safety flow, so page ③ must not offer
it as the oracle source of the ordinary Tier A and closed-loop runs; the tier-1 sets stay selectable.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
LABEL = "Requirement set (the oracle source)"


@pytest.fixture
def ui_dir(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


def _derived(path: Path) -> bool:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return bool((data.get("reqset") or {}).get("derived_from"))


def test_the_repository_holds_a_derived_profile_and_tier1_sets():
    files = sorted((ROOT / "requirements").glob("REQSET-*.yaml"))
    derived = [f.name for f in files if _derived(f)]
    assert "REQSET-M50T-3S4P-SAFETY-V0.yaml" in derived
    assert {"REQSET-M50T-3S4P-V0.yaml", "REQSET-POC-ILLUSTRATIVE.yaml"} <= {f.name for f in files if not _derived(f)}


def test_page_3_lists_the_tier1_sets_and_not_the_safety_profile(ui_dir):
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    at.sidebar.radio[0].set_value("③ Requirements & thresholds").run()
    assert not at.exception, at.exception
    sel = next(s for s in at.selectbox if s.label == LABEL)
    files = sorted((ROOT / "requirements").glob("REQSET-*.yaml"))
    # since 2026-11-29 a choice says what its set is for, then its file name (the value of a choice is the file name)
    assert [o.rsplit(" · ", 1)[-1] for o in sel.options] == [f.name for f in files if not _derived(f)]
    assert not [o for o in sel.options if "REQSET-M50T-3S4P-SAFETY-V0" in o]
    assert ("LG M50T limits, from the product specification of the cell: the set to judge with · REQSET-M50T-3S4P-V0.yaml"
            in sel.options)
    assert ("Example values of the first PoC, not limits of a cell: structural checks only · REQSET-POC-ILLUSTRATIVE.yaml"
            in sel.options)
    assert "keeps \"3S4P\" in its name from the pack it was first written for" in sel.help
    assert sel.value == "REQSET-M50T-3S4P-V0.yaml"                     # the default oracle source is unchanged
    assert any("REQSET-M50T-3S4P-SAFETY-V0" in str(c.value) and "not listed" in str(c.value) for c in at.caption)


def test_a_stale_session_path_to_the_profile_falls_back_to_a_listed_set(ui_dir):
    """A session that still points at the profile (for example from an older page state) is moved to a listed set."""
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    at.session_state["reqset_path"] = ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"
    at.sidebar.radio[0].set_value("③ Requirements & thresholds").run()
    assert not at.exception, at.exception
    assert Path(at.session_state["reqset_path"]).name != "REQSET-M50T-3S4P-SAFETY-V0.yaml"
