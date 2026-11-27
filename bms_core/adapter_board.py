"""The board around the MCU in a host adapter: the logic of page 2 and the entry of the contract that runs it (2026-11-27).

A host adapter that is written from the platform's tables (bms_core/adapter_rules.py) needs the facts of the board
that no file of the firmware holds: when the MCU loses and gets back its supply, which pins the board drives and
from what, what a command of the system does to the firmware, and the voltage of a charger. The person who asks
writes them on page 2 in a small *board logic* language, one slot a line::

    MCU_Power_off := MCU.PWR_HOLD = Low
    MCU_Wake := rise(Cmd.BUTTON) OR rise(Cmd.CHARGER_PRESENT)
    MCU.SHUTDN := NOT Cmd.BUTTON
    FAULT_RESET := restart
    SHUTDOWN_REQUEST := call AppShutdown_Request()
    CHARGER := Cmd.CHARGER_PRESENT
    held := MCU.PWR_HOLD = High          # a name of one's own, used by the lines after it

* Signals: ``Cmd.<command>`` (a command of the contract, on at 0.5 and above; a value of BMS_DUT_V2_CMD_NONE is its
  default), ``GaugeIC.<state>`` (the virtual gauge: CHG, DSG, SDM, SDV, EMSHUT, PF, XCHG, XDSG, ShutDown, Valid),
  ``MCU.<pin>`` (the level of a pin of the MCU, by a name of the firmware's headers or as the table writes a pin,
  for example PA5 or P8_2), ``0`` and ``1``.
* Operators: ``AND``, ``OR``, ``NOT``, parentheses, ``= Low`` and ``= High``, ``rise(x)`` and ``fall(x)`` (x went
  from 0 to 1, or from 1 to 0, since the last control period).
* Slots: ``MCU_Power_off`` (the MCU has no supply), ``MCU_Wake`` (the MCU gets its supply back; without it the
  supply is a level: NOT MCU_Power_off in every period), ``MCU.<pin>`` (an input pin the board drives),
  ``FAULT_RESET`` (``restart``: the command restarts the MCU; ``none``), ``SHUTDOWN_REQUEST`` (``call f()``: the
  command calls the firmware's function f, which takes nothing; ``none``) and ``CHARGER`` (while it holds, the
  charger voltage is at the pack terminal). Every slot has a default (DEFAULTS).
* CAN (2026-11-28), for firmware whose stand-ins use the CAN controllers of the platform part sim_can::

      CAN.RX 0x030 every 100 ms while Cmd.HEARTBEAT := chg, dsg, 0, 0, 0, 0, 0, 0
      CAN.RX 0x031 on rise(Cmd.FAULT_RESET) := 1
      CAN_ACK := Cmd.HEARTBEAT              # another node acknowledges the firmware's frames (default 1)
      CAN_Power_off := MCU.BUCK_IN = Low    # the transceiver has no supply (default 0)

  A ``CAN.RX`` line is a frame the system sends to the firmware: its identifier (``extended`` after a 29-bit one),
  when it goes (``every`` a multiple of the control period, while a condition holds; or ``on`` a rise or a fall)
  and its 1 to 8 bytes (a number 0 to 255, or a condition: 0 or 1). ``CAN.RX`` is the first controller (FDCAN1),
  ``CAN2.RX`` the second. A frame goes to the firmware only while its MCU runs and the transceiver has its supply.

The platform checks every name, turns the lines into C and writes the entry (:func:`entry_file`): no other C is
taken from the page. The entry runs one control period in the order of the plan of 2026-11-27: the commands; the
wake of a latched supply; the virtual gauge; a supply that is a level; the start-up of the MCU after a reset, or its
time moved on by one period; the input pins, the pin edges, the command calls and one pass of the firmware's loop;
the outputs; at the end, the loss of a latched supply. The FET permissions are the FET pins of the virtual gauge.
The fault mask is what the firmware itself last read of SafetyStatus over the bus (gauge_smbus' tap) while the MCU
runs, and the trip states of the gauge while it does not. Nothing of this compares a measurement with a threshold
or counts a delay.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Mapping, Optional, Sequence

ENTRY_NAME = "sil_entry.c"
COMMANDS = ("CHARGE_REQUEST", "DISCHARGE_REQUEST", "SHUTDOWN_REQUEST", "CHARGER_PRESENT", "BUTTON", "FAULT_RESET",
            "HEARTBEAT", "HEATER_REQUEST", "FAN_REQUEST", "BALANCING_REQUEST")
#: the states of the virtual gauge a line may read, as C (dut/examples/gauge_host_smbus/sim/virtual_gauge.h)
GAUGE_SIGNALS = {
    "CHG": "VGauge_ChargeFetOn()", "DSG": "VGauge_DischargeFetOn()", "ShutDown": "VGauge_IsShutDown()",
    "Valid": "VGauge_HasValidData()",
    "EMSHUT": "(int)((VGauge_OperationStatus() >> 6) & 1UL)", "SDV": "(int)((VGauge_OperationStatus() >> 10) & 1UL)",
    "PF": "(int)((VGauge_OperationStatus() >> 12) & 1UL)", "XDSG": "(int)((VGauge_OperationStatus() >> 13) & 1UL)",
    "XCHG": "(int)((VGauge_OperationStatus() >> 14) & 1UL)", "SDM": "(int)((VGauge_OperationStatus() >> 16) & 1UL)",
}
SLOTS = ("MCU_Power_off", "MCU_Wake", "FAULT_RESET", "SHUTDOWN_REQUEST", "CHARGER")
#: the board of a slot that a person leaves empty: no loss of supply, a supply that is a level, the two commands
#: without an effect, a charger while CHARGER_PRESENT is on
DEFAULTS = {"MCU_Power_off": "0", "MCU_Wake": None, "FAULT_RESET": "none", "SHUTDOWN_REQUEST": "none",
            "CHARGER": "Cmd.CHARGER_PRESENT"}
#: the SafetyStatus bits the virtual gauge sets, for each channel of the contract in its order (COV, CUV, OCC,
#: OCD, OT, UT): platform data of the virtual gauge, not of the firmware
SAFETY_BITS = ("(1UL << 1)", "(1UL << 0)", "(1UL << 2)", "(1UL << 4)", "((1UL << 12) | (1UL << 13))",
               "((1UL << 26) | (1UL << 27))")
_TOKEN = re.compile(r"\s*(?:(?P<op>:=|\(|\)|=)|(?P<word>[A-Za-z_][\w.]*)|(?P<num>\d+(?:\.\d+)?))")
_NAME = re.compile(r"[A-Za-z_]\w*")
#: the slots of the CAN bus (2026-11-28), kept apart from SLOTS: a board without CAN has none of them
CAN_SLOTS = {"CAN_ACK": "1", "CAN_Power_off": "0"}
_CAN_RX_LINE = re.compile(r"CAN[1-4]?\.RX\b", re.I)
_CAN_RX = re.compile(r"^CAN(?P<ctl>[1-4])?\.RX\s+(?P<id>0[xX][0-9A-Fa-f]+|\d+)(?P<ext>\s+extended)?\s+"
                     r"(?:every\s+(?P<period>\d+)\s*ms(?:\s+while\s+(?P<cond>.+?))?|on\s+(?P<on>.+?))\s*$", re.I)
_CAN_RX_FORM = ("a CAN line is CAN.RX <id> [extended] every <n> ms [while <condition>] := <bytes>, or "
                "CAN.RX <id> [extended] on rise(<condition>) := <bytes>")


class BoardError(Exception):
    """A line of the board logic is not accepted; ``str(e)`` names the line and says why."""


# ------------------------------------------------------------------------------------------------ pins
def pin_names(pins_spec: Mapping, firmware_texts: Mapping[str, str]) -> dict:
    """{name: (port, pin)} of the pins the firmware's headers name, read with the ``pins`` section of a platform
    table: ``name_port_pin`` (one line gives the name, the port and the pin) or ``pin_define`` with ``port_define``
    (STM32: NAME_Pin and NAME_GPIO_Port)."""
    out = {}
    headers = {p: t for p, t in firmware_texts.items() if p.lower().endswith(".h")}
    for text in headers.values():
        rx = pins_spec.get("name_port_pin")
        if rx:
            for m in re.finditer(rx, text, re.M):
                out[m.group(1)] = (int(m.group(2)), int(m.group(3)))
        rx = pins_spec.get("pin_define")
        if rx:
            for m in re.finditer(rx, text, re.M):
                name = m.group(1)
                port_rx = pins_spec["port_define"].replace("{name}", re.escape(name))
                for t2 in headers.values():
                    pm = re.search(port_rx, t2, re.M)
                    if pm:
                        out[name] = (_port_number(pm.group(1)), int(m.group(2)))
                        break
    return out


def _port_number(text: str) -> int:
    return ord(text.upper()) - ord("A") if text.isalpha() else int(text)


def pin_of(name: str, pins: Mapping, pins_spec: Mapping) -> Optional[tuple]:
    """(port, pin) of ``MCU.<name>``: a name of the firmware, or a pin as the table writes one (``port_pin``)."""
    if name in pins:
        return tuple(pins[name])
    rx = pins_spec.get("port_pin")
    m = re.fullmatch(rx, name) if rx else None
    if m:
        return (_port_number(m.group(1)), int(m.group(2)))
    return None


# ------------------------------------------------------------------------------------------------ the language
@dataclass
class Board:
    """The parsed board logic: every slot as a tree, the input pins, the names of one's own."""
    slots: dict                                   # slot -> tree (or "restart"/"none", ("call", f))
    inputs: list                                  # [(pin name, (port, pin), tree)]
    names: dict = field(default_factory=dict)     # own name -> tree
    text: str = ""
    given: list = field(default_factory=list)     # the slots the text sets (the others are DEFAULTS)
    #: the CAN lines (2026-11-28): [{"controller", "id", "extended", "period_ms", "when", "on", "data", "text"}]
    frames: list = field(default_factory=list)
    can_ack: tuple = ("const", 1)
    can_power_off: tuple = ("const", 0)

    @property
    def uses_can(self) -> bool:
        return bool(self.frames) or any(s in self.given for s in CAN_SLOTS)

    @property
    def latched(self) -> bool:
        return self.slots.get("MCU_Wake") is not None


