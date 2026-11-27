/*
 * Gauge IC + host MCU example with SMBus, simulation part: the virtual gauge (see virtual_gauge.h).
 * A model, not firmware under test.
 *
 * Tick semantics of a protection: it trips on the N-th consecutive tick on which its condition holds
 * (inclusive comparison) and recovers on the M-th consecutive tick on which its recovery condition
 * holds; the counter restarts on any tick on which the condition does not hold.
 *
 * Tick semantics of a time of the data flash (a delay of a permanent failure, a 40-s period of the charge
 * termination, the two times of the shutdown command): the periods of the ticks are added up, and the time
 * is over on the tick on which the sum reaches it. With a tick of 100 ms a delay of 5 s is over on the
 * 50th tick.
 */

#include "virtual_gauge.h"

#include <float.h>
#include <stddef.h>

#if (VGAUGE_SERIES_CELLS < 1) || (VGAUGE_SERIES_CELLS > 4)
#error "VGAUGE_SERIES_CELLS must be 1, 2, 3 or 4"
#endif
#if (VGAUGE_DESIGN_CAPACITY_MAH < 1)
#error "VGAUGE_DESIGN_CAPACITY_MAH must be at least 1"
#endif

/* Commands (SLUUCP8A, chapter 16). */
#define CMD_MANUFACTURER_ACCESS     0x00U
#define CMD_TEMPERATURE             0x08U
#define CMD_VOLTAGE                 0x09U
#define CMD_CURRENT                 0x0AU
#define CMD_AVERAGE_CURRENT         0x0BU
#define CMD_RELATIVE_SOC            0x0DU
#define CMD_REMAINING_CAPACITY      0x0FU
#define CMD_FULL_CHARGE_CAPACITY    0x10U
#define CMD_SAFETY_STATUS           0x51U
#define CMD_PF_STATUS               0x53U
#define CMD_OPERATION_STATUS        0x54U
#define CMD_GAUGING_STATUS          0x56U
#define CMD_DA_STATUS_1             0x71U
#define CMD_DA_STATUS_2             0x72U

#define STATUS_BYTES                4U
#define DA_STATUS_1_BYTES           32U
/* SLUUCP8A, 16.1.66, says "24 bytes" and lists 13 values of two bytes: the 13 values are given. */
#define DA_STATUS_2_BYTES           26U
#define MAX_SERIES_CELLS            4U

/* ManufacturerAccess words: the manual FET control (SLUUCP8A, section 5.6) and the shutdown (16.1.11). */
#define MAC_SHUTDOWN                0x0010U
#define MAC_MFC_ENABLE              0x270CU
#define MAC_MFC_FETS_OFF            0x043DU
#define MAC_EMSHUT_EXIT             0x23A7U

/* SafetyStatus bits. */
#define SAFETY_CUV      (1UL << 0)
#define SAFETY_COV      (1UL << 1)
#define SAFETY_OCC1     (1UL << 2)
#define SAFETY_OCD1     (1UL << 4)
#define SAFETY_OTC      (1UL << 12)
#define SAFETY_OTD      (1UL << 13)
#define SAFETY_UTC      (1UL << 26)
#define SAFETY_UTD      (1UL << 27)
#define SAFETY_MODELLED (SAFETY_CUV | SAFETY_COV | SAFETY_OCC1 | SAFETY_OCD1 | \
                         SAFETY_OTC | SAFETY_OTD | SAFETY_UTC | SAFETY_UTD)

/* PFStatus bits. */
#define PF_SUV          (1UL << 0)
#define PF_SOV          (1UL << 1)
#define PF_FORCE        (1UL << 25)

/* OperationStatus bits. */
#define OP_DSG          (1UL << 1)
#define OP_CHG          (1UL << 2)
#define OP_EMSHUT       (1UL << 6)
#define OP_SDV          (1UL << 10)
#define OP_PF           (1UL << 12)
#define OP_XDSG         (1UL << 13)
#define OP_XCHG         (1UL << 14)
#define OP_SDM          (1UL << 16)

/* GaugingStatus bits. */
#define GAUGING_FD      (1UL << 0)
#define GAUGING_FC      (1UL << 1)
#define GAUGING_TD      (1UL << 2)
#define GAUGING_TC      (1UL << 3)
#define GAUGING_DSG     (1UL << 6)

/*
 * Enable bits of the flags, in one word: SOC Flag Config A in bits 0 to 15, SOC Flag Config B in bits 16
 * to 31 (SLUUCP8A, 17.3.1.9 and 17.3.1.10).
 */
#define CFG_TDSETV      (1UL << 0)
#define CFG_TDCLEARV    (1UL << 1)
#define CFG_TDSETRSOC   (1UL << 2)
#define CFG_TDCLEARRSOC (1UL << 3)
#define CFG_TCSETV      (1UL << 4)
#define CFG_TCCLEARV    (1UL << 5)
#define CFG_TCSETRSOC   (1UL << 6)
#define CFG_TCCLEARRSOC (1UL << 7)
#define CFG_FCSETVCT    (1UL << 10)
#define CFG_TCSETVCT    (1UL << 11)
#define CFG_FDSETV      (1UL << 16)
#define CFG_FDCLEARV    (1UL << 17)
#define CFG_FDSETRSOC   (1UL << 18)
#define CFG_FDCLEARRSOC (1UL << 19)
#define CFG_FCSETV      (1UL << 20)
#define CFG_FCCLEARV    (1UL << 21)
#define CFG_FCSETRSOC   (1UL << 22)
#define CFG_FCCLEARRSOC (1UL << 23)

/* Valid charge termination (SLUUCP8A, section 4.6): two periods of 40 s, each with more than 0.25 mAh. */
#define TAPER_PERIOD_MS         40000U
#define TAPER_PERIODS           2U
#define TAPER_MIN_CHARGE_MA_MS  900000L     /* 0.25 mAh; 1 mAh = 3 600 000 mA ms */

/* AverageCurrent: the ticks that ended less than this time ago. */
#define AVERAGE_WINDOW_MS       1000U

#define TIME_IS_OVER            0xFFFFFFFFUL    /* a counter of milliseconds that has reached every time */

