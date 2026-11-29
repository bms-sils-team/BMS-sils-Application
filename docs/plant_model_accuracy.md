# Accuracy of the virtual M50T cell and pack models against public measurements: history, improvements, current state

## 요약 (한국어)

- 이 문서는 LG INR21700-M50T 가상 셀(Simscape 등가회로 모델)과 가상 직/병렬 팩이 Zenodo 공개 측정 기록(참값)과 얼마나 일치하는지, 어떤 순서로 개선했는지, 지금 무엇을 어디까지 주장할 수 있는지를 기록합니다.
- 정확도는 모델 제작에 쓰지 않은 측정 기록 27개(hold-out H1-H27)로만 판단합니다. 기준: SOC 0.1-0.9 구간 전압 RMSE <= 20 mV, 최대 오차 <= 50 mV, 독립 기준이 있으면 용량 오차 <= 3 %.
- 주 hold-out H1의 RMSE: 데이터시트만 쓴 S0 347.03 mV → C/10 OCV를 더한 S1 37.05 mV → RC 1쌍 S3 14.37 mV(처음 통과) → RC 2쌍 S5 19.18 mV(최대 47.11 mV, 통과; 2026-11-30까지 출하 모델) → 식별 규칙 두 가지를 바꾼 **출하 모델 S7 9.13 mV(최대 23.19 mV, 통과)**.
- 개선 이력: 1차 방법 보정(R1 펄스 시간 포화 보정, RC를 이완 SOC에 배치)으로 S3 H1 17.87 → 16.17 mV, 모델 v2 저SOC 처리로 14.37 mV(SOC 0의 R1 191.7 → 63.5 mΩ), 히스테리시스 S6로 충전 기록 H4 41.29 → 8.52 mV, H10 50.36 → 8.60 mV. 반면 S6는 H1 최대 오차(52.03 mV)와 H5(31.52 mV)에서 나빠졌습니다. 2026-11-30에 추가한 S7은 S5와 같은 데이터에서 느린 RC 쌍의 시정수를 펄스 길이 이하로 묶고 OCV 표를 휴지 끝 실측 전압에 맞춘 단계로, H1 19.18 → 9.13 mV, 0.5C 방전 H2 19.62 → 10.00 mV가 됐습니다. 반면 충전 기록은 나빠졌습니다(H4 20.61 → 32.38 mV, H10 16.17 → 27.01 mV).
- 느슨한 합집합 박스 대신 SOC 구간별 엄격 규칙을 적용하자 이전 출하 모델 S3의 검증 영역은 SOC 0.10-1.00 박스에서 0개 구간이 되었습니다. 지금 출하 모델 S7은 SOC 0.3-0.5 두 구간만 검증되었습니다(25 °C, 셀당 -1.50~+0.51 C, 두 구간 최악 RMSE 18.39 mV / 최대 32.13 mV). 2026-11-30까지 출하한 S5는 SOC 0.3-0.4 한 구간(최악 18.39 / 36.65 mV), 출하하지 않은 S6는 SOC 0.2-0.3 한 구간입니다.
- 가상 3S4P 팩이 같은 셀 모델을 0.0015 mV 이내로 재현한다는 수치적 일치가 검증되었습니다(출하 S7 파일로는 0.0004 mV; 셀이 모두 다른 병렬 그룹도 같은 가정의 독립 계산과 0.0003 mV, 전류를 균등 분배한다고 가정하면 67.92 mV 차이). 이것은 팩이 셀 모델을 맞게 계산한다는 뜻이고, 실측과의 비교는 아래 모듈 비교가 전부입니다.
- **가상 병렬 모듈을 실측 모듈과 비교했습니다(2026-11-30, `module_blind_check.md`).** M50T 셀 4개를 병렬로 묶은 공개 모듈의 25 °C 방전 기록입니다. **1차(기준을 먼저 고정한 블라인드 비교)**: S5 규칙으로 만든 셀 모델로는 **모듈 전압이 기준 밖**이었습니다(SOC 0.1-0.9 RMSE 36.8 mV / 최대 103.2 mV, 기준 20 / 50 mV; 출하 S5로 만든 플랫폼 팩은 45.3 / 133.6 mV). 셀별 전류는 기준 안이었습니다(셀마다 RMSE 2.45 % 이하, 최대 7.5 % 이하). 오차는 병렬 계산이 아니라 셀 모델에서 왔습니다(셀 하나를 실제 흐른 전류로 돌려도 같은 오차). **2차(셀 식별 규칙 두 가지를 바꾼 뒤)**: 같은 주 기록에서 17.0 / 47.8 mV(기준 안)가 됐지만, 이 기록은 결과를 이미 본 것이라 블라인드가 아닙니다. 독립된 근거는 한 번도 시뮬레이션하지 않았던 기록(노화 셀 한 개가 든 0 mΩ 모듈)으로, 옛 규칙과 새 규칙을 둘 다 처음 돌렸습니다: 옛 규칙 36.6 / 90.1 mV(기준 밖), 새 규칙 **13.2 / 31.1 mV(기준 안)**. 출하 S7과 셀별 편차로 만든 플랫폼 팩은 주 기록에서 17.2 / 50.6 mV(최대 오차가 기준을 0.6 mV 넘음), 셀 네 개를 같게 두면 15.5 / 42.9 mV입니다. 1 mΩ 기록(0.75C)은 22.5 / 71.8 mV로 기준 밖입니다. 말할 수 있는 범위는 병렬 모듈 한 종류, 25 °C, 방전, 한 실험실까지이고, 직렬 연결, 셀 사이 온도 차, 충전, SOC 0.1 아래에 대해서는 말할 수 없습니다.
- 한계: 25 °C만, 노화 미반영, 식별에 쓴 셀 1개, 충전 방향은 S7에서 나빠짐(히스테리시스 없음), SOC 0.2 아래는 검증된 구간 없음, 히스테리시스 속도(S6)는 완전 반전 기록에서만 식별, Oxford 셀 종류 판정에 따라 출하 결과가 달라짐.

## About this report

This report answers three questions about the LG INR21700-M50T plant of this platform:
how close the virtual cell and the virtual pack are to measured ("true") logs from public data
sets, how the accuracy was improved step by step, and what can be claimed today. It is written
for students. The full technical record of the identification is `docs/identification_m50t.md`;
the companion `docs/cell_modeling_data_guide.md` turns the lessons into a data checklist for the
next cell type.

How to read the numbers:
- Status 2026-11-30. Cell-model numbers are those of the study in `runs/ident_m50t_cellD/` as
  regenerated on 2026-11-30 with an eighth stage, S7 (`study.json` `created_utc`
  2026-11-29T17:51:45Z, `provenance.json` 2026-11-29T17:48:45Z). S7 is the shipped stage since
  then; S5 was shipped before (section 3.11). The regeneration changed no number of S0..S6: the
  plant files `m50t_s1.json` .. `m50t_s6.json` and `m50t_spread.json` kept their bytes, and the
  S0..S6 cells of the tables of sections 2.2, 2.4 and 2.5 were compared with the new outputs
  before S7 was added to them. The figures were not redrawn: where a figure shows the stages
  S0..S6 only, its caption says so.
- The regeneration before that one, of 2026-11-03 (`study.json` `created_utc`
  2026-11-03T06:18:42Z, `provenance.json` 2026-11-03T06:15:46Z), was
  without any numeric change: `study_*.csv`, `validity_maps.json` and `checks.json` are
  byte-identical to the v2 study of 2026-11-02 (`created_utc` 2026-11-02T08:11:50Z); `study.json`
  and `provenance.json` differ only in `created_utc`, the folder's `README.md` only in its header
  time and its shipped-stage line, the overlays only in their PNG creation time, and the plant
  files only in `identified_from` (the Chen 2020 DOI moved from `holdout_dataset_dois` to
  `reference_dataset_dois`) and the wording of `shipped_stage.json` `basis` (compared for this
  report with copies saved before the regeneration). Earlier numbers
  come from the saved earlier states named in section 3. All times are UTC as written in the
  files.
