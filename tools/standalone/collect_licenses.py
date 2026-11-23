"""Copy the licence files of the Python that runs this script and of its installed packages into a folder, and write an
index of them (step 4 of tools/standalone/build_standalone.ps1, run with the virtual environment of the standalone
build).

    <venv python> tools/standalone/collect_licenses.py <folder>

What it writes into the folder:

* one file per licence file of a package, named ``<package>-<its path inside the package>`` with the folder separators
  written as two underscores, so that two files of one name in one package both stay (until 2026-11-23 the name was
  ``<package>-<file name>`` and 28 of 115 files overwrote another);
* ``Python-LICENSE.txt``, the licence of the Python that runs this script;
* for a package whose wheel holds no licence file and whose metadata names the Apache License 2.0: that licence text,
  taken from the files of the other packages (it is taken only when at least two of them hold the same terms), as
  ``<package>-LICENSE-Apache-2.0.txt``;
* ``THIRD_PARTY.md`` and ``third_party.json``: every package with its version, the licence its metadata names and its
  files in this folder.

A licence file of a package is a file whose name begins with LICENSE, LICENCE, COPYING, NOTICE or AUTHORS, one whose
name holds LICENSE, LICENCE, COPYING or NOTICE (pandas keeps the licences of what it bundles as ``<NAME>_LICENSE``),
or a file of the folder ``licenses`` of the package's metadata. Python sources are never one.

Exit code: 0 when every package has a licence text in the folder, 1 when one has none (the build stops: a bundle must
not go out with a package whose terms it does not carry). This is a collection of files, not a legal review.
"""

from __future__ import annotations

import hashlib
import importlib.metadata as md
import json
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Iterable, Optional

STARTS = ("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS")
HOLDS = ("LICENSE", "LICENCE", "COPYING", "NOTICE")
NOT_A_LICENCE = (".py", ".pyc", ".pyi", ".pyd", ".so", ".dll", ".exe", ".js", ".css", ".html", ".map", ".json")
INDEX_MD, INDEX_JSON = "THIRD_PARTY.md", "third_party.json"
APACHE_NAME = "LICENSE-Apache-2.0.txt"
_APACHE_START = "Apache License Version 2.0, January 2004"
_APACHE_END = "END OF TERMS AND CONDITIONS"


def is_licence_file(path: str) -> bool:
    """Whether this file of a package (its path inside the package, with forward slashes) is a licence file."""
    p = PurePosixPath(path)
    name = p.name.upper()
    if name.endswith(tuple(s.upper() for s in NOT_A_LICENCE)):
        return False
    if name.startswith(STARTS) or any(word in name for word in HOLDS):
        return True
    parts = [part.lower() for part in p.parts[:-1]]
    return any(part.endswith(".dist-info") for part in parts) and "licenses" in parts


def target_name(package: str, path: str) -> str:
    """The name a licence file gets in the folder: the package, then its path with ``__`` for the separators. The
    metadata folder of the package is left out of the path (it repeats the package's name)."""
    parts = [part for part in PurePosixPath(path).parts if not part.lower().endswith(".dist-info")]
    return f"{package}-{'__'.join(parts)}"


def metadata_licence(metadata) -> str:
    """The licence a package's metadata names: the expression, else the classifiers, else the first line of the free
    text; "" when it names none."""
    expression = (metadata.get("License-Expression") or "").strip()
    if expression:
        return expression
    classifiers = [c.split("::")[-1].strip() for c in (metadata.get_all("Classifier") or []) if c.startswith("License")]
    if classifiers:
        return "; ".join(classifiers)
    text = (metadata.get("License") or "").strip()
    return text.splitlines()[0][:80] if text else ""


def is_apache_2(licence: str) -> bool:
    text = licence.lower()
    return "apache" in text and not any(other in text for other in (" or ", " and ", ";", "gpl", "mit", "bsd"))


def apache_terms(text: str) -> Optional[str]:
    """The terms of the Apache License 2.0 in ``text`` with blanks made one, or None when it is another text."""
    flat = re.sub(r"\s+", " ", text).strip()
    start, end = flat.find(_APACHE_START), flat.find(_APACHE_END)
    return flat[start:end + len(_APACHE_END)] if start == 0 and end > 0 else None


