# Accuracy of the virtual M50T cell and pack models against public measurements: history, improvements, current state

## 요약 (한국어)

- 이 문서는 LG INR21700-M50T 가상 셀(Simscape 등가회로 모델)과 가상 직/병렬 팩이 Zenodo 공개 측정 기록(참값)과 얼마나 일치하는지, 어떤 순서로 개선했는지, 지금 무엇을 어디까지 주장할 수 있는지를 기록합니다.
- 정확도는 모델 제작에 쓰지 않은 측정 기록 27개(hold-out H1-H27)로만 판단합니다. 기준: SOC 0.1-0.9 구간 전압 RMSE <= 20 mV, 최대 오차 <= 50 mV, 독립 기준이 있으면 용량 오차 <= 3 %.
- 주 hold-out H1의 RMSE: 데이터시트만 쓴 S0 347.03 mV → C/10 OCV를 더한 S1 37.05 mV → RC 1쌍 S3 14.37 mV(처음 통과) → RC 2쌍 출하 모델 S5 19.18 mV(최대 47.11 mV, 통과).
- 개선 이력: 1차 방법 보정(R1 펄스 시간 포화 보정, RC를 이완 SOC에 배치)으로 S3 H1 17.87 → 16.17 mV, 모델 v2 저SOC 처리로 14.37 mV(SOC 0의 R1 191.7 → 63.5 mΩ), 히스테리시스 S6로 충전 기록 H4 41.29 → 8.52 mV, H10 50.36 → 8.60 mV. 반면 S6는 H1 최대 오차(52.03 mV)와 H5(31.52 mV)에서 나빠졌습니다.
- 느슨한 합집합 박스 대신 SOC 구간별 엄격 규칙을 적용하자 이전 출하 모델 S3의 검증 영역은 SOC 0.10-1.00 박스에서 0개 구간이 되었고, 출하 모델 S5는 SOC 0.3-0.4 한 구간만 검증되었습니다(25 °C, 셀당 -1.50~+0.51 C, 이 구간 최악 RMSE 18.39 mV / 최대 36.65 mV; 출하하지 않은 S6도 SOC 0.2-0.3 한 구간).
- 가상 3S4P 팩이 같은 셀 모델을 0.0015 mV 이내로 재현한다는 수치적 일치만 검증되었습니다(셀이 모두 다른 병렬 그룹도 같은 가정의 독립 계산과 0.0003 mV, 전류를 균등 분배한다고 가정하면 67.92 mV 차이). 병렬 셀 사이의 전류 분배는 모델 예측일 뿐 측정과 비교된 적이 없습니다.
- **가상 병렬 모듈을 실측 모듈과 한 번 비교했습니다(2026-11-30, 기준을 먼저 고정한 블라인드 비교, `module_blind_check.md`).** M50T 셀 4개를 병렬로 묶은 공개 모듈(25 °C, 약 0.66C 방전 한 번)에서 **모듈 전압은 기준 밖**입니다(SOC 0.1-0.9 RMSE 36.8 mV / 최대 103.2 mV, 기준 20 / 50 mV; 출하 S5로 만든 플랫폼 팩은 45.3 / 133.6 mV). **셀별 전류는 기준 안**입니다(셀마다 RMSE 2.45 % 이하, 최대 7.5 % 이하). 결과를 본 뒤 따져 보니 오차는 병렬 계산이 아니라 셀 모델에서 옵니다(셀 하나를 실제 흐른 전류로 돌려도 같은 오차): 긴 연속 방전의 SOC 0.5-0.8(느린 RC 쌍)과 0.3 아래(OCV 표). 실측 모듈로 검증되었다고는 말할 수 없습니다.
- 한계: 25 °C만, 노화 미반영, 식별에 쓴 셀 1개, 히스테리시스 속도는 완전 반전 기록에서만 식별, Oxford 셀 종류 판정에 따라 출하 결과가 달라짐.

## About this report

This report answers three questions about the LG INR21700-M50T plant of this platform:
how close the virtual cell and the virtual pack are to measured ("true") logs from public data
sets, how the accuracy was improved step by step, and what can be claimed today. It is written
for students. The full technical record of the identification is `docs/identification_m50t.md`;
the companion `docs/cell_modeling_data_guide.md` turns the lessons into a data checklist for the
next cell type.

How to read the numbers:
- Status 2026-11-03. Cell-model numbers are those of the model v2 study in
  `runs/ident_m50t_cellD/`. That folder and `engine/plant/` were regenerated on 2026-11-03
  (`study.json` `created_utc` 2026-11-03T06:18:42Z, `provenance.json` 2026-11-03T06:15:46Z)
  without any numeric change: `study_*.csv`, `validity_maps.json` and `checks.json` are
  byte-identical to the v2 study of 2026-11-02 (`created_utc` 2026-11-02T08:11:50Z); `study.json`
  and `provenance.json` differ only in `created_utc`, the folder's `README.md` only in its header
  time and its shipped-stage line, the overlays only in their PNG creation time, and the plant
  files only in `identified_from` (the Chen 2020 DOI moved from `holdout_dataset_dois` to
  `reference_dataset_dois`) and the wording of `shipped_stage.json` `basis` (compared for this
  report with copies saved before the regeneration). Earlier numbers
  come from the saved earlier states named in section 3. All times are UTC as written in the
  files.
- Plant files behind the pack and closed-loop results: the S5 suite of 2026-11-02 09:24 UTC
  (`SUITE-B-20261102-182412`) ran on the earlier, numerically identical S5 file (SHA-256
  e0a81648..., `cell_file_sha256` in the `result.json` of its runs). The results cited from
  2026-11-03 use the current files: the latest
  suite (`runs/SUITE-B-20261103-164352/`; its 11 S5 runs record S5 2c56cb6a..., its 3 runs on the
  S3 example plant record S3 fadfb07a...), the consistency test, rerun to completion on the
  current S5 file on 2026-11-06 (`plant_file_sha256` 2c56cb6a... in `consistency.json`; the same
  run drew `consistency_overlay.png`, copied into this report as Figure 10), and the
  parallel-group test, rerun on the current S6 file (1742a87a..., `summary.json`). That
  suite of 2026-11-02 was moved to `runs/_obsolete_prefix2_2026-11-02/`; the latest suite has the
  same 14 verdicts and the same measured value in every check (compared for this report).
- Every number is copied from the file named next to it (paths relative to the repository root).
  A few numbers are computed here from those files; the text then says how. `runs/` is not in git
  (`.gitignore`); `docs/identification_m50t.md` section 6 says how to regenerate it. This report
  records the numbers in a file that can be kept in git.
- Figures are in `docs/figures/accuracy/` (prefix `acc_`). The charts were drawn with matplotlib
  directly from the named files; every value of the bar, dot, grid and box charts also appears
  in a table or in the text of this report, while the time-series plots illustrate the named
  logs. `acc_overlay_*.png`, `acc_cell_spread_25cells.png` and `acc_pack_consistency_overlay.png`
  are unmodified copies of study and test outputs.
- "(not tested)" marks a likely explanation, not a result.

Words used below:

| term | meaning here |
|---|---|
| plant | the simulated battery that the BMS software under test (the DUT) sees in the closed loop |
| virtual cell, cell model | an equivalent-circuit model (ECM): open-circuit voltage OCV(SOC), series resistance R0, one or two RC pairs (R1, tau1; R2, tau2) and, in S6, OCV hysteresis |
| stage S0..S6 | a cell model built from a given amount of measured data (section 2.1) |
| hold-out | a measured record never used to build the model; only hold-outs judge accuracy |
| SOC, model SOC | state of charge, 0 (empty) to 1 (full); "model SOC" is counted by the model from the record's start SOC with the model capacity |
| core window | model SOC 0.1 to 0.9, where the whole-record metrics are computed |
| RMSE, max \|error\| | root-mean-square and largest absolute difference between simulated and measured terminal voltage, in mV |
| counted | a hold-out allowed to decide where a model is validated (section 1.2) |
| validated bin | a 0.1-wide SOC bin in which every counted hold-out with at least 60 s of samples there passes, and at least one has (section 1.2) |
| shipped stage | the stage the closed loop uses by default (`engine/plant/shipped_stage.json`): S5 |
| C-rate | current divided by the cell capacity, + charge / - discharge (for S5, 1C = 4.86 A per cell) |

## 1. What "accuracy" means here

### 1.1 Which measurements build the model and which judge it

Five public data sets are involved (licences and full citations in section 6):
- Imperial College London, Zenodo 7235858 (Kirkaldy et al. 2022): Expt 5 cell D at beginning of
  life (RPT0) gives **all fitting data**; the same set gives hold-outs H1-H4.
- Imperial College London, Zenodo 10637534 (Kirkaldy et al. 2024): Expt 4 drive-cycle ageing,
  set 1, gives hold-outs H5-H12, their capacity references and 8 extra cells for the spread.
- Oxford Brookes University, Zenodo 23627601 (Mori et al. 2026): 3 cells x 5 dynamic profiles at
  25 degC give hold-outs H13-H27.
- Warwick, Zenodo 4032561 (Chen et al. 2020): LG M50 (not M50T) reference, used only by the
  Oxford cell-type decision (section 3.8); never fitted.
- Mendeley Data zh58byr53c (Piombo et al. 2024): measured parallel-connected modules with the
  single-cell records of their cells; used by the module check of 2026-11-30 (section 4.4), never
  for the shipped plant files.

Fitting records, all Expt 5 cell D at RPT0 and 25 degC (`docs/identification_m50t.md` section 1,
`runs/ident_m50t_cellD/README.md`):

| record | what it gives | used by |
|---|---|---|
| datasheet values only: 5.0 Ah (18.2 Wh / 3.63 V; no Ah value is stated), 2.50-4.20 V, AC impedance 25 mOhm | a linear OCV and one resistance | S0 |
| C/10 discharge, measured capacity 4.8600 Ah | OCV(SOC) and capacity | S1 and later stages; S6 hysteresis fit |
| 25-pulse GITT at 0.5C: median pulse 288.2 s, 1 h rests; the 25th pulse is cut to 43.9 s by the 2.5 V limit | R0(SOC) from the voltage step at each pulse onset; RC pairs from the relaxation in the rests | S2 (R0), S3 (one RC pair, first 10 min of each rest), S5 (two RC pairs, whole rest up to 3600 s) |
| 0.3C CC-CV charge segment of the 5-pulse GITT file, 4.8271 Ah | the OCV seen on charge | S4 (charge/discharge-averaged OCV), S6 (hysteresis fit) |

Hold-outs, never used for fitting (`runs/ident_m50t_cellD/README.md`; `docs/identification_m50t.md`
sections 3.3 and 4):

