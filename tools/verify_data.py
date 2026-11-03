#!/usr/bin/env python3
"""Check the local copies of the public datasets against docs/data_manifest.yaml.

For every dataset folder listed in the manifest (and every folder under the data root that
the manifest does not know) the tool reports which files are present or missing, their sizes
and whether the SHA-256 matches the manifest. Missing files are reported, not errors: only a
size or hash mismatch of a present file makes the exit code non-zero.

Usage (from the repository root):
  python tools/verify_data.py                       # report only
  python tools/verify_data.py --update              # also fill sha256/size of present files with sha256: null
  python tools/verify_data.py --data-root D:/data --manifest docs/data_manifest.yaml

The default data root is the environment variable BMS_SILS_DATA when it is set and not empty
(as in bms_engine.data.data_root), else <repo>/../data.

The manifest is read with PyYAML but rewritten line by line, so its comments and layout are
kept. Entries whose name is written in parentheses, e.g. "(record archive)", are placeholders
for files whose names are not yet known and are reported as such.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = REPO_ROOT / "docs" / "data_manifest.yaml"
DEFAULT_DATA_ROOT = REPO_ROOT.parent / "data"
CHUNK = 8 * 1024 * 1024


def default_data_root() -> Path:
    """BMS_SILS_DATA when set and not empty (as bms_engine.data.data_root), else <repo>/../data."""
    env = os.environ.get("BMS_SILS_DATA", "").strip()
    return Path(env) if env else DEFAULT_DATA_ROOT


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def load_manifest(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    if not isinstance(doc, dict) or "datasets" not in doc:
        raise ValueError(f"{path}: expected a mapping with a 'datasets' list")
    return doc


def is_placeholder(name: str) -> bool:
    return name.strip().startswith("(")


def parse_size(value) -> int | None:
    """Manifest sizes may be exact ints, approximate strings like '~600000', or null."""
    if value is None:
        return None
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if s.startswith("~"):
        return None
    try:
        return int(s)
    except ValueError:
        return None


@dataclass
class FileStatus:
    folder: str
    name: str
    status: str            # present | missing | placeholder | folder-missing
    size: int | None = None
    manifest_size: object = None
    manifest_sha: str | None = None
    actual_sha: str | None = None
    sha_result: str = "n/a"     # ok | mismatch | unverified | n/a
    size_result: str = "n/a"    # ok | mismatch | approximate | unverified | n/a

    @property
    def is_error(self) -> bool:
        return self.sha_result == "mismatch" or self.size_result == "mismatch"

    @property
    def needs_update(self) -> bool:
        return self.status == "present" and self.manifest_sha is None and self.actual_sha is not None


@dataclass
class Report:
    files: list[FileStatus] = field(default_factory=list)
    unknown_folders: list[str] = field(default_factory=list)
    extra_files: dict[str, list[str]] = field(default_factory=dict)

    @property
    def errors(self) -> list[FileStatus]:
        return [f for f in self.files if f.is_error]


def check_file(folder: str, entry: dict, data_root: Path, hash_present: bool = True) -> FileStatus:
    name = str(entry.get("name", ""))
    sha = entry.get("sha256")
    if sha is not None and str(sha).strip().lower() in ("", "null", "none"):
        sha = None
    st = FileStatus(folder=folder, name=name, manifest_size=entry.get("size_bytes"),
                    manifest_sha=(None if sha is None else str(sha).strip()), status="missing")
    if is_placeholder(name):
        st.status = "placeholder"
        return st
    folder_path = data_root / folder
    if not folder_path.is_dir():
        st.status = "folder-missing"
        return st
    path = folder_path / name
    if not path.is_file():
        return st
    st.status = "present"
    st.size = path.stat().st_size
    want = parse_size(st.manifest_size)
    if want is None:
        st.size_result = "approximate" if st.manifest_size is not None else "unverified"
    else:
        st.size_result = "ok" if want == st.size else "mismatch"
    if hash_present:
        st.actual_sha = sha256_of(path)
        if st.manifest_sha is None:
            st.sha_result = "unverified"
        else:
            st.sha_result = "ok" if st.actual_sha.lower() == str(st.manifest_sha).lower() else "mismatch"
    return st


def verify(manifest: dict, data_root: Path, hash_present: bool = True) -> Report:
    rep = Report()
    known = set()
    for ds in manifest.get("datasets", []):
        folder = str(ds["folder"])
        known.add(folder.lower())
        names = set()
        for entry in ds.get("files", []) or []:
            st = check_file(folder, entry, data_root, hash_present)
            names.add(st.name)
            rep.files.append(st)
        fp = data_root / folder
        if fp.is_dir():
            extra = sorted(p.name for p in fp.iterdir()
                           if p.is_file() and p.name not in names and not p.name.endswith((".part", ".parts.json", ".watch.log", ".sha256")))
            if extra:
                rep.extra_files[folder] = extra
    if data_root.is_dir():
        for p in sorted(data_root.iterdir()):
            if p.is_dir() and p.name.lower() not in known and not p.name.startswith((".", "_")):
                rep.unknown_folders.append(p.name)
    return rep


def format_report(rep: Report, data_root: Path) -> str:
    out = [f"data root: {data_root}"]
    cur = None
    for st in rep.files:
        if st.folder != cur:
            cur = st.folder
            out.append(f"[{cur}]")
        if st.status == "present":
            size_txt = f"{st.size:,} B"
            if st.size_result == "mismatch":
                size_txt += f" (manifest {st.manifest_size}) SIZE MISMATCH"
            elif st.size_result == "approximate":
                size_txt += f" (manifest {st.manifest_size})"
            sha_txt = {"ok": "sha256 OK", "mismatch": "SHA256 MISMATCH", "unverified": "sha256 not in manifest",
                       "n/a": "sha256 not computed"}[st.sha_result]
            out.append(f"  present   {st.name}: {size_txt}, {sha_txt}")
        elif st.status == "placeholder":
            out.append(f"  pending   {st.name}: file name not yet known")
        elif st.status == "folder-missing":
            out.append(f"  missing   {st.name}: folder {st.folder} not downloaded")
        else:
            out.append(f"  missing   {st.name}")
    for folder, extra in rep.extra_files.items():
        out.append(f"[{folder}] files not in the manifest: {', '.join(extra)}")
    for folder in rep.unknown_folders:
        out.append(f"[{folder}] folder not in the manifest")
    n_present = sum(1 for f in rep.files if f.status == "present")
    n_missing = sum(1 for f in rep.files if f.status in ("missing", "folder-missing"))
    n_ok = sum(1 for f in rep.files if f.sha_result == "ok")
    out.append(f"summary: {n_present} present ({n_ok} hash OK), {n_missing} missing, "
               f"{sum(1 for f in rep.files if f.status == 'placeholder')} pending, {len(rep.errors)} errors")
    return "\n".join(out)


# ---------------------------------------------------------------- manifest text update
_FLOW_RE = re.compile(r"^(\s*-\s*)(\{.*)$")
_FOLDER_RE = re.compile(r"^\s*-\s*folder:\s*(\S+)")
_NAME_RE = re.compile(r"^(\s*)-\s*name:\s*(.+?)\s*$")
_KEY_RE = re.compile(r"^(\s*)(size_bytes|sha256):\s*([^#]*?)\s*(#.*)?$")


def _unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    return s


def _scalar(s: str) -> str:
    """YAML scalar text (quoted or plain, optionally followed by a # comment) -> its string value."""
    try:
        v = yaml.safe_load(s)
    except yaml.YAMLError:
        return _unquote(s)
    return "" if v is None else str(v)


def _split_flow(text: str) -> tuple[list[str], str] | None:
    """Split '{a: 1, "b, c": 2} # x' into its top-level item texts and the rest after '}'.
    Quotes are respected, so names may hold commas, colons, braces or '#'. None if unbalanced."""
    if not text.startswith("{"):
        return None
    items, cur, quote = [], [], None
    k = 1
    while k < len(text):
        ch = text[k]
        if quote:
            cur.append(ch)
            if ch == quote:
                if quote == "'" and k + 1 < len(text) and text[k + 1] == "'":
                    cur.append("'")          # '' is an escaped quote inside single quotes
                    k += 1
                else:
                    quote = None
            elif ch == "\\" and quote == '"' and k + 1 < len(text):
                cur.append(text[k + 1])
                k += 1
        elif ch in "\"'":
            quote = ch
            cur.append(ch)
        elif ch == ",":
            items.append("".join(cur).strip())
            cur = []
        elif ch == "}":
            last = "".join(cur).strip()
            if last:
                items.append(last)
            return items, text[k + 1:]
        else:
            cur.append(ch)
        k += 1
    return None


def _flow_items(body: str) -> list[tuple[str, str]]:
    """'{name: x, size_bytes: 1}' -> [('name', 'x'), ('size_bytes', '1')] (raw value text)."""
    split = _split_flow(body if body.lstrip().startswith("{") else "{" + body + "}")
    if split is None:
        return []
    items = []
    for part in split[0]:
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        items.append((k.strip(), v.strip()))
    return items


def _structure(doc: dict) -> list:
    """Everything of the manifest except the fields --update may change (for a before/after check)."""
    out = []
    for ds in doc.get("datasets", []) or []:
        files = [{k: v for k, v in f.items() if k not in ("size_bytes", "sha256")} for f in ds.get("files", []) or []]
        out.append(({k: v for k, v in ds.items() if k != "files"}, files))
    return [out, {k: v for k, v in doc.items() if k not in ("datasets", "verified")}]


def update_manifest_text(text: str, rep: Report, date: str | None = None) -> tuple[str, int]:
    """Fill size_bytes/sha256 of present files whose manifest sha256 is null; set the verified note.
    Returns (new_text, number_of_entries_updated). Comments and layout are preserved."""
    date = date or _dt.date.today().isoformat()
    updates = {(f.folder, f.name): f for f in rep.files if f.needs_update}
    lines = text.splitlines()
    out: list[str] = []
    folder = None
    pending: FileStatus | None = None    # block-style entry being rewritten
    n_updated = 0
    done_block: set[tuple[str, str]] = set()
    for line in lines:
        m = _FOLDER_RE.match(line)
        if m:
            folder = _unquote(m.group(1))
            pending = None
            out.append(line)
            continue
        m = _FLOW_RE.match(line)
        split = _split_flow(m.group(2)) if m else None
        if split is not None and folder is not None:
            raw_items, rest = split          # rest: text after '}' (spaces, a trailing comment)
            keys = {}
            for part in raw_items:
                if ":" in part:
                    k, v = part.split(":", 1)
                    keys[k.strip()] = v.strip()
            st = updates.get((folder, _scalar(keys.get("name", ""))))
            if st is not None:
                new_items = []
                for part in raw_items:
                    k = part.split(":", 1)[0].strip() if ":" in part else ""
                    if k == "size_bytes":
                        part = f"size_bytes: {st.size}"
                    elif k == "sha256":
                        part = f"sha256: {st.actual_sha}"
                    new_items.append(part)
                if "size_bytes" not in keys:
                    new_items.append(f"size_bytes: {st.size}")
                if "sha256" not in keys:
                    new_items.append(f"sha256: {st.actual_sha}")
                out.append(f"{m.group(1)}{{{', '.join(new_items)}}}{rest}")
                n_updated += 1
                continue
            out.append(line)
            continue
        m = _NAME_RE.match(line)
        if m and folder is not None:
            name = _scalar(m.group(2))        # handles quotes and a trailing # comment
            pending = updates.get((folder, name))
            out.append(line)
            continue
        m = _KEY_RE.match(line)
        if m and pending is not None:
            key = m.group(2)
            comment = f"   {m.group(4)}" if m.group(4) else ""
            if key == "size_bytes":
                out.append(f"{m.group(1)}size_bytes: {pending.size}{comment}")
            else:
                out.append(f"{m.group(1)}sha256: {pending.actual_sha}{comment}")
                if (pending.folder, pending.name) not in done_block:
                    done_block.add((pending.folder, pending.name))
                    n_updated += 1
            continue
        if pending is not None and line.strip() and not line.startswith(" "):
            pending = None
        out.append(line)
    new_text = "\n".join(out) + ("\n" if text.endswith("\n") else "")
    new_text = set_verified_note(new_text, date, n_updated)
    _check_update(text, new_text, updates)
    return new_text, n_updated


def _check_update(old_text: str, new_text: str, updates: dict) -> None:
    """The rewritten manifest must parse, keep every field except size_bytes/sha256/verified, and
    carry the new hash of every entry that needed one. Raises ValueError (nothing is written)."""
    old = yaml.safe_load(old_text)
    try:
        new = yaml.safe_load(new_text)
    except yaml.YAMLError as e:
        raise ValueError(f"--update produced unparsable YAML: {e}") from e
    if not isinstance(new, dict) or _structure(new) != _structure(old):
        raise ValueError("--update changed manifest fields other than size_bytes/sha256/verified")
    got = {(str(ds["folder"]), str(f.get("name", ""))): f
           for ds in new.get("datasets", []) or [] for f in ds.get("files", []) or []}
    missed = [f"{k[0]}/{k[1]}" for k, st in updates.items()
              if str(got.get(k, {}).get("sha256", "")).lower() != st.actual_sha.lower()]
    if missed:
        raise ValueError("--update could not rewrite the entries of: " + ", ".join(missed)
                         + " (unsupported layout; fill sha256/size_bytes by hand)")


def set_verified_note(text: str, date: str, n_updated: int) -> str:
    note = (f'verified: "{date}: tools/verify_data.py --update filled {n_updated} entries; '
            f'sha256 of present files checked, null entries are not yet downloaded"')
    lines = text.splitlines()
    for k, line in enumerate(lines):
        if line.startswith("verified:"):
            lines[k] = note
            break
    else:
        for k, line in enumerate(lines):
            if line.startswith("datasets:"):
                lines.insert(k, note)
                break
        else:
            lines.insert(0, note)
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--data-root", type=Path, default=None,
                    help=f"data root (default: BMS_SILS_DATA if set and not empty, else {DEFAULT_DATA_ROOT})")
    ap.add_argument("--update", action="store_true", help="fill sha256/size of present files that have sha256: null")
    ap.add_argument("--no-hash", action="store_true", help="skip hashing (sizes and presence only)")
    args = ap.parse_args(argv)
    data_root = args.data_root if args.data_root is not None else default_data_root()

    manifest = load_manifest(args.manifest)
    rep = verify(manifest, data_root, hash_present=not args.no_hash)
    print(format_report(rep, data_root))
    if args.update:
        raw = args.manifest.read_bytes()
        newline = "\r\n" if b"\r\n" in raw else "\n"      # keep the existing line endings of the file
        text = raw.decode("utf-8").replace("\r\n", "\n")
        new_text, n = update_manifest_text(text, rep)
        with open(args.manifest, "w", encoding="utf-8", newline=newline) as f:
            f.write(new_text)
        print(f"manifest updated: {n} entries filled in {args.manifest}")
        load_manifest(args.manifest)   # must still parse
    if rep.errors:
        for f in rep.errors:
            print(f"ERROR {f.folder}/{f.name}: size {f.size_result}, sha256 {f.sha_result}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
