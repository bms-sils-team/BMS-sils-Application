"""The telemetry of an adapter from the tables: what the firmware last read from the gauge (2026-11-28).

Until then the entry of such an adapter filled one value of the telemetry, the supply of the MCU, and the plots of a
run showed no value "as the firmware has it". Firmware of a pack with a gauge IC has the values it read from that IC
over the bus, and the bus part of the platform sees every read (dut/parts/gauge_smbus, its tap). So the entry now hands
the platform the highest and the lowest cell voltage, the current, the temperature and the state of charge as the
firmware last read them (bms_core/adapter_board.py, _SIL_TELEMETRY), without a name of the firmware and without a
model.

The firmware is made up for these tests: an STM32 HAL application that reads its gauge in every pass of its loop and
keeps what it read in variables of its own, with a flag per value that says whether the last read worked. A test
function hands those variables out, so the tests can ask the question that matters: is the telemetry, in every
period, what the firmware itself has? Two ways to read are tried: the blocks through ManufacturerBlockAccess 0x44
with Current and RelativeStateOfCharge as words; and DAStatus1 directly with only the bytes of two cells,
Temperature as a word in turn with the block. Expectations:

* in every period the values equal the firmware's own, in the units of the contract, and the pack's within the step
  of the register; a value read every fourth pass stays the one the firmware keeps in between;
* before the first read, while the MCU has no supply and while it stands in a halt nothing has a value but the supply;
* on a lost bus a value has none from the pass in which its read failed, and it comes back with the bus;
* a value the firmware never reads has none, and so has one of which it takes fewer bytes than the cells of the pack
  need; of two registers of the temperature the one asked for last counts;
* calling the entry changes nothing: the outputs of the contract and the passes of the firmware are the same with
  and without it;
* a draft from the tables says in its mapping where the values come from, its probe says what the firmware read in
  the run of the contract and notes a value without a register, and the command line prints both.

No real firmware and no model.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import numpy as np
import pytest

from bms_core import adapter_ai as aa
from bms_core import adapter_board as ab
from bms_core import adapter_rules as ar
from bms_core import adapter_split as sp
from bms_core import adapter_surface
from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from bms_core.cli import main
from test_adapter_board import BOARD, CLANG, FIRMWARE, needs_clang
from test_adapter_sim_parts import COMPILERS, _free

APP_H = """\
#ifndef APP_H
#define APP_H
#include <stdint.h>
#include "main.h"

/* what this firmware has of its gauge; a flag says whether the last read of the value worked */
typedef struct {
    int cells_valid;
    uint16_t cell_mv[4];
    int current_valid;
    int16_t current_ma;
    int temperature_valid;
    uint16_t temperature_dk;
    int soc_valid;
    uint16_t soc_pct;
    uint32_t passes;
} AppValues;

void App_Init(I2C_HandleTypeDef *bus);
void App_Run(void);
void App_RequestShutdown(void);
const AppValues *App_Values(void);
#endif
"""

APP_HEAD = """\
#include "app.h"

#define GAUGE_ADDRESS 0x16U
#define CMD_TEMPERATURE 0x08U
#define CMD_CURRENT 0x0AU
#define CMD_RELATIVE_SOC 0x0DU
#define CMD_BLOCK_ACCESS 0x44U
#define CMD_DA_STATUS_1 0x71U
#define MAC_DA_STATUS_1 0x0071U
#define MAC_DA_STATUS_2 0x0072U
#define SOC_EVERY 4U

static I2C_HandleTypeDef *s_bus;
static AppValues s_values;
static uint32_t s_key_edges;
static int s_shutdown;

static uint16_t word_at(const uint8_t *data, uint32_t at)
{
    return (uint16_t)((uint16_t)data[at] | (uint16_t)((uint16_t)data[at + 1U] << 8));
}

static int read_word(uint8_t command, uint16_t *value)
{
    uint8_t rx[3];

    if (HAL_I2C_Mem_Read(s_bus, GAUGE_ADDRESS, command, I2C_MEMADD_SIZE_8BIT, rx, 3U, 10U) != HAL_OK) {
        return 0;
    }
    *value = word_at(rx, 0U);
    return 1;
}

