"""Stand-ins of a vendor library from the platform's tables, without a language model (2026-11-27).

A host adapter (bms_core/adapter_ai.py) gives firmware written for a microcontroller what its vendor library would
give it on the MCU: the functions, types and constants it uses. Until 2026-11-27 a language model wrote these
stand-ins, with a different framing of the bus, a different pin table and a different clock in every draft. This
module writes them from tables, so that the same firmware always gets the same bytes:

* A *platform table* (``dut/adapter_tables/<sdk>.yaml``) holds, for one vendor library (an SDK), the platform's own
  minimal declarations and one *row* per vendor function. A row says what the stand-in does in a small vocabulary:
  ``constant`` (a fixed result, fixed members of an argument), ``translate`` (the arguments go to a platform part:
  ``pin_write``, ``pin_read``, ``pin_toggle``, ``pin_config``, ``bus_read``, ``bus_write``, ``tick_ms``; since
  2026-11-28 the ``can_*`` operations of a CAN controller and ``serial_write``, ``serial_put``) and ``callback``
  (the firmware's own function is called back: ``call``, ``pin_edges``, ``timer_start``, ``timer_stop``). The parts
  are dut/parts/sim_mcu (pins, time, timers, pin edges, a halt), dut/parts/gauge_smbus (the bytes of the virtual
  gauge), dut/parts/sim_can (CAN controllers and the frames of the bus; the table's ``can_events`` say which
  callback of the firmware an event calls), dut/parts/sim_serial (what the firmware sends on a serial port) and, since
  2026-12-01, dut/parts/sim_i2c (the I2C controllers byte by byte, for a library whose calls are the steps of a
  transfer). A row
  with ``headers`` answers only for firmware with such a missing header (the FDCAN rows: the STM32G0). A row's
  expressions may use only the function's own parameters, the names its
  table declares, its table's helpers and the placeholder of its operation (:func:`check_row`): no row can read a
  measurement, a threshold or a delay, so no row can hold protection logic. A platform table changes by pull request.
* A *team table* (``runs/ui/adapter_rows/<sdk>.yaml``, outside git) holds the rows that people on this PC picked or
  checked on page 2 for functions the platform table lacks, each with a review mark: ``right``, ``unsure`` or
  ``wrong``. A row marked ``wrong`` is not used. A row of kind ``body`` (the C body of one function, which a model
  may write when no row of the vocabulary fits) counts only when a person marked it ``right``.
* :func:`resolve` looks every name of a firmware's need list (bms_core.adapter_surface.library_needs) up in these
  tables: first the platform table, then the team table. A name it does not find is *red*: a cell of page 2 that a
  person fills, or the draft stays with the model.
* :func:`standin_files` writes the stand-in headers and ``sil_stubs.c`` of a resolution without red names.
* :class:`RulesBackend` is the backend "rules" of bms_core.adapter_ai.draft_adapter: the whole draft from the
  tables (the stand-ins, the split copy of the main file of bms_core.adapter_split and the entry of the board logic
  of bms_core.adapter_board), without a model. After the draft built, its :meth:`RulesBackend.probe` builds it
  once more with probes and runs them in a child process (``python -m bms_core.adapter_rules probe``): every row
  with a probe in its table calls its stand-in with fixed arguments and checks the platform part; a short run of
  the contract checks that the start-up ends, that the FETs come on and that an over-current pulse switches the
  discharge FET off; the bus log names the commands the firmware sent that the virtual gauge did not answer; and
  (2026-11-28) the telemetry of every period of that run says which values the firmware has: the registers of the
  gauge it read, how often, and the range of each value next to that of the pack (``probes.telemetry``). The
  record keeps it as ``probes``: information for the person who approves, no verdict.

Everything here is deterministic and asks no model; nothing is sent anywhere. The stand-ins are platform code
generated for one firmware: the firmware's files are not changed.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Mapping, Optional, Sequence

import yaml

ROOT = Path(__file__).resolve().parents[1]
TABLES_DIR = ROOT / "dut" / "adapter_tables"
TABLE_SCHEMA = "bms_sils.adapter_table/1"
TEAM_SCHEMA = "bms_sils.adapter_rows/1"
#: the generated files of the stand-ins (the stand-in of every missing vendor header includes SDK_HEADER)
SDK_HEADER, GLUE_HEADER, STUBS_FILE = "sil_sdk.h", "sil_glue.h", "sil_stubs.c"
REVIEW_MARKS = ("right", "unsure", "wrong")
SOURCES = ("platform", "team")

#: the operations of each kind of row, with the fields each needs ("a|b": one of the two) and those it may have
KIND_OPS = {
    "constant": {None: ((), ("returns", "sets", "requires", "error"))},
    "translate": {
        "pin_write": (("port", "pins|pin", "level"), ("requires",)),
        "pin_read": (("port", "pins|pin", "returns"), ("requires", "error")),
        "pin_toggle": (("port", "pins|pin"), ("requires",)),
        "pin_config": (("port", "pins|pin", "output", "edges"), ("initial", "returns", "requires", "error")),
        "bus_read": (("address7", "command", "data", "size", "ok", "error"), ("requires",)),
        "bus_write": (("address7", "command", "data", "size", "ok", "error"), ("requires",)),
        "tick_ms": ((), ()),
        # the I2C controllers of the part sim_i2c, step by step: bytes into the transmit FIFO, one phase of a transfer,
        # a received byte, the bytes that wait, the status, a flush (2026-12-01)
        "i2c_put": (("bus", "data", "size", "depth"), ("requires", "error", "returns")),
        "i2c_start": (("bus", "address7", "read", "length", "start", "stop"), ("requires", "error", "returns")),
        "i2c_get": (("bus", "returns"), ("requires", "error")),
        "i2c_rx_level": (("bus", "returns"), ("requires", "error")),
        "i2c_status": (("bus", "returns"), ("requires", "error")),
        "i2c_flush": (("bus", "fifo"), ("requires", "error", "returns")),
        # the CAN controllers of the part sim_can (2026-11-28)
        "can_init": (("controller", "tx_buffers", "fifo0", "fifo1", "ok", "error"), ("requires", "sets")),
        "can_filter_global": (("controller", "standard", "extended", "remote_standard", "remote_extended", "ok", "error"),
                              ("requires",)),
        "can_filter": (("controller", "extended", "index", "type", "id1", "id2", "to", "ok", "error"), ("requires",)),
        "can_notify_on": (("controller", "notify", "buffers", "ok", "error"), ("requires",)),
        "can_notify_off": (("controller", "notify", "ok", "error"), ("requires",)),
        "can_start": (("controller", "handle", "ok", "error"), ("requires", "sets")),
        "can_stop": (("controller", "ok", "error"), ("requires", "sets")),
        "can_send": (("controller", "id", "extended", "remote", "dlc", "data", "ok", "error"),
                     ("requires", "sets", "buffer")),
        "can_tx_free": (("controller", "returns|sets"), ("requires", "error")),
        # the transmit buffers a firmware chooses, whose frames wait for the bus (2026-12-01)
        "can_tx_pending": (("controller", "returns"), ("requires", "error")),
        "can_rx_level": (("controller", "fifo", "returns|sets"), ("requires", "error")),
        "can_receive": (("controller", "fifo", "data", "sets", "ok", "error"), ("requires",)),
        "can_status": (("controller", "ok|returns"), ("requires", "sets", "error")),
        # the steps of an M_CAN whose library writes a frame and asks for its transmission apart, reads a received
        # frame and takes it out apart, and reads and clears the flags of what happened (TI DriverLib, 2026-12-01)
        "can_stage": (("controller", "buffer", "id", "extended", "remote", "dlc", "data"),
                      ("requires", "error", "returns")),
        "can_commit": (("controller", "buffer"), ("requires", "error", "returns")),
        "can_peek": (("controller", "fifo", "data", "sets"), ("requires", "error", "returns")),
        "can_ack": (("controller", "fifo", "index"), ("requires", "error", "returns")),
        "can_flags": (("controller", "returns"), ("requires", "error")),
        "can_flags_clear": (("controller", "mask"), ("requires", "error", "returns")),
        # what the firmware sends on a serial port, to the part sim_serial (2026-11-28)
        "serial_write": (("key", "data", "size", "ok"), ("requires", "error")),
        "serial_put": (("key", "byte", "ok"), ("requires", "error")),
    },
    "callback": {
        "call": (("call",), ("returns", "requires", "error")),
        # a call of a helper of the table that drives a CAN controller (a bundle such as the init of the PDL): the
        # draft then holds the part sim_can (2026-12-01)
        "can_call": (("call",), ("returns", "requires", "error")),
        "pin_edges": (("port", "pins|pin", "edges"), ("requires",)),
        # handler (2026-12-01): the fixed name of a function of the firmware (an interrupt vector such as
        # SysTick_Handler) that the timer calls in place of a trampoline of the table, when the firmware defines it
        "timer_start": (("period_us", "trampoline|handler", "argument", "event", "store", "returns", "error"),
                        ("requires",)),
        "timer_stop": (("store",), ("returns", "requires", "error")),
    },
    "body": {None: (("body",), ())},
}
#: ``probe``: how the probe build checks the stand-in of a row before a person approves a draft (RulesBackend.probe):
#: C statements and an expression that may call the platform parts, written in a platform table only
#: ``headers`` (2026-11-28): regular expressions on the names of the missing vendor headers; a row that has them
#: answers only for firmware with such a header (the FDCAN rows: the families whose controller the row describes)
#: ``slot`` (2026-12-01): the slot of page 2 the function fills, when it is not the slot of its operation (the
#: registration and the enabling of the interrupt handler of a library that reaches the firmware through it)
ROW_KEYS = {"name", "prototype", "kind", "op", "needs", "note", "review", "by", "utc", "origin", "probe", "headers",
            "slot"}
#: fields whose value is one C expression (``requires`` and ``sets`` are lists), and those that name a helper
EXPRESSION_FIELDS = ("requires", "error", "returns", "port", "pins", "pin", "level", "output", "edges", "initial",
                     "address7", "command", "data", "size", "ok", "period_us", "argument", "event",
                     "controller", "tx_buffers", "fifo0", "fifo1", "standard", "extended", "remote_standard",
                     "remote_extended", "index", "type", "id1", "id2", "to", "notify", "buffers", "handle", "id",
                     "remote", "dlc", "fifo", "key", "byte", "buffer", "bus", "depth", "read", "length", "start",
                     "stop", "mask")
LVALUE_FIELDS = ("store",)
STATEMENT_FIELDS = ("sets", "call")
HELPER_FIELDS = ("trampoline",)
#: a field that names a function of the firmware (2026-12-01)
FIRMWARE_FIELDS = ("handler",)
#: the words of C and of <stdint.h>/<stdbool.h>/<stddef.h> an expression may use besides the names of its table
C_WORDS = frozenset({
    "NULL", "true", "false", "sizeof", "unsigned", "signed", "int", "char", "short", "long", "float", "double", "void",
    "const", "volatile", "struct", "enum", "bool", "_Bool", "size_t", "uintptr_t", "intptr_t",
    "uint8_t", "uint16_t", "uint32_t", "uint64_t", "int8_t", "int16_t", "int32_t", "int64_t"})
#: the constants of the platform parts sim_mcu, sim_can and sim_i2c an expression may use
PART_WORDS = frozenset({"SIM_MCU_EDGE_RISING", "SIM_MCU_EDGE_FALLING", "SIM_MCU_EDGE_BOTH", "SIM_MCU_PINS",
                        "SIM_MCU_PORTS", "SIM_CAN_TO_FIFO0", "SIM_CAN_TO_FIFO1", "SIM_CAN_REJECT", "SIM_CAN_FILTER_OFF",
                        "SIM_CAN_FILTER_RANGE", "SIM_CAN_FILTER_DUAL", "SIM_CAN_FILTER_MASK", "SIM_CAN_NO_FILTER",
                        "SIM_CAN_NOTIFY_RX_FIFO0", "SIM_CAN_NOTIFY_RX_FIFO1", "SIM_CAN_NOTIFY_TX_DONE",
                        "SIM_CAN_ERROR_NONE", "SIM_CAN_ERROR_ACK", "SIM_CAN_ERROR_NO_CHANGE", "SIM_CAN_DATA_BYTES",
                        "SIM_CAN_FILTERS", "SIM_CAN_FLAG_RX_FIFO0", "SIM_CAN_FLAG_RX_FIFO1", "SIM_CAN_FLAG_TX_DONE",
                        "SIM_I2C_BUSY", "SIM_I2C_HELD", "SIM_I2C_NACK_ADDRESS", "SIM_I2C_NACK_DATA"})
#: what an operation gives an expression of its row besides the parameters (pin_read: the level read, 0 or 1; the
#: CAN operations: the buffer a frame went to, a count, the frame taken out, the last error code and bus-off)
PLACEHOLDERS = {"pin_read": frozenset({"sil_level", "sil_levels"}), "can_send": frozenset({"sil_buffer"}),
                "can_tx_free": frozenset({"sil_count", "sil_put", "sil_get"}),
                "can_rx_level": frozenset({"sil_count", "sil_put", "sil_get"}),
                "can_receive": frozenset({"sil_frame"}), "can_status": frozenset({"sil_error", "sil_bus_off"}),
                "can_tx_pending": frozenset({"sil_pending"}), "call": frozenset({"sil_result"}),
                "can_call": frozenset({"sil_result"}),
                # 2026-12-01: sil_levels the mask of the pins read that are high; sil_put and sil_get the element the
                # next frame goes to and that of the oldest; and what the steps of sim_i2c and of an M_CAN give
                "i2c_put": frozenset({"sil_count"}), "i2c_get": frozenset({"sil_byte"}),
                "i2c_rx_level": frozenset({"sil_count"}), "i2c_status": frozenset({"sil_status"}),
                "can_stage": frozenset({"sil_put", "sil_staged"}), "can_commit": frozenset({"sil_committed"}),
                "can_peek": frozenset({"sil_frame", "sil_found"}), "can_ack": frozenset({"sil_count"}),
                "can_flags": frozenset({"sil_flags", "sil_tx_done"})}
#: the operations of the parts sim_can and sim_serial
CAN_OPS = frozenset(op for kind in ("translate", "callback") for op in KIND_OPS[kind] if op.startswith("can_"))
SERIAL_OPS = frozenset({"serial_write", "serial_put"})
#: the operations of the part sim_i2c (2026-12-01)
I2C_OPS = frozenset(op for op in KIND_OPS["translate"] if op.startswith("i2c_"))
#: the operations whose returns may be left out, which a row of a function that returns a value must give, and
#: the fields of the result that a row of a function returning nothing does not need (2026-12-01)
VALUE_OPS = ("can_tx_free", "can_rx_level", "can_stage", "can_commit", "can_peek", "can_ack", "can_flags_clear",
             "i2c_put", "i2c_start", "i2c_flush")
RESULT_FIELDS = frozenset({"ok", "error", "returns"})
#: the name a value of the table's defines has in the stand-ins (2026-12-01)
DEFINE_PREFIX = "SIL_DEFINE_"
#: what a pin event hands to the expression of the table's pin_events
EVENT_WORDS = frozenset({"port", "pin", "edge"})
#: words no expression of a row may name, whatever its table declares: the inputs and the configuration of the
#: contract, and the platform parts that hold the state of the pack (a row reaches a part only through its operation)
FORBIDDEN_WORDS = re.compile(r"\b(thresholds|delays|max_group_voltage_v|min_group_voltage_v|pack_current_a|"
                             r"temperature_c|count_in|tripped_in|count_out|tripped_out|bms_dut_\w+|VGauge_\w+|"
                             r"VAfeCore_\w+|GaugeSmbus_\w+|SimMcu_\w+|SimCan_\w+|SimSerial_\w+)\b")

_PROTOTYPE = re.compile(r"^\s*(?P<ret>[^()]*?[\w*])\s*\b(?P<name>[A-Za-z_]\w*)\s*\((?P<params>.*)\)\s*$", re.S)
_DEFINE = re.compile(r"(?m)^[ \t]*#[ \t]*define[ \t]+(\w+)")
_TYPEDEF_STRUCT_END = re.compile(r"\}\s*(\w+)\s*;")
_TYPEDEF_SIMPLE = re.compile(r"\btypedef\s+(?!struct\b|enum\b|union\b)[^;{}()]*?\b(\w+)\s*;")
_TYPEDEF_FNPTR = re.compile(r"\btypedef\s+[^;{}]*?\(\s*\*\s*(\w+)\s*\)")
_ENUM_BODY = re.compile(r"\benum\b[^{;]*\{([^}]*)\}")
_EXTERN = re.compile(r"\bextern\s+[^;()]*?\b(\w+)\s*(?:\[[^\]]*\]\s*)?;")
_FUNCTION_DEF = re.compile(r"(?m)^[ \t]*(?:static[ \t]+)?[A-Za-z_][\w \t*]*?\b(\w+)[ \t]*\(([^;{}]*)\)\s*\{")
_STRUCT = re.compile(r"\btypedef\s+struct\b[^{;]*\{")


class RulesError(Exception):
    """A table or a team table cannot be used; ``str(e)`` says which and why in one English sentence."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _without_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)


# ------------------------------------------------------------------------------------------------ C text helpers
def parse_prototype(text: str) -> dict:
    """{"returns", "name", "params": [{"type", "name"}]} of one C prototype without its ``;``. RulesError for a
    prototype this module cannot read (a parameter without a name, a function pointer parameter, variadic)."""
    m = _PROTOTYPE.match(" ".join(str(text).split()))
    if not m:
        raise RulesError(f"the prototype {text!r} cannot be read")
    params = []
    raw = m.group("params").strip()
    if raw not in ("", "void"):
        for part in raw.split(","):
            part = part.strip()
            pm = re.match(r"^(?P<type>.*?[\w*\s])\s*\b(?P<name>[A-Za-z_]\w*)\s*(?P<array>\[[^\]]*\])?$", part)
            if not pm or "(" in part or part == "..." or not pm.group("type").strip():
                raise RulesError(f"the parameter {part!r} of {m.group('name')} cannot be read")
            params.append({"type": (pm.group("type").strip() + (" *" if pm.group("array") else "")).replace("* *", "**"),
                           "name": pm.group("name")})
    return {"returns": " ".join(m.group("ret").split()), "name": m.group("name"), "params": params}


def identifiers(expression: str) -> set:
    """The names an expression uses, without the members after ``.`` or ``->``."""
    text = _without_comments(str(expression))
    names = set()
    for m in re.finditer(r"[A-Za-z_]\w*", text):
        before = text[:m.start()]
        if re.search(r"(?:\.|->)\s*$", before) or re.search(r"\d$", before):
            continue
        names.add(m.group(0))
    return names


def declared_names(text: str) -> set:
    """The names a C text of declarations defines: macros, typedefs, enumerators, extern objects, functions."""
    code = _without_comments(text)
    names = set(_DEFINE.findall(code))
    names |= set(_TYPEDEF_STRUCT_END.findall(code)) | set(_TYPEDEF_SIMPLE.findall(code)) | set(_TYPEDEF_FNPTR.findall(code))
    for body in _ENUM_BODY.findall(code):
        names |= {m.group(1) for m in re.finditer(r"(?:^|,)\s*([A-Za-z_]\w*)", body)}
    names |= set(_EXTERN.findall(code))
    names |= {m.group(1) for m in _FUNCTION_DEF.finditer(code) if m.group(1) not in ("if", "for", "while", "switch")}
    names |= set(re.findall(r"(?m)^[ \t]*(?:static[ \t]+|extern[ \t]+)?[A-Za-z_][\w \t*]*?\b(\w+)[ \t]*\([^;{}()]*\)\s*;", code))
    return names


