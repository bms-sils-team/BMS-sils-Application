# BMS SILS platform: functional modules (architecture, 2026-11-10)

Status: approved by the team lead on 2026-11-11 (all recommendations; ARCH-14..ARCH-20 are decided later, before the
work they gate; section 11). The design was revised after an independent review (Appendix D). Step S1 added it to the
repository as this file, together with the machine-readable module map `contracts/modules.yaml` (Appendix A) and the
short form of the rules for Claude in the root `CLAUDE.md` (section 9). Apart from the status lines, repository paths
or descriptions in place of temporary working folders and of a user folder, notes on `PYTHONPATH` for commands run
with `-P`, pointers to `contracts/modules.yaml` and `CLAUDE.md`, the decision record of section 11 and its closing
paragraph "S1 as built" (what S1 changed against this text, and the facts of 2026-11-11), the content is the approved
design.

Scope: this platform repository (private GitHub repository `hyunsue010381-rgb/BMS-sils-Application`) and the new pack
repository. Reference commit: `b6c25e8` (main and origin/main as checked on 2026-11-10 at 23:55). It is `f43646a` plus
two commits made directly on main the same evening: `f83560d` (the UI initial-SOC warning, 23:04) and `b6c25e8` (the
safety core with the page-3 filter of derived profiles, 23:33), pushed to GitHub without a pull request at 23:41. Line
numbers name `b6c25e8`; the closed-loop baseline of section 8 was recorded at `f43646a`. This design applies selected
verification practices. It issues no certification or capability-level claims.

## 한국어 요약

**상태.** 2026-11-11 팀장이 이 설계를 권장안 전부(ARCH-01~ARCH-13)와 함께 승인했습니다. ARCH-14~ARCH-20은 그 결정이 필요한 작업(열 모델, 결함 확장 등) 전에 정합니다. 이 파일은 S1에서 저장소에 넣은 설계 문서입니다. 임시 작업 폴더와 사용자 폴더를 가리키던 경로를 저장소 경로나 설명으로 바꾸고, `-P`로 실행하는 Python 명령에 PYTHONPATH 설명을, `contracts/modules.yaml`과 `CLAUDE.md`를 가리키는 문장을, 11절에 결정 기록과 'S1 as built' 문단(S1이 이 글과 달리 한 것과 2026-11-11의 사실)을 더한 것 말고는 승인된 설계와 같습니다. 모듈 지도의 기계 판독용 원본은 `contracts/modules.yaml`입니다(부록 A는 승인 당시의 사본이고, 둘이 다르면 `contracts/modules.yaml`을 따릅니다). Claude 작업 규칙의 짧은 판은 저장소 루트의 `CLAUDE.md`에 있습니다.

**한 줄 요약.** 플랫폼을 "폐루프 커널 + 포트 + 팩 플러그인" 구조의 23개 기능 모듈로 나눕니다. 팀원은 가상 배터리 팩 플러그인(별도 비공개 저장소)만 만들고 고칩니다. DUT는 AFE처럼 팩 출력(직렬 그룹 전압 Ns개, 팩 전류)에서 센싱 포트가 만든 네 값(최대·최소 그룹 전압, 전류, 온도 하나)만 봅니다. 그래서 팩 안에 열 모델, 셀 간격, 하우징 배치를 넣어도 DUT 루프, FET 제어, 피드백 배선은 플랫폼 코드로 남고 바뀌지 않습니다. 기존 계약(요구사항 스키마 1.1, ScenarioSpec, job.json, plant 파일, signals.csv·plant.csv, run_record·CheckResult, DUT 인터페이스 v2, D-20 설정)은 그대로 쓰고, 새 계약은 꼭 필요한 7개만 더합니다(열 파라미터 형식은 열 모델이 생길 때 1개 추가).

**어떻게 정했나.** 두 설계안 중 설계 B(포트·플러그인)가 두 심사에서 모두 이겼습니다(8.55·8.32점 대 7.27·7.77점). 여기에 설계 A의 장점(초기 상태는 지금의 pack 키 하나로만 표현, 모듈 지도 + DEBT 목록 경계 테스트를 시연 전에 테스트로만 도입, 플랫폼 쪽 팩 담당 모듈 PHOST, 하네스 구조 비교 게이트 G-STRUCT, 팩 코드 분리를 "그대로 옮기기 → 서브시스템으로 감싸기" 2단계로, 팩 경로를 job.json에 적고 MATLAB에서 which()로 확인, gh 없이 PR 하는 절차, 기준선 고정)을 접목했고, 심사가 찾은 사실 오류를 코드로 다시 확인해 고쳤습니다(부록 B).

**모듈 목록 (팀장 목록 순서, 한 줄씩)**

| 팀장 목록 | 모듈 | 하는 일 | 담당 |
|---|---|---|---|
| 가상 배터리 팩 로직 | M04 PACK 팩 플러그인 | LG INR21700-M50T 고정 셀로 Ns×Np 팩을 Simscape로 구현. 나중에 셀 간격·하우징·열 모델·플랜트 결함 | 팀원 (팩 저장소) |
| | M05 LAYOUT 배치 편집기 | 드래그앤드롭으로 하우징·셀 배치를 그려 배치 파일을 만듦. 플랫폼은 머리말만 검사 | 팀원 (팩 저장소) |
| | M06 PHOST 팩 호스트 | 플랫폼 쪽 팩 담당(순수 Python + MATLAB 키트 단계): 설정 한계(Ns 1-16, Np 1-8)·기본값·편차 추출·옵션/배치 검사·플러그인 목록·팩 식별자. 가져오기 도구와 키트 구동 스크립트는 M21 RUN의 도구 | 팀장 |
| | M03 CELL 셀 모델·식별 | 공개 데이터로 식별한 M50T 셀 파라미터(plant 파일)와 그 판독기, 유효범위 지도. 플랫폼에 그대로 둠 | 팀장 |
| 초기 팩 상태 | M07 INIT 초기 상태 | 직렬 라인별(또는 셀별) SOC, 히스테리시스, 온도의 단일 형식·검사(G15 해결), 플랜트 쪽 시작값(그룹 전압) 예측 | 팀장 |
| 충/방전 시나리오 | M08 SCN 시나리오·자극 | 시나리오 레코드와 증거 키(sha256), 충·방전 요청 전류 프로파일, 정지 시간, 합성 모드, DUT 온도 덮어쓰기 | 팀장 |
| | M09 GEN 시나리오 생성 | 요구사항에서 시나리오 계열 생성(Tier A 8계열, 폐루프 CL, 나중에 MISSION·REG) | 팀장 |
| 피드백 루프 | M11 LOOP 폐루프 커널 | 하네스 조립·캐시, job 생성, run_job 실행, signals.csv·plant.csv·result.json 기록(판정 게이트가 쓰는 셀 사실 cell_*은 커널이 씀, 플러그인은 plant 블록만), MATLAB 어댑터 | 팀장 |
| | M12 SENSE 센싱(AFE) 포트 | 그룹 전압 → 최대/최소, 전류, 온도 하나로 줄이고 틱마다 샘플링 | 팀장 |
| | M13 ACT 액추에이터(FET) 포트 | DUT의 충·방전 허가로 전류 지령을 1틱 지연 게이팅 | 팀장 |
| | M14 DUT DUT 포트·펌웨어 빌드 | 인터페이스 v2, 팀 펌웨어 빌드·검증, Tier A 실행, Tier B C Caller | 팀장 |
| | M15 DCFG DUT 설정 | 요구사항 세트에서 DUT 임계값·지연 도출(판정은 이것을 읽지 않음) | 팀장 |
| 결과 출력 | M19 EVD 증거·결과 기록 | run_record, suite_result, traceability, kill matrix, 비교 도구, 기준선 픽스처, 종료 코드 규칙 | 팀장 |
| | M20 RPT 보고서 | HTML 보고서 | 팀장 |
| fault injection | M10 FLT 결함 주입 | 결함 어휘·검사·Tier A 적용·MATLAB 주입기. 지금은 센서 결함 5종, 나중에 액추에이터·플랜트 결함 | 팀장 |
| 기능안전 규칙 | M18 SAF 기능안전 규칙 | 안전 개념, 정적 규칙(BIND, SR-01~SR-15), D-20 설정, 롤업, 용어(VOCAB) | 팀장 |
| | M16 ORC 오라클 | 요구사항과 로그만으로 순수 판정. import 금지 규칙 그대로 | 팀장 |
| | M17 JDG 판정 조합 | 적용성, 앞부분 잘라 판정, 유효범위 게이트, 설계 결과 조정, 위험 한계 | 팀장 |
| 그 밖에 필요한 것 | M01 CON 계약 | 모듈 사이 데이터 형식 문서·스키마·검사기·테스트 벡터·모듈 지도 | 팀장 |
| | M02 REQ 요구사항 | 요구사항 세트 로드·검증·승인. V0·POC 바이트 고정 | 팀장 |
| | M21 RUN 실행기 | Tier A/B 실행, 작업 큐, 실행 준비 prepare_run(팩·초기 상태·DUT 설정·D-20 설정·생성 선택·차단 사유를 CLI와 UI가 같은 함수로), 도구(폐루프 비교, 팩 가져오기, 키트 구동) | 팀장 |
| | M22 CLI, M23 UI | 얇은 명령·화면 계층. UI는 조합하지 않고 RUN을 부름 | 팀장 |

대부분의 모듈은 오늘의 파일에 이름·담당·경계를 붙이는 것이고, 새로 만드는 코드는 팩 플러그인 패키지, PHOST, INIT 정규화기, 계약 문서·검사기, 경계 테스트입니다. 함수·상수는 모두 담당 모듈이 하나뿐이고(부록 A), 여러 모듈에 걸친 파일 8개는 DEBT로 적었습니다.

**저장소 상태(2026-11-10 23:55 확인).** 계획했던 두 커밋은 이미 main에 있고 GitHub에도 올라갔습니다: f83560d(UI 초기 SOC 경고, 23:04)와 b6c25e8(safety core, 23:33), 23:41에 PR 없이 main으로 push. 이 문서의 줄 번호는 b6c25e8 기준입니다.

**시연(11/25) 전에 바뀌는 것.** 시연 경로의 제품 코드는 S0(위 두 커밋)에서 한 번 바뀌었고, 남은 S0 게이트(G-CL 등)가 통과해야 시연 기준이 됩니다. 그 뒤 11/25까지는 승인된 시연 수정 말고는 바뀌지 않습니다. 문서상 기능 동결일은 11/14입니다(docs/capability_status.md 330행).
- S0 (11/11): 남은 일은 게이트뿐: b6c25e8에서 11/10 기준선 24개 폐루프 실행을 새 작업 트리에서 다시 돌려 바이트 동일 확인, G-A·G-RJ, G-PY 기준 수치 기록(main 트리는 커밋 메시지대로 1264 통과 / 2 건너뜀, 새 작업 트리 수치는 이때 기록).
- S1 (11/11~13): 문서·테스트만. 계약 문서, modules.yaml과 경계 테스트(DEBT 20개, 오늘 코드에서 통과 확인한 시제품 검사 있음), 시나리오 481개를 ScenarioSpec.sha256으로 고정, 11/10 폐루프 기준선(CSV와 job.json은 그대로, result.json·run_record.json의 PC 경로는 자리표시자로 바꿈)을 tests/fixtures에 고정, compare_closed_loop.py, Tier A 기준 수치 테스트, 플랫폼 CLAUDE.md(다른 작업 트리는 Tier B를 --adapter batch로만 실행 등).
- S2 (11/12~14): GitHub 조직·팩 저장소 생성, 팀원 PC 점검(약 30분은 팀장의 브라우저 작업).
- S2b (선택, 브랜치+태그): 팩 벤치(팩 플러그인만 시험 모델에 넣어 전류를 흘리고 셀 모델과 비교)와 템플릿 플러그인. 팀원이 시연 전에도 팩 코드를 만들고 확인할 수 있게 합니다. main에는 넣지 않습니다.
- 11/15~11/25: 시연 수정만. 팩 분리(S3)와 팀원 첫 플러그인(S4)은 브랜치와 팩 저장소에서만 하고, 시연 뒤(S5)에 병합합니다. 시연 증거는 지금 코드로 기록합니다. 시연용 공유 MATLAB 세션이 켜져 있는 동안 다른 작업 트리에서는 폐루프를 돌리지 않습니다(돌리면 공유 세션이 그 트리의 코드를 쓰게 됩니다).

**팀장 결정 (2026-11-11; 자세한 내용은 11절; 결정 번호는 프로젝트의 D-01~D-20과 겹치지 않게 ARCH-01~ARCH-20으로 바꿨습니다).** 팀장이 권장안을 모두 승인했습니다.
- 지금 정한 것(11/14 전): ARCH-01 GitHub 구조는 A안(무료 조직 + 팀원은 플랫폼 Read, 팩 Write), ARCH-02 일정(S0 뒤 시연 경로 무변경, 팩 벤치·팩 분리는 브랜치에서 선택적으로), ARCH-03 11/10 기준선 고정(경로 자리표시자 포함), ARCH-04 S0는 게이트가 통과하면 인정하고 D-20 설정 연결은 시연 뒤(그때 DUT 파라미터의 출처는 실행마다 하나), ARCH-05 멈춰 둔 구현 워크플로(plantmod)를 이 문서 계획으로 바꿔 재개, ARCH-06 GitHub CLI 설치(설치하면 PR 생성·병합도 Claude가 함), ARCH-07 C:\Work\BMS_SILS 폴더의 빈 git 저장소와 남은 작업 트리 정리(팀장 확인 뒤).
- 한 번에 승인한 기본값: ARCH-08 식별은 플랫폼에 유지, ARCH-09 팩 릴리스는 복사본 + 잠금 파일 + 검사 보고서(라이선스 확인 포함)로 가져오기, ARCH-10 기본 팩은 참조 플러그인 유지(잠금 파일로 고정), ARCH-11 로컬 override 실행은 개발용(증거 아님), ARCH-12 증거 키 유지, ARCH-13 오라클 import 허용 목록 그대로.
- 나중에 정할 것(열 모델·결함 확장 전): ARCH-14 허용 오차 규칙, ARCH-15 열 모델일 때 온도의 의미, ARCH-16 온도 결과 요구사항(새 세트 버전), ARCH-17 팀원 첫 릴리스 범위, ARCH-18 결함 주입 크레딧, ARCH-19 UI ⑤페이지 팩 덮어쓰기, ARCH-20 AFE 측정 지점.

**검토 반영.** 비평가가 찾은 22개 항목을 b6c25e8 코드로 하나씩 확인했습니다. 17개는 제안대로 고쳤고, 4개는 문제는 맞지만 고치는 방법을 바꿨으며(F3 저장소 상태가 검토 뒤 다시 바뀜, F8 UI 허용 목록, F9 팩 벤치는 브랜치+태그로, F13 세션 잠금 위치), 1개(F20 PC 경로)는 일부만 맞아 새 픽스처에만 적용합니다. 거절한 항목은 없습니다. 중요한 두 가지: 시연용 공유 MATLAB 세션은 다른 작업 트리의 실행이 바꿔 버릴 수 있으므로 지금부터 다른 트리는 --adapter batch로만 돌리고, 판정 게이트가 읽는 셀 사실(cell_*)은 커널만 씁니다. 항목별 결정과 바뀐 곳은 부록 D(검토 기록)에 있습니다. 팀장은 2026-11-11 이 검토 결과도 설계와 함께 승인했습니다.

**S1에서 달라진 것(2026-11-11, 11절 끝의 'S1 as built').** 플랫폼 저장소는 이제 GitHub 조직 `bms-sils-team`에 있고, 팀장 노트북에 GitHub CLI가 설치되어 있습니다. 표 3.2대로 C03(`contracts/plant_file/1/`)과 C04(`contracts/scenario/1/`)도 S1에서 적었습니다. 기준선 픽스처는 2.54 MB이고, 루트 `.gitignore`의 `runs/` 때문에 실행 폴더가 커밋에서 빠지지 않도록 픽스처 자체의 `.gitignore`를 두었습니다. `CLAUDE.md`는 규칙 9.1-11보다 엄격하게 force push와 push된 이력 수정을 하지 않습니다. 규칙 9.2-5(연구 폴더를 읽지 않음)와 D-18 8-5(공유 전에 Claude가 가림)가 다른 점은 팀장 결정 D-18을 따르기로 했습니다: 연구 폴더는 읽지 않되, 팀장이 공유 전에 명시적으로 요청한 가림 작업만 예외입니다. 한 job의 여러 결함(키 구성이 다른 경우)과 루트 `.gitignore`의 `data/`는 S3·S3d에서 다룹니다.

## 1 Goals and constraints

### 1.1 What the team lead asked for (2026-11-10)

Design the platform as functional modules from the start, and build it in that shape. The list and where each item
lives in this design:

| team lead's item | modules |
|---|---|
| virtual battery pack logic: cell fixed to LG Chem INR21700-M50T; user settings Ns and Np, spacing between cells, later a thermal model and more; a drag-and-drop housing and cell-layout editor (teammate) | M04 PACK (pack plugin, teammate), M05 LAYOUT (editor, teammate), M06 PHOST (the platform side of the pack), M03 CELL (the fixed, identified M50T cell) |
| initial pack state: SOC per series line, initial temperature and similar | M07 INIT |
| charge and discharge scenarios | M08 SCN (scenario record and stimulus), M09 GEN (scenario generation) |
| feedback loop: pack outputs -> sensing -> C-code DUT -> FET control -> back into the pack | M11 LOOP (kernel) with the ports M12 SENSE (AFE), M14 DUT, M13 ACT (FET); M10 FLT sits on the sensing path |
| result output | M19 EVD (records, suites, traceability), M20 RPT (report); UI pages 6 and 7 |
| fault injection | M10 FLT |
| functional-safety rules | M18 SAF, judged through M17 JDG and M16 ORC |
| whatever else the platform needs | M01 CON, M02 REQ, M14 DUT (firmware build), M15 DCFG, M21 RUN (Tier A/B runners), M22 CLI, M23 UI, M03 CELL (identification) |

### 1.2 Constraints

- C1. The teammate may change only the virtual battery pack. The pack lives in a separate private repository. The
  teammate reads the platform only to run the closed loop locally.
- C2. The team lead and the teammate are new to GitHub. Claude does every git step, under written rules (section 9).
- C3. The DUT loop, the FET control and the feedback keep working whatever the teammate adds inside the pack. The DUT
  sees only what the pack outputs, the way a BMS sees an AFE.
- C4. The demo is on 2026-11-25:
  - `REQSET-M50T-3S4P-V0` stays byte-identical (SHA-256 `0b3d835f...`, pinned by
    `tests/python/test_safety_guardrails.py`);
  - recorded evidence re-judges identically
    (`tests/python/test_applicability.py::test_3s4p_closed_loop_suite_rejudges_exactly_as_recorded` and the K1/K2
    fixture tests compare every field of every check, reason text included);
  - the closed loop behaves identically. The reference is the baseline of 24 fresh closed-loop runs recorded on
    2026-11-10 at `f43646a` (section 8, G-CL).
- C5. The project plan freezes features on 11/14 (`docs/capability_status.md` l.330; plan milestone M3).
- C6. Reuse today's contracts where they fit: requirement-set schema 1.1, ScenarioSpec, the job.json pack section,
  the plant files, the signals.csv columns, RunRecord and CheckResult, DUT interface v2, the D-20 settings.
- C7. Keep the oracle independent: it reads requirement rows and logs only
  (`tests/python/test_oracle_poc_replay.py::test_oracle_package_never_imports_dut`), and MATLAB never judges
  (`docs/architecture.md`).
- C8. Wording: no claim words about standards or regulations in any text; `bms_core/safety_vocab.py:find_forbidden`
  (the D-17 word lists) must find nothing, and standards statements use only the four evidence status words.

### 1.3 Design principles

- P1. One closed-loop kernel owns the feedback chain. Sensing, sensor-fault injection, the DUT call, the DUT state
  delays, the FET model and the request source are platform blocks outside the pack. The pack is a plugin behind a
  versioned plant port: one input (the FET-gated current command) and two outputs (the group voltages and the pack
  current), plus optional declared outputs.
- P2. Data-only coupling to the judge. Pack, layout and thermal facts reach the oracle as data in job.json,
  result.json and plant.csv, never as code.
- P3. "Absent means today." Every new field is optional and changes behaviour only when present. A v1 job, a scenario
  without new fields and a run record without new blocks mean exactly what they mean today, so committed scenario
  hashes, recorded evidence and the closed-loop bytes stay the same.
- P4. One owner and one shape rule per data item (for example, one reader rule for `initial_soc` instead of five).
- P5. Every run says which pack and which loop versions produced it (identity in the harness key and in
  result.json), so a changed pack is never reused silently.
- P6. Gates before merge. The demo path changed once, in S0 (the UI warning and the safety core, already on main);
  S0 counts as done only when G-CL (byte-identical), G-A, G-RJ, G-PY and G-HASH pass at `b6c25e8`. After S0 nothing on
  main's demo path changes before 2026-11-25 except demo fixes the lead approves, each with the full gate set.
- P7. Small team: most modules are today's files with an owner, a boundary and tests. New code is limited to the pack
  plugin package, PHOST, the INIT normaliser, the contracts and the boundary tests.

### 1.4 How this design was made

Three mappers read today's code (maps MA, MB, MC) next to the earlier maps M1 (MATLAB closed loop), M2 (Python
consumers of the pack) and the identification inventory. Two designers proposed A (contract-first pipeline) and B
(ports and plugins). Two judges scored B higher (8.55 and 8.32 against 7.27 and 7.77). This document is B with the
judges' grafts from A, and with every factual error the judges or this synthesis found fixed against the code
(Appendix B lists both). A critic then reviewed the whole document against the code (22 findings); a reviser checked
each finding against `b6c25e8`, fixed the document and recorded every decision in Appendix D.

## 2 Module catalog

### 2.1 The closed loop at a glance

```
 Tier B harness: one per (Ns, Np, DUT key, pack identity, loop versions). Every box except the pack is platform code.
 --------------------------------------------------------------------------------------------------------------------
   stimulus request (M08) --> M13 ACT: FET gating, 1-tick delay --> i_cmd_a (+charge) --+
                                   ^ charge / discharge enables                         |
                                   |                                                    v
                              M14 DUT: C Caller, bms_dut_step_v2             +-------------------------+
                              (count/trip state through Unit Delays)         | M04 PACK (plugin)       |
                                   ^ four float32 inputs                     |  In1  i_cmd_a           |
                                   |                                         |  Out1 v_group_v (1 x Ns)|
                              M10 FLT: sensor-fault injector                 |  Out2 i_pack_a          |
                                   ^                                         |  (+ declared optional   |
                                   |                                         |     outputs)            |
                              M12 SENSE: Vmax/Vmin (MinMax), current,        +-------------------------+
                              one temperature, plant/synthetic, ZOH  <------------------+

  recorder (M11 LOOP): signals.csv = what the DUT saw and did (tick grid)
                       plant.csv   = v_group_1..Ns, i_pack_a, i_cmd_a (+ declared pack outputs)
                       result.json = engine facts and the cell facts the kernel loaded (cell_*), plus the
                                     pack's own `plant` block (never a verdict)
  judging (M17 JDG + M16 ORC) reads only these files, job.json and the requirement set
 (Target layout. Today's harness is keyed by (Ns, Np, DUT key) only, and the pack blocks sit at the model root.)
```

Tier A never uses the pack: it steps the DUT DLL with synthetic inputs and feeds the DUT state back tick to tick
(`bms_core/harness_a/dll_runner.py:run_sequence`). In Tier B synthetic mode (`use_plant` 0) the DUT inputs come from
the scenario, not from the pack, but the pack is still simulated with a zero request and plant.csv still records it.
A pack change can therefore change what the DUT sees only in Tier B plant-mode runs; it can also change plant.csv of
synthetic-mode runs; it never changes recorded evidence, which is re-judged from logs.

### 2.2 Catalog

Layers (L0..L9) are defined in section 4. "Today -> target": where the code is now and where it lives after the
demo; before the demo no file moves.

| ID | module | responsibility | owner | repo | today -> target | public API (main entry points) |
|---|---|---|---|---|---|---|
| M01 | CON contracts | written, versioned interfaces; schemas, validators, test vectors, check registry, module map | lead | platform | implicit (run_job.m header, tier_b.py, docs) -> `contracts/`, `bms_core/contracts/` | `validate(obj, schema_id)`, constants |
| M02 | REQ requirements | load and validate requirement sets, approvals, the oracle's view | lead | platform | `bms_core/requirements.py`, `requirements/` (unchanged) | `load_requirement_set`, `oracle_view`, `in_range`, `applicable_trips` |
| M03 | CELL cell model and identification | the fixed M50T cell: identification from public data, plant files, their readers | lead | platform | `engine/+bms_engine/+ident`, `+data`, `m50t_cell_params.m`, `engine/plant/`; Python reader in `generator_b.py` -> `bms_core/cell_model.py` | `m50t_cell_params(stage)`, `load_stage_plant`, `default_stage`, `load_spread` |
| M04 | PACK pack plugin | the Simscape Ns x Np pack behind the plant port; later spacing, housing, thermal, plant faults | teammate | pack (+ frozen reference in platform) | spread over `build_pack_library.m`, `build_harness.m`, `run_job.m` -> `+bms_pack_<id>` packages | plant port 1.0: `manifest`, `build`, `defaults`, `variables`, `facts` |
| M05 | LAYOUT layout editor | drag-and-drop housing and cell layout; writes layout files | teammate | pack | none -> `tools/layout_editor/`, `layouts/` | the layout file (header layout/1) |
| M06 | PHOST pack host | platform side of the pack, pure: config limits, defaults, deviation draws, option and layout checks, plugin registry, pack identity (one structural SHA-256); the MATLAB levels of the conformance kit | lead | platform | `tier_b.DEFAULT_PACK`, app pack helpers -> `bms_core/pack_host.py`, `pack_root.m`, `engine/conformance/`, `plugins.lock.json` | `resolve`, `config_problems`, `layout_problems`, `draw_deviations`, `LIMITS` |
| M07 | INIT initial pack state | SOC per series line or cell, hysteresis, temperature; one shape rule; plant-side start values | lead | platform | readers spread over five places -> `bms_core/initial_state.py` | `normalise`, `problems`, `group_socs`, `plant_start` |
| M08 | SCN scenarios and stimulus | ScenarioSpec and its hash (evidence key); charge/discharge request profiles, stop time, synthetic mode, sensor overrides | lead | platform | `bms_core/scenarios.py` -> `bms_core/scenarios/` | `ScenarioSpec`, `realise_stimulus_tier_a`, `compile_profile` |
| M09 | GEN scenario generation | Tier A families, closed-loop designs, later MISSION and REG | lead | platform | `generator.py`, `generator_b.py` -> `bms_core/generators/` | `generate(...)`, `generate_closed_loop(...)` |
| M10 | FLT fault injection | fault vocabulary, validation, Tier A application, MATLAB injector, UI rules | lead | platform | spread over 6 files -> `bms_core/faults/`, `+loop/injector_v1.m` | `problems`, `to_job`, `apply_tier_a`, `merge` |
| M11 | LOOP closed-loop kernel | job building, harness assembly and cache, run_job, exports, MATLAB adapters | lead | platform | `build_harness.m`, `run_job.m`, `bms_core/adapters`, `tier_b.scenario_to_job` | `build_job`, `run_job_batch`, `run_job_engine`, `bms_engine.run_job` |
| M12 | SENSE sensing/AFE port | true pack outputs -> four DUT inputs; plant or synthetic; ZOH | lead | platform | `build_model` l.287-318 without the injector lines -> `+loop/sensing_afe_minmax_v1.m` | job section `sensing` (later) |
| M13 | ACT actuator/FET port | DUT enables -> current command with the 1-tick delay | lead | platform | `build_model` l.389-418 -> `+loop/actuator_ideal_fet_v1.m` | fixed contract (section 2.3) |
| M14 | DUT port and firmware build | interface v2, build and interface proof, intake, pre-flight, Tier A runner, C Caller | lead | platform | `dut/`, `dut_build.py`, `harness_a/`, parts of `evidence/suite.py`, `tier_b.py` -> `bms_core/dut/` | `build_dut`, `open_dut`, `run_sequence`, `preflight`, `DUT_*` codes |
| M15 | DCFG DUT configuration | DUT thresholds and delays derived from a requirement set | lead | platform | `dut_config.py` -> `bms_core/dut/config.py` | `derive_dut_config`, `canonical_config_sha256` |
| M16 | ORC oracle | pure judging of logs against requirement rows | lead | platform | `bms_core/oracle/` (unchanged) | `evaluate_trip_requirement`, `evaluate_plant_validity`, ... |
| M17 | JDG judging composition | per tier: checks in order, applicability, validity gate, designed outcome, hazard rows | lead | platform | parts of `evidence/suite.py` and `tier_b.py` -> `bms_core/judge/` | `judge_tier_a`, `judge_tier_b_full` (re-judge seam) |
| M18 | SAF functional-safety rules | safety concept, static rules, D-20 settings, roll-up, wording (VOCAB) | lead | platform | `safety.py`, `safety_rollup.py`, `settings.py`, `recommend.py`, `safety_vocab.py` (paths kept) | `static_rules`, `rollup`, `settings.resolve`, `find_forbidden` |
| M19 | EVD evidence and recording | run records, suites, traceability, kill matrix rendering, `compare_suites`, fixtures, exit policy | lead | platform | `evidence/`, `run_ids.py`, parts of `cli.py`, `tier_b.py` -> `bms_core/evidence/` | `write_run_record`, `SuiteResult`, `exit_code` |
| M20 | RPT report | self-contained HTML report | lead | platform | `bms_core/report/` | `build_report`, `plot_run` |
| M21 | RUN runners | Tier A/B runs and suites, job queue, run preparation for CLI and UI, the tools that run and judge (closed-loop comparison, kit driver, pack import) | lead | platform | parts of `cli.py`, `tier_b.py`, `evidence/suite.py`, `settings.py`, app -> `bms_core/runners/`, `tools/regression/compare_closed_loop.py`, `tools/plugins/` | `prepare_run`, `derive_scenario`, `run_tier_a_suite`, `run_tier_b`, `run_tier_b_suite`, `JobQueue` |
| M22 | CLI | thin command layer, one exit policy, healthcheck | lead | platform | `bms_core/cli.py` | `python -m bms_core ...` |
| M23 | UI | seven Streamlit pages as a thin client (no composition) | lead | platform | `app/streamlit_app.py` stays the entry; one file per page next to it | pages 1-7 |

`bms_core/safety_vocab.py` is listed as VOCAB, a pure sub-module of SAF on layer L0, so that lower layers may use the
wording without depending on SAF.

Ownership is exact (Appendix A): every function, class and constant has one current owner, the module that will host
it after the split; other modules only use it. Every Python file has a default owner, and the names of a mixed file
that belong to another module are listed by name. A name whose code must later be divided (for example
`tier_b.run_tier_b`, `scenario_to_job`, `evaluate_scenario`, `realise_tier_a`, `DEFAULT_PACK`, `_pack_section`) has
one owner now and a `split` entry with its targets and its debt. The frozen 1S4P proof-of-concept loop (`battery_lib/`,
`legacy/`, the four root `.m` files, `scenarios/*.m`) is held by LEGACY, a frozen holder rather than a functional
module: README documents `run_bms_scenario` and REQSET-POC-ILLUSTRATIVE cites `build_generic_1s4p.m` as its source.

### 2.3 Modules one by one

Contract ids (C01..C33) are defined in section 3, gates (G-...) in section 8, debts (DEBT-..) in section 4.4.

#### M01 CON: contracts (lead, platform, L0)
- Responsibility: one home per inter-module data contract: spec text in English with a Korean summary, a JSON Schema
  where the data is JSON or YAML, a changelog and shared test vectors; pure readers and validators; the check-id and
  reason-code registry; the module map (`contracts/modules.yaml`, Appendix A).
- Today: contracts are implicit: the header of `engine/+bms_engine/run_job.m` (job fields), the header of
  `build_harness.m` (workspace variables), the comment at `bms_core/tier_b.py:DEFAULT_PACK`, `docs/dut_interface.md`.
  Only requirement sets and the safety concept have schemas (`requirements/schema/*.json`).
- Target: `contracts/<name>/<version>/` (README.md, `*.schema.json`, CHANGELOG.md), `contracts/testvectors/`,
  `contracts/modules.yaml`, `contracts/check_registry.yaml`; `bms_core/contracts/` (pure).