- Closed-loop suites: every suite result cited in this report ran on S5 or on S3, the shipped
  stage of its time (2026-11-01 to 2026-11-03). No closed-loop suite on S7 is quoted here.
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
  same 14 verdicts and the same measured value in every check (compared for this report). The S5
  and S6 files still have these bytes. On 2026-11-30 the consistency test was run again on the
  shipped S7 file (`plant_file_sha256` fa08fa91... in the `consistency.json` of that run; section
  4.2); Figure 10 is still the overlay of the S5 run of 2026-11-06.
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
| stage S0..S7 | a cell model built from a given amount of measured data; S7 uses the data of S5 with two changed identification rules (section 2.1) |
| hold-out | a measured record never used to build the model; only hold-outs judge accuracy |
| SOC, model SOC | state of charge, 0 (empty) to 1 (full); "model SOC" is counted by the model from the record's start SOC with the model capacity |
| core window | model SOC 0.1 to 0.9, where the whole-record metrics are computed |
| RMSE, max \|error\| | root-mean-square and largest absolute difference between simulated and measured terminal voltage, in mV |
| counted | a hold-out allowed to decide where a model is validated (section 1.2) |
| validated bin | a 0.1-wide SOC bin in which every counted hold-out with at least 60 s of samples there passes, and at least one has (section 1.2) |
| shipped stage | the stage the closed loop uses by default (`engine/plant/shipped_stage.json`): S7 since 2026-11-30, S5 before |
| C-rate | current divided by the cell capacity, + charge / - discharge (for S5 and S7, 1C = 4.86 A per cell) |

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
| 25-pulse GITT at 0.5C: median pulse 288.2 s, 1 h rests; the 25th pulse is cut to 43.9 s by the 2.5 V limit | R0(SOC) from the voltage step at each pulse onset; RC pairs from the relaxation in the rests; for S7 also the rested voltage at the end of each rest | S2 (R0), S3 (one RC pair, first 10 min of each rest), S5 (two RC pairs, whole rest up to 3600 s), S7 (the fit of S5 with the slow time constant bounded by the pulse duration; the rested voltages anchor its OCV) |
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
  fitting. S7 reads the fitting range of the 25-pulse GITT file and the C/10 discharge, the
  records of S5, and nothing else.
- **Method self-test on synthetic data** with known parameters
  (`runs/ident_m50t_cellD/logs/test_ident_synthetic_v2.log`): the two-pair fit recovers R1, R2,
  tau1, tau2 within 0.82, 4.87, 1.56 and 6.27 %; the hysteresis fit recovers the rate within
  -11.7 % (52.99 for a true 60) and Mmax within 0.29 mV.
- **Data processing check.** On all 25 beginning-of-life cells the extraction reproduces the data
  set authors' own extracted values: capacity within 0.0004 % and the 0.1 s resistance R0 within
  0.21 % (largest absolute values of the columns `capacity_dev_pct` and `r0_dev_pct` of
  `runs/ident_m50t_spread/spread.csv`).

## 2. The virtual single cell against the measured logs

### 2.1 The stages S0..S7

| stage | data added | model | capacity [Ah] |
|---|---|---|---|
| S0 | datasheet only | linear OCV + one R0 | 5.0000 |
| S1 | + one C/10 discharge | OCV(SOC) table + one R0 | 4.8600 |
| S2 | + GITT pulse steps | + R0(SOC) table | 4.8600 |
| S3 | + GITT relaxation, first 10 min of each rest | + one RC pair (R1, tau1)(SOC) | 4.8600 |
| S4 | + 0.3C CC-CV charge (IR-corrected) | S3 with a charge/discharge-averaged OCV | 4.8436 |
| S5 | + GITT relaxation, whole rest (<= 3600 s) | two RC pairs (R1, tau1, R2, tau2)(SOC), tau2 > 3 tau1 | 4.8600 |
| S6 | + hysteresis from the C/10 discharge and the 0.3C charge | S5 + one-state OCV hysteresis (Simscape `oneStateModel`, instantaneous term 0) | 4.8600 |
| S7 (2026-11-30) | no new record: the records of S5 read by two changed rules | the structure of S5 with tau2 <= the duration of the pulse before the rest, and an OCV that goes through the rested voltages at the end of the GITT rests; capacity, SOC grid and R0 of S5; no hysteresis (S7 does not build on S6) | 4.8600 |

Sources: `runs/ident_m50t_cellD/study.csv`, `docs/identification_m50t.md` section 1. Values at
50 % SOC: S3 R0 26.30 mOhm, R1 16.43 mOhm, tau1 81.0 s; S5 R1 15.03 mOhm, tau1 64.6 s,
R2 8.98 mOhm, tau2 631 s; S6 hysteresis amplitude Mmax 18.7 mV (charge and discharge branches lie
+/- Mmax around a centre OCV) and rate 44.53; S7 R1 12.64 mOhm, tau1 43.9 s, R2 9.95 mOhm, tau2
288 s (`runs/ident_m50t_cellD/README.md`, `checks.json`, `engine/plant/m50t_s7.json`). Section
3.11 says why S7 was added and what its two rules are.

### 2.2 Primary hold-out H1

![Core-SOC RMSE and max error of stages S0..S6 on H1](figures/accuracy/acc_h1_error_by_stage.png)

*Figure 1. H1 (5-pulse GITT of cell D) error of each stage inside SOC 0.1-0.9. Left: RMSE with
the 20 mV line; right: max |error| with the 50 mV line. Blue bars are stages that pass H1 (both
bars under their line): S3 and S5. S0 is off scale. S6 has the second-lowest RMSE of the stages
drawn but fails on its maximum (52.03 mV). The figure shows the state before S7: S7 (9.13 /
23.19 mV, pass) is not drawn. Source: `runs/ident_m50t_cellD/study_holdouts.csv`.*

| stage | core RMSE [mV] | core max [mV] | ends max [mV] | H1 result |
|---|---|---|---|---|
| S0 | 347.03 | 603.70 | 445.23 | fail |
| S1 | 37.05 | 55.20 | 268.61 | fail |
| S2 | 33.99 | 51.49 | 268.61 | fail |
| S3 | 14.37 | 30.71 | 243.25 | **pass** (first stage to pass) |
| S4 | 31.29 | 82.65 | 214.46 | fail |
| S5 | 19.18 | 47.11 | 227.10 | **pass** (shipped until 2026-11-30) |
| S6 | 15.66 | 52.03 | 127.77 | fail (max at model SOC 0.588) |
| S7 | 9.13 | 23.19 | 96.10 | **pass** (shipped stage) |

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
reported separately as "ends max". The figure shows the state before S7 (S0..S6). S7 anchors its
OCV on the rested voltages and has the smallest ends max, 96.10 mV. Source: the
`runs/ident_m50t_cellD/study_overlay.png` of the study of 2026-11-03; the regeneration of
2026-11-30 wrote a new one that also draws S7, and this copy was not replaced.*

### 2.3 A drive cycle: H11, WLTP down to 2.5 V

![Measured and simulated voltage of H11 for every stage](figures/accuracy/acc_overlay_h11_wltp.png)

*Figure 3. The virtual single-cell log against the true log, H11: WLTP drive cycles from full
charge to the 2.5 V cut-off (25,195 s, about 7 h), Imperial Expt 4 cell D at 25 degC; this cell
was never used for fitting. S1-S6 track the fast voltage swings of the drive cycle; S0 drifts
several hundred mV below the measurement (core max 566.41 mV, `study_holdouts.csv`). The errors
of S1-S6 stay mostly inside +/-50 mV and grow steeply only near the end of the discharge. The
figure shows the state before S7 (S0..S6); the numbers of S7 are in the paragraph below. Source:
the `runs/ident_m50t_cellD/study_overlay_11.png` of the study of 2026-11-03.*

Reading H11 bin by bin (`runs/ident_m50t_cellD/study_bins.csv`): the core RMSE of S3, S5, S6 and
S7 is under 20 mV (14.06, 18.09, 13.04 and 17.53 mV), yet H11 fails, because the core maximum
(94.23, 82.13, 94.58 and 100.29 mV) sits at model SOC 0.10-0.105, the low edge of the core window
(`study_regions.csv`). From SOC 0.2 upward the per-bin maximum (max criterion only) is at most
33.76 mV (S3), 38.97 mV (S5), 31.30 mV (S6) and 29.30 mV (S7); in [0.1, 0.2) it is 94.23 / 82.13 /
94.58 / 100.29 mV and below 0.1 it is 243.47 / 200.69 / 292.53 / 316.17 mV. H12 (cell E) shows the
same pattern: core maximum 94.52 / 80.07 / 93.45 / 91.83 mV at model SOC 0.1005 (S7: 0.106), at
most 38.01 mV from SOC 0.2 upward. On these long drive cycles S3, S6 and S7 pass every bin from
SOC 0.2 upward, so their whole-record failure comes only from the last 10-20 % of SOC. S5, shipped
until 2026-11-30, also fails [0.2, 0.3) (RMSE 21.41 mV on H11, 20.30 mV on H12) and [0.9, 1.0]
(27.65 / 27.51 mV) on the RMSE criterion. For the shipped S7 the largest per-bin RMSE from SOC 0.2
upward is 13.00 mV on H11 and 12.12 mV on H12 (S3: 13.83 and 13.10 mV, S6: 14.99 and 13.91 mV, S5:
27.65 and 27.51 mV). Below SOC 0.2 S7 is the furthest away of the four: in [0.1, 0.2) its RMSE is
43.02 mV on H11 and 39.49 mV on H12, where S5 has 28.23 and 24.94 mV (`study_bins.csv`). Other
records fail elsewhere too (section 2.5).

### 2.4 Every hold-out

