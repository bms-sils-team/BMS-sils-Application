"""Closed-loop regression gate (G-CL): fresh Tier B run folders against the 2026-11-10 baseline fixture.

The fixture ``tests/fixtures/closed_loop_baseline`` holds the 24 closed-loop runs recorded on 2026-11-10 at commit
f43646a with the batch adapter (suite1: the 11 generated REQSET-M50T-3S4P-V0 scenarios and the examples SCN-COV-CL-301,
SCN-OCD-CL-302 and SCN-COV-CL-303; suite2: the 9 extra scenarios of the fixture's ``scenarios/`` folder; runb: one
``run-b`` of SCN-COV-CL-301). Its README.md says how they were recorded. This is a RUN tool
(docs/architecture_modules.md, M21): it reads run folders, never starts MATLAB, and with ``--rejudge`` judges the logs
again with the ``bms_core`` of the tree it belongs to.

Usage, from the root of a working tree of the repository (Python 3.12 with ``-P``; ``--rejudge`` imports the bms_core
found on ``PYTHONPATH``, else the one of the tree this tool belongs to)::

    py -3.12 -P tools/regression/compare_closed_loop.py --candidate PATH [--candidate PATH ...] [--runs-root DIR]
                                                        [--all] [--rejudge] [--json OUT] [--fixture DIR]
    py -3.12 -P tools/regression/compare_closed_loop.py --rejudge    # re-judge the 24 fixture runs only
    py -3.12 -P tools/regression/compare_closed_loop.py              # check the fixture against its MANIFEST.tsv
    py -3.12 -P tools/regression/compare_closed_loop.py --freeze BASELINE --out DIR [--root repo=PATH] [--root out=PATH]

PATH is a run folder (it holds run_record.json), a suite folder (it holds suite_result.json; its run folders are looked
up in --runs-root, <suite>/runs, <suite> and <tree>/runs, because ``suite-b`` writes them to <tree>/runs whatever
``--out`` says; a folder of the named run id counts only when its run_record.json names the scenario the suite lists,
because run ids restart every day and in every runs folder), or a folder that holds such folders (searched three
levels deep).

Matching. A candidate suite is compared with the baseline suite that shares most of its scenario ids, run by run
(scenario id); a run of that baseline suite that the candidate lacks, or whose folder is not found (or holds another
scenario), is a missing run.
A single candidate run is compared with the baseline run of the same scenario id, the run-b run first
(SCN-COV-CL-301 is in runb and in suite1, with identical logs). With ``--all`` every baseline run needs a candidate.

Must match (a difference is a mismatch, exit 1):

* the five files of a run folder are present;
* signals.csv, plant.csv and job.json byte for byte (a differing CSV is summarised per column: largest absolute
  difference and first differing row, on the baseline time grid when the grids differ);
* run_record.json: ``tier``; the scenario as judged (``scenario.id``, ``version``, ``sha256``, ``expect``,
  ``verifies``); ``reqset.id`` and ``reqset.sha256``; the whole ``results`` block (verdict, basis, every field of every
  check matched by check id, requirement id and occurrence, the check order, ``plant_envelope``,
  ``designed_outcome_met``, ``applicability`` except its descriptive ``rule`` text); a top-level key present on one
  side only;
* for a candidate suite: its suite_result.json against the baseline's, with tools/regression/compare_suites.py
  (counts, traceability, every check of every result; created_utc, the DUT paths and the run ids are not compared).

Listed only (information, never a mismatch): ``results.applicability.rule`` (the descriptive rule text of
bms_core.oracle.applicability.RULE, whose wording changed with schema 1.1 while every applicability decision stayed the
same; tools/regression/compare_suites.py ignores it for the same reason), every other field of run_record.json and
every field of result.json
(engine facts: harness and model name and hash, coverage, cell facts, environment, the DUT build record), compared
after both sides went through the placeholder rule below, so that the checkout folder, the user folder and the host
name do not show as differences, and the pack identity of both sides (``pack_library`` today; the ``plant.plugin``
block of result.json once the plant port exists). Never compared: ``run_id``, ``created_utc``, ``scenario.path``,
``reqset.path``, the run record's ``engine`` block (its copy of result.json) except ``matlab_exit`` and
``matlab_exit_forced``, times (``sim_wall_s``, ``wall_s``, ``harness.build_s``, ``env.captured_utc``), the harness
cache state (``harness.status``, ``harness.built``, ``harness_built``, ``harness.lock_file``, ``harness.evicted``) and
the traces of the DUT host build (``created_utc``, ``cached``, ``log_tail``, the temporary DLL).

Placeholder rule (the fixture's result.json and run_record.json were stored this way; a candidate's are read this way).
It works on the JSON text and replaces, in this order, every occurrence of:

1. an explicit root, the longest first: ``<repo>``, the working tree that ran the jobs (for a candidate the folder above
   ``engine/harness`` in its result.json, else the tree of this tool), and, for the fixture only, ``<out>``, the folder
   that received the baseline's outputs;
2. ``<tmp>`` for ``X:/Users/<name>/AppData/Local/Temp``, ``<home>`` for ``X:/Users/<name>``, ``<programfiles-x86>``
   for ``X:/Program Files (x86)`` and ``<programfiles>`` for ``X:/Program Files``, with any drive letter, either
   separator and in any case;
3. the value of every ``"host"`` key: ``<host>``.

Only the root of a path is replaced; the rest of it keeps its separators. Nothing else changes.

``--rejudge`` re-judges every fixture run folder, and every compared candidate folder, with
``bms_core.tier_b.judge_tier_b_full`` (as tests/python/test_applicability.py does for the recorded fixtures) and
compares the verdict, every field of every check and the plant envelope with the folder's own run_record.json; for the
fixture suites also the traceability (``bms_core.evidence.trace.traceability_matrix``) and the verdict counts with
their suite_result.json. The requirement set is the run record's ``reqset.path``, a relative one read in --repo-root
(default: the tree of this tool); the report says whether its SHA-256 is the recorded one.

``--freeze BASELINE --out DIR`` builds a fixture from a baseline folder laid out as the 2026-11-10 one (manifest.json,
manifest_files.tsv, closed_loop/, scenarios_extra/): byte copies of the extra scenarios, the suite results,
signals.csv, plant.csv and job.json; result.json and run_record.json through the placeholder rule; no coverage and no
MATLAB logs; ``.gitattributes`` (``* -text``), ``.gitignore`` (``!runs/``: the repository's root .gitignore ignores
every folder named runs/, which would leave the suites' run folders out of a commit) and MANIFEST.tsv with the stored
and the original size and SHA-256 of every data file. The roots default to manifest.json ``worktree`` (repo) and
``baseline_folder`` (out). It refuses a source file whose hash differs from manifest_files.tsv, a stored file that
still holds an absolute path, and a stored JSON that differs from its original anywhere but in path roots and host
names.

Exit code: 0 every compared run matches (and re-judges as recorded); 1 a mismatch, a missing run, a differing suite
result or a re-judge difference; 2 a usage error: no candidate run found, a candidate scenario without a baseline run,
a candidate suite that matches no baseline suite, a fixture that differs from its MANIFEST.tsv, or --rejudge without a
loadable bms_core.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import hashlib
import importlib.util
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterable, Optional

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEFAULT_FIXTURE = REPO / "tests" / "fixtures" / "closed_loop_baseline"

SCHEMA = "bms-sils/compare-closed-loop/1"
EXIT_MATCH, EXIT_MISMATCH, EXIT_USAGE = 0, 1, 2

BYTE_FILES = ("signals.csv", "plant.csv", "job.json")
JSON_FILES = ("result.json", "run_record.json")
RUN_FILES = BYTE_FILES + JSON_FILES
MANIFEST = "MANIFEST.tsv"
FIXTURE_DOCS = ("README.md", ".gitattributes", ".gitignore", MANIFEST)
GITATTRIBUTES = "* -text\n"
# the root .gitignore ignores every folder named runs/; without this file git would leave suite1/runs/ and
# suite2/runs/ (23 of the 24 baseline runs) out of a commit without a message
GITIGNORE = ("# Git keeps this whole folder: the root .gitignore ignores every folder named runs/ (run outputs), but "
             "suite1/runs/\n# and suite2/runs/ here hold 23 of the 24 baseline run folders (gate G-CL). Written by "
             "compare_closed_loop.py --freeze.\n!runs/\n")
MANIFEST_COLUMNS = ("path", "bytes", "sha256", "original_path", "original_bytes", "original_sha256", "rule")
RULE_COPY, RULE_PATHS = "byte-copy", "paths-replaced"

# run_record.json: fields that must match besides the whole results block and the top-level key set (fnmatch over the
# paths of compare_suites.Differ: keys joined by dots, [] for any list item)
RECORD_MUST = ("tier", "scenario.id", "scenario.version", "scenario.sha256", "scenario.expect", "scenario.verifies",
               "scenario.verifies[]", "reqset.id", "reqset.sha256")
RECORD_IGNORE = ("run_id", "created_utc", "scenario.path", "reqset.path", "dut.host_build.cached",
                 "dut.host_build.log_tail", "dut.host_build.record.created_utc", "dut.host_build.record.log_tail",
                 "dut.host_build.record.dll")
RECORD_ENGINE_KEYS = ("matlab_exit", "matlab_exit_forced")      # the rest of run_record.engine is result.json
# results fields listed as information only: the applicability rule text (see the module docstring; gate G-CL on
# b6c25e8 of 2026-11-11 found it as the only difference of all 24 baseline runs)
RESULTS_INFO = ("results.applicability.rule",)
RESULT_IGNORE = ("sim_wall_s", "wall_s", "harness.build_s", "harness.lock_file", "harness.evicted", "harness.status",
                 "harness.built", "harness_built", "env.captured_utc")
MAX_LISTED = 12                                                 # differences printed per run (the JSON has all)
MAX_VALUE_CHARS = 300


class UsageError(Exception):
    """A missing or unusable input: exit code 2."""


def _load_compare_suites():
    """tools/regression/compare_suites.py (the EVD comparator): its Differ, diff_checks and compare_suites."""
    spec = importlib.util.spec_from_file_location("bms_sils_compare_suites", HERE / "compare_suites.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _load_compare_suites()


# ----------------------------------------------------------------------------- reading
def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_text(path: Path) -> str:
    """UTF-8 text of a file, without newline translation (a BOM is dropped; undecodable bytes become U+FFFD)."""
    raw = Path(path).read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def _matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in patterns)


def _short(v: Any) -> Any:
    text = json.dumps(v, sort_keys=True, default=str)
    return v if len(text) <= MAX_VALUE_CHARS else text[:MAX_VALUE_CHARS] + "..."


def read_json(path: Path) -> Any:
    try:
        return json.loads(read_text(path))
    except OSError as e:
        raise UsageError(f"cannot read {path}: {e}") from None
    except ValueError as e:
        raise UsageError(f"{path} is not valid JSON: {e}") from None


# ----------------------------------------------------------------------------- placeholders
_SEP = r"(?:\\\\|/)"                       # a path separator in JSON text: an escaped backslash or a slash
_END = r"(?![A-Za-z0-9_.\-])"              # a root ends where a path component ends
_USER = r"[^\\/\"\r\n]+"                   # one path component (a user name)
GENERIC_ROOTS = (
    ("<tmp>", re.compile("(?i)[A-Z]:" + _SEP + "Users" + _SEP + _USER + "?" + _SEP + "AppData" + _SEP + "Local" + _SEP
                         + "Temp" + _END)),
    ("<home>", re.compile("(?i)[A-Z]:" + _SEP + "Users" + _SEP + _USER)),
    ("<programfiles-x86>", re.compile("(?i)[A-Z]:" + _SEP + r"Program Files \(x86\)" + _END)),
    ("<programfiles>", re.compile("(?i)[A-Z]:" + _SEP + "Program Files" + _END)),
)
EXPLICIT_ROOTS = ("<repo>", "<out>")
_HOST = re.compile(r'("host"\s*:\s*")((?:[^"\\]|\\.)+)(")')
_LEFT_DRIVE = re.compile(r"(?i)[A-Z]:(?:\\\\|/(?!/))")     # a drive path (not the "s://" of a URL)
_LEFT_USERS = re.compile(r"(?i)(?:\\\\|/)Users(?:\\\\|/)")


def root_pattern(root: str) -> "re.Pattern[str]":
    """Regular expression of an absolute folder in JSON text: either separator, any case, ending at a component."""
    text = str(root).strip()
    parts = [p for p in re.split(r"[\\/]+", text) if p]
    if not parts:
        raise ValueError(f"empty root {root!r}")
    lead = _SEP + "+" if text[:1] in ("/", "\\") else ""
    return re.compile("(?i)" + lead + _SEP.join(re.escape(p) for p in parts) + _END)


def sanitise_text(text: str, roots: Optional[dict] = None) -> str:
    """The placeholder rule of the module docstring applied to JSON text: ``roots`` maps an explicit placeholder
    (``<repo>``, ``<out>``) to an absolute folder; the generic roots and the host name follow."""
    explicit = sorted(((ph, str(r)) for ph, r in (roots or {}).items() if r), key=lambda pr: (-len(pr[1]), pr[0]))
    for ph, root in explicit:
        text = root_pattern(root).sub(lambda _m, ph=ph: ph, text)
    for ph, pat in GENERIC_ROOTS:
        text = pat.sub(lambda _m, ph=ph: ph, text)
    return _HOST.sub(lambda m: m.group(1) + "<host>" + m.group(3), text)


def residual_paths(text: str) -> list[str]:
    """Excerpts of the text around what still looks like an absolute path or a user folder."""
    out = []
    for pat in (_LEFT_DRIVE, _LEFT_USERS):
        for m in pat.finditer(text):
            out.append(text[max(0, m.start() - 24): m.end() + 40])
    return out


def _is_absolute(p: str) -> bool:
    return bool(re.match(r"^(?:[A-Za-z]:[\\/]|\\\\|/)", p or ""))


def repo_of_result(result: Any) -> Optional[str]:
    """The working tree that ran a job: the folder above engine/harness in result.json (harness.cache_dir)."""
    harness = result.get("harness") if isinstance(result, dict) else None
    cache = harness.get("cache_dir") if isinstance(harness, dict) else None
    if isinstance(cache, str):
        m = re.match(r"^(.*?)[\\/]+engine[\\/]+harness[\\/]*$", cache, re.IGNORECASE)
        if m and _is_absolute(m.group(1)):
            return m.group(1)
    return None


def _unexpected_changes(orig: Any, new: Any, roots: dict, path: str = "") -> list[str]:
    """Paths where ``new`` differs from ``orig`` other than by the placeholder rule (freeze self-check)."""
    if isinstance(orig, dict) and isinstance(new, dict):
        if list(orig) != list(new):
            return [f"{path or '(top)'}: keys differ"]
        out: list[str] = []
        for k in orig:
            out += _unexpected_changes(orig[k], new[k], roots, f"{path}.{k}" if path else str(k))
        return out
    if isinstance(orig, list) and isinstance(new, list):
        if len(orig) != len(new):
            return [f"{path}: length differs"]
        out = []
        for i, (a, b) in enumerate(zip(orig, new)):
            out += _unexpected_changes(a, b, roots, f"{path}[{i}]")
        return out
    if isinstance(orig, str) and isinstance(new, str):
        if orig == new or (path.rsplit(".", 1)[-1] == "host" and new == "<host>"):
            return []
        same = sanitise_text(json.dumps(orig, ensure_ascii=False), roots) == json.dumps(new, ensure_ascii=False)
        return [] if same else [path]
    if isinstance(orig, float) and isinstance(new, float) and math.isnan(orig) and math.isnan(new):
        return []
    return [] if type(orig) is type(new) and orig == new else [path]


# ----------------------------------------------------------------------------- the fixture
def read_manifest(fixture: Path) -> list[dict]:
    path = Path(fixture) / MANIFEST
    if not path.is_file():
        raise UsageError(f"{fixture} is not a closed-loop baseline fixture (no {MANIFEST})")
    lines = read_text(path).splitlines()
    if not lines or tuple(lines[0].split("\t")) != MANIFEST_COLUMNS:
        raise UsageError(f"{path}: the header is not {chr(9).join(MANIFEST_COLUMNS)}")
    rows = []
    for n, line in enumerate(lines[1:], start=2):
        if not line:
            continue
        cells = line.split("\t")
        if len(cells) != len(MANIFEST_COLUMNS):
            raise UsageError(f"{path} line {n}: {len(cells)} columns, expected {len(MANIFEST_COLUMNS)}")
        rows.append(dict(zip(MANIFEST_COLUMNS, cells)))
    return rows


def check_manifest(fixture: Path) -> tuple[list[dict], list[str]]:
    """(rows, problems): every listed file holds its stored size and SHA-256, a byte copy equals its original, and the
    folder holds nothing else than the listed files and README.md, .gitattributes, .gitignore and MANIFEST.tsv."""
    fixture = Path(fixture)
    rows = read_manifest(fixture)
    problems: list[str] = []
    listed = set()
    for r in rows:
        rel = r["path"]
        if rel in listed:
            problems.append(f"{rel}: listed twice")
        listed.add(rel)
        p = fixture / rel
        if not p.is_file():
            problems.append(f"{rel}: listed in {MANIFEST} but missing")
            continue
        data = p.read_bytes()
        if str(len(data)) != r["bytes"] or sha256_bytes(data) != r["sha256"]:
            problems.append(f"{rel}: size or SHA-256 differs from {MANIFEST}")
        if r["rule"] == RULE_COPY and (r["original_sha256"], r["original_bytes"]) != (r["sha256"], r["bytes"]):
            problems.append(f"{rel}: a byte copy whose original hash differs from the stored one")
        if r["rule"] not in (RULE_COPY, RULE_PATHS):
            problems.append(f"{rel}: unknown rule {r['rule']!r}")
    for p in sorted(fixture.rglob("*")):
        rel = p.relative_to(fixture).as_posix()
        if p.is_file() and rel not in listed and rel not in FIXTURE_DOCS:
            problems.append(f"{rel}: not listed in {MANIFEST}")
    return rows, problems


class Run:
    """One run folder: its group, folder (None when a suite names a run whose folder was not found, with the reason in
    ``why``), run id and scenario id."""

    def __init__(self, group: str, folder: Optional[Path], run_id: str, scenario_id: str, label: str = "",
                 why: str = ""):
        self.group, self.folder, self.run_id, self.scenario_id = group, folder, run_id, scenario_id
        self.label = label or (str(folder) if folder is not None else run_id)
        self.why = why


class Group:
    """A baseline group (suite1, suite2, runb) or a candidate (a suite, or a single run)."""

    def __init__(self, name: str, kind: str, folder: Path, suite: Optional[dict], runs: list):
        self.name, self.kind, self.folder, self.suite, self.runs = name, kind, folder, suite, runs


def _scenario_of(rec: Any) -> str:
    sc = rec.get("scenario") if isinstance(rec, dict) and isinstance(rec.get("scenario"), dict) else {}
    return str(sc.get("id") or "")


def _run_of(folder: Path, group: str, label: str = "") -> Run:
    rec = read_json(folder / "run_record.json")
    if not isinstance(rec, dict):
        raise UsageError(f"{folder / 'run_record.json'} is not a run record")
    return Run(group, folder, str(rec.get("run_id") or folder.name), _scenario_of(rec), label)


def find_run_folder(where: list, run_id: str, scenario_id: str) -> tuple[Optional[Path], str]:
    """(folder, "") for the first ``<d>/<run_id>`` of ``where`` whose run_record.json names ``scenario_id``, else
    (None, why). A folder of that run id holding another scenario (a same-day run of another tree or suite: run ids
    restart every day and in every runs folder) is never taken."""
    others = []
    for d in where:
        folder = Path(d) / run_id
        if not run_id or not (folder / "run_record.json").is_file():
            continue
        try:
            got = _scenario_of(read_json(folder / "run_record.json"))
        except UsageError as e:
            others.append(f"{folder}: {e}")
            continue
        if got == scenario_id:
            return folder, ""
        others.append(f"run folder {folder} holds {got or 'no scenario id'}")
    if not others:
        return None, "its folder was not found"
    return None, "no folder of that run id holds this scenario (" + "; ".join(others) + ")"


def load_fixture(path: Path) -> tuple[list[Group], list[dict], list[str]]:
    """(groups, MANIFEST rows, problems) of a fixture: a sub-folder with suite_result.json is a suite whose runs lie in
    <suite>/runs; a sub-folder with RUN-* folders is a group of single runs. Groups of single runs come first."""
    path = Path(path)
    rows, problems = check_manifest(path)
    groups: list[Group] = []
    for child in sorted(p for p in path.iterdir() if p.is_dir()):
        if (child / "suite_result.json").is_file():
            suite = read_json(child / "suite_result.json")
            runs = []
            for r in suite.get("results") or []:
                folder = child / "runs" / str(r.get("run_id"))
                runs.append(Run(child.name, folder, str(r.get("run_id")), str(r.get("scenario_id")),
                                folder.relative_to(path).as_posix()))
            groups.append(Group(child.name, "suite", child, suite, runs))
        else:
            runs = [_run_of(p, child.name, p.relative_to(path).as_posix())
                    for p in sorted(child.glob("RUN-*")) if (p / "run_record.json").is_file()]
            if runs:
                groups.append(Group(child.name, "runs", child, None, runs))
    groups.sort(key=lambda g: (g.kind != "runs", g.name))
    if not any(g.runs for g in groups):
        raise UsageError(f"{path}: no baseline run folders")
    return groups, rows, problems


# ----------------------------------------------------------------------------- candidates
def discover(path: Path, runs_roots: list[Path], tree_runs: Optional[Path] = None, depth: int = 0) -> list[Group]:
    """Candidate groups under ``path``: a run folder, a suite folder (its runs looked up in ``runs_roots``,
    <suite>/runs, <suite> and last ``tree_runs``), or a folder that holds such folders (three levels deep)."""
    path = Path(path)
    if (path / "run_record.json").is_file():
        run = _run_of(path, "")
        return [Group(path.name, "run", path, None, [run])]
    if (path / "suite_result.json").is_file():
        suite = read_json(path / "suite_result.json")
        if not isinstance(suite, dict) or not isinstance(suite.get("results"), list):
            raise UsageError(f"{path / 'suite_result.json'} is not a suite result")
        where = list(runs_roots) + [path / "runs", path] + ([tree_runs] if tree_runs else [])
        runs = []
        for r in suite["results"]:
            rid, sid = str(r.get("run_id") or ""), str(r.get("scenario_id") or "")
            found, why = find_run_folder(where, rid, sid)
            runs.append(Run("", found, rid, sid, str(found) if found else rid, why))
        return [Group(path.name, "suite", path, suite, runs)]
    if path.is_dir() and depth < 3:
        out: list[Group] = []
        for child in sorted(p for p in path.iterdir() if p.is_dir()):
            out += discover(child, runs_roots, tree_runs, depth + 1)
        return out
    return []


def match_runs(groups: list[Group], cands: list[Group], require_all: bool) -> SimpleNamespace:
    """Pairs (baseline run, candidate run), suite pairs, missing baseline runs, candidate runs without a baseline and
    candidate suites that match no baseline suite (see the module docstring)."""
    pairs: list[tuple[Run, Run]] = []
    suites: list[tuple[Group, Group]] = []
    missing: list[dict] = []
    no_baseline: list[dict] = []
    unmatched: list[str] = []
    taken: set = set()
    order = [r for g in groups for r in g.runs]
    base_suites = [g for g in groups if g.kind == "suite"]
    singles: list[Run] = [r for c in cands if c.kind == "run" for r in c.runs]
    for c in (c for c in cands if c.kind == "suite"):
        ids = Counter(r.scenario_id for r in c.runs)
        scored = sorted(((sum(1 for r in g.runs if ids[r.scenario_id]), g) for g in base_suites),
                        key=lambda sg: -sg[0])
        if not scored or scored[0][0] == 0:
            unmatched.append(str(c.folder))
            continue
        base = scored[0][1]
        suites.append((base, c))
        pool: dict[str, list[Run]] = {}
        for r in c.runs:
            pool.setdefault(r.scenario_id, []).append(r)
        for br in base.runs:
            taken.add(id(br))
            if not pool.get(br.scenario_id):
                missing.append({"group": br.group, "scenario_id": br.scenario_id, "baseline": br.label,
                                "why": f"the candidate suite {c.folder} has no run of this scenario"})
                continue
            cr = pool[br.scenario_id].pop(0)
            if cr.folder is None:
                missing.append({"group": br.group, "scenario_id": br.scenario_id, "baseline": br.label,
                                "why": f"the candidate suite {c.folder} names {cr.run_id}, "
                                       f"but {cr.why or 'its folder was not found'}"})
                continue
            pairs.append((br, cr))
        singles += [r for rest in pool.values() for r in rest if r.folder is not None]
    for cr in singles:
        options = [r for r in order if r.scenario_id == cr.scenario_id]
        if not options:
            no_baseline.append({"scenario_id": cr.scenario_id, "candidate": cr.label})
            continue
        br = next((r for r in options if id(r) not in taken), options[0])
        taken.add(id(br))
        pairs.append((br, cr))
    if require_all:
        for br in order:
            if id(br) not in taken:
                missing.append({"group": br.group, "scenario_id": br.scenario_id, "baseline": br.label,
                                "why": "no candidate run (--all)"})
    rank = {id(r): i for i, r in enumerate(order)}
    pairs.sort(key=lambda p: rank[id(p[0])])
    return SimpleNamespace(pairs=pairs, suites=suites, missing=missing, no_baseline=no_baseline, unmatched=unmatched)


# ----------------------------------------------------------------------------- comparing one run
def _read_csv_columns(path: Path) -> tuple[list[str], dict]:
    with open(path, newline="", encoding="utf-8", errors="replace") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        return [], {}
    head, body = rows[0], rows[1:]
    cols = {}
    for i, h in enumerate(head):
        vals = []
        for r in body:
            try:
                vals.append(float(r[i]) if i < len(r) else math.nan)
            except ValueError:
                vals.append(math.nan)
        cols[h] = vals
    return head, cols


def _line_ending(data: bytes) -> str:
    return "crlf" if b"\r\n" in data else ("lf" if b"\n" in data else "none")


def csv_difference(base: Path, cand: Path) -> dict:
    """Per differing column: the largest absolute difference and the first differing data row (1 = the first row after
    the header), on the baseline's time grid (linear interpolation of the candidate) when the time columns differ."""
    hb, b = _read_csv_columns(base)
    hc, c = _read_csv_columns(cand)
    out: dict = {"rows": {"baseline": len(b[hb[0]]) if hb else 0, "candidate": len(c[hc[0]]) if hc else 0},
                 "line_endings": {"baseline": _line_ending(Path(base).read_bytes()),
                                  "candidate": _line_ending(Path(cand).read_bytes())}}
    if hb != hc:
        out["columns"] = {"baseline": hb, "candidate": hc}
    same_grid = b.get("t") == c.get("t")
    out["same_time_grid"] = same_grid
    cols: dict = {}
    for col in hb:
        if col == "t" or col not in c:
            continue
        xb = b[col]
        if same_grid:
            xc = c[col]
        elif "t" in b and "t" in c and c["t"]:
            try:
                import numpy as np
                xc = [float(v) for v in np.interp(b["t"], c["t"], c[col])]
            except Exception as e:  # noqa: BLE001 - a summary, never a traceback
                cols[col] = f"cannot interpolate: {e}"
                continue
        else:
            cols[col] = "no time column to align on"
            continue
        worst, first = 0.0, None
        for k, (x, y) in enumerate(zip(xb, xc)):
            if math.isnan(x) and math.isnan(y):
                continue
            d = abs(x - y) if not (math.isnan(x) or math.isnan(y)) else math.inf
            if d > 0 and first is None:
                first = k + 1
            worst = max(worst, d)
        if first is not None or len(xb) != len(xc):
            cols[col] = {"max_abs_diff": worst, "first_differing_row": first}
    out["differing_columns"] = cols
    if not cols and hb == hc and out["rows"]["baseline"] == out["rows"]["candidate"] and same_grid:
        out["note"] = "the values are equal; the bytes differ (number format or line endings)"
    return out


