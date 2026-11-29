# scenario/1: the scenario record (ScenarioSpec YAML) and the evidence key

## 한국어 요약

시나리오 파일(`scenarios/**/*.yaml`)의 형식과 증거 키를 적은 계약 C04입니다(C08 자극 중 시나리오 쪽 포함). 커밋
`b6c25e8`의 `bms_core/scenarios.py:ScenarioSpec`이 읽고 쓰는 그대로를 적었고, 코드와 파일은 한 바이트도 바뀌지 않습니다.
최상위 키는 필수인 `id`, `tier`, `verifies`, `expect`와 선택인 `title`, `notes`, `version`, `segments`, `faults`,
`generator`, 그리고 Tier B의 `pack`, `stimulus`입니다. `pack`과 `stimulus`의 키는 job/1(C06·C07·C08)과 같습니다. 증거
키는 (요구사항 세트 id, 시나리오 id, 시나리오 SHA-256)이고, SHA-256은 파일 바이트가 아니라 읽은 레코드(`to_dict`)의
JSON으로 계산하므로 줄바꿈, YAML 서식, 기본값을 적었는지 여부와 상관없습니다. 오늘 판독기는 모르는 최상위 키를 아무
메시지 없이 버립니다(DEBT-14). 스키마는 최상위와 `segments`·`faults` 항목을 닫아 두고, 테스트가 커밋된 시나리오
499개(`scenarios/` 479개, 기준선 추가 시나리오 9개, `tests/fixtures/generated_b_s5`의 S5 사본 11개; 2026-11-30 전에는
490개)가 모두 스키마를 지키고 문서의 키만 쓰는지 확인합니다.
2026-11-14 추가: Tier A 구간에 선택 키 `commands`(팩 바깥에서 들어오는 명령)를 적을 수 있습니다. 명령 진입점이
있는 DUT에만 전달되며, 이 키가 없는 시나리오의 증거 키는 그대로입니다.
2026-11-17 추가: Tier B `pack`에 선택 키 `initial_fets`(시작할 때 FET의 상태)와 `startup_s`(FET을 꺼 둔 채 시작하는
팩의 연결 기한)를 적을 수 있습니다. 이 키가 없는 시나리오는 전과 같고 증거 키도 그대로입니다.
2026-11-18 추가: Tier B `pack`에 선택 키 `responses`(팩의 응답 규칙: 명령이나 조건 뒤의 FET 상태와 기한)를 적을 수
있습니다. 이 키가 없는 시나리오는 전과 같고 증거 키도 그대로입니다.

## Status and identity

| item | value |
|---|---|
| contract | C04 `bms-sils/scenario/1` (the scenario record and its evidence key), with the scenario part of C08 (stimulus) |
| status | in force: this text describes the code at `b6c25e8`; the code enforces part of it (section "What the code enforces today") |
| schema | [`scenario.schema.json`](scenario.schema.json) (`$id` `bms-sils/scenario/1`, JSON Schema 2020-12, applied to the parsed YAML) |
| files | `scenarios/**/*.yaml`: 481 at `b6c25e8` (`generated/REQSET-M50T-3S4P-V0` 174, `generated/REQSET-M50T-3S4P-SAFETY-V0` 174, `generated/REQSET-POC-ILLUSTRATIVE` 118, `generated_b/REQSET-M50T-3S4P-V0` 11, `examples` 4); the 9 extra scenarios of the closed-loop baseline, `tests/fixtures/closed_loop_baseline/scenarios/`. Since 2026-11-30 `generated_b/REQSET-M50T-3S4P-V0` holds the 9 scenarios generated on the shipped cell stage S7 (479 files under `scenarios/`), and the 11 generated on S5 are kept as byte copies in `tests/fixtures/generated_b_s5/` |
| reader | `ScenarioSpec.load` (YAML through `yaml.safe_load`, or JSON) and `ScenarioSpec.from_dict` |
| writers | `ScenarioSpec.save`: the generators through the commands `generate` (Tier A, `scenarios/generated/<reqset id>/`) and `generate-b` (Tier B, `scenarios/generated_b/<reqset id>/`); the hand-written examples (`scenarios/examples/`); the app builds scenarios in memory and writes no scenario file |
| consumers | RUN (suites and runs); the DUT Tier A runner through `scenarios.realise_tier_a` (segments, faults); LOOP through `tier_b.scenario_to_job` (pack, stimulus, faults into job/1); JDG (`verifies`, `expect`); EVD (the evidence key in run records and suite results); SAF (`safety_rollup.read_evidence`, SR-14); the report (run matching); the compare tools |
| owner | the lead (SCN; GEN writes most files) |

