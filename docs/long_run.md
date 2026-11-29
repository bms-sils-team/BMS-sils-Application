# Long runs in the host runner

A long run steps the firmware through hours or days of simulated time, one tick after the other, and writes down
what the firmware did. It is the third step of the decision of the team lead of 2026-11-13, after the self power
cut of the SMBus example and the commands and reports. Code: [`bms_core/long_run.py`](../bms_core/long_run.py),
command `python -m bms_core long-run`.

## 한국어 요약

- **무엇인가**: 호스트 실행기에서 몇 시간에서 며칠 분량의 시뮬레이션 시간을 돌리는 모드입니다. 펌웨어는 **모든 틱**에서
  실행됩니다. 건너뛰는 틱은 없습니다.
- **왜 필요한가**: 아무도 쓰지 않는 팩이 보드 전류로 며칠에 걸쳐 방전되는 것처럼 느린 상황은 짧은 시나리오로는 볼 수
  없습니다. 펌웨어가 평소에 만나지 않는 상태까지 가 보는 실행입니다.
- **로그는 듬성듬성 남깁니다**: 기록 주기(기본 60초)마다 한 줄, 그리고 이벤트 앞뒤(기본 5초)의 모든 틱입니다.
  이벤트는 펌웨어 출력(FET 허가, 고장 마스크, 스텝 상태, 전원 유지 핀, 상태 워드, 고장 출력, 전원 모드)이나 명령이
  바뀐 틱입니다. 이벤트 목록은 `events.csv`에 따로 남습니다.
- **팩은 Simscape 가상 팩이 아닙니다**. 준정적 계산입니다: 직렬 그룹마다 팩 전류를 적산해 SOC를 구하고, 그룹 전압은
  단계(stage) 표의 개방 전압에 셀 전류 × 옴 저항을 더한 값입니다. RC 동특성, 히스테리시스, 열 모델, 그룹 안의 셀
  편차는 없습니다. 폐루프(Tier B) 실행을 대신하지 않습니다.
- **셀 표는 전 구간을 그대로 씁니다**. 출하 단계 S7의 엄격 검증 구간은 SOC 0.30~0.50(25 °C)뿐이고, 예제는 그 밖(5 %에서
  0.07 %)에서 돕니다. 판정이 없으므로 유효성 게이트는 적용하지 않으며, 기록에 검증 구간과 실행이 지나간 SOC 범위를
  적습니다.
- **표의 끝**: 그룹의 SOC가 0 %(또는 100 %)에 닿으면 그 뒤 전압은 표의 끝값(S7은 2.69 V, S5는 2.54 V)에 고정됩니다. 그래서 작은
  부하로는 그보다 낮은 전압을 기다리는 보호가 걸리지 않습니다. 이 시점은 이벤트 `pack_empty` / `pack_full`과 요약
  문장으로 남습니다.
- **판정하지 않습니다**. 요구사항을 평가하지 않고 PASS / FAIL도 없습니다. 결과는 기록(`long_run.json`), 이벤트 목록,
  로그, 그래프(`long_run.png`)입니다. 실행 폴더 이름도 `RUN-*`가 아니라 `LONG-<날짜>-<번호>`입니다.
- **펌웨어가 돌아오지 않는 경우**: 실행은 별도 프로세스에서 돕니다. 펌웨어가 호출에서 돌아오지 않거나(무한 루프),
  프로세스를 끝내거나(`exit`, `abort`), 예외를 내면(접근 위반) 실행은 DUT 문제로 끝나고, **어느 틱에서 어떤 입력을
  받았을 때였는지**가 기록에 남습니다. 그때까지의 이벤트와 로그는 그대로 남습니다. 종료 코드는 3입니다.
- **예제**(게이지 IC + 호스트 MCU, SMBus): SOC 5 %에서 시작하면 23시간 58분 16.9초 뒤에 호스트가 전원 유지 핀을
  내립니다(898,970틱, 계산 약 16초). SOC 50 %에서 시작하면 10일 2시간 40분 21.4초 뒤입니다(8,772,215틱, 계산 약 3분).
  그 뒤로는 보드 전류가 0이 되어 SOC가 그대로 유지됩니다. 2026-11-30 값이며, 그날 예제의 팩을 출하 단계 S7로
  옮겼습니다(S5였을 때: 19시간 10분 36.7초, 9일 21시간 52분 41.1초).
