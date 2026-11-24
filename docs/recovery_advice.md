# Recovery advice and body diode use of a closed-loop run

## 한국어 요약

- **무엇**: 폐루프 실행이 끝나면 실행 폴더에 `recovery_advice.json`이 생깁니다(2026-11-24). 판정이 아니라 사람이 복귀
  전압이나 FET을 고를 때 보는 정보입니다.
- **복귀 조언**: 시나리오가 검증하는 전압 보호(COV, CUV)가 걸렸을 때, 실행 안에서 복귀했는지, 복귀 전압에 얼마나
  모자랐는지(ΔV), 그동안 꺼진 FET의 바디 다이오드로 흐른 전류와 시간(다이오드를 선언했으면 전력과 열), 복귀 전압이 달랐다면
  언제 복귀했을지를 말합니다. 다른 복귀 전압의 시점은 그 실행의 로그에서 읽은 것이라 그 복귀 시점까지는 정확하고, 복귀
  뒤의 일은 말하지 않습니다.
- **반대쪽**: 트립이 전류를 끊은 뒤 전류가 없는 동안 전압이 스스로 되돌아간 값도 함께 적습니다. 복귀 전압이 그 값보다
  트립 쪽에 있으면 아무것도 바뀌지 않았는데 복귀 조건이 성립해 팩이 스스로 켜졌다 꺼졌다 합니다.
- **바디 다이오드 사용**: 꺼진 FET의 바디 다이오드로 전류가 흐른 모든 실행에 한 줄이 나옵니다(어느 FET, 합계 시간, 끊김
  없이 가장 길었던 시간, 최대 전류). 다이오드를 선언하지 않은 실행과 보호가 걸리지 않은 실행도 포함하며, 선언이 없으면
  "① 화면에서 다이오드를 선언하면 열을 보고 판정받을 수 있다"는 안내가 붙습니다.
- **어디서 보나**: `run-b` 명령의 출력, HTML 리포트의 해당 실행, 앱의 ⑥ 결과 화면. ⑥ 화면에서는 복귀 전압을 하나 넣어
  같은 시나리오를 바로 다시 돌릴 수 있습니다. 그 값은 그 실행에만 쓰이고(요구사항 세트의 사본 한 개와 DUT 설정의 한 칸),
  어떤 파일도 바뀌지 않습니다.
- **무엇이 아닌가**: 검사가 아닙니다. 검사 id와 사유 코드가 없고 판정을 바꾸지 않으며, 실행 기록(`run_record.json`)의 키도
  그대로입니다.

## Why

A protection that has tripped holds one FET off until its recovery condition is complete. Where the recovery level
sits is a choice, and both of its sides show in a run:

- **Too far from the trip level.** After an under-voltage trip the discharge FET is off. A charger then charges the pack
  through the body diode of that FET until the lowest cell has reached the recovery level, and the diode heats for all of
  that time ([`body_diode_check.md`](body_diode_check.md)). After an over-voltage trip it is the charge FET and a
  discharge.
- **Too near.** The trip cuts the current, the cell voltage returns towards its rest value, and a recovery level on the
  wrong side of that value is reached without anything having changed: the pack switches on and off by itself.

The checks of a run say whether the firmware recovered when its requirement says it should. They do not say how far the
run was from a recovery, or what another level would have done. This does.

## What a run folder gets

After `bms_core.tier_b.run_tier_b` has judged a closed-loop run, `bms_core/recovery.py` writes `recovery_advice.json`
next to the logs (contract [`contracts/recovery_advice/1`](../contracts/recovery_advice/1/README.md)):

- one entry for every trip requirement the scenario verifies on a voltage channel (COV, CUV) whose channel tripped;
- the body diode use of the run, when a current passed a body diode.

A run with neither has no file. The run record does not change and names no file: its key sets are pinned by tests and
compared by the closed-loop regression gate, and this is not evidence about the DUT. It is written for the whole run,
also for the part after a command from outside that the checks leave unjudged, and for a requirement that does not
apply to the run's conditions.

## One entry (`bms_core/oracle/recovery_advice.py`)

For the first trip of the channel:

| what | how it is read |
|---|---|
| the trip, and whether and when the channel recovered | the trip flags the firmware gave; an invalid input ends what is read |
| the closest value | the value the signal came closest to after the trip on the recovery side: the highest lowest-cell voltage for CUV, the lowest highest-cell voltage for COV; `short_by` is what was missing to the recovery level |
| the body diode | the FET the protection holds off (`expected_outputs.while_tripped` of the requirement) and the current of the other direction while that FET was off: the current of tick k with the enables of tick k - 1, a current below 5 mA is none, the plant log first. The reading of CHK-BODY-DIODE, so the two agree |
| power and heat | only with a declared `pack.body_diode`: forward voltage times current, summed over the ticks; the time above the declared limit |
| the table of levels | the present level, then other levels towards the trip level on a step of 0.05 V that the run reached, and the level furthest from the trip level at which the run would have recovered (the highest one for CUV, the lowest one for COV; rounded towards the trip level to 1 mV) |
| the other side | when the trip cut a current and ticks without current follow: the value the signal returned to, after how long, and whether it was still moving when they ended |