def _json_difference(base: Path, cand: Path) -> dict:
    try:
        a, b = json.loads(read_text(base)), json.loads(read_text(cand))
    except ValueError as e:
        return {"note": f"not comparable as JSON: {e}"}
    diffs = cs.Differ((), ()).diff(a, b, "")
    out: dict = {"differences": diffs[:50]}
    if not diffs:
        out["note"] = "the values are equal; the bytes differ (formatting or line endings)"
    return out


def results_difference(rb: Any, rc: Any, prefix: str = "results") -> list[dict]:
    """Every key of two results blocks; the checks check by check (compare_suites.diff_checks)."""
    differ = cs.Differ((), ())
    if not (isinstance(rb, dict) and isinstance(rc, dict)):
        return differ.diff(rb, rc, prefix)
    out: list[dict] = []
    for field in list(rb) + [f for f in rc if f not in rb]:
        sub = f"{prefix}.{field}"
        if field not in rb or field not in rc:
            side = "base" if field in rb else "new"
            out.append({"path": sub, "kind": f"key_only_in_{side}", "value": _short(rb.get(field, rc.get(field)))})
        elif field == "checks":
            out += cs.diff_checks(rb[field], rc[field], sub, differ)
        else:
            out += differ.diff(rb[field], rc[field], sub)
    return out


