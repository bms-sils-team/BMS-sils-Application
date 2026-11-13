/*
 * BMS SILS DUT interface v2: optional reset entry for firmware with internal state.
 *
 * The v2 contract (bms_dut_v2.h) hands all state to the DUT through the caller-owned count / tripped
 * arrays. Firmware that keeps state of its own, in static or global variables, can still be attached:
 * it defines this entry, and the platform calls it before the first tick of a run, so that a run never
 * depends on the runs before it.
 *
 *   void bms_dut_reset_v2(void);
 *
 * - Optional. A DUT without internal state does not define it.
 * - It takes no argument and returns nothing. It puts every static or global variable of the firmware
 *   back to its start value, as a power-on reset of the MCU would.
 * - It must be defined in this form, with external linkage. The platform builder exports it next to
 *   bms_dut_step_v2 (tools/bms_dut_v2_reset.def) and records it in build_record.json.
 * - The host runner (Tier A) calls it before every scenario. The closed loop (Tier B) does not call it
 *   yet: there a run starts from a fresh state only when it starts its own MATLAB (batch adapter).
 *
 * The build record lists the variables that keep state (build_record.json, "internal_state"), and every
 * result of such firmware carries a note (docs/dut_interface.md, "Firmware with internal state").
 */

#ifndef BMS_DUT_V2_RESET_H
#define BMS_DUT_V2_RESET_H

void bms_dut_reset_v2(void);

#endif
