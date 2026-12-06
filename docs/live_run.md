# Load settings, a run until Stop and the picture of the closed loop

A closed-loop run can be made from the settings of a load on page ④ of the app, watched while it runs and ended
with Stop on page ⑤, and looked at as a circuit with its values on pages ⑤ and ⑥ (decisions of the team lead of
2026-11-16; the look of the pages follows a dSPACE test bench: white pages, blue for what can be operated). Code:
`bms_core/scenarios.py` (`load_request`, `load_scenario`, `stopped_at`), `engine/+bms_engine/run_job.m` (the third
argument `live`), `bms_core/adapters/live.py`, `bms_core/tier_b.py` (`run_tier_b(live=, stop=)`),
`bms_core/report/circuit.py` and the pages ④, ⑤ and ⑥ of `app/streamlit_app.py`.

## 한국어 요약

- **부하 설정(④ 화면의 네 번째 탭)**: 부하나 충전기가 팩에 요구하는 전류를 화면에서 정해 폐루프 시나리오를 만듭니다.
  먼저 "무엇이 팩에 전류를 요구하는가"를 고릅니다(2026-11-24 추가): **부하**(전류원) 또는 **충전기(CC-CV)**.
  부하의 모양은 일정, 계단, 구형파, 사인 네 가지이고 방향(방전·충전), 크기, 주파수, 시작 시각을 넣습니다. 사인은 계단으로
  근사합니다(주기당 최대 40개 표본, 주파수는 그대로). 구형파 방전 부하는 주기의 나머지 구간에 제동(회생)을 넣을 수 있고,
  되돌려 주는 전류는 부하 전류의 0~100 %로만 정합니다. 충전기는 충전 전류, 직렬 그룹당 전압(기본 4.20 V, 팩 전압은
  × Ns로 화면에 표시), 시작 시각, 선택 사항인 종료 전류, 그리고 "충전기 연결을 펌웨어에 알림"을 넣습니다. 만든 시나리오는
  이 세션의 선택 목록에만 들어가고 `scenarios/` 아래에는 아무것도 쓰지 않습니다.
- **무엇을 검증하나**: "어떤 보호가 동작할 것으로 기대하는가"를 고릅니다. "없음"이면 이 실행에 적용되는 모든 트립
  요구사항을 검증하고, 트립 조건이 한 번도 생기지 않았거나 생긴 트립이 제때 나오면 통과입니다. 채널 하나를 고르면 그
  채널의 요구사항을 검증하고, 조건이 끝까지 생기지 않으면 통과가 아니라 INCONCLUSIVE입니다. 실행 조건(전류 방향, 온도,
  병렬 수)에 적용되지 않는 요구사항은 검증 목록에서 빼고 화면에 이유를 적습니다.
- **팩 밖에서 오는 명령(2026-11-17 추가)**: 부하 설정 탭의 "Commands from outside the pack"에서 시각·명령·값을 최대 8개
  넣습니다. 명령은 충전 요청, 방전 요청, 셧다운 요청, 충전기 연결, 버튼, 고장 리셋, 하트비트 일곱 가지입니다. 넣지
  않으면 기본값(충전·방전 허용, 하트비트 있음, 나머지 없음)이고 시나리오는 전과 같습니다. 명령 입력 함수가 있는
  DUT(게이지+호스트 예제, 명령을 매핑한 어댑터 펌웨어)에만 전달됩니다. 기본값을 벗어나는 명령이 있는 실행은 그 명령
  전까지만 판정하고 그 뒤는 기록만 합니다(요구사항 세트에 명령에 대한 응답이 정의되어 있지 않기 때문). 충전기는
  "충전기 연결" 명령과 충전 전류 두 가지입니다. 탭에서 "충전기(CC-CV)"를 고르면 전압을 따라가는 충전기가 선언되고
  (Python 엔진만 모델링), "부하"에서 방향을 충전으로 두면 전처럼 전압 제한이 없는 전류원입니다.
- **Stop을 누를 때까지 실행(⑤ 화면)**: "Live"를 켜면(기본값) 시뮬레이션을 구간 단위로 이어 돌립니다. 실행 중에 회로
  그림과 전압·전류 곡선이 갱신되고, Stop을 누르면 그 구간의 끝에서 실행이 끝나며 그때까지가 기록되고 판정됩니다.
  "Stop까지 실행"을 고른 시나리오는 최대 시간(기본 60분)까지 돕니다. 속도는 최대, 실시간, 10배 중에서 고릅니다.
- **⑤ 화면의 두 보기(2026-12-03 추가)**: 설정과 실시간 그림이 한 화면에 이어져 있어 스크롤해야 했던 것을 나눴습니다.
  Live로 Start를 누르면 실행 화면이 열립니다. 위 띠에 실행 이름, 경과 시간과 진행 막대, "← Run settings", Stop이 있고,
  그 아래 왼쪽에 회로 그림과 결함 스위치, 오른쪽에 전원 바꾸기·보드 전류·연결 저항 칸과 변경 표, 맨 아래에 곡선이
  있습니다. 긴 설명은 "How this view works" 접힘에 모았습니다. 설정 화면은 진행 중인 Live 실행이 있으면 맨 위에 한 줄과
  "Live view →" 버튼을 보여 줍니다. 실행이 끝나면 판정과 실행 폴더를 보여 주고, 자세한 결과는 ⑥에 있다고 알려 줍니다. Live를 끈
  실행은 설정 화면에 그대로 있습니다. 페이지를 새로 불러오면 설정 화면부터 열립니다.
- **실행 중에 전원 바꾸기(⑤ 화면, 2026-11-24 추가)**: Python 엔진으로 Live 실행 중이면 그림 오른쪽 칸에서 팩에 전류를
  요구하는 것을 **부하 / 충전기(CC-CV) / 연결 없음**으로 바꿀 수 있습니다. 엔진은 지금 돌고 있는 구간이 끝날 때 요청을
  읽고 다음 틱부터 적용합니다(구간 길이: 최대 속도 2 s, 실시간 0.5 s, 10배 2 s). 팩·게이지·펌웨어의 상태는 그대로
  이어지고 아무것도 다시 시작하지 않습니다. 적용된 변경은 표에 남고, 실행은 "이 변경들을 담은 시나리오"로 저장·판정됩니다.
  그 시나리오를 한 번에 돌리면 로그가 바이트까지 같습니다. MATLAB 엔진 실행과 Live를 끈 실행에는 이 칸이 없고 이유를
  화면에 적습니다.
