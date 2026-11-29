# The virtual module against a measured module: the check, written down before it is run

Criteria fixed on 2026-11-29, before any measured module record was simulated. Decided with the lead on the same day:
the check follows the procedure planned in [`plant_model_accuracy.md`](plant_model_accuracy.md) section 4.4, aged
cells are left out, and the record with 3 mOhm between the cells is a secondary result. The numbers of section 8 are
shown to the lead before the first simulation of a module record; a change made before that first simulation is a
change of the plan and is committed as such, a change after it is a change of method (below).

Changes of the plan before the first simulation of a module record (all on 2026-11-29): the wording of rule 5 in
section 4; the currents (sections 5.1 to 5.3, the limits of criterion I in amperes, section 9), after the charge
balance of the records showed that the current the tester logs in the discharge is not the current through the
cells (section 5.2); the report (c) of the cell models (section 10.1). The lead was shown the criteria and the
change of the current rules on 2026-11-29 and had no objection, before the first simulation. The criteria as the
tool reads them are in `tools/module_check/criteria_2026-11-29.json`, committed before the first simulation too.

This file has two parts. Sections 1 to 9 are the check as it was fixed, and they do not change once the first result
of a module exists. Section 10 holds the results: 10.1 (the cell models on their own single-cell records) was
written before any module record was simulated, 10.2 holds the results of the check as it was fixed, and 10.3
what was looked at after those results (no part of the check). A change of method after the first
result is written into section 10 as BEFORE and AFTER, is applied to every record, and leaves the first result in
place. Section 12 holds the second round (12.1); its BEFORE/AFTER is in 12.9, and 10.2 stays as it was.

## 한국어 요약

- **무엇**: 플랫폼의 가상 팩(병렬 그룹)을 실제로 측정한 병렬 모듈과 처음으로 비교하는 검사입니다. 결과를 보기 전에
  어느 기록을, 무엇을, 어떤 기준으로 볼지 이 문서에 먼저 적었습니다(2026-11-29).
- **데이터**: Piombo 등(2024)의 공개 데이터. LG M50T 셀 4개를 병렬로 묶은 모듈을 방전한 기록과, 그 셀 하나하나의
  단일 셀 기록입니다.
- **쓰는 기록**: 25 °C, 셀 사이 연결 저항 0 mΩ, 노화 없는 M50T 모듈 한 개가 주 비교입니다(셀 P7, P17, P19, P13).
  25 °C·3 mΩ 한 개는 보조 결과입니다. 10 °C·40 °C(모델이 온도를 반영하지 않음), 노화 셀이 든 기록(리드 결정;
  2차에서는 그중 두 개를 한 번도 시뮬레이션하지 않은 기록으로 씀, 12.6절), 다른 셀이 섞인 기록은 쓰지 않습니다.
- **절차**: 모듈에 든 셀 네 개를 각자의 단일 셀 기록만으로 식별하고(출하한 셀 모델 S5와 같은 규칙), 그 네 모델을
  플랫폼의 팩과 같은 식으로 병렬로 묶어, 측정된 셀별 전류의 합을 넣습니다. 모듈 기록은 비교에만 쓰고 맞추는 데
  쓰지 않습니다.
- **보는 것과 기준**
  - 모듈 전압: SOC 0.1~0.9 구간에서 RMSE 20 mV 이하, 최대 오차 50 mV 이하(셀 모델의 기준과 같음).
  - 셀별 전류: 셀마다 RMSE가 평균 가지 전류의 5 % 이하, 최대 오차 12.5 % 이하. 전류를 똑같이 나눈다고 본 경우보다
    나은지도 함께 적습니다.
- **미리 알고 있는 측정의 한계**: 방전 구간에서 시험기가 기록한 모듈 전류(14.55 A)와 홀 센서로 잰 셀별 전류의
  합(12.87 A)이 약 12 % 어긋납니다. 처음에는 시험기 값을 기준으로 삼았는데, 전하 수지를 따져 보니 틀린 쪽은 시험기
  기록이었습니다: 시험기 값으로는 방전으로 21.97 Ah가 나갔는데 뒤이은 충전은 19.20 Ah이고, 셀 네 개의 용량 합은
  19.40 Ah입니다. 그래서 모듈 시뮬레이션 전에 규칙을 바로잡았습니다. 입력 전류는 셀별 전류의 합이고, 방전 전하가
  뒤이은 충전 전하와 같아지도록 계수 하나(주 기록 0.988)를 곱합니다. 실제 방전은 0.75C가 아니라 약 0.66C였습니다.
- **결과가 뜻하는 범위**: 모듈 하나, 셀 네 개, 방전 한 번에 대한 것입니다. 기준 안이면 "병렬 모듈 수준까지 실측과
  비교했다"고 말할 수 있고, 팩 전체(직렬 연결부, 셀 사이 온도 차)나 다른 온도·노화에 대해서는 말할 수 없습니다.
- 기준을 넘든 못 넘든 결과는 그대로 10절에 적습니다.
- **결과 (2026-11-30, 10.2절)**: 주 비교에서 **모듈 전압은 기준 밖**입니다(SOC 0.1~0.9에서 RMSE 36.8 mV, 최대
  103.2 mV; 가상 모듈이 평균 27 mV 낮음). **셀별 전류는 기준 안**입니다(셀마다 RMSE 2.45 % 이하, 최대 7.5 % 이하).
  균등 분배보다 가깝다고는 할 수 없습니다(네 셀 중 한 셀만 더 가까움; 실측 전류가 균등 분배와 0.5~1.8 %(RMSE)밖에
  다르지 않아 센서 정확도 수준). 플랫폼의 팩 그대로(출하 S5 + 셀별 편차)는 전압 45.3 mV / 133.6 mV로 역시 기준
  밖입니다. 3 mΩ 기록은 가정한 배치로는 모든 항목이 기준 밖입니다.
- **결과를 본 뒤의 분석 (10.3절, 검사의 일부 아님)**: 셀 모델 하나를 그 셀에 실제로 흐른 전류로 돌려도 같은 자리에서
  같은 크기로 어긋납니다(셀별 RMSE 25.7~43.8 mV). 오차는 병렬로 묶는 계산이 아니라 셀 모델에서 옵니다: 90분 연속
  방전의 SOC 0.5~0.8(6분 펄스 뒤 휴지로 식별한 느린 RC 쌍이 너무 큼)과 0.3 아래(OCV 표가 낮음). 3 mΩ 기록은 양쪽
  버스바에 3 mΩ씩, 단자 쪽 구간에도 있다고 보면 전압 오차가 주 기록과 구간별로 11 mV 안에서 같아집니다(논문에 저항
  위치가 없어 추정).
- **2차 (2026-11-30, 12절): 식별 규칙을 고쳐 다시 비교.** 1차 결과는 그대로 둡니다. 바꾼 것은 셀 식별 규칙 두 가지뿐이고
  (느린 시정수를 펄스 길이 이하로 제한, OCV 표를 60분 휴지 뒤 실측 전압에 고정), 후보 8개 가운데 셀 수준 데이터만으로
  미리 정한 규칙에 따라 골랐습니다. 주 기록의 전압은 36.8 / 103.2 mV에서 **17.0 / 47.8 mV(기준 안)**가 됐습니다. 이 기록은
  이미 본 것이라, **한 번도 시뮬레이션하지 않은 기록**(노화 셀 한 개가 든 0 mΩ 모듈)에서 옛 규칙과 새 규칙을 둘 다 처음
  돌렸습니다: 옛 규칙 36.6 / 90.1 mV(기준 밖), 새 규칙 **13.2 / 31.1 mV(기준 안)**. 플랫폼 팩(새 규칙으로 플랫폼 셀
  데이터에서 만든 셀 파일 + 셀별 편차)은 45.3 / 133.6 mV에서 17.2 / 50.6 mV가 됐습니다(최대 오차가 기준을 0.6 mV 넘음).
  남은 약점: 새 규칙으로 돌린 네 실행(12.9절의 SOC 구간 표)에서 SOC 0.1~0.3이 12~45 mV 낮음, 1 mΩ 기록(0.75C)은
  22.5 / 71.8 mV로 기준 밖, 충전 방향은 나빠짐(12.8절), 입력 전류를 보정하지 않으면(k = 1) 기준 밖.
- **출하 셀 모델 교체 (12.7, 12.10절)**: 새 규칙을 식별 연구의 새 단계 S7로 넣었고, 기존 출하 선택 규칙(검증 구간이 가장
  넓은 단계를 출하)이 S7을 골랐습니다(검증 구간 SOC 0.3~0.5 두 칸, 이전 S5는 0.3~0.4 한 칸). 기존 셀 모델 파일은
  바이트까지 그대로라 S5로 기록된 실행과 기준 기록은 그대로 재현됩니다. 충전 기록에서는 S7이 S5보다 나쁩니다.

## 1. Why, and what a result can show

The platform's pack is built from one cell model and per-cell deviations. [`plant_model_accuracy.md`](plant_model_accuracy.md)
shows that the pack computes that cell model correctly (within 0.0015 mV) and that the current split of a parallel
group agrees with an independent solver of the same equations (0.0003 mV). Neither says how close the model of a
parallel group is to a real one: no measured module has been compared.

