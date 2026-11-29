# job/1: the closed-loop job (`job.json`)

## 한국어 요약

job/1은 폐루프(Tier B) 실행 하나를 MATLAB에 넘기는 `job.json` 형식입니다(계약 C05). 커밋 `b6c25e8`의 작성기
`bms_core/tier_b.py:scenario_to_job`과 판독기 `engine/+bms_engine/run_job.m`이 실제로 쓰고 읽는 그대로를 적었고, 코드와
기록된 파일은 한 바이트도 바뀌지 않습니다. 최상위 키는 `id`, `pack`, `dut`, `stimulus`, `faults`, `sim` 여섯 개입니다.
`pack`은 구성 부분(C06: `ns`, `np`, `cell_stage`, `cell_file`, `deviation`, 담당 PHOST)과 초기 상태 부분(C07:
`initial_soc`, `initial_hysteresis_state`, `temperature_c`, 담당 INIT)으로 나누되 키와 바이트는 그대로 둡니다. 오늘 코드는
시나리오의 `pack`과 `stimulus`에 있는 모르는 키를 그대로 넘기고 MATLAB은 무시합니다(DEBT-14). 그래서 스키마는 그 부분만
열어 두고, 테스트가 기록된 모든 job과 커밋된 Tier B 시나리오가 이 문서의 키만 쓰는지 따로 확인합니다. 모르는 키를 MATLAB
전에 거부하는 검사와 CHK-PACK은 S3d에서, 1.1 추가 키는 그 뒤에 들어옵니다(지금은 초안). 한 job에 결함을 여러 개, 특히 키
구성이 다른 결함(예: offset과 noise)을 넣는 경우는 MATLAB에서 시험된 적이 없고 실패할 가능성이 큽니다(`faults` 절).

2026-11-13 추가: `dut`에 선택 키 `reset_entry`, `telemetry_entry`가 생겼습니다. 펌웨어가 초기화 진입점이나 텔레메트리
진입점을 정의할 때만 들어가며, 그렇지 않은 job은 전과 바이트가 같습니다.

2026-11-14 추가: `dut`에 선택 키 `command_entry`, `report_entry`가, `stimulus`에 선택 키 `commands`(팩 바깥에서 들어오는
명령의 시간표)가 생겼습니다. 명령 진입점이 없는 DUT에는 명령이 전달되지 않으며, 이 키들이 없는 job은 전과 바이트가
같습니다.

2026-11-16 추가: `pack`에 선택 키 `thermal`(팩의 열 모델)이 생겼습니다. 시나리오에는 선택 사항(셀 배치, 간격, 냉각,
DUT가 받을 온도)을 적고, 작성기가 그것을 엔진이 읽는 숫자(셀 열용량, 셀마다의 주변 열저항, 셀 사이 열저항, 그룹 사이
열 경로)로 바꿔 job에 씁니다. 셀 표는 온도에 따라 달라지지 않으므로 열 모델은 온도만 바꿉니다. 숫자는 배치 노출
모델이라는 가정에서 나온 것이고 실측 팩과 비교한 적이 없습니다. 이 키가 없는 job은 전과 바이트가 같습니다.

2026-11-17 추가: `pack`에 선택 키 `initial_fets`(실행을 시작할 때 두 FET의 상태, `on` 또는 `off`)와 `startup_s`(FET을 꺼
둔 채 시작하는 팩이 스스로 연결을 마치는 기한, 초)가 생겼습니다. `off`이면 엔진은 첫 틱에 두 FET을 열어 둔 채 시작해서,
DUT가 FET을 켜기 전에는 전류가 흐르지 않습니다. `startup_s`는 엔진이 읽지 않고 판정기만 읽습니다. 작성기는 `off`일 때만
두 키를 쓰므로, 이 키가 없는 job은 전과 바이트가 같습니다.

2026-11-18 추가: `pack`에 선택 키 `responses`(팩의 응답 규칙 목록)가 생겼습니다. 팩 밖에서 온 명령이나 팩 자체의 조건
(임계값과 지속 시간) 뒤에 두 FET이 어떤 상태가 되는지와 그 기한을 사용자가 선언한 것입니다. 엔진은 읽지 않고 판정기만
읽습니다. 시나리오에 규칙이 있을 때만 쓰므로, 이 키가 없는 job은 전과 바이트가 같습니다.

2026-11-24 추가: `pack`에 선택 키 `body_diode`(바디 다이오드 한계)가 생겼습니다. 충전 FET과 방전 FET이 back-to-back으로
직렬인 팩에서, 한쪽만 꺼진 채 반대 방향 전류가 꺼진 FET의 바디 다이오드로 흐를 때 그 전력(순방향 전압 × 전류)이 넘으면
안 되는 값을 사용자가 FET 데이터시트를 보고 선언한 것입니다. 엔진은 읽지 않고 판정기만 읽습니다. 시나리오가 선언할 때만
쓰므로, 이 키가 없는 job은 전과 바이트가 같습니다.

같은 날 `pack`에 선택 키 `regeneration`(스스로 멈추지 않는 충전 전류원, 곧 회생하는 부하)도 생겼습니다. 충전 FET이 꺼져
있을 때 들어오려는 충전 전류는 팩으로 갈 길이 없어 팩 단자의 캐패시턴스를 충전하고, 그 전압이 꺼진 충전 FET에 걸립니다.
단자의 캐패시턴스와 FET이 견디는 드레인-소스 전압을 사용자가 선언한 것입니다. 엔진은 읽지 않고 판정기만 읽으며, 시나리오가
선언할 때만 쓰므로 이 키가 없는 job은 전과 바이트가 같습니다. 2026-11-29부터 `fet_arrangement`가 `parallel`인 job은 이 키를
선언해도 판정하지 않습니다(리드 결정): 경로마다 FET이 하나인 팩에서는 부하의 회생 전류가 방전 경로로 팩에 들어갑니다.

