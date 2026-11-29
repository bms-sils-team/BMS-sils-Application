# The standalone build: BMS SILS without MATLAB and MSVC

## 한국어 요약

MATLAB, Simulink, MSVC, Python이 없는 Windows PC에서 `bms_sils.exe` 하나로 앱을 쓰게 하는 묶음입니다. 폐루프는
Python 엔진(`bms_core/pyengine`)이 돌리고, 펌웨어는 함께 넣은 clang(llvm-mingw)이 빌드하며, 코드 커버리지는 LLVM으로
잽니다. MATLAB 엔진과 MSVC는 그대로 기본값이고, 이 묶음은 그 둘이 없는 PC를 위한 선택지입니다. Python 엔진은 기록된
MATLAB 실행과 비교했습니다(아래 "Compared with MATLAB"). 묶음은 `tools\standalone\build_standalone.ps1`로 만들고
`tools\standalone\smoke_standalone.py`로 점검합니다.

2026-11-23에 더한 것:

- **어댑터 초안도 MSVC 없이**: ② 화면의 "Host MCU adapter" 탭이 함께 넣은 clang으로 빌드합니다. 모델은 그 PC에
  로그인된 `claude` 명령줄 도구(월정액 계정)나 Claude API(API 키, 토큰만큼 과금)로 부릅니다. 게이지 IC 문서의 PDF는
  고른 쪽을 그대로 보내 모델이 직접 읽습니다([`ai_adapter.md`](ai_adapter.md)).
  - 명령줄 경로는 묶음 안에서 실제 초안으로 확인했습니다(PDF 2쪽을 읽고 초안을 만들어 clang으로 빌드).
  - API 키 경로는 실제 Claude API로 보낸 확인이 없습니다(이 PC에 API 키가 없음). 이 PC 안의 대역 서버로만
    점검했습니다.
- **clang과 MSVC의 차이를 쟀습니다**: 작은 C 구문 217개를 두 컴파일러로 빌드해 비교했습니다. 처음 설정에서는 88개에서
  결과가 갈렸고, 그중 43개는 MSVC가 받는 코드를 clang이 거부한 것이었습니다. 지금은 clang이 MSVC도 거부하는 것만
  오류로 처리합니다. 남은 차이는 clang만 거부하는 2개(MSVC 전용 문법)와 MSVC만 거부하는 36개이고, 아래 "What the clang
  build refuses and what the MSVC build refuses"에 목록이 있습니다.
- **전달 준비(고지 파일, zip, 해시)**: 묶음에 `NOTICE.md`(누구의 것이 어떤 조건으로 들어 있는지)와 패키지별 라이선스
  목록(`licenses\THIRD_PARTY.md`)이 들어갑니다. `build_standalone.ps1 -Zip`은 전달용 zip과 SHA-256 파일을 만들고,
  점검 스크립트는 `--zip`으로 그 zip을 풀어 받는 사람 입장에서 점검합니다.
  - 플랫폼 자체에는 라이선스 파일이 없습니다. 그래서 고지 파일은 "팀 안에서 쓰는 용도"라고만 적습니다. 팀 밖으로
    보내려면 팀의 결정이 먼저 필요합니다.
  - 셀 모델 파일은 CC BY 4.0 공개 데이터에서 만든 결과라서, 보고서나 발표에 쓸 때 출처 표시가 필요합니다. 고지
    파일에 네 데이터의 인용 문구가 있습니다.
  - 라이선스 파일 수집을 고쳤습니다. 전에는 이름이 같은 파일이 서로 덮어써져 115개 중 28개가 빠졌습니다.
  - 사람이 할 일이 남아 있습니다: 다른 PC에서 한 번 실행해 보기, 누구에게 줄지 정하기. 이 정리는 법률 검토가
    아닙니다.

2026-11-28에 더한 것:

- **직렬 수가 다른 팩도 MATLAB과 대조했습니다**: 직렬 1·2·4개에 병렬 4개인 팩(1S4P, 2S4P, 4S4P)에서 생성 폐루프
  시나리오 11개씩(33건)과 열 모델을 켠 실행 1건씩(3건)을 MATLAB R2026a로 기록해 Python 엔진과 비교했습니다. 결과는
  아래 "Compared with MATLAB" 표에 있습니다. 직렬 3개는 폐루프 기준선에 이미 있습니다. 직렬 5개 이상인 팩과 병렬이
  4개·2개가 아닌 팩은 아직 대조하지 않았습니다.

## What it is

