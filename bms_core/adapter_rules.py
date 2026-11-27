"""Stand-ins of a vendor library from the platform's tables, without a language model (2026-11-27).

A host adapter (bms_core/adapter_ai.py) gives firmware written for a microcontroller what its vendor library would
give it on the MCU: the functions, types and constants it uses. Until 2026-11-27 a language model wrote these
stand-ins, with a different framing of the bus, a different pin table and a different clock in every draft. This
module writes them from tables, so that the same firmware always gets the same bytes:

* A *platform table* (``dut/adapter_tables/<sdk>.yaml``) holds, for one vendor library (an SDK), the platform's own
  minimal declarations and one *row* per vendor function. A row says what the stand-in does in a small vocabulary:
  ``constant`` (a fixed result, fixed members of an argument), ``translate`` (the arguments go to a platform part:
  ``pin_write``, ``pin_read``, ``pin_toggle``, ``pin_config``, ``bus_read``, ``bus_write``, ``tick_ms``) and
  ``callback`` (the firmware's own function is called back: ``call``, ``pin_edges``, ``timer_start``,
  ``timer_stop``). The parts are dut/parts/sim_mcu (pins, time, timers, pin edges, a halt) and dut/parts/gauge_smbus
  (the bytes of the virtual gauge). A row's expressions may use only the function's own parameters, the names its
  table declares, its table's helpers and the placeholder of its operation (:func:`check_row`): no row can read a
  measurement, a threshold or a delay, so no row can hold protection logic. A platform table changes by pull request.
* A *team table* (``runs/ui/adapter_rows/<sdk>.yaml``, outside git) holds the rows that people on this PC picked or
  checked on page 2 for functions the platform table lacks, each with a review mark: ``right``, ``unsure`` or
  ``wrong``. A row marked ``wrong`` is not used. A row of kind ``body`` (the C body of one function, which a model
  may write when no row of the vocabulary fits) counts only when a person marked it ``right``.
* :func:`resolve` looks every name of a firmware's need list (bms_core.adapter_surface.library_needs) up in these
  tables: first the platform table, then the team table. A name it does not find is *red*: a cell of page 2 that a
  person fills, or the draft stays with the model.
* :func:`standin_files` writes the stand-in headers and ``sil_stubs.c`` of a resolution without red names.

Everything here is deterministic and asks no model; nothing is sent anywhere. The stand-ins are platform code
generated for one firmware: the firmware's files are not changed.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Mapping, Optional, Sequence

import yaml

ROOT = Path(__file__).resolve().parents[1]
TABLES_DIR = ROOT / "dut" / "adapter_tables"
TABLE_SCHEMA = "bms_sils.adapter_table/1"
TEAM_SCHEMA = "bms_sils.adapter_rows/1"
#: the generated files of the stand-ins (the stand-in of every missing vendor header includes SDK_HEADER)
SDK_HEADER, GLUE_HEADER, STUBS_FILE = "sil_sdk.h", "sil_glue.h", "sil_stubs.c"
REVIEW_MARKS = ("right", "unsure", "wrong")
SOURCES = ("platform", "team")

#: the operations of each kind of row, with the fields each needs ("a|b": one of the two) and those it may have
KIND_OPS = {
    "constant": {None: ((), ("returns", "sets", "requires", "error"))},
    "translate": {
        "pin_write": (("port", "pins|pin", "level"), ("requires",)),
        "pin_read": (("port", "pins|pin", "returns"), ("requires", "error")),
        "pin_toggle": (("port", "pins|pin"), ("requires",)),
        "pin_config": (("port", "pins|pin", "output", "edges"), ("initial", "returns", "requires", "error")),
        "bus_read": (("address7", "command", "data", "size", "ok", "error"), ("requires",)),
        "bus_write": (("address7", "command", "data", "size", "ok", "error"), ("requires",)),
        "tick_ms": ((), ()),
    },
    "callback": {
        "call": (("call",), ("returns", "requires", "error")),
        "pin_edges": (("port", "pins|pin", "edges"), ("requires",)),
        "timer_start": (("period_us", "trampoline", "argument", "event", "store", "returns", "error"), ("requires",)),
        "timer_stop": (("store",), ("returns", "requires", "error")),
    },
    "body": {None: (("body",), ())},
}
ROW_KEYS = {"name", "prototype", "kind", "op", "needs", "note", "review", "by", "utc", "origin"}
#: fields whose value is one C expression (``requires`` and ``sets`` are lists), and those that name a helper
EXPRESSION_FIELDS = ("requires", "error", "returns", "port", "pins", "pin", "level", "output", "edges", "initial",
                     "address7", "command", "data", "size", "ok", "period_us", "argument", "event")
LVALUE_FIELDS = ("store",)
STATEMENT_FIELDS = ("sets", "call")
HELPER_FIELDS = ("trampoline",)
#: the words of C and of <stdint.h>/<stdbool.h>/<stddef.h> an expression may use besides the names of its table
C_WORDS = frozenset({
    "NULL", "true", "false", "sizeof", "unsigned", "signed", "int", "char", "short", "long", "float", "double", "void",
    "const", "volatile", "struct", "enum", "bool", "_Bool", "size_t", "uintptr_t", "intptr_t",
    "uint8_t", "uint16_t", "uint32_t", "uint64_t", "int8_t", "int16_t", "int32_t", "int64_t"})
#: the constants of the platform part sim_mcu an expression may use
PART_WORDS = frozenset({"SIM_MCU_EDGE_RISING", "SIM_MCU_EDGE_FALLING", "SIM_MCU_EDGE_BOTH", "SIM_MCU_PINS",
                        "SIM_MCU_PORTS"})
#: what an operation gives an expression of its row besides the parameters (pin_read: the level read, 0 or 1)
PLACEHOLDERS = {"pin_read": frozenset({"sil_level"})}
#: what a pin event hands to the expression of the table's pin_events
EVENT_WORDS = frozenset({"port", "pin", "edge"})
#: words no expression of a row may name, whatever its table declares: the inputs and the configuration of the
#: contract, and the platform parts that hold the state of the pack (a row reaches a part only through its operation)
FORBIDDEN_WORDS = re.compile(r"\b(thresholds|delays|max_group_voltage_v|min_group_voltage_v|pack_current_a|"
                             r"temperature_c|count_in|tripped_in|count_out|tripped_out|bms_dut_\w+|VGauge_\w+|"
                             r"VAfeCore_\w+|GaugeSmbus_\w+|SimMcu_\w+)\b")

_PROTOTYPE = re.compile(r"^\s*(?P<ret>[^()]*?[\w*])\s*\b(?P<name>[A-Za-z_]\w*)\s*\((?P<params>.*)\)\s*$", re.S)
_DEFINE = re.compile(r"(?m)^[ \t]*#[ \t]*define[ \t]+(\w+)")
_TYPEDEF_STRUCT_END = re.compile(r"\}\s*(\w+)\s*;")
_TYPEDEF_SIMPLE = re.compile(r"\btypedef\s+(?!struct\b|enum\b|union\b)[^;{}()]*?\b(\w+)\s*;")
_TYPEDEF_FNPTR = re.compile(r"\btypedef\s+[^;{}]*?\(\s*\*\s*(\w+)\s*\)")
_ENUM_BODY = re.compile(r"\benum\b[^{;]*\{([^}]*)\}")
_EXTERN = re.compile(r"\bextern\s+[^;()]*?\b(\w+)\s*(?:\[[^\]]*\]\s*)?;")
_FUNCTION_DEF = re.compile(r"(?m)^[ \t]*(?:static[ \t]+)?[A-Za-z_][\w \t*]*?\b(\w+)[ \t]*\(([^;{}]*)\)\s*\{")
_STRUCT = re.compile(r"\btypedef\s+struct\b[^{;]*\{")


class RulesError(Exception):
    """A table or a team table cannot be used; ``str(e)`` says which and why in one English sentence."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _without_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)


