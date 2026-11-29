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
- **과방전 자기 차단**: 아무도 쓰지 않는 팩은 보드 자체가 쓰는 전류(약 40 mA)로 천천히 방전됩니다. 게이지가
  "최저 셀이 셧다운 전압(2700 mV) 아래"라고 알리는 [SDV] 비트를 세우고, 그 상태가 무부하(500 mA 미만)·
  비충전(200 mA 미만)으로 2초 동안 이어지면 호스트가 전원 유지 핀을 Low로 내립니다. 전원을 켠 뒤 120초
  동안은 세지 않습니다(충전기가 충전을 시작할 시간).
- 호스트가 전원을 내린 뒤에는 **팩이 게이지만으로 계속 동작**합니다. 보호 상태와 고장 플래그는 게이지의
  것이고, 호스트가 더하던 동작(온도 고장 시 양쪽 차단)은 없어집니다. 다음 초기화 때까지 호스트는 꺼져
  있습니다.
- 예제 시나리오 `scenarios/SCN-EXAMPLE-IDLE-LOW-VOLTAGE-01.yaml`: 130초 동안 2.75 V, 그 뒤 2.69 V.
  132.0초에 전원 유지 핀이 내려가는 것이 `telemetry.csv`와 결과 그래프의 FET 패널에 나옵니다. 판정은 기존
  보호 요구사항으로만 하며(저전압 보호가 걸리지 않아야 함), 자기 차단 자체를 판정하는 검사는 아직 없습니다.
- SOC 50 %에서 여기까지 걸리는 시간은 계산값으로 약 10.1일입니다.
- **장시간 실행**(2026-11-14 추가)으로 이 과정을 틱마다 펌웨어를 실행하며 돌려 볼 수 있습니다. 프로필
  `long_runs/LONG-EXAMPLE-IDLE-PACK-01.yaml`은 SOC 5 %에서 시작해 23시간 58분 16.9초 뒤에 전원 유지 핀이 내려가는
  것을 보여 줍니다(계산 약 16초). SOC 50 %에서 시작하면 10일 2시간 40분 21.4초입니다(계산 약 3분). 팩은 Simscape 가상
  팩이 아니라 준정적 계산이고, 판정은 하지 않습니다([`docs/long_run.md`](../../../docs/long_run.md)).
- 위 시간들은 2026-11-30 값입니다. 그날 가상 게이지의 OCV 표와 프로필의 팩을 출하 셀 단계 S7로 옮겼습니다.
  S5였을 때는 계산값 약 9.9일, 실행은 19시간 10분 36.7초와 9일 21시간 52분 41.1초였습니다. S7의 표는 쉬는 전압을
  지나므로 2700 mV가 SOC 1.05 %가 아니라 0.07 %입니다.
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
- **명령과 보고**(2026-11-14 추가): 호스트는 팩 바깥의 시스템이 보내는 요청을 듣고, 매 주기 보고를 냅니다.
  - 시스템이 충전도 방전도 요청하지 않으면 그동안 양쪽 FET를 끕니다. 한쪽만 요청하지 않으면 출력은 유지하고
    그 방향의 허용 전류를 0으로 보고합니다(이 호스트는 게이지를 통해 양쪽을 함께 끌 수만 있습니다).
  - 시스템 제어기의 하트비트가 2초 동안 들리지 않으면 다시 들릴 때까지 양쪽 FET를 끕니다.
  - 셧다운 요청이 3회 연속 폴링 동안 유지되면 양쪽 FET를 끄고, 게이지가 차단을 확인한 다음 폴링에서 전원
    유지 핀을 내립니다.
  - 보고 내용: 충전기에 요청하는 전압·전류(12.6 V, 3.888 A), 시스템에 허용하는 충·방전 전류(9.72 A, 19.44 A),
    얼라이브 카운터, 고장 출력, 전원 모드. 이 숫자들은 예제의 설정값입니다.
  - 예제 시나리오 `scenarios/SCN-EXAMPLE-SHUTDOWN-REQUEST-01.yaml`: 3초에 셧다운 요청, 3.2초에 양쪽 FET 차단,
    3.3초에 전원 유지 핀 Low. 실행 폴더에 `commands.csv`와 `report.csv`가 생기고 그래프에 함께 그려집니다.
  - 명령이 들어간 뒤의 구간은 **기록만 하고 판정하지 않습니다**. 요구사항 세트에 명령에 대한 요구사항이 없기
    때문이며, 그런 실행의 결과는 INCONCLUSIVE(검사 `CHK-COMMAND-RESPONSE`)입니다. 판정은 다음 단계입니다.
  - 명령을 주지 않으면(기본값) 판정 결과는 전과 같습니다(174개: 167 PASS, 7 INCONCLUSIVE, 0 FAIL).