def record_difference(base: dict, cand: dict) -> tuple[list[dict], list[dict]]:
    """(must, info) differences of two run records (both already through the placeholder rule)."""
    differ = cs.Differ(RECORD_IGNORE, ())
    must: list[dict] = []
    info: list[dict] = []
    for k in list(base) + [k for k in cand if k not in base]:
        if k in ("results", "engine") or _matches(k, RECORD_IGNORE):
            continue
        if k not in base or k not in cand:
            side = "base" if k in base else "new"
            must.append({"path": k, "kind": f"key_only_in_{side}", "value": _short(base.get(k, cand.get(k)))})
            continue
        for d in differ.diff(base[k], cand[k], k):
            (must if _matches(d["path"], RECORD_MUST) else info).append(d)
    for d in results_difference(base.get("results"), cand.get("results")):
        (info if _matches(d["path"], RESULTS_INFO) else must).append(d)
    eb = base.get("engine") if isinstance(base.get("engine"), dict) else {}
    ec = cand.get("engine") if isinstance(cand.get("engine"), dict) else {}
    for k in RECORD_ENGINE_KEYS:
        info += differ.diff(eb.get(k), ec.get(k), f"engine.{k}")
    return must, info


def pack_identity(result: Any) -> dict:
    """The pack that produced a run: the plant port's plugin block when result.json has one (from step S3), else the
    built-in pack library of today's harness."""
    result = result if isinstance(result, dict) else {}
    plant = result.get("plant") if isinstance(result.get("plant"), dict) else {}
    plugin = plant.get("plugin") if isinstance(plant.get("plugin"), dict) else None
    if plugin:
        return {"plugin": plugin.get("id"), "version": plugin.get("version"), "source": plugin.get("source"),
                "tree_sha256": plugin.get("tree_sha256"), "structural_sha256": plant.get("structural_sha256"),
                "library": result.get("pack_library")}
    return {"plugin": None, "source": "built-in", "library": result.get("pack_library")}


