"""tools/verify_data.py on a temporary manifest and temporary data folder (no real data needed)."""
from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]


def _load_tool():
    spec = importlib.util.spec_from_file_location("verify_data", REPO / "tools" / "verify_data.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["verify_data"] = mod
    spec.loader.exec_module(mod)
    return mod


vd = _load_tool()

MANIFEST = """# header comment that must survive --update
datasets:
  - folder: ds_block
    doi: 10.5281/zenodo.1
    license: CC-BY-4.0
    files:
      - name: present_block.bin
        size_bytes: ~100
        sha256: null
      - name: "missing with spaces.zip"
        size_bytes: ~11400000000
        sha256: null
      - name: hashed_ok.bin
        size_bytes: 5
        sha256: {sha_ok}
    cite: "someone"

  - folder: ds_flow
    files:
      - {{name: present_flow.csv, size_bytes: null, sha256: null}}
      - {{name: bad_hash.csv, size_bytes: 3, sha256: {bad}}}
      - {{name: "(record archive)", size_bytes: null, sha256: null}}

  - folder: ds_absent
    files:
      - {{name: anything.zip, size_bytes: null, sha256: null}}
"""


BAD = "deadbeef" * 8


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@pytest.fixture
def tmp_data(tmp_path: Path):
    root = tmp_path / "data"
    (root / "ds_block").mkdir(parents=True)
    (root / "ds_flow").mkdir()
    (root / "ds_extra").mkdir()
    (root / "ds_block" / "present_block.bin").write_bytes(b"x" * 123)
    (root / "ds_block" / "hashed_ok.bin").write_bytes(b"hello")
    (root / "ds_block" / "stray.txt").write_bytes(b"stray")
    (root / "ds_flow" / "present_flow.csv").write_bytes(b"a,b\n1,2\n")
    (root / "ds_flow" / "bad_hash.csv").write_bytes(b"abc")
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(MANIFEST.format(sha_ok=_sha(b"hello"), bad=BAD), encoding="utf-8")
    return root, manifest


def _by_name(rep):
    return {(f.folder, f.name): f for f in rep.files}


def test_verify_statuses(tmp_data):
    root, manifest = tmp_data
    rep = vd.verify(vd.load_manifest(manifest), root)
    st = _by_name(rep)
    pb = st[("ds_block", "present_block.bin")]
    assert pb.status == "present" and pb.size == 123 and pb.sha_result == "unverified" and pb.size_result == "approximate"
    assert pb.actual_sha == _sha(b"x" * 123)
    assert st[("ds_block", "missing with spaces.zip")].status == "missing"
    ok = st[("ds_block", "hashed_ok.bin")]
    assert ok.sha_result == "ok" and ok.size_result == "ok" and not ok.is_error
    bad = st[("ds_flow", "bad_hash.csv")]
    assert bad.sha_result == "mismatch" and bad.is_error
    assert st[("ds_flow", "(record archive)")].status == "placeholder"
    assert st[("ds_absent", "anything.zip")].status == "folder-missing"
    assert rep.extra_files == {"ds_block": ["stray.txt"]}
    assert rep.unknown_folders == ["ds_extra"]
    assert [f"{f.folder}/{f.name}" for f in rep.errors] == ["ds_flow/bad_hash.csv"]
    text = vd.format_report(rep, root)
    assert "SHA256 MISMATCH" in text and "missing   missing with spaces.zip" in text
    assert "pending   (record archive)" in text and "1 errors" in text


def test_no_hash_mode(tmp_data):
    root, manifest = tmp_data
    rep = vd.verify(vd.load_manifest(manifest), root, hash_present=False)
    st = _by_name(rep)
    assert st[("ds_block", "hashed_ok.bin")].sha_result == "n/a"
    assert st[("ds_block", "present_block.bin")].needs_update is False
    assert rep.errors == []


def test_update_fills_null_entries_and_keeps_layout(tmp_data):
    root, manifest = tmp_data
    text = manifest.read_text(encoding="utf-8")
    rep = vd.verify(vd.load_manifest(manifest), root)
    new_text, n = vd.update_manifest_text(text, rep, date="2026-11-01")
    assert n == 2                                   # present_block.bin (block style) and present_flow.csv (flow style)
    assert new_text.startswith("# header comment that must survive --update\n")
    assert 'verified: "2026-11-01: tools/verify_data.py --update filled 2 entries' in new_text
    assert new_text.index("verified:") < new_text.index("datasets:")
    doc = yaml.safe_load(new_text)
    files = {ds["folder"]: {f["name"]: f for f in ds["files"]} for ds in doc["datasets"]}
    assert files["ds_block"]["present_block.bin"] == {"name": "present_block.bin", "size_bytes": 123, "sha256": _sha(b"x" * 123)}
    assert files["ds_flow"]["present_flow.csv"] == {"name": "present_flow.csv", "size_bytes": 8, "sha256": _sha(b"a,b\n1,2\n")}
    # untouched: missing files stay null, mismatching hash is NOT overwritten, placeholders stay
    assert files["ds_block"]["missing with spaces.zip"]["sha256"] is None
    assert files["ds_block"]["missing with spaces.zip"]["size_bytes"] == "~11400000000"
    assert files["ds_flow"]["bad_hash.csv"]["sha256"] == BAD
    assert files["ds_flow"]["(record archive)"]["sha256"] is None
    assert files["ds_absent"]["anything.zip"]["sha256"] is None
    assert doc["datasets"][0]["cite"] == "someone"
    # flow entries stay on one line
    assert "- {name: present_flow.csv, size_bytes: 8, sha256: " in new_text
    # a second update replaces the verified note instead of adding another
    rep2 = vd.verify(yaml.safe_load(new_text), root)
    newer, n2 = vd.update_manifest_text(new_text, rep2, date="2026-11-02")
    assert n2 == 0 and newer.count("verified:") == 1 and "2026-11-02" in newer


def test_main_exit_codes_and_update(tmp_data, capsys):
    root, manifest = tmp_data
    rc = vd.main(["--manifest", str(manifest), "--data-root", str(root), "--update"])
    out = capsys.readouterr()
    assert rc == 1                                   # the deliberate hash mismatch is an error
    assert "ERROR ds_flow/bad_hash.csv" in out.err
    assert "manifest updated: 2 entries" in out.out
    doc = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    assert doc["verified"].startswith(vd._dt.date.today().isoformat())
    # fix the bad entry and verify again: clean exit, missing files are not errors
    fixed = manifest.read_text(encoding="utf-8").replace(BAD, _sha(b"abc"))
    manifest.write_text(fixed, encoding="utf-8")
    assert vd.main(["--manifest", str(manifest), "--data-root", str(root)]) == 0


TRICKY = (
    "# comment\r\n"
    "datasets:\r\n"
    "  - folder: ds\r\n"
    "    files:\r\n"
    "      - name: \"Expt 4 - Drive Cycle Aging (Control).zip\"   # trailing comment, as in the real manifest\r\n"
    "        size_bytes: ~11400000000\r\n"
    "        sha256: null\r\n"
    "      - {name: \"comma, name (x).csv\", size_bytes: null, sha256: null}\r\n"
    "      - {name: flowcomment.csv, size_bytes: ~9, sha256: null}  # comment with } and ,\r\n"
    "      - {name: 'it''s.csv', sha256: null}\r\n"
    "      - name: 'plain.csv'\r\n"
    "        sha256: null   # kept\r\n"
    "        size_bytes: null\r\n"
    "    cite: \"x, y\"\r\n"
)
TRICKY_FILES = {
    "Expt 4 - Drive Cycle Aging (Control).zip": b"zip",
    "comma, name (x).csv": b"c",
    "flowcomment.csv": b"f",
    "it's.csv": b"q",
    "plain.csv": b"p",
}


def test_update_tricky_names_comments_and_crlf(tmp_path):
    root = tmp_path / "data"
    (root / "ds").mkdir(parents=True)
    for name, b in TRICKY_FILES.items():
        (root / "ds" / name).write_bytes(b)
    manifest = tmp_path / "m.yaml"
    manifest.write_bytes(TRICKY.encode("utf-8"))
    before = yaml.safe_load(TRICKY)
    assert vd.main(["--manifest", str(manifest), "--data-root", str(root), "--update"]) == 0
    raw = manifest.read_bytes()
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")      # CRLF kept, no mixed endings
    text = raw.decode("utf-8")
    doc = yaml.safe_load(text)
    files = {f["name"]: f for f in doc["datasets"][0]["files"]}
    assert set(files) == set(TRICKY_FILES)
    for name, b in TRICKY_FILES.items():
        assert files[name]["sha256"] == _sha(b), name
        assert files[name]["size_bytes"] == len(b), name
    assert doc["datasets"][0]["cite"] == before["datasets"][0]["cite"]
    assert "# trailing comment, as in the real manifest" in text and "# comment with } and ," in text
    assert "# kept" in text and "filled 5 entries" in text


def test_update_refuses_unsupported_layout(tmp_path):
    # a block entry whose name comes after its sha256 key is not rewritten: the update must fail
    # loudly instead of reporting success with the hash left null
    root = tmp_path / "data"
    (root / "ds").mkdir(parents=True)
    (root / "ds" / "a.bin").write_bytes(b"a")
    text = "datasets:\n  - folder: ds\n    files:\n      - sha256: null\n        name: a.bin\n"
    rep = vd.verify(yaml.safe_load(text), root)
    with pytest.raises(ValueError, match="ds/a.bin"):
        vd.update_manifest_text(text, rep, date="2026-11-02")


def test_update_on_real_manifest_fills_expt4_zip(tmp_path):
    # the real manifest names the Expt 4 archive with a trailing comment; once the download is in
    # place --update must fill it (it used to be skipped silently)
    root = tmp_path / "data"
    (root / "zenodo_10637534").mkdir(parents=True)
    (root / "zenodo_10637534" / "Expt 4 - Drive Cycle Aging (Control).zip").write_bytes(b"stand-in")
    text = (REPO / "docs" / "data_manifest.yaml").read_bytes().decode("utf-8").replace("\r\n", "\n")
    # the real manifest already holds the archive hash (filled on 2026-11-02): restore the
    # pre-download state of that one entry so the update path is exercised on the real layout
    real = {d["folder"]: d for d in yaml.safe_load(text)["datasets"]}["zenodo_10637534"]
    entry = {f["name"]: f for f in real["files"]}["Expt 4 - Drive Cycle Aging (Control).zip"]
    if entry.get("sha256"):
        assert text.count(str(entry["sha256"])) == 1
        text = text.replace(f"sha256: {entry['sha256']}", "sha256: null", 1)
    rep = vd.verify(yaml.safe_load(text), root)
    new_text, n = vd.update_manifest_text(text, rep, date="2026-11-02")
    assert n == 1
    doc = yaml.safe_load(new_text)
    ds = {d["folder"]: d for d in doc["datasets"]}["zenodo_10637534"]
    e4 = {f["name"]: f for f in ds["files"]}["Expt 4 - Drive Cycle Aging (Control).zip"]
    assert e4["sha256"] == _sha(b"stand-in") and e4["size_bytes"] == 8


def test_parse_size():
    assert vd.parse_size(None) is None
    assert vd.parse_size("~600000") is None
    assert vd.parse_size(42) == 42
    assert vd.parse_size("42") == 42
    assert vd.is_placeholder("(record archive)") and not vd.is_placeholder("M50.zip")


def test_real_manifest_parses():
    doc = vd.load_manifest(REPO / "docs" / "data_manifest.yaml")
    folders = [ds["folder"] for ds in doc["datasets"]]
    assert "zenodo_7235858" in folders and "zenodo_4032561" in folders
    for ds in doc["datasets"]:
        for f in ds["files"]:
            assert "name" in f and "sha256" in f
            if f["sha256"] is not None:
                assert len(f["sha256"]) == 64
