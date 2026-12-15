"""The notices of the standalone bundle: tools/standalone/NOTICE.md, the collector of the licence files
(tools/standalone/collect_licenses.py) and the check the smoke script makes of both (notice_problems).

A bundle that is passed on carries the work of others: Python packages, a compiler, a source derived from foxBMS, and
cell model files that are results derived from public data under CC BY 4.0. These tests keep the notice in step with
what the bundle holds (a new data source of a cell model file must be named), and the collector from losing a licence
file. They need no bundle and no build environment."""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from bms_core.safety_vocab import find_forbidden

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "standalone"))
import collect_licenses as cl  # noqa: E402
import smoke_standalone as smoke  # noqa: E402

NOTICE = ROOT / "tools" / "standalone" / "NOTICE.md"
APACHE = ("                                 Apache License\n                           Version 2.0, January 2004\n"
          "                        http://www.apache.org/licenses/\n\n   TERMS AND CONDITIONS FOR USE\n\n"
          "   1. Definitions.\n\n   END OF TERMS AND CONDITIONS\n")


def _package(name, licence, files, version="1.0"):
    return {"name": name, "version": version, "licence": licence, "files": [(p, d.encode("utf-8")) for p, d in files]}


def test_a_licence_file_is_found_by_its_name_or_its_folder():
    for path in ("pkg-1.0.dist-info/LICENSE", "pkg-1.0.dist-info/licenses/LICENSE.txt", "pkg/COPYING",
                 "pkg-1.0.dist-info/licenses/numpy/random/src/pcg64/LICENSE.md", "pandas-3.dist-info/LICENSES/BOTTLENECK_LICENCE",
                 "pkg-1.0.dist-info/licenses/vendored/terms.txt", "pkg-1.0.dist-info/NOTICE.md", "pkg/AUTHORS.rst"):
        assert cl.is_licence_file(path), path
    for path in ("pkg/license.py", "pkg/licenses/__init__.py", "pkg/__pycache__/license.cpython-312.pyc", "pkg/data.json",
                 "pkg/static/index.LICENSE.js", "pkg/README.md", "pkg-1.0.dist-info/METADATA", "pkg/licenses/terms.txt"):
        assert not cl.is_licence_file(path), path


def test_two_licence_files_of_one_name_in_one_package_both_stay(tmp_path):
    """Until 2026-11-23 a file was named after the package and its own name, and 28 of 115 overwrote another (numpy
    alone carries ten LICENSE.md of the libraries it bundles). The path is part of the name now."""
    numpy = _package("numpy", "BSD-3-Clause AND MIT", [
        ("numpy-2.dist-info/licenses/LICENSE.txt", "numpy itself"),
        ("numpy-2.dist-info/licenses/numpy/random/src/pcg64/LICENSE.md", "pcg64"),
        ("numpy-2.dist-info/licenses/numpy/random/src/philox/LICENSE.md", "philox"),
        ("numpy/random/LICENSE.md", "random")])
    index = cl.collect([numpy], tmp_path, python_licence=b"PSF")
    (entry,) = index["packages"]
    assert entry["files"] == ["numpy-licenses__LICENSE.txt", "numpy-licenses__numpy__random__src__pcg64__LICENSE.md",
                              "numpy-licenses__numpy__random__src__philox__LICENSE.md", "numpy-numpy__random__LICENSE.md"]
    assert [(tmp_path / f).read_text(encoding="utf-8") for f in entry["files"]] == ["numpy itself", "pcg64", "philox", "random"]
    assert index["python"] == ["Python-LICENSE.txt"] and (tmp_path / "Python-LICENSE.txt").read_bytes() == b"PSF"
    assert index["missing"] == [] and entry["note"] == ""


def test_a_package_without_a_licence_file_gets_the_apache_text_only_when_its_metadata_names_it(tmp_path):
    """streamlit 1.66.1 names the Apache License 2.0 and its wheel holds no licence file. The text is then taken from
    the other packages, when at least two of them carry the same terms; a package of another licence, or one whose
    licence is a choice, gets nothing, and the collection fails."""
    found = [_package("alpha", "Apache-2.0", [("alpha-1.dist-info/LICENSE", APACHE)]),
             _package("beta", "Apache Software License", [("beta-1.dist-info/licenses/LICENSE", APACHE.replace("\n\n", "\n \n"))]),
             _package("gamma", "MIT", [("gamma-1.dist-info/LICENSE", "MIT text")]),
             _package("streamlit", "Apache-2.0", []),
             _package("nolicence", "BSD-3-Clause", []),
             _package("either", "Apache-2.0 OR BSD-2-Clause", [])]
    index = cl.collect(found, tmp_path)
    by_name = {e["name"]: e for e in index["packages"]}
    assert by_name["streamlit"]["files"] == ["streamlit-LICENSE-Apache-2.0.txt"]
    assert "holds no licence file" in by_name["streamlit"]["note"] and "2 other files" in by_name["streamlit"]["note"]
    assert cl.apache_terms((tmp_path / "streamlit-LICENSE-Apache-2.0.txt").read_text(encoding="utf-8")) is not None
    assert index["missing"] == ["nolicence", "either"] and by_name["nolicence"]["files"] == []
    written = json.loads((tmp_path / cl.INDEX_JSON).read_text(encoding="ascii"))
    assert written == index
    table = (tmp_path / cl.INDEX_MD).read_text(encoding="utf-8")
    assert "| streamlit | 1.0 | Apache-2.0 | `streamlit-LICENSE-Apache-2.0.txt` (the wheel holds no licence file" in table
    assert "| nolicence | 1.0 | BSD-3-Clause | none (no licence file in the wheel, and none could be added) |" in table
    # one copy of the Apache terms alone is not taken for the text of the licence
    alone = cl.collect([found[0], found[3]], tmp_path / "alone")
    assert alone["missing"] == ["streamlit"]


