# Identification of the LG INR21700-M50T plant on real data (2026-11-02)

This document describes how the cell parameter stages S0..S4 of the Simscape Battery plant were
identified on public Imperial College London measurements of the LG M50T, how they were checked
against twelve hold-out records (including WLTP drive cycles and charges from a second, independent
data set), how the plant validity envelope is derived from that evidence, what the numbers are,
where the method is weak and how to reproduce the run.

Every number below is copied from a generated output file:
`runs/ident_m50t_cellD/` (`study.json`, `study.csv`, `study_holdouts.csv`, `study_regions.csv`,
`checks.json`, `envelope_s3.json`, `envelope_s4.json`, `provenance.json`, `README.md`,
`m50t_s3.json`, `m50t_s4.json`), the state before the 2026-11-02 corrections in
`runs/ident_m50t_cellD/before_2026-11-02/`, the sensitivity runs in
`runs/ident_m50t_cellD/method_corrections/` (`no_rc_corrections/`, `saturation_only/`),
`runs/ident_m50t_spread/` (`spread.json`, `spread.csv`), `engine/plant/m50t_s3.json`,
`m50t_s4.json`, `m50t_spread.json`, and the test logs `runs/ident_m50t_cellD/logs/test_ident_m50t_real.log` and
`runs/ident_m50t_cellD/logs/test_ident_after.log`. Final study generated 2026-11-01T17:04:58Z (UTC), spread
2026-11-01T17:05:18Z.

Related: `docs/data_sources.md` (datasets and the data folder), `docs/references.md` (citations),
`docs/architecture.md` (where the plant and the validity gate sit), `engine/+bms_engine/+ident/*.m`
(the code).

## 1. Data and conventions

Two data sets, both CC BY 4.0. The results below are derived from them (attribution).

- **Fitting data and hold-outs H1-H4.** Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M.,
  Patel Y. (2022). Data from: "Lithium-ion battery degradation: measuring rapid loss of active
  silicon in silicon-graphite composite electrodes" [data set]. Zenodo record 7235858, doi
  10.5281/zenodo.7235858, licence CC BY 4.0. Paper: Kirkaldy N., Samieian M.A., Offer G.J.,
  Marinescu M., Patel Y., "Lithium-ion battery degradation: measuring rapid loss of active silicon
  in silicon-graphite composite electrodes", ACS Applied Energy Materials 5 (2022) 13367-13376,
  doi 10.1021/acsaem.2c02047. Used: Expt 5 (0-100 % SoC ageing range, 25 degC RPTs), cell D, RPT0
  (beginning of life) for fitting; RPT1 of the same cell (after 78 ageing cycles) as an ageing
  hold-out; the RPT0 records of all 17 BoL cells for the spread.
- **Drive-cycle and charge hold-outs H5-H12, Expt 4 spread cells.** Kirkaldy N., Samieian M.A.,
  Offer G.J., Marinescu M., Patel Y., data of "Lithium-ion battery degradation: comprehensive cycle
  ageing data and analysis for commercial 21700 cells", Zenodo record 10637534, doi
  10.5281/zenodo.10637534, licence CC BY 4.0. Paper: Journal of Power Sources 603 (2024) 234185,
  doi 10.1016/j.jpowsour.2024.234185. Used: Expt 4 (WLTP drive-cycle ageing, control), ageing set 1
  raw BioLogic files of cells B (10 degC chamber), D and E (25 degC), F (40 degC), converted by
  `tools/convert_mpr.py` and segmented by `bms_engine.data.imperial_expt4_drive`; the RPT0 0.1C
  discharges of these cells for the capacity references; the RPT0 records of all 8 Expt 4 cells for
  the spread.