def compare_run(base: Run, cand: Run, *, repo_root: Path) -> dict:
    """The comparison of one candidate run folder with its baseline run folder (see the module docstring)."""
    bdir, cdir = Path(base.folder), Path(cand.folder)
    out: dict = {"scenario_id": base.scenario_id, "group": base.group, "baseline": base.label,
                 "baseline_run_id": base.run_id, "candidate": str(cdir), "candidate_run_id": cand.run_id,
                 "files": {}, "mismatches": [], "info": []}
    for name in RUN_FILES:
        if not (cdir / name).is_file():
            out["mismatches"].append({"what": name, "kind": "missing in the candidate folder"})
    for name in BYTE_FILES:
        if not (cdir / name).is_file():
            continue
        db, dc = (bdir / name).read_bytes(), (cdir / name).read_bytes()
        hb, hc = sha256_bytes(db), sha256_bytes(dc)
        out["files"][name] = {"identical": hb == hc, "baseline_sha256": hb, "candidate_sha256": hc}
        if hb != hc:
            explain = csv_difference if name.endswith(".csv") else _json_difference
            detail = explain(bdir / name, cdir / name)
            out["mismatches"].append({"what": name, "kind": "bytes differ", "detail": detail})
    res_b = read_json(bdir / "result.json")
    res_c: Any = {}
    roots = {"<repo>": str(repo_root)}
    if (cdir / "result.json").is_file():
        text = read_text(cdir / "result.json")
        try:
            roots = {"<repo>": repo_of_result(json.loads(text)) or str(repo_root)}
            res_c = json.loads(sanitise_text(text, roots))
        except ValueError as e:
            out["mismatches"].append({"what": "result.json", "kind": f"not valid JSON: {e}"})
        else:
            for d in cs.Differ(RESULT_IGNORE, ()).diff(res_b, res_c, ""):
                out["info"].append({"what": "result.json", **d})
    if (cdir / "run_record.json").is_file():
        try:
            rec_c = json.loads(sanitise_text(read_text(cdir / "run_record.json"), roots))
        except ValueError as e:
            out["mismatches"].append({"what": "run_record.json", "kind": f"not valid JSON: {e}"})
        else:
            must, info = record_difference(read_json(bdir / "run_record.json"), rec_c)
            out["mismatches"] += [{"what": "run_record.json", **d} for d in must]
            out["info"] += [{"what": "run_record.json", **d} for d in info]
    out["pack"] = {"baseline": pack_identity(res_b), "candidate": pack_identity(res_c)}
    out["match"] = not out["mismatches"]
    return out