/* 1: trips at or above the threshold (COV, OCC, OT), 0: at or below it (CUV, OCD, UT). */
static const int PROTECTION_IS_HIGH[VGAUGE_PROTECTIONS] = {1, 0, 1, 0, 1, 0};
/* The side of 0 of the trip threshold. +1: >= 0, -1: <= 0 (discharge current), 0: any sign (temperatures). */
static const int PROTECTION_SIGN[VGAUGE_PROTECTIONS] = {1, 1, 1, -1, 0, 0};
/*
 * 1: the recovery threshold lies on the same side of 0 as the trip threshold (the cell voltages). 0: it has
 * any sign. For the two over-current protections that is the IC: OCC recovers at or below OCC / Recovery
 * Threshold and OCD at or above OCD / Recovery Threshold, and the defaults of the manual are -200 mA and
 * 200 mA (17.10.6.1, 17.10.9.1): a current in the other direction releases the protection. The contract of
 * the platform names the recovery threshold of OCD as at or below 0 (dut/interface/bms_dut_v2.h); the gauge
 * takes what its data flash can hold.
 */
static const int RECOVERY_HAS_THE_SIGN[VGAUGE_PROTECTIONS] = {1, 1, 0, 0, 0, 0};

/*
 * Data flash: open-circuit voltage of one cell at 25 degC against its state of charge. The values are
 * those of the shipped cell model of the platform (engine/plant/m50t_s5.json), rounded to 1 mV.
 */
#define OCV_POINTS      25U
static const uint16_t OCV_SOC_PERMILLE[OCV_POINTS] = {
    0U, 25U, 50U, 75U, 100U, 125U, 150U, 175U, 200U, 250U, 300U, 350U, 400U,
    450U, 500U, 550U, 600U, 650U, 700U, 750U, 800U, 850U, 900U, 950U, 1000U};
static const uint16_t OCV_MV[OCV_POINTS] = {
    2542U, 2917U, 3064U, 3157U, 3246U, 3326U, 3388U, 3439U, 3470U, 3511U, 3569U, 3612U, 3645U,
    3680U, 3722U, 3771U, 3821U, 3871U, 3921U, 3970U, 4026U, 4076U, 4102U, 4127U, 4212U};

#define SOC_FULL_PPM    1000000L

/* Data flash: the build constants of virtual_gauge.h, in the types the model calculates with. */
static const int64_t DESIGN_CAPACITY_MAH = (int64_t)VGAUGE_DESIGN_CAPACITY_MAH;
static const uint32_t SERIES_CELLS_AT_START = (uint32_t)VGAUGE_SERIES_CELLS;
static const int32_t SEALED = (int32_t)VGAUGE_SEALED;
static const int32_t PF_CHECKS_RUN = (int32_t)VGAUGE_PF_ENABLE;
static const uint32_t SUV_THRESHOLD_MV = (uint32_t)VGAUGE_SUV_THRESHOLD_MV;
static const uint32_t SUV_DELAY_MS = 1000UL * (uint32_t)VGAUGE_SUV_DELAY_S;
static const uint32_t SOV_THRESHOLD_MV = (uint32_t)VGAUGE_SOV_THRESHOLD_MV;
static const uint32_t SOV_DELAY_MS = 1000UL * (uint32_t)VGAUGE_SOV_DELAY_S;
static const uint16_t MANUAL_PF_KEY_1 = (uint16_t)VGAUGE_MANUAL_PF_KEY_1;
static const uint16_t MANUAL_PF_KEY_2 = (uint16_t)VGAUGE_MANUAL_PF_KEY_2;
static const uint32_t SOC_FLAG_CONFIG = ((uint32_t)VGAUGE_SOC_FLAG_CONFIG_A & 0xFFFFUL) |
                                        (((uint32_t)VGAUGE_SOC_FLAG_CONFIG_B & 0xFFFFUL) << 16);
static const int32_t TAPER_CURRENT_MA = (int32_t)VGAUGE_CHARGE_TERM_TAPER_CURRENT_MA;
static const uint32_t TAPER_VOLTAGE_OFFSET_MV = (uint32_t)VGAUGE_CHARGE_TERM_VOLTAGE_OFFSET_MV;
static const uint32_t TAPER_CHARGING_VOLTAGE_MV = (uint32_t)VGAUGE_CHARGE_TERM_CHARGING_VOLTAGE_MV;
static const int32_t CHGFET_OFF_AT_TC = (int32_t)VGAUGE_FET_OPTIONS_CHGFET;
static const uint32_t SHIP_FET_OFF_MS = 1000UL * (uint32_t)VGAUGE_SHIP_FET_OFF_TIME_S;
static const uint32_t SHIP_DELAY_MS = 1000UL * (uint32_t)VGAUGE_SHIP_DELAY_S;
static const uint32_t CHARGER_PRESENT_MV = (uint32_t)VGAUGE_CHARGER_PRESENT_THRESHOLD_MV;

/*
 * One charge or discharge termination flag of GaugingStatus (SLUUCP8A, section 4.7): its bit, the cell
 * voltage it looks at, the bits that enable its set and clear conditions, and its thresholds.
 */
typedef struct {
    uint32_t bit;
    int high;                   /* 1: set at or above its thresholds, highest cell; 0: at or below, lowest cell */
    uint32_t set_by_rsoc;
    uint32_t set_by_voltage;
    uint32_t set_by_termination;
    uint32_t clear_by_rsoc;
    uint32_t clear_by_voltage;
    uint32_t set_rsoc_pct;
    uint32_t clear_rsoc_pct;
    uint32_t set_voltage_mv;
    uint32_t clear_voltage_mv;
} TerminationFlag;

#define TERMINATION_FLAGS   4U
static const TerminationFlag TERMINATION_FLAG[TERMINATION_FLAGS] = {
    {GAUGING_FD, 0, CFG_FDSETRSOC, CFG_FDSETV, 0UL, CFG_FDCLEARRSOC, CFG_FDCLEARV,
     (uint32_t)VGAUGE_FD_SET_RSOC_PCT, (uint32_t)VGAUGE_FD_CLEAR_RSOC_PCT,
     (uint32_t)VGAUGE_FD_SET_VOLTAGE_MV, (uint32_t)VGAUGE_FD_CLEAR_VOLTAGE_MV},
    {GAUGING_FC, 1, CFG_FCSETRSOC, CFG_FCSETV, CFG_FCSETVCT, CFG_FCCLEARRSOC, CFG_FCCLEARV,
     (uint32_t)VGAUGE_FC_SET_RSOC_PCT, (uint32_t)VGAUGE_FC_CLEAR_RSOC_PCT,
     (uint32_t)VGAUGE_FC_SET_VOLTAGE_MV, (uint32_t)VGAUGE_FC_CLEAR_VOLTAGE_MV},
    {GAUGING_TD, 0, CFG_TDSETRSOC, CFG_TDSETV, 0UL, CFG_TDCLEARRSOC, CFG_TDCLEARV,
     (uint32_t)VGAUGE_TD_SET_RSOC_PCT, (uint32_t)VGAUGE_TD_CLEAR_RSOC_PCT,
     (uint32_t)VGAUGE_TD_SET_VOLTAGE_MV, (uint32_t)VGAUGE_TD_CLEAR_VOLTAGE_MV},
    {GAUGING_TC, 1, CFG_TCSETRSOC, CFG_TCSETV, CFG_TCSETVCT, CFG_TCCLEARRSOC, CFG_TCCLEARV,
     (uint32_t)VGAUGE_TC_SET_RSOC_PCT, (uint32_t)VGAUGE_TC_CLEAR_RSOC_PCT,
     (uint32_t)VGAUGE_TC_SET_VOLTAGE_MV, (uint32_t)VGAUGE_TC_CLEAR_VOLTAGE_MV}};

