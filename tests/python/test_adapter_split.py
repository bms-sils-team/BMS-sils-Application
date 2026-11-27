"""The split copy of a main file (bms_core/adapter_split.py, 2026-11-27).

Main files made up for this test are split with the bundled clang and the stand-ins of the platform's STM32 table:
what goes into SilFw_Start and SilFw_LoopOnce, what becomes a halt, which local variables become static, what
SilFw_ResetStatics sets, and every case the rules refuse. One copy is built with its stand-ins and the platform part
sim_mcu with MSVC and with clang and run: the start-up once, the loop pass by pass, a continue that ends a pass, a
return of main and an error handler that halt the MCU, and the variables of the file back at their first values.
No real firmware and no model.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from bms_core import adapter_rules as ar
from bms_core import adapter_split as sp
from bms_core import adapter_surface
from bms_core import dut_build_clang as dbc
from test_adapter_sim_parts import COMPILERS, _build, _free

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "dut" / "parts" / "sim_mcu"
CLANG = dbc.find_clang()
pytestmark = pytest.mark.skipif(CLANG is None, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")

MAIN_H = """\
#ifndef MAIN_H
#define MAIN_H
#include "stm32f4xx_hal.h"
#define LED_Pin GPIO_PIN_5
#define LED_GPIO_Port GPIOA
void Error_Handler(void);
int App_Step(void);
#endif
"""

APP_C = """\
#include "main.h"

static int s_calls;

int App_Step(void)
{
    s_calls++;
    return s_calls;
}
"""

MAIN_C = """\
#include "main.h"

/* ä a comment that is not ASCII */
static uint32_t s_ticks = 7U;
static uint8_t s_table[4] = {1U, 2U, 3U, 4U};
static const uint32_t k_limit = 100U;
static volatile uint32_t s_events;
uint32_t g_starts;
uint32_t g_passes;
uint32_t g_ends;

static int helper(void)
{
    static int s_inside;
    s_inside++;
    return s_inside;
}

int main(void)
{
    uint32_t next = HAL_GetTick() + 5U;
    uint32_t window[2] = {3U, 4U};
    uint32_t seen;

    HAL_Init();
    g_starts++;
    s_ticks += 1U;
    if (s_table[0] == 99U) {
        while (1) {
        }
    }
    if (g_starts > 3U) {
        return 2;
    }
    seen = 0U;
    while (1)
    {
        g_passes++;
        seen = seen + window[0];
        if ((g_passes % 2U) == 0U) {
            continue;
        }
        g_ends++;
        next = next + (uint32_t)helper();
        if (App_Step() > 1000) {
            Error_Handler();
        }
        HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin, GPIO_PIN_SET);
    }
    s_events = k_limit;
}

void Error_Handler(void)
{
    __disable_irq();
    while (1)
    {
    }
}
"""

TEST_C = """\
#include <stdint.h>
#include "sim_mcu.h"
#include "sil_glue.h"

extern uint32_t g_starts;
extern uint32_t g_passes;
extern uint32_t g_ends;

