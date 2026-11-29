# Changelog: bms-sils/job/1

## 한국어 요약

job/1 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 코드가 쓰고 읽는 형식을 처음 문서와 스키마로 적었고, 코드와
파일은 바뀌지 않았습니다. 2026-11-13에 `dut`의 선택 키 두 개(`reset_entry`, `telemetry_entry`)를 더했습니다. 이 키가
없는 job은 전과 같습니다. 2026-11-14에 `dut`의 선택 키 두 개(`command_entry`, `report_entry`)와 `stimulus.commands`를
더했습니다. 이 키들이 없는 job도 전과 같습니다. 2026-11-16에 `pack`의 선택 키 `thermal`(팩의 열 모델)을 더했습니다.
이 키가 없는 job도 전과 같습니다. 2026-11-17에 `pack`의 선택 키 두 개(`initial_fets`, `startup_s`: 실행을 시작할 때 FET의
상태와, 꺼 둔 채 시작하는 팩의 연결 기한)를 더했습니다. 이 키들이 없는 job도 전과 같습니다. 2026-11-18에 `pack`의 선택
키 `responses`(팩의 응답 규칙: 명령이나 조건 뒤의 FET 상태와 기한)를 더했습니다. 이 키가 없는 job도 전과 같습니다.
2026-11-20에 `pack.thermal`의 모델 `network`(팩 저장소 배치 편집기의 열 회로망 파일 숫자로 만드는 열 모델)와 그 키
여섯 개를 더했습니다. 모델 `lumped`의 job과 열 모델이 없는 job은 전과 같습니다. 같은 날 `temperature_source`의 값
`sensor`와 키 두 개(`temperature_sensor`, `temperature_cell`)를 더했습니다: 펌웨어가 배치 파일의 온도 센서가 붙은 셀의
온도를 받습니다. 2026-11-24에 `pack`의 선택 키 `body_diode`(충전·방전 FET이 back-to-back인 팩의 바디 다이오드 한계:
순방향 전압, 허용 전력, 허용 시간)를 더했습니다. 이 키가 없는 job은 전과 같습니다. 같은 날 선택 키 `regeneration`(회생하는
부하: 팩 단자의 캐패시턴스, 꺼진 충전 FET이 견디는 전압)도 더했습니다. 이 키가 없는 job도 전과 같습니다. 같은 날
`stimulus`의 선택 키 `charger`(전압 설정이 있는 충전기: 요청 전류의 충전 부분이 CC-CV 충전기의 전류 설정이 됨)도
더했습니다. Python 엔진만 모델링하고, MATLAB 엔진은 이런 job에 시작되지 않습니다. 이 키가 없는 job도 전과 같습니다.
같은 날 `stimulus.charger`가 실행의 일부 구간에만 있는 충전기(`from_s`, `until_s`)와 그런 충전기의 목록도 받게 했습니다.
실행 중에 전원을 손으로 바꾼 실행을 시나리오로 적기 위해서입니다. 지금 유효한 job은 모두 그대로 유효하고 바이트도
같습니다. 같은 날 `faults`에서 한 입력에 대한 결함이 여러 개일 때의 뜻을 정했습니다(Python 엔진은 목록 순서대로 겹쳐
적용, MATLAB 엔진에는 그런 job을 시작하지 않음). 입력당 결함이 하나 이하인 job은 전과 같습니다. 같은 날 `pack`의 선택 키
`board_current_a`(보드가 셀에서 끌어 쓰는 자가 소모 전류: 펌웨어가 전원을 잡고 있는 동안 흐르고 FET을 지나지 않음)를
더했습니다. Python 엔진만 모델링합니다. 이 키가 없는 job은 전과 같습니다. 같은 날 `stimulus`의 선택 키
`bus_lost`(호스트 MCU와 IC 사이 버스가 끊긴 시간 구간)를 더했습니다. 버스 결함 진입점이 있는 DUT에서 Python 엔진만
실행하고, MATLAB 엔진에는 그런 job을 시작하지 않습니다. 이 키가 없는 job은 전과 같습니다.
같은 날 `pack`의 선택 키 `fet_arrangement`(충전 FET과 방전 FET의 배치: `series` 또는 `parallel`)를 더했습니다. `parallel`이면 바디 다이오드가 팩 전류를 나르지 않으므로 그 실행은 바디 다이오드를 그리지도 말하지도 검사하지도 않습니다. 이 키가 없는 job은 전과 같습니다.

