"""What is known about a firmware before an adapter is drafted (bms_core/adapter_intake.py): no model, no build.

What these tests hold, on small made-up C sources:

* the scan lists the functions a firmware calls inside its function bodies and does not define, sorted by their names
  into the operations of a host MCU adapter, for names in the style of the STM32 HAL, the Infineon HAL and PDL and the
  Renesas FSP; a prototype is no call, a function the firmware defines is no library function, a name in a comment or
  in a string does not count, and neither does the call of a member of a structure;
* a set-up function of a pin or a bus is no pin write and no bus transfer, a low-power entry is no delay, CAN and
  UART functions are a bus of the platform parts sim_can and sim_serial (since 2026-11-28; before, they had no
  effect), and USB and LIN functions have no effect;
* a name that no rule places is listed as not sorted, and functions of the C library are listed apart;
* interrupt handlers and library callbacks the firmware defines are events, and Error_Handler is not one;
* the vendor library is named from the headers the copy does not hold; a header of the copy and a header of the C
  library are not missing;
* the start-up calls and the loop calls of main() are found, and a main() without a loop says so;
* the lines of the form are written in a fixed order, only for answers that were given, and nothing at all when no
  structure is chosen and nothing is typed; a field of the other structure is left out; unknown keys are refused;
* the notes of a request are the lines of the form, an empty line and the typed text, and the typed text alone as it
  is when the form gave no line.
"""

from __future__ import annotations

import pytest

from bms_core import adapter_intake as ai
from bms_core.adapter_ai import requester_notes

ST_MAIN = """\
#include "main.h"
#include "stm32g0xx_hal.h"
#include <stdint.h>
#include <string.h>
#include "app_gauge.h"

/* HAL_I2C_Mem_Write(in a comment) must not count */
static const char *TEXT = "HAL_SPI_Transmit(in a string)";
HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *hi2c, uint16_t dev, uint16_t reg, uint16_t size,
                                   uint8_t *data, uint16_t n, uint32_t timeout);      /* a prototype: no call */
static I2C_HandleTypeDef hi2c1;
void SystemClock_Config(void);

void Error_Handler(void)
{
    __disable_irq();
    while (1) { }
}

static void board_init(void)
{
    HAL_GPIO_Init(GPIOB, &pins);
    __HAL_RCC_GPIOB_CLK_ENABLE();
}

int main(void)
{
    HAL_Init();
    SystemClock_Config();
    board_init();
    App_Gauge_Init(&hi2c1);
    while (1)
    {
        App_Gauge_Poll();
        HAL_IWDG_Refresh(&hiwdg);
        HAL_Delay(100);
    }
}

void SysTick_Handler(void)
{
    HAL_IncTick();
}

void HAL_GPIO_EXTI_Falling_Callback(uint16_t pin)
{
    (void)pin;
}
"""

ST_GAUGE = """\
#include "app_gauge.h"
#include "stm32g0xx_hal.h"
#define GAUGE_ADDR (0x0BU << 1)
#define GAUGE_WRITE HAL_I2C_Mem_Write
#define CLAMP(x, lo, hi) (min_u16(max_u16((x), (lo)), (hi)))

static I2C_HandleTypeDef *s_bus;
static uint16_t min_u16(uint16_t a, uint16_t b) { return a < b ? a : b; }
static uint16_t max_u16(uint16_t a, uint16_t b) { return a > b ? a : b; }

void App_Gauge_Init(I2C_HandleTypeDef *bus)
{
    s_bus = bus;
    memset(&s_state, 0, sizeof(s_state));
}

void App_Gauge_Poll(void)
{
    uint8_t raw[2];
    uint32_t now = HAL_GetTick();
    if (HAL_I2C_Mem_Read(s_bus, GAUGE_ADDR, 0x09, 1, raw, 2, 10) != HAL_OK) { s_errors++; }
    if (HAL_I2C_Mem_Read(s_bus, GAUGE_ADDR, 0x0A, 1, raw, 2, 10) != HAL_OK) { s_errors++; }
    GAUGE_WRITE(s_bus, GAUGE_ADDR, 0x00, 1, raw, 2, 10);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_4, GPIO_PIN_SET);
    if (HAL_GPIO_ReadPin(GPIOA, GPIO_PIN_0) == GPIO_PIN_SET) { s_button = 1; }
    s_mv = CLAMP(s_mv, 0, 5000);
    s_dev.ops->read(now);
    HAL_FDCAN_AddMessageToTxFifoQ(&hfdcan1, &header, raw);
    HAL_PWR_EnterSTOPMode(PWR_LOWPOWERREGULATOR_ON, PWR_STOPENTRY_WFI);
    BSP_Board_Rev();
}
"""

