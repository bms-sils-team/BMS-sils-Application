"""The board logic of page 2 and the entry it writes (bms_core/adapter_board.py, 2026-11-27).

The language is tried with lines that it takes and lines that it refuses, the pin names with the headers of the two
platform tables. Then a whole adapter is made from the tables for a firmware made up for this test (an STM32 HAL
application that reads SafetyStatus from the gauge, holds its own supply and has a key and a shutdown function):
the stand-ins, the split copy of its main file and the entry of its board logic, built with the platform parts with
MSVC and with clang. Steps of the contract show the order of one period: the start-up after the power-on, the FET
pins of the virtual gauge, the fault mask from the firmware's own read of SafetyStatus, the loss of a latched
supply after the firmware drops its hold pin, the wake, the key edge, the restart and the call of a command. No
real firmware and no model.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from bms_core import adapter_board as ab
from bms_core import adapter_rules as ar
from bms_core import adapter_split as sp
from bms_core import adapter_surface
from bms_core import dut_build_clang as dbc
from test_adapter_sim_parts import COMPILERS, _free

ROOT = Path(__file__).resolve().parents[2]
CLANG = dbc.find_clang()
needs_clang = pytest.mark.skipif(CLANG is None, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
STM32 = ar.load_table("stm32_hal")
CYHAL = ar.load_table("cyhal")
STM32_PINS = {"HOLD": (0, 1), "KEY": (0, 2), "LED": (1, 2)}


def _board(text: str, pins=STM32_PINS, functions=("App_RequestShutdown",)) -> ab.Board:
    return ab.parse_board(text, pins=pins, pins_spec=STM32.pins, functions=functions)


# --------------------------------------------------------------------------------------------- the language
def test_the_slots_take_conditions_and_the_others_keep_their_defaults():
    b = _board("held := MCU.HOLD = High   # own name\nMCU_Power_off := NOT held\n"
               "MCU_Wake := rise(Cmd.BUTTON) OR (fall(GaugeIC.ShutDown) AND Cmd.CHARGER_PRESENT)\n"
               "MCU.KEY := NOT Cmd.BUTTON\nFAULT_RESET := restart\nSHUTDOWN_REQUEST := call App_RequestShutdown()\n")
    assert b.latched and b.slots["MCU_Power_off"] == ("not", ("pin", "HOLD", (0, 1)))
    assert b.slots["MCU_Wake"][0] == "or" and b.inputs[0][:2] == ("KEY", (0, 2))
    assert b.slots["FAULT_RESET"] == "restart" and b.slots["SHUTDOWN_REQUEST"] == ("call", "App_RequestShutdown")
    assert b.slots["CHARGER"] == ("cmd", "CHARGER_PRESENT")              # the default
    assert b.given == ["MCU_Power_off", "MCU_Wake", "MCU.KEY", "FAULT_RESET", "SHUTDOWN_REQUEST"]
    empty = _board("")
    assert not empty.latched and empty.slots["MCU_Power_off"] == ("const", 0) and empty.inputs == []
    assert _board("MCU.PA7 := Cmd.HEARTBEAT").inputs[0][:2] == ("PA7", (0, 7))   # a pin as the table writes one


@pytest.mark.parametrize("text, words", [
    ("MCU_Power_off := MCU.HOLDX = Low", r"MCU.HOLDX is no pin of the firmware \(its pin names: HOLD, KEY, LED\)"),
    ("MCU_Wake := rise(Cmd.PRESS)", "Cmd.PRESS is no command"),
    ("MCU_Wake := GaugeIC.FUSE", "GaugeIC.FUSE is no state of the virtual gauge"),
    ("MCU_Power_off := MCU.HOLD = Half", "after = comes Low or High"),
    ("MCU_Power_off := (MCU.HOLD", "the line ends too early"),
    ("MCU_Power_off MCU.HOLD", "a line is: slot := value"),
    ("MCU_Power_off := 0\nMCU_Power_off := 1", "line 2: MCU_Power_off is set twice"),
    ("MCU.KEY := NOT MCU.KEY", "driven from itself"),
    ("SHUTDOWN_REQUEST := call Nothing()", r"Nothing\(\) is no function"),
    ("FAULT_RESET := sometimes", "FAULT_RESET is restart or none"),
    ("MCU_Wake := 2", "0 or 1"),
    ("MCU_Wake := x", "x is neither a signal"),
    ("Cmd.BUTTON := 1", "cannot be set"),
    ("MCU_Wake := Cmd.BUTTON; system()", "not understood"),
])
def test_a_line_that_is_not_taken_is_named_with_why(text, words):
    with pytest.raises(ab.BoardError, match=words):
        _board(text)


def test_the_pin_names_come_from_the_firmware_headers_by_the_table():
    st = {"Core/Inc/main.h": "#define HOLD_Pin GPIO_PIN_1\n#define HOLD_GPIO_Port GPIOA\n"
                             "#define LED_Pin GPIO_PIN_12\n#define LED_GPIO_Port GPIOC\n#define ODD_Pin GPIO_PIN_3\n"}
    assert ab.pin_names(STM32.pins, st) == {"HOLD": (0, 1), "LED": (2, 12)}   # ODD has no port
    cy = {"pins.h": "#define PIN_HOLD P8_2   /* hold */\n#define PIN_KEY  P11_5\n#define NOT_A_PIN 3U\n"}
    assert ab.pin_names(CYHAL.pins, cy) == {"PIN_HOLD": (8, 2), "PIN_KEY": (11, 5)}
    assert ab.pin_of("P0_4", {}, CYHAL.pins) == (0, 4) and ab.pin_of("PB3", {}, STM32.pins) == (1, 3)
    assert ab.functions_without_arguments({"a.h": "void A(void);\nint B(int x);\n/* void C(void); */\n"}) == {"A": "a.h"}


def test_the_entry_has_one_memory_per_edge_and_drives_no_pin_it_was_not_given():
    entry = ab.entry_file(_board("MCU_Wake := rise(Cmd.BUTTON) OR rise(Cmd.CHARGER_PRESENT)"), series_cells=4,
                          charger_voltage_v=16.8)["content"]
    assert entry.isascii() and "SimMcu_PinDrive" not in entry and "SIL_INPUTS" not in entry
    assert entry.count("static int s_sil_memory_") == 2 and "#define SIL_CHARGER_VOLTAGE_V  16.8f" in entry
    assert "MCU_Wake := (rise(Cmd.BUTTON) OR rise(Cmd.CHARGER_PRESENT))" in entry
    level = ab.entry_file(_board("MCU_Power_off := GaugeIC.ShutDown\nMCU.KEY := NOT Cmd.BUTTON"), series_cells=3,
                          charger_voltage_v=12.6)["content"]
    assert "sil_slot_wake" not in level and "a supply that is a level" in level and "woke" not in level
    with pytest.raises(ab.BoardError, match="1 to 4 cells"):
        ab.entry_file(_board(""), series_cells=5, charger_voltage_v=16.8)
    with pytest.raises(ab.BoardError, match="no header of the firmware declares it"):
        ab.entry_file(_board("SHUTDOWN_REQUEST := call App_RequestShutdown()"), series_cells=4, charger_voltage_v=16.8)


# --------------------------------------------------------------------------------------------- a whole adapter
FIRMWARE = {
    "Core/Inc/main.h": """\