RMSE / max |error| in mV inside SOC 0.1-0.9; **bold** = pass (all applicable criteria). Source:
`runs/ident_m50t_cellD/study_holdouts.csv` (the same values as `docs/identification_m50t.md`
section 3.5).

| hold-out | record | counted | S0 | S1 | S2 | S3 | S4 | S5 | S6 | S7 |
|---|---|---|---|---|---|---|---|---|---|---|
| H1 | 5-pulse GITT 0.5C, Expt 5 cell D (**primary**) | yes | 347.03 / 603.70 | 37.05 / 55.20 | 33.99 / 51.49 | **14.37 / 30.71** | 31.29 / 82.65 | **19.18 / 47.11** | 15.66 / 52.03 | **9.13 / 23.19** |
| H2 | 0.5C discharge, Expt 5 cell D | yes | 321.56 / 513.49 | 44.56 / 59.05 | 40.59 / 55.02 | 20.35 / 32.90 | 38.88 / 78.30 | **19.62 / 41.85** | 20.93 / 44.52 | **10.00 / 19.70** |
| H3 | hybrid CC-pulse 0.5C, cell D after 78 cycles | no (aged) | 287.20 / 476.40 | 74.23 / 214.12 | 69.87 / 203.45 | 49.06 / 165.08 | 70.10 / 238.19 | 38.96 / 139.97 | 33.56 / 139.36 | 42.80 / 167.58 |
| H4 | 0.3C CC-CV partial charge + 7260 s rest, Expt 5 cell D | yes | 169.80 / 184.95 | 93.47 / 103.44 | 91.42 / 101.14 | 41.29 / 51.47 | 24.34 / 32.89 | 20.61 / 28.81 | **8.52 / 11.21** | 32.38 / 43.32 |
| H5 | 0.3C CC charge after a WLTP discharge, Expt 4 cell D | yes (S0: no) | 152.85 / 180.86 | 56.96 / 64.50 | 55.03 / 62.28 | **7.83 / 31.26** | **17.47 / 47.46** | 26.44 / 47.41 | 31.52 / 38.66 | **15.33 / 39.24** |
| H6 | WLTP drive cycle from full, Expt 4 cell D | yes (S0: no) | 88.85 / 124.54 | 22.82 / 61.09 | 21.21 / 55.84 | **10.23 / 33.53** | 23.84 / 49.95 | **19.68 / 37.34** | **9.34 / 26.42** | **8.79 / 25.12** |
| H7 | WLTP drive cycle from full, Expt 4 cell E | yes (S0: no) | 89.14 / 124.89 | 22.75 / 60.40 | 21.15 / 55.14 | **10.00 / 33.07** | 23.47 / 49.48 | **19.31 / 37.10** | **9.08 / 26.18** | **8.50 / 24.88** |
| H8 | WLTP at 10 degC, Expt 4 cell B | no (10 degC) | 76.42 / 117.31 | 37.40 / 106.62 | 35.20 / 99.53 | 28.77 / 77.29 | 43.03 / 93.70 | 38.83 / 81.73 | 27.99 / 68.85 | 27.78 / 65.32 |
| H9 | WLTP at 40 degC, Expt 4 cell F | no (40 degC) | 95.20 / 131.26 | 20.11 / 44.83 | **19.09 / 39.73** | **7.35 / 23.27** | **16.47 / 36.97** | **12.40 / 28.74** | **6.43 / 22.51** | **5.37 / 18.59** |
| H10 | 0.3C CC-CV full charge from 2.626 V, Expt 4 cell D | yes (S0: no) | 490.25 / 759.07 | 105.03 / 220.91 | 102.46 / 214.55 | 50.36 / 149.83 | 24.69 / 59.78 | 16.17 / 70.64 | **8.60 / 24.32** | 27.01 / 68.56 |
| H11 | WLTP to 2.5 V, Expt 4 cell D | yes (S0: no) | 356.08 / 566.41 | 20.99 / 140.78 | 19.03 / 115.81 | 14.06 / 94.23 | 35.03 / 167.89 | 18.09 / 82.13 | 13.04 / 94.58 | 17.53 / 100.29 |
| H12 | WLTP to 2.5 V, Expt 4 cell E | yes (S0: no) | 357.23 / 570.29 | 20.51 / 146.84 | 18.60 / 121.04 | 12.81 / 94.52 | 33.41 / 157.97 | 16.95 / 80.07 | 12.03 / 93.45 | 15.92 / 91.83 |
| H13 | Oxford cell 0036, A123 profile | yes | 281.59 / 475.43 | 87.50 / 250.55 | 80.66 / 228.92 | 39.38 / 153.24 | 58.93 / 225.55 | 34.61 / 107.10 | 38.50 / 114.39 | 32.28 / 139.50 |
| H14 | Oxford cell 0036, LG HG2 profile | yes | 319.17 / 526.45 | 49.20 / 212.44 | 45.52 / 191.51 | 34.73 / 154.53 | 55.63 / 221.77 | 33.39 / 131.27 | 31.03 / 138.62 | 35.48 / 159.54 |
| H15 | Oxford cell 0036, Panasonic 18650PF profile | yes | 345.88 / 558.44 | 25.99 / 149.83 | 24.52 / 133.04 | 24.15 / 120.58 | 43.40 / 193.70 | 26.79 / 112.89 | 23.82 / 122.88 | 28.63 / 136.06 |
| H16 | Oxford cell 0036, TU Berlin profile | yes | 307.98 / 506.39 | 54.99 / 231.79 | 50.80 / 209.95 | 34.71 / 166.15 | 55.14 / 242.12 | 31.53 / 138.64 | 30.36 / 143.42 | 32.77 / 161.98 |
| H17 | Oxford cell 0036, Uniform RW profile | yes | 283.34 / 488.78 | 79.11 / 244.81 | 72.80 / 217.30 | 36.59 / 157.43 | 56.63 / 234.87 | 32.13 / 115.31 | 35.59 / 120.00 | 30.40 / 146.56 |
| H18 | Oxford cell 0047, A123 | no (type uncertain) | 311.93 / 512.62 | 62.72 / 109.91 | 56.52 / 101.42 | **18.50 / 39.35** | 30.96 / 56.76 | 36.05 / 71.08 | 43.93 / 74.31 | **19.63 / 39.77** |
| H19 | Oxford cell 0047, LG HG2 | no (type uncertain) | 355.65 / 601.16 | 22.15 / 50.55 | 19.82 / 51.94 | **12.01 / 43.34** | **19.93 / 47.32** | 25.98 / 64.02 | 31.49 / 62.86 | **13.83 / 33.02** |
| H20 | Oxford cell 0047, 18650PF | no (type uncertain) | 380.94 / 616.94 | 22.65 / 91.60 | 23.57 / 89.36 | 16.10 / 73.98 | **11.25 / 31.69** | 17.06 / 76.30 | 19.70 / 59.38 | **12.06 / 37.99** |
| H21 | Oxford cell 0047, TU Berlin | no (type uncertain) | 341.96 / 556.70 | 27.07 / 58.00 | 23.61 / 52.34 | **12.09 / 41.68** | 23.66 / 63.09 | 25.23 / 58.00 | 31.17 / 64.51 | **12.96 / 29.85** |
| H22 | Oxford cell 0047, Uniform RW | no (type uncertain) | 314.23 / 528.92 | 55.14 / 87.07 | 49.53 / 80.51 | **17.77 / 43.54** | 30.14 / 62.20 | 35.70 / 79.13 | 43.15 / 78.87 | **19.88 / 44.71** |
| H23 | Oxford cell 0048, A123 | no (type uncertain) | 313.56 / 513.84 | 61.07 / 106.54 | 54.89 / 98.28 | **18.02 / 38.15** | 29.51 / 55.56 | 37.30 / 71.79 | 45.38 / 76.50 | 21.02 / 39.97 |
| H24 | Oxford cell 0048, LG HG2 | no (type uncertain) | 354.58 / 599.27 | 22.19 / 48.80 | **19.70 / 47.31** | **11.17 / 37.28** | 20.57 / 52.42 | 25.20 / 58.65 | 30.69 / 61.42 | **13.10 / 31.27** |
| H25 | Oxford cell 0048, 18650PF | no (type uncertain) | 376.96 / 608.20 | 19.38 / 64.46 | 20.16 / 62.90 | **12.22 / 48.98** | **13.55 / 42.65** | 13.92 / 55.55 | **16.19 / 44.59** | **8.55 / 21.78** |
| H26 | Oxford cell 0048, TU Berlin | no (type uncertain) | 341.37 / 555.44 | 27.16 / 55.61 | 23.63 / 51.23 | **11.69 / 38.55** | 23.93 / 67.28 | 24.82 / 56.79 | 30.81 / 61.85 | **12.61 / 27.19** |
| H27 | Oxford cell 0048, Uniform RW | no (type uncertain) | 315.12 / 529.47 | 54.15 / 85.38 | 48.54 / 78.69 | **17.33 / 42.82** | 29.20 / 59.19 | 36.40 / 78.81 | 43.99 / 79.35 | 20.63 / 44.58 |

