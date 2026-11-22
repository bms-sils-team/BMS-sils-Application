"""CSV files of a Python closed-loop run in the format of MATLAB ``writetable``.

Comma separated, a header line, CRLF line ends; doubles with at most 15 significant digits (``%.15g``), ``NaN``,
``Inf`` and ``-Inf`` as MATLAB writes them; integer columns as integers.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Sequence


def number(x) -> str:
    if isinstance(x, int):
        return str(x)
    x = float(x)
    if x != x:
        return "NaN"
    if math.isinf(x):
        return "Inf" if x > 0 else "-Inf"
    return format(x, ".15g")


def write_table(path: Path, columns: Sequence[str], rows) -> None:
    """``rows``: an iterable of sequences of numbers (int for an integer column, float otherwise)."""
    lines = [",".join(columns)]
    lines.extend(",".join(number(v) for v in row) for row in rows)
    Path(path).write_bytes(("\r\n".join(lines) + "\r\n").encode("ascii"))