typedef struct {
    /* what a reset of the gauge keeps */
    uint32_t series_cells;          /* data flash, set by a call; 0: not set, VGAUGE_SERIES_CELLS holds */
    uint32_t pf_status;             /* PFStatus, as the data flash of the IC keeps it; a power-on clears it */
    uint16_t bus_voltage_mv;        /* what an external source holds at the pack terminal; a power-on clears it */
    int32_t bus_lost;               /* fault of the simulation: the host does not reach the gauge; a power-on clears it */
    /* measurement registers */
    uint16_t cell_voltage_high_mv;
    uint16_t cell_voltage_low_mv;
    int16_t current_ma;
    uint16_t temperature_dk;
    int16_t average_current_ma;
    /* the Current register of the last ticks with a valid measurement, a ring */
    int16_t history_ma[VGAUGE_AVERAGE_TICKS];
    uint32_t history_at_ms[VGAUGE_AVERAGE_TICKS];
    uint32_t history_next;
    uint32_t history_count;
    /* protections and FET handling */
    uint32_t safety_status;
    int32_t charging_disabled;      /* XCHG, by a protection */
    int32_t discharging_disabled;   /* XDSG, by a protection */
    int32_t emergency_shutdown;     /* EMSHUT, set and cleared by the host */
    int32_t data_valid;             /* 0: no valid measurement, settings or state in this tick, or SHUTDOWN */
    /* manual FET control sequence */
    int32_t mfc_enabled;
    uint32_t mfc_enabled_at_ms;
    /* permanent failure */
    uint32_t suv_held_ms;           /* time for which the SUV condition has held */
    uint32_t sov_held_ms;
    int32_t pf_key_started;         /* the first word of the manual PF key was written */
    uint32_t pf_key_started_at_ms;
    /* gauging */
    int32_t soc_is_set;
    int32_t soc_start_ppm;          /* state of charge at the first valid measurement */
    int64_t charge_ma_ms;           /* charge counted since then */
    uint32_t gauging_flags;         /* FD, FC, TD, TC and DSG of GaugingStatus */
    uint32_t taper_held_ms;         /* charge termination: time of the running period */
    int64_t taper_charge_ma_ms;     /* charge counted in the running period */
    uint32_t taper_periods;         /* periods in a row that were long enough and had enough charge */
    /* shutdown by command */
    int32_t shutdown_commanded;     /* SDM */
    uint32_t shutdown_counter_ms;   /* time since the command */
    int32_t shutdown_first_given;   /* sealed gauge: the first of the two commands was written */
    uint32_t shutdown_first_given_at_ms;
    int32_t shut_down;              /* the gauge is in SHUTDOWN */
    /* time since power-on */
    uint32_t now_ms;
} VirtualGauge;

static VirtualGauge s_gauge;

/* ---------------------------------------------------------------------------- validity, as the contract */
static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

static int setting_is_valid(const VGaugeProtectionSetting *s, int high, int sign, int recovery_has_the_sign)
{
    if (!is_finite_float(s->trip) || !is_finite_float(s->recovery)) {
        return 0;
    }
    if (s->trip_ticks == 0U || s->recovery_ticks == 0U) {
        return 0;
    }
    if (high != 0) {
        if (!(s->trip > s->recovery)) {
            return 0;
        }
    } else {
        if (!(s->recovery > s->trip)) {
            return 0;
        }
    }
    if (sign > 0 && (s->trip < 0.0f || (recovery_has_the_sign != 0 && s->recovery < 0.0f))) {
        return 0;
    }
    if (sign < 0 && (s->trip > 0.0f || (recovery_has_the_sign != 0 && s->recovery > 0.0f))) {
        return 0;
    }
    return 1;
}

static int state_is_valid(uint32_t count, int32_t tripped, const VGaugeProtectionSetting *s)
{
    if (tripped != 0 && tripped != 1) {
        return 0;
    }
    if (tripped == 0) {
        return count < s->trip_ticks;
    }
    return count < s->recovery_ticks;
}

static int pack_values_are_plausible(const VGaugePackValues *p)
{
    return is_finite_float(p->max_cell_voltage_v) &&
           is_finite_float(p->min_cell_voltage_v) &&
           is_finite_float(p->current_a) &&
           is_finite_float(p->temperature_c) &&
           p->max_cell_voltage_v >= 0.0f &&
           p->min_cell_voltage_v >= 0.0f &&
           p->max_cell_voltage_v >= p->min_cell_voltage_v &&
           p->temperature_c >= VGAUGE_TEMP_MIN_C &&
           p->temperature_c <= VGAUGE_TEMP_MAX_C;
}

/* ---------------------------------------------------------------------------- protections */
static void update_protection(float x, const VGaugeProtectionSetting *s, int high,
                              uint32_t count_in, int32_t tripped_in,
                              uint32_t *count_out, int32_t *tripped_out)
{
    uint32_t count = count_in;
    int32_t tripped = tripped_in;
    int holds;

    if (tripped != 0) {
        holds = (high != 0) ? (x <= s->recovery) : (x >= s->recovery);
        if (holds) {
            ++count;
            if (count >= s->recovery_ticks) {
                count = 0U;
                tripped = 0;
            }
        } else {
            count = 0U;
        }
    } else {
        holds = (high != 0) ? (x >= s->trip) : (x <= s->trip);
        if (holds) {
            ++count;
            if (count >= s->trip_ticks) {
                count = 0U;
                tripped = 1;
            }
        } else {
            count = 0U;
        }
    }

    *count_out = count;
    *tripped_out = tripped;
}

/* The protection state the gauge hands out when it cannot measure: every protection tripped, count 0. */
static void hand_out_safe_state(VGaugeProtectionState *state_out)
{
    uint32_t i;

    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
        state_out->count[i] = 0U;
        state_out->tripped[i] = 1;
    }
}

