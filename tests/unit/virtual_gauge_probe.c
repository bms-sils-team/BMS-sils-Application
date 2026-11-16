/*
 * The virtual gauge alone as a DLL, for tests/python/test_virtual_gauge_registers.py.
 *
 * It is compiled with one copy of dut/examples/gauge_host_smbus/sim/virtual_gauge.c and exports the
 * functions of the gauge under names of its own. It keeps what the caller of the gauge keeps: the settings
 * of the six protections and their delay counters and trip states, carried from tick to tick as the harness
 * of the platform does. One function runs a sequence of ticks and writes down what a host could read after
 * each of them. The file holds no logic of the gauge.
 *
 * VGAUGE_PROBE_FIRST_GAUGE: the file is compiled with the gauge as it was before it got more registers
 * (tests take that copy from the history of the repository). That gauge has none of the functions of the
 * last block, so they are left out.
 */

#include <stddef.h>
#include <stdint.h>

#include "virtual_gauge.h"

#define PROBE_EXPORT __declspec(dllexport)

#define PROBE_BLOCK_BYTES   32U
#define PROBE_NO_WORD       0U      /* in the list of words to write: nothing to write */

static VGaugeSettings s_settings;
static VGaugeProtectionState s_state;

/* ---------------------------------------------------------------------------- what the caller keeps */
PROBE_EXPORT void vgp_set_settings(const float thresholds[2U * VGAUGE_PROTECTIONS],
                                   const uint32_t delays[2U * VGAUGE_PROTECTIONS])
{
    uint32_t i;

    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
        s_settings.protection[i].trip = thresholds[2U * i];
        s_settings.protection[i].recovery = thresholds[2U * i + 1U];
        s_settings.protection[i].trip_ticks = delays[2U * i];
        s_settings.protection[i].recovery_ticks = delays[2U * i + 1U];
    }
}

PROBE_EXPORT void vgp_set_state(const uint32_t count[VGAUGE_PROTECTIONS], const int32_t tripped[VGAUGE_PROTECTIONS])
{
    uint32_t i;

    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
        s_state.count[i] = count[i];
        s_state.tripped[i] = tripped[i];
    }
}

PROBE_EXPORT void vgp_get_state(uint32_t count[VGAUGE_PROTECTIONS], int32_t tripped[VGAUGE_PROTECTIONS])
{
    uint32_t i;

    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
        count[i] = s_state.count[i];
        tripped[i] = s_state.tripped[i];
    }
}

/* ---------------------------------------------------------------------------- the gauge */
PROBE_EXPORT void vgp_power_on(void)
{
    VGauge_PowerOn();
}

/* `ticks` ticks with the same pack values; the protection state goes in and comes out. */
PROBE_EXPORT void vgp_step(float max_cell_voltage_v, float min_cell_voltage_v, float current_a, float temperature_c,
                           uint32_t period_ms, uint32_t ticks)
{
    VGaugePackValues pack;
    VGaugeProtectionState state_out;
    uint32_t k;

    pack.max_cell_voltage_v = max_cell_voltage_v;
    pack.min_cell_voltage_v = min_cell_voltage_v;
    pack.current_a = current_a;
    pack.temperature_c = temperature_c;
    for (k = 0U; k < ticks; ++k) {
        state_out = s_state;
        VGauge_Step(&s_settings, &pack, &s_state, &state_out, period_ms);
        s_state = state_out;
    }
}

PROBE_EXPORT int vgp_read_word(uint8_t command, uint16_t *value)
{
    return VGauge_ReadWord(command, value);
}

PROBE_EXPORT int vgp_write_word(uint8_t command, uint16_t value)
{
    return VGauge_WriteWord(command, value);
}

PROBE_EXPORT int vgp_read_block(uint8_t command, uint8_t *data, uint8_t capacity, uint8_t *length)
{
    return VGauge_ReadBlock(command, data, capacity, length);
}

PROBE_EXPORT int vgp_has_valid_data(void)
{
    return VGauge_HasValidData();
}

PROBE_EXPORT int vgp_charge_fet_on(void)
{
    return VGauge_ChargeFetOn();
}

PROBE_EXPORT int vgp_discharge_fet_on(void)
{
    return VGauge_DischargeFetOn();
}

/* ---------------------------------------------------------------------------- a sequence of ticks */
/* The bytes one tick takes in the record of vgp_record. */
PROBE_EXPORT uint32_t vgp_record_bytes(uint32_t words, uint32_t blocks)
{
    return 3U * words + (2U + PROBE_BLOCK_BYTES) * blocks + 3U + VGAUGE_PROTECTIONS + 4U * VGAUGE_PROTECTIONS;
}

