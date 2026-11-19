"""The pack host (PHOST): the platform side of the virtual pack, pure (design module M06, docs/architecture_modules.md).

Today it holds the reader of a layout file, the first file the platform reads from the pack repository:

* the layout file (contract C28 ``bms-sils/layout/1``, contracts/layout/1/) says where every cell and every sensor
  sits in the housing. The layout editor of the pack repository (``tools/layout_editor/``) writes it when cells are
  placed by drag and drop. :func:`read_layout` turns the bytes into the header and the SHA-256 of the bytes, which
  is the identity of the file; :func:`layout_problems` holds the header against the contract and the pack of a run:
  the schema of the header, ns and np, every (k, j) exactly once, unique ids, sensors on existing cells, and the
  SHA-256 that a job names.
* The numbers of the heat model of such a layout come in a file of their own, read by bms_core.pack_thermal
  (read_thermal_network, thermal_network_problems).

A run does not use a layout file yet: the heat model of the closed loop is built from the layout and spacing that a
scenario gives (bms_core.pack_thermal). The body of a layout file (``plugin``) is private to the pack: the platform
reads it only for the picture of page 1 (the cell diameter). The rest of the planned host (limits, defaults, deviation
draws, the plugin registry, the identity of a pack) comes with step S3d. Nothing here reads a clock or draws a random
number, and the oracle never reads a layout file.
"""

from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
LAYOUT_SCHEMA_ID = "bms-sils/layout/1"
LAYOUT_SCHEMA_FILE = ROOT / "contracts" / "layout" / "1" / "layout.schema.json"
#: a layout of the largest pack the platform builds (16 x 8 cells) is some 15 kB; anything far larger is no layout file
MAX_LAYOUT_BYTES = 1024 * 1024
#: how many items of one kind a list of problems names before it counts the rest
LISTED = 8


class LayoutError(ValueError):
    """Bytes that are no layout file, with one sentence that says why."""


@functools.lru_cache(maxsize=1)
def layout_schema() -> dict:
    """The JSON Schema of the header (contracts/layout/1/layout.schema.json)."""
    return json.loads(LAYOUT_SCHEMA_FILE.read_text(encoding="utf-8"))


def _json_object(data, name: str, limit: int, kind: str, error=LayoutError) -> tuple[dict, str]:
    """(the JSON object in ``data``, the SHA-256 of the bytes). ``error`` with one sentence for bytes that are too
    large, start with a byte-order mark, are no UTF-8, no JSON or no JSON object."""
    if not isinstance(data, (bytes, bytearray)):
        raise error(f"{name}: the {kind} is read from its bytes (it is a {type(data).__name__})")
    data = bytes(data)
    if len(data) > limit:
        raise error(f"{name} has {len(data)} bytes; a {kind} has at most {limit}")
    if data.startswith(b"\xef\xbb\xbf"):
        raise error(f"{name} starts with a byte-order mark; a {kind} is UTF-8 without one")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise error(f"{name} is not UTF-8 text (byte {e.start})") from None
    try:
        value = json.loads(text)
    except json.JSONDecodeError as e:
        raise error(f"{name} is no JSON text: {e.msg} at line {e.lineno}, column {e.colno}") from None
    if not isinstance(value, dict):
        raise error(f"{name} is no JSON object (it is a {type(value).__name__})")
    return value, hashlib.sha256(data).hexdigest()


def read_layout(data, name: str = "the layout file") -> dict:
    """The layout file in ``data`` (its bytes): {"name", "bytes", "sha256", "header"}. The header is the JSON object
    as the file has it, not yet checked (:func:`layout_problems`). LayoutError with one sentence for bytes that are no
    layout file at all."""
    header, sha256 = _json_object(data, name, MAX_LAYOUT_BYTES, "layout file")
    return {"name": name, "bytes": len(data), "sha256": sha256, "header": header}


def _where(path) -> str:
    parts = [str(p) for p in path]
    return "/".join(parts) if parts else "the header"


def _listed(items: list) -> str:
    shown = ", ".join(str(i) for i in items[:LISTED])
    return shown + (f" and {len(items) - LISTED} more" if len(items) > LISTED else "")


