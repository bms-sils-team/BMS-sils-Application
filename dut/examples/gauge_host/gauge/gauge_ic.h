/*
 * Gauge IC + host MCU example (dut/examples/gauge_host), part 1 of 3: the gauge IC as the host MCU sees it.
 *
 * A pack of this type has a gas-gauge / protector IC that measures the cells, runs the first-level
 * protections and drives the charge and discharge FETs itself. The host MCU reads the gauge and adds the
 * system policy. Here the gauge is a MODEL (gauge_ic_model.c), not firmware under test. The firmware
 * under test is the host application (../host/host_app.c).
 *
 * The model has the structure of the first-level protections of a TI BQ41Z50 (technical reference manual
 * SLUUCP8A, chapter 2: sections 2.2, 2.4, 2.5, 2.6, 2.9, 2.10, 2.13 and 2.14): a protection trips when
 * its condition holds for its delay, the gauge then disables charging or discharging, and the protection
 * recovers when its recovery condition holds for the recovery delay.
 *
 * Simplifications (decision of the team lead, 2026-11-13: the gauge values are the values of the virtual
 * pack):
 *  - a reading is the value of the virtual pack, without the measurement error, the resolution or the
 *    update period of a real gauge;
 *  - thresholds and delays are the DUT configuration of the platform, which plays the part of the
 *    gauge's data flash; delays count ticks, and no extra reaction time is added;
 *  - one over-temperature and one under-temperature setting serve both directions; the gauge disables
 *    the direction in use, as the manual describes for its charge and discharge variants;
 *  - no second protection level, no latch counters, no permanent failure and no gauging (state of
 *    charge).
 *
 * The model keeps no state of its own: the caller hands the state in and takes the new state out.
 */

#ifndef GAUGE_IC_H
#define GAUGE_IC_H

#include <stdint.h>

#define GAUGE_PROTECTIONS   6U

/* Protection index, also the bit number in GaugeReadings.safety_status. */
#define GAUGE_COV   0U   /* cell over-voltage */
#define GAUGE_CUV   1U   /* cell under-voltage */
#define GAUGE_OCC   2U   /* over-current in charge */
#define GAUGE_OCD   3U   /* over-current in discharge */
#define GAUGE_OT    4U   /* over-temperature */
#define GAUGE_UT    5U   /* under-temperature */

#define GAUGE_SAFETY_BIT(p)     (1UL << (p))
#define GAUGE_SAFETY_ALL        (0x3FUL)

/* GaugeReadings.operation_status: what the gauge itself does with the FETs. */
#define GAUGE_OP_XCHG   (1UL << 0)   /* charging is disabled by the gauge */
#define GAUGE_OP_XDSG   (1UL << 1)   /* discharging is disabled by the gauge */

/* Limits of a plausible temperature reading [degC]. */
#define GAUGE_TEMP_MIN_C    (-100.0f)
#define GAUGE_TEMP_MAX_C    (200.0f)

/* One protection: trip threshold and delay, recovery threshold and delay (delays in ticks, >= 1). */
typedef struct {
    float trip;
    float recovery;
    uint32_t trip_ticks;
    uint32_t recovery_ticks;
} GaugeProtectionSetting;

/* The protection settings of the gauge (the part of the data flash this model uses). */
typedef struct {
    GaugeProtectionSetting protection[GAUGE_PROTECTIONS];
} GaugeSettings;

/* Delay counter and trip state of every protection. */
typedef struct {
    uint32_t count[GAUGE_PROTECTIONS];
    int32_t tripped[GAUGE_PROTECTIONS];
} GaugeState;

/* What the virtual pack delivers in one tick. */
typedef struct {
    float max_cell_voltage_v;   /* highest series-group voltage [V] */
    float min_cell_voltage_v;   /* lowest series-group voltage [V] */
    float current_a;            /* pack current, + charge / - discharge [A] */
    float temperature_c;        /* cell temperature [degC] */
} GaugePackValues;

/* What the host reads from the gauge in one tick. */
typedef struct {
    float max_cell_voltage_v;
    float min_cell_voltage_v;
    float current_a;
    float temperature_c;
    uint32_t safety_status;     /* GAUGE_SAFETY_BIT(p) is set while protection p is tripped */
    uint32_t operation_status;  /* GAUGE_OP_XCHG, GAUGE_OP_XDSG */
    int32_t data_valid;         /* 0: the gauge has no valid measurement or no valid settings in this tick */
} GaugeReadings;

/*
 * One tick of the gauge. With an implausible pack value, invalid settings or an invalid state the gauge
 * goes to its safe state: every protection tripped, charging and discharging disabled, data_valid = 0.
 */
void GaugeIc_Step(const GaugeSettings *settings,
                  const GaugePackValues *pack,
                  const GaugeState *state_in,
                  GaugeState *state_out,
                  GaugeReadings *readings);

#endif
