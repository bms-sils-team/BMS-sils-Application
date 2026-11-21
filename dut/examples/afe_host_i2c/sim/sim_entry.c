/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), simulation part: the entries of the
 * platform contract.
 *
 * One call of bms_dut_step_v2 (dut/interface/bms_dut_v2.h) is one control period of the board:
 *
 *   1. the protection settings of the call are written into the settings of the host (on a board they
 *      come from its data flash);
 *   2. the simulated time moves on by one period;
 *   3. the virtual BQ76952 measures the values of the virtual pack;
 *   4. the host firmware runs one poll: it reads the monitor over the simulated I2C bus, decides its
 *      protections and switches the FETs through the monitor;
 *   5. the outputs of the contract are taken from the board:
 *        FET permissions  = the FET drivers of the monitor,
 *        count / tripped  = the protection counts and states of the host,
 *        fault mask       = the protections the host has tripped.
 *
 * The host keeps its own protection state, so count_in and tripped_in are not used. When the host has no
 * valid measurement or no usable settings, the call writes the fail-safe fault mask of the contract and
 * returns -1; the host then counts every protection as tripped and the FETs are off.
 *
 * bms_dut_reset_v2 (dut/interface/bms_dut_v2_reset.h) is a power-on reset of the whole board. Without it
 * the board powers on once, on the first tick, and keeps its state from run to run.
 *
 * This file holds no protection logic: it compares no measured value with a threshold.
 */

#include "bms_dut_v2.h"
#include "bms_dut_v2_reset.h"

#include <stddef.h>

#include "host_app.h"
#include "sim_board.h"
#include "virtual_afe.h"

#if (HOST_CHANNELS != BMS_DUT_V2_CHANNELS) || (HOST_COV != BMS_DUT_V2_COV) || (HOST_CUV != BMS_DUT_V2_CUV) || \
    (HOST_OCC != BMS_DUT_V2_OCC) || (HOST_OCD != BMS_DUT_V2_OCD) || (HOST_OT != BMS_DUT_V2_OT) ||           \
    (HOST_UT != BMS_DUT_V2_UT)
#error "host protections and contract channels must have the same order"
#endif

#if HOST_SERIES_CELLS != VAFE_SERIES_CELLS
#error "the host and the virtual monitor must see the same number of series cells"
#endif

static int s_powered;

static void power_on(void)
{
    VAfe_PowerOn();
    SimBoard_PowerOn();
    Host_Init();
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
    HostSettings settings;
    const HostStatus *host;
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

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        settings.limit[i].trip = thresholds[2U * i];
        settings.limit[i].recovery = thresholds[2U * i + 1U];
        settings.limit[i].trip_polls = delays[2U * i];
        settings.limit[i].recovery_polls = delays[2U * i + 1U];
    }
    Host_SetSettings(&settings);

    SimBoard_AdvanceTime(HOST_POLL_PERIOD_MS);
    VAfe_Measure(max_group_voltage_v, min_group_voltage_v, pack_current_a, temperature_c);
    Host_Poll();
    host = Host_GetStatus();

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        count_out[i] = host->count[i];
        tripped_out[i] = host->tripped[i];
    }
    *charge_enable_out = VAfe_ChargeFetOn();
    *discharge_enable_out = VAfe_DischargeFetOn();

    if ((host->flags & (HOST_FLAG_NO_AFE_DATA | HOST_FLAG_SETTINGS_INVALID)) != 0UL) {
        *fault_mask_out = BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID;
        return -1;
    }
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        if (host->tripped[i] != 0) {
            mask |= (1UL << i);         /* bit i of the fault mask is channel i (bms_dut_v2.h) */
        }
    }
    *fault_mask_out = mask;
    return 0;
}