def compare_suite(base: Group, cand: Group) -> dict:
    """compare_suites.py on the two suite_result.json (counts, traceability, every check of every result)."""
    rep = cs.compare_suites(base.suite, cand.suite)
    return {"group": base.name, "candidate": str(cand.folder), "identical": rep["identical"],
            "counts": {"baseline": base.suite.get("counts"), "candidate": cand.suite.get("counts")},
            "traceability_same": base.suite.get("traceability") == cand.suite.get("traceability"),
            "report": {k: rep[k] for k in ("counts", "only_in_base", "only_in_new", "results", "top_level")}}


# ----------------------------------------------------------------------------- re-judging
def judge_api(repo_root: Path) -> SimpleNamespace:
    """The judging functions of bms_core: the one importable from PYTHONPATH, else the one of ``repo_root``."""
    try:
        import bms_core  # noqa: F401
    except ImportError:
        sys.path.insert(0, str(repo_root))
    try:
        import bms_core
        from bms_core.evidence.trace import traceability_matrix
        from bms_core.requirements import load_requirement_set
        from bms_core.scenarios import ScenarioSpec
        from bms_core.tier_b import judge_tier_b_full
    except ImportError as e:
        raise UsageError(f"--rejudge needs bms_core (a working tree, -P, PYTHONPATH=<tree>): {e}") from None
    return SimpleNamespace(load_requirement_set=load_requirement_set, ScenarioSpec=ScenarioSpec,
                           judge_tier_b_full=judge_tier_b_full, traceability_matrix=traceability_matrix,
                           location=str(Path(bms_core.__file__).resolve().parent), sets={})