| hold-outs | record | data set | counted | why (not) |
|---|---|---|---|---|
| H1 (primary) | 5-pulse GITT at 0.5C of cell D, 91,056 samples over 43,124 s | 7235858 | yes | beginning of life, 25 degC |
| H2 | 0.5C discharge of cell D | 7235858 | yes | |
| H3 | hybrid CC-pulse 0.5C of cell D after 78 ageing cycles (C/10 capacity 4.6562 Ah, -4.19 %) | 7235858 | no | aged |
| H4 | 0.3C CC-CV partial charge (0.8817 Ah) + 7260 s rest, cell D | 7235858 | yes | |
| H5 | 0.3C CC charge to 4.2 V right after a WLTP discharge, Expt 4 cell D | 10637534 | yes | |
| H6, H7 | WLTP drive cycle from full (5 A step of 250 mAh + one 3600 s WLTP pass), Expt 4 cells D and E | 10637534 | yes | |
| H8 | the same at 10 degC, cell B | 10637534 | no | other temperature |
| H9 | the same at 40 degC, cell F | 10637534 | no | other temperature |
| H10 | 0.3C CC-CV full charge from 2.626 V, cell D | 10637534 | yes | |
| H11, H12 | WLTP repeated down to the 2.5 V cut-off, 25,195 s and 25,429 s, cells D and E | 10637534 | yes | |
| H13-H17 | Oxford cell 0036, profiles A123, LG HG2, Panasonic 18650PF, TU Berlin, Uniform RW | 23627601 | yes | rule 4 identifies the cell as M50T |
| H18-H22 | Oxford cell 0047, same 5 profiles | 23627601 | no | cell type uncertain (delivered charge M50-like) |
| H23-H27 | Oxford cell 0048, same 5 profiles | 23627601 | no | cell type uncertain (ambiguous) |

For S0 only, H5-H7 and H10-H12 are not counted either: the S0 capacity of 5.0 Ah (the
datasheet's 18.2 Wh at 3.63 V; the specification states no Ah value) is
+3.08..+3.18 % above their measured capacities, which fails the 3 % criterion
(`runs/ident_m50t_cellD/study_holdouts.csv`). Every result is reported for every stage, counted
or not.

### 1.2 Metrics and pass criteria

The rules were written down before any result of the current model was computed
(`docs/identification_m50t.md` section 3.1):

1. **Whole-record metric.** The model is driven with the measured current of the hold-out, from
   the record's start SOC (soc0) and hysteresis state (h0). Inside the core window (model SOC
   0.1-0.9) the simulated and measured terminal voltages give the RMSE and the max |error|.
   Criteria: RMSE <= 20 mV and max |error| <= 50 mV. The two ends (SOC < 0.1, SOC > 0.9) are
   reported separately as "ends max".
2. **Capacity.** The model capacity is within 3 % of the measured C/10 capacity of the hold-out's
   cell, checked only where that reference is independent of the fitting (H3, H5-H12). H1, H2 and
   H4 would be compared with the fitting capacity itself, and the Oxford cells have no published
   capacity: not applicable there.
3. A hold-out **passes** when every applicable criterion is met.
4. **Per-SOC-bin map ("strict-per-bin v2").** Model SOC is cut into bins of width 0.1. A counted
   hold-out with at least 60 s of samples in a bin is assessed there and passes when RMSE <= 20 mV
   and max |error| <= 50 mV over those samples. A bin is **validated** when at least one counted
   hold-out is assessed there and every assessed one passes. Its C-rate range is the [min, max]
   per-cell C-rate of the assessed samples, extended to 0. Temperature: 25 degC only.
5. **Counted** = not aged, 25 degC chamber, cell confirmed as M50T (rule 4), capacity criterion
   passing where it applies.
6. **Shipped stage** (rule 3) = the stage with the largest validated coverage, coverage = sum over
   validated bins of 0.1 x (C-rate range width).

Why 20 mV and 50 mV matter: in the closed loop the BMS over-voltage trip is at 4.20 V and an
outcome bound is 4.25 V, a gap of 50 mV (`docs/architecture.md`, "Outcome claims"). A cell model
that is tens of mV off can move a run across that gap, so the model error limits what a
simulated run can prove about the real battery.

### 1.3 Why the hold-outs can be trusted

- **Leakage guard** (`runs/ident_m50t_cellD/provenance.json`, `docs/identification_m50t.md`
  section 5): every input file is recorded with its SHA-256 and the time range used. Two files
  hold both fitting and hold-out data, and their ranges do not overlap: the 25-pulse GITT file
  (fitting 11,922.1-128,312.6 s, H4 120.1-11,922.0 s) and the 5-pulse GITT file (S4/S6 charge
  fitting 120.1-21,356.1 s, H1 21,356.4-64,480.7 s). No Expt 4 or Oxford file is used for
  fitting.
- **Method self-test on synthetic data** with known parameters
  (`runs/ident_m50t_cellD/logs/test_ident_synthetic_v2.log`): the two-pair fit recovers R1, R2,
  tau1, tau2 within 0.82, 4.87, 1.56 and 6.27 %; the hysteresis fit recovers the rate within
  -11.7 % (52.99 for a true 60) and Mmax within 0.29 mV.
- **Data processing check.** On all 25 beginning-of-life cells the extraction reproduces the data
  set authors' own extracted values: capacity within 0.0004 % and the 0.1 s resistance R0 within
  0.21 % (largest absolute values of the columns `capacity_dev_pct` and `r0_dev_pct` of
  `runs/ident_m50t_spread/spread.csv`).

## 2. The virtual single cell against the measured logs

### 2.1 The stages S0..S6

| stage | data added | model | capacity [Ah] |
|---|---|---|---|
| S0 | datasheet only | linear OCV + one R0 | 5.0000 |
| S1 | + one C/10 discharge | OCV(SOC) table + one R0 | 4.8600 |
| S2 | + GITT pulse steps | + R0(SOC) table | 4.8600 |
| S3 | + GITT relaxation, first 10 min of each rest | + one RC pair (R1, tau1)(SOC) | 4.8600 |
| S4 | + 0.3C CC-CV charge (IR-corrected) | S3 with a charge/discharge-averaged OCV | 4.8436 |
| S5 | + GITT relaxation, whole rest (<= 3600 s) | two RC pairs (R1, tau1, R2, tau2)(SOC), tau2 > 3 tau1 | 4.8600 |
| S6 | + hysteresis from the C/10 discharge and the 0.3C charge | S5 + one-state OCV hysteresis (Simscape `oneStateModel`, instantaneous term 0) | 4.8600 |

Sources: `runs/ident_m50t_cellD/study.csv`, `docs/identification_m50t.md` section 1. Values at
50 % SOC: S3 R0 26.30 mOhm, R1 16.43 mOhm, tau1 81.0 s; S5 R1 15.03 mOhm, tau1 64.6 s,
R2 8.98 mOhm, tau2 631 s; S6 hysteresis amplitude Mmax 18.7 mV (charge and discharge branches lie
+/- Mmax around a centre OCV) and rate 44.53 (`runs/ident_m50t_cellD/README.md`, `checks.json`).

### 2.2 Primary hold-out H1

![Core-SOC RMSE and max error of stages S0..S6 on H1](figures/accuracy/acc_h1_error_by_stage.png)

*Figure 1. H1 (5-pulse GITT of cell D) error of each stage inside SOC 0.1-0.9. Left: RMSE with
the 20 mV line; right: max |error| with the 50 mV line. Blue bars are stages that pass H1 (both
bars under their line): S3 and S5. S0 is off scale. S6 has the second-lowest RMSE but fails on its
maximum (52.03 mV). Source: `runs/ident_m50t_cellD/study_holdouts.csv`.*

| stage | core RMSE [mV] | core max [mV] | ends max [mV] | H1 result |
|---|---|---|---|---|
| S0 | 347.03 | 603.70 | 445.23 | fail |
| S1 | 37.05 | 55.20 | 268.61 | fail |
| S2 | 33.99 | 51.49 | 268.61 | fail |
| S3 | 14.37 | 30.71 | 243.25 | **pass** (first stage to pass) |
| S4 | 31.29 | 82.65 | 214.46 | fail |
| S5 | 19.18 | 47.11 | 227.10 | **pass** (shipped stage) |
| S6 | 15.66 | 52.03 | 127.77 | fail (max at model SOC 0.588) |

Source: `runs/ident_m50t_cellD/study.csv` (the primary hold-out), ends max = largest error at
SOC < 0.1 or > 0.9; SOC of the S6 maximum from `study_regions.csv`.

![Measured and simulated voltage of H1 for every stage](figures/accuracy/acc_overlay_h1_gitt.png)

*Figure 2. The virtual single-cell log against the true log, H1. Top: measured voltage (black)
and the voltage simulated by each stage from the same current (the legend RMSE is the core
value). Five 0.5C discharge pulses with rests take the cell from full (t = 0) to empty; the model
SOC falls below 0.1 after about 20,942 s (the time spent above SOC 0.1: 700.2 s in the top region
plus 20,241.6 s in the core, `study_regions.csv`; the SOC only falls in this record), and the cell
then rests near SOC 0 to the end. Bottom: error = simulated minus measured. S0 (grey) drifts
hundreds of mV away; S1-S6 follow the pulses within a few tens of mV. At the end of the fifth
pulse, below SOC 0.1, the errors of S1-S6 briefly spike upward. During the final rest every stage
stays below the measured voltage (ends max, reached near the end of that rest, from 127.77 mV for
S6 to 268.61 mV for S1 and S2, 445.23 mV for S0; `study.csv`, `study_regions.csv`): below about
5 % SOC the OCV table is a C/10 "pseudo-OCV" measured under load, while the rested cell recovers
well above it (after the C/10 discharge to 2.5 V the same cell rested at 2.938 V,
`docs/identification_m50t.md` section 1). This end region lies outside the core window and is
reported separately as "ends max". Source: `runs/ident_m50t_cellD/study_overlay.png`.*

### 2.3 A drive cycle: H11, WLTP down to 2.5 V

![Measured and simulated voltage of H11 for every stage](figures/accuracy/acc_overlay_h11_wltp.png)

*Figure 3. The virtual single-cell log against the true log, H11: WLTP drive cycles from full
charge to the 2.5 V cut-off (25,195 s, about 7 h), Imperial Expt 4 cell D at 25 degC; this cell
was never used for fitting. S1-S6 track the fast voltage swings of the drive cycle; S0 drifts
several hundred mV below the measurement (core max 566.41 mV, `study_holdouts.csv`). The errors
of S1-S6 stay mostly inside +/-50 mV and grow steeply only near the end of the discharge.
Source: `runs/ident_m50t_cellD/study_overlay_11.png`.*

