"""What is known about a firmware before a host MCU adapter is drafted, found without a language model.

Two things, both plain work on text: the sources of a copy and what a person typed.

* :func:`library_scan`: the functions the firmware calls inside its function bodies and does not define, sorted by
  their names into the operations a host MCU adapter has to stand in for (a bus read, a pin write, the time ...), the
  interrupt handlers and library callbacks the firmware defines, the vendor headers its sources name and the copy does
  not hold, and what its ``main`` calls before and inside its loop. It is a scan by name: it reads no vendor header
  and compiles nothing, so it proposes and proves nothing. A name that no rule places is listed as not sorted, never
  guessed, and a name the rules place wrongly is a person's to correct.
* :func:`form_notes`: the answers of the short form of page 2 (the structure of the pack electronics, where the
  firmware reads the FET states, which command turns every FET off, who runs the protections) as "name: value" lines
  for the notes of an adapter request (bms_core/adapter_ai.py, rule 13). A line is written only for an answer that
  was given.

Nothing here is sent anywhere and nothing here judges: the scan is an aid for the person who fills the form and reads
a draft, and the lines of the form reach a draft only as notes of the requester, which lift no rule of the request.

Independence: this module imports nothing of the platform.
"""

from __future__ import annotations

import re
from typing import Mapping, Optional, Sequence

#: the operations of a host MCU adapter, in the order a page shows them; the last two are no operation
OPERATIONS = ("Bus read", "Bus write", "Pin write", "Pin read", "Time", "Delay", "SPI transfer", "Analog read",
              "Bus (CAN, serial)", "Event", "No effect", "Not sorted")
NO_EFFECT, NOT_SORTED, EVENT = "No effect", "Not sorted", "Event"
#: the functions of a CAN controller or a serial port (2026-11-28): the platform parts sim_can and sim_serial
BUS_CAN_SERIAL = "Bus (CAN, serial)"

# What a name says, first match wins. The set-up words come first, so that "HAL_GPIO_Init" or "LL_GPIO_SetPinMode" is
# no pin write; the words of power modes come before "sleep", so that a low-power entry is no delay.
_RULES = (
    (EVENT, "asks the library to call the firmware back",
     r"(?i)register_?callback|callback_?set|enable_?event|irq_?handler|sysint_init|externalirq(open|enable)|nvic_enableirq"),
    (NO_EFFECT, "set-up",
     r"(?i)de_?init|init|config|cfg|setup|(^|_)open($|_)|(^|_)close($|_)|pin_?mode|drive_?mode|pull|speed|alternate|"
     r"access(enable|disable)|set_?frequency|calibrat"),
    (NO_EFFECT, "power mode", r"(?i)syspm|(^|_)pwr(_|$)|power|lowpower|(^|_)lpm(_|$)|stop_?mode|standby|deep_?sleep|hibernate"),
    (NO_EFFECT, "watchdog", r"(?i)iwdg|wwdg|wdt|wdg|watchdog"),
    (NO_EFFECT, "clock", r"(?i)(^|_)rcc(_|$)|clock|(^|_)clk(_|$)|(^|_)pll(_|$)|sysclk"),
    (BUS_CAN_SERIAL, "CAN or serial port: platform parts sim_can, sim_serial", r"(?i)(^|_)(fd)?can(fd)?(_|$)|uart|usart"),
    (NO_EFFECT, "USB or LIN: not modelled", r"(?i)(^|_)usb(_|$)|(^|_)lin(_|$)"),
    (NO_EFFECT, "interrupt masking", r"(?i)disable_?irq|enable_?irq|critical|set_?priority|clear_?pending|^__nop$"),
    (NO_EFFECT, "does nothing here", r"(?i)^unused$|^assert_param$|^assert$"),
    ("Bus read", "", r"(?i)(i2c|iic|smbus|twi).*(read|receive|recv|rx)"),
    ("Bus write", "", r"(?i)(i2c|iic|smbus|twi).*(write|transmit|send|tx)"),
    ("SPI transfer", "", r"(?i)spi.*(transfer|transmit|receive|recv|send|write|read|xfer|exchange)"),
    ("Analog read", "", r"(?i)(adc|sar).*(read|get_?value|get_?result|start|poll|scan|convert|sample|stop)"),
    ("Pin write", "", r"(?i)(gpio|ioport|bsp_pin).*(write|toggle|set|reset|clr|clear|inv)|^digitalwrite$"),
    ("Pin read", "", r"(?i)(gpio|ioport|bsp_pin).*(read|is_?input_?pin_?set|get)|^digitalread$"),
    ("Time", "", r"(?i)get_?tick|tick_?count|uptime|^millis$|^micros$|timer_read|get_?time(_?ms)?$"),
    ("Delay", "", r"(?i)delay|(^|_)m?sleep(_?ms)?$"),
)
_RULES = tuple((op, why, re.compile(rx)) for op, why, rx in _RULES)