- **한계**: 앱 화면에는 아직 없고 명령줄로만 실행합니다. 보드 전류는 프로필에 적은 고정값입니다. 온도는 고정이고
  펌웨어 입력으로만 들어갑니다. 실행 한 번에 DUT 하나, 팩 하나입니다.

## What it is and what it is not

| | host run (Tier A) | closed-loop run (Tier B) | long run |
|---|---|---|---|
| firmware | every tick | every tick | every tick |
| pack | none: the scenario gives the measurements | Simscape pack (cells with RC pairs; hysteresis in stage S6) | quasi-static calculation |
| loop closed | no | yes | yes: the FET permissions gate the current of the next tick |
| length | seconds to minutes | seconds to minutes | hours to days |
| log | every tick | every tick | one row per logging period, and every tick around an event |
| judged | yes | yes | **no** |

A long run records what the firmware does. No requirement is evaluated and there is no verdict. It does not
replace a closed-loop run: the pack is a calculation, not the model whose accuracy
[`docs/plant_model_accuracy.md`](plant_model_accuracy.md) describes.

## The pack of a long run

Per series group the pack keeps a state of charge. In every tick:

- the group voltage is the open-circuit voltage of the stage's table at that state of charge plus the cell
  current (pack current / Np, positive while charging) times the ohmic resistance of the table. Between two
  breakpoints the tables are interpolated linearly; beyond their ends they are held;
- the charge of the tick (pack current x tick period) is counted into every group; the state of charge stays
  between 0 and 1.

The tables are those of `engine/plant/m50t_<stage>.json`, interpolated to the pack temperature, read by the
reader the generator uses (`load_stage_plant`). Not in this calculation: the RC pairs (so no relaxation after a
change of current), the hysteresis of stage S6, a thermal model, differences between the cells of a group,
self-discharge. The temperature of the profile is fixed and reaches the firmware as its temperature input.

Two things a reader of a long run has to know about this pack:

- **The ends of the table.** A group that reaches a state of charge of 0 (or 1) is held there while the
  current pushes it further, and its voltage is held at the end of the table. An empty group under a small load therefore does not fall below the
  open-circuit voltage of the table's end (2.69 V for S7, 2.54 V for S5), and a protection that waits for a lower voltage does
  not trip. The run does not hide this: the event list gets `pack_empty` (or `pack_full`) at that tick, and the
  summary says that the voltage is held from there on.
- **Validity.** The strict validity map of a stage ([`docs/plant_model_accuracy.md`](plant_model_accuracy.md))
  is the gate of a judged closed-loop run: outside it such a run is INCONCLUSIVE. A long run judges nothing
  and applies no gate; it uses the tables over their whole range. For the shipped stage S7 the map validates
  the states of charge 0.30 to 0.50 at 25 degC only, and the example below runs between 0.05 and 0.0007. The
  record names the map (`pack_model.stage_validity`), says that no gate was applied (`pack_model.validity_gate`)
  and gives the range of the state of charge the run covered (`pack_model.soc_range`).

## One tick

The order is that of the closed loop:

1. The commands of the tick are given to a DUT with the command entry.
2. The pack current is the requested current through the FET permissions **of the tick before** (the one-tick
   actuator delay of `REQ-ACT-DELAY-01`): a charge request needs the charge permission, a discharge request the
   discharge permission. The current of the board is subtracted while the firmware holds its supply (telemetry
   value `supply_hold` of the tick before; a DUT without that value is taken to hold it).
3. The group voltages follow from that current and the states of charge.
4. The DUT is called: the step with the highest and the lowest group voltage, the pack current and the
   temperature, then the telemetry and the report entries of a DUT that has them. The calls and what the DUT
   finds in its buffers are those of the host runner (`run_sequence`); a test compares the two tick by tick.
5. The charge of the tick is counted.

## The profile

A profile is a YAML file. `id`, `pack` and `duration_s` are required.

