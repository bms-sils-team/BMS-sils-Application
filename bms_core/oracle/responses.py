"""Responses of the pack that a run declares: what its FETs do after a command from outside or a pack condition.

The requirement set describes the protections of the pack: when a channel trips, and which enable follows it
(REQ-FET-LOGIC-01 and -02). A pack does more than that. It shuts down when the system asks it to, it opens its
charge path for a charger, a gauge IC puts it to sleep below a voltage of its own after a time of its own. How it
does so differs from one gauge IC and one firmware to the next, and no row of the requirement set says it. Until
2026-11-17 a run was therefore judged up to its first command only, and everything after it was recorded.

A run can now declare these answers as *response rules*. A rule says: when this happens, these enables are in this
state within this time. It is written for what the pack shows from outside, not for how a chip gets there, so the
same form holds for every gauge IC: the thresholds and the times of a chip are the numbers of its rules, and a chip
with two stages has two rules.

    id         a short name of the rule (lower-case letters, digits, hyphens)
    when       the trigger, one of
                 command, value            a command from outside has this value (default 1): the tick in which it
                                           takes it
                 signal, operator,         a DUT input (max_group_voltage_v, min_group_voltage_v, pack_current_a,
                 threshold, for_s          temperature_c) is >= or <= the threshold for for_s without a break (default
                                           0: the first tick): the tick in which that time is complete
    then       charge_enable / discharge_enable: "on" or "off" (an enable a rule does not name is not its business),
               shut_down: true when the pack stops working with this answer (then both enables are "off")
    within_s   the time after the trigger by which the pack has answered

Judging (response_plan, response_checks; the trace applies the plan in reference_model.compare_trace):

* "off": from the tick the DUT turned the enable off after the trigger, at the latest from the deadline tick, the
  enable is expected off whatever the protections say, until a later rule turns it "on". Before that tick it is
  judged as usual: an enable that is still on is on by the rules that held before the trigger.
* "on": a rule that held the enable off ends with the trigger. An enable that is still off is not compared before the
  DUT turned it on, at most until the deadline tick; from there on it is compared with the reference trace as usual.
  This is the rule of a pack that starts with its FETs off (checks.startup_not_compared), from a trigger instead of
  from the start.
* CHK-PACK-RESPONSE, one per trigger that happened: PASS when every enable of the rule was in its state by the
  deadline (an enable to turn on that a protection holds off there owes nothing); FAIL RESPONSE_LATE when one was
  not; INCONCLUSIVE RESPONSE_PENDING when the log ends before the deadline without the answer; INCONCLUSIVE
  REQ_UNDEFINED when the deadline of an enable to turn on follows an invalid input.
* shut_down: from the tick the pack has answered (both enables off, or the deadline), trip flags, status and fault
  mask are not compared any more, and the checks of the single requirements see the log before that tick only: a pack
  that is shut down does not watch its cells. The enables are compared to the end of the log.
* A command that takes a value no rule names is not described by anything: the run is judged up to that tick, as
  before (uncovered_commands; CHK-COMMAND-RESPONSE).

A rule is a statement of the person who declares it, like the start condition of the FETs. It is recorded with the
conditions of the run. It can describe a pack whose FET policy differs from REQ-FET-LOGIC, so what a run was judged
against is the requirement set and its declared rules together.

Independence: this module reads logs and declared rules. It takes the names and defaults of the commands from its
caller, never from the DUT side of the platform.
"""

from __future__ import annotations

import re
from typing import Optional

import numpy as np

from .checks import FAIL, FET_ENABLES, INCONCLUSIVE, PASS, CheckResult, SignalLog, startup_deadline_tick

SIGNALS = ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c")
OPERATORS = (">=", "<=")
STATES = {"on": 1, "off": 0}
MAX_RULES = 32
_RULE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_COMMAND = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def _number(x) -> Optional[float]:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    v = float(x)
    return v if np.isfinite(v) else None


def _state(x) -> Optional[str]:
    """"on" / "off" of a rule; YAML reads an unquoted on / off as true / false, which mean the same here."""
    if isinstance(x, bool):
        return "on" if x else "off"
    return x if isinstance(x, str) and x in STATES else None


