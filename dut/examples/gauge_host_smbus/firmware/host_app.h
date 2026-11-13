/*
 * Gauge IC + host MCU example with SMBus (dut/examples/gauge_host_smbus), firmware part: the host MCU
 * application. This is the firmware under test, written like firmware for an MCU: it has an init and a
 * periodic function, talks to the gauge through its driver, and keeps its state in static variables.
 *
 * In a pack of this type the gauge IC already disables charging or discharging when one of its
 * protections trips. Once per control period the host polls the gauge and adds its own policy:
 *
 *  1. A failed read: the host reports that it has no gauge data and asks for both FETs off.
 *  2. A temperature fault of the gauge: emergency FET shutdown. The gauge alone disables only the
 *     direction in use.
 *  3. A voltage or current fault of the gauge: nothing to add, the gauge blocks that direction and the
 *     other one stays open (a pack in under-voltage must still accept charge).
 *  4. No valid poll for HOST_GAUGE_LOST_MS: the gauge counts as lost. The host latches this and lets the
 *     supply of the board go (self power cut).
 *  5. An idle pack at low voltage: the board itself draws current, so a pack that nobody charges is
 *     drained by its own electronics. When the gauge reports that the lowest cell is below its shutdown
 *     voltage ([SDV]) while the pack carries no load and is not being charged, and that holds for
 *     HOST_LOW_VOLTAGE_HOLD_MS and HOST_LOW_VOLTAGE_CONFIRM_POLLS polls in a row, the host latches this
 *     and lets the supply of the board go. Not in the first HOST_BOOT_GRACE_MS after power-on: a charger
 *     that has just been connected must get the time to start charging.
 *
 * The host changes the FETs only by commands to the gauge over SMBus.
 */

#ifndef HOST_APP_H
#define HOST_APP_H

#include <stdint.h>

#include "gauge_drv.h"

/* HostStatus.flags */
#define HOST_FLAG_NO_GAUGE_DATA     (1UL << 0)   /* a transfer of the last poll failed */
#define HOST_FLAG_TEMPERATURE       (1UL << 1)   /* over- or under-temperature reported by the gauge */
#define HOST_FLAG_CHARGE_SIDE       (1UL << 2)   /* over-voltage or over-current in charge */
#define HOST_FLAG_DISCHARGE_SIDE    (1UL << 3)   /* under-voltage or over-current in discharge */
#define HOST_FLAG_GAUGE_LOST        (1UL << 4)   /* latched: no valid poll for HOST_GAUGE_LOST_MS */
#define HOST_FLAG_LOW_VOLTAGE_CUT   (1UL << 5)   /* latched: self power cut of an idle pack at low voltage */

/* HostStatus.protections: the protections of the gauge that are tripped, as the host reports them. */
#define HOST_PROT_COV   (1UL << 0)   /* cell over-voltage */
#define HOST_PROT_CUV   (1UL << 1)   /* cell under-voltage */
#define HOST_PROT_OCC   (1UL << 2)   /* over-current in charge */
#define HOST_PROT_OCD   (1UL << 3)   /* over-current in discharge */
#define HOST_PROT_OT    (1UL << 4)   /* over-temperature, in charge or in discharge */
#define HOST_PROT_UT    (1UL << 5)   /* under-temperature, in charge or in discharge */
#define HOST_PROT_COUNT 6U

#define HOST_POLL_PERIOD_MS         100U         /* Host_Poll is called once per period */
#define HOST_GAUGE_LOST_MS          3000U

/* Self power cut of an idle pack at low voltage (policy 5). */
#define HOST_LOW_VOLTAGE_NO_LOAD_MA     500      /* a current of this size or more, in either direction: under load */
#define HOST_CHARGE_DETECT_MA           200      /* a charge current of this size or more: being charged */
#define HOST_LOW_VOLTAGE_HOLD_MS        2000U
#define HOST_LOW_VOLTAGE_CONFIRM_POLLS  10U
#define HOST_BOOT_GRACE_MS              120000U

typedef struct {
    GaugeData gauge;                    /* the values of the last transfers that worked */
    uint32_t flags;                     /* HOST_FLAG_* */
    uint32_t protections;               /* HOST_PROT_* of the last valid poll */
    uint32_t polls;                     /* polls since Host_Init */
    uint32_t valid_polls;               /* polls without a failed transfer */
    uint32_t failed_reads;              /* failed transfers in the last poll */
    uint32_t failed_polls_in_a_row;
    uint32_t last_valid_poll_ms;        /* board time of the last poll without a failed transfer */
    uint32_t power_on_ms;               /* board time of Host_Init */
    uint32_t low_voltage_polls;         /* polls in a row in which the condition of policy 5 held */
    uint32_t low_voltage_since_ms;      /* board time of the first of them */
    uint32_t trip_events;               /* how often a protection of the gauge went from clear to set */
    int32_t emergency_shutdown;         /* 1: the host asks for both FETs off */
    int32_t supply_hold;                /* level of the supply-hold pin */
} HostStatus;

/* Power-on: clears the state and holds the supply. */
void Host_Init(void);

/* One control period. */
void Host_Poll(void);

/* The state of the host, for reporting. */
const HostStatus *Host_GetStatus(void);

#endif
