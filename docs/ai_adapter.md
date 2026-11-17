# Host MCU adapter drafted by a language model

Firmware written for a microcontroller often does not build on a PC as it is. A host MCU adapter closes that gap
without touching the firmware. This page describes the adapter that a language model drafts and a person approves
(decision of the team lead of 2026-11-16). Code: [`bms_core/adapter_ai.py`](../bms_core/adapter_ai.py), commands
`python -m bms_core adapter-draft` and `adapter-approve`, and the tab "Host MCU adapter" on page ② of the app.

## 한국어 요약

- **무엇인가**: MCU용으로 쓴 펌웨어는 PC에서 그대로 빌드되지 않는 경우가 많습니다. 제조사 라이브러리 헤더(STM32 HAL,
  CMSIS, RTOS)를 포함하거나, 계약 함수 `bms_dut_step_v2`가 없거나, 측정값을 드라이버에서 읽기 때문입니다. 어댑터는 그
  틈을 메우는 파일입니다: 제조사 헤더를 대신하는 헤더, 그리고 계약 함수에서 펌웨어의 함수를 부르는 C 파일 하나.
  손으로 쓴 예가 `dut/adapters/v1_to_v2.c`입니다. 이 기능은 그 초안을 언어 모델이 쓰게 하고 사람이 승인합니다.
- **플랫폼이 지키는 것**
  - 펌웨어 파일은 바꾸지 않습니다. 초안은 파일을 **추가**만 하고, 빌드에서 뺄 펌웨어 `.c` 파일(예: 시작 코드가 든
    `main.c`)을 이유와 함께 지정할 수 있습니다. 펌웨어 파일의 SHA-256을 전후로 비교합니다.
  - 어댑터에는 보호 논리를 넣지 않습니다. 초안의 C 파일에서 계약 입력·임계값·지연을 비교하는 줄을 찾아 검토자에게
    먼저 보여 줍니다. 이 검색은 후보를 찾을 뿐이고 아무것도 증명하지 않습니다.
  - 사람이 승인합니다. 빌드되는 초안도 초안일 뿐이고, 승인 전에는 어떤 실행도 그것을 쓰지 않습니다. 승인한 사람의
    이름이 기록에 남습니다.
  - 판정은 그대로 결정적인 코드가 합니다. 모델은 PASS / FAIL을 정하지 않습니다. 빌드되는 초안이 나오지 않으면 그것은
    DUT 빌드 문제(INCONCLUSIVE)이지 펌웨어의 FAIL이 아닙니다.
  - 동의 없이는 소스가 이 PC 밖으로 나가지 않습니다(명령줄은 `--send-sources`, 앱은 체크 상자).
  - 승인 뒤에 펌웨어나 어댑터 파일이 바뀌면 그 빌드의 실행은 막힙니다(다시 초안·승인).
- **모델을 부르는 두 경로**
  - `cli`: 이 PC에 설치되어 로그인된 `claude` 명령줄 도구를 터미널 없이 실행합니다. API 키가 필요 없고, 로그인한
    계정의 사용량을 씁니다. 이 PC의 주인이 자기 계정으로 쓰는 용도입니다.
  - `api`: `anthropic` 패키지와 API 키(`ANTHROPIC_API_KEY`)로 Claude API를 부릅니다. 다른 사람에게 배포하는 경우의
    방식입니다. 2026-11-16 현재 이 PC에는 패키지와 키가 없어 실제 호출로는 확인하지 못했습니다.
- **무엇이 전송되는가**: 요청문(규칙, 계약 헤더 2개, 손으로 쓴 예제 어댑터, 펌웨어 폴더의 모든 `.c`·`.h` 파일, 적었다면
  요청자 메모)이 Anthropic으로 갑니다. `cli` 경로에서는 그 도구가 모든 요청에 덧붙이는 정보(작업 폴더, 운영체제, 로그인 계정)도 함께
  갑니다. 작업 폴더는 빈 임시 폴더로 지정합니다.
- **쓰는 법**: 앱 ② 페이지에서 팀 펌웨어를 첨부한 뒤 "Host MCU adapter" 탭에서(그대로는 빌드되지 않을 펌웨어면 이 탭이
  맨 앞에 옵니다) 동의 → 초안 → 매핑과 파일
  검토 → 이름을 적고 승인. 명령줄은 `adapter-draft <폴더> --send-sources` 다음 `adapter-approve <작업 폴더> --by <이름>`.
