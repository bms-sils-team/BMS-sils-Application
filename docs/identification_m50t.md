# Identification of the LG INR21700-M50T plant on real data (2026-11-01)

This document describes how the cell parameter stages S0..S4 of the Simscape Battery plant
were identified on the public Imperial College London measurements of the LG M50T (Kirkaldy et
al., Zenodo 7235858, CC BY 4.0) and checked against three hold-out records, what the numbers are,
where the method is weak and how to reproduce the run. Result numbers are copied from the
generated outputs in `runs/ident_m50t_cellD/` (`study.csv`, `study_holdouts.csv`, `study.json`,
`provenance.json`, `README.md`, `m50t_s3.json`, `m50t_s4.json`) and `runs/ident_m50t_spread/`
(`spread.csv`, `spread.json`); the record details (pulse lengths, rest times, charge end) and the
surface temperatures were read from the CSV files of the data set.

Related: `docs/data_sources.md` (datasets and the data folder), `docs/references.md` (citations),
`docs/architecture.md` (where the plant sits), `engine/+bms_engine/+ident/*.m` (the code).

## 1. Data and conventions

- Dataset: Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022), Data from:
  "Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite
  composite electrodes", Zenodo record 7235858 (archive `Battery Degradation Data.zip`), doi
  10.5281/zenodo.7235858, licence CC BY 4.0. Paper: Kirkaldy N., Samieian M.A., Offer G.J.,
  Marinescu M., Patel Y., "Lithium-ion battery degradation: measuring rapid loss of active silicon
  in silicon-graphite composite electrodes", ACS Applied Energy Materials 5 (2022) 13367-13376,
  doi 10.1021/acsaem.2c02047. Cell: LG M50T (LG GBM50T2170). The results below are derived from
  this data set (CC BY 4.0 attribution).
- Cell used for the study: Expt 5 (0-100 % SoC ageing range, 25 degC RPTs), cell D, RPT0
  (beginning of life). The RPT1 records of the same cell (after 78 ageing cycles) serve as an
  ageing hold-out.
