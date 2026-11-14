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
    s_status.power_on_ms = s_status.last_valid_poll_ms;
    s_status.low_voltage_polls = 0U;
    s_status.low_voltage_since_ms = 0U;
    s_status.inputs.charge_request = 1;
    s_status.inputs.discharge_request = 1;
    s_status.inputs.shutdown_request = 0;
    s_status.inputs.system_heard = 1;
    s_status.last_system_heard_ms = s_status.last_valid_poll_ms;
    s_status.shutdown_request_polls = 0U;
    s_status.report.charge_voltage_mv = 0U;
    s_status.report.charge_current_ma = 0U;
    s_status.report.charge_limit_ma = 0U;
    s_status.report.discharge_limit_ma = 0U;
    s_status.report.alive_counter = 0U;
    s_status.report.fault = 0U;
    s_status.report.power_mode = BOARD_POWER_RUN;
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

/*
 * Policy 5, on a poll with valid data. Returns 1 when the idle pack has been at low voltage long enough
 * for the host to let its supply go.
 */
static int idle_pack_is_at_low_voltage(uint32_t now_ms)
{
    int below = ((s_status.gauge.operation_status & GAUGE_OP_SDV) != 0UL) ? 1 : 0;
    int charging = (s_status.gauge.current_ma >= HOST_CHARGE_DETECT_MA) ? 1 : 0;
    int loaded = (s_status.gauge.current_ma >= HOST_LOW_VOLTAGE_NO_LOAD_MA ||
                  s_status.gauge.current_ma <= -HOST_LOW_VOLTAGE_NO_LOAD_MA) ? 1 : 0;
    int grace_over = ((now_ms - s_status.power_on_ms) >= HOST_BOOT_GRACE_MS) ? 1 : 0;

    if (below == 0 || charging != 0 || loaded != 0 || grace_over == 0) {
        s_status.low_voltage_polls = 0U;
        return 0;
    }
    if (s_status.low_voltage_polls == 0U) {
        s_status.low_voltage_since_ms = now_ms;
    }
    if (s_status.low_voltage_polls < HOST_LOW_VOLTAGE_CONFIRM_POLLS) {
        s_status.low_voltage_polls += 1U;
    }
    return ((now_ms - s_status.low_voltage_since_ms) >= HOST_LOW_VOLTAGE_HOLD_MS &&
            s_status.low_voltage_polls >= HOST_LOW_VOLTAGE_CONFIRM_POLLS) ? 1 : 0;
}

/*
 * The report of this poll. `fets_open` is 1 when the host asks for both FETs off, `shutting_down` when the
 * system asked the pack to shut down.
 */
static void send_report(uint32_t flags, int fets_open, int shutting_down)
{
    int has_data = ((flags & HOST_FLAG_NO_GAUGE_DATA) == 0UL) ? 1 : 0;
    int may_charge = (has_data != 0 && fets_open == 0 && s_status.inputs.charge_request != 0 &&
                      (s_status.protections & CHARGE_SIDE) == 0UL) ? 1 : 0;
    int may_discharge = (has_data != 0 && fets_open == 0 && s_status.inputs.discharge_request != 0 &&
                         (s_status.protections & DISCHARGE_SIDE) == 0UL) ? 1 : 0;
    int ask_charger = (may_charge != 0 && s_status.gauge.relative_soc_pct < 100U) ? 1 : 0;

    int fault = (has_data == 0 || s_status.protections != 0UL ||
                 (flags & (HOST_FLAG_GAUGE_LOST | HOST_FLAG_SYSTEM_LOST)) != 0UL) ? 1 : 0;
    int off = (shutting_down != 0 || s_status.supply_hold == 0) ? 1 : 0;

    s_status.report.charge_voltage_mv = (uint16_t)((ask_charger != 0) ? HOST_CHARGE_VOLTAGE_MV : 0U);
    s_status.report.charge_current_ma = (uint16_t)((ask_charger != 0) ? HOST_CHARGE_CURRENT_MA : 0U);
    s_status.report.charge_limit_ma = (uint16_t)((may_charge != 0) ? HOST_CHARGE_LIMIT_MA : 0U);
    s_status.report.discharge_limit_ma = (uint16_t)((may_discharge != 0) ? HOST_DISCHARGE_LIMIT_MA : 0U);
    s_status.report.alive_counter = (uint8_t)((s_status.report.alive_counter + 1U) & 0xFFU);
    s_status.report.fault = (uint8_t)fault;
    s_status.report.power_mode = (uint8_t)((off != 0) ? BOARD_POWER_SHUTDOWN : BOARD_POWER_RUN);
    Board_SendReport(&s_status.report);
}