# ------------------------------------------------------------------------------------------------ C text helpers
def parse_prototype(text: str) -> dict:
    """{"returns", "name", "params": [{"type", "name"}]} of one C prototype without its ``;``. RulesError for a
    prototype this module cannot read (a parameter without a name, a function pointer parameter, variadic)."""
    m = _PROTOTYPE.match(" ".join(str(text).split()))
    if not m:
        raise RulesError(f"the prototype {text!r} cannot be read")
    params = []
    raw = m.group("params").strip()
    if raw not in ("", "void"):
        for part in raw.split(","):
            part = part.strip()
            pm = re.match(r"^(?P<type>.*?[\w*\s])\s*\b(?P<name>[A-Za-z_]\w*)\s*(?P<array>\[[^\]]*\])?$", part)
            if not pm or "(" in part or part == "..." or not pm.group("type").strip():
                raise RulesError(f"the parameter {part!r} of {m.group('name')} cannot be read")
            params.append({"type": (pm.group("type").strip() + (" *" if pm.group("array") else "")).replace("* *", "**"),
                           "name": pm.group("name")})
    return {"returns": " ".join(m.group("ret").split()), "name": m.group("name"), "params": params}


def identifiers(expression: str) -> set:
    """The names an expression uses, without the members after ``.`` or ``->``."""
    text = _without_comments(str(expression))
    names = set()
    for m in re.finditer(r"[A-Za-z_]\w*", text):
        before = text[:m.start()]
        if re.search(r"(?:\.|->)\s*$", before) or re.search(r"\d$", before):
            continue
        names.add(m.group(0))
    return names


def declared_names(text: str) -> set:
    """The names a C text of declarations defines: macros, typedefs, enumerators, extern objects, functions."""
    code = _without_comments(text)
    names = set(_DEFINE.findall(code))
    names |= set(_TYPEDEF_STRUCT_END.findall(code)) | set(_TYPEDEF_SIMPLE.findall(code)) | set(_TYPEDEF_FNPTR.findall(code))
    for body in _ENUM_BODY.findall(code):
        names |= {m.group(1) for m in re.finditer(r"(?:^|,)\s*([A-Za-z_]\w*)", body)}
    names |= set(_EXTERN.findall(code))
    names |= {m.group(1) for m in _FUNCTION_DEF.finditer(code) if m.group(1) not in ("if", "for", "while", "switch")}
    names |= set(re.findall(r"(?m)^[ \t]*(?:static[ \t]+|extern[ \t]+)?[A-Za-z_][\w \t*]*?\b(\w+)[ \t]*\([^;{}()]*\)\s*;", code))
    return names


def struct_members(text: str) -> dict:
    """{typedef name: [member, ...]} of every ``typedef struct ... { ... } Name;`` of a C text."""
    code = _without_comments(text)
    out = {}
    for m in _STRUCT.finditer(code):
        depth, i = 1, m.end()
        while i < len(code) and depth:
            depth += {"{": 1, "}": -1}.get(code[i], 0)
            i += 1
        body = code[m.end():i - 1]
        tail = re.match(r"\s*(\w+)\s*;", code[i:])
        if not tail:
            continue
        members = []
        for decl in re.sub(r"\{[^{}]*\}", " ", body).split(";"):
            decl = decl.strip()
            if not decl:
                continue
            fn = re.search(r"\(\s*\*\s*(\w+)\s*\)", decl)
            name = fn.group(1) if fn else (re.findall(r"([A-Za-z_]\w*)\s*(?:\[[^\]]*\]\s*)*$", decl) or [None])[0]
            if name:
                members.append(name)
        out[tail.group(1)] = members
    return out