def response_rules(raw, *, commands=None) -> list:
    """The response rules a run declares, checked and in one form: a list of ``{"id", "when", "then", "within_s"}``
    (module docstring). ``commands``: the command names a trigger may use (None: any name of the form of one). None or
    an empty list gives no rule. Raises ValueError that names the rule and what is wrong with it."""
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise ValueError("responses must be a list of rules")
    if len(raw) > MAX_RULES:
        raise ValueError(f"responses holds {len(raw)} rules, at most {MAX_RULES} are taken")
    out, seen = [], set()
    for k, rule in enumerate(raw):
        where = f"responses[{k}]"
        if not isinstance(rule, dict):
            raise ValueError(f"{where} must be a map with id, when, then and within_s")
        unknown = sorted(set(rule) - {"id", "when", "then", "within_s"})
        if unknown:
            raise ValueError(f"{where} has the unknown key {unknown[0]!r} (a rule has id, when, then and within_s)")
        rid = rule.get("id")
        if not isinstance(rid, str) or not _RULE_ID.match(rid):
            raise ValueError(f"{where}.id must be a short name of lower-case letters, digits and hyphens, not {rid!r}")
        if rid in seen:
            raise ValueError(f"{where}.id {rid!r} is used twice")
        seen.add(rid)
        where = f"responses[{k}] ({rid})"
        out.append({"id": rid, "when": _when(rule.get("when"), where, commands), "then": _then(rule.get("then"), where),
                    "within_s": _within(rule.get("within_s"), where)})
    return out


def _when(when, where: str, commands) -> dict:
    if not isinstance(when, dict) or ("command" in when) == ("signal" in when):
        raise ValueError(f"{where}.when needs either a command (with a value) or a signal (with operator, threshold and for_s)")
    if "command" in when:
        unknown = sorted(set(when) - {"command", "value"})
        if unknown:
            raise ValueError(f"{where}.when has the unknown key {unknown[0]!r} (a command trigger has command and value)")
        name = when["command"]
        if not isinstance(name, str) or not _COMMAND.match(name) or (commands is not None and name not in commands):
            known = "" if commands is None else f" (the commands are {', '.join(commands)})"
            raise ValueError(f"{where}.when.command {name!r} is no command{known}")
        value = _number(when.get("value", 1))
        if isinstance(when.get("value"), bool):          # YAML: an unquoted on / yes / true
            value = 1.0 if when["value"] else 0.0
        if value is None:
            raise ValueError(f"{where}.when.value must be a number, not {when.get('value')!r}")
        return {"command": name, "value": value}
    unknown = sorted(set(when) - {"signal", "operator", "threshold", "for_s"})
    if unknown:
        raise ValueError(f"{where}.when has the unknown key {unknown[0]!r} (a condition has signal, operator, threshold and for_s)")
    if when["signal"] not in SIGNALS:
        raise ValueError(f"{where}.when.signal {when['signal']!r} is no DUT input (the inputs are {', '.join(SIGNALS)})")
    if when.get("operator") not in OPERATORS:
        raise ValueError(f"{where}.when.operator must be '>=' or '<=', not {when.get('operator')!r}")
    threshold, hold = _number(when.get("threshold")), _number(when.get("for_s", 0))
    if threshold is None:
        raise ValueError(f"{where}.when.threshold must be a number, not {when.get('threshold')!r}")
    if hold is None or hold < 0:
        raise ValueError(f"{where}.when.for_s must be a number of seconds >= 0, not {when.get('for_s')!r}")
    return {"signal": when["signal"], "operator": when["operator"], "threshold": threshold, "for_s": hold}


def _then(then, where: str) -> dict:
    if not isinstance(then, dict):
        raise ValueError(f"{where}.then must name charge_enable and / or discharge_enable with 'on' or 'off'")
    unknown = sorted(set(then) - set(FET_ENABLES) - {"shut_down"})
    if unknown:
        raise ValueError(f"{where}.then has the unknown key {unknown[0]!r} (it has charge_enable, discharge_enable and shut_down)")
    out = {}
    for name in FET_ENABLES:
        if name in then and then[name] is not None:
            state = _state(then[name])
            if state is None:
                raise ValueError(f"{where}.then.{name} must be 'on' or 'off', not {then[name]!r}")
            out[name] = state
    if not out:
        raise ValueError(f"{where}.then names no enable: give charge_enable and / or discharge_enable")
    down = then.get("shut_down", False)
    if not isinstance(down, bool):
        raise ValueError(f"{where}.then.shut_down must be true or false, not {down!r}")
    if down:
        if any(out.get(name) != "off" for name in FET_ENABLES):
            raise ValueError(f"{where}.then.shut_down is for a pack that opens both FETs: charge_enable and discharge_enable "
                             "must both be 'off'")
        out["shut_down"] = True
    return out


def _within(within, where: str) -> float:
    seconds = _number(within)
    if seconds is None or seconds < 0:
        raise ValueError(f"{where}.within_s must be a number of seconds >= 0, not {within!r}")
    return seconds