#ifndef MAIN_H
#define MAIN_H
#include "stm32f4xx_hal.h"

#define HOLD_Pin GPIO_PIN_1
#define HOLD_GPIO_Port GPIOA
#define KEY_Pin GPIO_PIN_2
#define KEY_GPIO_Port GPIOA
#define LED_Pin GPIO_PIN_2
#define LED_GPIO_Port GPIOB

void Error_Handler(void);
#endif
""",
    "Core/Inc/app.h": """\
#ifndef APP_H
#define APP_H
#include <stdint.h>
#include "main.h"

void App_Init(I2C_HandleTypeDef *bus);
void App_Run(void);
void App_RequestShutdown(void);
uint32_t App_Passes(void);
uint32_t App_Starts(void);
uint32_t App_KeyEdges(void);
uint32_t App_LastTick(void);
#endif
""",
    "Core/Src/app.c": """\
#include "app.h"

#define GAUGE_ADDRESS 0x16U
#define CMD_SAFETY_STATUS 0x51U

static I2C_HandleTypeDef *s_bus;
static uint32_t s_passes;
static uint32_t s_starts;
static uint32_t s_key_edges;
static uint32_t s_last_tick;
static int s_shutdown;
static uint32_t s_safety;

void App_Init(I2C_HandleTypeDef *bus)
{
    s_bus = bus;
    s_passes = 0U;
    s_key_edges = 0U;
    s_shutdown = 0;
    s_starts++;
}