ST_HEADER = "#ifndef APP_GAUGE_H\n#define APP_GAUGE_H\nvoid App_Gauge_Init(I2C_HandleTypeDef *bus);\nvoid App_Gauge_Poll(void);\n#endif\n"

INFINEON = """\
#include "cyhal.h"
#include "cybsp.h"
#include "cy_pdl.h"

static void alert_event(void *arg, cyhal_gpio_event_t event) { (void)arg; (void)event; }

void afe_start(void)
{
    cyhal_i2c_init(&bus, CYBSP_I2C_SDA, CYBSP_I2C_SCL, NULL);
    cyhal_i2c_configure(&bus, &cfg);
    cyhal_gpio_init(PIN_CHG, CYHAL_GPIO_DIR_OUTPUT, CYHAL_GPIO_DRIVE_STRONG, false);
    cyhal_gpio_register_callback(PIN_ALERT, &alert_cb);
    cyhal_gpio_enable_event(PIN_ALERT, CYHAL_GPIO_IRQ_FALL, 3, true);
}

void afe_poll(void)
{
    cyhal_i2c_master_mem_read(&bus, 0x08, 0x14, 1, raw, 2, 10);
    cyhal_i2c_master_write(&bus, 0x08, raw, 2, 10, true);
    cyhal_gpio_write(PIN_CHG, true);
    level = cyhal_gpio_read(PIN_ALERT);
    Cy_GPIO_Inv(LED_PORT, LED_PIN);
    cyhal_spi_transfer(&spi, tx, 4, rx, 4, 0);
    cyhal_adc_read_uv(&channel);
    cyhal_system_delay_ms(5);
    Cy_SysLib_Delay(1);
    now = cyhal_timer_read(&timer);
    cyhal_syspm_deepsleep();
    cyhal_syspm_sleep();
}
"""

RENESAS = """\
#include "hal_data.h"

void g_timer0_callback(timer_callback_args_t *p_args)
{
    (void)p_args;
}

void hal_entry(void)
{
    R_IIC_MASTER_Open(&g_i2c_ctrl, &g_i2c_cfg);
    R_IIC_MASTER_Write(&g_i2c_ctrl, tx, 1, true);
    R_IIC_MASTER_Read(&g_i2c_ctrl, rx, 2, false);
    R_IOPORT_PinWrite(&g_ioport_ctrl, PIN_DSG, BSP_IO_LEVEL_HIGH);
    R_IOPORT_PinRead(&g_ioport_ctrl, PIN_BUTTON, &level);
    R_BSP_SoftwareDelay(10, BSP_DELAY_UNITS_MILLISECONDS);
    R_ADC_ScanStart(&g_adc_ctrl);
    R_ADC_Read(&g_adc_ctrl, ADC_CHANNEL_0, &counts);
    R_SPI_WriteRead(&g_spi_ctrl, tx, rx, 4, SPI_BIT_WIDTH_8_BITS);
    R_CANFD_Write(&g_can_ctrl, 0, &frame);
    R_SCI_UART_Write(&g_uart_ctrl, text, 4);
    R_WDT_Refresh(&g_wdt_ctrl);
    R_ICU_ExternalIrqEnable(&g_irq_ctrl);
}
"""


def _by_op(scan: dict) -> dict:
    return {o["operation"]: {f["name"]: f for f in o["functions"]} for o in scan["operations"]}


