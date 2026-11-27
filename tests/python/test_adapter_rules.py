"""Stand-ins of a vendor library from the platform's tables (bms_core/adapter_rules.py, 2026-11-27).

The two platform tables (dut/adapter_tables/stm32_hal.yaml, cyhal.yaml) are loaded and every row is checked; the
check of a row is tried with rows that break it; the lookup is tried on need lists written by hand, with a team
table that fills what the platform table lacks. Then two firmware folders made up for this test (an STM32 HAL
application and an Infineon cyhal one, no real firmware) are scanned with the bundled clang, their stand-ins are
written, and each is built with them and the platform parts with MSVC and with clang: a test file calls the
firmware's own functions, and pins, edges, timers and the bus to the virtual gauge do what the rows say. No model is
asked.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from bms_core import adapter_rules as ar
from bms_core import adapter_surface
from bms_core import dut_build_clang as dbc
from test_adapter_sim_parts import COMPILERS, _build, _free

ROOT = Path(__file__).resolve().parents[2]
PARTS = [ROOT / "dut" / "parts" / "sim_mcu", ROOT / "dut" / "parts" / "gauge_smbus",
         ROOT / "dut" / "examples" / "gauge_host_smbus" / "sim"]
PART_SOURCES = [PARTS[0] / "sim_mcu.c", PARTS[1] / "gauge_smbus.c", PARTS[2] / "virtual_gauge.c"]
HAVE_CLANG = dbc.find_clang() is not None
needs_clang = pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")


# --------------------------------------------------------------------------------------------- the tables
def test_both_platform_tables_load_with_every_row_accepted():
    tables = {t.sdk: t for t in ar.platform_tables()}
    assert set(tables) == {"stm32_hal", "cyhal"}
    for table in tables.values():
        assert table.rows and table.headers
        for row in table.rows.values():
            assert ar.check_row(row, table) is None
            assert ar.parse_prototype(row["prototype"])["name"] == row["name"]
    assert tables["stm32_hal"].rows["HAL_I2C_Mem_Read"]["op"] == "bus_read"
    assert tables["cyhal"].rows["cyhal_timer_start"]["op"] == "timer_start"


def test_every_name_a_declaration_provides_is_declared_by_its_text():
    for table in ar.platform_tables():
        for d in table.declarations:
            if d.pattern is not None or d.id == "base":      # base: the names of <stdint.h> and its kin
                continue
            missing = set(d.provides) - ar.declared_names(d.text)
            assert not missing, f"{table.sdk}/{d.id} provides {sorted(missing)} without declaring them"
        for d in table.declarations:
            for need in d.needs:
                assert table.declaration(need).pattern is None


def test_a_pattern_declaration_writes_one_text_per_name():
    table = ar.load_table("stm32_hal")
    d = table.declaration_for("GPIO_PIN_13")
    assert d.instance("GPIO_PIN_13").strip() == "#define GPIO_PIN_13 ((uint16_t)(1U << 13U))"
    assert table.declaration_for("GPIOC").instance("GPIOC").strip() == "#define GPIOC (&SilStm32_Gpio[(uint32_t)('C' - 'A')])"
    cy = ar.load_table("cyhal")
    assert cy.declaration_for("P11_5").instance("P11_5").strip() == \
        "#define P11_5 ((cyhal_gpio_t)((((uint32_t)11U) << 8) | ((uint32_t)5U)))"


def test_a_row_names_only_its_parameters_the_names_of_its_table_and_c():
    table = ar.load_table("stm32_hal")
    base = dict(table.rows["HAL_GPIO_WritePin"])
    assert ar.check_row(base, table) is None
    bad = {
        "a word of the contract": dict(base, level="thresholds[0] > 4.2f"),
        "a call of a platform part": dict(base, level="SimMcu_PinLevel(0U, 1U)"),
        "a name of nothing": dict(base, level="(PinState != s_somewhere)"),
        "two statements": dict(base, level="1; x = 2"),
        "a field the operation does not take": dict(base, address7="0x0BU"),
        "a field it lacks": {k: v for k, v in base.items() if k != "level"},
        "an operation of another kind": dict(base, op="timer_start"),
        "a kind of nothing": dict(base, kind="magic"),
        "the prototype of another function": dict(base, prototype="void HAL_Other(void)"),
    }
    for what, row in bad.items():
        assert ar.check_row(row, table), what
    assert "names thresholds" in ar.check_row(bad["a word of the contract"], table)
    assert "names SimMcu_PinLevel" in ar.check_row(bad["a call of a platform part"], table)
    assert "names s_somewhere" in ar.check_row(bad["a name of nothing"], table)
    body = {"name": "HAL_UART_Transmit", "kind": "body",
            "prototype": "HAL_StatusTypeDef HAL_UART_Transmit(void *huart, const uint8_t *pData, uint16_t Size, uint32_t Timeout)",
            "body": "(void)huart; (void)pData; (void)Size; (void)Timeout;\nreturn HAL_OK;"}
    assert ar.check_row(body, table) is None
    assert "names VGauge_ChargeFetOn" in ar.check_row(dict(body, body="return VGauge_ChargeFetOn() ? HAL_OK : HAL_ERROR;"), table)
    assert "has no return" in ar.check_row(dict(body, body="(void)huart;"), table)


def test_the_table_is_chosen_by_the_missing_vendor_headers():
    assert ar.choose_table(["stm32g0xx_hal.h"]).sdk == "stm32_hal"
    assert ar.choose_table(["cyhal.h", "cybsp.h"]).sdk == "cyhal"
    assert ar.choose_table(["FreeRTOS.h"]) is None
    assert ar.choose_table([]) is None


# --------------------------------------------------------------------------------------------- the lookup
NEEDS = {
    "missing_headers": ["stm32f4xx_hal.h", "FreeRTOS.h"],
    "functions": [{"name": "HAL_GPIO_WritePin", "calls": 3, "where": ["app.c:10"]},
                  {"name": "HAL_UART_Transmit", "calls": 1, "where": ["app.c:20"]},
                  {"name": "__HAL_RCC_GPIOA_CLK_ENABLE", "calls": 1, "where": ["main.c:40"]}],
    "types": [{"name": "GPIO_InitTypeDef", "uses": 1, "where": ["main.c:30"]}],
    "identifiers": [{"name": "GPIOA", "uses": 2, "where": ["app.c:10"]},
                    {"name": "GPIO_PIN_5", "uses": 2, "where": ["app.c:10"]},
                    {"name": "UART_WORDLENGTH_8B", "uses": 1, "where": ["main.c:50"]}],
    "members": [{"type": "GPIO_InitTypeDef", "member": "Pin", "uses": 1},
                {"type": "GPIO_InitTypeDef", "member": "Nope", "uses": 1}],
}

UART_ROW = {"name": "HAL_UART_Transmit", "kind": "constant", "returns": "HAL_OK", "needs": ["status"],
            "prototype": "HAL_StatusTypeDef HAL_UART_Transmit(void *huart, const uint8_t *pData, uint16_t Size, uint32_t Timeout)"}


def test_what_the_tables_lack_is_red_with_its_places():
    res = ar.resolve(NEEDS, ar.load_table("stm32_hal"))
    red = {(r["what"], r["name"]) for r in res.red}
    assert red == {("header", "FreeRTOS.h"), ("function", "HAL_UART_Transmit"), ("identifier", "UART_WORDLENGTH_8B"),
                   ("member", "GPIO_InitTypeDef.Nope")}
    uart = next(r for r in res.red if r["name"] == "HAL_UART_Transmit")
    assert uart["where"] == ["app.c:20"]
    clock = next(f for f in res.functions if f["name"] == "__HAL_RCC_GPIOA_CLK_ENABLE")
    assert clock["kind"] == "declaration" and clock["declaration"] == "rcc_clock_enable"
    with pytest.raises(ar.RulesError, match="have no answer"):
        ar.standin_files(res, {})


def test_a_team_row_fills_a_red_function_until_a_person_marks_it_wrong(tmp_path):
    table = ar.load_table("stm32_hal")
    path = ar.team_table_path(tmp_path / "adapter_rows", "stm32_hal")
    kept = ar.record_team_row(path, table, UART_ROW, review="unsure", by="tester", utc="2026-11-27T10:00:00Z")
    assert kept["review"] == "unsure" and kept["origin"] == "picked"
    merged = ar.with_team_rows(table, path)
    assert merged.team["rows"] == ["HAL_UART_Transmit"] and "HAL_UART_Transmit" not in table.rows
    res = ar.resolve(NEEDS, merged)
    assert ("function", "HAL_UART_Transmit") not in {(r["what"], r["name"]) for r in res.red}
    assert next(f for f in res.functions if f["name"] == "HAL_UART_Transmit")["source"] == "team"
    ar.mark_team_row(path, "stm32_hal", "HAL_UART_Transmit", review="wrong", by="reviewer", utc="2026-11-27T11:00:00Z")
    res = ar.resolve(NEEDS, ar.with_team_rows(table, path))
    uart = next(r for r in res.red if r["name"] == "HAL_UART_Transmit")
    assert "marked the row of HAL_UART_Transmit wrong" in uart["why"]
    body = dict(UART_ROW, kind="body", body="(void)huart; (void)pData; (void)Size; (void)Timeout;\nreturn HAL_OK;")
    body.pop("returns")
    ar.record_team_row(path, table, body, review="unsure", by="tester", utc="2026-11-27T12:00:00Z", origin="model")
    merged = ar.with_team_rows(table, path)
    assert "counts only when a person marked it right" in merged.team["refused"]["HAL_UART_Transmit"]
    ar.mark_team_row(path, "stm32_hal", "HAL_UART_Transmit", review="right", by="reviewer", utc="2026-11-27T13:00:00Z")
    assert ar.with_team_rows(table, path).rows["HAL_UART_Transmit"]["kind"] == "body"
    with pytest.raises(ar.RulesError, match="has a row of HAL_GPIO_WritePin itself"):
        ar.record_team_row(path, table, table.rows["HAL_GPIO_WritePin"], review="right", by="x", utc="now")
    with pytest.raises(ar.RulesError, match="names thresholds"):
        ar.record_team_row(path, table, dict(UART_ROW, returns="thresholds[0]"), review="right", by="x", utc="now")


def test_a_suggestion_takes_the_row_of_the_same_types_with_the_names_of_the_function():
    table = ar.load_table("stm32_hal")
    row = ar.suggest_row(table, "void HAL_GPIO_WritePin_Ex(GPIO_TypeDef *port, uint16_t mask, GPIO_PinState state)",
                         "translate", "pin_write")
    assert (row["port"], row["pins"], row["level"], row["requires"]) == (
        "port->sil_port", "mask", "(state != GPIO_PIN_RESET)", ["port != NULL"])
    assert ar.check_row(dict(row, source="team"), table) is None
    uart = ar.suggest_row(table, "HAL_StatusTypeDef HAL_UART_Transmit(UART_HandleTypeDef *huart, const uint8_t *pData, "
                                 "uint16_t Size, uint32_t Timeout)", "constant")
    assert uart["returns"] == "HAL_OK" and uart["needs"] == ["status"] and "requires" not in uart
    other = ar.suggest_row(table, "uint8_t Board_Pin(uint8_t which)", "translate", "pin_read")
    assert other["op"] == "pin_read" and "GPIOx" in other["port"]      # no row of these types: fields to edit


def test_a_team_declaration_gives_the_names_its_text_declares(tmp_path):
    table = ar.load_table("stm32_hal")
    path = ar.team_table_path(tmp_path, "stm32_hal")
    kept = ar.record_team_declaration(path, table, ident="uart", by="tester", utc="2026-11-27T10:00:00Z",
                                      text="typedef struct { uint32_t sil_unused; } UART_HandleTypeDef;\n"
                                           "#define UART_WORDLENGTH_8B (0x00000000U)\n")
    assert kept["provides"] == ["UART_HandleTypeDef", "UART_WORDLENGTH_8B"]
    merged = ar.with_team_rows(table, path)
    assert merged.declaration_for("UART_WORDLENGTH_8B").source == "team"
    res = ar.resolve(NEEDS, merged)
    assert ("identifier", "UART_WORDLENGTH_8B") not in {(r["what"], r["name"]) for r in res.red}
    for text, words in (("static int f(void) { return 1; }", "defines no function"), ("#include <stdio.h>", "includes nothing"),
                        ("#define GPIO_PIN_SET 1U", "declares GPIO_PIN_SET already"), ("/* nothing */", "declares no name")):
        with pytest.raises(ar.RulesError, match=words):
            ar.record_team_declaration(path, table, ident="bad", text=text, by="tester", utc="now")
    with pytest.raises(ar.RulesError, match="has a declaration 'status' itself"):
        ar.record_team_declaration(path, table, ident="status", text="#define X_OK 0U", by="tester", utc="now")


def test_the_pin_events_follow_the_family_and_call_only_what_the_firmware_defines():
    needs = {"missing_headers": ["stm32g0xx_hal.h"], "functions": [{"name": "HAL_GPIO_Init", "calls": 1, "where": []}],
             "types": [], "identifiers": [], "members": []}
    table = ar.load_table("stm32_hal")
    firmware = {"app.c": "void HAL_GPIO_EXTI_Falling_Callback(uint16_t GPIO_Pin)\n{\n    (void)GPIO_Pin;\n}\n"}
    stubs = {f["path"]: f["content"] for f in ar.standin_files(ar.resolve(needs, table), firmware)}[ar.STUBS_FILE]
    assert "HAL_GPIO_EXTI_Falling_Callback((uint16_t)(1UL << pin));" in stubs
    assert "HAL_GPIO_EXTI_Rising_Callback(" not in stubs and "HAL_GPIO_EXTI_Callback(" not in stubs
    needs["missing_headers"] = ["stm32f4xx_hal.h"]
    firmware = {"app.c": "void HAL_GPIO_EXTI_Callback(uint16_t GPIO_Pin)\n{\n    (void)GPIO_Pin;\n}\n"}
    stubs = {f["path"]: f["content"] for f in ar.standin_files(ar.resolve(needs, table), firmware)}[ar.STUBS_FILE]
    assert "    HAL_GPIO_EXTI_Callback((uint16_t)(1UL << pin));" in stubs


# --------------------------------------------------------------------------------------------- made-up firmware
STM32_FIRMWARE = {
    "Core/Inc/main.h": """\
