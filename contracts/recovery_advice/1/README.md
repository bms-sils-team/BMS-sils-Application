# recovery_advice/1: what a tripped protection and the body diodes did in a run (`recovery_advice.json`)

## 한국어 요약

`recovery_advice.json`은 폐루프 실행 폴더에 로그 옆에 생기는 파일입니다. 판정이 아니라 사람이 복귀 전압이나 FET을
고를 때 보는 정보입니다. 내용은 두 가지입니다.

- 복귀 조언: 시나리오가 검증하는 전압 보호(COV, CUV)가 실행 중에 걸렸을 때, 복귀했는지, 복귀 전압에 얼마나
  모자랐는지, 그동안 꺼진 FET의 바디 다이오드로 흐른 전류와 시간(다이오드를 선언했으면 전력과 열), 다른 복귀 전압이었다면
  언제 복귀했을지, 부하가 끊긴 뒤 전압이 스스로 되돌아간 값.
- 바디 다이오드 사용: 꺼진 FET의 바디 다이오드로 전류가 흐른 모든 실행에 대해, 어느 FET인지, 합계 시간과 끊김 없이
  가장 길었던 시간, 최대·평균 전류. 다이오드를 선언하지 않은 실행과 보호가 걸리지 않은 실행도 포함합니다.

`bms_core/recovery.py`가 쓰고(숫자는 `bms_core/oracle/recovery_advice.py`와 `bms_core/oracle/body_diode.py`의
`body_diode_use`), 명령줄, 리포트, 앱의 ⑥ 화면이 읽습니다. 실행 기록(`run_record.json`)은 바뀌지 않습니다: 키 집합이
테스트와 회귀 게이트에 고정돼 있고, 이 파일은 DUT에 대한 증거가 아니기 때문입니다. 해당 사항이 없는 실행에는 파일이
생기지 않습니다.

## Status and identity

| item | value |
|---|---|
| contract | C19 (run folder of a closed-loop run), an optional file next to `run_record.json` |
| id | `bms-sils/recovery-advice/1` (the value of the key `schema`) |
| status | in force since 2026-11-24 |
| producer | RUN: `bms_core/recovery.py` (`advice_document`, `write_advice`), called by `bms_core/tier_b.py:run_tier_b` after a run was judged |
| numbers from | ORC: `bms_core/oracle/recovery_advice.py` (`recovery_advice`), `bms_core/oracle/body_diode.py` (`body_diode_use`) |
| consumers | CLI (`run-b` prints its lines), RPT (`bms_core/report/render.py:_run_recovery`, a section of the run), UI (page ⑥) |
| schema | [`recovery_advice.schema.json`](recovery_advice.schema.json) |

## What it is and what it is not

- It is information. It has no check id, no reason code and no verdict, it is not in `contracts/check_registry.yaml`,
  and nothing gates on it. `results.checks` and `results.verdict` of the run record are the DUT's and do not change.
- `run_record.json` gets no key for it. A reader looks for the file in the run folder. The key sets of a run record are
  pinned by tests and compared by the closed-loop regression gate (`tools/regression/compare_closed_loop.py`: the whole
  `results` block, and a top-level key present on one side only).
- A run in which no verified voltage protection tripped and no current passed a body diode has no file.
- The file is written for the whole run, also for the part after a command from outside that the checks do not judge,
  and also for a requirement that does not apply to the run's conditions: it says what happened.

## Keys

Top level: `schema`, `run_id`, `scenario_id`, `reqset` (`id`, `version`, `sha256`, `trial`), `body_diode` (the
declaration of the run, or null), `fet_arrangement` (`"parallel"`, only for a run that declares separate charge and
discharge paths: the file then names no body diode), `what_it_is` (one sentence that says it is no verdict), `advice` (a list, one entry
for every verified trip requirement of a voltage channel that tripped), `body_diode_use` (only when a current passed a
body diode), `error` (only when nothing could be worked out; `advice` is then empty).

One entry of `advice` (first trip of the channel):

