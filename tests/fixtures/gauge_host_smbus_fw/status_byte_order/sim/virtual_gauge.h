/*
 * Gauge IC + host MCU example with SMBus (dut/examples/gauge_host_smbus), simulation part: the virtual
 * gauge. It stands for the gauge IC of the pack. It is a MODEL, not firmware under test; the firmware
 * under test is the host application (../firmware). The platform also compiles these two files with a
 * drafted adapter of other host firmware (platform part "virtual_gauge").
 *
 * Address, command codes, bit positions, sequences and the defaults of the data flash are those of the
 * TI BQ41Z50, technical reference manual SLUUCP8A; the sections are named where they are used.
 *
 * What the model does in one tick (VGauge_Step):
 *  - power state: a gauge in SHUTDOWN stays off until a charger is present at the pack terminal, which
 *    gives a full reset; a shutdown sequence that was commanded moves on by the period of the tick;
 *  - it takes the values of the virtual pack as its measurement (decision of the team lead, 2026-11-13);
 *  - it runs six first-level protections on these values, with the delays counted in ticks. A protection
 *    trips when its condition holds for its delay, the gauge then disables charging or discharging, and
 *    the protection recovers when its recovery condition holds for the recovery delay (chapter 2);
 *  - it fills its registers in the units of the gauge: mV, mA, 0.1 K, percent, mAh and cW;
 *  - it estimates the state of charge: the first valid measurement sets it from the open-circuit-voltage
 *    table of the cell, after that the gauge counts the charge of its current register;
 *  - it checks its permanent failures, looks for a valid charge termination and sets or clears the flags
 *    of GaugingStatus.
 *
 * What the host can do over SMBus (chapter 16):
 *  - read words:   0x08 Temperature, 0x09 Voltage, 0x0A Current, 0x0B AverageCurrent,
 *                  0x0D RelativeStateOfCharge, 0x0F RemainingCapacity, 0x10 FullChargeCapacity;
 *  - read blocks:  0x51 SafetyStatus (4 bytes), 0x53 PFStatus (4 bytes), 0x54 OperationStatus (4 bytes),
 *                  0x56 GaugingStatus (4 bytes), 0x71 DAStatus1 (32 bytes), 0x72 DAStatus2 (26 bytes);
 *  - write word to 0x00 ManufacturerAccess:
 *      0x270C, then within 4 s 0x043D: both FETs off (emergency FET shutdown, section 5.6); 0x23A7
 *      leaves that state;
 *      0x0010: shutdown (sections 16.1.11 and 5.4.2, below);
 *      0x2857, then within 4 s 0x2A98 (the manual PF key): permanent failure [FORCE] (section 3.24).
 *    Another word is acknowledged and has no effect.
 * Any other command is not acknowledged. In a tick in which the gauge has no valid measurement, no valid
 * settings or no valid protection state, and while it is in SHUTDOWN, it acknowledges nothing and holds
 * both FETs off.
 *
 * A lost bus (a fault of the simulation, VGauge_SetBusLost): the host does not reach the gauge. While the bus
 * is lost no transfer is acknowledged, a read or a write, so nothing the host writes arrives. The gauge
 * itself goes on: it measures, protects and gauges as before, and its FET pins follow its own decisions.
 * That is the difference to a tick without a valid measurement, in which the gauge cannot protect and
 * holds both FETs off.
 *
 * Registers:
 *  - cell voltages: cell 1 is the highest cell voltage and cell 2 the lowest; cells 3 and 4 are the mean
 *    of the two, rounded; a cell the gauge does not have (VGauge_SetSeriesCells) reads 0;
 *  - Voltage: the sum of the cell voltages. RemainingCapacity: the state of charge times the design
 *    capacity. FullChargeCapacity: the design capacity;
 *  - AverageCurrent: the mean of the Current register over the ticks of the last second, that is the
 *    ticks with a valid measurement that ended less than 1000 ms ago (at most VGAUGE_AVERAGE_TICKS);
 *  - DAStatus1, two bytes each, low byte first: cell voltage 1 to 4, BAT voltage, PACK voltage, cell
 *    current 1 to 4, cell power 1 to 4, power, average power. BAT voltage is Voltage. PACK voltage is
 *    the voltage at the pack terminal: Voltage while the DSG FET is on, and also while the CHG FET is on
 *    and the bus voltage (VGauge_SetBusVoltage) is above Voltage, because a charger whose current the
 *    gauge lets in is pulled to the cells; else the bus voltage. So a charger whose current the gauge
 *    blocks shows with its own voltage, and a terminal that nothing feeds reads 0. A cell current
 *    is Current, a cell power its cell voltage times Current, power is Voltage times Current and average
 *    power Voltage times AverageCurrent; a power is in cW, rounded and limited to -32768 ... 32767;
 *  - DAStatus2, two bytes each: internal, TS1 to TS4, cell, FET and gauging temperature, all of them
 *    Temperature; user temperature, 0; uncompensated cell voltage 1 to 4, the cell voltages;
 *  - PFStatus: [SUV] bit 0, [SOV] bit 1, [FORCE] bit 25, and what VGauge_InjectPermanentFail set;
 *  - GaugingStatus: [FD] bit 0, [FC] bit 1, [TD] bit 2, [TC] bit 3, [DSG] bit 6; every other bit is 0;
 *  - OperationStatus: [DSG] bit 1 and [CHG] bit 2 (the FET pins), [EMSHUT] bit 6, [SDV] bit 10, [PF]
 *    bit 12, [XDSG] bit 13, [XCHG] bit 14, [SDM] bit 16; every other bit is 0.
 *
 * Permanent failure (chapter 3):
 *  - SUV (3.2): the lowest cell voltage is at or below the SUV threshold for the SUV delay. SOV (3.3): the
 *    highest cell voltage is at or above the SOV threshold for the SOV delay. A delay is over on the tick
 *    on which the condition has held for that time without a break; a tick without a valid measurement
 *    starts it again. Both checks run only with VGAUGE_PF_ENABLE, as the checks of the IC are off until
 *    ManufacturingStatus [PF_EN] is set (3.1);
 *  - the manual PF key (3.24) sets [FORCE], whatever VGAUGE_PF_ENABLE is;
 *  - while PFStatus is not 0 the gauge is in PERMANENT FAIL mode (3.1): both FETs off, OperationStatus
 *    [PF] = [XCHG] = [XDSG] = 1. Only VGauge_PowerOn ends it: PFStatus stays over a SHUTDOWN and the reset
 *    of the wake-up, as the data flash of the IC keeps it. The protections, the commands and the flags
 *    go on underneath.
 *
 * Flags of GaugingStatus (sections 4.6 and 4.7):
 *  - [DSG] is 0 in a tick with charge current and 1 otherwise;
 *  - [TD] and [FD] are set by the state of charge at or below their set threshold, or by the lowest cell
 *    voltage at or below their set voltage, and cleared at or above their clear thresholds. [TC] and [FC]
 *    work the other way round, on the state of charge and the highest cell voltage (set at or above,
 *    cleared at or below), and a valid charge termination sets them as well. SOC Flag Config A and B say
 *    which of these conditions are used; with the defaults [TD] and [FD] are set and cleared by the state
 *    of charge, and [TC] and [FC] are set by a valid charge termination and cleared by the state of
 *    charge. When the condition on the state of charge and the one on the voltage are both enabled for
 *    setting a flag (or both for clearing it), only the one on the state of charge is used. A flag whose
 *    set and clear conditions hold in the same tick is cleared;
 *  - a valid charge termination (4.6) is the end of the second of two 40-s periods in a row. In every
 *    tick of a period charge current flows, AverageCurrent is below Charge Term Taper Current and the
 *    highest cell voltage plus Charge Term Voltage Offset is at or above Charge Term Charging Voltage,
 *    and over the period the gauge counts more than 0.25 mAh of charge. A tick without all of this, and a
 *    period with less charge, start the count again; so does the termination itself;
 *  - while [TC] is set and FET Options [CHGFET] is 1, the CHG FET is off and OperationStatus carries
 *    [XCHG] (4.7, 4.12).
 *
 * Shutdown by command (sections 16.1.11 and 5.4.2), ManufacturerAccess 0x0010:
 *  - the command sets OperationStatus [SDM] and starts a counter. When the counter reaches Ship FET Off
 *    Time, both FETs go off and OperationStatus carries [XDSG] (4.12). When it reaches Ship Delay, the
 *    gauge enters SHUTDOWN if no charger is present; with a charger it stays as it is and enters
 *    SHUTDOWN in the first tick without one. A second command while [SDM] is set ends both times at
 *    once. Both times count from the command;
 *  - a sealed gauge (VGAUGE_SEALED) takes the command only when it comes twice within 4 s, and then ends
 *    both times at once;
 *  - a charger is present while the bus voltage (VGauge_SetBusVoltage) is at or above Charger Present
 *    Threshold;
 *  - in SHUTDOWN the gauge acknowledges nothing, both FETs are off, VGauge_HasValidData gives 0 and
 *    nothing is measured or checked; the protection state it hands out is the one of a tick without a
 *    valid measurement (every protection tripped, count 0);
 *  - the first tick with a charger present wakes it: a full reset, the state after VGauge_PowerOn except
 *    that the bus voltage and PFStatus stay. That tick already measures, and its protections start from
 *    an empty state (nothing tripped, count 0), whatever state is handed in.
 *
 * Data flash. The thresholds and delays of the six protections are the DUT configuration of the
 * platform, handed in with every tick. The number of cells in series is set by VGauge_SetSeriesCells.
 * Every other value is a build constant of this header, with the default of the manual unless its line
 * says otherwise; a build sets another value with /DNAME=value.
 *
 * Settings the gauge does not take (VGauge_Step then goes to its safe state): a threshold that is no finite
 * number, a delay of 0 ticks, a recovery threshold that is not on the recovery side of its trip threshold,
 * a threshold of a cell voltage below 0, a trip threshold of OCC below 0 or of OCD above 0. The recovery
 * threshold of OCC and of OCD has any sign: the IC recovers at or below OCC / Recovery Threshold and at or
 * above OCD / Recovery Threshold, and with the defaults of the manual (-200 mA and 200 mA, 17.10.6.1 and
 * 17.10.9.1) that is a current in the other direction. The contract of the platform names the recovery
 * threshold of OCD as at or below 0 (dut/interface/bms_dut_v2.h), and firmware that runs its own
 * protections may hold to that; the gauge follows its data flash.
 *
 * Simplifications:
 *  - a register is the value of the virtual pack, rounded to the unit of the register and limited to its
 *    range (Current: -32768 to 32767 mA). The measurement error and the update period of a real gauge are
 *    not modelled. The protections use the values before rounding, so a trip comes in the same tick as
 *    the requirement of the platform expects; the permanent failures, the flags and the charge
 *    termination use the registers;
 *  - one over-temperature and one under-temperature setting serve both directions. The status word
 *    carries the charge bit (OTC, UTC) while charge current flows and the discharge bit (OTD, UTD)
 *    otherwise, and the gauge disables that direction only;
 *  - the manual FET control acts in the same tick (the manual's default, MFC Delay = 0). It sets
 *    [EMSHUT] and neither [XCHG] nor [XDSG];
 *  - the platform gives the DUT only the highest and the lowest cell voltage, so cells 3 and 4 are their
 *    mean, the cell currents are all the pack current, and the voltage at the BAT pin is the sum of the
 *    cells;
 *  - the state of charge follows the lowest cell voltage and the design capacity below. No temperature
 *    or load correction, no learning, and no synchronisation at a valid charge termination: with the
 *    default clear threshold of 95 % a termination below 96 % sets neither [TC] nor [FC];
 *  - of the voltage-based shutdown (section 5.4.1) only the first step is modelled: while the register
 *    of the lowest cell is below the shutdown voltage, OperationStatus carries [SDV], without a delay and
 *    without a latch. The gauge does not switch its discharge FET off after the shutdown time, and it
 *    enters SHUTDOWN by the command only;
 *  - the pack terminal is one voltage level that a board model sets, and the two FETs with their body
 *    diodes are ideal: no drop over a FET, a diode or a resistance. The wake-up uses Charger Present
 *    Threshold (16.1.11) where sections 5.4.1 and 5.4.2 name the start-up voltage of the data sheet, and
 *    a level equal to the threshold counts as a charger;
 *  - of the permanent failures only SUV, SOV and the manual one are modelled, with one switch for both
 *    checks. The fuse, the black box and the data flash log of a failure are not modelled;
 *  - the gauge modes of section 6.3 (current thresholds and relax times) are not modelled: charge
 *    current is any current above 0, as for the temperature protections;
 *  - the charging algorithm is not modelled: no ChargingVoltage, no ChargingStatus and no
 *    BatteryStatus. The charge termination compares with Charge Term Charging Voltage at every
 *    temperature, as the IC does with [TAPER_VOLT] = 1;
 *  - in a two-word sequence only the time between the two words counts; other words in between do not
 *    break it. The security mode changes the shutdown command only, and [SEC1, SEC0] read 0;
 *  - where the manual is not clear, the reading taken is: GaugingStatus has 4 bytes (type H4 in 16.50;
 *    the figure of 16.1.42 shows 40 bits, the upper ones reserved); DAStatus2 has the 13 values the
 *    manual lists, 26 bytes (16.1.66 says 24); a threshold itself counts as reached (the tables of 4.7,
 *    3.2 and 3.3 give no comparison sign in the text used); the manual does not say how AverageCurrent
 *    is averaged;
 *  - no second protection level and no latches.
 *
 * The delay counters and trip states of the protections are handed in and out by the caller (they are
 * the count / tripped arrays of the platform contract). The number of cells in series and the bus
 * voltage are set by calls. Everything else is state of the gauge itself and is cleared by VGauge_PowerOn.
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

/* Two-word sequences on ManufacturerAccess: the second word must come within this time after the first. */
#define VGAUGE_MFC_WINDOW_MS    4000U