- **2026-11-16에 확인한 것**(실제 모델 호출, `cli` 경로): 저장소의 두 시험용 펌웨어에서 첫 시도에 빌드되는 초안이
  나왔습니다. 계약 함수가 없는 펌웨어는 어댑터를 붙여 Tier A 스위트 174건에서 167 PASS / 7 INCONCLUSIVE / 0 FAIL(기준
  펌웨어와 같은 수), 제조사 헤더를 포함한 펌웨어는 어댑터를 붙여 폐루프 1건(`SCN-CL-OCC-STEP-01`) PASS였습니다.
- **플랫폼 부품(가상 게이지)**: 게이지 IC를 SMBus·I2C로 읽고 채널 보호를 그 IC에 맡기는 호스트 펌웨어에는 어댑터가
  게이지 모델을 새로 쓰지 않습니다. 초안이 부품 `virtual_gauge`를 지정하면 플랫폼의 가상 게이지(예제
  `dut/examples/gauge_host_smbus`의 것) 사본이 함께 빌드되고, 펌웨어의 버스 호출이 그 게이지에 닿습니다. 보호 임계값과
  지연은 실행의 DUT 설정(③ 화면, 게이지 설정 파일 `.gg.csv`에서 읽은 값 포함)이 게이지 안에서 동작합니다. 즉 "팩 설정 +
  게이지 설정 + MCU 펌웨어 → 변환 → 시뮬레이션"이 한 흐름으로 이어집니다. 어댑터는 상태·보호 레지스터를 스스로
  답하지 않습니다.
- **가상 게이지가 답하는 범위(2026-11-17 확장)**: 워드 7개(Temperature, Voltage, Current, AverageCurrent, RSOC,
  RemainingCapacity, FullChargeCapacity), 블록 6개(SafetyStatus, PFStatus, OperationStatus, GaugingStatus, DAStatus1,
  DAStatus2), ManufacturerAccess의 수동 FET 제어·셧다운(0x0010)·수동 영구 고장 키입니다. 어댑터는 펌웨어가 전제로 하는
  직렬 셀 수를 `VGauge_SetSeriesCells`로 정하고 매핑의 configuration에 적습니다. 충전기 전압은 계약에 없으므로, 펌웨어가
  PACK 전압으로 충전기를 감지한다면 어댑터가 `VGauge_SetBusVoltage`에 넘기는 값을 매핑의 inputs에 적고 open_questions에
  올립니다. 나머지 데이터 플래시 값은 게이지 헤더의 빌드 상수이며, 초안과 승인 빌드에서는 기본값입니다.
- **게이지 설정 파일의 데이터 플래시로 다시 빌드(2026-11-17)**: 승인된 어댑터가 가상 게이지로 빌드된 것이면, 게이지 설정
  파일(`.gg.csv`)의 나머지 값(플래그 임계값, 충전 종료, 영구 고장, 셧다운 시간, 셀 수, 용량)을 넣어 다시 빌드할 수
  있습니다. 명령줄은 `adapter-gauge <작업 폴더> <파일>`, 앱은 ③ 화면의 "Use these settings as the DUT configuration"입니다.
  데이터 플래시는 임계값·지연과 같은 DUT의 설정이므로 어댑터의 파일, 매핑, 승인 기록은 그대로입니다. 새 빌드는
  `<작업 폴더>/build_gauge_<12자리>`에 자기 기록(`gauge_flash` 항목 포함)과 함께 생깁니다. 승인 전이거나 파일이 바뀐
  어댑터, 가상 게이지가 없는 어댑터는 받지 않습니다. 자세한 내용은 [`gauge_settings.md`](gauge_settings.md).
- **요청자 메모(2026-11-17)**: 초안을 요청하는 사람이 규칙이 정해 두지 않은 선택을 메모로 적을 수 있습니다. 예: 충전기
  전압, 직렬 셀 수, MCU 주변 보드의 배선, 펌웨어에 입력이 없는 명령(셧다운 요청, 고장 리셋)을 어떻게 전달할지. 앱은 ②
  화면의 "Notes for the draft (optional)" 입력란, 명령줄은 `--notes "글"` 또는 `--notes-file <파일>`입니다. 메모는
  요청문에 그대로 들어가고 어댑터 기록(`requester_notes`)에 남아, 승인하는 사람이 무엇을 요청했는지 봅니다. 메모는
  규칙을 풀지 못합니다: 어댑터에 보호 논리를 넣으라거나 펌웨어 파일을 바꾸라는 메모는 따르지 않고 open_questions에
  적도록 요청문의 규칙 13이 정합니다. 메모가 없으면 요청문은 전과 같습니다.
