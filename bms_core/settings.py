"""Threshold setup of decision D-20: precedence, recommended values, envelope bounds, abnormal settings and the
effective requirement sets of the two protection tiers (design 4.4 and 4.4.1; critique C1, C2, C5, C6).

Before a run the user may enter a value for each of the 11 protection thresholds of DUT interface v2: tier 1 (COV,
CUV, OCC, OCD, OT, UT: the operating limits of REQSET-M50T-3S4P-V0) and tier 2 (COVS, CUVS, OCCS, OCDS, OTS: the
detection thresholds of decision D-03, REQSET-M50T-3S4P-SAFETY-V0). UTC is a channel of interface v3: the table shows
it with its recommended value and bound, but it takes no value with interface v2. ``resolve`` turns the entries into
a ``SettingsTable``:

* Precedence (D-20 item 1). A value the user typed is used verbatim: it is kept as the typed text, compared in Decimal
  and never rounded, clamped or replaced. A typed value is plain decimal text in ASCII digits (an optional sign, a
  decimal point and an exponent: "4.20", "-34.92", "4.2e0"; no digit separators, no other scripts' digits, no NaN or
  infinity), with a magnitude of 0 or from 1e-9 to 1e6 (MIN_MAGNITUDE, MAX_MAGNITUDE); other text blocks its tier
  with the reason, and two entries that name the same setting are refused. A blank field (a missing key, None, an
  empty or blank string) takes the
  recommended value: tier 1 from bms_core/recommend.py at the pack temperature and Np (source "recommended", basis
  "assumed": the recommend.py margins are team assumptions, D-20 open point 8); tier 2 from the safety concept: the
  D-03 detection thresholds, and for the currents 1.2 x Np x the cell's continuous current of the active temperature
  region (SG-OCUR detection_thresholds), Decimal ROUND_HALF_UP to 0.01 A (D-20 open point 10). Tier 2 runs whenever
  it is not blocked, also when only tier-1 values are typed ("the recommended tier-2 protection is applied as
  well"): with interface v2 as a second pass of the same DUT with its own requirement set and DUT configuration (one
  slot per channel, D-20 open point 1, DEV-11). Where recommend.py has no value (charge outside 0-45 degC, discharge
  outside -20-55 degC) a blank field has none: that tier is blocked with "no recommended value at <T> °C; enter a
  value", and the other tier may still run (D-20 open point 9).
* Envelope (D-20 items 3, 4). The bound of each setting comes from ``setting_envelope`` of the concept, the machine
  form of threshold_setup.envelope (tests/python/test_safety_data.py keeps the two equal): COV / COVS <= 4.23 V,
  CUV / CUVS >= 2.44 V, OT / OTS <= 57 degC, UT >= -20 degC (v2), UTC >= 2 degC (v3), OCC / OCCS <= and OCD / OCDS
  |value| <= 1.2 x Np x the continuous current of the active region, ROUND_HALF_UP to 0.01 A. The typed text is
  compared in Decimal (exactly, also for the magnitude of a discharge current) and a value on the bound is inside. A
  setting on the unsafe side is an abnormal setting (UI term 비정상 설정): the run still uses it, and
  ``envelope_checks`` gives it one CHK-SETTING-ENVELOPE row with verdict FAIL and the reason "setting outside the
  cell-specification safety envelope" in the pass of every tier that runs with it: the tier-1 UT value fills the UT
  slot of the tier-2 pass as well (interface v2 has no tier-2 UT value), so an abnormal UT gives a row in both passes
  (the report counts a row once per settings sha256 and setting name). The rows are built here, outside the oracle,
  from the setting and its bound only. They judge the setting, never the DUT, and change no other verdict (D-20 open
  points 6, 7): the suite turns each row into a pseudo result SETTING-<name>-ENVELOPE of family SETTINGS that verifies
  no requirement (bms_core/evidence/suite.py setting_pseudo_results); the row's ``req_id`` names the effective-set row
  of the pass that carries the setting, so the traceability shows it as an observation beside that row, never as a
  verdict of it.
* Hazard limits (D-20 item 5, critique C5), for display as design 4.4.1 shows them: 4.25 V and 2.00 V with their
  outcome rows REQ-COV-SAFE-01 and REQ-CUV-SAFE-01, which every effective set keeps unchanged and every closed-loop
  run with a settings record judges on plant.csv (plant-gated); 60 °C, 0 °C while charging (on the UTC row: UT of
  interface v2 shows none, the 0 °C charge limit needs channel UTC of interface v3) and the current limits (1.25 x Np
  x the continuous current of the active region) have no SIL check: temperature is a fixed input in v2, and the
  current limit needs a duration that no decision gives.
* Pre-run problems (critique C1, D-20 open point 9). Per tier: a typed text that is not a number or lies outside the
  magnitude range, a blank field without a recommendation, a value without an envelope bound (a current at a
  temperature that no region of the concept holds: it cannot be judged, D-20 item 4) and a value that makes its trip
  row unusable (wrong sign, recovery threshold on the wrong side) block the whole tier; a resolved trip or recovery
  threshold that puts the generator's nominal input (bms_core/scenarios.py NOMINAL: 3.70 V, 0 A, 25 °C) on the
  tripping side of a channel, or between trip and recovery, blocks the generated families of that tier ("the
  generated scenarios hold <signal> at <nominal>; with this value every scenario trips <channel>"); an OT trip at or
  below the run temperature, or a UT trip at or above it, blocks the closed loop of that tier. The closed-loop jobs
  start each group at a voltage of their own (the scenario's initial SOC), which this module does not know: a COV
  typed below, or a CUV above, that voltage trips every closed-loop run, and ``closed_loop_problems`` gives that
  problem once the caller passes the start values of the selected jobs. The recovery threshold of a voltage or
  temperature trip follows the resolved trip in both tiers (Recovery, below), so it never lies on the wrong side of
  it; the recovery currents stay fixed in both tiers, so a typed current trip at or inside its recovery current (with
  the committed sets a magnitude of 1.00 A or less) gives an unusable row; ``usable_when`` of the setting states that
  range before the run (table_rows), compared as the loader compares, in binary floating point (usable_when_holds).
  A value is never changed (D-20 item 6), and such a value is abnormal only when it lies outside the envelope.
* Recovery (contract I rule (iv), amended by the team lead decision of 2026-11-10: review finding F8b, D-20 open point
  3). The recovery threshold of a voltage or temperature trip moves with the resolved trip: in tier 1 (COV, CUV, OT,
  UT) by recommend.py's hysteresis rule, in tier 2 (COVS, CUVS, OTS) at the distance of the base row of the safety
  set (with REQSET-M50T-3S4P-SAFETY-V0 0.3.0: COVS 0.13 V below the trip, CUVS 0.26 V above, OTS 7 °C below). The
  distance is read from the loaded base row, never written here. The distance and the tier-1 hysteresis are added
  exactly in Decimal to the resolved trip (the typed text, else the recommended value): every digit of a typed number
  is kept, and the exponent of a typed zero pads the result with zeros, as Decimal's own addition does, but never
  beyond the digits of the other terms or 28 (_exact_sum). So typing the recommended value gives the recovery of a
  blank field.
  The recovery currents stay fixed in both tiers (OCC and OCD: recommend.py's recovery current in tier 1, the
  recovery row of the safety set in tier 2). The committed safety set and the approved threshold_setup block of the
  concept do not change: the rule belongs to the sets this module builds, which stay assumed.
* Display (setup screen, check rows, problem texts): volts and amperes with at least two decimal places and
  temperatures in °C in their shortest form, as design 4.4.1 writes them (4.20 V, 16.30 A, 57 °C, |value| <= 34.92 A);
  a typed value is always shown as typed. Records keep the plain decimal strings and the data units (V, A, degC).

``build_requirement_sets`` writes one effective requirement set per tier, overlay-shaped on the committed base
(REQSET-M50T-3S4P-V0 for tier 1, REQSET-M50T-3S4P-SAFETY-V0 for tier 2): the same row ids; one trip row per channel
carrying the resolved threshold, with its applicability narrowed to the run's temperature and Np; the other trip rows
of the channel dropped; every other row copied as the base has it, REQ-COV-SAFE-01 and REQ-CUV-SAFE-01 included. The
template of a channel's row is the base row applicable at (T, Np), else the one whose temperature region holds T, else
the nearest region's (then its title and rationale are replaced: only its channel-level content is kept). The
recovery values follow the Recovery rule above. A tier-2 recovery threshold that moves gets a source and a derivation
that name the rule and the decision (RECOVERY_SOURCE); one that does not move stays the base row's, so typing the
recommended value gives the same row as a blank field, apart from the record of the typed trip itself (source "setup
table entry"). The UT slot of the tier-2 set carries the resolved tier-1 UT. When that value differs from the base
row, its copied_from names the tier-1 effective set where that set exists (written, or the committed file used), else
the tier-1 base row the UT value belongs to (the tier-1 set is not written when tier 1 is blocked, so no file of that
id exists). A built set is not a reviewed set: every row whose base status is ``approved`` is written ``assumed`` and
reqset.approvals is empty (critique C2), so every row stays usable whatever approvals the base carries; a row the base
marks ``undefined`` (REQ-FS-AFTER-01 of V0) stays undefined, as in the base. When no field of a tier is typed and the
base has exactly one usable applicable trip row per channel at (T, Np), equal to the recommended values, the committed
file itself is used (same path and sha256, bound evidence). The DUT configuration of each pass is
``derive_dut_config`` of its effective set (``dut_configs``). The oracle never reads this module, the concept, the
settings or a DUT configuration (tests/python/test_oracle_poc_replay.py bans the import).
"""

from __future__ import annotations

import collections
import copy
import decimal
import hashlib
import math
import numbers
import re
import textwrap
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

import numpy as np
import yaml

from bms_core import recommend as _rec
from bms_core.dut_config import CHANNELS_V2, derive_dut_config
from bms_core.oracle.checks import FAIL, CheckResult
from bms_core.requirements import (ROOT, TRIP_OPERATOR_BY_CHANNEL, UNIT_BY_CHANNEL, RequirementSet, canonical_json,
                                   in_range, load_concept_document, load_requirement_set, oracle_view)
from bms_core.safety_vocab import ABNORMAL_SETTING_EN, DEV11_LABEL, SETTING_ENVELOPE_REASON
from bms_core.scenarios import NOMINAL

# ----------------------------------------------------------------------------------------------- names and files
SCHEMA = "bms-sils/settings/1"
#: Part of the table sha256: change it whenever the form of the written requirement sets changes, so that a set id
#: never names two different files. 1.1: °C in the texts of built sets; the copied_from rule of the tier-2 UT row.
#: 1.2: the recovery threshold of a COVS, CUVS or OTS trip moves with the trip (team lead decision of 2026-11-10).
#: 1.3: a moved tier-2 recovery threshold adds an assumption naming the base recovery it keeps the distance of; a
#: typed zero no longer sets the digits of a recovery; the tier-1 recovery keeps every typed digit (review of
#: 2026-11-10).
FORMAT = "settings-1.3"
CHANNELS_T1 = ("COV", "CUV", "OCC", "OCD", "OT", "UT")
CHANNELS_T2 = ("COVS", "CUVS", "OCCS", "OCDS", "OTS")
V3_ONLY = ("UTC",)
#: The 11 fields of interface v2, in table order.
NAMES = CHANNELS_T1 + CHANNELS_T2
ALL_NAMES = NAMES + V3_ONLY
SLOT_OF = {"COVS": "COV", "CUVS": "CUV", "OCCS": "OCC", "OCDS": "OCD", "OTS": "OT"}
GOAL_OF = {"COV": "SG-OVCH", "CUV": "SG-OVDCH", "OCC": "SG-OCUR", "OCD": "SG-OCUR", "OT": "SG-OTEMP", "UT": "SG-LTCH"}
#: The v2 slots in DUT order (= bms_core.harness_a.dll_runner.CHANNELS_V2).
SLOTS = tuple(CHANNELS_V2)
#: The setting that fills each slot in the pass of a tier: tier 2 has no UT value in v2, so its UT slot carries the
#: resolved tier-1 UT (contract I rule (vi)).
TIER_NAMES = {1: {s: s for s in SLOTS},
              2: {"COV": "COVS", "CUV": "CUVS", "OCC": "OCCS", "OCD": "OCDS", "OT": "OTS", "UT": "UT"}}
SIGNAL_OF = {"COV": "max_group_voltage_v", "CUV": "min_group_voltage_v", "OCC": "pack_current_a",
             "OCD": "pack_current_a", "OT": "temperature_c", "UT": "temperature_c"}
DEFAULT_CONCEPT = ROOT / "requirements" / "safety" / "SC-M50T-3S4P-V0.yaml"
BASE_TIER1 = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
BASE_TIER2 = ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"
#: Built sets are written here never: the folder of the committed oracle sources (the UI selector globs it).
COMMITTED_DIR = ROOT / "requirements"
BUILT_VERSION = "0.0.1"
ROLE = {1: "tier1_operating_limits", 2: "tier2_safety_calibration_profile"}

