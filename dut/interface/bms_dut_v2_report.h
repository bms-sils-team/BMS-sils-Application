/*
 * BMS SILS DUT interface v2: optional report entry.
 *
 * Besides switching the FETs, the firmware of a pack tells the outside what it wants and how it is: the
 * charge it asks of a charger, the current limits it grants the system, a counter that shows it is
 * alive, a fault pin, its power mode. A DUT that defines this entry hands these outputs to the platform:
 *
 *   void bms_dut_report_v2(float values[BMS_DUT_V2_REPORT_VALUES]);
 *
 * - Optional. A DUT without it is run as before. It stands next to the telemetry entry
 *   (bms_dut_v2_telemetry.h): telemetry is what the firmware has measured or read, the report is what it
 *   sends out.
 * - The platform calls it once after every call of bms_dut_step_v2, in the same tick. The DUT writes all
 *   sixteen values; a value it does not have is written as BMS_DUT_V2_RPT_NONE.
 * - It must not change the state of the firmware.
 * - The values are logged next to the judged signals (report.csv) and drawn in the run plot. They are run
 *   information: no check reads them yet.
 * - It must be defined in this form, with external linkage. The platform builder exports it next to
 *   bms_dut_step_v2 and records it in build_record.json.
 */

#ifndef BMS_DUT_V2_REPORT_H
#define BMS_DUT_V2_REPORT_H

#define BMS_DUT_V2_REPORT_VALUES                16U

#define BMS_DUT_V2_RPT_CHARGE_VOLTAGE_V         0U   /* charge voltage the pack asks of a charger [V] */
#define BMS_DUT_V2_RPT_CHARGE_CURRENT_A         1U   /* charge current the pack asks of a charger [A] */
#define BMS_DUT_V2_RPT_CHARGE_LIMIT_A           2U   /* highest charge current the pack grants the system [A] */
#define BMS_DUT_V2_RPT_DISCHARGE_LIMIT_A        3U   /* highest discharge current the pack grants the system [A] */
#define BMS_DUT_V2_RPT_ALIVE_COUNTER            4U   /* a counter the firmware raises with every report it sends */
#define BMS_DUT_V2_RPT_FAULT_PIN                5U   /* 1: the fault output of the pack is active */
#define BMS_DUT_V2_RPT_POWER_MODE               6U   /* 0: running, 1: low power (asleep), 2: shut down */
/* Reserved: the virtual pack has no thermal model and no cell balancing yet, so the next three change
   nothing in the simulation. The slots exist so that adding those models needs no change of this interface. */
#define BMS_DUT_V2_RPT_HEATER_DRIVE             7U   /* 1: the firmware drives the heater */
#define BMS_DUT_V2_RPT_FAN_DRIVE                8U   /* 1: the firmware drives the fan */
#define BMS_DUT_V2_RPT_BALANCING_ACTIVE         9U   /* 1: the firmware balances cells */
/* Slots 10 to 15 are free for the firmware. */
#define BMS_DUT_V2_RPT_FIRST_SPARE              10U

/* The power modes of BMS_DUT_V2_RPT_POWER_MODE. */
#define BMS_DUT_V2_POWER_RUN                    0.0f
#define BMS_DUT_V2_POWER_LOW                    1.0f
#define BMS_DUT_V2_POWER_SHUTDOWN               2.0f

/* A value the firmware does not have. */
#define BMS_DUT_V2_RPT_NONE                     (-1.0e30f)

void bms_dut_report_v2(float values[BMS_DUT_V2_REPORT_VALUES]);

#endif
