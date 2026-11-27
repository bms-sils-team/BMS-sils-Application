# Changelog: bms-sils/result-json/1

## 한국어 요약

result.json 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 형식을 처음 문서와 스키마로 적었고, `plant`·`loop` 블록(1.1)은
S3의 초안입니다. 2026-11-13에 선택 키 세 개(`dut.reset_entry`, `dut.telemetry_entry`, `artifacts.telemetry_csv`)를
더했습니다. 2026-11-14에 선택 키 네 개(`dut.command_entry`, `dut.report_entry`, `artifacts.commands_csv`,
`artifacts.report_csv`)를 더했습니다. 2026-11-16에 선택 키 `pack_thermal`(열 모델이 있는 실행의 엔진 사실)을
더했습니다. 같은 날 선택 키 `live`(구간 단위로 돌린 실행의 엔진 사실)를 더했고, `stop_time_s`는 Stop 요청으로 끝난
실행에서는 실제로 끝난 시각입니다. 2026-11-17에 선택 키 `pack_initial_fets`(FET을 열어 둔 채 시작한 실행의 엔진
사실)를 더했습니다. 2026-11-20에 `pack_thermal.model`이 `network`(열 회로망 파일의 열 모델)도 받게 했습니다.
2026-11-22에 Python 엔진(`bms_core/pyengine`)의 실행을 위해 `solver.name` 값 `bms_pyengine`과 선택 키 `kernel`을
더했습니다. MATLAB 엔진의 결과는 그대로입니다. 같은 날 Python 엔진이 열 모델(`pack.thermal`)이 있는 job도 돌리게 되어,
그 실행의 `pack_library` 이름과 `kernel.heat_losses` 값을 적었습니다. 또 같은 날 Python 엔진이 clang 빌드에서 펌웨어의
코드 커버리지를 LLVM으로 재게 되어, `coverage` 블록에 측정 도구를 나타내는 `tool` 키(`llvm`)를 더했습니다.
2026-11-24에 `kernel`의 선택 키 `charger`(충전기가 선언된 job에서 Python 엔진이 충전 전류를 어떻게 만들었는지: 설정 값,
CC·CV·정지 틱 수, CV가 시작된 시각)를 더했습니다. 충전기가 없는 실행의 결과는 그대로입니다. 같은 날 `live.changes`(실행
중에 손으로 바꾼 전원의 기록)와, 일부 구간에만 있던 충전기들의 `kernel.charger` 형식(`chargers` 목록)을 더했습니다.
실행 중에 바꾸지 않은 실행과 충전기가 실행 전체에 있던 실행의 결과는 그대로입니다. 같은 날 `live.changes`의 항목이
결함 스위치(`switch`: NaN, HOST LOST, BUTTON, SHUTDOWN REQ의 켜짐·꺼짐)도 담게 했습니다. 같은 날 보드 자가 소모
전류가 있는 실행의 엔진 사실 `kernel.board`와, `live.changes`의 `board_current_a` 항목을 더했습니다. 같은 날
`live.changes`의 스위치 이름에 `bus_lost`(COM BUS LOST: 호스트 MCU가 IC에 닿지 못함)를 더했고, 버스가 끊긴 채 돈 실행의
엔진 사실 `kernel.bus_lost`를 더했습니다. 버스가 끊긴 적이 없는 실행의 결과는 그대로입니다.

## 1, fifth addition of 2026-11-24 (additive)

- The `switch` of an entry of `live.changes` can have the name `bus_lost`: the switch COM BUS LOST went on or off at
  that tick. While it is on every bus transfer of the firmware fails and the model of the IC goes on. The run is
  recorded as the scenario that holds the times (`stimulus.bus_lost`, job/1, seventh addition of 2026-11-24).
- `kernel.bus_lost` (optional), written by the Python engine for a run in which the bus was lost: the `entry` of the
  DUT it called (`bms_dut_bus_lost_v2`) and the `ticks` that ran with the bus lost. Run information.
- A run in which the bus was never lost is unchanged; every result of the MATLAB engine is unchanged.

## 1, fourth addition of 2026-11-24 (additive)

- `kernel.board` (optional), written by the Python engine for a run with a board current (job/1
  `pack.board_current_a`, sixth addition of 2026-11-24, or a board current set while the run went on): `ticks` in
  which the board drew, the `charge_ah` it took from the cells and `until_s`, the time of the last such tick (null:
  it never drew). Run information.
