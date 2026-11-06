# Decision log of the safety concept

Decisions D-01..D-19 are listed in section 10 of `design_ev_bms_safety.md`. Each decision is made
by a person in a named team role, with a date and a reason. The platform never decides or judges
these values (`PROJECT_DIRECTION.md`, "Team-authored draft safety concept").

## 한국어 요약

- D-01(프로젝트 방향 문서 개정)은 2026-11-06 팀장이 설계서 1.5절 문안 그대로 승인했습니다.
- D-02 ~ D-19는 팀장이 단독으로 결정합니다. 결정마다 한국어 결정 시트(txt)를 받아 답변하고,
  답변이 모이면 이 표에 선택, 이유, 날짜를 기록합니다.

## Decisions

| Id | Decision | Status | Chosen | Decided by (role) | Date | Reason |
|---|---|---|---|---|---|---|
| D-01 | Amend `PROJECT_DIRECTION.md` so the platform may carry a team-authored DRAFT safety concept as traceability data | approved | the text of design section 1.5, word for word (now in `PROJECT_DIRECTION.md`) | team lead (safety-concept owner) | 2026-11-06 | precondition for any implementation of the safety concept; it keeps the rule that the platform never determines or judges ASIL, FTTI or limits |
| D-02 | ASIL values and HARA choices | open | | | | |
| D-03 | Two-tier concept, hazard limits and detection thresholds | open | | | | |
| D-04 | FTTI values, reference point and budgets | open | | | | |
| D-05 | ASIL of regulation-driven requirements | open | | | | |
| D-06 | Regulations and editions in scope | open | | | | |
| D-07 | DUT interface v3 and the v2 fail-safe policy meanwhile | open | | | | |
| D-08 | OT fault bit as the UN R100 6.14 thermal-event signal | open | | | | |
| D-09 | Safety mechanisms the DUT must implement | open | | | | |
| D-10 | Clause-number corrections in the evidence map | open | | | | |
| D-11 | Post-fail-safe behaviour and latches | open | | | | |
| D-12 | Approval roles and version binding | open | | | | |
| D-13 | Numeric DRAFT parameters | open | | | | |
| D-14 | Unit-level profile items and tools (after the demo) | open | | | | |
| D-15 | When to fix the datasheet page citations | open | | | | |
| D-16 | Arbitration between battery goals and SG-PROP / SG-REGEN | open | | | | |
| D-17 | Korean status words and forbidden-word lists | open | | | | |
| D-18 | Handling of research notes that restate ISO tables | open | | | | |
| D-19 | Legitimate pulse currents and the current-limit form (after the demo) | open | | | | |

## Process for D-02..D-19

- The team lead decides D-02..D-19 alone. Design D-12 proposes two roles (safety-concept owner and
  requirements owner); deciding alone means the team lead takes both, which is recorded under D-12
  when it is decided.
- Each decision has a Korean decision sheet (one text file per decision, kept outside the
  repository as working material). The answers are copied into this table with the reason given.
- After a decision, the draft values it fixes change status from draft to approved in the
  safety-concept data; approvals are bound to the content they approve as D-12 decides.
