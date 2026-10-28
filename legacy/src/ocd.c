#include "ocd.h"

#include <float.h>
#include <stddef.h>

static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

int ocd_step(float pack_current_a,
             float trip_current_magnitude_a,
             float recovery_current_magnitude_a,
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

    if (!is_finite_float(pack_current_a) ||
        !is_finite_float(trip_current_magnitude_a) ||
        !is_finite_float(recovery_current_magnitude_a) ||
        recovery_current_magnitude_a < 0.0f ||
        trip_current_magnitude_a <= recovery_current_magnitude_a ||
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
        if (pack_current_a >= -recovery_current_magnitude_a) {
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
    } else if (pack_current_a <= -trip_current_magnitude_a) {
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
