# tests: the lead's final test pass of 2026-11-06 (MATLAB, Python, data)

`run_all.sh` (Git Bash) ran the ten MATLAB engine tests one after another, one
`matlab.exe -batch` process per test, from 2026-11-06 14:27:35 to 16:42:16 local time. Every test
ended with exit code 0 (`summary.txt`). Each `<test>.log` is the console output of one test.

| test (`engine/tests/<test>.m`) | seconds (`summary.txt`) | last line of the log |
|---|---|---|
| `test_data_imperial` | 36 | "imperial data loader test PASS" |
| `test_data_crosscheck` | 20 | "test_data_crosscheck: PASS" |
| `test_data_expt4` | 39 | "test_data_expt4: ALL PASS" |
| `test_data_oxford` | 28 | "test_data_oxford PASS" |
| `test_ident_synthetic` | 91 | "identification self-test PASS" |
| `test_ident_m50t_real` | 331 | "M50T real-data identification test PASS (7 stages x 27 hold-outs, shipped S5, 25 spread cells; committed plant reproduced byte for byte; 317 s)" |
| `test_plant_rc_consistency` | 86 | "PASS: closed loop matches the identified S5 model (max 0.0004 mV, RMSE 0.0002 mV)" |
| `test_ecm_simscape_equivalence` | 7276 | "PASS: ecm_simulate matches the Simscape plant in 5 cases (worst max 0.0015 mV, tolerance 1.0 mV)" |
| `test_parallel_group_equivalence` | 110 | "PASS: heterogeneous 3S4P S6 group matches the independent group solver (max 0.0003 mV, RMSE 0.0001 mV, tolerance 1.0 mV; ...)" |
| `smoke_tier_b` | 64 | "status ok on all 121 ticks" (COV trip at tick 49) |

Quoted lines are shortened where they end with an output path.

- The three model-check tests wrote the files in `../model_checks/`; their logs are also in
  `../model_checks/logs/` (the same bytes). The long ECM / Simscape run is discussed in section 3.2
  of `../README.md`.
- The data and identification tests read the public data from the data folder named in their logs;
  no data file is copied here. `test_ident_synthetic` and `smoke_tier_b` write into
  `runs/ident_synthetic*` and `runs/tier_b_smoke`, which are not copied.
- After the MATLAB pass and after the documents and this snapshot were final, the lead ran the
  Python suite and the data check once more from the repository root (log file times 2026-11-06 17:56 and 17:56):
  - `pytest_final.log`: `py -3.12 -m pytest tests/python -q -rs`, last line "366 passed, 2 skipped in 40.46s"
    (the two skips are the network tests of `tests/python/test_get_data.py`, which run only with
    `BMS_SILS_NET_TESTS=1`).
  - `verify_data_final.log`: `py -3.12 tools/verify_data.py`, "summary: 23 present (23 hash OK), 0 missing, 0 pending, 0 errors".
  The fixer's earlier full run (`../reviews/f_fixer/pytest_final_2026-11-06.log`, file time
  2026-11-06 14:21) gave the same count.
