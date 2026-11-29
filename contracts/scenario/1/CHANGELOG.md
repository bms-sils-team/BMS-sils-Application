# Changelog: bms-sils/scenario/1

## 한국어 요약

scenario/1 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 코드가 읽고 쓰는 시나리오 형식과 증거 키를 처음 문서와
스키마로 적었고, 코드와 파일은 바뀌지 않았습니다. 2026-11-14에 Tier A 구간(segment)의 선택 키 `commands`를
더했습니다. 팩 바깥에서 들어오는 명령(충·방전 요청, 셧다운 요청, 하트비트 등)을 구간별로 적는 자리입니다. 이 키가
없는 시나리오는 전과 같고 증거 키도 그대로입니다. 2026-11-16에 Tier B `pack`의 선택 키 `thermal`(팩 열 모델의 선택
사항)을 더했습니다. 이 키가 없는 시나리오는 전과 같고 증거 키도 그대로입니다. 2026-11-17에 Tier B `pack`의 선택 키 두
개(`initial_fets`, `startup_s`: 시작할 때 FET의 상태와, 꺼 둔 채 시작하는 팩의 연결 기한)를 더했습니다. 이 키들이 없는
시나리오도 전과 같고 증거 키도 그대로입니다. 2026-11-18에 Tier B `pack`의 선택 키 `responses`(팩의 응답 규칙)를
더했습니다. 이 키가 없는 시나리오도 전과 같고 증거 키도 그대로입니다. 2026-11-24에 Tier B `stimulus`의 선택 키
`charger`(전압 설정이 있는 충전기, CC-CV)를 더했습니다. 이 키가 없는 시나리오도 전과 같고 증거 키도 그대로입니다.
같은 날 `charger`가 실행의 일부 구간에만 있는 충전기(`from_s`, `until_s`)와 그 목록도 받게 했습니다. 실행 중에 전원을
손으로 바꾼 실행을 시나리오로 적는 데 씁니다. 기존 시나리오는 그대로입니다. 같은 날 실행 중에 켜고 끈 결함 스위치도
시나리오로 적게 했습니다(명령은 `stimulus.commands`의 변화점으로, NaN는 입력마다 `dropout_nan` 결함으로). 새
키는 없습니다. 같은 날 Tier B `pack`의 선택 키 `board_current_a`(보드 자가 소모 전류)를 더했습니다. 이 키가 없는
시나리오는 전과 같고 증거 키도 그대로입니다. 같은 날 Tier B `stimulus`의 선택 키 `bus_lost`(호스트 MCU와 IC 사이 버스가
끊긴 시간 구간)를 더했습니다. 이 키가 없는 시나리오는 전과 같고 증거 키도 그대로입니다.
같은 날 Tier B `pack`의 선택 키 `fet_arrangement`(충전 FET과 방전 FET의 배치)를 더했습니다. 이 키가 없는 시나리오는 전과 같고 증거 키도 그대로입니다.
2026-11-30에는 키가 바뀌지 않았습니다. 커밋된 폐루프 세트 `scenarios/generated_b`를 출하 셀 단계 S7에서 다시 생성했고(9개, 생성기 0.3.3), S5에서 생성한 11개는 `tests/fixtures/generated_b_s5`에 바이트 사본으로 남겼습니다.

## 1, files of 2026-11-30 (no key changes)

- No key of the scenario changes. The committed closed-loop set `scenarios/generated_b/REQSET-M50T-3S4P-V0` was
  generated again on the cell stage the platform ships since that day, S7, by generator 0.3.3: 9 scenarios, each with
  the evidence key of its new content (`generator.plant` names S7, `generator_version` is `0.3.3`). The generator
  designs no CUV scenario on S7, so `SCN-CL-CUV-DISCHARGE-01` and `SCN-CL-CUV-SAFE-01` are not in the set.
