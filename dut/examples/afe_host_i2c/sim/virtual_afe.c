/*
 * AFE IC + host MCU example with I2C (dut/examples/afe_host_i2c), simulation part: the virtual BQ76952.
 * What the model does and does not do is described in virtual_afe.h.
 */

#include "virtual_afe.h"

#include <float.h>
#include <math.h>
#include <stddef.h>

/* Direct commands (SLUUBY2B section 12.2) */
#define REG_SAFETY_STATUS_A     0x03U
#define REG_SAFETY_STATUS_B     0x05U
#define REG_SAFETY_STATUS_C     0x07U
#define REG_BATTERY_STATUS      0x12U   /* bit 0 [CFGUPDATE] */
#define REG_CELL1_VOLTAGE       0x14U   /* cell n at 0x14 + 2 (n - 1), cells 1 .. 16 */
#define REG_STACK_VOLTAGE       0x34U
#define REG_CC2_CURRENT         0x3AU
#define REG_SUBCOMMAND          0x3EU
#define REG_TRANSFER_BUFFER     0x40U
#define REG_CHECKSUM            0x60U
#define REG_LENGTH              0x61U
#define REG_TS1_TEMPERATURE     0x70U
#define REG_FET_STATUS          0x7FU

/* Subcommands (sections 12.3, 12.4) */
#define SUB_FET_ENABLE          0x0022U
#define SUB_MANUFACTURING_STATUS 0x0057U
#define SUB_SET_CFGUPDATE       0x0090U
#define SUB_EXIT_CFGUPDATE      0x0092U
#define SUB_DSG_PDSG_OFF        0x0093U
#define SUB_CHG_PCHG_OFF        0x0094U
#define SUB_ALL_FETS_OFF        0x0095U
#define SUB_ALL_FETS_ON         0x0096U
#define SUB_FET_CONTROL         0x0097U

/* Data memory (section 13) and its defaults */
#define DM_ENABLED_PROTECTIONS_A 0x9261U
#define DM_ENABLED_PROTECTIONS_B 0x9262U
#define DM_ENABLED_PROTECTIONS_C 0x9263U
#define DM_DA_CONFIGURATION     0x9303U
#define DM_FIRST_ADDRESS        0x9180U
#define DEFAULT_PROTECTIONS_A   0x88U
#define DEFAULT_PROTECTIONS_B   0x00U
#define DEFAULT_PROTECTIONS_C   0x00U
#define DEFAULT_DA_CONFIGURATION 0x05U

/* Bits */
#define BATTERY_STATUS_CFGUPDATE 0x01U
#define MFG_STATUS_FET_EN       0x0010U
#define FET_STATUS_CHG          0x01U
#define FET_STATUS_DSG          0x04U
#define BLOCK_DSG               0x01U   /* FET_CONTROL byte, Table 12-29 */
#define BLOCK_PDSG              0x02U
#define BLOCK_CHG               0x04U
#define BLOCK_PCHG              0x08U

#define MAX_CELLS               16U
#define BUFFER_BYTES            32U

static struct {
    int valid;                      /* a valid measurement is held */
    int16_t cell_mv[MAX_CELLS];
    int32_t stack_mv;
    float current_a;
    float temperature_c;
    int cfgupdate;
    int fet_en;
    uint8_t host_block;             /* the FET_CONTROL bits the host has set */
    int pin_cfetoff;
    int pin_dfetoff;
    uint8_t protections_a;
    uint8_t protections_b;
    uint8_t protections_c;
    uint8_t da_configuration;
    uint16_t subcommand;            /* 0x3E/0x3F */
    uint8_t buffer[BUFFER_BYTES];   /* 0x40 .. 0x5F */
    uint8_t checksum;               /* 0x60 */
    uint8_t length;                 /* 0x61 */
    uint32_t refused_writes;
} s;

static int is_finite_float(float value)
{
    return value >= -FLT_MAX && value <= FLT_MAX;
}