Reading H11 bin by bin (`runs/ident_m50t_cellD/study_bins.csv`): the core RMSE of S3, S5 and S6
is under 20 mV (14.06, 18.09, 13.04 mV), yet H11 fails, because the core maximum (94.23, 82.13,
94.58 mV) sits at model SOC 0.10-0.105, the low edge of the core window (`study_regions.csv`).
From SOC 0.2 upward the per-bin maximum (max criterion only) is at most 33.76 mV (S3), 38.97 mV
(S5) and 31.30 mV (S6); in [0.1, 0.2) it is 94.23 / 82.13 / 94.58 mV and below 0.1 it is 243.47 /
200.69 / 292.53 mV. H12 (cell E) shows the same pattern: core maximum 94.52 / 80.07 / 93.45 mV at
model SOC 0.1005, at most 38.01 mV from SOC 0.2 upward. On these long drive cycles S3 and S6 pass
every bin from SOC 0.2 upward, so their whole-record failure comes only from the last 10-20 % of
SOC. The shipped S5 also fails [0.2, 0.3) (RMSE 21.41 mV on H11, 20.30 mV on H12) and [0.9, 1.0]
(27.65 / 27.51 mV) on the RMSE criterion (`study_bins.csv`). Other records fail elsewhere too
(section 2.5).

### 2.4 Every hold-out

RMSE / max |error| in mV inside SOC 0.1-0.9; **bold** = pass (all applicable criteria). Source:
`runs/ident_m50t_cellD/study_holdouts.csv` (the same values as `docs/identification_m50t.md`
section 3.5).

| hold-out | record | counted | S0 | S1 | S2 | S3 | S4 | S5 | S6 |
|---|---|---|---|---|---|---|---|---|---|
| H1 | 5-pulse GITT 0.5C, Expt 5 cell D (**primary**) | yes | 347.03 / 603.70 | 37.05 / 55.20 | 33.99 / 51.49 | **14.37 / 30.71** | 31.29 / 82.65 | **19.18 / 47.11** | 15.66 / 52.03 |
| H2 | 0.5C discharge, Expt 5 cell D | yes | 321.56 / 513.49 | 44.56 / 59.05 | 40.59 / 55.02 | 20.35 / 32.90 | 38.88 / 78.30 | **19.62 / 41.85** | 20.93 / 44.52 |
| H3 | hybrid CC-pulse 0.5C, cell D after 78 cycles | no (aged) | 287.20 / 476.40 | 74.23 / 214.12 | 69.87 / 203.45 | 49.06 / 165.08 | 70.10 / 238.19 | 38.96 / 139.97 | 33.56 / 139.36 |
| H4 | 0.3C CC-CV partial charge + 7260 s rest, Expt 5 cell D | yes | 169.80 / 184.95 | 93.47 / 103.44 | 91.42 / 101.14 | 41.29 / 51.47 | 24.34 / 32.89 | 20.61 / 28.81 | **8.52 / 11.21** |
| H5 | 0.3C CC charge after a WLTP discharge, Expt 4 cell D | yes (S0: no) | 152.85 / 180.86 | 56.96 / 64.50 | 55.03 / 62.28 | **7.83 / 31.26** | **17.47 / 47.46** | 26.44 / 47.41 | 31.52 / 38.66 |
| H6 | WLTP drive cycle from full, Expt 4 cell D | yes (S0: no) | 88.85 / 124.54 | 22.82 / 61.09 | 21.21 / 55.84 | **10.23 / 33.53** | 23.84 / 49.95 | **19.68 / 37.34** | **9.34 / 26.42** |
| H7 | WLTP drive cycle from full, Expt 4 cell E | yes (S0: no) | 89.14 / 124.89 | 22.75 / 60.40 | 21.15 / 55.14 | **10.00 / 33.07** | 23.47 / 49.48 | **19.31 / 37.10** | **9.08 / 26.18** |
| H8 | WLTP at 10 degC, Expt 4 cell B | no (10 degC) | 76.42 / 117.31 | 37.40 / 106.62 | 35.20 / 99.53 | 28.77 / 77.29 | 43.03 / 93.70 | 38.83 / 81.73 | 27.99 / 68.85 |
| H9 | WLTP at 40 degC, Expt 4 cell F | no (40 degC) | 95.20 / 131.26 | 20.11 / 44.83 | **19.09 / 39.73** | **7.35 / 23.27** | **16.47 / 36.97** | **12.40 / 28.74** | **6.43 / 22.51** |
| H10 | 0.3C CC-CV full charge from 2.626 V, Expt 4 cell D | yes (S0: no) | 490.25 / 759.07 | 105.03 / 220.91 | 102.46 / 214.55 | 50.36 / 149.83 | 24.69 / 59.78 | 16.17 / 70.64 | **8.60 / 24.32** |
| H11 | WLTP to 2.5 V, Expt 4 cell D | yes (S0: no) | 356.08 / 566.41 | 20.99 / 140.78 | 19.03 / 115.81 | 14.06 / 94.23 | 35.03 / 167.89 | 18.09 / 82.13 | 13.04 / 94.58 |
| H12 | WLTP to 2.5 V, Expt 4 cell E | yes (S0: no) | 357.23 / 570.29 | 20.51 / 146.84 | 18.60 / 121.04 | 12.81 / 94.52 | 33.41 / 157.97 | 16.95 / 80.07 | 12.03 / 93.45 |
| H13 | Oxford cell 0036, A123 profile | yes | 281.59 / 475.43 | 87.50 / 250.55 | 80.66 / 228.92 | 39.38 / 153.24 | 58.93 / 225.55 | 34.61 / 107.10 | 38.50 / 114.39 |
| H14 | Oxford cell 0036, LG HG2 profile | yes | 319.17 / 526.45 | 49.20 / 212.44 | 45.52 / 191.51 | 34.73 / 154.53 | 55.63 / 221.77 | 33.39 / 131.27 | 31.03 / 138.62 |
| H15 | Oxford cell 0036, Panasonic 18650PF profile | yes | 345.88 / 558.44 | 25.99 / 149.83 | 24.52 / 133.04 | 24.15 / 120.58 | 43.40 / 193.70 | 26.79 / 112.89 | 23.82 / 122.88 |
| H16 | Oxford cell 0036, TU Berlin profile | yes | 307.98 / 506.39 | 54.99 / 231.79 | 50.80 / 209.95 | 34.71 / 166.15 | 55.14 / 242.12 | 31.53 / 138.64 | 30.36 / 143.42 |
| H17 | Oxford cell 0036, Uniform RW profile | yes | 283.34 / 488.78 | 79.11 / 244.81 | 72.80 / 217.30 | 36.59 / 157.43 | 56.63 / 234.87 | 32.13 / 115.31 | 35.59 / 120.00 |
| H18 | Oxford cell 0047, A123 | no (type uncertain) | 311.93 / 512.62 | 62.72 / 109.91 | 56.52 / 101.42 | **18.50 / 39.35** | 30.96 / 56.76 | 36.05 / 71.08 | 43.93 / 74.31 |
| H19 | Oxford cell 0047, LG HG2 | no (type uncertain) | 355.65 / 601.16 | 22.15 / 50.55 | 19.82 / 51.94 | **12.01 / 43.34** | **19.93 / 47.32** | 25.98 / 64.02 | 31.49 / 62.86 |
| H20 | Oxford cell 0047, 18650PF | no (type uncertain) | 380.94 / 616.94 | 22.65 / 91.60 | 23.57 / 89.36 | 16.10 / 73.98 | **11.25 / 31.69** | 17.06 / 76.30 | 19.70 / 59.38 |
| H21 | Oxford cell 0047, TU Berlin | no (type uncertain) | 341.96 / 556.70 | 27.07 / 58.00 | 23.61 / 52.34 | **12.09 / 41.68** | 23.66 / 63.09 | 25.23 / 58.00 | 31.17 / 64.51 |
| H22 | Oxford cell 0047, Uniform RW | no (type uncertain) | 314.23 / 528.92 | 55.14 / 87.07 | 49.53 / 80.51 | **17.77 / 43.54** | 30.14 / 62.20 | 35.70 / 79.13 | 43.15 / 78.87 |
| H23 | Oxford cell 0048, A123 | no (type uncertain) | 313.56 / 513.84 | 61.07 / 106.54 | 54.89 / 98.28 | **18.02 / 38.15** | 29.51 / 55.56 | 37.30 / 71.79 | 45.38 / 76.50 |
| H24 | Oxford cell 0048, LG HG2 | no (type uncertain) | 354.58 / 599.27 | 22.19 / 48.80 | **19.70 / 47.31** | **11.17 / 37.28** | 20.57 / 52.42 | 25.20 / 58.65 | 30.69 / 61.42 |
| H25 | Oxford cell 0048, 18650PF | no (type uncertain) | 376.96 / 608.20 | 19.38 / 64.46 | 20.16 / 62.90 | **12.22 / 48.98** | **13.55 / 42.65** | 13.92 / 55.55 | **16.19 / 44.59** |
| H26 | Oxford cell 0048, TU Berlin | no (type uncertain) | 341.37 / 555.44 | 27.16 / 55.61 | 23.63 / 51.23 | **11.69 / 38.55** | 23.93 / 67.28 | 24.82 / 56.79 | 30.81 / 61.85 |
| H27 | Oxford cell 0048, Uniform RW | no (type uncertain) | 315.12 / 529.47 | 54.15 / 85.38 | 48.54 / 78.69 | **17.33 / 42.82** | 29.20 / 59.19 | 36.40 / 78.81 | 43.99 / 79.35 |

Passes (counted ones in bold), from the same file:

| stage | passes | counted passes |
|---|---|---|
| S0, S1 | none | 0 of 8 (S0) / 0 of 14 (S1) |
| S2 | H9, H24 | 0 of 14 |
| S3 | **H1, H5, H6, H7**, H9, H18, H19, H21-H27 | 4 of 14 |
| S4 | **H5**, H9, H19, H20, H25 | 1 of 14 |
| S5 | **H1, H2, H6, H7**, H9 | 4 of 14 |
| S6 | **H4, H6, H7, H10**, H9, H25 | 4 of 14 |

Capacity, where an independent reference exists (`study_holdouts.csv`): S1-S3, S5 and S6
(4.8600 Ah) are +0.08..+0.29 % from the Expt 4 cells' own C/10 capacities and +4.38 % from the
aged cell H3 (that is the ageing of the cell); S4 (4.8436 Ah) is -0.26..-0.05 % and +4.02 %; S0
(5.0 Ah) is +2.96..+3.18 % and +7.38 %.

![S3, S5 and S6 on every hold-out](figures/accuracy/acc_stage_comparison_holdouts.png)

*Figure 4. The three candidate stages on every hold-out (S3 blue circles, S5 orange squares, S6
green diamonds; markers of one row are offset vertically). A marker left of the line meets that
criterion. Upper block: the 14 counted hold-outs; lower block: hold-outs reported but not counted.
Each of S3, S5 and S6 passes 4 of the 14 counted hold-outs, but not the same 4. No stage passes
H11, H12 or the counted Oxford cell 0036 (H13-H17) on the max criterion. Source:
`runs/ident_m50t_cellD/study_holdouts.csv`.*

