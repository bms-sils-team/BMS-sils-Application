# result_json/1: the engine facts of a closed-loop run (`result.json`)

## 한국어 요약

`result.json`은 MATLAB `run_job.m`이 실행마다 쓰는 엔진 사실 기록입니다(계약 C16, 오늘 형식 그대로). 판정은 절대 들어
있지 않습니다. 키 목록과 형식은 [`result.schema.json`](result.schema.json)에 있습니다. 판정 게이트가 읽는 셀 사실
(`cell_validity`, `cell_capacity_ah`, `cell_stage`)은 커널이 자기가 읽은 셀 구조체에서 쓰며, 나중에 팩 플러그인이
생겨도 플러그인은 `plant` 블록만 채울 수 있습니다. 2026-11-09(커밋 `90ef9a5`) 이전에 쓰인 결과에는 `error_class`,
`error_reason`, `harness`가 없고, MATLAB의 jsonencode는 원소가 하나인 배열을 값 하나로 쓰므로 스키마가 두 형태를 모두
받습니다.

2026-11-13 추가: job이 선택 진입점을 지정하면 `dut`에 `reset_entry`, `telemetry_entry`가, 텔레메트리 파일을 쓰면
`artifacts`에 `telemetry_csv`가 들어갑니다. 그렇지 않은 실행의 결과는 전과 같습니다.

2026-11-14 추가: 같은 방식으로 `dut`에 `command_entry`, `report_entry`가, `artifacts`에 `commands_csv`, `report_csv`가
들어갑니다.

2026-11-17 추가: job이 `pack.initial_fets: off`이면 `pack_initial_fets: "off"`가 들어갑니다. 두 FET을 열어 둔 채
시작했다는 엔진 사실이며, 그렇지 않은 실행의 결과는 전과 같습니다.

## Status and identity

