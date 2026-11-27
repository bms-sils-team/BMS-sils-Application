/*
 * Platform part "gauge_smbus" (gauge_smbus.h describes it). Platform code, not drafted; no protection logic.
 */

#include <stddef.h>
#include <stdint.h>

#include "gauge_smbus.h"
#include "virtual_gauge.h"

#define GAUGE_SMBUS_MBA_COMMAND   0x44U
#define GAUGE_SMBUS_BLOCK_BYTES   32U
#define GAUGE_SMBUS_FRAME_BYTES   40U
#define GAUGE_SMBUS_IDLE_LEVEL    0xFFU
#define GAUGE_SMBUS_ADDR_WRITE    ((uint8_t)(VGAUGE_SMBUS_ADDRESS & 0xFEU))
#define GAUGE_SMBUS_ADDR_READ     ((uint8_t)(VGAUGE_SMBUS_ADDRESS | 0x01U))

#define GAUGE_SMBUS_SAFETY_STATUS 0x51U
#define GAUGE_SMBUS_MANUFACTURER_ACCESS 0x00U

typedef struct {
    uint8_t command;
    uint16_t value;
    uint32_t count[4];
} GaugeSmbusSubcommand;

static int s_mba_selected;
static uint16_t s_mba_subcommand;
static uint32_t s_log[256][4];
static GaugeSmbusSubcommand s_subcommands[GAUGE_SMBUS_LOG_SUBCOMMANDS];
static uint32_t s_subcommand_count;
static uint32_t s_subcommands_lost;
static int s_tap_state = GAUGE_SMBUS_TAP_NONE;
static uint32_t s_tap_status;

void GaugeSmbus_Reset(void)
{
    s_mba_selected = 0;
    s_mba_subcommand = 0U;
}

/* ------------------------------------------------------------------ bus log and tap */

void GaugeSmbus_LogClear(void)
{
    uint32_t i;
    uint32_t k;

    for (i = 0U; i < 256U; ++i) {
        for (k = 0U; k < 4U; ++k) {
            s_log[i][k] = 0U;
        }
    }
    for (i = 0U; i < GAUGE_SMBUS_LOG_SUBCOMMANDS; ++i) {
        s_subcommands[i].command = 0U;
        s_subcommands[i].value = 0U;
        for (k = 0U; k < 4U; ++k) {
            s_subcommands[i].count[k] = 0U;
        }
    }
    s_subcommand_count = 0U;
    s_subcommands_lost = 0U;
}

static int logged(uint8_t command, uint32_t kind, int result)
{
    s_log[command][kind + ((result == GAUGE_SMBUS_OK) ? 0U : 1U)] += 1U;
    return result;
}

static void log_subcommand(uint8_t command, uint16_t value, int result)
{
    uint32_t i;
    uint32_t kind = (result == GAUGE_SMBUS_OK) ? GAUGE_SMBUS_LOG_WRITE_OK : GAUGE_SMBUS_LOG_WRITE_REFUSED;

    for (i = 0U; i < s_subcommand_count; ++i) {
        if ((s_subcommands[i].command == command) && (s_subcommands[i].value == value)) {
            s_subcommands[i].count[kind] += 1U;
            return;
        }
    }
    if (s_subcommand_count >= GAUGE_SMBUS_LOG_SUBCOMMANDS) {
        ++s_subcommands_lost;
        return;
    }
    s_subcommands[s_subcommand_count].command = command;
    s_subcommands[s_subcommand_count].value = value;
    s_subcommands[s_subcommand_count].count[kind] = 1U;
    ++s_subcommand_count;
}

uint32_t GaugeSmbus_LogCount(uint8_t command, uint32_t kind)
{
    return (kind < 4U) ? s_log[command][kind] : 0U;
}

uint32_t GaugeSmbus_LogSubcommands(void)
{
    return s_subcommand_count;
}

uint8_t GaugeSmbus_LogSubcommandCommand(uint32_t index)
{
    return (index < s_subcommand_count) ? s_subcommands[index].command : 0U;
}

uint16_t GaugeSmbus_LogSubcommandValue(uint32_t index)
{
    return (index < s_subcommand_count) ? s_subcommands[index].value : 0U;
}

uint32_t GaugeSmbus_LogSubcommandCount(uint32_t index, uint32_t kind)
{
    return ((index < s_subcommand_count) && (kind < 4U)) ? s_subcommands[index].count[kind] : 0U;
}

uint32_t GaugeSmbus_LogSubcommandsLost(void)
{
    return s_subcommands_lost;
}

void GaugeSmbus_TapClear(void)
{
    s_tap_state = GAUGE_SMBUS_TAP_NONE;
    s_tap_status = 0U;
}

