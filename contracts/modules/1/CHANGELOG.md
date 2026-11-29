# Changelog: bms-sils/modules/1

## 한국어 요약

모듈 지도의 변경 기록입니다. 2026-11-11(S1)에 설계 부록 A를 `contracts/modules.yaml`로 옮겼고, S1 상태에 맞춘 네 곳만
고쳤습니다(저장소가 GitHub 조직으로 옮겨진 것 포함). 2026-11-14에 새 파일 `bms_core/long_run.py`(호스트 실행기의 장시간
실행 모드)를 RUN 모듈의 파일로 등록했습니다. 2026-11-16에 새 파일 `bms_core/adapter_ai.py`(언어 모델이 초안을 쓰고 사람이
승인하는 호스트 MCU 어댑터)를 DUT 모듈의 파일로, `bms_core/gauge_gg.py`(게이지 IC의 데이터 플래시 내보내기를 DUT 설정으로
바꾸는 코드)를 DCFG 모듈의 파일로, `bms_core/pack_thermal.py`(팩 열 모델의 배치와 숫자 계산)를 PHOST 모듈의 파일로
등록했습니다. 2026-11-18에 새 파일 `bms_core/adapter_docs.py`(어댑터 초안 요청에 첨부하는 문서를 텍스트로 읽는 코드)를
DUT 모듈의 파일로 등록했습니다. 같은 날 리포트를 만들 때 DUT의 어댑터 기록을 조회하는 앱 이름 `_report_dut_note`를
DUT 이름으로 등록했습니다. 2026-11-19에 S3d에서 만들기로 했던 `bms_core/pack_host.py`를 배치 파일 판독기로 먼저 만들어
PHOST 모듈의 파일로 옮겼습니다(예정 파일 → 파일). 2026-11-22에 Python 폐루프 엔진 `bms_core/pyengine/**`, 비교 도구
`tools/regression/compare_engines.py`, 기준 자료 추출 도구 `tools/standalone/**`를 RUN 모듈의 파일로 등록했습니다.
같은 날 번들 clang으로 펌웨어를 빌드하는 `bms_core/dut_build_clang.py`를 DUT 모듈의 파일로 등록했습니다. 또 같은 날
MATLAB 없이 도는 실행 파일 묶음의 런처 `bms_core/standalone.py`와 그 진입·라이선스·점검 스크립트(`tools/standalone/*.py`)를
CLI 모듈의 파일로 등록했습니다. 2026-11-23에 MSVC 빌드와 clang 빌드가 각각 무엇을 거부하는지 재는 도구
`tools/regression/compiler_parity.py`를 DUT 모듈의 파일로 등록했습니다. 2026-11-24에 어댑터 초안을 요청하기 전에
모델 없이 알 수 있는 것을 뽑는 코드 `bms_core/adapter_intake.py`(펌웨어가 부르는 라이브러리 함수를 이름으로 분류하는
스캔, ② 화면 양식의 답을 요청 메모의 줄로 바꾸는 함수)를 DUT 모듈의 파일로 등록했습니다. 같은 날 새 파일
`bms_core/recovery.py`(실행 폴더의 복귀 조언과 바디 다이오드 사용, 복귀 전압을 바꿔 다시 돌리는 시험의 입력)를 RUN
모듈의 파일로 등록했습니다. 같은 날 결함 스위치를 켠 뒤 로그에 무엇이 바뀌었는지를 읽는
`bms_core/report/reaction.py`(⑤·⑥ 화면의 "펌웨어가 한 일" 칸의 계산, 순수 함수)를 RPT 모듈의 파일로 등록했습니다.
같은 날 앱 ④ 화면의 결함 주입 양식을 없애면서, 그 양식의 이름 일곱 개(FLT 담당)와 `_closed_loop_spec`의 나눔 항목을 지도에서
뺐습니다(추가가 아니라 없어진 코드의 이름을 빼는 변경입니다).
2026-11-27에 펌웨어가 제조사 라이브러리에서 쓰는 함수·타입·상수·구조체 멤버를 함께 넣은 clang의 진단으로 읽고, 호스트
빌드에서 뺄 파일을 규칙으로 정하는 `bms_core/adapter_surface.py`를 DUT 모듈의 파일로 등록했습니다. 같은 날 플랫폼 표
(`dut/adapter_tables`)와 팀 행 표로 제조사 라이브러리의 대역 헤더와 대역 함수를 모델 없이 쓰는 `bms_core/adapter_rules.py`를
DUT 모듈의 파일로 등록했습니다. 같은 날 펌웨어의 main 파일을 시작부와 무한 루프 한 바퀴로 나눈 사본을 만드는
`bms_core/adapter_split.py`와, ② 화면의 보드 논리를 읽어 계약 진입 함수를 쓰는 `bms_core/adapter_board.py`를 DUT 모듈의
파일로 등록했습니다.
2026-11-29에 가상 병렬 그룹을 측정된 모듈 기록과 비교하는 도구 `tools/module_check/*.py`(셀마다 표가 다른 병렬 그룹 계산,
비교 지표, 명령줄, 플랫폼 팩의 셀별 편차 계산) 네 파일을 RUN 모듈의 파일로 등록했습니다.
허용 목록, 계층, 기존 파일의 담당은 바뀌지 않았습니다.

