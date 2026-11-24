# Project focus: a firmware verification platform

Decided by the team lead on 2026-11-11 for the final demo of 2026-11-25. Written on 2026-11-12.

This page says what BMS SILS is, what this project is in one sentence, what the platform verifies and
what it does not, when the project counts as finished, and what waits. It changes nothing in
[`PROJECT_DIRECTION.md`](../PROJECT_DIRECTION.md). It brings the work back to the objective fixed there,
after the safety concept, the virtual pack and the closed loop had each grown into a topic of its own.
How well the platform does its job is in [`performance_validation.md`](performance_validation.md).

## 한국어 요약

- **BMS SILS**는 제품에 들어갈 BMS 펌웨어의 실제 코드를 PC에서 실행하고, 배터리 팩은 수학 모델로 대신해,
  둘을 폐루프로 연결해 시험하는 방법입니다.
- **우리 프로젝트**는 LG M50T 가상 배터리 팩과 BMS 보호 펌웨어(C 코드)를 PC에서 폐루프로 연결해, 요구사항
  기준으로 펌웨어를 자동 검증하는 SILS 어플리케이션입니다. 발표와 시연의 주인공은 펌웨어 검증 플랫폼이고,
  가상 팩은 시험 상대, 요구사항은 판정의 근거입니다.
- 검증하는 것은 펌웨어의 응용 계층(보호 판단, FET 정책)입니다. 드라이버 계층과 하드웨어는 범위 밖이며,
  칩마다 다른 특성(셀 수, 센싱 오차, 통신 끊김, 주기와 지연)은 파라미터와 결함 주입으로 넣습니다.
- SILS가 성립하려면 ① 검증 대상이 실제 코드이고 ② 그 코드를 PC에서 컴파일해 실행할 수 있고 ③ 가상
  플랜트와 폐루프로 연결되어야 합니다. AFE IC + 호스트 MCU, 게이지 IC + 호스트 MCU 구성은 성립합니다.
  게이지 IC 단독 팩은 사용자에게 코드가 없어 성립하지 않습니다.
- 제조사 라이브러리 차이는 펌웨어별 어댑터로 다룹니다. 1단은 API 없이 쓰는 내장 어댑터 키트, 2단은 Claude
  API를 쓰는 AI 어댑터 도우미입니다. 2단은 2026-11-16 결정으로 들어갔고(9절), 1단은 아직 구현하지 않았습니다.
- 완성 기준은 여섯 단계(팩 설정 → 펌웨어 첨부 → 판정 기준 확인 → 시나리오와 결함 주입 → 실행 → 판정·
  그래프·리포트)를 한 자리에서 마치고, 결함 있는 펌웨어를 잡아내는 것입니다. 이 흐름은 이미 동작하므로
  남은 일은 증명과 발표입니다.
- 기능안전과 가상 팩의 시연 범위, 1S4P 모듈 실측 비교, 어댑터의 시연 포함 여부는 2026-11-18에 정합니다.
  새 기능은 시연 뒤로 미룹니다. 예외로, 게이지 IC + 호스트 MCU 방식 지원은 2026-11-13 결정에 따라 지금
  진행합니다(8절).
- 2026-11-13 추가 결정: 핵심은 C 코드로 쓴 펌웨어의 검증입니다. SOC 정확도의 판정은 우선순위가 낮아 그래프로만
  보여 줍니다. 열 모델은 가상 팩 쪽의 몫이고, 플랫폼은 그 자리를 마련해 둡니다. 실행 그래프에 온도 패널이 항상
  나오며, 지금은 팩의 고정 온도 하나를 그립니다(8절).
- 같은 날 추가: 보여 줄 "저전력" 동작은 MCU 절전 모드가 아니라 과방전 자기 차단입니다. 쓰지 않는 팩의 최저 셀이
  2700 mV에 닿으면 호스트가 전원 유지 핀을 내립니다. 게이지 IC + 호스트 MCU(SMBus) 예제가 이 동작을 하고,
  결과 그래프의 FET 패널에 전원 유지 핀이 나옵니다. 이 동작을 판정하는 검사는 아직 없습니다(8절).