What each stage adds, read from the table:
- **S0 -> S1 (measured OCV curve): the largest single gain.** H1 RMSE 347.03 -> 37.05 mV. The
  datasheet's straight-line OCV is far from the real curve.
- **S1 -> S2 (R0 as a function of SOC):** small gain, H1 37.05 -> 33.99 mV.
- **S2 -> S3 (one RC pair from the relaxation):** H1 33.99 -> 14.37 mV, the first stage that
  passes H1. Polarisation dynamics matter for pulses and drive cycles (H6 21.21 -> 10.23 mV).
- **S4 (charge/discharge-averaged OCV):** worse on discharges (H1 31.29 mV) and better on charges
  that S3 misses (H4 24.34, H10 24.69 mV), but it passes only one counted hold-out (H5).
- **S5 (second, slow RC pair):** passes H1 and H2, improves H10 (RMSE 50.36 -> 16.17 mV), but
  loses H5 (7.83 -> 26.44 mV) compared with S3.
- **S6 (hysteresis):** the best stage on the charges H4 and H10 (8.52, 8.60 mV) and on the 25 degC
  drive cycles H6 and H7 (9.34, 9.08 mV), but fails H1 on its maximum (52.03 mV) and the charge H5
  (31.52 mV).

### 2.5 Where each stage is validated: the per-SOC-bin view

A whole-record pass can hide a bad region, and a whole-record fail can hide a good one. The
per-bin rule (section 1.2) therefore decides where the model may be trusted.

![Validated SOC bins per stage](figures/accuracy/acc_validated_soc_bins.png)

*Figure 5. For each stage (rows) and SOC bin (columns): how many of the assessed counted
hold-outs pass in that bin ("passing / assessed"); darker = more pass. A bin is validated only
when all pass. Only two cells are validated: S5 in [0.3, 0.4) and S6 in [0.2, 0.3), each with 10
of 10. The bottom bin [0, 0.1) fails for every stage; S3, the shipped stage before model v2,
validates no bin (best: 12 of 13 in [0.7, 0.8), where only H10 fails). Sources:
`runs/ident_m50t_cellD/study_bins.csv`, `validity_maps.json`.*

The same counts as a table (passing / assessed counted hold-outs, at least 60 s in the bin;
**bold** = validated; computed from `study_bins.csv`, the failing hold-outs of every cell are
listed in `docs/identification_m50t.md` section 3.6):

| stage | [0.0, 0.1) | [0.1, 0.2) | [0.2, 0.3) | [0.3, 0.4) | [0.4, 0.5) | [0.5, 0.6) | [0.6, 0.7) | [0.7, 0.8) | [0.8, 0.9) | [0.9, 1.0] |
|---|---|---|---|---|---|---|---|---|---|---|
| S0 | 0/4 | 0/7 | 0/7 | 0/7 | 0/7 | 0/7 | 0/7 | 0/7 | 0/8 | 0/8 |
| S1 | 0/10 | 0/10 | 0/10 | 1/10 | 1/10 | 1/10 | 1/10 | 1/13 | 1/14 | 3/14 |
| S2 | 0/10 | 0/10 | 2/10 | 1/10 | 1/10 | 2/10 | 3/10 | 2/13 | 3/14 | 4/14 |
| S3 | 1/10 | 2/10 | 5/10 | 4/10 | 3/10 | 5/10 | 8/10 | 12/13 | 12/14 | 4/14 |
| S4 | 0/10 | 0/10 | 0/10 | 1/10 | 1/10 | 0/10 | 0/10 | 8/13 | 4/14 | 3/14 |
| S5 | 0/10 | 2/10 | 7/10 | **10/10** | 9/10 | 3/10 | 4/10 | 10/13 | 10/14 | 3/14 |
| S6 | 0/10 | 2/10 | **10/10** | 9/10 | 8/10 | 4/10 | 4/10 | 10/13 | 13/14 | 13/14 |

| stage | validated bins (25 degC) | coverage | counted hold-outs assessed in the bin |
|---|---|---|---|
| S0-S4 | none | 0 | - |
| S5 (shipped) | SOC [0.3, 0.4), -1.4979..+0.5088 C | 0.20066968 | H1, H2, H10, H11, H12, H13-H17 |
| S6 | SOC [0.2, 0.3), -1.4973..+0.5094 C | 0.20066873 | H1, H2, H10, H11, H12, H13-H17 |

Sources: `runs/ident_m50t_cellD/validity_maps.json`, `engine/plant/shipped_stage.json`. S5 is
shipped because its coverage is larger in the sixth significant digit; the extreme C-rates of both
bins come from the Oxford profiles of cell 0036 (peak discharge -7.2796 A in H13,
`docs/identification_m50t.md` section 3.6).

How good is the model inside the validated bins? Computed from `study_bins.csv` (rows of the 10
counted hold-outs with >= 60 s in the bin): for S5 in [0.3, 0.4) the worst RMSE is 18.39 mV (H15)
and the worst max |error| 36.65 mV (H11); for S6 in [0.2, 0.3) they are 19.29 mV and 32.17 mV
(both H15).

## 3. Improvement history

### 3.1 Timeline

| when (UTC) | state | saved in | details |
|---|---|---|---|
| 2026-11-01 16:06 | first real-data study: S0-S4 on H1-H3; spread of 17 cells | `runs/ident_m50t_cellD/before_2026-11-02/`; commit f298a17 | section 3.2 |
| 2026-11-01 17:02-17:03 | sensitivity runs of the corrections | `runs/ident_m50t_cellD/method_corrections/` | section 3.3 |
| 2026-11-01 21:23 | closed-loop suite on S3 with the v1 union box: 13 scenarios, 9 PASS, 4 INCONCLUSIVE (1) | `runs/_obsolete_S3v1_2026-11-02/SUITE-B-20261102-062357/suite_result.json`; commit e1db124 | section 3.9 |
| 2026-11-02 00:10 | v1: corrections (a)-(g), hold-outs H1-H12, region metrics, derived union box; spread of 25 cells | `runs/ident_m50t_cellD/before_v2_2026-11-02/`; commit e1db124 | sections 3.3, 3.4 |
| 2026-11-02 00:32 | rule-4 decision on the Oxford cell type, before any model result on those records | `runs/ident_m50t_cellD/oxford_cell_type.json` | section 3.8 |
| 2026-11-02 08:11 | model v2: low-SOC handling, S5, S6, H13-H27, strict per-bin maps, shipped S5 | `runs/ident_m50t_cellD/`, `engine/plant/` | sections 3.5-3.9 |
| 2026-11-02 08:13 | spread v2 with two RC pairs | `runs/ident_m50t_spread/` | section 3.10 |
| 2026-11-02 09:24 | closed-loop suite on the shipped S5: 14 scenarios, 8 PASS, 6 INCONCLUSIVE | `runs/_obsolete_prefix2_2026-11-02/SUITE-B-20261102-182412/suite_result.json` (moved there on 2026-11-03) | sections 3.9, 4 |
| 2026-11-03 06:18 | regeneration of the v2 study and the plant files: metadata only, no number changed | `runs/ident_m50t_cellD/`, `engine/plant/` | "How to read the numbers" |
| 2026-11-03 07:37 | parallel-group test rerun on the current S6 file, capacity deviations widened to -5..+5 % | `runs/parallel_group_equivalence/` (overwritten on 2026-11-06 with the same numbers; log in `evidence/2026-11-06/reviews/f_fixer/mtests_2026-11-03/`) | section 4.2 |
| 2026-11-03 07:43 | closed-loop suite rerun on the current S5 file: 14 scenarios, 8 PASS, 6 INCONCLUSIVE, the same verdicts and measured values as on 2026-11-02 | `runs/SUITE-B-20261103-164352/suite_result.json` | sections 3.9, 4 |
| 2026-11-03 07:55 | plant / identification consistency test rerun on the current S5 file (the overlay image was not redrawn) | `runs/plant_rc_consistency/consistency.json` (overwritten on 2026-11-06; log in `evidence/2026-11-06/reviews/f_fixer/mtests_2026-11-03/`) | "How to read the numbers", section 4.2 |
| 2026-11-06 04:49 | consistency test rerun to completion on the current S5 file (same numbers; overlay redrawn, same pixels) and ECM / Simscape equivalence test rerun (same numbers, 05:01) | `runs/plant_rc_consistency/`, `runs/ecm_simscape_equivalence/equivalence.json` (both overwritten by the final test pass in the next row; logs in `evidence/2026-11-06/reviews/f_fixer/mtests_2026-11-06/`) | "How to read the numbers", section 4.2 |
| 2026-11-06 05:37-07:41 | final test pass of the round: consistency test (05:37), ECM / Simscape equivalence test (07:38-07:39) and parallel-group test (07:40) rerun, same numbers; the consistency run drew the overlay of Figure 10 | `runs/plant_rc_consistency/`, `runs/ecm_simscape_equivalence/`, `runs/parallel_group_equivalence/` (copies in `evidence/2026-11-06/model_checks/`, logs of the whole pass in `evidence/2026-11-06/tests/`) | "How to read the numbers", section 4.2 |

