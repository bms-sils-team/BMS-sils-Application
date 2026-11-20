/*
 * Unit test of the AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c).
 *
 * It is compiled together with the sources of the example and looks at what the judged outputs of the
 * platform contract do not show: the register model of the BQ76952 against the values of its manual
 * (TI SLUUBY2B), the transfers of the driver, and the start-up configuration the host leaves in the model.
 * tests/python/test_dut_afe_host_i2c.py builds and runs it.
 */

#include "bms_dut_v2.h"
#include "bms_dut_v2_reset.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "board.h"
#include "bq76952.h"
#include "host_app.h"
#include "sim_board.h"
#include "virtual_afe.h"

static const float THRESHOLDS[BMS_DUT_V2_THRESHOLDS] = {
    4.2f, 4.1f, 2.5f, 2.7f, 12.22f, 1.0f, -26.19f, -1.0f, 55.0f, 50.0f, -20.0f, -15.0f};
static const uint32_t DELAYS[BMS_DUT_V2_THRESHOLDS] = {
    50U, 20U, 50U, 20U, 20U, 10U, 20U, 10U, 50U, 50U, 50U, 50U};

static int g_checks;

static void require_true(int condition, const char *message)
{
    g_checks += 1;
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(EXIT_FAILURE);
    }
}

static int step(float vmax, float vmin, float current, float temperature, int32_t *charge, int32_t *discharge,
                uint32_t *mask)
{
    uint32_t count_in[BMS_DUT_V2_CHANNELS] = {0U, 0U, 0U, 0U, 0U, 0U};
    int32_t tripped_in[BMS_DUT_V2_CHANNELS] = {0, 0, 0, 0, 0, 0};
    uint32_t count_out[BMS_DUT_V2_CHANNELS];
    int32_t tripped_out[BMS_DUT_V2_CHANNELS];

    return bms_dut_step_v2(vmax, vmin, current, temperature, THRESHOLDS, DELAYS, count_in, tripped_in, count_out,
                           tripped_out, charge, discharge, mask);
}

static uint16_t read_word(uint8_t reg)
{
    uint16_t value = 0U;

    require_true(Bq76952_ReadWord(reg, &value) == BQ76952_OK, "a word of the model can be read");
    return value;
}

static uint8_t fet_status(void)
{
    uint8_t value = 0xFFU;

    require_true(Bq76952_ReadByte(BQ76952_CMD_FET_STATUS, &value) == BQ76952_OK, "0x7F FET Status can be read");
    return value;
}

static void test_power_on_defaults(void)
{
    uint8_t address[2] = {0x03U, 0x93U};      /* DA Configuration 0x9303, little endian */
    uint8_t bytes[2] = {0U, 0U};
    uint16_t word = 0U;

    VAfe_PowerOn();
    require_true(VAfe_ChargeFetOn() == 0 && VAfe_DischargeFetOn() == 0, "power-on: FET Test mode, both FETs off");
    require_true(VAfe_EnabledProtections() == 0x88UL, "power-on: Enabled Protections A 0x88, B and C 0");
    require_true(Board_I2cWrite(BQ76952_I2C_ADDRESS, BQ76952_CMD_SUBCOMMAND, address, 2U) == BOARD_OK,
                 "a data memory address alone is a read request");
    require_true(Board_I2cRead(BQ76952_I2C_ADDRESS, BQ76952_CMD_TRANSFER_BUFFER, bytes, 1U) == BOARD_OK &&
                 bytes[0] == 0x05U, "DA Configuration reads its default 0x05");
    require_true(Board_I2cRead(BQ76952_I2C_ADDRESS, BQ76952_CMD_CHECKSUM_LENGTH, bytes, 2U) == BOARD_OK &&
                 bytes[0] == (uint8_t)(~(0x03U + 0x93U + 0x05U) & 0xFFU) && bytes[1] == 5U,
                 "the response carries the checksum and length of SLUUBY2B page 13");
    require_true(VAfe_HasValidMeasurement() == 0, "power-on: no measurement yet");
    require_true(Bq76952_ReadWord(BQ76952_CMD_CELL1_VOLTAGE, &word) == BQ76952_ERROR,
                 "without a measurement a cell register is not acknowledged");
}

