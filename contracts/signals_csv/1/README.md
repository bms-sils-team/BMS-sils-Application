# signals_csv/1: what the DUT saw and did (`signals.csv`)

## 한국어 요약

`signals.csv`는 DUT가 틱마다 본 입력과 낸 출력의 기록입니다(계약 C14, 오늘 형식 그대로). Tier B는 MATLAB
`run_job.m`이, Tier A는 `bms_core/cli.py:_write_signals_csv`가 씁니다. 열 이름과 순서, 값의 종류는
[`columns.yaml`](columns.yaml)에 기계가 읽는 형태로 있습니다. 판정기(`SignalLog.from_csv`)는 열을 이름으로 읽고,
`t`, `status`, `charge_enable`, `discharge_enable`, `fault_mask`만 반드시 있어야 합니다. 두 작성기의 차이 세 가지
(Tier B는 float32 변환 전의 값, Tier A는 float32로 반올림한 값, v1 DUT는 열이 적음)는 계속 받아들여야 합니다. 팩
플러그인은 이 파일을 바꾸지 않습니다.

## Status and identity

| item | value |
|---|---|
| contract | C14 `bms-sils/signals-csv/1` |
| status | in force (today's format, unchanged); no version marker in the file |
| rules | [`columns.yaml`](columns.yaml) (machine-readable) |
| producers | LOOP in Tier B: `engine/+bms_engine/run_job.m` l.240-260 (MATLAB `writetable`); DUT in Tier A: `bms_core/cli.py:_write_signals_csv` from `bms_core/harness_a/dll_runner.py:run_sequence` |
| consumers | ORC (`bms_core/oracle/checks.py:SignalLog.from_csv`, by column name), JDG, RPT, the comparison tools |
| owner | the lead |

## Rules

- Comma-separated text, the first line names the columns, no quoting. Line ends: LF (Tier A) or CRLF (MATLAB on
  Windows); every reader accepts both. Byte comparisons are made on the files as written, never on re-written copies.
- One row per tick: `t[k] = k * ts_s` within 1e-9 (`SignalLog.check_grid`; a log off the grid gives CHK-TICKGRID). In
  Tier B the file has `floor(stop_time_s / ts_s) + 1` rows, the `ticks` of result.json.
- Columns, in the order every writer writes them: `t`; the DUT inputs `max_group_voltage_v`, `min_group_voltage_v`,
  `pack_current_a`, `temperature_c`; `status` (0 on a normal tick, -1 on a fail-safe tick); `trip_cov` .. `trip_ut`
  (0 or 1); `charge_enable`, `discharge_enable` (0 or 1); `fault_mask` (bit c while channel c is tripped, COV 0 .. UT 5;
  bit 31 on an invalid input); `count_cov` .. `count_ut` (the qualification counters, not read by the oracle).
- Required for the reader: `t`, `status`, `charge_enable`, `discharge_enable`, `fault_mask`. A signal or trip column
  that is missing is not an error of the file; the check that needs it is CHK-SIGNAL MISSING_SIGNAL.
- A DUT input that is not a number is written `NaN` (MATLAB) or `nan` (Python); both parse as NaN.

## The producers differ in three ways that consumers must keep accepting

1. Tier B: the input columns are doubles tapped after the sensor-fault injector and before the float32 cast; the DUT
   receives them rounded to float32.
2. Tier A: the input columns are the float32-rounded inputs (`dll_runner.py` l.505) written with `repr`; integers are
   written with `str`.
3. Tier A with a v1 DUT: only the columns the DUT has (three inputs, no `temperature_c`; four channels, no `trip_ot`,
   `trip_ut`, `count_ot`, `count_ut`).

The oracle's replay fixtures `tests/fixtures/spike_s6/signals_*.csv` hold an older v1 layout without the counter
columns; the reader still accepts it. `columns.yaml` lists the four exact header lines (`layouts`).

No pack plugin changes this file: the platform's sensing port (SENSE) and the DUT port write it.

## Tests

`tests/python/test_contracts.py` checks every `signals.csv` next to a recorded job (`tests/fixtures/rejudge`, the
closed-loop baseline, `evidence/2026-11-06`) and the replay fixtures: the header is one of the four layouts, every row
has every column, `t` is on the grid of the job's `ts_s`, every value has its kind, the Tier B row count equals the
`ticks` of result.json, and `SignalLog.from_csv` needs exactly the required columns.
