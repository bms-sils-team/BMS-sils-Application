#include "bms_protection.h"

#include <stdio.h>
#include <stdlib.h>

static void require_true(int condition, const char *message)
{
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(EXIT_FAILURE);
    }
}

static BmsProtectionConfig test_config(void)
{
    BmsProtectionConfig config;

    config.cov.trip_threshold = 4.20f;
    config.cov.recovery_threshold = 4.10f;
    config.cov.trip_delay_ticks = 50U;
    config.cov.recovery_delay_ticks = 20U;
    config.cuv.trip_threshold = 3.00f;
    config.cuv.recovery_threshold = 3.20f;
    config.cuv.trip_delay_ticks = 50U;
    config.cuv.recovery_delay_ticks = 20U;
    config.occ.trip_threshold = 40.0f;
    config.occ.recovery_threshold = 5.0f;
    config.occ.trip_delay_ticks = 20U;
    config.occ.recovery_delay_ticks = 10U;
    config.ocd.trip_threshold = -40.0f;
    config.ocd.recovery_threshold = -5.0f;
    config.ocd.trip_delay_ticks = 20U;
    config.ocd.recovery_delay_ticks = 10U;
    return config;
}

static int step(const BmsProtectionConfig *config,
                BmsProtectionState *state,
                BmsProtectionOutputs *outputs,
                float voltage_v,
                float current_a)
{
    BmsProtectionInputs inputs;
    BmsProtectionState next_state;
    int status;

    inputs.max_group_voltage_v = voltage_v;
    inputs.min_group_voltage_v = voltage_v;
    inputs.pack_current_a = current_a;
    status = bms_protection_step(&inputs, config, state, &next_state,
                                 outputs);
    *state = next_state;
    return status;
}

