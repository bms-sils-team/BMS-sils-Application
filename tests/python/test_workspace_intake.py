"""A whole workspace as the firmware (2026-11-30): the vendor library that a workspace brings is left out.

A person gives a workspace of a vendor's tools as it is: the firmware's own files next to the vendor's library, which
the PC cannot build and which a host adapter stands in for. bms_core.dut_build.vendor_library finds that library from
the names of the API headers in VENDOR_LIBRARIES and the #include lines alone, and describe_folder, firmware_texts
(with them the drafts from the tables and the clang scan) and the intake of page 2 leave it out: what is built, hashed,
sent and copied is what a person would have given by picking the firmware's folders by hand.

The trees here are made up in the shape of the three vendors' workspaces (an STM32CubeIDE project with its Drivers, a
ModusToolbox application with its BSP and mtb_shared, a project of the MSPM0 SDK next to the part of the SDK it builds
against). They hold no file of a vendor and no real firmware: every header and source is a line or two written here.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from bms_core import adapter_intake as ai
from bms_core import adapter_rules as ar
from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc

HAVE_CLANG = dbc.find_clang() is not None

# ----------------------------------------------------------------------------------------- made-up workspaces
ST_APP = {
    "BoardFW/Core/Inc/main.h": '#ifndef MAIN_H\n#define MAIN_H\n#include "stm32g0xx_hal.h"\nvoid Error_Handler(void);\n#endif\n',
    "BoardFW/Core/Inc/stm32g0xx_hal_conf.h": '#define HAL_GPIO_MODULE_ENABLED\n#include "stm32g0xx_hal_gpio.h"\n',
    "BoardFW/Core/Inc/app.h": '#ifndef APP_H\n#define APP_H\n#include "main.h"\nvoid App_Run(void);\n#endif\n',
    "BoardFW/Core/Inc/stm32g0xx_it.h": "void SysTick_Handler(void);\n",
    "BoardFW/Core/Src/main.c": '#include "main.h"\n#include "app.h"\n\nint main(void)\n{\n    HAL_Init();\n'
                             "    for (;;) {\n        App_Run();\n    }\n}\n",
    "BoardFW/Core/Src/app.c": '#include "app.h"\nvoid App_Run(void) { HAL_GPIO_TogglePin(0, 1); }\n',
    "BoardFW/Core/Src/stm32g0xx_it.c": '#include "main.h"\n#include "stm32g0xx_it.h"\nvoid SysTick_Handler(void) { HAL_IncTick(); }\n',
}
ST_LIBRARY = {
    "BoardFW/Drivers/STM32G0xx_HAL_Driver/Inc/stm32g0xx_hal.h": '#include "stm32g0xx_hal_conf.h"\nvoid HAL_Init(void);\n',
    "BoardFW/Drivers/STM32G0xx_HAL_Driver/Inc/stm32g0xx_hal_gpio.h": '#include "stm32g0xx_hal_def.h"\nvoid HAL_GPIO_TogglePin(int p, int n);\n',
    "BoardFW/Drivers/STM32G0xx_HAL_Driver/Inc/stm32g0xx_hal_def.h": '#include "stm32g0xx.h"\n',
    "BoardFW/Drivers/STM32G0xx_HAL_Driver/Src/stm32g0xx_hal.c": '#include "stm32g0xx_hal.h"\nvoid HAL_Init(void) {}\n',
    "BoardFW/Drivers/STM32G0xx_HAL_Driver/Src/stm32g0xx_hal_gpio.c": '#include "stm32g0xx_hal.h"\nvoid HAL_GPIO_TogglePin(int p, int n) {}\n',
    "BoardFW/Drivers/CMSIS/Device/ST/STM32G0xx/Include/stm32g0xx.h": '#include "stm32g0b1xx.h"\n',
    "BoardFW/Drivers/CMSIS/Device/ST/STM32G0xx/Include/stm32g0b1xx.h": '#include "core_cm0plus.h"\n',
    "BoardFW/Drivers/CMSIS/Include/core_cm0plus.h": '#include "cmsis_compiler.h"\n',
    "BoardFW/Drivers/CMSIS/Include/cmsis_compiler.h": "#define __STATIC_INLINE static inline\n",
}
ST = {**ST_APP, **ST_LIBRARY}

INFINEON_APP = {
    "app/main.c": '#include "cyhal.h"\n#include "cybsp.h"\n#include "app_port.h"\n\nint main(void)\n{\n    cybsp_init();\n'
                  "    for (;;) {\n        App_Step();\n    }\n}\n",
    "app/source/app_port.h": '#include "cyhal.h"\n#define APP_PIN_LED P6_4\nvoid App_Step(void);\n',
    "app/source/app_port.c": '#include "app_port.h"\nvoid App_Step(void) { cyhal_gpio_toggle(APP_PIN_LED); }\n',
}
INFINEON_LIBRARY = {
    "app/bsps/TARGET_APP_X/cybsp.h": '#include "cy_result.h"\n#include "cycfg.h"\ncy_rslt_t cybsp_init(void);\n',
    "app/bsps/TARGET_APP_X/cybsp.c": '#include "cybsp.h"\ncy_rslt_t cybsp_init(void) { init_cycfg_all(); return 0; }\n',
    "app/bsps/TARGET_APP_X/config/GeneratedSource/cycfg.h": '#include "cycfg_pins.h"\nvoid init_cycfg_all(void);\n',
    "app/bsps/TARGET_APP_X/config/GeneratedSource/cycfg.c": '#include "cycfg.h"\nvoid init_cycfg_all(void) {}\n',
    "app/bsps/TARGET_APP_X/config/GeneratedSource/cycfg_pins.h": '#include "cy_gpio.h"\n',
    "mtb_shared/mtb-hal-cat2/release-v2.0.0/include/cyhal.h": '#include "cyhal_gpio.h"\n',
    "mtb_shared/mtb-hal-cat2/release-v2.0.0/include/cyhal_gpio.h": '#include "cy_result.h"\nvoid cyhal_gpio_toggle(int pin);\n',
    "mtb_shared/mtb-hal-cat2/release-v2.0.0/source/cyhal_gpio.c": '#include "cyhal_gpio.h"\nvoid cyhal_gpio_toggle(int pin) {}\n',
    "mtb_shared/core-lib/release-v1.8.0/include/cy_result.h": "typedef unsigned cy_rslt_t;\n",
    "mtb_shared/mtb-pdl-cat2/release-v2.23.0/drivers/include/cy_gpio.h": "void Cy_GPIO_Write(int a);\n",
    "mtb_shared/mtb-pdl-cat2/release-v2.23.0/drivers/source/cy_gpio.c": '#include "cy_gpio.h"\nvoid Cy_GPIO_Write(int a) {}\n',
}
INFINEON = {**INFINEON_APP, **INFINEON_LIBRARY}

TI_APP = {
    "proj/main.c": '#include "ti_msp_dl_config.h"\n#include "source/gpio.h"\n\nint main(void)\n{\n    SYSCFG_DL_init();\n'
                   "    for (;;) {\n        Gpio_Step();\n    }\n}\n",
    "proj/ti_msp_dl_config.h": "#include <ti/devices/msp/msp.h>\n#include <ti/driverlib/driverlib.h>\n"
                               "#define GPIO_OUT_PORT GPIOA\nvoid SYSCFG_DL_init(void);\n",
    "proj/ti_msp_dl_config.c": '#include "ti_msp_dl_config.h"\nvoid SYSCFG_DL_init(void) { DL_GPIO_enablePower(GPIO_OUT_PORT); }\n',
    # a module of the firmware with a common name: gpio.c next to the driver library's dl_gpio.c
    "proj/source/gpio.h": "void Gpio_Step(void);\n",
    "proj/source/gpio.c": '#include "gpio.h"\n#include "../ti_msp_dl_config.h"\nvoid Gpio_Step(void) { DL_GPIO_togglePins(GPIO_OUT_PORT, 1u); }\n',
}
TI_LIBRARY = {
    "sdk/source/ti/driverlib/driverlib.h": '#include "dl_gpio.h"\n',
    "sdk/source/ti/driverlib/dl_gpio.h": "#include <ti/devices/msp/msp.h>\nvoid DL_GPIO_togglePins(int p, unsigned m);\n",
    "sdk/source/ti/driverlib/dl_gpio.c": "#include <ti/driverlib/dl_gpio.h>\nvoid DL_GPIO_togglePins(int p, unsigned m) {}\n",
    "sdk/source/ti/devices/msp/msp.h": '#include "m0p/mspm0g350x.h"\n',
    "sdk/source/ti/devices/msp/m0p/mspm0g350x.h": '#include "core_cm0plus.h"\n',
    "sdk/source/third_party/CMSIS/Core/Include/core_cm0plus.h": '#include "cmsis_compiler.h"\n#define CM0PLUS 1\n',
    "sdk/source/third_party/CMSIS/Core/Include/cmsis_compiler.h": "#define __STATIC_INLINE static inline\n",
}
TI = {**TI_APP, **TI_LIBRARY}


def _left(texts: dict) -> set:
    return set(db.vendor_library(texts)["files"])


def _write(base: Path, files: dict) -> Path:
    for rel, text in files.items():
        (base / rel).parent.mkdir(parents=True, exist_ok=True)
        (base / rel).write_text(text, encoding="ascii", newline="\n")
    return base


# ----------------------------------------------------------------------------------------- the rule
@pytest.mark.parametrize("texts, library, rows", [
    (ST, ST_LIBRARY, [("BoardFW/Drivers/", 9, ("STM32 HAL", "CMSIS core"))]),
    (INFINEON, INFINEON_LIBRARY, [("app/bsps/", 5, ("Infineon HAL (cyhal)",)), ("mtb_shared/", 6, ("Infineon HAL (cyhal)",))]),
    (TI, TI_LIBRARY, [("sdk/", 7, ("TI DriverLib", "CMSIS core"))]),
], ids=["stm32cubeide", "modustoolbox", "mspm0_sdk"])
def test_the_library_of_each_vendor_s_workspace_is_left_out_and_the_firmware_stays(texts, library, rows):
    found = db.vendor_library(texts)
    assert set(found["files"]) == set(library)                      # the firmware's own files all stay
    assert all(found["files"][p] for p in library)                  # every file with its reason
    assert [(r["path"], r["files"]) for r in found["folders"]] == [(p, n) for p, n, _libs in rows]
    for r, (_p, _n, libs) in zip(found["folders"], rows):
        assert r["why"].startswith("a folder of the vendor library") and all(lib in r["why"] for lib in libs), r
    assert found["notes"] == []


def test_a_module_of_the_firmware_with_a_common_name_stays():
    """proj/source/gpio.c is the firmware's; the library has dl_gpio.c. Only a header named as an API header starts the
    library's side, so a name like gpio.h, config.h or utils.h is never taken for the library by its name."""
    found = db.vendor_library(TI)
    assert "proj/source/gpio.c" not in found["files"] and "proj/source/gpio.h" not in found["files"]
    assert found["files"]["sdk/source/ti/driverlib/dl_gpio.c"].startswith("a source of the library")