def test_the_scan_sorts_stm32_hal_names_and_counts_only_calls_inside_function_bodies():
    scan = ai.library_scan({"Core/Src/main.c": ST_MAIN, "Core/Src/app_gauge.c": ST_GAUGE, "Core/Inc/app_gauge.h": ST_HEADER})
    ops = _by_op(scan)
    assert [o["operation"] for o in scan["operations"]] == list(ai.OPERATIONS)          # every operation, in one order
    assert scan["files"] == 3
    read = ops["Bus read"]["HAL_I2C_Mem_Read"]
    assert read["calls"] == 2 and read["where"] == ["Core/Src/app_gauge.c:21", "Core/Src/app_gauge.c:22"]   # the prototype is no call
    assert set(ops["Bus read"]) == {"HAL_I2C_Mem_Read"}
    assert set(ops["Bus write"]) == {"HAL_I2C_Mem_Write"}                                # called under the name GAUGE_WRITE
    assert ops["Bus write"]["HAL_I2C_Mem_Write"]["where"] == ["Core/Src/app_gauge.c:23"]
    assert set(ops["Pin write"]) == {"HAL_GPIO_WritePin"} and set(ops["Pin read"]) == {"HAL_GPIO_ReadPin"}
    assert set(ops["Time"]) == {"HAL_GetTick"} and set(ops["Delay"]) == {"HAL_Delay"}
    assert ops["SPI transfer"] == {} and ops["Analog read"] == {}                        # the string and the comment do not count
    # set-up, clock, watchdog, a low-power entry and the masking of interrupts have no effect here; CAN is a bus of the
    # platform part sim_can (2026-11-28)
    quiet = ops["No effect"]
    assert {"HAL_Init", "HAL_GPIO_Init", "__HAL_RCC_GPIOB_CLK_ENABLE", "HAL_IWDG_Refresh", "HAL_PWR_EnterSTOPMode",
            "__disable_irq"} <= set(quiet)
    assert set(ops["Bus (CAN, serial)"]) == {"HAL_FDCAN_AddMessageToTxFifoQ"}
    assert ops["Bus (CAN, serial)"]["HAL_FDCAN_AddMessageToTxFifoQ"]["why"] == ("CAN or serial port: platform parts "
                                                                                 "sim_can, sim_serial")
    assert quiet["HAL_GPIO_Init"]["why"] == "set-up" and quiet["HAL_PWR_EnterSTOPMode"]["why"] == "power mode"
    # what no rule places is not guessed
    assert set(ops["Not sorted"]) == {"BSP_Board_Rev", "HAL_IncTick"}
    # functions the firmware defines, its own macro and the call of a member are no library functions
    every = {f["name"] for o in scan["operations"] for f in o["functions"]}
    assert not {"board_init", "App_Gauge_Init", "App_Gauge_Poll", "min_u16", "max_u16", "CLAMP", "read", "main", "GAUGE_WRITE",
                "Error_Handler"} & every
    # SystemClock_Config has a prototype and no definition in this copy: main() calls something the copy does not hold
    assert quiet["SystemClock_Config"]["where"] == ["Core/Src/main.c:29"] and quiet["SystemClock_Config"]["why"] == "set-up"
    assert scan["c_library"] == ["memset"]
    assert scan["functions_defined"] == 9


def test_handlers_and_callbacks_the_firmware_defines_are_events_and_error_handler_is_not():
    scan = ai.library_scan({"Core/Src/main.c": ST_MAIN})
    events = _by_op(scan)["Event"]
    assert set(events) == {"SysTick_Handler", "HAL_GPIO_EXTI_Falling_Callback"}
    assert events["SysTick_Handler"] == {"name": "SysTick_Handler", "calls": 0, "where": ["Core/Src/main.c:40"],
                                         "why": "interrupt handler the firmware defines"}
    assert events["HAL_GPIO_EXTI_Falling_Callback"]["why"] == "callback of the library the firmware defines"


def test_the_scan_sorts_infineon_hal_and_pdl_names():
    scan = ai.library_scan({"source/afe.c": INFINEON})
    ops = _by_op(scan)
    assert set(ops["Bus read"]) == {"cyhal_i2c_master_mem_read"} and set(ops["Bus write"]) == {"cyhal_i2c_master_write"}
    assert set(ops["Pin write"]) == {"cyhal_gpio_write", "Cy_GPIO_Inv"} and set(ops["Pin read"]) == {"cyhal_gpio_read"}
    assert set(ops["SPI transfer"]) == {"cyhal_spi_transfer"} and set(ops["Analog read"]) == {"cyhal_adc_read_uv"}
    assert set(ops["Delay"]) == {"cyhal_system_delay_ms", "Cy_SysLib_Delay"} and set(ops["Time"]) == {"cyhal_timer_read"}
    assert set(ops["Event"]) == {"cyhal_gpio_register_callback", "cyhal_gpio_enable_event"}
    assert ops["Event"]["cyhal_gpio_register_callback"]["why"] == "asks the library to call the firmware back"
    # the set-up of a bus or of a pin is no transfer and no pin write, and a low-power entry is no delay
    assert {"cyhal_i2c_init", "cyhal_i2c_configure", "cyhal_gpio_init", "cyhal_syspm_deepsleep", "cyhal_syspm_sleep"} == set(ops["No effect"])
    assert ops["Not sorted"] == {}
    assert [lib["name"] for lib in scan["libraries"]] == ["Infineon HAL (cyhal)", "Infineon PDL"]


