/**
 *
 * @copyright &copy; 2010 - 2026, Fraunhofer-Gesellschaft zur Foerderung der angewandten Forschung e.V.
 * All rights reserved.
 *
 * SPDX-License-Identifier: BSD-3-Clause
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions are met:
 *
 * 1. Redistributions of source code must retain the above copyright notice, this
 *    list of conditions and the following disclaimer.
 *
 * 2. Redistributions in binary form must reproduce the above copyright notice,
 *    this list of conditions and the following disclaimer in the documentation
 *    and/or other materials provided with the distribution.
 *
 * 3. Neither the name of the copyright holder nor the names of its
 *    contributors may be used to endorse or promote products derived from
 *    this software without specific prior written permission.
 *
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
 * AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
 * IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
 * DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
 * FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
 * DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
 * SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
 * CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
 * OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
 * OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
 *
 * We kindly request you to use one or more of the following phrases to refer to
 * foxBMS in your hardware, software, documentation or advertising materials:
 *
 * - "This product uses parts of foxBMS&reg;"
 * - "This product includes parts of foxBMS&reg;"
 * - "This product is derived from foxBMS&reg;"
 *
 */

/*
 * This file is derived from foxBMS 2 (https://github.com/foxBMS/foxbms-2, commit 73dbde670f7e9ec5, files
 * src/app/application/algorithm/state_estimation/soc/counting/soc_counting.c and, for the current flow
 * state, src/app/application/bms/bms.c). This product includes parts of foxBMS(R).
 *
 * What it keeps of foxBMS 2:
 *  - SE_CalculateStateOfCharge, the branch without a coulomb-counting current sensor: while the pack is
 *    at rest, the state of charge of the lowest, the highest and the average cell is set from the
 *    open-circuit voltage table (SOC_RecalibrateViaLookupTable); otherwise every period adds
 *    current x time / capacity to all three, the throughput is counted in the direction of the current
 *    (BMS_GetCurrentFlowDirection), and the values are limited to 0 .. 100 %
 *    (SOC_CheckDatabaseSocPercentageLimits).
 *  - SE_GetStateOfChargeFromVoltage: linear interpolation in the table, no extrapolation; below the
 *    table 0 %, above it 100 %.
 *  - BMS_UpdateBatterySystemState: a current beyond the rest current is charging or discharging and
 *    restarts the relaxation timer; below it the pack relaxes until the timer has run out, then it rests.
 *    The timer starts full at power-on, as in foxBMS 2.
 *
 * What was changed for this example:
 *  - The database, FRAM, the assertion macros and the multi-string arrays of foxBMS 2 are not used; the
 *    state lives in one SocState of the caller, for one string. The values are not stored across a
 *    power cycle.
 *  - At the first call the state of charge is set from the open-circuit voltage table, the alternative
 *    named in SE_InitializeStateOfCharge. foxBMS 2 reads the values stored in FRAM instead. (LibreSolar
 *    bms-firmware, Apache-2.0, sets its state of charge from the open-circuit voltage at start-up in the
 *    same way, in bms_soc_reset; no code of it is used.)
 *  - The current is positive while charging (the sign of the platform and of the BQ76952), so the
 *    counting adds; foxBMS 2 subtracts with its configured current direction.
 *  - The table is the one of this pack, in ascending order; the time step is passed in milliseconds;
 *    the relaxation timer counts milliseconds instead of 10 ms ticks.
 */

#include "soc_counting.h"

#include <math.h>

#define SOC_MAXIMUM_SOC_perc (100.0f)
#define SOC_MINIMUM_SOC_perc (0.0f)

/*
 * Open-circuit voltage of one cell at 25 degC against its state of charge: the table of the shipped cell
 * model of the platform (engine/plant/m50t_s7.json, rounded to 1 mV), the same as in the virtual gauge of
 * the gauge example. foxBMS 2 keeps such a table in battery_cell_cfg.c (bc_stateOfChargeLookupTable).
 */
#define SOC_TABLE_POINTS 25U
static const int16_t TABLE_MV[SOC_TABLE_POINTS] = {
    2690, 3039, 3128, 3199, 3272, 3343, 3397, 3439, 3464, 3499, 3557, 3606, 3639,
    3670, 3709, 3757, 3810, 3871, 3919, 3963, 4016, 4064, 4088, 4110, 4184};
static const float TABLE_SOC_PERC[SOC_TABLE_POINTS] = {
    0.0f, 2.5f, 5.0f, 7.5f, 10.0f, 12.5f, 15.0f, 17.5f, 20.0f, 25.0f, 30.0f, 35.0f, 40.0f,
    45.0f, 50.0f, 55.0f, 60.0f, 65.0f, 70.0f, 75.0f, 80.0f, 85.0f, 90.0f, 95.0f, 100.0f};

static const float STRING_CAPACITY_MAS = SOC_STRING_CAPACITY_MAH * 3600.0f;

/* SOC_CheckDatabaseSocPercentageLimits, for one value. */
static float limit_perc(float value)
{
    if (value > SOC_MAXIMUM_SOC_perc) {
        return SOC_MAXIMUM_SOC_perc;
    }
    if (value < SOC_MINIMUM_SOC_perc) {
        return SOC_MINIMUM_SOC_perc;
    }
    return value;
}

