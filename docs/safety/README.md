# EV BMS functional-safety rules (revision 3, team decisions of 2026-11-08)

## 요약 (한국어)

- 팀장 요청(2026-11-03)에 따라 만든 **전기차용 BMS 안전 규정 설계**입니다. ISO 26262:2018을 기반으로 하고, UN R100(03 계열), 한국 자동차안전기준(KMVSS) 구동축전지 조항, 중국 GB 38031, ISO 6469-1과 대응시켰습니다.
- 들어 있는 것: 보호 기능의 아이템 정의, 위험 분석(HARA), 안전 목표와 ASIL, FTTI와 시간 예산, 안전 요구사항 계층(FSR → TSR → SWSR → 오라클이 판정하는 REQ 행), 법규 조항 대응표, ASIL별 검증 전략, 증거 매트릭스 설계, 구현 계획.
- **2026-11-08 팀장이 D-02 ~ D-19를 결정했고 D-20을 새로 더했습니다** (기록: `decisions.md`). D-01(프로젝트 방향 문서 개정)은 2026-11-06에 승인됐습니다. 결정된 값은 이제 팀이 승인한 값이며, 데이터 파일에는 항목마다 승인 기록과 내용 해시가 붙어 있습니다. 승인은 팀의 결정 기록일 뿐 값이 옳다는 확인이 아닙니다.
- 바뀐 것: 2단 저전압 검출 임계값 CUVS가 2.10 V에서 **2.44 V**로 바뀌었습니다 (팀장 값, D-03). 1단 CUV 2.50 V와 위험 한계 2.00 V는 그대로입니다. 새 결정 **D-20**: 보호 임계값은 사용자가 시뮬레이션 전에 넣은 값을 쓰고 빈 칸은 권장값을 쓰며, 1단만 넣으면 권장 2단 보호도 적용합니다. 셀 사양의 안전 범위를 벗어난 설정은 '비정상 설정'으로 표시하고 FAIL 판정 행을 하나씩 만듭니다 (시뮬레이션은 그대로 실행).
- 아직 정해지지 않은 항목(잠복 고장 검출 시간, v3 계획 행의 TBD 값 등)은 초안(DRAFT)으로 남아 있고 `decisions.md`의 "Still DRAFT or open" 목록에 있습니다.
- 이 플랫폼은 인증·형식승인·적합 판정을 하지 않습니다. 표준과 법규에 대한 상태는 **증거 생성됨 / 증거 일부 / 증거 없음 / SIL 적용 불가**로만 표시합니다.
- 승인 기록은 Claude가 팀장의 답을 옮겨 적은 것이고, 팀장이 2026-11-09에 승인 기록과 D-20의 영어 문안을 확인하고 확정했습니다 (`decisions.md`, "Team lead confirmation of 2026-11-09").
- 설계서 9.6절 Phase 1의 핵심은 2026-11-10에 구현했고 보고서·CLI·UI는 다음 구현 단계이며, D-20 작업은 Phase 1의 13번입니다 (우선순위 '필수'와 작업량은 Claude의 제안이며 팀장이 정합니다). 이 폴더의 요구사항 YAML(개정 3)은 결정 기록입니다. 구현이 읽는 기계용 파일은 `requirements/`에 있습니다: 안전 개념 `requirements/safety/SC-M50T-3S4P-V0.yaml`은 bms_core의 안전 모듈(정적 규칙, 근거 집계, D-20 설정 표)이 읽고 오라클은 읽지 않으며, 2단 요구사항 세트 `requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml`은 2단 패스의 오라클 입력입니다. 앱의 안전 화면은 다음 구현 단계입니다.

## What is here

| file | content |
|---|---|
| `design_ev_bms_safety.md` | The design (revision 3, 2026-11-08): purpose, scope and disclaimer; item definition of the BMS protection function; HARA; safety goals with ASIL, hazard limits, detection thresholds, safe states and FTTI; the timing model; the two-tier protection concept and the threshold setup of decision D-20 (4.4.1); the requirement hierarchy; regulation mapping (UN R100 03 series, KMVSS, GB 38031, ISO 6469-1); verification strategy per ASIL; evidence matrix design; implementation plan against the 2026-11-25 demo; the team decisions with the decided option per row (section 10); sources (Appendix A); assumptions with their decision status (Appendix B); change log (Appendix C). |
| `decisions.md` | The decision log: D-01 approved on 2026-11-06; D-02..D-19 decided and D-20 added on 2026-11-08 by the team lead, who holds both team roles (D-12). Every sub-item with its source (the team lead's answer, the design recommendation, the sheet writer's safe choice, or a marked default), the team lead's words, the clarifications, deviations, follow-up work, open points, and the hashes of the Korean decision sheets. |
| `requirements_draft.yaml` | The same content as data, in two YAML documents: Document 1 is the safety concept (goals, FSR, TSR, SWSR, links, known deviations, regulation map, the D-20 threshold setup; never read by the oracle); Document 2 is the oracle requirement set of the safety profile. Decided items have `status: approved` and one approval entry each with a `content_sha256` of the item (the canonicalisation rule is in the file header); open items stay `assumed`. The platform loads the machine files transcribed from it (`requirements/safety/SC-M50T-3S4P-V0.yaml`, `requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml`); this draft stays the decision record. |