/* ---------------------------------------------------------------------------- registers */
/* Rounds a value that is not negative to the nearest count, limited to the range of the register. */
static uint16_t unsigned_register(float counts)
{
    float rounded = counts + 0.5f;

    if (!(rounded > 0.0f)) {
        return 0U;
    }
    if (rounded >= 65535.0f) {
        return 65535U;
    }
    return (uint16_t)rounded;
}

/* Rounds to the nearest count; beyond the range the register stays at its limit. */
static int16_t signed_register(float counts)
{
    if (counts >= 32767.0f) {
        return 32767;
    }
    if (counts <= -32768.0f) {
        return -32768;
    }
    if (counts >= 0.0f) {
        return (int16_t)(counts + 0.5f);
    }
    return (int16_t)(counts - 0.5f);
}

/* A quotient rounded to the nearest whole number, half away from zero. The divisor is positive. */
static int64_t rounded_quotient(int64_t dividend, int64_t divisor)
{
    if (dividend >= 0) {
        return (dividend + divisor / 2) / divisor;
    }
    return -((-dividend + divisor / 2) / divisor);
}

/* A time that grows by the period of a tick and stays at its end value. */
static uint32_t later_by(uint32_t time_ms, uint32_t period_ms)
{
    return (period_ms > TIME_IS_OVER - time_ms) ? TIME_IS_OVER : time_ms + period_ms;
}

/* The number of cells in series: what VGauge_SetSeriesCells set, before that the build constant. */
static uint32_t series_cells(void)
{
    return (s_gauge.series_cells != 0U) ? s_gauge.series_cells : SERIES_CELLS_AT_START;
}

/* The voltage register of cell `index` + 1: the highest, the lowest, then their mean; 0 for a cell the gauge
   does not have. */
static uint16_t cell_voltage_mv(uint32_t index)
{
    uint16_t mv;

    if (index >= series_cells()) {
        mv = 0U;
    } else if (index == 0U) {
        mv = s_gauge.cell_voltage_high_mv;
    } else if (index == 1U) {
        mv = s_gauge.cell_voltage_low_mv;
    } else {
        mv = (uint16_t)(((uint32_t)s_gauge.cell_voltage_high_mv + (uint32_t)s_gauge.cell_voltage_low_mv + 1UL) / 2UL);
    }
    return mv;
}

/* The Voltage register: the sum of the cell voltages. */
static uint16_t stack_voltage_mv(void)
{
    uint32_t sum = 0UL;
    uint32_t i;

    for (i = 0U; i < MAX_SERIES_CELLS; ++i) {
        sum += (uint32_t)cell_voltage_mv(i);
    }
    return (sum > 65535UL) ? 65535U : (uint16_t)sum;
}

/* The current register of cell `index` + 1: the pack current, 0 for a cell the gauge does not have. */
static int16_t cell_current_ma(uint32_t index)
{
    return (index < series_cells()) ? s_gauge.current_ma : (int16_t)0;
}

/* A power register [cW, 10 mW] of a voltage [mV] and a current [mA]. */
static int16_t power_cw(uint16_t voltage_mv, int16_t current_ma)
{
    int64_t cw = rounded_quotient((int64_t)voltage_mv * (int64_t)current_ma, 10000);

    if (cw > 32767) {
        cw = 32767;
    }
    if (cw < -32768) {
        cw = -32768;
    }
    return (int16_t)cw;
}

/* Takes the Current register of this tick into the ring and gives the mean over the last second. */
static int16_t average_current_with(int16_t current_ma)
{
    int32_t sum = 0;
    int32_t samples = 0;
    uint32_t back;
    uint32_t slot;

    s_gauge.history_ma[s_gauge.history_next] = current_ma;
    s_gauge.history_at_ms[s_gauge.history_next] = s_gauge.now_ms;
    s_gauge.history_next = (s_gauge.history_next + 1U) % VGAUGE_AVERAGE_TICKS;
    if (s_gauge.history_count < VGAUGE_AVERAGE_TICKS) {
        s_gauge.history_count += 1U;
    }
    /* from the newest back, as long as a tick ended within the last second */
    for (back = 1U; back <= s_gauge.history_count; ++back) {
        slot = (s_gauge.history_next + VGAUGE_AVERAGE_TICKS - back) % VGAUGE_AVERAGE_TICKS;
        if ((s_gauge.now_ms - s_gauge.history_at_ms[slot]) >= AVERAGE_WINDOW_MS) {
            break;
        }
        sum += (int32_t)s_gauge.history_ma[slot];
        samples += 1;
    }
    return (int16_t)rounded_quotient((int64_t)sum, (int64_t)samples);
}

/* ---------------------------------------------------------------------------- gauging */
/* State of charge [ppm] of a cell at rest with this voltage, from the table. */
static int32_t soc_from_open_circuit_voltage(uint16_t cell_mv)
{
    uint32_t k;
    int32_t span_mv;
    int32_t span_permille;
    int32_t above_mv;

    if (cell_mv <= OCV_MV[0]) {
        return 0;
    }
    if (cell_mv >= OCV_MV[OCV_POINTS - 1U]) {
        return (int32_t)SOC_FULL_PPM;
    }
    k = 0U;
    while (k + 2U < OCV_POINTS && cell_mv >= OCV_MV[k + 1U]) {
        ++k;
    }
    span_mv = (int32_t)OCV_MV[k + 1U] - (int32_t)OCV_MV[k];
    span_permille = (int32_t)OCV_SOC_PERMILLE[k + 1U] - (int32_t)OCV_SOC_PERMILLE[k];
    above_mv = (int32_t)cell_mv - (int32_t)OCV_MV[k];
    return 1000 * (int32_t)OCV_SOC_PERMILLE[k] + (1000 * span_permille * above_mv) / span_mv;
}

/* State of charge [ppm of the design capacity]; 0 before the first valid measurement. */
static int64_t state_of_charge_ppm(void)
{
    int64_t ppm;

    if (s_gauge.soc_is_set == 0) {
        return 0;
    }
    /* 1 mAh = 3 600 000 mA ms, so ppm of the capacity = mA ms / (capacity in mAh * 3.6) */
    ppm = (int64_t)s_gauge.soc_start_ppm +
          (s_gauge.charge_ma_ms * 10) / (DESIGN_CAPACITY_MAH * 36);
    if (ppm < 0) {
        ppm = 0;
    }
    if (ppm > (int64_t)SOC_FULL_PPM) {
        ppm = (int64_t)SOC_FULL_PPM;
    }
    return ppm;
}

static uint16_t relative_state_of_charge_pct(void)
{
    return (uint16_t)((state_of_charge_ppm() + 5000) / 10000);
}