def defined_functions(texts: Mapping[str, str]) -> set:
    """The names of the functions the C files of ``texts`` define (a body, not only a prototype)."""
    names = set()
    for path, text in texts.items():
        if path.lower().endswith(".c"):
            names |= {m.group(1) for m in _FUNCTION_DEF.finditer(_without_comments(text))
                      if m.group(1) not in ("if", "for", "while", "switch", "return", "sizeof")}
    return names


# ------------------------------------------------------------------------------------------------ tables
@dataclass
class Declaration:
    id: str
    text: str
    provides: tuple = ()
    pattern: Optional[re.Pattern] = None
    needs: tuple = ()
    always: bool = False
    source: str = "platform"

    def instance(self, name: str) -> str:
        """The text of a pattern declaration for one name: ``{0}`` is the name, ``{1}``... its groups."""
        m = self.pattern.fullmatch(name)
        text = self.text
        for k, value in enumerate([name, *m.groups()]):
            text = text.replace("{" + str(k) + "}", value or "")
        return text


@dataclass
class Table:
    """A platform table, or the rows of a team table on top of one (``merged``)."""
    sdk: str
    title: str
    path: str
    sha256: str
    headers: list
    pins: dict
    pin_events: list
    declarations: list
    helpers: list
    rows: dict
    team: Optional[dict] = None             # {"path", "sha256", "rows": {name: row}} of the team table merged in
    names: set = field(default_factory=set)  # every name the declarations and the helpers define

    def declaration_for(self, name: str) -> Optional[Declaration]:
        for d in self.declarations:
            if name in d.provides:
                return d
        for d in self.declarations:
            if d.pattern is not None and d.pattern.fullmatch(name):
                return d
        return None

    def declaration(self, ident: str) -> Declaration:
        for d in self.declarations:
            if d.id == ident:
                return d
        raise RulesError(f"the table {self.sdk!r} has no declaration {ident!r}")

    def stands_in_for(self, header: str) -> bool:
        name = PurePosixPath(header).name
        return any(rx.search(name) for rx in self.headers)

    def structs(self) -> dict:
        out = {}
        for d in self.declarations:
            if d.pattern is None:
                out.update(struct_members(d.text))
        return out


def _declarations(items, source: str, where: str) -> list:
    out, seen = [], set()
    for item in items or []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(item.get("text"), str):
            raise RulesError(f"{where}: a declaration needs an id and a text")
        if item["id"] in seen:
            raise RulesError(f"{where}: the declaration {item['id']!r} is given twice")
        seen.add(item["id"])
        if not all(isinstance(n, str) for n in item.get("provides") or ()):
            raise RulesError(f"{where}: the declaration {item['id']!r} provides a name that is no text (write true, false, null, "
                             "yes and no in quotes)")
        pattern = item.get("pattern")
        out.append(Declaration(id=item["id"], text=item["text"], provides=tuple(item.get("provides") or ()),
                               pattern=re.compile(pattern) if pattern else None, needs=tuple(item.get("needs") or ()),
                               always=bool(item.get("always")), source=source))
    return out


def _read_yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise RulesError(f"{path.name} cannot be read ({e})") from None
    if not isinstance(data, dict):
        raise RulesError(f"{path.name} is no table")
    return data


def load_table(sdk_or_path) -> Table:
    """The platform table of an SDK name (``dut/adapter_tables/<sdk>.yaml``) or of a path. Every row is checked
    (:func:`check_row`); RulesError for a table with a row or a declaration that is not accepted."""
    path = Path(sdk_or_path)
    if not path.suffix:
        path = TABLES_DIR / f"{sdk_or_path}.yaml"
    data = _read_yaml(path)
    if data.get("schema") != TABLE_SCHEMA:
        raise RulesError(f"{path.name} is not a table of the schema {TABLE_SCHEMA}")
    declarations = _declarations(data.get("declarations"), "platform", path.name)
    helpers = []
    for h in data.get("helpers") or []:
        if not isinstance(h, dict) or not isinstance(h.get("id"), str) or not isinstance(h.get("text"), str):
            raise RulesError(f"{path.name}: a helper needs an id and a text")
        helpers.append({"id": h["id"], "for": tuple(h.get("for") or ()), "text": h["text"],
                        "start": h.get("start") or "", "source": "platform"})
    try:
        rel = path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        rel = path.name
    table = Table(sdk=str(data.get("sdk") or path.stem), title=str(data.get("title") or path.stem), path=rel,
                  sha256=_sha256(path.read_bytes()), headers=[re.compile(h) for h in data.get("headers") or []],
                  pins=dict(data.get("pins") or {}), pin_events=list(data.get("pin_events") or []),
                  declarations=declarations, helpers=helpers, rows={})
    _index_names(table)
    for item in data.get("functions") or []:
        row = dict(item, source="platform")
        problem = check_row(row, table)
        if problem:
            raise RulesError(f"{path.name}: {problem}")
        if row["name"] in table.rows:
            raise RulesError(f"{path.name}: the function {row['name']!r} has two rows")
        table.rows[row["name"]] = row
    for d in table.declarations:
        for need in d.needs:
            if table.declaration(need).pattern is not None:
                raise RulesError(f"{path.name}: the declaration {d.id!r} needs the pattern {need!r}; a need is a "
                                 "declaration without a pattern")
    return table


def _index_names(table: Table) -> None:
    names = set()
    for d in table.declarations:
        names |= set(d.provides) | (declared_names(d.text) if d.pattern is None else set())
    for h in table.helpers:
        names |= declared_names(h["text"])
    table.names = names


def platform_tables() -> list:
    """Every platform table of dut/adapter_tables, in the order of their names."""
    return [load_table(p) for p in sorted(TABLES_DIR.glob("*.yaml"))]


def choose_table(missing_headers: Sequence[str], tables: Optional[Sequence[Table]] = None) -> Optional[Table]:
    """The platform table that stands in for the most of the missing vendor headers (at least one), or None."""
    best, best_count = None, 0
    for table in tables if tables is not None else platform_tables():
        count = sum(1 for h in missing_headers if table.stands_in_for(h))
        if count > best_count:
            best, best_count = table, count
    return best