- **폐루프(Tier B)에서도 같은 명령·보고가 동작합니다**(2026-11-14). 예제 시나리오
  `scenarios/SCN-EXAMPLE-CL-SHUTDOWN-REQUEST-01.yaml`: 팩이 5 A로 방전하는 중 3.0초에 셧다운 요청, 3.2초에 양쪽 FET
  차단, 3.3초에 팩 전류가 0이 되고 전원 유지 핀이 내려갑니다. 결과 그래프에 명령, 보고, 팩 전류, FET가 함께 나옵니다.
- **가상 게이지 레지스터 확장**(2026-11-17 추가): 이 게이지 계열의 다른 호스트 펌웨어가 쓰는 레지스터와 명령을
  더했습니다. 어댑터로 붙이는 실제 호스트 펌웨어를 위한 것이고, 이 예제의 호스트는 쓰지 않습니다.
  - 워드: Voltage(0x09), AverageCurrent(0x0B, 최근 1초 평균), RemainingCapacity(0x0F), FullChargeCapacity(0x10).
  - 블록: PFStatus(0x53), GaugingStatus(0x56), DAStatus2(0x72), 그리고 DAStatus1의 나머지 필드(셀 3·4 전압, BAT·PACK
    전압, 셀 전류, 전력). 셀 3·4는 최고·최저 셀 전압의 평균입니다(플랫폼이 DUT에 주는 값이 그 둘뿐이기 때문).
  - 영구 고장: SUV·SOV 검사는 빌드 상수(`/DVGAUGE_PF_ENABLE=1`)로 켤 때만 돌고, 수동 PF 키와 고장 주입 함수는 항상
    동작합니다. 영구 고장 상태에서는 양쪽 FET이 꺼지고, 게이지가 셧다운했다가 깨어나도 남아 있으며, 시뮬레이션의
    전원 켜기(초기화 함수)로만 지워집니다.
  - 플래그: FD·TD는 RSOC로, FC·TC는 충전 종료(40초 구간 두 번 연속)로 서고 RSOC 95 %에서 지워집니다.
  - 명령 셧다운(0x0010): [SDM]이 서고 10초 뒤 양쪽 FET 차단, 20초 뒤 게이지가 꺼집니다. 충전기가 팩 단자에 있으면
    꺼지지 않고 기다립니다. 꺼진 게이지는 아무 통신에도 답하지 않고, 충전기 전압이 들어오면 초기화되어 깨어납니다.
  - 보드 모델용 함수: 직렬 셀 수(`VGauge_SetSeriesCells`, 1~4, 전원을 다시 켜도 유지), 팩 단자의 충전기
    전압(`VGauge_SetBusVoltage`), 영구 고장 주입, OperationStatus 읽기, 셧다운 여부.
  - 버스 끊김(시뮬레이션의 결함, `VGauge_SetBusLost`): 호스트가 게이지에 닿지 못합니다. 읽기와 쓰기 모두 응답이 없어
    호스트가 쓴 명령은 도착하지 않고, 게이지 자체는 계속 측정하고 보호하며 FET을 스스로 판단해 잡습니다. 플랫폼이 실행
    중에 버스를 끊는 진입점 `bms_dut_bus_lost_v2`(`dut/interface/bms_dut_v2_bus.h`)를 게이지가 직접 정의합니다.
  - 그 밖의 데이터 플래시 값은 `sim/virtual_gauge.h`의 빌드 상수이고 기본값은 TI 설명서의 기본값입니다. 게이지 설정
    파일(`.gg.csv`)의 값으로 빌드하려면 `python -m bms_core gauge-config`가 쓰는 파일(`virtual_gauge_flash.c`)을
    `virtual_gauge.c` 자리에 넣어 빌드합니다(`docs/gauge_settings.md`).
  - 주의할 점 하나: 거의 가득 찬 팩(최고 셀 4125 mV 이상, RSOC 95 % 초과)을 250 mA 미만으로 80초 동안 충전하면
    게이지가 충전 종료로 보고 CHG FET을 끕니다(설명서의 FET Options 기본값). 요구사항 세트에는 이에 대한
    요구사항이 없어서, 그런 실행에서는 고장 없이 충전 FET이 꺼진 것으로 보입니다. 저장소의 시나리오에는 그런 구간이
    없으며, `/DVGAUGE_FET_OPTIONS_CHGFET=0`으로 빌드하면 FET을 끄지 않습니다.
  - 게이지만 따로 시험합니다: `tests/python/test_virtual_gauge_registers.py`.
- 아직 없는 것: 명령에 대한 반응을 판정하는 검사, RSOC 오차를 판정하는 검사.

## The two parts