#ifndef MAIN_H
#define MAIN_H
#include "stm32f4xx_hal.h"

#define LED_Pin GPIO_PIN_5
#define LED_GPIO_Port GPIOA
#define HOLD_Pin GPIO_PIN_6
#define HOLD_GPIO_Port GPIOA
#define KEY_Pin GPIO_PIN_13
#define KEY_GPIO_Port GPIOC

void Error_Handler(void);
#endif
""",
    "Core/Inc/pack_app.h": """\
#ifndef PACK_APP_H
#define PACK_APP_H
#include <stdint.h>
#include "main.h"

void PackApp_Init(I2C_HandleTypeDef *bus);
void PackApp_Poll(void);
uint32_t PackApp_VoltageMv(void);
uint32_t PackApp_Presses(void);
uint32_t PackApp_LastPollMs(void);
int PackApp_Status(void);
#endif
""",
    "Core/Src/pack_app.c": """\
#include "pack_app.h"

#define GAUGE_ADDRESS (0x0BU << 1)
#define CMD_VOLTAGE   0x09U

static I2C_HandleTypeDef *s_bus;
static uint32_t s_voltage_mv;
static uint32_t s_presses;
static uint32_t s_last_poll_ms;
static int s_status;

void PackApp_Init(I2C_HandleTypeDef *bus)
{
    s_bus = bus;
    s_voltage_mv = 0U;
    s_presses = 0U;
    s_last_poll_ms = 0U;
    s_status = -1;
}