def test_the_collector_ends_with_1_when_a_package_has_no_licence_text(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cl, "packages", lambda _d: [_package("gamma", "MIT", [("gamma-1.dist-info/LICENSE", "MIT text")]),
                                                    _package("nolicence", "BSD-3-Clause", [])])
    assert cl.main([str(tmp_path / "out")]) == 1
    out, err = capsys.readouterr()
    assert "ERROR: no licence text for nolicence" in err and "1 licence file(s) of 2 package(s)" in out.replace("2 licence", "1 licence")
    monkeypatch.setattr(cl, "packages", lambda _d: [_package("gamma", "MIT", [("gamma-1.dist-info/LICENSE", "MIT text")])])
    assert cl.main([str(tmp_path / "ok")]) == 0
    assert cl.main([]) == 2


# ------------------------------------------------------------------------------------------------- the notice
def _bundle(tmp_path: Path) -> Path:
    """What the notices check reads of a bundle: the notice, the cell model files, the foxBMS source and licences."""
    bundle = tmp_path / "bms_sils"
    (bundle / "engine").mkdir(parents=True)
    shutil.copytree(ROOT / "engine" / "plant", bundle / "engine" / "plant")
    target = bundle / "dut" / "examples" / "afe_host_i2c" / "firmware"
    target.mkdir(parents=True)
    shutil.copyfile(ROOT / "dut" / "examples" / "afe_host_i2c" / "firmware" / "soc_counting.c", target / "soc_counting.c")
    shutil.copyfile(NOTICE, bundle / "NOTICE.md")
    found = [_package(f"package{k}", "MIT", [(f"package{k}-1.dist-info/LICENSE", "MIT text")]) for k in range(20)]
    found.append(_package("pyinstaller", "GPLv2", [("pyinstaller-6.dist-info/COPYING.txt", "GPL with the bootloader exception")]))
    cl.collect(found, bundle / "licenses", python_licence=b"PSF")
    (bundle / "licenses" / "llvm-mingw-LICENSE.TXT").write_text("Apache-2.0 WITH LLVM-exception", encoding="ascii")
    return bundle


def test_the_notice_names_every_data_source_of_the_cell_model_files_and_the_work_of_others(tmp_path):
    """The cell model files are results derived from data under CC BY 4.0: the notice of the bundle names every DOI
    that one of them names, so a new data source of the identification cannot go out unnamed."""
    bundle = _bundle(tmp_path)
    assert smoke.notice_problems(bundle) == []
    named = {m.rstrip(".,)") for f in (ROOT / "engine" / "plant").glob("*.json")
             for m in re.findall(r"10\.\d{4,9}/[A-Za-z0-9._/-]+", f.read_text(encoding="utf-8"))}
    assert {"10.5281/zenodo.7235858", "10.5281/zenodo.10637534"} <= named and len(named) >= 4
    text = NOTICE.read_text(encoding="utf-8")
    assert all(doi in text for doi in named)
    assert "\n## 한국어 요약\n" in text and "not a legal review" in text and "법률 검토가 아닙니다" in text
    assert "public under the MIT License" in text and "Copyright (c) 2026 BMS SILS team" in text   # the platform's own terms
    assert find_forbidden(text) == []


def test_the_notices_check_says_what_a_bundle_lacks(tmp_path):
    bundle = _bundle(tmp_path)
    notice = bundle / "NOTICE.md"
    text = notice.read_text(encoding="utf-8")
    notice.write_text(text.replace("10.5281/zenodo.23627601", "10.5281/zenodo.0"), encoding="utf-8")
    assert smoke.notice_problems(bundle) == ["NOTICE.md does not name the source 10.5281/zenodo.23627601 of a cell model file"]
    notice.write_text(text, encoding="utf-8")
    (bundle / "licenses" / "package3-LICENSE").unlink()
    (bundle / "licenses" / "llvm-mingw-LICENSE.TXT").unlink()
    assert smoke.notice_problems(bundle) == ["licenses/llvm-mingw-LICENSE.TXT is missing",
                                             "package3: 1 listed licence file(s) are not in licenses/"]
    notice.unlink()
    assert "no NOTICE.md in the bundle" in smoke.notice_problems(bundle)


def test_the_build_script_stops_on_a_package_without_a_licence_and_copies_the_notice():
    script = (ROOT / "tools" / "standalone" / "build_standalone.ps1").read_text(encoding="utf-8")
    collect = script.index('collect_licenses.py") $lic')
    assert "if ($LASTEXITCODE -ne 0) { throw" in script[collect:collect + 200]
    assert 'Copy-Item (Join-Path $PSScriptRoot "NOTICE.md") (Join-Path $bundle "NOTICE.md")' in script
    assert "[switch]$Zip" in script and '".sha256"' in script and "CreateFromDirectory($bundle, $zipPath" in script


@pytest.mark.parametrize("name", ["collect_licenses.py", "smoke_standalone.py", "NOTICE.md"])
def test_the_files_of_the_notices_have_unix_line_ends(name):
    """The notice goes into the bundle byte for byte; the PowerShell script keeps the line ends git gives it."""
    assert b"\r" not in (ROOT / "tools" / "standalone" / name).read_bytes()
