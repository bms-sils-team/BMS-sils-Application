# Data needed to virtualize another cell with a high-accuracy pack model (lessons from the M50T)

## 요약 (한국어)

- 이 문서는 LG INR21700-M50T를 공개 측정 데이터(Zenodo 7235858, 10637534, 23627601)로 가상화한 경험을 바탕으로, 다른 셀을 셀 단위부터 직/병렬 팩까지 높은 정확도로 가상화하려면 어떤 데이터가 최소한, 그리고 권장 수준으로 필요한지 정리합니다.
- 기본 홀드아웃 H1(SOC 0.1-0.9)의 전압 RMSE는 데이터시트만 쓴 S0 347.03 mV → C/10 방전 OCV를 더한 S1 37.05 mV → GITT 펄스 전압강하(S2) 33.99 mV → 펄스 후 이완 곡선으로 RC 1쌍(S3) 14.37 mV로 줄었고, S3에서 처음으로 판정 기준(RMSE ≤ 20 mV, 최대 오차 ≤ 50 mV)을 통과했습니다. 1시간 이완 전체로 RC 2쌍을 맞춘 S5는 19.18 mV였고(2026-11-30까지 출하 모델), 같은 데이터를 두 가지 규칙만 바꿔 읽은 **출하 모델 S7은 9.13 mV**입니다(느린 시정수를 펄스 길이 이하로 제한, OCV를 휴지 끝 실측 전압에 맞춤).
- 그러나 10 % SOC 구간별 엄격 검증에서는 출하 모델 S7이 SOC 0.3-0.5 두 구간(-1.50~+0.51 C, 25 °C)만 검증되었습니다(S5는 0.3-0.4 한 구간). 0-10 % 구간은 모든 단계에서 실패했고, 10 °C 주행 기록(H8)은 모든 단계에서 기준을 넘었습니다(최선 27.78 mV). S7은 충전 기록에서 S5보다 나쁩니다(H4 20.61 → 32.38 mV, H10 16.17 → 27.01 mV).
- 부족했던 데이터: 25 °C 이외 온도의 OCV·펄스, 저 SOC의 휴지 전압과 잘리지 않은 펄스, 펄스보다 긴 정전류 방전이나 긴 펄스(느린 RC 쌍 식별용), 충전 펄스와 그 뒤의 휴지 전압, SOC 중간에서 충·방전 방향이 바뀌는 부분 사이클(히스테리시스 속도), 외부 데이터 셀의 독립 용량 측정, 저항 위치와 모듈 전류가 확실한 모듈 데이터입니다.
- **이번 작업의 교훈(2.1절)**: 짧은 펄스 뒤 휴지에서 읽은 느린 RC 쌍은 긴 방전에 그대로 맞지 않습니다. 펄스 길이보다 긴 시정수는 그 펄스로 식별할 수 없습니다. 그리고 휴지 끝의 실측 전압이 있어야 OCV 표를 고정할 수 있습니다. 모듈 데이터의 단일 셀 기록에서 가장 낮은 휴지 전압은 SOC 0.087~0.107(노화 셀 Y1은 0.059)에 있고 그 아래에는 없어서, S7 규칙으로 만든 가상 모듈이 SOC 0.1 아래에서 37~113 mV 낮습니다(저항 없는 두 기록과, 단자 쪽에도 저항을 둔 배치로 본 저항 있는 두 기록).
- 가상 직/병렬 모듈은 같은 셀 모델과의 수치 일치(최대 오차 0.0015 mV 이하)가 검증되었습니다. 실제 측정 모듈과는 2026-11-30에 Mendeley 1S4P 모듈로 비교했습니다(셀 데이터로만 맞추고 모듈 데이터로만 비교, `module_blind_check.md`). 1차(판정 기준을 결과 전에 고정한 블라인드 비교, S5 규칙)에서는 모듈 전압이 기준 밖(RMSE 36.8 mV / 최대 103.2 mV), 셀별 전류는 기준 안이었고, 오차는 긴 연속 방전에서 셀 모델이 내는 것이었습니다. 식별 규칙 두 가지를 바꾼 2차에서는 같은 기록이 17.0 / 47.8 mV(기준 안, 다만 이미 본 기록이라 블라인드 아님), 한 번도 시뮬레이션하지 않았던 기록이 옛 규칙 36.6 / 90.1 mV(기준 밖), 새 규칙 13.2 / 31.1 mV(기준 안)였습니다. 병렬 모듈 한 종류, 25 °C, 방전에 한한 결과입니다.
- 2장은 새 셀 시험 체크리스트, 3장은 방법상의 교훈, 4장은 "최소 데이터셋" 두 가지(단일 온도 보호 SW SIL용 / SOC·온도·C-rate 전 범위 검증 팩 모델용)입니다. A에는 이 프로젝트 수치로 본 기대 정확도를 적었고, B는 측정 결과가 없어 정확도를 약속할 수 없습니다.

## About this guide

This guide is for students and engineers who want to put a new cell type into this SIL platform,
from the single cell up to an Ns x Np pack. It is written from one experience: the LG
INR21700-M50T, identified on public measurements and checked on 27 hold-out records
(`docs/identification_m50t.md`). It answers three questions: which measurement identifies which
part of the cell model, how accurate the M50T model became with each amount of data, and which
data were missing. Section 2 turns the answers into a test plan for a new cell, section 3 into
method rules, section 4 into a minimum data set.

Scope of the evidence: one cell type, one identification cell (Imperial Expt 5 cell D at
beginning of life), one temperature (25 degC), and an equivalent-circuit model (ECM) simulated in
Simscape Battery (MATLAB R2026a). Status 2026-11-30; the identification numbers are those of the
study as regenerated on 2026-11-30 with an eighth stage, S7. S7 is the shipped stage since then
(S5 before); the regeneration changed no number of S0..S6. The figures were not redrawn and show
S0..S6.

**Not validated yet** (details in section 1):

- the virtual series/parallel pack against a measured pack. Its numerical fidelity to the cell
  model is verified (section 1.4). Measured parallel modules were compared on 2026-11-30
  (`module_blind_check.md`; cell-level data only for fitting, module data only for comparison,
  criteria fixed before any result). With cell models built by the rules of S5 the module voltage
  was outside the criteria in SOC 0.1 to 0.9 of a full discharge; with the two changed rules of S7
  it is within them on the two records without resistors between the cells, one of which neither
  rule set had seen before. The branch currents are within criterion I on both; criterion B
  (closer than the equal split in every cell) is outside on both. That is one type of parallel
  module at 25 degC on discharge: no series connection, no charge, nothing below SOC 0.1;
- any temperature other than 25 degC;
- any SOC outside the two validated 10 % bins of the shipped stage (SOC 0.3..0.5), in
  particular the SOC ends where the voltage protections act;
- charging outside those two bins (S7 is worse than S5 on the charge hold-outs), C-rates outside
  about -1.50..+0.51 C, aged cells, thermal behaviour.

How to read the numbers: each number is copied from the file named next to it (paths relative to
the repository root). `runs/` is not in git (`.gitignore`); `docs/identification_m50t.md`
section 6 says how to regenerate it. A few numbers are computed here from those files; the text
then shows the formula or names the rows used. A cause marked "(not tested)" is a likely
explanation, not a result. The full accuracy history, with the BEFORE / AFTER of every
improvement, is in `docs/identification_m50t.md` sections 2-3 and in the companion report
`docs/plant_model_accuracy.md`.

**The model the data feed** (one cell, current i positive on charge; `docs/identification_m50t.md`
section 3.2):

```text
v = OCV(SOC) + h * Mmax(SOC) + R0(SOC) * i + v1 + v2
```

