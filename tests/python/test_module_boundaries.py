"""Module boundaries of the platform's Python code (gate G-BOUNDARY; docs/architecture_modules.md sections 4.1-4.4).

The module map contracts/modules.yaml (contract bms-sils/modules/1) gives every Python file a default owner, lists the
names of mixed files that belong to another module, and gives every architectural module a layer and an allow-list.
This test parses every .py file under bms_core/, app/ and tools/ with ``ast`` (lazy imports inside functions included;
nothing of the repository is imported for the scan) and applies the rules R-A1..R-A8 written in the map:

* R-A1  every file has exactly one entry in ``files``;
* R-A2  a top-level name belongs to the module that lists it under ``names``, else to the file's default owner;
* R-A3  an import resolves per imported name to the owner of that name, following re-exports; a module object
        resolves by the attributes read from it;
* R-A4  a file with several owners (a mixed file) may use the union of their allow-lists and is itself a listed debt;
* R-A5  an allowance ``MOD`` allows every public name of MOD, ``{MOD: [names]}`` only those names;
* R-A6  importing a name that starts with an underscore from another module is a departure (R2);
* R-A7  ``bms_core.__version__`` may be imported by every module;
* R-A8  every departure is a listed debt, and a debt that no longer exists fails, so the list only shrinks.

The 20 debts of the map are the allow-list of today's departures. Five are import-level debts (``match``), eight are
mixed files (``file``); a departure that none of them covers fails, and so does a debt (or a part of its ``match``) that
covers nothing any more. The seven other debts (data flow, duplicate code, MATLAB, a split name, contracts) are not
import edges; ``DEBT_PROBES`` below holds one small probe per debt that finds today's departure in the code, so these
debts cannot go stale either.

Code that the scan cannot see as an import statement is declared in ``DYNAMIC_LOADERS`` (files loaded by path) and
checked against the allow-lists like an import; an undeclared dynamic load fails. A ``-m bms_core.<module>`` argument of
a child process is an edge too.

When this test fails: a new departure needs either a code change or a lead decision (a new debt in
contracts/modules.yaml, with the step that removes it); a stale debt is removed from the map in the change that fixed
it.
The map's checks of paths and names against the tree (every listed path exists, planned files do not) live in
tests/python/test_contracts.py; the oracle's own import ban (R1) in tests/python/test_oracle_poc_replay.py.
"""

from __future__ import annotations

import ast
import fnmatch
import functools
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

ROOT = Path(__file__).resolve().parents[2]
MAP_FILE = ROOT / "contracts" / "modules.yaml"
SCANNED = ("bms_core", "app", "tools")
PACKAGE = "bms_core"
ORACLE_TEST = ROOT / "tests" / "python" / "test_oracle_poc_replay.py"
# attributes every module object has; reading them is no edge to the module's owner
MODULE_METADATA = {"__file__", "__name__", "__path__", "__spec__", "__loader__", "__package__", "__doc__", "__dict__",
                   "__cached__", "__builtins__"}
# calls that load code chosen at run time (importlib, runpy, imp); each use must be a declared loader
DYNAMIC_CALLS = {"import_module", "__import__", "spec_from_file_location", "SourceFileLoader", "SourcelessFileLoader",
                 "run_path", "run_module", "load_source", "load_module"}
# Files loaded by path inside a top-level function (file, function) -> what it can load: an explicit file list, or the
# calls of a loader function whose first argument is a literal file stem (every such call is resolved by `pattern`).
DYNAMIC_LOADERS = {
    ("tools/get_data.py", "tool"): {"calls": "tool", "pattern": "tools/{}.py"},
    ("tools/regression/compare_closed_loop.py", "_load_compare_suites"): {
        "files": ["tools/regression/compare_suites.py"]},
}
# Fixed rules that the allow-lists of the map must keep (R1 and R4 of section 4.2; CON and VOCAB are pure, M01):
# `test_the_map_keeps_r1_and_r4`.
ONLY_IMPORTERS_OF_RUN = {"CLI", "UI"}                       # and the RUN tools, which are files of RUN itself
NEVER_ALLOWED = {"JDG": {"DUT", "LOOP", "SAF"}, "SAF": {"LOOP", "PACK"}, "DUT": {"ORC", "JDG", "EVD"},
                 "CON": None, "VOCAB": None}               # None: no allowance at all
NAME_LIST_ONLY = {"SAF": {"ORC"}}                           # "SAF never imports oracle internals"


# ----------------------------------------------------------------------------------------------- the map
@functools.lru_cache(maxsize=None)
def module_map() -> dict:
    return yaml.safe_load(MAP_FILE.read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=None)