How it was made: three research passes (ISO 26262 applied to an EV BMS; EV battery
regulations; the repository's integration points), a design draft, two independent critiques
(a functional-safety assessor and a feasibility reviewer; 40 findings, 12 high), a revision
that resolved every high and medium finding (revision 2), and the team lead's decisions of
2026-11-08 (revision 3, design Appendix C).

## What the decisions of 2026-11-08 changed

- **CUVS 2.44 V.** The tier-2 under-voltage detection threshold is the team lead's value 2.44 V
  instead of the recommended 2.10 V (D-03, clarification Q1). The tier-1 threshold CUV stays
  2.50 V and the hazard limit 2.00 V; the margin rule SR-05 holds (0.44 V ≥ 0.06 V). Known
  consequence, accepted by the team lead: at low SOC a large discharge current can reach the
  tier-2 cut while driving more often than with 2.10 V (design 4.7, A-28).
- **D-20 threshold setup.** The user's thresholds are used, blank fields take the recommended
  values (tier 1 from `bms_core/recommend.py`, tier 2 from D-03), and the recommended tier-2
  protection applies when only tier-1 values are entered. The setup screen shows both tiers per
  channel with the source of each value, the hazard limit and the envelope bound. A setting on
  the unsafe side of the cell-specification safety envelope is an abnormal setting: it is marked,
  the run uses it, and it gets its own FAIL check row (design 4.4.1).
- **Everything else** follows the design recommendation. Where the design had no recommendation,
  the sheet writer's safe choice or a marked default applies (listed per sub-item in
  `decisions.md`; the team lead may change any default). The team lead holds both team roles
  until a requirements owner is named (D-12).

## Handling rules

- **Decision status.** D-01..D-20 are decided (`decisions.md`). The values they fix are approved
  team values; the items listed under "Still DRAFT or open" in `decisions.md` stay DRAFT (in the
  YAML: `assumed`). An approval records a team decision; it does not verify a value, and the
  assumptions of design Appendix B keep their confirmation methods.
- **Implementation.** The core of design 9.6 Phase 1 was implemented on 2026-11-10 (the machine
  files under `requirements/`, the loader with hash-bound approvals, the static rules, the
  evidence roll-up and the D-20 threshold setup, item 13); the report, CLI and UI follow in the
  next implementation run. For item 13, its priority (must) and estimate are Claude's proposal,
  and the team lead decides them (`decisions.md`, D-20).
- **Approval entries.** The approval entries in `requirements_draft.yaml` were transcribed by
  Claude from the team lead's answers; the team lead reviewed and confirmed them, and the English
  wording of D-20, on 2026-11-09 (`decisions.md`, "Team lead confirmation of 2026-11-09"); the
  machine files under `requirements/` carry them, dated 2026-11-09.
- **No compliance claim.** The disclaimer in design section 1.3 applies to everything derived
  from these files, in English and Korean.
- **Copyright.** ISO and other paid standards are cited by part, clause and table number only;
  their text and tables are not reproduced. The working research notes the design names as
  inputs (`research_iso26262.md`, `research_regulations.md`, `research_repo.md`) and the
  downloaded regulation texts are kept outside the repository and outside OneDrive, in
  `C:\Work\BMS_SILS\safety_research_internal\` (decision D-18). The ISO note restates standard
  tables: before anyone is given that folder, Claude redacts §4.3–4.5 and §5.4 at the team lead's
  request, and the revision-1 design backup and the downloaded third-party documents are never
  shared. The sources are listed in design Appendix A.
- **Values that are not ours to set.** ASIL values, S/E/C classes, FTTI values, hazard limits,
  detection thresholds and the envelope bounds are team decisions (D-02, D-03, D-04, D-13,
  D-20); the platform never decides or judges them.

## Relation to the rest of the repository

- The capability check of 2026-11-03/06 (`docs/capability_status.md`) found that a sensor fault
  can hide a real over-voltage or over-current for 4-6 s beyond the qualification time while the
  DUT-input verdict stays PASS (gap G12). The timing model and the plant-side exposure check of
  this design (sections 4.3 and 4.5) are the answer to that gap.
- The existing requirement set `requirements/REQSET-M50T-3S4P-V0.yaml` stays unchanged until
  after the demo (D-15: its datasheet page citations are fixed together with a full Tier A/B
  rerun); the design maps its rows to the new hierarchy (section 5.5).
