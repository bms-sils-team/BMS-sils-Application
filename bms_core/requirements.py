"""Requirement-set loader and validator.

Loads a YAML requirement set, validates it against the JSON Schema, applies the
semantic rules the schema cannot express, computes derived fields (ticks,
canonical float32 thresholds), and resolves the approval status of each
requirement. The result is the only thing the oracle and the scenario generator
read.

Schema validation is mandatory: without the ``jsonschema`` package the loader
raises instead of skipping the schema rules (fail closed; it is in
requirements.txt).

YAML is read with ``load_yaml``: a mapping that repeats a key is refused
(PyYAML would keep the last value silently, while a reviewer reads the first;
approvals are bound to the parsed content, D-12). Both loaders raise
ValueError "<name>: not valid YAML: ..." for such a file.

Semantic rules (violations mark the requirement ``usable=False`` with a reason;
the oracle then returns INCONCLUSIVE/REQ_INVALID for it instead of judging):

* qualification.time_s / reqset.ts_s must be an integer tick count; if ``ticks``
  is also given it must agree.
* trip and recovery operators must point in opposite directions and the recovery
  threshold must lie on the non-tripping side of the trip threshold.
* threshold units must match the channel (V for COV/CUV, A for OCC/OCD, degC for OT/UT).
* OCD thresholds must be negative; OCC thresholds non-negative.
* a datasheet-derived threshold must cite a document.
* every bound of an applicability range is a finite number (a ``.nan`` or
  ``.inf`` bound has no meaning; ``in_range`` would read it as unbounded, so the
  row would apply everywhere).
* ``status: approved`` requires a matching, dated entry in reqset.approvals.

Ranges (``applicability``): one rule, ``in_range``. A range is closed,
``min <= value <= max``, unless it sets ``max_exclusive: true``, which makes it
half-open, ``min <= value < max`` (printed as ``[min, max)``), so that the
temperature regions of one channel can tile the axis without overlap. The
oracle's applicability guard (bms_core/oracle/applicability.py) uses the same
function.

Approvals (decision D-12; design 8.5). An approval entry covers a requirement
when its ``date`` is set and its ``scope`` glob matches the id, case-sensitively
on every platform (``fnmatch.fnmatchcase``). Only a row with
``status: approved`` is checked:

* an entry bound to the content (``content_sha256``) or to a set version
  (``reqset_version``) approves the row only while it matches: the hash equals
  ``content_sha256`` of the row as written in the file (``canonical_json`` of the
  raw row without its top-level ``status`` and ``approvals``) and the version, when
  given, equals ``reqset.version``. When covering bound entries exist and none
  matches, the approval is stale: the row stays usable with effective status
  ``assumed``, gets the information note "approval stale: content changed since
  <date> (<by>, <role>)" (``LoadedRequirement.notes``, never a problem, never a
  verdict change) and ``approval_stale`` names the entry. An unbound entry never
  rescues a stale bound one;
* with no bound covering entry the rule of schema 1.0 applies: any dated
  covering entry approves (binding ``legacy``);
* ``status: approved`` with no covering entry at all is a problem: the row is
  unusable (effective status ``assumed``).

``LoadedRequirement.approval`` describes the approval in force ({by, role, date,
decision, binding}) or is None. ``RequirementSet.raw_items`` keeps a deep copy of
every row as the YAML gave it, taken of the whole list before the loader writes
any derived field (rows that share a block through a YAML anchor and alias stay
untouched as well), so hashes are taken on the reviewed content only.
``resolve_approval`` applies the same rule to the items of a safety concept
(entries bound by ``concept_version``).

The safety concept itself is loaded with ``load_concept_document``: validated
against requirements/schema/safety_concept.schema.json, fail closed. Neither the
concept nor its loader is ever used by the oracle.
"""

from __future__ import annotations

import copy
import fnmatch
import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_VERSION = "1.1"
SCHEMA_PATH = ROOT / "requirements" / "schema" / "requirement_set.schema.json"
CONCEPT_SCHEMA_PATH = ROOT / "requirements" / "schema" / "safety_concept.schema.json"
JSONSCHEMA_MISSING = "jsonschema is required to load requirement sets and safety concepts (see requirements.txt)"

