/*
 * BMS SILS DUT interface v2: optional telemetry entry.
 *
 * The v2 contract (bms_dut_v2.h) carries what the platform judges: the FET permissions, the fault mask
 * and the trip states. Firmware often has more to show: the values it works with after its own
 * measurement path (for example the registers of a gauge IC read over a bus), a state of charge, and
 * outputs the contract has no place for. A DUT that defines this entry hands them to the platform:
 *
 *   void bms_dut_telemetry_v2(float values[BMS_DUT_V2_TELEMETRY_VALUES]);
 *
 * - Optional. A DUT without it is run as before.
 * - The platform calls it once after every call of bms_dut_step_v2, in the same tick. The DUT writes all
 *   eight values; a value it does not have is written as BMS_DUT_V2_TLM_NONE.
 * - It must not change the state of the firmware: calling it or not calling it gives the same outputs of
 *   bms_dut_step_v2.
 * - The values are run information. They are logged next to the judged signals and drawn in the plots
 *   ("as the firmware has it" against the value of the virtual pack). No check reads them, and they
 *   never change a verdict.
 * - It must be defined in this form, with external linkage. The platform builder exports it next to
 *   bms_dut_step_v2 and records it in build_record.json.
 */

#ifndef BMS_DUT_V2_TELEMETRY_H
#define BMS_DUT_V2_TELEMETRY_H

#define BMS_DUT_V2_TELEMETRY_VALUES     8U

#define BMS_DUT_V2_TLM_MAX_VOLTAGE_V    0U   /* highest series-group voltage as the firmware has it [V] */
#define BMS_DUT_V2_TLM_MIN_VOLTAGE_V    1U   /* lowest series-group voltage as the firmware has it [V] */
#define BMS_DUT_V2_TLM_CURRENT_A        2U   /* pack current as the firmware has it, + charge [A] */
#define BMS_DUT_V2_TLM_TEMPERATURE_C    3U   /* cell temperature as the firmware has it [degC] */
#define BMS_DUT_V2_TLM_SOC_PCT          4U   /* state of charge the firmware reads or estimates [%] */
#define BMS_DUT_V2_TLM_STATUS           5U   /* a status word of the firmware, 0 .. 16777215; its bits are the firmware's own */
#define BMS_DUT_V2_TLM_SUPPLY_HOLD      6U   /* 1: the firmware holds its own supply, 0: it has let it go */
#define BMS_DUT_V2_TLM_SPARE            7U   /* free for the firmware */

/* A value the firmware does not have. */
#define BMS_DUT_V2_TLM_NONE             (-1.0e30f)

void bms_dut_telemetry_v2(float values[BMS_DUT_V2_TELEMETRY_VALUES]);

#endif
