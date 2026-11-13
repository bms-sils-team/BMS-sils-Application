/*
 * Gauge IC + host MCU example, part 1 of 3: model of the gauge IC (see gauge_ic.h). Not firmware under
 * test. Pure C, no HAL, no state of its own.
 *
 * Tick semantics of a protection: it trips on the N-th consecutive tick on which its condition holds
 * (inclusive comparison) and recovers on the M-th consecutive tick on which its recovery condition
 * holds; the counter restarts on any tick on which the condition does not hold.
 */

#include "gauge_ic.h"

#include <float.h>
#include <stddef.h>

/* 1: trips at or above the threshold (COV, OCC, OT), 0: at or below it (CUV, OCD, UT). */
static const int PROTECTION_IS_HIGH[GAUGE_PROTECTIONS] = {1, 0, 1, 0, 1, 0};
/* +1: both thresholds must be >= 0, -1: both <= 0 (discharge current), 0: any sign (temperatures). */
static const int PROTECTION_SIGN[GAUGE_PROTECTIONS] = {1, 1, 1, -1, 0, 0};

static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

static int setting_is_valid(const GaugeProtectionSetting *s, int high, int sign)
{
    if (!is_finite_float(s->trip) || !is_finite_float(s->recovery)) {
        return 0;
    }
    if (s->trip_ticks == 0U || s->recovery_ticks == 0U) {
        return 0;
    }
    if (high != 0) {
        if (!(s->trip > s->recovery)) {
            return 0;
        }
    } else {
        if (!(s->recovery > s->trip)) {
            return 0;
        }
    }
    if (sign > 0 && (s->trip < 0.0f || s->recovery < 0.0f)) {
        return 0;
    }
    if (sign < 0 && (s->trip > 0.0f || s->recovery > 0.0f)) {
        return 0;
    }
    return 1;
}

static int state_is_valid(uint32_t count, int32_t tripped, const GaugeProtectionSetting *s)
{
    if (tripped != 0 && tripped != 1) {
        return 0;
    }
    if (tripped == 0) {
        return count < s->trip_ticks;
    }
    return count < s->recovery_ticks;
}

static int pack_values_are_plausible(const GaugePackValues *p)
{
    return is_finite_float(p->max_cell_voltage_v) &&
           is_finite_float(p->min_cell_voltage_v) &&
           is_finite_float(p->current_a) &&
           is_finite_float(p->temperature_c) &&
           p->max_cell_voltage_v >= 0.0f &&
           p->min_cell_voltage_v >= 0.0f &&
           p->max_cell_voltage_v >= p->min_cell_voltage_v &&
           p->temperature_c >= GAUGE_TEMP_MIN_C &&
           p->temperature_c <= GAUGE_TEMP_MAX_C;
}

static void update_protection(float x, const GaugeProtectionSetting *s, int high,
                              uint32_t count_in, int32_t tripped_in,
                              uint32_t *count_out, int32_t *tripped_out)
{
    uint32_t count = count_in;
    int32_t tripped = tripped_in;
    int holds;

    if (tripped != 0) {
        holds = (high != 0) ? (x <= s->recovery) : (x >= s->recovery);
        if (holds) {
            ++count;
            if (count >= s->recovery_ticks) {
                count = 0U;
                tripped = 0;
            }
        } else {
            count = 0U;
        }
    } else {
        holds = (high != 0) ? (x >= s->trip) : (x <= s->trip);
        if (holds) {
            ++count;
            if (count >= s->trip_ticks) {
                count = 0U;
                tripped = 1;
            }
        } else {
            count = 0U;
        }
    }

    *count_out = count;
    *tripped_out = tripped;
}

void GaugeIc_Step(const GaugeSettings *settings,
                  const GaugePackValues *pack,
                  const GaugeState *state_in,
                  GaugeState *state_out,
                  GaugeReadings *readings)
{
    float x[GAUGE_PROTECTIONS];
    uint32_t safety = 0UL;
    uint32_t operation = 0UL;
    uint32_t i;
    int valid;
    int charging;
    int temperature_fault;

    if (settings == NULL || pack == NULL || state_in == NULL ||
        state_out == NULL || readings == NULL) {
        return;
    }

    readings->max_cell_voltage_v = pack->max_cell_voltage_v;
    readings->min_cell_voltage_v = pack->min_cell_voltage_v;
    readings->current_a = pack->current_a;
    readings->temperature_c = pack->temperature_c;

    valid = pack_values_are_plausible(pack);
    for (i = 0U; i < GAUGE_PROTECTIONS; ++i) {
        valid = valid &&
                setting_is_valid(&settings->protection[i], PROTECTION_IS_HIGH[i], PROTECTION_SIGN[i]) &&
                state_is_valid(state_in->count[i], state_in->tripped[i], &settings->protection[i]);
    }
    if (!valid) {
        /* Safe state of the gauge: it cannot measure or cannot trust its settings. */
        for (i = 0U; i < GAUGE_PROTECTIONS; ++i) {
            state_out->count[i] = 0U;
            state_out->tripped[i] = 1;
        }
        readings->safety_status = GAUGE_SAFETY_ALL;
        readings->operation_status = GAUGE_OP_XCHG | GAUGE_OP_XDSG;
        readings->data_valid = 0;
        return;
    }

    x[GAUGE_COV] = pack->max_cell_voltage_v;
    x[GAUGE_CUV] = pack->min_cell_voltage_v;
    x[GAUGE_OCC] = pack->current_a;
    x[GAUGE_OCD] = pack->current_a;
    x[GAUGE_OT] = pack->temperature_c;
    x[GAUGE_UT] = pack->temperature_c;

    for (i = 0U; i < GAUGE_PROTECTIONS; ++i) {
        update_protection(x[i], &settings->protection[i], PROTECTION_IS_HIGH[i],
                          state_in->count[i], state_in->tripped[i],
                          &state_out->count[i], &state_out->tripped[i]);
        if (state_out->tripped[i] != 0) {
            safety |= GAUGE_SAFETY_BIT(i);
        }
    }

    /*
     * FET handling of the gauge. Voltage and current protections disable their own direction. A
     * temperature protection disables the direction in use: charging while charge current flows,
     * discharging otherwise. The other direction is left to the host.
     */
    charging = (pack->current_a > 0.0f) ? 1 : 0;
    temperature_fault =
        ((safety & (GAUGE_SAFETY_BIT(GAUGE_OT) | GAUGE_SAFETY_BIT(GAUGE_UT))) != 0UL) ? 1 : 0;
    if ((safety & (GAUGE_SAFETY_BIT(GAUGE_COV) | GAUGE_SAFETY_BIT(GAUGE_OCC))) != 0UL ||
        (temperature_fault != 0 && charging != 0)) {
        operation |= GAUGE_OP_XCHG;
    }
    if ((safety & (GAUGE_SAFETY_BIT(GAUGE_CUV) | GAUGE_SAFETY_BIT(GAUGE_OCD))) != 0UL ||
        (temperature_fault != 0 && charging == 0)) {
        operation |= GAUGE_OP_XDSG;
    }

    readings->safety_status = safety;
    readings->operation_status = operation;
    readings->data_valid = 1;
}