def test_a_header_a_vendor_s_tool_generates_for_the_project_stays_where_the_tool_put_it():
    """Code Composer Studio generates ti_msp_dl_config.c/.h of the .syscfg into the build folder Debug. The header holds
    the project's pins and driver instances, which the firmware and an adapter of it need: it is no start of the
    library's side, so Debug stays, while the SDK goes."""
    ccs = {k.replace("proj/ti_msp_dl_config", "proj/Debug/ti_msp_dl_config"): v for k, v in TI.items()}
    assert _left(ccs) == set(TI_LIBRARY)
    # the generated header still names its library when a copy lacks it (the scan of page 2)
    scan = ai.library_scan({"main.c": '#include "ti_msp_dl_config.h"\nint main(void) { return 0; }\n'})
    assert scan["libraries"] == [{"name": "TI DriverLib", "headers": ["ti_msp_dl_config.h"]}]


def test_build_copies_of_the_firmware_s_files_are_left_out_and_a_stale_one_is_named():
    """The makefile of the SDK's examples generates the configuration into gcc/ next to the project's own copy: the same
    name and bytes, so it goes as a copy (two copies would define every function twice). A file with the name of a file
    of the firmware but other bytes stays and a note names it."""
    texts = dict(TI, **{"proj/gcc/ti_msp_dl_config.c": TI["proj/ti_msp_dl_config.c"],
                        "proj/gcc/ti_msp_dl_config.h": TI["proj/ti_msp_dl_config.h"],
                        "proj/old/ti_msp_dl_config.c": TI["proj/ti_msp_dl_config.c"] + "/* an older one */\n"})
    found = db.vendor_library(texts)
    assert set(found["files"]) == set(TI_LIBRARY) | {"proj/gcc/ti_msp_dl_config.c", "proj/gcc/ti_msp_dl_config.h"}
    assert found["files"]["proj/gcc/ti_msp_dl_config.c"].startswith("a copy of proj/ti_msp_dl_config.c")
    assert ("proj/gcc/", 2) in [(r["path"], r["files"]) for r in found["folders"]]
    assert any("proj/old/ti_msp_dl_config.c has the name of proj/ti_msp_dl_config.c but other bytes" in n for n in found["notes"])
    # a project built in place without its SDK: the copies still go, nothing else
    project = {k: v for k, v in texts.items() if k.startswith("proj/") and not k.startswith("proj/old/")}
    assert _left(project) == {"proj/gcc/ti_msp_dl_config.c", "proj/gcc/ti_msp_dl_config.h"}


