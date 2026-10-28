"""Adapter selection and the engine adapter's import/connect guards (no MATLAB session needed)."""

from __future__ import annotations

import pytest

from bms_core import adapters
from bms_core.adapters import engine as eng


def test_choose_adapter_explicit_values_are_kept():
    assert adapters.choose_adapter("batch") == "batch"
    assert adapters.choose_adapter("engine") == "engine"


def test_auto_uses_engine_only_with_a_shared_session(monkeypatch):
    monkeypatch.setattr(adapters, "shared_sessions", lambda: [])
    assert adapters.choose_adapter("auto") == "batch"
    monkeypatch.setattr(adapters, "shared_sessions", lambda: ["BMS_SILS"])
    assert adapters.choose_adapter("auto") == "engine"


def test_engine_import_guard_reports_cleanly(monkeypatch):
    monkeypatch.setattr(eng, "_import_engine", lambda: (_ for _ in ()).throw(ImportError("no engine")))
    assert eng.engine_available() is False
    assert eng.shared_sessions() == []


@pytest.mark.skipif(not eng.engine_available(), reason="MATLAB engine package not importable")
def test_engine_package_lists_sessions_without_error():
    assert isinstance(eng.shared_sessions(), list)