- Cell: LG M50T (LG GBM50T2170).
- Files are read in place from `C:\Work\BMS_SILS\data\` by the loaders in
  `engine/+bms_engine/+data/`. Raw files are never modified.
- Conventions (repository-wide): current in A, +charge / -discharge; time in s rebased to 0 per
  record; temperature in degC; SOC = 1 at the end of a CC-CV 4.2 V charge (C/100 cut-off) followed
  by a rest, SOC = 0 at the 2.5 V cut-off of a C/10 discharge. Per-cell C-rates are relative to the
  stage capacity.

### Data used per stage (identification set, Expt 5 cell D RPT0)

| stage | data added | model | source record |
|---|---|---|---|
| S0 | datasheet only: 5.0 Ah, 2.50-4.20 V, AC impedance 25 mOhm | linear OCV + scalar R0 | none (baseline) |
| S1 | one C/10 discharge, measured C/10 capacity 4.8600 Ah | OCV(SOC) table + scalar R0 | `RPT0 - 0.1C discharge data.csv` |
| S2 | 25-pulse GITT pulse drops (first post-onset sample) | OCV(SOC) + R0(SOC) tables | `RPT0 - 25-pulse GITT 0.5C discharge data.csv`, from the rest before the first pulse to the end |
| S3 | GITT relaxation, first 10 min of each rest | OCV(SOC) + R0(SOC) + one RC pair (R1, tau1)(SOC) | same GITT25 range |
| S4 | 0.3C CC-CV charge segment, IR-corrected, hysteresis averaged | charge/discharge-averaged OCV | charge segment of `RPT0 - 5-pulse GITT 0.5C discharge data.csv` |

Notes on the identification set (`checks.json`, `README.md`):
- GITT25: 25 discharge pulses at -2.5 A (0.5C), median pulse length 288.2 s, 1 h rests; the first
  pulse starts rested at 4.1844 V; the 25th pulse is truncated to 43.9 s by the 2.5 V limit.
- S4 charge segment: 4.8271 Ah from 2.986 V (rested after the discharge to the cut-off) to the CV
  cut-off 0.0508 A at 4.2 V, segment end rested at 4.1839 V. It moves 99.32 % of the C/10 capacity,
  so it counts as a full charge (rule (e) below) and the S4 capacity is the mean of the discharge
  and charge capacities, 4.8436 Ah.

## 2. Method corrections (2026-11-02)

An independent review of the 2026-11-01 study found derivation errors. They were corrected before
any new hold-out number was computed; the corrections are not tuned to the results.

| # | finding | correction (code) |
|---|---|---|
| (a) | `fit_pulses` took R1 = relaxation amplitude / \|i\|, which assumes the RC voltage saturated during the pulse | R1 = A / (\|i\| (1 - exp(-Tp / tau1))) with the pulse duration Tp; `imperial_gitt_pulses` now returns `pulses(k).duration_s` |
| (b) | R1 and tau1 were placed at the pulse onset SOC | R1 and tau1 at the relaxation SOC = onset SOC + i Tp / 3600 / capacity; R0 stays at the onset SOC (`fit.soc_rc_bp`) |
| (c) | the capacity error of H1/H2 compared the model with the capacity it was fitted on (always 0.00 %) | each hold-out carries `capacity_ref_source` and `capacity_ref_is_fit`; when the reference is the fitting capacity, `capacity_error_pct` is NaN with `capacity_na_reason` and the capacity criterion is not counted |
| (d) | `validate_ecm` silently used all samples when no sample lay inside SOC 0.1..0.9 | NaN metrics, `window_empty = true`, no pass |
| (e) | `fit_ocv` classified the full GITT5 charge as partial (start-voltage rule) | full when charged Ah >= 0.98 x C/10 capacity |
| (f) | the generated README cited the archive name, not the Zenodo record title | README cites the record title of 7235858 and Zenodo 10637534 for the Expt 4 hold-outs |
| (g) | overlay colours differed between the voltage and error panels | one fixed colour per stage in both panels |

BEFORE and AFTER on the three original hold-outs (core SOC 0.1..0.9, RMSE / max |error| in mV;
BEFORE = `before_2026-11-02/study_holdouts.csv`; "c, d, e only" = `no_rc_corrections/`, which
reproduces BEFORE exactly for S0..S3, so corrections (c), (d), (e) change no S3 voltage; "(a)" adds
the saturation factor = `saturation_only/`; AFTER = final study with (a) and (b)):

| stage, hold-out | BEFORE | c, d, e only | + (a) | AFTER (+ (a), (b)) |
|---|---|---|---|---|
| S3, H1 | 17.87 / 31.77 PASS | 17.87 / 31.77 PASS | 16.89 / 30.61 PASS | **16.17 / 32.64 PASS** |
| S3, H2 | 22.64 / 34.19 FAIL | 22.64 / 34.19 FAIL | 22.22 / 35.86 FAIL | 22.00 / 34.83 FAIL (RMSE) |
| S3, H3 | 47.05 / 147.36 FAIL | 47.05 / 147.36 FAIL | 47.46 / 149.20 FAIL | 49.67 / 161.21 FAIL |
| S4, H1 | 36.29 / 80.65 FAIL | 34.27 / 68.98 FAIL | 28.34 / 64.03 FAIL | 29.27 / 80.33 FAIL |
| S4, H2 | 44.20 / 76.18 FAIL | 42.13 / 64.61 FAIL | 35.36 / 59.67 FAIL | 36.83 / 75.96 FAIL |
| S4, H3 | 74.83 / 235.46 FAIL | 71.23 / 224.63 FAIL | 65.63 / 219.70 FAIL | 68.10 / 235.88 FAIL |

- The reviewer's sensitivity run predicted S3 H1 14.59 / H2 19.47 / H3 46.92 mV with both
  corrections. This run gives 16.17 / 22.00 / 49.67 mV: **H2 still fails on RMSE**; the prediction
  does not reproduce with this implementation.
- (c): the capacity error on H1, H2 (and the new H4) is now "n/a" for every stage; before it was
  0.00 % for S1..S4 and counted as a pass. On H3 it is unchanged (+4.38 % for S1..S3, against the
  RPT1 C/10 capacity). (e) changes S4 only: capacity 4.8600 -> 4.8436 Ah, so the S4 H3 capacity
  error moves from +4.38 % to +4.02 %.
- (d): no hold-out has an empty SOC window in this run (`window_empty` false everywhere).
- Effect on the S3 table (`README.md`): at 50 % SOC, BEFORE R0 26.30 mOhm, R1 18.02 mOhm, tau1
  100.8 s; AFTER R0 26.30 mOhm, R1 16.43 mOhm, tau1 81.0 s. Per pulse the uncorrected R1 spans
  11.3..61.9 mOhm and the corrected one 11.4..122.7 mOhm; the saturation factor spans 1.005..2.767
  (1.446 at the pulse with tau1 = 245.0 s; 2.767 at the truncated last pulse, Tp 43.9 s, tau1
  97.9 s, see section 10). The relaxation SOC lies 0.0063..0.0412 below the onset SOC.
- Synthetic self-test (`test_ident_synthetic.m`, log `runs/ident_m50t_cellD/logs/test_ident_after.log`): the truth is
  now recovered within 0.66 % (R1) and 0.16 % (tau1) over SOC 0.1..0.9, against the required 5 %
  and 10 %; R0 within 1.2 %. The synthetic pulses were changed to the same contract as the real
  segmentation (relaxation from the first rest sample, `duration_s`); before, the first relaxation
  sample still carried the pulse current. That log prints "identification self-test PASS" and then
  ends with a MATLAB index error and exit status 1, raised by a command run after the test in the
  same batch call (the test script ends at its PASS line). A separate rerun of the test alone on
  2026-11-02 (R2026a) printed the same recovery numbers and PASS with exit code 0.

## 3. Hold-outs (never used for fitting)

| id | label | record | samples | duration [s] | soc0 | capacity reference [Ah] | capacity check | flags |
|---|---|---|---|---|---|---|---|---|
| H1 | GITT 5-pulse (BoL, cell D) | Expt 5 RPT0 5-pulse GITT, pulse segment | 91056 | 43124 | 1.0000 | 4.8600 (fitting capacity) | n/a | **primary**, discharge |
| H2 | 0.5C discharge (BoL, cell D) | Expt 5 RPT0 0.5C discharge | 6896 | 6893 | 1.0000 | 4.8600 (fitting capacity) | n/a | discharge |
| H3 | Hybrid CC-pulse 0.5C (RPT1, after 78 cycles, cell D) | Expt 5 RPT1 hybrid CC-pulse 0.5C | 66002 | 6567 | 1.0000 | 4.6562 (RPT1 C/10) | applies | **aged**, discharge |
| H4 | charge 0.3C partial (BoL, Expt 5 cell D) | initial CC-CV charge + rest of the RPT0 25-pulse GITT file | 5868 | 11802 | 0.8186 (end-anchored) | 4.8600 (fitting capacity) | n/a | charge |
| H5 | charge 0.3C CC to 4.2 V, no CV (Expt 4 cell D, set 1) | `first_charge` | 2090 | 2088 | 0.7731 (forward) | 4.8460 (Expt 4 cell D RPT0 C/10) | applies | charge |
| H6 | drive cycle WLTP (Expt 4 cell D, set 1, 25 degC) | `first_discharge` | 3809 | 3804 | 1.0000 | 4.8460 (cell D) | applies | mixed |
| H7 | drive cycle WLTP (Expt 4 cell E, set 1, 25 degC) | `first_discharge` | 3809 | 3804 | 1.0000 | 4.8505 (cell E) | applies | mixed |
| H8 | drive cycle at 10 degC (Expt 4 cell B) | `first_discharge`, 10 degC chamber | 3809 | 3804 | 1.0000 | 4.8562 (cell B) | applies | **other_temperature**, mixed |
| H9 | drive cycle at 40 degC (Expt 4 cell F) | `first_discharge`, 40 degC chamber | 3809 | 3804 | 1.0000 | 4.8532 (cell F) | applies | **other_temperature**, mixed |
| H10 | charge 0.3C CC-CV full (Expt 4 cell D, set 1) | `first_full_charge` | 13707 | 13701 | 0.0180 (end-anchored) | 4.8460 (cell D) | applies | charge |
| H11 | drive cycle WLTP to 2.5 V (Expt 4 cell D, set 1, 25 degC) | `first_full_discharge` | 25210 | 25195 | 1.0000 | 4.8460 (cell D) | applies | mixed |
| H12 | drive cycle WLTP to 2.5 V (Expt 4 cell E, set 1, 25 degC) | `first_full_discharge` | 25444 | 25429 | 1.0000 | 4.8505 (cell E) | applies | mixed |

Hold-out notes:
- H1 stays the primary hold-out (fixed in advance). H3 is aged (C/10 capacity 4.8600 -> 4.6562 Ah,
  -4.19 %) and is excluded from the BoL envelope; H8 and H9 are at another chamber temperature and
  are reported but excluded from the 25 degC envelope (the model has no temperature dependence).
- H4 starts from a rest at 4.0476 V (110 s of rest logged at the file start), charges 0.8817 Ah at
  0.3C to the CV cut-off 0.0501 A, then rests 7260 s; soc0 = 1 - 0.8817 / 4.8600 = 0.8186. It ends
  one sample before the rest sample that starts the S2/S3 fitting range of the same file.
- Expt 4 records (`checks.json` `expt4_records`): `first_discharge` (H6..H9) is a 5 A step of
  250 mAh plus exactly one 3600 s WLTP pass from the rested full state (net -1.0994 Ah for cell D),
  ending at 3.9503 V (D) without reaching the cut-off; C-rate -1.323..+0.484 relative to the
  Performance Summary capacity. `first_charge` (H5) is a CC-only 0.3C charge to 4.2 V with no CV and
  no rest (0.8701 Ah, soc0 forward-anchored 0.7731). `first_full_discharge` (H11, H12) starts right
  after a CV cut-off (no rest), runs a -150 mA step of 250 mAh and WLTP to the 2.5 V cut-off
  (5.368 / 5.420 passes, net -4.7330 / -4.7536 Ah). `first_full_charge` (H10) is the CC-CV charge
  after it from 2.626 V (4.7586 Ah, soc0 end-anchored 0.0180). Surface temperatures: cells D/E
  25.2..32.0 degC, cell B 12.0..17.7 degC, cell F 36.8..41.5 degC.
- Expt 4 capacity references: `fit_ocv` on each cell's RPT0 0.1C record gives D 4.84604, E 4.85047,
  B 4.85618, F 4.85322 Ah, equal to the Performance Summary values within 1e-4 relative (asserted
  by the test).
- Decisions taken before any hold-out number was computed, which differ from the task text:
  (1) H5 uses `first_charge` as specified, but it is not a full charge (CC only, no CV, B1's
  finding), so its label says "CC to 4.2 V, no CV" instead of "full". (2) H10 (the full CC-CV
  charge) and H11/H12 (the full WLTP discharges to 2.5 V) were added, because `first_discharge`
  covers only SOC 1 -> about 0.77 and the envelope needs evidence over the whole core. All twelve are
  reported; none was dropped.

## 4. Leakage guard

`provenance.json` lists every file with its SHA-256, the index range and the time range used for
fitting, for each hold-out, and as a capacity reference (RPT1 0.1C for H3; Expt 4 RPT0 0.1C of cells
D, E, B, F). Expt 4 entries name the source `.mpr` and its SHA-256 (time ranges on the loader's
continuous axis, which equals file time for part 1). Same-file fitting/hold-out pairs are checked
for overlap; two exist and both are disjoint (`overlap_check.passed = true`, `pairs_checked = 2`):

- GITT25 file (sha256 `9bffee10dfc4...`): S2/S3 fit 11922.1..128312.6 s, H4 120.1..11922.0 s
  (gap 0.100 s).
- GITT5 file (sha256 `12c274f79d0a...`): S4 fit 120.1..21356.1 s, H1 21356.4..64480.7 s (gap
  0.250 s).

No Expt 4 file is used for fitting. `test_ident_m50t_real.m` re-checks every same-file pair.

## 5. Pass criteria, region criteria and the envelope rule

Fixed before the run (never changed):

- RMSE of the terminal voltage error <= 20 mV, max |error| <= 50 mV, evaluated in the core SOC
  0.1..0.9 (model SOC, Coulomb-counted from soc0 with the stage capacity);
- |capacity error| <= 3 % against the hold-out's C/10 reference where it applies (section 2 (c)).

A stage passes a hold-out when all applicable criteria hold; `first_stage_passing` refers to H1.
End-region criteria (fixed on 2026-11-02 before any end-region number was computed): the same
thresholds applied separately to the bottom (SOC < 0.1) and the top (SOC > 0.9).

Envelope rule (`bms_engine.ident.derive_envelope`, applied by code): for a stage, a (hold-out,
region) pair passes when the region holds >= 60 s of samples, its RMSE <= 20 mV and max <= 50 mV,
and the hold-out's capacity criterion passes where it applies; only non-aged 25 degC hold-outs
count. SOC envelope = union of the passing regions (must include the core); current envelope =
[min, max] of the per-cell C-rate over the samples of the passing pairs, extended to include 0;
temperature [25 25]. No passing pair gives an empty envelope (SOC [0 0], current [0 0]).

## 6. Results per stage and hold-out (core SOC 0.1..0.9)

RMSE / max |error| in mV (`study_holdouts.csv`); **bold** = PASS.

| hold-out | S0 (5.0000 Ah) | S1 (4.8600 Ah) | S2 (4.8600 Ah) | S3 (4.8600 Ah) | S4 (4.8436 Ah) |
|---|---|---|---|---|---|
| H1 (primary) | 347.03 / 603.70 | 37.29 / 55.20 | 34.35 / 53.00 | **16.17 / 32.64** | 29.27 / 80.33 |
| H2 | 321.56 / 513.49 | 44.01 / 59.05 | 40.10 / 55.02 | 22.00 / 34.83 | 36.83 / 75.96 |
| H3 (aged) | 287.20 / 476.40 | 73.13 / 209.18 | 68.74 / 198.43 | 49.67 / 161.21 | 68.10 / 235.88 |
| H4 | 169.80 / 184.95 | 93.47 / 103.44 | 91.42 / 101.14 | 39.40 / 49.54 | 26.17 / 34.82 |
| H5 | 152.85 / 180.86 | 56.96 / 64.50 | 55.03 / 62.28 | **7.72 / 33.20** | **15.73 / 45.52** |
| H6 | 88.85 / 124.54 | 22.82 / 61.09 | 21.21 / 55.84 | **11.41 / 35.46** | 22.05 / 48.01 |
| H7 | 89.14 / 124.89 | 22.75 / 60.40 | 21.15 / 55.14 | **11.14 / 35.00** | 21.68 / 47.55 |
| H8 (10 degC) | 76.42 / 117.31 | 37.40 / 106.62 | 35.20 / 99.53 | 30.31 / 79.22 | 41.28 / 91.76 |
| H9 (40 degC) | 95.20 / 131.26 | 20.11 / 44.83 | **19.09 / 39.73** | **7.14 / 22.49** | **14.76 / 35.04** |
| H10 | 490.25 / 759.07 | 105.85 / 220.92 | 103.26 / 214.56 | 49.57 / 147.44 | 26.85 / 61.52 |
| H11 | 356.08 / 566.41 | 20.40 / 140.71 | 18.45 / 115.74 | 14.81 / 95.92 | 33.03 / 165.52 |
| H12 | 357.23 / 570.29 | 19.99 / 146.79 | 18.10 / 120.99 | 13.58 / 96.07 | 31.42 / 155.33 |

Capacity error where it applies (model capacity vs the hold-out's C/10 reference): S0 +7.38 % (H3),
+3.18 % (H5, H6, H10, H11: cell D), +3.08 % (H7, H12: cell E), +2.96 % (H8), +3.02 % (H9); S1..S3
+4.38 % (H3), +0.29 % (cell D), +0.20 % (cell E), +0.08 % (H8), +0.14 % (H9); S4 +4.02 % (H3),
-0.05 % (cell D), -0.14 % (cell E), -0.26 % (H8), -0.20 % (H9). S0 fails the capacity criterion on
every Expt 4 hold-out except H8; every BoL stage S1..S4 passes it on all Expt 4 hold-outs (an
independent cell-to-cell capacity check within 0.3 %); every stage fails it on H3 (ageing).

Passes per stage: S0 none; S1 none; S2 H9; S3 H1, H5, H6, H7, H9; S4 H5, H9.

**First stage passing on the primary hold-out (H1): S3.** S3 is shipped as
`engine/plant/m50t_s3.json`; `m50t_s4.json` is shipped as well so a closed-loop job can select either
stage (`cell_stage`). Overlays: `study_overlay.png` (H1), `study_overlay_<j>.png` (H<j>), with the
measured voltage, the S0..S4 model voltages and the errors in the same stage colours.

## 7. Region metrics (S3; `study_regions.csv`)

bottom = SOC < 0.1, core = 0.1..0.9, top = SOC > 0.9. Duration = sum of the forward time steps of
the region's samples; C-rate = current / 4.8600 Ah. SOC and time of the largest error are in
`study.json` (`soc_at_max`, `t_at_max_s`).

| hold-out | region | samples | duration [s] | RMSE [mV] | max [mV] | C-rate | pass |
|---|---|---|---|---|---|---|---|
| H1 | bottom | 11231 | 22183 | 180.95 | 317.88 | -0.515..+0.000 | FAIL |
| H1 | core | 72823 | 20242 | 16.17 | 32.64 | -0.515..+0.000 | PASS |
| H1 | top | 7002 | 700 | 27.61 | 40.42 | -0.515..-0.514 | FAIL |
| H2 | bottom | 594 | 591 | 68.65 | 153.94 | -0.514..-0.514 | FAIL |
| H2 | core | 5601 | 5601 | 22.00 | 34.83 | -0.515..-0.514 | FAIL |
| H2 | top | 701 | 701 | 26.99 | 39.51 | -0.514..-0.513 | FAIL |
| H3 (aged) | bottom | 2691 | 267 | 255.94 | 440.42 | -0.772..-0.257 | FAIL |
| H3 (aged) | core | 56325 | 5605 | 49.67 | 161.21 | -0.772..-0.257 | FAIL |
| H3 (aged) | top | 6986 | 695 | 32.28 | 51.84 | -0.772..-0.257 | FAIL |
| H4 | bottom | 0 | 0 | - | - | - | - |
| H4 | core | 952 | 949 | 39.40 | 49.54 | +0.300..+0.310 | FAIL |
| H4 | top | 4916 | 10853 | 25.03 | 50.91 | +0.000..+0.300 | FAIL |
| H5 | bottom | 0 | 0 | - | - | - | - |
| H5 | core | 1480 | 1480 | 7.72 | 33.20 | +0.308..+0.309 | PASS |
| H5 | top | 610 | 608 | 17.68 | 26.46 | +0.308..+0.309 | PASS |
| H6 | bottom | 0 | 0 | - | - | - | - |
| H6 | core | 2083 | 2081 | 11.41 | 35.46 | -1.319..+0.482 | PASS |
| H6 | top | 1726 | 1723 | 17.85 | 56.03 | -1.029..+0.482 | FAIL |
| H7 | bottom | 0 | 0 | - | - | - | - |
| H7 | core | 2082 | 2080 | 11.14 | 35.00 | -1.319..+0.482 | PASS |
| H7 | top | 1727 | 1724 | 17.65 | 55.67 | -1.029..+0.483 | FAIL |
| H8 (10 degC) | bottom | 0 | 0 | - | - | - | - |
| H8 (10 degC) | core | 2082 | 2080 | 30.31 | 79.22 | -1.318..+0.483 | FAIL |
| H8 (10 degC) | top | 1727 | 1724 | 39.40 | 111.00 | -1.029..+0.482 | FAIL |
| H9 (40 degC) | bottom | 0 | 0 | - | - | - | - |
| H9 (40 degC) | core | 2083 | 2081 | 7.14 | 22.49 | -1.319..+0.482 | PASS |
| H9 (40 degC) | top | 1726 | 1723 | 11.65 | 40.71 | -1.029..+0.482 | PASS |
| H10 | bottom | 956 | 956 | 153.32 | 185.26 | +0.307..+0.309 | FAIL |
| H10 | core | 9329 | 9329 | 49.57 | 147.44 | +0.308..+0.309 | FAIL |
| H10 | top | 3422 | 3416 | 28.86 | 50.47 | +0.010..+0.311 | FAIL |
| H11 | bottom | 1563 | 1559 | 46.98 | 154.13 | -1.319..+0.482 | FAIL |
| H11 | core | 16254 | 16246 | 14.81 | 95.92 | -1.319..+0.482 | FAIL |
| H11 | top | 7393 | 7390 | 14.98 | 26.38 | -1.012..+0.482 | PASS |
| H12 | bottom | 1748 | 1743 | 40.86 | 137.03 | -1.238..+0.482 | FAIL |
| H12 | core | 16257 | 16249 | 13.58 | 96.07 | -1.319..+0.483 | FAIL |
| H12 | top | 7439 | 7437 | 14.84 | 25.99 | -1.011..+0.482 | PASS |

Where the large errors sit (`study.json`): the H11/H12 core maxima (95.92 / 96.07 mV) are at model
SOC 0.1002 / 0.1005, i.e. at the lower edge of the core near the end of the full WLTP discharge;
the H10 core maximum is at SOC 0.100, its first core sample (t = 956 s, where the full charge
leaves the bottom region); the H6/H7 top maxima are at SOC 0.9897 / 0.9906, t = 65.1 / 62.1 s,
inside the 5 A pre-discharge step of 250 mAh (about 180 s); the H5 core maximum is at its first
sample (t = 0, SOC 0.7731), where the model starts with a relaxed RC state although the cell
comes straight from a discharge. The bottom region fails on every hold-out that reaches it.

S4 regions (`study_regions.csv`): passes in H4 top, H5 core and top, H9 core, H10 top; fails every
other pair.

## 8. Derived validity envelope

`derive_envelope` writes `envelope_s3.json` / `envelope_s4.json`; `run_m50t_study` copies
`soc`, `current_c_rate`, `temperature_c`, `basis` (generated text, lists every passing pair and
every pair that is not validated) and `evidence` into `engine/plant/m50t_s3.json` and
`m50t_s4.json`. Nothing is hand-typed; `test_ident_m50t_real.m` recomputes both envelopes from
`study.json` and compares them with the plant files.

**S3 (shipped stage): SOC 0.10..1.00, current -1.3193..+0.4825 C, 25 degC.** Evidence (passing
pairs):

| hold-out | region | RMSE [mV] | max [mV] | duration [s] | C-rate |
|---|---|---|---|---|---|
| H1 | core | 16.17 | 32.64 | 20242 | -0.5145..0 |
| H5 | core | 7.72 | 33.20 | 1480 | +0.3080..+0.3091 |
| H5 | top | 17.68 | 26.46 | 608 | +0.3084..+0.3091 |
| H6 | core | 11.41 | 35.46 | 2081 | -1.3193..+0.4822 |
| H7 | core | 11.14 | 35.00 | 2080 | -1.3186..+0.4824 |
| H11 | top | 14.98 | 26.38 | 7390 | -1.0116..+0.4821 |
| H12 | top | 14.84 | 25.99 | 7437 | -1.0114..+0.4825 |

The bottom region is not validated (fails on H1, H2, H10, H11, H12), so the envelope starts at SOC
0.10. Not counted: H3 (aged), H8 and H9 (other temperature).

**S4: SOC 0.10..1.00, current 0..+0.3119 C (charge only), 25 degC.** Evidence: H4 top (16.80 /
34.77 mV, 10856 s, 0..+0.3013 C), H5 core (15.73 / 45.52 mV, 1475 s), H5 top (3.63 / 7.66 mV,
613 s), H10 top (16.47 / 30.36 mV, 3451 s, +0.0103..+0.3119 C). No discharge pair passes for S4.

Previous declared envelope (2026-11-01, hand-typed, `before_2026-11-02/plant_m50t_s3.json`): SOC
0.05..1.0, current -1.0..+0.3 C. The derived S3 envelope is narrower in SOC (no bottom evidence)
and wider in current (the WLTP hold-outs reach -1.3193 C and +0.4825 C).

**Read the S3 envelope with care.** The rule takes the union of passing pairs. In the core, 4 of
the 9 counted hold-outs with core samples pass (H1, H5, H6, H7) and 5 fail (H2 RMSE 22.00 mV, H4,
H10, H11, H12). The passing WLTP and charge pairs cover only the upper core (H5, H6, H7 start at SOC
0.7731 or 1 and stay above about 0.77), while the full WLTP discharges H11/H12 fail the core on
their maximum error near SOC 0.1, and the full 0.3C charge H10 fails the core by 49.57 / 147.44 mV.
The envelope is a box: its -1.3193 C bound is validated in the upper core and its +0.31 C charge
only from SOC 0.7731 upwards. A stricter rule (every counted pair of a region must pass) would leave
S3 with no validated region; the rule was fixed in advance and is applied as fixed.

## 9. Cell-to-cell spread (S5; `runs/ident_m50t_spread/`, `engine/plant/m50t_spread.json`)

`run_m50t_spread` repeats S1..S3 (with corrections (a) and (b)) on the RPT0 records of the 25 BoL
cells the loader finds: Expt 5 cells A..H, Expt 1 cells A B D E F J K L M (Zenodo 7235858) and Expt 4
cells A..H (Zenodo 10637534), and compares with Imperial's RPT0 values ("Extracted Data - Main" for
Expt 1/5, the Performance Summary for Expt 4). 25 cells in 18.2 s.

| group | n | capacity [Ah] mean (std, %) | range | R0 at 50 % SOC [mOhm] mean (std, %) | range | R1 [mOhm] (std %) | tau1 [s] (std %) |
|---|---|---|---|---|---|---|---|
| Expt 5 (0-100) | 8 | 4.8608 (0.0158, 0.32 %) | 4.8364..4.8844 | 26.07 (0.27, 1.04 %) | 25.61..26.33 | 16.19 (1.80 %) | 79.1 (1.91 %) |
| Expt 1 (0-30) | 9 | 4.8548 (0.0203, 0.42 %) | 4.8247..4.8916 | 26.25 (0.25, 0.96 %) | 25.83..26.60 | 16.07 (3.33 %) | 78.6 (3.25 %) |
| Expt 4 | 8 | 4.8614 (0.0214, 0.44 %) | 4.8385..4.9059 | 26.50 (0.58, 2.21 %) | 26.06..27.65 | 15.99 (3.35 %) | 78.1 (3.05 %) |
| all | 25 | 4.8588 (0.0188, 0.39 %) | 4.8247..4.9059 | 26.27 (0.42, 1.58 %) | 25.61..27.65 | 16.08 (2.86 %) | 78.6 (2.75 %) |

`engine/plant/m50t_spread.json` (read by the scenario generator): n_cells 25, capacity_pct_std
0.387, r0_pct_std 1.582, r1_pct_std 2.857, tau1_pct_std 2.753, plus the per-group values. Before
(17 cells, uncorrected RC fit): capacity 0.37 %, R0 1.03 %, R1 17.75 mOhm (2.27 %), tau1 98.5 s
(2.53 %); the R1 / tau1 means move because of corrections (a) and (b).

Agreement with Imperial's values: capacity within -0.00041..+0.00013 % on every cell (largest
deviation Expt 1 cell J); R0 at the GITT pulse nearest 52 % SOC (SOC 0.5025..0.5105) within
-0.154..+0.212 % on every cell (Expt 4 cells C and A). The Expt 4 group widens the R0 spread to
2.21 %: Expt 4 cell A (10 degC group) has R0 27.65 mOhm and capacity 4.9059 Ah, the largest of all
25 cells, and Imperial's own value for it (27.61 mOhm) agrees, so this is a property of the cell,
not a fitting artefact.

## 10. Limitations and physically odd findings

- **R1 at SOC 0 = 191.7 mOhm in the S3/S4 tables** (`checks.json` `s3_r1_soc0_mohm`; 36.6 mOhm at
  SOC 0.05). The last GITT25 pulse is truncated to 43.9 s by the 2.5 V limit, so the saturation
  factor is 2.767 and its R1 is 122.7 mOhm at relaxation SOC 0.0073; the next point is 63.5 mOhm
  at SOC 0.0136, and the linear extrapolation to the SOC 0 breakpoint gives 191.7 mOhm. This is
  outside the derived envelope (SOC >= 0.10) but the plant will use it near empty (e.g. CUV
  scenarios). A one-RC model of a pulse cut by the cut-off is not trustworthy; a hold-flat
  extrapolation or dropping truncated pulses would be the next step (not done: it is a method change
  after seeing results).
- **Hysteresis shows in the charge hold-outs.** S3 (discharge pseudo-OCV) fits a charge that starts
  straight after a discharge (H5: 7.72 mV) but not one that starts from a rest (H4: 39.40 mV core),
  and S4 (averaged OCV) does the opposite on the discharges. H4 rests at 4.0476 V before the charge;
  the S3 OCV at its soc0 is 4.0301 V and the S4 OCV 4.0432 V, so the cell sits 17.5 mV above the S3
  curve, consistent with an upper (charge) hysteresis branch (likely; not tested). One OCV curve
  cannot represent both directions; a hysteresis state would be needed.
- **Low-SOC region.** The OCV table below about 5 % SOC is a C/10 pseudo-OCV (2.5 V at SOC 0 while
  the rested cell sits near 3.0 V); every bottom region fails (S3 H1 bottom 180.95 / 317.88 mV), and
  the core fails at its lower edge on the full WLTP discharges (section 7).
- **S3 still fails H2 by RMSE** (22.00 mV against 20 mV, max 34.83 mV). One RC pair with tau1 near
  81 s at 50 % SOC under-predicts the slow polarisation of a 2 h constant-current discharge (likely
  cause, not tested); a second RC pair or a diffusion term would be next.
- **The corrections are not uniformly better.** (a) and (b) improve H1, H2, H6, H7, H9 for S3 but
  raise the H11/H12 core maxima (80.79 / 80.07 mV without them, 95.92 / 96.07 mV with them) and H3
  (47.05 -> 49.67 mV); the larger corrected R1 at low SOC deepens the error near the end of
  discharge. Pass/fail of S3 changes on no hold-out.
- **Temperature.** The model has no temperature axis (the 25 degC column is replicated at 0 and
  45 degC). H8 (10 degC chamber, surface 12.0..17.7 degC) fails every stage; H9 (40 degC chamber,
  36.8..41.5 degC) passes S2, S3 and S4, which is not evidence for 40 degC validity: a warm cell has
  lower resistance and the drive-cycle segment stays at high SOC. The 25 degC Expt 4 cells warm up to
  29.2 degC (H6, D) and 32.0 degC (H12, E) under WLTP.
- **Initial state of mid-history hold-outs.** H5 and H11/H12 do not start rested; the model starts
  with v1 = 0, which costs the H5 core maximum at t = 0 (33.20 mV).
- **BoL parameters on an aged hold-out.** H3 fails every stage; its +4.38 % (S1..S3) capacity error
  is the ageing of the cell, not a fitting error. The plant has no ageing model.
- **Instantaneous R0 is a 0.25 s value.** The first post-onset GITT sample arrives 0.23..0.30 s
  after the last rest sample, so R0 includes about 0.25 s of polarisation; it matches Imperial's
  0.1 s resistance within -0.154..+0.212 % on all 25 cells, which suggests Imperial used the same
  sample.
- **One cell for the study.** S0..S4 were identified on Expt 5 cell D only; the Expt 4 hold-outs
  (cells D, E, B, F) and the 25-cell spread show how far other cells are from it.
- `jsonencode` writes 1-element struct arrays as JSON objects; readers must accept both (the Python
  report does). The plant `validity.evidence` and the envelope files are always written as arrays.

## 11. How to re-run

Prerequisites: MATLAB R2026a, the data sets under `C:\Work\BMS_SILS\data\` (or `BMS_SILS_DATA`):
`zenodo_7235858\Battery Degradation Data\` and `zenodo_10637534\Expt 4 - Drive Cycle Aging
(Control)\` with the Expt 4 set 1 `.mpr` of cells B, D, E, F converted. Check and convert first:

```powershell
py -3.12 tools\verify_data.py
py -3.12 tools\convert_mpr.py "<data>\zenodo_10637534\Expt 4 - Drive Cycle Aging (Control)\Raw Data\Degradation Cycling\Set 1\<file>.mpr"
```

Study on cell D (writes `runs/ident_m50t_cellD/`, copies `m50t_s3.json`, `m50t_s4.json` with the
derived envelope to `engine/plant/`; 74.5 s in `logs/ident_m50t_study.log`), then the spread (writes `runs/ident_m50t_spread/`
and `engine/plant/m50t_spread.json`; about 18 s):

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); bms_engine.ident.run_m50t_study(); bms_engine.ident.run_m50t_spread()"
```