| key | meaning | default |
|---|---|---|
| `id`, `title` | name of the run, one line of text | title: empty |
| `pack.ns`, `pack.np` | series groups and cells per group | required |
| `pack.cell_stage` | stage of the cell tables: `S1` to `S7`, or `S0` for the datasheet baseline (a straight line from 2.5 V to 4.2 V); another name is refused | the shipped stage |
| `pack.initial_soc` | one number for all groups, or one number per group (0 .. 1) | required |
| `pack.temperature_c` | pack temperature, -40 .. 85 | 25.0 |
| `duration_s` | simulated time; the run has the ticks 0 : tick period : `duration_s` | required |
| `current` | `{t: [...], i_a: [...]}`: the requested pack current, positive for charge, held from each time on (from the first tick at or after it); 0 A before the first time | 0 A |
| `board_current_a` | current the board draws from the pack while the firmware holds its supply | 0 |
| `commands` | `{t: [...], values: {name: [...]}}`: command values held from each time on, as in a Tier B scenario; the names are those of [`docs/dut_interface.md`](dut_interface.md), "Commands and reports"; a command the profile does not name keeps its default | the defaults of a pack that runs on its own |
| `log.period_s` | time between two rows of the log | 60 |
| `log.event_window_s` | every tick this long before and after an event is logged | 5 |
| `log.max_rows` | upper limit of the rows of the log | 500000 |
| `log.max_events` | upper limit of the rows of the event list | 100000 |
| `stop` | `{signal, equals, after_s}`: end the run `after_s` after the first tick in which the signal has this value. Signals: `status`, `charge_enable`, `discharge_enable`, `fault_mask`, `fw_supply_hold`, `fw_status`, `rpt_fault_pin`, `rpt_power_mode`, `pack_empty`, `pack_full` | none |

The tick period is that of the requirement set (`--reqset`), 0.1 s for the M50T set. An unknown key, a value
out of range, or a log whose rows of the logging period alone exceed `log.max_rows` is refused before
anything runs (exit code 2). A profile that gives commands to a DUT without the command entry runs, and the
record says that no command was given.

## What a run writes

A run gets a new folder `runs/LONG-<day>-<n>` (or under `--out`). It is not a `RUN-*` folder: the report, the
app and the run lists do not show it.

| file | content |
|---|---|
| `long_run.json` | the record: the profile and its SHA-256, the pack model with a sentence that says what it is, the DUT (path, SHA-256, build record status, parameters, requirement set, commit), the run (ticks, simulated time, how it ended), the events (number per signal, the first of each signal), plain sentences (`summary`), `judged: false` |
| `events.csv` | one row per change: time, tick, signal, the value before and after, the group voltages, the pack current and the lowest state of charge of that tick |
| `signals_sparse.csv` | the sparse log: time, tick, highest and lowest group voltage, pack current, temperature, lowest and highest state of charge, status, FET permissions and fault mask of the step; then the telemetry (`fw_*`), the commands (`cmd_*`) and the report (`rpt_*`) of a DUT with these entries; `logged_for_event` is 1 for a row that is there because of an event |
| `long_run.png` | group voltages, pack current, state of charge and the outputs of the firmware over the whole run, with a line at the first change of an output |
| `dut_output.txt` | what the process of the run printed, the DUT's own output included; kept only when there is any. When it passes 4 MB during the run its older part is removed (checked once per simulated hour), so firmware that prints in every tick cannot fill the disk either |

An event is a tick in which one of these differs from the tick before: the status of the step, the charge or
the discharge permission, the fault mask, the supply-hold pin and the status word of the telemetry, the fault
pin and the power mode of the report, a command value, or one of the two marks of the pack model (`pack_empty`,
`pack_full`: a group is at an end of the cell table). `nan` in a file stands for a value the firmware does not
have in that tick (a board that is off sends no report).

A firmware that changes an output in every tick cannot fill the disk: after `log.max_events` rows the event
list stops and the record keeps counting (`events.count`, `events.listed`); the rows around events stop when
`log.max_rows` would be passed (`log.event_rows_dropped`). The first change of every signal is kept in the
record in any case.

How a run ended is `run.end` in the record: `duration` (it reached `duration_s`), `stop_rule`, or
`dut_problem`.

## When the firmware does not come back