- **UTF-8로 저장한 소스(2026-11-17)**: 한글 주석처럼 ASCII 밖의 글자가 든 UTF-8 파일은 코드 페이지가 949인 Windows에서
  `/utf-8` 없이는 C4819로 빌드가 막힙니다. 이제 플랫폼이 파일을 보고 정합니다: 폴더의 `.c`·`.h`가 모두 UTF-8이고 그중
  하나라도 ASCII 밖의 글자가 있으면 어댑터의 모든 빌드(그리고 ② 화면의 팀 펌웨어 빌드)에 `/utf-8`을 씁니다. 플래그는
  기록에 남고, 폐루프용 디스크립터에도 들어가 폐루프 실행 전 호스트 빌드가 같은 플래그로 돕니다(그 전에는 Tier A는
  돌고 폐루프는 사전 검사에서 막혔습니다). 명령줄의 `--flags`로 직접 정할 수도 있습니다.
- **가상 게이지로 확인한 것(2026-11-16)**: 게이지를 읽는 작은 호스트 펌웨어(준비한 답안, 모델 호출 없음)가 Tier A
  스위트 174건에서 FAIL 없이 판정됐습니다. 실제 호스트 펌웨어 프로젝트(응용 파일 17개, 저장소 밖)에는 실제 모델
  호출로 첫 시도에 빌드되는 초안이 나왔습니다(9분). 이 초안은 사람의 승인 전이라 아직 실행하지 않았습니다.
- **한계**: 두 시험용 펌웨어는 파일 하나짜리입니다. 드라이버가 여러 개인 실제 프로젝트에서는 아직 돌려 보지
  않았습니다. 모델의 답은 부를 때마다 다를 수 있으므로 초안은 파일로 고정하고 해시로 묶습니다. 빌드되고 스위트도
  통과하지만 매핑이 틀린 어댑터가 있을 수 있습니다. 그래서 매핑 검토와 승인이 사람의 일입니다. HTML 리포트에는 아직
  어댑터 표시가 없습니다(실행 화면과 명령줄 출력, DLL 옆의 기록에는 있습니다).

## What an adapter is

The platform calls the firmware through one function, `bms_dut_step_v2` (`dut/interface/bms_dut_v2.h`): four
measurements, thresholds and delays in, FET permissions and fault flags out, once per control period. Firmware for
a microcontroller usually differs from that in three ways:

- it includes headers of the vendor's library, which do not exist on a PC;
- its step function has another name or other arguments, or it has none because the work is spread over a main
  loop;
- it reads its measurements from drivers and writes its outputs to pins.

An adapter is a small set of added files: stand-in headers that declare what the firmware uses of the vendor
library, and a C file that defines the contract entry by calling the firmware's own functions. The firmware files
stay as they are.

## What the platform keeps around the model

| rule | how |
|---|---|
| the firmware is never changed | the draft may only add files in a folder of its own and name firmware `.c` files to leave out of the build; the SHA-256 of every firmware file is recorded before and compared after |
| no protection logic in the adapter | it is a rule of the request, and a scan lists every line of a drafted C file that compares something and names a contract input, the thresholds or the delays; the scan finds candidates and proves nothing either way |
| a person approves | a draft that builds is a draft; `adapter-approve` (or the button on page ②) makes the build the runs use and records the name of the person |
| judging stays deterministic | the DLL built with an adapter is judged like any other DUT; the model never sees a verdict and gives none |
| no draft is a DUT problem | when no answer builds, runs of the firmware stay INCONCLUSIVE for a DUT reason, never FAIL |
| consent | nothing is sent without `--send-sources` on the command line or the checkbox on page ② |
| what was approved is what runs | a firmware file or an adapter file that changes after the approval blocks the runs of that build. So does a new draft in the same work folder: the closed loop compiles the files of that folder, and the page starts no run of the build approved before until a person approved what the folder holds now (since 2026-11-17; before, such a build still ran, with the files of the new draft in the closed loop) |
| a draft is not run | drafting compiles and links the draft and reads the export table of the file; nothing loads the DLL before a person approved. The draft DLL has the record next to it, so a run someone starts on it by hand says that the adapter is not approved |