def with_team_rows(table: Table, team_path) -> Table:
    """``table`` with the rows and declarations of the team table at ``team_path`` (when it exists) behind its own:
    a name of the platform table keeps its platform row. A team row is checked like a platform row; one that is not
    accepted, one marked ``wrong`` and a ``body`` row not marked ``right`` are kept out (``team["refused"]`` says
    why). RulesError for a team table of another SDK or another schema."""
    path = Path(team_path)
    merged = Table(**{k: (list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v)
                      for k, v in table.__dict__.items()})
    if not path.is_file():
        return merged
    data = _read_yaml(path)
    if data.get("schema") != TEAM_SCHEMA or str(data.get("sdk")) != table.sdk:
        raise RulesError(f"{path.name} is not a team table of the schema {TEAM_SCHEMA} for {table.sdk!r}")
    own = {d.id for d in table.declarations}
    for d in _declarations(data.get("declarations"), "team", path.name):
        if d.id not in own:
            merged.declarations.append(d)
    _index_names(merged)
    kept, refused = {}, {}
    for item in data.get("rows") or []:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        name = item["name"]
        if name in table.rows:
            continue
        review = item.get("review")
        row = dict(item, source="team")
        problem = check_row(row, merged)
        if problem:
            refused[name] = problem
        elif review not in REVIEW_MARKS:
            refused[name] = f"the row of {name} has no review mark ({', '.join(REVIEW_MARKS)})"
        elif review == "wrong":
            refused[name] = f"a person marked the row of {name} wrong"
        elif row["kind"] == "body" and review != "right":
            refused[name] = f"the body of {name} counts only when a person marked it right"
        else:
            kept[name] = row
    merged.rows.update(kept)
    merged.team = {"path": path.as_posix(), "sha256": _sha256(path.read_bytes()), "rows": sorted(kept),
                   "refused": refused}
    return merged


def team_table_path(folder, sdk: str) -> Path:
    """The team table of an SDK in ``folder`` (the app keeps them in runs/ui/adapter_rows)."""
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", str(sdk)):
        raise RulesError(f"{sdk!r} is no name of an SDK")
    return Path(folder) / f"{sdk}.yaml"


def _write_team_table(path: Path, sdk: str, declarations: list, rows: list) -> None:
    data = {"schema": TEAM_SCHEMA, "sdk": sdk,
            "note": "Rows people on this PC picked or checked on page 2 (bms_core/adapter_rules.py); not in git.",
            "declarations": declarations, "rows": sorted(rows, key=lambda r: r["name"])}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=False, width=118), encoding="utf-8",
                   newline="\n")
    tmp.replace(path)


def _team_data(path: Path, sdk: str) -> tuple:
    if not path.is_file():
        return [], []
    data = _read_yaml(path)
    if data.get("schema") != TEAM_SCHEMA or str(data.get("sdk")) != sdk:
        raise RulesError(f"{path.name} is not a team table of the schema {TEAM_SCHEMA} for {sdk!r}")
    return list(data.get("declarations") or []), [r for r in data.get("rows") or [] if isinstance(r, dict)]


def record_team_row(path, table: Table, row: dict, *, review: str, by: str, utc: str, origin: str = "picked") -> dict:
    """Keep ``row`` (the row of one function, as a platform table writes it) in the team table at ``path``, with its
    review mark, who gave it, when (``utc``, ISO 8601) and where it came from (``origin``: "picked" on page 2, or
    "model" for the body of one function a model wrote). A row of the same name is replaced. The row is checked
    against ``table`` first: RulesError when it is not accepted, when ``table`` has a row of that name itself, or for a
    review mark that is none of REVIEW_MARKS. Returns the row as kept."""
    if review not in REVIEW_MARKS:
        raise RulesError(f"the review mark {review!r} is none of {', '.join(REVIEW_MARKS)}")
    if not str(by).strip():
        raise RulesError("a team row needs the name of the person who gives it")
    name = row.get("name")
    if name in table.rows and table.rows[name].get("source") == "platform":
        raise RulesError(f"the platform table {table.sdk!r} has a row of {name} itself")
    kept = {k: v for k, v in row.items() if k != "source"}
    kept.update(review=review, by=str(by).strip(), utc=str(utc), origin=str(origin))
    problem = check_row(dict(kept, source="team"), table)
    if problem:
        raise RulesError(problem)
    target = Path(path)
    declarations, rows = _team_data(target, table.sdk)
    _write_team_table(target, table.sdk, declarations, [r for r in rows if r.get("name") != name] + [kept])
    return kept


def mark_team_row(path, sdk: str, name: str, *, review: str, by: str, utc: str) -> dict:
    """Give the team row of ``name`` a new review mark (who and when with it). RulesError without such a row."""
    if review not in REVIEW_MARKS:
        raise RulesError(f"the review mark {review!r} is none of {', '.join(REVIEW_MARKS)}")
    target = Path(path)
    declarations, rows = _team_data(target, sdk)
    for r in rows:
        if r.get("name") == name:
            r.update(review=review, by=str(by).strip(), utc=str(utc))
            _write_team_table(target, sdk, declarations, rows)
            return r
    raise RulesError(f"the team table {target.name} has no row of {name}")


# ------------------------------------------------------------------------------------------------ the check of a row
def _fields(row: dict) -> tuple:
    kind, op = row.get("kind"), row.get("op")
    if kind not in KIND_OPS:
        return None, f"the row of {row.get('name')} has the kind {kind!r}; the kinds are {', '.join(KIND_OPS)}"
    ops = KIND_OPS[kind]
    if op not in ops:
        names = ", ".join(str(o) for o in ops if o) or "none"
        return None, f"the row of {row.get('name')} has the operation {op!r}; {kind} has {names}"
    return ops[op], None