void PackApp_Poll(void)
{
    uint8_t rx[3];

    if (HAL_I2C_Mem_Read(s_bus, GAUGE_ADDRESS, CMD_VOLTAGE, I2C_MEMADD_SIZE_8BIT, rx, 3U, 10U) == HAL_OK) {
        s_voltage_mv = (uint32_t)rx[0] | ((uint32_t)rx[1] << 8);
        s_status = 0;
    } else {
        s_status = 1;
    }
    s_last_poll_ms = HAL_GetTick();
    HAL_GPIO_TogglePin(LED_GPIO_Port, LED_Pin);
    if (HAL_GPIO_ReadPin(KEY_GPIO_Port, KEY_Pin) == GPIO_PIN_RESET) {
        HAL_GPIO_WritePin(HOLD_GPIO_Port, HOLD_Pin, GPIO_PIN_RESET);
    }
}

uint32_t PackApp_VoltageMv(void) { return s_voltage_mv; }
uint32_t PackApp_Presses(void) { return s_presses; }
uint32_t PackApp_LastPollMs(void) { return s_last_poll_ms; }
int PackApp_Status(void) { return s_status; }

void HAL_GPIO_EXTI_Callback(uint16_t GPIO_Pin)
{
    if (GPIO_Pin == KEY_Pin) {
        s_presses++;
    }
}
""",
    "Core/Src/main.c": """\
