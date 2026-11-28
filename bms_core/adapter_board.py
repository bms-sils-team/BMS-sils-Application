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
* Values in the frames, and the frames of the firmware (2026-11-28, the frame table of page 2)::

      CAN.RX 0x100 every 100 ms := 0, 0, 0, 0, 0
      CAN.RX 0x100 bytes 0-1 little signed := Pack.Current_A * 1000
      CAN.RX 0x100 byte 2 := Pack.Temperature_C + 40
      CAN.RX 0x100 byte 3 bits 0-3 := counter
      CAN.RX 0x100 byte 4 := crc8 0x1D init 0xFF xor 0xFF
      DSG_SWITCH := CAN.TX 0x200 byte 0 bit 1
      MCU_Power_off := CAN.TX 0x201 byte 0 = 0xA5

  A ``CAN.RX`` line with ``byte`` or ``bytes`` after the identifier is a field of the frame that the line with
  ``every`` or ``on`` sends (that line gives 0 in the bytes of the field). A field is ``byte n``, ``bytes n-m little``
  or ``big`` (2 to 4 bytes; little: byte n is the least significant), ``byte n bit k`` or ``byte n bits k-l``, with
  ``signed`` for two's complement. Its value is a measured value of the pack in this period (``Pack.Current_A``,
  ``Pack.MaxCell_V``, ``Pack.MinCell_V``, ``Pack.Voltage_V``: the stack as the virtual gauge gives it,
  ``Pack.Temperature_C``) with at most one factor and one offset (``* k`` or ``/ k``, then ``+ c`` or ``- c``), rounded
  to the nearest integer and kept in the range of the field; a number; a condition (0 or 1); ``counter`` (one more in
  every frame the board sends of that line, from 0 at the power-on); or a checksum of the other bytes of the frame
  (``sum8``, ``xor8``, ``crc8 <polynomial> [init x] [xor y]``, most significant bit first). A frame is not sent in a
  period in which a value of it is not a finite number. A measured value never stands in a condition: the board
  translates values, it decides nothing with them.
  ``CAN.TX <id> [extended] byte n bit k`` (or ``byte n = v``, ``byte n bits k-l = v``) reads the last frame of that
  identifier the firmware sent on the bus (``CAN2.TX``: the second controller): 0 before the first, then held until
  the next; it stands in any condition. ``CHG_SWITCH`` and ``DSG_SWITCH`` are switches in series with the FETs of the
  virtual gauge (a contactor, a relay, a FET that another node or a pin drives): a FET permission is that of the gauge
  AND its switch (default 1, no switch). A switch can open a path, never close one the gauge opened.

