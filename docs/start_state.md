# The state of the FETs when a run starts

A run can say in which state the two FETs of the pack are when it starts: on, the pack is connected from the first
tick, or off, the pack starts with both FETs off and connects by itself within a given time (decision of the team lead
of 2026-11-17). Code: `bms_core/oracle/applicability.py` (the conditions a run declares),
`bms_core/oracle/checks.py` and `bms_core/oracle/reference_model.py` (the rule and the check),
`bms_core/scenarios.py` (`with_lead_in`), `bms_core/tier_b.py` (the job), `engine/+bms_engine/run_job.m` (the closed
loop) and page ① of `app/streamlit_app.py`.

## 한국어 요약

- **왜 필요한가**: 지금까지 판정 기준은 "고장이 없으면 두 FET은 첫 틱부터 켜져 있다"였습니다. 리셋 뒤 스스로 연결을
  결정할 때까지 FET을 꺼 두는 펌웨어(예: 3초 뒤 연결)는 연결 전의 모든 틱이 불일치로 잡혀, 모든 시나리오가 FAIL이
  되었습니다. 보호 로직이 맞는지와 상관없는 FAIL입니다.
- **무엇을 정하나**: 실행의 초기 조건에 두 값을 더했습니다. `initial_fets`(시작할 때 FET의 상태, `on` 또는 `off`,
  기본값 `on`)와 `startup_s`(`off`일 때 팩이 연결을 마치는 기한, 기본값 5초)입니다. 앱은 ① 화면 "State of the FETs at
  the start"에서, 명령줄은 `--initial-fets off --startup-s 5`로, 폐루프 시나리오 파일은 `pack` 절에 적습니다.
- **`off`일 때 판정이 어떻게 달라지나**
  - 아직 꺼져 있는 FET은, 펌웨어가 그 FET을 처음 켤 때까지(늦어도 기한까지) 기대값과 비교하지 않습니다.
  - 처음 켠 뒤부터, 그리고 기한부터는 모든 틱을 전과 같이 비교합니다. 그래서 고장 중에 켜거나, 켰다가 고장 없이
    다시 끄면 FAIL입니다.
  - 새 검사 `CHK-STARTUP-CONNECT`가 연결 시각을 판정합니다. 기한 안에 켰으면 PASS, 고장이 없는데 기한에도 꺼져
    있으면 FAIL(`STARTUP_LATE`), 기한 전에 실행이 끝나 연결을 보지 못했으면 INCONCLUSIVE(`STARTUP_PENDING`)입니다.
    기한 시점에 보호가 그 FET을 막고 있으면(예: 과전압 중의 충전 FET) 연결을 요구하지 않습니다.
  - 트립 플래그, 상태 값, 고장 마스크는 시작 구간에서도 모든 틱을 비교합니다.
- **실행이 어떻게 달라지나**
  - 폐루프(Tier B): 첫 틱에 두 FET을 열어 둔 채 시작하므로, 펌웨어가 FET을 켜기 전에는 전류가 흐르지 않습니다.
    하네스 모델과 캐시는 그대로입니다.
  - Tier A: 시나리오마다 앞에 기한 길이만큼의 "대기 구간"(정상 전압·전류 0·25 °C)을 둡니다. Tier A는 FET 상태와
    상관없이 입력을 그대로 주기 때문에, 대기 구간이 없으면 연결 전의 펌웨어가 실제 팩에서는 있을 수 없는 입력(FET이
    꺼져 있는데 흐르는 전류)을 받게 됩니다. 시나리오 파일과 증거 키는 바뀌지 않고, 실행 조건에 `lead_in_s`로 기록됩니다.
- **그대로인 것**: 아무것도 정하지 않은 실행(`on`)은 검사 목록, 사유 문장, 기록 키, job 파일 바이트까지 전과 같습니다.
  기한은 요구사항 세트가 아니라 실행 조건입니다(출하 세트 파일은 바뀌지 않습니다).