## Platform parts

Host firmware of a pack with a gauge IC leaves the channel protections to that IC and reads the result over SMBus
or I2C. An adapter that wrote its own stand-in for the IC would have to answer its status registers, and that is
protection logic, which an adapter must not hold; without it the firmware never sees a trip. So the platform offers
its own code for this (rule 11 of the request):

| part | what it is | files |
|---|---|---|
| `virtual_gauge` | the virtual gauge IC of the example `dut/examples/gauge_host_smbus`: register map, command codes and bit positions of the TI BQ41Z50, the six channel protections of the contract, two FET pins, an SMBus target with seven words, six blocks and the ManufacturerAccess commands for the manual FET control, the shutdown and the manual permanent failure | `sim/virtual_gauge.h`, `sim/virtual_gauge.c` |

A draft names a part in `platform_parts`. The platform then copies the files of the part into `<work>/platform/`
and compiles them with the drafted files; the copies and their SHA-256 are in the record
(`draft.platform_parts`), a changed copy blocks the approval, and a drafted file may not have the name of a file of
the part. With the part the adapter steps the gauge once per call with the thresholds, the delays and the count
and tripped arrays of the contract, lets the bus transfers of the firmware's own driver reach
`VGauge_ReadWord` / `VGauge_WriteWord` / `VGauge_ReadBlock`, and takes the FET permissions from the pins of the gauge.

What the gauge answers (since 2026-11-17; the table of commands is in the example's
[README](../dut/examples/gauge_host_smbus/README.md), the complete description in `sim/virtual_gauge.h`, which the
request shows to the model):

- the words Temperature 0x08, Voltage 0x09, Current 0x0A, AverageCurrent 0x0B, RelativeStateOfCharge 0x0D,
  RemainingCapacity 0x0F and FullChargeCapacity 0x10;
- the blocks SafetyStatus 0x51, PFStatus 0x53, OperationStatus 0x54, GaugingStatus 0x56, DAStatus1 0x71 (cell
  voltages, BAT and PACK voltage, currents, powers) and DAStatus2 0x72;
- on ManufacturerAccess 0x00 the manual FET control, the shutdown command 0x0010 with [SDM] and the gauge's own
  SHUTDOWN, and the manual permanent failure key.

The adapter sets what the gauge cannot know from the contract, through calls that are no bus transfers:

- `VGauge_SetSeriesCells`: the number of cells in series the firmware is written for (1 to 4; the gauge keeps it
  over a power-on). The adapter calls it before the first step and in the reset entry and names the number in
  `mapping.configuration`. This is a call and not a build constant, because the app drafts and builds an adapter
  without build flags.
- `VGauge_SetBusVoltage`: the voltage of a charger at the pack terminal. It is not part of the contract. An adapter
  for firmware that detects its charger by the PACK voltage states the voltage it hands over in `mapping.inputs`
  and lists it under `open_questions`.
- `VGauge_InjectPermanentFail`, `VGauge_OperationStatus` and `VGauge_IsShutDown` for a board that injects a
  permanent failure, wires a flag pin of the gauge or looks whether the gauge is off.

The other data flash values of the gauge (permanent failure thresholds, flag thresholds, charge termination, ship
times, cell count, capacity, security mode) are build constants of its header with the defaults of the manual, and
the draft and the approved build use those defaults. Since 2026-11-17 an approved adapter is built again with the
values of a gauge export:

```
py -3.12 -P -m bms_core adapter-gauge <work dir> <file.gg.csv> [--out <dir>]
```