OCV is the open-circuit voltage (the centre OCV when hysteresis is modelled), h the hysteresis
state (+1 on the charge branch, -1 on the discharge branch) and Mmax its amplitude, R0 the
instantaneous resistance, v1 and v2 the voltages of two RC pairs (R1, tau1) and (R2, tau2). All
tables are functions of SOC. The plant file format also has a temperature axis, but for the M50T
the 25 degC column is copied to 0 and 45 degC (`engine/plant/m50t_s7.json`, `notes`). A pack is Ns
series groups of Np such cells in parallel; the closed-loop runs and tests cited here use 3S4P.

**Terms**

| term | meaning in this guide |
|---|---|
| stage S0..S7 | one parameter set of the same cell model; each stage adds one kind of data or one model element, and S7 one more way of reading the data of S5 (Table 1) |
| hold-out | a measured record never used for fitting. The model is driven with the record's current and its voltage is compared with the measured voltage. H1-H4: Imperial Expt 5; H5-H12: Imperial Expt 4 drive cycles and charges; H13-H27: Oxford Brookes profiles |
| H1 (primary hold-out) | the 5-pulse GITT record of the identification cell |
| core | SOC 0.1-0.9 |
| criteria | fixed before any result: RMSE <= 20 mV, max \|error\| <= 50 mV, \|capacity error\| <= 3 % where an independent capacity reference exists |
| counted hold-out | not aged, 25 degC chamber, cell confirmed as M50T by rule 4 (section 3), capacity criterion passing where it applies: 14 records (H1, H2, H4-H7, H10-H17) for S1-S7 (`runs/ident_m50t_cellD/validity_maps.json`) |
| validated SOC bin | a 10 % SOC bin in which every counted hold-out with >= 60 s of samples passes the criteria (rule "strict-per-bin v2"); the closed loop judges plant-dependent outcomes only inside validated bins |
| pseudo-OCV | the voltage of a slow (C/10) discharge or charge: close to the OCV, but still under load |
| C-rate | current divided by the capacity; with the identified capacity 4.8600 Ah, 1C = 4.86 A |

## 1. Data tiers and the accuracy they bought on the M50T

### 1.1 The ladder

The whole M50T identification used three records of one cell at 25 degC: one C/10 discharge, one
25-pulse GITT file and the 0.3C CC-CV charge segment of a 5-pulse GITT file
(`docs/identification_m50t.md` section 1). Each stage adds one of them, or one more way of
reading them.

**Table 1 - Data tiers on the M50T** (bold = H1 passes all criteria)

| tier | data added (M50T record) | model element it identifies | stage | H1 core RMSE / max [mV] | counted hold-outs passed (of 14) | validated SOC bins |
|---|---|---|---|---|---|---|
| 0 | datasheet only: nominal 5.0 Ah (18.2 Wh / 3.63 V; no Ah value is stated), 2.50-4.20 V, AC impedance 25 mOhm | linear OCV, one R0 | S0 | 347.03 / 603.70 | 0 | none |
| 1 | + one C/10 discharge (measured capacity 4.8600 Ah) | OCV(SOC) table (discharge pseudo-OCV), capacity | S1 | 37.05 / 55.20 | 0 | none |
| 2 | + voltage drop at the onset of 25 GITT pulses (0.5C, median 288.2 s, 1 h rests) | R0(SOC) | S2 | 33.99 / 51.49 | 0 | none |
| 3 | + the first 10 min of each GITT rest | one RC pair: R1, tau1 (SOC) | S3 | **14.37 / 30.71** | 4: H1, H5, H6, H7 | none |
| 4 | + one 0.3C CC-CV charge, averaged with the discharge (built on S3) | charge/discharge-averaged OCV, no hysteresis state | S4 | 31.29 / 82.65 | 1: H5 | none |
| 5 | + the whole 1 h rest, two exponentials (built on S3) | two RC pairs: R1, tau1, R2, tau2 (SOC) | S5 (shipped until 2026-11-30) | **19.18 / 47.11** | 4: H1, H2, H6, H7 | [0.3, 0.4), -1.4979..+0.5088 C |
| 6 | + the C/10 discharge and the 0.3C charge as two branches (built on S5) | one-state hysteresis: centre OCV, Mmax(SOC), rate | S6 | 15.66 / 52.03 | 4: H4, H6, H7, H10 | [0.2, 0.3), -1.4973..+0.5094 C |
| 7 | no new record: the same 1 h rests read by two changed rules (built on S5, not on S6) | two RC pairs with the slow time constant bounded by the duration of the pulse before the rest; an OCV that goes through the rested voltage at the end of each rest; no hysteresis | S7 (shipped since 2026-11-30) | **9.13 / 23.19** | 5: H1, H2, H5, H6, H7 | [0.3, 0.4), -1.4979..+0.5088 C; [0.4, 0.5), -1.4972..+0.5092 C |

Sources: `runs/ident_m50t_cellD/study.csv` and `study_holdouts.csv` (core metrics and passes),
`validity_maps.json` and `shipped_stage.json` (maps, shipped stage), `docs/identification_m50t.md`
sections 1, 3.5-3.7 and 7. "Counted hold-outs passed" counts whole-record passes in the core; S0
is also excluded from six of them by its capacity error (+3.08..+3.18 %, `study_holdouts.csv`).
The recommended tiers beyond these stages (other temperatures, mid-SOC reversals, charge pulses at
several currents, dense low-SOC data, a long discharge among the fitting records, module data)
were not reached on the M50T; Table 2 in section 1.3 lists what their absence cost, and section 4
puts all tiers together.

![Figure 1: H1 core RMSE and max error per stage S0..S6 on a log scale, with the 20 mV and 50 mV criteria](figures/accuracy/guide_data_tiers_h1.png)

*Figure 1. Error on H1 per stage (log scale). Filled marker: the stage is within that criterion.
The figure shows the state before S7 (S0..S6); the values, with S7, are in the table above.*

What the ladder says:

1. **The first measured OCV is worth the most.** One C/10 discharge took the H1 RMSE from 347.03
   to 37.05 mV. The datasheet model also fails the capacity criterion on seven of the eight Expt 4
   hold-outs (+3.02 to +3.18 %; H8 has +2.96 %, `study_holdouts.csv`): the 25 measured cells hold
   4.8247..4.9059 Ah at C/10 (`runs/ident_m50t_spread/spread.json`), not the nominal 5.0 Ah.
2. **Pulse drops alone help little; the relaxation after the pulses helps a lot.** R0 from the
   pulse onsets (S2) gave 33.99 mV; one RC pair fitted on the first 10 min of each rest (S3) gave
   14.37 mV, the first pass on H1.
3. **A second OCV branch needs a model that keeps the branches apart.** Averaging the 0.3C charge
   with the discharge (S4) made H1 worse (31.29 mV against 14.37 mV for S3) but improved the full
   charge H10 (24.69 mV against 50.36 mV).
4. **A long rest shows that the cell relaxes slowly, not how much a long discharge builds up.**
   Two RC pairs fitted on the whole 1 h rest (S5; slow time constant tau2 193..1689 s, 631 s at
   50 % SOC) were the first stage to pass H2, the 0.5C discharge, and only just (19.62 / 41.85 mV;
   S3: 20.35 / 32.90 mV); S5 was the shipped stage until 2026-11-30. The pulses of that record
   last 288 s. A slow pair read from the rest after such a pulse is scaled up for the shortness of
   the pulse, by a factor of up to 6.37, and what the factor multiplies was never in the data. On
   a measured module discharged for 90 minutes, cell models built this way were too low between
   SOC 0.5 and 0.8 and 36.8 mV RMSE off (section 1.4).
