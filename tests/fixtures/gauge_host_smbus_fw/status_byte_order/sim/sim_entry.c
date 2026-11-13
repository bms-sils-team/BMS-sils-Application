/*
 * Gauge IC + host MCU example with SMBus, simulation part: the entries of the platform contract.
 *
 * One call of bms_dut_step_v2 (dut/interface/bms_dut_v2.h) is one control period of the board:
 *
 *   1. the simulated time moves on by one period;
 *   2. the virtual gauge measures the values of the virtual pack and runs its protections;
 *   3. the host firmware runs one poll: it reads the gauge over the simulated SMBus and may command it;
 *   4. the outputs of the contract are taken from the board:
 *        FET permissions  = the FET pins of the gauge (the host changes them only through the gauge),
 *        fault mask       = the protections the host reports,
 *        count / tripped  = the delay counters and trip states of the gauge.
 *
 * When the host reports that it has no gauge data, the call writes the fail-safe fault mask of the
 * contract and returns -1.
 *
 * When the host has let its supply go, the host MCU no longer runs and the pack goes on with the gauge
 * alone: the fault mask is then the trip states of the gauge, and the call returns -1 only in a tick in
 * which the gauge has no valid measurement.
 *
 * bms_dut_reset_v2 (dut/interface/bms_dut_v2_reset.h) is a power-on reset of the whole board. Without it
 * the board powers on once, on the first tick, and keeps its state from run to run.
 *
 * This file holds no protection logic: it compares no measured value with a threshold.
 */

#include "bms_dut_v2.h"
#include "bms_dut_v2_reset.h"

#include <stddef.h>

#include "host_app.h"
#include "sim_board.h"
#include "virtual_gauge.h"

/* The gauge numbers its protections like the contract numbers its channels. */
#if (VGAUGE_PROTECTIONS != BMS_DUT_V2_CHANNELS) || (VGAUGE_COV != BMS_DUT_V2_COV) || \
    (VGAUGE_CUV != BMS_DUT_V2_CUV) || (VGAUGE_OCC != BMS_DUT_V2_OCC) || \
    (VGAUGE_OCD != BMS_DUT_V2_OCD) || (VGAUGE_OT != BMS_DUT_V2_OT) || (VGAUGE_UT != BMS_DUT_V2_UT)
#error "gauge protections and contract channels must have the same order"
#endif

/* The host's report of one protection and the fault bit of the contract that carries it. */
typedef struct {
    uint32_t host_report;
    uint32_t contract_fault;
} ReportBit;

static const ReportBit REPORT_BITS[BMS_DUT_V2_CHANNELS] = {
    {HOST_PROT_COV, BMS_DUT_V2_FAULT_COV},
    {HOST_PROT_CUV, BMS_DUT_V2_FAULT_CUV},
    {HOST_PROT_OCC, BMS_DUT_V2_FAULT_OCC},
    {HOST_PROT_OCD, BMS_DUT_V2_FAULT_OCD},
    {HOST_PROT_OT, BMS_DUT_V2_FAULT_OT},
    {HOST_PROT_UT, BMS_DUT_V2_FAULT_UT}};

static int s_powered;

static void power_on(void)
{
    VGauge_PowerOn();
    SimBoard_PowerOn();
    Host_Init();
    s_powered = 1;
}

void bms_dut_reset_v2(void)
{
    power_on();
}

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
    VGaugeSettings settings;
    VGaugePackValues pack;
    VGaugeProtectionState state_in;
    VGaugeProtectionState state_out;
    const HostStatus *host;
    uint32_t mask = 0UL;
    uint32_t i;
    int host_runs;
    int no_report;

    if (thresholds == NULL || delays == NULL || count_in == NULL ||
        tripped_in == NULL || count_out == NULL || tripped_out == NULL ||
        charge_enable_out == NULL || discharge_enable_out == NULL ||
        fault_mask_out == NULL) {
        return -1;
    }

    if (s_powered == 0) {
        power_on();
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

    SimBoard_AdvanceTime(HOST_POLL_PERIOD_MS);
    VGauge_Step(&settings, &pack, &state_in, &state_out, HOST_POLL_PERIOD_MS);

    /* Without its supply the host MCU does not run. */
    host_runs = (SimBoard_SupplyHold() != 0) ? 1 : 0;
    if (host_runs != 0) {
        Host_Poll();
    }
    host = Host_GetStatus();

    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        count_out[i] = state_out.count[i];
        tripped_out[i] = state_out.tripped[i];
    }
    *charge_enable_out = VGauge_ChargeFetOn();
    *discharge_enable_out = VGauge_DischargeFetOn();

    if (host_runs != 0) {
        no_report = ((host->flags & HOST_FLAG_NO_GAUGE_DATA) != 0UL) ? 1 : 0;
    } else {
        no_report = (VGauge_HasValidData() == 0) ? 1 : 0;
    }
    if (no_report != 0) {
        *fault_mask_out = BMS_DUT_V2_FAULT_ALL_CHANNELS | BMS_DUT_V2_FAULT_INVALID;
        return -1;
    }
    for (i = 0U; i < BMS_DUT_V2_CHANNELS; ++i) {
        if (host_runs != 0) {
            if ((host->protections & REPORT_BITS[i].host_report) != 0UL) {
                mask |= REPORT_BITS[i].contract_fault;
            }
        } else if (state_out.tripped[i] != 0) {
            mask |= REPORT_BITS[i].contract_fault;      /* no host: the trip states of the gauge */
        } else {
            /* this protection is not tripped */
        }
    }
    *fault_mask_out = mask;
    return 0;
}
