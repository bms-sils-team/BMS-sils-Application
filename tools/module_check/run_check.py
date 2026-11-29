"""Check of a virtual parallel group against one step of a measured module record (command line).

A record of N cells in parallel (CSV) is simulated over one step with the group equations of the platform's plant, and
the simulation is compared with the measurement: the terminal voltage, the branch currents and the closure of the
measured currents (tools/module_check/metrics.py). The criteria come in as a file; this tool holds no threshold.

The group is one of two:

* ``--cells a.json b.json ...``: one cell file per position, cell k of the list being ``CurrentA_Cell_k`` and
  position 1 the one at the terminals (``ParallelGroup`` of tools/module_check/group_model.py), with an optional
  resistance between neighbouring positions (``--link-mohm``), an optional resistance between the terminals and
  position 1 (``--terminal-mohm``) and optional deviations (``--deviation``);
* ``--platform-stage cell.json [--deviation dev.json]``: the platform's own ``Pack`` with that one cell file, one
  series group and as many parallel cells as the record has branch currents, the cells differing by deviations only
  (``PlatformGroup``): the pack exactly as the platform builds it. It has no link resistance.

The record is a CSV with a header that holds at least ``Test_Times`` (s), ``Step_Index``, ``VoltageV`` (V),
``CurrentA`` (A) and ``CurrentA_Cell_1`` ... ``CurrentA_Cell_N`` (A); currents are positive while charging. A
deviation file is ``{"capacity_pct": [N values], "r0_pct": [N values]}`` (percent; ``ocv_pct``, ``rc_pct`` and
``tau_pct`` are read the same way). A criteria file is ``{"limits": {"<quantity>": {"max": x, "min": y}}}``, a quantity
being a dotted path into the ``metrics`` of the report, for example ``judged.voltage.core.rmse_mv``
(metrics.check_criteria).

Start rule. The rows of the record are taken as steps: stretches of rows with one ``Step_Index``. The simulation
starts at the last row of the step before the judged step, which is expected to be a rest: every cell starts at the
SOC its rest voltage has at the measured voltage of that row (group_model.soc_from_rest_voltage), with its RC voltages
at zero and the hysteresis state of its cell file. The input current drives the group, held from each row to the
next, to the last row of the step after the judged step (the rest that follows). The metrics are computed over the
judged step (``judged``) and, apart from them, over the step after it (``rest_after``). ``start`` says how rested the
start was (seconds and largest current of the step before) and what the cells started from.

Terminal resistance. ``--terminal-mohm R`` puts a resistance between the module terminals and position 1 (a bar or a
resistor that carries the whole current). It changes no cell current, so it is not part of the group: the simulated
terminal voltage is the one of the group plus R times the input current of the row (a discharge current is
negative, so the terminals sit below the first cell). The cell voltages of ``simulated.csv`` stay those of the
cells. A rested start is not moved by it.

Input current. With ``--input module`` (the default) the module current of the record, ``CurrentA``, drives the group
in every row. A tester can log a module current that is not the current through the cells. ``--input branch-sum``
then drives the group in the judged step with k times the sum of the measured branch currents, and with ``CurrentA``
in the other rows of the span (the start row and the step after: rests). k is 1, or, with ``--balance-steps S ...``,
the factor with which the judged step moves the charge that ``CurrentA`` moves in the steps S, steps after the
judged step that put its charge back (each must occur once in the record):
k = |charge of the steps S by CurrentA| / |charge of the judged step by the sum of the branch currents|, the charge
of some rows being the sum of value x seconds to the next row of the record, which is the hold of the simulation. The
factor belongs to the branch sensors, so the measured branch currents are compared as k times their values in the
whole span, and the group current of the metrics is the input current: in the judged step the closure is then zero
and both reconciliations leave the branch currents as they are. ``inputs.current`` of the report holds the source,
k and the charges.

Outputs in ``--out``: ``report.json`` (inputs, criteria, metrics, verdicts; no time and no path of this machine in it,
so the same inputs give the same bytes) and ``simulated.csv`` (per row of the span: the input current, the terminal
voltage, the cell currents, the cell voltages and the cell SOCs of the simulation).

Usage (from the root of the working tree, Python 3.12 with -P):
    py -3.12 -P tools/module_check/run_check.py --record <csv> --cells <a.json> <b.json> ... --criteria <json>
        --out <folder> [--link-mohm 0] [--terminal-mohm 0] [--deviation <json>] [--judged-step 5] [--occurrence K]
        [--input module|branch-sum] [--balance-steps S ...] [--dt-max 0.002] [--temperature-c 25]
    py -3.12 -P tools/module_check/run_check.py --record <csv> --platform-stage <cell file> --deviation <json>
        --criteria <json> --out <folder> [--judged-step 5] [--occurrence K] [--input module|branch-sum]
        [--balance-steps S ...] [--dt-max 0.002] [--temperature-c 25]
Exit code: 0 every quantity of the criteria is within, 1 a quantity is outside or not assessable (the report is
written in both cases), 2 an input the tool cannot use.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from array import array
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _folder in (str(REPO), str(HERE)):           # with -P neither the tree nor this folder is on sys.path by itself
    if _folder not in sys.path:
        sys.path.insert(0, _folder)

from bms_core.pyengine.cells import load_cell  # noqa: E402
from bms_core.pyengine.pack import DT_MAX_S  # noqa: E402
import group_model as gm  # noqa: E402
import metrics as mt  # noqa: E402

TIME, STEP, VOLTAGE, CURRENT, BRANCH = "Test_Times", "Step_Index", "VoltageV", "CurrentA", "CurrentA_Cell_{}"
BRANCH_RE = re.compile(r"CurrentA_Cell_(\d+)")
REPORT_NAME, SERIES_NAME = "report.json", "simulated.csv"
SEGMENTS = ("start", "judged", "rest_after")
INPUTS = ("module", "branch-sum")    # what drives the group in the judged step: CurrentA, or the branch currents
BALANCE_FACTOR = (0.5, 2.0)          # a factor of the branch currents outside this is no charge balance of the step
MIN_BALANCE_CHARGE_AH = 1e-6         # a judged step whose branch currents move less charge has no factor


class CheckError(ValueError):
    """An input the check cannot use (exit code 2)."""


# ----------------------------------------------------------------------------------------------- inputs
def file_facts(path: Path) -> dict:
    """What a report says about an input file: its name and the SHA-256 of its bytes, never its folder."""
    path = Path(path)
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):          # a record can be large: never all at once
                digest.update(block)
    except OSError as e:
        raise CheckError(f"{path}: {e.strerror or e}") from None
    return {"file": path.name, "sha256": digest.hexdigest()}


def read_json(path: Path, what: str) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as e:
        raise CheckError(f"{what} {path}: {e.strerror or e}") from None
    except ValueError as e:
        raise CheckError(f"{what} {path} is not JSON: {e}") from None
    if not isinstance(data, dict):
        raise CheckError(f"{what} {path} must be a JSON object")
    return data


@dataclass
class Record:
    """The columns of a measured record that the check reads. A cell that is empty or not a number is NaN here and
    is refused when a span needs it (``span_arrays``); ``line`` is the line of every row in the file."""
    name: str
    sha256: str
    n_cells: int
    line: np.ndarray                 # rows
    step: np.ndarray                 # rows, int
    t_s: np.ndarray                  # rows
    voltage_v: np.ndarray            # rows
    current_a: np.ndarray            # rows
    branch_a: np.ndarray             # rows x N


def _float(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        return float("nan")


def read_record(path: Path) -> Record:
    """The record of a module as arrays. The header names are taken as they are, apart from spaces around them;
    N is the number of columns ``CurrentA_Cell_1``, ``CurrentA_Cell_2``, ... without a gap."""
    path = Path(path)
    facts = file_facts(path)
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        header = None
        for row in reader:
            if any(c.strip() for c in row):
                header = [c.strip() for c in row]
                break
        if header is None:
            raise CheckError(f"{path.name}: the file is empty")
        numbered = sorted(int(m.group(1)) for m in map(BRANCH_RE.fullmatch, header) if m)
        n_cells = 0
        while n_cells + 1 in numbered:
            n_cells += 1
        if n_cells == 0 or numbered != list(range(1, n_cells + 1)):
            raise CheckError(f"{path.name}: the branch currents must be the columns {BRANCH.format(1)} ... "
                             f"{BRANCH.format('N')} once each and without a gap (found the numbers {numbered})")
        names = [TIME, STEP, VOLTAGE, CURRENT] + [BRANCH.format(k) for k in range(1, n_cells + 1)]
        for name in names:
            if header.count(name) != 1:
                raise CheckError(f"{path.name}: the header must hold the column {name} exactly once "
                                 f"(found {header.count(name)} times)")
        cols = [header.index(name) for name in names]
        width = max(cols) + 1
        lines, values = array("q"), array("d")             # flat buffers: a record can have millions of rows
        for row in reader:
            if not any(c.strip() for c in row):
                continue                                   # an empty line is no row
            if len(row) < width:
                row = row + [""] * (width - len(row))
            lines.append(reader.line_num)
            values.extend([_float(row[j]) for j in cols])
    if not lines:
        raise CheckError(f"{path.name}: the record has no row")
    data = np.array(values, dtype=float).reshape(len(lines), len(cols))
    step = data[:, 1]
    bad = np.flatnonzero(~np.isfinite(step) | (step != np.round(step)))
    if bad.size:
        raise CheckError(f"{path.name}: line {lines[int(bad[0])]}: {STEP} is not a whole number")
    return Record(name=facts["file"], sha256=facts["sha256"], n_cells=n_cells, line=np.asarray(lines, dtype=int),
                  step=step.astype(int), t_s=data[:, 0], voltage_v=data[:, 2], current_a=data[:, 3],
                  branch_a=data[:, 4:])


def step_runs(step) -> list:
    """The steps of a record in the order of its rows: ``(step index, first row, last row)`` of every stretch of
    rows with one ``Step_Index`` (rows counted from 0)."""
    step = np.asarray(step)
    edges = np.flatnonzero(np.diff(step) != 0) + 1
    first = np.concatenate([[0], edges])
    last = np.concatenate([edges - 1, [step.size - 1]])
    return [(int(step[a]), int(a), int(b)) for a, b in zip(first, last)]


@dataclass
class Span:
    """The rows of one check (counted from 0): the step before the judged step, whose last row is the start of the
    simulation, the judged step, and the step after it (None when the record ends with the judged step)."""
    before: tuple                    # (step index, first row, last row)
    judged: tuple
    after: Optional[tuple]
    occurrence: int                  # which stretch with the judged Step_Index this is, counted from 1

    @property
    def start(self) -> int:
        return self.before[2]

    @property
    def last(self) -> int:
        return (self.after or self.judged)[2]


def choose_span(step, judged_step: int, occurrence: Optional[int] = None) -> Span:
    """The span of the start rule for the step ``judged_step``. A ``Step_Index`` that comes back later in the record
    (a loop of the test schedule) is several steps: ``occurrence`` picks one, counted from 1, and must be given then."""
    runs = step_runs(step)
    hits = [k for k, run in enumerate(runs) if run[0] == int(judged_step)]
    if not hits:
        raise CheckError(f"the record has no row with {STEP} {judged_step} (it has {sorted({r[0] for r in runs})})")
    if occurrence is None:
        if len(hits) > 1:
            where = ", ".join(f"rows {runs[k][1] + 1}-{runs[k][2] + 1}" for k in hits[:6])
            more = ", ..." if len(hits) > 6 else ""
            raise CheckError(f"{STEP} {judged_step} occurs {len(hits)} times ({where}{more}); choose one with "
                             f"--occurrence")
        occurrence = 1
    if not 1 <= int(occurrence) <= len(hits):
        raise CheckError(f"--occurrence {occurrence}: {STEP} {judged_step} occurs {len(hits)} time(s)")
    k = hits[int(occurrence) - 1]
    if k == 0:
        raise CheckError(f"{STEP} {judged_step} is the first step of the record: there is no step before it to start "
                         f"from")
    return Span(before=runs[k - 1], judged=runs[k], after=runs[k + 1] if k + 1 < len(runs) else None,
                occurrence=int(occurrence))


def span_arrays(record: Record, first: int, last: int, keys=("t_s", "voltage_v", "current_a", "branch_a")) -> dict:
    """The columns ``keys`` of the rows ``first..last`` (time, voltage, group current, branch currents), refused when
    a value is missing or not finite or when the time runs backwards."""
    rows = slice(first, last + 1)
    out = {key: getattr(record, key)[rows] for key in keys}
    names = {"t_s": TIME, "voltage_v": VOLTAGE, "current_a": CURRENT}
    for key, a in out.items():
        bad = np.argwhere(~np.isfinite(a))
        if bad.size:
            r = int(bad[0][0])
            name = names.get(key) or BRANCH.format(int(bad[0][1]) + 1)
            raise CheckError(f"{record.name}: line {int(record.line[first + r])}: {name} is empty or not a number")
    back = np.flatnonzero(np.diff(out["t_s"]) < 0) if "t_s" in out else np.zeros(0, dtype=int)
    if back.size:
        raise CheckError(f"{record.name}: line {int(record.line[first + int(back[0]) + 1])}: {TIME} runs backwards")
    return out


def hold_seconds(record: Record, first: int, last: int) -> np.ndarray:
    """The seconds every row ``first..last`` is held: to the next row of the record, also when that row belongs to
    the next step; the last row of the record is held for no time. This is the hold of the simulation, so a current
    of these rows times these seconds is the charge the simulation moves with it."""
    stop = min(last + 1, record.t_s.size - 1)
    t = span_arrays(record, first, stop, keys=("t_s",))["t_s"]
    seconds = np.zeros(last - first + 1)
    seconds[:t.size - 1] = np.diff(t)
    return seconds


def balance_runs(step, judged: tuple, balance_steps) -> list:
    """The steps of a charge balance as stretches of rows ``(step index, first row, last row)``: every ``Step_Index``
    of ``balance_steps`` must be one stretch of the record, and that stretch must lie after the judged step."""
    runs = step_runs(step)
    out = []
    for index in balance_steps:
        hits = [run for run in runs if run[0] == int(index)]
        if not hits:
            raise CheckError(f"--balance-steps: the record has no row with {STEP} {index}")
        if len(hits) > 1:
            raise CheckError(f"--balance-steps: {STEP} {index} occurs {len(hits)} times in the record; a step of the "
                             f"charge balance must occur once")
        if hits[0][1] <= judged[2]:
            raise CheckError(f"--balance-steps: {STEP} {index} (rows {hits[0][1] + 1}-{hits[0][2] + 1}) does not lie "
                             f"after the judged step (rows {judged[1] + 1}-{judged[2] + 1})")
        out.append(hits[0])
    return out


def load_cells(paths) -> list:
    """The cell files of a group, each read as the plant reads a cell file (``load_cell``); the name of a cell in
    messages is the name of its file without the extension."""
    cells = []
    for p in paths:
        p = Path(p)
        try:
            cells.append(load_cell(p.stem, p))
        except (KeyError, TypeError, IndexError) as e:
            raise CheckError(f"cell file {p.name} is not a cell file of the plant ({type(e).__name__}: {e})") from None
    return cells


def _cell_facts(path: Path, cell) -> dict:
    return {"file": Path(path).name, "sha256": cell.file_sha256, "capacity_ah": float(cell.capacity_ah),
            "n_rc": int(cell.n_rc), "hysteresis": cell.hyst_model}


# ----------------------------------------------------------------------------------------------- the check
@dataclass
class Check:
    """What ``run_check`` gives: the report, and the simulated series with the rows they belong to."""
    report: dict
    simulation: object               # group_model.Simulation
    row: np.ndarray                  # the row of the record of every sample, counted from 1
    step: np.ndarray                 # its Step_Index
    segment: list                    # "start", "judged" or "rest_after"


def run_check(record_file, criteria_file, *, cells=None, platform_stage=None, deviation_file=None,
              link_mohm: float = 0.0, judged_step: int = 5, occurrence: Optional[int] = None,
              dt_max: float = DT_MAX_S, temperature_c: float = 25.0, input_current: str = "module",
              balance_steps=None, terminal_mohm: float = 0.0) -> Check:
    """One check from its files; writes nothing. The arguments are those of the command line: ``input_current`` is
    ``--input`` ("module" or "branch-sum") and ``balance_steps`` the ``Step_Index`` values of ``--balance-steps``."""
    if bool(cells) == bool(platform_stage):
        raise CheckError("give either the cell files of the group (--cells) or the cell file of the platform's pack "
                         "(--platform-stage)")
    source = str(input_current).replace("_", "-")
    if source not in INPUTS:
        raise CheckError(f"--input {input_current}: the input current is one of {', '.join(INPUTS)}")
    balance = [int(index) for index in (balance_steps or [])]
    if balance and source != "branch-sum":
        raise CheckError("--balance-steps needs --input branch-sum: with --input module the module current of the "
                         "record drives the group as it is")
    if len(set(balance)) != len(balance):
        raise CheckError(f"--balance-steps names a step twice ({' '.join(map(str, balance))})")
    criteria = read_json(criteria_file, "criteria file")
    try:
        mt.check_criteria(criteria)                         # before the simulation: a mistyped criterion costs no run
    except ValueError as e:
        raise CheckError(f"criteria file {Path(criteria_file).name}: {e}") from None
    deviation = read_json(deviation_file, "deviation file") if deviation_file else None
    record = read_record(record_file)
    n = record.n_cells
    span = choose_span(record.step, judged_step, occurrence)
    before = span_arrays(record, span.before[1], span.before[2], keys=("t_s", "current_a"))
    data = span_arrays(record, span.start, span.last)
    t, v_meas, module, measured = data["t_s"], data["voltage_v"], data["current_a"], data["branch_a"]
    temperature_k = float(temperature_c) + 273.15
    link_ohm = float(link_mohm) * 1e-3
    terminal_ohm = float(terminal_mohm) * 1e-3
    if not (terminal_ohm >= 0 and np.isfinite(terminal_ohm)):
        raise CheckError("--terminal-mohm must be zero or positive")

    offset = span.start
    judged = np.zeros(t.size, dtype=bool)
    judged[span.judged[1] - offset:span.judged[2] - offset + 1] = True
    rest = np.zeros(t.size, dtype=bool)
    if span.after:
        rest[span.after[1] - offset:span.after[2] - offset + 1] = True
    segment = ["start"] + ["judged" if judged[k] else "rest_after" for k in range(1, t.size)]

    # ---- the input current: the module current of the record, or in the judged step k times the branch currents
    seconds = hold_seconds(record, span.judged[1], span.judged[2])
    charge_branch = float(np.sum(measured[judged].sum(axis=1) * seconds)) / 3600.0
    charge_module = float(np.sum(module[judged] * seconds)) / 3600.0
    factor = charge_balance = None
    branch, i_in = measured, module
    if source == "branch-sum":
        factor = 1.0
        if balance:
            charge_balance = 0.0
            for run in balance_runs(record.step, span.judged, balance):
                values = span_arrays(record, run[1], run[2], keys=("current_a",))["current_a"]
                charge_balance += float(np.sum(values * hold_seconds(record, run[1], run[2]))) / 3600.0
            if not abs(charge_branch) >= MIN_BALANCE_CHARGE_AH:
                raise CheckError(f"--balance-steps: the branch currents move {charge_branch:.3g} Ah in the judged "
                                 f"step, too little for a factor (at least {MIN_BALANCE_CHARGE_AH:g} Ah)")
            factor = abs(charge_balance) / abs(charge_branch)
            if not BALANCE_FACTOR[0] <= factor <= BALANCE_FACTOR[1]:
                raise CheckError(f"--balance-steps: {CURRENT} moves {charge_balance:+.6g} Ah in the steps "
                                 f"{' '.join(map(str, balance))} and the branch currents {charge_branch:+.6g} Ah in "
                                 f"the judged step, a factor of {factor:.4g}: outside {BALANCE_FACTOR[0]:g}.."
                                 f"{BALANCE_FACTOR[1]:g}, so these steps are no charge balance of the judged step")
        branch = factor * measured                          # the factor belongs to the sensors: in the whole span
        i_in = module.copy()
        i_in[judged] = branch[judged].sum(axis=1)           # so that the scaled branch currents sum to it exactly
    current = {"source": source.replace("-", "_"), "factor_k": factor, "balance_steps": balance or None,
               "charge_judged_branch_sum_ah": charge_branch, "charge_balance_steps_module_ah": charge_balance,
               "charge_judged_module_ah": charge_module,
               "judged_mean_module_current_a": float(np.mean(module[judged])),
               "judged_mean_branch_sum_a": float(np.mean(measured[judged].sum(axis=1))),
               "judged_mean_input_a": float(np.mean(i_in[judged]))}

    if cells:
        tables = load_cells(cells)
        if len(tables) != n:
            raise CheckError(f"{len(tables)} cell file(s) for a record with {n} branch current(s): position k of "
                             f"--cells is {BRANCH.format('k')}")
        soc0 = gm.initial_soc(tables, float(v_meas[0]), deviation=deviation, temperature_k=temperature_k)
        group = gm.ParallelGroup(tables, soc0=soc0, deviation=deviation, link_ohm=link_ohm,
                                 temperature_k=temperature_k, dt_max=dt_max)
        hyst0 = [float(x) for x in group.h]
        mode = {"mode": "cells",
                "cells": [dict(position=k + 1, **_cell_facts(p, c)) for k, (p, c) in enumerate(zip(cells, tables))]}
    else:
        if link_ohm != 0.0:
            raise CheckError("--link-mohm needs --cells: the platform's pack has no link resistance")
        if terminal_ohm != 0.0:
            raise CheckError("--terminal-mohm needs --cells: the platform's pack has no resistance at its terminals")
        (cell,) = load_cells([platform_stage])
        soc0 = gm.initial_soc([cell] * n, float(v_meas[0]), deviation=deviation, temperature_k=temperature_k)
        group = gm.PlatformGroup(cell, n, soc0=soc0, deviation=deviation, temperature_k=temperature_k, dt_max=dt_max)
        hyst0 = [float(x) for x in group.pack.h[0]]
        mode = {"mode": "platform", "platform_stage": _cell_facts(platform_stage, cell), "n_parallel": n}

    sim = gm.simulate(group, t, i_in)
    if terminal_ohm != 0.0:                                  # the whole input current flows through it (+charge)
        sim.v_term_v = sim.v_term_v + terminal_ohm * i_in

    def facts(run: Optional[tuple]) -> Optional[dict]:
        return None if run is None else {"step_index": run[0], "rows": [run[1] + 1, run[2] + 1],
                                         "t_s": [float(record.t_s[run[1]]), float(record.t_s[run[2]])]}

    metrics = {
        "definitions": mt.definitions(),
        "start": {"rest_seconds": float(before["t_s"][-1] - before["t_s"][0]),
                  "rest_max_abs_current_a": float(np.max(np.abs(before["current_a"]))),
                  "current_a": float(module[0]), "voltage_v": float(v_meas[0]),
                  "voltage_error_mv": 1e3 * float(sim.v_term_v[0] - v_meas[0]),
                  "soc": [float(x) for x in soc0], "hysteresis_state": hyst0},
        "judged": mt.segment_metrics(t, sim.v_term_v, v_meas, i_in, sim.i_cell_a, branch, sim.soc, judged),
        "rest_after": mt.segment_metrics(t, sim.v_term_v, v_meas, i_in, sim.i_cell_a, branch, sim.soc, rest),
    }
    inputs = {
        **mode,
        "record": {"file": record.name, "sha256": record.sha256, "rows": int(record.step.size), "n_cells": n},
        "deviation": None if deviation is None else dict(file_facts(deviation_file), values=deviation),
        "criteria_file": file_facts(criteria_file),
        "link_mohm": float(link_mohm), "terminal_mohm": float(terminal_mohm),
        "temperature_c": float(temperature_c), "dt_max_s": float(dt_max),
        "judged_step": int(judged_step), "occurrence": span.occurrence,
        "current": current,
        "hold": "the input current of a row is held to the next row",
        "span": {"rows_counted_from": 1, "start_row": span.start + 1, "step_before": facts(span.before),
                 "judged": facts(span.judged), "rest_after": facts(span.after)},
        "tool": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in (HERE / "group_model.py", HERE / "metrics.py", HERE / "run_check.py")},
    }
    try:
        report = mt.build_report(inputs, criteria, metrics, mt.apply_criteria(metrics, criteria))
    except ValueError as e:
        raise CheckError(str(e)) from None
    return Check(report=report, simulation=sim, row=np.arange(span.start, span.last + 1) + 1,
                 step=record.step[span.start:span.last + 1], segment=segment)


# ----------------------------------------------------------------------------------------------- files and text
def write_series(path: Path, check: Check) -> None:
    """The simulated series as CSV: one line per row of the span, numbers with the digits that give them back."""
    sim = check.simulation
    n = sim.i_cell_a.shape[1]
    head = (["row", TIME, STEP, "segment", "current_a", "v_term_sim_v"] + [f"i_cell_sim_a_{k}" for k in range(1, n + 1)]
            + [f"v_cell_sim_v_{k}" for k in range(1, n + 1)] + [f"soc_sim_{k}" for k in range(1, n + 1)])
    lines = [",".join(head)]
    for j in range(sim.t_s.size):
        values = [sim.i_total_a[j], sim.v_term_v[j], *sim.i_cell_a[j], *sim.v_cell_v[j], *sim.soc[j]]
        lines.append(",".join([str(int(check.row[j])), repr(float(sim.t_s[j])), str(int(check.step[j])),
                               check.segment[j]] + [repr(float(x)) for x in values]))
    Path(path).write_bytes(("\n".join(lines) + "\n").encode("ascii"))


def _voltage_text(block: dict) -> str:
    if not block["n"]:
        return "no sample"
    return f"RMSE {block['rmse_mv']:.2f} mV, max {block['max_abs_mv']:.2f} mV ({block['n']} samples)"


def _current_text(worst: dict) -> str:
    """The worst cell of one set of branch currents: what has a value (a rest has no fraction and no share)."""
    text = f"RMSE {worst['rmse_a']:.3f} A"
    if worst["rmse_fraction"] is not None:
        text += f" ({100.0 * worst['rmse_fraction']:.2f} % of the mean branch current)"
    text += f", max {worst['max_abs_a']:.3f} A"
    if worst["share_rmse_pp"] is not None:
        text += f", share RMSE {worst['share_rmse_pp']:.2f} points"
    return text


def summary(report: dict) -> list:
    """The lines the command prints: where the check started, the headline numbers and what the criteria say."""
    inp, met = report["inputs"], report["metrics"]
    span, start, cur = inp["span"], met["start"], inp["current"]
    if cur["source"] == "module":
        source = f"the {CURRENT} of the record in every row"
    else:
        how = (f"the charge of the steps {' '.join(map(str, cur['balance_steps']))}" if cur["balance_steps"]
               else "no charge balance")
        source = (f"k = {cur['factor_k']:.6f} times the sum of the branch currents in the judged step ({how}), "
                  f"the {CURRENT} of the record in the other rows")
    lines = [f"module check, {inp['mode']} mode: {inp['record']['n_cells']} cells in parallel, link "
             f"{inp['link_mohm']:g} mOhm, terminal {inp['terminal_mohm']:g} mOhm, sub-step {inp['dt_max_s']:g} s, "
             f"{inp['temperature_c']:g} degC",
             f"record {inp['record']['file']}: start at row {span['start_row']} ({start['voltage_v']:.4f} V, "
             f"{start['current_a']:+.3f} A) after a step of {start['rest_seconds']:g} s with at most "
             f"{start['rest_max_abs_current_a']:.3f} A; initial SOC " + " ".join(f"{s:.4f}" for s in start["soc"]),
             f"input current: {source}",
             f"  means over the judged step: input {cur['judged_mean_input_a']:+.3f} A, sum of the branch currents "
             f"{cur['judged_mean_branch_sum_a']:+.3f} A, {CURRENT} {cur['judged_mean_module_current_a']:+.3f} A"]
    for name, title in (("judged", f"judged step {inp['judged_step']}"), ("rest_after", "step after it")):
        seg, rows = met[name], (span[name] or {}).get("rows")
        if not rows:
            lines.append(f"{title}: none in the record")
            continue
        lines.append(f"{title}: rows {rows[0]}-{rows[1]}, {seg['n']} samples, {seg['seconds']:g} s")
        voltage, cl = seg["voltage"], seg["closure"]["all"]
        lines.append(f"  voltage: {_voltage_text(voltage['all'])}; core: {_voltage_text(voltage['core'])}")
        lines.append(f"  closure of the measured currents: mean {cl['mean_a']:+.4f} A, RMS {cl['rms_a']:.4f} A, max "
                     f"{cl['max_abs_a']:.4f} A")
        for rec in ("multiplicative", "additive"):
            block = seg["currents"]["core"][rec]
            if not block["n"]:
                lines.append(f"  branch currents in the core, {rec}: {block['not_assessable']}")
                continue
            lines.append(f"  branch currents in the core, {rec} ({block['n']} samples), worst cell: "
                         f"{_current_text(block['simulated']['worst_cell'])}; equal split: "
                         f"{_current_text(block['equal_split']['worst_cell'])}")
    counts = report["summary"]
    lines.append("criteria: " + ", ".join(f"{counts[k]} {k}" for k in (mt.WITHIN, mt.OUTSIDE, mt.NOT_ASSESSABLE)))
    for quantity, row in report["verdicts"].items():
        lines.append(f"  {row['verdict']:<15} {quantity}: {row['reason']}")
    return lines


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--record", required=True, help="the measured record (CSV)")
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--cells", nargs="+", default=None, help="one cell file per position, in the order of the "
                       "branch currents of the record")
    which.add_argument("--platform-stage", default=None, help="the cell file of the platform's own pack")
    ap.add_argument("--deviation", default=None, help="per-cell deviations in percent (JSON)")
    ap.add_argument("--criteria", required=True, help="the criteria (JSON)")
    ap.add_argument("--out", required=True, help="folder for report.json and simulated.csv (created)")
    ap.add_argument("--link-mohm", type=float, default=0.0, help="resistance between neighbouring positions, mOhm")
    ap.add_argument("--terminal-mohm", type=float, default=0.0,
                    help="resistance between the terminals and position 1, mOhm")
    ap.add_argument("--judged-step", type=int, default=5, help="the Step_Index that is judged")
    ap.add_argument("--occurrence", type=int, default=None, help="which stretch with that Step_Index, counted from 1")
    ap.add_argument("--input", dest="input_current", choices=INPUTS, default="module",
                    help="what drives the group in the judged step: the CurrentA of the record (module), or the sum "
                         "of its branch currents (branch-sum)")
    ap.add_argument("--balance-steps", type=int, nargs="+", default=None,
                    help="with --input branch-sum: the steps after the judged step whose charge by CurrentA the "
                         "judged step must move; they give the factor of the branch currents")
    ap.add_argument("--dt-max", type=float, default=DT_MAX_S, help="largest sub-step of the simulation, s")
    ap.add_argument("--temperature-c", type=float, default=25.0, help="cell temperature of the table lookup, degC")
    a = ap.parse_args(argv)
    try:
        check = run_check(a.record, a.criteria, cells=a.cells, platform_stage=a.platform_stage,
                          deviation_file=a.deviation, link_mohm=a.link_mohm, judged_step=a.judged_step,
                          occurrence=a.occurrence, dt_max=a.dt_max, temperature_c=a.temperature_c,
                          input_current=a.input_current, balance_steps=a.balance_steps,
                          terminal_mohm=a.terminal_mohm)
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / REPORT_NAME).write_bytes((json.dumps(check.report, indent=2, allow_nan=False) + "\n").encode("utf-8"))
        write_series(out / SERIES_NAME, check)
    except (OSError, ValueError) as e:          # CheckError, GroupError, CellError and PackError are all ValueError
        print(f"error: {e}", file=sys.stderr)
        return 2
    for line in summary(check.report):
        print(line)
    print(f"wrote {out / REPORT_NAME} and {out / SERIES_NAME}")
    counts = check.report["summary"]
    return 0 if counts[mt.OUTSIDE] == 0 and counts[mt.NOT_ASSESSABLE] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