5. **Hysteresis fixes charges, but only as far as its data reach.** S6 passes the charges that
   start on the other branch or from rest (H4 8.52 mV, H10 8.60 mV) and lowers the 25 degC WLTP
   errors slightly (H6 9.34 mV, H7 9.08 mV; S3 10.23 and 10.00 mV), but it fails H1 on its maximum
   (52.03 mV at model SOC 0.588, where the two-pair RC tables it inherits from S5 are irregular;
   likely cause, not tested) and H5, a partial reversal (31.52 mV; S3 7.83 mV). Its rate comes from
   two full reversals only; whether that or the unrelaxed polarisation of the preceding discharge
   causes the H5 error is not tested (`docs/identification_m50t.md` section 3.9; section 1.3).
6. **The same data, read by what it can identify, gave the best stage.** S7 uses no new record. It
   bounds the slow time constant of every rest by the duration of the pulse before it (tau2
   193..288 s) and shifts the C/10 curve so that the OCV goes through the 25 rested voltages of
   the GITT record, where S5 added one constant (+41.52 mV; the rested voltages ask for +25.2 to
   +44.0 mV between SOC 0.2 and 0.96 and for +55.0 to +190.3 mV below SOC 0.14). H1 and H2 fall to
   9.13 and 10.00 mV, about half of S5, and S7 validates two bins. The price is on the charge
   side: the rested voltages all follow discharge pulses and S7 has no hysteresis, so the charges
   H4 and H10 are worse than with S5 (32.38 and 27.01 mV against 20.61 and 16.17 mV). The two
   rules were chosen from eight candidates by a selection rule fixed before any number
   (`docs/identification_m50t.md` section 7).

### 1.2 Accuracy is local: the per-bin view

![Figure 2: counted hold-outs that pass per stage and 10 percent SOC bin; only S5 at SOC 0.3-0.4 and S6 at SOC 0.2-0.3 are validated (state before S7)](figures/accuracy/guide_soc_bins.png)

*Figure 2. Passing / assessed counted hold-outs per stage and 10 % SOC bin; outlined cells are
validated. The figure shows the state before S7 (rows S0..S6); S7 has 10 of 10 in [0.3, 0.4) and
in [0.4, 0.5). Source: `runs/ident_m50t_cellD/validity_maps.json`; the names of the failing
hold-outs per cell are in `docs/identification_m50t.md` section 3.6.*

- **A whole-record pass is not a local pass.** S3 meets the criteria on H1 over the whole core
  (14.37 mV) but fails H1 in the bin [0.4, 0.5) (21.42 mV RMSE) and in the top bin [0.9, 1.0]
  (25.78 mV), which the core metric does not include (`study_bins.csv`).
- **At most two validated bins per stage.** S7: [0.3, 0.4), -1.4979..+0.5088 C, and [0.4, 0.5),
  -1.4972..+0.5092 C; S5: [0.3, 0.4), -1.4979..+0.5088 C; S6: [0.2, 0.3), -1.4973..+0.5094 C;
  temperature 25..25 degC. S0..S4 validate none (`validity_maps.json`).
- **The SOC ends fail.** The bottom bin [0, 0.1) fails for every stage. The top bin [0.9, 1.0]
  fails for every stage, S6 and S7 included: for S6 a single record, H5 (a charge started at SOC
  0.77 straight after a WLTP discharge), is the only failure there (13 of 14 pass) and in
  [0.8, 0.9); for S7 the two charges H4 and H10 fail in both bins (12 of 14 pass).
- **The limit was the size of the errors, not too few records.** For S1..S7 every bin had 10 to
  14 assessed counted hold-outs (`validity_maps.json`), from four cells (Imperial Expt 5 cell D,
  Expt 4 cells D and E, Oxford cell 0036). A bin failed because at least one of these records
  exceeded the criteria there: model error, or a hold-out cell that differs from the
  identification cell, such as cell 0036 (section 3, lesson 5). The C-rate range of a validated
  bin is what the hold-outs reached in it: the -1.4979 C end comes from the Oxford profile H13
  (peak -7.2796 A, `docs/identification_m50t.md` section 3.6).
- **What it means in the closed loop.** The validity gate judges a plant-dependent outcome (for
  example "max group voltage <= 4.25 V on the plant log") only while every cell stays in a
  validated bin; checks of the protection logic itself (trip latency, FET states, fault mask) are
  not gated, because they are judged on the logged inputs (`docs/architecture.md`). In the
  closed-loop suite of 2026-11-03, which ran on S5
  (`runs/SUITE-B-20261103-164352/suite_result.json`: 14 scenarios, 8 PASS, 6 INCONCLUSIVE, the
  same verdicts as the S5 suite of 2026-11-02 09:24 UTC, `SUITE-B-20261102-182412`), the COV and
  CUV outcome scenarios started at SOC 0.976 and 0.005,
  outside every validated bin, so their outcome bound was INCONCLUSIVE (PLANT_OUT_OF_VALIDITY).
  These start points are outside the two bins of S7 as well; no suite on S7 is quoted here.
  Voltage protections act at the SOC ends, which is exactly where the M50T data were weakest.

### 1.3 What was missing, and what it cost

**Table 2 - Gaps in the M50T data**