같은 날 `stimulus`에 선택 키 `charger`(전압 설정이 있는 충전기)도 생겼습니다. 이 키가 있으면 요청 전류의 충전(+) 부분은
충전기의 전류 설정이 되고, 충전기는 팩 단자 전압이 `group_voltage_v` × `ns`를 넘지 않게 전류를 줄입니다(CC-CV). 방전(−)
부분은 전처럼 전류원입니다. Python 엔진만 이 충전기를 모델링하며, MATLAB 엔진은 모델링하지 않으므로 이런 job에는
시작되지 않습니다. `pack.regeneration`과 함께 선언할 수 없습니다. 이 키가 없는 job은 전과 바이트가 같습니다.

같은 날 `stimulus.charger`가 실행의 일부 구간에만 있는 충전기도 적을 수 있게 됐습니다(`from_s`, `until_s`, 그리고 그런
충전기 여러 개의 목록). 실행 중에 전원을 손으로 바꾼 실행(부하 → 연결 없음 → 충전기)을 한 번에 돌릴 수 있는 시나리오로
적기 위해서입니다. 충전기가 없는 구간의 충전 요청은 전처럼 전류원입니다. 실행 전체에 있는 충전기는 전과 같은 한 개의
객체로 쓰이므로, 지금 유효한 job은 모두 그대로 유효하고 바이트도 같습니다.

같은 날 `faults`에 한 입력에 대한 결함이 여러 개 있을 때의 뜻을 정했습니다. Python 엔진은 목록 순서대로 겹쳐 적용합니다
(각 결함은 자기 구간에서만, 겹치면 뒤의 것이 이김). 실행 중에 켰다 껐다 다시 켠 NaN 스위치를 시나리오로 적기
위해서입니다. MATLAB 엔진은 입력당 하나만 적용하므로, 한 입력에 결함이 둘 이상인 job은 MATLAB 엔진에는 시작되지
않습니다. 입력당 결함이 하나 이하인 job은 두 엔진 모두 전과 같습니다.

같은 날 `pack`에 선택 키 `board_current_a`(보드 자가 소모 전류)도 생겼습니다. 팩의 전자회로(MCU, 레귤레이터, 게이지)가
셀에서 직접 끌어 쓰는 전류로, 펌웨어가 전원 유지(supply hold)를 잡고 있는 동안 흐르고 FET을 지나지 않습니다. 장기
실행(long run)의 `board_current_a`와 같은 규칙입니다. 숫자 하나 또는 일정(`{t, i_a}`)으로 적습니다. Python 엔진만
모델링하고 MATLAB 엔진에는 이런 job이 시작되지 않습니다. 이 키가 없는 job은 전과 바이트가 같습니다.

## Status and identity

| item | value |
|---|---|
| contract | C05 `bms-sils/job/1`, with the pack-section partitions C06 (configuration) and C07 (initial state) and the job part of C08 (stimulus) |
| status | in force: this text describes the code at `b6c25e8`; nothing in the code enforces the schema yet |
| schema | [`job.schema.json`](job.schema.json) (`$id` `bms-sils/job/1`, JSON Schema 2020-12) |
| file | `<run folder>/job.json`; a job/1 file carries no `schema` key (absent means job/1) |
| producer | LOOP: `bms_core/tier_b.py:scenario_to_job`, written by `run_tier_b` with `json.dumps(job, indent=2)`; the MATLAB tests write job files of the same form (`engine/tests/*.m`, `engine/tests/jobs/smoke_cov_3s4p.json`) |
| consumers | `engine/+bms_engine/run_job.m` (LOOP, with the PACK, SENSE, FLT and DUT-port parts); the Python engine `bms_core/pyengine/loop.py` (RUN, since 2026-11-22; the one engine that reads `stimulus.charger`); ORC and JDG read `pack` and `stimulus` as the run's declared conditions (`oracle/applicability.py:tier_b_conditions`, `tier_b.py:run_conditions_b`, `run_plant_envelope`); EVD copies `pack`, `stimulus` and `faults` into the run record (`scenario.pack`, `scenario.stimulus`, `scenario.faults`); RPT |
| owner | the lead (producer LOOP; partitions: PHOST and INIT) |

Bytes: the writer uses `Path.write_text`, so on Windows the line ends are CRLF. Readers parse JSON; no tool compares
re-serialised text. Recorded and fixture copies keep their bytes (`tests/fixtures/rejudge/.gitattributes`: `* -text`).

Paths in `dut.sources`, `dut.include_dirs` and `pack.cell_file` are relative to the repository root unless they are
absolute (`run_job.m:abs_paths`: a drive letter or a leading `/`).

## Top level

| key | type | writer | reader (`run_job.m`) |
|---|---|---|---|
| `id` | string `JOB-<scenario id>` | always | required; repeated as `result.json` `job_id` |
| `pack` | object (below) | always | required |
| `dut` | object (below) | always | required |
| `stimulus` | object (below) | always | required |
| `faults` | array (below) | always (possibly empty) | optional; absent or empty means no fault |
| `sim` | object `{coverage}` | always | optional; `coverage` absent means false |

The writer writes these six keys and no other; the schema closes the top level.

## `pack`: configuration (C06) and initial state (C07)

The writer starts from `bms_core/tier_b.py:DEFAULT_PACK` (`ns` 3, `np` 4, `cell_stage` null, `initial_soc` 0.5,
`temperature_c` 25.0, every deviation 0) and overlays the scenario's `pack`; it resolves a null stage to
`bms_core.generator_b.default_stage()` (the shipped stage of `engine/plant/shipped_stage.json`) and merges the scenario's
`deviation` over the five zero defaults. Keys and bytes stay as they are; the partitions only name an owner per key.