## Top-level fields

| key | type | required | when absent | meaning |
|---|---|---|---|---|
| `id` | string `SCN-...` | yes | - | the scenario id; the generators also use it as the file name |
| `tier` | `A` or `B` | yes | - | `A`: the DUT DLL is stepped with the tick array of `segments`; `B`: the closed loop in MATLAB with `pack` and `stimulus` |
| `verifies` | list of requirement ids | yes | - | the requirement rows the scenario verifies (judging, traceability); the first one resolves the symbolic values of `segments` |
| `expect` | one of the values below | yes | - | the designed outcome class |
| `title` | string | no | `""` | a short title |
| `notes` | string | no | `""` | design notes (the generators explain the design here) |
| `version` | string | no | `"1.0.0"` | the scenario's own version (`1.0.0` in 496 of the 499 committed scenario files, `1.0.1` in 2, `1.1.2` in 1; 487 of 490 before 2026-11-30) |
| `segments` | list of segments | no | `[]` | Tier A stimulus (below); Tier B files hold an empty list |
| `faults` | list of faults | no | `[]` | sensor faults in the scenario form (below) |
| `generator` | object | no | `{}` | provenance (below); part of the evidence key |
| `pack` | object | no | `{}` | Tier B only: the pack section of the job, keys of job/1 C06 and C07 ([`../../job/1/README.md`](../../job/1/README.md)) |
| `stimulus` | object | no | `{}` | Tier B only: the stimulus of the job, keys of job/1 C08 |

## `expect`

The designed outcome decides which INCONCLUSIVE results of a check count as designed (`bms_core/evidence/suite.py`:
`DESIGNED_INCONCLUSIVE`, `DESIGNED_INCONCLUSIVE_KEPT`, `reconcile`, `designed_outcome_met`). A designed result becomes
PASS with the reason code NOT_REACHED_BY_DESIGN, except for `out_of_validity`, where it stays INCONCLUSIVE.

| value | designed results | files |
|---|---|---|
| `trip` | none | 280 |
| `no_trip` | CONDITION_NEVER_MET on CHK-COND-REACHED, CHK-PHYS-CUTOFF and CHK-REACTION-BUDGET | 115 |
| `trip_latched` | CONDITION_NEVER_MET on CHK-RECOVERY-COND and NOT_REQUESTED on CHK-PHYS-RESUME (the trip stays latched) | 9 |
| `trip_if_observable` | CONDITION_NEVER_MET on CHK-COND-REACHED and CHK-REACTION-BUDGET (the faulted sensor may never show the condition) | 16 |
| `cycles` | none (several trip and recovery cycles) | 16 |
| `fail_safe` | FAILSAFE_BEFORE_CONDITION on CHK-COND-REACHED and CHK-REACTION-BUDGET | 45 |
| `no_fail_safe` | CONDITION_NEVER_MET on CHK-FS-ON-INVALID | 6 |
| `bound_holds` | none (a Tier B outcome bound) | 2 |
| `out_of_validity` | PLANT_OUT_OF_VALIDITY on CHK-PLANT-VALIDITY and CHK-OUTCOME-BOUND, kept INCONCLUSIVE; the run record's `results.designed_outcome_met` says whether it happened | 1 |

The reader accepts any string; a value outside this list makes no result designed, like `trip`.

## `segments` (Tier A)

