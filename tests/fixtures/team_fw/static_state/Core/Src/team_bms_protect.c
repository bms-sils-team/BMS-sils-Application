/*
 * Team host-BMS protection module (team copy of the BMS SILS v2 example DUT), variant with internal state:
 * the counters and trip states live in file-scope static variables, and the arrays of the caller are ignored.
 * It defines the optional reset entry bms_dut_reset_v2, so the platform can put it back to its start state.
 */

#include "bms_dut_v2.h"

#include <float.h>
#include <stddef.h>

typedef struct {
    float trip;
    float recovery;
    uint32_t trip_ticks;
    uint32_t recovery_ticks;
} ChannelConfig;

/* 1 = high limit (trip when x >= trip, recover when x <= recovery), 0 = low limit. */
static const int CHANNEL_IS_HIGH[BMS_DUT_V2_CHANNELS] = {1, 0, 1, 0, 1, 0};
/* +1: both thresholds must be >= 0, -1: both <= 0, 0: any sign (temperatures). */
static const int CHANNEL_SIGN[BMS_DUT_V2_CHANNELS] = {1, 1, 1, -1, 0, 0};

static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

static int config_is_valid(const ChannelConfig *c, int high, int sign)
{
    if (!is_finite_float(c->trip) || !is_finite_float(c->recovery)) {
        return 0;
    }
    if (c->trip_ticks == 0U || c->recovery_ticks == 0U) {
        return 0;
    }
    if (high != 0) {
        if (!(c->trip > c->recovery)) {
            return 0;
        }
    } else {
        if (!(c->recovery > c->trip)) {
            return 0;
        }
    }
    if (sign > 0 && (c->trip < 0.0f || c->recovery < 0.0f)) {
        return 0;
    }
    if (sign < 0 && (c->trip > 0.0f || c->recovery > 0.0f)) {
        return 0;
    }
    return 1;
}

static int state_is_valid(uint32_t count, int32_t tripped, const ChannelConfig *c)
{
    if (tripped != 0 && tripped != 1) {
        return 0;
    }
    if (tripped == 0) {
        return count < c->trip_ticks;
    }
    return count < c->recovery_ticks;
}

static void update_channel(float x, const ChannelConfig *c, int high,
                           uint32_t count_in, int32_t tripped_in,
                           uint32_t *count_out, int32_t *tripped_out)
{
    uint32_t count = count_in;
    int32_t tripped = tripped_in;
    int qualifies;

    if (tripped != 0) {
        qualifies = (high != 0) ? (x <= c->recovery) : (x >= c->recovery);
        if (qualifies) {
            ++count;
            if (count >= c->recovery_ticks) {
                count = 0U;
                tripped = 0;
            }
        } else {
            count = 0U;
        }
    } else {
        qualifies = (high != 0) ? (x >= c->trip) : (x <= c->trip);
        if (qualifies) {
            ++count;
            if (count >= c->trip_ticks) {
                count = 0U;
                tripped = 1;
            }
        } else {
            count = 0U;
        }
    }

    *count_out = count;
    *tripped_out = tripped;
}