/* AverageCurrent: the most ticks of the last second that are kept. */
#define VGAUGE_AVERAGE_TICKS    100U

/* ---------------------------------------------------------------------------- data flash (build constants) */

/* Gas Gauging / Design / Design Capacity mAh. Here the 3S4P M50T pack: 4 cells of 4860 mAh in parallel. */
#ifndef VGAUGE_DESIGN_CAPACITY_MAH
#define VGAUGE_DESIGN_CAPACITY_MAH  19440L
#endif

/* Power / Shutdown / Shutdown Voltage. Here 2700 mV, the value of the example (manual: 1750 mV). */
#ifndef VGAUGE_SHUTDOWN_VOLTAGE_MV
#define VGAUGE_SHUTDOWN_VOLTAGE_MV  2700U
#endif

/* Settings / Configuration / DA Configuration [CC1, CC0]: cells in series at the start, 1 to 4 (manual: 3). */
#ifndef VGAUGE_SERIES_CELLS
#define VGAUGE_SERIES_CELLS  3U
#endif

/* Security mode: 1 = sealed, 0 = not sealed. It changes the shutdown command only. */
#ifndef VGAUGE_SEALED
#define VGAUGE_SEALED  0
#endif

/* ManufacturingStatus [PF_EN] with Enabled PF A [SUV] and [SOV]: 1 = the two checks run (manual: 0, off). */
#ifndef VGAUGE_PF_ENABLE
#define VGAUGE_PF_ENABLE  0
#endif