Each entry is `{ticks, values}`: `ticks` consecutive ticks (an integer; 1 to 120 in the files) with constant `values`,
a map from a DUT input to a value. The inputs are `max_group_voltage_v`, `min_group_voltage_v`, `pack_current_a` and
`temperature_c` (`scenarios.SIGNALS`); an input left out is `nominal` (3.70 V, 3.70 V, 0 A, 25 degC,
`scenarios.NOMINAL`). A value is a number or a symbol that `resolve_value` turns into a float32-exact number against
the first verified requirement:

- `nominal`; `nan`, `inf`, `-inf`;
- `thr` (the trip threshold), `thr+1ulp` (one float32 step into the tripping side), `thr-1ulp` (one step on the
  non-tripping side), `thr+<x>` and `thr-<x>` (the threshold plus or minus the number x);
- `rec` (the recovery threshold), `rec+1ulp` (one step into the recovering side), `rec-1ulp`, `rec+<x>`, `rec-<x>`.

The files write the symbols in lower case; the reader also folds case and trims spaces. `realise_tier_a` builds the
(N, 4) tick array from the segments in order and then applies the faults.

A segment may also carry `commands` (addition of 2026-11-14): a map from a command name to a number, what reaches the
pack from outside during the segment. The names are the sixteen values of the optional command entry of the DUT
(`dut/interface/bms_dut_v2_command.h`, `bms_core.dut_build.COMMAND_NAMES`): `charge_request`, `discharge_request`,
`shutdown_request`, `charger_present`, `button`, `fault_reset`, `heartbeat`, `heater_request`, `fan_request`,
`balancing_request` and `spare_10` to `spare_15`. A command a segment leaves out has its default in that segment (the
system allows charging and discharging, asks for nothing else and is heard); it is not carried over from the segment
before. `commands_from_segments` (`bms_core/harness_a/dll_runner.py`) builds the (N, 16) table the DUT is given, tick
by tick, before each step. A DUT without the command entry ignores it. No generated scenario has this key.

## `faults` (scenario form)

Each entry is one sensor fault on one DUT input, active on the ticks `t0_tick <= k < t1_tick`:

| key | type | when absent | meaning |
|---|---|---|---|
| `type` | `offset`, `noise`, `frozen`, `dropout_nan`, `quantize`, `intermittent` | required | the fault kind |
| `signal` | one of the four DUT inputs | required | the faulted input |
| `t0_tick`, `t1_tick` | integer | required | first tick, and the tick after the last one |
| `value` | number | `0.0` | offset amount, noise sigma, quantisation step, or the offset of an intermittent fault |
| `seed` | integer | `0` | the noise seed |
| `period_ticks` | integer | `0` (read as 1) | the period of an intermittent fault |
| `duty` | number | `0.5` | the faulted share of an intermittent period |

Tier A (`realise_tier_a`, in list order): `offset` adds `value`; `noise` adds normal noise of sigma `value` from
`numpy.random.default_rng(seed)`; `frozen` holds the value of the tick before `t0_tick`; `dropout_nan` writes NaN;
`quantize` rounds to multiples of `value`; `intermittent` adds `value` during the first round(period x duty) ticks of
every period. Tier B (`tier_b.scenario_to_job`) writes each entry in the engine form of job/1: ticks times `ts_s` to
seconds, the short input names, `dropout_nan` as `nan_dropout`, the noise `value` as `sigma`; it refuses
`intermittent`. The noise draws differ between the tiers (numpy in Tier A, MATLAB `rng(seed, 'twister')` in Tier B).
The generators write all eight keys.

## `generator`

Provenance of a generated scenario, part of the evidence key: `family` (Tier A: COMB, CYCLE, FS, INT, REC, SENS, THR,
TIM; Tier B: CL), `variant`, `seed` (integer), `generator_version` (`0.1.0` in the Tier A sets; `0.3.3` in
`generated_b` since 2026-11-30 and `0.3.2` in the copies of `tests/fixtures/generated_b_s5`, the set as it was until
then; absent in the 4 examples and the 9 baseline extras) and, in `generated_b`, `plant` (`stage`, `source`,
`capacity_ah` of the plant file the design used). The reader keeps the object as it is, so a further key would enter
the evidence key as well.