int T_Start(void) { SimMcu_PowerOn(); SilSdk_Start(); SilFw_ResetStatics(); return SimMcu_Run(SilFw_Start); }
int T_Pass(void) { return SimMcu_Run(SilFw_LoopOnce); }
uint32_t T_Starts(void) { return g_starts; }
uint32_t T_Passes(void) { return g_passes; }
uint32_t T_Ends(void) { return g_ends; }
void T_Reset(void) { SimMcu_McuReset(); }
"""


def _firmware(tmp: Path, main_c: str = MAIN_C) -> tuple:
    fw = tmp / "fw"
    files = {"Inc/main.h": MAIN_H, "Src/app.c": APP_C, "Src/main.c": main_c}
    for rel, text in files.items():
        (fw / rel).parent.mkdir(parents=True, exist_ok=True)
        (fw / rel).write_text(text, encoding="utf-8", newline="\n")
    scan = adapter_surface.scan_copy(fw, files)
    res = ar.resolve(scan["needs"], ar.load_table("stm32_hal"))
    adapter = tmp / "adapter"
    for f in ar.standin_files(res, files):
        (adapter / f["path"]).parent.mkdir(parents=True, exist_ok=True)
        (adapter / f["path"]).write_text(f["content"], encoding="ascii", newline="\n")
    return fw, adapter, files


def _split(tmp: Path, main_c: str = MAIN_C) -> sp.Split:
    fw, adapter, _ = _firmware(tmp, main_c)
    return sp.split_main(CLANG, fw, "Src/main.c", [fw / "Inc", adapter, SIM])


def test_main_becomes_its_start_up_and_one_pass_of_its_loop(tmp_path):
    s = _split(tmp_path)
    assert s.function == "main" and s.loop["kind"] == "while" and s.text.isascii()
    start = s.text[s.text.index("void SilFw_Start(void)"):s.text.index("void SilFw_LoopOnce(void)")]
    loop = s.text[s.text.index("void SilFw_LoopOnce(void)"):s.text.index("void SilFw_ResetStatics(void)")]
    assert "HAL_Init();" in start and "g_starts++;" in start and "g_passes++;" not in start
    assert "next = HAL_GetTick() + 5U;" in start and "seen = 0U;" in start
    assert "memcpy((void *)&window, (const void *)&sil_first_window, sizeof(window));" in start
    assert "{ (void)(2); SimMcu_Halt(); return; }" in start            # return of main: a halt
    assert "for (;;) { SimMcu_Halt(); }" in start                       # the endless loop inside the if
    assert "g_passes++;" in loop and "return;" in loop and "continue" not in loop
    assert "#line 20 \"Src/main.c\"" in s.text                          # line of the brace of main
    assert s.continues == 1 and s.returns == 1 and s.hoisted == ["next", "window", "seen"]
    assert {h["function"] for h in s.halts} == {"main", "Error_Handler"}
    assert [d["text"] for d in s.dropped] == ["s_events = k_limit;"]
    statics = {x["name"]: x["reset"] for x in s.statics}
    assert statics["s_ticks"] == "first value" and statics["s_table"] == "first value" and statics["g_starts"] == "zero"
    assert "k_limit" not in statics                                     # const: never changes
    assert s.not_reset == [{"name": "s_inside", "function": "helper", "why": "a static variable inside a function"}]
    assert "ä" not in s.text and "a comment that is not ASCII" not in s.text
    assert s.text.count("\n") >= MAIN_C.count("\n")


@pytest.mark.parametrize("compiler", COMPILERS)
def test_the_split_copy_runs_pass_by_pass_and_halts_where_main_would_not_come_back(tmp_path, compiler):
    fw, adapter, files = _firmware(tmp_path)
    s = sp.split_main(CLANG, fw, "Src/main.c", [fw / "Inc", adapter, SIM])
    (adapter / sp.OUTPUT_NAME).write_text(s.text, encoding="ascii", newline="\n")
    (tmp_path / "t.c").write_text(TEST_C, encoding="ascii", newline="\n")
    sources = [fw / "Src/app.c", adapter / ar.STUBS_FILE, adapter / sp.OUTPUT_NAME, SIM / "sim_mcu.c", tmp_path / "t.c"]
    lib = _build(compiler, tmp_path, "split_test", sources, [fw / "Inc", adapter, SIM],
                 ["T_Pass", "T_Starts", "T_Passes", "T_Ends", "T_Reset", "T_Start"])
    for fn in ("T_Starts", "T_Passes", "T_Ends"):
        getattr(lib, fn).restype = ctypes.c_uint32
    try:
        assert lib.T_Start() == 0 and lib.T_Starts() == 1                # SilFw_Start ran to its end
        for _ in range(4):
            assert lib.T_Pass() == 0
        assert lib.T_Passes() == 4 and lib.T_Ends() == 2                 # every second pass ended by its continue
        for k in range(2, 4):
            lib.T_Reset()
            assert lib.T_Start() == 0 and lib.T_Starts() == 1            # g_starts back at zero before each start
        del k
    finally:
        _free(lib)


@pytest.mark.parametrize("compiler", COMPILERS)
def test_a_return_of_main_halts_the_mcu_and_nothing_runs_after_it(tmp_path, compiler):
    main_c = MAIN_C.replace("if (g_starts > 3U) {", "if (g_starts > 0U) {")
    fw, adapter, files = _firmware(tmp_path, main_c)
    s = sp.split_main(CLANG, fw, "Src/main.c", [fw / "Inc", adapter, SIM])
    (adapter / sp.OUTPUT_NAME).write_text(s.text, encoding="ascii", newline="\n")
    (tmp_path / "t.c").write_text(TEST_C, encoding="ascii", newline="\n")
    sources = [fw / "Src/app.c", adapter / ar.STUBS_FILE, adapter / sp.OUTPUT_NAME, SIM / "sim_mcu.c", tmp_path / "t.c"]
    lib = _build(compiler, tmp_path, "split_halt", sources, [fw / "Inc", adapter, SIM],
                 ["T_Pass", "T_Starts", "T_Passes", "T_Ends", "T_Reset", "T_Start"])
    lib.T_Passes.restype = ctypes.c_uint32
    try:
        assert lib.T_Start() == 1                                         # halted at the return
        assert lib.T_Pass() == 1 and lib.T_Passes() == 0                  # a halted MCU runs nothing
    finally:
        _free(lib)


REFUSED = {
    "a break of the loop": (("        g_ends++;\n", "        g_ends++;\n        break;\n"), "ends with a break"),
    "a goto": (("    HAL_Init();\n", "    HAL_Init();\n    goto out;\nout:\n"), "has a goto"),
    "a for with a first part": (("    while (1)\n    {", "    for (seen = 0U;;)\n    {"), "first or a third part"),
    "a loop without braces": (("    while (1)\n    {\n        g_passes++;",
                               "    while (1)\n        g_passes++;\n    for (;;)\n    {"), "has no braces"),
    "a loop through a macro": (("    while (1)\n    {", "#define FOREVER while (1)\n    FOREVER\n    {"),
                               "written through a macro"),
    "an #if over the edge of the loop": (("    seen = 0U;\n", "    seen = 0U;\n#if 1\n"), "do not balance"),
    "a string that is not ASCII": (("    HAL_Init();\n", "    HAL_Init();\n    (void)\"ä\";\n"), "not ASCII"),
    "no endless loop": (("    while (1)\n    {", "    while (g_starts < 2U)\n    {"), "no endless loop"),
    "a parameter that is used": (("int main(void)\n{", "int main(int argc, char **argv)\n{\n    (void)argv;\n    g_ends = (uint32_t)argc;"),
                                 "uses its parameter arg"),
    "a static local of main": (("    uint32_t seen;\n", "    static uint32_t seen;\n"), "static variable seen"),
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_what_the_split_refuses_it_names(tmp_path, case):
    (old, new), words = REFUSED[case]
    assert old in MAIN_C
    if case == "an #if over the edge of the loop":
        main_c = MAIN_C.replace(old, new).replace("    s_events = k_limit;\n", "#endif\n    s_events = k_limit;\n")
    else:
        main_c = MAIN_C.replace(old, new, 1)              # the first place only: Error_Handler has a while (1) too
    with pytest.raises(sp.SplitError, match=words):
        _split(tmp_path, main_c)


def test_a_do_while_loop_and_hal_entry_are_split_too(tmp_path):
    main_c = MAIN_C.replace("int main(void)", "void hal_entry(void)").replace(
        "    while (1)\n    {", "    do\n    {", 1).replace("        HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin, GPIO_PIN_SET);\n    }\n",
                                                        "        HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin, GPIO_PIN_SET);\n    } while (1);\n")
    main_c = main_c.replace("        return 2;", "        return;")
    s = _split(tmp_path, main_c)
    assert s.function == "hal_entry" and s.loop["kind"] == "do" and "{ SimMcu_Halt(); return; }" in s.text
