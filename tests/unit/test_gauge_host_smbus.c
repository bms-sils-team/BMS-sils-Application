/*
 * Unit test of the gauge IC + host MCU example with SMBus (dut/examples/gauge_host_smbus).
 *
 * It is compiled together with the sources of the example and looks at what the judged outputs of the
 * platform contract do not show: the registers of the virtual gauge, the traffic on the simulated SMBus
 * and the state of the host firmware. tests/python/test_dut_gauge_host_smbus.py builds and runs it.
 */

#include "bms_dut_v2.h"
#include "bms_dut_v2_reset.h"
#include "bms_dut_v2_telemetry.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "board.h"
#include "gauge_drv.h"
#include "host_app.h"
#include "sim_board.h"
#include "virtual_gauge.h"

/* The DUT configuration of the M50T requirement set (dut/dut_params_v2.json). */
static const float THRESHOLDS[BMS_DUT_V2_THRESHOLDS] = {
    4.2f, 4.1f, 2.5f, 2.7f, 12.22f, 1.0f, -26.19f, -1.0f, 55.0f, 50.0f, -20.0f, -15.0f};
static const uint32_t DELAYS[BMS_DUT_V2_THRESHOLDS] = {
    50U, 20U, 50U, 20U, 20U, 10U, 20U, 10U, 50U, 50U, 50U, 50U};

static uint32_t g_count[BMS_DUT_V2_CHANNELS];
static int32_t g_tripped[BMS_DUT_V2_CHANNELS];
static int32_t g_charge_enable;
static int32_t g_discharge_enable;
static uint32_t g_fault_mask;
static int g_checks;

static void require_true(int condition, const char *message)
{
    g_checks += 1;
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(EXIT_FAILURE);
    }
}

static int is_near(float value, float expected)
{
    float difference = value - expected;

    return difference > -1.0e-4f && difference < 1.0e-4f;
}

static float quiet_nan(void)
{
    uint32_t bits = 0x7FC00000UL;
    float value;

    memcpy(&value, &bits, sizeof value);
    return value;
}

/* A new run: the platform resets the DUT and starts from an empty protection state. */
static void new_run(void)
{
    uint32_t i;

    bms_dut_reset_v2();
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        g_count[i] = 0U;
        g_tripped[i] = 0;
    }
}

/* One tick of the platform, with the protection state carried from tick to tick as the harness does. */
static int tick(float vmax, float vmin, float current_a, float temperature_c)
{
    uint32_t count_out[BMS_DUT_V2_CHANNELS];
    int32_t tripped_out[BMS_DUT_V2_CHANNELS];
    uint32_t i;
    int status;

    status = bms_dut_step_v2(vmax, vmin, current_a, temperature_c, THRESHOLDS, DELAYS,
                             g_count, g_tripped, count_out, tripped_out,
                             &g_charge_enable, &g_discharge_enable, &g_fault_mask);
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        g_count[i] = count_out[i];
        g_tripped[i] = tripped_out[i];
    }
    return status;
}

static int ticks(uint32_t n, float vmax, float vmin, float current_a, float temperature_c)
{
    int status = 0;
    uint32_t i;

    for (i = 0U; i < n; ++i) {
        status = tick(vmax, vmin, current_a, temperature_c);
    }
    return status;
}

static uint32_t read_status_word(uint8_t command)
{
    uint8_t data[4] = {0U, 0U, 0U, 0U};
    uint8_t length = 0U;

    require_true(Board_SmbusReadBlock(GAUGE_SMBUS_ADDRESS, command, data, 4U, &length) == BOARD_OK,
                 "a status block is acknowledged");
    require_true(length == 4U, "a status block has 4 bytes");
    return (uint32_t)data[0] | ((uint32_t)data[1] << 8) | ((uint32_t)data[2] << 16) | ((uint32_t)data[3] << 24);
}