#include "main.h"
#include "pack_app.h"

I2C_HandleTypeDef hi2c1;

static void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_I2C1_Init(void);

int main(void)
{
    HAL_Init();
    SystemClock_Config();
    MX_GPIO_Init();
    MX_I2C1_Init();
    PackApp_Init(&hi2c1);
    while (1)
    {
        PackApp_Poll();
        HAL_Delay(100);
    }
}

static void SystemClock_Config(void)
{
    RCC_OscInitTypeDef osc = {0};
    RCC_ClkInitTypeDef clk = {0};

    osc.OscillatorType = RCC_OSCILLATORTYPE_HSI;
    osc.HSIState = RCC_HSI_ON;
    osc.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
    osc.PLL.PLLState = RCC_PLL_NONE;
    if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
        Error_Handler();
    }
    clk.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
    clk.SYSCLKSource = RCC_SYSCLKSOURCE_HSI;
    clk.AHBCLKDivider = RCC_SYSCLK_DIV1;
    clk.APB1CLKDivider = RCC_HCLK_DIV1;
    clk.APB2CLKDivider = RCC_HCLK_DIV1;
    if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_0) != HAL_OK) {
        Error_Handler();
    }
}

static void MX_I2C1_Init(void)
{
    hi2c1.Instance = I2C1;
    hi2c1.Init.ClockSpeed = 100000U;
    hi2c1.Init.DutyCycle = I2C_DUTYCYCLE_2;
    hi2c1.Init.OwnAddress1 = 0U;
    hi2c1.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
    hi2c1.Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;
    hi2c1.Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;
    hi2c1.Init.NoStretchMode = I2C_NOSTRETCH_DISABLE;
    if (HAL_I2C_Init(&hi2c1) != HAL_OK) {
        Error_Handler();
    }
}

