# The verdict summary of a run

*2026-12-03. Asked for by the lead from the samples of that day, for a demo of the app in a room: the verdict of a
run was hard to tell from the many lines of page ⑥.*

## 한국어 요약

- ⑥ Results와 리포트는 폐루프 실행마다 맨 위에 **판정 띠**와 **카드 4개**를 보여 줍니다. 새로 판정하는 것은 없습니다.
  모든 숫자는 실행 폴더에 이미 있던 것(검사, 회복 조언, job, 로그)입니다.
- 판정 띠: 판정, 검사 수, 이유 한 문장(영어), 검사를 짧게 줄인 칩 네 개까지(한글), 모델 구간 배지.
- 카드 ① **Body diode load · V_DS**: 바디 다이오드로 흐른 전류와, ⑤에 입력한 V_SD로 계산한 전력·발열·시간을 한계와
  비교합니다(CHK-BODY-DIODE). 아래 칸은 회생 부하가 꺼진 충전 FET에 만드는 전압입니다(CHK-REFUSED-CHARGE).
- 카드 ② **Recovery level**: 판정이 아닌 조언입니다. 트립 뒤 셀이 저절로 돌아온 값(그보다 가까운 회복 전압은 켜졌다
  꺼짐)과, 그 너머의 회복 전압마다 다이오드가 전류를 나르는 시간을 보여 줍니다.
- 카드 ③ **Reaction**: 트립에서 전류가 끊길 때까지(CHK-PHYS-CUTOFF)와 트립 시각(CHK-TRIP-LATENCY).
- 카드 ④ **Fault response**: 판정이 아닌 관찰입니다. 실행에 있던 결함(NaN, 버스 끊김), 펌웨어가 안전 상태로 간 시각,
  전류가 멈춘 시각.
- 작은 설명은 발표를 위해 한글이고, 글자 크기는 "Large text" 스위치를 따릅니다. ⑥의 나머지는 "Checks, picture and record"
  스위치 아래에 접혀 있습니다. 리포트 첫 장에는 폐루프 실행의 표가 있습니다.

## What it is

`bms_core/report/verdict_summary.py` reads a run folder of tier B: the checks of `run_record.json`, its recovery
advice (the file `recovery_advice.json` as the report reads it; page ⑥ hands in the document that
`bms_core.recovery.advice_of_folder` works out from the logs of a folder written before the file existed, as the
module of the report does not import the modules of a run), `job.json` (what the run declared and the faults it had)
and the columns of `signals.csv` and `plant.csv` that the cards need. It writes one band and four cards as HTML with their own style. Page ⑥ shows them
on top of a closed-loop run (`_verdict_summary` of `app/streamlit_app.py`), and the report on top of every
closed-loop run and as a table on its first page ("Closed-loop runs at a glance").

Nothing here is a verdict. The verdict, the counts and the tags of cards 1 and 3 are those of the checks of the run;
card 2 is the recovery advice, which is information; card 4 is what the logs show after a fault.

## The band

* The verdict and the counts of the checks.
* One sentence on why, in English like the rest of the app: for a FAIL the first failing check in the order trip
  time, cutoff, response of the pack, body diode, refused charge, fail-safe, recovery, the others; for an
  INCONCLUSIVE the first check not judged (a firmware in its safe state before any condition, a start of a condition
  inside the tolerance band, a recovery condition that never held, a run outside the model range, a response still
  pending); for a PASS the channels that tripped, if any.
* At most four short lines on the checks (Korean), the failing ones first, then those not judged, then the passing
  ones; lines that say the same are said once, and the rest is counted ("외 n개").
* A badge of the model range: the plant envelope of the record (inside or outside, the SOC the run went through and
  the SOC range the cell model was validated in). Outside it, the cell voltages are model values outside the range they
  were checked in.

## The cards

| Card | What it shows | From |
|---|---|---|
| 1 Body diode load · V_DS | The FET whose body diode carried most, its current, the time, and with a declared diode the power (V_SD × current), the heat and the time above the limit; without a declaration the time and where to declare it. Below: a declared regenerating load, the current the open charge FET refused, for how long, and the time to the V_DS limit with the declared capacitance; one line when nothing is declared; neither for a pack with separate paths | CHK-BODY-DIODE, `body_diode_use`, CHK-REFUSED-CHARGE, `refused_charge_use` |
| 2 Recovery level | The first tripped voltage protection: the value the cells came back to by themselves after the trip cut a current, a scale of the recovery levels near the present one with the time through the diode for each, and the levels that fit (beyond that value, reached in the run, and within the diode limit with its allowed time). When none fits: the level with the shortest time through the diode and the current at the limit | the advice of `recovery_advice.json` |
| 3 Reaction | The first protection that tripped before any safe state: its trip, the moment from which no current flowed, and the time of the trip against its window | CHK-PHYS-CUTOFF, CHK-TRIP-LATENCY, CHK-ONSET, the trip flags of `signals.csv` |
| 4 Fault response | A fault of the run (an invalid input, a lost bus): when it came, when the firmware went to its safe state or turned both FETs off, and when the current at the terminals stopped (below 0.05 A), or that it did not. A scenario that verifies REQ-FS-INPUT-01 adds the verdict of CHK-FS-ON-INVALID | `faults` and `stimulus.bus_lost` of the scenario of the record (else of `job.json`), `signals.csv`, `plant.csv` |

A firmware in its safe state may set the flags of every channel (the fail-safe outputs of REQ-FS-INPUT-01); those
flags are not read as trips of a protection. When three or four cards apply, they stand two by two, a card that does
not apply in grey; otherwise the cards that apply stand with one line for each of the others.

## What it does not do

* It judges nothing. A fault switched on while a run goes on is in no requirement the scenario verifies, so card 4
  observes it and gives no verdict. Faults of a pack with a gauge IC are the lost bus only (the NaN switch is for
  firmware that reads its sensors itself, as decided on 2026-11-24).
* The recovery levels of card 2 are those of the advice: exact for the run up to the recovery, nothing about what
  would have followed it.
* The heat of a body diode is the declared forward voltage times the current over time; no temperature of a FET is
  simulated, and the limit is a power with an allowed time, as CHK-BODY-DIODE judges it.
* The voltage across the open charge FET is the estimate of CHK-REFUSED-CHARGE (the declared capacitance charged by
  the refused current); the pack model has no bus.

## Tests

`tests/python/test_verdict_summary.py`: the band and the cards of a run with a body diode above its limit, a fitting
recovery level and one on the near side, a regenerating load, a diode without a declaration, a fault (NaN and a lost
bus, and a firmware that does not cut), a run with nothing to show, escaping and the wording rule, page ⑥ with its
fold, and the report with its table.