/* MATH_LinearInterpolation of foxBMS 2. */
static float linear_interpolation(float x1, float y1, float x2, float y2, float x)
{
    return y1 + ((y2 - y1) / (x2 - x1)) * (x - x1);
}

float Soc_FromVoltage(int16_t voltage_mv)
{
    uint32_t i;

    if (voltage_mv < TABLE_MV[0]) {
        return SOC_MINIMUM_SOC_perc;                    /* below the table: do not extrapolate */
    }
    if (voltage_mv > TABLE_MV[SOC_TABLE_POINTS - 1U]) {
        return SOC_MAXIMUM_SOC_perc;                    /* above the table */
    }
    for (i = 1U; i < SOC_TABLE_POINTS; ++i) {
        if (voltage_mv <= TABLE_MV[i]) {
            return linear_interpolation((float)TABLE_MV[i - 1U], TABLE_SOC_PERC[i - 1U], (float)TABLE_MV[i],
                                        TABLE_SOC_PERC[i], (float)voltage_mv);
        }
    }
    return SOC_MAXIMUM_SOC_perc;
}

/* SOC_RecalibrateViaLookupTable with SOC_SetValue, for one string without a coulomb-counting sensor. */
static void recalibrate_via_lookup_table(SocState *soc, int16_t minimum_cell_mv, int16_t maximum_cell_mv,
                                         int16_t average_cell_mv)
{
    soc->minimum_perc = limit_perc(Soc_FromVoltage(minimum_cell_mv));
    soc->maximum_perc = limit_perc(Soc_FromVoltage(maximum_cell_mv));
    soc->average_perc = limit_perc(Soc_FromVoltage(average_cell_mv));
    soc->recalibrations += 1U;
}

/* BMS_UpdateBatterySystemState, for the sign "negative current values equal a discharge". */
static void update_current_flow_state(SocState *soc, int32_t current_ma, uint32_t time_step_ms)
{
    if (current_ma <= -SOC_REST_CURRENT_MA) {
        soc->flow = SOC_FLOW_DISCHARGING;
        soc->rest_timer_ms = SOC_RELAXATION_PERIOD_MS;
    } else if (current_ma >= SOC_REST_CURRENT_MA) {
        soc->flow = SOC_FLOW_CHARGING;
        soc->rest_timer_ms = SOC_RELAXATION_PERIOD_MS;
    } else {
        /* Current below rest current: either the battery system is at rest or the relaxation process is
           still ongoing. */
        if (soc->rest_timer_ms == 0U) {
            soc->flow = SOC_FLOW_AT_REST;
        } else {
            soc->rest_timer_ms = (soc->rest_timer_ms > time_step_ms) ? (soc->rest_timer_ms - time_step_ms) : 0U;
            soc->flow = SOC_FLOW_RELAXATION;
        }
    }
}

void Soc_Init(SocState *soc)
{
    soc->initialized = 0;
    soc->minimum_perc = 0.0f;
    soc->average_perc = 0.0f;
    soc->maximum_perc = 0.0f;
    soc->charge_throughput_as = 0.0f;
    soc->discharge_throughput_as = 0.0f;
    soc->flow = SOC_FLOW_RELAXATION;
    soc->rest_timer_ms = SOC_RELAXATION_PERIOD_MS;
    soc->recalibrations = 0U;
}

void Soc_Update(SocState *soc, int32_t current_ma, int16_t minimum_cell_mv, int16_t maximum_cell_mv,
                int16_t average_cell_mv, uint32_t time_step_ms)
{
    float time_step_s;
    float delta_soc_perc;
    float charge_as;

    update_current_flow_state(soc, current_ma, time_step_ms);

    if (soc->initialized == 0) {
        recalibrate_via_lookup_table(soc, minimum_cell_mv, maximum_cell_mv, average_cell_mv);
        soc->initialized = 1;
        return;
    }
    if (soc->flow == SOC_FLOW_AT_REST) {
        /* Recalibrate SOC via LUT */
        recalibrate_via_lookup_table(soc, minimum_cell_mv, maximum_cell_mv, average_cell_mv);
        return;
    }
    time_step_s = (float)time_step_ms / 1000.0f;
    if (time_step_s > 0.0f) {
        delta_soc_perc = (((float)current_ma * time_step_s) / STRING_CAPACITY_MAS) * 100.0f;
        charge_as = fabsf((float)current_ma * time_step_s / 1000.0f);
        soc->average_perc = soc->average_perc + delta_soc_perc;
        soc->minimum_perc = soc->minimum_perc + delta_soc_perc;
        soc->maximum_perc = soc->maximum_perc + delta_soc_perc;
        if (current_ma >= SOC_REST_CURRENT_MA) {
            soc->charge_throughput_as = soc->charge_throughput_as + charge_as;
        } else {
            /* When discharging and at rest add charge to the discharge throughput, as foxBMS 2 does. */
            soc->discharge_throughput_as = soc->discharge_throughput_as + charge_as;
        }
        /* Limit SOC calculation to 0% respectively 100% */
        soc->average_perc = limit_perc(soc->average_perc);
        soc->minimum_perc = limit_perc(soc->minimum_perc);
        soc->maximum_perc = limit_perc(soc->maximum_perc);
    }
}