Times from the `README.md` headers and `created_utc` fields of the named folders (model v2: the
`created_utc` of the 2026-11-02 generation, which the regenerated files replaced by
2026-11-03T06:18:42Z; parallel-group reruns: `captured_utc` of `hetero_s6/result.json`;
consistency and equivalence reruns: file times of `consistency.json` and `equivalence.json`, which
hold no time field, and for the final pass also `captured_utc` of the cases' `result.json`); commit
times from `git log`. Each rerun overwrote the files of the run before it, so the times of the rows
2026-11-03 07:37 and 07:55 and 2026-11-06 04:49 were read before the final pass; the console logs
of those runs are kept in `evidence/2026-11-06/reviews/f_fixer/` (`mtests_2026-11-03/`,
`mtests_2026-11-06/`). (1) The suite ran on an earlier generation of v1; the S3 box it applied
(SOC 0.1-1, -1.3193..+0.4825 C, recorded in its CHK-PLANT-VALIDITY checks) is the same as in the
v1 state saved at 00:10.

![How the method corrections moved the error on H1 and H2](figures/accuracy/acc_improvement_history.png)

*Figure 6. Same data and same stages, only the identification method changes from left to right:
the first study, then the corrections in the order they were tested, then the v2 low-SOC
handling. S3 on H1 (blue) never gets worse in RMSE (17.87 mV, unchanged by (c)-(e), then 16.89,
16.17 and 14.37 mV) and always passes (its maximum rises from 30.61 to 32.64 mV with (b), still
under 50 mV); S3 on H2 (orange) improves in RMSE from 22.64 to 20.35 mV but never gets below
20 mV. S4 (green, yellow) drops most with correction (a) and rises again with (b) and v2 (H1 RMSE:
36.29, 34.27, 28.34, 29.27, 31.29 mV). Sources: the five files named in the figure (all in
`runs/ident_m50t_cellD/`).*

### 3.2 First real-data study (2026-11-01)

**Why.** Replace the datasheet model S0 by models built from measurements, and test them on
records never used for fitting.

**Numbers** (`runs/ident_m50t_cellD/before_2026-11-02/README.md`, `study_holdouts.csv`): on H1 the
core RMSE fell from 347.03 mV (S0) to 37.29 mV (S1), 34.35 mV (S2) and 17.87 mV (S3, max
31.77 mV, the first pass); S4 was 36.29 mV. S3 missed H2 by RMSE (22.64 mV) and failed the aged
H3 (47.05 / 147.36 mV). S3 parameters at 50 % SOC: R0 26.30 mOhm, R1 18.02 mOhm, tau1 100.8 s.
The 17-cell spread gave a capacity standard deviation of 0.371 % and an R0 standard deviation
of 1.030 % (`before_2026-11-02/spread.json`).

**What it did not fix.** Three hold-outs, all discharges of one cell. The validity envelope of the
S3 plant file was declared by hand (SOC 0.05-1.0, -1.0..+0.3 C, `before_2026-11-02/plant_m50t_s3.json`;
"hand-typed" in section 8 of `docs/identification_m50t.md` at commit e1db124) and was wider than
the evidence, and R1 assumed that the RC voltage had saturated within a pulse (both listed as known
open items in the message of commit f298a17).

### 3.3 Method corrections, first round (v1, 2026-11-02)

**Why.** An independent review of the first study found derivation errors
(`docs/identification_m50t.md` section 2):

| # | error found | correction |
|---|---|---|
| (a) | R1 = relaxation amplitude / \|i\| assumes the RC voltage saturated during the pulse | R1 = A / (\|i\| (1 - exp(-Tp / tau1))) with the pulse duration Tp |
| (b) | R1 and tau1 were placed at the SOC of the pulse onset | placed at the SOC of the relaxation (R0 stays at the onset SOC) |
| (c) | the capacity error of H1/H2 compared the model with the capacity it was fitted on | marked not applicable |
| (d) | the metric silently used all samples when none lay inside SOC 0.1-0.9 | NaN, no pass |
| (e) | the full charge of the 5-pulse GITT file was classified as partial | full when charged Ah >= 0.98 x C/10 capacity (S4 capacity becomes 4.8436 Ah) |
| (f), (g) | citation of the archive name; overlay colours | record titles; one fixed colour per stage |

**Numbers.** Core RMSE / max in mV; BEFORE = `before_2026-11-02/study_holdouts.csv`,
"c, d, e only" = `method_corrections/no_rc_corrections/`, "+ (a)" =
`method_corrections/saturation_only/`, AFTER = `before_v2_2026-11-02/README.md`:

| stage, hold-out | BEFORE | c, d, e only | + (a) | AFTER (+ (a), (b)) |
|---|---|---|---|---|
| S3, H1 | 17.87 / 31.77 pass | 17.87 / 31.77 pass | 16.89 / 30.61 pass | 16.17 / 32.64 pass |
| S3, H2 | 22.64 / 34.19 | 22.64 / 34.19 | 22.22 / 35.86 | 22.00 / 34.83 |
| S3, H3 | 47.05 / 147.36 | 47.05 / 147.36 | 47.46 / 149.20 | 49.67 / 161.21 |
| S4, H1 | 36.29 / 80.65 | 34.27 / 68.98 | 28.34 / 64.03 | 29.27 / 80.33 |
| S4, H2 | 44.20 / 76.18 | 42.13 / 64.61 | 35.36 / 59.67 | 36.83 / 75.96 |
| S4, H3 | 74.83 / 235.46 | 71.23 / 224.63 | 65.63 / 219.70 | 68.10 / 235.88 |

The S3 parameters at 50 % SOC moved to R1 16.43 mOhm and tau1 81.0 s (from 18.02 mOhm and
100.8 s; `before_v2_2026-11-02/README.md`).

**What it did not fix.** No pass/fail result changed (S3 H2 still 22.00 mV). The saturation
correction made R1 very large where the pulse was short: per-pulse R1 rose to 122.66 mOhm
(saturation factor up to 2.767) at the truncated last pulse, and R1 at SOC 0 became 191.67 mOhm by
linear extrapolation (`before_v2_2026-11-02/checks.json`). Model v2 addressed this (section 3.5).

### 3.4 Nine more hold-outs, H4-H12 (v1)

**Why.** H1-H3 are all discharges of the fitting cell. Charges, realistic drive cycles, other
cells and other temperatures were needed. H4 is the initial 0.3C charge in the 25-pulse GITT file
of the fitting cell (outside the fitting time range, section 1.3); H5-H12 come from Imperial
Expt 4 (Zenodo 10637534), cells B, D, E and F.

**Numbers** (`before_v2_2026-11-02/README.md`): S3 passed H5 (7.72 / 33.20 mV), H6 (11.41 /
35.46), H7 (11.14 / 35.00) and H9 at 40 degC (7.14 / 22.49) and failed the partial charge H4
(39.40 / 49.54), H8 at 10 degC (30.31 / 79.22), the full charge H10 (49.57 / 147.44) and the full
drive cycles H11 (14.81 / 95.92) and H12 (13.58 / 96.07). The validity envelope was now derived by
code as the union of all passing (hold-out, SOC region) pairs: S3 SOC 0.10-1.00 at
-1.3193..+0.4825 C (`before_v2_2026-11-02/plant_m50t_s3.json`).

**What it did not fix.** It revealed new failures: charges that start after a discharge (H10), the
partial charge H4, the low-SOC end of full drive cycles (H11/H12 maxima near SOC 0.1) and 10 degC
(H8). In the core window only 4 of the 9 counted hold-outs passed (H1, H5, H6, H7) and 5 failed
(H2, H4, H10, H11, H12), yet the union box covered SOC 0.10-1.00 (region table of
`before_v2_2026-11-02/README.md`; section 8 of `docs/identification_m50t.md` at commit e1db124).

### 3.5 Model v2, step 1: low-SOC handling (all stages)

**Why.** The largest R1 values came from the truncated last pulse (43.9 s instead of 288.2 s) and
from extrapolating below the lowest relaxation SOC.

**What changed** (`docs/identification_m50t.md` section 3.2): SOC breakpoints refined below 0.2
(25 instead of 21 points); a pulse shorter than 90 % of the nominal duration no longer enters the
RC fits (1 pulse excluded); RC values held flat below the lowest used relaxation SOC 0.0136
instead of linear extrapolation.

**Numbers** (`before_v2_2026-11-02/checks.json` -> `checks.json`; `before_v2_2026-11-02/README.md`
-> `study_holdouts.csv`):
- S3 R1 at SOC 0: 191.67 -> 63.53 mOhm; per-pulse R1 range 11.43..122.66 -> 11.43..63.53 mOhm;
  saturation factor 1.005..2.767 -> 1.005..1.446.
- S3 on H1: 16.17 / 32.64 -> 14.37 / 30.71 mV; on H2: 22.00 / 34.83 -> 20.35 / 32.90 mV (still
  fails by 0.35 mV); ends max of H1 317.88 -> 243.25 mV and of H2 153.94 -> 47.39 mV.

**What it did not fix or made worse.** No pass/fail change for S0-S4 on H1-H12. The ends maxima of
the full drive cycles and the full charge grew (S3 H11 154.13 -> 243.47 mV, H10 185.26 ->
216.88 mV): the finer grid now follows the steep pseudo-OCV knee closely (not tested). The bin
[0, 0.1) still fails for every stage.

### 3.6 Model v2, step 2: a second RC pair (S5)

**Why.** S3's single RC pair is fitted on the first 10 minutes of each rest only (tau1
54.8..245.0 s), so the slower part of the 1 h relaxation is not represented, and S3 still failed
H2.

**What changed.** Two exponentials fitted over the whole rest (up to 3600 s) with tau2 > 3 tau1:
R1 6.7..61.6 mOhm, tau1 13.9..89.9 s, R2 5.2..184.0 mOhm, tau2 193..1689 s. The relaxation fit
RMSE per rest is 0.25..2.93 mV with two pairs over the whole rest, against 0.79..9.38 mV with one
pair over the first 10 min (`checks.json`; the two fits cover different windows, so these numbers
describe each fit, not a like-for-like gain).

**Numbers, S3 -> S5** (`study_holdouts.csv`): H2 20.35 / 32.90 -> 19.62 / 41.85 mV (now passes);
H10 50.36 / 149.83 -> 16.17 / 70.64 mV (RMSE passes, max still fails); H4 41.29 / 51.47 ->
20.61 / 28.81 mV (misses by 0.61 mV); counted Oxford cell 0036 RMSE 24.15..39.38 -> 26.79..34.61 mV.

**What it did not fix or made worse.** H1 RMSE 14.37 -> 19.18 mV (still passes); H5 7.83 ->
26.44 mV (now fails). S5 and S6 fail H1 and H2 in the bins [0.5, 0.7), where S3 passes H1: the
two-pair fit is not smooth there (tau1 falls from 54.4 to 13.9 s between relaxation SOC 0.6294
and 0.7941 and returns to 89.9 s at 0.8353; likely cause, not tested; `docs/identification_m50t.md`
section 3.9).

### 3.7 Model v2, step 3: one-state hysteresis (S6)

**Why.** The OCV of this cell differs on charge and discharge. S3 uses the OCV of the C/10
discharge, and charges failed badly with it (H10, a full charge that starts on the discharge
branch: 50.36 / 149.83 mV; H4, a partial charge from rest: 41.29 / 51.47 mV); averaging the two
branches (S4) helped the charges but made the discharges worse.

**What changed.** A one-state hysteresis (the Simscape `oneStateModel`, instantaneous term 0) on
top of S5, fitted on the C/10 discharge and the 0.3C charge only: rate 44.53 (the state moves 95 %
of the way between branches over 0.0674 of SOC), Mmax 18.7 mV at SOC 0.5. On its own fitting
records the fit RMSE is 6.34 mV on the C/10 discharge (S5: 21.70 mV) and 12.72 mV on the 0.3C
charge (S5: 50.49 mV) (`checks.json`, `study.json`).

**Numbers, S3 -> S6** (`study_holdouts.csv`): H4 41.29 -> 8.52 mV; H10 50.36 -> 8.60 mV (max
149.83 -> 24.32 mV); H6 10.23 -> 9.34 mV; H7 10.00 -> 9.08 mV. Compared with S5: H4 20.61 -> 8.52,
H10 16.17 -> 8.60 mV.