| gap | what it cost on the M50T | data that would close it (section 2) |
|---|---|---|
| **Other temperatures.** All fitting data are 25 degC; the 25 degC tables are copied to 0 and 45 degC. | The same WLTP pass at 10 degC (H8) fails every stage; best S7 27.78 / 65.32 mV. At 40 degC (H9) S2..S7 pass, but H8 and H9 are never counted, so the validity map is 25..25 degC only (Figure 3, `study_holdouts.csv`, `validity_maps.json`). | OCV in both directions and pulse tests at every temperature to be claimed; dynamic hold-outs at each of them. |
| **Rested voltages and complete pulses at low SOC.** | For S0..S6 the OCV table below about 5 % SOC is a C/10 pseudo-OCV: it ends at 2.5 V, while the cell rested after the discharge to the cut-off sits at 2.938 V. S7 anchors the OCV on the rested voltages of the GITT rests; the lowest one is at SOC 0.0136 (2.9448 V, 190.3 mV above the C/10 curve), nothing holds the table below it, and the three anchors below SOC 0.1 are 4 % of SOC apart. The 25th GITT pulse was cut to 43.9 s by the 2.5 V limit and left out of the RC fits, so the RC values are held flat below SOC 0.0136. The bin [0, 0.1) fails for every stage; over the ten counted hold-outs its RMSE is 33.72..223.26 mV for the shipped S7 and 45.59..176.04 mV for S5. In the module data set the lowest rested voltage of the single-cell records is at SOC 0.087 to 0.107 (0.059 for the aged cell Y1), and below SOC 0.1 the virtual module built by the rules of S7 is 37 to 113 mV too low on the two records without resistors and on the two with resistors taken with a resistance at the terminals (`docs/identification_m50t.md` sections 1, 3.2, 3.9, 7.4; `study_bins.csv`; `docs/module_blind_check.md` section 12.9). | Dense pulses below 20 % SOC that stop before the cut-off truncates a pulse; long rests near empty; rested voltages every few percent of SOC down to the cut-off, and at the end points. |
| **A discharge longer than the pulses, among the fitting records.** | The slow RC pair was identified from rests after 288 s pulses and scaled up for the pulse length (S5: tau2 up to 1689 s, factor up to 6.37). It did not carry over to a long discharge: on a measured module discharged for 90 minutes the cell models were 36.8 mV RMSE and 103.2 mV at most off, too low between SOC 0.5 and 0.8. S7 bounds tau2 by the pulse duration, which is what a 288 s pulse can identify; a slow pair that is really slower than that is under-read by construction (`docs/module_blind_check.md` sections 10.3 and 12.8; `docs/identification_m50t.md` section 7.9). | Pulses of more than one length, the longest longer than the slowest time constant to be claimed, or a constant-current discharge of the length of the intended use among the fitting records; a second one as a hold-out. |
| **Mid-SOC direction reversals.** | The hysteresis rate (44.53) comes from two full reversals (C/10 discharge from full, 0.3C charge from empty); adding the GITT pulse train moves it to 36.91. H5 fails S6 with an RMSE of 31.52 mV (criterion 20 mV) while S3 fits it at 7.83 mV; the one-state model has no minor loops (`docs/identification_m50t.md` sections 3.2, 3.9). | Partial cycles that reverse direction at several mid SOCs, with and without rests. |
| **Charge pulses and more than one current level.** | The pulses are 0.5C discharge pulses only; R0 depends on SOC only. The validated C-rate range ends at -1.4979 C (discharge) and +0.5088 C (charge) in [0.3, 0.4) and at -1.4972 and +0.5092 C in [0.4, 0.5). The rested voltages that anchor the OCV of S7 all follow discharge pulses, and S7 is worse than S5 on the charge hold-outs H4 and H10 (32.38 and 27.01 mV RMSE against 20.61 and 16.17 mV) (`docs/identification_m50t.md` sections 1 and 7.7, `validity_maps.json`). | Pulses at two or more current levels in each direction, up to the highest C-rate to be claimed, each followed by a rest, so that rested voltages exist after charge pulses too. |
| **An independent capacity for every external cell.** | The Oxford Brookes cells have no published capacity, and their archive calls them "LG M50" in one file and "LG M50T" in another. Rule 4 had to decide the cell type, and the shipped stage depends on that decision (section 3). Cell 0036, the one counted, delivered at most 4.6141 Ah to the cut-off against the model's 4.8600 Ah (`runs/ident_m50t_cellD/oxford_cell_type.json`). | A C/10 (or C/20) capacity check of every cell before each test series, and the exact part number in the metadata. |
| **Module data that can be judged in every record.** | The Mendeley zh58byr53c set (4-cell parallel modules with per-cell currents at 10/25/40 degC and 0/1/3 mOhm interconnects; M50T cells in the NMC family) was used on 2026-11-30 (section 1.4, `docs/module_blind_check.md`). What it could not give: the current the tester logs in the discharge is not the current through the cells in seven of the nine records without the aged-cell folder (by 8 to 15 %), so the input had to be rebuilt from the branch currents with a charge balance; the article does not say where the interconnect resistors sit, so the records with 1 and 3 mOhm can be judged only under an assumption about where the resistors sit (the 3 mOhm record is outside under the counted one); four similar cells share the current equally within the accuracy of the sensors, so the primary record cannot show more than "equal"; there is no series string, the judged part of every record is a discharge, and the 10 and 40 degC records are of no use to a model without temperature dependence. | Module tests with per-cell currents, a module current that closes the charge balance, the positions and values of the interconnect resistances, cells that differ on purpose in at least one module, a charge as well as a discharge, a series string; analysed blind. |
| **Ageing, thermal behaviour, a second identification cell.** | H3 (the identification cell after 78 cycles, C/10 capacity -4.19 %) fails every stage (best S6, 33.56 mV). The plant has no thermal model (`docs/architecture.md`); the M50T cooling-coefficient data (Zenodo 6421061) are downloaded but unused. Every stage is fitted on one cell. | Reference tests at ageing points; thermal tests; fits on more than one cell. |

![Figure 3: core RMSE per stage for the same WLTP pass at 10, 25 and 40 degC; the 10 degC record stays above 20 mV for every stage](figures/accuracy/guide_temperature_gap.png)

*Figure 3. The same first WLTP pass from full (Imperial Expt 4) at three chamber temperatures. The
figure shows the state before S7 (S0..S6); the table has S7 as well. Core RMSE in mV
(`runs/ident_m50t_cellD/study_holdouts.csv`):*

| hold-out (chamber) | S0 | S1 | S2 | S3 | S4 | S5 | S6 | S7 |
|---|---|---|---|---|---|---|---|---|
| H8 (10 degC, cell B) | 76.42 | 37.40 | 35.20 | 28.77 | 43.03 | 38.83 | 27.99 | 27.78 |
| H6 (25 degC, cell D) | 88.85 | 22.82 | 21.21 | 10.23 | 23.84 | 19.68 | 9.34 | 8.79 |
| H7 (25 degC, cell E) | 89.14 | 22.75 | 21.15 | 10.00 | 23.47 | 19.31 | 9.08 | 8.50 |
| H9 (40 degC, cell F) | 95.20 | 20.11 | 19.09 | 7.35 | 16.47 | 12.40 | 6.43 | 5.37 |

The chamber temperature is not the cell temperature: during these passes the cell surface read
12.0..17.7 degC in the 10 degC chamber (H8), 25.2..29.2 degC in the 25 degC chamber (H6) and
36.8..41.5 degC in the 40 degC chamber (H9) (`runs/ident_m50t_cellD/checks.json`,
`expt4_records`).

### 1.4 Pack level: what the virtual module inherits, and what is not validated

The virtual pack is built from the identified cell. Three tests check that the Simscape pack
reproduces that cell model; none of them uses measured module data.

**Table 3 - Numerical fidelity of the virtual pack to its cell model**

| check (output file) | what is compared | max \|error\| | tolerance | size of the effect the check can see |
|---|---|---|---|---|
| RC consistency (`runs/plant_rc_consistency/consistency.json`) | closed-loop 3S4P plant with the shipped file against the identification simulator (`ecm_simulate`) on the logged cell current; identical cells at SOC 0.6; 1C discharge, rests, 0.3C charge, 300 s of WLTP | shipped S7 (2026-11-30): 0.00042 mV (RMSE 0.00023 mV); shipped S5 (2026-11-06): 0.00044 mV (RMSE 0.00021 mV) | 3 mV | RC voltage up to 51.12 mV (S7), 43.95 mV (S5) |
| ECM / Simscape equivalence (`runs/ecm_simscape_equivalence/equivalence.json`) | the same comparison in five cases on synthetic plant files: four model structures (1 or 2 RC pairs, with and without hysteresis) and the two-pair hysteresis structure with a +20 % RC and -25 % tau deviation on every cell | 0.00078..0.00147 mV | 1 mV | second RC pair up to 42.00 mV (61.72 mV with the deviations), hysteresis up to 23.68 mV, deviations 31.99 mV |
| parallel-group equivalence (`runs/parallel_group_equivalence/summary.json`) | 3S4P with the S6 file and 12 different cells (initial SOC 0.12..0.62, hysteresis state -1..+1, capacity -5..+5 %, R0 -3..+3 %, OCV -0.3..+0.3 %, RC and tau -10..+10 %) against an independent group solver outside Simscape with the same assumptions (no resistance between cells); rerun of 2026-11-03, reproduced with the same numbers on 2026-11-06 | 0.00032 mV | 1 mV | an equal current split would be off by up to 67.92 mV, a model without hysteresis by up to 20.71 mV, and leaving out any one deviation type by 1.33..2.70 mV; up to 10.01 A circulate between the parallel cells at rest |

What this does and does not show:

- **Shown by the three tests:** the series/parallel assembly adds at most 0.0015 mV of numerical
  error to what the cell model predicts, in these three configurations. For a given cell current
  each simulated cell is as good, or as bad, as the cell model; how the current splits between
  different parallel cells is a model prediction, and these tests compare it with no measurement.
- **Compared with measured modules (2026-11-30, `module_blind_check.md`).** Four M50T cells in
  parallel, 25 degC, one discharge per record; every module cell identified from its own
  single-cell records, the module record used only to compare. Module voltage, RMSE / largest
  error in SOC 0.1 to 0.9 (limits 20 / 50 mV):
  - first round, the check as it was fixed (blind), cell models by the rules of S5: 36.8 /
    103.2 mV on the primary record, outside; branch currents within (2.45 % RMSE, 7.50 % at most
    of the mean branch current). The error was that of the cell model over a long constant
    discharge;
  - second round, after the two rules of S7 replaced those of S5: 17.0 / 47.8 mV on the same
    record, within. That record was known when the rules were changed, so this number is not
    blind;
  - a record that had never been simulated (one aged cell among the four): 36.6 / 90.1 mV with
    the rules of S5, outside, and 13.2 / 31.1 mV with those of S7, within. Both rule sets ran on
    it for the first time;
  - the platform's pack with the shipped S7 and the deviations of the four cells, on the primary
    record: 17.2 / 50.6 mV, the largest error 0.6 mV above the limit (with the shipped S5: 45.3 /
    133.6 mV);
  - the records with resistors between the cells stay outside or undecided: the article does not
    say where the resistors sit.