/* ------------------------------------------------------------------------------------------------ */
static void test_registers_carry_the_pack_values_in_the_units_of_the_gauge(void)
{
    const HostStatus *host = Host_GetStatus();
    uint16_t word = 0U;

    new_run();
    require_true(tick(4.1234f, 3.9876f, -12.3456f, 25.0f) == 0, "a normal tick returns 0");
    require_true(host->gauge.cell_voltage_1_mv == 4123U, "the highest cell voltage is read in mV");
    require_true(host->gauge.cell_voltage_2_mv == 3988U, "the lowest cell voltage is read in mV, rounded");
    require_true(host->gauge.current_ma == -12346, "the current is read in mA, signed, rounded");
    require_true(host->gauge.temperature_dk == 2982U, "25 degC is read as 298.2 K (unit 0.1 K)");
    require_true(Board_SmbusReadWord(GAUGE_SMBUS_ADDRESS, GAUGE_CMD_CURRENT, &word) == BOARD_OK &&
                 (int16_t)word == -12346, "the register itself holds the same current");
    require_true(g_charge_enable == 1 && g_discharge_enable == 1 && g_fault_mask == 0UL,
                 "no protection: both FETs on, empty fault mask");

    (void)tick(4.0f, 4.0f, -38.5f, 25.0f);
    require_true(host->gauge.current_ma == -32768, "a discharge current beyond the register stays at -32768 mA");
    (void)tick(4.0f, 4.0f, 40.0f, 25.0f);
    require_true(host->gauge.current_ma == 32767, "a charge current beyond the register stays at 32767 mA");
    (void)tick(4.0f, 4.0f, 0.0f, -20.04f);
    require_true(host->gauge.temperature_dk == 2531U, "-20.04 degC is read as 253.1 K");
}

static void test_the_data_block_carries_both_cell_voltages(void)
{
    uint8_t data[32];
    uint8_t length = 0U;
    uint32_t i;
    int rest_is_zero = 1;

    new_run();
    (void)tick(4.1f, 3.3f, 0.0f, 25.0f);
    require_true(Board_SmbusReadBlock(GAUGE_SMBUS_ADDRESS, GAUGE_CMD_DA_STATUS_1, data, 32U, &length) == BOARD_OK,
                 "the data block is acknowledged");
    require_true(length == 32U, "the data block has 32 bytes");
    require_true(((uint32_t)data[0] | ((uint32_t)data[1] << 8)) == 4100UL, "cell 1: highest voltage, low byte first");
    require_true(((uint32_t)data[2] | ((uint32_t)data[3] << 8)) == 3300UL, "cell 2: lowest voltage, low byte first");
    for (i = 4U; i < 32U; ++i) {
        rest_is_zero = rest_is_zero && (data[i] == 0U);
    }
    require_true(rest_is_zero, "the fields the model does not fill are 0");
    require_true(Board_SmbusReadBlock(GAUGE_SMBUS_ADDRESS, GAUGE_CMD_DA_STATUS_1, data, 4U, &length) == BOARD_OK &&
                 length == 4U, "a short buffer gets as many bytes as it holds");
}

static void test_the_bus_acknowledges_only_the_gauge_and_its_commands(void)
{
    uint16_t word = 0U;
    uint8_t data[4];
    uint8_t length = 0U;
    uint32_t before;
    uint32_t failed_before;

    new_run();
    (void)tick(4.0f, 4.0f, 0.0f, 25.0f);
    before = SimBoard_Transfers();
    failed_before = SimBoard_FailedTransfers();
    require_true(Board_SmbusReadWord(0x18U, GAUGE_CMD_TEMPERATURE, &word) == BOARD_BUS_ERROR,
                 "no device answers at another address");
    require_true(Board_SmbusReadWord(GAUGE_SMBUS_ADDRESS, 0x09U, &word) == BOARD_BUS_ERROR,
                 "a command the model does not know is not acknowledged");
    require_true(Board_SmbusReadBlock(GAUGE_SMBUS_ADDRESS, 0x50U, data, 4U, &length) == BOARD_BUS_ERROR,
                 "a block the model does not know is not acknowledged");
    require_true(Board_SmbusWriteWord(GAUGE_SMBUS_ADDRESS, GAUGE_CMD_TEMPERATURE, 1U) == BOARD_BUS_ERROR,
                 "only ManufacturerAccess can be written");
    require_true(Board_SmbusReadWord(GAUGE_SMBUS_ADDRESS, GAUGE_CMD_TEMPERATURE, &word) == BOARD_OK,
                 "a known command is acknowledged");
    require_true(SimBoard_Transfers() - before == 5U && SimBoard_FailedTransfers() - failed_before == 4U,
                 "the board counts every transfer and every failed one");
}