The platform checks every name, turns the lines into C and writes the entry (:func:`entry_file`): no other C is
taken from the page. The entry runs one control period in the order of the plan of 2026-11-27: the commands; the
wake of a latched supply; the virtual gauge; a supply that is a level; the start-up of the MCU after a reset, or its
time moved on by one period; the input pins, the pin edges, the command calls and one pass of the firmware's loop;
the outputs; at the end, the loss of a latched supply. The FET permissions are the FET pins of the virtual gauge.
The fault mask is what the firmware itself last read of SafetyStatus over the bus (gauge_smbus' tap) while the MCU
runs, and the trip states of the gauge while it does not. Nothing of this compares a measurement with a threshold
or counts a delay.

The telemetry entry (2026-11-28) hands the platform the values the firmware has, which are the registers of the gauge
as it last read them over the bus (the same tap; TELEMETRY_SOURCES): the highest and the lowest cell voltage, the
current, the temperature and the state of charge. A register the firmware has not read since its start, or whose
last read was refused, has no value, and none has one while the MCU has no supply or stands in a halt. It uses no
name of the firmware, and a call changes nothing.
"""

from __future__ import annotations

import math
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
#: the measured values of the pack that a field of a CAN line carries (2026-11-28): name -> (index in the entry, what)
PACK_VALUES = {"Current_A": (0, "the pack current in A, + while charging"),
               "MaxCell_V": (1, "the highest cell (group) voltage in V"),
               "MinCell_V": (2, "the lowest cell (group) voltage in V"),
               "Voltage_V": (3, "the stack voltage in V as the virtual gauge gives it: cell 1 the highest, cell 2 the "
                                "lowest, the others their mean"),
               "Temperature_C": (4, "the temperature in degC")}
#: the switches in series with the FETs of the virtual gauge (2026-11-28), kept apart from SLOTS: a board without them
#: has none, and its FET permissions are those of the gauge
SWITCH_SLOTS = {"CHG_SWITCH": "the charge path", "DSG_SWITCH": "the discharge path"}
_NUMBER = r"(?:0[xX][0-9A-Fa-f]+|\d+)"
_CAN_FIELD_LINE = re.compile(r"CAN[1-4]?\.RX\s+\S+(?:\s+extended)?\s+bytes?\b", re.I)
_CAN_FIELD = re.compile(
    rf"^CAN(?P<ctl>[1-4])?\.RX\s+(?P<id>{_NUMBER})(?P<ext>\s+extended)?\s+"
    rf"(?:byte\s+(?P<byte>\d+)(?:\s+bit\s+(?P<bit>\d+)|\s+bits\s+(?P<lo>\d+)\s*-\s*(?P<hi>\d+))?"
    rf"|bytes\s+(?P<b0>\d+)\s*-\s*(?P<b1>\d+)(?:\s+(?P<order>little|big))?)(?P<signed>\s+signed)?$", re.I)
_CAN_FIELD_FORM = ("a field of a CAN line is CAN.RX <id> [extended] byte <n> [bit <k> | bits <k>-<l>] [signed] := "
                   "<value>, or CAN.RX <id> [extended] bytes <n>-<m> little|big [signed] := <value>")
_FIELD_VALUE = re.compile(
    r"^(?P<what>Pack\.\w+|[-+]?(?:0[xX][0-9A-Fa-f]+|\d+(?:\.\d+)?))"
    r"(?:\s*(?P<mop>[*/])\s*(?P<k>[-+]?\d+(?:\.\d+)?))?(?:\s*(?P<aop>[+-])\s*(?P<c>\d+(?:\.\d+)?))?$")
_CHECKSUM = re.compile(rf"^(?:(?P<simple>sum8|xor8)|crc8\s+(?P<poly>{_NUMBER})(?:\s+init\s+(?P<init>{_NUMBER}))?"
                       rf"(?:\s+xor\s+(?P<xor>{_NUMBER}))?)$", re.I)
_CAN_TX = re.compile(
    rf"\bCAN(?P<ctl>[1-4])?\.TX\s+(?P<id>{_NUMBER})(?P<ext>\s+extended)?\s+byte\s+(?P<byte>\d+)"
    rf"(?:\s+bit\s+(?P<bit>\d+)|\s+bits\s+(?P<lo>\d+)\s*-\s*(?P<hi>\d+))?(?:\s*=\s*(?P<eq>{_NUMBER})(?![\w.]))?", re.I)
_CAN_TX_ANY = re.compile(r"\bCAN[1-4]?\.TX\b", re.I)
_CAN_TX_FORM = ("a signal of a frame of the firmware is CAN.TX <id> [extended] byte <n> bit <k>, or CAN.TX <id> "
                "[extended] byte <n> [bits <k>-<l>] = <value>")
_TX_WORD = re.compile(r"__CANTX(\d+)__")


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
    #: the CAN lines (2026-11-28): [{"controller", "id", "extended", "period_ms", "when", "on", "data", "text",
    #: "fields"}]; "fields" are the field lines of the frame in their order (_can_field)
    frames: list = field(default_factory=list)
    can_ack: tuple = ("const", 1)
    can_power_off: tuple = ("const", 0)
    #: the signals of the frames of the firmware the lines read (2026-11-28): [{"frame", "byte", "first", "length",
    #: "equals", "text"}], and the frames they are in: [(controller, id, extended)]
    signals: list = field(default_factory=list)
    tx_frames: list = field(default_factory=list)
    #: the switches in series with the FETs of the gauge that the text gives (SWITCH_SLOTS): slot -> tree
    switches: dict = field(default_factory=dict)

    @property
    def uses_can(self) -> bool:
        return bool(self.frames) or bool(self.signals) or any(s in self.given for s in CAN_SLOTS)

    @property
    def value_fields(self) -> list:
        """[(frame index, field)] of the fields that carry a measured value, in the order of the entry's statistics."""
        return [(k, fd) for k, f in enumerate(self.frames) for fd in f.get("fields") or [] if fd["kind"] == "value"]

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


def _id_text(ident: int, extended: bool) -> str:
    return f"0x{ident:08X}" if extended else f"0x{ident:03X}"


def _identifier(m, line_no: int) -> tuple:
    ident, extended = int(m.group("id"), 0), bool(m.group("ext"))
    if ident > (0x1FFFFFFF if extended else 0x7FF):
        raise BoardError(f"line {line_no}: {m.group('id')} is no {'29-bit' if extended else '11-bit'} identifier"
                         + ("" if extended else "; write extended after a 29-bit one"))
    return ident, extended


def _bits_in_byte(m, line_no: int) -> tuple:
    """(first bit in the byte, length) of ``byte n``, ``byte n bit k`` or ``byte n bits k-l``."""
    if m.group("bit") is not None:
        bit = int(m.group("bit"))
        if bit > 7:
            raise BoardError(f"line {line_no}: a byte has the bits 0 to 7, not {bit}")
        return bit, 1
    if m.group("lo") is not None:
        lo, hi = int(m.group("lo")), int(m.group("hi"))
        if not lo <= hi <= 7:
            raise BoardError(f"line {line_no}: bits {lo}-{hi}: the bits of a byte are 0 to 7, the lower first")
        return lo, hi - lo + 1
    return 0, 8


def _tx_substitute(line: str, line_no: int, signals: list, tx_frames: list) -> str:
    """``line`` with every signal of a frame of the firmware (CAN.TX, module docstring) replaced by a word the
    resolver of the line knows; the signal goes to ``signals`` (once), its frame to ``tx_frames``."""
    def one(m) -> str:
        ident, extended = _identifier(m, line_no)
        byte = int(m.group("byte"))
        if byte > 7:
            raise BoardError(f"line {line_no}: a classic CAN frame has the bytes 0 to 7, not {byte}")
        first, length = _bits_in_byte(m, line_no)
        text = " ".join(m.group(0).split())
        equals = None if m.group("eq") is None else int(m.group("eq"), 0)
        if equals is None and length > 1:
            raise BoardError(f"line {line_no}: {text} gives a number: write = <value> after it, or read one bit")
        if equals is not None and equals > (1 << length) - 1:
            raise BoardError(f"line {line_no}: {text}: {length} bit(s) hold 0 to {(1 << length) - 1}")
        key = (int(m.group("ctl") or 1) - 1, ident, extended)
        if key not in tx_frames:
            tx_frames.append(key)
        spec = {"frame": tx_frames.index(key), "byte": byte, "first": first, "length": length,
                "equals": 1 if equals is None else equals}
        for k, s in enumerate(signals):
            if all(s[x] == spec[x] for x in spec):
                return f" __CANTX{k}__ "
        signals.append(dict(spec, text=text))
        return f" __CANTX{len(signals) - 1}__ "
    out = _CAN_TX.sub(one, line)
    if _CAN_TX_ANY.search(out):
        raise BoardError(f"line {line_no}: {_CAN_TX_FORM}")
    return out


def _round_half_away(x: float) -> int:
    return int(math.floor(x + 0.5)) if x >= 0 else -int(math.floor(-x + 0.5))


def _can_field(line: str, line_no: int, resolve, text: str) -> dict:
    """One field of a frame of a CAN line (module docstring) as {"controller", "id", "extended", "bytes", "first",
    "length", "big", "signed", "kind", "line", "text"} with, by kind: "value" ("value", "factor", "offset",
    "expression"), "const" ("raw"), "condition" ("tree"), "counter", "checksum" ("algo", "poly", "init", "xor")."""
    head, sep, body = line.partition(":=")
    m = _CAN_FIELD.match(" ".join(head.split())) if sep else None
    if m is None:
        raise BoardError(f"line {line_no}: {_CAN_FIELD_FORM}")
    ident, extended = _identifier(m, line_no)
    big = False
    if m.group("b0") is not None:
        b0, b1 = int(m.group("b0")), int(m.group("b1"))
        if not b0 < b1 <= 7 or b1 - b0 > 3:
            raise BoardError(f"line {line_no}: bytes {b0}-{b1}: a value of 2 to 4 bytes among the bytes 0 to 7, the "
                             "lower first")
        if m.group("order") is None:
            raise BoardError(f"line {line_no}: bytes {b0}-{b1} is little or big (little: byte {b0} is the least "
                             "significant)")
        big = m.group("order").lower() == "big"
        first, length, used = 8 * b0, 8 * (b1 - b0 + 1), list(range(b0, b1 + 1))
    else:
        byte = int(m.group("byte"))
        if byte > 7:
            raise BoardError(f"line {line_no}: a classic CAN frame has the bytes 0 to 7, not {byte}")
        bit, length = _bits_in_byte(m, line_no)
        first, used = 8 * byte + bit, [byte]
    signed = bool(m.group("signed"))
    value = " ".join(body.split())
    fd = {"controller": int(m.group("ctl") or 1) - 1, "id": ident, "extended": extended, "bytes": used, "first": first,
          "length": length, "big": big, "signed": signed, "line": line_no, "text": text}
    if value.lower() == "counter":
        if signed:
            raise BoardError(f"line {line_no}: a counter is not signed")
        return dict(fd, kind="counter")
    c = _CHECKSUM.match(value)
    if c:
        if m.group("b0") is not None or length != 8:
            raise BoardError(f"line {line_no}: a checksum is one whole byte (byte <n>)")
        if signed:
            raise BoardError(f"line {line_no}: a checksum is not signed")
        if c.group("simple"):
            return dict(fd, kind="checksum", algo=c.group("simple").lower(), poly=0, init=0, xor=0)
        poly, init, xor = (int(c.group(g) or "0", 0) for g in ("poly", "init", "xor"))
        if max(poly, init, xor) > 255:
            raise BoardError(f"line {line_no}: crc8 takes a polynomial, an init and a xor of one byte each")
        return dict(fd, kind="checksum", algo="crc8", poly=poly, init=init, xor=xor)
    v = _FIELD_VALUE.match(value)
    if v:
        factor = 1.0
        if v.group("mop"):
            k = float(v.group("k"))
            if k == 0:
                raise BoardError(f"line {line_no}: a factor of 0 gives the field no value (and nothing is divided by 0)")
            factor = 1.0 / k if v.group("mop") == "/" else k
        offset = 0.0 if not v.group("aop") else float(v.group("c")) * (1.0 if v.group("aop") == "+" else -1.0)
        what = v.group("what")
        if what.startswith("Pack."):
            if what[5:] not in PACK_VALUES:
                raise BoardError(f"line {line_no}: {what} is no measured value of the pack "
                                 f"({', '.join('Pack.' + n for n in PACK_VALUES)})")
            return dict(fd, kind="value", value=what[5:], factor=factor, offset=offset, expression=value)
        number = float(int(what, 0)) if re.fullmatch(r"[-+]?0[xX][0-9A-Fa-f]+", what) else float(what)
        raw = _round_half_away(number * factor + offset)
        low, high = (-(1 << (length - 1)), (1 << (length - 1)) - 1) if signed else (0, (1 << length) - 1)
        if not low <= raw <= high:
            raise BoardError(f"line {line_no}: {value} gives {raw}, which {length} {'signed ' if signed else ''}bit(s) "
                             f"do not hold ({low} to {high})")
        return dict(fd, kind="const", raw=raw)
    if "Pack." in value:
        raise BoardError(f"line {line_no}: the value of a field is Pack.<value> with at most one factor and one offset "
                         f"(for example Pack.Current_A * 1000), not {value!r}; a measured value never stands in a "
                         "condition")
    if re.search(r"[<>]", value):
        raise BoardError(f"line {line_no}: a field gives a value; it compares nothing")
    if signed:
        raise BoardError(f"line {line_no}: a condition gives 0 or 1, never a signed value")
    return dict(fd, kind="condition", tree=_condition(value, line_no, resolve))


def _attach_fields(frames: list, fields: list) -> None:
    """Every field to the frame of its CAN line (module docstring): BoardError for a field without its frame, beyond
    its bytes, on a byte the line itself gives, on bits another field gives, or a second counter or checksum."""
    for f in frames:
        f["fields"] = []
    for fd in fields:
        key = (fd["controller"], fd["id"], fd["extended"])
        name = _id_text(fd["id"], fd["extended"])
        owners = [f for f in frames if (f["controller"], f["id"], f["extended"]) == key]
        if not owners:
            raise BoardError(f"line {fd['line']}: no CAN.RX line sends the frame {name} of this field: write one with "
                             "every or on, with 0 in the bytes of its fields")
        if len(owners) > 1:
            raise BoardError(f"line {fd['line']}: {len(owners)} CAN.RX lines send the frame {name}; the fields of a "
                             "frame belong to one of them")
        frame = owners[0]
        if max(fd["bytes"]) >= len(frame["data"]):
            raise BoardError(f"line {fd['line']}: byte {max(fd['bytes'])} is beyond the {len(frame['data'])} byte(s) of "
                             f"the frame {name}")
        for b in fd["bytes"]:
            if frame["data"][b] != 0:
                raise BoardError(f"line {fd['line']}: byte {b} of the frame {name} is given by its CAN.RX line; write 0 "
                                 "there to give it with fields")
        taken = {bit for other in frame["fields"] for bit in range(other["first"], other["first"] + other["length"])}
        clash = sorted(taken & set(range(fd["first"], fd["first"] + fd["length"])))
        if clash:
            raise BoardError(f"line {fd['line']}: bit {clash[0] % 8} of byte {clash[0] // 8} of the frame {name} is given "
                             "twice")
        for kind in ("counter", "checksum"):
            if fd["kind"] == kind and any(o["kind"] == kind for o in frame["fields"]):
                raise BoardError(f"line {fd['line']}: the frame {name} has one {kind}")
        frame["fields"].append(fd)


def _can_rx(line: str, line_no: int, resolve, period_ms: int, text: Optional[str] = None) -> dict:
    """One CAN.RX line (module docstring) as {"controller", "id", "extended", "period_ms", "when", "on", "data",
    "text"}: the bytes are numbers or condition trees. ``text`` is the line as it was given (before its CAN.TX
    signals were named for the parser)."""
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
            "when": when, "on": on, "data": data, "text": text or line, "fields": []}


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
    fields: list = []
    can_slots: dict = {}
    switches: dict = {}
    signals: list = []
    tx_frames: list = []

    def resolve(word: str, line_no: int):
        if word in names:
            return names[word]
        tx = _TX_WORD.fullmatch(word)
        if tx and int(tx.group(1)) < len(signals):
            k = int(tx.group(1))
            return ("tx", k, signals[k]["text"])
        head, _, rest = word.partition(".")
        if head == "Pack" and rest:
            raise BoardError(f"line {line_no}: Pack.{rest} is a measured value of the pack: it goes into a field of a "
                             "CAN.RX line, never into a condition (the board compares no measured value)")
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
        given_text = line
        if re.match(r"CAN[1-4]?\.TX\b", line, re.I):
            raise BoardError(f"line {line_no}: CAN.TX is a frame the firmware sends: the board reads it and sets nothing "
                             "in it")
        if _CAN_TX_ANY.search(line):
            line = _tx_substitute(line, line_no, signals, tx_frames)
        if _CAN_FIELD_LINE.match(line):
            fields.append(_can_field(line, line_no, resolve, given_text))
            continue
        if _CAN_RX_LINE.match(line):
            frames.append(_can_rx(line, line_no, resolve, int(period_ms), text=given_text))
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
            elif target in SWITCH_SLOTS:
                switches[target] = tree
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
    _attach_fields(frames, fields)
    for slot, default in DEFAULTS.items():
        if slot not in slots:
            slots[slot] = default if default in (None, "none") else _Parser(_tokens(default, 0), 0, resolve).expr()
    return Board(slots=slots, inputs=inputs, names=names, text=str(text or ""), given=given, frames=frames,
                 can_ack=can_slots.get("CAN_ACK", ("const", 1)),
                 can_power_off=can_slots.get("CAN_Power_off", ("const", 0)),
                 signals=signals, tx_frames=tx_frames, switches={s: switches[s] for s in SWITCH_SLOTS if s in switches})