def packages(distributions: Iterable) -> list:
    """What this script needs of every installed package, sorted by name: {"name", "version", "licence", "files"
    (pairs of the path inside the package and the bytes of the file)}."""
    out = []
    for dist in distributions:
        files = []
        for f in dist.files or []:
            path = PurePosixPath(str(f).replace("\\", "/")).as_posix()
            if not is_licence_file(path):
                continue
            located = Path(str(f.locate()))
            if located.is_file():
                files.append((path, located.read_bytes()))
        out.append({"name": dist.metadata["Name"], "version": dist.metadata["Version"],
                    "licence": metadata_licence(dist.metadata), "files": files})
    return sorted(out, key=lambda p: p["name"].lower())


def collect(found: list, out: Path, python_licence: Optional[bytes] = None) -> dict:
    """Write the licence files of ``found`` (what :func:`packages` gives) and the two index files into ``out``.
    Returns the index: {"python": [file], "packages": [{"name", "version", "licence", "files", "note"}], "missing":
    [names of the packages without a licence text]}."""
    out.mkdir(parents=True, exist_ok=True)
    index = {"python": [], "packages": [], "missing": []}
    if python_licence is not None:
        (out / "Python-LICENSE.txt").write_bytes(python_licence)
        index["python"].append("Python-LICENSE.txt")
    terms: dict = {}                                  # the Apache terms the packages carry -> the bytes of one such file
    count: dict = {}
    for package in found:
        for _path, data in package["files"]:
            core = apache_terms(data.decode("utf-8", errors="replace"))
            if core is not None:
                key = hashlib.sha256(core.encode("utf-8")).hexdigest()
                terms.setdefault(key, data)
                count[key] = count.get(key, 0) + 1
    common = max(count, key=count.get) if count else None
    for package in found:
        entry = {"name": package["name"], "version": package["version"], "licence": package["licence"], "files": [],
                 "note": ""}
        for path, data in package["files"]:
            name = target_name(package["name"], path)
            while (out / name).exists() and (out / name).read_bytes() != data:
                name += "_"                           # another file of the same name (cannot happen within one package)
            (out / name).write_bytes(data)
            if name not in entry["files"]:
                entry["files"].append(name)
        if not entry["files"]:
            if is_apache_2(package["licence"]) and common is not None and count[common] >= 2:
                name = f"{package['name']}-{APACHE_NAME}"
                (out / name).write_bytes(terms[common])
                entry["files"].append(name)
                entry["note"] = ("the wheel holds no licence file; this is the text of the Apache License 2.0 as "
                                 f"{count[common]} other files of this folder carry it")
            else:
                entry["note"] = "no licence file in the wheel, and none could be added"
                index["missing"].append(package["name"])
        index["packages"].append(entry)
    (out / INDEX_JSON).write_text(json.dumps(index, indent=1, ensure_ascii=True) + "\n", encoding="ascii", newline="\n")
    lines = ["# Third-party Python packages of this bundle", "",
             "The packages of the Python environment the bundle was built from, with the licence their own metadata",
             "names and their licence files in this folder. Not every package of the list is inside the bundle: the",
             "build tools (pip, setuptools, PyInstaller and what it needs) are listed too. The licence of Python itself",
             "is `Python-LICENSE.txt`, that of the bundled compiler `llvm-mingw-LICENSE.TXT`. This list is made by",
             "`tools/standalone/collect_licenses.py`; it is a collection of files, not a legal review.", "",
             "| package | version | licence (its metadata) | files in this folder |", "|---|---|---|---|"]
    for e in index["packages"]:
        files = ", ".join(f"`{name}`" for name in e["files"]) or "none"
        lines.append(f"| {e['name']} | {e['version']} | {e['licence'] or 'not named'} | {files}"
                     + (f" ({e['note']})" if e["note"] else "") + " |")
    (out / INDEX_MD).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return index


def main(argv: Optional[list] = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: collect_licenses.py <folder>", file=sys.stderr)
        return 2
    out = Path(args[0])
    python_licence = Path(sys.base_prefix) / "LICENSE.txt"
    index = collect(packages(md.distributions()), out, python_licence.read_bytes() if python_licence.is_file() else None)
    files = len(index["python"]) + sum(len(e["files"]) for e in index["packages"])
    print(f"{files} licence file(s) of {len(index['packages'])} package(s) -> {out}")
    for e in index["packages"]:
        if e["note"]:
            print(f"  {e['name']}: {e['note']}")
    if index["missing"]:
        print(f"ERROR: no licence text for {', '.join(index['missing'])}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