static uint16_t full_charge_capacity_mah(void)
{
    return (DESIGN_CAPACITY_MAH > 65535) ? 65535U : (uint16_t)DESIGN_CAPACITY_MAH;
}

static uint16_t remaining_capacity_mah(void)
{
    int64_t mah = rounded_quotient(state_of_charge_ppm() * DESIGN_CAPACITY_MAH, (int64_t)SOC_FULL_PPM);

    return (mah > 65535) ? 65535U : (uint16_t)mah;
}

/*
 * Valid charge termination (SLUUCP8A, section 4.6). Returns 1 on the tick that ends the second of two
 * periods in a row.
 */
static int charge_terminates(int charging, uint32_t period_ms)
{
    int terminates = 0;
    int tapering = (charging != 0 &&
                    (int32_t)s_gauge.average_current_ma < TAPER_CURRENT_MA &&
                    (uint32_t)s_gauge.cell_voltage_high_mv + TAPER_VOLTAGE_OFFSET_MV >= TAPER_CHARGING_VOLTAGE_MV) ? 1 : 0;

    if (tapering == 0) {
        s_gauge.taper_held_ms = 0U;
        s_gauge.taper_charge_ma_ms = 0;
        s_gauge.taper_periods = 0U;
    } else {
        s_gauge.taper_held_ms = later_by(s_gauge.taper_held_ms, period_ms);
        s_gauge.taper_charge_ma_ms += (int64_t)s_gauge.current_ma * (int64_t)period_ms;
        if (s_gauge.taper_held_ms >= TAPER_PERIOD_MS) {
            s_gauge.taper_periods = (s_gauge.taper_charge_ma_ms > (int64_t)TAPER_MIN_CHARGE_MA_MS)
                                        ? s_gauge.taper_periods + 1U : 0U;
            s_gauge.taper_held_ms = 0U;
            s_gauge.taper_charge_ma_ms = 0;
            if (s_gauge.taper_periods >= TAPER_PERIODS) {
                s_gauge.taper_periods = 0U;
                terminates = 1;
            }
        }
    }
    return terminates;
}

/* A value at or above an upper threshold (`high` != 0), or at or below a lower one. */
static int has_reached(uint32_t value, uint32_t threshold, int high)
{
    return (high != 0) ? (value >= threshold) : (value <= threshold);
}

/* Sets and clears [FD], [FC], [TD] and [TC] (SLUUCP8A, section 4.7). */
static void update_termination_flags(int charge_terminated)
{
    uint32_t rsoc_pct = (uint32_t)relative_state_of_charge_pct();
    uint32_t k;

    for (k = 0U; k < TERMINATION_FLAGS; ++k) {
        const TerminationFlag *flag = &TERMINATION_FLAG[k];
        uint32_t cell_mv = (flag->high != 0) ? (uint32_t)s_gauge.cell_voltage_high_mv
                                             : (uint32_t)s_gauge.cell_voltage_low_mv;
        int set = 0;
        int clear = 0;

        if ((SOC_FLAG_CONFIG & flag->set_by_rsoc) != 0UL) {
            set = has_reached(rsoc_pct, flag->set_rsoc_pct, flag->high);
        } else if ((SOC_FLAG_CONFIG & flag->set_by_voltage) != 0UL) {
            set = has_reached(cell_mv, flag->set_voltage_mv, flag->high);
        } else {
            /* neither the state of charge nor a voltage sets this flag */
        }
        if ((SOC_FLAG_CONFIG & flag->set_by_termination) != 0UL && charge_terminated != 0) {
            set = 1;
        }
        if ((SOC_FLAG_CONFIG & flag->clear_by_rsoc) != 0UL) {
            clear = has_reached(rsoc_pct, flag->clear_rsoc_pct, (flag->high != 0) ? 0 : 1);
        } else if ((SOC_FLAG_CONFIG & flag->clear_by_voltage) != 0UL) {
            clear = has_reached(cell_mv, flag->clear_voltage_mv, (flag->high != 0) ? 0 : 1);
        } else {
            /* neither the state of charge nor a voltage clears this flag */
        }
        if (clear != 0) {
            s_gauge.gauging_flags &= ~flag->bit;
        } else if (set != 0) {
            s_gauge.gauging_flags |= flag->bit;
        } else {
            /* the flag stays as it is */
        }
    }
}

/* ---------------------------------------------------------------------------- permanent failure */
/* The time for which a condition has held without a break, after this tick. */
static uint32_t held_after(int holds, uint32_t held_ms, uint32_t period_ms)
{
    return (holds != 0) ? later_by(held_ms, period_ms) : 0U;
}

/* SUV and SOV (SLUUCP8A, sections 3.2 and 3.3), on the cell voltage registers. */
static void check_permanent_failures(uint32_t period_ms)
{
    int too_low = ((uint32_t)s_gauge.cell_voltage_low_mv <= SUV_THRESHOLD_MV) ? 1 : 0;
    int too_high = ((uint32_t)s_gauge.cell_voltage_high_mv >= SOV_THRESHOLD_MV) ? 1 : 0;

    s_gauge.suv_held_ms = held_after(too_low, s_gauge.suv_held_ms, period_ms);
    s_gauge.sov_held_ms = held_after(too_high, s_gauge.sov_held_ms, period_ms);
    if (too_low != 0 && s_gauge.suv_held_ms >= SUV_DELAY_MS) {
        s_gauge.pf_status |= PF_SUV;
    }
    if (too_high != 0 && s_gauge.sov_held_ms >= SOV_DELAY_MS) {
        s_gauge.pf_status |= PF_SOV;
    }
}

/* ---------------------------------------------------------------------------- shutdown by command */
static int charger_is_present(void)
{
    return ((uint32_t)s_gauge.bus_voltage_mv >= CHARGER_PRESENT_MV) ? 1 : 0;
}

static void enter_shutdown(void)
{
    s_gauge.shut_down = 1;
    s_gauge.data_valid = 0;
}

/* 1 from the time on at which the shutdown sequence switches both FETs off. */
static int shutdown_holds_fets_off(void)
{
    return (s_gauge.shutdown_commanded != 0 && s_gauge.shutdown_counter_ms >= SHIP_FET_OFF_MS) ? 1 : 0;
}