def field_where_problem(where: str) -> Optional[str]:
    """None when ``where`` is the place of a field in a frame as a CAN.RX line writes it ("byte 2", "bytes 0-1
    little signed", "byte 3 bits 0-3"), else why not (the frame table of page 2)."""
    m = _CAN_FIELD.match(" ".join(f"CAN.RX 0x100 {where}".split()))
    if m is None:
        return f"{where!r} is no place of a field (byte <n> [bit <k> | bits <k>-<l>] [signed], or bytes <n>-<m> little|big [signed])"
    try:
        if m.group("b0") is not None:
            b0, b1 = int(m.group("b0")), int(m.group("b1"))
            if not b0 < b1 <= 7 or b1 - b0 > 3 or m.group("order") is None:
                return f"{where!r}: 2 to 4 bytes among the bytes 0 to 7, the lower first, little or big"
        elif int(m.group("byte")) > 7:
            return f"{where!r}: a classic CAN frame has the bytes 0 to 7"
        else:
            _bits_in_byte(m, 0)
    except BoardError as e:
        return f"{where!r}: {str(e).split(': ', 1)[-1]}"
    return None


def signal_where_problem(where: str, equals: int) -> Optional[str]:
    """None when ``where`` (``byte n``, ``byte n bit k``, ``byte n bits k-l``) with ``= equals`` is a signal of a frame
    of the firmware as CAN.TX reads it, else why not (the frame table of page 2)."""
    m = _CAN_TX.fullmatch(" ".join(f"CAN.TX 0x200 {where} = {int(equals)}".split()))
    if m is None:
        return f"{where!r} is no place of a signal (byte <n>, byte <n> bit <k> or byte <n> bits <k>-<l>)"
    try:
        _tx_substitute(m.group(0), 0, [], [])
    except BoardError as e:
        return f"{where!r} = {equals}: {str(e).split(': ', 1)[-1]}"
    return None