- **결함 스위치(⑤ 화면, 2026-11-24 추가)**: 그림 바로 아래에 스위치 네 개가 있습니다. **NaN**(측정이 무효: DUT 입력이
  모두 NaN), **HOST LOST**(heartbeat 0), **BUTTON**(button 1), **SHUTDOWN REQ**(shutdown_request 1). 켜짐·꺼짐뿐이고
  값 입력은 없습니다. 전원 바꾸기와 같은 방식으로 다음 구간의 첫 틱부터 적용되고 표에 남습니다. 켜져 있는 동안에는
  시나리오의 자체 일정보다 스위치가 우선하고, 끄면 시나리오의 일정으로 돌아갑니다. 실행은 스위치를 담은 시나리오로
  저장되어(명령은 일정으로, NaN는 입력마다 `dropout_nan` 결함으로) 같은 로그로 다시 돌릴 수 있습니다.
- **펌웨어가 한 일(⑤·⑥ 화면, 2026-11-24 추가)**: 결함 스위치가 켜진 적이 있는 실행에는 "What the firmware did about it" 칸이
  생깁니다(손으로 켰든 시나리오에 적혀 있든 같음). 어떤 스위치가 언제부터였고 그때 팩이 무엇을 하고 있었는지, 그 뒤 바뀐
  것(FET 허용, 보호 램프, 펌웨어의 NO DATA 출력, 팩 상태, 전류 0)과 결함 뒤 경과 시간, 그리고 규칙으로 만든 요약 한 줄을
  보여 줍니다. 아무것도 바뀌지 않았으면 "No reaction so far ..."를 경고색으로 보여 줍니다. 로그에서 읽은 사실만 적고
  판정 낱말은 쓰지 않습니다. 판정은 실행이 끝난 뒤 ⑥의 검사 표입니다.
- **보드 자가 소모 전류(⑤ 화면, 2026-11-24 추가)**: 실행 전에 "Board current [mA]"를 넣으면(기본 0) 팩의 전자회로가 셀에서
  그만큼을 끌어 씁니다. 펌웨어가 전원을 잡고 있는 동안 흐르고 FET을 지나지 않으므로, CUV로 방전 FET이 꺼진 뒤에도 셀
  전압이 계속 내려가다가 펌웨어가 전원을 놓으면 멈춥니다(장기 실행과 같은 규칙). 그림에는 + 레일에서 펌웨어 칸으로
  내려가는 갈래로 표시되고, 실행 중에는 전원 바꾸기 칸에서 값을 바꿀 수 있습니다. Python 엔진만 지원합니다.
- **결과는 한 번에 돌린 것과 같습니다**: 구간으로 나눠 돌린 실행의 `signals.csv`와 `plant.csv`는 같은 작업을 한 번에
  돌린 것과 바이트까지 같습니다. Stop으로 끝난 실행은 "정지 시간이 그 시각인 같은 시나리오"의 실행과 바이트까지
  같고, 실행 폴더의 `job.json`도 그 시나리오로 다시 쓰이므로 `job.json`을 다시 돌리면 같은 로그가 나옵니다
  (`engine/tests/test_live_run.m`, 2026-11-16 통과).
- **회로 보기(⑤, ⑥ 화면)**: 팩(직렬 그룹별 전압과 SOC), 충전 FET, 방전 FET, 부하, 펌웨어(본 값과 트립 채널)를 한
  장에 그립니다. ⑥에서는 끝난 실행을 시간 슬라이더로 되돌려 봅니다. 슬라이더는 FET나 트립이 처음 바뀌는 시각에서
  시작합니다. 오른쪽 칸은 그 순간 팩에 전류를 요구하는 것을 적습니다(2026-11-24): 선언된 충전기는 CC·CV 램프와 설정
  전류·전압 한계, 부하는 요청 전류(회생하는 시나리오면 DRIVE·BRAKE 램프), 충전기 선언이 없는 충전은 "Charge current
  source"와 "no voltage limit". 예전의 "16.8 V set (4.2 V × Ns)"는 실제 제한이 아니어서 뺐습니다. 꺼진 FET의 바디
  다이오드로 전류가 흐르면(2026-11-24) 상태판의 BODY DIODE 램프가 켜지고(전류와 끊김 없이 흐른 시간, ①에서 다이오드를
  선언했으면 전력과 한계), 그 FET에 점선 테두리와 "! body diode 9.82 A · 14.0 s" 표지가 붙습니다. 전력이 선언한 한계를
  넘을 때만 주황색(위험)이고, 선언이 없거나 한계 이내면 팩 상태 색입니다.
- **한계**
  - 실행은 MATLAB이 계산하는 대로 진행됩니다. MATLAB이 뜨고 모델이 준비되는 약 1분 동안은 값이 없습니다(공유
    MATLAB 세션을 쓰면 짧아집니다). MATLAB 엔진의 실행은 도는 중에 부하를 바꿀 수 없습니다(Python 엔진만 가능).
  - 그림의 SOC는 팩 전류를 적산한 값입니다(Np 셀이 전류를 똑같이 나눈다고 봄). 플랜트는 SOC를 기록하지 않습니다.
  - 배선 저항, 프리차지 경로, DC 링크는 팩 모델에 없어서 그림에도 없습니다.
  - 그림과 실시간 화면은 실행 정보입니다. 판정은 실행이 끝난 뒤 로그로 하며, 그림을 읽는 검사는 없습니다.
  - 공유 MATLAB 세션(엔진 어댑터)으로 도는 구간 실행은 2026-11-18에 이 PC에서 확인했습니다. 앱이 부르는 함수
    (`run_tier_b`)로: 정지 요청으로 끝난 실행의 로그가, 기록된 시나리오를 같은 세션에서 한 번에 돌린 것과 바이트까지
    같았습니다. 화면으로: 공유 세션을 켜 둔 채 ④에서 만든 "Stop까지" 부하 실행을 ⑤에서 Live로 돌리고 Stop 버튼으로
    끝냈습니다(각 한 번씩).

## Load settings (page ④)

Page ④ makes a closed-loop (Tier B) scenario from the current that a load or a charger asks of the pack (since
2026-11-29 this form is the page; before, it was its last tab, which the text below still calls "the load tab". The
inputs that shape the curve most stand in one row with the curve under it, the rest behind the fold "More"). Its first choice is "What asks the pack for current?" (2026-11-24, after a sample the lead approved):

- **Load**, a current source: the pack gives the current the load draws, whatever its voltage. This is the tab as it
  was, and the choice it starts with.
- **Charger (CC-CV)**: a charger with a current setting and a voltage setting (below, "A charger").

For a load, `bms_core.scenarios.load_request` turns the settings into the breakpoints of `stimulus.request` (`t`, `i_a`;
+ charge, held from each breakpoint to the next, every time a whole number of ticks):

