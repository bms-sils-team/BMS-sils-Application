/*
 * Example for the platform part "virtual_afe": the made-up host firmware (see example_fw.h). This file is the
 * one with protection logic: it compares the cell voltages it read with its limits and decides the FETs.
 */

#include "example_fw.h"

#define XM4_ADDRESS         0x2AU
#define XM4_STATUS          0x00U
#define XM4_FET_CTRL        0x01U
#define XM4_CELL1_HI        0x10U
#define XM4_CURRENT_HI      0x20U

#define STATUS_DATA_READY   0x01U
#define FET_CHG_ON          0x01U
#define FET_DSG_ON          0x02U

#define CELL_V_PER_COUNT    0.0004f
#define CURRENT_A_PER_COUNT 0.01f

static FwLimits s_limits;
static FwState s_state;
static uint8_t s_fets;              /* FET_CTRL as it was written last */
static uint32_t s_idle_polls;

static void write_fets(uint8_t fets)
{
    uint8_t value = fets;

    if (Board_I2cWrite(XM4_ADDRESS, XM4_FET_CTRL, &value, 1U) == 0) {
        s_fets = fets;
    }
}

static void give_up(void)
{
    s_state.no_data = 1;
    write_fets(0U);
}

/* One protection: it trips when its trip condition holds for the trip count of conversions in a row and
   recovers when its recovery condition holds for the recovery count in a row. */
static void decide(const FwLimit *limit, int trip_holds, int recovery_holds, uint32_t *count, int *tripped)
{
    int qualifies = (*tripped == 0) ? trip_holds : recovery_holds;
    uint32_t needed = (*tripped == 0) ? limit->trip_conversions : limit->recovery_conversions;

    if (qualifies == 0) {
        *count = 0U;
        return;
    }
    *count += 1U;
    if (*count >= needed) {
        *tripped = (*tripped == 0) ? 1 : 0;
        *count = 0U;
    }
}

void Fw_Init(void)
{
    uint32_t i;

    for (i = 0U; i < FW_CELLS; ++i) {
        s_state.cell_v[i] = 0.0f;
    }
    s_state.current_a = 0.0f;
    s_state.over_voltage_count = 0U;
    s_state.under_voltage_count = 0U;
    s_state.over_voltage_tripped = 0;
    s_state.under_voltage_tripped = 0;
    s_state.no_data = 0;
    s_idle_polls = 0U;
    s_fets = 0U;
    write_fets((uint8_t)(FET_CHG_ON | FET_DSG_ON));
}

void Fw_SetLimits(const FwLimits *limits)
{
    s_limits = *limits;
}

void Fw_Poll(void)
{
    uint8_t status = 0U;
    uint8_t raw[2] = {0U, 0U};
    uint8_t fets = 0U;
    float highest;
    float lowest;
    uint32_t i;

    if (Board_AlertPin() == 0) {
        s_idle_polls += 1U;
        if (s_idle_polls >= FW_MAX_IDLE_POLLS) {
            give_up();
        }
        return;
    }
    if (Board_I2cRead(XM4_ADDRESS, XM4_STATUS, &status, 1U) != 0) {
        give_up();
        return;
    }
    if ((status & STATUS_DATA_READY) == 0U) {
        return;
    }
    for (i = 0U; i < FW_CELLS; ++i) {
        if (Board_I2cRead(XM4_ADDRESS, (uint8_t)(XM4_CELL1_HI + 2U * i), raw, 2U) != 0) {
            give_up();
            return;
        }
        s_state.cell_v[i] = (float)(((uint32_t)(raw[0] & 0x3FU) << 8) | (uint32_t)raw[1]) * CELL_V_PER_COUNT;
    }
    if (Board_I2cRead(XM4_ADDRESS, XM4_CURRENT_HI, raw, 2U) != 0) {
        give_up();
        return;
    }
    s_state.current_a = (float)(int16_t)(uint16_t)(((uint16_t)raw[0] << 8) | (uint16_t)raw[1]) * CURRENT_A_PER_COUNT;
    s_state.no_data = 0;
    s_idle_polls = 0U;

    highest = s_state.cell_v[0];
    lowest = s_state.cell_v[0];
    for (i = 1U; i < FW_CELLS; ++i) {
        if (s_state.cell_v[i] > highest) {
            highest = s_state.cell_v[i];
        }
        if (s_state.cell_v[i] < lowest) {
            lowest = s_state.cell_v[i];
        }
    }
    decide(&s_limits.over_voltage, highest >= s_limits.over_voltage.trip_v, highest <= s_limits.over_voltage.recovery_v,
           &s_state.over_voltage_count, &s_state.over_voltage_tripped);
    decide(&s_limits.under_voltage, lowest <= s_limits.under_voltage.trip_v, lowest >= s_limits.under_voltage.recovery_v,
           &s_state.under_voltage_count, &s_state.under_voltage_tripped);

    if (s_state.over_voltage_tripped == 0) {
        fets |= FET_CHG_ON;
    }
    if (s_state.under_voltage_tripped == 0) {
        fets |= FET_DSG_ON;
    }
    if (fets != s_fets) {
        write_fets(fets);
    }
    status = STATUS_DATA_READY;                 /* a 1 written to the bit clears it */
    (void)Board_I2cWrite(XM4_ADDRESS, XM4_STATUS, &status, 1U);
}

const FwState *Fw_GetState(void)
{
    return &s_state;
}
