# Evidence snapshot of 2026-11-06

A frozen copy of the outputs that show what the BMS SILS platform had verified by 2026-11-06, made
just before the lead commits the model-v2 round on top of commit 1a1b35d. `runs/` and
`reports/*.html` are git-ignored, so a fresh clone holds none of these results; this folder carries
them into git. No code reads this folder, and nothing in it is edited after the commit (see
`../README.md`).

## How to read it

- Every file except those listed under "Written for this snapshot" is a byte-for-byte copy; each copy
  was compared with its source by SHA-256 when it was made. `SOURCES.tsv` gives, for every file, its
  kind (`copy`, `extract`, `render`, `written`), source path, size in bytes, source file time and
  SHA-256.
- File times are local times of the project laptop (UTC+9); times ending in `Z` are UTC.
- Paths inside the copied files point to where they were produced (`C:/Work/BMS_SILS/bms_sils/runs/...`,
  scratch folders under `C:/Users/hyuns/AppData/Local/Temp/...`); this README gives the place of each
  file in the snapshot.
- Some copied records are written in Korean, as produced (see section 6). MATLAB messages are in the
  Korean locale; in some logs they show as unreadable code-page bytes.
- No raw public measurement data is here: those files stay outside the repository and
  `tools/get_data.py` fetches them. The identification outputs contain values derived from the public
  data sets (metrics, fitted tables, overlay plots of measured voltage), and the `job.json` files of
  the consistency and ECM / Simscape checks (section 3) hold their pack-current request, which
  includes 300 s taken from the WLTP drive-cycle setting file of Zenodo 10637534 (path in
  `model_checks/logs/`). The data sets are CC BY 4.0; their full citations are in
  `identification/ident_m50t_cellD/README.md`.
- Software of the closed-loop, model-check and capability-check runs: "26.1.0.3346908 (R2026a)
  Update 5" (`env` in all 59 `result.json` files of completed runs, the S6 check of section 2.1
  included; the 8 that record an engine error have no `env`).

## Layout

| folder | files | content |
|---|---|---|
| `identification/` | 146 | M50T cell identification study S0..S6 on public data, its earlier states, the cell-to-cell spread, the plant files |
| `closed_loop/` | 146 | the final closed-loop suite (14 runs), the coverage union, the demo report; the S6 closed-loop check (11 runs) |
| `model_checks/` | 27 | closed-loop plant vs the identified model, ECM vs Simscape, heterogeneous parallel group |
| `capability_check/` | 250 | what the app can do today: 33 capabilities, 26 gaps, the 42 run folders behind them |
| `data_tool/` | 5 | verification of the data download tool `tools/get_data.py` |
| `reviews/` | 19 | review, integration and fix records of the round |
| `tests/` | 15 | the lead's final test pass of 2026-11-06: summary, script and the logs of its 10 MATLAB tests, the final pytest and data-check logs |

The 603 copied files hold 25,442,977 bytes (rows of kind `copy` in `SOURCES.tsv`). The largest are
`closed_loop/report_demo.html` (6,839,480 B), `identification/ident_m50t_cellD/study.json`
(1,552,069 B), `capability_check/_capcheck_k2/A_bad/suite_result.json` (636,371 B),
`capability_check/_capcheck_k2/A_shipped/suite_result.json` (631,080 B) and
`identification/ident_m50t_cellD/validity_maps.json` (517,913 B); no file reaches 10 MB.

## 1. identification/

### 1.1 `ident_m50t_cellD/`: the model-v2 identification study (current state)

- **Shows.** The LG M50T equivalent-circuit model identified on Imperial Expt 5 cell D (RPT0) in seven
  stages S0..S6, judged only on 27 hold-out records never used for fitting, with the criteria RMSE
  <= 20 mV, max |error| <= 50 mV and |capacity error| <= 3 % where applicable (`study.json`, key
  `criteria`); the strict per-SOC-bin validity maps and the shipped-stage decision.
- **Produced by.** `bms_engine.ident.run_m50t_study` in the regeneration of 2026-11-03 (`study.json`
  `created_utc` 2026-11-03T06:18:42Z; `logs/canonical_regeneration_2026-11-03.log`: start 15:14:53,
  "done in 236.1 s", `EXIT=0`). That regeneration changed metadata only, no number (entry 30 of
  `per_finding` in `reviews/f_fixer/f_fixer_result.json`).
- **Checked by.** `logs/test_ident_m50t_real_final_2026-11-03.log`: "M50T real-data identification test
  PASS (7 stages x 27 hold-outs, shipped S5, 25 spread cells; committed plant reproduced byte for
  byte; 329 s)"; `logs/test_ident_synthetic_2026-11-03.log`: "identification self-test PASS". The lead's
  final MATLAB test pass of 2026-11-06 ran both tests again, exit code 0 (`tests/summary.txt`):
  `tests/test_ident_m50t_real.log` "M50T real-data identification test PASS (7 stages x 27
  hold-outs, shipped S5, 25 spread cells; committed plant reproduced byte for byte; 317 s)",
  `tests/test_ident_synthetic.log` "identification self-test PASS".