- 같은 날 추가: 펌웨어가 받는 명령(충·방전 요청, 셧다운 요청, 하트비트 등)과 내보내는 보고(충전 요청, 전류 한도,
  고장 출력, 전원 모드)를 두 단계로 넣습니다. 1단계는 명령 주기·기록·그래프, 2단계는 판정입니다. 1단계의 호스트
  실행(Tier A)과 폐루프(Tier B) 부분이 들어갔고, 명령이 들어간 뒤의 구간은 기록만 하고 판정하지 않습니다(8절).
- 그다음 단계인 호스트 실행기의 장시간 실행 모드가 2026-11-14에 들어갔습니다. 며칠 분량의 시뮬레이션 시간을 모든
  틱에서 펌웨어를 실행하며 돌리고, 듬성듬성한 로그와 이벤트 목록을 남깁니다. 팩은 준정적 계산이고 판정은 하지
  않습니다([`docs/long_run.md`](long_run.md)).
- 2026-11-16 결정(9절): 호스트 MCU 어댑터(2단)를 시연 전에 넣었습니다. 언어 모델이 어댑터 초안을 쓰고 사람이
  승인하며, 판정은 그대로 결정적인 코드가 합니다([`docs/ai_adapter.md`](ai_adapter.md)). 게이지 IC 쪽은 데이터 플래시
  내보내기(`.gg.csv`)를 코드로 읽어 주요 임계값만 가상 게이지 설정으로 옮깁니다
  ([`docs/gauge_settings.md`](gauge_settings.md)).
- 2026-11-16 결정(9절): 가상 팩 기능(셀 배치, 열 모델)을 시연 전에 플랫폼의 팩 코드에 직접 넣었습니다. 배치는 숫자로
  입력하고 그림으로 확인합니다. 열 모델은 셀마다 온도 하나를 계산하며 전기 값은 바꾸지 않습니다. 숫자는 이 프로젝트의
  가정이고 실측 팩과 비교하지 않았습니다([`docs/pack_thermal.md`](pack_thermal.md)).

## 1. What BMS SILS is

SILS (software-in-the-loop simulation) of a BMS is a test method with three properties:

1. The code that will run in the product's BMS is compiled for a PC and run there, unchanged.
2. The battery pack is replaced by a mathematical model.
3. The two are connected in a closed loop. What the firmware decides (FET on or off) changes what the pack
   does, and what the pack does (voltages, current, temperature) is what the firmware reads in its next
   step.

A BMS SILS therefore has four parts:

| part | what it is | in this repository |
|---|---|---|
| firmware under test (DUT) | the C code of the product, unchanged | `dut/` (examples), team firmware attached on UI page ② |
| virtual pack (plant) | a model of the cells and the pack | `engine/plant/`, the pack repository |
| loop | sensing, FET, time step | `engine/+bms_engine/` |
| test apparatus | scenarios, fault injection, judging against requirements, records | `bms_core/`, `app/` |

Where SILS sits among the usual test levels:

| level | what runs | what it can show |
|---|---|---|
| MIL (model in the loop) | a model of the control logic, against a plant model | the design of the logic |
| **SIL (software in the loop)** | **the real code, compiled for the PC, against a plant model** | **that the logic of the code follows the requirements** |
| PIL (processor in the loop) | the real code on the target processor | target timing, compiler and arithmetic effects |
| HIL (hardware in the loop) | the real controller board, against a simulated pack | drivers, electronics, real-time behaviour |

SIL is early and cheap: no board, no cells, no risk, and a host run of one scenario takes a few
milliseconds. Its price is the boundary of section 3: it says nothing about drivers or hardware.

## 2. This project in one sentence

> A SILS application that connects a virtual LG INR21700-M50T battery pack and BMS protection firmware
> (C code) in a closed loop on a PC and verifies the firmware automatically against requirements.