def struct_members(text: str) -> dict:
    """{typedef name: [member, ...]} of every ``typedef struct ... { ... } Name;`` of a C text."""
    code = _without_comments(text)
    out = {}
    for m in _STRUCT.finditer(code):
        depth, i = 1, m.end()
        while i < len(code) and depth:
            depth += {"{": 1, "}": -1}.get(code[i], 0)
            i += 1
        body = code[m.end():i - 1]
        tail = re.match(r"\s*(\w+)\s*;", code[i:])
        if not tail:
            continue
        members = []
        for decl in re.sub(r"\{[^{}]*\}", " ", body).split(";"):
            decl = decl.strip()
            if not decl:
                continue
            fn = re.search(r"\(\s*\*\s*(\w+)\s*\)", decl)
            name = fn.group(1) if fn else (re.findall(r"([A-Za-z_]\w*)\s*(?:\[[^\]]*\]\s*)*$", decl) or [None])[0]
            if name:
                members.append(name)
        out[tail.group(1)] = members
    return out


_ALIAS = re.compile(r"(?m)^[ \t]*#[ \t]*define[ \t]+(\w+)[ \t]+\(?[ \t]*([A-Za-z_]\w*)[ \t]*\)?[ \t]*$")


def firmware_function_names(texts: Mapping[str, str]) -> set:
    """The functions the C files of ``texts`` define (defined_functions), also by the name a macro of the firmware
    gives one (2026-12-01): SysConfig writes ``#define MCAN0_INST_IRQHandler CANFD0_IRQHandler`` and the firmware
    defines MCAN0_INST_IRQHandler, which its build names CANFD0_IRQHandler, the interrupt vector the MCU runs."""
    names = defined_functions(texts)
    aliases = []
    for text in texts.values():
        aliases += _ALIAS.findall(_without_comments(text))
    grown = True
    while grown:
        grown = False
        for alias, name in aliases:
            if alias in names and name not in names:
                names.add(name)
                grown = True
    return names


def defined_functions(texts: Mapping[str, str]) -> set:
    """The names of the functions the C files of ``texts`` define (a body, not only a prototype)."""
    names = set()
    for path, text in texts.items():
        if path.lower().endswith(".c"):
            names |= {m.group(1) for m in _FUNCTION_DEF.finditer(_without_comments(text))
                      if m.group(1) not in ("if", "for", "while", "switch", "return", "sizeof")}
    return names


# ------------------------------------------------------------------------------------------------ tables
@dataclass
class Declaration:
    id: str
    text: str
    provides: tuple = ()
    pattern: Optional[re.Pattern] = None
    needs: tuple = ()
    always: bool = False
    source: str = "platform"

    def instance(self, name: str) -> str:
        """The text of a pattern declaration for one name: ``{0}`` is the name, ``{1}``... its groups."""
        m = self.pattern.fullmatch(name)
        text = self.text
        for k, value in enumerate([name, *m.groups()]):
            text = text.replace("{" + str(k) + "}", value or "")
        return text


@dataclass
class Table:
    """A platform table, or the rows of a team table on top of one (``merged``)."""
    sdk: str
    title: str
    path: str
    sha256: str
    headers: list
    pins: dict
    pin_events: list
    declarations: list
    helpers: list
    rows: dict
    team: Optional[dict] = None             # {"path", "sha256", "rows": {name: row}} of the team table merged in
    names: set = field(default_factory=set)  # every name the declarations and the helpers define
    can_events: list = field(default_factory=list)   # what an event of a CAN controller calls (2026-11-28)
    defines: list = field(default_factory=list)      # macros of the firmware a row reads (2026-12-01)

    def declaration_for(self, name: str) -> Optional[Declaration]:
        for d in self.declarations:
            if name in d.provides:
                return d
        for d in self.declarations:
            if d.pattern is not None and d.pattern.fullmatch(name):
                return d
        return None

    def declaration(self, ident: str) -> Declaration:
        for d in self.declarations:
            if d.id == ident:
                return d
        raise RulesError(f"the table {self.sdk!r} has no declaration {ident!r}")

    def stands_in_for(self, header: str) -> bool:
        name = PurePosixPath(header).name
        return any(rx.search(name) for rx in self.headers)

    def structs(self) -> dict:
        out = {}
        for d in self.declarations:
            if d.pattern is None:
                out.update(struct_members(d.text))
        return out


def _declarations(items, source: str, where: str) -> list:
    out, seen = [], set()
    for item in items or []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(item.get("text"), str):
            raise RulesError(f"{where}: a declaration needs an id and a text")
        if item["id"] in seen:
            raise RulesError(f"{where}: the declaration {item['id']!r} is given twice")
        seen.add(item["id"])
        if not all(isinstance(n, str) for n in item.get("provides") or ()):
            raise RulesError(f"{where}: the declaration {item['id']!r} provides a name that is no text (write true, false, null, "
                             "yes and no in quotes)")
        pattern = item.get("pattern")
        out.append(Declaration(id=item["id"], text=item["text"], provides=tuple(item.get("provides") or ()),
                               pattern=re.compile(pattern) if pattern else None, needs=tuple(item.get("needs") or ()),
                               always=bool(item.get("always")), source=source))
    return out


def _defines(items, where: str) -> list:
    """The entries of a table's ``defines`` (2026-12-01): macros of the firmware's own headers whose value a row
    reads as SIL_DEFINE_<name>, each with the default the stand-ins take when the firmware does not give it as a
    whole number, and what it is."""
    out = []
    for item in items or []:
        if (not isinstance(item, dict) or not isinstance(item.get("name"), str)
                or not re.fullmatch(r"[A-Za-z_]\w*", item["name"]) or isinstance(item.get("default"), bool)
                or not isinstance(item.get("default"), int) or item["default"] < 0):
            raise RulesError(f"{where}: an entry of defines needs a name and a default that is a whole number")
        out.append({"name": item["name"], "default": int(item["default"]), "about": str(item.get("about") or "")})
    return out


def _read_yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise RulesError(f"{path.name} cannot be read ({e})") from None
    if not isinstance(data, dict):
        raise RulesError(f"{path.name} is no table")
    return data


def load_table(sdk_or_path) -> Table:
    """The platform table of an SDK name (``dut/adapter_tables/<sdk>.yaml``) or of a path. Every row is checked
    (:func:`check_row`); RulesError for a table with a row or a declaration that is not accepted."""
    path = Path(sdk_or_path)
    if not path.suffix:
        path = TABLES_DIR / f"{sdk_or_path}.yaml"
    data = _read_yaml(path)
    if data.get("schema") != TABLE_SCHEMA:
        raise RulesError(f"{path.name} is not a table of the schema {TABLE_SCHEMA}")
    declarations = _declarations(data.get("declarations"), "platform", path.name)
    helpers = []
    for h in data.get("helpers") or []:
        if not isinstance(h, dict) or not isinstance(h.get("id"), str) or not isinstance(h.get("text"), str):
            raise RulesError(f"{path.name}: a helper needs an id and a text")
        helpers.append({"id": h["id"], "for": tuple(h.get("for") or ()), "text": h["text"],
                        "start": h.get("start") or "", "source": "platform"})
    try:
        rel = path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        rel = path.name
    table = Table(sdk=str(data.get("sdk") or path.stem), title=str(data.get("title") or path.stem), path=rel,
                  sha256=_sha256(path.read_bytes()), headers=[re.compile(h) for h in data.get("headers") or []],
                  pins=dict(data.get("pins") or {}), pin_events=list(data.get("pin_events") or []),
                  declarations=declarations, helpers=helpers, rows={},
                  can_events=list(data.get("can_events") or []), defines=_defines(data.get("defines"), path.name))
    _index_names(table)
    for entry in table.can_events:
        problem = _check_can_event(entry, table)
        if problem:
            raise RulesError(f"{path.name}: {problem}")
    for entry in table.pin_events:
        problem = _check_pin_event(entry, table)
        if problem:
            raise RulesError(f"{path.name}: {problem}")
    for item in data.get("functions") or []:
        row = dict(item, source="platform")
        problem = check_row(row, table)
        if problem:
            raise RulesError(f"{path.name}: {problem}")
        if row["name"] in table.rows:
            raise RulesError(f"{path.name}: the function {row['name']!r} has two rows")
        table.rows[row["name"]] = row
    for d in table.declarations:
        for need in d.needs:
            if table.declaration(need).pattern is not None:
                raise RulesError(f"{path.name}: the declaration {d.id!r} needs the pattern {need!r}; a need is a "
                                 "declaration without a pattern")
    return table


def _index_names(table: Table) -> None:
    names = set()
    for d in table.declarations:
        names |= set(d.provides) | (declared_names(d.text) if d.pattern is None else set())
    for h in table.helpers:
        names |= declared_names(h["text"])
    names |= {DEFINE_PREFIX + d["name"] for d in table.defines}
    table.names = names


def platform_tables() -> list:
    """Every platform table of dut/adapter_tables, in the order of their names."""
    return [load_table(p) for p in sorted(TABLES_DIR.glob("*.yaml"))]


def choose_table(missing_headers: Sequence[str], tables: Optional[Sequence[Table]] = None) -> Optional[Table]:
    """The platform table that stands in for the most of the missing vendor headers (at least one), or None."""
    best, best_count = None, 0
    for table in tables if tables is not None else platform_tables():
        count = sum(1 for h in missing_headers if table.stands_in_for(h))
        if count > best_count:
            best, best_count = table, count
    return best


def with_team_rows(table: Table, team_path) -> Table:
    """``table`` with the rows and declarations of the team table at ``team_path`` (when it exists) behind its own:
    a name of the platform table keeps its platform row. A team row is checked like a platform row; one that is not
    accepted, one marked ``wrong`` and a ``body`` row not marked ``right`` are kept out (``team["refused"]`` says
    why). RulesError for a team table of another SDK or another schema."""
    path = Path(team_path)
    merged = Table(**{k: (list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v)
                      for k, v in table.__dict__.items()})
    if not path.is_file():
        return merged
    data = _read_yaml(path)
    if data.get("schema") != TEAM_SCHEMA or str(data.get("sdk")) != table.sdk:
        raise RulesError(f"{path.name} is not a team table of the schema {TEAM_SCHEMA} for {table.sdk!r}")
    own = {d.id for d in table.declarations}
    for d in _declarations(data.get("declarations"), "team", path.name):
        if d.id not in own:
            merged.declarations.append(d)
    _index_names(merged)
    kept, refused = {}, {}
    for item in data.get("rows") or []:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        name = item["name"]
        if name in table.rows:
            continue
        review = item.get("review")
        row = dict(item, source="team")
        problem = check_row(row, merged)
        if problem:
            refused[name] = problem
        elif review not in REVIEW_MARKS:
            refused[name] = f"the row of {name} has no review mark ({', '.join(REVIEW_MARKS)})"
        elif review == "wrong":
            refused[name] = f"a person marked the row of {name} wrong"
        elif row["kind"] == "body" and review != "right":
            refused[name] = f"the body of {name} counts only when a person marked it right"
        else:
            kept[name] = row
    merged.rows.update(kept)
    merged.team = {"path": path.as_posix(), "sha256": _sha256(path.read_bytes()), "rows": sorted(kept),
                   "refused": refused}
    return merged


def team_table_path(folder, sdk: str) -> Path:
    """The team table of an SDK in ``folder`` (the app keeps them in runs/ui/adapter_rows)."""
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", str(sdk)):
        raise RulesError(f"{sdk!r} is no name of an SDK")
    return Path(folder) / f"{sdk}.yaml"


def _write_team_table(path: Path, sdk: str, declarations: list, rows: list) -> None:
    data = {"schema": TEAM_SCHEMA, "sdk": sdk,
            "note": "Rows people on this PC picked or checked on page 2 (bms_core/adapter_rules.py); not in git.",
            "declarations": declarations, "rows": sorted(rows, key=lambda r: r["name"])}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=False, width=118), encoding="utf-8",
                   newline="\n")
    tmp.replace(path)


def _team_data(path: Path, sdk: str) -> tuple:
    if not path.is_file():
        return [], []
    data = _read_yaml(path)
    if data.get("schema") != TEAM_SCHEMA or str(data.get("sdk")) != sdk:
        raise RulesError(f"{path.name} is not a team table of the schema {TEAM_SCHEMA} for {sdk!r}")
    return list(data.get("declarations") or []), [r for r in data.get("rows") or [] if isinstance(r, dict)]


def record_team_row(path, table: Table, row: dict, *, review: str, by: str, utc: str, origin: str = "picked") -> dict:
    """Keep ``row`` (the row of one function, as a platform table writes it) in the team table at ``path``, with its
    review mark, who gave it, when (``utc``, ISO 8601) and where it came from (``origin``: "picked" on page 2, or
    "model" for the body of one function a model wrote). A row of the same name is replaced. The row is checked
    against ``table`` first: RulesError when it is not accepted, when ``table`` has a row of that name itself, or for a
    review mark that is none of REVIEW_MARKS. Returns the row as kept."""
    if review not in REVIEW_MARKS:
        raise RulesError(f"the review mark {review!r} is none of {', '.join(REVIEW_MARKS)}")
    if not str(by).strip():
        raise RulesError("a team row needs the name of the person who gives it")
    name = row.get("name")
    if name in table.rows and table.rows[name].get("source") == "platform":
        raise RulesError(f"the platform table {table.sdk!r} has a row of {name} itself")
    kept = {k: v for k, v in row.items() if k not in ("source", "probe")}   # probes are the platform's only
    kept.update(review=review, by=str(by).strip(), utc=str(utc), origin=str(origin))
    problem = check_row(dict(kept, source="team"), table)
    if problem:
        raise RulesError(problem)
    target = Path(path)
    declarations, rows = _team_data(target, table.sdk)
    _write_team_table(target, table.sdk, declarations, [r for r in rows if r.get("name") != name] + [kept])
    return kept


def mark_team_row(path, sdk: str, name: str, *, review: str, by: str, utc: str) -> dict:
    """Give the team row of ``name`` a new review mark (who and when with it). RulesError without such a row."""
    if review not in REVIEW_MARKS:
        raise RulesError(f"the review mark {review!r} is none of {', '.join(REVIEW_MARKS)}")
    target = Path(path)
    declarations, rows = _team_data(target, sdk)
    for r in rows:
        if r.get("name") == name:
            r.update(review=review, by=str(by).strip(), utc=str(utc))
            _write_team_table(target, sdk, declarations, rows)
            return r
    raise RulesError(f"the team table {target.name} has no row of {name}")


def record_team_declaration(path, table: Table, *, ident: str, text: str, by: str, utc: str) -> dict:
    """Keep a declaration of the team (C text: typedefs, structs, enums, #defines, prototypes) in the team table at
    ``path`` under ``ident``, for names of a firmware that no declaration of the platform table gives. It provides
    every name its text declares. RulesError for an id of the platform table, a text that is not ASCII, that includes
    or defines a function, or that declares a name the platform table declares already."""
    ident = str(ident).strip()
    if not re.fullmatch(r"[A-Za-z_]\w*", ident):
        raise RulesError(f"{ident!r} is no id of a declaration")
    if any(d.id == ident and d.source == "platform" for d in table.declarations):
        raise RulesError(f"the platform table {table.sdk!r} has a declaration {ident!r} itself")
    body = str(text or "").replace("\r\n", "\n").strip("\n") + "\n"
    if not body.strip() or not body.isascii():
        raise RulesError("a declaration of the team is ASCII C text")
    code = _without_comments(body)
    if re.search(r"#\s*(include|pragma)|__pragma|_Pragma", code):
        raise RulesError("a declaration of the team includes nothing and has no #pragma")
    if re.search(r"\)\s*\{", code):
        raise RulesError("a declaration of the team defines no function: a stand-in is a row of the table")
    provides = sorted(declared_names(body))
    if not provides:
        raise RulesError("the text declares no name")
    platform = {n for d in table.declarations if d.source == "platform" for n in d.provides} | \
        {n for d in table.declarations if d.source == "platform" and d.pattern is None for n in declared_names(d.text)}
    clash = sorted(set(provides) & platform)
    if clash:
        raise RulesError(f"the platform table {table.sdk!r} declares {clash[0]} already")
    if not str(by).strip():
        raise RulesError("a declaration of the team needs the name of the person who gives it")
    target = Path(path)
    declarations, rows = _team_data(target, table.sdk)
    kept = {"id": ident, "provides": provides, "text": body, "by": str(by).strip(), "utc": str(utc)}
    _write_team_table(target, table.sdk, [d for d in declarations if d.get("id") != ident] + [kept], rows)
    return kept


def suggest_row(table: Table, prototype: str, kind: str, op: Optional[str] = None) -> dict:
    """A row for a function the tables lack, from its prototype and what it does: the fields of a platform row of the
    same kind and operation whose parameters have the same types in the same order, with the parameter names of the
    function; else the fields of the first platform row of that operation, for a person to edit. A ``constant``
    returns the value a platform row returns for the same type. Nothing is kept: record_team_row keeps a row."""
    sig = parse_prototype(prototype)
    row = {"name": sig["name"], "prototype": " ".join(str(prototype).split()), "kind": kind}
    if op:
        row["op"] = op
    same = [r for r in table.rows.values() if r["source"] == "platform" and r["kind"] == kind and r.get("op") == op]

    def types(s: dict) -> list:
        return [" ".join(p["type"].replace("const", " ").split()) for p in s["params"]]

    def rename(value, names: dict):
        if isinstance(value, list):
            return [rename(v, names) for v in value]
        out = str(value)
        for old, new in names.items():
            out = re.sub(rf"(?<![\w.>]){re.escape(old)}\b", new, out)
        return out

    match = None
    for r in same:
        rs = parse_prototype(r["prototype"])
        if types(rs) == types(sig):
            match = (r, {p["name"]: q["name"] for p, q in zip(rs["params"], sig["params"])})
            break
    if match is None and same and kind != "constant":
        match = (same[0], {})                     # an operation: its fields to edit; a constant takes its type below
    if match is not None:
        r, names = match
        spec, _problem = _fields(r)
        for f in sorted({x for need in spec[0] for x in need.split("|")} | set(spec[1])):
            if f in r and f != "probe":
                row[f] = rename(r[f], names)
        row["needs"] = list(r.get("needs") or [])
    if kind == "constant" and sig["returns"] != "void" and "returns" not in row:
        known = [r for r in table.rows.values() if r["kind"] == "constant" and r.get("returns")
                 and parse_prototype(r["prototype"])["returns"] == sig["returns"]]
        if known:
            row["returns"] = known[0]["returns"]
            row["needs"] = list(known[0].get("needs") or [])
    return row


# ------------------------------------------------------------------------------------------------ the check of a row
def _fields(row: dict) -> tuple:
    kind, op = row.get("kind"), row.get("op")
    if kind not in KIND_OPS:
        return None, f"the row of {row.get('name')} has the kind {kind!r}; the kinds are {', '.join(KIND_OPS)}"
    ops = KIND_OPS[kind]
    if op not in ops:
        names = ", ".join(str(o) for o in ops if o) or "none"
        return None, f"the row of {row.get('name')} has the operation {op!r}; {kind} has {names}"
    return ops[op], None


