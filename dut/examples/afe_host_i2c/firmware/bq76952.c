/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), firmware part: the BQ76952 driver.
 * The transfer rules are described in bq76952.h.
 */

#include "bq76952.h"

#include "board.h"

static uint16_t word_of(const uint8_t bytes[2])
{
    return (uint16_t)((uint16_t)bytes[0] | (uint16_t)((uint16_t)bytes[1] << 8));
}

int Bq76952_ReadWord(uint8_t command, uint16_t *value)
{
    uint8_t bytes[2];

    if (Board_I2cRead(BQ76952_I2C_ADDRESS, command, bytes, 2U) != BOARD_OK) {
        return BQ76952_ERROR;
    }
    *value = word_of(bytes);
    return BQ76952_OK;
}

int Bq76952_ReadByte(uint8_t command, uint8_t *value)
{
    return (Board_I2cRead(BQ76952_I2C_ADDRESS, command, value, 1U) == BOARD_OK) ? BQ76952_OK : BQ76952_ERROR;
}

int Bq76952_ReadCellVoltages(uint8_t cells, int16_t millivolts[])
{
    uint8_t bytes[32];
    uint8_t i;

    if (cells == 0U || cells > 16U) {
        return BQ76952_ERROR;
    }
    if (Board_I2cRead(BQ76952_I2C_ADDRESS, BQ76952_CMD_CELL1_VOLTAGE, bytes, (uint8_t)(2U * cells)) != BOARD_OK) {
        return BQ76952_ERROR;
    }
    for (i = 0U; i < cells; ++i) {
        millivolts[i] = (int16_t)word_of(&bytes[2U * i]);
    }
    return BQ76952_OK;
}

int Bq76952_Subcommand(uint16_t subcommand)
{
    uint8_t bytes[2];

    bytes[0] = (uint8_t)(subcommand & 0xFFU);
    bytes[1] = (uint8_t)(subcommand >> 8);
    return (Board_I2cWrite(BQ76952_I2C_ADDRESS, BQ76952_CMD_SUBCOMMAND, bytes, 2U) == BOARD_OK) ? BQ76952_OK
                                                                                                 : BQ76952_ERROR;
}

int Bq76952_SubcommandReadWord(uint16_t subcommand, uint16_t *value)
{
    uint16_t echo = 0U;

    if (Bq76952_Subcommand(subcommand) != BQ76952_OK) {
        return BQ76952_ERROR;
    }
    /* 0x3E/0x3F read back the subcommand once its response is in the transfer buffer (SLUUBY2B page 13). */
    if (Bq76952_ReadWord(BQ76952_CMD_SUBCOMMAND, &echo) != BQ76952_OK || echo != subcommand) {
        return BQ76952_ERROR;
    }
    return Bq76952_ReadWord(BQ76952_CMD_TRANSFER_BUFFER, value);
}

int Bq76952_WriteByte(uint16_t subcommand_or_address, uint8_t value)
{
    uint8_t bytes[3];
    uint8_t tail[2];
    uint32_t sum;

    bytes[0] = (uint8_t)(subcommand_or_address & 0xFFU);
    bytes[1] = (uint8_t)(subcommand_or_address >> 8);
    bytes[2] = value;               /* lands at 0x40, the start of the transfer buffer */
    sum = (uint32_t)bytes[0] + (uint32_t)bytes[1] + (uint32_t)bytes[2];
    tail[0] = (uint8_t)(~sum & 0xFFU);
    tail[1] = 5U;                   /* 0x3E, 0x3F, one data byte, 0x60, 0x61 */
    if (Board_I2cWrite(BQ76952_I2C_ADDRESS, BQ76952_CMD_SUBCOMMAND, bytes, 3U) != BOARD_OK) {
        return BQ76952_ERROR;
    }
    return (Board_I2cWrite(BQ76952_I2C_ADDRESS, BQ76952_CMD_CHECKSUM_LENGTH, tail, 2U) == BOARD_OK) ? BQ76952_OK
                                                                                                   : BQ76952_ERROR;
}