static void test_host_start_up_configuration(void)
{
    int32_t charge = -1;
    int32_t discharge = -1;
    uint32_t mask = 0xFFFFFFFFUL;

    bms_dut_reset_v2();
    require_true(VAfe_EnabledProtections() == 0UL, "the host switched every protection of the monitor off");
    require_true(VAfe_RefusedWrites() == 0UL, "the model refused none of the host's writes");
    require_true(VAfe_ChargeFetOn() == 0 && VAfe_DischargeFetOn() == 0, "both FETs stay off until the first poll");
    require_true((Host_GetStatus()->flags & HOST_FLAG_AFE_NOT_SET_UP) == 0UL, "the configuration succeeded");
    require_true(step(3.80f, 3.70f, 0.0f, 25.0f, &charge, &discharge, &mask) == 0 && charge == 1 && discharge == 1 &&
                 mask == 0UL, "the first valid poll switches both FETs on");
    require_true(fet_status() == (BQ76952_FET_STATUS_CHG | BQ76952_FET_STATUS_DSG),
                 "0x7F FET Status: bit 0 CHG, bit 2 DSG");
}

static void test_measurement_units(void)
{
    int16_t cells[16];
    uint16_t stack;
    uint16_t current;
    uint16_t temperature;

    VAfe_Measure(3.80f, 3.70f, -12.34f, 25.0f);
    require_true(Bq76952_ReadCellVoltages(16U, cells) == BQ76952_OK, "sixteen cell registers in one transfer");
    require_true(cells[0] == 3800 && cells[1] == 3700 && cells[2] == 3750 && cells[3] == 0 && cells[15] == 0,
                 "cell 1 the highest, cell 2 the lowest, cell 3 their mean, unused inputs 0 mV");
    stack = read_word(BQ76952_CMD_STACK_VOLTAGE);
    require_true(stack == 1125U, "the stack in 10 mV after DA Configuration 0x06");
    current = read_word(BQ76952_CMD_CC2_CURRENT);
    require_true((int16_t)current == -1234, "CC2 in 10 mA after DA Configuration 0x06, negative while discharging");
    temperature = read_word(BQ76952_CMD_TS1_TEMPERATURE);
    /* (25 + 273.15) x 10 is 2981.5 in single precision; the model rounds half away from zero, as lroundf does. */
    require_true(temperature == 2982U, "TS1 in 0.1 K");
}

static void test_fet_control_follows_table_12_29(void)
{
    require_true(Bq76952_WriteByte(BQ76952_SUB_FET_CONTROL, BQ76952_FET_CONTROL_DSG_OFF) == BQ76952_OK &&
                 VAfe_ChargeFetOn() == 1 && VAfe_DischargeFetOn() == 0, "FET_CONTROL bit 0 forces DSG off");
    require_true(fet_status() == BQ76952_FET_STATUS_CHG, "FET Status shows CHG only");
    require_true(Bq76952_WriteByte(BQ76952_SUB_FET_CONTROL, BQ76952_FET_CONTROL_CHG_OFF) == BQ76952_OK &&
                 VAfe_ChargeFetOn() == 0 && VAfe_DischargeFetOn() == 1, "FET_CONTROL bit 2 forces CHG off");
    require_true(fet_status() == BQ76952_FET_STATUS_DSG, "FET Status shows DSG only");
    require_true(Bq76952_WriteByte(BQ76952_SUB_FET_CONTROL, 0x0FU) == BQ76952_OK && VAfe_ChargeFetOn() == 0 &&
                 VAfe_DischargeFetOn() == 0, "FET_CONTROL 0x0F forces both off");
    require_true(Bq76952_Subcommand(BQ76952_SUB_ALL_FETS_ON) == BQ76952_OK && VAfe_ChargeFetOn() == 1 &&
                 VAfe_DischargeFetOn() == 1, "ALL_FETS_ON releases what the host blocked");
    require_true(Bq76952_Subcommand(BQ76952_SUB_CHG_PCHG_OFF) == BQ76952_OK && VAfe_ChargeFetOn() == 0 && VAfe_DischargeFetOn() == 1,
                 "CHG_PCHG_OFF blocks charging only");
    require_true(Bq76952_Subcommand(BQ76952_SUB_DSG_PDSG_OFF) == BQ76952_OK && VAfe_DischargeFetOn() == 0,
                 "DSG_PDSG_OFF blocks discharging");
    require_true(Bq76952_Subcommand(BQ76952_SUB_ALL_FETS_ON) == BQ76952_OK &&
                 Bq76952_Subcommand(BQ76952_SUB_ALL_FETS_OFF) == BQ76952_OK &&
                 VAfe_ChargeFetOn() == 0 && VAfe_DischargeFetOn() == 0, "ALL_FETS_OFF blocks both");
    require_true(Bq76952_WriteByte(BQ76952_SUB_FET_CONTROL, 0x00U) == BQ76952_OK && VAfe_ChargeFetOn() == 1 &&
                 VAfe_DischargeFetOn() == 1, "FET_CONTROL 0x00 allows both again");
    VAfe_SetFetOffPins(1, 0);
    require_true(VAfe_ChargeFetOn() == 0 && VAfe_DischargeFetOn() == 1, "the CFETOFF pin holds CHG off");
    VAfe_SetFetOffPins(0, 1);
    require_true(VAfe_ChargeFetOn() == 1 && VAfe_DischargeFetOn() == 0, "the DFETOFF pin holds DSG off");
    VAfe_SetFetOffPins(0, 0);
}