/* A measured value in the units of a register: rounded to the nearest unit (half away from zero) and limited to
   the range of a signed 16-bit register. The model computes in double precision, so that a value one float32 step
   from a threshold keeps its side of the threshold where the unit allows it. */
static int16_t to_int16(double value)
{
    if (value > 32767.0) {
        return (int16_t)32767;
    }
    if (value < -32768.0) {
        return (int16_t)(-32768);
    }
    return (int16_t)lround(value);
}

static void clear_response(void)
{
    uint32_t i;

    for (i = 0U; i < BUFFER_BYTES; ++i) {
        s.buffer[i] = 0U;
    }
    s.checksum = 0U;
    s.length = 0U;
}

/* A response in the transfer buffer: its checksum and length as the host reads them at 0x60/0x61. */
static void set_response(const uint8_t *bytes, uint32_t count)
{
    uint32_t sum = (uint32_t)(s.subcommand & 0xFFU) + (uint32_t)(s.subcommand >> 8);
    uint32_t i;

    clear_response();
    for (i = 0U; i < count && i < BUFFER_BYTES; ++i) {
        s.buffer[i] = bytes[i];
        sum += (uint32_t)bytes[i];
    }
    s.checksum = (uint8_t)(~sum & 0xFFU);
    s.length = (uint8_t)(count + 4U);
}

static int is_data_memory_address(uint16_t value)
{
    return value >= DM_FIRST_ADDRESS;
}

static int read_data_memory(uint16_t address, uint8_t *value)
{
    switch (address) {
    case DM_ENABLED_PROTECTIONS_A:
        *value = s.protections_a;
        return 1;
    case DM_ENABLED_PROTECTIONS_B:
        *value = s.protections_b;
        return 1;
    case DM_ENABLED_PROTECTIONS_C:
        *value = s.protections_c;
        return 1;
    case DM_DA_CONFIGURATION:
        *value = s.da_configuration;
        return 1;
    default:
        return 0;
    }
}

static void write_data_memory(uint16_t address, uint8_t value)
{
    switch (address) {
    case DM_ENABLED_PROTECTIONS_A:
        s.protections_a = value;
        break;
    case DM_ENABLED_PROTECTIONS_B:
        s.protections_b = value;
        break;
    case DM_ENABLED_PROTECTIONS_C:
        s.protections_c = value;
        break;
    case DM_DA_CONFIGURATION:
        s.da_configuration = value;
        break;
    default:
        s.refused_writes += 1U;         /* a setting the model does not hold */
        break;
    }
}

/* A subcommand written alone to 0x3E/0x3F: a command, a read request, or a data memory read. */
static void execute_subcommand(uint16_t subcommand)
{
    uint8_t bytes[2];
    uint8_t value = 0U;

    clear_response();
    if (is_data_memory_address(subcommand)) {
        if (read_data_memory(subcommand, &value)) {
            set_response(&value, 1U);
        }
        return;
    }
    switch (subcommand) {
    case SUB_FET_ENABLE:
        s.fet_en = (s.fet_en != 0) ? 0 : 1;
        break;
    case SUB_MANUFACTURING_STATUS:
        bytes[0] = (uint8_t)(((s.fet_en != 0) ? MFG_STATUS_FET_EN : 0U) & 0xFFU);
        bytes[1] = 0U;
        set_response(bytes, 2U);
        break;
    case SUB_SET_CFGUPDATE:
        s.cfgupdate = 1;
        break;
    case SUB_EXIT_CFGUPDATE:
        s.cfgupdate = 0;
        break;
    case SUB_DSG_PDSG_OFF:
        s.host_block |= (uint8_t)(BLOCK_DSG | BLOCK_PDSG);
        break;
    case SUB_CHG_PCHG_OFF:
        s.host_block |= (uint8_t)(BLOCK_CHG | BLOCK_PCHG);
        break;
    case SUB_ALL_FETS_OFF:
        s.host_block = (uint8_t)(BLOCK_DSG | BLOCK_PDSG | BLOCK_CHG | BLOCK_PCHG);
        break;
    case SUB_ALL_FETS_ON:
        s.host_block = 0U;
        break;
    default:
        break;                      /* not modelled: no effect */
    }
}