@pytest.mark.parametrize("change, why", [
    (lambda t: {k: v for k, v in t.items() if k != "BoardFW/Core/Src/main.c"}, "no main()"),
    (lambda t: dict(t, **{"BoardFW/Core/Src/entry.c": "int bms_dut_step_v2(float a)\n{\n    return (int)a;\n}\n"}),
     "the platform's entry is defined: firmware written for the platform"),
    (lambda t: {k: v for k, v in t.items() if not k.endswith(".c") or "Drivers" not in k}, "no source of the library"),
])
def test_nothing_is_left_out_without_a_start_with_the_platform_entry_or_without_a_library_source(change, why):
    assert _left(change(ST)) == set(), why


def test_a_header_near_the_main_file_is_the_firmware_s_even_when_the_library_includes_it():
    """CubeMX's hal_conf may include main.h. Core/Inc/main.h pairs with Core/Src/main.c, so the library's side does not
    enter it, and a folder that holds only main.h stays."""
    texts = dict(ST)
    texts["BoardFW/Drivers/STM32G0xx_HAL_Driver/Inc/stm32g0xx_hal.h"] = '#include "main.h"\n#include "stm32g0xx_hal_conf.h"\n'
    texts = {k.replace("Core/Inc/main.h", "Core/Main/main.h"): v for k, v in texts.items()}
    assert "BoardFW/Core/Main/main.h" in texts
    assert _left(texts) == set(ST_LIBRARY)


