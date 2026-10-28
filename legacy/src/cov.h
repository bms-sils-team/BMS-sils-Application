#ifndef BMS_COV_H
#define BMS_COV_H

#include <stdint.h>

/*
 * One call represents one fixed-rate BMS execution tick.
 * The caller owns the state so that tests and Simulink can reset it explicitly.
 * The inputs are the voltage of one measured series group, not four separate
 * voltages for the four cells connected in parallel in a 1S4P module.
 * count_in/count_out is reused by state: it counts consecutive Trip samples
 * while tripped_in is 0, and consecutive Recovery samples while it is 1.
 *
 * Returns 0 for a valid step, or -1 for invalid input/configuration.
 * When all output pointers are valid, invalid input requests a fail-safe
 * charge inhibit. A NULL output pointer returns -1 immediately because the
 * complete fail-safe output set cannot be written.
 */
int cov_step(float group_voltage_v,
             float trip_voltage_v,
             float recovery_voltage_v,
             uint32_t trip_delay_ticks,
             uint32_t recovery_delay_ticks,
             uint32_t count_in,
             int tripped_in,
             uint32_t *count_out,
             int *tripped_out,
             int *charge_enable_out);

#endif
