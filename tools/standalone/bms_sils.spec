# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec of the standalone build of BMS SILS (run by tools/standalone/build_standalone.ps1).

One folder ``dist/bms_sils`` with ``bms_sils.exe`` (bms_core/standalone.py through tools/standalone/bms_sils_entry.py),
the files the platform reads at run time at the paths of the working tree (``contents_directory='.'``, so ROOT of every
bms_core module is the bundle folder), and the Python packages of tools/standalone/requirements-standalone.txt. The app
script and the report template are data: the imports of the app are listed here, since the analysis does not read it.
The clang toolchain is copied next to the bundle by the build script, not by this spec.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

REPO = Path(SPECPATH).resolve().parents[1]

# folders and files the platform reads at run time (paths relative to the working tree)
DATA_TREES = ("app", "dut", "requirements", "scenarios", "contracts", "engine/plant", "engine/thermal",
              "bms_core/report/templates")
DATA_FILES = ("tools/standalone/toolchain.json", "tools/bms_dut_v2.def", "tools/bms_protection.def",
              "docs/standards_evidence_map.yaml")


def tree(rel):
    base = REPO / rel
    return [(str(p), str(Path(rel) / p.relative_to(base).parent)) for p in sorted(base.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts]


datas = [item for rel in DATA_TREES for item in tree(rel)]
datas += [(str(REPO / rel), str(Path(rel).parent)) for rel in DATA_FILES]
# the sources of the Python engine: its result names them by one SHA-256 (bms_core.pyengine.kernel_sources_sha256)
datas += [(str(p), "bms_core/pyengine") for p in sorted((REPO / "bms_core" / "pyengine").glob("*.py"))]
datas += collect_data_files("streamlit") + copy_metadata("streamlit")
for dist in ("altair", "pandas", "numpy", "pyarrow", "jsonschema", "jinja2", "pyyaml", "matplotlib", "anthropic", "pypdf"):
    try:
        datas += copy_metadata(dist)
    except Exception:  # noqa: BLE001 - a package without metadata of its own name
        pass

# anthropic (the Claude API backend of the adapter draft) and pypdf (the pages of a PDF for a draft) are imported inside
# functions of bms_core.adapter_ai and bms_core.adapter_docs; their own modules are listed so that none is missed
hiddenimports = (collect_submodules("bms_core") + collect_submodules("streamlit") + collect_submodules("anthropic")
                 + collect_submodules("pypdf")
                 + ["altair", "pandas", "matplotlib.backends.backend_agg", "yaml", "jsonschema", "jinja2"])

a = Analysis([str(REPO / "tools" / "standalone" / "bms_sils_entry.py")], pathex=[str(REPO)], datas=datas,
             hiddenimports=hiddenimports,
             excludes=["matlab", "matlab.engine", "tkinter", "pytest", "IPython", "scipy", "galvani", "pymupdf", "fitz"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="bms_sils", console=True, contents_directory=".")
coll = COLLECT(exe, a.binaries, a.datas, name="bms_sils")