Passes (counted ones in bold), from the same file:

| stage | passes | counted passes |
|---|---|---|
| S0, S1 | none | 0 of 8 (S0) / 0 of 14 (S1) |
| S2 | H9, H24 | 0 of 14 |
| S3 | **H1, H5, H6, H7**, H9, H18, H19, H21-H27 | 4 of 14 |
| S4 | **H5**, H9, H19, H20, H25 | 1 of 14 |
| S5 | **H1, H2, H6, H7**, H9 | 4 of 14 |
| S6 | **H4, H6, H7, H10**, H9, H25 | 4 of 14 |
| S7 | **H1, H2, H5, H6, H7**, H9, H18-H22, H24, H25, H26 | 5 of 14 |

Capacity, where an independent reference exists (`study_holdouts.csv`): S1-S3, S5, S6 and S7
(4.8600 Ah) are +0.08..+0.29 % from the Expt 4 cells' own C/10 capacities and +4.38 % from the
aged cell H3 (that is the ageing of the cell); S4 (4.8436 Ah) is -0.26..-0.05 % and +4.02 %; S0
(5.0 Ah) is +2.96..+3.18 % and +7.38 %.

![S3, S5 and S6 on every hold-out](figures/accuracy/acc_stage_comparison_holdouts.png)

*Figure 4. The three candidate stages of model v2 on every hold-out (S3 blue circles, S5 orange
squares, S6 green diamonds; markers of one row are offset vertically). A marker left of the line
meets that criterion. Upper block: the 14 counted hold-outs; lower block: hold-outs reported but
not counted. Each of S3, S5 and S6 passes 4 of the 14 counted hold-outs, but not the same 4. No
stage passes H11, H12 or the counted Oxford cell 0036 (H13-H17) on the max criterion. The figure
shows the state before S7: S7 is not drawn; it passes 5 of the 14 and fails H11-H17 on the max
criterion too (table above). Source: `runs/ident_m50t_cellD/study_holdouts.csv`.*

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
- **S6 (hysteresis):** the best stage on the charges H4 and H10 (8.52, 8.60 mV) and, until S7, on
  the 25 degC drive cycles H6 and H7 (9.34, 9.08 mV), but fails H1 on its maximum (52.03 mV) and
  the charge H5 (31.52 mV).
- **S7 (the data of S5, two rules changed; no hysteresis):** the best stage on the discharges of
  the fitted cell (H1 9.13 mV, H2 10.00 mV) and on H6 and H7 (8.79, 8.50 mV), about half the error
  of S5 on each, and H5 passes again (15.33 mV). It is worse than S5 on the charges H4 and H10
  (20.61 -> 32.38 mV, 16.17 -> 27.01 mV), where S6 is at 8.52 and 8.60 mV, and its largest error
  on H11-H17 is 11.8 to 32.4 mV above that of S5 (section 3.11).

### 2.5 Where each stage is validated: the per-SOC-bin view

A whole-record pass can hide a bad region, and a whole-record fail can hide a good one. The
per-bin rule (section 1.2) therefore decides where the model may be trusted.

![Validated SOC bins per stage](figures/accuracy/acc_validated_soc_bins.png)

*Figure 5. For each stage (rows) and SOC bin (columns): how many of the assessed counted
hold-outs pass in that bin ("passing / assessed"); darker = more pass. A bin is validated only
when all pass. Only two cells are validated: S5 in [0.3, 0.4) and S6 in [0.2, 0.3), each with 10
of 10. The bottom bin [0, 0.1) fails for every stage; S3, the shipped stage before model v2,
validates no bin (best: 12 of 13 in [0.7, 0.8), where only H10 fails). The figure shows the state
before S7 (rows S0..S6): S7 validates [0.3, 0.4) and [0.4, 0.5), each with 10 of 10 (last row of
the table below). Sources: `runs/ident_m50t_cellD/study_bins.csv`, `validity_maps.json`.*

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
| S7 | 0/10 | 2/10 | 9/10 | **10/10** | **10/10** | 9/10 | 7/10 | 12/13 | 12/14 | 12/14 |

| stage | validated bins (25 degC) | coverage | counted hold-outs assessed in the bin |
|---|---|---|---|
| S0-S4 | none | 0 | - |
| S5 (shipped until 2026-11-30) | SOC [0.3, 0.4), -1.4979..+0.5088 C | 0.20066968 | H1, H2, H10, H11, H12, H13-H17 |
| S6 | SOC [0.2, 0.3), -1.4973..+0.5094 C | 0.20066873 | H1, H2, H10, H11, H12, H13-H17 |
| S7 (shipped) | SOC [0.3, 0.4), -1.4979..+0.5088 C; SOC [0.4, 0.5), -1.4972..+0.5092 C | 0.40131016 | H1, H2, H10, H11, H12, H13-H17 in both bins |

Sources: `runs/ident_m50t_cellD/validity_maps.json`, `engine/plant/shipped_stage.json`. S7 is
shipped because its coverage is the largest: two validated bins against one. Until 2026-11-30 the
choice was between S5 and S6, and S5 was shipped because its coverage is larger in the sixth
significant digit. The extreme C-rates of all four validated bins come from the Oxford profiles of
cell 0036 (peak discharge -7.2796 A in H13, `docs/identification_m50t.md` section 3.6).

What keeps S7 from more: from SOC 0.2 upward one to three counted hold-outs fail in each of its
other bins, and in five of those six bins the failing records are charges (H10 in [0.2, 0.3) and
[0.5, 0.6), H5 in [0.7, 0.8), H4 and H10 in [0.8, 0.9) and [0.9, 1.0]); in [0.6, 0.7) H10, H13
and H17 fail. In [0.1, 0.2) eight of ten fail and in [0, 0.1) all ten
(`docs/identification_m50t.md` section 7.7).

How good is the model inside the validated bins? Computed from `study_bins.csv` (rows of the 10
counted hold-outs with >= 60 s in the bin): for S7 in [0.3, 0.4) the worst RMSE is 15.12 mV and
the worst max |error| 32.13 mV (both H10, the full charge); in [0.4, 0.5) they are 18.39 mV (H2,
the 0.5C discharge, 1.6 mV below the limit) and 29.82 mV (H10). For S5 in [0.3, 0.4) the worst
RMSE is 18.39 mV (H15) and the worst max |error| 36.65 mV (H11); for S6 in [0.2, 0.3) they are
19.29 mV and 32.17 mV (both H15).

## 3. Improvement history

### 3.1 Timeline

| when (UTC; rows marked "local" carry local dates of the team laptop, UTC+9) | state | saved in | details |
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
| 2026-11-29 and 2026-11-30 (local dates) | module check, first round: the virtual module against measured 1S4P modules, criteria fixed before the result; cell models by the rules of S5; module voltage outside the criteria (2) | `docs/module_blind_check.md` sections 1 to 10 | section 4.4 |
| 2026-11-30 (local date) | eight candidate identification rules scored on cell-level data; the selection rule, fixed before any number, takes the pair (`tau_pulse`, `rest`) (2) | `runs/rule_candidates/summary.json`; `docs/module_blind_check.md` section 12.8 | section 3.11 |
| 2026-11-30 (local date) | module check, second round with the selected rules (2) | `docs/module_blind_check.md` sections 12.9 and 12.10 | section 4.4 |
| 2026-11-29 17:51 (02:51 on 2026-11-30 local) | regeneration of the study with an eighth stage, S7 (the selected rules); rule 3 ships S7; no number of S0..S6 changed | `runs/ident_m50t_cellD/`, `engine/plant/` (commit ab2cc59) | section 3.11 |
| 2026-11-29 18:16 (03:16 on 2026-11-30 local) | consistency test rerun on the shipped S7 file | `runs/plant_rc_consistency/consistency.json` | section 4.2 |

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
v1 state saved at 00:10. (2) These three rows carry the dates `docs/module_blind_check.md` gives,
which are local dates of the team laptop (UTC+9); no clock time is quoted for them. The row of the
S7 study is the `created_utc` of `study.json` (02:51 on 2026-11-30 local time), the row after it
the file time of `consistency.json`.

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
and 0.7941 and returns to 89.9 s at 0.8353; likely cause, not tested in this round;
`docs/identification_m50t.md` section 3.9). The candidates of 2026-11-30 tested it: with the slow
time constant bounded by the pulse duration H1 and H2 pass in both bins (section 3.11).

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
24.15..39.38 mV) and passes 9 of the 10 records of the two uncertain cells; S7 fails the five as
well (28.63..35.48 mV) and passes 8 of the 10. (The record that the regeneration of 2026-11-30
read was computed again from the data on 2026-11-29, with the same values and the same decision;
`docs/identification_m50t.md` section 3.4.)

