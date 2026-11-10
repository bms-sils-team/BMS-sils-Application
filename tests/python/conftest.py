"""Test-suite wide hooks.

BMS_REQUIRE_DLLS=1 (set by the merge gates, with ``pytest -rs``): a test skipped because a DUT DLL, a DUT build, the
DUT builder version or the MSVC toolchain is missing is reported as a failure instead of a skip. Without the switch
such a skip stays a skip, so a machine without MSVC can still run the rest of the suite; with it, a regression anchor
(the Tier A suites against the built DLLs, the team-firmware builds) can no longer be skipped silently and a green
run proves that the anchors ran (design 9.1 guardrails, critique C11).

Only skips whose reason names such a missing DLL or build are turned into failures (``DLL_SKIP_RE``); skips for other
reasons (no MATLAB engine, no downloaded data, network tests, platform checks) stay skips. Expected failures (xfail)
are never touched.
"""

from __future__ import annotations

import os
import re

import pytest

REQUIRE_DLLS_ENV = "BMS_REQUIRE_DLLS"
# the reasons the test suite gives when a DLL or a build is missing: "v2 DUT DLL not built", "DUT DLL not built",
# "the built-in DUT DLLs are not built (tools/build_dut_dll.ps1)", "build/dut_v2 was built before the DUT builder
# 1.1.0: run tools/build_dut_dll.ps1", "MSVC x64 not found", "no MSVC toolchain: ...", ...
DLL_SKIP_RE = re.compile(r"\bDLLs?\b|\bnot built\b|build_dut_dll|\bDUT builder\b|\bMSVC\b|\btoolchain\b", re.IGNORECASE)


def require_dlls() -> bool:
    """True when the environment asks for every DLL and build to be present (BMS_REQUIRE_DLLS=1)."""
    return os.environ.get(REQUIRE_DLLS_ENV, "").strip() == "1"


def skip_reason(report) -> str:
    """The reason text of a skipped test report (``longrepr`` is (file, line, reason) for skips)."""
    lr = report.longrepr
    if isinstance(lr, tuple) and len(lr) == 3:
        return str(lr[2])
    return str(lr or "")


def names_missing_dll_or_build(reason: str) -> bool:
    return bool(DLL_SKIP_RE.search(reason or ""))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if not (rep.skipped and require_dlls()) or hasattr(rep, "wasxfail"):
        return
    reason = skip_reason(rep)
    if names_missing_dll_or_build(reason):
        rep.outcome = "failed"
        rep.longrepr = (f"{REQUIRE_DLLS_ENV}=1: this test needs a DUT DLL or a build that is missing, so it was not run: "
                        f"{reason} (build the DLLs with tools/build_dut_dll.ps1 and check them with "
                        f"python -m bms_core.dut_build verify)")
