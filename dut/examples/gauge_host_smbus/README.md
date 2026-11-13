# Gauge IC + host MCU example with a simulated SMBus

The second example DUT of the pack type "gauge IC + host MCU", for a single stand-alone pack. The host
firmware is written like firmware for an MCU: it keeps its state in static variables and reaches the gauge
over SMBus. On the PC the SMBus traffic is simulated, not replaced (decisions of the team lead, 2026-11-13).

## 한국어 요약

- **게이지 IC + 호스트 MCU 방식** 팩의 두 번째 예제입니다. 단독 팩 구동을 가정하고 새로 쓴 코드입니다.
- `firmware/`가 **검증 대상**(호스트 MCU 펌웨어)입니다. 실제 MCU 코드처럼 초기화 함수와 주기 함수가 있고,
  상태를 static 변수에 두며, 보드 기능(SMBus, 시간, 전원 유지 핀)은 `board.h` 뒤에 있습니다.
- `sim/`은 PC에서 보드를 대신하는 **시뮬레이션**입니다. 가상 게이지(레지스터, 1차 보호, FET 구동, SOC 추정),
  가상 SMBus, 플랫폼 계약 진입점(스텝 함수와 초기화 함수)이 들어 있습니다. 검증 대상이 아닙니다.
- 호스트는 매 주기 게이지를 SMBus로 읽습니다(전압·전류·온도·RSOC·상태 워드). 명령 코드, 비트 위치,
  비상 FET 차단 절차(두 단어를 4초 안에)는 TI BQ41Z50 기술 참조 설명서(SLUUCP8A)의 값입니다.
- 게이지 레지스터는 게이지 단위(mV, mA, 0.1 K, %)로 반올림한 값입니다. 보호 판단은 반올림 전 값으로 하므로
  차단 시점은 플랫폼 요구사항과 같은 틱입니다.
- 호스트가 하는 일: 읽기 실패 시 양쪽 FET 차단 요청과 보고, 온도 고장 시 비상 FET 차단(게이지는 쓰고 있는
  방향만 막음), 전압·전류 고장은 게이지에 맡김, 3초 동안 게이지를 못 읽으면 스스로 전원을 내림.
- 내부 상태가 있으므로 빌드와 결과에 주의 문구가 붙습니다. 초기화 함수가 있어 호스트 실행(Tier A)은
  시나리오마다 보드를 새로 켠 상태에서 시작합니다.
- 판정 결과는 기존 v2 예제와 같습니다(174개 시나리오: 167 PASS, 7 INCONCLUSIVE, 0 FAIL). 폐루프 기록도
  바이트 단위로 같습니다.
- 결함본 두 개(`tests/fixtures/gauge_host_smbus_fw`)는 드라이버만 다릅니다. 차단 명령의 첫 단어를 빼면
  38건, 상태 워드의 바이트 순서를 뒤집으면 113건이 FAIL로 나옵니다. SMBus를 시뮬레이션하기 때문에 잡히는
  결함입니다.
- 호스트가 읽은 값(전압·전류·온도·RSOC)과 호스트 출력(상태 플래그, 전원 유지 핀)은 텔레메트리 진입점으로
  플랫폼에 전달됩니다. 호스트 실행(Tier A)에서는 `telemetry.csv`에 기록되고, 결과 그래프에 "DUT가 본 값"과
  겹쳐 그려집니다.
- 폐루프(Tier B)에서도 같은 값이 `telemetry.csv`에 기록되고, 시뮬레이션을 시작할 때 초기화 함수가 불립니다.
  폐루프 그래프의 SOC 패널에는 호스트가 읽은 RSOC가 가상 팩의 SOC와 함께 그려집니다.
- 아직 없는 것: 상위 제어기의 충·방전 명령, RSOC 오차를 판정하는 검사.

## The two parts

| folder | what it is | under test |
|---|---|---|
| `firmware/` (`board.h`, `gauge_drv.h/.c`, `host_app.h/.c`) | the host MCU firmware: the services it asks of its board, a driver for the gauge, the host application | **yes** |
| `sim/` (`virtual_gauge.h/.c`, `sim_board.h/.c`, `sim_entry.c`, `sim_telemetry.c`) | the board on the PC: a virtual gauge, the simulated SMBus, time and the supply-hold pin, and the entries of the platform contract | no |

The firmware does not know the simulation: it includes `board.h` and its own headers only. On the real MCU
`board.h` would be implemented with the HAL of the MCU vendor; here `sim/sim_board.c` implements it.

One call of `bms_dut_step_v2` is one control period (100 ms, the tick of the M50T requirement set):