One folder, `dist\bms_sils`, with `bms_sils.exe`:

- the app (`app/streamlit_app.py`) and the platform (`bms_core`), with Python and the packages of
  `tools/standalone/requirements-standalone.txt` (PyInstaller, `tools/standalone/bms_sils.spec`);
- the closed loop of the Python engine (`bms_core/pyengine`: the cells of each parallel group solved together in steps of
  at most 2 ms, the heat model, the sensor faults and the firmware DLL tick by tick), which writes the files of the MATLAB
  engine; they are judged by the same oracle;
- the clang of llvm-mingw (`toolchain\llvm-mingw-<release>`, the x86_64 parts), which builds the firmware DLLs
  (`bms_core/dut_build_clang.py`) under the build contract of the MSVC build, and measures code coverage with LLVM;
- since 2026-11-23 what the draft of a host MCU adapter needs without MSVC ([`ai_adapter.md`](ai_adapter.md)): its
  builds are made with that clang, the bundle holds the `anthropic` package for the Claude API backend (the user
  gives the API key in `ANTHROPIC_API_KEY` before starting `bms_sils.exe`, and the key is billed by the token; the
  command line backend needs the `claude` tool on the PC, logged in, and uses that account), and pypdf, which cuts
  the chosen pages out of a PDF that the model then reads itself, through either backend;
- the files the platform reads at run time (requirement sets, scenarios, DUT examples, cell parameters, contracts).

