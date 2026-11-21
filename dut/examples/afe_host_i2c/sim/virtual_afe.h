/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), simulation part: a virtual TI BQ76952
 * battery monitor. It is not under test; it stands in for the IC on the PC.
 *
 * The model answers the I2C transfers of the host like the monitor does, for the registers this example
 * uses. Command codes, data memory addresses, units, bit positions and the transfer rules are those of
 * the BQ76952 Technical Reference Manual (TI SLUUBY2B, revised May 2022).
 *
 * What the model does:
 *  - It measures the virtual pack once per control period (VAfe_Measure): the cell voltages in mV, the
 *    stack voltage in user-volts, the CC2 current in user-amps (positive while charging) and the TS1
 *    temperature in 0.1 K, each rounded to its unit. The platform gives the DUT the highest and the
 *    lowest series-group voltage only, so cell 1 reads the highest, cell 2 the lowest and every further
 *    connected cell their mean; inputs above VAFE_SERIES_CELLS read 0 mV.
 *  - It executes the subcommands SET_CFGUPDATE, EXIT_CFGUPDATE, FET_ENABLE, MANUFACTURING_STATUS,
 *    DSG_PDSG_OFF, CHG_PCHG_OFF, ALL_FETS_OFF, ALL_FETS_ON and FET_CONTROL, and the data memory reads and
 *    writes of Enabled Protections A, B, C and DA Configuration (writes only in CONFIG_UPDATE mode and
 *    only with a correct checksum and length).
 *  - It drives its CHG and DSG FETs: on in normal FET control ([FET_EN] set, not in CONFIG_UPDATE mode)
 *    unless the host blocks them (FET_CONTROL, ALL_FETS_OFF, CHG_PCHG_OFF, DSG_PDSG_OFF; ALL_FETS_ON
 *    releases them) or holds the CFETOFF or DFETOFF pin. Precharge and predischarge FETs stay off.
 *
 * What it does not do: the protections of the IC itself (COV, CUV, OCC, OCD, SCD, OTC and the others) are
 * not modelled. In this pack the host makes every protection decision and switches the protections of the
 * IC off at start-up; the model records what the host wrote (VAfe_EnabledProtections). Sleep, balancing,
 * the ALERT pin, the precharge function and all other registers are not modelled; a transfer to a
 * register the model does not have is not acknowledged.
 *
 * A measurement the platform marks invalid (a non-finite value, a negative voltage, the highest below the
 * lowest, a temperature outside the range of the contract) cannot be held in a register. The model then
 * acknowledges no read of a measurement register (cell, stack, current, temperature) until a valid
 * measurement comes, which the host sees as a failed bus. Configuration transfers are still acknowledged.
 */

#ifndef VIRTUAL_AFE_H
#define VIRTUAL_AFE_H

#include <stdint.h>

#define VAFE_I2C_ADDRESS        0x08U   /* 7-bit address of the BQ76952 */
#define VAFE_SERIES_CELLS       3U      /* cells connected to the monitor: the M50T 3S4P pack */

#define VAFE_OK                 0
#define VAFE_NACK               1

/* Power-on reset: the defaults of the data memory, FET Test mode, no measurement yet. */
void VAfe_PowerOn(void);

/* One measurement of the virtual pack, in the units of the platform contract. */
void VAfe_Measure(float max_cell_v, float min_cell_v, float current_a, float temperature_c);

/* The I2C target. They return VAFE_OK or VAFE_NACK. */
int VAfe_I2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, uint8_t length);
int VAfe_I2cRead(uint8_t address, uint8_t reg, uint8_t *data, uint8_t length);

/* The CFETOFF and DFETOFF input pins: 1 holds that FET off. */
void VAfe_SetFetOffPins(int cfetoff, int dfetoff);

int VAfe_ChargeFetOn(void);
int VAfe_DischargeFetOn(void);
int VAfe_HasValidMeasurement(void);

/* Enabled Protections A in bits 0..7, B in bits 8..15, C in bits 16..23, as the data memory holds them. */
uint32_t VAfe_EnabledProtections(void);

/* Data memory writes the model refused (outside CONFIG_UPDATE mode or with a wrong checksum or length). */
uint32_t VAfe_RefusedWrites(void);

#endif
