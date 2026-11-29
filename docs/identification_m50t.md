# Identification of the LG INR21700-M50T plant on real data (model v2, 2026-11-02; stage S7, 2026-11-30)

This document describes how the cell parameter stages S0..S7 of the Simscape Battery plant were
identified on public Imperial College London measurements of the LG M50T, how every stage was
checked against 27 hold-out records (Imperial charges, discharges and WLTP drive cycles, and the
Oxford Brookes laboratory profiles), how the strict per-bin validity map of every stage and the
shipped stage are derived from that evidence, what the numbers are, where the model is weak and
how to reproduce the run.

The study has eight stages. S0..S6 are the stages of the two rounds of 2026-11-02 (sections 2 and
3). S7 was added on 2026-11-30, after the comparison of the virtual module with measured modules
(`docs/module_blind_check.md`) had shown where two identification rules of S5 fail; it is the
shipped stage since then (S5 before). Section 7 is the record of that round. The tables of
sections 1 and 3 carry S7 as well; the one table that keeps three stages of model v2 (in section
3.6) says where the values of S7 are.

## 한국어 요약

- 이 문서는 LG M50T 셀 모델(등가회로)을 공개 실측 데이터로 식별한 기록입니다. 식별 단계는 S0~S7 여덟
  개이고, 단계마다 식별에 쓰지 않은 검증 기록 27개로 오차를 잽니다. 기준은 SOC 0.1~0.9에서 RMSE 20
  mV 이하, 최대 오차 50 mV 이하입니다.
- **출하 단계는 S7입니다(2026-11-30부터, 그 전에는 S5).** 출하 단계는 사람이 고르지 않고 규칙 3이
  고릅니다. SOC 0.1 폭 구간마다, 계수 대상 검증 기록이 모두 기준 안인 구간만 "검증됨"으로 치고,
  검증된 범위가 가장 넓은 단계를 출하합니다. S7은 SOC 0.3~0.5 두 구간(25 °C, 셀당 약 -1.50 C ~ +0.51
  C), S5는 0.3~0.4 한 구간입니다.
- **S7이 바꾼 규칙은 두 가지뿐입니다(7절).** (1) 느린 RC 쌍의 시정수를 그 휴지 앞 펄스 길이(288 s)
  이하로 묶습니다. (2) OCV 표를 "저율 방전 곡선 + 상수 하나"에서 "GITT 휴지 끝의 실측 전압을
  지나도록 옮긴 곡선"으로 바꿉니다. 용량, SOC 격자, R0는 S5와 같고 히스테리시스는 없습니다. 새
  데이터는 쓰지 않았습니다.
- **왜 바꿨나**: 실측 1S4P 모듈과의 비교(`module_blind_check.md`)에서 S5 규칙으로 만든 셀 모델이 긴
  정전류 방전에서 전압을 낮게 냈습니다. 후보 8개와 선택 규칙을 결과를 보기 전에 정했고, 셀 수준
  데이터만으로 골랐습니다.
- **좋아진 것**: 주 검증 기록 H1이 19.18 / 47.11 mV에서 9.13 / 23.19 mV로, 0.5C 정전류 방전 H2가
  19.62 / 41.85 mV에서 10.00 / 19.70 mV로 줄었습니다. 계수 대상 14개 중 기준 안인 기록은 4개에서
  5개가 됐습니다.
- **나빠진 것**: 충전 기록 H4(RMSE 20.61 → 32.38 mV)와 H10(16.17 → 27.01 mV), Oxford 기록
  H14·H15·H16의 RMSE(1.2~2.1 mV 증가), H11~H17의 최대 오차(11.8~32.4 mV 증가), 노화 셀 기록 H3. S7의
  나머지 구간이 검증되지 못하는 것도 대부분 충전 기록 때문입니다. S7 위에 히스테리시스 단계는 만들지
  않았습니다.
- **한계**: 펄스보다 실제로 느린 RC 쌍은 이 규칙으로는 작게 읽힙니다(규칙의 성질, 7.9절). SOC 0.2
  아래는 어느 단계도 검증되지 않습니다. 식별 셀 한 개, 25 °C뿐입니다. 출하 단계는 Oxford 셀
  판정(규칙 4)에 달려 있습니다: 판정대로면 S7, Oxford 셀을 하나도 세지 않으면 S6, 셋 다 세면 S7(한
  구간).
- 다시 돌리는 명령과 기대 출력은 6절에 있습니다(8단계, 플랜트 파일 9개).

## Sources of the numbers

Every number below is copied from a generated output file:
- the study `runs/ident_m50t_cellD/` of the canonical regeneration of 2026-11-30 (eight stages;
  `study.json` `created_utc` 2026-11-29T17:51:45Z, which is 02:51 on 2026-11-30 in the local time
  of the team laptop, UTC+9; `provenance.json` `created_utc` 2026-11-29T17:48:45Z; console log
  `logs/canonical_regeneration_2026-11-30.log`):
  `study.json`, `study.csv`, `study_holdouts.csv`, `study_regions.csv`,
  `study_bins.csv`, `validity_maps.json` (a JSON object `{maps, rule4_sensitivity}`: the strict
  map of each of the 8 stages, and the rule-4 sensitivity of section 3.4), `shipped_stage.json`,
  `checks.json`, `oxford_cell_type.json` (the rule-4 decision, section 3.4), `provenance.json`,
  `README.md`, `m50t_s0..s7.json`, `envelope_s0..s7.json` (legacy union boxes),
  `study_overlay.png` and `study_overlay_<j>.png`;
- the spread of the same regeneration, `runs/ident_m50t_spread/` (`spread.json` `created_utc`
  2026-11-29T17:54:27Z, `elapsed_s` 126.7 s; `spread.csv`, `spread_hist.png`). It reproduced the
  spread of the regeneration of 2026-11-02 (`elapsed_s` 94.3 s; first v2 spread run: log
  `spread_v2.log`): `m50t_spread.json` kept its bytes;
- the eight rule candidates of section 7: `runs/rule_candidates/summary.json` and the eight cell
  files next to it, written by `bms_engine.ident.run_rule_candidates` on 2026-11-30 before S7 was
  a stage of the study;
- the state before model v2 (the study of 2026-11-02T00:10:56Z, S0..S4 x H1..H12) in
  `runs/ident_m50t_cellD/before_v2_2026-11-02/` (`README.md`, `checks.json`, the then shipped
  `plant_m50t_s3.json` / `plant_m50t_s4.json` / `plant_m50t_spread.json`, `spread.json`);
- the state before the first round of corrections in `runs/ident_m50t_cellD/before_2026-11-02/`
  and its sensitivity runs in `runs/ident_m50t_cellD/method_corrections/`;
- `engine/plant/m50t_s1.json` .. `m50t_s7.json`, `shipped_stage.json` and `m50t_spread.json`,
  without any wall-clock field (section 6);
- the test logs `runs/ident_m50t_cellD/logs/test_ident_synthetic_v2.log` and
  `test_ident_m50t_real_v2.log` (first v2 runs; section 6 has the last results and their logs).

`runs/` is not in git, so these outputs are local to the team laptop. The outputs of 2026-11-30
are in the `runs/` folder of the working tree in which that regeneration ran (`bms_sils_gaugenp`).
The folders `before_v2_2026-11-02/`, `before_2026-11-02/` and `method_corrections/` and the logs
of 2026-11-02 and 2026-11-03 are in the `runs/` folder of the clone in which those rounds ran
(`bms_sils`).

The canonical regeneration of 2026-11-02 changed no number of the earlier v2 outputs:
`study_holdouts.csv` and `study_bins.csv` are byte-identical to those of the previous v2
generation, and the plant files differ from their predecessors only in metadata (the citation
strings, `identified_from`, the removed `created_utc`, and the `rule4_sensitivity` added to
`shipped_stage.json`); every numeric value is the same. The regeneration of 2026-11-03 changed no
number either: the six stage files differ from those of 2026-11-02 only in `identified_from`
(`holdout_dataset_dois` now lists only the data sets that give hold-outs, 10637534 and 23627601;
the rule-4 reference 4032561 moved to the new `reference_dataset_dois`), `shipped_stage.json` only
in its `basis` text (section 3.7), and in `runs/ident_m50t_cellD/` only `shipped_stage.json`, the
`basis` line and the generation time of `README.md`, the `created_utc` of `study.json` and
`provenance.json` and the embedded creation time of the overlay PNGs (their pixel data is
identical) changed; every other output there is byte-identical.

The regeneration of 2026-11-30 added S7 and changed no number of S0..S6. `m50t_s1.json` ..
`m50t_s6.json` and `m50t_spread.json` have the bytes they had before (SHA-256 compared before and
after), and the S0..S6 cells of the result tables of sections 3.5 and 3.6 were compared with the
new outputs before the S7 column was added. `m50t_s7.json` is new, and `shipped_stage.json`
changed: it names S7, holds the coverage of the stage files S1..S7 and the rule-4 cases of all
eight stages S0..S7 (sections 3.4 and 3.7).

Related: `docs/data_sources.md` (datasets and the data folder), `docs/references.md` (citations),
`docs/architecture.md` (where the plant and the validity gate sit), `engine/+bms_engine/+ident/*.m`
(the code).

## 1. Data and conventions

Four data sets, all CC BY 4.0. The results below are derived from them (attribution). Each
citation is written exactly as the engine writes it into its outputs (`bms_engine.data.citation`;
creator lists as on the Zenodo records, which list "Offer, Gregory J" on 7235858 and
"Offer, Gregory" on 10637534); the paper and the use follow it.

- **Fitting data and hold-outs H1-H4.**
  Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: "Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes" [data set]. Zenodo. https://doi.org/10.5281/zenodo.7235858. Licence CC BY 4.0.
  Paper: ACS Applied Energy Materials 5 (2022) 13367-13376, doi 10.1021/acsaem.2c02047. Used:
  Expt 5 (0-100 % SoC ageing range, 25 degC RPTs), cell D, RPT0 (beginning of life) for fitting;
  RPT1 of the same cell (after 78 ageing cycles) as an ageing hold-out; the RPT0 records of the
  Expt 1 and Expt 5 BoL cells for the spread.
- **Drive-cycle and charge hold-outs H5-H12, Expt 4 spread cells, rule-4 M50T references.**
  Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: "Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells" [data set]. Zenodo. https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0.
  Paper: Journal of Power Sources 603 (2024) 234185, doi 10.1016/j.jpowsour.2024.234185. Used:
  Expt 4 (WLTP drive-cycle ageing, control), ageing set 1 raw BioLogic files of cells B (10 degC),
  D and E (25 degC), F (40 degC), converted by `tools/convert_mpr.py`, segmented by
  `bms_engine.data.imperial_expt4_drive`; the RPT0 0.1C discharges for the capacity references; the
  RPT0 records of all 8 Expt 4 cells for the spread.
- **Hold-outs H13-H27.**
  Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte [data set]. Zenodo. https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0.
  Oxford Brookes University; Zenodo lists the record as resource type Software, and the archive
  README licenses its code under MIT; only the measured data is used. Archive
  `Battery_Digital_Twin.zip`, `data/laboratory/lg_m50/measured/`: 3 cells (0036, 0047, 0048) x 5
  dynamic profiles, 25 degC chamber, 1 s logging, read by `bms_engine.data.oxford2026` from the
  members extracted next to the archive. The manifest labels the cell "LG M50", the README and the
  record text "LG M50T"; rule 4 (section 3.4) decides from the data.
- **Rule-4 LG M50 reference only.**
  Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E. (2020). Experimental data for "Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models" [data set]. Zenodo. https://doi.org/10.5281/zenodo.4032561. Licence CC BY 4.0.
  Paper: J. Electrochem. Soc. 167 (2020) 080534, doi 10.1149/1945-7111/ab9050.
