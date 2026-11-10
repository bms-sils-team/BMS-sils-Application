# Decision log of the safety concept

Decisions D-01..D-20 are listed in section 10 of `design_ev_bms_safety.md` (D-20 was added on
2026-11-08). Each decision is made by a person in a named team role, with a date and a reason. The
platform never decides or judges these values (`PROJECT_DIRECTION.md`, "Team-authored draft safety
concept"). An approval records a team decision: it does not verify a value, and it is not an
approval by any authority or an assessment.

## 한국어 요약

- D-01(프로젝트 방향 문서 개정)은 2026-11-06 팀장이 설계서 1.5절 문안 그대로 승인했습니다.
- D-02 ~ D-19는 2026-11-08 팀장이 결정했고, 같은 날 D-20(임계값 우선순위와 비정상 설정)이
  더해졌습니다. 팀장이 시트에 직접 답한 것은 D-02, D-03, D-04, D-06, D-16, D-17입니다. 나머지는
  팀장의 지시("이를 제외한 나머지 부분들도 권장으로 모두 진행.")에 따라 설계서 권고안을 따랐습니다.
- 설계서 권고가 없는 하위 질문은 시트 작성자의 '안전한 선택'을, 그것도 없으면 Claude가 정한
  기본값을 썼습니다. 기본값은 아래 표에 "default"로 표시했고, 팀장이 언제든 바꿀 수 있습니다.
- 권고안과 다른 점은 두 가지입니다.
  - CUVS(2단 저전압 검출 임계값)는 2.10 V가 아니라 2.44 V입니다 (D-03, 확인 질문 Q1). 1단 CUV
    2.50 V와 위험 한계 2.00 V는 그대로입니다. 2.44 V는 2.10 V보다 높아서, SOC가 낮을 때 큰 방전
    전류가 흐르면 주행 중 2단 차단이 더 자주 일어날 수 있습니다 (SG-PROP). 팀장은 이를 알고
    결정했습니다.
  - 팀장 한 사람이 두 역할(안전 개념 책임자, 요구사항 책임자)을 모두 맡습니다 (D-12). 요구사항
    책임자가 따로 정해지면 다시 봅니다.
- D-20: 보호 임계값은 사용자가 시뮬레이션 전에 넣은 값을 쓰고, 빈 칸은 권장값을 씁니다. 1단만
  넣으면 권장 2단 보호도 함께 적용합니다. 설정 화면은 채널마다 1단 값, 2단 값, 값의 출처, 위험
  한계, 안전 범위 경계를 한 표로 보여 줍니다. 셀 사양에서 나온 안전 범위를 벗어난 설정은 '비정상
  설정'으로 표시하고, 시뮬레이션은 사용자 값으로 그대로 돌리며, 설정마다 FAIL 판정 행이 하나씩
  생깁니다.
- 결정된 값은 `requirements_draft.yaml`에서 approved가 되고, 승인 기록마다 내용 해시
  (content_sha256)가 붙습니다 (D-12). 승인은 팀의 결정 기록일 뿐 값이 옳다는 확인이 아닙니다.
  아직 정해지지 않은 항목은 아래 "Still DRAFT or open" 목록에 있습니다.
- 팀장 확인 (2026-11-09): YAML의 승인 기록 189건은 Claude가 팀장의 답을 옮겨 적은 것이고,
  D-20의 영어 문안도 Claude가 팀장의 메시지 1, 확인 질문 Q3, D-03 메모에서 옮겨 쓴 것입니다.
  팀장이 2026-11-09에 둘 다 확인하고 확정했습니다("모두 확인 및 확정."). 이제 승인 기록은 팀장의
  기록이고, 설계서 9.6절 Phase 1의 2번 작업(요구사항 폴더로 옮기기)의 전제 조건이 채워졌습니다
  (맨 끝 "Team lead confirmation of 2026-11-09").
- 2026-11-10에 설계서 9.6절 Phase 1의 핵심(요구사항 폴더의 안전 개념과 2단 요구사항 세트, 로더,
  정적 규칙, 근거 집계, D-20 설정 표)을 구현했고, 보고서·CLI·UI는 다음 구현 단계입니다. D-20 작업은
  Phase 1의 13번입니다. 13번의 우선순위('필수')와 작업량(2.5 pd)은 결정에 들어 있지 않고 Claude가
  기록하면서 제안한 것이라, 팀장이 바꾸거나 일부를 Phase 2로 옮길 수 있습니다.
- 2026-11-09 검토에서 기록을 바로잡았습니다. 결정된 값은 바뀌지 않았습니다 (맨 끝 "Record
  corrections of 2026-11-09").
- 팀장 결정 (2026-11-10): 구현 검토에서 나온 질문에 모두 권장안을 택했습니다("일단 추천 부분으로
  모두 작업 진행."). 사용자가 2단 COVS·CUVS·OTS 차단값을 넣으면 복귀값도 권장 행의 간격(0.13 V,
  0.26 V, 7 °C)을 지키며 함께 움직입니다. 1단과 같은 방식이고, 전류 채널은 두 단 모두 복귀값이
  고정입니다. 복귀 시나리오(REC) 안의 차단 쪽 체크도 차단 근거 범위에 넣기로 했습니다. 근거
  범위(evidence_scopes)는 승인 기록 대상이 아니어서 승인 기록은 바뀌지 않고, 다음 구현 단계에서
  반영합니다. ISO 26262-8 6절은 '증거 일부'로 표시합니다(구현 전에는 '증거 생성됨'). 같은 날 이
  기록과 설계서·README의 낡은 문장도 바로잡았습니다 (맨 끝 "Team lead decisions of 2026-11-10").

## Decisions

All decisions of 2026-11-08 were made by the team lead, who holds both team roles (D-12). The
"Chosen" column is a summary; "Details per decision" below has every sub-item with its source.

| Id | Decision | Status | Chosen | Decided by (role) | Date | Reason |
|---|---|---|---|---|---|---|
| D-01 | Amend `PROJECT_DIRECTION.md` so the platform may carry a team-authored DRAFT safety concept as traceability data | approved | the text of design section 1.5, word for word (now in `PROJECT_DIRECTION.md`) | team lead (safety-concept owner) | 2026-11-06 | precondition for any implementation of the safety concept; it keeps the rule that the platform never determines or judges ASIL, FTTI or limits |
| D-02 | ASIL values and HARA choices | approved | The whole recommendation: one goal per cause with the ASILs of design 4.2 (SG-OVCH D, SG-OVDCH B, SG-OTEMP C, SG-LTCH B, SG-OCUR C, SG-SHORT D in hardware, SG-PROP C, SG-REGEN B, SG-SHOCK B); the eight choices of design 3.5, HE-01..HE-18, the HARA rules and the not-rated combination as drafted. | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (box "accept the whole recommendation" checked); design reason: per-cause goals trace per DUT channel and keep latent hazards at their lower exposure, with SG-OVCH at D as the conservative anchor (3.5, 4.2) |
| D-03 | Two-tier concept, hazard limits and detection thresholds | approved | Two tiers as in design 4.4 with hazard limits 4.25 V / 2.00 V / 60 °C / 0 °C while charging / 1.25 × continuous current and detection thresholds COVS 4.23 V, **CUVS 2.44 V** (recommendation 2.10 V), OTS 57 °C, UTC 2 °C (v3), 1.2 × continuous current; N = 3 ticks; tier 1 related, not credited; no decomposition; immediate tier-2 cut in every mode. The user-facing addition to 8-1 is D-20. | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | team lead: full agreement with the two tiers, with a simple threshold display and the user's values first (sheet note 8-1, message 1); clarification Q1: 2.50 V stays the tier-1 threshold, 2.44 V is tier 2 and 2.00 V the hazard limit (SR-05 margin 0.44 V ≥ 0.06 V); Q2: N = 3 keeps the 4-tick budget of D-04 |
| D-04 | FTTI values, reference point and budgets | approved | The whole recommendation: SG-OVCH 800 ms; SG-OTEMP, SG-LTCH, SG-OCUR 1.0 s; SG-OVDCH no short FTTI (latch before the next charge, 1.0 s design rule for the cut); SG-SHORT 100 ms (hardware); counted from the true crossing of the detection threshold; sensing 100 ms + 4 ticks + switch 50 ms + margin ≥ 150 ms in integers; hold K = 1 as an approved exception; SG-LTCH relaxation later. | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (box "accept the whole recommendation" checked); design reason: the ASIL D source value (800 ms) for the ASIL D goal and Marcos 2021 (1.0 s) for the others, inside the verified 0.1–1.0 s range; 0.8 s costs nothing at ts = 0.1 s with N = 3 (4.3.2, 4.3.4) |
| D-05 | ASIL of regulation-driven requirements | approved | FSR-DIAG-01, FSR-WARN-01/02, FSR-OCUR-05 and the eight TSR/SWSR rows below them stay QM and not credited, linked by `related_goals` and `regulation_refs`; D-05 is reopened if a warning is used as the argument for a C class (for example C2). | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"); design reason: the HARA gives no credit to warnings, and ASIL inheritance happens only through credited links (3.1, 5.1) |
| D-06 | Regulations and editions in scope | approved | The list of design 6.2: UN R100 03 series (main) with the 05 series 6.15 and Annex 9K para 5; KMVSS 제18조의3, 제112조의14 with 시행세칙 별표1 제48호, and 자동차관리법 제30조의7; GB 38031-2025 (notified draft, paraphrased); ISO 6469-1:2019 + Amd 1:2022 by clause title only. The 3S4P pack is stated as a low-voltage surrogate; A-01 is confirmed. | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (box "accept the whole recommendation" checked); design reason: the Korean protection tests nearly transpose R100 03-series Annex 9, so one REG family serves both; the 05 series is needed only for the propagation warning (6.2, 6.6) |
| D-07 | DUT interface v3 and the v2 fail-safe policy meanwhile | approved | DUT interface v2 and its fail-safe rule stay unchanged for the demo; the driving case stays the recorded realisation gap DEV-03. Interface v3 starts after the demo (Phase 3); the roadmap names the eight items of the recommendation. | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"); design reason: FSR-SENS-01 is mode-conditional, so v2's behaviour is a recorded gap, not a conflict, and the pre-demo plan must not change REQSET-M50T-3S4P-V0 (5.3, 5.8, 9.1) |
| D-08 | OT fault bit as the UN R100 6.14 thermal-event signal | approved | No: the OT fault bit is not used as the signal; matrix D row 8 shows "missing" until the v3 warning output exists. | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"); design reason: the regulation means a temperature significantly above the maximum operating temperature (65 °C team value), not the 55 °C trip |
| D-09 | Safety mechanisms the DUT must implement | approved | v2 now: tier-2 trips via the safety profile, fail-safe on invalid input, configuration and state, defined post-fail-safe behaviour; v3: the ten mechanisms of list B; outside the DUT: the six items of list C. Calibration scheduling stays outside the DUT (recommendation) and is checked in SIL by the Phase 2 reference scheduler (default). | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"); design reason: list A fits the v2 contract, list B needs v3 inputs, outputs or state, list C is hardware or target work (2.3, 4.4, 5.6) |
| D-10 | Clause-number corrections in the evidence map | approved | Correct the ISO 26262-6:2018 clause numbers now from the two secondary sources, marked "secondary source, to verify"; check them against a university-library copy before the final report; merge the three new-item lists into one (default). | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"); design reason: two secondary sources agree on numbers that differ from today's map, and the mark shows that they are not yet verified (1.6, 7.2) |
| D-11 | Post-fail-safe behaviour and latches | approved | Now (v2): per-channel recovery (REQ-FS-AFTER-02 as written); with v3: latched until reset; the v2 quasi-latch is evaluated after the demo and not used for it; for repeated current trips (DEV-08) a retry limit or a latch is chosen when v3 is designed. | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"); design reason: (a) matches the native v2 behaviour and makes the undefined REQ-FS-AFTER-01 checkable; latch and reset are v3 items (5.5, 5.6) |
| D-12 | Approval roles and version binding | approved | Approvals are bound to a version and a content sha256; role names "safety-concept owner (team role)" and "requirements owner (team role)". The team lead holds both roles until a requirements owner is named (deviation). Approval entries are recorded with their hash at decision time and shown as approved; the loader's hash check comes in Phase 2 (default). | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation for the binding and the role names (instruction "the rest as recommended"); the team lead decides alone and no second person is named, so one person holds both roles (default, Process below) |
| D-13 | Numeric DRAFT parameters | approved | The draft values are accepted (sensor accuracy, allowances, latch 2.01 V, comparator 4.24 V with ≤ 5 mV, current factors 1.2 and 1.25, margin ≥ 150 ms, hold K = 1, brake blending 200 ms, declared maximum charge current 9.70 A, plausibility windows, mission envelope and error split, REG parameters of design 6.4), except CUVS 2.44 V (D-03). | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"; no per-value review is recorded: the sheet's bulk box, which would mean "reviewed one by one, nothing to change", is not checked); the detection thresholds and current factors follow the team lead's D-03 answers (CUVS 2.44 V), the margin and the hold the D-04 answers |
| D-14 | Unit-level profile items and tools | approved | Keep design 7.7a (U1–U7) at the unit ASIL D; U1 covers or justifies every statement, decision and MC/DC condition; one MISRA-capable analyser, named after a tool trial; a written data-flow analysis before any tool-based one, done in Phase 2 (default); Tier A coverage with clang/LLVM in MC/DC mode, cross-checked with Simulink Coverage (default; the design 7.3 proposal). | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"); design reason: the DUT unit takes the highest ASIL of its requirements, D (7.1, 7.7) |
| D-15 | When to fix the datasheet page citations | approved | After the demo, together with a full Tier A/B rerun (8 rows, 11 citations in REQSET-M50T-3S4P-V0: the 7 rows and 9 citations the sheet found, plus REQ-CUV-TRIP-01 found on 2026-11-09); V0 stays byte-identical until then. | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"); design reason: editing V0 changes its sha256 while run records, suites and `dut/dut_params_v2.json` point to the old hash, and nothing checks that today (9.1) |
| D-16 | Arbitration between battery goals and SG-PROP / SG-REGEN | approved | Option (a): at tier-1 limits while driving the protection warns and limits power, without a cut; at a tier-2 detection threshold it cuts at once in every mode; no emergency operation after a detection threshold. | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (box "accept the whole recommendation" checked); design reason: it keeps every battery FTTI meaningful and needs no EOTTI value without a source (4.7) |
| D-17 | Korean status words and forbidden-word lists | approved | The four Korean status words of design section 0 and the forbidden-word lists are adopted; the longer lists in `requirements_draft.yaml` are the reference (sheet suggestion); verdicts stay PASS / FAIL / INCONCLUSIVE in English on every screen (default). | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (box "accept the whole recommendation" checked); design reason: other translations read like a verdict about the standard; status and verdict stay separate columns (section 0, 8.2) |
| D-18 | Handling of research notes that restate ISO tables | approved | Keep `research_iso26262.md` out of the repository and all deliverables and redact §4.3–4.5 and §5.4 just before anyone shares the folder; exclude the revision-1 design backup and the downloaded third-party documents from any sharing (sheet suggestion); Claude redacts at the team lead's request, and the notes stay in a local folder outside the repository and OneDrive (default). | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"); design reason: the note restates secondary-source recommendation levels of ISO tables cell by cell, and paid standards are cited by number only (1.6) |
| D-19 | Legitimate pulse currents and the current-limit form | approved | Keep pulse currents above the continuous rating out of the MISSION envelope until a pulse rating is known (DEV-09 stays visible); keep the fixed limit (1.2 × continuous rating, 0.3 s) now and consider an I²t limit in v3; the pulse values stay blank. | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | accepted the design recommendation (instruction "the rest as recommended"); design reason: no source gives the M50T pulse rating, and the design does not create values without a source (5.8, A-32) |
| D-20 | Threshold precedence and abnormal settings | approved | The user's thresholds are used and blank fields take the recommended values (tier 1 from `bms_core/recommend.py`, tier 2 from D-03); with only tier-1 values entered, the recommended tier-2 protection applies as well. A setting on the unsafe side of the cell-specification safety envelope is an abnormal setting: it is marked, the run still uses it, and it gets its own FAIL check row (full text below). | team lead (safety-concept owner and requirements owner, see D-12) | 2026-11-08 | team lead: message 1 (user-set protection thresholds come first, recommended values otherwise; a parameter outside the range the cell specification gives with two-tier protection is abnormal), clarification Q3 and the D-03 notes 8-1 and 8-6 (2); the English text was written by Claude from these sources (the team lead confirmed the wording on 2026-11-09) |

## Details per decision

Source tags used below:

- **team lead (box)**: the team lead checked this box on the sheet.
- **team lead (bulk box)**: covered by the box "accept the whole recommendation" that the team lead
  checked on the sheet; the box text lists what the recommendation means per sub-item.
- **team lead (value)**: the team lead wrote this value or text on the sheet.
- **team lead (Qn)**: settled in the clarification dialog of 2026-11-08 (the answers are final).
- **design recommendation**: the sheet leaves this open; the design's recommendation (section 10
  and the section it cites) applies under the team lead's instruction "the rest as recommended"
  (message 2).
- **sheet suggestion**: the design has no recommendation here; the sheet writer's safe choice
  (marked on the sheet as the writer's opinion) applies under the same instruction.
- **default**: no recommendation existed; default chosen by the assistant under the team lead's
  instruction of 2026-11-08; the team lead may change it.

No sheet carries a written reason or question; the reasons above come from the messages, the
clarifications and the design.

### D-02 ASIL values and HARA choices

Team lead's answer (verbatim, the only mark on the sheet, line 460):

> [V] 권고안 전체 채택 (8-1 ~ 8-13 모두 권고: 원인별 목표, 4.2절의 ASIL, 3.5절 판단 8개 모두 초안,
> HE-01~HE-18 초안, HARA 규칙과 평가 제외 그대로)

| Item | Chosen | Source |
|---|---|---|
| 8-1 Goal granularity | one goal per cause: the nine goals of design 4.2; no aggregated thermal goal at D | team lead (bulk box) |
| 8-2 Severity of the garage fire (HE-01) | S3; SG-OVCH and HE-12 stay D | team lead (bulk box) |
| 8-3 Exposure of charging (OS-01) | E4 (charging counts as operating time) | team lead (bulk box) |
| 8-4 Exposure of cold charging (OS-06) | E2; SG-LTCH stays B | team lead (bulk box) |
| 8-5 Controllability of propulsion loss (HE-09) | C3; SG-PROP stays C | team lead (bulk box) |
| 8-6 Severity of a discharge over-current (HE-08) | S3; SG-OCUR stays C, incl. OCCS and OCDS | team lead (bulk box) |
| 8-7 Controllability of a regen loss (HE-14) | C2; SG-REGEN stays B | team lead (bulk box) |
| 8-8 Situation of an external short (HE-17) | OS-01 unattended charging, C3, ASIL D; SG-SHORT stays D, allocated to hardware | team lead (bulk box) |
| 8-9 Exposure of hot cells while AC charging (HE-18) | E2; HE-18 stays B, SG-OTEMP stays C | team lead (bulk box) |
| 8-10 HARA rules (design 3.1) | all adopted as written | team lead (bulk box) |
| 8-11 Not-rated MB-05a × OS-01 | kept not rated (capability argument, A-10) | team lead (bulk box) |
| 8-12 HE-01..HE-18 | as drafted in design 3.4 (S/E/C, ASIL): HE-01 S3/E4/C3 D; HE-02 S3/E3/C2 B; HE-03 S3/E2/C3 B; HE-04 S3/E2/C3 B; HE-05 S3/E3/C3 C; HE-06 S3/E2/C3 B; HE-07 S3/E3/C2 B; HE-08 S3/E4/C2 C; HE-09 S2/E4/C3 C; HE-10 S1/E4/C1 QM; HE-11 S1/E2/C1 QM; HE-12 S3/E4/C3 D; HE-13 S3/E2/C3 B; HE-14 S2/E4/C2 B; HE-15 S2/E3/C2 A; HE-16 S3/E2/C3 B; HE-17 S3/E4/C3 D; HE-18 S3/E2/C3 B | team lead (bulk box) |
| 8-13 Goal ASILs | SG-OVCH D, SG-OVDCH B, SG-OTEMP C, SG-LTCH B, SG-OCUR C, SG-SHORT D (hardware), SG-PROP C, SG-REGEN B, SG-SHOCK B (outside the DUT); HE-10 and HE-11 are QM without a goal; tier-2 rows inherit COVS D, CUVS B, OTS C, UTC B, OCCS and OCDS C | team lead (bulk box) |

- Deviations: none.
- Follow-up: 9.6 Phase 1 item 2 (concept file with the approved ASILs and the approval record),
  item 3 (requirement-level profiles of 7.7b and the roll-up of 8.2), item 4 (matrix A shows the
  goal ASILs with the approved badge), item 6 (tests 2 and 5); Phase 2: version-bound approvals.
- Open points: the ASIL column was read from ISO 26262-3:2018 Table 4 through secondary sources;
  the check against a purchased or library copy (A-09) stays open and the approval does not
  replace it. The ratings marked [A] stay assumptions (A-06, A-07, A-08, A-10). A-07 names a "team
  HARA review" as its confirmation; whether this acceptance counts as that review is not stated.

### D-03 Two-tier concept with hazard limits and detection thresholds

The team lead answered item by item (the bulk box is not checked). Answers in the team lead's
words (verbatim):

> 8-1 (line 316): [V] 직접 입력: 2단 보호 채택안에는 전적으로 동의, 단 사용자가 시뮬레이션을 진행할
> 때 임계값을 간단하게 표기할 수 있으면 좋음. 제안: 시뮬레이션 전 세부 임계값 설정에는 단일, 2단
> 보호가 모두 존재하며, 단일만 사용자가 기입했을 경우 우리가 권장하는 2단 보호도 적용하여 보호하도록
> 진행.

> 8-5 (lines 333-337), the values written into the blanks: 4.25 / 2.5 / 60 / 0 / 1.25

> 8-6 (lines 341-345), the values written into the blanks: 4.23 / 2.44,다만 시뮬레이션 이전 사용자가
> 특정 임계값을 원하면 이에 적용해야됨. / 57 / 2 / 1.2

> 8-7 (line 349), the value written into the blank: 4

| Item | Chosen | Source |
|---|---|---|
| 8-1 Protection structure | two tiers as in design 4.4 (full agreement), plus the addition: before a run the threshold setup offers tier 1 and tier 2 in a simple display, and when the user enters only tier-1 values the recommended tier-2 protection applies as well; recorded as D-20 | team lead (value) |
| 8-2 Margin rule SR-05 | adopted: \|hazard limit − detection threshold\| ≥ sensor error + rise allowance | team lead (box) |
| 8-3 Status of tier 1 | related, not credited for the battery goals; only the no-cut-before-qualification property of the discharge-side tier-1 rows is credited to SG-PROP (SWSR-PROP-04a) | team lead (box) |
| 8-4 ASIL decomposition | none | team lead (box) |
| 8-5 (1) Hazard limit, over-charge | max group voltage ≤ 4.25 V (datasheet 2.6) | team lead (value) |
| 8-5 (2) Hazard limit, over-discharge | min group voltage ≥ 2.00 V (datasheet 2.8). The sheet value "2.5" was superseded by Q1: 2.50 V, the cell-specification minimum discharge voltage, stays the tier-1 threshold CUV (REQ-CUV-TRIP-01). | team lead (Q1); the value written on the sheet (2.5) was superseded |
| 8-5 (3) Hazard limit, over-temperature | hottest cell ≤ 60 °C (Marcos 2021, A-11) | team lead (value) |
| 8-5 (4) Hazard limit, cold charging | coldest cell ≥ 0 °C while charging (datasheet p.9) | team lead (value) |
| 8-5 (5) Hazard limit, over-current (team proxy) | sustained current above 1.25 × the maximum continuous current of the active temperature region (A-14) | team lead (value) |
| 8-6 (1) COVS | 4.23 V (4.25 − 0.010 sensor error − 0.010 rise allowance) | team lead (value) |
| 8-6 (2) CUVS | **2.44 V**, the team lead's value (recommendation 2.10 V = 2.00 + 0.010 + 0.050, rounded up). SR-05: 2.44 − 2.00 = 0.44 V ≥ 0.010 + 0.050 V. Below 2.44 V the discharge path is cut at once (8-8). The note asks that a threshold the user wants before a run is applied (D-20). | team lead (value), confirmed by Q1 |
| 8-6 (3) OTS | 57 °C (60 − 2 K − 1 K) | team lead (value) |
| 8-6 (4) UTC (charge only, v3) | 2 °C (0 + 2 K) | team lead (value) |
| 8-6 (5) Current detection factor | 1.2 × the maximum continuous current of the active region (25 °C run: OCCS 16.30 A, OCDS −34.92 A) | team lead (value) |
| 8-7 Tier-2 qualification N | 3 ticks. The sheet value "4" was superseded by Q2. | team lead (Q2); the value written on the sheet (4) was superseded |
| 8-8 Tier-2 reaction | cut at once in every operating mode (the battery goal wins at its threshold; arbitration in D-16). Paths per goal (design 4.2): over-charge cuts charging incl. regen (latch in v3); cold charging cuts charging only; over-temperature cuts both paths; over-discharge cuts discharging, plus the charge-inhibit latch (v3); over-current cuts the path of its direction | team lead (box) |

Per-region current values for 3S4P (detection 1.2 × / hazard proxy 1.25 ×): charge [−100, 25) °C
6.98 / 7.28 A; charge [25, 200] °C 16.30 / 16.98 A; discharge [−100, 10) °C −11.64 / −12.13 A;
discharge [10, 25) °C −69.84 / −72.75 A; discharge [25, 200] °C −34.92 / −36.38 A.

Clarifications of 2026-11-08 (the answers are final):

- **Q1.** The D-03 answer had the over-discharge hazard limit 2.5 V (8-5 (2)) and CUVS 2.44 V
  (8-6 (2)), which breaks SR-05 (the detection threshold must lie on the safe side of the hazard
  limit by at least sensor error + fall allowance = 0.010 + 0.050 V). Answer chosen by the team
  lead: "2단 2.44 / 한계 2.00". The cell-specification minimum discharge voltage 2.50 V stays the
  tier-1 operating threshold (CUV, REQ-CUV-TRIP-01); the tier-2 detection threshold CUVS is 2.44 V;
  the hazard limit stays 2.00 V (datasheet item 2.8). Order 2.50 > 2.44 > 2.00; SR-05 margin
  0.44 V ≥ 0.06 V. Below 2.44 V is abnormal and the discharge path is cut at once (tier-2 reaction,
  8-8). The team lead was told the known consequence: 2.44 V is higher than 2.10 V, so a large
  discharge current at low SOC can trigger the tier-2 cut while driving more often (SG-PROP).
- **Q2.** The D-03 answer 8-7 had N = 4 ticks, while the accepted D-04 recommendation fixes
  B_sw = 4 ticks = N 3 + d 1. Answer: N = 3 (the recommendation): budget 4 ticks = 400 ms, SG-OVCH
  margin 250 ms.
- Q3 is recorded under D-20.

- Deviations: (1) CUVS 2.44 V instead of the recommended 2.10 V. The band between CUV 2.50 V and
  CUVS narrows from 0.40 V to 0.06 V; at low SOC a large discharge current can reach the tier-2 cut
  while driving more often (SG-PROP), which weakens assumption A-28 for the under-voltage channel.
  The team lead accepted this (Q1). (2) 8-1 was answered with own text instead of option (a): the
  structure is the recommended one, plus the user-facing addition recorded as D-20.
- Follow-up: 9.6 Phase 1 item 1 (schema 1.1 and loader with `max_exclusive`), item 2 (Document 2
  with CUVS 2.44 V; REQSET-M50T-3S4P-V0 unchanged), item 3 (SR-05 and SR-10, compared in integer
  units such as mV and 0.1 K: 4.23 V, 57 °C and 2 °C all lie exactly on the SR-05 bound, and a
  float subtraction already gives a false finding for 4.23 V; running these rules on the approved
  values repeats the static part of the 5.7 self-check with CUVS 2.44 V), item 6 (tests 11 and
  12), item 7 (repeat the 174-scenario Tier A run with CUVS 2.44 V; item 7 is "should" and on the
  cut list: if it is cut, the 2026-11-06 run, made with 2.10 V, is not shown as evidence for the
  2.44 V profile), item 9 (SR-11 configuration hash for the new calibration; SR-12 still holds:
  2.53 − 0.010 = 2.52 V > 2.50 V > 2.44 V), item 12 (REG-ODC expectation "CUVS trips 3 ticks
  after min ≤ 2.44 V"), item 13 (D-20).
- Open points: the SG-PROP consequence of 2.44 V is recorded in design 4.7 and A-28, not as a
  separate known deviation; the MISSION envelope (min group voltage 2.53 V) does not reach below
  2.50 V, so no planned check measures how often the 2.44 V cut occurs while driving.

### D-04 FTTI values, reference point and budgets

Team lead's answer (verbatim, the only mark on the sheet, line 401):

> [V] 권고안 전체 채택 (8-1 ~ 8-6 모두 권고: SG-OVCH 800 ms, SG-OTEMP·SG-LTCH·SG-OCUR 1.0 s,
> SG-OVDCH 짧은 FTTI 없음(래치 + 방전 차단 1.0 s 설계 규칙), SG-SHORT 100 ms 하드웨어, 정보용 FTTI
> 그대로, 기준점 = 실제 신호의 검출 임계값 통과, 예산 = 센서 100 ms + 4틱 + 스위치 50 ms + 여유
> 150 ms 이상(정수 계산), hold K = 1은 승인된 예외, SG-LTCH 완화는 나중에)

| Item | Chosen | Source |
|---|---|---|
| 8-1 FTTI approach | SG-OVCH 0.8 s, the other battery goals 1.0 s | team lead (bulk box) |
| 8-2 (1) SG-OVCH | 800 ms (ASIL D source Infineon AN1104; margin 250 ms) | team lead (bulk box) |
| 8-2 (2) SG-OTEMP | 1000 ms (Marcos 2021) | team lead (bulk box) |
| 8-2 (3) SG-LTCH | 1000 ms (relaxation later, 8-6) | team lead (bulk box) |
| 8-2 (4) SG-OCUR | 1000 ms | team lead (bulk box) |
| 8-2 (5) SG-OVDCH | no short FTTI; the charge-inhibit latch is set as soon as its condition qualifies and persisted before power-down (v3); the discharge cut (CUVS, now 2.44 V) uses the 1.0 s design rule (100 + 400 + 50 ms + margin 450 ms) | team lead (bulk box) |
| 8-2 (6) SG-SHORT | 100 ms from the short-circuit onset, allocated to hardware; the software over-current trip is a non-credited backup | team lead (bulk box) |
| 8-2 (7) Informative FTTIs | SG-PROP 200 ms, SG-REGEN 200 ms (AoU-13), SG-SHOCK 30 ms (not applicable in SIL) | team lead (bulk box) |
| 8-3 Reference point | the true signal crossing the detection threshold while the causing condition persists; the sensing share is inside the budget | team lead (bulk box) |
| 8-4 Budget | sensing 100 ms (A-03); B_sw 4 ticks = N 3 + d 1 = 400 ms; switch 50 ms (A-04); margin ≥ 150 ms (A-33); integer arithmetic (FHTI 550 ms) | team lead (bulk box) |
| 8-5 Hold K = 1 (v3) | approved exception: n_sw + K ≤ B_sw + K_approved with K_approved = 1; degraded FHTI 650 ms, margin 150 ms (SG-OVCH) / 350 ms | team lead (bulk box) |
| 8-6 SG-LTCH relaxation | reviewed later; 1.0 s now | team lead (bulk box) |

- Deviations: none.
- Follow-up: 9.6 Phase 1 item 2 (timing block, FTTI and budgets approved; `reaction_budget`
  4 ticks on every tier-2 row), item 3 (SR-03 and SR-04 in integers; the degraded budget is
  accepted only with the approved exception), item 6 (test 4), item 8 (CHK-REACTION-BUDGET and test 7);
  Phase 2: T4 hazard-limit checks and T5 TTL runs; target timing on HIL later (7.5).
- Open points: the budget inputs stay assumptions (sensing A-03, switch opening A-04, margin
  A-33); SIL cannot check them. The SG-LTCH relaxation has no date or value. With the hold (v3) the
  SG-OVCH margin is exactly the 150 ms minimum. The latent-fault FDTI (design 4.3.5) needs T5 runs,
  which stay INCONCLUSIVE until the plant is validated near SOC 1 (A-29).

### D-05 ASIL of regulation-driven requirements

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 Class of the four regulation-driven FSRs (FSR-DIAG-01, FSR-WARN-01, FSR-WARN-02, FSR-OCUR-05) and the eight rows below them (TSR-DIAG-01, TSR-WARN-01, TSR-WARN-02, TSR-OCUR-05, SWSR-DIAG-01, SWSR-WARN-01, SWSR-WARN-02, SWSR-OCUR-04) | (a) QM, not credited, linked by `related_goals` and `regulation_refs` | design recommendation |
| 8-2 Revisit condition | recorded: D-05 is reopened if a warning is used as the argument for a C class (for example C2) | design recommendation |
| 8-3 ASIL per row (only for option (b)) | not applicable | design recommendation |

- Deviations: none.
- Follow-up: Phase 1 item 2 (rows unchanged; approval recorded), item 3 (SR-02: these rows carry
  no credited link), item 4 (grey "related, not credited" block in matrix B; matrix D through
  `regulation_refs`); Phase 2 CHK-DIAG-MASK-INTERVAL and Phase 3 v3 warning and charge-stop
  outputs, verified with the QM requirement-level profile. When the C-class rationales of the HARA
  are reviewed (A-07), check that none relies on a warning.
- Open points: the 8.2 parent rule uses credited children only, so a regulation clause linked only
  to related rows (for example R100 6.14) gets no status from the literal rule, while the 6.3
  table shows "missing"; `bms_core/safety.py` needs an explicit rule. The C2 rationale of HE-08
  ("the driver can usually stop and exit") does not say what alerts the driver; if it is a warning,
  the revisit condition applies.

### D-06 Regulations and editions in scope

Team lead's answer (verbatim, the only mark on the sheet, line 319):

> [V] 권고안 전체 채택 (아래 8-1~8-7을 모두 권고대로)

| Item | Chosen | Source |
|---|---|---|
| 8 (top choice) | (a) the list of design 6.2 as it is | team lead (bulk box) |
| 8-1 UN R100 03 series (Rev.3 with supplements 1–5, ECE/TRANS/WP.29/2020/109) | included as the main reference | team lead (bulk box) |
| 8-2 UN R100 05 series (ECE/TRANS/WP.29/2025/41) | included, limited to 6.15 and Annex 9K para 5 | team lead (bulk box) |
| 8-3 KMVSS 제18조의3, 제112조의14 and 시행세칙 (국토교통부고시 제2026-359호) 별표1 제48호 | included | team lead (bulk box) |
| 8-3 extra question: also list 자동차관리법 제30조의7 | yes, as in design 6.2 (matrix D row 15, not applicable in SIL); the YAML entry KMVSS-112-14 already carries it | sheet suggestion |
| 8-4 GB 38031-2025 | included, verified against the notified draft text and paraphrased only | team lead (bulk box) |
| 8-5 ISO 6469-1:2019 + Amd 1:2022 | included by clause title only; content not verified (A-20) | team lead (bulk box) |
| 8-6 Surrogate sentence | stated in the report, slides and REG rows: "The 3S4P pack (max 12.6 V) is a low-voltage surrogate, not a high-voltage REESS." | team lead (bulk box) |
| 8-7 Assumption A-01 | confirmed | team lead (bulk box) |

- Deviations: none (the extra question had no recommendation; section 10's sentence omits
  자동차관리법 제30조의7, which 6.2, 6.3 row 15 and the YAML list).
- Follow-up: Phase 1 item 4 (matrix D with edition and verification level per row; quotes only on
  UNECE and Korean rows), items 11-12 (REG rows list the deviations of 6.5, incl. item 5); the
  surrogate sentence in the report and the demo slides; before the final report, confirm A-02
  (R100 high voltage starts above 60 V DC) from the adopted UN text.
- Open points: design 6.3 rows 13-14 cite KMVSS 제18조의5, KMVSS 제18조의7 and the R100 05-series
  6.16 (all not applicable in SIL) without a `regulation_map` entry; decide whether matrix D shows
  them from the 6.3 text or the YAML gets entries. A-02 and A-20 stay unverified.

### D-07 DUT interface v3, and the v2 fail-safe policy meanwhile

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 When to build v3 | after the demo, as Phase 3 | design recommendation |
| 8-2 v2 rule "one invalid tick → both permissions 0 on that tick" | kept unchanged for the demo; the driving case stays the recorded realisation gap DEV-03 (FSR-SENS-01a charging/parked is realised today, FSR-SENS-01b driving needs v3) | design recommendation |
| 8-3 Items of v3 (roadmap) | the eight items of the recommendation: (1) latched faults with a reset input, the deep-discharge charge-inhibit latch and latch restore at start-up; (2) operating-mode input; (3) two temperature inputs; (4) freshness indicators; (5) charge-only temperature windows (OTC 45 °C, UTC 2 °C); (6) plausibility windows as calibration data; (7) warning and power-limit outputs; (8) hold-last-value | design recommendation |

- Deviations: none.
- Follow-up: before the demo, no change to `dut/interface/bms_dut_v2.h`, the DUT code or
  REQSET-M50T-3S4P-V0 (9.1); Phase 1 item 4 (matrix G with DEV-01..DEV-12 and the availability
  finding of 5.5), item 10 (matrix F); the demo roadmap slide names the eight items; Phase 3:
  header, example DUT, v2-to-v3 adapter, harness, generators, oracle channels and kinds.
- Open points: the eight items leave out things other decisions need in v3: the stuck-switch flag
  output (D-09 B7), the caller-owned state block (hold-last-value, stuck detection, dT/dt, latches
  and the DEV-08 retry limit need it), the degraded flag, the charge-stop request output (D-05) and
  the parallel tier-2 channels (DEV-11; D-20 needs them for concurrent tiers). Reconcile the v3
  scope when v3 is designed (the D-09 list is the larger one).

### D-08 OT fault bit as the UN R100 6.14 thermal-event signal

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 Use the OT fault bit as the signal for the demo | (b) no; matrix D row 8 (R100 6.14) shows "missing" with the reason: v2 has no warning output, the v3 warning output (REQ-WARN-TE-01) is needed | design recommendation |
| 8-2..8-4 Signal, note text, evidence (only for (a)) | not applicable | design recommendation |

- Deviations: none.
- Follow-up: Phase 1 item 4 (row 8 shows "missing" with one reason line; neutral status badges);
  one line in the demo script (after the parallel review of `docs/demo_script.md`); Phase 3: v3
  warning output, REQ-WARN-TE-01 and the REG-TE scenario.
- Open points: the same roll-up gap as D-05 (row 8 links only related rows).

### D-09 Which safety mechanisms the DUT must implement

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 [A1] Tier-2 trips through the safety calibration profile (SWSR-OVCH-01, SWSR-OVDCH-01, SWSR-OTEMP-01, SWSR-OCUR-01/-02, SWSR-OVCH-04, SWSR-OVDCH-04, SWSR-PROP-04b) | v2 now (V2-PROFILE); reachable status partial; concurrent operation with tier 1 not verified (DEV-11) | design recommendation |
| 8-2 [A2] Fail-safe on invalid input, configuration and state | v2 now; input uses today's evidence; configuration and state need FS-CFG/FS-STATE, the runner override and CHK-FS-ON-CORRUPT (Phase 2) | design recommendation |
| 8-3 [A3] Defined post-fail-safe behaviour (REQ-FS-AFTER-02) | v2 now, per-channel recovery as D-11 8-1 | design recommendation |
| 8-4 [B1] Latch and reset input, retry limit for repeated current trips | v3; the v2 quasi-latch is evaluated after the demo and not used for it | design recommendation |
| 8-5 [B2] Charge-inhibit latch after deep discharge (2.01 V) | v3 | design recommendation |
| 8-6 [B3] Charge temperature windows UTC 2 °C and OTC 45 °C | v3 (two temperature inputs, charge-only channels) | design recommendation |
| 8-7 [B4] Start-up rule | v3 | design recommendation |
| 8-8 [B5] Plausibility over time (stuck, drift) | v3; until then Tier B sensor faults are a residual-risk observation only, never a DUT FAIL | design recommendation |
| 8-9 [B6] Stale-data and polarity checks | v3 | design recommendation |
| 8-10 [B7] Stuck-switch flag | v3 | design recommendation |
| 8-11 [B8] Hold-last-value, K = 1 | v3 (uses the D-04 exception; conflicts with the v2 contract that D-07 keeps) | design recommendation |
| 8-12 [B9] Warnings (thermal event, propagation, separate warning output) | v3; QM and not credited (D-05); matrix D row 8 per D-08 | design recommendation |
| 8-13 [B10] Power limits while driving (discharge limit, announced regen limit) | v3 (needs the mode input and power-limit outputs; precondition of D-16 (a)) | design recommendation |
| 8-14 [C1] External short circuit within 100 ms | outside the DUT (hardware), not applicable in SIL; the software trip is a non-credited backup (REG-ESC) | design recommendation |
| 8-15 [C2] Second-level over-voltage comparator 4.24 V | outside the DUT (hardware), not applicable in SIL | design recommendation |
| 8-16 [C3] Latches in NVM | outside the DUT, not applicable in SIL | design recommendation |
| 8-17 [C4] Second disconnect path and breaking-capability rule | outside the DUT, not applicable in SIL | design recommendation |
| 8-18 [C5] Latent-fault tests before each charge and every 8 h | outside the DUT, not applicable in SIL | design recommendation |
| 8-19 [C6] Calibration block integrity (CRC, version) | outside the DUT, not applicable in SIL | design recommendation |
| 8-20 [C7] Calibration scheduling (TSR-OCUR-06, AoU-14) | outside the DUT (platform software), checked in SIL by the Phase 2 reference calibration scheduler in the Tier A runner plus a check; TSR-OCUR-06 stays NEW-CHECK and missing until built; until then MISSION and REG profiles stay inside one temperature region or are labelled (DEV-07) | default: no recommendation existed; default chosen by the assistant under the team lead's instruction of 2026-11-08; the team lead may change it (the recommendation "outside the DUT" is kept; only the SIL check is the default) |

- Deviations: none from a recommendation. 8-20: section 10 lists calibration scheduling under
  "hardware and platform (outside SIL)", while 5.8 (DEV-07), 9.6 and the YAML (`new_check`) plan a
  reference scheduler; the design reads two ways, so the default above was chosen.
- Rows the design classifies but section 10 does not name keep their classes: SWSR-PROP-01 and
  SWSR-DIAG-01 are NEW-CHECK (v2); SWSR-SENS-02, SWSR-OCUR-04, the parallel tier-2 channels and the
  two temperature inputs are v3; the OUT rows stay out of SIL.
- Follow-up: A1: Phase 1 items 2, 4 (label "verified with the v2 safety calibration profile;
  concurrent operation with tier 1 not verified"), 7 and 8. A2: Phase 2 FS-CFG / FS-STATE (3 pd).
  A3: Phase 1 item 2 and Phase 2 defined CHK-FS-AFTER (1.5 pd). NEW-CHECK rows: Phase 2
  CHK-NO-FALSE-TRIP + MISSION (2.5 pd) and CHK-DIAG-MASK-INTERVAL (0.5 pd). List B: Phase 3; until
  then planned rows stay out of the oracle sets (SR-07). List C1-C6: no code; target-required tests
  go into matrix I. C7: Phase 2 reference scheduler and check (1.5 pd).
- Open points: the D-07 roadmap items do not cover B7, the B1 retry limit and B5 (they need the
  caller-owned state block) or the degraded flag B8 needs; reconcile at v3 design. D-20 lets the
  user enter tier-2 thresholds, while the A1 evidence and SR-10 assume the approved D-03 values;
  how runs with user-entered tier-2 values enter the goal roll-up is not settled. B5 stays "not yet
  verifiable" (window, drift rate and FDTI TBD).

### D-10 Clause-number corrections in the evidence map

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 Correct now or wait | (a) correct now from the two secondary sources, marked "secondary source, to verify" | design recommendation |
| 8-2 Target date for the check against the original | before the final report | design recommendation |
| 8-3 How to get the original | university library loan | design recommendation |
| 8-4 Number-independent fixes (only for (b)) | not applicable; all fixes, incl. the "independence" rewording and cl. 11 "not applicable in SIL", go into the same change | design recommendation |
| 8-5 New-item lists of design 9.4, 8.1 (matrix E) and the YAML | merged into one list, used in all three places | default: no recommendation existed; default chosen by the assistant under the team lead's instruction of 2026-11-08; the team lead may change it |

- Deviations: none.
- Follow-up (9.6 Phase 1 item 5, in `docs/standards_evidence_map.yaml`, after the parallel P0
  review of that file): (1) line 25 "cl. 9.4.5 (structural coverage)" → 9.4.4 (Table 9); (2) line 70
  "cl. 9.4.3 (test environment)" → 9.4.5; (3) line 35 "independence of the verification" → "test
  cases derived from requirements (ISO 26262-6:2018 Table 8; ISO 26262-8:2018 9.4.2)"; (4) item of
  line 30: cl. 11 evidence "not applicable in SIL"; cl. 10 gets one of the four status words (a
  team choice, see the open point on splitting the item), with the note "one unit with one entry
  function";
  (5) the merged new items with the four status words; (6) after the library check, cite the note
  on software-in-the-loop if it exists; each changed number carries the mark. Before the final
  report: borrow ISO 26262-6:2018, verify every secondary-source Part 6 number (incl. D-14 and
  7.7) and remove the mark per verified number (A-21). Never restate recommendation levels.
- Open points: the existing map item "ISO 26262-8:2018 cl. 6" has status generated, the merged
  list says partial (approvals not yet hash-checked); choose one. The map's status vocabulary has
  no value for "not applicable in SIL". How to split the combined cl. 10 / cl. 11 item and which
  of the four status words cl. 10 gets, how far the mark reaches, and whether the two regulation
  items belong in `iso26262_items` are not decided. The cl. 6 choice is closed: partial
  (team lead, 2026-11-10; "Team lead decisions of 2026-11-10").

### D-11 Post-fail-safe behaviour and latches

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 Rule after a fail-safe now (v2) | (a) per-channel recovery: REQ-FS-AFTER-02 as written; every channel stays tripped and clears only after its own recovery condition held for its recovery ticks on consecutive valid samples; a further invalid tick restarts the fail-safe | design recommendation |
| 8-2 Rule from v3 | latched until reset, implemented with v3 (reset input, latch state, latch restore at start-up; planned rows REQ-COVS-LATCH-01, REQ-DDL-LATCH-01, check CHK-LATCH-HELD) | design recommendation |
| 8-3 v2 quasi-latch | evaluated after the demo, not used for it; REQ-COVS-TRIP-01 keeps its recovery at 4.10 V for 20 ticks | design recommendation |
| 8-4 Repeated current trips (DEV-08) | choose between a retry limit and a latch after repeated trips when v3 is designed; no count or criterion now; DEV-08 stays visible (design 5.8 direction; the section 10 recommendation cell is silent) | design recommendation |

- Deviations: none.
- Follow-up: Phase 1 item 2 (REQ-FS-AFTER-02 in the safety set; cut list item 5 applies); Phase 2
  defined CHK-FS-AFTER bound by kind and the post-fail-safe phase in the reference model; Phase 1
  items 3-4 (matrix G with DEV-01, DEV-02, DEV-08; recovery-scope verdicts next to their
  deviation); after the demo, evaluate the quasi-latch (it would change the REQ-COVS-TRIP-01
  recovery threshold, the derived configuration and its SR-11 hash); Phase 3 latch and reset.
- Open points: which channels latch after a fail-safe in v3; no value for the retry count or the
  "repeated" criterion; SWSR-SENS-04 may show "missing" at the demo until the Phase 2 check
  exists; D-20 bounds trip thresholds only, not recovery thresholds such as a quasi-latch value.

### D-12 Approval roles and version binding

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 What an approval is bound to | (b) version + content sha256: each entry is {by, role, date, scope, reqset_version or concept_version, content_sha256}; an edited item falls back to "assumed (approval stale)" once the loader checks hashes | design recommendation |
| 8-2 Who approves in which role | (b) the team lead holds both roles, "safety-concept owner (team role)" and "requirements owner (team role)"; entries carry the team lead in `by` and the matching role in `role`; revisit when a requirements owner is named, who then adds new approval entries | default (also the sheet writer's safe choice and the Process note of 2026-11-06); deviation from the recommendation as the sheet reads it (two different people); the team lead may change it |
| 8-3 Role names | (a) the design's names, unchanged | design recommendation |
| 8-4 Display before the loader checks hashes | (a) approval entries with their hash are recorded at decision time and shown as approved; the loader's hash check (version-bound approvals, stale status) comes with the loader in Phase 2 | default: no recommendation existed; default chosen by the assistant under the team lead's instruction of 2026-11-08; the team lead may change it |
| (not a sheet item) Hash scope and storage of the entries | per item: one entry per approved item with its own content_sha256 (canonical JSON of the item without its own status and approvals fields); Document 1 keeps the entries in a top-level `approvals` list, Document 2 in `reqset.approvals` | chosen by the assistant when the approvals were recorded (the sheet and the design leave open whether the hash covers the whole file or only the approved content); the team lead may change it |

How the approvals of 2026-11-08 are recorded (`requirements_draft.yaml`): Document 1 has a
top-level `approvals` list and Document 2 has `reqset.approvals` (where the repository loader looks
for a dated entry covering each approved row). One entry per approved item: `scope` (the item id,
or the path of a block without an id), `role`, `by: team lead`, `date`, `decision` (the decision
ids that fixed the item), `concept_version` or `reqset_version` (0.3.0) and `content_sha256` (the
sha256 of the item's canonical JSON without its status and approvals fields; the rule is in the
YAML header). Claude transcribed these entries on 2026-11-09 from the answers recorded here,
including the mapping of items to decisions. The storage form and the per-item hash were chosen by
the assistant when recording the approvals (row "Hash scope and storage" above); the team lead may
change them.

- Deviations: 8-2 (see the table). The design names the two roles but not who holds them and does
  not cover one person in both; the report shows that one person holds both.
- Follow-up: Phase 1 item 1 (schema 1.1 approval keys `reqset_version`, `content_sha256`,
  `decision`; concept schema with the same entry form), item 2 (after the team lead's review of
  the transcribed entries; entries rewritten with hashes of the split files' items if the content
  changes), item 4 (approved badges; one person holds both roles); Phase 2 "Version-bound
  approvals" (hash check, stale status, SR-08).
- Open points (as recorded on 2026-11-09; see "Update 2026-11-10" at the end of this item): until
  the Phase 2 check, nothing detects an edit made after approval, so edited content keeps the
  approved badge (the consequence of 8-4 (a)). Design 8.5 says approval entries
  are written by a human; the entries dated 2026-11-08 were transcribed by Claude on 2026-11-09
  from the team lead's answers, including which decision covers which item, so they count as the
  team lead's entries only once the team lead has reviewed them and the review is recorded here.
  Today's loader accepts any dated entry that covers an id, so this review is a precondition of
  design 9.6 Phase 1 item 2 (copying the files to `requirements/`). The hash scope and storage
  form (row above) are open for the team lead. The Korean UI names of the two roles are not
  defined. D-20: thresholds a user enters before a run are not team-approved values, while 8.3
  asks for a DRAFT or approved badge on every threshold; the badge for user values is not decided.
  Update 2026-11-10: the team lead confirmed the entries on 2026-11-09 ("Team lead confirmation of
  2026-11-09"), and the Phase 1 implementation checks each entry's content_sha256 and version in
  the loader and in SR-08, so an item edited after its approval falls back to assumed (approval
  stale).

### D-13 Numeric DRAFT parameters

The sheet was not edited; message 2 applies. Where the sheet offers "follow D-03" or "follow D-04",
the team lead's answers there apply.

| Item | Chosen | Source |
|---|---|---|
| 8-1 Sensor accuracy (AoU-01..03b) | group voltage ±10 mV total, latency ≤ 100 ms; current max(1 % of reading, 0.1 A), ≤ 100 ms, +charge / −discharge; temperature ±2 K; OT/OTS input = hottest cell, UT/UTC input = coldest cell | design recommendation |
| 8-2 Rise and fall allowances (A-24, A-25) | over-charge 10 mV within 1 s; over-discharge fall 50 mV within 1 s near empty; over-temperature 1 K; cold charging 0 K; current: none (I²t in v3 instead) | design recommendation |
| 8-3 Detection thresholds | follow D-03: COVS 4.23 V, CUVS 2.44 V (draft 2.10 V), OTS 57 °C, UTC 2 °C (v3) | team lead (value, in D-03) |
| 8-4 Latch threshold (v3) | 2.01 V (2.00 V + 0.010 V); unchanged because the hazard limit stays 2.00 V | design recommendation |
| 8-5 Second-level hardware comparator | 4.24 V, error ≤ 5 mV, "short delay" (no number) | design recommendation |
| 8-6 Current factors | detection 1.2 ×, hazard proxy 1.25 × (per-region values under D-03) | team lead (value, in D-03) |
| 8-7 Minimum margin | follow D-04: ≥ 150 ms | team lead (bulk box, in D-04) |
| 8-8 Hold K (v3) | K = 1 tick, the approved exception of D-04 | team lead (bulk box, in D-04) |
| 8-9 Brake blending | regen loss compensated within 200 ms (AoU-13) | design recommendation |
| 8-10 Declared maximum charge current | 9.70 A (0.5C × 4, AoU-12): 9.70 × 1.1 × 1.01 = 10.78 A < OCC 12.22 A | design recommendation |
| 8-11 Plausibility windows (v3) | group voltage [1.0, 5.0] V, temperature [−40, 125] °C, as calibration data; edges ± 1 ulp as boundary values | design recommendation |
| 8-12 Mission envelope and error split | 25–40 °C, SOC 0.2–0.95, max group voltage ≤ 4.17 V, min ≥ 2.53 V, current −25.9 to +12.0 A; transients load_sag ≤ 3 s, regen_spike ≤ 2 s, temperature step +5 K (no pulses, D-19); bounded uniform error, offset per run + noise per tick: 0.005 + 0.005 V, max(0.5 %, 0.05 A) + max(0.5 %, 0.05 A), 1.0 + 1.0 K; seeds 0-9 | design recommendation |
| 8-13 REG parameters (design 6.4) | the 6.4 values (REG-OVC-A/B, REG-ODC, REG-OTP, REG-OCC, REG-ESC, REG-LT, REG-CTRLFAIL, REG-TE, REG-TP); REG-ODC safety-profile expectation becomes "CUVS trips 3 ticks after min ≤ 2.44 V" | design recommendation |

- Deviations: CUVS 2.44 V instead of the draft 2.10 V (from D-03). All other values equal the
  drafts.
- Follow-up: Phase 1 item 2 (Document 2 with the approved values), items 3 and 9 (SR-05, SR-10,
  SR-11, SR-12 baselines; recompute the configuration hash; the static rules of item 3 repeat the
  static part of the 5.7 self-check with CUVS 2.44 V), item 7 (repeat the 174-scenario run with
  CUVS 2.44 V; the 2026-11-06 result PASS 166 / INCONCLUSIVE 8 used 2.10 V; item 7 is "should" and
  on the cut list), items 11-12 (REG generators); Phase 2 MISSION and CHK-NO-FALSE-TRIP, T4 and T5.
- Open points: the comparator delay has no number (A-05). The design numbers only P0 (9.70 A); the
  mapping of P1–P10 to the 6.4 rows is in the internal research note. YAML assumption A-CUVS-2 says
  the 50 mV fall holds "at the maximum continuous discharge current", design A-24 says "at 3C"; the
  intended condition is not stated. All D-13 values stay unverified assumptions with the
  confirmation methods of design Appendix B.
- Editorial correction made when the approval was recorded: the SG-OVCH `margin.rise_basis` in the
  YAML named the preventive charge-power limit "FSR-REGEN-02"; the design defines it as
  FSR-REGEN-01 (FSR-REGEN-02 is brake blending). The YAML now cites FSR-REGEN-01 (flagged on the
  D-13 sheet).

### D-14 Unit-level profile items and tools for the ASIL D unit

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 Scope of the unit-level profile | (A) keep design 7.7a: U1–U7 at the unit ASIL D | design recommendation |
| 8-2 U1 coverage target | every statement, decision and MC/DC condition covered or justified in writing; reported as counts, never as a score | design recommendation |
| 8-3 U2 static analysis | one analyser that can check a MISRA C rule set, with triaged findings and a deviation record | design recommendation |
| 8-3 tool name and version | chosen after a tool trial and recorded then (A-18) | sheet suggestion |
| 8-4 U4 method | a written data-flow analysis of the six-channel state machine first, a tool-based analysis later | design recommendation |
| 8-4 U4 timing | after the demo, in Phase 2 ("Unit-level items U2–U4", 3 pd); design 7.2, 7.7a and 7.7c said "before the demo" and are aligned in revision 3 | default: no recommendation existed; default chosen by the assistant under the team lead's instruction of 2026-11-08; the team lead may change it |
| 8-5 Coverage instrumentation for U1 | clang/LLVM source-based coverage of the Tier A suites in MC/DC mode, tried on the team PCs first and cross-checked with Simulink Coverage; installing clang needs the team lead's approval later | default: no recommendation existed; default chosen by the assistant under the team lead's instruction of 2026-11-08; the team lead may change it (the option is the design 7.3 proposal; the section 10 recommendation names no tool) |

- Deviations: none from the section 10 recommendation (the U4 timing wording of 7.2, 7.7a, 7.7c
  conflicted with the 9.6 plan; the default follows the plan).
- Follow-up: Phase 2 "Unit-level items U2–U4" (analyser trial, written data-flow analysis,
  inspection checklist and records), "Tier A coverage instrumentation (MC/DC) and Simulink
  Coverage cross-check" (ask before installing clang), FS-CFG / FS-STATE (U6), v2 mutation and
  kill matrices (U5), matrices H and I (U7); Phase 1 item 3: U-DUT is a child of every credited
  goal, so the unit and every D row show partial at the demo, as intended.
- Open points: where U1–U7 and the U-DUT status are kept as data is not stated; whether the chosen
  analyser gets a row in the 7.6 tool-confidence table; the outcome of the tool trials (A-17,
  A-18); table and entry numbers are secondary-source numbers to verify (D-10); a v3 DUT build
  means the profile is applied again.

### D-15 When to fix the datasheet page citations in REQSET-M50T-3S4P-V0

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 When | (B) after the demo (Phase 2), together with a full Tier A/B rerun; V0 stays byte-identical until then; the safety set already cites the corrected pages (currents p.7, operating temperatures p.9) | design recommendation |

Scope found by the sheet: 7 rows, 9 citations (REQ-OCC-TRIP-01/02 page 4 → 7; REQ-OCD-TRIP-01/02/03
page 5 → 7; REQ-OT-TRIP-01 and REQ-UT-TRIP-01 page 5 → 9). Found in the review of 2026-11-09:
REQ-CUV-TRIP-01 cites page 5 for "Minimum discharge voltage" in its condition and its recovery
(2 citations), but that item (2.7, 2.50 V) is on page 4; page 5 holds 2.8 (under-voltage
protection, 2.00 V) and 2.9 (standard discharge, cut-off 2.50 V). The sheet compared the voltage
rows only with items 2.6 and 2.8. Scope now: 8 rows, 11 citations; the D-15 timing (after the
demo) applies to all of them.

- Deviations: none.
- Follow-up: until the demo, do not edit `requirements/REQSET-M50T-3S4P-V0.yaml` (9.1). Phase 2
  "Datasheet page fixes ... + full rerun" (1 pd + run time): fix the 11 citations, rerun all Tier A/B
  evidence, refresh the hash references (run records, suites, `dut/dut_params_v2.json`), refill
  the V0 hash fields of the concept and re-approve per D-12.
- Open points: whether V0's version (0.1.0) is bumped with the fix; `bms_core/recommend.py`
  (committed, under parallel review) cites the same old pages (currents p.4/p.5, temperatures p.4,
  minimum discharge voltage p.5) and D-20 names it as the tier-1 recommendation source on the
  setup screen, but D-15 covers only V0; the sheet writer's suggestion of a one-line note in the
  demo material was not decided;
  whether existing snapshots change with the V0 fix; at the demo, V0 rows show p.4/p.5 while the
  safety set shows p.7/p.9 for the same datasheet values. The two REQ-CUV-TRIP-01 citations were
  added to the scope after the decision; the team lead may confirm that they follow the same
  timing.

### D-16 Arbitration between the battery goals and SG-PROP / SG-REGEN

Team lead's answer (verbatim, the only mark on the sheet, line 353):

> [V] 권고안 전체 채택 (8-1은 (a), 8-2는 비워 둠)

| Item | Chosen | Source |
|---|---|---|
| 8-1 Arbitration | (a) while driving, tier 1 gives a warning and a power limit without a cut (discharge side FSR-PROP-02; charge side a charge-power limit ramping to 0, announced to the VCU, FSR-REGEN-01); tier 2 cuts at once in every mode, brake blending compensates a regen cut within 200 ms (FSR-REGEN-02); no emergency operation after a detection threshold (`emergency_operation: null`); one invalid sample while driving holds the last valid value for K = 1 tick with a degraded flag (D-04 exception) | team lead (bulk box) |
| 8-2 EOTTI and new FTTI per goal (only for (b)) | left empty | team lead (bulk box) |

- Deviations: none. The design and the YAML were already written for (a); only the approval is
  recorded. A-15 (30 s EOTTI, 70 °C criterion) stays withdrawn.
- Follow-up: Phase 1 item 2 (no content change); Phase 3: operating-mode input, warning and
  power-limit outputs, degraded flag and hold in v3, planned rows REQ-DERATE-DRIVE-01 and
  REQ-REGEN-LIMIT-01. At the demo SG-PROP and SG-REGEN show at best partial; FSR-PROP-02 and
  FSR-REGEN-01 are v3 rows (missing); matrix G shows DEV-03, DEV-04, DEV-12.
- Open points: the v3 values are TBD (discharge-power limit, regen ramp ticks, warning bit). With
  CUVS 2.44 V the under-voltage warning band between tier 1 and tier 2 is 60 mV (A-28). D-20 does
  not require a tier-1 value to lie inside its tier-2 value (for example COV = COVS = 4.23 V is
  inside the envelope but leaves no warning band); whether that is abnormal is not decided.

### D-17 Korean status words and forbidden-word lists

Team lead's answer (verbatim, the only mark on the sheet, line 208):

> [V] 권고안 전체 채택 (8-1은 A, 8-2는 A. 8-3과 8-4는 설계서 권고가 없으므로 따로 표시)

| Item | Chosen | Source |
|---|---|---|
| 8-1 Korean status words | A: the four words of design section 0, unchanged | team lead (bulk box) |
| 8-2 Forbidden-word lists and exceptions | A: adopted as written | team lead (bulk box) |
| 8-3 Reference list (the YAML and design 9.5 differ) | the YAML list (`safety_concept.status_words`): 13 English words forbidden anywhere, 5 forbidden near a reference, 7 Korean words, exceptions for the disclaimer, marked regulation quotes and regulation, clause and procedure names; design 9.5 test 8 is aligned to it in revision 3 | sheet suggestion |
| 8-4 Verdict words on Korean screens | keep PASS / FAIL / INCONCLUSIVE in English on every screen, without a Korean translation (the obvious Korean word for PASS is on the forbidden list) | default: no recommendation existed; default chosen by the assistant under the team lead's instruction of 2026-11-08; the team lead may change it |

- Deviations: none.
- Follow-up: Phase 1 item 3 (SR-15), item 4 (report section 7a with neutral status badges, the
  disclaimer in both languages and marked quote elements), item 6 (tests 8 and 10), item 10 (UI
  page); slides and the demo script use the four words (no automatic test covers slides).
- Open points: Korean names of the SIL roles (proxy, partial_proxy, ...) are not defined; the D-20
  UI term for an abnormal setting is fixed by D-20 but not covered by test 10 (status words only).

### D-18 Handling of the research notes that restate ISO tables

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 Handling | A+B: keep internal and redact before sharing | design recommendation |
| 8-2 Redaction range | §4.3–4.5 and §5.4 of `research_iso26262.md` | design recommendation |
| 8-3 When | just before anyone is given the folder | design recommendation |
| 8-4 Other files of the working folder | exclude both the revision-1 design backup (`_rev2_work\backup_rev1\design_ev_bms_safety.md`) and the downloaded third-party documents (`_s1_work\`) from any sharing | sheet suggestion |
| 8-5 Owner and location | the redaction is done by Claude at the team lead's request just before any sharing; the notes are kept at `C:\Work\BMS_SILS\safety_research_internal\` (outside the repository and outside OneDrive) | default: no recommendation existed; default chosen by the assistant under the team lead's instruction of 2026-11-08; the team lead may change it |

- Done on 2026-11-08: the working folder (95 files) was copied from the Windows temp folder to
  `C:\Work\BMS_SILS\safety_research_internal\`, with a Korean README (`00_README_내부보관.txt`) that
  records this handling rule.
- Deviations: none.
- Open points: the sheet writer suggested widening the redaction to every section where the note
  restates table content (§0, §2.2, §4.3–4.6, §5.1, §5.4, §10.3); the design recommendation applies,
  and the team lead may widen it. Folders not named in 8-4 (`_critic_dl`, `_s3_feasibility`, the
  revision-1 YAML backup) are cited by the design as evidence; whether they may be shared is not
  decided. The original copy in the Windows temp folder still exists. Found on 2026-11-09 (nothing
  was changed): `C:\Work\BMS_SILS`, the parent folder of the repository and of
  `safety_research_internal\`, is itself an empty git repository (branch master, no commits, no
  remote) in which `safety_research_internal\` is untracked and not ignored, so a `git add -A`
  there would stage `research_iso26262.md`. The team lead may exclude the folder in
  `C:\Work\BMS_SILS\.git\info\exclude` or remove the unused parent repository.

### D-19 Legitimate pulse currents and the current-limit form

The sheet was not edited; message 2 applies.

| Item | Chosen | Source |
|---|---|---|
| 8-1 Pulse rating and the handling meanwhile | (c) keep pulses above the continuous rating out of the MISSION envelope until a pulse rating is known; DEV-09 stays visible as a concept problem | design recommendation |
| 8-2 Current-limit form | keep the fixed limit (1.2 × continuous rating, 0.3 s qualification) now; consider an I²t limit in v3 | design recommendation |
| 8-3 Pulse values | left blank until a pulse rating is known | design recommendation |
| 8-4 LG inquiry (only if 8-1 a) | not applicable | design recommendation |

- Deviations: none.
- Follow-up: Phase 2 CHK-NO-FALSE-TRIP and the MISSION family with both calibrations; when a
  pulse rating is known, add the pulse transient and align the envelope and SR-12; an I²t limit
  would need new rows, checks and static rules in Phase 3.
- Open points: no source for the pulse rating is planned (the LG inquiry was not chosen); I²t is
  not among the eight D-07 roadmap items; under D-20 a user may set OCD or OCDS anywhere inside
  the envelope, so legitimate pulses may still trip a user setting.

### D-20 Threshold precedence and abnormal settings (new)

Decided by the team lead on 2026-11-08. Sources: message 1, clarification Q3, and the D-03 notes
8-1 and 8-6 (2) (quoted under D-03 and in Sources). The recorded English text below was written by
Claude from these sources (the team lead's own words are Korean); the team lead confirmed this
wording on 2026-11-09 (open point 11; "Team lead confirmation of 2026-11-09").

Clarification Q3 (the answer is final): the meaning of "비정상" in message 1. Answer chosen by the
team lead: "표시 + 실행 + FAIL". The setup screen and the report show "비정상 설정" (abnormal
setting); the simulation still runs with the user's values; every setting outside the range gets
its own check row with verdict FAIL (reason: outside the cell-specification safety envelope); a
true signal beyond a hazard limit is FAIL as well.

Recorded text:

1. Precedence. For every protection threshold, tier 1 (COV, CUV, OCC, OCD, OT, UT: the operating
   thresholds of the requirement set) and tier 2 (COVS, CUVS, OCCS, OCDS, OTS; UTC with DUT
   interface v3: the detection thresholds of D-03), the value the user enters before a simulation
   is used. A blank field takes the recommended value: tier 1 from the platform's recommendation
   rules (M50T specification and the stated margins, bms_core/recommend.py), tier 2 from the
   approved D-03 values. When the user enters only tier-1 values, the recommended tier-2
   protection is applied as well (the tier-2 rows take part in the run).
2. Display. Before the run the setup screen shows both tiers in one simple table per channel:
   tier-1 value, tier-2 value, the source of each value (user or recommended), the hazard limit
   and the envelope bound.
3. Safety envelope. The envelope bound of a channel is the tier-2 detection threshold that D-03
   derives from the cell specification: over-voltage <= 4.23 V (COV, COVS); under-voltage
   >= 2.44 V (CUV, CUVS); over-temperature <= 57 degC (OT, OTS); charge current <= 1.2 x Np x the
   cell's continuous charge current of the active temperature region (OCC, OCCS); discharge
   current magnitude <= 1.2 x Np x the cell's continuous discharge current of the active
   temperature region (OCD, OCDS); charging temperature >= 2 degC (UTC, interface v3). Where the
   active interface has no tier-2 value for a channel (UT in interface v2: one channel for both
   directions), the bound is the cell-specification limit itself (-20 degC, the M50T discharge
   lower limit). A value exactly on the bound is inside.
4. Abnormal setting. A threshold on the unsafe side of its envelope bound is an abnormal setting
   (Korean UI term: 비정상 설정). The setup screen and the report mark it; the simulation still runs
   with the user's value; each abnormal setting gets its own check row with verdict FAIL and the
   reason "setting outside the cell-specification safety envelope".
5. Hazard limits. A true signal beyond a D-03 hazard limit (4.25 V; 2.00 V; 60 degC; 0 degC while
   charging; 1.25 x continuous current) is FAIL whatever the user's thresholds; where the plant
   cannot show the signal (outside the plant validity map, no thermal model) the check is
   INCONCLUSIVE as designed (sections 4.6 and 7).
6. The platform never changes a value the user entered and never decides a value: the bounds come
   from approved D-03 values and the cell specification.

(Source: the team lead's message 1, the clarification Q3, and the D-03 notes 8-1 and 8-6(2).)

Notes for the implementation (design 4.4.1):

- The bound values are the approved D-03 values as recorded: 3S4P charge 6.98 A for
  [−100, 25) °C and 16.30 A for [25, 200] °C (not 1.2 × 4 × 3.395 = 16.296 A); discharge −11.64 /
  −69.84 / −34.92 A for [−100, 10) / [10, 25) / [25, 200] °C. This reads item 6 ("the bounds come
  from approved D-03 values"); the recorded current values are rounded half-up to 0.01 A, and the
  rounding rule is open (open point 10). So every recommended value lies inside its own bound.
  Compare in integer units (mV, 0.01 A, 0.1 K) so that a value exactly on a bound is inside.
- Item 3 calls every bound a threshold "that D-03 derives from the cell specification". For
  under-voltage this is not so: 2.44 V is the team lead's own D-03 value (Q1); the derivation from
  the cell specification gives 2.00 + 0.010 + 0.050 = 2.06 V, rounded up to 2.10 V. The bound is
  2.44 V, as item 3 states.
- Today's recommended tier-1 values at 25 °C and Np = 4 (`bms_core/recommend.py`): COV 4.20 V,
  CUV 2.50 V, OCC 12.22 A, OCD −26.19 A, OT 55 °C, UT −20 °C; all lie inside their bounds. They
  are assumed values that no decision approved (open point 8).
- The setup screen is page ③ "Requirements & thresholds" of `app/streamlit_app.py`. Today (HEAD
  and the working tree of 2026-11-09) its DUT-configuration editor starts from values derived from
  the selected requirement set (`derive_dut_config` of `bms_core/dut_config.py`, button "Reset to
  recommended"); it has no per-field blanks, and `bms_core/recommend.py`, which item 1 names as
  the tier-1 source, is imported only by its tests, not by the app (open point 8).
- The INCONCLUSIVE rule of item 5 is the plant-validity rule of design 1.4, 4.5 (T4) and 4.6.
- Plan: design 9.6 Phase 1 item 13. Its priority (must, not on the cut list) and estimate (2.5 pd)
  are not part of the decision: chosen by the assistant when the decisions were recorded; the team
  lead may change them or move parts to Phase 2 (open point 12).

- Deviations: none (no design recommendation existed; D-20 comes from the team lead's message 1,
  clarification Q3 and the D-03 notes).
- Open points:
  1. Interface v2 has one slot per channel (DEV-11), so tier 1 and tier 2 of a channel cannot be
     active in the same run; concurrent tiers need the v3 parallel channels, which the D-07
     roadmap does not name. How the setup realises "the recommended tier-2 protection is applied
     as well" (item 1) in v2 is not decided. Proposal by Claude (not decided): a separate run with
     the safety calibration profile (tier 2 in isolation).
  2. Today the setup page says that a value changed away from the requirement makes the oracle
     report the mismatch as FAIL, and SR-10 (threshold equality) and SR-11 (configuration hash)
     flag any value that differs from the approved ones. Whether a user value inside the envelope
     (for example CUV 2.45 V) is judged against the user's value or the requirement row, and how
     SR-10 and SR-11 treat it, is not decided.
  3. D-20 bounds trip thresholds only. Recovery thresholds and qualification delays a user may
     enter (for example a tier-2 qualification of 50 ticks) have no envelope; SR-03 and SR-04
     cover the approved rows only. The recovery of a typed tier-2 voltage or temperature trip
     moves with the trip (team lead, 2026-11-10; "Team lead decisions of 2026-11-10").
  4. Tier order (see D-16): a tier-1 value equal to its tier-2 value is inside the envelope but
     leaves no warning band.
  5. Badge for user values (see D-12); the 1.25 × current hazard limit has no outcome row today
     (Phase 2 T4).
  6. What the abnormal-setting FAIL rows judge. Proposal by Claude (not decided): they judge the
     setting, not the DUT, and change no other verdict. Item 4 and Q3 say only that each abnormal
     setting gets its own FAIL row.
  7. Which approved requirement each abnormal-setting FAIL row cites and which component emits
     it: the bounds sit in Document 1 (`threshold_setup`), which the oracle never reads, and no
     requirement id is named. Proposal by Claude (not decided): an oracle-side check reads the
     bounds from the Document 2 rows that hold the same values (REQ-COVS-TRIP-01,
     REQ-CUVS-TRIP-01, REQ-OTS-TRIP-01, REQ-OCCS-TRIP-01/-02, REQ-OCDS-TRIP-01/-02/-03,
     REQ-UT-TRIP-01; UTC with its planned v3 row), so each FAIL row traces to a REQ id while the
     oracle still never reads Document 1; the rows appear in their own report block so that they
     are not read as DUT failures.
  8. Source and status of the recommended tier-1 values. Item 1 names `bms_core/recommend.py`;
     page ③ today derives the values from the selected requirement set (with the safety set
     selected this would give tier-2 values). Which source fills blank tier-1 fields, and how the
     two stay consistent, is not decided. The margins of recommend.py (sharing factor 0.90,
     hysteresis, qualification and recovery times) are marked in the code as team assumptions
     with status assumed, and no decision approved them; at 25 °C and Np = 4 they reproduce the
     tier-1 values of REQSET-M50T-3S4P-V0, whose rows are assumed as well. A recommended tier-1
     value therefore needs its own badge (recommended, assumed), and the margins need a decision
     or the D-15 rework (recommend.py also cites the old datasheet pages).
  9. Outside the specification's temperature regions (charge below 0 °C or above 45 °C,
     discharge below −20 °C or above 55 °C) recommend.py gives no current value: it raises an
     error, and its docstring asks the caller to report INCONCLUSIVE. The bounds and the safety
     set cover [−100, 200] °C. Whether a blank tier-1 current field there blocks the run, gives
     INCONCLUSIVE, or the tier-1 regions are extended as the tier-2 rows are, is not decided.
  10. Rounding of the current values. The recorded 3S4P values are 1.2 × or 1.25 × Np × I_cell
      rounded half-up to 0.01 A: OCCS 16.30 A (exact 16.296 A) and the hazard proxies 7.28,
      16.98, −12.13 and −36.38 A (exact 7.275, 16.975, −12.125 and −36.375 A) lie 4–5 mA on the
      lenient side. Read literally, item 3 (≤ 1.2 × Np × ...) would flag the recommended OCCS
      16.30 A as abnormal. No rule is decided for packs other than 3S4P, for the bound check or
      for the T4 current check. Options: round to 0.01 A towards the safe side; half-up as
      recorded; exact values; or bounds only for packs with recorded values until a rule exists.
  11. The English text of D-20 was written by Claude from message 1, Q3 and the D-03 notes; the
      team lead's confirmation of the wording should be recorded here. Closed: confirmed by the
      team lead on 2026-11-09 ("Team lead confirmation of 2026-11-09").
  12. Is item 13 a must before the demo (Claude's proposal: must, 2.5 pd, not on the cut list),
      and may parts of it move to Phase 2?

## Still DRAFT or open after 2026-11-08

These items stay DRAFT in the design and `assumed` in the YAML, or are open questions that no
decision settled. Everything else that D-01..D-20 fixed is approved.

1. Stuck and drift detection: FSR-SENS-03, TSR-SENS-03 and SWSR-SENS-05 stay `assumed` (window,
   drift rate and the latent-fault FDTI are TBD; "not yet verifiable"); the DRAFT FDTI of design
   4.3.5 needs the T5 time-to-limit runs (Phase 2). In the YAML this FDTI has its own
   `status: assumed` inside the approved goal SG-OVCH (`latent_sensing_faults.fdti`).
2. The 15 `planned_row` specifications of v3 rows stay `assumed` until interface v3 is designed
   (Phase 3, D-07); they contain TBD values (discharge-power limit and warning bit,
   REQ-DERATE-DRIVE-01; regen ramp ticks, REQ-REGEN-LIMIT-01; polarity rule, REQ-FS-STALE-01;
   stuck window, current and FDTI, REQ-FS-STUCK-01; fault-mask and warning bits of REQ-OTC-TRIP-01,
   REQ-UTC-TRIP-01 and REQ-WARN-TE-01). Values in them that approved items fix elsewhere (for
   example the 2.01 V latch, UTC 2 °C, the hold K = 1) are approved through those items; only the
   TBD fields are open.
3. The header of the safety concept (Document 1 `safety_concept`) stays `assumed`: the requirement
   set and configuration hashes are placeholders until Phase 1 items 2 and 9.
4. The safety validation criteria SVC-* stay placeholders (not applicable in SIL).
5. Design 7.4 (mutation operators and calibration mutants), 7.6 (tool-confidence table) and 7.7b
   (requirement-level profile per ASIL) were not covered by a decision and stay DRAFT.
6. Values with no source yet: the SG-LTCH FTTI relaxation (D-04), the comparator delay (D-13,
   A-05), the M50T pulse rating (D-19), the DEV-08 retry count or criterion and the v3 latch scope
   (D-11).
7. The open points listed per decision above, including the D-20 implementation questions.
8. The team lead's review of the approval entries that Claude transcribed on 2026-11-09 (D-12);
   it comes before design 9.6 Phase 1 item 2. Closed on 2026-11-09: reviewed and confirmed by the
   team lead ("Team lead confirmation of 2026-11-09").
9. The team lead's confirmation of the English wording of D-20 and of the priority and estimate
   of design 9.6 Phase 1 item 13 (D-20 open points 11 and 12). The wording was confirmed on
   2026-11-09; the priority of item 13 was not asked separately and follows the instruction "the
   rest as recommended" (Claude's proposal: must).

## Sources

Decision sheets (Korean, UTF-8 with BOM, CRLF), outside the repository in
`C:\Work\BMS_SILS\안전요구사항_결정\`. The sha256 values were taken on 2026-11-08 after the team lead
answered and checked again on 2026-11-09 (unchanged).

| File | Edited by the team lead | sha256 |
|---|---|---|
| `00_안내.txt` | – (how to answer) | 7803e111a5826327f991b299b4272f91056d56717350b358a0f61a45d04a87c0 |
| `D-02_ASIL과_위험분석.txt` | yes (bulk box) | ac830833be1a4b32c3dcb2672fbc1722a4270dcb10ee963d7b5260928faa4b01 |
| `D-03_위험한계와_검출임계값_2단보호.txt` | yes (item by item) | b7b96e692e77fb62cf48cac0811ca9ba101bfbaf99aa51073468176257a60572 |
| `D-04_FTTI와_시간예산.txt` | yes (bulk box) | f83e8e9f3e74c6c2a26d07ae324e14bad6fafdc5191fa89362162f1f6745d1fd |
| `D-05_법규요구의_ASIL.txt` | no | 630f17f3c86fd454651bb5bf5078ff52dd2a1e7f52b6e402cb7ad479ac816ead |
| `D-06_적용법규와_판.txt` | yes (bulk box) | 1a11a99e520878e50d370b8b16d927267918caba1860db553dcf3213b78a588b |
| `D-07_DUT인터페이스_v3와_v2정책.txt` | no | 7beb0706f91733fa209e89030eb138d00faaf646c581c11e30d1d3bc60621521 |
| `D-08_OT비트와_R100열사건신호.txt` | no | ea63ab7fb6c8c7af430b3540169978865cf05dd968b75be50c9be74d355ee133 |
| `D-09_DUT가_구현할_안전메커니즘.txt` | no | 4b26570accfd27c6da91e7a571f08377b8f7401cd4bf0584adeae80d2cc89139 |
| `D-10_증거맵_조항번호_정정.txt` | no | 264ff1475a46e2aa60038fc686698e1ecea161037c7bf1deb82d1b751896db7b |
| `D-11_페일세이프_이후동작과_래치.txt` | no | 3d7ede36ecac10a9f5772ae4f233270d1547e7466cbc2c57112a07adf5ea42f8 |
| `D-12_승인역할과_버전고정.txt` | no | 7f1cbe21a3a2203c84699f9baf929dea62b341814deef25f91d400591cf90015 |
| `D-13_수치_초안_파라미터.txt` | no | ac8f587b1a05ae0b537429e162c6027c7db238c3aade58b7a756a8cb4f23cb5a |
| `D-14_유닛수준_검증프로파일.txt` | no | 089c328c33f4338e21605bf0a744259d490cb4b5416692147133091c65f0a101 |
| `D-15_데이터시트_쪽번호_정정시점.txt` | no | 8bd7244b08ce1e2f14586766fd973a378b091b9b4b5163aee2281cfbf2a60aaf |
| `D-16_주행중_차단_조정방식.txt` | yes (bulk box) | d1fb831c1e2011e05e0a3200f2ee584b87e1d3c19605792aa94e5425720907c0 |
| `D-17_한글_상태어와_금지어.txt` | yes (bulk box) | c82dcd83eb80edccdc53f84a093b439ca59101062e331992b7f082f7a3e71e7e |
| `D-18_ISO표_재서술_연구노트_처리.txt` | no | d709e1bf8246657bd23ede7f615b33f035fc4f04176345977540b7770e9c1530 |
| `D-19_펄스전류와_전류한계_형식.txt` | no | 2869a2c496063e49cc0283d6bf3f85077073bc81d729fd61844dd00e1a5d7f34 |

The team lead's messages of 2026-11-08 (verbatim):

> Message 1: 일단 문서를 잘 읽었고, 왠만하면 권고 사항에 대한 것을 선택했어. 다만 알아둘 것은
> Protection의 임계값은 사용자가 설정한 것이 우선이고, 없다면 우리가 권장하는 값을 적용해서 진행.
> 사용자가 설정한 임계값을 반영한 상태이나 일부 파라미터 값이 cell-specificaion에서 권장하는 값을
> 2단 보호 까지 적용해서 범위를 벗어나면 이때는 비정상적인 상황으로 간주.

> Message 2: 이를 제외한 나머지 부분들도 권장으로 모두 진행.

The clarification dialog of 2026-11-08 (Q1, Q2 under D-03; Q3 under D-20) settled the
inconsistencies in the D-03 answers; its answers are final.

## Process

- The team lead decides alone. Under D-12 the team lead holds both team roles, "safety-concept
  owner (team role)" and "requirements owner (team role)", until a requirements owner is named;
  that person then adds new approval entries.
- Each decision has a Korean decision sheet (one text file per decision, outside the repository).
  The answers, messages and clarifications are recorded here with the sheet hashes.
- Sub-items the team lead did not answer explicitly follow the instruction "the rest as
  recommended": the design recommendation; where none exists, the sheet writer's safe choice; where
  neither exists, a default chosen by the assistant and marked "default". The team lead may change
  any default; the change is recorded here with role, date and reason.
- After a decision, the values it fixes change status to `approved` in `requirements_draft.yaml`.
  Each approval entry is bound to the content it approves (D-12): it names the scope, role, person,
  date, decisions, version and the content_sha256 of the item; the canonicalisation rule is in the
  YAML header. Since the Phase 1 implementation (2026-11-10) the loader and SR-08 check
  content_sha256 and the version; an item edited after its approval counts as assumed (approval
  stale).
- To change an approved value: edit the item, record a new decision here, and replace the approval
  entry (the old hash no longer matches the content).
- The approval entries of 2026-11-08 were transcribed by Claude on 2026-11-09. Design 8.5 asks for
  entries written by a human, so the team lead's review of them is recorded here, with its date,
  when it happens (D-12 open points).

## Record corrections of 2026-11-09

Three reviews (fidelity, numbers, rules) checked this record, the design and the YAML against the
sheets, the messages and the repository on 2026-11-09. The corrections changed no decided value:

- Marked as Claude's choices or proposals, open for the team lead: the priority and estimate of
  design 9.6 Phase 1 item 13; the approval storage form and hash scope (D-12); two readings of
  D-20 (the v2 separate run; what the abnormal-setting rows judge). Provenance of the D-20 English
  text added.
- Source tags made precise: D-03 8-5 (2) and 8-7 (Q1, Q2), D-09 8-20, D-14 8-5, and the D-12 and
  D-13 reasons.
- Facts corrected: page ③ and `bms_core/recommend.py` as they are today (D-20); the D-15 scope
  (REQ-CUV-TRIP-01; 8 rows, 11 citations); the float example (only 4.23 V fails); the D-10 wording
  for cl. 10; the 5.7 self-check repeat split between Phase 1 items 3 and 7.
- `requirements_draft.yaml`: the latent-fault FDTI of SG-OVCH got its own `status: assumed`;
  SWSR-DIAG-01 lists its realising rows by id; the two D-20 readings left the approved
  `threshold_setup` block; the content_sha256 of these three items was recomputed; the header, the
  Document 2 header and the change log say that Claude transcribed the approval entries.
- New open points under D-12, D-15, D-18 and D-20, and items 8 and 9 of "Still DRAFT or open".

## Team lead confirmation of 2026-11-09

On 2026-11-09 the team lead was asked to confirm two open items of this record (together with a
laptop firewall setting that is not part of the safety record) and answered: "모두 확인 및 확정."
("all checked and confirmed").

- D-12, "Still DRAFT or open" item 8: the 189 approval entries that Claude transcribed into
  `requirements_draft.yaml` (172 in Document 1, 17 in Document 2) are reviewed and confirmed. They
  are the team lead's entries from this date. The entries in the YAML keep the decision date
  2026-11-08; the review date is this one. When the documents are copied to `requirements/`
  (design 9.6 Phase 1 item 2), each machine-file entry records 2026-11-09 as its date and keeps
  its `decision` ids, with content_sha256 computed on the machine-file item.
- D-20 open point 11: the English text of D-20 is confirmed.
- No decided value changed. The other open points stay as listed.

## Team lead decisions of 2026-11-10

The independent review of the Phase 1 implementation (design 9.6) raised two questions for the
team lead, and Claude also asked about the D-10 open point on ISO 26262-8:2018 cl. 6. Claude gave a
recommendation for each; the team lead answered: "일단 추천 부분으로 모두 작업 진행." ("for now, go
ahead with the recommended option everywhere").

- D-20, recovery of a typed tier-2 trip (review finding F8b; D-20 open point 3): the
  implementation kept the recovery rows of REQSET-M50T-3S4P-SAFETY-V0 fixed, so a typed COVS at
  or below 4.10 V, a CUVS at or above 2.70 V or an OTS at or below 50 °C, each inside the
  envelope, made its row unusable and stopped the whole tier-2 run. Decided: a typed COVS, CUVS
  or OTS trip moves its recovery threshold with it and keeps the distance of the recommended row
  (COVS 0.13 V below the trip, CUVS 0.26 V above, OTS 7 °C below), as tier 1 does for COV, CUV,
  OT and UT. Typing the recommended value gives the same trip and recovery values, the same DUT
  configuration and the same generated scenarios as a blank field; the typed value is still
  recorded as a user entry (D-20 item 2), and a typed value always builds a set of its own
  (assumed, with unbound evidence), while blank fields at 25 °C and Np 4 use the committed safety
  set itself. The current channels keep their fixed recovery in both tiers (OCC and OCCS 1.00 A,
  OCD and OCDS −1.00 A).
  The approved `threshold_setup` block and the safety set do not change: this is a rule of
  `bms_core/settings.py` for the sets it builds, which stay assumed.
- Evidence scopes, trip-side checks inside REC scenarios (review finding F4): `evidence_scopes.trip`
  of the concept leaves out the REC family, so a trip-side FAIL inside a recovery scenario
  (CHK-TRIP-LATENCY, CHK-FALSE-TRIP, CHK-REACTION-BUDGET or the reference-model trace before the
  first expected recovery tick) never enters a goal's verdicts. Decided: these trip-side checks
  will count in the trip scope; only the recovery-side checks stay out. The change touches
  `evidence_scopes`, which is not an approval scope of revision 3 (it has no status, none of the
  189 confirmed entries covers it, and the D-12 header of `requirements_draft.yaml` does not list
  it), so no approval goes stale; it is made in the next implementation run (report, CLI and UI)
  and recorded in the concept's change log, and the concept version stays 0.3.0 so that the 172
  concept entries stay valid. Until then the
  roll-up counts such FAILs as `fail_outside_scope` on every row from the leaf to the goal, so
  they are shown, never hidden.
- D-10 open point, ISO 26262-8:2018 cl. 6 in `docs/standards_evidence_map.yaml`: the item is
  partial (Korean 증거 일부; the map gave `generated` at 90ef9a5 and this implementation run set it
  to partial), because one person holds both approval roles (D-12 deviation), the
  rows of REQSET-M50T-3S4P-V0 have no approval entry, and the concept header, FSR-SENS-03,
  TSR-SENS-03, SWSR-SENS-05 and the 15 planned rows stay assumed. Closed.
- Record corrections (the final check of the implementation run and the check before its commit
  found stale statements): in `requirements_draft.yaml` the comment above `threshold_setup` and the
  D-12 header comments of Documents 1 and 2; in this record the reason column of D-20, the D-12
  open points, the Process section and the Korean summary; `docs/safety/README.md`; and the design
  (header, 1.1, 4.4.1, 8.5, 9, 9.6 and the D-20 row of 10, with Appendix C row R3-16). They said
  that the review of the approval entries or the confirmation of the D-20 wording was open, that
  nothing was implemented, or that the loader checked no hash; they now point to the confirmation
  of 2026-11-09 and to the Phase 1 core implemented on 2026-11-10. The YAML changes are comments
  only, so revision 3 and its content hashes are unchanged, and the design sections that tests pin
  (6.5 and 7.7a) are untouched.
- No decided value changed.
