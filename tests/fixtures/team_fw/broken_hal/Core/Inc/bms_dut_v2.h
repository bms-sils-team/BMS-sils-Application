#ifndef BMS_DUT_V2_H
#define BMS_DUT_V2_H

#include <stdint.h>

/*
 * BMS SILS - DUT interface v2 (contract between the verification platform and
 * the protection software under test).
 *
 * One call = one fixed-rate BMS execution tick (ts_s from the requirement set).
 * The caller (harness) owns all state: count/tripped arrays go in and come out,
 * so a run can be reset, replayed and inspected deterministically.
 *
 * Inputs (float32, what the BMS measures after the AFE/sensor path):
 *   max_group_voltage_v   highest series-group voltage [V]
 *   min_group_voltage_v   lowest series-group voltage  [V]
 *   pack_current_a        pack current, +charge / -discharge [A]
 *   temperature_c         cell temperature [degC] (one value; thermal model out of scope)
 *
 * Channels (order of count/tripped arrays, and fault_mask bit index):
 *   0 COV  cell over-voltage       trips when max_group_voltage_v >= trip, recovers when <= recovery
 *   1 CUV  cell under-voltage      trips when min_group_voltage_v <= trip, recovers when >= recovery
 *   2 OCC  over-current charge     trips when pack_current_a >= trip (> 0), recovers when <= recovery
 *   3 OCD  over-current discharge  trips when pack_current_a <= trip (< 0), recovers when >= recovery (<= 0)
 *   4 OT   over-temperature        trips when temperature_c >= trip, recovers when <= recovery
 *   5 UT   under-temperature       trips when temperature_c <= trip, recovers when >= recovery
 *
 * thresholds[12] / delays[12] order: [ch0 trip, ch0 recovery, ch1 trip, ch1 recovery, ...]
 * delays are in ticks (>= 1). A channel trips on the N-th consecutive qualifying tick
 * (inclusive comparison) and recovers on the M-th consecutive recovery-qualifying tick;
 * the counter resets on any non-qualifying tick.
 *
 * FET permissions:
 *   charge_enable    = NOT(COV OR OCC OR OT OR UT)
 *   discharge_enable = NOT(CUV OR OCD OR OT OR UT)
 *   (v2 uses one OT/UT pair for both directions; charge-specific temperature
 *    windows, e.g. OTC/UTC as in TI BQ76952 naming, are a documented stretch item)
 *
 * Fail-safe (return -1): a NULL pointer returns -1 without writing. Any other invalid
 * input, configuration or state writes the fail-safe outputs on that tick: every
 * channel tripped, count 0, both permissions 0, fault_mask = all channel bits |
 * BMS_DUT_V2_FAULT_INVALID. Invalid input = non-finite value, negative group voltage,
 * max < min, or temperature outside [BMS_DUT_V2_TEMP_MIN_C, BMS_DUT_V2_TEMP_MAX_C].
 * Behaviour on the ticks AFTER a fail-safe tick is not specified by this contract.
 */

#define BMS_DUT_V2_CHANNELS     6U
#define BMS_DUT_V2_THRESHOLDS   12U

#define BMS_DUT_V2_COV  0U
#define BMS_DUT_V2_CUV  1U
#define BMS_DUT_V2_OCC  2U
#define BMS_DUT_V2_OCD  3U
#define BMS_DUT_V2_OT   4U
#define BMS_DUT_V2_UT   5U

#define BMS_DUT_V2_FAULT_COV            (1UL << 0)
#define BMS_DUT_V2_FAULT_CUV            (1UL << 1)
#define BMS_DUT_V2_FAULT_OCC            (1UL << 2)
#define BMS_DUT_V2_FAULT_OCD            (1UL << 3)
#define BMS_DUT_V2_FAULT_OT             (1UL << 4)
#define BMS_DUT_V2_FAULT_UT             (1UL << 5)
#define BMS_DUT_V2_FAULT_ALL_CHANNELS   (0x3FUL)
#define BMS_DUT_V2_FAULT_INVALID        (1UL << 31)

#define BMS_DUT_V2_TEMP_MIN_C   (-100.0f)
#define BMS_DUT_V2_TEMP_MAX_C   (200.0f)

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
                    uint32_t *fault_mask_out);

#endif
