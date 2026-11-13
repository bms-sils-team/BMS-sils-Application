/*
 * Gauge IC + host MCU example with SMBus, firmware part: driver for the gauge IC (see gauge_drv.h).
 * Internal state: one counter of failed transfers.
 */

#include "gauge_drv.h"

#include <stddef.h>

#include "board.h"

#define STATUS_BYTES    4U
#define DA_STATUS_BYTES 32U

static uint32_t s_bus_errors;

void GaugeDrv_Init(void)
{
    s_bus_errors = 0U;
}

uint32_t GaugeDrv_BusErrorCount(void)
{
    return s_bus_errors;
}

static uint32_t read_word(uint8_t command, uint16_t *value)
{
    uint16_t raw = 0U;

    if (Board_SmbusReadWord(GAUGE_SMBUS_ADDRESS, command, &raw) != BOARD_OK) {
        s_bus_errors += 1U;
        return 1U;
    }
    *value = raw;
    return 0U;
}

static uint32_t read_status(uint8_t command, uint32_t *value)
{
    uint8_t data[STATUS_BYTES] = {0U, 0U, 0U, 0U};
    uint8_t length = 0U;

    if (Board_SmbusReadBlock(GAUGE_SMBUS_ADDRESS, command, data, (uint8_t)STATUS_BYTES, &length) != BOARD_OK ||
        length != STATUS_BYTES) {
        s_bus_errors += 1U;
        return 1U;
    }
    /* DEFECT of this fixture: the four bytes of a status block are put together in the wrong order
       (the block carries the least significant byte first). */
    *value = (uint32_t)data[3] | ((uint32_t)data[2] << 8) | ((uint32_t)data[1] << 16) | ((uint32_t)data[0] << 24);
    return 0U;
}

static uint32_t read_cell_voltages(uint16_t *cell_1_mv, uint16_t *cell_2_mv)
{
    uint8_t data[DA_STATUS_BYTES];
    uint8_t length = 0U;
    uint32_t i;

    for (i = 0U; i < DA_STATUS_BYTES; ++i) {
        data[i] = 0U;
    }
    if (Board_SmbusReadBlock(GAUGE_SMBUS_ADDRESS, GAUGE_CMD_DA_STATUS_1, data, (uint8_t)DA_STATUS_BYTES, &length) != BOARD_OK ||
        length < 4U) {
        s_bus_errors += 1U;
        return 1U;
    }
    *cell_1_mv = (uint16_t)((uint32_t)data[0] | ((uint32_t)data[1] << 8));
    *cell_2_mv = (uint16_t)((uint32_t)data[2] | ((uint32_t)data[3] << 8));
    return 0U;
}

uint32_t GaugeDrv_ReadAll(GaugeData *data)
{
    uint32_t failed = 0U;
    uint16_t word = 0U;

    if (data == NULL) {
        return 1U;
    }
    failed += read_cell_voltages(&data->cell_voltage_1_mv, &data->cell_voltage_2_mv);
    if (read_word(GAUGE_CMD_CURRENT, &word) == 0U) {
        data->current_ma = (int16_t)word;
    } else {
        failed += 1U;
    }
    failed += read_word(GAUGE_CMD_TEMPERATURE, &data->temperature_dk);
    failed += read_word(GAUGE_CMD_RELATIVE_SOC, &data->relative_soc_pct);
    failed += read_status(GAUGE_CMD_SAFETY_STATUS, &data->safety_status);
    failed += read_status(GAUGE_CMD_OPERATION_STATUS, &data->operation_status);
    return failed;
}

static int write_mac(uint16_t word)
{
    if (Board_SmbusWriteWord(GAUGE_SMBUS_ADDRESS, GAUGE_CMD_MANUFACTURER_ACCESS, word) != BOARD_OK) {
        s_bus_errors += 1U;
        return BOARD_BUS_ERROR;
    }
    return BOARD_OK;
}

int GaugeDrv_EnterEmergencyFetShutdown(void)
{
    if (write_mac(GAUGE_MAC_MFC_ENABLE) != BOARD_OK) {
        return BOARD_BUS_ERROR;
    }
    return write_mac(GAUGE_MAC_MFC_FETS_OFF);
}

int GaugeDrv_ExitEmergencyFetShutdown(void)
{
    return write_mac(GAUGE_MAC_EMSHUT_EXIT);
}
