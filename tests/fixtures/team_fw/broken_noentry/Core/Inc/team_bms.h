#ifndef TEAM_BMS_H
#define TEAM_BMS_H
#include <stdint.h>
int TeamBms_ProtectionStep(float max_group_voltage_v, float min_group_voltage_v, float pack_current_a, float temperature_c,
                           const float thresholds[12], const uint32_t delays[12], const uint32_t count_in[6], const int32_t tripped_in[6],
                           uint32_t count_out[6], int32_t tripped_out[6], int32_t *charge_enable_out, int32_t *discharge_enable_out,
                           uint32_t *fault_mask_out);
#endif
