# Responses of the pack: what its FETs do after a command or a pack condition

A run can declare how its pack answers a command from outside (a shutdown request, a charger) or a condition of its
own (below a voltage for a time), as rules of the form "when this happens, these FETs are in this state within this
time" (decision of the team lead of 2026-11-17: declared once for the pack, on page ③ of the app, in a form that
holds for gauge ICs whose shutdown has other thresholds and times). Code: `bms_core/oracle/responses.py` (the rules
and their judging), `bms_core/oracle/reference_model.py`, `checks.py`, `physical.py` (where the rules reach the
checks), `bms_core/oracle/applicability.py` (the conditions of a run), `bms_core/evidence/suite.py` and
`bms_core/tier_b.py` (which part of a run is judged), `bms_core/cli.py` (`--responses`) and page ③ of
`app/streamlit_app.py`.

## 한국어 요약

- **왜 필요한가**: 요구사항 세트는 보호가 언제 동작하는지만 말합니다. 팩이 밖에서 온 명령(셧다운 요청, 충전기 연결)이나
  자기 조건(전압이 얼마 이하로 얼마 동안)에 어떻게 응답하는지는 게이지 IC와 펌웨어마다 달라서 세트에 없습니다. 그래서
  지금까지는 첫 명령 전까지만 판정하고 그 뒤는 기록만 했습니다.
- **무엇을 정하나**: 팩의 "응답 규칙"입니다. 규칙 하나는 "이 일이 생기면, 이 FET들이 이 상태가 된다, 이 시간 안에"입니다.
  - 시작 조건은 두 종류입니다. **명령**(예: 셧다운 요청 = 1)과 **조건**(DUT 입력 신호, 임계값, 지속 시간. 예: 최소 셀
    전압 ≤ 2.3 V가 2초 지속).
  - 결과는 충전 FET·방전 FET 각각의 켜짐/꺼짐과 응답 기한, 그리고 "이 응답으로 팩이 꺼진다(shut down)" 표시입니다.
- **다른 제조사의 게이지 IC**: 규칙은 칩 내부 동작이 아니라 팩이 밖에서 보이는 응답으로 적습니다. 칩마다 다른 임계값과
  지연은 규칙의 숫자가 되고, 단계가 둘인 칩은 규칙을 두 줄 적습니다. 판정기는 어떤 칩인지 알 필요가 없습니다.
- **어디서 정하나**: 앱 ③ 화면 맨 아래 "Responses of the pack"에서 한 번 정하면 모든 실행에 적용됩니다. 명령줄은
  `--responses 파일`, 폐루프 시나리오 파일은 `pack.responses`입니다.
- **판정**
  - "꺼짐" 규칙: 펌웨어가 그 FET을 끈 틱부터(늦어도 기한부터) 꺼져 있어야 합니다. 다른 규칙이 "켜짐"으로 풀 때까지입니다.
  - "켜짐" 규칙: 꺼 두던 규칙이 끝나고, 아직 꺼져 있는 FET은 펌웨어가 켤 때까지(늦어도 기한까지) 비교하지 않습니다.
    그 뒤로는 전과 같이 보호 규칙대로 판정합니다(FET 시작 상태와 같은 규칙).
  - 새 검사 `CHK-PACK-RESPONSE`가 응답마다 하나씩 나옵니다. 기한 안이면 PASS, 넘으면 FAIL(`RESPONSE_LATE`), 기한 전에
    실행이 끝나면 INCONCLUSIVE(`RESPONSE_PENDING`)입니다.
  - "팩이 꺼진다"고 한 규칙의 응답 뒤로는 트립 플래그·상태·고장 마스크를 비교하지 않습니다(꺼진 팩은 셀을 감시하지
    않음). FET 상태는 끝까지 비교합니다.
  - 규칙이 다루지 않는 값의 명령이 오면 그 틱부터는 전과 같이 기록만 합니다(`CHK-COMMAND-RESPONSE`). 바디 다이오드와
    회생 검사는 예외로 실행 전체를 판정합니다(2026-12-05).
- **그대로인 것**: 규칙을 정하지 않은 실행은 검사 목록, 사유 문장, 기록 키, job 파일 바이트까지 전과 같습니다. 요구사항
  세트도 그대로입니다.