/* ManufacturerAccess 0x0010 (SLUUCP8A, sections 16.1.11 and 5.4.2). */
static void shutdown_command(void)
{
    int at_once = 0;

    if (s_gauge.shutdown_commanded != 0) {
        at_once = 1;                            /* a second command while the sequence runs */
    } else if (SEALED == 0) {
        s_gauge.shutdown_commanded = 1;
        s_gauge.shutdown_counter_ms = 0U;
    } else if (s_gauge.shutdown_first_given != 0 &&
               (s_gauge.now_ms - s_gauge.shutdown_first_given_at_ms) <= VGAUGE_MFC_WINDOW_MS) {
        s_gauge.shutdown_first_given = 0;       /* sealed: the second command came in time */
        s_gauge.shutdown_commanded = 1;
        at_once = 1;
    } else {
        s_gauge.shutdown_first_given = 1;       /* sealed: wait for the second command */
        s_gauge.shutdown_first_given_at_ms = s_gauge.now_ms;
    }
    if (at_once != 0) {
        s_gauge.shutdown_counter_ms = TIME_IS_OVER;
        if (charger_is_present() == 0) {
            enter_shutdown();
        }
    }
}

/* ---------------------------------------------------------------------------- status words */
static uint32_t operation_status(void)
{
    uint32_t op = 0UL;

    if (s_gauge.charging_disabled != 0) {
        op |= OP_XCHG;
    }
    if (s_gauge.discharging_disabled != 0) {
        op |= OP_XDSG;
    }
    if (s_gauge.emergency_shutdown != 0) {
        op |= OP_EMSHUT;
    }
    if (s_gauge.cell_voltage_low_mv < VGAUGE_SHUTDOWN_VOLTAGE_MV) {
        op |= OP_SDV;
    }
    if (s_gauge.pf_status != 0UL) {
        op |= OP_PF | OP_XCHG | OP_XDSG;        /* PERMANENT FAIL mode (SLUUCP8A, section 3.1) */
    }
    if (CHGFET_OFF_AT_TC != 0 && (s_gauge.gauging_flags & GAUGING_TC) != 0UL) {
        op |= OP_XCHG;                          /* [TC] with FET Options [CHGFET] (section 4.12) */
    }
    if (s_gauge.shutdown_commanded != 0) {
        op |= OP_SDM;
    }
    if (shutdown_holds_fets_off() != 0) {
        op |= OP_XDSG;                          /* [SDM] from Ship FET Off Time on (section 4.12) */
    }
    if (VGauge_ChargeFetOn() != 0) {
        op |= OP_CHG;
    }
    if (VGauge_DischargeFetOn() != 0) {
        op |= OP_DSG;
    }
    return op;
}

static void put_status(uint32_t word, uint8_t *block)
{
    block[0] = (uint8_t)(word & 0xFFUL);
    block[1] = (uint8_t)((word >> 8) & 0xFFUL);
    block[2] = (uint8_t)((word >> 16) & 0xFFUL);
    block[3] = (uint8_t)((word >> 24) & 0xFFUL);
}

/* A value of two bytes in a block, low byte first. */
static void put_value(uint16_t value, uint8_t *block, uint32_t offset)
{
    block[offset] = (uint8_t)(value & 0xFFU);
    block[offset + 1U] = (uint8_t)((value >> 8) & 0xFFU);
}

/*
 * The voltage at the pack terminal, with the two FETs back to back and their body diodes taken as ideal. The
 * cells reach the terminal while the DSG FET is on (through the CHG FET or its diode). An external source above
 * the cells is pulled to them while the CHG FET is on (through the DSG FET or its diode). In every other case
 * the terminal has what the external source holds: its voltage, or 0 without a source.
 */
static uint16_t pack_terminal_voltage_mv(void)
{
    uint16_t stack_mv = stack_voltage_mv();
    int path_is_on = (s_gauge.bus_voltage_mv > stack_mv) ? VGauge_ChargeFetOn() : VGauge_DischargeFetOn();

    return (path_is_on != 0) ? stack_mv : s_gauge.bus_voltage_mv;
}

/* DAStatus1 (SLUUCP8A, 16.1.65). */
static void put_da_status_1(uint8_t *block)
{
    uint16_t stack_mv = stack_voltage_mv();
    uint32_t i;

    for (i = 0U; i < MAX_SERIES_CELLS; ++i) {
        put_value(cell_voltage_mv(i), block, 2U * i);
        put_value((uint16_t)cell_current_ma(i), block, 12U + 2U * i);
        put_value((uint16_t)power_cw(cell_voltage_mv(i), cell_current_ma(i)), block, 20U + 2U * i);
    }
    put_value(stack_mv, block, 8U);                                             /* BAT voltage */
    put_value(pack_terminal_voltage_mv(), block, 10U);                          /* PACK voltage */
    put_value((uint16_t)power_cw(stack_mv, s_gauge.current_ma), block, 28U);
    put_value((uint16_t)power_cw(stack_mv, s_gauge.average_current_ma), block, 30U);
}

/* DAStatus2 (SLUUCP8A, 16.1.66): eight temperatures, the user temperature, four cell voltages. */
static void put_da_status_2(uint8_t *block)
{
    uint32_t i;

    for (i = 0U; i < 8U; ++i) {
        put_value(s_gauge.temperature_dk, block, 2U * i);
    }
    put_value(0U, block, 16U);
    for (i = 0U; i < MAX_SERIES_CELLS; ++i) {
        put_value(cell_voltage_mv(i), block, 18U + 2U * i);
    }
}

/* ---------------------------------------------------------------------------- the device */
/*
 * Full reset, as at a wake-up from SHUTDOWN. The number of cells in series, PFStatus and the voltage at the
 * pack terminal are not state of the reset.
 */
static void reset_gauge(void)
{
    uint32_t i;

    s_gauge.cell_voltage_high_mv = 0U;
    s_gauge.cell_voltage_low_mv = 0U;
    s_gauge.current_ma = 0;
    s_gauge.temperature_dk = 0U;
    s_gauge.average_current_ma = 0;
    for (i = 0U; i < VGAUGE_AVERAGE_TICKS; ++i) {
        s_gauge.history_ma[i] = 0;
        s_gauge.history_at_ms[i] = 0U;
    }
    s_gauge.history_next = 0U;
    s_gauge.history_count = 0U;
    s_gauge.safety_status = 0UL;
    s_gauge.charging_disabled = 0;
    s_gauge.discharging_disabled = 0;
    s_gauge.emergency_shutdown = 0;
    s_gauge.data_valid = 0;
    s_gauge.mfc_enabled = 0;
    s_gauge.mfc_enabled_at_ms = 0U;
    s_gauge.suv_held_ms = 0U;
    s_gauge.sov_held_ms = 0U;
    s_gauge.pf_key_started = 0;
    s_gauge.pf_key_started_at_ms = 0U;
    s_gauge.soc_is_set = 0;
    s_gauge.soc_start_ppm = 0;
    s_gauge.charge_ma_ms = 0;
    s_gauge.gauging_flags = GAUGING_DSG;
    s_gauge.taper_held_ms = 0U;
    s_gauge.taper_charge_ma_ms = 0;
    s_gauge.taper_periods = 0U;
    s_gauge.shutdown_commanded = 0;
    s_gauge.shutdown_counter_ms = 0U;
    s_gauge.shutdown_first_given = 0;
    s_gauge.shutdown_first_given_at_ms = 0U;
    s_gauge.shut_down = 0;
    s_gauge.now_ms = 0U;
}

