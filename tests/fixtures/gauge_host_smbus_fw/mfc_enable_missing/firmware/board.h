/*
 * Gauge IC + host MCU example with SMBus (dut/examples/gauge_host_smbus), firmware part.
 *
 * The services of the board that the host firmware uses. On the real MCU they are written with the HAL
 * of the MCU vendor. In the SILS they are provided by the simulation layer (../sim/sim_board.c): an
 * SMBus transfer goes to the virtual gauge, the supply-hold pin is recorded, and the time is the tick
 * count of the simulation. The firmware itself is the same in both cases.
 */

#ifndef BOARD_H
#define BOARD_H

#include <stdint.h>

#define BOARD_OK            0
#define BOARD_BUS_ERROR     1   /* no acknowledge, a timeout or a transfer the target refused */

/* SMBus host of the MCU. `address` is the 8-bit address of the target (0x16 for the gauge). */
int Board_SmbusReadWord(uint8_t address, uint8_t command, uint16_t *value);
int Board_SmbusWriteWord(uint8_t address, uint8_t command, uint16_t value);
/* Block read: up to `capacity` data bytes are written to `data`, their number to `length`. */
int Board_SmbusReadBlock(uint8_t address, uint8_t command, uint8_t *data, uint8_t capacity, uint8_t *length);

/* Milliseconds since power-on. */
uint32_t Board_Millis(void);

/* The pin that holds the supply of the board: 1 keeps it on, 0 lets the board switch itself off. */
void Board_SetSupplyHold(int level);

#endif