#: vendor libraries by the headers that name them (a header the copy itself holds is not counted)
_LIBRARIES = (
    ("STM32 HAL", r"(?i)^stm32\w*_hal(_\w+)?\.h$|^stm32\w+xx\.h$"),
    ("STM32 LL", r"(?i)^stm32\w*_ll_\w+\.h$"),
    ("Infineon HAL (cyhal)", r"(?i)^cyhal(_\w+)?\.h$|^cybsp(_\w+)?\.h$"),
    ("Infineon PDL", r"(?i)^cy_pdl\.h$|^cy_(gpio|scb\w*|sysclk|syslib|sysint|syspm|tcpwm\w*|sar\w*|canfd|device\w*)\.h$"),
    ("Renesas FSP", r"(?i)^hal_data\.h$|^bsp_api\.h$|^common_data\.h$|^r_\w+\.h$"),
    ("NXP MCUXpresso SDK", r"(?i)^fsl_\w+\.h$"),
    ("TI DriverLib", r"(?i)^driverlib\.h$|^ti_msp_dl_config\.h$"),
    ("Microchip (Harmony or MCC)", r"(?i)^definitions\.h$|^mcc\.h$|^plib_\w+\.h$"),
    ("Zephyr", r"(?i)^zephyr\.h$"),
    ("FreeRTOS", r"(?i)^freertos\.h$|^task\.h$|^queue\.h$|^semphr\.h$|^timers\.h$"),
    ("CMSIS-RTOS", r"(?i)^cmsis_os2?\.h$"),
    ("CMSIS core", r"(?i)^core_cm\w+\.h$|^cmsis_(compiler|gcc|version)\.h$"),
)
_LIBRARIES = tuple((name, re.compile(rx)) for name, rx in _LIBRARIES)

_C_HEADERS = frozenset(
    "assert.h complex.h ctype.h errno.h fenv.h float.h inttypes.h iso646.h limits.h locale.h math.h setjmp.h signal.h "
    "stdalign.h stdarg.h stdatomic.h stdbool.h stddef.h stdint.h stdio.h stdlib.h stdnoreturn.h string.h tgmath.h "
    "threads.h time.h uchar.h wchar.h wctype.h".split())
_C_LIBRARY = frozenset(
    "abs atof atoi atol bsearch calloc ceil ceilf cos cosf exit exp expf fabs fabsf floor floorf fmax fmaxf fmin fminf "
    "fmod fmodf free isalnum isalpha isdigit isnan isinf isspace labs log log10 logf lround lroundf malloc memchr memcmp "
    "memcpy memmove memset offsetof pow powf printf putchar puts qsort rand realloc round roundf sin sinf snprintf "
    "sprintf sqrt sqrtf srand sscanf strcat strchr strcmp strcpy strlen strncat strncmp strncpy strrchr strstr strtod "
    "strtof strtol strtoul tan tanf tolower toupper va_arg va_copy va_end va_start vsnprintf vsprintf".split())
_KEYWORDS = frozenset(
    "if else for while do switch case default return break continue goto sizeof typedef struct union enum static extern "
    "const volatile register inline restrict void char short int long float double signed unsigned _Bool _Alignof "
    "_Alignas _Static_assert _Generic defined __attribute__ __asm __asm__ asm __declspec __extension__ __typeof__ typeof".split())
#: the exception handlers of a Cortex-M start-up file (a function named so is an interrupt handler; Error_Handler is not)
_CORE_HANDLERS = frozenset("NMI_Handler HardFault_Handler MemManage_Handler BusFault_Handler UsageFault_Handler SVC_Handler "
                           "DebugMon_Handler PendSV_Handler SysTick_Handler".split())

_SKIP = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', re.DOTALL)
_TOKEN = re.compile(r"[A-Za-z_]\w*|[{}()]")
_INFINITE_LOOP = re.compile(r"\b(?:while\s*\(\s*(?:1U?|true|TRUE)\s*\)|for\s*\(\s*;\s*;\s*\))")
PLACES_KEPT = 3            # places of a function a scan keeps (the first ones)
SCHEDULE_KEPT = 12         # names of a part of main() a scan keeps


