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
written before any module record was simulated, the rest is empty until the check has been run. A change of method after the first
result is written into section 10 as BEFORE and AFTER, is applied to every record, and leaves the first result in
place.

## 한국어 요약

- **무엇**: 플랫폼의 가상 팩(병렬 그룹)을 실제로 측정한 병렬 모듈과 처음으로 비교하는 검사입니다. 결과를 보기 전에
  어느 기록을, 무엇을, 어떤 기준으로 볼지 이 문서에 먼저 적었습니다(2026-11-29).
- **데이터**: Piombo 등(2024)의 공개 데이터. LG M50T 셀 4개를 병렬로 묶은 모듈을 방전한 기록과, 그 셀 하나하나의
  단일 셀 기록입니다.
- **쓰는 기록**: 25 °C, 셀 사이 연결 저항 0 mΩ, 노화 없는 M50T 모듈 한 개가 주 비교입니다(셀 P7, P17, P19, P13).
  25 °C·3 mΩ 한 개는 보조 결과입니다. 10 °C·40 °C(모델이 온도를 반영하지 않음), 노화 셀이 든 기록(리드 결정),
  다른 셀이 섞인 기록은 쓰지 않습니다.
- **절차**: 모듈에 든 셀 네 개를 각자의 단일 셀 기록만으로 식별하고(출하한 셀 모델 S5와 같은 규칙), 그 네 모델을
  플랫폼의 팩과 같은 식으로 병렬로 묶어, 측정된 셀별 전류의 합을 넣습니다. 모듈 기록은 비교에만 쓰고 맞추는 데
  쓰지 않습니다.
- **보는 것과 기준**
  - 모듈 전압: SOC 0.1~0.9 구간에서 RMSE 20 mV 이하, 최대 오차 50 mV 이하(셀 모델의 기준과 같음).
  - 셀별 전류: 셀마다 RMSE가 평균 가지 전류의 5 % 이하, 최대 오차 12.5 % 이하. 전류를 똑같이 나눈다고 본 경우보다
    나은지도 함께 적습니다.
- **미리 알고 있는 측정의 한계**: 방전 구간에서 시험기가 기록한 모듈 전류(14.55 A)와 홀 센서로 잰 셀별 전류의
  합(12.87 A)이 약 11 % 어긋납니다. 처음에는 시험기 값을 기준으로 삼았는데, 전하 수지를 따져 보니 틀린 쪽은 시험기
  기록이었습니다: 시험기 값으로는 방전으로 21.97 Ah가 나갔는데 뒤이은 충전은 19.20 Ah이고, 셀 네 개의 용량 합은
  19.40 Ah입니다. 그래서 모듈 시뮬레이션 전에 규칙을 바로잡았습니다. 입력 전류는 셀별 전류의 합이고, 방전 전하가
  뒤이은 충전 전하와 같아지도록 계수 하나(주 기록 0.988)를 곱합니다. 실제 방전은 0.75C가 아니라 약 0.66C였습니다.
- **결과가 뜻하는 범위**: 모듈 하나, 셀 네 개, 방전 한 번에 대한 것입니다. 기준 안이면 "병렬 모듈 수준까지 실측과
  비교했다"고 말할 수 있고, 팩 전체(직렬 연결부, 셀 사이 온도 차)나 다른 온도·노화에 대해서는 말할 수 없습니다.
- 기준을 넘든 못 넘든 결과는 그대로 10절에 적습니다.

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
| M1, 3 mOhm, 25 degC (secondary) | 17.09 | 18.90 | 18.58 | 0.920 | 1.018 |
| M1, 3 mOhm, 40 degC | 21.88 | 19.29 | 19.02 | 1.150 | 1.014 |
| M2, 1 mOhm, 10 degC | 18.37 | 18.38 | 18.40 | 0.999 | 0.999 |
| M2, 1 mOhm, 25 degC | 19.15 | 19.08 | 19.06 | 1.004 | 1.001 |
| M2, 1 mOhm, 40 degC | 17.27 | 19.55 | 19.54 | 0.884 | 1.001 |