- **Key numbers.** Core RMSE / max |error| on the primary hold-out H1 (`study.csv`): S0 347.03 / 603.70 mV,
  S1 37.05 / 55.20, S2 33.99 / 51.49, S3 14.37 / 30.71 (pass), S4 31.29 / 82.65, S5 19.18 / 47.11 (pass),
  S6 15.66 / 52.03 (fails on max). Hold-outs passed per stage (`study_holdouts.csv`, column `pass`):
  S3 14, S6 6, S4 5, S5 5, S2 2, S0 and S1 none. Validity maps (`shipped_stage.json`): S0..S4 validate
  no SOC bin, S5 validates SOC [0.3, 0.4) at -1.4979..+0.5088 C, S6 [0.2, 0.3) at -1.4973..+0.5094 C.
  Shipped stage S5: "S5 has the largest validated coverage, 0.200670 (1 validated bin); next S6
  0.200669 (1 validated bin), 9.5e-07 lower" (`basis`). Rule-4 sensitivity (`rule4_sensitivity`): with
  Oxford cell 0036 counted, the recorded decision (`oxford_cell_type.json`, created
  2026-11-02T00:32:59Z), S5 ships; with no Oxford cell counted S6 would ship with 3 validated bins
  (coverage 0.5405); with all three counted no stage validates a bin.