/* Permanent Fail / SUV / Threshold (manual: 2200 mV). */
#ifndef VGAUGE_SUV_THRESHOLD_MV
#define VGAUGE_SUV_THRESHOLD_MV  2200U
#endif

/* Permanent Fail / SUV / Delay (manual: 5 s). */
#ifndef VGAUGE_SUV_DELAY_S
#define VGAUGE_SUV_DELAY_S  5U
#endif

/* Permanent Fail / SOV / Threshold (manual: 4500 mV). */
#ifndef VGAUGE_SOV_THRESHOLD_MV
#define VGAUGE_SOV_THRESHOLD_MV  4500U
#endif

/* Permanent Fail / SOV / Delay (manual: 5 s). */
#ifndef VGAUGE_SOV_DELAY_S
#define VGAUGE_SOV_DELAY_S  5U
#endif

/* Security keys (ManufacturerAccess 0x0035): first word of the Manual PF key (manual: 0x2857). */
#ifndef VGAUGE_MANUAL_PF_KEY_1
#define VGAUGE_MANUAL_PF_KEY_1  0x2857U
#endif

/* Security keys (ManufacturerAccess 0x0035): second word of the Manual PF key (manual: 0x2A98). */
#ifndef VGAUGE_MANUAL_PF_KEY_2
#define VGAUGE_MANUAL_PF_KEY_2  0x2A98U
#endif