Sensitivity of the outcome to this one decision (`engine/plant/shipped_stage.json`,
`rule4_sensitivity`; reported, never applied). With the eight stages of 2026-11-30, and in the
last column with the stages S0..S6 as it stood until then:

| Oxford cells counted | shipped stage | validated bins of that stage | coverage | until 2026-11-30 (S0..S6) |
|---|---|---|---|---|
| 0036 (as decided) | S7 | [0.3, 0.4) at -1.4979..+0.5088 C; [0.4, 0.5) at -1.4972..+0.5092 C | 0.4013 | S5, [0.3, 0.4), 0.2007 |
| none | S6 | [0.2, 0.3), [0.3, 0.4), [0.4, 0.5) at about -1.319..+0.483 C | 0.5405 (S7: 0.3603) | S6, the same three bins, 0.5405 |
| all three | S7 | [0.4, 0.5) at -1.4973..+0.5092 C | 0.2006 | S3 (fallback, empty map), 0 |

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
(blue), S6 one bin (grey, not shipped). The figure shows the state before S7: the stage shipped
since 2026-11-30, S7, has two bins, SOC 0.3-0.5 (section 2.5). Sources:
`before_2026-11-02/plant_m50t_s3.json`, `before_v2_2026-11-02/plant_m50t_s3.json`, and
`engine/plant/shipped_stage.json` as it was on 2026-11-03.*

**Why.** The union box claimed SOC 0.10-1.00 for S3 while most counted hold-outs failed in the
core, and its C-rate bounds (-1.3193..+0.4825 C) came only from drive-cycle samples high in SOC:
the H6/H7 core passes, which stay above about SOC 0.77, and the H11/H12 top region (section 8 of
`docs/identification_m50t.md` at commit e1db124; passing pairs in `basis` of
`before_v2_2026-11-02/plant_m50t_s3.json`).

**Consequence for the model.** Under the strict rule S3 has no validated bin; applied to the v2
results the old union rule (which has no cell-type criterion, so the passing records of the two
uncertain Oxford cells count too) would even have given S3 SOC 0.00-1.00 at -1.4979..+0.5091 C
(`runs/ident_m50t_cellD/envelope_s3.json`, kept only as `validity.legacy_union_box`). The shipped
stage became S5 with the single bin SOC [0.3, 0.4); since 2026-11-30 it is S7 with the two bins
SOC [0.3, 0.5) (section 3.11).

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
was not shown to be good. One validated bin is narrow, and so are the two of S7.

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
(the suite sets `ocv_pct` 0, `docs/architecture.md`). The RC and tau spreads are those of the free
two-pair fit, the rule of S5; they were not identified again with the rules of S7.

### 3.11 Stage S7: two identification rules changed after the module check (2026-11-30)

**Why.** The comparison with measured 1S4P modules (section 4.4) showed that a cell model built by
the rules of S5 is too low over a long constant discharge: 36.8 mV RMSE and 103.2 mV at most on the
module voltage in SOC 0.1-0.9, with the error between SOC 0.5 and 0.8 and below 0.3
(`docs/module_blind_check.md` sections 10.2 and 10.3). Two rules were behind it. The slow RC pair
is read from the rest after a 288 s pulse and scaled up for the shortness of the pulse; with a
time constant several times the pulse that factor is up to 6.37, and what it multiplies was never
in the data (at SOC 0.65 the S5 table holds R2 = 54.14 mOhm with tau2 = 1237 s). And the OCV table
is the C/10 discharge curve plus one constant (+41.52 mV), which the rested voltages of the same
pulse record contradict, most of all at low SOC.

**What changed** (`docs/identification_m50t.md` section 7). Eight candidates, four rules for the
RC pairs times two for the OCV, and the rule that selects one of them were fixed before any
candidate was evaluated; the choice was made on cell-level data only (the lowest RMSE on H2, the
0.5C constant discharge that no fit uses, among the candidates that keep H1 within 20 / 50 mV).
The rule took the pair that became stage S7:
- the slow time constant of every rest is bounded by the duration of the pulse before it (a pulse
  of 288 s cannot identify a time constant longer than 288 s): tau2 193..288 s in place of
  193..1689 s, R2 5.5..89.4 mOhm in place of 5.2..184.0 mOhm; at SOC 0.65 R2 = 26.67 mOhm with
  288 s;
- the OCV table is the C/10 curve shifted so that it goes through the rested voltages at the end
  of the 24 GITT rests and before the first pulse: the shift is +25.2..+44.0 mV between SOC 0.2
  and 0.96, +55.0 mV at SOC 0.135, +190.3 mV at SOC 0.014 and +14.1 mV at SOC 1. Against the table
  of S5 the OCV is 0.5..16.2 mV lower from SOC 0.2 to 0.95 and up to 148.8 mV higher below SOC
  0.175.

Capacity, SOC grid and R0 are those of S5; S7 has no hysteresis and uses no new record. Rule 3,
applied unchanged, ships it: two validated bins (coverage 0.4013) against one (0.2007).

**Numbers, S5 -> S7** (`study_holdouts.csv`): H1 19.18 / 47.11 -> 9.13 / 23.19 mV; H2 19.62 /
41.85 -> 10.00 / 19.70 mV; H6 19.68 -> 8.79 mV and H7 19.31 -> 8.50 mV RMSE; H5 26.44 -> 15.33 mV
(now passes). Counted hold-outs passing: 4 -> 5 of 14; their mean RMSE 23.89 -> 21.72 mV. In the
bins [0.5, 0.7), where S5 and S6 fail H1 and H2 (section 3.6), S7 is at 6.79 and 11.71 mV on H1
and at 10.15 and 10.64 mV on H2. The ten records of the two uncertain Oxford cells go from RMSE
13.92..37.30 mV to 8.55..21.02 mV (8 of 10 pass; none with S5). On the module check, with cell
models of the module cells built by the same two rules: 36.8 / 103.2 -> 17.0 / 47.8 mV on the
primary record, and 13.2 / 31.1 mV against 36.6 / 90.1 mV on a record never simulated before
(section 4.4).

**What got worse.**
- The charge hold-outs: H4 20.61 -> 32.38 mV and H10 16.17 -> 27.01 mV RMSE. The model is too low
  on a charge (mean error -31.1 and -21.5 mV): its OCV follows voltages rested after discharge
  pulses and it has no hysteresis. In five of the six bins from SOC 0.2 upward that S7 does not
  validate, the failing records are charges (section 2.5). A hysteresis stage on top of S7 was not
  built.
- Three profiles of the counted Oxford cell by RMSE (H14 +2.09, H15 +1.84, H16 +1.23 mV) and the
  largest error of H11-H17 (11.8 to 32.4 mV more; H13 107.10 -> 139.50 mV), at the low edge of the
  core window, where the OCV of S7 is higher than that of S5.
- The aged record H3 (not counted): 38.96 / 139.97 -> 42.80 / 167.58 mV.
- H2 in the second validated bin, [0.4, 0.5): 10.96 -> 18.39 mV RMSE, 1.6 mV below the limit.
- The rest after a pulse is fitted less closely (relaxation fit RMSE up to 11.46 mV; S5 2.93 mV).

**What it does not show.** A slow RC pair that is really slower than the pulse is under-read by
this rule, by construction: the bound says what a 288 s pulse can identify, not what the cell has.
On the measured records the bounded pair is closer; that does not show that the cell has no
slower dynamics. No rested voltage anchors the OCV below SOC 0.0136, and no bin below SOC 0.2 is
validated by any stage.

### 3.12 The history in one table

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
| measured 1S4P modules (2026-11-30) | the virtual module had never been compared with a measurement | first round, rules of S5: module voltage 36.8 / 103.2 mV, outside; branch currents within 2.45 % / 7.50 % | showed the cell model too low over a long constant discharge |
| S7: slow time constant bounded by the pulse, OCV through the rested voltages | the slow RC pair scaled up from short pulses; the one-constant OCV | H1 9.13 / 23.19 mV, H2 10.00 / 19.70 mV; two validated bins (SOC 0.3-0.5); module voltage 17.0 / 47.8 mV on the primary record, 13.2 / 31.1 mV on a record never simulated before | charges worse (H4 32.38 mV, H10 27.01 mV); largest errors of H11-H17 larger; nothing validated below SOC 0.2; a slow pair really slower than the pulse is under-read |

## 4. The virtual pack (series/parallel) logs

**In short: the virtual pack is verified to compute the identified cell model correctly, in
series and in parallel. It was compared with measured parallel modules on 2026-11-30 (section
4.4). With cell models built by the rules of S5 its voltage was outside the criteria in SOC 0.1 to
0.9 of a full discharge, because of the cell model. With the two changed rules that became S7 it
is within them on the primary record and on a record that had never been simulated before; the
platform's pack with the shipped S7 is at 17.2 mV RMSE and 50.6 mV at most on the primary record,
the largest error 0.6 mV above the limit. On the records without resistance between the cells the
branch currents are within the criterion on the size of the error in both rounds. All of this is
for one type of parallel module, at 25 degC, on discharge.**