The four parts do not have the same weight. The subject of the presentation and of the demo is the
platform that verifies firmware:

| SILS component | role in this project | where |
|---|---|---|
| test apparatus (scenarios, fault injection, verdicts, records) | the subject | `bms_core/`, `app/` |
| loop (sensing, FET, time step) | part of the subject | `engine/+bms_engine/` |
| firmware under test | what the subject verifies | `dut/`, team firmware |
| virtual battery pack | the test partner; the teammate's module | `engine/plant/`, the pack repository |
| requirements | the basis of every verdict: values derived from the M50T product specification, verified with the methods that `PROJECT_DIRECTION.md` names (requirement-based tests, boundary values, fault injection, traceability) | `requirements/`, `docs/safety/` |

## 3. What is verified, and what is not

### 3.1 Why the chip type does not matter

The platform verifies the **application layer** of the firmware: the protection decisions and the FET
policy. The contract is one C function, `bms_dut_step_v2` (`dut/interface/bms_dut_v2.h`,
[`dut_interface.md`](dut_interface.md)). On every tick it gets four measured values (highest and lowest
series-group voltage, pack current, cell temperature) and returns the charge permission, the discharge
permission and a fault mask for six channels (COV, CUV, OCC, OCD, OT, UT).

| layer of the firmware | examples | in this platform |
|---|---|---|
| application | protection decisions, trip and recovery timing, FET policy | **verified** (the DUT) |
| driver | AFE registers, SPI / I2C, HAL, interrupts | not verified; the work of PIL and HIL |
| hardware | AFE IC, shunt, FETs, analog front end | not verified; the work of HIL and of tests on the real pack |

What differs from chip to chip enters as parameters and as injected faults, never as platform code:

- **cell count**: Ns x Np of the pack (UI page ①);
- **sensing error and resolution**: an offset, noise or a quantisation step on a value the firmware sees
  (fault types `offset`, `noise`, `quantize`);
- **lost or stuck communication**: a value that stays frozen, or an invalid value (`frozen`,
  `dropout_nan`);
- **sampling period and delays**: the tick of the requirement set (`ts_s`, 0.1 s in the M50T set), the
  trip and recovery delays in ticks, and the one-tick delay of the FET actuator in the closed loop.

A named set of these values per chip (a sensing profile) is planned for after the demo.

So a SILS result reads: *if the measured values stay within this error and this delay, the protection
logic behaves as the requirements say.* Whether a given AFE stays within that error is a hardware
question.

### 3.2 When SILS holds

Three conditions follow from the definition of section 1:

1. The object under test is real software code, not a model that imitates its behaviour.
2. That code can be compiled and run on the PC.
3. It runs in a closed loop with a virtual plant.

Parts that are not under test (the pack, a sensor IC, a charger) may be models.

| pack configuration | real code the user has | does SILS hold? | this application |
|---|---|---|---|
| AFE (monitor) IC + host MCU | MCU firmware: protection decisions, FET policy | yes | today's scope; since 2026-11-20 also at register level: [`dut/examples/afe_host_i2c`](../dut/examples/afe_host_i2c/README.md) reads a virtual TI BQ76952 over I2C, decides every protection itself and estimates the state of charge (foxBMS 2 algorithm) |
| gauge IC + host MCU | MCU firmware: system logic on the values the gauge reports, charge requests | yes; the gauge is not under test, so a model stands in for it | started on 2026-11-13 (section 8): two examples run in today's contract, [`dut/examples/gauge_host`](../dut/examples/gauge_host/README.md) and, with a simulated SMBus and host firmware that keeps internal state, [`dut/examples/gauge_host_smbus`](../dut/examples/gauge_host_smbus/README.md), whose values are drawn in the run plots; host commands need more than that contract carries |
| gauge IC alone (a single-chip pack manager, for example TI bq41z50 or bq41z90) | none; only settings (data flash) | **no**: the user has no code for conditions 1 and 2. Running a model that imitates the chip would be MIL | not applicable: there is nothing to run. Such settings are checked against the requirements by comparing the values, or on the real pack |