def _plain(obj: Any) -> Any:
    """A value as a run record stores it (json.dumps with default=str, read back)."""
    return json.loads(json.dumps(obj, default=str))


def rejudge(api: SimpleNamespace, folder: Path, base_dir: Path) -> dict:
    """Judge a run folder again and compare verdict, checks and plant envelope with its own run_record.json; relative
    paths of the run record (the requirement set) are read in ``base_dir``."""
    rec = read_json(Path(folder) / "run_record.json")
    sc = rec.get("scenario") or {}
    rq = rec.get("reqset") or {}
    rel = str(rq.get("path") or "").replace("<repo>", str(base_dir)).replace("\\", "/")
    rs_path = Path(rel) if _is_absolute(rel) else Path(base_dir) / rel
    out: dict = {"folder": str(folder), "scenario_id": sc.get("id"), "requirement_set": str(rs_path)}
    try:
        key = str(rs_path.resolve())
        if key not in api.sets:
            api.sets[key] = api.load_requirement_set(rs_path)
        rs = api.sets[key]
        spec = api.ScenarioSpec(id=sc["id"], tier="B", verifies=list(sc["verifies"]), expect=sc["expect"])
        verdict, checks, env = api.judge_tier_b_full(spec, rs, Path(folder))
    except Exception as e:  # noqa: BLE001 - reported as a difference, never a traceback
        out.update({"same_as_recorded": False, "error": f"{type(e).__name__}: {e}"})
        return out
    res = rec.get("results") or {}
    recorded = {"verdict": res.get("verdict"), "checks": res.get("checks"), "plant_envelope": res.get("plant_envelope")}
    again = {"verdict": verdict, "checks": _plain([c.to_dict() for c in checks]), "plant_envelope": _plain(env)}
    diffs = results_difference(recorded, again)
    out.update({"same_as_recorded": not diffs, "verdict": verdict, "recorded_verdict": res.get("verdict"),
                "reqset_sha256_same": getattr(rs, "sha256", None) == rq.get("sha256"), "differences": diffs[:50],
                "checks": again["checks"]})
    return out


def rejudge_fixture(api: SimpleNamespace, groups: list[Group], repo_root: Path) -> dict:
    """Every fixture run judged again; for a suite whose runs all judge as recorded, its traceability and counts."""
    runs, suites = [], []
    for g in groups:
        judged = []
        for r in g.runs:
            rj = rejudge(api, Path(r.folder), repo_root)
            judged.append((r, rj))
            runs.append({"group": g.name, "baseline": r.label, "scenario_id": r.scenario_id,
                         **{k: v for k, v in rj.items() if k != "checks"}})
        if g.kind == "suite" and all(rj.get("same_as_recorded") for _, rj in judged):
            entries = {str(e.get("run_id")): e for e in g.suite.get("results") or []}
            rows = [{"scenario_id": r.scenario_id, "verifies": entries.get(r.run_id, {}).get("verifies"),
                     "checks": rj["checks"], "verdict": rj["verdict"]} for r, rj in judged]
            trace = _plain(api.traceability_matrix(rows))
            counts = dict(Counter(rj["verdict"] for _, rj in judged))
            suites.append({"group": g.name, "traceability_same": trace == g.suite.get("traceability"),
                           "counts_same": counts == g.suite.get("counts"), "counts": counts})
        elif g.kind == "suite":
            suites.append({"group": g.name, "traceability_same": None, "counts_same": None,
                           "note": "not checked: a run of the suite re-judged differently"})
    return {"runs": runs, "suites": suites}


# ----------------------------------------------------------------------------- the comparison
def run_comparison(*, fixture: Path, candidates: list[str], runs_roots: list[str], require_all: bool,
                   do_rejudge: bool, repo_root: Path) -> dict:
    fixture, repo_root = Path(fixture), Path(repo_root)
    groups, rows, problems = load_fixture(fixture)
    if problems:
        raise UsageError(f"the fixture {fixture} differs from its {MANIFEST}: " + "; ".join(problems[:10]))
    rep: dict = {"schema": SCHEMA, "fixture": {"path": str(fixture), "files_listed": len(rows),
                                                "groups": {g.name: [r.run_id for r in g.runs] for g in groups}},
                 "candidates": [], "runs": [], "suites": [], "missing": [], "no_baseline": [],
                 "unmatched_suites": [], "rejudge": None}
    if require_all and not candidates:
        raise UsageError("--all needs at least one --candidate")
    cands: list[Group] = []
    for c in candidates:
        p = Path(c)
        if not p.exists():
            raise UsageError(f"candidate {c} does not exist")
        found = discover(p, [Path(r) for r in runs_roots], repo_root / "runs")
        if not found:
            raise UsageError(f"no run folder or suite folder at or below {c}")
        cands += found
    rep["candidates"] = [{"path": str(c.folder), "kind": c.kind, "runs": len(c.runs)} for c in cands]
    m = match_runs(groups, cands, require_all)
    rep["missing"], rep["no_baseline"], rep["unmatched_suites"] = m.missing, m.no_baseline, m.unmatched
    rep["suites"] = [compare_suite(b, c) for b, c in m.suites]
    rep["runs"] = [compare_run(b, c, repo_root=repo_root) for b, c in m.pairs]
    if do_rejudge:
        api = judge_api(repo_root)
        rj = {"bms_core": api.location, **rejudge_fixture(api, groups, repo_root), "candidates": []}
        done: dict = {}
        for entry, (_, cr) in zip(rep["runs"], m.pairs):
            key = str(Path(cr.folder).resolve())
            if key not in done:
                done[key] = rejudge(api, Path(cr.folder), repo_root)
            entry["rejudge"] = {k: v for k, v in done[key].items() if k != "checks"}
            rj["candidates"].append({"candidate": entry["candidate"],
                                     "same_as_recorded": done[key]["same_as_recorded"]})
        rep["rejudge"] = rj
    rep["summary"] = _summary(rep)
    rep["exit_code"] = _exit_code(rep)
    return rep


