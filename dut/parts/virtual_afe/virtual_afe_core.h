/*
 * Platform part "virtual_afe": the core of a virtual analog front end (AFE, a battery monitor IC). It is a
 * MODEL, not firmware under test. The platform compiles these two files with a drafted adapter of host
 * firmware that reads an AFE, decides the protections itself and switches the FETs through that IC.
 *
 * The part measures and obeys. It decides nothing:
 *  - it holds one measurement of the virtual pack per control period, in SI units;
 *  - it holds the two FET requests its host wrote and gives them back as the FET pins;
 *  - it says when a new measurement is there, as a flag the host clears and as the level of an alert pin.
 * It has no threshold, no delay and no protection, and it compares no measured value with a limit. The
 * protections that an AFE has in hardware (over-voltage, under-voltage, over-current, short circuit) are NOT
 * modelled: with this part the FETs change only when the host writes them.
 *
 * It has no register map either. The registers of a concrete IC (addresses, raw counts, gain and offset, bit
 * positions, registers that only keep what the host wrote) are a register front on top of this part, written
 * from the document of that IC. The front translates: a measurement register is a value of this part in the
 * unit of the document, a FET bit is handed to this part, a data-ready bit is the flag of this part.
 * (dut/examples/afe_host_i2c has a model of one IC, the TI BQ76952, with its own register map; this part is
 * not that model and shares no code with it.)
 *
 * Cell voltages: the platform gives the DUT the highest and the lowest series-group voltage only. Cell 1
 * reads the highest, cell 2 the lowest and every further cell their mean; a pack of one cell reads the
 * highest. The stack voltage is the sum of the cells. A front for a board that wires the highest or the lowest
 * cell to another input takes VAfeCore_HighestCellVoltageV, VAfeCore_LowestCellVoltageV and
 * VAfeCore_MeanCellVoltageV and places them itself.
 *
 * Validity: a measurement is valid when its four values are finite, no voltage is negative, the highest is
 * not below the lowest and the temperature is within -100 ... 200 degC (the range of the platform contract).
 * A measurement that is not valid is not held: the values of the last valid one stay, VAfeCore_MeasurementValid
 * gives 0 and no new-measurement flag is set. A register front then does not acknowledge a read of a
 * measurement register, which the host sees as a failed transfer. The FET requests stay as the host wrote them.
 *
 * The new-measurement flag: an AFE converts with a period of its own (VAfeCore_SetMeasurementPeriod, in ms; 0,
 * the default, is every control period). The part adds up the control periods it is given and sets the flag
 * with the first valid measurement at or after the end of each period; the time left over counts for the next
 * one. The flag stays set until the host clears it (VAfeCore_ClearNewMeasurement), and the alert pin is high
 * while it is set. The values themselves are those of the last valid measurement in every control period: the
 * part does not model the conversion time of an ADC.
 *
 * Power-on (VAfeCore_PowerOn): no measurement, both FET requests off, the flag clear, the time at 0. The number
 * of cells and the measurement period are wiring and configuration of the board and stay.
 *
 * The state of the part can be taken and put back (VAfeCore_GetState, VAfeCore_SetState). That is for an adapter
 * of firmware whose main() never returns: such an adapter enters main() again for every control period, the
 * start-up code of the firmware then writes the registers of the IC once more, and the adapter puts the part back
 * to the state from before that start-up, so that the FET requests and the flag are what the firmware last made
 * them.
 */

#ifndef VIRTUAL_AFE_CORE_H
#define VIRTUAL_AFE_CORE_H

#include <stdint.h>

#define VAFE_CORE_MAX_CELLS         32U     /* cells in series the part can hold */
#define VAFE_CORE_DEFAULT_CELLS     3U      /* until VAfeCore_SetSeriesCells says otherwise */
#define VAFE_CORE_TEMP_MIN_C        (-100.0f)
#define VAFE_CORE_TEMP_MAX_C        (200.0f)

/* Power-on reset (see above). */
void VAfeCore_PowerOn(void);

/* The number of cells in series the host is written for, 1 ... VAFE_CORE_MAX_CELLS; another number is ignored.
   Kept over VAfeCore_PowerOn. */
void VAfeCore_SetSeriesCells(uint32_t cells);
uint32_t VAfeCore_SeriesCells(void);

/* The period of the measurements of the IC in ms; 0 is every control period. Kept over VAfeCore_PowerOn. */
void VAfeCore_SetMeasurementPeriod(uint32_t period_ms);

/* One measurement of the virtual pack, in the units of the platform contract, and the control period in ms
   that has passed since the measurement before. Call it once per control period, before the host runs. */
void VAfeCore_Measure(float max_group_voltage_v, float min_group_voltage_v, float pack_current_a,
                      float temperature_c, uint32_t period_ms);

/* 1 while the last measurement was valid; 0 before the first one and after one that was not. */
int VAfeCore_MeasurementValid(void);

/* The last valid measurement, in SI units (0 before the first one). A cell is counted from 1; a cell the
   pack does not have reads 0. A current into the pack (charging) is positive, as in the contract. */
float VAfeCore_CellVoltageV(uint32_t cell);
float VAfeCore_HighestCellVoltageV(void);
float VAfeCore_LowestCellVoltageV(void);
float VAfeCore_MeanCellVoltageV(void);
float VAfeCore_StackVoltageV(void);
float VAfeCore_CurrentA(void);
float VAfeCore_TemperatureC(void);

/* The FET requests of the host (0: off, another value: on) and the FET pins, which are these requests. */
void VAfeCore_SetChargeFet(int on);
void VAfeCore_SetDischargeFet(int on);
int VAfeCore_ChargeFetOn(void);
int VAfeCore_DischargeFetOn(void);

/* The new-measurement flag (see above): 1 from the measurement that ended a period until the host clears it. */
int VAfeCore_NewMeasurement(void);
void VAfeCore_ClearNewMeasurement(void);

/* The level of the alert pin: 1 while the new-measurement flag is set. */
int VAfeCore_AlertPin(void);

/* Simulated time since power-on in ms: the sum of the control periods given to VAfeCore_Measure. */
uint32_t VAfeCore_TimeMs(void);

/* Everything VAfeCore_PowerOn resets, as one value (see above). */
typedef struct {
    int32_t valid;              /* the last measurement was valid */
    float max_v;                /* the last valid measurement */
    float min_v;
    float current_a;
    float temperature_c;
    int32_t charge_on;          /* the FET requests of the host */
    int32_t discharge_on;
    int32_t new_measurement;    /* the flag */
    uint32_t since_ms;          /* time since the measurement that last ended a period */
    uint32_t time_ms;           /* time since power-on */
} VAfeCoreState;

void VAfeCore_GetState(VAfeCoreState *state);
void VAfeCore_SetState(const VAfeCoreState *state);

#endif