/* Settings / Configuration / SOC Flag Config A (manual: 0x0C8C). */
#ifndef VGAUGE_SOC_FLAG_CONFIG_A
#define VGAUGE_SOC_FLAG_CONFIG_A  0x0C8CU
#endif

/* Settings / Configuration / SOC Flag Config B (manual: 0x008C). */
#ifndef VGAUGE_SOC_FLAG_CONFIG_B
#define VGAUGE_SOC_FLAG_CONFIG_B  0x008CU
#endif

/* Gas Gauging / FD / Set Voltage Threshold (manual: 3000 mV). */
#ifndef VGAUGE_FD_SET_VOLTAGE_MV
#define VGAUGE_FD_SET_VOLTAGE_MV  3000U
#endif

/* Gas Gauging / FD / Clear Voltage Threshold (manual: 3100 mV). */
#ifndef VGAUGE_FD_CLEAR_VOLTAGE_MV
#define VGAUGE_FD_CLEAR_VOLTAGE_MV  3100U
#endif

/* Gas Gauging / FD / Set % RSOC Threshold (manual: 0 %). */
#ifndef VGAUGE_FD_SET_RSOC_PCT
#define VGAUGE_FD_SET_RSOC_PCT  0U
#endif

/* Gas Gauging / FD / Clear % RSOC Threshold (manual: 5 %). */
#ifndef VGAUGE_FD_CLEAR_RSOC_PCT
#define VGAUGE_FD_CLEAR_RSOC_PCT  5U
#endif

