#!/bin/bash
M="/c/Program Files/MATLAB/R2026a/bin/matlab.exe"
OUT="C:/Users/hyuns/AppData/Local/Temp/claude/dc338a5a1d306070/cc986323-c597-4128-989b-39f3f76d5ebc/scratchpad/final_tests"
: > "$OUT/summary.txt"
for t in test_data_imperial test_data_crosscheck test_data_expt4 test_data_oxford test_ident_synthetic test_ident_m50t_real test_plant_rc_consistency test_ecm_simscape_equivalence test_parallel_group_equivalence smoke_tier_b; do
  s=$(date +%s); echo "$(date '+%F %T') start $t" >> "$OUT/summary.txt"
  "$M" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/$t.m')" > "$OUT/$t.log" 2>&1
  rc=$?
  echo "$(date '+%F %T') $t exit=$rc secs=$(( $(date +%s)-s ))" >> "$OUT/summary.txt"
done
echo DONE >> "$OUT/summary.txt"