def probe_layout(board: Board) -> dict:
    """What the probe of a draft reads of the lines of the frame table (the SilBoard_ functions of the entry): the
    fields of measured values, the frames with such fields, the signals of the frames of the firmware and the
    switches; {} for a board without them."""
    out: dict = {}
    if board.value_fields:
        out["fields"] = [{"line": fd["text"].strip(), "controller": fd["controller"], "id": _id_text(fd["id"], fd["extended"]),
                          "value": fd["value"], "factor": fd["factor"], "offset": fd["offset"], "length": fd["length"],
                          "signed": fd["signed"]} for _, fd in board.value_fields]
        frames = sorted({k for k, _ in board.value_fields})
        out["value_frames"] = [{"index": k, "controller": board.frames[k]["controller"],
                                "id": _id_text(board.frames[k]["id"], board.frames[k]["extended"])} for k in frames]
    if board.signals:
        out["signals"] = [{"signal": s["text"], "frame": s["frame"], "controller": board.tx_frames[s["frame"]][0],
                           "id": _id_text(board.tx_frames[s["frame"]][1], board.tx_frames[s["frame"]][2])}
                          for s in board.signals]
    if board.switches:
        out["switches"] = [{"slot": slot, "which": list(SWITCH_SLOTS).index(slot), "path": SWITCH_SLOTS[slot],
                            "line": f"{slot} := {_text_of(tree)}"} for slot, tree in board.switches.items()]
    return out


def probe_exports(layout: Mapping) -> list:
    """The functions of the entry that the probe build exports for ``layout`` (probe_layout)."""
    return ((["SilBoard_FieldStats", "SilBoard_FrameHeld"] if layout.get("fields") else [])
            + (["SilBoard_SignalStats", "SilBoard_FrameSeen"] if layout.get("signals") else [])
            + (["SilBoard_SwitchClosed"] if layout.get("switches") else []))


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
        if kind == "tx":
            return f"sil_tx_{int(tree[1])}()"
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
    if kind == "tx":
        return str(tree[2])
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
            field_fns = [(fd, w.slot_function(f"sil_frame_{k}_field_{j}", fd["tree"], fd["text"])
                          if fd["kind"] == "condition" else None) for j, fd in enumerate(f.get("fields") or [])]
            frame_fns.append((f, when, data, field_fns))
    # the frame table of page 2 (2026-11-28): none of this is written for a board without its lines
    switch_fns = {slot: w.slot_function(f"sil_slot_{slot.lower()}", tree, f"{slot} := {_text_of(tree)}")
                  for slot, tree in board.switches.items()}
    value_index = {(k, j): v for v, (k, j) in enumerate(
        (k, j) for k, f in enumerate(board.frames) for j, fd in enumerate(f.get("fields") or []) if fd["kind"] == "value")}
    signals = list(board.signals) if can else []
    n_in = len(inputs)
    lines = []
    lines.append(_header_comment(board, series_cells, volts, period_ms))
    lines.append(("#include <float.h>\n" if value_index else "")
                 + '#include <stddef.h>\n#include <stdint.h>\n\n#include "bms_dut_v2.h"\n#include "bms_dut_v2_reset.h"\n'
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
    lines.append(_table_text(board, frame_fns, value_index, signals, list(switch_fns), int(series_cells)))
    lines.append("\n".join(w.functions) + "\n")
    if call:
        lines.append(f"static void sil_call_shutdown(void)\n{{\n    (void){call}();\n}}\n\n")
    if can:
        lines.append(_can_text(frame_fns, value_index))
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
        + "".join(f"    (void){fn}();\n" for fn in switch_fns.values())
        + ("    sil_board_clear();\n" if _table_parts(board, value_index, signals, switch_fns)["clear"] else "")
        + "    s_powered = 1;\n}\n\n")
    lines.append(
        "void bms_dut_reset_v2(void)\n{\n    uint32_t i;\n\n"
        "    for (i = 0U; i < BMS_DUT_V2_COMMAND_VALUES; ++i) {\n        s_commands[i] = k_command_defaults[i];\n    }\n"
        "    board_power_on();\n}\n\n"
        "void bms_dut_command_v2(const float commands[BMS_DUT_V2_COMMAND_VALUES])\n{\n    uint32_t i;\n\n"
        "    if (commands == NULL) {\n        return;\n    }\n"
        "    for (i = 0U; i < BMS_DUT_V2_COMMAND_VALUES; ++i) {\n        s_commands[i] = commands[i];\n    }\n}\n\n")
    lines.append(_step_text(wake=bool(wake), call=bool(call), edge_eval=edge_eval, edges=list(edge_fns),
                            inputs=n_in, can=can, serial=serial, frames=bool(frame_fns), values=bool(value_index),
                            signals=bool(signals), switches=list(switch_fns)))
    lines.append(_probe_access_text(_table_parts(board, value_index, signals, switch_fns)))
    lines.append(_SIL_TELEMETRY)
    return {"path": ENTRY_NAME, "purpose": "the entry of the contract: the board of page 2 around the firmware, one "
                                           "control period per step", "content": "".join(lines)}