def layer_of() -> dict:
    out = {}
    for level, mods in module_map()["layers"].items():
        for m in mods:
            out.setdefault(m, []).append(int(level))
    return out


@functools.lru_cache(maxsize=None)
def allowances() -> dict:
    """{module: [(target module, frozenset of names or None for the whole module)]}."""
    out = {}
    for mid, mod in module_map()["modules"].items():
        rows = []
        for a in mod.get("allowed") or []:
            if isinstance(a, str):
                rows.append((a, None))
            elif isinstance(a, dict):
                rows += [(k, frozenset(v or [])) for k, v in a.items()]
            else:
                rows.append((repr(a), None))
        out[mid] = rows
    return out


def python_modules() -> set:
    return set(layer_of())


# ----------------------------------------------------------------------------------------------- source facts
@dataclass
class FileInfo:
    rel: str
    tree: ast.Module
    defs: dict = field(default_factory=dict)        # top-level name -> line (def, class, assignment, loop target, ...)
    imports: dict = field(default_factory=dict)     # top-level name bound by an import -> (dotted module, name | None)
    star: list = field(default_factory=list)        # modules of top-level 'from x import *'


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


@functools.lru_cache(maxsize=None)
def python_files() -> tuple:
    out = []
    for base in SCANNED:
        out += [_rel(p) for p in (ROOT / base).rglob("*.py") if "__pycache__" not in p.parts]
    return tuple(sorted(out))


def _bound_names(target) -> list:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [n for e in target.elts for n in _bound_names(e)]
    if isinstance(target, ast.Starred):
        return _bound_names(target.value)
    return []


def _package_of(rel: str) -> tuple:
    """(dotted package that relative imports of `rel` start from, dotted name of `rel` itself)."""
    mod = rel[:-3].replace("/", ".")
    if mod.endswith(".__init__"):
        mod = mod[: -len(".__init__")]
        return mod, mod
    return mod.rpartition(".")[0], mod


def absolute_module(rel: str, node: ast.ImportFrom) -> str:
    if not node.level:
        return node.module or ""
    pkg = _package_of(rel)[0].split(".")
    pkg = pkg[: len(pkg) - (node.level - 1)] if node.level > 1 else pkg
    return ".".join(pkg + ([node.module] if node.module else []))


def _collect_top_level(info: FileInfo) -> None:
    def visit(stmts):
        for n in stmts:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                info.defs.setdefault(n.name, n.lineno)
            elif isinstance(n, ast.Assign):
                for t in n.targets:
                    for name in _bound_names(t):
                        info.defs.setdefault(name, n.lineno)
            elif isinstance(n, (ast.AnnAssign, ast.AugAssign)):
                for name in _bound_names(n.target):
                    info.defs.setdefault(name, n.lineno)
            elif isinstance(n, ast.Import):
                for a in n.names:
                    if a.asname:
                        info.imports[a.asname] = (a.name, None)
                    else:
                        top = a.name.split(".")[0]
                        info.imports[top] = (top, None)
            elif isinstance(n, ast.ImportFrom):
                mod = absolute_module(info.rel, n)
                for a in n.names:
                    if a.name == "*":
                        info.star.append(mod)
                    else:
                        info.imports[a.asname or a.name] = (mod, a.name)
            elif isinstance(n, (ast.For, ast.AsyncFor)):
                for name in _bound_names(n.target):
                    info.defs.setdefault(name, n.lineno)
                visit(n.body + n.orelse)
            elif isinstance(n, (ast.With, ast.AsyncWith)):
                for item in n.items:
                    if item.optional_vars is not None:
                        for name in _bound_names(item.optional_vars):
                            info.defs.setdefault(name, n.lineno)
                visit(n.body)
            elif isinstance(n, ast.If) or isinstance(n, ast.While):
                visit(n.body + n.orelse)
            elif isinstance(n, ast.Try) or type(n).__name__ == "TryStar":
                visit(n.body + n.orelse + n.finalbody + [s for h in n.handlers for s in h.body])
            elif isinstance(n, ast.Match):
                visit([s for c in n.cases for s in c.body])

    visit(info.tree.body)


@functools.lru_cache(maxsize=None)
def file_infos() -> dict:
    out = {}
    for rel in python_files():
        info = FileInfo(rel, ast.parse((ROOT / rel).read_bytes(), filename=rel))
        _collect_top_level(info)
        out[rel] = info
    return out


def module_file(dotted: str) -> Optional[str]:
    """Repository-relative file of a dotted module of the package (a package's __init__.py or a module file)."""
    p = ROOT.joinpath(*dotted.split("."))
    if (p / "__init__.py").is_file():
        return _rel(p / "__init__.py")
    if p.with_suffix(".py").is_file():
        return _rel(p.with_suffix(".py"))
    return None