- **Files.** `README.md` (written by the study: data citations, hold-out list, all tables), `study.json`
  (all metrics), `study.csv`, `study_holdouts.csv`, `study_regions.csv`, `study_bins.csv`,
  `validity_maps.json`, `shipped_stage.json`, `oxford_cell_type.json`, `provenance.json` (study inputs
  and their SHA-256), `checks.json`, `m50t_s0..s6.json` (the study's stage files), `envelope_s0..s6.json`
  (legacy union boxes, still read by the report), `study_overlay.png` and `study_overlay_2..27.png`
  (measured and simulated voltage per hold-out), `logs/` (14 console logs, file times 2026-11-02 and
  2026-11-03).
- **Regenerate.** Needs MATLAB R2026a and the public data (`py -3.12 tools\get_data.py --set ident`):
  `& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); bms_engine.ident.run_m50t_study()"`
  writes `runs/ident_m50t_cellD/` and `engine/plant/`. The same call with
  `run('engine/tests/test_ident_m50t_real.m')` regenerates into a temporary folder and compares the
  plant files byte for byte without writing either place.

### 1.2 Earlier states: BEFORE and AFTER of the method corrections

| folder (under `ident_m50t_cellD/`) | state | generated (its `README.md`) | S3 on H1, core RMSE / max |
|---|---|---|---|
| `before_2026-11-02/` | first real-data study, S0..S4 on H1..H3 (state of commit f298a17) | 2026-11-01T16:06:07Z | 17.87 / 31.77 mV (`study_holdouts.csv`) |
| `method_corrections/no_rc_corrections/` | sensitivity run: corrections (c), (d), (e) only | 2026-11-01T17:02:39Z | 17.87 / 31.77 mV (`study_holdouts.csv`) |
| `method_corrections/saturation_only/` | sensitivity run: also correction (a), the R1 saturation factor | 2026-11-01T17:03:32Z | 16.89 / 30.61 mV (`study_holdouts.csv`) |
| `before_v2_2026-11-02/` | v1 after corrections (a)-(g), S0..S4 on H1..H12 (state of commit e1db124) | 2026-11-02T00:10:56Z | 16.17 / 32.64 mV (`README.md`) |

The current study gives 14.37 / 30.71 mV (`study.csv`). The corrections (a)-(g) and the commits are
described in `docs/identification_m50t.md` and in section 3 of `docs/plant_model_accuracy.md`; the
console log of the two sensitivity runs is `logs/ident_m50t_variants.log`. These are recorded states:
to reproduce one, check out the named commit and run that commit's study.

### 1.3 `ident_m50t_spread/`: cell-to-cell spread

- **Shows.** The parameter spread of 25 beginning-of-life Imperial cells (8 of Expt 5, 9 of Expt 1,
  8 of Expt 4; `spread.json`, key `summary`), which the closed-loop generator uses for per-cell
  deviations.
- **Produced by.** `bms_engine.ident.run_m50t_spread` in the regeneration of 2026-11-02 (`spread.json`
  `created_utc` 2026-11-02T08:13:51Z; `../ident_m50t_cellD/logs/canonical_regeneration_2026-11-02.log`:
  "A7 SPREAD done in 99.4 s"). `spread_v2.log` is the console log of the first v2 spread run;
  `spread_hist.png` plots the spread.
- **Key numbers.** All 25 cells: capacity mean 4.8588 Ah, R0 at 50 % SOC mean 26.27 mOhm
  (`spread.json`, group "all"); relative standard deviations `capacity_pct_std` 0.387, `r0_pct_std`
  1.582, `rc_pct_std` 2.356, `tau_pct_std` 2.076 (`../engine_plant/m50t_spread.json`).
- **Regenerate.** The call of section 1.1 with `bms_engine.ident.run_m50t_spread()`; it writes
  `runs/ident_m50t_spread/` and `engine/plant/m50t_spread.json`.

### 1.4 `engine_plant/`: the plant files the closed loop runs on

- Copies of the 8 files of `engine/plant/` at this snapshot: `m50t_s1..s6.json` (stage tables,
  validity, citations in `source`), `shipped_stage.json`, `m50t_spread.json`. Their SHA-256 values are
  in `MANIFEST.sha256` and were printed by the 2026-11-03 regeneration
  (`../ident_m50t_cellD/logs/canonical_regeneration_2026-11-03.log`): S3 fadfb07a..., S5 2c56cb6a...,
  S6 1742a87a..., `shipped_stage.json` 6b2e18bb..., `m50t_spread.json` b6e4d1d4.... The closed-loop
  runs of section 2 record S5 2c56cb6a... (11 runs) and S3 fadfb07a... (3 runs) as `cell_file_sha256`
  in `result.json`; the parallel-group check of section 3.3 records S6 1742a87a....
- `shipped_stage.json` is identical to `../ident_m50t_cellD/shipped_stage.json`; the stage files differ
  from the study's `m50t_s*.json` (they are the plant contract written from them).
- Regenerated by section 1.1 (stage files, `shipped_stage.json`) and 1.3 (`m50t_spread.json`); the
  2026-11-03 test log above reports all 8 files "IDENTICAL" to a fresh regeneration.

## 2. closed_loop/: the final closed-loop suite

- **Shows.** The v2 example DUT (`dut/examples/protection_v2/bms_protection_v2.c`, SHA-256 538a1bf7...,
  entry `bms_dut_step_v2`) against `REQSET-M50T-3S4P-V0` (SHA-256 0b3d835f...) on the Simscape 3S4P pack
  of M50T cells: 14 scenarios, 11 generated on the shipped stage S5 plus the examples 301, 302 and
  303, which pin S3. Result **8 PASS, 6 INCONCLUSIVE, 0 FAIL** (`SUITE-B-20261103-164352/suite_result.json`,
  `counts`; `created_utc` 2026-11-03T07:43:52Z).
- **Produced by.** The suite-b command of step 9a of the root `README.md` (the 11 scenarios of
  `scenarios/generated_b/REQSET-M50T-3S4P-V0` and the three examples, `--adapter engine`), run by the
  fixer on 2026-11-03 (`reviews/f_fixer/PROGRESS.md`, entries 16:43 and 16:52;
  `SUITE-B-20261103-164352/suite_b_console.log`: "start 16:43:52", "EXIT=0 16:52:04").
- **Per run** (`suite_result.json` and each `RUN-*/run_record.json`; tick = 0.1 s):

| run | scenario | stage | verdict | key values |
|---|---|---|---|---|
| RUN-20261103-0001 | SCN-CL-COV-CHARGE-01 | S5 | PASS | COV trip tick 49 |
| RUN-20261103-0002 | SCN-CL-COV-NSNP-SPREAD-01 | S5 | PASS | COV trip tick 49, per-cell deviations |
| RUN-20261103-0003 | SCN-CL-COV-SAFE-01 | S5 | INCONCLUSIVE, PLANT_OUT_OF_VALIDITY | bound "max_group_voltage_v <= 4.25 V" not judged outside the map; plant 4.2131 V |
| RUN-20261103-0004 | SCN-CL-CUV-DISCHARGE-01 | S5 | PASS | CUV trip tick 49 |
| RUN-20261103-0005 | SCN-CL-CUV-SAFE-01 | S5 | INCONCLUSIVE, PLANT_OUT_OF_VALIDITY | bound "min_group_voltage_v >= 2.0 V" not judged; plant 2.4286 V |
| RUN-20261103-0006 | SCN-CL-OCC-STEP-01 | S5 | PASS | OCC trip tick 19 |
| RUN-20261103-0007 | SCN-CL-OCC-VALIDITY-DEMO-01 | S5 | INCONCLUSIVE by design, PLANT_OUT_OF_VALIDITY | OCC trip tick 19; plant 3.855 V |
| RUN-20261103-0008 | SCN-CL-OCD-STEP-01 | S5 | PASS | OCD trip tick 19 |
| RUN-20261103-0009 | SCN-CL-OCD-VALIDITY-INSIDE-01 (positive control of the validity gate) | S5 | PASS | OCD trip tick 19; envelope `inside`, so the bound is judged: PASS, lowest group 3.4154 V >= 2.0 V |
| RUN-20261103-0010 | SCN-CL-OT-RAMP-01 | S5 | PASS | OT trip tick 109 |
| RUN-20261103-0011 | SCN-CL-UT-RAMP-01 | S5 | PASS | UT trip tick 109 |
| RUN-20261103-0012 | SCN-COV-CL-301 | S3 | INCONCLUSIVE, PLANT_UNVALIDATED | COV trip tick 49; plant 4.2187 V |
| RUN-20261103-0013 | SCN-OCD-CL-302 | S3 | INCONCLUSIVE, PLANT_UNVALIDATED | OCD trip tick 19; plant 3.5968 V |
| RUN-20261103-0014 | SCN-COV-CL-303 | S3 | INCONCLUSIVE, PLANT_UNVALIDATED | no trip, as designed for this sensor-fault scenario; plant 4.2145 V |

- **Per requirement** (`suite_result.json`, `traceability`): REQ-COV-TRIP-01 4 PASS, REQ-CUV-TRIP-01 1 PASS,
  REQ-OCC-TRIP-01 2 PASS, REQ-OCD-TRIP-01 3 PASS, REQ-OT-TRIP-01 1 PASS, REQ-UT-TRIP-01 1 PASS,
  REQ-COV-SAFE-01 4 INCONCLUSIVE, REQ-CUV-SAFE-01 1 PASS and 2 INCONCLUSIVE. Every trip requirement
  passes; the plant-dependent outcome bounds are INCONCLUSIVE wherever the plant ran outside its
  validated region (S5 validates one SOC bin, S3 none), except in the positive control.
- **Reproducibility.** The fixer compared this suite with the one of 2026-11-02: plant hashes equal the
  committed files, "signals/plant/job identical to previous suite, checks/verdicts identical, envelope
  differs only RUN-0002 approximation" (`reviews/f_fixer/PROGRESS.md`, entry 16:53). The 14 `wall_s` of
  `result.json` add up to 467.7 s; one job, RUN-20261103-0013, took 312.8 s (a fixer issue, see "Open
  points").
- **Files per run.** `job.json` (what MATLAB ran), `result.json` (engine result: model and plant hashes,
  timing, this run's coverage, environment), `run_record.json` (verdict, every check, plant envelope,
  hashes), `signals.csv` (DUT inputs and outputs per tick), `plant.csv` (true group voltages and pack
  current). Each run's `coverage/` folder (HTML pages and the binary `.cvt` database) is left out; its
  numbers are in `result.json`, key `coverage`.
- **Coverage union** (`coverage/coverage_union.json`, `created_utc` 2026-11-03T07:53:08Z, 14 runs):
  `bms_protection_v2.c` statement 70/89, decision 42/56, condition 64/98, MC/DC 8/43. Made by
  `py -3.12 -m bms_core coverage` (root README step 9b; `coverage/matlab_merge.log`). The merged HTML
  page could not be made (`html_error` in the JSON).
- **Demo report** `report_demo.html` (self-contained, opens in any browser without MATLAB): generated
  2026-11-03T07:53:36+00:00 (its footer) from this suite, its 14 runs, the kill matrix and the
  identification study; rebuilt by the fixer at 16:54 that day ("report_demo.html rebuilt (1 suite, 14
  runs): tiles 8/0/6", `reviews/f_fixer/PROGRESS.md`). A rebuild on 2026-11-06 differed only in the
  generation time (issue 10 of `reviews/f_fixer/f_fixer_result.json`). Its standards map (from
  `docs/standards_evidence_map.yaml`) still lists "interface checks (build/entry)" as evidence for
  Automotive SPICE SWE.5, a claim the capability check found untrue in Tier A (section 4: gap G6,
  matrix row "Q2 Tier A: build or interface failure reported as INCONCLUSIVE", status "failed").
  Command (root README step 10, written to the demo file name):
  `py -3.12 -m bms_core report --reqset requirements\REQSET-M50T-3S4P-V0.yaml --latest --identification runs\ident_m50t_cellD\study.json --out reports\report_demo.html`.
- **Regenerate.** Root README steps 9a, 9b and 10 (MATLAB R2026a). New runs get new ids
  (`bms_core/run_ids.py`), so the folder names will differ.

### 2.1 `s6_check_2026-11-06/`: the closed loop on stage S6

- **Shows.** The closed-loop scenarios designed on stage S6 (the stage with the one-state
  hysteresis, not shipped), run against the same v2 example DUT on the 3S4P pack with the S6 plant
  file (`summary.json`: stage S6, plant 1742a87a... in every run). The generator as it was before
  the fix of entry 32 (section 6) designed 11 scenarios (`generate_b_S6.log`, files in
  `scenarios/`); they gave 7 PASS, 3 INCONCLUSIVE and 1 FAIL. The FAIL, SCN-CL-CUV-DISCHARGE-01
  (CONDITION_NEVER_MET, TRACE_MISMATCH), is the defect of entry 32: its 2C design (-38.88 A) crosses
  the OCD trip (-26.19 A), so the OCD trip cut the current and a correct DUT failed
  (`reviews/f_fixer/PROGRESS.md`, entry 14:07). The fixed generator leaves the CUV channel out on S6
  and designs 9 scenarios (`generate_b_S6_after_fix.log`: "no CUV scenarios (REQ-CUV-TRIP-01,
  REQ-CUV-SAFE-01 not covered by the closed loop on S6)"); they are identical to the 9 non-CUV
  scenarios run here (`PROGRESS.md`, entry 14:14; a byte comparison of the two generated folders
  on 2026-11-06 confirmed it), whose results are the 7 PASS,
  2 INCONCLUSIVE (SCN-CL-COV-SAFE-01 and SCN-CL-OCC-VALIDITY-DEMO-01, PLANT_OUT_OF_VALIDITY), 0 FAIL
  cited in the root `README.md`. The positive control SCN-CL-OCD-VALIDITY-INSIDE-01 ran inside the
  S6 map (`summary.json`, `envelope`).
- **Produced by.** The fixer on 2026-11-06 (`s6cl.log`: "start 14:04:53"; `PROGRESS.md`, entries
  "starting S6 closed-loop check" and 14:07), with the engine adapter in a private MATLAB engine
  session, into a scratch folder instead of `runs/`; so there is no `suite_result.json`, and
  `summary.json` gives per scenario the verdict, reason codes, plant hash prefix, starting group
  voltages and envelope status. The fixer's runner script is not kept.
- **Files.** 11 run folders (`job.json`, `result.json`, `run_record.json`, `signals.csv`,
  `plant.csv`; no coverage folders), `summary.json`, `s6cl.log` (console), `scenarios/` (the 11
  scenario files that were run), `generate_b_S6.log`, `generate_b_S6_after_fix.log`.
- **Regenerate.** `py -3.12 -m bms_core generate-b --reqset requirements\REQSET-M50T-3S4P-V0.yaml --cell-stage S6 --out <folder>`
  writes the 9 scenarios of the fixed generator; run them with the `suite-b` command of root README
  step 9a on that folder (new run ids in `runs/`).

## 3. model_checks/: is the closed-loop plant the identified model?

All three folders were written by the lead's final MATLAB test pass of 2026-11-06 (14:27 to 16:42,
`tests/summary.txt`, every test with exit code 0), one MATLAB process per test:
`& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/<test>.m')"`.
The console logs of those runs are in `logs/` (`test_plant_rc_consistency.log`,
`test_ecm_simscape_equivalence.log`, `test_parallel_group_equivalence.log`; the same bytes as in
`tests/`). The large `plant.csv` and `signals.csv` of these runs are left out. Earlier runs of the
same tests by the fixer, whose files these runs overwrote with the same numbers, are in
`reviews/f_fixer/mtests_2026-11-06/` (passing runs of the consistency and ECM / Simscape tests) and
`reviews/f_fixer/mtests_2026-11-03/` (the passing parallel-group run; the consistency run of
2026-11-03 16:54, whose log ends after the comparison without the PASS line, and whose
`summary.txt` holds only its start line).

### 3.1 `plant_rc_consistency/`

- **Shows.** The Simscape 3S4P pack with 12 identical cells of the shipped stage S5 reproduces the
  identified model: logged group voltages against an `ecm_simulate` replay of the logged current.
- **Made.** `result.json` `env.captured_utc` 2026-11-06T05:37:40Z; log: "PASS: closed loop matches the
  identified S5 model (max 0.0004 mV, RMSE 0.0002 mV)".
- **Key numbers** (`consistency.json`): plant file 2c56cb6a..., 13202 samples over 660 s ending with
  300 s of WLTP, RMSE 0.00021 mV, max 0.00044 mV against a tolerance of 3 mV, while the RC part of the
  voltage reaches 43.95 mV. `consistency_overlay.png` is byte-identical to
  `docs/figures/accuracy/acc_pack_consistency_overlay.png` (SHA-256 affe4605..., checked on 2026-11-06).
- **Note.** The test reads the WLTP profile from the public data (path in its log).

### 3.2 `ecm_simscape_equivalence/`

- **Shows.** `ecm_simulate` (the identification code) and the Simscape pack agree with one or two RC
  pairs, with and without the one-state hysteresis and with RC / tau deviations (synthetic plant
  files, 3S4P, 1080 s), and a nonzero instantaneous hysteresis with Np > 1 is refused.
- **Made.** Case results `env.captured_utc` 2026-11-06T07:38:07Z (rc1) to 07:39:13Z (rc2_hyst_dev); log:
  "PASS: ecm_simulate matches the Simscape plant in 5 cases (worst max 0.0015 mV, tolerance 1.0 mV)".
- **Key numbers** (`equivalence.json`, tolerance 1 mV): max |error| rc1 0.00102 mV, rc2 0.00078,
  rc1_hyst 0.00102, rc2_hyst 0.00080, rc2_hyst_dev 0.00147; the second RC pair contributes up to
  42.00 mV (61.72 mV with deviations), the hysteresis up to 23.68 mV, the deviations up to 31.99 mV;
  `instantaneous_rejected`: `bms_engine:runJob:instantaneousHysteresis`.
- **Note.** In this pass the first case's job took 7190.6 s (`job_wall_s` of rc1) against 592.3 s in
  the fixer's run earlier that day (`reviews/f_fixer/mtests_2026-11-06/test_ecm_simscape_equivalence.log`);
  the values printed for every case are the same in both logs. The cause was not investigated.
- **Files.** `equivalence.json`, and `job.json` / `result.json` of each case (`rc1`, `rc2`, `rc1_hyst`,
  `rc2_hyst`, `rc2_hyst_dev`, `instantaneous_rejected`).

### 3.3 `parallel_group_equivalence/`

- **Shows.** A heterogeneous parallel group (S6 plant file, 3S4P; per-cell initial SOC 0.12..0.62,
  initial hysteresis state -1..+1, all five deviation types with capacity -5..+5 %) against an
  independent group solver that reads its tables from the plant JSON itself; also the refusal of
  instantaneous hysteresis and the warning when an initial hysteresis state is given for S5, which
  has no hysteresis.
- **Made.** `hetero_s6/result.json` `env.captured_utc` 2026-11-06T07:40:14Z; log: "PASS: heterogeneous
  3S4P S6 group matches the independent group solver (max 0.0003 mV, RMSE 0.0001 mV, tolerance 1.0 mV;
  ...; 95 s)".
- **Key numbers** (`summary.json`): plant file 1742a87a..., 12004 samples over 600 s, max 0.00032 mV,
  RMSE 0.00007 mV (tolerance 1 mV). For comparison, an equal current split would be off by 67.92 mV,
  a model without the hysteresis by 20.71 mV, a model without one deviation type by 1.33..2.70 mV
  (capacity 1.68, OCV 1.33, R0 2.70, RC 2.16, tau 1.45); circulating current at rest up to 10.01 A;
  10 ms against 2 ms reference step 0.0012 mV.
- **Files.** `summary.json`, and `job.json` / `result.json` of `hetero_s6`, `hysteresis_state_ignored`
  and `instantaneous_rejected`.

## 4. capability_check/: what the app can do today

- **Shows.** For three questions, (Q1) an M50T pack with the Ns x Np the user sets, (Q2) team firmware
  (host-BMS C sources) attached, built, run and judged, (Q3) fault injection: 33 capability rows with
  status, evidence and limits, 26 gaps to build with priority and effort, and the 25 runs and
  cross-checks behind them. Read `capability_matrix.md`.
- **Made.** Two checks, K1 (pack topology and fault injection) and K2 (team firmware path), on
  2026-11-03, merged and "checked against the run records on 2026-11-03" (`capcheck_result.json`, key
  `summary`; file time 16:32).
- **Key numbers** (`capcheck_result.json`, `summary`): statuses of the 33 rows: 6 "works (verified
  now)", 11 "works with limits", 3 "possible via CLI/files only", 10 "not implemented", 3 "failed".
  Gaps G1..G11 are P0 (G11 after a team decision), G12..G20 P1, G21..G26 P2; the P0 items "add up to
  about 7-10 days". Verified examples: the shipped Tier A DLL and a renamed correct team copy
  (byte-identical DLL) give 167 PASS / 0 FAIL / 7 INCONCLUSIVE each on 174 scenarios; a team copy that
  trips COV one tick early gives 144 / 23 / 7, exactly the 23 FAILs an independent model predicted;
  closed-loop sensor faults change the DUT input only inside the requested window; topologies 1S1P,
  2S3P, 2S4P, 4S2P, 4S4P and 16S8P were built and run (16S8P: 395 s for 4 s simulated). Failed today:
  build or interface failures in Tier A are not reported as INCONCLUSIVE, the UI's interface check is
  a text search, and a failed rebuild leaves a stale DLL or an empty cached harness.