# ----------------------------------------------------------------------------------------------- check rows
SETTINGS_FAMILY = "SETTINGS"
CHECK_ID = "CHK-SETTING-ENVELOPE"
REASON_CODE = "SETTING_OUTSIDE_ENVELOPE"
PSEUDO_EXPECT = "setting_inside_envelope"
#: The outcome rows of the hazard limits 4.25 V / 2.00 V that every effective set keeps unchanged (D-20 item 5) and
#: that a closed-loop run with a settings record judges on plant.csv, plant-gated (critique C5).
HAZARD_OUTCOME_ROWS = ("REQ-COV-SAFE-01", "REQ-CUV-SAFE-01")
NO_SIL_CHECK = "no SIL check"
INSIDE = "inside"
NOT_JUDGED = "not judged"

# ----------------------------------------------------------------------------------------------- texts
USER_DOC = "setup table entry"
USER_DERIVATION = "user entry (setup table, D-20)"
NO_TEMPERATURE_CHECK = "no SIL check: temperature is a fixed input in v2 (no thermal model)"
NO_CURRENT_CHECK = "no SIL check: the current hazard limit needs a duration that no decision gives"
#: The hazard-limit cell of UT with interface v2 (design 4.4.1): the 0 °C charge limit is on the UTC row.
UT_V2_HAZARD = "– (the 0 °C charge limit needs channel UTC, interface v3)"
PLANT_GATED = ("judged on plant.csv with CHK-OUTCOME-BOUND in every closed-loop run with settings; INCONCLUSIVE "
               "outside the plant validity map")
TIER_TEXT = {1: "tier-1 operating limits", 2: "tier-2 safety calibration profile"}
CHANNEL_TITLE = {"COV": "Cell over-voltage trip", "CUV": "Cell under-voltage trip", "OCC": "Charge over-current trip",
                 "OCD": "Discharge over-current trip", "OT": "Over-temperature trip", "UT": "Under-temperature trip"}
DISPLAY_UNIT = {"V": "V", "A": "A", "degC": "°C"}

# ----------------------------------------------------------------------------------------------- recovery
#: The tier-2 settings whose recovery threshold moves with the resolved trip, at the distance of the base row (team
#: lead decision of 2026-11-10: review finding F8b, D-20 open point 3). In tier 1 the recovery of these slots moves by
#: recommend.py's hysteresis rule (contract I rule (iv)).
RECOVERY_FOLLOWS_T2 = ("COVS", "CUVS", "OTS")
#: The slots whose recovery threshold stays fixed whatever the trip, in both tiers: the recovery currents.
FIXED_RECOVERY_SLOTS = ("OCC", "OCD")
#: The decision behind RECOVERY_FOLLOWS_T2, as the texts of built sets name it.
RECOVERY_DECISION = "team lead decision of 2026-11-10 (D-20 open point 3)"
#: How the usable range of a fixed recovery (Setting.usable_when) compares a trip value with it: as the loader compares
#: the two numbers of the YAML file, in IEEE binary64 floating point (review of 2026-11-10; usable_when_holds).
USABLE_COMPARE = "binary64"
#: The source of a tier-2 recovery threshold that moves with its trip (a requirement-set source {doc, page, item}).
#: The rule applies to the resolved trip, as tier 1's does, so a typed value equal to the recommended one gives the
#: recovery of a blank field.
RECOVERY_SOURCE = {"doc": "docs/safety/decisions.md", "page": None,
                   "item": "Team lead decisions of 2026-11-10 (D-20 open point 3): in a set built from the setup table, "
                           "the recovery threshold of a COVS, CUVS or OTS trip moves with the trip and keeps the "
                           "distance of the recommended row"}

# ----------------------------------------------------------------------------------------------- tier-2 pass
GENERATED_FAMILIES = ("THR", "TIM", "REC", "CYCLE", "INT", "SENS", "COMB", "FS")
#: The generated families of the tier-2 pass when only example scenarios are selected (merged plan, D-20 (d)).
TIER2_EXAMPLES_ONLY_FAMILIES = ("THR", "TIM", "FS")
TIER2_PASS_RULE = ("Every Tier A run adds a second pass of the same DUT with the tier-2 requirement set and its own DUT "
                   "configuration (interface v2 has one slot per channel, so tier 2 runs in isolation): the selected "
                   "generated families, generated again from the tier-2 set; when only example scenarios are selected, "
                   "the families THR, TIM and FS.")

_ROUNDING = {m: getattr(decimal, m) for m in ("ROUND_HALF_UP", "ROUND_HALF_EVEN", "ROUND_HALF_DOWN", "ROUND_UP",
                                              "ROUND_DOWN", "ROUND_CEILING", "ROUND_FLOOR")}
QUANTUM_A = Decimal("0.01")
#: Problem kinds that leave a tier without a complete effective set (nothing is written for it, so no DUT
#: configuration is derived for it either).
UNBUILDABLE = ("not_a_number", "out_of_range", "no_recommendation", "no_row", "no_bound")

# ----------------------------------------------------------------------------------------------- typed numbers
#: A typed setting: plain decimal text in ASCII digits with an optional sign, decimal point and exponent ("4.20",
#: "-34.92", ".5", "4.2e0"). No digit separators ("4_23"), no other scripts' digits, no NaN or infinity.
NUMBER_TEXT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
#: The magnitudes a typed setting may have: 0, or from MIN_MAGNITUDE to MAX_MAGNITUDE. No protection threshold of a
#: pack in V, A or °C comes near either end; outside them a text cannot be judged or written as a requirement value
#: (binary float, the YAML of the effective set) without losing what was typed.
MIN_MAGNITUDE = Decimal("1e-9")
MAX_MAGNITUDE = Decimal("1e6")
#: Accepted values of Np and Ns.
MAX_CELLS = 1000
#: Longest piece of a typed text that a message repeats.
_TEXT_IN_MESSAGE = 40
#: Decimal places a volt or ampere value shows at least (design 4.4.1: 4.20 V, 16.30 A); temperatures show their
#: shortest form (57 °C, -20 °C).
_MIN_PLACES = {"V": 2, "A": 2}
#: Display form of the envelope operators ('abs<=' compares the magnitude of a discharge current).
OP_TEXT = {"<=": "<=", ">=": ">=", "abs<=": "|value| <="}


# ----------------------------------------------------------------------------------------------- numbers
def _dec(x: Any) -> Decimal:
    """A number as a Decimal of its shortest text: 4.2 is Decimal('4.2'), never its binary value."""
    if x is None or isinstance(x, bool):
        raise TypeError(f"not a number: {x!r}")
    if isinstance(x, Decimal):
        return x
    if isinstance(x, float):
        if not math.isfinite(x):
            raise ValueError(f"not a finite number: {x!r}")
        return Decimal(repr(x))
    if isinstance(x, int):
        return Decimal(x)
    return Decimal(str(x))


def num_text(x: Any) -> str:
    """The decimal text of a number, without an exponent: Decimal('4.30') stays '4.30', 1E+2 is '100', -0 is '0'.
    Every number of a settings record is written this way."""
    s = format(_dec(x), "f")
    return s[1:] if s.startswith("-") and _dec(x) == 0 else s


def _opt_text(x: Any) -> Optional[str]:
    return None if x is None else num_text(x)


def _t_text(t: float) -> str:
    """A temperature as a short decimal text: 25.0 is '25', 24.999 is '24.999'."""
    return num_text(_dec(float(t)).normalize())


def _disp(x: Any, unit: str) -> str:
    """A number as the setup screen and the messages show it: volts and amperes with at least two decimal places (4.2
    -> '4.20', 2 -> '2.00'; further places are kept, never rounded), temperatures and other units in their shortest
    form (57.0 -> '57', -20.0 -> '-20'). Exact: the digits are padded or trimmed, nothing is computed."""
    sign, digits, exp = _dec(x).as_tuple()
    if not isinstance(exp, int):
        return str(x)
    places = _MIN_PLACES.get(unit)
    if places is None:
        # drop the trailing zeros after the decimal point in one slice (linear in the number of digits: a long typed
        # text must not make the display quadratic)
        n, k = len(digits), 0
        while k < -exp and k < n - 1 and digits[n - 1 - k] == 0:
            k += 1
        if k:
            digits, exp = digits[:n - k], exp + k
        if exp < 0 and set(digits) == {0}:
            digits, exp = (0,), 0
    elif exp > -places:
        digits, exp = tuple(digits) + (0,) * (exp + places), -places
    return num_text(Decimal((sign, digits, exp)))


def _qty(x: Any, unit: str) -> str:
    """A number with its display unit: '4.20 V', '-34.92 A', '57 °C'."""
    return f"{_disp(x, unit)} {DISPLAY_UNIT.get(unit, unit)}"


def _short(text: Any) -> str:
    """A typed text as a message repeats it: at most _TEXT_IN_MESSAGE characters."""
    s = str(text)
    return s if len(s) <= _TEXT_IN_MESSAGE else s[:_TEXT_IN_MESSAGE] + "..."


def _f32(x: Any) -> float:
    """The value the DUT compares: IEEE binary32 of the number."""
    return float(np.float32(float(x)))


def _exact_sum(*terms: Decimal) -> Decimal:
    """The sum of finite Decimals without rounding its value: the precision is raised to hold every digit of the
    non-zero terms, since a typed text may carry more digits than the 28 of the default context (Decimal addition is
    exact when it fits). A zero term carries no digit, so its exponent sets no precision (_entry_problem accepts a zero
    with any exponent): it pads the result with zeros as Decimal's own addition does, up to that precision, at least
    the 28 digits of the default context. So a typed '0.000' still gives the three places of its text (-0.130 V for a
    COVS recovery), while '0E-100000' gives no 100000-digit number and '0E-999999999999999999' no precision error
    (review of 2026-11-10); a zero sum is never longer than the precision either."""
    nonzero = [t for t in terms if not t.is_zero()]
    hi = max([0] + [t.adjusted() for t in nonzero])
    lo = min([0] + [int(t.as_tuple().exponent) for t in nonzero])
    with decimal.localcontext() as ctx:
        ctx.prec = max(ctx.prec, hi - lo + len(nonzero) + 2)
        total = Decimal(0)
        for t in terms:
            total += t
        sign, _, exp = total.as_tuple()
        if total.is_zero() and int(exp) < -ctx.prec:
            total = Decimal((sign, (0,), -ctx.prec))
        return total


def _entry_problem(text: str) -> Optional[tuple[str, str]]:
    """Why a typed text cannot be used as a setting, as (problem kind, text), or None when it can (NUMBER_TEXT, a
    magnitude of 0 or from MIN_MAGNITUDE to MAX_MAGNITUDE). The check needs no arithmetic, so no text can make it
    raise."""
    t = str(text)
    if not NUMBER_TEXT.fullmatch(t):
        return "not_a_number", f"'{_short(t)}' is not a number; enter a decimal number (for example 4.20)"
    try:
        d = Decimal(t)
    except (InvalidOperation, ValueError, ArithmeticError):
        d = None
    if d is None or not d.is_finite() or (not d.is_zero() and not MIN_MAGNITUDE <= d.copy_abs() <= MAX_MAGNITUDE):
        return "out_of_range", (f"'{_short(t)}' lies outside the range a setting can take (0, or a magnitude from "
                                f"{format(MIN_MAGNITUDE, 'f')} to {format(MAX_MAGNITUDE, 'f')}); enter a decimal "
                                "number (for example 4.20)")
    return None


def _parse(text: str) -> Optional[Decimal]:
    """The Decimal of a typed text (exactly as typed), or None when the text cannot be a setting (_entry_problem)."""
    if text is None or _entry_problem(text) is not None:
        return None
    return Decimal(str(text))


# ----------------------------------------------------------------------------------------------- concept and bases
_CONCEPT_CACHE: dict = {}
_BASE_CACHE: dict = {}


def _file_key(path: Path) -> tuple[str, str]:
    p = Path(path)
    return str(p.resolve()), hashlib.sha256(p.read_bytes()).hexdigest()


def _view_from_doc(doc: dict, *, sha256: Optional[str] = None, path: Optional[Path] = None) -> dict:
    """The parts of a safety-concept document this module reads (a small, deep-copied view). Without the file's
    sha256 (a document given in memory) the view is identified by the sha256 of the document's canonical JSON."""
    head = doc["safety_concept"]
    goals = {g["id"]: copy.deepcopy(g) for g in doc.get("safety_goals") or [] if isinstance(g, dict) and "id" in g}
    env = copy.deepcopy(doc.get("setting_envelope") or {})
    if not env.get("rows"):
        raise ValueError(f"the safety concept {head.get('id')} has no setting_envelope rows (D-20)")
    view = {"id": head["id"], "version": str(head["version"]), "sha256": sha256, "path": None if path is None else Path(path),
            "goals": goals, "envelope": env}
    _check_current_rules(view)
    if view["sha256"] is None:
        view["sha256"] = hashlib.sha256(canonical_json(doc).encode("utf-8")).hexdigest()
    return view