def check_row(row: dict, table: Table) -> Optional[str]:
    """None when a row may generate a stand-in, else one sentence: a field it lacks or does not know, a prototype that
    cannot be read, or an expression that names something besides the function's parameters, the names of the table,
    the words of C, the constants of sim_mcu and the placeholder of its operation (a word of the contract or a call of
    a platform part is never accepted)."""
    name = row.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_]\w*", name):
        return f"a row has the name {name!r}"
    spec, problem = _fields(row)
    if problem:
        return problem
    required, optional = spec
    try:
        sig = parse_prototype(row.get("prototype", ""))
    except RulesError as e:
        return f"the row of {name}: {e}"
    if sig["name"] != name:
        return f"the row of {name} has the prototype of {sig['name']}"
    given = set(row) - ROW_KEYS - {"source"}
    allowed_fields = {f for r in required for f in r.split("|")} | set(optional)
    for r in required:
        if not any(f in row for f in r.split("|")):
            return f"the row of {name} lacks {' or '.join(r.split('|'))}"
    unknown = sorted(given - allowed_fields)
    if unknown:
        return f"the row of {name} has the field {unknown[0]!r}, which {row['kind']}/{row.get('op')} does not take"
    void = sig["returns"] == "void"
    if not void and row["kind"] == "constant" and "returns" not in row:
        return f"the row of {name} returns {sig['returns']} and gives no value (returns)"
    if not void and row.get("requires") and "error" not in row and row.get("op") not in ("bus_read", "bus_write"):
        return f"the row of {name} has requirements and no value for when one fails (error)"
    if row["kind"] == "body":
        return _check_body(row, sig)
    words = {p["name"] for p in sig["params"]} | table.names | C_WORDS | PART_WORDS | PLACEHOLDERS.get(row.get("op"), set())
    helpers = {n for h in table.helpers for n in declared_names(h["text"])}
    for f in EXPRESSION_FIELDS + LVALUE_FIELDS + STATEMENT_FIELDS + HELPER_FIELDS:
        if f not in row:
            continue
        values = row[f] if isinstance(row[f], list) else [row[f]]
        if f in ("requires", "sets") and not isinstance(row[f], list):
            return f"the row of {name}: {f} is a list"
        for value in values:
            text = str(value)
            if re.search(r"[;{}]|\"|'|#", text):
                return f"the row of {name}: {f} {text!r} is not one expression"
            if FORBIDDEN_WORDS.search(text):
                return (f"the row of {name}: {f} {text!r} names {FORBIDDEN_WORDS.search(text).group(1)}, which a row "
                        "never names")
            if f in HELPER_FIELDS:
                if text not in helpers:
                    return f"the row of {name}: {f} {text!r} is no helper of the table"
                continue
            if f == "sets" and not re.fullmatch(r"\s*[A-Za-z_][\w.\->\[\] ]*?\s=\s[^=].*", text):
                return f"the row of {name}: sets {text!r} is not one assignment"
            if f == "store" and not re.fullmatch(r"\s*[A-Za-z_][\w.\->\[\] ]*\s*", text):
                return f"the row of {name}: store {text!r} is no place to keep a value"
            extra = helpers if f == "call" else set()
            unknown = sorted(identifiers(text) - words - extra)
            if unknown:
                return (f"the row of {name}: {f} {text!r} names {unknown[0]}, which is neither a parameter of {name} "
                        "nor a name of the table")
    return None


def _check_body(row: dict, sig: dict) -> Optional[str]:
    body = str(row.get("body") or "")
    if not body.strip() or not body.isascii():
        return f"the body of {row['name']} is empty or not ASCII"
    code = _without_comments(body)
    if re.search(r"#\s*(include|pragma|define)|__pragma|_Pragma", code):
        return f"the body of {row['name']} has a preprocessor line"
    hit = re.search(r"\b(thresholds|delays|max_group_voltage_v|min_group_voltage_v|pack_current_a|temperature_c|"
                    r"count_in|tripped_in|count_out|tripped_out|bms_dut_\w+|VGauge_\w+|VAfeCore_\w+)\b", code)
    if hit:
        return f"the body of {row['name']} names {hit.group(1)}, which a row never names"
    if re.search(r"\b(system|popen|_popen|fopen|freopen|malloc|calloc|realloc|free|printf|puts|getenv)\s*\(", code):
        return f"the body of {row['name']} calls something a stand-in never calls"
    if sig["returns"] != "void" and not re.search(r"\breturn\b", code):
        return f"the body of {row['name']} returns {sig['returns']} and has no return"
    return None


# ------------------------------------------------------------------------------------------------ resolution
@dataclass
class Resolution:
    """What a firmware needs and what the tables give for it. ``red`` lists every name without an answer."""
    table: Table
    headers: list                  # [{"name", "standin"}]
    functions: list                # [{"name", "calls", "where", "source", "kind", "op", "declaration"}]
    names: list                    # [{"name", "what", "uses", "where", "source", "declaration"}]
    members: list                  # [{"type", "member", "uses", "ok"}]
    red: list                      # [{"what", "name", "where", "why"}]
    instances: dict = field(default_factory=dict)   # pattern declaration id -> sorted names

    def summary(self) -> dict:
        return {"sdk": self.table.sdk, "table": {"path": self.table.path, "sha256": self.table.sha256},
                "team": None if self.table.team is None else {k: self.table.team[k] for k in ("path", "sha256", "rows")},
                "headers": self.headers, "functions": self.functions, "names": self.names, "members": self.members,
                "red": self.red}