| key | meaning |
|---|---|
| `req_id`, `channel`, `signal`, `unit`, `ts_s` | the requirement, its channel (COV or CUV), the signal of its recovery condition |
| `trip` | `level`, `operator`, `tick`, `time_s` of the trip |
| `trips_in_run` | how many times the channel tripped in the run |
| `recovery` | `level`, `operator`, `time_s`, `ticks` of the requirement; `recovered`, and when (`tick`, `at_s`, `after_trip_s`) |
| `read` | the ticks the entry reads: from the tick after the trip to the recovery, the last tick before an invalid input, or the end of the run (`ends_with`) |
| `closest` | the value the signal came closest to on the recovery side after the trip, `short_by` (0 when the level was reached) and for how long the level was held |
| `held_off` | the enable and the FET the protection holds off, or null |
| `diode` | the current of the other direction that passed the body diode of that FET while the channel was tripped: `conducting_s`, mean and peak current, first and last time, where the current comes from; with a declared diode also power, `heat_j` and `over_limit_s` |
| `levels` | the table: the present level first, then other levels towards the trip level on a step of 0.05 V that the run reached, and the level furthest from the trip level at which the run would have recovered (`highest`: the highest one where the recovery side is above the level, the lowest one where it is below; a row of its own, or the row of the step that is that level); each with `reached`, `recovery_tick`, `recovery_time_s` and the diode time and heat until then |
| `highest_level_recovering`, `highest_level_shown` | the level furthest on the recovery side that the run held for the recovery time; the same rounded towards the trip level to 1 mV, a number that still recovers |
| `return` | when the trip cut a current and ticks without current follow: the value the signal returned to by itself, after how long, whether it was still moving, and whether it is past the present level |
| `text`, `table` | the sentences and table rows every reader shows |

The tick of another level is the one at which the platform's reference model recovers when its requirement carries that
level: the float32 value the DUT got, the level inclusive, a run of ticks without a break that starts after the trip
tick. It is exact for the run up to that recovery and says nothing about what follows it.

`body_diode_use`: `current_from`, `declared`, `by_fet` (`charge` and / or `discharge`: `conducting_s`, `stretches`,
`longest_stretch_s`, `longest_stretch_from_s`, `first_time_s`, `peak_current_a`, `peak_tick`, `mean_current_a`; with a
declared diode `peak_power_w`, `heat_j`, `over_limit_s`) and `text`, one line per FET. The reading is the one of
CHK-BODY-DIODE (`bms_core/oracle/body_diode.py`): the values the two share are equal for a run that is judged in whole.

## Trial of another level

`bms_core/recovery.py:trial_inputs` writes a copy of a requirement set in which one recovery level is changed, into a
folder of its caller, and returns the DUT configuration with that level in its slot. The copy is a requirement set of
contract C01: its id ends with `-TRIAL-<channel>-REC-<level>`, its `note` says what was changed and for which run, and
the document of a run judged with it has `reqset.trial` true. No requirement set of the repository is changed.

## Addition of 2026-11-24: what can be changed

With a declared diode, `body_diode_use.by_fet.<fet>` also holds `tripped_while` (the protection flags that were set
while the diode carried the current; empty when none was), `longest_over_limit_s` and `limit_exceeded` (above the
limit as CHK-BODY-DIODE counts it). `body_diode_use.changes` is a list of sentences that only the file of a
run whose declared limit was exceeded holds: the facts of the run, then what can be changed (the current, the FET, the
state, the part). It is information for a person; the verdict is CHK-BODY-DIODE of the run record.

## Addition of 2026-11-29: the charge a load asked for while the charge FET was off

`refused_charge_use` is in the file of a run in which a load asked to charge while the charge FET was off: a run
without a charger whose request returns current (a discharge part and a charge part: a drive that brakes), or one
that declares a load that regenerates (`pack.regeneration`). It holds `refused_s`, `stretches`, `longest_stretch_s`,
`longest_stretch_from_s`, `first_time_s`, `peak_refused_a`, `peak_tick`, `refused_charge_as` (the charge that found no
way into the pack), `before_first_connection_s`, `request_from`, `declared` (the declaration, or null) and `text`.
The reading is the one of CHK-REFUSED-CHARGE (`bms_core/oracle/refused_charge.py`). With a declaration the verdict
is that check of the run record; without one nothing judges the refused charge, and the line says where to declare
the load. The pack model has no bus: nothing of the voltage such a current would build is simulated.

For a run with separate charge and discharge paths (`fet_arrangement` `"parallel"` in this file) nothing judges it,
whatever the run declares (decided by the lead on 2026-11-29: such a run gets no CHK-REFUSED-CHARGE). Its line says
what the numbers then are: charge the pack model did not let in, which such a pack would have taken through its
discharge path.