def _check_current_rules(view: dict) -> None:
    """The current bound of D-20 item 3 and the recommended tier-2 current of D-03 are one rule (1.2 x Np x the cell's
    continuous current of the active region), written twice in the concept: as the ``factor`` of every region row
    (SG-OCUR detection_thresholds) and as the ``rule`` of the setting_envelope rows. If the two factors differed, a
    recommended value could lie outside its own bound, so the view is refused (fail closed, ValueError)."""
    for row in view["envelope"].get("rows") or []:
        rule = row.get("rule") if isinstance(row.get("rule"), dict) else None
        if not rule:
            continue
        if rule.get("factor") is None:
            raise ValueError(f"the safety concept {view['id']}: a setting_envelope rule without a factor")
        factor = _dec(rule.get("factor"))
        for reg in _regions(view, str(rule.get("regions_from", ""))):
            if reg.get("direction") != rule.get("direction"):
                continue
            if reg.get("factor") is None or _dec(reg.get("factor")) != factor:
                raise ValueError(
                    f"the safety concept {view['id']}: the setting_envelope rule of {', '.join(row.get('channels') or [])} "
                    f"has factor {num_text(factor)}, but the {rule.get('direction')} region from {reg.get('min')} to "
                    f"{reg.get('max')} of {rule.get('regions_from')} has factor {reg.get('factor')}; the recommended "
                    "tier-2 current would not lie on its own bound (D-03, D-20)")


def _concept_view(path: Path) -> dict:
    """The concept view of a concept file, loaded with load_concept_document (schema-validated, fail closed); cached by
    the file's path and sha256."""
    key = _file_key(path)
    if key not in _CONCEPT_CACHE:
        doc, sha = load_concept_document(path)
        _CONCEPT_CACHE[key] = _view_from_doc(doc, sha256=sha, path=Path(path))
    return _CONCEPT_CACHE[key]


def _as_view(concept: Any) -> dict:
    """A concept view from a path, a concept document, a view, or an object with ``doc`` (and ``sha256``, ``path``)."""
    if concept is None:
        return _concept_view(DEFAULT_CONCEPT)
    if isinstance(concept, (str, Path)):
        return _concept_view(Path(concept))
    if isinstance(concept, dict) and "goals" in concept and "envelope" in concept:
        return concept
    doc = getattr(concept, "doc", concept)
    if isinstance(doc, dict) and "safety_concept" in doc:
        return _view_from_doc(doc, sha256=getattr(concept, "sha256", None), path=getattr(concept, "path", None))
    raise TypeError(f"not a safety concept: {type(concept).__name__}")


def _load_base(path: Path) -> RequirementSet:
    """A committed base requirement set (schema-validated by the loader); cached by path and sha256. Never mutated."""
    key = _file_key(path)
    if key not in _BASE_CACHE:
        _BASE_CACHE[key] = load_requirement_set(path)
    return _BASE_CACHE[key]


def _rel(path: Optional[Path]) -> Optional[str]:
    """A path as text: relative to the repository with '/' when it lies inside it, else absolute."""
    if path is None:
        return None
    p = Path(path).resolve()
    try:
        return p.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def _abs(text: str) -> Path:
    p = Path(text)
    return p if p.is_absolute() else ROOT / p


# ----------------------------------------------------------------------------------------------- data classes
@dataclass
class Setting:
    """One field of the setup table. ``value`` is the Decimal in force (the typed text, else the recommended value);
    ``source`` says which: 'user', 'recommended' or 'none' (no value: ``why_none``). ``bound`` is the envelope bound
    {op: '<=' | '>=' | 'abs<=', value: Decimal, unit, basis, interface, text}; ``inside`` is None when there is no value
    or no bound. ``req_id`` is the trip row that carries the setting in the effective set of its tier (the id of the
    base row used as its template, ``template_id``); ``recovery`` is the recovery threshold of that row: it follows
    the resolved trip for a voltage or temperature channel (tier 1 by recommend.py's hysteresis rule; tier 2, COVS,
    CUVS and OTS, at the distance of the base row: team lead decision of 2026-11-10) and stays fixed for a current
    channel. ``usable_when`` {op: '>' | '<', value: Decimal, unit, compare: 'binary64', text} is set where that
    recovery threshold stays fixed whatever the trip value (OCC and OCD in both tiers: recommend.py's recovery current
    in tier 1, the safety set's recovery row in tier 2): a trip on the far side of it makes the row unusable
    (REQ_INVALID), so the setup screen states the range before the run. The range is compared as the loader compares,
    in binary floating point (usable_when_holds). It is None where the recovery follows the trip."""
    name: str
    tier: int
    slot: Optional[str]
    typed: Optional[str]
    value: Optional[Decimal]
    unit: str
    source: str
    recommended: Optional[Decimal]
    why_none: str
    hazard_limit: dict
    bound: Optional[dict]
    inside: Optional[bool]
    abnormal: bool
    req_id: Optional[str]
    template_id: Optional[str]
    row_problem: Optional[str] = None
    interface: str = "v2"
    basis: str = ""
    recovery: Optional[Decimal] = None
    template_how: Optional[str] = None
    derivation: str = ""
    rec_fields: dict = field(default_factory=dict, repr=False)
    usable_when: Optional[dict] = None

    @property
    def status(self) -> str:
        """'abnormal setting' (D-20 item 4), 'inside', or 'not judged' (no value or no bound)."""
        return ABNORMAL_SETTING_EN if self.abnormal else INSIDE if self.inside else NOT_JUDGED

    @property
    def value_text(self) -> Optional[str]:
        """The value as data text: the typed text for a user value, else its decimal text."""
        if self.source == "user":
            return self.typed
        return _opt_text(self.value)

    @property
    def shown(self) -> Optional[str]:
        """The value as the setup screen shows it: the typed text for a user value (never reformatted), else the
        display form of the recommended value (4.20 V, 57 °C)."""
        if self.source == "user":
            return self.typed
        return None if self.value is None else _disp(self.value, self.unit)

    def to_dict(self) -> dict:
        """JSON form; every number is a decimal string."""
        b = None
        if self.bound is not None:
            b = {k: (num_text(v) if k == "value" and v is not None else v) for k, v in self.bound.items()}
        h = {k: (num_text(v) if k == "value" and v is not None else v) for k, v in self.hazard_limit.items()}
        u = None if self.usable_when is None else {**self.usable_when, "value": num_text(self.usable_when["value"])}
        return {"name": self.name, "tier": self.tier, "slot": self.slot, "interface": self.interface, "unit": self.unit,
                "typed": self.typed, "value": self.value_text, "source": self.source,
                "recommended": _opt_text(self.recommended), "why_none": self.why_none, "basis": self.basis,
                "derivation": self.derivation, "recovery": _opt_text(self.recovery), "bound": b, "hazard_limit": h,
                "inside": self.inside, "abnormal": self.abnormal, "status": self.status, "req_id": self.req_id,
                "template_id": self.template_id, "template_how": self.template_how, "row_problem": self.row_problem,
                "usable_when": u}


@dataclass
class SettingsTable:
    """The resolved setup table of one run: conditions (temperature_c, np, ns), the 12 settings (``rows``: the 11 v2
    fields and UTC), the concept {id, version, sha256, path}, the normalised entries {name: typed text | None}, the
    base sets, the template row of every slot of each tier, the pre-run problems and ``sha256``, the canonical JSON
    hash of the inputs and of what they resolve to. The same entries and conditions give the same sha256 and so the
    same set ids."""
    temperature_c: float
    np: int
    ns: Optional[int]
    rows: list
    concept: dict
    entries: dict
    sha256: str
    bases: dict = field(default_factory=dict)
    templates: dict = field(default_factory=dict)
    problems: list = field(default_factory=list)
    reuse: dict = field(default_factory=dict)

    def setting(self, name: str) -> Setting:
        for s in self.rows:
            if s.name == name:
                return s
        raise KeyError(name)

    def slot_settings(self, tier: int) -> list[tuple[str, Setting]]:
        """(slot, setting) in DUT slot order for the pass of a tier (tier 2: the UT slot carries the tier-1 UT)."""
        tier = _tier(tier)
        return [(slot, self.setting(TIER_NAMES[tier][slot])) for slot in SLOTS]

    def abnormal_settings(self, tier: Optional[int] = None) -> list[Setting]:
        """The abnormal settings the pass of a tier runs with, in DUT slot order: the tier's own fields and, for tier
        2, the tier-1 UT that fills its UT slot (interface v2 has no tier-2 UT value, contract I rule (vi)), so an
        abnormal UT belongs to both passes. With tier None: every abnormal field of the table once, in table order."""
        if tier is None:
            return [self.setting(n) for n in NAMES if self.setting(n).abnormal]
        return [s for _, s in self.slot_settings(tier) if s.abnormal]

    def pass_row_id(self, tier: int, setting: Setting) -> Optional[str]:
        """The id of the row of the tier's effective set that carries ``setting`` (its slot's template row)."""
        tier = _tier(tier)
        for slot, s in self.slot_settings(tier):
            if s is setting or s.name == setting.name:
                return (self.templates.get(f"tier{tier}", {}).get(slot) or {}).get("id")
        return None

    def tier_problems(self, tier: int) -> list[dict]:
        tier = _tier(tier)
        return [p for p in self.problems if p["tier"] == tier]

    def blocked(self, tier: int) -> dict:
        """Why a tier cannot run: {'tier': the whole tier, 'generated': its generated Tier A families, 'tier_b': its
        closed loop}; None where nothing blocks. A reason that blocks the tier blocks the other two as well."""
        probs = self.tier_problems(tier)

        def join(scopes) -> Optional[str]:
            texts = list(dict.fromkeys(p["text"] for p in probs if p["scope"] in scopes))
            return "; ".join(texts) or None
        return {"tier": join(("tier",)), "generated": join(("tier", "generated")), "tier_b": join(("tier", "tier_b"))}

    def set_id(self, tier: int) -> str:
        """The id of the effective set of a tier: the base id when the committed file is used, else
        REQSET-UI-T<tier>-<first 8 hex of the table sha256, upper case>."""
        tier = _tier(tier)
        if self.reuse.get(f"tier{tier}"):
            return self.bases[f"tier{tier}"]["id"]
        return f"REQSET-UI-T{tier}-{self.sha256[:8].upper()}"

    def set_version(self, tier: int) -> str:
        tier = _tier(tier)
        return self.bases[f"tier{tier}"]["version"] if self.reuse.get(f"tier{tier}") else BUILT_VERSION

    def to_dict(self) -> dict:
        """JSON form (the UI keeps it in its session; ``table_from_dict`` resolves it again)."""
        return {"schema": SCHEMA, "sha256": self.sha256, "temperature_c": _t_text(self.temperature_c),
                "np": str(self.np), "ns": None if self.ns is None else str(self.ns),
                "concept": {"id": self.concept["id"], "version": self.concept["version"],
                            "sha256": self.concept["sha256"], "path": _rel(self.concept.get("path"))},
                "bases": {k: {**v, "path": _rel(v["path"])} for k, v in self.bases.items()},
                "entries": dict(self.entries), "rows": [s.to_dict() for s in self.rows],
                "templates": copy.deepcopy(self.templates), "problems": [dict(p) for p in self.problems],
                "blocked": {f"tier{t}": self.blocked(t) for t in (1, 2)}, "reuse": dict(self.reuse),
                "set_ids": {f"tier{t}": self.set_id(t) for t in (1, 2)}}


def _tier(tier: Any) -> int:
    t = {"1": 1, "2": 2, "tier1": 1, "tier2": 2}.get(str(tier).strip().lower())
    if t is None or isinstance(tier, bool):
        raise ValueError(f"tier must be 1 or 2, not {tier!r}")
    return t


# ----------------------------------------------------------------------------------------------- entries
def normalise_entries(entries: Optional[Mapping[str, Any]]) -> dict:
    """{name: typed text | None} for the 11 v2 names. Keys are case-insensitive; a missing key, None and an empty or
    blank text are blank; surrounding whitespace is dropped (it is not part of a value); numbers are taken as their
    text. ValueError for an unknown name, for two keys that name the same setting ('COV' and 'cov': which one counts
    would be a guess), for a value of UTC (interface v3 only) and for a value that is not text or a number."""
    out: dict = {n: None for n in NAMES}
    seen: dict = {}
    for key, raw in dict(entries or {}).items():
        name = str(key).strip().upper()
        if name in seen:
            raise ValueError(f"the setting {name} is given twice (as {seen[name]!r} and {key!r}); give it once")
        seen[name] = key
        if name in V3_ONLY:
            if raw is not None and str(raw).strip() != "":
                raise ValueError(f"{name} is a channel of DUT interface v3; interface v2 has no slot for it, so it takes no "
                                 "value here (leave it blank)")
            continue
        if name not in NAMES:
            raise ValueError(f"unknown setting {key!r}: expected one of {', '.join(NAMES)}")
        if raw is None:
            continue
        if isinstance(raw, bool) or not isinstance(raw, (str, int, float, Decimal)):
            raise ValueError(f"{name}: a setting is a number or its text, not {type(raw).__name__}")
        text = (repr(raw) if isinstance(raw, float) else str(raw)).strip()
        out[name] = text or None
    return out