- An entry of `live.changes` can hold `board_current_a`: what the board draws from that tick on.
- A run without a board current is unchanged; every result of the MATLAB engine is unchanged.

## 1, third addition of 2026-11-24 (additive)

- An entry of `live.changes` holds either `source` (second addition) or `switch`: `{name, on}`, a fault switch that
  went on or off at the tick of the entry. `no_data` makes every DUT input NaN while it is on; `host_lost`, `button`
  and `shutdown_request` force their command (`heartbeat` 0, `button` 1, `shutdown_request` 1) while they are on,
  whatever the schedule of the job says. The run is recorded as the scenario that holds these switches
  (`bms_core/scenarios.py:with_changes`): the commands as a schedule, NaN as `nan_dropout` faults.
- A run in which no switch was used is unchanged.

## 1, second addition of 2026-11-24 (additive)

- `live.changes` (optional), written by the Python engine only for a run in pieces that was changed while it went
  on: the changes that were applied between two pieces, each {`seq`, `tick`, `t_s`, `source`}. `source` is what asks
  the pack for current from that tick on: a load (`current_a`), a CC-CV charger (`current_a`, `group_voltage_v`,
  optional `cutoff_a`, `tell_firmware`) or nothing. The run is recorded as the scenario that holds these changes
  (`bms_core/tier_b.py:run_tier_b`, `bms_core/scenarios.py:with_source_changes`). A run without a change has no such
  key.
- `kernel.charger` has a second form, {`model`, `chargers`}, for chargers that were there for a part of the run
  (job/1, fourth addition of 2026-11-24): the list of them, each with the facts of the first form and `from_s` and
  `until_s` (the times of its first tick and of the first tick after it; null: to the end). One charger from the
  first to the last tick keeps the first form. The key is written for a run in which a charger was there in at least
  one tick.
- Every recorded file and every result of the MATLAB engine is unchanged.

## 1, addition of 2026-11-24 (additive)

- `kernel.charger` (optional), written by the Python engine only for a job with `stimulus.charger` (job/1, third
  addition of 2026-11-24): `model` `cc_cv_per_tick`, the settings (`group_voltage_v`, `cutoff_a` or null), the voltage
  they give at the pack terminals (`voltage_v`), the number of ticks with a charge request by what the charger did in
  them (`ticks`: `current_limited`, `voltage_limited`, `stopped`, `charge_fet_off`), the time of the first
  voltage-limited tick (`first_voltage_limited_s`, null when there was none) and the times at which the charger
  stopped at its cut-off current (`stopped_at_s`). Run information: no check reads it.
- A result of a job without the key has no `kernel.charger`; every recorded file and every result of the MATLAB
  engine is unchanged.

## 1, third addition of 2026-11-22 (additive)

- `coverage.tool` (optional, the one value `llvm`): the coverage of a run of the Python engine, LLVM source-based
  coverage of a firmware DLL built with clang for coverage (`bms_core/pyengine/coverage.py`). `coverage.files` is then
  a list of {`file`, `line`, `region`, `branch`, `mcdc`, `function`}, each metric {`executed`, `total`};
  `coverage.html` is `coverage/llvm/index.html`, and `coverage.profile` (`coverage/dut.profdata`) and
  `coverage.binary` (`coverage/dut.dll`) name the indexed profile and the DLL it describes. These metrics are counted
  otherwise than those of Simulink Coverage (statement, decision, condition, MC/DC), so readers keep the two apart
  and never merge them. A run of the Python engine whose DLL has no instrumentation (an MSVC build) has `coverage`
  with `status` `error`, `tool` `llvm` and the reason in `error`.
- A block without `tool` is Simulink Coverage, as before; every result of the MATLAB engine is unchanged.

## 1, second addition of 2026-11-22 (additive)

- The Python engine runs a job with `pack.thermal` (models `lumped` and `network`): `pack_library` is then
  `bms_pyengine_thermal_pack_<np>p_rc2h`, `pack_thermal` has the keys and meaning of the MATLAB engine's, and
  `kernel.heat_losses` names the heat of a cell, `i^2 R0 + v1^2/R1 + v2^2/R2` (all ohmic losses of the equivalent
  circuit; chosen by comparison with recorded MATLAB runs, see `tests/fixtures/pyengine_refs/README.md`).
- `live` of a run in pieces of the Python engine has the meaning of the MATLAB engine's (`stop_time_requested_s`
  is the job's `stimulus.stop_time_s`). No new key; a result of the MATLAB engine is unchanged.