- **Not shown:** a series connection, a module on charge, temperature differences between cells,
  other temperatures, the range below SOC 0.1 (with the rules of S7 the virtual module is 37 to
  113 mV too low there on the two records without resistors and on the two with resistors taken
  with a resistance at the terminals).
  Real modules add effects the virtual pack does not have: interconnect resistances
  (`engine/+bms_engine/build_pack_library.m` builds the parallel assembly from cells only and sets
  none), cell-to-cell differences beyond the measured spread, and temperature differences between
  cells.
- **What the virtual pack logs.** The closed-loop log `plant.csv` holds time, the three group
  voltages, the pack current and the commanded current (for example
  `runs/RUN-20261103-0001/plant.csv`); no per-cell current, SOC or temperature. The validity gate
  estimates each cell's SOC by sharing the pack current equally among the Np cells
  (`docs/architecture.md`). The heterogeneous test above shows how far the modelled split can move
  away from an equal split when cells differ; only measured branch currents can check it on
  hardware. The module check did that comparison with its own tool, which computes the current of
  every cell; the closed-loop log still holds none.
- **The lesson of the module check for a cell test plan** (`module_blind_check.md`, sections 10.3
  and 12.8; section 2.1 below): a slow RC pair identified from rests after short pulses does not
  carry over to a discharge of 90 minutes, and an OCV table needs rested voltages to hold on to,
  down to the lower end of the SOC range.

## 2. Test-protocol checklist for a new cell

Each item gives the recommendation first, then the M50T evidence behind it. Values with no M50T
number next to them (C/20, 10 Hz, 2 h, numbers of cells and records) are recommendations, not
results of this project. Do every item of 2.1 and 2.2 at every temperature you want the model to
be validated for, at least 25 degC.

### 2.1 Cell characterisation

- [ ] **Capacity check before every test series.** A C/10 (or C/20) discharge after a full
  CC-CV charge, with the CV cut-off current and the rest times written down. These two end states
  define SOC 1 and SOC 0. *M50T:* SOC 1 = end of a CC-CV 4.2 V charge (C/100 cut-off) plus rest,
  SOC 0 = 2.5 V cut-off of a C/10 discharge (`docs/identification_m50t.md` section 1). The 25 cells
  span 4.8247..4.9059 Ah (`spread.json`), and the identification cell delivered 4.7849 Ah at 0.5C
  against 4.8600 Ah at C/10 (`runs/ident_m50t_cellD/README.md`, Notes): the rate matters, so
  state it.
- [ ] **Low-rate OCV in both directions.** A full C/20 (or C/10) discharge and a full charge at
  the same rate, each from a rested end state, with the rested voltage after each end. *M50T:* the
  discharge alone gives one branch (S1); a charge added without a hysteresis state made discharges
  worse (S4); both branches as hysteresis (S6) made two of the three charge hold-outs pass (H4
  8.52 mV, H10 8.60 mV) but not H5, a partial reversal right after a discharge (31.52 mV). The
  M50T charge branch had to come from a 0.3C CC-CV charge corrected with the fitted
  dynamics; the hysteresis fit residual is 12.72 mV on that record against 6.34 mV on the C/10
  discharge (`checks.json`, `hysteresis_fit_records`). A low-rate charge needs less correction
  (recommendation, not tested).
- [ ] **GITT or pulse test with at least 20 SOC points, dense below 20 % SOC.** Smaller SOC steps
  (for example 1-2 % SOC per pulse) below 20 % and above 90 % SOC, where the curves are steep and
  where the voltage protections act. *M50T:* 25 pulses of 2.5 A for a median 288.2 s, so about
  0.2 Ah or 4 % SOC per pulse (2.5 A x 288.2 s; current from `docs/identification_m50t.md` at
  commit f298a17); the model breakpoints are 0.025 apart below SOC 0.2, denser than the pulses;
  the bottom bin fails for every stage (section 1.2). Each pulse also gives one rested voltage,
  so the pulse spacing is the spacing of the OCV anchors: the M50T record has three below SOC 0.1
  (at 0.014, 0.053 and 0.094), and the single-cell records of the module data set, with nine
  pulses 10 % of SOC apart, have their lowest at SOC 0.087 to 0.107 (0.059 for the aged cell Y1).
- [ ] **Every pulse complete.** Stop the series, or shorten the last pulse, before the voltage
  limit cuts it. *M50T:* the 25th pulse was truncated to 43.9 s by the 2.5 V limit and had to be
  left out of the RC fits (pulses shorter than 90 % of the nominal duration are excluded), so the
  RC tables are flat below SOC 0.0136 (`checks.json`: `last_pulse_truncated_s`,
  `n_pulses_rc_excluded`, `soc_rc_lowest_used`).
- [ ] **Rest at least 1 h after each pulse, about 2 h near the SOC ends, and keep the voltage at
  the end of every rest.** The rested voltage is OCV data: it anchors the OCV table at that SOC,
  and it is needed down to the lower end, below SOC 0.1 as well. *M50T:* no stage before S7 took
  its OCV from the rested voltages: S1 and S2 used the C/10 curve as measured, S3 and S5 the curve
  plus one constant (+25.37 and +41.52 mV), S4 its average with the 0.3C charge, S6 the centre of
  two branches; the rests served the R0 steps and the RC fits only. The 25 rested voltages of the
  same record ask for +25.2 to +44.0 mV between SOC 0.2 and 0.96, +55.0 mV at SOC 0.135 and
  +190.3 mV at SOC 0.014. An OCV shifted onto them (S7) is one of the two changes that took the
  0.5C discharge H2 from 19.62 to 10.00 mV (`docs/identification_m50t.md` section 7.4). Where no
  rested voltage exists the table is not held: the module data set has none below SOC 0.087 to
  0.107 (0.059 for the aged cell Y1), and below SOC 0.1 the virtual module built by the rules of S7
  is 37 to 113 mV too low on the two records without resistors and on the two with resistors taken
  with a resistance at the terminals (`module_blind_check.md` section 12.9).
- [ ] **Do not read a slow RC pair out of the rest after a short pulse.** A pulse of T seconds
  cannot identify a time constant longer than T: the relaxation shows only what built up during
  the pulse, and scaling that up to a full slow pair multiplies something that was never measured.
  If slow dynamics matter, put what they act on into the fitting data: pulses of more than one
  length, the longest longer than the slowest time constant to be claimed, or a constant-current
  discharge of the length of the intended use (recommendation; the M50T data hold neither).
  *M50T:* with 288 s pulses and 1 h rests the free two-pair fit gave tau2 = 193..1689 s
  (`checks.json`, `two_rc_tau2_range_s`) and scaled the slow pair up by a factor of up to 6.37
  (S5). S5 passed the 0.5C discharge H2 only just (19.62 mV; one pair on the first 10 min, S3:
  20.35 mV), and on a measured module discharged for 90 minutes cell models built this way were
  36.8 mV RMSE off, too low between SOC 0.5 and 0.8. With tau2 bounded by the pulse duration (S7,
  on the cell it is fitted on: 193..288 s; the module cells, with pulses of 360 s: 124..360 s) the
  same module record is at 17.0 mV, and a record that neither rule set had seen at 13.2 mV against
  36.6 mV (section 1.4). The bound is what the data can carry, not a measurement of the cell: a
  pair that is really slower than the pulse is under-read by it (`docs/identification_m50t.md`
  section 7.9).