def resolve_module(importer: str, dotted: str) -> Optional[str]:
    """File of a module imported by `importer`: bms_core modules, and for scripts under app/ and tools/ (run with their
    folder on sys.path) the module files next to them. None for every other (outside) module."""
    if dotted == PACKAGE or dotted.startswith(PACKAGE + "."):
        return module_file(dotted)
    if not importer.startswith(PACKAGE + "/") and dotted:
        here = (ROOT / importer).parent.joinpath(*dotted.split("."))
        for cand in (here / "__init__.py", here.with_suffix(".py")):
            if cand.is_file():
                return _rel(cand)
    return None


def is_repo_module(importer: str, dotted: str) -> bool:
    """True when `dotted` names code of this repository (then it must resolve), False for an outside module."""
    if dotted == PACKAGE or dotted.startswith(PACKAGE + "."):
        return True
    return resolve_module(importer, dotted) is not None


def resolve_name(f: str, name: str, depth: int = 0) -> Optional[tuple]:
    """(file, name) that defines attribute `name` of the module in file `f`, following re-exports; (file, None) when the
    attribute is a module object (a submodule or an imported module); None when the map cannot resolve it."""
    info = file_infos().get(f)
    if info is None or depth > 10:
        return None
    if name in info.defs:
        return f, name
    if name in info.imports:
        dotted, nm = info.imports[name]
        target = resolve_module(f, dotted)
        if target is None:
            return f, name                        # an outside name re-exported by f: it counts as f's own
        if nm is None:
            return target, None
        sub = resolve_name(target, nm, depth + 1)
        if sub is None and target.endswith("__init__.py"):
            m = resolve_module(f, f"{dotted}.{nm}")
            return (m, None) if m else None
        return sub
    if f.endswith("__init__.py"):
        sub = module_file(f"{_package_of(f)[1]}.{name}")
        if sub:
            return sub, None
    return None


# ----------------------------------------------------------------------------------------------- owners
@functools.lru_cache(maxsize=None)
def file_owner_entries() -> dict:
    """{file: [matching `files` entries]} (R-A1 wants exactly one)."""
    entries = module_map().get("files") or {}
    return {rel: [pat for pat in entries if rel == pat or fnmatch.fnmatchcase(rel, pat)] for rel in python_files()}


def default_owner(rel: str) -> Optional[str]:
    pats = [p for p in (module_map().get("files") or {}) if rel == p or fnmatch.fnmatchcase(rel, p)]
    return module_map()["files"][pats[0]] if len(pats) == 1 else None


@functools.lru_cache(maxsize=None)
def name_owner() -> dict:
    out = {}
    for rel, per_module in (module_map().get("names") or {}).items():
        for mid, names in (per_module or {}).items():
            for nm in names or []:
                out.setdefault((rel, nm), []).append(mid)
    return out


def owner(rel: str, name: Optional[str]) -> Optional[str]:
    if name is not None and (rel, name) in name_owner():
        return name_owner()[(rel, name)][0]
    return default_owner(rel)


def owners_of_file(rel: str) -> set:
    out = {default_owner(rel)} | {mids[0] for (r, _), mids in name_owner().items() if r == rel}
    out.discard(None)
    return out


# ----------------------------------------------------------------------------------------------- edges
@dataclass(frozen=True)
class Edge:
    src: str                 # importing file
    line: int
    target: str              # file of the imported name
    name: Optional[str]      # imported name; None for a module object used as a whole
    module: Optional[str]    # owner of the imported name
    how: str = "import"      # import | dynamic | process

    def text(self) -> str:
        return f"{self.src}:{self.line} -> {self.module}.{self.name or '<module>'} ({self.target}, {self.how})"


def _parents(tree: ast.AST) -> dict:
    out = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            out[child] = node
    return out


def _scope_of(node: ast.AST, parents: dict) -> ast.AST:
    cur = parents.get(node)
    while cur is not None and not isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.Module)):
        cur = parents.get(cur)
    return cur


def _uses(scope: ast.AST, alias: str, parents: dict) -> tuple:
    """(attribute chains read from `alias` inside `scope`, True if `alias` is also used as a value)."""
    chains, bare = [], False
    for node in ast.walk(scope):
        if not (isinstance(node, ast.Name) and node.id == alias and isinstance(node.ctx, ast.Load)):
            continue
        chain, cur = [], node
        while isinstance(parents.get(cur), ast.Attribute) and parents[cur].value is cur:
            cur = parents[cur]
            chain.append(cur.attr)
        if chain:
            chains.append(chain)
        else:
            bare = True
    return chains, bare