| folder | what it is | under test |
|---|---|---|
| `firmware/` (`board.h`, `gauge_drv.h/.c`, `host_app.h/.c`) | the host MCU firmware: the services it asks of its board, a driver for the gauge, the host application | **yes** |
| `sim/` (`virtual_gauge.h/.c`, `sim_board.h/.c`, `sim_entry.c`, `sim_telemetry.c`, `sim_command.c`, `sim_report.c`) | the board on the PC: a virtual gauge, the simulated SMBus, time, the supply-hold pin, the inputs from outside the pack and the report of the host, and the entries of the platform contract | no |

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
first-level protections, chapter 3 for the permanent failures, sections 4.6 and 4.7 for the charge
termination and its flags, sections 5.4.2 and 16.1.11 for the shutdown by command, section 5.6 for the
manual FET control, chapter 16 for commands and status bits). SMBus address 0x16. The header
`sim/virtual_gauge.h` holds the complete description; this section is its short form.

The host of this example reads 0x08, 0x0A, 0x0D, 0x51, 0x54 and the two cell voltages of 0x71, and writes
the three words of the emergency FET shutdown. The other registers and commands (2026-11-17) are there for
host firmware of this gauge family that a drafted adapter attaches to the same gauge
([`docs/ai_adapter.md`](../../../docs/ai_adapter.md), platform part `virtual_gauge`).

| command | name | transfer | content in this model |
|---|---|---|---|
| 0x08 | Temperature | read word | cell temperature, unit 0.1 K |
| 0x09 | Voltage | read word | the sum of the cell voltages, in mV |
| 0x0A | Current | read word, signed | pack current in mA, + charge; limited to -32768 ... 32767 |
| 0x0B | AverageCurrent | read word, signed | the mean of Current over the ticks of the last second |
| 0x0D | RelativeStateOfCharge | read word | state of charge in percent |
| 0x0F | RemainingCapacity | read word | the state of charge times the design capacity, in mAh |
| 0x10 | FullChargeCapacity | read word | the design capacity, in mAh |
| 0x51 | SafetyStatus | read block, 4 bytes | CUV bit 0, COV bit 1, OCC1 bit 2, OCD1 bit 4, OTC bit 12, OTD bit 13, UTC bit 26, UTD bit 27 |
| 0x53 | PFStatus | read block, 4 bytes | SUV bit 0, SOV bit 1, FORCE bit 25, and the bits a board model injected |
| 0x54 | OperationStatus | read block, 4 bytes | DSG bit 1, CHG bit 2, EMSHUT bit 6, SDV bit 10, PF bit 12, XDSG bit 13, XCHG bit 14, SDM bit 16 |
| 0x56 | GaugingStatus | read block, 4 bytes | FD bit 0, FC bit 1, TD bit 2, TC bit 3, DSG bit 6 |
| 0x71 | DAStatus1 | read block, 32 bytes | 16 values of two bytes: cell voltage 1 to 4 in mV (1 = highest, 2 = lowest, 3 and 4 = their mean, 0 for a cell the gauge does not have), BAT voltage, PACK voltage, cell current 1 to 4, cell power 1 to 4, power, average power (powers in cW) |
| 0x72 | DAStatus2 | read block, 26 bytes | 13 values of two bytes: eight temperatures (all of them Temperature), the user temperature (0), uncompensated cell voltage 1 to 4 |
| 0x00 | ManufacturerAccess | write word | 0x270C, then within 4 s 0x043D: both FETs off (emergency FET shutdown); 0x23A7: leave it. 0x0010: shutdown. 0x2857, then within 4 s 0x2A98: permanent failure [FORCE] |

Any other command, and any other address, is not acknowledged.

| protection | measured value | the gauge disables |
|---|---|---|
| COV, cell over-voltage | highest group voltage | charging |
| CUV, cell under-voltage | lowest group voltage | discharging |
| OCC, over-current in charge | pack current | charging |
| OCD, over-current in discharge | pack current | discharging |
| OT, over-temperature | cell temperature | the direction in use: charging while charge current flows (status bit OTC), else discharging (OTD) |
| UT, under-temperature | cell temperature | the direction in use (UTC or UTD) |

Besides the protections:

- **Permanent failure** (chapter 3). SUV (the lowest cell at or below 2200 mV for 5 s) and SOV (the highest
  cell at or above 4500 mV for 5 s) run only in a build with `/DVGAUGE_PF_ENABLE=1`, as the checks of the IC are
  off until they are enabled. The manual PF key and `VGauge_InjectPermanentFail` act in every build. While
  PFStatus is not 0, both FETs are off and OperationStatus carries [PF], [XCHG] and [XDSG]; only a power-on
  ends it.
- **Flags of GaugingStatus** (sections 4.6 and 4.7). [TD] and [FD] follow the state of charge: set at 6 % and
  0 %, cleared at 8 % and 5 %. [TC] and [FC] are set by a valid charge termination and cleared at 95 %. A valid
  charge termination is the end of two 40-s periods in a row with charge current, AverageCurrent below 250 mA,
  the highest cell at 4125 mV or above and more than 0.25 mAh of charge in each. SOC Flag Config A and B choose
  the conditions, those on the cell voltages included. [DSG] is 1 without charge current.
