/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), firmware part: the state of charge the
 * host estimates. A pack with a battery monitor has no gauge IC, so the host MCU computes the state of
 * charge itself.
 *
 * The algorithm is the one of foxBMS 2 (Fraunhofer IISB, BSD-3-Clause): coulomb counting of the measured
 * current, and a recalibration from the open-circuit voltage of the lowest, the highest and the average
 * cell while the pack rests. soc_counting.c carries the licence notice of foxBMS 2 and lists what was
 * changed for this example.
 */

#ifndef SOC_COUNTING_H
#define SOC_COUNTING_H

#include <stdint.h>

/* The current flow of the pack as foxBMS 2 classifies it (bms.h, BMS_CURRENT_FLOW_STATE_e). */
typedef enum {
    SOC_FLOW_CHARGING = 0,
    SOC_FLOW_DISCHARGING = 1,
    SOC_FLOW_RELAXATION = 2,
    SOC_FLOW_AT_REST = 3
} SocFlowState;

typedef struct {
    int initialized;                /* 1 once the first measurement has set the state of charge */
    float minimum_perc;             /* state of charge of the lowest cell [%] */
    float average_perc;             /* of the average cell [%] */
    float maximum_perc;             /* of the highest cell [%] */
    float charge_throughput_as;     /* charge counted in the charging direction [A s] */
    float discharge_throughput_as;  /* charge counted otherwise [A s] */
    SocFlowState flow;
    uint32_t rest_timer_ms;         /* time left until the pack counts as resting */
    uint32_t recalibrations;        /* polls in which the state of charge was set from the open-circuit voltage */
} SocState;

/*
 * The values of this example. foxBMS 2 keeps them in battery_system_cfg.h and battery_cell_cfg.c.
 * - Capacity of a series group: 4 cells in parallel of 4850 mAh. The M50T specification Rev.0 states its
 *   currents in mA with 1C = 4,850 mA (docs/references.md); the virtual pack of the platform has the
 *   capacity identified from measured data (4.860 Ah per cell), so firmware and pack differ a little, as
 *   on a real pack.
 * - Rest: below 200 mA for 600 s, the defaults of foxBMS 2 (BS_REST_CURRENT_mA = 200,
 *   BS_RELAXATION_PERIOD_10ms = 60000 in conf/bms/battery_system_cfg.json).
 */
#define SOC_STRING_CAPACITY_MAH     19400.0f
#define SOC_REST_CURRENT_MA         200
#define SOC_RELAXATION_PERIOD_MS    600000UL

/* Before the first measurement: not initialized, not resting. */
void Soc_Init(SocState *soc);

/*
 * One period of the estimation. `current_ma` is the measured pack current, positive while charging. The
 * cell voltages are those just measured. `time_step_ms` is the time since the previous call.
 */
void Soc_Update(SocState *soc, int32_t current_ma, int16_t minimum_cell_mv, int16_t maximum_cell_mv,
                int16_t average_cell_mv, uint32_t time_step_ms);

/* State of charge [%] of a cell at rest with this voltage, from the open-circuit voltage table. */
float Soc_FromVoltage(int16_t voltage_mv);

#endif
