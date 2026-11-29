# AFE IC + host MCU example with a simulated I2C bus

The example DUT of the pack type "AFE IC + host MCU": a battery monitor (TI BQ76952) measures and drives the FETs,
and the host MCU makes every protection decision and estimates the state of charge. It follows the form of the gauge
example (`dut/examples/gauge_host_smbus`): the host firmware is written like firmware for an MCU, and on the PC its bus
traffic goes to a register model of the IC instead of being replaced. Requested on 2026-11-20 together with the state
of charge, whose algorithm is taken from open source.

## 한국어 요약

- **AFE IC + 호스트 MCU 방식**의 예제입니다. AFE(TI BQ76952)는 측정과 FET 구동만 하고, 보호 판단과 SOC 추정은
  호스트 MCU가 합니다. 지금까지의 BQ76952·ISL94202 시험은 IC 쪽이 보호를 판단했으므로, 이 경로는 처음 다룹니다.
- `firmware/`가 **검증 대상**입니다. 초기화 함수와 주기 함수가 있고, 상태를 static 변수에 두며, I2C·시간·FET 차단
  핀은 `board.h` 뒤에 있습니다. `sim/`은 PC에서 보드를 대신하는 **시뮬레이션**입니다. 가상 BQ76952(레지스터 모델),
  가상 I2C, 계약 진입점이 들어 있고, 검증 대상이 아닙니다.
- 레지스터 주소·단위·비트·전송 규칙은 TI BQ76952 기술 참조 설명서(SLUUBY2B)의 값입니다. FET_CONTROL의 비트 배치는
  설명서 본문과 표가 다르게 적혀 있는데, 표(12-29)를 따랐습니다. LibreSolar bms-firmware 드라이버도 같은 판단을
  했습니다.
- **호스트가 하는 일**:
  - 시작할 때 AFE의 자체 보호를 끄고(Enabled Protections A/B/C = 0), 전류 단위를 10 mA로 정하고, FET 시험 모드에서
    나옵니다. 첫 주기 전까지는 FET를 끈 채로 둡니다.
  - 주기마다 셀 전압·전류·온도를 읽고, 요구사항의 보호 6개를 AFE 단위(1 mV, 10 mA, 0.1 K)로 판단합니다.
  - FET은 FET_CONTROL 서브커맨드로 켜고 끕니다. 읽기에 실패하면 버스로 명령을 보낼 수 없으므로 CFETOFF·DFETOFF 핀으로
    FET을 끕니다.
- **SOC 알고리즘은 foxBMS 2(Fraunhofer IISB, BSD-3-Clause)를 옮겼습니다.**
  - 매 주기 전류를 적산하고, 팩이 쉬면(200 mA 미만이 600초) 가장 낮은·높은·평균 셀의 OCV로 다시 맞춥니다.
    0~100 %로 제한하고, 충·방전 통과 전하량도 셉니다.
  - 시작값은 OCV 표에서 정합니다. foxBMS 2가 언급한 대안이고, LibreSolar(Apache-2.0)도 같은 방식입니다.
  - 원본은 foxBMS의 데이터베이스·FRAM·OS에 묶여 있어 그대로 빌드할 수 없으므로 알고리즘 부분만 옮겼습니다.
    라이선스 문구와 바꾼 점은 `firmware/soc_counting.c` 머리에 그대로 적었습니다.
- 펌웨어가 추정한 SOC(가장 낮은 셀, foxBMS의 minimum SOC)는 텔레메트리로 플랫폼에 전달됩니다. 폐루프 그래프에서
  가상 팩의 SOC와 겹쳐 그려지며, 판정에는 쓰이지 않습니다.