static void test_one_poll_is_six_reads_and_no_write(void)
{
    uint32_t before;

    new_run();
    (void)tick(4.0f, 4.0f, 0.0f, 25.0f);
    before = SimBoard_Transfers();
    (void)tick(4.0f, 4.0f, 0.0f, 25.0f);
    require_true(SimBoard_Transfers() - before == 6U, "a poll without a fault is six transfers");
    require_true(SimBoard_FailedTransfers() == 0U && GaugeDrv_BusErrorCount() == 0U, "none of them fails");
    require_true(Host_GetStatus()->polls == 2U, "the host polled once per tick");
}

static void test_state_of_charge_starts_from_the_voltage_and_then_counts_charge(void)
{
    const HostStatus *host = Host_GetStatus();

    new_run();
    (void)tick(3.722f, 3.722f, 0.0f, 25.0f);
    require_true(host->gauge.relative_soc_pct == 50U, "3.722 V at rest is 50 % in the table");
    /* 0.5 C charge: 9.72 A of 19.44 Ah. 1 % of the capacity takes 72 s = 720 ticks. */
    (void)ticks(359U, 3.8f, 3.8f, 9.72f, 25.0f);
    require_true(host->gauge.relative_soc_pct == 50U, "0.4986 % of charge later it still reads 50 %");
    (void)ticks(1U, 3.8f, 3.8f, 9.72f, 25.0f);
    require_true(host->gauge.relative_soc_pct == 51U, "at 50.5 % it reads 51 %");
    (void)ticks(360U, 3.8f, 3.8f, 9.72f, 25.0f);
    require_true(host->gauge.relative_soc_pct == 51U, "at 51.0 % it reads 51 %");
    (void)ticks(1440U, 3.8f, 3.8f, -9.72f, 25.0f);
    require_true(host->gauge.relative_soc_pct == 49U, "2 % of discharge later it reads 49 %");

    new_run();
    (void)tick(3.9f, 3.7f, 0.0f, 25.0f);
    require_true(host->gauge.relative_soc_pct == 47U, "the lowest cell sets it: 3.700 V is 47.4 %");
    new_run();
    (void)tick(2.4f, 2.4f, 0.0f, 25.0f);
    require_true(host->gauge.relative_soc_pct == 0U, "below the table it is 0 %");
    new_run();
    (void)tick(4.3f, 4.3f, 0.0f, 25.0f);
    require_true(host->gauge.relative_soc_pct == 100U, "above the table it is 100 %");
}

static void test_a_temperature_fault_makes_the_host_shut_both_fets_through_the_gauge(void)
{
    const HostStatus *host = Host_GetStatus();
    uint32_t writes_before;

    new_run();
    (void)ticks(49U, 4.0f, 4.0f, 0.0f, 60.0f);
    require_true(g_fault_mask == 0UL && g_charge_enable == 1 && g_discharge_enable == 1,
                 "49 ticks above the threshold: no trip yet");
    writes_before = SimBoard_Transfers();
    (void)tick(4.0f, 4.0f, 0.0f, 60.0f);
    require_true(g_fault_mask == BMS_DUT_V2_FAULT_OT, "the 50th tick trips over-temperature");
    require_true(g_charge_enable == 0 && g_discharge_enable == 0, "both FETs are off in the trip tick");
    require_true(SimBoard_Transfers() - writes_before == 8U, "the trip poll is six reads and the two command words");
    require_true(host->emergency_shutdown == 1 && (host->flags & HOST_FLAG_TEMPERATURE) != 0UL,
                 "the host asks for the shutdown and reports the temperature fault");
    require_true(host->trip_events == 1U, "the host counts the trip");
    require_true((read_status_word(GAUGE_CMD_SAFETY_STATUS) & GAUGE_SAFETY_OTD) != 0UL,
                 "without charge current the gauge reports over-temperature in discharge");
    require_true((read_status_word(GAUGE_CMD_OPERATION_STATUS) & GAUGE_OP_EMSHUT) != 0UL,
                 "the gauge is in the emergency FET shutdown");
    require_true((read_status_word(GAUGE_CMD_OPERATION_STATUS) & (GAUGE_OP_CHG | GAUGE_OP_DSG)) == 0UL,
                 "and reports both FETs off");

    writes_before = SimBoard_Transfers();
    (void)tick(4.0f, 4.0f, 1.0f, 60.0f);
    require_true(SimBoard_Transfers() - writes_before == 6U, "while the shutdown lasts the host sends no command");
    require_true((read_status_word(GAUGE_CMD_SAFETY_STATUS) & GAUGE_SAFETY_OTC) != 0UL,
                 "with charge current the gauge reports over-temperature in charge");
    require_true(g_fault_mask == BMS_DUT_V2_FAULT_OT && host->trip_events == 1U,
                 "for the host it is the same over-temperature fault");

    (void)ticks(49U, 4.0f, 4.0f, 0.0f, 45.0f);
    require_true(g_charge_enable == 0 && g_discharge_enable == 0, "49 ticks below the recovery threshold: still off");
    (void)tick(4.0f, 4.0f, 0.0f, 45.0f);
    require_true(g_fault_mask == 0UL && g_charge_enable == 1 && g_discharge_enable == 1,
                 "the 50th tick recovers and the host releases both FETs");
    require_true((read_status_word(GAUGE_CMD_OPERATION_STATUS) & GAUGE_OP_EMSHUT) == 0UL,
                 "the gauge has left the emergency FET shutdown");
}