def _tokens(text: str, line_no: int) -> list:
    out, i = [], 0
    text = text.rstrip()
    while i < len(text):
        m = _TOKEN.match(text, i)
        if not m or m.end() == i:
            raise BoardError(f"line {line_no}: {text[i:].strip()[:20]!r} is not understood")
        i = m.end()
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
    return out


class _Parser:
    def __init__(self, tokens: list, line_no: int, resolve):
        self.t, self.k, self.line, self.resolve = tokens, 0, line_no, resolve

    def peek(self) -> Optional[tuple]:
        return self.t[self.k] if self.k < len(self.t) else None

    def take(self) -> tuple:
        tok = self.peek()
        if tok is None:
            raise BoardError(f"line {self.line}: the line ends too early")
        self.k += 1
        return tok

    def word(self, *words) -> bool:
        tok = self.peek()
        return bool(tok and tok[0] == "word" and tok[1].upper() in words)

    def expr(self):
        left = self.term()
        while self.word("OR"):
            self.take()
            left = ("or", left, self.term())
        return left

    def term(self):
        left = self.factor()
        while self.word("AND"):
            self.take()
            left = ("and", left, self.factor())
        return left

    def factor(self):
        if self.word("NOT"):
            self.take()
            return ("not", self.factor())
        atom = self.atom()
        tok = self.peek()
        if tok == ("op", "="):
            self.take()
            level = self.take()
            if level[0] != "word" or level[1].upper() not in ("LOW", "HIGH"):
                raise BoardError(f"line {self.line}: after = comes Low or High")
            return atom if level[1].upper() == "HIGH" else ("not", atom)
        return atom

    def atom(self):
        tok = self.take()
        if tok == ("op", "("):
            inner = self.expr()
            if self.take() != ("op", ")"):
                raise BoardError(f"line {self.line}: a parenthesis is not closed")
            return inner
        if tok[0] == "num":
            if tok[1] not in ("0", "1"):
                raise BoardError(f"line {self.line}: a number in a condition is 0 or 1, not {tok[1]}")
            return ("const", int(tok[1]))
        if tok[0] == "word" and tok[1].lower() in ("rise", "fall") and self.peek() == ("op", "("):
            self.take()
            inner = self.expr()
            if self.take() != ("op", ")"):
                raise BoardError(f"line {self.line}: {tok[1]}( is not closed")
            return (tok[1].lower(), inner)
        if tok[0] == "word":
            return self.resolve(tok[1], self.line)
        raise BoardError(f"line {self.line}: {tok[1]!r} cannot stand here")

    def done(self) -> None:
        if self.peek() is not None:
            raise BoardError(f"line {self.line}: {self.peek()[1]!r} after the end of the condition")


