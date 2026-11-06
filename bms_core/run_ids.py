"""Run folder ids ``RUN-<yyyymmdd>-<nnnn>`` that are never handed out twice.

The id is one more than the highest number of that day among the RUN-* folders of the output
root and of its ``_obsolete*`` folders (where superseded runs are moved, keeping their ids), so
moving or deleting run folders never makes a later run reuse an id that a document, a suite file
or a scenario note may still name. The folder is created exclusively: an existing folder is
never written into (a concurrent writer that took the id makes the next number be tried).
Used by the CLI (run, run-b, suite-b) and the app's closed-loop worker.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Optional

RUN_ID_RE = re.compile(r"RUN-(\d{8})-(\d{4,})")


def _day(day: Optional[str]) -> str:
    return day or datetime.now().strftime("%Y%m%d")


def highest_run_number(out_root: Path, day: Optional[str] = None) -> int:
    """Highest n of RUN-<day>-<n> in out_root and in out_root/_obsolete*/ (0 when there is none)."""
    out_root = Path(out_root)
    day = _day(day)
    roots = [out_root] + sorted(p for p in out_root.glob("_obsolete*") if p.is_dir())
    n = 0
    for r in roots:
        for p in r.glob(f"RUN-{day}-*"):
            m = RUN_ID_RE.fullmatch(p.name)
            if m and m.group(1) == day:
                n = max(n, int(m.group(2)))
    return n


def next_run_id(out_root: Path, day: Optional[str] = None) -> str:
    """The next unused id of the day (see the module docstring)."""
    day = _day(day)
    return f"RUN-{day}-{highest_run_number(out_root, day) + 1:04d}"


def new_run_dir(out_root: Path, day: Optional[str] = None, *, attempts: int = 1000) -> Path:
    """Create and return a new, empty run folder RUN-<day>-<n> under out_root (created exclusively)."""
    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    day = _day(day)
    n = highest_run_number(out_root, day) + 1
    for _ in range(attempts):
        p = out_root / f"RUN-{day}-{n:04d}"
        try:
            p.mkdir()
            return p
        except FileExistsError:
            n += 1
    raise RuntimeError(f"no free run id under {out_root} after {attempts} attempts")
