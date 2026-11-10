"""Guardrails of the safety-concept implementation (design 9.1, decisions D-15 and D-18).

These hold before, during and after the safety work, whatever is added:

* REQSET-M50T-3S4P-V0 and REQSET-POC-ILLUSTRATIVE stay byte-identical (D-15: every run record, suite and
  dut/dut_params_v2.json names the V0 sha256), with LF line endings, so the hash on disk is the hash of a fresh
  checkout (.gitattributes: ``* text=auto eol=lf``);
* dut/dut_params_v2.json stays derived from exactly those V0 bytes;
* the evidence snapshot of 2026-11-06 is untouched: every file its MANIFEST.sha256 lists verifies and nothing was
  added; the re-judge fixtures copied from it verify against their MANIFEST.tsv;
* the pinned snapshot counts (174 M50T, 118 illustrative generated Tier A scenarios) stay;
* D-18: no research note (``research_*.md``) and no path under ``safety_research_internal`` is in the repository tree
  (tracked or untracked; git-ignored output folders are not part of the tree);
* the BMS_REQUIRE_DLLS switch of tests/python/conftest.py turns a skip for a missing DLL or build into a failure, so
  a gate run cannot pass with its regression anchors skipped.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
V0 = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
POC = ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml"
V0_SHA256 = "0b3d835f3df4868c007a605e47b9575ac773be2f8892bd2ae5144aad4c6f2294"
POC_SHA256 = "29b981b4854a8dee1395794c97417c1d80d73cc8c1984e5d4a42e88e82ea9039"
EVIDENCE = ROOT / "evidence" / "2026-11-06"
REJUDGE = ROOT / "tests" / "fixtures" / "rejudge"
EVIDENCE_FILES = 611


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ----------------------------------------------------------------------------- D-15: the oracle sources stay as they are
@pytest.mark.parametrize("path, sha", [(V0, V0_SHA256), (POC, POC_SHA256)], ids=["V0", "POC"])
def test_committed_requirement_sets_are_byte_identical_with_lf_line_endings(path, sha):
    raw = path.read_bytes()
    assert b"\r" not in raw, f"{path.name} has CR bytes: its sha256 would differ from a fresh checkout"
    assert hashlib.sha256(raw).hexdigest() == sha, f"{path.name} changed (D-15: it stays byte-identical)"


@pytest.mark.parametrize("path, sha", [(V0, V0_SHA256), (POC, POC_SHA256)], ids=["V0", "POC"])
def test_the_loader_reports_the_pinned_hash(path, sha):
    from bms_core.requirements import load_requirement_set

    assert load_requirement_set(path).sha256 == sha


def test_dut_params_v2_is_derived_from_the_v0_bytes():
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    src = params["derived_from"]
    assert src["reqset"] == "REQSET-M50T-3S4P-V0" and src["reqset_version"] == "0.1.0"
    assert src["reqset_sha256"] == V0_SHA256 == _sha(V0)
    assert (src["temperature_c"], src["np"]) == (25.0, 4)


# ----------------------------------------------------------------------------- recorded evidence stays reproducible
def test_evidence_snapshot_of_2026_11_06_is_untouched():
    lines = [ln for ln in (EVIDENCE / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == EVIDENCE_FILES
    listed = set()
    changed = []
    for ln in lines:
        sha, rel = ln.split("  ", 1)
        listed.add(rel)
        p = EVIDENCE / rel
        if not p.is_file() or _sha(p) != sha:
            changed.append(rel)
    assert not changed, f"evidence/2026-11-06 files changed or missing: {changed[:10]}"
    on_disk = {p.relative_to(EVIDENCE).as_posix() for p in EVIDENCE.rglob("*") if p.is_file()} - {"MANIFEST.sha256"}
    assert on_disk == listed, f"files added to or removed from evidence/2026-11-06: {sorted(on_disk ^ listed)[:10]}"


def test_rejudge_fixtures_verify_against_their_manifest():
    rows = [ln.split("\t") for ln in (REJUDGE / "MANIFEST.tsv").read_text(encoding="utf-8").splitlines()[1:] if ln.strip()]
    assert rows
    for rel, source, size, sha in rows:
        p = REJUDGE / rel
        assert p.is_file() and p.stat().st_size == int(size) and _sha(p) == sha, rel
        assert source.startswith("evidence/2026-11-06/"), rel


@pytest.mark.parametrize("reqset, count", [("REQSET-M50T-3S4P-V0", 174), ("REQSET-POC-ILLUSTRATIVE", 118)])
def test_pinned_generated_snapshot_counts(reqset, count):
    folder = ROOT / "scenarios" / "generated" / reqset
    assert len(list(folder.glob("*.yaml"))) == count


# ----------------------------------------------------------------------------- D-18: research notes stay outside
def _repository_tree() -> list[str]:
    """Repository-relative paths of every tracked or untracked file that is not git-ignored."""
    git = shutil.which("git")
    if git:
        res = subprocess.run([git, "-C", str(ROOT), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                             capture_output=True, timeout=120)
        if res.returncode == 0:
            return [p for p in res.stdout.decode("utf-8", errors="replace").split("\0") if p]
    skip = {".git", "runs", "build", "Output", "slprj", "slcov_output", "__pycache__", ".pytest_cache", "data"}
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in skip]
        out += [Path(dirpath, f).relative_to(ROOT).as_posix() for f in filenames]
    return out


def test_no_research_notes_in_the_repository_tree():
    tree = _repository_tree()
    assert tree, "could not list the repository tree"
    notes = [p for p in tree if Path(p).name.lower().startswith("research_") and p.lower().endswith(".md")]
    internal = [p for p in tree if "safety_research_internal" in p.lower()]
    assert not notes and not internal, f"D-18: research notes belong outside the repository: {(notes + internal)[:10]}"


# ----------------------------------------------------------------------------- BMS_REQUIRE_DLLS (tests/python/conftest.py)
def test_the_suite_s_dll_and_build_skip_reasons_are_recognised():
    from conftest import names_missing_dll_or_build

    for reason in ("v2 DUT DLL not built", "v1-as-v2 DLL not built", "DUT DLL not built", "v1 DUT DLL not built",
                   "v2 DUT DLLs not built", "v1 example DLL not built",
                   "the built-in DUT DLLs are not built (tools/build_dut_dll.ps1)",
                   "build/dut_v2/bms_dut_v2.dll not built (tools/build_dut_dll.ps1)",
                   "build/dut_v2 was built before the DUT builder 1.1.0: run tools/build_dut_dll.ps1",
                   "MSVC x64 not found (vswhere / BMS_VCVARS64)", "MSVC x64 not found",
                   "MSVC x64 or the team firmware fixtures missing", "no MSVC toolchain: vswhere not found"):
        assert names_missing_dll_or_build(reason), reason
    for reason in ("MATLAB engine package not importable", "run the MATLAB S6 export first", "no run folders",
                   "network test: set BMS_SILS_NET_TESTS=1", "Expt 4 cell D Set 1 part 1 .mpr not extracted",
                   "no closed-loop snapshot", "the launcher is a Windows PowerShell script",
                   "this Streamlit's AppTest cannot drive st.file_uploader", "tools/convert_mpr.py needs numpy",
                   "the committed S5 validity map validates no bin", "no Tier B smoke run exported"):
        assert not names_missing_dll_or_build(reason), reason


_PROBE_TESTS = '''
import pytest

@pytest.mark.skipif(True, reason="v2 DUT DLL not built")
def test_needs_dll():
    pass

def test_needs_builder():
    pytest.skip("build/dut_v2 was built before the DUT builder 1.1.0: run tools/build_dut_dll.ps1")

@pytest.fixture
def toolchain():
    pytest.skip("MSVC x64 not found")

def test_needs_msvc(toolchain):
    pass

@pytest.mark.skipif(True, reason="MATLAB engine package not importable")
def test_needs_matlab():
    pass

@pytest.mark.xfail(reason="DUT DLL not built", run=False)
def test_expected_failure():
    pass

def test_plain():
    pass
'''


def _probe(folder: Path, require: bool) -> tuple[int, str]:
    """Run the probe tests with a copy of tests/python/conftest.py in a pytest of their own."""
    folder.mkdir()
    shutil.copyfile(Path(__file__).with_name("conftest.py"), folder / "conftest.py")
    (folder / "test_probe.py").write_text(_PROBE_TESTS, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "BMS_REQUIRE_DLLS"}
    if require:
        env["BMS_REQUIRE_DLLS"] = "1"
    res = subprocess.run([sys.executable, "-P", "-m", "pytest", str(folder), "-q", "-rs", "-p", "no:cacheprovider",
                          "--rootdir", str(folder)], cwd=folder, env=env, capture_output=True, text=True, timeout=300)
    return res.returncode, res.stdout + res.stderr


def test_require_dlls_turns_dll_and_build_skips_into_failures(tmp_path):
    rc, out = _probe(tmp_path / "off", require=False)
    assert rc == 0, out
    assert "1 passed, 4 skipped, 1 xfailed" in out, out
    rc, out = _probe(tmp_path / "on", require=True)
    assert rc == 1, out
    # the DLL / builder / toolchain skips fail (a skipif or fixture skip fails in setup: reported as an error)
    assert "1 failed" in out and "2 errors" in out and "1 skipped" in out and "1 xfailed" in out, out
    assert "BMS_REQUIRE_DLLS=1: this test needs a DUT DLL or a build that is missing" in out, out
    assert "MATLAB engine package not importable" in out          # the other skip is still a skip