static void MX_GPIO_Init(void)
{
    GPIO_InitTypeDef init = {0};

    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();
    HAL_GPIO_WritePin(HOLD_GPIO_Port, HOLD_Pin, GPIO_PIN_SET);
    init.Pin = LED_Pin | HOLD_Pin;
    init.Mode = GPIO_MODE_OUTPUT_PP;
    init.Pull = GPIO_NOPULL;
    init.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIOA, &init);
    init.Pin = KEY_Pin;
    init.Mode = GPIO_MODE_IT_FALLING;
    init.Pull = GPIO_PULLUP;
    HAL_GPIO_Init(KEY_GPIO_Port, &init);
    HAL_NVIC_SetPriority(EXTI15_10_IRQn, 2, 0);
    HAL_NVIC_EnableIRQ(EXTI15_10_IRQn);
}

void Error_Handler(void)
{
    __disable_irq();
    while (1)
    {
    }
}
""",
}

STM32_TEST = """\
#include <stdint.h>
#include "main.h"
#include "pack_app.h"
#include "sil_glue.h"
#include "sim_mcu.h"
#include "virtual_gauge.h"
#include "gauge_smbus.h"

static I2C_HandleTypeDef s_bus;

void T_Start(void)
{
    GPIO_InitTypeDef init;

    SimMcu_PowerOn();
    VGauge_SetSeriesCells(4U);
    VGauge_PowerOn();
    GaugeSmbus_Reset();
    SilSdk_Start();
    HAL_GPIO_WritePin(HOLD_GPIO_Port, HOLD_Pin, GPIO_PIN_SET);
    init.Pin = LED_Pin | HOLD_Pin;
    init.Mode = GPIO_MODE_OUTPUT_PP;
    init.Pull = GPIO_NOPULL;
    init.Speed = GPIO_SPEED_FREQ_LOW;
    init.Alternate = 0U;
    HAL_GPIO_Init(GPIOA, &init);
    init.Pin = KEY_Pin;
    init.Mode = GPIO_MODE_IT_FALLING;
    init.Pull = GPIO_PULLUP;
    HAL_GPIO_Init(KEY_GPIO_Port, &init);
    s_bus.Instance = I2C1;
    (void)HAL_I2C_Init(&s_bus);
    PackApp_Init(&s_bus);
}

void T_Poll(void) { PackApp_Poll(); }
uint32_t T_VoltageMv(void) { return PackApp_VoltageMv(); }
uint32_t T_Presses(void) { return PackApp_Presses(); }
uint32_t T_LastPollMs(void) { return PackApp_LastPollMs(); }
int T_Status(void) { return PackApp_Status(); }
int T_Read(uint16_t address, uint16_t command, uint16_t size)
{
    uint8_t rx[8];
    return (int)HAL_I2C_Mem_Read(&s_bus, address, command, size, rx, 3U, 10U);
}
"""

CYHAL_FIRMWARE = {
    "board_pins.h": """\
#ifndef BOARD_PINS_H
#define BOARD_PINS_H
#include "cyhal.h"

