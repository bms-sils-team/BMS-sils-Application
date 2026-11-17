# Changelog: bms-sils/scenario/1

## 한국어 요약

scenario/1 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 코드가 읽고 쓰는 시나리오 형식과 증거 키를 처음 문서와
스키마로 적었고, 코드와 파일은 바뀌지 않았습니다. 2026-11-14에 Tier A 구간(segment)의 선택 키 `commands`를
더했습니다. 팩 바깥에서 들어오는 명령(충·방전 요청, 셧다운 요청, 하트비트 등)을 구간별로 적는 자리입니다. 이 키가
없는 시나리오는 전과 같고 증거 키도 그대로입니다. 2026-11-16에 Tier B `pack`의 선택 키 `thermal`(팩 열 모델의 선택
사항)을 더했습니다. 이 키가 없는 시나리오는 전과 같고 증거 키도 그대로입니다.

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
