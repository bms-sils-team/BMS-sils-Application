# A charge current that the open charge FET refuses (CHK-REFUSED-CHARGE)

## 한국어 요약

- **무엇**: 충전 FET이 꺼져 있으면(과전압 트립 뒤가 대표적) 충전 방향 전류는 팩으로 들어갈 길이 없습니다. 채널은 꺼져 있고
  충전 FET의 바디 다이오드는 방전 방향으로만 통합니다. 팩 모델은 그 전류를 흐르지 않게 할 뿐입니다. 충전기라면 전압을
  유지하고 전류가 0이 되어 끝나지만, 회생하는 부하(제동 중인 모터 드라이브)는 스스로 멈추지 않으므로 그 전류가 팩 단자의
  캐패시턴스를 충전하고 전압이 dV/dt = I / C로 오릅니다. 이 전압은 꺼진 충전 FET의 드레인-소스에 걸립니다(방전 FET은 켜져
  있음). 이 상황을 FAIL로 판정하는 검사 `CHK-REFUSED-CHARGE`를 더했습니다(2026-11-24).
- **누가 값을 넣나**: 사용자입니다. 앱 ⑤ 화면의 접힌 칸 "Body diodes and regeneration"(2026-11-29까지는 ① 화면) 안
  "Regeneration into an open charge FET"에 팩 단자의 캐패시턴스(부하 쪽 입력
  캐패시터)와 충전 FET이 견디는 드레인-소스 전압(FET 데이터시트)을 적습니다. 칸의 처음 값(1000 µF, 40 V)은 자리 표시이고
  어떤 부하나 FET의 데이터도 아닙니다.
- **언제 검사하나**: 체크박스를 켠 팩의 폐루프 실행만 검사합니다. 충전기로 하는 실행은 켜지 않습니다. 끄면 아무것도 검사하지
  않고, 실행과 기록은 전과 같습니다.
- **경로가 따로인 팩 (2026-11-29, 리드 결정)**: FET 배치가 "In parallel"(충전 경로와 방전 경로가 따로, 경로마다 FET
  하나)인 팩은 판정하지 않습니다. 부하가 돌려주는 전류는 방전 경로로 팩에 들어가고(FET은 켜져 있으면 양방향, 꺼져 있어도
  바디 다이오드로 역방향이 흐름) 꺼진 충전 FET이 막지 않으므로 단자 전압이 오르지 않습니다. 앱에서는 체크박스가 잠기고
  이유가 한 줄로 나옵니다. 팩 모델은 경로가 하나라 그 전류를 흐르지 않게 하므로, 그런 팩이 받았을 충전이 실행에는 없다는
  것을 ⑤ 화면과 실행 폴더가 알립니다.
- **어느 요청부터 판정하나 (2026-11-29 변경, 리드 결정)**: 부하가 팩에 붙을 수 있는 순간부터입니다. FET이 켜진 채 시작하는
  팩(기본값)은 처음부터 판정하고, 펌웨어가 충전 FET을 한 번도 켜지 않아도 판정합니다. 충전기가 있을 때만 충전 FET을 켜는
  펌웨어가 부하 중에 회생 전류를 받지 못하는 경우가 여기에 듭니다. FET이 꺼진 채 시작하는 팩은 펌웨어가 두 FET 가운데
  하나를 처음 켠 뒤부터 판정합니다. 전에는 펌웨어가 충전 FET을 한 번 켠 뒤의 요청만 판정해서, 한 번도 켜지 않는
  펌웨어는 "판정하지 않음"과 함께 PASS였습니다.
- **선언하지 않은 실행 (2026-11-29 추가)**: 검사는 없습니다. 다만 부하가 전류를 돌려주는 실행(요청에 방전 구간과 충전
  구간이 모두 있음)에서 충전 FET이 꺼져 있었다면, 얼마 동안 얼마의 전류가 들어가지 못했는지가 실행 폴더에 판정 없이
  남습니다(`recovery_advice.json`의 `refused_charge_use`; ⑥ 화면과 리포트가 보여 줍니다). 앱 ⑤ 화면은 실행 전에, 고른
  부하가 전류를 돌려주는데 선언이 없으면 검사하지 않는다고 알립니다.