# ----------------------------------------------------------------------------------------------- recommendations
def _tier1_recommendation(slot: str, temperature_c: float, np_cells: int) -> dict:
    """recommend.py's value for a tier-1 channel: {value, recovery, basis 'assumed', derivation, fields} or
    {value None, why_none}."""
    try:
        r = _rec.recommend(slot, temperature_c=temperature_c, np_cells=np_cells)
    except ValueError as e:
        return {"value": None, "why_none": f"no recommended value at {_t_text(temperature_c)} °C; enter a value",
                "detail": str(e)}
    f = r.to_requirement_fields()["condition_threshold"]
    return {"value": _dec(r.trip), "recovery": _dec(r.recovery), "basis": "assumed", "derivation": r.derivation,
            "fields": {"source": copy.deepcopy(f["source"]), "derivation": f["derivation"],
                       "assumptions": list(f.get("assumptions") or [])}}


def _regions(view: dict, regions_from: str) -> list:
    goal_id, _, key = str(regions_from).partition(".")
    return list((view["goals"].get(goal_id) or {}).get(key) or [])


def _region(regions: list, direction: str, temperature_c: float) -> Optional[dict]:
    """The region of a direction whose range [min, max] (or [min, max) when max_exclusive) holds the temperature."""
    for reg in regions:
        if reg.get("direction") == direction and in_range(
                {"min": reg.get("min"), "max": reg.get("max"), "max_exclusive": reg.get("max_exclusive") is True},
                temperature_c):
            return reg
    return None


def _rule(factor: Any, np_cells: int, cell_a: Any, *, quantum: Decimal = QUANTUM_A,
          mode: str = "ROUND_HALF_UP") -> tuple[Decimal, Decimal]:
    """(exact, rounded) of factor x Np x the cell current, in Decimal, rounded to ``quantum`` with ``mode``."""
    exact = _dec(factor) * Decimal(int(np_cells)) * _dec(cell_a)
    return exact, exact.quantize(quantum, rounding=_ROUNDING[mode])


def _rounding_of(view: dict, name: str) -> tuple[Decimal, str]:
    """(quantum, mode) of the current rule of a setting: the rounding its setting_envelope row gives (D-20 open point
    10: ROUND_HALF_UP to 0.01 A), so that the recommended tier-2 current and the bound are one computation."""
    try:
        rule = _envelope_row(view, name).get("rule") or {}
    except ValueError:
        rule = {}
    rnd = rule.get("rounding") or {}
    mode = str(rnd.get("mode", "ROUND_HALF_UP"))
    if mode not in _ROUNDING:
        raise ValueError(f"unknown rounding mode {mode!r} in the setting envelope")
    return _dec(rnd.get("quantum", QUANTUM_A)), mode


def _rounded_text(mode: str) -> str:
    """'half-up' for ROUND_HALF_UP, 'half-even' for ROUND_HALF_EVEN, ..."""
    return mode.lower().replace("round_", "").replace("_", "-")


def _tier2_recommendation(name: str, temperature_c: float, np_cells: int, view: dict) -> dict:
    """The D-03 value of a tier-2 channel (or UTC): {value, basis (the value's status in the concept), derivation,
    fields} or {value None, why_none}. A current is the factor of its region x Np x the cell's continuous current,
    rounded as its setting_envelope rule says (the same computation as its bound, envelope_bound)."""
    slot = SLOT_OF.get(name)
    if slot in ("OCC", "OCD"):
        direction = "charge" if slot == "OCC" else "discharge"
        reg = _region(_regions(view, f"{GOAL_OF[slot]}.detection_thresholds"), direction, temperature_c)
        if reg is None:
            return {"value": None, "why_none": f"no recommended value at {_t_text(temperature_c)} °C; enter a value",
                    "detail": f"no {direction} region of {GOAL_OF[slot]} detection_thresholds holds the temperature"}
        quantum, mode = _rounding_of(view, name)
        exact, rounded = _rule(reg["factor"], np_cells, reg["cell_continuous_a"], quantum=quantum, mode=mode)
        value = rounded if slot == "OCC" else -rounded
        prod = f"{num_text(_dec(reg['factor']))} x Np({int(np_cells)}) x {num_text(_dec(reg['cell_continuous_a']))} A"
        how = _rounded_text(mode)
        if slot == "OCC":
            text = (f"{prod} = {num_text(exact.normalize())} A, rounded {how} to {num_text(rounded)} A "
                    "(D-03 rule for this pack, D-20)")
        else:
            text = (f"-({prod}) = -{num_text(exact.normalize())} A, rounded {how} to {num_text(value)} A "
                    "(D-03 rule for this pack, D-20)")
        return {"value": value, "basis": str(reg.get("status", "assumed")), "derivation": text,
                "fields": {"derivation": text}}
    goal_id = GOAL_OF["UT"] if name == "UTC" else GOAL_OF[slot]
    dt = (view["goals"].get(goal_id) or {}).get("detection_threshold") or {}
    if dt.get("value") is None:
        return {"value": None, "why_none": f"no recommended value at {_t_text(temperature_c)} °C; enter a value",
                "detail": f"the safety concept gives {goal_id} no detection threshold"}
    text = f"detection threshold of the safety concept {view['id']} {view['version']} (D-03)"
    return {"value": _dec(dt["value"]), "basis": str(dt.get("status", "assumed")), "derivation": text,
            "fields": {"derivation": text}}


def recommended_tier2(name: str, *, temperature_c: float, np_cells: int, concept: Any = None) -> Optional[Decimal]:
    """The recommended tier-2 value of COVS / CUVS / OTS / UTC (the D-03 detection thresholds of the concept) or of
    OCCS / OCDS (sign x (factor x Np x the cell's continuous current of the region that holds the temperature),
    ROUND_HALF_UP to 0.01 A), as a Decimal; None where no region holds the temperature. ``concept``: a concept path,
    document or view (default: the committed concept)."""
    if name not in CHANNELS_T2 + V3_ONLY:
        raise ValueError(f"{name!r} is not a tier-2 setting")
    return _tier2_recommendation(name, float(temperature_c), int(np_cells), _as_view(concept))["value"]


def _recovery_distance(raw: Mapping[str, Any]) -> Optional[Decimal]:
    """The distance of a row's recovery threshold from its trip threshold (recovery minus trip, exactly in Decimal),
    read from the row itself; None when the row has no recovery threshold or no trip threshold."""
    try:
        trip = _dec(((raw.get("condition") or {}).get("threshold") or {}).get("value"))
        rec = _dec((((raw.get("recovery") or {}).get("condition") or {}).get("threshold") or {}).get("value"))
    except (TypeError, ValueError, AttributeError, InvalidOperation):
        return None
    if not (trip.is_finite() and rec.is_finite()):
        return None
    return _exact_sum(rec, trip.copy_negate())


def _tier2_recovery(name: str, trip: Decimal, base: RequirementSet, rid: str) -> Optional[Decimal]:
    """The recovery threshold of the tier-2 row that carries ``trip``, built from the base row ``rid``: for COVS, CUVS
    and OTS (RECOVERY_FOLLOWS_T2) the trip plus the distance of the base row, read from the loaded row and added
    exactly (team lead decision of 2026-11-10; the trip of the base row gives its own recovery); for the currents the
    recovery of the base row itself (fixed, contract I rule (iv)). None when the base row has no recovery threshold."""
    fixed = _base_value(base, rid, "recovery", "condition", "threshold", "value")
    if fixed is None or name not in RECOVERY_FOLLOWS_T2:
        return fixed
    distance = _recovery_distance(base.raw_items.get(rid) or {})
    return fixed if distance is None else _exact_sum(trip, distance)


def _tier1_recovery(slot: str, trip: Decimal) -> Decimal:
    """The tier-1 recovery threshold by recommend.py's hysteresis rule on the resolved trip (contract I rule (iv)),
    added exactly as the tier-2 distance is (_exact_sum): a typed text with more digits than the 28 of the default
    context keeps every digit in its recovery (review of 2026-11-10); where the sum fits in those 28 digits the result
    is the one of the default context, digit for digit."""
    if slot == "COV":
        return _exact_sum(trip, _dec(_rec.DEFAULT_HYSTERESIS_V["COV"]).copy_negate())
    if slot == "CUV":
        return _exact_sum(trip, _dec(_rec.DEFAULT_HYSTERESIS_V["CUV"]))
    if slot == "OT":
        return _exact_sum(trip, _dec(_rec.DEFAULT_TEMPERATURE_HYSTERESIS_C).copy_negate())
    if slot == "UT":
        return _exact_sum(trip, _dec(_rec.DEFAULT_TEMPERATURE_HYSTERESIS_C))
    if slot == "OCC":
        return _dec(_rec.DEFAULT_RECOVERY_CURRENT_A)
    if slot == "OCD":
        return -_dec(_rec.DEFAULT_RECOVERY_CURRENT_A)
    raise ValueError(f"unknown channel {slot!r}")


# ----------------------------------------------------------------------------------------------- bounds and limits
def _envelope_row(view: dict, name: str) -> dict:
    for row in view["envelope"].get("rows") or []:
        if name in (row.get("channels") or []):
            return row
    raise ValueError(f"the setting envelope of {view['id']} has no row for {name}")


def envelope_bound(name: str, *, temperature_c: float, np_cells: int, concept: Any = None) -> dict:
    """The envelope bound of a setting from the concept's ``setting_envelope`` (D-20 item 3): {op, value (Decimal;
    for 'abs<=' the magnitude), unit (the data unit: V, A, degC), basis, interface, text (as shown: '<= 4.23 V',
    '|value| <= 34.92 A', '<= 57 °C'), derivation}; for a current, factor x Np x the cell's continuous current of the
    region that holds the temperature, rounded as the row says (ROUND_HALF_UP to 0.01 A). ``value`` and ``text`` are
    None (with ``why_none``) when no region holds the temperature."""
    view = _as_view(concept)
    row = _envelope_row(view, name)
    op, unit = str(row["operator"]), str(row.get("unit", ""))
    if op not in OP_TEXT:
        raise ValueError(f"unknown envelope operator {op!r}")
    out = {"op": op, "value": None, "unit": unit, "basis": str(row.get("basis", "")),
           "interface": str(row.get("interface", "v2")), "text": None, "derivation": ""}
    if "value" in row and row["value"] is not None:
        out["value"] = _dec(row["value"])
    else:
        rule = row.get("rule") or {}
        reg = _region(_regions(view, rule.get("regions_from", "")), rule.get("direction"), float(temperature_c))
        if reg is None:
            out["why_none"] = (f"no {rule.get('direction')} region of {rule.get('regions_from')} holds "
                               f"{_t_text(temperature_c)} °C")
            return out
        quantum, mode = _rounding_of(view, name)
        exact, out["value"] = _rule(rule["factor"], np_cells, reg["cell_continuous_a"], quantum=quantum, mode=mode)
        out["derivation"] = (f"{num_text(_dec(rule['factor']))} x Np({int(np_cells)}) x "
                             f"{num_text(_dec(reg['cell_continuous_a']))} A = {num_text(exact.normalize())} A, "
                             f"{mode.lower().replace('_', ' ')} to {num_text(out['value'])} A")
    out["text"] = f"{OP_TEXT[op]} {_qty(out['value'], unit)}"
    return out


def _inside(op: str, value: Decimal, bound: Decimal, *, on_bound_inside: bool = True) -> bool:
    """The comparison of D-20 item 3 in Decimal, exactly: ``copy_abs`` gives the magnitude of a discharge current
    without rounding it to the context precision (abs() would round a text of more than 28 digits)."""
    if op == "<=":
        return value <= bound if on_bound_inside else value < bound
    if op == ">=":
        return value >= bound if on_bound_inside else value > bound
    if op == "abs<=":
        return value.copy_abs() <= bound if on_bound_inside else value.copy_abs() < bound
    raise ValueError(f"unknown envelope operator {op!r}")


def hazard_limit(name: str, *, temperature_c: float, np_cells: int, concept: Any = None) -> dict:
    """The hazard limit shown next to a setting (D-20 item 5): {op, value (Decimal or None), unit, condition, goal,
    check, note, text}. ``check`` is '<row> (Tier B, plant-gated)' for the goals with an outcome row in the concept
    (``l2_check``: 4.25 V REQ-COV-SAFE-01, 2.00 V REQ-CUV-SAFE-01), else 'no SIL check' with the reason (critique C5).
    UT of interface v2 (one channel for both directions) shows no hazard limit, as design 4.4.1 does: the 0 °C limit
    while charging belongs to channel UTC of interface v3 and is shown on the UTC row."""
    view = _as_view(concept)
    slot = "UT" if name in V3_ONLY else SLOT_OF.get(name, name)
    goal_id = GOAL_OF[slot]
    goal = view["goals"].get(goal_id) or {}
    hl = goal.get("hazard_limit") or {}
    l2 = [c for c in goal.get("l2_check") or [] if isinstance(c, dict) and c.get("req")]
    out = {"op": None, "value": None, "unit": hl.get("unit"), "condition": hl.get("condition"), "goal": goal_id,
           "check": f"{l2[0]['req']} (Tier B, plant-gated)" if l2 else NO_SIL_CHECK, "note": "", "text": ""}
    if name == "UT":
        out.update({"condition": None, "check": NO_SIL_CHECK,
                    "note": f"{NO_SIL_CHECK}: interface v2 has no channel for the 0 °C charge limit; it needs channel UTC "
                            "(interface v3)",
                    "text": UT_V2_HAZARD})
        return out
    if hl.get("value") is not None:
        out["op"], out["value"] = str(hl.get("must_stay")), _dec(hl["value"])
    elif slot in ("OCC", "OCD"):
        direction = "charge" if slot == "OCC" else "discharge"
        reg = _region(_regions(view, f"{goal_id}.detection_thresholds"), direction, float(temperature_c))
        out["unit"], out["condition"] = "A", "sustained"
        out["op"] = "<=" if slot == "OCC" else "abs<="
        if reg is not None and reg.get("hazard_factor") is not None:
            out["value"] = _rule(reg["hazard_factor"], np_cells, reg["cell_continuous_a"])[1]
    unit = out["unit"] or ""
    if l2:
        out["note"] = PLANT_GATED
    elif unit == "degC":
        out["note"] = NO_TEMPERATURE_CHECK
    elif unit == "A":
        out["note"] = NO_CURRENT_CHECK
    if out["value"] is not None:
        out["text"] = (f"{OP_TEXT.get(out['op'], out['op'])} {_qty(out['value'], unit)}"
                       + (f", {out['condition']}" if out["condition"] else ""))
    else:
        out["text"] = str(hl.get("rule") or "")
    return out