def resolve(needs: dict, table: Table) -> Resolution:
    """Look every name of ``needs`` (bms_core.adapter_surface.library_needs) up in ``table`` (a platform table,
    with_team_rows for the team's rows behind it)."""
    red = []
    headers = []
    for h in needs.get("missing_headers") or []:
        ok = table.stands_in_for(h)
        headers.append({"name": h, "standin": ok})
        if not ok:
            red.append({"what": "header", "name": h, "where": [],
                        "why": f"the table {table.sdk!r} stands in for no header of that name"})
    instances: dict = {}

    def note_instance(d: Declaration, name: str) -> None:
        if d.pattern is not None:
            instances.setdefault(d.id, set()).add(name)

    functions = []
    for f in needs.get("functions") or []:
        name = f["name"]
        row = table.rows.get(name)
        decl = None if row else table.declaration_for(name)
        entry = {"name": name, "calls": f.get("calls", 0), "where": list(f.get("where") or []),
                 "source": row["source"] if row else (decl.source if decl else None),
                 "kind": row["kind"] if row else ("declaration" if decl else None),
                 "op": row.get("op") if row else None, "declaration": decl.id if decl else None}
        if decl:
            note_instance(decl, name)
        if row is None and decl is None:
            why = (table.team or {}).get("refused", {}).get(name) or f"no row of the table {table.sdk!r} or of the team"
            red.append({"what": "function", "name": name, "where": entry["where"], "why": why})
        functions.append(entry)
    names = []
    for what, key in (("type", "types"), ("identifier", "identifiers")):
        for n in needs.get(key) or []:
            decl = table.declaration_for(n["name"])
            if decl:
                note_instance(decl, n["name"])
            else:
                red.append({"what": what, "name": n["name"], "where": list(n.get("where") or []),
                            "why": f"no declaration of the table {table.sdk!r} gives it"})
            names.append({"name": n["name"], "what": what, "uses": n.get("uses", 0), "where": list(n.get("where") or []),
                          "source": decl.source if decl else None, "declaration": decl.id if decl else None})
    structs = table.structs()
    members = []
    for m in needs.get("members") or []:
        ok = m["member"] in structs.get(m["type"], ())
        members.append({"type": m["type"], "member": m["member"], "uses": m.get("uses", 0), "ok": ok})
        if not ok and table.declaration_for(m["type"]) is not None:
            red.append({"what": "member", "name": f"{m['type']}.{m['member']}", "where": [],
                        "why": f"the declaration of {m['type']} in the table {table.sdk!r} has no member {m['member']}"})
    return Resolution(table=table, headers=headers, functions=functions, names=names, members=members, red=red,
                      instances={k: sorted(v) for k, v in instances.items()})


# ------------------------------------------------------------------------------------------------ generation
def _declaration_order(res: Resolution) -> list:
    """[(Declaration, [names] or None)] in the order they are written: the needs of a declaration before it, else
    the order of the table."""
    table = res.table
    wanted = {d.id for d in table.declarations if d.always}
    for f in res.functions:
        row = table.rows.get(f["name"])
        if row:
            wanted |= set(row.get("needs") or ())
        if f["declaration"]:
            wanted.add(f["declaration"])
    wanted |= {n["declaration"] for n in res.names if n["declaration"]}
    wanted |= set(res.instances)
    order, done = [], set()

    def visit(ident: str, trail: tuple) -> None:
        if ident in done:
            return
        if ident in trail:
            raise RulesError(f"the declarations {' -> '.join(trail + (ident,))} of the table {table.sdk!r} need each other")
        d = table.declaration(ident)
        for need in d.needs:
            visit(need, trail + (ident,))
        done.add(ident)
        order.append((d, res.instances.get(ident) if d.pattern is not None else None))

    for d in table.declarations:
        if d.id in wanted:
            visit(d.id, ())
    return order


def _guard(path: str) -> str:
    return "SIL_" + re.sub(r"[^A-Za-z0-9]", "_", path).upper() + "_"


def _comment(text: str, width: int = 112) -> str:
    """A C block comment of ``text``, wrapped, with an empty line after it."""
    import textwrap
    return "/*\n" + "".join(f" * {line}\n" for line in textwrap.wrap(text, width)) + " */\n"


def _indent(text: str, by: str = "") -> str:
    return "".join((by + line).rstrip() + "\n" for line in text.rstrip("\n").splitlines())


def _rows_used(res: Resolution) -> list:
    return [res.table.rows[f["name"]] for f in res.functions if f["name"] in res.table.rows]


def _helpers_used(res: Resolution, declarations: Sequence[str]) -> list:
    used_rows = {r["name"] for r in _rows_used(res)}
    return [h for h in res.table.helpers if set(h["for"]) & (set(declarations) | used_rows)]


def _pin_event(res: Resolution, firmware_functions: set, helpers: Sequence[dict]) -> Optional[dict]:
    """The entry of the table's pin_events for this firmware, with the calls it makes ({"rising", "falling",
    "any"}: [C call]); None when a pin edge calls nothing."""
    names = [h["name"] for h in res.headers]
    helper_ids = {h["id"] for h in helpers}
    for entry in res.table.pin_events:
        if not any(re.search(entry.get("header", ".*"), PurePosixPath(n).name) for n in names):
            continue
        if entry.get("helper") and entry["helper"] not in helper_ids:
            return None
        calls = {}
        for edge in ("rising", "falling", "any"):
            fn = entry.get(edge)
            if not fn:
                continue
            if entry.get("firmware") and fn not in firmware_functions:
                continue
            calls[edge] = f"{fn}({entry.get('argument', 'port, pin, edge')})"
        return {"calls": calls, "entry": entry}
    return None


def _call_args(sig: dict) -> str:
    return ", ".join(f"{p['type']} {p['name']}".replace("* ", "*") for p in sig["params"]) or "void"


def _definition_head(sig: dict) -> str:
    return f"{sig['returns']} {sig['name']}({_call_args(sig)})"


def _c(expr) -> str:
    return f"({str(expr).strip()})"


