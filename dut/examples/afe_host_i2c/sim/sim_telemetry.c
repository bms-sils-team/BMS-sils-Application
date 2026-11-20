/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), simulation part: the telemetry entry of
 * the platform contract (dut/interface/bms_dut_v2_telemetry.h).
 *
 * It hands the platform what the host firmware has after its last poll: the values it read from the
 * BQ76952 over I2C, converted from the units of the monitor (mV, 10 mA, 0.1 K) to those of the platform;
 * the state of charge it estimates for its lowest cell (the minimum state of charge of foxBMS 2, the one
 * that ends a discharge); a status word; and, as the spare value, the state of charge of its average
 * cell. It reads the state of the host and changes nothing.
 *
 * The status word: the host flags in bits 0..7 (host_app.h), the current flow state of the state-of-charge
 * estimation in bits 8..9 (0 charging, 1 discharging, 2 relaxing, 3 at rest; soc_counting.h), and the
 * tripped protections in bits 16..21 (bit 16 + i for channel i of the contract).
 */

#include "bms_dut_v2_telemetry.h"

#include <stddef.h>
#include <stdint.h>

#include "host_app.h"

void bms_dut_telemetry_v2(float values[BMS_DUT_V2_TELEMETRY_VALUES])
{
    const HostStatus *host = Host_GetStatus();
    uint32_t status = host->flags & 0xFFUL;
    uint32_t i;

    if (values == NULL) {
        return;
    }
    for (i = 0U; i < BMS_DUT_V2_TELEMETRY_VALUES; ++i) {
        values[i] = BMS_DUT_V2_TLM_NONE;
    }
    status |= ((uint32_t)host->soc.flow & 0x3UL) << 8;
    for (i = 0U; i < HOST_CHANNELS; ++i) {
        if (host->tripped[i] != 0) {
            status |= 1UL << (16U + i);
        }
    }
    values[BMS_DUT_V2_TLM_STATUS] = (float)status;
    if (host->soc.initialized == 0) {
        return;     /* the host has not read a valid measurement yet */
    }
    values[BMS_DUT_V2_TLM_MAX_VOLTAGE_V] = (float)host->maximum_cell_mv / 1000.0f;
    values[BMS_DUT_V2_TLM_MIN_VOLTAGE_V] = (float)host->minimum_cell_mv / 1000.0f;
    values[BMS_DUT_V2_TLM_CURRENT_A] = (float)host->current_ma / 1000.0f;
    values[BMS_DUT_V2_TLM_TEMPERATURE_C] = ((float)host->temperature_dk - 2731.5f) / 10.0f;
    values[BMS_DUT_V2_TLM_SOC_PCT] = host->soc.minimum_perc;
    values[BMS_DUT_V2_TLM_SPARE] = host->soc.average_perc;
}