static void test_a_voltage_fault_is_left_to_the_gauge(void)
{
    uint32_t before;

    new_run();
    (void)ticks(49U, 4.25f, 4.0f, 0.0f, 25.0f);
    before = SimBoard_Transfers();
    (void)tick(4.25f, 4.0f, 0.0f, 25.0f);
    require_true(g_fault_mask == BMS_DUT_V2_FAULT_COV, "the 50th tick trips over-voltage");
    require_true(g_charge_enable == 0 && g_discharge_enable == 1, "the gauge blocks charging, discharging stays open");
    require_true(SimBoard_Transfers() - before == 6U, "the host sends no command");
    require_true((read_status_word(GAUGE_CMD_OPERATION_STATUS) & GAUGE_OP_XCHG) != 0UL &&
                 (read_status_word(GAUGE_CMD_OPERATION_STATUS) & GAUGE_OP_EMSHUT) == 0UL,
                 "charging is disabled by the gauge, without an emergency shutdown");
}

static void test_the_fet_command_needs_both_words_within_four_seconds(void)
{
    VGaugeSettings settings;
    VGaugePackValues pack = {4.0f, 4.0f, 0.0f, 25.0f};
    VGaugeProtectionState in;
    VGaugeProtectionState out;
    uint32_t i;

    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
        settings.protection[i].trip = THRESHOLDS[2U * i];
        settings.protection[i].recovery = THRESHOLDS[2U * i + 1U];
        settings.protection[i].trip_ticks = DELAYS[2U * i];
        settings.protection[i].recovery_ticks = DELAYS[2U * i + 1U];
        in.count[i] = 0U;
        in.tripped[i] = 0;
    }

    VGauge_PowerOn();
    require_true(VGauge_WriteWord(0x00U, 0x043DU) == VGAUGE_NO_ACKNOWLEDGE, "before its first measurement the gauge answers nothing");
    VGauge_Step(&settings, &pack, &in, &out, 100U);
    require_true(VGauge_ChargeFetOn() == 1 && VGauge_DischargeFetOn() == 1, "after a valid measurement both FETs are on");

    require_true(VGauge_WriteWord(0x00U, 0x043DU) == VGAUGE_OK, "the second word alone is acknowledged");
    require_true(VGauge_ChargeFetOn() == 1 && VGauge_DischargeFetOn() == 1, "but it switches nothing");

    (void)VGauge_WriteWord(0x00U, 0x270CU);
    for (i = 0U; i < 41U; ++i) {
        VGauge_Step(&settings, &pack, &in, &out, 100U);
    }
    (void)VGauge_WriteWord(0x00U, 0x043DU);
    require_true(VGauge_ChargeFetOn() == 1 && VGauge_DischargeFetOn() == 1, "4.1 s after the first word the second is too late");

    (void)VGauge_WriteWord(0x00U, 0x270CU);
    for (i = 0U; i < 40U; ++i) {
        VGauge_Step(&settings, &pack, &in, &out, 100U);
    }
    (void)VGauge_WriteWord(0x00U, 0x043DU);
    require_true(VGauge_ChargeFetOn() == 0 && VGauge_DischargeFetOn() == 0, "4.0 s after the first word it switches both FETs off");
    VGauge_Step(&settings, &pack, &in, &out, 100U);
    require_true(VGauge_ChargeFetOn() == 0 && VGauge_DischargeFetOn() == 0, "the shutdown stays over the next tick");
    (void)VGauge_WriteWord(0x00U, 0x1234U);
    require_true(VGauge_ChargeFetOn() == 0, "another word changes nothing");
    (void)VGauge_WriteWord(0x00U, 0x23A7U);
    require_true(VGauge_ChargeFetOn() == 1 && VGauge_DischargeFetOn() == 1, "the exit word releases both FETs");
}