void Host_Poll(void)
{
    uint32_t flags = s_status.flags &
                     (HOST_FLAG_GAUGE_LOST | HOST_FLAG_LOW_VOLTAGE_CUT | HOST_FLAG_SHUTDOWN_REQUEST);   /* the latches stay */
    uint32_t now_ms = Board_Millis();
    uint32_t tripped;
    uint32_t risen;
    uint32_t i;
    int want_shutdown;
    int in_shutdown;
    int shutting_down;

    Board_ReadInputs(&s_status.inputs);
    s_status.polls += 1U;
    s_status.failed_reads = GaugeDrv_ReadAll(&s_status.gauge);

    if (s_status.failed_reads != 0U) {
        /* No valid data in this poll: report it and ask for both FETs off. */
        flags |= HOST_FLAG_NO_GAUGE_DATA;
        s_status.failed_polls_in_a_row += 1U;
        s_status.low_voltage_polls = 0U;        /* policy 5 counts polls with data only */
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
        if (idle_pack_is_at_low_voltage(now_ms) != 0) {
            /* Nobody charges this pack and its own electronics drain it: latch and let the supply go. */
            flags |= HOST_FLAG_LOW_VOLTAGE_CUT;
            s_status.supply_hold = 0;
            Board_SetSupplyHold(0);
        }
    }

    if ((now_ms - s_status.last_valid_poll_ms) >= HOST_GAUGE_LOST_MS) {
        /* The gauge is lost: latch it and let the supply of the board go. */
        flags |= HOST_FLAG_GAUGE_LOST;
        s_status.supply_hold = 0;
        Board_SetSupplyHold(0);
    }

    /* The system the pack is built into: policies 6 to 8. */
    if (s_status.inputs.charge_request == 0 && s_status.inputs.discharge_request == 0) {
        flags |= HOST_FLAG_OUTPUT_NOT_WANTED;
        want_shutdown = 1;
    }
    if (s_status.inputs.system_heard != 0) {
        s_status.last_system_heard_ms = now_ms;
    } else if ((now_ms - s_status.last_system_heard_ms) >= HOST_SYSTEM_LOST_MS) {
        flags |= HOST_FLAG_SYSTEM_LOST;
        want_shutdown = 1;
    } else {
        /* not heard, but not for long enough to count as lost */
    }
    if (s_status.inputs.shutdown_request == 0) {
        s_status.shutdown_request_polls = 0U;
    } else if (s_status.shutdown_request_polls < HOST_SHUTDOWN_REQUEST_POLLS) {
        s_status.shutdown_request_polls += 1U;
    } else {
        /* the request has already held long enough */
    }
    if (s_status.shutdown_request_polls >= HOST_SHUTDOWN_REQUEST_POLLS) {
        flags |= HOST_FLAG_SHUTDOWN_REQUEST;
    }
    shutting_down = ((flags & HOST_FLAG_SHUTDOWN_REQUEST) != 0UL) ? 1 : 0;
    if (shutting_down != 0) {
        want_shutdown = 1;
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

    if (shutting_down != 0 && in_shutdown != 0 && s_status.failed_reads == 0U) {
        /* The gauge confirms in this poll that its FETs are shut down: let the supply of the board go. */
        s_status.supply_hold = 0;
        Board_SetSupplyHold(0);
    }

    s_status.emergency_shutdown = want_shutdown;
    s_status.flags = flags;
    send_report(flags, want_shutdown, shutting_down);
}
