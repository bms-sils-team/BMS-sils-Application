# Gauge IC + host MCU example

An example DUT of the pack type "gauge IC + host MCU", for a single stand-alone pack, written for the v2
contract (`dut/interface/bms_dut_v2.h`). Decided by the team lead on 2026-11-13: the gauge values are the
values of the virtual pack.

## 한국어 요약

- **게이지 IC + 호스트 MCU 방식** 팩의 예제 펌웨어입니다. 단독 팩 구동을 가정하고 새로 쓴 코드입니다.
- 세 부분으로 나뉩니다. `gauge/`는 게이지 IC의 **모델**(1차 보호와 FET 구동, 검증 대상 아님),
  `host/`는 호스트 MCU 응용 코드(**검증 대상 펌웨어**), `bridge/`는 둘을 플랫폼 계약 함수에 잇는 연결층입니다.
- 게이지가 주는 값은 가상 배터리 팩의 값을 그대로 씁니다(측정 오차, 분해능, 갱신 주기는 넣지 않음).
  게이지의 임계값과 지연은 앱 ③ 화면의 설정이 맡습니다.
- 호스트가 하는 일: 게이지 데이터가 유효하지 않으면 비상 차단(양쪽 FET), 온도 고장이면 양쪽 FET 차단(게이지는
  쓰고 있는 방향만 막음), 전압·전류 고장이면 해당 방향만 차단.
- 앱에서는 ② 화면의 "team firmware"에 이 폴더 경로를 넣고 복사 → 빌드하면 됩니다. 판정 결과는 기존 v2 예제와
  같습니다(174개 시나리오: 167 PASS, 7 INCONCLUSIVE, 0 FAIL).
- 결함본 `tests/fixtures/gauge_host_fw/temperature_policy_missing`은 호스트가 온도 고장을 게이지에만 맡깁니다.
  온도 보호가 걸리는 38개 시나리오에서만 FAIL(FET_MISMATCH)이 나옵니다.
- 이 예제에 없는 것: 상위 제어기의 충·방전 명령, 자기 전원 차단과 셧다운 절차, RSOC, SMBus 통신, 내부 상태
  (전역 변수)를 가진 코드. 이들은 다음 단계에서 다룹니다.

## The three parts

| folder | what it is | under test |
|---|---|---|
| `gauge/` (`gauge_ic.h`, `gauge_ic_model.c`) | a model of the gauge IC: six first-level protections, and the gauge's own handling of the FETs | no |
| `host/` (`host_app.h`, `host_app.c`) | the host MCU application | **yes** |
| `bridge/` (`bridge_v2.c`) | wires both to `bms_dut_step_v2`; holds no protection logic and no state | no |

One tick: virtual pack values → gauge model → readings → host application → commands → FET permissions.

### Gauge model

The model has the structure of the first-level protections of a TI BQ41Z50 (technical reference manual
SLUUCP8A, chapter 2: sections 2.2, 2.4, 2.5, 2.6, 2.9, 2.10, 2.13, 2.14). A protection trips when its
condition holds for its delay, the gauge then disables charging or discharging, and the protection recovers
when its recovery condition holds for the recovery delay.

| protection | measured value | the gauge disables |
|---|---|---|
| COV, cell over-voltage | highest group voltage | charging |
| CUV, cell under-voltage | lowest group voltage | discharging |
| OCC, over-current in charge | pack current | charging |
| OCD, over-current in discharge | pack current | discharging |
| OT, over-temperature | cell temperature | the direction in use: charging while charge current flows, else discharging |
| UT, under-temperature | cell temperature | the direction in use |

Simplifications:

- A reading is the value of the virtual pack. The measurement error, the resolution and the update period of
  a real gauge are not modelled.
- Thresholds and delays are the DUT configuration of the platform (UI page ③, `dut/dut_params_v2.json`); it
  plays the part of the gauge's data flash. Delays count ticks, and no extra reaction time is added.
- One over-temperature and one under-temperature setting serve both directions.
- No second protection level, no latch counters, no permanent failure, no gauging (state of charge).
- With an implausible pack value, invalid settings or an invalid state the gauge goes to its safe state:
  every protection tripped, charging and discharging disabled, no valid data.

### Host application (the firmware under test)

The host reads the gauge once per tick and adds the policy the gauge alone does not give:

1. No valid gauge data: emergency shutdown, both FETs off, and the fault is reported.
2. A temperature fault: emergency shutdown, both FETs off. The gauge alone disables only the direction in use.
3. A voltage or current fault: the host blocks the same direction as the gauge and leaves the other one open,
   so that a pack in under-voltage still accepts charge.

### Bridge

- The thresholds and delays of the contract are the settings of the gauge.
- The caller-owned `count` / `tripped` arrays of the contract are the state of the gauge. No part keeps
  state of its own (the v2 contract has no reset entry).
- A FET is closed only when the gauge and the host both allow it.
- The fault mask is the safety status of the gauge, plus the invalid bit when the host reports that it has no
  valid gauge data.

## Using it

In the app: page ② Firmware (DUT) → "team firmware" → folder `dut\examples\gauge_host` → "Copy the .c and .h
files of this folder" → "Build for Tier A (MSVC)". The platform finds the three sources and the two include
folders by itself. Then set the pack, the scenarios and run as for any firmware.

On the command line, from the clone root:

```powershell
$env:PYTHONPATH = (Get-Location).Path
$e = "dut\examples\gauge_host"
py -3.12 -P -m bms_core.dut_build build --source $e\bridge\bridge_v2.c --source $e\gauge\gauge_ic_model.c --source $e\host\host_app.c --include $e\gauge --include $e\host --out build\gauge_host
py -3.12 -P -m bms_core suite scenarios\generated\REQSET-M50T-3S4P-V0 --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-params dut\dut_params_v2.json --dll build\gauge_host\bms_dut_v2.dll
py -3.12 -P -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-desc dut\dut_gauge_host_example.json --adapter batch
```

## What to expect

- Gauge and host together behave exactly like the native v2 example (`dut/examples/protection_v2`): every
  output of every tick is equal on the 174 generated M50T scenarios and on long random sequences with invalid
  samples (`tests/python/test_dut_gauge_host.py`). The suite gives 167 PASS, 7 INCONCLUSIVE and 0 FAIL.
- The defective copy `tests/fixtures/gauge_host_fw/temperature_policy_missing` differs only in
  `host/host_app.c`: the host leaves a temperature fault to the gauge. The oracle gives FAIL in the 38
  scenarios in which OT or UT trips (FET_MISMATCH: the FET of the other direction stays closed) and judges
  every other scenario as for the example. In those scenarios the trip time and the fault mask are still
  right: the gauge did its part, the host did not.

## Not in this example

Commands of a system controller (charge, discharge), a self power cut and a shutdown sequence, a state of
charge, the SMBus traffic between host and gauge, and code that keeps internal state in static or global
variables. They need more than the v2 contract carries and are the next steps.
