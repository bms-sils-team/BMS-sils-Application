# Mutation kill matrix

- created: 2026-10-27T08:21:25.202683+00:00
- requirement set: REQSET-POC-ILLUSTRATIVE (sha256 29b981b4854a)
- baseline DUT: bms_protection.dll (sha256 0646d464d277), entry caller, 118 scenarios, baseline verdicts {'PASS': 113, 'INCONCLUSIVE': 5}
- mutants: 14, killed: 14, kill rate: 100%
- survived: none

| mutant | seeded defect | killed | killers | by family | reason codes |
|---|---|---|---|---|---|
| charge_enable_wrong_channel | charge permission keys on OCD instead of OCC | yes | 40 | COMB 4, CYCLE 2, INT 2, REC 14, SENS 4, THR 6, TIM 8 | FET_MISMATCH 40, TRACE_MISMATCH 40 |
| discharge_enable_ignores_ocd | discharge permission ignores OCD | yes | 20 | COMB 2, CYCLE 1, INT 1, REC 7, SENS 2, THR 3, TIM 4 | FET_MISMATCH 20, TRACE_MISMATCH 20 |
| drop_invalid_bit | fail-safe does not set BMS_FAULT_INVALID | yes | 12 | FS 8, SENS 4 | FAILSAFE_MISMATCH 12, NOT_REACHED_BY_DESIGN 4, REQ_UNDEFINED 5 |
| high_latch_lost | high-limit latch released on a non-recovering tick | yes | 27 | COMB 3, INT 2, REC 6, SENS 4, THR 6, TIM 6 | EARLY_RECOVERY 27, TRACE_MISMATCH 27 |
| high_no_counter_reset | high-limit counter not reset on a non-qualifying tick | yes | 4 | INT 2, TIM 2 | EARLY_TRIP 2, FALSE_TRIP 2, TRACE_MISMATCH 4 |
| high_recovery_le_to_lt | inclusive boundary lost on high-limit recovery | yes | 6 | REC 4, SENS 2 | MISSED_RECOVERY 6, TRACE_MISMATCH 6 |
| high_recovery_off_by_one | high-limit recovery one tick late (M+1) | yes | 39 | COMB 3, CYCLE 2, INT 2, REC 14, SENS 4, THR 6, TIM 8 | EARLY_RECOVERY 2, LATE_RECOVERY 39, TRACE_MISMATCH 39 |
| high_trip_ge_to_gt | inclusive boundary lost on high-limit trip (COV/OCC) | yes | 6 | SENS 2, THR 2, TIM 2 | MISSED_TRIP 6, TRACE_MISMATCH 6 |
| high_trip_off_by_one | high-limit trip one tick late (N+1) | yes | 39 | COMB 3, CYCLE 2, INT 2, REC 14, SENS 4, THR 6, TIM 8 | EARLY_RECOVERY 1, FAILSAFE_BEFORE_CONDITION 2, MISSED_TRIP 39, TRACE_MISMATCH 39 |
| low_trip_le_to_lt | inclusive boundary lost on low-limit trip (CUV/OCD) | yes | 6 | SENS 2, THR 2, TIM 2 | MISSED_TRIP 6, TRACE_MISMATCH 6 |
| mask_cuv_bit_missing | fault mask never sets the CUV bit | yes | 20 | COMB 2, CYCLE 1, INT 1, REC 7, SENS 2, THR 3, TIM 4 | FAULTMASK_BIT_MISSING 20, TRACE_MISMATCH 20 |
| no_max_lt_min_check | max < min input inconsistency not rejected | yes | 1 | FS 1 | FAILSAFE_MISMATCH 1 |
| ocd_sign_flip | OCD evaluated on negated current (sign convention error) | yes | 40 | COMB 4, CYCLE 2, INT 2, REC 14, SENS 4, THR 6, TIM 8 | MISSED_TRIP 20, TRACE_MISMATCH 40 |
| wrapper_cuv_index_swap | wrapper maps CUV trip/recovery thresholds to swapped array slots | yes | 118 | COMB 4, CYCLE 4, FS 10, INT 8, REC 28, SENS 24, THR 20, TIM 20 | FAILSAFE_BEFORE_CONDITION 104, FALSE_FAILSAFE 14, NOT_REACHED_BY_DESIGN 6, REQ_UNDEFINED 5, TRACE_MISMATCH 108 |