- **주의**: 규칙은 사용자가 선언한 기대 동작입니다. 요구사항 세트의 FET 논리와 다른 정책도 규칙으로 적을 수 있으므로,
  결과는 "요구사항 세트 + 선언한 규칙"에 대한 것입니다. 규칙은 모든 결과의 실행 조건에 기록됩니다.

## Why

The requirement set describes the protections: when a channel trips and which enable follows it (REQ-FET-LOGIC-01 and
-02). A pack does more. It shuts down when the system asks it to; it opens its charge path for a charger; a gauge IC
shuts it down below a voltage of its own after a time of its own. No row of the set says any of this, and it differs
from one gauge IC and one firmware to the next: the shutdown of one chip has a FET off time and a delay, another has
one threshold with one time, a third two stages. Until now a run was therefore judged up to its first command from
outside, and everything after it was recorded and not judged (CHK-COMMAND-RESPONSE, INCONCLUSIVE).

## A rule

| part | meaning |
|---|---|
| `id` | a short name of the rule (lower-case letters, digits, hyphens); it names the rule in the results |
| `when`, a command | `command` (one of the commands from outside: `shutdown_request`, `charger_present`, `charge_request`, `discharge_request`, `button`, `fault_reset`, `heartbeat`, ...) and `value` (default 1): the trigger is the tick in which the command takes the value |
| `when`, a pack condition | `signal` (a DUT input: `max_group_voltage_v`, `min_group_voltage_v`, `pack_current_a`, `temperature_c`), `operator` (`>=` or `<=`), `threshold`, `for_s` (default 0): the trigger is the tick in which the input has been beyond the threshold for `for_s` without a break, as a trip qualifies; it triggers again after a break |
| `then` | `charge_enable` and / or `discharge_enable`, each `on` or `off`; an enable the rule does not name is not its business. `shut_down: true` when the pack stops working with this answer (then both enables are `off`) |
| `within_s` | the time after the trigger by which the pack has answered |

A rule is written for what the pack shows from outside, not for how a chip gets there. So the same form holds for
every gauge IC: the thresholds and the times of a chip are the numbers of its rules, and a chip with two stages has
two rules. Two examples (the numbers of the second are made up):

```yaml
responses:
  - id: shutdown-request            # the system asks the pack to shut down
    when: {command: shutdown_request, value: 1}
    then: {charge_enable: "off", discharge_enable: "off", shut_down: true}
    within_s: 0.5
  - id: shutdown-voltage            # the gauge shuts the pack down below a voltage of its own
    when: {signal: min_group_voltage_v, operator: "<=", threshold: 2.30, for_s: 2.0}
    then: {charge_enable: "off", discharge_enable: "off", shut_down: true}
    within_s: 1.0
```

YAML reads an unquoted `on` / `off` as true / false; both forms mean the state.

## Where rules are declared

- **App**: page ③, the last part, "Responses of the pack" (behind a fold that starts open; its head says how many
  rules the pack has). The rules are kept with the pack and go to every Tier A suite and closed-loop run of page ⑤;
  they can be downloaded as a file. A rule needs a name of its own: a second rule with a name the pack already has is
  not added, and the page says so and what to do (another name, or remove the rule of that name first).
- **Command line**: `--responses FILE` of `run`, `suite`, `run-b` and `suite-b` (a YAML or JSON list of rules, or a map
  with the key `responses`). `dut/responses/gauge_host_smbus_example.yaml` is the file of the shipped gauge + host
  example.
- **Closed-loop scenario**: `pack.responses` of the scenario file; the job carries the rules for the judge
  (`contracts/job/1/README.md`).

A rule that is not one is refused before a run starts, with its name and what is wrong with it.

## How a run with rules is judged

1. **`off`.** From the tick the DUT turned the enable off after the trigger, at the latest from the deadline tick, the
   enable is expected off, whatever the protections say, until a later rule turns it `on`. Before that tick it is judged
   as usual.
2. **`on`.** A rule that held the enable off ends with the trigger. An enable that is still off is not compared before
   the DUT turned it on, at most until the deadline tick; from there on it is compared with the reference trace as
   usual, so a protection can hold it off. This is the rule of a pack that starts with its FETs off
   ([`start_state.md`](start_state.md)), from a trigger instead of from the start.
