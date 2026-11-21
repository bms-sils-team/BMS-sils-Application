/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), firmware part: a driver for the
 * battery monitor TI BQ76952, the part of it this host uses.
 *
 * Command codes, data memory addresses, units, bit positions and the transfer rules are those of the
 * BQ76952 Technical Reference Manual (TI SLUUBY2B, revised May 2022). The addresses agree with the
 * register header of the LibreSolar bms-firmware driver for the BQ769x2 family (Apache-2.0), which was
 * read as a cross-check; no code of it is used here.
 *
 * Direct commands are read as little-endian words. Subcommands are written to 0x3E/0x3F; a subcommand
 * with data, and a data memory write, put the data into the transfer buffer at 0x40 and then write the
 * checksum and the length as one word to 0x60/0x61. The checksum is the bitwise inverse of the 8-bit sum
 * of the two bytes at 0x3E/0x3F and the data bytes; the length counts those two bytes, the data bytes and
 * the two bytes at 0x60/0x61.
 */

#ifndef BQ76952_H
#define BQ76952_H

#include <stdint.h>

#define BQ76952_I2C_ADDRESS             0x08U       /* 7-bit address */

/* Direct commands */
#define BQ76952_CMD_BATTERY_STATUS      0x12U       /* bit 0 [CFGUPDATE] */
#define BQ76952_CMD_CELL1_VOLTAGE       0x14U       /* cell n at 0x14 + 2 (n - 1), signed, mV */
#define BQ76952_CMD_STACK_VOLTAGE       0x34U       /* signed, user-volts */
#define BQ76952_CMD_CC2_CURRENT         0x3AU       /* signed, user-amps, positive while charging */
#define BQ76952_CMD_SUBCOMMAND          0x3EU       /* 0x3E low byte, 0x3F high byte */
#define BQ76952_CMD_TRANSFER_BUFFER     0x40U       /* 0x40 .. 0x5F */
#define BQ76952_CMD_CHECKSUM_LENGTH     0x60U       /* 0x60 checksum, 0x61 length */
#define BQ76952_CMD_TS1_TEMPERATURE     0x70U       /* signed, 0.1 K */
#define BQ76952_CMD_FET_STATUS          0x7FU

/* Bits of 0x7F FET Status (Table 12-21) */
#define BQ76952_FET_STATUS_CHG          0x01U
#define BQ76952_FET_STATUS_PCHG         0x02U
#define BQ76952_FET_STATUS_DSG          0x04U
#define BQ76952_FET_STATUS_PDSG         0x08U

/* Subcommands */
#define BQ76952_SUB_FET_ENABLE          0x0022U     /* toggles [FET_EN] of Manufacturing Status */
#define BQ76952_SUB_MANUFACTURING_STATUS 0x0057U    /* returns a word, bit 4 [FET_EN] */
#define BQ76952_SUB_SET_CFGUPDATE       0x0090U
#define BQ76952_SUB_EXIT_CFGUPDATE      0x0092U
#define BQ76952_SUB_DSG_PDSG_OFF        0x0093U
#define BQ76952_SUB_CHG_PCHG_OFF        0x0094U
#define BQ76952_SUB_ALL_FETS_OFF        0x0095U
#define BQ76952_SUB_ALL_FETS_ON         0x0096U
#define BQ76952_SUB_FET_CONTROL         0x0097U     /* one data byte, Table 12-29 */

#define BQ76952_MFG_STATUS_FET_EN       0x0010U

/* The data byte of 0x0097 FET_CONTROL() (Table 12-29): a set bit forces that FET driver off. The layout
   differs from 0x7F FET Status; the table is followed here, as in the LibreSolar driver. */
#define BQ76952_FET_CONTROL_DSG_OFF     0x01U
#define BQ76952_FET_CONTROL_PDSG_OFF    0x02U
#define BQ76952_FET_CONTROL_CHG_OFF     0x04U
#define BQ76952_FET_CONTROL_PCHG_OFF    0x08U

/* Data memory (section 13; written in CONFIG_UPDATE mode) */
#define BQ76952_DM_ENABLED_PROTECTIONS_A 0x9261U    /* U1, default 0x88 (SCD and COV) */
#define BQ76952_DM_ENABLED_PROTECTIONS_B 0x9262U    /* U1, default 0x00 */
#define BQ76952_DM_ENABLED_PROTECTIONS_C 0x9263U    /* U1, default 0x00 */
#define BQ76952_DM_DA_CONFIGURATION     0x9303U     /* H1, default 0x05 */

/* DA Configuration: [USER_AMPS_1:0] in bits 1:0 (0: 0.1 mA, 1: 1 mA, 2: 10 mA, 3: 100 mA), [USER_VOLTS_CV]
   in bit 2 (1: the stack, PACK and LD voltages in 10 mV). 0x06 = 10 mA and 10 mV. */
#define BQ76952_DA_CONFIG_10MA_10MV     0x06U
#define BQ76952_USER_AMPS_MA_PER_UNIT   10          /* with BQ76952_DA_CONFIG_10MA_10MV */

#define BQ76952_OK                      0
#define BQ76952_ERROR                   1           /* a transfer was not acknowledged */

int Bq76952_ReadWord(uint8_t command, uint16_t *value);
int Bq76952_ReadByte(uint8_t command, uint8_t *value);

/* Cell voltages 1 .. `cells` in one transfer [mV]. */
int Bq76952_ReadCellVoltages(uint8_t cells, int16_t millivolts[]);

/* A subcommand without data. */
int Bq76952_Subcommand(uint16_t subcommand);

/* A subcommand that returns a word (for example 0x0057 Manufacturing Status). */
int Bq76952_SubcommandReadWord(uint16_t subcommand, uint16_t *value);

/* A subcommand with one data byte (for example 0x0097 FET_CONTROL), or a one-byte data memory write. */
int Bq76952_WriteByte(uint16_t subcommand_or_address, uint8_t value);

#endif