def test_an_include_is_resolved_next_to_its_file_first_so_a_same_named_header_of_the_firmware_stays():
    """The library and the firmware both have common/types.h. The library's header includes its own (next to it); the
    firmware's main.c names its own by path. Joined by the file name alone, the firmware's common/types.h would be
    reached from the library and its folder left out."""
    texts = {
        "fw/main.c": '#include "common/types.h"\n#include "fsl_gpio.h"\nint main(void)\n{\n    for (;;) {}\n}\n',
        "fw/common/types.h": "typedef int fw_int;\n",
        "vendor/drv/fsl_gpio.h": '#include "common/types.h"\n#include "fsl_common.h"\nvoid GPIO_Write(int a);\n',
        "vendor/drv/fsl_common.h": "#define FSL_COMMON 1\n",
        "vendor/drv/fsl_gpio.c": '#include "fsl_gpio.h"\nvoid GPIO_Write(int a) {}\n',
        "vendor/drv/common/types.h": "typedef int vendor_int;\n",
    }
    assert _left(texts) == {"vendor/drv/fsl_gpio.h", "vendor/drv/fsl_common.h", "vendor/drv/fsl_gpio.c",
                            "vendor/drv/common/types.h"}


def test_an_include_with_backslashes_and_another_case_is_followed():
    texts = dict(ST)
    texts["BoardFW/Drivers/STM32G0xx_HAL_Driver/Inc/stm32g0xx_hal.h"] += '#include "Legacy\\OLD_NAMES.H"\n'
    texts["BoardFW/Drivers/STM32G0xx_HAL_Driver/Inc/Legacy/old_names.h"] = "#define HAL_OLD_NAMES 1\n"
    found = db.vendor_library(texts)
    assert found["files"]["BoardFW/Drivers/STM32G0xx_HAL_Driver/Inc/Legacy/old_names.h"] == \
        "included by BoardFW/Drivers/STM32G0xx_HAL_Driver/Inc/stm32g0xx_hal.h"


def test_one_more_top_folder_changes_nothing_but_the_paths():
    wrapped = {f"workspace/{k}": v for k, v in INFINEON.items()}
    assert _left(wrapped) == {f"workspace/{k}" for k in INFINEON_LIBRARY}


def test_two_files_with_a_main_are_named_and_both_folders_count_as_the_firmware_s():
    texts = dict(ST, **{"BoardFW/Tests/test_main.c": '#include "app.h"\nint main(void)\n{\n    return 0;\n}\n'})
    found = db.vendor_library(texts)
    assert set(found["files"]) == set(ST_LIBRARY)
    assert found["notes"] and "BoardFW/Core/Src/main.c" in found["notes"][0] and "BoardFW/Tests/test_main.c" in found["notes"][0]


def test_the_scan_of_page_2_and_the_intake_know_the_same_libraries():
    """One table (bms_core.dut_build.VENDOR_LIBRARIES): every library of the scan by name is one of it, in its order."""
    assert [name for name, _rx in ai._LIBRARIES] == [name for name, _api, _gen in db.VENDOR_LIBRARIES]
    for header in ("stm32g0xx_hal.h", "usbd_core.h", "cyhal.h", "cy_retarget_io.h", "cy_canfd.h", "r_i2c_master.h",
                   "hal_data.h", "fsl_gpio.h", "driverlib.h", "dl_mcan.h", "ti_msp_dl_config.h", "plib_port.h",
                   "definitions.h", "FreeRTOS.h", "FreeRTOSConfig.h", "cmsis_os2.h", "core_cm0plus.h"):
        assert any(rx.search(header) for _name, rx in ai._LIBRARIES), header


