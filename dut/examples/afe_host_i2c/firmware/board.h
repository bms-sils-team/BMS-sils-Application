/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), firmware part.
 *
 * The services of the board that the host firmware uses. On the real MCU they are written with the HAL
 * of the MCU vendor: an I2C master, a millisecond tick and two output pins. In the SILS they are provided
 * by the simulation layer (../sim/sim_board.c): an I2C transfer goes to the virtual battery monitor, the
 * pins act on its CFETOFF and DFETOFF inputs, and the time is the tick count of the simulation. The
 * firmware itself is the same in both cases.
 */

#ifndef BOARD_H
#define BOARD_H

#include <stdint.h>

#define BOARD_OK            0
#define BOARD_BUS_ERROR     1   /* no acknowledge or a timeout */

/*
 * I2C master. `address` is the 7-bit address of the target. A write sends the register address `reg`
 * and then `length` data bytes; a read sends `reg` and reads `length` bytes from there on (the target
 * increments the register address after every byte).
 */
int Board_I2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, uint8_t length);
int Board_I2cRead(uint8_t address, uint8_t reg, uint8_t *data, uint8_t length);

/* Milliseconds since power-on. */
uint32_t Board_Millis(void);

/*
 * The two MCU pins wired to the CFETOFF and DFETOFF inputs of the battery monitor. 1 holds the charge
 * (or discharge) FET off, whatever the monitor's own FET control does; 0 releases it. The host needs them
 * when the I2C bus fails, because then it cannot send FET commands.
 */
void Board_SetFetOffPins(int charge_off, int discharge_off);

#endif