#define PIN_HOLD    P5_1
#define PIN_BUTTON  P0_4
#define PIN_SDA     P6_1
#define PIN_SCL     P6_0
#define GAUGE_ADDR  0x0BU
#endif
""",
    "board.h": """\
#ifndef BOARD_H
#define BOARD_H
#include <stdint.h>
#include "cyhal.h"

void Board_Init(void);
cyhal_i2c_t *Board_I2c(void);
uint32_t Board_Millis(void);
uint32_t Board_Presses(void);
void Board_Fail(void);
#endif
""",
    "board.c": """\
#include "board.h"
#include "board_pins.h"

static cyhal_i2c_t s_i2c;
static cyhal_timer_t s_timer;
static cyhal_gpio_callback_data_t s_button;
static volatile uint32_t s_ms;
static uint32_t s_presses;

static void on_tick(void *arg, cyhal_timer_event_t event)
{
    (void)arg;
    (void)event;
    s_ms++;
}

static void on_button(void *arg, cyhal_gpio_event_t event)
{
    (void)arg;
    if (event == CYHAL_GPIO_IRQ_FALL) {
        s_presses++;
    }
}

void Board_Fail(void)
{
    __disable_irq();
    for (;;) {
    }
}

void Board_Init(void)
{
    cyhal_i2c_cfg_t cfg;
    cyhal_timer_cfg_t timer;

    s_ms = 0U;
    s_presses = 0U;
    if (cyhal_gpio_init(PIN_HOLD, CYHAL_GPIO_DIR_OUTPUT, CYHAL_GPIO_DRIVE_STRONG, true) != CY_RSLT_SUCCESS) {
        Board_Fail();
    }
    (void)cyhal_gpio_init(PIN_BUTTON, CYHAL_GPIO_DIR_INPUT, CYHAL_GPIO_DRIVE_PULLUP, true);
    s_button.callback = on_button;
    s_button.callback_arg = NULL;
    cyhal_gpio_register_callback(PIN_BUTTON, &s_button);
    cyhal_gpio_enable_event(PIN_BUTTON, CYHAL_GPIO_IRQ_FALL, 3U, true);
    cfg.is_slave = false;
    cfg.address = 0U;
    cfg.frequencyhal_hz = 100000U;
    if ((cyhal_i2c_init(&s_i2c, PIN_SDA, PIN_SCL, NULL) != CY_RSLT_SUCCESS) ||
        (cyhal_i2c_configure(&s_i2c, &cfg) != CY_RSLT_SUCCESS)) {
        Board_Fail();
    }
    timer.is_continuous = true;
    timer.direction = CYHAL_TIMER_DIR_UP;
    timer.is_compare = false;
    timer.period = 999U;
    timer.compare_value = 0U;
    timer.value = 0U;
    (void)cyhal_timer_init(&s_timer, NC, NULL);
    (void)cyhal_timer_configure(&s_timer, &timer);
    (void)cyhal_timer_set_frequency(&s_timer, 1000000U);
    cyhal_timer_register_callback(&s_timer, on_tick, NULL);
    cyhal_timer_enable_event(&s_timer, CYHAL_TIMER_IRQ_TERMINAL_COUNT, 3U, true);
    if (cyhal_timer_start(&s_timer) != CY_RSLT_SUCCESS) {
        Board_Fail();
    }
}

cyhal_i2c_t *Board_I2c(void) { return &s_i2c; }
uint32_t Board_Millis(void) { return s_ms; }
uint32_t Board_Presses(void) { return s_presses; }
""",
    "monitor.h": """\
#ifndef MONITOR_H
#define MONITOR_H
#include <stdint.h>
#include "cyhal.h"

void Monitor_Init(cyhal_i2c_t *bus);
void Monitor_Run(void);
uint32_t Monitor_VoltageMv(void);
int Monitor_Status(void);
#endif
""",
    "monitor.c": """\
#include "monitor.h"
#include "board_pins.h"

static cyhal_i2c_t *s_bus;
static uint32_t s_voltage_mv;
static int s_status = -1;

void Monitor_Init(cyhal_i2c_t *bus)
{
    s_bus = bus;
    s_voltage_mv = 0U;
    s_status = -1;
}

void Monitor_Run(void)
{
    uint8_t rx[3];

    if (cyhal_i2c_master_mem_read(s_bus, GAUGE_ADDR, 0x09U, 1U, rx, 3U, 10U) == CY_RSLT_SUCCESS) {
        s_voltage_mv = (uint32_t)rx[0] | ((uint32_t)rx[1] << 8);
        s_status = 0;
    } else {
        s_status = 1;
    }
    if (cyhal_gpio_read(PIN_BUTTON) == false) {
        cyhal_gpio_write(PIN_HOLD, false);
    }
}

