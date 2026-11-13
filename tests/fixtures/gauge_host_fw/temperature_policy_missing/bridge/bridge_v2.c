/*
 * Gauge IC + host MCU example (dut/examples/gauge_host), part 3 of 3: the bridge to the platform.
 *
 * It implements the contract entry bms_dut_step_v2 (dut/interface/bms_dut_v2.h) by wiring the two other
 * parts together, tick by tick:
 *
 *   virtual pack values --> gauge IC model --> readings --> host application --> commands
 *
 * The bridge holds no protection logic and no state:
 *  - the thresholds and delays of the contract are handed to the gauge as its settings;
 *  - the caller-owned count / tripped arrays of the contract are the state of the gauge;
 *  - a FET is closed only when the gauge AND the host allow it (the gauge drives the FETs, the host can
 *    hold them off);
 *  - the fault mask is the safety status of the gauge, plus the invalid bit when the host reports that it
 *    has no valid gauge data; the return value follows the same report.
 */

#include "bms_dut_v2.h"

#include <stddef.h>

#include "gauge_ic.h"
#include "host_app.h"

/* The gauge numbers its protections like the contract numbers its channels. */
#if (GAUGE_PROTECTIONS != BMS_DUT_V2_CHANNELS) || (GAUGE_COV != BMS_DUT_V2_COV) || \
    (GAUGE_CUV != BMS_DUT_V2_CUV) || (GAUGE_OCC != BMS_DUT_V2_OCC) || \
    (GAUGE_OCD != BMS_DUT_V2_OCD) || (GAUGE_OT != BMS_DUT_V2_OT) || (GAUGE_UT != BMS_DUT_V2_UT)
#error "gauge protections and contract channels must have the same order"
#endif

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
    GaugeSettings settings;
    GaugePackValues pack;
    GaugeState state_in;
    GaugeState state_out;
    GaugeReadings readings;
    HostCommands commands;
    uint32_t mask;
    uint32_t i;
    int gauge_allows_charge;
    int gauge_allows_discharge;
    int no_gauge_data;

    if (thresholds == NULL || delays == NULL || count_in == NULL ||
        tripped_in == NULL || count_out == NULL || tripped_out == NULL ||
        charge_enable_out == NULL || discharge_enable_out == NULL ||
        fault_mask_out == NULL) {
        return -1;
    }

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        settings.protection[i].trip = thresholds[2U * i];
        settings.protection[i].recovery = thresholds[2U * i + 1U];
        settings.protection[i].trip_ticks = delays[2U * i];
        settings.protection[i].recovery_ticks = delays[2U * i + 1U];
        state_in.count[i] = count_in[i];
        state_in.tripped[i] = tripped_in[i];
        state_out.count[i] = 0U;
        state_out.tripped[i] = 1;
    }
    pack.max_cell_voltage_v = max_group_voltage_v;
    pack.min_cell_voltage_v = min_group_voltage_v;
    pack.current_a = pack_current_a;
    pack.temperature_c = temperature_c;
    readings.max_cell_voltage_v = max_group_voltage_v;
    readings.min_cell_voltage_v = min_group_voltage_v;
    readings.current_a = pack_current_a;
    readings.temperature_c = temperature_c;
    readings.safety_status = GAUGE_SAFETY_ALL;
    readings.operation_status = GAUGE_OP_XCHG | GAUGE_OP_XDSG;
    readings.data_valid = 0;

    GaugeIc_Step(&settings, &pack, &state_in, &state_out, &readings);
    HostApp_Step(&readings, &commands);

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        count_out[i] = state_out.count[i];
        tripped_out[i] = state_out.tripped[i];
    }

    gauge_allows_charge = ((readings.operation_status & GAUGE_OP_XCHG) == 0UL) ? 1 : 0;
    gauge_allows_discharge = ((readings.operation_status & GAUGE_OP_XDSG) == 0UL) ? 1 : 0;
    *charge_enable_out =
        (gauge_allows_charge != 0 && commands.allow_charge != 0 &&
         commands.emergency_shutdown == 0) ? 1 : 0;
    *discharge_enable_out =
        (gauge_allows_discharge != 0 && commands.allow_discharge != 0 &&
         commands.emergency_shutdown == 0) ? 1 : 0;

    no_gauge_data = ((commands.fault_flags & HOST_FAULT_GAUGE_DATA) != 0UL) ? 1 : 0;
    mask = readings.safety_status & BMS_DUT_V2_FAULT_ALL_CHANNELS;
    if (no_gauge_data != 0) {
        mask |= BMS_DUT_V2_FAULT_INVALID;
    }
    *fault_mask_out = mask;
    return (no_gauge_data != 0) ? -1 : 0;
}
