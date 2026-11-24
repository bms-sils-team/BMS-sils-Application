"""What the firmware did after a fault was switched on: the facts of the logs, for the panel of pages ⑤ and ⑥.

A run can carry fault switches (docs/live_run.md, "Fault switches"): NaN (a DUT input is NaN), COM BUS LOST (the
host MCU does not reach its IC), HOST LOST, BUTTON, SHUTDOWN REQ (a command is forced). They are switched by hand while
a run goes on, or written into a scenario; either way the scenario of the run holds them, as ``nan_dropout`` faults,
as times of ``stimulus.bus_lost`` and as breakpoints of ``stimulus.commands``. This module reads them the same way:

``switch_windows``   the times a scenario has a switch on, from its faults, its times without the bus and its
                     command schedule;
``reaction``         for one such time and the logs of the run (a view of bms_core/report/circuit.py): the head line
                     (which switch, since when, what the pack was doing), every change after the switch went on with
                     the time after it, one summary line, and for a switch that went off again what the log shows
                     after that, until the pack is back as it was;
``asked_for``        what covers the input in the session, if anything: the fail-safe requirement of the requirement
                     set, or the response rules of the pack.

Everything here is a fact read from a log, or the name of a requirement or a rule that exists. Nothing is judged and
no word of a verdict is produced: the verdict of a run is that of the judged run (bms_core/tier_b.py), and a run that
goes on has none. The one summary line is made by rule:

* the pack carried a current when the fault began and carries none now: when the current path was opened and which
  FET permission went off;
* the pack carried a current and both FET permissions are as they were: "No reaction so far", with the current and
  the time since the fault (``kind`` "no_reaction"; the page shows it as a warning);
* the pack still carries a current although a FET permission changed: which one, and when;
* the pack carried no current when the fault began: that, and whether a FET permission changed.

Pure: no file is read and nothing of the app is known here.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from .circuit import CHANNELS, PACK_STATES, RESIDUAL_A

#: the switches: the name of the status board, the command a switch forces and the value it forces (None: NaN)
SWITCH_LABELS = {"no_data": "NaN", "bus_lost": "COM BUS LOST", "host_lost": "HOST LOST", "button": "BUTTON",
                 "shutdown_request": "SHUTDOWN REQ"}
#: what a lost bus is, said once under the facts of its panel: it is the fault itself, not something a log shows
BUS_LOST_NOTE = ("With the bus lost no transfer of the firmware reaches its IC, a read or a write: the firmware cannot "
                 "read the IC and cannot switch its FETs. The FET permissions above are those the IC holds by its own "
                 "protections.")
#: NO DATA that ends while the bus is still lost cannot be valid data: the firmware cannot read its IC. What the
#: row says then depends on what the log knows of the MCU: off, on, or not logged (a run that goes on has no such lamp)
MCU_OFF_NO_REPORT = "the firmware runs no more (MCU OFF), so it reports NO DATA no more; the status is that of the IC"
BUS_LOST_NO_REPORT = "the firmware reports NO DATA no more, while the bus is still lost"
BUS_LOST_NO_REPORT_YET = (BUS_LOST_NO_REPORT + " (whether it still runs is not logged while the run goes on: the lamp MCU "
                          "OFF says it after the run)")
SWITCH_COMMANDS = {"host_lost": ("heartbeat", 0.0), "button": ("button", 1.0), "shutdown_request": ("shutdown_request", 1.0)}
#: a DUT input as a fault names it (the job form and the scenario form), and as the head line names it
INPUTS = {"vmax": "the largest group voltage", "vmin": "the smallest group voltage", "i": "the pack current",
          "temp": "the temperature", "max_group_voltage_v": "the largest group voltage",
          "min_group_voltage_v": "the smallest group voltage", "pack_current_a": "the pack current",
          "temperature_c": "the temperature"}
NAN_FAULTS = ("nan_dropout", "dropout_nan")
FLAGS = "FLAGS"                      # the name of the six protection flags where they are told together (_told)
NO_VERDICT = "No verdict while the run goes on: the verdict is that of the judged run on page ⑥."
VERDICT_OF_THE_RUN = "The verdict is that of the judged run: the table of its checks."


def _get(item, key, default=None):
    return item.get(key, default) if isinstance(item, dict) else getattr(item, key, default)


def switch_windows(faults, commands, *, ts_s: Optional[float] = None, bus_lost=None) -> list:
    """The times a scenario has a fault switch on, in the order of time: ``[{"name", "from_s", "until_s", "inputs"}]``.

    * NaN: every time window of a NaN fault (``nan_dropout`` in a job, ``dropout_nan`` in a scenario; a scenario
      fault gives ticks, which need ``ts_s``). ``inputs`` names the DUT inputs that are NaN in it, [] when all four
      are (the switch of page ⑤);
    * COM BUS LOST: every time of ``bus_lost`` (``stimulus.bus_lost`` of the scenario or the job: ``{"from_s",
      "until_s"}`` objects; an entry that is no such object is left out);
    * HOST LOST, BUTTON, SHUTDOWN REQ: every stretch of ``stimulus.commands`` in which the command has the value the
      switch forces (heartbeat 0, button 1, shutdown_request 1).

    ``until_s`` is None for a command that keeps that value to its last breakpoint, and for a time without the bus
    that lasts to the end of the run."""
    out = []
    for window in bus_lost or []:
        try:
            start = float(_get(window, "from_s"))
            end = None if _get(window, "until_s") is None else float(_get(window, "until_s"))
        except (TypeError, ValueError):
            continue
        out.append({"name": "bus_lost", "from_s": start, "until_s": end, "inputs": []})
    by_window: dict = {}
    for fault in faults or []:
        if str(_get(fault, "type")) not in NAN_FAULTS:
            continue
        if _get(fault, "t0_s") is not None:
            start, end = float(_get(fault, "t0_s")), float(_get(fault, "t1_s"))
        elif ts_s:
            start, end = float(_get(fault, "t0_tick")) * float(ts_s), float(_get(fault, "t1_tick")) * float(ts_s)
        else:
            continue
        name = INPUTS.get(str(_get(fault, "signal")))
        if name and name not in by_window.setdefault((round(start, 9), round(end, 9)), []):
            by_window[(round(start, 9), round(end, 9))].append(name)
    for (start, end), inputs in by_window.items():
        out.append({"name": "no_data", "from_s": start, "until_s": end, "inputs": [] if len(inputs) >= 4 else inputs})
    times = [float(x) for x in (commands or {}).get("t") or []]
    for name, (command, forced) in SWITCH_COMMANDS.items():
        values = ((commands or {}).get("values") or {}).get(command)
        if not values or len(values) != len(times):
            continue
        since = None
        for tk, value in zip(times, [float(v) for v in values]):
            if value == forced and since is None:
                since = tk
            elif value != forced and since is not None:
                out.append({"name": name, "from_s": since, "until_s": tk, "inputs": []})
                since = None
        if since is not None:
            out.append({"name": name, "from_s": since, "until_s": None, "inputs": []})
    return sorted(out, key=lambda w: (w["from_s"], list(SWITCH_LABELS).index(w["name"])))


def _seconds(x: float) -> str:
    return f"{x:.1f} s"


def _amps(x: float) -> str:
    """The size of a current: one decimal from 1 A on, two below."""
    return f"{abs(x):.1f} A" if abs(x) >= 1.0 else f"{abs(x):.2f} A"


def _fet_current(view: dict) -> np.ndarray:
    """The current through the FETs: the pack current, or with a declared board current the current of the FET path."""
    return np.asarray(view["i_cmd_a" if view.get("board_declared") else "i_pack_a"], float)


def _lamps(view: dict) -> dict:
    """The states of a view whose changes the panel lists, each a list of True / False / None (not known) per tick:
    the two FET permissions, the six protection flags as the log has them, NO DATA as the firmware reports it, and the
    pack states it reports about itself.

    The status board of the picture holds a protection lamp at its last valid state while the firmware gives no valid
    data (bms_core/report/circuit.py); that rule is the board's and stays. The panel reads the flags of the log
    themselves: the flags a firmware sets with its fail-safe output are a fact of the tick they are set in, and how
    long they stay after the data is back is what a person wants to read (_told names them together)."""
    n = len(view["t"])
    invalid = view.get("invalid")
    invalid = np.zeros(n, dtype=bool) if invalid is None or len(invalid) != n else np.asarray(invalid, dtype=bool)
    lamps = {"CHG FET": [bool(v > 0.5) for v in np.asarray(view["charge_enable"], float)],
             "DSG FET": [bool(v > 0.5) for v in np.asarray(view["discharge_enable"], float)]}
    trips = np.asarray(view["trips"], float)
    for j, channel in enumerate(CHANNELS):
        lamps[channel] = [bool(v > 0.5) for v in trips[:, j]]
    lamps["NO DATA"] = [bool(v) for v in invalid]
    extra = view.get("extra") or {}
    for name, key, value in PACK_STATES:
        a = extra.get(key)
        if a is None or len(a) != n:
            continue
        a = np.asarray(a, float)
        state, held = None, []
        for k in range(n):
            if np.isfinite(a[k]):
                state = bool(a[k] == value)     # a value the firmware reports no more holds its last one
            held.append(state)
        lamps[name] = held
    return lamps


def _said(name: str, now: bool) -> str:
    if name in ("CHG FET", "DSG FET"):
        return f"{name} {'on' if now else 'off'}"
    if name == "NO DATA":
        return "the firmware reports no valid data (NO DATA)" if now else "the firmware has valid data again"
    return f"{name} {'set' if now else 'cleared'}"


def _told(lamps: dict, k: int) -> list:
    """What changed from tick k - 1 to tick k, as (name, state now, words) in the order of the lamps; nothing for tick 0
    and for a state that is not known in one of the two ticks. The six protection flags are told together where they
    change together: all six set after two or more of them were set in one tick is one entry under the name
    FLAGS, "the fail-safe outputs: all six protection flags set" in a tick in which the firmware reports no valid
    data (the outputs the DUT contract names for such a tick) and "all six protection flags set" otherwise; all six
    cleared in one tick is "all six protection flags cleared". Any other change of a flag is an entry of its own."""
    if k == 0:
        return []
    changed = [(name, states[k]) for name, states in lamps.items()
               if states[k] is not None and states[k - 1] is not None and states[k] != states[k - 1]]
    flags = [(name, now) for name, now in changed if name in CHANNELS]
    together = None
    if len(flags) >= 2 and all(now for _, now in flags) and all(lamps[c][k] for c in CHANNELS):
        together = ("the fail-safe outputs: all six protection flags set" if lamps["NO DATA"][k]
                    else "all six protection flags set")
    elif len(flags) == len(CHANNELS) and not any(now for _, now in flags):
        together = "all six protection flags cleared"
    out, told_together = [], False
    for name, now in changed:
        if name in CHANNELS and together is not None:
            if not told_together:
                out.append((FLAGS, bool(flags[0][1]), together))
                told_together = True
            continue
        out.append((name, now, _said(name, now)))
    return out


def _state_words(name: str, now: bool) -> str:
    """A state that differs from the one before the fault, in the words of the closing line."""
    if name == "NO DATA":
        return "the firmware reports no valid data" if now else "the firmware reports valid data"
    return _said(name, now)


def _afterwards(lamps: dict, current: np.ndarray, t: np.ndarray, k_on: int, k_off: int, k_now: int, at_fault: float) -> dict:
    """What the log shows after a switch went off in tick ``k_off``, up to tick ``k_now`` or to the tick in which
    the pack is back as it was before the switch went on, whichever comes first.

    "As it was" is the state of tick ``k_on`` - 1: both FET permissions, the six protection flags, NO DATA and the
    pack states the firmware reports, where the log knows them in both ticks; and a pack that carried a current when
    the fault began (``at_fault``, + charge) carries one in that direction again (a pack that carried none carries
    none).

    ``rows``     [{"after_s", "what"}], the time after the switch went off
    ``back_s``   the time after the switch went off at which the pack was back as it was; None when it is not by k_now
    ``text``     one sentence that says it; one that is not back names what differs."""
    before = {name: states[k_on - 1] for name, states in lamps.items()} if k_on > 0 else {}

    def differs(k: int) -> list:
        out = [_state_words(name, lamps[name][k]) for name, was in before.items()
               if was is not None and lamps[name][k] is not None and lamps[name][k] != was]
        i = float(current[k])
        flows = abs(i) >= RESIDUAL_A
        if carried and not flows:
            out.append("the pack carries no current")
        elif carried and (i < 0) != (at_fault < 0):
            out.append(f"the pack {'gives' if i < 0 else 'takes'} {_amps(i)} (it {'gave' if at_fault < 0 else 'took'} "
                       f"{_amps(at_fault)} before the fault)")
        elif not carried and flows:
            out.append(f"the pack {'gives' if i < 0 else 'takes'} {_amps(i)}")
        return out

    carried = abs(at_fault) >= RESIDUAL_A
    rows, k = [], k_off
    flowing = abs(float(current[k_off])) >= RESIDUAL_A
    back = 0.0 if k_on > 0 and not differs(k_off) else None
    while back is None and k < k_now:
        k += 1
        after = float(t[k] - t[k_off])
        rows += [{"after_s": after, "what": words} for _name, _now, words in _told(lamps, k)]
        now_flows = abs(float(current[k])) >= RESIDUAL_A
        if now_flows != flowing:
            as_before = carried and (current[k] < 0) == (at_fault < 0)
            rows.append({"after_s": after, "what": "the pack current is 0" if not now_flows else
                         f"the pack {'gives' if current[k] < 0 else 'takes'} {_amps(float(current[k]))}"
                         + (" again" if as_before else "")})
        flowing = now_flows
        if k_on > 0 and not differs(k):
            back = after
    span = _seconds(float(t[k] - t[k_off]))
    if k_on == 0:
        text = "The switch was on from the first tick of the run, so the log has no state before it to compare with."
    elif back is not None:
        text = ("The pack was as it was before the fault in the tick the switch went off." if back == 0.0 else
                f"The pack is back as it was before the fault {_seconds(back)} after the switch went off.")
    else:
        text = f"{span} after the switch went off the pack is not back as it was before the fault: {', '.join(differs(k))}."
    return {"rows": rows, "back_s": back, "text": text}


def reaction(view: dict, window: dict, k_now: Optional[int] = None) -> Optional[dict]:
    """What the logs of a run show after the switch of ``window`` (switch_windows) went on, up to tick ``k_now`` (the
    last tick without it), or up to the tick the switch went off when that comes first. None when the run has not
    reached the switch yet.

    ``head``      "NaN from 8.0 s, while the pack gave 6.0 A" (with "to 20.0 s" for a switch that went off)
    ``rows``      [{"after_s", "what"}]: every change of a FET permission, a protection flag, NO DATA as the firmware
                  reports it and a pack state it reports, and the pack current reaching 0 or flowing again, each with
                  the time after the switch went on; the last row of a switch that went off says so. The flags are
                  those of the log: the six flags a firmware sets with its fail-safe output are one row, in the
                  tick the log has them (_told)
    ``after``     only for a switch that went off before the last tick read: what the log shows after that, until
                  the pack is back as it was before the fault or the log ends (_afterwards: ``rows`` with the time
                  after the switch went off, ``back_s``, ``text``)
    ``summary``   {"kind": "opened" | "no_reaction" | "still_flows" | "no_current", "text"} (module text)
    and ``name``, ``label``, ``from_s``, ``until_s`` (the time it went off, None while it is on), ``after_s`` (how
    long after the switch went on the logs were read) and ``current_a`` (the current through the FETs when it went on,
    + charge). A time without the bus also has ``note`` (BUS_LOST_NOTE): what that fault is. NO DATA that goes off
    while the bus is still lost is not said as valid data: the row says that the firmware runs no more when the log
    has MCU OFF in that tick, and otherwise that it reports NO DATA no more while the bus is still lost."""
    t = np.asarray(view["t"], float)
    n = len(t)
    if n == 0:
        return None
    k_now = n - 1 if k_now is None else int(np.clip(k_now, 0, n - 1))
    k_on = int(np.searchsorted(t, float(window["from_s"]) - 1e-9, side="left"))
    if k_on > k_now:
        return None
    until = window.get("until_s")
    k_off = None if until is None else int(np.searchsorted(t, float(until) - 1e-9, side="left"))
    off = k_off is not None and k_off <= k_now
    k_end = k_off if off else k_now
    label = SWITCH_LABELS[window["name"]]
    current = _fet_current(view)
    at_fault = float(current[k_on])
    carried = abs(at_fault) >= RESIDUAL_A
    doing = (f"while the pack {'gave' if at_fault < 0 else 'took'} {_amps(at_fault)}" if carried
             else "while the pack carried no current")
    inputs = window.get("inputs") or []
    head = (label + (f" on {' and '.join(inputs)}" if inputs else "") + f" from {_seconds(float(t[k_on]))}"
            + (f" to {_seconds(float(t[k_off]))}" if off else "") + f", {doing}")
    lamps = _lamps(view)
    rows, went_off, fet_changed = [], {}, False
    flowing = carried
    for k in range(k_on, k_end + 1):
        after = float(t[k] - t[k_on])
        for name, state, said in _told(lamps, k):
            if window["name"] == "bus_lost" and name == "NO DATA" and not state and not (off and k == k_off):
                mcu_off = (lamps.get("MCU OFF") or [None] * n)[k]
                said = MCU_OFF_NO_REPORT if mcu_off else BUS_LOST_NO_REPORT if mcu_off is False else BUS_LOST_NO_REPORT_YET
            rows.append({"after_s": after, "what": said})
            if name in ("CHG FET", "DSG FET"):
                fet_changed = True
                if not state and name not in went_off:
                    went_off[name] = after
        now_flows = abs(float(current[k])) >= RESIDUAL_A
        if k > k_on and now_flows != flowing:
            rows.append({"after_s": after, "what": "the pack current is 0" if not now_flows else
                         f"the pack {'gives' if current[k] < 0 else 'takes'} {_amps(float(current[k]))} again"})
        flowing = now_flows if k > k_on else flowing
        if off and k == k_off:
            rows.append({"after_s": after, "what": f"{label} switched off"})
    after_now = float(t[k_end] - t[k_on])
    flows_now = abs(float(current[k_end])) >= RESIDUAL_A
    both = ["CHG FET", "DSG FET"]
    as_they_were = not fet_changed              # no FET permission changed since the switch went on
    since = f"{_seconds(after_now)} after the fault"
    if not carried:
        kind = "no_current"
        text = "The pack carried no current when the fault began; " + (
            "both FET permissions are as they were, " + since if as_they_were else
            " and ".join(f"the {name} went off {_seconds(when)} after it" for name, when in went_off.items())
            or "a FET permission changed")
    elif not flows_now:
        kind = "opened"
        of_the_current = "DSG FET" if at_fault < 0 else "CHG FET"
        if of_the_current in went_off:
            text = (f"The current path was opened {_seconds(went_off[of_the_current])} after the fault: the {of_the_current} "
                    f"went off" + (" (and the " + next(m for m in both if m != of_the_current) + " too)"
                                   if len(went_off) == 2 else ""))
        else:
            text = f"The pack carries no current {since}, and the {of_the_current} did not go off"
    elif as_they_were:
        kind = "no_reaction"
        text = (f"No reaction so far: both FETs are as they were and the pack {'gives' if current[k_end] < 0 else 'takes'} "
                f"{_amps(float(current[k_end]))}, {since}")
    else:
        kind = "still_flows"
        text = (f"The pack still {'gives' if current[k_end] < 0 else 'takes'} {_amps(float(current[k_end]))} {since}; "
                + (" and ".join(f"the {name} went off {_seconds(when)} after it" for name, when in went_off.items())
                   or "a FET permission came on"))
    out = {"name": window["name"], "label": label, "from_s": float(t[k_on]), "until_s": float(t[k_off]) if off else None,
           "after_s": after_now, "current_a": at_fault, "head": head, "rows": rows, "summary": {"kind": kind, "text": text + "."}}
    if window["name"] == "bus_lost":
        out["note"] = BUS_LOST_NOTE
    if off and k_off < k_now:
        out["after"] = _afterwards(lamps, current, t, k_on, k_off, k_now, at_fault)
    return out


def asked_for(name: str, *, fail_safe: Optional[list] = None, responses: Optional[list] = None, finished: bool = False) -> str:
    """What covers the input of a switch in the session, as one or two sentences; ``finished`` for a run that has
    ended (its verdict exists) instead of one that goes on.

    NaN: ``fail_safe`` is the list of (id, title) of the fail-safe requirements of the requirement set; without
    one the set says nothing about an input that is not valid. COM BUS LOST: no requirement of a requirement set
    covers a lost bus between the host MCU and its IC, and the sentence says so. A command switch: ``responses`` is the list of the
    response rules of the pack ({"id", "when", "then", "within_s"}, bms_core/oracle/responses.py); the rules whose
    ``when`` names the command of the switch are quoted with their deadline, and without one nothing asks for a
    reaction and nothing judges it."""
    verdict = VERDICT_OF_THE_RUN if finished else NO_VERDICT
    if name == "no_data":
        if fail_safe:
            said = "; ".join(f"{rid} ({title})" if title else str(rid) for rid, title in fail_safe)
            return f"Asked for: {said}. {verdict}"
        return f"Asked for: this requirement set says nothing about an input that is not valid. {verdict}"
    if name == "bus_lost":
        return ("Asked for: nothing. No requirement of this requirement set covers a lost bus between the host MCU and "
                f"its IC. {verdict}")
    command, forced = SWITCH_COMMANDS[name]
    rules = [r for r in responses or [] if isinstance(r, dict) and isinstance(r.get("when"), dict)
             and r["when"].get("command") == command and float(r["when"].get("value", 1)) == forced]
    if rules:
        said = "; ".join(f"{r.get('id')}: {json_text(r.get('then'))} within {float(r.get('within_s') or 0):g} s" for r in rules)
        return f"Asked for by the response rules of the pack (page ①): {said}. {verdict}"
    return (f"Asked for: nothing. No response rule of the pack names the command {command} with the value {forced:g}, so "
            f"nothing asks for a reaction and nothing judges it.")


def json_text(value) -> str:
    """A small value of a rule as text (a word, a number, or a map as key value pairs)."""
    if isinstance(value, dict):
        return ", ".join(f"{k} {json_text(v)}" for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return ", ".join(json_text(v) for v in value)
    return str(value)
