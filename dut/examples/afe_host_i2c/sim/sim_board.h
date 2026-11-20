/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), simulation part: the board on the PC.
 * It implements the board services of ../firmware/board.h: I2C transfers go to the virtual BQ76952, the
 * FET-off pins act on its CFETOFF and DFETOFF inputs, and the time is the tick count of the simulation.
 */

#ifndef SIM_BOARD_H
#define SIM_BOARD_H

#include <stdint.h>

/* Power-on of the board: the time starts at 0. */
void SimBoard_PowerOn(void);

/* The simulation moves the time on by one control period before every poll. */
void SimBoard_AdvanceTime(uint32_t milliseconds);

#endif