## 1, addition of 2026-11-29 (additive)

- New RUN tools `tools/module_check/group_model.py`, `metrics.py`, `run_check.py` and `platform_deviation.py`
  (`files`, and the `today` list of RUN): the plant of the Python engine as one group of N different cells in
  parallel, held equal to `bms_core.pyengine.pack.Pack` where `Pack` can express the same group; the metrics of a
  simulated group against a measured module record; the command line of the check that
  `docs/module_blind_check.md` describes; and the deviations with which the platform's pack stands for the cells of
  a module. They import the public names `CellTables`, `load_cell`, `DT_MAX_S` and `Pack` of `bms_core.pyengine`
  (RUN, the same module), numpy and each other. Nothing in `bms_core` or `app` imports them.
- The MATLAB side of the same work (`engine/+bms_engine/+data/piombo2024*.m`,
  `engine/+bms_engine/+ident/identify_piombo_cell.m`, `run_piombo_cells.m`, `engine/tests/test_ident_piombo_cells.m`,
  `engine/tests/test_data_piombo_module.m`) is covered by the entries of CELL (`+ident/**`, `+data/**`,
  `test_ident_*.m`, `test_data_*.m`); the map did not change for it.
- No allowance, layer, owner of an existing file or debt changes.

## 1, addition of 2026-11-27 (additive)

- New file `bms_core/adapter_surface.py` with the owner DUT (`files`, and the `today` list of DUT): what a firmware
  copy needs from its vendor library, read from the diagnostics of the bundled clang with stand-in headers that are
  filled round by round (`library_needs`), and the files a host build leaves out by rule: the file of `main` or
  `hal_entry`, and the start-up, interrupt, clock and system-call files of a CubeMX project (`left_out`). It imports
  only `bms_core.dut_build_clang` (DUT), inside a function. Nothing is built and nothing is sent.
- New file `bms_core/adapter_rules.py` with the owner DUT (`files`, and the `today` list of DUT): the stand-in
  headers and stand-in functions of a vendor library for a host adapter, written from the platform tables in
  `dut/adapter_tables` (covered by `dut/**`) and the team's rows of the PC, without a model, and the backend "rules"
  of `draft_adapter` with the probes of its drafts. It imports DUT names only (`adapter_ai`, `adapter_surface`,
  `adapter_split`, `adapter_board`, `dut_build`, `dut_build_clang`), inside functions. Nothing is sent. Its probes run
  in a child process (`python -m bms_core.adapter_rules probe`), which `bms_core/standalone.py` (CLI) names among its
  child modules; CLI calls DUT already.
- New files `bms_core/adapter_split.py` and `bms_core/adapter_board.py` with the owner DUT (`files`, and the `today`
  list of DUT): the copy of a firmware's main file split into its start-up and one pass of its endless loop (from
  the syntax tree of the bundled clang), and the board logic of page 2 with the entry of the contract it writes.
  Neither imports anything from `bms_core`. Nothing is built and nothing is sent.
- No allowance, layer, owner of an existing file or debt changes.

## 1, change of 2026-11-24: the names of the removed fault form leave the map