"No" is the view of the person who designs the pack. The chip vendor has the firmware source of the
chip and can do SILS with it.

### 3.3 Vendor libraries: one adapter per firmware, in two tiers

Tier 2 is in the platform since 2026-11-16 (section 9); tier 1 is planned. Vendors differ in more than function names: the wiring, the scaling and the
timing differ too. That information is in the firmware code, so the answer is not a dictionary per
vendor but **an adapter per firmware**. An adapter is one C file that implements the contract function,
plus host stand-ins for the headers of the vendor library. A hand-written example exists:
`dut/adapters/v1_to_v2.c`.

- **Tier 1, built-in adapter kits (no API).** For each commonly used library: a ready stand-in HAL (only
  the functions firmware really uses), a mapping file (charge and discharge FET pins; current, voltage and
  temperature channels; scaling; the periodic function) and a common adapter. The user enters only the
  mapping. The unit is the library family, not the vendor: STM32 HAL; TI and Infineon per MCU family.
- **Tier 2, AI adapter assistant (Claude API).** For a library that is not on the list, or code with an
  unusual structure, Claude drafts the mapping and the stand-in HAL, and a person approves them. This is
  an AI role that `PROJECT_DIRECTION.md` allows ("adapter suggestions").
- **Rules.** An adapter is made once and then frozen as a file. It holds no protection logic. The
  firmware source is not changed. The verdict comes from deterministic code, and an adapter problem is
  INCONCLUSIVE, never PASS or FAIL.
- **Before the demo.** One check experiment with STM32 HAL only, limited to one day, without a change of
  this repository. Kits for TI and Infineon and the API integration follow after the demo.

## 4. Definition of done

In one sitting the user goes through six steps:

| step | what the user does | UI page |
|---|---|---|
| 1 | sets the pack: Ns x Np, cell deviations, initial SOC | ① Pack & cell |
| 2 | attaches the firmware; it is built and its interface is checked | ② Firmware (DUT) |
| 3 | confirms the judging criteria: the requirement set and the thresholds | ③ Requirements & thresholds |
| 4 | generates scenarios and injects sensor faults | ④ Scenarios |
| 5 | runs them: on the host (Tier A) and in the closed loop | ⑤ Run |
| 6 | reads the verdicts, the plots and the report | ⑥ Results, ⑦ Report |

And the apparatus proves itself on three kinds of firmware:

- firmware with a defect gets FAIL on the scenarios that should fail, and nowhere else;
- correct firmware gets no FAIL;
- firmware that does not build or does not follow the contract gets INCONCLUSIVE, never PASS or FAIL.

This flow works today (status table of [`README.md`](../README.md),
[`capability_status.md`](capability_status.md)). What remains is the proof
([`performance_validation.md`](performance_validation.md)) and the presentation.

## 5. On hold, and after the demo

**On hold until 2026-11-18** (first rehearsal), when the team lead decides:

- How much of the safety concept the presentation and the demo show. The safety core in the repository
  stays as it is; no new work is done on it.
- How much of the virtual pack the demo shows, and the pack bench (step S2b). The teammate works on in
  the pack repository; the demo is prepared with today's pack.
- The comparison with a measured 1S4P module.
- Whether the adapter and the team's STM32 firmware enter the demo; the check experiment of section 3.3
  decides.

One premise for these decisions: the modularisation is finished for the structure, the contracts and the
repositories. Taking the pack code out of the harness (step S3 of
[`architecture_modules.md`](architecture_modules.md)) is not done, so bringing the teammate's results
into the demo would need S3 earlier.

**After the demo:**

- Tier-1 adapter kits in the app (a mapping screen), and the kits for TI and Infineon libraries.
- The tier-2 AI adapter in the app was moved before the demo on 2026-11-16 (section 9). What remains of it
  for later: a run against the real Claude API, and the adapter in the HTML report.