# ----------------------------------------------------------------------------------------- the review of 2026-11-30
def test_a_driver_of_the_firmware_under_drivers_stays_when_only_its_headers_include_it():
    """ST's place for the drivers of components is Drivers/BSP. The firmware's own driver there is reached through its
    headers only (main.c -> app.h -> bms.h -> bq76952.h): the firmware's side follows headers into headers, so the
    driver stays, and the HAL and CMSIS next to it go."""
    texts = dict(ST)
    texts["BoardFW/Core/Inc/app.h"] = texts["BoardFW/Core/Inc/app.h"].replace('#include "main.h"\n',
                                                                          '#include "main.h"\n#include "bms.h"\n')
    texts["BoardFW/Core/Inc/bms.h"] = '#include "bq76952.h"\n'
    texts["BoardFW/Drivers/BSP/BQ76952/bq76952.h"] = "int BQ_Read(int cmd);\n"
    texts["BoardFW/Drivers/BSP/BQ76952/bq76952.c"] = '#include "bq76952.h"\nint BQ_Read(int cmd) { return cmd; }\n'
    found = db.vendor_library(texts)
    assert set(found["files"]) == set(ST_LIBRARY)
    assert [r["path"] for r in found["folders"]] == ["BoardFW/Drivers/CMSIS/", "BoardFW/Drivers/STM32G0xx_HAL_Driver/"]


FREERTOS = {
    "P/Middlewares/FreeRTOS/Source/include/FreeRTOS.h": '#include "FreeRTOSConfig.h"\n#include "portmacro.h"\n',
    "P/Middlewares/FreeRTOS/Source/include/task.h": '#include "list.h"\nvoid vTaskDelay(int t);\n',
    "P/Middlewares/FreeRTOS/Source/include/list.h": "typedef struct xLIST List_t;\n",
    "P/Middlewares/FreeRTOS/Source/list.c": '#include "FreeRTOS.h"\n#include "list.h"\n',
    "P/Middlewares/FreeRTOS/Source/tasks.c": '#include "FreeRTOS.h"\n#include "task.h"\nvoid vTaskDelay(int t) {}\n',
    "P/Middlewares/FreeRTOS/Source/portable/GCC/ARM_CM0/portmacro.h": "#define portYIELD() 0\n",
    "P/Middlewares/FreeRTOS/Source/portable/GCC/ARM_CM0/port.c": '#include "FreeRTOS.h"\n#include "task.h"\n',
}


def test_a_module_of_the_firmware_pairs_with_its_own_header_not_with_a_library_s_of_the_same_name():
    """The firmware's App/Utils/list.c and FreeRTOS's list.c both have a list.h; each pairs with the nearest one, and
    the firmware's App/app.h includes its own (the nearest to it)."""
    texts = {
        "P/Core/Src/main.c": '#include "FreeRTOS.h"\n#include "task.h"\n#include "app.h"\nint main(void)\n{\n'
                             "    for (;;) {}\n}\n",
        "P/Core/Inc/FreeRTOSConfig.h": "#define configTICK_RATE_HZ 1000\n",
        "P/App/app.h": '#include "list.h"\n',
        "P/App/Utils/list.h": "void List_Push(int v);\n",
        "P/App/Utils/list.c": '#include "list.h"\nvoid List_Push(int v) {}\n',
        **FREERTOS,
    }
    found = db.vendor_library(texts)
    assert set(found["files"]) == {p for p in FREERTOS}
    assert found["libraries"] == ["FreeRTOS"]


def test_the_library_does_not_enter_a_configuration_header_of_the_project():
    """FreeRTOSConfig.h in its own folder includes a header of the firmware. The library's side does not enter a
    configuration header, so the folder stays with both, whether main.c includes the firmware's header or a header
    of the firmware does."""
    for includer in ("P/Core/Src/main.c", "P/Core/Inc/app.h"):
        texts = {
            "P/Core/Src/main.c": '#include "FreeRTOS.h"\n#include "task.h"\n#include "app.h"\nint main(void)\n{\n'
                                 "    for (;;) {}\n}\n",
            "P/Core/Inc/app.h": "void App_Run(void);\n",
            "P/Config/FreeRTOSConfig.h": '#include "bms_limits.h"\n#define configTICK_RATE_HZ 1000\n',
            "P/Config/bms_limits.h": "#define BMS_MAX_MV 4200\n",
            "P/Config/bms_limits.c": '#include "bms_limits.h"\nint bms_limits_version = 1;\n',
            **FREERTOS,
        }
        texts[includer] = texts[includer].replace("\n", '\n#include "bms_limits.h"\n', 1)
        found = db.vendor_library(texts)
        assert set(found["files"]) == set(FREERTOS), includer