# ----------------------------------------------------------------------------------------------- templates
def _temperature_distance(row: dict, t: float) -> float:
    rng = (row.get("applicability") or {}).get("temperature_c")
    if not isinstance(rng, dict):
        return 0.0
    lo, hi = rng.get("min"), rng.get("max")
    d = 0.0
    if isinstance(lo, (int, float)) and not isinstance(lo, bool) and t < lo:
        d = lo - t
    if isinstance(hi, (int, float)) and not isinstance(hi, bool) and t > hi:
        d = max(d, t - hi)
    return float(d)


def _template(base: RequirementSet, slot: str, t: float, np_cells: int) -> Optional[dict]:
    """The base trip row a channel's effective row is built from (contract I rule (ii)): the row applicable at
    (T, Np), else the row whose temperature region holds T, else the row of the nearest region (then only its
    channel-level content is kept). Usable rows first, file order otherwise. None when the base has no trip row of
    the channel."""
    trips = [r for r in base.trips() if r.channel == slot]
    if not trips:
        return None

    def first(rows):
        return sorted(rows, key=lambda r: not r.usable)[0]
    app = [r for r in base.applicable_trips(temperature_c=t, np_cells=np_cells, tier="A") if r.channel == slot]
    if app:
        return {"id": first(app).id, "how": "applicable"}
    reg = [r for r in trips if in_range((r.data.get("applicability") or {}).get("temperature_c"), t)]
    if reg:
        return {"id": first(reg).id, "how": "region"}
    best = min(sorted(trips, key=lambda r: not r.usable), key=lambda r: _temperature_distance(r.data, t))
    return {"id": best.id, "how": "nearest"}


def _base_value(base: RequirementSet, rid: str, *keys: str) -> Optional[Decimal]:
    node: Any = base.raw_items.get(rid) or {}
    for k in keys:
        node = node.get(k) if isinstance(node, dict) else None
    try:
        return None if node is None else _dec(node)
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------------------------------------- resolve
def _problem(tier: int, name: str, scope: str, kind: str, text: str) -> dict:
    return {"tier": tier, "name": name, "scope": scope, "kind": kind, "text": text}


def _row_value_problems(slot: str, value: Decimal, recovery: Optional[Decimal], unit: str = "") -> list[str]:
    """The loader's semantic rules of a trip row that depend on the value (bms_core.requirements, trip rows): the sign
    of the current thresholds and the side of the recovery threshold, compared in float as the loader compares them."""
    p: list[str] = []
    v = float(value)
    if slot == "OCD" and v >= 0:
        p.append("an OCD trip threshold must be negative (+charge / -discharge convention)")
    if slot == "OCC" and v < 0:
        p.append("an OCC trip threshold must not be negative")
    if recovery is not None:
        r = float(recovery)
        if TRIP_OPERATOR_BY_CHANNEL[slot] == ">=" and not r < v:
            p.append(f"the recovery threshold {_qty(recovery, unit)} must lie below the trip threshold")
        if TRIP_OPERATOR_BY_CHANNEL[slot] == "<=" and not r > v:
            p.append(f"the recovery threshold {_qty(recovery, unit)} must lie above the trip threshold")
        if slot == "OCD" and r > 0:
            p.append("an OCD recovery threshold must not be positive")
    return p


def _trips_at(slot: str, x: float, trip: Decimal) -> bool:
    """True when the input value x lies on the tripping side of the trip threshold (binary32, as the DUT compares)."""
    return _f32(x) >= _f32(trip) if TRIP_OPERATOR_BY_CHANNEL[slot] == ">=" else _f32(x) <= _f32(trip)


def _recovers_at(slot: str, x: float, recovery: Decimal) -> bool:
    return _f32(x) <= _f32(recovery) if TRIP_OPERATOR_BY_CHANNEL[slot] == ">=" else _f32(x) >= _f32(recovery)


def _here(s: Setting) -> str:
    """'<name> <value> <unit>' of a setting as a message names it (a typed value as typed)."""
    return f"{s.name} {_short(s.shown)} {DISPLAY_UNIT.get(s.unit, s.unit)}"


def _tier_problems(tier: int, slots: list, t: float, bases: dict, templates: dict) -> list[dict]:
    out: list[dict] = []
    for slot, s in slots:
        if templates.get(slot) is None:
            out.append(_problem(tier, s.name, "tier", "no_row",
                                f"{s.name}: the base set {bases[f'tier{tier}']['id']} has no {slot} trip row"))
            continue
        if s.source == "user" and s.value is None:
            kind, text = _entry_problem(s.typed) or ("not_a_number", f"'{_short(s.typed)}' is not a number")
            out.append(_problem(tier, s.name, "tier", kind, f"{s.name}: {text}"))
            continue
        if s.value is None:
            out.append(_problem(tier, s.name, "tier", "no_recommendation", f"{s.name}: {s.why_none}"))
            continue
        here = _here(s)
        if (s.bound or {}).get("value") is None:
            why = (s.bound or {}).get("why_none") or "the setting envelope gives none"
            out.append(_problem(tier, s.name, "tier", "no_bound",
                                f"{here}: no envelope bound ({why}); a setting that cannot be judged against the safety "
                                "envelope (D-20) does not run"))
        for text in _row_value_problems(slot, s.value, s.recovery, s.unit):
            out.append(_problem(tier, s.name, "tier", "row_invalid",
                                f"{here}: {text}, so its row is unusable (REQ_INVALID) and no DUT configuration can be "
                                "derived; the value is kept as entered"))
        sig = SIGNAL_OF[slot]
        nominal = NOMINAL[sig]
        nom = _qty(nominal, UNIT_BY_CHANNEL[slot])
        if _trips_at(slot, nominal, s.value):
            out.append(_problem(tier, s.name, "generated", "nominal_trips",
                                f"{here}: the generated scenarios hold {sig} at {nom}; with this value every scenario "
                                f"trips {slot}"))
        elif s.recovery is not None and not _recovers_at(slot, nominal, s.recovery):
            out.append(_problem(tier, s.name, "generated", "nominal_between",
                                f"{here}: the generated scenarios hold {sig} at {nom}, between the trip value and the "
                                f"recovery value {_qty(s.recovery, s.unit)}; with this value a tripped {slot} never "
                                "recovers there"))
        if sig == "temperature_c" and _trips_at(slot, t, s.value):
            out.append(_problem(tier, s.name, "tier_b", "run_temperature_trips",
                                f"{here}: the closed-loop runs hold the pack at {_t_text(t)} °C; with this value every "
                                f"closed-loop run trips {slot}"))
    return out


def closed_loop_problems(table: SettingsTable, *, tier: int, start: Mapping[str, Any]) -> list[dict]:
    """Pre-run problems of the closed loop of a tier from the values its jobs start at (critique C1 for Tier B).

    resolve() checks the run temperature only: the closed-loop jobs start each group at a voltage of their own (the
    scenario's initial SOC and current), which the setup table does not know. ``start`` maps a signal of the protection
    inputs (max_group_voltage_v, min_group_voltage_v, pack_current_a, temperature_c) to the value at which the selected
    closed-loop jobs start (for a voltage the extreme over the jobs: the highest start of the max group voltage, the
    lowest of the min group voltage). A resolved trip of the tier's pass on the tripping side of it trips every
    closed-loop run at its first tick: one problem {tier, name, scope 'tier_b', kind 'start_trips', text} per channel,
    in the form of the problems of resolve(), for the caller to add to the closed-loop reason of that tier
    (SettingsTable.blocked). A value is never changed."""
    tier = _tier(tier)
    out: list[dict] = []
    for slot, s in table.slot_settings(tier):
        sig = SIGNAL_OF[slot]
        if s.value is None or sig not in start or start[sig] is None:
            continue
        x = float(start[sig])
        if not math.isfinite(x):
            raise ValueError(f"the start value of {sig} must be a finite number, not {start[sig]!r}")
        if _trips_at(slot, x, s.value):
            out.append(_problem(tier, s.name, "tier_b", "start_trips",
                                f"{_here(s)}: the closed-loop jobs start with {sig} at "
                                f"{_qty(_dec(x), UNIT_BY_CHANNEL[slot])}; with this value every closed-loop run trips "
                                f"{slot} at its start"))
    return out


def _count(x: Any, what: str) -> int:
    """Np or Ns: a whole number from 1 to MAX_CELLS (an int, or a float or Decimal without a fraction); ValueError
    otherwise, with the value named (never a raw conversion error)."""
    v = None
    if isinstance(x, bool):
        v = None
    elif isinstance(x, numbers.Integral):
        v = int(x)
    elif isinstance(x, numbers.Real):
        f = float(x)
        v = int(f) if math.isfinite(f) and f.is_integer() else None
    elif isinstance(x, Decimal):
        v = int(x) if x.is_finite() and x.adjusted() < 7 and x == x.to_integral_value() else None
    if v is None or not 1 <= v <= MAX_CELLS:
        raise ValueError(f"{what} must be a whole number from 1 to {MAX_CELLS}, not {x!r}")
    return v


def _usable_when(tier: int, slot: Optional[str], unit: str, tpl: Optional[dict], base2: RequirementSet) -> Optional[dict]:
    """The trip values that keep a row usable where its recovery threshold stays fixed whatever the trip: the recovery
    currents of OCC and OCD (FIXED_RECOVERY_SLOTS; tier 1: recommend.py's recovery current, tier 2: the recovery row of
    the safety set, contract I rule (iv)), which must lie below an OCC trip and above an OCD trip, as the loader
    requires. {op, value, unit, compare, text}: the range is ``float(trip) op float(value)``, compared as the loader
    compares the two (``compare`` USABLE_COMPARE: binary floating point, the numbers of the YAML file), so a typed text
    beyond the recovery in Decimal that rounds onto it as a binary64 number (1.0000000000000000001 A) lies outside the
    range, as its row problem and the loader say (review of 2026-11-10). None where the recovery follows the trip (COV,
    CUV, OT, UT in tier 1 by recommend.py's hysteresis; COVS, CUVS, OTS in tier 2 at the distance of the base row, team
    lead decision of 2026-11-10) or there is no row."""
    if not slot or tpl is None or slot not in FIXED_RECOVERY_SLOTS:
        return None
    if tier == 1:
        fixed, where = _tier1_recovery(slot, Decimal(0)), "the recovery current of recommend.py"
    else:
        fixed = _base_value(base2, tpl["id"], "recovery", "condition", "threshold", "value")
        where = f"the recovery threshold of {tpl['id']} (safety set)"
    if fixed is None:
        return None
    op = ">" if TRIP_OPERATOR_BY_CHANNEL[slot] == ">=" else "<"
    q = _qty(fixed, unit)
    return {"op": op, "value": fixed, "unit": unit, "compare": USABLE_COMPARE,
            "text": f"{op} {q}: {where} stays at {q}; a trip value at or {'below' if op == '>' else 'above'} it makes "
                    f"the row unusable (REQ_INVALID), and so does a value that rounds to {q} as a binary "
                    "floating-point number (the loader compares the two that way)"}


def usable_when_holds(usable_when: Optional[Mapping[str, Any]], value: Any) -> Optional[bool]:
    """Whether a trip value lies in the usable range ``usable_when`` of a setting states (Setting.usable_when, or its
    JSON form in a settings record), compared as the loader compares: in binary floating point (USABLE_COMPARE).
    ``value``: a typed text (surrounding whitespace dropped, as normalise_entries drops it), a Decimal or a number.
    None when there is no range (the recovery follows the trip) or the value cannot be a setting (_entry_problem)."""
    if not usable_when:
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value or _entry_problem(value) is not None:
            return None
        value = Decimal(value)
    try:
        d = _dec(value)
    except (TypeError, ValueError, InvalidOperation):
        return None
    if not d.is_finite():
        return None
    v, bound = float(d), float(_dec(usable_when["value"]))
    if usable_when["op"] == ">":
        return v > bound
    if usable_when["op"] == "<":
        return v < bound
    raise ValueError(f"unknown usable_when operator {usable_when['op']!r}")


