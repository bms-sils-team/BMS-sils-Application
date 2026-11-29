"""Recovery advice and body diode use of a closed-loop run: the file a run folder gets, the sentences that say it, and
a trial of another recovery level.

The numbers come from the oracle package, which reads the logs of a run, a requirement as the oracle sees it and the
body diode a run declares: bms_core/oracle/recovery_advice.py (what a tripped voltage protection did until it recovered
or the run ended, and what another recovery level would have done) and bms_core/oracle/body_diode.py, body_diode_use
(which body diode carried a current, for how long and how much, also in a run that declares no diode and whether or not
a protection tripped). This module is the runner's side of both:

* ``advice_document`` builds the document of a run folder, and ``write_advice`` writes it as ``recovery_advice.json``
  next to the logs (contracts/recovery_advice/1). A run in which no verified voltage protection tripped and no current
  passed a body diode has no document and no file. bms_core.tier_b.run_tier_b writes the file after it has judged a
  run. The run record does not change: its key sets are pinned by tests and compared by the regression gates, and the
  advice is no part of the evidence about the DUT. A reader finds the advice by the file (``read_advice``), or works it
  out again for a run folder that was written before the file existed (``advice_of_folder``).
* ``sentences``, ``level_rows`` and ``diode_use_lines`` write what every reader shows (the command line, the report,
  page 6 of the app), so the three use the same words; they are kept in the document.
* ``trial_inputs`` makes what a second run of the same scenario with another recovery level needs: a copy of the
  requirement set with that one level changed, written to a folder of the caller, and the DUT configuration with the
  level in the slot of that channel. No file of the repository and no file a person attached is changed.
* ``session_inputs`` makes what a session needs to run with a level a person chose after such a trial: a copy of the
  set the session started from with every level chosen so far, and the session's DUT configuration with the level in
  its slot; ``session_back`` is the way back. A trial of the session's copy is a trial like any other; a trial of a
  trial copy stays refused.

All of it is information. It is no check, it has no verdict, and it never enters ``results.checks``.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Optional

import yaml

from bms_core.oracle.body_diode import body_diode_limit, body_diode_use
from bms_core.oracle.checks import CHANNELS, SignalLog
from bms_core.oracle.physical import load_plant_csv
from bms_core.oracle.recovery_advice import advice_of_run
from bms_core.oracle.refused_charge import refused_charge_use, regeneration_limit, returns_current
from bms_core.requirements import RequirementSet, load_requirement_set, load_yaml, oracle_view

SCHEMA = "bms-sils/recovery-advice/1"
FILE_NAME = "recovery_advice.json"
WHAT_IT_IS = ("Information for a person who chooses a recovery level or a FET, not a verdict: it is no check of the run and "
              "nothing gates on it. The times of the other recovery levels are read from this run and are exact for it up "
              "to that recovery; what follows a recovery would have been another run.")
TRIAL_MARK = "-TRIAL-"
#: the current a FET's body diode carries: the one its channel does not block
DIODE_FLOW = {"charge": "a discharge current", "discharge": "a charge current"}


# ----------------------------------------------------------------------------------------------- sentences
def _num(x, digits: int = 3) -> str:
    return f"{float(x):.{digits}f}"


def sentences(entry: dict) -> dict:
    """What a reader is told about one entry of the advice: ``title``, ``figures`` (three numbers with their names),
    ``diode`` (one or two sentences), ``levels`` (one sentence on the level furthest from the trip level that
    recovers), ``other_side`` and ``trips`` (empty when there is nothing to say)."""
    ch, unit = entry["channel"], entry.get("unit") or ""
    rec, trip, close = entry["recovery"], entry["trip"], entry["closest"]
    up = rec["operator"] == ">="
    if rec["recovered"]:
        title = f"{ch} recovered {rec['after_trip_s']:g} s after it tripped"
    else:
        title = f"{ch} did not recover in this run"
    figures = [{"name": "recovery level", "value": f"{_num(rec['level'])} {unit}"},
               {"name": f"{close['name']} after the trip", "value": f"{_num(close['value'])} {unit}"}]
    if rec["recovered"]:
        figures.append({"name": "recovered at", "value": f"{rec['at_s']:g} s"})
    elif close["short_by"] > 0:
        figures.append({"name": "short of the recovery level by", "value": f"{_num(close['short_by'])} {unit}"})
    else:
        figures.append({"name": "at the recovery level for", "value": f"{close['level_held_for_s']:g} s of {rec['time_s']:g} s"})

    diode, lines = entry.get("diode"), []
    held = entry.get("held_off")
    if held and diode:
        fet, direction = held["fet"], diode["direction"]
        if diode["conducting_s"] > 0:
            mean, peak = diode["mean_current_a"], diode["peak_current_a"]
            amount = (f"{mean:.2f} A of {direction} current" if abs(peak - mean) < 0.005
                      else f"a {direction} current of {mean:.2f} A on average ({peak:.2f} A at most)")
            lines.append(f"While {ch} was tripped the {fet} FET was off, and {amount} passed its body diode for "
                         f"{diode['conducting_s']:g} s (from {diode['first_time_s']:g} s to {diode['last_time_s']:g} s).")
            d = diode.get("declared")
            if d:
                over = diode.get("over_limit_s", 0.0)
                lines.append(f"With the declared diode ({d['forward_voltage_v']:g} V forward voltage, limit {d['max_power_w']:g} W) "
                             f"that is {diode['peak_power_w']:.1f} W at most and {diode['heat_j']:.0f} J of heat, "
                             + (f"above the limit for {over:g} s" if over > 0 else "never above the limit")
                             + " (CHK-BODY-DIODE of this run judges the limit).")
            else:
                lines.append("The run declares no body diode (pack.body_diode), so no power and no heat is worked out.")
        else:
            lines.append(f"While {ch} was tripped the {fet} FET was off and no {direction} current passed its body diode.")

    highest = entry.get("highest_level_shown")            # rounded towards the trip level: a number that still recovers
    side = "below" if up else "above"
    if rec["recovered"]:
        levels = ""
    elif highest is not None:
        levels = (f"A recovery level at or {side} {_num(highest)} {unit} would have recovered in this run "
                  f"(held for the recovery time of {rec['time_s']:g} s).")
    else:
        levels = (f"No recovery level on the recovery side of the trip level ({trip['level']:g} {unit}) would have recovered "
                  f"in this run: the signal held none for {rec['time_s']:g} s after the trip.")

    back, other = entry.get("return"), ""
    if back:
        other = (f"After the trip cut {abs(back['cut_current_a']):.2f} A, the signal returned to {_num(back['value'])} {unit} by "
                 f"itself within {back['after_s']:g} s ({back['stretch_s']:g} s without current followed the trip"
                 + ("; it was still moving when they ended" if back["still_moving"] else "") + "). "
                 f"A recovery level {side} that value is reached without anything having changed, and the pack switches "
                 "on and off by itself."
                 + (" The present level is on that side." if back["past_the_level"] else ""))
    trips = f"{ch} tripped {entry['trips_in_run']} times in this run." if entry.get("trips_in_run", 1) > 1 else ""
    return {"title": title, "figures": figures, "diode": lines, "levels": levels, "other_side": other, "trips": trips}


def level_rows(entry: dict) -> list:
    """The table of recovery levels of one entry as rows of text, the present level first."""
    unit, declared = entry.get("unit") or "", bool((entry.get("diode") or {}).get("declared"))
    # the level furthest from the trip level that recovers: the highest one where the recovery side is above the level
    furthest = " (highest)" if (entry.get("recovery") or {}).get("operator") == ">=" else " (lowest)"
    rows = []
    for r in entry.get("levels") or []:
        mark = " (now)" if r.get("present") else (furthest if r.get("highest") else "")
        row = {"recovery level": f"{_num(r['level'])} {unit}{mark}",
               "reached in this run": f"{r['recovery_time_s']:g} s" if r["reached"] else "not reached"}
        d = r.get("diode")
        if d is not None:
            least = "" if r["reached"] or not d["conducting_s"] else "at least "
            row["current through the body diode"] = f"{least}{d['conducting_s']:g} s" if d["conducting_s"] else "none"
            if declared:
                row["heat in the diode"] = f"{least}{d.get('heat_j', 0.0):.0f} J" if d["conducting_s"] else "none"
        rows.append(row)
    return rows


def diode_use_lines(use: Optional[dict]) -> list:
    """One line for every FET whose body diode carried a current in the run (``use``: body_diode_use of the oracle):
    for how long in all and without a break, and how much; with a declared diode its power, heat and time above the
    limit, without one what to do to see them."""
    if not use:
        return []
    declared, out = use.get("declared"), []
    for fet in ("charge", "discharge"):
        e = (use.get("by_fet") or {}).get(fet)
        if not e:
            continue
        line = (f"body diode of the {fet} FET: {e['conducting_s']:g} s in all, {e['longest_stretch_s']:g} s without a break, "
                f"up to {e['peak_current_a']:.2f} A ({DIODE_FLOW[fet]} while the {fet} FET was off, {e['mean_current_a']:.2f} A "
                f"on average; the longest stretch began at {e['longest_stretch_from_s']:g} s).")
        if declared:
            over = e.get("over_limit_s", 0.0)
            line += (f" With the declared diode ({declared['forward_voltage_v']:g} V forward voltage, limit "
                     f"{declared['max_power_w']:g} W): up to {e['peak_power_w']:.1f} W, {e['heat_j']:.0f} J of heat, "
                     + (f"above the limit for {over:g} s" if over > 0 else "never above the limit")
                     + " (CHK-BODY-DIODE of this run judges the limit).")
        else:
            line += (" The run declares no body diode, so its heat is not known and nothing judges it: declare the diode "
                     "on the run page of the app (pack.body_diode of a scenario file) to see its heat and have it judged.")
        out.append(line)
    return out


def refused_use_lines(use: Optional[dict], separate: bool = False) -> list:
    """One line for a run in which a load that returns current asked to charge while the charge FET was off (``use``:
    refused_charge_use of the oracle with ``declared``, the regeneration the run declares or None): for how long in all
    and without a break, and how much; with a declaration that CHK-REFUSED-CHARGE judges it, without one what to do
    to have it judged.

    ``separate``: the run declares separate charge and discharge paths (pack.fet_arrangement "parallel"). Such a run is
    not judged for a refused charge, whatever it declares (bms_core/oracle/refused_charge.py, decided by the lead on
    2026-11-29), and the line says what the numbers then are: charge the pack model did not let in, which a pack with
    such paths would have taken through its discharge path."""
    if not use:
        return []
    line = (f"charge FET off while the load asked to charge: {use['refused_s']:g} s in all, {use['longest_stretch_s']:g} s "
            f"without a break, up to {use['peak_refused_a']:.2f} A ({use['refused_charge_as']:g} A s that found no way into "
            f"the pack; first at {use['first_time_s']:g} s).")
    if separate:
        return [line + " The run declares separate charge and discharge paths: there the current a load returns comes "
                "back through the discharge path and charges the pack, whatever the charge FET does. The pack model has one "
                "path and let that current vanish instead: the run shows less charge than such a pack would take, and "
                "nothing judges it."]
    line += (" The pack model lets that current vanish; a load that does not stop by itself would raise the voltage at "
             "the terminals with it.")
    declared = use.get("declared")
    if declared:
        line += (f" The run declares such a load ({declared['bus_capacitance_f'] * 1e6:g} uF at the terminals, "
                 f"{declared['max_fet_voltage_v']:g} V across the open charge FET): CHK-REFUSED-CHARGE of this run judges it.")
    else:
        line += (" The run declares no load that regenerates, so nothing judges it: declare the load on the run page of "
                 "the app (pack.regeneration of a scenario file: the capacitance at the terminals and the voltage the open "
                 "charge FET takes) to have it judged.")
    return [line]


def advice_lines(doc: Optional[dict]) -> list:
    """The lines the command line prints for a run that has a document; none for a run without."""
    if not doc:
        return []
    if doc.get("error"):
        return [f"  recovery advice: not worked out ({doc['error']})"]
    out = []
    for e in doc.get("advice") or []:
        t = e.get("text") or sentences(e)
        figures = "; ".join(f"{f['name']} {f['value']}" for f in t["figures"])
        out.append(f"  recovery advice (information, not a verdict): {e['req_id']}: {t['title']}: {figures}")
        for line in [*t["diode"], t["levels"], t["other_side"], t["trips"]]:
            if line:
                out.append(f"    {line}")
    use = doc.get("body_diode_use")
    for line in (use or {}).get("text") or diode_use_lines(use):
        out.append(f"  {line}")
    changes = (use or {}).get("changes") or diode_change_lines(use, doc.get("advice"))
    if changes:                                         # only for a run whose declared limit was exceeded
        out.append(f"  {CHANGES_TITLE}")
        out += [f"    {line}" for line in changes]
    refused = doc.get("refused_charge_use")
    for line in (refused or {}).get("text") or refused_use_lines(refused, doc.get("fet_arrangement") == "parallel"):
        out.append(f"  {line}")
    return out


# ----------------------------------------------------------------------------------------------- the document of a run
def advice_document(verifies, rs: RequirementSet, run_dir, *, diode: Optional[dict] = None, scenario_id: str = "",
                    parallel: bool = False, schedule=None, starts_off: bool = False, charger: bool = False,
                    regeneration: Optional[dict] = None) -> Optional[dict]:
    """The document of a judged closed-loop run folder (signals.csv, plant.csv): the recovery advice for the trip
    requirements of ``verifies`` (requirement ids), the body diode use of the run and, since 2026-11-29, the charge a
    load asked for while the charge FET was off. None when no voltage protection among them tripped, no current passed
    a body diode and no such charge was refused. ``diode``: the body diode the run declares
    (bms_core.oracle.applicability.body_diode_of), or None. A requirement that does not apply to the run's conditions is
    read all the same, and so is the part of a run after a command from outside: this says what happened, it judges
    nothing.

    The refused charge (``refused_charge_use``) is told for a run without a charger (``charger``: the job declares
    stimulus.charger, a source that stops by itself) whose request returns current (``schedule``: the requested current
    of the run as its conditions hold it; a discharge part and a charge part) or that declares a load that regenerates
    (``regeneration``: bms_core.oracle.applicability.regeneration_declared, or None). ``starts_off``: the pack starts
    with its FETs off. The ticks are the ones CHK-REFUSED-CHARGE counts. For a run with separate charge and discharge
    paths (``parallel``) nothing judges them, whatever the run declares, and the line says so and why
    (refused_use_lines)."""
    run_dir = Path(run_dir)
    log = SignalLog.from_csv(run_dir / "signals.csv", rs.ts_s)
    plant = load_plant_csv(run_dir / "plant.csv") if (run_dir / "plant.csv").is_file() else None
    reqs = []
    for rid in verifies or []:
        try:
            lr = rs.by_id(rid)
        except KeyError:
            continue
        if lr.usable and lr.kind == "trip":
            reqs.append(oracle_view(lr))
    entries = advice_of_run(reqs, log, plant, None if parallel else diode)
    if parallel:                # separate charge and discharge paths (pack.fet_arrangement): no body diode carries the
        for e in entries:       # pack current, so the document says nothing of one: no sentence, no column, no use
            e.pop("diode", None)
            for level in e.get("levels") or []:
                level.pop("diode", None)
    use = None if parallel or log.check_grid() else body_diode_use(log, plant, diode)
    refused = None
    if not charger and not log.check_grid() and (regeneration is not None
                                                 or returns_current([s.get("a") for s in schedule or []])):
        refused = refused_charge_use(log, schedule, starts_off=starts_off)
    if not entries and not use and not refused:
        return None
    for e in entries:
        e["text"] = sentences(e)
        e["table"] = level_rows(e)
    doc = {"schema": SCHEMA, "run_id": run_dir.name, "scenario_id": str(scenario_id),
           "reqset": {"id": rs.id, "version": rs.version, "sha256": rs.sha256, "trial": TRIAL_MARK in str(rs.id)},
           "body_diode": None if diode is None or parallel else dict(diode), "what_it_is": WHAT_IT_IS, "advice": entries}
    if parallel:
        doc["fet_arrangement"] = "parallel"
    if use:
        doc["body_diode_use"] = {**use, "text": diode_use_lines(use)}
        changes = diode_change_lines(use, entries)
        if changes:                                     # a run within its limit, or without a declaration, has no such key
            doc["body_diode_use"]["changes"] = changes
    if refused:                                         # a run in which no such charge was refused has no such key
        told = {**refused, "declared": None if regeneration is None else dict(regeneration)}
        doc["refused_charge_use"] = {**told, "text": refused_use_lines(told, separate=parallel)}
    return doc


def write_advice(run_dir, doc: dict) -> str:
    """Writes ``doc`` as recovery_advice.json into the run folder and returns the file name."""
    (Path(run_dir) / FILE_NAME).write_text(json.dumps(doc, indent=2), encoding="utf-8", newline="\n")
    return FILE_NAME


def run_advice(verifies, rs: RequirementSet, run_dir, *, diode: Optional[dict] = None, scenario_id: str = "",
               parallel: bool = False, **refused) -> Optional[str]:
    """Works the document of a run folder out and writes it; the file name, or None for a run that has none (no file
    is written). It is information: when it cannot be worked out, the run keeps its record, and the file says why
    instead (``error``). ``refused``: what advice_document needs to tell a refused charge (schedule, starts_off,
    charger, regeneration)."""
    try:
        doc = advice_document(verifies, rs, run_dir, diode=diode, scenario_id=scenario_id, parallel=parallel, **refused)
    except Exception as e:  # noqa: BLE001 - never at the cost of the run's record
        doc = {"schema": SCHEMA, "run_id": Path(run_dir).name, "scenario_id": str(scenario_id), "what_it_is": WHAT_IT_IS,
               "advice": [], "error": f"{type(e).__name__}: {e}"}
    return None if doc is None else write_advice(run_dir, doc)


def read_advice(run_dir) -> Optional[dict]:
    """The document of a run folder (recovery_advice.json), or None when the folder has none or it cannot be read as
    one."""
    try:
        doc = json.loads((Path(run_dir) / FILE_NAME).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("schema") == SCHEMA else None


def _refused_inputs(run_dir: Path, pack: dict) -> dict:
    """What advice_document needs to tell a refused charge, read from a run folder: the requested current of its job on
    the tick grid, whether the job declares a charger, and the start state and the regeneration of its pack. A folder
    without a job that can be read gives nothing, and the document then says nothing of a refused charge."""
    try:
        from bms_core.oracle.applicability import tier_b_conditions
        job = json.loads((Path(run_dir) / "job.json").read_text(encoding="utf-8-sig"))
        stimulus = job.get("stimulus") if isinstance(job.get("stimulus"), dict) else {}
        return {"schedule": tier_b_conditions(job.get("pack"), stimulus).current_schedule,
                "starts_off": pack.get("initial_fets") == "off", "charger": stimulus.get("charger") is not None,
                "regeneration": regeneration_limit(pack.get("regeneration"))}
    except Exception:  # noqa: BLE001 - an old or foreign folder
        return {}


def advice_of_folder(run_dir, record: Optional[dict] = None) -> Optional[dict]:
    """The document of a closed-loop run folder: its recovery_advice.json, or, for a folder without one (a run of
    before 2026-11-24, or of another tool), the document worked out from its logs, the requirement set its record names
    and the body diode its job declares. Nothing is written. None when there is nothing to say or the folder lacks what
    it takes (the record, the logs, a requirement set that still loads and is the one of the run)."""
    doc = read_advice(run_dir)
    if doc is not None:
        return doc
    run_dir = Path(run_dir)
    try:
        if record is None:
            record = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8-sig"))
        if record.get("tier") != "B" or not (run_dir / "signals.csv").is_file():
            return None
        scenario = record.get("scenario") or {}
        rs = load_requirement_set(Path(str((record.get("reqset") or {})["path"])))
        if rs.sha256 != (record.get("reqset") or {}).get("sha256"):
            return None                                    # the set has changed since the run: its levels are not the run's
        pack = scenario.get("pack") or {}
        diode = body_diode_limit(pack.get("body_diode"))
        parallel = pack.get("fet_arrangement") == "parallel"
        return advice_document(scenario.get("verifies") or [], rs, run_dir, diode=diode, scenario_id=str(scenario.get("id") or ""),
                               parallel=parallel, **_refused_inputs(run_dir, pack))
    except Exception:  # noqa: BLE001 - an old or foreign folder: nothing rather than an error on a results page
        return None


def entry_of(doc: Optional[dict], req_id: str) -> Optional[dict]:
    return next((e for e in (doc or {}).get("advice") or [] if e.get("req_id") == req_id), None)


# ----------------------------------------------------------------------------------------------- a trial of another level
def slot_of(channel: str) -> int:
    """The index of the recovery level of ``channel`` in the thresholds of a DUT configuration (trip and recovery of
    COV, CUV, OCC, OCD, OT, UT in that order)."""
    return 2 * CHANNELS.index(channel) + 1


def trial_inputs(reqset_path, dut_params: dict, req_id: str, level: float, folder, *, of_run: str = "") -> dict:
    """What a second run with another recovery level of one requirement needs.

    Writes a copy of the requirement set at ``reqset_path`` into ``folder`` in which the recovery level of ``req_id``
    is ``level`` and nothing else of a requirement differs; its id ends with -TRIAL-<channel>-REC-<level>, and its
    note says what was changed and for which run. Returns ``{"reqset_path", "reqset_id", "dut_params", "slot",
    "channel", "level", "was", "note"}``: the copy, and ``dut_params`` with ``level`` in the recovery slot of the
    channel. The set it was made from and the DUT configuration handed in are not changed.

    ValueError with a sentence for a requirement that is no trip requirement with a recovery, a level that is not on
    the recovery side of the trip level, a set that is a derived safety profile or already a trial, or a DUT
    configuration without that slot."""
    reqset_path = Path(reqset_path)
    base = load_requirement_set(reqset_path)
    try:
        lr = base.by_id(req_id)
    except KeyError:
        raise ValueError(f"the requirement set {base.id} holds no {req_id}") from None
    row = lr.data
    if lr.kind != "trip" or not row.get("recovery") or row.get("channel") not in CHANNELS:
        raise ValueError(f"{req_id} is no trip requirement with a recovery level")
    if base.meta.get("derived_from") or base.meta.get("safety_concept"):
        raise ValueError(f"{base.id} is a derived safety profile: a trial of a recovery level is made from a plain set")
    if TRIAL_MARK in str(base.id):
        raise ValueError(f"{base.id} is a trial copy already: make the trial from the set of the first run")
    channel, unit = row["channel"], str(row["recovery"]["condition"]["threshold"].get("unit") or "")
    try:
        level = float(level)
    except (TypeError, ValueError):
        raise ValueError(f"a recovery level must be a number, not {level!r}") from None
    trip_level, was = float(row["condition"]["threshold"]["value"]), float(row["recovery"]["condition"]["threshold"]["value"])
    up = row["recovery"]["condition"]["operator"] == ">="
    if level != level or abs(level) == float("inf") or not (level > trip_level if up else level < trip_level):
        raise ValueError(f"a recovery level of {req_id} must be {'above' if up else 'below'} its trip level {trip_level:g} {unit}, "
                         f"not {level:g} {unit}")
    slot = slot_of(channel)
    thresholds = list((dut_params or {}).get("thresholds") or [])
    if len(thresholds) <= slot:
        raise ValueError(f"the DUT configuration has no recovery slot for {channel} ({len(thresholds)} thresholds)")

    doc = copy.deepcopy(load_yaml(reqset_path.read_bytes().decode("utf-8")))
    milli = int(round(abs(level) * 1000))
    trial_id = f"{base.id}{TRIAL_MARK}{channel}-REC-{'M' if level < 0 else ''}{milli}M{unit.upper() if unit.isalpha() else 'U'}"
    note = (f"TRIAL COPY of {base.id} {base.version} (sha256 {base.sha256[:12]}): the recovery level of {req_id} is {level:g} {unit} "
            f"instead of {was:g} {unit}" + (f", tried after run {of_run}" if of_run else "") + ". Every other requirement is "
            "the one of that set. It is a value somebody tries, not a requirement that was decided.")
    doc["reqset"]["id"] = trial_id
    doc["reqset"]["note"] = note
    for r in doc["requirements"]:
        if r.get("id") != req_id:
            continue
        thr = r["recovery"]["condition"]["threshold"]
        thr["value"] = level
        thr.pop("canonical_float32", None)
        thr["source"] = {"doc": "trial value", "page": None, "item": f"recovery advice{' of run ' + of_run if of_run else ''}"}
        thr["derivation"] = f"trial value: {level:g} {unit} instead of {was:g} {unit}"
        thr["assumptions"] = ["TRIAL: a recovery level somebody tries; not decided"]
        if r.get("status") == "approved":                  # an approval covers the row as it was
            r["status"] = "assumed"
        r.pop("approvals", None)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{trial_id}.yaml"
    out.write_text(f"# Trial copy of a requirement set, written by bms_core.recovery.trial_inputs. {note}\n\n"
                   + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8", newline="\n")
    trial = load_requirement_set(out)                     # it must load, and differ in that one level only
    problems = [f"{r.id}: {'; '.join(r.problems)}" for r in trial.requirements if not r.usable and base.by_id(r.id).usable]
    for r in trial.requirements:
        mine, theirs = oracle_view(r), oracle_view(base.by_id(r.id))
        if r.id == req_id:
            got = float(mine["recovery"]["condition"]["threshold"]["value"])
            if _text_of(_but_the_level(mine)) != _text_of(_but_the_level(theirs)) or got != level:
                problems.append(f"{r.id}: more than its recovery level differs")
        elif _text_of(mine) != _text_of(theirs):
            problems.append(f"{r.id}: differs from the set the copy was made from")
    if problems:
        raise ValueError(f"the trial copy of {base.id} is not that set with one level changed: " + "; ".join(problems))
    thresholds[slot] = level
    params = {**copy.deepcopy(dut_params), "thresholds": thresholds}
    params["_comment"] = (str(dut_params.get("_comment") or "") + f" TRIAL: the recovery level of {channel} (slot {slot}) is "
                          f"{level:g} {unit} instead of {float(dut_params['thresholds'][slot]):g} {unit}.").strip()
    return {"reqset_path": out, "reqset_id": trial_id, "dut_params": params, "slot": slot, "channel": channel, "level": level,
            "was": was, "note": note}


def _text_of(view: dict) -> str:
    return json.dumps(view, sort_keys=True, default=str)


def _but_the_level(view: dict) -> dict:
    """A requirement as the oracle sees it without its recovery threshold (the level with its source), its status and
    its approvals: what a trial copy changes of the one requirement it is made for."""
    d = copy.deepcopy(view)
    d.pop("status", None)
    d.pop("approvals", None)
    thr = ((d.get("recovery") or {}).get("condition") or {}).get("threshold")
    if isinstance(thr, dict):
        thr.clear()
    return d


def trial_spec(spec, record: Optional[dict]):
    """The scenario a trial runs: ``spec``, or, when the run of ``record`` was ended on request, the scenario with its
    stop time there (bms_core.scenarios.stopped_at), which is the scenario that run was recorded and judged as."""
    from bms_core.scenarios import stopped_at
    from bms_core.tier_b import ended_on_request

    ended = ended_on_request((record or {}).get("engine"))
    return spec if ended is None else stopped_at(spec, ended)


def comparison_rows(pairs) -> list:
    """Rows that put runs of one scenario next to each other for one requirement: ``pairs`` is
    [(run name, advice entry)]. Each row: the run, its recovery level, when it recovered, the diode time and heat."""
    rows = []
    for run, e in pairs:
        if not e:
            continue
        rec, diode, unit = e["recovery"], e.get("diode") or {}, e.get("unit") or ""
        row = {"run": run, "recovery level": f"{_num(rec['level'])} {unit}",
               "recovered at": f"{rec['at_s']:g} s" if rec["recovered"] else "not in the run"}
        if diode:
            row["current through the body diode"] = f"{diode.get('conducting_s', 0.0):g} s" if diode.get("conducting_s") else "none"
            if diode.get("declared"):
                row["heat in the diode"] = f"{diode.get('heat_j', 0.0):.0f} J"
        rows.append(row)
    return rows


# ----------------------------------------------------------------------------------------------- a level of the session
SESSION_MARK = "-SESSION-"


def _level_tag(channel: str, level: float, unit: str) -> str:
    """A recovery level as a part of the id of a copy: CUV-REC-2800MV for 2.8 V of CUV."""
    milli = int(round(abs(level) * 1000))
    return f"{channel}-REC-{'M' if level < 0 else ''}{milli}M{unit.upper() if unit.isalpha() else 'U'}"


def _recovery_of(base: RequirementSet, req_id: str, level) -> dict:
    """The recovery level of one trip requirement of ``base`` and the level somebody wants instead, as
    {"req_id", "channel", "unit", "was", "level"}. ValueError with a sentence (those of trial_inputs) for a requirement
    that is none of the set or no trip requirement with a recovery, and for a level that is no number or not on the
    recovery side of the trip level."""
    try:
        lr = base.by_id(req_id)
    except KeyError:
        raise ValueError(f"the requirement set {base.id} holds no {req_id}") from None
    row = lr.data
    if lr.kind != "trip" or not row.get("recovery") or row.get("channel") not in CHANNELS:
        raise ValueError(f"{req_id} is no trip requirement with a recovery level")
    unit = str(row["recovery"]["condition"]["threshold"].get("unit") or "")
    try:
        level = float(level)
    except (TypeError, ValueError):
        raise ValueError(f"a recovery level must be a number, not {level!r}") from None
    trip_level, was = float(row["condition"]["threshold"]["value"]), float(row["recovery"]["condition"]["threshold"]["value"])
    up = row["recovery"]["condition"]["operator"] == ">="
    if level != level or abs(level) == float("inf") or not (level > trip_level if up else level < trip_level):
        raise ValueError(f"a recovery level of {req_id} must be {'above' if up else 'below'} its trip level {trip_level:g} {unit}, "
                         f"not {level:g} {unit}")
    return {"req_id": str(req_id), "channel": row["channel"], "unit": unit, "was": was, "level": level}


def level_change_text(change: dict) -> str:
    """One level of a copy that differs from its base, in words."""
    return (f"the recovery level of {change['req_id']} is {change['level']:g} {change['unit']} instead of "
            f"{change['was']:g} {change['unit']}")


def session_inputs(base_path, changes, dut_params: Optional[dict], req_id: str, level: float, folder) -> dict:
    """What a session needs to run, from now on, with a recovery level a person chose (page 6 of the app, after a
    trial of that level).

    ``base_path``: the plain requirement set the session started from. ``changes``: the levels chosen so far in the
    session ([{"req_id", "level"}], empty at first). The choice of ``level`` for ``req_id`` is added to them, or takes
    the place of an earlier choice for that requirement. The result holds every choice that differs from the base set:

    * ``reqset_path``, ``reqset_id``, ``reqset_sha256``: a copy of the base set with those levels, written to
      ``folder/<first 12 characters of the base set's sha256>/<id>.yaml``. Its id is the base id followed by -SESSION-
      and the levels (REQSET-X-SESSION-COV-REC-4100MV-CUV-REC-2800MV), its note says what differs, and nothing else of a
      requirement differs. The same choices of the same base set give the same bytes, so a file that runs were judged
      with is not written again with another content. When no level differs from the base set any more, the base set
      itself is the result (``is_copy`` False) and nothing is written.
    * ``base``: id, version, sha256 and path of the base set; ``changes``: one {"req_id", "channel", "unit", "was",
      "level"} for every level that differs, in the order of the set (``was``: the level of the base set).
    * ``dut_params``: ``dut_params`` with ``level`` in the recovery slot of the channel and ``derived_from`` naming the
      resulting set, so that a caller who keeps a DUT configuration per requirement set keeps this one. The slot is
      left alone, with the reason in ``slot_unchanged_because``, when the configuration has no such slot or says that
      another requirement supplies the levels of that channel. None stays None.
    * ``slot``, ``slot_changed``, ``slot_was``, ``channel``, ``unit``, ``level``, ``was`` (the level of the session
      until now), ``note``.

    The base set and the DUT configuration handed in are not changed, and no file of the base set's folder is written.

    ValueError with a sentence for a base set that is a derived safety profile or a copy itself (a trial copy, a
    session copy), a requirement that is none of the base set or no trip requirement with a recovery, and a level that
    is not on the recovery side of the trip level. It is a person's choice of a level that is recorded here: nothing in
    it says that the level is right."""
    base_path = Path(base_path)
    base = load_requirement_set(base_path)
    if base.meta.get("derived_from") or base.meta.get("safety_concept"):
        raise ValueError(f"{base.id} is a derived safety profile: the copy of a session is made from a plain set")
    if TRIAL_MARK in str(base.id) or SESSION_MARK in str(base.id):
        raise ValueError(f"{base.id} is a copy already: the copy of a session is made from the set the session started from")
    new = _recovery_of(base, req_id, level)
    chosen = {str(c["req_id"]): c["level"] for c in changes or []}
    before = chosen.get(new["req_id"])
    chosen[new["req_id"]] = new["level"]
    known = [r.id for r in base.requirements]
    for rid in chosen:
        if rid not in known:
            raise ValueError(f"the requirement set {base.id} holds no {rid}")
    rows = [_recovery_of(base, rid, chosen[rid]) for rid in known if rid in chosen]
    rows = [r for r in rows if r["level"] != r["was"]]                 # a level back at the base's own value is no change
    for r in rows:
        r["slot"] = slot_of(r["channel"])
    channel, unit, slot = new["channel"], new["unit"], slot_of(new["channel"])

    if rows:
        by_id = {r["req_id"]: r for r in rows}
        tags = sorted(rows, key=lambda r: (CHANNELS.index(r["channel"]), r["req_id"]))
        copy_id = f"{base.id}{SESSION_MARK}" + "-".join(_level_tag(r["channel"], r["level"], r["unit"]) for r in tags)
        note = (f"SESSION COPY of {base.id} {base.version} (sha256 {base.sha256[:12]}): "
                + "; ".join(level_change_text(r) for r in rows) + ". Every other requirement is the one of that set. These "
                "are levels a person chose in the app, not requirements that were decided.")
        doc = copy.deepcopy(load_yaml(base_path.read_bytes().decode("utf-8")))
        doc["reqset"]["id"] = copy_id
        doc["reqset"]["note"] = note
        for r in doc["requirements"]:
            row = by_id.get(r.get("id"))
            if row is None:
                continue
            thr = r["recovery"]["condition"]["threshold"]
            thr["value"] = row["level"]
            thr.pop("canonical_float32", None)
            thr["source"] = {"doc": "session value", "page": None, "item": "a recovery level chosen in the app"}
            thr["derivation"] = f"session value: {row['level']:g} {row['unit']} instead of {row['was']:g} {row['unit']}"
            thr["assumptions"] = ["SESSION: a recovery level a person chose in the app; not decided"]
            if r.get("status") == "approved":              # an approval covers the row as it was
                r["status"] = "assumed"
            r.pop("approvals", None)
        data = (f"# Session copy of a requirement set, written by bms_core.recovery.session_inputs. {note}\n\n"
                + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=110)).encode("utf-8")
        out = Path(folder) / base.sha256[:12] / f"{copy_id}.yaml"
        if not (out.is_file() and out.read_bytes() == data):
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        made = load_requirement_set(out)                   # it must load, and differ in those levels only
        problems = [f"{r.id}: {'; '.join(r.problems)}" for r in made.requirements if not r.usable and base.by_id(r.id).usable]
        for r in made.requirements:
            mine, theirs = oracle_view(r), oracle_view(base.by_id(r.id))
            row = by_id.get(r.id)
            if row is not None:
                got = float(mine["recovery"]["condition"]["threshold"]["value"])
                if _text_of(_but_the_level(mine)) != _text_of(_but_the_level(theirs)) or got != row["level"]:
                    problems.append(f"{r.id}: more than its recovery level differs")
            elif _text_of(mine) != _text_of(theirs):
                problems.append(f"{r.id}: differs from the set the copy was made from")
        if problems:
            raise ValueError(f"the session copy of {base.id} is not that set with its chosen levels: " + "; ".join(problems))
        result = made
    else:
        note = f"{base.id} as it is: no chosen level differs from it"
        result = base

    params, changed, slot_was, why = None, False, None, ""
    if dut_params is not None:
        params = copy.deepcopy(dut_params)
        thresholds = list(params.get("thresholds") or [])
        derived = params.get("derived_from") if isinstance(params.get("derived_from"), dict) else None
        supplies = ((derived or {}).get("requirements") or {}).get(channel)
        if len(thresholds) <= slot:
            why = f"the DUT configuration has no recovery slot for {channel} ({len(thresholds)} thresholds)"
        elif supplies not in (None, new["req_id"]):
            why = f"the DUT configuration takes its {channel} levels from {supplies}, not from {new['req_id']}"
        else:
            slot_was, thresholds[slot], changed = float(thresholds[slot]), new["level"], True
        params["thresholds"] = thresholds
        if derived is not None:
            params["derived_from"] = {**derived, "reqset": result.id, "reqset_version": result.version,
                                      "reqset_sha256": result.sha256}
    return {"reqset_path": Path(result.path), "reqset_id": result.id, "reqset_sha256": result.sha256, "is_copy": bool(rows),
            "base": {"id": base.id, "version": base.version, "sha256": base.sha256, "path": str(base_path)}, "changes": rows,
            "dut_params": params, "slot": slot, "slot_changed": changed, "slot_was": slot_was, "slot_unchanged_because": why,
            "channel": channel, "unit": unit, "level": new["level"], "was": new["was"] if before is None else float(before),
            "note": note}


def session_back(base_path, dut_params: Optional[dict], slots: Optional[dict]) -> Optional[dict]:
    """The DUT configuration of a session that goes back from its copy to the base set at ``base_path``:
    ``dut_params`` with the thresholds of ``slots`` ({slot: the value it had before a level was chosen}) put back and
    ``derived_from`` naming the base set again. Everything else of it stays. None stays None; nothing is written."""
    if dut_params is None:
        return None
    base = load_requirement_set(Path(base_path))
    params = copy.deepcopy(dut_params)
    thresholds = list(params.get("thresholds") or [])
    for slot, value in (slots or {}).items():
        if 0 <= int(slot) < len(thresholds):
            thresholds[int(slot)] = float(value)
    params["thresholds"] = thresholds
    if isinstance(params.get("derived_from"), dict):
        params["derived_from"] = {**params["derived_from"], "reqset": base.id, "reqset_version": base.version,
                                  "reqset_sha256": base.sha256}
    return params


# ----------------------------------------------------------------------------------------------- what can be changed
#: the voltage protection that holds each FET off while it is tripped
HELD_BY = {"charge": "COV", "discharge": "CUV"}
CHANGES_TITLE = "What can be changed (information, not a verdict):"


def diode_change_lines(use: Optional[dict], entries=None) -> list:
    """What a run shows as places to change when the power in a body diode was above the declared limit: one sentence
    with the facts of the run, then one sentence for each place (the current, the FET, the state, the part), built from
    the numbers of ``use`` (body_diode_use of the oracle). ``entries``: the recovery advice of the run, to point at the
    card of the protection that held the FET off. Empty for a run that declares no diode or stayed within its limit.

    It is information: CHK-BODY-DIODE is the verdict. No place is called the right one, and nothing is promised."""
    if not use or not use.get("declared"):
        return []
    declared = use["declared"]
    forward, limit, for_s = float(declared["forward_voltage_v"]), float(declared["max_power_w"]), float(declared.get("for_s") or 0.0)
    out = []
    for fet in ("charge", "discharge"):
        e = (use.get("by_fet") or {}).get(fet)
        if not e:
            continue
        exceeded = e.get("limit_exceeded")
        if exceeded is None:                                # a file written before the field: the time above the limit
            exceeded = float(e.get("over_limit_s") or 0.0) > for_s
        if not exceeded:
            continue
        channel = HELD_BY[fet]
        card = next((x for x in entries or [] if x.get("channel") == channel and (x.get("held_off") or {}).get("fet") == fet), None)
        tripped = e.get("tripped_while")
        if tripped is None:                                 # a file written before the field: the advice of the run says it
            tripped = [channel] if card else []
        if channel in tripped:
            held = f"{channel} held it off"
        elif tripped:
            held = f"it was off while {', '.join(tripped)} was tripped"
        else:
            held = "which protection held it off is not known from the log: no protection flag was set"
        flow = DIODE_FLOW[fet]
        peak, power = float(e["peak_current_a"]), float(e.get("peak_power_w") or forward * float(e["peak_current_a"]))
        allowed = f" (which the power may exceed for {for_s:g} s)" if for_s > 0 else ""
        out.append(f"The {fet} FET was off ({held}), and {flow} of up to {peak:.2f} A passed its body diode for "
                   f"{e['conducting_s']:g} s in all, {e['longest_stretch_s']:g} s in the longest stretch: up to {power:.1f} W "
                   f"against the declared limit of {limit:g} W{allowed}, {float(e.get('heat_j') or 0.0):.0f} J of heat.")
        out.append(f"The current: with the declared forward voltage of {forward:g} V, {flow} of up to {limit / forward:.2f} A "
                   f"stays within the limit; this run had {peak:.2f} A.")
        out.append(f"The FET: closing the {fet} FET again while {flow} flows takes the current out of its diode, where the "
                   "gauge IC or the firmware can do that. The platform does not model such a function, and whether this IC "
                   "has one is for the person to read in its data sheet.")
        if card is not None:
            state = (f" ({channel}): the recovery card of {channel} of this run shows what other recovery levels would have "
                     "done.")
        elif channel in tripped:
            state = (f" ({channel}); this run has no recovery card for it, because its scenario does not verify that "
                     "requirement.")
        else:
            state = "; the log does not say which protection that is."
        out.append(f"The state: ending it sooner is a matter of the recovery level of the protection that holds the {fet} FET "
                   f"off{state}")
        time_part = (f"a declaration with a longer time above the limit than the {for_s:g} s of this run's declaration "
                     f"(the longest stretch above the limit was {float(e.get('longest_over_limit_s') or 0.0):g} s)" if for_s > 0
                     else "a declaration with the time the diode may be above the limit (for_s)")
        out.append(f"The part: a FET whose body diode takes {power:.1f} W, the largest power of this run, or {time_part}, if "
                   "the data sheet of the FET gives one.")
    if out:
        out.append("These are the places where this run can change. None of them is called the right one here, and nothing "
                   "is promised by them.")
    return out