int GaugeSmbus_TapSafetyStatus(uint32_t *status)
{
    if ((status != NULL) && (s_tap_state == GAUGE_SMBUS_TAP_READ)) {
        *status = s_tap_status;
    }
    return s_tap_state;
}

uint8_t GaugeSmbus_Pec(uint8_t crc, const uint8_t *data, uint32_t length)
{
    uint8_t value = crc;
    uint32_t i;
    uint32_t bit;

    if (data == NULL) {
        return value;
    }
    for (i = 0U; i < length; ++i) {
        value = (uint8_t)(value ^ data[i]);
        for (bit = 0U; bit < 8U; ++bit) {
            if ((value & 0x80U) != 0U) {
                value = (uint8_t)((((uint32_t)value) << 1) ^ 0x07U);
            } else {
                value = (uint8_t)(((uint32_t)value) << 1);
            }
        }
    }
    return value;
}

static int is_block_command(uint8_t command)
{
    return ((command == 0x51U) || (command == 0x53U) || (command == 0x54U) ||
            (command == 0x56U) || (command == 0x71U) || (command == 0x72U)) ? 1 : 0;
}

static int is_mba_block(uint16_t subcommand)
{
    return ((subcommand == 0x0071U) || (subcommand == 0x0072U)) ? 1 : 0;
}

static int read_frame(uint8_t command, uint8_t *data, uint32_t size);

int GaugeSmbus_Read(uint8_t address_7bit, uint8_t command, uint8_t *data, uint32_t size)
{
    uint8_t block[GAUGE_SMBUS_BLOCK_BYTES];
    uint8_t block_length = 0U;
    int result;

    if (address_7bit != GAUGE_SMBUS_ADDRESS_7BIT) {
        return GAUGE_SMBUS_NO_ACKNOWLEDGE;
    }
    result = logged(command, GAUGE_SMBUS_LOG_READ_OK, read_frame(command, data, size));
    if (command == GAUGE_SMBUS_SAFETY_STATUS) {
        if ((result == GAUGE_SMBUS_OK) &&
            (VGauge_ReadBlock(command, block, (uint8_t)GAUGE_SMBUS_BLOCK_BYTES, &block_length) == VGAUGE_OK) &&
            (block_length >= 4U)) {
            s_tap_status = (uint32_t)block[0] | ((uint32_t)block[1] << 8) | ((uint32_t)block[2] << 16) |
                           ((uint32_t)block[3] << 24);
            s_tap_state = GAUGE_SMBUS_TAP_READ;
        } else {
            s_tap_state = GAUGE_SMBUS_TAP_REFUSED;
        }
    }
    return result;
}

static int read_frame(uint8_t command, uint8_t *data, uint32_t size)
{
    uint8_t frame[GAUGE_SMBUS_FRAME_BYTES];
    uint8_t block[GAUGE_SMBUS_BLOCK_BYTES];
    uint8_t header[3];
    uint8_t block_length = 0U;
    uint16_t word = 0U;
    uint32_t frame_length;
    uint32_t i;

    if (data == NULL) {
        return GAUGE_SMBUS_NO_ACKNOWLEDGE;
    }

    if (command == GAUGE_SMBUS_MBA_COMMAND) {
        if (s_mba_selected == 0) {
            return GAUGE_SMBUS_NO_ACKNOWLEDGE;
        }
        if (VGauge_ReadBlock((uint8_t)s_mba_subcommand, block, (uint8_t)GAUGE_SMBUS_BLOCK_BYTES, &block_length) !=
            VGAUGE_OK) {
            return GAUGE_SMBUS_NO_ACKNOWLEDGE;
        }
        if (block_length > GAUGE_SMBUS_BLOCK_BYTES) {
            block_length = (uint8_t)GAUGE_SMBUS_BLOCK_BYTES;
        }
        frame[0] = (uint8_t)(block_length + 2U);
        frame[1] = (uint8_t)(s_mba_subcommand & 0xFFU);
        frame[2] = (uint8_t)((s_mba_subcommand >> 8) & 0xFFU);
        for (i = 0U; i < (uint32_t)block_length; ++i) {
            frame[3U + i] = block[i];
        }
        frame_length = 3U + (uint32_t)block_length;
    } else if (is_block_command(command) != 0) {
        if (VGauge_ReadBlock(command, block, (uint8_t)GAUGE_SMBUS_BLOCK_BYTES, &block_length) != VGAUGE_OK) {
            return GAUGE_SMBUS_NO_ACKNOWLEDGE;
        }
        if (block_length > GAUGE_SMBUS_BLOCK_BYTES) {
            block_length = (uint8_t)GAUGE_SMBUS_BLOCK_BYTES;
        }
        frame[0] = block_length;
        for (i = 0U; i < (uint32_t)block_length; ++i) {
            frame[1U + i] = block[i];
        }
        frame_length = 1U + (uint32_t)block_length;
    } else {
        if (VGauge_ReadWord(command, &word) != VGAUGE_OK) {
            return GAUGE_SMBUS_NO_ACKNOWLEDGE;
        }
        frame[0] = (uint8_t)(word & 0xFFU);
        frame[1] = (uint8_t)((word >> 8) & 0xFFU);
        frame_length = 2U;
    }

    header[0] = GAUGE_SMBUS_ADDR_WRITE;
    header[1] = command;
    header[2] = GAUGE_SMBUS_ADDR_READ;
    frame[frame_length] = GaugeSmbus_Pec(GaugeSmbus_Pec(0U, header, 3U), frame, frame_length);
    frame_length++;

    for (i = 0U; i < size; ++i) {
        data[i] = (i < frame_length) ? frame[i] : (uint8_t)GAUGE_SMBUS_IDLE_LEVEL;
    }
    return GAUGE_SMBUS_OK;
}

