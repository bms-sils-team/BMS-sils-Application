/*
 * Unit test of the gauge IC + host MCU example with SMBus (dut/examples/gauge_host_smbus).
 *
 * It is compiled together with the sources of the example and looks at what the judged outputs of the
 * platform contract do not show: the registers of the virtual gauge, the traffic on the simulated SMBus
 * and the state of the host firmware. tests/python/test_dut_gauge_host_smbus.py builds and runs it.
 */

#include "bms_dut_v2.h"
#include "bms_dut_v2_command.h"
#include "bms_dut_v2_report.h"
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

/* The fault mask that carries exactly the trip states the DUT handed out in the last tick. */
static uint32_t fault_mask_of_the_trip_states(void)
{
    uint32_t mask = 0UL;
    uint32_t i;

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        if (g_tripped[i] != 0) {
            mask |= (1UL << i);
        }
    }
    return mask;
}

/*
 * What reaches the pack from outside in the ticks that follow, as the platform hands it over before every
 * tick: the four values the board of the example has an input for; the others at their defaults.
 */
static void command(float charge_request, float discharge_request, float shutdown_request, float heartbeat)
{
    float values[BMS_DUT_V2_COMMAND_VALUES] = BMS_DUT_V2_CMD_DEFAULTS;

    values[BMS_DUT_V2_CMD_CHARGE_REQUEST] = charge_request;
    values[BMS_DUT_V2_CMD_DISCHARGE_REQUEST] = discharge_request;
    values[BMS_DUT_V2_CMD_SHUTDOWN_REQUEST] = shutdown_request;
    values[BMS_DUT_V2_CMD_HEARTBEAT] = heartbeat;
    bms_dut_command_v2(values);
}

/* The report of the last tick, as the platform asks for it. */
static float g_report[BMS_DUT_V2_REPORT_VALUES];

static int normal_tick(void)
{
    int status = tick(4.0f, 3.9f, 0.0f, 25.0f);

    bms_dut_report_v2(g_report);
    return status;
}

static void normal_ticks(uint32_t n)
{
    uint32_t i;

    for (i = 0U; i < n; ++i) {
        (void)normal_tick();
    }
}

static int both_fets_are(int level)
{
    return g_charge_enable == level && g_discharge_enable == level;
}

/*
 * A new run of a pack nobody uses: 119.9 s at 2.75 V on the lowest cell, then `polls` polls at 2.69 V,
 * below the shutdown voltage of the gauge. The pack current is the 40 mA the board itself draws. The first
 * poll at 2.69 V is the first after the 120 s in which the host does not cut its supply.
 */
