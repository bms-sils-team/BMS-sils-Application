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
  "⑤ 화면에서 다이오드를 선언하면 열을 보고 판정받을 수 있다"는 안내가 붙습니다(선언하는 자리는 2026-11-29에 ①에서 ⑤로 옮겨졌습니다).
- **바꿀 수 있는 것**: 선언한 한계를 넘은 실행에는 바디 다이오드 줄 아래에 "What can be changed"가 붙습니다. 어느 FET이
  어떤 보호 때문에 꺼져 있었는지, 최대 전류·시간·전력·열을 한 문장으로 말하고, 전류·FET·상태(복귀 전압)·부품 네 곳을 그
  실행의 숫자로 한 문장씩 적습니다. 판정은 CHK-BODY-DIODE가 하고, 이 문장들은 어느 것이 옳다고 하지 않습니다.
- **어디서 보나**: `run-b` 명령의 출력, HTML 리포트의 해당 실행, 앱의 ⑥ 결과 화면. ⑥ 화면에서는 복귀 전압을 하나 넣어
  같은 시나리오를 바로 다시 돌릴 수 있습니다. 그 값은 그 실행에만 쓰이고(요구사항 세트의 사본 한 개와 DUT 설정의 한 칸),
  어떤 파일도 바뀌지 않습니다.
- **세션 값으로 쓰기**: 시험이 끝나면 ⑥ 화면에 "Use 2.800 V as the CUV recovery level of this session" 버튼이 나옵니다.
  누르면 세션의 요구사항 세트가 그 값을 담은 사본(`runs/ui/session/` 아래)으로 바뀌고 세션 DUT 설정의 해당 칸도 그 값이
  되어, 이후 ④·⑤ 화면에서 넣는 실행이 그대로 씁니다. 저장소 파일은 바뀌지 않으며, 사이드바와 ③ 화면이 사본으로 돌고
  있음을 알리고 ③ 화면에서 되돌립니다. 사람이 그 값을 골랐다는 기록일 뿐, 그 값이 옳다는 뜻이 아닙니다.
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
declare the diode on page ⑤ (page ① until 2026-11-29; `pack.body_diode` of a scenario file) to see its heat and have it judged. CHK-BODY-DIODE
itself is unchanged: it runs only for a run that declares the limit.

**What can be changed.** When the power was above the declared limit (as the check counts it: on consecutive ticks
that span more than `for_s`), the lines go on with a short block built from the numbers of the run
(`bms_core/recovery.py:diode_change_lines`): which FET was off and which protection held it off (COV the charge FET,
CUV the discharge FET, or "not known from the log" when no protection flag was set), the largest current, the time in
all and in the longest stretch, the largest power against the limit and the heat; then one sentence for each place
where the run can change. The current: what stays within the limit at the declared forward voltage. The FET: closing
it again while the current flows, where the IC or the firmware can do that (the platform does not model such a
function, and whether an IC has one is in its data sheet). The state: the recovery level of the protection that holds
the FET off, with a pointer to the recovery card of that channel. The part: a FET whose diode takes the power seen, or
a declaration with the time above the limit. The verdict is CHK-BODY-DIODE; this block calls no place the right one
and promises nothing. A run without a declaration, or within its limit, shows what it showed before.

The line of a made log of the tests (`tests/python/test_recovery_run.py`: the charge FET off, two stretches of 24.8 s of
discharge):

```
body diode of the charge FET: 49.6 s in all, 24.8 s without a break, up to 10.00 A (a discharge current while the
charge FET was off, 8.01 A on average; the longest stretch began at 6 s). The run declares no body diode, so its heat
is not known and nothing judges it: declare the diode on the run page of the app (pack.body_diode of a scenario file)
to see its heat and have it judged.
```

## Refused charge (`bms_core/oracle/refused_charge.py`, `refused_charge_use`; since 2026-11-29)

A load that returns current (a drive that brakes: its request has a discharge part and a charge part) can find the
charge FET off. The pack model lets that current vanish, and CHK-REFUSED-CHARGE judges what it would do at
the terminals only for a run that declares the load (`pack.regeneration`, [`refused_charge_check.md`](refused_charge_check.md)).
So that a run without the declaration does not go by in silence, its folder says what was refused: for how long in all
and without a break, the largest refused request, and the charge that found no way into the pack. The ticks are the
ones the check counts. A run with a charger gets no such block, and neither does a run whose request only charges.

