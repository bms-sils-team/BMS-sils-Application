/*
 * Gauge IC + host MCU example with SMBus (dut/examples/gauge_host_smbus), firmware part.
 *
 * The services of the board that the host firmware uses. On the real MCU they are written with the HAL
 * of the MCU vendor. In the SILS they are provided by the simulation layer (../sim/sim_board.c): an
 * SMBus transfer goes to the virtual gauge, the supply-hold pin is recorded, the time is the tick count
 * of the simulation, the inputs from outside the pack are those of the scenario, and the report the host
 * sends is recorded. The firmware itself is the same in both cases.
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

/*
 * What reaches the board from outside the pack: the requests of the system the pack is built into, and
 * whether that system is heard at all. On a real board they arrive over the system bus or on input pins.
 */
typedef struct {
    int charge_request;         /* 1: the system asks the pack to allow charging */
    int discharge_request;      /* 1: the system asks the pack to allow discharging */
    int shutdown_request;       /* 1: the system asks the pack to shut down */
    int system_heard;           /* 1: messages of the system controller arrive */
} BoardInputs;

void Board_ReadInputs(BoardInputs *inputs);

#define BOARD_POWER_RUN         0U
#define BOARD_POWER_SHUTDOWN    2U

/* What the host sends out in every control period: its report to the system and to a charger. */
typedef struct {
    uint16_t charge_voltage_mv;     /* charge voltage the pack asks of a charger; 0: do not charge */
    uint16_t charge_current_ma;     /* charge current the pack asks of a charger; 0: do not charge */
    uint16_t charge_limit_ma;       /* highest charge current the pack grants the system */
    uint16_t discharge_limit_ma;    /* highest discharge current the pack grants the system */
    uint8_t alive_counter;          /* one more with every report */
    uint8_t fault;                  /* 1: the pack reports a fault; also the level of its fault pin */
    uint8_t power_mode;             /* BOARD_POWER_RUN or BOARD_POWER_SHUTDOWN */
} BoardReport;

void Board_SendReport(const BoardReport *report);

#endif