- Files are read in place from `C:\Work\BMS_SILS\data\zenodo_7235858\Battery Degradation Data\`
  by the loaders in `engine/+bms_engine/+data/` (`imperial_rpt`, `imperial_gitt_pulses`,
  `imperial_charge_segment`, `imperial_bol_cells`). Raw files are never modified.
- Conventions (repository-wide): current in A, +charge / -discharge; time in s rebased to 0 per
  record; temperature in degC; SOC = 1 at the start of the C/10 discharge that follows a CC-CV
  4.2 V charge, SOC = 0 at the 2.5 V cut-off. The file `Charge (mA.h)` column resets at every
  cycler step in the GITT files, so charge is integrated from the current (trapezoid).

### Data used per stage (identification set, cell D RPT0)

| stage | data added | model | source record |
|---|---|---|---|
| S0 | datasheet only: 5.0 Ah, 2.50-4.20 V, AC impedance 25 mOhm | linear OCV + scalar R0 | none (baseline) |
| S1 | one C/10 discharge, measured C/10 capacity 4.8600 Ah | OCV(SOC) table + scalar R0 | `RPT0 - 0.1C discharge data.csv` |
| S2 | 25-pulse GITT pulse drops (first post-onset sample) | OCV(SOC) + R0(SOC) tables | `RPT0 - 25-pulse GITT 0.5C discharge data.csv` |
| S3 | GITT relaxation, first 10 min of each rest | OCV(SOC) + R0(SOC) + one RC pair (R1, tau1)(SOC) | same GITT25 record |
| S4 | 0.3C CC-CV charge segment, IR-corrected, hysteresis averaged | charge/discharge-averaged OCV | charge segment of `RPT0 - 5-pulse GITT 0.5C discharge data.csv` |

Notes on the identification set:
- GITT25: 25 discharge pulses at -2.5 A (0.5C) of about 288 s with 1 h rests; the first pulse
  starts rested at 4.1844 V; the 25th pulse is truncated to 43.9 s by the 2.5 V limit.
- S4 charge segment: 4.8271 Ah from 2.986 V (rested, so partial: not from the 2.5 V cut-off) to
  the CV cut-off 0.0508 A at 4.2000 V, 7260 s rest, segment end 4.1839 V. Because the charge is
  partial, the charge curve is anchored at its end (SOC 1) with the discharge capacity and the S4
  capacity stays the C/10 discharge capacity.

## 2. Hold-outs (never used for fitting)

| # | label | record | samples | duration [s] | soc0 | capacity reference [Ah] |
|---|---|---|---|---|---|---|
| H1 (primary) | GITT 5-pulse (BoL, cell D) | pulse segment of `RPT0 - 5-pulse GITT 0.5C discharge data.csv` | 91056 | 43124 | 1.00 | 4.8600 |
| H2 | 0.5C discharge (BoL, cell D) | `RPT0 - 0.5C discharge data.csv` | 6896 | 6893 | 1.00 | 4.8600 |
| H3 | Hybrid CC-pulse 0.5C (RPT1, after 78 cycles, cell D) | `RPT1 - Hybrid CC-Pulse 0.5C discharge data.csv` | 66002 | 6567 | 1.00 | 4.6562 |

H3 keeps the BoL parameters while the cell has aged 78 cycles (C/10 capacity 4.8600 -> 4.6562 Ah,
-4.19 %), so its capacity error and part of its voltage error are ageing drift by design, not
identification error. The 0.5C record (H2) delivers 4.7849 Ah against the C/10 reference of
4.8600 Ah; the capacity criterion compares the model capacity with the C/10 reference.

## 3. Leakage guard

`provenance.json` lists every file with its SHA-256, the index range and the file-time range used
for fitting and for each hold-out, plus a reference entry (RPT1 0.1C discharge, used only for the
H3 capacity reference). Same-file pairs between fitting and hold-out data are checked for time
overlap. One pair exists: the GITT5 file (sha256 `12c274f79d0a...`) supplies the S4 charge
segment (file time 120.1..21356.1 s) and the H1 pulse segment (21356.4..64480.7 s). The gap is
0.250 s and the ranges are disjoint; `overlap_check.passed = true`. The test
`engine/tests/test_ident_m50t_real.m` asserts this.

## 4. Pass criteria

Fixed before the run, evaluated inside SOC 0.1..0.9 on every hold-out:

- RMSE of the terminal voltage error <= 20 mV
- max |error| <= 50 mV
- |capacity error| <= 3 % against the hold-out's C/10 reference

A stage passes a hold-out when all three hold. `first_stage_passing` refers to the primary
hold-out H1. The "ends" column (max error outside the SOC window, mostly below 10 % SOC) is reported
but not judged.

## 5. Results (cell D RPT0; `study.csv`, `study_holdouts.csv`, generated 2026-11-01T14:55:26Z)

| stage | capacity [Ah] | hold-out | RMSE [mV] | max [mV] | ends [mV] | cap err [%] | pass |
|---|---|---|---|---|---|---|---|
| S0 | 5.0000 | H1 | 347.03 | 603.70 | 445.23 | +2.88 | FAIL |
| S0 | 5.0000 | H2 | 321.56 | 513.49 | 381.91 | +2.88 | FAIL |
| S0 | 5.0000 | H3 | 287.20 | 476.40 | 136.96 | +7.38 | FAIL |
| S1 | 4.8600 | H1 | 37.29 | 55.20 | 345.18 | 0.00 | FAIL |
| S1 | 4.8600 | H2 | 44.01 | 59.05 | 99.16 | 0.00 | FAIL |
| S1 | 4.8600 | H3 | 73.13 | 209.18 | 503.40 | +4.38 | FAIL |
| S2 | 4.8600 | H1 | 34.35 | 53.00 | 345.18 | 0.00 | FAIL |
| S2 | 4.8600 | H2 | 40.10 | 55.02 | 84.05 | 0.00 | FAIL |
| S2 | 4.8600 | H3 | 68.74 | 198.43 | 490.70 | +4.38 | FAIL |
| **S3** | 4.8600 | **H1** | **17.87** | **31.77** | 321.17 | **0.00** | **PASS** |
| S3 | 4.8600 | H2 | 22.64 | 34.19 | 92.78 | 0.00 | FAIL (RMSE only) |
| S3 | 4.8600 | H3 | 47.05 | 147.36 | 396.76 | +4.38 | FAIL |
| S4 | 4.8600 | H1 | 36.29 | 80.65 | 274.01 | 0.00 | FAIL |
| S4 | 4.8600 | H2 | 44.20 | 76.18 | 102.69 | 0.00 | FAIL |
| S4 | 4.8600 | H3 | 74.83 | 235.46 | 525.79 | +4.38 | FAIL |

First stage passing on the primary hold-out: **S3** (OCV(SOC) + R0(SOC) + one RC pair). S3 is the
cell parameter set shipped as `engine/plant/m50t_s3.json`; `m50t_s4.json` is shipped as well so a
closed-loop job can select either stage (`cell_stage`), but S4 is not better than S3 on any
hold-out (see 7). The closed-loop runs on disk so far use `cell_stage` S0 (datasheet baseline),
not S3.

S3 parameters at 50 % SOC: R0 = 26.30 mOhm, R1 = 18.02 mOhm, tau1 = 100.8 s. Over SOC: R0
26.0..31.1 mOhm, R1 11.3..61.9 mOhm, tau1 54.8..245.0 s, relaxation fit RMSE 0.79..9.38 mV, no
tau1 at a bound. Imperial's own "0.1s Resistance" for cell D RPT0 is 26.288 mOhm; the fitted R0 at
the nearest pulse (SOC 0.506) is 26.297 mOhm (+0.04 %).

Overlays: `study_overlay.png` (H1), `study_overlay_2.png` (H2), `study_overlay_3.png` (H3), each
with the measured voltage, the S0..S4 model voltages and the error traces.

Plant validity declared in `engine/plant/m50t_s3.json` / `m50t_s4.json`: SOC 0.05..1, temperature
25 degC only, current -1C (discharge) .. +0.3C (charge). Closed-loop runs outside this envelope are
judged INCONCLUSIVE (PLANT_OUT_OF_VALIDITY) by `bms_core/oracle/plant_validity.py`. The envelope
is wider than the evidence above: every hold-out is a discharge at 0.5C or less, so the -1C end and
the charge direction are declared but not covered by a hold-out, and S3 meets the criteria on H1
only.

## 6. Cell-to-cell spread (S5 input; `runs/ident_m50t_spread/`)

`bms_engine.ident.run_m50t_spread` repeats S1..S3 on the RPT0 records of every BoL cell the
loader finds (17 cells: 8 in the 0-100 range = Expt 5 cells A..H, 9 in the 0-30 range = Expt 1
cells A B D E F J K L M) and compares with Imperial's "Extracted Data - Main" RPT0 row
(C/10 Capacity, 0.1s Resistance). All 17 cells in 15.1 s (`spread.json` `elapsed_s`).

| group | n | capacity [Ah] mean (std, %) | range | R0 at 50 % SOC [mOhm] mean (std, %) | range | R1 [mOhm] (std %) | tau1 [s] (std %) |
|---|---|---|---|---|---|---|---|
| 0-100 (Expt 5) | 8 | 4.8608 (0.0158, 0.32 %) | 4.8364..4.8844 | 26.07 (0.27, 1.04 %) | 25.61..26.33 | 17.83 (1.5 %) | 98.8 (1.6 %) |
| 0-30 (Expt 1) | 9 | 4.8548 (0.0203, 0.42 %) | 4.8247..4.8916 | 26.25 (0.25, 0.96 %) | 25.83..26.60 | 17.67 (2.8 %) | 98.2 (3.2 %) |
| all | 17 | 4.8576 (0.0180, 0.37 %) | 4.8247..4.8916 | 26.17 (0.27, 1.03 %) | 25.61..26.60 | 17.75 (2.3 %) | 98.5 (2.5 %) |

Agreement with Imperial's extracted values: capacity within 0.0005 % on every cell (largest
deviation -0.00041 %, cell J; the C/10 capacity is the same integral); R0 at the GITT pulse nearest
50 % SOC (SOC 0.503..0.509) within -0.13..+0.19 % on every cell. These spreads (about 0.4 % capacity, about 1 % R0 at beginning of life) are the measured
basis for the per-cell percent-deviation inputs of the Ns x Np pack; the Expt 5 / Expt 1 split is a
check that two independent cell batches agree.

A loader detail found by the spread: the Expt 1 cycler logs one sample 0.002 s before the first
pulse-current sample with current still 0 but voltage already dropped (channel skew); taken as
`v_before` it gives R0 near 0 for cells J, K, L, M. `imperial_gitt_pulses` therefore requires the
pre-pulse sample to be at least `opts.MinBeforeGapS = 0.05` s before the onset. The table above is
the corrected run.

## 7. Limitations and open points

- **25 degC only.** Every RPT in Zenodo 7235858 was run in a 25 degC base-cooled rig; there is no
  identified temperature axis (the 25 degC column is replicated at 0 and 45 degC only so that the
  breakpoints 273.15/298.15/318.15 K are strictly increasing), and the
  plant validity is 25 degC only. OT/UT scenarios therefore test the DUT logic with a plant whose
  electrical behaviour is not validated at the sensed temperature.
- **Surface temperature drift during higher-rate tests.** The cell surface temperature column
  reads 24.3..31.4 degC during the 0.5C discharge of cell D and up to 37.5 degC in the RPT1 1C
  hybrid record (a few samples near -3 degC look like sensor dropouts). The model ignores this,
  which may contribute to the S3 bias on H2 (not quantified).
- **S3 fails H2 by RMSE only** (22.64 mV against 20 mV, max 34.19 mV and capacity pass). The H2
  overlay (`study_overlay_2.png`) shows a positive error of roughly 10..35 mV over most of the
  0.5C discharge: a likely cause is that one RC pair with tau1 near 100 s under-predicts the slow
  polarisation (not tested). A second RC pair or a diffusion term would be the next step.
- **S4 is worse than S3 on every hold-out** (H1 RMSE 36.29 vs 17.87 mV). All three hold-outs are
  discharges, and the charge/discharge-averaged OCV of `m50t_s4.json` lies about 17..35 mV above the
  discharge pseudo-OCV of `m50t_s3.json` between SOC 0.2 and 0.95 (more below SOC 0.2): half the
  hysteresis plus the part of the 0.3C polarisation that the R0 + R1 correction of 66 mV at 1.5 A
  does not remove. S4 needs charge-direction hold-outs before it can
  show a benefit. The criteria and the stage design were fixed in advance and are reported as
  measured.
- **BoL parameters on an aged hold-out.** H3 (RPT1 after 78 cycles) fails every stage; the +4.38 %
  capacity error is the ageing of the cell (-4.19 % C/10 capacity), not a fitting error. The plant
  has no ageing model.
- **Instantaneous R0 is a 0.25 s value.** The first post-onset GITT sample arrives 0.23..0.30 s
  after the last rest sample (not 0.1 s), so R0 includes about 0.25 s of polarisation. It still
  matches Imperial's 0.1 s resistance within 0.2 % on all cells, which suggests Imperial used the
  same sample.
  The relaxation fit sees the first minutes of each rest at 1 s resolution.
- **Low-SOC pseudo-OCV.** Below about 5 % SOC the OCV table is a C/10 pseudo-OCV (2.5 V at SOC 0
  while the rested cell sits near 3.0 V), hence the large "ends" errors (S3 on H1: 321 mV, at the
  rested end of the truncated last pulse). Outside the judged SOC window; this is why the plant
  validity starts at SOC 0.05.
- **RC values over SOC.** R1 rises to 61.9 mOhm at the lowest pulses (60.5 mOhm at the SOC 0.05
  breakpoint of `m50t_s3.json`); plausible for a Si-graphite anode near empty, but the last GITT25
  pulse is truncated by the 2.5 V limit so its relaxation starts from the cut-off. tau1 does not
  peak at low SOC: the table reaches 236.6 s at SOC 0.75 and 231.1 s at SOC 0.80 (pulse maximum
  245.0 s). Relaxation fit RMSE is 0.79..9.38 mV over all pulses.
- **Expt 4 drive-cycle check pending.** The drive-cycle archive (Zenodo 10637534, Expt 4, 11.38 GB)
  is still downloading (browser download in progress); no drive-cycle check of the plant exists
  yet.
  The 1S4P module validation (Mendeley zh58byr53c) is also pending.
- **One cell for the study.** S0..S4 were identified on cell D only; the spread study shows the
  other 16 BoL cells are within 0.4 % capacity and 1 % R0 of it.
- `jsonencode` writes 1-element struct arrays (`study.holdouts`, `stages[].holdouts`,
  `provenance.references`) as JSON objects; readers must accept both (the Python report does).

## 8. How to re-run

Prerequisites: MATLAB R2026a and the dataset extracted under
`C:\Work\BMS_SILS\data\zenodo_7235858\Battery Degradation Data\` (or set `BMS_SILS_DATA` to another
data root). Check the copies first:

```powershell
py -3.12 tools\verify_data.py            # SHA-256 of every manifest entry present on disk
```

Study on cell D (writes `runs/ident_m50t_cellD/` and copies
`m50t_s3.json`, `m50t_s4.json` to `engine/plant/`):

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); bms_engine.ident.run_m50t_study()"
```

Other cells: `bms_engine.ident.run_m50t_study(Cell = "A", OutDir = "runs/ident_m50t_cellA")`
(`SocRange = "0-30"` selects Expt 1 cells; `CopyToPlant = false` keeps the plant files unchanged).

Spread over the 17 BoL cells (about 15 s):

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); bms_engine.ident.run_m50t_spread()"
```

Tests (loader contract on cell A, then the full study + spread with the plan's assertions; the
synthetic self-test needs no data):

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_data_imperial.m')"
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_m50t_real.m')"
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_synthetic.m')"
```

`test_ident_m50t_real.m` last result (2026-11-01): "M50T real-data identification test PASS
(5 stages x 3 hold-outs, 17 cells)". The HTML report shows the stage table, the per-hold-out
table and the overlays when it is pointed at the study:

```powershell
py -3.12 -m bms_core report --reqset requirements\REQSET-M50T-3S4P-V0.yaml --latest --identification runs\ident_m50t_cellD\study.json --out reports\report.html
```