- **The CHG FET at [TC]**. While [TC] is set, the CHG FET is off and OperationStatus carries [XCHG]: FET Options
  [CHGFET] is 1, as in the default of that word in the manual (0x0020; the description of the bit in the same
  section of the manual names 0 as its default).
- **Shutdown by command** (sections 16.1.11 and 5.4.2). The word 0x0010 sets [SDM]. Both FETs go off 10 s later,
  and 20 s after the command the gauge enters SHUTDOWN, unless a charger holds the pack terminal at 3000 mV or
  more: then it waits for the charger to go. In SHUTDOWN it acknowledges nothing and both FETs are off. A
  charger wakes it with a full reset (PFStatus stays). A second command ends both times at once; a sealed gauge
  (`/DVGAUGE_SEALED=1`) takes the command only twice within 4 s.
- **Calls for a board model** (no bus transfers): `VGauge_SetSeriesCells` (1 to 4 cells in series, 3 before the
  first call; the number stays over a power-on), `VGauge_SetBusVoltage` (the voltage a charger holds at the pack
  terminal), `VGauge_InjectPermanentFail`, `VGauge_OperationStatus` and `VGauge_IsShutDown`.
- **A lost bus** (a fault of the simulation, 2026-11-24). `VGauge_SetBusLost(1)` takes the bus between the host and
  the gauge away: no transfer is acknowledged, a read or a write, so nothing the host writes arrives. The gauge
  itself goes on: it measures, protects and holds its FETs by its own decisions, which it cannot do in a tick
  without a valid measurement. A power-on gives the bus back. The gauge defines the platform's entry for this fault
  itself, `bms_dut_bus_lost_v2` (`dut/interface/bms_dut_v2_bus.h`), so every DUT built with it has the entry, and
  the platform takes the bus away during a closed-loop run (`stimulus.bus_lost` of a scenario, or the switch COM BUS
  LOST of page ⑤; [`docs/live_run.md`](../../../docs/live_run.md)). What the host of this example does then follows
  from its own rules: every poll fails, so it reports no valid data and asks for both FETs off, which does not
  arrive; after 3 s without a valid poll it counts the gauge as lost and lets go of its supply. The FETs stay as
  the gauge holds them.
- **Data flash.** The settings above are build constants of `sim/virtual_gauge.h` with the defaults of the manual;
  a build sets another value with `/DNAME=value`, or takes the values of a gauge export (`.gg.csv`) through one
  written file that defines them and includes `virtual_gauge.c`, compiled in its place
  (`python -m bms_core gauge-config`, [`docs/gauge_settings.md`](../../../docs/gauge_settings.md)).

The host of this example sends none of the new commands, and the board of this example calls none of the new
functions. One thing can still act on pack values alone: a pack held near full (the highest cell at 4125 mV or
above, a state of charge above 95 %) on a charge current below 250 mA for 80 s gets its CHG FET switched off by
the gauge. The M50T requirement set has no requirement for that, so such a run would show a charge FET that is
off without a fault. No scenario of the repository holds such a current for 80 s; a build with
`/DVGAUGE_FET_OPTIONS_CHGFET=0` leaves the FET on.

Simplifications:

- A register is the value of the virtual pack, rounded to the unit of the register and limited to its range.
  The measurement error and the update period of a real gauge are not modelled. The protections use the
  values before rounding, so a trip comes in the tick the requirement expects; the permanent failures, the
  flags and the charge termination use the registers.
- The thresholds and delays of the six protections are the DUT configuration of the platform (UI page ③,
  `dut/dut_params_v2.json`); it plays that part of the data flash. Delays count ticks.