def _reuse(tier: int, slots: list, base: RequirementSet, t: float, np_cells: int) -> bool:
    """The committed base serves as the effective set of a tier: no field of the tier is typed, and the base has
    exactly one usable applicable trip row per channel at (T, Np) with the resolved trip and recovery values."""
    if any(s.source != "recommended" for _, s in slots):
        return False
    app = base.applicable_trips(temperature_c=t, np_cells=np_cells, tier="A")
    for slot, s in slots:
        rows = [r for r in app if r.channel == slot and r.usable]
        if len(rows) != 1:
            return False
        rid = rows[0].id
        if _base_value(base, rid, "condition", "threshold", "value") != s.value:
            return False
        if s.recovery is not None and _base_value(base, rid, "recovery", "condition", "threshold", "value") != s.recovery:
            return False
    return True


def resolve(entries: Optional[Mapping[str, Any]], *, temperature_c: float, np_cells: int, ns: Optional[int] = None,
            concept_path: Any = DEFAULT_CONCEPT, base_tier1: Any = BASE_TIER1,
            base_tier2: Any = BASE_TIER2) -> SettingsTable:
    """The setup table of a run at ``temperature_c`` with ``np_cells`` cells in parallel (``ns`` in series, recorded
    only). ``entries`` maps setting names to typed texts; a missing key, None or a blank text is blank (recommended).
    The concept is loaded with load_concept_document (schema-validated, fail closed: RuntimeError / ValueError); the
    base sets default to the committed REQSET-M50T-3S4P-V0 and REQSET-M50T-3S4P-SAFETY-V0. ValueError for an unknown
    setting name, a name given twice, a UTC value, a temperature that is not a finite number and an Np or Ns that is
    not a whole number from 1 to MAX_CELLS. A typed text that cannot be a setting is no ValueError: it blocks its tier
    with the reason (pre-run problem), as the setup screen shows it."""
    norm = normalise_entries(entries)
    if isinstance(temperature_c, bool):
        raise ValueError("temperature_c must be a number")
    try:
        t = float(temperature_c)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"temperature_c must be a finite number, not {temperature_c!r}") from None
    if not math.isfinite(t):
        raise ValueError(f"temperature_c must be a finite number, not {temperature_c!r}")
    npc = _count(np_cells, "np_cells")
    nsv = None if ns is None else _count(ns, "ns")
    view = _as_view(concept_path)
    rs = {1: _load_base(Path(base_tier1)), 2: _load_base(Path(base_tier2))}
    bases = {f"tier{k}": {"id": b.id, "version": str(b.version), "sha256": b.sha256, "path": Path(b.path).resolve()}
             for k, b in rs.items()}
    templates = {f"tier{k}": {slot: _template(b, slot, t, npc) for slot in SLOTS} for k, b in rs.items()}
    on_bound_inside = str(view["envelope"].get("on_bound", "inside")) == "inside"

    settings: list[Setting] = []
    for name in ALL_NAMES:
        tier = 1 if name in CHANNELS_T1 else 2
        slot = name if tier == 1 else SLOT_OF.get(name)
        interface = "v3" if name in V3_ONLY else "v2"
        unit = UNIT_BY_CHANNEL[slot] if slot else "degC"
        rec = (_tier1_recommendation(slot, t, npc) if tier == 1 else _tier2_recommendation(name, t, npc, view))
        typed = norm.get(name)
        if typed is not None:
            value, source = _parse(typed), "user"
        elif rec["value"] is not None:
            value, source = rec["value"], "recommended"
        else:
            value, source = None, "none"
        bound = envelope_bound(name, temperature_c=t, np_cells=npc, concept=view)
        inside = None
        if value is not None and bound.get("value") is not None:
            inside = _inside(bound["op"], value, bound["value"], on_bound_inside=on_bound_inside)
        tpl = templates[f"tier{tier}"].get(slot) if slot else None
        recovery = None
        if value is not None and slot:
            if tier == 1:
                recovery = _tier1_recovery(slot, value)
            elif tpl is not None:                      # COVS, CUVS, OTS move with the trip; OCCS, OCDS stay fixed
                recovery = _tier2_recovery(name, value, rs[2], tpl["id"])
        settings.append(Setting(
            name=name, tier=tier, slot=slot, typed=typed, value=value, unit=unit, source=source,
            recommended=rec["value"], why_none="" if rec["value"] is not None else rec["why_none"],
            hazard_limit=hazard_limit(name, temperature_c=t, np_cells=npc, concept=view), bound=bound,
            inside=inside, abnormal=inside is False, req_id=tpl["id"] if tpl else None,
            template_id=tpl["id"] if tpl else None, interface=interface,
            basis="user entry" if source == "user" else (rec.get("basis", "") if source == "recommended" else ""),
            recovery=recovery, template_how=tpl["how"] if tpl else None,
            derivation=USER_DERIVATION if source == "user" else rec.get("derivation", ""),
            rec_fields=copy.deepcopy(rec.get("fields") or {}),
            usable_when=_usable_when(tier, slot, unit, tpl, rs[2])))
    by_name = {s.name: s for s in settings}
    slot_lists = {k: [(slot, by_name[TIER_NAMES[k][slot]]) for slot in SLOTS] for k in (1, 2)}
    problems = []
    for k in (1, 2):
        problems += _tier_problems(k, slot_lists[k], t, bases, templates[f"tier{k}"])
    for s in settings:
        texts = list(dict.fromkeys(p["text"] for p in problems if p["name"] == s.name))
        s.row_problem = "; ".join(texts) or None
    reuse = {f"tier{k}": _reuse(k, slot_lists[k], rs[k], t, npc) for k in (1, 2)}

    payload = {
        "schema": SCHEMA, "format": FORMAT, "entries": norm, "temperature_c": _t_text(t), "np": npc, "ns": nsv,
        "concept_sha256": view["sha256"], "bases": {k: v["sha256"] for k, v in bases.items()},
        "resolved": {s.name: [s.value_text, s.source, _opt_text(s.recovery),
                              (s.bound or {}).get("op"), _opt_text((s.bound or {}).get("value")), s.template_id]
                     for s in settings}}
    sha = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    concept = {"id": view["id"], "version": view["version"], "sha256": view["sha256"], "path": view.get("path")}
    return SettingsTable(temperature_c=t, np=npc, ns=nsv, rows=settings, concept=concept, entries=norm, sha256=sha,
                         bases=bases, templates=templates, problems=problems, reuse=reuse)


def table_from_dict(d: Mapping[str, Any]) -> SettingsTable:
    """Resolve a table again from its JSON form (``SettingsTable.to_dict``): the same entries, conditions, concept and
    bases. ValueError when the result has another sha256 (a file or the code changed since)."""
    concept = d.get("concept") or {}
    bases = d.get("bases") or {}
    table = resolve(d.get("entries") or {}, temperature_c=float(d["temperature_c"]), np_cells=int(d["np"]),
                    ns=None if d.get("ns") in (None, "") else int(d["ns"]),
                    concept_path=_abs(concept["path"]) if concept.get("path") else DEFAULT_CONCEPT,
                    base_tier1=_abs(bases["tier1"]["path"]) if bases.get("tier1") else BASE_TIER1,
                    base_tier2=_abs(bases["tier2"]["path"]) if bases.get("tier2") else BASE_TIER2)
    if d.get("sha256") and table.sha256 != d["sha256"]:
        raise ValueError(f"the settings table resolves to {table.sha256[:12]}, not {str(d['sha256'])[:12]}: the concept, "
                         "a base set or the platform changed since it was made; resolve the entries again")
    return table


# ----------------------------------------------------------------------------------------------- check rows
def _envelope_check(table: SettingsTable, s: Setting, tier: int) -> CheckResult:
    b = s.bound or {}
    return CheckResult(
        CHECK_ID, table.pass_row_id(tier, s) or s.req_id or "", FAIL,
        expected={"bound": b.get("text"), "inside_when": b.get("op"), "bound_value": _opt_text(b.get("value")),
                  "unit": s.unit, "basis": b.get("basis"), "decision": "D-20",
                  "envelope": f"{table.concept['id']} {table.concept['version']} setting_envelope"},
        measured={"name": s.name, "tier": s.tier, "setting": s.value_text, "unit": s.unit, "source": s.source},
        tolerance=None, reason_code=REASON_CODE, reason=SETTING_ENVELOPE_REASON, evidence=[], basis="assumed")


def envelope_checks(table: SettingsTable, *, tier: int) -> list[CheckResult]:
    """One CHK-SETTING-ENVELOPE row with verdict FAIL per abnormal setting the pass of a tier runs with, in DUT slot
    order (D-20 item 4; SettingsTable.abnormal_settings): the tier's own fields and, in the tier-2 pass, the tier-1 UT
    that fills its UT slot, so an abnormal UT has a row in both passes (each pass runs with it; a report counts a row
    once per settings sha256 and setting name). expected {bound (as shown: '<= 4.23 V', '|value| <= 34.92 A', '<= 57
    °C'), inside_when ('<=' | '>=' | 'abs<='), bound_value (decimal text), unit (data unit), basis, decision 'D-20',
    envelope}, measured {name, tier (the tier of the field), setting (the typed text), unit, source}, reason_code
    SETTING_OUTSIDE_ENVELOPE, reason "setting outside the cell-specification safety envelope", basis 'assumed' (the
    effective row's status). ``req_id`` names the row of the pass's effective set that carries the setting; the pseudo
    result built from the row verifies nothing (bms_core/evidence/suite.py setting_pseudo_results). No row for a
    setting inside its bound."""
    tier = _tier(tier)
    return [_envelope_check(table, s, tier) for s in table.abnormal_settings(tier)]


def setting_block(s: Setting) -> dict:
    """{name, tier, value (the typed text), bound, unit, inside_when, source} of a setting, as a SETTINGS pseudo result
    carries it (``source``: where the value comes from, 'user' or 'recommended')."""
    b = s.bound or {}
    return {"name": s.name, "tier": s.tier, "value": s.value_text, "bound": _opt_text(b.get("value")), "unit": s.unit,
            "inside_when": b.get("op"), "source": s.source}


def profile(tier: int) -> dict:
    """The calibration profile of a pass: {role, label}; the tier-2 label is the DEV-11 sentence (design 4.4)."""
    tier = _tier(tier)
    return {"role": ROLE[tier], "label": DEV11_LABEL if tier == 2 else None}


def provenance(table: SettingsTable) -> dict:
    """{safety_concept {id, version, sha256}, settings {sha256}}: the concept the settings were resolved against."""
    return {"safety_concept": {k: table.concept[k] for k in ("id", "version", "sha256")},
            "settings": {"sha256": table.sha256}}


def split_counts(results: Iterable[Any]) -> dict:
    """Verdict counts of the DUT results apart from the SETTINGS pseudo results (critique C6):
    {'dut': {verdict: n}, 'settings': {verdict: n}, 'abnormal_settings': n}."""
    dut: collections.Counter = collections.Counter()
    sett: collections.Counter = collections.Counter()
    for r in results:
        fam = r.get("family") if isinstance(r, dict) else getattr(r, "family", None)
        verdict = r.get("verdict") if isinstance(r, dict) else getattr(r, "verdict", None)
        (sett if fam == SETTINGS_FAMILY else dut)[verdict] += 1
    return {"dut": dict(dut), "settings": dict(sett), "abnormal_settings": sett.get(FAIL, 0)}


# ----------------------------------------------------------------------------------------------- effective sets
def _user_threshold(s: Setting, unit: str) -> dict:
    return {"value": float(s.value), "unit": unit, "source": {"doc": USER_DOC, "item": f"{s.name} entered before the run"},
            "derivation": USER_DERIVATION,
            "assumptions": [f"entered as '{s.typed}' and used verbatim; not a reviewed value"]}


def _threshold(s: Setting, template_thr: dict) -> dict:
    """The threshold object of an effective trip row: the template's when the recommended value equals it; a
    setup-table entry for a typed value; else the template's with the recommended value and its derivation (tier 1:
    recommend.py's source, derivation and assumptions)."""
    if s.source == "user":
        return _user_threshold(s, template_thr.get("unit") or s.unit)
    if s.value == _dec(template_thr["value"]):
        return copy.deepcopy(template_thr)
    thr = copy.deepcopy(template_thr)
    thr.update(copy.deepcopy(s.rec_fields))
    thr["value"] = float(s.value)
    thr.pop("canonical_float32", None)
    return thr