def _summary(rep: dict) -> dict:
    rj = rep.get("rejudge")
    if rj:
        rejudge_differences = (sum(1 for r in rj["runs"] if not r.get("same_as_recorded"))
                               + sum(1 for s in rj["suites"]
                                     if s.get("traceability_same") is False or s.get("counts_same") is False)
                               + sum(1 for r in rj["candidates"] if not r["same_as_recorded"]))
    else:
        rejudge_differences = None
    return {"runs_compared": len(rep["runs"]), "runs_matching": sum(1 for r in rep["runs"] if r["match"]),
            "runs_differing": sum(1 for r in rep["runs"] if not r["match"]), "missing": len(rep["missing"]),
            "no_baseline": len(rep["no_baseline"]), "unmatched_suites": len(rep["unmatched_suites"]),
            "suites_differing": sum(1 for s in rep["suites"] if not s["identical"]),
            "info_differences": sum(len(r["info"]) for r in rep["runs"]),
            "rejudge_differences": rejudge_differences}


def _exit_code(rep: dict) -> int:
    s = rep["summary"]
    if s["no_baseline"] or s["unmatched_suites"]:
        return EXIT_USAGE
    bad = s["runs_differing"] or s["missing"] or s["suites_differing"] or (s["rejudge_differences"] or 0)
    return EXIT_MISMATCH if bad else EXIT_MATCH


# ----------------------------------------------------------------------------- printing
def _value(v: Any) -> str:
    text = json.dumps(v, ensure_ascii=True, default=str)
    return text if len(text) <= 60 else text[:57] + "..."


def _pack_text(p: dict) -> str:
    if p.get("plugin"):
        return f"plugin {p['plugin']} {p.get('version')} ({p.get('source')}), library {p.get('library')}"
    return f"built-in library {p.get('library')}"


def _describe(m: dict) -> str:
    what = m.get("what", "")
    if m.get("kind") == "bytes differ":
        d = m.get("detail") or {}
        cols = d.get("differing_columns")
        if isinstance(cols, dict) and cols:
            parts = []
            for col, v in list(cols.items())[:3]:
                parts.append(f"{col}: max |diff| {v['max_abs_diff']:.6g} from row {v['first_differing_row']}"
                             if isinstance(v, dict) else f"{col}: {v}")
            more = f" (+{len(cols) - 3} columns)" if len(cols) > 3 else ""
            return f"{what}: bytes differ; " + "; ".join(parts) + more
        if d.get("differences"):
            return f"{what}: bytes differ; " + ", ".join(x["path"] or "(top)" for x in d["differences"][:4])
        return f"{what}: bytes differ" + (f"; {d['note']}" if d.get("note") else "")
    path = m.get("path")
    if path is None:
        return f"{what}: {m.get('kind')}"
    check = f" ({m['check']})" if m.get("check") else ""
    if m.get("kind") == "value":
        return f"{what} {path}{check}: {_value(m.get('base'))} -> {_value(m.get('new'))}"
    return f"{what} {path}{check}: {m.get('kind')}"


def print_report(rep: dict) -> None:
    fx = rep["fixture"]
    groups = ", ".join(f"{g} ({len(r)})" for g, r in fx["groups"].items())
    print(f"compare_closed_loop: fixture {fx['path']}: {groups}; {fx['files_listed']} files hold their MANIFEST hashes")
    for r in rep["runs"]:
        tag = "MATCH   " if r["match"] else "MISMATCH"
        print(f"{tag} {r['group']:6s} {r['scenario_id']:30s} {r['baseline_run_id']} <- {r['candidate']}"
              f"   info {len(r['info'])}")
        for mm in r["mismatches"][:MAX_LISTED]:
            print(f"    - {_describe(mm)}")
        if len(r["mismatches"]) > MAX_LISTED:
            print(f"    - ... {len(r['mismatches']) - MAX_LISTED} more (see --json)")
        if r["info"]:
            shown = ", ".join(f"{i['what']} {i['path'] or '(top)'}" for i in r["info"][:4])
            print(f"    info (listed only): {shown}" + (f" (+{len(r['info']) - 4})" if len(r["info"]) > 4 else ""))
        if r["pack"]["baseline"] != r["pack"]["candidate"]:
            print(f"    pack: baseline {_pack_text(r['pack']['baseline'])}, candidate {_pack_text(r['pack']['candidate'])}")
        rj = r.get("rejudge")
        if rj and not rj["same_as_recorded"]:
            print(f"    - re-judge differs from the candidate's own run_record.json: {rj.get('error') or ''}"
                  + ", ".join(d["path"] for d in rj.get("differences", [])[:4]))
    for x in rep["missing"]:
        print(f"MISSING  {x['group']:6s} {x['scenario_id']:30s} {x['baseline']}: {x['why']}")
    for x in rep["no_baseline"]:
        print(f"NO BASELINE {x['scenario_id']} ({x['candidate']})")
    for x in rep["unmatched_suites"]:
        print(f"NO BASELINE SUITE {x}: it shares no scenario with suite1 or suite2")
    for s in rep["suites"]:
        state = "same counts, traceability and checks" if s["identical"] else "DIFFERENT (see --json: suites)"
        print(f"suite {s['group']} <- {s['candidate']}: suite_result.json {state}")
    rj = rep.get("rejudge")
    if rj:
        n_ok = sum(1 for r in rj["runs"] if r.get("same_as_recorded"))
        print(f"re-judge with {rj['bms_core']}: fixture {n_ok} of {len(rj['runs'])} runs as recorded")
        for r in rj["runs"]:
            if not r.get("same_as_recorded"):
                print(f"    - {r['baseline']} {r['scenario_id']}: {r.get('error') or ''}"
                      + ", ".join(d["path"] for d in r.get("differences", [])[:4]))
        for s in rj["suites"]:
            word = {True: "as recorded", False: "DIFFERENT", None: "not checked"}
            print(f"    suite {s['group']}: traceability {word[s['traceability_same']]}, "
                  f"counts {word[s['counts_same']]}")
        if rj["candidates"]:
            n_c = sum(1 for r in rj["candidates"] if r["same_as_recorded"])
            print(f"    candidates: {n_c} of {len(rj['candidates'])} as recorded in their own run_record.json")
    s = rep["summary"]
    if not rep["candidates"] and not rj:
        print(f"no --candidate and no --rejudge: only the fixture was checked -> exit {rep['exit_code']}")
        return
    print(f"{s['runs_matching']} of {s['runs_compared']} compared runs match; {s['missing']} missing; "
          f"{s['no_baseline']} without a baseline; suites differing {s['suites_differing']}"
          + (f"; re-judge differences {s['rejudge_differences']}" if s["rejudge_differences"] is not None else "")
          + f" -> exit {rep['exit_code']}")