| item | value |
|---|---|
| contract | C16 `bms-sils/result-json/1` (+1.1 blocks `plant` and `loop` from S3) |
| status | in force (today's format, unchanged); no version marker in the file |
| schema | [`result.schema.json`](result.schema.json) (`$id` `bms-sils/result-json/1`, JSON Schema 2020-12) |
| producer | LOOP: `engine/+bms_engine/run_job.m` (l.63-339), every key; MATLAB never writes a verdict |
| consumers | JDG (`tier_b.py:run_plant_envelope` reads the cell facts for the plant validity gate), EVD (the run record's `engine` block is this file as the adapter returns it), RPT, UI, `bms_core/adapters:normalise_engine_notes`, `tier_b.py:classify_engine_error` |
| owner | the lead |

## Keys

Always: `job_id`, `engine_status` (`ok` or `error`; the adapters' `timeout`, `cancelled` and `not_run` exist only in the
run record), `error` (`""` when ok), `wall_s`; from commit `90ef9a5` (2026-11-09) also `error_class` and `error_reason`
(`""` when ok).

DUT and harness identity, written as soon as they are known (so also on a later error): `dut` {`entry`, `sources`,
`sources_sha256`, and from `90ef9a5` `include_dirs`, `dut_key`, `dut_key_sha256`, `source_files`, `headers`; since
2026-11-13, only when the job names them, `reset_entry` and `telemetry_entry`, and since 2026-11-14 `command_entry` and
`report_entry`, the optional entries the harness calls};
`harness` {`model`, `file`, `sidecar`, `dut_key`, `dut_key_sha256`, `status` built | cached | failed, `built`,
`file_sha256`, `build_s` (when built), `cache_dir`, `cache_limit`, `evicted`, `lock_file`} (from `90ef9a5`).

When the run is ok: `model`, `model_file`, `model_sha256`, `harness_built`; the cell facts `cell_stage`, `cell_source`,
`cell_capacity_ah`, `cell_has_rc`, `cell_n_rc`, `cell_hysteresis_model` and, when they apply, `cell_file`,
`cell_file_sha256`, `cell_source_citation`, `cell_validity`; `pack_library`; `coverage` (when `job.sim.coverage`;
Simulink Coverage of the DUT source, or for a run of the Python engine the block with `tool` `llvm`, addition of
2026-11-22: see CHANGELOG);
`ticks` (the rows of signals.csv), `ts_s`, `stop_time_s`, `solver` {`name` ode23t, `max_step_s` 0.05}, `sim_wall_s`,
`env`, `artifacts` {`signals_csv`, `plant_csv`}.

On an error: `error_identifier`, `error_report` and, when the compiler printed a diagnostic, `error_compiler_line`;
`error_class` is one of `dut_build_failed`, `dut_interface`, `dut_missing_source`, `engine_error` (from the error
identifiers, never from the possibly localised message).

Only when they apply: `warnings` (a JSON array of sentences, also for one) and `pack_initial_hysteresis_state_ignored`
(true).

Only for a job with `pack.initial_fets` `off` (addition of 2026-11-17): `pack_initial_fets` `off`. The run started with
both FETs open, so no current flowed before the DUT had turned a FET on (`../../job/1/README.md`). It is written as
soon as the job is read, so a result of such a job that ended in an error has it too.

Only for a run in pieces (second addition of 2026-11-16; the third argument of `bms_engine.run_job`): `live` {`chunk_s`, `pace`, `pieces`, `stop_time_requested_s`, `stopped_on_request`}; `stop_time_s` is then where the run ended, which a stop request can put before `stimulus.stop_time_s` of the job (`docs/live_run.md`).

Only for a run in pieces of the Python engine that was changed while it went on (second addition of 2026-11-24):
`live.changes`, the list of the changes that were applied, each {`seq` (the number of the request), `tick` (the
first tick of the change), `t_s` (its time), `source` (what asks the pack for current from there on: `kind` `load`,
`charger` or `none`, with `current_a`, and for a charger `group_voltage_v`, optional `cutoff_a` and
`tell_firmware`) or, third addition of 2026-11-24, `switch` (a fault switch that went on or off: `name` `no_data`,
`host_lost`, `button` or `shutdown_request`, and `on`) or, fourth addition of 2026-11-24, `board_current_a` (what
the board of the pack draws from that tick on, A)}. The logs of such a run are those of the scenario that holds
these changes, run in one piece;
`run_tier_b` records the run as that scenario. A request that was refused changed nothing and is not listed
(`docs/live_run.md`, "Changing the source while the run goes on").

Only for a run in which a charger was there, which only the Python engine runs (addition of 2026-11-24):
`kernel.charger` {`model` cc_cv_per_tick, `group_voltage_v`, `voltage_v` (the setting at the pack terminals),
`cutoff_a` (null without one), `ticks` {`current_limited`, `voltage_limited`, `stopped`, `charge_fet_off`},
`first_voltage_limited_s`, `stopped_at_s`}: how the charge current of the run was made (`../../job/1/README.md`,
`docs/charger_model.md`). Run information; no check reads it. That is the form for one charger from the first to the
last tick. For chargers that were there for a part of the run (second addition of 2026-11-24: `stimulus.charger`
with `from_s` / `until_s`, or a source that was changed while the run went on) it is {`model`, `chargers`}, the list
of them in the order of time, each with the same facts and `from_s` (the time of its first tick) and `until_s` (the
time of the first tick after it; null: it was there to the end).

Only for a run with a board current (`pack.board_current_a` of the job, or set while the run went on; fourth
addition of 2026-11-24): `kernel.board` {`ticks` (the ticks in which the board drew: the firmware held its supply),
`charge_ah` (the charge it took from the cells), `until_s` (the time of the last such tick, null when there was
none)}. Run information; no check reads it. In `plant.csv` of such a run `i_pack_a` is what leaves the cells and
`i_cmd_a` the current of the FET path.

Only for a run in which the bus between the host MCU and its IC was lost (`stimulus.bus_lost` of the job, or the
switch COM BUS LOST while the run went on; fifth addition of 2026-11-24): `kernel.bus_lost` {`entry` (the fault entry
of the DUT the engine called, `bms_dut_bus_lost_v2`), `ticks` (the ticks that ran with the bus lost)}. Run
information; no check reads it.

Only for a job with `pack.thermal` (addition of 2026-11-16): `pack_thermal` {`model` lumped, `temperature_source`,
`ambient_c`, `initial_temperature_c`, `cell_temperature_min_c`, `cell_temperature_max_c`, `intergroup_paths` (their
number)}, and `pack_library` then names `bms_thermal_pack_<np>p_rc2h`. They are engine facts of a heat model that was
not compared with a measured pack; no gate reads them.

Each of the 24 closed-loop baseline results of 2026-11-10 holds the 31 keys of a successful run with coverage on and a
stage file loaded. The schema closes the top level: `run_job.m` writes no other key.

## Cell facts belong to the kernel

`cell_validity`, `cell_capacity_ah` and `cell_stage` are the only cell facts the judge reads (the plant validity gate,
`tier_b.py:run_plant_envelope` l.147-163). The kernel writes them from the cell struct it loaded
(`run_job.m` l.284-302). With pack plugins (C26, from S3) a plugin's `facts()` fills only the `plant` block, and the
kernel refuses any other key from it, so no pack code can widen the validity map.

## MATLAB encoding

`jsonencode` writes a one-element array as a single value or object: `dut.sources` is a string when the DUT has one
source, `coverage.files` an object for one file, `cell_validity.map` an object for one bin. Readers normalise both
forms (for example `oracle/plant_validity.py:_dict_list`); the schema accepts both.

Paths: the file holds absolute paths of the machine that ran it (`dut.sources`, `model_file`, `harness.file`,
`cell_file`, ...). Fixtures committed from S1 on replace them with placeholders (`<repo>/...`, `<tmp>/...`,
`<home>/...`; design rule R12); the existing fixtures and `evidence/2026-11-06` keep their bytes.

## Planned minor version 1.1 (draft, not in force)

From S3: `plant` {`plugin` {`id`, `version`, `contract`, `tree_sha256`, `source` released | override, `commit`,
`dirty`}, `library`, `structural_sha256`, `applied` {thermal, layout, initial_temperature, ambient},
`thermal_validity`, `layout_sha256`, `warnings`}, filled by the plugin's `facts()` and the kernel; `loop`
{`builder_version`, `builder_sha256`, `sensing`, `injector`, `actuator`, `dut_port` versions, `job_contract`}. A result
without them means today's reference pack and loop.

## Tests

`tests/python/test_contracts.py`: the schema is a valid JSON Schema and accepts every `result.json` of
`tests/fixtures/rejudge`, of the closed-loop baseline and of `evidence/2026-11-06`; for every successful run next to a
`signals.csv`, `ticks` equals its row count and `ts_s` and `stop_time_s` equal the job's.