1. the simulated time moves on by one period;
2. the virtual gauge takes the values of the virtual pack as its measurement and runs its protections;
3. the host firmware runs one poll: six reads over SMBus, and a command when the FET state must change;
4. the outputs of the contract are taken from the board: the FET permissions are the FET pins of the gauge,
   the fault mask is what the host reports, `count` / `tripped` are the delay counters and trip states of
   the gauge.

## The virtual gauge

A model with the structure of a TI BQ41Z50 (technical reference manual SLUUCP8A: chapter 2 for the
first-level protections, chapter 16 for commands and status bits, section 5.6 for the manual FET control).
SMBus address 0x16.

| command | name | transfer | content in this model |
|---|---|---|---|
| 0x08 | Temperature | read word | cell temperature, unit 0.1 K |
| 0x0A | Current | read word, signed | pack current in mA, + charge; limited to -32768 ... 32767 |
| 0x0D | RelativeStateOfCharge | read word | state of charge in percent |
| 0x51 | SafetyStatus | read block, 4 bytes | CUV bit 0, COV bit 1, OCC1 bit 2, OCD1 bit 4, OTC bit 12, OTD bit 13, UTC bit 26, UTD bit 27 |
| 0x54 | OperationStatus | read block, 4 bytes | DSG bit 1, CHG bit 2, EMSHUT bit 6, XDSG bit 13, XCHG bit 14 |
| 0x71 | DAStatus1 | read block, 32 bytes | cell 1 = highest cell voltage, cell 2 = lowest, in mV; the other fields 0 |
| 0x00 | ManufacturerAccess | write word | 0x270C, then within 4 s 0x043D: both FETs off (emergency FET shutdown); 0x23A7: leave it |

Any other command, and any other address, is not acknowledged.

| protection | measured value | the gauge disables |
|---|---|---|
| COV, cell over-voltage | highest group voltage | charging |
| CUV, cell under-voltage | lowest group voltage | discharging |
| OCC, over-current in charge | pack current | charging |
| OCD, over-current in discharge | pack current | discharging |
| OT, over-temperature | cell temperature | the direction in use: charging while charge current flows (status bit OTC), else discharging (OTD) |
| UT, under-temperature | cell temperature | the direction in use (UTC or UTD) |

Simplifications:

- A register is the value of the virtual pack, rounded to the unit of the register and limited to its range.
  The measurement error and the update period of a real gauge are not modelled. The protections use the
  values before rounding, so a trip comes in the tick the requirement expects.
- Thresholds and delays are the DUT configuration of the platform (UI page ③, `dut/dut_params_v2.json`); it
  plays the part of the data flash. Delays count ticks.