def check_row(row: dict, table: Table) -> Optional[str]:
    """None when a row may generate a stand-in, else one sentence: a field it lacks or does not know, a prototype that
    cannot be read, or an expression that names something besides the function's parameters, the names of the table,
    the words of C, the constants of sim_mcu and the placeholder of its operation (a word of the contract or a call of
    a platform part is never accepted)."""
    name = row.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_]\w*", name):
        return f"a row has the name {name!r}"
    spec, problem = _fields(row)
    if problem:
        return problem
    required, optional = spec
    try:
        sig = parse_prototype(row.get("prototype", ""))
    except RulesError as e:
        return f"the row of {name}: {e}"
    if sig["name"] != name:
        return f"the row of {name} has the prototype of {sig['name']}"
    given = set(row) - ROW_KEYS - {"source"}
    allowed_fields = {f for r in required for f in r.split("|")} | set(optional)
    for r in required:
        if not any(f in row for f in r.split("|")):
            if (sig["returns"] == "void" and set(r.split("|")) <= RESULT_FIELDS
                    and row.get("op") in CAN_OPS | SERIAL_OPS | I2C_OPS):
                continue                         # a function that returns nothing gives no result (2026-12-01)
            return f"the row of {name} lacks {' or '.join(r.split('|'))}"
    unknown = sorted(given - allowed_fields)
    if unknown:
        return f"the row of {name} has the field {unknown[0]!r}, which {row['kind']}/{row.get('op')} does not take"
    if "headers" in row:
        heads = row["headers"]
        if not isinstance(heads, list) or not heads or not all(isinstance(h, str) for h in heads):
            return f"the row of {name}: headers is a list of patterns of header names"
        for h in heads:
            try:
                re.compile(h)
            except re.error as e:
                return f"the row of {name}: the header pattern {h!r} is not accepted ({e})"
    if "slot" in row and row["slot"] not in LIBRARY_SLOTS:
        return f"the row of {name} has the slot {row['slot']!r}, which page 2 does not have"
    void = sig["returns"] == "void"
    if (not void and (row["kind"] == "constant" or row.get("op") in ("call", "can_call") + VALUE_OPS)
            and "returns" not in row):
        return f"the row of {name} returns {sig['returns']} and gives no value (returns)"
    if not void and row.get("requires") and "error" not in row and row.get("op") not in ("bus_read", "bus_write"):
        return f"the row of {name} has requirements and no value for when one fails (error)"
    if row["kind"] == "body":
        return _check_body(row, sig)
    words = {p["name"] for p in sig["params"]} | table.names | C_WORDS | PART_WORDS | PLACEHOLDERS.get(row.get("op"), set())
    helpers = {n for h in table.helpers for n in declared_names(h["text"])}
    for f in EXPRESSION_FIELDS + LVALUE_FIELDS + STATEMENT_FIELDS + HELPER_FIELDS + FIRMWARE_FIELDS:
        if f not in row:
            continue
        values = row[f] if isinstance(row[f], list) else [row[f]]
        if f in ("requires", "sets") and not isinstance(row[f], list):
            return f"the row of {name}: {f} is a list"
        for value in values:
            text = str(value)
            if re.search(r"[;{}]|\"|'|#", text):
                return f"the row of {name}: {f} {text!r} is not one expression"
            if FORBIDDEN_WORDS.search(text):
                return (f"the row of {name}: {f} {text!r} names {FORBIDDEN_WORDS.search(text).group(1)}, which a row "
                        "never names")
            if f in HELPER_FIELDS:
                if text not in helpers:
                    return f"the row of {name}: {f} {text!r} is no helper of the table"
                continue
            if f in FIRMWARE_FIELDS:
                if not re.fullmatch(r"\s*[A-Za-z_]\w*\s*", text):
                    return f"the row of {name}: {f} {text!r} is no name of a function"
                continue
            if f == "sets" and not re.fullmatch(r"\s*[A-Za-z_][\w.\->\[\] ]*?\s=\s[^=].*", text):
                return f"the row of {name}: sets {text!r} is not one assignment"
            if f == "store" and not re.fullmatch(r"\s*[A-Za-z_][\w.\->\[\] ]*\s*", text):
                return f"the row of {name}: store {text!r} is no place to keep a value"
            extra = helpers if f == "call" else set()
            unknown = sorted(identifiers(text) - words - extra)
            if unknown:
                return (f"the row of {name}: {f} {text!r} names {unknown[0]}, which is neither a parameter of {name} "
                        "nor a name of the table")
    return None


def _check_body(row: dict, sig: dict) -> Optional[str]:
    body = str(row.get("body") or "")
    if not body.strip() or not body.isascii():
        return f"the body of {row['name']} is empty or not ASCII"
    code = _without_comments(body)
    if re.search(r"#\s*(include|pragma|define)|__pragma|_Pragma", code):
        return f"the body of {row['name']} has a preprocessor line"
    hit = re.search(r"\b(thresholds|delays|max_group_voltage_v|min_group_voltage_v|pack_current_a|temperature_c|"
                    r"count_in|tripped_in|count_out|tripped_out|bms_dut_\w+|VGauge_\w+|VAfeCore_\w+)\b", code)
    if hit:
        return f"the body of {row['name']} names {hit.group(1)}, which a row never names"
    if re.search(r"\b(system|popen|_popen|fopen|freopen|malloc|calloc|realloc|free|printf|puts|getenv)\s*\(", code):
        return f"the body of {row['name']} calls something a stand-in never calls"
    if re.search(r"\bstatic\b", code):
        return f"the body of {row['name']} keeps a state of its own (static); a stand-in keeps none"
    if sig["returns"] != "void" and not re.search(r"\breturn\b", code):
        return f"the body of {row['name']} returns {sig['returns']} and has no return"
    return None


#: the request for the body of one function the tables lack (page 2, "its C body"): what a model is asked with
BODY_SYSTEM = ("You write the C body of one stand-in function of a microcontroller's vendor library, for a platform that "
               "runs battery management firmware on a PC. You answer only through the structured output.")
BODY_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["body"],
               "properties": {"body": {"type": "string", "description": "The statements between the braces of the function, "
                                                                        "without its signature."}}}


def body_request(table: Table, prototype: str, places: Sequence[str], texts: Mapping[str, str]) -> str:
    """The request for the body of one function the tables lack: its prototype, the lines of the firmware around up to
    six of its calls (``places`` "path:line"), the headers of the two platform parts it may call and the rules a body
    keeps (check_row checks the answer). This text is what is sent, nothing else."""
    sig = parse_prototype(prototype)
    shown = []
    for place in list(places)[:6]:
        path, _, number = str(place).rpartition(":")
        rows = str(texts.get(path) or "").splitlines()
        k = int(number) - 1 if number.isdigit() else -1
        if 0 <= k < len(rows):
            shown.append(f"{path}, lines {max(0, k - 3) + 1} to {min(len(rows), k + 4)}:\n"
                         + "\n".join(rows[max(0, k - 3):k + 4]))
    parts = ROOT / "dut" / "parts"
    return "\n\n".join([
        f"Write the body of this stand-in function of the {table.title}:\n\n{' '.join(str(prototype).split())}",
        "The firmware calls it here:\n\n" + ("\n\n".join(shown) or "(no place is known)"),
        "Rules. The body uses only the parameters of the function, the functions and constants of the two platform parts "
        "below and C; no other function of the firmware or of the vendor library. It keeps no state of its own: no "
        "static variable. It compares no measurement, threshold or delay of the battery pack and decides no protection: "
        "it moves its arguments to a platform part (the level of a pin, the time of the MCU, the bytes of a transfer to "
        "the gauge at its 7-bit address 0x0B) or returns a fixed value. It is ASCII C that MSVC compiles with /W4 /WX: "
        "cast every unused parameter to void and every conversion that loses data. Give the statements between the "
        f"braces only. The function {'returns nothing' if sig['returns'] == 'void' else 'returns ' + sig['returns']}.",
        "Platform part sim_mcu (sim_mcu.h):\n\n" + (parts / "sim_mcu" / "sim_mcu.h").read_text(encoding="utf-8"),
        "Platform part gauge_smbus (gauge_smbus.h):\n\n" + (parts / "gauge_smbus" / "gauge_smbus.h").read_text(encoding="utf-8"),
    ])


#: the request for the blanks of the frame table of page 2 (2026-11-28): what a model is asked with
FRAMES_SYSTEM = ("You fill the blanks of the frame table of a platform that runs battery management firmware on a PC: "
                 "where in which CAN frame the firmware finds a measured value, and which bit of a frame the firmware "
                 "sends opens a path or cuts its supply. You answer only through the structured output.")
_ID = {"type": "string", "description": "the identifier of the frame, hexadecimal like 0x100"}
_WHY = {"type": "string", "description": "the lines of the firmware that show it, in a few words"}
FRAMES_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["values", "frames", "signals"],
    "properties": {
        "values": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["row", "id", "where", "factor", "offset", "why"],
            "properties": {"row": {"type": "string", "enum": ["Current_A", "MaxCell_V", "MinCell_V", "Voltage_V",
                                                              "Temperature_C"]},
                           "id": _ID,
                           "where": {"type": "string", "description": "byte <n>, byte <n> bits <k>-<l> or bytes <n>-<m> "
                                                                      "little|big, then signed when it is signed"},
                           "factor": {"type": "number", "description": "raw = value * factor + offset, the value in A, V "
                                                                       "or degC"},
                           "offset": {"type": "number"}, "why": _WHY}}},
        "frames": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "bytes", "counter", "checksum", "why"],
            "properties": {"id": _ID, "bytes": {"type": "integer", "minimum": 1, "maximum": 8},
                           "counter": {"type": "string", "description": "the place of a counter the firmware checks "
                                                                        "(byte <n> bits <k>-<l>), or empty"},
                           "checksum": {"type": "string", "description": "byte <n> := crc8 <polynomial> init <x> xor <y>, "
                                                                         "or := sum8, or := xor8; empty without one"},
                           "why": _WHY}}},
        "signals": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["row", "id", "where", "is", "why"],
            "properties": {"row": {"type": "string", "enum": ["CHG_SWITCH", "DSG_SWITCH", "MCU_Power_off"]},
                           "id": _ID, "where": {"type": "string", "description": "byte <n>, byte <n> bit <k> or byte <n> "
                                                                                  "bits <k>-<l>"},
                           "is": {"type": "integer", "minimum": 0, "description": "the value there that closes the path "
                                                                                   "(or cuts the supply)"},
                           "why": _WHY}}},
    }}


def frames_request(blanks: Mapping, frames: Sequence[dict], texts: Mapping[str, str]) -> str:
    """The request for the blanks of the frame table (page 2): the empty rows, the frames the scan found, the lines of
    the firmware around their places (3 before and after) and the definitions of the functions a received frame is
    checked with. This text is what is sent, nothing else."""
    places, functions = [], set()
    for f in frames:
        places.append(f["where"])
        places += [x["where"] for x in f.get("fields") or []]
        if f.get("counter"):
            places.append(f["counter"]["where"])
        if f.get("checksum"):
            places.append(f["checksum"]["where"])
            functions.add(f["checksum"]["function"])
    shown, seen = [], set()
    for place in places:
        path, _, number = str(place).rpartition(":")
        rows = str(texts.get(path) or "").splitlines()
        k = int(number) - 1 if number.isdigit() else -1
        if 0 <= k < len(rows) and (path, k) not in seen:
            seen.add((path, k))
            shown.append(f"{path}, lines {max(0, k - 3) + 1} to {min(len(rows), k + 4)}:\n" + "\n".join(rows[max(0, k - 3):k + 4]))
    for name in sorted(functions):
        for path, text in sorted(texts.items()):
            rows = text.splitlines()
            k = next((i for i, r in enumerate(rows) if re.match(rf"\s*(static\s+)?[\w\s\*]+\b{re.escape(name)}\s*\(", r)
                      and not r.rstrip().endswith(";")), None)
            if k is not None:
                shown.append(f"{path}, the function {name} (lines {k + 1} to {min(len(rows), k + 30)}):\n"
                             + "\n".join(rows[k:k + 30]))
                break
    found = []
    for f in frames:
        ident = "?" if f.get("id") is None else (f"0x{f['id']:X}")
        found.append(f"- the firmware {f['direction']} {ident} ({f['where']}): "
                     + "; ".join(f"{x['kind']} at bit {x['first']}, {x['length']} bit(s), {x.get('variable') or 'no variable'}"
                                 for x in f.get("fields") or []) or "- (no frame was found)")
    return "\n\n".join([
        "Fill these empty rows of the frame table, from the C code of the firmware below:\n"
        + "\n".join(f"- value {r}" for r in blanks.get("values") or []) + ("\n" if blanks.get("values") else "")
        + "\n".join(f"- signal {r}" for r in blanks.get("signals") or []) + ("\n" if blanks.get("signals") else "")
        + "\n".join(f"- frame {i}: its length, counter and checksum" for i in blanks.get("frames") or []),
        "What the values are: Current_A the pack current in A (+ while charging), MaxCell_V and MinCell_V the highest and "
        "the lowest cell voltage in V, Voltage_V the stack voltage in V, Temperature_C the temperature in degC. A field "
        "holds raw = value * factor + offset; give factor and offset in those units. The signals: CHG_SWITCH a bit of a "
        "frame the firmware sends that closes the charge path, DSG_SWITCH the same for the discharge path, MCU_Power_off a "
        "field whose value asks a power node to cut the supply of the MCU; \"is\" is the value that closes (or cuts).",
        "Rules. Answer only what the code shows and leave a row out when it does not show it. Bytes are counted from 0, "
        "bits of a byte from 0 (the least significant). You translate places and units; you decide nothing about the "
        "protection of the pack.",
        "What a scan of the code found:\n" + "\n".join(found),
        "The firmware there:\n\n" + ("\n\n".join(shown) or "(no place is known)"),
    ])


def frames_answer(answer: Mapping, blanks: Mapping) -> tuple:
    """(cells, dropped) of an answer to frames_request: the entries for rows that were blank and whose places the
    board language takes, and one sentence for each entry left out."""
    from bms_core import adapter_board as ab
    cells: dict = {"values": {}, "frames": {}, "signals": {}}
    dropped = []

    def ident(text) -> Optional[int]:
        try:
            v = int(str(text).strip(), 0)
        except ValueError:
            return None
        return v if 0 <= v <= 0x1FFFFFFF else None

    for e in answer.get("values") or []:
        problem = (None if e.get("row") in (blanks.get("values") or []) else f"the row {e.get('row')} was not blank")
        problem = problem or (None if ident(e.get("id")) is not None else f"{e.get('id')!r} is no identifier")
        problem = problem or ab.field_where_problem(str(e.get("where") or ""))
        factor, offset = e.get("factor"), e.get("offset")
        if not problem and not (isinstance(factor, (int, float)) and math.isfinite(factor) and factor != 0
                                and isinstance(offset, (int, float)) and math.isfinite(offset)):
            problem = "the factor is 0 or a number is not finite"
        if problem:
            dropped.append(f"value {e.get('row')}: {problem}")
        else:
            cells["values"][e["row"]] = {"id": f"0x{ident(e['id']):X}", "where": " ".join(str(e["where"]).split()),
                                         "factor": float(factor), "offset": float(offset), "why": str(e.get("why") or "")}
    for e in answer.get("frames") or []:
        key = ident(e.get("id"))
        counter, checksum = str(e.get("counter") or "").strip(), str(e.get("checksum") or "").strip()
        place, _, algo = checksum.partition(":=")
        problem = None if key is not None and f"0x{key:X}" in (blanks.get("frames") or []) else f"the frame {e.get('id')} was not asked for"
        problem = problem or (ab.field_where_problem(counter) if counter else None)
        if not problem and checksum and (ab.field_where_problem(place.strip()) or not ab._CHECKSUM.match(" ".join(algo.split()))):
            problem = f"{checksum!r} is no checksum (byte <n> := crc8 <polynomial> init <x> xor <y>, sum8 or xor8)"
        if problem:
            dropped.append(f"frame {e.get('id')}: {problem}")
        else:
            cells["frames"][f"0x{key:X}"] = {"bytes": int(e.get("bytes") or 8), "counter": counter,
                                              "checksum_byte": " ".join(place.split()), "checksum": " ".join(algo.split()),
                                              "why": str(e.get("why") or "")}
    for e in answer.get("signals") or []:
        problem = (None if e.get("row") in (blanks.get("signals") or []) else f"the row {e.get('row')} was not blank")
        problem = problem or (None if ident(e.get("id")) is not None else f"{e.get('id')!r} is no identifier")
        problem = problem or ab.signal_where_problem(str(e.get("where") or ""), int(e.get("is") or 0))
        if problem:
            dropped.append(f"signal {e.get('row')}: {problem}")
        else:
            cells["signals"][e["row"]] = {"id": f"0x{ident(e['id']):X}", "where": " ".join(str(e["where"]).split()),
                                          "is": int(e.get("is") or 0), "why": str(e.get("why") or "")}
    return cells, dropped


# ------------------------------------------------------------------------------------------------ resolution
@dataclass
class Resolution:
    """What a firmware needs and what the tables give for it. ``red`` lists every name without an answer."""
    table: Table
    headers: list                  # [{"name", "standin"}]
    functions: list                # [{"name", "calls", "where", "source", "kind", "op", "declaration"}]
    names: list                    # [{"name", "what", "uses", "where", "source", "declaration"}]
    members: list                  # [{"type", "member", "uses", "ok"}]
    red: list                      # [{"what", "name", "where", "why"}]
    instances: dict = field(default_factory=dict)   # pattern declaration id -> sorted names

    def summary(self) -> dict:
        return {"sdk": self.table.sdk, "table": {"path": self.table.path, "sha256": self.table.sha256},
                "team": None if self.table.team is None else {k: self.table.team[k] for k in ("path", "sha256", "rows")},
                "headers": self.headers, "functions": self.functions, "names": self.names, "members": self.members,
                "red": self.red}


def resolve(needs: dict, table: Table) -> Resolution:
    """Look every name of ``needs`` (bms_core.adapter_surface.library_needs) up in ``table`` (a platform table,
    with_team_rows for the team's rows behind it)."""
    red = []
    headers = []
    for h in needs.get("missing_headers") or []:
        ok = table.stands_in_for(h)
        headers.append({"name": h, "standin": ok})
        if not ok:
            red.append({"what": "header", "name": h, "where": [],
                        "why": f"the table {table.sdk!r} stands in for no header of that name"})
    instances: dict = {}

    def note_instance(d: Declaration, name: str) -> None:
        if d.pattern is not None:
            instances.setdefault(d.id, set()).add(name)

    functions = []
    missing = [PurePosixPath(h).name for h in needs.get("missing_headers") or []]
    for f in needs.get("functions") or []:
        name = f["name"]
        row = table.rows.get(name)
        not_here = None
        if row is not None and row.get("headers") and not any(re.search(p, h) for p in row["headers"] for h in missing):
            not_here = (f"the row of the table {table.sdk!r} is for firmware with a header like "
                        f"{' or '.join(row['headers'])} only; {row.get('note') or 'this one is not covered'}")
            row = None
        decl = None if row else table.declaration_for(name)
        entry = {"name": name, "calls": f.get("calls", 0), "where": list(f.get("where") or []),
                 "source": row["source"] if row else (decl.source if decl else None),
                 "kind": row["kind"] if row else ("declaration" if decl else None),
                 "op": row.get("op") if row else None, "declaration": decl.id if decl else None}
        if decl:
            note_instance(decl, name)
        if row is None and decl is None:
            why = (not_here or (table.team or {}).get("refused", {}).get(name)
                   or f"no row of the table {table.sdk!r} or of the team")
            red.append({"what": "function", "name": name, "where": entry["where"], "why": why})
        functions.append(entry)
    names = []
    for what, key in (("type", "types"), ("identifier", "identifiers")):
        for n in needs.get(key) or []:
            decl = table.declaration_for(n["name"])
            if decl:
                note_instance(decl, n["name"])
            else:
                red.append({"what": what, "name": n["name"], "where": list(n.get("where") or []),
                            "why": f"no declaration of the table {table.sdk!r} gives it"})
            names.append({"name": n["name"], "what": what, "uses": n.get("uses", 0), "where": list(n.get("where") or []),
                          "source": decl.source if decl else None, "declaration": decl.id if decl else None})
    structs = table.structs()
    members = []
    for m in needs.get("members") or []:
        ok = m["member"] in structs.get(m["type"], ())
        members.append({"type": m["type"], "member": m["member"], "uses": m.get("uses", 0), "ok": ok})
        if not ok and table.declaration_for(m["type"]) is not None:
            red.append({"what": "member", "name": f"{m['type']}.{m['member']}", "where": [],
                        "why": f"the declaration of {m['type']} in the table {table.sdk!r} has no member {m['member']}"})
    return Resolution(table=table, headers=headers, functions=functions, names=names, members=members, red=red,
                      instances={k: sorted(v) for k, v in instances.items()})