## `pack` and `stimulus` (Tier B)

Addition of 2026-11-16: `pack.thermal` holds the options of the heat model of the pack (job/1, section
`pack.thermal`); a scenario without it runs with every cell at `temperature_c`, as before. Addition of 2026-11-20:
with `thermal_model: network` it names a thermal network file of the pack repository (`network_file`, optionally
`layout_file`) instead of the layout options; the path is part of the scenario and so of its evidence key. With it,
`temperature_source: sensor` and `temperature_sensor: <id>` give the firmware the temperature of the cell that
temperature sensor of the layout file sits on. With either heat model, `sensor_cells` names the cells that carry a
temperature sensor (the firmware gets the hottest of them for over-temperature and the coldest for under-temperature),
and `ambient_profile` lets the air change during the run.

Addition of 2026-11-17: `pack.initial_fets` (`on` | `off`) and `pack.startup_s` (seconds) hold the state of the FETs
when the run starts and, for a pack that starts with its FETs off, the time by which it has connected by itself
(job/1, section `pack.initial_fets` and `pack.startup_s`). A scenario without them, or with `initial_fets: on`, runs
and is judged with a pack that is connected from the first tick, as before. A Tier A scenario has no pack section:
there the same two values are conditions declared for the run (`--initial-fets`, `--startup-s`), and such a run puts
a lead-in of nominal input in front of the scenario (`bms_core/scenarios.py:with_lead_in`), which is no part of the
scenario record or of its evidence key.

Addition of 2026-11-18: `pack.responses` holds the response rules of the pack, a list of `{id, when, then, within_s}`
(job/1, section `pack.responses`): what its enables do, and by when, after a command from outside or at a pack
condition. A scenario without them is run and judged as before: up to its first command, and recorded after it. A
Tier A scenario has no pack section: there the rules are conditions declared for the run (`--responses FILE`).

Addition of 2026-11-24: `stimulus.charger` (`group_voltage_v`, optional `cutoff_a`) declares a charger with a voltage
setting (job/1, section `stimulus.charger`): the positive part of the request is then the current setting of a
charger that goes from constant current to constant voltage. A scenario without it charges with the requested
current as it is, as before. `bms_core/scenarios.py:charge_scenario` makes such a scenario from settings
(`generator.family` `CHARGE`, `variant` `cc-cv`), and `load_scenario` takes a charger for the charge part of a load
profile. Only the Python engine runs such a scenario.

Second addition of 2026-11-24: a charger can be there for a part of the run (`from_s`, `until_s`), and
`stimulus.charger` can hold a list of such chargers (job/1, fourth addition of 2026-11-24). It is how a run whose
source was changed while it went on is written down: `bms_core/scenarios.py:with_source_changes` gives the scenario
that holds the changes (the request, the chargers and the command `charger_present` from each change on), with a
title and notes that say it was changed by hand. Its run in one piece gives the logs of the changed run.