- **Files.** `capability_matrix.md`: Markdown rendering of `capcheck_result.json`, key `summary`, with
  the complete texts (made for this snapshot; it explains its three escapes). `capcheck_summary.txt`:
  the earlier plain-text rendering, which cuts the summary after 4000 characters and some fields after
  600 and has no run list. `capcheck_result.json`: keys `k1`, `k2` (the two checks) and `summary`.
  `_capcheck_k1/`: 23 runs (`job.json`, `result.json`, `run_record.json`, and `signals.csv` / `plant.csv`
  except for the two runs that stopped with a MATLAB reshape error, `K1-T-2S3P-DEVSHAPE` and
  `K1-T-4S2P-SOCLIST`).
  `_capcheck_k2/`: 19 folders, `A_*` Tier A suites (`suite_result.jsonl`, and `suite_result.json` for
  `A_shipped`, `A_bad` and `A_static_state_alone`), `A_run_*` single Tier A runs, `B_*` Tier B runs (run
  files and `matlab_batch.log`); no coverage folders. `work_files/`: the files of the two checks' scratch
  folders that the matrix cites or that show how the runs were made: K1 UI and mapping checks
  (`ui_check.json`, `ui_fault_persist.json`, `check_mapping.json`, `compare_dev.json`), run plans,
  summaries and console logs, the 22 scenario copies (the 23rd run, `K1-T-16S8P-CACHED`, reran the
  scenario of `K1-T-16S8P` with the harness built by that run; `plan4.json`, and `harness_built` in
  the two `result.json` files) and the Tier A SENS + FS suite
  (`tierA/suite_np4/`); K2 console logs and hash lists (`logs/`), team descriptors (`desc/`), the 4S4P
  scenario copy (`scn/`).