# ------------------------------------------------------------------------------------------------ generation
def _declaration_order(res: Resolution) -> list:
    """[(Declaration, [names] or None)] in the order they are written: the needs of a declaration before it, else
    the order of the table."""
    table = res.table
    wanted = {d.id for d in table.declarations if d.always}
    for f in res.functions:
        row = table.rows.get(f["name"])
        if row:
            wanted |= set(row.get("needs") or ())
        if f["declaration"]:
            wanted.add(f["declaration"])
    wanted |= {n["declaration"] for n in res.names if n["declaration"]}
    wanted |= set(res.instances)
    order, done = [], set()

    def visit(ident: str, trail: tuple) -> None:
        if ident in done:
            return
        if ident in trail:
            raise RulesError(f"the declarations {' -> '.join(trail + (ident,))} of the table {table.sdk!r} need each other")
        d = table.declaration(ident)
        for need in d.needs:
            visit(need, trail + (ident,))
        done.add(ident)
        order.append((d, res.instances.get(ident) if d.pattern is not None else None))

    for d in table.declarations:
        if d.id in wanted:
            visit(d.id, ())
    return order


def _guard(path: str) -> str:
    return "SIL_" + re.sub(r"[^A-Za-z0-9]", "_", path).upper() + "_"


def _comment(text: str, width: int = 112) -> str:
    """A C block comment of ``text``, wrapped, with an empty line after it."""
    import textwrap
    return "/*\n" + "".join(f" * {line}\n" for line in textwrap.wrap(text, width)) + " */\n"


def _indent(text: str, by: str = "") -> str:
    return "".join((by + line).rstrip() + "\n" for line in text.rstrip("\n").splitlines())


def _rows_used(res: Resolution) -> list:
    return [res.table.rows[f["name"]] for f in res.functions if f["name"] in res.table.rows]


def _helpers_used(res: Resolution, declarations: Sequence[str]) -> list:
    used_rows = {r["name"] for r in _rows_used(res)}
    return [h for h in res.table.helpers if set(h["for"]) & (set(declarations) | used_rows)]


#: the keys of an entry of a table's pin_events; ``before`` (2026-12-01): a call of a function of the helper the
#: entry names that runs first for every edge, notes which pin it was for a library that asks the MCU that, and
#: gives 0 when the MCU would call nothing
PIN_EVENT_KEYS = frozenset({"header", "rising", "falling", "any", "argument", "firmware", "helper", "before"})


def _check_before(before, table: Table, words: frozenset, where: str, helper: Optional[str] = None) -> Optional[str]:
    """None when ``before`` of an entry of pin_events or can_events is one call of a function of a helper of the
    table (of ``helper`` when given) whose arguments name only ``words`` and the names of the table."""
    text = str(before)
    m = re.fullmatch(r"\s*([A-Za-z_]\w*)\s*\((.*)\)\s*", text, re.S)
    if not m or re.search(r"[;{}]|\"|'|#", text):
        return f"before {text!r} of {where} is not one call"
    if FORBIDDEN_WORDS.search(text):
        return f"before {text!r} of {where} names {FORBIDDEN_WORDS.search(text).group(1)}"
    helpers = [h for h in table.helpers if helper is None or h["id"] == helper]
    if m.group(1) not in {n for h in helpers for n in declared_names(h["text"])}:
        return f"before {text!r} of {where} calls no function of " + (f"the helper {helper!r}" if helper else
                                                                     "a helper of the table")
    names = sorted(identifiers(m.group(2)) - table.names - C_WORDS - PART_WORDS - words)
    if names:
        return f"before {text!r} of {where} names {names[0]}, which is no name of the table nor of the event"
    return None


def _check_pin_event(entry, table: Table) -> Optional[str]:
    """None when an entry of a table's pin_events may generate code, else one sentence (2026-12-01)."""
    if not isinstance(entry, dict):
        return "an entry of pin_events is no map"
    unknown = sorted(set(entry) - PIN_EVENT_KEYS)
    if unknown:
        return f"an entry of pin_events has the key {unknown[0]!r}"
    if entry.get("before") is None:
        return None
    if not entry.get("helper"):
        return "before of pin_events needs the helper of the table that has its function (helper)"
    return _check_before(entry["before"], table, EVENT_WORDS, "pin_events", entry["helper"])


def _pin_event(res: Resolution, firmware_functions: set, helpers: Sequence[dict]) -> Optional[dict]:
    """The entry of the table's pin_events for this firmware, with the calls it makes ({"rising", "falling",
    "any"}: [C call]); None when a pin edge calls nothing."""
    names = [h["name"] for h in res.headers]
    helper_ids = {h["id"] for h in helpers}
    for entry in res.table.pin_events:
        if not any(re.search(entry.get("header", ".*"), PurePosixPath(n).name) for n in names):
            continue
        if entry.get("helper") and entry["helper"] not in helper_ids:
            return None
        calls = {}
        for edge in ("rising", "falling", "any"):
            fn = entry.get(edge)
            if not fn:
                continue
            if entry.get("firmware") and fn not in firmware_functions:
                continue
            calls[edge] = f"{fn}({entry.get('argument', 'port, pin, edge')})"
        return {"calls": calls, "entry": entry}
    return None


#: the events of a CAN controller (sim_can) a table's can_events may call a function of the firmware for, and the
#: words such a call may use besides the names of its table
CAN_EVENT_KINDS = {"rx_fifo0": "SIM_CAN_EVENT_RX_FIFO0", "rx_fifo1": "SIM_CAN_EVENT_RX_FIFO1",
                   "tx_done": "SIM_CAN_EVENT_TX_DONE"}
CAN_EVENT_WORDS = frozenset({"handle", "flags", "controller"})


def _check_can_event(entry, table: Table) -> Optional[str]:
    """None when an entry of a table's can_events may generate code, else one sentence."""
    if not isinstance(entry, dict):
        return "an entry of can_events is no map"
    unknown = sorted(set(entry) - {"header", "firmware", "controllers", "count_from", "before", *CAN_EVENT_KINDS})
    if unknown:
        return f"an entry of can_events has the key {unknown[0]!r}"
    if entry.get("count_from", 1) not in (0, 1):
        return f"count_from of can_events is {entry['count_from']!r}; the controllers are counted from 0 or 1"
    try:
        re.compile(str(entry.get("header", ".*")))
    except re.error as e:
        return f"the header pattern {entry.get('header')!r} of can_events is not accepted ({e})"
    if "controllers" in entry:
        try:
            groups = re.compile(str(entry["controllers"])).groups
        except re.error as e:
            return f"the controllers pattern {entry['controllers']!r} of can_events is not accepted ({e})"
        if groups != 1:
            return (f"the controllers pattern {entry['controllers']!r} of can_events has {groups} groups; it has one, the "
                    "number of the controller (counted from 1, or from count_from)")
    for kind in CAN_EVENT_KINDS:
        call = entry.get(kind)
        if call is None:
            continue
        m = re.fullmatch(r"\s*([A-Za-z_]\w*)\s*\((.*)\)\s*", str(call), re.S)
        if not m or re.search(r"[;{}]|\"|'|#", str(call)):
            return f"can_events {kind} {call!r} is not one call"
        if FORBIDDEN_WORDS.search(str(call)):
            return f"can_events {kind} {call!r} names {FORBIDDEN_WORDS.search(str(call)).group(1)}"
        names = sorted(identifiers(m.group(2)) - table.names - C_WORDS - PART_WORDS - CAN_EVENT_WORDS)
        if names:
            return (f"can_events {kind} {call!r} names {names[0]}, which is neither a name of the table nor "
                    "handle, flags or controller")
    if entry.get("before") is not None:          # a call of a helper of the table first (2026-12-01)
        return _check_before(entry["before"], table, CAN_EVENT_WORDS, "can_events")
    return None


def _can_events_entry(res: Resolution) -> Optional[dict]:
    """The first entry of the table's can_events whose header pattern matches a header the firmware misses."""
    names = [PurePosixPath(h["name"]).name for h in res.headers]
    for entry in res.table.can_events:
        if any(re.search(entry.get("header", ".*"), n) for n in names):
            return entry
    return None


def _can_event(res: Resolution, firmware_functions: set) -> Optional[dict]:
    """The entry of the table's can_events for this firmware with the calls it makes ({kind: C call}); None when no
    entry fits its headers."""
    entry = _can_events_entry(res)
    if entry is None:
        return None
    calls = {}
    for kind in CAN_EVENT_KINDS:
        call = entry.get(kind)
        if not call:
            continue
        if entry.get("firmware") and str(call).split("(", 1)[0].strip() not in firmware_functions:
            continue
        calls[kind] = str(call).strip()
    return {"calls": calls, "entry": entry}


def can_controllers(res: Resolution) -> list:
    """The CAN controllers the firmware names, by the ``controllers`` pattern of the table's can_events entry for its
    headers (page 2 names the controllers of the CAN lines and of the frames with it): [{"controller" (of sim_can,
    from 0), "name", "where"}] in the order of the controllers; [] without such an entry or pattern."""
    entry = _can_events_entry(res) or {}
    pattern, first = entry.get("controllers"), int(entry.get("count_from", 1))
    if not pattern:
        return []
    found = {}
    for n in res.names:
        m = re.fullmatch(str(pattern), n["name"])
        if m and n["declaration"]:
            c = int(m.group(1)) - first
            found[c] = {"controller": c, "name": n["name"], "where": list(n["where"])}
    return [found[c] for c in sorted(found)]


def frame_arguments(res: Resolution) -> tuple:
    """({function: (header at, data at)} of the rows that send one frame, the same of the rows that take one): the
    positions of the header (the parameter whose identifier a row reads or sets) and of the data in the prototype."""
    sends, receives = {}, {}
    for f in res.functions:
        row = res.table.rows.get(f["name"])
        if not row or row.get("op") not in ("can_send", "can_receive"):
            continue
        params = [p["name"] for p in parse_prototype(row["prototype"])["params"]]
        # the header: the parameter the identifier is read from (a send) or set in (a receive)
        said = str(row.get("id") or "") or " ".join(s for s in row.get("sets") or [] if re.search(r"->\s*\w*Id", s))
        header = next((p for p in params if re.search(rf"\b{re.escape(p)}\s*->", said)), None)
        data = str(row.get("data") or "").strip()
        if header in params and data in params:
            (sends if row["op"] == "can_send" else receives)[f["name"]] = (params.index(header), params.index(data))
    return sends, receives