- Gauge-IC configurations: a charger model (CC-CV that follows the charge request). The rest of this item
  was moved before the demo on 2026-11-13 (section 8). A first stage of the charger exists since 2026-11-24 in the
  Python engine (`stimulus.charger`, `docs/charger_model.md`); the MATLAB engine and the screens are still to come.
- Verification of an RSOC estimation algorithm: a wider contract through which the firmware reports its
  RSOC (with the voltage of every cell as an input), the true SOC of the virtual pack in the log, and
  checks for the error limit, convergence and jumps. The criterion is an error limit written as a
  requirement, not zero error.
  - The team does not write the algorithm (lead's decision of 2026-11-11). An open-source algorithm under
    a permissive licence (BSD, Apache, MIT) is taken unchanged and connected through an adapter; the
    platform only judges. Candidate: the coulomb-counting SOC module of foxBMS 2 (BSD 3-Clause; to be
    confirmed when it is taken).
  - An algorithm and a virtual pack that share one cell model agree too well. Runs with capacity and
    resistance deviations and with a sensor offset are therefore mandatory, and the definition of the
    pack's true RSOC (for example, the lowest group) is written into the requirement first.
- Separation of the pack code (steps S3 to S5), the screens and the report of the safety concept, sensing
  profiles, the remaining UI items. The thermal model was moved before the demo on 2026-11-16 (section 9).
- A sensing profile read from the documents of the chip (agreed with the team lead on 2026-11-13): the user
  attaches the data sheet and the technical reference manual of the gauge or monitor IC, and an AI
  assistant (Claude API) proposes the accuracy of each measured value and the tolerance of the delays.
  Three conditions: every number is shown with the page it comes from, it is shown as a note only after a
  person has confirmed it, and it never enters a verdict. The confirmed numbers then feed the fault
  injection (offset, delay), so that the SILS can run the question "does the protection still act within
  this error" instead of only stating the error.

## 6. Presentation outline (10 slides)

| # | slide | what it says | material |
|---|---|---|---|
| 1 | Title | the one sentence of section 2 | team, course, date |
| 2 | Why | protection firmware is tested late, on real cells, at a risk; SILS moves the test to a PC | section 1: the three properties, the four parts |
| 3 | What we verify | the application layer of the firmware; why the chip type does not matter | section 3.1: the layer table, the parameters |
| 4 | When SILS holds | three conditions; three pack configurations | section 3.2: the configuration table |
| 5 | How the platform is built | firmware, loop, virtual pack, and the test apparatus around them | the module picture of `architecture_modules.md`, simplified |
| 6 | How a verdict is made | an independent requirement set; PASS / FAIL / INCONCLUSIVE; the oracle never reads the firmware's configuration | one requirement, one scenario, one check table |
| 7 | Demo | the six steps of section 4, then a defective firmware | the main path of [`demo_script.md`](demo_script.md) |
| 8 | Can the verdicts be trusted? | seeded defects found, defective firmware found, no FAIL on correct firmware, traceability, coverage | `performance_validation.md`: verdict rows |
| 9 | Platform quality and pack accuracy | same input, same log; speed; bad firmware; voltage error of the virtual pack and its validated range | `performance_validation.md`: the other rows |
| 10 | Limits and next steps | what SILS cannot show; what is on hold; adapters in two tiers, gauge configurations, RSOC | sections 3 and 5; team roles |

## 7. Decision record (2026-11-11)

Decided by the team lead on 2026-11-11:

1. The subject of the presentation and of the demo is the **firmware verification platform**.
2. How much of the safety concept the presentation and the demo show: on hold.
3. How much of the virtual pack the demo shows: on hold.
4. The course sets no format and no numeric target for the performance validation. The team makes its own
   table and presents it.
5. The team has BMS firmware for STM32. It has not been attached to the platform yet.
6. Vendor library differences are handled in two tiers (the lead's proposal): built-in adapter kits
   without an API for commonly used libraries, the Claude API for the rest.
7. A pack with a gauge IC alone is not "outside our scope": it is a case in which SILS does not hold
   (section 3.2). The object under test is the host MCU firmware the user wrote.
8. An RSOC algorithm is not written by the team. After the demo an open-source algorithm is taken and the
   platform judges it against the true SOC of the virtual pack.
9. Until the demo no new function is added. The work is to tidy, to prove and to present.

## 8. Decisions of 2026-11-13: packs of the type gauge IC + host MCU

Decided by the team lead on 2026-11-13. They change item 9 above for this one topic.

1. Support for packs of the type gauge IC + host MCU starts now, not after the demo.
2. The values the gauge reports are the values of the virtual pack. A measurement model of the gauge is not
   a condition for starting.
3. Firmware that keeps internal state in static or global variables is run as it is. The result says so
   with a note. A second example without such variables is kept for comparison.
4. The SMBus traffic between the host and the gauge is simulated, not replaced.
5. The result plots compare, per battery quantity, the true value of the virtual pack with the value the
   firmware sees.
6. Firmware written elsewhere serves as a reference only and is never put into this repository. Examples
   are written new, for a single stand-alone pack.

State on 2026-11-13:

- The example without internal state exists
  ([`dut/examples/gauge_host`](../dut/examples/gauge_host/README.md)). It gives the same verdicts as the
  native v2 example, and its defective copy is caught in the scenarios in which a temperature protection
  trips.
- Item 3: the builder lists the variables that keep state, an optional reset entry puts them back before
  every scenario of the host runner and at the start of every closed-loop simulation, and every result of
  such firmware carries a note ([`docs/dut_interface.md`](dut_interface.md), "Firmware with internal state").
- Item 4: the second example
  ([`dut/examples/gauge_host_smbus`](../dut/examples/gauge_host_smbus/README.md)) is host firmware with
  internal state that reads a virtual gauge over a simulated SMBus. It gives the same verdicts as the native
  v2 example, in the host runner and in the closed loop. Two defects in the traffic between host and gauge
  (a missing command word, a wrong byte order) are caught.
- Item 5: a DUT hands out the values it has through an optional telemetry entry
  ([`docs/dut_interface.md`](dut_interface.md), "Telemetry"). In the host runner they are logged in
  `telemetry.csv`, and the run plot draws them over the DUT inputs, with a temperature panel and a panel of
  the difference. The second example reports the values its host read from the gauge. The closed loop calls
  the entry too: a closed-loop run has the same file, and its plot draws the state of charge the firmware has
  next to the one derived for the virtual pack. No check judges these values.
- The second example cuts its own supply for an idle pack at low voltage (the decision below). The virtual
  gauge reports [SDV] while its lowest cell is below 2700 mV; when that holds for 2 s without a load and
  without a charge current, and not in the first 120 s after power-on, the host lets the supply of its
  board go. The pack then goes on with the gauge alone. The telemetry and the FET panel of the run plot
  show the supply-hold pin; no check judges the cut, because no requirement describes it yet.
- Commands and reports, step one (the decision below). A DUT takes what reaches the pack from outside through
  an optional command entry and hands out what it sends through an optional report entry
  ([`docs/dut_interface.md`](dut_interface.md), "Commands and reports"). A Tier A scenario sets commands per
  segment; the host runner records both in `commands.csv` and `report.csv`, and the run plot draws them. The
  second example answers the requests of a system (output wanted, heartbeat, shutdown) and reports what it
  asks of a charger and what it grants. A run with a command is judged on the ticks before the first command
  and is INCONCLUSIVE for the rest: no requirement describes the answer to a command yet. The closed loop
  does the same since 2026-11-14: a Tier B scenario carries a command schedule in its stimulus, the harness
  hands the DUT its commands before every step and asks for its report after it, and the run folder gets the
  same two files.
- Long runs of the host runner, since 2026-11-14 (the decision below; [`docs/long_run.md`](long_run.md)).
  `python -m bms_core long-run <profile>` steps the firmware through hours or days of simulated time, every
  tick executed, against a quasi-static pack (open-circuit voltage and ohmic resistance from the cell
  tables, the charge counted; not the Simscape pack). It writes a record, an event list, a sparse log and a
  plot, and judges nothing. The loop runs in a process of its own: firmware that does not return from a call
  or ends its process ends the run with a DUT problem that names the tick and its inputs. The second example
  lets its supply go 19 h 10 min after a start at 5 %, and 9 d 21 h 52 min after a start at 50 %.

Decided by the team lead later on 2026-11-13:

- The point of the platform stays the verification of firmware written in C. Judging how accurate a state
  of charge is has low priority: the plots show it, and no check judges it.
- A thermal model belongs to the virtual pack (the teammate's side). The platform keeps the place for it:
  the run plot always has a temperature panel, which today draws the one fixed temperature of the pack next
  to the temperature the DUT saw, and which draws the temperatures a pack logs once a pack has a thermal
  model (the column names reserved in `contracts/plant_csv/1`).
- The "low power" behaviour to show is not a sleep mode of the MCU. It is the self power cut of a pack that
  nobody uses and that its own board drains: when the lowest cell reaches 2700 mV, the host pulls its
  supply-hold pin low. The example of the type gauge IC + host MCU with SMBus shows it. How many days a
  pack takes to get there is given as a calculation; the last minutes are run tick by tick.
- The platform contract gets command inputs and report outputs of the firmware, sixteen values each, in two
  steps: first the stimulus, the record and the plot; then checks that judge how the firmware answers a
  command. The slots for a heater, a fan and cell balancing are reserved now, although the virtual pack has
  no model for them yet. After that comes a long-run mode of the host runner (a sparse log with events).

## 9. Decisions of 2026-11-16: adapters and pack features before the demo

Decided by the team lead on 2026-11-16, inside the freeze, as work on `lead/*` branches:

- **The host MCU adapter (tier 2 of section 3.3) now.** Firmware that does not build on the PC as it is gets an
  adapter that a language model drafts and a person approves ([`docs/ai_adapter.md`](ai_adapter.md)). The
  model is reached in two ways: through the `claude` command line tool that is logged in on the PC (for the
  owner of that PC on their own account, without an API key), and through the Claude API with a key (the way
  for anyone else; not yet run against the real API). The rules of section 3.3 hold and are enforced around
  the model: the firmware files are never changed, the adapter holds no protection logic, a person approves,
  the verdicts come from deterministic code, a draft that does not build is a DUT problem and never a FAIL, and
  no source file leaves the PC without consent.
- **The settings of a gauge IC, in a small scope.** The adapter idea was split in two: the host MCU side
  above, and the gauge side. For the gauge side the data flash export of the gauge (`.gg.csv`) is read by
  code, without a model, and only the parts the host firmware uses and the main thresholds (COV, CUV, OCC,
  OCD, with the temperature pair) are mapped onto the settings of the virtual gauge
  ([`docs/gauge_settings.md`](gauge_settings.md)). The test file is written by hand with the settings of the
  demo pack; material from outside the team stays outside the repository.
- **The pack features are added to the pack code of the platform now**, by the lead. The pack repository
  holds a skeleton only. The split of the pack code into a plugin (steps S3 to S5) stays after the demo; what
  is added now moves with it.
- **The cell layout is given by numbers, without drag and drop**: square or hexagonal, the gap between the
  cells, shown as a picture.
- **A heat model** ([`docs/pack_thermal.md`](pack_thermal.md)): every cell has a temperature of its own, is
  warmed by its losses, gives heat to the air through the part of its surface that no neighbour blocks and
  exchanges heat with its neighbours. The firmware can get the hottest or the coldest cell as its
  temperature. The cell tables do not depend on temperature, so the electrical side of a run is unchanged,
  and a job without the heat model runs in the harness it had. The heat numbers are an assumption of this
  project and were not compared with a measured pack.
- This changes one point of 2026-11-13 (section 8): the thermal model is no longer left to the pack
  repository. The place the platform kept for it, the temperature panel of the run plot and the reserved
  column names of `plant.csv`, is what the model now fills.
- The safety concept is shown in a simplified form and is added last.