`bms_core.adapter_ai.gauge_build` is handed what the reader of gauge exports makes of the file for the copy of the
header this adapter builds with (`bms_core.gauge_gg.build_file`: the constants, and one C file that defines those
the export has a row for and includes `virtual_gauge.c`). It writes that file to
`<work>/gauge_flash/<12 digits>/virtual_gauge_flash.c` and builds the approved sources with it in place of the copy
of `virtual_gauge.c`. The adapter module does not read exports itself. The data flash is configuration of the DUT, as the
thresholds and delays of the DUT configuration are, so nothing of the adapter changes: the drafted files and the
copies of the part are checked against the record as for an approval, the record of the work folder is not
written, and the approval stays. The build (`<work>/build_gauge_<12 digits>` unless `--out` names another folder)
gets a record of its own that names the same approval, its own DLL and sources and the data flash (`gauge_flash`),
the descriptor for closed-loop runs and `gauge_flash.json`. The note that every run of such a build carries names
the export and says that the build was made with it after the approval of the adapter. The command is refused for an adapter that is not
approved, whose files changed since the draft was built or that does not build with the virtual gauge, and for an
export with a row the gauge cannot take. A new draft in the same work folder removes these builds. In the app,
"Use these settings as the DUT configuration" on page ③ does the same for the approved adapter of page ②
([`gauge_settings.md`](gauge_settings.md), "The data flash of a build"). A single value can still be set by hand
with a define among the compiler flags of the adapter's builds, for example
`adapter-draft <folder> --send-sources --flags "/O2 /fp:precise /DVGAUGE_PF_ENABLE=1"`.

This closes the path from the settings to the run: the pack of page ①, the DUT configuration of page ③ (derived
from the requirement set or read from a gauge settings file, [`gauge_settings.md`](gauge_settings.md)), the
firmware of page ② and its adapter. The thresholds and delays of the run act inside the gauge.

For a command that the firmware needs and the gauge does not acknowledge, the adapter may answer a measurement
register from the contract inputs in the gauge's units and must list it in `assumptions`. It never answers a
status, safety or protection register.

## Notes of the requester

The rules leave some choices open, because the contract does not carry everything a board has: the voltage of a
charger at the pack terminal, the number of cells in series, the wiring of the board around the MCU, or the way a
command reaches firmware that has no input for it (a shutdown request, a fault reset). The person who asks for a
draft can decide these in notes (since 2026-11-17): the field "Notes for the draft (optional)" on page ②, or
`--notes "TEXT"` / `--notes-file <file>` on the command line.

- The notes go into every request of that draft as they are, near its end, and rule 13 of the request tells the
  model to follow them and to list each one it followed in `assumptions`, beginning with "requester note:".
- A note lifts no rule. Rule 13 names what a note cannot ask for: protection logic in the adapter, a changed
  firmware file, a status or protection register that the adapter answers. Such a note is not followed and is
  listed in `open_questions`. The checks of an answer (below) and the lines to read first are the same with and
  without notes.
- The record keeps the notes (`requester_notes`: the text, its size and its SHA-256), the page shows them with the
  draft, and the copy of the record next to the approved DLL carries them. Whoever approves reads what was asked.
- Notes are text of at most 8 kB (UTF-8). Notes with a control character, with a line that begins like the frame
  of a file in the request (`----- BEGIN`, `----- END`), or longer than that are refused before anything is sent;
  they are never cut short. Without notes the request is the one it was before.

## Checking an answer

An answer is checked before any of it is written to disk: its form (a JSON schema), relative paths that end in `.c`
or `.h` and are not names of firmware files, ASCII only, no `#pragma`, no call or system header that reaches
outside the program (files, processes, the network, the console, real time), no e-mail address and no absolute
path. An answer that is refused, or that does not build under the platform flags (`/W4 /WX /TC`, the contract
header forced in), goes back to the model with the reason, at most three times by default.

## Where the draft is made

| backend | what it is | needs |
|---|---|---|
| `cli` | the `claude` command line tool that is installed and logged in on this PC, run without a terminal | the tool and its login; no API key. The usage is that of the logged-in account |
| `api` | the Claude API through the `anthropic` package | `py -3.12 -m pip install --user anthropic` and an API key in `ANTHROPIC_API_KEY` |

The `cli` backend is meant for the owner of the PC on their own account. The documentation of the Claude Agent SDK,
as read on 2026-11-16, says that a product offered to others does not offer claude.ai login or its rate limits to
its users without prior approval and uses API keys instead; the `api` backend is the one for that case. The `cli`
backend gives the tool no tools, no saved session and none of the user's customisations, runs it in an empty
temporary folder and does not hand on an API key of the environment.

