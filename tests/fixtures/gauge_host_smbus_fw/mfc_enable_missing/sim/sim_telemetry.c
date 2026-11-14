/*
 * Gauge IC + host MCU example with SMBus, simulation part: the telemetry entry of the platform contract
 * (dut/interface/bms_dut_v2_telemetry.h).
 *
 * It hands the platform what the host firmware has after its last poll: the values it read from the
 * gauge over SMBus, converted from the units of the gauge (mV, mA, 0.1 K, percent) to those of the
 * platform, its flags, the level of its supply-hold pin and, as the spare value, the number of its polls
 * since power-on (it starts again at 1 after a reset of the board and stands still once the host has let
 * its supply go). It reads the state of the host and changes nothing.
 */

#include "bms_dut_v2_telemetry.h"

#include <stddef.h>
#include <stdint.h>

#include "host_app.h"
#include "sim_board.h"

void bms_dut_telemetry_v2(float values[BMS_DUT_V2_TELEMETRY_VALUES])
{
    const HostStatus *host = Host_GetStatus();
    uint32_t i;

    if (values == NULL) {
        return;
    }
    for (i = 0U; i < BMS_DUT_V2_TELEMETRY_VALUES; ++i) {
        values[i] = BMS_DUT_V2_TLM_NONE;
    }
    values[BMS_DUT_V2_TLM_STATUS] = (float)host->flags;
    values[BMS_DUT_V2_TLM_SUPPLY_HOLD] = (float)SimBoard_SupplyHold();
    values[BMS_DUT_V2_TLM_SPARE] = (float)host->polls;
    if (host->valid_polls == 0U) {
        return;     /* the host has not read the gauge yet */
    }
    values[BMS_DUT_V2_TLM_MAX_VOLTAGE_V] = (float)host->gauge.cell_voltage_1_mv / 1000.0f;
    values[BMS_DUT_V2_TLM_MIN_VOLTAGE_V] = (float)host->gauge.cell_voltage_2_mv / 1000.0f;
    values[BMS_DUT_V2_TLM_CURRENT_A] = (float)host->gauge.current_ma / 1000.0f;
    values[BMS_DUT_V2_TLM_TEMPERATURE_C] = ((float)host->gauge.temperature_dk - 2731.5f) / 10.0f;
    values[BMS_DUT_V2_TLM_SOC_PCT] = (float)host->gauge.relative_soc_pct;
}