```
charge FET off while the load asked to charge: 42.5 s in all, 9.5 s without a break, up to 10.00 A (283.39 A s that
found no way into the pack; first at 5.5 s). The pack model lets that current vanish; a load that does not stop by
itself would raise the voltage at the terminals with it. The run declares no load that regenerates, so nothing judges
it: declare the load on the run page of the app (pack.regeneration of a scenario file: the capacitance at the
terminals and the voltage the open charge FET takes) to have it judged.
```

(The numbers of a sine load of 10 A around 0 A on a 3S4P pack whose first group starts at 99 %: the overvoltage
protection trips at 5.4 s and the charge FET stays off. Run of 2026-11-29 with the shipped example on the Python
engine.)

A run with separate charge and discharge paths (`pack.fet_arrangement` "parallel") is told the same numbers with
another reading, and nothing judges them whatever the run declares (decided by the lead on 2026-11-29,
[`refused_charge_check.md`](refused_charge_check.md)). There the current a load returns comes back through the
discharge path and charges the pack; the pack model has one path and does not let it in:

```
charge FET off while the load asked to charge: 42.5 s in all, 9.5 s without a break, up to 10.00 A (283.39 A s that
found no way into the pack; first at 5.5 s). The run declares separate charge and discharge paths: there the current a
load returns comes back through the discharge path and charges the pack, whatever the charge FET does. The pack model
has one path and let that current vanish instead: the run shows less charge than such a pack would take, and nothing
judges it.
```

## Where it is shown

- **Command line**: `run-b` prints the lines after the checks of the run.
- **Report**: a section under the checks of a run that has the file. A report of runs without it is byte for byte the
  report it was.
- **Page ⑥**: a card per entry (the title, the three figures, the sentences on the diode, the table, a chart of the
  signal with the trip level, the recovery level and the level that is tried, and the other side over the runs of the
  session), then the body diodes of the run, then the charge the open charge FET refused. A run folder of before
  2026-11-24 has no file; the page works the advice out from its logs and writes nothing.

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

## Making a tried level the level of the session

A finished trial shows "Use 2.800 V as the CUV recovery level of this session", on the card of the run it was tried
for and on the view of the trial run (`bms_core/recovery.py:session_inputs`). It records a person's choice of a level;
nothing in it says that the level is right.

- The session's requirement set becomes a copy of the set the session started from with that level:
  `runs/ui/session/<first 12 characters of the base set's sha256>/<base id>-SESSION-CUV-REC-2800MV.yaml`. Its note
  says what differs from the base set. The same choices give the same bytes, so the file of a run that was judged with
  it is not written again with another content.
- The session's DUT configuration gets the level in the recovery slot of the channel. Everything else of it stays: an
  edited value, the values of a gauge settings file.
- The next runs queued on pages ④ and ⑤ use both without another step. Their run record and the report name the copy
  like any requirement set: its id, version, sha256 and path. The record keeps its keys.
- No file of the repository changes, and nothing is written under `requirements/`.
- Twice: another requirement, or the same one with another value. The copy then holds every level that differs from
  the base set (`...-SESSION-COV-REC-4050MV-CUV-REC-2800MV`). A level back at the base's own value is no change, and
  with none left the session runs with the base set again.
- A trial of the session's copy is a trial like any other. A trial of a trial copy stays refused: a trial is made from
  the set of a run, not from a value somebody is still trying.
- The sidebar and page ③ say that the session runs with a copy, of which set, with which level instead of which, and
  that it was chosen in this session. Page ③ goes back, with "Back to <base id>" or by choosing the base set: the
  slots of the DUT configuration that got a chosen level get their earlier values. Choosing another set is the change
  of a set as before (the DUT configuration is derived again).
- A level that was tried with a copy of another set than the session's is not offered; the card names the set to
  choose.
- What does not follow: a firmware that has the level as a constant of its own code, or takes it from a gauge settings
  file. Its next runs are judged against a level it does not use, and the card says so. The DUT configuration's slot
  is also left alone, with the reason on the card, when the configuration says that another requirement supplies the
  levels of that channel.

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
recovers on the predicted tick, for CUV and for COV), `test_app_recovery_advice.py` (page ⑥ and the trial),
`test_recovery_session.py` (the session's copy, twice, the way back, the refusals, a run with the copy) and
`test_app_recovery_session.py` (the button, the sidebar, page ③ and the way back).