/* Gas Gauging / FC / Set Voltage Threshold (manual: 4200 mV). */
#ifndef VGAUGE_FC_SET_VOLTAGE_MV
#define VGAUGE_FC_SET_VOLTAGE_MV  4200U
#endif

/* Gas Gauging / FC / Clear Voltage Threshold (manual: 4100 mV). */
#ifndef VGAUGE_FC_CLEAR_VOLTAGE_MV
#define VGAUGE_FC_CLEAR_VOLTAGE_MV  4100U
#endif

/* Gas Gauging / FC / Set % RSOC Threshold (manual: 100 %). */
#ifndef VGAUGE_FC_SET_RSOC_PCT
#define VGAUGE_FC_SET_RSOC_PCT  100U
#endif

/* Gas Gauging / FC / Clear % RSOC Threshold (manual: 95 %). */
#ifndef VGAUGE_FC_CLEAR_RSOC_PCT
#define VGAUGE_FC_CLEAR_RSOC_PCT  95U
#endif

/* Gas Gauging / TD / Set Voltage Threshold (manual: 3200 mV). */
#ifndef VGAUGE_TD_SET_VOLTAGE_MV
#define VGAUGE_TD_SET_VOLTAGE_MV  3200U
#endif

/* Gas Gauging / TD / Clear Voltage Threshold (manual: 3300 mV). */
#ifndef VGAUGE_TD_CLEAR_VOLTAGE_MV
#define VGAUGE_TD_CLEAR_VOLTAGE_MV  3300U
#endif

/* Gas Gauging / TD / Set % RSOC Threshold (manual: 6 %). */
#ifndef VGAUGE_TD_SET_RSOC_PCT
#define VGAUGE_TD_SET_RSOC_PCT  6U
#endif

/* Gas Gauging / TD / Clear % RSOC Threshold (manual: 8 %). */
#ifndef VGAUGE_TD_CLEAR_RSOC_PCT
#define VGAUGE_TD_CLEAR_RSOC_PCT  8U
#endif

/* Gas Gauging / TC / Set Voltage Threshold (manual: 4200 mV). */
#ifndef VGAUGE_TC_SET_VOLTAGE_MV
#define VGAUGE_TC_SET_VOLTAGE_MV  4200U
#endif

/* Gas Gauging / TC / Clear Voltage Threshold (manual: 4100 mV). */
#ifndef VGAUGE_TC_CLEAR_VOLTAGE_MV
#define VGAUGE_TC_CLEAR_VOLTAGE_MV  4100U
#endif

/* Gas Gauging / TC / Set % RSOC Threshold (manual: 100 %). */
#ifndef VGAUGE_TC_SET_RSOC_PCT
#define VGAUGE_TC_SET_RSOC_PCT  100U
#endif

/* Gas Gauging / TC / Clear % RSOC Threshold (manual: 95 %). */
#ifndef VGAUGE_TC_CLEAR_RSOC_PCT
#define VGAUGE_TC_CLEAR_RSOC_PCT  95U
#endif

/* Advanced Charging Algorithm / Termination Config / Charge Term Taper Current (manual: 250 mA). */
#ifndef VGAUGE_CHARGE_TERM_TAPER_CURRENT_MA
#define VGAUGE_CHARGE_TERM_TAPER_CURRENT_MA  250
#endif

/* Advanced Charging Algorithm / Termination Config / Charge Term Voltage Offset (manual: 75 mV). */
#ifndef VGAUGE_CHARGE_TERM_VOLTAGE_OFFSET_MV
#define VGAUGE_CHARGE_TERM_VOLTAGE_OFFSET_MV  75U
#endif

