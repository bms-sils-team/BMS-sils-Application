"""tools/get_data.py offline: tiny synthetic archives, a fake downloader and a fake converter.

Covered: set selection and --only, a full run and an idempotent second run, member filters
(Expt 4: exactly the 9 Set 1 .mpr of cells B, D, E, F plus three folders; Oxford: the rule of
oxford2026_extract), unsafe member paths, CRC failures, SHA-256 mismatches that must never
overwrite, --source copies with fallback, the long-path refusal, BMS_SILS_DATA, --dry-run,
disk space, galvani missing, resume of a partial download, exit codes; and the review fixes:
unusable data roots and --source (missing drive, the PowerShell quote trap, a file in the way,
no permission) end with a message and exit code 2, one run at a time per data root (lock,
killed holder, per-process temporary names), an offline run fails fast, Ctrl+C stops at once,
the note on BMS_SILS_DATA after a run with another data root, the message for a wrong Python,
one long-path limit in the totals.
The network tests (a real Zenodo download, the Mendeley "Download All" link) run only with
BMS_SILS_NET_TESTS=1.
"""
from __future__ import annotations

import _thread
import contextlib
import dataclasses
import hashlib
import importlib.util
import io
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import zipfile
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
NET = os.environ.get("BMS_SILS_NET_TESTS", "").strip() == "1"


