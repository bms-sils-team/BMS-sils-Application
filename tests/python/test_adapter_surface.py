"""What a firmware copy needs from its vendor library, read from the diagnostics of the bundled clang, and the files a
host build leaves out by rule (bms_core/adapter_surface.py, 2026-11-27).

The firmware here is made up for the test: an application in the style of an STM32 HAL project (a main.c with its
endless loop, an application file, and the files a CubeMX project generates) and one in the style of a Renesas FSP
project. No vendor header is present, as in a copy a team attaches. The scan needs the bundled clang and skips
without it (BMS_REQUIRE_CLANG=1 makes that a failure).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from bms_core import adapter_surface as surf
from bms_core import dut_build_clang as dbc

HAVE_CLANG = dbc.find_clang() is not None
if not HAVE_CLANG and os.environ.get("BMS_REQUIRE_CLANG", "").strip() == "1":
    raise RuntimeError("BMS_REQUIRE_CLANG=1 but the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
needs_clang = pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")

APP_H = """\
#ifndef APP_H
#define APP_H
#include <stdint.h>
void App_Init(void);
int App_Poll(void);
#endif
"""

APP_C = """\
/* An application of the board: one sensor read over I2C and one pin. */
#include "stm32g0xx_hal.h"
#include "app.h"

static I2C_HandleTypeDef s_bus;
static uint8_t s_buf[4];

void App_Init(void)
{
    GPIO_InitTypeDef init;
    init.Pin = GPIO_PIN_1;
    init.Mode = GPIO_MODE_OUTPUT_PP;
    HAL_GPIO_Init(GPIOA, &init);
    s_bus.Instance = I2C1;
}

int App_Poll(void)
{
    if (HAL_I2C_Mem_Read(&s_bus, 0x16U, 0x09U, I2C_MEMADD_SIZE_8BIT, s_buf, 2U, 10U) != HAL_OK) {
        return -1;
    }
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_1, GPIO_PIN_SET);
    return (int)HAL_GetTick();
}
"""

MAIN_C = """\
/* int main(void) in a comment does not count */
#include "stm32g0xx_hal.h"
#include "app.h"

