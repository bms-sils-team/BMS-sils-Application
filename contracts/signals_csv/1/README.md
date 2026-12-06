# signals_csv/1: what the DUT saw and did (`signals.csv`)

## 한국어 요약

`signals.csv`는 DUT가 틱마다 본 입력과 낸 출력의 기록입니다(계약 C14, 오늘 형식 그대로). Tier B는 MATLAB
`run_job.m`이, Tier A는 `bms_core/cli.py:_write_signals_csv`가 씁니다. 열 이름과 순서, 값의 종류는
[`columns.yaml`](columns.yaml)에 기계가 읽는 형태로 있습니다. 판정기(`SignalLog.from_csv`)는 열을 이름으로 읽고,
`t`, `status`, `charge_enable`, `discharge_enable`, `fault_mask`만 반드시 있어야 합니다. 두 작성기의 차이 세 가지
(Tier B는 float32 변환 전의 값, Tier A는 float32로 반올림한 값, v1 DUT는 열이 적음)는 계속 받아들여야 합니다. 팩
플러그인은 이 파일을 바꾸지 않습니다.

1.1(2026-11-13, 추가 사항): DUT가 텔레메트리 진입점을 가지면 같은 실행 폴더에 `telemetry.csv`가 함께 생깁니다.
펌웨어가 가진 값(전압, 전류, 온도, SOC, 상태, 전원 유지)을 틱마다 적은 파일이고, 열 규칙은
[`telemetry_columns.yaml`](telemetry_columns.yaml)에 있습니다. 판정기는 이 파일을 읽지 않으며, `signals.csv`는
그대로입니다. Tier A와 Tier B(폐루프)가 모두 씁니다.

1.2(2026-11-14, 추가 사항): DUT가 명령 진입점이나 보고 진입점을 가지면 호스트 실행(Tier A) 폴더에
`commands.csv`(플랫폼이 틱마다 준 명령 16칸)와 `report.csv`(펌웨어가 틱마다 내보낸 보고 16칸)가 생깁니다. 열 규칙은
[`commands_columns.yaml`](commands_columns.yaml)과 [`report_columns.yaml`](report_columns.yaml)에 있습니다. 판정기는
이 파일들의 값을 판정하지 않습니다. 폐루프(Tier B)도 같은 파일을 씁니다(2026-11-14).

## Status and identity

| item | value |
|---|---|
| contract | C14 `bms-sils/signals-csv/1` |
| status | in force (today's format, unchanged); no version marker in the file |
| rules | [`columns.yaml`](columns.yaml) (machine-readable) |
| producers | LOOP in Tier B: `engine/+bms_engine/run_job.m` l.240-260 (MATLAB `writetable`); since 2026-11-22 also the Python engine in Tier B, RUN: `bms_core/pyengine/loop.py` (chosen by name only, the same columns and format); DUT in Tier A: `bms_core/cli.py:_write_signals_csv` from `bms_core/harness_a/dll_runner.py:run_sequence` |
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

## Part 1.1 (additive): `telemetry.csv`, what the firmware has

A DUT can export the optional telemetry entry `bms_dut_telemetry_v2` (`dut/interface/bms_dut_v2_telemetry.h`,
`docs/dut_interface.md`). A run of such a DUT has a second file next to `signals.csv`:

- `telemetry.csv`: one row per row of `signals.csv`, with the same `t`, and the eight values the firmware hands
  out after that tick. The columns, in the order of the entry, are in
  [`telemetry_columns.yaml`](telemetry_columns.yaml): `fw_max_group_voltage_v`, `fw_min_group_voltage_v`,
  `fw_pack_current_a`, `fw_temperature_c`, `fw_soc_pct`, `fw_status`, `fw_supply_hold`, `fw_spare`.
- A value the firmware does not have is written `nan`.
- The file is run information. The oracle does not read it, no check depends on it, and it never changes a
  verdict. The run plot draws its values over the DUT inputs of `signals.csv`.
- A run of a DUT without the entry has no such file. `signals.csv` itself is unchanged by this part: the same
  columns, the same four layouts.
- The run record names the file in `artifacts.telemetry_csv`.
- Producers: Tier A (`bms_core/cli.py:_write_telemetry_csv`) and, since the closed-loop change of 2026-11-13,
  Tier B (`engine/+bms_engine/run_job.m`, MATLAB `writetable`, line ends CRLF on Windows, a missing value written
  `NaN`) for a job that names the telemetry entry (`job.dut.telemetry_entry`).

## Part 1.2 (additive): `commands.csv` and `report.csv`, what reaches the pack and what it sends out

A DUT can export two more optional entries (`docs/dut_interface.md`, "Commands and reports"): the command entry
`bms_dut_command_v2` (`dut/interface/bms_dut_v2_command.h`) and the report entry `bms_dut_report_v2`
(`dut/interface/bms_dut_v2_report.h`). A host run (Tier A) of such a DUT has one file for each entry it exports,
next to `signals.csv`:

- `commands.csv`: one row per row of `signals.csv`, with the same `t`, and the sixteen values the platform gave the
  DUT before that tick. They come from the `commands` of the scenario's segments (`contracts/scenario/1`); a value
  no segment sets has its default. Columns in [`commands_columns.yaml`](commands_columns.yaml), `cmd_charge_request`
  to `cmd_spare_15`.
- `report.csv`: one row per row of `signals.csv`, with the same `t`, and the sixteen values the firmware sent out
  after that tick. Columns in [`report_columns.yaml`](report_columns.yaml), `rpt_charge_voltage_v` to `rpt_spare_15`.
- A slot without a value, and a value the firmware does not have, is written `nan`.
- Both files are run information: no check judges their values. The run plot draws them.
- A run of a DUT without the entry has no such file. `signals.csv` and `telemetry.csv` are unchanged by this part.
- The run record names the files in `artifacts.commands_csv` and `artifacts.report_csv`.
- Producers: Tier A (`bms_core/cli.py`) and, since the closed-loop change of 2026-11-14, Tier B
  (`engine/+bms_engine/run_job.m`, MATLAB `writetable`, line ends CRLF on Windows, a missing value written `NaN`)
  for a job that names the entry (`job.dut.command_entry`, `job.dut.report_entry`). In Tier B the commands come from
  the schedule `job.stimulus.commands`.
- One reader besides the plot: the judging of a run looks into `commands.csv` for the first tick at which a command
  leaves its default, because it judges the ticks before it only (`CHK-COMMAND-RESPONSE`), apart from CHK-BODY-DIODE
  and CHK-REFUSED-CHARGE, which judge the whole run (since 2026-12-05). It reads no other value.

## Tests

`tests/python/test_contracts.py` checks every `signals.csv` next to a recorded job (`tests/fixtures/rejudge`, the
closed-loop baseline, `evidence/2026-11-06`) and the replay fixtures: the header is one of the four layouts, every row
has every column, `t` is on the grid of the job's `ts_s`, every value has its kind, the Tier B row count equals the
`ticks` of result.json, and `SignalLog.from_csv` needs exactly the required columns.

`tests/python/test_dut_telemetry.py` checks part 1.1: the header the Tier A writer writes is the layout of
`telemetry_columns.yaml`, the rows follow the grid of `signals.csv`, and a DUT without the entry gets no file.

`tests/python/test_dut_commands.py` checks part 1.2 in the same way against `commands_columns.yaml` and
`report_columns.yaml`.
