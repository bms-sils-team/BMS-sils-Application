# Settings of a gauge IC: a data flash export as the DUT configuration

A pack with a gauge IC and a host MCU keeps its protection settings in the data flash of the gauge. This page
describes how the platform reads an export of that data flash (`.gg.csv`) and uses it as the settings of the virtual
gauge (decision of the team lead of 2026-11-16: the main thresholds and what the host firmware uses, not every
parameter). Code: [`bms_core/gauge_gg.py`](../bms_core/gauge_gg.py), command `python -m bms_core gauge-config`, and
the expander "Settings of a gauge IC" on page ③ of the app. It is the gauge-side companion of the host MCU adapter
([`ai_adapter.md`](ai_adapter.md)); unlike that one it uses no language model.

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
  2.7 V) 표시합니다. 설정을 검사하는 펌웨어는 이런 설정에 매 틱 페일세이프로 답합니다.
- **헤더에 고정된 네 값**: 가상 게이지의 셧다운 전압(2700 mV)과 설계 용량(19440 mAh), 그리고 호스트 펌웨어가 의존하는
  SMBus 주소(0x16)와 수동 FET 제어 지연(MFC Delay 0)은 DUT 설정이 아니라 예제 헤더의 상수입니다. 파일의 값과 비교만 하고,
  다르면 "적용되지 않음"이라고 적습니다.
- **가상 게이지의 추가 상수**(2026-11-17): 가상 게이지에 데이터 플래시 값이 더 생겼습니다(직렬 셀 수, 영구 고장 SUV·SOV의
  사용 여부·임계값·지연과 수동 PF 키, SOC Flag Config A·B와 FD·FC·TD·TC 임계값, 충전 종료 값 3개, FET Options [CHGFET],
  Ship 시간 2개, 충전기 감지 임계값, 보안 모드). 모두 같은 헤더의 빌드 상수이고 기본값은 설명서의 기본값입니다. 설정
  파일 읽기는 아직 이 값들을 적용하지 않습니다: 파일의 해당 행은 전처럼 읽기만 하고 쓰지 않습니다.
- **시험용 파일**: `dut/data_flash/m50t_3s4p_test.gg.csv`. 같은 형식으로 **새로 쓴** 파일이며
  장치에서 내보낸 것이 아닙니다. 값은 3S4P M50T 시연 팩의 설정(`dut/dut_params_v2.json`)이고, 매핑하면 그 설정과 칸마다
  같습니다.
- **쓰는 법**: 앱 ③ 페이지 아래쪽 펼침 구역에서 파일을 올리거나 시험용 파일을 고른 뒤 "Use these settings as the DUT
  configuration". 명령줄은 `gauge-config <파일> --reqset <세트>`.
- **한계**: 파라미터 이름은 BQ41Z50 계열 기준입니다. 다른 계열은 이름이 다를 수 있고, 그러면 그 칸은 "행 없음"으로
  남습니다. 가상 게이지는 보호마다 한 단계만 있습니다. 데이터 플래시의 나머지 1000여 개 파라미터는 읽기만 하고 쓰지
  않습니다.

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
virtual gauge acts in the same tick, 0). The values of the file are compared with them; a difference is reported as
not applied.

Since 2026-11-17 the virtual gauge has more data flash values, as build constants of the same header with the
defaults of the manual (`/DNAME=value` sets another one for a build): the number of cells in series
(`VGAUGE_SERIES_CELLS`, also set at run time by `VGauge_SetSeriesCells`), the enable, thresholds and delays of the
permanent failures SUV and SOV and the manual PF key, SOC Flag Config A and B with the set and clear thresholds
of FD, FC, TD and TC, the three charge termination values, FET Options [CHGFET], the two ship times, the charger
present threshold and the security mode. The reader does not apply them yet: it neither sets these constants from
a file nor compares a file's rows with them. Such rows are read and left unused, as before.

## What it tells before a run

- **Differences from the requirement set**: every slot whose value is not the one derived from the requirement set,
  with both values. This is run information; the runs judge.
- **Inconsistent settings**: a recovery threshold on the wrong side of its trip threshold (CUV, OCD and UT recover
  above the trip threshold, the others below). Firmware that checks its configuration, as the examples do, answers
  such settings with its fail-safe in every tick.

## Use

```
py -3.12 -P -m bms_core gauge-config <file.gg.csv> --reqset requirements/REQSET-M50T-3S4P-V0.yaml [--temperature 25 --np 4] [--out <dir>]
py -3.12 -P -m bms_core suite <scenarios> --reqset <set.yaml> --dut-params <dir>/dut_params_gauge.json
```

The command writes `dut_params_gauge.json` (the DUT configuration, for `--dut-params` of `run`, `suite`, `run-b` and
`suite-b`) and `gauge_settings.json` (every slot with the row it came from, the notes and the differences). It ends
with 0 also when slots differ, and with 2 for a file it cannot use.

On page ③ of the app: open "Settings of a gauge IC", upload the export or tick the test file of the example, read
the table and the notes, and press "Use these settings as the DUT configuration".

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

## Limits

- The parameter names are those of the BQ41Z50 family. A gauge of another family may name them differently; its
  slots then stay at the base value with the note that the file has no such row.
- The virtual gauge has one level per protection, one temperature pair for both directions and no recovery delay
  of its own; what a real gauge has beyond that is reported, not modelled.
- The shutdown voltage, the design capacity, the SMBus address and the MFC delay are constants of the example's
  headers. A file with other values does not change them.
- The further data flash values of the virtual gauge (cell count, permanent failures, flags, charge termination,
  shutdown by command) are build constants too, and the reader does not use their rows yet.
- Of the other parameters of a data flash (more than a thousand in a real export) none is used.