/* The checksum and the length written to 0x60/0x61 complete a write of data through the transfer buffer. */
static void complete_write(uint8_t checksum, uint8_t length)
{
    uint32_t count;
    uint32_t sum = (uint32_t)(s.subcommand & 0xFFU) + (uint32_t)(s.subcommand >> 8);
    uint32_t i;

    if (length < 5U || length > (uint8_t)(BUFFER_BYTES + 4U)) {
        s.refused_writes += 1U;
        return;
    }
    count = (uint32_t)length - 4U;
    for (i = 0U; i < count; ++i) {
        sum += (uint32_t)s.buffer[i];
    }
    if ((uint8_t)(~sum & 0xFFU) != checksum) {
        s.refused_writes += 1U;
        return;
    }
    if (s.subcommand == SUB_FET_CONTROL && count == 1U) {
        s.host_block = (uint8_t)(s.buffer[0] & (BLOCK_DSG | BLOCK_PDSG | BLOCK_CHG | BLOCK_PCHG));
        return;
    }
    if (is_data_memory_address(s.subcommand) && count == 1U && s.cfgupdate != 0) {
        write_data_memory(s.subcommand, s.buffer[0]);
        return;
    }
    s.refused_writes += 1U;
}

static uint8_t fet_status(void)
{
    uint8_t status = 0U;

    if (VAfe_ChargeFetOn() != 0) {
        status |= FET_STATUS_CHG;
    }
    if (VAfe_DischargeFetOn() != 0) {
        status |= FET_STATUS_DSG;
    }
    return status;
}

static uint8_t low_byte(int32_t value)
{
    return (uint8_t)((uint32_t)value & 0xFFU);
}

static uint8_t high_byte(int32_t value)
{
    return (uint8_t)(((uint32_t)value >> 8) & 0xFFU);
}

/* The current in user-amps (DA Configuration [USER_AMPS_1:0]: 0.1 mA, 1 mA, 10 mA, 100 mA). */
static int16_t current_in_user_amps(void)
{
    static const float MA_PER_UNIT[4] = {0.1f, 1.0f, 10.0f, 100.0f};

    return to_int16((double)s.current_a * 1000.0 / (double)MA_PER_UNIT[s.da_configuration & 0x03U]);
}

/* The stack voltage in user-volts (DA Configuration [USER_VOLTS_CV]: 10 mV when set, else 1 mV). */
static int16_t stack_in_user_volts(void)
{
    double millivolts = (double)s.stack_mv;

    return to_int16(((s.da_configuration & 0x04U) != 0U) ? millivolts / 10.0 : millivolts);
}