void App_Run(void)
{
    uint8_t rx[6];

    s_passes++;
    s_last_tick = HAL_GetTick();
    if ((HAL_I2C_Mem_Read(s_bus, GAUGE_ADDRESS, CMD_SAFETY_STATUS, I2C_MEMADD_SIZE_8BIT, rx, 6U, 10U) == HAL_OK) &&
        (rx[0] == 4U)) {
        s_safety = (uint32_t)rx[1] | ((uint32_t)rx[2] << 8) | ((uint32_t)rx[3] << 16) | ((uint32_t)rx[4] << 24);
    }
    HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin, (s_safety != 0U) ? GPIO_PIN_SET : GPIO_PIN_RESET);
    if ((s_shutdown != 0) || (s_key_edges != 0U)) {
        HAL_GPIO_WritePin(HOLD_GPIO_Port, HOLD_Pin, GPIO_PIN_RESET);
    }
}

void App_RequestShutdown(void)
{
    s_shutdown = 1;
}

void HAL_GPIO_EXTI_Callback(uint16_t GPIO_Pin)
{
    if (GPIO_Pin == KEY_Pin) {
        s_key_edges++;
    }
}

uint32_t App_Passes(void) { return s_passes; }
uint32_t App_Starts(void) { return s_starts; }
uint32_t App_KeyEdges(void) { return s_key_edges; }
uint32_t App_LastTick(void) { return s_last_tick; }
""",
    "Core/Src/main.c": """\
#include "main.h"
#include "app.h"

I2C_HandleTypeDef hi2c1;

static void MX_GPIO_Init(void)
{
    GPIO_InitTypeDef init = {0};

    __HAL_RCC_GPIOA_CLK_ENABLE();
    HAL_GPIO_WritePin(HOLD_GPIO_Port, HOLD_Pin, GPIO_PIN_SET);
    init.Pin = HOLD_Pin;
    init.Mode = GPIO_MODE_OUTPUT_PP;
    init.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(HOLD_GPIO_Port, &init);
    init.Pin = LED_Pin;
    HAL_GPIO_Init(LED_GPIO_Port, &init);
    init.Pin = KEY_Pin;
    init.Mode = GPIO_MODE_IT_FALLING;
    init.Pull = GPIO_PULLUP;
    HAL_GPIO_Init(KEY_GPIO_Port, &init);
}

int main(void)
{
    HAL_Init();
    MX_GPIO_Init();
    hi2c1.Instance = I2C1;
    if (HAL_I2C_Init(&hi2c1) != HAL_OK) {
        Error_Handler();
    }
    App_Init(&hi2c1);
    while (1) {
        App_Run();
        HAL_Delay(10);
    }
}

void Error_Handler(void)
{
    while (1) {
    }
}
""",
}

BOARD = """\
MCU_Power_off := MCU.HOLD = Low
MCU_Wake := rise(Cmd.BUTTON)
MCU.KEY := NOT Cmd.BUTTON
FAULT_RESET := restart
SHUTDOWN_REQUEST := call App_RequestShutdown()
"""

PROBE_C = """\
#include <stdint.h>
#include "app.h"
#include "sim_mcu.h"