Third addition of 2026-11-24: the same function (`with_changes`) also writes down the fault switches of a run that
went on: HOST LOST, BUTTON and SHUTDOWN REQ as breakpoints of `stimulus.commands` (the forced value while the switch
was on, the scenario's own value again from the tick it went off), NaN as one `dropout_nan` fault per input
(`max_group_voltage_v`, `min_group_voltage_v`, `pack_current_a`, `temperature_c`) for each time it was on, after
the scenario's own faults. A Tier B scenario can therefore hold several faults for one input; the Python engine
composes them in the order of the list (job/1, fifth addition of 2026-11-24), and the MATLAB engine is not given
such a job.

Fourth addition of 2026-11-24: `pack.board_current_a` (one number, A, or a schedule `{t, i_a}`) declares what the
board of the pack draws from its own cells while the firmware holds its supply (job/1, section
`pack.board_current_a`). A scenario without it is run as before. `with_changes` writes a board current that was
changed while a run went on into the scenario as a schedule. Only the Python engine runs such a scenario.

Fifth addition of 2026-11-24: `stimulus.bus_lost` (a list of `{from_s, until_s}` objects) declares the times in which
the bus between the host MCU and its IC is lost: every bus transfer of the firmware fails and the model of the IC goes
on (job/1, section `stimulus.bus_lost`). It needs a DUT with the bus fault entry (`dut/interface/bms_dut_v2_bus.h`;
the platform's virtual gauge has it) and the Python engine. A scenario without it is run as before. `with_changes`
writes the times the switch COM BUS LOST was on while a run went on into this key.

The same keys and meanings as the pack section (C06 configuration, C07 initial state) and the stimulus (C08) of job/1:
[`../../job/1/README.md`](../../job/1/README.md). `scenario_to_job` fills what a scenario leaves out (the pack defaults
of `tier_b.DEFAULT_PACK`, `stimulus.ts_s` from the requirement set, `stimulus.mode` `plant`) and passes unknown keys
through (DEBT-14). An empty `pack` or `stimulus` is left out of the evidence key, so Tier A keys stay as they were.

A Tier B scenario gives commands through `stimulus.commands` (addition of 2026-11-14): `{t: [...], values: {<command
name>: [...]}}`, a schedule held from each breakpoint to the next, with the names of the command entry (the same
sixteen as in a Tier A segment). `scenario_to_job` checks it and writes it into the job; the closed loop gives it to a
DUT with the command entry.

## The evidence key

(requirement set id, scenario id, scenario SHA-256), where the SHA-256 is
`hashlib.sha256(json.dumps(spec.to_dict(), sort_keys=True).encode("utf-8")).hexdigest()` and `to_dict` is
`dataclasses.asdict` of the record with an empty `pack` and `stimulus` and the empty `commands` of a segment left out
(`ScenarioSpec.to_dict`, `sha256`).
The key is computed from the record as read, every field at its value or its default: a field left out of the file
and the same field written at its default give the same key, and line endings or the YAML layout never change it. A
new optional field must be left out of `to_dict` while it holds its default (design section 3.1, rule R11), or every
key moves. The pack identity is run information next to the key, never part of it (decision ARCH-12).

The key is used by the run records (`scenario.sha256`), the suite results (`scenario_sha256`), `safety_rollup`
(SR-14), `tools/regression/compare_suites.py`, `tools/regression/compare_closed_loop.py` (must match) and the report's
run matching. `tests/python/test_scenario_hashes.py` pins it for every file, with the SHA-256 of the LF-normalised
bytes (`tests/fixtures/scenario_hashes/MANIFEST.tsv`).

## What the code enforces today

- `from_dict` needs `id`, `tier`, `verifies` and `expect` (KeyError otherwise); a segment or fault entry with an
  unknown key raises TypeError (dataclass constructors); unknown top-level keys are dropped without a message
  (DEBT-14; a strict `from_dict` comes with S7); values are not type-checked when read.
- The schema closes the top level and the segment and fault entries; `generator`, `pack` and `stimulus` stay open, and
  the test checks their keys separately (the `pack` and `stimulus` keys against job/1).

## Bytes

`ScenarioSpec.save` writes `yaml.safe_dump(to_dict(), sort_keys=False, allow_unicode=True)` through
`Path.write_text`, so on Windows the working copy gets CRLF (LF from S7). The repository's `.gitattributes` stores the
files with LF; the baseline fixture keeps its 9 copies as they were recorded (LF, `-text`).

## Tests

`tests/python/test_contracts.py`: the schema is a valid JSON Schema; every committed scenario file validates against
it; `generator` uses only the keys of this page, `pack` and `stimulus` only the keys of job/1; the reader loads every
file and the record survives `to_dict` and `from_dict` with the same SHA-256; the input names, fault kinds and
`expect` values of the schema equal the code's lists. `tests/python/test_scenario_hashes.py` pins the evidence keys.