def test_a_source_of_the_firmware_that_includes_only_vendor_headers_stays():
    """The firmware's HAL callbacks in a folder of their own include stm32g0xx_hal.h and nothing else. Only a source
    that lies next to library headers is taken for the library by its includes alone."""
    texts = dict(ST, **{"BoardFW/Callbacks/hal_callbacks.c": '#include "stm32g0xx_hal.h"\n'
                                                           "void HAL_GPIO_EXTI_Callback(unsigned short pin) { (void)pin; }\n"})
    assert _left(texts) == set(ST_LIBRARY)


@pytest.mark.parametrize("own", [
    {"host_fakes/stm32g0xx_hal.h": "void HAL_Init(void);\n", "host_fakes/stm32g0xx_hal.c": '#include "stm32g0xx_hal.h"\n'},
    {"fw/dsp/r_filter.h": "int Filter(int x);\n", "fw/dsp/r_filter.c": '#include "r_filter.h"\nint Filter(int x) { return x; }\n'},
], ids=["a_fake_hal_for_a_pc_build", "a_module_named_like_renesas_fsp"])
def test_one_header_with_an_api_name_is_no_library(own):
    texts = {"fw/main.c": "int main(void)\n{\n    for (;;) {}\n}\n", **own}
    found = db.vendor_library(texts)
    assert found["files"] == {} and found["libraries"] == [] and found["kept_because"] is None and found["notes"] == []


def test_main_with_its_type_on_the_line_before_counts():
    texts = dict(ST, **{"BoardFW/Core/Src/main.c": ST["BoardFW/Core/Src/main.c"].replace("int main(void)", "int\nmain(void)")})
    assert _left(texts) == set(ST_LIBRARY)


def test_a_copy_is_the_same_bytes_not_the_same_text():
    """Two files of the same name in Korean code page 949, which differ in one word of the same length: decoded as
    UTF-8 both become the same replacement characters, but their bytes differ, so the second is no copy."""
    a = "/* 충전 한계 */\nint limit = 1;\n".encode("cp949")
    b = "/* 방전 한계 */\nint limit = 1;\n".encode("cp949")
    assert len(a) == len(b) and a != b and a.decode("utf-8", "replace") == b.decode("utf-8", "replace")
    files = {k: v.encode() for k, v in ST.items()}
    files.update({"BoardFW/Core/Src/limits.c": a, "BoardFW/Module/limits.c": b})
    found = db.vendor_library(files)
    assert "BoardFW/Module/limits.c" not in found["files"] and set(found["files"]) == set(ST_LIBRARY)
    assert any(n.startswith("BoardFW/Module/limits.c has the name of BoardFW/Core/Src/limits.c but other bytes") for n in found["notes"])
    files["BoardFW/Module/limits.c"] = a
    assert db.vendor_library(files)["files"]["BoardFW/Module/limits.c"].startswith("a copy of BoardFW/Core/Src/limits.c")


def test_firmware_alone_gets_no_note_of_the_rule_and_a_kept_library_says_why():
    two_mains = {"fw/main.c": "int main(void)\n{\n    return 0;\n}\n", "tests/main.c": "int main(void)\n{\n    return 0;\n}\n"}
    found = db.vendor_library(two_mains)
    assert found["files"] == {} and found["notes"] == [] and found["kept_because"] is None
    no_main = {k: v for k, v in ST.items() if k != "BoardFW/Core/Src/main.c"}
    found = db.vendor_library(no_main)
    assert found["files"] == {} and found["libraries"] == ["STM32 HAL", "CMSIS core"]
    assert found["kept_because"] == "no .c file defines main() or hal_entry()"


def test_retarget_io_of_modustoolbox_goes_with_the_hal():
    texts = dict(INFINEON, **{
        "mtb_shared/retarget-io/release-v1.11.0/cy_retarget_io.h": '#include "cyhal_gpio.h"\nint cy_retarget_io_init(int tx);\n',
        "mtb_shared/retarget-io/release-v1.11.0/cy_retarget_io.c": '#include "cy_retarget_io.h"\nint cy_retarget_io_init(int tx) { return tx; }\n'})
    texts["app/main.c"] = texts["app/main.c"].replace('#include "cybsp.h"\n', '#include "cybsp.h"\n#include "cy_retarget_io.h"\n')
    assert _left(texts) == set(INFINEON_LIBRARY) | {"mtb_shared/retarget-io/release-v1.11.0/cy_retarget_io.h",
                                                     "mtb_shared/retarget-io/release-v1.11.0/cy_retarget_io.c"}


