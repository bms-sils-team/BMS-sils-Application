/*
 * Platform part "gauge_smbus": the bytes of an SMBus transfer to the virtual gauge of the platform
 * (platform part "virtual_gauge", dut/examples/gauge_host_smbus/sim/virtual_gauge.h).
 *
 * The stand-in of an I2C "memory" transfer of a vendor library (the memory address is the SMBus command) gives its
 * 7-bit device address, the command and the bytes to these two functions. They frame the data the way a gauge of the
 * TI BQ41Z50 family answers on the bus; the data are the gauge's own, and this part answers no register itself and
 * holds no protection logic.
 *
 *   Read of a word                     low byte, high byte, PEC
 *   Read of a block (0x51 SafetyStatus, 0x53 PFStatus, 0x54 OperationStatus, 0x56 GaugingStatus,
 *                    0x71 DAStatus1, 0x72 DAStatus2)
 *                                      count, data, PEC
 *   Write of 0x44 ManufacturerBlockAccess [2, subcommand low, subcommand high] (+ PEC) for the blocks 0x0071 and
 *                                      0x0072 selects that block; the next read of 0x44 gives
 *                                      count + 2, subcommand low, subcommand high, data, PEC
 *   Write of a word                    low byte, high byte (+ PEC)
 *
 * PEC is the SMBus CRC-8 (polynomial 0x07) over the address and command bytes of the transfer and its data. A read
 * gives exactly the bytes asked for: the frame, then 0xFF for every byte beyond it. A write with a PEC that does
 * not match, a transfer at another address, a command the gauge does not acknowledge in this tick, and a read of
 * 0x44 before a selection are not acknowledged.
 *
 * Bus log (2026-11-27): every transfer at the gauge's address is counted per command, as an acknowledged or a
 * refused read or write; a selection of 0x44 and a word written to ManufacturerAccess 0x00 are also counted per
 * subcommand (at most GAUGE_SMBUS_LOG_SUBCOMMANDS different ones). A probe reads the log to tell which commands the
 * firmware sends that the virtual gauge does not answer. The log changes nothing on the bus.
 *
 * Bus tap (2026-11-27): the last read of SafetyStatus (0x51) since GaugeSmbus_TapClear, acknowledged with its four
 * bytes, or refused. An adapter reads it to report what the firmware itself last read from the gauge.
 */

#ifndef GAUGE_SMBUS_H
#define GAUGE_SMBUS_H

#include <stdint.h>

#define GAUGE_SMBUS_OK              0
#define GAUGE_SMBUS_NO_ACKNOWLEDGE  1

/* the 7-bit address of the gauge (VGAUGE_SMBUS_ADDRESS is its 8-bit form 0x16) */
#define GAUGE_SMBUS_ADDRESS_7BIT    0x0BU

#define GAUGE_SMBUS_LOG_READ_OK         0U
#define GAUGE_SMBUS_LOG_READ_REFUSED    1U
#define GAUGE_SMBUS_LOG_WRITE_OK        2U
#define GAUGE_SMBUS_LOG_WRITE_REFUSED   3U
#define GAUGE_SMBUS_LOG_SUBCOMMANDS     32U

#define GAUGE_SMBUS_TAP_NONE            (-1)
#define GAUGE_SMBUS_TAP_REFUSED         0
#define GAUGE_SMBUS_TAP_READ            1

/* the bus at power-on: no block of 0x44 selected; the log and the tap are not cleared */
void GaugeSmbus_Reset(void);
int GaugeSmbus_Read(uint8_t address_7bit, uint8_t command, uint8_t *data, uint32_t size);
int GaugeSmbus_Write(uint8_t address_7bit, uint8_t command, const uint8_t *data, uint32_t size);
/* the PEC of a transfer: the bytes of its addresses and command, then its data */
uint8_t GaugeSmbus_Pec(uint8_t crc, const uint8_t *data, uint32_t length);

void GaugeSmbus_LogClear(void);
uint32_t GaugeSmbus_LogCount(uint8_t command, uint32_t kind);
/* the subcommands seen, in the order they first came: 0x44 selections and words written to 0x00 */
uint32_t GaugeSmbus_LogSubcommands(void);
uint8_t GaugeSmbus_LogSubcommandCommand(uint32_t index);
uint16_t GaugeSmbus_LogSubcommandValue(uint32_t index);
uint32_t GaugeSmbus_LogSubcommandCount(uint32_t index, uint32_t kind);
uint32_t GaugeSmbus_LogSubcommandsLost(void);

void GaugeSmbus_TapClear(void);
/* GAUGE_SMBUS_TAP_NONE (no read since the clear), _REFUSED, or _READ with the four bytes in *status */
int GaugeSmbus_TapSafetyStatus(uint32_t *status);

#endif /* GAUGE_SMBUS_H */