**The table is exact for the run.** Until a channel recovers, nothing the pack does depends on its recovery level: the
FET stays off, and the signal and the current are what the scenario and the cells make them. The tick of another level
is the one at which the platform's reference model recovers when its requirement carries that level: the float32 value
the firmware got, the level inclusive, a run of ticks without a break that starts after the trip tick, as long as the
recovery time of the requirement. A test puts every row into the reference model and compares the tick; two closed-loop
tests run the scenario again with a level of the table and get the predicted tick.

It says nothing about what follows that recovery. With the FET back on, the run would have gone on differently.

## Body diode use (`bms_core/oracle/body_diode.py`, `body_diode_use`)

For every FET whose body diode carried a current in the run: the time in all, the longest time without a break and when
it began, the largest and the mean current. With a declared diode also the largest power, the heat and the time above
the limit; these values are the ones CHK-BODY-DIODE measures. Without a declaration the line ends with what to do:
declare the diode on page ① (`pack.body_diode` of a scenario file) to see its heat and have it judged. CHK-BODY-DIODE
itself is unchanged: it runs only for a run that declares the limit.

The line of a made log of the tests (`tests/python/test_recovery_run.py`: the charge FET off, two stretches of 24.8 s of
discharge):

```
body diode of the charge FET: 49.6 s in all, 24.8 s without a break, up to 10.00 A (a discharge current while the
charge FET was off, 8.01 A on average; the longest stretch began at 6 s). The run declares no body diode, so its heat
is not known and nothing judges it: declare the diode on the pack page of the app (pack.body_diode of a scenario file)
to see its heat and have it judged.
```

## Where it is shown

- **Command line**: `run-b` prints the lines after the checks of the run.
- **Report**: a section under the checks of a run that has the file. A report of runs without it is byte for byte the
  report it was.
- **Page ⑥**: a card per entry (the title, the three figures, the sentences on the diode, the table, a chart of the
  signal with the trip level, the recovery level and the level that is tried, and the other side over the runs of the
  session), then the body diodes of the run. A run folder of before 2026-11-24 has no file; the page works the advice
  out from its logs and writes nothing.

## Trying another level on page ⑥

"Run this scenario again with it" queues the scenario of the run once more with one recovery level changed
(`bms_core/recovery.py:trial_inputs`):

- the DUT configuration of that run gets the level in the slot of the channel;
- judging uses a copy of the run's requirement set with that one level changed, written under the app's own folder
  (`runs/ui/trial/<run>/`). Its id ends with `-TRIAL-<channel>-REC-<level>` and its note says what was changed and
  for which run;
- no file is changed: not the requirement set, not a gauge settings file, not the first run.

When the second run is done, the page puts the two next to each other (recovered at, diode time, heat). A level on the
tripping side of the trip level, a derived safety profile and a trial of a trial are refused with a sentence.

If the second run shows no change, the firmware may not take this level from the DUT configuration: a firmware with
its own constants keeps them. The button is offered for runs the app started in the session, because the app keeps
their scenario, DUT and requirement set.

## What it does not know

- The pack model: the voltages of a nearly empty or nearly full cell are where the cell model is least accurate
  ([`plant_model_accuracy.md`](plant_model_accuracy.md)). A time such as "2.80 V after 26 s" is that of the model.
- The diode: the pack model has none. The forward voltage is the declared number, and no temperature of a FET is
  simulated ([`body_diode_check.md`](body_diode_check.md)).
- Other channels: the advice is given for COV and CUV. The current and temperature channels recover on another signal
  than the one a body diode current moves.
- Later trips: an entry describes the first trip of its channel and counts the others.
- The return after a cut is what one run showed. A larger load returns further, and a short stretch without current is
  still moving when it ends (the entry says so).

## Commands and tests

```
py -3.12 -P -m bms_core run-b <scenario.yaml> --reqset <set.yaml> --adapter python     # prints the lines, writes the file
```

Tests: `tests/python/test_recovery_advice.py` (made logs against the reference model, the body diode use against
CHK-BODY-DIODE), `test_recovery_run.py` (the file and its contract, the command line, the report, the trial inputs),
`test_recovery_advice_closed_loop.py` (the shipped DUT and pack model with the Python engine: a level of the table
recovers on the predicted tick, for CUV and for COV), `test_app_recovery_advice.py` (page ⑥ and the trial).
