#include "cuv.h"

#include <float.h>
#include <stddef.h>

static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

int cuv_step(float group_voltage_v,
             float trip_voltage_v,
             float recovery_voltage_v,
             uint32_t trip_delay_ticks,
             uint32_t recovery_delay_ticks,
             uint32_t count_in,
             int tripped_in,
             uint32_t *count_out,
             int *tripped_out,
             int *discharge_enable_out)
{
    uint32_t count;
    int tripped;

    if (count_out == NULL || tripped_out == NULL ||
        discharge_enable_out == NULL) {
        return -1;
    }

    if (!is_finite_float(group_voltage_v) ||
        !is_finite_float(trip_voltage_v) ||
        !is_finite_float(recovery_voltage_v) ||
        group_voltage_v < 0.0f ||
        trip_voltage_v < 0.0f ||
        recovery_voltage_v <= trip_voltage_v ||
        trip_delay_ticks == 0U ||
        recovery_delay_ticks == 0U ||
        (tripped_in != 0 && tripped_in != 1) ||
        (tripped_in == 0 && count_in >= trip_delay_ticks) ||
        (tripped_in == 1 && count_in >= recovery_delay_ticks)) {
        *count_out = 0U;
        *tripped_out = 1;
        *discharge_enable_out = 0;
        return -1;
    }

    count = count_in;
    tripped = tripped_in;

    if (tripped != 0) {
        /* Recovery must remain qualified continuously before clearing Trip. */
        if (group_voltage_v >= recovery_voltage_v) {
            if (count < recovery_delay_ticks) {
                ++count;
            }
            if (count >= recovery_delay_ticks) {
                count = 0U;
                tripped = 0;
            }
        } else {
            count = 0U;
        }
    } else if (group_voltage_v <= trip_voltage_v) {
        if (count < trip_delay_ticks) {
            ++count;
        }
        if (count >= trip_delay_ticks) {
            count = 0U;
            tripped = 1;
        }
    } else {
        count = 0U;
    }

    *count_out = count;
    *tripped_out = tripped;
    *discharge_enable_out = (tripped == 0) ? 1 : 0;
    return 0;
}
