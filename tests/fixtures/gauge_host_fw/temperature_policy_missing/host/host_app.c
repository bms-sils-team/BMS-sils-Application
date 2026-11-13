/*
 * Gauge IC + host MCU example, part 2 of 3: the host MCU application, the firmware under test
 * (see host_app.h). Pure C, no HAL, no state.
 */

#include "host_app.h"

#include <stddef.h>

#define CHARGE_SIDE_BITS        (GAUGE_SAFETY_BIT(GAUGE_COV) | GAUGE_SAFETY_BIT(GAUGE_OCC))
#define DISCHARGE_SIDE_BITS     (GAUGE_SAFETY_BIT(GAUGE_CUV) | GAUGE_SAFETY_BIT(GAUGE_OCD))
#define TEMPERATURE_BITS        (GAUGE_SAFETY_BIT(GAUGE_OT) | GAUGE_SAFETY_BIT(GAUGE_UT))

void HostApp_Step(const GaugeReadings *gauge, HostCommands *commands)
{
    uint32_t flags = 0UL;
    int charge_side;
    int discharge_side;
    int temperature;

    if (commands == NULL) {
        return;
    }

    /* Safe commands first: they stay when the gauge gives no valid data. */
    commands->allow_charge = 0;
    commands->allow_discharge = 0;
    commands->emergency_shutdown = 1;
    commands->fault_flags = HOST_FAULT_GAUGE_DATA;
    if (gauge == NULL || gauge->data_valid == 0) {
        return;
    }

    charge_side = ((gauge->safety_status & CHARGE_SIDE_BITS) != 0UL) ? 1 : 0;
    discharge_side = ((gauge->safety_status & DISCHARGE_SIDE_BITS) != 0UL) ? 1 : 0;
    temperature = ((gauge->safety_status & TEMPERATURE_BITS) != 0UL) ? 1 : 0;

    if (charge_side != 0) {
        flags |= HOST_FAULT_CHARGE_SIDE;
    }
    if (discharge_side != 0) {
        flags |= HOST_FAULT_DISCHARGE_SIDE;
    }
    if (temperature != 0) {
        flags |= HOST_FAULT_TEMPERATURE;
    }

    /* DEFECT of this fixture: the host leaves a temperature fault to the gauge, which disables only the
       direction in use. The other FET stays closed. */
    commands->emergency_shutdown = 0;
    commands->allow_charge = (charge_side == 0) ? 1 : 0;
    commands->allow_discharge = (discharge_side == 0) ? 1 : 0;
    commands->fault_flags = flags;
}