## 1, addition of 2026-11-22 (additive)

- `solver.name` may be `bms_pyengine`: a run of the Python closed-loop engine (`bms_core/pyengine`, chosen only by
  name, `adapter="python"`). `max_step_s` is then its largest sub-step (0.002 s).
- Optional key `kernel`, written only by the Python engine: its name and version, one SHA-256 over its sources, the
  firmware DLL it called (path, SHA-256, toolchain), the origin of every noise sequence (numpy does not reproduce MATLAB
  `randn`; a test may replay a recorded sequence) and `heat_losses` (null without a heat model).
- A run of the Python engine writes every key an ok run requires, with its own values: `model`
  `bms_pyengine_<ns>s<np>p_<dut key>`, `model_file` the engine folder, `model_sha256` the SHA-256 of its sources,
  `harness_built` false, `pack_library` `bms_pyengine_pack_<np>p_rc2h`, `env` with the Python version in place of the
  MATLAB keys. No `harness` block.
- A result of the MATLAB engine is unchanged; every recorded file is unchanged.

## 1, second addition of 2026-11-20 (additive)

- `pack_thermal.temperature_source` may be `sensor` (job/1: the cell a temperature sensor of the layout file sits on,
  named by the job's `temperature_cell`). No new key.

## 1, addition of 2026-11-20 (additive)

- `pack_thermal.model` is `lumped` or `network` (job/1, `pack.thermal` of the model `network`); for `network`,
  `intergroup_paths` is the number of the file's paths whose two cells are in two groups. No new key; a result of a
  job without the heat model, or with the model `lumped`, is unchanged.

## 1, addition of 2026-11-17 (additive)

- Optional key `pack_initial_fets` with the one value `off`, written only for a job with `pack.initial_fets` `off`:
  the run started with both FETs open (`../../job/1/README.md`, section `pack.initial_fets` and `pack.startup_s`).
- A result of a job without that key, or with `on`, has no such key; every recorded file is unchanged.

## 1, second addition of 2026-11-16 (additive)

- Optional key `live` {`chunk_s`, `pace`, `pieces`, `stop_time_requested_s`, `stopped_on_request`}, written only for a
  run in pieces (the third argument of `bms_engine.run_job`).
- `stop_time_s` of such a run that a stop request ended is the time at which it ended; `live.stop_time_requested_s`
  holds `stimulus.stop_time_s` of the job. For every other run `stop_time_s` is the job's value, as before.
- The run folder of a run in pieces also has `live.csv` (the ticks of every piece, appended while the run goes on)
  and may have `stop.request`; neither is an artifact of the result and nothing reads them for a verdict.
- A result of a run in one call has no such key; every recorded file is unchanged.

## 1, addition of 2026-11-16 (additive)

- Optional key `pack_thermal` {`model`, `temperature_source`, `ambient_c`, `initial_temperature_c`,
  `cell_temperature_min_c`, `cell_temperature_max_c`, `intergroup_paths`}, written only for a job with `pack.thermal`;
  `pack_library` then names the library with heat paths.
- A result of a job without the heat model has no such key; every recorded file is unchanged.

## 1, addition of 2026-11-14 (additive)

- Optional keys `dut.command_entry` and `dut.report_entry` (echoed from the job) and `artifacts.commands_csv` and
  `artifacts.report_csv` (`commands.csv` and `report.csv`, each written only for a DUT with that entry;
  `../../signals_csv/1`, part 1.2).
- A result of a job without these entries has none of the four keys; every recorded file is unchanged.

## 1, addition of 2026-11-13 (additive)

- Optional keys `dut.reset_entry` and `dut.telemetry_entry` (the optional entries of the DUT that the harness calls,
  echoed from the job) and `artifacts.telemetry_csv` (`telemetry.csv`, written only for a DUT with the telemetry
  entry; `../../signals_csv/1`, part 1.1).
- A result of a job without these entries has none of the three keys; every recorded file is unchanged.
- This is not the planned minor version 1.1 (the `plant` and `loop` blocks), which stays a draft.

## 1 (2026-11-11, step S1)

- First written specification of the keys `engine/+bms_engine/run_job.m` writes at `b6c25e8`: `README.md` and
  `result.schema.json`. The schema also accepts the older results without `error_class`, `error_reason` and `harness`
  (written before commit `90ef9a5`, 2026-11-09) and the one-element forms of MATLAB `jsonencode`.
- No writer or reader changes; every recorded file keeps its bytes.
