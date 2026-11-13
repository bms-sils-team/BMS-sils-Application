/*
 * Gauge IC + host MCU example with SMBus, simulation part: the virtual gauge (see virtual_gauge.h).
 * A model, not firmware under test.
 *
 * Tick semantics of a protection: it trips on the N-th consecutive tick on which its condition holds
 * (inclusive comparison) and recovers on the M-th consecutive tick on which its recovery condition
 * holds; the counter restarts on any tick on which the condition does not hold.
 */

#include "virtual_gauge.h"

#include <float.h>
#include <stddef.h>

/* Commands (SLUUCP8A, chapter 16). */
#define CMD_MANUFACTURER_ACCESS     0x00U
#define CMD_TEMPERATURE             0x08U
#define CMD_CURRENT                 0x0AU
#define CMD_RELATIVE_SOC            0x0DU
#define CMD_SAFETY_STATUS           0x51U
#define CMD_OPERATION_STATUS        0x54U
#define CMD_DA_STATUS_1             0x71U

#define STATUS_BYTES                4U
#define DA_STATUS_1_BYTES           32U

/* ManufacturerAccess words of the manual FET control (SLUUCP8A, section 5.6). */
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

/* OperationStatus bits. */
#define OP_DSG          (1UL << 1)
#define OP_CHG          (1UL << 2)
#define OP_EMSHUT       (1UL << 6)
#define OP_SDV          (1UL << 10)
#define OP_XDSG         (1UL << 13)
#define OP_XCHG         (1UL << 14)

/* 1: trips at or above the threshold (COV, OCC, OT), 0: at or below it (CUV, OCD, UT). */
static const int PROTECTION_IS_HIGH[VGAUGE_PROTECTIONS] = {1, 0, 1, 0, 1, 0};
/* +1: both thresholds must be >= 0, -1: both <= 0 (discharge current), 0: any sign (temperatures). */
static const int PROTECTION_SIGN[VGAUGE_PROTECTIONS] = {1, 1, 1, -1, 0, 0};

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

typedef struct {
    /* measurement registers */
    uint16_t cell_voltage_high_mv;
    uint16_t cell_voltage_low_mv;
    int16_t current_ma;
    uint16_t temperature_dk;
    /* protections and FET handling */
    uint32_t safety_status;
    int32_t charging_disabled;      /* XCHG */
    int32_t discharging_disabled;   /* XDSG */
    int32_t emergency_shutdown;     /* EMSHUT, set and cleared by the host */
    int32_t data_valid;             /* 0: no valid measurement, settings or state in this tick */
    /* manual FET control sequence */
    int32_t mfc_enabled;
    uint32_t mfc_enabled_at_ms;
    /* gauging */
    int32_t soc_is_set;
    int32_t soc_start_ppm;          /* state of charge at the first valid measurement */
    int64_t charge_ma_ms;           /* charge counted since then */
    /* time since power-on */
    uint32_t now_ms;
} VirtualGauge;

static VirtualGauge s_gauge;

/* ---------------------------------------------------------------------------- validity, as the contract */
static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

