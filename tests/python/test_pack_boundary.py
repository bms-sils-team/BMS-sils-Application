"""Pack boundary, part one: which code may reference the internals of the virtual battery pack today (gate
G-BOUNDARY; docs/architecture_modules.md section 4.3, rule R7).

Until the plant port exists (step S3), the pack is not a plugin: its code sits inside the closed-loop kernel
(engine/+bms_engine/build_pack_library.m and parts of build_harness.m and run_job.m, debt DEBT-10). This test lists
every code file that reaches into the pack today, by kind, and fails when another file starts to (a new coupling that
the extraction in S3 would have to undo) or when a listed file no longer does (then its entry is removed, so the list
only shrinks while S3 moves the pack behind the port).

Pack internals, by kind:
* builder: the library builder ``build_pack_library``;
* library: the pack library name ``bms_pack_<np>p_rc2h``;
* variables: the pack's model-workspace variables, read from the plant-port contract
  (contracts/plant_port/1.0/reserved_names.yaml, ``reference_plugin_variables``); ``cell_capacity_ah`` is left out,
  because it is also a result.json key that the kernel writes and the judge reads (contract result_json/1);
* init_reader: run_job.m's reader of the initial state, ``expand_pack``;
* blocks: the names of the pack's Simulink blocks (Group k, V sensor k, V group k, V groups, I sensor, I source,
  I cmd PS, Pack to source sign).

Scanned: every .m, .py, .ps1 and .sh file of the platform tree, except recorded data (evidence/, tests/fixtures/),
generated output (runs/, build/, engine/harness/, slprj/, ...) and this file. Comments and Python docstrings do not
count, so code may still describe the pack.

Not repeated here: tests/python/test_contracts.py already checks that the reserved names of the plant-port contract
equal the loop and pack variables that build_harness.m:assign_defaults and run_job.m set. Part two lands with S3:
no ``bms_engine.`` reference in a plugin package, no call into a plugin outside the five port functions, and no
result.json key outside ``plant`` from a plugin's facts().
"""

from __future__ import annotations

import ast
import functools
import io
import os
import re
import tokenize
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
THIS = Path(__file__).resolve()
RESERVED = ROOT / "contracts" / "plant_port" / "1.0" / "reserved_names.yaml"
CODE_SUFFIXES = {".m", ".py", ".ps1", ".sh"}
SKIP_DIRS = {".git", "__pycache__", "runs", "build", "data", "slprj", "Output", "slcov_output", ".venv", "venv",
             ".pytest_cache", "node_modules"}
SKIP_PREFIXES = ("evidence/", "tests/fixtures/", "engine/harness/", "reports/coverage/")
SHARED_WITH_RESULT_JSON = {"cell_capacity_ah"}

# Every code file that references pack internals today, with the kinds it references.
ALLOWED = {
    # PACK itself: the library builder (moves into the reference plugin m50t_rc2h in S3a)
    "engine/+bms_engine/build_pack_library.m": {"builder", "library"},
    # kernel files that hold pack code today (DEBT-10): the library call, the pack blocks and their variables; run_job
    # sets the pack variables and reads the initial state with expand_pack
    "engine/+bms_engine/build_harness.m": {"builder", "variables", "blocks"},
    "engine/+bms_engine/run_job.m": {"init_reader", "variables"},
    # MATLAB test of the RC wiring: reads the parameters of <model>/Group 1 (changes in S3b, design section 7.1)
    "engine/tests/test_plant_rc_consistency.m": {"variables", "blocks"},
    # contract test: emulates run_job.m:expand_pack for the initial-state test vectors
    "tests/python/test_contracts.py": {"init_reader"},
    # boundary test: the probe of DEBT-10 looks for the pack code in the kernel files
    "tests/python/test_module_boundaries.py": {"builder", "blocks", "init_reader"},
    # comparison-tool test: the pack library names that the closed-loop comparison reports
    "tests/python/test_compare_closed_loop.py": {"library"},
    # LEGACY (frozen 1S4P proof of concept): its own sign gain block of the same name
    "build_bms_1s4p_closed_loop.m": {"blocks"},
}


@functools.lru_cache(maxsize=None)
def kinds() -> dict:
    """{kind: compiled pattern}; the variable names come from the plant-port contract."""
    ref = yaml.safe_load(RESERVED.read_text(encoding="utf-8"))["reference_plugin_variables"]
    names = [n for n in ref["names"] if n not in SHARED_WITH_RESULT_JSON]
    per_group = [p.replace("<k>", "") for p in ref["per_group"]]
    assert names and per_group and all(p.endswith("_") for p in per_group), ref
    blocks = ("Group (?:%d|\\d+)", "V sensor", "V groups?", "I sensor", "I source", "I cmd PS", "Pack to source sign")
    return {
        "builder": re.compile(r"\bbuild_pack_library\b"),
        "library": re.compile(r"\bbms_pack_"),
        "variables": re.compile(r"\b(?:" + "|".join(map(re.escape, names)) + r")\b|\b(?:"
                                + "|".join(map(re.escape, per_group)) + r")(?:\d+|%d|<k>)"),
        "init_reader": re.compile(r"\bexpand_pack\b"),
        "blocks": re.compile(r"""(?:/|"|')(?:""" + "|".join(blocks) + r")\b"),
    }