#: The telemetry entry of every entry file (2026-11-28; until then it gave the supply of the MCU only). What the
#: firmware has is what it last read from the gauge over the bus, and the tap of the bus part holds those reads
#: (dut/parts/gauge_smbus). TELEMETRY_SOURCES names them for the mapping, the probes and the pages.
_SIL_TELEMETRY = """\
/* The telemetry of the contract: the values the firmware has. It has what it last read from the gauge over the bus,
   and the tap of the bus part holds those reads (gauge_smbus.h). A register the firmware has not read since its
   start has no value, and neither has one whose last read the gauge did not acknowledge; none has a value while the
   MCU has no supply or stands in a halt. The registers are those of the gauge (virtual_gauge.h): DAStatus1 begins
   with the cell voltages in mV, two bytes each, low byte first; the sixth word of DAStatus2 is the cell temperature
   in 0.1 K, as Temperature; Current is a signed word in mA; RelativeStateOfCharge a word in percent. The status word
   and the spare value are the firmware's own and are not filled. This reads the tap only: the firmware and the bus
   are as they are with or without a call. */
#define SIL_TLM_CELL_BYTES      (2U * SIL_SERIES_CELLS)
#define SIL_TLM_CELL_TEMP_AT    10U

static uint16_t sil_tlm_word(const uint8_t *data, uint32_t at)
{
    return (uint16_t)((uint16_t)data[at] | (uint16_t)((uint16_t)data[at + 1U] << 8));
}

void bms_dut_telemetry_v2(float values[BMS_DUT_V2_TELEMETRY_VALUES])
{
    uint8_t block[GAUGE_SMBUS_TAP_BLOCK_BYTES];
    uint32_t length = 0U;
    uint32_t asked_word = 0U;
    uint32_t asked_block = 0U;
    uint32_t i;
    uint16_t word = 0U;
    uint16_t cell;
    uint16_t highest;
    uint16_t lowest;
    int state;
    int state_block;

    if (values == NULL) {
        return;
    }
    for (i = 0U; i < BMS_DUT_V2_TELEMETRY_VALUES; ++i) {
        values[i] = BMS_DUT_V2_TLM_NONE;
    }
    values[BMS_DUT_V2_TLM_SUPPLY_HOLD] = (s_supplied != 0) ? 1.0f : 0.0f;
    if ((s_supplied == 0) || (SimMcu_Halted() != 0)) {
        return;     /* no MCU that holds a value */
    }
    /* the highest and the lowest cell voltage: the cells of the pack in DAStatus1 */
    state = GaugeSmbus_TapBlock((uint8_t)GAUGE_SMBUS_DA_STATUS_1, block, GAUGE_SMBUS_TAP_BLOCK_BYTES, &length, NULL);
    if ((state == GAUGE_SMBUS_TAP_READ) && (length >= SIL_TLM_CELL_BYTES)) {
        highest = sil_tlm_word(block, 0U);
        lowest = highest;
        for (i = 1U; i < SIL_SERIES_CELLS; ++i) {
            cell = sil_tlm_word(block, 2U * i);
            if (cell > highest) {
                highest = cell;
            }
            if (cell < lowest) {
                lowest = cell;
            }
        }
        values[BMS_DUT_V2_TLM_MAX_VOLTAGE_V] = (float)highest / 1000.0f;
        values[BMS_DUT_V2_TLM_MIN_VOLTAGE_V] = (float)lowest / 1000.0f;
    }
    /* the pack current: Current */
    if (GaugeSmbus_TapWord((uint8_t)GAUGE_SMBUS_CURRENT, &word, NULL) == GAUGE_SMBUS_TAP_READ) {
        values[BMS_DUT_V2_TLM_CURRENT_A] = (float)(int16_t)word / 1000.0f;
    }
    /* the temperature: Temperature, or the cell temperature of DAStatus2, whichever the firmware asked for last */
    state = GaugeSmbus_TapWord((uint8_t)GAUGE_SMBUS_TEMPERATURE, &word, &asked_word);
    state_block = GaugeSmbus_TapBlock((uint8_t)GAUGE_SMBUS_DA_STATUS_2, block, GAUGE_SMBUS_TAP_BLOCK_BYTES, &length,
                                      &asked_block);
    if ((state_block != GAUGE_SMBUS_TAP_NONE) && ((state == GAUGE_SMBUS_TAP_NONE) || (asked_block > asked_word))) {
        state = GAUGE_SMBUS_TAP_REFUSED;
        if ((state_block == GAUGE_SMBUS_TAP_READ) && (length >= (SIL_TLM_CELL_TEMP_AT + 2U))) {
            word = sil_tlm_word(block, SIL_TLM_CELL_TEMP_AT);
            state = GAUGE_SMBUS_TAP_READ;
        }
    }
    if (state == GAUGE_SMBUS_TAP_READ) {
        values[BMS_DUT_V2_TLM_TEMPERATURE_C] = ((float)word - 2731.5f) / 10.0f;
    }
    /* the state of charge: RelativeStateOfCharge */
    if (GaugeSmbus_TapWord((uint8_t)GAUGE_SMBUS_RELATIVE_SOC, &word, NULL) == GAUGE_SMBUS_TAP_READ) {
        values[BMS_DUT_V2_TLM_SOC_PCT] = (float)word;
    }
}
"""

#: where each value of the telemetry comes from, in the order of the contract (bms_dut_v2_telemetry.h): (name of the
#: value, unit, the registers of the gauge the firmware reads for it as (command, subcommand of 0x44 or None, name),
#: what is taken of them). A value without a register is not filled by the entry.
TELEMETRY_SOURCES = (
    ("max_group_voltage_v", "V", ((0x71, 0x0071, "DAStatus1"),), "the highest cell voltage of the cells of the pack"),
    ("min_group_voltage_v", "V", ((0x71, 0x0071, "DAStatus1"),), "the lowest cell voltage of the cells of the pack"),
    ("pack_current_a", "A", ((0x0A, None, "Current"),), "the signed word, + charge"),
    ("temperature_c", "degC", ((0x08, None, "Temperature"), (0x72, 0x0072, "DAStatus2")),
     "the word, or the cell temperature of the block, whichever was asked for last"),
    ("soc_pct", "%", ((0x0D, None, "RelativeStateOfCharge"),), "the word"),
    ("status", "", (), "the firmware's own: not filled"),
    ("supply_hold", "", (), "the supply of the MCU on the board"),
    ("spare", "", (), "the firmware's own: not filled"),
)

_SIL_FINITE = """\
/* 1 for a finite number (neither NaN nor infinite) */
static int sil_finite(float x)
{
    float d = x - x;

    return (d == 0.0f) ? 1 : 0;
}

"""
_SIL_ROUND_IN = """\
/* a value rounded to the nearest integer (halves away from 0) and kept in the range of a field of `length` bits
   (two's complement when signed); *clamped becomes 1 when it was out of that range */
static int64_t sil_round_in(double x, uint32_t length, int is_signed, int *clamped)
{
    double high = (is_signed != 0) ? (double)((1LL << (length - 1U)) - 1LL) : (double)((1LL << length) - 1LL);
    double low = (is_signed != 0) ? -(double)(1LL << (length - 1U)) : 0.0;

    if (x >= high + 0.5) {
        *clamped = 1;
        return (int64_t)high;
    }
    if (x <= low - 0.5) {
        *clamped = 1;
        return (int64_t)low;
    }
    return (x >= 0.0) ? (int64_t)(x + 0.5) : -(int64_t)(0.5 - x);
}

/* what the frames that went carried in a field of a measured value (for the probe of page 2) */
static void sil_field_sent(uint32_t v)
{
    if ((s_field_sent[v] == 0U) || (s_field_value[v] < s_field_low[v])) {
        s_field_low[v] = s_field_value[v];
    }
    if ((s_field_sent[v] == 0U) || (s_field_value[v] > s_field_high[v])) {
        s_field_high[v] = s_field_value[v];
    }
    s_field_sent[v] += 1U;
    if (s_field_clamped[v] != 0) {
        s_field_clamps[v] += 1U;
    }
}

"""
_SIL_PUT = """\
/* the raw value of a field into the bytes of a frame: little, from bit `first` of the frame (bit 0 of byte 0 first)
   upwards; big, the bytes from first / 8 on with the most significant first */
static void sil_put(uint8_t data[SIM_CAN_DATA_BYTES], uint32_t first, uint32_t length, int big, int64_t value)
{
    uint64_t raw = (uint64_t)value;
    uint32_t i;

    if (big != 0) {
        for (i = 0U; i < length / 8U; ++i) {
            data[first / 8U + i] = (uint8_t)((raw >> (8U * (length / 8U - 1U - i))) & 0xFFU);
        }
        return;
    }
    for (i = 0U; i < length; ++i) {
        uint32_t bit = first + i;
        uint32_t mask = 1U << (bit % 8U);

        if (((raw >> i) & 1U) != 0U) {
            data[bit / 8U] = (uint8_t)(data[bit / 8U] | mask);
        } else {
            data[bit / 8U] = (uint8_t)(data[bit / 8U] & ~mask);
        }
    }
}

"""
_SIL_CHECKSUMS = {
    "crc8": """\
/* CRC-8 of the bytes of a frame but one (most significant bit first, not reflected) */
static uint8_t sil_crc8(const uint8_t data[SIM_CAN_DATA_BYTES], uint32_t dlc, uint32_t skip, uint32_t poly,
                        uint32_t init, uint32_t xorout)
{
    uint32_t crc = init;
    uint32_t i;
    uint32_t b;

    for (i = 0U; i < dlc; ++i) {
        if (i == skip) {
            continue;
        }
        crc ^= (uint32_t)data[i];
        for (b = 0U; b < 8U; ++b) {
            crc = ((crc & 0x80U) != 0U) ? (((crc << 1U) ^ poly) & 0xFFU) : ((crc << 1U) & 0xFFU);
        }
    }
    return (uint8_t)((crc ^ xorout) & 0xFFU);
}

""",
    "sum8": """\
/* the sum of the bytes of a frame but one, modulo 256 */
static uint8_t sil_sum8(const uint8_t data[SIM_CAN_DATA_BYTES], uint32_t dlc, uint32_t skip)
{
    uint32_t sum = 0U;
    uint32_t i;

    for (i = 0U; i < dlc; ++i) {
        if (i != skip) {
            sum += (uint32_t)data[i];
        }
    }
    return (uint8_t)(sum & 0xFFU);
}

""",
    "xor8": """\
/* the exclusive or of the bytes of a frame but one */
static uint8_t sil_xor8(const uint8_t data[SIM_CAN_DATA_BYTES], uint32_t dlc, uint32_t skip)
{
    uint32_t x = 0U;
    uint32_t i;

    for (i = 0U; i < dlc; ++i) {
        if (i != skip) {
            x ^= (uint32_t)data[i];
        }
    }
    return (uint8_t)(x & 0xFFU);
}

"""}