- **결과**
  - 빌드는 플랫폼 규칙(`/W4 /WX`)으로 첫 시도에 됐습니다.
  - Tier A 174건은 141 PASS / 26 FAIL / 7 INCONCLUSIVE입니다. 기준 펌웨어(167 / 0 / 7)와 148건은 판정이 같습니다.
  - 다른 26건은 모두 레지스터(1 mV·10 mA·0.1 K)로는 판단할 값을 임계값과 구분할 수 없는 시나리오입니다.
    - 전압·전류 채널 20건: 임계값에서 float 한 칸 떨어진 값(`thr-1ulp`, `rec+1ulp`)을 쓰는 다섯 변형 × 4채널
    - 온도 채널 6건: 두 단위의 정확히 중간에 놓인 임계값(55·50·−20·−15 °C = 3281.5·3231.5·2531.5·2581.5 dK) 위의 값
    - 보호 논리의 결함이 아니라 측정 분해능의 한계이며, 플랫폼이 그 지점을 정확히 찾아냈습니다.
  - **분해능 선언(2026-11-21 추가)**: 설명 파일에 `measurement_resolution`(1 mV·10 mA·0.1 K)을 적었습니다. Tier A는 이 26건을
    INCONCLUSIVE(BELOW_RESOLUTION)로 판정하고, 임계값에서 2단위 떨어진 탐침 18건을 더해 **159 PASS / 0 FAIL / 33 INCONCLUSIVE**가
    됩니다. PASS는 그대로이고, 임계값이 2단위 넘게 틀린 펌웨어는 탐침이 FAIL로 잡습니다.
  - **폐루프에서 찾은 것**: 처음에는 임계값을 가장 가까운 단위로 반올림했습니다. 그러자 더운 공기 과온 실행에서
    회복 임계값 50 °C(3231.5 dK)가 3232가 되어, 펌웨어가 50.1 °C부터 회복을 세기 시작했습니다. 참조 모델보다 53틱
    (5.3초) 일찍 회복했고, 궤적 검사가 FAIL로 잡았습니다. 반 단위 임계값은 조건이 향하는 쪽의 단위로 바꾸도록 고쳤고,
    그 뒤 같은 실행이 모든 검사 PASS입니다.
  - 폐루프(Tier B, 허용오차 2 mV·0.05 A·0.5 °C)
    - 더운 공기 과온: 모든 검사 PASS
    - 과전압·과방전 전류: 펌웨어 검사 모두 PASS(전체 INCONCLUSIVE는 S3 플랜트 유효성 때문이며, 기준 펌웨어도 같음)
    - SOC 시나리오: PASS(2026-11-20 MATLAB, 셀 단계 S5 / 2026-11-30 Python 엔진, 셀 단계 S7)
  - **SOC 폐루프에서 찾은 것**(2026-11-30 값: 펌웨어의 OCV 표와 시나리오의 팩을 출하 셀 단계 S7로 옮긴 뒤 Python
    엔진으로 다시 실행했습니다. S7에서의 MATLAB 실행은 아직 하지 않았습니다.)
    - 전류 센서가 0.15 A 어긋나면 적산 오차가 +0.45 %까지 쌓입니다.
    - 600초 쉰 뒤 OCV로 다시 맞추자 오차가 오히려 −1.10 %가 됐습니다. S7 셀 모델의 느린 이완 시정수가 약 288초라,
      600초에도 전압이 약 7 mV 덜 돌아왔기 때문입니다.
    - foxBMS 기본값(600초)이 이 셀에는 짧다는 뜻입니다. 예제는 이 효과가 보이도록 기본값을 그대로 두었습니다.
    - 표와 팩이 S5였던 2026-11-20의 MATLAB 실행에서는 −2.78 %였습니다(느린 시정수 약 499초, 약 20 mV). 같은 표와
      팩으로 Python 엔진도 같은 값을 냅니다.
- SOC 확인(틱 단위):
  - 3.700 V에서 시작값 48.85 %
  - −10 A로 1000초 방전하면 14.305 % 감소(이론값 14.318 %). 차이는 float32 누적 반올림으로, numpy로 같은 계산을 하면
    자릿수까지 같습니다. foxBMS 2의 float 계산을 그대로 옮긴 결과입니다.
  - 쉰 지 600.1초째에 OCV로 다시 맞춥니다.

## Files