static void idle_at_low_voltage_after_the_boot_grace(uint32_t polls)
{
    new_run();
    (void)ticks(1199U, 3.0f, 2.75f, -0.04f, 25.0f);
    (void)ticks(polls, 3.0f, 2.69f, -0.04f, 25.0f);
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
    /* The rest of the block for a gauge of three cells: (4100 + 3300) / 2 = 3700 mV, no fourth cell, and
       4100 + 3300 + 3700 = 11100 mV at the BAT pin and, with the DSG FET on, at the pack terminal. */
    require_true(((uint32_t)data[4] | ((uint32_t)data[5] << 8)) == 3700UL, "cell 3: the mean of the highest and the lowest");
    require_true(((uint32_t)data[6] | ((uint32_t)data[7] << 8)) == 0UL, "cell 4: a gauge of three cells has none");
    require_true(((uint32_t)data[8] | ((uint32_t)data[9] << 8)) == 11100UL, "BAT voltage: the sum of the three cells");
    require_true(((uint32_t)data[10] | ((uint32_t)data[11] << 8)) == 11100UL, "PACK voltage: the same while the DSG FET is on");
    for (i = 12U; i < 32U; ++i) {
        rest_is_zero = rest_is_zero && (data[i] == 0U);
    }
    require_true(rest_is_zero, "without a pack current the four cell currents and the six powers are 0");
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
    /* 0x0C is MaxError of the IC: a word between the ones the model answers (0x08 to 0x0B and 0x0D) that it
       does not have */
    require_true(Board_SmbusReadWord(GAUGE_SMBUS_ADDRESS, 0x0CU, &word) == BOARD_BUS_ERROR,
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
    (void)tick(3.709f, 3.709f, 0.0f, 25.0f);
    require_true(host->gauge.relative_soc_pct == 50U, "3.709 V at rest is 50 % in the table");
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
    require_true(host->gauge.relative_soc_pct == 49U, "the lowest cell sets it: 3.700 V is 48.8 %");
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
    require_true(ticks(20U, 4.0f, 4.0f, 0.0f, 25.0f) == 0,
                 "the gauge measures again and the pack goes on with the gauge alone: 0");
    require_true(host->polls == polls, "the host firmware no longer runs");
    require_true(g_fault_mask == fault_mask_of_the_trip_states(), "the fault mask is the trip states of the gauge");
    require_true(g_fault_mask == (BMS_DUT_V2_FAULT_OT | BMS_DUT_V2_FAULT_UT),
                 "20 ticks after its safe state the voltage and current protections have recovered, the temperature ones not yet");
    require_true((read_status_word(GAUGE_CMD_OPERATION_STATUS) & GAUGE_OP_EMSHUT) != 0UL &&
                 g_charge_enable == 0 && g_discharge_enable == 0,
                 "the shutdown the host asked for when the gauge came back stays: nobody is left to release it");

    new_run();
    require_true(tick(4.0f, 4.0f, 0.0f, 25.0f) == 0, "after the reset entry the board runs again");
    require_true(SimBoard_SupplyHold() == 1 && host->flags == 0UL && host->polls == 1U && host->trip_events == 0U,
                 "with the state of a power-on");
}

static void test_the_gauge_reports_a_lowest_cell_below_its_shutdown_voltage(void)
{
    const HostStatus *host = Host_GetStatus();

    new_run();
    (void)tick(3.0f, 2.7f, 0.0f, 25.0f);
    require_true((read_status_word(GAUGE_CMD_OPERATION_STATUS) & GAUGE_OP_SDV) == 0UL &&
                 (host->gauge.operation_status & GAUGE_OP_SDV) == 0UL,
                 "a lowest cell at 2700 mV: the gauge does not report [SDV]");
    (void)tick(3.0f, 2.699f, 0.0f, 25.0f);
    require_true(host->gauge.cell_voltage_2_mv == 2699U &&
                 (read_status_word(GAUGE_CMD_OPERATION_STATUS) & GAUGE_OP_SDV) != 0UL,
                 "a lowest cell at 2699 mV: the gauge reports [SDV]");
    require_true((host->gauge.operation_status & GAUGE_OP_SDV) != 0UL, "and the host has read it");
    require_true(g_charge_enable == 1 && g_discharge_enable == 1 && g_fault_mask == 0UL,
                 "[SDV] alone is no protection: both FETs stay on and the fault mask is empty");
    (void)tick(3.0f, 2.7f, 0.0f, 25.0f);
    require_true((read_status_word(GAUGE_CMD_OPERATION_STATUS) & GAUGE_OP_SDV) == 0UL,
                 "back at 2700 mV the bit is gone: it follows the register, without a latch");
}

static void test_an_idle_pack_at_low_voltage_makes_the_host_let_its_supply_go(void)
{
    const HostStatus *host = Host_GetStatus();
    float v[BMS_DUT_V2_TELEMETRY_VALUES];

    /* below the shutdown voltage of the gauge from power-on */
    new_run();
    (void)ticks(1199U, 3.0f, 2.69f, -0.04f, 25.0f);
    require_true(host->low_voltage_polls == 0U && SimBoard_SupplyHold() == 1,
                 "in the first 120 s after power-on the host does not count");
    (void)ticks(20U, 3.0f, 2.69f, -0.04f, 25.0f);
    require_true(host->low_voltage_polls == HOST_LOW_VOLTAGE_CONFIRM_POLLS && SimBoard_SupplyHold() == 1 &&
                 (host->flags & HOST_FLAG_LOW_VOLTAGE_CUT) == 0UL,
                 "20 polls and 1.9 s after that time it still holds its supply");
    require_true(tick(3.0f, 2.69f, -0.04f, 25.0f) == 0, "the poll that cuts the supply still gives its report: 0");
    require_true(SimBoard_SupplyHold() == 0 && host->supply_hold == 0,
                 "2.0 s at low voltage without a load: the supply-hold pin is low");
    require_true(host->flags == HOST_FLAG_LOW_VOLTAGE_CUT && host->polls == 1220U,
                 "the cut is latched, it is the only flag, and it came with the 1220th poll");
    require_true(g_charge_enable == 1 && g_discharge_enable == 1 && g_fault_mask == 0UL,
                 "the cut is no protection: the FETs stay as the gauge has them and the fault mask is empty");

    (void)ticks(30U, 3.3f, 3.2f, 0.0f, 25.0f);
    bms_dut_telemetry_v2(v);
    require_true(host->polls == 1220U && is_near(v[BMS_DUT_V2_TLM_SPARE], 1220.0f),
                 "the host firmware no longer runs: its poll counter stands still");
    require_true(is_near(v[BMS_DUT_V2_TLM_SUPPLY_HOLD], 0.0f) &&
                 is_near(v[BMS_DUT_V2_TLM_STATUS], (float)HOST_FLAG_LOW_VOLTAGE_CUT),
                 "the telemetry reports the pin low and the latched cut");
    require_true(is_near(v[BMS_DUT_V2_TLM_MIN_VOLTAGE_V], 2.69f),
                 "and the values of the host stay those of its last poll, whatever the pack does now");

    new_run();
    require_true(tick(3.0f, 2.69f, -0.04f, 25.0f) == 0 && SimBoard_SupplyHold() == 1 && host->flags == 0UL,
                 "the reset entry powers the board on again, with a new 120 s");
}

/* A poll that is not one of an idle pack at low voltage, and whether the host must start counting again. */
typedef struct {
    float min_cell_voltage_v;
    float current_a;
    int restarts;
    const char *what;
} OtherPoll;

static void test_a_load_a_charge_current_or_a_higher_voltage_restarts_the_count(void)
{
    static const OtherPoll OTHER_POLLS[] = {
        {2.69f, -0.5f, 1, "a load of 500 mA restarts the count"},
        {2.69f, -0.499f, 0, "a load of 499 mA counts as no load"},
        {2.69f, 0.5f, 1, "a charge current of 500 mA restarts the count"},
        {2.69f, 0.2f, 1, "a charge current of 200 mA restarts the count: the pack is being charged"},
        {2.69f, 0.199f, 0, "a charge current of 199 mA does not count as charging"},
        {2.7f, -0.04f, 1, "a lowest cell back at 2700 mV restarts the count"}};
    const HostStatus *host = Host_GetStatus();
    uint32_t k;

    for (k = 0U; k < (uint32_t)(sizeof OTHER_POLLS / sizeof OTHER_POLLS[0]); ++k) {
        const OtherPoll *other = &OTHER_POLLS[k];

        idle_at_low_voltage_after_the_boot_grace(20U);
        require_true(SimBoard_SupplyHold() == 1 && host->low_voltage_polls == HOST_LOW_VOLTAGE_CONFIRM_POLLS,
                     "20 polls at low voltage: one more would cut the supply");
        (void)tick(3.0f, other->min_cell_voltage_v, other->current_a, 25.0f);
        if (other->restarts == 0) {
            require_true(SimBoard_SupplyHold() == 0, other->what);
        } else {
            require_true(SimBoard_SupplyHold() == 1 && host->low_voltage_polls == 0U, other->what);
            (void)ticks(20U, 3.0f, 2.69f, -0.04f, 25.0f);
            require_true(SimBoard_SupplyHold() == 1, "20 polls after the restart the host still holds its supply");
            (void)tick(3.0f, 2.69f, -0.04f, 25.0f);
            require_true(SimBoard_SupplyHold() == 0 && (host->flags & HOST_FLAG_LOW_VOLTAGE_CUT) != 0UL,
                         "the 21st poll after the restart cuts it");
        }
    }

    /* a poll without data */
    idle_at_low_voltage_after_the_boot_grace(20U);
    (void)tick(quiet_nan(), 2.69f, -0.04f, 25.0f);
    require_true(SimBoard_SupplyHold() == 1 && host->low_voltage_polls == 0U, "a poll without data restarts the count");
    (void)ticks(20U, 3.0f, 2.69f, -0.04f, 25.0f);
    require_true(SimBoard_SupplyHold() == 1, "20 polls with data later the host still holds its supply");
    (void)tick(3.0f, 2.69f, -0.04f, 25.0f);
    require_true(SimBoard_SupplyHold() == 0, "the 21st cuts it");
}

static void test_with_the_host_off_the_pack_goes_on_with_the_gauge_alone(void)
{
    const HostStatus *host = Host_GetStatus();
    uint32_t polls;

    idle_at_low_voltage_after_the_boot_grace(21U);
    require_true(SimBoard_SupplyHold() == 0, "the host has let its supply go");
    polls = host->polls;

    /* a temperature fault: the gauge alone disables only the direction in use */
    (void)ticks(49U, 3.0f, 2.69f, 0.0f, 60.0f);
    require_true(g_fault_mask == 0UL, "49 ticks above the over-temperature threshold: no trip yet");
    require_true(tick(3.0f, 2.69f, 0.0f, 60.0f) == 0 && g_fault_mask == BMS_DUT_V2_FAULT_OT,
                 "the 50th tick: the gauge trips over-temperature, and the call still returns 0");
    require_true(g_charge_enable == 1 && g_discharge_enable == 0,
                 "without charge current the gauge blocks discharging; the charge FET stays on");
    require_true((read_status_word(GAUGE_CMD_OPERATION_STATUS) & GAUGE_OP_EMSHUT) == 0UL,
                 "nobody commands the emergency shutdown any more");
    (void)tick(3.0f, 2.69f, 1.0f, 60.0f);
    require_true(g_charge_enable == 0 && g_discharge_enable == 1,
                 "with charge current it blocks charging and the discharge FET is on again");

    /* an under-voltage fault is the gauge's own in either case */
    (void)ticks(50U, 3.0f, 2.45f, 0.0f, 25.0f);
    require_true((g_fault_mask & BMS_DUT_V2_FAULT_CUV) != 0UL && g_discharge_enable == 0,
                 "50 ticks below the under-voltage threshold: the gauge trips and blocks discharging");
    require_true(g_fault_mask == fault_mask_of_the_trip_states(), "the fault mask is the trip states of the gauge");
    require_true(host->polls == polls, "the host firmware has not run in all these ticks");

    require_true(tick(quiet_nan(), 2.45f, 0.0f, 25.0f) == -1 &&
                 g_fault_mask == (BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID) &&
                 g_charge_enable == 0 && g_discharge_enable == 0,
                 "a tick without a measurement is the safe state of the gauge: -1, the fail-safe mask, both FETs off");
    require_true(tick(3.0f, 2.45f, 0.0f, 25.0f) == 0, "and the next tick with a measurement returns 0 again");
}

static void test_the_command_entry_puts_the_values_on_the_inputs_of_the_board(void)
{
    const HostStatus *host = Host_GetStatus();
    float values[BMS_DUT_V2_COMMAND_VALUES] = BMS_DUT_V2_CMD_DEFAULTS;

    new_run();
    (void)normal_tick();
    require_true(host->inputs.charge_request == 1 && host->inputs.discharge_request == 1 &&
                 host->inputs.shutdown_request == 0 && host->inputs.system_heard == 1,
                 "after power-on the inputs are those of a pack that runs on its own");
    command(0.0f, 1.0f, 1.0f, 0.0f);
    (void)normal_tick();
    require_true(host->inputs.charge_request == 0 && host->inputs.discharge_request == 1 &&
                 host->inputs.shutdown_request == 1 && host->inputs.system_heard == 0,
                 "the host reads the values of the command entry in its next poll");
    (void)normal_tick();
    require_true(host->inputs.charge_request == 0 && host->inputs.shutdown_request == 1,
                 "a value is a level: it holds until the entry is called again");
    command(0.49f, 0.5f, 0.0f, 1.0f);
    (void)normal_tick();
    require_true(host->inputs.charge_request == 0 && host->inputs.discharge_request == 1,
                 "a level is 1 from 0.5 on");
    command(BMS_DUT_V2_CMD_NONE, quiet_nan(), BMS_DUT_V2_CMD_NONE, quiet_nan());
    (void)normal_tick();
    require_true(host->inputs.charge_request == 1 && host->inputs.discharge_request == 1 &&
                 host->inputs.shutdown_request == 0 && host->inputs.system_heard == 1,
                 "a slot without a value, or not a number, is the level of a pack that runs on its own");
    values[BMS_DUT_V2_CMD_CHARGER_PRESENT] = 1.0f;
    values[BMS_DUT_V2_CMD_BUTTON] = 1.0f;
    values[BMS_DUT_V2_CMD_FAULT_RESET] = 1.0f;
    values[BMS_DUT_V2_CMD_FIRST_SPARE] = 7.0f;
    bms_dut_command_v2(values);
    require_true(normal_tick() == 0 && both_fets_are(1) && host->flags == 0UL,
                 "the values this board has no input for change nothing");
    bms_dut_command_v2(NULL);
    new_run();
    (void)normal_tick();
    require_true(host->inputs.shutdown_request == 0, "the reset entry puts the inputs back as well");
}

static void test_the_report_entry_hands_out_what_the_host_sent(void)
{
    uint32_t i;
    int all_missing = 1;

    new_run();
    bms_dut_report_v2(g_report);
    for (i = 0U; i < BMS_DUT_V2_REPORT_VALUES; ++i) {
        all_missing = all_missing && (g_report[i] == BMS_DUT_V2_RPT_NONE);
    }
    require_true(all_missing, "before the first poll the host has sent nothing: every value is missing");

    (void)normal_tick();
    require_true(is_near(g_report[BMS_DUT_V2_RPT_CHARGE_VOLTAGE_V], 12.6f) &&
                 is_near(g_report[BMS_DUT_V2_RPT_CHARGE_CURRENT_A], 3.888f),
                 "a pack without a fault asks a charger for 12.6 V and 3.888 A");
    require_true(is_near(g_report[BMS_DUT_V2_RPT_CHARGE_LIMIT_A], 9.72f) &&
                 is_near(g_report[BMS_DUT_V2_RPT_DISCHARGE_LIMIT_A], 19.44f),
                 "and grants 9.72 A of charge and 19.44 A of discharge");
    require_true(is_near(g_report[BMS_DUT_V2_RPT_ALIVE_COUNTER], 1.0f) && is_near(g_report[BMS_DUT_V2_RPT_FAULT_PIN], 0.0f) &&
                 g_report[BMS_DUT_V2_RPT_POWER_MODE] == BMS_DUT_V2_POWER_RUN,
                 "the first report: alive counter 1, no fault, running");
    require_true(g_report[BMS_DUT_V2_RPT_HEATER_DRIVE] == BMS_DUT_V2_RPT_NONE &&
                 g_report[BMS_DUT_V2_RPT_FIRST_SPARE] == BMS_DUT_V2_RPT_NONE,
                 "the values this host does not send are missing");
    normal_ticks(255U);
    require_true(is_near(g_report[BMS_DUT_V2_RPT_ALIVE_COUNTER], 0.0f) && Host_GetStatus()->polls == 256U,
                 "the alive counter has 8 bits: the 256th report carries 0");

    /* a full pack: nothing is asked of a charger, the limit stays */
    new_run();
    (void)tick(4.3f, 4.3f, 0.0f, 25.0f);
    bms_dut_report_v2(g_report);
    require_true(Host_GetStatus()->gauge.relative_soc_pct == 100U && is_near(g_report[BMS_DUT_V2_RPT_CHARGE_CURRENT_A], 0.0f) &&
                 is_near(g_report[BMS_DUT_V2_RPT_CHARGE_LIMIT_A], 9.72f),
                 "at 100 % the host asks no charge of a charger and still grants the charge current");

    /* a tick without a measurement */
    new_run();
    (void)normal_tick();
    (void)tick(quiet_nan(), 3.9f, 0.0f, 25.0f);
    bms_dut_report_v2(g_report);
    require_true(is_near(g_report[BMS_DUT_V2_RPT_FAULT_PIN], 1.0f) && is_near(g_report[BMS_DUT_V2_RPT_CHARGE_LIMIT_A], 0.0f) &&
                 is_near(g_report[BMS_DUT_V2_RPT_DISCHARGE_LIMIT_A], 0.0f) && is_near(g_report[BMS_DUT_V2_RPT_ALIVE_COUNTER], 2.0f),
                 "without gauge data the host reports a fault and grants no current, and it is still alive");
    bms_dut_report_v2(NULL);
}

static void test_the_host_opens_both_fets_while_the_system_wants_no_output(void)
{
    const HostStatus *host = Host_GetStatus();
    uint32_t before;

    new_run();
    normal_ticks(5U);
    command(0.0f, 1.0f, 0.0f, 1.0f);
    require_true(normal_tick() == 0 && both_fets_are(1) && host->flags == 0UL,
                 "the system does not ask for charging: the output stays on, the host can only switch both FETs");
    require_true(is_near(g_report[BMS_DUT_V2_RPT_CHARGE_LIMIT_A], 0.0f) && is_near(g_report[BMS_DUT_V2_RPT_CHARGE_VOLTAGE_V], 0.0f) &&
                 is_near(g_report[BMS_DUT_V2_RPT_DISCHARGE_LIMIT_A], 19.44f),
                 "but the host grants no charge current and asks none of a charger");
    command(1.0f, 0.0f, 0.0f, 1.0f);
    (void)normal_tick();
    require_true(both_fets_are(1) && is_near(g_report[BMS_DUT_V2_RPT_DISCHARGE_LIMIT_A], 0.0f) &&
                 is_near(g_report[BMS_DUT_V2_RPT_CHARGE_LIMIT_A], 9.72f),
                 "the same for discharging alone");

    command(0.0f, 0.0f, 0.0f, 1.0f);
    before = SimBoard_Transfers();
    require_true(normal_tick() == 0 && both_fets_are(0), "the system asks for neither: both FETs are off in that tick");
    require_true(SimBoard_Transfers() - before == 8U && host->emergency_shutdown == 1 &&
                 host->flags == HOST_FLAG_OUTPUT_NOT_WANTED,
                 "through the two command words to the gauge, with the flag that says why");
    require_true(g_fault_mask == 0UL && is_near(g_report[BMS_DUT_V2_RPT_FAULT_PIN], 0.0f) &&
                 is_near(g_report[BMS_DUT_V2_RPT_CHARGE_LIMIT_A], 0.0f) && is_near(g_report[BMS_DUT_V2_RPT_DISCHARGE_LIMIT_A], 0.0f),
                 "a request is no fault: empty fault mask, fault pin low, no current granted");
    normal_ticks(20U);
    require_true(both_fets_are(0) && SimBoard_SupplyHold() == 1, "it holds for as long as the request does");
    command(1.0f, 1.0f, 0.0f, 1.0f);
    (void)normal_tick();
    require_true(both_fets_are(1) && host->flags == 0UL, "and both FETs are back in the tick the system asks for the output again");
}

static void test_a_system_controller_that_is_not_heard_makes_the_host_open_both_fets(void)
{
    const HostStatus *host = Host_GetStatus();

    new_run();
    normal_ticks(5U);
    command(1.0f, 1.0f, 0.0f, 0.0f);
    normal_ticks(19U);
    require_true(both_fets_are(1) && host->flags == 0UL, "1.9 s without the system controller: nothing yet");
    (void)normal_tick();
    require_true(both_fets_are(0) && host->flags == HOST_FLAG_SYSTEM_LOST, "2.0 s: both FETs off, the controller counts as lost");
    require_true(is_near(g_report[BMS_DUT_V2_RPT_FAULT_PIN], 1.0f) && g_fault_mask == 0UL,
                 "the host reports it on its fault pin; it is no protection of the pack");
    normal_ticks(50U);
    require_true(both_fets_are(0) && SimBoard_SupplyHold() == 1, "it stays so, and the host keeps running");
    command(1.0f, 1.0f, 0.0f, 1.0f);
    (void)normal_tick();
    require_true(both_fets_are(1) && host->flags == 0UL && is_near(g_report[BMS_DUT_V2_RPT_FAULT_PIN], 0.0f),
                 "in the tick the controller is heard again the host releases both FETs");
    command(1.0f, 1.0f, 0.0f, 0.0f);
    normal_ticks(19U);
    command(1.0f, 1.0f, 0.0f, 1.0f);
    (void)normal_tick();
    command(1.0f, 1.0f, 0.0f, 0.0f);
    normal_ticks(19U);
    require_true(both_fets_are(1), "the time counts from the last tick in which the controller was heard");
}

static void test_a_shutdown_request_opens_both_fets_and_then_lets_the_supply_go(void)
{
    const HostStatus *host = Host_GetStatus();
    uint32_t before;

    new_run();
    normal_ticks(5U);
    command(1.0f, 1.0f, 1.0f, 1.0f);
    normal_ticks(2U);
    require_true(both_fets_are(1) && host->flags == 0UL && g_report[BMS_DUT_V2_RPT_POWER_MODE] == BMS_DUT_V2_POWER_RUN,
                 "two polls with the request: nothing yet");
    command(1.0f, 1.0f, 0.0f, 1.0f);
    normal_ticks(1U);
    command(1.0f, 1.0f, 1.0f, 1.0f);
    normal_ticks(2U);
    require_true(both_fets_are(1) && host->flags == 0UL, "a poll without the request starts the count again");

    before = SimBoard_Transfers();
    require_true(normal_tick() == 0 && both_fets_are(0), "the third poll in a row: both FETs off");
    require_true(SimBoard_Transfers() - before == 8U && host->flags == HOST_FLAG_SHUTDOWN_REQUEST &&
                 SimBoard_SupplyHold() == 1,
                 "through the gauge, latched, and the host still holds its supply");
    require_true(g_report[BMS_DUT_V2_RPT_POWER_MODE] == BMS_DUT_V2_POWER_SHUTDOWN && is_near(g_report[BMS_DUT_V2_RPT_FAULT_PIN], 0.0f) &&
                 is_near(g_report[BMS_DUT_V2_RPT_DISCHARGE_LIMIT_A], 0.0f),
                 "its report says: shutting down, no fault, no current granted");
    command(1.0f, 1.0f, 0.0f, 1.0f);            /* the request may go: the shutdown is latched */
    before = SimBoard_Transfers();
    require_true(normal_tick() == 0 && SimBoard_SupplyHold() == 0 && host->supply_hold == 0,
                 "one poll later the gauge has confirmed that its FETs are shut down: the supply-hold pin is low");
    require_true(SimBoard_Transfers() - before == 6U && (read_status_word(GAUGE_CMD_OPERATION_STATUS) & GAUGE_OP_EMSHUT) != 0UL,
                 "that poll only read the gauge, which is in its emergency FET shutdown");
    require_true(g_report[BMS_DUT_V2_RPT_POWER_MODE] == BMS_DUT_V2_POWER_SHUTDOWN && is_near(g_report[BMS_DUT_V2_RPT_ALIVE_COUNTER], 12.0f),
                 "the last report of the host: shut down");

    (void)normal_tick();
    require_true(both_fets_are(0) && host->polls == 12U, "the board is off, and both FETs stay off: nobody releases them");
    require_true(g_report[BMS_DUT_V2_RPT_POWER_MODE] == BMS_DUT_V2_POWER_SHUTDOWN &&
                 g_report[BMS_DUT_V2_RPT_ALIVE_COUNTER] == BMS_DUT_V2_RPT_NONE &&
                 g_report[BMS_DUT_V2_RPT_FAULT_PIN] == BMS_DUT_V2_RPT_NONE &&
                 g_report[BMS_DUT_V2_RPT_CHARGE_LIMIT_A] == BMS_DUT_V2_RPT_NONE,
                 "a board that is off sends nothing; seen from outside the pack is shut down");

    /* during a temperature fault the gauge is already shut down: the supply goes in the poll that latches */
    new_run();
    (void)ticks(50U, 4.0f, 3.9f, 0.0f, 60.0f);
    require_true(both_fets_are(0) && SimBoard_SupplyHold() == 1, "an over-temperature: both FETs off, the board runs");
    command(1.0f, 1.0f, 1.0f, 1.0f);
    (void)ticks(2U, 4.0f, 3.9f, 0.0f, 60.0f);
    require_true(SimBoard_SupplyHold() == 1, "two polls with the request");
    (void)tick(4.0f, 3.9f, 0.0f, 60.0f);
    require_true(SimBoard_SupplyHold() == 0 && (host->flags & HOST_FLAG_SHUTDOWN_REQUEST) != 0UL,
                 "the third: the gauge is in its shutdown already, so the host lets its supply go at once");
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
    test_the_gauge_reports_a_lowest_cell_below_its_shutdown_voltage();
    test_an_idle_pack_at_low_voltage_makes_the_host_let_its_supply_go();
    test_a_load_a_charge_current_or_a_higher_voltage_restarts_the_count();
    test_with_the_host_off_the_pack_goes_on_with_the_gauge_alone();
    test_the_command_entry_puts_the_values_on_the_inputs_of_the_board();
    test_the_report_entry_hands_out_what_the_host_sent();
    test_the_host_opens_both_fets_while_the_system_wants_no_output();
    test_a_system_controller_that_is_not_heard_makes_the_host_open_both_fets();
    test_a_shutdown_request_opens_both_fets_and_then_lets_the_supply_go();
    test_without_the_reset_entry_the_board_keeps_its_state();
    test_the_telemetry_entry_hands_out_what_the_host_has();
    printf("gauge_host_smbus unit test: %d checks passed\n", g_checks);
    return EXIT_SUCCESS;
}
