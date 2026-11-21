/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), firmware part: the host MCU application.
 * What it does is described in host_app.h.
 */

#include "host_app.h"

#include <float.h>
#include <math.h>

#include "board.h"
#include "bq76952.h"

/* 1: a high limit (trip when the value is at or above the trip threshold), 0: a low limit. */
static const int CHANNEL_IS_HIGH[HOST_CHANNELS] = {1, 0, 1, 0, 1, 0};
/* +1: both thresholds must be >= 0, -1: both <= 0, 0: any sign (temperatures). */
static const int CHANNEL_SIGN[HOST_CHANNELS] = {1, 1, 1, -1, 0, 0};

#define FET_CONTROL_CHARGE_OFF      (BQ76952_FET_CONTROL_CHG_OFF | BQ76952_FET_CONTROL_PCHG_OFF)
#define FET_CONTROL_DISCHARGE_OFF   (BQ76952_FET_CONTROL_DSG_OFF | BQ76952_FET_CONTROL_PDSG_OFF)
#define FET_CONTROL_ALL_OFF         (FET_CONTROL_CHARGE_OFF | FET_CONTROL_DISCHARGE_OFF)

static HostStatus s_status;
static HostSettings s_settings;
static int s_settings_valid;
static int32_t s_trip_units[HOST_CHANNELS];     /* thresholds in the units of the monitor */
static int32_t s_recovery_units[HOST_CHANNELS];
static int s_configured;
static int s_pins_held;
static int s_fet_control_known;
static uint32_t s_last_poll_ms;
static int s_polled_before;

static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

static int limit_is_valid(const HostLimit *limit, int high, int sign)
{
    if (!is_finite_float(limit->trip) || !is_finite_float(limit->recovery)) {
        return 0;
    }
    if (limit->trip_polls == 0U || limit->recovery_polls == 0U) {
        return 0;
    }
    if (high != 0) {
        if (!(limit->trip > limit->recovery)) {
            return 0;
        }
    } else {
        if (!(limit->recovery > limit->trip)) {
            return 0;
        }
    }
    if (sign > 0 && (limit->trip < 0.0f || limit->recovery < 0.0f)) {
        return 0;
    }
    if (sign < 0 && (limit->trip > 0.0f || limit->recovery > 0.0f)) {
        return 0;
    }
    return 1;
}

/* A threshold of the settings in the units the monitor reports the value in, before any rounding. */
static double exact_units(uint32_t channel, float value)
{
    switch (channel) {
    case HOST_COV:
    case HOST_CUV:
        return (double)value * 1000.0;                                          /* V -> mV */
    case HOST_OCC:
    case HOST_OCD:
        return (double)value * 1000.0 / (double)BQ76952_USER_AMPS_MA_PER_UNIT;  /* A -> 10 mA */
    default:
        return (double)value * 10.0 + 2731.5;                                   /* degC -> 0.1 K */
    }
}

static int32_t whole(double value)
{
    if (value > 2.0e9) {
        return 2000000000L;
    }
    if (value < -2.0e9) {
        return -2000000000L;
    }
    return (int32_t)value;
}

/*
 * The integer threshold a reading is compared with. A reading is the value rounded to the nearest unit (half
 * away from zero), so it cannot tell apart values within half a unit.
 * - A threshold that is a whole number of units (4.2 V is 4200 mV) is compared as it is: a value on the threshold
 *   meets it, and so does a value less than half a unit beyond it, which the reading cannot separate.
 * - A threshold half-way between two units (the temperatures: 0 degC is 2731.5 in 0.1 K) becomes the unit on the
 *   side the condition reaches toward: the unit above for "at or above", the unit below for "at or below". Then
 *   every value except the half-way point itself is judged as the requirement asks. Rounding such a threshold to
 *   the nearest unit instead made the over-temperature protection recover at up to 50.1 degC instead of 50.0 degC
 *   in a closed-loop run (the recovery threshold 3231.5 became 3232).
 */
static int32_t threshold_units(uint32_t channel, float value, int is_trip)
{
    double u = exact_units(channel, value);
    double nearest = floor(u + 0.5);
    int high = CHANNEL_IS_HIGH[channel];
    int at_or_above = (high != 0) ? is_trip : (is_trip == 0);   /* the condition is "x >= threshold" */

    if (fabs(u - (nearest - 0.5)) < 1.0e-6) {                     /* half-way between two units */
        return whole((at_or_above != 0) ? u + 0.5 : u - 0.5);
    }
    return whole(nearest);
}

static void count_all_tripped(void)
{
    uint32_t i;

    for (i = 0U; i < HOST_CHANNELS; ++i) {
        s_status.tripped[i] = 1;
        s_status.count[i] = 0U;
    }
}

/* A failed transfer: hold both FETs off with the pins, the bus cannot carry a command. */
static void hold_fets_off(void)
{
    Board_SetFetOffPins(1, 1);
    s_pins_held = 1;
    s_fet_control_known = 0;
    count_all_tripped();
    s_status.flags |= HOST_FLAG_NO_AFE_DATA;
}