- **한계**: 기한은 사용자가 선언한 값이라, 길게 잡으면 늦은 연결을 봐주게 됩니다. 값은 모든 결과에 기록됩니다.
  펌웨어의 FET 정책이 요구사항 세트와 다르면(예: 한 방향 고장에 두 FET을 모두 끔) 그 차이는 전과 같이 FAIL로 나옵니다.
  팩 밖에서 오는 명령(셧다운 요청, 충전기 연결)이나 팩 조건에 대한 응답은 응답 규칙으로 선언해 같은 방식으로 판정합니다
  ([`pack_responses.md`](pack_responses.md), 2026-11-18).

## Why

The reference trace of the oracle is a pack that is connected from the first tick: without a fault both enables are 1
from tick 0 (REQ-FET-LOGIC-01 and -02, compared on every tick by CHK-TRACE-REFMODEL). Firmware that keeps its FETs off
after a reset until it has decided to connect, 3 s later for example, differs from that trace on every tick before its
connection. Every scenario of such firmware was a FAIL with 60 mismatching samples (30 ticks, two enables), whatever its
protection did afterwards. The start of a pack is a condition of the run like its size and its temperature, so the run
now declares it.

## What a run declares

| value | meaning | default |
|---|---|---|
| `initial_fets` | `on`: the pack is connected from the first tick. `off`: it starts with both FETs off and connects by itself | `on` |
| `startup_s` | only with `off`: the time after the start by which the pack has connected when no protection holds a FET off | 5 s |
| `lead_in_s` | Tier A only: seconds of nominal input in front of every scenario | with `off`: `startup_s`; else none |

Where:

- **App**: page ①, the fold "FETs at the start" (a section "State of the FETs at the start" until 2026-11-29). It goes to every run of the app: closed-loop runs through the pack
  section, Tier A suites through the run conditions.
- **Command line, Tier A**: `run` and `suite` take `--initial-fets on|off`, `--startup-s SECONDS` and
  `--lead-in-s SECONDS`.
- **Closed-loop scenario**: `pack.initial_fets` and `pack.startup_s` of the scenario file; `run-b` and `suite-b` take
  `--initial-fets` and `--startup-s`, which replace what the scenario says.

A deadline without `off`, a state that is neither `on` nor `off` and a negative time are refused before a run starts
(exit code 2 on the command line, CHK-SCENARIO SCENARIO_INVALID for a closed-loop scenario).

## What changes in a run

**Closed loop.** The harness holds each enable of the DUT for one tick before it acts (REQ-ACT-DELAY-01), so the state
of the FETs in the first tick is given by the run. With `off` both FETs are open in the first tick, and the requested
current flows only once the DUT has turned a FET on. `run_job.m` sets the initial value of the two unit delays of the
FET model for that simulation; the harness model, its build and its cache key do not change, and `result.json` says
`pack_initial_fets` `off`. The inputs of the DUT stay those of a real pack by themselves: no current before the
connection.

**Tier A.** The DUT is given the inputs of the scenario whatever its FETs do. A generated scenario has 10 nominal
ticks and then its condition, so firmware that connects after 3 s would be given a current, or a fault, while its FETs
are off: inputs no pack can have. A Tier A run of a pack that starts off therefore begins every scenario with a
lead-in of nominal input (3.70 V, 0 A, 25 °C; every command at its default) as long as the deadline, and the
scenario's own ticks follow. The faults of the scenario move with it. The lead-in is part of the log and of what is
judged; the scenario file and its evidence key are the ones without it, and the run conditions record `lead_in_s`.
`--lead-in-s 0` runs the scenarios as they are.

## How it is judged

With `initial_fets` `off` and the deadline at tick K (the last tick at or before `startup_s`):

1. An enable that is still 0 is not compared with the reference trace before the DUT turned it on for the first time,
   and never on tick K or after it. On those ticks the logged value is 0, so nothing the DUT switched on is left out.
2. From the first turn-on of an enable, and from tick K, every tick is compared as before. An enable that goes on
   while the reference holds it off, or goes off again without a fault, is a mismatch of CHK-TRACE-REFMODEL.