def _moved_recovery(s: Setting, raw: dict, base: RequirementSet) -> dict:
    """The recovery threshold of a tier-2 row whose recovery moves with its trip (RECOVERY_FOLLOWS_T2): the base row's
    threshold object with the moved value, the source RECOVERY_SOURCE, a derivation that names the rule (the distance
    of the base row, computed from the loaded row) and the decision (team lead decision of 2026-11-10), and the base
    recovery's assumptions followed by one that says what the moved value rests on: the distance of the base row and
    that row's recovery with its own source and derivation, which the assumptions before it describe (for OTS the bare
    'A-OT-2' of the tier-1 hysteresis, which alone would no longer describe a value 7 °C below the typed trip; review of
    2026-11-10). Not a reviewed value."""
    thr = copy.deepcopy(raw["recovery"]["condition"]["threshold"])
    unit = str(thr.get("unit") or s.unit)
    trip0, rec0 = _dec(raw["condition"]["threshold"]["value"]), _dec(thr["value"])
    distance = _recovery_distance(raw)
    sign = "-" if distance < 0 else "+"
    trip_text = f"{s.shown} {DISPLAY_UNIT.get(unit, unit)}"
    src = thr.get("source") if isinstance(thr.get("source"), dict) else {}
    basis = ", ".join(str(x) for x in (src.get("item") or src.get("doc"), thr.get("derivation")) if x)
    kept = list(thr.get("assumptions") or [])
    thr["value"] = float(s.recovery)
    thr.pop("canonical_float32", None)
    thr["source"] = copy.deepcopy(RECOVERY_SOURCE)
    thr["derivation"] = (f"trip {trip_text} {sign} {_qty(distance.copy_abs(), unit)} = {_qty(s.recovery, unit)}: the "
                         f"recovery keeps the distance of {raw['id']} in {base.id} {base.version} (trip "
                         f"{_qty(trip0, unit)}, recovery {_qty(rec0, unit)}), as tier 1 keeps its hysteresis; "
                         f"{RECOVERY_DECISION}")
    thr["assumptions"] = kept + [
        f"the recovery keeps the distance of {raw['id']} (its recovery {_qty(rec0, unit)}"
        + (f": {basis}" if basis else "") + ")"
        + ("; the assumptions before this one are those of that recovery" if kept else "")
        + "; the moved value is not a reviewed value"]
    return thr


def _trip_row(table: SettingsTable, tier: int, slot: str, raw: dict, base: RequirementSet, *,
              tier1_set: bool = True) -> dict:
    """One trip row of an effective set (contract I rules (ii)-(vi); rule (iv) as the team lead decision of
    2026-11-10 amends it for the tier-2 recovery). ``tier1_set``: the tier-1 effective set exists (written, or the
    committed file used); the copied_from of a changed tier-2 UT row names it, else the tier-1 base row the UT value
    belongs to. The recovery threshold changes only where its value moves: tier 1 by recommend.py's hysteresis (value
    only), the tier-2 UT slot as the tier-1 UT, tier-2 COVS, CUVS and OTS at the distance of the base row (value,
    source and derivation: _moved_recovery); otherwise it stays the base row's, so typing the recommended value gives
    the recovery of a blank field."""
    s = table.setting(TIER_NAMES[tier][slot])
    tpl = table.templates[f"tier{tier}"][slot]
    row = copy.deepcopy(raw)
    row["status"] = "assumed"
    row["condition"]["threshold"] = _threshold(s, raw["condition"]["threshold"])
    changed = s.source == "user" or s.value != _dec(raw["condition"]["threshold"]["value"])
    rec = row.get("recovery")
    moves_t2 = tier == 2 and s.name in RECOVERY_FOLLOWS_T2 and _recovery_distance(raw) is not None
    if isinstance(rec, dict) and s.recovery is not None and (tier == 1 or slot == "UT" or moves_t2):
        rthr = rec["condition"]["threshold"]
        if _dec(rthr["value"]) != s.recovery:
            if moves_t2:
                rec["condition"]["threshold"] = _moved_recovery(s, raw, base)
            else:
                rthr["value"] = float(s.recovery)
            changed = True
    app = row.get("applicability") if isinstance(row.get("applicability"), dict) else {}
    app["temperature_c"] = {"min": float(table.temperature_c), "max": float(table.temperature_c)}
    app["np"] = {"min": int(table.np), "max": int(table.np)}
    row["applicability"] = app
    t = _t_text(table.temperature_c)
    if tpl["how"] == "nearest":
        row["title"] = (CHANNEL_TITLE[slot] + (" at the safety detection threshold (tier 2)" if tier == 2 and slot != "UT"
                                               else "") + f" (setup table, {t} °C)")
        row["rationale"] = (f"Row of the setup table (D-20) for a run at {t} °C and Np {table.np}. The base set {base.id} "
                            f"has no {slot} row whose temperature region holds {t} °C, so this row takes the signal, "
                            f"operator, qualification, recovery and expected outputs of {raw['id']} (the nearest region) "
                            "and the threshold of the setup table.")
    if tier == 2 and slot == "UT" and changed:
        ut1 = table.templates["tier1"]["UT"]["id"]
        if tier1_set:                                  # the same checkable content as the row of the tier-1 set
            row["copied_from"] = {"reqset": table.set_id(1), "version": table.set_version(1), "id": ut1}
        else:                                          # no tier-1 set is written: the base row the UT value belongs to
            row["copied_from"] = {"reqset": table.bases["tier1"]["id"], "version": table.bases["tier1"]["version"],
                                  "id": ut1}
    return row


def _effective_doc(table: SettingsTable, tier: int, base: RequirementSet, *, tier1_set: bool = True) -> dict:
    keep = {slot: (tpl or {}).get("id") for slot, tpl in table.templates[f"tier{tier}"].items()}
    rows: list = []
    for rid, raw in base.raw_items.items():
        if raw.get("kind") == "trip" and raw.get("channel") in SLOTS:
            if keep.get(raw["channel"]) == rid:
                rows.append(_trip_row(table, tier, raw["channel"], raw, base, tier1_set=tier1_set))
            continue                                   # another region's row of the channel: dropped
        row = copy.deepcopy(raw)
        if row.get("status") == "approved":           # critique C2: a built set approves nothing
            row["status"] = "assumed"
        rows.append(row)
    src = base.meta
    typed = [(s.name, s.typed) for _, s in table.slot_settings(tier) if s.source == "user"]
    entered = ("values entered (used verbatim): " + ", ".join(f"{n} {v}" for n, v in typed)) if typed else \
        "no value entered"
    ns = "" if table.ns is None else f", Ns {table.ns}"
    meta: dict = {"id": table.set_id(tier), "version": BUILT_VERSION, "ts_s": src["ts_s"],
                  "cell": copy.deepcopy(src["cell"]), "sign_convention": copy.deepcopy(src["sign_convention"]),
                  "note": (f"Effective requirement set of the setup table (D-20): {TIER_TEXT[tier]} for a run at "
                           f"{_t_text(table.temperature_c)} °C, Np {table.np}{ns}, built from {base.id} {base.version}; "
                           f"{entered}; blank fields hold the recommended values. Not a reviewed set: every row is "
                           "assumed and nothing is approved, so its evidence is unbound.")}
    if "defaults" in src:
        meta["defaults"] = copy.deepcopy(src["defaults"])
    meta["derived_from"] = {"id": base.id, "version": str(base.version), "sha256": base.sha256}
    if "safety_concept" in src:
        meta["safety_concept"] = copy.deepcopy(src["safety_concept"])
    meta["approvals"] = []
    return {"reqset": meta, "requirements": rows}


def _header(table: SettingsTable, tier: int, base: RequirementSet) -> list[str]:
    ns = "" if table.ns is None else f", Ns {table.ns}"
    paragraphs = [
        f"Effective requirement set {table.set_id(tier)} ({TIER_TEXT[tier]}), built by bms_core/settings.py from the "
        "setup table (decision D-20).",
        f"Base: {base.id} {base.version}, sha256 {base.sha256}. Run at {_t_text(table.temperature_c)} °C, "
        f"Np {table.np}{ns}. Settings sha256 {table.sha256}.",
        "Values the user entered are used verbatim; blank fields hold the recommended values (tier 1: "
        f"bms_core/recommend.py; tier 2: the detection thresholds of the safety concept {table.concept['id']} "
        f"{table.concept['version']}, D-03).",
        "The recovery threshold of a voltage or temperature trip moves with the trip (tier 1: the hysteresis of "
        "bms_core/recommend.py; tier 2: the distance of the base row, team lead decision of 2026-11-10); the recovery "
        "currents stay fixed.",
        "Every row is assumed and reqset.approvals is empty: this is not a reviewed set, and its evidence is unbound. "
        "Generated file: change the setup table and build it again instead of editing it.",
    ]
    lines: list[str] = []
    for i, text in enumerate(paragraphs):
        if i:
            lines.append("")
        lines += textwrap.wrap(text, width=108, break_long_words=False, break_on_hyphens=False)
    return lines


def _dump(doc: dict, header: list[str]) -> bytes:
    body = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, default_flow_style=False, width=120)
    head = "".join(f"# {line}\n" if line else "#\n" for line in header)
    return (head + "\n" + body).encode("utf-8")


def _refuse_committed(out_dir: Path) -> None:
    out, committed = Path(out_dir).resolve(), COMMITTED_DIR.resolve()
    if out == committed or committed in out.parents:
        raise ValueError(f"built requirement sets are never written under {_rel(committed)}/ (the committed oracle "
                         f"sources); choose another folder than {out}")


def _loader_problems(rs: RequirementSet, table: SettingsTable, tier: int) -> list[str]:
    ids = {(tpl or {}).get("id") for tpl in table.templates[f"tier{tier}"].values()}
    return [f"{r.id}: {'; '.join(r.problems)}" for r in rs.requirements if r.id in ids and not r.usable]


def build_requirement_sets(table: SettingsTable, *, out_dir: Any) -> dict:
    """The effective requirement set of each tier (contract I rules (i)-(vii); module docstring).

    Returns {'tier1': Path | None, 'tier2': Path | None, 'reused': {'tier1': bool, 'tier2': bool}, 'blocked': {'tier1':
    reason | None, 'tier2': ...}, 'generated_blocked': {...}, 'tier_b_blocked': {...}, 'sets': {'tier1': {id, version,
    sha256, path, reused} | None, ...}, 'problems': {'tier1': [loader problems of built trip rows], ...}}.

    A reused tier names its committed file. A tier with a typed text that cannot be a setting (not a number, out of
    range), a blank field without a recommendation, a value without an envelope bound or no base row for a channel
    gets no set (path None; UNBUILDABLE). Otherwise the set is written to ``out_dir``/<id>.yaml with LF line endings
    and loaded again; a tier whose set has an unusable trip row or yields no DUT configuration is blocked with the
    reason (the set stays written: its row shows REQ_INVALID, the value is never fixed). ``blocked`` stops the whole
    tier; ``generated_blocked`` its generated Tier A families (critique C1); ``tier_b_blocked`` its closed loop. Tier 1
    is built first: the copied_from of a changed tier-2 UT row names the tier-1 set only when that set exists. Never
    writes under requirements/ (ValueError)."""
    out_dir = Path(out_dir)
    _refuse_committed(out_dir)
    res: dict = {"tier1": None, "tier2": None, "reused": {"tier1": False, "tier2": False},
                 "blocked": {"tier1": None, "tier2": None}, "generated_blocked": {"tier1": None, "tier2": None},
                 "tier_b_blocked": {"tier1": None, "tier2": None}, "sets": {"tier1": None, "tier2": None},
                 "problems": {"tier1": [], "tier2": []}}
    for tier in (1, 2):
        key = f"tier{tier}"
        info = table.bases[key]
        base = _load_base(info["path"])
        if base.sha256 != info["sha256"]:
            raise ValueError(f"{info['id']} changed since the settings table was resolved; resolve the entries again")
        why = table.blocked(tier)
        extra: list[str] = []
        if table.reuse.get(key):
            path, rs = Path(base.path), base
            res["reused"][key] = True
        elif any(p["kind"] in UNBUILDABLE for p in table.tier_problems(tier)):
            res["blocked"][key] = why["tier"]
            res["generated_blocked"][key], res["tier_b_blocked"][key] = why["generated"], why["tier_b"]
            continue
        else:
            out_dir.mkdir(parents=True, exist_ok=True)
            path = out_dir / f"{table.set_id(tier)}.yaml"
            data = _dump(_effective_doc(table, tier, base, tier1_set=res["tier1"] is not None),
                         _header(table, tier, base))
            if not path.exists() or path.read_bytes() != data:
                path.write_bytes(data)
            try:
                rs = load_requirement_set(path)
            except ValueError as e:                    # a defect of this module, reported, never a crash of the caller
                extra.append(f"{path.name} does not load: {e}")
                rs = None
            if rs is not None:
                res["problems"][key] = _loader_problems(rs, table, tier)
                extra += res["problems"][key]
        if rs is not None:
            try:
                derive_dut_config(rs, temperature_c=table.temperature_c, np_cells=table.np)
            except ValueError as e:
                extra.append(f"no DUT configuration: {e}")
        res[key] = path
        res["sets"][key] = {"id": rs.id if rs is not None else table.set_id(tier),
                            "version": str(rs.version) if rs is not None else table.set_version(tier),
                            "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(), "path": Path(path),
                            "reused": res["reused"][key]}

        def merge(reason: Optional[str]) -> Optional[str]:
            texts = [x for x in ([reason] if reason else []) + extra if x]
            return "; ".join(dict.fromkeys(texts)) or None
        res["blocked"][key] = merge(why["tier"])
        res["generated_blocked"][key] = merge(why["generated"])
        res["tier_b_blocked"][key] = merge(why["tier_b"])
    return res


