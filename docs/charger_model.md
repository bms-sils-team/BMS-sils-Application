# The charger of the pack model (CC-CV)

## 한국어 요약

- **무엇**: 폐루프 실행의 충전 전류는 2026-11-24 전까지 요청 전류를 그대로 흘리는 전류원이었습니다. 전압 상한이 없어서,
  전류 일정이 끝나거나 펌웨어가 충전 FET을 끌 때까지 같은 전류가 들어갔습니다. 이제 시나리오가 충전기를 선언하면
  (`stimulus.charger`) 요청 전류의 충전(+) 부분이 **CC-CV 충전기의 전류 설정**이 됩니다. 팩 단자 전압이 충전기의 설정
  전압(직렬 그룹 하나의 전압 × Ns)보다 낮은 동안은 요청 전류가 그대로 흐르고(CC), 닿으면 그 전압을 넘지 않도록 전류가
  줄어듭니다(CV).
- **부하는 그대로**: 요청 전류의 방전(−) 부분은 전처럼 전류원입니다. 부하는 팩 전압과 상관없이 그 전류를 뽑습니다.
- **설정 값**: `group_voltage_v`(직렬 그룹 하나의 설정 전압, 예 4.2)와 선택 값 `cutoff_a`(CV 구간에서 전류가 이 값 이하가
  되면 충전기가 멈춤. 요청이 0이 되었다가 다시 오르면 새 충전으로 다시 시작). 팩 전체 전압(예 16.8)을 적으면 거절합니다.
- **어느 엔진**: Python 엔진만 이 충전기를 모델링합니다. MATLAB 엔진은 아직 모델링하지 않으므로, 충전기가 선언된 실행을
  MATLAB으로 보내면 MATLAB을 시작하기 전에 거절하고 `--adapter python`을 쓰라고 알려 줍니다. 설정이 무시된 채 전류원으로
  도는 일을 막기 위해서입니다.
- **판정**: 충전기는 팩의 주변 환경이지 DUT가 아니므로 충전기 자체는 판정하지 않습니다. 선언한 값은 실행 조건에 기록되고,
  엔진이 한 일(CC 틱 수, CV 틱 수, 멈춘 시각)은 `result.json`의 `kernel.charger`에 실행 정보로 남습니다.
- **회생**: 부하 시나리오에서 충전 방향 전류는 부하가 되돌려 주는 전류입니다. 부하는 자기가 뽑는 전류보다 많이 되돌려 주지
  못하므로, 새 부하 시나리오를 만들 때 이 규칙을 켜면(`regeneration_within_load`) 회생 전류가 부하 전류보다 큰 요청을
  거절합니다. 이미 있는 시나리오는 그대로 돌고, 충전기 없이 회생 전류가 부하 전류보다 큰 실행에는 실행 조건에 알림 한 줄이
  붙습니다(판정에는 영향 없음).
- **알아 둘 점**: 기본 요구사항 세트(REQSET-M50T-3S4P-V0)는 과전압 임계가 4.2 V(5초)입니다. 충전기 전압을 그룹당 4.2 V로
  두면 CV 구간에서 그룹 전압이 정확히 임계에 머물러, 5초 뒤 과전압 보호가 걸리고 충전 FET이 꺼집니다(4.19 V에서는 걸리지
  않음). 과전압 임계가 충전 전압보다 높은 세트에서는 생기지 않습니다.
- **하지 않는 것**: 충전기의 제어 동특성, 케이블 저항, 리플, 틱 사이의 조절은 없습니다. 전류는 틱마다 한 번 정해져 그 틱
  동안 유지됩니다. 충전기가 펌웨어에 "연결됨"을 알리는 것은 별개의 명령(`charger_present`)입니다.

## What it is

Until 2026-11-24 the charge current of a closed-loop run was the requested current as it is: a current source without a
voltage limit. Such a charge ends only when the schedule ends it or when the firmware turns the charge FET off. A real
charger holds a voltage as well: constant current while the pack is below that voltage, constant voltage after (CC-CV).

A scenario can now declare the charger (`stimulus.charger`, `contracts/job/1/README.md`):

| key | meaning |
|---|---|
| `group_voltage_v` | the voltage setting of the charger per series group, V. The charger holds `group_voltage_v` x Ns at the pack terminals (4.2 for a pack that is charged to 4.2 V per cell). A number above 10 is refused: it is the voltage of one group, not of the pack |
| `cutoff_a` | optional, A. Once the current of the charger in its voltage-limited phase is at or below this value, the charger stops, until the request has been 0 and rises again (a new charge). Without it the charger goes on holding its voltage |

With the declaration, the **positive part of the requested current is the current setting of the charger**. The
negative part stays what it was: a load is a current source and draws its current whatever the pack voltage is. A
scenario without the key runs as before, byte for byte.