| key | partition, owner | type | writer default | reader |
|---|---|---|---|---|
| `ns` | C06, PHOST | integer >= 1 | 3 | required |
| `np` | C06, PHOST | integer >= 1 | 4 | required |
| `cell_stage` | C06, PHOST | string (`S0`, or a stage with a plant file `engine/plant/m50t_<stage>.json`) | the shipped stage | optional: absent or empty means `S0`, the built-in datasheet baseline |
| `cell_file` | C06, PHOST | string, a plant file | not written (the scenario may give it; the MATLAB model checks do) | optional: loaded instead of the stage's plant file |
| `deviation` | C06, PHOST | object `{capacity_pct, r0_pct, ocv_pct, rc_pct, tau_pct}`, each a per-cell value in percent | the five keys, 0 | optional, each key optional (0); `rc_pct` (every RC resistance) and `tau_pct` (every RC time constant) must stay > -100 |
| `initial_soc` | C07, INIT | per-cell value, SOC 0..1 | 0.5 | required |
| `initial_hysteresis_state` | C07, INIT | per-cell value in [-1, 1] | not written (the scenario may give it) | optional: absent means the plant file's `hysteresis.initial_state`; on a stage without a hysteresis model the job still runs and `result.json` records `pack_initial_hysteresis_state_ignored: true` and a warning |
| `temperature_c` | C07, INIT | number, degC | 25.0 | required: the fixed cell temperature |
| `initial_fets` | C07, INIT; addition of 2026-11-17 | `on` or `off` | not written unless the scenario says `off` | optional: absent or `on` means the pack is connected in the first tick; `off` means both FETs are open in the first tick (below) |
| `startup_s` | C07, INIT; addition of 2026-11-17 | number >= 0, s | with `initial_fets` `off`: the scenario's value, else 5.0; otherwise not written | not read by `run_job.m`; the judge reads it (below) |
| `responses` | addition of 2026-11-18 | list of response rules (below) | the scenario's rules, checked; not written when it has none | not read by `run_job.m`; the judge reads it (below) |
| `body_diode` | addition of 2026-11-24 | object (below) | the scenario's limit, checked; not written when it declares none | not read by `run_job.m`; the judge reads it (below) |
| `fet_arrangement` | eighth addition of 2026-11-24 | `"series"` or `"parallel"` | the scenario's declaration, checked; not written when it declares none | not read by `run_job.m`; the judge and the picture read it: with `"parallel"` the run names no body diode and gets no CHK-BODY-DIODE, and the writer refuses it together with `body_diode`. `"series"` states the arrangement only |
| `regeneration` | addition of 2026-11-24 | object (below) | the scenario's declaration, checked; not written when it declares none | not read by `run_job.m`; the judge reads it (below), except in a job with `fet_arrangement` `"parallel"` (since 2026-11-29) |
| `board_current_a` | sixth addition of 2026-11-24 | number >= 0, or `{t[], i_a[]}` | the scenario's declaration, checked; not written when it declares none | read by the Python engine, not by `run_job.m` (below) |
| `thermal` | addition of 2026-11-16, PHOST | object (below) | not written unless the scenario asks for the heat model | optional: absent means every cell stays at `temperature_c` |

`temperature_c` has four roles today: the plant temperature (`sim_temperature_k`), the default DUT temperature (when the
stimulus has no temperature profile), the applicability temperature of the oracle, and, through the UI, the region of
the derived DUT configuration. It stays in the initial-state partition: with a thermal model (job/1.1, later) it becomes
the default initial and ambient temperature.

### `pack.initial_fets` and `pack.startup_s`: the state of the FETs at the start (addition of 2026-11-17)

The harness holds each enable of the DUT for one tick before it acts (REQ-ACT-DELAY-01), so the state of the FETs in
the first tick is given by the run, not commanded by the DUT. Without `initial_fets`, or with `on`, the pack is
connected: the requested current flows in the first tick, as in every job before. With `off` both FETs are open in the
first tick, and no current flows before the DUT has turned a FET on. `run_job.m` gives the two unit delays of the FET
model the initial value 0 for that simulation only: the harness model, its build signature and its cache key are the
ones of the job without the key, and the next job on the same harness starts as its own key says
(`engine/tests/test_initial_fets.m`). `result.json` then holds `pack_initial_fets` `off`.

`startup_s` belongs to the same start condition and is read by the judge only: a pack that starts with its FETs off
connects by itself, and `startup_s` is the time by which it has. `bms_core/oracle/applicability.py:tier_b_conditions`
reads both keys from the job, and `bms_core/oracle/reference_model.py` judges with them: an enable that is still off
is not compared before the first turn-on of the DUT, at most until the deadline, and CHK-STARTUP-CONNECT says whether
the pack connected in time. The writer (`scenario_to_job`) refuses a state that is neither `on` nor `off`, a deadline
that is no number >= 0 and a deadline for a pack that does not start `off` (the run ends as CHK-SCENARIO
SCENARIO_INVALID before MATLAB); for `on` it writes neither key, so that job is the job of a scenario without them.

### `pack.responses`: the response rules of the pack (addition of 2026-11-18)

What a pack does after a command from outside (a shutdown request, a charger) or at a condition of its own (below a
voltage for a time, as a gauge IC shuts down) is no row of the requirement set, and it differs from one gauge IC and
one firmware to the next. The person who runs the pack declares it as rules; the job carries them for the judge, as
it carries `startup_s`. `run_job.m` does not read them.

| key | type | meaning |
|---|---|---|
| `id` | string of lower-case letters, digits and hyphens | a short name of the rule, unique in the list |
| `when.command`, `when.value` | a command name of `stimulus.commands`, a number | the trigger is the tick in which the command takes the value |
| `when.signal`, `when.operator`, `when.threshold`, `when.for_s` | a DUT input (`max_group_voltage_v`, `min_group_voltage_v`, `pack_current_a`, `temperature_c`), `>=` or `<=`, a number, seconds >= 0 | the trigger is the tick in which the input has been beyond the threshold for `for_s` without a break (at least one tick) |
| `then.charge_enable`, `then.discharge_enable` | `on` or `off` | the state of the enable after the answer; an enable the rule does not name is not its business |
| `then.shut_down` | `true` | the pack stops working with this answer (both enables `off`): from then on only the enables are judged |
| `within_s` | seconds >= 0 | the time after the trigger by which the pack has answered |

A rule has either a command or a signal as its trigger. The writer (`scenario_to_job`, with
`bms_core/oracle/responses.py:response_rules`) checks the rules and writes them in this one form: `when.value` is
always there (default 1), `when.for_s` too (default 0), and an unquoted YAML `on` / `off` (which YAML reads as true /
false) becomes the string. Rules it cannot use end the run as CHK-SCENARIO SCENARIO_INVALID before MATLAB. Judging:
`bms_core/oracle/applicability.py:tier_b_conditions` reads the rules from the job; a command whose value a rule
names does not end the judged part of the run, CHK-PACK-RESPONSE judges each answer, and the reference trace expects
what the rules say of the enables (`docs/pack_responses.md`).