- [ ] **Pulses in both directions and at two or more current levels**, up to the highest C-rate
  to be claimed, so that R0 (and the RC values) can depend on current and direction, and so that
  rested voltages exist after charge pulses too. *M50T:* discharge pulses at 0.5C only, R0 a
  function of SOC only; validated C-rate range -1.4979..+0.5088 C in [0.3, 0.4). Every rested
  voltage that anchors the OCV of S7 follows a discharge pulse, and S7 is worse than S5 on the
  charge hold-outs (H4 20.61 -> 32.38 mV, H10 16.17 -> 27.01 mV RMSE).
- [ ] **Partial cycles with direction reversals in mid SOC**, for example discharge from full to
  70 %, charge 10 %, discharge to 50 %, charge 10 %, and so on, with and without rests, to identify
  the hysteresis rate (and minor loops, if the model has them). *M50T:* no fitting record reverses
  in mid SOC; rate 44.53 (36.91 with the pulse train added); H5 fails S6 with an RMSE of 31.52 mV
  (criterion 20 mV).

### 2.2 Validation (hold-out) records

Choose them before any model result and never fit on them.

- [ ] **Dynamic profiles over the whole SOC range**: WLTP, UDDS or a real drive profile, from full
  to the discharge cut-off, including regenerative (charge) pulses, at the C-rate range to be
  validated. *M50T:* the WLTP passes from full (H6, H7) reach only the bins 0.7..1.0 (3 bins each,
  `validity_maps.json`); of the counted hold-outs, only H1, the 0.5C discharge H2, the full
  charge H10, the full WLTP discharges H11 and H12 and the Oxford profiles of cell 0036 reach the
  bottom bin (`study_bins.csv`). A validated bin's C-rate range is only what the hold-outs
  reached in it (section 1.2).
- [ ] **Several records per 10 % SOC bin, from more than one cell**: at least 3 records with
  >= 60 s in every bin, from at least 2 cells (recommendation). *M50T:* 10..14 per bin from four
  cells; enough records that every bin was tested, so the failures show errors above the
  criteria, not missing evidence (section 1.2).
- [ ] **Charge records from different starting states**: CC-CV from empty, CC from mid SOC right
  after a discharge, charge after a rest. *M50T:* these decided between the stages: S3 fails the
  full charge H10 (50.36 mV), S6 passes H4 and H10 but fails H5 (31.52 mV), and S7 passes H5
  (15.33 mV) but fails H4 and H10 (32.38 and 27.01 mV), which keeps four of its bins from being
  validated.
- [ ] **A long constant-current record that no fit uses**, at the rate and the length of the
  intended use. *M50T:* H2, the 0.5C discharge of the fitted cell (about 115 min), was the record
  on which the two rules of S7 were selected among eight candidates; the 90 min discharge of a
  measured module then agreed with that choice (`docs/identification_m50t.md` section 7).
- [ ] **An independent capacity reference for every hold-out cell** (its own C/10 capacity in the
  same test campaign). *M50T:* Expt 4 cells B, D, E, F have their own C/10 capacity (4.8562,
  4.8460, 4.8505, 4.8532 Ah; `runs/ident_m50t_cellD/README.md`), so the capacity criterion applies
  to H5-H12; the Oxford cells have none.
- [ ] **Fitting and hold-out data in separate files**, or in clearly separate time ranges of a
  file, all with checksums (section 3, leakage guard).

### 2.3 Cell population and ageing

- [ ] **10 to 25 cells of the same lot**, each with the capacity check and one pulse test, for the
  spread of capacity, R0 and the RC values that the pack uses as per-cell deviations. *M50T:* 25
  beginning-of-life cells give std 0.387 % capacity, 1.582 % R0, 2.356 % R1 + R2 and 2.076 %
  R-weighted time constant (`engine/plant/m50t_spread.json`); the three experiment groups
  (Expt 5, Expt 1, Expt 4: 8, 9 and 8 cells) agree (capacity std 0.32, 0.42 and 0.44 %,
  `spread.json`).
- [ ] **Ageing points, if ageing matters**: the same capacity, OCV and pulse tests at several
  ageing points, plus one hold-out each time. *M50T:* after only 78 cycles (C/10 capacity
  -4.19 %) the identification cell fails every stage (H3; capacity error +4.38 % for S5).

### 2.4 Pack and module

- [ ] **Characterise every module cell alone first** (capacity, pulse R0), so that the module model
  can use each cell's own values (recommendation).
- [ ] **A parallel group with per-cell (branch) currents**: a current sensor in every branch, each
  cell's voltage and surface temperature. *Why:* the current split decides each cell's SOC; with
  dispersed cells an equal split would be off by up to 67.92 mV in the simulated group of Table 3
  (a model result). *M50T:* in the measured 1S4P modules of 2026-11-30 four similar cells shared
  the current equally within the accuracy of the sensors, so that record could not show more than
  "equal"; a module with one cell that differs could (section 1.4). Put cells that differ on
  purpose into at least one module.
- [ ] **A module current that closes the charge balance.** Compare the logged module current with
  the sum of the branch currents and with the charge that the following charge puts back. *M50T:*
  in the Mendeley set the tester's discharge current differs from the current through the cells
  by 8 to 15 % in seven of the nine records looked at; the check had to take the sum of the
  branch currents times a balance factor as its input, and without that factor the primary record
  is outside the criteria (`module_blind_check.md` sections 5.2 and 12.9).
- [ ] **Known interconnect resistances, with their positions**, measured or set on purpose (the
  Mendeley set uses 0, 1 and 3 mOhm). *M50T:* the article does not say where the resistors sit,
  so the records with resistors can be judged only under an assumption about where the resistors
  sit (the 3 mOhm record is outside under the counted one).
- [ ] **A series string if possible** (2 or more groups in series), to check group-to-group
  differences and the group voltages that COV and CUV use.
- [ ] **Rest periods after load**: currents circulate between parallel cells at rest (up to
  10.01 A in the deliberately dispersed simulated group of Table 3).
- [ ] **Blind analysis**: fit on cell-level data only, compare on module data only, criteria fixed
  before any result. Keep records back that are never simulated, for the case that the model is
  changed after the first result. *M50T:* the second round of 2026-11-30 is not blind for the two
  records of the first; the record that had never been simulated is where the old and the new
  rules could be compared on equal terms (section 1.4).

### 2.5 Thermal (only if a thermal model or temperature-dependent claims are wanted)

- [ ] **Heat capacity, entropic coefficient dOCV/dT over SOC, and a cooling coefficient or thermal
  resistance for the cooling actually used** (the kind of data in Zenodo 6421061, cell cooling
  coefficients of base-cooled M50T cells), plus surface (and if possible core) temperature during
  the dynamic tests. *M50T:* no thermal model; the closed loop runs at a fixed pack temperature
  (`docs/architecture.md`). During WLTP the cell surface rose to 29.2 degC in the 25 degC chamber
  (H6) and to 31.4 degC on the full WLTP discharge H11 (`checks.json`, `expt4_records`).

### 2.6 Sampling and metadata

- [ ] **Sampling at 10 Hz or faster around every current step** (from about 1 s before to about
  10 s after), 1 Hz otherwise, with current and voltage on the same clock. *M50T:* the first
  sample after a GITT pulse onset came 0.23..0.30 s after the last rest sample, so the fitted R0
  includes about 0.25 s of polarisation (`runs/ident_m50t_cellD/README.md`, Notes). One Imperial
  cycler (Expt 1) logged a sample 0.002 s before the current step with the voltage already
  dropped, which gave R0 near 0 for four cells until the loader required at least 0.05 s between
  the pre-pulse sample and the onset (`docs/identification_m50t.md` at commit f298a17;
  `MinBeforeGapS` in `engine/+bms_engine/+data/imperial_gitt_pulses.m`). Where the publisher gives
  its own extracted values, compare: the fitted R0 agrees with Imperial's 0.1 s resistance within
  -0.154..+0.212 % on all 25 cells (`runs/ident_m50t_spread/spread.csv`, `r0_dev_pct`).