### 4.1 What the virtual pack is and what it logs

- The pack is Ns series groups of Np parallel cells (default 3S4P, 12 cells). Every cell is a
  Simscape Battery "Battery Equivalent Circuit" cell with two RC pairs and the one-state
  hysteresis, filled with the tables of the chosen stage; parts a stage does not use (for S5 and
  S7 the hysteresis) get electrically negligible values (`engine/+bms_engine/build_pack_library.m`,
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
against measurements is that of section 2 (for the shipped S7 validated only in SOC 0.3-0.5). In
a parallel group of different cells the per-cell currents are themselves model outputs (no
resistance between cells); these three tests check them only against an independent solver with
the same assumptions. The comparison with measured branch currents is section 4.4. Effects that
only a real module has are not covered by the tests:

| test | compared | setup | max difference | tolerance | source |
|---|---|---|---|---|---|
| plant / identification consistency | the 3 logged group voltages vs an `ecm_simulate` replay of the logged per-cell current (pack current / Np) | the shipped plant file, 3S4P, 12 identical cells at SOC 0.6, 660 s: 60 s at -1C, rest, 60 s at +0.3C, rest, 300 s of WLTP | shipped S7 (run of 2026-11-30, local date; 2026-11-29 18:16 UTC): 0.00042 mV (RMSE 0.00023 mV), while the RC part of the voltage reaches 51.12 mV; shipped S5 (run of 2026-11-06): 0.00044 mV (RMSE 0.00021 mV), RC part 43.95 mV | 3 mV | `runs/plant_rc_consistency/consistency.json` (the file of 2026-11-30 holds the S7 run; the S5 run is kept in `evidence/2026-11-06/model_checks/plant_rc_consistency/`) |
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
and 47.11 mV (H1, SOC 0.1-0.9). The figure has no bar for the virtual module against a measured
module (it was drawn before the module check). It shows the state of 2026-11-06, before S7: its
orange bars are those of S5 (for the shipped S7 they are 32.13 mV and 23.19 mV), and the numbers
of the virtual module against measured modules are in section 4.4. Sources: the three JSON files
above, `study_bins.csv`, `study_holdouts.csv`.*

![Closed-loop group voltage against the identified model](figures/accuracy/acc_pack_consistency_overlay.png)

*Figure 10. The consistency test of the first table row: group 1 of the closed-loop 3S4P pack
(blue) and the `ecm_simulate` replay of the identified S5 model (orange dashes) lie on top of each
other over the -1C step, the rests, the +0.3C step and 300 s of WLTP. The lower panel shows the
difference in mV with a scale of 10^-4 (the title rounds it to 0.000). The figure shows the state
before S7: it is the `consistency_overlay.png` drawn by the consistency test rerun of 2026-11-06
on the S5 file, then the shipped stage (`plant_file_sha256` 2c56cb6a... in the `consistency.json`
of that run). The rerun of 2026-11-30 on the shipped S7 file agrees as closely (0.00042 mV) and
drew a new overlay in `runs/plant_rc_consistency/`; this copy was not replaced.*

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
`plant.csv` at 4.95 s and 5.00 s) and relax. These cells start outside the validated bin of S5,
SOC 0.3-0.4 (and outside those of S7, SOC 0.3-0.5), so these voltages are model predictions that
are not validated there. (b) Test run
`parallel_group_equivalence/hetero_s6` (rerun of 2026-11-03, capacity deviations -5..+5 %; its
files were overwritten by the rerun of 2026-11-06, which gave the same summary numbers): stage
S6, every cell different, pack current -1C (-19.44 A), +0.5C (9.72 A) and -2C (-38.88 A) with
rests; the three series groups sit at different voltages because their cells start at different
SOC.*

### 4.4 The virtual module against a measured module (2026-11-30)

Measured modules have been compared with the virtual one, by the protocol this section planned before: criteria
written down and committed before any module record was simulated, cell models fitted on cell-level data only, the
module records used only to compare, every result reported. There were two rounds on 2026-11-30, and they are not the
same kind of evidence: the first is the check as it was fixed, blind; the second repeats it after two identification
rules of the cell model were changed, and it is not blind for the records of the first. The whole check, with what
was read of the data before the criteria were fixed and the changes of the plan made before the first simulation, is
in [`module_blind_check.md`](module_blind_check.md).

