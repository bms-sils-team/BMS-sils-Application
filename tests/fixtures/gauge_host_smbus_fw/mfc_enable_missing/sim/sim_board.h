/*
 * Gauge IC + host MCU example with SMBus, simulation part: the board around the host MCU.
 *
 * sim_board.c provides the services the firmware asks of its board (../firmware/board.h): an SMBus
 * transfer goes to the virtual gauge, the time is the simulated time, the supply-hold pin is recorded, the
 * inputs from outside the pack are those the simulation was given, and the report of the host is
 * recorded. This header is what the simulation itself needs from the board.
 */

#ifndef SIM_BOARD_H
#define SIM_BOARD_H

#include <stdint.h>

#include "board.h"

/* Power-on: time 0, the supply-hold pin low, counters cleared, the inputs those of a pack that runs on
   its own (the system allows charging and discharging, asks for no shutdown and is heard). */
void SimBoard_PowerOn(void);

/* Lets the simulated time pass: a new control period begins. */
void SimBoard_AdvanceTime(uint32_t milliseconds);

/* What reaches the board from outside the pack, until it is set again. */
void SimBoard_SetInputs(const BoardInputs *inputs);

/* The last report the host sent, and whether it sent one in the control period that is running. */
const BoardReport *SimBoard_LastReport(void);
int SimBoard_ReportSentInThisPeriod(void);

/* Level of the supply-hold pin: 0 means the host MCU has let its supply go. */
int SimBoard_SupplyHold(void);

/* SMBus transfers since power-on, and how many of them were not acknowledged. */
uint32_t SimBoard_Transfers(void);
uint32_t SimBoard_FailedTransfers(void);

#endif