def _plain(text: str, *, literals: bool = False) -> str:
    """``text`` without comments and, unless ``literals``, without the content of string and character literals; every
    line stays a line."""
    def blank(m):
        s = m.group(0)
        if not s.startswith("/"):
            return s if literals else '""'
        return ("\n" * s.count("\n")) + " "
    return _SKIP.sub(blank, text.replace("\r\n", "\n").replace("\r", "\n"))


_INCLUDE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*[<"]([^>"\n]+)[>"]', re.MULTILINE)


def _split_directives(plain: str) -> tuple:
    """(the text with every preprocessor directive taken out, [(line number, directive as one line)])."""
    lines, kept, directives, k = plain.split("\n"), [], [], 0
    while k < len(lines):
        if lines[k].lstrip().startswith("#"):
            first, parts = k, []
            while True:
                more = lines[k].rstrip().endswith("\\")
                parts.append(lines[k].rstrip().rstrip("\\"))
                kept.append("")
                k += 1
                if not more or k >= len(lines):
                    break
            directives.append((first + 1, " ".join(p.strip() for p in parts)))
        else:
            kept.append(lines[k])
            k += 1
    return "\n".join(kept), directives


def _calls(text: str, first_line: int = 1) -> list:
    """(name, line) of every "name(" in ``text`` that is no keyword and no call of a member (``a.b(``, ``a->b(``)."""
    found, line, seen = [], first_line, 0
    for m in re.finditer(r"([A-Za-z_]\w*)\s*\(", text):
        name = m.group(1)
        line += text.count("\n", seen, m.start())           # the lines are counted once, from match to match
        seen = m.start()
        j = m.start() - 1
        while j >= 0 and text[j] in " \t\n":
            j -= 1
        member = j >= 0 and (text[j] == "." or (text[j] == ">" and j > 0 and text[j - 1] == "-"))
        if name in _KEYWORDS or member:
            continue
        found.append((name, line))
    return found


def _scan_file(text: str) -> dict:
    """The function definitions, the calls inside function bodies, the macros and the includes of one source file."""
    code, directives = _split_directives(_plain(text))
    out = {"defined": {}, "params": {}, "calls": [], "macros": set(), "alias": {}, "bodies": {},
           # the name of a header is a string literal, so the includes are read from the text that keeps the literals
           "includes": [m.group(1).replace("\\", "/") for m in _INCLUDE.finditer(_plain(text, literals=True))]}
    for line, d in directives:
        m = re.match(r"#\s*define\s+([A-Za-z_]\w*)(\()?(.*)$", d)
        if not m:
            continue
        name, function_like, rest = m.group(1), bool(m.group(2)), m.group(3)
        if function_like:
            out["macros"].add(name)
            body = rest[rest.find(")") + 1:] if ")" in rest else ""
            out["calls"] += [(n, line) for n, _ in _calls(body)]
        elif re.fullmatch(r"\s*[A-Za-z_]\w*\s*", rest or ""):
            out["alias"][name] = rest.strip()              # "#define READ HAL_I2C_Mem_Read": a call of READ is a call of it
    tokens = [(m.group(0), m.start()) for m in _TOKEN.finditer(code)]
    depth, body_of, k = 0, None, 0                           # body_of: the function whose body the scan is in
    while k < len(tokens):
        tok, pos = tokens[k]
        if tok == "{":
            depth += 1
        elif tok == "}":
            depth = max(0, depth - 1)
            if depth == 0:
                if body_of is not None:
                    out["bodies"][body_of[0]] = (body_of[1], pos)
                body_of = None
        elif depth == 0 and tok not in "()" and tok not in _KEYWORDS and k + 1 < len(tokens) and tokens[k + 1][0] == "(":
            # "name(" at file level: a definition when "{" follows its closing ")", else a prototype or a declaration
            j, level = k + 1, 0
            while j < len(tokens):
                level += tokens[j][0] == "("
                level -= tokens[j][0] == ")"
                if level == 0:
                    break
                j += 1
            if j + 1 < len(tokens) and tokens[j + 1][0] == "{" and level == 0:
                out["defined"][tok] = 1 + code.count("\n", 0, pos)
                out["params"][tok] = code[tokens[k + 1][1] + 1:tokens[j][1]]
                body_of, depth, k = (tok, tokens[j + 1][1] + 1), 1, j + 2
                continue
            k = j
        k += 1
    for name, (start, end) in out["bodies"].items():
        out["calls"] += _calls(code[start:end], 1 + code.count("\n", 0, start))
    out["code"] = code
    return out


def _sort(name: str) -> tuple:
    """(operation, why) the name rules give a library function; ("Not sorted", "") when none places it."""
    for op, why, rx in _RULES:
        if rx.search(name):
            return op, why
    return NOT_SORTED, ""


def _event_kind(name: str, params: str) -> str:
    """Why a function the firmware defines is one the library or the MCU calls, "" when its name does not say so."""
    if name in _CORE_HANDLERS or re.fullmatch(r"\w+_IRQHandler", name):
        return "interrupt handler the firmware defines"
    if re.fullmatch(r"HAL_\w*Callback", name) or re.search(r"\b\w+_callback_args_t\b", params or ""):
        return "callback of the library the firmware defines"
    return ""


def _schedule(scans: Mapping[str, dict]) -> dict:
    """What ``main`` calls before its loop and inside it, by a scan of its text: {"main", "start", "loop",
    "loop_found"}; "main" is None when no source defines it."""
    for path in sorted(scans):
        s = scans[path]
        if "main" not in s["bodies"]:
            continue
        start, end = s["bodies"]["main"]
        body = s["code"][start:end]
        loop = _INFINITE_LOOP.search(body)

        def names(text: str) -> list:
            seen: list = []
            for n, _ in _calls(text):
                if n not in seen:
                    seen.append(n)
            return seen[:SCHEDULE_KEPT]
        if not loop:
            return {"main": f"{path}:{s['defined']['main']}", "start": names(body), "loop": [], "loop_found": False}
        return {"main": f"{path}:{s['defined']['main']}", "start": names(body[:loop.start()]),
                "loop": names(body[loop.end():]), "loop_found": True}
    return {"main": None, "start": [], "loop": [], "loop_found": False}


def library_scan(files: Mapping[str, str]) -> dict:
    """The scan by name of a firmware copy (module docstring). ``files`` maps the relative path of every .c and .h
    file to its text. Returns::

        {"files": <count>, "functions_defined": <count>,
         "libraries": [{"name": "STM32 HAL", "headers": ["stm32g0xx_hal.h"]}],     # recognised by a header name
         "missing_headers": [...],          # named by an #include, not in the copy, not a header of the C library
         "operations": [{"operation": <one of OPERATIONS>, "functions": [
             {"name", "calls": <count>, "where": ["path:line", ...], "why": <what the rule says, or "">}]}],
         "c_library": [...],                # called and provided by the compiler of the PC
         "schedule": {"main": "path:line" or None, "start": [...], "loop": [...], "loop_found": bool}}

    Every operation is in the list, in the order of OPERATIONS, also one without a function."""
    scans = {path: _scan_file(text) for path, text in files.items()}
    defined, params, macros, alias = {}, {}, set(), {}
    for path in sorted(scans):
        s = scans[path]
        for name, line in s["defined"].items():
            defined.setdefault(name, f"{path}:{line}")
            params.setdefault(name, s["params"].get(name, ""))
        macros |= s["macros"]
        alias.update(s["alias"])
    own = {p.replace("\\", "/").rsplit("/", 1)[-1].lower() for p in files}
    missing = sorted({h for s in scans.values() for h in s["includes"]
                      if h.rsplit("/", 1)[-1].lower() not in own and h.lower() not in _C_HEADERS})
    libraries = []
    for name, rx in _LIBRARIES:
        headers = [h for h in missing if rx.search(h.rsplit("/", 1)[-1])] + \
                  ([h for h in missing if h.lower().startswith("zephyr/")] if name == "Zephyr" else [])
        if headers:
            libraries.append({"name": name, "headers": sorted(set(headers))})
    called: dict = {}
    for path in sorted(scans):
        for name, line in scans[path]["calls"]:
            name = alias.get(name, name)
            if name in defined or name in macros or name in _KEYWORDS:
                continue
            entry = called.setdefault(name, {"name": name, "calls": 0, "where": []})
            entry["calls"] += 1
            if len(entry["where"]) < PLACES_KEPT:
                entry["where"].append(f"{path}:{line}")
    by_op = {op: [] for op in OPERATIONS}
    c_library = sorted(n for n in called if n in _C_LIBRARY)
    for name in sorted(called):
        if name in _C_LIBRARY:
            continue
        op, why = _sort(name)
        by_op[op].append({**called[name], "why": why})
    for name in sorted(defined):
        kind = _event_kind(name, params.get(name, ""))
        if kind:
            by_op[EVENT].append({"name": name, "calls": 0, "where": [defined[name]], "why": kind})
    return {"files": len(files), "functions_defined": len(defined), "libraries": libraries, "missing_headers": missing,
            "operations": [{"operation": op, "functions": by_op[op]} for op in OPERATIONS],
            "c_library": c_library, "schedule": _schedule(scans)}


# ----------------------------------------------------------------------------- the form of page 2 as notes
#: the two structures of the pack electronics a form knows: key -> (name, what it means)
STRUCTURES = {
    "gauge": ("Gauge IC + Host MCU", "The IC measures, protects and switches the FETs. The MCU reads it and sends commands."),
    "afe": ("AFE + Host MCU", "The IC measures. The MCU protects and switches the FETs."),
}
PROTECTIONS = ("COV", "CUV", "OCC", "OCD", "OT", "UT")
#: the answers of the form: key -> (the name of its line in the notes, the structures that ask for it)
FORM_FIELDS = {
    "bus_address": ("bus address of the IC", ("gauge", "afe")),
    "chg_state": ("CHG FET state is read from", ("gauge", "afe")),
    "dsg_state": ("DSG FET state is read from", ("gauge", "afe")),
    "chg_switch": ("the firmware switches the CHG FET with", ("afe",)),
    "dsg_switch": ("the firmware switches the DSG FET with", ("afe",)),
    "all_off": ("command that turns every FET off", ("gauge", "afe")),
    "all_off_then": ("after that command the IC", ("gauge", "afe")),
}
SORT_CHOICES = tuple(op for op in OPERATIONS if op != NOT_SORTED)


def default_ic_protections(structure: str) -> list:
    """The protections the IC runs when a person says nothing else: all six for a gauge IC, none for an AFE."""
    return list(PROTECTIONS) if structure == "gauge" else []


def _one_line(value) -> str:
    return " ".join(str(value or "").split())


def form_notes(structure: Optional[str], answers: Optional[Mapping] = None, *, series_cells: Optional[int] = None,
               ic_protections: Optional[Sequence[str]] = None, sorted_by_hand: Optional[Mapping[str, str]] = None) -> list:
    """The lines the form of page 2 adds to the notes of an adapter request (module docstring), in a fixed order.

    ``structure`` is a key of STRUCTURES or None for a person who chose none: then only what was typed is written, and
    with nothing typed the list is empty, so a request without the form is the request it was. ``answers`` maps the
    keys of FORM_FIELDS to what was typed (blanks and fields the structure does not ask for are left out).
    ``series_cells`` and ``ic_protections`` are written only with a structure. ``sorted_by_hand`` maps a library
    function to the operation a person chose for it. Raises ValueError for a structure or a protection it does not
    know."""
    if structure is not None and structure not in STRUCTURES:
        raise ValueError(f"unknown structure {structure!r} (it knows {', '.join(STRUCTURES)})")
    lines = []
    if structure is not None:
        name, said = STRUCTURES[structure]
        lines.append(f"structure: {name} ({'; '.join(s[0].lower() + s[1:] for s in said.rstrip('.').split('. '))})")
        if series_cells is not None:
            lines.append(f"cells in series: {int(series_cells)}")
    for key, (label, asked_by) in FORM_FIELDS.items():
        value = _one_line((answers or {}).get(key))
        if value and (structure is None or structure in asked_by):
            lines.append(f"{label}: {value}")
    if structure is not None and ic_protections is not None:
        unknown = [p for p in ic_protections if p not in PROTECTIONS]
        if unknown:
            raise ValueError(f"unknown protection {unknown[0]!r} (it knows {', '.join(PROTECTIONS)})")
        by_ic = [p for p in PROTECTIONS if p in ic_protections]
        by_fw = [p for p in PROTECTIONS if p not in ic_protections]
        lines.append(f"protections done by the IC: {', '.join(by_ic) or 'none'}")
        lines.append(f"protections done by the firmware: {', '.join(by_fw) or 'none'}")
    for name in sorted(sorted_by_hand or {}):
        choice = _one_line(sorted_by_hand[name])
        if choice:
            lines.append(f"library function {_one_line(name)}: {choice[0].lower()}{choice[1:]}")
    return lines


def join_notes(form_lines: Sequence[str], free_text: Optional[str]) -> str:
    """The notes of a request: the lines of the form, an empty line, then what the person typed below it. "" when both
    are empty, and the typed text alone when the form gave no line."""
    free = (free_text or "").strip("\n")
    if not form_lines:
        return free_text or ""
    return "\n".join(form_lines) + (("\n\n" + free) if free.strip() else "")
