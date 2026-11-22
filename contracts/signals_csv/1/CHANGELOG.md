# Changelog: bms-sils/signals-csv/1

## 한국어 요약

signals.csv 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 형식을 처음 문서와 열 규칙으로 적었고 파일 형식은 바뀌지
않았습니다. 2026-11-13에 1.1을 더했습니다. 텔레메트리 진입점을 가진 DUT의 실행 폴더에 `telemetry.csv`가 함께
생기며, `signals.csv`는 그대로입니다. 2026-11-14에 1.2를 더했습니다. 명령 진입점이나 보고 진입점을 가진 DUT의 호스트
실행 폴더에 `commands.csv`와 `report.csv`가 함께 생깁니다. 2026-11-22에 Python 엔진(`bms_core/pyengine`)이 폐루프의
두 번째 생산자가 되었습니다. 파일 형식은 그대로입니다.

## 1.2, addition of 2026-11-22 (additive)

- A second Tier B producer of `signals.csv`, `telemetry.csv`, `commands.csv` and `report.csv`: the Python closed-loop
  engine (`bms_core/pyengine/loop.py`, RUN), chosen by name only. Same columns, order and number format as the MATLAB
  engine (CRLF, 15 significant digits, NaN; the DUT inputs logged as doubles before the cast to float32).
- Nothing changes for the existing producers.

## 1.2 (2026-11-14, additive)

- Two new optional files next to `signals.csv`, for a DUT that exports the command entry `bms_dut_command_v2` or the
  report entry `bms_dut_report_v2`: `commands.csv` (the sixteen values the platform gave the DUT before each tick) and
  `report.csv` (the sixteen values the firmware sent out after each tick). Column rules in `commands_columns.yaml`
  and `report_columns.yaml`.
- `signals.csv` and `telemetry.csv` are unchanged, and every recorded file keeps its bytes.
- Writer: Tier A (`bms_core/cli.py`). Reader: the run plot. No check judges their values.
- Closed-loop change of 2026-11-14: Tier B writes both files too (`engine/+bms_engine/run_job.m`), for a job that
  names the entry. The judging reads `commands.csv` for the first tick at which a command leaves its default.

## 1.1 (2026-11-13, additive)

- New optional file `telemetry.csv` next to `signals.csv`, for a DUT that exports the telemetry entry
  `bms_dut_telemetry_v2`: what the firmware has, tick by tick. Column rules in `telemetry_columns.yaml`.
- `signals.csv` is unchanged: the same columns and the same four layouts, and every recorded file keeps its bytes.
- Writer: Tier A (`bms_core/cli.py:_write_telemetry_csv`). Reader: the run plot. No check reads the file.
- Closed-loop change of 2026-11-13: Tier B writes the file too (`engine/+bms_engine/run_job.m`), for a job that
  names the telemetry entry.

## 1 (2026-11-11, step S1)

- First written specification of today's format: `README.md` and the machine-readable `columns.yaml` (the column
  kinds, the four header layouts of today's writers, the columns the oracle needs).
- No writer or reader changes; every recorded file keeps its bytes.