### `pack.body_diode`: the body diode limit of a back-to-back FET pair (addition of 2026-11-24)

A pack whose charge FET and discharge FET are in series, back to back, has a state no row of the requirement set
describes: one FET is off, the other one on, and the current in the direction the open FET does not block passes it
through its body diode (a discharge after an overvoltage trip, a charge after an undervoltage trip). Whether the FET
takes that is in its data sheet. The person who runs the pack declares the limit; the job carries it for the judge,
as it carries `startup_s` and `responses`. `run_job.m` does not read it. A pack whose FETs are not back to back
declares nothing and gets no check.

| key | type | meaning |
|---|---|---|
| `forward_voltage_v` | number above 0, at most 5, V | the forward voltage of the body diode (source-drain diode of the FET data sheet) |
| `max_power_w` | number above 0, W | the largest power a body diode may dissipate |
| `for_s` | seconds >= 0 | for how long the power may be above the limit; 0: for no tick |

The writer (`scenario_to_job`, with `bms_core/oracle/body_diode.py:body_diode_limit`) checks the three values and
writes them in this one form (`for_s` is always there, default 0). A limit it cannot use ends the run as CHK-SCENARIO
SCENARIO_INVALID before MATLAB. Judging: `bms_core/oracle/applicability.py:tier_b_conditions` reads the limit from
the job, and CHK-BODY-DIODE says whether the power in a body diode (the forward voltage times the pack current of the
ticks in which one FET was off, the other on and the current flowed in the direction the open FET does not block)
stayed within it (`docs/body_diode_check.md`). The pack model has no diode: the forward voltage is the declared
number, and neither the heat of a FET nor the voltage drop at the load is simulated.

### `pack.regeneration`: a source of charge current that does not stop by itself (addition of 2026-11-24)

When the charge FET is off, a current in the charge direction has no way into the pack. A charger then holds its
voltage and its current falls to zero. A load that regenerates goes on: its current charges the capacitance at the
pack terminals, and the voltage there, which lies across the open charge FET, climbs with dV/dt = I / C. The pack
model has no bus and simulates nothing of it. The person who runs the pack declares that the source of this run
does not stop by itself, with the two numbers an estimate needs; the job carries them for the judge. `run_job.m`
does not read them. A run with a charger declares nothing and gets no check; a job that declares a charger
(`stimulus.charger`, below) cannot declare this key.

| key | type | meaning |
|---|---|---|
| `bus_capacitance_f` | number above 0, at most 10, F | the capacitance between the pack terminals on the load side of the FETs |
| `max_fet_voltage_v` | number above 0, at most 2000, V | the largest voltage the open charge FET takes between drain and source (its data sheet) |

The writer (`scenario_to_job`, with `bms_core/oracle/refused_charge.py:regeneration_limit`) checks the two values. A
declaration it cannot use ends the run as CHK-SCENARIO SCENARIO_INVALID before MATLAB. Judging:
`bms_core/oracle/applicability.py:tier_b_conditions` reads the declaration from the job, and CHK-REFUSED-CHARGE says
whether the scenario asked to charge while the charge FET was off and whether the voltage that the refused current
builds on the declared capacitance stayed within the declared limit (`docs/refused_charge_check.md`). It is an
estimate of the case in which nothing else takes the current: a source with a voltage limit of its own, a brake
resistor or a suppressor diode is not in it.

Since 2026-11-29 (decided by the lead) a job that also declares `fet_arrangement` `"parallel"` gets no
CHK-REFUSED-CHARGE, whatever this key holds: with a path of its own for each direction every path has one FET, the
current a load returns comes back through the discharge path, which does not block it, and the open charge FET
refuses nothing. The writer takes the two keys together as before, and the run folder says that nothing judges
the refused charge and why (`recovery_advice.json`).

### `pack.thermal`: the heat model (addition of 2026-11-16)

Without this key the pack is what it was: every cell at `temperature_c`. With it every cell is one thermal mass that
its own losses heat, with a thermal resistance to the ambient, to its neighbours in its group and to its neighbours
in the next group. The cell tables do not depend on temperature, so the heat model changes temperatures only: no
voltage and no current differs from the run without it (`engine/tests/test_pack_thermal.m`).

A scenario gives the options; the writer (`bms_core/pack_thermal.py:job_thermal_section`, called by
`scenario_to_job`) replaces them by the section below. Options with the model `none` give a job without the key.