The DUT is C code that runs in the process that loads it, and a long run is where firmware reaches states it
does not reach in a short scenario: an error handler that loops forever, a division that traps, a pointer that
is wrong only after a counter wrapped. So the loop runs in a process of its own, and the command watches it,
as the judging commands do with their worker process.

| what the DUT does | how the run ends | reason code |
|---|---|---|
| a call raises (an access violation inside the DUT) | at that tick | `DUT_INTERFACE` |
| the calls of one tick do not return within `--step-time-limit` (default 30 s; they take microseconds) | the process is stopped | `DUT_RUNTIME` |
| the DUT ends the process (`exit`, `abort`, a fatal crash) | with the process | `DUT_RUNTIME` |

In all three cases the record names the tick and what the DUT was given in it (`dut_problem.detail`: tick,
time, highest and lowest group voltage, pack current, temperature), the event list and the log hold what was
logged up to there, and the exit code is 3. When the process is stopped or ends, the ticks between the last
logged row and the problem are not in the log (the record says so in `written_by`). That is at most one
logging period, and the record holds what the DUT was given in the tick itself. A DUT problem is not a
verdict about the logic of the firmware; it says that the firmware could not be run further.

Before the run the DLL is checked like for every host run (build record, interface); a DLL that cannot be
judged gives exit code 3 and no run folder.

## Running it

From the clone root, in PowerShell:

```powershell
$env:PYTHONPATH = (Get-Location).Path
$e = "dut\examples\gauge_host_smbus"
py -3.12 -P -m bms_core long-run $e\long_runs\LONG-EXAMPLE-IDLE-PACK-01.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-params dut\dut_params_v2.json --dll build\gauge_host_smbus\bms_dut_v2.dll
```

The command prints the folder, one line per simulated day, the sentences of the record and where the files
are. Exit codes: 0 the run reached its end or its stop rule, 2 a usage error (profile, parameters), 3 a DUT
problem. Options: `--out <folder>`, `--step-time-limit <seconds>`, and `--allow-unverified-dll` as for `run`.

## The example

[`LONG-EXAMPLE-IDLE-PACK-01.yaml`](../dut/examples/gauge_host_smbus/long_runs/LONG-EXAMPLE-IDLE-PACK-01.yaml) is
the idle pack of the SMBus example ([its README](../dut/examples/gauge_host_smbus/README.md), "Self power cut of
an idle pack"): a 3S4P pack that nobody uses, drained by the 40 mA of its own board.

| start | the supply-hold pin goes low after | lowest group then | ticks run | computing |
|---|---|---|---|---|
| 5 % (the profile) | 23:58:16.9 | 2.699 V at 0.07 % | 898 970 | 16 s |
| 50 % (`initial_soc: 0.50`, `duration_s: 1036800`) | 10 d 02:40:21.4 | 2.699 V at 0.07 % | 8 772 215 | 176 s |

The run goes on for one hour after the cut (`stop.after_s`): the board draws nothing any more and the state
of charge stays where it was. The time from 50 % agrees with the calculation of the example's README
((0.50 - 0.0007) x 19.44 Ah / 0.040 A = 243 h). Measured on 2026-11-30 on the development laptop (18 to 20
microseconds per tick); the simulated times are the same on every computer, the computing times are not.

The table is that of 2026-11-30: the pack of the profile and the table of the example's gauge moved that day
to the cell stage the platform ships, S7. With S5, shipped until then, the two runs took 19:10:36.7 (2.699 V
at 1.05 %, 726 368 ticks, 12 s) and 9 d 21:52:41.1 (8 599 612 ticks, 144 s), measured on 2026-11-14.

## Limits

- Command line only; the app has no page for long runs yet.
- One DUT and one pack per run, with the v2 interface.
- The board current is one fixed number of the profile; what the gauge itself draws after the host is off is
  not modelled.
- The pack is the quasi-static calculation above. Where relaxation, hysteresis or temperature decide what the
  firmware sees, a closed-loop run is the tool. The tables are used outside the validated bins of the stage,
  and a group at the end of the table keeps its voltage (see "The pack of a long run").
- Nothing is judged. A requirement for slow behaviour (for example "the board lets its supply go before the
  lowest cell is below a voltage") would first have to be written and get its check.