/* One byte of the direct command space. Returns 0 for a byte the host may not read now. */
static int byte_at(uint8_t reg, uint8_t *value)
{
    int32_t word;

    if (reg == REG_SAFETY_STATUS_A || reg == REG_SAFETY_STATUS_B || reg == REG_SAFETY_STATUS_C) {
        *value = 0U;                        /* the protections of the IC are not modelled */
        return 1;
    }
    if (reg == REG_BATTERY_STATUS || reg == REG_BATTERY_STATUS + 1U) {
        *value = (reg == REG_BATTERY_STATUS && s.cfgupdate != 0) ? BATTERY_STATUS_CFGUPDATE : 0U;
        return 1;
    }
    if (reg >= REG_CELL1_VOLTAGE && reg < REG_CELL1_VOLTAGE + 2U * MAX_CELLS) {
        if (s.valid == 0) {
            return 0;
        }
        word = (int32_t)s.cell_mv[(reg - REG_CELL1_VOLTAGE) / 2U];
        *value = (((reg - REG_CELL1_VOLTAGE) & 1U) == 0U) ? low_byte(word) : high_byte(word);
        return 1;
    }
    if (reg == REG_STACK_VOLTAGE || reg == REG_STACK_VOLTAGE + 1U) {
        if (s.valid == 0) {
            return 0;
        }
        word = (int32_t)stack_in_user_volts();
        *value = (reg == REG_STACK_VOLTAGE) ? low_byte(word) : high_byte(word);
        return 1;
    }
    if (reg == REG_CC2_CURRENT || reg == REG_CC2_CURRENT + 1U) {
        if (s.valid == 0) {
            return 0;
        }
        word = (int32_t)current_in_user_amps();
        *value = (reg == REG_CC2_CURRENT) ? low_byte(word) : high_byte(word);
        return 1;
    }
    if (reg == REG_TS1_TEMPERATURE || reg == REG_TS1_TEMPERATURE + 1U) {
        if (s.valid == 0) {
            return 0;
        }
        word = (int32_t)to_int16((double)s.temperature_c * 10.0 + 2731.5);   /* degC -> 0.1 K */
        *value = (reg == REG_TS1_TEMPERATURE) ? low_byte(word) : high_byte(word);
        return 1;
    }
    if (reg == REG_SUBCOMMAND || reg == REG_SUBCOMMAND + 1U) {
        /* A subcommand completes at once in the model, so the readback is what was written. */
        *value = (reg == REG_SUBCOMMAND) ? (uint8_t)(s.subcommand & 0xFFU) : (uint8_t)(s.subcommand >> 8);
        return 1;
    }
    if (reg >= REG_TRANSFER_BUFFER && reg < REG_TRANSFER_BUFFER + BUFFER_BYTES) {
        *value = s.buffer[reg - REG_TRANSFER_BUFFER];
        return 1;
    }
    if (reg == REG_CHECKSUM) {
        *value = s.checksum;
        return 1;
    }
    if (reg == REG_LENGTH) {
        *value = s.length;
        return 1;
    }
    if (reg == REG_FET_STATUS) {
        *value = fet_status();
        return 1;
    }
    return 0;
}

void VAfe_PowerOn(void)
{
    uint32_t i;

    s.valid = 0;
    for (i = 0U; i < MAX_CELLS; ++i) {
        s.cell_mv[i] = 0;
    }
    s.stack_mv = 0;
    s.current_a = 0.0f;
    s.temperature_c = 25.0f;
    s.cfgupdate = 0;
    s.fet_en = 0;                       /* the default: FET Test mode */
    s.host_block = 0U;
    s.pin_cfetoff = 0;
    s.pin_dfetoff = 0;
    s.protections_a = DEFAULT_PROTECTIONS_A;
    s.protections_b = DEFAULT_PROTECTIONS_B;
    s.protections_c = DEFAULT_PROTECTIONS_C;
    s.da_configuration = DEFAULT_DA_CONFIGURATION;
    s.subcommand = 0U;
    clear_response();
    s.refused_writes = 0U;
}

void VAfe_Measure(float max_cell_v, float min_cell_v, float current_a, float temperature_c)
{
    uint32_t i;
    double mean_v;

    s.valid = is_finite_float(max_cell_v) && is_finite_float(min_cell_v) && is_finite_float(current_a) &&
              is_finite_float(temperature_c) && max_cell_v >= 0.0f && min_cell_v >= 0.0f &&
              max_cell_v >= min_cell_v && temperature_c >= -100.0f && temperature_c <= 200.0f;
    if (s.valid == 0) {
        return;                         /* the registers keep the last valid values; reads are refused */
    }
    mean_v = 0.5 * ((double)max_cell_v + (double)min_cell_v);
    s.stack_mv = 0;
    for (i = 0U; i < MAX_CELLS; ++i) {
        if (i >= VAFE_SERIES_CELLS) {
            s.cell_mv[i] = 0;
        } else if (i == 0U) {
            s.cell_mv[i] = to_int16((double)max_cell_v * 1000.0);
        } else if (i == 1U) {
            s.cell_mv[i] = to_int16((double)min_cell_v * 1000.0);
        } else {
            s.cell_mv[i] = to_int16(mean_v * 1000.0);
        }
        s.stack_mv += (int32_t)s.cell_mv[i];
    }
    s.current_a = current_a;
    s.temperature_c = temperature_c;
}