int main(void)
{
    HAL_Init();
    App_Init();
    while (1) {
        (void)App_Poll();
        HAL_Delay(10U);
    }
}
"""


def _copy(root: Path, files: dict) -> dict:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="ascii", newline="\n")
    return dict(files)


def _stm32(root: Path) -> dict:
    return _copy(root, {"Core/Inc/app.h": APP_H, "Core/Src/app.c": APP_C, "Core/Src/main.c": MAIN_C,
                        "Core/Src/stm32g0xx_it.c": "void SysTick_Handler(void) { }\n",
                        "Core/Src/stm32g0xx_hal_msp.c": "void HAL_MspInit(void) { }\n",
                        "Core/Src/syscalls.c": "int _getpid(void) { return 1; }\n",
                        "Core/Src/sysmem.c": "void *_sbrk(int incr) { (void)incr; return 0; }\n",
                        "Core/Src/system_stm32g0xx.c": "void SystemInit(void) { }\n"})


def test_the_files_a_host_build_leaves_out_follow_the_rule(tmp_path):
    files = _stm32(tmp_path)
    assert surf.entry_file(files) == {"path": "Core/Src/main.c", "function": "main", "line": 5}
    out = surf.left_out(files)
    assert [o["path"] for o in out] == ["Core/Src/main.c", "Core/Src/stm32g0xx_hal_msp.c", "Core/Src/stm32g0xx_it.c",
                                        "Core/Src/syscalls.c", "Core/Src/sysmem.c", "Core/Src/system_stm32g0xx.c"]
    assert out[0]["why"].startswith("defines main() with the endless loop of the firmware")
    assert "interrupt handlers of the MCU" in out[2]["why"]
    # Renesas FSP starts in hal_entry; a file that names main only in a comment or a string is no entry file
    fsp = {"src/hal_entry.c": "void hal_entry(void)\n{\n    for (;;) { }\n}\n",
           "src/notes.c": '/* int main(void) { } */\nconst char *s = "int main(void) {";\n'}
    assert surf.entry_file(fsp) == {"path": "src/hal_entry.c", "function": "hal_entry", "line": 1}
    assert [o["path"] for o in surf.left_out(fsp)] == ["src/hal_entry.c"]
    assert surf.entry_file({"a.c": "static int helper(void) { return 0; }\n"}) is None


@needs_clang
def test_the_scan_names_what_the_firmware_uses_from_the_vendor_library(tmp_path):
    files = _stm32(tmp_path)
    before = sorted(p.as_posix() for p in tmp_path.rglob("*"))
    result = surf.scan_copy(tmp_path, files)
    assert sorted(p.as_posix() for p in tmp_path.rglob("*")) == before          # nothing written into the copy
    needs = result["needs"]
    assert needs["files"] == ["Core/Src/app.c", "Core/Src/main.c"]               # the entry file is parsed, the generated ones not
    assert needs["missing_headers"] == ["stm32g0xx_hal.h"]
    functions = {f["name"]: f for f in needs["functions"]}
    assert sorted(functions) == ["HAL_Delay", "HAL_GPIO_Init", "HAL_GPIO_WritePin", "HAL_GetTick", "HAL_I2C_Mem_Read",
                                 "HAL_Init"]
    assert functions["HAL_I2C_Mem_Read"]["calls"] == 1 and functions["HAL_I2C_Mem_Read"]["where"] == ["Core/Src/app.c:19"]
    assert functions["HAL_Delay"]["where"] == ["Core/Src/main.c:11"]
    assert [t["name"] for t in needs["types"]] == ["GPIO_InitTypeDef", "I2C_HandleTypeDef"]
    # the constants and objects of the library; the local variable init is no name of the library
    assert [i["name"] for i in needs["identifiers"]] == ["GPIOA", "GPIO_MODE_OUTPUT_PP", "GPIO_PIN_1", "GPIO_PIN_SET",
                                                         "HAL_OK", "I2C1", "I2C_MEMADD_SIZE_8BIT"]
    assert {(m["type"], m["member"]) for m in needs["members"]} == {("GPIO_InitTypeDef", "Mode"),
                                                                    ("GPIO_InitTypeDef", "Pin"),
                                                                    ("I2C_HandleTypeDef", "Instance")}
    assert needs["unresolved"] == [] and needs["tool"] == "clang" and needs["clang"].lower().startswith(("clang", "llvm"))


@needs_clang
def test_a_header_in_a_folder_and_a_const_struct_are_seen(tmp_path):
    files = _copy(tmp_path, {"drv/sensor.c": (
        '#include <stdint.h>\n#include "vendor/bus.h"\n'
        "int Sensor_Read(const bus_frame_t *frame)\n{\n    return (int)frame->length + (int)BUS_OK;\n}\n")})
    needs = surf.library_needs(tmp_path, ["drv/sensor.c"])
    assert needs["missing_headers"] == ["vendor/bus.h"]
    assert [t["name"] for t in needs["types"]] == ["bus_frame_t"]
    assert [i["name"] for i in needs["identifiers"]] == ["BUS_OK"]
    assert needs["members"] == [{"type": "bus_frame_t", "member": "length", "uses": 1}]
    assert files and needs["unresolved"] == []


def test_without_clang_the_scan_says_so(tmp_path, monkeypatch):
    _stm32(tmp_path)
    monkeypatch.setattr(dbc, "find_clang", lambda: None)
    with pytest.raises(surf.SurfaceError, match="the bundled clang compiler is not on this PC"):
        surf.library_needs(tmp_path, ["Core/Src/app.c"])
    with pytest.raises(surf.SurfaceError, match="is not a file"):
        surf.library_needs(tmp_path, ["Core/Src/none.c"], clang=Path("clang.exe"))