- [ ] **Metadata with every file:**
  - cell part number, cell ID and lot. *M50T:* the Oxford archive's manifest says "LG M50", its
    README "LG M50T" (`docs/identification_m50t.md` section 1);
  - chamber temperature and surface temperature with the sensor position. *M50T:* a few surface
    samples near -3 degC in one Imperial record look like sensor dropouts
    (`docs/identification_m50t.md` at commit f298a17);
  - the rest and the history before each test (the hysteresis start state of every hold-out had
    to be inferred from record histories, `docs/identification_m50t.md` section 3.2);
  - sign convention and units (Imperial CSV: current in mA, negative on discharge,
    `docs/references.md`), and whether counters such as charge reset at every step (the Imperial
    GITT files reset `Charge (mA.h)` at every cycler step, so charge was integrated from the
    current; `docs/identification_m50t.md` at commit f298a17);
  - the cycler program as actually run. *M50T:* the program file published with Expt 4 is the
    "(new)" program and does not show the edits made in the first loops, and step numbers differ
    between part files, so segments had to be found by step behaviour (`docs/data_sources.md`);
  - the capacity check before each test;
  - raw files and processed files, both kept. *M50T:* one raw Expt 4 file ends in a lead fault
    (voltage alternating between -0.16 and 10.16 V); documented filter rules dropped 238,148 and
    46,361 rows (`docs/data_sources.md`);
  - checksums (SHA-256) published with the files. *M50T:* Mendeley publishes none, so that archive
    is checked by its zip CRC only (`docs/data_sources.md`);
  - an open licence. Every data set used here is CC BY 4.0.

## 3. Method lessons

1. **Fix the criteria and the hold-outs before the first result, and report every hold-out.**
   *M50T:* rules 1-5 of `docs/identification_m50t.md` section 3.1; the first round of method
   corrections was made before any new hold-out number was computed. Corrections are reported as
   BEFORE / AFTER even when small: the RC saturation and SOC-placement fixes moved S3 on H1 from
   17.87 to 16.17 mV and changed no pass/fail (section 2 there).
2. **Validate per SOC bin, not per record.** *M50T:* the first, hand-typed validity envelope of S3
   was SOC 0.05..1.0 and -1.0..+0.3 C (`runs/ident_m50t_cellD/before_2026-11-02/plant_m50t_s3.json`);
   the derived union box was SOC 0.10..1.00 and -1.3193..+0.4825 C, although only 4 of the 9
   counted hold-outs passed in the core (`before_v2_2026-11-02/plant_m50t_s3.json`;
   `docs/identification_m50t.md` at commit e1db124). The strict per-bin map leaves S3 with no
   validated bin. A claim should be as wide as its evidence, not wider.
3. **Guard against leakage between fitting and hold-out data.** Record every file with its SHA-256
   and the index and time ranges used; check same-file pairs for overlap. *M50T:* two such pairs
   exist (the GITT25 file gives the S2/S3/S5/S7 fit and H4; the GITT5 file gives the S4/S6 charge
   and H1); both are disjoint, with gaps of 0.100 s and 0.250 s (`provenance.json`,
   `docs/identification_m50t.md` section 5).
4. **Confirm the cell type of external data with a rule written before any model is evaluated on
   it, and report how much depends on it.** *M50T:* rule 4 counted Oxford cell 0036 as M50T and
   flagged 0047 and 0048 as uncertain (`oxford_cell_type.json`). With that decision S7 ships with
   two validated bins; with no Oxford cell counted S6 would ship with three (SOC 0.2..0.5,
   coverage 0.5405 against 0.3603 for S7); with all three counted S7 ships with one bin
   (`shipped_stage.json`, `rule4_sensitivity`; until 2026-11-30, with S0..S6 only, the three cases
   gave S5, S6 and no validated bin). The rule tested "not M50-like" rather than "M50T-like", and
   it counted the cell that differs most from the Imperial M50T capacity reference
   (`docs/identification_m50t.md` section 3.9). A documented part number and a measured capacity
   for every cell would have made this inference unnecessary.
5. **Watch the Coulomb-counted SOC when capacities differ.** Model SOC is counted with the model
   capacity. *M50T:* cell 0036 delivered at most 4.6141 Ah to the 2.5 V cut-off, so when it
   reaches the cut-off the model still shows SOC 1 - 4.6141 / 4.8600 = 0.051 (0.070 on its
   profile H13, 4.5206 Ah; deliveries from `oxford_cell_type.json`). On the Imperial full WLTP
   discharge H11 the same number is 1 - 4.7330 / 4.8600 = 0.026. The model SOC of cell 0036 runs
   ahead of the cell towards the end of each profile (likely cause of its low-SOC errors; not
   tested). In packs the same issue appears per cell: the gate's equal current split (section 1.4).
6. **Test the identification code on a synthetic truth first.** *M50T:* on a two-RC truth S5
   recovers R1, R2, tau1, tau2 within 0.82, 4.87, 1.56 and 6.27 %; on a truth with hysteresis S6
   recovers the rate within -11.7 % and Mmax within 0.29 mV
   (`runs/ident_m50t_cellD/logs/test_ident_synthetic_v2.log`). A real-data failure can then be
   blamed on the data or the model structure, not the fitting code. A synthetic truth also shows
   what a rule cannot do: on a made-up cell whose slow pair is slower than the pulses (700..1000 s
   against 288 s) S7 puts tau2 at the pulse duration and reads R2 at 0.80..0.82 of the truth
   (console output of `engine/tests/test_ident_synthetic.m`, Part C, 2026-11-30).
7. **Read odd parameter tables as a sign of missing data.** *M50T:* the two-RC fit is not smooth
   between relaxation SOC 0.63 and 0.84 (tau1 54.4 -> 13.9 -> 89.9 s), and S6's Mmax alternates
   between knots (1.49, 20.7, 1.91, 18.7 mV at SOC 0.2..0.5); a stronger smoothness penalty
   raised the fit residual (`docs/identification_m50t.md` section 3.9). S5 and S6 fail H1 and H2
   in [0.5, 0.7), next to the irregular two-RC values. The irregular values were time constants
   of up to 1689 s read from rests after 288 s pulses: with tau2 bounded by the pulse duration
   H1 and H2 pass in those bins (the candidates of 2026-11-30, `docs/identification_m50t.md`
   sections 3.9 and 7.5). Charge and partial-cycle data for the hysteresis are still the data that
   could settle the Mmax pattern (not tested).
8. **Make the plant files deterministic and traceable.** *M50T:* the 9 files in `engine/plant/`
   hold no wall-clock time and no machine path, each of the seven stage files lists the 35 inputs
   of the study with role and SHA-256 (29 distinct files), and a test regenerates them and
   compares them byte for byte with the committed ones (`docs/identification_m50t.md` section 6).
   Every closed-loop result names the plant file by its SHA-256. Adding a stage did not change the
   files of the earlier stages.
9. **When a comparison fails and the model is changed, say what the second comparison is.**
   *M50T:* after the first module result the candidates for the changed rules were fixed by
   principle, the rule that selects one was fixed before any candidate was evaluated, the choice
   was made on cell-level data only, the first result was kept as the "before", and records that
   had never been simulated were added. The second round is still not blind for the records of
   the first, and the documents say so wherever they quote its numbers (`module_blind_check.md`
   section 12.1).

## 4. Minimum viable dataset