def dut_configs(paths: Mapping[str, Any], *, temperature_c: float, np_cells: int) -> dict:
    """The DUT configuration of each pass: derive_dut_config of its effective set (``paths``: {'tier1': path | None,
    'tier2': ...}, a build_requirement_sets result included). Returns {'tier1': cfg | None, 'tier2': cfg | None,
    'reasons': {'tier1': reason | None, 'tier2': ...}}: a ValueError (no single usable trip row of a channel) becomes
    None plus the reason; a tier without a set gets None with its blocked reason."""
    out: dict = {"tier1": None, "tier2": None, "reasons": {"tier1": None, "tier2": None}}
    blocked = paths.get("blocked") if isinstance(paths.get("blocked"), dict) else {}
    for key in ("tier1", "tier2"):
        p = paths.get(key)
        if p is None:
            out["reasons"][key] = blocked.get(key) or "no requirement set for this tier"
            continue
        try:
            out[key] = derive_dut_config(load_requirement_set(Path(p)), temperature_c=float(temperature_c),
                                         np_cells=int(np_cells))
        except ValueError as e:
            out["reasons"][key] = str(e)
    return out


# ----------------------------------------------------------------------------------------------- records and display
def _set_entry(reqsets: Optional[Mapping[str, Any]], key: str) -> Optional[dict]:
    sets = (reqsets or {}).get("sets") if isinstance(reqsets, Mapping) else None
    e = (sets or {}).get(key)
    if e:
        return {"id": e["id"], "version": e["version"], "sha256": e["sha256"], "path": _rel(e["path"]),
                "reused": bool(e["reused"])}
    p = (reqsets or {}).get(key) if isinstance(reqsets, Mapping) else None
    if p is None:
        return None
    rs = load_requirement_set(Path(p))
    return {"id": rs.id, "version": str(rs.version), "sha256": rs.sha256, "path": _rel(Path(p)),
            "reused": bool(((reqsets or {}).get("reused") or {}).get(key))}


def settings_record(table: SettingsTable, *, tier: int, reqsets: Optional[Mapping[str, Any]] = None) -> dict:
    """The settings record of one pass (suite results and run records carry it as ``settings``; every number is a
    decimal string): {schema 'bms-sils/settings/1', sha256 (the table's), temperature_c, np, ns, concept {id, version,
    sha256}, tier (1 | 2), label (the DEV-11 sentence for tier 2, else None), profile {role, label}, entries (the typed
    fields), rows (every setting: value, source, bound, hazard limit, status, usable_when), abnormal {'tier1': [names],
    'tier2': [names]} (the abnormal settings each pass runs with, as envelope_checks gives their rows: an abnormal UT
    is in both), problems, blocked (this tier: {tier, generated, tier_b}), hazard_checks, reqsets {'tier1': {id,
    version, sha256, path, reused} | None, 'tier2': ...}}. ``reqsets`` is the build_requirement_sets result."""
    tier = _tier(tier)
    key = f"tier{tier}"
    blocked = table.blocked(tier)
    if isinstance(reqsets, Mapping) and isinstance(reqsets.get("blocked"), Mapping):
        blocked = {"tier": reqsets["blocked"].get(key), "generated": (reqsets.get("generated_blocked") or {}).get(key),
                   "tier_b": (reqsets.get("tier_b_blocked") or {}).get(key)}
    built_problems = []
    if isinstance(reqsets, Mapping):
        for k in (1, 2):
            built_problems += [_problem(k, "", "tier", "row_unusable", text)
                               for text in (reqsets.get("problems") or {}).get(f"tier{k}") or []]
    return {"schema": SCHEMA, "sha256": table.sha256, "temperature_c": _t_text(table.temperature_c),
            "np": str(table.np), "ns": None if table.ns is None else str(table.ns),
            "concept": {k: table.concept[k] for k in ("id", "version", "sha256")}, "tier": tier,
            "label": DEV11_LABEL if tier == 2 else None, "profile": profile(tier), "entries": dict(table.entries),
            "rows": [s.to_dict() for s in table.rows],
            "abnormal": {f"tier{k}": [s.name for s in table.abnormal_settings(k)] for k in (1, 2)},
            "problems": [dict(p) for p in table.problems] + built_problems, "blocked": blocked,
            "hazard_checks": list(HAZARD_OUTCOME_ROWS),
            "reqsets": {k: _set_entry(reqsets, k) for k in ("tier1", "tier2")}}


def _bound_display(s: Optional[Setting]) -> Optional[str]:
    b = (s.bound or {}) if s else {}
    if b.get("value") is None:
        return None
    return f"{OP_TEXT.get(b['op'], b['op'])} {_qty(b['value'], b['unit'])}" + (f" ({b['basis']})" if b.get("basis") else "")


def _hazard_display(s: Setting) -> str:
    h = s.hazard_limit
    text = h.get("text") or ""
    return f"{text}; {h['check']}" if text else h["check"]


def table_rows(table: SettingsTable) -> list[dict]:
    """The setup table as the setup screen shows it (D-20 item 2), one row per channel (COV, CUV, OCC, OCD, OT, UT and
    the interface-v3 channel UTC): tier-1 and tier-2 name / value (a typed value as typed, a recommended one in its
    display form: 4.20 V, 57 °C) / source / recommended value / status / usable_when (the text of the trip values that
    keep the row usable where its recovery stays fixed, compared in binary floating point as the loader compares: OCC
    and OCD in both tiers; else None, since the recovery of a voltage or temperature trip moves with the trip in both
    tiers), the unit, the hazard limit and the envelope bound as texts, the channel status ('abnormal setting' when
    either tier's value is abnormal, else 'inside', or 'not judged'), the problems of its settings (pre-run, never
    fixed) and a note for UT and UTC."""
    out: list[dict] = []
    for ch in SLOTS + V3_ONLY:
        t1 = table.setting(ch) if ch in CHANNELS_T1 else None
        t2_name = {v: k for k, v in SLOT_OF.items()}.get(ch) or (ch if ch in V3_ONLY else None)
        t2 = table.setting(t2_name) if t2_name else None
        present = [s for s in (t1, t2) if s is not None]
        ref = present[0]
        if any(s.abnormal for s in present):
            status = ABNORMAL_SETTING_EN
        elif all(s.inside for s in present):
            status = INSIDE
        else:
            status = NOT_JUDGED
        note = None
        if ch == "UT":
            note = ("interface v2 has no tier-2 UT value: the tier-2 pass runs with this UT value, and the 0 °C charge "
                    "limit needs channel UTC (interface v3)")
        elif ch in V3_ONLY:
            note = "interface v3 only: shown with its recommended value and bound, not used with interface v2"
        row = {"channel": ch, "interface": ref.interface, "unit": ref.unit}
        for prefix, s in (("tier1", t1), ("tier2", t2)):
            row[f"{prefix}_name"] = s.name if s else None
            row[f"{prefix}_value"] = s.shown if s else None
            row[f"{prefix}_source"] = s.source if s else None
            row[f"{prefix}_recommended"] = (None if s is None or s.recommended is None else
                                            _disp(s.recommended, s.unit))
            row[f"{prefix}_status"] = s.status if s else None
            row[f"{prefix}_usable_when"] = (s.usable_when or {}).get("text") if s else None
        row.update({"hazard_limit": _hazard_display(ref), "envelope_bound": _bound_display(ref), "status": status,
                    "problem": "; ".join(dict.fromkeys(s.row_problem for s in present if s.row_problem)) or None,
                    "note": note})
        out.append(row)
    return out


# ----------------------------------------------------------------------------------------------- the tier-2 pass
def tier2_families(selected_families: Optional[Iterable[str]] = None, *, examples_selected: bool = False) -> list[str]:
    """The generated families of the tier-2 pass of a Tier A run (TIER2_PASS_RULE): the selected generated families;
    when none is selected but example scenarios are, THR, TIM and FS; else none."""
    chosen = {str(f).strip().upper() for f in selected_families or ()}
    fams = [f for f in GENERATED_FAMILIES if f in chosen]
    if fams:
        return fams
    return list(TIER2_EXAMPLES_ONLY_FAMILIES) if examples_selected else []


def generated_specs(reqset_path: Any, *, temperature_c: float, np_cells: int, families: Iterable[str]) -> list:
    """The Tier A scenarios of the given families, generated from an effective set (either tier) the way ``python -m
    bms_core generate`` does: the applicable trip rows at (T, Np) for Tier A plus the usable fail-safe rows. Generated
    again whenever the settings table changes (its sha256), never taken from an earlier table (critique C13)."""
    from bms_core.generator import generate

    fams = list(families or [])
    if not fams:
        return []
    rs = load_requirement_set(Path(reqset_path))
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=float(temperature_c), np_cells=int(np_cells),
                                                        tier="A")]
    have = {r["id"] for r in reqs}
    reqs += [oracle_view(r) for r in rs.requirements
             if r.usable and r.id not in have and oracle_view(r).get("kind") == "fail_safe"]
    return generate(reqs, families=fams)


def tier2_specs(reqset_path: Any, *, temperature_c: float, np_cells: int, families: Iterable[str]) -> list:
    """The scenarios of the tier-2 pass: ``generated_specs`` of the tier-2 effective set."""
    return generated_specs(reqset_path, temperature_c=temperature_c, np_cells=np_cells, families=families)


def tier2_pass(table: SettingsTable, reqsets: Mapping[str, Any], *, selected_families: Optional[Iterable[str]] = None,
               examples_selected: bool = False) -> dict:
    """What the tier-2 pass adds to a Tier A run, so that the UI can state it before the run (critique C15):
    {rule, label (DEV-11), families, count, by_family, scenarios [ids], reqset {id, path}, blocked}. Nothing is added
    when the tier or its generated families are blocked (the reason is given)."""
    fams = tier2_families(selected_families, examples_selected=examples_selected)
    blocked = ((reqsets.get("blocked") or {}).get("tier2") or (reqsets.get("generated_blocked") or {}).get("tier2")) \
        if isinstance(reqsets, Mapping) else None
    path = reqsets.get("tier2") if isinstance(reqsets, Mapping) else None
    if path is None and not blocked:
        blocked = "no tier-2 requirement set"
    specs = [] if blocked or path is None else tier2_specs(path, temperature_c=table.temperature_c,
                                                           np_cells=table.np, families=fams)
    by_family: dict = {}
    for s in specs:
        fam = s.generator.get("family", "")
        by_family[fam] = by_family.get(fam, 0) + 1
    return {"rule": TIER2_PASS_RULE, "label": DEV11_LABEL, "families": fams, "count": len(specs),
            "by_family": by_family, "scenarios": [s.id for s in specs],
            "reqset": {"id": table.set_id(2), "path": _rel(path)}, "blocked": blocked}


def prepare(table: SettingsTable, *, out_dir: Any) -> dict:
    """Everything the two passes of a run need, from one call (so that the CLI and the UI do the same): the effective
    sets (build_requirement_sets), the DUT configurations (dut_configs), the CHK-SETTING-ENVELOPE rows and the settings
    record of each tier. {'table', 'reqsets', 'dut_configs', 'checks': {'tier1': [CheckResult], 'tier2': [...]},
    'records': {'tier1': record, 'tier2': record}}."""
    built = build_requirement_sets(table, out_dir=out_dir)
    return {"table": table, "reqsets": built,
            "dut_configs": dut_configs(built, temperature_c=table.temperature_c, np_cells=table.np),
            "checks": {f"tier{k}": envelope_checks(table, tier=k) for k in (1, 2)},
            "records": {f"tier{k}": settings_record(table, tier=k, reqsets=built) for k in (1, 2)}}


__all__ = [
    "SCHEMA", "FORMAT", "CHANNELS_T1", "CHANNELS_T2", "V3_ONLY", "NAMES", "ALL_NAMES", "SLOT_OF", "GOAL_OF", "SLOTS",
    "TIER_NAMES", "DEFAULT_CONCEPT", "BASE_TIER1", "BASE_TIER2", "BUILT_VERSION", "ROLE", "SETTINGS_FAMILY", "CHECK_ID",
    "RECOVERY_FOLLOWS_T2", "FIXED_RECOVERY_SLOTS", "RECOVERY_DECISION", "RECOVERY_SOURCE", "USABLE_COMPARE",
    "REASON_CODE", "PSEUDO_EXPECT", "HAZARD_OUTCOME_ROWS", "NO_SIL_CHECK", "UT_V2_HAZARD", "GENERATED_FAMILIES",
    "TIER2_EXAMPLES_ONLY_FAMILIES", "TIER2_PASS_RULE", "NUMBER_TEXT", "MIN_MAGNITUDE", "MAX_MAGNITUDE", "MAX_CELLS",
    "OP_TEXT", "Setting", "SettingsTable", "num_text", "normalise_entries", "resolve", "table_from_dict",
    "recommended_tier2", "envelope_bound", "hazard_limit", "envelope_checks", "closed_loop_problems",
    "usable_when_holds",
    "setting_block", "profile", "provenance", "split_counts", "build_requirement_sets", "dut_configs",
    "settings_record", "table_rows", "tier2_families", "generated_specs", "tier2_specs", "tier2_pass", "prepare",
]