static int setting_is_valid(const VGaugeProtectionSetting *s, int high, int sign)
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
    if (sign > 0 && (s->trip < 0.0f || s->recovery < 0.0f)) {
        return 0;
    }
    if (sign < 0 && (s->trip > 0.0f || s->recovery > 0.0f)) {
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

static uint16_t relative_state_of_charge_pct(void)
{
    int64_t ppm;

    if (s_gauge.soc_is_set == 0) {
        return 0U;
    }
    /* 1 mAh = 3 600 000 mA ms, so ppm of the capacity = mA ms / (capacity in mAh * 3.6) */
    ppm = (int64_t)s_gauge.soc_start_ppm +
          (s_gauge.charge_ma_ms * 10) / ((int64_t)VGAUGE_DESIGN_CAPACITY_MAH * 36);
    if (ppm < 0) {
        ppm = 0;
    }
    if (ppm > (int64_t)SOC_FULL_PPM) {
        ppm = (int64_t)SOC_FULL_PPM;
    }
    return (uint16_t)((ppm + 5000) / 10000);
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

/* ---------------------------------------------------------------------------- the device */
void VGauge_PowerOn(void)
{
    s_gauge.cell_voltage_high_mv = 0U;
    s_gauge.cell_voltage_low_mv = 0U;
    s_gauge.current_ma = 0;
    s_gauge.temperature_dk = 0U;
    s_gauge.safety_status = 0UL;
    s_gauge.charging_disabled = 0;
    s_gauge.discharging_disabled = 0;
    s_gauge.emergency_shutdown = 0;
    s_gauge.data_valid = 0;
    s_gauge.mfc_enabled = 0;
    s_gauge.mfc_enabled_at_ms = 0U;
    s_gauge.soc_is_set = 0;
    s_gauge.soc_start_ppm = 0;
    s_gauge.charge_ma_ms = 0;
    s_gauge.now_ms = 0U;
}

void VGauge_Step(const VGaugeSettings *settings,
                 const VGaugePackValues *pack,
                 const VGaugeProtectionState *state_in,
                 VGaugeProtectionState *state_out,
                 uint32_t period_ms)
{
    float x[VGAUGE_PROTECTIONS];
    uint32_t safety = 0UL;
    uint32_t i;
    int valid;
    int charging;
    int temperature_fault;

    if (settings == NULL || pack == NULL || state_in == NULL || state_out == NULL) {
        return;
    }

    s_gauge.now_ms += period_ms;

    valid = pack_values_are_plausible(pack);
    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
        valid = valid &&
                setting_is_valid(&settings->protection[i], PROTECTION_IS_HIGH[i], PROTECTION_SIGN[i]) &&
                state_is_valid(state_in->count[i], state_in->tripped[i], &settings->protection[i]);
    }
    if (!valid) {
        /* Safe state of the gauge: it cannot measure or cannot trust its settings. */
        for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
            state_out->count[i] = 0U;
            state_out->tripped[i] = 1;
        }
        s_gauge.safety_status = SAFETY_MODELLED;
        s_gauge.charging_disabled = 1;
        s_gauge.discharging_disabled = 1;
        s_gauge.data_valid = 0;
        return;
    }

    /* Measurement registers. */
    s_gauge.cell_voltage_high_mv = unsigned_register(pack->max_cell_voltage_v * 1000.0f);
    s_gauge.cell_voltage_low_mv = unsigned_register(pack->min_cell_voltage_v * 1000.0f);
    s_gauge.current_ma = signed_register(pack->current_a * 1000.0f);
    s_gauge.temperature_dk = unsigned_register(pack->temperature_c * 10.0f + 2731.5f);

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
                          state_in->count[i], state_in->tripped[i],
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
}

int VGauge_HasValidData(void)
{
    return (s_gauge.data_valid != 0) ? 1 : 0;
}

int VGauge_ChargeFetOn(void)
{
    return (s_gauge.data_valid != 0 && s_gauge.charging_disabled == 0 &&
            s_gauge.emergency_shutdown == 0) ? 1 : 0;
}

int VGauge_DischargeFetOn(void)
{
    return (s_gauge.data_valid != 0 && s_gauge.discharging_disabled == 0 &&
            s_gauge.emergency_shutdown == 0) ? 1 : 0;
}

/* ---------------------------------------------------------------------------- SMBus target */
int VGauge_ReadWord(uint8_t command, uint16_t *value)
{
    if (value == NULL || s_gauge.data_valid == 0) {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    if (command == CMD_TEMPERATURE) {
        *value = s_gauge.temperature_dk;
    } else if (command == CMD_CURRENT) {
        *value = (uint16_t)s_gauge.current_ma;
    } else if (command == CMD_RELATIVE_SOC) {
        *value = relative_state_of_charge_pct();
    } else {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    return VGAUGE_OK;
}

int VGauge_WriteWord(uint8_t command, uint16_t value)
{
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

    if (data == NULL || length == NULL || s_gauge.data_valid == 0) {
        return VGAUGE_NO_ACKNOWLEDGE;
    }
    for (i = 0U; i < DA_STATUS_1_BYTES; ++i) {
        block[i] = 0U;
    }
    if (command == CMD_SAFETY_STATUS) {
        put_status(s_gauge.safety_status, block);
        size = (uint8_t)STATUS_BYTES;
    } else if (command == CMD_OPERATION_STATUS) {
        put_status(operation_status(), block);
        size = (uint8_t)STATUS_BYTES;
    } else if (command == CMD_DA_STATUS_1) {
        block[0] = (uint8_t)(s_gauge.cell_voltage_high_mv & 0xFFU);
        block[1] = (uint8_t)((s_gauge.cell_voltage_high_mv >> 8) & 0xFFU);
        block[2] = (uint8_t)(s_gauge.cell_voltage_low_mv & 0xFFU);
        block[3] = (uint8_t)((s_gauge.cell_voltage_low_mv >> 8) & 0xFFU);
        size = (uint8_t)DA_STATUS_1_BYTES;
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