def _condition(text: str, line_no: int, resolve):
    p = _Parser(_tokens(text, line_no), line_no, resolve)
    tree = p.expr()
    p.done()
    return tree


def _can_rx(line: str, line_no: int, resolve, period_ms: int) -> dict:
    """One CAN.RX line (module docstring) as {"controller", "id", "extended", "period_ms", "when", "on", "data",
    "text"}: the bytes are numbers or condition trees."""
    head, sep, body = line.partition(":=")
    m = _CAN_RX.match(head.strip()) if sep else None
    if m is None:
        raise BoardError(f"line {line_no}: {_CAN_RX_FORM}")
    ident, extended = int(m.group("id"), 0), bool(m.group("ext"))
    if ident > (0x1FFFFFFF if extended else 0x7FF):
        raise BoardError(f"line {line_no}: {m.group('id')} is no {'29-bit' if extended else '11-bit'} identifier"
                         + ("" if extended else "; write extended after a 29-bit one"))
    period = when = on = None
    if m.group("period") is not None:
        period = int(m.group("period"))
        if period < period_ms or period % period_ms:
            raise BoardError(f"line {line_no}: every {period} ms: a frame of the board goes at most once per control "
                             f"period, so its period is a multiple of {period_ms} ms")
        if m.group("cond"):
            when = _condition(m.group("cond"), line_no, resolve)
    else:
        on = _condition(m.group("on"), line_no, resolve)
        if on[0] not in ("rise", "fall"):
            raise BoardError(f"line {line_no}: after on comes rise(...) or fall(...)")
    items = [x.strip() for x in body.split(",")]
    if not 1 <= len(items) <= 8 or not all(items):
        raise BoardError(f"line {line_no}: a frame has 1 to 8 bytes, separated by commas")
    data = []
    for x in items:
        if re.fullmatch(r"0[xX][0-9A-Fa-f]+|\d+", x):
            if int(x, 0) > 255:
                raise BoardError(f"line {line_no}: the byte {x} is more than 255")
            data.append(int(x, 0))
        else:
            data.append(_condition(x, line_no, resolve))
    return {"controller": int(m.group("ctl") or 1) - 1, "id": ident, "extended": extended, "period_ms": period,
            "when": when, "on": on, "data": data, "text": line}


