# Host MCU adapter drafted by a language model

Firmware written for a microcontroller often does not build on a PC as it is. A host MCU adapter closes that gap
without touching the firmware. This page describes the adapter that a language model drafts and a person approves
(decision of the team lead of 2026-11-16). Code: [`bms_core/adapter_ai.py`](../bms_core/adapter_ai.py), commands
`python -m bms_core adapter-draft` and `adapter-approve`, and the section "Host MCU adapter" on page ② of the app.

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
- **무엇이 전송되는가**: 요청문(규칙, 계약 헤더 2개, 손으로 쓴 예제 어댑터, 펌웨어 폴더의 모든 `.c`·`.h` 파일)이
  Anthropic으로 갑니다. `cli` 경로에서는 그 도구가 모든 요청에 덧붙이는 정보(작업 폴더, 운영체제, 로그인 계정)도 함께
  갑니다. 작업 폴더는 빈 임시 폴더로 지정합니다.
- **쓰는 법**: 앱 ② 페이지에서 팀 펌웨어를 첨부한 뒤 아래쪽 "Host MCU adapter" 구역에서 동의 → 초안 → 매핑과 파일
  검토 → 이름을 적고 승인. 명령줄은 `adapter-draft <폴더> --send-sources` 다음 `adapter-approve <작업 폴더> --by <이름>`.
- **2026-11-16에 확인한 것**(실제 모델 호출, `cli` 경로): 저장소의 두 시험용 펌웨어에서 첫 시도에 빌드되는 초안이
  나왔습니다. 계약 함수가 없는 펌웨어는 어댑터를 붙여 Tier A 스위트 174건에서 167 PASS / 7 INCONCLUSIVE / 0 FAIL(기준
  펌웨어와 같은 수), 제조사 헤더를 포함한 펌웨어는 어댑터를 붙여 폐루프 1건(`SCN-CL-OCC-STEP-01`) PASS였습니다.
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
| what was approved is what runs | a firmware file or an adapter file that changes after the approval blocks the runs of that build |
| a draft is not run | drafting compiles and links the draft and reads the export table of the file; nothing loads the DLL before a person approved. The draft DLL has the record next to it, so a run someone starts on it by hand says that the adapter is not approved |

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
`dut/adapters/v1_to_v2.c`, and every `.c` and `.h` file of the firmware folder (at most 200 files and 800 kB; a
larger folder is refused as a whole, never cut short). The `cli` backend also sends what that tool adds to every
request of its own: the working folder (the empty temporary one), the platform and the account it is logged in
with.

## Use

On page ② of the app: attach the team firmware, then in the section "Host MCU adapter" choose where the draft is
made, tick the consent, press "Draft an adapter", read the mapping, the stand-ins, the lines to read first and the
drafted files, write your name and press "Approve and build with the adapter". The run page then names the adapter.

From the command line:

```
py -3.12 -P -m bms_core adapter-draft <firmware folder> --send-sources [--backend cli|api] [--work <dir>]
py -3.12 -P -m bms_core adapter-approve <work dir> --by "<name>"
py -3.12 -P -m bms_core suite <scenarios> --reqset <set.yaml> --dut-params dut/dut_params_v2.json --dll <work dir>/build/bms_dut_v2.dll
py -3.12 -P -m bms_core run-b <scenario> --reqset <set.yaml> --dut-desc <work dir>/build/descriptor.json --adapter batch
```

`adapter-draft` ends with 0 when a draft built, 3 when none did and 2 when it could not start (no consent, no
backend, a folder that cannot be sent). `--flags "/O2 /fp:precise /utf-8"` gives every build of the adapter these
compiler flags in place of the builder's default optimisation flags; firmware saved as UTF-8 needs `/utf-8` on a
Windows with another code page, where the compiler otherwise reports C4819 for every file with a non-ASCII comment
and the platform flags turn that into an error. The platform flags `/W4 /WX /TC` always apply. `run`, `suite`, `long-run`, `run-b` and `suite-b` print a note for a DUT
that runs behind a drafted adapter.

## The work folder

```
<work>/adapter/               the drafted files of the last attempt
<work>/attempt_01.json ...    every answer of the model with what the check and the build said
<work>/plain_build/           the build of the firmware alone
<work>/draft_build/           the build of the last attempt (a draft: not for judging)
<work>/build/                 the approved build: the DLL, its build record, a copy of the adapter record and
                              descriptor.json for closed-loop runs
<work>/adapter_record.json    backend, model, hashes of the firmware and the drafted files, the mapping, the lines
                              to read first, the attempts and the approval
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

## Limits

- The two fixtures are one-file firmware. A project with several drivers, a main loop instead of a step function
  or state spread over modules has not been tried yet.
- The `api` backend has not been run against the real API: this PC has neither the package nor a key.
- The answers of a model differ from call to call. A draft is therefore fixed as files, hashed, and bound to the
  approval; drafting again gives another adapter that needs its own approval.
- An adapter can build and pass a suite and still map something wrongly (a swapped channel, a wrong period). The
  platform shows the mapping and the lines to read first; whether the mapping is right is the reviewer's decision.
- The HTML report does not name the adapter yet. The run page, the command line output and the record next to the
  DLL do.
- The contract does not pass the control period. The request tells the model the period of the requirement set
  (`--period-ms`, 100 ms by default); firmware that keeps time gets it from the adapter as a constant.