| file | part | what it is |
|---|---|---|
| `firmware/board.h` | under test | the board services the host uses: I2C master, millisecond time, the two FET-off pins |
| `firmware/bq76952.c`, `.h` | under test | the BQ76952 driver: direct commands, subcommands, subcommands with data and one-byte data memory writes with checksum and length |
| `firmware/host_app.c`, `.h` | under test | the host application: start-up configuration, poll, six protections, FET control, state of charge |
| `firmware/soc_counting.c`, `.h` | under test | the state of charge, derived from foxBMS 2 (BSD-3-Clause; the notice and the list of changes are at the top of the `.c` file) |
| `sim/virtual_afe.c`, `.h` | simulation | the register model of the BQ76952 (what it does and does not do is in the header) |
| `sim/sim_board.c`, `.h` | simulation | the board services on the PC: I2C to the model, the pins to its CFETOFF and DFETOFF inputs, the time of the simulation |
| `sim/sim_entry.c` | simulation | the platform contract: `bms_dut_step_v2` and the reset entry `bms_dut_reset_v2` |
| `sim/sim_telemetry.c` | simulation | the telemetry entry: what the host has after its poll |
| `scenarios/SCN-EXAMPLE-CL-SOC-REST-01.yaml` | example scenario | closed loop: discharge, rest, discharge, with a current sensor 0.15 A off |

The descriptor is `dut/dut_afe_host_i2c_example.json`.

## The battery monitor and what the host does with it

Command codes, data memory addresses, units, bit positions and the transfer rules are those of the BQ76952 Technical
Reference Manual (TI SLUUBY2B, revised May 2022). The addresses agree with the register header of the LibreSolar
bms-firmware driver for the BQ769x2 family (Apache-2.0), which was read as a cross-check.

| what | where in SLUUBY2B | used for |
|---|---|---|
| Cell 1..16 Voltage `0x14`..`0x32` (mV), Stack Voltage `0x34`, CC2 Current `0x3A` (user-amps, positive while charging), TS1 Temperature `0x70` (0.1 K), FET Status `0x7F` (bit 0 CHG, bit 2 DSG), Battery Status `0x12` (bit 0 CFGUPDATE) | 12.2, Table 12-21 | the measurements of a poll and the FET state |
| subcommands at `0x3E`/`0x3F`, transfer buffer `0x40`..`0x5F`, checksum and length at `0x60`/`0x61` (the inverse of the 8-bit sum of the two subcommand bytes and the data; the length counts those, the data and the two bytes at `0x60`/`0x61`) | page 13 | every command and write |
| SET_CFGUPDATE `0x0090`, EXIT_CFGUPDATE `0x0092`, FET_ENABLE `0x0022`, Manufacturing Status `0x0057` (bit 4 FET_EN: 0 is FET Test mode) | 12.3, Table 12-28 | the start-up configuration |
| FET_CONTROL `0x0097` with one data byte: bit 0 DSG_OFF, bit 1 PDSG_OFF, bit 2 CHG_OFF, bit 3 PCHG_OFF (the prose of the manual says the bits match FET Status; Table 12-29 gives this layout, which the LibreSolar driver also follows) | Table 12-29 | switching the FETs |
| Enabled Protections A/B/C `0x9261`..`0x9263` (defaults 0x88, 0x00, 0x00), DA Configuration `0x9303` (default 0x05; bits 1:0 user-amps 0.1/1/10/100 mA, bit 2 user-volts in 10 mV) | 13, data memory table | switching the monitor's own protections off; the current unit 10 mA |

The host (`firmware/host_app.h`):

1. At start-up it enters CONFIG_UPDATE mode, writes DA Configuration 0x06 (10 mA, 10 mV) and 0 to Enabled
   Protections A, B and C, leaves CONFIG_UPDATE mode, writes FET_CONTROL 0x0F (both FETs off until the first poll) and
   sends FET_ENABLE when Manufacturing Status shows FET Test mode. When a transfer fails it tries again in the next poll.