UNIT_BY_CHANNEL = {"COV": "V", "CUV": "V", "OCC": "A", "OCD": "A", "OT": "degC", "UT": "degC"}
TRIP_OPERATOR_BY_CHANNEL = {"COV": ">=", "CUV": "<=", "OCC": ">=", "OCD": "<=", "OT": ">=", "UT": "<="}
STALE_PREFIX = "approval stale"
#: The range dimensions of ``applicability`` (schema $defs.applicability); ``tiers`` is a list, not a range.
RANGE_DIMENSIONS = ("temperature_c", "ns", "np", "soc", "current_a")


# ----------------------------------------------------------------------------- YAML (repeated keys refused)
class DuplicateKeyError(yaml.constructor.ConstructorError):
    """A YAML mapping that repeats a key."""


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """yaml.SafeLoader that refuses a mapping with a repeated key (PyYAML keeps the last value silently). Keys merged
    in with ``<<`` may still be overridden by an explicit key of the mapping, as YAML allows."""

    def construct_mapping(self, node, deep=False):
        if isinstance(node, yaml.MappingNode):
            seen: dict = {}
            for key_node, _ in node.value:
                if key_node.tag == "tag:yaml.org,2002:merge":
                    continue
                key = self.construct_object(key_node, deep=deep)
                try:
                    first = seen.setdefault(key, key_node)
                except TypeError:                   # an unhashable key: SafeLoader refuses it itself
                    continue
                if first is not key_node:
                    raise DuplicateKeyError("while constructing a mapping", node.start_mark,
                                            f"found the key {key!r} a second time (first on line "
                                            f"{first.start_mark.line + 1})", key_node.start_mark)
        return super().construct_mapping(node, deep=deep)


def load_yaml(text: str) -> Any:
    """yaml.safe_load that refuses a mapping with a repeated key (DuplicateKeyError, a yaml.YAMLError)."""
    return yaml.load(text, Loader=_UniqueKeySafeLoader)  # noqa: S506 - a SafeLoader subclass


@dataclass
class LoadedRequirement:
    data: dict
    usable: bool = True
    problems: list = field(default_factory=list)
    effective_status: str = "assumed"
    # the approval in force: {"by", "role", "date", "decision", "binding": "content_sha256" | "legacy"}, else None
    approval: Optional[dict] = None
    # information that never makes the row unusable and never changes a verdict (e.g. "approval stale: ...")
    notes: list = field(default_factory=list)
    # the covering bound approval entry that no longer matches ({by, role, date, decision, binding, reason, ...})
    approval_stale: Optional[dict] = None

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def kind(self) -> str:
        return self.data["kind"]

    @property
    def channel(self) -> str:
        return self.data["channel"]


@dataclass
class RequirementSet:
    path: Path
    sha256: str
    meta: dict
    requirements: list[LoadedRequirement]
    # id -> deep copy of the row as the YAML gave it, before the loader wrote ticks / canonical_float32 (first row of
    # an id when ids repeat); the input of content_sha256
    raw_items: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.meta["id"]

    @property
    def version(self) -> str:
        return self.meta["version"]

    @property
    def ts_s(self) -> float:
        return float(self.meta["ts_s"])

    def by_id(self, rid: str) -> LoadedRequirement:
        for r in self.requirements:
            if r.id == rid:
                return r
        raise KeyError(rid)

    def trips(self) -> list[LoadedRequirement]:
        return [r for r in self.requirements if r.kind == "trip"]

    def applicable_trips(self, *, temperature_c: Optional[float] = None, np_cells: Optional[int] = None,
                         tier: Optional[str] = None) -> list[LoadedRequirement]:
        """Trip requirements whose applicability covers the given run conditions (ranges by ``in_range``)."""
        out = []
        for r in self.trips():
            app = r.data.get("applicability", {})
            ok = True
            if temperature_c is not None and "temperature_c" in app:
                ok &= in_range(app["temperature_c"], temperature_c)
            if np_cells is not None and "np" in app:
                ok &= in_range(app["np"], np_cells)
            if tier is not None and "tiers" in app:
                ok &= tier in app["tiers"]
            if ok:
                out.append(r)
        return out

    def summary(self) -> dict:
        return {
            "id": self.id, "version": self.version, "sha256": self.sha256, "ts_s": self.ts_s,
            "count": len(self.requirements),
            "usable": sum(r.usable for r in self.requirements),
            "by_status": {s: sum(r.effective_status == s for r in self.requirements)
                          for s in sorted({r.effective_status for r in self.requirements})},
        }