## 1, reading of 2026-11-29 (no key changes)

한국어: 키는 바뀌지 않았습니다. 판정기가 읽는 방법 하나가 바뀌었습니다. `pack.fet_arrangement`가 `parallel`인 job은
`pack.regeneration`을 선언해도 CHK-REFUSED-CHARGE를 받지 않습니다(리드 결정, 2026-11-29). 경로마다 FET이 하나인 팩에서는
부하가 돌려주는 전류가 방전 경로로 팩에 들어가고, 꺼진 충전 FET이 그 전류를 막지 않기 때문입니다.

- No key of the job changes, and the writer takes `fet_arrangement: parallel` together with `regeneration` as before.
  The judge no longer gives such a run CHK-REFUSED-CHARGE (`bms_core/oracle/applicability.py:regeneration_of`; decided
  by the lead on 2026-11-29): with a path of its own for each direction every path has one FET, the current a load
  returns comes back through the discharge path, and the open charge FET refuses nothing.
  `contracts/check_registry.yaml` records the change of the check.

## 1, eighth addition of 2026-11-24 (additive)

- `pack` takes the optional key `fet_arrangement`: `"series"` or `"parallel"`, how the charge FET and the discharge FET
  of the pack are arranged. `"parallel"` says that the pack has a charge path and a discharge path of their own: no
  body diode carries the pack current, so the run names no body diode (not in its picture, not in its advice file,
  not in a report) and gets no CHK-BODY-DIODE. `scenario_to_job` refuses `"parallel"` together with `pack.body_diode`
  (CHK-SCENARIO SCENARIO_INVALID before an engine is started): there is no limit to check.
- `"series"` states the arrangement and changes nothing by itself: the body diodes are named as before, and they are
  judged when the run declares their limit (`pack.body_diode`), because the check needs the limit.
- No engine reads the key: the plant gates each direction of the current by the enable of its own FET, as before.
- A job without the key keeps its bytes and is read as before; every recorded job is unchanged.

## 1, seventh addition of 2026-11-24 (additive)

- `stimulus` takes the optional key `bus_lost`: a list of `{from_s, until_s}` objects, the times in which the bus
  between the host MCU and its IC is lost (`until_s` left out: to the end of the run; the times may overlap). In such
  a time every bus transfer of the firmware fails, and the model of the IC goes on. `scenario_to_job` checks the
  scenario's declaration and writes it in this form; a declaration it cannot use ends the run as CHK-SCENARIO
  SCENARIO_INVALID before an engine is started.
- The Python engine takes the bus away through the optional fault entry of the DUT, `bms_dut_bus_lost_v2`
  (`dut/interface/bms_dut_v2_bus.h`), which it looks for in the DLL: the job names no entry for it, and `dut` has
  the keys it had. For a DUT without the entry the run ends with an engine error that says so
  (`bms_pyengine:busLost`). The MATLAB engine is not given such a job (`bms_core:busLostNeedsPythonEngine`).
- A job without the key keeps its bytes; every recorded job is unchanged.

## 1, sixth addition of 2026-11-24 (additive)

- `pack` takes the optional key `board_current_a`: the current the board of the pack draws from its own cells, one
  number (A, >= 0) or a schedule `{t, i_a}`. It is drawn while the firmware holds its supply (the supply hold of its
  telemetry in the tick before) and does not pass the FETs: the pack current is the current of the FET path less
  the board current, and the firmware is given the pack current. The rule is that of `board_current_a` of a long
  run.
- `plant.csv` keeps its columns: `i_pack_a` is what leaves the cells, `i_cmd_a` the current of the FET path. Without
  the key both hold the same number, as before.
- Readers: the Python engine (`bms_core/pyengine/board.py`, `loop.py`); `run_job.m` does not model it, and
  `run_tier_b` does not start the MATLAB engine for a job with the key (CHK-ENGINE SIMULATION_ERROR with a sentence
  that names `--adapter python`).
