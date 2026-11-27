/*
 * Example for the platform part "virtual_afe" (dut/parts/virtual_afe): what an adapter adds around host
 * firmware that reads an analog front end. Three things are in this file:
 *
 *   1. the register front of the IC, on top of the part. The IC of this example is invented (a four-cell
 *      monitor called XM4 here, 7-bit I2C address 0x2A); a real adapter takes every number below from the
 *      document of its IC:
 *        0x00 STATUS    bit 0 DATA_READY: a new conversion is there; a 1 written to the bit clears it.
 *                       bit 1 OV_ALERT, bit 2 UV_ALERT: comparators of the IC itself. The part models no
 *                       protection of an IC, so both read 0, always.
 *        0x01 FET_CTRL  bit 0 CHG_ON, bit 1 DSG_ON: the host switches the FETs with them.
 *        0x02 CONFIG    kept as the host wrote it; no effect.
 *        0x10 ... 0x17  CELL1 ... CELL4, two bytes each, high byte first: 14 bits, 0.4 mV per count.
 *        0x20, 0x21     CURRENT, signed 16 bits, high byte first: 10 mA per count, charging positive.
 *      A read moves on to the next address with every byte. A register the IC does not have is not
 *      acknowledged, and neither is a measurement register while the part has no valid measurement.
 *   2. the board functions the firmware calls (its I2C driver and its alert input), which reach the front;
 *   3. the entries of the platform contract: one call of bms_dut_step_v2 is one control period.
 *
 * This file holds no protection logic. The front translates values and bits, the entry moves them: the
 * thresholds and delays of the call go to the limits of the firmware, the measurement goes to the part, the
 * firmware runs one poll, and the outputs are what the firmware decided (its counts and trip states) and what
 * it wrote to the IC (the FET pins of the part).
 *
 * What this firmware does not have is not added: it has no over-current and no temperature protection, so
 * these four channels report count 0 and tripped 0. It notices a missing conversion after FW_MAX_IDLE_POLLS
 * polls and not on the tick of an invalid input, where the contract asks for the fail-safe outputs; the entry
 * reports the fail-safe outputs from the poll on which the firmware gave up.
 */

#include "bms_dut_v2.h"
#include "bms_dut_v2_reset.h"

#include <stddef.h>

#include "example_fw.h"
#include "virtual_afe_core.h"

#define CONTROL_PERIOD_MS   100U    /* one call of bms_dut_step_v2 */

#define XM4_ADDRESS         0x2AU
#define XM4_CONVERSION_MS   100U    /* the IC converts every 100 ms */
#define XM4_STATUS          0x00U
#define XM4_FET_CTRL        0x01U
#define XM4_CONFIG          0x02U
#define XM4_CELL1_HI        0x10U
#define XM4_CURRENT_HI      0x20U
#define XM4_CURRENT_LO      0x21U

#define ACK     0
#define NACK    1

static uint8_t s_config;            /* CONFIG as the host wrote it */
static int s_powered;

/* ---------------------------------------------------------------- 1. the register front of the IC */

/* A cell voltage as the 14-bit count of the IC: 0.4 mV per count, rounded, limited to the register. */
static uint16_t cell_counts(uint32_t cell)
{
    double counts = (double)VAfeCore_CellVoltageV(cell) / 0.0004 + 0.5;

    if (counts > 16383.0) {
        counts = 16383.0;
    }
    return (uint16_t)counts;
}

/* The current as the signed 16-bit count of the IC: 10 mA per count, rounded, limited to the register. */
static uint16_t current_counts(void)
{
    double counts = (double)VAfeCore_CurrentA() / 0.01;

    counts += (counts >= 0.0) ? 0.5 : -0.5;
    if (counts > 32767.0) {
        counts = 32767.0;
    }
    if (counts < -32768.0) {
        counts = -32768.0;
    }
    return (uint16_t)(int16_t)counts;
}

static int front_read(uint8_t reg, uint8_t *value)
{
    uint16_t word;

    if (reg == XM4_STATUS) {
        *value = (uint8_t)((VAfeCore_NewMeasurement() != 0) ? 0x01U : 0x00U);
        return ACK;
    }
    if (reg == XM4_FET_CTRL) {
        *value = (uint8_t)(((VAfeCore_ChargeFetOn() != 0) ? 0x01U : 0x00U) |
                           ((VAfeCore_DischargeFetOn() != 0) ? 0x02U : 0x00U));
        return ACK;
    }
    if (reg == XM4_CONFIG) {
        *value = s_config;
        return ACK;
    }
    if (VAfeCore_MeasurementValid() == 0) {
        return NACK;                /* no measurement the registers could hold */
    }
    if (reg >= XM4_CELL1_HI && reg < (uint8_t)(XM4_CELL1_HI + 2U * FW_CELLS)) {
        word = cell_counts(1U + (uint32_t)(reg - XM4_CELL1_HI) / 2U);
        *value = (uint8_t)((((uint32_t)(reg - XM4_CELL1_HI) % 2U) == 0U) ? (word >> 8) : (word & 0xFFU));
        return ACK;
    }
    if (reg == XM4_CURRENT_HI || reg == XM4_CURRENT_LO) {
        word = current_counts();
        *value = (uint8_t)((reg == XM4_CURRENT_HI) ? (word >> 8) : (word & 0xFFU));
        return ACK;
    }
    return NACK;
}