def _chain_target(start: str, chain: list) -> Optional[tuple]:
    """(file, name) reached by reading attributes `chain` from the module in `start`; (file, None) for a module."""
    cur = start
    for attr in chain:
        if attr in MODULE_METADATA:
            return "metadata", None
        hit = resolve_name(cur, attr)
        if hit is None:
            return None
        f, nm = hit
        if nm is not None:
            return f, nm
        cur = f
    return cur, None


def _func_name(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _top_function(node: ast.AST, parents: dict) -> Optional[str]:
    """Name of the top-level function (or class) that holds `node`, None at module level."""
    cur, last = parents.get(node), None
    while cur is not None and not isinstance(cur, ast.Module):
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            last = cur.name
        cur = parents.get(cur)
    return last


@dataclass
class Scan:
    edges: list = field(default_factory=list)
    unresolved: list = field(default_factory=list)       # imports of repository code the map cannot resolve
    dynamic: list = field(default_factory=list)          # (file, line, function, call) of every dynamic load


@functools.lru_cache(maxsize=None)
def scan() -> Scan:
    out = Scan()
    for rel, info in file_infos().items():
        tree = info.tree
        parents = _parents(tree)
        for mod in info.star:
            if is_repo_module(rel, mod):
                out.unresolved.append(f"{rel}: 'from {mod} import *' (name the imported names)")
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                dotted = absolute_module(rel, node)
                if not is_repo_module(rel, dotted):
                    continue
                f = resolve_module(rel, dotted)
                if f is None:
                    out.unresolved.append(f"{rel}:{node.lineno}: module {dotted} does not exist")
                    continue
                for a in node.names:
                    if a.name == "*":
                        continue
                    hit = resolve_name(f, a.name)
                    if hit is None:
                        out.unresolved.append(f"{rel}:{node.lineno}: {dotted}.{a.name} is not defined there")
                        continue
                    tf, nm = hit
                    if nm is not None:
                        out.edges.append(Edge(rel, node.lineno, tf, nm, owner(tf, nm)))
                    else:
                        _module_edges(out, rel, node, a.asname or a.name, tf, parents)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    if not is_repo_module(rel, a.name):
                        continue
                    tf = resolve_module(rel, a.name)
                    if tf is None:
                        out.unresolved.append(f"{rel}:{node.lineno}: module {a.name} does not exist")
                        continue
                    if a.asname:
                        _module_edges(out, rel, node, a.asname, tf, parents)
                    else:                     # 'import a.b.c' binds 'a'; its attribute chains start at the package
                        top = a.name.split(".")[0]
                        start = resolve_module(rel, top)
                        if start is not None:
                            _module_edges(out, rel, node, top, start, parents)
            elif isinstance(node, ast.Call) and _func_name(node) in DYNAMIC_CALLS:
                out.dynamic.append((rel, node.lineno, _top_function(node, parents), _func_name(node)))
            elif isinstance(node, (ast.List, ast.Tuple)):
                elts = node.elts
                for i in range(len(elts) - 1):
                    a, b = elts[i], elts[i + 1]
                    if (isinstance(a, ast.Constant) and a.value == "-m" and isinstance(b, ast.Constant)
                            and isinstance(b.value, str) and is_repo_module(rel, b.value)):
                        tf = resolve_module(rel, b.value)
                        if tf is None:
                            out.unresolved.append(f"{rel}:{b.lineno}: '-m {b.value}' names no module")
                        else:
                            out.edges.append(Edge(rel, b.lineno, tf, None, default_owner(tf), "process"))
        _dynamic_edges(out, rel, info, parents)
    out.edges = list(dict.fromkeys(out.edges))           # 'import a.b' and 'import a.c' read the same chains of 'a'
    return out


def _module_edges(out: Scan, rel: str, node: ast.AST, alias: str, start: str, parents: dict) -> None:
    """Edges of a module object bound to `alias`: one per attribute read from it (in the scope of the import), and the
    module as a whole when it is also used as a value or nothing is read from it (importing it still loads it)."""
    scope = _scope_of(node, parents) or file_infos()[rel].tree
    chains, bare = _uses(scope, alias, parents)
    for chain in chains:
        hit = _chain_target(start, chain)
        if hit is None:
            out.unresolved.append(f"{rel}:{node.lineno}: {alias}.{'.'.join(chain)} is not defined in {start}")
        elif hit[0] != "metadata":
            tf, nm = hit
            out.edges.append(Edge(rel, node.lineno, tf, nm, owner(tf, nm)))
    if bare or not chains:
        out.edges.append(Edge(rel, node.lineno, start, None, default_owner(start)))


def _dynamic_edges(out: Scan, rel: str, info: FileInfo, parents: dict) -> None:
    for (frel, func), spec in DYNAMIC_LOADERS.items():
        if frel != rel or func not in info.defs:
            continue
        targets = list(spec.get("files") or [])
        if "calls" in spec:
            for node in ast.walk(info.tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == spec["calls"]:
                    arg = node.args[0] if node.args else None
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        targets.append(spec["pattern"].format(arg.value))
                    elif _top_function(node, parents) != func:
                        out.unresolved.append(f"{rel}:{node.lineno}: {spec['calls']}() with a computed name: the "
                                              "boundary test cannot tell which file it loads")
        for t in targets:
            if not (ROOT / t).is_file():
                out.unresolved.append(f"{rel}: the declared loader {func} loads {t}, which does not exist")
            else:
                out.edges.append(Edge(rel, info.defs[func], t, None, default_owner(t), "dynamic"))


# ----------------------------------------------------------------------------------------------- rules
def permitted(srcs: set, tgt: Optional[str], name: Optional[str]) -> bool:
    if tgt in srcs:
        return True                                       # inside one module, private names included (R-A5)
    if name == "__version__" and tgt == default_owner(module_file(PACKAGE)):
        return True                                       # R-A7
    for s in srcs:
        for t, names in allowances().get(s, []):
            if t == tgt and (names is None or (name is not None and name in names)):
                return True
    return False


def _is_private(name: Optional[str]) -> bool:
    return bool(name) and name.startswith("_") and not (name.startswith("__") and name.endswith("__"))


@functools.lru_cache(maxsize=None)
def departures() -> tuple:
    """(edge, kind) of every edge that the allow-lists do not permit: kind private-name (R-A6) or edge."""
    out = []
    for e in scan().edges:
        srcs = owners_of_file(e.src)
        if e.module in srcs:
            continue
        if _is_private(e.name):
            out.append((e, "private-name"))
        elif not permitted(srcs, e.module, e.name):
            out.append((e, "edge"))
    return tuple(out)


def debts() -> list:
    return module_map().get("debt") or []


def _debt_of(edge: Edge) -> Optional[str]:
    for d in debts():
        mt = d.get("match")
        if mt and mt.get("file") == edge.src and edge.module in (mt.get("to") or []) \
                and ("names" not in mt or edge.name in (mt.get("names") or [])):
            return d["id"]
    return None


# ----------------------------------------------------------------------------------------------- probes of the debts
# that are no import edge: each returns (still present?, what was looked at). A probe that no longer finds its departure
# fails the test, so the debt is removed from the map in the change that fixed it (R-A8).
def _function(rel: str, name: str) -> Optional[ast.AST]:
    tree = ast.parse((ROOT / rel).read_bytes())
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name:
            return n
    return None


def _matlab_code(rel: str) -> str:
    """MATLAB source without comments (line comments, block comments, text after '...'), strings kept."""
    out, block = [], False
    for line in (ROOT / rel).read_text(encoding="utf-8").splitlines():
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
                    mode = ch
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


def _probe_debt_04():
    fn = _function("bms_core/tier_b.py", "run_plant_envelope")
    if fn is None:
        return False, "bms_core/tier_b.py:run_plant_envelope not found"
    loaded = {t.id for n in ast.walk(fn) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
              and _func_name(n.value) in ("loads", "load") for t in n.targets if isinstance(t, ast.Name)}
    whole = [a.id for c in ast.walk(fn) if isinstance(c, ast.Call) and _func_name(c) == "evaluate_plant_validity"
             for a in list(c.args) + [k.value for k in c.keywords] if isinstance(a, ast.Name) and a.id in loaded]
    if whole:
        return True, f"run_plant_envelope passes the whole loaded document {whole} to evaluate_plant_validity"
    return False, "run_plant_envelope no longer passes a whole loaded JSON document to evaluate_plant_validity"


def _probe_debt_09():
    names = {n.name for n in ast.parse((ROOT / "bms_core/safety_rollup.py").read_bytes()).body
             if isinstance(n, ast.FunctionDef)}
    copies = sorted({"_named", "_verdict", "_aggregate"} & names)
    if copies:
        return True, f"bms_core/safety_rollup.py still defines its own {copies}"
    return False, "bms_core/safety_rollup.py defines none of _named, _verdict, _aggregate"


def _probe_debt_10():
    harness = _matlab_code("engine/+bms_engine/build_harness.m")
    run_job = _matlab_code("engine/+bms_engine/run_job.m")
    found = [what for what, hit in (("build_harness.m calls build_pack_library", "build_pack_library(" in harness),
                                    ("build_harness.m adds the 'Group k' pack blocks", "/Group %d" in harness),
                                    ("run_job.m defines expand_pack",
                                     re.search(r"(?m)^function [^\n]*\bexpand_pack\(", run_job) is not None)) if hit]
    return bool(found), "; ".join(found) or "no pack code left in build_harness.m or run_job.m"


def _call_arguments(code: str, opening: str) -> Optional[list]:
    """Top-level arguments of the MATLAB call that starts with `opening` (up to its open parenthesis), as text."""
    start = code.find(opening)
    if start < 0:
        return None
    args, cur, depth, mode = [], [], 0, None
    for ch in code[start + len(opening):]:
        if mode:
            mode = None if ch == mode else mode
        elif ch == '"':
            mode = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif ch == "," and depth == 0:
            args.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    return args + ["".join(cur).strip()]


# the fields of today's harness signature (build_harness.m l.127-129): the pack library name and a hand-set builder
# version, no pack identity and no hash of the builder files or the injector
TODAY_SIGNATURE_FIELDS = {"ns", "np", "entry", "sources", "include_dirs", "source_sha256", "dut_key_sha256",
                          "builder_version", "pack_library"}


def _probe_debt_11():
    args = _call_arguments(_matlab_code("engine/+bms_engine/build_harness.m"), "sig = struct(")
    if args is None:
        return False, "build_harness.m: no 'sig = struct(...)' signature"
    fields = {a.strip('"') for a in args[0::2]}
    return fields == TODAY_SIGNATURE_FIELDS, f"the harness signature holds the fields {sorted(fields)}"


def _probe_debt_12():
    fn = _function("bms_core/tier_b.py", "scenario_to_job")
    if fn is None:
        return False, "bms_core/tier_b.py:scenario_to_job not found"
    names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
    imports = {(n.module, a.name) for n in ast.walk(fn) if isinstance(n, ast.ImportFrom) for a in n.names}
    found = sorted({"DEFAULT_PACK", "HARNESS_FAULT", "HARNESS_SIGNAL"} & names)
    found += [f"{m}.{a}" for m, a in sorted(imports) if a == "default_stage"]
    if found:
        return True, f"scenario_to_job itself uses {found}"
    return False, "scenario_to_job no longer holds the pack defaults, the fault translation or the stage default"


def _probe_debt_13():
    fn = _function("bms_core/tier_b.py", "scenario_to_job")
    if fn is None:
        return False, "bms_core/tier_b.py:scenario_to_job not found"
    calls = {_func_name(c) for c in ast.walk(fn) if isinstance(c, ast.Call)}
    mods = {n.module or "" for n in ast.walk(fn) if isinstance(n, ast.ImportFrom)}
    normalised = any("normalis" in c or "normaliz" in c for c in calls) or any("initial_state" in m for m in mods)
    if normalised:
        return False, "scenario_to_job calls an initial-state normaliser"
    return True, "the job builder copies pack.initial_soc as the scenario wrote it (no INIT normaliser)"


def _probe_debt_14():
    """The one probe that runs code: ScenarioSpec.from_dict with an unknown top-level key."""
    from bms_core.scenarios import ScenarioSpec
    try:
        ScenarioSpec.from_dict({"id": "SCN-PROBE", "tier": "A", "verifies": [], "expect": "trip", "zz_unknown": 1})
    except Exception as e:  # noqa: BLE001 - any refusal means the silent drop is gone
        return False, f"ScenarioSpec.from_dict refuses an unknown top-level key ({type(e).__name__})"
    return True, "ScenarioSpec.from_dict drops an unknown top-level key silently"


DEBT_PROBES = {"DEBT-04": _probe_debt_04, "DEBT-09": _probe_debt_09, "DEBT-10": _probe_debt_10,
               "DEBT-11": _probe_debt_11, "DEBT-12": _probe_debt_12, "DEBT-13": _probe_debt_13,
               "DEBT-14": _probe_debt_14}


def _fmt(items) -> str:
    return "\n  " + "\n  ".join(items)


# ----------------------------------------------------------------------------------------------- tests
def test_layers_and_allow_lists_point_strictly_down():
    """Every module of the map is on exactly one layer or outside Python; an allowance names a known module on a lower
    layer (no same-layer or upward edge, so no cycle) and a name list is never empty."""
    m = module_map()
    problems = []
    modules = set(m["modules"])
    outside = set(m.get("outside_python") or [])
    for mid in sorted(modules):
        levels = layer_of().get(mid, [])
        if len(levels) + (mid in outside) != 1:
            problems.append(f"{mid}: on layers {levels}{' and outside_python' if mid in outside else ''}")
    problems += [f"layers name unknown module {x}" for x in sorted((set(layer_of()) | outside) - modules)]
    for mid, rows in allowances().items():
        if mid in outside and rows:
            problems.append(f"{mid} is outside Python but has an allow-list")
        for tgt, names in rows:
            if tgt not in modules:
                problems.append(f"{mid}: allowance names unknown module {tgt}")
            elif tgt in outside:
                problems.append(f"{mid}: allowance names {tgt}, which has no Python code")
            elif mid in layer_of() and tgt in layer_of() and layer_of()[tgt][0] >= layer_of()[mid][0]:
                problems.append(f"{mid} (L{layer_of()[mid][0]}) -> {tgt} (L{layer_of()[tgt][0]}): not a lower layer")
            if names is not None and not names:
                problems.append(f"{mid}: empty name list for {tgt}")
    owners = set((m.get("files") or {}).values()) | set((m.get("planned_files") or {}).values())
    owners |= {mid for per in (m.get("names") or {}).values() for mid in per}
    problems += [f"a file or name is owned by {x}, which is not a Python module of the map"
                 for x in sorted(owners - python_modules())]
    assert not problems, _fmt(problems)


def test_the_map_keeps_r1_and_r4():
    """The fixed rules of section 4.2 hold in the allow-lists: the oracle's list is exactly the AST allow-list of
    test_oracle_poc_replay.py (R1, decision ARCH-13); only CLI and UI import RUN; JDG never imports DUT, LOOP or SAF;
    SAF never LOOP or PACK and the oracle only by names; DUT never ORC, JDG or EVD; CON and VOCAB import nothing."""
    oracle_test = ast.parse(ORACLE_TEST.read_bytes())
    allowed_outside = next(ast.literal_eval(n.value) for n in oracle_test.body if isinstance(n, ast.Assign)
                           and any(isinstance(t, ast.Name) and t.id == "ALLOWED_OUTSIDE" for t in n.targets))
    want = {(module_file(mod), name) for mod, names in allowed_outside.items() for name in names}
    have = set()
    for tgt, names in allowances()["ORC"]:
        if names is None:
            have.add((f"every public name of {tgt}", None))
        have |= {(rel, n) for n in names or () for rel in python_files() if n in file_infos()[rel].defs
                 and owner(rel, n) == tgt}
    assert have == want, f"the ORC allowances {sorted(have)} differ from ALLOWED_OUTSIDE {sorted(want)} (R1)"
    problems = []
    for mid, rows in allowances().items():
        targets = {t for t, _ in rows}
        if "RUN" in targets and mid not in ONLY_IMPORTERS_OF_RUN:
            problems.append(f"{mid} may import RUN (R4: only CLI, UI and the RUN tools)")
        rule = NEVER_ALLOWED.get(mid, set())
        if rule is None and rows:
            problems.append(f"{mid} must import nothing of the platform")
        elif rule and targets & rule:
            problems.append(f"{mid} may import {sorted(targets & rule)} (R4)")
        for tgt, names in rows:
            if tgt in NAME_LIST_ONLY.get(mid, set()) and names is None:
                problems.append(f"{mid} may import all of {tgt}; only a name list is allowed")
    assert not problems, _fmt(problems)


def test_every_python_file_has_exactly_one_owner():
    """R-A1: each .py file under bms_core/, app/ and tools/ matches exactly one entry of `files`."""
    files = python_files()
    assert "bms_core/__init__.py" in files and len(files) >= 40, files      # the scan found the tree
    problems = [f"{rel}: {'no entry' if not pats else 'entries ' + ', '.join(pats)}"
                for rel, pats in file_owner_entries().items() if len(pats) != 1]
    assert not problems, "R-A1 (add the file to `files` in contracts/modules.yaml):" + _fmt(problems)


def test_listed_names_and_split_entries_resolve():
    """R-A2: a listed name is a top-level name of its file, listed once, for a module other than the file's default
    owner; every `split` entry names an existing name, its owner as the map resolves it, and a listed debt."""
    m = module_map()
    problems = []
    for rel, per_module in (m.get("names") or {}).items():
        if rel not in file_infos():
            problems.append(f"names: {rel} is not a Python file of the tree")
            continue
        for mid, names in (per_module or {}).items():
            if mid == default_owner(rel):
                problems.append(f"names: {rel}: {mid} is the file's default owner; list only other modules")
            for nm in names or []:
                if nm not in file_infos()[rel].defs:
                    problems.append(f"names: {rel}: {nm} ({mid}) is not a top-level name of the file")
    problems += [f"names: {rel}: {nm} listed for {mids}" for (rel, nm), mids in name_owner().items() if len(mids) > 1]
    debt_ids = {d["id"] for d in debts()}
    for s in m.get("split") or []:
        rel, _, nm = s["name"].partition(":")
        if nm not in (file_infos().get(rel).defs if rel in file_infos() else {}):
            problems.append(f"split: {s['name']} does not exist")
        elif owner(rel, nm) != s["owner"]:
            problems.append(f"split: {s['name']} has owner {s['owner']} but the map resolves {owner(rel, nm)}")
        if s.get("debt") not in debt_ids:
            problems.append(f"split: {s['name']} names unknown debt {s.get('debt')}")
    assert not problems, _fmt(problems)


def test_every_import_of_platform_code_resolves():
    """R-A3: every import of bms_core (and of a module next to a script) resolves per name; star imports and dynamic
    loads that DYNAMIC_LOADERS does not declare would hide edges, so they fail; a declared loader that is gone fails."""
    s = scan()
    problems = list(s.unresolved)
    declared = {(f, fn) for f, fn in DYNAMIC_LOADERS}
    for rel, line, func, call in s.dynamic:
        if (rel, func) not in declared:
            problems.append(f"{rel}:{line}: {call}() in {func or 'module level'} loads code the scan cannot see; "
                            "declare it in DYNAMIC_LOADERS with the files it loads")
    used = {(rel, func) for rel, _, func, _ in s.dynamic}
    problems += [f"DYNAMIC_LOADERS: {f}:{fn} no longer loads code (remove the entry)" for f, fn in declared - used]
    assert not problems, _fmt(problems)
    assert len(s.edges) > 300, len(s.edges)                  # the scan really resolved the tree's imports


def test_every_departure_is_a_listed_debt():
    """R-A5, R-A6, R-A8: an edge that the importing file's owners may not make (a private name of another module, or
    a module or name outside their allow-lists) must be covered by an import-level debt of the map."""
    new = [f"{e.text()} [{kind}]" for e, kind in departures() if _debt_of(e) is None]
    assert not new, ("departures that no debt of contracts/modules.yaml covers (fix the import, or ask the lead for a "
                     "debt with the step that removes it):" + _fmt(sorted(new)))


def test_no_import_level_debt_is_stale():
    """R-A8: every import-level debt still covers a departure, and every module and name of its `match` is still in
    use, so the list shrinks when a departure is fixed."""
    covered = {}
    for e, _ in departures():
        did = _debt_of(e)
        if did:
            covered.setdefault(did, set()).add((e.module, e.name))
    problems = []
    for d in debts():
        mt = d.get("match")
        if not mt:
            continue
        hits = covered.get(d["id"], set())
        if not hits:
            problems.append(f"{d['id']}: no departure left (remove the debt from contracts/modules.yaml)")
            continue
        problems += [f"{d['id']}: nothing is imported from {t} any more (shrink `to`)"
                     for t in mt.get("to") or [] if t not in {m for m, _ in hits}]
        problems += [f"{d['id']}: {n} is not imported any more (shrink `names`)"
                     for n in mt.get("names") or [] if n not in {nm for _, nm in hits}]
    assert not problems, _fmt(problems)


def test_mixed_files_are_exactly_the_mixed_file_debts():
    """R-A4, R-A8: a file whose names belong to several modules is a mixed-file debt, and a mixed-file debt names a
    file that is still mixed."""
    mixed = {rel for rel in python_files() if len(owners_of_file(rel)) > 1}
    listed = {d["file"]: d["id"] for d in debts() if d.get("kind") == "mixed-file"}
    problems = [f"{rel} has owners {sorted(owners_of_file(rel))} but no mixed-file debt"
                for rel in sorted(mixed - set(listed))]
    problems += [f"{listed[rel]}: {rel} is no longer mixed (remove the debt)" for rel in sorted(set(listed) - mixed)]
    assert not problems, _fmt(problems)


def test_every_debt_is_checked_and_the_others_are_still_present():
    """All 20 debts are machine-checked: by `match` (import level), as a mixed file, or by a probe in DEBT_PROBES; a
    probe that no longer finds its departure fails, so the debt is removed in the change that fixed it."""
    problems = []
    for d in debts():
        ways = [w for w, ok in (("match", bool(d.get("match"))), ("mixed-file", d.get("kind") == "mixed-file"),
                                ("probe", d["id"] in DEBT_PROBES)) if ok]
        if len(ways) != 1:
            problems.append(f"{d['id']}: checked by {ways or 'nothing'}; exactly one way is expected")
    problems += [f"DEBT_PROBES: {did} is not a debt of the map (remove the probe)"
                 for did in sorted(set(DEBT_PROBES) - {d["id"] for d in debts()})]
    assert not problems, _fmt(problems)
    gone = []
    for did, probe in sorted(DEBT_PROBES.items()):
        present, what = probe()
        if not present:
            gone.append(f"{did}: {what}: if the debt is fixed, remove it from contracts/modules.yaml and its probe "
                        "here")
    assert not gone, _fmt(gone)