- **Left out.** The full `suite_result.json` of `A_ok`, `A_mv_int`, `A_sigmismatch`,
  `A_stale_after_failed_build` and `A_static_state` (0.49 to 0.63 MB each, for size): their
  `suite_result.jsonl` (verdict and reason codes per scenario) and console logs
  (`work_files/k2/logs/<name>.log`, with the DLL hash) are here. Also left out: the K1 / K2 scripts, the
  team-firmware variant sources and DLLs, K2's copies of repository files, a binary 25,557-byte harness
  model, and K1's `analysis.json`, which is derived from the run folders that are here.
- **Regenerate.** A one-off assessment. The commands are in `capability_matrix.md`, section "Runs and
  cross-checks"; they need the K1 / K2 work folders (scripts, firmware variants), which were scratch
  files and are not in the repository.

## 5. data_tool/: verification of `tools/get_data.py`

Author, verifier and fixer results of 2026-11-03 and the workflow journal; see `data_tool/README.md`.
In short: the verifier found 6 problems (2 medium, 4 low; `getdata_G2_result.json`), the fixer
reproduced and fixed all 6 with "18 new tests, 2 updated" and reports "97 passed and 2 skipped" for the
three data-tool test files and "338 passed, 2 skipped" for the full suite
(`getdata_G3_fixer_result.json`).

