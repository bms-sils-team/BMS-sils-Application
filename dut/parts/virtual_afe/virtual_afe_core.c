/*
 * Platform part "virtual_afe": the core of a virtual analog front end. See virtual_afe_core.h.
 *
 * This file holds no protection logic: it compares a measured value only with the bounds that make it a valid
 * input of the platform contract, and it changes a FET request only when the host writes one.
 */

#include "virtual_afe_core.h"

#include <float.h>
#include <stddef.h>

/* Wiring and configuration of the board: kept over a power-on reset. */
static uint32_t s_cells = VAFE_CORE_DEFAULT_CELLS;
static uint32_t s_period_ms;

static VAfeCoreState s;         /* what a power-on reset clears */

static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

void VAfeCore_PowerOn(void)
{
    s.valid = 0;
    s.max_v = 0.0f;
    s.min_v = 0.0f;
    s.current_a = 0.0f;
    s.temperature_c = 0.0f;
    s.charge_on = 0;
    s.discharge_on = 0;
    s.new_measurement = 0;
    s.since_ms = 0U;
    s.time_ms = 0U;
}

void VAfeCore_SetSeriesCells(uint32_t cells)
{
    if (cells >= 1U && cells <= VAFE_CORE_MAX_CELLS) {
        s_cells = cells;
    }
}

uint32_t VAfeCore_SeriesCells(void)
{
    return s_cells;
}

void VAfeCore_SetMeasurementPeriod(uint32_t period_ms)
{
    s_period_ms = period_ms;
}

void VAfeCore_Measure(float max_group_voltage_v, float min_group_voltage_v, float pack_current_a,
                      float temperature_c, uint32_t period_ms)
{
    uint64_t since = (uint64_t)s.since_ms + (uint64_t)period_ms;

    s.time_ms += period_ms;
    s.valid = (is_finite_float(max_group_voltage_v) && is_finite_float(min_group_voltage_v) &&
               is_finite_float(pack_current_a) && is_finite_float(temperature_c) &&
               max_group_voltage_v >= 0.0f && min_group_voltage_v >= 0.0f &&
               max_group_voltage_v >= min_group_voltage_v &&
               temperature_c >= VAFE_CORE_TEMP_MIN_C && temperature_c <= VAFE_CORE_TEMP_MAX_C) ? 1 : 0;
    if (s.valid == 0) {
        /* not held: the last valid values stay, no flag is set, and the time keeps counting */
        s.since_ms = (since > 0xFFFFFFFFULL) ? 0xFFFFFFFFUL : (uint32_t)since;
        return;
    }
    s.max_v = max_group_voltage_v;
    s.min_v = min_group_voltage_v;
    s.current_a = pack_current_a;
    s.temperature_c = temperature_c;
    if (s_period_ms == 0U) {
        s.new_measurement = 1;
        s.since_ms = 0U;
    } else if (since >= (uint64_t)s_period_ms) {
        s.new_measurement = 1;
        s.since_ms = (uint32_t)(since % (uint64_t)s_period_ms);     /* the time left over counts for the next period */
    } else {
        s.since_ms = (uint32_t)since;
    }
}

int VAfeCore_MeasurementValid(void)
{
    return s.valid;
}

float VAfeCore_HighestCellVoltageV(void)
{
    return s.max_v;
}

float VAfeCore_LowestCellVoltageV(void)
{
    return s.min_v;
}

float VAfeCore_MeanCellVoltageV(void)
{
    return (float)(0.5 * ((double)s.max_v + (double)s.min_v));
}

float VAfeCore_CellVoltageV(uint32_t cell)
{
    if (cell == 0U || cell > s_cells) {
        return 0.0f;
    }
    if (cell == 1U) {
        return s.max_v;
    }
    if (cell == 2U) {
        return s.min_v;
    }
    return VAfeCore_MeanCellVoltageV();
}

float VAfeCore_StackVoltageV(void)
{
    double sum = (double)s.max_v;

    if (s_cells >= 2U) {
        sum += (double)s.min_v;
        sum += (double)(s_cells - 2U) * 0.5 * ((double)s.max_v + (double)s.min_v);
    }
    return (float)sum;
}

float VAfeCore_CurrentA(void)
{
    return s.current_a;
}

float VAfeCore_TemperatureC(void)
{
    return s.temperature_c;
}

void VAfeCore_SetChargeFet(int on)
{
    s.charge_on = (on != 0) ? 1 : 0;
}

void VAfeCore_SetDischargeFet(int on)
{
    s.discharge_on = (on != 0) ? 1 : 0;
}

int VAfeCore_ChargeFetOn(void)
{
    return s.charge_on;
}

int VAfeCore_DischargeFetOn(void)
{
    return s.discharge_on;
}

int VAfeCore_NewMeasurement(void)
{
    return s.new_measurement;
}

void VAfeCore_ClearNewMeasurement(void)
{
    s.new_measurement = 0;
}

int VAfeCore_AlertPin(void)
{
    return s.new_measurement;
}

uint32_t VAfeCore_TimeMs(void)
{
    return s.time_ms;
}

void VAfeCore_GetState(VAfeCoreState *state)
{
    if (state != NULL) {
        *state = s;
    }
}

void VAfeCore_SetState(const VAfeCoreState *state)
{
    if (state != NULL) {
        s = *state;
    }
}