- Cell: LG M50T (LG GBM50T2170). Files are read in place from `C:\Work\BMS_SILS\data\`; raw files
  are never modified.
- Conventions (repository-wide): current in A, +charge / -discharge; time in s rebased to 0 per
  record; temperature in degC; SOC = 1 at the end of a CC-CV 4.2 V charge (C/100 cut-off) followed
  by a rest, SOC = 0 at the 2.5 V cut-off of a C/10 discharge. Per-cell C-rates are relative to the
  stage capacity. The hysteresis state h is +1 on the charge branch and -1 on the discharge branch.

Every plant file `engine/plant/m50t_s<k>.json` carries these four citations in full (complete
creator lists, exact record titles, DOI links, licence, each followed by the data set's role in
brackets) in `source`; `provenance.json` carries them in `citation` and in `datasets[].citation`,
the study `README.md` lists them, and `spread.json` and `m50t_spread.json` carry the two Imperial
citations in `citation`.

### Data used per stage (identification set, Expt 5 cell D RPT0)

| stage | data added | model | source record |
|---|---|---|---|
| S0 | datasheet only: 5.0 Ah (18.2 Wh / 3.63 V; the spec states no Ah value), 2.50-4.20 V, AC impedance 25 mOhm | linear OCV + scalar R0 | none (baseline) |
| S1 | one C/10 discharge, measured C/10 capacity 4.8600 Ah | OCV(SOC) table + scalar R0 | `RPT0 - 0.1C discharge data.csv` |
| S2 | 25-pulse GITT pulse drops (first post-onset sample) | OCV(SOC) + R0(SOC) | `RPT0 - 25-pulse GITT 0.5C discharge data.csv`, rest before the first pulse to the end |
| S3 | GITT relaxation, first 10 min of each rest | + one RC pair (R1, tau1)(SOC) | same GITT25 range |
| S4 | 0.3C CC-CV charge segment, IR-corrected, hysteresis averaged | charge/discharge-averaged OCV | charge segment of `RPT0 - 5-pulse GITT 0.5C discharge data.csv` |
| S5 | GITT relaxation, whole rest (<= 3600 s), two exponentials | S3 structure with two RC pairs (R1, tau1, R2, tau2)(SOC), tau2 > 3 tau1 | same GITT25 range |
| S6 | one-state OCV hysteresis from the C/10 discharge and the 0.3C CC-CV charge, IR/RC corrected with the S5 dynamics | S5 + one-state hysteresis (Simscape `oneStateModel`, instantaneous term 0): centre OCV(SOC), Mmax(SOC), scalar rate | the S1 and S4 records |
| S7 (2026-11-30) | no new record: the records of S5 read by two changed rules (section 7). GITT relaxation, whole rest (<= 3600 s), two exponentials, tau2 <= the duration of the pulse before the rest; the rested voltages at the end of the GITT rests and before the first pulse | S5 structure with tau2 > 3 tau1 and tau2 <= the pulse duration; OCV = the C/10 curve shifted by D(SOC) onto the rested voltages (D linear in SOC between them, held beyond the lowest and the highest); capacity, SOC grid and R0 of S5; no hysteresis (S7 does not build on S6) | the S1 record and the same GITT25 range |

Identification set notes (`checks.json`, `README.md`): GITT25 has 25 pulses at 0.5C, median pulse
288.2 s, 1 h rests; the first pulse starts rested at 4.1844 V; the 25th pulse is truncated to 43.9 s
by the 2.5 V limit. The S4/S6 charge segment moves 4.8271 Ah (99.32 % of the C/10 capacity, a full
charge) from rest at 2.938 V after the discharge to the cut-off (first sample under charge current
2.986 V, `checks.json` `charge_start_v`) to the CV cut-off 0.0508 A; it
ends rested at 4.1839 V. S4 capacity 4.8436 Ah; every other identified stage uses 4.8600 Ah.

## 2. Method corrections, first round (2026-11-02)

An independent review of the 2026-11-01 study found derivation errors. They were corrected before
any new hold-out number was computed:

| # | finding | correction (code) |
|---|---|---|
| (a) | `fit_pulses` took R1 = relaxation amplitude / \|i\|, which assumes the RC voltage saturated during the pulse | R1 = A / (\|i\| (1 - exp(-Tp / tau1))) with the pulse duration Tp |
| (b) | R1 and tau1 were placed at the pulse onset SOC | R1 and tau1 at the relaxation SOC; R0 stays at the onset SOC |
| (c) | the capacity error of H1/H2 compared the model with the capacity it was fitted on | `capacity_ref_is_fit`: the error is NaN and not counted |
| (d) | `validate_ecm` silently used all samples when no sample lay inside SOC 0.1..0.9 | NaN metrics, `window_empty = true`, no pass |
| (e) | `fit_ocv` classified the full GITT5 charge as partial | full when charged Ah >= 0.98 x C/10 capacity |
| (f) | the README cited the archive name, not the record title | record titles cited |
| (g) | overlay colours differed between panels | one fixed colour per stage |

BEFORE and AFTER on the three original hold-outs (core RMSE / max in mV; BEFORE =
`before_2026-11-02/study_holdouts.csv`; "c, d, e only" = `method_corrections/no_rc_corrections/`;
"+ (a)" = `method_corrections/saturation_only/`; AFTER = `before_v2_2026-11-02/README.md`):

| stage, hold-out | BEFORE | c, d, e only | + (a) | AFTER (+ (a), (b)) |
|---|---|---|---|---|
| S3, H1 | 17.87 / 31.77 PASS | 17.87 / 31.77 PASS | 16.89 / 30.61 PASS | 16.17 / 32.64 PASS |
| S3, H2 | 22.64 / 34.19 FAIL | 22.64 / 34.19 FAIL | 22.22 / 35.86 FAIL | 22.00 / 34.83 FAIL |
| S3, H3 | 47.05 / 147.36 FAIL | 47.05 / 147.36 FAIL | 47.46 / 149.20 FAIL | 49.67 / 161.21 FAIL |
| S4, H1 | 36.29 / 80.65 FAIL | 34.27 / 68.98 FAIL | 28.34 / 64.03 FAIL | 29.27 / 80.33 FAIL |
| S4, H2 | 44.20 / 76.18 FAIL | 42.13 / 64.61 FAIL | 35.36 / 59.67 FAIL | 36.83 / 75.96 FAIL |
| S4, H3 | 74.83 / 235.46 FAIL | 71.23 / 224.63 FAIL | 65.63 / 219.70 FAIL | 68.10 / 235.88 FAIL |

The full v1 result tables (S0..S4 x H1..H12, regions of S3 and S4, parameters at 50 % SOC) are in
`before_v2_2026-11-02/README.md`; the v1 lenient union envelope of S3 (SOC 0.10..1.00, current
-1.3193..+0.4825 C) with its evidence pairs is in `before_v2_2026-11-02/plant_m50t_s3.json`.

## 3. Model v2 (2026-11-02)

This section is the round of 2026-11-02, which added S5 and S6, the strict validity map and rule
3. The five rules of 3.1 were not changed for S7: rules 2 and 3 were applied to it as they stand.
The result tables and the shipped stage (3.4 to 3.7) are those of the regeneration of 2026-11-30
and carry S7; how S7 is made, and S7 against S5, is section 7.

### 3.1 Rules fixed before any v2 result

1. Acceptance criteria unchanged: RMSE <= 20 mV, max |error| <= 50 mV, |capacity error| <= 3 % where
   the reference is independent. H1 stays the primary hold-out.
2. Strict validity map, rule "strict-per-bin v2" (`derive_validity_map`): model SOC of every hold-out
   sample by Coulomb counting (soc0, model capacity); SOC bins of width 0.1; for each (hold-out,
   bin) with >= 60 s of samples, RMSE and max |error| over the samples in the bin; it passes when
   RMSE <= 20 mV and max <= 50 mV. A bin is VALIDATED for a stage when at least one counted hold-out
   has >= 60 s in it and every counted hold-out with >= 60 s in it passes there. Counted: not aged,
   25 degC chamber, cell confirmed as M50T (rule 4), capacity criterion passing where independent.
   Validated C-rate range = [min, max] of the per-cell C-rate of the counted samples in the bin,
   extended to 0. Temperature [25 25]. The old union box is kept only as
   `validity.legacy_union_box`.
3. Shipped stage (`select_shipped_stage`): the stage whose map has the largest coverage = sum over
   validated bins of 0.1 x (c_rate_hi - c_rate_lo); ties to the lower stage number; if no stage
   validates any bin, the first stage meeting the criteria on H1, with `validity.empty = true`.
4. Oxford Brookes records: added as H13 onward and reported for every stage; counted only if the
   data identify the cell as M50T by a criterion written before any model is evaluated on them.
5. Every hold-out result is reported; method changes apply to every stage they concern.

### 3.2 Method changes and their BEFORE / AFTER

Low-SOC handling (all stages, `identification_study`, `fit_pulses`):
- SOC breakpoints 0:0.025:0.2 then 0.25:0.05:1 (25 points, was 21 uniform).
- A pulse shorter than 90 % of the nominal duration does not enter the RC fits (its R0 is kept):
  1 pulse excluded (the 43.9 s truncated last pulse; `checks.json` `n_pulses_rc_excluded`).
- RC values held flat below the lowest used relaxation SOC 0.0136 (was linear extrapolation).

Effect on the S3 table (`before_v2_2026-11-02/checks.json` vs `checks.json`): R1 at SOC 0
191.67 -> 63.53 mOhm; R1 at SOC 0.05 36.59 mOhm in both; per-pulse R1 range 11.43..122.66 ->
11.43..63.53 mOhm; saturation factor range 1.005..2.767 -> 1.005..1.446; relaxation SOC range
0.0073..0.9588 -> 0.0136..0.9588; tau1 54.8..245.0 s unchanged.

BEFORE (`before_v2_2026-11-02/README.md`) and AFTER (`study_holdouts.csv`), S3 and S4 on H1..H12,
core RMSE / max |error| in mV and the largest end-region error (SOC < 0.1 or > 0.9):

| stage, hold-out | BEFORE core | BEFORE ends max | AFTER core | AFTER ends max |
|---|---|---|---|---|
| S3, H1 | 16.17 / 32.64 PASS | 317.88 | 14.37 / 30.71 PASS | 243.25 |
| S3, H2 | 22.00 / 34.83 FAIL | 153.94 | 20.35 / 32.90 FAIL | 47.39 |
| S3, H3 | 49.67 / 161.21 FAIL | 440.42 | 49.06 / 165.08 FAIL | 441.59 |
| S3, H4 | 39.40 / 49.54 FAIL | 50.91 | 41.29 / 51.47 FAIL | 52.84 |
| S3, H5 | 7.72 / 33.20 PASS | 26.46 | 7.83 / 31.26 PASS | 28.39 |
| S3, H6 | 11.41 / 35.46 PASS | 56.03 | 10.23 / 33.53 PASS | 54.10 |
| S3, H7 | 11.14 / 35.00 PASS | 55.67 | 10.00 / 33.07 PASS | 53.74 |
| S3, H8 | 30.31 / 79.22 FAIL | 111.00 | 28.77 / 77.29 FAIL | 109.07 |
| S3, H9 | 7.14 / 22.49 PASS | 40.71 | 7.35 / 23.27 PASS | 38.78 |
| S3, H10 | 49.57 / 147.44 FAIL | 185.26 | 50.36 / 149.83 FAIL | 216.88 |
| S3, H11 | 14.81 / 95.92 FAIL | 154.13 | 14.06 / 94.23 FAIL | 243.47 |
| S3, H12 | 13.58 / 96.07 FAIL | 137.03 | 12.81 / 94.52 FAIL | 223.99 |
| S4, H1 | 29.27 / 80.33 FAIL | 316.80 | 31.29 / 82.65 FAIL | 214.46 |
| S4, H2 | 36.83 / 75.96 FAIL | 171.91 | 38.88 / 78.30 FAIL | 154.22 |
| S4, H3 | 68.10 / 235.88 FAIL | 552.43 | 70.10 / 238.19 FAIL | 558.21 |
| S4, H4 | 26.17 / 34.82 FAIL | 34.77 | 24.34 / 32.89 FAIL | 32.86 |
| S4, H5 | 15.73 / 45.52 PASS | 7.66 | 17.47 / 47.46 PASS | 6.83 |
| S4, H6 | 22.05 / 48.01 FAIL | 60.77 | 23.84 / 49.95 FAIL | 60.34 |
| S4, H7 | 21.68 / 47.55 FAIL | 60.35 | 23.47 / 49.48 FAIL | 59.90 |
| S4, H8 | 41.28 / 91.76 FAIL | 116.13 | 43.03 / 93.70 FAIL | 115.71 |
| S4, H9 | 14.76 / 35.04 PASS | 44.10 | 16.47 / 36.97 PASS | 43.50 |
| S4, H10 | 26.85 / 61.52 FAIL | 184.80 | 24.69 / 59.78 FAIL | 322.88 |
| S4, H11 | 33.03 / 165.52 FAIL | 231.37 | 35.03 / 167.89 FAIL | 335.25 |
| S4, H12 | 31.42 / 155.33 FAIL | 224.41 | 33.41 / 157.97 FAIL | 317.86 |

No pass/fail changes for S0..S4 on H1..H12. S3 H2 moves from 22.00 to 20.35 mV RMSE and still fails.
The end-region maxima of the full WLTP discharges and the full charge grow (S3 H11 154.13 -> 243.47
mV, H10 185.26 -> 216.88 mV): the refined breakpoints below SOC 0.2 now follow the steep
pseudo-OCV knee closely, where the coarser grid averaged it (likely cause; not tested); the H1 and
H2 end-region maxima fall.

**S5, second RC pair** (`fit_pulses` two-pair fit): two exponentials over the whole rest
(<= 3600 s), tau2 > 3 tau1, saturation factor per pair, values at the relaxation SOC: R1
6.7..61.6 mOhm, tau1 13.9..89.9 s, R2 5.2..184.0 mOhm, tau2 193..1689 s, pair-2 saturation factor
1.29..6.37, relaxation fit RMSE 0.25..2.93 mV; OCV corrected with mean(R0 + R1 + R2) at C/10. At 50 %
SOC: R1 15.03 mOhm, tau1 64.6 s, R2 8.98 mOhm, tau2 631 s (S3: R0 26.30 mOhm, R1 16.43 mOhm, tau1
81.0 s). (`README.md`, `checks.json`.)

**S6, one-state hysteresis** (`fit_hysteresis`, new). The model is the Simscape Battery R2026a
one-state hysteresis exactly as `ecm_simulate` implements it: v = OCVc(SOC) + h Mmax(SOC) +
R0 i + v1 + v2, dh/dt = rate / Q (i - |i| h), with the instantaneous term Minst = 0 (a parallel
group cannot run a nonzero instantaneous term in R2026a). Identification records only: the C/10
discharge (h0 = +1: it starts at SOC 1 right after the CC-CV charge) and the 0.3C CC-CV charge
segment (h0 = -1: it starts rested at 2.938 V after a discharge to the cut-off). The 25-pulse GITT
initial charge was NOT used, so H4 stays a hold-out. Method:
- the S5 R0 and RC voltages are simulated on each record and subtracted (IR/RC correction); for a
  given rate, h(t) is known and the corrected voltage is linear in the table values, so the centre
  OCV (25 breakpoints) and Mmax (12 knots: SOC 0, 0.05, 0.1, 0.2, ..., 1.0) follow from weighted
  linear least squares with Mmax >= 0 and a weak second-difference penalty (1e-3); every record has
  the same total weight, samples weighted by their time step;
- the rate minimises the residual over the samples with model SOC >= 0.05 (log scan 0.5..2000 and
  `fminbnd`). Below 5 % SOC the OCV is a C/10 pseudo-OCV and the S5 RC tables are held flat; on a
  probe that included them, the residual there pulled the rate to the scan bound (a model defect,
  not hysteresis). This window was fixed on the fitting records before any S6 hold-out result.

S6 parameters (`checks.json`, `engine/plant/m50t_s6.json`):

| item | value |
|---|---|
| rate (dimensionless) | 44.53; h moves 95 % between the branches over 0.0674 of SOC (3 / rate) |
| Mmax knots [mV] at SOC 0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0 | 151, 87.4, 32.2, 1.49, 20.7, 1.91, 18.7, 12.4, 0, 7.09, 18.4, 39 |
| Mmax at SOC 0.5 | 18.7 mV |
| instantaneous_v | 0 |
| initial_state in the plant file | +1 (the state after the CC-CV charge that defines SOC 1; a job sets `pack.initial_hysteresis_state` for another history) |
| centre OCV strictly increasing | true |
| fit RMSE, C/10 discharge (all / SOC >= 0.05; S5 on the same record) | 6.34 / 3.68 mV (21.70 mV) |
| fit RMSE, 0.3C CC-CV charge (all / SOC >= 0.05; S5 on the same record) | 12.72 / 6.29 mV (50.49 mV) |
| sensitivity: the GITT25 pulse train (fitting data) added as a third record | rate 36.91 (not shipped) |

Hysteresis start state of every hold-out (fixed from the record histories before any S6 result,
`study.json` `holdouts[].h0` and `h0_basis`): -1 for H5 and H10 (charges that follow a discharge),
+1 for every other record (discharges and profiles that start after the CC-CV charge). H4 is a
charge but starts on the charge branch: the GITT25 file starts resting and the voltage drifts
-0.24 mV over the 110 s before the charge onset (`checks.json` `h4_rest_drift_mv`), i.e. it relaxes
downwards after a charge.

Synthetic check (`test_ident_synthetic.m`, `logs/test_ident_synthetic_v2.log`, Part D): on a two-RC
truth with hysteresis (rate 60, Mmax 12..22 mV) S6 recovers the rate within -11.7 % (52.99) and Mmax
within 0.29 mV over SOC 0.1..0.9, and its RMSE on a charge hold-out that starts after a discharge is
0.70 mV against 30.35 mV for S5. On a truth without hysteresis (Part B) S6 finds Mmax <= 2.15 mV and
still passes (0.33 mV). Part C (two-RC truth): S5 recovers R1, R2, tau1, tau2 within 0.82, 4.87,
1.56 and 6.27 %.

### 3.3 Hold-outs

H1..H12 are unchanged (section 4). H13..H27 are the Oxford Brookes records, cell by cell: H13-H17
cell 0036 profiles 1-5 (A123, LG HG2, Panasonic 18650PF, TU Berlin, Uniform RW), H18-H22 cell 0047,
H23-H27 cell 0048; soc0 1 (start rested after the charge to 4.2 V), h0 +1, no independent capacity
reference (capacity criterion not applicable). The full list with records, sample counts, durations,
soc0, h0 and flags is in `README.md`.

### 3.4 Rule 4: Oxford Brookes cell type (`oxford_cell_type.json`, created 2026-11-02T00:32:59Z)

Written and computed by `bms_engine.data.oxford2026_cell_type` before any model was evaluated on
these records (seen before the criterion: the authors' manifest summary and the first CSV rows, no
model output). Per cell, Q_c = the largest charge delivered to 2.5 V over its records and
d = (Q_c - E_T) / (E_M - E_T), with E_T = 4.7433 Ah (M50T full-WLTP delivered charge, Imperial
H11/H12: 4.7330 and 4.7536 Ah) and E_M = 4.8894 Ah (the Chen 2020 LG M50 C/10 capacity scaled by
the M50T dynamic/C10 ratio). Counted as M50T only if d <= 0.25, Q_c >= 4.5977 Ah, every estimated rested
start voltage is in 4.15..4.20 V, and >= 3 records end at the cut-off.

| cell | Q_c [Ah] | d | decision |
|---|---|---|---|
| 0036 | 4.6141 | -0.88 | M50T, counted (H13-H17) |
| 0047 | 4.8588 | 0.79 | cell_type_uncertain (M50-like), reported, not counted (H18-H22) |
| 0048 | 4.8355 | 0.63 | cell_type_uncertain (ambiguous), reported, not counted (H23-H27) |

Caveat: the three cells were tested together and are probably one type; 0036 passes only because it
delivers less than its two siblings (4.6141 Ah against 4.8588 and 4.8355 Ah), just above the
4.5977 Ah floor. The rule was applied as written.

The record of the working tree in which the regeneration of 2026-11-30 ran was computed from the
data on 2026-11-29 (`created_utc` 2026-11-29T14:41:07Z): `runs/` is not in git and that tree had no
record (section 6). It holds the criterion, the thresholds, the values of the table above and the
decision of 2026-11-02; the plant files of S1..S6, which carry the content of the decision, kept
their bytes.

**Sensitivity of the shipped stage to this decision (reported, never applied).** The study
recomputes rule 2 (the strict maps) and rule 3 (the shipped stage) for three counted sets that
differ only in the Oxford cells; criteria, the 60 s minimum and every other flag stay as fixed
(`rule4_sensitivity` in `validity_maps.json`, `shipped_stage.json` and
`engine/plant/shipped_stage.json`):

| case | Oxford cells counted | shipped stage | validated bins of the shipped stage | coverage of the shipped stage | coverage of S5, S6, S7 |
|---|---|---|---|---|---|
| as decided (the recorded decision) | 0036 | S7 | [0.3, 0.4) -1.4979..+0.5088 C; [0.4, 0.5) -1.4972..+0.5092 C | 0.4013 | 0.2007, 0.2007, 0.4013 |
| no Oxford cell counted | none | S6 | [0.2, 0.3) -1.3191..+0.4825 C; [0.3, 0.4) -1.3190..+0.4826 C; [0.4, 0.5) -1.3189..+0.4825 C | 0.5405 | 0.1802, 0.5405, 0.3603 |
| all three counted | 0036, 0047, 0048 | S7 | [0.4, 0.5) -1.4973..+0.5092 C | 0.2006 | 0, 0, 0.2006 |

In plain words: S7 and its two-bin map follow from counting Oxford cell 0036. With no Oxford cell
counted, S6 would ship with 3 validated bins (SOC 0.2..0.5); S7 would keep its two bins and S5 its
one bin, each with the narrower C-rate range of the Imperial hold-outs, because the C-rate
extremes of those bins would come from the Imperial WLTP hold-outs H11 (largest discharge rate)
and H12 (largest regen rate) instead of from cell 0036 (`study_bins.csv`). With all three Oxford
cells counted, S7 ships with the one bin [0.4, 0.5); it loses [0.3, 0.4) to H23 of cell 0048 (RMSE
20.34 mV there), and no other stage validates any bin. Before S7 existed the three cases gave S5
with one bin, S6 with three bins and, with all three counted, the fallback S3 with an empty map.
The decision was fixed before any model result (rule 4, section 3.1) and is kept; the sensitivity
is reported next to it and changes neither the counted flags, nor the maps, nor the shipped stage.

### 3.5 Results per stage and hold-out (core SOC 0.1..0.9)

RMSE / max |error| in mV (`study_holdouts.csv`); **bold** = PASS (all applicable criteria). Stage
capacities: S0 5.0000 Ah, S1..S3 4.8600 Ah, S4 4.8436 Ah, S5, S6 and S7 4.8600 Ah.

| hold-out | S0 | S1 | S2 | S3 | S4 | S5 | S6 | S7 |
|---|---|---|---|---|---|---|---|---|
| H1 (primary) | 347.03 / 603.70 | 37.05 / 55.20 | 33.99 / 51.49 | **14.37 / 30.71** | 31.29 / 82.65 | **19.18 / 47.11** | 15.66 / 52.03 | **9.13 / 23.19** |
| H2 | 321.56 / 513.49 | 44.56 / 59.05 | 40.59 / 55.02 | 20.35 / 32.90 | 38.88 / 78.30 | **19.62 / 41.85** | 20.93 / 44.52 | **10.00 / 19.70** |
| H3 (aged) | 287.20 / 476.40 | 74.23 / 214.12 | 69.87 / 203.45 | 49.06 / 165.08 | 70.10 / 238.19 | 38.96 / 139.97 | 33.56 / 139.36 | 42.80 / 167.58 |
| H4 | 169.80 / 184.95 | 93.47 / 103.44 | 91.42 / 101.14 | 41.29 / 51.47 | 24.34 / 32.89 | 20.61 / 28.81 | **8.52 / 11.21** | 32.38 / 43.32 |
| H5 | 152.85 / 180.86 | 56.96 / 64.50 | 55.03 / 62.28 | **7.83 / 31.26** | **17.47 / 47.46** | 26.44 / 47.41 | 31.52 / 38.66 | **15.33 / 39.24** |
| H6 | 88.85 / 124.54 | 22.82 / 61.09 | 21.21 / 55.84 | **10.23 / 33.53** | 23.84 / 49.95 | **19.68 / 37.34** | **9.34 / 26.42** | **8.79 / 25.12** |
| H7 | 89.14 / 124.89 | 22.75 / 60.40 | 21.15 / 55.14 | **10.00 / 33.07** | 23.47 / 49.48 | **19.31 / 37.10** | **9.08 / 26.18** | **8.50 / 24.88** |
| H8 (10 degC) | 76.42 / 117.31 | 37.40 / 106.62 | 35.20 / 99.53 | 28.77 / 77.29 | 43.03 / 93.70 | 38.83 / 81.73 | 27.99 / 68.85 | 27.78 / 65.32 |
| H9 (40 degC) | 95.20 / 131.26 | 20.11 / 44.83 | **19.09 / 39.73** | **7.35 / 23.27** | **16.47 / 36.97** | **12.40 / 28.74** | **6.43 / 22.51** | **5.37 / 18.59** |
| H10 | 490.25 / 759.07 | 105.03 / 220.91 | 102.46 / 214.55 | 50.36 / 149.83 | 24.69 / 59.78 | 16.17 / 70.64 | **8.60 / 24.32** | 27.01 / 68.56 |
| H11 | 356.08 / 566.41 | 20.99 / 140.78 | 19.03 / 115.81 | 14.06 / 94.23 | 35.03 / 167.89 | 18.09 / 82.13 | 13.04 / 94.58 | 17.53 / 100.29 |
| H12 | 357.23 / 570.29 | 20.51 / 146.84 | 18.60 / 121.04 | 12.81 / 94.52 | 33.41 / 157.97 | 16.95 / 80.07 | 12.03 / 93.45 | 15.92 / 91.83 |
| H13 | 281.59 / 475.43 | 87.50 / 250.55 | 80.66 / 228.92 | 39.38 / 153.24 | 58.93 / 225.55 | 34.61 / 107.10 | 38.50 / 114.39 | 32.28 / 139.50 |
| H14 | 319.17 / 526.45 | 49.20 / 212.44 | 45.52 / 191.51 | 34.73 / 154.53 | 55.63 / 221.77 | 33.39 / 131.27 | 31.03 / 138.62 | 35.48 / 159.54 |
| H15 | 345.88 / 558.44 | 25.99 / 149.83 | 24.52 / 133.04 | 24.15 / 120.58 | 43.40 / 193.70 | 26.79 / 112.89 | 23.82 / 122.88 | 28.63 / 136.06 |
| H16 | 307.98 / 506.39 | 54.99 / 231.79 | 50.80 / 209.95 | 34.71 / 166.15 | 55.14 / 242.12 | 31.53 / 138.64 | 30.36 / 143.42 | 32.77 / 161.98 |
| H17 | 283.34 / 488.78 | 79.11 / 244.81 | 72.80 / 217.30 | 36.59 / 157.43 | 56.63 / 234.87 | 32.13 / 115.31 | 35.59 / 120.00 | 30.40 / 146.56 |
| H18 (uncertain) | 311.93 / 512.62 | 62.72 / 109.91 | 56.52 / 101.42 | **18.50 / 39.35** | 30.96 / 56.76 | 36.05 / 71.08 | 43.93 / 74.31 | **19.63 / 39.77** |
| H19 (uncertain) | 355.65 / 601.16 | 22.15 / 50.55 | 19.82 / 51.94 | **12.01 / 43.34** | **19.93 / 47.32** | 25.98 / 64.02 | 31.49 / 62.86 | **13.83 / 33.02** |
| H20 (uncertain) | 380.94 / 616.94 | 22.65 / 91.60 | 23.57 / 89.36 | 16.10 / 73.98 | **11.25 / 31.69** | 17.06 / 76.30 | 19.70 / 59.38 | **12.06 / 37.99** |
| H21 (uncertain) | 341.96 / 556.70 | 27.07 / 58.00 | 23.61 / 52.34 | **12.09 / 41.68** | 23.66 / 63.09 | 25.23 / 58.00 | 31.17 / 64.51 | **12.96 / 29.85** |
| H22 (uncertain) | 314.23 / 528.92 | 55.14 / 87.07 | 49.53 / 80.51 | **17.77 / 43.54** | 30.14 / 62.20 | 35.70 / 79.13 | 43.15 / 78.87 | **19.88 / 44.71** |
| H23 (uncertain) | 313.56 / 513.84 | 61.07 / 106.54 | 54.89 / 98.28 | **18.02 / 38.15** | 29.51 / 55.56 | 37.30 / 71.79 | 45.38 / 76.50 | 21.02 / 39.97 |
| H24 (uncertain) | 354.58 / 599.27 | 22.19 / 48.80 | **19.70 / 47.31** | **11.17 / 37.28** | 20.57 / 52.42 | 25.20 / 58.65 | 30.69 / 61.42 | **13.10 / 31.27** |
| H25 (uncertain) | 376.96 / 608.20 | 19.38 / 64.46 | 20.16 / 62.90 | **12.22 / 48.98** | **13.55 / 42.65** | 13.92 / 55.55 | **16.19 / 44.59** | **8.55 / 21.78** |
| H26 (uncertain) | 341.37 / 555.44 | 27.16 / 55.61 | 23.63 / 51.23 | **11.69 / 38.55** | 23.93 / 67.28 | 24.82 / 56.79 | 30.81 / 61.85 | **12.61 / 27.19** |
| H27 (uncertain) | 315.12 / 529.47 | 54.15 / 85.38 | 48.54 / 78.69 | **17.33 / 42.82** | 29.20 / 59.19 | 36.40 / 78.81 | 43.99 / 79.35 | 20.63 / 44.58 |

Passes per stage: S0 none; S1 none; S2 H9, H24; S3 H1, H5, H6, H7, H9, H18, H19, H21..H27; S4 H5,
H9, H19, H20, H25; S5 H1, H2, H6, H7, H9; S6 H4, H6, H7, H9, H10, H25; S7 H1, H2, H5, H6, H7, H9,
H18..H22, H24, H25, H26. First stage passing on H1: S3 (S5 and S7 pass H1 too; S6 fails H1 on its
maximum, 52.03 mV). Capacity error where it applies is as in v1 (`study_holdouts.csv`): S1..S3,
S5, S6, S7 +4.38 % on H3 and +0.08..+0.29 % on the Expt 4 hold-outs; S0 fails the capacity
criterion on H5..H7 and H9..H12. Overlays: `study_overlay.png` (H1) and `study_overlay_<j>.png`
(H<j>), stages S0..S7 in fixed colours.

What S6 changes: the charge hold-outs that start on the other branch or from rest now pass (H4
41.29 -> 8.52 mV with S3, H10 50.36 -> 8.60 mV) and the 25 degC WLTP discharges improve slightly
(H6 9.34, H7 9.08 mV). It loses H1 (max 52.03 mV at model SOC 0.588, `study.json`) and H5, a CC
charge from SOC 0.77 straight after the first WLTP discharge (RMSE 31.52 mV against 7.83 mV for S3;
criterion 20 mV).

What S7 changes against S5, on which it is built: the discharge records of the fitted cell and the
25 degC drive cycles from full, H6 and H7, improve by about half (H1 19.18 -> 9.13 mV, H2 19.62 ->
10.00 mV, H6 19.68 -> 8.79 mV, H7 19.31 -> 8.50 mV) and H5 now passes; the charge hold-outs H4 and
H10 get worse (20.61 -> 32.38 mV, 16.17 -> 27.01 mV), and so does the largest error of H11..H17.
Section 7.5 has the comparison record by record and section 7.7 what is worse.

### 3.6 Per-bin results and the strict validity map of every stage

Per (stage, hold-out, bin) metrics: `study_bins.csv`; maps: `validity_maps.json` (`maps`) and
`engine/plant/m50t_s<k>.json` `validity`. Counted hold-outs: H1, H2, H4, H5, H6, H7, H10, H11, H12
and H13..H17 (cell 0036); not counted for any stage: H3 (aged), H8, H9 (other temperature), H18..H27
(cell type uncertain); for S0 also H5..H7 and H10..H12 (capacity error +3.08..+3.18 %). Each cell
below: **V** (validated, number of assessed counted hold-outs) or the failing counted hold-outs out
of the assessed ones.

| SOC bin | S0 | S1 | S2 | S3 | S4 | S5 | S6 | S7 |
|---|---|---|---|---|---|---|---|---|
| [0.0, 0.1) | 4/4 fail: H1 H2 H14 H15 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 9/10 fail: H1 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 |
| [0.1, 0.2) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 8/10 fail: H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 8/10 fail: H10 H11 H12 H13 H14 H15 H16 H17 | 8/10 fail: H2 H11 H12 H13 H14 H15 H16 H17 | 8/10 fail: H10 H11 H12 H13 H14 H15 H16 H17 |
| [0.2, 0.3) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 8/10 fail: H1 H2 H10 H11 H13 H14 H16 H17 | 5/10 fail: H10 H13 H14 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 3/10 fail: H11 H12 H15 | **V** (10) | 1/10 fail: H10 |
| [0.3, 0.4) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 6/10 fail: H2 H10 H13 H14 H16 H17 | 9/10 fail: H1 H2 H11 H12 H13 H14 H15 H16 H17 | **V** (10) | 1/10 fail: H13 | **V** (10) |
| [0.4, 0.5) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 7/10 fail: H1 H2 H10 H13 H14 H16 H17 | 9/10 fail: H1 H2 H11 H12 H13 H14 H15 H16 H17 | 1/10 fail: H1 | 2/10 fail: H13 H17 | **V** (10) |
| [0.5, 0.6) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 8/10 fail: H1 H2 H10 H11 H12 H13 H16 H17 | 5/10 fail: H2 H10 H13 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 7/10 fail: H1 H2 H10 H13 H14 H16 H17 | 6/10 fail: H1 H2 H13 H14 H16 H17 | 1/10 fail: H10 |
| [0.6, 0.7) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 7/10 fail: H1 H2 H10 H13 H14 H16 H17 | 2/10 fail: H2 H10 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 6/10 fail: H1 H2 H13 H14 H16 H17 | 6/10 fail: H1 H2 H13 H14 H16 H17 | 3/10 fail: H10 H13 H17 |
| [0.7, 0.8) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 12/13 fail: H1 H2 H5 H6 H7 H10 H11 H12 H13 H14 H16 H17 | 11/13 fail: H1 H2 H5 H6 H7 H10 H11 H12 H13 H16 H17 | 1/13 fail: H10 | 5/13 fail: H1 H5 H6 H7 H11 | 3/13 fail: H5 H6 H7 | 3/13 fail: H5 H13 H17 | 1/13 fail: H5 |
| [0.8, 0.9) | 8/8 fail: H1 H2 H4 H13 H14 H15 H16 H17 | 13/14 fail: H1 H2 H4 H5 H6 H7 H10 H11 H12 H13 H14 H16 H17 | 11/14 fail: H1 H2 H4 H5 H6 H7 H10 H13 H14 H16 H17 | 2/14 fail: H4 H10 | 10/14 fail: H1 H2 H4 H6 H7 H10 H11 H14 H16 H17 | 4/14 fail: H1 H2 H4 H5 | 1/14 fail: H5 | 2/14 fail: H4 H10 |
| [0.9, 1.0) | 8/8 fail: H1 H2 H4 H13 H14 H15 H16 H17 | 11/14 fail: H1 H2 H4 H5 H6 H7 H10 H13 H14 H16 H17 | 10/14 fail: H1 H2 H4 H5 H6 H7 H10 H13 H16 H17 | 10/14 fail: H1 H2 H4 H6 H7 H10 H13 H14 H16 H17 | 11/14 fail: H1 H2 H6 H7 H11 H12 H13 H14 H15 H16 H17 | 11/14 fail: H1 H2 H6 H7 H11 H12 H13 H14 H15 H16 H17 | 1/14 fail: H5 | 2/14 fail: H4 H10 |

Validity maps (rule "strict-per-bin v2", temperature 25..25 degC):

| stage | validated bins and C-rate range | evidence (counted hold-outs assessed) | coverage | empty |
|---|---|---|---|---|
| S0 | none | - | 0 | true |
| S1 | none | - | 0 | true |
| S2 | none | - | 0 | true |
| S3 | none | - | 0 | true |
| S4 | none | - | 0 | true |
| S5 | [0.3, 0.4): -1.4979..+0.5088 C | H1, H2, H10, H11, H12, H13, H14, H15, H16, H17 | 0.2006697 | false |
| S6 | [0.2, 0.3): -1.4973..+0.5094 C | H1, H2, H10, H11, H12, H13, H14, H15, H16, H17 | 0.2006687 | false |
| S7 | [0.3, 0.4): -1.4979..+0.5088 C; [0.4, 0.5): -1.4972..+0.5092 C | H1, H2, H10, H11, H12, H13, H14, H15, H16, H17 (in both bins) | 0.4013102 | false |

Per-bin RMSE / max [mV] of five counted hold-outs for S3, S5 and S6 (`study_bins.csv`; "-" = less
than 60 s in the bin; the same five hold-outs for S7, next to S5, are in section 7.5):

| bin | S3 H1 | S3 H2 | S3 H10 | S3 H11 | S3 H13 | S5 H1 | S5 H2 | S5 H10 | S5 H11 | S5 H13 | S6 H1 | S6 H2 | S6 H10 | S6 H11 | S6 H13 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| [0.0, 0.1) | 125.54 / 243.25 | 18.81 / 47.39 | 153.79 / 216.88 | 68.27 / 243.47 | 207.17 / 329.85 | 126.80 / 227.10 | 46.31 / 63.16 | 91.17 / 233.03 | 48.67 / 200.69 | 154.04 / 266.64 | 60.35 / 127.77 | 24.18 / 44.27 | 65.51 / 327.95 | 90.84 / 292.53 | 164.93 / 280.42 |
| [0.1, 0.2) | 11.25 / 18.04 | 7.11 / 16.72 | 85.53 / 149.83 | 26.72 / 94.23 | 89.90 / 153.24 | 8.21 / 19.28 | 17.93 / 29.01 | 29.47 / 70.64 | 28.23 / 82.13 | 58.61 / 107.10 | 14.40 / 29.85 | 26.06 / 32.70 | 18.15 / 24.32 | 26.07 / 94.58 | 52.04 / 114.39 |
| [0.2, 0.3) | 14.03 / 17.77 | 16.15 / 20.14 | 56.95 / 66.26 | 13.83 / 31.21 | 36.52 / 58.84 | 9.81 / 15.42 | 5.43 / 8.92 | 17.94 / 25.34 | 21.41 / 38.97 | 13.50 / 32.80 | 1.19 / 2.39 | 4.68 / 6.94 | 5.42 / 11.53 | 14.99 / 31.30 | 11.04 / 22.66 |
| [0.3, 0.4) | 12.31 / 22.26 | 23.27 / 25.90 | 31.43 / 45.02 | 10.99 / 33.19 | 21.90 / 32.90 | 13.34 / 18.96 | 10.35 / 13.62 | 7.04 / 14.16 | 16.59 / 36.65 | 13.97 / 23.04 | 4.94 / 9.11 | 4.61 / 7.36 | 9.40 / 11.81 | 8.46 / 28.32 | 27.03 / 38.13 |
| [0.4, 0.5) | 21.42 / 22.10 | 28.34 / 30.52 | 35.86 / 46.16 | 11.52 / 33.76 | 28.90 / 39.84 | 23.16 / 25.15 | 10.96 / 14.62 | 6.59 / 13.64 | 18.98 / 37.62 | 19.65 / 31.30 | 8.29 / 9.73 | 8.57 / 20.07 | 4.48 / 5.43 | 8.33 / 23.97 | 34.45 / 49.20 |
| [0.5, 0.6) | 14.29 / 30.71 | 31.97 / 32.90 | 51.62 / 54.39 | 11.68 / 33.74 | 38.27 / 46.29 | 21.63 / 47.11 | 24.00 / 39.49 | 20.33 / 23.31 | 12.99 / 30.92 | 42.79 / 57.92 | 17.81 / 52.03 | 32.84 / 42.40 | 2.49 / 5.21 | 8.66 / 26.84 | 53.23 / 62.56 |
| [0.6, 0.7) | 19.31 / 29.30 | 20.83 / 30.60 | 47.14 / 54.36 | 11.43 / 33.42 | 18.68 / 31.78 | 33.21 / 41.29 | 33.75 / 41.85 | 12.20 / 19.73 | 8.93 / 20.08 | 53.47 / 64.46 | 37.00 / 43.95 | 37.57 / 44.52 | 7.94 / 10.70 | 13.33 / 27.80 | 57.67 / 67.26 |
| [0.7, 0.8) | 10.18 / 23.90 | 5.28 / 9.63 | 30.30 / 34.84 | 9.98 / 31.27 | 18.91 / 32.24 | 15.94 / 30.89 | 16.13 / 30.34 | 12.97 / 19.79 | 15.15 / 32.94 | 18.52 / 35.49 | 9.86 / 22.00 | 12.20 / 22.86 | 6.49 / 10.64 | 5.28 / 21.42 | 25.55 / 45.82 |
| [0.8, 0.9) | 13.43 / 16.82 | 13.12 / 16.46 | 40.65 / 46.45 | 7.95 / 31.62 | 8.30 / 16.23 | 23.28 / 30.84 | 22.96 / 30.29 | 8.85 / 17.97 | 16.37 / 35.28 | 9.31 / 20.68 | 8.72 / 18.59 | 8.41 / 18.04 | 3.72 / 7.10 | 7.55 / 24.36 | 10.55 / 20.32 |
| [0.9, 1.0] | 25.78 / 38.49 | 25.16 / 37.58 | 30.48 / 52.40 | 13.24 / 24.45 | 25.31 / 44.26 | 35.54 / 50.09 | 34.92 / 49.20 | 14.20 / 29.23 | 27.65 / 36.19 | 32.70 / 53.37 | 7.92 / 18.05 | 7.31 / 16.70 | 6.44 / 10.10 | 5.79 / 23.75 | 7.15 / 21.30 |

Reading the maps:
- S3, the v1 shipped stage, validates no bin under the strict rule. The full CC-CV charge H10 fails
  it in every bin; the counted Oxford cell 0036 (H13..H17) fails it in most bins.
- S6 failing counted hold-outs from SOC 0.2 up: none in [0.2, 0.3), H13 in [0.3, 0.4), H13 and
  H17 in [0.4, 0.5), six (H1, H2, H13, H14, H16, H17) in [0.5, 0.6) and [0.6, 0.7) (H1, H2 RMSE
  37.00 / 37.57 mV in [0.6, 0.7)), H5, H13 and H17 in [0.7, 0.8), only H5 in [0.8, 0.9) and
  [0.9, 1.0]. S6 has the fewest failures of all stages only in [0.2, 0.3), [0.8, 0.9) and
  [0.9, 1.0]; S5 has fewer in [0.3, 0.5) (0 and 1) and S3 fewer in [0.5, 0.8) (5, 2 and 1).
- S7 validates [0.3, 0.4) and [0.4, 0.5). Its failing counted hold-outs from SOC 0.2 up are charge
  records in five of the six other bins: H10 in [0.2, 0.3) and [0.5, 0.6), H5 in [0.7, 0.8), H4
  and H10 in [0.8, 0.9) and [0.9, 1.0]; in [0.6, 0.7) H10, H13 and H17 fail. S7 has the fewest
  failures of all stages in [0.4, 0.5) and [0.5, 0.6) (0 and 1), as few as S5 in [0.3, 0.4) (0)
  and as S3 in [0.7, 0.8) (1). S6 has fewer in [0.2, 0.3), [0.8, 0.9) and [0.9, 1.0] (0, 1 and 1
  against 1, 2 and 2) and S3 in [0.6, 0.7) (2 against 3). Section 7.7 lists the failing records
  with their values.
- The C-rate range of every validated bin (S5, S6 and S7) comes from the Oxford profiles of cell
  0036 (peak discharge -7.2796 A in H13, `study.json`) and their regen; no Imperial hold-out
  reaches it in those bins.

### 3.7 Shipped stage (rule 3, `engine/plant/shipped_stage.json`)

**S7 is shipped** (since the regeneration of 2026-11-30; S5 before). Coverage by stage: S1..S4 0;
S5 0.20066968 and S6 0.20066873 (one validated bin each); S7 0.40131016 (two validated bins). S7
has the largest coverage and is shipped with `validity.empty = false` and the validated bins SOC
[0.3, 0.4), -1.4979..+0.5088 C, and [0.4, 0.5), -1.4972..+0.5092 C, at 25 degC. The decision text
written by `select_shipped_stage` (`basis`): "S7 has the largest validated coverage, 0.4013 (2
validated bins); next S5 0.2007 (1 validated bin), 0.2 lower". H1 passes for S3, S5 and S7
(`h1_pass_stages`), which only matters for the empty-map fallback that did not apply.

Among S1..S6, the decision until 2026-11-30, rule 3 picked S5 over S6 on the sixth significant
digit of the coverage: both bins have the same ten counted hold-outs and nearly the same extreme
currents, the difference of 9.5e-07 is above the 1e-12 tie tolerance, and the rule was applied as
fixed. A wider tie tolerance would still have shipped S5, because ties go to the lower stage
number. The decision text of that time printed enough decimals to tell the two apart: "S5 has the
largest validated coverage, 0.200670 (1 validated bin); next S6 0.200669 (1 validated bin),
9.5e-07 lower" (the files of the 2026-11-02 regeneration read "S5 has the largest validated
coverage 0.2007 (1 bins)", which made the decision look like a tie; the regeneration of 2026-11-03
changed only this text). The plant files of S1..S6 still record this decision in
`identified_from.shipped_stage` (section 7.8).

The shipped stage rests on the rule-4 decision (section 3.4, `rule4_sensitivity` in
`shipped_stage.json`): with Oxford cell 0036 counted, as recorded, rule 3 ships S7 with its two
bins; with no Oxford cell counted it would ship S6 with 3 validated bins (SOC 0.2..0.5, coverage
0.5405 against 0.3603 for S7); with all three Oxford cells counted it ships S7 with one bin
([0.4, 0.5), coverage 0.2006). The decision was fixed before any model result and is applied as
recorded.

Consequence for the closed loop: an outcome claim is gated as inside only while every cell of every
group stays in SOC 0.3..0.5 and within the C-rate range of the bin it is in, -1.4979..+0.5088 C in
[0.3, 0.4) and -1.4972..+0.5092 C in [0.4, 0.5) (`bms_core.oracle.plant_validity`); outside it, the
gate reports PLANT_OUT_OF_VALIDITY (PLANT_UNVALIDATED is reserved for a stage with an empty map,
such as S3 used by the example scenarios).

### 3.8 Cell-to-cell spread v2 (`runs/ident_m50t_spread/`, `engine/plant/m50t_spread.json`)

`run_m50t_spread` now also fits two RC pairs on every BoL cell's GITT25 (25 cells: Expt 5 A..H, Expt 1
A B D E F J K L M, Expt 4 A..H). The one-pair values (capacity, R0, R1, tau1) are unchanged
from v1 (`before_v2_2026-11-02/plant_m50t_spread.json`). Two-pair values at SOC 0.5 (log
`spread_v2.log`, `spread.json`):

| group | n | R1 [mOhm] (std %) | R2 [mOhm] (std %) | tau1 [s] (std %) | tau2 [s] (std %) | R1 + R2 [mOhm] (std %) | R-weighted tau [s] (std %) |
|---|---|---|---|---|---|---|---|
| Expt 5 (0-100) | 8 | 14.88 (1.37) | 8.84 (2.29) | 63.3 (1.76) | 638 (1.92) | 23.72 (1.45) | 278 (2.36) |
| Expt 1 (0-30) | 9 | 14.78 (2.76) | 8.78 (2.84) | 62.7 (3.16) | 634 (1.77) | 23.56 (2.70) | 276 (1.37) |
| Expt 4 | 8 | 14.74 (2.79) | 8.81 (3.36) | 62.5 (2.96) | 647 (1.97) | 23.55 (2.87) | 281 (2.13) |
| all | 25 | 14.80 (2.35) | 8.81 (2.76) | 62.8 (2.66) | 640 (1.99) | 23.61 (2.36) | 278 (2.08) |

`m50t_spread.json` gains `rc_pct_std` 2.356 (spread of R1 + R2: one job percent deviation `rc_pct`
scales every RC resistance of a cell) and `tau_pct_std` 2.076 (spread of the R-weighted time
constant (R1 tau1 + R2 tau2) / (R1 + R2): `tau_pct` scales every time constant), plus `two_rc`
{r1 2.345, r2 2.758, tau1 2.656, tau2 1.992 %}. Kept: capacity_pct_std 0.387, r0_pct_std 1.582,
r1_pct_std 2.857, tau1_pct_std 2.753 (one pair).

The spread was not identified again with the rules of S7. These statistics are those of the free
two-pair fit on every cell (the rule of S5), the regeneration of 2026-11-30 reproduced them, and
`m50t_spread.json` kept its bytes. A job that uses the shipped S7 scales the tables of S7 with
deviations drawn from them; for most of the SOC range the tau2 of S7 is the pulse duration, a
bound of the method and not a property measured cell by cell.

### 3.9 Limitations and physically odd findings (v2)

The limits that the two rules of S7 bring with them are in section 7.9; this list is that of model
v2, brought up to the eight stages where it names the shipped stage.

- **The counted Oxford cell is the worst-fitting one.** Cell 0036 (H13..H17), the only Oxford cell
  counted by rule 4, fails every stage (core RMSE 24.15..39.38 mV with S3, 28.63..35.48 mV with
  S7), while the two uncertain cells 0047/0048 pass S3 on 9 of 10 records and S7 on 8 of 10. Cell
  0036 delivered 4.6141 Ah against the model's 4.8600 Ah, so the Coulomb-counted model SOC runs
  ahead of the cell towards the end of each profile (likely cause of its low-SOC errors; not
  tested). Rule 4 counted the cell that differs most from the Imperial M50T reference capacity,
  because the rule tests "not M50-like" rather than "M50T-like".
- **The shipped stage hangs on that one classification.** S7 and its two-bin map follow from
  counting cell 0036. With no Oxford cell counted, S6 would ship with 3 validated bins (SOC
  0.2..0.5, coverage 0.5405); with all three Oxford cells counted, S7 ships with the one bin
  [0.4, 0.5) and no other stage validates a bin (section 3.4, `rule4_sensitivity`). The decision
  was fixed before any model result and is kept; the report prints the same three cases in section
  1c next to the decision.
- **S5/S6 fail around SOC 0.5..0.7 on 0.5C discharges.** S5 and S6 fail H1 and H2 in [0.5, 0.7)
  (S6 H1 RMSE 37.00 mV in [0.6, 0.7)), where S3 passes H1. The two-pair fit is not smooth there
  (`study.json` `pulse_fit.two_rc`): from relaxation SOC 0.6294 to 0.7941 tau1 falls from 54.4 to
  13.9 s and tau2 from 1688.9 to 192.7 s, and at 0.8353 they return to 89.9 / 802.7 s; S6 inherits
  the S5 dynamics (likely cause; not tested in the round of 2026-11-02). The candidates of
  2026-11-30 tested it (`runs/rule_candidates/summary.json`, per-bin values): with only the RC rule
  changed, tau2 bounded by the pulse duration, H1 and H2 pass in both bins (RMSE 10.28 and
  16.39 mV on H1, 14.43 and 15.35 mV on H2); with only the OCV rule changed they still fail (20.75
  and 37.09 mV on H1, 35.62 and 37.63 mV on H2). S7 has both changes: 6.79 and 11.71 mV on H1,
  10.15 and 10.64 mV on H2 (section 7.5).
- **S6 Mmax alternates between knots** (1.49, 20.7, 1.91, 18.7, 12.4, 0 mV at SOC 0.2..0.7) and is
  151 mV at SOC 0 and 39 mV at SOC 1. Physical hysteresis of a Si-graphite cell should vary smoothly;
  the knots absorb the rate-dependent RC error between the C/10 discharge and the 0.3C charge, and
  the end values absorb the pseudo-OCV at SOC 0 and the start of the C/10 discharge. A stronger
  smoothness penalty raised the fit residual on the fitting records (probe only, not shipped).
- **The rate is identified from full reversals only.** Both fitting records reverse h at the SOC
  ends; no fitting record reverses in mid-SOC. The rate is 44.53 (36.91 with the GITT25 pulse train
  added). H5, a charge from SOC 0.77 straight after a WLTP discharge (no rest, h0 = -1), fails S6
  with an RMSE of 31.52 mV (criterion 20 mV; its max |error| of 38.66 mV is within 50 mV) while S3
  (discharge-branch OCV) fits it with an RMSE of 7.83 mV (`study_holdouts.csv`): either the cell
  stays near the discharge branch on a short partial reversal, or the unrelaxed slow polarisation
  of the preceding discharge (the model starts relaxed) explains it (not tested). The one-state
  model has no minor loops.
- **Instantaneous hysteresis is fixed at 0** because R2026a cannot initialise a parallel group with a
  nonzero instantaneous term; the closed loop rejects it (`bms_engine:runJob:instantaneousHysteresis`).
- **The plant hysteresis start state is +1.** Correct for any scenario that starts after a full
  charge; a scenario that starts after a discharge must set `pack.initial_hysteresis_state = -1`.
- **The shipped map is two SOC bins.** S7 validates SOC 0.3..0.5 (S5, shipped until 2026-11-30,
  one bin: 0.3..0.4), so most closed-loop outcome claims (COV at the top, CUV at the bottom) are
  still INCONCLUSIVE (PLANT_OUT_OF_VALIDITY). The closed-loop suite of 2026-11-03, which ran on S5
  (`runs/SUITE-B-20261103-164352`, `suite_result.json`), had 6 of its 7 outcome-bound checks
  (CHK-OUTCOME-BOUND) INCONCLUSIVE: the three on S5 (SCN-CL-COV-SAFE-01, SCN-CL-CUV-SAFE-01,
  SCN-CL-OCC-VALIDITY-DEMO-01) with PLANT_OUT_OF_VALIDITY, and the three examples that pin S3,
  whose map is empty (SCN-COV-CL-301, SCN-OCD-CL-302, SCN-COV-CL-303), with PLANT_UNVALIDATED. The
  seventh, the positive control SCN-CL-OCD-VALIDITY-INSIDE-01, stayed inside the validated bin and
  was judged PASS (lowest group voltage 3.4154 V against the 2.0 V bound, far from the limit).
  This document quotes no closed-loop result on S7: the generated scenarios were made again on S7
  on 2026-11-30 (9 scenarios, not yet run in the closed loop), and the closed-loop baseline of
  2026-11-10 keeps the stage it was recorded on, S5 (its suite 1 runs the byte copies in
  `tests/fixtures/generated_b_s5`).
- **Bottom bin [0, 0.1) is validated for no stage.** Every counted hold-out that reaches it fails
  there for every stage, with one exception (H2 with S3: 18.81 / 47.39 mV). For S0..S6 the reasons
  are the C/10 pseudo-OCV below about 5 % SOC (the rested cell sits near 2.94 V, the C/10 curve
  ends at 2.5 V) and the flat RC tables below SOC 0.0136; the refined breakpoints make the
  end-region maxima of H10..H12 larger (section 3.2). S7 puts its lowest anchor on that rested
  voltage (2.9448 V at SOC 0.0136) and is closer in this bin on H1 and H2 (RMSE 46.26 and 33.72 mV
  against 126.80 and 46.31 mV with S5) but further away on the drive cycles to the cut-off and on
  cell 0036 (H11 115.79 mV against 48.67 mV), and every one still fails (section 7.7).
- **Temperature.** No temperature dependence: the plant files have a temperature axis (0, 25 and
  45 degC, `temp_bp_k`), but its 0 and 45 degC columns are copies of the identified 25 degC column
  (`notes` of `engine/plant/m50t_s<k>.json`); H8 (10 degC) fails every stage; H9 (40 degC) passes
  several but is not counted.
- **Ageing.** H3 (after 78 cycles) fails every stage; its capacity error is the ageing of the cell.
- **One identification cell.** Everything is identified on Expt 5 cell D; the Expt 4 and Oxford
  hold-outs and the 25-cell spread show how far other cells are from it.
- `jsonencode` writes 1-element struct arrays as JSON objects; readers must accept both. The plant
  `validity.map` and `validity.bins` are always written as arrays.

## 4. Hold-outs H1..H12 (never used for fitting)

| id | label | record | samples | duration [s] | soc0 | h0 | capacity reference [Ah] | capacity check | flags |
|---|---|---|---|---|---|---|---|---|---|
| H1 | GITT 5-pulse (BoL, cell D) | Expt 5 RPT0 5-pulse GITT, pulse segment | 91056 | 43124 | 1.0000 | +1 | 4.8600 (fitting capacity) | n/a | **primary**, discharge |
| H2 | 0.5C discharge (BoL, cell D) | Expt 5 RPT0 0.5C discharge | 6896 | 6893 | 1.0000 | +1 | 4.8600 (fitting capacity) | n/a | discharge |
| H3 | Hybrid CC-pulse 0.5C (RPT1, after 78 cycles, cell D) | Expt 5 RPT1 hybrid CC-pulse 0.5C | 66002 | 6567 | 1.0000 | +1 | 4.6562 (RPT1 C/10) | applies | **aged**, discharge |
| H4 | charge 0.3C partial (BoL, Expt 5 cell D) | initial CC-CV charge + rest of the RPT0 25-pulse GITT file | 5868 | 11802 | 0.8186 | +1 | 4.8600 (fitting capacity) | n/a | charge |
| H5 | charge 0.3C CC to 4.2 V, no CV (Expt 4 cell D, set 1) | `first_charge` | 2090 | 2088 | 0.7731 | -1 | 4.8460 | applies | charge |
| H6 | drive cycle WLTP (Expt 4 cell D, set 1, 25 degC) | `first_discharge` | 3809 | 3804 | 1.0000 | +1 | 4.8460 | applies | mixed |
| H7 | drive cycle WLTP (Expt 4 cell E, set 1, 25 degC) | `first_discharge` | 3809 | 3804 | 1.0000 | +1 | 4.8505 | applies | mixed |
| H8 | drive cycle at 10 degC (Expt 4 cell B) | `first_discharge` | 3809 | 3804 | 1.0000 | +1 | 4.8562 | applies | **other_temperature**, mixed |
| H9 | drive cycle at 40 degC (Expt 4 cell F) | `first_discharge` | 3809 | 3804 | 1.0000 | +1 | 4.8532 | applies | **other_temperature**, mixed |
| H10 | charge 0.3C CC-CV full (Expt 4 cell D, set 1) | `first_full_charge` | 13707 | 13701 | 0.0180 | -1 | 4.8460 | applies | charge |
| H11 | drive cycle WLTP to 2.5 V (Expt 4 cell D, set 1, 25 degC) | `first_full_discharge` | 25210 | 25195 | 1.0000 | +1 | 4.8460 | applies | mixed |
| H12 | drive cycle WLTP to 2.5 V (Expt 4 cell E, set 1, 25 degC) | `first_full_discharge` | 25444 | 25429 | 1.0000 | +1 | 4.8505 | applies | mixed |

H4 starts from a rest at 4.0476 V, charges 0.8817 Ah at 0.3C to the CV cut-off, then rests 7260 s;
soc0 = 1 - 0.8817 / 4.8600 = 0.8186; it ends one sample before the S2/S3/S5/S7 fitting range of
the same file. H5 is a CC-only 0.3C charge to 4.2 V right after the first WLTP discharge (soc0
forward-anchored). H6..H9 are a 5 A step of 250 mAh plus one 3600 s WLTP pass from the rested full
state. H11/H12 run WLTP to the 2.5 V cut-off right after a CV cut-off; H10 is the CC-CV charge after
H11 from 2.626 V (soc0 end-anchored). Details per segment: `checks.json` `expt4_records`. Expt 4
capacity references (`fit_ocv` on each cell's RPT0 0.1C) equal the Performance Summary values within
1e-4 relative (asserted by the test).

## 5. Leakage guard

`provenance.json` lists every file with its SHA-256, the index range and the time range used for
fitting, for each hold-out (H1..H27) and as a capacity reference. Same-file fitting/hold-out pairs
are checked for overlap; two exist and both are disjoint (`overlap_check.passed = true`,
`pairs_checked = 2`):
- GITT25 file (sha256 `9bffee10dfc4...`): S2/S3/S5 fit 11922.1..128312.6 s, H4 120.1..11922.0 s (gap
  0.100 s).
- GITT5 file (sha256 `12c274f79d0a...`): S4/S6 fit (charge segment) 120.1..21356.1 s, H1
  21356.4..64480.7 s (gap 0.250 s).

The S6 fit uses only the C/10 discharge and the GITT5 charge segment, both already fitting data; its
sensitivity run adds the GITT25 fitting range. No Expt 4 or Oxford file is used for fitting.
`test_ident_m50t_real.m` re-checks every same-file pair.

S7 reads no new record. Its RC fit and its rested voltages come from the GITT25 fitting range above
(`provenance.json` lists that range once, under S2, S3 and S5), its curve from the C/10 discharge.
The anchor at SOC 1 is the first sample of that range, the last rest sample before the first pulse
(4.1844 V), which S2 has used since the first study as the voltage before the pulse. It is the only
sample of the rest at full charge that belongs to the fitting range: the samples before it, up to
0.1 s earlier, are hold-out H4 and are not averaged into the anchor. H4 ends in that rest, so the
table of S7 is pinned at SOC 1 to the voltage at which H4 ends. S7 is nevertheless worse than S5
on H4, in the core window (RMSE 20.61 -> 32.38 mV) and in [0.9, 1.0] (19.69 -> 25.35 mV).

## 6. How to re-run

Prerequisites: MATLAB R2026a, the data sets under `C:\Work\BMS_SILS\data\` (or `BMS_SILS_DATA`):
`zenodo_7235858`, `zenodo_10637534` (Expt 4 set 1 `.mpr` of cells B, D, E, F converted with
`tools/convert_mpr.py`), `zenodo_23627601` (`Battery_Digital_Twin.zip` and its lg_m50 data
members extracted next to it). `py -3.12 tools\get_data.py` gets, checks, extracts and converts
them in one command (README, "Public measurement data (not in git)"). The study and the tests read
the Oxford records with `oxford2026(..., Extract = false)`: the data folder is read-only input, so a
missing member stops them with a pointer to `tools\get_data.py` instead of being extracted there
(`oxford2026` called directly still extracts by default).

The rule-4 decision is read from `runs/ident_m50t_cellD/oxford_cell_type.json` (option
`Rule4File`, the same file whatever `OutDir` is), never rewritten, and copied byte for byte into
`OutDir`; it is computed from the data only when that record is missing, e.g. on a fresh clone
(`runs/` is not in git). `engine/tests/test_data_oxford.m` checks that the computation reproduces
the recorded decision.

Study (writes `runs/ident_m50t_cellD/`, copies `m50t_s1..s7.json` with the derived maps and
`shipped_stage.json` to `engine/plant/`; the first v2 generation took 177.5 s,
`logs/ident_m50t_study_v2.log`, the canonical regenerations 186.8 s on 2026-11-02, 236.1 s on
2026-11-03 and, with eight stages, 239.0 s on 2026-11-30, `logs/canonical_regeneration_<date>.log`),
then the spread (writes `runs/ident_m50t_spread/` and `engine/plant/m50t_spread.json`; 94.3 s in
the canonical regeneration of 2026-11-02 and 126.7 s in that of 2026-11-30, `spread.json`
`elapsed_s`):

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); bms_engine.ident.run_m50t_study(); bms_engine.ident.run_m50t_spread()"
```

