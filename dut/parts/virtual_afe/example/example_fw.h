/*
 * Example for the platform part "virtual_afe" (dut/parts/virtual_afe): a small host firmware, made up for this
 * example. It stands for firmware under test: it reads an analog front end over I2C, decides the cell
 * over-voltage and the cell under-voltage protection itself and switches the FETs through the IC. The IC is
 * invented too (a four-cell monitor called XM4 here); example_board.c describes its registers.
 */

#ifndef EXAMPLE_FW_H
#define EXAMPLE_FW_H

#include <stdint.h>

#define FW_CELLS            4U
#define FW_MAX_IDLE_POLLS   5U      /* polls without a new conversion before the firmware gives up */

typedef struct {
    float trip_v;                   /* tripped when the cell voltage is at or beyond this level ... */
    float recovery_v;
    uint32_t trip_conversions;      /* ... for this many conversions in a row */
    uint32_t recovery_conversions;
} FwLimit;

typedef struct {
    FwLimit over_voltage;
    FwLimit under_voltage;
} FwLimits;

typedef struct {
    float cell_v[FW_CELLS];         /* the last conversion */
    float current_a;
    uint32_t over_voltage_count;
    uint32_t under_voltage_count;
    int over_voltage_tripped;
    int under_voltage_tripped;
    int no_data;                    /* 1: no conversion could be read; both FETs are requested off */
} FwState;

void Fw_Init(void);
void Fw_SetLimits(const FwLimits *limits);
void Fw_Poll(void);
const FwState *Fw_GetState(void);

/* The board under the firmware: on the MCU its I2C driver and one input pin. 0: the transfer was acknowledged. */
int Board_I2cRead(uint8_t address, uint8_t reg, uint8_t *data, uint8_t length);
int Board_I2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, uint8_t length);
int Board_AlertPin(void);

#endif