This check compares a virtual group of four cells in parallel with a measured one. A result within the criteria
shows that, for this module, cell models identified from single-cell records and joined by the pack's equations
reproduce the module voltage and the sharing of the current. It shows nothing about a series connection, about
temperature differences between cells, about other temperatures or aged cells, and nothing about the firmware side
of the platform.

## 2. Data

Piombo G., Fasolato S., Heymer R., Hidalgo M.F., Faraji Niri M., Raimondo D.M., Marco J., Onori S. (2024). Full
factorial design of experiments dataset for parallel-connected lithium-ion cells imbalanced performance investigation
[data set]. Mendeley Data, V2. https://doi.org/10.17632/zh58byr53c.2. Licence CC BY 4.0. Article: Data in Brief 53
(2024) 110227, doi 10.1016/j.dib.2024.110227.

The files are read in place under the data root (`docs/data_sources.md`); nothing of them is copied into the
repository.

- Cells. The article says that the cells of the "P" series are LG INR21700-M50T (NMC) and those of the "F" series
  Samsung INR21700-50E (NCA), and that "Y1" is the aged NMC cell and "GS3" the aged NCA cell. The data agrees: the
  C/20 discharge of the 19 P cells moves 4.798 to 4.907 Ah (mean 4.859 Ah; the cell the shipped model was identified
  on moved 4.860 Ah at C/10), that of the 18 F cells 4.938 to 4.999 Ah.
- Single-cell records, one pair per cell, chamber at 23 degC: a C/20 discharge from the rested state after a CC-CV
  charge to 2.5 V (10 s logging), and a record of nine steps of 10 % SOC, each with a 1C discharge of 6 min, a rest of
  60 min, a 10 s discharge pulse (-2.66 A), a 10 s charge pulse (+2.0 A) and a multi-sine current (0.1 s logging in
  the pulses and the multi-sine).
- Module records: four cells in parallel in a ladder (the terminals at one end; position 1 is the closest to them),
  with 0, 1 or 3 mOhm between the cells, at 10, 25 or 40 degC. Each record: a charge at C/3 to 4.2 V held until the
  module current is below 200 mA, a rest, a discharge to 2.5 V (0.75C by the test plan; the tester logs -14.55 A,
  and section 5.2 says what flowed), a rest, and a charge. Logged every second: the module voltage, the module
  current of the tester, the four branch currents (Hall sensors), four cell surface temperatures and the ambient
  temperature. Current is positive for charge.

### 2.1 The records of this check

| record | role | cells at positions 1 to 4 | why |
|---|---|---|---|
| `M1_NMC_Unaged_R0_T25` | primary | P7, P17, P19, P13 | M50T only, not aged, 25 degC, no resistance between the cells: the conditions of the platform's pack |
| `M1_NMC_Unaged_R3_T25` | secondary | P17, P4, P10, P16 | as above with 3 mOhm between the cells, which the platform's pack does not have: simulated with a ladder (section 6) |

Not used, with the reason:

- the six records at 10 and 40 degC of the M50T modules without an aged cell: the cell model has no temperature
  dependence;
- `M2_NMC_Unaged_R1_T25`: its own table of cells (and the table of the article) names the aged cell Y1 at position 4,
  whatever its name says;
- the nine records of `NMC_cells/Aged` and every record with Y1 or GS3: aged cells are left out (decided by the lead
  on 2026-11-29: a state of health is not something the virtual pack models, and nothing here could check one);
- the records of `Mixed_cells` and `NCA_cells`: other cells than the M50T.

## 3. What was looked at before these criteria were fixed

Everything that was read of the data set before this file was written, so that a reader can judge whether the
criteria could have been shaped by a result:

- the folder and file names; the article (cell naming, the test procedures, the table of the cells per test);
- every single-cell record of the C/20 discharge (current, charge moved, first and last voltage, temperature); of
  every nine-step record its length, the range of its current and of its voltage and the charge it moves; and the
  step structure of the nine-step record of one cell (P7);
- of every module record of `NMC_cells` and `Mixed_cells`: its table of cells, the names of its columns, its number
  of rows, the smallest and the largest module current and the range of the ambient temperature;
- the eight calibration records of the Hall sensors: the residual of a straight line through current over sensor
  voltage (root mean square 0.03 to 0.08 A for seven sensors, 0.25 A for sensor 8; the module of this check uses
  sensors 1 to 4, with 0.03 to 0.05 A);
- of the two records of section 2.1: per step, the mean of each measured branch current and how far their sum is
  from the module current (section 5.2).

Not looked at: any sample of a measured module voltage. Nothing was simulated against a module record, and no cell
model existed when this file was written.

### 3.1 Read after the criteria were fixed and before the first simulation

Added on 2026-11-29, after the commit that fixed the criteria, to find out why the branch currents do not add up
(section 5.2). Of the raw file of the primary record: per step, the mean voltage of the four Hall sensors, the
voltage of their supply and the module current. The supply is the same in every step (4.992 V), and the sensor
voltages at rest are the same before and after the discharge, so neither a supply change nor a drift of the zero
explains it. With the lines of the calibration records of sensors 1 to 4 and the zero taken from the rest, the sum
of the four is 16 % too small in the discharge and 4 % too small in the charge; with the line of sensor 8 at
position 4, whose gain is the one the processed file appears to use there, it is 9 % too small in the discharge
and 4 % too large in the charge. The cause was not found. Nothing of the plan changed: the two reconciliations of
section 5.2 and the outcome "not assessable" when they disagree stay as they were written. No module voltage was
read for this. (Section 3.2 found the cause one step later, and then the plan did change.)

### 3.2 The charge balance, also before the first simulation

Computed on 2026-11-29 from currents and times only, for the nine records of the folder `NMC_cells/Unaged`: per
step, the charge by the module current of the tester and by the sum of the four branch currents. It showed that
section 5.2 had the wrong reference, and section 5.2 was rewritten before any module record was simulated. No
module voltage was read for it. By then the cell-level results of section 10.1 had been read too.

## 4. The cell models

One model per cell of a module, identified from the single-cell records of that cell alone, with the rules of the
shipped stage S5 ([`identification_m50t.md`](identification_m50t.md)) and only the changes the other record types
force:

1. SOC 1 is the rested state after the CC-CV charge, SOC 0 the 2.5 V cut-off of the low-rate discharge. Current is
   positive for charge.
2. Capacity and OCV(SOC) from the C/20 discharge with `fit_ocv`, on the SOC grid of the study (steps of 0.025 below
   0.2, of 0.05 above), with the ohmic correction of S5 (the mean of R0 + R1 + R2). S5 used a C/10 discharge.
3. R0(SOC) from the nine 10 s discharge pulses: the voltage step from the last rest sample to the first sample after
   the current step (0.1 s logging), as for the pulses of S5.
4. Two RC pairs over SOC from the nine 1C pulses of 6 min and their rests of 60 min, with the two-pair fit of
   `fit_pulses` as S5 uses it (the whole rest, tau2 above three times tau1). S5 used 25 pulses at 0.5C of 288 s.
5. The values on the SOC grid: linear between the identified points, held flat beyond them. (Wording corrected on
   2026-11-29 before any module record was simulated. It said "as in the study", which is true between the points
   only: beyond them the study extrapolates R0 on both sides and the RC values above the highest point. Its pulses
   reach from SOC 0.04 to 1; the pulses here reach from about 0.1 to 0.9, and the same extrapolation would give
   negative time constants at SOC 1 for five of the seven cells. Held flat is what the rule said and what was
   built.)
6. No hysteresis and no temperature dependence, as S5.
7. Nothing is tuned on any module record. A choice these rules leave open is made by one general rule for every cell
   and is reported.

Reported for every cell before a module is simulated (single-cell data only): the replay of its nine-step record
(RMSE and largest error for SOC 0.1 to 0.9), and the same over the samples no fit uses (the multi-sine currents and
the charge pulses).

## 5. The simulation and the quantities

### 5.1 The virtual group

- Four cells in parallel with the cell equations and the state update of the platform's plant
  (`bms_core/pyengine/pack.py`): one terminal voltage, the cell currents sum to the input current. Because the
  platform's `Pack` takes one cell table with per-cell scale factors and this check needs a table per cell, the group
  is computed by `tools/module_check/group_model.py`. Its tests hold it equal to `Pack` wherever `Pack` can express
  the same group (the same bits), and for four different cells against an integration of the cell equations
  written in the test (the test asserts 0.001 mV). The cell-level numbers of section 10.1 come from another simulator,
  `ecm_simulate` of the identification: on a constant discharge from SOC 0.97 to 0.02 with the cell files of this
  check the two differ by at most 0.05 mV, so a difference between the cell-level and the module-level results is
  not one of the tools.
- Input: in the discharge the sum of the four measured branch currents times the factor k of section 5.2, held from
  each sample to the next (1 s); zero in the rest after it.
- Start: the last sample of the rest before the discharge (step 4, 30 min after the end of the charge). The SOC of
  every cell is the one at which its OCV table has the module voltage of that sample; the RC states are zero. That one
  voltage value is the only measured voltage the simulation takes.
