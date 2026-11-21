/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), simulation part: the board services of
 * ../firmware/board.h on the PC. This file holds no protection logic.
 */

#include "sim_board.h"

#include "board.h"
#include "virtual_afe.h"

static uint32_t s_millis;

void SimBoard_PowerOn(void)
{
    s_millis = 0U;
}

void SimBoard_AdvanceTime(uint32_t milliseconds)
{
    s_millis += milliseconds;
}

int Board_I2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, uint8_t length)
{
    return (VAfe_I2cWrite(address, reg, data, length) == VAFE_OK) ? BOARD_OK : BOARD_BUS_ERROR;
}

int Board_I2cRead(uint8_t address, uint8_t reg, uint8_t *data, uint8_t length)
{
    return (VAfe_I2cRead(address, reg, data, length) == VAFE_OK) ? BOARD_OK : BOARD_BUS_ERROR;
}

uint32_t Board_Millis(void)
{
    return s_millis;
}

void Board_SetFetOffPins(int charge_off, int discharge_off)
{
    VAfe_SetFetOffPins(charge_off, discharge_off);
}