/* a block through ManufacturerBlockAccess: [count + 2][subcommand low][subcommand high][data ...] */
static int read_block(uint16_t which, uint8_t *data, uint16_t size)
{
    uint8_t select[3];

    select[0] = 2U;
    select[1] = (uint8_t)(which & 0xFFU);
    select[2] = (uint8_t)(which >> 8);
    if (HAL_I2C_Mem_Write(s_bus, GAUGE_ADDRESS, CMD_BLOCK_ACCESS, I2C_MEMADD_SIZE_8BIT, select, 3U, 10U) != HAL_OK) {
        return 0;
    }
    if (HAL_I2C_Mem_Read(s_bus, GAUGE_ADDRESS, CMD_BLOCK_ACCESS, I2C_MEMADD_SIZE_8BIT, data, size, 10U) != HAL_OK) {
        return 0;
    }
    return ((data[1] == select[1]) && (data[2] == select[2])) ? 1 : 0;
}

void App_Init(I2C_HandleTypeDef *bus)
{
    uint32_t i;

    s_bus = bus;
    s_values.cells_valid = 0;
    for (i = 0U; i < 4U; i++) {
        s_values.cell_mv[i] = 0U;
    }
    s_values.current_valid = 0;
    s_values.current_ma = 0;
    s_values.temperature_valid = 0;
    s_values.temperature_dk = 0U;
    s_values.soc_valid = 0;
    s_values.soc_pct = 0U;
    s_values.passes = 0U;
    s_key_edges = 0U;
    s_shutdown = 0;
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

const AppValues *App_Values(void)
{
    return &s_values;
}

"""

#: the blocks through block access, Current in every pass and RelativeStateOfCharge in every fourth
APP_BLOCK_ACCESS = APP_HEAD + """\
void App_Run(void)
{
    uint8_t rx[36];
    uint16_t value = 0U;
    uint32_t i;

    s_values.passes++;
    if (s_key_edges != 0U) {
        Error_Handler();        /* a key press stops this firmware in its endless loop */
    }
    s_values.cells_valid = read_block(MAC_DA_STATUS_1, rx, 36U);
    if (s_values.cells_valid != 0) {
        for (i = 0U; i < 4U; i++) {
            s_values.cell_mv[i] = word_at(rx, 3U + (2U * i));
        }
    }
    s_values.current_valid = read_word(CMD_CURRENT, &value);
    if (s_values.current_valid != 0) {
        s_values.current_ma = (int16_t)value;
    }
    s_values.temperature_valid = read_block(MAC_DA_STATUS_2, rx, 36U);
    if (s_values.temperature_valid != 0) {
        s_values.temperature_dk = word_at(rx, 3U + 10U);
    }
    if ((s_values.passes % SOC_EVERY) == 1U) {
        s_values.soc_valid = read_word(CMD_RELATIVE_SOC, &value);
        if (s_values.soc_valid != 0) {
            s_values.soc_pct = value;
        }
    }
    if (s_shutdown != 0) {
        HAL_GPIO_WritePin(HOLD_GPIO_Port, HOLD_Pin, GPIO_PIN_RESET);
    }
}
"""

#: DAStatus1 directly with the count and the bytes of two cells; the temperature in turn from Temperature (an even
#: pass) and from DAStatus2 (an odd pass); no current and no state of charge
APP_DIRECT = APP_HEAD + """\
void App_Run(void)
{
    uint8_t rx[36];
    uint16_t value = 0U;

    s_values.passes++;
    s_values.cells_valid =
        (HAL_I2C_Mem_Read(s_bus, GAUGE_ADDRESS, CMD_DA_STATUS_1, I2C_MEMADD_SIZE_8BIT, rx, 5U, 10U) == HAL_OK) ? 1 : 0;
    if (s_values.cells_valid != 0) {
        s_values.cell_mv[0] = word_at(rx, 1U);
        s_values.cell_mv[1] = word_at(rx, 3U);
    }
    if ((s_values.passes % 2U) == 0U) {
        s_values.temperature_valid = read_word(CMD_TEMPERATURE, &value);
        if (s_values.temperature_valid != 0) {
            s_values.temperature_dk = value;
        }
    } else {
        s_values.temperature_valid = read_block(MAC_DA_STATUS_2, rx, 36U);
        if (s_values.temperature_valid != 0) {
            s_values.temperature_dk = word_at(rx, 3U + 10U);
        }
    }
    if (s_shutdown != 0) {
        HAL_GPIO_WritePin(HOLD_GPIO_Port, HOLD_Pin, GPIO_PIN_RESET);
    }
}
"""

BLOCK_ACCESS_FW = dict(FIRMWARE, **{"Core/Inc/app.h": APP_H, "Core/Src/app.c": APP_BLOCK_ACCESS})
DIRECT_FW = dict(FIRMWARE, **{"Core/Inc/app.h": APP_H, "Core/Src/app.c": APP_DIRECT})

PROBE_C = """\
#include <stdint.h>
#include "app.h"

/* the made-up firmware's own values, for the tests */
int32_t T_Value(uint32_t index)
{
    const AppValues *v = App_Values();
    int32_t value;

    if (index == 0U) {
        value = (int32_t)v->cells_valid;
    } else if (index <= 4U) {
        value = (int32_t)v->cell_mv[index - 1U];
    } else if (index == 5U) {
        value = (int32_t)v->current_valid;
    } else if (index == 6U) {
        value = (int32_t)v->current_ma;
    } else if (index == 7U) {
        value = (int32_t)v->temperature_valid;
    } else if (index == 8U) {
        value = (int32_t)v->temperature_dk;
    } else if (index == 9U) {
        value = (int32_t)v->soc_valid;
    } else if (index == 10U) {
        value = (int32_t)v->soc_pct;
    } else {
        value = (int32_t)v->passes;
    }
    return value;
}
"""

EXPORTS = ["bms_dut_reset_v2", "bms_dut_command_v2", "bms_dut_telemetry_v2", "bms_dut_bus_lost_v2", "T_Value",
           "bms_dut_step_v2"]
MAX_V, MIN_V, CURRENT, TEMPERATURE, SOC, STATUS, SUPPLY, SPARE = range(8)
PASSES = 11                                 # the index of T_Value that gives the passes of the loop


def _built(compiler: str, tmp: Path, files: dict, cells: int):
    """A whole adapter from the tables for the made-up firmware, as test_adapter_board builds one, with the entry for
    ``cells`` cells in series and the firmware's own values exported."""
    fw = tmp / "fw"
    for rel, text in files.items():
        (fw / rel).parent.mkdir(parents=True, exist_ok=True)
        (fw / rel).write_text(text, encoding="ascii", newline="\n")
    scan = adapter_surface.scan_copy(fw, files)
    res = ar.resolve(scan["needs"], ar.choose_table(scan["needs"]["missing_headers"]))
    adapter, platform = tmp / "adapter", tmp / "platform"
    for f in ar.standin_files(res, files):
        (adapter / f["path"]).parent.mkdir(parents=True, exist_ok=True)
        (adapter / f["path"]).write_text(f["content"], encoding="ascii", newline="\n")
    aa._write_platform_parts(platform, ["virtual_gauge", "sim_mcu", "gauge_smbus"])
    split = sp.split_main(CLANG, fw, scan["entry"]["path"], [fw / "Core/Inc", adapter, platform])
    (adapter / sp.OUTPUT_NAME).write_text(split.text, encoding="ascii", newline="\n")
    funcs = ab.functions_without_arguments(files)
    board = ab.parse_board(BOARD, pins=ab.pin_names(res.table.pins, files), pins_spec=res.table.pins, functions=sorted(funcs))
    entry = ab.entry_file(board, series_cells=cells, charger_voltage_v=4.2 * cells,
                          shutdown_header=funcs["App_RequestShutdown"])
    (adapter / entry["path"]).write_text(entry["content"], encoding="ascii", newline="\n")
    (adapter / "t_probe.c").write_text(PROBE_C, encoding="ascii", newline="\n")
    sources, include_dirs = aa.build_inputs(fw, adapter, [o["path"] for o in scan["left_out"]], platform)
    def_file = tmp / "telemetry_test.def"
    def_file.write_text("LIBRARY telemetry_test\nEXPORTS\n" + "".join(f"    {e}\n" for e in EXPORTS), encoding="ascii",
                        newline="\n")
    build = db.build_dut if compiler == "msvc" else dbc.build_dut_clang
    built = build(sources, include_dirs, tmp / f"out_{compiler}", name="telemetry_test", def_file=def_file)
    assert built.ok, f"{compiler}: {built.reason}\n{(built.record or {}).get('log_tail', '')}"
    return ctypes.CDLL(str(built.dll))


class Pack:
    """Steps of the contract with chosen pack values, the commands, the lost bus and the telemetry of a built DUT."""

    def __init__(self, lib, cells: int = 4):
        self.lib, self.cells = lib, cells
        self.F12, self.U12, self.U6, self.I6 = ctypes.c_float * 12, ctypes.c_uint32 * 12, ctypes.c_uint32 * 6, ctypes.c_int32 * 6
        lib.bms_dut_step_v2.argtypes = ([ctypes.c_float] * 4 + [self.F12, self.U12, self.U6, self.I6, self.U6, self.I6]
                                        + [ctypes.POINTER(ctypes.c_int32)] * 2 + [ctypes.POINTER(ctypes.c_uint32)])
        lib.bms_dut_command_v2.argtypes = [ctypes.c_float * 16]
        lib.bms_dut_telemetry_v2.argtypes = [ctypes.c_float * 8]
        lib.bms_dut_bus_lost_v2.argtypes = [ctypes.c_int32]
        lib.T_Value.argtypes, lib.T_Value.restype = [ctypes.c_uint32], ctypes.c_int32
        self.thresholds = self.F12(4.25, 4.15, 2.5, 2.8, 12.0, 1.0, -26.0, -1.0, 55.0, 50.0, -20.0, -15.0)
        self.delays = self.U12(*([5] * 12))
        self.reset()

    def reset(self) -> "Pack":
        self.lib.bms_dut_bus_lost_v2(0)
        self.lib.bms_dut_reset_v2()
        self.count, self.tripped = self.U6(), self.I6()
        self.commands = [1.0, 1.0] + [0.0] * 14
        self.lib.bms_dut_command_v2((ctypes.c_float * 16)(*self.commands))
        return self

    def command(self, **values) -> None:
        names = list(ab.COMMANDS)
        for k, v in values.items():
            self.commands[names.index(k)] = float(v)
        self.lib.bms_dut_command_v2((ctypes.c_float * 16)(*self.commands))

    def step(self, vmax: float = 3.8, vmin: float = 3.7, current: float = -2.0, temperature: float = 25.0) -> tuple:
        chg, dsg, mask = ctypes.c_int32(), ctypes.c_int32(), ctypes.c_uint32()
        count_out, tripped_out = self.U6(), self.I6()
        rc = self.lib.bms_dut_step_v2(vmax, vmin, current, temperature, self.thresholds, self.delays, self.count,
                                      self.tripped, count_out, tripped_out, ctypes.byref(chg), ctypes.byref(dsg),
                                      ctypes.byref(mask))
        self.count, self.tripped = count_out, tripped_out
        return rc, chg.value, dsg.value, mask.value, list(tripped_out)

    def told(self) -> list:
        """The eight values of the telemetry; None for a value the firmware does not have."""
        values = (ctypes.c_float * 8)()
        self.lib.bms_dut_telemetry_v2(values)
        return [None if v < -1.0e29 else float(v) for v in values]

    def has(self) -> list:
        """The same eight values from the made-up firmware's own variables, in the arithmetic of the entry (float)."""
        f, v = np.float32, [self.lib.T_Value(i) for i in range(11)]
        out = [None] * 8
        if v[0]:
            cells = v[1:1 + self.cells]
            out[MAX_V], out[MIN_V] = float(f(max(cells)) / f(1000.0)), float(f(min(cells)) / f(1000.0))
        if v[5]:
            out[CURRENT] = float(f(v[6]) / f(1000.0))
        if v[7]:
            out[TEMPERATURE] = float((f(v[8]) - f(2731.5)) / f(10.0))
        if v[9]:
            out[SOC] = float(f(v[10]))
        return out

    def passes(self) -> int:
        return self.lib.T_Value(PASSES)


NOTHING = [None] * 6 + [1.0, None]          # the supply and no value of the gauge


def _same_but_supply(told: list, has: list) -> bool:
    return told[:SUPPLY] == has[:SUPPLY] and told[SPARE] is None and told[STATUS] is None


@needs_clang
@pytest.mark.parametrize("compiler", COMPILERS)
def test_the_telemetry_is_what_the_firmware_itself_has_in_every_period(tmp_path, compiler):
    lib = _built(compiler, tmp_path, BLOCK_ACCESS_FW, cells=4)
    pack = Pack(lib)
    try:
        assert pack.told() == NOTHING                              # powered, and nothing read yet
        pack.step(3.8, 3.7, -2.0, 25.0)                            # the start-up and the first pass: everything is read
        told = pack.told()
        assert pack.passes() == 1 and _same_but_supply(told, pack.has()) and told[SUPPLY] == 1.0
        assert told[MAX_V] == pytest.approx(3.8, abs=0.0005) and told[MIN_V] == pytest.approx(3.7, abs=0.0005)
        assert told[CURRENT] == pytest.approx(-2.0, abs=0.0005) and told[TEMPERATURE] == pytest.approx(25.0, abs=0.051)
        assert told[SOC] is not None and 0.0 <= told[SOC] <= 100.0 and told[SOC] == int(told[SOC])
        first_soc = told[SOC]
        # other values in every period: the firmware reads them in its pass of that period, and so does the telemetry
        seen = []
        for vmax, vmin, current, temperature in ((4.0, 3.9, 1.5, 30.0), (4.05, 3.2, 8.25, 31.5), (3.5, 3.4, -10.0, 10.0)):
            pack.step(vmax, vmin, current, temperature)
            told = pack.told()
            assert _same_but_supply(told, pack.has())
            assert (told[MAX_V], told[MIN_V]) == pytest.approx((vmax, vmin), abs=0.0005)
            assert told[CURRENT] == pytest.approx(current, abs=0.0005)
            assert told[TEMPERATURE] == pytest.approx(temperature, abs=0.051)
            seen.append(told[SOC])
        assert seen == [first_soc] * 3                             # read in the first pass, kept for the next three
        pack.step(3.5, 3.4, -10.0, 10.0)                           # the fifth pass reads the state of charge again
        assert pack.passes() == 5 and _same_but_supply(pack.told(), pack.has())
        # a current beyond the register of the gauge: the firmware has what the register holds
        pack.step(3.6, 3.5, -40.0, 25.0)
        assert pack.told()[CURRENT] == pytest.approx(-32.768) and _same_but_supply(pack.told(), pack.has())
    finally:
        _free(lib)


@needs_clang
@pytest.mark.parametrize("compiler", COMPILERS)
def test_a_lost_bus_a_halt_and_a_lost_supply_leave_no_value(tmp_path, compiler):
    lib = _built(compiler, tmp_path, BLOCK_ACCESS_FW, cells=4)
    pack = Pack(lib)
    try:
        for _ in range(2):
            pack.step()
        assert None not in pack.told()[:SOC + 1]
        # the bus is lost: from the pass in which a read fails the firmware has no value, and neither has the telemetry
        lib.bms_dut_bus_lost_v2(1)
        pack.step()                                                # the third pass: no read of the state of charge
        told = pack.told()
        assert told[:SOC] == [None] * 4 and told[SOC] is not None and _same_but_supply(told, pack.has())
        pack.step()
        pack.step()                                                # the fifth pass asks for the state of charge
        assert pack.passes() == 5 and pack.told() == NOTHING and _same_but_supply(pack.told(), pack.has())
        lib.bms_dut_bus_lost_v2(0)                                 # the bus is back
        pack.step(3.9, 3.6, 3.0, 20.0)
        told = pack.told()
        assert told[:SOC] == pytest.approx([3.9, 3.6, 3.0, 20.0], abs=0.051) and _same_but_supply(told, pack.has())
        assert told[SOC] is None                                   # the sixth pass does not ask for it; the ninth will
        for _ in range(3):
            pack.step(3.9, 3.6, 3.0, 20.0)
        assert pack.passes() == 9 and None not in pack.told()[:SOC + 1] and _same_but_supply(pack.told(), pack.has())
        # a key press: the firmware stands in the endless loop of its error handler. Its variables still hold the
        # last values, and nothing runs that could use them: no value
        pack.command(BUTTON=1)
        pack.step()
        assert pack.passes() == 10 and pack.has()[MAX_V] is not None and pack.told() == NOTHING
        pack.command(BUTTON=0)
        pack.step()
        assert pack.passes() == 10 and pack.told() == NOTHING      # no pass in a halt
        pack.command(FAULT_RESET=1)                                # a restart: the first pass reads again
        pack.step(3.75, 3.65, 0.5, 26.0)
        told = pack.told()
        assert pack.passes() == 1 and _same_but_supply(told, pack.has())
        assert told[:SOC] == pytest.approx([3.75, 3.65, 0.5, 26.0], abs=0.051) and told[SOC] is not None
        pack.command(FAULT_RESET=0, SHUTDOWN_REQUEST=1)            # the firmware lets its supply go
        pack.step()
        assert pack.told() == [None] * 6 + [0.0, None]
        pack.command(SHUTDOWN_REQUEST=0)
        pack.step()
        assert pack.told() == [None] * 6 + [0.0, None]             # the gauge goes on alone
        pack.command(BUTTON=1)                                     # the wake
        pack.step(3.7, 3.6, 0.0, 24.0)
        told = pack.told()
        assert told[SUPPLY] == 1.0 and pack.passes() == 1 and _same_but_supply(told, pack.has())
        assert told[:SOC] == pytest.approx([3.7, 3.6, 0.0, 24.0], abs=0.051)
    finally:
        lib.bms_dut_bus_lost_v2(0)
        _free(lib)


@needs_clang
def test_calling_the_telemetry_changes_nothing(tmp_path):
    lib = _built("clang", tmp_path, BLOCK_ACCESS_FW, cells=4)
    pack = Pack(lib)
    values = [(3.8, 3.7, -2.0, 25.0)] * 3 + [(4.3, 3.7, -2.0, 25.0)] * 7 + [(3.8, 3.7, -30.0, 25.0)] * 7 + [(3.8, 3.7, 0.0, 25.0)] * 8
    try:
        runs = []
        for ask in (0, 1, 3):                                      # never, after every step, three times after every step
            pack.reset()
            outputs = []
            for k, v in enumerate(values):
                if k == 12:
                    pack.command(SHUTDOWN_REQUEST=1)
                if k == 20:
                    pack.command(SHUTDOWN_REQUEST=0, BUTTON=1)
                outputs.append(pack.step(*v))
                for _ in range(ask):
                    pack.told()
            runs.append((outputs, pack.passes(), [lib.T_Value(i) for i in range(11)]))
        assert runs[0] == runs[1] == runs[2]
        assert any(o[1:3] != (1, 1) for o in runs[0][0]) and any(o[3] for o in runs[0][0])   # the run had trips in it
    finally:
        _free(lib)


@needs_clang
def test_a_pack_of_two_cells_takes_two_cells_and_of_two_temperature_registers_the_one_asked_last_counts(tmp_path):
    lib = _built("clang", tmp_path, DIRECT_FW, cells=2)
    pack = Pack(lib, cells=2)
    try:
        pack.step(3.9, 3.6, -2.0, 25.0)                            # pass 1: DAStatus2 through block access
        told = pack.told()
        # the two cells of the pack: the cells the gauge does not have read 0 and are not looked at
        assert (told[MAX_V], told[MIN_V]) == pytest.approx((3.9, 3.6), abs=0.0005) and _same_but_supply(told, pack.has())
        assert told[TEMPERATURE] == pytest.approx(25.0, abs=0.051)
        assert told[CURRENT] is None and told[SOC] is None         # this firmware reads neither
        pack.step(3.9, 3.6, -2.0, 30.0)                            # pass 2: Temperature, the word
        assert pack.told()[TEMPERATURE] == pytest.approx(30.0, abs=0.051) and _same_but_supply(pack.told(), pack.has())
        pack.step(3.9, 3.6, -2.0, 35.0)                            # pass 3: the block again
        assert pack.told()[TEMPERATURE] == pytest.approx(35.0, abs=0.051) and _same_but_supply(pack.told(), pack.has())
        lib.bms_dut_bus_lost_v2(1)
        pack.step(3.9, 3.6, -2.0, 40.0)                            # pass 4: the word is refused; the block was read before
        assert pack.told()[TEMPERATURE] is None and _same_but_supply(pack.told(), pack.has())
        pack.step(3.9, 3.6, -2.0, 40.0)                            # pass 5: the block is refused too
        assert pack.told()[TEMPERATURE] is None
        lib.bms_dut_bus_lost_v2(0)
        pack.step(3.9, 3.6, -2.0, 45.0)                            # pass 6: the word is read; the last read of the block failed
        assert pack.told()[TEMPERATURE] == pytest.approx(45.0, abs=0.051) and _same_but_supply(pack.told(), pack.has())
    finally:
        lib.bms_dut_bus_lost_v2(0)
        _free(lib)


# --------------------------------------------------------------------------------------------- drafts from the tables
def test_the_notes_name_the_values_without_one_and_values_of_one_register_share_a_note():
    def value(name: str, registers: list, periods: int, first) -> dict:
        return {"name": name, "periods": periods, "first": first,
                "registers": [{"register": r, "reads": n, "refused": x, "through_0x44": t} for r, n, x, t in registers]}

    telemetry = {"periods": 140, "values": [
        value("max_group_voltage_v", [("DAStatus1 0x71", 0, 0, 0)], 0, None),
        value("min_group_voltage_v", [("DAStatus1 0x71", 0, 0, 0)], 0, None),
        value("pack_current_a", [("Current 0x0A", 130, 10, None)], 130, 0),
        value("temperature_c", [("Temperature 0x08", 0, 0, None), ("DAStatus2 0x72", 0, 0, 139)], 139, 1),
        value("soc_pct", [("RelativeStateOfCharge 0x0D", 0, 35, None)], 0, None)]}
    assert ar.telemetry_notices(telemetry) == [
        "the firmware did not read DAStatus1 0x71 in this run: the highest cell voltage and the lowest cell voltage have "
        "no value as the firmware has it",
        "the pack current had no value in 10 of the 140 period(s) after the first read (a read that was refused, or an "
        "MCU that did not run)",
        "the state of charge had no value in this run although the firmware asked for RelativeStateOfCharge 0x0D: every "
        "read was refused, or it took too few bytes of the register"]      # the temperature came with its first read: no note
    assert ar.telemetry_notices({"periods": 140, "values": []}) == []


def _firmware(tmp: Path, files: dict) -> Path:
    fw = tmp / "fw"
    for rel, text in files.items():
        (fw / rel).parent.mkdir(parents=True, exist_ok=True)
        (fw / rel).write_text(text, encoding="ascii", newline="\n")
    return fw


def _value(probes: dict, name: str) -> dict:
    return next(v for v in probes["telemetry"]["values"] if v["name"] == name)


@needs_clang
def test_a_draft_says_where_the_values_come_from_and_its_probe_what_the_firmware_read(tmp_path):
    """The firmware that reads two cells of DAStatus1, for a pack of four: the draft builds, and its probe notes that
    the cell voltages never had a value, and that this firmware reads no current and no state of charge."""
    fw = _firmware(tmp_path, DIRECT_FW)
    backend = ar.RulesBackend(folder=fw, board=BOARD, series_cells=4, charger_voltage_v=16.8, team_dir=tmp_path / "rows")
    record = aa.draft_adapter(fw, tmp_path / "work", backend, toolchain="clang")
    assert record["status"] == "draft_built", record["reason"]
    row = next(o for o in record["draft"]["mapping"]["outputs"] if o["contract"].startswith("the telemetry"))
    assert row["firmware"] == "the registers of the gauge as the firmware last read them"
    assert "DAStatus1 0x71 (the 4 cell(s) of the pack)" in row["how"] and "has no value" in row["how"]
    assert [i["path"] for i in aa.review_items([{"path": f["path"], "content": (tmp_path / "work" / "adapter" / f["path"])
                                                 .read_text(encoding="ascii")} for f in record["draft"]["files"]])] == [
        ab.ENTRY_NAME]                                             # still the null check of the contract's arrays only
    probes = record["probes"]
    assert probes.get("error") is None and all(c["ok"] for c in probes["system"]["checks"]), probes
    told = probes["telemetry"]
    assert told["periods"] == 140 and [v["name"] for v in told["values"]] == [
        "max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c", "soc_pct"]
    cells, temperature = _value(probes, "max_group_voltage_v"), _value(probes, "temperature_c")
    assert (cells["periods"], cells["first"], cells["low"], cells["pack"]) == (0, None, None, [3.7, 3.7])
    assert cells["registers"] == [{"register": "DAStatus1 0x71", "reads": 140, "refused": 0, "through_0x44": 0}]
    assert (temperature["periods"], temperature["first"], temperature["pack"]) == (140, 0, [25.0, 25.0])
    assert temperature["low"] == temperature["high"] == pytest.approx(25.0, abs=0.051)
    assert temperature["registers"] == [{"register": "Temperature 0x08", "reads": 70, "refused": 0, "through_0x44": None},
                                        {"register": "DAStatus2 0x72", "reads": 0, "refused": 0, "through_0x44": 70}]
    assert told["notices"] == [
        "the highest cell voltage and the lowest cell voltage had no value in this run although the firmware asked for "
        "DAStatus1 0x71: every read was refused, or it took too few bytes of the register",
        "the firmware did not read Current 0x0A in this run: the pack current has no value as the firmware has it",
        "the firmware did not read RelativeStateOfCharge 0x0D in this run: the state of charge has no value as the "
        "firmware has it"]


@needs_clang
def test_the_command_line_shows_the_values_the_firmware_read(tmp_path, capsys):
    fw = _firmware(tmp_path, BLOCK_ACCESS_FW)
    board = tmp_path / "board.txt"
    board.write_text(BOARD, encoding="utf-8")
    code = main(["adapter-draft", str(fw), "--backend", "rules", "--board", str(board), "--work", str(tmp_path / "work"),
                 "--toolchain", "clang", "--team-dir", str(tmp_path / "rows")])
    out = capsys.readouterr().out
    assert code == 0, out
    lines = [ln.strip() for ln in out.splitlines() if "firmware value" in ln]
    assert lines == [
        "firmware value, the highest cell voltage: 3.7 V in 140 of 140 period(s), from period 0 on (the pack: 3.7 V)",
        "firmware value, the lowest cell voltage: 3.7 V in 140 of 140 period(s), from period 0 on (the pack: 3.7 V)",
        # the pulse of -40 A is beyond the 16 bits of the register of the gauge
        "firmware value, the pack current: -32.768 to 0 A in 140 of 140 period(s), from period 0 on (the pack: -40 to 0 A)",
        next(ln for ln in lines if "the temperature" in ln),
        next(ln for ln in lines if "the state of charge" in ln)]
    assert "the temperature: 25.05 degC in 140 of 140" in lines[3] or "the temperature: 24.95 degC in 140 of 140" in lines[3]
    assert "the state of charge: " in lines[4] and " % in 140 of 140 period(s), from period 0 on" in lines[4]
    assert "did not read" not in out and "had no value" not in out     # this firmware reads every register of the values