- `app/streamlit_app.py` no longer has the form of page 4 that added sensor faults to the closed-loop runs it queued
  (the tab "Fault injection", removed on 2026-11-24 at the lead's request). The names of that form were the FLT names
  of the app, and they leave `names` together with their code: `FAULT_SIGNALS`, `FAULT_TYPES`, `FAULT_VALUE`,
  `FAULT_LIMIT`, `_fault_problems`, `_fault_text`, `_effective_faults`. The boundary test fails on a listed name
  without code (rule R-A2), so the entry cannot stay.
- The `split` entry `app/streamlit_app.py:_closed_loop_spec` (owner RUN, part FLT: the fault merge) is removed. The
  function no longer merges faults, so no part of it belongs to another module. Its owner stays RUN.
- `today` of FLT no longer names the app.
- Not changed: every allowance (the one of the UI for `FAULT_TYPES` and `problems` of FLT included), every layer, the
  owner of every file, and all twenty debts. DEBT-07 stays, because the app still holds RUN, PHOST, INIT, DCFG and DUT
  names; its text still names FLT and the fault rules, and is left for the lead to change (a debt changes only on the
  lead's decision).
- This entry is not an addition. The scenario contract, the fault field of a scenario and the faults of a job are not
  touched: a scenario carries its sensor faults in its file as before.

## 1, addition of 2026-11-24 (additive)

- New file `bms_core/adapter_intake.py` with the owner DUT (`files`, and the `today` list of DUT): what is known about
  a firmware before a host MCU adapter is drafted, found without a language model. `library_scan` lists the functions
  a firmware calls inside its function bodies and does not define, sorted by their names into the operations of an
  adapter; `form_notes` writes the answers of the form of page 2 as lines of the notes of an adapter request. It
  imports nothing from bms_core.
- `app/streamlit_app.py` (UI by default, DEBT-07) calls it from the team firmware part of page 2.
- No allowance, layer, owner of an existing file or debt changes.

## 1, addition of 2026-11-24 (additive): recovery advice

- New file `bms_core/recovery.py` with the owner RUN (`files`, and the `today` list of RUN): it works the recovery
  advice and the body diode use of a judged closed-loop run folder out, writes them as recovery_advice.json
  (`contracts/recovery_advice/1/`), gives the sentences every reader shows, and makes the inputs of a second run with
  another recovery level (a copy of a requirement set with one level changed, the DUT configuration with that level
  in its slot). It imports ORC (`bms_core.oracle.recovery_advice`, `body_diode`, `checks`, `physical`), REQ and, for
  a run that was ended on request, SCN and `bms_core.tier_b`, all of which RUN may.
- New file `bms_core/oracle/recovery_advice.py` under the glob `bms_core/oracle/**` (ORC): it imports only names of
  its own package. The allow-list of ORC is unchanged.
- `bms_core/tier_b.py:run_tier_b` (RUN) calls it after a run was judged, `bms_core/cli.py:cmd_run_b` (RUN) prints its
  lines, `app/streamlit_app.py` (UI) shows it on page ⑥ and calls RUN for the trial; `bms_core/report/render.py` (RPT)
  reads the file and imports nothing for it.
- No allowance, layer, owner of an existing file or debt changes.

## 1, addition of 2026-11-24 (additive)

- New file `bms_core/report/reaction.py` with the owner RPT. It is a file of `bms_core/report/**`, which `files` and
  the `today` list of RPT already give to RPT, so it gets no line of its own (a file has exactly one owner, and a
  second line for it would be a second one); the comment at that line names it. It holds what the logs of a run
  show after a fault switch went on, for the panel "What the firmware
  did about it" of pages 5 and 6 (`switch_windows`, `reaction`, `asked_for`). It is pure: it reads a view of
  `bms_core/report/circuit.py` (RPT) and a list of faults and commands, imports only that module and numpy, reads
  no file and produces no verdict.
- No allowance, layer or owner of an existing file changes.

## 1, addition of 2026-11-23 (additive)

- New file `tools/regression/compiler_parity.py` with the owner DUT (`files`, and the `today` list of DUT): it
  compiles the small C constructs of `tests/fixtures/compiler_parity/cases.json` with MSVC and with clang, compares
  the verdicts with the fixture and, with `--write`, writes the measurement into it. It imports only
  `bms_core.dut_build` and `bms_core.dut_build_clang`, both DUT, by their public names.
- `bms_core/adapter_docs.py` (DUT, unchanged owner) also cuts the chosen pages out of a PDF that is sent as its pages;
  the `today` line of DUT says so. It still imports nothing from bms_core.
- `bms_core/adapter_ai.py` (DUT) calls `bms_core.dut_build_clang` for an adapter that is built with clang: an import
  inside the module DUT.
- No allowance, layer, owner of an existing file or debt changes.

## 1, third addition of 2026-11-22 (additive)

- New file `bms_core/standalone.py` with the default owner CLI (`files`, and the `today` list of CLI): the launcher of
  the standalone bundle (PyInstaller, `tools/standalone/bms_sils.spec`). It starts the app with Streamlit and runs the
  child processes that bms_core starts with `sys.executable` (`-m bms_core.harness_a.worker`, `bms_core.long_run`,
  `bms_core.pyengine`, `bms_core.dut_build_clang`, `bms_core`) through their public `main(argv)`; `bms_core.harness_a.worker`
  and `bms_core.long_run` gained that public `main`, with the behaviour of their `__main__` blocks, so that no private
  name is imported across modules.
- New files `tools/standalone/bms_sils_entry.py`, `collect_licenses.py` and `smoke_standalone.py` with the owner CLI.
- No allowance, layer, owner of an existing file or debt changes.

## 1, second addition of 2026-11-22 (additive)

- New file `bms_core/dut_build_clang.py` with the default owner DUT (`files`, and the `today` list of DUT): firmware
  DLLs built with the bundled clang of llvm-mingw under the contract of `bms_core/dut_build.py` (record C13, statuses,
  reason codes, checks). It imports only `bms_core.dut_build`, private names included, which R-A5 allows inside one
  module; `bms_core/dut_build.py` itself still imports nothing from bms_core.
- `tools/standalone/toolchain.json` (under `tools/standalone/**`, RUN): the llvm-mingw release the builder expects.
- No allowance, layer, owner of an existing file or debt changes.

## 1, addition of 2026-11-22 (additive)

- New package `bms_core/pyengine/**` with the default owner RUN (`files`, and the `today` list of RUN): the Python
  closed-loop engine, run only when a caller names it (`adapter="python"`). It imports DUT
  (`bms_core.harness_a.dll_runner.DutDll`, `bms_core.dut_build`) and LOOP (`bms_core.adapters.live`), both in the
  `allowed` list of RUN, and nothing private.
- New RUN tool `tools/regression/compare_engines.py` (`files`, `today`): the Python engine against the recorded MATLAB
  runs, by tolerance; it imports `bms_core.pyengine` and the public names of `tools/regression/compare_closed_loop.py`.
- `tools/standalone/**` (`today` of RUN): `matlab/export_refs.m`, which exports the tick grid and the noise sequences of
  jobs from MATLAB for the comparisons (it calls no `bms_engine` function).
- No allowance, layer, owner of an existing file or debt changes.

## 1, addition of 2026-11-19 (additive)

- `bms_core/pack_host.py`, planned for step S3d, exists now with its first part: the reader of a layout file
  (contract C28, `read_layout`, `layout_problems`). It moves from `planned_files` to `files` with the owner PHOST it
  had there, and the `today` list of PHOST names it. It imports nothing from `bms_core` but the contract file it reads
  (`contracts/layout/1/layout.schema.json`) and jsonschema; `bms_core/pack_thermal.py` (PHOST) imports it, inside one
  module.
- The new functions of the app that read and draw a layout file (`_layout_file_section`, `_layout_file_picture`)
  keep the file's default owner UI; the app is a mixed file with PHOST names, as for the heat model section of
  page 1.
- No allowance, layer, owner of an existing file or debt changes.

## 1, addition of 2026-11-18 (additive)

- New file `bms_core/adapter_docs.py` with the default owner DUT (`files`, and the `today` list of DUT): it reads
  the documents a person attaches to the request for an adapter draft (a text file, or the chosen pages of a PDF)
  as the text that is sent. It is pure and imports nothing from `bms_core`; `bms_core/adapter_ai.py` (DUT) imports
  it, inside one module.
- The command `cmd_adapter_draft` in `bms_core/cli.py` (CLI) and the UI names `_adapter_documents` and
  `_adapter_section` of the app call it: both may call DUT, as they call `bms_core/adapter_ai.py`.
- The app name `_gauge_draft_settings` is a DCFG name of the mixed file (`names`, and the `today` list of DCFG), as
  `_gauge_settings` is: it turns the settings that an approved adapter draft lists into a DUT configuration with
  `bms_core/gauge_gg.py` (`drafted_settings`, a DCFG function that imports nothing from `bms_core`). The record of the
  adapter is read by a UI name, which hands the entries over.
- The app name `_report_dut_note` is a DUT name of the mixed file (`names`): for the report it looks up the adapter
  record of a DUT with `bms_core/adapter_ai.py` (`report_note`). `bms_core/report/render.py` (RPT) takes the look-up
  as a function argument (`build_report(dut_notes=...)`) and imports nothing of DUT; the command `cmd_report` in
  `bms_core/cli.py` (CLI) passes `report_note` itself, which CLI may import.
- No allowance, layer, owner of an existing file or debt changes.

## 1, addition of 2026-11-16 (additive)

- New file `bms_core/adapter_ai.py` with the default owner DUT (`files`, and the `today` list of DUT): the host
  adapter that a language model drafts and a person approves, for firmware that does not build on the PC as it is.
  It imports only DUT names (`bms_core/dut_build.py`) and CON (`__version__`), both in the `allowed` list of DUT;
  `bms_core/dut_build.py` itself still imports nothing from `bms_core`.
- The commands `cmd_adapter_draft` and `cmd_adapter_approve` in `bms_core/cli.py` keep the file's default owner
  CLI: they call DUT, which CLI may.
- New file `bms_core/gauge_gg.py` with the default owner DCFG (`files`, and the `today` list of DCFG): it reads the
  data flash export of a gauge IC and maps its main protection settings onto the DUT configuration. It is pure and
  imports nothing from `bms_core`. The command `cmd_gauge_config` in `bms_core/cli.py` (CLI) calls it and
  `bms_core/dut_config.py`; the app names `GAUGE_EXAMPLE` and `_gauge_settings` are DCFG names of the mixed file.
- No allowance, layer, owner of an existing file or debt changes.


## 1, addition of 2026-11-16, pack heat model (additive)

- New file `bms_core/pack_thermal.py` with the default owner PHOST (`files`, and the `today` list of PHOST): the
  layout of the cells, the heat numbers of the job section `pack.thermal`, the checks of its options and the
  picture of the layout. It is pure and imports nothing from `bms_core`.
- `scenario_to_job` in `bms_core/tier_b.py` (a LOOP name) calls it; PHOST is in the `allowed` list of LOOP. The app
  (a mixed file with PHOST names) may use it as well.
- The MATLAB side is today's pack code in the platform (`build_pack_library.m`, the pack parts of
  `build_harness.m` and `run_job.m`) plus the new `engine/+bms_engine/build_intergroup_heat.m`; the line ranges of
  the module map were not renumbered.
- No allowance, layer, owner of an existing file or debt changes.

## 1, addition of 2026-11-14 (additive)

- New file `bms_core/long_run.py` with the default owner RUN (`files`, and the `today` list of RUN): the long-run
  mode of the host runner. It imports CELL names (the plant-file readers in `bms_core/generator_b.py`), DUT
  (`bms_core/dut_build.py`, `bms_core/harness_a`, `open_dut`) and CON (`__version__`), all in the `allowed` list
  of RUN.
- `bms_core/report/long_run.py` (the overview plot of a long run) is covered by the entry `bms_core/report/**`
  (RPT), and the tick stepper by `bms_core/harness_a/**` (DUT). The command `cmd_long_run` in `bms_core/cli.py`
  keeps the file's default owner CLI: it calls RUN and RPT, which CLI may.
- No allowance, layer, owner of an existing file or debt changes.

## 1 (2026-11-11, step S1)

- `contracts/modules.yaml` is Appendix A of the design (revised 2026-11-10, approved 2026-11-11), with every path,
  name and line reference checked again against `b6c25e8`.
- Four changes for the S1 state: `tools/regression/compare_closed_loop.py` moved from `planned_files` to `files`
  (S1 creates it); `bms_core/contracts/**` stays planned for the first code that reads a contract (S1 adds no product
  code); the module CON names `contracts/**` under `today`; `repos` names the organization `bms-sils-team`, which
  owned the platform repository when `origin` was checked on 2026-11-11 (ARCH-01 option A), and the pack
  repository planned there.