def parse_board(text: str, *, pins: Mapping, pins_spec: Mapping, functions: Sequence[str] = (),
                period_ms: int = 100) -> Board:
    """The board logic of ``text`` (module docstring). ``pins`` are the pin names of the firmware (pin_names),
    ``pins_spec`` the ``pins`` section of its table, ``functions`` the functions of the firmware that a
    SHUTDOWN_REQUEST may call (they take nothing), ``period_ms`` the control period (the CAN lines go in its
    multiples). BoardError for the first line that is not accepted."""
    names: dict = {}
    slots: dict = {}
    inputs: list = []
    given: list = []
    frames: list = []
    can_slots: dict = {}

    def resolve(word: str, line_no: int):
        if word in names:
            return names[word]
        head, _, rest = word.partition(".")
        if head == "Cmd" and rest:
            if rest not in COMMANDS:
                raise BoardError(f"line {line_no}: Cmd.{rest} is no command of the contract ({', '.join(COMMANDS)})")
            return ("cmd", rest)
        if head == "GaugeIC" and rest:
            if rest not in GAUGE_SIGNALS:
                raise BoardError(f"line {line_no}: GaugeIC.{rest} is no state of the virtual gauge "
                                 f"({', '.join(GAUGE_SIGNALS)})")
            return ("gauge", rest)
        if head == "MCU" and rest:
            at = pin_of(rest, pins, pins_spec)
            if at is None:
                known = ", ".join(sorted(pins)) or "none"
                raise BoardError(f"line {line_no}: MCU.{rest} is no pin of the firmware (its pin names: {known})")
            return ("pin", rest, at)
        raise BoardError(f"line {line_no}: {word} is neither a signal (Cmd., GaugeIC., MCU.) nor a name of a line above")

    for line_no, raw in enumerate(str(text or "").splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if not line.isascii():
            raise BoardError(f"line {line_no}: only ASCII characters are taken")
        if _CAN_RX_LINE.match(line):
            frames.append(_can_rx(line, line_no, resolve, int(period_ms)))
            continue
        tokens = _tokens(line, line_no)
        if len(tokens) < 3 or tokens[0][0] != "word" or tokens[1] != ("op", ":="):
            raise BoardError(f"line {line_no}: a line is: slot := value")
        target = tokens[0][1]
        body = tokens[2:]
        if target in given or (target.startswith("MCU.") and any(i[0] == target[4:] for i in inputs)):
            raise BoardError(f"line {line_no}: {target} is set twice")
        if target == "FAULT_RESET":
            value = " ".join(t[1] for t in body).lower()
            if value not in ("restart", "none"):
                raise BoardError(f"line {line_no}: FAULT_RESET is restart or none")
            slots[target] = value
        elif target == "SHUTDOWN_REQUEST":
            words = [t[1] for t in body]
            if [w.lower() for w in words] == ["none"]:
                slots[target] = "none"
            elif (len(words) == 4 and words[0].lower() == "call" and _NAME.fullmatch(words[1])
                  and words[2:] == ["(", ")"]):
                if words[1] not in functions:
                    raise BoardError(f"line {line_no}: {words[1]}() is no function of the firmware's headers that "
                                     "takes nothing")
                slots[target] = ("call", words[1])
            else:
                raise BoardError(f"line {line_no}: SHUTDOWN_REQUEST is call <function>() or none")
        else:
            p = _Parser(body, line_no, resolve)
            tree = p.expr()
            p.done()
            if target in ("MCU_Power_off", "MCU_Wake", "CHARGER"):
                slots[target] = tree
            elif target in CAN_SLOTS:
                can_slots[target] = tree
            elif target.startswith("MCU."):
                at = pin_of(target[4:], pins, pins_spec)
                if at is None:
                    raise BoardError(f"line {line_no}: {target} is no pin of the firmware (its pin names: "
                                     f"{', '.join(sorted(pins)) or 'none'})")
                if _uses(tree, "pin", target[4:]):
                    raise BoardError(f"line {line_no}: {target} is driven from itself")
                inputs.append((target[4:], at, tree))
            elif target in SLOTS or "." in target or not _NAME.fullmatch(target):
                raise BoardError(f"line {line_no}: {target} cannot be set")
            else:
                if target in names:
                    raise BoardError(f"line {line_no}: the name {target} is given twice")
                names[target] = tree
                continue
        given.append(target)
    for slot, default in DEFAULTS.items():
        if slot not in slots:
            slots[slot] = default if default in (None, "none") else _Parser(_tokens(default, 0), 0, resolve).expr()
    return Board(slots=slots, inputs=inputs, names=names, text=str(text or ""), given=given, frames=frames,
                 can_ack=can_slots.get("CAN_ACK", ("const", 1)),
                 can_power_off=can_slots.get("CAN_Power_off", ("const", 0)))


def _uses(tree, kind: str, name: str) -> bool:
    if not isinstance(tree, tuple):
        return False
    if tree[0] == kind and len(tree) > 1 and tree[1] == name:
        return True
    return any(_uses(t, kind, name) for t in tree[1:] if isinstance(t, tuple))


def functions_without_arguments(firmware_texts: Mapping[str, str]) -> dict:
    """{function: header} of the functions the firmware's headers declare with ``(void)``."""
    out = {}
    for path, text in sorted(firmware_texts.items()):
        if path.lower().endswith(".h"):
            code = re.sub(r"/\*.*?\*/|//[^\n]*", " ", text, flags=re.S)
            for m in re.finditer(r"\b([A-Za-z_]\w*)\s*\(\s*void\s*\)\s*;", code):
                out.setdefault(m.group(1), path)
    return out


# ------------------------------------------------------------------------------------------------ C
class _Writer:
    """C of the board trees: one function per slot, every rise and fall with a memory of its own."""

    def __init__(self):
        self.memories: list = []                 # C names of the memories of rise and fall
        self.functions: list = []                # C text of the slot functions

    def slot_function(self, cname: str, tree, what: str) -> str:
        if tree[0] == "const":
            self.functions.append(f"/* {what} */\nstatic int {cname}(void)\n{{\n    return {int(tree[1])};\n}}\n")
            return cname
        temps: list = []
        expr = self._c(tree, temps)
        body = "".join(f"    {t}\n" for t in temps)
        self.functions.append(f"/* {what} */\nstatic int {cname}(void)\n{{\n{body}    return ({expr}) ? 1 : 0;\n}}\n")
        return cname

    def _c(self, tree, temps: list) -> str:
        kind = tree[0]
        if kind == "const":
            return str(tree[1])
        if kind == "cmd":
            return f"sil_command_on(BMS_DUT_V2_CMD_{tree[1]})"
        if kind == "gauge":
            return GAUGE_SIGNALS[tree[1]]
        if kind == "pin":
            port, pin = tree[2]
            return f"SimMcu_PinLevel({port}U, {pin}U)"
        if kind == "not":
            return f"!({self._c(tree[1], temps)})"
        if kind in ("and", "or"):
            op = "&&" if kind == "and" else "||"
            return f"(({self._c(tree[1], temps)}) {op} ({self._c(tree[2], temps)}))"
        if kind in ("rise", "fall"):
            inner = self._c(tree[1], temps)
            k = len(self.memories) + 1
            memory = f"s_sil_memory_{k}"
            self.memories.append(memory)
            temps.append(f"int sil_now_{k} = ({inner}) ? 1 : 0;")
            edge = (f"((sil_now_{k} != 0) && ({memory} == 0))" if kind == "rise"
                    else f"((sil_now_{k} == 0) && ({memory} != 0))")
            temps.append(f"int sil_edge_{k} = {edge} ? 1 : 0;")
            temps.append(f"{memory} = sil_now_{k};")
            return f"sil_edge_{k}"
        raise BoardError(f"the condition part {kind!r} has no C")


def _text_of(tree) -> str:
    kind = tree[0]
    if kind == "const":
        return str(tree[1])
    if kind == "cmd":
        return f"Cmd.{tree[1]}"
    if kind == "gauge":
        return f"GaugeIC.{tree[1]}"
    if kind == "pin":
        return f"MCU.{tree[1]}"
    if kind == "not":
        return f"NOT {_text_of(tree[1])}"
    if kind in ("and", "or"):
        return f"({_text_of(tree[1])} {kind.upper()} {_text_of(tree[2])})"
    return f"{kind}({_text_of(tree[1])})"


def entry_file(board: Board, *, series_cells: int, charger_voltage_v: float, period_ms: int = 100,
               shutdown_header: Optional[str] = None, can: bool = False, serial: bool = False) -> dict:
    """The entry of the contract for this board ({"path": ENTRY_NAME, "purpose", "content"}). ``series_cells`` is
    the number of cells in series of the pack (page 1), ``charger_voltage_v`` what a charger holds at the pack
    terminal, ``shutdown_header`` the firmware header that declares the function of SHUTDOWN_REQUEST. ``can`` and
    ``serial`` (2026-11-28): the stand-ins use the platform parts sim_can and sim_serial; with ``can`` every period
    moves the CAN bus and delivers the frames of the board's CAN lines."""
    if not 1 <= int(series_cells) <= 4:
        raise BoardError(f"the virtual gauge has 1 to 4 cells in series, not {series_cells}")
    volts = float(charger_voltage_v)
    if not 0.0 <= volts <= 100.0:
        raise BoardError(f"a charger voltage of {volts:g} V is not taken")
    if board.uses_can and not can:
        raise BoardError("the board logic has CAN lines, and the firmware uses no CAN controller of its table")
    for f in board.frames:
        if f["period_ms"] is not None and (f["period_ms"] < period_ms or f["period_ms"] % period_ms):
            raise BoardError(f"{f['text']}: a frame of the board goes at most once per control period, so its period "
                             f"is a multiple of {period_ms} ms")
    w = _Writer()
    power_off = w.slot_function("sil_slot_power_off", board.slots["MCU_Power_off"],
                                f"MCU_Power_off := {_text_of(board.slots['MCU_Power_off'])}")
    wake = (w.slot_function("sil_slot_wake", board.slots["MCU_Wake"], f"MCU_Wake := {_text_of(board.slots['MCU_Wake'])}")
            if board.latched else None)
    charger = w.slot_function("sil_slot_charger", board.slots["CHARGER"], f"CHARGER := {_text_of(board.slots['CHARGER'])}")
    inputs = [(name, at, w.slot_function(f"sil_slot_input_{k}", tree, f"MCU.{name} := {_text_of(tree)}"))
              for k, (name, at, tree) in enumerate(board.inputs)]
    restart = board.slots["FAULT_RESET"] == "restart"
    call = board.slots["SHUTDOWN_REQUEST"][1] if isinstance(board.slots["SHUTDOWN_REQUEST"], tuple) else None
    if call and not shutdown_header:
        raise BoardError(f"SHUTDOWN_REQUEST calls {call}(), and no header of the firmware declares it")
    edges = []
    if restart:
        edges.append(("fault_reset", "rise(Cmd.FAULT_RESET)", ("rise", ("cmd", "FAULT_RESET"))))
    if call:
        edges.append(("shutdown", "rise(Cmd.SHUTDOWN_REQUEST)", ("rise", ("cmd", "SHUTDOWN_REQUEST"))))
    edge_fns = {key: w.slot_function(f"sil_slot_{key}", tree, f"{text}: {'restart of the MCU' if key == 'fault_reset' else f'call of {call}()'}")
                for key, text, tree in edges}
    frame_fns = []
    if can:
        w.slot_function("sil_slot_can_ack", board.can_ack, f"CAN_ACK := {_text_of(board.can_ack)}")
        w.slot_function("sil_slot_can_power_off", board.can_power_off, f"CAN_Power_off := {_text_of(board.can_power_off)}")
        for k, f in enumerate(board.frames):
            when = w.slot_function(f"sil_frame_{k}_when", f["when"] or f["on"] or ("const", 1), f"{f['text']}: when it goes")
            data = [d if isinstance(d, int) else w.slot_function(f"sil_frame_{k}_byte_{j}", d, f"{f['text']}: byte {j}")
                    for j, d in enumerate(f["data"])]
            frame_fns.append((f, when, data))
    n_in = len(inputs)
    lines = []
    lines.append(_header_comment(board, series_cells, volts, period_ms))
    lines.append('#include <stddef.h>\n#include <stdint.h>\n\n#include "bms_dut_v2.h"\n#include "bms_dut_v2_reset.h"\n'
                 '#include "bms_dut_v2_command.h"\n#include "bms_dut_v2_telemetry.h"\n#include "sim_mcu.h"\n'
                 '#include "virtual_gauge.h"\n#include "gauge_smbus.h"\n'
                 + ('#include "sim_can.h"\n' if can else "") + ('#include "sim_serial.h"\n' if serial else "")
                 + '#include "sil_glue.h"\n'
                 + (f'#include "{PurePosixPath(shutdown_header).name}"\n' if call else "") + "\n")
    lines.append("/* The gauge numbers its protections like the contract numbers its channels. */\n"
                 "#if (VGAUGE_PROTECTIONS != BMS_DUT_V2_CHANNELS) || (VGAUGE_COV != BMS_DUT_V2_COV) || \\\n"
                 "    (VGAUGE_CUV != BMS_DUT_V2_CUV) || (VGAUGE_OCC != BMS_DUT_V2_OCC) || \\\n"
                 "    (VGAUGE_OCD != BMS_DUT_V2_OCD) || (VGAUGE_OT != BMS_DUT_V2_OT) || (VGAUGE_UT != BMS_DUT_V2_UT)\n"
                 "#error \"gauge protections and contract channels must have the same order\"\n#endif\n\n")
    lines.append(f"#define SIL_PERIOD_MS          {int(period_ms)}U\n"
                 f"#define SIL_SERIES_CELLS       {int(series_cells)}U   /* page 1 */\n"
                 f"#define SIL_CHARGER_VOLTAGE_V  {volts!r}f   /* page 2: what a charger holds at the pack terminal */\n"
                 "#define SIL_COMMAND_ON_LEVEL   0.5f\n"
                 + (f"#define SIL_INPUTS             {n_in}U   /* the input pins the board drives */\n" if n_in else "")
                 + (f"#define SIL_FRAMES             {len(frame_fns)}U   /* the CAN lines of the board */\n"
                    if frame_fns else "")
                 + "\n")
    lines.append("/* the SafetyStatus bits the virtual gauge sets for each channel of the contract (platform data) */\n"
                 "static const uint32_t k_safety_bits[BMS_DUT_V2_CHANNELS] = {\n    "
                 + ",\n    ".join(SAFETY_BITS) + "};\n"
                 "static const uint32_t k_faults[BMS_DUT_V2_CHANNELS] = {\n"
                 "    BMS_DUT_V2_FAULT_COV, BMS_DUT_V2_FAULT_CUV, BMS_DUT_V2_FAULT_OCC,\n"
                 "    BMS_DUT_V2_FAULT_OCD, BMS_DUT_V2_FAULT_OT, BMS_DUT_V2_FAULT_UT};\n"
                 "static const float k_command_defaults[BMS_DUT_V2_COMMAND_VALUES] = BMS_DUT_V2_CMD_DEFAULTS;\n\n")
    inputs_at = ", ".join(f"{{{at[0]}U, {at[1]}U}}" for _, at, _ in inputs)
    lines.append((f"/* port and pin of each input: {', '.join(f'MCU.{name}' for name, _, _ in inputs)} */\n"
                  f"static const uint32_t k_input_pins[SIL_INPUTS][2] = {{{inputs_at}}};\n\n" if n_in else "")
                 + "static float s_commands[BMS_DUT_V2_COMMAND_VALUES] = BMS_DUT_V2_CMD_DEFAULTS;\n"
                 "static int s_powered;          /* the board has had its power-on */\n"
                 "static int s_supplied;         /* the MCU has its supply */\n"
                 "static int s_start_due;        /* the MCU starts after a reset in this period */\n"
                 + ("static int s_inputs_before[SIL_INPUTS];   /* the levels the board drove in the last period */\n"
                    if n_in else "")
                 + ("static uint32_t s_time_ms;     /* the time of this period since the power-on of the board */\n"
                    if (can or serial) else "")
                 + ("static int s_frame_wait[SIL_FRAMES];      /* ms before a periodic frame of the board goes again */\n"
                    "static int s_frame_when[SIL_FRAMES];      /* the condition of each CAN line in this period */\n"
                    "static uint8_t s_frame_data[SIL_FRAMES][SIM_CAN_DATA_BYTES];   /* its bytes in this period */\n"
                    if frame_fns else ""))
    lines.append("".join(f"static int {m};\n" for m in w.memories) + "\n")
    lines.append("static int sil_command_on(uint32_t index)\n{\n"
                 "    float value = s_commands[index];\n"
                 "    if (value <= (BMS_DUT_V2_CMD_NONE * 0.5f)) {\n        value = k_command_defaults[index];\n    }\n"
                 "    return (value >= SIL_COMMAND_ON_LEVEL) ? 1 : 0;\n}\n\n")
    lines.append("\n".join(w.functions) + "\n")
    if call:
        lines.append(f"static void sil_call_shutdown(void)\n{{\n    (void){call}();\n}}\n\n")
    if can:
        lines.append(_can_text(frame_fns))
    input_eval = "".join(f"    now[{k}] = {fn}();\n" for k, (_, _, fn) in enumerate(inputs))
    edge_eval = "".join(f"    {key} = {fn}();\n" for key, fn in edge_fns.items())
    if n_in:
        lines.append("/* the level of every input pin of this period */\n"
                     "static void sil_inputs(int now[SIL_INPUTS])\n{\n" + input_eval + "}\n\n")
    lines.append(
        "static void board_power_on(void)\n{\n"
        + ("    int now[SIL_INPUTS];\n    uint32_t k;\n\n" if n_in else "")
        + "    VGauge_SetSeriesCells(SIL_SERIES_CELLS);\n    VGauge_PowerOn();\n    GaugeSmbus_Reset();\n"
        "    GaugeSmbus_LogClear();\n    GaugeSmbus_TapClear();\n    SimMcu_PowerOn();\n"
        + ("    SimCan_PowerOn();\n" if can else "") + ("    SimSerial_PowerOn();\n" if serial else "")
        + ("    s_time_ms = 0U;\n" if (can or serial) else "")
        + f"    s_supplied = {1 if board.latched else 0};\n    s_start_due = {1 if board.latched else 0};\n"
        "    /* the memories of rise and fall start at the board of the defaults */\n"
        + ("    (void)sil_slot_wake();\n" if wake else "")
        + "    (void)sil_slot_power_off();\n    (void)sil_slot_charger();\n"
        + "".join(f"    (void){fn}();\n" for fn in edge_fns.values())
        + ("    (void)sil_slot_can_ack();\n    (void)sil_slot_can_power_off();\n" if can else "")
        + ("    sil_frames_evaluate();\n    sil_frames_restart();\n" if frame_fns else "")
        + ("    sil_inputs(now);\n    for (k = 0U; k < SIL_INPUTS; ++k) {\n        s_inputs_before[k] = now[k];\n    }\n"
           if n_in else "")
        + "    s_powered = 1;\n}\n\n")
    lines.append(
        "void bms_dut_reset_v2(void)\n{\n    uint32_t i;\n\n"
        "    for (i = 0U; i < BMS_DUT_V2_COMMAND_VALUES; ++i) {\n        s_commands[i] = k_command_defaults[i];\n    }\n"
        "    board_power_on();\n}\n\n"
        "void bms_dut_command_v2(const float commands[BMS_DUT_V2_COMMAND_VALUES])\n{\n    uint32_t i;\n\n"
        "    if (commands == NULL) {\n        return;\n    }\n"
        "    for (i = 0U; i < BMS_DUT_V2_COMMAND_VALUES; ++i) {\n        s_commands[i] = commands[i];\n    }\n}\n\n")
    lines.append(_step_text(wake=bool(wake), call=bool(call), edge_eval=edge_eval, edges=list(edge_fns),
                            inputs=n_in, can=can, serial=serial, frames=bool(frame_fns)))
    lines.append(
        "void bms_dut_telemetry_v2(float values[BMS_DUT_V2_TELEMETRY_VALUES])\n{\n    uint32_t i;\n\n"
        "    if (values == NULL) {\n        return;\n    }\n"
        "    for (i = 0U; i < BMS_DUT_V2_TELEMETRY_VALUES; ++i) {\n        values[i] = BMS_DUT_V2_TLM_NONE;\n    }\n"
        "    values[BMS_DUT_V2_TLM_SUPPLY_HOLD] = (s_supplied != 0) ? 1.0f : 0.0f;\n}\n")
    return {"path": ENTRY_NAME, "purpose": "the entry of the contract: the board of page 2 around the firmware, one "
                                           "control period per step", "content": "".join(lines)}


def _can_text(frame_fns: list) -> str:
    """The C of the CAN bus of the board: a reset of the MCU with its controllers, and the frames of its CAN lines."""
    out = ["/* a reset of the MCU: its pins, time and timers, and its CAN controllers */\n"
           "static void sil_mcu_reset(void)\n{\n    SimMcu_McuReset();\n    SimCan_McuReset();\n}\n\n"]
    if not frame_fns:
        return "".join(out)
    evaluate, deliver = [], []
    for k, (f, when, data) in enumerate(frame_fns):
        evaluate.append(f"    s_frame_when[{k}] = {when}();\n")
        for j in range(8):
            value = data[j] if j < len(data) else 0
            evaluate.append(f"    s_frame_data[{k}][{j}] = (uint8_t)"
                            + (f"{int(value)}U;\n" if isinstance(value, int) else f"{value}();\n"))
        ident = f"0x{f['id']:08X}UL" if f["extended"] else f"0x{f['id']:03X}UL"
        send = f"sil_frame_send({f['controller']}U, {ident}, {1 if f['extended'] else 0}, {len(data)}U, s_frame_data[{k}]);"
        deliver.append(f"    /* {f['text']} */\n")
        if f["period_ms"] is not None:
            deliver.append(f"    if (s_frame_wait[{k}] > 0) {{\n        s_frame_wait[{k}] -= (int)SIL_PERIOD_MS;\n    }}\n"
                           f"    if ((s_frame_when[{k}] != 0) && (s_frame_wait[{k}] <= 0)) {{\n        {send}\n"
                           f"        s_frame_wait[{k}] = {int(f['period_ms'])};\n    }}\n")
        else:
            deliver.append(f"    if (s_frame_when[{k}] != 0) {{\n        {send}\n    }}\n")
    out.append("/* the conditions and the bytes of the CAN lines of the board, once per period */\n"
               "static void sil_frames_evaluate(void)\n{\n" + "".join(evaluate) + "}\n\n")
    out.append("/* a periodic frame of the board goes in the first period its condition holds after a start of the MCU */\n"
               "static void sil_frames_restart(void)\n{\n    uint32_t k;\n\n"
               "    for (k = 0U; k < SIL_FRAMES; ++k) {\n        s_frame_wait[k] = 0;\n    }\n}\n\n")
    out.append("static void sil_frame_send(uint32_t controller, uint32_t id, int extended, uint32_t dlc,\n"
               "                           const uint8_t data[SIM_CAN_DATA_BYTES])\n{\n"
               "    SimCanFrame frame;\n    uint32_t i;\n\n"
               "    frame.id = id;\n    frame.extended = extended;\n    frame.remote = 0;\n    frame.dlc = dlc;\n"
               "    frame.filter = SIM_CAN_NO_FILTER;\n"
               "    for (i = 0U; i < SIM_CAN_DATA_BYTES; ++i) {\n"
               "        frame.data[i] = (uint8_t)((i < dlc) ? data[i] : 0U);\n    }\n"
               "    (void)SimCan_Deliver(controller, &frame);\n}\n\n")
    out.append("/* the frames of the board that are due in this period go to the controllers */\n"
               "static void sil_frames_deliver(void)\n{\n" + "".join(deliver) + "}\n\n")
    return "".join(out)


def _header_comment(board: Board, cells: int, volts: float, period_ms: int) -> str:
    rows = [f"MCU supply: {'latched (MCU_Wake turns it on, MCU_Power_off off at the end of a period)' if board.latched else 'a level (NOT MCU_Power_off in every period)'}",
            f"cells in series: {int(cells)}; charger at the pack terminal: {volts:g} V while CHARGER holds",
            f"control period: {int(period_ms)} ms"]
    logic = [ln.split("#", 1)[0].rstrip() for ln in board.text.splitlines() if ln.split("#", 1)[0].strip()]
    out = ["/*", " * Entry of the contract for this firmware, written by the platform (bms_core/adapter_board.py) from",
           " * the board logic of page 2. One call of bms_dut_step_v2 is one control period of the board.", " *"]
    out += [f" *   {r}" for r in rows]
    out += [" *", " * The board logic as it was given:"] + [f" *   {ln}" for ln in logic] + (
        [" *   (none: every slot has its default)"] if not logic else [])
    out += [" *", " * FET permissions = the FET pins of the virtual gauge. Fault mask = the SafetyStatus the firmware",
            " * last read over the bus while the MCU runs, the trip states of the gauge while it does not. This file",
            " * compares no measured value with a threshold, counts no delay and decides no FET state.", " */", ""]
    return "\n".join(out) + "\n"


def _step_text(*, wake: bool, call: bool, edge_eval: str, edges: list, inputs: int, can: bool = False,
               serial: bool = False, frames: bool = False) -> str:
    reset = "sil_mcu_reset()" if can else "SimMcu_McuReset()"
    decl_edges = "".join(f"    int {k} = 0;\n" for k in edges)
    clock = ("    /* the time of the logs of the CAN controllers and the serial ports */\n"
             + ("    SimCan_SetTimeMs(s_time_ms);\n" if can else "") + ("    SimSerial_SetTimeMs(s_time_ms);\n" if serial else "")
             + "    s_time_ms += SIL_PERIOD_MS;\n" if (can or serial) else "")
    evaluate = ("can_ack = sil_slot_can_ack();\n", "can_off = sil_slot_can_power_off();\n") + (
        ("sil_frames_evaluate();\n",) if frames else ())
    bus = ("        /* the CAN lines as the board is now (after the start-up, the pins and the command calls) */\n"
           + "".join(f"        {s}" for s in evaluate)
           + "        if (SimMcu_Halted() == 0) {\n"
           "            /* the CAN bus: the frames of the firmware go out (if a node acknowledges), the frames of the\n"
           "               board come in, then the events of the controllers call the firmware back */\n"
           "            for (c = 0U; c < SIM_CAN_CONTROLLERS; ++c) {\n"
           "                SimCan_BusTick(c, ((can_ack != 0) && (can_off == 0)) ? 1 : 0);\n            }\n"
           + ("            if (can_off == 0) {\n                sil_frames_deliver();\n            }\n" if frames else "")
           + "            (void)SimMcu_Run(SilSdk_CanEvents);\n        }\n" if can else "")
    unsupplied = (" else {\n        /* no supply: the CAN lines keep their rise and fall */\n"
                  + "".join(f"        {s}" for s in evaluate) + "    }" if can else "")
    level_before = "(woke != 0) ? now[i] : s_inputs_before[i]" if wake else "s_inputs_before[i]"
    pre_drive = ("            /* the start-up sees the inputs of the last period (of this one after a wake) */\n"
                 "            for (i = 0U; i < SIL_INPUTS; ++i) {\n"
                 f"                SimMcu_PinDrive(k_input_pins[i][0], k_input_pins[i][1], {level_before});\n"
                 "            }\n" if inputs else "")
    drive = ("        for (i = 0U; i < SIL_INPUTS; ++i) {\n"
             "            SimMcu_PinDrive(k_input_pins[i][0], k_input_pins[i][1], now[i]);\n        }\n" if inputs else "")
    keep = ("    for (i = 0U; i < SIL_INPUTS; ++i) {\n        s_inputs_before[i] = now[i];\n    }\n" if inputs else "")
    out = [
        "int bms_dut_step_v2(float max_group_voltage_v,\n                    float min_group_voltage_v,\n"
        "                    float pack_current_a,\n                    float temperature_c,\n"
        "                    const float thresholds[BMS_DUT_V2_THRESHOLDS],\n"
        "                    const uint32_t delays[BMS_DUT_V2_THRESHOLDS],\n"
        "                    const uint32_t count_in[BMS_DUT_V2_CHANNELS],\n"
        "                    const int32_t tripped_in[BMS_DUT_V2_CHANNELS],\n"
        "                    uint32_t count_out[BMS_DUT_V2_CHANNELS],\n"
        "                    int32_t tripped_out[BMS_DUT_V2_CHANNELS],\n"
        "                    int32_t *charge_enable_out,\n                    int32_t *discharge_enable_out,\n"
        "                    uint32_t *fault_mask_out)\n{\n"
        "    VGaugeSettings settings;\n    VGaugePackValues pack;\n    VGaugeProtectionState state_in;\n"
        "    VGaugeProtectionState state_out;\n" + ("    int now[SIL_INPUTS];\n" if inputs else "")
        + "    uint32_t status = 0UL;\n"
        "    uint32_t mask = 0UL;\n    uint32_t i;\n    int tap = GAUGE_SMBUS_TAP_NONE;\n    int charger;\n"
        + ("    int woke = 0;\n" if inputs and wake else "")
        + "    int runs = 0;\n    int off;\n" + ("    int wake_now;\n" if wake else "")
        + ("    int can_ack;\n    int can_off;\n    uint32_t c;\n" if can else "") + decl_edges + "\n"
        "    if (thresholds == NULL || delays == NULL || count_in == NULL || tripped_in == NULL || count_out == NULL ||\n"
        "        tripped_out == NULL || charge_enable_out == NULL || discharge_enable_out == NULL ||\n"
        "        fault_mask_out == NULL) {\n        return -1;\n    }\n"
        "    if (s_powered == 0) {\n        board_power_on();\n    }\n" + clock +
        "    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {\n"
        "        settings.protection[i].trip = thresholds[2U * i];\n"
        "        settings.protection[i].recovery = thresholds[2U * i + 1U];\n"
        "        settings.protection[i].trip_ticks = delays[2U * i];\n"
        "        settings.protection[i].recovery_ticks = delays[2U * i + 1U];\n"
        "        state_in.count[i] = count_in[i];\n        state_in.tripped[i] = tripped_in[i];\n"
        "        state_out.count[i] = 0U;\n        state_out.tripped[i] = 1;\n    }\n"
        "    pack.max_cell_voltage_v = max_group_voltage_v;\n    pack.min_cell_voltage_v = min_group_voltage_v;\n"
        "    pack.current_a = pack_current_a;\n    pack.temperature_c = temperature_c;\n\n"
        "    /* 1. the commands of this period, and the charger */\n"
        "    charger = sil_slot_charger();\n" + edge_eval
        + ("    wake_now = sil_slot_wake();\n" if wake else "")
        + "    VGauge_SetBusVoltage((charger != 0) ? SIL_CHARGER_VOLTAGE_V : 0.0f);\n"]
    if wake:
        out.append("    /* 2. a latched supply: the wake, or a restart */\n"
                   "    if (s_supplied == 0) {\n        if (wake_now != 0) {\n            s_supplied = 1;\n"
                   "            s_start_due = 1;\n" + ("            woke = 1;\n" if inputs else "") + "        }\n"
                   + ("    } else if (fault_reset != 0) {\n        s_start_due = 1;\n" if "fault_reset" in edges else "")
                   + "    }\n")
    out.append("    /* 3. the gauge */\n    VGauge_Step(&settings, &pack, &state_in, &state_out, SIL_PERIOD_MS);\n")
    if not wake:
        out.append("    /* 4. a supply that is a level */\n    off = sil_slot_power_off();\n"
                   "    if ((off == 0) && (s_supplied == 0)) {\n        s_start_due = 1;\n    }\n"
                   f"    if ((off != 0) && (s_supplied != 0)) {{\n        {reset};\n    }}\n"
                   "    s_supplied = (off == 0) ? 1 : 0;\n"
                   + ("    if ((s_supplied != 0) && (fault_reset != 0)) {\n        s_start_due = 1;\n    }\n"
                      if "fault_reset" in edges else ""))
    out.append(
        "    /* 5. the MCU: its start-up after a reset, or its time moved on; then one pass of its loop */\n"
        + ("    sil_inputs(now);\n" if inputs else "")
        + "    if (s_supplied != 0) {\n        if (s_start_due != 0) {\n            s_start_due = 0;\n"
        f"            {reset};\n            SilFw_ResetStatics();\n            SilSdk_Start();\n"
        "            GaugeSmbus_TapClear();\n" + ("            sil_frames_restart();\n" if frames else "") + pre_drive
        + "            (void)SimMcu_Run(SilFw_Start);\n        } else {\n"
        "            SimMcu_Advance(SIL_PERIOD_MS);\n        }\n" + drive
        + "        (void)SimMcu_DeliverPinEvents();\n"
        + ("        if ((shutdown != 0) && (SimMcu_Halted() == 0)) {\n            (void)SimMcu_Run(sil_call_shutdown);\n        }\n"
           if call else "")
        + bus
        + "        (void)SimMcu_Run(SilFw_LoopOnce);\n        runs = (SimMcu_Halted() == 0) ? 1 : 0;\n    }"
        + unsupplied + "\n"
        + keep + "\n"
        "    /* 6. the outputs */\n"
        "    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {\n        count_out[i] = state_out.count[i];\n"
        "        tripped_out[i] = state_out.tripped[i];\n    }\n"
        "    *charge_enable_out = VGauge_ChargeFetOn();\n    *discharge_enable_out = VGauge_DischargeFetOn();\n"
        "    if (runs != 0) {\n        tap = GaugeSmbus_TapSafetyStatus(&status);\n    }\n")
    if wake:
        out.append("    /* 7. a latched supply is lost at the end of the period */\n    off = sil_slot_power_off();\n"
                   f"    if ((s_supplied != 0) && (off != 0)) {{\n        s_supplied = 0;\n        {reset};\n    }}\n")
    out.append(
        "    if (tap == GAUGE_SMBUS_TAP_REFUSED) {\n"
        "        *fault_mask_out = BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID;\n        return -1;\n    }\n"
        "    if (tap == GAUGE_SMBUS_TAP_READ) {\n        for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {\n"
        "            if ((status & k_safety_bits[i]) != 0UL) {\n                mask |= k_faults[i];\n            }\n        }\n"
        "        *fault_mask_out = mask;\n        return 0;\n    }\n"
        "    if (VGauge_HasValidData() == 0) {\n"
        "        *fault_mask_out = BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID;\n        return -1;\n    }\n"
        "    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {\n        if (state_out.tripped[i] != 0) {\n"
        "            mask |= k_faults[i];\n        }\n    }\n    *fault_mask_out = mask;\n    return 0;\n}\n\n")
    return "".join(out)
