/*
 * Adapter: presents the v1 example DUT (dut/Core, bms_protection_caller_step)
 * through the v2 interface (bms_dut_step_v2) so the same harness drives both.
 *
 * The v1 DUT has no temperature input and no OT/UT channels:
 *   - the adapter enforces the v2 input contract for the temperature it cannot
 *     forward (non-finite / out-of-range temperature -> fail-safe tick);
 *   - OT/UT are reported as never tripped on valid ticks. OT/UT requirements
 *     therefore FAIL (missed trip) against this DUT, which is the honest verdict;
 *   - on a v1 fail-safe tick the v2 representation is produced (every channel
 *     tripped, OT/UT mask bits set) so REQ-FS-INPUT-01 keeps its single meaning.
 * No protection logic is added here.
 */

#include "bms_dut_v2.h"
#include "bms_protection.h"

#include <float.h>
#include <stddef.h>

#define V1_CHANNELS 4U

static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

static void v2_fail_safe(uint32_t count_out[BMS_DUT_V2_CHANNELS],
                         int32_t tripped_out[BMS_DUT_V2_CHANNELS],
                         int32_t *charge_enable_out,
                         int32_t *discharge_enable_out,
                         uint32_t *fault_mask_out)
{
    uint32_t i;

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        count_out[i] = 0U;
        tripped_out[i] = 1;
    }
    *charge_enable_out = 0;
    *discharge_enable_out = 0;
    *fault_mask_out = BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID;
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
    uint32_t count_in4[V1_CHANNELS];
    int32_t tripped_in4[V1_CHANNELS];
    uint32_t count_out4[V1_CHANNELS];
    int32_t tripped_out4[V1_CHANNELS];
    uint32_t i;
    int status;

    if (thresholds == NULL || delays == NULL || count_in == NULL ||
        tripped_in == NULL || count_out == NULL || tripped_out == NULL ||
        charge_enable_out == NULL || discharge_enable_out == NULL ||
        fault_mask_out == NULL) {
        return -1;
    }

    if (!is_finite_float(temperature_c) ||
        temperature_c < BMS_DUT_V2_TEMP_MIN_C ||
        temperature_c > BMS_DUT_V2_TEMP_MAX_C) {
        v2_fail_safe(count_out, tripped_out, charge_enable_out,
                     discharge_enable_out, fault_mask_out);
        return -1;
    }

    for (i = 0U; i < V1_CHANNELS; ++i) {
        count_in4[i] = count_in[i];
        tripped_in4[i] = tripped_in[i];
    }
    /* The first 8 threshold/delay slots are exactly the v1 layout. */
    status = bms_protection_caller_step(max_group_voltage_v, min_group_voltage_v,
                                        pack_current_a, thresholds, delays,
                                        count_in4, tripped_in4, count_out4,
                                        tripped_out4, charge_enable_out,
                                        discharge_enable_out, fault_mask_out);
    for (i = 0U; i < V1_CHANNELS; ++i) {
        count_out[i] = count_out4[i];
        tripped_out[i] = tripped_out4[i];
    }
    count_out[BMS_DUT_V2_OT] = 0U;
    count_out[BMS_DUT_V2_UT] = 0U;
    if (status != 0) {
        /* v1 fail-safe tick -> v2 fail-safe representation. */
        tripped_out[BMS_DUT_V2_OT] = 1;
        tripped_out[BMS_DUT_V2_UT] = 1;
        *fault_mask_out |= BMS_DUT_V2_FAULT_OT | BMS_DUT_V2_FAULT_UT;
    } else {
        tripped_out[BMS_DUT_V2_OT] = 0;
        tripped_out[BMS_DUT_V2_UT] = 0;
    }
    return status;
}
