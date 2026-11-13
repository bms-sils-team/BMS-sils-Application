/*
 * Gauge IC + host MCU example with SMBus, simulation part: the board around the host MCU (see
 * sim_board.h). It implements ../firmware/board.h for the PC. The only device on the simulated SMBus is
 * the virtual gauge; a transfer to another address is not acknowledged.
 */

#include "sim_board.h"

#include "board.h"
#include "virtual_gauge.h"

static uint32_t s_now_ms;
static int s_supply_hold;
static uint32_t s_transfers;
static uint32_t s_failed_transfers;

void SimBoard_PowerOn(void)
{
    s_now_ms = 0U;
    s_supply_hold = 0;
    s_transfers = 0U;
    s_failed_transfers = 0U;
}

void SimBoard_AdvanceTime(uint32_t milliseconds)
{
    s_now_ms += milliseconds;
}

int SimBoard_SupplyHold(void)
{
    return s_supply_hold;
}

uint32_t SimBoard_Transfers(void)
{
    return s_transfers;
}

uint32_t SimBoard_FailedTransfers(void)
{
    return s_failed_transfers;
}

/* One transfer on the bus: counts it and turns the answer of the target into the result of the board. */
static int transfer_result(uint8_t address, int target_result)
{
    s_transfers += 1U;
    if (address != VGAUGE_SMBUS_ADDRESS || target_result != VGAUGE_OK) {
        s_failed_transfers += 1U;
        return BOARD_BUS_ERROR;
    }
    return BOARD_OK;
}

int Board_SmbusReadWord(uint8_t address, uint8_t command, uint16_t *value)
{
    int answer = VGAUGE_NO_ACKNOWLEDGE;

    if (address == VGAUGE_SMBUS_ADDRESS) {
        answer = VGauge_ReadWord(command, value);
    }
    return transfer_result(address, answer);
}

int Board_SmbusWriteWord(uint8_t address, uint8_t command, uint16_t value)
{
    int answer = VGAUGE_NO_ACKNOWLEDGE;

    if (address == VGAUGE_SMBUS_ADDRESS) {
        answer = VGauge_WriteWord(command, value);
    }
    return transfer_result(address, answer);
}

int Board_SmbusReadBlock(uint8_t address, uint8_t command, uint8_t *data, uint8_t capacity, uint8_t *length)
{
    int answer = VGAUGE_NO_ACKNOWLEDGE;

    if (address == VGAUGE_SMBUS_ADDRESS) {
        answer = VGauge_ReadBlock(command, data, capacity, length);
    }
    return transfer_result(address, answer);
}

uint32_t Board_Millis(void)
{
    return s_now_ms;
}

void Board_SetSupplyHold(int level)
{
    s_supply_hold = (level != 0) ? 1 : 0;
}