/* Advanced Charging Algorithm / Termination Config / Charge Term Charging Voltage, one cell (manual: 4200 mV). */
#ifndef VGAUGE_CHARGE_TERM_CHARGING_VOLTAGE_MV
#define VGAUGE_CHARGE_TERM_CHARGING_VOLTAGE_MV  4200U
#endif

/* Settings / Configuration / FET Options [CHGFET]: 1 = CHG FET off while [TC] is set (manual: 1, in 0x0020). */
#ifndef VGAUGE_FET_OPTIONS_CHGFET
#define VGAUGE_FET_OPTIONS_CHGFET  1
#endif

/* Power / Ship / FET Off Time, counted from the shutdown command (manual: 10 s). */
#ifndef VGAUGE_SHIP_FET_OFF_TIME_S
#define VGAUGE_SHIP_FET_OFF_TIME_S  10U
#endif

/* Power / Ship / Delay, counted from the shutdown command (manual: 20 s). */
#ifndef VGAUGE_SHIP_DELAY_S
#define VGAUGE_SHIP_DELAY_S  20U
#endif

/* Power / Shutdown / Charger Present Threshold (manual: 3000 mV). */
#ifndef VGAUGE_CHARGER_PRESENT_THRESHOLD_MV
#define VGAUGE_CHARGER_PRESENT_THRESHOLD_MV  3000U
#endif

/* ---------------------------------------------------------------------------- the interface */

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

/*
 * Power-on reset of the gauge: FETs released, no measurement yet, state of charge not set, no permanent
 * failure, no flag, no bus voltage. The number of cells in series stays.
 */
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

/* 1 when the gauge had a valid measurement, valid settings and a valid protection state in the last tick;
   0 in SHUTDOWN. */
int VGauge_HasValidData(void);

/* The FET drive pins of the gauge: 1 = the FET is on. */
int VGauge_ChargeFetOn(void);
int VGauge_DischargeFetOn(void);

/*
 * What a board model sets and reads besides. None of this is a bus transfer.
 *
 * VGauge_SetSeriesCells: data flash, the number of cells in series. 1 to 4 is taken, any other value is
 * ignored. The value stays over VGauge_PowerOn; before the first call it is VGAUGE_SERIES_CELLS.
 *
 * VGauge_SetBusVoltage: the voltage [V] that an external source, a charger, holds at the pack terminal. A
 * level: it stays until it is set again, and VGauge_PowerOn puts it back to 0. A value that is not finite
 * or is negative counts as 0. The gauge reads the level when it needs it: for the PACK voltage of
 * DAStatus1 (see "Registers" above), for a shutdown command that ends both times, and in every tick of a
 * shutdown sequence and of SHUTDOWN.
 *
 * VGauge_InjectPermanentFail: fault injection of the simulation. The bits are added to PFStatus.
 *
 * VGauge_OperationStatus: the OperationStatus word as the gauge holds it, for a flag pin of the board; 0 in
 * SHUTDOWN. VGauge_IsShutDown: 1 while the gauge is in SHUTDOWN.
 */
void VGauge_SetSeriesCells(uint32_t cells);
void VGauge_SetBusVoltage(float volts);
void VGauge_InjectPermanentFail(uint32_t pf_status_bits);
uint32_t VGauge_OperationStatus(void);
int VGauge_IsShutDown(void);

/*
 * The bus between the host and the gauge, a fault of the simulation. Neither call is a bus transfer.
 *
 * VGauge_SetBusLost: 1 = the host does not reach the gauge. From this call on VGauge_ReadWord,
 * VGauge_WriteWord and VGauge_ReadBlock give VGAUGE_NO_ACKNOWLEDGE and change nothing in the gauge, until
 * the call with 0. A level: VGauge_PowerOn puts it back to 0, the reset of a wake-up from SHUTDOWN does
 * not. Nothing else changes: VGauge_Step, the FET pins and what a board model reads go on as before.
 *
 * bms_dut_bus_lost_v2: the optional entry of the platform for this fault (dut/interface/bms_dut_v2_bus.h).
 * The virtual gauge defines it itself, so a build with the virtual gauge has it and no other file of such
 * a build defines it. It calls VGauge_SetBusLost.
 */
void VGauge_SetBusLost(int lost);
void bms_dut_bus_lost_v2(int32_t lost);

#endif
