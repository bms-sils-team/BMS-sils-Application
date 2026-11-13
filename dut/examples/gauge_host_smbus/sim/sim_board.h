/*
 * Gauge IC + host MCU example with SMBus, simulation part: the board around the host MCU.
 *
 * sim_board.c provides the services the firmware asks of its board (../firmware/board.h): an SMBus
 * transfer goes to the virtual gauge, the time is the simulated time, and the supply-hold pin is
 * recorded. This header is what the simulation itself needs from the board.
 */

#ifndef SIM_BOARD_H
#define SIM_BOARD_H

#include <stdint.h>

/* Power-on: time 0, the supply-hold pin low, counters cleared. */
void SimBoard_PowerOn(void);

/* Lets the simulated time pass. */
void SimBoard_AdvanceTime(uint32_t milliseconds);

/* Level of the supply-hold pin: 0 means the host MCU has let its supply go. */
int SimBoard_SupplyHold(void);

/* SMBus transfers since power-on, and how many of them were not acknowledged. */
uint32_t SimBoard_Transfers(void);
uint32_t SimBoard_FailedTransfers(void);

#endif