static int write_frame(uint8_t command, const uint8_t *data, uint32_t size);

int GaugeSmbus_Write(uint8_t address_7bit, uint8_t command, const uint8_t *data, uint32_t size)
{
    int result;

    if (address_7bit != GAUGE_SMBUS_ADDRESS_7BIT) {
        return GAUGE_SMBUS_NO_ACKNOWLEDGE;
    }
    result = logged(command, GAUGE_SMBUS_LOG_WRITE_OK, write_frame(command, data, size));
    if ((data != NULL) && (command == GAUGE_SMBUS_MBA_COMMAND) && (size >= 3U)) {
        log_subcommand(command, (uint16_t)((uint16_t)data[1] | (uint16_t)((uint16_t)data[2] << 8)), result);
    } else if ((data != NULL) && (command == GAUGE_SMBUS_MANUFACTURER_ACCESS) && (size >= 2U)) {
        log_subcommand(command, (uint16_t)((uint16_t)data[0] | (uint16_t)((uint16_t)data[1] << 8)), result);
    } else {
        /* no subcommand to count */
    }
    return result;
}

static int write_frame(uint8_t command, const uint8_t *data, uint32_t size)
{
    uint8_t header[2];
    uint8_t block[GAUGE_SMBUS_BLOCK_BYTES];
    uint8_t block_length = 0U;
    uint16_t value;
    uint16_t subcommand;

    if (data == NULL) {
        return GAUGE_SMBUS_NO_ACKNOWLEDGE;
    }
    header[0] = GAUGE_SMBUS_ADDR_WRITE;
    header[1] = command;

    if (command == GAUGE_SMBUS_MBA_COMMAND) {
        /* [count = 2][subcommand low][subcommand high] (+ PEC) */
        if ((size < 3U) || (data[0] != 2U)) {
            return GAUGE_SMBUS_NO_ACKNOWLEDGE;
        }
        if ((size >= 4U) && (data[3] != GaugeSmbus_Pec(GaugeSmbus_Pec(0U, header, 2U), data, 3U))) {
            return GAUGE_SMBUS_NO_ACKNOWLEDGE;
        }
        subcommand = (uint16_t)((uint16_t)data[1] | (uint16_t)((uint16_t)data[2] << 8));
        if (is_mba_block(subcommand) == 0) {
            return GAUGE_SMBUS_NO_ACKNOWLEDGE;
        }
        /* acknowledged only while the gauge answers that block in this tick */
        if (VGauge_ReadBlock((uint8_t)subcommand, block, (uint8_t)GAUGE_SMBUS_BLOCK_BYTES, &block_length) !=
            VGAUGE_OK) {
            return GAUGE_SMBUS_NO_ACKNOWLEDGE;
        }
        s_mba_subcommand = subcommand;
        s_mba_selected = 1;
        return GAUGE_SMBUS_OK;
    }

    if (size < 2U) {
        return GAUGE_SMBUS_NO_ACKNOWLEDGE;
    }
    if ((size >= 3U) && (data[2] != GaugeSmbus_Pec(GaugeSmbus_Pec(0U, header, 2U), data, 2U))) {
        return GAUGE_SMBUS_NO_ACKNOWLEDGE;
    }
    value = (uint16_t)((uint16_t)data[0] | (uint16_t)((uint16_t)data[1] << 8));
    return (VGauge_WriteWord(command, value) == VGAUGE_OK) ? GAUGE_SMBUS_OK : GAUGE_SMBUS_NO_ACKNOWLEDGE;
}
