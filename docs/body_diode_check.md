# The body diode limit of a back-to-back FET pair (CHK-BODY-DIODE)

## 한국어 요약

- **무엇**: 충전 FET과 방전 FET이 back-to-back으로 직렬인 팩에서, 한쪽 FET만 꺼진 채 반대 방향 전류가 흐르면 그 전류는
  꺼진 FET의 바디 다이오드를 지납니다. 과전압(COV) 트립 뒤 충전 FET이 꺼진 채 방전하는 경우가 대표적입니다. 이때 다이오드의
  전력(순방향 전압 × 전류)이 사용자가 정한 한계를 넘으면 FAIL로 판정하는 검사 `CHK-BODY-DIODE`를 더했습니다(2026-11-24).
- **누가 값을 넣나**: 사용자입니다. FET 데이터시트의 소스-드레인 다이오드 순방향 전압과, 그 FET이 견디는 전력을 앱 ⑤ 화면(접힌 칸 "Body diodes and regeneration", 2026-11-29까지는 ① 화면)
  "Body diodes of the FETs"에 적습니다. 칸의 처음 값(1 V, 2.5 W, 0 s)은 자리 표시이고 어떤 FET의 데이터도 아닙니다.
- **언제 검사하나**: "Back to back" 체크박스를 켠 팩의 폐루프 실행만 검사합니다. 끄면 아무것도 검사하지 않고, 실행과 기록은
  전과 같습니다. Tier A 실행은 검사하지 않습니다(팩 전류가 FET 상태에 따라 바뀌지 않으므로).
- **무엇을 하지 않나**: 팩 모델에는 다이오드가 없습니다. 순방향 전압은 적은 숫자 그대로이고(전류·온도에 따라 바뀌지 않음),
  FET의 발열과 온도는 계산하지 않으며, 부하 쪽 전압이 다이오드만큼 낮아지지도 않습니다. 검사는 "얼마의 전류가 얼마 동안
  바디 다이오드로 흘렀는가"를 말합니다. 복귀 임계값이나 FET을 고를 때 쓰는 숫자입니다.
- **외부 명령이 있는 실행 (2026-12-05 변경, 리드 결정)**: 충전기 연결을 펌웨어에 알리는 등 팩 밖의 명령이 있으면 요구사항
  검사는 그 명령 이전만 판정하지만, 이 검사는 실행 전체를 판정합니다. 다이오드는 명령과 상관없이 열을 내기 때문입니다.
  전에는 이 검사도 명령 이전만 봐서, 명령 뒤에 한계를 넘은 실행이 PASS로 나왔습니다.
- **선언하지 않은 실행**: 검사는 없습니다. 다만 바디 다이오드로 전류가 흐른 실행의 폴더에는 어느 FET에 얼마 동안 얼마의
  전류가 흘렀는지가 판정 없이 정보로 남습니다([`recovery_advice.md`](recovery_advice.md)).

## What is judged

A pack declares the limit in its pack section (`contracts/job/1/README.md`, `pack.body_diode`):

| key | meaning |
|---|---|
| `forward_voltage_v` | the forward voltage of the body diode, V (the source-drain diode of the FET data sheet) |
| `max_power_w` | the largest power a body diode may dissipate, W |
| `for_s` | for how long the power may be above the limit, s (default 0: for no tick) |

`bms_core/oracle/body_diode.py:body_diode_check` then gives one CHK-BODY-DIODE per closed-loop run, after every other
check of the run:

1. The current of tick k flowed with the enables the firmware gave in tick k - 1 (the plant applies an enable from the
   tick after the one that gave it). The first tick is not judged.
2. A tick counts as "through a body diode" when exactly one enable of the tick before was on and the pack current
   flows in the direction the open FET does not block: a discharge current with the charge FET off (the diode of the
   charge FET), a charge current with the discharge FET off (the diode of the discharge FET). A current below 5 mA is
   no current.
3. The current is that of the plant log at the tick. Without a plant log it is the pack current the firmware got, and
   the reason says so.
4. The power of such a tick is `forward_voltage_v` times the size of the current.
5. The logs are those of the whole run (changed on 2026-12-05, decided by the lead). A run that gave its firmware a
   command from outside the pack (the box "Tell the firmware that a charger is connected", a shutdown request) has
   its requirements judged on the part before that command, and `CHK-COMMAND-RESPONSE` says that the rest is recorded
   ([`dut_interface.md`](dut_interface.md)). A current through a body diode heats the FET whatever the pack was told,
   so this check reads the logs to the end; its reason and the one of `CHK-COMMAND-RESPONSE` say so. Until then it
   read the part before the command too, and a run whose diode went over its limit only after the command was PASS
   while its numbers, which are counted over the whole run, showed the limit exceeded.

| what the run shows | verdict, reason code |
|---|---|
| no tick passed a body diode, or the power stayed at or below the limit | PASS, `OK` |
| the power was above the limit on consecutive ticks that span more than `for_s` | FAIL, `BODY_DIODE_OVER_LIMIT` |
| the logs hold no pack current, or the run has one tick | INCONCLUSIVE, `MISSING_SIGNAL` |

