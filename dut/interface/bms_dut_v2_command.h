/*
 * BMS SILS DUT interface v2: optional command entry.
 *
 * The v2 contract (bms_dut_v2.h) gives the firmware the four measured values of the pack. Firmware of a
 * pack also receives things from outside the pack: requests of a system controller, a button, the
 * presence of a charger, a heartbeat. A DUT that defines this entry receives them from the platform:
 *
 *   void bms_dut_command_v2(const float commands[BMS_DUT_V2_COMMAND_VALUES]);
 *
 * - Optional. A DUT without it is run as before.
 * - The platform calls it once before every call of bms_dut_step_v2, with the values that hold in that
 *   tick. A value is a level, not an event: it is repeated in every tick for as long as it holds.
 * - A scenario sets the values over time. A value the scenario does not set has the default of a pack
 *   that runs on its own (BMS_DUT_V2_CMD_DEFAULTS): the system allows charging and discharging, asks
 *   for nothing else and is heard. A slot without a value is BMS_DUT_V2_CMD_NONE.
 * - The values are logged next to the judged signals (commands.csv) and drawn in the run plot. No check
 *   judges how the firmware answers them yet.
 * - It must be defined in this form, with external linkage. The platform builder exports it next to
 *   bms_dut_step_v2 and records it in build_record.json.
 */

#ifndef BMS_DUT_V2_COMMAND_H
#define BMS_DUT_V2_COMMAND_H

#define BMS_DUT_V2_COMMAND_VALUES           16U

#define BMS_DUT_V2_CMD_CHARGE_REQUEST       0U   /* 1: the system asks the pack to allow charging, 0: to block it */
#define BMS_DUT_V2_CMD_DISCHARGE_REQUEST    1U   /* 1: the system asks the pack to allow discharging, 0: to block it */
#define BMS_DUT_V2_CMD_SHUTDOWN_REQUEST     2U   /* 1: the system asks the pack to shut down */
#define BMS_DUT_V2_CMD_CHARGER_PRESENT      3U   /* 1: a charger is connected */
#define BMS_DUT_V2_CMD_BUTTON               4U   /* 1: the button of the pack is pressed */
#define BMS_DUT_V2_CMD_FAULT_RESET          5U   /* 1: the system asks the pack to clear its latched faults */
#define BMS_DUT_V2_CMD_HEARTBEAT            6U   /* 1: the system controller is heard, 0: its messages have stopped */
/* Reserved: the virtual pack has no thermal model and no cell balancing yet, so nothing in the simulation
   answers the next three. The slots exist so that adding those models needs no change of this interface. */
#define BMS_DUT_V2_CMD_HEATER_REQUEST       7U   /* 1: the system asks for the heater */
#define BMS_DUT_V2_CMD_FAN_REQUEST          8U   /* 1: the system asks for the fan */
#define BMS_DUT_V2_CMD_BALANCING_REQUEST    9U   /* 1: the system allows cell balancing */
/* Slots 10 to 15 are free for the firmware and its scenarios. */
#define BMS_DUT_V2_CMD_FIRST_SPARE          10U

/* A slot without a value. */
#define BMS_DUT_V2_CMD_NONE                 (-1.0e30f)

/* The values of a scenario that sets no command: a pack that runs on its own. */
#define BMS_DUT_V2_CMD_DEFAULTS \
    {1.0f, 1.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f, \
     BMS_DUT_V2_CMD_NONE, BMS_DUT_V2_CMD_NONE, BMS_DUT_V2_CMD_NONE, \
     BMS_DUT_V2_CMD_NONE, BMS_DUT_V2_CMD_NONE, BMS_DUT_V2_CMD_NONE}

void bms_dut_command_v2(const float commands[BMS_DUT_V2_COMMAND_VALUES]);

#endif