def test_the_scan_sorts_renesas_fsp_names_and_finds_its_callbacks_by_their_argument():
    scan = ai.library_scan({"src/hal_entry.c": RENESAS})
    ops = _by_op(scan)
    assert set(ops["Bus read"]) == {"R_IIC_MASTER_Read"} and set(ops["Bus write"]) == {"R_IIC_MASTER_Write"}
    assert set(ops["Pin write"]) == {"R_IOPORT_PinWrite"} and set(ops["Pin read"]) == {"R_IOPORT_PinRead"}
    assert set(ops["Delay"]) == {"R_BSP_SoftwareDelay"} and set(ops["SPI transfer"]) == {"R_SPI_WriteRead"}
    assert set(ops["Analog read"]) == {"R_ADC_ScanStart", "R_ADC_Read"}
    assert set(ops["Event"]) == {"g_timer0_callback", "R_ICU_ExternalIrqEnable"}
    assert ops["Event"]["g_timer0_callback"]["why"] == "callback of the library the firmware defines"
    assert {"R_IIC_MASTER_Open", "R_WDT_Refresh"} == set(ops["No effect"])
    assert {"R_CANFD_Write", "R_SCI_UART_Write"} == set(ops["Bus (CAN, serial)"])
    assert [lib["name"] for lib in scan["libraries"]] == ["Renesas FSP"] and scan["missing_headers"] == ["hal_data.h"]


def test_can_and_uart_are_a_bus_of_the_platform_and_usb_and_lin_have_no_effect():
    scan = ai.library_scan({"main.c": "#include \"stm32g4xx_hal.h\"\nvoid f(void)\n{\n"
                                      "    HAL_FDCAN_AddMessageToTxFifoQ(&h, &t, d);\n    HAL_UART_Transmit(&u, d, 1, 10);\n"
                                      "    HAL_UART_Init(&u);\n    HAL_LIN_SendBreak(&u);\n}\n"})
    ops = _by_op(scan)
    assert set(ops["Bus (CAN, serial)"]) == {"HAL_FDCAN_AddMessageToTxFifoQ", "HAL_UART_Transmit"}
    assert ops["No effect"]["HAL_UART_Init"]["why"] == "set-up"                    # a set-up stays a set-up
    assert ops["No effect"]["HAL_LIN_SendBreak"]["why"] == "USB or LIN: not modelled"


def test_the_library_is_named_from_the_headers_the_copy_does_not_hold():
    scan = ai.library_scan({"Core/Src/main.c": ST_MAIN, "Core/Src/app_gauge.c": ST_GAUGE, "Core/Inc/app_gauge.h": ST_HEADER})
    assert scan["missing_headers"] == ["main.h", "stm32g0xx_hal.h"]                 # app_gauge.h is in the copy, stdint.h is C
    assert scan["libraries"] == [{"name": "STM32 HAL", "headers": ["stm32g0xx_hal.h"]}]
    with_main = ai.library_scan({"Core/Src/main.c": ST_MAIN, "Core/Inc/main.h": "#include \"stm32g0xx_ll_gpio.h\"\n"})
    assert with_main["missing_headers"] == ["app_gauge.h", "stm32g0xx_hal.h", "stm32g0xx_ll_gpio.h"]
    assert [lib["name"] for lib in with_main["libraries"]] == ["STM32 HAL", "STM32 LL"]
    plain = ai.library_scan({"protect.c": "#include <stdint.h>\nint step(int x)\n{\n    return x + 1;\n}\n"})
    assert plain["libraries"] == [] and plain["missing_headers"] == [] and plain["functions_defined"] == 1
    assert all(o["functions"] == [] for o in plain["operations"])


def test_the_start_up_calls_and_the_loop_calls_of_main_are_found():
    scan = ai.library_scan({"Core/Src/main.c": ST_MAIN, "Core/Src/app_gauge.c": ST_GAUGE})
    assert scan["schedule"] == {"main": "Core/Src/main.c:26", "start": ["HAL_Init", "SystemClock_Config", "board_init", "App_Gauge_Init"],
                                "loop": ["App_Gauge_Poll", "HAL_IWDG_Refresh", "HAL_Delay"], "loop_found": True}
    once = ai.library_scan({"main.c": "int main(void)\n{\n    setup();\n    return run();\n}\n"})
    assert once["schedule"] == {"main": "main.c:1", "start": ["setup", "run"], "loop": [], "loop_found": False}
    assert ai.library_scan({"a.c": "void f(void)\n{\n}\n"})["schedule"] == {"main": None, "start": [], "loop": [], "loop_found": False}
    forever = ai.library_scan({"main.c": "int main(void)\n{\n    init();\n    for (;;)\n    {\n        poll();\n    }\n}\n"})
    assert forever["schedule"]["start"] == ["init"] and forever["schedule"]["loop"] == ["poll"]