uint32_t T_Passes(void) { return App_Passes(); }
uint32_t T_Starts(void) { return App_Starts(); }
uint32_t T_KeyEdges(void) { return App_KeyEdges(); }
uint32_t T_LastTick(void) { return App_LastTick(); }
int T_Pin(uint32_t port, uint32_t pin) { return SimMcu_PinLevel(port, pin); }
"""

ENTRY_EXPORTS = ["bms_dut_reset_v2", "bms_dut_command_v2", "bms_dut_telemetry_v2", "T_Passes", "T_Starts", "T_KeyEdges",
                 "T_LastTick", "T_Pin", "bms_dut_step_v2"]


def _adapter(tmp: Path) -> tuple:
    fw = tmp / "fw"
    for rel, text in FIRMWARE.items():
        (fw / rel).parent.mkdir(parents=True, exist_ok=True)
        (fw / rel).write_text(text, encoding="ascii", newline="\n")
    scan = adapter_surface.scan_copy(fw, FIRMWARE)
    res = ar.resolve(scan["needs"], ar.choose_table(scan["needs"]["missing_headers"]))
    adapter, platform = tmp / "adapter", tmp / "platform"
    files = ar.standin_files(res, FIRMWARE)
    for f in files:
        (adapter / f["path"]).parent.mkdir(parents=True, exist_ok=True)
        (adapter / f["path"]).write_text(f["content"], encoding="ascii", newline="\n")
    aa._write_platform_parts(platform, ["virtual_gauge", "sim_mcu", "gauge_smbus"])
    split = sp.split_main(CLANG, fw, scan["entry"]["path"], [fw / "Core/Inc", adapter, platform])
    (adapter / sp.OUTPUT_NAME).write_text(split.text, encoding="ascii", newline="\n")
    funcs = ab.functions_without_arguments(FIRMWARE)
    board = ab.parse_board(BOARD, pins=ab.pin_names(res.table.pins, FIRMWARE), pins_spec=res.table.pins,
                           functions=sorted(funcs))
    entry = ab.entry_file(board, series_cells=4, charger_voltage_v=16.8, shutdown_header=funcs["App_RequestShutdown"])
    (adapter / entry["path"]).write_text(entry["content"], encoding="ascii", newline="\n")
    (adapter / "t_probe.c").write_text(PROBE_C, encoding="ascii", newline="\n")
    left_out = [o["path"] for o in scan["left_out"]]
    return fw, adapter, platform, left_out


class Pack:
    """Steps of the contract with the thresholds of a made-up requirement set."""

    def __init__(self, lib):
        self.lib = lib
        self.F12, self.U12, self.U6, self.I6 = ctypes.c_float * 12, ctypes.c_uint32 * 12, ctypes.c_uint32 * 6, ctypes.c_int32 * 6
        lib.bms_dut_step_v2.argtypes = ([ctypes.c_float] * 4 + [self.F12, self.U12, self.U6, self.I6, self.U6, self.I6]
                                        + [ctypes.POINTER(ctypes.c_int32)] * 2 + [ctypes.POINTER(ctypes.c_uint32)])
        lib.bms_dut_command_v2.argtypes = [ctypes.c_float * 16]
        for fn in ("T_Passes", "T_Starts", "T_KeyEdges", "T_LastTick"):
            getattr(lib, fn).restype = ctypes.c_uint32
        lib.T_Pin.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        self.thresholds = self.F12(4.25, 4.15, 2.5, 2.8, 12.0, 1.0, -26.0, -1.0, 55.0, 50.0, -20.0, -15.0)
        self.delays = self.U12(*([5] * 12))
        self.count, self.tripped = self.U6(), self.I6()
        self.commands = [1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0] + [0.0] * 9

    def command(self, **values) -> None:
        names = list(ab.COMMANDS)
        for k, v in values.items():
            self.commands[names.index(k)] = float(v)
        self.lib.bms_dut_command_v2((ctypes.c_float * 16)(*self.commands))

    def step(self, vmax: float = 3.8) -> tuple:
        chg, dsg, mask = ctypes.c_int32(), ctypes.c_int32(), ctypes.c_uint32()
        count_out, tripped_out = self.U6(), self.I6()
        rc = self.lib.bms_dut_step_v2(vmax, 3.7, -2.0, 25.0, self.thresholds, self.delays, self.count, self.tripped,
                                      count_out, tripped_out, ctypes.byref(chg), ctypes.byref(dsg), ctypes.byref(mask))
        self.count, self.tripped = count_out, tripped_out
        return rc, chg.value, dsg.value, mask.value


def _build_entry(compiler: str, tmp: Path, sources, include_dirs):
    """The DUT build of the platform (the entry checked against bms_dut_v2.h) with the probes exported too."""
    from bms_core import dut_build as db
    def_file = tmp / "board_test.def"
    def_file.write_text("LIBRARY board_test\nEXPORTS\n" + "".join(f"    {e}\n" for e in ENTRY_EXPORTS), encoding="ascii",
                        newline="\n")
    build = db.build_dut if compiler == "msvc" else dbc.build_dut_clang
    built = build(sources, include_dirs, tmp / f"out_{compiler}", name="board_test", def_file=def_file)
    assert built.ok, f"{compiler}: {built.reason}\n{(built.record or {}).get('log_tail', '')}"
    return ctypes.CDLL(str(built.dll))


@needs_clang
@pytest.mark.parametrize("compiler", COMPILERS)
def test_a_whole_adapter_from_the_tables_runs_the_board_of_its_logic(tmp_path, compiler):
    fw, adapter, platform, left_out = _adapter(tmp_path)
    sources, include_dirs = aa.build_inputs(fw, adapter, left_out, platform)
    lib = _build_entry(compiler, tmp_path, sources, include_dirs)
    pack = Pack(lib)
    try:
        lib.bms_dut_reset_v2()
        pack.command()
        assert pack.step() == (0, 1, 1, 0)                     # start-up and the first pass in the first period
        assert (lib.T_Starts(), lib.T_Passes(), lib.T_LastTick()) == (1, 1, 0)
        assert lib.T_Pin(0, 1) == 1                            # the firmware holds its supply
        pack.step()
        assert (lib.T_Passes(), lib.T_LastTick()) == (2, 100)  # the time of the MCU moved on by one period
        results = [pack.step(4.3) for _ in range(6)]           # over-voltage for longer than the delay
        assert results[-1] == (0, 0, 1, 0x1)                   # CHG off; COV from the SafetyStatus the firmware read
        assert lib.T_Pin(1, 2) == 1                            # and the firmware saw it (its LED)
        for _ in range(7):
            pack.step(3.8)
        assert pack.step()[3] == 0
        pack.command(SHUTDOWN_REQUEST=1)                       # the command calls App_RequestShutdown
        pack.step()
        assert lib.T_Pin(0, 1) == 0                            # ... the firmware dropped its hold pin
        passes = lib.T_Passes()
        pack.command(SHUTDOWN_REQUEST=0)
        assert pack.step() == (0, 1, 1, 0) and lib.T_Passes() == passes   # no supply: the gauge alone
        pack.command(BUTTON=1)                                 # the wake; the key is low from the first pass on
        pack.step()
        assert (lib.T_Starts(), lib.T_Passes(), lib.T_KeyEdges()) == (2, 1, 0)   # no edge in the period of the wake
        pack.command(BUTTON=0)
        pack.step()
        pack.command(BUTTON=1)                                 # a press while the MCU runs: a falling edge
        pack.step()
        assert lib.T_KeyEdges() == 1 and lib.T_Pin(0, 1) == 0
        pack.command(BUTTON=0)
        pack.step()                                            # no supply from this period on
        pack.command(FAULT_RESET=1)                            # a restart needs the supply
        pack.step()
        assert lib.T_Starts() == 2
        pack.command(BUTTON=1, FAULT_RESET=0)
        pack.step()
        assert lib.T_Starts() == 3
        pack.command(BUTTON=0)
        pack.step()
        pack.command(FAULT_RESET=1)                            # now a restart of a running MCU
        pack.step()
        assert (lib.T_Starts(), lib.T_Passes()) == (4, 1)
    finally:
        _free(lib)


@needs_clang
def test_the_draft_files_of_a_whole_adapter_pass_the_check_of_a_draft(tmp_path):
    fw, adapter, platform, left_out = _adapter(tmp_path)
    files = [{"path": p.relative_to(adapter).as_posix(), "purpose": "generated", "content": p.read_text(encoding="ascii")}
             for p in sorted(adapter.rglob("*")) if p.is_file() and p.name != "t_probe.c"]
    draft = {"summary": "s", "files": files, "platform_parts": ["virtual_gauge", "sim_mcu", "gauge_smbus"],
             "mapping": {"step": "", "inputs": [], "outputs": [], "configuration": [], "state": "", "stand_ins": [],
                         "excluded_sources": [{"path": p, "why": "rule"} for p in left_out],
                         "gauge_registers": [], "gauge_settings": [], "assumptions": [], "open_questions": []}}
    firmware = [{"path": rel} for rel in FIRMWARE]
    assert aa.check_draft(draft, firmware) is None
    items = aa.review_items(files)
    assert [i["path"] for i in items] == [ab.ENTRY_NAME]       # the null check of the contract's arrays, nothing else
