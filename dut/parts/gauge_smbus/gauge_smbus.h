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
 */

#ifndef GAUGE_SMBUS_H
#define GAUGE_SMBUS_H

#include <stdint.h>

#define GAUGE_SMBUS_OK              0
#define GAUGE_SMBUS_NO_ACKNOWLEDGE  1

/* the 7-bit address of the gauge (VGAUGE_SMBUS_ADDRESS is its 8-bit form 0x16) */
#define GAUGE_SMBUS_ADDRESS_7BIT    0x0BU

/* the bus at power-on: no block of 0x44 selected */
void GaugeSmbus_Reset(void);
int GaugeSmbus_Read(uint8_t address_7bit, uint8_t command, uint8_t *data, uint32_t size);
int GaugeSmbus_Write(uint8_t address_7bit, uint8_t command, const uint8_t *data, uint32_t size);
/* the PEC of a transfer: the bytes of its addresses and command, then its data */
uint8_t GaugeSmbus_Pec(uint8_t crc, const uint8_t *data, uint32_t length);

#endif /* GAUGE_SMBUS_H */