- One over-temperature and one under-temperature setting serve both directions.
- The manual FET control acts in the same tick (the manual's default, MFC Delay = 0).
- The platform gives the DUT only the highest and the lowest cell voltage: cells 3 and 4 are their mean, every
  cell current is the pack current, and the voltage at the BAT pin is the sum of the cells.
- AverageCurrent is the mean over the ticks of the last second; the manual does not say how the IC averages.
- State of charge: the first valid measurement sets it from the open-circuit-voltage table of the cell, with
  the lowest cell voltage; after that the gauge counts the charge of its current register against the design
  capacity. The table and the capacity (19440 mAh) are those of the shipped 3S4P M50T pack
  (`engine/plant`); for another pack they must be changed, as the data flash of a real gauge. No
  temperature or load correction, no learning: a first measurement under load starts with an error. The
  state of charge is not moved to 100 % at a valid charge termination either, so a termination at 95 % or
  below sets neither [TC] nor [FC] (they are cleared at 95 %).
- Of the voltage-based shutdown of the gauge (manual section 5.4.1) only the first step is modelled: while
  the register of the lowest cell is below the shutdown voltage (2700 mV, `VGAUGE_SHUTDOWN_VOLTAGE_MV`),
  OperationStatus carries [SDV]. The bit follows the register, without a delay and without a latch. The
  gauge does not switch its discharge FET off after a shutdown time, and it enters SHUTDOWN by the command
  only.
- With an implausible pack value, invalid settings or an invalid protection state the gauge goes to its
  safe state: every protection tripped, both FETs off, and no transfer is acknowledged in that tick.
- The pack terminal is one voltage level that a board model sets. A level equal to the charger present
  threshold counts as a charger, and the wake-up uses that threshold too. The PACK voltage of DAStatus1 is
  the voltage at that terminal with ideal FETs and body diodes: the cell stack while the DSG FET is on, and
  also while the CHG FET is on and the level is above the stack (a charger whose current the gauge lets in is
  pulled to the cells); otherwise the level itself. So a charger whose current the gauge blocks shows with
  its own voltage, and a terminal that nothing feeds reads 0.
- Of the permanent failures only SUV, SOV and the manual one are modelled. The fuse, the black box and the
  data flash log of a failure are not. PFStatus stays over a SHUTDOWN and its wake-up, as the data flash of the
  IC keeps it; the power-on of the simulation (the reset entry) clears it.
- The charging algorithm, ChargingStatus, BatteryStatus and the gauge modes with their current thresholds and
  relax times are not modelled; charge current is any current above 0.
- No second protection level and no latches.

## The host firmware (under test)

`Host_Init` clears the state and holds the supply of the board. `Host_Poll` runs once per control period:

1. A failed read: the host reports that it has no gauge data and asks for both FETs off.
2. A temperature fault: emergency FET shutdown through the two command words. The gauge alone disables only
   the direction in use. When the fault is gone the host sends the exit word.
3. A voltage or current fault: left to the gauge, which blocks that direction; the other one stays open, so
   that a pack in under-voltage still accepts charge.
4. No valid poll for 3 s: the gauge counts as lost. The host latches this and lets the supply of the board
   go.
5. An idle pack at low voltage: the host latches this and lets the supply of the board go (next section).
6. to 8. The requests of the system the pack is built into, and its heartbeat (section "The system:
   commands and reports").

The host changes the FETs only by commands to the gauge. It keeps the values of its last successful reads,
its flags, the protections it reports, its counters, the inputs it read and the report it sent in one static
status block.

## Self power cut of an idle pack

A pack that nobody uses is still drained by its own board. In this example that is the 40 mA the scenario
gives as pack current. To keep the cells from being drained further, the host lets the supply of its board
go when all of this holds for 2 s (`HOST_LOW_VOLTAGE_HOLD_MS`) and for 10 polls in a row
(`HOST_LOW_VOLTAGE_CONFIRM_POLLS`):

- the gauge reports [SDV]: the lowest cell is below its shutdown voltage of 2700 mV;
- the pack carries no load: the current is below 500 mA in either direction (`HOST_LOW_VOLTAGE_NO_LOAD_MA`);
- the pack is not being charged: the charge current is below 200 mA (`HOST_CHARGE_DETECT_MA`);
- the board has been on for 120 s (`HOST_BOOT_GRACE_MS`), so that a charger that has just been connected
  gets the time to start charging.

With a poll every 100 ms the 2 s decide: the cut comes with the 21st poll in a row for which the conditions
hold. A poll with a load, with a charge current, with the lowest cell back at 2700 mV, or without data from
the gauge starts the count again. The cut is latched (`HOST_FLAG_LOW_VOLTAGE_CUT`) and the supply-hold pin
goes low. The cut is no protection: it changes no FET and no fault bit.

These numbers are settings of this example (`firmware/host_app.h`, `sim/virtual_gauge.h`). They are not
taken from the M50T requirement set, and no requirement of that set describes the self power cut. So no
check judges it: it shows in the telemetry (`fw_supply_hold`, `fw_status`) and in the run plot.

**When the host is off** (after this cut or after a lost gauge) the simulation no longer runs the host
firmware, and the pack goes on with the gauge alone until the next reset:

- protection state, FET permissions and fault mask are those of the gauge; the call returns -1 only in a
  tick in which the gauge has no valid measurement;
- the policy of the host is gone: a temperature fault opens only the FET of the direction in use;
- an emergency FET shutdown that is active when the host goes off stays, because nobody is left to send the
  exit word;
- the telemetry keeps the values of the last poll of the host, the latched flag and the pin at 0, and the
  poll counter stands still.

The scenario [`scenarios/SCN-EXAMPLE-IDLE-LOW-VOLTAGE-01.yaml`](scenarios/SCN-EXAMPLE-IDLE-LOW-VOLTAGE-01.yaml)
shows it in a host run (Tier A): 130 s at 2.75 V on the lowest cell, then 2.69 V, with -40 mA. The supply-hold
pin goes low at t = 132.0 s. The verdict is PASS: it comes from the under-voltage requirement, which must not
trip at 2.69 V.

How long a pack takes to get there can be calculated. With the open-circuit-voltage table and the
design capacity of the virtual gauge, 2700 mV is a state of charge of 0.07 %. From 50 % that is
(0.50 - 0.0007) x 19.44 Ah / 0.040 A = 243 h, about 10.1 days. Near that point the voltage of a cell falls by
about 0.5 mV per minute, so a Tier A scenario steps the voltage instead of waiting.

A long run of the host runner ([`docs/long_run.md`](../../../docs/long_run.md)) runs the way there with the
firmware in every tick. The profile
[`long_runs/LONG-EXAMPLE-IDLE-PACK-01.yaml`](long_runs/LONG-EXAMPLE-IDLE-PACK-01.yaml) starts a 3S4P pack at 5 %
with the 40 mA of the board as the only current:

| start | the supply-hold pin goes low after | lowest group then | ticks run |
|---|---|---|---|
| 5 % (the profile) | 23:58:16.9 | 2.699 V at 0.07 % | 898 970 |
| 50 % (`initial_soc: 0.50`, `duration_s: 1036800`) | 10 d 02:40:21.4 | 2.699 V at 0.07 % | 8 772 215 |

From then on the board draws nothing and the state of charge stays. The pack of a long run is a quasi-static
calculation (open-circuit voltage and ohmic resistance from the cell tables, the charge counted), not the
Simscape pack, and a long run is not judged: it gives a record, an event list, a sparse log and a plot. The
states of charge of this run (5 % down to 0.07 %) lie outside the bins the validity map of the cell stage
validates (0.30 to 0.50); the record of the run says so.

The numbers of this section are those of 2026-11-30, when the table of the virtual gauge and the pack of the
profile moved to the cell stage the platform ships since that day, S7. With S5, shipped until then, the table
put 2700 mV at 1.05 %, the calculation gave 238 h (about 9.9 days), and the two runs took 19:10:36.7 (726 368
ticks) and 9 d 21:52:41.1 (8 599 612 ticks). The table of S7 goes through the rested voltages of the cell, so
its lowest point is 2.690 V and the shutdown voltage of the gauge lies almost at the empty cell.

Limits:

- The virtual pack does not model the current of the board. A Tier A scenario gives it as pack current, and
  there it does not stop when the pin goes low. In a long run the profile gives it (`board_current_a`), and
  it stops with the pin.
- A closed-loop run (Tier B) from a usual state of charge down to this voltage would take days of simulated
  time; the example has no closed-loop scenario for the cut. The long run covers that time with its simpler
  pack.
- On the real IC the gauge would go on to its own shutdown; that part is not modelled (see above).

## The system: commands and reports

The host listens to the system the pack is built into and sends it a report in every poll. On the board
these are two more services of `board.h`: `Board_ReadInputs` (the charge request, the discharge request, the
shutdown request, and whether the system controller is heard) and `Board_SendReport`.

| policy | when | what the host does |
|---|---|---|
| 6 | the system asks for neither charging nor discharging | both FETs off for as long as that holds (`HOST_FLAG_OUTPUT_NOT_WANTED`) |
| 6 | the system does not ask for one of the two | the output stays on: through the gauge the host can only switch both FETs together. It grants no current in that direction, and without the charge request it asks nothing of a charger |
| 7 | the system controller is not heard for 2 s (`HOST_SYSTEM_LOST_MS`) | both FETs off until it is heard again, fault output active (`HOST_FLAG_SYSTEM_LOST`) |
| 8 | the system asks for a shutdown in 3 polls in a row (`HOST_SHUTDOWN_REQUEST_POLLS`) | latched (`HOST_FLAG_SHUTDOWN_REQUEST`): both FETs off; in the first poll in which the gauge confirms that its FETs are shut down, the host lets the supply of the board go |

The report of a poll:

| value | content |
|---|---|
| charge voltage and current asked of a charger | 12.6 V and 3.888 A while the pack may be charged and is below 100 %; else 0 |
| charge limit, discharge limit | 9.72 A and 19.44 A; 0 for a direction that a protection of the gauge blocks, that the system does not ask for, or while the host asks for both FETs off |
| alive counter | one more with every report, 8 bits |
| fault output | 1 with a tripped protection, without gauge data, with a lost gauge or a lost system controller |
| power mode | 0 running; 2 from the poll that latches a shutdown request, and in the last report before the host lets its supply go |

The numbers are settings of this example for the shipped 3S4P pack (`firmware/host_app.h`); they are not
taken from the requirement set.

On the PC, `sim/sim_command.c` defines the command entry `bms_dut_command_v2` and puts the four values this
board has an input for onto the simulated board; `sim/sim_report.c` defines the report entry
`bms_dut_report_v2` and hands out the report the host sent in that control period
([`docs/dut_interface.md`](../../../docs/dut_interface.md), "Commands and reports"). A board whose supply is
off sends nothing: every value of the report is then missing, except the power mode, which is "shut down" as
seen from outside. The other commands (charger present, button, fault reset, heater, fan, balancing) have
no input on this board.

With the defaults of a pack that runs on its own (the system allows charging and discharging, asks for no
shutdown and is heard) none of this changes a judged output.

The scenario [`scenarios/SCN-EXAMPLE-SHUTDOWN-REQUEST-01.yaml`](scenarios/SCN-EXAMPLE-SHUTDOWN-REQUEST-01.yaml)
shows a shutdown request in a host run (Tier A): the request comes at t = 3.0 s, both FETs are off at
t = 3.2 s, and the supply-hold pin goes low at t = 3.3 s. The run folder gets `commands.csv` and
`report.csv`, and the run plot draws the request, the report and the FETs. The verdict of this run is
INCONCLUSIVE, by a rule of the platform: no requirement of the set describes how the pack answers a command,
so the ticks from the request on are recorded and not judged (`CHK-COMMAND-RESPONSE`, `REQ_UNDEFINED`); the
3 s before the request are judged as usual.

The defective copy `mfc_enable_missing` shows in such a run too: the gauge ignores its shutdown command, so
the host never reads the confirmation it waits for, the FETs stay on and the board stays powered.

The closed loop (Tier B) gives the same commands and records the same report. The scenario
[`scenarios/SCN-EXAMPLE-CL-SHUTDOWN-REQUEST-01.yaml`](scenarios/SCN-EXAMPLE-CL-SHUTDOWN-REQUEST-01.yaml) lets
the 3S4P pack discharge with 5 A and asks for the shutdown at t = 3.0 s: both FETs are off at t = 3.2 s, the
pack current is zero at t = 3.3 s (one tick later, the actuator delay of the loop), and the supply-hold pin
goes low at t = 3.3 s. The run plot draws the request, the report, the pack current and the FETs. This run
is INCONCLUSIVE for the same reason: it is judged on the 3 s before the request.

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
host read is drawn in the SOC panel, next to the state of charge derived for the virtual pack. The level of
the supply-hold pin is drawn in the FET panel, with the times at which it changes. What then shows:

- the rounding of the registers: 25.00 degC is read as 298.2 K, that is 25.05 degC; a voltage is off by up
  to 0.5 mV;
- the range of the Current register: a pack current of -38.5 A is read as -32.768 A;
- a tick without a measurement: the DUT input is missing, and the host keeps the last value it could read;
- the reset: the poll counter starts at 1 in every run in which the platform called the reset entry;
- a self power cut: the supply-hold pin goes to 0, the flags carry the latched reason, and the poll counter
  stands still from then on.

These values are run information. No check reads them, and they never change a verdict.

## Internal state and the reset entry

The build record lists eleven variables that keep state: two of the firmware (`s_status` in `host_app.c`,
`s_bus_errors` in `gauge_drv.c`) and nine of the simulation. Every result therefore carries the note for
firmware with internal state ([`docs/dut_interface.md`](../../../docs/dut_interface.md), "Firmware with
internal state").

`sim_entry.c` defines the optional reset entry `void bms_dut_reset_v2(void)` as a power-on reset of the
whole board. The host runner (Tier A) calls it before every scenario, and the closed loop (Tier B) calls it
when the simulation starts. Where nothing calls it, the board powers on once, on its first tick.

## Using it

In the app: page ② Firmware (DUT) → "team firmware" → folder `dut\examples\gauge_host_smbus` → "Copy the
.c and .h files of this folder" → "Build for Tier A (MSVC)". The platform finds the eight sources and the two
include folders by itself. Then set the pack, the scenarios and run as for any firmware.

On the command line, from the clone root:

```powershell
$env:PYTHONPATH = (Get-Location).Path
$e = "dut\examples\gauge_host_smbus"
py -3.12 -P -m bms_core.dut_build build --source $e\firmware\gauge_drv.c --source $e\firmware\host_app.c --source $e\sim\sim_board.c --source $e\sim\sim_command.c --source $e\sim\sim_entry.c --source $e\sim\sim_report.c --source $e\sim\sim_telemetry.c --source $e\sim\virtual_gauge.c --include $e\firmware --include $e\sim --out build\gauge_host_smbus --unit-test tests\unit\test_gauge_host_smbus.c
py -3.12 -P -m bms_core suite scenarios\generated\REQSET-M50T-3S4P-V0 --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-params dut\dut_params_v2.json --dll build\gauge_host_smbus\bms_dut_v2.dll
py -3.12 -P -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-desc dut\dut_gauge_host_smbus_example.json --adapter batch
py -3.12 -P -m bms_core run $e\scenarios\SCN-EXAMPLE-IDLE-LOW-VOLTAGE-01.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-params dut\dut_params_v2.json --dll build\gauge_host_smbus\bms_dut_v2.dll
py -3.12 -P -m bms_core run $e\scenarios\SCN-EXAMPLE-SHUTDOWN-REQUEST-01.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-params dut\dut_params_v2.json --dll build\gauge_host_smbus\bms_dut_v2.dll
py -3.12 -P -m bms_core report --reqset requirements\REQSET-M50T-3S4P-V0.yaml --run runs\RUN-20261114-0001 --out reports\example_run.html
py -3.12 -P -m bms_core run-b $e\scenarios\SCN-EXAMPLE-CL-SHUTDOWN-REQUEST-01.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-desc dut\dut_gauge_host_smbus_example.json --adapter batch
py -3.12 -P -m bms_core long-run $e\long_runs\LONG-EXAMPLE-IDLE-PACK-01.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-params dut\dut_params_v2.json --dll build\gauge_host_smbus\bms_dut_v2.dll
```

The fourth command is the self power cut of an idle pack: its run folder gets `telemetry.csv`, in which
`fw_supply_hold` goes from 1 to 0 at t = 132.0 s. The fifth is the shutdown request: its run folder also gets
`commands.csv` and `report.csv`. The sixth writes the HTML report of a run folder, with the run plot; put
the name of the run folder that `run` printed in place of `RUN-20261114-0001`. The seventh is the shutdown
request in the closed loop (MATLAB R2026a). Page ④ of the app lists the scenarios of `scenarios/examples`
only, so this scenario is run from the command line; its run folder under `runs` shows on the result page.
The last one is the long run of the idle pack (about 16 s): it writes `runs\LONG-<day>-<n>` with
`long_run.json`, `events.csv`, `signals_sparse.csv` and `long_run.png`. It is not judged and is not a `RUN-*`
folder, so the result page and the report do not list it.

## What to expect

- While the host runs, host and virtual gauge together behave exactly like the native v2 example
  (`dut/examples/protection_v2`): every output of every tick is equal on the 174 generated M50T scenarios
  and on random sequences with invalid samples (`tests/python/test_dut_gauge_host_smbus.py`; 32 runs of
  100 s, each shorter than the 120 s after power-on in which the host does not cut its supply). The suite
  gives 167 PASS, 7 INCONCLUSIVE and 0 FAIL. In the closed loop (`SCN-COV-CL-301`) `signals.csv` and
  `plant.csv` are byte for byte those of the native example.
- After a self power cut the outputs are those of the gauge alone. On random sequences of 400 s the status,
  the fault mask and the protection state stay those of the native example, and the FETs follow the rules
  of the gauge (the same test file).
- The two defective copies in `tests/fixtures/gauge_host_smbus_fw` differ only in `firmware/gauge_drv.c`:

  | copy | defect | verdicts |
  |---|---|---|
  | `mfc_enable_missing` | the first of the two command words is not sent, so the gauge ignores the second | FAIL in the 38 scenarios in which OT or UT trips (FET_MISMATCH); every other scenario as for the example |
  | `status_byte_order` | the four bytes of a status block are put together in the wrong order | FAIL in 113 scenarios (FAULTMASK_BIT_MISSING, in 57 of them FET_MISMATCH too); every other scenario as for the example |

  Both defects sit in the traffic between host and gauge. A simulation that handed the gauge values to the
  host directly could not show them.
- The C unit test `tests/unit/test_gauge_host_smbus.c` looks at what the judged outputs do not show: the
  registers in the units of the gauge, the state of charge, the number of transfers per poll, the 4 s window
  of the command sequence, the silent gauge, both self power cuts with the conditions that start the count
  again, the pack that goes on with the gauge alone, the command entry, the report entry and the three
  policies for the system. It passes on the example and fails on both copies.
- The gauge alone, with everything the host of this example does not use, is tested by
  `tests/python/test_virtual_gauge_registers.py`: every word and block for one to four cells, the permanent
  failures, the flags, the shutdown by command, and that what the gauge answered before is byte for byte what
  the earlier gauge files answered.

## Not in this example

- A comparison of the state of charge with the virtual pack as a check. The run plot of a closed-loop run draws
  the state of charge the host read next to the one derived for the pack; nothing judges the difference.
- A check that judges the self power cut. It would need a requirement for it first.
- The shutdown of the gauge itself after its shutdown time (the gauge model shuts down by command only, and
  the host of this example sends no such command), and the wake-up of a board whose supply is off (here only
  the next reset powers it on again).
- A check that judges the answer to a command (a shutdown that comes in time, a report that fits the state
  of the pack). The platform records commands and reports and judges the run up to the first command.
- Switching one FET alone on a request for one direction, a shutdown at boot, and the messages of a real
  system bus: the inputs and the report are levels and numbers, not frames.