**What got worse.** H1: max 30.71 (S3) / 47.11 (S5) -> 52.03 mV at model SOC 0.588, so S6 fails
the primary hold-out; H2: 19.62 (S5) -> 20.93 mV; H5, a charge from SOC 0.77 straight after a
drive cycle: 7.83 (S3) -> 31.52 mV. The hysteresis rate can only be identified from full
reversals (both fitting records reverse at the SOC ends), and the fitted Mmax alternates between
knots (1.49, 20.7, 1.91, 18.7, 12.4, 0 mV at SOC 0.2-0.7), which real hysteresis should not do
(`docs/identification_m50t.md` section 3.9).

### 3.8 Oxford Brookes hold-outs and the rule-4 cell-type decision

**Why.** More cells, a second laboratory and five more dynamic profiles. The archive labels the
cell "LG M50" in its manifest and "LG M50T" in its README, so a rule written before any model
result decides whether each cell is an M50T.

**Numbers** (`runs/ident_m50t_cellD/oxford_cell_type.json`, created 2026-11-02T00:32:59Z):
per cell, Q_c = the largest charge delivered to 2.5 V and d = (Q_c - 4.7433 Ah) / (4.8894 Ah -
4.7433 Ah), between an M50T reference (Imperial drive cycles) and an M50 reference (Chen 2020).
Cell 0036: Q_c 4.6141 Ah, d = -0.88, counted as M50T; cell 0047: 4.8588 Ah, d = 0.79, M50-like;
cell 0048: 4.8355 Ah, d = 0.63, ambiguous. S3 fails all five records of cell 0036 (RMSE
24.15..39.38 mV) and passes 9 of the 10 records of the two uncertain cells.

Sensitivity of the outcome to this one decision (`engine/plant/shipped_stage.json`,
`rule4_sensitivity`; reported, never applied):

| Oxford cells counted | shipped stage | validated bins of that stage | coverage |
|---|---|---|---|
| 0036 (as decided) | S5 | [0.3, 0.4) at -1.4979..+0.5088 C | 0.2007 |
| none | S6 | [0.2, 0.3), [0.3, 0.4), [0.4, 0.5) at about -1.319..+0.483 C | 0.5405 |
| all three | S3 (fallback, empty map) | none | 0 |

**What it did not fix.** The counted Oxford cell is the worst-fitting one: it delivered 4.6141 Ah
against the model's 4.8600 Ah, so the model SOC runs ahead of the cell (likely cause of its
low-SOC errors, not tested). The rule tests "not M50-like" rather than "M50T-like", and the three
cells were tested together and are probably one type (`docs/identification_m50t.md` sections
3.4 and 3.9).

### 3.9 From a lenient union box to a strict per-bin map

![How the declared validity region changed](figures/accuracy/acc_validity_rule_change.png)

*Figure 7. The region in which the shipped cell model is declared valid (SOC on x, per-cell C-rate
on y), at three moments. 1: declared by hand for S3 after the first study. 2: v1, the union of all
passing (hold-out, region) pairs of S3: a large box although 5 of 9 counted hold-outs failed in
the core. 3: model v2, the strict per-bin rule: S3 validates nothing, the shipped S5 one bin
(blue), S6 one bin (grey, not shipped). Sources: `before_2026-11-02/plant_m50t_s3.json`,
`before_v2_2026-11-02/plant_m50t_s3.json`, `engine/plant/shipped_stage.json`.*

**Why.** The union box claimed SOC 0.10-1.00 for S3 while most counted hold-outs failed in the
core, and its C-rate bounds (-1.3193..+0.4825 C) came only from drive-cycle samples high in SOC:
the H6/H7 core passes, which stay above about SOC 0.77, and the H11/H12 top region (section 8 of
`docs/identification_m50t.md` at commit e1db124; passing pairs in `basis` of
`before_v2_2026-11-02/plant_m50t_s3.json`).

**Consequence for the model.** Under the strict rule S3 has no validated bin; applied to the v2
results the old union rule (which has no cell-type criterion, so the passing records of the two
uncertain Oxford cells count too) would even have given S3 SOC 0.00-1.00 at -1.4979..+0.5091 C
(`runs/ident_m50t_cellD/envelope_s3.json`, kept only as `validity.legacy_union_box`). The shipped
stage became S5 with the single bin SOC [0.3, 0.4).

