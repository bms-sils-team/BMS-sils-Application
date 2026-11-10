"""Regression comparator: are two suite results (or two sets of run records) the same evidence?

Compares, result by result, a base and a new suite_result.json (Tier A or Tier B) or, with ``--runs``, two folders of
run records (``run_record.json``). Results are matched by the evidence key (requirement set id, scenario id, scenario
sha256), never by position, because generated scenario ids repeat across requirement sets (design SR-14).

What counts as a difference:

* a result present on one side only;
* for a matched result: the verdict, the reason codes, and every field of every check (checks are matched by
  (check id, requirement id, occurrence); a check present on one side only and a changed check order are reported);
* every other field of a matched result, and the suite-level fields (counts, traceability, applicability, the DUT
  sha256 and check, the requirement-set sha256, ...); in ``--runs`` mode the whole ``results`` block of the run record;
* a key present on one side only, at any level that is compared (in ``--runs`` mode also the top level of the run
  record, so a block such as ``settings`` that appears on one side only shows), unless its path matches an
  ``--allow-key`` pattern (reported as allowed, not as a difference).

What is ignored (never a difference): ``created_utc`` at any level, ``applicability.rule`` (the rule text the
applicability guard writes into every record), the paths of the DUT (``dut_dll``, ``dut_check.dll``,
``dut_check.loaded_path``, ``dut_check.build_record_path``) and the embedded build record (``dut_check.build_record``:
paths and build time; ``dut_check.build_record_status`` and ``dut_dll_sha256`` stay compared), the ``run_id`` of a
suite result (a Tier B rerun gets new run folders), and in ``--runs`` mode every value outside ``results`` (engine
timing, host, paths), plus whatever ``--ignore`` adds. Patterns are fnmatch patterns over paths such as
``results[].checks[].reason`` (``[]`` stands for any list index; dots separate keys).

Usage::

    python tools/regression/compare_suites.py BASE NEW [--runs] [--out diff.json] [--allow-key PATTERN ...]
                                              [--ignore PATTERN ...]

BASE / NEW: a suite_result.json, or a folder holding one; with ``--runs`` a run folder (``run_record.json``) or a
folder of run folders. Exit code: 0 identical, 1 different, 2 usage error.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Optional

SCHEMA = "bms-sils/compare-suites/1"
EXIT_IDENTICAL, EXIT_DIFFERENT, EXIT_USAGE = 0, 1, 2

# paths never compared (fnmatch over the normalised path; see the module docstring)
SUITE_IGNORE = ("created_utc", "*.created_utc", "applicability.rule", "*.applicability.rule", "dut_dll",
                "dut_check.dll", "dut_check.loaded_path", "dut_check.build_record_path", "dut_check.build_record",
                "results[].run_id")
RUNS_IGNORE = ("created_utc", "*.created_utc", "*.applicability.rule")
MAX_VALUE_CHARS = 300


class UsageError(Exception):
    """A missing or unreadable input: exit code 2."""


# ----------------------------------------------------------------------------- loading
def _read_json(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as e:
        raise UsageError(f"cannot read {path}: {e}") from None
    except ValueError as e:
        raise UsageError(f"{path} is not valid JSON: {e}") from None


def load_suite(path) -> tuple[Path, dict]:
    """(file, suite dict) of a suite_result.json or of a folder that holds one."""
    p = Path(path)
    if p.is_dir():
        p = p / "suite_result.json"
    if not p.is_file():
        raise UsageError(f"no suite result at {path}")
    d = _read_json(p)
    if not isinstance(d, dict) or not isinstance(d.get("results"), list):
        raise UsageError(f"{p} is not a suite result (no 'results' list)")
    return p, d


def load_runs(path) -> tuple[Path, list[dict]]:
    """(folder, run records) of a run folder or a folder of run folders, in path order."""
    p = Path(path)
    if p.is_file() and p.name == "run_record.json":
        files = [p]
    elif (p / "run_record.json").is_file():
        files = [p / "run_record.json"]
    elif p.is_dir():
        files = sorted(p.glob("*/run_record.json"))
    else:
        files = []
    if not files:
        raise UsageError(f"no run_record.json at {path} or in its sub-folders")
    recs = []
    for f in files:
        d = _read_json(f)
        if not isinstance(d, dict) or not isinstance(d.get("results"), dict):
            raise UsageError(f"{f} is not a run record (no 'results' block)")
        d = dict(d)
        d["__file__"] = str(f)
        recs.append(d)
    return p, recs


# ----------------------------------------------------------------------------- keys
def suite_items(suite: dict) -> dict:
    """{evidence key: result} of a suite; the key is (reqset id, scenario id, scenario sha256, occurrence)."""
    rid = str(suite.get("reqset_id", ""))
    out: dict = {}
    seen: Counter = Counter()
    for r in suite["results"]:
        if not isinstance(r, dict):
            raise UsageError("a suite result entry is not an object")
        base = (rid, str(r.get("scenario_id", "")), str(r.get("scenario_sha256", "")))
        out[base + (seen[base],)] = r
        seen[base] += 1
    return out


def run_items(recs: Iterable[dict]) -> dict:
    """{evidence key: run record} of run records; the key is (reqset id, scenario id, scenario sha256, occurrence)."""
    out: dict = {}
    seen: Counter = Counter()
    for d in recs:
        sc = d.get("scenario") if isinstance(d.get("scenario"), dict) else {}
        rq = d.get("reqset") if isinstance(d.get("reqset"), dict) else {}
        base = (str(rq.get("id", "")), str(sc.get("id", "")), str(sc.get("sha256", "")))
        out[base + (seen[base],)] = d
        seen[base] += 1
    return out


def key_text(key: tuple) -> str:
    rid, sid, sha, n = key
    return f"{rid} / {sid} / {sha[:12] or '-'}" + (f" (#{n + 1})" if n else "")


# ----------------------------------------------------------------------------- generic diff
def _matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in patterns)


def _short(v: Any) -> Any:
    text = json.dumps(v, sort_keys=True, default=str)
    return v if len(text) <= MAX_VALUE_CHARS else text[:MAX_VALUE_CHARS] + "..."


def _same_scalar(a: Any, b: Any) -> bool:
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))
                                         and not isinstance(a, bool) and not isinstance(b, bool)):
        return False
    return a == b


class Differ:
    """Recursive comparison of JSON values with ignored paths and allowed one-sided keys."""

    def __init__(self, ignore: Iterable[str], allow_keys: Iterable[str]):
        self.ignore = tuple(ignore)
        self.allow_keys = tuple(allow_keys)
        self.allowed: list[dict] = []

    def diff(self, a: Any, b: Any, path: str) -> list[dict]:
        if path and _matches(path, self.ignore):
            return []
        if isinstance(a, dict) and isinstance(b, dict):
            out: list[dict] = []
            for k in list(a) + [k for k in b if k not in a]:
                sub = f"{path}.{k}" if path else str(k)
                if _matches(sub, self.ignore):
                    continue
                if k not in b or k not in a:
                    side = "base" if k in a else "new"
                    entry = {"path": sub, "kind": f"key_only_in_{side}", "value": _short(a.get(k, b.get(k)))}
                    (self.allowed if _matches(sub, self.allow_keys) else out).append(entry)
                    continue
                out += self.diff(a[k], b[k], sub)
            return out
        if isinstance(a, list) and isinstance(b, list):
            sub = f"{path}[]"
            if len(a) != len(b):
                return [{"path": sub, "kind": "length", "base": len(a), "new": len(b), "base_value": _short(a),
                         "new_value": _short(b)}]
            out = []
            for x, y in zip(a, b):
                out += self.diff(x, y, sub)
            return out
        if isinstance(a, (dict, list)) or isinstance(b, (dict, list)) or not _same_scalar(a, b):
            return [{"path": path, "kind": "value", "base": _short(a), "new": _short(b)}]
        return []


def _check_keys(checks: list) -> list[tuple]:
    seen: Counter = Counter()
    out = []
    for c in checks:
        c = c if isinstance(c, dict) else {}
        k = (str(c.get("check_id", "")), str(c.get("req_id", "")))
        out.append(k + (seen[k],))
        seen[k] += 1
    return out


def reason_codes_of(checks: list) -> list[str]:
    return sorted({str(c.get("reason_code")) for c in checks if isinstance(c, dict) and c.get("reason_code") not in (None, "OK")})


def diff_checks(base: list, new: list, path: str, differ: Differ) -> list[dict]:
    """Check-by-check comparison: matched by (check id, requirement id, occurrence), every field compared."""
    if not isinstance(base, list) or not isinstance(new, list):
        return differ.diff(base, new, path)
    kb, kn = _check_keys(base), _check_keys(new)
    bmap, nmap = dict(zip(kb, base)), dict(zip(kn, new))
    out: list[dict] = []
    for k in kb:
        if k not in nmap:
            out.append({"path": f"{path}[]", "kind": "check_only_in_base", "check": f"{k[0]} {k[1]}", "value": _short(bmap[k])})
    for k in kn:
        if k not in bmap:
            out.append({"path": f"{path}[]", "kind": "check_only_in_new", "check": f"{k[0]} {k[1]}", "value": _short(nmap[k])})
    for k in kb:
        if k in nmap:
            for d in differ.diff(bmap[k], nmap[k], f"{path}[]"):
                out.append({**d, "check": f"{k[0]} {k[1]}"})
    common_b, common_n = [k for k in kb if k in nmap], [k for k in kn if k in bmap]
    if common_b != common_n:
        out.append({"path": f"{path}[]", "kind": "check_order", "base": [f"{k[0]} {k[1]}" for k in common_b],
                    "new": [f"{k[0]} {k[1]}" for k in common_n]})
    return out


# ----------------------------------------------------------------------------- comparisons
def _compare_items(base_items: dict, new_items: dict, *, result_of, checks_path: str, differ: Differ,
                   prefix: str) -> tuple[list[dict], list, list]:
    results: list[dict] = []
    only_b = [k for k in base_items if k not in new_items]
    only_n = [k for k in new_items if k not in base_items]
    for k in base_items:
        if k not in new_items:
            continue
        rb, rn = result_of(base_items[k]), result_of(new_items[k])
        diffs: list[dict] = []
        for field in list(rb) + [f for f in rn if f not in rb]:
            sub = f"{prefix}.{field}" if prefix else field
            if _matches(sub, differ.ignore):
                continue
            if field not in rb or field not in rn:
                side = "base" if field in rb else "new"
                entry = {"path": sub, "kind": f"key_only_in_{side}", "value": _short(rb.get(field, rn.get(field)))}
                (differ.allowed if _matches(sub, differ.allow_keys) else diffs).append(entry)
                continue
            if field == checks_path:
                diffs += diff_checks(rb[field], rn[field], sub, differ)
            else:
                diffs += differ.diff(rb[field], rn[field], sub)
        if diffs:
            cb = rb.get(checks_path) if isinstance(rb.get(checks_path), list) else []
            cn = rn.get(checks_path) if isinstance(rn.get(checks_path), list) else []
            entry = {"key": list(k[:3]) + ([k[3]] if k[3] else []), "scenario": key_text(k),
                     "verdict": {"base": rb.get("verdict"), "new": rn.get("verdict")},
                     "reason_codes": {"base": reason_codes_of(cb), "new": reason_codes_of(cn)},
                     "differences": diffs}
            results.append(entry)
    return results, only_b, only_n


def compare_suites(base: dict, new: dict, *, ignore: Iterable[str] = (), allow_keys: Iterable[str] = ()) -> dict:
    """Difference report of two suite dicts (see the module docstring)."""
    differ = Differ(tuple(SUITE_IGNORE) + tuple(ignore), allow_keys)
    bi, ni = suite_items(base), suite_items(new)
    results, only_b, only_n = _compare_items(bi, ni, result_of=lambda r: r, checks_path="checks", differ=differ,
                                             prefix="results[]")
    top = differ.diff({k: v for k, v in base.items() if k != "results"}, {k: v for k, v in new.items() if k != "results"}, "")
    return _report("suite", bi, ni, results, only_b, only_n, top, differ)


def compare_runs(base: list[dict], new: list[dict], *, ignore: Iterable[str] = (), allow_keys: Iterable[str] = ()) -> dict:
    """Difference report of two lists of run records: the ``results`` block of each matched run record is compared in
    full; outside it only the presence of top-level keys is compared."""
    differ = Differ(tuple(RUNS_IGNORE) + tuple(ignore), allow_keys)
    bi, ni = run_items(base), run_items(new)
    results, only_b, only_n = _compare_items(bi, ni, result_of=lambda d: d["results"], checks_path="checks",
                                             differ=differ, prefix="results")
    # top-level keys present on one side only (e.g. a settings block), per matched run record
    top: list[dict] = []
    for k in bi:
        if k not in ni:
            continue
        kb = [x for x in bi[k] if x != "__file__"]
        kn = [x for x in ni[k] if x != "__file__"]
        for key in kb + [x for x in kn if x not in kb]:
            if key in kb and key in kn or _matches(key, differ.ignore):
                continue
            side = "base" if key in kb else "new"
            entry = {"path": key, "kind": f"key_only_in_{side}", "scenario": key_text(k)}
            (differ.allowed if _matches(key, differ.allow_keys) else top).append(entry)
    return _report("runs", bi, ni, results, only_b, only_n, top, differ)


def _report(mode, bi, ni, results, only_b, only_n, top, differ) -> dict:
    identical = not (results or only_b or only_n or top)
    return {"schema": SCHEMA, "mode": mode, "identical": identical,
            "counts": {"base": len(bi), "new": len(ni), "matched": len(bi) - len(only_b), "only_in_base": len(only_b),
                       "only_in_new": len(only_n), "differing": len(results), "top_level_differences": len(top)},
            "only_in_base": [key_text(k) for k in only_b], "only_in_new": [key_text(k) for k in only_n],
            "results": results, "top_level": top, "allowed": differ.allowed,
            "ignored": list(differ.ignore), "allow_keys": list(differ.allow_keys)}


# ----------------------------------------------------------------------------- CLI
def _print_summary(rep: dict, base: str, new: str) -> None:
    c = rep["counts"]
    print(f"compare_suites ({rep['mode']}): base {base}")
    print(f"                       new  {new}")
    print(f"  results: base {c['base']}, new {c['new']}, matched {c['matched']}, only in base {c['only_in_base']}, "
          f"only in new {c['only_in_new']}, differing {c['differing']}; top-level differences {c['top_level_differences']}")
    for k in rep["only_in_base"][:20]:
        print(f"  only in base: {k}")
    for k in rep["only_in_new"][:20]:
        print(f"  only in new:  {k}")
    for r in rep["results"][:20]:
        v = r["verdict"]
        print(f"  differs: {r['scenario']}  verdict {v['base']} -> {v['new']}  ({len(r['differences'])} differences)")
        for d in r["differences"][:5]:
            what = d.get("check", "")
            print(f"      {d['kind']:18s} {d['path']} {what}".rstrip())
    for d in rep["top_level"][:20]:
        print(f"  top level: {d['kind']} {d['path']}")
    if rep["allowed"]:
        print(f"  allowed one-sided keys: {len(rep['allowed'])} (--allow-key)")
    print("  IDENTICAL" if rep["identical"] else "  DIFFERENT")


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="compare_suites", description=__doc__.split("\n\n")[0])
    ap.add_argument("base")
    ap.add_argument("new")
    ap.add_argument("--runs", action="store_true", help="compare run-record folders instead of suite results")
    ap.add_argument("--out", help="write the difference report (JSON)")
    ap.add_argument("--allow-key", action="append", default=[], metavar="PATTERN",
                    help="a key present on one side only whose path matches PATTERN is not a difference")
    ap.add_argument("--ignore", action="append", default=[], metavar="PATTERN", help="also ignore paths matching PATTERN")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return EXIT_USAGE if e.code else EXIT_IDENTICAL
    try:
        if args.runs:
            bp, b = load_runs(args.base)
            np_, n = load_runs(args.new)
            rep = compare_runs(b, n, ignore=args.ignore, allow_keys=args.allow_key)
        else:
            bp, b = load_suite(args.base)
            np_, n = load_suite(args.new)
            rep = compare_suites(b, n, ignore=args.ignore, allow_keys=args.allow_key)
    except UsageError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return EXIT_USAGE
    rep["base"], rep["new"] = str(bp), str(np_)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rep, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    _print_summary(rep, str(bp), str(np_))
    if args.out:
        print(f"  -> {args.out}")
    return EXIT_IDENTICAL if rep["identical"] else EXIT_DIFFERENT


if __name__ == "__main__":
    sys.exit(main())