- One over-temperature and one under-temperature setting serve both directions.
- The manual FET control acts in the same tick (the manual's default, MFC Delay = 0).
- State of charge: the first valid measurement sets it from the open-circuit-voltage table of the cell, with
  the lowest cell voltage; after that the gauge counts the charge of its current register against the design
  capacity. The table and the capacity (19440 mAh) are those of the shipped 3S4P M50T pack
  (`engine/plant`); for another pack they must be changed, as the data flash of a real gauge. No
  temperature or load correction, no learning: a first measurement under load starts with an error.
- With an implausible pack value, invalid settings or an invalid protection state the gauge goes to its
  safe state: every protection tripped, both FETs off, and no transfer is acknowledged in that tick.
- No second protection level, no latches, no permanent failure.

## The host firmware (under test)

`Host_Init` clears the state and holds the supply of the board. `Host_Poll` runs once per control period:

1. A failed read: the host reports that it has no gauge data and asks for both FETs off.
2. A temperature fault: emergency FET shutdown through the two command words. The gauge alone disables only
   the direction in use. When the fault is gone the host sends the exit word.
3. A voltage or current fault: left to the gauge, which blocks that direction; the other one stays open, so
   that a pack in under-voltage still accepts charge.
4. No valid poll for 3 s: the gauge counts as lost. The host latches this and lets the supply of the board
   go. The simulation then no longer runs the host, and the board gives no report (return -1) until the
   next reset.

The host changes the FETs only by commands to the gauge. It keeps the values of its last successful reads,
its flags, the protections it reports and its counters in one static status block.

## What the host has: the telemetry entry

`sim_telemetry.c` defines the optional telemetry entry `bms_dut_telemetry_v2`
([`docs/dut_interface.md`](../../../docs/dut_interface.md), "Telemetry"). After every tick it hands the
platform what the host firmware has after its poll: the two cell voltages, the current, the temperature and
the state of charge it read from the gauge, converted from the units of the gauge to V, A, degC and percent,
its flags (`HOST_FLAG_*`), the level of its supply-hold pin and, as the spare value, the number of its polls
since power-on. Before the first poll that worked the measured values are reported as missing. The entry
reads the state of the host and changes nothing.

In a host run (Tier A) and in a closed-loop run (Tier B) the values are written to `telemetry.csv` next to
`signals.csv`, and the run plot draws them over the DUT inputs. In a closed-loop run the state of charge the
host read is drawn in the SOC panel, next to the state of charge derived for the virtual pack. What then
shows:

- the rounding of the registers: 25.00 degC is read as 298.2 K, that is 25.05 degC; a voltage is off by up
  to 0.5 mV;
- the range of the Current register: a pack current of -38.5 A is read as -32.768 A;
- a tick without a measurement: the DUT input is missing, and the host keeps the last value it could read;
- the reset: the poll counter starts at 1 in every run in which the platform called the reset entry.

These values are run information. No check reads them, and they never change a verdict.

## Internal state and the reset entry

The build record lists eight variables that keep state: two of the firmware (`s_status` in `host_app.c`,
`s_bus_errors` in `gauge_drv.c`) and six of the simulation. Every result therefore carries the note for
firmware with internal state ([`docs/dut_interface.md`](../../../docs/dut_interface.md), "Firmware with
internal state").

`sim_entry.c` defines the optional reset entry `void bms_dut_reset_v2(void)` as a power-on reset of the
whole board. The host runner (Tier A) calls it before every scenario, and the closed loop (Tier B) calls it
when the simulation starts. Where nothing calls it, the board powers on once, on its first tick.

## Using it

In the app: page ② Firmware (DUT) → "team firmware" → folder `dut\examples\gauge_host_smbus` → "Copy the
.c and .h files of this folder" → "Build for Tier A (MSVC)". The platform finds the six sources and the two
include folders by itself. Then set the pack, the scenarios and run as for any firmware.

On the command line, from the clone root:

```powershell
$env:PYTHONPATH = (Get-Location).Path
$e = "dut\examples\gauge_host_smbus"
py -3.12 -P -m bms_core.dut_build build --source $e\firmware\gauge_drv.c --source $e\firmware\host_app.c --source $e\sim\sim_board.c --source $e\sim\sim_entry.c --source $e\sim\sim_telemetry.c --source $e\sim\virtual_gauge.c --include $e\firmware --include $e\sim --out build\gauge_host_smbus --unit-test tests\unit\test_gauge_host_smbus.c
py -3.12 -P -m bms_core suite scenarios\generated\REQSET-M50T-3S4P-V0 --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-params dut\dut_params_v2.json --dll build\gauge_host_smbus\bms_dut_v2.dll
py -3.12 -P -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-desc dut\dut_gauge_host_smbus_example.json --adapter batch
```

## What to expect

- Host and virtual gauge together behave exactly like the native v2 example (`dut/examples/protection_v2`):
  every output of every tick is equal on the 174 generated M50T scenarios and on long random sequences with
  invalid samples (`tests/python/test_dut_gauge_host_smbus.py`). The suite gives 167 PASS, 7 INCONCLUSIVE
  and 0 FAIL. In the closed loop (`SCN-COV-CL-301`) `signals.csv` and `plant.csv` are byte for byte those of
  the native example.
- The two defective copies in `tests/fixtures/gauge_host_smbus_fw` differ only in `firmware/gauge_drv.c`:

  | copy | defect | verdicts |
  |---|---|---|
  | `mfc_enable_missing` | the first of the two command words is not sent, so the gauge ignores the second | FAIL in the 38 scenarios in which OT or UT trips (FET_MISMATCH); every other scenario as for the example |
  | `status_byte_order` | the four bytes of a status block are put together in the wrong order | FAIL in 113 scenarios (FAULTMASK_BIT_MISSING, in 57 of them FET_MISMATCH too); every other scenario as for the example |

  Both defects sit in the traffic between host and gauge. A simulation that handed the gauge values to the
  host directly could not show them.
- The C unit test `tests/unit/test_gauge_host_smbus.c` looks at what the judged outputs do not show: the
  registers in the units of the gauge, the state of charge, the number of transfers per poll, the 4 s window
  of the command sequence, the silent gauge and the self power cut. It passes on the example and fails on
  both copies.

## Not in this example

- A comparison of the state of charge with the virtual pack as a check. The run plot of a closed-loop run draws
  the state of charge the host read next to the one derived for the pack; nothing judges the difference.
- Commands of a system controller (charge, discharge), a shutdown at boot, a manual shutdown and the report
  of the host to a system bus.