- Judged: the discharge at 0.75C to 2.5 V (step 5). Reported without a verdict: the rest after it (step 6).
- The charging steps get no verdict. The cell models are identified from discharges only, and a cell with a
  silicon-graphite electrode has an OCV hysteresis that these records do not show (the shipped S5 does not hold its
  criteria on its full-charge hold-out either). The charge after the discharge is simulated from the last sample of
  the rest before it and reported as outside the identification data.

### 5.2 The currents (rewritten on 2026-11-29, before any module record was simulated)

What the first version said, and why it was wrong. The first version took the module current that the tester logs
as the reference and made the four branch currents add up to it, because the two differ in the discharge: in the
primary record the tester logs -14.55 A and the four branch currents sum to -12.87 A (within 0.1 A of each other at
rest and in the charge). The charge balance shows that the logged current of the tester is the one that is off. A
discharge between two charges that end the same way (4.2 V, 200 mA) has to move the charge that the charge after it
puts back. For the nine records of the folder `NMC_cells/Unaged`, from currents and times only:

| record | discharge by the tester's current [Ah] | discharge by the sum of the branch currents [Ah] | charge after it by the tester's current [Ah] | first over third | second over third |
|---|---|---|---|---|---|
| M1, 0 mOhm, 10 degC | 21.00 | 18.50 | 18.34 | 1.145 | 1.009 |
| M1, 0 mOhm, 25 degC (primary) | 21.97 | 19.43 | 19.20 | 1.145 | 1.012 |
| M1, 0 mOhm, 40 degC | 17.45 | 19.61 | 19.32 | 0.904 | 1.015 |
| M1, 3 mOhm, 10 degC | 16.08 | 17.93 | 17.75 | 0.906 | 1.010 |
| M1, 3 mOhm, 25 degC (secondary) | 17.08 | 18.90 | 18.58 | 0.920 | 1.018 |
| M1, 3 mOhm, 40 degC | 21.88 | 19.29 | 19.02 | 1.150 | 1.014 |
| M2, 1 mOhm, 10 degC | 18.37 | 18.38 | 18.40 | 0.999 | 0.999 |
| M2, 1 mOhm, 25 degC | 19.15 | 19.08 | 19.06 | 1.004 | 1.001 |
| M2, 1 mOhm, 40 degC | 17.26 | 19.55 | 19.54 | 0.884 | 1.001 |

(Rounding of two values of the first column, 17.08 and 17.26 Ah, corrected on 2026-11-30.)

By the tester's current the primary module would have given 21.97 Ah and taken 19.20 Ah back; its four cells hold
19.40 Ah at C/20. By the branch currents the discharge and the charge after it agree within 1.8 % in every record.
In the constant-current charge steps (2 and 7) the two measurements agree within 2.6 % in every record (the sum of
the branch currents of the M1 modules reads 0.9 to 2.6 % more than the tester; 0.6 to 2.9 % per step with the
constant-voltage steps 3 and 8; steps named on 2026-11-30). So in the discharge of seven of the nine records the
current the tester logs is not the current through the cells, by 8 to 15 % in one direction or the other, and the
sum of the branch currents is, within 1 to 2 %. The data set does not say why. The primary module was discharged
with about 12.7 A (0.66C), not 14.55 A; the secondary one with about 15.8 A (0.82C).

The rules:

- The input of the simulation in the discharge is the sum of the four measured branch currents times one factor k
  per record, which makes the charge of the discharge (step 5) equal to the charge of the charge after it (steps 7
  and 8, by the tester's current, which the branch currents confirm in the charge): k = 0.988 for the primary record
  and 0.983 for the secondary one. The factor takes out the small gain error of the sensors that the charge steps
  show; the course over time comes from the sensors.
- The measured branch currents are compared after the same factor k, so that they add up to the input.
- Reported next to it: k = 1, the branch currents and their sum as they were measured.
- The current the tester logs in the discharge step is not used. In the rest after the discharge the input is the
  tester's current, which is zero there.
- The first version made the branch currents add up to the reference in two ways (one common factor, one common
  offset) and called a criterion "not assessable" when the two led to different outcomes. With the input defined
  as above the branch currents times k add up to the input already, so both ways leave them as they are. The tool
  still computes both and the rule stays, for a record in which they would differ.

What this leaves open: the factor k rests on the cells giving back the charge they take, which lithium-ion cells do
to well within 1 %, and on the tester's current in the charge. The input is therefore known to about 1 %, which over
the discharge is about 1 % of SOC at its end.

### 5.3 Quantities

- Module voltage: the error of the simulated terminal voltage, over the discharge. RMSE and largest error in the core
  window (samples where the mean simulated SOC of the four cells is in 0.1 to 0.9, the window of the cell study);
  the same per SOC bin of 0.1 with at least 60 s of samples; the parts outside the core window separately.
- Branch currents: per cell, RMSE and largest error of the simulated current against the measured branch current
  times k in the same core window, in amperes and as a fraction of the mean branch current (the input current over
  four, about 3.18 A in the primary record); the same over the whole discharge, reported.
- The same two against the equal split (every cell carries a quarter), as the baseline a model has to beat.
- Reported without a criterion: the simulated terminal voltage at the measured end of the discharge, the SOC of the
  four cells there, the factor k with the charges it comes from, and every quantity above with k = 1.

## 6. The record with 3 mOhm between the cells (secondary)

The platform's pack has no resistance between the cells of a group, so this record cannot be run by the platform as
it is. The check simulates it with a ladder: position 1 at the terminals, one resistance between each pair of
neighbouring positions, carrying the current of all cells further out. The article does not say on which bar the
resistors sit, how many there are, or whether one sits between the terminals and the first cell. Counted: 3 mOhm
per neighbouring pair, none at the terminals. Reported next to it: 6 mOhm per pair (resistors on both bars).

Same quantities and criteria as the primary record. Its outcome is reported as secondary and is no part of a
statement about the platform's pack.

## 7. The platform's pack as it is (reported with the same criteria)

The comparison above uses a model per cell. The platform builds a pack from the shipped S5 and per-cell deviations,
so the primary record is also run that way, with `Pack` itself (one group of four):

- deviations from the single-cell records only: capacity, the C/20 capacity of the cell over the capacity of S5,
  minus one; R0, the mean over the nine R0 points of the cell of its R0 over that of S5 at the same SOC, minus one;
  every other deviation zero;
- and once more with no deviation at all (four equal cells), where only the voltage can be compared.

The outcomes are reported as "the platform's pack" next to the primary outcome.

## 8. Criteria

Fixed for the judged step of each record, each outcome one of: within, outside, not assessable.

| id | quantity | within when | why this number |
|---|---|---|---|
| V | module voltage, core window | RMSE at most 20 mV and largest error at most 50 mV | the criteria of the cell model since 2026-10-25; a group at one terminal voltage should be as close as its cells |
| I | every branch current (measured, times k), core window | RMSE at most 5 % of the mean branch current and largest error at most 12.5 % (0.159 A and 0.397 A at the 3.18 A of the primary record) | several times the residual of the sensor calibration (0.03 to 0.05 A); the same ratio of largest error to RMSE as V |
| B | against the equal split | reported for every cell: the RMSE of the model is below that of the equal split, or not | with similar cells the equal split can be within I by itself, so I alone would not show that the sharing is reproduced |

The two fractions of criterion I are the criterion and did not change. The first version gave them in amperes for
3.64 A, a quarter of the current the tester logs (0.182 A and 0.455 A); the mean branch current is a quarter of the
input of section 5.2.

An outcome "outside" is a result like any other and is reported as it is.

## 9. Known before the run

- One module, four cells, one discharge of about 90 minutes. The single-cell records were taken at 23 degC, the
  module at 25 degC (ambient 24.6 to 27.8 degC in the primary record), and the cells warm up during the discharge;
  the model knows no temperature.
- The discharge ran at about 0.66C, not at the 0.75C of the test plan, and its current is known to about 1 %
  (section 5.2). Over the discharge that is about 1 % of SOC at its end, where the voltage of a cell is steep.
- The four sensors have their own small gain errors, which one common factor does not take out. The shares of the
  cells are therefore known to about 1 % of a branch current as well.
- A module called "0 mOhm" still has the resistance of its bars and contacts, which the article calls negligible and
  does not give.
- The cell models are 9 to 13 mV too high under a constant discharge current on their own records, and 37 to 53 mV
  too low in the last cycle of their records, near SOC 0.1 (section 10.1; corrected on 2026-11-30 from "at rest near
  SOC 0.1": those samples are under current).
- The shipped S5 is validated under the strict rule in one SOC bin. This check does not widen that: its primary
  outcome is about models identified per cell, and section 7 says how the shipped model does on the same record.

## 10. Results

### 10.1 The cell models on their own records (written before any module record was simulated)

Seven models, one per cell of the two records, by the rules of section 4 (`bms_engine.ident.run_piombo_cells`, which
writes one cell file per cell and `summary.json` into `runs/module_1s4p/cells/`). All numbers come from the replay of
the nine-step record of the cell itself, started at SOC 1. Errors are model minus measurement.

| cell | capacity [Ah] | R0 [mOhm] | (a) whole replay, SOC 0.1 to 0.9: RMSE / largest [mV] | (b) multi-sine currents: RMSE / largest [mV] | (b) charge pulses: RMSE / largest [mV] | (c) under the 1C pulses, SOC 0.1 to 0.9: RMSE / largest / mean [mV] |
|---|---|---|---|---|---|---|
| P7 | 4.849 | 26.5 to 30.5 | 9.8 / 102.4 | 22.2 / 102.4 | 17.6 / 49.7 | 15.9 / 35.3 / +9.4 |
| P17 | 4.844 | 27.4 to 31.2 | 10.4 / 111.8 | 24.6 / 111.8 | 18.5 / 52.4 | 16.1 / 35.7 / +9.3 |
| P19 | 4.904 | 25.6 to 28.4 | 16.3 / 82.0 | 18.1 / 82.0 | 17.8 / 49.9 | 18.6 / 40.6 / +12.5 |
| P13 | 4.798 | 25.6 to 30.2 | 9.2 / 83.8 | 19.6 / 83.8 | 19.9 / 57.6 | 15.5 / 29.5 / +9.0 |
| P4 | 4.835 | 26.9 to 31.1 | 13.8 / 168.7 | 37.4 / 168.7 | 19.1 / 54.5 | 16.3 / 34.2 / +9.6 |
| P10 | 4.832 | 26.9 to 31.2 | 10.4 / 110.5 | 24.9 / 110.5 | 19.4 / 55.4 | 16.2 / 34.0 / +9.4 |
| P16 | 4.902 | 25.9 to 29.1 | 17.0 / 105.6 | 22.7 / 105.6 | 17.9 / 50.2 | 18.9 / 40.3 / +12.6 |

(a) contains the fitting data. (b) are the samples no fit uses. (c) are the samples under the current of the nine
1C pulses: no identified parameter depends on their voltage (the first sample of each pulse goes to the pulse fit,
whose R0 is not used; said more exactly on 2026-11-30). The RC values come from the rest after the same pulse, so
they are neither fitting data nor a hold-out. (c) was added to the report after (a) and (b) had been seen, because a constant
discharge current is the load of the module check; it changed nothing of the models (the seven cell files have the
same bytes before and after). (Rounding of seven values of P7, P17, P13 and P4 corrected on 2026-11-30: they had been
rounded twice; the source is the same `summary.json`.)

What these numbers say:

- Under a constant discharge current the models show too little voltage drop: 9 to 13 mV above the measurement on
  average, RMSE 15.5 to 18.9 mV, largest error 30 to 41 mV. That is inside the numbers of the cell study (20 and
  50 mV), on pulses of 6 minutes. The discharge of the module lasts about 90 minutes (70 minutes in the secondary
  record; corrected on 2026-11-30 from "about 75 minutes").
- The largest errors of the replay, 82 to 169 mV, are in the multi-sine currents (up to 19.3 A, four times the
  largest current of any fit). For every cell that is above the 50 mV of the cell study. A property of the records
  adds to it: inside a multi-sine step the voltage moves less per ampere than at the step of a 10 s pulse, by a factor
  that is the same in all nine cycles of a cell (1.20 to 1.29 for six of the seven cells, 1.50 for P4). R0 comes from
  the pulses, so the model overstates the voltage swing there. The cause is not known; `bms_engine.data.piombo2024`
  describes it. The module check has no fast current changes.
- At the lower end the models are too low: in the last cycle of the record (SOC about 0.1) 37 to 53 mV below the
  measurement. The OCV comes from one continuous C/20 discharge with one constant correction.
- In the charge pulses the models are 12 to 13 mV below the measurement on average. They hold no OCV hysteresis
  (section 5.1).
- Over the whole record the mean error is -7 to -9 mV and the RMSE 15.5 to 19.5 mV.

Nothing of sections 4 to 8 was changed after these numbers were seen.

### 10.2 The module records (run on 2026-11-30)

Run at the commit that holds the tool and the criteria file, with the sub-step of the platform (0.002 s). All eight
runs were fixed before the first one was started, and they were started together. The outcomes are those of section
8. One run per record is counted; the others are reported next to it, as planned.

| run | V: RMSE / largest / mean error [mV] (limits 20 / 50) | V | I: worst cell, RMSE / largest [% of the mean branch current] (limits 5 / 12.5) | I | B: RMSE of the model over RMSE of the equal split, positions 1 to 4 | B |
|---|---|---|---|---|---|---|
| **primary, counted**: four cell models, no resistance between the cells, k = 0.9879 | **36.8 / 103.2** / -27.2 | **outside** | **2.45 / 7.50** | **within** | 1.29 / 2.92 / 2.12 / 0.76 | **outside** |
| primary with k = 1 (currents as measured) | 45.7 / 135.6 / -35.7 | outside | 2.49 / 7.79 | within | 1.34 / 3.13 / 2.17 / 0.82 | outside |
| the platform's pack: shipped S5 with the capacity and R0 deviations of the four cells (section 7) | 45.3 / 133.6 / -34.2 | outside | 1.35 / 4.58 | within | 0.94 / 2.02 / 1.17 / 0.52 | outside |
| the platform's pack: shipped S5, four equal cells | 43.5 / 127.1 / -32.4 | outside | 1.76 / 7.22 | within | 1 / 1 / 1 / 1 (the model is the equal split) | outside by the tool (ratio 1 by construction; B carries no information here) |
| **secondary, counted**: 3 mOhm between neighbours, k = 0.9828 | **113.9 / 141.9** / +112.2 | **outside** | **9.26 / 21.57** | **outside** | 0.63 / 1.002 / 0.63 / 0.75 | **outside** |
| secondary with k = 1 | 100.4 / 131.8 / +97.8 | outside | 9.05 / 21.69 | outside | 0.64 / 1.14 / 0.64 / 0.78 | outside |
| secondary with 6 mOhm between neighbours | 71.1 / 100.6 / +68.2 | outside | 7.12 / 13.95 | outside | 0.49 / 1.11 / 0.56 / 0.54 | outside |
| secondary with no resistance between the cells (what a pack without links says) | 156.3 / 187.0 / +154.8 | outside | 15.48 / 36.63 | outside | 1.06 / 1.14 / 0.97 / 1.18 | outside |

The mean branch current is 3.18 A in the primary record and 3.96 A in the secondary one. Both ways of making the
branch currents add up give the same numbers in every run, as section 5.2 expected, so no outcome is "not
assessable". With four equal cells the model is the equal split itself, so B carries no information for that run:
the tool reports it outside, with a ratio of 1 up to rounding (corrected on 2026-11-30; the table said "does not
apply", which is no outcome of section 8). That run also shows that the equal split alone is within criterion I on
this record (1.76 % and 7.22 %), which is why B is part of the check.

**What the check says.** For the primary record, the one with the conditions of the platform's pack:

- **Module voltage: outside.** RMSE 36.8 mV against 20 mV, largest error 103.2 mV against 50 mV, in the core window.
  The virtual module is too low by 27 mV on average.
- **Branch currents: within.** Every cell within 2.45 % (RMSE) and 7.50 % (largest error) of the mean branch current,
  against limits of 5 % and 12.5 %.
- **Against the equal split: outside.** The model is closer to the measurement than the equal split in one cell of
  four. The measured branch currents differ from the equal split by 0.5 to 1.8 % (RMSE), which is the size of the
  accuracy of the sensors (section 9), so this record cannot show a sharing that differs from "equal"; it shows that
  the model's own departures from the equal split (0.9 to 2.1 %, RMSE) are not the measured ones: the model is 1.1 to
  2.5 % (RMSE) away from the measured currents.

So the check as it was fixed does not show that the virtual module reproduces the voltage of the measured module
within the limits of the cell study. The platform's pack as shipped is outside as well (45.3 mV / 133.6 mV).

The primary record by SOC bin (mean simulated SOC; errors are model minus measurement, in mV):

| SOC bin | 0.9-1.0 | 0.8-0.9 | 0.7-0.8 | 0.6-0.7 | 0.5-0.6 | 0.4-0.5 | 0.3-0.4 | 0.2-0.3 | 0.1-0.2 | 0-0.1 |
|---|---|---|---|---|---|---|---|---|---|---|
| four cell models: mean error | +1 | -4 | -26 | -55 | -36 | -5 | -1 | -28 | -63 | -133 |
| four cell models: RMSE | 6.2 | 6.3 | 27.6 | 55.5 | 37.8 | 6.6 | 1.6 | 29.6 | 67.7 | 142.0 |
| four cell models: largest error | 14.9 | 16.0 | 41.5 | 63.7 | 58.0 | 16.0 | 5.1 | 38.9 | 103.2 | 247.3 |
| the platform's pack with deviations: mean error | +9 | +4 | -15 | -63 | -59 | -24 | -17 | -23 | -77 | -299 |
| the platform's pack with deviations: RMSE | 9.1 | 5.2 | 20.5 | 64.0 | 59.9 | 25.0 | 17.4 | 23.2 | 82.5 | 335.1 |

Above SOC 0.8 and between 0.3 and 0.5 the error of the four cell models is at most 16.0 mV. The error sits between
SOC 0.5 and 0.8 (up to 64 mV too low) and below 0.3 (growing to 103 mV at SOC 0.1).

The branch currents of the primary record in the core window (errors against the measured current times k):

| position (cell) | 1 (P7) | 2 (P17) | 3 (P19) | 4 (P13) |
|---|---|---|---|---|
| model: RMSE [A] (of the mean branch current) | 0.034 (1.06 %) | 0.045 (1.42 %) | 0.078 (2.45 %) | 0.045 (1.40 %) |
| model: largest error [A] | 0.102 (3.22 %) | 0.186 (5.84 %) | 0.238 (7.50 %) | 0.233 (7.32 %) |
| equal split: RMSE [A] | 0.026 (0.82 %) | 0.015 (0.49 %) | 0.037 (1.16 %) | 0.058 (1.83 %) |
| equal split: largest error [A] | 0.088 (2.78 %) | 0.065 (2.04 %) | 0.092 (2.91 %) | 0.230 (7.22 %) |

Reported without a criterion, as planned:

- The start: 4.1702 V after a rest of 1799 s; SOC 0.986, 0.986, 0.988, 0.986 (the four cell models), 0.976 (S5).
- The input: the branch currents move 19.432 Ah in the discharge, the charge after it 19.196 Ah, so k = 0.98786; the
  mean input is 12.71 A, where the tester logs 14.55 A (21.97 Ah).
- The first sample of the discharge: 4.0786 V measured, 4.0850 V simulated. The step of the voltage when the current
  sets in is reproduced within 7 mV, so the module without resistance between the cells shows no resistance that the
  model lacks.
- The end of the discharge: the mean simulated SOC is -0.003 when the measured module reaches 2.5 V, and the
  simulated voltage is 2.305 V there (195 mV low; 247 mV low at most, shortly before). After 45 minutes of rest the
  module is at 2.936 V and the virtual one at 2.511 V: the OCV tables end at 2.51 V at SOC 0, and a module
  discharged to 2.5 V comes to rest 0.4 V above that.
- With k = 1 every voltage number is worse (45.7 mV / 135.6 mV): the charge balance moved the input toward the
  measurement, it did not bring the check inside.

The secondary record (3 mOhm between the cells) is outside in every quantity under the counted assumption. The
simulated voltage is about 110 mV too high over the whole discharge, from its first sample on (3.877 V measured,
4.016 V simulated), and the current of the first position is off by 9 % (RMSE). With 6 mOhm between neighbours both
the voltage and the currents are closer, and neither is within. With no resistance between the cells the model
is as far from the measured currents as the equal split (ratios 0.97 to 1.18): the unequal sharing of this
record comes from the resistance between its cells. Section 10.3 looks at why the voltage is off.

### 10.3 After the result: where the error comes from (not part of the check)

Everything in this section was done after the results of 10.2 were known. It changes no outcome and is no result of
the check; it is here so that a reader can see what the result is made of. No model was changed.

**The cell models, not the equations of the pack.** In a module without resistance between the cells every cell sits
at the terminal voltage. Each cell model was therefore run alone, driven by the current its own cell carried
(measured, times k), from the same start:

| | P7 alone | P17 alone | P19 alone | P13 alone | the four as a group (10.2) |
|---|---|---|---|---|---|
| RMSE / largest error in the core window [mV] | 43.8 / 126.7 | 43.7 / 119.9 | 25.7 / 67.8 | 35.2 / 95.3 | 36.8 / 103.2 |
| mean error [mV] | -34.3 | -35.1 | -14.3 | -25.5 | -27.2 |
| mean error in SOC 0.6-0.7 [mV] | -62 | -64 | -40 | -56 | -55 |
| mean error in SOC 0.1-0.2 [mV] | -77 | -73 | -42 | -57 | -63 |

A single cell model that is given the current its cell really carried is off in the same places and by the same
amounts as the group. The current split of the group adds nothing to the voltage error: the error is that of the
cell models under a long constant discharge.

**Which part of a cell model.** The group again with one part of every cell model switched off (same input):

| | as identified | without the second, slow RC pair | without both RC pairs |
|---|---|---|---|
| RMSE / largest error in the core window [mV] | 36.8 / 103.2 | 30.3 / 66.0 | 68.7 / 93.3 |
| mean error [mV] | -27.2 | +20.8 | +66.6 |
| mean error per bin, SOC 0.9-1.0 down to 0.1-0.2 [mV] | +1, -4, -26, -55, -36, -5, -1, -28, -63 | +24, +32, +30, +24, +19, +29, +41, +19, -28 | +46, +62, +68, +67, +65, +81, +88, +65, +37 |

The cells do have a slow voltage drop that the first RC pair and R0 do not hold (without the second pair the model
is 20 to 40 mV too high). The second RC pair holds too much of it between SOC 0.5 and 0.8: at SOC 0.7 its
resistance comes out at 47 to 56 mOhm with a time constant of 1490 to 1760 s. These values come from the rest of
60 minutes after a pulse of 6 minutes, scaled up by a factor of 4.7 to 5.4 because the pulse is short against the
time constant (the saturation correction of `fit_pulses`); a discharge of 90 minutes lets the pair build up fully,
and the cells do not drop that much. Below
SOC 0.3 the OCV tables are too low as well (section 10.1). The shipped S5 has the same structure and the same kind of
values there (54 mOhm and 1237 s at SOC 0.65).

**Temperature.** The surface temperature of the cells rose from 24.9-25.4 degC to 26.7-28.7 degC during the
discharge. A rise of 1.6 to 3.5 K does not explain errors of this size.

**The secondary record and a resistance at the terminals.** A resistance between the module terminals and the first
cell changes no cell current; it moves the terminal voltage by its value times the input current, so it can be added
to a finished run. For the run with 6 mOhm between neighbours, the terminal resistance that gives the mean error of
the primary record is 6.03 mOhm, and with 6 mOhm:

| SOC bin | 0.9-1.0 | 0.8-0.9 | 0.7-0.8 | 0.6-0.7 | 0.5-0.6 | 0.4-0.5 | 0.3-0.4 | 0.2-0.3 | 0.1-0.2 |
|---|---|---|---|---|---|---|---|---|---|
| secondary record, 6 mOhm between neighbours and 6 mOhm at the terminals: mean error [mV] | +5 | -7 | -33 | -54 | -35 | -9 | -4 | -20 | -52 |
| primary record: mean error [mV] | +1 | -4 | -26 | -55 | -36 | -5 | -1 | -28 | -63 |

With that topology the voltage of the secondary record has RMSE 33.6 mV and a largest error of 81.3 mV in the core
window, and its error by SOC bin is that of the primary record within 11 mV. The article does not say where the
resistors sit; these numbers fit a module with 3 mOhm on both bars in every segment, the one at the terminals
included. If that is what was built, the second module (three other cells, a current a quarter higher) shows the same
cell-model error as the first, and the ladder adds no error of its own to the voltage. This is a reading of the
result, found after it; the counted assumption (3 mOhm per pair, none at the terminals) stands as the outcome of the
check. The branch currents do not depend on the terminal resistance: with 6 mOhm between neighbours their RMSE is
3.8 to 7.1 % per cell (above 5 % in two cells), where the equal split is off by 3.4 to 14.7 %.

**What this means for the platform.**

- The equations that join cells in parallel are not where the error is. This is the first comparison of them with a
  measurement, and nothing in it speaks against them.
- The cell model built by the S5 rules does not hold 20 mV / 50 mV over a long constant discharge: it is too low
  between SOC 0.5 and 0.8 and below 0.3. On this record it holds them where it was validated before (SOC 0.3 to 0.4:
  RMSE 1.6 mV with the cell models of the module, 17.4 mV with the shipped S5) and in SOC 0.8 to 1.0.
- The validity map of the shipped model (one validated SOC bin) already keeps the platform from making outcome claims
  outside that bin. This check gives no reason to widen it.
- Improving the slow dynamics and the low-SOC OCV of the cell model is a change of the identification, not of this
  check, and is the lead's decision.

## 11. How to repeat it

The data set has to be under the data root (`docs/data_sources.md`; `tools/get_data.py --set all`). MATLAB R2026a for
steps 1 and 2, Python 3.12 for the rest, from the root of the working tree.

1. The cell models and their own results (section 10.1), into `runs/module_1s4p/cells/` (not in git):
   `matlab -batch "addpath('engine'); bms_engine.ident.run_piombo_cells();"`
2. The two module records as CSV files, into a folder outside the repository (a CSV is a full copy of a published
   record): `bms_engine.data.piombo2024_module("M1_NMC_Unaged_R0_T25", CsvFile = "<folder>/M1_NMC_Unaged_R0_T25.csv")`,
   and the same for `M1_NMC_Unaged_R3_T25`.
3. The deviations of the platform's pack for the cells of the primary record (section 7):
   `py -3.12 -P tools/module_check/platform_deviation.py --summary runs/module_1s4p/cells/summary.json --stage engine/plant/m50t_s5.json --cells P7 P17 P19 P13 --out runs/module_1s4p/platform/deviation_R0_T25.json`
4. The runs of section 10.2, each with `--criteria tools/module_check/criteria_2026-11-29.json --input branch-sum`
   and, except for the two runs with k = 1, `--balance-steps 7 8`:
   - primary: `py -3.12 -P tools/module_check/run_check.py --record <folder>/M1_NMC_Unaged_R0_T25.csv --cells runs/module_1s4p/cells/P7.json runs/module_1s4p/cells/P17.json runs/module_1s4p/cells/P19.json runs/module_1s4p/cells/P13.json --out <out folder>` with the options above;
   - the platform's pack: `--platform-stage engine/plant/m50t_s5.json` in place of `--cells ...`, with
     `--deviation runs/module_1s4p/platform/deviation_R0_T25.json` or without a deviation file;
   - secondary: the record `M1_NMC_Unaged_R3_T25.csv`, the cells P17, P4, P10, P16 in that order, and
     `--link-mohm 3`, `6` or `0`.

These are the commands of the first round. The platform's pack as shipped since 2026-11-30 takes
`--platform-stage engine/plant/m50t_s7.json` with the same deviation file: the capacity, SOC grid and R0 tables of
`m50t_s5.json` and `m50t_s7.json` are equal, and so are the deviation files of both rounds. The second round
(section 12) uses the same commands: its cell files come from
`bms_engine.ident.run_piombo_cells(cells, RcRule = "tau_pulse", OcvRule = "rest")` (into
`runs/module_1s4p/cells_tau_pulse_rest/`, 12.8; the cells of the records of 12.6 are named in `cells`, and are made
with the default rules of the first round as well), the records of 12.6 are exported as in step 2, and
`--terminal-mohm` adds the resistance at the terminals that 12.5 and 12.6 declare.

Each run writes `report.json` (inputs with their hashes, criteria, metrics, outcomes; the same inputs give the same
bytes) and `simulated.csv`. The tests of the tools need no data: `tests/python/test_module_check.py`,
`tests/python/test_module_check_deviation.py`, `engine/tests/test_ident_piombo_cells.m` (its second part and
`engine/tests/test_data_piombo_module.m` read the data set and are skipped without it).

## 12. Second round: the identification rules of the cell model, changed after the first result

Decided by the lead on 2026-11-30, after the results of section 10.2: improve the cell model, compare again, and
keep the first result as the "before". This section fixes how, before any candidate was evaluated.

### 12.1 What this round is

The result of section 10.2 stands: it is the outcome of the check as it was fixed. The second round is not blind in
the sense of sections 1 to 9, because the results of the two records were known when the rules were changed. What
keeps it from being a fit to those records:

1. Only the identification rules of the cell models change (rules 2 and 4 of section 4). The records, the input
   current (section 5.2), the quantities, the criteria and the tool stay as they are, except that the tool gains the
   option `--terminal-mohm` of 12.5 (said here on 2026-11-30; 12.5 and the tool had it from the commit of this plan).
2. The new rules are chosen from candidates that were fixed by principle, on cell-level data only, by a selection
   rule fixed here before any candidate was evaluated (12.2 to 12.4). No module record is simulated while the rules
   are chosen.
3. The chosen rules and their cell-level results are committed before a module record is simulated again.
4. All eight runs of section 10.2 are repeated and reported next to the first round, whatever they show.
5. Records that were never simulated are added if the lead agrees (12.6). On those, the old and the new rules are
   both run for the first time.

### 12.2 The candidates

Why these: section 10.3 traced the error to two rules. The second RC pair is identified from the rest after a pulse
and scaled up by 1 / (1 - exp(-T / tau2)) for a pulse of T seconds; with tau2 several times T that factor is about
five, and what it multiplies was never seen in the data. The OCV table is a low-rate discharge curve with one
constant correction, which the rested voltages of the pulse record contradict at low SOC.

| RC rule | what it is |
|---|---|
| `s5` | the rule of the first round: two exponentials over the rest (up to 3600 s), tau2 above three times tau1, the full correction for the length of the pulse |
| `tau_pulse` | the same fit with tau2 bounded by the length of the pulse before the rest: a pulse of T seconds cannot identify a time constant longer than T |
| `sat_cap` | the fit of `s5`; the correction for the length of the pulse capped at 1 / (1 - exp(-1)) = 1.582 for each pair: no pair is scaled up more than a pulse of one time constant would need |
| `one_pair` | one RC pair only, by the rule of stage S3 of the cell study (the first 600 s of the rest) |

| OCV rule | what it is |
|---|---|
| `pseudo` | the rule of the first round: the low-rate discharge curve plus one constant, the mean of R0 + R1 + R2 times the current |
| `rest` | the low-rate discharge curve shifted so that it goes through the rested voltages: at the end of the rest after every pulse (the mean of its last 60 s), and at full charge when the pulse record starts with a rest; the shift is linear in SOC between these anchors and held beyond them |

Eight combinations. (`s5`, `pseudo`) is the model of the first round and has to reproduce its numbers. R0, the
capacity, the SOC grid and everything else stay.

### 12.3 The data the choice is made on

- The platform's own cell data, which built the shipped S5 (`identification_m50t.md`): each combination is built
  from the same fitting records as S5 (cell D: C/10 discharge, GITT pulses of 288 s at 0.5C with their rests) and
  validated on the hold-outs of the cell study, as the study validates. H2 is a constant discharge at 0.5C that no
  fit uses: the hold-out closest to the load of the module check. H1 is the primary hold-out of the study.
- The single-cell records of the seven cells of this check: the reports (a), (b) and (c) of section 10.1 for each
  combination.

### 12.4 The selection rule

Among the eight combinations: the lowest RMSE on H2 in SOC 0.1 to 0.9, counting only combinations that keep H1 within
20 mV RMSE and 50 mV at most. If two are within 0.5 mV of each other on H2, the one that changes fewer rules against
(`s5`, `pseudo`); if still tied, the lower RMSE on H1. Every number of every combination is reported, and it is said
plainly where the selected one is worse than the first round on another hold-out or on report (c).

### 12.5 The runs of the second round

- The eight runs of section 10.2 again, with cell models made by the selected rules. For the two runs of the
  platform's pack: the cell file that the selected rules give from the platform's own fitting data, in place of the
  shipped S5, with the deviations of section 7 recomputed against it. The shipped stage itself is not changed by
  this round; replacing it is a separate decision with the gates of a plant change.
- Declared now and reported next to the counted run of the secondary record: 6 mOhm between neighbours with 6 mOhm
  between the terminals and the first position (`--terminal-mohm`, added to the tool for this), the reading of
  section 10.3. In the first round this reading was found after the result; here it is declared before the run.
- Reported as "before" and "after": every quantity of section 10.2.

### 12.6 Records never simulated

The M50T records at 25 degC that have not been simulated all hold the aged cell Y1 at position 4, and the lead left
aged cells out on 2026-11-29. Asked on 2026-11-30 whether to use them here as records the rules have never seen,
with Y1 identified from its own single-cell records like every other cell (no ageing is modelled), the lead agreed
on the same day, before any of them was simulated and before a candidate was evaluated. What is run on them was
fixed in the first version of this section, before the lead's answer:

- `M1_NMC_Aged_R0_T25` (P4, P6, P2, Y1; no resistance between the cells): counted, with the input rule of section
  5.2 and the criteria of section 8, once with the rules of the first round and once with the selected rules.
- `M2_NMC_Unaged_R1_T25` (P20, P11, P17, Y1; 1 mOhm): reported, with 2 mOhm between neighbours and 2 mOhm at the
  terminals (the reading of section 10.3 carried over to 1 mOhm resistors), and with 1 mOhm between neighbours and
  none at the terminals next to it.

### 12.7 Replacing the shipped cell model

Section 12.5 left the shipped stage alone. Asked on 2026-11-30 whether to replace it if the evaluation comes out
well, the lead said: if it does, go on. A changed cell model cannot make a verdict wrong (the verdicts are judged on
what the firmware saw); it changes the voltages a scenario runs through, and with them the recorded closed-loop
baselines, the generated scenarios and the validity map. What "well" means, fixed here before any result of this
round:

1. The platform's own rule decides. The selected rules become a new stage of the cell study next to S0 to S6, and
   Rule 3 of the study (2026-11-02: the stage whose validated map has the largest coverage is shipped; a tie goes to
   the lower stage number) is applied unchanged. The shipped stage is replaced only if Rule 3 selects the new stage.
2. The module check agrees. On the primary record the voltage RMSE of the second round is below that of the first
   round, and on the counted record that was never simulated the selected rules give a lower voltage RMSE than the
   rules of the first round.

If one of the two does not hold, the shipped stage stays as it is and the lead is asked again with the numbers.
Replacing it goes through the gates of a plant change: the plant files are written by the cell study only, the
generated scenarios are made again, the 24 closed-loop baselines are run again and their differences are shown to
the lead before a new baseline is frozen.

(Added on 2026-11-30: that was the plan when this section was written. What was done instead: the generated
scenarios were made again on S7 (9 scenarios, not yet run in the closed loop), and the closed-loop baseline of
2026-11-10 was kept with the stage it was recorded on, S5; its suite 1 runs the byte copies in
`tests/fixtures/generated_b_s5`. A baseline on S7 is a later step; the baseline changes only when the lead approves a
new one, `tests/fixtures/closed_loop_baseline/README.md`.)

### 12.8 The rules that were chosen (cell-level data only; written before a module record was simulated again)

The eight combinations were built and scored by `bms_engine.ident.run_rule_candidates` (the platform's own cell data,
into `runs/rule_candidates/`) and by `bms_engine.ident.run_piombo_cells` with `RcRule` and `OcvRule` (the cells of
this check, into `runs/module_1s4p/cells_<rc>_<ocv>/`). (`s5`, `pseudo`) reproduces the shipped S5: the same tables,
H1 19.18 / 47.11 mV and H2 19.62 / 41.85 mV as in the cell study, and its map of one bin. With the defaults the seven
cell files of the first round keep their bytes.

RMSE / largest error in mV, SOC 0.1 to 0.9. "Within" counts the 14 counted hold-outs of the cell study at 25 degC
that are within 20 mV and 50 mV. The last column is the mean RMSE over the seven cells of this check of the reports
(a), (b) and (c) of section 10.1.

| RC rule | OCV rule | H1 (primary) | H2 (0.5C discharge) | may be selected | within, of 14 | mean RMSE of the 14 | validated SOC bins (coverage) | (a) / (b) / (c) |
|---|---|---|---|---|---|---|---|---|
| `s5` | `pseudo` (first round) | 19.18 / 47.11 | 19.62 / 41.85 | yes | 4 | 23.89 | 0.3-0.4 (0.2007) | 12.41 / 23.66 / 16.79 |
| `s5` | `rest` | 16.76 / 58.76 | 19.54 / 50.52 | no: H1 above 50 mV | 3 | 24.16 | none | 8.83 / 18.61 / 21.56 |
| `tau_pulse` | `pseudo` | 10.66 / 19.46 | 13.48 / 26.61 | yes | 5 | 20.03 | 0.3-0.4 (0.2007) | 11.63 / 24.20 / 14.87 |
| **`tau_pulse`** | **`rest`** | **9.13 / 23.19** | **10.00 / 19.70** | **yes: selected** | 5 | 21.72 | 0.3-0.4 and 0.4-0.5 (0.4013) | 8.77 / 19.32 / 21.10 |
| `sat_cap` | `pseudo` | 13.34 / 26.50 | 12.91 / 23.41 | yes | 5 | 21.45 | 0.3-0.4 (0.2007) | 12.15 / 23.94 / 18.07 |
| `sat_cap` | `rest` | 14.50 / 39.27 | 12.59 / 23.96 | yes | 5 | 24.25 | 0.3-0.4 (0.2007) | 9.03 / 18.58 / 25.39 |
| `one_pair` | `pseudo` | 14.37 / 30.71 | 20.35 / 32.90 | yes | 4 | 25.06 | none | 13.20 / 23.84 / 27.12 |
| `one_pair` | `rest` | 21.33 / 47.04 | 28.01 / 42.59 | no: H1 above 20 mV | 3 | 30.95 | none | 11.41 / 17.95 / 36.35 |

**The selection rule of 12.4 takes (`tau_pulse`, `rest`)**: the lowest RMSE on H2, 10.00 mV; the next candidate is
2.59 mV away, so no tie had to be broken.

Where the selected rules are worse than the rules of the first round, said plainly:

- The charge hold-outs H4 (RMSE 20.61 to 32.38 mV) and H10 (16.17 to 27.01 mV). The anchors of the OCV are rested
  voltages after discharge pulses and the model has no hysteresis; H4 and H10 are worse with every one of the seven
  changed combinations.
- The Oxford profiles H14, H15 and H16 by RMSE (1.2 to 2.1 mV more), and the largest error of H11 to H17 (11.8 to
  32.4 mV more; H13 107.10 to 139.50 mV).
- Report (c) of every cell of this check: the models sit 16 to 20 mV above the measurement under the 1C pulses (9 to
  13 mV in the first round), mean RMSE 16.79 to 21.10 mV. That is 3 to 4 mOhm of drop the model does not show at
  4.85 A. It is the OCV rule `rest` that does this, with every RC rule.

Where they are better: H1, H2, H5, H6 and H7 (about half the error), the RMSE of H11, H12, H13 and H17, and the
reports (a) and (b) of every cell.

Beside the rule: (`tau_pulse`, `pseudo`) has the lowest mean RMSE over the 14 hold-outs and the best report (c). The
selection rule looks at H2 and H1 and was fixed before any of these numbers, so (`tau_pulse`, `rest`) stands.

What the selected rules give:

- The slow RC pair. In 22 of the 24 pulses of the platform's cell data, and in 7 or 8 of the 9 pulses of every cell
  of this check, the bound acts: tau2 is the length of the pulse (288 s, 360 s). At SOC 0.7 the cells of this check
  have R2 = 20 mOhm with 360 s, in place of 47 to 59 mOhm with 1500 to 1800 s; over all SOC, R2 is 3.8 to 21.5 mOhm
  (first round 3.1 to 58.8). The rest after a pulse is fitted less closely (residual up to 6.9 mV; first round up to
  2.0 mV): what relaxes more slowly than the pulse lasted is no longer taken for an RC pair.
- The OCV table of the cells of this check. The shift at the anchors is +12 to +23 mV between SOC 0.19 and 0.90,
  +55 to +65 mV at the lowest anchor (SOC about 0.1) and +12 to +13 mV at SOC 1, where the first round had one
  constant of +14 to +15 mV. Below the lowest anchor the shift is held: the breakpoints from SOC 0 to 0.075 are
  anchored by no rested voltage.
- Rule 3 of the cell study, with the selected rules as one more stage: a validated coverage of 0.4013 (the bins 0.3
  to 0.4 and 0.4 to 0.5) against 0.2007 for S5, so Rule 3 would ship it. This is the first condition of 12.7; the
  cell study itself confirms it when the stage is added.

Cell models for the records of 12.6 were made from single-cell records by both rule sets: P20, P11, P6, P2 and the
aged cell Y1 (capacity 4.658 Ah, R0 28.7 to 37.1 mOhm; its pulse record has the same current steps under other step
numbers).

### 12.9 The module records, second round (run on 2026-11-30)

Run after the commit that holds the selected rules and their cell-level results, with the group model, the metrics,
the input rule and the criteria of the first round (`run_check.py` gained only `--terminal-mohm`, 12.5). The fifteen
runs were fixed in 12.5 and 12.6 and were started together.

**The records of the first round, before and after.** These two records were known when the rules were changed
(12.1): the numbers show what the changed rules do on them, not what a blind check would show.

| run | first round: V, RMSE / largest [mV] | second round: V, RMSE / largest / mean [mV] | V | second round: I, worst cell RMSE / largest [%] | I | second round: B, positions 1 to 4 | B |
|---|---|---|---|---|---|---|---|
| **primary, counted** (four cell models, k = 0.9879) | 36.8 / 103.2 | **17.0 / 47.8** / -8.4 | **within** | 1.92 / 7.43 | within | 1.20 / 2.20 / 1.66 / 0.77 | outside |
| primary with k = 1 | 45.7 / 135.6 | 25.3 / 80.2 / -16.9 | outside | 1.93 / 7.61 | within | 1.23 / 2.34 / 1.68 / 0.82 | outside |
| the platform's pack with the deviations of the four cells (first round: shipped S5; second round: the cell file of the selected rules from the platform's own fitting data) | 45.3 / 133.6 | 17.2 / 50.6 / -10.8 | outside (the largest error by 0.6 mV) | 1.33 / 4.34 | within | 0.93 / 1.64 / 1.15 / 0.45 | outside |
| the platform's pack, four equal cells | 43.5 / 127.1 | 15.5 / 42.9 / -8.9 | within | 1.88 / 7.22 | within | 1 / 1 / 1 / 1 (the model is the equal split) | outside by the tool (ratio 1 by construction; B carries no information here) |
| **secondary, counted** (3 mOhm between neighbours, none at the terminals) | 113.9 / 141.9 | **133.9 / 154.2** / +133.6 | **outside** | 9.04 / 18.41 | outside | 0.62 / 0.93 / 0.63 / 0.69 | within |
| secondary with k = 1 | 100.4 / 131.8 | 119.9 / 141.7 / +119.4 | outside | 8.56 / 18.16 | outside | 0.61 / 1.03 / 0.62 / 0.70 | outside |
| secondary with 6 mOhm between neighbours | 71.1 / 100.6 | 90.8 / 113.3 / +90.2 | outside | 4.98 / 14.23 | outside | 0.34 / 0.93 / 0.41 / 0.43 | within |
| secondary with no resistance between the cells | 156.3 / 187.0 | 176.4 / 200.1 / +176.0 | outside | 15.20 / 36.20 | outside | 1.04 / 1.10 / 0.99 / 1.09 | outside |
| secondary with 6 mOhm between neighbours and 6 mOhm at the terminals (declared in 12.5) | 33.6 / 81.3, computed after the result (10.3) | 11.4 / 29.2 / -4.7 | within | 4.98 / 14.23 | outside (the largest error) | 0.34 / 0.93 / 0.41 / 0.43 | within |

**The records that were never simulated before.** Here the rules of the first round and the selected rules were
both run for the first time, so neither was shaped by these records.

| run | rules of the first round: V, RMSE / largest / mean [mV] | V | I, worst cell RMSE / largest [%] | B | selected rules: V, RMSE / largest / mean [mV] | V | I, worst cell RMSE / largest [%] | B, positions 1 to 4 |
|---|---|---|---|---|---|---|---|---|
| **`M1_NMC_Aged_R0_T25`, counted** (P4, P6, P2 and the aged cell Y1; no resistance between the cells; k = 0.9880, 12.30 A) | 36.6 / 90.1 / -27.5 | outside | 3.58 / 9.85: within | 0.77 / 1.29 / 1.92 / 0.91: outside | **13.2 / 31.1** / -4.7 | **within** | 2.19 / 8.19: within | 0.69 / 0.60 / 1.57 / 0.56: outside |
| `M2_NMC_Unaged_R1_T25` (P20, P11, P17, Y1; k = 0.9992, 14.48 A) with 2 mOhm between neighbours and 2 mOhm at the terminals | 45.0 / 128.8 / -35.1 | outside | 5.14 / 13.96: outside | 0.91 / 1.70 / 1.29 / 0.93: outside | 22.5 / 71.8 / -13.9 | outside | 3.44 / 9.61: within | 0.61 / 0.95 / 0.89 / 0.42: within |
| the same record with 1 mOhm between neighbours and none at the terminals | 28.5 / 85.4 / +6.4 | outside | 4.17 / 11.01: within | 0.69 / 1.45 / 1.07 / 0.75: outside | 32.5 / 50.7 / +27.6 | outside | 3.18 / 8.86: within | 0.56 / 0.72 / 0.77 / 0.43: within |

Mean voltage error by SOC bin, model minus measurement, in mV:

| SOC bin | 0.9-1.0 | 0.8-0.9 | 0.7-0.8 | 0.6-0.7 | 0.5-0.6 | 0.4-0.5 | 0.3-0.4 | 0.2-0.3 | 0.1-0.2 | 0-0.1 |
|---|---|---|---|---|---|---|---|---|---|---|
| primary, first round | +1 | -4 | -26 | -55 | -36 | -5 | -1 | -28 | -63 | -133 |
| primary, second round | +1 | +0 | -7 | -13 | -6 | +10 | +6 | -26 | -31 | -71 |
| never simulated, counted: rules of the first round | +1 | -5 | -29 | -59 | -41 | -6 | +0 | -25 | -56 | -111 |
| never simulated, counted: selected rules | +2 | +0 | -6 | -11 | -4 | +13 | +10 | -20 | -19 | -37 |
| never simulated, 1 mOhm (2 + 2): selected rules | +6 | +4 | -10 | -19 | -13 | +4 | -0 | -31 | -45 | -113 |
| secondary with 6 + 6 mOhm: selected rules | +6 | -1 | -9 | -11 | -1 | +12 | +5 | -12 | -20 | -41 |

**What the second round says.**

- On the record that was never simulated and has no resistance between the cells (one of its four cells is the aged
  Y1), the rules of the first round are outside (36.6 mV, the error of the first round almost bin for bin) and the
  selected rules are within: RMSE 13.2 mV and a largest error of 31.1 mV in the core window. Every branch current is
  within criterion I. This record holds a cell that differs from the others (the aged cell, about 4 % less current
  than a quarter), and the model is closer to the measured currents than the equal split in three cells of four; in
  the fourth both are within 1 % of a branch current.
- On the primary record the selected rules bring the voltage within the criteria (17.0 mV, 47.8 mV), where the first
  round had 36.8 mV and 103.2 mV. The branch currents stay within criterion I, and B stays outside as before: the four
  cells of this record are too alike for their currents to differ by more than the accuracy of the sensors.
- The platform's pack built from the cell file of the selected rules is at 17.2 mV RMSE, with a largest error of
  50.6 mV, 0.6 mV above the limit; with four equal cells it is within (15.5 mV, 42.9 mV). The shipped S5 was at
  45.3 mV and 133.6 mV. The cell file comes from another cell in another laboratory than the cells of the module.
- The secondary record under the counted assumption is outside in voltage and in its branch currents as before; by
  criterion B it is now within (every cell closer than the equal split). Under the assumption that 12.5 declared
  before the run (3 mOhm on both bars in every segment, the one at the terminals included) its voltage is within
  (11.4 mV, 29.2 mV), its branch currents are at the limit by RMSE (4.98 %) and outside by the largest error
  (14.2 %), and every cell is closer to the measurement than the equal split. Where the resistors sit is still not
  known from the article.
- The record with 1 mOhm that was never simulated is outside in voltage with the selected rules as well (22.5 mV,
  71.8 mV). It ran at a higher current than the two records without resistors (14.5 A, 0.75C, against 12.7 and
  12.3 A), and the error is in SOC 0.1 to 0.3 (-31 and -45 mV); above SOC 0.3 every bin is within 20 mV RMSE. Its
  branch currents are within criterion I, and every cell is closer to the measurement than the equal split. With
  1 mOhm between neighbours and none at the terminals the selected rules are 28 mV too high on average, from the top
  of the discharge on (+46 mV in the first SOC bin), which is what a resistance at the terminals that the model lacks
  looks like; with 2 + 2 mOhm the first two bins are at +6.4 and +3.7 mV.

**What stays weak after the second round.**

- SOC 0.1 to 0.3: in the four runs of the selected rules in the table above (the two records without resistors, and
  the two with resistors taken with a resistance at the terminals, 12.5 and 12.6) the virtual module is 12 to 45 mV
  too low there, and 37 to 113 mV too low below SOC 0.1. The OCV tables have no rested voltage below their lowest
  anchor (SOC 0.087 to 0.107; 0.059 for the aged cell Y1) to hold on to (12.8).
- The input current. With the branch currents as measured (k = 1) the primary record is outside in the second round
  too (25.3 mV, 80.2 mV): a current that is 1.2 % too high empties the virtual module too early. The check rests on
  the charge balance of section 5.2.
- Charging. Every record judged here is a discharge. On the charge hold-outs of the cell study the selected rules
  are worse than the rules of the first round (12.8).
- One temperature, one kind of load, four modules of one cell type from one laboratory.

**The two conditions of 12.7.** The second one holds: on the primary record the voltage RMSE fell from 36.8 mV to
17.0 mV, and on the counted record that was never simulated the selected rules give 13.2 mV where the rules of the
first round give 36.6 mV. The first one holds as well: the cell study ships the new stage (12.10).

### 12.10 The cell study with the selected rules as a stage: the shipped stage is S7

The selected rules are stage S7 of the cell study (`identification_study`; one definition of the rules,
`bms_engine.ident.rule_params`, which the candidates of 12.8 use as well). S7 has the capacity, the SOC grid and the
R0 table of S5, two RC pairs and no hysteresis; its tables are those of the selected candidate of 12.8, value for
value.

Rule 3 of the study, applied unchanged, ships S7:

| stage | validated SOC bins | coverage | counted hold-outs within 20 / 50 mV, of 14 | H1 [mV] | H2 [mV] |
|---|---|---|---|---|---|
| S5 (shipped until now) | 0.3-0.4 | 0.2007 | 4 | 19.18 / 47.11 | 19.62 / 41.85 |
| S7 | 0.3-0.4 and 0.4-0.5 | 0.4013 | 5 | 9.13 / 23.19 | 10.00 / 19.70 |

Both conditions of 12.7 hold, so the shipped stage is S7: `engine/plant/m50t_s7.json` is new and
`engine/plant/shipped_stage.json` names it. The seven other plant files keep their bytes, so every recorded run and
every baseline that names S5 is reproduced as before.

Said plainly:

- The decision depends on rule 4 of the cell study (which Oxford cell is counted as an M50T), as it did before. As
  decided (cell 0036 counted) S7 ships. With no Oxford cell counted, S6 (the hysteresis stage on top of S5) would
  ship, with a coverage of 0.5405 against 0.3603 for S7. With all three counted S7 ships with one bin, where before
  no stage had a validated bin.
- S7 is worse than S5 on the charge hold-outs H4 and H10 (12.8). They fail in six of the seven bins above SOC 0.1
  that S7 does not validate, and in four of them nothing else fails (`identification_m50t.md` section 7.7). A
  hysteresis stage on top of S7 was not built in this round.
- The files of S1 to S6 still carry `identified_from.shipped_stage` "S5": it is the Rule-3 decision among S1 to S6,
  kept so that their bytes do not change. What the platform reads is `shipped_stage.json`.
- The Simscape pack reproduces S7 within 0.0004 mV (`engine/tests/test_plant_rc_consistency.m`, which reads the
  shipped stage).

The platform's pack as it is now shipped, on the primary record: with the shipped `m50t_s7.json` in place of the
candidate file the two runs of 12.9 give the same numbers to the last digit: 17.2 mV / 50.6 mV with the deviations
of the four cells (the largest error 0.6 mV above the limit) and 15.5 mV / 42.9 mV with four equal cells, where the
shipped S5 gave 45.3 mV / 133.6 mV and 43.5 mV / 127.1 mV.