/*
 * Runs `ticks` ticks. Tick k takes its four pack values from rows[4 k .. 4 k + 3] (highest cell voltage,
 * lowest cell voltage, current, temperature) and then writes the two words writes[2 k] and writes[2 k + 1]
 * to ManufacturerAccess, each unless it is PROBE_NO_WORD (`writes` may be NULL). After that the record of
 * the tick is written to `out`:
 *   per word command:  1 if acknowledged else 0, then the value, low byte first (0 when not acknowledged);
 *   per block command: 1 if acknowledged else 0, the length, then 32 bytes (0 where the block has none);
 *   the charge FET pin, the discharge FET pin, VGauge_HasValidData;
 *   the six trip states, one byte each; the six delay counters, four bytes each, low byte first.
 */
PROBE_EXPORT void vgp_record(const float *rows, const uint16_t *writes, uint32_t ticks, uint32_t period_ms,
                             const uint8_t *word_commands, uint32_t words,
                             const uint8_t *block_commands, uint32_t blocks, uint8_t *out)
{
    uint8_t *p = out;
    uint32_t k;
    uint32_t i;
    uint32_t b;

    for (k = 0U; k < ticks; ++k) {
        vgp_step(rows[4U * k], rows[4U * k + 1U], rows[4U * k + 2U], rows[4U * k + 3U], period_ms, 1U);
        if (writes != NULL) {
            for (i = 0U; i < 2U; ++i) {
                if (writes[2U * k + i] != PROBE_NO_WORD) {
                    (void)VGauge_WriteWord(0x00U, writes[2U * k + i]);
                }
            }
        }
        for (i = 0U; i < words; ++i) {
            uint16_t value = 0U;
            int acknowledged = (VGauge_ReadWord(word_commands[i], &value) == VGAUGE_OK) ? 1 : 0;

            if (acknowledged == 0) {
                value = 0U;
            }
            *p++ = (uint8_t)acknowledged;
            *p++ = (uint8_t)(value & 0xFFU);
            *p++ = (uint8_t)((value >> 8) & 0xFFU);
        }
        for (i = 0U; i < blocks; ++i) {
            uint8_t data[PROBE_BLOCK_BYTES];
            uint8_t length = 0U;
            int acknowledged;

            for (b = 0U; b < PROBE_BLOCK_BYTES; ++b) {
                data[b] = 0U;
            }
            acknowledged = (VGauge_ReadBlock(block_commands[i], data, (uint8_t)PROBE_BLOCK_BYTES, &length) == VGAUGE_OK) ? 1 : 0;
            if (acknowledged == 0) {
                length = 0U;
            }
            *p++ = (uint8_t)acknowledged;
            *p++ = length;
            for (b = 0U; b < PROBE_BLOCK_BYTES; ++b) {
                *p++ = (b < (uint32_t)length) ? data[b] : (uint8_t)0U;
            }
        }
        *p++ = (uint8_t)VGauge_ChargeFetOn();
        *p++ = (uint8_t)VGauge_DischargeFetOn();
        *p++ = (uint8_t)VGauge_HasValidData();
        for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
            *p++ = (uint8_t)s_state.tripped[i];
        }
        for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
            *p++ = (uint8_t)(s_state.count[i] & 0xFFUL);
            *p++ = (uint8_t)((s_state.count[i] >> 8) & 0xFFUL);
            *p++ = (uint8_t)((s_state.count[i] >> 16) & 0xFFUL);
            *p++ = (uint8_t)((s_state.count[i] >> 24) & 0xFFUL);
        }
    }
}

/* ---------------------------------------------------------------------------- what the first gauge did not have */
#ifndef VGAUGE_PROBE_FIRST_GAUGE
PROBE_EXPORT void vgp_set_series_cells(uint32_t cells)
{
    VGauge_SetSeriesCells(cells);
}

PROBE_EXPORT void vgp_set_bus_voltage(float volts)
{
    VGauge_SetBusVoltage(volts);
}

PROBE_EXPORT void vgp_inject_permanent_fail(uint32_t pf_status_bits)
{
    VGauge_InjectPermanentFail(pf_status_bits);
}

PROBE_EXPORT uint32_t vgp_operation_status(void)
{
    return VGauge_OperationStatus();
}

PROBE_EXPORT int vgp_is_shut_down(void)
{
    return VGauge_IsShutDown();
}
#endif