- **무엇을 하지 않나**: 팩 모델에는 버스가 없습니다. 검사는 "아무것도 그 전류를 받아 주지 않는 경우"의 추정입니다. 부하의
  자체 과전압 제한, 제동 저항, 단자의 서지 흡수 소자는 들어 있지 않습니다. FET이 전류가 흐르는 중에 꺼지는 순간의 인덕턴스
  에너지도 추정하지 않습니다. 실제 부하의 캐패시턴스에서는 한 틱(0.1 s)보다 훨씬 짧은 몇 ms 안에 한계에 닿으므로, 검사는
  "한계에 닿는가, 얼마나 빨리"를 말하고 "얼마까지 오르는가"는 말하지 않습니다.

## What is judged

A pack declares the source in its pack section (`contracts/job/1/README.md`, `pack.regeneration`):

| key | meaning |
|---|---|
| `bus_capacitance_f` | the capacitance between the pack terminals on the load side of the FETs, F |
| `max_fet_voltage_v` | the largest voltage the open charge FET takes between drain and source, V (its data sheet) |

The declaration says that the source of the charge current of the run does not stop by itself. With it,
`bms_core/oracle/refused_charge.py:refused_charge_check` gives one CHK-REFUSED-CHARGE per closed-loop run, after every
other check of the run (after CHK-BODY-DIODE when the run declares that too):

1. The request of tick k met the enables the firmware gave in tick k - 1 (the plant applies an enable from the tick
   after the one that gave it). The first tick is not judged.
2. A tick counts as refused when the charge enable of the tick before was off and the scenario asks for a charge
   current (above 5 mA). The request is the one of the job (`stimulus.request` on the tick grid). The log is the one
   of the whole run, also after a command from outside the pack, like CHK-BODY-DIODE
   ([`body_diode_check.md`](body_diode_check.md), item 5; changed on 2026-12-05, decided by the lead).
3. A request counts from the tick at which a load can be on the pack (changed on 2026-11-29, decided by the lead).
   A pack that starts with its FETs on, the default, is connected from the first tick, so every request counts, also
   against a charge FET the firmware never turns on: firmware that keeps its charge FET off while a load runs (on
   only with a charger, for example) refuses the regeneration of that load from the start. A pack that starts with
   its FETs off (`pack.initial_fets: off`) counts from the first tick after the firmware had one of its two FETs on:
   with the discharge FET on a load runs and can return current. A request before that is not judged, and the reason
   says for how long it stood. Until 2026-11-29 a request counted only after the firmware had turned its charge FET
   on once, so firmware that never did was PASS with every request named as not judged.
4. The estimate is a capacitor at the terminals that is level with the pack while the charge FET is on. A refused
   tick adds request x tick period / C to its voltage above the pack; a tick in which the scenario asks for a
   discharge takes that much off again, never below zero; the charge FET turning on sets it to zero.

| what the run shows | verdict, reason code |
|---|---|
| no request was refused, or the estimate stayed at or below the limit | PASS, `OK` |
| the estimate was above `max_fet_voltage_v` at a tick | FAIL, `REFUSED_CHARGE_OVER_VOLTAGE` |
| the conditions of the run hold no requested current, or the run has one tick | INCONCLUSIVE, `MISSING_SIGNAL` |

The check names the largest refused current, how long requests were refused in all and without a break, the charge
that found no way into the pack, and, for a FAIL, how long after the refusal began the limit is reached.

## How to declare it

- App: page ⑤, the fold "Body diodes and regeneration" (on page ① until 2026-11-29; moved to where a run is started,
  asked for by the lead), "Regeneration into an open charge FET": tick the box, then type the capacitance in µF and
  the voltage. With the FETs "In parallel" the box cannot be ticked (below).
  Page ⑤ names the declaration of the pack it uses: the box of what the queue will run has the line "Refused charge
  check: on, limit ...". Without a declaration the box says nothing of it, unless a selected load returns current (its
  request has a discharge part and a charge part, and it is no charger): then a note says that this run is not checked
  for it and that the box of the fold below turns the check on (2026-11-29).
