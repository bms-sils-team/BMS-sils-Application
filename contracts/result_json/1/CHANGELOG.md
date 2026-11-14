# Changelog: bms-sils/result-json/1

## 한국어 요약

result.json 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 형식을 처음 문서와 스키마로 적었고, `plant`·`loop` 블록(1.1)은
S3의 초안입니다. 2026-11-13에 선택 키 세 개(`dut.reset_entry`, `dut.telemetry_entry`, `artifacts.telemetry_csv`)를
더했습니다. 2026-11-14에 선택 키 네 개(`dut.command_entry`, `dut.report_entry`, `artifacts.commands_csv`,
`artifacts.report_csv`)를 더했습니다.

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