def _table_parts(board: Board, value_index: Mapping, signals: Sequence, switch_fns: Mapping) -> dict:
    """What the entry holds of the lines of the frame table (module docstring); nothing for a board without them."""
    fields = [fd for f in board.frames for fd in f.get("fields") or []]
    counters = any(fd["kind"] == "counter" for fd in fields)
    return {"values": len(value_index), "counters": counters, "puts": any(fd["kind"] != "checksum" for fd in fields),
            "checksums": sorted({fd["algo"] for fd in fields if fd["kind"] == "checksum"}), "signals": len(signals),
            "switches": [s for s in SWITCH_SLOTS if s in switch_fns],
            "clear": bool(value_index or signals or switch_fns or counters)}


def _table_text(board: Board, frame_fns: list, value_index: Mapping, signals: Sequence, switches: Sequence,
                series_cells: int) -> str:
    """The C of the lines of the frame table that the slot functions and the frames use (module docstring)."""
    parts = _table_parts(board, value_index, signals, {s: s for s in switches})
    out = []
    if parts["values"]:
        n = int(series_cells)
        stack = "vmax" if n == 1 else ("vmax + vmin" if n == 2 else f"vmax + vmin + {0.5 * (n - 2)!r}f * (vmax + vmin)")
        out.append("/* the measured values of this period that fields of the CAN lines carry: the inputs of the contract, and the\n"
                   "   stack voltage as the virtual gauge gives it (cell 1 the highest, cell 2 the lowest, the others their mean) */\n"
                   "static float s_values[5];\n\n"
                   "static void sil_values_take(float vmax, float vmin, float current, float temperature)\n{\n"
                   "    s_values[0] = current;\n    s_values[1] = vmax;\n    s_values[2] = vmin;\n"
                   f"    s_values[3] = {stack};\n    s_values[4] = temperature;\n}}\n\n"
                   "/* the fields of the CAN lines that carry a measured value: the raw value of this period, whether it was kept in\n"
                   "   the range of its field, and what the frames that went carried */\n"
                   f"#define SIL_FIELD_VALUES       {parts['values']}U\n"
                   "static int s_frame_valid[SIL_FRAMES];        /* every value of the frame is a finite number */\n"
                   "static uint32_t s_frame_held[SIL_FRAMES];    /* periods a frame was due and held back for that */\n"
                   "static int64_t s_field_value[SIL_FIELD_VALUES];\n"
                   "static int s_field_clamped[SIL_FIELD_VALUES];\n"
                   "static int64_t s_field_low[SIL_FIELD_VALUES];\n"
                   "static int64_t s_field_high[SIL_FIELD_VALUES];\n"
                   "static uint32_t s_field_sent[SIL_FIELD_VALUES];\n"
                   "static uint32_t s_field_clamps[SIL_FIELD_VALUES];\n\n")
    if parts["counters"]:
        out.append("static uint32_t s_frame_counter[SIL_FRAMES];  /* the counter field of each frame, from 0 at the power-on */\n\n")
    if parts["values"]:
        out.append(_SIL_FINITE + _SIL_ROUND_IN)
    if parts["puts"]:
        out.append(_SIL_PUT)
    for algo in parts["checksums"]:
        out.append(_SIL_CHECKSUMS[algo])
    if parts["signals"]:
        out.append(_tx_text(board, signals))
    if parts["switches"]:
        out.append("static uint32_t s_switch_closed[2];          /* periods CHG_SWITCH and DSG_SWITCH were closed */\n\n")
    if parts["clear"]:
        out.append(_clear_text(parts))
    return "".join(out)