The study prints, among other lines (regeneration of 2026-11-30; the output folder at the end of
the first and the last line is left out here):

```text
[bms_engine] identification study M50T (Imperial 0-100 cell D, RPT0): 8 stages x 27 hold-outs, first passing stage (primary GITT 5-pulse (BoL, cell D)): S3
[run_m50t_study] shipped stage (rule 3): S7 (S7 has the largest validated coverage, 0.4013 (2 validated bins); next S5 0.2007 (1 validated bin), 0.2 lower)
[run_m50t_study] rule 3 among S1..S6 only (recorded in the plant files of these stages): S5
[run_m50t_study] plant S7: 25 SOC x 3 T, n_rc 2, map 2 bins (coverage 0.4013, empty 0); m50t_cell_params loads (capacity 4.8600 Ah)
[run_m50t_study] done in 239.0 s
```

The eight rule candidates of section 7 (writes `runs/rule_candidates/`: `summary.json` and one
cell file per candidate; nothing in `engine/plant` is written):

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); bms_engine.ident.run_rule_candidates()"
```

Tests (one MATLAB process each):

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_synthetic.m')"
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_m50t_real.m')"
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_rule_candidates.m')"
```

**Deterministic plant files.** The 9 files in `engine/plant/` (`m50t_s1..s7.json`,
`shipped_stage.json`, `m50t_spread.json`) hold no wall-clock time and no machine-dependent path, so
a regeneration from unchanged code and data gives the same bytes whatever `OutDir` and `PlantDir`
are. Instead of a creation time, `identified_from` of `m50t_s<k>.json` records the generator
(`bms_engine.ident.run_m50t_study`), the repo-relative study folder `runs/ident_m50t_cellD` and study
file, the options (`SocRange`, `Cell`, `IncludeOxford`, `Criteria`, `PulseFit`), the data set DOIs
(`dataset_doi` the fitting data set 7235858, which also gives H1-H4; `holdout_dataset_dois` the
other data sets that give hold-outs, 10637534 and 23627601; `reference_dataset_dois` the rule-4
LG M50 reference 4032561, which gives no hold-out),
35 inputs with their role and SHA-256 (3 fitting records, the 27 hold-outs and 5 capacity
references; 29 distinct files), the content of the rule-4 decision (record,
criterion version, counted and `cell_type_uncertain` cells, `derived_by`), the first stage passing
H1 and the shipped stage (in the files of S1..S6 the rule-3 decision among S1..S6, "S5"; in
`m50t_s7.json` the decision among all stages, "S7", with a note that says so: section 7.8).
`m50t_spread.json` records `bms_engine.ident.run_m50t_spread`,
`runs/ident_m50t_spread`, its options and the SHA-256 of the C/10 and 25-pulse GITT files of each of
the 25 cells. `shipped_stage.json` has no creation time and carries `rule4_sensitivity`. The
creation times stay in `runs/`: `study.json`, `provenance.json`, the study `README.md` and
`spread.json`. Run records name the plant file by its SHA-256 (`result.json` `cell_file_sha256`).