3. **CHK-PACK-RESPONSE**, one for every trigger that happened, after the trace check:

| what the log shows | the check |
|---|---|
| every enable of the rule was in its state by the deadline tick | PASS |
| an enable to turn on is not on at the deadline, where a protection holds it off | PASS: nothing is owed while a protection inhibits it |
| an enable was not in its state at the deadline tick | FAIL, `RESPONSE_LATE` |
| the log ends before the deadline and the pack had not answered | INCONCLUSIVE, `RESPONSE_PENDING` |
| an enable to turn on is not on at the deadline, which follows an invalid input | INCONCLUSIVE, `REQ_UNDEFINED` |

4. **`shut_down`.** From the tick the pack has answered (both enables off, or the deadline), trip flags, status and
   fault mask are not compared any more, and the checks of the single requirements (trip latency, the enables while
   tripped, the plant checks) see the logs before that tick: a pack that is shut down does not watch its cells. The
   enables are compared to the end of the log.
5. **Commands.** A command whose value a rule names does not end the judged part of the run. A command that takes a
   value no rule names does, as every command did before: the run is judged up to that tick, and
   CHK-COMMAND-RESPONSE says that the rest is recorded. CHK-BODY-DIODE and CHK-REFUSED-CHARGE judge the whole run
   (since 2026-12-05; `docs/body_diode_check.md`, item 5).

A rule whose trigger never happens in a run changes nothing in that run.

Example, the shipped gauge + host example with its scenario `SCN-EXAMPLE-SHUTDOWN-REQUEST-01` (the request at 3.0 s;
the host opens both FETs in its third poll with the request, at 3.2 s):

| run | verdict |
|---|---|
| no rule | INCONCLUSIVE: judged for 3.0 s, 9.0 s recorded |
| `shutdown-request` within 0.5 s | PASS: both enables off from tick 32 (3.2 s), deadline tick 35 |
| the same rule within 0.1 s | FAIL: RESPONSE_LATE, and two samples of the trace (tick 31, both enables) |

## What stays as it was

- A run that declares no rule: the same checks in the same order with the same reason texts, the same keys in the
  run conditions, and a job with the bytes it had.
- The requirement sets, and the reference trace of a pack no rule touches.
- The oracle reads no DUT configuration. It takes the rules from what the run declares, and the names and defaults of
  the commands from its caller.

## Limits

- A rule is a statement of the person who declares it. It can describe a pack whose FET policy differs from
  REQ-FET-LOGIC-01 and -02, so a result of a run with rules is a result against the requirement set and its declared
  rules together. The rules are in the run conditions of every result.
- A rule knows a trigger, a state and a time. It does not know the state the pack is in: "after a charge has ended"
  or "only in a discharge session" cannot be written. Behaviour that depends on such a state stays a difference from
  the requirement set.
- After the answer of a `shut_down` rule the protections are not judged for the rest of the run, also when a later
  rule turns the enables on again: the firmware of a pack that wakes up starts anew, and the trace does not model that.
- The check belongs to the reference trace, so it is made for a scenario that verifies a trip requirement.
- The answer of a gauge IC to its own data flash (which FET off time, which delay) is not derived from a settings
  file: the person who declares the rule gives the time.

## What was checked on 2026-11-18

- `tests/python/test_pack_responses.py` (54 tests): the form of a rule; triggers of commands and of conditions; the
  deadline to the tick for `off` and for `on`; a pack that is shut down; a start with the FETs off together with a
  rule; commands no rule names; the enable checks of a trip and the resume check; the conditions, the job, the judge
  of a closed-loop run folder, the command line and the contracts; the shipped v2 example behind a host that answers
  a shutdown request; and the shipped gauge + host example, built and run with its rule file.
- `tests/python/test_app_pack_responses.py` (4 tests): page ③, the pack section of a queued run and the conditions of
  a Tier A suite.
- Recorded closed-loop runs of firmware of the kind this was made for (kept outside the repository), judged again
  with a rule for its shutdown request: the 40 s after the request, recorded only before, are judged, PASS with a
  deadline the firmware meets and FAIL with one it does not.