```yaml
stimulus:
  mode: plant
  stop_time_s: 3600.0
  request: {t: [0.0], i_a: [4.0]}        # the current setting of the charger: 4 A
  charger: {group_voltage_v: 4.2, cutoff_a: 0.5}
```

In code, `bms_core/scenarios.py` makes such a scenario from settings:

```python
from bms_core.scenarios import charge_scenario
spec = charge_scenario("SCN-CHARGE-CCCV-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=4.0,
                       stop_time_s=3600.0, ts_s=0.1, group_voltage_v=4.2, cutoff_a=0.5)
```

`load_scenario(..., charger=charger_settings(4.2))` gives a scenario that discharges and charges the charge part of
its request through a charger (a cycle).

## The current of a tick

The Python engine (`bms_core/pyengine/charger.py`, `loop.py`) decides the charge current once per tick, before the
pack current of the tick is applied:

1. For the states of the pack at the tick, the voltage at the pack terminals is a line in the pack current: every cell
   is an EMF (open-circuit voltage, the two RC voltages, the hysteresis voltage) behind its ohmic resistance, the
   cells of a group share one voltage, and the groups are in series. `Pack.terminal_line` gives the line as
   `(volts at 0 A, ohm)`; it is the group solver `Pack.group_out` summed over the groups, and it changes no state.
2. The charger gives the smaller of the request and the current at which that line reaches its voltage setting, and
   never less than 0: `i = clamp((V_setting - volts) / ohm, 0, request)`. It does not discharge the pack.
3. The current passes the charge FET as every charge current does: it is multiplied by the charge permission of the
   tick before (the one-tick delay of the actuator, REQ-ACT-DELAY-01). While that permission is 0 the charger has no
   pack at its terminals: it gives nothing, and it does not count that as the end of the charge.
4. With `cutoff_a`: in a tick in which the voltage limits the current and the current is at or below `cutoff_a`, the
   charger stops and gives nothing from that tick on. A request of 0 (or a discharge) resets it, so the next charge
   request starts a new charge.

The charger regulates the voltage of the pack, the sum of the groups. In a pack whose groups are not balanced one
group can therefore be above `group_voltage_v` while the sum is at the setting, as with a real charger: that is what
the over-voltage protection of the firmware is for.

The current is held over the tick, as every pack current of the engine is. Within the tick the pack goes on
charging, so its terminal voltage ends the tick slightly above the setting (the open-circuit voltage rises by the
charge of one tick and the RC voltages move on), and the next tick takes that back. On the shipped stage with 3S4P
at 50 % state of charge and 8 A this was 0.06 mV between two ticks (`tests/python/test_pyengine_charger.py` holds
it below 0.5 mV); at the tick itself the terminal voltage equals the setting.

## A charger for a part of the run

A charger can begin and end inside a run (job/1, fourth addition of 2026-11-24): `stimulus.charger` with `from_s`
and `until_s`, or a list of such chargers one after the other. A charger is there in the ticks
`from_s <= t < until_s`, placed on the tick grid as every profile of a job, and each charger of a list starts a new
charge. In a tick without a charger a charge request is a current source, as in a job without the key
(`bms_core/pyengine/charger.py:ChargerSchedule`).