| shape | settings | request |
|---|---|---|
| constant | current | the current from the start |
| step | current, start | nothing (or the rest current) until the start, then the current |
| square | current, rest current, frequency, part of the period | the period is `1 / frequency` rounded to whole ticks |
| sine | amplitude, mean, frequency | sampled at whole ticks and held, at most 40 samples per period; the frequency is exact |

`load_scenario` makes the scenario: tier B, generator family `LOAD` (so the other tabs leave it selected), no pack
section (a queued run uses the pack of page ①, as every closed-loop run of the app). Nothing is written under
`scenarios/`.

A square load that discharges can brake in the rest of its period ("The drive brakes in the rest of the period and
returns current"): the returned current is typed as a part of the load current, 0 to 100 %, and takes the place of the
rest current. The slider ends at 100 % because a drive returns at most the current it drew, and the scenario is made
with the rule of the builder (`load_scenario(..., regeneration_within_load=True)`). The load stays a current source:
to have a refused regeneration judged, the pack of page ① declares the capacitance at its terminals and the voltage
its charge FET takes (`docs/refused_charge_check.md`).

### A charger

"Charger (CC-CV)" makes a charge scenario with `bms_core.scenarios.charge_scenario` (generator family `CHARGE`):

| field | what it becomes |
|---|---|
| Charge current [A] | the request from the start of the charge: the current setting of the charger. The field starts at 0.5 C of the pack of page ① |
| Voltage per series group [V] | `stimulus.charger.group_voltage_v` (4.20 at first). The page shows the voltage it makes at the terminals of the pack of page ① |
| The charge starts at [s] | the request is 0 until then |
| The charger stops below [A] | `stimulus.charger.cutoff_a`; 0 leaves the key out, and the charger holds its voltage until the run ends |
| Tell the firmware that a charger is connected | on at first: the command `charger_present` is 1 from the start of the charge |

The chart shows the current setting. Where the pack reaches the voltage of the charger is found by the run, not
typed. When the voltage per group is at or above the over-voltage (COV) trip level of the requirement set of the
session, the page warns that a charge that reaches this voltage will end in a COV trip, and what to change: the
voltage, or the requirement set. With REQSET-M50T-3S4P-V0 the default of 4.20 V per group is such a voltage (the
trip comes 4.9 s after the voltage limit begins; with 4.19 V it does not). It is a warning and no refusal: a person
may want exactly that run (`docs/charger_model.md`). The Python engine models the
charger; the MATLAB engine refuses such a run, and page ⑤ says so before a run with the MATLAB engine is queued.

A load whose direction is "charge" is still made by the choice "Load": a current source without a voltage limit, as
before. The picture then names it "Charge current source".

What the run verifies follows from one choice, "Which protection do you expect to act?":

- **none**: every usable trip requirement of the set that applies to the run, with the expectation `no_trip`. The
  run passes when no condition of a trip is met, or every trip that is due comes in time.
- **a channel**: the trip requirements of that channel that apply to the run, with the expectation `trip_latched`
  (a trip is due; a recovery is judged when its condition appears). A run in which the condition is never met is
  INCONCLUSIVE, not a pass.

A requirement that does not apply to the run (the direction of the current, the temperature, the number of
parallel cells: `applicability` of the requirement set, judged by `bms_core/oracle/applicability.py`) is left out
of the list and named on the page with the reason: verifying it would make the run INCONCLUSIVE.

### Commands from outside the pack

Firmware of a pack that listens to its system waits for something from outside before it lets current flow or
changes its state: a charger that is connected, a request of the system controller, the button. The part
"Commands from outside the pack" of the load tab (2026-11-17; since 2026-11-29 inside the fold "More") takes up to eight changes, each a time, a command and
the value it has from then on:

| command | default | meaning of 1 |
|---|---|---|
| `charge_request` | 1 | the system allows charging |
| `discharge_request` | 1 | the system allows discharging |
| `shutdown_request` | 0 | the system asks the pack to shut down |
| `charger_present` | 0 | a charger is connected |
| `button` | 0 | the button of the pack is pressed |
| `fault_reset` | 0 | the system asks the pack to clear its faults |
| `heartbeat` | 1 | the system controller is heard |

`bms_core.scenarios.load_commands` turns the changes into `stimulus.commands` (`t` and one series per command that a
change names, on whole ticks, starting at 0 with the default; a command no change names keeps its default and is
not in the schedule). Without a change the scenario has no schedule and is the one it was before this option. A
change at or after the end of the run, and two changes of one command in the same tick, give no scenario and the
page says why.

- The commands reach a DUT that defines the command entry (`dut/interface/bms_dut_v2_command.h`): the gauge + host
  example, and firmware behind a drafted adapter that maps them (`docs/ai_adapter.md`, rule 12). Another DUT is not
  given them and is judged over the whole run.
- A run with a command that leaves its default is judged on the part before that command and recorded after it
  (`CHK-COMMAND-RESPONSE`, INCONCLUSIVE): the requirement set does not describe the answer to a command.
  `commands.csv`, `telemetry.csv` and the plots of the run show what happened. The checks of the body diode and of a
  refused charge (page ⑤, "Body diodes and regeneration") judge the whole run, the ticks after the command included
  (since 2026-12-05, decided by the lead; `docs/body_diode_check.md`, item 5).
- A charger in a scenario is two things: the command `charger_present`, and a charge current as the request. The
  choice "Charger (CC-CV)" of the tab declares a charger that follows a voltage (`stimulus.charger`, constant current
  and then constant voltage, addition of 2026-11-24, `docs/charger_model.md`) and, with its checkbox, gives the
  command from the start of the charge. A run with that command is judged up to it unless the pack of page ① declares
  how it answers a charger (its response rules). A charge made with the choice "Load" has no such charger: the
  requested current flows while the pack lets it.

## A run until Stop (page ⑤)

With "Live" on (the default) a queued closed-loop run is simulated in pieces:

- `bms_engine.run_job(job, out_dir, live)` with `live = struct("chunk_s", …, "pace", …)` pauses the simulation after
  every piece (R2026a `simulation` object, `step(PauseTime=…)`), appends the ticks of the piece to `live.csv` in the
  run folder and looks for the file `stop.request` there. The simulation is paused, never ended, between two
  pieces: the solver, the plant and the firmware keep their state.
- Stop on page ⑤ writes `stop.request`. The engine then makes the time of the pause the stop time of the simulation,
  which takes its last step there, as a job with that stop time does.
- `run_tier_b` records a run that was ended like this as the run of the same scenario with its stop time there
  (`bms_core.scenarios.stopped_at`): the scenario of the record, `job.json` and the run conditions are those of
  that scenario, and `engine.live` of the record says what the stop time was before (`stop_time_requested_s`) and
  that the run was ended on request.
- "Run until I press Stop" on page ④ gives the scenario a long stop time (60 minutes by default, at most 240): the
  run ends at Stop or there.
- Above the button that queues, page ⑤ lists what the queue will run, from what the page already knows: the pack
  (Ns x Np and the state of charge it starts with), the DUT and whether it is built, the engine, and every selected
  closed-loop scenario with its length; a scenario made with "Run until I press Stop" is named as such, with the
  longest it runs. Notes under the list say what follows from the page itself and nothing else: more than one
  scenario is selected (one run each, in the order of the list), a scenario runs until Stop (with Live off there is
  no Stop, and it runs its whole length), the DUT is not built. "Take out" next to a scenario takes it out of the
  selection; page ④ selects it again. Before this list a scenario of the load tab could only be replaced by adding
  one with the same id, and two runs were queued where one was meant.
- The speed is "as fast as this PC simulates" (pieces of 2 s), real time or 10 times real time
  (`pace`, simulated seconds per second of the clock).
- Cancel is something else: it ends the MATLAB process, and the run is then INCONCLUSIVE (CANCELLED) without logs.

### Two views of page ⑤ (2026-12-03)

Asked for by the lead: the settings and the live picture were one page to scroll. Page ⑤ has two views now.

- **The settings**: what the queue will run, Start, the folds "Body diodes and regeneration" and "Engine and speed",
  the instant check without the pack, and the list of the jobs. While a run in pieces waits or runs, a line at the top
  names it and the button "Live view →" opens its live view.
- **The live view**, which Start of runs in pieces opens: a bar with the run, the simulated time against the longest
  time with a bar of progress, "← Run settings" and Stop; under it the live picture with the strip of fault switches,
  and at its right what the firmware did about a switch, the panels of the source, the board current and the
  connection resistance, and the table of the changes of the run; the curves side by side under both. The longer
  sentences of the view (when a change is taken, how the run is saved, what the switches mean, what the curves show)
  stand in the fold "How this view works" at the bottom. Every input, button and table is the one it was, with its key.
- After the run the live view says how it ended (its verdict, its scenario and its run folder) and that its picture,
  its checks and its record are on page ⑥; "← Run settings" leads back to the settings.
- A run in one piece (Live off) stays on the settings. The view is the session's and the jobs are the app's: a page
  loaded again opens the settings, with the line and the button to the live view of a run that goes on.
- The left panel folds with Streamlit's own mark at its top, which gives the live view the whole width of the screen.

`live.csv` holds, per tick: what the firmware saw and did (`max_group_voltage_v`, `min_group_voltage_v`,
`pack_current_a`, `temperature_c`, `charge_enable`, `discharge_enable`, `fault_mask`), the plant at the tick
(`v_group_<k>`, `i_pack_a`, `i_cmd_a`) and with the heat model `temp_cell_max_c` and `temp_cell_min_c`. It is a view
of the run while it runs; nothing reads it for a verdict.

### Changing the source while the run goes on (2026-11-24)

Decision of the lead of 2026-11-24. A run in pieces of the **Python engine** takes a change of what asks the pack
for current while it goes on: a load, a charger, nothing. Nothing is started again: the pack, the virtual gauge and
the firmware keep their state, so a channel that has tripped stays tripped and the state of charge goes on from
where it was.

- **The request.** The page writes `change.request` into the run folder
  (`bms_core.adapters.live.request_change`): `{"seq": N, "source": {...}}`, with a number that is above that of
  every request before it. A source is one of
  `{"kind": "load", "current_a": A}` (a current source that draws A),
  `{"kind": "charger", "current_a": A, "group_voltage_v": V, "cutoff_a": A, "tell_firmware": true}` (a CC-CV
  charger as `stimulus.charger`, with the current setting A; `cutoff_a` is optional; with `tell_firmware` the
  command `charger_present` is 1 while it is connected) and `{"kind": "none"}`
  (`bms_core.scenarios.source_change`).
- **When it is applied.** Between two pieces, where the engine looks for `stop.request`, it reads the request and
  applies it from the first tick of the next piece. A piece is 2 s of simulated time at full speed, 0.5 s at real
  time and 2 s at 10 times real time (0.2 s on the clock). From that tick on the requested current is that of the
  new source, a charger that was there ends and a new one begins when the source is one, and the command
  `charger_present` is 1 for a charger that tells the firmware and 0 for every other source. What the scenario had
  planned for the request after that tick is gone.
- **The answer.** Every request gets one line in `change.applied` (`read_change_answers`): `accepted`, the `tick`
  from which the change holds and its time, and the source in one form; or, for a request that cannot be applied,
  the `reason` as a sentence. A refused request changes nothing. Refused are: a source that is no source (a current
  that is not above 0, a voltage per group that is not above 0 or is above 10 V, a key the kind does not take), a
  number that is not above the one before, a charger in a run whose pack declares `pack.regeneration`, a charger
  that shall tell a firmware without the command entry, and any change of a run in the mode `synthetic`.
- **The record.** `result.json` lists the changes that were applied (`live.changes`). `run_tier_b` records the run
  as the scenario that holds them (`bms_core.scenarios.with_source_changes`): the request, the chargers with their
  times (`stimulus.charger` as a list, job/1) and the command schedule are those of the run as it ran, the title
  ends with "source changed by hand" and the notes list the changes. `job.json` of the run folder is that
  scenario, and running it in one piece gives the logs of the changed run, byte for byte
  (`tests/python/test_pyengine_source_changes.py`). A Stop after the changes cuts that scenario at the stop time, as
  before.
- **Where a breakpoint of a change lies.** Half a tick before the tick from which the change held (184.55 s for the
  tick at 184.6 s, `source_breakpoint_s`). An engine holds a profile from the first tick whose time is at or after a
  breakpoint, and the time of a tick on the grid of a run is its number times the tick period only up to the last
  bits: the grid is built from both ends of the run, so the same tick has another last bit in a run of another
  length. Half a tick in front, a breakpoint falls on its tick on every grid.
- **Judging.** The run is judged as that scenario, with the rules every scenario has: a requirement whose range a
  new current leaves is judged up to that tick, and a run that gave its firmware a command is judged up to the
  command unless the pack declares the answer (`pack.responses`). The verified requirements stay those the scenario
  was made with, and the judge has no rule for a requirement whose range a run enters after its start. So a
  protection that trips after a change and has no requirement in that list is a mismatch of the reference trace
  (CHK-TRACE-REFMODEL FAIL), also when the firmware did what the requirement set asks. Seen on 2026-11-24: a load
  scenario (it verifies the discharge-side requirements), by hand a charger that holds 4.20 V per group, and the
  over-voltage trip that REQSET-M50T-3S4P-V0 asks for at 4.20 V ended the run as FAIL with "expected 0, logged 1"
  for the COV channel. A scenario that is made as a charge on page ④ verifies the charge-side requirements and has
  no such mismatch.
- **Page ⑤.** Next to the live picture: the choice of the source, its fields (for a charger the current, the voltage
  per series group, an optional cut-off and "Tell the firmware"), the button "Apply from the next tick the engine
  reaches", and the table "Changes of this run" with the source of the scenario and every change a person made. A
  request that waits for the engine is in the table as such, and a refused one shows its reason. The panel is there
  for a run in pieces of the Python engine. A run of the MATLAB engine and a run in one piece say why they have
  none: `run_job.m` does not read the request, and a run in one piece has no place between two pieces.

### Fault switches (2026-11-24)

Decision of the lead of 2026-11-24: right under the picture of a run that goes on, a person switches a fault on or
off. A switch is one or zero; nothing is typed. Offset, frozen, noise and quantize are faults of a scenario: they
are written into its file (`faults`). The form of page ④ that added such faults to every queued run was removed
on 2026-11-24 at the lead's request.

| switch | while it is on |
|---|---|
| NaN | the measurement is not valid (sensing): every DUT input (largest and smallest group voltage, pack current, temperature) is NaN. Behind a virtual gauge IC the gauge then stops answering and the bus calls of the firmware fail |
| COM BUS LOST | the host MCU does not reach its IC (bus): every bus transfer of the firmware fails, a read and a write alike, so no FET command of the firmware arrives. The IC itself goes on: its measurement stays valid, it protects and drives its FETs by its own decisions. Only for a DUT with the bus fault entry (the virtual gauge) |
| HOST LOST | the command `heartbeat` is 0: the system controller is not heard |
| BUTTON | the command `button` is 1: the button of the pack is pressed |
| SHUTDOWN REQ | the command `shutdown_request` is 1: the system asks the pack to shut down |

- **The name.** The first switch was called NO DATA until the lead asked for the concrete name on 2026-11-24
  ("sensing not valid = NaN"). Its key in a request and in the record is still `no_data`. The lamp NO DATA of the
  status board is something else and keeps its name: it is what the firmware reports, not the fault.
- **COM BUS LOST** (the lead, 2026-11-24: "communication error = COM bus lost"). The second fault of an IC, next to
  NaN, and the difference is the point: with NaN the gauge has no valid measurement, cannot protect by it and holds
  both FETs off; with a lost bus the gauge still measures and protects, and the firmware is blind. The engine takes
  the bus away through the fault entry of the DUT (`bms_dut_bus_lost_v2`, `dut/interface/bms_dut_v2_bus.h`,
  `docs/dut_interface.md` "A bus fault"), which the platform's virtual gauge defines. It is refused, with nothing
  changed, for a DUT without that entry (the native example, a DUT with an AFE). Its key is `bus_lost`. The scenario
  of the run as it ran holds the times as `stimulus.bus_lost` (job/1, seventh addition of 2026-11-24), next to the
  times the scenario itself has; switched off, those hold again. The run of that scenario in one piece gives the logs
  of the switched run, byte for byte (`tests/python/test_pyengine_bus_lost.py`). No requirement of the requirement
  set covers a lost bus. The MATLAB engine is not given a scenario with one.
- **The same mechanism as a change of the source.** The page writes `change.request` with
  `{"seq": N, "switch": {"name": "no_data" | "bus_lost" | "host_lost" | "button" | "shutdown_request", "on": true | false}}`; the
  engine applies it from the first tick of the next piece, answers with that tick in `change.applied`, and lists it
  in `live.changes` of the result. A request holds one change: a source or a switch.
- **Priority.** While a switch is on it has the last word over what the scenario says for that command or input,
  and it is applied at the start of the tick, before the firmware runs in it: a scenario whose schedule sets
  `heartbeat` to 1 at a time at which HOST LOST is on still gives 0, and the switch NaN makes an input NaN whatever fault the
  scenario has on an input. Switched off, the scenario's own schedule holds again from that tick, with the value it
  has there, and the scenario's own faults show again.
- **NaN only where it is well defined** (agreed with the lead on 2026-11-24). The strip offers NaN for a DUT that
  reads its measurements itself (the native examples, team firmware without a platform part). For a DUT with a gauge
  IC or an AFE between the cells and its host MCU (the two shipped examples of those structures, team firmware that
  builds with such a platform part; `bms_core/report/circuit.py:dut_ic` reads it from the sources of the job) NaN is
  shown switched off, with the sentence "not for a DUT with a gauge IC or an AFE" and a note under the strip. The
  reason: NaN does not say which measurement of the IC fails or why, and what a gauge IC or an AFE does then would be
  an assumption of the platform, not a function read from the documents of the chip. The fault of such a DUT in the
  strip is COM BUS LOST. This is the page only: a scenario file with a `dropout_nan` fault still loads and runs for
  every DUT, the generated Tier A family with a NaN dropout is unchanged, and the engine still takes the request.
- **Refused, with nothing changed:** a switch that is on already or is not on, a name that is no switch, and one of
  the three commands for a firmware without the command entry.
- **The record.** The scenario of the run as it ran holds the switches (`bms_core.scenarios.with_changes`): the
  commands as breakpoints of `stimulus.commands`, NaN as one `dropout_nan` fault per input for each time it was
  on, after the scenario's own faults. The Python engine composes several faults of one input in the order of the
  list (job/1, fifth addition of 2026-11-24), so the run of that scenario in one piece gives the logs of the
  switched run, byte for byte (`tests/python/test_pyengine_fault_switches.py`). The MATLAB engine applies one fault
  per input and is not given a scenario with more.
- **Page ⑤.** The strip "Switch a fault on or off" under the live picture of a run in pieces of the Python engine:
  five switches in the order of the table above, each with its state and the time since which it is on, and a button
  that switches it. A switch that waits for the engine says so; a refused one shows its reason. The changes are rows
  of "Changes of this run". A switch that cannot reach the DUT of the run is shown switched off with the sentence
  that says why: one of the three commands for a firmware without the command entry ("no command entry in this
  firmware"), and COM BUS LOST for a DUT without the bus fault entry ("not for this DUT: it has no bus fault
  entry"). The page reads both from the job file of the run folder: the command entry by its name, the bus fault
  entry from the sources (`bms_core.dut_build.fault_entries_defined`). Before that file is there every switch is
  offered, and the engine answers. A run of the MATLAB engine and a run in one piece have no strip and say why.
- **The picture.** A DUT with a gauge IC or an AFE has two boxes where a DUT that reads its measurements itself
  has the one box "BMS firmware (DUT)" (2026-11-24; `bms_core/report/circuit.py:dut_ic` reads the kind of IC from the
  sources of the DUT: the virtual gauge or the virtual AFE). The upper box is the IC: its name and what it measures,
  the largest and the smallest group voltage, the current and the temperature, which are the inputs the simulation
  gives the DUT; the control lines of the FETs end at it, because it drives them. The lower box is the host MCU
  firmware: its status word and the same four values as the firmware holds them, from its telemetry. Between the two
  runs the bus with its name (SMBus, I2C). While the bus is lost (the switch, or `stimulus.bus_lost` of the scenario)
  the bus carries the tag "ERR" with "no transfer is answered", and every value of the host box reads "No data",
  whatever the firmware still reports from before; the IC box goes on with what it measures. That is the difference
  the picture has to show: the IC measures and protects, and the firmware has nothing of it. A firmware without a
  telemetry entry has a sentence in the host box in place of the values, and so has a run that goes on, whose log
  holds no telemetry yet (its values come with the picture of the saved run); nothing is made up from the inputs.
  (Until this change the one box carried a tag "COM BUS LOST", and its values, which are those of the IC, went on
  changing under it.)
- Not in this stage: the lost bus for a DUT with an AFE (the AFE structure has no bus fault entry yet).

### What the firmware did about it (2026-11-24)

The panel of the approved fault sample, next to the live picture of page ⑤ and under the picture of a saved run on
page ⑥. It is there for a run whose scenario has a fault switch on at some time: switched by hand, or written into
the scenario (a `nan_dropout` fault on an input, or a command schedule that takes heartbeat to 0, button to 1 or
shutdown_request to 1). Both are read the same way, from the scenario of the run and its logs
(`bms_core/report/reaction.py`; the app only shows what it returns).

- **Head line:** which switch, since when, and what the pack was doing: "NaN from 8.0 s, while the pack gave
  6.0 A". A fault a scenario wrote for one input names it ("NaN on the smallest group voltage from 10.0 s"); a
  switch that went off again names both times.
- **Rows "after | what happened":** every change after the switch went on, with the time after it: a FET permission
  going off or on, a protection flag set or cleared, the firmware's own NO DATA output, a pack state it reports
  (SHUT DOWN, SLEEP, MCU OFF, FAULT PIN), the pack current reaching 0 or flowing again. For a switch that went off
  the rows end with that tick.
- **The protection flags are those of the log.** A firmware that writes the fail-safe outputs of the DUT contract
  sets all six flags in the tick of the fault. The panel says that once, in that tick: "the fail-safe outputs: all
  six protection flags set". All six cleared in one tick is one row too; every other change of a flag is a row of
  its own. The status board of the picture is another thing: it holds a protection lamp at its last valid state
  while the firmware gives no valid data, and that rule is unchanged. (Until this change the panel used the lamps of
  the board, so the six flags showed as six rows at the time the data came back, as if six protections had tripped
  then.)
- **After the switch went off:** a second table under the line "After NaN was switched off", "after | what happened
  then", with what the log shows from there on: the flags clearing, the FETs coming on again, the pack current coming
  back, each with the time after the switch went off. It ends in the tick in which the pack is back as it was before the fault (both FET
  permissions, the six flags, NO DATA and the pack states the firmware reports as in the tick before the switch
  went on, and a current in the direction it had), or with the log. One sentence closes it: "The pack is back as it
  was before the fault 6.1 s after the switch went off.", or what still differs.
- **One summary line, by rule:** the pack carried a current when the fault began and carries none now: when the
  current path was opened and which FET permission went off. Both FET permissions as they were and the pack still
  carries its current: "No reaction so far: both FETs are as they were and the pack gives 10.0 A, 90.0 s after the
  fault", shown as a warning and not as an error, because nothing judges a run that goes on. A FET permission
  changed and the current still flows: which one and when. No current when the fault began: that.
- **Asked for:** what covers the input in the session. For NaN the fail-safe requirements of the requirement
  set with their titles (one the set leaves open is named as such); a set without one "says nothing about an input
  that is not valid". For HOST LOST, BUTTON and SHUTDOWN REQ the response rules of the pack that name the command
  with that value, with their deadline; without one, nothing asks for a reaction and nothing judges it. For COM BUS
  LOST: "nothing. No requirement of this requirement set covers a lost bus between the host MCU and its IC."
- **COM BUS LOST** is read from `stimulus.bus_lost` of the scenario of the run, like the other switches from its
  faults and commands. Its panel has the same head line, rows and summary, and one more sentence under them, which
  is about the fault and not about the log: with the bus lost the firmware cannot read its IC and cannot switch its
  FETs, so the FET permissions the rows name are those the IC holds by its own protections. A firmware that lets go
  of its supply while the bus is lost runs no more; the tick in which its NO DATA output ends for that reason is
  said as "the firmware runs no more (MCU OFF), so it reports NO DATA no more; the status is that of the IC", not as
  valid data. A run that goes on does not log MCU OFF; its row says "the firmware reports NO DATA no more, while the
  bus is still lost", and that the lamp MCU OFF says after the run whether it still runs. Only NO DATA that ends in
  the tick the bus is back is valid data again. With the shipped gauge IC + host MCU example the rows are: the firmware reports no valid data at once
  (every poll fails), MCU OFF 2.9 s later (3 s after its last valid poll), and the FETs stay as the gauge holds
  them, so a load goes on ("No reaction so far"); an over-current in that time is opened by the gauge in the tick it
  would open it with the bus there (`tests/python/test_pyengine_bus_lost.py`).
- **No judgment words.** The panel holds facts of the log and the names of requirements and rules that exist. The
  verdict is that of the judged run: none while a run goes on, the table of checks on page ⑥ after it.
- With a declared board current the current the panel reads is that of the FET path, as the judge reads it.
- Checked by hand on 2026-11-24 against the logs of three recorded runs that are kept outside the repository (the
  fault written into the scenario, on one input): the panel named the time of the fault, the current of the pack and
  the changes as those logs have them, for a firmware that does not react and for two that open both FETs in the
  tick of the fault.

### The board current (2026-11-24)

Decision of the lead of 2026-11-24: a closed-loop run can draw the current the board of the pack takes from its own
cells (MCU, regulator, gauge), a fixed current that a person types, and the picture shows its way.

- **Before a run:** "Board current [mA]" on page ⑤ (0 at first, which declares nothing). The queued scenario gets
  `pack.board_current_a` (job/1, sixth addition of 2026-11-24).
- **The rule** is that of a long run (`docs/long_run.md`): the board draws from the cells while the firmware holds
  its supply (the supply hold of its telemetry in the tick before; a firmware that reports none holds it always),
  and the current does not pass the FETs. So after an under-voltage trip has opened the discharge FET the cells go on
  falling, until the firmware lets go of its supply; from then on the board draws nothing.
- **The logs:** `plant.csv` has what leaves the cells in `i_pack_a` and the current of the FET path in `i_cmd_a`;
  the firmware is given the pack current. Without a board current the two columns hold the same number, as before.
- **While a run goes on:** the field "Board current [mA]" of the change panel with "Set the board current". It is a
  change like a change of the source (`change.request` with `{"seq": N, "board_current_a": A}`): applied from the
  first tick of the next piece, answered with that tick, a row of "Changes of this run", and part of the scenario of
  the run as it ran (`pack.board_current_a` as a schedule), whose run in one piece gives the same logs.
- **Judging:** with a board current the checks about a FET (the cut-off after a trip, the resume, the reaction
  budget, the body diode) read the FET path, so a board that goes on drawing after a trip is no current that was not
  cut; the checks about the cells read the pack current. Nothing is added to the verdict.
- **The picture:** a tap leaves the + rail between the meter and the charge FET, runs down into the firmware box and
  from its foot to the - rail, with "board", the value in mA and small arrowheads. When the firmware has let go of
  its supply the tap is grey with "0 mA" and "MCU off". The meter and "I pack" show what leaves the cells; the way
  through the FETs carries the current of the FET path. The tap is part of every picture (since 2026-11-24; a run
  without a board current had no tap before): a run that declares no board current, also an older run and a run of
  the MATLAB engine, drew none in the simulation, and its tap says exactly that, a grey line without a flow and
  "0 mA". It does not say that a current was declared: the note about the board under the picture is only for a run
  that declares one, and the current through the FETs of the other runs is their pack current, as before.
- **Engines:** the Python engine draws it. The MATLAB engine does not and is not given such a run (the run ends as
  CHK-ENGINE SIMULATION_ERROR with a sentence that names the Python engine); page ⑤ says so before a run is queued.

### What was checked on 2026-11-16

`engine/tests/test_live_run.m` (MATLAB R2026a, 3S4P charge job of the smoke test in which COV trips and the charge
FET opens, then the 2S2P pack with the heat model; 14 jobs, 205 s):

| run in pieces | compared with | signals.csv and plant.csv |
|---|---|---|
| 12 s in pieces of 1 s and of 0.3 s | the job in one call | byte for byte the same |
| ended by a stop request at 7 s and at 1 s | the job with `stop_time_s` 7 and 1 in one call | byte for byte the same |
| with the coverage of the DUT source | the same in one call | the same, and the same coverage numbers |
| the heat model, pieces of 2 s | the same in one call | the same; `live.csv` holds the hottest and the coldest cell |

A run through `run_tier_b` with `matlab -batch` (3S4P, 25 A discharge, stop time 1800 s): the first rows of
`live.csv` came 65 s after the start, the stop was asked for at 66 s of simulated time, the run ended at 72 s with
721 ticks, and the record and `job.json` hold the scenario with the stop time 72 s.

### What was checked on 2026-11-18 (a shared MATLAB session)

A run through `run_tier_b` with the engine adapter and a MATLAB R2026a that shares its engine as `BMS_SILS` (the
shipped v2 example, 3S4P, 25 A discharge, stop time 1800 s, pieces of 2 s as fast as the PC simulates; the script
is kept outside this repository):

- The first rows of `live.csv` came 106 s after the start: the session had just been started and had not built
  the model yet, and 24 s were simulated by then. The stop was asked for at once, and the run ended at 28.0 s
  with 281 ticks in 14 pieces (122 s of the clock in all).
- The record, `job.json` and `engine.live` hold the scenario with the stop time 28 s, the stop time that was asked
  for before (1800 s) and that the run was ended on request.
- The scenario of the record, run in one call through the same session (8.5 s of the clock), gave `signals.csv`,
  `plant.csv` and `job.json` byte for byte the same.

The same on the pages, with the session shared and the app driven in a browser by a script (once): the load of
page ④ as it comes (constant, 25 A discharge, "Run until I press Stop", at the longest 3600 s), queued on page ⑤
with Live at the speed "as fast as this PC simulates". Page ⑤ named the engine "shared MATLAB session BMS_SILS
(fast)". The first values came 63 s after the run was queued, Stop was pressed while the page showed 95.9 s, and
the run ended at 110 s with 1101 ticks in 55 pieces, 83 s of the clock after it was queued. The record names the
adapter `shared:BMS_SILS` and the stop on request, its scenario has the stop time 110 s, and page ⑥ says that the
run was ended with Stop at 110 s and could have gone on to 3600 s. Between the press and the end lie the pieces
the simulation was ahead of the page.

## The picture of the closed loop (pages ⑤ and ⑥)

`bms_core.report.circuit.circuit_svg` draws one tick as one schematic, in the arrangement of the dSPACE layout the
lead showed (2026-11-24, after samples the lead approved):

- **The pack** stands on the left as one cylindrical cell, whatever the number of its series groups, so a pack of 96
  groups is the same picture as one of four. It is filled up to the mean state of charge, in colours that run from
  green at the foot through yellow and orange to red at the top. The colour is the place on the scale, not a verdict.
  Next to it are the pack voltage, the pack current, the counted state of charge and the temperature (with the heat
  model the hottest and the coldest cell) in display fields, and the highest and the lowest group voltage with the
  name of the group.
- **The circuit** lies between the + rail at the top and the - rail at the bottom: a meter with the pack current, the
  charge and the discharge FET with their body diodes and the permissions the firmware gave (a green lamp and ON, a
  dark lamp and OFF), the terminals PACK+ and PACK-, the box of what asks the pack for current, the voltage at the
  terminals, and what the firmware saw.
- **The source** (the box on the right, 2026-11-24): a declared charger reads "Charger" with the lamps CC and CV,
  the pack current, its current setting and its voltage limit; CC is lit while the charger gives its setting and CV
  while its voltage limit holds the current below it, decided from the logged pack current and the request. A load
  reads "Load" with the pack current and the request, and with the lamps DRIVE and BRAKE when the scenario returns
  current; a braking load names what it returns as a part of the largest current it draws. A charge request of a
  scenario that declares no charger and never discharges reads "Charge current source" and "no voltage limit".
- **The pack current** is drawn as arrowheads that run along the way it takes: red into the pack (charge), blue out
  of it (discharge), faster for more current, under a FET that is on through its channel and over a FET that is off
  through its body diode. Inside the pack the current is drawn as one stream per parallel cell (at most twelve), with
  smaller arrowheads the more cells share it. Without a current nothing moves.
- **Typed values.** Three numbers can be typed over the picture on pages ⑤ and ⑥: the resistance of the wire between
  the pack and its terminals, and the resistors of the precharge and the predischarge path. The plant has none of
  them. The picture writes them where they sit, and with a wire resistance it works out the voltage at the terminals
  as the pack voltage plus current times resistance. The run does not change, so a number typed while a run goes on
  shows at once. Since 2026-11-29 the wire resistance of a live run in pieces of the Python engine stands in the
  open at the right of the picture, as "Connection resistance [mΩ]" (the lead asked for a connection resistance that
  can be changed while a run goes on, with its voltage drop and nothing more): the same value with the same meaning,
  not a part of the run. The two resistors stay in the fold over the picture, and page ⑥ and a run of the MATLAB
  engine keep all three there.
- **The capacitance at the terminals** is drawn when the run declares one with a load that regenerates
  (`pack.regeneration` of its job), with its value and, with a typed PDSG resistor, their time constant.
- **Status**: the board on the right, below.

The arrowheads stand where the time of the tick puts them and a style rule inside the SVG lets them run while a page
shows the picture, so page ⑤ (a new picture for every piece of the run) and a recording of consecutive ticks both
show a current that moves. A browser that asks for reduced motion shows them standing. `flow_of` gives the direction,
the colour, the speed and the place of the arrowheads, `stream_size` the streams inside the pack and `level_of` the
level of the pack.

Page ⑤ draws the last row of `live.csv` while a run in pieces goes on; page ⑥ draws a finished closed-loop run at the
moment of a slider, which starts at the first tick at which a FET permission or a protection channel changes.

On the right a status board names every state the logs can show and lights the ones that are set, each with the
time since which it is set (2026-11-24). A lit lamp is red for a protection, amber for a state of the pack and blue
for a command from outside; the name beside it is written heavier, so the colour is never the only sign. Orange
with a "!" is a hazard: something the platform works out from the FET states and the current, and the firmware does
not report (the legend names all four):

| row | lamps | from |
|---|---|---|
| protection | COV, CUV, OCC, OCD, OT, UT | the trip flags of the firmware |
| pack state | NO DATA | the fail-safe output of the firmware: a status below 0 or the INVALID bit of the fault mask |
| | SHUT DOWN, SLEEP | the report of the firmware, power mode 2 and 1 |
| | MCU OFF | the telemetry of the firmware, supply hold 0 |
| | FAULT PIN | the report of the firmware |
| | BODY DIODE | worked out by the picture: a current passes the body diode of a FET that is off (below) |
| from outside | CHARGER, SHUTDOWN REQ, HOST LOST, BUTTON | the commands of the scenario (host lost: heartbeat 0) |

- The fail-safe output sets every trip flag. The board does not show six trips for it: the protection lamps hold the
  state of the last valid tick, NO DATA is set, and a line under the board names that tick. The cause is not in the
  logs (no answer from the gauge, a gauge that is shut down, an invalid input).
- A lamp whose value the logs do not hold is drawn as a dashed ring with "not reported". `live.csv` has no telemetry and no
  report, so on page ⑤ the lamps SHUT DOWN, SLEEP, MCU OFF and FAULT PIN say "after the run"; page ⑥ has them. The
  commands of a run that is going on come from its scenario.
- A value the firmware reported and reports no more (the telemetry of a firmware whose MCU is off) holds its last
  value.
- The box of the source names the current the scenario asks, also while a FET cuts it off. The voltage at the
  terminals is the pack voltage, for a load and for a charge alike (the pack model has no wire and no FET
  resistance). Until 2026-11-24 a charge read "16.8 V set (4.2 V × Ns)" there, a voltage that limited nothing: the
  limit of a declared charger is now in its box, and a charge without one says "no voltage limit".
- A FET that is off while the other one is on carries the current through its body diode (2026-11-24, sample
  approved by the lead). The lamp BODY DIODE is then on with the current and the time it has flowed without a break
  ("9.82 A for 14.0 s"), the FET has a dashed frame, and under its name stands the tag "! body diode 9.82 A ·
  14.0 s". With a diode declared on page ① (`pack.body_diode`: forward voltage, largest power) the lamp also names
  the power against the limit ("9.8 W · limit 2.5 W"), and lamp, frame and tag are in the hazard colour while the
  power is above the limit; within the limit, and without a declaration, they are in the colour of a pack state,
  and without a declaration the lamp says "heat not known" and the page says once: "Declare the diode on page ⑤
  (forward voltage, the power it takes) to see its heat and have it judged." Which ticks count is the rule of
  CHK-BODY-DIODE (`docs/body_diode_check.md`): the current of a tick flowed with the enables of the tick before, so
  the tick at which a FET goes off is not yet one, and the tick at which it comes on again still is. The picture
  judges nothing: the pack model has no diode voltage and no heat of a FET; the verdict is that check's.
- A charge request that the open charge FET refuses (after an overvoltage trip) gets no current in the pack model,
  which has no bus. The picture says "refused by the CHG FET" and, under the board, that a source that cannot stop (a
  regenerating load) would raise the bus voltage in a real system. That voltage is not simulated and nothing judges it.
  For a declared charger the line under the board says instead that a charger stops by itself.

The picture shows logged values. No check reads it.

## Limits

- The run moves as MATLAB simulates it. For about a minute after the start (MATLAB, the model) there is no value.
  The source of a run of the MATLAB engine cannot be changed while it goes on; that of a run in pieces of the Python
  engine can ("Changing the source while the run goes on").
- A change of the source is taken at the end of a piece, never inside one, and one request at a time: a second
  request written before the engine has answered the first replaces it. A state is not carried from one run to the
  next: the next run starts from the pack of page ① and a firmware that is switched on anew.
- The state of charge of the picture is counted from the pack current, shared equally by the Np cells, from the
  initial values of the job. The plant does not log it.
- The pack model has no wire resistance, no precharge path and no DC link. The picture draws the precharge and the
  predischarge path in grey, for orientation only, and says so under the picture. A typed wire resistance changes
  the voltage the picture names at the terminals and nothing in the run; the precharge and the predischarge path
  never switch, because the firmware interface has no signal for them.
- A run in pieces through a shared MATLAB session (the engine adapter) was run on this PC once through
  `run_tier_b` and once from the pages (2026-11-18, above). At the speed "as fast as this PC simulates" the
  simulation is several pieces ahead of what page ⑤ shows, so a run ends later than the time on the page at the
  press of Stop (here 14 s of simulated time).
