/*
 * Gauge IC + host MCU example with SMBus, simulation part: the report entry of the platform contract
 * (dut/interface/bms_dut_v2_report.h).
 *
 * After every tick it hands the platform the report the host firmware sent in that control period
 * (Board_SendReport), converted from the units of the board (mV, mA) to those of the platform. In a
 * period in which the host sent nothing every value is reported as missing, with one exception: a board
 * whose supply is off sends nothing, and seen from outside such a pack is shut down, so the power mode is
 * then "shut down". It reads the recorded report and changes nothing.
 */

#include "bms_dut_v2_report.h"

#include <stddef.h>
#include <stdint.h>

#include "board.h"
#include "sim_board.h"

void bms_dut_report_v2(float values[BMS_DUT_V2_REPORT_VALUES])
{
    const BoardReport *report = SimBoard_LastReport();
    uint32_t i;

    if (values == NULL) {
        return;
    }
    for (i = 0U; i < BMS_DUT_V2_REPORT_VALUES; ++i) {
        values[i] = BMS_DUT_V2_RPT_NONE;
    }
    if (SimBoard_ReportSentInThisPeriod() == 0) {
        if (SimBoard_SupplyHold() == 0) {
            values[BMS_DUT_V2_RPT_POWER_MODE] = BMS_DUT_V2_POWER_SHUTDOWN;
        }
        return;
    }
    values[BMS_DUT_V2_RPT_CHARGE_VOLTAGE_V] = (float)report->charge_voltage_mv / 1000.0f;
    values[BMS_DUT_V2_RPT_CHARGE_CURRENT_A] = (float)report->charge_current_ma / 1000.0f;
    values[BMS_DUT_V2_RPT_CHARGE_LIMIT_A] = (float)report->charge_limit_ma / 1000.0f;
    values[BMS_DUT_V2_RPT_DISCHARGE_LIMIT_A] = (float)report->discharge_limit_ma / 1000.0f;
    values[BMS_DUT_V2_RPT_ALIVE_COUNTER] = (float)report->alive_counter;
    values[BMS_DUT_V2_RPT_FAULT_PIN] = (float)report->fault;
    values[BMS_DUT_V2_RPT_POWER_MODE] = (float)report->power_mode;
}