def _stub(row: dict) -> str:
    """The C definition of the stand-in of one row."""
    sig = parse_prototype(row["prototype"])
    void = sig["returns"] == "void"
    kind, op = row["kind"], row.get("op")
    if kind == "body":
        return f"{_definition_head(sig)}\n{{\n{_indent(row['body'], '    ')}}}\n"
    local, code = [], []
    fail = "return;" if void else f"return {row['error']};" if "error" in row else "return;"
    if row.get("requires"):
        cond = " || ".join(f"!{_c(r)}" for r in row["requires"])
        code += [f"if ({cond}) {{", f"    {fail}", "}"]
    single = "pin" in row and "pins" not in row

    def each_pin(statements: Sequence[str], *, value_first: Sequence[str] = ()) -> None:
        if single:
            local[:0] = ["uint32_t sil_port;", "uint32_t sil_pin;"]
            code.extend([f"sil_port = (uint32_t){_c(row['port'])};", f"sil_pin = (uint32_t){_c(row['pin'])};",
                         *value_first, *statements])
        else:
            local[:0] = ["uint32_t sil_port;", "uint32_t sil_pins;", "uint32_t sil_pin;"]
            code.extend([f"sil_port = (uint32_t){_c(row['port'])};", f"sil_pins = (uint32_t){_c(row['pins'])};",
                         *value_first,
                         "for (sil_pin = 0U; sil_pin < SIM_MCU_PINS; ++sil_pin) {",
                         "    if ((sil_pins & (1UL << sil_pin)) != 0UL) {",
                         *[f"        {s}" for s in statements], "    }", "}"])

    if kind == "constant":
        code += [f"{s};" for s in row.get("sets") or []]
        if not void:
            code.append(f"return {row['returns']};")
    elif op == "pin_write":
        local.append("int sil_value;")
        each_pin(["SimMcu_PinWrite(sil_port, sil_pin, sil_value);"],
                 value_first=[f"sil_value = {_c(row['level'])} ? 1 : 0;"])
    elif op == "pin_read":
        local.append("int sil_level = 0;")
        if single:
            each_pin(["sil_level = SimMcu_PinLevel(sil_port, sil_pin);"])
        else:
            each_pin(["if (SimMcu_PinLevel(sil_port, sil_pin) != 0) {", "    sil_level = 1;", "}"])
        code.append(f"return {row['returns']};")
    elif op == "pin_toggle":
        each_pin(["SimMcu_PinWrite(sil_port, sil_pin, (SimMcu_PinLevel(sil_port, sil_pin) != 0) ? 0 : 1);"])
    elif op in ("pin_config", "pin_edges"):
        if op == "pin_config":
            local += ["int sil_output;", "uint32_t sil_edges;"]
            first = [f"sil_output = {_c(row['output'])} ? 1 : 0;", f"sil_edges = (uint32_t){_c(row['edges'])};"]
            statements = ["SimMcu_PinConfigure(sil_port, sil_pin, sil_output, sil_edges);"]
            if "initial" in row:
                local.append("int sil_initial;")
                first.append(f"sil_initial = {_c(row['initial'])} ? 1 : 0;")
                statements += ["if (sil_output != 0) {", "    SimMcu_PinWrite(sil_port, sil_pin, sil_initial);", "}"]
        else:
            local.append("uint32_t sil_edges;")
            first = [f"sil_edges = (uint32_t){_c(row['edges'])};"]
            statements = ["SimMcu_PinEdges(sil_port, sil_pin, sil_edges);"]
        each_pin(statements, value_first=first)
        if not void:
            code.append(f"return {row['returns']};")
    elif op in ("bus_read", "bus_write"):
        call = "GaugeSmbus_Read" if op == "bus_read" else "GaugeSmbus_Write"
        code.append(f"return ({call}((uint8_t){_c(row['address7'])}, (uint8_t){_c(row['command'])}, {_c(row['data'])}, "
                    f"(uint32_t){_c(row['size'])}) == GAUGE_SMBUS_OK) ? {row['ok']} : {row['error']};")
    elif op == "tick_ms":
        code.append(f"return ({sig['returns']})SimMcu_TickMs();")
    elif op == "call":
        code.append(f"{row['call']};")
        if not void:
            code.append(f"return {row['returns']};")
    elif op == "timer_start":
        store = str(row["store"]).strip()
        code += [f"if ({store} > 0) {{", f"    SimMcu_TimerStop({store} - 1);", "}",
                 f"{store} = SimMcu_TimerStart((uint32_t){_c(row['period_us'])}, {row['trampoline']}, "
                 f"(void *){_c(row['argument'])}, (uint32_t){_c(row['event'])}) + 1;",
                 f"return ({store} > 0) ? {row['returns']} : {row['error']};"]
    elif op == "timer_stop":
        store = str(row["store"]).strip()
        code += [f"if ({store} > 0) {{", f"    SimMcu_TimerStop({store} - 1);", f"    {store} = 0;", "}"]
        if not void:
            code.append(f"return {row['returns']};")
    else:                                          # check_row lets no other operation through
        raise RulesError(f"the row of {row['name']} has the operation {op!r}")
    used = identifiers(" ".join(local + code))
    unused = [f"(void){p['name']};" for p in sig["params"] if p["name"] not in used]
    body = local + unused + code
    return f"{_definition_head(sig)}\n{{\n" + "".join(f"    {line}\n" for line in body) + "}\n"