- The 11 scenarios generated on S5 by generator 0.3.2 are kept, byte for byte, in
  `tests/fixtures/generated_b_s5/REQSET-M50T-3S4P-V0`, with the evidence keys they had: the closed-loop baseline of
  2026-11-10 and the other recordings on S5 were made with them. `tests/fixtures/scenario_hashes/MANIFEST.tsv` pins
  both folders.
- `README.md`: the file counts and the `generator_version` of the two folders.

## 1, sixth addition of 2026-11-24 (additive)

- One optional key in the `pack` of a Tier B scenario: `fet_arrangement`, `"series"` or `"parallel"`
  ([`../../job/1/README.md`](../../job/1/README.md), key `fet_arrangement`). A pack with separate charge and discharge
  paths (`"parallel"`) has no body diode in the path of its current: its run names none and gets no CHK-BODY-DIODE.
  `scenario_to_job` checks the value and refuses `"parallel"` together with `pack.body_diode`.
- A scenario without the key is unchanged, and so is its evidence key.

## 1, fifth addition of 2026-11-24 (additive)

- One optional key in the `stimulus` of a Tier B scenario: `bus_lost`, a list of `{from_s, until_s}` objects, the
  times in which the bus between the host MCU and its IC is lost ([`../../job/1/README.md`](../../job/1/README.md),
  section `stimulus.bus_lost`). `scenario_to_job` checks it and writes it into the job; a value it cannot use ends the
  run as CHK-SCENARIO SCENARIO_INVALID before an engine is started.
- `with_changes` writes the times the switch COM BUS LOST was on while a run went on into this key, next to the times
  the scenario itself has; `stopped_at` keeps the times that begin up to the stop.
- A scenario without the key is unchanged, and so is its evidence key.

## 1, fourth addition of 2026-11-24 (additive)

- One optional key in the `pack` of a Tier B scenario: `board_current_a`, one number (A, >= 0) or a schedule
  `{t, i_a}` ([`../../job/1/README.md`](../../job/1/README.md), section `pack.board_current_a`). `scenario_to_job`
  checks it and writes it into the job; a value it cannot use ends the run as CHK-SCENARIO SCENARIO_INVALID before an
  engine is started.
- `with_changes` writes a board current that was set while a run went on into the scenario as a schedule.
- The key is part of the scenario record, so a scenario with it has an evidence key of its own. A scenario without it
  keeps its bytes and its key; no committed scenario file changes.

## 1, third addition of 2026-11-24 (additive)

- No new key. `bms_core/scenarios.py:with_changes` (the function of the second addition under its general name)
  writes the fault switches of a run that went on into the scenario: the commands of HOST LOST, BUTTON and SHUTDOWN
  REQ as breakpoints of `stimulus.commands`, NaN as `dropout_nan` faults, one per input for each time the
  switch was on, after the scenario's own faults.
- A Tier B scenario with several faults for one input is composed in list order by the Python engine and is not
  given to the MATLAB engine (job/1, fifth addition of 2026-11-24). A scenario with at most one fault per input
  keeps its bytes, its evidence key and its engines.

## 1, second addition of 2026-11-24 (additive)

- `stimulus.charger` of a Tier B scenario takes `from_s` and `until_s` (a charger for a part of the run) and can
  hold a list of such chargers ([`../../job/1/README.md`](../../job/1/README.md), section `stimulus.charger`).
  `scenario_to_job` writes a charger of the whole run in the form it had and every other declaration as a list.
- `bms_core/scenarios.py:with_source_changes` makes the scenario of a run whose source was changed while it went on:
  from each change on the request is the current of the new source, a charger that was there ends and a new one
  begins, and the command `charger_present` is 1 for a charger that tells the firmware and 0 for every other
  source. `stopped_at` also cuts the chargers of a scenario at the stop time.
- A scenario without the new keys keeps its bytes and its evidence key; no committed scenario file changes.

## 1, addition of 2026-11-24 (additive)