static void test_without_a_measurement_the_gauge_is_silent_and_the_host_reports_it(void)
{
    const HostStatus *host = Host_GetStatus();
    uint16_t word = 0U;

    new_run();
    (void)tick(4.0f, 4.0f, 0.0f, 25.0f);
    require_true(tick(quiet_nan(), 4.0f, 0.0f, 25.0f) == -1, "a tick without a measurement returns -1");
    require_true(g_fault_mask == (BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID),
                 "with the fail-safe fault mask of the contract");
    require_true(g_charge_enable == 0 && g_discharge_enable == 0, "and both FETs off");
    require_true(host->failed_reads == 6U && (host->flags & HOST_FLAG_NO_GAUGE_DATA) != 0UL,
                 "every read of the poll failed and the host reports that it has no gauge data");
    require_true(host->gauge.cell_voltage_1_mv == 4000U, "the host keeps the last value it could read");
    require_true(Board_SmbusReadWord(GAUGE_SMBUS_ADDRESS, GAUGE_CMD_TEMPERATURE, &word) == BOARD_BUS_ERROR,
                 "the gauge acknowledges nothing in that tick");
    require_true(tick(4.0f, 4.0f, 0.0f, 25.0f) == 0, "the next tick with a measurement returns 0 again");
    require_true((host->flags & HOST_FLAG_NO_GAUGE_DATA) == 0UL && host->failed_polls_in_a_row == 0U,
                 "and the host has data again");
}

static void test_a_gauge_lost_for_three_seconds_makes_the_host_let_its_supply_go(void)
{
    const HostStatus *host = Host_GetStatus();
    uint32_t polls;

    new_run();
    (void)ticks(10U, 4.0f, 4.0f, 0.0f, 25.0f);
    (void)ticks(29U, quiet_nan(), 4.0f, 0.0f, 25.0f);
    require_true(SimBoard_SupplyHold() == 1 && (host->flags & HOST_FLAG_GAUGE_LOST) == 0UL,
                 "2.9 s without the gauge: the host still holds its supply");
    require_true(tick(4.0f, 4.0f, 0.0f, 25.0f) == 0 && host->failed_polls_in_a_row == 0U,
                 "the gauge comes back in time and the host goes on");

    (void)ticks(30U, quiet_nan(), 4.0f, 0.0f, 25.0f);
    require_true(SimBoard_SupplyHold() == 0 && host->supply_hold == 0, "3.0 s without the gauge: the supply-hold pin is low");
    require_true((host->flags & HOST_FLAG_GAUGE_LOST) != 0UL, "and the loss is latched");
    polls = host->polls;
    require_true(ticks(20U, 4.0f, 4.0f, 0.0f, 25.0f) == -1, "without its supply the host gives no report: -1");
    require_true(host->polls == polls, "the host firmware no longer runs");
    require_true(g_fault_mask == (BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID),
                 "the fault mask stays the fail-safe one");

    new_run();
    require_true(tick(4.0f, 4.0f, 0.0f, 25.0f) == 0, "after the reset entry the board runs again");
    require_true(SimBoard_SupplyHold() == 1 && host->flags == 0UL && host->polls == 1U && host->trip_events == 0U,
                 "with the state of a power-on");
}

static void test_without_the_reset_entry_the_board_keeps_its_state(void)
{
    const HostStatus *host = Host_GetStatus();
    uint32_t i;

    new_run();
    (void)ticks(50U, 4.0f, 4.0f, 0.0f, 60.0f);
    require_true(host->trip_events == 1U && host->polls == 50U, "a run with one trip");
    /* the next run starts with an empty protection state, but without the reset entry */
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        g_count[i] = 0U;
        g_tripped[i] = 0;
    }
    (void)tick(4.0f, 4.0f, 0.0f, 25.0f);
    require_true(host->polls == 51U && host->trip_events == 1U, "the host still carries the counters of the run before");
    require_true(g_charge_enable == 1 && g_discharge_enable == 1, "it releases the shutdown that run left in the gauge");
}