**Consequence for the closed loop, BEFORE -> AFTER.** An outcome claim (such as "the group voltage
never exceeds 4.25 V") is judged only while every cell stays inside the validated region;
otherwise it is INCONCLUSIVE (`bms_core/oracle/plant_validity.py`). Same scenario, two plants:
- BEFORE, S3 with the v1 union box (suite of 2026-11-01T21:23:57Z, 13 scenarios: 9 PASS,
  4 INCONCLUSIVE; `runs/_obsolete_S3v1_2026-11-02/SUITE-B-20261102-062357/suite_result.json`):
  SCN-CL-COV-SAFE-01, a charge near full (cell SOC 0.84-0.98), was judged inside the box and
  PASSED (highest group voltage 4.212 V against the 4.25 V bound). The message of commit e1db124
  already warned that such outcome PASS verdicts carry a caveat because the union rule is lenient.
- AFTER, S5 with the strict map (latest suite of 2026-11-03T07:43:52Z, 14 scenarios: 8 PASS,
  6 INCONCLUSIVE; `runs/SUITE-B-20261103-164352/suite_result.json`; the S5 suite of
  2026-11-02T09:24:12Z, `SUITE-B-20261102-182412`, gave the same verdicts and values): the same
  scenario (highest group voltage 4.2131 V, cell SOC 0.83-0.98) is INCONCLUSIVE
  (PLANT_OUT_OF_VALIDITY), and so is SCN-CL-CUV-SAFE-01 (cell SOC 0.0038-0.07). The positive
  control SCN-CL-OCD-VALIDITY-INSIDE-01,
  designed to stay inside the bin (SOC 0.3472-0.35, down to -1.415 C), is judged and PASSES (its
  2.0 V bound is far from the 3.4154 V reached, so this shows the gate's inside path, not a margin
  at a voltage limit; `docs/architecture.md`).

BMS-logic checks (trip timing, FET states, fault mask) are judged on the inputs the BMS actually
received and are not gated (`docs/architecture.md`).

**What it did not fix.** It does not make the model better; it only stops claims where the model
was not shown to be good. One validated bin is narrow.

### 3.10 Cell-to-cell spread: 17 -> 25 cells, one -> two RC pairs

**Why.** A pack has many cells, and one cell D is not the population. The closed loop draws
per-cell deviations from the measured spread.

**Numbers** (100 x standard deviation / mean, at 50 % SOC; `before_2026-11-02/spread.json`,
`runs/ident_m50t_spread/spread.json`, `engine/plant/m50t_spread.json`):

| quantity | 17 cells, 2026-11-01 | 25 cells, v1 and v2 |
|---|---|---|
| C/10 capacity | 0.371 % | 0.387 % (mean 4.8588 Ah, 4.8247..4.9059) |
| R0 | 1.030 % | 1.582 % (mean 26.27 mOhm, 25.61..27.65) |
| R1, one RC pair | 2.272 % (before corrections (a)(b)) | 2.857 % (mean 16.08 mOhm) |
| tau1, one RC pair | 2.532 % (before corrections (a)(b)) | 2.753 % (mean 78.6 s) |
| R1, R2, tau1, tau2, two RC pairs | - | 2.345, 2.758, 2.656, 1.992 % |
| R1 + R2 (used as `rc_pct_std`) | - | 2.356 % (mean 23.61 mOhm) |
| R-weighted tau (used as `tau_pct_std`) | - | 2.076 % (mean 278 s) |

The 25 cells are Expt 5 cells A-H, Expt 1 cells A B D E F J K L M (Zenodo 7235858) and Expt 4
cells A-H (Zenodo 10637534), all at beginning of life; the 8 Expt 4 cells were added in v1
(`docs/identification_m50t.md` section 3.8).

![Cell-to-cell spread of 25 cells](figures/accuracy/acc_cell_spread_25cells.png)

*Figure 8. Histograms of the C/10 capacity and of R0, R1 and tau1 at 50 % SOC (one RC pair) of the
25 beginning-of-life cells, coloured by experiment; the vertical line is the mean. Two-pair values
are in the table above. Source: `runs/ident_m50t_spread/spread_hist.png`.*

**What it did not fix.** Imperial cells only, beginning of life only, 25 degC only; no OCV spread
(the suite sets `ocv_pct` 0, `docs/architecture.md`).

### 3.11 The history in one table

| improvement | error it targeted | effect in numbers | what it did not fix |
|---|---|---|---|
| first real-data study | datasheet model 347.03 mV off on H1 | S3 17.87 / 31.77 mV on H1 | H2 22.64 mV; hand-typed envelope; saturation assumption |
| corrections (a)-(e) | biased R1, misplaced RC, wrong bookkeeping | S3 H1 17.87 -> 16.17 mV; S4 H1 36.29 -> 29.27 mV | no pass/fail change; R1 at SOC 0 191.67 mOhm |
| hold-outs H4-H12 (H4 from Expt 5, H5-H12 from Expt 4) | only discharges of one cell were tested | revealed failures on H4, H8, H10, H11, H12 | union box still claimed SOC 0.10-1.00 |
| v2 low-SOC handling | extrapolated and truncated-pulse RC values | R1 at SOC 0 63.53 mOhm; S3 H1 14.37 mV | H11/H10 ends grew; bin [0, 0.1) still fails |
| S5, second RC pair | slow relaxation; S3 failed H2 | H2 passes (19.62 mV); H10 RMSE 16.17 mV | H5 26.44 mV; [0.5, 0.7) fails on H1/H2 |
| S6, hysteresis | charges simulated on the discharge OCV | H4 8.52 mV, H10 8.60 mV | H1 max 52.03 mV, H5 31.52 mV |
| Oxford hold-outs + rule 4 | more cells and labs | cell 0036 counted | shipped result depends on this decision |
| strict per-bin rule | over-wide validity claims | S3: no bin; S5: SOC 0.3-0.4 only | narrower, not better, model |
| 25-cell spread, two RC pairs | one cell is not a population | rc 2.356 %, tau 2.076 % sigma | no OCV, temperature or ageing spread |

## 4. The virtual pack (series/parallel) logs

**In short: the virtual pack is verified to compute the identified cell model correctly, in
series and in parallel. Compared once with a measured parallel module (2026-11-30, section 4.4), its
voltage is outside the criteria over a full discharge, because of the cell model; its branch currents
are within them.**

### 4.1 What the virtual pack is and what it logs

- The pack is Ns series groups of Np parallel cells (default 3S4P, 12 cells). Every cell is a
  Simscape Battery "Battery Equivalent Circuit" cell with two RC pairs and the one-state
  hysteresis, filled with the tables of the chosen stage; parts a stage does not use (for S5 the
  hysteresis) get electrically negligible values (`engine/+bms_engine/build_pack_library.m`,
  `m50t_cell_params.m`). A job can give each cell its own initial SOC and hysteresis state and
  percent deviations of capacity, R0, OCV, RC resistance and time constant.
- The cells of one parallel group share one terminal voltage: there is no resistance between them
  in the model (the independent reference of section 4.2 assumes "equal terminal voltage, sum =
  group current", and the Simscape group matches it within 0.0003 mV;
  `engine/tests/test_parallel_group_equivalence.m`).
- No temperature dependence: the 25 degC tables are used at every temperature
  (`docs/identification_m50t.md` section 3.9).
- The virtual pack log is `plant.csv` of each run: time `t`, `v_group_1` ... `v_group_<Ns>`
  (terminal voltage of each parallel group), `i_pack_a` (pack current, + charge) and `i_cmd_a`
  (requested current). It logs no per-cell quantity. What the BMS saw and did is in `signals.csv`.

### 4.2 Verified: the pack reproduces the identified cell model

The accuracy numbers of sections 2 and 3 were computed with the identification simulator
`bms_engine.ident.ecm_simulate` (`engine/+bms_engine/+ident/validate_ecm.m`), not with Simscape.
Three tests show that the Simscape pack of the closed loop computes the same voltages. So, for a
given cell current, each simulated cell of the pack reproduces the cell model, whose accuracy
against measurements is that of section 2 (for S5 validated only in SOC 0.3-0.4). In a parallel
group of different cells the per-cell currents are themselves model outputs (no resistance
between cells); they were checked only against an independent solver with the same assumptions,
never against measured branch currents (4.4). Effects that only a real module has are not
covered:

| test | compared | setup | max difference | tolerance | source |
|---|---|---|---|---|---|
| plant / identification consistency | the 3 logged group voltages vs an `ecm_simulate` replay of the logged per-cell current (pack current / Np) | shipped S5 plant file, 3S4P, 12 identical cells at SOC 0.6, 660 s: 60 s at -1C, rest, 60 s at +0.3C, rest, 300 s of WLTP | 0.00044 mV (RMSE 0.00021 mV), while the RC part of the voltage reaches 43.95 mV | 3 mV | `runs/plant_rc_consistency/consistency.json` |
| ECM / Simscape equivalence | the same, for every model structure a plant file may have | 5 cases: 4 synthetic plant files (1 or 2 RC pairs, with and without hysteresis) plus the two-pair hysteresis file with job deviations of +20 % RC and -25 % tau on every cell and initial hysteresis state +0.4; 3S4P, 1080 s incl. WLTP | worst 0.00147 mV, while the second RC pair contributes 42.00 mV (61.72 mV with the +20 % RC deviation), the hysteresis up to 23.68 mV and the deviations up to 31.99 mV | 1 mV | `runs/ecm_simscape_equivalence/equivalence.json` |
| heterogeneous parallel group | the 3 group voltages vs an independent group solver (equal terminal voltage, sum = group current, steps of at most 2 ms) | S6 plant file, 3S4P, every cell different: SOC 0.12-0.62, hysteresis state -1..+1, capacity -5..+5 %, R0 +/-3 %, OCV +/-0.3 %, RC +/-10 %, tau +/-10 %; 600 s with -1C, +0.5C and -2C | 0.00032 mV (RMSE 0.00007 mV) | 1 mV | `runs/parallel_group_equivalence/summary.json` |

The heterogeneous test also shows that it would catch a wrong pack model (`summary.json`): a
reference that splits the group current equally (I / Np per cell) differs from the pack by
67.92 mV, a reference without the hysteresis by 20.71 mV, and a reference that leaves out any one
of the five deviation types (capacity, OCV, R0, RC resistance, time constant) by 1.33..2.70 mV,
more than the 1 mV tolerance. Its reference cells exchange up to 10.01 A at rest (cells of one
group at different SOC equalise while the pack current is zero), and the reference itself changes
by only 0.0012 mV when its time step goes from 2 ms to 10 ms. These numbers are from the rerun of
2026-11-03 (`hetero_s6/result.json` `captured_utc` 2026-11-03T07:37:42Z), in which the capacity
deviations were widened to -5..+5 %: at the measured spread (0.39 %) leaving the capacity
deviation out would move the group voltages by only about 0.3 mV, under the 1 mV tolerance
(comment in `engine/tests/test_parallel_group_equivalence.m`). The final test pass of 2026-11-06
reproduced them with the same numbers and wrote the current files of
`runs/parallel_group_equivalence/` (`hetero_s6/result.json` `captured_utc` 2026-11-06T07:40:14Z);
its log and the log of 2026-11-03 differ only in timing lines
(`evidence/2026-11-06/model_checks/logs/`, `evidence/2026-11-06/reviews/f_fixer/mtests_2026-11-03/`).
The rerun of 2026-11-03 overwrote the files of the earlier run, so no number of that run is quoted
here. A
nonzero instantaneous hysteresis term is rejected for Np > 1
(`bms_engine:runJob:instantaneousHysteresis`). For comparison, the v1 closed loop (S3, one RC pair)
matched within 0.0009 mV (message of commit e1db124).

![Error budget of the virtual pack](figures/accuracy/acc_pack_error_budget.png)

*Figure 9. Orders of magnitude, log scale (different profiles, so compare magnitudes only). Blue:
the Simscape pack against the identified cell model, 0.0003-0.0015 mV. Grey: what a wrong
parallel model or a model without hysteresis would show in the same run, 67.92 and 20.71 mV.
Orange: the shipped cell model against measured cells, 36.65 mV (worst inside its validated bin)
and 47.11 mV (H1, SOC 0.1-0.9). The virtual module against a measured module: no number yet.
Sources: the three JSON files above, `study_bins.csv`, `study_holdouts.csv`.*

![Closed-loop group voltage against the identified model](figures/accuracy/acc_pack_consistency_overlay.png)

*Figure 10. The consistency test of the first table row: group 1 of the closed-loop 3S4P pack
(blue) and the `ecm_simulate` replay of the identified S5 model (orange dashes) lie on top of each
other over the -1C step, the rests, the +0.3C step and 300 s of WLTP. The lower panel shows the
difference in mV with a scale of 10^-4 (the title rounds it to 0.000). Source:
`runs/plant_rc_consistency/consistency_overlay.png`, drawn by the consistency test rerun of
2026-11-06 on the current S5 file (`plant_file_sha256` 2c56cb6a... in `consistency.json`).*

### 4.3 An example of a virtual pack log (simulated, not measured)

![Simulated 3S4P pack logs](figures/accuracy/acc_virtual_pack_log_simulated.png)

*Figure 11. SIMULATED. Two virtual 3S4P pack logs (`plant.csv`), shown only to explain what the
virtual pack records; no measurement is compared here. (a) Suite run RUN-20261103-0002
(SCN-CL-COV-NSNP-SPREAD-01, latest suite; its `job.json` and `plant.csv` equal those of
RUN-20261102-0002 of the 2026-11-02 suite, `runs/_obsolete_prefix2_2026-11-02/`): stage S5, per-cell deviations drawn from the measured 25-cell spread
(capacity -0.50..+0.35 %, R0 -1.24..+2.05 %, RC -6.39..+4.99 %, tau -3.42..+0.35 %, `job.json`),
groups starting at SOC 0.976, 0.952 and 0.897, +0.3C charge (5.832 A). Group 1 starts above the
4.20 V threshold, the BMS trips over-voltage at 4.9 s and the charge current is zero from 5.0 s
(`suite_result.json`); the group voltages then drop by about 39.5 mV (group 1, computed from
`plant.csv` at 4.95 s and 5.00 s) and relax. These cells start outside the validated bin SOC
0.3-0.4, so these voltages are model predictions that are not validated there. (b) Test run
`parallel_group_equivalence/hetero_s6` (rerun of 2026-11-03, capacity deviations -5..+5 %; its
files were overwritten by the rerun of 2026-11-06, which gave the same summary numbers): stage
S6, every cell different, pack current -1C (-19.44 A), +0.5C (9.72 A) and -2C (-38.88 A) with
rests; the three series groups sit at different voltages because their cells start at different
SOC.*

### 4.4 The virtual module against a measured module (2026-11-30)

A measured module has been compared with the virtual one, once, by the protocol this section planned before:
criteria written down and committed before any module record was simulated, cell models fitted on cell-level data
only, the module record used only to compare, every result reported. The whole check, with what was read of the data
before the criteria were fixed and the two changes of the plan made before the first simulation, is in
[`module_blind_check.md`](module_blind_check.md).

Data: the Mendeley module data set (Piombo et al. 2024, doi 10.17632/zh58byr53c.2, CC BY 4.0): four LG M50T cells
in parallel, with the single-cell records of every cell. One record has the conditions of the platform's pack
(25 degC, no resistance between the cells, no aged cell); it is the primary one. The record with 3 mOhm between the
cells is secondary. The article names the "P" cells as the M50T; one record called "Unaged" holds the aged cell and
was left out with the other aged records (the lead's decision).

What the data turned out to be: the current the tester logs in the discharge is not the current through the cells
in seven of the nine records without the aged-cell folder (by 8 to 15 %, in either direction). The charge balance
shows it: by the tester's current the primary module would give 21.97 Ah and take 19.20 Ah back. The sum of the four
branch currents agrees with the charge balance within 1.8 % in every record and is the input of the check. The
primary module was discharged at about 0.66C, not at the 0.75C of the test plan.

Result for the primary record, SOC 0.1 to 0.9 of one discharge of 90 minutes:

| quantity | limit | four cell models identified per cell by the S5 rules | the platform's pack: shipped S5 with the deviations of the four cells |
|---|---|---|---|
| module voltage, RMSE | 20 mV | **36.8 mV: outside** | 45.3 mV: outside |
| module voltage, largest error | 50 mV | **103.2 mV: outside** | 133.6 mV: outside |
| every branch current, RMSE | 5 % of the mean branch current | **2.45 %: within** | 1.35 %: within |
| every branch current, largest error | 12.5 % | **7.50 %: within** | 4.58 %: within |
| closer to the measurement than the equal split | every cell | one cell of four: outside | two cells of four: outside |

The virtual module is too low between SOC 0.5 and 0.8 (up to 64 mV) and below 0.3 (103 mV at SOC 0.1); above SOC
0.8 and between 0.3 and 0.5 it is within 16 mV at every sample.

What the result is made of (looked at after the result; not part of the check): each cell model alone, driven by
the current its own cell carried, is off in the same places by the same amounts (RMSE 25.7 to 43.8 mV for the four
cells, 36.8 mV for the group). So the error is that of the cell model under a long constant discharge, and the
equations that join the cells add none of their own. The part that carries it is the second, slow RC pair, which is
identified from rests after pulses of 6 minutes and holds too much between SOC 0.5 and 0.8, and the OCV table below
SOC 0.3. Both are the weak places section 5.2 already names for the shipped S5 (the bins [0.5, 0.7) and the low
SOC).

The branch currents of four similar cells are equal within 2 %, which is also the accuracy of the sensors. The model
is within 2.5 % of the measurement, and a statement that it reproduces the sharing better than "equal" cannot be
made from this record. In the secondary record, where a resistance between the cells makes the sharing unequal by up
to 15 %, a ladder model is closer than the equal split in three of four cells without being within the limit; that
record is outside in every quantity under the assumption that was counted, and the article does not say where its
resistors sit (`module_blind_check.md`, section 10.3).

**What can be said:** the virtual module was compared with one measured parallel module by criteria fixed in
advance; its voltage is outside those criteria over a full discharge, because of the cell model; its branch currents
are within them. **What cannot be said:** that the virtual module or pack is validated against a measured module,
or anything about a series connection, temperature differences between cells, other temperatures or aged cells.

## 5. Current accuracy statement

### 5.1 What can be claimed where

| claim | where it holds | number | evidence | status |
|---|---|---|---|---|
| cell voltage of the shipped S5 within 20 mV RMSE / 50 mV max | SOC 0.3-0.4, -1.4979..+0.5088 C per cell, 25 degC, beginning of life | all 10 counted hold-outs pass; worst RMSE 18.39 mV, worst max 36.65 mV | `study_bins.csv`, `validity_maps.json` | **validated** (strict per-bin rule) |
| cell voltage of S6 (not shipped) | SOC 0.2-0.3, -1.4973..+0.5094 C, 25 degC | all 10 pass; worst 19.29 / 32.17 mV | `study_bins.csv`, `validity_maps.json` | validated, not used by default |
| S5 on the primary hold-out H1 | 0.5C pulses at 25 degC, SOC 0.1-0.9 | 19.18 / 47.11 mV | `study_holdouts.csv` | meets the criteria for this record only |
| S5 on all counted hold-outs | 25 degC | passes 4 of 14 (H1, H2, H6, H7) | `study_holdouts.csv` | no general whole-record claim |
| capacity | 4 other beginning-of-life cells (Expt 4 B, D, E, F; their RPT0 C/10 capacity) | +0.08..+0.29 % | `study_holdouts.csv` | within 3 % |
| cell voltage in other SOC bins | outside SOC 0.3-0.4 | e.g. S5 in [0.9, 1.0]: 11 of 14 counted fail | `study_bins.csv` | not validated: outcome claims INCONCLUSIVE |
| low SOC | SOC [0, 0.1) | S5 fails all 10 counted hold-outs assessed there; max \|error\| 63.16..383.85 mV (227.10 mV on H1) | `study_bins.csv` | not validated, known weak |
| other temperatures | 10 and 40 degC | H8 (10 degC) fails every stage (best S6 27.99 / 68.85 mV); H9 (40 degC) passes S2-S6, one record, not counted | `study_holdouts.csv` | not validated |
| aged cells | after 78 cycles | H3 fails every stage; capacity +4.38 % | `study_holdouts.csv` | not validated |
| Simscape pack = identified cell model | 3S4P; 1 or 2 RC pairs; with or without hysteresis; identical or heterogeneous cells | <= 0.0015 mV | `consistency.json`, `equivalence.json`, `summary.json` | **verified** (numerical fidelity) |
| current sharing in a parallel group, as modelled (no inter-cell resistance) | heterogeneous 3S4P | 0.0003 mV vs an independent solver with the same assumptions; equal split would be 67.92 mV off | `summary.json` | verified against an independent solver, **not against measurement** |
| virtual module vs a measured module: voltage | one module of four M50T cells in parallel, 25 degC, one discharge at 0.66C, SOC 0.1-0.9 | cell models per cell by the S5 rules: 36.8 mV RMSE / 103.2 mV max; the platform's pack with the shipped S5: 45.3 / 133.6 mV (limits 20 / 50) | `docs/module_blind_check.md` 10.2 | **outside the criteria** (fixed before the result); the error is that of the cell model (section 4.4) |
| virtual module vs a measured module: branch currents | the same record | every cell within 2.45 % RMSE and 7.50 % max of the mean branch current (limits 5 / 12.5); closer than the equal split in one cell of four | `docs/module_blind_check.md` 10.2 | within the criterion on the size of the error; nothing shown beyond the equal split |
| a series connection, temperature differences between cells, a whole pack vs a measurement | - | none | - | **not validated** |
| cell-to-cell spread used by the pack | 25 Imperial beginning-of-life cells | capacity 0.387 %, R0 1.582 %, RC 2.356 %, tau 2.076 % (1 sigma) | `engine/plant/m50t_spread.json` | measured statistics |

File paths in this table: `study_*.csv` and `validity_maps.json` are in
`runs/ident_m50t_cellD/`; `consistency.json`, `equivalence.json` and `summary.json` are in
`runs/plant_rc_consistency/`, `runs/ecm_simscape_equivalence/` and
`runs/parallel_group_equivalence/`.

### 5.2 Limitations

- **One validated SOC bin.** The shipped S5 is validated only in SOC 0.3-0.4 at 25 degC (S6, not
  shipped, only in SOC 0.2-0.3). Most closed-loop outcome claims are therefore INCONCLUSIVE: in
  the latest suite (2026-11-03, the same as on 2026-11-02) 6 of the 7 outcome-bound checks are
  (SCN-CL-COV-SAFE-01, SCN-CL-CUV-SAFE-01 and SCN-CL-OCC-VALIDITY-DEMO-01 outside the S5 map;
  SCN-COV-CL-301, SCN-OCD-CL-302 and SCN-COV-CL-303 on the S3 example plant, whose map is empty).
  Only the in-bin positive control SCN-CL-OCD-VALIDITY-INSIDE-01 is judged (section 3.9).
- **25 degC only.** No temperature dependence: the plant file has a temperature axis, but the
  25 degC column is copied to 0 and 45 degC. H8 at 10 degC fails every stage; H9 at 40 degC passes
  several stages but is not counted. No thermal model.
- **Ageing.** Everything is identified at beginning of life. H3, the same cell after 78 cycles,
  fails every stage, and its capacity is 4.19 % lower.
- **Hysteresis rate from full reversals only.** Both fitting records reverse at the SOC ends; no
  fitting record reverses in mid-SOC. H5 (a partial reversal at SOC 0.77) fails S6 with an RMSE of
  31.52 mV (criterion 20 mV). The
  one-state model has no minor loops, the instantaneous term is fixed at 0, and the start state
  is +1 unless a job sets it.
- **One identification cell.** All parameters come from Expt 5 cell D; the other cells (Expt 4,
  Oxford, the 25-cell spread) show how far other cells are from it.
- **Oxford cell type.** The shipped stage depends on counting Oxford cell 0036 (rule 4): with no
  Oxford cell counted S6 would ship with 3 bins; with all three counted no bin would be validated.
  The counted cell is the worst-fitting one.
- **Low SOC.** The bin [0, 0.1) fails for every stage (pseudo-OCV below about 5 % SOC, RC tables
  flat below SOC 0.0136); the full drive cycles fail on their maximum near SOC 0.1.
- **Mid-SOC dynamics of S5/S6.** Both fail H1 and H2 in [0.5, 0.7) where S3 passes H1.
- **Long constant discharge.** On the one measured module (section 4.4) the cell model is up to
  64 mV too low between SOC 0.5 and 0.8 and increasingly too low below 0.3 over a discharge of 90
  minutes: the slow RC pair comes from rests after short pulses and holds too much there.
- **Pack.** One measured parallel module compared, outside the voltage criteria (section 4.4); no
  series connection compared; no resistance between parallel cells; no thermal
  coupling; no OCV spread between cells; spread from Imperial cells at beginning of life only.

## 6. Sources

Data (CC BY 4.0; the results above are derived from these data sets; licence text
https://creativecommons.org/licenses/by/4.0/; citation strings as in `docs/references.md`):
- Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: "Lithium-ion
  battery degradation: measuring rapid loss of active silicon in silicon-graphite composite
  electrodes" [data set]. Zenodo. https://doi.org/10.5281/zenodo.7235858. Licence CC BY 4.0.
  Paper: ACS Applied Energy Materials 5 (2022) 13367-13376, doi 10.1021/acsaem.2c02047.
- Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: "Lithium-ion
  battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells"
  [data set]. Zenodo. https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0. Paper: Journal of
  Power Sources 603 (2024) 234185, doi 10.1016/j.jpowsour.2024.234185.
- Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin:
  physics-informed neural networks solving the Single Particle Model with Electrolyte [data set].
  Zenodo. https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0 (only the measured data is
  used).
- Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E. (2020).
  Experimental data for "Development of Experimental Techniques for Parameterization of
  Multi-scale Lithium-ion Battery Models" [data set]. Zenodo. https://doi.org/10.5281/zenodo.4032561.
  Licence CC BY 4.0 (rule-4 reference only, never fitted).
- Piombo G. et al. (2024), Data in Brief; Mendeley Data https://doi.org/10.17632/zh58byr53c.2,
  CC BY 4.0 (the module check of section 4.4).

Files (repository-relative; `runs/` is regenerated as described in `docs/identification_m50t.md`
section 6):
- Cell model, current state: `runs/ident_m50t_cellD/` (`study.json`, `study.csv`,
  `study_holdouts.csv`, `study_regions.csv`, `study_bins.csv`, `validity_maps.json`,
  `shipped_stage.json`, `checks.json`, `oxford_cell_type.json`, `provenance.json`, `README.md`,
  `envelope_s3.json`, `study_overlay*.png`, `logs/test_ident_synthetic_v2.log`); plant files
  `engine/plant/m50t_s1..s6.json`, `shipped_stage.json`, `m50t_spread.json`.
- Earlier states: `runs/ident_m50t_cellD/before_2026-11-02/`, `before_v2_2026-11-02/`,
  `method_corrections/no_rc_corrections/`, `method_corrections/saturation_only/`; commits f298a17
  and e1db124.
- Spread: `runs/ident_m50t_spread/` (`spread.json`, `spread.csv`, `spread_v2.log`,
  `spread_hist.png`).
- Pack: `runs/plant_rc_consistency/consistency.json` and `consistency_overlay.png`,
  `runs/ecm_simscape_equivalence/equivalence.json`, `runs/parallel_group_equivalence/summary.json`
  and `hetero_s6/`; test headers in `engine/tests/test_plant_rc_consistency.m`,
  `test_ecm_simscape_equivalence.m`, `test_parallel_group_equivalence.m`.
- Closed loop: latest suite `runs/SUITE-B-20261103-164352/suite_result.json` and
  `runs/RUN-20261103-0002/`; earlier suites `runs/_obsolete_prefix2_2026-11-02/SUITE-B-20261102-182412/`
  (S5, 2026-11-02) and `runs/_obsolete_S3v1_2026-11-02/SUITE-B-20261102-062357/` (S3 with the v1
  union box).
- Narrative and rules: `docs/identification_m50t.md`, `docs/architecture.md`,
  `docs/data_sources.md`, `docs/data_manifest.yaml`, `docs/references.md`.
