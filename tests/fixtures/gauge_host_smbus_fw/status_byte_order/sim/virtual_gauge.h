/*
 * Gauge IC + host MCU example with SMBus (dut/examples/gauge_host_smbus), simulation part: the virtual
 * gauge. It stands for the gauge IC of the pack. It is a MODEL, not firmware under test; the firmware
 * under test is the host application (../firmware).
 *
 * What the model does in one tick:
 *  - it takes the values of the virtual pack as its measurement (decision of the team lead, 2026-11-13);
 *  - it runs six first-level protections on these values, with the delays counted in ticks. A protection
 *    trips when its condition holds for its delay, the gauge then disables charging or discharging, and
 *    the protection recovers when its recovery condition holds for the recovery delay (structure of the
 *    TI BQ41Z50, technical reference manual SLUUCP8A, chapter 2);
 *  - it fills its registers in the units of the gauge: mV, mA, 0.1 K and percent;
 *  - it estimates the state of charge: the first valid measurement sets it from the open-circuit-voltage
 *    table of the cell, after that the gauge counts the charge of its current register.
 *
 * What the host can do over SMBus (address, command codes, bit positions and the manual FET control
 * sequence as in SLUUCP8A, chapter 16 and section 5.6):
 *  - read words:   0x08 Temperature, 0x0A Current, 0x0D RelativeStateOfCharge;
 *  - read blocks:  0x51 SafetyStatus (4 bytes), 0x54 OperationStatus (4 bytes), 0x71 DAStatus1 (32 bytes);
 *  - write word to 0x00 ManufacturerAccess: 0x270C, then within 4 s 0x043D, switches both FETs off
 *    (emergency FET shutdown); 0x23A7 leaves that state.
 * Any other command is not acknowledged. In a tick in which the gauge has no valid measurement, no valid
 * settings or no valid protection state, it acknowledges nothing and holds both FETs off.
 *
 * Simplifications:
 *  - a register is the value of the virtual pack, rounded to the unit of the register and limited to its
 *    range (Current: -32768 to 32767 mA). The measurement error and the update period of a real gauge are
 *    not modelled. The protections use the values before rounding, so a trip comes in the same tick as
 *    the requirement of the platform expects;
 *  - thresholds and delays are the DUT configuration of the platform, which plays the part of the data
 *    flash;
 *  - one over-temperature and one under-temperature setting serve both directions. The status word
 *    carries the charge bit (OTC, UTC) while charge current flows and the discharge bit (OTD, UTD)
 *    otherwise, and the gauge disables that direction only;
 *  - the manual FET control acts in the same tick (the manual's default, MFC Delay = 0);
 *  - DAStatus1 carries the highest cell voltage as cell 1 and the lowest as cell 2 (the platform gives
 *    the DUT these two values); the other fields are 0;
 *  - the state of charge follows the lowest cell voltage and the design capacity below. No temperature
 *    or load correction, no learning;
 *  - of the voltage-based shutdown (SLUUCP8A, section 5.4.1) only the first step is modelled: while the
 *    register of the lowest cell is below the shutdown voltage, OperationStatus carries [SDV], without a
 *    delay and without a latch. The gauge does not switch its discharge FET off after the shutdown time
 *    and never enters its own shutdown mode;
 *  - no second protection level, no latches, no permanent failure.
 *
 * The delay counters and trip states of the protections are handed in and out by the caller (they are
 * the count / tripped arrays of the platform contract). Everything else is state of the gauge itself and
 * is cleared by VGauge_PowerOn.
 */

#ifndef VIRTUAL_GAUGE_H
#define VIRTUAL_GAUGE_H

#include <stdint.h>

#define VGAUGE_SMBUS_ADDRESS    0x16U

#define VGAUGE_OK               0
#define VGAUGE_NO_ACKNOWLEDGE   1

#define VGAUGE_PROTECTIONS      6U

/* Protection index: the order of the channels of the platform contract. */
#define VGAUGE_COV  0U   /* cell over-voltage */
#define VGAUGE_CUV  1U   /* cell under-voltage */
#define VGAUGE_OCC  2U   /* over-current in charge */
#define VGAUGE_OCD  3U   /* over-current in discharge */
#define VGAUGE_OT   4U   /* over-temperature */
#define VGAUGE_UT   5U   /* under-temperature */

/* Limits of a plausible temperature measurement [degC]. */
#define VGAUGE_TEMP_MIN_C   (-100.0f)
#define VGAUGE_TEMP_MAX_C   (200.0f)

/* Data flash: design capacity of the 3S4P M50T pack (4 cells of 4860 mAh in parallel). */
#define VGAUGE_DESIGN_CAPACITY_MAH  19440L

/* Data flash: shutdown voltage of a cell. Below it the gauge reports [SDV] in its operation status. */
#define VGAUGE_SHUTDOWN_VOLTAGE_MV  2700U

/* Manual FET control: the second word must come within this time after the first. */
#define VGAUGE_MFC_WINDOW_MS    4000U

/* One protection: trip threshold and delay, recovery threshold and delay (delays in ticks, >= 1). */
typedef struct {
    float trip;
    float recovery;
    uint32_t trip_ticks;
    uint32_t recovery_ticks;
} VGaugeProtectionSetting;

typedef struct {
    VGaugeProtectionSetting protection[VGAUGE_PROTECTIONS];
} VGaugeSettings;

/* Delay counter and trip state of every protection. */
typedef struct {
    uint32_t count[VGAUGE_PROTECTIONS];
    int32_t tripped[VGAUGE_PROTECTIONS];
} VGaugeProtectionState;

/* What the virtual pack delivers in one tick. */
typedef struct {
    float max_cell_voltage_v;   /* highest series-group voltage [V] */
    float min_cell_voltage_v;   /* lowest series-group voltage [V] */
    float current_a;            /* pack current, + charge / - discharge [A] */
    float temperature_c;        /* cell temperature [degC] */
} VGaugePackValues;

/* Power-on reset of the gauge: FETs released, no measurement yet, state of charge not set. */
void VGauge_PowerOn(void);

/*
 * One tick of `period_ms`: measure, run the protections, fill the registers, set the FETs. With an
 * implausible pack value, invalid settings or an invalid state the gauge goes to its safe state: every
 * protection tripped, both FETs off, and no transfer is acknowledged in this tick.
 */
void VGauge_Step(const VGaugeSettings *settings,
                 const VGaugePackValues *pack,
                 const VGaugeProtectionState *state_in,
                 VGaugeProtectionState *state_out,
                 uint32_t period_ms);

/* The SMBus target. VGAUGE_OK or VGAUGE_NO_ACKNOWLEDGE. */
int VGauge_ReadWord(uint8_t command, uint16_t *value);
int VGauge_WriteWord(uint8_t command, uint16_t value);
int VGauge_ReadBlock(uint8_t command, uint8_t *data, uint8_t capacity, uint8_t *length);

/* 1 when the gauge had a valid measurement, valid settings and a valid protection state in the last tick. */
int VGauge_HasValidData(void);

/* The FET drive pins of the gauge: 1 = the FET is on. */
int VGauge_ChargeFetOn(void);
int VGauge_DischargeFetOn(void);

#endif