# ----------------------------------------------------------------------------- freezing a baseline
def _read_files_tsv(path: Path) -> dict:
    """path -> (bytes, sha256) of a manifest_files.tsv (header: path, bytes, sha256)."""
    lines = read_text(path).splitlines()
    out = {}
    for line in lines[1:]:
        cells = line.split("\t")
        if len(cells) >= 3:
            out[cells[0]] = (cells[1], cells[2])
    return out


def freeze(baseline: Path, out: Path, *, roots: Optional[dict] = None) -> dict:
    """Build a fixture in ``out`` from a baseline folder (see the module docstring). Returns a summary."""
    baseline, out = Path(baseline), Path(out)
    man = read_json(baseline / "manifest.json")
    originals = _read_files_tsv(baseline / "manifest_files.tsv")
    roots = {"<repo>": man.get("worktree"), "<out>": man.get("baseline_folder"), **(roots or {})}
    if not roots.get("<repo>"):
        raise UsageError("the repository root of the baseline is unknown: give --root repo=PATH")
    if out.exists() and any(p.is_file() and p.name != "README.md" for p in out.rglob("*")):
        raise UsageError(f"{out} already holds files: freeze into a new or empty folder (README.md may be there)")
    cl = man.get("closed_loop") or {}
    plan: list[tuple[str, str, str]] = [(f"scenarios_extra/{p.name}", f"scenarios/{p.name}", RULE_COPY)
                                        for p in sorted((baseline / "scenarios_extra").glob("*.yaml"))]
    run_folders = []
    for s in cl.get("suites") or []:
        src = (s.get("suite_result") or {}).get("path")
        if src:
            plan.append((src, src.split("/", 1)[1], RULE_COPY))
        run_folders += [r["folder"] for r in s.get("runs") or []]
    run_folders += [r["folder"] for r in (cl.get("run_b") or {}).get("runs") or []]
    for folder in run_folders:
        for name in RUN_FILES:
            plan.append((f"{folder}/{name}", f"{folder.split('/', 1)[1]}/{name}",
                         RULE_PATHS if name in JSON_FILES else RULE_COPY))
    rows = []
    for src_rel, dst_rel, rule in plan:
        if not (baseline / src_rel).is_file():
            raise UsageError(f"{src_rel}: missing in the baseline folder {baseline}")
        data = (baseline / src_rel).read_bytes()
        sha = sha256_bytes(data)
        if originals.get(src_rel) != (str(len(data)), sha):
            raise UsageError(f"{src_rel}: its bytes differ from the baseline's manifest_files.tsv")
        stored = data
        if rule == RULE_PATHS:
            try:
                text = data.decode("utf-8")
                new = sanitise_text(text, roots)
                before, after = json.loads(text), json.loads(new)
            except ValueError as e:              # not UTF-8, or not JSON before or after the rule
                raise UsageError(f"{src_rel}: {type(e).__name__}: {e}") from None
            left = residual_paths(new)
            if left:
                raise UsageError(f"{src_rel}: an absolute path is left after the placeholder rule: {left[:3]}")
            changes = _unexpected_changes(before, after, roots)
            if changes:
                raise UsageError(f"{src_rel}: the placeholder rule changed more than path roots: {changes[:5]}")
            stored = new.encode("utf-8")
        dst = out / dst_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(stored)
        rows.append((dst_rel, str(len(stored)), sha256_bytes(stored), src_rel, str(len(data)), sha, rule))
    (out / ".gitattributes").write_bytes(GITATTRIBUTES.encode("ascii"))
    (out / ".gitignore").write_bytes(GITIGNORE.encode("ascii"))
    rows.sort()
    body = "\t".join(MANIFEST_COLUMNS) + "\n" + "".join("\t".join(r) + "\n" for r in rows)
    (out / MANIFEST).write_bytes(body.encode("utf-8"))
    total = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    return {"files": len(rows), "byte_copies": sum(1 for r in rows if r[6] == RULE_COPY),
            "paths_replaced": sum(1 for r in rows if r[6] == RULE_PATHS), "bytes_total": total,
            "commit": (man.get("environment") or {}).get("commit")}


# ----------------------------------------------------------------------------- CLI
def _parse_roots(items: Iterable[str]) -> dict:
    out = {}
    for item in items:
        name, sep, value = item.partition("=")
        ph = f"<{name.strip().strip('<>')}>"
        if not sep or ph not in EXPLICIT_ROOTS or not value.strip():
            raise UsageError(f"--root {item!r}: use repo=PATH or out=PATH")
        out[ph] = value.strip()
    return out


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="compare_closed_loop", description=__doc__.split("\n\n")[0],
                                 epilog="See the module docstring (tools/regression/compare_closed_loop.py) for the "
                                        "rules; exit 0 match, 1 mismatch, 2 usage error.")
    ap.add_argument("--candidate", action="append", default=[], metavar="PATH",
                    help="a run folder, a suite folder or a folder of them (repeatable)")
    ap.add_argument("--fixture", default=str(DEFAULT_FIXTURE), help="the baseline fixture (default: %(default)s)")
    ap.add_argument("--runs-root", action="append", default=[], metavar="DIR",
                    help="where the run folders of a candidate suite live (repeatable; <tree>/runs is always tried)")
    ap.add_argument("--all", action="store_true", help="every baseline run must have a candidate run")
    ap.add_argument("--rejudge", action="store_true", help="re-judge the fixture runs and the candidate runs")
    ap.add_argument("--repo-root", default=str(REPO), help="the working tree for relative paths (default: %(default)s)")
    ap.add_argument("--json", metavar="OUT", help="write the comparison report (JSON)")
    ap.add_argument("--freeze", metavar="BASELINE", help="build a fixture from a recorded baseline folder")
    ap.add_argument("--out", metavar="DIR", help="with --freeze: the new fixture folder")
    ap.add_argument("--root", action="append", default=[], metavar="NAME=PATH",
                    help="with --freeze: repo=PATH or out=PATH (default: from the baseline's manifest.json)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return EXIT_USAGE if e.code else EXIT_MATCH
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    try:
        if args.freeze:
            if not args.out or args.candidate or args.rejudge or args.all:
                raise UsageError("--freeze takes --out (and --root) only")
            summary = freeze(Path(args.freeze), Path(args.out), roots=_parse_roots(args.root))
            print(f"froze {summary['files']} files ({summary['byte_copies']} byte copies, {summary['paths_replaced']} "
                  f"with placeholders) of commit {summary['commit']} into {args.out}: {summary['bytes_total']} bytes")
            return EXIT_MATCH
        if args.out or args.root:
            raise UsageError("--out and --root belong to --freeze")
        rep = run_comparison(fixture=Path(args.fixture), candidates=args.candidate, runs_roots=args.runs_root,
                             require_all=args.all, do_rejudge=args.rejudge, repo_root=Path(args.repo_root))
    except (UsageError, cs.UsageError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return EXIT_USAGE
    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rep, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    print_report(rep)
    if args.json:
        print(f"  -> {args.json}")
    return rep["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