- The judge records the declaration with the conditions of the run. With it the checks about a FET read the FET
  path and the checks about the cells the pack current; without it every check reads what it read. No new check.
- A job without the key keeps its bytes, and a run without it is simulated and judged as before.

## 1, fifth addition of 2026-11-24 (additive)

- `faults`: several entries for one DUT input now have a defined meaning. The Python engine composes them in the
  order of the list, each inside its own time, as Tier A composes faults; where two are active the later one has the
  last word. No key is added.
- Why: a fault switch of a run that goes on (NaN on, off and on again, `docs/live_run.md`) is recorded as one
  `nan_dropout` entry per input for each time it was on, after the scenario's own faults
  (`bms_core/scenarios.py:with_changes`), and the run of that scenario in one piece must give the same logs.
- `run_job.m` applies one fault per input (the last entry). A job with more than one entry for an input is refused
  for the MATLAB engine on the Python side (`bms_core/tier_b.py:engine_refusal`, CHK-ENGINE SIMULATION_ERROR with a
  sentence that names `--adapter python`). Until now such a job was given to MATLAB, which used the last entry; no
  recorded job and no committed scenario has one.
- A job with at most one entry per input keeps its bytes and is run as before by both engines.

## 1, fourth addition of 2026-11-24 (additive)

- `stimulus.charger` takes two optional keys, `from_s` and `until_s` (seconds): a charger that is there for a part
  of the run, in the ticks `from_s <= t < until_s` (absent: from the first tick, to the end of the run), placed on
  the tick grid as every profile of the job. The key can also hold a list of such objects, in the order of time and
  without an overlap; only the last one may be without `until_s`. Each charger of a list starts a new charge. In a
  tick without a charger a charge request is a current source, as in a job without the key.
- Why: the source of a run in pieces of the Python engine can be changed while the run goes on
  (`bms_core/pyengine/loop.py`, `docs/live_run.md`), and such a run is recorded as the scenario that holds the
  changes (`bms_core/scenarios.py:with_source_changes`), whose run in one piece gives the same logs. That scenario
  needs a charger that begins and ends inside the run.
- Readers: the Python engine (`bms_core/pyengine/charger.py:ChargerSchedule`), the conditions of the run
  (`bms_core/oracle/applicability.py`, `charger`: one object or the list) and the picture
  (`bms_core/report/circuit.py`). `run_job.m` does not read the key; the refusal of the third addition holds for
  every form of it.
- The writer (`scenario_to_job`, `bms_core/oracle/charger.py:charger_setting`) writes a charger of the whole run as
  the one object without a time, whatever way the scenario wrote it, and every other declaration as a list whose
  objects name `from_s`. It refuses a time below 0, an end that is not after its start, chargers that overlap or are
  not in the order of time, and an empty list.
- Every job that was valid stays valid and keeps its bytes: an object without the two keys is read and written as
  before.

## 1, third addition of 2026-11-24 (additive)

- `stimulus` takes the optional key `charger` (`group_voltage_v`, optional `cutoff_a`): a charger with a voltage
  setting. The positive part of the requested current is then the current setting of a charger that holds
  `group_voltage_v` x `pack.ns` at the pack terminals (constant current, then constant voltage); the negative part
  stays a current source. With `cutoff_a` the charger stops once its voltage-limited current is at or below that
  value, until the request has been 0 and rises again.
- Readers: the Python engine reads it (`bms_core/pyengine/charger.py`, `loop.py`); `run_job.m` does not model it.
  An engine that does not model the charger refuses the job: `bms_core/tier_b.py:run_tier_b` does not start the
  MATLAB engine for a job with the key (CHK-ENGINE SIMULATION_ERROR with a sentence that names `--adapter python`).
- The writer (`bms_core/tier_b.py:scenario_to_job`, with `bms_core/oracle/charger.py:charger_setting`) checks the
  values and writes the key only when the scenario declares it. It refuses a charger outside the mode `plant` and a
  charger together with `pack.regeneration`; the schema states both.