/* Start-up configuration of the monitor (section 13 of SLUUBY2B for the data memory). */
static int configure_monitor(void)
{
    uint16_t manufacturing_status = 0U;

    if (Bq76952_Subcommand(BQ76952_SUB_SET_CFGUPDATE) != BQ76952_OK ||
        Bq76952_WriteByte(BQ76952_DM_DA_CONFIGURATION, BQ76952_DA_CONFIG_10MA_10MV) != BQ76952_OK ||
        Bq76952_WriteByte(BQ76952_DM_ENABLED_PROTECTIONS_A, 0x00U) != BQ76952_OK ||
        Bq76952_WriteByte(BQ76952_DM_ENABLED_PROTECTIONS_B, 0x00U) != BQ76952_OK ||
        Bq76952_WriteByte(BQ76952_DM_ENABLED_PROTECTIONS_C, 0x00U) != BQ76952_OK ||
        Bq76952_Subcommand(BQ76952_SUB_EXIT_CFGUPDATE) != BQ76952_OK) {
        return 0;
    }
    /* Keep both FETs off until the first poll has evaluated the protections. */
    if (Bq76952_WriteByte(BQ76952_SUB_FET_CONTROL, FET_CONTROL_ALL_OFF) != BQ76952_OK) {
        return 0;
    }
    s_status.fet_control = FET_CONTROL_ALL_OFF;
    s_fet_control_known = 1;
    /* Leave FET Test mode: normal FET control needs [FET_EN]. */
    if (Bq76952_SubcommandReadWord(BQ76952_SUB_MANUFACTURING_STATUS, &manufacturing_status) != BQ76952_OK) {
        return 0;
    }
    if ((manufacturing_status & BQ76952_MFG_STATUS_FET_EN) == 0U &&
        Bq76952_Subcommand(BQ76952_SUB_FET_ENABLE) != BQ76952_OK) {
        return 0;
    }
    return 1;
}

static int read_measurements(void)
{
    int16_t cells[HOST_SERIES_CELLS];
    uint16_t current = 0U;
    uint16_t temperature = 0U;
    int32_t sum = 0;
    uint32_t i;

    if (Bq76952_ReadCellVoltages((uint8_t)HOST_SERIES_CELLS, cells) != BQ76952_OK ||
        Bq76952_ReadWord(BQ76952_CMD_CC2_CURRENT, &current) != BQ76952_OK ||
        Bq76952_ReadWord(BQ76952_CMD_TS1_TEMPERATURE, &temperature) != BQ76952_OK) {
        return 0;
    }
    s_status.maximum_cell_mv = cells[0];
    s_status.minimum_cell_mv = cells[0];
    for (i = 0U; i < HOST_SERIES_CELLS; ++i) {
        s_status.cell_mv[i] = cells[i];
        if (cells[i] > s_status.maximum_cell_mv) {
            s_status.maximum_cell_mv = cells[i];
        }
        if (cells[i] < s_status.minimum_cell_mv) {
            s_status.minimum_cell_mv = cells[i];
        }
        sum += (int32_t)cells[i];
    }
    s_status.average_cell_mv = (int16_t)(sum / (int32_t)HOST_SERIES_CELLS);
    s_status.current_ma = (int32_t)(int16_t)current * (int32_t)BQ76952_USER_AMPS_MA_PER_UNIT;
    s_status.temperature_dk = (int16_t)temperature;
    return 1;
}

/* The value a protection looks at, in the units of the monitor. */
static int32_t value_of(uint32_t channel)
{
    switch (channel) {
    case HOST_COV:
        return (int32_t)s_status.maximum_cell_mv;
    case HOST_CUV:
        return (int32_t)s_status.minimum_cell_mv;
    case HOST_OCC:
    case HOST_OCD:
        return s_status.current_ma / (int32_t)BQ76952_USER_AMPS_MA_PER_UNIT;
    default:
        return (int32_t)s_status.temperature_dk;
    }
}

static void update_protection(uint32_t channel)
{
    const HostLimit *limit = &s_settings.limit[channel];
    int32_t x = value_of(channel);
    int high = CHANNEL_IS_HIGH[channel];
    int meets;

    if (s_status.tripped[channel] != 0) {
        meets = (high != 0) ? (x <= s_recovery_units[channel]) : (x >= s_recovery_units[channel]);
        if (meets) {
            s_status.count[channel] += 1U;
            if (s_status.count[channel] >= limit->recovery_polls) {
                s_status.count[channel] = 0U;
                s_status.tripped[channel] = 0;
            }
        } else {
            s_status.count[channel] = 0U;
        }
    } else {
        meets = (high != 0) ? (x >= s_trip_units[channel]) : (x <= s_trip_units[channel]);
        if (meets) {
            s_status.count[channel] += 1U;
            if (s_status.count[channel] >= limit->trip_polls) {
                s_status.count[channel] = 0U;
                s_status.tripped[channel] = 1;
            }
        } else {
            s_status.count[channel] = 0U;
        }
    }
}