| key | in | type | meaning |
|---|---|---|---|
| `thermal_model` | scenario | `none`, `lumped` or `network` | `lumped` asks for the heat model with the numbers of the layout options; `network` with the numbers of a thermal network file |
| `model` | job | `lumped` or `network` | the heat model the engine builds |
| `topology` | both | `square` or `hexagonal` | layout of the cells: series group k is row k (default `square`) |
| `cell_spacing_mm` | both | number 0..50 | gap between the surfaces of two neighbouring cells (default 2) |
| `cooling` | both | `natural` or `forced` | which heat transfer coefficient of `engine/thermal/m50t_thermal.json` holds when none is given |
| `h_w_per_m2k` | both | number 1..500 | heat transfer coefficient to the air; in the job always the number used |
| `ambient_c` | both | number -40..85 | ambient temperature, constant in a run; in the job always a number (default `temperature_c`; with `ambient_profile` its first value) |
| `ambient_profile` | both | `{t: [s...], c: [°C...]}` | the air over the run, linear between the points and held after the last, in place of `ambient_c`; the base plate of the model `network` follows it |
| `temperature_source` | both | `stimulus`, `pack_max`, `pack_min` or `sensor` | what the DUT gets as its temperature: the profile of the stimulus as before, the hottest or the coldest cell, or the temperature sensors (the hottest of them at and above `temperature_split_c`, else the coldest) |
| `sensor_cells` | both | list of `k-j` or `[k, j]` | with `temperature_source` `sensor`: the cells that carry a temperature sensor (model `network`: the temperature sensors of its layout file when absent) |
| `temperature_cells` | job | list of `[k, j]` | with `temperature_source` `sensor`: those cells |
| `temperature_split_c` | job | number | with `temperature_source` `sensor`: the middle of the OT and UT trip thresholds of the DUT configuration (17.5 °C without one) |
| `temperature_sensor` | both | string | model `network` with `temperature_source` `sensor`: the id of a temperature sensor of the network file that sits on a cell |
| `temperature_cell` | job | `[k, j]` | the earlier one-cell form of `temperature_cells`, still read, no longer written |
| `initial_temperature_c` | job | number | the temperature every cell starts at (`temperature_c`) |
| `thermal_mass_j_per_k` | job | number > 0 | thermal mass of one cell |
| `r_ambient_k_per_w` | job | Ns rows of Np numbers > 0 | thermal resistance of every cell to the ambient |
| `r_intercell_k_per_w` | job | number > 0 | thermal resistance between two neighbouring cells of one group |
| `r_intergroup_k_per_w` | job | number > 0 | the same between two neighbouring cells of two groups (the reader takes `r_intercell_k_per_w` when it is absent) |
| `intergroup_paths` | job | list of `[k, a, b]` | a heat path between cell a of group k and cell b of group k + 1 |
| `network_file` | both | path | model `network`: the thermal network file, absolute or relative to the repository root |
| `layout_file` | both | path | model `network`, optional: the layout file the network was computed for, checked by the writer |
| `network_sha256` | job | 64 hex digits | model `network`: the bytes of the thermal network file |
| `layout_sha256` | job | 64 hex digits | model `network`: the layout file the network file names |
| `heat_paths` | job | list of `[k1, j1, k2, j2, r]` | model `network`: a thermal resistance r between cell (k1, j1) and cell (k2, j2), in one group or in any two groups, in the order of the file |
| `r_plate_k_per_w` | job | number > 0 or null | model `network`: the resistance of every cell to the base plate (held at the ambient); null: no plate |
| `parameters_sha256` | job | 64 hex digits | the parameter file the numbers were computed from |
| `assumptions` | job | string | what the numbers are |

The numbers come from a layout exposure model (the docstring of `bms_core/pack_thermal.py`): a stated assumption of
the project, not validated against a measured pack. `intergroup_paths` changes blocks of the harness, so it is part of
the name key and of the build signature of the model; every other value is a variable of the run. `run_job.m` then
also writes the cell temperatures to `plant.csv` (`../../plant_csv/1/`) and `pack_thermal` to `result.json`
(`../../result_json/1/`).

Addition of 2026-11-20, the model `network`: the scenario names a thermal network file of the pack repository's
layout editor (`network_file`, schema `bms-sils/thermal-network/draft`, and optionally its `layout_file`); the
writer (`bms_core/pack_thermal.py:network_job_section`) checks the file for the pack and writes its numbers into the
section: `thermal_mass_j_per_k`, `r_ambient_k_per_w`, `heat_paths`, `r_plate_k_per_w`, with the names and the SHA-256
of the files, `parameters_sha256` and `assumptions` of the file. The layout options (`topology` and the others) are
not read then. The pairs of `heat_paths` and whether there is a plate are part of the name key and of the build
signature of the model (one block "Heat paths", `engine/+bms_engine/build_heat_paths.m`); the resistances are
variables of the run. The resistance the pack library places between neighbours of a group is made 1e9 K/W, so that
every path between cells is one of the file (`engine/tests/test_heat_paths.m`). Also 2026-11-20: with
`temperature_source` `sensor` and `temperature_sensor` the scenario names a temperature sensor of the network file; the
writer checks that it sits on a cell and writes that cell as `temperature_cell`, and the DUT gets the temperature of
that cell (harness builder 0.4.1, block "T cell"). The same day it became the general form: `sensor_cells` (either model)
names the cells that carry a temperature sensor and the job writes them as `temperature_cells` with `temperature_split_c`;
the DUT gets the hottest of them while it is at or above the split and the coldest below it (block "T sensed", harness
builder 0.4.2). The DUT has one temperature input, so this one value serves the over-temperature protection with the
hottest sensor and the under-temperature protection with the coldest; it differs from two separate inputs only when the
sensors lie further apart than the split is from a trip threshold (37.5 K for the M50T set). `ambient_profile` lets the
air change during a run (a controlled temperature source in the harness), for example hot air that makes the pack trip
and cool air that lets it recover. A job of the model `lumped` and a
job without the key keep their bytes. The planned 1.1 keys `pack.options`, `pack.initial_temperature_c`, `stimulus.ambient` and
`sensing.temperature_source` stay a draft: when the pack becomes a plugin (step S3), this section is what moves there.

### Per-cell values and the shape rule

A per-cell value (`initial_soc`, `initial_hysteresis_state`, each `deviation` key) is one number for every cell or Ns
rows of Np numbers: row k is series group k (plant.csv `v_group_<k>`), column j the parallel position. Today five
readers apply different rules to other shapes (DEBT-13, gap G15):

- `run_job.m:expand_pack` (PACK): a scalar, else `reshape(v, ns, np)` in MATLAB column order. A per-group list of Ns
  numbers fails unless Np = 1; a flat list of Ns x Np numbers is read column by column; a transposed Np x Ns matrix is
  read without an error and lands on the wrong cells.
- `bms_core/oracle/plant_validity.py:_cell_rows` (ORC): a scalar; Ns x Np rows; a per-group list cycled over Ns; a flat
  list of Ns x Np numbers in MATLAB column order. `group_initial_socs` cycles a per-group list over Ns and reads a flat
  list as one value per group.
- `bms_core/oracle/applicability.py:_values` (ORC): the sorted distinct finite numbers, whatever the shape.
- `app/streamlit_app.py:_as_matrix` and `_group_socs` (INIT names in the app): a scalar, a per-group list of exactly Ns
  numbers, or Ns x Np rows; the UI writes Ns rows of Np through `_pack_section`.
