# Performance validation: how well the platform does its job

State of 2026-11-12, measured on the team laptop on the tree of commit `00aeb63`.

Note of 2026-11-30: since that day the shipped cell model is stage S7, where this document says S5
([`identification_m50t.md`](identification_m50t.md) section 7). The numbers of the virtual pack
below are those of S5 as measured for the state of 2026-11-12, except the row and the paragraph on
the measured 1S4P module, which hold both rounds of the check of 2026-11-30.

The course sets no format and no numeric target for a performance validation, so the team reports its own
table (decision of 2026-11-11, [`project_focus.md`](project_focus.md) section 7). It has three axes: can the
verdicts be trusted, is the platform itself sound, and how close is the virtual pack to measurements. Every
row names its target, its result, its source and the command that reproduces it (section 7). A result that
misses its target is reported as it is.

## 한국어 요약

- 성능은 세 축으로 봅니다: **판정 신뢰도**(판정을 믿을 수 있는가), **플랫폼 품질**(도구 자체가 건전한가),
  **가상 팩 정확도**(실측과 얼마나 가까운가).
- 목표를 달성한 항목: 심은 결함 14개 중 14개 검출, 결함 있는 펌웨어는 예측한 시나리오에서만 FAIL(구형
  펌웨어 38건, 한 틱 빠른 결함본 23건), 정상 펌웨어는 174개 중 FAIL 0건, 폐루프 24건 재실행 로그가 바이트
  단위로 동일, 빌드·인터페이스 오류 펌웨어는 174건 모두 INCONCLUSIVE, 문장 커버리지 91 %, 가상 팩 전압
  오차 RMSE 19.18 mV / 최대 47.11 mV, Simscape 구현 오차 0.0015 mV.
- **목표에 미달한 항목 두 가지**를 그대로 적습니다.
  - 분기 커버리지 86 %(목표 90 %). 덮이지 않은 8개는 모두 잘못된 설정값, 잘못된 상태값, NULL 인자를
    막는 방어 코드입니다. 시나리오로는 닿지 않고 단위 시험이 필요합니다.
  - 요구사항 추적: 정의된 요구사항 15개 중 자기 이름으로 판정을 받은 것은 8개입니다. 25 °C 밖 온도 구간의
    전류 요구사항 3개는 시나리오가 없고, FET 논리 2개와 액추에이터 지연 1개는 검사는 되지만 트립
    요구사항 이름으로 기록되며, 과전압 결과 요구사항 1개는 가상 팩의 검증 구간 밖이라 늘 INCONCLUSIVE입니다.
- 한계: 변이 시험은 v1 예제 펌웨어 기준입니다(시연 펌웨어 v2 기준은 아직 없음). 가상 팩이 엄격 기준으로
  검증된 구간은 25 °C, SOC 0.3~0.4뿐입니다(2026-11-12 기준, 셀 모델 S5).
- 1S4P 모듈 실측 비교(2026-11-30, 기준을 먼저 고정, 5절, `module_blind_check.md`): 1차(S5 규칙)에서는 모듈
  전압이 기준 밖(36.8 / 103.2 mV), 셀별 전류는 기준 안이었습니다. 셀 식별 규칙 두 가지를 바꾼 2차에서는 같은
  기록이 17.0 / 47.8 mV(기준 안, 다만 이미 본 기록이라 블라인드 아님), 한 번도 시뮬레이션하지 않았던 기록이
  13.2 / 31.1 mV(기준 안; 옛 규칙으로는 36.6 / 90.1 mV)였습니다. 출하 S7로 만든 플랫폼 팩은 17.2 / 50.6 mV로,
  최대 오차가 기준을 0.6 mV 넘습니다.
- 2026-11-30부터 출하 셀 모델은 S7입니다(이 문서의 나머지 가상 팩 숫자는 2026-11-12 기준 S5의 값,
  `identification_m50t.md` 7절).
- 2026-11-12에 다시 돌려 기록과 같은 값을 확인한 항목은 표의 마지막 열에 적었습니다.

## 1. Targets

Where a row has a target, the target was fixed before the result was known:

| target | fixed in |
|---|---|
| mutation score 100 %; statement and decision coverage of the DUT source at least 90 % | the implementation plan of 2026-10-25, written before the first run |
| pack voltage error: RMSE at most 20 mV and maximum at most 50 mV | the same plan, before the identification data was used; kept unchanged through the model rounds ([`identification_m50t.md`](identification_m50t.md) section 3.1) |
| Simscape pack against the identified equations: at most 1 mV | the limit the test asserts (`engine/tests/test_ecm_simscape_equivalence.m`) |
| no FAIL on correct firmware; FAIL only on the predicted scenarios; no PASS and no FAIL for firmware that cannot be judged; same input, same log | properties the platform must have by design ("Key rules" of [`README.md`](../README.md)); the predictions for the defective copies are in `tests/fixtures/team_fw/README.md` |
| every requirement that can be judged has a verdict of its own | the plan of 2026-11-11 |

Speed has no target. The measured 1S4P module had none on 2026-11-12; the check of 2026-11-30 fixed its criteria
before its result ([`module_blind_check.md`](module_blind_check.md)): the voltage limits of the pack row, and for
every branch current an RMSE of at most 5 % and a largest error of at most 12.5 % of the mean branch current.

## 2. The table

| axis | measure | target | result | re-run on 2026-11-12 |
|---|---|---|---|---|
| verdict trust | seeded defects found (mutation score) | 100 % | **14 of 14** (v1 example DUT, illustrative set, 118 scenarios) | yes, same |
| | defective firmware found | FAIL on the predicted scenarios, and only there | old firmware without a temperature channel: **38 FAIL**, all in scenarios with OT or UT; team copy that trips COV one tick early: **23 FAIL**, all in scenarios with COV | yes, same |
| | no FAIL on correct firmware | 0 FAIL | host, 174 scenarios: **167 PASS, 7 INCONCLUSIVE (designed), 0 FAIL**; closed loop, 24 runs: 12 PASS, 12 INCONCLUSIVE, 0 FAIL | host: yes, same; closed loop: judged again from the stored logs, same |
| | requirement traceability | every requirement that can be judged | **8 of 15** defined requirements have a verdict of their own: **target missed** (section 3.4) | counted today |
| | structural coverage of the DUT source | statement and decision at least 90 % | statement **81/89 (91 %)**; decision **48/56 (86 %): target missed** (section 3.5); condition 67/98 (68 %) and MC/DC 11/43 (26 %), no target | merged again, same |
| platform quality | reproducibility | same input, same log | 24 closed-loop runs repeated: logs **byte-identical**, results equal field by field | compared again, 24 of 24 |
| | speed | none | host: 174 scenarios in **2.5 s** (1.3 s start-up, then about 7 ms per scenario); closed loop: about 72 s per run with a new MATLAB per run, 5 to 13 s per run in a shared MATLAB session | host: measured today |
| | firmware that cannot be judged | never PASS, never FAIL | build error and interface error: **174 of 174 INCONCLUSIVE**, exit code 3 | yes, same |
| virtual pack accuracy | voltage error against measurement | RMSE at most 20 mV, maximum at most 50 mV | primary hold-out: **19.18 mV / 47.11 mV**; validated under the strict rule only at 25 °C and SOC 0.3 to 0.4 (section 5) | no (2026-11-03) |
| | Simscape pack against the identified equations | at most 1 mV | worst case **0.0015 mV** | no (2026-11-06) |
| | measured 1S4P module (added 2026-11-30) | voltage: RMSE at most 20 mV, maximum at most 50 mV; every branch current: RMSE at most 5 %, maximum at most 12.5 % | first round, cell models by the rules of S5; one module, one discharge, SOC 0.1 to 0.9: voltage **36.8 mV / 103.2 mV: outside, target missed** (the platform's pack with S5: 45.3 mV / 133.6 mV); branch currents **2.45 % / 7.50 %: within**. Second round, two identification rules changed (now stage S7): the same record **17.0 mV / 47.8 mV: within** (not blind: the record was known when the rules were changed); a record never simulated before **13.2 mV / 31.1 mV: within** (rules of S5 on it: 36.6 mV / 90.1 mV, outside); branch currents 1.92 % / 7.43 % and 2.19 % / 8.19 %: within; the platform's pack with the shipped S7: 17.2 mV / 50.6 mV, the maximum 0.6 mV above the target (section 5) | both rounds run on 2026-11-30 |

## 3. Verdict trust

### 3.1 Seeded defects (mutation test)

`tools/mutants/make_mutants.py` builds 14 copies of the v1 example DUT (`dut/Core/Src/bms_protection.c`), each
with one seeded defect: a trip or a recovery one tick late, a lost inclusive boundary, a counter that is not
reset, a lost latch, a sign error, a FET permission on the wrong channel, a missing fault-mask bit, a missing
input check, swapped slots in the wrapper. The 118 generated scenarios of `REQSET-POC-ILLUSTRATIVE` judge each
copy; a mutant is killed when at least one scenario gives FAIL.

- Result: 14 of 14 killed. The unchanged DUT gets 113 PASS, 5 INCONCLUSIVE and 0 FAIL on the same scenarios.
- The weakest kill is `no_max_lt_min_check`, found by one scenario; the next weakest has four.
- An early run found a hole in the platform, not in the DUT: `wrapper_cuv_index_swap` survived as long as the
  host harness drove the struct API. Since then the harness drives the entry that Simulink calls.
- Source: `reports/kill_matrix.md` (2026-10-27). Rebuilt and run again on 2026-11-12: same result.
- Limit: the mutants are copies of the v1 example and are judged against the illustrative set. The firmware of
  the demo (v2, six channels, `REQSET-M50T-3S4P-V0`) has no kill matrix yet.

### 3.2 Defective firmware

Two firmware versions with a known defect, each judged with the 174 generated scenarios of
`REQSET-M50T-3S4P-V0`:

| firmware | defect | prediction | result |
|---|---|---|---|
| v1 example behind the adapter (`build/dut_v1_as_v2`) | no temperature channel | FAIL in the scenarios that need OT or UT | **38 FAIL**: 18 OT, 18 UT and the 2 combination scenarios with OT or UT (`SCN-COMB-OT-OCD-01`, `SCN-COMB-UT-COV-01`); 129 PASS, 7 INCONCLUSIVE; exit code 1 |
| team copy `tests/fixtures/team_fw/bad` | COV trips one tick early | FAIL in the COV timing scenarios | **23 FAIL**: 20 COV scenarios and the 3 combination scenarios with COV; 144 PASS, 7 INCONCLUSIVE; exit code 1 |

No scenario of another channel fails in either case. Source: `evidence/2026-11-06/capability_check/`,
`tests/fixtures/team_fw/README.md`. Built and run again on 2026-11-12: same counts.

### 3.3 Correct firmware

- Host (Tier A): the v2 example DUT gets 167 PASS, 7 INCONCLUSIVE and 0 FAIL on the 174 scenarios, and so does
  the correct team copy `tests/fixtures/team_fw/ok`. The 7 INCONCLUSIVE are designed. All come from
  `REQ-FS-AFTER-01`, whose status is `undefined`: the team has not decided what the firmware must do after an
  invalid input ends, so the six `SENS-DROPOUT-NAN` scenarios and `SCN-FS-INPUT-AFTER-01` cannot be judged.
- Closed loop: the 24 runs of the baseline (`tests/fixtures/closed_loop_baseline/`) give 12 PASS, 12
  INCONCLUSIVE and 0 FAIL. The INCONCLUSIVE runs are an outcome bound outside the validated range of the pack
  (PLANT_UNVALIDATED 7, PLANT_OUT_OF_VALIDITY 3), the undefined requirement (1) and one run whose scenario
  does not ask for a resume of the current (NOT_REQUESTED). No check of the 24 runs is a FAIL, and every check
  outside these four reasons is PASS.

### 3.4 Requirement traceability

`REQSET-M50T-3S4P-V0` holds 16 requirements. One is `undefined` on purpose, so 15 can be judged. A requirement
has a verdict of its own when at least one check names it and is judged PASS or FAIL.

| requirement | host, 174 scenarios | closed loop, 24 runs | own verdict |
|---|---|---|---|
| `REQ-COV-TRIP-01` | 29 scenarios, PASS | 8 runs, PASS | yes |
| `REQ-CUV-TRIP-01` | 28, PASS | 2, PASS | yes |
| `REQ-OCC-TRIP-01` (25 to 45 °C) | 28, PASS | 3, PASS | yes |
| `REQ-OCD-TRIP-01` (25 to 55 °C) | 29, PASS | 3, PASS | yes |
| `REQ-OT-TRIP-01` | 27, PASS | 3 PASS, 1 INCONCLUSIVE | yes |
| `REQ-UT-TRIP-01` | 27, PASS | 1, PASS | yes |
| `REQ-FS-INPUT-01` | 18, PASS | 1, PASS | yes |
| `REQ-CUV-SAFE-01` (outcome, closed loop only) | | 1 PASS (the positive control), 2 INCONCLUSIVE | yes |
| `REQ-COV-SAFE-01` (outcome, closed loop only) | | 8 runs, all INCONCLUSIVE: the pack has no validated range near full charge | **no** |
| `REQ-OCC-TRIP-02` (0 to 25 °C), `REQ-OCD-TRIP-02` (10 to 25 °C), `REQ-OCD-TRIP-03` (-20 to 10 °C) | no scenario | no scenario | **no**: the generated suites stand for 25 °C |
| `REQ-FET-LOGIC-01`, `REQ-FET-LOGIC-02` | checked in every trip scenario (`CHK-FET-*`, the reference trace), recorded under the trip requirement | the same | **no** |
| `REQ-ACT-DELAY-01` | | checked in every trip run (`CHK-PHYS-CUTOFF`), recorded under the trip requirement | **no** |
| `REQ-FS-AFTER-01` (`undefined`) | INCONCLUSIVE by design | INCONCLUSIVE by design | cannot be judged |

Result: 8 of 15. The target is missed by 7 requirements, for three different reasons:

1. **No scenario (3).** The current-limit requirements of the temperature bands below 25 °C are never
   exercised. Closing this needs generated suites for those bands.
2. **Checked, but not under its own name (3).** The FET logic and the actuator delay are tested in every trip
   scenario; a FET defect is found (section 3.1: `charge_enable_wrong_channel`, `discharge_enable_ignores_ocd`).
   The check records name the trip requirement only. Closing this is a change of the check records, which the
   regression gates guard.
3. **Outside the validated range of the pack (1).** The over-voltage outcome bound is measured in every run
   but never judged. Closing this needs a validated range of the pack near full charge.

None of the three is planned before the demo; each is a decision of the team lead.

### 3.5 Structural coverage

Simulink Coverage measures the DUT source in every closed-loop run. The union over the 24 gate runs of
2026-11-11 for `bms_protection_v2.c`:

| metric | covered | target |
|---|---|---|
| statement | 81 of 89 (91 %) | at least 90 %: reached |
| decision | 48 of 56 (86 %) | at least 90 %: **missed** |
| condition | 67 of 98 (68 %) | none |
| MC/DC | 11 of 43 (26 %) | none |

The 8 decision outcomes that no run takes are the "invalid" side of the guards of the DUT, and the 8
statements that never run are the `return` under each of them:

| function | line | guard | count |
|---|---|---|---|
| `config_is_valid` | 34, 37, 41, 45, 49, 52 | a threshold that is not finite; a delay of zero ticks; trip and recovery in the wrong order (high and low channels); a current threshold with the wrong sign (charge and discharge) | 6 |
| `state_is_valid` | 60 | a stored trip state that is neither 0 nor 1 | 1 |
| `bms_dut_step_v2` | 142 | a NULL argument | 1 |

No scenario gives the DUT an invalid configuration, an invalid state or a NULL pointer, so more scenarios do
not close this gap; a unit test of the DUT does. Coverage is measured in the closed loop only: the host runs
(Tier A) are not instrumented.

## 4. Platform quality

### 4.1 Reproducibility

The 24 closed-loop runs of the baseline were recorded on 2026-11-10 and run again on 2026-11-11 in a fresh
worktree with a new MATLAB per run. `signals.csv`, `plant.csv` and `job.json` are byte-identical in all 24
folders, and the results are equal field by field (verdict, every check, the plant envelope). Judging the 24
stored logs again with today's code gives the recorded verdicts. `tools/regression/compare_closed_loop.py`
makes the comparison; it is the gate G-CL of [`architecture_modules.md`](architecture_modules.md) section 8.
Compared again on 2026-11-12: 24 of 24 match, exit code 0.

### 4.2 Speed

- Host (Tier A): the whole command for the 174 scenarios takes 2.5 s (median of three runs): about 1.3 s of
  start-up, then about 7 ms per scenario (107 ticks in the median). Each scenario runs the DUT in a worker
  process, so a DUT that crashes or hangs ends only its own scenario.
- Closed loop (Tier B): about 72 s per run when every run starts its own MATLAB (`--adapter batch`; the 24
  gate runs took 29 minutes on 2026-11-11). In a shared MATLAB session the first run took 57 s and each
  further one 5 to 13 s (14 runs on 2026-11-03, with one unexplained outlier of 313 s).

### 4.3 Firmware that cannot be judged

A build or interface problem is never a FAIL and never a PASS. Two team copies with a known problem, each on
the 174 scenarios:

| copy | problem | build record | result |
|---|---|---|---|
| `tests/fixtures/team_fw/broken_hal` | includes a HAL header that the host does not have | `build_failed` | **174 INCONCLUSIVE** (DUT_BUILD_FAILED), exit code 3 |
| `tests/fixtures/team_fw/sigmismatch` | entry function with the wrong signature | `interface_failed` | **174 INCONCLUSIVE** (DUT_INTERFACE), exit code 3 |

Run again on 2026-11-12: same result. The other cases (no entry function, a hidden signature mismatch, a DUT
that calls `exit()` or loops, a stale DLL) are tests: `tests/python/test_dut_build.py`,
`tests/python/test_failure_semantics.py`.

## 5. Virtual pack accuracy

The numbers and their history are in [`plant_model_accuracy.md`](plant_model_accuracy.md) and
[`identification_m50t.md`](identification_m50t.md); this section only places them.

- **Against measurement.** The shipped cell model (stage S5: OCV, R0 and two RC pairs, identified from public
  LG M50T data) on the primary hold-out H1 (GITT pulses of the fitted cell, a record never used for
  fitting): RMSE 19.18 mV, maximum 47.11 mV. Both are inside the target.
- **Validated range.** Under the strict rule (every counted hold-out inside the target, per SOC bin of 0.1)
  S5 is validated in one bin only: SOC 0.3 to 0.4, -1.50 C to +0.51 C per cell, 25 °C. Outside it, a verdict
  that depends on the pack (an outcome bound) is INCONCLUSIVE. A verdict on a trip, a delay, a FET command or a
  fault mask is judged on the values the firmware saw and does not depend on that range.
- **Implementation.** The Simscape pack against the identified equations, five cases on the 3S4P harness:
  worst maximum 0.0015 mV (limit 1 mV). The shipped stage against the simulator of the identification:
  0.0004 mV (limit 3 mV). A group of unequal parallel cells against an independent solver: 0.0003 mV (limit
  1 mV). Measured on 2026-11-06.
- **Measured 1S4P module (2026-11-30).** Public modules of four M50T cells in parallel (25 °C, one discharge per
  record) against the virtual module, with criteria fixed before the result
  ([`module_blind_check.md`](module_blind_check.md)).
  - First round, the check as it was fixed, with cell models built by the rules of S5 (one module, discharged at
    about 0.66C). In SOC 0.1 to 0.9 the module voltage is off by 36.8 mV RMSE and 103.2 mV at most (limits 20 and
    50): outside, target missed. Every branch current is within 2.45 % RMSE and 7.50 % at most (limits 5 and 12.5),
    and the model is closer to the measurement than an equal split in one cell of four only (criterion B outside),
    because the measured currents are equal within the accuracy of their sensors. Looked at after the result: one
    cell model driven by the current its cell carried is off in the same way, so the error is that of the cell model
    over a long discharge (SOC 0.5 to 0.8 and below 0.3), not of the parallel connection.
  - Second round, after two identification rules of the cell model were changed (the slow time constant bounded by
    the pulse duration, the OCV through the rested voltages; chosen on cell-level data by a rule fixed before any
    candidate was evaluated; now stage S7). The same record is at 17.0 mV / 47.8 mV: within. That record was known
    when the rules were changed, so this number is not blind. A record that had never been simulated before gives
    13.2 mV / 31.1 mV with the new rules, within, and 36.6 mV / 90.1 mV with the rules of S5, outside; both rule
    sets ran on it for the first time. Every branch current is within on both records (1.92 % / 7.43 % and 2.19 % /
    8.19 %).
  - The platform's pack with the shipped S7 and the deviations of the four cells, on the first record: 17.2 mV /
    50.6 mV, within by RMSE and 0.6 mV outside by the maximum (with S5: 45.3 mV / 133.6 mV); with four equal cells
    15.5 mV / 42.9 mV, within.
  - What stays weak: SOC 0.1 to 0.3 (12 to 45 mV too low with the new rules on the two records without resistors
    and on the two with resistors taken with a resistance at the terminals) and below 0.1; the record with 1 mOhm
    resistors at 0.75C is outside (22.5 mV / 71.8 mV); every record is a discharge, at one temperature, from one
    laboratory. Nothing was compared about a series connection, temperature differences or charging.
- **Not done.** A series connection or a whole pack against a measurement, and a thermal model. The cell
  temperature is an input.

## 6. Limits

- The table shows how well the platform judges the application layer of protection firmware. It shows
  nothing about drivers, the target processor or hardware ([`project_focus.md`](project_focus.md) section 3).
- Every defined requirement of `REQSET-M50T-3S4P-V0` has the status `assumed`: its values are derived from the
  M50T product specification and not yet approved by the team. A PASS means "as this requirement set says".
- The mutation test covers the v1 example, not the demo firmware (section 3.1).
- Seven requirements have no verdict of their own (section 3.4), and the decision coverage is below its
  target (section 3.5).
- The pack is validated in one SOC bin at 25 °C on S5, the shipped stage of 2026-11-12 (section 5); the shipped S7 is
  validated in two, SOC 0.3 to 0.5 (`identification_m50t.md` section 7.6).
- One laptop and one toolchain: MSVC x64, MATLAB R2026a, Python 3.12.
- The outputs of the runs of 2026-11-12 are on the team laptop under `runs/_perf_2026-11-12/`, which git
  ignores. A dated snapshot under `evidence/` is added only when the team lead asks for one.

## 7. How to reproduce

PowerShell, from the clone root, after `.\tools\build_dut_dll.ps1`. `--out` keeps the outputs in one folder;
without it `mutants` rewrites the tracked `reports/kill_matrix.md`.

```powershell
$env:PYTHONPATH = (Get-Location).Path
New-Item -ItemType Directory -Force runs\_perf | Out-Null
$suite = "scenarios\generated\REQSET-M50T-3S4P-V0", "--reqset", "requirements\REQSET-M50T-3S4P-V0.yaml", "--dut-params", "dut\dut_params_v2.json"

# 3.3 correct firmware: 167 PASS, 7 INCONCLUSIVE, 0 FAIL, exit code 0 (4.2: time this command)
py -3.12 -P -m bms_core suite @suite --out runs\_perf\suite_v2.json
# 3.2 old firmware: 38 FAIL, exit code 1
py -3.12 -P -m bms_core suite @suite --dll build\dut_v1_as_v2\bms_dut_v2.dll --out runs\_perf\suite_v1.json

# 3.2 and 4.3 team copies: bad -> 23 FAIL; broken_hal, sigmismatch -> 174 INCONCLUSIVE, exit code 3
foreach ($v in "ok", "bad", "broken_hal", "sigmismatch") {
    py -3.12 -P -m bms_core.dut_build build --source tests\fixtures\team_fw\$v\Core\Src\team_bms_protect.c --include tests\fixtures\team_fw\$v\Core\Inc --out runs\_perf\build_$v
    py -3.12 -P -m bms_core suite @suite --dll runs\_perf\build_$v\bms_dut_v2.dll --out runs\_perf\suite_$v.json
}

# 3.1 mutation test: 14 of 14 killed
py -3.12 -P tools\mutants\make_mutants.py
py -3.12 -P -m bms_core mutants --reqset requirements\REQSET-POC-ILLUSTRATIVE.yaml --out runs\_perf\kill_matrix.json

# 4.1 reproducibility: run the 24 baseline runs again as tests\fixtures\closed_loop_baseline\README.md says
#     (a fresh worktree, --adapter batch, about 30 minutes), then compare
py -3.12 -P tools\regression\compare_closed_loop.py --candidate <gate>\suite1 --candidate <gate>\suite2 --candidate <gate>\runb --all --rejudge

# 3.5 coverage union over those run folders (MATLAB R2026a, about one minute)
py -3.12 -P -m bms_core coverage --run <run folders> --out runs\_perf\coverage
```

Section 3.4 is counted from the `traceability` block of `suite_v2.json` and from the `req_id` of every check in
the 24 run records. Section 5 is reproduced by the MATLAB tests named in [`README.md`](../README.md), step 9a.