Data: the Mendeley module data set (Piombo et al. 2024, doi 10.17632/zh58byr53c.2, CC BY 4.0): four LG M50T cells
in parallel, with the single-cell records of every cell. One record has the conditions of the platform's pack
(25 degC, no resistance between the cells, no aged cell); it is the primary one. The record with 3 mOhm between the
cells is secondary. The article names the "P" cells as the M50T; one record called "Unaged" holds the aged cell and
was left out of the first round with the other aged records (the lead's decision). Two of those records came into
the second round as records that had never been simulated, with the lead's agreement before any of them was
simulated and before a candidate rule was evaluated: the aged cell is identified from its own single-cell records
like every other cell, and no ageing is modelled.

What the data turned out to be: the current the tester logs in the discharge is not the current through the cells
in seven of the nine records without the aged-cell folder (by 8 to 15 %, in either direction). The charge balance
shows it: by the tester's current the primary module would give 21.97 Ah and take 19.20 Ah back. The sum of the four
branch currents agrees with the charge balance within 1.8 % in every record and is the input of the check. The
primary module was discharged at about 0.66C, not at the 0.75C of the test plan.

**First round: the check as it was fixed.** Result for the primary record, SOC 0.1 to 0.9 of one discharge of 90
minutes; S5 was the shipped stage then:

| quantity | limit | four cell models identified per cell by the S5 rules | the platform's pack: S5 with the deviations of the four cells |
|---|---|---|---|
| module voltage, RMSE | 20 mV | **36.8 mV: outside** | 45.3 mV: outside |
| module voltage, largest error | 50 mV | **103.2 mV: outside** | 133.6 mV: outside |
| every branch current, RMSE | 5 % of the mean branch current | **2.45 %: within** | 1.35 %: within |
| every branch current, largest error | 12.5 % | **7.50 %: within** | 4.58 %: within |
| closer to the measurement than the equal split | every cell | one cell of four: outside | two cells of four: outside |

The virtual module is too low between SOC 0.5 and 0.8 (up to 64 mV) and below 0.3 (103 mV at SOC 0.1); above SOC
0.8 and between 0.3 and 0.5 its error is at most 16.0 mV.

What the result is made of (looked at after the result; not part of the check): each cell model alone, driven by
the current its own cell carried, is off in the same places by the same amounts (RMSE 25.7 to 43.8 mV for the four
cells, 36.8 mV for the group). So the error is that of the cell model under a long constant discharge, and the
equations that join the cells add none of their own. The part that carries it is the second, slow RC pair, which is
identified from rests after pulses of 6 minutes and holds too much between SOC 0.5 and 0.8, and the OCV table below
SOC 0.3. Both are weak places that section 5.2 named for S5 before the check (the bins [0.5, 0.7) and the low
SOC).

The branch currents of four similar cells are equal within 2 % by RMSE (the equal split's largest error is 7.22 %),
which is also the accuracy of the sensors. The model is within 2.5 % of the measurement by RMSE (7.50 % at most),
and a statement that it reproduces the sharing better than "equal" cannot be made from this record. In the secondary
record, where a resistance between the cells makes the sharing unequal by up to 15 %, a ladder model is closer than
the equal split in three of four cells without being within the limit; that record is outside in every quantity
under the assumption that was counted, and the article does not say where its resistors sit
(`module_blind_check.md`, section 10.3).

**Second round: two identification rules of the cell model changed, then the same check again.** After the first
result the lead decided to improve the cell model and to compare again, keeping the first result as the "before".
Only the two rules of section 3.11 were changed (the slow time constant bounded by the pulse duration, the OCV
through the rested voltages). They were chosen from eight candidates by a selection rule fixed before any candidate
was evaluated, on cell-level data only, and committed before a module record was simulated again; the records, the
input current, the quantities, the criteria and the tool stayed as they were. The results of the two records of the
first round were known when the rules were changed, so on those two records the second round shows what the changed
rules do, not what a blind check would show. On the two records that had never been simulated, the rules of the
first round and the selected rules both ran for the first time.

Module voltage, RMSE / largest error in mV in SOC 0.1 to 0.9 (limits 20 / 50; `module_blind_check.md` sections 12.9
and 12.10):

| record | model | rules of S5 (first round) | the two changed rules (second round) | what kind of evidence |
|---|---|---|---|---|
| primary: P7, P17, P19, P13, no resistance between the cells | four cell models, one per cell | 36.8 / 103.2: outside | **17.0 / 47.8: within** | not blind: the record was known when the rules were changed |
| the same record | the platform's pack: the shipped cell file with the deviations of the four cells | shipped S5: 45.3 / 133.6: outside | shipped S7: 17.2 / 50.6: outside, the largest error 0.6 mV above the limit | not blind |
| the same record | the platform's pack with four equal cells | shipped S5: 43.5 / 127.1: outside | shipped S7: 15.5 / 42.9: within | not blind |
| never simulated before, counted: `M1_NMC_Aged_R0_T25` (P4, P6, P2 and the aged cell Y1), no resistance between the cells | four cell models, one per cell | 36.6 / 90.1: outside | **13.2 / 31.1: within** | both rule sets ran on it for the first time |
| never simulated before, reported: `M2_NMC_Unaged_R1_T25` (P20, P11, P17, Y1; 1 mOhm resistors, 0.75C), taken as 2 mOhm between neighbours and 2 mOhm at the terminals | four cell models, one per cell | 45.0 / 128.8: outside | 22.5 / 71.8: outside | both rule sets for the first time; where the resistors sit is an assumption |
| secondary: 3 mOhm resistors, counted as 3 mOhm between neighbours and none at the terminals | four cell models, one per cell | 113.9 / 141.9: outside | 133.9 / 154.2: outside | not blind |
| the same record taken as 6 mOhm between neighbours and 6 mOhm at the terminals (declared before the second round was run) | four cell models, one per cell | 33.6 / 81.3 (computed after the first result) | 11.4 / 29.2: within | not blind; the article does not say where the resistors sit |

Branch currents (every cell within 5 % RMSE and 12.5 % at most of the mean branch current). On the primary record
they are within in both rounds (worst cell 2.45 % / 7.50 %, then 1.92 % / 7.43 %), and in both rounds the model is
closer to the measurement than the equal split in one cell of four only: the four cells are too alike for their
currents to differ by more than the accuracy of the sensors. The counted record that was never simulated holds one
cell that differs (the aged cell carries about 4 % less than a quarter of the current). There the currents are within
with both rule sets (3.58 % / 9.85 % and 2.19 % / 8.19 %), and with the selected rules the model is closer than the
equal split in three cells of four; in the fourth both are within 1 % of a branch current. Of the records with
resistors between the cells, the 3 mOhm record is outside in its branch currents in every run (at best 4.98 % RMSE
and 14.23 % at most, with 6 mOhm between neighbours), and the 1 mOhm record is within with the selected rules
(3.44 % / 9.61 %).

What stays weak after the second round:

- **SOC 0.1 to 0.3 and below.** With the selected rules the virtual module is 12 to 45 mV too low between SOC 0.1
  and 0.3, and 37 to 113 mV too low below SOC 0.1, on the two records without resistors and on the two with
  resistors taken with a resistance at the terminals (`module_blind_check.md` section 12.9). The single-cell records
  of the module cells hold no rested voltage below their lowest anchor (SOC 0.087 to 0.107; 0.059 for the aged cell
  Y1) for the OCV to hold on to.
- **The 1 mOhm record at 0.75C** is outside with the selected rules as well (22.5 / 71.8 mV); its error is in SOC
  0.1 to 0.3, and above SOC 0.3 every bin is within 20 mV RMSE.
- **The platform's pack with the shipped S7** is within by RMSE and 0.6 mV outside by the largest error on the
  primary record. Its cell file comes from another cell, measured in another laboratory, than the cells of the
  module.
- **The input current.** The check rests on a charge balance: the module current is the sum of the measured branch
  currents times a factor (0.988 on the primary record). With the branch currents as measured the primary record is
  outside in the second round too (25.3 / 80.2 mV).
- **Charging.** Every record judged is a discharge, and on the charge hold-outs of the cell study S7 is worse than
  S5 (section 3.11).
- **One temperature, one kind of load, four modules of one cell type from one laboratory.**

**What can be said:** for one type of parallel module (four M50T cells in parallel, no resistance between the
cells), at 25 degC, on a discharge, measured in one laboratory: cell models identified from single-cell records by
the rules of S7 and joined by the pack's equations reproduce the module voltage within 20 mV RMSE and 50 mV at most
in SOC 0.1 to 0.9, on a record that neither rule set had seen before (13.2 / 31.1 mV) and on the primary record
(17.0 / 47.8 mV; not blind). Cell models by the rules of S5 do not (36.6 / 90.1 mV and 36.8 / 103.2 mV). On both
records every branch current is within 5 % RMSE and 12.5 % at most of the mean branch current. The platform's pack
with the shipped S7 is at 17.2 / 50.6 mV on the primary record. **What cannot be said:** that the virtual pack is
validated against a measured pack; anything about a series connection, temperature differences between cells, other
temperatures, charging, or SOC below 0.1; anything about ageing (one aged cell was in two of the records and was
identified like a new one); that a module with resistors between its cells is reproduced (the voltage of the 3 mOhm
record is within only under an assumption about where the resistors sit, with its branch currents outside, and the
1 mOhm record is outside in voltage); or that the platform's pack as shipped is within the criteria (its largest
error is 0.6 mV above the limit).

## 5. Current accuracy statement

### 5.1 What can be claimed where

| claim | where it holds | number | evidence | status |
|---|---|---|---|---|
| cell voltage of the shipped S7 within 20 mV RMSE / 50 mV max | SOC 0.3-0.5 in two bins, [0.3, 0.4) at -1.4979..+0.5088 C and [0.4, 0.5) at -1.4972..+0.5092 C per cell, 25 degC, beginning of life | all 10 counted hold-outs pass in both bins; worst RMSE 18.39 mV (H2 in [0.4, 0.5)), worst max 32.13 mV (H10 in [0.3, 0.4)) | `study_bins.csv`, `validity_maps.json` | **validated** (strict per-bin rule) |
| cell voltage of S5 (shipped until 2026-11-30) | SOC 0.3-0.4, -1.4979..+0.5088 C, 25 degC | all 10 pass; worst 18.39 / 36.65 mV | `study_bins.csv`, `validity_maps.json` | validated, not used by default |
| cell voltage of S6 (not shipped) | SOC 0.2-0.3, -1.4973..+0.5094 C, 25 degC | all 10 pass; worst 19.29 / 32.17 mV | `study_bins.csv`, `validity_maps.json` | validated, not used by default |
| S7 on the primary hold-out H1 | 0.5C pulses at 25 degC, SOC 0.1-0.9 | 9.13 / 23.19 mV (S5: 19.18 / 47.11 mV) | `study_holdouts.csv` | meets the criteria for this record only |
| S7 on all counted hold-outs | 25 degC | passes 5 of 14 (H1, H2, H5, H6, H7); fails the charges H4 and H10, the drive cycles to the cut-off H11 and H12 and the counted Oxford cell H13-H17 (S5: 4 of 14) | `study_holdouts.csv` | no general whole-record claim |
| capacity | 4 other beginning-of-life cells (Expt 4 B, D, E, F; their RPT0 C/10 capacity) | +0.08..+0.29 % | `study_holdouts.csv` | within 3 % |
| cell voltage in other SOC bins | outside SOC 0.3-0.5 | S7: 1 to 3 counted hold-outs fail in each bin from SOC 0.2 to 1.0, charges in five of those six bins; 8 of 10 fail in [0.1, 0.2) | `study_bins.csv` | not validated: outcome claims INCONCLUSIVE |
| low SOC | SOC [0, 0.1) | S7 fails all 10 counted hold-outs assessed there; max \|error\| 71.29..451.86 mV (96.10 mV on H1); S5: 63.16..383.85 mV (227.10 mV on H1) | `study_bins.csv` | not validated, known weak |
| charging | the three charge hold-outs at 25 degC | S7: H4 32.38 / 43.32 mV and H10 27.01 / 68.56 mV fail (S5: 20.61 and 16.17 mV RMSE), H5 15.33 / 39.24 mV passes; S7 has no hysteresis | `study_holdouts.csv` | not validated; worse than S5 on H4 and H10 |
| other temperatures | 10 and 40 degC | H8 (10 degC) fails every stage (best S7 27.78 / 65.32 mV); H9 (40 degC) passes S2-S7, one record, not counted | `study_holdouts.csv` | not validated |
| aged cells | after 78 cycles | H3 fails every stage (S7 42.80 / 167.58 mV); capacity +4.38 % | `study_holdouts.csv` | not validated |
| Simscape pack = identified cell model | 3S4P; 1 or 2 RC pairs; with or without hysteresis; identical or heterogeneous cells | <= 0.0015 mV (0.0004 mV with the shipped S7) | `consistency.json`, `equivalence.json`, `summary.json` | **verified** (numerical fidelity) |
| current sharing in a parallel group, as modelled (no inter-cell resistance) | heterogeneous 3S4P | 0.0003 mV vs an independent solver with the same assumptions; equal split would be 67.92 mV off | `summary.json` | verified against an independent solver; against measurement see the rows below |
| virtual module vs a measured module: voltage, cell models per cell by the rules of S7 | one type of module (four M50T cells in parallel, no resistance between the cells), 25 degC, one discharge per record, SOC 0.1-0.9, one laboratory | a record never simulated before: 13.2 mV RMSE / 31.1 mV max (rules of S5: 36.6 / 90.1); the primary record: 17.0 / 47.8 mV (rules of S5, the first round: 36.8 / 103.2) (limits 20 / 50) | `docs/module_blind_check.md` 10.2, 12.9 | **within the criteria** on both records. On the first, both rule sets ran for the first time; the primary record was known when the rules were changed, so its second round is not blind (section 4.4) |
| virtual module vs a measured module: voltage, the platform's pack with the shipped S7 | the primary record; the shipped cell file with the capacity and R0 deviations of the four cells | 17.2 mV RMSE / 50.6 mV max; with four equal cells 15.5 / 42.9 mV (shipped S5: 45.3 / 133.6 and 43.5 / 127.1 mV) | `docs/module_blind_check.md` 12.9, 12.10 | RMSE within; **the largest error is 0.6 mV above the limit** with the deviations, within with four equal cells; not blind |
| virtual module vs a measured module: branch currents | the same two records | every cell within 1.92 % RMSE and 7.43 % max of the mean branch current on the primary record and 2.19 % / 8.19 % on the record never simulated before (limits 5 / 12.5); closer than the equal split in one cell of four on the primary record (four similar cells) and in three of four on the other (one cell differs) | `docs/module_blind_check.md` 12.9 | within the criterion on the size of the error; beyond the equal split nothing is shown on the primary record |
| modules with resistors between the cells | the 3 mOhm record (secondary) and the 1 mOhm record, 25 degC | 3 mOhm under the counted assumption (3 mOhm between neighbours, none at the terminals): 133.9 / 154.2 mV; taken as 6 mOhm between neighbours and 6 mOhm at the terminals: 11.4 / 29.2 mV with the branch currents outside by the largest error (14.23 %); 1 mOhm, taken as 2 mOhm between neighbours and 2 mOhm at the terminals: 22.5 / 71.8 mV | `docs/module_blind_check.md` 12.9 | **outside the criteria** as counted; where the resistors sit is not known from the article, and the platform's pack has no resistance between parallel cells |
| a series connection, temperature differences between cells, a module on charge, a module below SOC 0.1, a whole pack vs a measurement | - | none (below SOC 0.1 the virtual module with the rules of S7 is 37 to 113 mV too low on the two records without resistors and on the two with resistors taken with a resistance at the terminals) | - | **not validated** |
| cell-to-cell spread used by the pack | 25 Imperial beginning-of-life cells | capacity 0.387 %, R0 1.582 %, RC 2.356 %, tau 2.076 % (1 sigma) | `engine/plant/m50t_spread.json` | measured statistics |

File paths in this table: `study_*.csv` and `validity_maps.json` are in
`runs/ident_m50t_cellD/`; `consistency.json`, `equivalence.json` and `summary.json` are in
`runs/plant_rc_consistency/`, `runs/ecm_simscape_equivalence/` and
`runs/parallel_group_equivalence/`.

### 5.2 Limitations

- **Two validated SOC bins.** The shipped S7 is validated only in SOC 0.3-0.5 at 25 degC (S5,
  shipped until 2026-11-30, only in SOC 0.3-0.4; S6, not shipped, only in SOC 0.2-0.3). Most
  closed-loop outcome claims therefore stay INCONCLUSIVE. The suite results in this report are
  those of S5: in the suite of 2026-11-03 (the same as on 2026-11-02) 6 of the 7 outcome-bound
  checks were INCONCLUSIVE (SCN-CL-COV-SAFE-01, SCN-CL-CUV-SAFE-01 and SCN-CL-OCC-VALIDITY-DEMO-01
  outside the S5 map; SCN-COV-CL-301, SCN-OCD-CL-302 and SCN-COV-CL-303 on the S3 example plant,
  whose map is empty), and only the in-bin positive control SCN-CL-OCD-VALIDITY-INSIDE-01 was
  judged (section 3.9). No suite on S7 is quoted here.
- **25 degC only.** No temperature dependence: the plant file has a temperature axis, but the
  25 degC column is copied to 0 and 45 degC. H8 at 10 degC fails every stage; H9 at 40 degC passes
  several stages but is not counted. No thermal model.
- **Ageing.** Everything is identified at beginning of life. H3, the same cell after 78 cycles,
  fails every stage, and its capacity is 4.19 % lower.
- **Charging.** The shipped S7 has no hysteresis, and its OCV follows voltages rested after
  discharge pulses. It is too low on a charge: H4 32.38 mV and H10 27.01 mV RMSE, against 20.61
  and 16.17 mV with S5 and 8.52 and 8.60 mV with S6. H4 and H10 fail in six of the seven bins
  above SOC 0.1 that S7 does not validate, and in four of them nothing else fails; in a fifth,
  [0.7, 0.8), only the charge H5 fails (section 2.5). A hysteresis stage on top of S7 was not
  built, and every module record of section 4.4 is a discharge.
- **Hysteresis rate from full reversals only (S6).** Both fitting records reverse at the SOC ends;
  no fitting record reverses in mid-SOC. H5 (a partial reversal at SOC 0.77) fails S6 with an RMSE
  of 31.52 mV (criterion 20 mV). The one-state model has no minor loops, the instantaneous term is
  fixed at 0, and the start state is +1 unless a job sets it.
- **One identification cell.** All parameters come from Expt 5 cell D; the other cells (Expt 4,
  Oxford, the 25-cell spread) show how far other cells are from it. S7 uses no new record.
- **Oxford cell type.** The shipped stage depends on counting Oxford cell 0036 (rule 4): with no
  Oxford cell counted S6 would ship with 3 bins (coverage 0.5405 against 0.3603 for S7); with all
  three counted S7 would ship with one bin, [0.4, 0.5). The counted cell is the worst-fitting one.
- **Low SOC.** No stage validates a bin below SOC 0.2. The bin [0, 0.1) fails for every stage
  (S0..S6: pseudo-OCV below about 5 % SOC, RC tables flat below SOC 0.0136); the full drive cycles
  fail on their maximum near SOC 0.1. S7 anchors its OCV on rested voltages down to SOC 0.0136: it
  is closer than S5 there on the discharges of the fitted cell and further away on the drive
  cycles to the cut-off and on the Oxford cell (section 3.11). On the measured modules the virtual
  module with the rules of S7 is 12 to 45 mV too low between SOC 0.1 and 0.3 and 37 to 113 mV
  below 0.1, on the two records without resistors and on the two with resistors taken with a
  resistance at the terminals (section 4.4).
- **Mid-SOC dynamics of S5/S6.** Both fail H1 and H2 in [0.5, 0.7) where S3 passes H1. S7 passes
  both there.
- **Long constant discharge, and what the bound of S7 cannot see.** With the rules of S5 the cell
  model was up to 64 mV too low between SOC 0.5 and 0.8 and increasingly too low below 0.3 over a
  module discharge of 90 minutes: the slow RC pair came from rests after short pulses and held too
  much there. S7 bounds the slow time constant by the pulse duration, and the module voltage is
  then within the criteria on the two records without resistors (section 4.4). The bound is a
  property of the method: a slow pair that is really slower than the 288 s pulse is under-read by
  construction, and the fitting data holds no pulse or constant discharge long enough to identify
  one.
- **Pack.** One type of parallel module compared, at 25 degC, on discharge, from one laboratory
  (section 4.4): within the voltage criteria with cell models of the module cells built by the
  rules of S7, while the platform's pack with the shipped S7 is 0.6 mV outside by its largest
  error on the primary record. No series connection compared; no resistance between parallel
  cells (of the two records with resistors, the 1 mOhm one is outside in voltage, and the 3 mOhm
  one is within in voltage only under one assumption about where its resistors sit, with its
  branch currents outside); no thermal coupling; no OCV spread between cells; spread from Imperial
  cells at beginning of life only, identified with the rules of S5.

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
- Cell model, current state (the regeneration of 2026-11-30, eight stages):
  `runs/ident_m50t_cellD/` (`study.json`, `study.csv`, `study_holdouts.csv`, `study_regions.csv`,
  `study_bins.csv`, `validity_maps.json`, `shipped_stage.json`, `checks.json`,
  `oxford_cell_type.json`, `provenance.json`, `README.md`, `envelope_s3.json`,
  `study_overlay*.png`); plant files `engine/plant/m50t_s1..s7.json`, `shipped_stage.json`,
  `m50t_spread.json`. The eight rule candidates of section 3.11:
  `runs/rule_candidates/summary.json`. The self-test log quoted in section 1.3,
  `logs/test_ident_synthetic_v2.log`, is of the study of 2026-11-02.
- Module check: `docs/module_blind_check.md` (every number of section 4.4 and of the module rows
  of section 5.1 is copied from its sections 5.2, 10.2, 10.3 and 12.8 to 12.10; its section 11
  gives the commands of the runs of the first round and says what the second round changes in
  them).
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