int VAfe_I2cWrite(uint8_t address, uint8_t reg, const uint8_t *data, uint8_t length)
{
    uint32_t i;

    if (address != VAFE_I2C_ADDRESS || data == NULL || length == 0U) {
        return VAFE_NACK;
    }
    if (reg == REG_SUBCOMMAND) {
        if (length < 2U || length > (uint8_t)(2U + BUFFER_BYTES)) {
            return VAFE_NACK;
        }
        s.subcommand = (uint16_t)((uint16_t)data[0] | (uint16_t)((uint16_t)data[1] << 8));
        if (length == 2U) {
            execute_subcommand(s.subcommand);
            return VAFE_OK;
        }
        clear_response();
        for (i = 2U; i < length; ++i) {
            s.buffer[i - 2U] = data[i];  /* the bytes after 0x3F land at 0x40 on */
        }
        return VAFE_OK;
    }
    if (reg >= REG_TRANSFER_BUFFER && reg < REG_TRANSFER_BUFFER + BUFFER_BYTES) {
        if ((uint32_t)(reg - REG_TRANSFER_BUFFER) + (uint32_t)length > BUFFER_BYTES) {
            return VAFE_NACK;
        }
        for (i = 0U; i < length; ++i) {
            s.buffer[(uint32_t)(reg - REG_TRANSFER_BUFFER) + i] = data[i];
        }
        return VAFE_OK;
    }
    if (reg == REG_CHECKSUM && length == 2U) {
        complete_write(data[0], data[1]);  /* checksum and length must be written together as a word */
        return VAFE_OK;
    }
    return VAFE_NACK;
}

int VAfe_I2cRead(uint8_t address, uint8_t reg, uint8_t *data, uint8_t length)
{
    uint32_t i;

    if (address != VAFE_I2C_ADDRESS || data == NULL || length == 0U) {
        return VAFE_NACK;
    }
    for (i = 0U; i < length; ++i) {
        if ((uint32_t)reg + i > 0x7FU || byte_at((uint8_t)((uint32_t)reg + i), &data[i]) == 0) {
            return VAFE_NACK;
        }
    }
    return VAFE_OK;
}

void VAfe_SetFetOffPins(int cfetoff, int dfetoff)
{
    s.pin_cfetoff = (cfetoff != 0) ? 1 : 0;
    s.pin_dfetoff = (dfetoff != 0) ? 1 : 0;
}

int VAfe_ChargeFetOn(void)
{
    return (s.fet_en != 0 && s.cfgupdate == 0 && (s.host_block & BLOCK_CHG) == 0U && s.pin_cfetoff == 0) ? 1 : 0;
}

int VAfe_DischargeFetOn(void)
{
    return (s.fet_en != 0 && s.cfgupdate == 0 && (s.host_block & BLOCK_DSG) == 0U && s.pin_dfetoff == 0) ? 1 : 0;
}

int VAfe_HasValidMeasurement(void)
{
    return s.valid;
}

uint32_t VAfe_EnabledProtections(void)
{
    return (uint32_t)s.protections_a | ((uint32_t)s.protections_b << 8) | ((uint32_t)s.protections_c << 16);
}

uint32_t VAfe_RefusedWrites(void)
{
    return s.refused_writes;
}