void VGauge_PowerOn(void)
{
    reset_gauge();
    s_gauge.pf_status = 0UL;
    s_gauge.bus_voltage_mv = 0U;
    s_gauge.bus_lost = 0;
}

void VGauge_SetSeriesCells(uint32_t cells)
{
    if (cells >= 1U && cells <= MAX_SERIES_CELLS) {
        s_gauge.series_cells = cells;
    }
}

void VGauge_SetBusVoltage(float volts)
{
    s_gauge.bus_voltage_mv = (is_finite_float(volts) && volts > 0.0f) ? unsigned_register(volts * 1000.0f) : (uint16_t)0U;
}

void VGauge_InjectPermanentFail(uint32_t pf_status_bits)
{
    s_gauge.pf_status |= pf_status_bits;
}

void VGauge_SetBusLost(int lost)
{
    s_gauge.bus_lost = (lost != 0) ? 1 : 0;
}

/* The entry of dut/interface/bms_dut_v2_bus.h: the platform takes the bus away and gives it back. */
void bms_dut_bus_lost_v2(int32_t lost)
{
    VGauge_SetBusLost((lost != 0) ? 1 : 0);
}

void VGauge_Step(const VGaugeSettings *settings,
                 const VGaugePackValues *pack,
                 const VGaugeProtectionState *state_in,
                 VGaugeProtectionState *state_out,
                 uint32_t period_ms)
{
    VGaugeProtectionState empty_state;
    const VGaugeProtectionState *state = state_in;
    float x[VGAUGE_PROTECTIONS];
    uint32_t safety = 0UL;
    uint32_t i;
    int valid;
    int charging;
    int temperature_fault;

    if (settings == NULL || pack == NULL || state_in == NULL || state_out == NULL) {
        return;
    }

    /* Power state: SHUTDOWN lasts until a charger is present; the wake-up is a full reset. */
    if (s_gauge.shut_down != 0) {
        if (charger_is_present() == 0) {
            hand_out_safe_state(state_out);
            return;
        }
        reset_gauge();
        for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
            empty_state.count[i] = 0U;
            empty_state.tripped[i] = 0;
        }
        state = &empty_state;
    }

    s_gauge.now_ms += period_ms;

    /* Shutdown by command: the counter runs whether or not the gauge can measure. */
    if (s_gauge.shutdown_commanded != 0) {
        s_gauge.shutdown_counter_ms = later_by(s_gauge.shutdown_counter_ms, period_ms);
        if (s_gauge.shutdown_counter_ms >= SHIP_DELAY_MS && charger_is_present() == 0) {
            enter_shutdown();
            hand_out_safe_state(state_out);
            return;
        }
    }

    valid = pack_values_are_plausible(pack);
    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
        valid = valid &&
                setting_is_valid(&settings->protection[i], PROTECTION_IS_HIGH[i], PROTECTION_SIGN[i],
                                 RECOVERY_HAS_THE_SIGN[i]) &&
                state_is_valid(state->count[i], state->tripped[i], &settings->protection[i]);
    }
    if (!valid) {
        /* Safe state of the gauge: it cannot measure or cannot trust its settings. */
        hand_out_safe_state(state_out);
        s_gauge.safety_status = SAFETY_MODELLED;
        s_gauge.charging_disabled = 1;
        s_gauge.discharging_disabled = 1;
        s_gauge.data_valid = 0;
        /* what must hold for a time starts again */
        s_gauge.suv_held_ms = 0U;
        s_gauge.sov_held_ms = 0U;
        (void)charge_terminates(0, period_ms);
        return;
    }

    /* Measurement registers. */
    s_gauge.cell_voltage_high_mv = unsigned_register(pack->max_cell_voltage_v * 1000.0f);
    s_gauge.cell_voltage_low_mv = unsigned_register(pack->min_cell_voltage_v * 1000.0f);
    s_gauge.current_ma = signed_register(pack->current_a * 1000.0f);
    s_gauge.temperature_dk = unsigned_register(pack->temperature_c * 10.0f + 2731.5f);
    s_gauge.average_current_ma = average_current_with(s_gauge.current_ma);

    /* Gauging: the first valid measurement sets the state of charge, then the charge is counted. */
    if (s_gauge.soc_is_set == 0) {
        s_gauge.soc_start_ppm = soc_from_open_circuit_voltage(s_gauge.cell_voltage_low_mv);
        s_gauge.charge_ma_ms = 0;
        s_gauge.soc_is_set = 1;
    } else {
        s_gauge.charge_ma_ms += (int64_t)s_gauge.current_ma * (int64_t)period_ms;
    }

    /* Protections, on the values before rounding. */
    x[VGAUGE_COV] = pack->max_cell_voltage_v;
    x[VGAUGE_CUV] = pack->min_cell_voltage_v;
    x[VGAUGE_OCC] = pack->current_a;
    x[VGAUGE_OCD] = pack->current_a;
    x[VGAUGE_OT] = pack->temperature_c;
    x[VGAUGE_UT] = pack->temperature_c;
    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
        update_protection(x[i], &settings->protection[i], PROTECTION_IS_HIGH[i],
                          state->count[i], state->tripped[i],
                          &state_out->count[i], &state_out->tripped[i]);
    }

    /*
     * Status word and FET handling. Voltage and current protections disable their own direction. A
     * temperature protection belongs to the direction in use: charging while charge current flows,
     * discharging otherwise. The other direction is left to the host.
     */
    charging = (pack->current_a > 0.0f) ? 1 : 0;
    temperature_fault = (state_out->tripped[VGAUGE_OT] != 0 || state_out->tripped[VGAUGE_UT] != 0) ? 1 : 0;
    if (state_out->tripped[VGAUGE_COV] != 0) {
        safety |= SAFETY_COV;
    }
    if (state_out->tripped[VGAUGE_CUV] != 0) {
        safety |= SAFETY_CUV;
    }
    if (state_out->tripped[VGAUGE_OCC] != 0) {
        safety |= SAFETY_OCC1;
    }
    if (state_out->tripped[VGAUGE_OCD] != 0) {
        safety |= SAFETY_OCD1;
    }
    if (state_out->tripped[VGAUGE_OT] != 0) {
        safety |= (charging != 0) ? SAFETY_OTC : SAFETY_OTD;
    }
    if (state_out->tripped[VGAUGE_UT] != 0) {
        safety |= (charging != 0) ? SAFETY_UTC : SAFETY_UTD;
    }
    s_gauge.safety_status = safety;
    s_gauge.charging_disabled =
        ((safety & (SAFETY_COV | SAFETY_OCC1)) != 0UL || (temperature_fault != 0 && charging != 0)) ? 1 : 0;
    s_gauge.discharging_disabled =
        ((safety & (SAFETY_CUV | SAFETY_OCD1)) != 0UL || (temperature_fault != 0 && charging == 0)) ? 1 : 0;
    s_gauge.data_valid = 1;

    /* Permanent failures and the flags of GaugingStatus, on the registers. */
    if (PF_CHECKS_RUN != 0) {
        check_permanent_failures(period_ms);
    }
    if (charging != 0) {
        s_gauge.gauging_flags &= ~GAUGING_DSG;
    } else {
        s_gauge.gauging_flags |= GAUGING_DSG;
    }
    update_termination_flags(charge_terminates(charging, period_ms));
}