2. Every 100 ms it reads the three cell voltages, the current and TS1, runs the six protections of the requirement set
   in the units of the monitor, and writes FET_CONTROL when the wanted state differs from the one last sent. A
   protection trips on the N-th consecutive poll that meets its trip condition (inclusive comparison) and recovers on
   the M-th consecutive poll that meets its recovery condition, as `bms_dut_v2.h` describes. The thresholds of the
   settings are converted to the units of the monitor once (`threshold_units` in `host_app.c`): a threshold that is a
   whole number of units (4.2 V = 4200 mV) is kept; a threshold half-way between two units (the temperatures:
   0 degC = 2731.5 in 0.1 K) becomes the unit on the side its condition reaches toward, the unit above for "at or
   above" and the unit below for "at or below", so that every value but the half-way point itself is judged as the
   requirement asks. The first version rounded every threshold to the nearest unit; the closed loop showed the effect
   (section "Closed loop").
3. A failed read holds both FETs off with the CFETOFF and DFETOFF pins, counts every protection as tripped and starts
   their recovery counts again. The contract call then writes its fail-safe outputs and returns -1. Unusable settings
   are treated the same way, with the FETs switched off over I2C.

## The state of charge

`firmware/soc_counting.c` is derived from foxBMS 2 (commit `73dbde670f7e9ec5`): `SE_CalculateStateOfCharge` in the
branch without a coulomb-counting current sensor, `SE_GetStateOfChargeFromVoltage` and, for the rest state,
`BMS_UpdateBatterySystemState`. While the pack rests (below 200 mA for 600 s, the defaults of foxBMS 2), the state of
charge of the lowest, the highest and the average cell is set from the open-circuit voltage table; otherwise every poll
adds current x time / capacity to all three and limits them to 0..100 %. At the first measurement the state of charge
is set from the table, the alternative foxBMS 2 names next to its FRAM start value (LibreSolar bms-firmware sets its
state of charge from the open-circuit voltage at start-up in the same way). The table is the one of the shipped cell
model (`engine/plant/m50t_s7.json`, stage S7, since 2026-11-30; `tests/python/test_dut_afe_host_i2c.py` holds it to
the shipped stage); the capacity is 4 x 4850 mAh (1C = 4,850 mA in the M50T specification Rev.0), so
firmware and virtual pack (4.860 Ah per cell) differ a little, as on a real pack. The file lists every change.

What the platform gets (telemetry, `sim/sim_telemetry.c`): slot 4 is the state of charge of the lowest cell (the
minimum state of charge of foxBMS 2, the one that ends a discharge), the spare slot 7 that of the average cell, and the
status word carries the rest state in bits 8..9. The closed-loop plot draws slot 4 against the state of charge of the
virtual pack. It is run information: no check reads it.

Two things the tick-level test shows (`tests/python/test_dut_afe_host_i2c.py`; constant voltages, so the
voltage does not follow the charge):

- 10 s at 3.700 V give 48.846 % (the table between 3670 mV = 45 % and 3709 mV = 50 %); 1000 s at -10 A lower it by
  14.305 %, against 14.318 % of the exact count. The difference is the rounding of single-precision floats when a small
  step is added to a large value 10,000 times: the same sum done in numpy float32 gives the same 14.30511 %. foxBMS 2
  computes in `float_t` as well. LibreSolar collects the counted charge separately and applies it in steps of 0.1 % for
  this reason.
- After 600.0 s of rest the state is still "relaxing"; at 600.1 s it is "at rest" and the state of charge is set again
  from the open-circuit voltage.

## Results