## 6. reviews/: what was found in this round and how it was resolved

| when (file time) | record | who | verdict | findings |
|---|---|---|---|---|
| 2026-11-02 11:15 | `wfC_review.txt` (a type marker line, then a JSON list of 3 results) | reviewer 1: does the closed loop simulate the identified model | OK | 4 low |
| | | reviewer 2: identification claims, maps, shipped stage | OK | 1 medium (the shipped stage depends on counting Oxford cell 0036), 1 low |
| | | reviewer 3: documents, citations, report (in Korean) | OK_WITH_FIXES | 1 high, 9 medium, 7 low; 12 marked fixed by the reviewer |
| 2026-11-02 11:15 | `wfC_integration.txt` | integration check of the combined edits | PROBLEMS, because 5 of 8 MATLAB tests had not finished when it returned | 3 medium, 4 low; "pytest 247 passed", re-judge of 13 runs "0 changed" |
| 2026-11-02 17:34-18:39 | `wfE_A_result.json` .. `wfE_D_result.json` (summaries of A, C, D in Korean) | build round: A engine (deterministic plant regeneration, MATLAB tests), B core Python (per-requirement traceability, validity gate, positive control), C documents, D suite rerun | | A: "97,258 numeric values, 0 different" (key `key_numbers`) before and after the regeneration; B: "319 passed, 3 skipped"; D: suite `SUITE-B-20261102-182412` 8 PASS, 6 INCONCLUSIVE, 0 FAIL (since moved to `runs/_obsolete_prefix2_2026-11-02/`, not in this snapshot) |
| 2026-11-03 14:51 | `review_R1R2.json` (in Korean; identical to lines 4 and 5 of `f_fixer/wf_83e7f215-10b_journal.jsonl`) | R2: documents, provenance, report | OK_WITH_FIXES | 19: 2 medium, 17 low; 6 fixed by R2 itself |
| | | R1: code and correctness | PROBLEMS | 12: 1 high, 1 medium, 10 low |
| 2026-11-03 to 2026-11-06 14:25 | `f_fixer/` (result in Korean) | final fixer, label "F fixer": four runs (lines 6-9 of the journal copy), the third started 2026-11-03 16:29, the fourth 2026-11-06 13:46 (`PROGRESS.md`) | | 32 entries, all confirmed, 30 fixed, 2 not fixed; 12 issues |
| 2026-11-06 14:00 | `accuracy_docs/accdoc_result.json` (fix part in Korean) | writers and checker of the two accuracy documents | check OK_WITH_FIXES | 22: 7 medium, 15 low; 5 open points |

