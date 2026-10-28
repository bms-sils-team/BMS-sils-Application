#include "bms_protection.h"

#include <float.h>
#include <stddef.h>

static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

static int state_is_valid(const BmsProtectionChannelState *state,
                          const BmsProtectionChannelConfig *config)
{
    if (state->tripped != 0 && state->tripped != 1) {
        return 0;
    }

    if (state->tripped == 0) {
        return state->count < config->trip_delay_ticks;
    }

    return state->count < config->recovery_delay_ticks;
}

static int high_limit_config_is_valid(
    const BmsProtectionChannelConfig *config)
{
    return is_finite_float(config->trip_threshold) &&
           is_finite_float(config->recovery_threshold) &&
           config->recovery_threshold >= 0.0f &&
           config->trip_threshold > config->recovery_threshold &&
           config->trip_delay_ticks > 0U &&
           config->recovery_delay_ticks > 0U;
}

static int low_limit_config_is_valid(
    const BmsProtectionChannelConfig *config)
{
    return is_finite_float(config->trip_threshold) &&
           is_finite_float(config->recovery_threshold) &&
           config->trip_threshold >= 0.0f &&
           config->recovery_threshold > config->trip_threshold &&
           config->trip_delay_ticks > 0U &&
           config->recovery_delay_ticks > 0U;
}

/*
 * OCD thresholds are signed discharge currents (negative = discharge), for
 * example trip = -40 A and recovery = -5 A.
 */
static int discharge_current_config_is_valid(
    const BmsProtectionChannelConfig *config)
{
    return is_finite_float(config->trip_threshold) &&
           is_finite_float(config->recovery_threshold) &&
           config->recovery_threshold <= 0.0f &&
           config->trip_threshold < config->recovery_threshold &&
           config->trip_delay_ticks > 0U &&
           config->recovery_delay_ticks > 0U;
}

static void update_high_limit(float measurement,
                              const BmsProtectionChannelConfig *config,
                              const BmsProtectionChannelState *state_in,
                              BmsProtectionChannelState *state_out)
{
    uint32_t count = state_in->count;
    int32_t tripped = state_in->tripped;

    if (tripped != 0) {
        if (measurement <= config->recovery_threshold) {
            ++count;
            if (count >= config->recovery_delay_ticks) {
                count = 0U;
                tripped = 0;
            }
        } else {
            count = 0U;
        }
    } else if (measurement >= config->trip_threshold) {
        ++count;
        if (count >= config->trip_delay_ticks) {
            count = 0U;
            tripped = 1;
        }
    } else {
        count = 0U;
    }

    state_out->count = count;
    state_out->tripped = tripped;
}

static void update_low_limit(float measurement,
                             const BmsProtectionChannelConfig *config,
                             const BmsProtectionChannelState *state_in,
                             BmsProtectionChannelState *state_out)
{
    uint32_t count = state_in->count;
    int32_t tripped = state_in->tripped;

    if (tripped != 0) {
        if (measurement >= config->recovery_threshold) {
            ++count;
            if (count >= config->recovery_delay_ticks) {
                count = 0U;
                tripped = 0;
            }
        } else {
            count = 0U;
        }
    } else if (measurement <= config->trip_threshold) {
        ++count;
        if (count >= config->trip_delay_ticks) {
            count = 0U;
            tripped = 1;
        }
    } else {
        count = 0U;
    }

    state_out->count = count;
    state_out->tripped = tripped;
}

static void write_fail_safe(BmsProtectionState *state_out,
                            BmsProtectionOutputs *outputs)
{
    bms_protection_reset(state_out);
    state_out->cov.tripped = 1;
    state_out->cuv.tripped = 1;
    state_out->occ.tripped = 1;
    state_out->ocd.tripped = 1;

    outputs->cov_trip = 1;
    outputs->cuv_trip = 1;
    outputs->occ_trip = 1;
    outputs->ocd_trip = 1;
    outputs->charge_enable = 0;
    outputs->discharge_enable = 0;
    outputs->fault_mask = BMS_FAULT_COV | BMS_FAULT_CUV |
                          BMS_FAULT_OCC | BMS_FAULT_OCD |
                          BMS_FAULT_INVALID;
}

void bms_protection_reset(BmsProtectionState *state)
{
    if (state == NULL) {
        return;
    }

    state->cov.count = 0U;
    state->cov.tripped = 0;
    state->cuv.count = 0U;
    state->cuv.tripped = 0;
    state->occ.count = 0U;
    state->occ.tripped = 0;
    state->ocd.count = 0U;
    state->ocd.tripped = 0;
}