Last results (2026-11-30, after the canonical regeneration with eight stages):
- `test_ident_synthetic.m`: "identification self-test PASS". Since 2026-11-30 its parts B, C and D
  also print S7 on the made-up cells (sections 7.7 and 7.9 quote Part C and Part D). Before S7:
  `logs/test_ident_synthetic_v2.log`; the reruns of 2026-11-02 and 2026-11-03 after the
  regenerations printed the same Part B-D numbers, `logs/test_ident_synthetic_2026-11-03.log`.
- `test_ident_m50t_real.m` writes study, spread and plant files into a fresh temporary folder and
  never writes `engine/plant` or `runs/`. It checks (a) that every file in `engine/plant` and the
  recorded rule-4 decision have the same SHA-256 before and after the test and (b) that the 9
  regenerated plant files are byte-identical to the committed ones; besides the earlier assertions
  it checks the rule-4 sensitivity against an independent recomputation, the full citations, that
  every list is a JSON array, that no plant file holds a wall-clock field or a machine path, and,
  for S7, the bound on tau2, the anchors of the OCV, that its tables, hold-out scores and map are
  those of the candidate (`tau_pulse`, `rest`) built from the same records, and what
  `identified_from.shipped_stage` reads in each file. Its run after the canonical regeneration of
  2026-11-30 passed: "M50T real-data identification test PASS (8 stages x 27 hold-outs, shipped
  S7, 25 spread cells; committed plant reproduced byte for byte; 403 s)". Before S7 the line read
  "(7 stages x 27 hold-outs, shipped S5, 25 spread cells; committed plant reproduced byte for
  byte; 300 s)" on 2026-11-02 (`logs/test_ident_m50t_real_final_2026-11-02.log`) and the same
  with 329 s on 2026-11-03 (`logs/test_ident_m50t_real_final_2026-11-03.log`);
  `logs/test_ident_m50t_real_v2.log` is the first v2 run, which still wrote into `runs/` and
  `engine/plant`.