# ----------------------------------------------------------------------------- triggers
def _default(defaults: Optional[dict], name: str) -> float:
    value = (defaults or {}).get(name)
    return float("nan") if value is None else float(value)


def _command_triggers(rule: dict, given: Optional[dict], defaults: Optional[dict], n: int) -> list:
    """The ticks at which the command of a rule takes the value of the rule: it has it in that tick and had another one
    in the tick before (before the first tick: its default). A DUT without the command entry is given no command."""
    name, value = rule["when"]["command"], rule["when"]["value"]
    if not given or name not in given:
        return []
    series = np.asarray(given[name], dtype=np.float64)[:n]
    if not len(series):
        return []
    has = series == value
    before = np.concatenate([[_default(defaults, name) == value], has[:-1]])
    return [int(k) for k in np.flatnonzero(has & ~before)]


def _condition_triggers(rule: dict, log: SignalLog) -> list:
    """The ticks at which the condition of a rule has held for its time: the N-th tick in a row, N the whole ticks of
    for_s and at least one (as a trip qualifies). It triggers again when it has held again after a break."""
    when = rule["when"]
    signal = log.signals.get(when["signal"])
    if signal is None:
        return []
    x, limit = np.asarray(signal).astype(np.float32), np.float32(when["threshold"])
    holds = (x >= limit) if when["operator"] == ">=" else (x <= limit)
    need = max(1, int(round(when["for_s"] / log.ts_s)))
    out, run = [], 0
    for k, yes in enumerate(holds):
        run = run + 1 if yes else 0
        if run == need:
            out.append(k)
    return out


def trigger_text(rule: dict) -> str:
    when = rule["when"]
    if "command" in when:
        return f"{when['command']} = {when['value']:g}"
    return f"{when['signal']} {when['operator']} {when['threshold']:g} for {when['for_s']:g} s"


def uncovered_commands(given: Optional[dict], defaults: Optional[dict], rules: list) -> Optional[tuple]:
    """(first tick, names) of the commands a run gave its DUT with a value that no rule describes: the first tick at
    which a command changes to such a value (before the first tick a command has its default), and the names of the
    commands that do so anywhere in the run. None when there is none, or when the DUT was given no command. Without
    rules this is the first command that leaves its default (bms_core.harness_a.dll_runner.command_onset)."""
    if not given:
        return None
    covered: dict = {}
    for rule in rules:
        if "command" in rule["when"]:
            covered.setdefault(rule["when"]["command"], set()).add(rule["when"]["value"])
    first, names = None, []
    for name, series in given.items():
        v = np.asarray(series, dtype=np.float64)
        if not len(v):
            continue
        before = np.concatenate([[_default(defaults, name)], v[:-1]])
        changed = ~((v == before) | (np.isnan(v) & np.isnan(before)))
        described = np.isin(v, sorted(covered[name])) if name in covered else np.zeros(len(v), dtype=bool)
        loose = changed & ~described
        if loose.any():
            k = int(np.argmax(loose))
            first = k if first is None else min(first, k)
            names.append(name)
    return None if first is None else (first, names)


