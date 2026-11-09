"""Demo pre-flight (python -m bms_core healthcheck): the DUT DLL rows follow the build-record rule of the Tier A DUT check,
and the harness-cache row lists the keyed harnesses of builder 0.4.0 only (integration of the P0 round, 2026-11-06)."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from bms_core.cli import dll_status, harness_cache_status
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2

needs_v2 = pytest.mark.skipif(not DEFAULT_DLL_V2.is_file(), reason="build/dut_v2/bms_dut_v2.dll not built (tools/build_dut_dll.ps1)")


def test_harness_cache_lists_keyed_harnesses_with_their_sidecar_only(tmp_path):
    ok, detail = harness_cache_status(tmp_path)
    assert not ok and "none yet" in detail
    (tmp_path / "bms_harness_3s4p.slx").write_bytes(b"old")                 # builder 0.3.0, no longer used
    (tmp_path / "bms_harness_3s4p.json").write_text("{}", encoding="utf-8")
    ok, detail = harness_cache_status(tmp_path)
    assert not ok and "1 unkeyed harness file(s) of builders before 0.4.0, no longer used" in detail
    (tmp_path / "bms_harness_3s4p_01d36beb.slx").write_bytes(b"model")
    ok, detail = harness_cache_status(tmp_path)
    assert not ok and "1 without sidecar (unfinished builds" in detail      # the sidecar is the commit marker
    (tmp_path / "bms_harness_3s4p_01d36beb.json").write_text("{}", encoding="utf-8")
    (tmp_path / "bms_harness_2s3p_803c4f5f.slx").write_bytes(b"model")
    (tmp_path / "bms_harness_2s3p_803c4f5f.json").write_text("{}", encoding="utf-8")
    (tmp_path / "bms_harness_3s4p_XYZ.slx").write_bytes(b"not a key")       # neither keyed nor old: ignored
    ok, detail = harness_cache_status(tmp_path)
    assert ok and detail.startswith("bms_harness_2s3p_803c4f5f.slx, bms_harness_3s4p_01d36beb.slx;")
    assert "without sidecar" not in detail and "XYZ" not in detail


def test_dll_status_missing_dll(tmp_path):
    ok, detail = dll_status(tmp_path / "bms_dut_v2.dll")
    assert not ok and detail.startswith("missing: run tools/build_dut_dll.ps1")


@needs_v2
def test_dll_status_follows_the_build_record(tmp_path):
    dll = tmp_path / "bms_dut_v2.dll"
    shutil.copyfile(DEFAULT_DLL_V2, dll)
    # a v2 DLL whose signature check no build record proves is refused since the review of 2026-11-08 (it was judged,
    # and a hand-built DLL with a mismatching signature gave 170 false logic FAILs)
    ok, detail = dll_status(dll)
    assert not ok and "no build record" in detail and "DUT_RECORD_MISMATCH" in detail and "not verified" in detail
    sha = hashlib.sha256(dll.read_bytes()).hexdigest()
    rec = tmp_path / "build_record.json"
    rec.write_text(json.dumps({"status": "ok", "name": "bms_dut_v2", "entry": "bms_dut_step_v2",
                               "dll": {"path": "bms_dut_v2.dll", "sha256": sha}}), encoding="utf-8")
    ok, detail = dll_status(dll)
    assert not ok and "built without the interface header" in detail        # an ok record that proves no signature check
    rec.write_text(json.dumps({"status": "ok", "name": "bms_dut_v2", "entry": "bms_dut_step_v2",
                               "dll": {"path": "bms_dut_v2.dll", "sha256": "0" * 64}}), encoding="utf-8")
    ok, detail = dll_status(dll)
    assert not ok and "DUT_RECORD_MISMATCH" in detail
    rec.write_text(json.dumps({"status": "build_failed", "name": "bms_dut_v2", "entry": "bms_dut_step_v2", "dll": None,
                               "reason": "build failed: x.c(1): fatal error C1083"}), encoding="utf-8")
    ok, detail = dll_status(dll)
    assert not ok and "DUT_BUILD_FAILED" in detail and "C1083" in detail
    shipped = json.loads((DEFAULT_DLL_V2.parent / "build_record.json").read_text(encoding="utf-8"))
    if shipped.get("interface_probe") is None:
        pytest.skip("build/dut_v2 was built before the DUT builder 1.1.0: run tools/build_dut_dll.ps1")
    rec.write_text(json.dumps(shipped), encoding="utf-8")                   # the record of the shipped build, next to its DLL
    ok, detail = dll_status(dll)
    assert ok and "build record verified" in detail