`f_fixer/` holds the fixer's result (`f_fixer_result.json`, the `result` object of line 10 of the
journal copy `wf_83e7f215-10b_journal.jsonl`, agent ad172e443659ca24b, written out with indentation),
its progress log `PROGRESS.md`, its final pytest log (`pytest_final_2026-11-06.log`: "366 passed, 2
skipped") and its MATLAB test logs. Its 32 `per_finding` entries cover R1's 12 findings, the 13 R2
findings R2 did not fix itself, the known items K1..K6 and one new defect. In short (English
paraphrase; the record has the full text, evidence and tests):

| # | finding | fixed |
|---|---|---|
| 1 | R1 high: with `--latest`, the report skipped a run when only its scenario id and hash matched a suite entry, so a later FAIL of that scenario on another DUT vanished from the tiles and the traceability | yes: suites record run ids; tests in `test_traceability.py` |
| 2, 26 | R1 medium = K1: the closed-loop generator ignored the hysteresis model (`generate-b --cell-stage S6` stopped with a ValueError, no initial hysteresis state, not shown in the UI) | yes |
| 3 | R1: the parallel-group test shared the plant's table loader, and a 1 % capacity deviation stayed under its 1 mV tolerance | yes: tables read from the plant JSON with a loader assertion, capacity -5..+5 %, each deviation type asserted above the tolerance |
| 4 | R1: run ids were the number of the day's run folders + 1, so ids were reused | yes: `bms_core/run_ids.py` |
| 5 | R1: the snapshot test skipped on a generator-version mismatch | yes: it fails with a regeneration message |
| 6 | R1: the README did not say that the positive control is no evidence of margin at the voltage limit | yes |
| 7 | R1: hand-made or external result files could hide or downgrade a FAIL in the traceability | yes, with tests |
| 8 | R1: the suite-b console did not show the engine warnings | yes |
| 9 | R1: with Oxford members missing, the loader's default unpacked the archive into the data folder | yes: read with `Extract = false`, pointer to `tools/get_data.py` |
| 10 | R1: the plant identity listed a reference data set as a hold-out source | yes; code version and MATLAB release deliberately not recorded (the commit identifies them) |
| 11 | R1: `report --latest` sorted suite folder names as text | yes: by `created_utc` |
| 12 | R1: the gate's equal current split is an approximation when the cells of a group differ | yes: a run whose parallel cells start at different SOC or OCV is never shown inside; other deviations keep the status with an "approximate (unequal cells)" note |
| 13 | R2 medium: the report did not label the positive control | yes: labelled, limitations line, report rebuilt |
| 14 | R2 medium: the notes of examples 301 and 302 gave the wrong reason code and old voltages | yes: notes rewritten, suite rerun |
| 15, 29 | R2 = K4: the 303 notes cited a moved run | yes: values tied to the S3 plant file; suite rerun |
| 16, 27 | R2 = K2: report section 1b citations differed from the engine strings | yes |
| 17, 30 | R2 = K5: the shipped-stage basis "0.2007 (1 bins)" read like a tie | yes: more decimals and the runner-up; regeneration with metadata changes only |
| 18 | R2: section 1c listed the spread file as a stage | yes |
| 19 | R2: the limitations sentence gave one reason code for runs with two different reasons | yes |
| 20 | R2: the S0 source named a capacity in Ah that the specification PDF does not state | yes: "18.2 Wh at 3.63 V (5.0 Ah nominal)" |
| 21 | R2: wording "every file we use" in a README section owned by the lead | **no**: lead-owned, wording proposed; the lead applied it to the root `README.md` on 2026-11-06 |
| 22 | R2: for a new branch the GitHub Desktop button is "Publish branch", in a README section owned by the lead | **no**: lead-owned, wording proposed; the lead applied it to the root `README.md` on 2026-11-06 |
| 23, 24, 31 | R2 = K6: logs only in a scratch folder; logs of a moved suite left in `runs/` | yes: copied to `runs/ident_m50t_cellD/logs/` (here `identification/ident_m50t_cellD/logs/`), moved respectively |
| 25, 28 | R2 = K3: a generator docstring still mentioned `created_utc` | yes |
| 32 | new: the S6 CUV closed-loop design drew 2C (-38.88 A), beyond the OCD trip (-26.19 A), so a correct DUT got a FAIL | yes: designs stay below the current trip of their direction; S6 gets 9 scenarios, run in a scratch folder (copied here, section 2.1): 7 PASS, 2 INCONCLUSIVE, 0 FAIL |

## Open points recorded in this snapshot

1. **Capability gaps G1..G26** with priorities and efforts: `capability_check/capability_matrix.md`.
2. **Fixer issues** (`reviews/f_fixer/f_fixer_result.json`, `issues`, 12 entries, in Korean), among
   them: another session edited `docs/plant_model_accuracy.md` and five accuracy figures during the
   fix (the fixer's six small edits sit on top of that version); the generator changed but its
   version stays 0.3.2,
   and raising it needs a snapshot regeneration and a full suite rerun (lead's decision); if S6 were
   ever shipped, the Tier B suite would not cover the two CUV requirements (Tier A still does); the
   302 job of the suite took 312.8 s against 9.9 s before, with byte-identical logs, cause not
   investigated; the plant identity does not record the code version or the MATLAB release; the two
   lead-owned README wordings (entries 21, 22), which the lead applied to the root `README.md` on
   2026-11-06 after the fixer's last run; console logs of other obsolete suites remain at the root
   of `runs/`; a docstring in `tests/python/test_report.py` cites a run id that now lives in an
   obsolete folder; the S6 closed-loop check existed only in a scratch folder (now copied here,
   section 2.1).
3. **Accuracy documents** (`reviews/accuracy_docs/accdoc_result.json`, `fix.open_points`, file time
   2026-11-06 14:00), with what the curator checked on 2026-11-06:
   1. Old numbers in the root README and in `docs/identification_m50t.md`. A search found no "70.99"
      in `README.md` (its "e0a81648" names the obsolete suite of 2026-11-02) and none of the quoted
      phrases ("fails S6 by 31.52 mV", "No temperature axis", "as both outcome scenarios of the
      2026-11-02 S5 suite are") in `docs/identification_m50t.md`.
   2. The consistency overlay had not been redrawn. The reruns of 2026-11-06 redrew it, and the copy in
      section 3.1 is byte-identical to the documents' figure.
   3. The checker's findings after the 16th were not seen by the fixer: entries 17-21 of
      `check.findings` (all low) remain open.
   4. The status date of both documents is 2026-11-03 (still so on 2026-11-06).
   5. Which Mendeley module folders hold only M50T cells is to be confirmed, and the virtual module
      has not been compared with a measured module.
4. **Slow first case** of the final equivalence run (section 3.2).

## Left out on purpose

- Raw public measurement data (never copied; `tools/get_data.py` fetches it).
- Binary coverage databases (`.cvt`) and the per-run coverage HTML (`coverage/` of every run,
  `reports/coverage/` except `coverage_union.json` and `matlab_merge.log`).
- The `plant.csv` / `signals.csv` of the model checks (up to 1.5 MB each).
- In the capability check: five full Tier A `suite_result.json` files, the scripts, the firmware
  variants and the binary harness model (section 4).
- Older or superseded outputs: `runs/_obsolete*`, the Tier A suites and the Tier B suite
  `SUITE-B-20261027-183429` of 2026-10-27, `runs/spike_s6` (2026-10-25), `runs/tier_b_smoke`,
  `runs/ident_synthetic*`, `runs/data_checks` (one plot of raw Imperial data), the empty `runs/ui`,
  the console logs at the root of `runs/`.

## Written for this snapshot

Everything else in this folder is a copy.

| file | kind | how |
|---|---|---|
| `README.md` | written | this index |
| `MANIFEST.sha256`, `SOURCES.tsv` | written | by a script over the finished folder |
| `.gitattributes` | written | `* -text`: git stores every file byte for byte, so the manifest also verifies in a clone (the repository default converts line endings) |
| `capability_check/capability_matrix.md` | render | from `capability_check/capcheck_result.json`, key `summary`; a script confirmed that every one of its 234 text fields appears unchanged once the three escapes are undone |
| `data_tool/README.md`, `tests/README.md` | written | short summaries |
| `data_tool/getdata_G3_fixer_result.json` | extract | the `result` object of the last `result` line of `data_tool/wf_40a8a66f-97c_journal.jsonl` |
| `reviews/f_fixer/f_fixer_result.json` | extract | the `result` object of the last `result` line of `reviews/f_fixer/wf_83e7f215-10b_journal.jsonl` |

## Integrity

- Check all files, from this folder: `sha256sum -c --quiet MANIFEST.sha256` (Git Bash; prints nothing
  when every file matches), or
  `py -3.12 -c "import hashlib;bad=[p for h,p in ((l[:64],l[66:].rstrip('\n')) for l in open('MANIFEST.sha256',encoding='utf-8')) if hashlib.sha256(open(p,'rb').read()).hexdigest()!=h];print(bad or 'all files match')"`
  (it reads both the text format `<hash>  <path>` of this manifest and the binary format
  `<hash> *<path>`).
- Check that the `bytes` and `sha256` columns of `SOURCES.tsv` still describe every file:
  `py -3.12 -c "import hashlib,os;r=[l.rstrip('\n').split('\t') for l in open('SOURCES.tsv',encoding='utf-8')][1:];bad=[x[0] for x in r if os.path.getsize(x[0])!=int(x[3]) or hashlib.sha256(open(x[0],'rb').read()).hexdigest()!=x[5]];print(bad or 'all SOURCES rows match')"`.
- `MANIFEST.sha256` lists every file of this folder except itself; `SOURCES.tsv` lists every file
  except itself and the manifest.
- Any change before the commit: (1) a new file gets a row in `SOURCES.tsv` (kind `copy`, source
  path, bytes, source file time, SHA-256), and the counts in "Layout" and in the sentence below it
  are updated; (2) an edited written file (this `README.md`, `tests/README.md`, ...) gets new
  `bytes` and `sha256` values in its `SOURCES.tsv` row; (3) the manifest is rebuilt from this folder
  in Git Bash with
  `find . -type f ! -name MANIFEST.sha256 -printf '%P\n' | LC_ALL=C sort | xargs -d '\n' sha256sum --text > MANIFEST.sha256`
  (without `--text`, Git Bash's `sha256sum` writes the binary format `<hash> *<path>`); (4) the three
  checks above are run.
  After the commit nothing here changes; a later state of the project gets a new snapshot folder.