- `bms_core/generator_b.py:_soc_matrix` (INIT name in GEN's file): per-group values cycled over Ns, written as Ns rows.

The planned INIT rule (M07; `bms_core/initial_state.py` lands with S3d and is used by the job builder from S7) accepts a
scalar, a per-group list of exactly Ns numbers (the job builder writes it as Ns rows of Np) or Ns rows of Np numbers,
passes canonical input unchanged, and refuses before MATLAB a transposed matrix, a flat list of Ns x Np numbers, any
other length, an SOC outside [0, 1] or not finite, and a hysteresis state outside [-1, 1].
[`../../testvectors/initial_state_shapes.json`](../../testvectors/initial_state_shapes.json) holds the cases with the
INIT decision and what each of today's readers does; `tests/python/test_contracts.py` runs the Python readers on every
case and checks the MATLAB rule against the text of `expand_pack`.

## `dut`

| key | type | notes |
|---|---|---|
| `entry` | string | the closed loop drives `bms_dut_step_v2` only; the Tier B pre-flight refuses any other entry before MATLAB starts (CHK-DUT DUT_INTERFACE) |
| `sources` | array of strings, at least one | C sources |
| `include_dirs` | array of strings | include folders |
| `params` | object `{thresholds[12], delays[12]}` | DUT slot order of interface v2; `run_job.m` casts thresholds to float32 and delays (ticks) to uint32 |
| `reset_entry` | string, optional | addition of 2026-11-13: the reset entry the sources define (`bms_dut_reset_v2`, `dut/interface/bms_dut_v2_reset.h`); the engine calls it when the simulation starts |
| `telemetry_entry` | string, optional | addition of 2026-11-13: the telemetry entry the sources define (`bms_dut_telemetry_v2`, `dut/interface/bms_dut_v2_telemetry.h`); the engine calls it after every step and writes `telemetry.csv` |

| `command_entry` | string, optional | addition of 2026-11-14: the command entry the sources define (`bms_dut_command_v2`, `dut/interface/bms_dut_v2_command.h`); the engine hands the DUT the command values of every tick before its step and writes `commands.csv` |
| `report_entry` | string, optional | addition of 2026-11-14: the report entry the sources define (`bms_dut_report_v2`, `dut/interface/bms_dut_v2_report.h`); the engine asks the DUT after every step and writes `report.csv` |

The optional keys are written by `run_tier_b` from the record of the host compile check, and only when the sources
define the entry. A job of a DUT without them has no such key and keeps the bytes it had before. They are part of the
DUT key of the harness (`build_harness.m`), so the same sources with and without them use different harness models.

`dut.params` is DUT data: MATLAB receives it as `dut_thresholds` and `dut_delays`, and the judge never reads it, except
that `tier_b.py:run_plant_envelope` passes the whole job to the plant validity evaluation today (DEBT-04, removed in S6).

These rules hold for every job that reaches MATLAB. `run_tier_b` writes `job.json` before it acts on the DUT
pre-flight, so the folder of a run refused before MATLAB starts (CHK-DUT) may hold a `job.json` with an empty entry or
source list; no recorded job has one.

### `stimulus.bus_lost`: the host MCU does not reach its IC (seventh addition of 2026-11-24)

A pack with a host MCU and an IC that measures and protects (a gauge IC) has a bus between the two. `bus_lost` lists
the times in which that bus is lost: `[{"from_s": 8.0, "until_s": 12.0}, {"from_s": 20.0}]`. A time holds from the
first tick at or after `from_s` to the last tick before `until_s`, and to the end of the run when `until_s` is left
out, as a breakpoint of a profile does. The times may be in any order and may overlap: the bus is lost in a tick that
lies in one of them.

In such a tick every bus transfer of the firmware fails (no acknowledge), a read and a write alike, so no command of
the firmware reaches the IC. The model of the IC goes on: its measurement stays valid, it protects and its FET pins
follow its own decisions. That is the difference to a measurement that is not valid (a `nan_dropout` fault on every
input), where the IC cannot protect.

The Python engine does it through the optional fault entry of the DUT, `void bms_dut_bus_lost_v2(int32_t lost)`
(`dut/interface/bms_dut_v2_bus.h`): it calls the entry before the entries of the first tick of a time and of the
first tick after it. The job names no entry for it; the engine looks for the entry in the DLL. The platform's virtual
gauge defines it, so the shipped gauge IC + host MCU example and team firmware behind an adapter that builds with the
virtual gauge have it. For a DUT without the entry the run ends with an engine error that says so. The MATLAB engine
is not given a job with this key. The result names the entry and the number of ticks with the bus lost
(`kernel.bus_lost`). No requirement of the requirement set covers a lost bus, so no check judges the reaction.

### `pack.board_current_a`: what the board of the pack draws from its cells (sixth addition of 2026-11-24)

The electronics of a pack (the MCU, its regulator, the gauge) are supplied by the cells and draw a small current
whatever the FETs do. That current empties a pack nobody uses, and the low-voltage cut of a firmware is there for it:
after an under-voltage trip has opened the discharge FET the board still draws, the cells fall on, and the firmware
lets go of its supply. A long run has had this current from the start (`board_current_a` of a long-run profile,
`docs/long_run.md`); with the key a closed-loop run has it too, **by the same rule**:

- it is drawn from the cells while the firmware holds its supply: the supply hold the firmware reported in the tick
  before (telemetry `fw_supply_hold`; a firmware without the telemetry entry, or one that does not report the value,
  holds its supply always). It holds in the first tick;
- it does not pass the FETs: the current of the FET path of a tick is what the request and the enables of the tick
  before give, as without the key, and the **pack current**, what leaves the cells, is that current less the board
  current;
- the firmware is given the pack current.

`plant.csv` keeps its columns: `i_pack_a` is the pack current and `i_cmd_a` the current of the FET path. Without
the key the two hold the same number, as before.

The value is one number (A, at or above 0) or a schedule `{t[], i_a[]}`, held from each breakpoint as every profile
of a job. The schedule is there because the board current of a run that goes on can be changed by hand
(`docs/live_run.md`, "The board current"), and such a run is recorded with it.

The writer (`scenario_to_job`, with `bms_core/oracle/board.py:board_current`) checks the value and writes the key
only when the scenario declares it. **An engine that does not draw it refuses the job:** the Python engine draws it
(`bms_core/pyengine/board.py`), `run_job.m` does not, and `run_tier_b` does not start MATLAB for a job with the key
(`engine_refusal`; CHK-ENGINE SIMULATION_ERROR with a sentence that names `--adapter python`).

Judging: the declaration is recorded with the conditions of the run (`board_current_a`). With it the pack current
is no longer the current through the FETs, so the checks that ask about a FET (CHK-PHYS-CUTOFF and CHK-PHYS-RESUME,
CHK-REACTION-BUDGET, CHK-BODY-DIODE) read the FET path `i_cmd_a`, and the checks about the cells (the validity of
the cell model, an outcome bound) read the pack current `i_pack_a` (`bms_core/tier_b.py:judge_tier_b_full`). No
check is added. With a charger (`stimulus.charger`) the voltage limit is worked out for the current of the FET path;
the cells get the board current less, so the terminals sit a little under the setting.

## `stimulus` (C08)

The writer copies the scenario's `stimulus` and sets `ts_s` (the requirement set's tick) and `mode` `plant` when they are
absent; it refuses a scenario without `stop_time_s` and a `temperature` without `t` and `c`.