static void test_refused_writes(void)
{
    uint8_t bytes[3] = {0x97U, 0x00U, 0x0FU};                        /* FET_CONTROL, all off */
    uint8_t wrong[2] = {0x00U, 5U};                                   /* a wrong checksum */
    uint32_t refused = VAfe_RefusedWrites();

    require_true(Board_I2cWrite(BQ76952_I2C_ADDRESS, BQ76952_CMD_SUBCOMMAND, bytes, 3U) == BOARD_OK &&
                 Board_I2cWrite(BQ76952_I2C_ADDRESS, BQ76952_CMD_CHECKSUM_LENGTH, wrong, 2U) == BOARD_OK,
                 "the transfers themselves are acknowledged");
    require_true(VAfe_RefusedWrites() == refused + 1U && VAfe_ChargeFetOn() == 1,
                 "a wrong checksum: the write is not executed");
    require_true(Bq76952_WriteByte(BQ76952_DM_ENABLED_PROTECTIONS_A, 0x88U) == BQ76952_OK &&
                 VAfe_RefusedWrites() == refused + 2U && VAfe_EnabledProtections() == 0UL,
                 "a data memory write outside CONFIG_UPDATE mode is not executed");
    require_true(Bq76952_Subcommand(BQ76952_SUB_SET_CFGUPDATE) == BQ76952_OK &&
                 (read_word(BQ76952_CMD_BATTERY_STATUS) & 0x0001U) != 0U && VAfe_ChargeFetOn() == 0,
                 "CONFIG_UPDATE mode: Battery Status bit 0 set, FETs off");
    require_true(Bq76952_Subcommand(BQ76952_SUB_EXIT_CFGUPDATE) == BQ76952_OK && VAfe_ChargeFetOn() == 1,
                 "leaving CONFIG_UPDATE mode");
}

static void test_subcommand_readback(void)
{
    uint16_t status = 0U;
    uint8_t bytes[2] = {0U, 0U};

    require_true(Bq76952_SubcommandReadWord(BQ76952_SUB_MANUFACTURING_STATUS, &status) == BQ76952_OK &&
                 (status & BQ76952_MFG_STATUS_FET_EN) != 0U, "Manufacturing Status shows FET_EN after the host start");
    require_true(read_word(BQ76952_CMD_SUBCOMMAND) == BQ76952_SUB_MANUFACTURING_STATUS,
                 "0x3E/0x3F read back the subcommand when it is done");
    require_true(Board_I2cRead(BQ76952_I2C_ADDRESS, BQ76952_CMD_CHECKSUM_LENGTH, bytes, 2U) == BOARD_OK &&
                 bytes[0] == (uint8_t)(~(0x57U + 0x00U + 0x10U + 0x00U) & 0xFFU) && bytes[1] == 6U,
                 "the response checksum and length");
}

static void test_failed_measurement(void)
{
    int32_t charge = -1;
    int32_t discharge = -1;
    uint32_t mask = 0UL;
    float nan_value = 0.0f;
    uint32_t nan_bits = 0x7FC00000UL;         /* a quiet NaN */
    uint8_t status = 0U;

    memcpy(&nan_value, &nan_bits, sizeof nan_value);
    require_true(step(nan_value, 3.70f, 0.0f, 25.0f, &charge, &discharge, &mask) == -1 && charge == 0 &&
                 discharge == 0 && mask == (BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID),
                 "an invalid measurement gives the fail-safe outputs");
    require_true((Host_GetStatus()->flags & HOST_FLAG_NO_AFE_DATA) != 0UL, "the host flags its missing data");
    require_true(VAfe_ChargeFetOn() == 0 && VAfe_DischargeFetOn() == 0, "the pins hold both FETs off");
    require_true(Bq76952_ReadByte(BQ76952_CMD_FET_STATUS, &status) == BQ76952_OK,
                 "registers other than the measurements still answer");
    require_true(step(3.80f, 3.70f, 0.0f, 25.0f, &charge, &discharge, &mask) == 0 && charge == 0 && discharge == 0 &&
                 mask == BMS_DUT_V2_FAULT_ALL_CHANNELS, "valid again: every protection still tripped, FETs off");
}

int main(void)
{
    test_power_on_defaults();
    test_host_start_up_configuration();
    test_measurement_units();
    test_fet_control_follows_table_12_29();
    test_refused_writes();
    test_subcommand_readback();
    test_failed_measurement();
    printf("afe_host_i2c unit test: %d checks passed\n", g_checks);
    return EXIT_SUCCESS;
}