- `test_ident_rule_candidates.m` (the rule functions, the selection rule and
  `run_rule_candidates` on a made-up study; it needs no data): "identification rule candidates
  test PASS (53 s)".

These console logs are local evidence (`runs/` is not in git). Those of 2026-11-30 were kept with
the session notes outside the repository, not under `runs/`.

A new identification result makes the closed-loop scenario snapshot stale (the generator reads
`engine/plant/shipped_stage.json`, the shipped stage's validity and `m50t_spread.json`); regenerate
it with `python -m bms_core generate-b --reqset requirements/REQSET-M50T-3S4P-V0.yaml`.

## 7. Stage S7: the method change of 2026-11-30

S7 is the records of S5 read by two changed rules: the slow time constant of every rest is bounded
by the duration of the pulse before it, and the OCV table goes through the rested voltages of the
pulse record. It has the capacity, the SOC grid and the R0 table of S5, two RC pairs and no
hysteresis. This section is the record of the round: why the rules were changed, how the pair was
chosen, what it gives, and where S7 is better and worse than S5.

### 7.1 Why

On 2026-11-30 the virtual module was compared for the first time with measured modules of four
M50T cells in parallel (`docs/module_blind_check.md`: public data of Piombo et al. 2024, 25 degC,
one discharge per record, criteria fixed before the result). The cell models of that check were
built by the rules of S5 from the single-cell records of the module cells. In SOC 0.1..0.9 the
virtual module was 36.8 mV RMSE and 103.2 mV at most away from the measured voltage (limits 20 and
50 mV), too low by 27 mV on average; the platform's pack with the shipped S5 was at 45.3 mV and
133.6 mV. One cell model alone, driven by the current its own cell had carried, was off in the
same places (RMSE 25.7..43.8 mV), so the error was that of the cell model under a long constant
discharge and not that of the parallel connection (sections 10.2 and 10.3 there).

It was traced to two rules of S5 (section 3.2):

1. **The slow RC pair.** The second pair is read from the rest after a pulse, and its resistance
   is the relaxation amplitude scaled by 1 / (1 - exp(-Tp / tau2)), because the pair has not
   saturated during a pulse of Tp seconds (correction (a) of section 2). With tau2 several times
   Tp that factor is large, and what it multiplies was never in the data: the pulses last 288 s.
   In S5 tau2 is longer than the pulse in 22 of the 24 used pulses (tau2 193..1689 s over the 24,
   400..1689 s over those 22) and the factor is 1.29..6.37. A discharge that lasts longer than
   tau2 lets the pair build up fully, and the cells do not drop that much. At SOC 0.65 the S5
   table holds R2 = 54.14 mOhm with tau2 = 1237 s.
2. **The OCV table.** It is the C/10 discharge curve plus one constant, mean(R0 + R1 + R2) times
   the C/10 current: +41.52 mV at every SOC. The rested voltages of the same GITT record say that
   the distance between the C/10 curve and the rested cell is not one constant: +25.2..+44.0 mV
   between SOC 0.2 and 0.96, +55.0 mV at SOC 0.135, +190.3 mV at SOC 0.014 and +14.1 mV at SOC 1
   (section 7.4).

The lead decided on the same day to improve the cell model and to compare again, keeping the first
module result as the "before".

### 7.2 The candidates and the selection rule, fixed before any number

Fixed on 2026-11-30 before any candidate was evaluated (`docs/module_blind_check.md` sections 12.2
to 12.4). The choice was made on cell-level data only; no module record was simulated while the
rules were chosen.

| RC rule (`fit_rc_rule`) | what it is |
|---|---|
| `s5` | the rule of S5: two exponentials over the rest (up to 3600 s), tau2 > 3 tau1, the full correction for the pulse duration |
| `tau_pulse` | the same fit with tau2 bounded by the duration of the pulse before the rest: a pulse of Tp seconds cannot identify a time constant longer than Tp |
| `sat_cap` | the fit of `s5`, with the correction for the pulse duration capped at 1 / (1 - exp(-1)) = 1.582 for each pair: no pair is scaled up more than a pulse of one time constant would need |
| `one_pair` | one RC pair only, by the rule of S3 (the first 10 min of the rest) |

| OCV rule | what it is |
|---|---|
| `pseudo` (`fit_ocv`) | the rule of S5: the C/10 curve plus one constant, mean(R0 + the RC resistances) times the current |
| `rest` (`fit_ocv_rest`) | the C/10 curve shifted by D(SOC) so that it goes through the rested voltages: the mean of the last 60 s of the rest after every pulse that enters the RC fit, at its relaxation SOC, and at SOC 1 the last rest sample before the first pulse; D is linear in SOC between these anchors and held beyond the lowest and the highest |

Four RC rules times two OCV rules give eight candidates. (`s5`, `pseudo`) is S5 and (`one_pair`,
`pseudo`) is S3; both have to reproduce the tables of the committed plant files, and they do
(largest relative deviation 0, `summary.json` `reference_check`). Capacity, SOC grid, R0 and every
table rule are those of S5. `bms_engine.ident.rule_params` is the one definition of how a pair of
rules becomes a parameter set; the candidates and stage S7 are both built by it.

Selection rule: among the eight, the lowest RMSE on H2 in SOC 0.1..0.9, counting only candidates
that keep H1 within 20 mV RMSE and 50 mV largest error. Candidates within 0.5 mV of that lowest H2
RMSE are tied: then the one that changes fewer rules against (`s5`, `pseudo`) is taken, then the
one with the lower H1 RMSE. H2 is the 0.5C constant discharge of the fitted cell, which no fit
uses: the hold-out closest to the load of a module discharge. H1 stays the primary hold-out. Every
number of every candidate is reported, and section 7.7 says where the selected one is worse than
S5.

### 7.3 The eight candidates on H1 and H2

RMSE / largest error in mV, SOC 0.1..0.9 (`runs/rule_candidates/summary.json`). "Within" counts
the 14 counted hold-outs at 25 degC (section 3.6) that are within 20 mV and 50 mV. The last column
is the strict map of the candidate (rule 2) with its coverage.

| RC rule | OCV rule | H1 (primary) | H2 (0.5C discharge) | may be selected | within, of 14 | mean RMSE of the 14 [mV] | validated SOC bins (coverage) |
|---|---|---|---|---|---|---|---|
| `s5` | `pseudo` (= S5) | 19.18 / 47.11 | 19.62 / 41.85 | yes | 4 | 23.89 | [0.3, 0.4) (0.2007) |
| `s5` | `rest` | 16.76 / 58.76 | 19.54 / 50.52 | no: H1 above 50 mV | 3 | 24.16 | none |
| `tau_pulse` | `pseudo` | 10.66 / 19.46 | 13.48 / 26.61 | yes | 5 | 20.03 | [0.3, 0.4) (0.2007) |
| **`tau_pulse`** | **`rest`** | **9.13 / 23.19** | **10.00 / 19.70** | **yes: selected** | 5 | 21.72 | [0.3, 0.4) and [0.4, 0.5) (0.4013) |
| `sat_cap` | `pseudo` | 13.34 / 26.50 | 12.91 / 23.41 | yes | 5 | 21.45 | [0.3, 0.4) (0.2007) |
| `sat_cap` | `rest` | 14.50 / 39.27 | 12.59 / 23.96 | yes | 5 | 24.25 | [0.3, 0.4) (0.2007) |
| `one_pair` | `pseudo` (= S3) | 14.37 / 30.71 | 20.35 / 32.90 | yes | 4 | 25.06 | none |
| `one_pair` | `rest` | 21.33 / 47.04 | 28.01 / 42.59 | no: H1 above 20 mV | 3 | 30.95 | none |

**The selection rule takes (`tau_pulse`, `rest`)**: the lowest H2 RMSE among the six candidates
that may be selected, 10.00 mV. The next one, (`sat_cap`, `rest`) with 12.59 mV, is
2.59 mV away, so no tie had to be broken. Beside the rule: (`tau_pulse`, `pseudo`) has the
lowest mean RMSE over the 14 counted hold-outs (20.03 mV against 21.72 mV). The
rule looks at H2 and H1 and was fixed before any of these numbers, so (`tau_pulse`, `rest`) stands.

The candidates were also scored on the single-cell records of the seven cells of the module check;
those numbers are in `docs/module_blind_check.md` section 12.8.

The selected pair became stage S7 of `identification_study`. Its tables are those of the selected
candidate, value for value (capacity, SOC grid, OCV, R0 and both RC pairs of
`runs/rule_candidates/m50t_tau_pulse_rest.json` and of `engine/plant/m50t_s7.json` are equal), and
`run_rule_candidates` asserts this whenever the plant folder holds `m50t_s7.json`.

### 7.4 What the selected rules give

**The slow pair** (`checks.json` `s7_*`, `study.json` `s7` and `pulse_fit.two_rc`). 24 of the 25
GITT pulses enter the fit, as in S5 (the truncated last pulse does not); they last 275.5..288.2 s.
In 22 of them the bound acts and tau2 is the pulse duration. In the other two (relaxation SOC
0.753 and 0.794) the free fit of S5 already gave 278 s and 193 s, and S7 has the values of S5.

| per-pulse value, 24 pulses | S5 | S7 |
|---|---|---|
| R1 [mOhm] | 6.7..61.6 | 4.1..58.4 |
| tau1 [s] | 13.9..89.9 | 2.3..72.1 |
| R2 [mOhm] | 5.2..184.0 | 5.5..89.4 |
| tau2 [s] | 193..1689 | 193..288 |
| correction factor of the second pair | 1.29..6.37 | 1.29..1.58 |
| relaxation fit RMSE [mV] | 0.25..2.93 | 0.30..11.46 |

Three pulses where the bound acts, S5 -> S7: at the relaxation SOC 0.629, R2 55.57 mOhm with tau2
1689 s -> 19.50 mOhm with 288 s; at 0.671, 52.72 mOhm with 785 s -> 33.86 mOhm with 288 s; at
0.014, the lowest used pulse, 184.01 mOhm with 1249 s -> 89.44 mOhm with 275 s. Table values at
50 % SOC: R1 12.64 mOhm, tau1 43.9 s, R2 9.95 mOhm, tau2 288 s (S5: 15.03 mOhm, 64.6 s, 8.98 mOhm,
631 s). At SOC 0.65: R2 26.67 mOhm with 288 s (S5: 54.14 mOhm with 1237 s).

The rest after a pulse is fitted less closely than by S5: what relaxes more slowly than the pulse
lasted is no longer taken for an RC pair. The residual is largest at the relaxation SOC 0.014
(11.46 mV), 0.053 (4.79 mV) and 0.671 (4.25 mV), where S5 had R2 184.01, 78.69 and 52.72 mOhm with
tau2 1249, 1260 and 785 s.

**The OCV** (`study.json` `s7.anchors`). 25 anchors: the 24 rests of the used pulses (relaxation
SOC 0.0136..0.9588) and the rested voltage before the first pulse, 4.1844 V at SOC 1. The shift D
is the rested voltage minus the C/10 curve at the SOC of the anchor:

| SOC of the anchor | rested voltage [V] | C/10 curve [V] | D [mV] |
|---|---|---|---|
| 0.0136 | 2.9448 | 2.7545 | +190.3 |
| 0.0530 | 3.1337 | 3.0351 | +98.6 |
| 0.0941 | 3.2530 | 3.1832 | +69.9 |
| 0.1353 | 3.3668 | 3.3118 | +55.0 |
| 0.1765 | 3.4416 | 3.4006 | +41.0 |
| 0.2177 | 3.4746 | 3.4438 | +30.9 |
| 0.2589 | 3.5084 | 3.4795 | +29.0 |
| 0.3000 | 3.5570 | 3.5280 | +29.1 |
| 0.3412 | 3.5984 | 3.5644 | +34.0 |
| 0.3824 | 3.6293 | 3.5926 | +36.8 |
| 0.4236 | 3.6531 | 3.6194 | +33.8 |
| 0.4647 | 3.6803 | 3.6494 | +30.9 |
| 0.5059 | 3.7143 | 3.6856 | +28.7 |
| 0.5471 | 3.7537 | 3.7264 | +27.3 |
| 0.5883 | 3.7957 | 3.7680 | +27.7 |
| 0.6294 | 3.8467 | 3.8087 | +38.0 |
| 0.6706 | 3.8949 | 3.8508 | +44.0 |
| 0.7118 | 3.9286 | 3.8904 | +38.2 |
| 0.7530 | 3.9657 | 3.9312 | +34.5 |
| 0.7941 | 4.0093 | 3.9773 | +32.0 |
| 0.8353 | 4.0517 | 4.0217 | +30.0 |
| 0.8765 | 4.0793 | 4.0512 | +28.0 |
| 0.9177 | 4.0935 | 4.0677 | +25.7 |
| 0.9588 | 4.1172 | 4.0920 | +25.2 |
| 1.0000 | 4.1844 | 4.1703 | +14.1 |

S5 adds +41.52 mV at every SOC. Against the OCV table of S5 the table of S7 is 148.8 mV higher at
SOC 0 and 26.2 mV higher at SOC 0.1, the same within 0.1 mV at SOC 0.175, 0.5..16.2 mV lower from
SOC 0.2 to 0.95 and 27.4 mV lower at SOC 1. OCV(0) = 2.6904 V (S5: 2.5416 V) and OCV(1) = 4.1844 V
(S5: 4.2118 V). Below the lowest anchor D is held, so the one breakpoint below it, SOC 0, is
anchored by no rested voltage. The table is strictly increasing. The two table rules written for
cases S5 never met did not act: no RC row was held flat above the highest relaxation SOC and no
resistance was written as the floor value (`checks.json` `s7_tables`).

### 7.5 S7 against S5 on all 27 hold-outs

RMSE / max |error| in mV in SOC 0.1..0.9 (`study_holdouts.csv`); **bold** = PASS; the last column
is S7 minus S5.

| hold-out | load | S5 | S7 | S7 minus S5 |
|---|---|---|---|---|
| H1 (primary) | discharge | **19.18 / 47.11** | **9.13 / 23.19** | -10.05 / -23.92 |
| H2 | discharge | **19.62 / 41.85** | **10.00 / 19.70** | -9.62 / -22.15 |
| H3 (aged) | discharge | 38.96 / 139.97 | 42.80 / 167.58 | +3.83 / +27.60 |
| H4 | charge | 20.61 / 28.81 | 32.38 / 43.32 | +11.77 / +14.51 |
| H5 | charge | 26.44 / 47.41 | **15.33 / 39.24** | -11.11 / -8.17 |
| H6 | mixed | **19.68 / 37.34** | **8.79 / 25.12** | -10.89 / -12.22 |
| H7 | mixed | **19.31 / 37.10** | **8.50 / 24.88** | -10.81 / -12.21 |
| H8 (10 degC) | mixed | 38.83 / 81.73 | 27.78 / 65.32 | -11.05 / -16.41 |
| H9 (40 degC) | mixed | **12.40 / 28.74** | **5.37 / 18.59** | -7.03 / -10.14 |
| H10 | charge | 16.17 / 70.64 | 27.01 / 68.56 | +10.84 / -2.08 |
| H11 | mixed | 18.09 / 82.13 | 17.53 / 100.29 | -0.56 / +18.17 |
| H12 | mixed | 16.95 / 80.07 | 15.92 / 91.83 | -1.03 / +11.76 |
| H13 | discharge | 34.61 / 107.10 | 32.28 / 139.50 | -2.33 / +32.41 |
| H14 | mixed | 33.39 / 131.27 | 35.48 / 159.54 | +2.09 / +28.27 |
| H15 | mixed | 26.79 / 112.89 | 28.63 / 136.06 | +1.84 / +23.17 |
| H16 | mixed | 31.53 / 138.64 | 32.77 / 161.98 | +1.23 / +23.34 |
| H17 | discharge | 32.13 / 115.31 | 30.40 / 146.56 | -1.73 / +31.25 |
| H18 (uncertain) | discharge | 36.05 / 71.08 | **19.63 / 39.77** | -16.41 / -31.31 |
| H19 (uncertain) | mixed | 25.98 / 64.02 | **13.83 / 33.02** | -12.15 / -31.00 |
| H20 (uncertain) | mixed | 17.06 / 76.30 | **12.06 / 37.99** | -5.01 / -38.31 |
| H21 (uncertain) | mixed | 25.23 / 58.00 | **12.96 / 29.85** | -12.27 / -28.14 |
| H22 (uncertain) | discharge | 35.70 / 79.13 | **19.88 / 44.71** | -15.82 / -34.42 |
| H23 (uncertain) | discharge | 37.30 / 71.79 | 21.02 / 39.97 | -16.28 / -31.82 |
| H24 (uncertain) | mixed | 25.20 / 58.65 | **13.10 / 31.27** | -12.10 / -27.38 |
| H25 (uncertain) | mixed | 13.92 / 55.55 | **8.55 / 21.78** | -5.37 / -33.77 |
| H26 (uncertain) | mixed | 24.82 / 56.79 | **12.61 / 27.19** | -12.21 / -29.59 |
| H27 (uncertain) | discharge | 36.40 / 78.81 | 20.63 / 44.58 | -15.77 / -34.23 |

Of the 14 counted hold-outs S7 has the lower RMSE on 9 and the higher on 5 (H4, H10, H14, H15,
H16); its largest error is lower on 6 (H1, H2, H5, H6, H7, H10) and higher on 8 (H4 and H11..H17).
It passes 5 of the 14 (H1, H2, H5, H6, H7), S5 passes 4 (H1, H2, H6, H7); the mean RMSE of the 14
is 21.72 mV against 23.89 mV. Not counted: the aged record H3 is worse with S7, the drive cycles at
10 and 40 degC (H8, H9) are better, and all ten records of the two uncertain Oxford cells are
better (RMSE 13.92..37.30 mV -> 8.55..21.02 mV; 8 of the 10 pass, none with S5).

Per SOC bin, five counted hold-outs, S5 next to S7 (RMSE / max in mV, `study_bins.csv`; the S3 and
S6 values of the same hold-outs are in section 3.6):

| bin | H1 S5 | H1 S7 | H2 S5 | H2 S7 | H10 S5 | H10 S7 | H11 S5 | H11 S7 | H13 S5 | H13 S7 |
|---|---|---|---|---|---|---|---|---|---|---|
| [0.0, 0.1) | 126.80 / 227.10 | 46.26 / 96.10 | 46.31 / 63.16 | 33.72 / 71.29 | 91.17 / 233.03 | 81.30 / 362.68 | 48.67 / 200.69 | 115.79 / 316.17 | 154.04 / 266.64 | 199.72 / 313.40 |
| [0.1, 0.2) | 8.21 / 19.28 | 11.34 / 23.19 | 17.93 / 29.01 | 4.20 / 7.83 | 29.47 / 70.64 | 33.14 / 68.56 | 28.23 / 82.13 | 43.02 / 100.29 | 58.61 / 107.10 | 83.67 / 139.50 |
| [0.2, 0.3) | 9.81 / 15.42 | 3.30 / 6.98 | 5.43 / 8.92 | 2.77 / 5.47 | 17.94 / 25.34 | 40.58 / 51.11 | 21.41 / 38.97 | 13.00 / 29.30 | 13.50 / 32.80 | 15.16 / 36.45 |
| [0.3, 0.4) | 13.34 / 18.96 | 5.27 / 12.52 | 10.35 / 13.62 | 8.56 / 15.94 | 7.04 / 14.16 | 15.12 / 32.13 | 16.59 / 36.65 | 9.12 / 24.37 | 13.97 / 23.04 | 10.39 / 22.93 |
| [0.4, 0.5) | 23.16 / 25.15 | 13.55 / 14.45 | 10.96 / 14.62 | 18.39 / 19.70 | 6.59 / 13.64 | 15.81 / 29.82 | 18.98 / 37.62 | 11.08 / 24.22 | 19.65 / 31.30 | 6.42 / 11.21 |
| [0.5, 0.6) | 21.63 / 47.11 | 6.79 / 12.54 | 24.00 / 39.49 | 10.15 / 16.47 | 20.33 / 23.31 | 37.98 / 41.20 | 12.99 / 30.92 | 8.36 / 20.65 | 42.79 / 57.92 | 9.63 / 21.54 |
| [0.6, 0.7) | 33.21 / 41.29 | 11.71 / 14.08 | 33.75 / 41.85 | 10.64 / 12.70 | 12.20 / 19.73 | 20.36 / 38.08 | 8.93 / 20.08 | 9.77 / 17.68 | 53.47 / 64.46 | 27.44 / 33.37 |
| [0.7, 0.8) | 15.94 / 30.89 | 7.82 / 17.90 | 16.13 / 30.34 | 6.38 / 14.49 | 12.97 / 19.79 | 7.05 / 16.25 | 15.15 / 32.94 | 8.41 / 18.17 | 18.52 / 35.49 | 19.83 / 35.17 |
| [0.8, 0.9) | 23.28 / 30.84 | 10.64 / 15.02 | 22.96 / 30.29 | 10.31 / 14.49 | 8.85 / 17.97 | 26.54 / 37.29 | 16.37 / 35.28 | 6.81 / 23.03 | 9.31 / 20.68 | 7.83 / 15.71 |
| [0.9, 1.0] | 35.54 / 50.09 | 15.25 / 24.89 | 34.92 / 49.20 | 14.65 / 23.99 | 14.20 / 29.23 | 30.51 / 47.03 | 27.65 / 36.19 | 8.33 / 19.45 | 32.70 / 53.37 | 12.67 / 25.71 |

By RMSE, on H1 and H2, the two 0.5C records of the fitted cell, S7 is better in every bin from SOC
0.2 up except H2 in [0.4, 0.5) (10.96 -> 18.39 mV). In [0.5, 0.7), where S5 and S6 fail H1 and H2
(section 3.9), S7 is at 6.79 and 11.71 mV on H1 and at 10.15 and 10.64 mV on H2. On the full
charge H10 it is worse in eight of the ten bins.

### 7.6 The validity map, rule 3 and the three rule-4 cases

Rules 2 and 3 of section 3.1 were applied unchanged. S7 validates two bins, [0.3, 0.4) with
-1.4979..+0.5088 C and [0.4, 0.5) with -1.4972..+0.5092 C at 25 degC, each on the ten counted
hold-outs H1, H2, H10..H17. Its coverage is 0.4013 against 0.2007 for S5 and for S6, so rule 3
ships S7 (section 3.7). Inside the validated bins the worst counted hold-out is H10 in [0.3, 0.4)
(RMSE 15.12 mV, largest error 32.13 mV); in [0.4, 0.5) it is H2 by RMSE (18.39 mV) and H10 by the
largest error (29.82 mV). S5 does not validate [0.4, 0.5) because of H1 (RMSE 23.16 mV there; S7
13.55 mV).

The decision depends on rule 4 as it did before (section 3.4): as decided, S7; with no Oxford cell
counted, S6 (coverage 0.5405 against 0.3603 for S7 and 0.1802 for S5); with all three counted, S7
with the one bin [0.4, 0.5) (0.2006), where before S7 no stage had a validated bin.

Replacing the shipped stage had two conditions, fixed before any result of the round, after the
lead had agreed to replace it if the evaluation came out well (`docs/module_blind_check.md` section
12.7): rule 3 of this study, applied unchanged, selects the new stage; and the module check agrees.
Both hold. On the primary module record the voltage went from 36.8 / 103.2 mV to 17.0 / 47.8 mV
(RMSE / largest error, SOC 0.1..0.9), and on the counted record that had never been simulated
before the selected rules give 13.2 / 31.1 mV where the rules of S5 give 36.6 / 90.1 mV (section
12.9 there, which also says what stays weak). The platform's pack with the shipped `m50t_s7.json`
and the deviations of the four cells of the primary record is at 17.2 / 50.6 mV, its largest error
0.6 mV above the limit (S5: 45.3 / 133.6 mV; section 12.10 there).

### 7.7 Where S7 is worse, and what keeps its other bins from being validated

- **Charging.** The charge hold-outs H4 (RMSE 20.61 -> 32.38 mV) and H10 (16.17 -> 27.01 mV) are
  worse, and they are worse with every one of the seven changed candidates (H4 27.37..41.29 mV,
  H10 20.67..50.36 mV). S7 is too low on them: the mean error is -31.1 mV on H4 and -21.5 mV on
  H10 (S5: -19.3 and -5.0 mV; `summary.json`). The anchors of the OCV are voltages rested after
  discharge pulses, which lie on the discharge side of the hysteresis, and S7 has no hysteresis;
  the constant of S5 had put the table 0.5..16.2 mV higher between SOC 0.2 and 0.95. The CC charge
  H5 is better (26.44 -> 15.33 mV, it passes) and still fails its first bin, [0.7, 0.8).
- **Three profiles of the counted Oxford cell by RMSE.** H14 +2.09 mV, H15 +1.84 mV, H16 +1.23 mV
  (H13 and H17 are 2.33 and 1.73 mV better).
- **The largest errors of H11..H17.** 11.8..32.4 mV larger (H13 107.10 -> 139.50 mV). They are at
  the lower end of the core window, at SOC 0.10, where the OCV of S7 is higher than that of S5
  (+26.2 mV at SOC 0.1) and the model was already too high on these records: in [0.1, 0.2) the
  mean error goes from +25.6 to +39.7 mV on H11 and from +54.6 to +77.8 mV on H13. In the bottom
  bin the same records are worse as well (H11 RMSE 48.67 -> 115.79 mV), while H1 and H2 are better
  there (126.80 -> 46.26 mV and 46.31 -> 33.72 mV). The low anchors are rested voltages of cell D
  after 0.5C pulses; they do not carry over to the end of a drive cycle or to the smaller cell 0036
  (cause not tested).
- **The aged record H3** (not counted): 38.96 / 139.97 mV -> 42.80 / 167.58 mV.
- **H2 in the second validated bin**: 10.96 -> 18.39 mV RMSE in [0.4, 0.5), 1.6 mV below the limit.
- **The module cells under 1C pulses.** Cell models built by the selected rules from the
  single-cell records of the module check sit 16 to 20 mV above the measurement under the 1C
  pulses of those records (9 to 13 mV with the rules of S5); the OCV rule `rest` raises this error
  with every RC rule (`docs/module_blind_check.md` section 12.8).

What keeps the other eight bins of S7 from being validated (failing counted hold-outs with RMSE /
max in mV, `validity_maps.json`):

| SOC bin | failing / assessed | failing counted hold-outs of S7 |
|---|---|---|
| [0.0, 0.1) | 10 / 10 | H1 46.26 / 96.10; H2 33.72 / 71.29; H10 81.30 / 362.68; H11 115.79 / 316.17; H12 119.14 / 281.99; H13 199.72 / 313.40; H14 223.26 / 401.87; H15 202.95 / 451.86; H16 192.13 / 355.38; H17 198.67 / 341.97 |
| [0.1, 0.2) | 8 / 10 | H10 33.14 / 68.56; H11 43.02 / 100.29; H12 39.49 / 91.83; H13 83.67 / 139.50; H14 87.30 / 159.54; H15 78.96 / 136.06; H16 88.83 / 161.98; H17 75.24 / 146.56 |
| [0.2, 0.3) | 1 / 10 | H10 40.58 / 51.11 |
| [0.5, 0.6) | 1 / 10 | H10 37.98 / 41.20 |
| [0.6, 0.7) | 3 / 10 | H10 20.36 / 38.08; H13 27.44 / 33.37; H17 31.88 / 37.87 |
| [0.7, 0.8) | 1 / 13 | H5 24.03 / 39.24 |
| [0.8, 0.9) | 2 / 14 | H4 32.38 / 43.32; H10 26.54 / 37.29 |
| [0.9, 1.0] | 2 / 14 | H4 25.35 / 47.72; H10 30.51 / 47.03 |

H4 and H10 fail in six of the seven bins above SOC 0.1 that are not validated, and in four of
them, [0.2, 0.3), [0.5, 0.6), [0.8, 0.9) and [0.9, 1.0], nothing else fails; in [0.7, 0.8) the only
failing record is the charge H5. A hysteresis stage on top of S7, the step that S6 is on top of
S5, was not built in this round, so whether it would validate those bins is not known. On a
made-up cell with hysteresis the self-test shows the same weakness (`test_ident_synthetic.m`
Part D, charge hold-out: RMSE 38.73 mV for S7, 30.35 mV for S5, 0.70 mV for S6).

### 7.8 What the files record, and a note on reading `study.csv`

- `engine/plant/m50t_s7.json` is new and `engine/plant/shipped_stage.json` names S7. The seven
  other plant files kept their bytes, so a recorded run or a baseline that names S5 or another of
  these stages is reproduced as before; whatever follows the shipped stage changes with it.
- `identified_from.shipped_stage` reads "S5" in `m50t_s1.json` .. `m50t_s6.json`. There it is the
  rule-3 decision among S1..S6, which the study still computes (`checks.json`
  `shipped_stage_among_s1_s6`), written as before S7 existed so that adding S7 did not change the
  bytes of those files. In `m50t_s7.json` it reads "S7", the decision among all stages, and the
  `identified_from.note` of that file says so. The shipped stage is read from
  `shipped_stage.json`, never from this field.
- Three role texts still name the stages of model v2 only, for the same reason (they are part of
  the bytes of the files of S1..S6): "fitting data of S1-S6" in `source`, and "fit:c10_dis (S1,
  S3/S4/S5 OCV, S6 OCV + hysteresis)" and "fit:gitt (S2 R0, S3 RC, S5 two RC)" in
  `identified_from.inputs` and in `provenance.json`. S7 is fitted on the same records (the C/10
  discharge and the GITT25 range), as its own `source` text says ("the records of S5 by two
  changed rules").
- `study.csv` is a regular comma-separated file. Since S7 its `data_used` and `model` texts are
  long, and MATLAB's `readtable` with automatic delimiter detection takes the file for
  space-delimited. Read it with `readtable(file, "TextType", "string", "Delimiter", ",")`, as
  `test_ident_m50t_real.m` does, or with any reader that is told the delimiter.
- `runs/rule_candidates/summary.json` was written before S7 was a stage: it names S5 as the shipped
  stage of the study and evaluates rule 3 with a candidate as "S7" next to S1..S6. Run again,
  `run_rule_candidates` numbers a candidate after the last stage of the study ("S8"), with which
  (`tau_pulse`, `rest`) is then tied with S7 and not ahead.

### 7.9 Limits of the two rules

- **A slow pair that is really slower than the pulse is under-read, by construction.** The bound
  says what a pulse of Tp seconds can identify, not what the cell has. A cell with a polarisation
  whose time constant is well above Tp gets tau2 = Tp and a correction factor of at most 1.582,
  and a discharge much longer than the pulse then drops more than the model. The self-test has
  this case (`test_ident_synthetic.m` Part C: a made-up cell with a slow pair of 700..1000 s,
  pulses of 288 s): tau2 comes out at the pulse duration for all 25 pulses, R2 at 0.80..0.82 of the
  truth, and on the sustained 0.5C hold-out S7 has an RMSE of 6.14 mV against 3.21 mV for S5. On
  the measured cell it is the other way round (H2: 10.00 mV against 19.62 mV, and the module
  records of `docs/module_blind_check.md` section 12.9). That says the M50T does not have the slow
  pair that S5 read out of the rests; it does not say that the cell has no dynamics slower than
  288 s. Pulses longer than the time constant in question would be needed to identify them.
- **The rest after a load is no longer reproduced.** The model comes to rest within a few times
  288 s; the measured cell keeps relaxing during the hour of the GITT rest (relaxation fit RMSE up
  to 11.46 mV, S5 2.93 mV).
- **The first pair turns fast between SOC 0.63 and 0.71.** tau1 is 9.9, 2.3 and 4.8 s at the
  relaxation SOC 0.629, 0.671 and 0.712 (S5: 54.4, 26.4 and 16.7 s): with the second pair held at
  the pulse duration, the first one takes the fast part of the rest. The two-pair fit of S5 was not
  smooth in the same place (section 3.9).
- **Low SOC.** The lowest anchors are large shifts (+190.3, +98.6 and +69.9 mV at SOC 0.014, 0.053
  and 0.094), and nothing anchors the table below SOC 0.0136. No stage validates [0, 0.1) or
  [0.1, 0.2); for S7, eight of the ten counted hold-outs fail in [0.1, 0.2).
- **The OCV is the discharge side.** A C/10 discharge curve and voltages rested after discharge
  pulses; the fitting data holds no voltage rested after a charge pulse (section 7.7, charging).
- **No new data.** S7 reads the records of S5 by other rules. What supports it is the hold-outs
  and the module check, not more fitting data: one cell, 25 degC.
