# The virtual module against a measured module: the check, written down before it is run

Criteria fixed on 2026-11-29, before any measured module record was simulated. Decided with the lead on the same day:
the check follows the procedure planned in [`plant_model_accuracy.md`](plant_model_accuracy.md) section 4.4, aged
cells are left out, and the record with 3 mOhm between the cells is a secondary result. The numbers of section 8 are
shown to the lead before the first simulation of a module record; a change made before that first simulation is a
change of the plan and is committed as such, a change after it is a change of method (below).

This file has two parts. Sections 1 to 9 are the check as it was fixed, and they do not change once the first result
exists. Section 10 holds the results and is empty until the check has been run. A change of method after the first
result is written into section 10 as BEFORE and AFTER, is applied to every record, and leaves the first result in
place.

## 한국어 요약

- **무엇**: 플랫폼의 가상 팩(병렬 그룹)을 실제로 측정한 병렬 모듈과 처음으로 비교하는 검사입니다. 결과를 보기 전에
  어느 기록을, 무엇을, 어떤 기준으로 볼지 이 문서에 먼저 적었습니다(2026-11-29).
- **데이터**: Piombo 등(2024)의 공개 데이터. LG M50T 셀 4개를 병렬로 묶은 모듈을 0.75C로 방전한 기록과, 그 셀
  하나하나의 단일 셀 기록입니다.
- **쓰는 기록**: 25 °C, 셀 사이 연결 저항 0 mΩ, 노화 없는 M50T 모듈 한 개가 주 비교입니다(셀 P7, P17, P19, P13).
  25 °C·3 mΩ 한 개는 보조 결과입니다. 10 °C·40 °C(모델이 온도를 반영하지 않음), 노화 셀이 든 기록(리드 결정),
  다른 셀이 섞인 기록은 쓰지 않습니다.
- **절차**: 모듈에 든 셀 네 개를 각자의 단일 셀 기록만으로 식별하고(출하한 셀 모델 S5와 같은 규칙), 그 네 모델을
  플랫폼의 팩과 같은 식으로 병렬로 묶어, 측정된 모듈 전류를 넣습니다. 모듈 기록은 비교에만 쓰고 맞추는 데 쓰지
  않습니다.
- **보는 것과 기준**
  - 모듈 전압: SOC 0.1~0.9 구간에서 RMSE 20 mV 이하, 최대 오차 50 mV 이하(셀 모델의 기준과 같음).
  - 셀별 전류: 셀마다 RMSE가 평균 가지 전류의 5 % 이하, 최대 오차 12.5 % 이하. 전류를 똑같이 나눈다고 본 경우보다
    나은지도 함께 적습니다.
- **미리 알고 있는 측정의 한계**: 홀 센서로 잰 셀별 전류의 합이 방전 구간에서 모듈 전류와 1.5~1.7 A(약 11 %)
  어긋납니다(충전·휴지 구간은 0.1 A 안팎). 그래서 셀별 전류는 합이 모듈 전류와 같아지도록 맞춘 값으로 비교하고,
  맞추는 방법 두 가지의 결론이 다르면 "판단할 수 없음"으로 적습니다.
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
  module current is below 200 mA, a rest, a discharge at 0.75C (-14.55 A) to 2.5 V, a rest, and a charge. Logged
  every second: the module voltage, the module current the tester supplied, the four branch currents (Hall sensors),
  four cell surface temperatures and the ambient temperature. Current is positive for charge.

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
5. The values on the SOC grid as in the study: linear inside the identified range, held beyond it.
6. No hysteresis and no temperature dependence, as S5.
7. Nothing is tuned on any module record. A choice these rules leave open is made by one general rule for every cell
   and is reported.

Reported for every cell before a module is simulated (single-cell data only): the replay of its nine-step record
(RMSE and largest error for SOC 0.1 to 0.9), and the same over the samples no fit uses (the multi-sine currents and
the charge pulses).

## 5. The simulation and the quantities

### 5.1 The virtual group

- Four cells in parallel with the cell equations and the state update of the platform's plant
  (`bms_core/pyengine/pack.py`): one terminal voltage, the cell currents sum to the module current. Because the
  platform's `Pack` takes one cell table with per-cell scale factors and this check needs a table per cell, the group
  is computed by `tools/module_check/group_model.py`, which a test holds equal to `Pack` wherever `Pack` can express
  the same group.