> **A. Minimum for protection-software SIL at one temperature**
>
> 1. Datasheet values: voltage window, current limits, nominal capacity.
> 2. A capacity check, and a low-rate (C/20 or C/10) discharge and charge at that temperature, each
>    from a rested end state, with the rested end voltages.
> 3. One pulse (GITT) series at that temperature: at least 20 SOC points with extra points below
>    20 % and above 90 % SOC, complete pulses, at least 1 h rests, discharge and charge pulses.
>    The voltage at the end of every rest is used as an anchor of the OCV, so the rests have to
>    reach down to the lower end of the SOC range.
> 4. One constant-current discharge of the length of the intended use, or pulses of more than one
>    length, if the model is to carry a slow RC pair: a pulse cannot identify a time constant
>    longer than itself.
> 5. At least two dynamic hold-out records at that temperature, full to cut-off with charge
>    segments, and one long constant-current record, never used for fitting, each with its own
>    capacity check, ideally from a second cell.
> 6. The criteria and the per-bin rule, fixed before the first result.
>
> **What to expect, from this project's numbers.** The M50T had roughly items 2, 3 and 5 at
> 25 degC, with these differences: the charge was a 0.3C CC-CV charge, not a low-rate one, there
> were no extra end points and no charge pulses, and it had nothing of item 4. With a C/10
> discharge, the 0.3C CC-CV charge, a 25-pulse GITT with 1 h rests and dynamic hold-outs (stages
> S5, S6 and S7) it reached a core RMSE of 16.17..26.44 mV (S5), 8.52..31.52 mV (S6) and
> 8.50..32.38 mV (S7) on the nine Imperial 25 degC hold-outs, with maxima up to 82.13 mV (S5),
> 94.58 mV (S6) and 100.29 mV (S7), and 26.79..34.61 mV (S5) and 28.63..35.48 mV (S7) on the
> counted external cell 0036 (`study_holdouts.csv`). Per 10 % bin between SOC 0.2 and 0.8 the
> median RMSE over the counted hold-outs was 15.94 mV (S5), 11.04 mV (S6) and 10.39 mV (S7), but
> the bottom bin reached 45.59..176.04 mV (S5) and 33.72..223.26 mV (S7); S5 and S6 validated one
> bin each and S7 two (`study_bins.csv`, 63 rows per stage for the bins 0.2..0.8;
> `validity_maps.json`). The shipped S7 is the best of the three on the 0.5C records H1 and H2 and
> on the drive cycles from full, H6 and H7; S6 is better on the drive cycles to the cut-off (H11,
> H12), and S7 is the worst of the three on two of the three charges (H4 32.38 mV, H10 27.01 mV).
>
> Protection-logic verdicts (trip latency, FET states, fault mask) do not depend on this accuracy
> for their correctness: they are judged on the logged inputs and are not gated by the plant
> validity. A less accurate plant weakens their representativeness instead (would a real pack
> reach that condition at that time?), which the report states as a limitation
> (`docs/architecture.md`). Outcome claims near the protection limits depend on it directly: in
> the closed-loop suites of 2026-11-02 and 2026-11-03 the COV and CUV outcome scenarios (initial
> SOC 0.976 and 0.005) were INCONCLUSIVE. The extra end points of item 3 are what this project
> lacked for those claims; how much they will improve the end bins is not measured yet.

> **B. For a validated pack model across SOC, temperature and C-rate**
>
> 1. Set A at every temperature of the claimed range, with OCV in both directions and pulses at
>    two or more current levels per direction, up to the highest claimed C-rate.
> 2. Partial cycles with mid-SOC direction reversals (hysteresis rate).
> 3. Dynamic hold-outs at every temperature that cover every 10 % SOC bin and the claimed C-rate
>    range: at least 3 records per bin from at least 2 cells, each with an independent capacity.
> 4. 10 to 25 cells of the same lot for the cell-to-cell spread.
> 5. Thermal data if the temperature changes during the scenarios: heat capacity, entropic
>    coefficient, cooling coefficient, surface temperatures.
> 6. Reference tests at ageing points if ageing is claimed.
> 7. Module tests: a parallel group with branch currents, a module current that closes the charge
>    balance and interconnect resistances of known value and position, a charge as well as a
>    discharge, a series string if possible, analysed blind (cell data for fitting, module data
>    for comparison), with some records kept back for a second round.
>
> **What to expect.** This project has no measured result for this set, so no accuracy can be
> promised. The target is the same per-bin criteria (RMSE <= 20 mV, max \|error\| <= 50 mV) in every
> claimed SOC bin, temperature and C-rate range. The M50T shows what the cell model reached at
> 25 degC in mid SOC (box A) and that the virtual pack adds no measurable numerical error to its
> cell model (<= 0.0015 mV, Table 3). On the measured 1S4P modules compared so far (the Mendeley
> set, 2026-11-30) the virtual module was 36.8 mV RMSE away in SOC 0.1 to 0.9 of a full
> discharge with cell models built by the rules of S5; with the rules of S7 it is 17.0 mV away on
> that record and 13.2 mV on a record that had never been simulated, both within 20 mV RMSE and
> 50 mV at most in SOC 0.1 to 0.9. That is one type of parallel module at 25 degC on discharge
> (section 1.4).

## 5. Sources and data citations

Generated outputs (`runs/` is regenerated, not in git):

- `runs/ident_m50t_cellD/` (the regeneration of 2026-11-30, eight stages): `study.csv`,
  `study_holdouts.csv`, `study_bins.csv`, `validity_maps.json`, `shipped_stage.json`,
  `checks.json`, `oxford_cell_type.json`, `provenance.json`, `README.md`; earlier states
  `before_2026-11-02/` and `before_v2_2026-11-02/`; `logs/test_ident_synthetic_v2.log`.
- `runs/rule_candidates/summary.json` (the eight rule candidates of 2026-11-30).
- `runs/ident_m50t_spread/spread.json`, `spread.csv`; `engine/plant/m50t_spread.json`,
  `m50t_s5.json`, `m50t_s7.json`.
- `runs/plant_rc_consistency/consistency.json`, `runs/ecm_simscape_equivalence/equivalence.json`,
  `runs/parallel_group_equivalence/summary.json`.
- `runs/SUITE-B-20261103-164352/suite_result.json` (the suite of 2026-11-03, on S5; the S5 suite
  of 2026-11-02 09:24 UTC is in `runs/_obsolete_prefix2_2026-11-02/SUITE-B-20261102-182412/`),
  `runs/RUN-20261103-0001/plant.csv`.
- Documents: `docs/identification_m50t.md` (current version, and the versions of commits f298a17
  and e1db124), `docs/module_blind_check.md` (every number of the module check quoted here),
  `docs/architecture.md`, `docs/data_sources.md`, `docs/references.md`.
- Figures: `docs/figures/accuracy/guide_data_tiers_h1.png`, `guide_soc_bins.png`,
  `guide_temperature_gap.png`, drawn from `study_holdouts.csv` and `validity_maps.json`.

The results above are derived from the following data sets, all under the licence CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/); citations as the engine writes them
(`docs/references.md`):

- Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: "Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes" [data set]. Zenodo. https://doi.org/10.5281/zenodo.7235858. Licence CC BY 4.0.
- Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: "Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells" [data set]. Zenodo. https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0.
- Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte [data set]. Zenodo. https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0.
- Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E. (2020). Experimental data for "Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models" [data set]. Zenodo. https://doi.org/10.5281/zenodo.4032561. Licence CC BY 4.0. (LG M50 reference of the rule-4 decision only.)

Used by the 1S4P blind check of 2026-11-30 only: Mendeley Data zh58byr53c
(https://doi.org/10.17632/zh58byr53c.2, Piombo et al., Data in Brief 2024). Named but not used yet:
Zenodo 6421061 (cell cooling coefficients, Marzook et al. 2022; a later thermal model). Papers and full references:
`docs/references.md`.