def _tx_text(board: Board, signals: Sequence) -> str:
    """The C that reads the frames of the firmware: the last of each from the log of sim_can, and its signals."""
    frames = ",\n    ".join(f"{{{c}U, 0x{i:X}UL, {1 if e else 0}U}}" for c, i, e in board.tx_frames)
    out = ["/* the frames of the firmware that the board logic reads: of each, the last that went out on the bus (the log of\n"
           "   sim_can), held until the next one; nothing before the first */\n"
           f"#define SIL_TX_FRAMES          {len(board.tx_frames)}U\n#define SIL_TX_SIGNALS         {len(signals)}U\n"
           f"static const uint32_t k_tx_frames[SIL_TX_FRAMES][3] = {{\n    {frames}}};\n"
           "static uint8_t s_tx_data[SIL_TX_FRAMES][SIM_CAN_DATA_BYTES];\n"
           "static int s_tx_seen[SIL_TX_FRAMES];\n"
           "static uint32_t s_tx_periods_on[SIL_TX_SIGNALS];   /* for the probe of page 2 */\n"
           "static uint32_t s_tx_changes[SIL_TX_SIGNALS];\n"
           "static int s_tx_before[SIL_TX_SIGNALS];\n\n"
           "static void sil_tx_refresh(void)\n{\n    uint32_t e;\n    uint32_t k;\n    uint32_t i;\n"
           "    uint32_t n = SimCan_LogEntries();\n\n"
           "    for (e = 0U; e < n; ++e) {\n"
           "        if (SimCan_LogDirection(e) != SIM_CAN_LOG_SENT) {\n            continue;\n        }\n"
           "        for (k = 0U; k < SIL_TX_FRAMES; ++k) {\n"
           "            if ((SimCan_LogController(e) == k_tx_frames[k][0]) && (SimCan_LogId(e) == k_tx_frames[k][1]) &&\n"
           "                (((SimCan_LogExtended(e) != 0) ? 1U : 0U) == k_tx_frames[k][2]) && (SimCan_LogFrames(e) != 0U)) {\n"
           "                for (i = 0U; i < SIM_CAN_DATA_BYTES; ++i) {\n"
           "                    s_tx_data[k][i] = (uint8_t)((i < SimCan_LogDlc(e)) ? SimCan_LogByte(e, i) : 0U);\n"
           "                }\n                s_tx_seen[k] = 1;\n            }\n        }\n    }\n}\n\n"]
    for k, s in enumerate(signals):
        mask = (1 << s["length"]) - 1
        out.append(f"/* {s['text']} */\nstatic int sil_tx_{k}(void)\n{{\n"
                   f"    return ((s_tx_seen[{s['frame']}] != 0) &&\n"
                   f"            (((((uint32_t)s_tx_data[{s['frame']}][{s['byte']}]) >> {s['first']}U) & 0x{mask:X}U) == "
                   f"0x{s['equals']:X}U)) ? 1 : 0;\n}}\n\n")
    count = "".join(f"    now = sil_tx_{k}();\n    s_tx_periods_on[{k}] += (now != 0) ? 1U : 0U;\n"
                    f"    s_tx_changes[{k}] += (now != s_tx_before[{k}]) ? 1U : 0U;\n    s_tx_before[{k}] = now;\n"
                    for k in range(len(signals)))
    out.append("/* the signals of this period, counted for the probe of page 2 */\nstatic void sil_tx_count(void)\n{\n"
               "    int now;\n\n" + count + "}\n\n")
    return "".join(out)


def _clear_text(parts: Mapping) -> str:
    loop_frames = bool(parts["values"] or parts["counters"])
    decl = ("    uint32_t k;\n" if (loop_frames or parts["signals"]) else "") + ("    uint32_t i;\n" if parts["signals"] else "")
    body = []
    if loop_frames:
        body.append("    for (k = 0U; k < SIL_FRAMES; ++k) {\n"
                    + ("        s_frame_held[k] = 0U;\n" if parts["values"] else "")
                    + ("        s_frame_counter[k] = 0U;\n" if parts["counters"] else "") + "    }\n")
    if parts["values"]:
        body.append("    for (k = 0U; k < SIL_FIELD_VALUES; ++k) {\n        s_field_low[k] = 0;\n        s_field_high[k] = 0;\n"
                    "        s_field_sent[k] = 0U;\n        s_field_clamps[k] = 0U;\n    }\n")
    if parts["signals"]:
        body.append("    for (k = 0U; k < SIL_TX_FRAMES; ++k) {\n        s_tx_seen[k] = 0;\n"
                    "        for (i = 0U; i < SIM_CAN_DATA_BYTES; ++i) {\n            s_tx_data[k][i] = 0U;\n        }\n    }\n"
                    "    for (k = 0U; k < SIL_TX_SIGNALS; ++k) {\n        s_tx_periods_on[k] = 0U;\n        s_tx_changes[k] = 0U;\n"
                    "        s_tx_before[k] = 0;\n    }\n")
    if parts["switches"]:
        body.append("    s_switch_closed[0] = 0U;\n    s_switch_closed[1] = 0U;\n")
    return ("/* the power-on of the board: the counters of its frames, what it read of the frames of the firmware and the\n"
            "   statistics for the probe start again */\nstatic void sil_board_clear(void)\n{\n" + decl
            + ("\n" if decl else "") + "".join(body) + "}\n\n")


def _probe_access_text(parts: Mapping) -> str:
    """Functions the probe build exports (bms_core/adapter_rules.py): what the lines of the frame table did."""
    if not (parts["values"] or parts["signals"] or parts["switches"]):
        return ""
    decl, body = [], []
    if parts["values"]:
        decl.append("int SilBoard_FieldStats(uint32_t v, int64_t *low, int64_t *high, uint32_t *sent, uint32_t *clamped);\n"
                    "uint32_t SilBoard_FrameHeld(uint32_t k);\n")
        body.append("int SilBoard_FieldStats(uint32_t v, int64_t *low, int64_t *high, uint32_t *sent, uint32_t *clamped)\n{\n"
                    "    if ((v >= SIL_FIELD_VALUES) || (low == NULL) || (high == NULL) || (sent == NULL) || (clamped == NULL)) {\n"
                    "        return 0;\n    }\n"
                    "    *low = s_field_low[v];\n    *high = s_field_high[v];\n    *sent = s_field_sent[v];\n"
                    "    *clamped = s_field_clamps[v];\n    return 1;\n}\n\n"
                    "uint32_t SilBoard_FrameHeld(uint32_t k)\n{\n    return (k < SIL_FRAMES) ? s_frame_held[k] : 0U;\n}\n\n")
    if parts["signals"]:
        decl.append("int SilBoard_SignalStats(uint32_t s, uint32_t *periods_on, uint32_t *changes);\n"
                    "int SilBoard_FrameSeen(uint32_t f);\n")
        body.append("int SilBoard_SignalStats(uint32_t s, uint32_t *periods_on, uint32_t *changes)\n{\n"
                    "    if ((s >= SIL_TX_SIGNALS) || (periods_on == NULL) || (changes == NULL)) {\n        return 0;\n    }\n"
                    "    *periods_on = s_tx_periods_on[s];\n    *changes = s_tx_changes[s];\n    return 1;\n}\n\n"
                    "int SilBoard_FrameSeen(uint32_t f)\n{\n    return (f < SIL_TX_FRAMES) ? s_tx_seen[f] : 0;\n}\n\n")
    if parts["switches"]:
        decl.append("uint32_t SilBoard_SwitchClosed(uint32_t which);\n")
        body.append("uint32_t SilBoard_SwitchClosed(uint32_t which)\n{\n    return (which < 2U) ? s_switch_closed[which] : 0U;\n}\n\n")
    return ("/* What the probe of page 2 reads before an approval: information for the person who approves, not part of the\n"
            "   contract (the build of the adapter exports none of these). */\n" + "".join(decl) + "\n" + "".join(body))


