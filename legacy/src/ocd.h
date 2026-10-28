#ifndef BMS_OCD_H
#define BMS_OCD_H

#include <stdint.h>

/*
 * One call represents one fixed-rate BMS execution tick.
 * Current sign convention: positive is charge, negative is discharge.
 * Trip and Recovery settings are nonnegative discharge-current magnitudes.
 * Therefore OCD Trip compares current <= -trip_current_magnitude_a, while
 * Recovery compares current >= -recovery_current_magnitude_a.
 * The caller owns count and Trip state so tests can reset them explicitly.
 *
 * Returns 0 for a valid step, or -1 for invalid input/configuration.
 * When all output pointers are valid, invalid input requests a fail-safe
 * discharge inhibit. A NULL output pointer returns -1 immediately because
 * the complete fail-safe output set cannot be written.
 */
int ocd_step(float pack_current_a,
             float trip_current_magnitude_a,
             float recovery_current_magnitude_a,
             uint32_t trip_delay_ticks,
             uint32_t recovery_delay_ticks,
             uint32_t count_in,
             int tripped_in,
             uint32_t *count_out,
             int *tripped_out,
             int *discharge_enable_out);

#endif
