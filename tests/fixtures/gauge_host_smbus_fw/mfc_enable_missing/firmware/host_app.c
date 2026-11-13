/*
 * Gauge IC + host MCU example with SMBus, firmware part: the host MCU application, the firmware under
 * test (see host_app.h). Internal state: the status block.
 */

#include "host_app.h"

#include <stddef.h>

#include "board.h"

#define CHARGE_SIDE     (HOST_PROT_COV | HOST_PROT_OCC)
#define DISCHARGE_SIDE  (HOST_PROT_CUV | HOST_PROT_OCD)
#define TEMPERATURE     (HOST_PROT_OT | HOST_PROT_UT)

static HostStatus s_status;

/* The protections of the gauge that are tripped, from its safety status word. */
static uint32_t tripped_protections(uint32_t safety_status)
{
    uint32_t tripped = 0UL;

    if ((safety_status & GAUGE_SAFETY_COV) != 0UL) {
        tripped |= HOST_PROT_COV;
    }
    if ((safety_status & GAUGE_SAFETY_CUV) != 0UL) {
        tripped |= HOST_PROT_CUV;
    }
    if ((safety_status & GAUGE_SAFETY_OCC1) != 0UL) {
        tripped |= HOST_PROT_OCC;
    }
    if ((safety_status & GAUGE_SAFETY_OCD1) != 0UL) {
        tripped |= HOST_PROT_OCD;
    }
    if ((safety_status & (GAUGE_SAFETY_OTC | GAUGE_SAFETY_OTD)) != 0UL) {
        tripped |= HOST_PROT_OT;
    }
    if ((safety_status & (GAUGE_SAFETY_UTC | GAUGE_SAFETY_UTD)) != 0UL) {
        tripped |= HOST_PROT_UT;
    }
    return tripped;
}

void Host_Init(void)
{
    s_status.gauge.cell_voltage_1_mv = 0U;
    s_status.gauge.cell_voltage_2_mv = 0U;
    s_status.gauge.current_ma = 0;
    s_status.gauge.temperature_dk = 0U;
    s_status.gauge.relative_soc_pct = 0U;
    s_status.gauge.safety_status = 0UL;
    s_status.gauge.operation_status = 0UL;
    s_status.flags = 0UL;
    s_status.protections = 0UL;
    s_status.polls = 0U;
    s_status.valid_polls = 0U;
    s_status.failed_reads = 0U;
    s_status.failed_polls_in_a_row = 0U;
    s_status.last_valid_poll_ms = Board_Millis();
    s_status.trip_events = 0U;
    s_status.emergency_shutdown = 0;
    s_status.supply_hold = 1;
    GaugeDrv_Init();
    Board_SetSupplyHold(1);
}

const HostStatus *Host_GetStatus(void)
{
    return &s_status;
}

void Host_Poll(void)
{
    uint32_t flags = s_status.flags & HOST_FLAG_GAUGE_LOST;     /* the latch stays */
    uint32_t now_ms = Board_Millis();
    uint32_t tripped;
    uint32_t risen;
    uint32_t i;
    int want_shutdown;
    int in_shutdown;

    s_status.polls += 1U;
    s_status.failed_reads = GaugeDrv_ReadAll(&s_status.gauge);

    if (s_status.failed_reads != 0U) {
        /* No valid data in this poll: report it and ask for both FETs off. */
        flags |= HOST_FLAG_NO_GAUGE_DATA;
        s_status.failed_polls_in_a_row += 1U;
        want_shutdown = 1;
    } else {
        s_status.failed_polls_in_a_row = 0U;
        s_status.valid_polls += 1U;
        s_status.last_valid_poll_ms = now_ms;
        tripped = tripped_protections(s_status.gauge.safety_status);
        risen = tripped & ~s_status.protections;
        for (i = 0U; i < HOST_PROT_COUNT; ++i) {
            if ((risen & (1UL << i)) != 0UL) {
                s_status.trip_events += 1U;
            }
        }
        s_status.protections = tripped;
        if ((tripped & CHARGE_SIDE) != 0UL) {
            flags |= HOST_FLAG_CHARGE_SIDE;
        }
        if ((tripped & DISCHARGE_SIDE) != 0UL) {
            flags |= HOST_FLAG_DISCHARGE_SIDE;
        }
        if ((tripped & TEMPERATURE) != 0UL) {
            flags |= HOST_FLAG_TEMPERATURE;
        }
        /* A temperature fault opens both FETs; the gauge alone disables only the direction in use. */
        want_shutdown = ((flags & HOST_FLAG_TEMPERATURE) != 0UL) ? 1 : 0;
    }

    if ((now_ms - s_status.last_valid_poll_ms) >= HOST_GAUGE_LOST_MS) {
        /* The gauge is lost: latch it and let the supply of the board go. */
        flags |= HOST_FLAG_GAUGE_LOST;
        s_status.supply_hold = 0;
        Board_SetSupplyHold(0);
    }

    /* Command the gauge only when its FET state must change. After a failed read the state is the last
       one the host could read. */
    in_shutdown = ((s_status.gauge.operation_status & GAUGE_OP_EMSHUT) != 0UL) ? 1 : 0;
    if (want_shutdown != 0 && in_shutdown == 0) {
        (void)GaugeDrv_EnterEmergencyFetShutdown();
    } else if (want_shutdown == 0 && in_shutdown != 0) {
        (void)GaugeDrv_ExitEmergencyFetShutdown();
    } else {
        /* the gauge is already in the state the host wants */
    }

    s_status.emergency_shutdown = want_shutdown;
    s_status.flags = flags;
}