def _fields_text(k: int, frame: dict, field_fns: list, value_index: Mapping) -> str:
    """The C that puts the fields of frame k into its bytes, the checksum last."""
    out, checksum = [], None
    if any(fd["kind"] == "value" for fd, _ in field_fns):
        out.append(f"    s_frame_valid[{k}] = 1;\n")
    for j, (fd, fn) in enumerate(field_fns):
        if fd["kind"] == "checksum":
            checksum = fd
            continue
        put = f"sil_put(s_frame_data[{k}], {fd['first']}U, {fd['length']}U, {1 if fd['big'] else 0}, "
        out.append(f"    /* {fd['text']} */\n")
        if fd["kind"] == "value":
            v, idx = value_index[(k, j)], PACK_VALUES[fd["value"]][0]
            out.append(f"    if (sil_finite(s_values[{idx}]) == 0) {{\n        s_frame_valid[{k}] = 0;\n    }} else {{\n"
                       f"        s_field_clamped[{v}] = 0;\n"
                       f"        s_field_value[{v}] = sil_round_in((double)s_values[{idx}] * {float(fd['factor'])!r} + "
                       f"{float(fd['offset'])!r},\n                                      {fd['length']}U, "
                       f"{1 if fd['signed'] else 0}, &s_field_clamped[{v}]);\n"
                       f"        {put}s_field_value[{v}]);\n    }}\n")
        elif fd["kind"] == "const":
            out.append(f"    {put}(int64_t)({int(fd['raw'])}));\n")
        elif fd["kind"] == "counter":
            out.append(f"    {put}(int64_t)s_frame_counter[{k}]);\n")
        else:
            out.append(f"    {put}(int64_t){fn}());\n")
    if checksum is not None:
        n, dlc = checksum["first"] // 8, len(frame["data"])
        out.append(f"    /* {checksum['text']} */\n")
        if checksum["algo"] == "crc8":
            out.append(f"    s_frame_data[{k}][{n}] = sil_crc8(s_frame_data[{k}], {dlc}U, {n}U, 0x{checksum['poly']:02X}U, "
                       f"0x{checksum['init']:02X}U, 0x{checksum['xor']:02X}U);\n")
        else:
            out.append(f"    s_frame_data[{k}][{n}] = sil_{checksum['algo']}(s_frame_data[{k}], {dlc}U, {n}U);\n")
    return "".join(out)


def _deliver_text(k: int, frame: dict, field_fns: list, value_index: Mapping, send: str) -> str:
    """The C that sends frame k when it is due: a frame with a measured value only while every value of it is a finite
    number (else it is held back and counted); its counter moves on with every frame that goes."""
    values = [value_index[(k, j)] for j, (fd, _) in enumerate(field_fns) if fd["kind"] == "value"]
    counter = next(((1 << fd["length"]) - 1 for fd, _ in field_fns if fd["kind"] == "counter"), None)
    pad = "    " if values else ""
    went = [f"{send}\n"] + ([f"s_frame_wait[{k}] = {int(frame['period_ms'])};\n"] if frame["period_ms"] is not None else [])
    if counter is not None:
        went.append(f"s_frame_counter[{k}] = (s_frame_counter[{k}] + 1U) & 0x{counter:X}U;\n")
    went += [f"sil_field_sent({v}U);\n" for v in values]
    body = "".join(f"        {pad}{s}" for s in went)
    if values:
        body = (f"        if (s_frame_valid[{k}] != 0) {{\n" + body + "        } else {\n"
                f"            s_frame_held[{k}] += 1U;\n        }}\n")
    if frame["period_ms"] is not None:
        return (f"    if (s_frame_wait[{k}] > 0) {{\n        s_frame_wait[{k}] -= (int)SIL_PERIOD_MS;\n    }}\n"
                f"    if ((s_frame_when[{k}] != 0) && (s_frame_wait[{k}] <= 0)) {{\n" + body + "    }\n")
    return f"    if (s_frame_when[{k}] != 0) {{\n" + body + "    }\n"


def _can_text(frame_fns: list, value_index: Optional[Mapping] = None) -> str:
    """The C of the CAN bus of the board: a reset of the MCU with its controllers, and the frames of its CAN lines."""
    value_index = value_index or {}
    out = ["/* a reset of the MCU: its pins, time and timers, and its CAN controllers */\n"
           "static void sil_mcu_reset(void)\n{\n    SimMcu_McuReset();\n    SimCan_McuReset();\n}\n\n"]
    if not frame_fns:
        return "".join(out)
    evaluate, deliver = [], []
    for k, (f, when, data, field_fns) in enumerate(frame_fns):
        evaluate.append(f"    s_frame_when[{k}] = {when}();\n")
        for j in range(8):
            value = data[j] if j < len(data) else 0
            evaluate.append(f"    s_frame_data[{k}][{j}] = (uint8_t)"
                            + (f"{int(value)}U;\n" if isinstance(value, int) else f"{value}();\n"))
        if field_fns:
            evaluate.append(_fields_text(k, f, field_fns, value_index))
        ident = f"0x{f['id']:08X}UL" if f["extended"] else f"0x{f['id']:03X}UL"
        send = f"sil_frame_send({f['controller']}U, {ident}, {1 if f['extended'] else 0}, {len(data)}U, s_frame_data[{k}]);"
        deliver.append(f"    /* {f['text']} */\n")
        if field_fns:
            deliver.append(_deliver_text(k, f, field_fns, value_index, send))
        elif f["period_ms"] is not None:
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
    if board.switches:
        out += [" *", " * FET permissions = the FET pins of the virtual gauge, each AND its switch of the board logic",
                f" * ({', '.join(board.switches)}; a switch only opens a path). Fault mask = the SafetyStatus the",
                " * firmware last read over the bus while the MCU runs, the trip states of the gauge while it does not.",
                " * This file compares no measured value with a threshold, counts no delay and decides no FET state.",
                " */", ""]
        return "\n".join(out) + "\n"
    out += [" *", " * FET permissions = the FET pins of the virtual gauge. Fault mask = the SafetyStatus the firmware",
            " * last read over the bus while the MCU runs, the trip states of the gauge while it does not. This file",
            " * compares no measured value with a threshold, counts no delay and decides no FET state.", " */", ""]
    return "\n".join(out) + "\n"


def _switch_outputs(switches: Sequence[str]) -> str:
    """The FET permissions of a board with switches: the FET of the gauge AND its switch (module docstring)."""
    out = []
    for slot, which, fet, target in (("CHG_SWITCH", 0, "VGauge_ChargeFetOn()", "charge_enable_out"),
                                     ("DSG_SWITCH", 1, "VGauge_DischargeFetOn()", "discharge_enable_out")):
        var = slot.lower()
        if slot in switches:
            out.append(f"    {var} = sil_slot_{var}();\n"
                       f"    *{target} = (({fet} != 0) && ({var} != 0)) ? 1 : 0;\n"
                       f"    s_switch_closed[{which}] += ({var} != 0) ? 1U : 0U;\n")
        else:
            out.append(f"    *{target} = {fet};\n")
    return "".join(out)


def _step_text(*, wake: bool, call: bool, edge_eval: str, edges: list, inputs: int, can: bool = False,
               serial: bool = False, frames: bool = False, values: bool = False, signals: bool = False,
               switches: Sequence[str] = ()) -> str:
    reset = "sil_mcu_reset()" if can else "SimMcu_McuReset()"
    decl_edges = "".join(f"    int {k} = 0;\n" for k in edges) + "".join(f"    int {s.lower()};\n" for s in switches)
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
           + ("            /* the frames of the firmware that went out: the board reads them from now on */\n"
              "            sil_tx_refresh();\n" if signals else "")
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
        "    pack.current_a = pack_current_a;\n    pack.temperature_c = temperature_c;\n"
        + ("    sil_values_take(max_group_voltage_v, min_group_voltage_v, pack_current_a, temperature_c);\n" if values else "")
        + "\n"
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
        + (_switch_outputs(switches) if switches else
           "    *charge_enable_out = VGauge_ChargeFetOn();\n    *discharge_enable_out = VGauge_DischargeFetOn();\n")
        + ("    sil_tx_count();\n" if signals else "")
        + "    if (runs != 0) {\n        tap = GaugeSmbus_TapSafetyStatus(&status);\n    }\n")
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