def layout_problems(header, ns: int, np: int, sha256: Optional[str] = None, *, file_sha256: Optional[str] = None) -> list[str]:
    """What keeps the layout ``header`` from being the layout of a pack of ``ns`` x ``np`` cells, as sentences (empty:
    nothing). The rules of contracts/layout/1: the schema of the header; ``ns`` and ``np`` are the pack's; every
    (k, j) with 1 <= k <= ns and 1 <= j <= np exactly once; unique cell ids and unique sensor ids; a sensor whose
    ``at`` is a string names a cell. ``sha256`` is the SHA-256 a job names for the file and ``file_sha256`` the one of
    the bytes (read_layout); when both are given they must be equal.

    Rules of the layout editor that the contract does not hold (cells that overlap, a cell outside the housing, a gap
    below the spacing) are not checked here: the editor refuses to save such a layout."""
    if not isinstance(header, dict):
        return [f"the layout is no JSON object (it is a {type(header).__name__})"]
    import jsonschema

    out = [f"{_where(e.absolute_path)}: {e.message}"
           for e in sorted(jsonschema.Draft202012Validator(layout_schema()).iter_errors(header),
                           key=lambda e: [str(p) for p in e.absolute_path])]
    h_ns, h_np = header.get("ns"), header.get("np")
    if isinstance(h_ns, int) and isinstance(h_np, int) and (h_ns, h_np) != (ns, np):
        out.append(f"the layout is for {h_ns}S{h_np}P, the pack is {ns}S{np}P")
    cells = [c for c in header.get("cells") or [] if isinstance(c, dict)] if isinstance(header.get("cells"), list) else []
    places = [(c.get("k"), c.get("j")) for c in cells if isinstance(c.get("k"), int) and isinstance(c.get("j"), int)]
    outside = sorted({p for p in places if not (1 <= p[0] <= ns and 1 <= p[1] <= np)})
    if outside:
        out.append(f"(k, j) outside 1..{ns} x 1..{np}: {_listed(outside)}")
    twice = sorted({p for p in places if places.count(p) > 1})
    if twice:
        out.append(f"(k, j) given more than once: {_listed(twice)}")
    missing = [(k, j) for k in range(1, ns + 1) for j in range(1, np + 1) if (k, j) not in places]
    if missing:
        out.append(f"no cell for (k, j): {_listed(missing)}")
    ids = [c.get("id") for c in cells if isinstance(c.get("id"), str)]
    same = sorted({i for i in ids if ids.count(i) > 1})
    if same:
        out.append(f"cell id used more than once: {_listed(same)}")
    sensors = [s for s in header.get("sensors") or [] if isinstance(s, dict)] if isinstance(header.get("sensors"), list) else []
    sensor_ids = [s.get("id") for s in sensors if isinstance(s.get("id"), str)]
    same = sorted({i for i in sensor_ids if sensor_ids.count(i) > 1})
    if same:
        out.append(f"sensor id used more than once: {_listed(same)}")
    nowhere = [f"{s.get('id')} ({s['at']!r})" for s in sensors if isinstance(s.get("at"), str) and s["at"] not in ids]
    if nowhere:
        out.append(f"sensor on no cell of the layout: {_listed(nowhere)}")
    if sha256 is not None and file_sha256 is not None and sha256 != file_sha256:
        out.append(f"the SHA-256 of the file is {file_sha256[:12]}..., the run names {str(sha256)[:12]}...")
    return out


def layout_cells(header: dict) -> list[dict]:
    """The cells of a layout without problems, in the order (k, j): {"k", "j", "id", "x_mm", "y_mm"}."""
    return [{key: c[key] for key in ("k", "j", "id", "x_mm", "y_mm")} for c in sorted(header["cells"], key=lambda c: (c["k"], c["j"]))]


def layout_sensors(header: dict) -> list[dict]:
    """The sensors of a layout without problems, in id order: {"id", "kind", "cell": [k, j] or None, "x_mm", "y_mm"}.
    A sensor on a cell has that cell's position, one at a free place its own."""
    by_id = {c["id"]: c for c in header["cells"]}
    out = []
    for s in sorted(header["sensors"], key=lambda s: s["id"]):
        cell = by_id.get(s["at"]) if isinstance(s["at"], str) else None
        where = cell if cell is not None else s["at"]
        out.append({"id": s["id"], "kind": s["kind"], "cell": [cell["k"], cell["j"]] if cell is not None else None,
                    "x_mm": float(where["x_mm"]), "y_mm": float(where["y_mm"])})
    return out


def cell_diameter_mm(header: dict) -> Optional[float]:
    """The cell diameter that the body of the layout states (``plugin.cell_diameter_mm``, the field the layout editor
    writes), or None when it states none. The body is private to the pack; the platform reads this one number for its
    picture only."""
    body = header.get("plugin") if isinstance(header.get("plugin"), dict) else {}
    value = body.get("cell_diameter_mm")
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None
