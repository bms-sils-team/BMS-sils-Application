#ifndef BMS_PROTECTION_H
#define BMS_PROTECTION_H

#include <stdint.h>

/*
 * Unified BMS protection module.
 *
 * One call represents one fixed-rate BMS execution tick. The caller owns all
 * state so a SIL test can reset and inspect it deterministically.
 *
 * Current sign convention:
 *   positive pack current = charge
 *   negative pack current = discharge
 *
 * Current thresholds use the same convention:
 *   OCC: positive, Trip when current >= trip, recover when <= recovery
 *   OCD: trip < recovery <= 0, Trip when current <= trip, recover when
 *        current >= recovery (for example trip = -40 A, recovery = -5 A)
 */

#define BMS_PROTECTION_CHANNEL_COUNT 4U

#define BMS_FAULT_COV        (1UL << 0)
#define BMS_FAULT_CUV        (1UL << 1)
#define BMS_FAULT_OCC        (1UL << 2)
#define BMS_FAULT_OCD        (1UL << 3)
#define BMS_FAULT_INVALID    (1UL << 31)

typedef enum {
    BMS_CHANNEL_COV = 0,
    BMS_CHANNEL_CUV = 1,
    BMS_CHANNEL_OCC = 2,
    BMS_CHANNEL_OCD = 3
} BmsProtectionChannel;

typedef struct {
    float trip_threshold;
    float recovery_threshold;
    uint32_t trip_delay_ticks;
    uint32_t recovery_delay_ticks;
} BmsProtectionChannelConfig;

typedef struct {
    BmsProtectionChannelConfig cov;
    BmsProtectionChannelConfig cuv;
    BmsProtectionChannelConfig occ;
    BmsProtectionChannelConfig ocd;
} BmsProtectionConfig;

typedef struct {
    float max_group_voltage_v;
    float min_group_voltage_v;
    float pack_current_a;
} BmsProtectionInputs;

typedef struct {
    uint32_t count;
    int32_t tripped;
} BmsProtectionChannelState;

typedef struct {
    BmsProtectionChannelState cov;
    BmsProtectionChannelState cuv;
    BmsProtectionChannelState occ;
    BmsProtectionChannelState ocd;
} BmsProtectionState;

typedef struct {
    int32_t cov_trip;
    int32_t cuv_trip;
    int32_t occ_trip;
    int32_t ocd_trip;
    int32_t charge_enable;
    int32_t discharge_enable;
    uint32_t fault_mask;
} BmsProtectionOutputs;

void bms_protection_reset(BmsProtectionState *state);

/*
 * Runs COV, CUV, OCC, and OCD every tick.
 *
 * Charge is permitted only when COV and OCC are clear.
 * Discharge is permitted only when CUV and OCD are clear.
 * Invalid input/configuration returns -1 and requests both FETs off.
 */
int bms_protection_step(const BmsProtectionInputs *inputs,
                        const BmsProtectionConfig *config,
                        const BmsProtectionState *state_in,
                        BmsProtectionState *state_out,
                        BmsProtectionOutputs *outputs);

/*
 * Flat, fixed-size interface for the Simulink C Caller block.
 *
 * thresholds order:
 *   [COV trip, COV recovery, CUV trip, CUV recovery,
 *    OCC trip, OCC recovery, OCD trip (< 0), OCD recovery (<= 0)]
 * delays order:
 *   [COV trip, COV recovery, CUV trip, CUV recovery,
 *    OCC trip, OCC recovery, OCD trip, OCD recovery]
 * count/tripped order:
 *   [COV, CUV, OCC, OCD]
 */
int bms_protection_caller_step(float max_group_voltage_v,
                               float min_group_voltage_v,
                               float pack_current_a,
                               const float thresholds[8],
                               const uint32_t delays[8],
                               const uint32_t count_in[4],
                               const int32_t tripped_in[4],
                               uint32_t count_out[4],
                               int32_t tripped_out[4],
                               int32_t *charge_enable_out,
                               int32_t *discharge_enable_out,
                               uint32_t *fault_mask_out);

#endif
