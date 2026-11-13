/*
 * Gauge IC + host MCU example (dut/examples/gauge_host), part 2 of 3: the host MCU application.
 *
 * This is the firmware under test. In a pack of this type the gauge IC already disables charging or
 * discharging when one of its protections trips (../gauge/gauge_ic.h). The host reads the gauge once per
 * tick and adds the policy the gauge alone does not give:
 *
 *  1. No valid gauge data (failed read, implausible measurement, invalid gauge settings): emergency
 *     shutdown, both FETs off, and the fault is reported.
 *  2. A temperature fault: emergency shutdown, both FETs off. The gauge alone disables only the
 *     direction in use.
 *  3. A voltage or current fault: the host blocks the same direction as the gauge and leaves the other
 *     one open (a pack in under-voltage must still accept charge).
 *
 * The host keeps no state: its commands follow from the readings of the tick. Written for a single
 * stand-alone pack. Commands of a system controller, a self power cut, a shutdown sequence and a state
 * of charge are not part of this example (dut/examples/gauge_host/README.md).
 */

#ifndef HOST_APP_H
#define HOST_APP_H

#include <stdint.h>

#include "gauge_ic.h"

/* HostCommands.fault_flags */
#define HOST_FAULT_GAUGE_DATA       (1UL << 0)   /* the gauge delivered no valid data */
#define HOST_FAULT_TEMPERATURE      (1UL << 1)   /* over- or under-temperature */
#define HOST_FAULT_CHARGE_SIDE      (1UL << 2)   /* over-voltage or over-current in charge */
#define HOST_FAULT_DISCHARGE_SIDE   (1UL << 3)   /* under-voltage or over-current in discharge */

/* What the host commands in one tick. */
typedef struct {
    int32_t allow_charge;           /* 1: the host lets the charge FET close */
    int32_t allow_discharge;        /* 1: the host lets the discharge FET close */
    int32_t emergency_shutdown;     /* 1: the host commands both FETs off */
    uint32_t fault_flags;           /* HOST_FAULT_* */
} HostCommands;

/* One tick of the host application. */
void HostApp_Step(const GaugeReadings *gauge, HostCommands *commands);

#endif