int main(void)
{
    BmsProtectionConfig config = test_config();
    BmsProtectionState state;
    BmsProtectionState next_state;
    BmsProtectionOutputs outputs;
    BmsProtectionInputs inputs;
    uint32_t tick;
    float thresholds[8] = {4.20f, 4.10f, 3.00f, 3.20f,
                           40.0f, 5.0f, -40.0f, -5.0f};
    uint32_t delays[8] = {50U, 20U, 50U, 20U, 20U, 10U, 20U, 10U};
    uint32_t count_in[4] = {0U, 0U, 0U, 0U};
    uint32_t count_out[4] = {0U, 0U, 0U, 0U};
    int32_t tripped_in[4] = {0, 0, 0, 0};
    int32_t tripped_out[4] = {0, 0, 0, 0};
    int32_t charge_enable = 0;
    int32_t discharge_enable = 0;
    uint32_t fault_mask = 0U;

    bms_protection_reset(&state);
    require_true(step(&config, &state, &outputs, 3.70f, 0.0f) == 0,
                 "normal input accepted");
    require_true(outputs.fault_mask == 0U && outputs.charge_enable == 1 &&
                     outputs.discharge_enable == 1,
                 "normal input keeps both FET permissions enabled");

    bms_protection_reset(&state);
    for (tick = 0U; tick < 49U; ++tick) {
        require_true(step(&config, &state, &outputs, 4.21f, 0.0f) == 0,
                     "COV qualification input accepted");
        require_true(outputs.cov_trip == 0,
                     "COV must not trip before tick 50");
    }
    require_true(step(&config, &state, &outputs, 4.21f, 0.0f) == 0,
                 "final COV qualification input accepted");
    require_true(outputs.cov_trip == 1 && outputs.charge_enable == 0 &&
                     outputs.discharge_enable == 1 &&
                     outputs.fault_mask == BMS_FAULT_COV,
                 "COV trips charge only on tick 50");
    for (tick = 0U; tick < 20U; ++tick) {
        require_true(step(&config, &state, &outputs, 4.10f, 0.0f) == 0,
                     "COV recovery input accepted");
    }
    require_true(outputs.cov_trip == 0 && outputs.charge_enable == 1,
                 "COV recovers after its recovery delay");

    bms_protection_reset(&state);
    for (tick = 0U; tick < 50U; ++tick) {
        require_true(step(&config, &state, &outputs, 2.95f, 0.0f) == 0,
                     "CUV qualification input accepted");
    }
    require_true(outputs.cuv_trip == 1 && outputs.discharge_enable == 0 &&
                     outputs.charge_enable == 1 &&
                     outputs.fault_mask == BMS_FAULT_CUV,
                 "CUV trips discharge only on tick 50");
    for (tick = 0U; tick < 20U; ++tick) {
        require_true(step(&config, &state, &outputs, 3.20f, 0.0f) == 0,
                     "CUV recovery input accepted");
    }
    require_true(outputs.cuv_trip == 0 && outputs.discharge_enable == 1,
                 "CUV recovers after its recovery delay");

    bms_protection_reset(&state);
    for (tick = 0U; tick < 20U; ++tick) {
        require_true(step(&config, &state, &outputs, 3.70f, 40.0f) == 0,
                     "OCC qualification input accepted");
    }
    require_true(outputs.occ_trip == 1 && outputs.charge_enable == 0 &&
                     outputs.discharge_enable == 1 &&
                     outputs.fault_mask == BMS_FAULT_OCC,
                 "OCC trips charge only on tick 20");

    bms_protection_reset(&state);
    for (tick = 0U; tick < 20U; ++tick) {
        require_true(step(&config, &state, &outputs, 3.70f, -40.0f) == 0,
                     "OCD qualification input accepted");
    }
    require_true(outputs.ocd_trip == 1 && outputs.discharge_enable == 0 &&
                     outputs.charge_enable == 1 &&
                     outputs.fault_mask == BMS_FAULT_OCD,
                 "OCD trips discharge only on tick 20");

    require_true(bms_protection_caller_step(
                     3.70f, 3.70f, 0.0f, thresholds, delays,
                     count_in, tripped_in, count_out, tripped_out,
                     &charge_enable, &discharge_enable, &fault_mask) == 0,
                 "flat C Caller interface accepts a normal tick");
    require_true(fault_mask == 0U && charge_enable == 1 &&
                     discharge_enable == 1,
                 "flat C Caller interface reports normal outputs");

    inputs.max_group_voltage_v = 3.70f;
    inputs.min_group_voltage_v = 3.70f;
    inputs.pack_current_a = 0.0f;
    bms_protection_reset(&state);
    config.cov.trip_threshold = config.cov.recovery_threshold;
    require_true(bms_protection_step(&inputs, &config, &state, &next_state,
                                     &outputs) == -1,
                 "invalid unified configuration is rejected");
    require_true(outputs.charge_enable == 0 &&
                     outputs.discharge_enable == 0 &&
                     (outputs.fault_mask & BMS_FAULT_INVALID) != 0U,
                 "invalid input requests fail-safe FET inhibition");

    config = test_config();
    config.ocd.trip_threshold = 40.0f;
    config.ocd.recovery_threshold = 5.0f;
    require_true(bms_protection_step(&inputs, &config, &state, &next_state,
                                     &outputs) == -1,
                 "positive OCD thresholds are rejected");
    require_true(outputs.charge_enable == 0 &&
                     outputs.discharge_enable == 0 &&
                     (outputs.fault_mask & BMS_FAULT_INVALID) != 0U,
                 "positive OCD thresholds request fail-safe FET inhibition");

    config = test_config();
    config.ocd.recovery_threshold = 5.0f;
    require_true(bms_protection_step(&inputs, &config, &state, &next_state,
                                     &outputs) == -1,
                 "positive OCD recovery threshold is rejected");

    puts("PASS: unified COV/CUV/OCC/OCD protection checks completed.");
    return EXIT_SUCCESS;
}