static int front_write(uint8_t reg, uint8_t value)
{
    if (reg == XM4_STATUS) {
        if ((value & 0x01U) != 0U) {
            VAfeCore_ClearNewMeasurement();
        }
        return ACK;
    }
    if (reg == XM4_FET_CTRL) {
        VAfeCore_SetChargeFet((value & 0x01U) != 0U);
        VAfeCore_SetDischargeFet((value & 0x02U) != 0U);
        return ACK;
    }
    if (reg == XM4_CONFIG) {
        s_config = value;
        return ACK;
    }
    return NACK;
}

/* ---------------------------------------------------------------- 2. the board under the firmware */

int Board_I2cRead(uint8_t address, uint8_t reg, uint8_t *data, uint8_t length)
{
    uint8_t i;

    if (address != XM4_ADDRESS || data == NULL) {
        return NACK;
    }
    for (i = 0U; i < length; ++i) {
        if (front_read((uint8_t)(reg + i), &data[i]) != ACK) {
            return NACK;
        }
    }
    return ACK;
}

int Board_I2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, uint8_t length)
{
    uint8_t i;

    if (address != XM4_ADDRESS || data == NULL) {
        return NACK;
    }
    for (i = 0U; i < length; ++i) {
        if (front_write((uint8_t)(reg + i), data[i]) != ACK) {
            return NACK;
        }
    }
    return ACK;
}

int Board_AlertPin(void)
{
    return VAfeCore_AlertPin();
}

/* ---------------------------------------------------------------- 3. the entries of the contract */

static void power_on(void)
{
    VAfeCore_SetSeriesCells(FW_CELLS);
    VAfeCore_SetMeasurementPeriod(XM4_CONVERSION_MS);
    VAfeCore_PowerOn();
    s_config = 0U;
    Fw_Init();
    s_powered = 1;
}

void bms_dut_reset_v2(void)
{
    power_on();
}

int bms_dut_step_v2(float max_group_voltage_v,
                    float min_group_voltage_v,
                    float pack_current_a,
                    float temperature_c,
                    const float thresholds[BMS_DUT_V2_THRESHOLDS],
                    const uint32_t delays[BMS_DUT_V2_THRESHOLDS],
                    const uint32_t count_in[BMS_DUT_V2_CHANNELS],
                    const int32_t tripped_in[BMS_DUT_V2_CHANNELS],
                    uint32_t count_out[BMS_DUT_V2_CHANNELS],
                    int32_t tripped_out[BMS_DUT_V2_CHANNELS],
                    int32_t *charge_enable_out,
                    int32_t *discharge_enable_out,
                    uint32_t *fault_mask_out)
{
    FwLimits limits;
    const FwState *fw;
    uint32_t mask = 0UL;
    uint32_t i;

    if (thresholds == NULL || delays == NULL || count_in == NULL ||
        tripped_in == NULL || count_out == NULL || tripped_out == NULL ||
        charge_enable_out == NULL || discharge_enable_out == NULL ||
        fault_mask_out == NULL) {
        return -1;
    }

    if (s_powered == 0) {
        power_on();
    }

    /* the firmware keeps its own protection state, so count_in and tripped_in are not used */
    limits.over_voltage.trip_v = thresholds[2U * BMS_DUT_V2_COV];
    limits.over_voltage.recovery_v = thresholds[2U * BMS_DUT_V2_COV + 1U];
    limits.over_voltage.trip_conversions = delays[2U * BMS_DUT_V2_COV];
    limits.over_voltage.recovery_conversions = delays[2U * BMS_DUT_V2_COV + 1U];
    limits.under_voltage.trip_v = thresholds[2U * BMS_DUT_V2_CUV];
    limits.under_voltage.recovery_v = thresholds[2U * BMS_DUT_V2_CUV + 1U];
    limits.under_voltage.trip_conversions = delays[2U * BMS_DUT_V2_CUV];
    limits.under_voltage.recovery_conversions = delays[2U * BMS_DUT_V2_CUV + 1U];
    Fw_SetLimits(&limits);

    VAfeCore_Measure(max_group_voltage_v, min_group_voltage_v, pack_current_a, temperature_c, CONTROL_PERIOD_MS);
    Fw_Poll();
    fw = Fw_GetState();

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        count_out[i] = 0U;              /* a channel this firmware has no protection for */
        tripped_out[i] = 0;
    }
    count_out[BMS_DUT_V2_COV] = fw->over_voltage_count;
    tripped_out[BMS_DUT_V2_COV] = fw->over_voltage_tripped;
    count_out[BMS_DUT_V2_CUV] = fw->under_voltage_count;
    tripped_out[BMS_DUT_V2_CUV] = fw->under_voltage_tripped;
    *charge_enable_out = VAfeCore_ChargeFetOn();
    *discharge_enable_out = VAfeCore_DischargeFetOn();

    if (fw->no_data != 0) {
        /* the firmware gave up and asked for both FETs off: the fail-safe outputs of the contract */
        for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
            count_out[i] = 0U;
            tripped_out[i] = 1;
        }
        *fault_mask_out = BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID;
        return -1;
    }
    if (fw->over_voltage_tripped != 0) {
        mask |= BMS_DUT_V2_FAULT_COV;
    }
    if (fw->under_voltage_tripped != 0) {
        mask |= BMS_DUT_V2_FAULT_CUV;
    }
    *fault_mask_out = mask;
    return 0;
}