3. Trip flags, status and fault mask are compared on every tick, also before the connection.
4. CHK-STARTUP-CONNECT follows the trace check, with one state per enable:

| state of an enable | when | the check |
|---|---|---|
| connected | its first 1 is at or before tick K | PASS when no enable is late |
| held off | not on at tick K, where the reference trace holds it off (a tripped channel of that enable, or an invalid input) | PASS when no enable is late: nothing is owed while a protection inhibits it |
| late | not on at tick K although the reference trace expects it on | FAIL, `STARTUP_LATE` |
| pending | not turned on, and the log ends before tick K | INCONCLUSIVE, `STARTUP_PENDING` |
| undefined | not on at tick K, which follows an invalid input (REQ-FS-AFTER-01) | INCONCLUSIVE, `REQ_UNDEFINED` |

The same rule holds in the two other checks that look at an enable or at the current of a FET:
CHK-FET-CHARGE_ENABLE-DURING and CHK-FET-DISCHARGE_ENABLE-DURING leave the ticks before the connection out, and
CHK-PHYS-RESUME is INCONCLUSIVE (`STARTUP_PENDING`) instead of FAIL when a channel recovered before the pack had
connected and no current flows yet.

The check is part of the reference trace, so it is made for a scenario that verifies a trip requirement; a scenario
that verifies only the fail-safe row has no trace and no such check.

Example, a DUT that turns both FETs on at 3.0 s, deadline 5 s, tick 0.1 s:

| ticks | DUT | judged as a connected pack | judged with `initial_fets` `off` |
|---|---|---|---|
| 0 to 29 | both enables 0 | 60 mismatching samples: FAIL | not compared |
| 30 | both enables 1 | match | connected at 3.0 s, deadline 5 s: PASS |
| 31 on | follows its protection | compared on every tick | compared on every tick |

## What stays as it was

- A run that declares nothing, or `on`: the same checks in the same order with the same reason texts, the same keys in
  the run conditions, and a job with the bytes it had (`tests/python/test_start_state.py`).
- The requirement sets. The deadline is a condition of the run, not a requirement row: the shipped set is unchanged.
- The oracle reads no DUT configuration. It takes the start condition from what the run declares.

## Limits

- The deadline is a value the user declares. A long deadline excuses a late connection up to it; the value is in the
  run conditions of every result.
- This document covers the start. How the pack answers a command from outside (a shutdown request, a charger) or a
  condition of its own is declared as response rules and judged the same way, as "event, expected state, time"
  ([`pack_responses.md`](pack_responses.md), 2026-11-18); a command no rule names is still recorded and not judged
  (CHK-COMMAND-RESPONSE).
- Firmware whose FET policy differs from the requirement set stays FAIL where it differs, as it should: for example
  firmware that turns both FETs off for a fault of one direction, where REQ-FET-LOGIC-01 and -02 keep the other on.
- The lead-in of Tier A is nominal input. A test of what firmware does when a fault is already there at power-up is a
  scenario of its own, run with `--lead-in-s 0`.

## What was checked on 2026-11-17

- `tests/python/test_start_state.py` (45 tests): the rule on hand-made logs with two short rules, tick by tick; the
  enable checks of a trip and the resume check; the conditions; the lead-in; the job, the judge of a closed-loop run
  folder and the contracts; the command line; the shipped example as a DUT that holds its enables off for 3 s.
- `tests/python/test_app_start_state.py` (3 tests): page ①, the pack section of a queued run and the conditions of a
  Tier A suite.
- `engine/tests/test_initial_fets.m` (MATLAB R2026a): no current in the first tick with `off`, the same logs as before
  without the key and with `on`, the same harness for all of them, and no trace of one run's start state in the next.
- The generated Tier A suite of the shipped example (174 scenarios): 167 PASS, 0 FAIL, 7 INCONCLUSIVE without the
  condition and with `--initial-fets off --startup-s 5` alike.