def standin_files(res: Resolution, firmware_texts: Mapping[str, str]) -> list:
    """The stand-ins of a resolution as files of a draft ([{"path", "purpose", "content"}]): GLUE_HEADER (the
    platform side), SDK_HEADER (the declarations and prototypes the firmware uses, in the order they need each
    other), one header for every missing vendor header (it includes SDK_HEADER) and STUBS_FILE (one function per
    row, the helpers of the table, the pin events and SilSdk_Start). ``firmware_texts`` maps the paths of the
    firmware's files to their text: a pin event calls a callback of the firmware only when the firmware defines it.
    RulesError while names are red."""
    if res.red:
        first = res.red[0]
        raise RulesError(f"{len(res.red)} name(s) have no answer in the tables, the first {first['what']} "
                         f"{first['name']}: {first['why']}")
    table = res.table
    order = _declaration_order(res)
    team_note = (f" and the rows of the team table {PurePosixPath(table.team['path']).name}"
                 if table.team and table.team["rows"] else "")
    lines = [_comment(f"Stand-in declarations of the {table.title} for the PC build of this firmware: only what the "
                      f"firmware uses. Written by the platform from its table \"{table.sdk}\" ({table.path}){team_note}; "
                      "nothing is copied from the vendor's headers."),
             f"#ifndef {_guard(SDK_HEADER)}", f"#define {_guard(SDK_HEADER)}", ""]
    for d, names in order:
        if names is None:
            lines.append(_indent(d.text))
        else:
            lines.append("".join(_indent(d.instance(n)) for n in names))
    rows = _rows_used(res)
    if rows:
        lines.append("/* the functions the firmware calls */")
        lines += [f"{_definition_head(parse_prototype(r['prototype']))};" for r in rows]
        lines.append("")
    lines += [f"#endif /* {_guard(SDK_HEADER)} */", ""]
    files = [{"path": SDK_HEADER, "purpose": f"the declarations of the {table.title} that the firmware uses (table "
                                             f"{table.sdk})", "content": "\n".join(lines)}]
    for h in res.headers:
        g = _guard(h["name"])
        files.append({"path": h["name"], "purpose": f"stand-in of the vendor header {h['name']}: includes {SDK_HEADER}",
                      "content": f"/* Stand-in of the vendor header {h['name']} for the PC build (table {table.sdk}). */\n"
                                 f"#ifndef {g}\n#define {g}\n\n#include \"{SDK_HEADER}\"\n\n#endif /* {g} */\n"})
    ids = [d.id for d, _ in order]
    helpers = _helpers_used(res, ids)
    firmware_functions = defined_functions(firmware_texts)
    event = _pin_event(res, firmware_functions, helpers)
    files.append({"path": GLUE_HEADER, "purpose": "the functions the generated files of the adapter call each other by",
                  "content": GLUE_TEXT})
    files.append({"path": STUBS_FILE, "purpose": f"the stand-ins of the {table.title} functions the firmware calls "
                                                 f"(table {table.sdk})",
                  "content": _stubs_text(res, rows, helpers, event)})
    return files


GLUE_TEXT = """\
/*
 * The functions the generated files of a host adapter call each other by (bms_core/adapter_rules.py).
 *   SilSdk_Start        sil_stubs.c: the state of the stand-ins after a reset of the MCU, and its pin events
 *   SilFw_ResetStatics  sil_main.c: the static variables of the main file at their first values
 *   SilFw_Start         sil_main.c: the start-up of main(), up to its endless loop
 *   SilFw_LoopOnce      sil_main.c: one pass of that loop
 */
#ifndef SIL_GLUE_H_
#define SIL_GLUE_H_

void SilSdk_Start(void);
void SilFw_ResetStatics(void);
void SilFw_Start(void);
void SilFw_LoopOnce(void);

#endif /* SIL_GLUE_H_ */
"""


def _stubs_text(res: Resolution, rows: Sequence[dict], helpers: Sequence[dict], event: Optional[dict]) -> str:
    table = res.table
    bus = any(r.get("op") in ("bus_read", "bus_write") for r in rows)
    team = (f" and the rows of the team table {PurePosixPath(table.team['path']).name}"
            if table.team and table.team["rows"] else "")
    out = [_comment(f"Stand-ins of the {table.title} functions this firmware calls, written by the platform from its "
                    f"table \"{table.sdk}\"{team} (bms_core/adapter_rules.py). A stand-in moves its arguments to a "
                    "platform part (sim_mcu: pins, time, timers, pin edges; gauge_smbus: the bytes of the virtual "
                    "gauge) and compares no measurement, threshold or delay."),
           "#include <stddef.h>", "#include <stdint.h>", "", f'#include "{SDK_HEADER}"', f'#include "{GLUE_HEADER}"',
           '#include "sim_mcu.h"']
    if bus:
        out.append('#include "gauge_smbus.h"')
    out.append("")
    for h in helpers:
        out.append(f"/* helper \"{h['id']}\" of the table */")
        out.append(_indent(h["text"]))
    calls = (event or {}).get("calls") or {}
    out.append("/* a pin edge the firmware configured: what the MCU would call for it */")
    out.append("static void sil_pin_event(uint32_t port, uint32_t pin, uint32_t edge, void *argument)\n{")
    body = []
    used = identifiers(" ".join(calls.values()))
    for word in ("port", "pin", "edge", "argument"):
        if word not in used and not (word == "edge" and ("rising" in calls or "falling" in calls)):
            body.append(f"(void){word};")
    if "rising" in calls:
        body += ["if ((edge & SIM_MCU_EDGE_RISING) != 0U) {", f"    {calls['rising']};", "}"]
    if "falling" in calls:
        body += ["if ((edge & SIM_MCU_EDGE_FALLING) != 0U) {", f"    {calls['falling']};", "}"]
    if "any" in calls:
        body.append(f"{calls['any']};")
    out.append("".join(f"    {line}\n" for line in body) + "}\n")
    out.append("void SilSdk_Start(void)\n{")
    starts = [h["start"].strip() for h in helpers if h["start"].strip()]
    out.append("".join(_indent(s, "    ") for s in starts) + "    SimMcu_SetPinEventHandler(sil_pin_event, NULL);\n}\n")
    for r in rows:
        where = "row of the platform" if r["source"] == "platform" else f"row of the team, marked {r.get('review')}"
        what = r["kind"] + (f"/{r['op']}" if r.get("op") else "")
        out.append(f"/* {r['name']}: {what}, {where} */")
        out.append(_stub(r))
    return "\n".join(out).rstrip("\n") + "\n"