- One optional key in the `stimulus` of a Tier B scenario: `charger` (`group_voltage_v`, optional `cutoff_a`), a
  charger with a voltage setting ([`../../job/1/README.md`](../../job/1/README.md), section `stimulus.charger`).
  `scenario_to_job` checks it and writes it into the job; a declaration it cannot use, a charger outside the mode
  `plant` and a charger together with `pack.regeneration` end the run as CHK-SCENARIO SCENARIO_INVALID before an
  engine is started.
- `bms_core/scenarios.py` makes such scenarios from settings: `charge_scenario` (`generator.family` `CHARGE`,
  `variant` `cc-cv`), and `load_scenario(..., charger=...)`. `load_scenario(..., regeneration_within_load=True)`
  refuses a load whose charge current is above its largest discharge current; it is not the default.
- The key is part of the scenario record, so a scenario with it has an evidence key of its own. A scenario without it
  keeps its bytes and its key; no committed scenario file changes.

## 1, addition of 2026-11-18 (additive)

- One optional key in the `pack` of a Tier B scenario: `responses`, the response rules of the pack
  ([`../../job/1/README.md`](../../job/1/README.md), section `pack.responses`). `scenario_to_job` checks them and
  writes them into the job; rules it cannot use end the run as CHK-SCENARIO SCENARIO_INVALID before MATLAB.
- The key is part of the scenario record, so a scenario with it has an evidence key of its own. A scenario without it
  keeps its bytes and its key; no committed scenario file changes.
- A Tier A scenario has no pack section and no new key: the rules are declared for the run.

## 1, addition of 2026-11-17 (additive)

- Two optional keys in the `pack` of a Tier B scenario: `initial_fets` (`on` | `off`) and `startup_s` (seconds), the
  state of the FETs when the run starts and the time by which a pack that starts with its FETs off has connected
  ([`../../job/1/README.md`](../../job/1/README.md), section `pack.initial_fets` and `pack.startup_s`).
  `scenario_to_job` checks them and writes them into the job for `off`; values it cannot use end the run as
  CHK-SCENARIO SCENARIO_INVALID before MATLAB.
- The keys are part of the scenario record, so a scenario with them has an evidence key of its own. A scenario
  without them keeps its bytes and its key; no committed scenario file changes.
- A Tier A scenario has no pack section and no new key: the same start condition is declared for the run, and the
  lead-in such a run puts in front of the scenario is not written into the scenario.

## 1, addition of 2026-11-16 (additive)

- One optional key in the `pack` of a Tier B scenario: `thermal`, the options of the heat model of the pack
  (`thermal_model`, `topology`, `cell_spacing_mm`, `cooling`, `h_w_per_m2k`, `ambient_c`, `temperature_source`;
  [`../../job/1/README.md`](../../job/1/README.md), section `pack.thermal`). `scenario_to_job` turns them into the
  section of the job; options the pack cannot honour end the run as CHK-SCENARIO SCENARIO_INVALID before MATLAB.
- The key is part of the scenario record, so a scenario with it has an evidence key of its own. A scenario without it
  keeps its bytes and its key; no committed scenario file changes.

## 1, addition of 2026-11-14 (additive)

- One optional key in a segment: `commands`, a map from a command name to a number. It is what reaches the pack from
  outside during the segment, for a DUT with the optional command entry `bms_dut_command_v2`
  (`dut/interface/bms_dut_v2_command.h`). The sixteen names are in the schema (`$defs.command`).
- A segment without commands is written without the key and keeps its evidence key (rule R11); every committed
  scenario file keeps its bytes and its key.
- Reader: `bms_core/scenarios.py:Segment`. Consumer: the Tier A runner through
  `bms_core/harness_a/dll_runner.py:commands_from_segments`. Tier B does not read it yet.

## 1 (2026-11-11, step S1)

- First written specification of the scenario record as `bms_core/scenarios.py:ScenarioSpec` reads and writes it at
  `b6c25e8`, with the evidence key: `README.md` and `scenario.schema.json` (design table 3.2: C04, and the scenario
  part of C08).
- No code changes and no scenario file changes its bytes. The schema is not enforced by the code: unknown top-level
  keys are still dropped (DEBT-14) until the strict reader of S7.
