/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), firmware part: the host MCU application.
 * This is the firmware under test, written like firmware for an MCU: an init and a periodic function, a
 * driver for the battery monitor, and its state in static variables.
 *
 * In a pack of this type the battery monitor (here a TI BQ76952) only measures and drives the FETs; the
 * host MCU makes every protection decision. At start-up the host switches the protections of the monitor
 * off (Enabled Protections A, B, C = 0), sets the current unit to 10 mA, leaves FET Test mode ([FET_EN])
 * and keeps both FETs off until its first poll. Once per control period it then:
 *
 *  1. reads the cell voltages, the CC2 current and the TS1 temperature over I2C;
 *  2. runs the six protections of the requirement set on these values, in the units of the monitor
 *     (1 mV, 10 mA, 0.1 K): a protection trips on the N-th consecutive poll that meets its trip condition
 *     (inclusive comparison) and recovers on the M-th consecutive poll that meets its recovery condition;
 *     a poll that does not meet it starts the count again;
 *  3. switches the FETs with the FET_CONTROL subcommand: charging is blocked by over-voltage, over-current
 *     in charge, over- and under-temperature; discharging by under-voltage, over-current in discharge,
 *     over- and under-temperature;
 *  4. estimates the state of charge (soc_counting.c, the algorithm of foxBMS 2).
 *
 * A failed transfer is a failed measurement: the host holds both FETs off with its CFETOFF and DFETOFF
 * pins (it cannot send commands over a failed bus), counts every protection as tripped and starts their
 * recovery counts again. Unusable protection settings are treated the same way, with the FETs switched off
 * over I2C.
 */

#ifndef HOST_APP_H
#define HOST_APP_H

#include <stdint.h>

#include "soc_counting.h"

#define HOST_POLL_PERIOD_MS     100U    /* Host_Poll is called once per period */
#define HOST_SERIES_CELLS       3U      /* series groups of the pack (M50T 3S4P) */

/* The protections, in the order of the platform contract (dut/interface/bms_dut_v2.h). */
#define HOST_CHANNELS           6U
#define HOST_COV                0U      /* cell over-voltage: the highest cell */
#define HOST_CUV                1U      /* cell under-voltage: the lowest cell */
#define HOST_OCC                2U      /* over-current in charge */
#define HOST_OCD                3U      /* over-current in discharge */
#define HOST_OT                 4U      /* over-temperature */
#define HOST_UT                 5U      /* under-temperature */

/* HostStatus.flags */
#define HOST_FLAG_NO_AFE_DATA       (1UL << 0)  /* a transfer of the last poll failed: FETs held off by the pins */
#define HOST_FLAG_AFE_NOT_SET_UP    (1UL << 1)  /* the start-up configuration of the monitor has not succeeded */
#define HOST_FLAG_SETTINGS_INVALID  (1UL << 2)  /* the protection settings are not usable: both FETs off */

/* One protection as the settings give it: thresholds in V, A or degC, delays in polls. */
typedef struct {
    float trip;
    float recovery;
    uint32_t trip_polls;
    uint32_t recovery_polls;
} HostLimit;

/* The protection settings. On a board they are read from data flash; in the SILS the simulation writes
   the settings of the requirement set (sim/sim_entry.c). */
typedef struct {
    HostLimit limit[HOST_CHANNELS];
} HostSettings;

typedef struct {
    uint32_t flags;
    uint32_t count[HOST_CHANNELS];      /* consecutive polls toward a trip or a recovery */
    int32_t tripped[HOST_CHANNELS];
    int16_t cell_mv[HOST_SERIES_CELLS]; /* the last valid reading */
    int16_t maximum_cell_mv;
    int16_t minimum_cell_mv;
    int16_t average_cell_mv;
    int32_t current_ma;                 /* positive while charging */
    int16_t temperature_dk;             /* TS1 [0.1 K] */
    uint8_t fet_control;                /* the FET_CONTROL byte last sent */
    SocState soc;
} HostStatus;

void Host_Init(void);
void Host_SetSettings(const HostSettings *settings);
void Host_Poll(void);
const HostStatus *Host_GetStatus(void);

#endif