static void test_the_telemetry_entry_hands_out_what_the_host_has(void)
{
    float v[BMS_DUT_V2_TELEMETRY_VALUES];
    uint32_t polls_before;
    uint32_t transfers_before;

    new_run();
    bms_dut_telemetry_v2(v);
    require_true(v[BMS_DUT_V2_TLM_MAX_VOLTAGE_V] == BMS_DUT_V2_TLM_NONE && v[BMS_DUT_V2_TLM_SOC_PCT] == BMS_DUT_V2_TLM_NONE,
                 "before the first poll the host has no measured value");
    require_true(is_near(v[BMS_DUT_V2_TLM_SUPPLY_HOLD], 1.0f) && is_near(v[BMS_DUT_V2_TLM_STATUS], 0.0f) &&
                 is_near(v[BMS_DUT_V2_TLM_SPARE], 0.0f), "but it holds its supply, has no flag set and has not polled");

    (void)tick(4.1234f, 3.9876f, -12.3456f, 25.0f);
    polls_before = Host_GetStatus()->polls;
    transfers_before = SimBoard_Transfers();
    bms_dut_telemetry_v2(v);
    require_true(is_near(v[BMS_DUT_V2_TLM_MAX_VOLTAGE_V], 4.123f) && is_near(v[BMS_DUT_V2_TLM_MIN_VOLTAGE_V], 3.988f),
                 "the cell voltages the host read, in V");
    require_true(is_near(v[BMS_DUT_V2_TLM_CURRENT_A], -12.346f), "the current the host read, in A");
    require_true(is_near(v[BMS_DUT_V2_TLM_TEMPERATURE_C], 25.05f), "the temperature the host read: 298.2 K is 25.05 degC");
    require_true(is_near(v[BMS_DUT_V2_TLM_SOC_PCT], 77.0f), "the state of charge the host read");
    require_true(is_near(v[BMS_DUT_V2_TLM_SPARE], 1.0f), "the spare value is the number of polls since power-on");
    require_true(Host_GetStatus()->polls == polls_before && SimBoard_Transfers() == transfers_before,
                 "asking for the telemetry is no poll and no transfer");

    (void)tick(quiet_nan(), 3.9f, 0.0f, 25.0f);
    bms_dut_telemetry_v2(v);
    require_true(is_near(v[BMS_DUT_V2_TLM_MAX_VOLTAGE_V], 4.123f), "without a measurement the host keeps its last value");
    require_true(is_near(v[BMS_DUT_V2_TLM_STATUS], (float)HOST_FLAG_NO_GAUGE_DATA), "and its flags say that it has no gauge data");

    (void)ticks(30U, quiet_nan(), 3.9f, 0.0f, 25.0f);
    bms_dut_telemetry_v2(v);
    require_true(is_near(v[BMS_DUT_V2_TLM_SUPPLY_HOLD], 0.0f), "after 3 s without the gauge the supply-hold pin is reported low");
    (void)ticks(5U, 4.0f, 3.9f, 0.0f, 25.0f);
    bms_dut_telemetry_v2(v);
    require_true(is_near(v[BMS_DUT_V2_TLM_SPARE], 31.0f), "and the poll counter stands still: the host no longer runs");
    bms_dut_telemetry_v2(NULL);
}

int main(void)
{
    test_registers_carry_the_pack_values_in_the_units_of_the_gauge();
    test_the_data_block_carries_both_cell_voltages();
    test_the_bus_acknowledges_only_the_gauge_and_its_commands();
    test_one_poll_is_six_reads_and_no_write();
    test_state_of_charge_starts_from_the_voltage_and_then_counts_charge();
    test_a_temperature_fault_makes_the_host_shut_both_fets_through_the_gauge();
    test_a_voltage_fault_is_left_to_the_gauge();
    test_the_fet_command_needs_both_words_within_four_seconds();
    test_without_a_measurement_the_gauge_is_silent_and_the_host_reports_it();
    test_a_gauge_lost_for_three_seconds_makes_the_host_let_its_supply_go();
    test_without_the_reset_entry_the_board_keeps_its_state();
    test_the_telemetry_entry_hands_out_what_the_host_has();
    printf("gauge_host_smbus unit test: %d checks passed\n", g_checks);
    return EXIT_SUCCESS;
}
