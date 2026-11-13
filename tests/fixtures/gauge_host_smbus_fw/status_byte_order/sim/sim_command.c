/*
 * Gauge IC + host MCU example with SMBus, simulation part: the command entry of the platform contract
 * (dut/interface/bms_dut_v2_command.h).
 *
 * Before every tick the platform hands over what reaches the pack from outside. This file puts the values
 * the board of this example has an input for onto the simulated board, where the host firmware reads them
 * with Board_ReadInputs: the charge and discharge requests, the shutdown request and the heartbeat of the
 * system controller. A value is a level: 1 from 0.5 on, else 0. A slot without a value keeps the level of
 * a pack that runs on its own. The other values (charger present, button, fault reset, heater, fan,
 * balancing, the spare slots) have no input on this board and are not used.
 *
 * This file holds no logic of the firmware: it decides nothing about FETs, faults or power.
 */

#include "bms_dut_v2_command.h"

#include <stddef.h>

#include "board.h"
#include "sim_board.h"

#define NO_VALUE_BELOW  (-1.0e29f)      /* BMS_DUT_V2_CMD_NONE is -1.0e30f */

static int level(float value, int without_a_value)
{
    if (!(value > NO_VALUE_BELOW)) {
        return without_a_value;         /* no value, or not a number */
    }
    return (value >= 0.5f) ? 1 : 0;
}

void bms_dut_command_v2(const float commands[BMS_DUT_V2_COMMAND_VALUES])
{
    BoardInputs inputs;

    if (commands == NULL) {
        return;
    }
    inputs.charge_request = level(commands[BMS_DUT_V2_CMD_CHARGE_REQUEST], 1);
    inputs.discharge_request = level(commands[BMS_DUT_V2_CMD_DISCHARGE_REQUEST], 1);
    inputs.shutdown_request = level(commands[BMS_DUT_V2_CMD_SHUTDOWN_REQUEST], 0);
    inputs.system_heard = level(commands[BMS_DUT_V2_CMD_HEARTBEAT], 1);
    SimBoard_SetInputs(&inputs);
}