| check | result |
|---|---|
| build with the platform rules (`/W4 /WX`, record, interface check) | built at the first attempt; internal state in 13 static variables, the reset entry and the telemetry entry exported |
| Tier A, the 174 scenarios of `REQSET-M50T-3S4P-V0` | 141 PASS / 26 FAIL / 7 INCONCLUSIVE. The reference firmware `protection_v2` gives 167 / 0 / 7; 148 scenarios have the same verdict |
| the 26 differences | all of them PASS -> FAIL, and in each the registers cannot separate the deciding value from a threshold. 20 on the voltage and current channels: five variants on each of COV, CUV, OCC, OCD (`THR-JUSTBELOW`, `REC-JUSTBEYOND`, `TIM-INTERRUPT`, `REC-INTERRUPT`, `INT-DUTY`), each needing a value one float32 step from a whole-unit threshold (`thr-1ulp` or `rec+1ulp`) told apart from it. 6 on the temperature channels: `OT-REC-AT`, `OT-REC-INTERRUPT`, `UT-THR-AT`, `UT-TIM-INTERRUPT` put a temperature exactly on 50 or -20 degC, and the two `SENS-QUANT` scenarios quantise it onto such a point; these thresholds lie half-way between two units of 0.1 K, and a reading rounds the half-way point itself to the unit above. The protection logic is the same; the measurement resolution is not |
| Tier A with the first conversion (every threshold rounded to the nearest unit) | 137 / 30 / 7: the five whole-unit variants on all six channels |
| Tier A with the declared measurement resolution (`measurement_resolution` of the descriptor, since 2026-11-21) | 159 PASS / 0 FAIL / 33 INCONCLUSIVE: the 26 above become INCONCLUSIVE with BELOW_RESOLUTION, every PASS stays, and the 18 probes two steps from each threshold (family RES) PASS ([`docs/dut_interface.md`](../../../docs/dut_interface.md), "Measurement resolution") |
| closed loop | see the table below |

The Tier A requirement set judges with no tolerance (`threshold_abs_tierA: 0.0`), because a Tier A DUT is meant to get
the contract values themselves. This DUT reads them through a monitor that rounds, so no firmware of this kind can meet
all of these scenarios: moving a threshold by one unit only moves the failures to the scenarios on the other side
(converting every threshold to the safe side, trips no later and recoveries no earlier, gave 92 / 75 / 7, because the
recovery scenarios at exactly 4.1 V and the like no longer recover). On 2026-11-21 it was decided that a DUT can declare
the resolution of its measurement path: a FAIL the declared steps explain is then INCONCLUSIVE (BELOW_RESOLUTION), every
PASS stays, and probes two steps from each threshold keep a wrong threshold visible (the row above; the rule is
described in `docs/dut_interface.md`, "Measurement resolution"). This example declares the steps of its monitor.

## Closed loop

Runs of 2026-11-20 with MATLAB R2026a (`run-b ... --dut-desc dut/dut_afe_host_i2c_example.json --adapter batch`).
The scenario of this folder was run again on 2026-11-30 with the Python engine (`--adapter python`), after the table
of the firmware and the pack of the scenario had moved from cell stage S5 to S7, the stage the platform ships since
that day. It has not been run with MATLAB on S7.

| scenario | result |
|---|---|
| `scenarios/SCN-EXAMPLE-CL-SOC-REST-01.yaml` (this folder) | PASS: no protection trips, the trace equals the reference model (2026-11-20: MATLAB, version 1.0.0 on stage S5; 2026-11-30: Python engine, version 1.1.0 on stage S7) |
| `scenarios/examples/SCN-COV-CL-301.yaml`, `SCN-OCD-CL-302.yaml` | every check of the DUT PASS, the trace included; the run is INCONCLUSIVE only because the outcome bound of stage S3 is unvalidated (`PLANT_UNVALIDATED`), as with the native example |
| `docs/demo/heat_sensor/SCN-CL-OT-AIR-TWO-SENSOR-01.yaml` (hot air, two temperature sensors) | PASS on every check |
| the same, with the first conversion (every threshold rounded to the nearest unit) | FAIL on `CHK-TRACE-REFMODEL` only: 53 ticks of OT. The recovery threshold 50 degC (3231.5 in 0.1 K) had become 3232, so the host counted its recovery from 50.10 degC on and recovered 5.3 s before the reference model. Trip and recovery latency were within their tolerance (0.5 degC), the trace is judged without one. This is why the host converts half-way thresholds as described above |

The state of charge in the run of the example scenario of 2026-11-30 (stage S7, Python engine; the firmware's value
is telemetry slot 4, the lowest cell; the pack's is the logged pack current integrated from the initial 80 %, as the
result page computes it):