What reaches Anthropic is the request text: the rules, the two contract headers, the example adapter
`dut/adapters/v1_to_v2.c`, every `.c` and `.h` file of the firmware folder (at most 200 files and 800 kB; a
larger folder is refused as a whole, never cut short) and the notes of the requester when there are any. The `cli`
backend also sends what that tool adds to every
request of its own: the working folder (the empty temporary one), the platform and the account it is logged in
with.

## Use

On page ② of the app: attach the team firmware, then in the tab "Host MCU adapter" (it comes first for a copy that
will not build as it is: a vendor header, or no entry of the contract) choose where the draft is
made, write notes if the firmware needs a choice the rules leave open, tick the consent, press "Draft an adapter",
read the mapping, the stand-ins, the lines to read first and the drafted files, write your name and press "Approve
and build with the adapter". The run page then names the adapter.

From the command line:

```
py -3.12 -P -m bms_core adapter-draft <firmware folder> --send-sources [--backend cli|api] [--work <dir>]
                                      [--notes "TEXT" | --notes-file <file>]
py -3.12 -P -m bms_core adapter-approve <work dir> --by "<name>"
py -3.12 -P -m bms_core suite <scenarios> --reqset <set.yaml> --dut-params dut/dut_params_v2.json --dll <work dir>/build/bms_dut_v2.dll
py -3.12 -P -m bms_core run-b <scenario> --reqset <set.yaml> --dut-desc <work dir>/build/descriptor.json --adapter batch
```

`adapter-draft` ends with 0 when a draft built, 3 when none did and 2 when it could not start (no consent, no
backend, a folder that cannot be sent). `run`, `suite`, `long-run`, `run-b` and `suite-b` print a note for a DUT
that runs behind a drafted adapter.

Compiler flags and sources saved as UTF-8. Firmware saved as UTF-8 needs `/utf-8` on a Windows with another code
page (949 for Korean): the compiler otherwise reports C4819 for every file with a character outside ASCII, a
comment in Korean for example, and the platform flags turn that into an error.

- Since 2026-11-17 the flags are chosen from the files (`bms_core.dut_build.utf8_source_flags`): when every `.c`
  and `.h` file of the folder is UTF-8 and at least one holds a character outside ASCII, every build of the
  adapter uses `/O2 /fp:precise /utf-8`. `adapter-draft` prints that line, and page ② shows the flags under the
  descriptor of the copy; the same holds there for a copy that builds without an adapter. A folder of ASCII files
  keeps the builder's defaults, and so does a folder with a file in another encoding (a file saved in code page
  949 is not UTF-8, and `/utf-8` would be an error for it).
- `--flags "..."` on the command line sets the flags by hand, in place of the builder's default optimisation flags
  and of this choice. The platform flags `/W4 /WX /TC` always apply.
- The record keeps the flags, the approval builds with them, and the descriptor for closed-loop runs names them
  (`flags`): the pre-flight of the closed loop builds the sources on the host with these flags
  (`bms_core.tier_b.descriptor_flags`). Before 2026-11-17 that pre-flight built with the default flags and refused
  firmware that Tier A ran. The job and the harness do not get the flags: the build of the harness inside Simulink
  has its own compiler settings, and whether it takes a given UTF-8 file shows in the run.

## The work folder

```
<work>/adapter/               the drafted files of the last attempt
<work>/attempt_01.json ...    every answer of the model with what the check and the build said
<work>/plain_build/           the build of the firmware alone
<work>/draft_build/           the build of the last attempt (a draft: not for judging)
<work>/build/                 the approved build: the DLL, its build record, a copy of the adapter record and
                              descriptor.json for closed-loop runs
<work>/gauge_flash/<12>/      a data flash file of the virtual gauge, written by adapter-gauge from a gauge export
<work>/build_gauge_<12>/      the approved adapter built with that file: what build/ holds, with a record that
                              names the data flash, and gauge_flash.json
<work>/adapter_record.json    backend, model, hashes of the firmware and the drafted files, the notes of the
                              requester, the mapping, the lines to read first, the attempts and the approval
```

The record next to a DLL counts only when it names the SHA-256 of that DLL.

## What was checked on 2026-11-16

With the `cli` backend and real calls of the model, on the two fixtures of `tests/fixtures/team_fw` that do not
build on their own:

| fixture | what it lacks | draft | then |
|---|---|---|---|
| `broken_noentry` | the step function is named `TeamBms_ProtectionStep` | built on the first answer (41 s): one C file that defines the entry and passes every argument on | Tier A suite of 174 scenarios: 167 PASS, 7 INCONCLUSIVE, 0 FAIL, the counts of the reference firmware |
| `broken_hal` | includes `stm32f4xx_hal.h`, calls `HAL_GetTick()` | built on the first answer (62 s): a stand-in header, a tick counter and the reset entry | closed-loop run `SCN-CL-OCC-STEP-01`: PASS; the harness compiled the adapter files and called the reset entry |

The tests (`tests/python/test_adapter_ai.py`, `tests/python/test_app_adapter.py`) call no model: they use canned
answers and test the two backends up to the process and the client they would call.

With the platform part `virtual_gauge` (second half of 2026-11-16):

- `tests/python/test_adapter_platform_parts.py`, no model: a host application written by the test (it reads
  SafetyStatus over a vendor I2C call, compares no measured value itself and switches both FETs off through the
  gauge while it reports a temperature fault) with a prepared adapter that names the part. The firmware alone does
  not build; with the adapter and the part it builds, and the Tier A suite of 174 scenarios judges it without a
  FAIL. (The gauge opens one FET only for a temperature fault; switching both off is the host's part, which is why
  the test application has that policy.)
- A real host firmware project, with a real call of the model through the `cli` backend: 17 application files of
  an STM32G0 application that reads a TI gauge over I2C and talks CAN (kept outside this repository; sources saved
  as UTF-8, so `--flags "/O2 /fp:precise /utf-8"`). Without the part (first half of the day) the draft built on the
  second answer, with a gauge stand-in of its own whose safety status always read 0. With the part the draft built
  on the first answer (540 s): the firmware's own gauge driver stays in the build, every transfer at the gauge's
  address reaches the virtual gauge with SMBus PEC framing, and the adapter answers no command itself. The draft is
  not approved and has not been run. Its open questions say what a run would show: this firmware keeps both FETs
  off until a command arrives over CAN or a charger voltage appears, and the contract has no input for either; and
  it reads several registers through block access that the virtual gauge does not offer yet.

## Limits

- The two fixtures are one-file firmware. A project with several drivers, a main loop instead of a step function
  and state spread over modules has been drafted for and built once (above), not approved and not run.
- The virtual gauge acknowledges seven words, six blocks and three commands of ManufacturerAccess (the list
  above; until 2026-11-17 it was three words, three blocks and the manual FET control). Firmware that depends on
  other registers gets failed transfers for them; widening the gauge is platform work, not adapter work.
- The gauge is a model with stated simplifications (`sim/virtual_gauge.h`): cells 3 and 4 are the mean of the
  highest and the lowest cell, the charging algorithm, ChargingStatus and BatteryStatus are not modelled, the
  permanent failures are SUV, SOV and the manual one, and the gauge shuts itself down by command only. No draft
  of a model has been built or run against the widened gauge yet.
- The request offers the optional entries of the contract (rule 12: commands from outside, telemetry, report) since
  the evening of 2026-11-16, and a prepared answer that defines the command entry builds and exports it
  (`tests/python/test_adapter_platform_parts.py`). No answer of a model has used it in an approved run yet: whether
  firmware that waits for a command from outside then lets current flow is not shown.
- The notes of the requester (rule 13) are tested with prepared answers: that they reach every request and the
  record, and that notes which cannot be sent stop the draft. How a model follows a note, and whether it lists a
  note it must not follow, shows only in its answer; the reviewer reads `assumptions` and `open_questions` for it.
- The `api` backend has not been run against the real API: this PC has neither the package nor a key.
- The answers of a model differ from call to call. A draft is therefore fixed as files, hashed, and bound to the
  approval; drafting again gives another adapter that needs its own approval.
- An adapter can build and pass a suite and still map something wrongly (a swapped channel, a wrong period). The
  platform shows the mapping and the lines to read first; whether the mapping is right is the reviewer's decision.
- The HTML report does not name the adapter yet. The run page, the command line output and the record next to the
  DLL do.
- The contract does not pass the control period. The request tells the model the period of the requirement set
  (`--period-ms`, 100 ms by default); firmware that keeps time gets it from the adapter as a constant.