- A scenario file: `pack.regeneration` with the two keys (the capacitance in farads). `scenario_to_job` checks them and
  refuses a declaration it cannot use (CHK-SCENARIO SCENARIO_INVALID before the engine starts).

A run that declares nothing gets no CHK-REFUSED-CHARGE, its job has no key of it and its record is the one it was.
Since 2026-11-29 its run folder still says what was refused, as information and without a verdict: when the load of
the run returns current and asked to charge while the charge FET was off, `recovery_advice.json` holds
`refused_charge_use` (for how long in all and without a break, the largest refused request, the charge that found no
way into the pack) with a line that says that nothing judges it and where to declare the load
([`recovery_advice.md`](recovery_advice.md), "Refused charge"). With a declaration the block is there too, and its
numbers are the ones this check measures. A run with a charger, and a run whose request only charges, get no such
block: a charger stops by itself.

## An example (2026-11-24)

The run of the body diode example (`docs/body_diode_check.md`): a full pack (4S4P, every group at 99 %) is charged
and discharged in turn by a sine of 10 A around 0 A. The overvoltage protection trips at 7.0 s and the charge FET
goes off. From 7.1 s on the charging half of every period is refused: 43.6 s of the 100 s, 24.7 s without a break, up
to 10 A. Declared as a load that regenerates, with 1000 µF at the terminals and a FET that takes 40 V (example
numbers, no data of a part), the first refused request (7.29 A) is 40 V above the pack after 5.5 ms: FAIL. The 0.8 s
of charge request before the firmware first connected the pack (it starts with its FETs off) are not judged.

What a person takes from it: a pack that opens its charge FET against a source that cannot stop needs something else
to take the current or to stop the source first (a limit of the source, a signal to it before the trip, a brake
resistor). Which of these a system has is outside this check.

## A pack with separate charge and discharge paths (since 2026-11-29, decided by the lead)

Such a pack is not judged, whatever the run declares. The check is about a current that the open charge FET
refuses, and with separate paths the charge FET is not in the way of a load:

| arrangement | discharge with the charge FET off | a load returns current with the charge FET off |
|---|---|---|
| in series, back to back (one path) | through the body diode of the charge FET: CHK-BODY-DIODE | no way into the pack: the voltage at the terminals climbs, CHK-REFUSED-CHARGE |
| in parallel (a path of its own for each direction, one FET in each) | through the discharge FET, no body diode | back through the discharge path into the pack: nothing is refused, no check |

A FET conducts both ways while it is on, and through its body diode in the reverse direction while it is off. The
single FET of a discharge path therefore does not block the current a load returns: it charges the pack whatever the
charge FET does, also after an overvoltage trip, and with the discharge FET off it flows through the body diode of
that FET. None of this is in the pack model, which has one path and lets a charge current vanish while the charge FET is
off. So a run with separate paths gets no CHK-REFUSED-CHARGE (`bms_core/oracle/applicability.py:regeneration_of`),
the app does not let the box be ticked and says why in one line, and the run folder says that the pack model did
not let that current into the pack (`recovery_advice.json`, `refused_charge_use.text`). A pack whose discharge path
does block a charge current (a diode or a second FET in it) behaves like a pack with one path for this check.
Until 2026-11-29 a run with separate paths was judged like any other.

## Limits

- The estimate knows two numbers. It does not know the source: whether it limits its own voltage, how fast it reacts,
  whether a brake resistor or a suppressor diode sits at the terminals.
- Nothing is simulated: the pack model has no bus, and the voltage of the picture and of the logs is the pack voltage.
- The moment of the turn-off under current (the energy of the inductance in the path) is not estimated.
- The limit is reached far below one tick with the capacitance of a real load, so the check says whether and how
  soon, not how high.
- The voltage across the open charge FET is taken as the voltage above the pack. What else at the terminals sees the
  raised voltage (a pin of an IC, the gate drive of the other FET) is not judged; a person who knows a lower limit of
  such a part declares that number.
- Only a charge request against an open charge FET is judged. A discharge request against an open discharge FET
  leaves the load without current, which is what that protection is for.
