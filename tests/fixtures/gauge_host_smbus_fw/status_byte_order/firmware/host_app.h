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
 * The host also listens to the system the pack is built into (Board_ReadInputs):
 *
 *  6. The system asks for neither charging nor discharging: the output of the pack is not wanted, and the
 *     host opens both FETs for as long as that holds. Through the gauge the host can only switch both FETs
 *     together, so a request for one direction alone keeps the output on; the host then grants no current
 *     in the other direction in its report.
 *  7. The system controller is not heard for HOST_SYSTEM_LOST_MS: both FETs off until it is heard again.
 *  8. The system asks the pack to shut down, in HOST_SHUTDOWN_REQUEST_POLLS polls in a row: the host
 *     latches this and opens both FETs. In the first poll in which the gauge confirms that its FETs are
 *     shut down, the host lets the supply of the board go.
 *
 * In every poll the host sends its report (Board_SendReport): the charge voltage and current it asks of a
 * charger, the current limits it grants the system, an alive counter, its fault output and its power mode.
 *
 * The host changes the FETs only by commands to the gauge over SMBus.
 */

#ifndef HOST_APP_H
#define HOST_APP_H

#include <stdint.h>

#include "board.h"
#include "gauge_drv.h"

/* HostStatus.flags */
#define HOST_FLAG_NO_GAUGE_DATA     (1UL << 0)   /* a transfer of the last poll failed */
#define HOST_FLAG_TEMPERATURE       (1UL << 1)   /* over- or under-temperature reported by the gauge */
#define HOST_FLAG_CHARGE_SIDE       (1UL << 2)   /* over-voltage or over-current in charge */
#define HOST_FLAG_DISCHARGE_SIDE    (1UL << 3)   /* under-voltage or over-current in discharge */
#define HOST_FLAG_GAUGE_LOST        (1UL << 4)   /* latched: no valid poll for HOST_GAUGE_LOST_MS */
#define HOST_FLAG_LOW_VOLTAGE_CUT   (1UL << 5)   /* latched: self power cut of an idle pack at low voltage */
#define HOST_FLAG_OUTPUT_NOT_WANTED (1UL << 6)   /* the system asks for neither charging nor discharging */
#define HOST_FLAG_SYSTEM_LOST       (1UL << 7)   /* the system controller is not heard for HOST_SYSTEM_LOST_MS */
#define HOST_FLAG_SHUTDOWN_REQUEST  (1UL << 8)   /* latched: the system asked the pack to shut down */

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

/* The system the pack is built into (policies 6 to 8). */
#define HOST_SYSTEM_LOST_MS             2000U
#define HOST_SHUTDOWN_REQUEST_POLLS     3U

/* The report of the host. The numbers are settings for the shipped 3S4P pack of 19440 mAh. */
#define HOST_CHARGE_VOLTAGE_MV          12600U   /* three cells in series at 4200 mV */
#define HOST_CHARGE_CURRENT_MA          3888U    /* 0.2 C */
#define HOST_CHARGE_LIMIT_MA            9720U    /* 0.5 C */
#define HOST_DISCHARGE_LIMIT_MA         19440U   /* 1 C */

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
    BoardInputs inputs;                 /* what reached the board from outside in the last poll */
    uint32_t last_system_heard_ms;      /* board time of the last poll in which the system controller was heard */
    uint32_t shutdown_request_polls;    /* polls in a row in which the system asked for a shutdown */
    BoardReport report;                 /* the last report the host sent */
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