uint32_t Monitor_VoltageMv(void) { return s_voltage_mv; }
int Monitor_Status(void) { return s_status; }
""",
    "main.c": """\
#include "cybsp.h"
#include "cyhal.h"
#include "board.h"
#include "monitor.h"

int main(void)
{
    if (cybsp_init() != CY_RSLT_SUCCESS) {
        Board_Fail();
    }
    __enable_irq();
    Board_Init();
    Monitor_Init(Board_I2c());
    for (;;) {
        Monitor_Run();
        (void)cyhal_system_delay_ms(50U);
    }
}
""",
}

CYHAL_TEST = """\
#include <stdint.h>
#include "board.h"
#include "monitor.h"
#include "sil_glue.h"
#include "sim_mcu.h"
#include "virtual_gauge.h"
#include "gauge_smbus.h"

void T_Start(void)
{
    SimMcu_PowerOn();
    VGauge_SetSeriesCells(4U);
    VGauge_PowerOn();
    GaugeSmbus_Reset();
    SilSdk_Start();
    Board_Init();
    Monitor_Init(Board_I2c());
}

void T_Poll(void) { Monitor_Run(); }
uint32_t T_VoltageMv(void) { return Monitor_VoltageMv(); }
uint32_t T_Presses(void) { return Board_Presses(); }
uint32_t T_LastPollMs(void) { return Board_Millis(); }
int T_Status(void) { return Monitor_Status(); }
"""

GAUGE_STEP = """\
int T_GaugeStep(float max_v, float min_v, float current_a, float temperature_c)
{
    static const float trip[6] = {4.2f, 2.5f, 12.0f, -26.0f, 55.0f, -20.0f};
    static const float recovery[6] = {4.1f, 2.7f, 1.0f, -1.0f, 50.0f, -15.0f};
    VGaugeSettings settings;
    VGaugePackValues pack;
    VGaugeProtectionState state_in;
    VGaugeProtectionState state_out;
    uint32_t i;

    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
        settings.protection[i].trip = trip[i];
        settings.protection[i].recovery = recovery[i];
        settings.protection[i].trip_ticks = 10U;
        settings.protection[i].recovery_ticks = 10U;
        state_in.count[i] = 0U;
        state_in.tripped[i] = 0;
        state_out.count[i] = 0U;
        state_out.tripped[i] = 0;
    }
    pack.max_cell_voltage_v = max_v;
    pack.min_cell_voltage_v = min_v;
    pack.current_a = current_a;
    pack.temperature_c = temperature_c;
    VGauge_Step(&settings, &pack, &state_in, &state_out, 100U);
    return VGauge_HasValidData();
}
"""

EXPORTS = ["SimMcu_PinLevel", "SimMcu_PinIsOutput", "SimMcu_PinDrive", "SimMcu_DeliverPinEvents", "SimMcu_Advance",
           "SimMcu_TickMs", "T_GaugeStep", "T_Poll", "T_VoltageMv", "T_Presses", "T_LastPollMs", "T_Status", "T_Start"]


def _write(root: Path, files: dict) -> None:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="ascii", newline="\n")


def _standins(tmp: Path, firmware: dict) -> tuple:
    fw = tmp / "fw"
    _write(fw, firmware)
    scan = adapter_surface.scan_copy(fw, firmware)
    table = ar.choose_table(scan["needs"]["missing_headers"])
    res = ar.resolve(scan["needs"], table)
    return fw, scan, res, ar.standin_files(res, firmware)


@needs_clang
@pytest.mark.parametrize("firmware, sdk", [(STM32_FIRMWARE, "stm32_hal"), (CYHAL_FIRMWARE, "cyhal")], ids=["stm32", "cyhal"])
def test_a_made_up_firmware_needs_nothing_the_tables_lack_and_gets_the_same_bytes_twice(tmp_path, firmware, sdk):
    fw, scan, res, files = _standins(tmp_path, firmware)
    assert res.table.sdk == sdk and res.red == [] and scan["needs"]["unresolved"] == []
    again = ar.standin_files(ar.resolve(scan["needs"], ar.choose_table(scan["needs"]["missing_headers"])), firmware)
    assert files == again
    paths = [f["path"] for f in files]
    assert paths[0] == ar.SDK_HEADER and paths[-2:] == [ar.GLUE_HEADER, ar.STUBS_FILE]
    assert set(paths[1:-2]) == set(scan["needs"]["missing_headers"])
    for f in files:
        assert f["content"].isascii() and "\r" not in f["content"]


def _built(compiler: str, tmp: Path, firmware: dict, test_text: str):
    fw, scan, res, files = _standins(tmp, firmware)
    adapter = tmp / "adapter"
    _write(adapter, {f["path"]: f["content"] for f in files})
    (tmp / "t.c").write_text(test_text + "\n" + GAUGE_STEP, encoding="ascii", newline="\n")
    left_out = {o["path"] for o in scan["left_out"]}
    sources = [fw / p for p in sorted(firmware) if p.endswith(".c") and p not in left_out]
    sources += [adapter / ar.STUBS_FILE, *PART_SOURCES, tmp / "t.c"]
    include_dirs = sorted({(fw / p).parent for p in firmware if p.endswith(".h")}) + [adapter, *PARTS]
    lib = _build(compiler, tmp, "rules_test", sources, include_dirs, EXPORTS)
    for fn in ("SimMcu_PinLevel", "SimMcu_PinIsOutput"):
        getattr(lib, fn).argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    lib.SimMcu_PinDrive.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int]
    lib.SimMcu_Advance.argtypes = [ctypes.c_uint32]
    for fn in ("SimMcu_DeliverPinEvents", "SimMcu_TickMs", "T_VoltageMv", "T_Presses", "T_LastPollMs"):
        getattr(lib, fn).restype = ctypes.c_uint32
    lib.T_GaugeStep.argtypes = [ctypes.c_float] * 4
    return lib


#: the pins of the two made-up firmwares: (port, pin) of the hold output, the key input and the toggled LED
PINS = {"stm32": {"hold": (0, 6), "key": (2, 13), "led": (0, 5), "first_poll_ms": 0},
        "cyhal": {"hold": (5, 1), "key": (0, 4), "led": None, "first_poll_ms": 0}}


@needs_clang
@pytest.mark.parametrize("compiler", COMPILERS)
@pytest.mark.parametrize("which", ["stm32", "cyhal"])
def test_the_firmware_runs_on_its_stand_ins_pins_edges_time_and_the_gauge(tmp_path, compiler, which):
    firmware, test_text = (STM32_FIRMWARE, STM32_TEST) if which == "stm32" else (CYHAL_FIRMWARE, CYHAL_TEST)
    lib = _built(compiler, tmp_path, firmware, test_text)
    pins = PINS[which]
    try:
        lib.T_Start()
        hold, key = pins["hold"], pins["key"]
        assert lib.SimMcu_PinIsOutput(*hold) == 1 and lib.SimMcu_PinLevel(*hold) == 1   # written high before its set-up
        assert lib.SimMcu_PinIsOutput(*key) == 0
        lib.SimMcu_PinDrive(*key, 1)                     # the key idles high (pull-up)
        assert lib.T_GaugeStep(3.71, 3.69, -2.0, 25.0) == 1
        lib.T_Poll()
        assert lib.T_Status() == 0 and lib.T_VoltageMv() == 3710 + 3690 + 3700 + 3700
        if pins["led"]:
            assert lib.SimMcu_PinLevel(*pins["led"]) == 1  # toggled once
        lib.SimMcu_Advance(250)
        lib.T_Poll()
        assert lib.T_LastPollMs() == 250                  # HAL_GetTick, or 250 calls of the 1 ms timer callback
        assert lib.SimMcu_DeliverPinEvents() == 0
        lib.SimMcu_PinDrive(*key, 0)                     # pressed: a falling edge
        assert lib.SimMcu_DeliverPinEvents() == 1 and lib.T_Presses() == 1
        lib.SimMcu_PinDrive(*key, 1)                     # released: a rising edge, not configured
        assert lib.SimMcu_DeliverPinEvents() == 0 and lib.T_Presses() == 1
        lib.SimMcu_PinDrive(*key, 0)
        lib.T_Poll()                                     # the firmware reads the key low and drops its hold pin
        assert lib.SimMcu_PinLevel(*hold) == 0
        assert lib.T_GaugeStep(float("nan"), 3.69, -2.0, 25.0) == 0
        lib.T_Poll()
        assert lib.T_Status() == 1                       # the gauge acknowledges nothing: a failed transfer
    finally:
        _free(lib)