| time | firmware | virtual pack | difference | what happens |
|---|---|---|---|---|
| 10 s | 80.000 % | 79.999 % | 0.00 | started from the open-circuit voltage of the pack at rest; the discharge begins in this tick |
| 1809 s | 41.747 % | 41.441 % | +0.31 | end of 1800 s at 15 A: the current read 0.15 A too low in magnitude |
| 2409 s | 41.865 % | 41.420 % | +0.45 | 600 s of rest: the counting went on adding the 0.15 A |
| 2411 s | 40.323 % | 41.420 % | -1.10 | at rest: recalibrated from the open-circuit voltage |
| 2700 s | 40.968 % | 41.420 % | -0.45 | recalibrated in every poll while the cells relax |
| 3009 s | 34.774 % | 35.011 % | -0.24 | end of the second discharge |

The recalibration made the estimate worse than the counting it replaced (-1.10 % against +0.45 %). The cell model of
stage S7 relaxes with two time constants, about 36 s and 288 s near 40 % (`engine/plant/m50t_s7.json`); after 1800 s
at 3.75 A per cell the slow branch still holds about 7 mV after 600 s of rest (measured: the lowest cell at 3.641 V,
the open-circuit voltage of the true state of charge about 3.648 V), and in this flat part of the curve 7 mV are a
little more than 1 %. The 600 s of foxBMS 2 are 2.1 time constants of the slow branch. A longer rest, or a correction
for the relaxation, would be needed; the example keeps the default of foxBMS 2 so that the effect stays visible. The
same cell model is used by the firmware's table and by the virtual pack, so the start value is exact by construction; a
pack whose open-circuit voltage differs from the table (ageing, another cell lot, hysteresis) would show that as well.

Until 2026-11-30 the table of the firmware and the pack of the scenario were those of stage S5, whose slow time
constant near 40 % is 499 s. The run of 2026-11-20 (MATLAB R2026a) gave 38.636 % after the recalibration (-2.78 %),
39.848 % at 2700 s (-1.57 %) and 33.645 % at the end (-1.37 %), with about 20 mV left in the slow branch after the
600 s. The Python engine gives the same six rows for that table and that pack, except the pack's 79.999 % in the
first one, where the MATLAB run had 80.000 % (checked on 2026-11-30 in a copy of the repository as it was before
the change).

## How to run

```
py -3.12 -m bms_core suite scenarios\generated\REQSET-M50T-3S4P-V0 --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-params dut\dut_params_v2.json --dll <bms_dut_v2.dll built from the descriptor> --out <folder>\suite.json
py -3.12 -m bms_core run-b dut\examples\afe_host_i2c\scenarios\SCN-EXAMPLE-CL-SOC-REST-01.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-desc dut\dut_afe_host_i2c_example.json --adapter batch
```

`--adapter python` in place of `--adapter batch` runs the closed loop with the Python engine, without MATLAB; the
state-of-charge table above is from such a run.

## Limits

- The protections of the BQ76952 itself are not modelled. A real design usually keeps the short-circuit protection
  (SCD) of the monitor, because a host poll of 100 ms is far too slow for a short circuit; this example switches it off
  with the others, and the requirement set of the platform has no short-circuit requirement.
- The platform gives the DUT the highest and the lowest series-group voltage only: cell 1 of the model reads the
  highest, cell 2 the lowest, cell 3 their mean. One temperature input (TS1).
- Subcommands complete at once; sleep, balancing, precharge, the ALERT pin and the other registers are not modelled.
- The state of charge is not kept across a power cycle (foxBMS 2 stores it in FRAM).

## Third-party notice

`firmware/soc_counting.c` includes parts of foxBMS 2. Its notice, as the licence asks for it in documentation that comes
with a binary:

```
Copyright (c) 2010 - 2026, Fraunhofer-Gesellschaft zur Foerderung der angewandten Forschung e.V.
All rights reserved.

SPDX-License-Identifier: BSD-3-Clause

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

This product includes parts of foxBMS(R). LibreSolar bms-firmware (Apache-2.0) and the TI manual were read as
references; no code of them is used.