- Input: the measured module current, held from each sample to the next (1 s).
- Start: the last sample of the rest before the discharge (step 4, 30 min after the end of the charge). The SOC of
  every cell is the one at which its OCV table has the module voltage of that sample; the RC states are zero. That one
  voltage value is the only measured voltage the simulation takes.
- Judged: the discharge at 0.75C to 2.5 V (step 5). Reported without a verdict: the rest after it (step 6).
- The charging steps get no verdict. The cell models are identified from discharges only, and a cell with a
  silicon-graphite electrode has an OCV hysteresis that these records do not show (the shipped S5 does not hold its
  criteria on its full-charge hold-out either). The charge after the discharge is simulated from the last sample of
  the rest before it and reported as outside the identification data.

### 5.2 The measured branch currents, and how they are compared

The sum of the four measured branch currents does not equal the module current during the discharge:

| record | step | module current | sum of the branch currents | difference |
|---|---|---|---|---|
| `M1_NMC_Unaged_R0_T25` | charge (2) | +6.467 A | +6.570 A | +0.102 A (1.6 %) |
| | discharge (5) | -14.554 A | -12.871 A | +1.683 A (11.6 %) |
| | rest (4, 6) | 0 A | +0.014 A | +0.014 A |
| `M1_NMC_Unaged_R3_T25` | charge (2) | +6.467 A | +6.542 A | +0.075 A (1.2 %) |
| | discharge (5) | -14.561 A | -16.109 A | -1.548 A (10.6 %) |
| | rest (4, 6) | 0 A | -0.03 A | -0.03 A |

The article gives no accuracy of the sensors and does not mention this. The module current is the tester's own
measurement and is taken as the reference. The branch currents are therefore compared after being reconciled with
it, in two ways:

- multiplicative (counted): every branch current times the module current over the sum of the four, sample by
  sample. It keeps the measured shares. Defined where the module current is at least 1 A in size and the sum at least
  half of it.
- additive (reported): a quarter of the difference taken off every branch current.

When the two reconciliations lead to different outcomes of a criterion on the branch currents, the outcome is "not
assessable": the measurement does not decide it.

### 5.3 Quantities

- Module voltage: the error of the simulated terminal voltage, over the discharge. RMSE and largest error in the core
  window (samples where the mean simulated SOC of the four cells is in 0.1 to 0.9, the window of the cell study);
  the same per SOC bin of 0.1 with at least 60 s of samples; the parts outside the core window separately.
- Branch currents: per cell, RMSE and largest error of the simulated current against the reconciled measurement in
  the same core window, in amperes and as a fraction of the mean branch current (the module current over four,
  3.64 A); the same over the whole discharge, reported.
- The same two against the equal split (every cell carries a quarter), as the baseline a model has to beat.
- Reported without a criterion: the simulated terminal voltage at the measured end of the discharge, the SOC of the
  four cells there, and the closure of the measured branch currents over the judged step.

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
| I | every branch current, reconciled, core window | RMSE at most 5 % of the mean branch current (0.182 A) and largest error at most 12.5 % (0.455 A) | several times the residual of the sensor calibration (0.03 to 0.05 A); the same ratio of largest error to RMSE as V |
| B | against the equal split | reported for every cell: the RMSE of the model is below that of the equal split, or not | with similar cells the equal split can be within I by itself, so I alone would not show that the sharing is reproduced |

An outcome "outside" is a result like any other and is reported as it is.

## 9. Known before the run

- One module, four cells, one discharge of about 90 minutes. The single-cell records were taken at 23 degC, the
  module at 25 degC (ambient 24.6 to 27.8 degC in the primary record), and the cells warm up during the discharge;
  the model knows no temperature.
- The branch currents are only as good as their reconciliation (section 5.2).
- A module called "0 mOhm" still has the resistance of its bars and contacts, which the article calls negligible and
  does not give.
- The shipped S5 is validated under the strict rule in one SOC bin. This check does not widen that: its primary
  outcome is about models identified per cell, and section 7 says how the shipped model does on the same record.

## 10. Results

Empty until the check has been run.