# ----------------------------------------------------------------------------------------- the platform's listings
def test_describe_folder_hashes_and_texts_of_a_workspace_are_those_of_the_firmware_s_own_files(tmp_path):
    ws = _write(tmp_path / "ws", ST)
    app = _write(tmp_path / "app", ST_APP)
    d = db.describe_folder(ws)
    assert sorted(Path(f["path"]).relative_to(ws).as_posix() for f in d["files"]) == sorted(ST_APP)
    assert all("Drivers" not in s for s in d["sources"] + d["include_dirs"])
    assert sorted(Path(f["path"]).relative_to(ws).as_posix() for f in d["vendor_library"]) == sorted(ST_LIBRARY)
    assert d["vendor_library_folders"][0]["path"] == "BoardFW/Drivers/"
    assert any(n.startswith("9 file(s) of a vendor library left out (BoardFW/Drivers/)") for n in d["notes"]), d["notes"]
    # what a draft hashes and reads is what the firmware's folder alone gives
    assert aa.firmware_hashes(ws / "BoardFW") == aa.firmware_hashes(app / "BoardFW")
    assert ar.firmware_texts(ws / "BoardFW") == ar.firmware_texts(app / "BoardFW")
    assert sorted(f["path"] for f in aa.collect_sources(ws)) == sorted(ST_APP)
    # a folder of firmware alone is listed as before: nothing to leave out, no key filled
    plain = db.describe_folder(app)
    assert plain["vendor_library"] == [] and plain["vendor_library_folders"] == []
    assert len(plain["files"]) == len(ST_APP)


def test_a_listing_that_stops_or_more_text_than_is_searched_leaves_nothing_out(tmp_path, monkeypatch):
    """describe_folder lists such a folder as before, with a note; firmware_texts, whose texts a draft reads, refuses
    it rather than give a part of it."""
    ws = _write(tmp_path / "ws", ST)
    d = db.describe_folder(ws, max_files=5)
    assert d["vendor_library"] == [] and d["notes"][-1] == "stopped after 5 files"
    with pytest.raises(ValueError, match="holds more than 5 files"):
        db.firmware_texts(ws, max_files=5)
    monkeypatch.setattr(db, "MAX_LIBRARY_SEARCH_BYTES", 100)
    d = db.describe_folder(ws)
    assert d["vendor_library"] == [] and len(d["files"]) == len(ST)
    assert any("in which a vendor library is looked for" in n for n in d["notes"])
    with pytest.raises(ValueError, match="in which a vendor library is looked for"):
        db.firmware_texts(ws)


@pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
def test_the_clang_scan_of_a_workspace_misses_the_vendor_headers_as_the_firmware_alone_does(tmp_path):
    from bms_core import adapter_surface
    ws = _write(tmp_path / "ws", ST)
    app = _write(tmp_path / "app", ST_APP)
    a = adapter_surface.scan_copy(ws / "BoardFW", ar.firmware_texts(ws / "BoardFW"))["needs"]
    b = adapter_surface.scan_copy(app / "BoardFW", ar.firmware_texts(app / "BoardFW"))["needs"]
    assert a["missing_headers"] == b["missing_headers"] == ["stm32g0xx_hal.h"]
    assert {k: a[k] for k in ("functions", "types", "identifiers", "members")} == \
        {k: b[k] for k in ("functions", "types", "identifiers", "members")}


@pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
def test_a_draft_from_the_tables_of_a_workspace_is_the_draft_of_the_firmware_alone(tmp_path):
    """The made-up STM32 firmware of test_adapter_board, given once alone and once as a workspace with a made-up
    STM32F4 library: the drafts write the same files, byte for byte."""
    from test_adapter_board import BOARD, FIRMWARE
    library = {
        "Drivers/STM32F4xx_HAL_Driver/Inc/stm32f4xx_hal.h": '#include "stm32f4xx_hal_def.h"\nvoid HAL_Init(void);\n',
        "Drivers/STM32F4xx_HAL_Driver/Inc/stm32f4xx_hal_def.h": "#define HAL_MAX_DELAY 0xFFFFFFFFU\n",
        "Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal.c": '#include "stm32f4xx_hal.h"\nvoid HAL_Init(void) {}\n',
    }
    alone = _write(tmp_path / "alone", FIRMWARE)
    ws = _write(tmp_path / "ws", {**FIRMWARE, **library})
    records = []
    for fw, name in ((alone, "a"), (ws, "b")):
        backend = ar.RulesBackend(folder=fw, board=BOARD, series_cells=4, charger_voltage_v=16.8, team_dir=tmp_path / "rows")
        records.append(aa.draft_adapter(fw, tmp_path / name, backend, toolchain="clang"))
    a, b = records
    assert a["status"] == b["status"] == "draft_built", (a.get("reason"), b.get("reason"))
    assert [(f["path"], f["sha256"]) for f in a["draft"]["files"]] == [(f["path"], f["sha256"]) for f in b["draft"]["files"]]
    assert a["firmware"]["files"] == b["firmware"]["files"]


# ----------------------------------------------------------------------------------------- the intake of page 2
@pytest.fixture
def ui(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


def _page():
    """The helpers of test_app_firmware, which drives page 2 with Streamlit's AppTest."""
    pytest.importorskip("streamlit.testing.v1")
    import test_app_firmware
    return test_app_firmware


def test_a_workspace_zip_copies_the_firmware_s_own_files_and_lists_the_library_first(tmp_path, ui):
    p = _page()
    at = p._attach_zip(p._firmware_page(), p._zip({k: v.encode() for k, v in ST.items()}), name="workspace.zip")
    fw = at.session_state["team_fw"]
    assert sorted(f["path"] for f in fw["files"]) == sorted(ST_APP)
    assert fw["skipped"][0]["path"] == "BoardFW/Drivers/" and fw["skipped"][0]["files"] == len(ST_LIBRARY)
    assert "a folder of the vendor library" in fw["skipped"][0]["why"]
    assert f"Copied {len(ST_APP)} file(s)" in p._texts(at.success)
    assert f"{len(ST_LIBRARY)} file(s) of a vendor library left out" in p._texts(at.success)
    # the copy is the copy of the firmware's own files: the same content as a zip of them alone
    alone = p._attach_zip(p._firmware_page(), p._zip({k: v.encode() for k, v in ST_APP.items()}), name="alone.zip")
    assert alone.session_state["team_fw"]["content_sha256"] == fw["content_sha256"]


def test_a_workspace_folder_is_copied_as_its_zip_is(tmp_path, ui):
    p = _page()
    ws = _write(tmp_path / "ws", INFINEON)
    at = p._attach_folder(p._firmware_page(), ws)
    fw = at.session_state["team_fw"]
    assert sorted(f["path"] for f in fw["files"]) == sorted(INFINEON_APP)
    assert [r["path"] for r in fw["skipped"][:2]] == ["app/bsps/", "mtb_shared/"]


def test_the_caps_of_a_copy_count_the_files_that_are_copied(tmp_path, ui):
    """A library of 2,100 files is more than a copy may hold (2,000), and the workspace is taken all the same: the caps
    count what is copied. Firmware alone over the cap is refused, and the reason says no library was found in it."""
    p = _page()
    library = {f"Drivers/Lib/Inc/fsl_part{i}.h": f"void Part{i}(void);\n" for i in range(1050)}
    library.update({f"Drivers/Lib/Src/fsl_part{i}.c": f'#include "fsl_part{i}.h"\nvoid Part{i}(void) {{}}\n'
                    for i in range(1050)})
    firmware = {"Core/Src/main.c": '#include "fsl_part0.h"\nint main(void)\n{\n    for (;;) { Part0(); }\n}\n'}
    at = p._attach_zip(p._firmware_page(), p._zip({k: v.encode() for k, v in {**firmware, **library}.items()}))
    fw = at.session_state["team_fw"]
    assert [f["path"] for f in fw["files"]] == ["Core/Src/main.c"] and fw["skipped"][0]["files"] == 2100
    many = {f"Core/Src/part{i}.c": f"int part{i};\n".encode() for i in range(2001)}
    at = p._attach_zip(p._firmware_page(), p._zip(many))
    assert at.session_state["team_fw"] is None
    err = p._texts(at.error)
    assert "more C sources and headers than the cap" in err and "no header of a known vendor library was found" in err
    # the library is there, and nothing goes because no file defines main(): the refusal says that
    at = p._attach_zip(p._firmware_page(), p._zip({k: v.encode() for k, v in library.items()}))
    err = p._texts(at.error)
    assert at.session_state["team_fw"] is None and "headers of NXP MCUXpresso SDK are in it" in err
    assert "no .c file defines main() or hal_entry()" in err