- Public API: `validate(obj, schema_id) -> list of problems`, `load_schema(schema_id)`, constants
  (`SIGNALS_COLUMNS`, `PLANT_RESERVED_PREFIXES`, `CHANNELS_V2`, `MASK_BITS`).
- May depend on: standard library, numpy, jsonschema. No `bms_core` import, no file writing.
- Tests and gates: new `tests/python/test_contracts.py` validates, as they are and with nothing rewritten, every
  committed scenario (481 files after S0), every job/result/CSV under `tests/fixtures/rejudge/` and in the closed-loop
  baseline; the oracle's AST purity rules are applied to `bms_core/contracts/`. G-PY.
- Note: the oracle does not import CON (decision ARCH-13). It keeps its own readers, and they are tested against the same
  test vectors.

#### M02 REQ: requirements (lead, platform, L1)
- Responsibility: load and validate requirement sets (schema 1.1, semantic rules), D-12 approvals, the oracle's only
  requirement form (`oracle_view`) and the one range rule (`in_range`).
- Today = target: `bms_core/requirements.py` (`load_requirement_set`, `RequirementSet.applicable_trips`,
  `oracle_view`, `in_range`, `canonical_json`, `content_sha256`, `resolve_approval`, `load_concept_document`),
  `requirements/REQSET-*.yaml`, `requirements/schema/requirement_set.schema.json`.
- Rules: the bytes of REQSET-M50T-3S4P-V0 (`0b3d835f...`) and REQSET-POC-ILLUSTRATIVE (`29b981b4...`) are frozen;
  new rows (for example temperature outcome bounds) go only into new set versions.
- Tests and gates: `test_requirements_loader`, `test_loader_v11`, `test_schema_v11`, `test_safety_guardrails`; G-HASH,
  G-RJ, G-A.

#### M03 CELL: cell model and identification, LG INR21700-M50T fixed (lead, platform, L1 for the Python reader)
- Responsibility: identify the M50T cell model from public data (stages S1..S7, strict validity maps, shipped stage,
  25-cell spread) and publish the plant files; the two readers of those files: MATLAB `bms_engine.m50t_cell_params`
  (the cell struct the kernel hands to the pack) and the Python `StagePlant` reader; the reference ECM
  (`bms_engine.ident.ecm_simulate`) that the conformance kit's electrical level compares against. CELL owns the
  electrical validity maps (`validity` in each plant file). The kernel copies them into result.json (`cell_validity`,
  `cell_capacity_ah`, `cell_stage`) from the cell struct it loaded, and the judge reads them only there (M11, C16); no
  pack plugin can write or widen them.
- Temperature: the tables have three temperature breakpoints (0, 25 and 45 degC), but the identified values are
  replicated over them ("temperature is not identified", `m50t_cell_params.m` l.20-21), and every stage declares the
  validity `temperature_c` [25, 25]. Temperature-dependent cell behaviour would be a new CELL identification (data at
  other temperatures), never pack data.
- Today: `engine/+bms_engine/+ident/**`, `+data/**`, `m50t_cell_params.m`, `engine/plant/*.json` (9 files since 2026-11-30, 8 before),
  `tools/get_data.py`, `fetch_data.py`, `verify_data.py`, `convert_mpr.py`. The Python reader sits in
  `bms_core/generator_b.py` (`StagePlant`, `load_stage_plant`, `available_stages`, `shipped_stage`, `default_stage`,
  `load_spread`, `PLANT_DIR`); `report/render.py:plant_validity_context` and the app also read `engine/plant` directly.
- Target: MATLAB unchanged; the Python reader moves to `bms_core/cell_model.py` (generator_b re-exports it); one
  plant-folder resolver.
- Rules: the cell type is fixed. Plant files are regenerated only by the identification study on the lead's laptop and
  checked byte for byte (`engine/tests/test_ident_m50t_real.m`); no `m50t_s0.json` is ever shipped (it would replace
  the built-in S0); thermal data is never added to plant files by hand (it is pack-owned data, C33).
- Why it stays in the platform repository (identification inventory): the teammate does not need to change it; the
  plant JSON bytes embed `bms_engine.ident` names and repo-relative paths; a split would need six vendored MATLAB files
  and a second byte-identity regime; the LG datasheet PDF stays in the platform.
- Tests and gates: `test_ident_m50t_real.m` (9 files byte-identical; 8 before 2026-11-30), `test_ident_synthetic.m`, `test_data_*.m`,
  `test_get_data.py`, `test_verify_data.py`, `test_convert_mpr.py`, the live-file tests of `test_generator_b.py`;
  after a plant change: regenerate `scenarios/generated_b`, then G-CL.

#### M04 PACK: virtual battery pack plugin (teammate; pack repository; frozen reference copy in the platform; MATLAB)
- Responsibility: the physical LG INR21700-M50T pack behind the plant port: Ns x Np topology; per-cell parameters (the
  identified cell tables handed in by the kernel, plus deviations); applying the initial state; later cell spacing,
  housing and layout, a thermal model, plant faults and per-cell outputs; its own `plant` block of result.json
  (applied features, ignored inputs, warnings). It never identifies, edits or ships cell tables, and it never writes the
  cell facts (`cell_*`) that the validity gate reads: the kernel writes those from the cell struct it loaded.
- Today (verified at `b6c25e8`): the pack is spread over four places:
  - `engine/+bms_engine/build_pack_library.m:build_pack_library`: library `bms_pack_<np>p_rc2h`, reused whenever its
    files exist (l.45-48), with the Simscape Battery API defaults (radius 0.01 m, height 0.07 m, InterCellGap
    0.001 m, ThermalModel ConstantTemperature, no heat paths);
  - `build_harness.m:build_model` l.219-286 (`Group k`, `V sensor k`, `V group k`, `I sensor`, `I source`,
    `Reference`, `Solver`, `I pack`, `I cmd PS`, the `V groups` Mux) and l.419-422 (the `Pack to source sign` gain);
  - `build_harness.m:assign_defaults` l.727-741 and l.743-751 (the `temp_ts` default at l.742 belongs to sensing);
  - `run_job.m:run_job` l.104-154 (cell tables, `sim_temperature_k`, initial SOC, deviations, initial hysteresis with
    the `pack_initial_hysteresis_state_ignored` flag) and `expand_pack` (l.448). The cell facts of l.284-302 are kernel
    code (M11), not pack code.
- Target: the reference plugin `m50t_rc2h` 1.0.0 in the platform at `engine/plugins/pack/m50t_rc2h/` (package
  `+bms_pack_m50t_rc2h`; an exact extraction of today's code; library name `bms_pack_<np>p_rc2h` kept; frozen and
  owned by the lead). "Frozen" is enforced: the reference plugin has its own entry in `plugins.lock.json` (source
  `platform`, every file with its SHA-256), the pytest lock check fails on any byte change, and a new reference version
  needs a lead decision plus G-CL and G-ML. Teammate plugins live in the pack repository under `plugins/<id>/`
  (`+bms_pack_<id>/`, `manifest.json`, `config.schema.json`, `data/thermal/` with provenance and licence, `tests/`);
  released versions are vendored into `engine/plugins/pack/<id>/` by the import tool.
- Public API: plant port 1.0 (C26): `manifest`, `build`, `defaults`, `variables`, `facts`; ports In1 `i_cmd_a`,
  Out1 `v_group_v`, Out2 `i_pack_a`, optional declared outputs.
- May depend on: MATLAB R2026a, Simulink, Simscape, Simscape Battery; the cell struct handed in. Never: any
  `bms_engine.*` function, DUT, injector, sensing or actuator blocks and variables, the engine/plant files, `bms_core`,
  model-level settings, result.json keys outside its `plant` block.
- Tests and gates: G-PACK (all levels). The reference plugin also passes G-CL byte-identical and G-ML with the recorded
  numbers (max 0.0004 mV, worst 0.0015 mV, max 0.0003 mV).
- Owner: the teammate owns plugin source; the lead owns the plant-port contract, the frozen reference plugin and the
  choice of the plugin version the platform uses.

#### M05 LAYOUT: layout editor (teammate, pack repository)
- Responsibility: drag-and-drop housing and cell layout. It writes `layouts/*.layout.json`, whose header follows
  layout/1 (C28) and whose body only the pack plugin reads. The technology is the teammate's choice.
- Target: `tools/layout_editor/`, `layouts/` in the pack repository. The platform imports no code from it.
- What the platform reads: only the header (ns, np, every cell (k, j) exactly once, sensors) and the file's SHA-256,
  which it records. The oracle never reads a layout file.
- Tests: header validation with the platform's validator (from the pinned platform clone), a round trip, one layout
  per tested Ns x Np in the kit's loop level.

