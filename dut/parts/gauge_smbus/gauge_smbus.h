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
 *
 * Tap of the measurement registers (2026-11-28): since GaugeSmbus_TapClear, the last read of every word command and
 * of the blocks DAStatus1 (0x71) and DAStatus2 (0x72), directly or through ManufacturerBlockAccess 0x44: the bytes
 * the firmware took, or that the read was refused. For a block through 0x44 a selection that is refused counts as a
 * refused read of that block, and so does a refused read of 0x44 after a selection of the block was asked for. A
 * read of a word that takes fewer than its two bytes is not tapped. Every tapped read gets a number that counts up,
 * so that an adapter can tell which of two registers the firmware read last. An adapter reads the tap to hand the
 * platform the values the firmware has (the telemetry entry of the contract). The tap changes nothing on the bus.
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

/* the commands of the measurement registers an adapter asks the tap for, and the two blocks it holds */
#define GAUGE_SMBUS_TEMPERATURE         0x08U   /* word, 0.1 K */
#define GAUGE_SMBUS_CURRENT             0x0AU   /* word, mA, signed, + charge */
#define GAUGE_SMBUS_RELATIVE_SOC        0x0DU   /* word, percent */
#define GAUGE_SMBUS_DA_STATUS_1         0x71U   /* block: the cell voltages in mV come first, two bytes each */
#define GAUGE_SMBUS_DA_STATUS_2         0x72U   /* block: temperatures in 0.1 K, two bytes each */
#define GAUGE_SMBUS_TAP_BLOCK_BYTES     32U     /* a buffer of this size takes every byte of a tapped block */

/* The last read of a word command (any command that is no block and not 0x44): GAUGE_SMBUS_TAP_NONE, _REFUSED, or
   _READ with the word in *value. *order: the number of that read, higher for a later one, 0 without one. value and
   order may be NULL. */
int GaugeSmbus_TapWord(uint8_t command, uint16_t *value, uint32_t *order);
/* The last read of DAStatus1 or DAStatus2, directly or through 0x44: _READ with the data bytes the firmware took in
   data (at most size of them; the count byte, the subcommand and the PEC are no data) and their number in *length;
   _REFUSED and _NONE give *length 0. GAUGE_SMBUS_TAP_NONE for any other block. data, length and order may be NULL. */
int GaugeSmbus_TapBlock(uint8_t block, uint8_t *data, uint32_t size, uint32_t *length, uint32_t *order);

#endif /* GAUGE_SMBUS_H */