The check names, for each FET, how long a current passed its body diode in all and without a break, the largest and
the mean current, the largest power, and the first tick of the stretch that broke the limit.

## How to declare it

- App: page ⑤, the fold "Body diodes and regeneration" (on page ① until 2026-11-29; moved to where a run is started, asked for by the lead), "Body diodes of the FETs" asks how the charge FET and the discharge FET are arranged (2026-11-24; it
  was a box "Back to back" before). "In series, back to back": type the forward voltage, the largest power (2.5 W to
  start with: a placeholder, not data of a FET) and, if a short peak is acceptable, the time; the runs then get this
  check. "In parallel": the pack has a charge path and a discharge path of their own, no body diode carries the pack
  current, and a run names none: no mark in its picture, no lines about a body diode in its results, no check. Until
  a person chooses, neither is declared and nothing is checked: a run then names a current that passes a body diode
  without its heat, as a scenario file that says nothing does. Page ⑤ says in the box "What the queue will run"
  which of the three holds: the check on with its limit, off because the paths are parallel, or not chosen.
- A scenario file that declares the arrangement: `pack.fet_arrangement`, `"series"` or `"parallel"` (job/1, eighth
  addition of 2026-11-24). `"parallel"` together with `pack.body_diode` is refused before a run; `"series"` states
  the arrangement only, and the check needs the limit.
- A scenario file: `pack.body_diode` with the three keys. `scenario_to_job` checks them and refuses a limit it cannot
  use (CHK-SCENARIO SCENARIO_INVALID before the engine starts).

A run that declares nothing gets no CHK-BODY-DIODE, its job has no key of it and its record is the one it was.
Its run folder still says which body diode carried a current, for how long and how much, as information and without a
verdict ([`recovery_advice.md`](recovery_advice.md), "Body diode use"); with a declared limit the numbers there are the
ones this check measures.

## In the picture of a run (pages ⑤ and ⑥)

The picture of the closed loop marks a current through a body diode while it flows, for every run and also without a
declaration: the lamp BODY DIODE of its status board with the current and the time without a break, a dashed frame
around the FET that is off and a tag under its name. With a declared diode the lamp names the power against the
limit, and the marks are in the hazard colour while the power is above it; without one the lamp says "heat not known"
and the page says where to declare the diode. The picture counts the ticks this check counts (the enables of the
tick before; `bms_core/report/circuit.py:_diode_at`, held together with this module by
`tests/python/test_circuit_diode.py`). The picture judges nothing: the verdict is CHK-BODY-DIODE
(`docs/live_run.md`, "The picture of the closed loop").

**A limit that was exceeded stays in the picture (2026-11-24).** A pulsed load passes the diode only in a part of
every period, so marks that show only while a current flows go out in every rest half, and the pack looks fine
again although the limit was exceeded long before. From the tick in which the declared limit is exceeded by the rule
of this check (the power above `max_power_w` on consecutive ticks that span more than `for_s`; with the default time
of 0 the first tick above the limit) the picture keeps saying so to the end of the run, in the live picture, the
picture of a saved run and a replay alike:

- the lamp BODY DIODE stays lit in the hazard colour and says "FAIL at 1.1 s" (the time of that tick) and
  "6.0 W > limit 2.5 W" (the largest power a diode has carried so far, against the limit), also while no current
  flows;
- the FET whose diode exceeded the limit keeps its frame in the hazard colour. While a current passes its diode the
  tag is the one it was (the current and the time without a break); while none passes it says "! limit exceeded at
  1.1 s";
- before that tick, within the limit and without a declaration nothing changes.

It is the rule and the numbers of the check (`bms_core/report/circuit.py:_diode_exceeded`): a run is FAIL
BODY_DIODE_OVER_LIMIT exactly when the picture of its last tick has the limit as exceeded, and with the time 0 the
tick is the one the check names (`tests/python/test_circuit_diode_latch.py`, on made and on random logs). The
picture still judges nothing; it shows what the check will say.

## An example (2026-11-24)

A full pack (4S4P, every group at 99 %) is charged and discharged in turn by a sine of 10 A around 0 A, the firmware
is a team firmware kept outside the repository, with its gauge. The charge raises the highest group above the
overvoltage level, the protection trips after its delay and the charge FET goes off. The discharge that follows does
not bring the cells down to the recovery level, so the charge FET stays off and the discharge current passes its body
diode: 49.5 s of the 100 s, 24.8 s without a break, up to 10 A. With a declared forward voltage of 1 V that is up to
10 W. Whether that is too much is the FET's data sheet to say; the run gives the current and the time a person needs
to choose the recovery level or the FET.

## Limits

- The forward voltage is one declared number. A real diode drops more at a higher current and less when it is warm.
- No temperature of a FET is simulated, so the limit is a power. A limit that depends on how long the power lasts is
  declared as `for_s` and one power, not as a thermal model.
- The voltage at the load is the pack voltage; it is not lowered by the diode.
- Only the two series FETs of the contract are known. A pack with a precharge path, or with more FETs in parallel,
  shares the current in a way this check does not know.
- A firmware or a gauge IC that turns the open FET on again while a current flows through its diode (body diode
  protection) shows that in its enables, and the check then sees no current through a diode from the next tick on.