| key | type | notes |
|---|---|---|
| `ts_s` | number > 0 | tick period; the tick grid is `0 : ts_s : stop_time_s` |
| `stop_time_s` | number >= 0 | end of the run |
| `mode` | `plant` or `synthetic` | `run_job.m` treats every value other than `plant` as synthetic |
| `request` | `{t[], i_a[]}` | plant mode: requested pack current in A, +charge; zero-order hold from each breakpoint, the first value before the first breakpoint (`run_job.m:hold_profile`; mirrored by `oracle/applicability.py:hold_schedule`) |
| `synthetic` | `{t[], vmax[], vmin[], i[], temp[]}` | synthetic mode: the four DUT inputs, zero-order hold; the pack is still simulated with a zero request |
| `temperature` | `{t[], c[]}` | optional: what the DUT's temperature sensor reports (zero-order hold); the plant stays at `pack.temperature_c` |
| `charger` | `{group_voltage_v, cutoff_a}`, or with `from_s` / `until_s`, or a list of such objects | optional, third addition of 2026-11-24: a charger with a voltage setting (below); fourth addition: a charger for a part of the run, and several one after the other. Plant mode only; read by the Python engine, not by `run_job.m` |
| `bus_lost` | `[{from_s, until_s}]` | optional, seventh addition of 2026-11-24: the times in which the bus between the host MCU and its IC is lost (below). `until_s` left out: to the end of the run. Only the Python engine, and only for a DUT with the bus fault entry |

| `commands` | `{t[], values{<name>[]}}` | optional, addition of 2026-11-14: what reaches the pack from outside (zero-order hold, as `request`). `<name>` is one of the sixteen values of the command entry (`bms_core.dut_build.COMMAND_NAMES`), with one number per breakpoint of `t`. A command the job does not name has its default. Read only for a DUT with the command entry (`dut.command_entry`); `scenario_to_job` refuses an unknown name, lists of unequal length and a `t` that is not ascending |

Each profile's lists are non-empty and of equal length (`hold_profile` asserts it). A single number is read as a
one-element list by both readers; every recorded job holds lists.

### `stimulus.charger`: a charger with a voltage setting (third addition of 2026-11-24)

Without the key the positive part of `request` is a current source: the engine gives that current, through the charge
FET, whatever the pack voltage is. With it, the positive part of `request` is the **current setting of a charger**
that also holds a voltage, constant current first and constant voltage after (CC-CV). The negative part of `request`
stays a current source: a load draws its current whatever the pack voltage is.

| key | type | meaning |
|---|---|---|
| `group_voltage_v` | number above 0, at most 10, V | the voltage setting of the charger per series group; the charger holds `group_voltage_v` x `pack.ns` at the pack terminals |
| `cutoff_a` | number >= 0, A, optional | once the current of the charger in its voltage-limited phase is at or below this value the charger stops, until the request has been 0 and rises again (a new charge); absent: it goes on holding its voltage |
| `from_s` | number >= 0, s, optional | fourth addition of 2026-11-24: the charger is there from the first tick whose time is at or after this value; absent: from the first tick |
| `until_s` | number above `from_s`, s, optional | fourth addition of 2026-11-24: the charger is there in the ticks before this time; absent: to the end of the run |

**A charger for a part of the run (fourth addition of 2026-11-24).** The key holds one object, as above, or a list
of objects in the order of time. An object without `from_s` and `until_s` is a charger of the whole run. With them
the charger is there in the ticks `from_s <= t < until_s`, placed on the tick grid as every profile of the job is
(the first tick at or after a breakpoint), so a breakpoint of `request` and a charger with the same time fall on the
same tick. The chargers of a list do not overlap, and only the last one may be without `until_s`. Each is a charger
of its own: one that comes later starts a new charge. **In a tick without a charger a charge request is a current
source**, as in a job without the key.