By the tester's current the primary module would have given 21.97 Ah and taken 19.20 Ah back; its four cells hold
19.40 Ah at C/20. By the branch currents the discharge and the charge after it agree within 1.8 % in every record.
In the charge steps the two measurements agree within 2.6 % in every record (the sum of the branch currents of the
M1 modules reads 0.9 to 2.6 % more than the tester). So in the discharge of seven of the nine records the current
the tester logs is not the current through the cells, by 8 to 15 % in one direction or the other, and the sum of
the branch currents is, within 1 to 2 %. The data set does not say why. The primary module was discharged with
about 12.7 A (0.66C), not 14.55 A; the secondary one with about 15.8 A (0.82C).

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
  too low at rest near SOC 0.1 (section 10.1).
- The shipped S5 is validated under the strict rule in one SOC bin. This check does not widen that: its primary
  outcome is about models identified per cell, and section 7 says how the shipped model does on the same record.

## 10. Results

### 10.1 The cell models on their own records (written before any module record was simulated)

Seven models, one per cell of the two records, by the rules of section 4 (`bms_engine.ident.run_piombo_cells`, which
writes one cell file per cell and `summary.json` into `runs/module_1s4p/cells/`). All numbers come from the replay of
the nine-step record of the cell itself, started at SOC 1. Errors are model minus measurement.

| cell | capacity [Ah] | R0 [mOhm] | (a) whole replay, SOC 0.1 to 0.9: RMSE / largest [mV] | (b) multi-sine currents: RMSE / largest [mV] | (b) charge pulses: RMSE / largest [mV] | (c) under the 1C pulses, SOC 0.1 to 0.9: RMSE / largest / mean [mV] |
|---|---|---|---|---|---|---|
| P7 | 4.849 | 26.5 to 30.5 | 9.8 / 102.4 | 22.2 / 102.4 | 17.6 / 49.7 | 15.9 / 35.3 / +9.5 |
| P17 | 4.844 | 27.4 to 31.2 | 10.4 / 111.8 | 24.6 / 111.8 | 18.5 / 52.4 | 16.1 / 35.7 / +9.4 |
| P19 | 4.904 | 25.6 to 28.4 | 16.3 / 82.0 | 18.1 / 82.0 | 17.8 / 49.9 | 18.6 / 40.6 / +12.5 |
| P13 | 4.798 | 25.6 to 30.2 | 9.2 / 83.9 | 19.7 / 83.9 | 19.9 / 57.6 | 15.5 / 29.6 / +9.0 |
| P4 | 4.835 | 26.9 to 31.1 | 13.8 / 168.7 | 37.4 / 168.7 | 19.1 / 54.5 | 16.4 / 34.2 / +9.6 |
| P10 | 4.832 | 26.9 to 31.2 | 10.4 / 110.5 | 24.9 / 110.5 | 19.4 / 55.4 | 16.2 / 34.0 / +9.4 |
| P16 | 4.902 | 25.9 to 29.1 | 17.0 / 105.6 | 22.7 / 105.6 | 17.9 / 50.2 | 18.9 / 40.3 / +12.6 |

(a) contains the fitting data. (b) are the samples no fit uses. (c) are the samples under the current of the nine
1C pulses: no fit uses their voltage, but the RC values come from the rest after the same pulse, so they are neither
fitting data nor a hold-out. (c) was added to the report after (a) and (b) had been seen, because a constant
discharge current is the load of the module check; it changed nothing of the models (the seven cell files have the
same bytes before and after).

What these numbers say:

- Under a constant discharge current the models show too little voltage drop: 9 to 13 mV above the measurement on
  average, RMSE 15.5 to 18.9 mV, largest error 30 to 41 mV. That is inside the numbers of the cell study (20 and
  50 mV), on pulses of 6 minutes. The discharge of the module lasts about 75 minutes.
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

### 10.2 The module records

Empty until the check has been run.