int VGauge_HasValidData(void)
{
    return (s_gauge.data_valid != 0) ? 1 : 0;
}

int VGauge_ChargeFetOn(void)
{
    return (s_gauge.data_valid != 0 && s_gauge.charging_disabled == 0 &&
            s_gauge.emergency_shutdown == 0 && s_gauge.pf_status == 0UL &&
            shutdown_holds_fets_off() == 0 &&
            (CHGFET_OFF_AT_TC == 0 || (s_gauge.gauging_flags & GAUGING_TC) == 0UL)) ? 1 : 0;
}

int VGauge_DischargeFetOn(void)
{
    return (s_gauge.data_valid != 0 && s_gauge.discharging_disabled == 0 &&
            s_gauge.emergency_shutdown == 0 && s_gauge.pf_status == 0UL &&
            shutdown_holds_fets_off() == 0) ? 1 : 0;
}

uint32_t VGauge_OperationStatus(void)
{
    return (s_gauge.shut_down != 0) ? 0UL : operation_status();
}

int VGauge_IsShutDown(void)
{
    return (s_gauge.shut_down != 0) ? 1 : 0;
}

/* ---------------------------------------------------------------------------- SMBus target */
/* While the bus is lost (VGauge_SetBusLost) no transfer reaches the gauge: each of the three gives no acknowledge
   before it looks at anything. */
int VGauge_ReadWord(uint8_t command, uint16_t *value)
{
    if (s_gauge.bus_lost != 0) {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    if (value == NULL || s_gauge.data_valid == 0) {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    if (command == CMD_TEMPERATURE) {
        *value = s_gauge.temperature_dk;
    } else if (command == CMD_VOLTAGE) {
        *value = stack_voltage_mv();
    } else if (command == CMD_CURRENT) {
        *value = (uint16_t)s_gauge.current_ma;
    } else if (command == CMD_AVERAGE_CURRENT) {
        *value = (uint16_t)s_gauge.average_current_ma;
    } else if (command == CMD_RELATIVE_SOC) {
        *value = relative_state_of_charge_pct();
    } else if (command == CMD_REMAINING_CAPACITY) {
        *value = remaining_capacity_mah();
    } else if (command == CMD_FULL_CHARGE_CAPACITY) {
        *value = full_charge_capacity_mah();
    } else {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    return VGAUGE_OK;
}

int VGauge_WriteWord(uint8_t command, uint16_t value)
{
    if (s_gauge.bus_lost != 0) {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    if (s_gauge.data_valid == 0 || command != CMD_MANUFACTURER_ACCESS) {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    if (value == MAC_MFC_ENABLE) {
        s_gauge.mfc_enabled = 1;
        s_gauge.mfc_enabled_at_ms = s_gauge.now_ms;
    } else if (value == MAC_MFC_FETS_OFF) {
        if (s_gauge.mfc_enabled != 0 &&
            (s_gauge.now_ms - s_gauge.mfc_enabled_at_ms) <= VGAUGE_MFC_WINDOW_MS) {
            s_gauge.emergency_shutdown = 1;
        }
        s_gauge.mfc_enabled = 0;
    } else if (value == MAC_EMSHUT_EXIT) {
        s_gauge.emergency_shutdown = 0;
    } else if (value == MAC_SHUTDOWN) {
        shutdown_command();
    } else if (value == MANUAL_PF_KEY_1) {
        s_gauge.pf_key_started = 1;
        s_gauge.pf_key_started_at_ms = s_gauge.now_ms;
    } else if (value == MANUAL_PF_KEY_2) {
        if (s_gauge.pf_key_started != 0 &&
            (s_gauge.now_ms - s_gauge.pf_key_started_at_ms) <= VGAUGE_MFC_WINDOW_MS) {
            s_gauge.pf_status |= PF_FORCE;
        }
        s_gauge.pf_key_started = 0;
    } else {
        /* a word this model does not know: acknowledged and without effect */
    }
    return VGAUGE_OK;
}

int VGauge_ReadBlock(uint8_t command, uint8_t *data, uint8_t capacity, uint8_t *length)
{
    uint8_t block[DA_STATUS_1_BYTES];
    uint8_t size;
    uint8_t i;

    if (s_gauge.bus_lost != 0) {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    if (data == NULL || length == NULL || s_gauge.data_valid == 0) {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    for (i = 0U; i < DA_STATUS_1_BYTES; ++i) {
        block[i] = 0U;
    }
    if (command == CMD_SAFETY_STATUS) {
        put_status(s_gauge.safety_status, block);
        size = (uint8_t)STATUS_BYTES;
    } else if (command == CMD_PF_STATUS) {
        put_status(s_gauge.pf_status, block);
        size = (uint8_t)STATUS_BYTES;
    } else if (command == CMD_OPERATION_STATUS) {
        put_status(operation_status(), block);
        size = (uint8_t)STATUS_BYTES;
    } else if (command == CMD_GAUGING_STATUS) {
        put_status(s_gauge.gauging_flags, block);
        size = (uint8_t)STATUS_BYTES;
    } else if (command == CMD_DA_STATUS_1) {
        put_da_status_1(block);
        size = (uint8_t)DA_STATUS_1_BYTES;
    } else if (command == CMD_DA_STATUS_2) {
        put_da_status_2(block);
        size = (uint8_t)DA_STATUS_2_BYTES;
    } else {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    if (size > capacity) {
        size = capacity;
    }
    for (i = 0U; i < size; ++i) {
        data[i] = block[i];
    }
    *length = size;
    return VGAUGE_OK;
}