#### M06 PHOST: pack host, the platform side of the pack (lead, platform, L2 Python + MATLAB helpers)
- Responsibility: everything the platform must know about packs without importing pack code, as pure Python plus the
  MATLAB side of the kit:
  - the pack-configuration partition of `job.pack` (C06: ns, np, cell_stage, cell_file, deviation; later
    `plugin` and `options`), its limits (Ns 1-16, Np 1-8; today they exist only as widget limits in
    `app/streamlit_app.py:page_pack`) and its defaults (today `bms_core/tier_b.py:DEFAULT_PACK`, which PHOST owns and
    whose `initial_soc` and `temperature_c` defaults go to INIT);
  - seeded deviation draws in the generator's draw order (today `app/streamlit_app.py:_deviation_matrices`);
  - validation of pack options against the plugin manifest, and the layout-header pre-flight before MATLAB starts;
  - the plugin registry (reference, vendored releases, local override), resolution of exactly one plugin per job and
    the pack identity: plugin id, version, the tree SHA-256 (every file under the plugin root for an override, the
    lock's file list for a release), the structural SHA-256 and the override flag. PHOST computes the structural
    SHA-256 once, from the manifest's structural options and the layout SHA-256, and hands it to the plugin's `build()`;
    the kernel asserts that the library sidecar records the same value;
  - the MATLAB levels of the conformance kit (`engine/conformance/*.m`) and the MATLAB root resolver
    `bms_engine.pack_root`.
  The Python drivers that run MATLAB jobs and judge them (the kit driver `tools/plugins/check_pack_plugin.py`, the
  import tool `tools/plugins/import_pack.py`) are RUN tools (M21), so PHOST stays pure.
- Today: `tier_b.py:DEFAULT_PACK`; `app/streamlit_app.py:_deviation_matrices`, `_pack_section` (owned by PHOST; its
  initial-state part goes to INIT), `_pack_text`, `_pack_differences`, `_same_values`; `generator_b.py:DEVIATION_ZERO`.
  The library is chosen by name inside LOOP's `build_harness.m:build_harness` (l.123); that choice becomes PHOST's
  resolution in S3. No registry or identity exists.
- Target: `bms_core/pack_host.py`, `engine/+bms_engine/pack_root.m`, `engine/conformance/*.m`, `plugins.lock.json`
  (written only by the import tool).
- Public API: `DEFAULT_CONFIG`, `LIMITS`, `draw_deviations(seed, spreads, ns, np)`, `config_problems(pack, manifest)`,
  `layout_problems(header, ns, np, sha256)`, `available()`, `resolve(plugin_id=None, pack_dir=None) -> PackInfo`
  (id, version, contract, root, tree_sha256, structural_sha256, override, capabilities), `lock_problems()`; MATLAB
  `bms_engine.pack_root(job) -> root`.
- May depend on: CON, CELL.
- Tests and gates: new `test_pack_host.py` (defaults equal `DEFAULT_PACK`; draws equal `_deviation_matrices` for the
  UI's seeds; identity stable; an override is flagged; a file added under an override root changes the tree SHA-256);
  the plugins.lock check in pytest (the reference plugin included); the kit's self-test on the reference plugin.

#### M07 INIT: initial pack state (lead, platform, L2)
- Responsibility: the pack's state at t = 0: SOC per series line (one value per group) or per cell; the hysteresis
  state; the cell temperature (today the fixed pack temperature; later `initial_temperature_c` per cell). One shape
  rule; validation against Ns x Np (closes gap G15); design helpers: the SOC that gives a target voltage
  (`soc_reaching` today) and the plant-side start values (the start voltage of every series group from the cell model
  at a given request current, and the start temperature). What the DUT sees at tick 0 also depends on the stimulus
  temperature override, faults active from tick 0 and the MinMax reduction, all above INIT; so RUN's `prepare_run`
  composes the four DUT start inputs from INIT's plant-side values, SCN, FLT and the sensing rule, and passes them to
  `bms_core/settings.py:closed_loop_problems`, which nothing calls today.
- One serialisation: today's keys in the pack section (`initial_soc`, `initial_hysteresis_state`, `temperature_c`),
  plus the later optional `initial_temperature_c`. There is no second `initial_state` section in job.json or in
  ScenarioSpec, so the same data never has two forms.
- Shape rule: a scalar; a list of exactly Ns numbers (one per series group, which the job builder writes as Ns rows of
  Np, as the UI does today); or Ns rows of Np numbers (k = series group = `v_group_k`, j = parallel position).
  Refused before MATLAB with an English message: a transposed matrix, a flat list of Ns x Np numbers, any other
  length, SOC outside [0, 1] or not finite, a hysteresis state outside [-1, 1]. Canonical input passes unchanged, so
  the job.json bytes of committed scenarios stay the same (all 14 committed Tier B scenarios (14 then; 12 and the 11
  S5 copies since 2026-11-30) use a scalar or 3 x 4
  rows). The UI keeps its own input rule (`app/streamlit_app.py:_group_socs`, committed in `f83560d`: a shorter
  per-group list repeats from its first value, the values after the first Ns of a longer list are not used, and pages
  1 and 5 show a warning) and always hands the job builder full rows.
- Today the readers sit in five places with different rules: `run_job.m:expand_pack` (PACK; scalar, else
  `reshape(v, ns, np)`, so a per-group list fails unless np = 1); `oracle/plant_validity.py:_cell_rows` and
  `group_initial_socs` (ORC; a per-group list cycled over Ns); `oracle/applicability.py:_values` (ORC);
  `app/streamlit_app.py:_group_socs` and `_as_matrix` (INIT names in the app) with `_pack_section` (PHOST);
  `generator_b.py:_soc_matrix` (INIT name in GEN's file). Defaults come from `tier_b.DEFAULT_PACK` (SOC 0.5, 25 degC),
  the plant file's `hysteresis.initial_state` and `build_harness.m:assign_defaults`.
- Target: `bms_core/initial_state.py` (pure) and `contracts/testvectors/initial_state_shapes.json`. The oracle's
  readers stay ORC code, because they must keep reading every form found in recorded jobs; they and `expand_pack` are
  tested against INIT's vectors, which does not make INIT their owner.
- Public API: `normalise(pack, ns, np)` (returns the same object when canonical), `problems(pack, ns, np)`,
  `group_socs(pack, ns, np)`, `soc_for_voltage(stage_plant, v, request_a)`, `plant_start(stage_plant, pack, request_a)`
  -> start voltage of every series group and the start temperature.
- DUT and FET start states are not pack state. Today the kernel fixes them (Count/Trip Unit Delays start at zeros,
  CE/DE at int32(1)) and Tier A takes them only through the API (`dll_runner.run_sequence(initial_state=...)`). If they
  are ever needed in scenarios, they become optional keys of this partition, refused in Tier B until the kernel
  exposes them as variables.
- May depend on: CON, CELL.
- Tests and gates: new `test_initial_state.py` (the vectors, including the transposed matrix and the per-group list of
  the recorded K1 run `K1-T-4S2P-SOCLIST`; identity on every committed scenario); G-JOB; G-RJ.

#### M08 SCN: scenarios and charge/discharge stimulus (lead, platform, L3)
- Responsibility: `ScenarioSpec` (requirement links, expected outcome, Tier A segments, faults, Tier B pack and
  stimulus, provenance) and its SHA-256, which is the evidence key; the stimulus vocabulary: Tier A symbolic segments;
  the Tier B request profile `{t, i_a}` (+charge, zero-order hold, any number of breakpoints), `stop_time_s`,
  synthetic mode, and `stimulus.temperature`, which overrides the DUT temperature sensor and does not touch the plant.
  Later: profiles (the MISSION and REG profiles of the safety concept) compiled into today's request form.
- Today: `bms_core/scenarios.py` (default owner SCN: `ScenarioSpec.to_dict`, `sha256`, `from_dict`, `load`, `save`,
  `Segment`, `resolve_value`, `realise_tier_a` (its fault loop goes to FLT), `NOMINAL`, `SIGNALS`; `Fault` and
  `duty_ticks` are FLT names in this file); the stimulus part of `tier_b.py:scenario_to_job` (a LOOP name);
  `run_job.m:hold_profile`. The judging-side mirror `oracle/applicability.py:hold_schedule` is ORC code, tested against
  SCN's profile vectors. Both generators write constant steps only, although multi-breakpoint profiles already run.
- Rules: committed scenario files are never re-serialised; `ScenarioSpec.to_dict` output, and so
  `ScenarioSpec.sha256()`, stays identical for all 481 committed files (new `test_scenario_hashes.py`, which pins the
  evidence key and the LF-normalised file bytes, never raw working-tree bytes: 477 of the 485 tracked files under
  `scenarios/` are CRLF in the lead's working tree and LF in a fresh checkout, because `ScenarioSpec.save` writes
  through `Path.write_text` (l.92) on Windows); a new optional field is left out of `to_dict` while it holds
  its default (one more Fault field serialised by default would change all 36 SENS scenarios per M50T set and
  SCN-COV-CL-303); `from_dict` refuses unknown top-level keys instead of dropping them silently (none of the 481 files
  has one); a profile is stored next to its compiled request, so the hash pins what ran. After the demo `save` writes
  with `newline="\n"` (the content and the hash do not change).
- Target: `bms_core/scenarios/` (spec, tier_a, stimulus, profiles) behind the import path `bms_core.scenarios`.
- Public API: `ScenarioSpec` (behaviour frozen), `realise_stimulus_tier_a(spec, req_by_id)`,
  `stimulus_problems(stim, ts_s)`, `compile_profile(kind, params, ts_s) -> {t, i_a}`.
- May depend on: CON, REQ, INIT, FLT.
- Tests and gates: `test_tier_b.py::test_tier_a_scenarios_keep_their_hash_without_pack_and_stimulus`,
  `test_scenarios`, `test_generated_snapshot`, `test_generated_b_snapshot`, `test_scenario_hashes`; G-HASH, G-A,
  G-JOB.

#### M09 GEN: scenario generation (lead, platform, L4)
- Responsibility: families that write scenarios from requirement rows: Tier A THR, TIM, REC, CYCLE, INT, SENS, COMB,
  FS; closed-loop CL designs on the cell model; later MISSION-* and REG-*; one selection rule per tier.
- Today: `bms_core/generator.py:generate`; `bms_core/generator_b.py:generate_closed_loop` (GEN_VERSION 0.3.3 since 2026-11-30), which
  designs deviations, initial SOCs and currents together from a static copy of the cell model (`StagePlant`, a CELL
  name in the same file; `_soc_matrix` and `soc_reaching` are INIT names there). The Tier A selection rule (applicable
  Tier A trips at (T, Np) plus the usable fail-safe rows) is written three times: `bms_core/cli.py:cmd_generate`,
  `app/streamlit_app.py:page_scenarios` (l.1444-1445) and `bms_core/settings.py:generated_specs`.
  `cli.py:cmd_generate_b` uses a different rule (Tier B trips plus the outcome rows) for `generate_closed_loop`.
- Target: `bms_core/generators/` with a family registry `{family: function, tiers, version}` and one selection
  function per tier, used by RUN's `prepare_run` (and through it by CLI and UI) and by the settings flow.
- May depend on: CON, REQ, CELL, INIT, FLT, SCN, and the public map helpers of `oracle.plant_validity` (`in_map`,
  `map_bins`, `map_is_empty`, `map_violation`, `validity_kind`). This edge is kept on purpose: designs and the
  validity gate share one implementation; the oracle never imports generators.
- Tests and gates: `test_generated_snapshot` (174 M50T, 118 POC), `test_safety_tier_a` (174 SAFETY-V0),
  `test_generated_b_snapshot` (9 on S7 since 2026-11-30, 11 on S5 before), `test_generator_b`. A generator change bumps GEN_VERSION and regenerates its
  snapshot in the same commit.

#### M10 FLT: fault injection (lead, platform, L2 Python + MATLAB injector)
- Responsibility: the fault vocabulary, validation and timing in ticks; translation to the engine form; the Tier A
  application; the MATLAB injector (its placement in the harness belongs to LOOP); the UI fault rules; the table of
  known tier differences; later new sensor fault types, actuator faults, plant faults (a pack capability) and
  fault-injection credit from the faults a run actually had.
- Today (FLT owns the names listed here; the loops inside SCN's `realise_tier_a` and LOOP's `scenario_to_job` are
  split entries of those owners):
  - `bms_core/scenarios.py:Fault`, `duty_ticks` and the fault loop of `realise_tier_a` (Tier A: faults on one signal
    compose in list order);
  - `bms_core/tier_b.py:HARNESS_SIGNAL`, `HARNESS_FAULT` and the fault loop of `scenario_to_job` (ticks -> seconds;
    `intermittent` refused);
  - `run_job.m:run_job` l.186-223 (one fault per signal, a later entry wins; noise from `rng(seed, 'twister')` over
    the whole tick grid);
  - `engine/+bms_engine/injector_code.m` (codes 0 none, 1 offset, 2 frozen, 3 NaN dropout, 4 quantize, 5 noise;
    active while t0 <= t < t1) and its placement in `build_harness.m:build_model` l.301, l.304, l.319-340;
  - `app/streamlit_app.py:_fault_problems`, `_fault_text`, `_effective_faults`, `FAULT_*` (the tab widget
    `_fault_tab` stays UI);
  - `bms_core/generator.py:gen_sensor` (SENS fault values from the thresholds; this stays in GEN).
  The FS invalid inputs and the INT square wave are stimulus, not faults, and stay in SCN.
- Known tier differences (to become the `SEMANTICS` table): composition in Tier A vs last-wins in Tier B, without a
  warning; quantize rounds half to even (numpy) vs away from zero (MATLAB); noise PCG64 over the window vs MATLAB
  twister over the whole grid (`rng(seed)` also resets a shared session's global generator); `frozen` ignores
  `value`; a quantize step of 0 gives NaN in both tiers (only the UI refuses it).
- Target: `bms_core/faults/` (vocabulary, validation moved from the app, tier_a, to_job), `contracts/testvectors/
  faults.json`, `engine/+bms_engine/+loop/injector_v1.m` (today's code, frozen); `injector_v2` later.
- Public API: `FAULT_TYPES`, `problems(fault, tier, ts_s, stop_time_s)`, `to_job(faults, ts_s)` (exactly today's
  mapping), `apply_tier_a(x, faults)`, `merge(spec_faults, ui_faults)`, `SEMANTICS`.
- May depend on: CON.
- Tests and gates: `test_scenarios`, `test_tier_b`, `test_app_faults`; the suite-2 fault runs and SCN-COV-CL-303
  byte-identical (G-CL); Tier A SENS scenarios identical (G-A); new: a MATLAB unit test of the injector against the
  shared vectors.
- Rule: the injector code is not covered by today's harness signature, so any injector change bumps
  `builder_version` until S3, when the SHA-256 of `injector_code.m` (later `+loop/injector_v1.m`) enters the harness
  signature next to the loop versions (M11).

#### M11 LOOP: closed-loop kernel, Tier B (lead, platform, L4 Python + MATLAB)
- Responsibility: build the job (the loop configuration) from scenario, pack configuration, initial state, faults, DUT
  descriptor and parameters; build and cache one harness per (Ns, Np, DUT key, pack identity, loop versions); own the
  model settings (`ode23t`, `MaxStep 0.05`, `ZeroCrossControl DisableAll`, the static-model rule: no `set_param` at
  run time), the request source, the logs and the exports (signals.csv, plant.csv with its base columns and the
  declared pack outputs, result.json); run MATLAB in batch mode or through a shared engine; classify engine errors.
- Today:
  - `build_harness.m:build_harness` (cache, sidecar, locks, LRU bound of 8; builder 0.4.0 at l.105; signature
    l.127-131; the library choice by name at l.123); `build_model` l.200-216 (settings, custom code), l.296-297
    (`log_v_group`, `log_i_pack`), l.400-401 (`I request`); `prune_cache`, `take_lock`; it calls DUT's
    `dut_identity` (l.453) for the DUT key;
  - `run_job.m:run_job`: decode and harness l.1-86, `SimulationInput` l.103, time grid l.160-163, request l.170-184,
    coverage l.225-233, simulation l.235-238, exports l.240-273, result facts l.279-310 including the cell facts
    l.284-302 (`cell_stage`, `cell_capacity_ah`, `cell_validity`, ... from the cell struct the kernel loaded; the
    validity gate reads them, `tier_b.py:run_plant_envelope` l.147-163), `classify_error`;
  - `env_info.m`, `merge_coverage.m`, `repo_root.m`, `sha256_files.m`;
  - `bms_core/adapters` (`choose_adapter`, `batch.run_job_batch`, `engine.get_engine`, `run_job_engine`,
    `normalise_engine_notes`); `bms_core/tier_b.py:scenario_to_job` (its pack, initial-state and fault parts are split
    entries, DEBT-12); `bms_core/cli.py:harness_cache_status` (the harness-name rule).
- Target: the same MATLAB files; `build_model` calls the plant port and the builders in `+bms_engine/+loop/`
  (`sensing_afe_minmax_v1`, `injector_v1`, `dut_c_caller_v2`, `actuator_ideal_fet_v1`) in today's order;
  `bms_core/loop/job.py:build_job`; the adapters stay at their path (tests monkeypatch `bms_core.adapters` in about
  15 places).
- Public API: `build_job(spec, dut_desc, dut_params, *, ts_s, coverage, plugin=None) -> job` (today's
  `scenario_to_job` output when nothing new is given; `plugin` selects only the pack plugin: id, version or override
  root. A change of pack configuration or initial state is never an argument: it is a derived scenario with its own
  id and hash, decision ARCH-19); `run_job_batch`, `run_job_engine` (unchanged); MATLAB
  `bms_engine.run_job(job_file, out_dir)` (unchanged) and `build_harness(ns, np, dut, opts)`.
- Harness identity: the name keeps the form `bms_harness_<ns>s<np>p_<8 hex>`, so the regex in
  `build_harness.m:prune_cache` (l.545, l.562), `bms_core/cli.py:harness_cache_status` and
  `engine/tests/test_harness_cache_integrity.m:keyed_entries` stays valid. From S3 the signature also holds the pack
  identity (plugin id, version, tree SHA-256, PHOST's structural SHA-256, override flag), the loop versions and the
  SHA-256 of the kernel's MATLAB builder files (`build_harness.m`, `+loop/*.m`, the injector), so a changed builder
  invalidates the cache without a hand-set version; the 8 hex digits hash the DUT key plus that identity. An override
  run hashes every file under its plugin root (or rebuilds). The healthcheck lists cached harnesses whose identity
  no longer matches the code.
- Cell facts: the kernel writes every `cell_*` key of result.json from the cell struct it loaded, as today. A plugin's
  `facts()` fills only the `plant` block; the kernel refuses any other key from it. `pack_library` is written by the
  kernel from the `library` value that `build()` returns.
- Kernel rules: it never addresses a block below the pack's `sys` and never reads pack variables; after `build` it
  compares the block list and the parameters of every block the plugin did not create with the list before the call,
  and stops on any difference; it refuses pack variables outside the manifest namespace; the pack root reaches MATLAB
  only through job.json (`pack_source`, written for an override only), and `bms_engine.pack_root` removes other roots
  and asserts with `which()` that the package resolves inside the job's root (a shared session keeps its path between
  jobs).
- Shared MATLAB sessions: `bms_core/adapters/engine.py:get_engine` runs `cd(ROOT)` and `addpath(ROOT/engine)` of the
  calling tree in whatever shared session it joins (l.72-73), and the default adapter `auto` joins any shared session
  (`adapters/__init__.py:choose_adapter` l.18-24; CLI `--adapter` default l.756 and l.768; the UI's job worker calls
  `run_tier_b` with its default `auto`, app l.287). One run from another tree therefore re-points the demo's shared
  session to that tree's `+bms_engine`. Until the guard below exists, every Tier B command outside the demo clone uses
  `--adapter batch` (rule 9.1-14). After the demo `get_engine` refuses a shared session whose
  `which('bms_engine.run_job')` lies outside its own ROOT, and an environment switch makes `batch` the default outside
  the demo clone; G-CL-SHARED stays.
- May depend on (Python): CON, PHOST, INIT, FLT, SCN. In MATLAB: the pack only through the plant port.
- Tests and gates: `smoke_tier_b.m`, `test_harness_cache_integrity.m`, `test_harness_cache_lock.m`, `test_tier_b.py`,
  `test_adapters.py`, new `engine/tests/test_loop_invariants.m` (structure scan outside the pack); G-CL, G-CL-SHARED,
  G-ML, G-STRUCT.

#### M12 SENSE: sensing/AFE port, built-in `afe_minmax_v1` (lead, platform, MATLAB)
- Responsibility: turn the true pack outputs into the four DUT inputs (max and min group voltage, pack current, one
  temperature), select plant or synthetic inputs, and sample at `ts_s`. Later versions: a selectable temperature source
  and AFE effects (resolution, filtering).
- Today: `build_harness.m:build_model` l.287-295 (`Vmax`/`Vmin` MinMax over `V groups`; `Temperature` From
  Workspace `temp_ts`), l.300, l.302-303 and l.305-318 (`use_plant`, `syn_*` sources, `sel_*` switches, `zoh_*`);
  `assign_defaults` l.742 (`temp_ts`); `run_job.m:run_job` l.164-169 (`temp_ts` = the stimulus temperature profile,
  else the constant `pack.temperature_c`) and the selection part of l.170-184.
- Contract: the four DUT inputs on the tick grid after the ZOH. Temperature precedence: `stimulus.temperature` (the
  sensor override of today) > `sensing.temperature_source` (job 1.1; needs a pack temperature output and decision
  ARCH-15) > `pack.temperature_c` (today's default). Without new fields the behaviour is today's.
- Rule: reducing several cell temperatures to the single v2 input is a platform and safety decision (OT needs the
  hottest cell, UT the coldest; DEV-06, AoU-03a/03b), never the pack's.
- Tests and gates: G-CL including suite 2 (10 and 40 degC, OT ramp with a frozen temperature, synthetic mode).

#### M13 ACT: actuator/FET port, built-in `ideal_fet_v1` (lead, platform, MATLAB)
- Today: `build_harness.m:build_model` l.389-399 and l.402-418: `CE delay` / `DE delay` Unit Delays with initial
  value int32(1), double casts, `Zero`, `Charge part` = max(req, 0), `Discharge part` = min(req, 0), the products, the
  `I cmd` sum and `log_i_cmd`. The request source (`I request`, l.400-401) belongs to the kernel.
- Contract: i_cmd[k] = max(req[k], 0) x CE[k-1] + min(req[k], 0) x DE[k-1]; CE and DE start at 1, so current flows on
  the first tick; REQ-ACT-DELAY-01 (delay_ticks 1, residual_current_a 0.1) describes this actuator.
- Later: FET faults (stuck open or closed, slow opening) as actuator version 2, with new requirement rows and FET
  feedback in a DUT interface v3 (gaps G22, G23).
- Tests and gates: plant.csv `i_cmd_a` byte-identical; CHK-PHYS-CUTOFF, CHK-PHYS-RESUME and CHK-REACTION-BUDGET
  identical (G-CL, G-RJ).

#### M14 DUT: DUT port, firmware build and Tier A execution (lead, platform, L2 Python + MATLAB C Caller)
- Responsibility: the v2 interface `dut/interface/bms_dut_v2.h`; building example or team sources into a DLL with a
  build record; firmware intake (folder or zip, content-addressed copy); the descriptor proposal; the Tier B
  pre-flight; loading, isolating and stepping the DLL with caller-owned state (Tier A); the Tier B C Caller with the
  Count/Trip Unit Delays; one DUT problem taxonomy (DUT_BUILD_FAILED, DUT_INTERFACE, DUT_MISSING_SOURCE,
  DUT_RECORD_MISMATCH, DUT_RUNTIME).
- Today: `dut/**`; `bms_core/dut_build.py` (imports nothing from `bms_core`); `harness_a/dll_runner.py` (`DutDll`,
  `run_sequence`, `to_signal_log`), `harness_a/worker.py` (`IsolatedDut`); in `evidence/suite.py` the names `open_dut`,
  `DutHandle`, `check_build_record` (a second checker next to `dut_build.check_build_record`),
  `interface_verification`, `DutProblem`, `DutCallError`, `is_dut_problem`, `ENTRY_V2`, the `DUT_*` codes and the
  suite's `run_sequence` wrapper; in `tier_b.py` `preflight_dut`, `Preflight`, `host_compile_check`, `smoke_inputs`,
  `smoke_run`, `platform_example`, `classify_engine_error`, `ENGINE_ERROR_CLASS`, `ENGINE_ERROR_IDENTIFIER`; in
  `cli.py` `_dut`, `_write_signals_csv`, `dll_status`; in the app the firmware intake (`_safe_relpath` ..
  `_store_firmware`, `_proposal`, `_attach_firmware`, `_team_descriptor`, `_build_team`, `FW_*`), the DUT state
  machine (`_tier_a_precheck`, `_copy_changes`, `_active_dut`) and `DUT_REASON`, `BUILD_STEPS`, `BUILD_FAILURE`;
  `build_harness.m:build_model` l.341-343 (float32 casts) and l.346-387 (C Caller with its port check, `Thresholds`,
  `Delays`, Count/Trip states starting at zeros, DUT logs), `check_prototype`, `dut_identity` (l.453, called by LOOP);
  `run_job.m` l.156-158 (DUT thresholds and delays); `tools/build_dut_dll.ps1`, `tools/*.def`, `tools/mutants/`,
  `tests/unit/*.c`.
- Target: `bms_core/dut/` (problems, load, preflight, intake moved from the app; one build-record checker);
  `dut_build.py` and `harness_a/` stay, with aliases; `engine/+bms_engine/+loop/dut_c_caller_v2.m`.
- Public API: `build_dut`, `describe_folder`, `verify_build_record`, `check_build_record` (one), `intake(path or zip)`,
  `preflight(desc, params)`, `open_dut -> DutHandle`, `run_sequence`, `write_signals_csv`, `classify_engine_error`,
  the `DUT_*` codes.
- May depend on: CON (and `dut_build.py` on nothing in `bms_core`). Never ORC, JDG or EVD; today
  `dll_runner.to_signal_log` imports the oracle's `SignalLog` (DEBT-15).
- Compilers: Tier A builds need MSVC x64. In Tier B, Simulink compiles the C Caller custom code with its own compiler
  setup (`docs/capability_status.md`, G3 row), so every machine that runs the closed loop needs a C compiler that
  MATLAB supports; without MSVC the host pre-flight refuses team firmware
  (DUT_BUILD_FAILED), while the shipped example DUT still runs.
- Tests and gates: `test_dut_build`, `test_failure_semantics`, `test_dut_v2`, `test_tier_a_dut`, `test_legacy_port`,
  `test_healthcheck`, `test_app_firmware`; the example DLLs rebuild byte-identical (v1 `0646d464...`, v2
  `af6ca54e...`); kill matrix 14/14; G-A.

#### M15 DCFG: DUT configuration (lead, platform, L2)
- Responsibility: derive DUT thresholds and delays from a requirement set at given conditions (temperature, Np), and
  the canonical configuration identity used by static rule SR-11. Never read by the judge.
- Today: `bms_core/dut_config.py:derive_dut_config`, `write_dut_config`, `canonical_config`,
  `canonical_config_sha256` (it imports the channel lists from `harness_a.dll_runner`: DEBT-05);
  `app/streamlit_app.py:_conditions_of`, `_sync_dut_params`, `_dut_params` (the per-channel gap analysis
  `_requirement_gaps` and `_blocked_text` are run preparation, RUN names).
- Target: `bms_core/dut/config.py`, channel lists from CON. May depend on: CON, REQ.
- One source of DUT parameters per run: page 3 derives them at (requirement set, T, Np) as today. When a run uses a
  D-20 settings table (`settings.prepare`, after the demo, decision ARCH-04), the table's `dut_configs` are that run's
  DUT parameters and page 3 shows them read-only; RUN's `prepare_run` picks the source and the run record names it
  (`dut.params_source`: `derived`, `settings` or `file`; absent in older records means `derived` or `file` as today).
- Tests and gates: `test_safety_rules` (SR-11), `test_app_smoke` (the configuration follows Np and temperature),
  G-HASH (`test_safety_guardrails` pins `dut_params_v2.json` derived from the V0 bytes).

#### M16 ORC: oracle (lead, platform, L2)
- Today = target: `bms_core/oracle/` (`checks`, `reference_model`, `physical`, `plant_validity`, `applicability`,
  `safety_checks`): pure judging of logs against requirement rows. Every name in the folder is ORC's, including the
  readers other modules mirror (`hold_schedule`, `_cell_rows`, `group_initial_socs`, `_values`); the replay fixtures
  `tests/fixtures/spike_s6/` are ORC's too.
- Rules: the import allow-list stays exactly as today: from outside the oracle only
  `bms_core.requirements.in_range` (`test_oracle_poc_replay.py`: AST allow-list, 25 escape attempts, a fresh-interpreter
  load check). The oracle receives only `oracle_view` rows, logs, engine facts (the cell facts are those the kernel
  wrote, never a plugin's) and the pack and stimulus sections, never DUT configuration (today
  `tier_b.run_plant_envelope` passes the whole job: DEBT-04).
- After the demo: helpers that other modules use become public names without any change of behaviour (for example
  `plant_validity._charge_fraction` -> `derived_group_soc`).
- Tests and gates: `test_oracle_poc_replay`, `test_fail_safe_check`, `test_reference_model`, `test_applicability`,
  `test_plant_validity_gate`, `test_safety_reaction_budget`. Any change keeps the check order, ids and reason text;
  G-RJ, G-A, G-CL with re-judging.

#### M17 JDG: judging composition (lead, platform, L4)
- Responsibility: per tier, turn (scenario, requirement set, run folder or log) into an ordered list of checks and a
  verdict: requirement usability, applicability and slicing to the leading part of the run, dispatch by requirement
  kind, the reference trace, the plant validity gate, the hazard-limit rows (when given), the designed-outcome
  reconcile. It reads files and never runs anything.
- Today: in `evidence/suite.py` the names `trace_checks`, `reconcile`, `DESIGNED_INCONCLUSIVE`,
  `DESIGNED_INCONCLUSIVE_KEPT`, `designed_outcome_met`, `dut_problem_check`, `DUT_CHECK_ID`, `actuator_view`, plus the
  judging half of RUN's `evaluate_scenario` (a split entry); in `tier_b.py` the names `judge_tier_b`,
  `judge_tier_b_full`, `_leading_part`, `run_plant_envelope`, `scenario_conditions`, `run_conditions_b`,
  `hazard_limit_checks`, `HAZARD_LIMIT_ROWS`. The validity gate takes `cell_validity`, `cell_capacity_ah` and
  `cell_stage` only from the kernel-written result.json fields.
- Target: `bms_core/judge/` (tier_a, tier_b, policy, files, a kind registry); `tier_b.judge_tier_b_full` stays as an
  alias, because it is the re-judge seam of the anchor tests.
- Data-flow fix (DEBT-04): `run_plant_envelope` (`tier_b.py` l.147-163) passes only `job["pack"]` and
  `job["stimulus"]` to `oracle.plant_validity.evaluate_plant_validity`; today it passes the whole job.json, DUT
  thresholds and delays included (l.160).
- May depend on: CON, REQ, ORC, SCN. Never DUT, LOOP, the adapters or SAF code (setting rows arrive as data).
- Tests and gates: G-RJ, `test_traceability`, `test_plant_validity_gate`, `test_failure_semantics`,
  `test_safety_suite_integration`; `compare_closed_loop.py --rejudge` over the 24 baseline folders.

#### M18 SAF: functional-safety rules (lead, platform, L6; VOCAB on L0)
- Responsibility: the safety concept (`requirements/safety/SC-M50T-3S4P-V0.yaml`, schema
  `bms-sils/safety_concept/0.3`); static rules BIND, SR-01..SR-13 and SR-15 (`bms_core/safety.py`); the roll-up with
  SR-14 and the four status words (`safety_rollup.py`); the D-20 settings (`settings.py`: resolution, envelopes,
  abnormal settings, effective requirement sets, DUT configurations, CHK-SETTING-ENVELOPE rows, the settings record
  `bms-sils/settings/1`, `closed_loop_problems`); `recommend.py` (tier-1 recommended values, imported only by
  `settings.py`); VOCAB (`safety_vocab.py`: status words, disclaimers, `find_forbidden`).
- Integration today: library and tests only. `run_suite` and `run_tier_b` accept settings, setting checks, profile and
  provenance as optional arguments; the CLI and the UI pass none; no command, page or report section calls
  `settings.prepare`, `safety.static_rules` or `safety_rollup.rollup`.
- Target: the same file paths. A package `bms_core/safety/` cannot sit next to the module `bms_core/safety.py`, and
  tests read `bms_core/safety.py`, `safety_rollup.py` and `oracle/safety_checks.py` by path
  (`test_safety_rules.py` l.464, `test_safety_rollup.py` l.519, `test_safety_reaction_budget.py` l.470), so SAF keeps
  its files. The run-preparation names of `settings.py` (`prepare`, `generated_specs`, `tier2_specs`, `tier2_pass`)
  are RUN's and move to `bms_core/runners/prepare.py`; their only callers today are tests, which move in the same pull
  request, and `settings.py` keeps no re-export, because SAF must not import RUN (DEBT-06); `safety_rollup` uses
  `evidence.trace` instead of its copies (DEBT-09); a roll-up section in the report after the demo; fault-injection
  credit from the faults a run actually had (decision ARCH-18; today `safety_rollup._methods` credits by the family names
  SENS and FS); SR-14 also reports one evidence key that was run on several pack identities (information, as it
  does for several DUT builds today: `safety_rollup.py:read_evidence`, `_suite_dut`).
- May depend on: CON, VOCAB, REQ, DCFG, SCN (`NOMINAL`), EVD (trace readers), the oracle's `CheckResult` and verdict
  constants (an explicit name list). Never ORC internals, LOOP or PACK; the oracle never imports SAF.
- Rules: findings never change a verdict or an exit code; a change of approved content needs a new D-12 approval
  (`tools/safety/apply_approvals.py`).
- Tests and gates: `test_safety_data`, `test_safety_guardrails`, `test_safety_rollup`, `test_safety_rules`,
  `test_safety_suite_integration`, `test_safety_tier_a`, `test_safety_vocab`, `test_safety_reaction_budget`,
  `test_settings`, `test_evidence_map`, `test_loader_v11`, `test_schema_v11`, `test_compare_suites`; G-HASH.

#### M19 EVD: evidence and result recording (lead, platform, L5)
- Responsibility: run-folder ids; run records (one writer for both tiers, today's two shapes kept); suite results (one
  builder for both tiers); per-requirement traceability; the kill matrix; comparison tools; frozen snapshots and
  fixtures (re-judge fixtures, the closed-loop baseline); the evidence key; one exit-code policy.
- Today: `run_ids.py`; `evidence/suite.py` as default owner (`ScenarioResult`, `SuiteResult.to_dict`/`save`,
  `setting_pseudo_results`, `provenance_block`, `run_record_blocks`, `record_exit_checks`, `calibration_profile`,
  `latest_suite_file` and the settings constants); `evidence/trace.py`; `evidence/kill_matrix.py` (`to_markdown`,
  `discover_mutants`; `run_kill_matrix` is RUN's); `evidence/__init__.py`; `cli.py:exit_code`, `_suite_exit_code`,
  `_git_commit`; `tier_b.py:_sha_files`, `_json_sha`; the record-writing parts of RUN's `cli.py:cmd_run`,
  `cmd_suite_b` and `tier_b.py:run_tier_b` (split entries; the Tier A signals.csv writer `cli.py:_write_signals_csv`
  is DUT's, R8); `tools/regression/compare_suites.py`; `evidence/<date>/`; `tests/fixtures/rejudge/`;
  `reports/kill_matrix.*`.
- Exit policy today: `cli.py:exit_code` and `_suite_exit_code` (0 no FAIL, 1 FAIL, 2 usage error, 3 DUT problem, a
  FAIL wins over 3) read `results.checks` only; `evidence.suite.record_exit_checks`, which adds the setting and hazard
  rows, has no caller. An engine error that is not a DUT problem (CHK-ENGINE SIMULATION_ERROR) and a scenario the loop
  cannot build (CHK-SCENARIO SCENARIO_INVALID) end with exit 0, except that `run-b` returns 2 for SCENARIO_INVALID
  (`cli.py` l.557-559) and `suite-b` does not (l.516-520). From S3d a contract or plug-in mismatch has its own check
  (CHK-PACK) and exit 2 in both (C05, section 3.1).
- Target: `bms_core/evidence/` (records, suites, trace (pure), kill_matrix (rendering), store, policy) with a lazy
  `__init__` (DEBT-02); `tests/fixtures/closed_loop_baseline/` (S1). The S1 comparison tool
  `tools/regression/compare_closed_loop.py` re-judges through JDG and is therefore a RUN tool; `compare_suites.py`
  stays EVD (standard library only).
- May depend on: CON, VOCAB, REQ, the oracle names `CheckResult`, `PASS`, `FAIL`, `INCONCLUSIVE` and `aggregate` (the
  traceability rule aggregates with the oracle's `aggregate`, `evidence/trace.py` l.38).
- Tests and gates: `OLD_RECORD_KEYS` and `OLD_RECORD_RESULTS_KEYS` (`test_safety_suite_integration`),
  `test_traceability`, `test_run_ids`, `test_compare_suites`, `test_generated_suite`, `test_safety_guardrails` (the
  611-file manifest of `evidence/2026-11-06`); `compare_suites` exit 0 against the recorded suites.

#### M20 RPT: report (lead, platform, L7)
- Today: `bms_core/report/render.py` (`build_report`, `plot_run` with the derived group-SOC panel, `reqset_context`,
  `plant_validity_context`, `identification_context`, `_limitations`, `_traceability`, `_counted_by_suite`,
  `coverage_rows`), `templates/report.html.j2`, `docs/standards_evidence_map.yaml`.
- Target: public oracle helpers only (DEBT-03); a result.json reader from CON instead of `bms_core.adapters`
  (DEBT-16); a section registry; limitation lines that depend on the run's pack facts (the "fixed temperature, no
  thermal model" line only when no thermal pack ran); pack identity and the override flag in run sections (S8).
- Tests and gates: `test_report`; G-REP.

#### M21 RUN: runners and orchestration (lead, platform, L8)
- Responsibility: thin wiring of the modules into runs: a Tier A scenario and suite; a Tier B job and suite (one loop
  for CLI and UI); the job queue; run preparation, the one place that composes what both CLI and UI need; driving the
  kill matrix; the tools that run and judge (`tools/regression/compare_closed_loop.py` from S1, the kit driver
  `tools/plugins/check_pack_plugin.py` and the import tool `tools/plugins/import_pack.py` from S2b/S3).
- Today: `tier_b.py` (default owner; `run_tier_b` does job, pre-flight, MATLAB, judging and record in one function);
  `evidence/suite.py:evaluate_scenario`, `run_suite`; `cli.py:cmd_run`, `cmd_suite`, `cmd_suite_b` (the only Tier B
  suite loop; its run folders always go to `ROOT/runs`, whatever `--out` says), `cmd_run_b`, `cmd_mutants`,
  `_tier_b_inputs`, `_declared_conditions`; `app/streamlit_app.py:JobRunner`, `get_runner`, `_closed_loop_spec`
  (replaces each queued closed-loop scenario's whole pack with page 1's pack), `_requirement_gaps`, `_blocked_text`,
  `_matlab_status`, `_run_conditions`, `_run_tier_a`; `evidence/kill_matrix.py:run_kill_matrix`;
  `settings.py:prepare`, `generated_specs`, `tier2_specs`, `tier2_pass`.
- Target: `bms_core/runners/` (tier_a, tier_b, queue, prepare); the aliases `tier_b.run_tier_b` and
  `evidence.run_suite` stay, because tests monkeypatch `bms_core.tier_b.run_tier_b` (four app tests and
  `test_run_ids`).
- Public API:
  - `prepare_run(reqset, pack_form, dut_choice, *, settings_entries=None, families=None, scenarios=())` -> {`pack`
    (the job pack section: PHOST configuration plus INIT initial state, validated), `dut_params` and
    `dut_params_source` (one source per run, M15), `settings` (the records and CHK-SETTING-ENVELOPE rows when a table
    is given), `generated` (GEN's selection rule for the tier), `start_inputs` (the four DUT inputs at tick 0 per
    closed-loop job: INIT plant-side values, the stimulus temperature override, faults active at tick 0, the MinMax
    rule), `blocked` (reasons per tier and run kind: requirement gaps, settings problems, `closed_loop_problems`,
    missing MATLAB or DUT)};
  - `derive_scenario(spec, overrides) -> ScenarioSpec` (decision ARCH-19: a changed pack, initial state or fault set
    makes a new scenario with its own id and hash, recorded as derived from the original);
  - `run_tier_a_suite`, `run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, plugin=None, ...)` (today's signature
    plus an optional plugin selection only), `run_tier_b_suite`, `JobQueue.submit/cancel/jobs`.
- Seams kept while moving code (S6, S8): moved code reaches `bms_core.adapters`, `bms_core.tier_b`,
  `bms_core.run_ids` and `cli.ROOT` through the old module attribute at call time (as `run_tier_b` does today with its
  in-function import of the adapters, `tier_b.py` l.593), or the tests move to the new seam in the same pull request;
  every fake asserts that it was called, and tests that patch `ROOT` assert that the real `runs/` is untouched.
- May depend on: the public API of every lower module. Only CLI, UI and the tools import RUN.
- Tests and gates: `test_failure_semantics`, `test_generated_suite`, `test_safety_suite_integration`,
  `test_app_smoke`, `test_run_ids`; G-A, G-RJ, G-CL.

#### M22 CLI: command line (lead, platform, L9)
- Today: `bms_core/cli.py` (861 lines) and `__main__.py`; besides commands it holds the Tier A record writer, the
  Tier B suite loop, its own MATLAB `Popen` loop in `cmd_coverage` and the harness-name rule in
  `harness_cache_status` (DEBT-08).
- Target: argument parsing, printing and one exit policy only; every run goes through RUN's `prepare_run` and
  runners, so a CLI run and a UI run of the same inputs prepare the same job; `cmd_coverage` uses the LOOP adapters;
  new flags `--pack-plugin` and `--pack-dir` (development override); healthcheck rows for the pack identity,
  `plugins.lock.json`, cached harnesses whose identity no longer matches the code, and the shared MATLAB session's
  `which('bms_engine.run_job')`.
- Tests and gates: `test_failure_semantics` (exit codes), `test_healthcheck`.

#### M23 UI: Streamlit app (lead, platform, L9)
- Today: `app/streamlit_app.py` (1907 lines at `b6c25e8`, one file) holds pack building and overlay, the DUT state
  machine, firmware intake, fault validation, DUT-configuration sync, run blocking and the job queue (DEBT-07; the
  names and their owners are listed in Appendix A).
- Target: a thin client that composes nothing. `app/streamlit_app.py` stays the entry file that the six AppTest-based
  test files load (`AppTest.from_file`) and dispatches to one file per page next to it; domain logic moves out (pack
  building to PHOST and INIT, fault rules to FLT, firmware intake to DUT, the queue, run blocking and every
  composition to RUN's `prepare_run`, `derive_scenario` and `JobQueue`); the UI imports only RUN, CON, VOCAB, RPT and
  listed read-only or validation names of REQ, CELL, SCN, PHOST, INIT, FLT and ORC (Appendix A). Page 1 shows the
  pack plugin and a form generated from its manifest (new widget keys; the labels pinned by `test_app_smoke` stay);
  page 4 also offers `scenarios/generated_b` (G16); page 5 never replaces a scenario's pack silently, it makes a
  derived scenario with its own id and hash (decision ARCH-19); pages 6 and 7 show the pack identity, the override flag
  and the source of the DUT parameters.
- Tests and gates: `test_app_smoke`, `test_app_firmware`, `test_app_faults`, `test_app_network`,
  `test_app_initial_soc` and `test_app_reqset_list` (both committed with S0).

## 3 Contracts

### 3.1 Conventions

- Each contract has an id `bms-sils/<name>/<major.minor>` and lives in `contracts/<name>/<version>/` (README with a
  Korean summary, a JSON Schema where the data is JSON or YAML, CHANGELOG). Tests validate real files against it.
- The producer owns a contract. The plant port is the exception: its consumer (LOOP, the lead) owns it, because it
  states what the loop needs.
- Minor version = new optional fields that mean nothing when absent; a file uses a minor version only when it uses one
  of its features, so today's files keep their bytes. Major version = anything else; it needs a team-lead decision,
  and producer and consumers change in one platform pull request (plus a pack release when the pack side changes).
- Readers accept every older minor version and refuse an unknown major version with an English message before MATLAB
  starts. Today this does not hold yet (DEBT-14): `ScenarioSpec.from_dict` drops unknown top-level keys,
  `scenario_to_job` passes unknown pack and stimulus keys through (l.91-100) and `run_job.m` ignores them, and an error
  found inside MATLAB ends as CHK-ENGINE SIMULATION_ERROR with exit 0. From S3d (Python, before MATLAB) every job/1
  section has a closed key set and an unknown or misspelt key is refused, whether or not the job carries the schema
  key; all 23 Tier B scenario files of the repository and the baseline use only known keys, so none changes. A
  contract or plug-in mismatch gets its own check CHK-PACK with the reason codes PACK_CONTRACT and CONTRACT_VERSION
  (`contracts/check_registry.yaml`); the plant-port code (from S3a) raises its errors in MATLAB with identifiers
  `bms_engine:plantPort:*` and the `error_class` `pack_contract`, which RUN maps to CHK-PACK; `run-b` and `suite-b`
  exit with 2 for them, and the
  conformance kit fails on them. result.json and the run record carry the job contract version. From then on nothing
  is dropped or ignored silently.
- A new optional scenario field is left out of `ScenarioSpec.to_dict` while it holds its default, so evidence keys do
  not move.
- Count: 25 contracts are today's formats, given an id and a written spec; 7 are new, plus one pack-owned data format
  that appears only with a thermal model.

### 3.2 Contract table

| ID | contract | version | producer | consumers | schema / spec location | status |
|---|---|---|---|---|---|---|
| C01 | requirement set | `bms-sils/requirement_set/1.1` | REQ (lead) | ORC (`oracle_view` rows only), GEN, DCFG, SAF, JDG, RPT, UI | `requirements/schema/requirement_set.schema.json` | reused |
| C02 | safety concept | `bms-sils/safety_concept/0.3` | lead | SAF, REQ loader | `requirements/schema/safety_concept.schema.json` | reused |
| C03 | plant files and cell struct | the files carry no format key; their layout is that of identification model v2 (`docs/identification_m50t.md`); S1 names it `bms-sils/plant-file/1` | CELL | PACK (through the kernel), GEN, INIT, RPT, UI; JDG through the kernel-written result.json `cell_validity` | today `m50t_cell_params.m`, `docs/identification_m50t.md` -> `contracts/plant_file/1/` (S1) | reused |
| C04 | scenario (ScenarioSpec YAML) and evidence key | scenario's own `version`; key (reqset id, scenario id, sha256) | SCN, GEN, UI | RUN, LOOP, JDG, EVD, SAF | `bms_core/scenarios.py` -> `contracts/scenario/1/` (S1) | reused |
| C05 | job | `bms-sils/job/1` (+1.1 additive) | LOOP | `run_job.m`, PACK (through the kernel), ORC (pack and stimulus as declared conditions), RPT, EVD | `run_job.m` header + `tier_b.scenario_to_job` -> `contracts/job/1/` (S1) | reused + additive |
| C06 | pack-configuration partition of `job.pack` | part of C05 | PHOST | LOOP, PACK, ORC (`unequal_cells`, ns/np in applicability) | `contracts/job/1/` | reused keys, partition named |
| C07 | initial-state partition of `job.pack` | part of C05 | INIT | PACK, ORC (applicability SOC, validity gate), RPT, SAF | `contracts/job/1/` + `contracts/testvectors/initial_state_shapes.json` | reused keys, partition named |
| C08 | stimulus | part of C04/C05 | SCN | LOOP, DUT (Tier A), ORC (`hold_schedule`) | `contracts/job/1/`, `contracts/scenario/1/` | reused |
| C09 | fault (scenario form and engine form) | 1 (+2 additive later) | SCN, GEN, UI | FLT (translation), LOOP (injector), DUT (Tier A), RPT, SAF | `contracts/fault/1/` + `contracts/testvectors/faults.json` | reused |
| C10 | DUT interface v2 | v2 | lead | DUT, LOOP (C Caller), ORC (slot order, mask bits) | `dut/interface/bms_dut_v2.h`, `docs/dut_interface.md` | reused |
| C11 | DUT descriptor | 1 | DUT (`describe_folder`), UI | DUT, LOOP | `contracts/dut_descriptor/1/` | reused |
| C12 | DUT parameters | 1 | DCFG, SAF (`settings.dut_configs`) | DUT (Tier A), LOOP (`job.dut.params`); never ORC | `contracts/dut_params/1/` | reused |
| C13 | DUT build record | `bms_sils.dut_build_record/1` | DUT | DUT, EVD, UI | `bms_core/dut_build.py` | reused |
| C14 | signals.csv | 1 | LOOP (Tier B), DUT Tier A runner (Tier A) | ORC (`SignalLog.from_csv`, by column name), RPT, compare tools | `contracts/signals_csv/1/` | reused, unchanged (the two producers differ, section 3.3) |
| C15 | plant.csv | 1 (+1.1 columns) | LOOP (base columns and declared pack outputs) | ORC (`physical`, `plant_validity`, `safety_checks`), JDG, RPT | `contracts/plant_csv/1/` | reused + additive |
| C16 | result.json | 1 (+1.1 blocks) | LOOP (every key, the cell facts included), plus the pack's own `plant` block from `facts()` | JDG (the kernel-written validity facts), EVD (engine section), RPT, UI, `adapters.normalise_engine_notes`, `classify_engine_error` | `contracts/result_json/1/` | reused + additive |
| C17 | CheckResult, check ids, reason codes | 1 | ORC, JDG, RUN, SAF | EVD, RPT, SAF, compare tools | `bms_core/oracle/checks.py` + new `contracts/check_registry.yaml` | reused |
| C18 | run conditions and applicability record | 1 | ORC (internal API) | run record `results.applicability` | `bms_core/oracle/applicability.py` | reused |
| C19 | run_record.json | Tier A shape and Tier B shape | EVD | SAF (`read_evidence`), RPT, UI, compare tools | key sets pinned in `test_safety_suite_integration` | reused |
| C20 | suite_result.json and .jsonl | 1 | EVD (today the .jsonl lines are written by `cli.py:cmd_suite` and `cmd_suite_b` with different fields) | SAF, RPT, UI, compare tools | `bms_core/evidence/suite.py` | reused |
| C21 | D-20 settings record | `bms-sils/settings/1` (effective sets FORMAT settings-1.3, `settings.py` l.133) | SAF | RUN, EVD, RPT | `bms_core/settings.py` | reused |
| C22 | safety evidence | `bms-sils/safety-evidence/1` | SAF | RPT | `bms_core/safety_rollup.py` | reused |
| C23 | kill matrix | 1 | EVD | RPT | `reports/kill_matrix.json` | reused |
| C24 | compare reports | `bms-sils/compare-suites/1`; `compare-closed-loop/1` (same exit codes 0/1/2; both list the pack identity of each side) | `compare_suites.py` (EVD), `compare_closed_loop.py` (RUN tool) | gates, lead | `tools/regression/` | reused (+1 tool) |
| C25 | harness identity and workspace-variable list | builder 0.4.0 | LOOP | healthcheck, tests, result.json `harness` | `build_harness.m` header and signature (l.127-131) | reused (+pack identity from S3) |
| C26 | plant port | `bms-sils/plant-port/1.0` | the lead (spec); implemented by PACK | LOOP | `contracts/plant_port/1.0/` | new |
| C27 | pack-plugin manifest | `bms-sils/pack-plugin/1` | PACK | PHOST, LOOP, UI, RPT | `contracts/pack_plugin/1/` | new |
| C28 | layout header | `bms-sils/layout/1` | LAYOUT | PACK (body), PHOST (pre-flight), UI preview, RPT; never ORC | `contracts/layout/1/` | new |
| C29 | plugins lock | `bms-sils/plugins-lock/1` (`plugins.lock.json`, platform root; owned by PHOST) | the import tool (RUN tool) | PHOST registry, LOOP, healthcheck, pytest lock check | `contracts/plugins_lock/1/` | new |
| C30 | platform lock | `bms-sils/platform-lock/1` (`platform.lock`, pack repo root) | Claude in the pack repo, on the lead's instruction | `tools/pack_check.ps1` | `contracts/platform_lock/1/` | new |
| C31 | pack conformance report | `bms-sils/pack-conformance/1` | the kit (PHOST MATLAB levels, run by the RUN tool `check_pack_plugin.py`) | import gate, release notes, lead | `contracts/pack_conformance/1/` | new |
| C32 | module map | `bms-sils/modules/1` (`contracts/modules.yaml`) | lead | `test_module_boundaries.py`, both CLAUDE.md files | `contracts/modules/1/` | new |
| C33 | thermal parameters (only with a thermal pack) | `bms-sils/thermal-params/1` | PACK (teammate) | its own plugin; `thermal_validity` echoed into the `plant` block, used by the judge only for a release imported after the lead's review, never from an override run | pack repo `plugins/<id>/data/thermal/` | new, later |

### 3.3 Fields of the reused contracts that this design relies on

- C01 requirement set (corrected against the schema): the YAML has two top-level sections. `reqset` holds `id`,
  `version`, `ts_s`, `cell`, `sign_convention`, `note`, `defaults` (`latency_ticks`, `threshold_abs_tierA`,
  `threshold_abs_tierB`), `approvals` (set-level D-12 entries: `by`, `role`, `date`, `scope`, `reqset_version`,
  `content_sha256`, `decision`), `derived_from` and `safety_concept`; there is no `tier` key. `requirements[]` rows
  hold `id`, `title`, `channel`, `kind` (`trip`, `recovery`, `fet`, `fail_safe`, `outcome`, `actuator`,
  `no_false_trip`), `condition` {`signal`, `operator`, `threshold`}, `qualification`, `tolerance`, `recovery`,
  `expected_outputs`, `applicability` {`temperature_c`, `ns`, `np`, `soc`, `current_a`, `tiers`}, `status`,
  `rationale`, `verification_methods`, `formula`, `bound`, `delay_ticks`, `residual_current_a`, `reaction_budget`,
  `copied_from`, `mission`. In Python the `reqset` section is `RequirementSet.meta`.
- C04 scenario: `id`, `tier`, `verifies`, `expect` (`trip`, `no_trip`, `trip_latched`, `trip_if_observable`,
  `cycles`, `fail_safe`, `no_fail_safe`, `bound_holds`, `out_of_validity`), `segments`, `faults`, `generator`
  {`family`, `variant`, `seed`, `generator_version`, `plant`?}, `title`, `notes`, `version`, `pack`, `stimulus`. The
  SHA-256 is taken over `json.dumps(to_dict, sort_keys=True)`, with an empty `pack` and `stimulus` left out
  (`scenarios.py:ScenarioSpec.to_dict`, `sha256`). The evidence key is (requirement set id, scenario id, scenario
  SHA-256), used by `safety_rollup` (SR-14), `tools/regression/compare_suites.py` and the report's run matching. The
  pack identity is run information next to the key, not part of it (decision ARCH-12).
- C05 job/1 as written today by `tier_b.scenario_to_job`: `id`; `pack` {`ns`, `np`, `cell_stage`, `initial_soc`,
  `temperature_c`, `deviation` {`capacity_pct`, `r0_pct`, `ocv_pct`, `rc_pct`, `tau_pct`},
  `initial_hysteresis_state`?, `cell_file`?}; `dut` {`entry`, `sources`, `include_dirs`, `params` {`thresholds[12]`,
  `delays[12]`}}; `stimulus` {`ts_s`, `stop_time_s`, `mode` plant | synthetic, `request` {`t`, `i_a`}, `synthetic`
  {`t`, `vmax`, `vmin`, `i`, `temp`}, `temperature` {`t`, `c`}}; `faults[]` {`signal` vmax | vmin | i | temp, `type`
  offset | frozen | nan_dropout | quantize | noise, `t0_s`, `t1_s`, `value` | `step` | `sigma`, `seed`}; `sim`
  {`coverage`}.
- C05 job/1.1 additions, each written only when used:
  - `schema: "bms-sils/job/1.1"` (present only when any 1.1 key is present);
  - `pack.plugin` {`id`, `version`} (absent = the reference plugin `m50t_rc2h`);
  - `pack.options` {...}: plugin-defined, validated against the manifest; options marked structural enter the
    structural SHA-256 (cell spacing, layout {`file`, `sha256`}, thermal model);
  - `pack.initial_temperature_c` (scalar or Ns x Np; absent = `pack.temperature_c`; with a thermal pack only);
  - `stimulus.ambient` {`t`, `c`} (a plant boundary condition; absent = constant `pack.temperature_c`);
  - `sensing` {`temperature_source`: `stimulus` | `pack_max` | `pack_min` | `sensor:<id>`} (after decision ARCH-15);
  - `pack_source` {`root`, `plugin`, `version`, `tree_sha256`, `override: true`}: only for a local override;
  - `faults[].target` (`sensor` by default, later `actuator` or `plant:<name>`) and the fault types of fault/2.
  The Python key check of S3d refuses unknown keys in every section of job/1 and 1.1 before MATLAB; under 1.1
  `run_job` also refuses unknown keys and echoes what it applied into result.json (`plant.applied`); a 1.1 section
  that the engine or the plugin cannot honour is refused before MATLAB (CHK-PACK), never ignored. An older platform
  tag without the key check (the demo tag, for example) would still ignore 1.1 keys, so the teammate's platform clone
  always pins a tag that has the plant port and the check (C30), and the import gate runs on the current platform.
- C06/C07 partitions: today's `job.pack` mixes configuration (`ns`, `np`, `cell_stage`, `cell_file`, `deviation`),
  initial state (`initial_soc`, `initial_hysteresis_state`) and an operating condition (`temperature_c`, which today
  is the plant temperature, the default DUT temperature, the applicability temperature and, through the UI, the DUT
  calibration region). The keys and their bytes stay; PHOST owns the configuration keys and INIT the initial-state
  keys. `temperature_c` stays in the initial-state partition: without a thermal model it is the fixed cell
  temperature, with one it is the default initial and ambient temperature.
- C14 signals.csv (unchanged): `t` on k x `ts_s`; `max_group_voltage_v`, `min_group_voltage_v`, `pack_current_a`,
  `temperature_c`; `status`; `trip_cov` .. `trip_ut`; `charge_enable`; `discharge_enable`; `fault_mask`; `count_cov`
  .. `count_ut`. The two producers differ in three ways that consumers must keep accepting:
  - Tier B (`run_job.m` l.240-260, MATLAB `writetable`): the input columns are doubles tapped after the injector and
    before the float32 cast (the DUT receives them rounded to float32);
  - Tier A (`cli.py:_write_signals_csv` l.127-136 from `dll_runner.py:run_sequence`): the input columns are the
    float32-rounded inputs (l.505) written with `repr`, integers with `str`;
  - Tier A with a v1 DUT: only the columns the DUT has (three inputs, no `temperature_c`; four channels, no `trip_ot`,
    `trip_ut`, `count_ot`, `count_ut`).
  No plugin changes this file.
- C15 plant.csv: `t` (solver times), `v_group_1` .. `v_group_<Ns>`, `i_pack_a` (+charge, interpolated linearly onto
  the `v_group` times), `i_cmd_a` (the gated command, "previous" interpolation) (`run_job.m` l.262-273). From 1.1 the
  kernel may add columns for declared pack outputs, on the same time base and numeric only, with the reserved prefixes
  `temp_cell_<k>_<j>_c`, `soc_cell_<k>_<j>`, `i_cell_<k>_<j>_a` and `temp_amb_c`. No new name may start with
  `v_group_`, because `oracle/physical.py:evaluate_outcome_bound` and `report/render.py:plot_run` select columns by
  that prefix. Runs without the new columns re-judge unchanged. The kernel is the only writer of plant.csv.
- C16 result.json: today's keys, all written by `run_job.m` (l.63-331): `job_id`, `engine_status`, `error`,
  `error_class`, `error_reason`, `dut`, `harness`, `harness_built`, `model`, `model_file`, `model_sha256`,
  `cell_stage`, `cell_source`, `cell_source_citation`, `cell_capacity_ah`, `cell_has_rc`, `cell_n_rc`,
  `cell_hysteresis_model`, `cell_file`, `cell_file_sha256`, `cell_validity`, `pack_library`, `coverage`, `ticks`,
  `ts_s`, `stop_time_s`, `solver`, `sim_wall_s`, `wall_s`, `env`, `artifacts`; only when they apply: `warnings`,
  `pack_initial_hysteresis_state_ignored`, `error_identifier`, `error_report`, `error_compiler_line` (each of the 24
  baseline results holds the 31 keys listed first: coverage on, a stage file loaded; `cell_file`, `cell_file_sha256`,
  `cell_source_citation`, `cell_validity` and `coverage` are also written only when they apply). The kernel keeps
  writing every one of them; the `cell_*` keys come from the cell struct the kernel loaded and are the only cell facts
  the judge reads. From S3: `plant` {`plugin`
  {`id`, `version`, `contract`, `tree_sha256`, `source` released | override, `commit`, `dirty`}, `library`,
  `structural_sha256`, `applied` {thermal, layout, initial_temperature, ambient}, `thermal_validity`, `layout_sha256`,
  `warnings`}, filled by the plugin's `facts()` and the kernel (the kernel refuses any other key from `facts()`), and
  `loop` {`builder_version`, `builder_sha256`, `sensing`, `injector`, `actuator`, `dut_port` versions,
  `job_contract`}. MATLAB never writes a verdict.
- C19 run_record.json: top-level keys pinned by `OLD_RECORD_KEYS` = {run_id, created_utc, tier, scenario, reqset,
  dut, engine, harness, results, artifacts} and `OLD_RECORD_RESULTS_KEYS` = {verdict, basis, checks, plant_envelope,
  designed_outcome_met, applicability}; the pack identity travels inside `engine` (the result.json copy) and
  `scenario.pack` (the job copy), so no new top-level key appears unless its input is given.

### 3.4 Fields of the new contracts

**C26 plant port `bms-sils/plant-port/1.0`** (MATLAB package `+bms_pack_<id>`)
- `m = manifest()`: the content of `manifest.json` (C27).
- `b = build(sys, ns, np, cfg, cell0, lib_dir, structural_sha256)`: adds blocks only below `sys`, the parent the
  kernel gives (`<model>/Pack` from step S3b; the model root in the intermediate step S3a, for the reference plugin
  only); returns {`library`, `blocks` (every block it created), `ports` {`in_i_cmd_a`, `out_v_group_v`,
  `out_i_pack_a`, and the optional ones}}. `structural_sha256` is computed once by PHOST from the manifest's
  structural options and the layout SHA-256; the plugin uses it in its library name and records it in the library
  sidecar, and the kernel asserts that the sidecar matches before it reuses a library or a cached harness. `cell0` is
  the built-in S0 cell struct the library is created with today (`build_harness.m:build_harness` l.123). `lib_dir` is
  the kernel's library folder (today `engine/harness/lib`, which `build_pack_library.m` l.31 finds through
  `bms_engine.repo_root`); the kernel, not the plugin, puts it on the MATLAB path, so plugin code needs no `bms_engine`
  call.
- `d = defaults(ns, np)`: name/value pairs for the model-workspace defaults of every variable it uses.
- `v = variables(cfg, init, cell, ns, np, tgrid)`: name/value pairs that the kernel sets with
  `SimulationInput.setVariable`; every name lies in the manifest namespace.
- `f = facts(cfg, cell, init)`: the plugin's part of the `plant` block of result.json (applied features, inputs it
  ignored, warnings, `thermal_validity`). It never returns `cell_*` or any other top-level key; the kernel refuses
  them, because the validity gate reads the cell facts and those must come from the cell struct the kernel loaded.
- Ports: In1 `i_cmd_a` (double scalar, A, +charge = into the pack's + terminal, held at the tick rate); Out1
  `v_group_v` (1 x Ns double, V, continuous; element k = terminal voltage of series group k, group 1 at the + terminal,
  measured at the AFE sense points); Out2 `i_pack_a` (double, A, +charge = into group 1, continuous). Optional: Out3
  `temp_cell_c` (1 x Ns*Np, degC, index (k-1)*Np + j), Out4 `soc_cell` (1 x Ns*Np), Out5 `i_cell_a` (1 x Ns*Np); In2
  `t_ambient_c` (scalar degC, tick rate).
- Rules: the pack current equals the command (ideal current imposition, which REQ-ACT-DELAY-01, CHK-PHYS-CUTOFF,
  CHK-PHYS-RESUME and CHK-REACTION-BUDGET assume); no algebraic loop; deterministic (two runs byte-identical); blocks
  only below `sys`; variables only in the manifest namespace and never `temp_ts`, `i_request_ts`, `use_plant`,
  `syn_*`, `inj_*`, `dut_*`, `log_*`, `ts_s`, `stop_time_s`; no model-level settings (solver, `MaxStep`,
  `ZeroCrossControl` are the kernel's; a plugin may only declare needs); no `set_param` at run time; package and
  library names unique per plugin and per generated structure; cell parameters only from the struct handed in; an
  input the plugin cannot honour gives a flag and a warning in `facts`, never silence (as
  `pack_initial_hysteresis_state_ignored` does today).
- Reference plugin `m50t_rc2h` 1.0.0: keeps today's variable names (`cell_*`, `sim_temperature_k`, `pack_soc_<k>`,
  `pack_hyst_<k>`, `pack_dev_{cap,r0,ocv,rc,tau}_<k>`) as an explicit name list instead of a prefix, and today's library
  name.

**C27 pack-plugin manifest `bms-sils/pack-plugin/1`** (`plugins/<id>/manifest.json`)
- `schema`, `id`, `version` (semantic: patch = no output changes; minor = new optional capability or option, today's
  behaviour when absent; major = a contract change or an electrical change), `contract` (plant-port version),
  `package`, `library_prefix`, `var_namespace` (prefix, or the explicit list of the reference plugin), `cell`
  ("LG INR21700-M50T", fixed), `electrical_change` (bool, against the previous release), `capabilities` {`thermal`,
  `layout`, `ambient_input`, `initial_temperature`, `per_cell_outputs`, `plant_faults`}, `options` {name: {`type`
  number | integer | enum | bool | file, `unit`, `min`, `max`, `values`, `default`, `structural` bool, `label`,
  `help`}}, `outputs`, `sensing_node` (where `v_group_v` is measured; must be declared when the plugin adds resistance
  between cells and the sense points, decision ARCH-20), `parameter_files` [{`path`, `sha256`, `provenance` {`source`,
  `citation`, `licence`, `method`}}] (every data file the plugin reads; the licence must allow use and redistribution
  in the private platform repository with attribution, as the CC BY 4.0 datasets of `docs/data_manifest.yaml` do),
  `thermal_validity` (or null), `tested_sizes` [{`ns`, `np`, `sim_s_per_s`}], `files` [{`path`, `sha256`}],
  `source` {`repo`, `tag`, `commit`}.

**C28 layout header `bms-sils/layout/1`** (`layouts/*.layout.json`)
- `schema`, `ns`, `np`, `units` (mm), `cells` [{`k`, `j`, `id`, `x_mm`, `y_mm`, `rotation_deg`?}] with every (k, j)
  exactly once (k = series group = `v_group_k`; j = the column of the `initial_soc` and deviation rows), `sensors`
  [{`id`, `kind` temperature | voltage, `at`}], and `plugin` {...} (the body, private to the pack). Identity: the
  SHA-256 of the file bytes, referenced as `pack.options.layout` {`file`, `sha256`}. The platform reads only the
  header; the oracle never reads the file.

**C29 plugins lock `bms-sils/plugins-lock/1`** (`plugins.lock.json`, platform root)
- `schema`, `default` (`m50t_rc2h` until decision ARCH-10 changes it), `plugins` [{`id`, `version`, `repo`, `tag`,
  `commit`, `files` [{`path`, `sha256`}], `tree_sha256`, `imported` (date, by), `conformance_report_sha256`,
  `licences` [{`path`, `licence`, `citation`}]}]. The frozen reference plugin has an entry too (`repo: platform`, its
  files and hashes), so the same pytest check that compares the vendored files with the lock also keeps the reference
  plugin byte-identical. Only the import tool writes the file (for the reference entry: the S3 extraction, then only
  a lead decision).

**C30 platform lock `bms-sils/platform-lock/1`** (`platform.lock`, pack repository root)
- `schema`, `repo`, `tag`, `commit`, `contracts` {`plant-port`, `pack-plugin`, `layout`}. It pins the platform clone
  the teammate runs the kit and the closed loop against. It changes only when the lead names a new platform tag.

**C31 pack conformance report `bms-sils/pack-conformance/1`**
- `schema`, `plugin` {`id`, `version`, `tree_sha256`}, `platform` {`tag`, `commit`}, `machine` (canonical or not),
  `levels` [static, port, electrical, loop, determinism, thermal], `checks` [{`id`, `level`, `status`, `expected`,
  `measured`}], `verdict`. The static level includes the licence check: every file under `parameter_files` has a
  provenance with source, citation and an accepted licence, and no dataset file is committed. It is attached to every
  pack release and every import pull request. The levels static, port and electrical need no closed loop and no
  public data; they form the pack bench of step S2b.

**C32 module map `bms-sils/modules/1`** (`contracts/modules.yaml`)
- `reference_commit`, `layers`, `resolution` (rules R-A1..R-A8), `files` (default owner of every Python file),
  `planned_files`, `names` (per mixed file, the names another module owns), `split` (names whose code goes to
  several modules), `modules` {id: {`name`, `owner`, `repo`, `today`, `target`, `allowed`}} with allowances either
  `MOD` or {`MOD`: [names]}, `other_paths` (owners of the non-Python paths), `debt` [{`id`, `kind`, `match` or `file`,
  `edge`, `remove_in`}]. Appendix A holds the map as approved; from S1 the file itself is the copy that tests
  read and later steps change.

**C33 thermal parameters `bms-sils/thermal-params/1`** (pack-owned, only with a thermal plugin)
- `plugins/<id>/data/thermal_<name>.json`: `mass_kg`, `cp_j_per_kg_k`, `h_w_per_m2k` or `r_k_per_w`,
  `entropic_coefficient`?, `provenance` {data, method, licence}, `thermal_validity` {`temperature_c`, `ambient_c`,
  `current_c_rate`, `layouts`}. Never added to `engine/plant` files.

## 4 Dependency rules and how they are enforced

### 4.1 Layers

A Python module may import only modules of a **lower** layer that its `allowed` list names (Appendix A), and only
their public names. There are no same-layer edges (both designs had one: A's SAF -> EVD on one layer, B's INIT on L1
depending on the cell reader on L2; this layering fixes both, and a script checked it for cycles and upward edges).

| layer | modules | what they are |
|---|---|---|
| L0 | CON, VOCAB | contracts and validators; pure safety wording |
| L1 | REQ, CELL | requirement sets; plant-file readers |
| L2 | ORC, INIT, FLT, DCFG, DUT, PHOST | pure judging; initial state; fault vocabulary; DUT configuration; DUT build and Tier A runner; pack host |
| L3 | SCN | scenario record and stimulus |
| L4 | GEN, LOOP, JDG | generators; job building and MATLAB adapters; judging composition |
| L5 | EVD | records, suites, traceability, compare tools |
| L6 | SAF | safety concept, static rules, D-20 settings, roll-up |
| L7 | RPT | report |
| L8 | RUN | runners and orchestration |
| L9 | CLI, UI | presentation |
| outside Python | PACK, LAYOUT (pack repository); SENSE, ACT and the MATLAB parts of LOOP, FLT, DUT, CELL; LEGACY (frozen 1S4P proof of concept) | MATLAB and pack tools, checked by MATLAB tests and the conformance kit |

### 4.2 Rules

- R1 Oracle ban, unchanged. `bms_core/oracle` imports from outside itself only the names in
  `tests/python/test_oracle_poc_replay.py` `ALLOWED_OUTSIDE` (today `requirements.in_range`). It never imports DUT,
  harness, safety, settings, contract or report code. Widening the list is decision ARCH-13 (recommended: never).
- R2 No private crossings. No architectural module imports a name that starts with `_` from another architectural
  module (inside one module, for example within ORC or within DUT, private names may be shared). Today's crossing is
  `report/render.py:plot_run` -> `oracle.plant_validity._charge_fraction` (DEBT-03).
- R3 Allow-lists per module, from `contracts/modules.yaml`, resolved by the rules R-A1..R-A8 written in the file:
  every Python file has a default owner; the names of a mixed file that belong to another module are listed by name;
  an import resolves per imported name (re-exports followed; a module object by the attributes read from it); an
  allowance is either a whole module or an explicit name list (for example ORC: [CheckResult, PASS, FAIL,
  INCONCLUSIVE, aggregate] for EVD); package `__init__` files have owners; lazy imports inside functions count. A
  file that serves several modules today ("mixed", for example `bms_core/tier_b.py`) may use the union of its owners'
  allow-lists until it is split; each mixed file is itself a listed debt.
- R4 No upward edges. Only CLI, UI and the RUN tools import RUN. JDG never imports DUT, LOOP, the adapters or SAF.
  SAF never imports oracle internals, LOOP or PACK. DUT never imports ORC, JDG or EVD. The UI composes nothing: it
  imports RUN for every job, configuration, settings table, generation selection and blocked reason.
- R5 Data flow to the oracle: only `oracle_view` rows, logs, engine facts and the pack and stimulus sections. The
  cell facts the validity gate uses (`cell_validity`, `cell_capacity_ah`, `cell_stage`) are the ones the kernel wrote
  from the cell struct it loaded; plugin facts never feed the gate, except a `thermal_validity` of a release the lead
  imported. DUT configuration reaches MATLAB only as `job.dut.params` and never reaches the oracle (DEBT-04 is the
  one exception today: the whole job is passed to `evaluate_plant_validity`).
- R6 MATLAB never judges: `run_job` writes logs and engine facts only; result.json never holds a verdict.
- R7 MATLAB boundary between the kernel and the pack: `engine/+bms_engine/*.m` call a pack only through the five
  plant-port functions; pack code contains no `bms_engine.` reference; a pack sets no reserved variable; a pack adds no
  block outside the `sys` it is given; the kernel checks the block list and parameters outside the pack after every
  `build`.
- R8 One writer per artifact: signals.csv by LOOP (Tier B) or the DUT Tier A runner; plant.csv by LOOP (including the
  columns of declared pack outputs); run_record.json and suite_result.json by EVD; `engine/plugins/pack/**` and
  `plugins.lock.json` by the import tool; `engine/plant/**` by the identification study; `scenarios/generated*/**` by
  the generators.
- R9 Contract evolution: additive minor versions, "absent = today", readers refuse unknown majors (section 3.1).
- R10 Cross-repository: the platform takes pack code only as a tagged, vendored release (`engine/plugins/pack/<id>/`
  recorded in `plugins.lock.json`) or as an explicit local override that every record marks. The pack repository
  depends on the platform only through its pinned platform clone (`platform.lock`); it never contains a
  `+bms_engine` package (two packages of that name on one MATLAB path silently read the other clone's files). The
  platform never imports Python code from the pack repository; teammate code runs only inside the simulated plant.
- R11 Evidence-key stability: `ScenarioSpec.to_dict` output stays byte-identical for every committed scenario; a new
  field is left out while it holds its default.
- R12 Determinism and paths: hashed files (plant files, scenarios, lock files, manifests) hold no wall-clock time and
  no machine path. Fixtures committed from S1 on hold no machine path either: CSVs and job.json are byte copies (they
  hold none), and in result.json and run_record.json every absolute path is replaced by a placeholder (`<repo>/...`,
  `<tmp>/...`, `<home>/...`) by a documented, deterministic sanitiser whose input and output hashes the fixture
  manifest records. The existing fixtures and `evidence/2026-11-06` keep their bytes (21 committed fixture files and
  106 evidence files already hold paths of the lead's laptop).

### 4.3 Enforcement

| check | what it enforces | exists / lands |
|---|---|---|
| `tests/python/test_oracle_poc_replay.py` | R1: AST allow-list over `bms_core/oracle`, 25 escape attempts, fresh-interpreter load check | exists, unchanged |
| `tests/python/test_module_boundaries.py` | R2-R4 by the rules R-A1..R-A8 of `contracts/modules.yaml`: parses every `.py` of `bms_core`, `app` and `tools` (AST, lazy imports included), maps every file and every top-level name to one module, resolves imports per name, fails on a file or name the map does not resolve, on any edge that is neither allowed nor a listed debt, on a mixed file without a debt, and on any listed debt that no longer exists (so the list cannot go stale). Its prototype (the reviser's boundary check, a working file outside the repository) passed on `b6c25e8` with the map of Appendix A: 43 files, 365 resolved import edges, 8 mixed files, 11 departures, all matched by the five import-level debts | new, S1 (tests only) |
| `tests/python/test_pack_boundary.py` | R7 by text scan, no MATLAB: the reserved-name list in the plant-port contract equals the loop variables that `build_harness.m:assign_defaults` sets; from S3 also: no `bms_engine.` in plugin packages, no call into a plugin outside the five port functions, no result.json key outside `plant` in a plugin's `facts()` | new, S1 (part two in S3) |
| `engine/tests/test_loop_invariants.m` | R7 on a built harness: blocks and parameters outside the pack equal the reference list | new, S3 |
| conformance kit (`engine/conformance/` with the RUN driver `tools/plugins/check_pack_plugin.py`) | plant-port rules on a candidate plugin (C31 levels; static, port and electrical as the bench of S2b) | new, S2b/S3 |
| `tests/python/test_scenario_hashes.py` | R11: pins `ScenarioSpec.sha256()` (the evidence key) and the SHA-256 of the LF-normalised bytes of every committed scenario file (481 YAML files at `b6c25e8`), never the raw working-tree bytes, which differ between the lead's tree (CRLF) and a fresh checkout (LF) | new, S1 |
| `tests/python/test_tier_a_reference.py` | G-A reference counts pinned as `test_safety_tier_a.py` l.156 pins SAFETY-V0 (166/8): V0 with the v2 DLL 167/7, V0 with the v1-as-v2 DLL 129/38/7, POC 113/5; today these live only in the git-ignored `runs/_safety_impl/baseline/SUMMARY.json` | new, S1 |
| `tests/python/test_contracts.py` | R9: every committed scenario, fixture and baseline file validates against the written contracts | new, S1 |
| `tests/python/test_safety_guardrails.py` | REQSET V0/POC bytes, `dut_params_v2` derivation, evidence and fixture manifests | exists |
| plugins.lock check (pytest) | R8/R10: vendored pack files and the frozen reference plugin equal the lock; every parameter file has a licence entry | new, S3 |
| SR-13 (`bms_core/safety.py`) | classification text inside oracle views (data level) | exists |

### 4.4 Debts accepted by the boundary test

Each debt has an id, a kind and the step that removes it (machine-readable list in Appendix A). The prototype of the
boundary test resolved the 365 import edges of `b6c25e8` per imported name against the allow-lists of Appendix A
(with explicit name lists for partial allowances, and mixed files allowed their owners' union). It found 11
departures, all covered by five import-level debts: DEBT-02 (5 edges), DEBT-03 (1), DEBT-05 (2), DEBT-15 (1) and
DEBT-16 (2). Eight files are mixed, and each is a mixed-file debt. Seven more debts (data flow, duplicate code,
MATLAB, a split name and contracts) are checked by their own tests and gates. The earlier count of "exactly four import-level
debts" held only with whole-module allowances and one module per file; it missed DEBT-02 and the explicit names that
EVD (`aggregate`) and RPT (`group_initial_socs`, `unequal_cells`) need, which Appendix A now lists.

| id | kind | today's departure (verified at `b6c25e8`) | removed in |
|---|---|---|---|
| DEBT-01 | mixed file | `tier_b.py`: RUN by default; LOOP (`scenario_to_job`), PHOST (`DEFAULT_PACK`), FLT (`HARNESS_*`), JDG (judging), DUT (pre-flight) and EVD (record hashes) names; it imports DUT, JDG and EVD names of `evidence.suite` | S6 |
| DEBT-02 | eager import | `evidence/__init__.py` re-exports `run_suite`, `evaluate_scenario`, `run_kill_matrix` (RUN) and `reconcile`, `designed_outcome_met` (JDG), so any evidence import loads `harness_a`, `dut_build` and ctypes | S6 |
| DEBT-03 | private name | `report/render.py:plot_run` imports `oracle.plant_validity._charge_fraction` (l.152) | S6 |
| DEBT-04 | data flow | `tier_b.py:run_plant_envelope` passes the whole job.json, `dut.params` included, to `evaluate_plant_validity` (l.160) | S6, under G-RJ |
| DEBT-05 | edge | `dut_config.py` imports `harness_a.dll_runner` (`CHANNELS_V1`, `CHANNELS_V2`; l.23) | S6 |
| DEBT-06 | mixed file | `settings.py`: SAF by default; the run preparation `prepare`, `generated_specs`, `tier2_specs`, `tier2_pass` is RUN's and imports `generator` (l.1679) | S6 |
| DEBT-07 | mixed file | `app/streamlit_app.py`: UI by default; RUN (job queue, run blocking, Tier A run), PHOST (pack building), INIT (`_group_socs`, `_as_matrix`), FLT (fault rules), DCFG (DUT-configuration sync) and DUT (firmware intake, DUT state machine) names | S8 |
| DEBT-08 | mixed file | `cli.py`: CLI by default; RUN (runs, the Tier B suite loop), EVD (exit policy), DUT (`_dut`, signals writer, `dll_status`) and LOOP (`harness_cache_status`) names; its own MATLAB `Popen` loop in `cmd_coverage` | S6 |
| DEBT-09 | duplicate code | `safety_rollup.py` keeps copies of `evidence.trace` functions (`_named`, `_verdict`, `_aggregate`) | S6 |
| DEBT-10 | MATLAB | `build_harness.m` and `run_job.m` mix pack and loop code | S3 (branch), merged in S5 |
| DEBT-11 | MATLAB cache identity | the harness signature (l.127-131) holds the pack library name and a hand-set `builder_version` only; `build_pack_library.m` reuses a library by name (l.45-48); `injector_code.m` is in no key | S3, merged in S5 |
| DEBT-12 | split name | `tier_b.py:scenario_to_job` holds the pack defaults and the fault translation and imports `generator_b.default_stage` (l.85) | S6 and S7 |
| DEBT-13 | contract | five readers of `pack.initial_soc` with different shape rules (G15) | S7 |
| DEBT-14 | contract | `ScenarioSpec.from_dict` drops unknown top-level keys; `scenario_to_job` passes unknown pack and stimulus keys and `run_job.m` ignores them | S3d (Python key check), S7 |
| DEBT-15 | edge | `harness_a/dll_runner.py:to_signal_log` imports `oracle.checks.SignalLog` (l.515): the Tier A runner builds the oracle's log type | S6 |
| DEBT-16 | edge | `report/render.py` imports `bms_core.adapters` (`flag`, `engine_notes`; l.430, l.576) | S6 |
| DEBT-17 | mixed file | `evidence/kill_matrix.py`: EVD by default; `run_kill_matrix` (RUN) imports `harness_a` and `evidence.suite` | S6 |
| DEBT-18 | mixed file | `evidence/suite.py`: EVD by default; DUT (problems, build-record checks, loading), JDG (designed-outcome policy, trace checks) and RUN (`evaluate_scenario`, `run_suite`) names | S6 |
| DEBT-19 | mixed file | `scenarios.py`: SCN by default; `Fault` and `duty_ticks` (FLT) and the fault loop of `realise_tier_a` | S6 |
| DEBT-20 | mixed file | `generator_b.py`: GEN by default; the plant-file readers (CELL), `_soc_matrix` and `soc_reaching` (INIT), `DEVIATION_ZERO` (PHOST) | S6 |

## 5 Extension points, and why the loop stays untouched

**Common principle.** The DUT reaches the pack along one chain of platform blocks: pack outputs -> AFE reduction
(MinMax over the group voltages, the current, the temperature source) -> plant/synthetic switch -> ZOH -> injector ->
float32 -> C Caller (`build_harness.m:build_model` l.287-387). The DUT drives the pack along one chain too: CE/DE ->
one-tick FET model -> request gating -> the pack's command input (l.389-418). Both chains stay in the kernel, outside
the pack. Whatever a pack computes, it can affect the DUT only through its declared output ports and only in the way
the platform's sensing selects, and it cannot change how its runs are judged. Six guards hold this:
1. the kernel checks the port layout and the plant-port version when it builds a harness, and refuses a mismatch;
2. the kernel compares the block list and parameters outside the pack after every `build`, and refuses variables
   outside the pack's namespace;
3. the conformance kit checks signs, units, determinism, untouched model settings and data licences;
4. the closed-loop gate shows unchanged DUT behaviour for a release that declares no electrical change;
5. pack code reaches the platform only through the import tool, and every run record names the pack identity;
6. the kernel writes the cell facts that the validity gate reads (`cell_validity`, `cell_capacity_ah`, `cell_stage`)
   from the cell struct it loaded; a plugin's `facts()` fills only the `plant` block.

| point | what plugs in, and where | platform side | what stays untouched | gates and decisions |
|---|---|---|---|---|
| E1 thermal model (teammate) | inside the pack: Simscape Battery `ThermalModel` `LumpedThermalMass` or `HeightDistributedMass`, heat paths, thermal nodes (build-time structure, so the structural SHA-256 changes the library name and the harness key); thermal data as C33; optional Out3 `temp_cell_c` and In2 `t_ambient_c`; `thermal_validity` in the manifest | the kernel logs Out3 into plant.csv `temp_cell_<k>_<j>_c`, wires In2 from `stimulus.ambient`, records `plant.applied.thermal`; a thermal envelope and CHK-THERMAL-VALIDITY reusing PLANT_OUT_OF_VALIDITY / PLANT_UNVALIDATED; a temperature panel in the report | the DUT temperature keeps the `temp_ts` path (stimulus override or `pack.temperature_c`) unless a job selects a plant source; injector, C Caller, FET, signals.csv columns | conformance thermal level (zero current at ambient stays at ambient, heat balance, monotone heating with abs(I), voltages equal to the thermal-off run while the tables are flat); ARCH-15, ARCH-16 |
| E2 cell spacing, layout and housing (teammate, with M05) | `pack.options` (spacing, topology, housing) and a layout file (C28); structural options enter the structural SHA-256; per-cell runtime values go through `variables()` | header pre-flight before MATLAB (ns and np match, (k, j) one-to-one, sensors exist, SHA-256 matches), else SCENARIO_INVALID; layout id in records and the report; UI picker with preview | everything outside the pack; without a thermal model spacing has no physical effect, and the plugin says so in `facts` | G-PACK; ARCH-17 |
| E3 initial temperature and ambient | `pack.initial_temperature_c` (scalar or Ns x Np; INIT partition) and `stimulus.ambient` {t, c}; a plugin without the capability reports `initial_temperature_ignored` / `ambient_ignored` with a warning | for job/1 `pack.temperature_c` keeps its four roles (plant, default DUT temperature, applicability, DUT calibration region); for thermal runs the role split is decision ARCH-15 | the DUT path and the judging of v1 jobs | proposal for ARCH-15: applicability and DUT calibration use the declared start temperature; a requirement is judged only until a cell leaves its temperature range (reuses `judged_until_s` and `tier_b._leading_part`) |
| E4 faults | sensor faults: `injector_v2` (stuck-at, gain, drift, spike, delay, intermittent in Tier B, several faults per signal, one rounding rule, noise generated in Python and passed as a sequence so both tiers see the same values), chosen per job; actuator faults (G23): actuator version 2 between the DUT's CE/DE outputs and the FET delays; plant faults (G24): a pack capability declared in the manifest, driven by fault entries with target `plant:<name>` at (k, j); communication and per-group faults need DUT interface v3 (G22) | fault/2 vocabulary; the injector change bumps the loop version (or `builder_version` until S3); credit from the run's actual faults (ARCH-18) | v1 jobs and every existing scenario keep injector v1 byte for byte; the plant and DUT ports | cross-tier fault test vectors; new requirement rows for actuator faults in a new set version |
| E5 scenarios | profiles (MISSION-DRIVE/REGEN/ACCH/DCFC, REG-*, multi-step charge and discharge, drive cycles from a file) compiled in Python into today's `request {t, i_a}`, stored next to their parameters so the hash pins what ran; feedback sources (CC-CV charger, constant power, a load) as a kernel source block in front of the FET gating, declared as a new `stimulus.mode` in job/1.1 | generator registry entries, snapshots | kernel, DUT, actuator, judge (new requirement kinds plug into the judge's kind registry) | G-HASH, G-A for new Tier A families |
| E6 firmware | the same interface: intake -> build -> pre-flight -> a harness keyed by the DUT key (today's G1-G5 flow); a new interface v3 (several temperatures, per-group voltages, FET feedback): a new DUT port version with its own C Caller builder, sensing outputs, ctypes runner and oracle channel tables, side by side with v2 | DUT module | the pack (it already exports every group voltage) | G-A, G-CL; G22 |
| E7 per-cell outputs and real SOC (G14) | optional Out4 `soc_cell`, Out5 `i_cell_a` -> plant.csv `soc_cell_*`, `i_cell_*` | the validity gate and the report use the logged values when present and the equal split otherwise (old runs unchanged) | the DUT path | G-RJ on old runs |
| E8 sensing node and interconnect resistance | a pack that adds busbar or interconnect resistance (Simscape `NonCellResistance`) separates the group terminal voltage from the cell voltage; it must declare `sensing_node` in the manifest, and such a release is `electrical_change: true` (a semver major) | the lead decides what the AFE measures (ARCH-20) | the DUT interface | re-recorded evidence and a new baseline |
| E9 judging rules and outputs | judge kind registry (for example REQ-NFT-MISSION-01, a plant-side exposure check against FTTI (G12), temperature outcome bounds); report section registry (for example the safety roll-up) | JDG, RPT | runners and the loop | G-RJ; new requirement set versions |

**Thermal scope (E1, E3).** What a thermal model can and cannot do here, so that nobody expects more of it:
- Not before the demo. The teammate's first release is layout and spacing with thermal off (decision ARCH-17); the platform
  side of thermal is S10, after decisions ARCH-15 and ARCH-16.
- One-way coupling only. A thermal plugin computes cell temperatures from the electrical losses, the ambient and its
  heat paths, and reports them (Out3, plant.csv `temp_cell_*`). It does not change the electrical behaviour: the
  identified cell tables are flat over temperature (`m50t_cell_params.m` l.20-21) and every stage is validated at
  25 degC only. Temperature-dependent resistance or OCV would be a new CELL identification with data at other
  temperatures, not pack work. Until then a thermal run whose cells leave [25, 25] degC gets its voltage outcome
  bounds INCONCLUSIVE (PLANT_OUT_OF_VALIDITY) once the gate reads logged cell temperatures (risk 11).
- The DUT temperature input changes only when a job selects a plant temperature source (`sensing.temperature_source`,
  decision ARCH-15); without it the DUT keeps today's `temp_ts` path.
- A thermal plugin declares `thermal_validity` and its thermal data with provenance and licence (C33, C27). The judge
  uses a `thermal_validity` only from a release the lead imported (C31), never from an override run.
- Out of scope: thermal runaway and venting, coolant or fan control, cell ageing.

## 6 Ownership, repositories and permissions

### 6.1 Two repositories, no third one

| repository | holds | team lead | teammate |
|---|---|---|---|
| platform: today `hyunsue010381-rgb/BMS-sils-Application` (private) | every module except PACK and LAYOUT: contracts, kernel and ports, the frozen reference pack plugin (`engine/plugins/pack/m50t_rc2h/`), vendored pack releases with `plugins.lock.json`, the conformance kit, identification and data tools, requirements, safety, DUT, evidence, report, UI, CLI | admin; the only one who merges to main (through Claude) | read only (to run the closed loop locally) |
| pack: new `<org>/bms-sils-pack` (private) | `plugins/<id>/` (`+bms_pack_<id>/`, `manifest.json`, `config.schema.json`, `data/` with provenance and licence, `tests/`), `layouts/`, `tools/layout_editor/`, `tools/pack_check.ps1`, `docs/` (English with a Korean summary), `CLAUDE.md`, `platform.lock`, `CHANGELOG.md`, `THIRD_PARTY.md`, `.gitattributes`, `.gitignore` | admin (reviews, imports releases) | write (works on branches, merges pull requests, tags releases) |

Identification stays in the platform repository (decision ARCH-08). Reasons from the identification inventory: the
teammate does not need to change it; the plant JSON bytes embed `bms_engine.ident` names and repo-relative paths, so a
rename breaks byte identity; a split needs six vendored MATLAB files (`repo_root`, `sha256_files`,
`m50t_cell_params`, `data_root`, `citation`, `ecm_simulate`) and a second byte-identity regime; the LG datasheet PDF
stays in one repository (the lead approved committing it to the platform repository on 2026-11-02). The inventory's plant-repository plan stays available if a second
teammate later takes over identification.

### 6.2 GitHub facts that decide the setup (decision ARCH-01)

- A private repository owned by a personal account can give collaborators only read-and-write access; read-only roles
  exist for repositories owned by an organization. Today the teammate's account is already a write collaborator on the
  platform repository, so it can push to main.
- On the free plan, branches of private repositories cannot be protected, so "no direct push to main" is a rule, not a
  technical block (the README's "Working together" section already says so).
- Options:
  - A (recommended): a free organization owns both repositories. The platform repository is transferred into it
    (GitHub redirects the old URL; Claude updates every clone's remote). The teammate gets Read on the platform and
    Write on the pack repository.
  - B: keep the personal account; the teammate gets write access to the pack repository only and reads the platform
    through a read-only deploy key (technically read-only, harder to set up).
  - C: write access on both; read-only by rule only (Claude refuses commits in the platform clone in the teammate's
    sessions).
- In every option the hard control is the import gate: pack code reaches the platform only when the lead's Claude
  imports a tagged release after the gates.
- Sources: [permission levels for a personal account repository](https://github.com/github/docs/blob/main/content/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/permission-levels-for-a-personal-account-repository.md),
  [repository roles for an organization](https://docs.github.com/en/organizations/managing-user-access-to-your-organizations-repositories/managing-repository-roles/repository-roles-for-an-organization),
  [GitHub's plans](https://docs.github.com/en/get-started/learning-about-github/githubs-plans).

### 6.3 Who approves what

- Team lead: contracts and their versions, the kernel and its ports, the reference plugin, judging, requirements,
  safety, evidence, DUT, UI, CLI, report, identification, every pack import, the default pack plugin.
- Teammate: plugin internals, the layout body format, the layout editor, thermal parameter data and its provenance.
  A contract wish (a new input such as ambient, a new output, a new column prefix) goes to the lead as a written
  request (an issue in the platform repository, or text Claude writes for the lead). The lead decides, raises the
  contract version and names a new platform tag; the teammate's Claude then moves `platform.lock`.

### 6.4 Beginner GitHub steps (option A)

Team lead, in the browser (about 30 minutes; Claude explains each screen):
1. Create the organization: profile picture -> "Your organizations" -> "New organization" -> Free. Name it, for
   example `bms-sils-team`.
2. Organization settings -> "Member privileges" -> "Base permissions": "No permission", so members see only the
   repositories they are given.
3. Transfer the platform repository: repository "Settings" -> "General" -> "Danger Zone" -> "Transfer" -> the
   organization; type the repository name to confirm. Then tell Claude, which runs
   `git remote set-url origin https://github.com/<org>/BMS-sils-Application.git` in every clone and worktree and checks
   `git fetch`.
4. Invite the teammate to the organization ("People" -> "Invite member"). After the transfer, open the platform
   repository's "Collaborators and teams" and set the teammate's role to **Read** (check it after the transfer:
   the teammate's earlier write access may be carried over).
5. Create the pack repository in the organization: "New repository" -> owner = organization, name `bms-sils-pack`,
   Private, no README (Claude pushes the first commit). Add the teammate with role **Write**.
6. In both repositories: "Settings" -> "General" -> "Pull Requests": allow merge commits only (untick squash and
   rebase merging) and tick "Automatically delete head branches".

Teammate (once):
1. Accept the organization and repository invitations (e-mail or github.com notifications).
2. Install Git for Windows (it includes Git Credential Manager; the first push opens a browser sign-in) and, if
   ARCH-06 is yes, GitHub CLI (`winget install GitHub.cli`, then `gh auth login` in the browser).
3. Check the tools with Claude (S2): MATLAB R2026a with Simulink, Simscape, Simscape Battery and Simulink Coverage
   (run-b and the UI use coverage unless `--no-coverage` is given); a C compiler that MATLAB supports for Simulink
   custom code (MSVC Build Tools 2022, as on the lead's laptop); python.org Python 3.12 with the README packages; no
   public data is needed.
4. Clone both repositories next to each other, for example `C:\Work\BMS_SILS\bms_sils` (the platform, read only:
   only `git fetch` and `git switch --detach <tag in platform.lock>`) and `C:\Work\BMS_SILS\bms_sils_pack`.

Daily work (both): say "작업 시작" at the start, "커밋해줘" to commit, "올려줘" to push and open a pull request,
"릴리스 만들어줘" for a pack release, "가져와줘" to import or update, "폐루프로 확인해줘" to run the closed loop
(section 9.5 says exactly what Claude does). Nobody types git commands.

### 6.5 Release flow, pack -> platform

1. Teammate (with Claude): change a plugin on a branch of the pack repository; `tools/pack_check.ps1` passes at the
   platform tag of `platform.lock`; open a pull request, merge it; tag `pack-vX.Y.Z` (annotated) with release notes
   (contract version, `electrical_change`, new options with their defaults, the conformance report).
2. Team lead (with Claude): on a branch `lead/pack-<id>-vX.Y.Z`, run `tools/plugins/import_pack.py --repo <pack repo>
   --tag pack-vX.Y.Z`. It copies the manifest's files to `engine/plugins/pack/<id>/`, checks every SHA-256, checks
   that every parameter file has a provenance with an accepted licence (refused otherwise), runs the kit (static,
   port, electrical, loop, determinism), writes `plugins.lock.json` (with the licences) and the conformance report, and
   commits; then the gates; then a pull request and a merge. The pack repository keeps a `THIRD_PARTY.md` with the
   licence of every third-party library the layout editor uses; the platform imports no editor code.
3. A release with `electrical_change: false` must give identical DUT-behaviour checks on the 14-scenario suite and
   byte-identical CSVs on the canonical laptop (or plant.csv within the tolerance the lead signs off, ARCH-14). A release
   with `electrical_change: true` is a semver major and needs the lead's review, re-recorded evidence and a new
   baseline.
4. The platform's default pack changes only by a separate, explicit change of `plugins.lock.json` (ARCH-10).
5. Rollback: revert the import commit; the previous release stays in `plugins.lock.json` history.
6. Freeze: no pack import from 11-15 to 11-25; the demo runs the reference pack.

### 6.6 How the teammate runs the closed loop locally

- Before any platform tag with pack tooling exists, the closed loop runs only the reference pack, and the teammate
  works on what needs no loop: the layout editor and layout files, thermal data sources with their provenance and
  licence, reading the contracts.
- From the bench tag of S2b (`pack-bench-preview-1`, about 11/17 if the lead chooses it): the teammate develops plugin
  code against the pack bench. The template plugin in the pack repository is today's pack code adapted to the plant
  port; the bench builds a candidate plugin alone in a test model, drives a current profile through In1 and checks the
  static, port and electrical levels (signs, units, determinism, `v_group_v` against `bms_engine.ident.ecm_simulate`
  for equal cells). Spacing, layout and thermal-off plugins can be built and checked this way before the seam exists;
  the loop level follows with S3 (preview) or S5 (release). The bench needs no public data and no DUT.
- From the preview tag of S3 (or the release after S5): from the platform clone, for example
  `py -3.12 -P -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml
  --pack-plugin m50t_pack --pack-dir ..\bms_sils_pack\plugins\m50t_pack --adapter batch`. Python writes the root into
  `job.pack_source`; MATLAB adds exactly that root and asserts with `which()` that the package resolves inside it; the
  run folders go to the platform clone's git-ignored `runs/`; result.json and the run record say `override` with the
  pack commit and a dirty flag. Override runs are development evidence only, never demo or release evidence (ARCH-11).
- Kit: `py -3.12 -P tools\plugins\check_pack_plugin.py --plugin ..\bms_sils_pack\plugins\m50t_pack --level loop`
  (report into the pack repository's git-ignored `reports/`).
- Both commands run with `PYTHONPATH` set to the platform clone's root: with `-P`, Python puts neither the current
  folder nor the script's folder on `sys.path`.
- The platform clone is read-only in the git sense: no edits of tracked files and no commits; the generated,
  git-ignored outputs of runs (`runs/`, `engine/harness/`, `build/`, `slprj/`, root `*.slxc`) are expected. When the
  clone moves to another tag, Claude first lists and then deletes the cache files only (`engine/harness/*.slx`,
  `engine/harness/*.json`, `engine/harness/lib/`, the root `*.slxc` files and `slprj/`), so no harness or library
  built from the old tag is reused; `runs/` stays.

## 7 Migration plan

Every step is one branch merged with one merge commit; rollback is `git revert -m 1 <merge>`, never a reset or a force
push. After any rollback that touches MATLAB code, and whenever a clone changes to another tag, delete the git-ignored
harness caches and the library (`engine/harness/*.slx`, `engine/harness/*.json`, `engine/harness/lib/`, the root
`bms_harness_*.slxc` files and `slprj/`, all of which exist in the lead's tree today) or use a fresh worktree. Effort is
developer-days with Claude; machine time is extra.

### 7.1 Phase 0: before the demo (S0 changed the demo path once; afterwards only approved demo fixes; features freeze on 11/14)

| step | when | what | effort | gates | risk | rollback |
|---|---|---|---|---|---|---|
| S0 land the work already planned | committed 11/10, gates 11/11 | Done in git, without the branch and pull request this design asks for: `f83560d` (the UI initial-SOC warning, 23:04) and `b6c25e8` (the safety core with the page-3 filter that keeps derived profiles such as the SAFETY set out of the page-3 list, 23:33) were committed on main and pushed to GitHub at 23:41. What remains: in a fresh sibling worktree at `b6c25e8`, rerun the 24 baseline scenarios (G-CL), run G-A and G-RJ, and record the G-PY counts of both tree states (section 8). If a gate fails, the lead decides between a fix on a branch and `git revert` of `b6c25e8` (never a reset of a pushed commit). | 0.5 d + about 1.5 h machine time (G-CL about 35 min) | G-PY, G-HASH, G-RJ, G-A, G-CL (byte-identical: the baseline is `f43646a` without these changes, which are designed to leave the closed loop unchanged without settings) | medium (large change, already on main) | `git revert` of the commit concerned, with the lead's yes |
| S1 contracts and fences, no product code | 11/11-11/13 | `contracts/` (job/1 as it is; plant-port/1.0, pack-plugin/1, layout/1 as drafts; the pack-section partitions and `contracts/testvectors/initial_state_shapes.json`; the signals, plant and result column rules; `check_registry.yaml` with CHK-PACK reserved; `modules.yaml` = Appendix A); `tests/python/test_module_boundaries.py` (the 20 debts; its prototype passes on `b6c25e8`), `test_pack_boundary.py` (part one), `test_scenario_hashes.py` (evidence keys and LF-normalised bytes), `test_contracts.py`, `test_tier_a_reference.py`; `tests/fixtures/closed_loop_baseline/` (the 9 extra scenario files; signals.csv, plant.csv and job.json of the 24 run folders as byte copies; their result.json and run_record.json with machine paths replaced by placeholders (R12); no coverage; about 2.3 MB; `MANIFEST.tsv` with the original and the stored hashes; `.gitattributes` with `* -text` so the bytes never change) and `tools/regression/compare_closed_loop.py` (a RUN tool, from the baseline's `compare_to_baseline.py`); `docs/architecture_modules.md` (this document), a pointer at the top of `docs/architecture.md`, and the platform `CLAUDE.md` (section 9). The diff touches only `contracts/`, `docs/`, `tests/`, `tools/regression/` and `CLAUDE.md`. | 1-1.5 d | G-PY, G-HASH, G-BOUNDARY (the new tests pass on today's code; the S1 tests are fast and deterministic) | low | revert |
| S2 GitHub structure and pack repository | 11/12-11/14 | Decision ARCH-01; the browser steps of 6.4 (and, if ARCH-06 is yes, `gh` with its browser sign-in); the pack repository's first commit (README with a Korean summary, `CLAUDE.md`, `.gitattributes` `* text=auto eol=lf` plus binaries, `.gitignore` (runs/, reports/, slprj/, `*.slxc`, generated libraries), `THIRD_PARTY.md`, `platform.lock` naming a platform tag made after S1, empty `plugins/`, `layouts/`, `tools/layout_editor/` skeleton); the teammate's PC check; both clones. | 0.5 d lead (about 30 min of browser steps) + 0.5 d teammate | the teammate clones both and can push only to the pack repository (a test branch); the healthcheck runs on the teammate's PC or lists what is missing | low-medium (access mistakes) | remove access; transfer back; delete the empty repository |
| S2b pack bench (optional, recommended; branch and tag only) | 11/14-11/17 | On `lead/pack-bench` in its own sibling worktree, new files only: `engine/conformance/` with the static, port and electrical levels as a standalone bench (a candidate plugin built alone in a test model, a current profile on In1, signs, units, determinism, `v_group_v` against `bms_engine.ident.ecm_simulate` for equal cells), `tools/plugins/check_pack_plugin.py` for those levels, and the plant-port 1.0 draft; a template plugin for the pack repository (today's pack code adapted to the port). Tag `pack-bench-preview-1`; the teammate's `platform.lock` names it. Nothing merges into main before the demo; no file of the demo path changes; MATLAB runs in batch mode only. | 1.5-2 d lead | bench self-test with the template plugin (electrical level within the G-ML limits); G-PY on the branch | none on main | drop the branch and the tag |

Freeze, 11/15 to 11/25: main takes only demo fixes the lead approved, each with the full gate set; no pack import; no
harness-builder change. Demo evidence is recorded with today's code. Shared MATLAB session: from the moment the demo
session runs `matlab.engine.shareEngine('BMS_SILS')` (`docs/demo_script.md` pre-flight step 3), no Tier B run starts
from any other clone or worktree unless it passes `--adapter batch`, and no other tree starts the UI or a shared
session; in the demo pre-flight Claude checks in the shared session that `which('bms_engine.run_job')` points into
the demo clone and restarts the session if it does not. Before the demo: run G-CL on the demo laptop's HEAD; tag
`demo-2026-11-25` on the demo commit; snapshot the demo evidence into `evidence/<date>/` as before.

Optional during the freeze, on a branch only (decision ARCH-02): the seam. It never merges before the demo.

| step | what | effort | gates | rollback |
|---|---|---|---|---|
| S3a move | On `lead/plant-port` in its own worktree: the pack code moves into `engine/plugins/pack/m50t_rc2h/+bms_pack_m50t_rc2h/` with **no model change**: blocks stay at the model root with the same names, positions, parameters, variable names and creation order; the `Pack to source sign` gain stays where today's builder creates it (a documented exception of this intermediate state). The kernel calls the plant-port functions; the sensing, injector, DUT and actuator builders move into `+bms_engine/+loop/` in today's order; `bms_engine.pack_root` resolves the root (vendored or `job.pack_source`), removes other roots and asserts it with `which()`; the harness signature gains the pack identity, the loop versions and the SHA-256 of the kernel's builder files (name format unchanged; one rebuild); the library keeps a sidecar with the plugin identity and PHOST's structural SHA-256 and is rebuilt on a mismatch; the kernel keeps writing every `cell_*` fact, and result.json gains `plant` and `loop`. `engine/tests/test_plant_rc_consistency.m` is not changed here: `<model>/Group 1` still exists | 2 d | G-STRUCT (identical), G-CL byte-identical with a fresh cache, G-CL-SHARED, G-ML, G-PY, G-RJ | drop the branch |
| S3b wrap | the reference plugin builds the same blocks inside `<model>/Pack` with In1/Out1/Out2 and the sign gain inside: plant port 1.0 proper; reference plugin 1.0.0, pinned in `plugins.lock.json`; `engine/tests/test_plant_rc_consistency.m` now reads the wiring through the plugin's facts instead of `get_param('<model>/Group 1', ...)` (l.97-105) | 1-1.5 d | G-STRUCT outside the pack identical; G-CL byte-identical. If plant.csv differs in the last digits, stop: the lead chooses between accepting a signed tolerance for this one step with signals.csv and every verdict identical, or keeping S3a and wrapping after the demo (ARCH-14) | revert to S3a |
| S3c conformance kit v1 | the bench of S2b plus the levels loop and determinism; self-test on the reference plugin | 1 d | kit self-test | drop |
| S3d Python side | `bms_core/pack_host.py` (limits, defaults, draws, option and layout checks, registry, identity, structural SHA-256); `bms_core/initial_state.py` used only by the new pre-flight; the key check before MATLAB (closed key sets for every job/1 section, CHK-PACK with PACK_CONTRACT and CONTRACT_VERSION, exit 2 in `run-b` and `suite-b`); `--pack-plugin`, `--pack-dir` / `BMS_PACK_DIR` that write `job.pack_source` for an override only | 1.5-2 d | G-PY, G-JOB, G-RJ | drop |
| S4 teammate's first plugin (about 11/21, pack repository only) | from the preview tag `plant-port-preview-1`: the teammate's plugin from S2b (or a copy of the reference plugin) under its own id (`m50t_pack` 0.1.0), manifest, `config.schema.json` (cell spacing and layout, both structural and thermally inert), `tools/pack_check.ps1`, a default 3S4P layout; an onboarding session (both clones, first override run, first kit run) | 1 d | kit static, port, electrical, loop; SCN-COV-CL-301 with `m50t_pack` gives signals.csv and plant.csv byte-identical to the reference on the lead's laptop (G-CL-TOL on the teammate's PC) | none on the platform |

### 7.2 Phase 1: after the demo

| step | what | effort | gates | rollback |
|---|---|---|---|---|
| S5 merge the seam | merge `lead/plant-port` (main merged into it first; no rebase of a pushed branch) | 0.5 d + gates | G-STRUCT, G-CL, G-CL-SHARED, G-A, G-RJ, G-PY, G-ML, G-HASH, G-REP | `git revert -m 1`; delete the harness caches and the library (section 7 intro); the demo tag stays runnable in a worktree |
| S6 split orchestration from domain | one pull request per module: `judge/` (JDG; with the DEBT-04 data-flow fix), `runners/` (RUN: the job queue from the app, the Tier B suite loop from the CLI, `prepare_run` with `settings.prepare` and the generation selection, `derive_scenario`), `evidence/records.py` (one writer, both shapes kept), `evidence/policy.py` (one exit policy), `dut/` (problems, pre-flight, intake, one build-record checker), `cell_model.py`, `faults/`; the safety files keep their paths; old import paths stay as re-exports, and moved code reaches the monkeypatched seams (`bms_core.adapters`, `bms_core.tier_b.run_tier_b`, `bms_core.run_ids.new_run_dir`, `cli.ROOT`) through the old module attribute at call time, or the tests move to the new seam in the same pull request (every fake asserts it was called; ROOT patches assert the real `runs/` is untouched); `adapters.engine.get_engine` refuses a shared session whose `which('bms_engine.run_job')` lies outside its ROOT, and `BMS_DEFAULT_ADAPTER` makes `batch` the default outside the demo clone; debts removed one by one (01-09, 12, 15-20) | 3-4 d | G-A, G-RJ, G-PY, G-BOUNDARY, G-CL by re-judging the 24 baseline folders (MATLAB untouched) plus 3 fresh runs, G-CL-SHARED | revert per pull request |
| S7 contract enforcement | the INIT normaliser in the job builder, the generators and the UI (DEBT-13, G15); strict `ScenarioSpec.from_dict` and the drop-when-default rule (DEBT-14); `ScenarioSpec.save` writes LF; job/1.1 with the schema key only when used, `run_job` refusing unknown 1.1 keys and echoing what it applied and the job contract version (the Python key check, CHK-PACK and the `bms_engine:plantPort:*` errors came with S3d and S3a) | 1.5-2 d | G-HASH, G-JOB, G-RJ, 3 fresh G-CL runs | revert |
| S8 UI and CLI as thin clients | the UI and the CLI call RUN's `prepare_run`, `derive_scenario` and `JobQueue` for every composition (the UI allow-list of Appendix A applies); `app/streamlit_app.py` stays the AppTest entry and dispatches to page files; page 1 pack plugin choice and a manifest-driven options form (new widget keys; pinned labels kept); page 4 offers `scenarios/generated_b` (G16); page 5 makes derived scenarios instead of the silent pack replacement (ARCH-19); pages 6/7 and the report show the pack identity, the override flag and the DUT-parameter source; healthcheck rows for the pack identity, stale cached harnesses and the shared session (DEBT-07) | 2-3 d | `test_app_*`, G-PY, G-REP (expected differences only: the new identity lines) | revert |
| S9 first teammate release | `m50t_pack` 1.0.0 (layout and spacing, thermal off) through `import_pack` | 0.5 d per import | G-PACK (all levels); the 14-scenario suite with the plugin gives identical DUT-behaviour checks; plant.csv identical or within the signed tolerance (ARCH-14); the default stays the reference (ARCH-10) | revert the import commit |
| S10 thermal integration | after ARCH-15 and ARCH-16: `stimulus.ambient`, `pack.initial_temperature_c`, temperature columns, result.json thermal facts, `sensing.temperature_source` (default unchanged), the thermal envelope and CHK-THERMAL-VALIDITY, temperature outcome rows in a new requirement set version (V0 untouched) with the concept's `l2_check`, the report temperature panel, conditional limitation lines | platform 5-8 d + the teammate's plugin work | every earlier gate unchanged with thermal off; conformance thermal level; a new thermal baseline recorded for later steps | revert; the thermal plugin stays unimported |
| S11 fault breadth | `injector_v2` (G21), actuator faults (G23) with new requirement rows, the plant-fault capability (G24), credit from actual faults (ARCH-18) | 3-5 d | v1 jobs byte-identical; cross-tier fault vectors; Tier A suites unchanged for the existing families | revert; v1 stays the default |
| S12 evidence schemas | schemas for run_record, suite_result and the check registry, validated over `evidence/2026-11-06` and the fixtures | 1-1.5 d | `test_contracts` | revert |

Effort summary: on main before the demo about 2-2.5 days (the S0 gates, S1, S2). Optional branch work before the
demo: the bench S2b (1.5-2 days, recommended so that the teammate can work on pack code) and the seam S3a-S3d with S4
(about 6.5-8 days), all of which can slip past the demo without harm. After the demo about 8-11 days up to S9;
thermal (S10) and fault breadth (S11) as decided.

### 7.3 Work already running or paused

- The safety core and the UI initial-SOC warning are on main and on GitHub (`b6c25e8`, `f83560d`); the
  `bms_sils_uifix` worktree has been removed. S0's gates are still open.
- Worktrees on 2026-11-10 at 23:55: `bms_sils` (main, `b6c25e8`), `bms_sils_try` (detached at `b6c25e8`),
  `bms_sils_plantmod` (detached at `f43646a`). None holds uncommitted changes. Removing a worktree needs the lead's
  yes (decision ARCH-07).
- The paused implementation workflow in `bms_sils_plantmod` recorded the 2026-11-10 baseline (24 runs, MATLAB tests,
  pytest) that S0 and S1 reuse. Its own plan (a temperature output port now, overlay copying of the pack, a pack folder
  created before this design) is superseded: it resumes only after this document is approved, with its steps replaced
  by S1, S2b and S3 (decision ARCH-05).
- The baseline lived in a temporary folder outside the repository; S1 commits it to
  `tests/fixtures/closed_loop_baseline/` (decision ARCH-03).

## 8 Gates: equivalence and regression

The canonical gate machine is the team lead's laptop. Every gate runs on the candidate commit; MATLAB gates run in a
fresh worktree, whose `engine/harness/` starts empty, so a cached harness cannot hide a builder change.

Gate trees, so that like is compared with like:
- Gate worktrees are siblings of the main clone (for example `C:\Work\BMS_SILS\bms_sils_gate`), so that
  `bms_engine.data.data_root()` finds `..\data`; elsewhere `BMS_SILS_DATA` must be set. Every Tier B gate command
  passes `--adapter batch` (G-CL-SHARED alone uses its own test session).
- Before G-PY and G-A the DUT DLLs are built in that tree (`tools/build_dut_dll.ps1`), because
  `tests/python/conftest.py` (l.45-56) turns a missing-DLL skip into a failure with `BMS_REQUIRE_DLLS=1`.
- `runs/` matters: `test_report.py:73` and `test_tier_b.py:128` skip when no run folders exist. The G-PY reference is
  recorded per tree state: at `b6c25e8` the main tree (with run folders) gave 1264 passed and 2 skipped (the two
  network tests of `test_get_data.py`; figure from the `b6c25e8` commit message); a fresh worktree also skips those two
  run-folder tests, and its own count is recorded at the S0 gate.

| gate | what runs | acceptance criteria |
|---|---|---|
| G-CL closed-loop baseline | the 24 runs recorded on 2026-11-10 at `f43646a` (batch adapter): suite 1 = the 11 scenarios generated on S5 (`scenarios/generated_b/REQSET-M50T-3S4P-V0` until 2026-11-30, since then kept as byte copies in `tests/fixtures/generated_b_s5/REQSET-M50T-3S4P-V0`, which suite 1 runs) + examples 301, 302, 303 (recorded 8 PASS / 6 INCONCLUSIVE); suite 2 = 9 extra scenarios (301 at 10 and 40 degC, 301 on 4S2P, OT temperature-offset fault, CUV vmin-offset fault, temperature NaN dropout, OT ramp with a frozen temperature, synthetic mode, current noise; recorded 4 PASS / 5 INCONCLUSIVE); one `run-b` of 301 (determinism). From S1 the scenarios, CSVs and JSONs are in `tests/fixtures/closed_loop_baseline/` (CSVs and job.json as byte copies, which hold only repository-relative paths; result.json and run_record.json path-sanitised, R12); the tool is `tools/regression/compare_closed_loop.py --rejudge`, run with `--adapter batch` in a sibling worktree | signals.csv and plant.csv byte-identical in all 24 folders; job.json byte-identical; results identical (verdict, every field of every check, `plant_envelope`, `designed_outcome_met`, `applicability`); the candidate code re-judges every recorded folder to its recorded checks; exit 0. Engine facts (harness name, model hash, times) are only listed |
| G-CL-SHARED | 301 and the suite-2 current-noise scenario through `--adapter engine` in a shared MATLAB session started for the test (no other shared session running); then a job with an override root followed by one without it | CSV bytes equal the baseline; afterwards the session's path holds exactly one pack root, and `which()` resolves the vendored root for the job without the override |
| G-CL-TOL | as G-CL, on a non-canonical PC or for a pack release with `electrical_change` | identical verdicts, check ids, reason codes, trip and recovery ticks and DUT-output columns of signals.csv; plant.csv within the limits the lead signs off (ARCH-14; proposals: 0.1 mV and 1 mA on another PC; 1 microvolt and 1 microampere for a thermal-off teammate plugin on the canonical laptop) |
| G-A Tier A | the suites recorded in `runs/_safety_impl/baseline/SUMMARY.json` (git-ignored, recorded at `90ef9a5`) plus SAFETY-V0; from S1 the counts are pinned by `test_tier_a_reference.py`; `tools/regression/compare_suites.py` against the suites recorded before the step | V0 with the v2 DLL 167 PASS / 7 INCONCLUSIVE; V0 with the v1-as-v2 DLL 129 PASS / 38 FAIL / 7 INCONCLUSIVE; POC 113 PASS / 5 INCONCLUSIVE; SAFETY-V0 166 PASS / 8 INCONCLUSIVE (`tests/python/test_safety_tier_a.py` l.156); compare exit 0; kill matrix 14/14; snapshot tests pass |
| G-RJ re-judge anchors | `test_applicability.py::test_3s4p_closed_loop_suite_rejudges_exactly_as_recorded` (14 recorded 3S4P runs, every field of every check and the traceability), the K1/K2 fixture tests, `test_failure_semantics` with the recorded `RUN-20261103-0008` | pass, with no wording change |
| G-PY | full pytest with `BMS_REQUIRE_DLLS=1`, console code page 949 (until `test_app_network` decodes UTF-8), in the tree state named above | no new failure or skip against the count recorded for the same tree state at the S0 gate (main tree at `b6c25e8`: 1264 passed, 2 skipped). The 2026-11-10 count (567 passed, 4 skipped) was measured without the safety core, whose `tests/python/conftest.py` reads `BMS_REQUIRE_DLLS`, so it is not a reference |
| G-ML MATLAB | `engine/tests`: `smoke_tier_b`, `test_plant_rc_consistency`, `test_ecm_simscape_equivalence`, `test_parallel_group_equivalence`, `test_harness_cache_integrity`, `test_harness_cache_lock`, in a sibling worktree or with `BMS_SILS_DATA` set | PASS with the recorded numbers: COV trip tick 49; max 0.0004 mV (limit 3 mV); worst 0.0015 mV (limit 1 mV); max 0.0003 mV (limit 1 mV). The gate fails if `test_plant_rc_consistency` printed "WLTP profile not found" (l.61): without `..\data` it silently skips its WLTP segment |
| G-HASH | `test_safety_guardrails` (V0 `0b3d835f...`, POC `29b981b4...`, the SAFETY set bound by the concept, the 611-file manifest of `evidence/2026-11-06`, the fixture manifests), `test_scenario_hashes` (the evidence key and the LF-normalised bytes of the 479 scenario files under `scenarios/`, the 9 baseline extras and the 11 S5 copies of `tests/fixtures/generated_b_s5`: 499 rows; 481 + 9 before 2026-11-30), the snapshot tests | pass in the lead's tree and in a fresh checkout alike |
| G-JOB | job.json from the old builder and from the new one, for the 12 committed Tier B scenarios (14 before 2026-11-30), the 9 baseline extras and the 11 S5 copies of `tests/fixtures/generated_b_s5` | byte-identical |
| G-STRUCT | an order-insensitive dump of a freshly built harness: block paths, types, dialog parameters, lines, model settings, model-workspace defaults | identical to the reference dump (from S3b: identical outside the pack) |
| G-PACK | the conformance kit on a candidate plugin: static, port, electrical, loop, determinism (+ thermal) | every check of the required levels passes; report C31 attached |
| G-BOUNDARY | `test_oracle_poc_replay`, `test_module_boundaries`, `test_pack_boundary`, and from S3 `test_loop_invariants.m` | pass |
| G-REP | the report rebuilt from the same evidence before and after the change | text identical apart from time stamps (S8: plus the expected identity lines) |

Per-port equivalence (today's code path stays on main until its port passes):
- plant: G-CL on all 24 runs and the G-ML numbers; result.json facts equal apart from the new `plant` and `loop`
  blocks, the model name and hash, and times;
- sensing: the signals.csv voltage, current and temperature columns byte-identical, including the 10/40 degC, OT ramp
  with frozen temperature and synthetic-mode runs;
- sensor faults: the suite-2 fault runs and SCN-COV-CL-303 byte-identical; Tier A SENS scenarios identical;
- DUT: Tier A suites identical, kill matrix 14/14, the closed-loop status, trip, count, enable and mask columns
  byte-identical, the team-firmware fixtures of `test_failure_semantics` unchanged;
- actuator: plant.csv `i_cmd_a` byte-identical; CHK-PHYS-CUTOFF, CHK-PHYS-RESUME, CHK-REACTION-BUDGET identical;
- stimulus and job builder: G-JOB;
- recorder and evidence: run-record key sets (`OLD_RECORD_KEYS`, `OLD_RECORD_RESULTS_KEYS`), results blocks identical,
  Tier A run records identical apart from `created_utc`, `compare_suites` exit 0;
- judge: G-RJ and `compare_closed_loop.py --rejudge` on the 24 folders;
- initial state: the normaliser equals each old reader on every committed scenario and fixture;
- report: G-REP.

Gates per step (x = required):

| step | G-CL | G-CL-SHARED | G-A | G-RJ | G-PY | G-ML | G-HASH | G-JOB | G-STRUCT | G-PACK | G-BOUNDARY | G-REP |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S0 | x | | x | x | x | | x | | | | | |
| S1 | | | | | x | | x | | | | x | |
| S2b (branch) | | | | | x | | | | | bench | | |
| S3a | x | x | | x | x | x | | | x | | x | |
| S3b | x | | | | | | | | x | | | |
| S3c / S4 | | | | | | | | | | x | | |
| S3d | | | | x | x | | | x | | | x | |
| S5 | x | x | x | x | x | x | x | | x | | x | x |
| S6 | re-judge + 3 runs | x | x | x | x | | | | | | x | |
| S7 | 3 runs | | | x | x | | x | x | | | x | |
| S8 | | | | | x | | | | | | x | x |
| S9 | loop level | | | | x | | | | | x | | |
| S10 | thermal off: x | | x | x | x | x | x | | | thermal | x | |
| S11 | v1 jobs: x | | x | x | x | | x | | | | x | |
| S12 | | | | | x | | | | | | x | |

## 9 Rules for Claude

These rules go into `CLAUDE.md` of both repositories (S1 for the platform, S2 for the pack repository). The team lead
and the teammate are new to GitHub; Claude does every git step. The platform's root `CLAUDE.md` holds the short,
imperative form of 9.1, 9.2, 9.4 and 9.5; this section gives the full text and the reasons.

### 9.1 Both repositories

1. Replies to the users in Korean; code, repository documents and commit messages in English; team documents carry a
   Korean summary.
2. Before any git command, confirm the repository with `git rev-parse --show-toplevel` and run git as
   `git -C <clone>`. `C:\Work\BMS_SILS` itself holds an empty git repository (created 2026-09-07, no commits, decision
   ARCH-07): a git command run there would act on the whole folder, private folders included.
3. Before a git command that changes something, say in one Korean sentence what it does and why; show `git status` and
   `git diff --stat` before, and the result after.
4. Never commit to main and never push main directly (on 2026-11-10 two commits were made on main and pushed without a
   pull request; from S1 this rule is in `CLAUDE.md`). One topic per branch, made from an updated main:
   `lead/<topic>` in the platform, `<teammate name>/<topic>` in the pack repository. One worktree per parallel task
   (`git worktree add`, as a sibling folder); never switch branches in a tree that holds uncommitted work. One Claude
   session per working tree: at "작업 시작" Claude writes a lock file in the tree's git folder
   (`<git rev-parse --git-dir>/claude-session.lock`, never tracked) with the session and the time, and stops and asks
   when another session's lock is there; it removes the lock when the task ends. `git worktree list` is part of every
   "작업 시작" report; removing a worktree needs an explicit yes, after Claude has shown that it holds no uncommitted
   work.
5. Stage files by explicit path; never `git add -A` or `git add .`. Never commit `runs/`, `build/`, `reports/*.html`,
   `data/`, `engine/harness/`, `slprj/`, `*.slxc`, `Output/`, `slcov_output/`, coverage outputs, datasets, passwords or
   tokens, or the LG datasheet PDF outside the platform. Never stage a file larger than 10 MB without the lead's
   decision (GitHub refuses files over 100 MB, and the pack repository will hold `.mat`, `.slx` and thermal data).
6. Keep LF line endings (`.gitattributes`). If `git diff` shows whole-file changes, stop: a line-ending conversion
   would break byte-pinned files (plant files, requirement sets, scenarios, fixtures). Because git normalises line
   endings, `git diff` does not show a CRLF working copy; before a commit Claude also runs `git ls-files --eol` on the
   byte-pinned paths (`requirements/*.yaml`, `engine/plant/`, `tests/fixtures/`, `contracts/testvectors/`) and stops
   when a text-normalised file there shows `w/crlf` (fixture folders marked `-text` keep their bytes as stored).
7. Before asking to merge, run the gates of every module touched (9.4) and write them with their results into the
   commit body. Never `--no-verify`. When a gate fails, stop and report; never edit a test, snapshot, fixture,
   baseline or expected value to make a gate pass without the team lead's decision.
8. Commit messages: a short English subject; a body with what, why, the gates and their results; the attribution
   lines the session's instructions give.
9. Push with `git push -u origin <branch>`. GitHub CLI is not installed on the lead's laptop (checked 2026-11-10).
   Recommended (ARCH-06): install it once (`winget install GitHub.cli`, then `gh auth login` in the browser), after which
   Claude opens the pull request with `gh pr create`. Without it, Claude gives the link
   `https://github.com/<owner>/<repo>/compare/main...<branch>?expand=1` with a ready title and description (English,
   Korean summary, gates), and the person who asked clicks "Create pull request".
10. Merge only after the reviewer said yes in the session or on the pull request (platform: the lead; pack: the
    teammate, and the lead for anything that touches a contract), with a merge commit: with `gh`, Claude runs
    `gh pr merge --merge --delete-branch`; without it, the reviewer clicks "Merge pull request" and "Confirm merge" in
    the browser. Then `git switch main`, `git pull --ff-only`.
11. Never without an explicit, specific yes in this session: force push; `git reset --hard`; rebase or amend of
    anything pushed; discarding changes (`git checkout -- <file>`, `git restore`); `git clean` (list first);
    `git stash drop`; deleting a branch with unmerged work; moving or deleting a pushed tag. Uncommitted work is never
    discarded.
12. Conflicts: stop, show the files and both versions in plain Korean, resolve only as the user chooses, test again.
13. Tags only on request: `platform-vX.Y.Z` and `demo-<date>` by the lead, `pack-vX.Y.Z` by the teammate; always
    annotated.
14. Tools: MATLAB R2026a by its full path (`C:\Program Files\MATLAB\R2026a\bin\matlab.exe`; R2025a is also on the
    lead's PATH); one repository per MATLAB session (a fresh `matlab -batch`, or `restoredefaultpath` before `cd`);
    Python 3.12 with `-P` (`py -3.12 -P`, or the python.org per-user install by its full path
    `%LOCALAPPDATA%\Programs\Python\Python312\python.exe -P`)
    and `PYTHONPATH` set to the clone root, because `-P` keeps the current folder off `sys.path`.
    Shared sessions: the default adapter `auto` joins any shared MATLAB session and points it at the calling tree
    (`adapters/engine.py:get_engine` l.72-73). So every Tier B command (`run-b`, `suite-b`, the kit, the comparison
    tools) outside the demo clone passes `--adapter batch`; no worktree starts the UI or `shareEngine` while a shared
    session exists; and before the demo Claude checks `which('bms_engine.run_job')` in the shared session and restarts
    the session when it points outside the demo clone.
15. Wording: no claim words about standards or regulations in any text; `bms_core/safety_vocab.py:find_forbidden`
    (the D-17 word lists) must find nothing.

### 9.2 Platform repository (the lead's sessions)

1. `CLAUDE.md` points to `contracts/modules.yaml` and this document. Each task names its modules; a change needed in
   another module stops and becomes a separate change.
2. Guarded paths, changed only on an explicit lead decision in the session plus the named gates:
   - `requirements/REQSET-M50T-3S4P-V0.yaml` and `REQSET-POC-ILLUSTRATIVE.yaml`: never (new versions are new files);
   - `evidence/**`, `tests/fixtures/rejudge/**`: never;
   - `tests/fixtures/closed_loop_baseline/**`: only when the lead approves a new baseline;
   - `engine/plant/**`: only through the identification study and `test_ident_m50t_real`;
   - `scenarios/generated*/**`: only by running the generators after a version bump, with the snapshot tests;
   - `requirements/safety/**`, `docs/safety/**`: only for the lead's recorded decisions, with D-12 approvals
     (`tools/safety/apply_approvals.py`);
   - `dut/interface/bms_dut_v2.h`: never (a new interface is a new file);
   - `contracts/**`: version bump and changelog, producer and consumers in the same pull request, and a note for the
     teammate when the pack side is affected;
   - `engine/plugins/pack/**` and `plugins.lock.json`: only through `tools/plugins/import_pack.py`; the reference
     plugin `m50t_rc2h` is frozen and pinned in the lock (a change is a lead decision with G-CL and G-ML);
   - `battery_lib/**`, `legacy/**`, the root PoC `.m` files and `scenarios/*.m` (LEGACY): never; removal only by a
     lead decision after the demo.
3. Demo freeze 11/15 to 11/25: demo fixes only, each with the full gate set; no pack import; no harness-builder
   change; refactoring only on `lead/*` branches in worktrees.
4. A teammate session never commits here. If the teammate needs a platform change, Claude writes the request text
   for the lead.
5. Never read `C:\Work\BMS_SILS\safety_research_internal`.

### 9.3 Pack repository (the teammate's sessions)

1. Editable: `plugins/**`, `layouts/**`, `tools/layout_editor/**`, `tools/pack_check.ps1`, `docs/**`, `tests/**`,
   `CHANGELOG.md`. Read-only: `platform.lock` (changed only when the lead names a new platform tag) and
   `.gitattributes`.
2. Never: a `+bms_engine` package; `bms_engine.*` calls; model-level settings; reserved variable names; copies of
   platform code, contracts, evidence, runs, data or the LG datasheet PDF.
3. The platform clone is read-only in the git sense: only `git fetch`, `git switch --detach <tag in platform.lock>`
   and `git status`, no edit of a tracked file and no commit. The git-ignored outputs that runs write there (`runs/`,
   `engine/harness/`, `build/`, `slprj/`, root `*.slxc`) are expected. Before switching to another tag Claude lists and
   deletes the harness caches and the library (section 6.6). Claude refuses any other edit or commit there and writes
   a request for the lead instead. Every Tier B command there passes `--adapter batch`.
4. Every change bumps the version in `manifest.json` (patch: no output changes; minor: a new optional capability or
   option with today's behaviour when absent; major: a contract or electrical change, only after the lead agreed) and
   sets `electrical_change`. When the generated library changes, its name or structure key changes too.
5. Before a pull request: `tools/pack_check.ps1` at the pinned platform tag (static, port, electrical; loop and
   determinism before a release; thermal for thermal plugins); its summary goes into the pull request in English with
   a Korean line.
6. Thermal parameters live only in `plugins/<id>/data/` with provenance (source, citation, licence, method) listed
   under `parameter_files` in the manifest; only data whose licence allows use and redistribution with attribution
   (for example CC BY 4.0, as `docs/data_manifest.yaml` records for the identification datasets); no public datasets
   in git; every third-party library of the layout editor is listed with its licence in `THIRD_PARTY.md`; no
   wall-clock times or absolute paths in committed files.
7. Runs with the local override (`--pack-dir`, `BMS_PACK_DIR`) are development evidence only and are never presented
   as platform results.

### 9.4 Per module: who changes it and which gates run before the merge

| module | changed in | gates before merge | special rules |
|---|---|---|---|
| CON | lead sessions | G-PY (`test_contracts`), G-BOUNDARY | version bump + changelog; a pack-facing contract also needs a new platform tag and a `platform.lock` move in the pack repository |
| REQ | lead | G-HASH, G-RJ, G-A | new sets as new files only |
| CELL | lead (lead's laptop only) | `test_ident_m50t_real`, MATLAB ident tests, `test_generator_b`; then regenerate `generated_b`, G-CL | never ship `m50t_s0.json`; LF only |
| PACK (reference, vendored) | lead, through the import tool only | G-PACK, G-ML, G-CL | the reference plugin is frozen |
| PACK, LAYOUT (pack repository) | teammate | `pack_check.ps1` (G-PACK levels; G-CL-TOL on the teammate's PC) | 9.3 |
| PHOST, INIT, FLT | lead | unit tests, G-HASH, G-JOB, G-CL when job bytes or the injector can change, G-PY | injector change: bump `builder_version` until S3; from S3 the injector's SHA-256 is in the harness signature |
| SCN, GEN | lead | G-HASH, G-A, snapshot tests | generator change: GEN_VERSION bump and snapshot regeneration in the same commit, with the lead's approval |
| LOOP, SENSE, ACT (and the MATLAB parts of FLT and DUT) | lead | G-STRUCT, G-CL (fresh sibling worktree, `--adapter batch`), G-CL-SHARED when path or session handling changes, G-ML | until S3 any harness-structure change bumps `builder_version`; from S3 the builder files' SHA-256 enter the signature as well |
| DUT, DCFG | lead | `test_dut_build`, `test_failure_semantics`, G-A | builder change bumps `BUILDER_VERSION` and rebuilds `build/`; example DLLs byte-identical |
| ORC, JDG | lead | G-BOUNDARY, G-RJ, G-A, `compare_closed_loop.py --rejudge` | no change of check order, ids or reason text; never widen the oracle allow-list (ARCH-13) |
| SAF | lead | `test_safety_*`, `test_settings`, G-HASH | a recorded lead decision first |
| EVD | lead | `compare_suites` exit 0, record key-set tests, G-RJ | `OLD_RECORD_KEYS` stay |
| RPT | lead | `test_report`, G-REP | |
| RUN, CLI, UI (and the RUN tools) | lead | `test_failure_semantics`, `test_generated_suite`, `test_app_*`, `test_healthcheck`, G-PY; for the tools, the gates they serve (G-CL, G-PACK) | pinned UI labels and widget keys stay; monkeypatched seams keep working (M21) |
| LEGACY | nobody | none | frozen; removal only by a lead decision after the demo |

### 9.5 What Claude does on the six requests

**"작업 시작" (start work)**
1. Confirm the repository (rule 9.1-2). Check the session lock (rule 9.1-4); stop and ask if another session holds
   it, else write it. Run `git status`, `git log -1 --oneline`, `git fetch` and `git worktree list`. Report in
   Korean: the branch, uncommitted changes (and whether Claude made them in this session), whether `origin/main`
   moved, open branches, the worktrees and whether a shared MATLAB session is running.
2. If the working tree holds changes Claude did not make in this session, ask before doing anything.
3. Name the modules the task touches and check ownership: in a teammate session, only the pack repository; in the
   platform during the freeze, only approved demo fixes.
4. If the tree is clean: `git switch main`, `git pull --ff-only`, `git switch -c <prefix>/<topic>` (or a new worktree
   for a parallel task).
5. Say which gates will run before the merge (9.4).

**"커밋해줘" (commit)**
1. Show `git status` and `git diff --stat`; stop on whole-file changes, forbidden paths, a file over 10 MB, or
   `w/crlf` on a byte-pinned path in `git ls-files --eol` (rules 9.1-5 and 9.1-6).
2. If the branch is main, create a topic branch first; the changes come along.
3. Run the gates of the touched modules; on a failure, stop and report in Korean.
4. Stage by explicit path; show `git diff --cached --stat`.
5. Commit (English subject; body with what, why, gates and results; the session's attribution lines).
6. Report in Korean: the commit hash, the files and the gate results.

**"올려줘" (push and open a pull request)**
1. Check: not on main; the gates of the last commit passed; `git fetch`. If main moved, merge main into the branch
   (no rebase of pushed work) and rerun the gates.
2. `git push -u origin <branch>`.
3. With `gh` (ARCH-06): `gh pr create` with a ready title and description. Without it: the compare link plus the ready
   text, and the user clicks "Create pull request". Say who reviews.
4. After the reviewer's yes: with `gh`, `gh pr merge --merge --delete-branch`; without it, the reviewer clicks "Merge
   pull request" -> "Confirm merge" on GitHub (a merge commit; never squash or rebase). Then locally
   `git switch main`, `git pull --ff-only`, `git branch -d <branch>`.

**"릴리스 만들어줘" (make a release)**
- Pack repository: on an updated main after the merge, run `tools/pack_check.ps1` with every level the release needs;
  check `manifest.json` (version, `electrical_change`) and `CHANGELOG.md`; propose the version (patch, minor, major)
  and ask; create the annotated tag `pack-vX.Y.Z`; push the tag; write the release notes (English with a Korean
  summary: contract version, `electrical_change`, new options and their defaults, the conformance summary); give the
  teammate a short message for the lead that names the tag.
- Platform: only when the lead asks: `platform-vX.Y.Z` or `demo-<date>` on the named commit after the full gate set;
  annotated; pushed; plus the text the teammate needs to move `platform.lock`.

**"가져와줘" (import or update)**
- Platform (lead): import a pack release. Ask for the tag if it is missing. Refuse during the freeze and say why.
  Branch `lead/pack-<id>-vX.Y.Z`; `tools/plugins/import_pack.py --repo <pack repo> --tag <tag>`; G-PACK, G-ML, G-CL
  (G-CL-TOL and the lead's review when `electrical_change` is true), G-PY; commit the vendored files,
  `plugins.lock.json` and the conformance report; push; compare link. The default pack does not change (ARCH-10).
- Pack repository (teammate): update the read-only platform clone to the tag in `platform.lock`
  (`git -C <platform clone> fetch --tags`; list and delete the harness caches and the library of section 6.6;
  `git -C <platform clone> switch --detach <tag>`) and pull the pack repository's main with `--ff-only`; nothing else
  in the platform clone.

**"폐루프로 확인해줘" (check in the closed loop)**
- Platform (lead): a quick check is one `run-b` of SCN-COV-CL-301 with `--adapter batch`, compared with the baseline
  folder; the full check is G-CL in a fresh sibling worktree (24 runs, about 35 minutes) with
  `compare_closed_loop.py --rejudge`. Report a Korean table: per scenario the verdict and "identical" or the file and
  field that differ. During the freeze, never delete the demo laptop's harness cache; use a fresh worktree.
- Pack repository (teammate): with the bench tag of S2b, run the kit's static, port and electrical levels on the
  plugin; with a platform tag that has the plant port, run SCN-COV-CL-301 with the override (`--pack-plugin`,
  `--pack-dir`, `--adapter batch`), then the kit's loop level (14 scenarios) against
  `tests/fixtures/closed_loop_baseline` in tolerance mode (G-CL-TOL). Report in Korean whether every DUT-behaviour
  check is identical and the largest voltage and current differences. Label the results as override runs.

## 10 Risks

| # | risk | mitigation |
|---|---|---|
| 1 | Extracting the pack changes the numbers: block creation order (the sign gain), defaults, a library rebuild or the subsystem level move the last digits of plant.csv or a trip tick. Whether a subsystem keeps plant.csv bytes was not verified (map M1). | Two gated steps on a branch (S3a move with no model change, S3b wrap); G-STRUCT and the byte gate G-CL with a fresh cache; a tolerance only by a lead decision (ARCH-14); nothing merges before the demo. |
| 2 | A stale pack or loop is reused silently: the harness signature holds only the library name and a hand-bumped builder version (`build_harness.m` l.127-131), `build_pack_library.m` reuses files by name (l.45-48), the injector is in no key, cached harnesses keep a live link to the library, and caches survive a tag switch or a rollback (also as root `*.slxc` and `slprj/`). | Pack identity (tree SHA-256 over every file of an override root, PHOST's structural SHA-256) and the SHA-256 of the kernel's builder files in the signature; a library sidecar checked against PHOST's value; cache deletion on every tag switch and MATLAB rollback (sections 6.6, 7); a healthcheck row for stale harnesses. |
| 3 | The demo's shared MATLAB session is re-pointed by any other tree: with the default adapter `auto`, a `run-b`, `suite-b` or UI job from another clone or worktree joins the shared session and runs `cd` and `addpath` of its own tree there (`adapters/__init__.py:choose_adapter` l.18-24, `adapters/engine.py:get_engine` l.72-73); the connected demo UI then runs that tree's `+bms_engine` with no visible sign. Three other worktrees exist today, and seam work may run on the same laptop during the freeze. Override roots add the same problem for packs. | Now: rule 9.1-14 (`--adapter batch` outside the demo clone; no UI or `shareEngine` from another tree while a shared session exists; the `which('bms_engine.run_job')` check in the demo pre-flight). After the demo: `get_engine` refuses a foreign shared session and `batch` becomes the default outside the demo clone (S6). For packs: the pack root travels in job.json and `bms_engine.pack_root` asserts it with `which()`; G-CL-SHARED. |
| 4 | GitHub permissions: a personal private repository cannot have read-only collaborators, the free plan cannot protect main, and the teammate can push to the platform today. | Organization with the teammate on Read (ARCH-01); merge-commit-only settings; CLAUDE.md rules; the import gate as the hard control. |
| 5 | Beginner git accidents: committed runs or data, files too large for GitHub, CRLF conversions that break byte-pinned files, force pushes, lost uncommitted work, two sessions in one tree, git run in the wrong folder (the empty repository in `C:\Work\BMS_SILS`). | Claude does every git step under section 9: repository check, session lock, explicit staging, the 10 MB guard, whole-file-diff stop and `git ls-files --eol` check, forbidden-command list, Korean explanation before each change, `.gitattributes`; `gh` so that nobody has to click through GitHub (ARCH-06); ARCH-07. |
| 6 | Bytes differ between PCs (MKL, CPU, MATLAB update); byte identity of plant files and closed-loop CSVs is shown only on the lead's laptop. | The lead's laptop is the canonical gate machine; other PCs use G-CL-TOL with identical verdicts. |
| 7 | Evidence-key drift: a new ScenarioSpec or Fault field serialised at its default changes the hash of every affected scenario (36 SENS scenarios per M50T set plus SCN-COV-CL-303 for one Fault field). | Drop-when-default rule; `test_scenario_hashes.py` pins all files. |
| 8 | Splitting `tier_b.py` and `evidence/suite.py` changes check order or reason text, which the re-judge anchors compare field by field; tests monkeypatch about 30 seams (`bms_core.tier_b.run_tier_b` in four app tests and `test_run_ids`, `run_ids.new_run_dir`, `cli.ROOT`, the adapters) that work only because callers look the names up at call time; six app test files load `app/streamlit_app.py` by path and three safety tests read source files by path. | Move code without rewording; G-RJ in every judging pull request; moved code reaches the seams through the old module attribute at call time, or the tests move in the same pull request; fakes assert they were called; ROOT patches assert the real `runs/` is untouched; `app/streamlit_app.py` and the safety module paths stay. |
| 9 | Schedule: the 11/14 freeze leaves three working days, and demo preparation needs the same laptop and MATLAB. | Only the S0 gates, S1 and S2 touch main; S2b, S3 and S4 are optional, on branches and in the new repository, and can slip past the demo (ARCH-02). |
| 10 | Parallel work in one working tree: on 2026-11-10 two sessions wrote the main tree within minutes, and two commits went to main and to GitHub without a pull request. | One Claude session per tree (the session lock of rule 9.1-4); a worktree per task; the rules of section 9 in `CLAUDE.md` from S1; the plantmod workflow resumes only with this plan (ARCH-05). |
| 11 | Thermal semantics: every stage declares electrical validity [25, 25] degC, so any heating makes voltage outcome bounds PLANT_OUT_OF_VALIDITY; one v2 temperature input cannot serve OT (hottest cell) and UT (coldest cell) at once; `pack.temperature_c` has four roles today. | Thermal off by default; the DUT temperature keeps the stimulus path; ARCH-15 and ARCH-16 before thermal runs count as evidence. |
| 12 | A pack changes what the DUT sees for the wrong reason (sign, units, an ignored initial state, current not imposed, an algebraic loop). | Port checks at build time, the kit's port and loop levels, facts flags for every ignored input, identical DUT-behaviour checks for thermal-off releases. |
| 13 | Plugin code runs in the same MATLAB session as the harness and could edit kernel blocks. | Plant-port functions only; the kernel's block-list and parameter check after `build`; the namespace check; imports reviewed by the lead; no Python from the pack repository. |
| 14 | Two runs of one scenario on different pack code share the evidence key, and SR-14 compares set id, verdicts, scenario SHA-256 and DUT build only (`safety_rollup.py:read_evidence`). | Pack identity as run information in result.json and the run record; SR-14 also reports several pack identities under one key (information); `compare_suites` and `compare_closed_loop` list the pack identity of each side; a changed pack configuration is a derived scenario, never a run argument; override runs are never evidence (ARCH-11, ARCH-12, ARCH-19). |
| 15 | The teammate's environment is unverified: MATLAB R2026a with Simscape Battery and Simulink Coverage licences, a C compiler that Simulink custom code can use, Python 3.12, disk and RAM for harness builds. | The PC check in S2; the healthcheck on the teammate's PC; `--no-coverage` when Coverage is missing; without MSVC the example DUT still runs, team firmware is INCONCLUSIVE (DUT_BUILD_FAILED). |
| 16 | Oracle independence erodes: contract modules imported into the oracle, or whole jobs with DUT parameters passed to it. | The allow-list stays (ARCH-13); the DEBT-04 fix under G-RJ; SR-13 on oracle views. |
| 17 | The 2026-11-10 baseline lived only in a temporary folder outside the repository. | S1 commits it to `tests/fixtures/closed_loop_baseline/` with a manifest and `* -text` (ARCH-03). |
| 18 | UI page 5 replaces every queued closed-loop scenario's pack (`app/streamlit_app.py:_closed_loop_spec`); with plugins it could also run another plugin than designed. | Demo evidence comes from the CLI suite runs (`docs/demo_script.md` step 5 shows the pre-computed run and says not to queue the example on page 5); derived scenarios in S8 (ARCH-19). |
| 19 | Large packs and thermal models are slow (16S8P: 395 s for 4 s simulated), beyond the UI's 1200 s job timeout. | `tested_sizes` in the manifest; a UI warning; reduced models later (G25). |
| 20 | Contract drift between the repositories (an old pinned platform tag, an unannounced minor change). | `platform.lock`, contract version checks when a plugin is resolved, release notes on both sides. |
| 21 | A plugin decides what the validity gate lets through: if pack code wrote `cell_validity` or `cell_capacity_ah`, a wider map or another capacity would turn INCONCLUSIVE outcome bounds into PASS or FAIL (`tier_b.py:run_plant_envelope` l.147-163, `plant_validity.gate_plant_dependent` l.410-444). | The kernel writes every `cell_*` fact from the cell struct it loaded; `facts()` fills only the `plant` block and the kernel refuses other keys; a `thermal_validity` counts only from a release the lead imported (M11, C16, C26). |
| 22 | Contract mismatches look like ordinary engine errors: until S3d/S7 an unknown key is ignored and an error inside MATLAB ends as CHK-ENGINE SIMULATION_ERROR with exit 0 (`cli.py:exit_code` l.61-69). | The Python key check and CHK-PACK with exit 2 from S3d (section 3.1); the kit fails on them; the teammate's clone pins a tag that has the check. |
| 23 | Gate results depend on the tree: DLLs missing in a fresh worktree, `runs/` empty or not, `..\data` present or not, CRLF working copies of scenario files (477 of 485 files under `scenarios/` in the lead's tree). | The gate trees of section 8 (sibling worktrees, DLLs built, counts recorded per tree state, WLTP not skipped); hash pins on `ScenarioSpec.sha256()` and LF-normalised bytes; the `git ls-files --eol` check before commits. |
| 24 | Committed fixtures leak machine paths and session folders (the baseline's result.json and run_record.json hold absolute paths of the lead's laptop: the `bms_sils_plantmod` worktree and temporary session folders). | The sanitiser of R12 for new fixtures; CSVs and job.json stay byte copies; existing fixtures and `evidence/2026-11-06` keep their bytes. |
| 25 | Thermal expectations exceed the model: a thermal plugin cannot change electrical behaviour while the cell tables are flat over temperature and validated at 25 degC only. | The thermal scope of section 5; temperature-dependent cell data is a CELL identification task; ARCH-15..ARCH-17 before thermal runs count as evidence. |

## 11 Decisions for the team lead

**Decided on 2026-11-11.** The team lead approved this design with all its recommendations: ARCH-01 option A,
ARCH-02..ARCH-07 as recommended, and the defaults ARCH-08..ARCH-13. ARCH-14..ARCH-20 stay open; each is decided
before the work it gates. The options below are kept as they were put to the lead.

Recommended answers are marked. One "yes" can approve ARCH-08..ARCH-13 together. The architecture decisions are numbered
ARCH-01..ARCH-20, so they cannot be confused with the project's recorded decisions D-01..D-20 (for example D-12 for
approvals and D-20 for the settings).

Needed now (before the 11/14 freeze):
- **ARCH-01 GitHub structure.** (A, recommended) a free organization owns both repositories; the teammate gets Read on the
  platform and Write on the pack repository. (B) personal account; a read-only deploy key for the platform. (C) write
  on both, read-only by rule only.
- **ARCH-02 Timing.** (Recommended) S0 is the only change of main's demo path before 11/25 (already on main; its gates run
  on 11/11); after it only approved demo fixes; S1 and S2 land by 11/14 (documents, tests, fixtures, GitHub set-up);
  the pack bench (S2b), the seam (S3) and the teammate's first plugin (S4) run on branches and in the pack repository
  only if the laptop is free, never while the demo's shared MATLAB session is in use, and merge after the demo.
  (Alternatives: no branch work before the demo, which leaves the teammate without a way to run pack code until after
  the demo; or merge the seam before 11/14 if it is byte-identical by 11/13, which this design does not recommend.)
- **ARCH-03 Baseline.** (Recommended) commit the 2026-11-10 closed-loop baseline to `tests/fixtures/closed_loop_baseline/`
  as the reference of G-CL: the CSVs and job.json of the 24 run folders as byte copies, their result.json and
  run_record.json with machine paths replaced by placeholders (R12), no coverage, about 2.3 MB, plus the 9 extra
  scenarios and `MANIFEST.tsv` with original and stored hashes. (Alternative: a dated `evidence/` snapshot only.)
- **ARCH-04 S0 scope and the settings flow.** S0 is in git already (`f83560d`, `b6c25e8`); (recommended) accept it when its
  gates pass, and let CLI and UI start calling `settings.prepare` and the roll-up after the demo, through RUN's
  `prepare_run`, with one source of DUT parameters per run (the settings table when one is given, else the page-3
  derivation; the run record names the source). (Alternative: wire them before the freeze.)
- **ARCH-05 Paused implementation workflow (`bms_sils_plantmod`).** (Recommended) keep its baseline; resume it only after
  this document is approved, with its steps replaced by S1, S2b and S3 (its earlier plan, with a temperature output
  port now and overlay copying of the pack, is superseded).
- **ARCH-06 GitHub CLI.** (Recommended) install `gh` once on the lead's laptop (and on the teammate's PC) with a browser
  sign-in, so that Claude opens and, after the reviewer's yes, merges pull requests and nobody has to work in the
  GitHub web pages. (Alternative: the compare-link procedure; then the user clicks "Create pull request" and the
  reviewer clicks "Merge pull request".)
- **ARCH-07 Clean-up.** The empty git repository in `C:\Work\BMS_SILS` (created 2026-09-07, no commits, no remote):
  (recommended) remove its `.git` folder after you confirm it is unused; until then Claude checks the repository root
  before every git command. The worktrees `bms_sils_try` (at `b6c25e8`) and `bms_sils_plantmod` (at `f43646a`, kept
  for ARCH-05): Claude removes a worktree only after your yes and after showing that it holds no uncommitted work.

Recommended defaults (one "yes" covers all six):
- **ARCH-08** Identification stays in the platform repository (no third repository).
- **ARCH-09** Pack releases enter the platform as a vendored copy with `plugins.lock.json` and a conformance report,
  including a licence check of every data file (not a git submodule, not a local path).
- **ARCH-10** The default pack stays the reference `m50t_rc2h`, pinned file by file in `plugins.lock.json`, until a
  teammate plugin passes every gate and you switch the lock explicitly.
- **ARCH-11** Runs with a local, unreleased pack (override) are development evidence only, never demo or release
  evidence.
- **ARCH-12** The evidence key stays (requirement set id, scenario id, scenario SHA-256); the pack identity is run
  information next to it, and SR-14 reports one key run on several pack identities.
- **ARCH-13** The oracle's import allow-list stays exactly as today; the oracle keeps its own readers, tested against the
  shared test vectors.

Later (before the work they gate):
- **ARCH-14 Tolerance policy.** Limits for G-CL-TOL on other PCs (proposal 0.1 mV and 1 mA) and for thermal-off teammate
  plugins on the canonical laptop (proposal 1 microvolt and 1 microampere, with signals.csv and every verdict
  identical); and what happens if the wrap step S3b changes plant.csv digits (accept the tolerance for that step, or
  keep S3a and wrap later). The reference plugin stays byte-identical.
- **ARCH-15 Temperature with a thermal pack.** Which temperature selects requirement applicability and the DUT
  calibration region (proposal: the declared start temperature, with a requirement judged only until a cell leaves its
  range); what feeds the single DUT temperature input (proposal: the stimulus override when given, else a declared
  reduction chosen per scenario: hottest cell for OT, coldest for UT; DEV-06, AoU-03a/03b); whether a thermal run may
  leave the electrical validity [25, 25] degC.
- **ARCH-16 Temperature outcome rows** (hottest cell <= 60 degC; coldest cell >= 0 degC while charging) in a new
  requirement set version and the concept's `l2_check`; REQSET-M50T-3S4P-V0 stays byte-identical.
- **ARCH-17 The teammate's first release**: layout and spacing with thermal off (recommended) before any thermal model; a
  thermal model needs thermal data with a licence that allows its use (for example the optional Zenodo 6421061 cooling
  data, CC BY 4.0 in `docs/data_manifest.yaml`) and a declared thermal validity, and it changes temperatures only,
  not the electrical behaviour (thermal scope, section 5).
- **ARCH-18 Fault-injection credit** in the safety roll-up from the faults a run actually had (job faults) instead of the
  family names SENS and FS.
- **ARCH-19 UI page 5**: replace the silent pack replacement by derived scenarios with their own id and hash (or an
  explicit choice per run).
- **ARCH-20 AFE sensing node**: when a pack adds interconnect or busbar resistance, what the AFE measures (cell terminals
  or group terminals), declared in the manifest.

**S1 as built (2026-11-11).** Step S1 followed this document; these are the differences and the facts found on the
way (the rest of the text is unchanged):

- Repository: `origin` is `https://github.com/bms-sils-team/BMS-sils-Application.git` on 2026-11-11, so the platform
  repository belongs to the organization `bms-sils-team` (ARCH-01 option A), while the scope line, section 6.1 and
  Appendix A still name the earlier owner `hyunsue010381-rgb`; `contracts/modules.yaml` names the organization. GitHub
  CLI is installed on the lead's laptop (version 2.103.3, through winget), so the "not installed" of rule 9.1-9 is
  history; its sign-in was not checked.
- Contracts: C03 and C04 got their folders in S1, as table 3.2 says (`contracts/plant_file/1/`,
  `contracts/scenario/1/`), although the S1 row of 7.1 does not list them; `tests/python/test_contracts.py` validates
  the 490 scenario files (M01; 499 since 2026-11-30: 9 generated on S7 in place of 11, plus the 11 frozen S5 copies)
  and the 8 plant files (9 since 2026-11-30). `bms_core/contracts/` comes with the first code that reads a
  contract (S3d): S1 adds no product code, so until then the readers and validators of CON live in
  `tests/python/test_contracts.py`. `contracts/modules.yaml` differs from Appendix A in four places
  (`contracts/modules/1/CHANGELOG.md`).
- Baseline fixture: 135 files, 2.54 MB (the S1 row said about 2.3 MB; the two suite results, 0.17 MB, were added for
  the suite comparison and `--rejudge`). The root `.gitignore` ignores every folder named `runs/`, which would leave
  `suite1/runs/` and `suite2/runs/` (23 of the 24 runs) out of a commit without a message; the fixture's own
  `.gitignore` (`!runs/`, written by `--freeze`) keeps them, and two tests check with git that no file of
  `contracts/` and `tests/fixtures/` is ignored.
- Tier A references: `tests/python/test_tier_a_reference.py` pins V0 with the v2 DLL, V0 with the v1-as-v2 DLL and POC
  through the command line, each with its counts, its FAIL and INCONCLUSIVE scenarios, a verdict digest and a
  check-level digest (for V0 with the v2 DLL the `V0_SUITE_DIGEST` of `test_safety_suite_integration.py`); SAFETY-V0
  stays pinned in `test_safety_tier_a.py` and `test_safety_suite_integration.py`.
- Rules for Claude: `CLAUDE.md` applies rule 9.1-11 in a stricter form (never force push and never rewrite pushed
  history, also not after a yes) and adds the teammate's read-only rules of 9.3-3 for the platform clone, the steps in
  a linked worktree and the order of commit and MATLAB gates (the MATLAB gates and G-CL run in a fresh worktree of the
  commit, before the push).
- Rule 9.2-5 (never read `safety_research_internal`) and decision D-18 8-5 (Claude redacts the research notes at the
  lead's request before they are shared) differed; on 2026-11-11 the recorded decision D-18 was applied: `CLAUDE.md`
  keeps "never read" with the one exception of a redaction the lead explicitly asks for, copying nothing out.
- Follow-ups found in S1: several faults with different keys in one job are untested in MATLAB and would most likely
  fail (`contracts/job/1/README.md`); S3 runs one such job. The root `.gitignore` pattern `data/` would also ignore
  `engine/plugins/pack/<id>/data/` (the parameter files of a pack release, sections 6.1 and 6.5); S3d, which adds the
  import tool, adds an exception for that folder.

## Appendix A: module map (`contracts/modules.yaml`, as approved)

Checked on 2026-11-10 against `b6c25e8` by the reviser's prototype of the boundary test
(a working file outside the repository; it read this block, parsed the source with `ast` and imported nothing from
the repository): every Python file has an owner and every listed name exists; no allowance points
to the same or a higher layer; no cycle; 365 import edges resolved per imported name; 8 mixed files, each a listed
debt; 11 departures, all matched by the import-level debts DEBT-02, -03, -05, -15 and -16; 0 problems. A test run with
the EVD and RPT name lists shortened and one mixed-file debt removed reported exactly those three gaps.

From S1 the machine-readable map is the file `contracts/modules.yaml`, which `tests/python/test_module_boundaries.py`
reads. It starts from the block below; later steps change the file, not this appendix. The block is the map as
approved on 2026-11-11; where the two differ, `contracts/modules.yaml` holds. The file already differs in four places
for the S1 state; `contracts/modules/1/CHANGELOG.md` lists them.

```yaml
# Module map of the BMS SILS platform (revised 2026-11-10 after the review; approved by the team lead on 2026-11-11).
# Machine-readable input for tests/python/test_module_boundaries.py (S1). Paths are relative to the platform
# repository unless repo is "pack". Names and lines were checked against commit b6c25e8 (main, 2026-11-10).
# "target" is where the code lives after the demo; no file moves before 2026-11-25.
schema: bms-sils/modules/1
reference_commit: b6c25e8
layers:
  0: [CON, VOCAB]
  1: [REQ, CELL]
  2: [ORC, INIT, FLT, DCFG, DUT, PHOST]
  3: [SCN]
  4: [GEN, LOOP, JDG]
  5: [EVD]
  6: [SAF]
  7: [RPT]
  8: [RUN]
  9: [CLI, UI]
outside_python: [PACK, LAYOUT, SENSE, ACT, LEGACY]   # MATLAB, pack-repository or frozen modules; checked by engine tests and the kit
repos:
  platform: {github: "hyunsue010381-rgb/BMS-sils-Application (moves to a free organization if ARCH-01 = A)", lead: admin, teammate: read}
  pack: {github: "<org>/bms-sils-pack (new, private)", lead: admin, teammate: write}

resolution:   # how the boundary test maps code to modules (rules R-A1..R-A8 of section 4.2)
  R-A1: "every .py file under bms_core/, app/ and tools/ has exactly one entry in `files` (its default owner); a file without one fails"
  R-A2: "a top-level name (def, class, assignment) belongs to the module that lists it under `names` for its file, else to the file's default owner; a name listed twice, or a listed name that does not exist, fails"
  R-A3: "an import is resolved per imported name to the owner of that name in the imported file, following re-exports; a module object (from bms_core import x, or import bms_core.x as y) resolves by the attributes the file reads from it"
  R-A4: "the importing side is the file's set of owners; a file with several owners (a mixed file) may use the union of their allowed lists until it is split, and every mixed file is a listed debt"
  R-A5: "an allowance MOD allows every public name of MOD; a mapping {MOD: [names]} allows only those names; imports inside one module are always allowed, private names included"
  R-A6: "importing a name that starts with an underscore from another module is a departure (R2)"
  R-A7: "bms_core.__version__ may be imported by every module"
  R-A8: "every departure is a listed debt with a `match`, every mixed file has a mixed-file debt, and a debt whose departure or mixed file no longer exists fails (the list cannot go stale)"

files:   # default owner of every Python file
  bms_core/__init__.py: CON
  bms_core/__main__.py: CLI
  bms_core/adapters/**: LOOP
  bms_core/cli.py: CLI
  bms_core/dut_build.py: DUT
  bms_core/dut_config.py: DCFG
  bms_core/evidence/__init__.py: EVD
  bms_core/evidence/kill_matrix.py: EVD
  bms_core/evidence/suite.py: EVD
  bms_core/evidence/trace.py: EVD
  bms_core/generator.py: GEN
  bms_core/generator_b.py: GEN
  bms_core/harness_a/**: DUT
  bms_core/oracle/**: ORC
  bms_core/recommend.py: SAF
  bms_core/report/**: RPT
  bms_core/requirements.py: REQ
  bms_core/run_ids.py: EVD
  bms_core/safety.py: SAF
  bms_core/safety_rollup.py: SAF
  bms_core/safety_vocab.py: VOCAB
  bms_core/scenarios.py: SCN
  bms_core/settings.py: SAF
  bms_core/tier_b.py: RUN
  app/streamlit_app.py: UI
  tools/convert_mpr.py: CELL
  tools/fetch_data.py: CELL
  tools/get_data.py: CELL
  tools/verify_data.py: CELL
  tools/mutants/make_mutants.py: DUT
  tools/regression/compare_suites.py: EVD
  tools/safety/apply_approvals.py: SAF
planned_files:   # files that later steps create, with their owner
  tools/regression/compare_closed_loop.py: RUN      # S1
  tools/plugins/import_pack.py: RUN                 # S3d
  tools/plugins/check_pack_plugin.py: RUN           # S2b / S3c (Python driver of the conformance kit)
  bms_core/pack_host.py: PHOST                      # S3d
  bms_core/initial_state.py: INIT                   # S3d
  bms_core/contracts/**: CON                        # S1 (pure readers and validators)

names:   # top-level names of mixed files that belong to another module than the file's default owner
  bms_core/tier_b.py:          # default RUN
    LOOP: [scenario_to_job]
    PHOST: [DEFAULT_PACK]
    FLT: [HARNESS_SIGNAL, HARNESS_FAULT]
    JDG: [scenario_conditions, run_conditions_b, run_plant_envelope, _leading_part, judge_tier_b, judge_tier_b_full,
          hazard_limit_checks, HAZARD_LIMIT_ROWS]
    DUT: [ENGINE_ERROR_CLASS, ENGINE_ERROR_IDENTIFIER, classify_engine_error, _resolve, _file_sha256, _content_key,
          _HOST_CHECKS, smoke_inputs, smoke_run, host_compile_check, platform_example, Preflight, preflight_dut]
    EVD: [_sha_files, _json_sha]
  bms_core/evidence/suite.py:  # default EVD
    DUT: [DUT_BUILD_FAILED, DUT_INTERFACE, DUT_MISSING_SOURCE, DUT_RECORD_MISMATCH, DUT_RUNTIME, DUT_REASON_CODES,
          BUILD_RECORD, ENTRY_V2, PLATFORM_INTERFACE_HEADER, SIGNATURE_PROBE_SINCE, DutProblem, DutCallError,
          is_dut_problem, _file_sha256, _verify_contract_record, _record_names_dll, _exports_v2, _version_tuple,
          interface_verification, _unverified_problem, check_build_record, _load_problem, DutHandle,
          expected_interface, _load, open_dut, run_sequence]
    JDG: [DUT_CHECK_ID, dut_problem_check, DESIGNED_INCONCLUSIVE, DESIGNED_INCONCLUSIVE_KEPT, reconcile,
          designed_outcome_met, actuator_view, trace_checks]
    RUN: [evaluate_scenario, run_suite]
  bms_core/evidence/kill_matrix.py:   # default EVD
    RUN: [run_kill_matrix]
  bms_core/cli.py:             # default CLI
    RUN: [cmd_run, cmd_suite, cmd_suite_b, cmd_run_b, cmd_mutants, _new_run_dir, _load_specs, _declared_conditions,
          _tier_b_inputs, _check_params, _shutdown_private_engine]
    EVD: [exit_code, _suite_exit_code, _git_commit]
    DUT: [_dut, _write_signals_csv, dll_status]
    LOOP: [harness_cache_status]
  bms_core/scenarios.py:       # default SCN
    FLT: [Fault, duty_ticks]
  bms_core/generator_b.py:     # default GEN
    CELL: [PLANT_DIR, FALLBACK_STAGE, SPREAD_FALLBACK, S0_OPERATING_WINDOW, StagePlant, _column_at, load_stage_plant,
           available_stages, shipped_stage, default_stage, load_spread]
    INIT: [_soc_matrix, soc_reaching]
    PHOST: [DEVIATION_ZERO]
  bms_core/settings.py:        # default SAF
    RUN: [generated_specs, tier2_specs, tier2_pass, prepare]
  app/streamlit_app.py:        # default UI
    RUN: [JobRunner, get_runner, _closed_loop_spec, _requirement_gaps, _blocked_text, _matlab_status, _run_conditions,
          _run_tier_a]
    PHOST: [_deviation_matrices, _pack_section, _pack_text, _pack_differences, _same_values]
    INIT: [_group_socs, _as_matrix]
    FLT: [FAULT_SIGNALS, FAULT_TYPES, FAULT_VALUE, FAULT_LIMIT, _fault_problems, _fault_text, _effective_faults]
    DCFG: [_conditions_of, _sync_dut_params, _dut_params]
    DUT: [DUT_CHOICES, TEAM_DUT, DUT_OPTIONS, ENTRY, INTERFACE_HEADER, INTERFACE_DIR, FW_DIR, FW_EXTENSIONS,
          FW_MAX_TOTAL_BYTES, FW_MAX_FILES, FW_MAX_ZIP_BYTES, FW_MAX_ENTRIES, DUT_REASON, BUILD_STEPS, BUILD_FAILURE,
          _build_failure, FirmwareRejected, _WIN_RESERVED, _BAD_CHARS, _safe_relpath, _cap_text, _zip_files,
          _folder_files, _copy_intact, _store_firmware, _proposal, _attach_firmware, _team_descriptor, _build_team,
          _tier_a_precheck, _copy_changes, _active_dut, _origin_changes]

split:   # names with one current owner (above) whose code goes to several modules; each is part of the named debt
  - {name: "bms_core/tier_b.py:run_tier_b", owner: RUN, parts: {EVD: run_record.json writer, LOOP: job build and engine call, DUT: pre-flight call}, debt: DEBT-01}
  - {name: "bms_core/tier_b.py:scenario_to_job", owner: LOOP, parts: {PHOST: pack configuration defaults, INIT: initial-state defaults, FLT: fault translation, CELL: default stage}, debt: DEBT-12}
  - {name: "bms_core/tier_b.py:DEFAULT_PACK", owner: PHOST, parts: {INIT: initial_soc and temperature_c defaults}, debt: DEBT-12}
  - {name: "bms_core/evidence/suite.py:evaluate_scenario", owner: RUN, parts: {JDG: judging half (judge_tier_a), DUT: run_sequence call, SCN: realise_tier_a call}, debt: DEBT-18}
  - {name: "bms_core/scenarios.py:realise_tier_a", owner: SCN, parts: {FLT: the fault loop (apply_tier_a)}, debt: DEBT-19}
  - {name: "bms_core/cli.py:cmd_run", owner: RUN, parts: {EVD: Tier A run-record writer, DUT: signals.csv writer}, debt: DEBT-08}
  - {name: "bms_core/cli.py:cmd_suite_b", owner: RUN, parts: {EVD: Tier B suite builder and .jsonl writer}, debt: DEBT-08}
  - {name: "bms_core/cli.py:cmd_coverage", owner: CLI, parts: {LOOP: the MATLAB process (use the adapters)}, debt: DEBT-08}
  - {name: "app/streamlit_app.py:_pack_section", owner: PHOST, parts: {INIT: initial-state part}, debt: DEBT-07}
  - {name: "app/streamlit_app.py:_closed_loop_spec", owner: RUN, parts: {FLT: fault merge (merge)}, debt: DEBT-07}

modules:
  CON:   {name: contracts, owner: lead, repo: platform, today: [],
          target: ["contracts/**", "bms_core/contracts/**"], allowed: []}
  VOCAB: {name: safety wording (pure), owner: lead, repo: platform, part_of: SAF, today: [bms_core/safety_vocab.py], allowed: []}
  REQ:   {name: requirements, owner: lead, repo: platform,
          today: [bms_core/requirements.py, "requirements/REQSET-*.yaml", requirements/schema/requirement_set.schema.json],
          allowed: [CON]}
  CELL:  {name: cell model and identification (LG INR21700-M50T, fixed), owner: lead, repo: platform,
          today: ["engine/+bms_engine/+ident/**", "engine/+bms_engine/+data/**", engine/+bms_engine/m50t_cell_params.m, "engine/plant/**",
                  "engine/tests/test_ident_*.m", "engine/tests/test_data_*.m", tools/get_data.py, tools/fetch_data.py,
                  tools/verify_data.py, tools/convert_mpr.py, "bms_core/generator_b.py: the CELL names above"],
          target: [bms_core/cell_model.py (Python readers; generator_b re-exports them)], allowed: [CON]}
  PACK:  {name: virtual battery pack plugin (plant port), owner: teammate, repo: pack,
          today: [engine/+bms_engine/build_pack_library.m,
                  "engine/+bms_engine/build_harness.m: build_model l.219-286 and l.419-422, assign_defaults l.727-741 and l.743-751",
                  "engine/+bms_engine/run_job.m: run_job l.104-154 (pack variables, the ignored-hysteresis flag) and expand_pack"],
          target: ["pack repo plugins/<id>/+bms_pack_<id>/**", "platform engine/plugins/pack/m50t_rc2h/** (frozen reference, pinned in plugins.lock.json) and engine/plugins/pack/<id>/** (vendored releases)"],
          matlab_api: [manifest, build, defaults, variables, facts],
          matlab_forbidden: ["any bms_engine.* call", "blocks outside the sys it is given", "reserved variable names", "model-level settings", "result.json keys outside the plant block"]}
  LAYOUT: {name: layout editor (drag-and-drop housing and cell layout), owner: teammate, repo: pack,
          today: [], target: ["pack repo tools/layout_editor/**", "pack repo layouts/*.layout.json"], platform_reads: "layout/1 header only"}
  PHOST: {name: pack host (platform side of the pack, pure), owner: lead, repo: platform,
          today: ["bms_core/tier_b.py: DEFAULT_PACK", "app/streamlit_app.py: the PHOST names above", "bms_core/generator_b.py: DEVIATION_ZERO"],
          target: [bms_core/pack_host.py, engine/+bms_engine/pack_root.m, "engine/conformance/** (MATLAB levels of the kit)", plugins.lock.json],
          allowed: [CON, CELL]}
  INIT:  {name: initial pack state, owner: lead, repo: platform,
          today: ["app/streamlit_app.py: _group_socs, _as_matrix", "bms_core/generator_b.py: _soc_matrix, soc_reaching"],
          tested_against_vectors: ["engine/+bms_engine/run_job.m: expand_pack (PACK)", "bms_core/oracle/plant_validity.py: _cell_rows, group_initial_socs (ORC)", "bms_core/oracle/applicability.py: _values (ORC)"],
          target: [bms_core/initial_state.py, contracts/testvectors/initial_state_shapes.json], allowed: [CON, CELL]}
  FLT:   {name: fault injection, owner: lead, repo: platform,
          today: ["bms_core/scenarios.py: Fault, duty_ticks", "bms_core/tier_b.py: HARNESS_SIGNAL, HARNESS_FAULT",
                  "engine/+bms_engine/run_job.m: run_job l.186-223", engine/+bms_engine/injector_code.m,
                  "engine/+bms_engine/build_harness.m: build_model l.301, l.304, l.319-340", "app/streamlit_app.py: the FLT names above"],
          target: ["bms_core/faults/**", contracts/testvectors/faults.json, "engine/+bms_engine/+loop/injector_v1.m"], allowed: [CON]}
  DCFG:  {name: DUT configuration, owner: lead, repo: platform,
          today: [bms_core/dut_config.py, "app/streamlit_app.py: _conditions_of, _sync_dut_params, _dut_params"],
          target: [bms_core/dut/config.py], allowed: [CON, REQ]}
  DUT:   {name: DUT port, firmware build and Tier A execution, owner: lead, repo: platform,
          today: ["dut/**", bms_core/dut_build.py, "bms_core/harness_a/**", tools/build_dut_dll.ps1, "tools/*.def", "tools/mutants/**",
                  "tests/unit/**", tests/test_bms_protection.c, "the DUT names of evidence/suite.py, tier_b.py, cli.py and the app (above)",
                  "engine/+bms_engine/build_harness.m: build_model l.341-343, l.346-387, check_prototype, dut_identity",
                  "engine/+bms_engine/run_job.m: run_job l.156-158"],
          target: ["bms_core/dut/** (problems, load, preflight, intake)", "engine/+bms_engine/+loop/dut_c_caller_v2.m"],
          allowed: [CON], note: "bms_core/dut_build.py keeps importing nothing from bms_core"}
  SCN:   {name: scenarios and charge/discharge stimulus, owner: lead, repo: platform,
          today: ["bms_core/scenarios.py (default owner)", "scenarios/examples/**", "scenarios/generated/**", "scenarios/generated_b/**"],
          target: ["bms_core/scenarios/** (spec, tier_a, stimulus, profiles); import path bms_core.scenarios kept"],
          allowed: [CON, REQ, INIT, FLT]}
  GEN:   {name: scenario generation, owner: lead, repo: platform,
          today: [bms_core/generator.py, "bms_core/generator_b.py (default owner)"],
          target: ["bms_core/generators/** (family registry)"],
          allowed: [CON, REQ, CELL, INIT, FLT, SCN, {ORC: [in_map, map_bins, map_is_empty, map_violation, validity_kind]}]}
  LOOP:  {name: closed-loop kernel (Tier B), owner: lead, repo: platform,
          today: ["engine/+bms_engine/build_harness.m (default owner; PACK, SENSE, FLT, DUT and ACT line ranges in Appendix C)",
                  "engine/+bms_engine/run_job.m (default owner; line ranges in Appendix C), including the cell facts l.284-302",
                  engine/+bms_engine/env_info.m, engine/+bms_engine/merge_coverage.m, engine/+bms_engine/repo_root.m, engine/+bms_engine/sha256_files.m,
                  "engine/tests/smoke_tier_b.m, test_harness_cache_*.m, test_plant_rc_consistency.m, test_ecm_simscape_equivalence.m, test_parallel_group_equivalence.m, jobs/**",
                  "bms_core/adapters/**", "bms_core/tier_b.py: scenario_to_job", "bms_core/cli.py: harness_cache_status"],
          target: ["same MATLAB files calling the plant port and the +bms_engine/+loop/ builders", "bms_core/loop/job.py (build_job)", "bms_core/adapters/** (path kept: tests monkeypatch it)"],
          allowed: [CON, PHOST, INIT, FLT, SCN]}
  SENSE: {name: sensing / AFE port (afe_minmax_v1), owner: lead, repo: platform,
          today: ["engine/+bms_engine/build_harness.m: build_model l.287-295, l.300, l.302-303, l.305-318, assign_defaults l.742", "engine/+bms_engine/run_job.m: run_job l.164-169 and the selection part of l.170-184"],
          target: ["engine/+bms_engine/+loop/sensing_afe_minmax_v1.m"]}
  ACT:   {name: actuator / FET port (ideal_fet_v1), owner: lead, repo: platform,
          today: ["engine/+bms_engine/build_harness.m: build_model l.389-399 and l.402-418"], target: ["engine/+bms_engine/+loop/actuator_ideal_fet_v1.m"]}
  ORC:   {name: oracle (pure judging), owner: lead, repo: platform, today: ["bms_core/oracle/** (every name, hold_schedule, _cell_rows, group_initial_socs and _values included)", "tests/fixtures/spike_s6/**"],
          allowed: [{REQ: [in_range]}], note: "allow-list of tests/python/test_oracle_poc_replay.py, unchanged (decision ARCH-13)"}
  JDG:   {name: judging composition, owner: lead, repo: platform,
          today: ["bms_core/evidence/suite.py: the JDG names above", "bms_core/tier_b.py: the JDG names above"],
          target: ["bms_core/judge/** (tier_a, tier_b, policy, files, kind registry); tier_b.judge_tier_b_full kept as an alias"],
          allowed: [CON, REQ, SCN, ORC]}
  EVD:   {name: evidence and result recording, owner: lead, repo: platform,
          today: [bms_core/evidence/trace.py, bms_core/run_ids.py, "bms_core/evidence/suite.py (default owner)", "bms_core/evidence/kill_matrix.py (default owner)",
                  bms_core/evidence/__init__.py, "bms_core/cli.py: exit_code, _suite_exit_code, _git_commit", "bms_core/tier_b.py: _sha_files, _json_sha",
                  tools/regression/compare_suites.py, "evidence/**", "tests/fixtures/rejudge/**", reports/kill_matrix.json, reports/kill_matrix.md],
          target: ["bms_core/evidence/** (records, suites, trace, store, policy; lazy __init__)", "tests/fixtures/closed_loop_baseline/**"],
          allowed: [CON, VOCAB, REQ, {ORC: [CheckResult, PASS, FAIL, INCONCLUSIVE, aggregate]}]}
  SAF:   {name: functional-safety rules, owner: lead, repo: platform,
          today: [bms_core/safety.py, bms_core/safety_rollup.py, "bms_core/settings.py (default owner)", bms_core/recommend.py, "requirements/safety/**",
                  requirements/schema/safety_concept.schema.json, "tools/safety/**", "docs/safety/**", docs/standards_evidence_map.yaml,
                  references/SAFETY_STANDARDS_TAILORING_NOTES.txt, "tests/fixtures/safety/**"],
          target: ["the same file paths (a package bms_core/safety/ cannot sit next to the module bms_core/safety.py, and tests read these files by path)"],
          allowed: [CON, VOCAB, REQ, DCFG, SCN, EVD, {ORC: [CheckResult, PASS, FAIL, INCONCLUSIVE]}]}
  RPT:   {name: report, owner: lead, repo: platform, today: ["bms_core/report/**"],
          allowed: [CON, VOCAB, REQ, CELL, EVD, SAF,
                    {ORC: [TOL_TEXT, envelope_summary, group_initial_socs, map_bins, map_coverage, map_is_empty, unequal_cells, validity_kind, validity_text]}]}
  RUN:   {name: runners, orchestration and run preparation, owner: lead, repo: platform,
          today: ["bms_core/tier_b.py (default owner)", "bms_core/evidence/suite.py: evaluate_scenario, run_suite", "bms_core/evidence/kill_matrix.py: run_kill_matrix",
                  "bms_core/cli.py: the RUN names above", "bms_core/settings.py: generated_specs, tier2_specs, tier2_pass, prepare", "app/streamlit_app.py: the RUN names above"],
          target: ["bms_core/runners/** (tier_a, tier_b, queue, prepare); aliases tier_b.run_tier_b and evidence.run_suite kept", "tools/regression/compare_closed_loop.py", "tools/plugins/*.py"],
          allowed: [CON, VOCAB, REQ, CELL, ORC, INIT, FLT, DCFG, DUT, PHOST, SCN, GEN, LOOP, JDG, EVD, SAF]}
  CLI:   {name: command line, owner: lead, repo: platform, today: ["bms_core/cli.py (default owner)", bms_core/__main__.py],
          allowed: [RUN, CON, VOCAB, REQ, CELL, SCN, GEN, DCFG, DUT, LOOP, JDG, EVD, SAF, RPT, {ORC: [validity_text]}]}
  UI:    {name: Streamlit app (thin client), owner: lead, repo: platform, today: ["app/** (default owner)"], target: ["app/streamlit_app.py stays the entry that AppTest loads; one file per page next to it"],
          allowed: [RUN, CON, VOCAB, RPT, {REQ: [load_requirement_set, oracle_view]},
                    {CELL: [available_stages, default_stage, load_spread, load_stage_plant, shipped_stage]}, {SCN: [ScenarioSpec]},
                    {PHOST: [LIMITS, DEFAULT_CONFIG, config_problems, layout_problems]}, {INIT: [problems]}, {FLT: [FAULT_TYPES, problems]},
                    {ORC: [validity_text]}],
          note: "no composition in the UI: jobs, DUT configurations, settings, generation selections and blocked reasons come from RUN.prepare_run"}
  LEGACY: {name: frozen 1S4P proof-of-concept loop, owner: lead, repo: platform,
          today: ["battery_lib/**", "legacy/**", run_bms_scenario.m, bms_scenario_config.m, build_bms_1s4p_closed_loop.m, build_generic_1s4p.m, "scenarios/*.m"],
          note: "kept because README documents run_bms_scenario and REQSET-POC-ILLUSTRATIVE cites build_generic_1s4p.m as its source; never extended; removal only by a lead decision after the demo"}

other_paths:   # owners of the remaining tracked paths
  lead (project files): [README.md, PROJECT_DIRECTION.md, requirements.txt, .gitattributes, .gitignore, CLAUDE.md, docs/capability_status.md, docs/demo_script.md, docs/references.md]
  CON: ["docs/architecture.md (today's architecture page; from S1 it starts with a pointer to docs/architecture_modules.md)", docs/architecture_modules.md, "contracts/**"]
  CELL: ["references/LG_Chem_INR21700_M50T_Product_Specification_2018-07-16_Rev0.pdf", references/M50T_SPEC_REFERENCE.md, reports/zenodo_survey_2026-10-31.json,
         docs/identification_m50t.md, docs/plant_model_accuracy.md, docs/cell_modeling_data_guide.md, docs/data_manifest.yaml, docs/data_sources.md, "docs/figures/**"]
  DUT: [docs/dut_interface.md, "tests/fixtures/team_fw/**"]
  tests: "tests/python/test_<x>.py belongs to the module whose section 2.3 entry names it; a test that no entry names is assigned when it is next changed"

debt:   # today's departures; test_module_boundaries.py accepts exactly these until the named step removes them
  # import-level debts (machine-checked by `match`)
  - {id: DEBT-02, kind: eager-import, match: {file: bms_core/evidence/__init__.py, to: [RUN, JDG]}, edge: "bms_core/evidence/__init__.py re-exports run_suite, evaluate_scenario, run_kill_matrix (RUN) and reconcile, designed_outcome_met (JDG), so any evidence import loads harness_a, dut_build and ctypes", remove_in: S6}
  - {id: DEBT-03, kind: private-name, match: {file: bms_core/report/render.py, to: [ORC], names: [_charge_fraction]}, edge: "report/render.py:plot_run -> oracle.plant_validity._charge_fraction (l.152)", remove_in: S6}
  - {id: DEBT-05, kind: edge, match: {file: bms_core/dut_config.py, to: [DUT], names: [CHANNELS_V1, CHANNELS_V2]}, edge: "dut_config.py -> harness_a.dll_runner (l.23)", remove_in: S6}
  - {id: DEBT-15, kind: edge, match: {file: bms_core/harness_a/dll_runner.py, to: [ORC], names: [SignalLog]}, edge: "dll_runner.py:to_signal_log -> oracle.checks.SignalLog (l.515): the Tier A runner builds the oracle's log type", remove_in: S6}
  - {id: DEBT-16, kind: edge, match: {file: bms_core/report/render.py, to: [LOOP], names: [flag, engine_notes]}, edge: "report/render.py -> bms_core.adapters (l.430, l.576)", remove_in: S6}
  # mixed files (R-A4): the file may use the union of its owners' allowed lists until the named step splits it
  - {id: DEBT-01, kind: mixed-file, file: bms_core/tier_b.py, edge: "RUN by default; LOOP, PHOST, FLT, JDG, DUT and EVD names (see names and split)", remove_in: S6}
  - {id: DEBT-06, kind: mixed-file, file: bms_core/settings.py, edge: "SAF by default; run preparation (prepare, generated_specs, tier2_specs, tier2_pass) is RUN and imports generator (l.1679)", remove_in: S6}
  - {id: DEBT-07, kind: mixed-file, file: app/streamlit_app.py, edge: "UI by default; RUN, PHOST, INIT, FLT, DCFG and DUT names: the job queue, pack building, fault rules, DUT configuration sync, firmware intake and the DUT state machine", remove_in: S8}
  - {id: DEBT-08, kind: mixed-file, file: bms_core/cli.py, edge: "CLI by default; RUN, EVD, DUT and LOOP names: the Tier A record and signals writer, the Tier B suite loop, the exit policy, its own MATLAB Popen loop and the harness-name regex", remove_in: S6}
  - {id: DEBT-17, kind: mixed-file, file: bms_core/evidence/kill_matrix.py, edge: "EVD by default; run_kill_matrix (RUN) imports harness_a and evidence.suite", remove_in: S6}
  - {id: DEBT-18, kind: mixed-file, file: bms_core/evidence/suite.py, edge: "EVD by default; the DUT problems and loading (DUT), the judging policy (JDG) and the Tier A runner (RUN)", remove_in: S6}
  - {id: DEBT-19, kind: mixed-file, file: bms_core/scenarios.py, edge: "SCN by default; Fault and duty_ticks (FLT), and the fault loop of realise_tier_a", remove_in: S6}
  - {id: DEBT-20, kind: mixed-file, file: bms_core/generator_b.py, edge: "GEN by default; the plant-file readers (CELL), _soc_matrix and soc_reaching (INIT), DEVIATION_ZERO (PHOST)", remove_in: S6}
  # data-flow, duplicate code, MATLAB and contract debts (checked by their own tests or gates, not by the import scan)
  - {id: DEBT-04, kind: data-flow, edge: "tier_b.py:run_plant_envelope passes the whole job.json, dut.params thresholds and delays included, to oracle.plant_validity.evaluate_plant_validity (l.160)", remove_in: S6, gate: G-RJ}
  - {id: DEBT-09, kind: duplicate-code, edge: "safety_rollup.py keeps copies of evidence.trace functions (_named, _verdict, _aggregate)", remove_in: S6}
  - {id: DEBT-10, kind: matlab, edge: "build_harness.m and run_job.m mix pack code with loop code", remove_in: "S3 (branch), merged in S5"}
  - {id: DEBT-11, kind: matlab-cache-identity, edge: "harness signature (build_harness.m l.127-131) holds the pack library name and a hand-set builder_version only; build_pack_library.m reuses a library by name (l.45-48); injector_code.m is in no key", remove_in: "S3 (branch), merged in S5"}
  - {id: DEBT-12, kind: split-name, edge: "tier_b.py:scenario_to_job holds the pack defaults (DEFAULT_PACK) and the fault translation and imports generator_b.default_stage (l.85)", remove_in: "S6 and S7"}
  - {id: DEBT-13, kind: contract-shape-rule, edge: "five readers of pack.initial_soc with different shape rules (gap G15)", remove_in: S7}
  - {id: DEBT-14, kind: contract-silent-drop, edge: "ScenarioSpec.from_dict drops unknown top-level keys; scenario_to_job passes unknown pack and stimulus keys and run_job.m ignores them", remove_in: "S3d (Python key check), S7"}
```

## Appendix B: what changed against design B

This appendix records the synthesis of 2026-11-10 as it was; where the review changed a point (for example the
owners of the cell facts, the debt count or S0), Appendix D and the sections above are current.

**Grafts adopted (from the judges, mostly from design A)**
1. One serialisation of the initial state: today's pack keys plus later optional keys; B's job/1.1 and ScenarioSpec
   `initial_state` sections are dropped (M07, C07).
2. The module map with a DEBT list and the AST boundary test land before the demo as tests only (S1), with
   `test_scenario_hashes.py`; B had them in S12 after the demo.
3. PHOST is the one platform-side owner of the pack configuration, the limits, the defaults, the deviation draws,
   option and layout checks, the plugin registry, the pack identity, the import tool and the conformance kit (B spread
   this over M01, M13 and M21).
4. The seam is extracted in two gated steps, a move with no model change and then the wrap into `<model>/Pack`, with
   G-STRUCT; B tried the subsystem first with a root-level fallback. `test_plant_rc_consistency.m` reads the wiring
   through the plugin facts instead of `<model>/Group 1`.
5. The pack root travels in job.json (`pack_source`, override only) and `bms_engine.pack_root` asserts it with
   `which()` and removes other roots; B had the adapters add and remove plugin folders.
6. The DEBT-04 data-flow fix is named (`tier_b.py:run_plant_envelope`).
7. The manifest's `electrical_change` flag with a semver major decides between the byte gate and a review with
   re-recorded evidence; a pack that adds interconnect resistance declares its sensing node (ARCH-20).
8. Beginner git mechanics: Korean session-start status, never start on changes Claude did not make, the compare link
   because GitHub CLI is not installed, merge commits, `git revert -m 1`, deleting the harness cache after a MATLAB
   rollback.
9. Explicit Tier A gate numbers (167/7, 129/38/7, 113/5, 166/8).
10. The closed-loop baseline is committed as a test fixture with `compare_closed_loop.py` in S1, plus G-CL-TOL for
    other PCs.
11. The pure oracle (M16 ORC) and the judging composition (M17 JDG) are separate modules.

**Errors fixed (checked against the code on 2026-11-10)**
- Requirement-set fields (both designs): the YAML section is `reqset` (not `metadata`), `threshold_abs_tierA/B` sit
  under `reqset.defaults`, and approvals are set-level (`reqset.approvals`), not per requirement; B also listed a
  `tier` key that does not exist, and A's kind list missed `recovery`.
- The G-PY reference: 567 passed / 4 skipped was measured without the safety core (whose `conftest.py` reads
  `BMS_REQUIRE_DLLS`); the reference is recorded at S0 (B).
- The generation selection rule is shared by `cli.py:cmd_generate`, the UI's `page_scenarios` and
  `settings.generated_specs`; `cmd_generate_b` uses another rule (B).
- Line ranges: the ZOH blocks are at `build_model` l.316-318; the pack cut is l.219-286 (B left out the `V groups` Mux
  at l.281-286, which a 1 x Ns output port needs) plus l.419-422; sensing is l.287-295, l.300, l.302-303 and
  l.305-318; the injector l.301, 304, 319-340; the float32 casts l.341-343 belong to the DUT port; the pack-output logs l.296-297 belong to the
  kernel; `assign_defaults` pack part l.727-741 and l.743-751, `temp_ts` l.742 (A had l.741-751 and a DUT chain
  l.281-422 that included pack blocks).
- Layering: B put the initial state on L1 depending on the cell reader on L2; A let SAF depend on EVD on the same layer.
  The layers of section 4.1 have no same-layer or upward edge.
- plant.csv has one writer, the kernel; B said both that the plugin takes over `run_job.m` l.262-273 and that only the
  kernel writes it.
- Compilers: a Tier B machine needs a C compiler that MATLAB can use for the C Caller custom code (A said no MSVC
  is needed with the shipped example).
- The documented feature freeze is 11/14 (A used 11/18); with this plan the demo does not depend on the seam at all.

**Found in this synthesis**
- Three import debts neither design listed: DEBT-15 (`dll_runner.to_signal_log` -> `oracle.checks.SignalLog`),
  DEBT-16 (`report/render.py` -> `bms_core.adapters`), DEBT-17 (`evidence/kill_matrix.py` -> `harness_a`,
  `evidence.suite`).
- `C:\Work\BMS_SILS` holds an empty git repository (ARCH-07).
- G-CL-SHARED: the demo runs through a shared MATLAB session, while the baseline was recorded with the batch adapter.
- The baseline fixture folder needs `* -text`, and the 9 extra scenarios must be committed with it.

**Module ids: design B -> this document**
M01 -> M01 CON; M02 -> M04 PACK; M03 -> M07 INIT; M04 -> M08 SCN; M05 -> M09 GEN; M06 -> M03 CELL; M07 -> M12 SENSE;
M08 -> M10 FLT; M09 -> M14 DUT; M10 -> M15 DCFG (recommend.py moved to SAF, its only importer); M11 -> M13 ACT;
M12 -> M11 LOOP; M13 -> M21 RUN; M14 -> M16 ORC + M17 JDG; M15 -> M02 REQ; M16 -> M18 SAF; M17 -> M19 EVD;
M18 -> M20 RPT; M19 -> M23 UI; M20 -> M22 CLI; M21 -> M06 PHOST; M22 -> M05 LAYOUT.

## Appendix C: where today's MATLAB code goes

`engine/+bms_engine/build_harness.m:build_model` (l.200-427):

| lines | blocks | module |
|---|---|---|
| 200-216 | libraries, new model, `assign_defaults`, solver `ode23t`, `MaxStep 0.05`, `ZeroCrossControl DisableAll`, custom-code settings | LOOP (custom-code settings for the DUT port) |
| 219-279 | `Group k`, `V sensor k`, `V group k`, `I sensor`, `I source`, `Reference`, `Solver`, `I pack`, `I cmd PS`, connections | PACK |
| 281-286 | `V groups` Mux of the Ns group voltages | PACK (becomes Out1) |
| 287-295 | `Vmax`, `Vmin` (MinMax), `Temperature` (From Workspace `temp_ts`) | SENSE |
| 296-297 | `log_v_group`, `log_i_pack` | LOOP (recorder) |
| 300, 302-303, 305-318 | `use_plant`, signal names, `syn_*`, `sel_*` switches, `zoh_*` | SENSE |
| 301, 304, 319-340 | `Clock`, injector code, `inj_*` constants, noise source, `inject_*` MATLAB Functions, `log_<s>` | FLT (placed by LOOP) |
| 341-343 | `single_*` float32 casts | DUT port |
| 346-387 | C Caller with the port check, `Thresholds`, `Delays`, `Count states`, `Trip states` (start at zeros), DUT logs | DUT port |
| 389-399, 402-418 | `CE delay`, `DE delay` (start at int32(1)), casts, `Zero`, `Charge part`, `Discharge part`, products, `I cmd`, `log_i_cmd` | ACT |
| 400-401 | `I request` (From Workspace `i_request_ts`) | LOOP (stimulus source) |
| 419-422 | `Pack to source sign` (Gain -1) -> `I cmd PS` | PACK (kept where it is in S3a; inside the pack from S3b) |

Other parts of `build_harness.m`: l.105 `builder_version`, l.107 model name, l.123 library choice (LOOP today;
replaced by PHOST's plugin resolution in S3), l.127-131 signature, `prune_cache` (l.528), `take_lock`: LOOP;
`dut_identity` (l.453) and `check_prototype`: DUT. `assign_defaults` (l.723-769): l.727-741 and l.743-751 PACK, l.742
SENSE, l.752-768 LOOP and DUT defaults.

`engine/+bms_engine/run_job.m:run_job`:

| lines | content | module |
|---|---|---|
| 1-86 | decode the job; DUT files; harness key and lock | LOOP (the DUT key comes from DUT's `dut_identity`) |
| 88-102 | stage and cell struct (`m50t_cell_params`); the instantaneous-hysteresis assertion | CELL reader called by LOOP; PACK rule |
| 103 | `Simulink.SimulationInput` | LOOP |
| 104-154 | cell tables, `sim_temperature_k`, initial SOC (`expand_pack`), deviations, initial hysteresis and the ignored flag -> `pack_*` variables | PACK `variables()`, with the INIT shape rule |
| 156-158 | DUT thresholds and delays | DUT port |
| 160-163 | `ts_s`, `stop_time_s`, tick grid | LOOP |
| 164-169 | `temp_ts` from the stimulus profile or `pack.temperature_c` | SENSE |
| 170-184 | `use_plant` with the request (plant mode) or `syn_*` (synthetic mode) | LOOP (request), SENSE (selection) |
| 186-223 | faults: one per signal, a later entry wins; noise from `rng(seed, 'twister')` | FLT |
| 225-238 | coverage, simulation | LOOP |
| 240-273 | signals.csv, plant.csv | LOOP (recorder) |
| 279-310 | result.json facts; l.284-302 cell facts (the validity gate reads `cell_validity`, `cell_capacity_ah`, `cell_stage`) | LOOP: the kernel keeps writing every `cell_*` key from the cell struct it loaded; `pack_library` (l.290) from the `library` value that `build()` returns; the plugin's `facts()` adds only the `plant` block |
| 448 `expand_pack` | scalar or `reshape(v, ns, np)` | PACK (part of `variables()`), tested against INIT's shape vectors |
| 481 `classify_error` | engine error classes | LOOP, mapped by DUT |

## Appendix D: Review record (2026-11-10)

**How the review was handled.** A critic read the whole document against the code and reported 22 findings (2 high,
11 medium, 9 low; its summary was a working file outside the repository). The hand-over to the reviser cut
the critique text off inside finding 17; findings 18 to 22 arrived as one-line titles, so the reviser re-derived their
evidence from the code. Every finding was checked read-only against commit `b6c25e8`: files were read, git ran only as
`git --no-optional-locks` (log, status, diff, show, branch, worktree list, ls-files, grep, check-ignore, rev-parse,
reflog), Python ran only as
`python -B -P` with `PYTHONDONTWRITEBYTECODE=1`, and nothing in the repositories was written. The reviser's scripts
(the boundary-check prototype, from which S1 builds `tests/python/test_module_boundaries.py`, and a name lister) and
the critic's name check were working files outside the repository; the name check found all 206 cited names at
`b6c25e8`.

Decision words: **accepted** (the finding holds; fixed as proposed or in an equivalent way), **accepted, fix
adjusted** (the problem holds; the fix differs, with the reason), **partly accepted** (part of the claim does not
hold). No finding was rejected.

| # | finding (severity) | decision and evidence | change in this document |
|---|---|---|---|
| R0 | (reviser) The repository moved again after the critique | Verified: `b6c25e8` (safety core, page-3 filter) committed on main at 23:33; main pushed to GitHub at 23:41 without a pull request (`git reflog show origin/main`); `bms_sils_uifix` worktree removed; `bms_sils_try` detached at `b6c25e8`; working tree clean at 23:55 | Reference commit `b6c25e8` in the scope line; S0 described as landed in git with its gates open; section 7.3; facts re-read at `b6c25e8` |
| F1 | Another worktree re-points the demo's shared MATLAB session (high) | Accepted. `adapters/__init__.py:choose_adapter` l.18-24 picks the engine whenever a shared session exists; `adapters/engine.py:get_engine` l.53-74 runs `cd(ROOT)` and `addpath(ROOT/engine)` of the calling tree (l.72-73); CLI `--adapter` default `auto` (`cli.py` l.756, l.768); the UI job worker calls `run_tier_b` with its default `auto` (app l.287, `tier_b.py` l.570); the demo shares the session (`docs/demo_script.md` pre-flight step 3) | M11 "Shared MATLAB sessions"; rule 9.1-14; freeze paragraph of 7.1 with the `which('bms_engine.run_job')` pre-flight check; rule 9.3-3; section 8 gate trees; S6 (`get_engine` guard, `BMS_DEFAULT_ADAPTER`, G-CL-SHARED); M22 healthcheck row; risk 3 |
| F2 | Cell facts that feed the validity gate are routed through the plugin's `facts()` (high) | Accepted. `run_job.m` l.284-302 writes `cell_*`; `tier_b.py:run_plant_envelope` l.147-163 feeds `cell_validity`, `cell_capacity_ah`, `cell_stage` to `evaluate_plant_validity`; `plant_validity.gate_plant_dependent` l.410-444 turns PASS/FAIL outcome bounds INCONCLUSIVE unless inside (a missing envelope degrades to UNKNOWN, l.423) | The kernel writes every `cell_*` key; `facts()` fills only `plant`, other keys refused; `pack_library` from `build()`'s return value; CELL owns the electrical validity maps, ORC the gate, PACK only `thermal_validity` from imported releases: M03, M04, M11, M16, M17, C16 (table and 3.3), C26, C33, R5, guard 6 of section 5, risk 21, Appendix A (PACK), Appendix C |
| F3 | The repository moved during the review; S0 contradicts "main's demo path unchanged" (medium) | Accepted, fix adjusted. The facts held (f83560d on main; capability_status l.330; app 1907 lines; `page_scenarios` l.1427; `_group_socs`; settings-1.3), and the state moved further (R0). The proposed pull request for the two commits is moot because main was already pushed | P6, the 7.1 title and S0 row, ARCH-02, ARCH-04 and the Korean summary now say that S0 changed the demo path once and counts only with its gates; C5 l.330; M23 1907 lines; M09 l.1444-1445; M07 `_group_socs` and the UI rule; C21 settings-1.3; 7.3; risk 10 |
| F4 | About 15 items have several owners; names without an owner (medium) | Accepted. All items cited by the critic were found in the document; the unowned names exist (`tier_b.py` `smoke_inputs`, `Preflight`, `SCENARIO_INVALID`, `ENGINE_ERROR_*`; `evidence/suite.py` `is_dut_problem`, `DutCallError`, `ENTRY_V2`, `SETTING_EXPECT`; app `_group_socs`; `evidence/__init__.py`) | Appendix A rewritten: a default owner per Python file, `names` per mixed file, `split` entries for names whose code goes to several modules, ORC-only oracle files, `other_paths`; sections 2.2-2.3 aligned (one owner each for `dut_identity`, the two schemas, `settings.py`, `evaluate_scenario`, `DEFAULT_PACK`, `_pack_section`, `scenario_to_job`, `realise_tier_a`, `run_tier_b`, `cmd_run`, `cmd_suite_b`, `build_harness`, `hold_schedule`, the oracle's SOC readers, `soc_reaching`, `expand_pack`); the prototype check resolves every name |
| F5 | Boundary rules ambiguous; the "exactly four debts" count; S1 and PHOST tools break the allow-lists (medium) | Accepted. `evidence/trace.py` l.38 imports `aggregate`; `report/render.py` l.152 imports `group_initial_socs`, `unequal_cells`; `evidence/__init__.py` l.3-4 re-exports RUN and JDG names; the baseline's `compare_to_baseline.py` l.155-157 imports `scenarios` and `judge_tier_b_full` | Rules R-A1..R-A8 in Appendix A and R3 (per-name resolution, explicit name allowances, owners for `__init__` files, "module" = architectural module); EVD and RPT name lists; prototype run: 11 departures matched by DEBT-02, -03, -05, -15, -16, 8 mixed files; section 4.4 rewritten with 20 debts (new DEBT-18 `evidence/suite.py`, DEBT-19 `scenarios.py`, DEBT-20 `generator_b.py`); `compare_closed_loop.py`, the kit driver and the import tool are RUN tools (the critic's second option, so no new module), PHOST pure |
| F6 | Contract mismatches end as SIMULATION_ERROR with exit 0; unknown keys ignored until S7 (medium) | Accepted. `run_job.m:classify_error` l.481; `tier_b.py` l.649-653; `cli.py:exit_code` l.61-69, `_suite_exit_code` l.312-317, `suite-b` l.516-520, `run-b` l.557-559; `scenario_to_job` l.91-100; `docs/capability_status.md` l.174 (K1-T-4S2P-SOCLIST). All 23 Tier B scenario files (14 committed, 9 baseline extras) use only known keys | Section 3.1 (today's gap; CHK-PACK with PACK_CONTRACT and CONTRACT_VERSION; `bms_engine:plantPort:*`, `error_class` `pack_contract`; exit 2 in `run-b` and `suite-b`; job contract version recorded); the Python key check moves to S3d; C05 1.1 text; S3d and S7 rows; M19; risk 22 |
| F7 | Harness and library identity still rely on hand-set versions and incomplete hashes (medium) | Accepted. `build_harness.m` l.105, l.123, l.127-131; `build_pack_library.m` l.45-48; the injector is in no key; nine `bms_harness_*.slxc` files and `slprj/` sit at the root of the lead's tree | Builder-file SHA-256s in the signature (M11); override runs hash every file under the plugin root; the structural SHA-256 computed once by PHOST and asserted against the library sidecar (M06, C26); cache deletion on tag switches and MATLAB rollbacks, root `*.slxc` and `slprj/` included (section 7, 6.6, 9.5); healthcheck row; M10 rule; DEBT-11; risk 2; 9.4 |
| F8 | UI allow-list too broad; no module composes for both UI and CLI; settings vs page-3 precedence undefined (medium) | Accepted, fix adjusted. The UI (`app` l.457, l.506, l.526, l.1576, l.1018) composes today and differs from the CLI (demo script step 5). The UI keeps a few explicit read-only and validation names (requirement sets, stage list, `ScenarioSpec`, pack limits, fault and initial-state problems) besides RUN, CON, VOCAB, RPT, because routing pure validators through RUN would only add pass-through code; composition goes to RUN | M21 `prepare_run` (inputs and outputs), `derive_scenario`, `JobQueue`; M15 one source of DUT parameters per run, named in the run record; M22, M23; R4; the UI allow-list of Appendix A; S8; ARCH-04 |
| F9 | The teammate cannot run any pack change before the optional S3/S4 (medium) | Accepted, fix adjusted. The bench lands on a branch with the tag `pack-bench-preview-1`, not on main, so the demo path stays as it is; it needs no public data and no DUT | New step S2b (bench: static, port and electrical levels against `bms_engine.ident.ecm_simulate`; template plugin); 6.6; C31; S3c reduced to loop and determinism; S4; ARCH-02; ARCH-05; effort summary; gates table; 9.5 |
| F10 | Aliases do not keep monkeypatch seams; tests read files by path (medium) | Accepted. `bms_core.tier_b.run_tier_b` patched in `test_app_smoke` l.458, `test_app_faults` l.169, `test_app_firmware` l.354, `test_app_initial_soc` l.339, `test_run_ids` l.113; `run_ids.new_run_dir` in four app tests; `cli.ROOT` in `test_run_ids` l.81, l.112 and `test_failure_semantics` l.781; path reads in `test_safety_rules` l.464, `test_safety_rollup` l.519, `test_safety_reaction_budget` l.470; six app test files use `AppTest.from_file`; `test_plant_rc_consistency.m` l.97-105 | Seam rules in M21 and S6 (call-time lookup through the old module attribute or tests moved in the same pull request; fakes assert they were called; ROOT patches assert `runs/` untouched); SAF keeps its file paths (M18); `app/streamlit_app.py` stays the AppTest entry (M23, S8); `test_plant_rc_consistency.m` changes in S3b, not S3a; risk 8 |
| F11 | Gate preconditions undefined (medium) | Accepted. `tests/python/conftest.py` l.45-56; skips at `test_report.py:73` and `test_tier_b.py:128`; WLTP skip at `test_plant_rc_consistency.m` l.49-61; the V0 and POC references live only in the git-ignored `runs/_safety_impl/baseline/SUMMARY.json`; only SAFETY-V0 is pinned (`test_safety_tier_a.py` l.156) | "Gate trees" paragraph of section 8 (sibling worktrees or `BMS_SILS_DATA`, DLLs built, `--adapter batch`, counts per tree state: 1264 passed / 2 skipped in the main tree at `b6c25e8`); G-ML fails on a skipped WLTP segment; `test_tier_a_reference.py` in S1; S1 tests fast and deterministic; risk 23 |
| F12 | A byte-level scenario pin differs between trees because of CRLF working copies (medium) | Accepted. `git ls-files --eol`: 477 of the 485 tracked files under `scenarios/` are `i/lf w/crlf` in the main tree and all are LF in `bms_sils_plantmod`; `ScenarioSpec.save` writes through `Path.write_text` (`scenarios.py` l.92); `git diff` hides it | `test_scenario_hashes.py` pins `ScenarioSpec.sha256()` and LF-normalised bytes (M08, 4.3, G-HASH); `save` writes LF after the demo (S7); `git ls-files --eol` check in rule 9.1-6 and "커밋해줘"; risk 23 |
| F13 | Beginner git rules have gaps (medium) | Accepted, fix adjusted. `gh` is not installed; two commits went to main and to GitHub without a pull request on 2026-11-10; worktrees exist; generated files sit in the clone. The session lock lives in the tree's git folder rather than in the working tree, so it can never be committed | ARCH-06 recommends `gh` with the exact commands (`gh pr create`, `gh pr merge --merge --delete-branch`), otherwise says who clicks; rules 9.1-4 (session lock, worktree list, removal only after a yes), 9.1-5 (10 MB guard), 9.1-9/10, 9.3-3 (read-only defined); 9.5; ARCH-07; risks 5 and 10 |
| F14 | INIT `start_values` sits on the wrong layer (low) | Accepted. `settings.py:closed_loop_problems` l.1018-1028 wants what the DUT sees at the start; `run_job.m` l.164-169 (temperature override) and l.186-223 (faults) shape it above INIT | INIT keeps plant-side values (`plant_start`, `soc_for_voltage`); RUN's `prepare_run` composes the four DUT start inputs (M07, M21, catalog) |
| F15 | SR-14 does not see pack identities; `pack=` reopens the silent override (low) | Accepted. `safety_rollup.py:read_evidence` and `_suite_dut` (l.246-269) compare set id, verdicts, scenario SHA-256 and DUT build only; no `pack` field in the file | SR-14 information for several pack identities (M18, ARCH-12); both compare tools list the pack identity (C24); `build_job` and `run_tier_b` take only a plugin selection (M11, M21); risk 14 |
| F16 | Decision ids collide with the project's D-01..D-20 (low) | Accepted. Before the rename the pairs D12 and D-12 (approvals), D13 and D-13, D17 and D-17 (word lists), D20 and D-20 (settings) all occurred in the document | The architecture decisions are ARCH-01..ARCH-20 everywhere (83 references), the Korean summary and Appendix A included; D-01..D-20 keep their names |
| F17 | Several contract texts are wrong (low) | Accepted; the critique's text was cut off after its second item, so sections 2.1 and 3.2-3.3 were re-checked. Found: settings FORMAT is settings-1.3 (`settings.py` l.133); the Tier A writer writes float32-rounded inputs (`dll_runner.py` l.505, `cli.py:_write_signals_csv` l.127-136) and a v1 DUT has fewer columns; synthetic mode still simulates the pack (`run_job.m` l.178-183); the C16 key list was incomplete (31 keys in each baseline result.json); the plant files have no format key ("v2" is the identification model) | C21; C14 rewritten; section 2.1 (synthetic mode, target-layout note); C16 complete key list; C03; C20 (.jsonl writers); C24, C29, C31 producers |
| F18 | Files without an owner: `battery_lib`, the legacy PoC loop, the old architecture page (low) | Accepted. Tracked: `battery_lib/` (5 files), `legacy/` (33), four root `.m` files, `scenarios/*.m` (4); README l.203 documents `run_bms_scenario`; REQSET-POC-ILLUSTRATIVE l.14 cites `build_generic_1s4p.m`; `docs/architecture.md` had no owner | LEGACY frozen holder (Appendix A, section 2.2 note, 4.1 table, 9.2 guarded paths, 9.4 row); `other_paths` owners for docs, references, reports, fixtures, tests and project files; a pointer at the top of `docs/architecture.md` in S1 |
| F19 | The "frozen" reference plugin is not enforced (low) | Accepted. The lock check covered only vendored releases | The reference plugin gets its own `plugins.lock.json` entry checked by the pytest lock check; a change is a lead decision with G-CL and G-ML (M04, C29, 4.3, 9.2, ARCH-10) |
| F20 | Fixtures would commit machine paths (low) | Partly accepted. The baseline's result.json and run_record.json hold absolute paths of the lead's laptop (the `bms_sils_plantmod` worktree, temporary and session folders); its CSVs and job.json hold none. Rewriting the existing fixtures (21 files with such paths) and `evidence/2026-11-06` (106 files) is not accepted: they are byte-pinned by manifests and re-judge tests | R12 extended with a deterministic sanitiser for new fixtures, original and stored hashes in the manifest; S1 row; ARCH-03; G-CL row; risk 24 |
| F21 | The thermal scope is unclear (low) | Accepted. The plant files have three temperature breakpoints with the identified values replicated ("temperature is not identified", `m50t_cell_params.m` l.20-21) and validity `temperature_c` [25, 25] in all six stages (seven since 2026-11-30) | "Thermal scope" paragraph in section 5 (one-way coupling, no electrical change without new CELL identification, DUT input only through ARCH-15, `thermal_validity` only from imported releases, out-of-scope list); M03; ARCH-17; C33; risk 25 |
| F22 | Licence checks are missing (low) | Accepted. Licences existed only as a field of C33 and a rule of 9.3; the platform records CC BY 4.0 for its datasets (`docs/data_manifest.yaml`, README l.305-306), but the import gate checked nothing | `parameter_files` provenance with licence (C27), licences in the lock (C29), licence check in the kit's static level (C31) and in the import tool (6.5), `THIRD_PARTY.md` for the editor (S2, 9.3-6), ARCH-09, ARCH-17 |

**Open after this review.** S0's gates at `b6c25e8` (G-CL in a fresh sibling worktree, G-A, G-RJ, the G-PY count of a
fresh tree) had not run when this record was written. On 2026-11-11 the team lead approved the 22 findings and their
fixes together with the decisions of section 11 (all recommendations; ARCH-14..ARCH-20 later).