# ----------------------------------------------------------------------------- the plan of a log
def response_plan(log: SignalLog, rules: list, *, given: Optional[dict] = None, defaults: Optional[dict] = None) -> Optional[dict]:
    """What the declared rules mean for the enables of ``log``, tick by tick; None without rules.

    ``given`` {command: its value in every tick of the log} is what the DUT was given (None: no command), ``defaults``
    {command: its value before the first tick}. Returns ``{"held_off": {enable: bool array}, "excused_off": {enable:
    bool array}, "events": [...], "shutdown_tick", "ticks"}``:

    * ``held_off``: the ticks on which a rule expects the enable off, whatever the protections say;
    * ``excused_off``: the ticks on which an enable that is still off is not held against the DUT (the answer of an
      "on" rule is due but not late yet);
    * ``events``: one entry per trigger that happened, in time order: the rule, the trigger tick, the deadline tick and
      per enable the first tick at which it had the state of the rule, up to the deadline (None: not by then) and after
      it (for the text of a late answer);
    * ``shutdown_tick``: the tick from which the pack is shut down (the answer of the first ``shut_down`` rule), or
      None.

    Reads the log and the rules only; triggers at the same tick are taken in the order of the rules."""
    if not rules:
        return None
    n = len(log.t)
    triggers = []
    for index, rule in enumerate(rules):
        ticks = _command_triggers(rule, given, defaults, n) if "command" in rule["when"] else _condition_triggers(rule, log)
        triggers += [(k, index) for k in ticks]
    triggers.sort()
    logged = {name: np.asarray(getattr(log, name)) for name in FET_ENABLES}
    held = {name: np.zeros(n, dtype=bool) for name in FET_ENABLES}
    excused = {name: np.zeros(n, dtype=bool) for name in FET_ENABLES}
    events, shutdown = [], None
    for tick, index in triggers:
        rule = rules[index]
        last = tick + startup_deadline_tick(rule["within_s"], log.ts_s)       # the deadline tick of this answer
        answers = {}
        for name in FET_ENABLES:
            if name not in rule["then"]:
                continue
            want = STATES[rule["then"][name]]
            in_time = np.flatnonzero(logged[name][tick: min(last, n - 1) + 1] == want)
            answered = tick + int(in_time[0]) if len(in_time) else None
            later = np.flatnonzero(logged[name][last + 1:] == want) if answered is None and last + 1 < n else []
            if want == 0:
                start = last if answered is None else answered
                if start < n:
                    held[name][start:] = True
            else:
                held[name][tick:] = False
                excused[name][tick: (min(last, n) if answered is None else answered)] = True
            answers[name] = {"state": rule["then"][name], "tick": answered,
                             "later_tick": last + 1 + int(later[0]) if len(later) else None}
        if rule["then"].get("shut_down"):
            down = max(last if a["tick"] is None else a["tick"] for a in answers.values())
            if down < n:
                shutdown = down if shutdown is None else min(shutdown, down)
        events.append({"rule": rule, "tick": int(tick), "deadline_tick": int(last), "answers": answers})
    return {"held_off": held, "excused_off": excused, "events": events, "shutdown_tick": shutdown, "ticks": n}


def response_checks(plan: Optional[dict], expected: dict, undefined, log: SignalLog, rid: str) -> list:
    """CHK-PACK-RESPONSE for every trigger of ``plan`` (response_plan), in time order. ``expected`` {enable: array}
    is what the trace expects of each enable on every tick, the rules that hold it off included; ``undefined`` the
    ticks after an invalid input. An enable to turn on that is not on at the deadline is late only when the trace
    expects it on there."""
    out = []
    for event in (plan or {}).get("events", []):
        out.append(_response_check(event, plan["ticks"], expected, undefined, log.ts_s, rid))
    return out


def _response_check(event: dict, n: int, expected: dict, undefined, ts_s: float, rid: str) -> CheckResult:
    rule, tick, last = event["rule"], event["tick"], event["deadline_tick"]
    states, told = {}, []
    for name, answer in event["answers"].items():
        if answer["tick"] is not None:
            state = "answered"
            told.append(f"{name} {answer['state']} from tick {answer['tick']} ({answer['tick'] * ts_s:g} s)")
        elif n <= last:
            state = "pending"
            told.append(f"{name} not {answer['state']} before the log ends")
        elif answer["state"] == "on" and bool(undefined[last]):
            state = "undefined"
            told.append(f"{name} not on at the deadline, which follows an invalid input (not specified)")
        elif answer["state"] == "on" and int(expected[name][last]) == 0:
            state = "held_off"
            told.append(f"{name} held off at the deadline by a protection or by a later rule")
        else:
            state = "late"
            later = "never in this log" if answer["later_tick"] is None else \
                f"first at tick {answer['later_tick']} ({answer['later_tick'] * ts_s:g} s)"
            told.append(f"{name} not {answer['state']} at the deadline ({later})")
        states[name] = {"state": state, "want": answer["state"], "tick": answer["tick"],
                        "time_s": None if answer["tick"] is None else round(answer["tick"] * ts_s, 9)}
        if state == "late":
            states[name]["first_tick_after_the_deadline"] = answer["later_tick"]
    found = {s["state"] for s in states.values()}
    head = (f"rule {rule['id']}: {trigger_text(rule)} at tick {tick} ({tick * ts_s:g} s), answer due within "
            f"{rule['within_s']:g} s (tick {last})")
    if "late" in found:
        verdict, code = FAIL, "RESPONSE_LATE"
    elif "undefined" in found:
        verdict, code = INCONCLUSIVE, "REQ_UNDEFINED"
    elif "pending" in found:
        verdict, code = INCONCLUSIVE, "RESPONSE_PENDING"
    else:
        verdict, code = PASS, "OK"
    return CheckResult("CHK-PACK-RESPONSE", rid, verdict,
                       expected={"rule": rule["id"], "when": trigger_text(rule), "trigger_tick": tick, "deadline_tick": last,
                                 "within_s": rule["within_s"], "then": dict(rule["then"])},
                       measured=states, reason_code=code, reason=f"{head}: {'; '.join(told)}")