/* Send FET_CONTROL when the wanted state differs from the one last sent; then release the pins. */
static int apply_fets(uint8_t wanted)
{
    if (s_fet_control_known == 0 || wanted != s_status.fet_control) {
        if (Bq76952_WriteByte(BQ76952_SUB_FET_CONTROL, wanted) != BQ76952_OK) {
            return 0;
        }
        s_status.fet_control = wanted;
        s_fet_control_known = 1;
    }
    if (s_pins_held != 0) {
        Board_SetFetOffPins(0, 0);
        s_pins_held = 0;
    }
    return 1;
}

void Host_Init(void)
{
    uint32_t i;

    s_status.flags = 0UL;
    for (i = 0U; i < HOST_CHANNELS; ++i) {
        s_status.count[i] = 0U;
        s_status.tripped[i] = 0;
        s_trip_units[i] = 0;
        s_recovery_units[i] = 0;
        s_settings.limit[i].trip = 0.0f;
        s_settings.limit[i].recovery = 0.0f;
        s_settings.limit[i].trip_polls = 0U;
        s_settings.limit[i].recovery_polls = 0U;
    }
    for (i = 0U; i < HOST_SERIES_CELLS; ++i) {
        s_status.cell_mv[i] = 0;
    }
    s_status.maximum_cell_mv = 0;
    s_status.minimum_cell_mv = 0;
    s_status.average_cell_mv = 0;
    s_status.current_ma = 0;
    s_status.temperature_dk = 0;
    s_status.fet_control = FET_CONTROL_ALL_OFF;
    Soc_Init(&s_status.soc);
    s_settings_valid = 0;
    s_pins_held = 0;
    s_fet_control_known = 0;
    s_polled_before = 0;
    s_last_poll_ms = 0U;
    Board_SetFetOffPins(0, 0);
    s_configured = configure_monitor();
    if (s_configured == 0) {
        s_status.flags |= HOST_FLAG_AFE_NOT_SET_UP;
    }
}

void Host_SetSettings(const HostSettings *settings)
{
    uint32_t i;
    int valid = 1;

    for (i = 0U; i < HOST_CHANNELS; ++i) {
        s_settings.limit[i] = settings->limit[i];
        if (limit_is_valid(&s_settings.limit[i], CHANNEL_IS_HIGH[i], CHANNEL_SIGN[i]) == 0) {
            valid = 0;
        }
        s_trip_units[i] = threshold_units(i, s_settings.limit[i].trip, 1);
        s_recovery_units[i] = threshold_units(i, s_settings.limit[i].recovery, 0);
    }
    s_settings_valid = valid;
}

void Host_Poll(void)
{
    uint32_t now = Board_Millis();
    uint32_t step = (s_polled_before != 0) ? (now - s_last_poll_ms) : HOST_POLL_PERIOD_MS;
    uint32_t i;
    uint8_t wanted = 0U;

    s_last_poll_ms = now;
    s_polled_before = 1;

    if (s_configured == 0) {
        s_configured = configure_monitor();
        if (s_configured == 0) {
            hold_fets_off();
            return;
        }
        s_status.flags &= ~HOST_FLAG_AFE_NOT_SET_UP;
    }
    if (read_measurements() == 0) {
        hold_fets_off();
        return;
    }
    s_status.flags &= ~HOST_FLAG_NO_AFE_DATA;

    if (s_settings_valid == 0) {
        s_status.flags |= HOST_FLAG_SETTINGS_INVALID;
        count_all_tripped();
        if (apply_fets(FET_CONTROL_ALL_OFF) == 0) {
            hold_fets_off();
        }
        return;
    }
    s_status.flags &= ~HOST_FLAG_SETTINGS_INVALID;

    for (i = 0U; i < HOST_CHANNELS; ++i) {
        update_protection(i);
    }
    if (s_status.tripped[HOST_COV] != 0 || s_status.tripped[HOST_OCC] != 0 ||
        s_status.tripped[HOST_OT] != 0 || s_status.tripped[HOST_UT] != 0) {
        wanted |= (uint8_t)FET_CONTROL_CHARGE_OFF;
    }
    if (s_status.tripped[HOST_CUV] != 0 || s_status.tripped[HOST_OCD] != 0 ||
        s_status.tripped[HOST_OT] != 0 || s_status.tripped[HOST_UT] != 0) {
        wanted |= (uint8_t)FET_CONTROL_DISCHARGE_OFF;
    }
    if (apply_fets(wanted) == 0) {
        hold_fets_off();
        return;
    }

    Soc_Update(&s_status.soc, s_status.current_ma, s_status.minimum_cell_mv, s_status.maximum_cell_mv,
               s_status.average_cell_mv, step);
}

const HostStatus *Host_GetStatus(void)
{
    return &s_status;
}