def python_code(text: str) -> str:
    """Python source with comments and docstrings blanked out (line numbers kept)."""
    rows = [list(line) for line in text.splitlines(keepends=True)]
    spans = [(t.start, t.end) for t in tokenize.generate_tokens(io.StringIO(text).readline)
             if t.type == tokenize.COMMENT]
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            c = first.value if isinstance(first, ast.Expr) else None
            if isinstance(c, ast.Constant) and isinstance(c.value, str):
                spans.append(((c.lineno, c.col_offset), (c.end_lineno, c.end_col_offset)))
    for (l0, c0), (l1, c1) in spans:
        for ln in range(l0, l1 + 1):
            row = rows[ln - 1]
            for i in range(c0 if ln == l0 else 0, min(c1 if ln == l1 else len(row), len(row))):
                if row[i] not in "\r\n":
                    row[i] = " "
    return "".join("".join(r) for r in rows)


def matlab_code(text: str) -> str:
    """MATLAB source without comments (line comments, %{ %} blocks, text after '...'); strings are kept."""
    out, block = [], False
    for line in text.splitlines():
        s = line.strip()
        if s in ("%{", "%}"):
            block = s == "%{"
            continue
        if block:
            continue
        res, i, mode, prev = [], 0, None, ""
        while i < len(line):
            ch = line[i]
            if mode is None:
                if ch == "%" or line.startswith("...", i):
                    break
                if ch == '"' or (ch == "'" and not (prev and (prev.isalnum() or prev in "_)]}.'\""))):
                    mode = ch                       # a quote after a name or a bracket is a transpose
            elif ch == mode:
                if line[i + 1:i + 2] == mode:
                    res.append(ch)
                    i += 1
                else:
                    mode = None
            res.append(ch)
            if not ch.isspace():
                prev = ch
            i += 1
        out.append("".join(res))
    return "\n".join(out)


def script_code(text: str) -> str:
    """PowerShell or shell source without '#' line comments."""
    return re.sub(r"(?m)(^|\s)#.*$", r"\1", text)


def code_files() -> list:
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel_dir = Path(dirpath).relative_to(ROOT).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir + "/"
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not (rel_dir + d + "/").startswith(SKIP_PREFIXES)]
        for name in filenames:
            p = Path(dirpath) / name
            if p.suffix in CODE_SUFFIXES and p.resolve() != THIS:
                out.append(rel_dir + name)
    return sorted(out)


@functools.lru_cache(maxsize=None)
def references() -> dict:
    """{file: {kind: sorted matches}} of every scanned code file that references pack internals."""
    out = {}
    for rel in code_files():
        text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        if not any(rx.search(text) for rx in kinds().values()):
            continue                                       # nothing to find even in comments: skip the stripping
        suffix = Path(rel).suffix
        code = python_code(text) if suffix == ".py" else matlab_code(text) if suffix == ".m" else script_code(text)
        hits = {k: sorted(set(rx.findall(code))) for k, rx in kinds().items()}
        hits = {k: v for k, v in hits.items() if v}
        if hits:
            out[rel] = hits
    return out


def test_the_scan_sees_the_code_and_every_kind():
    files = code_files()
    assert {"engine/+bms_engine/run_job.m", "bms_core/tier_b.py", "app/streamlit_app.py"} <= set(files), len(files)
    assert not any(f.startswith(SKIP_PREFIXES) for f in files)
    seen = {k for hits in references().values() for k in hits}
    assert seen == set(kinds()), f"no file references {sorted(set(kinds()) - seen)}: the patterns no longer match"


def test_only_the_listed_files_reference_pack_internals():
    """A file outside ALLOWED (or a new kind in a listed file) is a new coupling to the pack: reach the pack through
    job.json and result.json, or ask the lead before the plant port exists. A listed file or kind that is no longer
    found is removed from ALLOWED, so the list shrinks as S3 moves the pack behind the port."""
    found = {rel: set(hits) for rel, hits in references().items()}
    new = [f"{rel}: {sorted(found[rel] - ALLOWED.get(rel, set()))} "
           f"({'; '.join(m for k in sorted(found[rel] - ALLOWED.get(rel, set())) for m in references()[rel][k])})"
           for rel in sorted(found) if found[rel] - ALLOWED.get(rel, set())]
    stale = [f"{rel}: {sorted(want - found.get(rel, set()))}" for rel, want in sorted(ALLOWED.items())
             if want - found.get(rel, set())]
    assert not new, "new references to pack internals:\n  " + "\n  ".join(new)
    assert not stale, "listed references that are gone (remove them from ALLOWED):\n  " + "\n  ".join(stale)


def test_no_python_product_code_reaches_into_the_pack():
    """The platform's Python (bms_core/, app/, tools/) reaches the pack only as data: job.json, result.json and
    plant.csv."""
    product = sorted(rel for rel in references() if rel.startswith(("bms_core/", "app/", "tools/")))
    assert not product, product