def _load_tool():
    spec = importlib.util.spec_from_file_location("get_data", REPO / "tools" / "get_data.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["get_data"] = mod
    spec.loader.exec_module(mod)
    return mod


gd = _load_tool()
REAL_DOWNLOAD_ZENODO = gd.download_zenodo          # the world fixture replaces these two
REAL_FREE_BYTES = gd.free_bytes

EXPT4 = "Expt 4 - Drive Cycle Aging (Control)/"
SET1 = EXPT4 + "Raw Data/Degradation Cycling/Set 1/"
SET1_MPR = [   # the 18 Set 1 .mpr of the published Expt 4 archive (names verbatim, note the double spaces)
    "NDK - LG M50 deg - exp 4 - rig 2 - 10degC - cell A (part 2)_CC1.mpr",
    "NDK - LG M50 deg - exp 4 - rig 2 - 10degC - cell A (part 3, after fix)_CC1.mpr",
    "NDK - LG M50 deg - exp 4 - rig 2 - 10degC - cell A_CC1.mpr",
    "NDK - LG M50 deg - exp 4 - rig 2 - 10degC - cell B  (part 2)_CC2.mpr",
    "NDK - LG M50 deg - exp 4 - rig 2 - 10degC - cell B_CC2.mpr",
    "NDK - LG M50 deg - exp 4 - rig 2 - 10degC - cell C  (part 2)_CC3.mpr",
    "NDK - LG M50 deg - exp 4 - rig 2 - 10degC - cell C_CC3.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell D (part 2)_CE1.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell D (part 3)_CE1.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell D_CE1.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell E  (part 2)_CE2.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell E_CE2.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 40degC - cell F  (part 2)_CE3.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 40degC - cell F_CE3.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 40degC - cell G  (part 2)_CE4.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 40degC - cell G_CE4.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 40degC - cell H  (part 2)_CE5.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 40degC - cell H_CE5.mpr",
]
WANTED_MPR = [   # B: 2 parts, D: 3 parts, E: 2 parts, F: 2 parts
    "NDK - LG M50 deg - exp 4 - rig 2 - 10degC - cell B  (part 2)_CC2.mpr",
    "NDK - LG M50 deg - exp 4 - rig 2 - 10degC - cell B_CC2.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell D (part 2)_CE1.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell D (part 3)_CE1.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell D_CE1.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell E  (part 2)_CE2.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell E_CE2.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 40degC - cell F  (part 2)_CE3.mpr",
    "NDK - LG M50 deg - exp 4 - rig 5 - 40degC - cell F_CE3.mpr",
]
EXPT4_KEEP = [   # files of the three folders in the synthetic archive (all must be extracted)
    EXPT4 + "Processed Timeseries Data/0.1C Voltage Curves/cell D/Expt 4 - cell D - RPT0 - 0.1C discharge data.csv",
    EXPT4 + "Processed Timeseries Data/GITT Voltage Curves/cell B/Expt 4 - cell B - RPT1 - GITT data.csv",
    EXPT4 + "Settings/Expt_4_DriveCycle.txt",
    EXPT4 + "Summary Data/Performance Summary/Expt 4 - cell D (25degC) - Processed Data.csv",
]
EXPT4_SKIP = [   # never extracted
    EXPT4 + "Raw Data/Degradation Cycling/Set 2/NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell D_CE1.mpr",
    EXPT4 + "Raw Data/Performance Checks/cell D/RPT0.mpr",
    SET1 + "notes.txt",
    SET1 + "old/NDK - LG M50 deg - exp 4 - rig 5 - 25degC - cell D_CE1.mpr",
    EXPT4 + "Settings Backup/old.txt",
    EXPT4 + "readme.txt",
]
OX = "Battery_Digital_Twin/data/laboratory/lg_m50/"
OX_KEEP = [OX + "measured/lg_m50_lab_01_measured_cell_0036.csv", OX + "measured/manifest.json",
           OX + "current_profiles/lg_m50_lab_01.txt", OX + "validation/UPPER.CSV"]
OX_SKIP = [OX + "make_figures.py", OX + "measured/model.onnx", "Battery_Digital_Twin/README.md",
           "Battery_Digital_Twin/frontend/public/data/laboratory/lg_m50/measured/lg_m50_lab_01_measured_cell_0036.csv",
           "Battery_Digital_Twin/data/laboratory/other_cell/x.csv"]
BDD = "Battery Degradation Data/"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def make_zip(entries, method=zipfile.ZIP_DEFLATED) -> bytes:
    """entries: (name, bytes) for files, (name ending in '/', None) for folders."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", method) as zf:
        for name, data in entries:
            if data is None:
                zf.writestr(zipfile.ZipInfo(name), b"")
            else:
                zf.writestr(name, data)
    return buf.getvalue()


def blob(name: str) -> bytes:
    return f"content of {name}\n".encode() * 3


class World:
    """A synthetic manifest, remote files and the folders of the data root."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.data = tmp / "data"
        self.remote: dict[tuple[str, str], bytes] = {}
        self.datasets: list[dict] = []
        self.bdd_zip = make_zip([(BDD, None), (BDD + "empty folder/", None), (BDD + "Timeseries/a.csv", b"1,2\n"),
                                 (BDD + "Extracted Data/b.csv", b"3,4\n" * 50)])
        self.expt4_zip = make_zip([(EXPT4, None), (EXPT4 + "Processed Timeseries Data/", None), (EXPT4 + "Raw Data/", None)]
                                  + [(n, blob(n)) for n in EXPT4_KEEP + EXPT4_SKIP]
                                  + [(SET1 + n, blob(n)) for n in SET1_MPR])
        self.ox_zip = make_zip([(OX + "measured/", None)] + [(n, blob(n)) for n in OX_KEEP + OX_SKIP])
        self.m50_zip = make_zip([("M50/Electrical/", None), ("M50/M50 Data ReadMe.txt", b"m50 readme")])
        self.men_zip = make_zip([("Full factorial/1_Single_cell/c1.csv", b"x" * 100), ("Full factorial/readme.txt", b"r")])
        self.add("zenodo_4032561", "10.5281/zenodo.4032561", {"LGM50_cell02.csv": b"a,b\n1,2\n", "LGM50_cell03.csv": b"c\n3\n"})
        self.add("zenodo_17348838", "10.5281/zenodo.17348838", {"ReadMeFile_v1.txt": b"read me\n"})
        self.add("zenodo_7235858", "10.5281/zenodo.7235858", {"Battery Degradation Data.zip": self.bdd_zip})
        self.add("zenodo_10637534", "10.5281/zenodo.10637534", {
            "Expt 4 - Drive Cycle Aging (Control).zip": self.expt4_zip, "experiment_metadata.xlsx": b"xlsx",
            "Battery_Degradation_Data_example_notebook.ipynb": b"{}"})
        self.add("zenodo_23627601", "10.5281/zenodo.23627601", {
            "Battery_Digital_Twin.zip": self.ox_zip, "README.md": b"# readme", "LICENSE.txt": b"CC BY 4.0"})
        self.add("zenodo_6421061", "10.5281/zenodo.6421061", {"M50.zip": self.m50_zip, "ReadMe.txt": b"thermal"})
        self.add("mendeley_zh58byr53c", "10.17632/zh58byr53c.2", {"mendeley.zip": self.men_zip}, key="zh58byr53c")
        self.write_manifest()

    def add(self, folder: str, doi: str, files: dict[str, bytes], key: str | None = None) -> None:
        key = key or folder.split("_", 1)[1]
        self.datasets.append({"folder": folder, "doi": doi, "role": "test",
                              "files": [{"name": n, "size_bytes": len(b), "sha256": sha(b)} for n, b in files.items()]})
        for n, b in files.items():
            self.remote[(key, n)] = b

    def write_manifest(self) -> None:
        self.manifest = self.tmp / "manifest.yaml"
        self.manifest.write_text(yaml.safe_dump({"datasets": self.datasets}, sort_keys=False), encoding="utf-8")

    def set_file(self, folder: str, name: str, data: bytes) -> None:
        """Replace a file of the synthetic record (remote copy and manifest entry)."""
        key = "zh58byr53c" if folder.startswith("mendeley") else folder.split("_", 1)[1]
        self.remote[(key, name)] = data
        for ds in self.datasets:
            if ds["folder"] == folder:
                for f in ds["files"]:
                    if f["name"] == name:
                        f["size_bytes"], f["sha256"] = len(data), sha(data)
        self.write_manifest()


class FakeHost:
    """Stands in for download_zenodo / download_mendeley: writes <name>.part from World.remote."""

    def __init__(self, world: World):
        self.world = world
        self.calls: list[str] = []
        self.served: dict[str, bytes] = {}       # name -> bytes served instead of the real ones
        self.md5: dict[str, str] = {}            # name -> MD5 claimed by the host
        self.mendeley_error: str | None = None

    def _serve(self, key: str, name: str, folder_dir: Path) -> Path:
        self.calls.append(name)
        data = self.served.get(name, self.world.remote[(key, name)])
        part = folder_dir / (name + ".part")
        part.write_bytes(data)
        return part

    def zenodo(self, record, name, size, folder_dir, connections):
        part = self._serve(record, name, folder_dir)
        return part, self.md5.get(name, hashlib.md5(part.read_bytes()).hexdigest())

    def mendeley(self, dataset_id, version, name, size, folder_dir, connections):
        if self.mendeley_error:
            self.calls.append(name)
            raise gd.ManualDownloadNeeded(self.mendeley_error)
        return self._serve(dataset_id, name, folder_dir)


@pytest.fixture
def world(tmp_path, monkeypatch):
    try:
        cm = gd.tool("convert_mpr")
    except ImportError:
        pytest.skip("tools/convert_mpr.py needs numpy")
    w = World(tmp_path)
    w.host = FakeHost(w)
    w.converted = []

    def fake_convert(src, out_csv, out_json, data_root=None, force=False, log=print, **_):
        w.converted.append(Path(src).name)
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        out_csv.write_text("t_s,i_a,v_v\n0,1,3.7\n", encoding="utf-8")
        side = {"converter_version": cm.CONVERTER_VERSION, "source_sha256": sha(Path(src).read_bytes()),
                "source_size_bytes": Path(src).stat().st_size, "source_path": Path(src).as_posix()}
        out_json.write_text(json.dumps(side), encoding="utf-8")
        log(f"wrote {out_csv}")
        return side

    monkeypatch.setattr(cm, "convert", fake_convert)
    monkeypatch.setattr(gd, "DEFAULT_MANIFEST", w.manifest)
    monkeypatch.setattr(gd, "download_zenodo", w.host.zenodo)
    monkeypatch.setattr(gd, "download_mendeley", w.host.mendeley)
    monkeypatch.setattr(gd, "free_bytes", lambda path: 10**13)
    monkeypatch.setattr(gd, "long_paths_enabled", lambda: True)
    monkeypatch.setattr(gd, "galvani_available", lambda: True)
    monkeypatch.setitem(gd.ARCHIVES, "mendeley_zh58byr53c",
                        dataclasses.replace(gd.ARCHIVES["mendeley_zh58byr53c"], archive="mendeley.zip"))
    monkeypatch.delenv("BMS_SILS_DATA", raising=False)
    return w


def run(w: World, capsys, *args: str) -> tuple[int, str]:
    rc = gd.main([*args, "--data-root", str(w.data)])
    return rc, capsys.readouterr().out


def tree(root: Path) -> dict:
    """Every path under root with size and modification time (to prove that nothing changed)."""
    if not root.exists():
        return {}
    return {p.relative_to(root).as_posix(): (p.is_file() and p.stat().st_size, p.stat().st_mtime_ns)
            for p in root.rglob("*")}


def files_under(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def summary(out: str) -> dict[str, dict[str, int]]:
    rows = {}
    for text in out.splitlines():
        m = re.match(r"^  ((?:zenodo|mendeley)_\w+)((?:\s+[\d,]+){7})\s*$", text)
        if m:
            rows[m.group(1)] = dict(zip(gd.COLUMNS, (int(x.replace(",", "")) for x in m.group(2).split())))
    return rows


def zi(name: str) -> zipfile.ZipInfo:
    return zipfile.ZipInfo(name)


# ---------------------------------------------------------------- selection
def test_sets_follow_the_specification():
    assert gd.SETS["small"] == ("zenodo_4032561", "zenodo_17348838")
    assert set(gd.SETS["ident"]) == {"zenodo_7235858", "zenodo_10637534", "zenodo_23627601",
                                     "zenodo_4032561", "zenodo_17348838"}
    assert set(gd.SETS["all"]) == set(gd.SETS["ident"]) | {"zenodo_6421061", "mendeley_zh58byr53c"}
    assert set(gd.ORDER) == set(gd.SETS["all"])


def test_choose_folders_set_and_only():
    import argparse
    entries = {d["folder"]: d for d in yaml.safe_load((REPO / "docs" / "data_manifest.yaml").read_text(encoding="utf-8"))["datasets"]}
    ap = argparse.ArgumentParser()
    folders, label = gd.choose_folders(ap, entries, None, None)
    assert label == "--set ident" and folders[-1] == "zenodo_10637534" and set(folders) == set(gd.SETS["ident"])
    assert gd.choose_folders(ap, entries, "small", None)[0] == ["zenodo_4032561", "zenodo_17348838"]
    # --only without --set: any folder of the manifest; record ids and trailing separators are accepted
    assert gd.choose_folders(ap, entries, None, ["zenodo_6421061"])[0] == ["zenodo_6421061"]
    assert gd.choose_folders(ap, entries, None, ["zh58byr53c", "4032561\\"])[0] == ["zenodo_4032561", "mendeley_zh58byr53c"]
    # --only within --set
    assert gd.choose_folders(ap, entries, "small", ["zenodo_17348838"])[0] == ["zenodo_17348838"]
    with pytest.raises(SystemExit) as e:
        gd.choose_folders(ap, entries, "small", ["zenodo_7235858"])
    assert e.value.code == 2
    with pytest.raises(SystemExit):
        gd.choose_folders(ap, entries, None, ["zenodo_1"])


def test_expt4_filter_selects_exactly_nine_set1_mpr_and_three_folders():
    names = ([EXPT4, EXPT4 + "Processed Timeseries Data/", EXPT4 + "Settings/", EXPT4 + "Raw Data/", SET1]
             + EXPT4_KEEP + EXPT4_SKIP + [SET1 + n for n in SET1_MPR])
    picked = [n for n in names if gd.select_expt4(zi(n))]
    files = [n for n in picked if not n.endswith("/")]
    assert sorted(n[len(SET1):] for n in files if n.startswith(SET1)) == sorted(WANTED_MPR)
    assert sorted(n for n in files if not n.startswith(SET1)) == sorted(EXPT4_KEEP)
    assert sorted(n for n in picked if n.endswith("/")) == sorted([EXPT4 + "Processed Timeseries Data/",
                                                                   EXPT4 + "Settings/"])
    assert len(WANTED_MPR) == 9 and len(SET1_MPR) == 18


def test_oxford_filter_is_the_matlab_rule():
    keep = OX_KEEP + [OX + ".csv", "Battery_Digital_Twin\\data\\laboratory\\lg_m50\\win.json"]
    skip = OX_SKIP + [OX + "measured/", OX + "noext", OX + "a.csv.gz", "Battery_Digital_Twin/data/laboratory/lg_m50"]
    assert [n for n in keep if not gd.select_oxford(zi(n))] == []
    assert [n for n in skip if gd.select_oxford(zi(n))] == []
    assert gd.matlab_ext("a/b.tar.gz") == ".gz" and gd.matlab_ext("a/.csv") == ".csv" and gd.matlab_ext("a/b") == ""


@pytest.mark.parametrize("name, why", [
    ("../evil.txt", "'..'"), ("sub/../../evil.txt", "'..'"), ("a\\..\\..\\evil.txt", "'..'"),
    ("/abs/evil.txt", "absolute"), ("\\abs\\evil.txt", "absolute"), ("C:/evil.txt", "drive letter"),
    ("c:evil.txt", "drive letter"), ("dir/file.txt:stream", "':'"), ("dir/.../x", "dots"), ("dir/.. /x", "dots"),
    ("", "empty"), ("./", "empty")])
def test_member_parts_refuses_unsafe_paths(name, why):
    with pytest.raises(gd.UnsafeMember, match=re.escape(why)):
        gd.member_parts(name)


def test_member_parts_accepts_normal_paths():
    assert gd.member_parts("a/b/c d.txt") == ("a", "b", "c d.txt")
    assert gd.member_parts("a\\b.txt") == ("a", "b.txt")
    assert gd.member_parts("./a//b/") == ("a", "b")
    assert gd.member_parts("cell B  (part 2)_CC2.mpr") == ("cell B  (part 2)_CC2.mpr",)


# ---------------------------------------------------------------- full runs
def test_full_run_then_second_run_does_nothing(world, capsys):
    w = world
    rc, out = run(w, capsys, "--set", "all")
    assert rc == 0, out
    assert "Result: everything requested is present and verified." in out
    assert sorted(w.host.calls) == sorted(n for (_, n) in w.remote)
    d = w.data
    # Battery Degradation Data.zip: everything, including the empty folder
    assert files_under(d / "zenodo_7235858") == {"Battery Degradation Data.zip", BDD + "Timeseries/a.csv",
                                                 BDD + "Extracted Data/b.csv"}
    assert (d / "zenodo_7235858" / BDD / "empty folder").is_dir()
    # Expt 4: the three folders and exactly the 9 Set 1 .mpr of B, D, E, F, then their conversions
    expt4 = files_under(d / "zenodo_10637534")
    derived = {n for n in expt4 if n.startswith("derived/")}
    assert expt4 - derived == ({"Expt 4 - Drive Cycle Aging (Control).zip", "experiment_metadata.xlsx",
                                "Battery_Degradation_Data_example_notebook.ipynb"}
                               | set(EXPT4_KEEP) | {SET1 + n for n in WANTED_MPR})
    assert derived == {"derived/" + SET1 + n[:-4] + ext for n in WANTED_MPR for ext in (".csv", ".json")}
    assert sorted(w.converted) == sorted(WANTED_MPR)
    assert not (d / "zenodo_10637534" / EXPT4 / "Raw Data" / "Performance Checks").exists()
    # Oxford: only the lg_m50 data members
    assert files_under(d / "zenodo_23627601") == {"Battery_Digital_Twin.zip", "README.md", "LICENSE.txt", *OX_KEEP}
    assert files_under(d / "mendeley_zh58byr53c") == {"mendeley.zip", "Full factorial/1_Single_cell/c1.csv",
                                                      "Full factorial/readme.txt"}
    for n in EXPT4_KEEP:
        assert (d / "zenodo_10637534" / n).read_bytes() == blob(n)
    s = summary(out)
    assert s["zenodo_10637534"] == {"present": 0, "downloaded": 3, "copied": 0, "extracted": 4 + 9, "converted": 9,
                                    "missing": 0, "failed": 0}
    assert s["mendeley_zh58byr53c"]["extracted"] == 2 and s["zenodo_23627601"]["extracted"] == 4
    assert f"summary: {len(w.remote)} present ({len(w.remote)} hash OK), 0 missing, 0 pending, 0 errors" in out
    # no temporary files are left behind
    assert not [p for p in d.rglob("*") if p.name.endswith((".part", ".parts.json", ".tmp"))]

    before = tree(d)
    w.host.calls.clear()
    w.converted.clear()
    rc, out = run(w, capsys, "--set", "all")
    assert rc == 0, out
    assert w.host.calls == [] and w.converted == []
    assert tree(d) == before
    assert "Nothing to do: everything requested was already present and verified" in out
    assert "Download: 0 files, 0 B\n" in out and "Extract:  0 files, 0 B\n" in out and "Convert:  0 .mpr files\n" in out
    s = summary(out)
    for folder, counts in s.items():
        assert counts["downloaded"] == counts["copied"] == counts["extracted"] == counts["converted"] == 0, folder
        assert counts["missing"] == counts["failed"] == 0, folder
    assert s["zenodo_10637534"]["present"] == 3 + 4 + 9 + 9


def test_final_check_reuses_the_hashes_of_the_run(world, capsys, monkeypatch):
    w = world
    hashed = []
    original = gd.file_hashes

    def counting(path, with_md5=False):
        hashed.append(Path(path).name)
        return original(path, with_md5)

    monkeypatch.setattr(gd, "file_hashes", counting)
    rc, out = run(w, capsys, "--set", "small")
    assert rc == 0, out
    assert sorted(hashed) == sorted(n + ".part" for n in ("LGM50_cell02.csv", "LGM50_cell03.csv", "ReadMeFile_v1.txt"))
    assert "3 present (3 hash OK)" in out


def test_only_and_bms_sils_data(world, capsys, monkeypatch):
    w = world
    envroot = w.tmp / "env data"
    monkeypatch.setenv("BMS_SILS_DATA", f"  {envroot}  ")
    assert gd.default_data_root() == envroot
    rc = gd.main(["--only", "zenodo_6421061"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert f"Data root: {envroot}" in out
    assert files_under(envroot) == {"zenodo_6421061/M50.zip", "zenodo_6421061/ReadMe.txt",
                                    "zenodo_6421061/M50/M50 Data ReadMe.txt"}
    assert (envroot / "zenodo_6421061" / "M50" / "Electrical").is_dir()
    assert sorted(w.host.calls) == ["M50.zip", "ReadMe.txt"]
    monkeypatch.setenv("BMS_SILS_DATA", "   ")
    assert gd.default_data_root() == REPO.parent / "data"
    monkeypatch.delenv("BMS_SILS_DATA")
    assert gd.default_data_root() == REPO.parent / "data"


def test_verify_data_and_convert_mpr_honour_bms_sils_data(tmp_path, monkeypatch, capsys):
    vd = gd.tool("verify_data")
    root = tmp_path / "envroot"
    (root / "ds").mkdir(parents=True)
    (root / "ds" / "f.bin").write_bytes(b"hello")
    manifest = tmp_path / "m.yaml"
    manifest.write_text(yaml.safe_dump({"datasets": [{"folder": "ds", "files": [
        {"name": "f.bin", "size_bytes": 5, "sha256": sha(b"hello")}]}]}), encoding="utf-8")
    monkeypatch.setenv("BMS_SILS_DATA", str(root))
    assert vd.default_data_root() == root
    assert vd.main(["--manifest", str(manifest)]) == 0
    out = capsys.readouterr().out
    assert f"data root: {root}" in out and "present   f.bin: 5 B, sha256 OK" in out
    monkeypatch.setenv("BMS_SILS_DATA", "")
    assert vd.default_data_root() == vd.DEFAULT_DATA_ROOT == REPO.parent / "data"
    try:
        cm = gd.tool("convert_mpr")
    except ImportError:
        pytest.skip("tools/convert_mpr.py needs numpy")
    monkeypatch.setenv("BMS_SILS_DATA", str(root))
    assert cm.default_data_root() == root
    src = root / "ds" / "Set 1" / "x.mpr"
    src.parent.mkdir()
    src.write_bytes(b"mpr")
    seen = {}

    def fake_convert(s, out_csv, out_json, data_root=None, **_):
        seen.update(src=s, csv=out_csv, root=data_root)
        return {}

    monkeypatch.setattr(cm, "convert", fake_convert)
    assert cm.main([str(src)]) == 0
    assert seen["root"] == root and seen["csv"] == (root / "ds" / "derived" / "Set 1" / "x.csv").resolve()
    monkeypatch.delenv("BMS_SILS_DATA")
    assert cm.default_data_root() == cm.DEFAULT_DATA_ROOT == REPO.parent / "data"


def test_dry_run_changes_nothing(world, capsys):
    w = world
    rc, out = run(w, capsys, "--set", "all", "--dry-run")
    assert rc == 0, out
    assert not w.data.exists() and w.host.calls == []
    assert "DRY RUN" in out and "(does not exist yet)" in out
    total = sum(len(b) for b in w.remote.values())
    assert f"Download: {len(w.remote)} files, {total:,} B" in out
    assert "Disk space: about" in out and "-> enough" in out
    # a partly filled data root: the dry run reports and leaves every file as it is
    assert run(w, capsys, "--set", "small")[0] == 0
    zdir = w.data / "zenodo_7235858"
    zdir.mkdir()
    (zdir / "Battery Degradation Data.zip").write_bytes(w.bdd_zip)
    (zdir / BDD / "Timeseries").mkdir(parents=True)
    (zdir / BDD / "Timeseries" / "a.csv").write_bytes(b"1,2\n")
    (w.data / "zenodo_4032561" / "LGM50_cell03.csv").write_bytes(b"different, longer content\n")
    before = tree(w.data)
    w.host.calls.clear()
    rc, out = run(w, capsys, "--set", "all", "--dry-run")
    assert rc == 0
    assert tree(w.data) == before and w.host.calls == []
    assert "1 already there (by size; the CRC-32 is checked in a real run), 1 to extract" in out
    assert "STOP" in out and "LGM50_cell03.csv exists with 26 bytes instead of 4" in out


def test_not_enough_disk_space_stops_before_anything(world, capsys, monkeypatch):
    w = world
    monkeypatch.setattr(gd, "free_bytes", lambda path: 1000)
    rc, out = run(w, capsys, "--set", "ident")
    assert rc == 1
    assert "STOPPED before changing anything: not enough free disk space" in out
    assert not w.data.exists() and w.host.calls == []


# ---------------------------------------------------------------- refusals and failures
@pytest.mark.parametrize("bad", ["../evil.txt", "sub/../../evil.txt", "C:/evil.txt", "/abs/evil.txt"])
def test_unsafe_members_refuse_the_whole_archive(world, capsys, bad):
    w = world
    w.set_file("zenodo_7235858", "Battery Degradation Data.zip", make_zip([(BDD + "ok.txt", b"ok"), (bad, b"evil")]))
    rc, out = run(w, capsys, "--only", "zenodo_7235858")
    assert rc == 1
    assert "refused as unsafe" in out and "Nothing was extracted" in out
    assert files_under(w.data) == {"zenodo_7235858/Battery Degradation Data.zip"}
    assert not [p for p in w.tmp.rglob("evil*")]
    assert summary(out)["zenodo_7235858"]["failed"] == 1


def test_crc_failure_is_not_written(world, capsys):
    w = world
    good = make_zip([(BDD + "ok.txt", b"fine"), (BDD + "bad.txt", b"0123456789abcdef")], method=zipfile.ZIP_STORED)
    assert good.count(b"0123456789abcdef") == 1
    w.set_file("zenodo_7235858", "Battery Degradation Data.zip", good.replace(b"0123456789abcdef", b"0123456789abcdeX"))
    rc, out = run(w, capsys, "--only", "zenodo_7235858")
    assert rc == 1
    assert "Bad CRC-32" in out and "could not be extracted" in out
    folder = w.data / "zenodo_7235858"
    assert (folder / BDD / "ok.txt").read_bytes() == b"fine"
    assert not (folder / BDD / "bad.txt").exists()
    assert not [p for p in folder.iterdir() if p.name.startswith(gd.EXTRACT_TMP)]       # no temporary file left
    assert summary(out)["zenodo_7235858"] == {"present": 0, "downloaded": 1, "copied": 0, "extracted": 1, "converted": 0,
                                              "missing": 0, "failed": 1}


def test_existing_file_with_other_content_is_never_overwritten(world, capsys):
    w = world
    folder = w.data / "zenodo_10637534"
    folder.mkdir(parents=True)
    wrong = b"x" * len(w.expt4_zip)                    # same size, other bytes: only the SHA-256 tells
    (folder / "Expt 4 - Drive Cycle Aging (Control).zip").write_bytes(wrong)
    rc, out = run(w, capsys, "--only", "zenodo_10637534")
    assert rc == 1
    assert "exists but differs from the manifest" in out and "It was left untouched" in out
    assert (folder / "Expt 4 - Drive Cycle Aging (Control).zip").read_bytes() == wrong
    assert "Expt 4 - Drive Cycle Aging (Control).zip" not in w.host.calls
    assert sorted(w.host.calls) == ["Battery_Degradation_Data_example_notebook.ipynb", "experiment_metadata.xlsx"]
    assert not (folder / EXPT4).exists() and w.converted == []          # no extraction from a wrong archive
    assert "extraction and conversion of this folder wait" in out


def test_downloaded_file_with_wrong_sha256_is_not_put_in_place(world, capsys):
    w = world
    w.host.served["LGM50_cell02.csv"] = b"A,B\n1,2\n"              # the host's MD5 matches these bytes
    rc, out = run(w, capsys, "--only", "zenodo_4032561")
    assert rc == 1
    folder = w.data / "zenodo_4032561"
    assert not (folder / "LGM50_cell02.csv").exists()
    assert (folder / "LGM50_cell02.csv.part").read_bytes() == b"A,B\n1,2\n"
    assert "differs from the manifest" in out and "NOT put in place" in out
    assert (folder / "LGM50_cell03.csv").is_file()                 # the other file of the folder is fine
    # a correct copy put there by hand later is accepted; the kept partial download is cleaned up
    (folder / "LGM50_cell02.csv").write_bytes(b"a,b\n1,2\n")
    (folder / "LGM50_cell02.csv.parts.json").write_text('{"done": [0], "n": 1}', encoding="utf-8")
    rc, out = run(w, capsys, "--only", "zenodo_4032561")
    assert rc == 0, out
    assert not (folder / "LGM50_cell02.csv.part").exists()


def test_damaged_download_is_removed(world, capsys):
    w = world
    w.host.md5["ReadMeFile_v1.txt"] = "0" * 32
    rc, out = run(w, capsys, "--only", "zenodo_17348838")
    assert rc == 1
    assert "the download was damaged" in out
    assert files_under(w.data) == set()


def test_extracted_file_that_differs_is_reported_not_overwritten(world, capsys):
    w = world
    assert run(w, capsys, "--only", "zenodo_23627601")[0] == 0
    member = w.data / "zenodo_23627601" / OX_KEEP[0]
    changed = bytearray(member.read_bytes())
    changed[0] ^= 1                                               # same size, other CRC-32
    member.write_bytes(bytes(changed))
    rc, out = run(w, capsys, "--only", "zenodo_23627601")
    assert rc == 1
    assert member.read_bytes() == bytes(changed)
    assert "1 file already there but different from Battery_Digital_Twin.zip" in out
    s = summary(out)["zenodo_23627601"]
    assert s["failed"] == 1 and s["present"] == 3 + 3 and s["extracted"] == 0


# ---------------------------------------------------------------- --source
def test_source_copy_is_checked_and_falls_back_to_download(world, capsys):
    w = world
    src = w.tmp / "teammate"
    (src / "zenodo_4032561").mkdir(parents=True)
    (src / "zenodo_4032561" / "LGM50_cell02.csv").write_bytes(b"a,b\n1,2\n")       # good copy
    (src / "zenodo_17348838").mkdir()
    (src / "zenodo_17348838" / "ReadMeFile_v1.txt").write_bytes(b"READ ME\n")      # same size, other content
    rc, out = run(w, capsys, "--set", "small", "--source", str(src))
    assert rc == 0, out
    assert sorted(w.host.calls) == ["LGM50_cell03.csv", "ReadMeFile_v1.txt"]
    assert "copied     LGM50_cell02.csv (SHA-256 OK)" in out
    assert "its SHA-256" in out and "differs from the manifest" in out
    assert (w.data / "zenodo_17348838" / "ReadMeFile_v1.txt").read_bytes() == b"read me\n"
    assert (src / "zenodo_17348838" / "ReadMeFile_v1.txt").read_bytes() == b"READ ME\n"
    s = summary(out)
    assert s["zenodo_4032561"]["copied"] == 1 and s["zenodo_4032561"]["downloaded"] == 1
    assert s["zenodo_17348838"]["downloaded"] == 1


def test_mendeley_without_automatic_download_prints_instructions(world, capsys):
    w = world
    src = w.tmp / "teammate"
    (src / "mendeley_zh58byr53c").mkdir(parents=True)
    (src / "mendeley_zh58byr53c" / "mendeley.zip").write_bytes(b"z" * len(w.men_zip))      # damaged copy
    w.host.mendeley_error = "test: no automatic download"
    rc, out = run(w, capsys, "--only", "mendeley_zh58byr53c", "--source", str(src))
    assert rc == 1
    folder = w.data / "mendeley_zh58byr53c"
    assert "Open https://data.mendeley.com/datasets/zh58byr53c/2 in a web browser" in out
    assert 'Click "Download All"' in out and f"into the folder {folder}" in out
    assert summary(out)["mendeley_zh58byr53c"]["missing"] == 1
    # the zip put there by hand: checked (size, SHA-256, CRC) and extracted on the next run
    (folder / "mendeley.zip").write_bytes(w.men_zip)
    w.host.calls.clear()
    rc, out = run(w, capsys, "--only", "mendeley_zh58byr53c")
    assert rc == 0, out
    assert w.host.calls == [] and (folder / "Full factorial" / "readme.txt").read_bytes() == b"r"


# ---------------------------------------------------------------- long paths
def test_long_paths_off_stops_the_folder_before_downloading(world, capsys, monkeypatch):
    w = world
    monkeypatch.setattr(gd, "long_paths_enabled", lambda: False)
    monkeypatch.setitem(gd.ARCHIVES, "mendeley_zh58byr53c",
                        dataclasses.replace(gd.ARCHIVES["mendeley_zh58byr53c"], archive="mendeley.zip", longest=300))
    rc, out = run(w, capsys, "--only", "mendeley_zh58byr53c")
    assert rc == 1
    assert "Windows long paths are not enabled" in out and "LongPathsEnabled" in out
    assert "a shorter data root cannot help here" in out
    assert w.host.calls == [] and not (w.data / "mendeley_zh58byr53c").exists()


def test_long_paths_off_refuses_long_members_of_a_present_archive(world, capsys, monkeypatch):
    w = world
    monkeypatch.setattr(gd, "long_paths_enabled", lambda: False)
    long_member = "Full factorial/" + "d" * 120 + "/" + "f" * 120 + ".csv"
    w.set_file("mendeley_zh58byr53c", "mendeley.zip", make_zip([("Full factorial/short.csv", b"s"), (long_member, b"l")]))
    folder = w.data / "mendeley_zh58byr53c"
    folder.mkdir(parents=True)
    (folder / "mendeley.zip").write_bytes(w.remote[("zh58byr53c", "mendeley.zip")])
    rc, out = run(w, capsys, "--only", "mendeley_zh58byr53c", "--dry-run")
    assert rc == 0 and "STOP" in out and "Windows long paths are not enabled" in out
    rc, out = run(w, capsys, "--only", "mendeley_zh58byr53c")
    assert rc == 1 and "Windows long paths are not enabled" in out
    assert files_under(folder) == {"mendeley.zip"}                 # nothing extracted, not even the short member


def test_long_path_check_keeps_room_in_new_folders():
    fdir = Path("C:/") / ("d" * 200)
    parts = ("e" * 45, "f.csv")                    # file: 255 characters, its new folder: 249 (+12 = 261)
    items = gd.archive_path_items(fdir, gd.ARCHIVES["zenodo_7235858"], [(zi("/".join(parts)), parts)])
    assert max(n for n, text in items if not text.endswith("to spare)")) == 255
    text = gd.long_path_problem(items, Path("C:/data"), enabled=False)
    assert text is not None and "a new folder needs 12 characters to spare" in text
    expt4 = ("Raw Data", "Set 1", "x.mpr")          # the conversion output (+ .tmp) is checked as well
    items = gd.archive_path_items(Path("C:/r"), gd.ARCHIVES["zenodo_10637534"], [(zi("/".join(expt4)), expt4)])
    assert (len(str(Path("C:/r/derived/Raw Data/Set 1/x.json"))) + 4, str(Path("C:/r/derived/Raw Data/Set 1/x.json"))) in items


def test_move_into_place_never_replaces(tmp_path):
    src, dst = tmp_path / "new.part", tmp_path / "file.csv"
    src.write_bytes(b"new")
    dst.write_bytes(b"old")
    with pytest.raises(FileExistsError):
        gd.move_into_place(src, dst)
    assert dst.read_bytes() == b"old" and src.read_bytes() == b"new"
    dst.unlink()
    gd.move_into_place(src, dst)
    assert dst.read_bytes() == b"new" and not src.exists()


@pytest.mark.parametrize("folder", ["../data", "a/b", "C:x", "", ".hidden"])
def test_manifest_folder_names_are_checked(folder):
    with pytest.raises(gd.ManifestError):
        gd.parse_dataset({"folder": folder, "doi": "10.5281/zenodo.1", "files": [
            {"name": "a.csv", "size_bytes": 1, "sha256": "0" * 64}]})


def test_long_path_advice():
    root = Path("C:/" + "r" * 60)
    items = [(250, "short enough"), (270, "C:/rrr/long path")]
    assert gd.long_path_problem(items, root, enabled=True) is None
    assert gd.long_path_problem([(259, "fits")], root, enabled=False) is None
    text = gd.long_path_problem(items, root, enabled=False)
    assert "1 path(s) would be longer than 259 characters (the longest has 270" in text
    assert f"data root of at most {len(str(root)) - 11} characters" in text
    text = gd.long_path_problem([(400, "x")], root, enabled=False)
    assert "a shorter data root cannot help here" in text


# ---------------------------------------------------------------- conversion
def test_galvani_missing_is_reported_and_no_convert_skips(world, capsys, monkeypatch):
    w = world
    monkeypatch.setattr(gd, "galvani_available", lambda: False)
    rc, out = run(w, capsys, "--only", "zenodo_10637534")
    assert rc == 1
    assert "py -3.12 -m pip install --user galvani" in out
    assert summary(out)["zenodo_10637534"]["missing"] == 9 and w.converted == []
    rc, out = run(w, capsys, "--only", "zenodo_10637534", "--no-convert")
    assert rc == 0, out
    assert "skipped (--no-convert)" in out


def test_conversion_reruns_when_the_source_changed(world, capsys):
    w = world
    assert run(w, capsys, "--only", "zenodo_10637534")[0] == 0
    side = w.data / "zenodo_10637534" / "derived" / SET1 / (WANTED_MPR[0][:-4] + ".json")
    doc = json.loads(side.read_text(encoding="utf-8"))
    doc["source_sha256"] = "0" * 64                                  # as if converted from another file
    side.write_text(json.dumps(doc), encoding="utf-8")
    w.converted.clear()
    rc, out = run(w, capsys, "--only", "zenodo_10637534")
    assert rc == 0, out
    assert w.converted == [WANTED_MPR[0]]
    assert "8 up to date, 1 to convert" in out


def test_derived_paths_match_convert_mpr(tmp_path):
    try:
        cm = gd.tool("convert_mpr")
    except ImportError:
        pytest.skip("tools/convert_mpr.py needs numpy")
    parts = tuple((SET1 + WANTED_MPR[0]).split("/"))
    src = tmp_path / "zenodo_10637534" / Path(*parts)
    assert cm.derived_paths(src, tmp_path)[1] == gd.derived_json(tmp_path / "zenodo_10637534", parts).resolve()


# ---------------------------------------------------------------- downloads
def test_fetch_to_part_resumes_only_the_missing_segments(tmp_path, monkeypatch):
    fd = gd.tool("fetch_data")
    monkeypatch.setattr(gd, "SEGMENT_MB", 1)
    data = os.urandom((1 << 20) + 12345)                           # two 1 MiB segments
    part, state = gd.part_paths(tmp_path, "f.bin")
    with open(part, "wb") as fh:
        fh.truncate(len(data))
    with open(part, "r+b") as fh:
        fh.write(data[: 1 << 20])
    state.write_text(json.dumps({"done": [0], "n": 2}), encoding="utf-8")
    assert gd.downloaded_bytes(tmp_path, "f.bin", len(data)) == 1 << 20
    fetched = []

    def fake_segment(url, part_path, start, end, st, idx, progress, stop, log):
        fetched.append(idx)
        with open(part_path, "r+b") as fh:
            fh.seek(start)
            fh.write(data[start:end + 1])
        progress(end - start + 1)
        st.mark(idx)

    monkeypatch.setattr(fd, "fetch_segment", fake_segment)
    gd.fetch_to_part("https://example.invalid/f.bin", len(data), part, state, 4, "f.bin")
    assert fetched == [1] and part.read_bytes() == data
    assert gd.downloaded_bytes(tmp_path, "f.bin", len(data)) == len(data)


# ---------------------------------------------------------------- command line
def test_command_line_errors_exit_2(world, capsys):
    w = world
    for args in (["--only", "zenodo_1"], ["--set", "small", "--only", "zenodo_6421061"], ["--connections", "0"],
                 ["--source", str(w.tmp / "nowhere")], ["--set", "most"], ["--source", str(w.data)]):
        if args[-1] == str(w.data):
            w.data.mkdir(exist_ok=True)
        with pytest.raises(SystemExit) as e:
            gd.main([*args, "--data-root", str(w.data)])
        assert e.value.code == 2, args
    capsys.readouterr()


# ---------------------------------------------------------------- unusable data root or --source: exit code 2
def _missing_drive() -> str | None:
    for letter in "ZYXWVUTSRQPONMLKJIHGFE":
        if not os.path.exists(f"{letter}:\\"):
            return f"{letter}:"
    return None


@pytest.mark.skipif(os.name != "nt", reason="drive letters are a Windows matter")
def test_missing_drive_is_a_clear_error_also_in_a_dry_run(world, capsys, monkeypatch):
    w = world
    drive = _missing_drive()
    if drive is None:
        pytest.skip("every drive letter is in use")
    for extra in (["--dry-run"], []):
        with pytest.raises(SystemExit) as e:
            gd.main(["--set", "small", "--data-root", drive + "\\bms_data", *extra])
        assert e.value.code == 2
        err = capsys.readouterr().err
        assert f"the drive {drive} was not found. Is the USB disk" in err
    # the same data root from BMS_SILS_DATA (no --data-root): a message and exit code 2
    monkeypatch.setenv("BMS_SILS_DATA", drive + "\\bms_data")
    assert gd.main(["--set", "small", "--dry-run"]) == 2
    err = capsys.readouterr().err
    assert "(from the environment variable BMS_SILS_DATA) cannot be used" in err
    assert f"the drive {drive} was not found" in err and "setx BMS_SILS_DATA" in err
    monkeypatch.delenv("BMS_SILS_DATA")
    with pytest.raises(SystemExit) as e:
        gd.main(["--set", "small", "--source", drive + "\\BMS_SILS\\data", "--data-root", str(w.data), "--dry-run"])
    assert e.value.code == 2 and f"the drive {drive} was not found" in capsys.readouterr().err
    assert w.host.calls == [] and not w.data.exists()


@pytest.mark.skipif(os.name != "nt", reason="the PowerShell quoting trap is a Windows matter")
def test_powershell_trailing_backslash_trap_is_explained(world, capsys, monkeypatch):
    w = world
    folder = w.tmp / "with space"
    # PowerShell 5.1 passes  --data-root "...\with space\" --dry-run  as ONE argument: ...\with space" --dry-run
    with pytest.raises(SystemExit) as e:
        gd.main(["--only", "zenodo_17348838", "--data-root", str(folder) + '" --dry-run'])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert 'contains a double quote (")' in err
    assert "the rest of the command line (--dry-run) became part of the path as well: it was not used" in err
    assert f'Leave out the last backslash: --data-root "{folder}"' in err
    assert not folder.exists() and w.host.calls == []
    with pytest.raises(SystemExit) as e:
        gd.main(["--set", "small", "--source", str(folder) + '" --data-root D:\\bms', "--data-root", str(w.data),
                 "--dry-run"])
    err = capsys.readouterr().err
    assert e.value.code == 2 and f'Leave out the last backslash: --source "{folder}"' in err
    assert "the rest of the command line (--data-root D:\\bms)" in err
    # set for good with the same trap: setx BMS_SILS_DATA "D:\my data\"
    monkeypatch.setenv("BMS_SILS_DATA", str(folder) + '"')
    assert gd.main(["--set", "small", "--dry-run"]) == 2
    assert f'Leave out the last backslash: setx BMS_SILS_DATA "{folder}"' in capsys.readouterr().err
    monkeypatch.delenv("BMS_SILS_DATA")
    assert gd.path_problem('D:" --set small', "--data-root").endswith("Write it without quotes: --data-root D:\\")
    assert "which Windows does not allow" in gd.path_problem("C:\\data|x", "--data-root")
    assert "after the drive letter" in gd.path_problem("C:\\data\\a:b", "--data-root")
    assert gd.path_problem(str(w.tmp / "new folder" / "data"), "--data-root") is None


def test_data_root_inside_a_file_is_refused(world, capsys):
    w = world
    afile = w.tmp / "afile"
    afile.write_text("x", encoding="utf-8")
    for extra in (["--dry-run"], []):
        with pytest.raises(SystemExit) as e:
            gd.main(["--set", "small", "--data-root", str(afile / "data"), *extra])
        assert e.value.code == 2
        assert f"{afile} is a file, so it cannot hold a folder" in capsys.readouterr().err
    with pytest.raises(SystemExit) as e:
        gd.main(["--set", "small", "--data-root", str(afile)])
    assert e.value.code == 2 and "it is a file, not a folder" in capsys.readouterr().err
    with pytest.raises(SystemExit) as e:
        gd.main(["--set", "small", "--data-root", ""])
    assert e.value.code == 2 and "the path is empty" in capsys.readouterr().err
    assert w.host.calls == [] and afile.read_text(encoding="utf-8") == "x"


def test_data_root_that_cannot_be_created(world, capsys, monkeypatch):
    w = world
    original = Path.mkdir

    def mkdir(self, *args, **kwargs):
        if Path(self) == w.data:
            raise PermissionError(13, "Access is denied", str(self))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    with pytest.raises(SystemExit) as e:
        gd.main(["--set", "small", "--data-root", str(w.data)])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "it cannot be created" in err and "access denied (no permission)" in err
    assert w.host.calls == []


def test_free_space_that_cannot_be_read_is_no_crash(world, capsys, monkeypatch):
    w = world
    monkeypatch.setattr(gd, "free_bytes", REAL_FREE_BYTES)

    def broken(path):
        raise FileNotFoundError(3, "The system cannot find the path specified", str(path))

    monkeypatch.setattr(gd.shutil, "disk_usage", broken)
    assert gd.free_bytes(w.tmp) is None
    rc, out = run(w, capsys, "--set", "small", "--dry-run")
    assert rc == 0 and "the free space on" in out and "could not be read" in out
    rc, out = run(w, capsys, "--set", "small")
    assert rc == 0, out


def test_unexpected_os_error_is_a_message_not_a_traceback(world, capsys, monkeypatch):
    w = world

    def boom(*args, **kwargs):
        raise PermissionError(13, "Access is denied", str(w.data / "zenodo_7235858" / "x.csv"))

    monkeypatch.setattr(gd, "extract", boom)
    rc, out = run(w, capsys, "--only", "zenodo_7235858")
    assert rc == 1
    assert "STOPPED by an error of the operating system" in out and "x.csv: access denied (no permission)" in out
    assert "run the same command again" in out
    assert not (w.data / gd.LOCK_NAME).exists()                      # the lock ended with the run


# ---------------------------------------------------------------- one run at a time per data root
def test_second_run_on_the_same_data_root_stops_at_once(world, capsys):
    w = world
    w.data.mkdir()
    lock = gd.DataRootLock(w.data, "get_data.py --set all").acquire()
    try:
        rc, out = run(w, capsys, "--set", "small")
        assert rc == 1
        assert f"another get_data.py run is already working on this data root (process {os.getpid()} on" in out
        assert "get_data.py --set all" in out and "then run this command again" in out
        assert w.host.calls == [] and files_under(w.data) == {gd.LOCK_NAME}
        rc, out = run(w, capsys, "--set", "small", "--dry-run")      # a dry run changes nothing and needs no lock
        assert rc == 0, out
    finally:
        lock.release()
    assert not (w.data / gd.LOCK_NAME).exists()
    rc, out = run(w, capsys, "--set", "small")
    assert rc == 0, out
    assert not (w.data / gd.LOCK_NAME).exists()


_HOLD_LOCK = r"""
import importlib.util, sys, time
from pathlib import Path
spec = importlib.util.spec_from_file_location("gd_child", sys.argv[1])
gd = importlib.util.module_from_spec(spec)
sys.modules["gd_child"] = gd
spec.loader.exec_module(gd)
gd.DataRootLock(Path(sys.argv[2]), "get_data.py --set ident").acquire()
print("locked", flush=True)
time.sleep(120)
"""


def test_lock_of_a_killed_run_is_taken_over(world, capsys):
    w = world
    w.data.mkdir()
    child = subprocess.Popen([sys.executable, "-c", _HOLD_LOCK, str(REPO / "tools" / "get_data.py"), str(w.data)],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "locked"
        rc, out = run(w, capsys, "--set", "small")
        assert rc == 1 and f"(process {child.pid} on" in out and "get_data.py --set ident" in out
    finally:
        child.kill()
        child.wait()
        child.stdout.close()
    assert (w.data / gd.LOCK_NAME).exists()                          # left behind by the killed run ...
    rc, out = run(w, capsys, "--set", "small")                       # ... and simply taken over
    assert rc == 0, out
    assert not (w.data / gd.LOCK_NAME).exists()


def test_temporary_names_are_per_process_and_leftovers_are_removed(world, capsys, monkeypatch):
    w = world
    zfolder = w.data / "zenodo_7235858"
    zfolder.mkdir(parents=True)
    (zfolder / "Battery Degradation Data.zip").write_bytes(w.bdd_zip)
    cfolder = w.data / "zenodo_4032561"
    cfolder.mkdir()
    leftovers = [zfolder / ".get_data_extract.part", zfolder / ".get_data_extract.4242.part",
                 cfolder / "LGM50_cell02.csv.copy.part", cfolder / "LGM50_cell02.csv.copy.4242.part"]
    for p in leftovers:
        p.write_bytes(b"left by a run that was stopped")
    src = w.tmp / "teammate"
    (src / "zenodo_4032561").mkdir(parents=True)
    (src / "zenodo_4032561" / "LGM50_cell02.csv").write_bytes(b"a,b\n1,2\n")
    used = []
    extract_member, copy_with_sha256 = gd.extract_member, gd.copy_with_sha256
    monkeypatch.setattr(gd, "extract_member",
                        lambda zf, i, t, tmp: (used.append(tmp.name), extract_member(zf, i, t, tmp)))
    monkeypatch.setattr(gd, "copy_with_sha256", lambda s, d: (used.append(Path(d).name), copy_with_sha256(s, d))[1])
    rc, out = run(w, capsys, "--only", "zenodo_7235858", "zenodo_4032561", "--source", str(src))
    assert rc == 0, out
    assert set(used) == {f".get_data_extract.{os.getpid()}.part", f"LGM50_cell02.csv.copy.{os.getpid()}.part"}
    assert [p.name for p in leftovers if p.exists()] == []
    assert not list(w.data.rglob("*.part"))


def test_member_that_appears_meanwhile_and_a_held_temp_file_are_no_crash(world, capsys, monkeypatch):
    """What crashed the second of two runs at once: the final name appeared while the member was being
    extracted, and the temporary file could not be deleted because another process held it."""
    w = world
    move_into_place, unlink = gd.move_into_place, Path.unlink

    def move(src, dst, tries=10):
        if dst.name == "a.csv":
            raise FileExistsError(f"{dst} appeared while this tool was writing it; it was left untouched")
        return move_into_place(src, dst, tries)

    def held(self, missing_ok=False):
        if self.name.startswith(gd.EXTRACT_TMP):
            raise PermissionError(13, "The process cannot access the file because it is being used by another "
                                      "process", str(self))
        return unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(gd, "move_into_place", move)
    monkeypatch.setattr(Path, "unlink", held)
    rc, out = run(w, capsys, "--only", "zenodo_7235858")
    assert rc == 1
    assert "1 member could not be extracted" in out and "appeared while this tool was writing it" in out
    assert (w.data / "zenodo_7235858" / BDD / "Extracted Data" / "b.csv").read_bytes() == b"3,4\n" * 50
    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(gd, "move_into_place", move_into_place)
    rc, out = run(w, capsys, "--only", "zenodo_7235858")
    assert rc == 0, out
    assert not [p for p in (w.data / "zenodo_7235858").iterdir() if p.name.startswith(gd.EXTRACT_TMP)]


# ---------------------------------------------------------------- offline: fail fast
def test_offline_run_fails_fast(world, capsys, monkeypatch):
    w = world
    monkeypatch.setattr(gd, "download_zenodo", REAL_DOWNLOAD_ZENODO)
    monkeypatch.setattr(gd, "RETRY_DELAY", 0)
    calls = []

    def offline(req, timeout=None):
        calls.append(req.full_url)
        raise urllib.error.URLError(ConnectionRefusedError(10061, "No connection could be made"))

    monkeypatch.setattr(gd.urllib.request, "urlopen", offline)
    rc, out = run(w, capsys, "--set", "small")
    assert rc == 1
    assert calls == ["https://zenodo.org/api/records/4032561"] * 4      # 4 tries for the first file, then no more
    problems = [t for t in out.splitlines() if t.startswith("  PROBLEM")]
    assert len(problems) == 3
    assert "the connection was refused" in problems[0] and "tried 4 times" in problems[0]
    assert "Zenodo record 4032561 could not be read a moment ago" in problems[1]
    assert "zenodo.org could not be reached a moment ago" in problems[2]
    assert all("not tried again in this run" in t for t in problems[1:])
    s = summary(out)
    assert s["zenodo_4032561"]["missing"] == 2 and s["zenodo_17348838"]["missing"] == 1
    calls.clear()
    assert run(w, capsys, "--set", "small")[0] == 1                     # the next run tries again
    assert len(calls) == 4


def test_failed_record_lookup_is_remembered_for_the_run(world, capsys, monkeypatch):
    w = world
    monkeypatch.setattr(gd, "download_zenodo", REAL_DOWNLOAD_ZENODO)
    monkeypatch.setattr(gd, "RETRY_DELAY", 0)
    calls = []

    def busy(req, timeout=None):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", None, None)

    monkeypatch.setattr(gd.urllib.request, "urlopen", busy)
    rc, out = run(w, capsys, "--set", "small")
    assert rc == 1
    # the server answers, so the second record is still tried, but every record only once per run
    assert calls == (["https://zenodo.org/api/records/4032561"] * 4 + ["https://zenodo.org/api/records/17348838"] * 4)
    assert "the server answered HTTP 503 Service Unavailable" in out


# ---------------------------------------------------------------- Ctrl+C during a download
class HardExit(BaseException):
    pass


@pytest.fixture
def no_wakeup_fd():
    """_thread.interrupt_main() acts like Ctrl+C. An asyncio loop of an earlier test may have left a signal
    wakeup socket behind that is closed by now; writing to it would only add a warning."""
    old = signal.set_wakeup_fd(-1)
    yield
    with contextlib.suppress(ValueError, OSError):
        signal.set_wakeup_fd(old)


def test_ctrl_c_drops_the_pieces_in_progress_at_once(tmp_path, monkeypatch, capsys, no_wakeup_fd):
    fd = gd.tool("fetch_data")
    monkeypatch.setattr(gd, "SEGMENT_MB", 1)
    monkeypatch.setattr(gd, "_hard_exit", lambda code: pytest.fail("left at once although every thread stopped"))
    part, state = gd.part_paths(tmp_path, "f.bin")

    def segment(url, part_path, start, end, st, idx, progress, stop, log):
        if idx == 0:
            st.mark(idx)                                     # one piece is finished
            return
        if idx == 1:
            threading.Timer(0.3, _thread.interrupt_main).start()     # Ctrl+C while the others download
        while True:                                          # slow pieces: a block of data now and then
            progress(1000)
            time.sleep(0.01)

    monkeypatch.setattr(fd, "fetch_segment", segment)
    t0 = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        gd.fetch_to_part("https://example.invalid/f.bin", 4 << 20, part, state, 4, "f.bin")
    assert time.monotonic() - t0 < 2
    assert json.loads(state.read_text(encoding="utf-8")) == {"done": [0], "n": 4}
    out = capsys.readouterr().out
    assert "Stopping: the pieces of the download that are in progress are dropped" in out
    assert "the finished pieces are kept" in out


def test_ctrl_c_leaves_at_once_when_a_download_thread_hangs(tmp_path, monkeypatch, capsys, no_wakeup_fd):
    fd = gd.tool("fetch_data")
    monkeypatch.setattr(gd, "SEGMENT_MB", 1)
    monkeypatch.setattr(gd, "STOP_GRACE", 0.3)
    exits = []

    def hard_exit(code):
        exits.append(code)
        raise HardExit()

    monkeypatch.setattr(gd, "_hard_exit", hard_exit)
    release = threading.Event()
    part, state = gd.part_paths(tmp_path, "f.bin")

    def segment(url, part_path, start, end, st, idx, progress, stop, log):
        if idx == 0:
            st.mark(idx)
            return
        threading.Timer(0.3, _thread.interrupt_main).start()
        release.wait(30)                                     # waits for a stalled connection, never sees stop

    monkeypatch.setattr(fd, "fetch_segment", segment)
    t0 = time.monotonic()
    try:
        with pytest.raises(HardExit):
            gd.fetch_to_part("https://example.invalid/f.bin", 2 << 20, part, state, 2, "f.bin")
        assert exits == [130] and time.monotonic() - t0 < 3
        assert json.loads(state.read_text(encoding="utf-8")) == {"done": [0], "n": 2}
        out = capsys.readouterr().out
        assert "Stopping:" in out and gd.INTERRUPTED in out
    finally:
        release.set()


# ---------------------------------------------------------------- after a run with another data root
def test_note_tells_how_matlab_and_the_tools_find_another_data_root(world, capsys, monkeypatch):
    w = world
    setx = gd.setx_command("BMS_SILS_DATA", str(w.data))
    rc, out = run(w, capsys, "--set", "small")
    assert rc == 0, out
    assert f"\n  {setx}\n" in out and "then open a new terminal and restart MATLAB" in out
    assert f"look for the data in {REPO.parent / 'data'} (BMS_SILS_DATA is not set), not in {w.data}" in out
    assert out.rstrip().endswith("keep the old value).")                 # the last thing the run says
    assert setx in run(w, capsys, "--set", "small", "--dry-run")[1]
    monkeypatch.setenv("BMS_SILS_DATA", str(w.data))                     # BMS_SILS_DATA names it: nothing to say
    assert gd.main(["--set", "small"]) == 0
    assert "setx" not in capsys.readouterr().out
    if os.name == "nt":
        assert gd.setx_command("BMS_SILS_DATA", "D:\\my data") == 'setx BMS_SILS_DATA "D:\\my data"'


# ---------------------------------------------------------------- messages
def test_pyyaml_message_names_the_python_that_runs_the_tool():
    text = gd.pyyaml_message(ImportError("No module named 'yaml'"), ["--set", "small"], version=(3, 14, 4),
                             executable="C:\\Python314\\python.exe")
    assert "not installed for the Python that runs it: Python 3.14.4 (C:\\Python314\\python.exe)" in text
    assert "The project uses Python 3.12. Start the tool with it:" in text
    assert re.search(r"\n  py -3\.12 \S*get_data\.py --set small\n", text)
    assert "install it once: py -3.12 -m pip install --user pyyaml" in text
    text = gd.pyyaml_message(ImportError("No module named 'yaml'"), [], version=(3, 12, 10), executable="python")
    assert "Install it once: py -3.12 -m pip install --user pyyaml" in text and "Start the tool" not in text


def test_missing_pyyaml_exits_2_with_the_message(monkeypatch, capsys):
    def no_yaml(name):
        raise ImportError("No module named 'yaml'")

    monkeypatch.setattr(gd, "tool", no_yaml)
    assert gd.main(["--set", "small", "--dry-run"]) == 2
    err = capsys.readouterr().err
    assert "This tool needs PyYAML" in err and "py -3.12 -m pip install --user pyyaml" in err


def test_long_paths_off_the_totals_give_the_smallest_limit_once(world, capsys, monkeypatch):
    w = world
    monkeypatch.setattr(gd, "long_paths_enabled", lambda: False)
    root = w.tmp / ("r" * max(1, 130 - len(str(w.tmp)) - 1))
    assert len(str(root)) >= 120
    assert gd.main(["--set", "ident", "--dry-run", "--data-root", str(root)]) == 0
    out = capsys.readouterr().out
    head, totals = out.split("\nDownload:")
    assert sorted(int(n) for n in re.findall(r"data root of at most (\d+) characters \(now", head)) == [77, 78, 118]
    lines = [t for t in totals.splitlines() if t.startswith("Windows long paths:")]
    assert len(lines) == 1
    assert "3 folders need them (zenodo_7235858, zenodo_23627601, zenodo_10637534)" in lines[0]
    assert "or use a data root of at most 77 characters" in lines[0]
    assert gd.main(["--set", "all", "--dry-run", "--data-root", str(root)]) == 0
    line = [t for t in capsys.readouterr().out.splitlines() if t.startswith("Windows long paths:")][0]
    assert ("a data root of at most 77 characters would do for zenodo_7235858, zenodo_23627601, zenodo_10637534, "
            "but no data root is short enough for mendeley_zh58byr53c") in line
    assert not root.exists()


# ---------------------------------------------------------------- the real manifest and archives
def test_real_manifest_fits_the_tool():
    doc = yaml.safe_load((REPO / "docs" / "data_manifest.yaml").read_text(encoding="utf-8"))
    entries = {d["folder"]: d for d in doc["datasets"]}
    for folder in gd.SETS["all"]:
        ds = gd.parse_dataset(entries[folder])
        if folder.startswith("zenodo_"):
            assert ds.host == "zenodo" and ds.record == folder.split("_", 1)[1]
        else:
            assert (ds.host, ds.record, ds.version) == ("mendeley", "zh58byr53c", "2")
    for folder, arch in gd.ARCHIVES.items():
        assert arch.archive in [f["name"] for f in entries[folder]["files"]], folder


def _real_root() -> Path:
    env = os.environ.get("BMS_SILS_DATA", "").strip()
    return Path(env) if env else REPO.parent / "data"


@pytest.mark.parametrize("folder", sorted(gd.ARCHIVES))
def test_plan_figures_match_the_real_archive(folder):
    """The figures used before an archive is downloaded (dry run, disk space, long paths) are those
    of the published archive. Reads only the central directory; skipped without the data."""
    arch = gd.ARCHIVES[folder]
    zpath = _real_root() / folder / arch.archive
    if not zpath.is_file():
        pytest.skip(f"{zpath} not downloaded")
    with zipfile.ZipFile(zpath) as zf:
        members = gd.select_members(zf, arch)
    files = [(i, p) for i, p in members if not i.is_dir()]
    assert len(files) == arch.n_files
    assert sum(i.file_size for i, _ in files) == arch.n_bytes
    assert max(len("/".join(p)) for _, p in files) == arch.longest
    if arch.mpr:
        mprs = sorted(p[-1] for _, p in files if p[-1].lower().endswith(".mpr"))
        assert mprs == sorted(WANTED_MPR) and len(mprs) == arch.mpr
        assert max(len(f"derived/{'/'.join(p)}"[:-4] + ".json.tmp") for _, p in files
                   if p[-1].lower().endswith(".mpr")) == arch.longest_derived


# ---------------------------------------------------------------- network (BMS_SILS_NET_TESTS=1)
@pytest.mark.skipif(not NET, reason="network test: set BMS_SILS_NET_TESTS=1")
def test_net_zenodo_download_and_second_run(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("BMS_SILS_DATA", raising=False)
    root = tmp_path / "data"
    assert gd.main(["--only", "zenodo_4032561", "--data-root", str(root)]) == 0
    assert gd.main(["--only", "zenodo_4032561", "--data-root", str(root)]) == 0
    assert "Nothing to do" in capsys.readouterr().out


@pytest.mark.skipif(not NET, reason="network test: set BMS_SILS_NET_TESTS=1")
def test_net_mendeley_download_all_link():
    doc = yaml.safe_load((REPO / "docs" / "data_manifest.yaml").read_text(encoding="utf-8"))
    entry = {d["folder"]: d for d in doc["datasets"]}["mendeley_zh58byr53c"]
    size = entry["files"][0]["size_bytes"]
    assert gd.remote_size(gd.MENDELEY_ZIP_URL.format(id="zh58byr53c", version="2")) == size