- The judge records the declaration with the conditions of the run and judges nothing about it. No new check and no
  new reason code.
- A job without the key keeps its bytes, and a run without it is simulated and judged as before.

## 1, second addition of 2026-11-24 (additive)

- `pack` takes the optional key `regeneration` (`bus_capacitance_f`, `max_fet_voltage_v`): the declaration that the
  source of the charge current of the run does not stop by itself (a load that regenerates), with the capacitance
  at the pack terminals and the voltage the open charge FET takes. `run_job.m` does not read it; the judge does
  (`bms_core/oracle/refused_charge.py`, CHK-REFUSED-CHARGE with the reason code REFUSED_CHARGE_OVER_VOLTAGE,
  registered in `contracts/check_registry.yaml`).
- The writer (`bms_core/tier_b.py:scenario_to_job`) checks the values and writes the key only when the scenario
  declares it.
- A job without the key keeps its bytes, and a run without it gets no new check.

## 1, addition of 2026-11-24 (additive)

- `pack` takes the optional key `body_diode` (`forward_voltage_v`, `max_power_w`, `for_s`): the limit of the body
  diodes of a pack whose charge and discharge FET are back to back, declared from the data sheet of the FET.
  `run_job.m` does not read it; the judge does (`bms_core/oracle/body_diode.py`, CHK-BODY-DIODE with the reason code
  BODY_DIODE_OVER_LIMIT, registered in `contracts/check_registry.yaml`).
- The writer (`bms_core/tier_b.py:scenario_to_job`) checks the values and writes the key only when the scenario
  declares it.
- A job without the key keeps its bytes, and a run without it gets no new check.

## 1, third addition of 2026-11-20 (additive)

- `pack.thermal` takes, with either heat model, `sensor_cells` (the cells that carry a temperature sensor, `k-j` or
  `[k, j]`) and `ambient_profile` (`{t, c}`: the air over the run, in place of `ambient_c`). With `temperature_source`
  `sensor` the job has `temperature_cells` (rows `[k, j]`) and `temperature_split_c`; the model `network` takes the
  temperature sensors of its layout file when `sensor_cells` is absent. `temperature_cell` (the one-cell form of the
  second addition) is still read by `run_job.m` and no longer written.
- `run_job.m` (`sensor_cells_of_job`, `ambient_of_job`) sets the harness variables `temp_sense_mask`, `temp_split_k`
  and `ambient_ts`; the harness (builder 0.4.2) gives the DUT the hottest marked cell at and above the split and the
  coldest below it, and drives the air from the profile.
- A job without these keys keeps its bytes.

## 1, second addition of 2026-11-20 (additive)

- `pack.thermal.temperature_source` takes `sensor` (model `network`): the scenario names a temperature sensor of the
  network file (`temperature_sensor`); the writer checks that it sits on a cell and writes that cell as
  `temperature_cell` [k, j]. `run_job.m` (`sensor_cell_of_job`) gives the DUT the temperature of that cell through
  the block "T cell" of the harness (builder 0.4.1).
- A job without the key, or with another temperature source, keeps its bytes.

## 1, addition of 2026-11-20 (additive)

- `pack.thermal` takes the model `network` (`thermal_model` in a scenario, `model` in a job): the numbers of a
  thermal network file of the pack repository's layout editor (schema `bms-sils/thermal-network/draft`). New keys:
  `network_file` and `layout_file` (both, paths; `layout_file` optional), `network_sha256`, `layout_sha256`,
  `heat_paths` (rows `[k1, j1, k2, j2, r]`) and `r_plate_k_per_w` (job). `scenario_to_job` writes them through
  `bms_core/pack_thermal.py:network_job_section`, which checks the file for the pack first.
- `run_job.m` reads `heat_paths` and `r_plate_k_per_w` (`network_of_job`); the harness has one block with every
  path and the plate (`build_heat_paths.m`). The pairs and the plate flag are part of the name key and the build
  signature; a harness of the model `lumped` or without the heat model keeps its name, signature and blocks.
- A job without the key, or with the model `lumped`, keeps its bytes; every recorded job is unchanged. This is not
  the planned minor version 1.1.

## 1, addition of 2026-11-18 (additive)

