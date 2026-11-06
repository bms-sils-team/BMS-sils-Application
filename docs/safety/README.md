# EV BMS functional-safety rules (DRAFT for team review)

## 요약 (한국어)

- 팀장 요청(2026-11-03)에 따라 만든 **전기차용 BMS 안전 규정 설계 초안**입니다. ISO 26262:2018을 기반으로 하고, UN R100(03 계열), 한국 자동차안전기준(KMVSS) 구동축전지 조항, 중국 GB 38031, ISO 6469-1과 대응시켰습니다.
- 들어 있는 것: 보호 기능의 아이템 정의, 위험 분석(HARA) 초안, 안전 목표와 ASIL 초안, FTTI와 시간 예산, 안전 요구사항 계층(FSR → TSR → SWSR → 오라클이 판정하는 REQ 행), 법규 조항 대응표, ASIL별 검증 전략, 증거 매트릭스 설계, 구현 계획.
- **모든 ASIL, FTTI, 위험 한계, 검출 임계값, 시간 예산은 팀 승인 전 초안입니다.** 팀이 결정할 항목은 설계서 10장(D-01 ~ D-19)에 있습니다. D-01(프로젝트 방향 문서 개정)은 2026-11-06 승인됐고, 결정 기록은 `decisions.md`에 있습니다.
- 이 플랫폼은 인증·형식승인·적합 판정을 하지 않습니다. 표준과 법규에 대한 상태는 **증거 생성됨 / 증거 일부 / 증거 없음 / SIL 적용 불가**로만 표시합니다.
- 아직 아무것도 구현하지 않았습니다. 요구사항 YAML 초안은 앱이 읽지 않도록 `requirements/`가 아닌 이 폴더에 둡니다.

## What is here

| file | content |
|---|---|
| `design_ev_bms_safety.md` | The design (revision 2, 2026-11-06): purpose, scope and disclaimer; item definition of the BMS protection function; HARA draft; safety goals with ASIL, hazard limits, detection thresholds, safe states and FTTI; the timing model; the two-tier protection concept; the requirement hierarchy; regulation mapping (UN R100 03 series, KMVSS, GB 38031, ISO 6469-1); verification strategy per ASIL; evidence matrix design; implementation plan against the 2026-11-25 demo; decisions for the team (section 10); sources (Appendix A); assumptions (Appendix B); change log (Appendix C). |
| `decisions.md` | The decision log: D-01 approved on 2026-11-06; D-02..D-19 open, decided by the team lead with Korean decision sheets. |
| `requirements_draft.yaml` | The same content as data, in two YAML documents: Document 1 is the safety concept (goals, FSR, TSR, SWSR, links, known deviations, regulation map; never read by the oracle); Document 2 is a proposed oracle requirement set for the safety profile. Every status is `assumed`. It needs the loader extension described in design section 9.2 before the platform can use it. |

How it was made: three research passes (ISO 26262 applied to an EV BMS; EV battery
regulations; the repository's integration points), a design draft, two independent critiques
(a functional-safety assessor and a feasibility reviewer; 40 findings, 12 high) and a revision
that resolved every high and medium finding (design Appendix C).

## Handling rules

- **Draft status.** Nothing here is implemented, and every value is still a draft. The design's
  governance prerequisite (design 1.5, decision D-01) is done: on 2026-11-06 the team lead
  approved the amendment of `PROJECT_DIRECTION.md` that keeps a team-authored draft safety
  concept as traceability data only. Decisions D-02..D-19 are open; `decisions.md` records each
  decision with its role, date and reason.
- **No compliance claim.** The disclaimer in design section 1.3 applies to everything derived
  from these files, in English and Korean.
- **Copyright.** ISO and other paid standards are cited by part, clause and table number only;
  their text and tables are not reproduced. The working research notes the design names as
  inputs (`research_iso26262.md`, `research_regulations.md`, `research_repo.md`) and the
  downloaded regulation texts are kept outside the repository: the ISO notes restate standard
  tables (decision D-18), and the rest are working material. The sources are listed in design
  Appendix A.
- **Values that are not ours to set.** ASIL values, S/E/C classes, FTTI values, hazard limits
  and detection thresholds are team decisions (D-02, D-03, D-04, D-13); the platform never
  decides or judges them.

## Relation to the rest of the repository

- The capability check of 2026-11-03/06 (`docs/capability_status.md`) found that a sensor fault
  can hide a real over-voltage or over-current for 4-6 s beyond the qualification time while the
  DUT-input verdict stays PASS (gap G12). The timing model and the plant-side exposure check of
  this design (sections 4.3 and 4.5) are the answer to that gap.
- The existing requirement set `requirements/REQSET-M50T-3S4P-V0.yaml` stays unchanged until the
  team decides; the design maps its rows to the new hierarchy (section 5.5).