This is how a run whose source was changed while it went on is written down (`docs/live_run.md`, "Changing the
source while the run goes on"): a load, then nothing, then a charger is a scenario with a request of three levels
and one charger that begins at the third. A charger of the whole run keeps the form it had, one object without a
time, and its job keeps its bytes.

## What a run records

- `job.json` carries `stimulus.charger`, checked and in one form (`bms_core/tier_b.py:scenario_to_job` with
  `bms_core/oracle/charger.py:charger_setting`). A declaration that cannot be used, a charger in a run that is not in
  the mode `plant`, and a charger together with `pack.regeneration` end the run as CHK-SCENARIO SCENARIO_INVALID
  before an engine is started: a charger stops by itself when the charge FET refuses its current, and
  `pack.regeneration` declares a source that does not.
- `result.json` has `kernel.charger` (`contracts/result_json/1/README.md`): the settings, the voltage at the
  terminals they give, the number of ticks in which the request limited the current (`current_limited`), the voltage
  limited it (`voltage_limited`), the charger had stopped (`stopped`) and the charge FET let nothing in
  (`charge_fet_off`), the time of the first voltage-limited tick and the times at which the charger stopped. Run
  information, never a verdict. For chargers that were there for a part of the run it is the list `chargers`, each
  with these facts and the times of its first tick and of the first tick after it.
- The conditions of the run (`results.applicability.conditions` of the run record) carry `charger`.
- `plant.csv` holds the current that flowed (`i_pack_a`), as before. The requested current is in the job.

## Judging

The charger is the surroundings of the pack, not the DUT, so no check judges it and there is no new check and no new
reason code. Checks that read the requested current read the request, which is now the current setting of the
charger: the applicability of a requirement to the run (`current_a`), and CHK-REFUSED-CHARGE, which a run with a
charger never gets because it cannot declare `pack.regeneration`. Checks that read the pack current read `plant.csv`:
the physical cut-off, the body diode check, the plant validity gate.

A charge that now ends in the voltage-limited phase stays below the over-voltage level of a requirement set whose
level is above the charger's setting. A scenario that is meant to reach the over-voltage trip gives the charger a
setting above that level, or declares no charger.

The shipped set REQSET-M50T-3S4P-V0 has its over-voltage level at 4.2 V (for 5 s), the voltage a cell is usually
charged to. A charger set to 4.2 V per group holds equal groups exactly on that level, so the protection trips 5 s
into the voltage-limited phase and the charge FET opens. Run on 2026-11-24 with the native example on 3S4P at 96 %:
trip at 4.9 s with 4.2 V per group (the onset check of that run is INCONCLUSIVE, because every qualifying sample
lies inside the tolerance band); no trip and a falling current with 4.19 V. A set whose over-voltage level lies
above the charge voltage does not show this.

## The charger and the command `charger_present`

They are two things. The charger of the pack model limits the current. The command `charger_present`
(`dut/interface/bms_dut_v2_command.h`) is what the firmware is told. A scenario whose firmware must know of the
charger gives the command in `stimulus.commands`, and the run declares how the pack answers it (`pack.responses`,
`docs/pack_responses.md`); without such a rule a run is judged up to its first command (`docs/dut_interface.md`).

## Regeneration of a load

In a load scenario a charge current is what the load gives back (a drive that brakes). A load returns at most the
current it draws.

- `bms_core/scenarios.py:regeneration_ratio(request)` gives the largest charge current of a request over its largest
  discharge current.
- `load_scenario(..., regeneration_within_load=True)` refuses a request whose ratio is above 1, with a sentence that
  names both currents. It is not the default, so every existing call makes the scenario it made.
- A run without a charger whose request discharges and also charges with more current than it discharges with gets
  one information line in its conditions (`notes`; `bms_core/oracle/charger.py:regeneration_note`). No check reads
  it and no verdict changes. A run that only charges gets none: it is a charge with a current source, as before.

What the open charge FET does to a source that regenerates is the business of CHK-REFUSED-CHARGE
(`docs/refused_charge_check.md`).

## On the pages

- **Page ④** (its form; the tab "Load settings" until 2026-11-29): the choice "Charger (CC-CV)" makes a charge scenario with this charger from a
  charge current, the voltage per series group, the start of the charge and an optional cut-off, and tells the
  firmware of the charger when its checkbox is on (`docs/live_run.md`, "A charger"). The choice "Load" makes what the
  tab made before; a square load can brake, with a returned current of at most its load current.
- **Page ⑤** says, before a run is queued, that the MATLAB engine refuses a selected scenario with a charger. While
  a run in pieces of the Python engine goes on, the panel next to the live picture connects a charger, a load or
  nothing from the next tick the engine reaches (`docs/live_run.md`).
- **The picture** of pages ⑤ and ⑥ (`bms_core/report/circuit.py`): the box of the source reads "Charger" with the
  lamps CC and CV, the pack current, the current setting and the voltage limit. The picture decides the phase from
  the logged pack current and the request (`charger_phase`): the setting itself is constant current, less with a
  current that flows is the voltage limit. For a run of the charger these are the phases `kernel.charger` counts
  (`tests/python/test_circuit_source.py`).

## Engines

| engine | a job with `stimulus.charger` |
|---|---|
| Python engine (`--adapter python`) | models the charger as above |
| MATLAB engine (`batch`, `engine`, `auto`) | does not model it. `bms_core/tier_b.py:run_tier_b` does not start it for such a job: the run ends as CHK-ENGINE SIMULATION_ERROR (INCONCLUSIVE) with a sentence that names `--adapter python`. `run_job.m` itself still ignores the key, so a job file handed to MATLAB by hand runs as a plain current source |
| long runs (`bms_core/long_run.py`) | no charger: a profile has no such key, and its current is a current source |

## What it is not

- No dynamics of a charger: no control loop, no soft start, no ripple, no cable. The pack terminal is one voltage.
- No regulation between two ticks: the current is decided at the tick and held for it.
- No precharge phase and no temperature-dependent charge current of a charger. The request can step the current
  setting over time.
- Not in the MATLAB engine yet, so a run with a charger has no MATLAB reference to compare with.
- The charger does not tell the firmware anything. That is the command `charger_present`.

## Tests

`tests/python/test_pyengine_charger.py` (the charger and the engine: the line of the terminal voltage, constant
current below the setting, the voltage held within the tolerance, the falling current, the charge FET, the cut-off
and the new charge, the same bytes twice, a run in pieces, the result contract, a job without the key),
`tests/python/test_charger_contract.py` (the job contract, the writer, the conditions, the refusal of the MATLAB
engine), `tests/python/test_charge_scenarios.py` (the builders, the regeneration rule, the information line).
