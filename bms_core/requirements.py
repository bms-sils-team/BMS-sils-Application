"""Requirement-set loader and validator.

Loads a YAML requirement set, validates it against the JSON Schema, applies the
semantic rules the schema cannot express, computes derived fields (ticks,
canonical float32 thresholds), and resolves the approval status of each
requirement. The result is the only thing the oracle and the scenario generator
read.

Semantic rules (violations mark the requirement ``usable=False`` with a reason;
the oracle then returns INCONCLUSIVE/REQ_INVALID for it instead of judging):

* qualification.time_s / reqset.ts_s must be an integer tick count; if ``ticks``
  is also given it must agree.
* trip and recovery operators must point in opposite directions and the recovery
  threshold must lie on the non-tripping side of the trip threshold.
* threshold units must match the channel (V for COV/CUV, A for OCC/OCD, degC for OT/UT).
* OCD thresholds must be negative; OCC thresholds non-negative.
* a datasheet-derived threshold must cite a document.
* ``status: approved`` requires a matching, dated entry in reqset.approvals.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np
import yaml

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "requirements" / "schema" / "requirement_set.schema.json"

UNIT_BY_CHANNEL = {"COV": "V", "CUV": "V", "OCC": "A", "OCD": "A", "OT": "degC", "UT": "degC"}
TRIP_OPERATOR_BY_CHANNEL = {"COV": ">=", "CUV": "<=", "OCC": ">=", "OCD": "<=", "OT": ">=", "UT": "<="}


@dataclass
class LoadedRequirement:
    data: dict
    usable: bool = True
    problems: list = field(default_factory=list)
    effective_status: str = "assumed"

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
        """Trip requirements whose applicability covers the given run conditions."""
        out = []
        for r in self.trips():
            app = r.data.get("applicability", {})
            ok = True
            if temperature_c is not None and "temperature_c" in app:
                lo, hi = app["temperature_c"]["min"], app["temperature_c"]["max"]
                ok &= lo <= temperature_c <= hi
            if np_cells is not None and "np" in app:
                ok &= app["np"]["min"] <= np_cells <= app["np"]["max"]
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


def _float32(x: float) -> float:
    return float(np.float32(x))


def _schema_validate(doc: dict) -> list[str]:
    try:
        import jsonschema
    except ImportError:  # keep loader usable without the optional dependency
        return []
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    v = jsonschema.Draft202012Validator(schema)
    return [f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message}" for e in v.iter_errors(doc)]


def _approved(rid: str, approvals: list[dict]) -> bool:
    for a in approvals or []:
        if a.get("date") and fnmatch.fnmatch(rid, a.get("scope", "")):
            return True
    return False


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
    path = Path(path)
    raw = path.read_bytes()
    doc = yaml.safe_load(raw.decode("utf-8"))
    sha = hashlib.sha256(raw).hexdigest()

    schema_errors = _schema_validate(doc)
    if schema_errors:
        raise ValueError(f"{path.name}: schema validation failed:\n  " + "\n  ".join(schema_errors[:20]))

    meta = doc["reqset"]
    ts_s = float(meta["ts_s"])
    approvals = meta.get("approvals", [])
    loaded: list[LoadedRequirement] = []
    seen: set[str] = set()
    for r in doc["requirements"]:
        lr = LoadedRequirement(data=r)
        if r["id"] in seen:
            lr.problems.append("duplicate id")
        seen.add(r["id"])

        if r["kind"] == "trip":
            lr.problems += _check_trip(r, ts_s)
            # derived fields
            r["qualification"]["ticks"] = int(round(r["qualification"]["time_s"] / ts_s))
            r["condition"]["threshold"]["canonical_float32"] = _float32(r["condition"]["threshold"]["value"])
            if r.get("recovery"):
                r["recovery"]["ticks"] = int(round(r["recovery"]["time_s"] / ts_s))
                r["recovery"]["condition"]["threshold"]["canonical_float32"] = _float32(r["recovery"]["condition"]["threshold"]["value"])

        status = r.get("status", "assumed")
        if status == "approved" and not _approved(r["id"], approvals):
            lr.problems.append("status is 'approved' but no dated approval entry covers this id")
            status = "assumed"
        if status == "undefined":
            lr.usable = False
            lr.problems.append("requirement intentionally undefined")
        lr.effective_status = status
        if lr.problems and status != "undefined":
            lr.usable = False
        loaded.append(lr)
    return RequirementSet(path=path, sha256=sha, meta=meta, requirements=loaded)


def oracle_view(req: LoadedRequirement) -> dict:
    """The dict handed to the oracle: the requirement data plus its effective status.

    Deliberately contains nothing about the DUT.
    """
    d = dict(req.data)
    d["status"] = req.effective_status
    return d