# ----------------------------------------------------------------------------- ranges
def _bound(x: Any) -> Optional[float]:
    if isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def in_range(spec: Optional[dict], value: float) -> bool:
    """The one range rule of the platform: ``min <= value <= max``, or ``min <= value < max`` when the range sets
    ``max_exclusive: true`` (a half-open range, printed as ``[min, max)``). ``None`` (no range) holds for every value;
    a missing bound is unbounded on that side."""
    if spec is None or not isinstance(spec, dict):
        return True
    v = float(value)
    lo, hi = _bound(spec.get("min")), _bound(spec.get("max"))
    if lo is not None and not lo <= v:
        return False
    if hi is not None:
        return v < hi if spec.get("max_exclusive") is True else v <= hi
    return True


# ----------------------------------------------------------------------------- D-12 content hash
def canonical_json(obj: Any) -> str:
    """The canonical JSON text of decision D-12: sorted keys, no whitespace, UTF-8 characters kept. A value JSON cannot
    hold (a YAML date, for example) raises TypeError: quote dates in the YAML."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def content_sha256(item: dict) -> str:
    """sha256 (lower-case hex) of ``canonical_json`` of the item without its own top-level ``status`` and
    ``approvals``; nested keys (``asil.status``, ``expected_outputs.on_invalid_tick.status``, ...) stay hashed. Take it
    on the item as yaml.safe_load gave it (``RequirementSet.raw_items``), before derived fields are added."""
    body = {k: v for k, v in item.items() if k not in ("status", "approvals")}
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------- schema validation (fail closed)
def _validator(schema_path: Path):
    try:
        import jsonschema
    except ImportError:
        raise RuntimeError(JSONSCHEMA_MISSING) from None
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    cls = jsonschema.validators.validator_for(schema, default=jsonschema.Draft202012Validator)
    return cls(schema, format_checker=cls.FORMAT_CHECKER)


def _schema_errors(doc: Any, schema_path: Path) -> list[str]:
    v = _validator(schema_path)
    return [f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message}" for e in v.iter_errors(doc)]


def _schema_validate(doc: dict) -> list[str]:
    """Schema errors of a requirement set (an empty list: valid). Raises RuntimeError without jsonschema."""
    return _schema_errors(doc, SCHEMA_PATH)


def load_concept_document(path: str | Path, schema_path: str | Path = CONCEPT_SCHEMA_PATH) -> tuple[dict, str]:
    """Load a safety-concept YAML document and validate it against its schema (default
    requirements/schema/safety_concept.schema.json). Returns (document, sha256 of the file bytes).

    Fails closed: RuntimeError without jsonschema or without the schema file; ValueError
    "<name>: schema validation failed: ..." for a document the schema rejects (a YAML date where the schema asks for a
    string included) and "<name>: not valid YAML: ..." for a file YAML cannot parse or that repeats a key in a
    mapping (``load_yaml``)."""
    path, schema_path = Path(path), Path(schema_path)
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if not schema_path.is_file():
        raise RuntimeError(f"the safety-concept schema {schema_path} is missing: a concept is never loaded unvalidated")
    try:
        doc = load_yaml(raw.decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        raise ValueError(f"{path.name}: not valid YAML: {e}") from None
    errors = _schema_errors(doc, schema_path)
    if errors:
        raise ValueError(f"{path.name}: schema validation failed:\n  " + "\n  ".join(errors[:20]))
    return doc, sha


# ----------------------------------------------------------------------------- semantic rules
def _float32(x: float) -> float:
    return float(np.float32(x))


def _covering(rid: str, approvals: list[dict]) -> list[dict]:
    """The dated approval entries whose scope glob matches the id, in file order. The match is case-sensitive on every
    platform (fnmatch.fnmatch folds case on Windows, so an approval would depend on the machine that loads it)."""
    return [a for a in approvals or [] if isinstance(a, dict) and a.get("date")
            and fnmatch.fnmatchcase(rid, str(a.get("scope", "")))]


def _range_problems(r: dict) -> list[str]:
    """Bounds of the applicability ranges that are not finite numbers (``.nan``, ``.inf``): in_range reads such a
    bound as no bound, so the row would apply at every value. Schema 1.1 accepts them as numbers."""
    p: list[str] = []
    app = r.get("applicability")
    if not isinstance(app, dict):
        return p
    for dim in RANGE_DIMENSIONS:
        spec = app.get(dim)
        if not isinstance(spec, dict):
            continue
        for key in ("min", "max"):
            v = spec.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and not math.isfinite(v):
                p.append(f"applicability.{dim}.{key} is {v}, not a finite number")
    return p


def _bound_entry(a: dict, version_key: str) -> bool:
    return a.get("content_sha256") is not None or a.get(version_key) is not None


def _approval_info(a: dict, binding: str) -> dict:
    return {"by": a.get("by"), "role": a.get("role"), "date": a.get("date"), "decision": a.get("decision"),
            "binding": binding}


def _latest(entries: list[dict]) -> dict:
    """The entry with the latest date (ISO dates compare as text); the first of equal dates."""
    best = entries[0]
    for a in entries[1:]:
        if str(a.get("date")) > str(best.get("date")):
            best = a
    return best


def resolve_approval(rid: str, raw_item: Optional[dict], approvals: list[dict], version: str, *,
                     version_key: str = "reqset_version") -> dict:
    """The approval state of an item whose status is ``approved`` (module docstring, "Approvals"): a requirement row
    (``version`` = reqset.version, entries bound by ``reqset_version``) or, with ``version_key="concept_version"``, an
    item of a safety concept (``version`` = the concept version; bms_core.safety reuses the rule for SR-08).

    Returns {"state": "approved" | "stale" | "uncovered", "approval": dict | None, "stale": dict | None,
    "note": str | None}; "stale" holds the entry (by, role, date, decision, binding), the reason ("content" or
    "version"), the approved and the actual content_sha256 and the approved and the actual version."""
    cover = _covering(rid, approvals)
    if not cover:
        return {"state": "uncovered", "approval": None, "stale": None, "note": None}
    bound = [a for a in cover if _bound_entry(a, version_key)]
    if not bound:
        return {"state": "approved", "approval": _approval_info(_latest(cover), "legacy"), "stale": None, "note": None}
    actual, hash_error = None, None
    if raw_item is not None:
        try:
            actual = content_sha256(raw_item)
        except TypeError as e:                     # a value JSON cannot hold: the content cannot be compared
            hash_error = str(e)
    matching, mismatch = [], []
    for a in bound:
        why = []
        if a.get("content_sha256") is not None and (actual is None or str(a["content_sha256"]) != actual):
            why.append("content")
        if a.get(version_key) is not None and str(a[version_key]) != str(version):
            why.append("version")
        (mismatch if why else matching).append((a, why))
    if matching:
        a = _latest([m[0] for m in matching])
        binding = "content_sha256" if a.get("content_sha256") is not None else "legacy"
        return {"state": "approved", "approval": _approval_info(a, binding), "stale": None, "note": None}
    a = _latest([m[0] for m in mismatch])
    why = next(w for e, w in mismatch if e is a)
    who = f"{a.get('by')}, {a.get('role')}"
    if "content" in why:
        text = f"{STALE_PREFIX}: content changed since {a.get('date')} ({who})"
        if hash_error:
            text += f"; the content cannot be hashed ({hash_error})"
    else:
        what = "requirement set" if version_key == "reqset_version" else "concept"
        text = (f"{STALE_PREFIX}: {what} version changed since {a.get('date')} ({who}): approved for "
                f"{a.get(version_key)}, the {what} is {version}")
    stale = {**_approval_info(a, "content_sha256" if a.get("content_sha256") is not None else "legacy"),
             "reason": "content" if "content" in why else "version", "approved_content_sha256": a.get("content_sha256"),
             "content_sha256": actual, "approved_version": a.get(version_key), "version": version}
    return {"state": "stale", "approval": None, "stale": stale, "note": text}


def _check_trip(r: dict, ts_s: float) -> list[str]:
    p: list[str] = []
    ch = r["channel"]
    cond = r["condition"]
    thr = cond["threshold"]

    unit = UNIT_BY_CHANNEL.get(ch)
    if unit and thr["unit"] != unit:
        p.append(f"unit {thr['unit']} does not match channel {ch} ({unit})")
    want_op = TRIP_OPERATOR_BY_CHANNEL.get(ch)
    if want_op and cond["operator"] != want_op:
        p.append(f"trip operator {cond['operator']} unexpected for {ch} (expected {want_op})")
    if ch == "OCD" and thr["value"] >= 0:
        p.append("OCD trip threshold must be negative (+charge / -discharge convention)")
    if ch == "OCC" and thr["value"] < 0:
        p.append("OCC trip threshold must be non-negative")
    if thr.get("derivation", "").startswith("used directly") and not thr.get("source", {}).get("doc"):
        p.append("datasheet-derived threshold without a source document")

    q = r["qualification"]
    n = q["time_s"] / ts_s
    if abs(n - round(n)) > 1e-9:
        p.append(f"qualification time {q['time_s']} s is not an integer number of ticks at ts={ts_s}")
    elif q.get("ticks") is not None and int(q["ticks"]) != int(round(n)):
        p.append(f"qualification.ticks={q['ticks']} disagrees with time_s/ts_s={round(n)}")

    rec = r.get("recovery")
    if rec:
        rc = rec["condition"]
        if rc["operator"] == cond["operator"]:
            p.append("recovery operator must be opposite to the trip operator")
        rv, tv = rc["threshold"]["value"], thr["value"]
        if cond["operator"] == ">=" and not rv < tv:
            p.append("recovery threshold must be below the trip threshold")
        if cond["operator"] == "<=" and not rv > tv:
            p.append("recovery threshold must be above the trip threshold")
        if ch == "OCD" and rv > 0:
            p.append("OCD recovery threshold must be <= 0")
        m = rec["time_s"] / ts_s
        if abs(m - round(m)) > 1e-9:
            p.append(f"recovery time {rec['time_s']} s is not an integer number of ticks")
        elif rec.get("ticks") is not None and int(rec["ticks"]) != int(round(m)):
            p.append("recovery.ticks disagrees with time_s/ts_s")
    return p


def load_requirement_set(path: str | Path) -> RequirementSet:
    """Load, validate and resolve a requirement set (module docstring). Raises ValueError "<name>: not valid YAML: ..."
    for a file YAML cannot parse or that repeats a key in a mapping, and "<name>: schema validation failed: ..." for
    a set the schema rejects; RuntimeError without jsonschema."""
    path = Path(path)
    raw = path.read_bytes()
    try:
        doc = load_yaml(raw.decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        raise ValueError(f"{path.name}: not valid YAML: {e}") from None
    sha = hashlib.sha256(raw).hexdigest()

    schema_errors = _schema_validate(doc)
    if schema_errors:
        raise ValueError(f"{path.name}: schema validation failed:\n  " + "\n  ".join(schema_errors[:20]))

    meta = doc["reqset"]
    ts_s = float(meta["ts_s"])
    approvals = meta.get("approvals", [])
    loaded: list[LoadedRequirement] = []
    raw_items: dict = {}
    seen: set[str] = set()
    # the rows as the YAML gave them, copied once before any derived field is written: a block that several rows share
    # through a YAML anchor and alias would otherwise carry the fields written for an earlier row into a later copy
    raw_rows = copy.deepcopy(doc["requirements"])
    for r, raw_r in zip(doc["requirements"], raw_rows):
        raw_items.setdefault(r["id"], raw_r)
        lr = LoadedRequirement(data=r)
        if r["id"] in seen:
            lr.problems.append("duplicate id")
        seen.add(r["id"])
        lr.problems += _range_problems(r)

        if r["kind"] == "trip":
            lr.problems += _check_trip(r, ts_s)
            # derived fields
            r["qualification"]["ticks"] = int(round(r["qualification"]["time_s"] / ts_s))
            r["condition"]["threshold"]["canonical_float32"] = _float32(r["condition"]["threshold"]["value"])
            if r.get("recovery"):
                r["recovery"]["ticks"] = int(round(r["recovery"]["time_s"] / ts_s))
                r["recovery"]["condition"]["threshold"]["canonical_float32"] = _float32(r["recovery"]["condition"]["threshold"]["value"])

        status = r.get("status", "assumed")
        if status == "approved":
            res = resolve_approval(r["id"], raw_r, approvals, str(meta.get("version")))
            if res["state"] == "uncovered":
                lr.problems.append("status is 'approved' but no dated approval entry covers this id")
                status = "assumed"
            elif res["state"] == "stale":            # information only: the row stays usable, as assumed
                lr.notes.append(res["note"])
                lr.approval_stale = res["stale"]
                status = "assumed"
            else:
                lr.approval = res["approval"]
        if status == "undefined":
            lr.usable = False
            lr.problems.append("requirement intentionally undefined")
        lr.effective_status = status
        if lr.problems and status != "undefined":
            lr.usable = False
        loaded.append(lr)
    return RequirementSet(path=path, sha256=sha, meta=meta, requirements=loaded, raw_items=raw_items)


def oracle_view(req: LoadedRequirement) -> dict:
    """The dict handed to the oracle: the requirement data plus its effective status.

    Deliberately contains nothing about the DUT.
    """
    d = dict(req.data)
    d["status"] = req.effective_status
    return d