Sensitivity runs of the method corrections (never touch the plant files):

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); b = 'runs/ident_m50t_cellD/method_corrections'; bms_engine.ident.run_m50t_study(OutDir = b + ""/no_rc_corrections"", CopyToPlant = false, PulseFit = struct('SaturationCorrection', false, 'RelaxSocShift', false)); bms_engine.ident.run_m50t_study(OutDir = b + ""/saturation_only"", CopyToPlant = false, PulseFit = struct('RelaxSocShift', false))"
```

Tests:

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_synthetic.m')"
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_m50t_real.m')"
```

Last results (2026-11-02 local time): `test_ident_m50t_real.m` "M50T real-data identification test
PASS (5 stages x 12 hold-outs, 25 cells)"; `test_ident_synthetic.m` "identification self-test
PASS". The HTML report shows the stage table, the per-hold-out table, the overlays, the derived
envelopes (evidence pairs and the passing / failing counted hold-outs per SOC region) and the
citations of both data sets:

```powershell
py -3.12 -m bms_core report --reqset requirements\REQSET-M50T-3S4P-V0.yaml --latest --identification runs\ident_m50t_cellD\study.json --out reports\report.html
```

A new identification result makes the closed-loop scenario snapshot stale (the generator reads
`m50t_s3.json` validity and `m50t_spread.json`); regenerate it with
`python -m bms_core generate-b --reqset requirements/REQSET-M50T-3S4P-V0.yaml`.
