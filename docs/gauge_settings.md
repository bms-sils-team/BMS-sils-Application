# Settings of a gauge IC: a data flash export as the DUT configuration

A pack with a gauge IC and a host MCU keeps its protection settings in the data flash of the gauge. This page
describes how the platform reads an export of that data flash (`.gg.csv`) and uses it as the settings of the virtual
gauge (decision of the team lead of 2026-11-16: the main thresholds and what the host firmware uses, not every
parameter). Code: [`bms_core/gauge_gg.py`](../bms_core/gauge_gg.py), command `python -m bms_core gauge-config`, and
the section "Gauge IC settings (.gg.csv)" on page ③ of the app. It is the gauge-side companion of the host MCU adapter
([`ai_adapter.md`](ai_adapter.md)); unlike that one it uses no language model.

The export reaches the virtual gauge on two paths. The thresholds and delays of the six protections are the DUT
configuration, handed to the firmware with every tick ("The mapping"). The rest of the data flash that the virtual
gauge has (flags, charge termination, permanent failures, shutdown by command, cell count, capacity) are build
constants of the gauge, and a build takes them from the export through one written C file ("The data flash of a
build").

## 한국어 요약

- **무엇인가**: 게이지 IC + 호스트 MCU 팩에서 보호 설정은 게이지의 데이터 플래시에 들어 있습니다. 제조사 도구가 내보내는
  설정 파일(`.gg.csv`, "Texas Instruments Data Flash File")을 **코드로** 읽어, 가상 게이지의 설정인 DUT 설정(임계값 12개,
  지연 12개)으로 바꿉니다. 언어 모델은 쓰지 않습니다.
- **매핑 범위**(팀장 결정): COV, CUV, OCC, OCD와 온도 쌍(OT, UT)의 트립·복귀 임계값과 지연 20칸입니다. 단위는 게이지
  단위(mV, mA, 초, °C)에서 계약 단위(V, A, 틱, °C)로 바꿉니다. 이 게이지 계열에 파라미터가 없는 4칸(COV·CUV·OT·UT의 복귀
  지연)은 요구사항 세트에서 유도한 값을 그대로 두고, 그렇게 했다고 표시합니다.
- **매핑하지 않는 것은 조용히 넘기지 않고 적습니다**: 2단계 과전류(OCC2, OCD2), 하드웨어 보호, 충전 방향 온도 쌍(OTC,
  UTC), COV의 다른 온도 구간 값이 다를 때, 영구 고장, 충전 알고리즘, 게이징 파라미터.
- **요구사항과 다른 칸을 실행 전에 보여 줍니다**: 데이터 플래시 값이 요구사항 세트에서 유도한 설정과 다르면 칸마다 두 값을
  나란히 적습니다. 실행하면 그 차이가 FAIL로 나타납니다(예: CUV 2.6 V로 두면 스위트 174건 중 CUV 시나리오 4건 FAIL).
- **앞뒤가 안 맞는 설정도 실행 전에 적습니다**: 복귀 임계값이 트립 임계값의 잘못된 쪽에 있으면(예: CUV 트립 2.8 V, 복귀
  2.7 V) 표시합니다. 셀 전압 임계값이 음수이거나 과전류 트립 임계값의 부호가 반대여도 표시합니다(2026-11-18 추가). 가상
  게이지와 설정을 검사하는 펌웨어는 이런 설정에 매 틱 페일세이프로 답합니다.
- **반대 방향 전류로 복귀하는 설정(2026-11-18)**: 이 게이지 계열은 과전류 보호를 반대 방향 전류로 푸는 것이
  기본값입니다(설명서 기본값: OCC 복귀 임계값 -200 mA, OCD 복귀 임계값 200 mA). 틀린 데가 없는 실제 파일에 이 값이 들어
  있습니다.
  - 가상 게이지는 이 설정을 실제 IC처럼 받습니다(팀장 결정). OCC가 트립되면 방전 전류가, OCD가 트립되면 충전 전류가
    복귀 지연 동안 흘러야 풀립니다.
  - 보호를 스스로 실행하는 예제 펌웨어는 계약대로 이 값을 받지 않고 매 틱 페일세이프로 답합니다. 설정 화면은 어떤
    DUT로 실행할지 모르므로 두 경우를 모두 알려 줍니다.
  - 요구사항 세트와는 복귀 조건이 다르므로 그 차이가 FAIL로 나타납니다(M50T 설정에 이 두 값을 넣으면 174건 중 40건
    FAIL, 전부 OCC·OCD의 복귀 누락).
- **헤더에 고정된 네 값**: 가상 게이지의 셧다운 전압(2700 mV)과 설계 용량(19440 mAh), 그리고 호스트 펌웨어가 의존하는
  SMBus 주소(0x16)와 수동 FET 제어 지연(MFC Delay 0)은 DUT 설정이 아니라 예제 헤더의 상수입니다. DUT 설정으로는 전달되지
  않습니다. 앞의 두 값은 아래의 "빌드의 데이터 플래시"로 적용되고, 뒤의 두 값(호스트 펌웨어 쪽)은 비교만 합니다.
- **빌드의 데이터 플래시**(2026-11-17): 가상 게이지의 나머지 데이터 플래시 값 33개를 설정 파일에서 읽어 빌드에 넣습니다.
  대상은 설계 용량, 셧다운 전압, 직렬 셀 수(DA Configuration [CC1, CC0]), 영구 고장 SUV·SOV의 사용 여부·임계값·지연,
  SOC Flag Config A·B, FD·FC·TD·TC의 설정·해제 임계값 16개, 충전 종료 값 3개, FET Options [CHGFET], Ship 시간 2개,
  충전기 감지 임계값입니다. 값마다 설명서의 범위와 단위를 검사하고, 벗어나면 파일 전체를 받지 않습니다.
  - 방법: 플랫폼이 C 파일 하나(`virtual_gauge_flash.c`)를 씁니다. 파일에 행이 있는 상수만 `#define`으로 정하고
    `virtual_gauge.c`를 포함합니다. 빌드의 소스 목록에서 이 파일이 `virtual_gauge.c` 자리를 대신합니다. 가상 게이지
    소스, 계약, 빌더, 엔진은 바뀌지 않습니다.
  - 파일에 행이 없는 상수는 헤더의 값을 그대로 씁니다. 보안 모드와 수동 PF 키 두 워드는 내보내기 파일에 행이 없어
    헤더의 상수로 남습니다.
  - 가상 게이지가 따라 하지 못하는 내용은 적습니다: FET Options의 [CHGFET] 외 비트, Enabled PF A의 SUV·SOV 외 비트,
    SUV와 SOV 중 하나만 켠 설정(게이지의 스위치가 하나라 둘 다 끕니다), FET Off Time이 Delay보다 긴 설정.
  - 승인된 어댑터: `adapter-gauge <작업 폴더> <파일>` 또는 앱 ③의 "Use these settings"가 그 어댑터를 이 데이터
    플래시로 다시 빌드합니다. 어댑터의 파일과 승인 기록은 그대로이고, 새 빌드 폴더에 자기 기록이 생깁니다.
- **시험용 파일**: `dut/data_flash/m50t_3s4p_test.gg.csv`. 같은 형식으로 **새로 쓴** 파일이며
  장치에서 내보낸 것이 아닙니다. 값은 3S4P M50T 시연 팩의 설정(`dut/dut_params_v2.json`)이고, 매핑하면 그 설정과 칸마다
  같습니다.
- **쓰는 법**: 앱 ③ 페이지의 "Gauge IC settings (.gg.csv)" 구역(페이지 맨 위의 링크로 바로 갑니다. 접혀 있지 않습니다)에서
  파일을 올리거나 시험용 파일을 고른 뒤 "Use these settings as the DUT configuration". 같은 버튼이 DUT 설정과 빌드의
  데이터 플래시를 함께 적용합니다. 이렇게 쓴 파일은 이 PC의 `runs/ui/gauge_files`에 사본으로 남아(최근 8개), 다음부터는
  파일을 다시 찾지 않고 "Or a file that was used on this PC before" 목록에서 고를 수 있습니다. 다른 파일을 올리면 그
  파일로 바뀝니다. 명령줄은
  `gauge-config <파일> --reqset <세트>`(DUT 설정, 데이터 플래시 파일, 예제용 디스크립터를 씀)와
  `adapter-gauge <작업 폴더> <파일>`.
- **다른 게이지 IC의 설정(2026-11-18)**: 다른 계열·다른 제조사의 IC는 파라미터 이름, 단위, 파일 형식이 달라 이
  판독기의 표로는 읽지 못합니다. 두 단계로 갑니다.
  - 모델이 읽고 사람이 승인: 설정 파일과 그것을 읽는 법이 적힌 문서 쪽을 어댑터 초안 요청에 첨부하면, 초안이 읽은
    값을 표로 냅니다(칸, 계약 단위의 값, 파일의 파라미터와 원래 값, 환산 방법, 근거). 어댑터를 승인하는 사람이 이
    표를 설정 파일과 대조합니다.
  - 코드가 DUT 설정으로 바꿈: 승인된 값을 칸에 넣고 초를 틱으로 바꿉니다(모델 없음). 표에 없는 칸은 요구사항
    세트에서 유도한 값을 그대로 두고, 요구사항 세트와 다른 칸을 실행 전에 보여 줍니다.
  - 쓰는 곳: ③ 화면 "Settings of another gauge IC (read by the adapter draft)"의 "Use these settings as the DUT
    configuration", 명령줄 `adapter-settings <작업 폴더> --reqset <세트>`. 어댑터가 승인된 뒤에만 쓸 수 있습니다.
- **요구사항 세트가 다루지 않는 팩(2026-11-27)**: 데이터 플래시에는 병렬 수를 적는 칸이 없습니다. 게이지는 직렬 셀
  수와 팩 용량만 압니다. 그래서 요구사항 세트에 그 병렬 수의 과전류 요구가 없어도(M50T 세트의 과전류 요구는 Np 4 전용)
  설정 파일이 있으면 DUT 설정을 만듭니다.
  - 세트가 값을 주지 않는 채널(예: Np 2의 OCC·OCD)은 파일의 값만으로 채우고, 화면과 명령이 그 채널을 알려 줍니다.
    그 채널은 실행은 되지만 **판정하지 않습니다**(그 요구사항을 검증하는 시나리오는 INCONCLUSIVE, NOT_APPLICABLE).
  - 파일에도 세트에도 값이 없는 칸은 그 칸의 이름을 적어 거절합니다.
  - **용량 확인**: 병렬 수의 한계는 Design Capacity 파라미터의 상한(이 계열 32767 mAh)뿐입니다. 셀 용량 × Np가 그
    이하이면 맞는 팩이고, 넘으면 이 게이지로는 그 팩의 용량을 설정할 수 없다고 알립니다(M50T 4.86 Ah면 6P까지).
    파일의 Design Capacity가 팩 용량과 10 % 넘게 다르면 다른 팩의 파일일 수 있다고 알립니다. 판정이 아니라 안내입니다.
  - 파일 없이 그런 팩을 돌리려 하면 전과 같이 막고, 안내문이 이 방법을 알려 줍니다.
- **한계**: 파라미터 이름은 BQ41Z50 계열 기준입니다. 다른 계열은 이름이 다를 수 있고, 그러면 그 칸은 "행 없음"으로
  남습니다. 레지스터 맵이 다른 게이지 IC(다른 제조사의 것 포함)의 설정 파일은 이 판독기가 읽지 않습니다. 그 IC는
  설정 파일과 문서를 어댑터 초안 요청에 첨부하고, 초안이 읽어 낸 값을 사람이 승인한 뒤 DUT 설정으로 씁니다(아래
  "Settings of another gauge IC"). 가상 게이지는 보호마다 한 단계만 있습니다. 데이터 플래시의 값은 빌드할 때 정해지므로 값을 바꾸면 다시
  빌드합니다(앱은 버튼을 누를 때 합니다). 팀 펌웨어가 자기 폴더에 가상 게이지 사본을 넣어 온 경우에는 앱이 그 빌드를
  바꾸지 않습니다. 데이터 플래시의 나머지 1000여 개 파라미터는 읽기만 하고 쓰지 않습니다. 승인된 어댑터는 초안을
  만들 때 복사한 가상 게이지로 빌드합니다. 그래서 2026-11-18의 변경(반대 방향 전류로 복귀하는 설정을 받음) 전에 만든
  어댑터는 그 설정에 여전히 페일세이프로 답합니다. 그런 빌드의 안내문이 이 사실을 알려 주며, 새 게이지로 빌드하려면
  `adapter-refresh-parts <작업 폴더>`로 부품만 오늘의 것으로 바꾸고(모델 호출 없음) 다시 승인합니다.

## The file

The export is text: comment lines that start with `*`, then one line per parameter with five quoted fields.

```
* Texas Instruments Data Flash File
* Field Order: Class name, Subclass name, Parameter name, Parameter Value, Display Units
"Protections","CUV","Threshold","2500","mV"
"Protections","CUV","Delay","5","s"
```

`read_gg` reads it as it is, with either line end, with or without a byte order mark, in UTF-8 or in the Windows
code page such exports also come in. A line that is neither a comment nor a five-field row, a parameter given twice
and a file without rows are refused with one sentence that names the line. Nothing is guessed.

## The mapping

The DUT configuration has 12 thresholds and 12 delays in the slot order of the contract: COV, CUV, OCC, OCD, OT, UT,
each with trip and recovery. `MAPPING` in `bms_core/gauge_gg.py` names the row of each slot (parameter names of the
BQ41Z50 family, technical reference manual SLUUCP8A, chapter 2):

| slot | row of the file (class Protections) | unit of the file | unit of the slot |
|---|---|---|---|
| COV trip, recovery | COV / Threshold Standard Temp High, Recovery Standard Temp High | mV | V |
| CUV trip, recovery | CUV / Threshold, Recovery | mV | V |
| OCC trip, recovery | OCC1 / Threshold, OCC / Recovery Threshold | mA | A |
| OCD trip, recovery | OCD1 / Threshold, OCD / Recovery Threshold | mA | A |
| OT trip, recovery | OTD / Threshold, Recovery | degC | degC |
| UT trip, recovery | UTD / Threshold, Recovery | degC | degC |
| trip delays | COV, CUV, OCC1, OCD1, OTD, UTD / Delay | s | ticks |
| OCC, OCD recovery delay | OCC, OCD / Recovery Delay | s | ticks |
| COV, CUV, OT, UT recovery delay | no row: this gauge recovers without a delay of its own | - | the base value |

- A row in another unit than the table expects, or with a value that is no number, is refused, never converted.
- A delay becomes ticks of the requirement set's tick; one that is no whole number of ticks is rounded to the
  nearest (at least 1) and named.
- A slot the file has no row for keeps the value of the base configuration, the one derived from the requirement
  set at the given temperature and Np, and the result says so.
- The signs are those of the gauge and of the contract alike: charge current positive, discharge current negative.

Reported and not used: the second level of the over-current protections, the hardware protections, the
charge-direction temperature pair, the other temperature ranges of COV when their values differ, and everything
outside the class Protections except the two constants below.

Four settings are constants of the example's headers and not part of the DUT configuration. Two belong to the
virtual gauge (`dut/examples/gauge_host_smbus/sim/virtual_gauge.h`): the shutdown voltage (Power / Shutdown /
Shutdown Voltage, 2700 mV) and the design capacity (Gas Gauging / Design / Design Capacity mAh, 19440 mAh). Two are
what the host firmware depends on: the SMBus address it talks to (Settings / SMBus / Address, hexadecimal digits,
0x16) and the delay of the manual FET control (Power / Manual FET Control / MFC Delay, in units of 0.25 s; the
virtual gauge acts in the same tick, 0). The values of the file are compared with them. The DUT configuration
cannot carry any of the four; a difference is reported. The two of the virtual gauge are applied by a build with the
data flash of the file (next section); the two of the host firmware are not applied by anything the platform does.

## The data flash of a build

Besides the six protections the virtual gauge has 36 build constants of its header, with the defaults of the manual
(`dut/examples/gauge_host_smbus/sim/virtual_gauge.h`). `flash_constants` reads 33 of them from an export, by the
tables `FLASH_NUMBERS` and `FLASH_WORDS` in `bms_core/gauge_gg.py` (parameter names and ranges of SLUUCP8A,
chapter 17):

| constant of the header | row of the file | unit, range |
|---|---|---|
| `VGAUGE_DESIGN_CAPACITY_MAH` | Gas Gauging / Design / Design Capacity mAh | mAh, 100 to 32767 |
| `VGAUGE_SHUTDOWN_VOLTAGE_MV` | Power / Shutdown / Shutdown Voltage | mV, 0 to 32767 |
| `VGAUGE_SERIES_CELLS` | Settings / Configuration / DA Configuration, bits [CC1, CC0] plus one | word |
| `VGAUGE_PF_ENABLE` | Settings / Manufacturing / Mfg Status init [PF_EN] with Settings / Permanent Failure / Enabled PF A [SUV] and [SOV] | words |
| `VGAUGE_SUV_THRESHOLD_MV`, `VGAUGE_SUV_DELAY_S`, and the same for SOV | Permanent Fail / SUV, SOV / Threshold, Delay | mV, 0 to 32767; s, 0 to 255 |
| `VGAUGE_SOC_FLAG_CONFIG_A`, `_B` | Settings / Configuration / SOC Flag Config A, B | word, up to 0x0FFF and 0x00FF |
| `VGAUGE_<FD, FC, TD, TC>_<SET, CLEAR>_VOLTAGE_MV` | Gas Gauging / FD, FC, TD, TC / Set, Clear Voltage Threshold | mV, 0 to 5000 |
| `VGAUGE_<FD, FC, TD, TC>_<SET, CLEAR>_RSOC_PCT` | Gas Gauging / FD, FC, TD, TC / Set, Clear % RSOC Threshold | %, 0 to 100 |
| `VGAUGE_CHARGE_TERM_TAPER_CURRENT_MA`, `_VOLTAGE_OFFSET_MV`, `_CHARGING_VOLTAGE_MV` | Advanced Charging Algorithm / Termination Config / Charge Term Taper Current, Voltage Offset, Charging Voltage | mA, mV, mV; 0 to 32767 |
| `VGAUGE_FET_OPTIONS_CHGFET` | Settings / Configuration / FET Options, bit [CHGFET] | word |
| `VGAUGE_SHIP_FET_OFF_TIME_S`, `VGAUGE_SHIP_DELAY_S` | Power / Ship / FET Off Time, Delay | s, 0 to 127 and 0 to 254 |
| `VGAUGE_CHARGER_PRESENT_THRESHOLD_MV` | Power / Shutdown / Charger Present Threshold | mV, 0 to 32767 |

- A number is read in the unit of the table and must be a whole number inside the range the manual gives; a word is
  read as hexadecimal digits, with or without `0x`. Anything else refuses the whole file with one sentence that names
  the line.
- A constant the file has no row for keeps the value of the header. Three constants have no row in an export and
  stay what the header or a build says: the security mode (`VGAUGE_SEALED`) and the two words of the manual
  permanent failure key.
- The class of the charging algorithm is read as the manual spells it and as the export of the tool does
  ("Advanced Charge Algorithm"), and the status word as "Mfg Status init" or "Manufacturing Status Init".
- One switch of the virtual gauge stands for both permanent failure checks: it is 1 only when [PF_EN], [SUV] and
  [SOV] are all set. A file that enables one check alone leaves both off, and the result says so.
- What the file sets and the gauge does not have is named: bits of FET Options other than [CHGFET], bits of Enabled
  PF A other than [SUV] and [SOV], and a FET Off Time that is longer than the Delay.
- The cell count of the file is the count before the first call of `VGauge_SetSeriesCells`. A board model or an
  adapter that makes that call sets the number that counts. Page ③ says when the file and the pack of page ① differ.

`flash_source` writes the C file of a build, `virtual_gauge_flash.c`: one `#define` per constant the file has a row
for, each with its row as a comment, then `#include "virtual_gauge.c"`. In the list of sources of a build it takes
the place of `virtual_gauge.c`, whose folder is one of the include folders. Nothing else changes: the gauge files,
the contract, the builder and the engine are the same, the build record lists `virtual_gauge.c` and
`virtual_gauge.h` with their SHA-256 as files the build read, and the written file names the SHA-256 of the export
and of both gauge files. The same export and the same gauge give the same file.

Where a build takes it:

- **The shipped example.** `gauge-config` writes `virtual_gauge_flash.c` and `dut_gauge_host_smbus_flash.json`, the
  descriptor of `dut/examples/gauge_host_smbus` with the written file in place of `virtual_gauge.c`.
- **An approved adapter** ([`ai_adapter.md`](ai_adapter.md)) that builds with the platform part `virtual_gauge`:
  `adapter-gauge <work dir> <file.gg.csv>` builds it again with the data flash, read against the copy of the header
  that adapter builds with. The data flash is configuration of the DUT, as the thresholds and delays are: the
  drafted files, the mapping and the approval stay as they are, and the record of the work folder is not written.
  The build goes to `<work>/build_gauge_<12 digits>` with a record of its own that names the data flash, a descriptor
  for closed-loop runs and `gauge_flash.json`. An adapter that is not approved, whose files changed or that has no
  virtual gauge is refused.
- **The app.** "Use these settings as the DUT configuration" on page ③ also keeps the export for the builds. An
  approved adapter of page ② that builds with the virtual gauge is built again with it, at once or at its approval,
  whichever comes later, and pages ② and ⑤ name the export. "Stop using the data flash of this file" goes back to
  the approved build.

## What it tells before a run

- **Differences from the requirement set**: every slot whose value is not the one derived from the requirement set,
  with both values. This is run information; the runs judge.
- **Inconsistent settings**: what the configuration checks of the C code refuse in the thresholds, the one of the
  virtual gauge and the one of the example firmware alike. Both answer such settings with the fail-safe in every
  tick.
  - A recovery threshold on the wrong side of its trip threshold (CUV, OCD and UT recover above the trip
    threshold, the others below).
  - Since 2026-11-18, a threshold of a cell voltage below 0, and the trip threshold of an over-current protection
    on the wrong side of 0 (OCC below 0, OCD above 0). A temperature has either sign.
- **Recovery by a current in the other direction** (since 2026-11-18): the recovery threshold of OCC below 0, or
  that of OCD above 0. A real export holds this without a mistake in it: a gauge of this family releases an
  over-current protection at or below (OCC) or at or above (OCD) its recovery threshold, and the manual gives
  -200 mA and 200 mA as the defaults (SLUUCP8A, 17.10.6.1 and 17.10.9.1), a current in the other direction.
  - The virtual gauge takes such settings, as the IC does (decision of the team lead of 2026-11-18). A tripped OCC
    stays while charge current flows or the pack rests, and is released when a discharge current at or beyond the
    threshold has held for the recovery delay; OCD the other way round.
  - The example firmware, which runs its own protections, keeps to the contract, which names the recovery
    threshold of OCD as at or below 0 (`dut/interface/bms_dut_v2.h`): it answers such settings with its fail-safe
    in every tick.
  - The settings cannot know which DUT a run will have, so they say both.

A test holds both lists against the C code: twelve configurations are stepped through the example firmware and
through the shipped gauge example, and each answers with the fail-safe where the lists say so and nowhere else.

Against the requirement set, settings with a recovery by a current in the other direction differ in their two
recovery slots, and the runs show it. With -0.2 A and 0.2 A in the settings of the demo pack, the shipped gauge
example gives 127 PASS, 40 FAIL and 7 INCONCLUSIVE in the Tier A suite of 174 scenarios (2026-11-18): every FAIL
is a missed recovery of OCC or OCD, where the requirement set expects the release at 1 A and at -1 A.

## Use

```
py -3.12 -P -m bms_core gauge-config <file.gg.csv> --reqset requirements/REQSET-M50T-3S4P-V0.yaml [--temperature 25 --np 4] [--out <dir>]
py -3.12 -P -m bms_core suite <scenarios> --reqset <set.yaml> --dut-params <dir>/dut_params_gauge.json
```

The command writes `dut_params_gauge.json` (the DUT configuration, for `--dut-params` of `run`, `suite`, `run-b` and
`suite-b`) and `gauge_settings.json` (every slot with the row it came from, the notes and the differences), and for
the data flash of a build `virtual_gauge_flash.c`, `gauge_flash.json` (every constant with its rows) and
`dut_gauge_host_smbus_flash.json`. It ends with 0 also when slots differ, and with 2 for a file it cannot use.

```
py -3.12 -P -m bms_core run-b <scenario> --reqset <set.yaml> --dut-desc <dir>/dut_gauge_host_smbus_flash.json --dut-params <dir>/dut_params_gauge.json
py -3.12 -P -m bms_core adapter-gauge <work dir of an approved adapter> <file.gg.csv> [--out <dir>]
```

The first line runs the shipped example in the closed loop with the data flash of the file. The second builds an
approved adapter with it and prints the DLL for Tier A and the descriptor for the closed loop.

On page ③ of the app: go to "Gauge IC settings (.gg.csv)" (a link at the top of the page leads there; the section
is not folded), upload the export or tick the test file of the example, read the two tables and the notes, and press
"Use these settings as the DUT configuration". A file that was put to use this way is kept as a copy in
`runs/ui/gauge_files` on this PC (the last 8, the last one first) and offered under "Or a file that was used on this
PC before", so a later session needs no file at hand; another upload takes its place as the file in use. The folder
`runs/` is not part of the repository.

## The test file

`dut/data_flash/m50t_3s4p_test.gg.csv` is written by hand in the format of an export. It is
not an export of a device and holds no setting of any product: only the 32 rows the mapping reads, with the values
of the 3S4P LG M50T demo pack (`dut/dut_params_v2.json`, requirement set REQSET-M50T-3S4P-V0 at 25 degC, Np 4).
Mapped, it equals that DUT configuration slot by slot.

## What was checked on 2026-11-16

| check | result |
|---|---|
| the test file mapped against `dut/dut_params_v2.json` | every threshold and delay equal; 20 slots from the file, 4 from the base |
| Tier A suite of 174 scenarios with the settings of the test file (native v2 example firmware) | 167 PASS, 7 INCONCLUSIVE, 0 FAIL, the counts of the reference |
| the same with the CUV threshold of the file at 2600 mV instead of 2500 mV | 163 PASS, 7 INCONCLUSIVE, 4 FAIL; all four are CUV scenarios (false or early trip) |
| the same at 2800 mV, above the recovery threshold of 2700 mV | named as inconsistent before the run; in the run the firmware answers with its fail-safe and every scenario fails |
| a real export of a gauge of this family (1218 rows, kept outside the repository) | read without an error: 20 slots from the file, 4 from the base |

## What was checked on 2026-11-17 (the data flash of a build)

| check | result |
|---|---|
| the mapping against the header | the 33 constants of the two tables and the 3 without a row are exactly the 36 constants of `virtual_gauge.h` |
| the same real export | all 33 constants from the file; one note, the bits of FET Options the gauge does not have |
| a gauge alone built with the written file, against one built from `virtual_gauge.c` with the same values as `/D` definitions | the same answers byte for byte over 6000 random ticks with a charge termination, a permanent failure and a shutdown command; the gauge of the header answers differently |
| closed loop (MATLAB R2026a), the shipped example at 60 % with a data flash that enables SUV at 3900 mV for 2 s (the cells are at 3805 mV) | the gauge opens both FETs at 1.9 s, the 20th tick, and the discharge request of 5 A draws no current; with the gauge of the header both FETs stay on, 5 A flow and the run passes |
| closed loop, real host firmware (kept outside the repository) behind its approved adapter, built again with the data flash of that real export; a shutdown request while discharging | both FETs go off and the gauge enters SHUTDOWN at the two times of the file, where the approved build with the gauge of the header takes the 10 s and 20 s of the manual; the record of the approval is unchanged |

The closed-loop rows show that the written file reaches the build of the harness inside Simulink, which compiles
the same list of sources as the host build.

## Settings of another gauge IC (since 2026-11-18)

A gauge IC of another family, of the same or of another manufacturer, has other parameter names, other units and
another file format, and the table of this reader does not hold them. Its settings reach the DUT configuration in
two steps ([`ai_adapter.md`](ai_adapter.md), "Reference documents and other gauge ICs"):

1. **A model reads, a person approves.** The export of the settings and the pages of the manual that say how it is
   read are attached to the request for an adapter draft. The draft lists what it read in `mapping.gauge_settings`:
   the slot, the value in the unit of the contract, the parameter and its value in the export, the conversion, the
   line and the page. The person who approves the adapter compares these rows with the export.
2. **Code turns the approved rows into the configuration** (`bms_core.gauge_gg.drafted_settings`, no model): the
   values into their slots, seconds into ticks (the nearest, at least 1, with a note when it is not a whole
   number), the value derived from the requirement set for a slot without a row, what the configuration checks
   of the C code refuse ("What it tells before a run"), and the slots that differ from the requirement set.

| | a file of the BQ41Z50 family | another gauge IC |
|---|---|---|
| who reads the file | code, by a table of parameter names | a language model, from the attached documents |
| who checks the reading | tests of the table | the person who approves the adapter, row by row |
| where | page ③ "Gauge IC settings (.gg.csv)", `gauge-config` | page ③ "Settings of another gauge IC (read by the adapter draft)", `adapter-settings <work dir> --reqset <set.yaml>` |
| when it can be used | always | after the approval of the adapter |
| the rest of the data flash (flags, shutdown times, cell count) | sets the virtual gauge of a build | not used |

The DUT configuration written this way names its origin (`source`: the kind, who approved, the SHA-256 of the
adapter record, the documents), and the configuration of the app keeps it under `gauge_draft`.

## A pack the requirement set does not cover (since 2026-11-27)

A data flash has no row for the parallel count. The gauge knows its cells in series (DA Configuration) and the
capacity of the pack (Design Capacity mAh), and its protection settings are in the export whatever a requirement set
covers. The over-current requirements of REQSET-M50T-3S4P-V0 are written for Np 4, so until this change a pack with
another parallel count had no DUT configuration at all, with or without an export: the export was read against a
configuration derived from the whole set, and that derivation was refused.

- The base is now the partial configuration (`bms_core.dut_config.derive_partial_dut_config`): the slots the set
  states at the pack's temperature and Np, and None for a channel without exactly one applicable trip requirement,
  with the channel named. `derive_dut_config` is unchanged and refuses such a pack as before.
- The file fills the slots the set does not state. The result names them (`slots_without_base`), page ③ and
  `gauge-config` say which channels they are, and `differences` leaves them out: there is nothing to compare with.
- A slot that neither the file nor the set holds is refused with one sentence that names it.
- Such a channel is run and **not judged**. A requirement that does not apply gets one check, CHK-APPLICABILITY,
  INCONCLUSIVE with NOT_APPLICABLE (`bms_core/oracle/applicability.py`), and the reference trace follows the logged
  flag of that channel. Page ⑤ says so before a run, in the box "What the queue will run": "Not judged for this
  pack: OCC, OCD". Whether the over-current levels of the file are right for the cells is not checked by anything
  here; a requirement set with over-current requirements for that parallel count is what would judge them.
- Without a file such a pack stays blocked, and the message names this way out.

**The capacity of the pack against the gauge** (`bms_core.gauge_gg.capacity_check`). The parallel count of a pack is
limited only by the largest value the parameter Design Capacity mAh takes, 32767 mAh in this family: a pack fits
while the capacity of one cell times the parallel count is not above it (six M50T cells of 4.86 Ah in parallel). Page
③ and `gauge-config` say whether the pack fits, and compare the Design Capacity of the file with the pack: beyond
10 % they say that the export may belong to another pack. The cell capacity is that of the cell model of the pack
(page ①); `gauge-config --cell-capacity-ah` gives another one. This is information for a person, not a verdict.

Checked on 2026-11-27 (`tests/python/test_gauge_np.py`, `tests/python/test_app_gauge_np.py`): the test file at Np 1,
2, 3 and 8; a file without an over-current row at Np 2 (refused, the slot named); `gauge-config --np 2` and `--np 8`;
page ③ and page ⑤ at Np 2; and a closed-loop run of a 2S2P pack with the shipped gauge example and the Python
engine, whose gauge opens the discharge FET at its own level (-13.1 A after 2 s) while REQ-OCD-TRIP-01 is not judged
and no check of the run fails.

## Limits

- The parameter names are those of the BQ41Z50 family. A gauge of another family may name them differently; its
  slots then stay at the base value with the note that the file has no such row.
- The settings export of a gauge IC with another register map is not read by this reader. A model reads it for an
  adapter draft and a person approves the reading (above). A value that was read or converted wrongly passes every
  check of its form; the rows are the reviewer's to compare, and the list of slots that differ from the
  requirement set shows a wrong value only where it differs from the set. Without an export the thresholds and
  delays are entered in the table "DUT configuration" of page ③, or given as a `--dut-params` file.
- The virtual gauge has one level per protection, one temperature pair for both directions and no recovery delay
  of its own; what a real gauge has beyond that is reported, not modelled.
- The virtual gauge takes the recovery threshold of an over-current protection on the other side of 0 since
  2026-11-18. An approved adapter builds with the copy of the gauge that its draft was built with, so an adapter
  drafted before that still answers such settings with the fail-safe in every tick; it was seen on 2026-11-18 with
  the approved settings of another IC ([`ai_adapter.md`](ai_adapter.md)). The notes of such a build say that its
  copies are not the platform's files of today; `adapter-refresh-parts` takes the parts of today without a model, and
  a person approves the adapter again.
- The contract names the recovery threshold of OCD as at or below 0 (`dut/interface/bms_dut_v2.h`), and the header
  of the contract is not changed. In this one point the virtual gauge follows its IC and not the wording of the
  contract; firmware that runs its own protections decides for itself, and the example firmware keeps to the
  contract.
- The SMBus address and the MFC delay are constants of the host firmware's headers. A file with other values does
  not change them.
- The data flash of the virtual gauge is fixed when the DUT is built. Another export means another build; the app
  makes it when the settings are used, the command line with `adapter-gauge` or the descriptor of `gauge-config`.
- The app builds an approved adapter with the data flash. Team firmware that brings a copy of the virtual gauge in
  its own folder keeps the build the person made on page ②.
- A model of a gauge follows its data flash only as far as the model goes: see "Simplifications" in
  `virtual_gauge.h`. What a file sets beyond that is named and has no effect.
- Of the other parameters of a data flash (more than a thousand in a real export) none is used.