- One optional key in `pack`: `responses`, a list of response rules `{id, when, then, within_s}` (schema
  `$defs.response_rule`). A rule says what the enables of the pack do, and by when, after a command from outside
  (`when.command`, `when.value`) or at a pack condition (`when.signal`, `when.operator`, `when.threshold`,
  `when.for_s`). `scenario_to_job` checks the rules of the scenario's pack and writes them in one form; a scenario
  without rules gives a job without the key.
- `run_job.m` does not read the key. The judge does (`bms_core/oracle/applicability.py:tier_b_conditions`,
  `bms_core/oracle/responses.py`).
- A job without the key keeps its bytes; every recorded job is unchanged. This is not the planned minor version 1.1.

## 1, addition of 2026-11-17 (additive)

- Two optional keys in `pack` (initial-state partition C07): `initial_fets` (`on` | `off`) and `startup_s` (a number
  of seconds >= 0). `scenario_to_job` writes them only for a scenario whose pack says `initial_fets: off`, the
  deadline with its default 5.0 when the scenario names none; for `on` it writes neither.
- `run_job.m` reads `initial_fets`: for `off` the two unit delays of the FET model start at 0 in that simulation, so
  no current flows before the DUT has turned a FET on. The harness model, its build signature and its cache key do
  not change. `startup_s` is read by the judge only (`bms_core/oracle/applicability.py:tier_b_conditions`).
- A job without the keys keeps its bytes; every recorded job is unchanged. This is not the planned minor version 1.1.

## 1, addition of 2026-11-16 (additive)

- One optional key in `pack`: `thermal`, the heat model of the pack. A scenario gives the options (`thermal_model`,
  `topology`, `cell_spacing_mm`, `cooling`, `h_w_per_m2k`, `ambient_c`, `temperature_source`); `scenario_to_job`
  writes the section `run_job.m` reads (`bms_core/pack_thermal.py:job_thermal_section`): the resolved options plus
  `model`, `initial_temperature_c`, `thermal_mass_j_per_k`, `r_ambient_k_per_w`, `r_intercell_k_per_w`,
  `r_intergroup_k_per_w`, `intergroup_paths`, `parameters_sha256` and `assumptions`.
- `run_job.m` builds the pack with heat paths only for such a job (`build_harness.m` `Thermal`); the harness of a job
  without the key has the name, the build signature and the blocks it had.
- A job without the key keeps its bytes; every recorded job is unchanged. This is not the planned minor version 1.1.

## 1, addition of 2026-11-14 (additive)

- Two optional keys in `dut`: `command_entry` and `report_entry`, written by `run_tier_b` from the record of the host
  compile check like the two of 2026-11-13. `build_harness.m` then puts a command block in front of the step block and
  a report block behind it.
- One optional key in `stimulus`: `commands` `{t, values}`, the schedule of what reaches the pack from outside, from
  the scenario's `stimulus.commands`. `run_job.m` reads it only for a DUT with the command entry.
- A job without these keys keeps its bytes; every recorded job is unchanged.

## 1, addition of 2026-11-13 (additive)

- Two optional keys in `dut`: `reset_entry` and `telemetry_entry`, the optional entries of the DUT interface that the
  sources define. `run_tier_b` writes them from the record of the host compile check; `run_job.m` hands them to
  `build_harness.m`, which calls the reset entry when the simulation starts and the telemetry entry after every step.
- A job of a DUT without these entries has no such key and keeps its bytes; every recorded job is unchanged.
- This is not the planned minor version 1.1 of the README (the `schema` key and the pack plugin keys), which stays a
  draft.

## 1 (2026-11-11, step S1)

- First written specification of the job as `bms_core/tier_b.py:scenario_to_job` writes it and
  `engine/+bms_engine/run_job.m` reads it at `b6c25e8`: `README.md` and `job.schema.json`.
- The pack section is split by owner into the configuration partition (C06, PHOST) and the initial-state partition
  (C07, INIT); keys and bytes are unchanged.
- No code changes and no recorded file changes its bytes. The schema is not enforced by the code; the key check of
  S3d and the 1.1 additions follow in later steps.