static void write_fail_safe(uint32_t count_out[BMS_DUT_V2_CHANNELS],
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

static int protect_step(float max_group_voltage_v,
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
    ChannelConfig cfg[BMS_DUT_V2_CHANNELS];
    float x[BMS_DUT_V2_CHANNELS];
    uint32_t mask = 0U;
    uint32_t i;
    int valid;

    if (thresholds == NULL || delays == NULL || count_in == NULL ||
        tripped_in == NULL || count_out == NULL || tripped_out == NULL ||
        charge_enable_out == NULL || discharge_enable_out == NULL ||
        fault_mask_out == NULL) {
        return -1;
    }

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        cfg[i].trip = thresholds[2U * i];
        cfg[i].recovery = thresholds[2U * i + 1U];
        cfg[i].trip_ticks = delays[2U * i];
        cfg[i].recovery_ticks = delays[2U * i + 1U];
    }

    valid = is_finite_float(max_group_voltage_v) &&
            is_finite_float(min_group_voltage_v) &&
            is_finite_float(pack_current_a) &&
            is_finite_float(temperature_c) &&
            max_group_voltage_v >= 0.0f &&
            min_group_voltage_v >= 0.0f &&
            max_group_voltage_v >= min_group_voltage_v &&
            temperature_c >= BMS_DUT_V2_TEMP_MIN_C &&
            temperature_c <= BMS_DUT_V2_TEMP_MAX_C;
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        valid = valid &&
                config_is_valid(&cfg[i], CHANNEL_IS_HIGH[i], CHANNEL_SIGN[i]) &&
                state_is_valid(count_in[i], tripped_in[i], &cfg[i]);
    }
    if (!valid) {
        write_fail_safe(count_out, tripped_out, charge_enable_out,
                        discharge_enable_out, fault_mask_out);
        return -1;
    }

    x[BMS_DUT_V2_COV] = max_group_voltage_v;
    x[BMS_DUT_V2_CUV] = min_group_voltage_v;
    x[BMS_DUT_V2_OCC] = pack_current_a;
    x[BMS_DUT_V2_OCD] = pack_current_a;
    x[BMS_DUT_V2_OT] = temperature_c;
    x[BMS_DUT_V2_UT] = temperature_c;

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        update_channel(x[i], &cfg[i], CHANNEL_IS_HIGH[i], count_in[i],
                       tripped_in[i], &count_out[i], &tripped_out[i]);
        if (tripped_out[i] != 0) {
            mask |= (1UL << i);
        }
    }

    *charge_enable_out =
        (tripped_out[BMS_DUT_V2_COV] == 0 && tripped_out[BMS_DUT_V2_OCC] == 0 &&
         tripped_out[BMS_DUT_V2_OT] == 0 && tripped_out[BMS_DUT_V2_UT] == 0) ? 1 : 0;
    *discharge_enable_out =
        (tripped_out[BMS_DUT_V2_CUV] == 0 && tripped_out[BMS_DUT_V2_OCD] == 0 &&
         tripped_out[BMS_DUT_V2_OT] == 0 && tripped_out[BMS_DUT_V2_UT] == 0) ? 1 : 0;
    *fault_mask_out = mask;
    return 0;
}

/* ---- internal state: this copy keeps the counters and trip states itself (file-scope static variables) ---- */
static uint32_t s_count[BMS_DUT_V2_CHANNELS];
static int32_t s_tripped[BMS_DUT_V2_CHANNELS];

/* Optional reset entry of the platform (dut/interface/bms_dut_v2_reset.h): back to the power-on state. */
void bms_dut_reset_v2(void)
{
    uint32_t i;

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        s_count[i] = 0U;
        s_tripped[i] = 0;
    }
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
    uint32_t count_next[BMS_DUT_V2_CHANNELS];
    int32_t tripped_next[BMS_DUT_V2_CHANNELS];
    uint32_t i;
    int status;

    /* The state of the caller is ignored: this firmware trusts its own variables. */
    (void)count_in;
    (void)tripped_in;
    if (thresholds == NULL || delays == NULL || count_out == NULL || tripped_out == NULL ||
        charge_enable_out == NULL || discharge_enable_out == NULL || fault_mask_out == NULL) {
        return -1;
    }

    status = protect_step(max_group_voltage_v, min_group_voltage_v, pack_current_a, temperature_c,
                          thresholds, delays, s_count, s_tripped, count_next, tripped_next,
                          charge_enable_out, discharge_enable_out, fault_mask_out);
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        s_count[i] = count_next[i];
        s_tripped[i] = tripped_next[i];
        count_out[i] = count_next[i];
        tripped_out[i] = tripped_next[i];
    }
    return status;
}