def frame_scan(res: Resolution, texts: Mapping[str, str], root, *, clang, defines: Sequence[str] = (),
               left_out: Sequence[str] = ()) -> dict:
    """The CAN frames the firmware in ``root`` sends and receives (bms_core.adapter_split.frame_scan), read with the
    stand-in headers of this resolution, for the frame table of page 2; {"frames": []} when its rows send and take
    no frame. A resolution with red names is not read (the stand-ins would not be complete)."""
    from bms_core import adapter_split
    sends, receives = frame_arguments(res)
    if res.red or not (sends or receives):
        return {"frames": [], "read": [], "failed": [], "seconds": 0.0}
    root = Path(root)
    sources = [p for p in sorted(texts) if p.lower().endswith(".c") and p not in set(left_out)]
    with tempfile.TemporaryDirectory(prefix="bms_frames_") as tmp:
        for f in standin_files(res, texts):
            target = Path(tmp) / f["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f["content"], encoding="ascii", newline="\n")
        include_dirs = sorted({(root / p).parent for p in texts if p.lower().endswith(".h")}) + [Path(tmp)]
        return adapter_split.frame_scan(clang, root, sources, include_dirs, list(defines), sends, receives)


def _can_event_text(event: Optional[dict]) -> str:
    """sil_can_event (the handler of sim_can's events: the callbacks of the firmware) and SilSdk_CanEvents."""
    calls = (event or {}).get("calls") or {}
    before = str(((event or {}).get("entry") or {}).get("before") or "").strip()
    used = identifiers(" ".join(calls.values()) + " " + before)
    body = [f"(void){w};" for w in ("controller", "flags", "argument") if w not in used]
    if calls:
        body += ["if (handle == NULL) {", "    return;", "}"]
        if before:                               # the call before gives 0: the MCU calls nothing
            body += [f"if (({before}) == 0) {{", "    return;", "}"]
    elif before:
        body += ["(void)event;", "if (handle != NULL) {", f"    (void)({before});", "}"]
    else:
        body.append("(void)event;")
        body.append("(void)handle;")
    for kind, call in calls.items():
        body += [f"if (event == {CAN_EVENT_KINDS[kind]}) {{", f"    {call};", "}"]
    return ("/* an event of a CAN controller the firmware started: what the MCU would call for it */\n"
            "static void sil_can_event(uint32_t controller, uint32_t event, uint32_t flags, void *handle, void *argument)\n{\n"
            + "".join(f"    {line}\n" for line in body) + "}\n\n"
            "/* the events of the CAN controllers; the adapter runs it as firmware code (SimMcu_Run) */\n"
            "void SilSdk_CanEvents(void)\n{\n    (void)SimCan_DeliverEvents();\n}\n")


def _call_args(sig: dict) -> str:
    return ", ".join(f"{p['type']} {p['name']}".replace("* ", "*") for p in sig["params"]) or "void"


def _definition_head(sig: dict) -> str:
    return f"{sig['returns']} {sig['name']}({_call_args(sig)})"


def _c(expr) -> str:
    return f"({str(expr).strip()})"


def _bus_stub(row: dict, void: bool, local: list, code: list) -> tuple:
    """The statements of the stand-in of a row of the parts sim_can and sim_serial (CAN_OPS, SERIAL_OPS), after the
    checks of its requirements: (local declarations, statements)."""
    op = row["op"]

    def done(value) -> str:
        return "return;" if void else f"return {value};"

    def failed() -> list:
        return [f"    {done(row.get('error'))}", "}"]

    sets = [f"{s};" for s in row.get("sets") or []]
    ok = row.get("ok")
    if op in I2C_OPS:
        return _i2c_stub(row, void, local, code)
    if op in SERIAL_OPS:
        key = f"(uint32_t){_c(row['key'])}"
        if op == "serial_write":
            code.append(f"(void)SimSerial_Write({key}, (const uint8_t *){_c(row['data'])}, (uint32_t){_c(row['size'])});")
        else:
            local.append("uint8_t sil_byte;")
            code += [f"sil_byte = (uint8_t){_c(row['byte'])};", f"(void)SimSerial_Write({key}, &sil_byte, 1U);"]
        code.append(done(ok))
        return local, code
    ctrl = f"(uint32_t){_c(row['controller'])}"
    if op == "can_init":
        code += [f"if (SimCan_Configure({ctrl}, (uint32_t){_c(row['tx_buffers'])}, (uint32_t){_c(row['fifo0'])}, "
                 f"(uint32_t){_c(row['fifo1'])}) != 0) {{", *failed(), *sets, done(ok)]
    elif op == "can_filter_global":
        code += [f"if (SimCan_SetGlobalFilter({ctrl}, (uint32_t){_c(row['standard'])}, (uint32_t){_c(row['extended'])}, "
                 f"{_c(row['remote_standard'])} ? 1 : 0, {_c(row['remote_extended'])} ? 1 : 0) != 0) {{", *failed(), done(ok)]
    elif op == "can_filter":
        code += [f"if (SimCan_SetFilter({ctrl}, {_c(row['extended'])} ? 1 : 0, (uint32_t){_c(row['index'])}, "
                 f"(uint32_t){_c(row['type'])}, (uint32_t){_c(row['id1'])}, (uint32_t){_c(row['id2'])}, "
                 f"(uint32_t){_c(row['to'])}) != 0) {{", *failed(), done(ok)]
    elif op == "can_notify_on":
        code += [f"if (SimCan_NotifyOn({ctrl}, (uint32_t){_c(row['notify'])}, (uint32_t){_c(row['buffers'])}) != 0) {{",
                 *failed(), done(ok)]
    elif op == "can_notify_off":
        code += [f"if (SimCan_NotifyOff({ctrl}, (uint32_t){_c(row['notify'])}) != 0) {{", *failed(), done(ok)]
    elif op == "can_start":
        code += [f"if (SimCan_Start({ctrl}, (void *){_c(row['handle'])}) != 0) {{", *failed(), *sets, done(ok)]
    elif op == "can_stop":
        code += [f"if (SimCan_Stop({ctrl}) != 0) {{", *failed(), *sets, done(ok)]
    elif op == "can_send":
        local += ["SimCanFrame sil_frame;", "int sil_buffer;", "uint32_t sil_i;"]
        code += [f"sil_frame.id = (uint32_t){_c(row['id'])};",
                 f"sil_frame.extended = {_c(row['extended'])} ? 1 : 0;",
                 f"sil_frame.remote = {_c(row['remote'])} ? 1 : 0;",
                 f"sil_frame.dlc = (uint32_t){_c(row['dlc'])};",
                 "sil_frame.filter = SIM_CAN_NO_FILTER;",
                 "if (sil_frame.dlc > SIM_CAN_DATA_BYTES) {", *failed(),
                 "for (sil_i = 0U; sil_i < SIM_CAN_DATA_BYTES; ++sil_i) {",
                 f"    sil_frame.data[sil_i] = (uint8_t)(((sil_frame.remote == 0) && (sil_i < sil_frame.dlc)) ? "
                 f"{_c(row['data'])}[sil_i] : 0U);",
                 "}",
                 (f"sil_buffer = SimCan_SendAt({ctrl}, (uint32_t){_c(row['buffer'])}, &sil_frame);" if "buffer" in row
                  else f"sil_buffer = SimCan_Send({ctrl}, &sil_frame);"),
                 "if (sil_buffer < 0) {", *failed(), *sets, done(ok)]
    elif op == "can_tx_pending":
        local.append("uint32_t sil_pending;")
        code += [f"sil_pending = SimCan_TxPending({ctrl});", done(row.get("returns"))]
    elif op == "can_tx_free" and "sets" not in row and not {"sil_put", "sil_get"} & identifiers(str(row.get("returns"))):
        local.append("uint32_t sil_count;")
        code += [f"sil_count = SimCan_TxFree({ctrl});", done(row.get("returns"))]
    elif op == "can_rx_level" and "sets" not in row and not {"sil_put", "sil_get"} & identifiers(str(row.get("returns"))):
        local.append("uint32_t sil_count;")
        code += [f"sil_count = SimCan_RxLevel({ctrl}, (uint32_t){_c(row['fifo'])});", done(row.get("returns"))]
    elif op in ("can_tx_free", "can_rx_level"):      # with sets (2026-12-01): the elements of the FIFO too
        used = identifiers(" ".join(row.get("sets") or []) + " " + str(row.get("returns") or ""))
        tx = op == "can_tx_free"
        fifo = "" if tx else f", (uint32_t){_c(row['fifo'])}"
        side = "Tx" if tx else "Rx"
        for word, call in (("sil_count", f"SimCan_{'TxFree' if tx else 'RxLevel'}({ctrl}{fifo})"),
                           ("sil_put", f"SimCan_{side}PutIndex({ctrl}{fifo})"),
                           ("sil_get", f"SimCan_{side}GetIndex({ctrl}{fifo})")):
            if word in used:
                local.append(f"uint32_t {word};")
                code.append(f"{word} = {call};")
        code += [*sets, done(row.get("returns"))]
    elif op == "can_stage":
        used = identifiers(" ".join(str(row.get(f) or "") for f in ("buffer", "id", "extended", "remote", "dlc",
                                                                     "data", "returns")))
        local += ["SimCanFrame sil_frame;", "uint32_t sil_i;"]
        if "sil_put" in used:
            local.append("uint32_t sil_put;")
            code.append(f"sil_put = SimCan_TxPutIndex({ctrl});")
        code += [f"sil_frame.id = (uint32_t){_c(row['id'])};",
                 f"sil_frame.extended = {_c(row['extended'])} ? 1 : 0;",
                 f"sil_frame.remote = {_c(row['remote'])} ? 1 : 0;",
                 f"sil_frame.dlc = (uint32_t){_c(row['dlc'])};",
                 "sil_frame.filter = SIM_CAN_NO_FILTER;",
                 "for (sil_i = 0U; sil_i < SIM_CAN_DATA_BYTES; ++sil_i) {",
                 f"    sil_frame.data[sil_i] = (uint8_t)(((sil_frame.remote == 0) && (sil_i < sil_frame.dlc)) ? "
                 f"{_c(row['data'])}[sil_i] : 0U);",
                 "}"]
        call = f"SimCan_Stage({ctrl}, (uint32_t){_c(row['buffer'])}, &sil_frame)"
        if "sil_staged" in used:
            local.append("uint32_t sil_staged;")
            code.append(f"sil_staged = ({call} == 0) ? 1U : 0U;")
        else:
            code.append(f"(void){call};")
        code.append(done(row.get("returns")))
    elif op == "can_commit":
        call = f"SimCan_Commit({ctrl}, (uint32_t){_c(row['buffer'])})"
        if "sil_committed" in identifiers(str(row.get("returns") or "")):
            local.append("uint32_t sil_committed;")
            code.append(f"sil_committed = ({call} >= 0) ? 1U : 0U;")
        else:
            code.append(f"(void){call};")
        code.append(done(row.get("returns")))
    elif op == "can_peek":
        used = identifiers(" ".join(row.get("sets") or []) + " " + str(row.get("returns") or ""))
        local += ["SimCanFrame sil_frame;", "uint32_t sil_i;"]
        if "sil_found" in used:
            local.append("uint32_t sil_found = 0U;")
        code += [f"if (SimCan_Peek({ctrl}, (uint32_t){_c(row['fifo'])}, &sil_frame) != 0) {{",
                 "    for (sil_i = 0U; (sil_i < sil_frame.dlc) && (sil_i < SIM_CAN_DATA_BYTES); ++sil_i) {",
                 f"        {_c(row['data'])}[sil_i] = sil_frame.data[sil_i];", "    }",
                 *[f"    {s}" for s in sets], *(["    sil_found = 1U;"] if "sil_found" in used else []), "}",
                 done(row.get("returns"))]
    elif op == "can_ack":
        call = f"SimCan_Ack({ctrl}, (uint32_t){_c(row['fifo'])}, (uint32_t){_c(row['index'])})"
        if "sil_count" in identifiers(str(row.get("returns") or "")):
            local.append("uint32_t sil_count;")
            code.append(f"sil_count = {call};")
        else:
            code.append(f"(void){call};")
        code.append(done(row.get("returns")))
    elif op == "can_flags":
        used = identifiers(str(row.get("returns") or ""))
        for word, call in (("sil_flags", f"SimCan_Flags({ctrl})"), ("sil_tx_done", f"SimCan_FlagsTxBuffers({ctrl})")):
            if word in used:
                local.append(f"uint32_t {word};")
                code.append(f"{word} = {call};")
        code.append(done(row.get("returns")))
    elif op == "can_flags_clear":
        code += [f"SimCan_FlagsClear({ctrl}, (uint32_t){_c(row['mask'])});", done(row.get("returns"))]
    elif op == "can_receive":
        local += ["SimCanFrame sil_frame;", "uint32_t sil_i;"]
        code += [f"if (SimCan_Receive({ctrl}, (uint32_t){_c(row['fifo'])}, &sil_frame) == 0) {{", *failed(),
                 "for (sil_i = 0U; (sil_i < sil_frame.dlc) && (sil_i < SIM_CAN_DATA_BYTES); ++sil_i) {",
                 f"    {_c(row['data'])}[sil_i] = sil_frame.data[sil_i];", "}", *sets, done(ok)]
    elif op == "can_status":
        used = identifiers(" ".join(row.get("sets") or []) + " " + str(row.get("returns") or ""))
        if "sil_error" in used:
            local.append("uint32_t sil_error;")
            code.append(f"sil_error = SimCan_ReadLastError({ctrl});")
        else:
            code.append(f"(void)SimCan_ReadLastError({ctrl});")
        if "sil_bus_off" in used:
            local.append("int sil_bus_off;")
            code.append(f"sil_bus_off = SimCan_BusOff({ctrl});")
        code += [*sets, f"return {row['returns']};" if "returns" in row else done(ok)]
    return local, code


def _i2c_stub(row: dict, void: bool, local: list, code: list) -> tuple:
    """The statements of the stand-in of a row of the part sim_i2c (I2C_OPS, 2026-12-01), after the checks of its
    requirements: (local declarations, statements). A placeholder is kept only when the row reads it."""
    op = row["op"]
    bus = f"(uint32_t){_c(row['bus'])}"
    used = identifiers(str(row.get("returns") or ""))
    if op == "i2c_start":
        code.append(f"(void)SimI2c_Start({bus}, (uint32_t){_c(row['address7'])}, {_c(row['read'])} ? 1 : 0, "
                    f"(uint32_t){_c(row['length'])}, {_c(row['start'])} ? 1 : 0, {_c(row['stop'])} ? 1 : 0);")
    elif op == "i2c_flush":                        # 0: the transmit side, else the receive side
        local.append("uint32_t sil_fifo;")
        code += [f"sil_fifo = (uint32_t){_c(row['fifo'])};", "if (sil_fifo == 0U) {", f"    SimI2c_TxFlush({bus});",
                 "} else {", f"    SimI2c_RxFlush({bus});", "}"]
    else:
        word, kind, call = {
            "i2c_put": ("sil_count", "uint32_t", f"SimI2c_TxPut({bus}, (const uint8_t *){_c(row.get('data'))}, "
                                                f"(uint32_t){_c(row.get('size'))}, (uint32_t){_c(row.get('depth'))})"),
            "i2c_get": ("sil_byte", "uint32_t", f"(uint32_t)SimI2c_RxGet({bus})"),
            "i2c_rx_level": ("sil_count", "uint32_t", f"SimI2c_RxLevel({bus})"),
            "i2c_status": ("sil_status", "uint32_t", f"SimI2c_Status({bus})"),
        }[op]
        if word in used:
            local.append(f"{kind} {word};")
            code.append(f"{word} = {call};")
        else:
            code.append(f"(void){call};")
    code.append("return;" if void else f"return {row['returns']};")
    return local, code


def _stub(row: dict) -> str:
    """The C definition of the stand-in of one row."""
    sig = parse_prototype(row["prototype"])
    void = sig["returns"] == "void"
    kind, op = row["kind"], row.get("op")
    if kind == "body":
        return f"{_definition_head(sig)}\n{{\n{_indent(row['body'], '    ')}}}\n"
    local, code = [], []
    fail = "return;" if void else f"return {row['error']};" if "error" in row else "return;"
    if row.get("requires"):
        cond = " || ".join(f"!{_c(r)}" for r in row["requires"])
        code += [f"if ({cond}) {{", f"    {fail}", "}"]
    single = "pin" in row and "pins" not in row

    def each_pin(statements: Sequence[str], *, value_first: Sequence[str] = ()) -> None:
        if single:
            local[:0] = ["uint32_t sil_port;", "uint32_t sil_pin;"]
            code.extend([f"sil_port = (uint32_t){_c(row['port'])};", f"sil_pin = (uint32_t){_c(row['pin'])};",
                         *value_first, *statements])
        else:
            local[:0] = ["uint32_t sil_port;", "uint32_t sil_pins;", "uint32_t sil_pin;"]
            code.extend([f"sil_port = (uint32_t){_c(row['port'])};", f"sil_pins = (uint32_t){_c(row['pins'])};",
                         *value_first,
                         "for (sil_pin = 0U; sil_pin < SIM_MCU_PINS; ++sil_pin) {",
                         "    if ((sil_pins & (1UL << sil_pin)) != 0UL) {",
                         *[f"        {s}" for s in statements], "    }", "}"])

    if kind == "constant":
        code += [f"{s};" for s in row.get("sets") or []]
        if not void:
            code.append(f"return {row['returns']};")
    elif op == "pin_write":
        local.append("int sil_value;")
        each_pin(["SimMcu_PinWrite(sil_port, sil_pin, sil_value);"],
                 value_first=[f"sil_value = {_c(row['level'])} ? 1 : 0;"])
    elif op == "pin_read":
        read = identifiers(str(row.get("returns") or ""))
        levels = "sil_levels" in read                # the mask of the pins read that are high (2026-12-01)
        level = "sil_level" in read or not levels
        if level:
            local.append("int sil_level = 0;")
        if levels:
            local.append("uint32_t sil_levels = 0U;")
        if single and not levels:
            each_pin(["sil_level = SimMcu_PinLevel(sil_port, sil_pin);"])
        elif single:
            each_pin(["if (SimMcu_PinLevel(sil_port, sil_pin) != 0) {"] + (["    sil_level = 1;"] if level else [])
                     + ["    sil_levels = (1UL << sil_pin);", "}"])
        elif not levels:
            each_pin(["if (SimMcu_PinLevel(sil_port, sil_pin) != 0) {", "    sil_level = 1;", "}"])
        else:
            each_pin(["if (SimMcu_PinLevel(sil_port, sil_pin) != 0) {"] + (["    sil_level = 1;"] if level else [])
                     + ["    sil_levels |= (1UL << sil_pin);", "}"])
        code.append(f"return {row['returns']};")
    elif op == "pin_toggle":
        each_pin(["SimMcu_PinWrite(sil_port, sil_pin, (SimMcu_PinLevel(sil_port, sil_pin) != 0) ? 0 : 1);"])
    elif op in ("pin_config", "pin_edges"):
        if op == "pin_config":
            local += ["int sil_output;", "uint32_t sil_edges;"]
            first = [f"sil_output = {_c(row['output'])} ? 1 : 0;", f"sil_edges = (uint32_t){_c(row['edges'])};"]
            statements = ["SimMcu_PinConfigure(sil_port, sil_pin, sil_output, sil_edges);"]
            if "initial" in row:
                local.append("int sil_initial;")
                first.append(f"sil_initial = {_c(row['initial'])} ? 1 : 0;")
                statements += ["if (sil_output != 0) {", "    SimMcu_PinWrite(sil_port, sil_pin, sil_initial);", "}"]
        else:
            local.append("uint32_t sil_edges;")
            first = [f"sil_edges = (uint32_t){_c(row['edges'])};"]
            statements = ["SimMcu_PinEdges(sil_port, sil_pin, sil_edges);"]
        each_pin(statements, value_first=first)
        if not void:
            code.append(f"return {row['returns']};")
    elif op in ("bus_read", "bus_write"):
        call = "GaugeSmbus_Read" if op == "bus_read" else "GaugeSmbus_Write"
        code.append(f"return ({call}((uint8_t){_c(row['address7'])}, (uint8_t){_c(row['command'])}, {_c(row['data'])}, "
                    f"(uint32_t){_c(row['size'])}) == GAUGE_SMBUS_OK) ? {row['ok']} : {row['error']};")
    elif op == "tick_ms":
        code.append(f"return ({sig['returns']})SimMcu_TickMs();")
    elif op in ("call", "can_call"):
        if "sil_result" in identifiers(str(row.get("returns") or "")):
            local.append("uint32_t sil_result;")
            code.append(f"sil_result = (uint32_t)({row['call']});")
        else:
            code.append(f"{row['call']};")
        if not void:
            code.append(f"return {row['returns']};")
    elif op == "timer_start":
        store = str(row["store"]).strip()
        callback = (row["trampoline"] if "trampoline" in row else
                    f"sil_timer_{str(row['handler']).strip()}")      # written by _stubs_text (2026-12-01)
        code += [f"if ({store} > 0) {{", f"    SimMcu_TimerStop({store} - 1);", "}",
                 f"{store} = SimMcu_TimerStart((uint32_t){_c(row['period_us'])}, {callback}, "
                 f"(void *){_c(row['argument'])}, (uint32_t){_c(row['event'])}) + 1;",
                 f"return ({store} > 0) ? {row['returns']} : {row['error']};"]
    elif op == "timer_stop":
        store = str(row["store"]).strip()
        code += [f"if ({store} > 0) {{", f"    SimMcu_TimerStop({store} - 1);", f"    {store} = 0;", "}"]
        if not void:
            code.append(f"return {row['returns']};")
    elif op in CAN_OPS or op in SERIAL_OPS or op in I2C_OPS:
        local, code = _bus_stub(row, void, local, code)
    else:                                          # check_row lets no other operation through
        raise RulesError(f"the row of {row['name']} has the operation {op!r}")
    used = identifiers(" ".join(local + code))
    unused = [f"(void){p['name']};" for p in sig["params"] if p["name"] not in used]
    body = local + unused + code
    return f"{_definition_head(sig)}\n{{\n" + "".join(f"    {line}\n" for line in body) + "}\n"


def standin_files(res: Resolution, firmware_texts: Mapping[str, str]) -> list:
    """The stand-ins of a resolution as files of a draft ([{"path", "purpose", "content"}]): GLUE_HEADER (the
    platform side), SDK_HEADER (the declarations and prototypes the firmware uses, in the order they need each
    other), one header for every missing vendor header (it includes SDK_HEADER) and STUBS_FILE (one function per
    row, the helpers of the table, the pin events and SilSdk_Start). ``firmware_texts`` maps the paths of the
    firmware's files to their text: a pin event calls a callback of the firmware only when the firmware defines it.
    RulesError while names are red."""
    if res.red:
        first = res.red[0]
        raise RulesError(f"{len(res.red)} name(s) have no answer in the tables, the first {first['what']} "
                         f"{first['name']}: {first['why']}")
    table = res.table
    order = _declaration_order(res)
    team_note = (f" and the rows of the team table {PurePosixPath(table.team['path']).name}"
                 if table.team and table.team["rows"] else "")
    lines = [_comment(f"Stand-in declarations of the {table.title} for the PC build of this firmware: only what the "
                      f"firmware uses. Written by the platform from its table \"{table.sdk}\" ({table.path}){team_note}; "
                      "nothing is copied from the vendor's headers."),
             f"#ifndef {_guard(SDK_HEADER)}", f"#define {_guard(SDK_HEADER)}", ""]
    defines = firmware_defines(res, firmware_texts)
    if defines:                                  # 2026-12-01
        lines.append("/* the values of macros of the firmware that the stand-ins read (the defines of the table) */")
        for d in defines:
            said = (f"{d['name']} of {d['where']}" if d["where"] else
                    f"{d['name']} is not a whole number in the firmware's files: the default of the table")
            said = said.encode("ascii", "backslashreplace").decode("ascii").replace("*/", "* /")
            suffix = "UL" if d["value"] <= 0xFFFFFFFF else "ULL"
            lines.append(f"#define {DEFINE_PREFIX}{d['name']} {d['value']}{suffix}  /* {said} */")
        lines.append("")
    for d, names in order:
        if names is None:
            lines.append(_indent(d.text))
        else:
            lines.append("".join(_indent(d.instance(n)) for n in names))
    rows = _rows_used(res)
    if rows:
        lines.append("/* the functions the firmware calls */")
        lines += [f"{_definition_head(parse_prototype(r['prototype']))};" for r in rows]
        lines.append("")
    lines += [f"#endif /* {_guard(SDK_HEADER)} */", ""]
    files = [{"path": SDK_HEADER, "purpose": f"the declarations of the {table.title} that the firmware uses (table "
                                             f"{table.sdk})", "content": "\n".join(lines)}]
    for h in res.headers:
        g = _guard(h["name"])
        files.append({"path": h["name"], "purpose": f"stand-in of the vendor header {h['name']}: includes {SDK_HEADER}",
                      "content": f"/* Stand-in of the vendor header {h['name']} for the PC build (table {table.sdk}). */\n"
                                 f"#ifndef {g}\n#define {g}\n\n#include \"{SDK_HEADER}\"\n\n#endif /* {g} */\n"})
    ids = [d.id for d, _ in order]
    helpers = _helpers_used(res, ids)
    firmware_functions = firmware_function_names(firmware_texts)
    event = _pin_event(res, firmware_functions, helpers)
    can = uses_can(rows)
    can_event = _can_event(res, firmware_functions) if can else None
    files.append({"path": GLUE_HEADER, "purpose": "the functions the generated files of the adapter call each other by",
                  "content": glue_text(can)})
    files.append({"path": STUBS_FILE, "purpose": f"the stand-ins of the {table.title} functions the firmware calls "
                                                 f"(table {table.sdk})",
                  "content": _stubs_text(res, rows, helpers, event, can_event=can_event if can else None,
                                         can=can, serial=uses_serial(rows), i2c=uses_i2c(rows),
                                         firmware_functions=firmware_functions)})
    return files


def _c_number(text: str) -> int:
    t = text.lower()
    if t.startswith("0x"):
        return int(t, 16)
    return int(t, 8) if len(t) > 1 and t.startswith("0") else int(t)


def firmware_defines(res: Resolution, texts: Mapping[str, str]) -> list:
    """The entries of the table's defines that the stand-ins of this resolution read (their SIL_DEFINE_ name in a
    row, a helper or a declaration of the draft), each with ``value`` and ``where`` ("path:line") as a file of the
    firmware defines it as a whole number, or with the default of the table and ``where`` None (2026-12-01)."""
    table = res.table
    if not table.defines:
        return []
    order = _declaration_order(res)
    helpers = _helpers_used(res, [d.id for d, _ in order])
    used = identifiers(" ".join([str(v) for r in _rows_used(res) for k, v in r.items() if k not in ("note", "probe")]
                                + [h["text"] for h in helpers] + [d.text for d, _ in order]))
    out = []
    for d in table.defines:
        if DEFINE_PREFIX + d["name"] not in used:
            continue
        value, where = d["default"], None
        rx = re.compile(rf"(?m)^[ \t]*#[ \t]*define[ \t]+{re.escape(d['name'])}[ \t]+\(?[ \t]*(0[xX][0-9A-Fa-f]+|\d+)"
                        r"[uUlL]*[ \t]*\)?[ \t]*$")
        for path in sorted(texts):
            code = _without_comments(texts[path])
            m = rx.search(code)
            if m:
                try:
                    value = _c_number(m.group(1))
                except ValueError:                     # 08 or 09: no number of C
                    continue
                where = f"{path}:{code.count(chr(10), 0, m.start()) + 1}"
                break
        out.append(dict(d, value=value, where=where))
    return out


def draft_notes(res: Resolution, texts: Mapping[str, str]) -> dict:
    """What a draft says about the macros of the firmware its stand-ins read (the table's defines) and about the
    functions of the firmware a timer calls by name (2026-12-01): {"summary", "assumptions", "open_questions"}."""
    out: dict = {"summary": "", "assumptions": [], "open_questions": []}
    for d in firmware_defines(res, texts):
        if d["where"]:
            out["assumptions"].append(f"{d['name']} = {d['value']} as {d['where']} defines it: {d['about']}")
        else:
            out["assumptions"].append(f"{d['name']} = {d['value']}, the default of the table: {d['about']}")
            out["open_questions"].append(f"{d['name']} is not a whole number in the firmware's files: the stand-ins "
                                         f"use {d['value']}, the default of the table")
            out["summary"] += (f" The firmware's files do not give {d['name']} as a whole number: the stand-ins use "
                               f"{d['value']}, the default of the table.")
    functions = firmware_function_names(texts)
    for r in _rows_used(res):
        handler = str(r.get("handler") or "").strip()
        if r.get("op") != "timer_start" or not handler:
            continue
        if handler in functions:
            out["assumptions"].append(f"the timer {r['name']} starts calls {handler} of the firmware")
        else:
            out["open_questions"].append(f"the timer {r['name']} starts calls nothing: the firmware defines no "
                                         f"{handler}")
    return out


def uses_can(rows: Sequence[dict]) -> bool:
    """Whether stand-ins of these rows call the part sim_can."""
    return any(r.get("op") in CAN_OPS for r in rows)


def uses_i2c(rows: Sequence[dict]) -> bool:
    """Whether stand-ins of these rows call the part sim_i2c (2026-12-01)."""
    return any(r.get("op") in I2C_OPS for r in rows)


def uses_serial(rows: Sequence[dict]) -> bool:
    """Whether stand-ins of these rows call the part sim_serial."""
    return any(r.get("op") in SERIAL_OPS for r in rows)


def glue_text(can: bool = False) -> str:
    """GLUE_TEXT, with SilSdk_CanEvents for an adapter whose firmware uses a CAN controller."""
    if not can:
        return GLUE_TEXT
    return (GLUE_TEXT
            .replace(" *   SilFw_ResetStatics", " *   SilSdk_CanEvents    sil_stubs.c: the events of the CAN controllers, to the "
                                               "firmware's callbacks\n *   SilFw_ResetStatics")
            .replace("void SilSdk_Start(void);\n", "void SilSdk_Start(void);\nvoid SilSdk_CanEvents(void);\n"))


GLUE_TEXT = """\
/*
 * The functions the generated files of a host adapter call each other by (bms_core/adapter_rules.py).
 *   SilSdk_Start        sil_stubs.c: the state of the stand-ins after a reset of the MCU, and its pin events
 *   SilFw_ResetStatics  sil_main.c: the static variables of the main file at their first values
 *   SilFw_Start         sil_main.c: the start-up of main(), up to its endless loop
 *   SilFw_LoopOnce      sil_main.c: one pass of that loop
 */
#ifndef SIL_GLUE_H_
#define SIL_GLUE_H_

void SilSdk_Start(void);
void SilFw_ResetStatics(void);
void SilFw_Start(void);
void SilFw_LoopOnce(void);

#endif /* SIL_GLUE_H_ */
"""


def _stubs_text(res: Resolution, rows: Sequence[dict], helpers: Sequence[dict], event: Optional[dict], *,
                can_event: Optional[dict] = None, can: bool = False, serial: bool = False, i2c: bool = False,
                firmware_functions=frozenset()) -> str:
    table = res.table
    bus = any(r.get("op") in ("bus_read", "bus_write") or (r["kind"] == "body" and "GaugeSmbus_" in str(r.get("body")))
              for r in rows)
    team = (f" and the rows of the team table {PurePosixPath(table.team['path']).name}"
            if table.team and table.team["rows"] else "")
    more = ""
    if can or serial or i2c:
        more = (" The stand-ins of the " + " and the ".join(
            (["I2C controllers use sim_i2c (the steps of a transfer, byte by byte)"] if i2c else [])
            + (["CAN controllers use sim_can (controllers, filters, the frames of the bus)"] if can else [])
            + (["serial ports use sim_serial (what the firmware sends)"] if serial else [])) + ".")
    out = [_comment(f"Stand-ins of the {table.title} functions this firmware calls, written by the platform from its "
                    f"table \"{table.sdk}\"{team} (bms_core/adapter_rules.py). A stand-in moves its arguments to a "
                    "platform part (sim_mcu: pins, time, timers, pin edges; gauge_smbus: the bytes of the virtual "
                    f"gauge) and compares no measurement, threshold or delay.{more}"),
           "#include <stddef.h>", "#include <stdint.h>", "", f'#include "{SDK_HEADER}"', f'#include "{GLUE_HEADER}"',
           '#include "sim_mcu.h"']
    if bus:
        out.append('#include "gauge_smbus.h"')
    if can:
        out.append('#include "sim_can.h"')
    if serial:
        out.append('#include "sim_serial.h"')
    if i2c:
        out.append('#include "sim_i2c.h"')
    out.append("")
    for h in helpers:
        out.append(f"/* helper \"{h['id']}\" of the table */")
        out.append(_indent(h["text"]))
    timers = {}                                  # handler -> the row whose timer calls it (2026-12-01)
    for r in rows:
        if r.get("op") == "timer_start" and r.get("handler"):
            timers.setdefault(str(r["handler"]).strip(), r["name"])
    for handler, name in timers.items():
        if handler in firmware_functions:
            out.append(f"/* the timer of {name} calls {handler}, a function of the firmware */\nvoid {handler}(void);\n"
                       f"static void sil_timer_{handler}(void *argument, uint32_t event)\n{{\n    (void)argument;\n"
                       f"    (void)event;\n    {handler}();\n}}\n")
        else:
            out.append(f"/* the timer of {name} would call {handler}, which the firmware does not define: it calls "
                       f"nothing */\nstatic void sil_timer_{handler}(void *argument, uint32_t event)\n{{\n"
                       "    (void)argument;\n    (void)event;\n}\n")
    calls = (event or {}).get("calls") or {}
    before = str(((event or {}).get("entry") or {}).get("before") or "").strip()
    out.append("/* a pin edge the firmware configured: what the MCU would call for it */")
    out.append("static void sil_pin_event(uint32_t port, uint32_t pin, uint32_t edge, void *argument)\n{")
    body = []
    used = identifiers(" ".join(calls.values()) + " " + before)
    for word in ("port", "pin", "edge", "argument"):
        if word not in used and not (word == "edge" and ("rising" in calls or "falling" in calls)):
            body.append(f"(void){word};")
    if before and calls:                         # the call before gives 0: the MCU calls nothing (2026-12-01)
        body += [f"if (({before}) == 0) {{", "    return;", "}"]
    elif before:
        body.append(f"(void)({before});")
    if "rising" in calls:
        body += ["if ((edge & SIM_MCU_EDGE_RISING) != 0U) {", f"    {calls['rising']};", "}"]
    if "falling" in calls:
        body += ["if ((edge & SIM_MCU_EDGE_FALLING) != 0U) {", f"    {calls['falling']};", "}"]
    if "any" in calls:
        body.append(f"{calls['any']};")
    out.append("".join(f"    {line}\n" for line in body) + "}\n")
    if can:
        out.append(_can_event_text(can_event))
    out.append("void SilSdk_Start(void)\n{")
    starts = [h["start"].strip() for h in helpers if h["start"].strip()]
    out.append("".join(_indent(s, "    ") for s in starts) + ("    SimI2c_McuReset();\n" if i2c else "")
               + "    SimMcu_SetPinEventHandler(sil_pin_event, NULL);\n"
               + ("    SimCan_SetEventHandler(sil_can_event, NULL);\n" if can else "") + "}\n")
    for r in rows:
        where = "row of the platform" if r["source"] == "platform" else f"row of the team, marked {r.get('review')}"
        what = r["kind"] + (f"/{r['op']}" if r.get("op") else "")
        out.append(f"/* {r['name']}: {what}, {where} */")
        out.append(_stub(r))
    return "\n".join(out).rstrip("\n") + "\n"


# ------------------------------------------------------------------------------------------------ the backend
BACKEND_NAME = "rules"
#: the platform parts a draft from the tables builds with: the gauge of the pack, the MCU and the bus between them;
#: with the I2C controllers (2026-12-01), the CAN controllers and the serial ports of the MCU when its rows use them
#: (draft_parts)
DRAFT_PARTS = ("virtual_gauge", "sim_mcu", "gauge_smbus")


def draft_parts(rows: Sequence[dict]) -> list:
    """The platform parts of a draft whose stand-ins are these rows."""
    return (list(DRAFT_PARTS) + (["sim_i2c"] if uses_i2c(rows) else []) + (["sim_can"] if uses_can(rows) else [])
            + (["sim_serial"] if uses_serial(rows) else []))
PROBE_DIR, PROBE_FILE, PROBE_NAME = "probe_build", "sil_probe.c", "sil_probe"
PROBE_TIMEOUT_S = 120
#: the run of the system probe: thresholds of a made-up requirement set in the order of the contract (COV, CUV,
#: OCC, OCD, OT, UT, each trip and recovery), one delay for all, and the phases with their periods and pack values
#: (highest and lowest group voltage, current, temperature)
PROBE_THRESHOLDS = (4.25, 4.15, 2.5, 2.8, 12.0, 1.0, -26.0, -1.0, 55.0, 50.0, -20.0, -15.0)
PROBE_DELAY_TICKS = 5
PROBE_PHASES = (("rest", 80, (3.7, 3.7, 0.0, 25.0)), ("over-current in discharge", 20, (3.7, 3.7, -40.0, 25.0)),
                ("rest again", 40, (3.7, 3.7, 0.0, 25.0)))
COMMAND_NAMES = ("CHARGE_REQUEST", "DISCHARGE_REQUEST", "SHUTDOWN_REQUEST", "CHARGER_PRESENT", "BUTTON", "FAULT_RESET",
                 "HEARTBEAT", "HEATER_REQUEST", "FAN_REQUEST", "BALANCING_REQUEST")
#: what the probe build exports of the logs of sim_can and sim_serial, for the frames of the system probe
CAN_LOG_EXPORTS = ("SimCan_LogEntries", "SimCan_LogController", "SimCan_LogDirection", "SimCan_LogId", "SimCan_LogExtended",
                   "SimCan_LogFrames", "SimCan_LogRejected", "SimCan_LogDropped", "SimCan_LogFirstMs", "SimCan_LogLastMs",
                   "SimCan_LogMinGapMs", "SimCan_LogMaxGapMs", "SimCan_LogDlc", "SimCan_LogByte", "SimCan_LogEntriesLost",
                   "SimCan_LogUnacked", "SimCan_TxWaiting", "SimCan_Started")
SERIAL_LOG_EXPORTS = ("SimSerial_LogChannels", "SimSerial_LogKey", "SimSerial_LogWrites", "SimSerial_LogBytes",
                      "SimSerial_LogLastMs", "SimSerial_LogKept", "SimSerial_LogByte", "SimSerial_LogLost")


def firmware_texts(root) -> dict:
    """{relative path: text} of the .c and .h files of a firmware folder (bytes that are not UTF-8 replaced): the files
    a build of it uses (bms_core.dut_build.firmware_texts). Since 2026-11-30 a vendor library that a whole workspace
    brings is not among them, as it is not among the files of bms_core.dut_build.describe_folder, and hidden folders
    are not searched."""
    from bms_core import dut_build
    return dut_build.firmware_texts(root)


#: the slots of page 2 that the functions of the MCU library fill, in the order of the page ("Simulation slots")
LIBRARY_SLOTS = ("Virtual_gpio_write", "Virtual_gpio_read", "Virtual_pin_config", "Virtual_i2c_read", "Virtual_i2c_write",
                 "Virtual_tick", "Virtual_delay", "Virtual_timer_callback", "Virtual_pin_event", "Virtual_can_config",
                 "Virtual_can_send", "Virtual_can_receive", "Virtual_can_event", "Virtual_serial_write",
                 "Body of the team", "No effect", "Not in the table")
#: the slots of the CAN controllers and the serial ports (2026-11-28): page 2 shows them for firmware that uses them
BUS_SLOTS = ("Virtual_can_config", "Virtual_can_send", "Virtual_can_receive", "Virtual_can_event", "Virtual_serial_write")
_SLOT_OF_OP = {"pin_write": "Virtual_gpio_write", "pin_toggle": "Virtual_gpio_write", "pin_read": "Virtual_gpio_read",
               "pin_config": "Virtual_pin_config", "bus_read": "Virtual_i2c_read", "bus_write": "Virtual_i2c_write",
               "tick_ms": "Virtual_tick", "timer_start": "Virtual_timer_callback", "timer_stop": "Virtual_timer_callback",
               "pin_edges": "Virtual_pin_event", "call": "Virtual_pin_event",
               **{op: "Virtual_can_config" for op in ("can_init", "can_filter_global", "can_filter", "can_notify_on",
                                                      "can_notify_off", "can_start", "can_stop")},
               "can_send": "Virtual_can_send", "can_tx_free": "Virtual_can_send", "can_status": "Virtual_can_send",
               "can_tx_pending": "Virtual_can_send", "can_call": "Virtual_can_config",
               "can_receive": "Virtual_can_receive", "can_rx_level": "Virtual_can_receive",
               "serial_write": "Virtual_serial_write", "serial_put": "Virtual_serial_write",
               # 2026-12-01
               **{op: "Virtual_i2c_write" for op in ("i2c_put", "i2c_start", "i2c_flush")},
               **{op: "Virtual_i2c_read" for op in ("i2c_get", "i2c_rx_level", "i2c_status")},
               "can_stage": "Virtual_can_send", "can_commit": "Virtual_can_send", "can_peek": "Virtual_can_receive",
               "can_ack": "Virtual_can_receive", "can_flags": "Virtual_can_event", "can_flags_clear": "Virtual_can_event"}


def simulation_slots(res: Resolution, texts: Mapping[str, str]) -> list:
    """The functions of a resolution by the slot of page 2 they fill: [{"slot", "function", "prototype", "kind", "op",
    "source", "review", "calls", "where", "why"}], in the order of LIBRARY_SLOTS and of the names. A function of the
    firmware that a pin event calls (a callback of the HAL it defines) fills Virtual_pin_event; a macro of the table,
    a set-up function and a function whose row returns a value only fill "No effect"; a red name fills "Not in the
    table" with why."""
    out = []
    red_functions = {r["name"] for r in res.red if r["what"] == "function"}
    for f in res.functions:
        row = res.table.rows.get(f["name"]) if f["name"] not in red_functions else None
        if row is not None:
            if row.get("slot"):
                slot = row["slot"]
            elif row["kind"] == "constant" and re.search(r"(?i)delay", f["name"]):
                slot = "Virtual_delay"
            elif row["kind"] == "body":
                slot = "Body of the team"
            else:
                slot = _SLOT_OF_OP.get(str(row.get("op")), "No effect")
            out.append({"slot": slot, "function": f["name"], "prototype": " ".join(str(row["prototype"]).split()),
                        "kind": row["kind"], "op": row.get("op"), "source": row["source"], "review": row.get("review"),
                        "calls": f["calls"], "where": f["where"], "why": row.get("note") or ""})
        elif f["declaration"]:
            out.append({"slot": "No effect", "function": f["name"], "prototype": f"{f['name']}() (a macro of the table)",
                        "kind": "declaration", "op": None, "source": f["source"], "review": None, "calls": f["calls"],
                        "where": f["where"], "why": ""})
    helpers = _helpers_used(res, [d.id for d, _ in _declaration_order(res)]) if not res.red else []
    functions = firmware_function_names(texts)
    event = _pin_event(res, functions, helpers) if not res.red else None
    for edge, call in sorted(((event or {}).get("calls") or {}).items()):
        name = call.split("(", 1)[0]
        if name in res.table.rows or name.startswith("Sil"):
            continue
        out.append({"slot": "Virtual_pin_event", "function": name, "prototype": f"{name}(...), defined by the firmware",
                    "kind": "callback", "op": f"{edge} edge", "source": "firmware", "review": None, "calls": 0,
                    "where": [], "why": "the platform calls it for an edge of a pin the firmware set up"})
    can_event = _can_event(res, functions) if not res.red and uses_can(_rows_used(res)) else None
    for kind, call in sorted(((can_event or {}).get("calls") or {}).items()):
        name = call.split("(", 1)[0].strip()
        if name in res.table.rows or name.startswith("Sil"):      # a helper of the table (the PDL), not the firmware
            continue
        out.append({"slot": "Virtual_can_event", "function": name, "prototype": f"{name}(...), defined by the firmware",
                    "kind": "callback", "op": kind.replace("_", " "), "source": "firmware", "review": None, "calls": 0,
                    "where": [], "why": "the platform calls it for an event of the CAN controller the firmware started"})
    for r in [] if res.red else _rows_used(res):  # a function of the firmware a timer calls (2026-12-01)
        handler = str(r.get("handler") or "").strip()
        if (r.get("op") == "timer_start" and handler in functions
                and all(x["function"] != handler for x in out)):
            out.append({"slot": "Virtual_timer_callback", "function": handler,
                        "prototype": f"{handler}(void), defined by the firmware", "kind": "callback", "op": "timer",
                        "source": "firmware", "review": None, "calls": 0, "where": [],
                        "why": f"the platform calls it from the timer {r['name']} starts"})
    for r in res.red:
        if r["what"] == "function":
            out.append({"slot": "Not in the table", "function": r["name"], "prototype": "", "kind": None, "op": None,
                        "source": None, "review": None,
                        "calls": next((f["calls"] for f in res.functions if f["name"] == r["name"]), 0),
                        "where": r["where"], "why": r["why"]})
    order = {s: k for k, s in enumerate(LIBRARY_SLOTS)}
    return sorted(out, key=lambda x: (order[x["slot"]], x["function"]))


class RulesBackend:
    """The backend "rules" of bms_core.adapter_ai.draft_adapter (module docstring). ``folder`` is the firmware
    folder the draft is for, ``board`` the board logic of page 2, ``series_cells`` the cells in series of the pack
    (page 1), ``charger_voltage_v`` what a charger holds at the pack terminal, ``team_dir`` the folder of the team
    tables (None: the platform tables only), ``gauge_settings`` the entries of mapping.gauge_settings that a caller
    read from a gauge export (bms_core.gauge_gg), ``defines`` the -D names of the build."""

    sends_sources = False
    deterministic = True
    takes_pdf_pages = False

    def __init__(self, *, folder, board: str = "", series_cells: int = 4, charger_voltage_v: float = 16.8,
                 team_dir=None, gauge_settings: Optional[Sequence[dict]] = None, period_ms: int = 100,
                 defines: Sequence[str] = (), clang=None):
        self.folder = Path(os.path.abspath(folder))
        self.board_text = str(board or "")
        self.series_cells = int(series_cells)
        self.charger_voltage_v = float(charger_voltage_v)
        self.team_dir = Path(team_dir) if team_dir else None
        self.gauge_settings = [dict(s) for s in gauge_settings or []]
        self.period_ms = int(period_ms)
        self.defines = [str(d) for d in defines]
        self._clang = clang
        self.last: Optional[dict] = None             # what the last draft found, for probe()

    def clang(self):
        if self._clang is None:
            from bms_core import dut_build_clang
            self._clang = dut_build_clang.find_clang()
        return self._clang

    def problem(self) -> Optional[str]:
        if self.clang() is None:
            return ("the bundled clang compiler is not on this PC (set BMS_CLANG_ROOT): a draft from the tables reads "
                    "the firmware with it")
        return None

    def describe(self) -> dict:
        return {"backend": BACKEND_NAME, "model": "none", "tool": "the platform's tables (bms_core/adapter_rules.py)"}

    def draft(self, system: str, prompt: str, schema: dict, attachments=None) -> tuple:
        """The draft of the firmware of ``folder`` and what was found on the way (``info``). The request of a model
        (``system``, ``prompt``, ``schema``) is not read. BackendError (of bms_core.adapter_ai) when the tables do
        not cover the firmware, a name is red, the main file is not split or the board logic is not taken."""
        from bms_core import adapter_board, adapter_split, adapter_surface
        from bms_core.adapter_ai import BackendError
        del system, prompt, schema, attachments
        started = time.monotonic()
        root = self.folder
        try:
            texts = firmware_texts(root)
        except ValueError as e:                    # more files or C text than a listing of a folder reads
            raise BackendError(f"the firmware folder cannot be read whole: {e}") from None
        try:
            scan = adapter_surface.scan_copy(root, texts, clang=self.clang())
        except adapter_surface.SurfaceError as e:
            raise BackendError(f"the firmware could not be read with clang: {e}") from None
        needs = scan["needs"]
        if scan["entry"] is None:
            raise BackendError("no .c file of the firmware defines main or hal_entry: there is no start-up and loop to run")
        table = choose_table(needs["missing_headers"])
        if table is None:
            missing = ", ".join(needs["missing_headers"]) or "none"
            raise BackendError(f"no table of the platform stands in for the vendor headers of this firmware ({missing}): "
                               "its draft stays with the model")
        if self.team_dir is not None:
            table = with_team_rows(table, team_table_path(self.team_dir, table.sdk))
        res = resolve(needs, table)
        if res.red:
            first = res.red[0]
            raise BackendError(f"{len(res.red)} name(s) of the firmware have no answer in the tables (the first: "
                               f"{first['what']} {first['name']}, {first['why']}); page 2 shows them in red")
        standins = standin_files(res, texts)
        include_dirs = sorted({(root / p).parent for p in texts if p.lower().endswith(".h")})
        with tempfile.TemporaryDirectory(prefix="bms_rules_") as tmp:
            for f in standins:
                target = Path(tmp) / f["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(f["content"], encoding="ascii", newline="\n")
            try:
                split = adapter_split.split_main(self.clang(), root, scan["entry"]["path"], include_dirs + [Path(tmp)],
                                                 self.defines)
            except adapter_split.SplitError as e:
                raise BackendError(f"the main file was not split: {e}") from None
        rows = _rows_used(res)
        pins = adapter_board.pin_names(table.pins, texts)
        functions = adapter_board.functions_without_arguments(texts)
        try:
            board = adapter_board.parse_board(self.board_text, pins=pins, pins_spec=table.pins, functions=sorted(functions),
                                              period_ms=self.period_ms)
            call = board.slots["SHUTDOWN_REQUEST"]
            entry = adapter_board.entry_file(board, series_cells=self.series_cells, charger_voltage_v=self.charger_voltage_v,
                                             period_ms=self.period_ms,
                                             shutdown_header=functions.get(call[1]) if isinstance(call, tuple) else None,
                                             can=uses_can(rows), serial=uses_serial(rows))
        except adapter_board.BoardError as e:
            raise BackendError(f"the board logic of page 2 is not taken: {e}") from None
        files = standins + [{"path": adapter_split.OUTPUT_NAME, "content": split.text,
                             "purpose": f"the split copy of {split.path}: {split.function}() as SilFw_Start and "
                                        "SilFw_LoopOnce"}, entry]
        parts = draft_parts(rows)
        notes = draft_notes(res, texts)
        named = ", ".join(["the virtual gauge"] + parts[1:-1]) + f" and {parts[-1]}"
        draft = {
            "summary": (f"Written by the platform from its table {table.sdk} without a model: stand-ins for "
                        f"{len(rows)} function(s) of the {table.title}, {split.path} split into its start-up and one "
                        f"pass of its loop, and the entry of the contract from the board logic of page 2. The firmware's "
                        f"own files are built as they are, with {named}." + notes["summary"]),
            "mapping": self._mapping(scan, res, split, board, rows, notes=notes),
            "files": files,
            "platform_parts": parts,
        }
        self.last = {"resolution": res, "split": split, "board": board, "texts": texts}
        info = {"model_calls": 0, "seconds": round(time.monotonic() - started, 2), "sdk": table.sdk,
                "table": {"path": table.path, "sha256": table.sha256},
                "team": None if table.team is None else {k: table.team[k] for k in ("path", "sha256", "rows", "refused")},
                "rows": len(rows), "names": len(res.names), "split": split.summary(),
                "board": {"text": board.text, "given": board.given, "latched": board.latched}}
        return draft, info

    def _mapping(self, scan: dict, res: Resolution, split, board, rows: Sequence[dict],
                 notes: Optional[dict] = None) -> dict:
        from bms_core import adapter_board
        table = res.table
        supply = ("a latched supply: MCU_Wake gives it back, MCU_Power_off takes it at the end of a period"
                  if board.latched else "a supply that is a level: NOT MCU_Power_off in every period")
        inputs = [{"contract": "max_group_voltage_v, min_group_voltage_v, pack_current_a, temperature_c",
                   "firmware": "the virtual gauge",
                   "how": "VGauge_Step measures them; the firmware reads them over the bus as from its gauge IC"}]
        used = set()
        for name, at, tree in board.inputs:
            words = adapter_board._text_of(tree)
            used |= set(re.findall(r"Cmd\.(\w+)", words))
            inputs.append({"contract": "the board", "firmware": f"MCU.{name} (port {at[0]}, pin {at[1]})",
                           "how": f"MCU.{name} := {words}"})
        for slot in ("MCU_Wake", "MCU_Power_off", "CHARGER"):
            tree = board.slots.get(slot)
            if isinstance(tree, tuple):
                words = adapter_board._text_of(tree)
                used |= set(re.findall(r"Cmd\.(\w+)", words))
                inputs.append({"contract": "the board", "firmware": slot, "how": f"{slot} := {words}"})
        if board.slots["FAULT_RESET"] == "restart":
            used.add("FAULT_RESET")
            inputs.append({"contract": "command FAULT_RESET", "firmware": "a restart of the MCU",
                           "how": "rise(Cmd.FAULT_RESET) starts the MCU again as after a reset"})
        if isinstance(board.slots["SHUTDOWN_REQUEST"], tuple):
            used.add("SHUTDOWN_REQUEST")
            inputs.append({"contract": "command SHUTDOWN_REQUEST", "firmware": f"{board.slots['SHUTDOWN_REQUEST'][1]}()",
                           "how": "rise(Cmd.SHUTDOWN_REQUEST) calls it once while the MCU runs"})
        for f in board.frames:
            trees = [f["when"] or f["on"] or ("const", 1)] + [d for d in f["data"] if not isinstance(d, int)]
            used |= set(re.findall(r"Cmd\.(\w+)", " ".join(adapter_board._text_of(t) for t in trees)))
            ident = f"0x{f['id']:08X}" if f["extended"] else f"0x{f['id']:03X}"
            inputs.append({"contract": "the board", "firmware": f"CAN frame {ident} to controller {f['controller']}",
                           "how": f["text"]})
        for slot, tree in (("CAN_ACK", board.can_ack), ("CAN_Power_off", board.can_power_off)):
            if slot in board.given:
                words = adapter_board._text_of(tree)
                used |= set(re.findall(r"Cmd\.(\w+)", words))
                inputs.append({"contract": "the board", "firmware": slot, "how": f"{slot} := {words}"})
        outputs = [
            {"contract": "charge_enable_out, discharge_enable_out", "firmware": "VGauge_ChargeFetOn, VGauge_DischargeFetOn",
             "how": "the FET pins of the virtual gauge, which the firmware changes only through the gauge"},
            {"contract": "fault_mask_out", "firmware": "SafetyStatus 0x51 as the firmware last read it",
             "how": ("the tap of gauge_smbus while the MCU runs ([COV] bit 1, [CUV] 0, [OCC1] 2, [OCD1] 4, [OTC] and "
                     "[OTD] 12 and 13, [UTC] and [UTD] 26 and 27); a refused read gives -1 with every channel and "
                     "INVALID; without a read since the start, and while the MCU does not run, the trip states of the "
                     "virtual gauge")},
            {"contract": "count_out, tripped_out", "firmware": "the virtual gauge", "how": "its delay counters and trip states"},
            {"contract": "the telemetry (bms_dut_telemetry_v2)",
             "firmware": "the registers of the gauge as the firmware last read them",
             "how": ("the tap of gauge_smbus while the MCU runs: the highest and the lowest cell voltage of DAStatus1 0x71 "
                     f"(the {self.series_cells} cell(s) of the pack), Current 0x0A, Temperature 0x08 or the cell "
                     "temperature of DAStatus2 0x72 (whichever was asked for last) and RelativeStateOfCharge 0x0D, in V, "
                     "A, degC and percent; a block also when it is read through 0x44. A register the firmware has not "
                     "read since its start, or whose last read was refused, has no value. The status word and the spare "
                     "value are not filled; SUPPLY_HOLD is the supply of the MCU on the board")},
        ]
        configuration = [
            {"contract": "thresholds, delays", "firmware": "the virtual gauge", "how": "the settings of VGauge_Step in every period"},
            {"contract": "cells in series", "firmware": "VGauge_SetSeriesCells", "how": f"{self.series_cells} (page 1), at every power-on"},
            {"contract": "charger voltage", "firmware": "VGauge_SetBusVoltage",
             "how": f"{self.charger_voltage_v:g} V while CHARGER holds, else 0 V"},
        ]
        statics = len(split.statics)
        state = (f"bms_dut_reset_v2 powers the board on: the virtual gauge, the bus and the MCU. At every start of the "
                 f"MCU SilFw_ResetStatics gives the {statics} variable(s) of {split.path} their first values and "
                 "SilSdk_Start the stand-ins theirs; the variables of the other firmware files are set by the "
                 "firmware's own start-up only.")
        stand_ins = [{"header": h["name"], "provides": f"the declarations of the table {table.sdk} the firmware uses",
                      "why": "the vendor header is not on the PC"} for h in res.headers]
        stand_ins.append({"header": STUBS_FILE, "provides": f"{len(rows)} function(s) of the {table.title}",
                          "why": "one stand-in per row of the table; none compares a measurement, a threshold or a delay"})
        assumptions = [f"board logic: {ln.split('#', 1)[0].strip()}" for ln in board.text.splitlines()
                       if ln.split("#", 1)[0].strip()]
        assumptions += [
            f"the time of the MCU moves on by one control period ({self.period_ms} ms) per call; a wait of the firmware "
            "takes no time: one period stands for one pass of its loop",
            "an endless loop of the main file without an exit is a halt of the MCU: "
            + ", ".join(f"{h['function']}() line {h['line']}" for h in split.halts) if split.halts else
            "the main file has no endless loop without an exit besides the loop of its entry",
        ]
        for r in rows:
            if r["source"] == "team":
                assumptions.append(f"team row {r['name']} ({r['kind']}), marked {r.get('review')} by {r.get('by')}")
        assumptions += (notes or {}).get("assumptions") or []
        open_questions = [f"command {c}: no input of this firmware in the board logic" for c in COMMAND_NAMES
                          if c not in used]
        open_questions += (notes or {}).get("open_questions") or []
        open_questions += [f"{x['name']} of {x['function']}(): not set again at a restart of the MCU ({x['why']})"
                           for x in split.not_reset]
        if split.dropped:
            open_questions.append(f"{len(split.dropped)} line(s) after the loop of {split.function}() cannot be reached "
                                  "and are left out of the copy")
        bus = (" the CAN bus (the firmware's frames go out when a node acknowledges, the frames of the board's CAN lines "
               "come in, the events of the controllers call the firmware back);" if uses_can(rows) else "")
        return {"step": (f"One call of bms_dut_step_v2 is one control period of {self.period_ms} ms: the commands and "
                         f"the charger; {supply}; VGauge_Step; after a reset of the MCU its start-up (SilFw_Start: the "
                         f"statements of {split.function}() before its endless loop), else its time moves on by one "
                         f"period; the input pins, the pin edges and the command calls;{bus} one pass of the loop "
                         "(SilFw_LoopOnce); the outputs."),
                "inputs": inputs, "outputs": outputs, "configuration": configuration, "state": state,
                "stand_ins": stand_ins,
                "excluded_sources": [{"path": o["path"], "why": o["why"]} for o in scan["left_out"]],
                "gauge_registers": [], "gauge_settings": self.gauge_settings,
                "assumptions": assumptions, "open_questions": open_questions}

    # ---------------------------------------------------------------------------------------------- probes
    def probe(self, *, work, root, sources, include_dirs, toolchain: str = "msvc", flags=None) -> dict:
        """Build the draft once more with the probes of its rows and run them, with a short run of the contract and
        the bus log, in a child process (module docstring). Returns what the record keeps as ``probes``."""
        from bms_core import adapter_board
        if self.last is None:
            return {"error": "the draft was not made by this backend in this process"}
        res = self.last["resolution"]
        layout = adapter_board.probe_layout(self.last["board"])
        text, probes = probe_source(res)
        out = Path(work) / PROBE_DIR
        if out.exists():
            shutil.rmtree(out)
        out.mkdir(parents=True)
        (out / PROBE_FILE).write_text(text, encoding="ascii", newline="\n")
        used = _rows_used(res)
        can, serial = uses_can(used), uses_serial(used)
        exports = ["bms_dut_step_v2", "bms_dut_reset_v2", "bms_dut_command_v2", "bms_dut_telemetry_v2",
                   "bms_dut_bus_lost_v2", "SimMcu_Halted", "GaugeSmbus_LogCount",
                   "GaugeSmbus_LogSubcommands", "GaugeSmbus_LogSubcommandCommand", "GaugeSmbus_LogSubcommandValue",
                   "GaugeSmbus_LogSubcommandCount", "GaugeSmbus_LogSubcommandsLost"]
        exports += list(CAN_LOG_EXPORTS) if can else []
        exports += list(SERIAL_LOG_EXPORTS) if serial else []
        exports += adapter_board.probe_exports(layout)
        exports += [p["export"] for p in probes]
        def_file = out / f"{PROBE_NAME}.def"
        def_file.write_text(f"LIBRARY {PROBE_NAME}\nEXPORTS\n" + "".join(f"    {e}\n" for e in exports), encoding="ascii",
                            newline="\n")
        if toolchain == "clang":
            from bms_core.dut_build_clang import build_dut_clang as build
        else:
            from bms_core.dut_build import build_dut as build
        built = build(list(sources) + [out / PROBE_FILE], list(include_dirs), out / "build", name=PROBE_NAME,
                      def_file=def_file, flags=flags, warn_only=root)
        summary = {"rows": len(_rows_used(res)), "probed": len(probes)}
        if not built.ok:
            return {"error": f"the probe build ended with status {built.status}: {built.reason}", "table": summary}
        manifest = {"probes": probes, "phases": [list(p) for p in PROBE_PHASES], "thresholds": list(PROBE_THRESHOLDS),
                    "period_ms": self.period_ms,
                    "delay_ticks": PROBE_DELAY_TICKS, "can": can, "serial": serial}
        if layout:                                    # the lines of the frame table (2026-11-28)
            manifest["board"] = layout
        (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8", newline="\n")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        cmd = [sys.executable, "-P", "-m", "bms_core.adapter_rules", "probe", str(built.dll), str(out / "manifest.json"),
               str(out / "result.json")]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=PROBE_TIMEOUT_S, cwd=str(ROOT), env=env,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
        except subprocess.TimeoutExpired:
            return {"error": f"the probes took longer than {PROBE_TIMEOUT_S} s (a loop of the firmware that never ends?)",
                    "table": summary}
        if p.returncode != 0 or not (out / "result.json").is_file():
            return {"error": f"the probe process ended with code {p.returncode}: {(p.stderr or '').strip()[-400:]}",
                    "table": summary}
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        result["bus"] = _bus_places(result.get("bus") or [], self.last["texts"])
        if result.get("frames") is not None:
            result["frames"]["notices"] = frame_notices(result["frames"])
        if result.get("telemetry") is not None:
            result["telemetry"]["notices"] = telemetry_notices(result["telemetry"])
        passed = sum(1 for r in result.get("rows") or [] if r.get("ok"))
        result["table"] = dict(summary, passed=passed,
                               unanswered=[f"{b['command']}/{b['value']}" if b.get("subcommand") else b["command"]
                                           for b in result["bus"]])
        result["folder"] = out.as_posix()
        return result


def probe_source(res: Resolution) -> tuple:
    """The C file of the probes of a resolution and [{"export", "function", "says"}]: one exported function per row
    the firmware uses whose table row has a probe. Every probe starts from a fresh MCU and a gauge that measures."""
    table = res.table
    rows = [r for r in _rows_used(res) if r.get("probe") and r["source"] == "platform"]
    names = set()
    for r in rows:
        p = r["probe"]
        names |= identifiers(" ".join(list(p.get("locals") or []) + list(p.get("steps") or []) + [p.get("expect", "")]))
    instances = []
    for n in sorted(names):
        d = table.declaration_for(n)
        if d is not None and d.pattern is not None:
            instances.append(f"#ifndef {n}\n{d.instance(n).rstrip()}\n#endif\n")
    used = _rows_used(res)
    can, serial, i2c = uses_can(used), uses_serial(used), uses_i2c(used)
    out = [_comment("Probes of the stand-ins of this draft, written by the platform (bms_core/adapter_rules.py) and built "
                    "only into the probe build: each calls one stand-in with fixed arguments and checks the platform "
                    "part. Not part of the adapter that is approved."),
           "#include <stddef.h>\n#include <stdint.h>\n#include <string.h>\n",
           f'#include "{SDK_HEADER}"\n#include "{GLUE_HEADER}"\n#include "sim_mcu.h"\n#include "gauge_smbus.h"\n'
           '#include "virtual_gauge.h"\n' + ('#include "sim_can.h"\n' if can else "")
           + ('#include "sim_serial.h"\n' if serial else "") + ('#include "sim_i2c.h"\n' if i2c else ""),
           "".join(instances),
           "static int sil_probe_same(const uint8_t *a, const uint8_t *b, uint32_t n)\n{\n    uint32_t i;\n"
           "    for (i = 0U; i < n; ++i) {\n        if (a[i] != b[i]) {\n            return 0;\n        }\n    }\n"
           "    return 1;\n}\n",
           "static void sil_probe_setup(void)\n{\n"
           "    static const float trip[VGAUGE_PROTECTIONS] = {4.25f, 2.5f, 12.0f, -26.0f, 55.0f, -20.0f};\n"
           "    static const float recovery[VGAUGE_PROTECTIONS] = {4.15f, 2.8f, 1.0f, -1.0f, 50.0f, -15.0f};\n"
           "    VGaugeSettings settings;\n    VGaugePackValues pack;\n    VGaugeProtectionState state_in;\n"
           "    VGaugeProtectionState state_out;\n    uint32_t i;\n\n"
           "    SimMcu_PowerOn();\n    VGauge_SetSeriesCells(4U);\n    VGauge_PowerOn();\n    GaugeSmbus_Reset();\n"
           + ("    SimCan_PowerOn();\n" if can else "") + ("    SimSerial_PowerOn();\n" if serial else "")
           + ("    SimI2c_PowerOn();\n" if i2c else "") +
           "    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {\n        settings.protection[i].trip = trip[i];\n"
           "        settings.protection[i].recovery = recovery[i];\n        settings.protection[i].trip_ticks = 5U;\n"
           "        settings.protection[i].recovery_ticks = 5U;\n        state_in.count[i] = 0U;\n"
           "        state_in.tripped[i] = 0;\n        state_out.count[i] = 0U;\n        state_out.tripped[i] = 0;\n    }\n"
           "    pack.max_cell_voltage_v = 3.7f;\n    pack.min_cell_voltage_v = 3.7f;\n    pack.current_a = 0.0f;\n"
           "    pack.temperature_c = 25.0f;\n    VGauge_Step(&settings, &pack, &state_in, &state_out, 100U);\n"
           "    SilSdk_Start();\n}\n"]
    probes = []
    for k, r in enumerate(rows, start=1):
        p = r["probe"]
        if p.get("helpers"):
            out.append(str(p["helpers"]).rstrip() + "\n")
        body = "".join(f"    {x};\n" for x in p.get("locals") or [])
        body += "\n    sil_probe_setup();\n" + "".join(f"    {x};\n" for x in p.get("steps") or [])
        export = f"sil_probe_{k}"
        out.append(f"/* {r['name']}: {p.get('says', '')} */\nint {export}(void)\n{{\n{body}"
                   f"    return ({p['expect']}) ? 1 : 0;\n}}\n")
        probes.append({"export": export, "function": r["name"], "op": r.get("op"), "says": str(p.get("says", ""))})
    return "\n".join(out), probes


def _bus_places(bus: Sequence[dict], texts: Mapping[str, str]) -> list:
    """The unanswered commands of the bus log with the lines of the firmware that define a hexadecimal constant of
    that value (command codes are written in hexadecimal; a decimal constant of the same value is something else)."""
    defines = []
    for path, text in sorted(texts.items()):
        for number, line in enumerate(text.splitlines(), start=1):
            m = re.match(r"\s*#\s*define\s+(\w+)\s+\(?\s*(?:\(\s*\w+\s*\)\s*)?(0[xX][0-9A-Fa-f]+)[uUlL]*\s*\)?\s*(?:/[/*].*)?$",
                         line)
            if m:
                defines.append((int(m.group(2), 0), f"{path}:{number} {m.group(1)}"))
    out = []
    for b in bus:
        value = int(b["value"], 16) if b.get("subcommand") else int(b["command"], 16)
        places = [where for v, where in defines if v == value][:3]
        out.append(dict(b, places=places))
    return out


def frame_notices(frames: Mapping) -> list:
    """Sentences about the frames of the system probe that a person who approves should see; information, no verdict."""
    out = []
    for e in frames.get("can") or []:
        if e["direction"] == "board" and e.get("dropped"):
            out.append(f"{e['dropped']} frame(s) {e['id']} the board sent to controller {e['controller']} were dropped: its "
                       "receive FIFO was full or it was not started (does the firmware read them?)")
        if e["direction"] == "board" and e.get("rejected"):
            out.append(f"{e['rejected']} frame(s) {e['id']} the board sent to controller {e['controller']} were rejected by "
                       "the filters the firmware set")
    sent = {e["controller"] for e in frames.get("can") or [] if e["direction"] == "sent" and e.get("frames")}
    for c in frames.get("can_started") or []:
        if c not in sent:
            out.append(f"the firmware started CAN controller {c} and sent no frame on it")
    for c, n in sorted((frames.get("can_unacked") or {}).items()):
        if n:
            out.append(f"frames of CAN controller {c} waited without an acknowledge in {n} period(s): no node took them "
                       "(CAN_ACK)")
    if frames.get("can_lost"):
        out.append(f"the log keeps {SIM_CAN_LOG_ENTRIES} identifiers; {frames['can_lost']} frame(s) of others are not in it")
    if frames.get("serial_lost"):
        out.append(f"the log keeps {SIM_SERIAL_CHANNELS} serial ports; {frames['serial_lost']} write(s) to others are not in it")
    # the lines of the frame table (2026-11-28)
    for f in frames.get("fields") or []:
        if f.get("clamped"):
            out.append(f"the field {f['line']!r} was kept in the range of its {f['length']} bit(s) in {f['clamped']} of the "
                       f"{f['sent']} frame(s) that went: the value left what the field holds (a factor too large?)")
    for f in frames.get("held") or []:
        if f.get("held"):
            out.append(f"the frame {f['id']} of the board was held back in {f['held']} period(s): a value of it was not a "
                       "finite number")
    for s in frames.get("signals") or []:
        if not s.get("seen"):
            out.append(f"the firmware sent no frame {s['id']} on CAN controller {s['controller']}, which {s['signal']} "
                       "reads: it stayed 0")
    for w in frames.get("switches") or []:
        if not w.get("periods_closed"):
            out.append(f"{w['slot']} never closed in the {w.get('periods', 0)} periods of the probe: no current could "
                       f"flow through {w['path']}")
    return out


#: the sizes of the logs of sim_can and sim_serial (SIM_CAN_LOG_ENTRIES, SIM_SERIAL_CHANNELS of their headers)
SIM_CAN_LOG_ENTRIES, SIM_SERIAL_CHANNELS = 64, 8


def _frames_of(lib, manifest: Mapping) -> Optional[dict]:
    """The logs of sim_can and sim_serial after the system probe (the child process), with what the lines of the frame
    table did (the "board" of the manifest), or None without any of them."""
    import ctypes
    if not (manifest.get("can") or manifest.get("serial") or manifest.get("board")):
        return None
    u32 = ctypes.c_uint32
    frames: dict = {}
    if manifest.get("can"):
        for fn in CAN_LOG_EXPORTS:
            getattr(lib, fn).restype = ctypes.c_int if fn in ("SimCan_LogExtended", "SimCan_Started") else u32
            getattr(lib, fn).argtypes = [] if fn in ("SimCan_LogEntries", "SimCan_LogEntriesLost") else [u32]
        lib.SimCan_LogByte.argtypes = [u32, u32]
        entries = []
        for i in range(int(lib.SimCan_LogEntries())):
            extended = bool(lib.SimCan_LogExtended(i))
            ident = int(lib.SimCan_LogId(i))
            dlc = int(lib.SimCan_LogDlc(i))
            entries.append({"controller": int(lib.SimCan_LogController(i)),
                            "direction": "sent" if int(lib.SimCan_LogDirection(i)) == 0 else "board",
                            "id": f"0x{ident:08X}" if extended else f"0x{ident:03X}", "extended": extended,
                            "frames": int(lib.SimCan_LogFrames(i)), "rejected": int(lib.SimCan_LogRejected(i)),
                            "dropped": int(lib.SimCan_LogDropped(i)), "first_ms": int(lib.SimCan_LogFirstMs(i)),
                            "last_ms": int(lib.SimCan_LogLastMs(i)), "min_gap_ms": int(lib.SimCan_LogMinGapMs(i)),
                            "max_gap_ms": int(lib.SimCan_LogMaxGapMs(i)), "dlc": dlc,
                            "bytes": " ".join(f"{int(lib.SimCan_LogByte(i, k)):02X}" for k in range(dlc))})
        frames["can"] = entries
        frames["can_lost"] = int(lib.SimCan_LogEntriesLost())
        frames["can_started"] = [c for c in range(4) if lib.SimCan_Started(c)]
        frames["can_waiting"] = {str(c): int(lib.SimCan_TxWaiting(c)) for c in range(4) if lib.SimCan_Started(c)}
        frames["can_unacked"] = {str(c): int(lib.SimCan_LogUnacked(c)) for c in range(4) if lib.SimCan_LogUnacked(c)}
    if manifest.get("serial"):
        for fn in SERIAL_LOG_EXPORTS:
            getattr(lib, fn).restype = u32
            getattr(lib, fn).argtypes = [] if fn in ("SimSerial_LogChannels", "SimSerial_LogLost") else [u32]
        lib.SimSerial_LogByte.argtypes = [u32, u32]
        ports = []
        for i in range(int(lib.SimSerial_LogChannels())):
            kept = int(lib.SimSerial_LogKept(i))
            ports.append({"key": int(lib.SimSerial_LogKey(i)), "writes": int(lib.SimSerial_LogWrites(i)),
                          "bytes": int(lib.SimSerial_LogBytes(i)), "last_ms": int(lib.SimSerial_LogLastMs(i)),
                          "last": " ".join(f"{int(lib.SimSerial_LogByte(i, k)):02X}" for k in range(kept))})
        frames["serial"] = ports
        frames["serial_lost"] = int(lib.SimSerial_LogLost())
    if manifest.get("board"):
        frames.update(_table_stats(lib, manifest["board"], sum(int(p[1]) for p in manifest["phases"])))
    return frames


def _table_stats(lib, layout: Mapping, periods: int) -> dict:
    """What the lines of the frame table did in the system probe (the SilBoard_ functions of the entry, layout of
    bms_core.adapter_board.probe_layout): the range of every field of a measured value, the frames held back, how
    often every signal of a frame of the firmware was 1, and how long every switch was closed."""
    import ctypes
    u32, i64 = ctypes.c_uint32, ctypes.c_int64
    out: dict = {"periods": periods}
    if layout.get("fields"):
        lib.SilBoard_FieldStats.argtypes = [u32, ctypes.POINTER(i64), ctypes.POINTER(i64), ctypes.POINTER(u32),
                                            ctypes.POINTER(u32)]
        lib.SilBoard_FieldStats.restype = ctypes.c_int
        lib.SilBoard_FrameHeld.argtypes = [u32]
        lib.SilBoard_FrameHeld.restype = u32
        fields = []
        for v, fd in enumerate(layout["fields"]):
            low, high, sent, clamped = i64(), i64(), u32(), u32()
            lib.SilBoard_FieldStats(v, ctypes.byref(low), ctypes.byref(high), ctypes.byref(sent), ctypes.byref(clamped))
            value = (lambda raw, fd=fd: round((raw - fd["offset"]) / fd["factor"], 6))
            fields.append(dict(fd, sent=int(sent.value), clamped=int(clamped.value), raw_low=int(low.value),
                               raw_high=int(high.value), low=value(low.value) if sent.value else None,
                               high=value(high.value) if sent.value else None))
        out["fields"] = fields
        out["held"] = [dict(f, held=int(lib.SilBoard_FrameHeld(int(f["index"])))) for f in layout["value_frames"]]
    if layout.get("signals"):
        lib.SilBoard_SignalStats.argtypes = [u32, ctypes.POINTER(u32), ctypes.POINTER(u32)]
        lib.SilBoard_SignalStats.restype = ctypes.c_int
        lib.SilBoard_FrameSeen.argtypes = [u32]
        lib.SilBoard_FrameSeen.restype = ctypes.c_int
        signals = []
        for k, s in enumerate(layout["signals"]):
            on, changes = u32(), u32()
            lib.SilBoard_SignalStats(k, ctypes.byref(on), ctypes.byref(changes))
            signals.append(dict(s, periods_on=int(on.value), changes=int(changes.value),
                                seen=bool(lib.SilBoard_FrameSeen(int(s["frame"])))))
        out["signals"] = signals
    if layout.get("switches"):
        lib.SilBoard_SwitchClosed.argtypes = [u32]
        lib.SilBoard_SwitchClosed.restype = u32
        out["switches"] = [dict(w, periods_closed=int(lib.SilBoard_SwitchClosed(int(w["which"]))), periods=periods)
                           for w in layout["switches"]]
    return out


#: a telemetry value below this is BMS_DUT_V2_TLM_NONE (-1.0e30f): a value the firmware does not have
_TLM_NONE_BELOW = -1.0e29
#: how the pages and the notes call the values of the telemetry that come from registers of the gauge
TELEMETRY_LABELS = {"max_group_voltage_v": "the highest cell voltage", "min_group_voltage_v": "the lowest cell voltage",
                    "pack_current_a": "the pack current", "temperature_c": "the temperature",
                    "soc_pct": "the state of charge"}
#: the inputs of the contract in the order of a probe phase's pack values, for the values that have one
_TLM_PACK_INDEX = {"max_group_voltage_v": 0, "min_group_voltage_v": 1, "pack_current_a": 2, "temperature_c": 3}


def _telemetry_of(lib, told: Sequence[Sequence[float]], phases: Sequence) -> dict:
    """What the telemetry of the entry said in the run of the contract (2026-11-28): for each value that comes from
    registers of the gauge (adapter_board.TELEMETRY_SOURCES) the periods in which the firmware had it, the first of
    them and its range, next to the range the pack had; and from the bus log how often the firmware read each
    register (acknowledged, refused, and for a block the selections through 0x44)."""
    from bms_core import adapter_board
    selections = {int(lib.GaugeSmbus_LogSubcommandValue(i)): int(lib.GaugeSmbus_LogSubcommandCount(i, 2))
                  for i in range(int(lib.GaugeSmbus_LogSubcommands()))
                  if int(lib.GaugeSmbus_LogSubcommandCommand(i)) == 0x44}
    values = []
    for index, (name, unit, registers, what) in enumerate(adapter_board.TELEMETRY_SOURCES):
        if not registers:
            continue
        has = [(k, row[index]) for k, row in enumerate(told) if row[index] > _TLM_NONE_BELOW]
        pack = None
        if name in _TLM_PACK_INDEX:
            given = [float(p[2][_TLM_PACK_INDEX[name]]) for p in phases]
            pack = [min(given), max(given)]
        values.append({
            "name": name, "unit": unit, "what": what,
            "registers": [{"register": f"{label} 0x{command:02X}", "reads": int(lib.GaugeSmbus_LogCount(command, 0)),
                           "refused": int(lib.GaugeSmbus_LogCount(command, 1)),
                           "through_0x44": None if sub is None else selections.get(sub, 0)}
                          for command, sub, label in registers],
            "periods": len(has), "first": has[0][0] if has else None,
            "low": min(v for _, v in has) if has else None, "high": max(v for _, v in has) if has else None,
            "pack": pack})
    return {"periods": len(told), "values": values}


def telemetry_notices(telemetry: Mapping) -> list:
    """What a reader of the firmware values of a run should know before the approval (information, never a verdict):
    a value the firmware asked no register for in the run of the contract, a value that never came although it asked,
    and a value that was missing in some of the periods after its first read."""
    total = int(telemetry.get("periods") or 0)
    found: dict = {}                    # (what happened, the registers, ...) -> the values it happened to, in their order
    for v in telemetry.get("values") or []:
        names = " or ".join(r["register"] for r in v["registers"])
        asked = sum(r["reads"] + r["refused"] + (r["through_0x44"] or 0) for r in v["registers"])
        if not v["periods"]:
            key = ("asked" if asked else "not read", names)
        elif v["periods"] < total - int(v["first"]):
            key = ("gap", names, total - int(v["first"]) - v["periods"], total - int(v["first"]))
        else:
            continue
        found.setdefault(key, []).append(TELEMETRY_LABELS.get(v["name"], v["name"]))
    out = []
    for key, labels in found.items():   # values of the same register that fared alike share one note
        what, names = " and ".join(labels), key[1]
        if key[0] == "not read":
            out.append(f"the firmware did not read {names} in this run: {what} {'has' if len(labels) == 1 else 'have'} "
                       "no value as the firmware has it")
        elif key[0] == "asked":
            out.append(f"{what} had no value in this run although the firmware asked for {names}: every read was "
                       "refused, or it took too few bytes of the register")
        else:
            out.append(f"{what} had no value in {key[2]} of the {key[3]} period(s) after the first read (a read that "
                       "was refused, or an MCU that did not run)")
    return out


def _probe_child(dll: str, manifest_path: str, out_path: str) -> int:
    """The child process of RulesBackend.probe: the run of the contract, the bus log, then every probe."""
    import ctypes
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    lib = ctypes.CDLL(dll)
    f12, u12, u6, i6 = ctypes.c_float * 12, ctypes.c_uint32 * 12, ctypes.c_uint32 * 6, ctypes.c_int32 * 6
    lib.bms_dut_step_v2.argtypes = ([ctypes.c_float] * 4 + [f12, u12, u6, i6, u6, i6] + [ctypes.POINTER(ctypes.c_int32)] * 2
                                    + [ctypes.POINTER(ctypes.c_uint32)])
    lib.GaugeSmbus_LogCount.argtypes = [ctypes.c_uint8, ctypes.c_uint32]
    for fn in ("GaugeSmbus_LogCount", "GaugeSmbus_LogSubcommands", "GaugeSmbus_LogSubcommandCount",
               "GaugeSmbus_LogSubcommandsLost"):
        getattr(lib, fn).restype = ctypes.c_uint32
    lib.GaugeSmbus_LogSubcommandCommand.argtypes = lib.GaugeSmbus_LogSubcommandValue.argtypes = [ctypes.c_uint32]
    lib.GaugeSmbus_LogSubcommandCommand.restype = ctypes.c_uint8
    lib.GaugeSmbus_LogSubcommandValue.restype = ctypes.c_uint16
    lib.GaugeSmbus_LogSubcommandCount.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    f8 = ctypes.c_float * 8
    lib.bms_dut_telemetry_v2.argtypes = [f8]
    thresholds = f12(*manifest["thresholds"])
    delays = u12(*([int(manifest["delay_ticks"])] * 12))
    count, tripped = u6(), i6()
    chg, dsg, mask = ctypes.c_int32(), ctypes.c_int32(), ctypes.c_uint32()
    lib.bms_dut_reset_v2()
    ticks, told, k = [], [], 0
    for name, periods, (vmax, vmin, current, temp) in manifest["phases"]:
        for _ in range(int(periods)):
            count_out, tripped_out = u6(), i6()
            rc = lib.bms_dut_step_v2(vmax, vmin, current, temp, thresholds, delays, count, tripped, count_out, tripped_out,
                                     ctypes.byref(chg), ctypes.byref(dsg), ctypes.byref(mask))
            count, tripped = count_out, tripped_out
            ticks.append({"k": k, "phase": name, "rc": rc, "chg": chg.value, "dsg": dsg.value, "mask": mask.value,
                          "halted": int(lib.SimMcu_Halted())})
            values = f8()                               # what the firmware has after this period (the telemetry)
            lib.bms_dut_telemetry_v2(values)
            told.append([float(v) for v in values])
            k += 1
    rest = [t for t in ticks if t["phase"] == manifest["phases"][0][0]]
    pulse = [t for t in ticks if t["phase"] == manifest["phases"][1][0]]
    on = next((t["k"] for t in rest if t["chg"] and t["dsg"]), None)
    off = next((t["k"] - pulse[0]["k"] for t in pulse if not t["dsg"]), None) if pulse else None
    halted = next((t["k"] for t in ticks if t["halted"]), None)
    period_ms = int(manifest.get("period_ms") or 100)
    checks = [
        {"what": "the start-up of the MCU ends and the MCU does not halt", "ok": halted is None,
         "detail": "no halt" if halted is None else f"halted in period {halted}"},
        {"what": f"both FETs are on within the first {len(rest) * period_ms / 1000:g} s", "ok": on is not None,
         "detail": "never" if on is None else f"from {on * period_ms / 1000:g} s on"},
        {"what": "an over-current in discharge switches the discharge FET off", "ok": off is not None,
         "detail": "it stays on" if off is None else f"{off} period(s) after the pulse began"},
    ]
    bus = []
    for command in range(256):
        reads_refused = int(lib.GaugeSmbus_LogCount(command, 1))
        writes_refused = int(lib.GaugeSmbus_LogCount(command, 3))
        if reads_refused or writes_refused:
            bus.append({"command": f"0x{command:02X}", "subcommand": False, "reads_refused": reads_refused,
                        "writes_refused": writes_refused,
                        "answered": int(lib.GaugeSmbus_LogCount(command, 0)) + int(lib.GaugeSmbus_LogCount(command, 2))})
    for i in range(int(lib.GaugeSmbus_LogSubcommands())):
        refused = int(lib.GaugeSmbus_LogSubcommandCount(i, 3))
        if refused:
            bus.append({"command": f"0x{int(lib.GaugeSmbus_LogSubcommandCommand(i)):02X}", "subcommand": True,
                        "value": f"0x{int(lib.GaugeSmbus_LogSubcommandValue(i)):04X}", "writes_refused": refused,
                        "answered": int(lib.GaugeSmbus_LogSubcommandCount(i, 2))})
    frames = _frames_of(lib, manifest)                  # before the row probes, which power the parts on again
    telemetry = _telemetry_of(lib, told, manifest["phases"])
    rows = []
    for p in manifest["probes"]:
        fn = getattr(lib, p["export"])
        fn.restype = ctypes.c_int
        rows.append(dict(p, ok=bool(fn())))
    result = {"system": {"checks": checks, "periods": len(ticks), "thresholds": manifest["thresholds"],
                         "delay_ticks": manifest["delay_ticks"],
                         "phases": [{"name": n, "periods": c, "pack": v} for n, c, v in manifest["phases"]]},
              "bus": bus, "rows": rows, "telemetry": telemetry}
    if frames is not None:
        result["frames"] = frames
    Path(out_path).write_text(json.dumps(result, indent=1), encoding="utf-8", newline="\n")
    return 0


def main(argv: Optional[list] = None) -> int:
    """``python -m bms_core.adapter_rules probe <dll> <manifest> <result>``: the child process of the probes (the
    launcher of the standalone bundle calls it for the same command)."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if len(argv) == 4 and argv[0] == "probe":
        return _probe_child(argv[1], argv[2], argv[3])
    print("bms_core.adapter_rules is started by RulesBackend.probe: probe <dll> <manifest> <result>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