# ----------------------------------------------------------------------------- the form as notes
ANSWERS = {"bus_address": " 0x0B ", "chg_state": "command 0x54, bit 2", "dsg_state": "command 0x54,  bit 1",
           "all_off": "0x0010 written to command 0x00", "all_off_then": "turns the FETs off after 10 s, itself after 20 s"}


def test_the_form_writes_its_lines_in_one_order_and_only_for_answers_that_were_given():
    lines = ai.form_notes("gauge", ANSWERS, series_cells=4, ic_protections=ai.default_ic_protections("gauge"),
                          sorted_by_hand={"BSP_Board_Rev": "No effect", "HAL_IncTick": "Time"})
    assert lines == [
        "structure: Gauge IC + Host MCU (the IC measures, protects and switches the FETs; the MCU reads it and sends commands)",
        "cells in series: 4",
        "bus address of the IC: 0x0B",
        "CHG FET state is read from: command 0x54, bit 2",
        "DSG FET state is read from: command 0x54, bit 1",
        "command that turns every FET off: 0x0010 written to command 0x00",
        "after that command the IC: turns the FETs off after 10 s, itself after 20 s",
        "protections done by the IC: COV, CUV, OCC, OCD, OT, UT",
        "protections done by the firmware: none",
        "library function BSP_Board_Rev: no effect",
        "library function HAL_IncTick: time",
    ]
    assert requester_notes("\n".join(lines)) == "\n".join(lines)                       # they go into a request as they are
    only = ai.form_notes("gauge", {"bus_address": "0x0B", "chg_state": "  "}, series_cells=3, ic_protections=["COV", "CUV"])
    assert only == ["structure: Gauge IC + Host MCU (the IC measures, protects and switches the FETs; the MCU reads it and sends commands)",
                    "cells in series: 3", "bus address of the IC: 0x0B", "protections done by the IC: COV, CUV",
                    "protections done by the firmware: OCC, OCD, OT, UT"]


def test_the_form_of_an_afe_asks_how_the_firmware_switches_the_fets_and_leaves_the_protections_to_it():
    assert ai.default_ic_protections("afe") == [] and ai.default_ic_protections("gauge") == list(ai.PROTECTIONS)
    lines = ai.form_notes("afe", {**ANSWERS, "chg_switch": "MCU pin PB3", "dsg_switch": "MCU pin PB4"}, series_cells=4,
                          ic_protections=ai.default_ic_protections("afe"))
    assert lines[0] == "structure: AFE + Host MCU (the IC measures; the MCU protects and switches the FETs)"
    assert "the firmware switches the CHG FET with: MCU pin PB3" in lines and "the firmware switches the DSG FET with: MCU pin PB4" in lines
    assert lines[-2:] == ["protections done by the IC: none", "protections done by the firmware: COV, CUV, OCC, OCD, OT, UT"]
    # a field of the other structure is left out
    gauge = ai.form_notes("gauge", {"chg_switch": "MCU pin PB3"}, series_cells=4, ic_protections=list(ai.PROTECTIONS))
    assert not [line for line in gauge if "switches the CHG FET" in line]


def test_without_a_structure_and_without_an_answer_the_form_adds_nothing():
    assert ai.form_notes(None) == [] and ai.form_notes(None, {}, series_cells=4, ic_protections=["COV"]) == []
    assert ai.form_notes(None, {"bus_address": "0x0B"}, series_cells=4) == ["bus address of the IC: 0x0B"]
    assert ai.form_notes(None, sorted_by_hand={"BSP_Board_Rev": "No effect"}) == ["library function BSP_Board_Rev: no effect"]
    with pytest.raises(ValueError, match="unknown structure 'both'"):
        ai.form_notes("both")
    with pytest.raises(ValueError, match="unknown protection 'OVP'"):
        ai.form_notes("gauge", ic_protections=["OVP"])


def test_the_notes_of_a_request_are_the_lines_of_the_form_and_the_typed_text():
    assert ai.join_notes([], None) == "" and ai.join_notes([], "") == ""
    assert ai.join_notes([], "1. Cells in series: 4.\n") == "1. Cells in series: 4.\n"       # the typed text as it is
    assert ai.join_notes(["structure: x", "cells in series: 4"], "") == "structure: x\ncells in series: 4"
    assert ai.join_notes(["structure: x"], "\nA charger holds 16.8 V.\n") == "structure: x\n\nA charger holds 16.8 V."
    assert ai.join_notes(["structure: x"], "  \n ") == "structure: x"