int bms_protection_step(const BmsProtectionInputs *inputs,
                        const BmsProtectionConfig *config,
                        const BmsProtectionState *state_in,
                        BmsProtectionState *state_out,
                        BmsProtectionOutputs *outputs)
{
    uint32_t mask = 0U;

    if (state_out == NULL || outputs == NULL) {
        return -1;
    }

    if (inputs == NULL || config == NULL || state_in == NULL ||
        !is_finite_float(inputs->max_group_voltage_v) ||
        !is_finite_float(inputs->min_group_voltage_v) ||
        !is_finite_float(inputs->pack_current_a) ||
        inputs->max_group_voltage_v < 0.0f ||
        inputs->min_group_voltage_v < 0.0f ||
        inputs->max_group_voltage_v < inputs->min_group_voltage_v ||
        !high_limit_config_is_valid(&config->cov) ||
        !low_limit_config_is_valid(&config->cuv) ||
        !high_limit_config_is_valid(&config->occ) ||
        !discharge_current_config_is_valid(&config->ocd) ||
        !state_is_valid(&state_in->cov, &config->cov) ||
        !state_is_valid(&state_in->cuv, &config->cuv) ||
        !state_is_valid(&state_in->occ, &config->occ) ||
        !state_is_valid(&state_in->ocd, &config->ocd)) {
        write_fail_safe(state_out, outputs);
        return -1;
    }

    update_high_limit(inputs->max_group_voltage_v, &config->cov,
                      &state_in->cov, &state_out->cov);
    update_low_limit(inputs->min_group_voltage_v, &config->cuv,
                     &state_in->cuv, &state_out->cuv);
    update_high_limit(inputs->pack_current_a, &config->occ,
                      &state_in->occ, &state_out->occ);
    /* OCD Trips at or below its negative threshold. */
    update_low_limit(inputs->pack_current_a, &config->ocd,
                     &state_in->ocd, &state_out->ocd);

    outputs->cov_trip = state_out->cov.tripped;
    outputs->cuv_trip = state_out->cuv.tripped;
    outputs->occ_trip = state_out->occ.tripped;
    outputs->ocd_trip = state_out->ocd.tripped;

    if (outputs->cov_trip != 0) {
        mask |= BMS_FAULT_COV;
    }
    if (outputs->cuv_trip != 0) {
        mask |= BMS_FAULT_CUV;
    }
    if (outputs->occ_trip != 0) {
        mask |= BMS_FAULT_OCC;
    }
    if (outputs->ocd_trip != 0) {
        mask |= BMS_FAULT_OCD;
    }

    outputs->charge_enable =
        (outputs->cov_trip == 0 && outputs->occ_trip == 0) ? 1 : 0;
    outputs->discharge_enable =
        (outputs->cuv_trip == 0 && outputs->ocd_trip == 0) ? 1 : 0;
    outputs->fault_mask = mask;
    return 0;
}

int bms_protection_caller_step(float max_group_voltage_v,
                               float min_group_voltage_v,
                               float pack_current_a,
                               const float thresholds[8],
                               const uint32_t delays[8],
                               const uint32_t count_in[4],
                               const int32_t tripped_in[4],
                               uint32_t count_out[4],
                               int32_t tripped_out[4],
                               int32_t *charge_enable_out,
                               int32_t *discharge_enable_out,
                               uint32_t *fault_mask_out)
{
    BmsProtectionInputs inputs;
    BmsProtectionConfig config;
    BmsProtectionState state_in;
    BmsProtectionState state_out;
    BmsProtectionOutputs outputs;
    int status;

    if (thresholds == NULL || delays == NULL || count_in == NULL ||
        tripped_in == NULL || count_out == NULL || tripped_out == NULL ||
        charge_enable_out == NULL || discharge_enable_out == NULL ||
        fault_mask_out == NULL) {
        return -1;
    }

    inputs.max_group_voltage_v = max_group_voltage_v;
    inputs.min_group_voltage_v = min_group_voltage_v;
    inputs.pack_current_a = pack_current_a;

    config.cov.trip_threshold = thresholds[0];
    config.cov.recovery_threshold = thresholds[1];
    config.cuv.trip_threshold = thresholds[2];
    config.cuv.recovery_threshold = thresholds[3];
    config.occ.trip_threshold = thresholds[4];
    config.occ.recovery_threshold = thresholds[5];
    config.ocd.trip_threshold = thresholds[6];
    config.ocd.recovery_threshold = thresholds[7];

    config.cov.trip_delay_ticks = delays[0];
    config.cov.recovery_delay_ticks = delays[1];
    config.cuv.trip_delay_ticks = delays[2];
    config.cuv.recovery_delay_ticks = delays[3];
    config.occ.trip_delay_ticks = delays[4];
    config.occ.recovery_delay_ticks = delays[5];
    config.ocd.trip_delay_ticks = delays[6];
    config.ocd.recovery_delay_ticks = delays[7];

    state_in.cov.count = count_in[0];
    state_in.cuv.count = count_in[1];
    state_in.occ.count = count_in[2];
    state_in.ocd.count = count_in[3];
    state_in.cov.tripped = tripped_in[0];
    state_in.cuv.tripped = tripped_in[1];
    state_in.occ.tripped = tripped_in[2];
    state_in.ocd.tripped = tripped_in[3];

    status = bms_protection_step(&inputs, &config, &state_in, &state_out,
                                 &outputs);

    count_out[0] = state_out.cov.count;
    count_out[1] = state_out.cuv.count;
    count_out[2] = state_out.occ.count;
    count_out[3] = state_out.ocd.count;
    tripped_out[0] = state_out.cov.tripped;
    tripped_out[1] = state_out.cuv.tripped;
    tripped_out[2] = state_out.occ.tripped;
    tripped_out[3] = state_out.ocd.tripped;
    *charge_enable_out = outputs.charge_enable;
    *discharge_enable_out = outputs.discharge_enable;
    *fault_mask_out = outputs.fault_mask;

    return status;
}