The reason for the addition is a run whose source was changed while it went on (`docs/live_run.md`, "Changing the
source while the run goes on"): a load, then nothing, then a charger. Such a run is recorded as the scenario that
holds these changes, and that scenario needs a charger that begins and ends inside the run. The breakpoints of such
a change lie half a tick before the tick from which the change held (`bms_core/scenarios.py:source_breakpoint_s`):
the time of a tick on the grid is its number times `ts_s` only up to the last bits, and half a tick in front a
breakpoint falls on that tick in a run of any length.

What an engine that models it does in every tick (`bms_core/pyengine/charger.py`, `docs/charger_model.md`): for the
states of the pack at the tick it takes the current at which the voltage at the pack terminals (the sum of the group
voltages) equals the voltage setting, gives the smaller of that current and the request and never less than 0, and
passes it through the charge FET permission of the tick before, as every charge current. While that permission is 0
the charger gives nothing and does not end its charge. The current is held over the tick.

The writer (`scenario_to_job`, with `bms_core/oracle/charger.py:charger_setting`) checks the values and writes the
key in one form, only when the scenario declares it: a charger from the first tick to the end of the run as the one
object without a time (the form of the third addition, whatever way the scenario wrote it), every other declaration
as a list whose objects name `from_s`. It refuses, as CHK-SCENARIO SCENARIO_INVALID before an engine is started: a
declaration it cannot use (a key it does not know, a time below 0, an end that is not after its start, chargers that
overlap or are not in the order of time, an empty list), a charger in a run that is not in the mode `plant`, and a
charger together with `pack.regeneration` (a charger stops by itself when the charge FET refuses its current;
`pack.regeneration` declares a source that does not). The schema states the last two as well.

**An engine that does not model the charger refuses the job; it never runs it as a plain current source.** Today the
Python engine models it and the MATLAB engine does not: `bms_core/tier_b.py:run_tier_b` does not start MATLAB for a
job with the key (`engine_refusal`; the run ends as CHK-ENGINE SIMULATION_ERROR with a sentence that names
`--adapter python`). `run_job.m` itself does not read the key yet, so a job file handed to it by hand is run without
the charger: that refusal comes with the charger of the MATLAB engine.

Judging: the judge records the declaration with the conditions of the run
(`bms_core/oracle/applicability.py:tier_b_conditions`, `charger`) and judges nothing about the charger. The
requested current stays the request (now the current setting); the current that flowed is in `plant.csv`.

## `faults`

Each entry is one sensor fault in the engine form, active while `t0_s <= t < t1_s`:
`{signal: vmax | vmin | i | temp, type: offset | frozen | nan_dropout | quantize | noise, t0_s, t1_s}` plus `value`
(offset; written but unused for frozen and nan_dropout), `step` (quantize; absent means 1) or `sigma` and `seed`
(noise; `rng(seed, 'twister')` over the whole tick grid, seed absent means 0). The writer translates a scenario fault:
signal names to the short names, ticks to seconds, `dropout_nan` to `nan_dropout`; it refuses `intermittent`.
`run_job.m` applies one fault per signal; a later entry for the same signal wins (Tier A composes faults in list order:
a known tier difference, FLT).

**Several faults for one input (fifth addition of 2026-11-24).** The Python engine composes the entries of one input
in the order of the list, as Tier A does: each acts on what the one before it gives, inside its own time
(`t0_s <= t < t1_s`), so outside its time an earlier entry shows through, and where two are active the later one has
the last word (a `nan_dropout` that comes last gives NaN whatever stands before it;
`bms_core/pyengine/faults.py`). The reason is a fault switch of a run that goes on (`docs/live_run.md`, "Fault
switches"): NaN that goes on, off and on again is one `nan_dropout` entry per input for each time it was on,
after the scenario's own faults. `run_job.m` still applies one fault per input, so **a job with more than one entry
for an input is refused for the MATLAB engine** on the Python side, as a job with a charger is
(`bms_core/tier_b.py:engine_refusal`; CHK-ENGINE SIMULATION_ERROR with a sentence that names `--adapter python`).
A job with at most one entry per input, which is every job until then, is run as before by both engines.

Several entries are untested in MATLAB. No recorded job (109 files) and no committed or baseline Tier B scenario (23
files) holds more than one fault, so `run_job.m` (l.196-201) has never read such a list. MATLAB's `jsondecode` returns
entries with the same keys as a struct array, which `run_job.m` uses as it is, but entries with different keys (for
example `offset` {`value`} with `noise` {`sigma`, `seed`} or `quantize` {`step`}) as a cell array, which `run_job.m`
joins with `[faults{:}]`. MATLAB refuses to join structs whose fields differ, so such a job would most likely end as an
engine error (CHK-ENGINE SIMULATION_ERROR, exit 0) instead of a run. Not verified, because S1 runs no MATLAB: step S3
(with MATLAB) runs one job with an `offset` and a `noise` entry; if it fails, the lead decides between a fix in FLT and
LOOP and a refusal in the key check of S3d.

## Unknown keys today, and what S3d changes

Today nothing refuses an unknown key: `ScenarioSpec.from_dict` drops unknown top-level scenario keys,
`scenario_to_job` passes unknown `pack` and `stimulus` keys (and keys inside `deviation` and the profiles) through, and
`run_job.m` ignores them (DEBT-14). The schema therefore leaves exactly those objects open and closes the objects the
writer builds itself (the top level, `dut`, `dut.params`, every fault entry, `sim`). The test checks separately that
every recorded job and every job built from a committed Tier B scenario uses only the keys of this page.

From S3d a Python key check before MATLAB refuses an unknown or misspelt key in every section, whether or not the job
carries a `schema` key, with the reserved check CHK-PACK (reason codes PACK_CONTRACT and CONTRACT_VERSION, exit 2 in
`run-b` and `suite-b`; `../../check_registry.yaml`). No committed scenario or recorded job uses another key, so none
changes.

## Planned minor version 1.1 (draft, not in force)

Additive, each key written only when used, so every job/1 file keeps its bytes (design section 3.3, C05):
`schema: "bms-sils/job/1.1"` (present only when a 1.1 key is present); `pack.plugin {id, version}` (absent: the
reference plugin `m50t_rc2h`); `pack.options {...}` (validated against the plugin manifest, `../../pack_plugin/1/`);
`pack.initial_temperature_c` (scalar or Ns x Np); `stimulus.ambient {t, c}`; `sensing {temperature_source}` (after
decision ARCH-15); `pack_source {root, plugin, version, tree_sha256, override: true}` (local override only);
`faults[].target` and the fault types of fault/2. A 1.1 section that the engine or the plugin cannot honour is refused
before MATLAB, never ignored.

## Tests

`tests/python/test_contracts.py`: the schema is a valid JSON Schema; it accepts every `job.json` of
`tests/fixtures/rejudge`, of the closed-loop baseline (`tests/fixtures/closed_loop_baseline`), of `evidence/2026-11-06`
and `engine/tests/jobs/smoke_cov_3s4p.json`, and the job that today's `scenario_to_job` builds from every committed
Tier B scenario; every one of them uses only the keys of this page; the profile lengths agree; the shape-rule vectors
match today's readers.