The launcher (`bms_core/standalone.py`) sets `BMS_SILS_ENGINE=python` and `BMS_SILS_TOOLCHAIN=clang` (a value set in
the environment is kept): page ⑤ starts with the Python engine, page ② builds with clang. It serves the app on
127.0.0.1 only. Runs, builds and reports go into the bundle folder (`runs\`, `build\`, `reports\`).

## Build it (on a PC of the team)

Needs python.org Python 3.12 (`py -3.12`), the internet for the packages, and the llvm-mingw release of
`tools/standalone/toolchain.json` in `<parent of the repository>\_toolchains\`.

    powershell -ExecutionPolicy Bypass -File tools\standalone\build_standalone.ps1
    py -3.12 -P tools\standalone\smoke_standalone.py

The build makes its own virtual environment (`<parent of the repository>\_venvs\standalone`); the user's Python is not
changed. The bundle of 2026-11-23 is 697 MB (the toolchain about 360 MB of it; 683 MB before the packages of the
adapter draft).

The smoke check copies the bundle to another folder, as onto another PC, and runs the copy as on a PC without MATLAB,
MSVC or Python (PATH reduced to System32, MATLAB and MSVC pointed to files that do not exist, the user's profile replaced
by an empty folder that must stay empty, no API key in the environment). Its steps and the result of 2026-11-23
(16 of 16; 17 of 17 with `--zip`, which adds the hash of the zip):

| step | result |
|---|---|
| the notices of the bundle, read before any step writes into it | `NOTICE.md` names every data source of the cell model files, the source derived from foxBMS and the terms of the data; `licenses\` holds a licence file for every package of its index |
| a child process the bundle does not run | ends with 2, no app started |
| healthcheck | the Python engine and clang found |
| the five example DLLs built with the bundled clang | every record verified |
| Tier A: the 174 scenarios generated from REQSET-M50T-3S4P-V0, clang build of the v2 example | 167 PASS, 7 INCONCLUSIVE; the verdict of every scenario equals the one of the MSVC build of the working tree |
| closed loop of SCN-COV-CL-301 with the Python engine | engine ok, LLVM coverage ok; its verdict and signals.csv equal those of the same run made from the working tree |
| report of that run | names the engine |
| the app | answers on 127.0.0.1 only; headless Edge shows its seven pages |
| `adapter-draft --backend api` without an API key | ends with 2 and says that no credentials were found: the `anthropic` package is in the bundle, and nothing is written |
| `adapter-draft --backend api --toolchain clang` with pages 2-3 of a PDF, for firmware that includes a vendor header | a draft built: the firmware alone fails to build and the draft builds, both with the bundled clang; the request holds the two pages as a PDF in front of the text, byte for byte the file kept in the work folder |
| `adapter-draft --backend cli --toolchain clang` with the same pages, with a stand-in for the `claude` tool on the PATH | a draft built: the bundle starts the tool with its stream-json input, the tool gets the two pages as a document block of one user message, byte for byte the file kept in the work folder |
| the same with an answer for which the tool counted 902 input tokens for the two pages | no draft: the answer is not taken, because the pages did not reach the model |
| Tier A with the DLL of the draft of the API step | runs, and the run says that nobody approved the adapter |
| the user's profile | still empty |

The adapter drafts of the smoke check ask no model. For the API backend the script runs a stand-in for the Claude API
on 127.0.0.1 and points the bundle to it with `ANTHROPIC_BASE_URL`; for the command line backend it builds a stand-in
for the `claude` tool with the clang of the bundle and puts it on the PATH. Each stand-in answers with a prepared
draft and keeps what it got. This checks that the bundle makes both requests and reads both answers, that pypdf cuts
the pages, and that clang builds the draft. It does not check what the Claude API or the tool says to such a
request. The smoke check approves nothing: the approval of an adapter is a person's step.

With the real tool, by hand (2026-11-23, a copy of the bundle, the `claude` tool 2.1.330 logged in on this PC):
`bms_sils.exe -m bms_core adapter-draft <firmware> --send-sources --backend cli --toolchain clang --doc <PDF>#2-3`
for the firmware of the smoke check and a made-up register map of three pages. The draft built with the bundled clang
after 55 s, and its answer quotes what is printed on pages 2 and 3. No request has gone to the Claude API with a key.

## Use it (on any Windows PC, x64)

1. Copy `dist\bms_sils` to the PC (a folder the user can write to, for example under Documents).
2. Start `bms_sils.exe`. The browser opens the app (http://127.0.0.1:8501, or the next free port); the console window
   keeps the app running, and closing it stops the app.
3. Once: page ② "Build the example DLLs with the bundled clang (llvm-mingw)" builds the built-in examples for Tier A.
4. Then as in the full installation: pack, firmware, requirements, scenarios, run (Tier A and the closed loop of the
   Python engine), results, report.

## Compared with MATLAB

The tolerances were fixed before the first comparison (plan of 2026-11-22). `tools/regression/compare_engines.py`
runs recorded MATLAB runs again with the Python engine:

| what | recorded MATLAB runs | result |
|---|---|---|
| the closed-loop baseline (tests/fixtures/closed_loop_baseline) | 24 | every run within 1 mV and 1e-6 A on every tick; DUT outputs, verdicts, checks and plant envelope equal (largest voltage difference 1e-7 V) |
| heat model "network", sensors, air profile, telemetry, commands, report, live runs (demonstration folder) | 9 | within the tolerances; cell temperatures within 5e-6 K (tolerance 0.1 K); 7 telemetry values one step of the firmware's resolution apart, at listed ticks whose inputs differ |
| code coverage of two recorded runs | 2 | MC/DC 1 of 43 conditions in both tools |
| heat model "lumped" (layout options, forced cooling, eight paths between the groups), two sensor cells, air profile; recorded for this comparison on 2026-11-23 (tests/fixtures/pyengine_refs/heat_lumped_500s) | 1 | within the tolerances; DUT outputs equal on every tick (OT trip at 365.2 s in both); cell temperatures within 5e-6 K; verdict (INCONCLUSIVE, ONSET_AMBIGUOUS) and checks equal |
| a pack that starts with its FETs off (the spread job of the baseline, startup_s 5; recorded on 2026-11-23, tests/fixtures/pyengine_refs/fets_off_spread_12s) | 1 | within the tolerances (largest voltage difference 1.3e-8 V); no current in the first tick in both; verdict PASS and checks equal, CHK-STARTUP-CONNECT included |
| packs of 1, 2 and 4 cells in series with 4 in parallel: the 11 generated closed-loop scenarios of each shape on stage S5 (`generate-b --ns <N> --np 4` before 2026-11-30), recorded for this comparison in the night of 2026-11-28 (tests/fixtures/pyengine_refs/shapes_4p) | 33 | every run within the tolerances (largest voltage difference 1.0e-7 V, currents equal); DUT outputs equal on every tick; verdicts (8 PASS and 3 INCONCLUSIVE on each shape), checks and plant envelope equal |
| the heat model "lumped" on the same three shapes: hot air until the over-temperature trip, two sensor cells; recorded in the same night (tests/fixtures/pyengine_refs/shapes_4p_heat) | 3 | within the tolerances; cell temperatures and the temperature the firmware gets within 1.1e-6 K (tolerance 0.1 K), largest voltage difference 6.3e-8 V; DUT outputs equal on every tick (OT trip at 81.4 s, 102.2 s and 102.5 s in both engines); verdict (INCONCLUSIVE: the pack does not cool down within the run, CHK-RECOVERY-COND CONDITION_NEVER_MET) and checks equal |

The heat of a cell in the Python engine is i²R0 + v1²/R1 + v2²/R2; with i²R0 alone the cell temperatures of a recorded
run were 1.7 K off.

Which packs these comparisons hold for: 3 cells in series with 4 in parallel (the baseline, and one job of it with 4 in
series and 2 in parallel), and 1, 2 and 4 in series with 4 in parallel (the two rows above). No pack with more than 4
cells in series, and no pack with another number in parallel than 4 or 2, was compared with MATLAB, while page ① of the
app takes 1 to 16 in series and 1 to 8 in parallel.

## What differs from the full installation

- Noise faults draw their numbers with numpy, not with MATLAB's `randn`: the same seed gives other numbers, and the
  result names the source (`kernel.noise`).
- clang instead of MSVC: the Tier A logs of the generated M50T scenarios and of 10^5 ticks of boundary inputs equal
  those of the MSVC DLLs bit for bit for the four v2 examples and for the fourteen recorded adapter drafts; every
  team-firmware fixture gets the status and reason code of the MSVC build. What each compiler refuses is not the
  same: the next section.
- Code coverage is LLVM source-based coverage (line, region, branch, MC/DC, function), counted otherwise than Simulink
  Coverage (statement, decision, condition, MC/DC); the two are never merged (`coverage.tool`, report section 5c).
- Not in the bundle: the MATLAB engine (page ⑤ still offers MATLAB, which needs MATLAB R2026a on the PC), scipy, and
  PyMuPDF, the package that reads a PDF into text on the PC. A PDF for an adapter draft goes as its pages instead,
  through either backend, and the model reads them itself.

## What the clang build refuses and what the MSVC build refuses

Both builds refuse a source that the compiler warns about: MSVC with `/W4 /WX`, every warning of level 4 an error;
clang with a list of warnings that are errors (`WARNING_ERRORS` of `bms_core/dut_build_clang.py`). The rule of the
list, since builder 1.2.0 of 2026-11-23: **what the MSVC build accepts, the clang build accepts too.** Firmware that
runs in the full installation then also builds in the bundle, and an adapter, which may not change a firmware file,
is not stopped by a warning in one.

It was measured, not assumed: 217 small C constructs, each compiled by MSVC 19.44 and by clang 23.1.5
(`tests/fixtures/compiler_parity/cases.json`, written by `tools/regression/compiler_parity.py`;
`tests/python/test_dut_build_clang.py` compiles every one again with both compilers). The constructs are a sample,
chosen from common firmware habits and the warnings of level 4: a construct that is not among them is not covered.

| | builder 1.1.0 (`-Wall -Wextra -Werror`) | builder 1.2.0 (the list) |
|---|---|---|
| both accept | 85 | 126 |
| both refuse | 44 | 53 |
| only clang refuses | 43 | 2 |
| only MSVC refuses | 45 | 36 |

Only clang refuses (2), both of them text that only MSVC knows, no warning of clang:

- a warning that a `#pragma warning(disable: ...)` of MSVC hides from MSVC (clang does not know the pragma and
  reports the warning);
- `__forceinline` after `static` (a macro of the mingw-w64 headers that does not combine with `static`).

Only MSVC refuses (36). clang has no warning for these that would not also refuse code MSVC takes, so they build in
the bundle and are refused by the MSVC build of the full installation:

| what MSVC reports | constructs |
|---|---|
| C4244, a conversion that may lose data without a cast | 14: a wider integer into a narrower one (`uint8_t b = a_uint32;`, on a return, in a call), a float into an integer, an integer into a float |
| C4245, C4146 | 2: a negative constant into an unsigned type; a minus in front of an unsigned value |
| C4101, C4189 | 2: a local variable that is never used; one that is initialised and never read |
| C4702, unreachable code | 5: a statement after a `return`, after a loop that never ends, after a `switch` or an `if` whose branches all return |
| C4201, C4200 | 2: a struct without a name inside a union; a flexible array member |
| C4131 | 1: an old-style (K&R) definition of a function other than the entry (the entry is checked in both builds) |
| C4068 | 2: a pragma MSVC does not know, a diagnostic pragma of GCC among them |
| syntax MSVC does not take in C | 8: `__attribute__`, a case range, `__asm__`, a parameter without a name, an empty struct, a label at the end of a block, `_Static_assert` |

Tried for the list and left out, because each also refuses code that MSVC accepts: `-Wimplicit-int-conversion` (a
word put together from two bytes with a shift, the complement of a `uint8_t`), `-Wfloat-conversion` (a float as a
condition), `-Wimplicit-int-float-conversion` (`raw * 0.001f` with an unsigned `raw`), `-Wunreachable-code` (a block
under `if (0)`), `-Wunused-variable` (a static variable of a file that is never used).

A warning that is no error of the build is printed in `build.log` and ends no build: one that clang gives by default
(a `switch` that leaves out a value of an enum, for example), and the members of a group on the list that MSVC does
not report (`WARNING_ONLY` of the builder; `&&` inside `||` without parentheses, for example). The other warnings of
`-Wall` and `-Wextra` are not asked for any more. What a build refuses decides which firmware gets a DLL; what the
DLLs then do was compared apart from it (the Tier A logs and boundary inputs above), and the firmware that has been
built with both compilers so far behaves alike with both.

## Passing the bundle on

    powershell -ExecutionPolicy Bypass -File tools\standalone\build_standalone.ps1 -Zip
    py -3.12 -P tools\standalone\smoke_standalone.py --zip dist\bms_sils-<version>-<date>.zip

`-Zip` writes one file to pass on, `dist\bms_sils-<version>-<date>.zip` with the folder `bms_sils` in it, and next to
it `<zip>.sha256` with its SHA-256 (the zip of 2026-11-23: 228 MB for the bundle of 697 MB). With `--zip` the smoke
check compares the hash with that file, unpacks the zip and checks the bundle as a receiver gets it. The receiver
compares the hash too (`Get-FileHash -Algorithm SHA256 <zip>` in PowerShell), unpacks the zip into a folder they can
write to and starts `bms_sils\bms_sils.exe`.

What a person still does:

- Start the bundle once on another PC. The smoke check runs a copy on the PC that built it, with MATLAB, MSVC and
  Python hidden from it; it has not been started on a second PC.
- Decide who may get it. The repository holds no licence file for the platform itself, and `NOTICE.md` of the bundle
  says so: the bundle is for use inside the team. Before it goes to anyone else, the terms of the platform and the
  notices below need a decision of the team and, outside the university, a legal review.
- A signature of `bms_sils.exe` is optional. Without one, Windows may warn at the first start (SmartScreen); a
  signing certificate costs money and takes days to get.

## Licences and notices

`NOTICE.md` in the bundle (its source: `tools/standalone/NOTICE.md`) says whose work is inside and under which terms
each part came:

- the platform itself (no licence file in the repository: for use inside the team);
- Python, and the DLLs that come with the python.org build of it (the C runtime of Microsoft, OpenSSL, libffi,
  SQLite);
- the Python packages: `licenses\THIRD_PARTY.md` lists every package of the build environment with its version, the
  licence its metadata names and its licence files in `licenses\`;
- PyInstaller's bootloader, which starts the bundle (GPL-2.0-or-later with an exception that allows bundles under
  other terms);
- llvm-mingw (LLVM: Apache-2.0 WITH LLVM-exception; the mingw-w64 runtime and headers: ZPL 2.1 and public-domain
  parts);
- `soc_counting.c` of the AFE example, which is derived from foxBMS 2 (Fraunhofer, BSD-3-Clause);
- the cell model files, which are results derived from four public data sets under CC BY 4.0, with the citation each
  needs in a report or a presentation.

`tools/standalone/collect_licenses.py` fills `licenses\` (130 files of 61 packages on 2026-11-23). Since that day:

- a licence file keeps its path in its name. Before, the name was the package and the file name only, and 28 of 115
  files overwrote another (numpy alone carries ten `LICENSE.md` of the libraries it bundles);
- files such as `<NAME>_LICENSE`, as pandas names the licences of what it bundles, are collected too (15 more);
- a package whose wheel holds no licence file gets the text its metadata names when that is the Apache License 2.0
  and other packages carry the same terms (streamlit 1.66.1), and the build stops for any other package without a
  licence text;
- the smoke check reads the notices of the bundle first (step 11): `NOTICE.md` must name every data source (DOI) that
  a cell model file of the bundle names, and every package of the index needs its licence file.

PyMuPDF (AGPL-3.0 or a commercial licence), which the full installation can use to read a PDF into text, is left
out of the bundle on purpose. For OpenSSL, libffi and SQLite the bundle carries no licence file of its own: the
notice names them and points to the Python documentation. All of this is a reading of the licence files and of the
package metadata, not a legal review.
