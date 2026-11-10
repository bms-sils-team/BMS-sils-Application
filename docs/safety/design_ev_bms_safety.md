# EV BMS functional-safety rules and evidence design (revision 3)

Status: revision 3 of 2026-11-08, with the record corrections of 2026-11-09 and 2026-11-10
(Appendix C, R3-15 and R3-16) (revision 2: 2026-11-06; revision 1: 2026-11-03). On 2026-11-08
the team lead decided D-02..D-19 and added D-20 (record: decisions.md). The values these decisions
fix are approved team values; the items that decisions.md lists as still DRAFT or open keep the
[DRAFT] tag. An approval records a team decision; it does not verify a value. The core of 9.6
Phase 1 was implemented in the repository on 2026-11-10; its report, CLI and UI parts are not yet.
Inputs: research_iso26262.md, research_regulations.md, research_repo.md, the review findings of
2026-11-06, the feasibility run in `_s3_feasibility/` and the regulation texts in `_critic_dl/`.
These working inputs are kept outside the repository and outside OneDrive, in
`C:\Work\BMS_SILS\safety_research_internal\` (decision D-18); see README.md in this folder.
Companion: requirements_draft.yaml (same folder, same ids). Appendix C is the change log.

## 0. How to read this document

This is the team's safety design: a proposal up to revision 2, with the team lead's decisions of
2026-11-08 recorded in revision 3. It answers the team lead's request of 2026-11-03:
"create our own safety rules for EV use based on ISO 26262, and design how to check whether the
BMS complies with functional safety and the other regulations". In this project "check" means
**produce verification evidence and map it to clauses**. It never means a compliance decision
(see 1.3).

**Status words.** Every statement about a standard or regulation uses one of four words. The
Korean words are fixed; no other translation may be used (decision D-17, 2026-11-08):

| English (report, YAML) | Korean (UI, slides) | Meaning |
|---|---|---|
| **evidence generated** | 증거 생성됨 | every evidence item the profile asks for exists (verdicts shown next to it) |
| **partial** | 증거 일부 | some evidence exists, some is missing or INCONCLUSIVE |
| **missing** | 증거 없음 | no evidence yet |
| **not applicable in SIL** | SIL 적용 불가 | cannot be evidenced on the host platform |

Translations such as "부분 충족", "부분 적합" or "준수" are forbidden: they read as compliance
statements. Test verdicts (PASS / FAIL / INCONCLUSIVE) are a separate column and never replace a
status word. Verdicts are shown in English on Korean screens as well (D-17).

**Tags.**
- **[P]** checked in a primary source (official text, preview, government report, supplier note,
  paper, or the repository itself).
- **[S]** secondary source only. Verify before use.
- **[A]** assumption or own engineering judgement. Not verified.
- **approved (D-xx)** a value or decision the team lead fixed on 2026-11-08 (decisions.md). Since
  revision 3 every ASIL, S/E/C class, FTTI, hazard limit, detection threshold and time budget in
  this document is an approved team value, except the items marked [DRAFT]. Approval does not
  verify a value: [A] and [S] tags stay.
- **[DRAFT]** a value or decision proposed here that no decision has fixed yet. It needs team
  approval. Revision 3 keeps it only where decisions.md lists the item as still DRAFT or open.

**Id scheme** (all ids are proposals):

| Prefix | Meaning (Korean term) | Example |
|---|---|---|
| OM | operating mode (운전 모드) | OM-ACCH |
| OS | operational situation (운행 상황) | OS-01 |
| MB | malfunctioning behaviour (오작동) | MB-02b |
| HE | hazardous event (위험 사건) | HE-01 |
| SG | safety goal (안전 목표) | SG-OVCH |
| FSR | functional safety requirement (기능 안전 요구사항) | FSR-OVCH-01 |
| TSR | technical safety requirement (기술 안전 요구사항) | TSR-OVCH-02 |
| SWSR | software safety requirement (소프트웨어 안전 요구사항) | SWSR-OVCH-01 |
| REQ | machine-checkable row in a requirement set (oracle input) | REQ-COV-TRIP-01 (existing), REQ-COVS-TRIP-01 (new) |
| AoU | assumption of use at the item or DUT boundary (사용 가정) | AoU-03b |
| DEV | known deviation: concept problem or realisation gap (알려진 편차) | DEV-01 |
| SVC | safety validation criterion, placeholder (안전 확인 기준) | SVC-OVCH |
| SR | static rule of the safety-concept loader (정적 규칙) | SR-05 |
| D | team decision (record: decisions.md) | D-03 |

A letter suffix (a, b, c) marks rows that revision 1 had as one row and revision 2 split into
atomic rows.

**Quick reading path.** Section 1 (scope), the goal table in 4.2, the timing model in 4.3, the
two-tier concept in 4.4 with the threshold setup of 4.4.1 (D-20), the arbitration rules in 4.7, the
known deviations in 5.8, the static rules in 8.4, the pre-demo plan in 9.6, the decision list in
section 10 (with the decisions of 2026-11-08) and the change log in Appendix C.

**Companion file.** `requirements_draft.yaml` (same folder) holds the same goals and requirements
in the repository's requirement YAML style. Its Document 1 is the safety concept (never read by
the oracle); its Document 2 is the oracle requirement set of the safety profile. The tables of
section 5 were generated from that file, so both use the same ids and texts.

## 1. Purpose, scope and disclaimer

### 1.1 Purpose

1. Give the team its own **EV safety rules**: a team-authored safety concept for the BMS
   protection function (approved by the team lead on 2026-11-08 where decided), built with the
   ISO 26262:2018 concept-phase method (item definition, HARA, safety goals, FTTI, requirement
   hierarchy).
2. Design **how the platform checks the BMS against these rules and against the regulations**
   (UN R100, KMVSS, GB 38031, ISO 6469-1): which requirements are machine-checkable today, which
   need new oracle checks, which need a DUT interface v3, and which are out of SIL scope.
3. Plan the implementation in `C:\Work\BMS_SILS\bms_sils` with a
   pre-demo scope for 2026-11-25 and a cut list.

### 1.2 What the platform does and does not do with these rules

| The platform does | The platform does not |
|---|---|
| store the team's safety concept (goals, ASIL, FTTI, hazard limits, detection thresholds, safe states, regulation references; each value marked DRAFT or approved) as traceability data | determine, derive or judge an ASIL, an FTTI, a hazard limit or a safety goal |
| check the checkable content of a safety requirement (a time budget, a safe state, a plausibility window, a no-false-trip property) like any other requirement: PASS / FAIL / INCONCLUSIVE | let classification data (ASIL, S/E/C, credit, regulation reference) change a verdict |
| run static consistency rules on the concept and the requirement sets (8.4) and show the findings | claim that a calibration value is right: a PASS shows that the DUT logic works **with this calibration**; the values are verified by review only (ISO 26262-6:2018 Annex C) |
| roll the verdicts up into an evidence status per goal, requirement and clause | output "compliant", "certified", "ASIL x achieved", a score or a percentage |
| show what is missing or not applicable in SIL, and the known deviations | hide a FAIL behind a status word |

### 1.3 Disclaimer (text to reuse in the report and the UI)

> This is a university capstone verification platform. The safety goals, ASIL values, fault
> tolerant time intervals, hazard limits, detection thresholds and time budgets in this safety
> concept are team-authored assumptions, each marked as approved by the team or as DRAFT; the
> platform does not determine or judge them.
> The platform produces software verification evidence and maps it to clauses of ISO 26262:2018
> and of vehicle regulations. It does not certify, type-approve or homologate anything, it makes
> no compliance, ASIL, TCL or capability-level claim, and nothing it produces is certification
> evidence. Statements about standards and regulations use only: evidence generated / partial /
> missing / not applicable in SIL.

Korean UI version (the forbidden-word test exempts this sentence because it negates the words):

> 이 플랫폼은 대학 캡스톤 검증 플랫폼입니다. 이 안전 개념의 안전 목표, ASIL, FTTI, 위험 한계,
> 검출 임계값과 시간 예산은 팀이 작성한 가정이며(값마다 팀 승인 또는 초안으로 표시), 플랫폼은
> 이를 결정하거나 판단하지 않습니다. 플랫폼은 소프트웨어 검증 증거를 만들고 ISO 26262:2018 및 차량 규정의 조항에
> 대응시킬 뿐, 어떠한 인증·형식승인·적합 판정도 하지 않으며 그 결과물은 인증 증거가 아닙니다.
> 표준과 규정에 대한 상태는 증거 생성됨 / 증거 일부 / 증거 없음 / SIL 적용 불가로만 표시합니다.

### 1.4 Scope

**In scope (SIL):**
- The protection policy layer in pure C behind DUT interface v2 (`dut/interface/bms_dut_v2.h`).
- Requirement sets (YAML), the Python oracle, scenario generators (incl. sensor-fault injection),
  Tier A open-loop runs, Tier B closed-loop runs with the Simscape M50T pack.
- Evidence about software behaviour: trip decisions, timing measured in ticks, FET permissions,
  fault mask, fail-safe behaviour, robustness against invalid inputs and corrupted calibration
  or state, structural coverage, mutation kill matrix, back-to-back comparison with the
  reference model; static consistency of the concept and the requirement sets.
- Plant-dependent outcome claims **only inside the plant validity map** (today SOC 0.3–0.4 at
  25 °C, −1.498 to +0.509 C per cell). Outside it the oracle returns INCONCLUSIVE by design.

**Out of SIL scope** (listed so nobody assumes they are covered; status *not applicable in SIL*):

| Topic | ISO 26262:2018 / regulation reference | Why not in SIL |
|---|---|---|
| Hardware metrics (SPFM, LFM, PMHF), hardware design | Part 5 | no hardware |
| Hardware-software interface, HW-SW / system / vehicle integration testing | Part 4 6.4.7, cl. 7 | needs the real ECU and harness |
| Safety validation at vehicle level, incl. the validation criteria of 5.9 | Part 3 cl. 7.4.3 [P: TOC title]; Part 4 cl. 8 | needs a REESS and a vehicle |
| Testing of the embedded software in its target environment | Part 6 cl. 11 [S] | host build, no target |
| Target timing, resource usage, watchdog, freedom from interference | Part 6 Annex D; Part 9 cl. 6 | host build |
| Non-volatile memory, start-up hardware defaults, switching-element diagnostics, second disconnect path, independent second-level protection, latent-fault tests of hardware | Part 4 cl. 6, Part 5 | hardware and target topics (FSR-INIT-02, FSR-ACT-02/-03, FSR-OVCH-04, FSR-DIAG-02) |
| Brake blending after a loss of regen | vehicle function (AoU-13) | outside the battery item |
| Physical abuse tests and their pass criteria (no leakage, rupture, venting, fire, explosion; isolation ≥ 100 Ω/V) | UN R100 6.6–6.10 and Annex 9F–9J; KMVSS 시행세칙 별표1 제48호; GB 38031 5.2.11–5.2.15 [P] | physical outcome of a real battery |
| Thermal propagation outcome, gas and smoke | UN R100 6.15 and Annex 9K (05 series); GB 38031 5.2.7 b) [P] | no thermal model, no cell chemistry model |
| Electric shock, isolation monitoring, HVIL, crash disconnect | ISO 6469-3; UN R100 Part I; KMVSS 제18조의2 [P] | no inputs in DUT v2; the demo pack is 12.6 V |
| Confirmation measures (confirmation review, audit, assessment) | Part 2 | no independent assessor in a capstone |
| Cell-internal defects (manufacturing faults) | outside the ISO 26262 scope unless an E/E malfunction causes the hazard [P: Part 3 scope summary] | cell design topic |

### 1.5 Governance prerequisite: amend PROJECT_DIRECTION first

`PROJECT_DIRECTION.md` ("Role of ISO 26262") says that HARA, ASIL determination, safety goals,
confirmation measures and the complete safety case stay outside the SIL application's judgement
scope [P: repo]. This design respects that rule: the HARA, the goals and the ASIL/FTTI values
below are **team-authored inputs** (team decisions since 2026-11-08). The platform only stores and
traces them. Before any code change the team should approve an amendment such as:

> "The platform may carry a team-authored, DRAFT safety concept (safety goals, ASIL values, time
> budgets, hazard limits, detection thresholds, safe states, regulation references) as
> traceability metadata. It never determines, derives or judges these values. Checkable content
> of a safety requirement (a time budget, a safe state, a plausibility window) is verified like
> any other requirement (PASS / FAIL / INCONCLUSIVE). Classification metadata (ASIL, S/E/C,
> credit, regulation references) never changes a verdict. Statements about standards and
> regulations use only: evidence generated / partial / missing / not applicable in SIL."

This is decision D-01 (section 10). The team lead approved it on 2026-11-06 as written; the text is
now in `PROJECT_DIRECTION.md`.

### 1.6 Citation and handling rules used here

- Cite **ISO 26262:2018** (2nd edition) as "ISO 26262-x:2018 cl. y". Edition 3 is at DIS ballot
  (ISO/DIS 26262-8, stage 40.20, 2026-10-14) [P]; do not cite drafts.
- ISO, IEC and GB texts are paraphrased; only part, clause, table and entry numbers are given.
  **No recommendation level of an ISO table is restated** in this design or in any deliverable:
  write "see ISO 26262-6:2018 Table 7" instead. ASILs are given as "ASIL per ISO 26262-3:2018
  Table 4"; no formula that reproduces the table is shown.
- `research_iso26262.md` (§4.3–4.5, §5.4) restates secondary-source recommendation levels cell by
  cell. It is an **internal working note**: it must not be copied into the repository, the
  report or the slides. Decision D-18 (2026-11-08): the note stays in a local folder outside the
  repository and outside OneDrive (`C:\Work\BMS_SILS\safety_research_internal\`); Claude redacts
  §4.3–4.5 and §5.4 at the team lead's request just before anyone is given the folder; the
  revision-1 design backup and the downloaded third-party documents are never shared.
- Part 6 table and clause numbers come from previews and secondary sources [S]. They are used with
  the mark "secondary source, to verify" and checked against a university-library copy before the
  final report (D-10, 2026-11-08).
- UNECE documents and Korean statutes are public; short quotes carry exact paragraph numbers and
  were checked against the adopted UN documents (ECE/TRANS/WP.29/2020/109 for the 03 series,
  ECE/TRANS/WP.29/2025/41 for the 05 series) and law.go.kr.

## 2. Item definition of the BMS protection function

ISO 26262-3:2018 cl. 5 asks for the item's function, modes, interfaces, environment, legal
requirements, known hazards and boundary assumptions [P: TOC; content A]. Our DUT is only one
software element of the item. We write the item for an assumed EV context and treat everything
outside the DUT as an **assumption of use** (AoU). This resembles the "safety element out of
context" approach (ISO 26262-10:2018 cl. 9 [P: TOC]); unlike a real SEooC development, the
assumed requirements and AoUs are not validated against a real vehicle here. That validation is
*not applicable in SIL* and must happen when the DUT is integrated.

### 2.1 The item

**Item (아이템):** the *traction-battery protection function* of the rechargeable energy storage
system (REESS, 구동축전지) of a battery-electric passenger car (category M1) [A].

**Function:** monitor the voltage of every series cell group, the pack current and the cell
temperatures; decide when charging and/or discharging must stop or be limited; command the
switching elements; report faults and request warnings and power limits from the vehicle.

**The demo pack is a surrogate.** The platform verifies the protection logic on a 3S4P pack of
LG INR21700-M50T cells (at most 12.6 V). That is not a high-voltage REESS: UN R100 classifies a
circuit as "High Voltage" when its working voltage is above 60 V and up to 1 500 V DC [S: R100
definition in the EU OJ text, seen through a search result]. The protection logic works per
series group, so it does not depend on the number of groups; the safety concept is written for
the EV, and the 3S4P pack is the verification surrogate. HV-specific items (shock, isolation)
appear in the HARA for completeness and are *not applicable in SIL*.

### 2.2 Item boundary: who does what

| Element | Function in the EV | Part of the DUT? | How the SIL represents it | Status for SIL evidence |
|---|---|---|---|---|
| Sensing chain: AFE cell monitor IC, current sensor (shunt/Hall), NTC sensors | measure group voltages, current, the hottest and the coldest cell temperature | no (AoU-01..03b) | Tier A: scenario inputs. Tier B: plant signals plus sensor-fault models (offset, noise, frozen, NaN dropout, quantize; `bms_core/tier_b.py`) | partial (fault models exist, no generated family yet) |
| **Protection policy layer (DUT)** `bms_dut_step_v2` | trip/recovery decisions, charge/discharge permissions, fault mask, fail-safe | **yes** | compiled host DLL, every tick | in scope |
| Calibration data (12 thresholds, 12 delays) | parameters of the protection | input to the DUT on every tick | derived from the requirement set (`bms_core/dut_config.py`) | per-tick plausibility: missing (FSR-SENS-02a, planned); block integrity and version: outside the DUT (AoU-07, not applicable in SIL); values: review and static rules only (8.4 SR-10, SR-11) |
| Calibration scheduling (select the current limits of the active temperature region) | platform software outside the DUT | no (AoU-14) | one calibration per run, derived from the scenario start temperature | missing (TSR-OCUR-06, DEV-07) |
| Switching elements: demo FETs; in the EV main contactors, pre-charge relay, DC-charge contactors, pyro-fuse | open/close the charge and discharge paths | no (AoU-04) | ideal switch, 1-tick delay, 0.1 A residual (REQ-ACT-DELAY-01) | partial (no stuck/welded faults) |
| Independent hardware protection: AFE second-level OV comparator, fuse, pyro-fuse, short-circuit detector | second-level and fast protection | no (AoU-05) | not represented | not applicable in SIL |
| Charger / EVSE (OBC, DC charger) | delivers charge current, follows limits | no (AoU-06) | Tier B current-request profiles; charger faults emulated as profiles (no CV limit, over-current ramp) | partial |
| VCU / inverter | traction and regen current, power limits, driver warnings | no (AoU-08) | current profiles; v2 has no limit or warning output | missing |
| Brake system | brake blending when regen is lost | no (AoU-13) | not represented | not applicable in SIL |
| Thermal management (cooling, heating) | keeps cells in their temperature window | no | temperature input profiles only; no thermal model | not applicable in SIL (closed loop) |
| HMI / cluster | warnings and tell-tales (UN R100 5.2.3) | no | v2 has no warning output; fault_mask only | missing |
| Crash sensor, insulation monitor (IMD), HVIL | HV disconnection triggers | no | not represented | not applicable in SIL |

### 2.3 DUT interface v2 (facts from `dut/interface/bms_dut_v2.h`) [P: repo]

- One call = one tick, ts = 0.1 s (from the requirement set).
- Inputs (float32, measured values after the sensing chain): `max_group_voltage_v`,
  `min_group_voltage_v`, `pack_current_a` (+charge / −discharge), `temperature_c` (one value).
- Calibration: `thresholds[12]` and `delays[12]` (trip and recovery per channel; delays ≥ 1 tick).
- State: caller-owned `count[6]` and `tripped[6]`; no spare state.
- Channels: COV, CUV, OCC, OCD, OT, UT. A channel trips on the N-th consecutive qualifying tick
  (inclusive compare) and **recovers automatically** on the M-th consecutive recovery tick.
- Permissions: `charge_enable = NOT(COV OR OCC OR OT OR UT)`,
  `discharge_enable = NOT(CUV OR OCD OR OT OR UT)`.
- Fault mask: bits 0–5 per channel, bit 31 INVALID.
- Fail-safe: non-finite input, negative voltage, max < min, temperature outside [−100, 200] °C,
  invalid configuration or invalid state → status −1, all channels tripped, both permissions 0,
  INVALID bit set **on that tick**. Behaviour on later ticks is not specified by the contract
  (REQ-FS-AFTER-01 is `undefined`).
- No operating-mode input, no reset input, no second temperature input, no freshness indicator,
  no warning output, no power-limit output, no switch feedback.

### 2.4 Operating modes

| Id | Mode | Notes |
|---|---|---|
| OM-PARK | vehicle off or parked, not charging | long storage; self-discharge; deep discharge possible; the BMS may sleep |
| OM-DRIVE | driving (urban, highway) | discharge path needed for propulsion |
| OM-REGEN | regenerative braking while driving | charge current while driving; deceleration depends on it |
| OM-ACCH | AC charging, often unattended (home garage at night) | long duration; occupants may be asleep nearby |
| OM-DCFC | DC fast charging at a public station | high current; driver usually near the vehicle |
| OM-SERVICE | workshop, storage, transport | technician exposure |
| OM-STARTUP | power-up until the latches are restored and every input had one valid evaluation | permissions must stay 0 (FSR-INIT-01) |
| OM-SHUTDOWN | power-down | latches must be stored (FSR-INIT-02) |

DUT v2 has no mode input, so mode-dependent reactions (for example "warn and derate while
driving, cut while charging") cannot be expressed in v2 (see 4.7 and 5.6).

### 2.5 Assumptions of use (AoU) at the DUT boundary [A]

The team lead approved these assumptions and their numbers on 2026-11-08 (D-04, D-13 and the other
decisions named in the YAML approval record). They stay unverified assumptions; the SIL can check
few of them.

| Id | Assumption | Allocated to | Can the SIL check it? |
|---|---|---|---|
| AoU-01 | The sensing chain delivers the true max and min series-group voltage every tick (0.1 s); total error (offset plus noise) ≤ ±10 mV; latency ≤ 100 ms | AFE / sensing | no (Tier B sensor-fault families show the residual risk if it is violated) |
| AoU-02 | Current measurement: total error ≤ max(1 % of reading, 0.1 A); latency ≤ 100 ms; sign convention +charge / −discharge | sensing | no |
| AoU-03a | The over-temperature input is the **maximum** cell temperature of the pack (several NTCs, worst-case placement), total error ≤ ±2 K | sensing / architecture | no |
| AoU-03b | The under-temperature input, and the temperature used to select current limits, is the **minimum** cell temperature; total error ≤ ±2 K. With one temperature input, v2 cannot satisfy AoU-03a and AoU-03b together (DEV-06); v3 needs two inputs | sensing / architecture | no |
| AoU-04 | A permission change reaches the switching element within 1 tick, and the path is open within a further 50 ms | actuator | partly: 1 tick is modelled (REQ-ACT-DELAY-01); 50 ms is not |
| AoU-05 | Independent hardware protection exists: short-circuit interruption ≤ 100 ms and a second-level over-voltage comparator with its own sensing and switch path (datasheet section 5.3.5 items 5 and 7 [P]) | hardware | no (not applicable in SIL) |
| AoU-06 | The charger stops or limits current when the vehicle requests it, but the protection does not rely on this (charger faults are considered) | charger | no |
| AoU-07 | The calibration block is integrity-protected (e.g. CRC) and its version is checked at start-up, outside the DUT | platform SW / bootloader | no (the per-tick plausibility of single values is a separate DUT requirement, FSR-SENS-02a) |
| AoU-08 | The VCU applies a requested discharge or charge power limit and shows warnings (needs v3 outputs) | VCU / HMI | no |
| AoU-09 | On the target the protection runs every 0.1 s without overrun, and its state is protected from QM software (freedom from interference) | target platform | no (not applicable in SIL) |
| AoU-10 | Cell hazard limits (proxies): 4.25 V and 2.00 V (M50T datasheet items 2.6 and 2.8 say the cell voltage should not go over 4.25 V / down 2.00 V "to prevent any safety events" [P]); 60 °C (hazardous secondary reactions begin above 60 °C [P: Marcos 2021]); charge window 0–45 °C (datasheet p.9 [P]) | cell | no |
| AoU-11 | The item is used only with LG INR21700-M50T cells in an Ns × Np pack | product | no |
| AoU-12 | Declared maximum charge current of the hypothetical pack manufacturer: 9.70 A for 3S4P (0.5C per cell); it lies below the tier-1 charge-current limit (12.22 A) including sensor error and charger overshoot | product | used by REG-OVC-A, REG-OCC and the MISSION envelope |
| AoU-13 | The VCU and the brake system compensate a loss or reduction of regenerative braking (brake blending) within 200 ms of a charge-power limit of 0 or an open charge path | VCU / brake | no |
| AoU-14 | Run-time calibration scheduling (selecting the current thresholds of the most restrictive temperature region over [T_min, T_max] on every tick) is done by platform software outside the DUT | platform SW | missing today (TSR-OCUR-06, DEV-07) |

Note on AoU-03b: the M50T current ratings depend on temperature in both directions (discharge:
3.0C at 10–25 °C but 1.5C at 25–55 °C), so the most restrictive region over the coldest and the
hottest cell applies, not the region of a single temperature [P: datasheet p.7; rule A].

**Legal requirements that apply to the item** (details in section 6): UN R100 Part II
(03 series; 05 series for new approvals), KMVSS 제18조의3 제2호 and 시행세칙 별표1 제48호 (Korea),
GB 38031-2025 (China), ISO 6469-1:2019 (+Amd 1:2022). None of them requires ISO 26262; the ISO
26262 rules are an engineering choice of the team [P: regulation research].

## 3. HARA (approved 2026-11-08, D-02)

The team lead approved everything in this section on 2026-11-08 by accepting the recommendation of
D-02 as a whole (decisions.md). The ratings marked [A] stay assumptions (A-06..A-10). The platform
stores the HARA as data and shows it in the report; it never computes or judges it (1.2).

### 3.1 Method and the rules we adopt

Steps (ISO 26262-3:2018 cl. 6.4.1–6.4.4, in our own words) [P: TOC; content S/A]:
1. List the operational situations and operating modes.
2. List the **malfunctioning behaviours of the item** (not "the cell catches fire"): ISO 26262 covers
   fire and similar hazards only when an E/E malfunction causes them [P: Part 3 scope summary].
3. Combine them into hazardous events and rate each by severity **S**, exposure **E** and
   controllability **C** (cl. 6.4.3), for every relevant situation of each malfunction.
4. Read the ASIL from ISO 26262-3:2018 Table 4. The table itself is not reproduced here; the
   ASIL column below was read from it via secondary-source restatements [S] and must be checked
   against a purchased copy (A-09).
5. A safety goal takes the **highest** ASIL of its hazardous events [P: NHTSA DOT HS 812 556 §2.4].

Class meanings, loosely [S: NHTSA restatement; A-08]: S grades the harm from none (S0) to
life-threatening or fatal (S3); E grades how often or how long the situation occurs, from very
rare (E1) to frequent (E4); C grades how many people could avoid the harm, from almost everyone
(C1) to fewer than most (C3). For E the team rates by **share of operating time** and uses
"below about 1 %" for E2, "about 1–10 %" for E3 and "above about 10 %" for E4 as its working
rule [S: NHTSA restatement of Part 3 Annex B; check against the purchased copy].

Project rules for this HARA [P: NHTSA 812 556 §3.3 practice; adopted as our rules by D-02]:
- **Charging time is operating time**, including unattended charging.
- **Non-occupants count**: people in a house with an attached garage, responders, technicians.
- Rate the event **without** credit for the E/E safety mechanisms we are designing and
  **independently of the current implementation** (a sentence such as "v2 has no warning" is not
  a C argument). Non-E/E measures (venting design, enclosure) may lower a rating only if they
  are documented and kept in the final design; a low ASIL must never be used to drop such a
  measure (NHTSA warning).
- **S is rated from the harm.** The ability to stop the car or to leave it is a C argument.
- The operational situation includes the **battery state** that makes the event possible (for
  example "charging with cells below 0 °C"); this is how Marcos et al. (2021) arrive at E2 for
  latent hazards. **The probability of a cause never lowers E or S**; only a physical
  impossibility (the situation cannot produce the hazard) removes a combination, and that is
  stated as an assumption (3.6).

### 3.2 Operational situations (OS)

| Id | Situation | Mode | E (D-02) | Rationale for E |
|---|---|---|---|---|
| OS-01 | Unattended AC charging overnight in a garage attached to a house, occupants asleep | OM-ACCH | E4 | about 8 h per day > 10 % of operating time when charging counts |
| OS-02 | DC fast charging at a public station, driver in or next to the vehicle | OM-DCFC | E3 | about 1-10 % of operating time |
| OS-03 | Highway driving above 100 km/h in dense traffic | OM-DRIVE | E4 | common commuting situation |
| OS-04 | Urban driving at low speed | OM-DRIVE | E4 | common |
| OS-05 | Regenerative braking on a long downhill at very high SOC | OM-REGEN | E2 | rare combination |
| OS-06 | Charging while the cells are below 0 C (winter, outdoor parking, no pre-heating) | OM-ACCH | E2 | Marcos 2021 uses E2; E3 arguable for Korean winters (see D-02) |
| OS-07 | Charging after the pack was deep-discharged | OM-PARK | E2 | rare state; Marcos 2021 uses E2 |
| OS-08 | High-power driving or fast charging at high ambient temperature with degraded cooling | OM-DRIVE | E3 | summer and fast charging |
| OS-09 | Workshop, service, crash rescue | OM-SERVICE | E2 | occasional |
| OS-10 | Braking with regenerative deceleration in urban or highway traffic, incl. one-pedal driving | OM-REGEN | E4 | regen acts in most braking events [A] |
| OS-11 | Crossing or turning at an intersection at low speed with cross traffic | OM-DRIVE | E3 | about 1-10 % of driving time [A] |
| OS-12 | Crossing a railway level crossing at low speed | OM-DRIVE | E2 | well below 1 % of driving time [A] |
| OS-13 | Unattended AC charging with cells above the temperature safety limit (e.g. cooling failure in a hot garage) | OM-ACCH | E2 | battery-state rule: rare state (E1-E2), E2 chosen conservatively [A] |

### 3.3 Malfunctioning behaviours of the protection function (MB)

Typical causes are handled in the FSC (section 5): logic or calibration errors, sensing faults
(stuck, offset, polarity, stale data), charger or inverter faults, switching-element faults,
undefined post-fail-safe behaviour, automatic recovery.

| Id | Malfunctioning behaviour |
|---|---|
| MB-01 | Charge current (charging or regen) is not interrupted, or too late, when a cell group is above its voltage limit |
| MB-02a | Discharge is not interrupted when a cell group falls below its voltage limit (deep discharge) |
| MB-02b | Charging (incl. regen) is allowed after a cell group was deep-discharged |
| MB-03 | Current is not interrupted when the cell temperature is above its limit |
| MB-04 | Charging is allowed while the cells are below the charge-temperature limit |
| MB-05a | A sustained cell over-current (charge or discharge) within the software-detectable range is not interrupted |
| MB-05b | An external short-circuit current is not interrupted |
| MB-06 | The discharge path is interrupted without a hazard that requires it while driving (spurious trip, spurious fail-safe, operating-limit cut) |
| MB-07 | The charge path is interrupted without warning during regenerative braking (spurious trip or unannounced cut) |
| MB-08 | A path is re-enabled while the hazard persists or after a cell may have been damaged by overcharge |
| MB-09 | The HV system is not disconnected after an insulation fault or a crash (outside the DUT) |

### 3.4 Hazardous events, classification and ASIL (approved 2026-11-08, D-02)

"Literature" gives the range found in public sources for the same kind of hazard (details in
`research_iso26262.md` §7). The ASIL column is "ASIL per ISO 26262-3:2018 Table 4" for the
S/E/C of the row.

| HE | MB x OS | Hazardous event | S | E | C | ASIL (D-02) | Rationale notes and literature |
|---|---|---|---|---|---|---|---|
| HE-01 | MB-01 x OS-01 | overcharge -> venting / thermal runaway / fire in an attached garage at night | S3 | E4 | C3 | **D** | nobody awake to react; C (TI SPNY011 S2/E4/C3; Marcos 2021 S3/E3/C3) to D (NHTSA 812 556; Infineon AN1104 SG1) |
| HE-02 | MB-01 x OS-02 | overcharge during DC fast charging -> thermal event near people | S3 | E3 | C2 | **B** | awake people can move away [A] |
| HE-03 | MB-01 x OS-05 | overcharge by regen at very high SOC -> thermal event while driving | S3 | E2 | C3 | **B** | an internal overcharge gives the driver no perceivable cue before a thermal event and no driving action controls it [A] |
| HE-04 | MB-02b x OS-07 | charging a deep-discharged group -> copper-dissolution internal short -> thermal runaway during or after the charge | S3 | E2 | C3 | **B** | B (Marcos SG5/SG6; Haghbin 2025) |
| HE-05 | MB-03 x OS-08 | over-temperature not interrupted under high load with degraded cooling -> thermal runaway | S3 | E3 | C3 | **C** | C (Marcos SG1) to D (NHTSA, Infineon aggregated goals) |
| HE-06 | MB-04 x OS-06 | charging below 0 C -> lithium plating -> latent internal short | S3 | E2 | C3 | **B** | B (Marcos SG2); C if E3 |
| HE-07 | MB-05a x OS-02 | charge over-current from a DC charger fault -> plating and heating | S3 | E3 | C2 | **B** | A (Marcos SG7) to C (TI SPNY011) |
| HE-08 | MB-05a x OS-03 | discharge over-current (inverter fault, partial short) -> cell overheating up to a thermal event in a moving vehicle; possible contactor welding (safe state unreachable) | S3 | E4 | C2 | **C** | same harm class as HE-05 (thermal event with occupants); the driver can usually stop and exit [A] |
| HE-09 | MB-06 x OS-03 | sudden loss of propulsion on a highway in dense traffic -> rear-end collision | S2 | E4 | C3 | **C** | QM (Marcos S3/E2/C1) - C (NHTSA E4/S2/C3) - up to D (Vitesco US 11458845 B2); B if C2 |
| HE-10 | MB-06 x OS-04 | loss of propulsion at low urban speed | S1 | E4 | C1 | **QM** |  |
| HE-11 | MB-07 x OS-05 | loss of regenerative braking on a long downhill; friction brakes take over | S1 | E2 | C1 | **QM** |  |
| HE-12 | MB-08 x OS-01 | charging re-enabled on a group that was overcharged -> thermal event during the next unattended charge | S3 | E4 | C3 | **D** | the deep-discharge case of MB-08 is MB-02b (HE-04) |
| HE-13 | MB-09 x OS-09 | electric shock from exposed HV after an insulation fault or crash | S3 | E2 | C3 | **B** | QM (Marcos) - B (Infineon SG2) - D (NHTSA goal); outside the DUT |
| HE-14 | MB-07 x OS-10 | sudden loss of regenerative deceleration while braking in traffic -> rear-end collision with the vehicle ahead | S2 | E4 | C2 | **B** | most drivers press the brake pedal further in time [A] |
| HE-15 | MB-06 x OS-11 | loss of propulsion while crossing an intersection -> side impact by cross traffic | S2 | E3 | C2 | **A** |  |
| HE-16 | MB-06 x OS-12 | loss of propulsion on a railway level crossing -> collision with a train | S3 | E2 | C3 | **B** |  |
| HE-17 | MB-05b x OS-01 | external short circuit not interrupted during unattended charging -> fire in an attached garage | S3 | E4 | C3 | **D** | MB-05b x OS-03 (driving) gives S3/E4/C2 = C |
| HE-18 | MB-03 x OS-13 | over-temperature not interrupted during unattended AC charging -> thermal runaway in an attached garage | S3 | E2 | C3 | **B** |  |

### 3.5 Sensitivity: which choices move an ASIL (decision D-02)

| Choice | Our draft | Alternative | Effect |
|---|---|---|---|
| Severity of a residential garage fire (HE-01) | S3 | S2 (NHTSA's own example) | SG-OVCH D → C (HE-12 also D → C) |
| Exposure of charging (HE-01) | E4 (charging counts as operating time) | E3 (Marcos) | SG-OVCH D → C |
| Exposure of cold charging (HE-06) | E2 | E3 (Korean winter) | SG-LTCH B → C |
| Controllability of propulsion loss (HE-09) | C3 | C2 (steering and brakes stay powered from 12 V) | SG-PROP C → B |
| Severity of a discharge over-current (HE-08) | S3 (harm: thermal event in a moving car, as HE-05) | S2 (revision 1 used "occupants can usually exit", which is a C argument) | SG-OCUR C → B |
| Controllability of a regen loss (HE-14) | C2 | C1 (most drivers brake harder at once) | SG-REGEN B → A |
| Situation of an external short (HE-17) | OS-01 unattended charging (C3) | OS-03 driving (C2) | SG-SHORT D → C (hardware either way) |
| Exposure of hot cells during AC charging (HE-18) | E2 (battery-state rule) | E1 | HE-18 B → A; SG-OTEMP stays C (HE-05) |
| Goal granularity | one goal per cause (Marcos style) | one aggregated "no thermal event from operation outside the safe operating area" goal at D (NHTSA, Infineon style) | every thermal cause inherits D (more verification depth, see section 7) |

**Recommendation.** Use one goal per cause (traceable per DUT channel, and latent hazards keep
their lower exposure), with SG-OVCH at D as the conservative anchor. If the team prefers the
aggregated goal, keep the per-cause goals as sub-goals and set them all to D; the rest of this
design does not change, only the verification depth in section 7.

**Decided (D-02, 2026-11-08):** one goal per cause, and every choice of the table on the "our
draft" side.

### 3.6 Out-of-scope, QM and not-rated results

- HE-10 and HE-11 are QM: no safety goal. The no-false-trip requirements of SG-PROP and SG-REGEN
  still help them.
- HE-13 (electric shock) gives SG-SHOCK, listed for completeness. The DUT has no isolation, HVIL
  or crash inputs, so all its evidence is *not applicable in SIL*.
- **Not rated:** MB-05a × OS-01 (charge over-current during AC charging): an on-board AC charger
  cannot deliver a current above the cells' continuous rating in a full-size EV pack [A,
  capability argument]. This is the only dropped combination; revision 1's drop of MB-03 × OS-01
  is replaced by HE-18 (battery-state rule).
- Hazards from cell-internal defects (manufacturing contamination) are outside ISO 26262 [P: scope]
  and outside this item. Infineon calls this a "grey area" [P].

## 4. Safety goals, hazard limits, detection thresholds and FTTI

### 4.1 Terms (our own wording; ISO 26262-1:2018 term numbers from secondary sources [S])

- **Safety goal (안전 목표)**: the top-level safety requirement that names the hazard to be
  avoided; it carries the ASIL of its worst hazardous event.
- **Safe state (안전 상태)** (3.131): the condition the item is brought to, or kept in, after a
  fault so that the remaining risk is acceptable.
- **FTTI** (3.61): how long a fault may be present before a hazardous event can follow if nothing
  reacts. It belongs to the safety goal.
- **FDTI** (3.55) and **FRTI** (3.59): the time a safety mechanism needs to notice the fault and
  the time it then needs to reach the safe state; **FHTI** (3.56) is their sum. A mechanism is in
  time only if its FHTI is shorter than the FTTI [S: HORIBA MIRA 2017; ISO26262 Academy].
- **Emergency operation** (3.43) and **EOTTI** (3.45): a degraded operation that bridges the time
  until the safe state can be reached, and how long it may last. This design uses **no**
  emergency operation after a detection threshold is crossed (4.7).
- **Hazard limit (위험 한계)** (team term): a proxy of the hazard on the *true* physical signal,
  with its own source (for example "the true group voltage must stay ≤ 4.25 V"). It is never a
  DUT threshold; the L2 check (T4) compares the true plant signal with it.
- **Detection threshold (검출 임계값)** (team term): the tier-2 DUT threshold. It lies inside the
  hazard limit by at least the sensor error plus a rise allowance (margin rule, 8.4 SR-05).

### 4.2 Safety goals (approved 2026-11-08: D-02, D-03, D-04, D-13)

Each battery goal is phrased as the hazard it avoids and carries two numbers: the hazard limit
and the detection threshold. Revision 1 phrased the goals around the threshold ("avoid charge
current above 4.25 V") and detected at the same 4.25 V, so the goal could not be met by design;
revision 2 separates the two.

| SG | Safety goal | ASIL, D-02 (literature) | From | Hazard limit (true signal; source), D-03 | Detection threshold, D-03 (derivation) | Safe state, D-03 | FTTI, D-04 |
|---|---|---|---|---|---|---|---|
| **SG-OVCH** | Avoid a battery thermal event (venting, fire, thermal runaway) caused by overcharging a series cell group, incl. by regen | **D** (C–D) | HE-01..03, HE-12 | max group voltage ≤ 4.25 V (datasheet 2.6: not to be exceeded "to prevent any safety events" [P]) | 4.23 V (4.25 − 0.010 sensor error − 0.010 rise allowance); second level in hardware 4.24 V (FSR-OVCH-04) | charge path open (charging and regen), **latched** until service reset; discharge allowed | **800 ms** |
| **SG-OVDCH** | Avoid a battery thermal event caused by a deep-discharged cell group, in particular by charging it again (incl. regen) before service | **B** (B) | HE-04 | min group voltage ≥ 2.00 V (datasheet 2.8 [P]) | discharge cut 2.44 V (team lead's value, D-03; SR-05: 2.44 − 2.00 = 0.44 V ≥ 0.010 sensor error + 0.050 fall allowance; the recommendation was 2.10 V = 2.06 rounded up); latch 2.01 V (v3) | charge path inhibited (incl. regen), **latched** before any further charge, until service; discharge cut at 2.44 V | no short FTTI (HE-04 needs a later charge); latch set when its condition qualifies and persisted before power-down; the discharge cut uses the 1.0 s design rule |
| **SG-OTEMP** | Avoid a battery thermal event caused by operating cells above their safe temperature | **C** (C–D) | HE-05, HE-18 | hottest cell ≤ 60 °C ("above 60 °C hazardous secondary reactions begin" [P: Marcos 2021]) | 57 °C (60 − 2 K sensor error − 1 K rise allowance) | both paths open; cooling request (not credited) | **1.0 s** |
| **SG-LTCH** | Avoid a battery thermal event (latent internal short from lithium plating) caused by charging cells below their charge-temperature limit | **B** (B) | HE-06 | coldest cell ≥ 0 °C while charging (datasheet charge window 0–45 °C, p.9 [P]) | 2 °C (0 + 2 K sensor error; no rise allowance for a cold-soaked pack [A]) (v3) | charge path open (charging and regen); discharge allowed | **1.0 s** (relaxation arguable, D-04) |
| **SG-OCUR** | Avoid a battery thermal event caused by a sustained cell current above its safe operating limit, in the software-detectable range | **C** (A–C) | HE-07, HE-08 | sustained current above 1.25 × the datasheet maximum continuous current of the active region [A: team proxy; base value datasheet p.7 [P]] | 1.2 × the maximum continuous current of the active region (per region numbers in 5 and the YAML) | affected path open; semiconductor first, contactor only within its breaking capability; no credit for charger or inverter derating | **1.0 s** |
| **SG-SHORT** | Avoid a battery fire or thermal event caused by an external short-circuit current | **D** (D) | HE-17 | – | hardware short-circuit detection | path interrupted by fuse, pyro-fuse or AFE short-circuit comparator | **100 ms** (NHTSA [P]), **allocated to hardware**; the software over-current trip is a non-credited backup |
| **SG-PROP** | Avoid an unintended sudden loss of propulsion while driving caused by the battery protection function | **C** (QM–C, "up to D") | HE-09, HE-15, HE-16 | – | – | not applicable: the goal constrains the reactions of the other goals (4.7) | 200 ms at vehicle level [P: NHTSA], informative |
| **SG-REGEN** | Avoid an unintended sudden loss of regenerative braking deceleration caused by the battery protection function | **B** (none found) | HE-14 | – | – | not applicable: constrains the charge-side reactions (4.7) | 200 ms (brake blending, AoU-13), informative |
| SG-SHOCK | Avoid electric shock from HV parts after an insulation fault or a crash | B (QM–D) | HE-13 | – | – | crash: HV disconnected; insulation fault: warning, disconnect when stationary | 30 ms (crash) [P: Infineon SG2], informative; **not applicable in SIL** |

Notes:
- **"Unintended" (SG-PROP, SG-REGEN)** means: any cut while driving other than a tier-2 reaction of
  a battery goal; at tier-1 (operating) limits the protection warns and limits power instead
  (4.7). Guidance on such availability goals: ISO 26262-10:2018 cl. 12 [P: TOC title].
- **Latch.** "Latched" means the safe state is kept until an explicit reset by service, because
  the cell may be damaged (NHTSA: an over-discharged pack must be assumed damaged; service is
  required [P]). DUT v2 cannot latch (automatic recovery is part of its contract): DEV-01 and
  DEV-02 (5.8).
- **SG-OVDCH was re-derived from HE-04.** The hazardous event happens on the next charge, so the
  mechanism that matters is the latched charge inhibit (FSR-OVDCH-02, v3); the discharge cut at
  2.44 V prevents the damage and is credited as prevention, with a 1.0 s deadline that is a design
  rule, not an FTTI derived from HE-04. Self-discharge during long parking bypasses the cut, which
  is why the latch, the parking check (FSR-OVDCH-04) and the start-up check (FSR-INIT-01) exist.
- **SG-OCUR was split** (revision 1 had one goal with two FTTIs): software-detectable over-current
  (SG-OCUR, 1.0 s) and external short circuit (SG-SHORT, 100 ms, hardware).
- **Safe states differ per goal.** "Both FETs off" is not always the safest state for an EV: it
  causes HE-09 while driving. The arbitration rules are in 4.7.
- **L2 check of each goal (T4).** Where a plant can show it, the goal's evidence includes the
  true-signal peak against the hazard limit: REQ-COV-SAFE-01 (≤ 4.25 V) and REQ-CUV-SAFE-01
  (≥ 2.00 V) are copied into the safety set for this; they are INCONCLUSIVE today (outside the
  plant validity map). SG-OTEMP and SG-LTCH have no thermal model (*not applicable in SIL*).

### 4.3 Timing model and FTTI

#### 4.3.1 Timing diagram and the software reaction in ticks

The reference point of every FTTI below is the **true crossing of the detection threshold while
the driving condition persists** (charge current for SG-OVCH, discharge current for the
SG-OVDCH cut, heating for SG-OTEMP, charging for SG-LTCH, current for SG-OCUR). This is treated
as the fault occurrence for the primary mechanism, and the sensing share is part of the budget.
Revision 1 counted from the *measured* crossing but still allocated a sensing share, which was
inconsistent.

```
true signal    ________________/‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾  crosses the detection threshold at t_c
measurement            |<-- L_sense <= 100 ms -->|            (AoU-01..03: conversion + communication)
samples (ts=100 ms)  k0-1 ............ k0 ........ k0+1 ........ k0+2 ........ k0+3
                       \_ phase <= 1 tick _/                    first sample that sees the crossing: k0
DUT step                                q=1          q=2          q=3 = N: trip, permission 0 (k_trip)
switch command (actuator, d = 1 tick)                                          k0+3
switch open                                                                     + <= 50 ms (AoU-04)
```

- Software share (the part the platform checks): **n_sw = 1 (phase) + (N − 1) + d = N + d ticks**.
  The first qualifying sample is both the end of the phase and the first of the N qualification
  samples; revision 1 counted it twice (N + 1 + d).
- With N = 3 and d = 1: n_sw = 4 ticks = 400 ms. The tier-2 software reaction budget is
  **B_sw = 4 ticks** (approved 2026-11-08, D-04); no hidden extra tick.
- FHTI from the true crossing = L_sense + n_sw · ts + T_open = 100 + 400 + 50 = **550 ms**.
- All rules are evaluated in **integers** (ticks for the software share, milliseconds for the
  FTTI sum). Floating-point sums fail at exact equality (in Python, 3·0.1 + 0.1 + 2·0.1 =
  0.6000000000000001 > 0.6).

#### 4.3.2 FTTI values and their rationale (decision D-04)

**Published values** [P]: NHTSA: 200–700 ms for the thermal-event goal, 500 ms after a cell
exceeds an alarm temperature (or stays above an onset temperature for a defined time after
cooling was commanded), 100 ms for an external short; Infineon AN1104: ≤ 800 ms for its
thermal-runaway goal (ASIL D) and ≤ 30 ms for electric shock; Marcos 2021: 1 s for all goals,
chosen "considering there are no evidences of thermal runaway caused by short, single abusive
events". **The verified range is therefore 0.1–1.0 s.** (NXP AN12637 is not used: login required,
values unverified.)

**Our values (approved 2026-11-08, D-04):**
- **SG-OVCH: 800 ms.** For the ASIL D goal we adopt the value of the ASIL D source (Infineon);
  NHTSA and Infineon use 0.2–0.8 s for their ASIL D goals. Revision 1 took ASIL D from NHTSA and
  Infineon but the FTTI from Marcos, who rated overcharge ASIL C; 800 ms removes that mismatch.
- **SG-OTEMP, SG-LTCH, SG-OCUR: 1.0 s** (= Marcos 2021, for his argument above). For SG-OTEMP,
  NHTSA's 500 ms refers to an alarm temperature whose value it does not give, so the reference
  points are not comparable; our 550 ms reaction would not meet 500 ms (it would need N = 2 or a
  shorter tick, 4.3.4). We accept 1.0 s because the detection threshold lies 3 K below the onset
  of hazardous reactions and cell temperature changes slowly compared with the reaction [A].
- **SG-OVDCH:** no short FTTI (4.2 note); the discharge cut uses the 1.0 s design rule.
- **SG-SHORT: 100 ms** (NHTSA), allocated to hardware: no software with a 0.1 s tick can meet it.

**Physical time scale.** A 30 Ah NCM622 pouch cell overcharged from 100 % SOC reached thermal
runaway after about 30 min at 1C and about 13.5 min at 2C (Zhu et al., Energy 169, 2019) [P].
Published FTTIs are much shorter because one goal covers fast causes too (short circuit, contactor
welding), because the distance to the hazard is unknown, and because of margins for ageing and
hot spots. **An FTTI is an allocation decision with a written rationale, not a cell constant**, and
our plant cannot derive it (4.6).

#### 4.3.3 Budget (approved 2026-11-08, D-04; integer milliseconds)

| Share | SG-OVCH | SG-OTEMP, SG-LTCH, SG-OCUR, SG-OVDCH cut | Owner | Checked by |
|---|---|---|---|---|
| Sensing latency L_sense | 100 | 100 | AoU-01..03b | not in SIL |
| Software reaction n_sw = N + d = 3 + 1 ticks | 400 | 400 | DUT + harness actuator model | SR-03 (static), T2 (measured) |
| Switch opening T_open | 50 | 50 | AoU-04 | not in SIL |
| **FHTI** | **550** | **550** | | |
| Margin (policy: ≥ 150 ms) | 250 | 450 | team | SR-04 |
| **FTTI** | **800** | **1000** | | |

**Degraded mode (v3, FSR-SENS-01b).** Holding the last valid value for K = 1 tick while driving
adds one tick: n_sw + K = 5 ticks, FHTI 650 ms, margin 150 ms (SG-OVCH) or 350 ms (others). This
exceeds B_sw = 4 ticks and needs a recorded, approved exception: D-04 approved it on 2026-11-08
(K_approved = 1). Revision 1 used K = 3
and compared 0.8 s with the FTTI instead of with B_sw, omitting sensing and switching; with the
correct sum (100 + 700 + 50 = 850 ms) it would have broken B_sw and left 150 ms of margin
against 1.0 s.

**Consequence for the existing requirement set.** REQSET-M50T-3S4P-V0 qualifies over 50 ticks
(COV, CUV, OT, UT) or 20 ticks (OCC, OCD). Its software reaction is 51 ticks (5.1 s) and 21
ticks (2.1 s), about 13 and 5 times B_sw. **The existing rows cannot be credited as the safety
mechanism.** SR-03 reports this as information ("not creditable"), not as a problem, because the
rows are not credited. (Revision 1 said 5.2 s and 2.2 s: one tick was counted twice.)

#### 4.3.4 Sensitivity: what a shorter FTTI would cost (sensing 100 ms, switch 50 ms, margin ≥ 150 ms)

| FTTI | Time left for software | Ticks at ts = 100 ms | N with d = 1 tick | Alternative |
|---|---|---|---|---|
| 1.0 s | 700 ms | 7 | N ≤ 6 | – |
| 0.8 s | 500 ms | 5 | N ≤ 4 (today N = 3, margin 250 ms) | – |
| 0.5 s | 200 ms | 2 | N ≤ 1 (no qualification: any noise spike trips, against SG-PROP) | ts = 50 ms: 4 ticks → N = 3, d = 1 tick (needs a 20 Hz AFE chain) |

So 0.8 s costs nothing at ts = 100 ms with N = 3; 0.5 s would need a faster sampling chain.

#### 4.3.5 Latent sensing faults (stuck, offset, polarity, stale)

For a stuck or offset voltage measurement the *measured* crossing never happens, so the primary
mechanism has no FDTI for this fault. Three measures cover it, each with its own timing:
- **in operation:** stuck or drift detection (FSR-SENS-03, v3, *not yet verifiable*). [DRAFT] FDTI
  (still open, decisions.md):
  at most the time-to-limit (TTL) from the tier-1 limit 4.20 V to the hazard limit 4.25 V at the
  declared maximum charge current, minus 150 ms for the reaction. The TTL is estimated by the
  TTL runs (T5, 4.5), INCONCLUSIVE today because the plant is not validated near SOC 1; order of
  magnitude several minutes at 0.5C [A].
- **independent second level:** a hardware comparator with its own sensing path at 4.24 V
  (FSR-OVCH-04, *not applicable in SIL*). It needs an error ≤ 5 mV and a short delay [A]; if no
  AFE offers this, lower the detection threshold to make room (D-13).
- **periodic latent-fault tests** of the comparator, the AFE and the current sensor before each
  charge and at least every 8 h of operation (FSR-DIAG-02; Marcos 2021 uses "either eight hours
  or every time prior to a vehicle charge" [P]).

Polarity errors and stale data (FSR-SENS-05) need a freshness indicator per measurement (v3).

#### 4.3.6 Alternative: physics-based FTTI (also D-04)

A physics-based, per-cause FTTI (for example the TTL from 4.20 V to 4.25 V plus the time from
4.25 V to a thermal event) would make even the existing 5.1 s creditable. It needs M50T abuse data
or a plant validated near SOC 1, which the team does not have, so the evidence for the FTTI value
itself would be *missing*. We do not recommend it for the demo.

### 4.4 Consequence: a two-tier protection concept (decided 2026-11-08, D-03)

| Tier | Purpose | Values (3S4P M50T, 25 °C run) | Qualification | Reaction (target, v3) | Classification |
|---|---|---|---|---|---|
| **Tier 1 – operating limits (운전 한계)** | keep cells inside the specified range, end charging, availability | COV 4.20 V, CUV 2.50 V, OT 55 °C, UT −20 °C, OCC 12.22 A, OCD −26.19 A (existing values) | 5 s / 2 s (existing) | charging or parked: stop charging / cut; **driving: warning and power limit, no cut** (FSR-PROP-02, FSR-REGEN-01) | battery goals: QM, **related, not credited**. SG-PROP / SG-REGEN: the "no cut before the qualification is complete" property of the discharge-side rows is credited at C through SWSR-PROP-04a |
| **Tier 2 – detection thresholds (안전 검출 임계값)** | reach the safe state before the hazard limit when tier 1, the charger or the VCU failed | COVS 4.23 V, CUVS 2.44 V, OTS 57 °C, UTC 2 °C (charge only, v3), OCCS 16.30 A, OCDS −34.92 A | 3 ticks | cut at once in every mode (the battery goal wins at its threshold, 4.7) | inherits the goal: COVS D, CUVS B, OTS C, UTC B, OCCS and OCDS C |
| Hazard limits (not DUT thresholds) | define the checkable outcome of each goal | 4.25 V, 2.00 V, 60 °C, 0 °C (charging), 1.25 × continuous current | – | – | used by T4 (L2) and SR-05 |

This mirrors NHTSA's tiered strategy (normal limit, maximum operating limit, vehicle safety limit)
[P]. With CUVS at 2.44 V (D-03, 2026-11-08) the under-voltage band between tier 1 (CUV 2.50 V) and
tier 2 is 60 mV instead of 400 mV; 4.7 records the consequence for SG-PROP.

**No decomposition.** An ASIL decomposition (ISO 26262-9:2018 cl. 5 [P: TOC]) needs redundant
safety requirements on sufficiently independent elements, each of which can achieve the safety
goal by itself [S/A]. Tier 1 cannot: its reaction (5.1 s) misses the FTTI, and both tiers run in
the same software unit on the same sensing. **So no decomposition is possible here and none is
claimed**: tier 1 is not credited for the battery goals, and the DUT unit is verified at the
highest ASIL (7.1).

**DUT v2 limitation.** v2 has one slot per channel. Tier 2 can be verified only **in isolation**:
the same DUT code runs with a *safety calibration profile* (tier-2 thresholds and delays) derived
from the new requirement set. Concurrent tiers, latching, charge-only temperature windows and
mode-dependent reactions need interface v3 (5.6). The report must label tier-2 evidence "verified
with the v2 safety calibration profile; concurrent operation with tier 1 not verified" (DEV-11).

#### 4.4.1 Threshold precedence, display and abnormal settings (decision D-20)

The team lead added D-20 on 2026-11-08 (message 1, clarification Q3, D-03 notes 8-1 and 8-6 (2);
full text in decisions.md, where the English wording was written by Claude from these sources and
confirmed by the team lead on 2026-11-09, decisions.md, "Team lead confirmation of 2026-11-09"). It governs the thresholds handed to the DUT before a
run.

- **Precedence.** For every protection threshold, tier 1 (COV, CUV, OCC, OCD, OT, UT: the operating
  thresholds of the requirement set) and tier 2 (COVS, CUVS, OCCS, OCDS, OTS; UTC with interface
  v3: the detection thresholds of D-03), the value the user enters before a simulation is used. A
  blank field takes the recommended value: tier 1 from the platform's recommendation rules (M50T
  specification and the stated margins, `bms_core/recommend.py`), tier 2 from the approved D-03
  values. When the user enters only tier-1 values, the recommended tier-2 protection applies as
  well: the tier-2 rows take part in the run. How the setup realises this with interface v2 (one
  slot per channel, DEV-11) is open (decisions.md, D-20). *Proposal by Claude, not decided:* a
  separate run with the safety calibration profile, tier 2 in isolation; concurrent tiers need v3.
- **Display.** Before the run the setup screen (page ③ "Requirements & thresholds") shows both
  tiers in one simple table per channel: tier-1 value, tier-2 value, the source of each value
  (user or recommended), the hazard limit and the envelope bound.
- **Safety envelope.** The envelope bound of a channel is the tier-2 detection threshold that D-03
  derives from the cell specification (for under-voltage the bound 2.44 V is the team lead's own
  D-03 value, Q1; the derivation from the specification gives 2.10 V). Where the active interface
  has no tier-2 value for a channel, the bound is the cell-specification limit itself. A value
  exactly on the bound is inside. The bounds are the approved values as recorded, reading "the
  bounds come from approved D-03 values" (D-20 item 6), so every recommended value lies inside its
  own bound; compare in integer units (mV, 0.01 A, 0.1 K). The recorded current values are
  rounded half-up to 0.01 A (OCCS 16.30 A for the exact 1.2 × 4 × 3.395 = 16.296 A); a rounding
  rule for other packs is open (decisions.md, D-20).

| Channel (tier 1 / tier 2) | Setting is inside when | Bound (3S4P M50T) | Recommended tier 1 (25 °C, Np = 4) | Recommended tier 2 (D-03) | Hazard limit (true signal, D-03) |
|---|---|---|---|---|---|
| COV / COVS | trip voltage ≤ bound | 4.23 V | 4.20 V | 4.23 V | max group voltage 4.25 V |
| CUV / CUVS | trip voltage ≥ bound | 2.44 V | 2.50 V | 2.44 V | min group voltage 2.00 V |
| OT / OTS | trip temperature ≤ bound | 57 °C | 55 °C | 57 °C | hottest cell 60 °C |
| UT (v2: one channel for both directions) | trip temperature ≥ bound | −20 °C (M50T discharge lower limit; v2 has no tier-2 value) | −20 °C | – | – (the 0 °C charge limit needs UTC, v3) |
| UTC (v3, charging only) | trip temperature ≥ bound | 2 °C | – | 2 °C | coldest cell 0 °C while charging |
| OCC / OCCS | trip current ≤ bound = 1.2 × Np × continuous charge current of the active region | 6.98 A for [−100, 25) °C; 16.30 A for [25, 200] °C | 12.22 A | 16.30 A | sustained charge current 1.25 × the continuous charge current of the active region (16.98 A at 25 °C, Np = 4) |
| OCD / OCDS | trip current magnitude ≤ bound = 1.2 × Np × continuous discharge current of the active region | 11.64 A for [−100, 10) °C; 69.84 A for [10, 25) °C; 34.92 A for [25, 200] °C | −26.19 A | −34.92 A | sustained discharge current magnitude 1.25 × the continuous discharge current of the active region (36.38 A at 25 °C, Np = 4) |

The column "Recommended tier 1" shows the values of `bms_core/recommend.py`; they are assumed
values that no decision approved (decisions.md, D-20).

- **Abnormal setting (비정상 설정).** A threshold on the unsafe side of its envelope bound is an
  abnormal setting. The setup screen and the report mark it; the simulation still runs with the
  user's value; each abnormal setting gets its own check row with verdict FAIL and the reason
  "setting outside the cell-specification safety envelope" (check name proposed:
  CHK-SETTING-ENVELOPE). *Proposal by Claude, not decided:* these rows judge the setting, not the
  DUT, and change no other verdict.
- **Hazard limits.** A true signal beyond a hazard limit of D-03 (4.25 V; 2.00 V; 60 °C; 0 °C while
  charging; 1.25 × continuous current) is FAIL whatever the user's thresholds; where the plant
  cannot show the signal (outside the plant validity map, no thermal model) the check is
  INCONCLUSIVE as designed (1.4, 4.5 T4, 4.6).
- **Platform rule.** The platform never changes a value the user entered and never decides a value:
  the bounds come from the approved D-03 values and the cell specification.

Open for the implementation (decisions.md, D-20): how the setup applies the recommended tier 2 in
v2; which reference the oracle uses for a user value inside the envelope (today's setup page
reports a value that differs from the requirement as a mismatch FAIL, and SR-10 and SR-11 flag
it); bounds for recovery thresholds and qualification delays; the tier order (a tier-1 value equal
to its tier-2 value leaves no warning band); the badge of a user value (8.3) and of a recommended
tier-1 value; what the abnormal-setting rows judge, which requirement each of them cites and which
component emits it (Claude's proposal: an oracle-side check that reads the bounds from the
Document 2 rows holding the same values, REQ-COVS-TRIP-01, REQ-CUVS-TRIP-01, REQ-OTS-TRIP-01,
REQ-OCCS-TRIP-01/-02, REQ-OCDS-TRIP-01/-02/-03 and REQ-UT-TRIP-01, so that each row traces to a REQ
id while the oracle still never reads Document 1, shown in its own report block); the source of
the recommended tier-1 values (D-20 names `bms_core/recommend.py`, but page ③ today derives its
values from the selected requirement set, and recommend.py has no current values outside the
specification's temperature regions); the rounding rule for the current bounds of other packs.
The plan is 9.6 Phase 1 item 13; its priority and estimate are a proposal (9.6).

### 4.5 How the platform derives or checks the timing

| # | Method | What it shows | Data | Plant-gated? | Exists today? |
|---|---|---|---|---|---|
| T1 | **Static budget rules** in the safety-concept loader: SR-03 (N + d ≤ B_sw in ticks, for credited trip rows only; non-credited rows shown as "not creditable") and SR-04 (L_sense + n_sw·ts + T_open + margin ≤ FTTI in integer ms; margin ≥ 150 ms) | the requirement data are consistent with the FTTI | requirement data only (independent of the DUT) | no | new |
| T2 | **Measured reaction per scenario.** Tier A: n = (k_trip − k_first) + 1 + d ≤ B_sw; Tier B: n = (k_cut − k_first) + 1 ≤ B_sw, where k_first is the first qualifying sample, k_trip the sample at which the permission is 0, k_cut the first sample at which the path current is at the residual level, and the "+ 1" is the worst-case sampling phase | the DUT meets the software share | logs | no | partly: CHK-TRIP-LATENCY and CHK-PHYS-CUTOFF verify the trip and cut-off ticks exactly; a named check **CHK-REACTION-BUDGET** is new |
| T3 | **Worst-case fault-to-safe-state time** per requirement over all scenarios, shown in the report (NHTSA recommends logging the actual time on every transition [P]) | margin against B_sw | suite results | no | new (report) |
| T4 | **Hazard-limit check (L2)** per goal (Tier B): peak of the *true* signal against the hazard limit and the time beyond it (REQ-COV-SAFE-01, REQ-CUV-SAFE-01 in the safety set) | the closed loop keeps the true signal inside the hazard limit | plant.csv | **yes**, INCONCLUSIVE outside the validity map | CHK-OUTCOME-BOUND exists; the rows are copied into the safety set |
| T5 | **Time-to-limit (TTL) estimation runs** (family TTL, Tier B): the protection is replaced by a stub that never trips; a fault is injected (charger keeps charging at the declared maximum current from the end of charge; discharge continues at 1C from 2.50 V); the time from the fault to the hazard limit is measured. **This is not an FTTI**: the FTTI ends at a hazardous event (thermal runaway, fire), which the plant cannot produce. The TTL is an input to the FDTI of latent sensing faults (4.3.5) | an **estimate** of the physical time scale up to the proxy | plant.csv | **yes**: today always INCONCLUSIVE (both limits are outside SOC 0.3–0.4); never evidence | new |

**What the platform cannot show:** the FTTI value itself; the time to thermal runaway (no
thermal or abuse model); sensing and switch-opening times on real hardware; target timing
(overruns, jitter). These stay *not applicable in SIL* or *missing* and are listed as
target-required tests (7.5).

### 4.6 Where the plant validity limits the claims

The shipped plant stage is validated only at SOC 0.3–0.4, −1.498 to +0.509 C per cell, 25 °C, with
an ideal FET and no thermal model [P: repo].

| Goal | L1: DUT reaction to its measured inputs | L2: closed-loop outcome against the hazard limit | L3: physical outcome |
|---|---|---|---|
| SG-OVCH | valid in Tier A and Tier B | 4.23 V and 4.25 V lie near SOC 1 → **INCONCLUSIVE** (REQ-COV-SAFE-01, T4, T5) | not applicable in SIL |
| SG-OVDCH | valid for the discharge cut; the charge-inhibit latch is missing (DEV-02) | 2.44 V and 2.00 V lie near SOC 0 → **INCONCLUSIVE** (REQ-CUV-SAFE-01, T4, T5) | not applicable in SIL |
| SG-OTEMP, SG-LTCH | valid **in Tier A only** (temperature is an input profile) | no thermal model → **not applicable in SIL** | not applicable in SIL |
| SG-OCUR | valid | tier 1 discharge: −26.19 A on 4 parallel cells is 1.35C per cell, inside the map at SOC 0.3–0.4 → can be judged there; tier 2 discharge: −34.92 A is 1.80C per cell → **INCONCLUSIVE**; charge: 12.22 A (0.63C) and 16.30 A (0.84C) are above +0.509C → **INCONCLUSIVE** | not applicable in SIL |
| SG-PROP, SG-REGEN | valid (no-false-trip on logged inputs) | realistic voltage sag under load is judged only at SOC 0.3–0.4 | – |

So the platform can produce strong L1 evidence (timing and logic of the decision) and almost no L2
evidence for the hazard limits. The report must say this in one sentence per goal.

### 4.7 Arbitration between goals (SG-PROP and SG-REGEN against the battery goals) (decided 2026-11-08, D-16 option (a))

Revision 1 let the vehicle keep discharging for an EOTTI of 30 s **after** a safety-limit crossing,
which contradicted a 1.0 s FTTI counted from the same crossing. Revision 2 uses the tiered option:
**emergency operation (warning and power limit) happens before the safety threshold**, between
tier 1 and tier 2, and the cut at tier 2 stays within the FTTI in every mode (NHTSA tiered
strategy [P]).

| Situation | Tier-1 condition (operating limit) | Tier-2 condition (detection threshold) | One invalid sample |
|---|---|---|---|
| Charging (AC/DC) or parked | stop charging or open the affected path (as today) | open the affected path at once | safe state on that sample (FSR-SENS-01a) |
| Driving, charge side (regen) | announce a charge-power limit to the VCU that ramps to 0 before any cut (FSR-REGEN-01, v3) | open the charge path at once; the brake system blends within 200 ms (AoU-13, FSR-REGEN-02) | hold the last valid value for K = 1 tick with a degraded flag, then safe state (FSR-SENS-01b, v3) |
| Driving, discharge side | warning and discharge-power limit, **no cut** (FSR-PROP-02, v3) | open the discharge path at once | as above |

Why this is acceptable:
1. **SG-PROP accepts the tier-2 cut.** At a detection threshold the battery hazard (S3) is close by
   our proxies; the tier-1 warning and derating before it make this rare [A]. SG-PROP is about
   *unintended* loss, which the tier-1 rule, the no-false-trip requirements (FSR-PROP-01) and the
   no-early-trip requirement (FSR-PROP-04) address. **Known consequence of CUVS 2.44 V (D-03,
   2026-11-08):** the under-voltage tier-2 cut sits only 60 mV below CUV 2.50 V (with 2.10 V it was
   400 mV), so at low SOC a large discharge current can reach the tier-2 cut while driving more
   often than with 2.10 V, with less time for the tier-1 warning and derating (A-28 is weaker for
   this channel). The team lead was told this before deciding and accepted it (clarification Q1).
   No planned check measures how often it happens: the MISSION envelope stays above 2.53 V.
2. **No credit for the element that may be faulty.** For an over-current caused by the inverter (or
   a charger), derating relies on that element (dependent failure, ISO 26262-9:2018 cl. 7 [P:
   TOC]). It is therefore not credited: at tier 2 the path is opened, semiconductor first and the
   contactor only within its breaking capability (FSR-ACT-03).
3. **SG-REGEN** needs the regen loss to be announced at tier 1 and compensated by brake blending at
   tier 2; revision 1's "only regen is lost, QM" rested on an incomplete rating (HE-14 is B).
4. **The "imminent" criterion of revision 1 (T ≥ 70 °C or dT/dt ≥ 1 °C/s) and the 30 s EOTTI are
   removed**: with an immediate tier-2 cut they are not needed, and neither had a rationale. The
   R100 Annex 9K criteria are used only for the thermal-propagation warning (FSR-WARN-02) and keep
   their structure: (i) and (iii), or (ii) and (iii), with (iii) = dT/dt ≥ 1 °C/s for at least
   3 consecutive seconds [P: ECE/TRANS/WP.29/2025/41 Annex 9K para 5]. They detect a runaway that
   has already started; they are part of the regulation's test procedure, not a prediction.

**Timing of the hold (K = 1):** 100 + (3 + 1 + 1)·100 + 50 = 650 ms from the true crossing ≤ FTTI,
margin 150 ms (SG-OVCH) or 350 ms; it uses the exception approved in D-04 (4.3.3).

**DUT v2 cannot do any of this**: it has no mode input, no warning or power-limit output, and its
contract requires a fail-safe on the first invalid tick. v2 resolves every conflict in favour of
the battery goals (DEV-03, DEV-04, DEV-12). For SG-PROP and SG-REGEN the platform can therefore
show only robustness evidence (no false trip, no early trip), status at best *partial*. Decided by
D-07 (2026-11-08): v2 stays unchanged for the demo; interface v3 starts after the demo (Phase 3).

## 5. Requirement hierarchy

### 5.1 Conventions

- **Levels** (ISO 26262-3 cl. 7, -4 cl. 6, -6 cl. 6) [P: TOC]: safety goal → functional safety
  requirement (FSR, what must happen) → technical safety requirement (TSR, which element does it
  and how fast) → software safety requirement (SWSR, what the DUT software does) → REQ row
  (machine-checkable form of an SWSR, read by the oracle).
- **Three link types** (revision 1 used one, which let QM rows sit under ASIL goals):
  - `parents`: a **credited** derivation link. A row is credited if and only if its parents chain
    reaches a safety goal. Only credited links carry ASIL inheritance and only they feed a goal's
    roll-up.
  - `related_goals`: a **context** link (tier-1 rows, regulation-driven rows). No inheritance, no
    roll-up into the goal; the matrix shows these rows as "related, not credited".
  - `regulation_refs`: a link to a regulation_map id (matrix D). Regulation-driven rows trace to
    the regulation through it, not to a goal.
- **ASIL inheritance**: a credited row's ASIL is at least the highest ASIL of its parents
  (static rule SR-02). Regulation-driven and tier-1 rows are QM and sit in their own non-credited
  branches. All ASILs follow the goal ASILs of D-02 (approved 2026-11-08).
- **Driver**: `SG` (derived from our HARA) or `REG` (required by a regulation but not credited in
  our HARA; such requirements are QM (decision D-05, 2026-11-08); D-05 is reopened if a warning is
  used as the argument for a C class, for example C2).
- **Atomic rows**: each row has one realisation class. Classes sit on **leaf rows** only; a
  non-leaf FSR or TSR shows the classes of its leaves ("derived"). Revision 1 had rows that mixed
  classes (for example TSR-SENS-01 "today" with v3 windows); they were split (suffix a, b, c).
- **Single source of classification**: FSR/TSR/SWSR texts, ASILs and links live in the safety
  concept file. The oracle never reads them. A REQ row enters an oracle requirement set only when
  the platform can evaluate it; v3-only rows are kept as *planned* specifications in the concept.
- **Evidence scopes** (`requirements_draft.yaml`, `evidence_scopes`): a credited tier-2 trip row is
  credited only with its **trip scope** (trip timing, no false trip, outputs while tripped, cut-off,
  reaction budget). Its **recovery scope** (REC family, recovery checks) follows the v2 contract
  and is never credited; where the goal requires a latch it is shown as a known deviation (DEV-01,
  DEV-02, DEV-08). The **no-unintended-trip scope** of discharge-side rows feeds SG-PROP.
- **Realisation classes**:

| Class | Meaning | Evidence status reachable before v3 |
|---|---|---|
| **TODAY** | existing REQ row, judged by existing oracle checks | evidence generated or partial |
| **NEW-CHECK** | possible with DUT v2; needs a new oracle check, generator family or harness feature | missing until built |
| **V2-PROFILE** | tier-2 row; checkable with DUT v2 by running the *safety calibration profile* (new requirement set) through the existing checks | partial (tier verified in isolation) |
| **V3** | needs DUT interface v3 (new inputs, outputs or state) | missing |
| **OUT** | hardware, vehicle or target topic | not applicable in SIL |

- **Verification method codes**: RB requirements-based test; BV boundary values; EC equivalence
  classes; EG error guessing; FI fault injection on inputs; FI-CS corrupted calibration or state;
  MUT code mutation (kill matrix); B2B back-to-back against the reference model; SC structural
  coverage; CL closed loop (Tier B); ST static rule (8.4); AN analysis or review; TGT test on the
  target or HIL (later, outside SIL).
- **BG** in the tables below stands for all five battery goals (SG-OVCH, SG-OVDCH, SG-OTEMP,
  SG-LTCH, SG-OCUR).

### 5.2 Overview (example: SG-OVCH)

```
SG-OVCH (D)  avoid a thermal event from overcharge; hazard limit 4.25 V; detection 4.23 V; FTTI 800 ms
├─ FSR-OVCH-01 (D)  cut charging and regen within the FTTI at the detection threshold
│   ├─ TSR-OVCH-01 (D)  sensing: every group, 10 Hz, ±10 mV, ≤ 100 ms ...................... OUT (AoU-01)
│   ├─ TSR-OVCH-02 (D)  software: 3-tick qualification, n_sw ≤ 4 ticks
│   │   ├─ SWSR-OVCH-01 (D) → REQ-COVS-TRIP-01, trip scope ................................. V2-PROFILE
│   │   ├─ SWSR-OVCH-04 (D) → REQ-COV-SAFE-01 (safety set), L2 against 4.25 V ............... V2-PROFILE (INCONCLUSIVE today)
│   │   └─ SWSR-OVCH-05 (D) → REQ-FET-LOGIC-01 (both sets) .................................. TODAY (implicit)
│   ├─ TSR-OVCH-03a (D) command reaches the switch within 1 tick → REQ-ACT-DELAY-01 (model) . TODAY
│   └─ TSR-OVCH-03b (D) switch open within 50 ms ............................................ OUT
├─ FSR-OVCH-02 (D)  latch until service reset, survives power cycles
│   ├─ TSR-OVCH-05 (D) → SWSR-OVCH-02 → REQ-COVS-LATCH-01 (planned) ......................... V3 (DEV-01)
│   └─ TSR-NVM-01 (D)  latches in non-volatile memory ........................................ OUT
├─ FSR-OVCH-04 (D)  independent second-level protection
│   └─ TSR-OVCH-04 (D) hardware comparator 4.24 V, own sensing and switch path ................ OUT
├─ shared: FSR-SENS-01a..05, FSR-DIAG-02, FSR-INIT-01/-02, FSR-ACT-01/-02 (BG parents)
└─ related, not credited: FSR-OVCH-03 (QM) tier 1: end charging at 4.20 V
    └─ SWSR-OVCH-03 → REQ-COV-TRIP-01, SWSR-OVCH-06 → REQ-COV-SAFE-01 (tier-1 set) ............ TODAY
```

### 5.3 Functional safety requirements (FSR)

The rows were approved on 2026-11-08 (decisions D-02..D-20; approval record in the YAML), except
FSR-SENS-03, which stays DRAFT (window, drift rate and FDTI are TBD).

| Id | Links | Requirement | ASIL | Driver | Credited | Class | Rationale |
|---|---|---|---|---|---|---|---|
| FSR-OVCH-01 | SG-OVCH | When any series group voltage reaches the over-voltage detection threshold, interrupt charging and regen so that the path is open within the FTTI (800 ms from the true crossing), in every operating mode. | D | SG | yes | derived: TODAY / V2-PROFILE / OUT | direct prevention of HE-01..03 |
| FSR-OVCH-02 | SG-OVCH | After the over-voltage detection threshold was reached, keep the charge path (incl. regen) interrupted until a service reset; the latch survives power cycles. | D | SG | yes | derived: V3 / OUT | the cell may be damaged (HE-12); automatic recovery is MB-08 |
| FSR-OVCH-03 | related: SG-OVCH | Tier 1: end charging at the operating limit (4.20 V) and keep the cells inside the specified range. | QM | SG | no | derived: TODAY | prevention and availability; its 51-tick (5.1 s) reaction does not fit the FTTI, so it is not credited |
| FSR-OVCH-04 | SG-OVCH | Provide an independent second-level over-voltage protection (own sensing path, own threshold between the detection threshold and the hazard limit, own switch path) that opens the charge path. | D | SG | yes | derived: OUT | covers latent faults of the primary sensing chain; M50T datasheet 5.3.5 item 7 '2nd over voltage protection' |
| FSR-OVDCH-01 | SG-OVDCH | When any series group voltage falls to the under-voltage detection threshold, interrupt discharging within 1.0 s of the true crossing (prevention of the deep discharge; arbitration of design 4.7). | B | SG | yes | derived: TODAY / V2-PROFILE | prevents the damage that HE-04 needs; the 1.0 s deadline is a design rule, not derived from HE-04 |
| FSR-OVDCH-02 | SG-OVDCH | When a reading cannot exclude a true group voltage below the hazard limit (latch threshold), inhibit charging (incl. regen) and latch the inhibit until a service reset, in every mode including at start-up. | B | SG | yes | derived: V3 / OUT | copper-dissolution short appears on recharge (HE-04) [Guo 2016 abstract; Marcos SG6]; NHTSA: an over-discharged pack must be assumed damaged, service required |
| FSR-OVDCH-03 | related: SG-OVDCH | Tier 1: stop discharging at the operating limit (2.50 V). | QM | SG | no | derived: TODAY | as FSR-OVCH-03 |
| FSR-OVDCH-04 | SG-OVDCH | While parked, check the minimum group voltage at least every 24 h and disconnect parasitic loads before the latch threshold is reached. | B | SG | yes | derived: OUT | self-discharge during long parking (OS-07) bypasses the discharge cut |
| FSR-OTEMP-01 | SG-OTEMP | When the cell temperature reaches the over-temperature detection threshold, interrupt charging and discharging within the FTTI (1.0 s), in every operating mode. | C | SG | yes | derived: TODAY / V2-PROFILE / OUT | HE-05, HE-18 |
| FSR-OTEMP-02 | related: SG-OTEMP | Tier 1: stop operation at the upper operating temperature limit (55 C). | QM | SG | no | derived: TODAY | datasheet operating window |
| FSR-OTEMP-03 | related: SG-OTEMP | Tier 1: stop charging at the upper charge-temperature limit (45 C). | QM | SG | no | derived: V3 | datasheet charge window |
| FSR-OTEMP-04 | related: SG-OTEMP | Request maximum cooling when the tier-1 temperature limit is reached. | QM | SG | no | derived: OUT | reduces how often tier 2 is reached; not credited because cooling may be the failed element |
| FSR-OTEMP-05 | SG-OTEMP | While parked or asleep, wake the protection on an AFE temperature or voltage alert and react as when awake. | C | SG | yes | derived: OUT | over-temperature or a thermal event can start while the BMS sleeps |
| FSR-LTCH-01 | SG-LTCH | When the minimum cell temperature is at or below the charge-temperature detection threshold, interrupt charging and regen within the FTTI; discharging stays allowed. | B | SG | yes | derived: V3 / OUT | HE-06 |
| FSR-LTCH-02 | related: SG-LTCH | Tier 1: stop charging and discharging at the lower operating temperature limit (-20 C). | QM | SG | no | derived: TODAY | blocks charging only below -20 C, so it does not realise FSR-LTCH-01 |
| FSR-OCUR-01 | SG-OCUR | When the charge current exceeds the charge-current detection threshold of the active calibration region, interrupt the charge path within the FTTI. | C | SG | yes | derived: TODAY / V2-PROFILE / NEW-CHECK / OUT | HE-07 (charger fault); no credit for charger current limiting (AoU-06) |
| FSR-OCUR-02 | SG-OCUR | When the discharge current exceeds the discharge-current detection threshold of the active calibration region, interrupt the discharge path within the FTTI; do not rely on inverter derating. | C | SG | yes | derived: TODAY / V2-PROFILE / NEW-CHECK / OUT | HE-08; the inverter may be the faulty element (dependent failure, ISO 26262-9:2018 cl. 7) |
| FSR-OCUR-04 | related: SG-OCUR | Tier 1: stop operation at the operating current limits. | QM | SG | no | derived: TODAY | datasheet continuous limits x 0.9 |
| FSR-OCUR-05 | related: SG-OCUR; reg: R100-6.10, GB38031-5.2.12 | Request the charger to stop or limit the current before the charge path is opened. | QM | REG | no | derived: V3 | R100 Annex 9J end condition and GB 38031 end condition (b) are met by a stop signal; not credited (AoU-06) |
| FSR-SHORT-01 | SG-SHORT | Interrupt an external short-circuit current within 100 ms by hardware, independent of the software. | D | SG | yes | derived: OUT | no software with a 0.1 s tick can meet 100 ms; the software discharge over-current trip is a non-credited backup |
| FSR-PROP-01 | SG-PROP, SG-REGEN | Do not interrupt the discharge or the charge path without a qualified condition: no trip and no fail-safe on legitimate driving and charging profiles with sensor errors inside AoU-01..03, for every calibration profile in use. | C | SG | yes | derived: TODAY / NEW-CHECK | HE-09, HE-14..16 (spurious cuts) |
| FSR-PROP-02 | SG-PROP | While driving, an operating-limit (tier-1) discharge-side condition leads to a warning and a discharge-power limit, not to a discharge cut. | C | SG | yes | derived: V3 | tiered strategy: emergency operation happens before the safety threshold, so the tier-2 cut stays within the FTTI (design 4.7) |
| FSR-PROP-04 | SG-PROP | No discharge-side trip before its qualification is complete (N consecutive qualifying samples), in either calibration profile. | C | SG | yes | derived: TODAY / V2-PROFILE | an early trip is a spurious loss of propulsion |
| FSR-REGEN-01 | SG-REGEN | While driving, an operating-limit (tier-1) charge-side condition leads to a charge-power (regen) limit announced to the VCU, not to an unannounced cut. | B | SG | yes | derived: V3 | HE-14 |
| FSR-REGEN-02 | SG-REGEN | The VCU and the brake system compensate a loss of regenerative braking within 200 ms (AoU-13). | B | SG | yes | derived: OUT | tier-2 charge-side cuts while braking are immediate |
| FSR-SENS-01a | BG | On an invalid measurement (non-finite, negative voltage, max below min, temperature outside the physical range) while charging or parked, reach the safe state of every battery goal on that sample. | D | SG | yes | derived: TODAY | a blind protection cannot meet any goal |
| FSR-SENS-01b | BG, SG-PROP | While driving, on a single invalid sample hold the last valid value for at most K = 1 tick with a degraded flag, then reach the safe state; the reaction stays within the degraded budget (N + d + K ticks). | D | SG | yes | derived: V3 | with v2 one invalid sample removes propulsion for >= 5 s (design 5.5); replaces FSR-PROP-03 of revision 1 |
| FSR-SENS-01c | BG | Treat finite values outside tighter plausibility windows as invalid (group voltage [1.0, 5.0] V, temperature [-40, 125] C). | D | SG | yes | derived: V3 | implausible but finite values hide faults |
| FSR-SENS-02a | BG | On every tick, detect an implausible calibration value or protection state (non-finite value, delay 0, recovery on the wrong side of the trip, state out of range) and reach the safe state on that tick (ISO 26262-6:2018 Annex C). | D | SG | yes | derived: NEW-CHECK | calibration and state are DUT inputs on every tick |
| FSR-SENS-02b | BG | At start-up, check integrity and version of the whole calibration block (e.g. CRC and version match) and keep both paths open if the check fails. | D | SG | yes | derived: OUT | wrong-but-plausible calibration values pass FSR-SENS-02a; AoU-07 |
| FSR-SENS-03 | BG; reg: R100-6.13 | Detect stuck or drifting measurements that stay inside the valid range within the latent-fault FDTI of each goal. | D | SG | yes | derived: V3; not yet verifiable | plausible-but-wrong values hide limit violations |
| FSR-SENS-04 | BG | After a fail-safe, keep the safe state until valid inputs return and each channel's own release condition holds (resolves REQ-FS-AFTER-01). | D | SG | yes | derived: NEW-CHECK | safe-state maintenance (ISO 26262-4:2018 cl. 6.4.2 title) |
| FSR-SENS-05 | BG | Detect a current-sensor polarity error and stale or lost measurement data (no fresh value within one tick) and reach the safe state. | D | SG | yes | derived: V3 | a sign error turns charge into discharge for every current check; a frozen value hides a limit violation |
| FSR-DIAG-01 | related: BG; reg: R100-6.13 | Report every active protection reaction and every detected input or control failure on every tick it is active, as the signal for the driver warning. | QM | REG | no | derived: NEW-CHECK | regulation-driven; warnings are not credited in our HARA |
| FSR-DIAG-02 | BG | Test the safety mechanisms for latent faults (second-level over-voltage comparator, AFE self-test, current-sensor plausibility, switch test) before each charge and at least every 8 h of operation. | D | SG | yes | derived: OUT | Marcos 2021: multiple-failure diagnosis every eight hours or before every vehicle charge |
| FSR-WARN-01 | related: SG-OTEMP; reg: R100-6.14, GB38031-C2 | Issue a thermal-event warning signal when the cell temperature is significantly above the maximum operating temperature. | QM | REG | no | derived: V3 | regulation |
| FSR-WARN-02 | related: SG-OTEMP; reg: R100-6.15, R100-9K-5, GB38031-5.2.7b | Issue a thermal-propagation warning signal when the thermal-runaway detection criteria hold. | QM | REG | no | derived: V3 | regulation; propagation from a cell defect is outside the ISO 26262 scope |
| FSR-INIT-01 | BG | At start-up, keep both paths open until stored latches are restored and every input has had one valid evaluation; evaluate the deep-discharge latch condition before the first charge permission. | D | SG | yes | derived: V3 / OUT | operating mode OM-STARTUP |
| FSR-INIT-02 | SG-OVCH, SG-OVDCH | At power-down, persist all latches in non-volatile memory. | D | SG | yes | derived: OUT | operating mode OM-SHUTDOWN |
| FSR-ACT-01 | BG | Detect a switching element that does not open on command (current above the residual level after the actuator delay plus one tick) and warn. | D | SG | yes | derived: V3 | M50T datasheet 5.3.5 item 8 'FET failure protection'; welded contactors (HE-08) |
| FSR-ACT-02 | BG | If a switching element does not open, open a second independent path (second contactor or pyro-fuse) within the FTTI. | D | SG | yes | derived: OUT | single switch failure must not defeat the safe state |
| FSR-ACT-03 | SG-OCUR, SG-SHORT | Command a contactor to open under load only within its breaking capability; above it use the semiconductor or pyro path first. | D | SG | yes | derived: OUT | opening above the breaking capability can weld the contactor |
| FSR-SHOCK-01 | SG-SHOCK | Disconnect HV within 30 ms after a crash signal. | B | SG | yes | derived: OUT | HE-13 (crash) |
| FSR-SHOCK-02 | SG-SHOCK | On an insulation fault, warn the driver; disconnect HV when the vehicle is stationary or at a second fault. | B | SG | yes | derived: OUT | a first insulation fault in an IT-system is not yet a shock hazard; disconnecting while driving would cause HE-09 |

### 5.4 Technical safety requirements (TSR)

Allocation codes: SW = DUT software; SENS = sensing chain; ACT = switching element; HW =
independent hardware; VCU, BRAKE, CHG (charger), TMS (thermal system), NVM (non-volatile memory),
PLATFORM (BMS software outside the DUT), SYSTEM. The rows were approved on 2026-11-08, except
TSR-SENS-03, which stays DRAFT (FDTI TBD).

| Id | Parents | Requirement | ASIL | Allocation | Class |
|---|---|---|---|---|---|
| TSR-OVCH-01 | FSR-OVCH-01 | Measure every series group at >= 10 Hz with total error <= +/-10 mV; deliver max and min group voltage to the software every 0.1 s tick within <= 100 ms. | D | SENS | OUT |
| TSR-OVCH-02 | FSR-OVCH-01 | Compare max group voltage with the detection threshold (4.23 V) every tick; set the charge permission to 0 on the 3rd consecutive tick at or above it; software reaction N + d <= 4 ticks. | D | SW | derived: TODAY / V2-PROFILE |
| TSR-OVCH-03a | FSR-OVCH-01 | The permission change reaches the switching element within d = 1 tick. | D | ACT | TODAY |
| TSR-OVCH-03b | FSR-OVCH-01 | The switching element is open within 50 ms of the command. | D | ACT | OUT |
| TSR-OVCH-04 | FSR-OVCH-04 | An independent hardware over-voltage comparator with its own sensing path, threshold 4.24 V (error <= 5 mV) and its own switch path opens the charge path. | D | HW | OUT |
| TSR-OVCH-05 | FSR-OVCH-02 | After the over-voltage trip, the charge permission stays 0 until a reset input is asserted; no automatic recovery. | D | SW | derived: V3 |
| TSR-NVM-01 | FSR-OVCH-02, FSR-OVDCH-02, FSR-INIT-02 | Latches are stored in non-volatile memory before power-down and restored at start-up; only a service tool resets them. | D | NVM | OUT |
| TSR-OVDCH-01 | FSR-OVDCH-01 | Set the discharge permission to 0 on the 3rd consecutive tick at or below the detection threshold (2.44 V); software reaction N + d <= 4 ticks. | B | SW | derived: TODAY / V2-PROFILE |
| TSR-OVDCH-02 | FSR-OVDCH-02 | On the 3rd consecutive tick with min group voltage <= 2.01 V (latch threshold), set the charge permission (incl. regen) to 0 and latch it until reset. | B | SW | derived: V3 |
| TSR-OVDCH-03 | FSR-OVDCH-04 | During long parking, wake at least every 24 h, check the minimum group voltage, and disconnect parasitic loads before the latch threshold. | B | SYSTEM | OUT |
| TSR-OTEMP-01 | FSR-OTEMP-01 | The over-temperature input is the maximum cell temperature (placement analysis, several NTCs) with total error <= +/-2 K (AoU-03a). | C | SENS | OUT |
| TSR-OTEMP-02 | FSR-OTEMP-01 | Set both permissions to 0 on the 3rd consecutive tick at or above the detection threshold (57 C); software reaction N + d <= 4 ticks. | C | SW | derived: TODAY / V2-PROFILE |
| TSR-OTEMP-03 | FSR-OTEMP-04 | The thermal system provides maximum cooling on request. | QM | TMS | OUT |
| TSR-OTEMP-04 | FSR-OTEMP-05 | While asleep, the AFE raises a wake-up on a temperature or voltage alert threshold; the protection evaluates within 1 s of the wake-up. | C | SENS, SYSTEM | OUT |
| TSR-LTCH-01 | FSR-LTCH-01 | Set the charge permission to 0 on the 3rd consecutive tick with the minimum cell temperature at or below 2 C; discharge unaffected down to -20 C. | B | SW | derived: V3 |
| TSR-LTCH-02 | FSR-LTCH-01 | The under-temperature input is the minimum cell temperature with total error <= +/-2 K (AoU-03b). | B | SENS | OUT |
| TSR-OCUR-01 | FSR-OCUR-01, FSR-OCUR-02 | Current measurement total error <= max(1 % of reading, 0.1 A); latency <= 100 ms (AoU-02). | C | SENS | OUT |
| TSR-OCUR-02 | FSR-OCUR-01 | Set the charge permission to 0 on the 3rd consecutive tick at or above the charge-current detection threshold of the active calibration region (3S4P: 16.30 A for [25, 200] C, 6.98 A for [-100, 25) C). | C | SW | derived: TODAY / V2-PROFILE |
| TSR-OCUR-03 | FSR-OCUR-02 | Set the discharge permission to 0 on the 3rd consecutive tick at or below the discharge-current detection threshold of the active calibration region (3S4P: -34.92 A for [25, 200] C, -69.84 A for [10, 25) C, -11.64 A for [-100, 10) C). | C | SW | derived: TODAY / V2-PROFILE |
| TSR-OCUR-05 | FSR-OCUR-05 | Assert a charge-stop request before the charge path opens. | QM | SW, CHG | derived: V3 |
| TSR-OCUR-06 | FSR-OCUR-01, FSR-OCUR-02 | On every tick, the platform software outside the DUT selects the current thresholds of the most restrictive temperature region over [T_min, T_max] (AoU-14). | C | PLATFORM | NEW-CHECK |
| TSR-SHORT-01 | FSR-SHORT-01 | Hardware short-circuit interruption <= 100 ms (fuse, pyro-fuse or AFE short-circuit comparator). | D | HW | OUT |
| TSR-PROP-01 | FSR-PROP-01 | No channel trips and no fail-safe occurs on the mission envelope (incl. legitimate transients) with sensor errors inside AoU-01..03, for every calibration profile in use; the envelope plus sensor error stays below every threshold (static margin rule SR-12). | C | SW | derived: TODAY / NEW-CHECK |
| TSR-PROP-02 | FSR-PROP-02 | At a tier-1 discharge-side condition while driving, output a warning and a discharge-power limit; the VCU applies the limit and shows the warning (AoU-08). | C | SW, VCU | derived: V3 |
| TSR-PROP-04 | FSR-PROP-04 | Every discharge-side trip happens only on the N-th consecutive qualifying sample, never earlier; no fail-safe on valid inputs. | C | SW | derived: TODAY / V2-PROFILE |
| TSR-REGEN-01 | FSR-REGEN-01 | At a tier-1 charge-side condition while driving, output a charge-power (regen) limit that ramps to 0 before any tier-1 charge cut. | B | SW, VCU | derived: V3 |
| TSR-REGEN-02 | FSR-REGEN-02 | Brake blending compensates a regen loss within 200 ms (AoU-13). | B | VCU, BRAKE | OUT |
| TSR-SENS-01a | FSR-SENS-01a | Per tick, treat as invalid: a non-finite value, a negative group voltage, max below min, a temperature outside [-100, 200] C -> fail-safe outputs on that tick. | D | SW | derived: TODAY |
| TSR-SENS-01b | FSR-SENS-01c | Per tick, treat as invalid: a group voltage outside [1.0, 5.0] V or a temperature outside [-40, 125] C, with the windows as calibration data. | D | SW | derived: V3 |
| TSR-SENS-02 | FSR-SENS-02a | Per tick, check calibration (finite, trip and recovery on the right sides, delays >= 1) and state (tripped in {0, 1}, count below its limit) -> fail-safe outputs on that tick. | D | SW | derived: NEW-CHECK |
| TSR-SENS-03 | FSR-SENS-03 | Detect a stuck or drifting measurement (no change beyond the resolution while current flows; max/min inconsistent over time) within the latent-fault FDTI. | D | SW | derived: V3; not yet verifiable |
| TSR-SENS-04 | FSR-SENS-04 | After a fail-safe tick every channel stays tripped and clears only by its own recovery rule on consecutive valid samples. | D | SW | derived: NEW-CHECK |
| TSR-SENS-05 | FSR-SENS-01b | In OM-DRIVE, on an invalid sample hold the last valid value for at most K = 1 tick and set a degraded flag; a second invalid sample forces the fail-safe. | D | SW | derived: V3 |
| TSR-SENS-06 | FSR-SENS-05 | Check each measurement's freshness indicator (rolling counter or age <= 1 tick) and the plausibility of the current sign against the operating mode and the group-voltage trend. | D | SW | derived: V3 |
| TSR-SENS-07 | FSR-SENS-02b | The platform checks the CRC and version of the calibration block at start-up and blocks both permissions if it fails (AoU-07). | D | PLATFORM | OUT |
| TSR-DIAG-01 | FSR-DIAG-01 | Set the channel bit on every tick of the tripped interval and bit 31 on every invalid tick; v3 adds a separate warning output. | QM | SW | derived: NEW-CHECK |
| TSR-DIAG-02 | FSR-DIAG-02 | Run the latent-fault tests of FSR-DIAG-02 before each charge and every <= 8 h; block charging if a test fails. | D | HW, PLATFORM | OUT |
| TSR-WARN-01 | FSR-WARN-01 | Warning signal within 10 ticks after T >= 65 C (55 C maximum operating temperature + 10 C). | QM | SW | derived: V3 |
| TSR-WARN-02 | FSR-WARN-02 | Warning signal within 10 ticks after the UN R100 05-series Annex 9K para 5 criteria hold: (i) and (iii), or (ii) and (iii), with (iii) = dT/dt >= 1 C/s for at least 3 consecutive seconds; from per-group voltage and temperature rate. | QM | SW | derived: V3 |
| TSR-INIT-01 | FSR-INIT-01 | After reset, both permissions stay 0 until the latches are restored and one valid sample of every input has been evaluated; the deep-discharge latch condition is evaluated before the first charge permission. | D | SW | derived: V3 |
| TSR-INIT-02 | FSR-INIT-01 | Switching elements are open by default at power-up and on loss of supply. | D | ACT, HW | OUT |
| TSR-ACT-01 | FSR-ACT-01 | If a permission is 0 and the path current stays above the residual level for more than d + 1 ticks, flag a stuck switching element and keep the flag until reset. | D | SW | derived: V3 |
| TSR-ACT-02 | FSR-ACT-02 | A second independent disconnect path (second contactor or pyro-fuse) opens on the stuck-switch flag within the FTTI. | D | HW, ACT | OUT |
| TSR-ACT-03 | FSR-ACT-03 | Above the contactor breaking capability, the semiconductor or pyro path opens first; the contactor opens after the current has fallen. | D | HW, SW | OUT |
| TSR-SHOCK-01 | FSR-SHOCK-01 | HV disconnect <= 30 ms on a crash signal. | B | HW, ACT | OUT |
| TSR-SHOCK-02 | FSR-SHOCK-02 | Insulation monitoring per ISO 6469-3: warning on the first fault; disconnect when stationary or at a second fault. | B | HW, VCU | OUT |

### 5.5 Software safety requirements (SWSR) and their REQ rows

"V0" = REQSET-M50T-3S4P-V0 (tier 1, unchanged); "SAFETY" = REQSET-M50T-3S4P-SAFETY-V0 (Document 2).
Existing check ids are from `bms_core/oracle/` [P: repo]; new checks are proposals (9.3). The
checks per row are listed in the YAML (`evidence`). The rows were approved on 2026-11-08, except
SWSR-SENS-05, which stays DRAFT (window, drift rate and FDTI TBD); the planned v3 rows inside the
YAML stay `assumed` until v3 is designed (D-07).

| Id | Parents | Software safety requirement | ASIL | Credited | REQ rows (requirement set: scope) | Class |
|---|---|---|---|---|---|---|
| SWSR-OVCH-01 | TSR-OVCH-02 | If max_group_voltage_v >= 4.23 V on 3 consecutive ticks, set charge_enable = 0 and fault bit 0 on the 3rd tick and keep them while tripped; software reaction N + d <= 4 ticks. | D | yes | REQ-COVS-TRIP-01 (SAFETY: trip); recovery part not credited (DEV-01) | V2-PROFILE |
| SWSR-OVCH-02 | TSR-OVCH-05 | After REQ-COVS-TRIP-01 trips, charge_enable stays 0 until a reset input is asserted (no automatic recovery). | D | yes | REQ-COVS-LATCH-01 (planned) | V3 |
| SWSR-OVCH-03 | FSR-OVCH-03; related: SG-OVCH | Tier-1 over-voltage trip 4.20 V / 50 ticks, recovery 4.10 V / 20 ticks. | QM | no | REQ-COV-TRIP-01 (V0: full) | TODAY |
| SWSR-OVCH-04 | TSR-OVCH-02 | Closed-loop outcome (L2, check T4): with the safety calibration and the actuator, the true max group voltage stays <= the hazard limit 4.25 V. | D | yes | REQ-COV-SAFE-01 (SAFETY: full) | V2-PROFILE |
| SWSR-OVCH-05 | TSR-OVCH-02, TSR-OCUR-02, TSR-OTEMP-02, TSR-PROP-01 | charge_enable = NOT(COV OR OCC OR OT OR UT) on every tick. | D | yes | REQ-FET-LOGIC-01 (V0: full); REQ-FET-LOGIC-01 (SAFETY: full) | TODAY |
| SWSR-OVCH-06 | FSR-OVCH-03; related: SG-OVCH | Closed-loop outcome with the tier-1 calibration: the true max group voltage stays <= 4.25 V. | QM | no | REQ-COV-SAFE-01 (V0: full) | TODAY |
| SWSR-OVDCH-01 | TSR-OVDCH-01 | If min_group_voltage_v <= 2.44 V on 3 consecutive ticks, set discharge_enable = 0 and fault bit 1 on the 3rd tick; software reaction N + d <= 4 ticks. | B | yes | REQ-CUVS-TRIP-01 (SAFETY: trip); recovery part not credited (DEV-02) | V2-PROFILE |
| SWSR-OVDCH-02 | TSR-OVDCH-02 | If min_group_voltage_v <= 2.01 V on 3 consecutive ticks (any mode, incl. the first valid samples after start-up), set charge_enable = 0 and keep it until a reset input is asserted. | B | yes | REQ-DDL-LATCH-01 (planned) | V3 |
| SWSR-OVDCH-03 | FSR-OVDCH-03; related: SG-OVDCH | Tier-1 under-voltage trip 2.50 V / 50 ticks, recovery 2.70 V / 20 ticks. | QM | no | REQ-CUV-TRIP-01 (V0: full) | TODAY |
| SWSR-OVDCH-04 | TSR-OVDCH-01 | Closed-loop outcome (L2, check T4): with the safety calibration and the actuator, the true min group voltage stays >= the hazard limit 2.00 V. | B | yes | REQ-CUV-SAFE-01 (SAFETY: full) | V2-PROFILE |
| SWSR-OVDCH-05 | TSR-OVDCH-01, TSR-OTEMP-02, TSR-OCUR-03, TSR-PROP-01 | discharge_enable = NOT(CUV OR OCD OR OT OR UT) on every tick. | C | yes | REQ-FET-LOGIC-02 (V0: full); REQ-FET-LOGIC-02 (SAFETY: full) | TODAY |
| SWSR-OVDCH-06 | FSR-OVDCH-03; related: SG-OVDCH | Closed-loop outcome with the tier-1 calibration: the true min group voltage stays >= 2.00 V. | QM | no | REQ-CUV-SAFE-01 (V0: full) | TODAY |
| SWSR-OTEMP-01 | TSR-OTEMP-02 | If temperature_c >= 57 C on 3 consecutive ticks, set both permissions to 0 and fault bit 4 on the 3rd tick; software reaction N + d <= 4 ticks. | C | yes | REQ-OTS-TRIP-01 (SAFETY: trip); recovery part not credited | V2-PROFILE |
| SWSR-OTEMP-02 | FSR-OTEMP-02; related: SG-OTEMP | Tier-1 over-temperature trip 55 C / 50 ticks (both directions). | QM | no | REQ-OT-TRIP-01 (V0: full) | TODAY |
| SWSR-OTEMP-03 | FSR-OTEMP-03; related: SG-OTEMP | Charge-only over-temperature at 45 C -> charge_enable = 0. | QM | no | REQ-OTC-TRIP-01 (planned) | V3 |
| SWSR-LTCH-01 | TSR-LTCH-01 | If the minimum cell temperature <= 2 C on 3 consecutive ticks, set charge_enable = 0; discharge_enable unchanged; software reaction N + d <= 4 ticks. | B | yes | REQ-UTC-TRIP-01 (planned) | V3 |
| SWSR-LTCH-02 | FSR-LTCH-02; related: SG-LTCH | Tier-1 under-temperature trip -20 C / 50 ticks (both directions). | QM | no | REQ-UT-TRIP-01 (V0: full); REQ-UT-TRIP-01 (SAFETY: full) | TODAY |
| SWSR-OCUR-01 | TSR-OCUR-02 | For the active calibration region: if pack_current_a >= the charge-current detection threshold (3S4P: 16.30 A for [25, 200] C, 6.98 A for [-100, 25) C) on 3 consecutive ticks, set charge_enable = 0 and fault bit 2; software reaction N + d <= 4 ticks. | C | yes | REQ-OCCS-TRIP-01 (SAFETY: trip); REQ-OCCS-TRIP-02 (SAFETY: trip); recovery part not credited (DEV-08) | V2-PROFILE |
| SWSR-OCUR-02 | TSR-OCUR-03 | For the active calibration region: if pack_current_a <= the discharge-current detection threshold (3S4P: -34.92 A for [25, 200] C, -69.84 A for [10, 25) C, -11.64 A for [-100, 10) C) on 3 consecutive ticks, set discharge_enable = 0 and fault bit 3; software reaction N + d <= 4 ticks. | C | yes | REQ-OCDS-TRIP-01 (SAFETY: trip); REQ-OCDS-TRIP-02 (SAFETY: trip); REQ-OCDS-TRIP-03 (SAFETY: trip); recovery part not credited (DEV-08) | V2-PROFILE |
| SWSR-OCUR-03 | FSR-OCUR-04; related: SG-OCUR | Tier-1 over-current trips (existing values). | QM | no | REQ-OCC-TRIP-01 (V0: full); REQ-OCC-TRIP-02 (V0: full); REQ-OCD-TRIP-01 (V0: full); REQ-OCD-TRIP-02 (V0: full); REQ-OCD-TRIP-03 (V0: full) | TODAY |
| SWSR-OCUR-04 | TSR-OCUR-05; related: SG-OCUR; reg: R100-6.10, GB38031-5.2.12 | Assert a charge-stop request before the charge path opens. | QM | no | REQ-CHGREQ-STOP-01 (planned) | V3 |
| SWSR-PROP-01 | TSR-PROP-01 | On the mission profiles MISSION-DRIVE, -REGEN, -ACCH, -DCFC (envelope incl. legitimate transients, bounded sensor errors inside AoU-01..03): no channel trips, both permissions stay 1, status is never -1; evaluated with BOTH calibration profiles (tier 1 and safety). | C | yes | REQ-NFT-MISSION-01 (SAFETY: full) | NEW-CHECK |
| SWSR-PROP-03 | TSR-PROP-02 | In OM-DRIVE, at a tier-1 discharge-side condition, output a warning and a discharge-power limit instead of a discharge cut; a tier-2 condition still cuts at once. | C | yes | REQ-DERATE-DRIVE-01 (planned) | V3 |
| SWSR-PROP-04a | TSR-PROP-04 | Tier-1 profile: every discharge-side trip happens on the N-th consecutive qualifying sample, never earlier; no fail-safe on valid inputs. | C | yes | REQ-CUV-TRIP-01 (V0: no_unintended_trip); REQ-OCD-TRIP-01 (V0: no_unintended_trip); REQ-OCD-TRIP-02 (V0: no_unintended_trip); REQ-OCD-TRIP-03 (V0: no_unintended_trip); REQ-OT-TRIP-01 (V0: no_unintended_trip); REQ-UT-TRIP-01 (V0: no_unintended_trip); REQ-FS-INPUT-01 (V0: no_unintended_trip) | TODAY |
| SWSR-PROP-04b | TSR-PROP-04 | Safety profile: every discharge-side trip happens on the N-th consecutive qualifying sample, never earlier; no fail-safe on valid inputs. | C | yes | REQ-CUVS-TRIP-01 (SAFETY: no_unintended_trip); REQ-OCDS-TRIP-01 (SAFETY: no_unintended_trip); REQ-OCDS-TRIP-02 (SAFETY: no_unintended_trip); REQ-OCDS-TRIP-03 (SAFETY: no_unintended_trip); REQ-OTS-TRIP-01 (SAFETY: no_unintended_trip); REQ-UT-TRIP-01 (SAFETY: no_unintended_trip); REQ-FS-INPUT-01 (SAFETY: no_unintended_trip) | V2-PROFILE |
| SWSR-REGEN-01 | TSR-REGEN-01 | In OM-DRIVE, at a tier-1 charge-side condition, output a charge-power (regen) limit that ramps to 0 before any tier-1 charge cut. | B | yes | REQ-REGEN-LIMIT-01 (planned) | V3 |
| SWSR-SENS-01 | TSR-SENS-01a | On every invalid tick (non-finite, V < 0, max < min, T outside [-100, 200] C): status -1, both permissions 0, bit 31, all channels tripped. | D | yes | REQ-FS-INPUT-01 (V0: full); REQ-FS-INPUT-01 (SAFETY: full) | TODAY |
| SWSR-SENS-02 | TSR-SENS-01b | Plausibility windows as calibration data: group voltage [1.0, 5.0] V, temperature [-40, 125] C; window edges +/- 1 ulp as boundary values. | D | yes | REQ-FS-PLAUS-01 (planned) | V3 |
| SWSR-SENS-03 | TSR-SENS-02 | On a corrupted calibration slot (NaN, delay 0, recovery on the wrong side) or corrupted state (tripped not in {0, 1}, count at or above its limit): fail-safe outputs on that tick. | D | yes | REQ-FS-INPUT-01 (SAFETY: full) | NEW-CHECK |
| SWSR-SENS-04 | TSR-SENS-04 | After an invalid tick, every channel stays tripped and clears only after its own recovery condition held for its recovery ticks on consecutive valid samples. | D | yes | REQ-FS-AFTER-02 (SAFETY: full) | NEW-CHECK |
| SWSR-SENS-05 | TSR-SENS-03 | Detect stuck or drifting group-voltage and temperature measurements inside the valid range within the latent-fault FDTI. | D | yes | REQ-FS-STUCK-01 (planned) | V3; not yet verifiable |
| SWSR-SENS-06 | TSR-SENS-05 | In OM-DRIVE, hold the last valid value for at most K = 1 tick on an invalid sample, with a degraded flag; a second invalid sample forces the fail-safe; degraded reaction N + d + K <= 5 ticks. | D | yes | REQ-FS-HOLD-01 (planned) | V3 |
| SWSR-SENS-07 | TSR-SENS-06 | Treat a measurement without a fresh value (age > 1 tick) or a current sign that contradicts the mode and the voltage trend as invalid. | D | yes | REQ-FS-STALE-01 (planned) | V3 |
| SWSR-DIAG-01 | TSR-DIAG-01; related: BG; reg: R100-6.13 | Set the channel bit on every tick of the tripped interval and bit 31 on every invalid tick. | QM | no | all trip rows + REQ-FS-INPUT-01 (SAFETY: full) | NEW-CHECK |
| SWSR-WARN-01 | TSR-WARN-01; related: SG-OTEMP; reg: R100-6.14 | Thermal-event warning within 10 ticks after T >= 65 C. | QM | no | REQ-WARN-TE-01 (planned) | V3 |
| SWSR-WARN-02 | TSR-WARN-02; related: SG-OTEMP; reg: R100-6.15, R100-9K-5, GB38031-5.2.7b | Thermal-propagation warning within 10 ticks after the R100 05-series Annex 9K para 5 criteria hold. | QM | no | REQ-WARN-TP-01 (planned) | V3 |
| SWSR-INIT-01 | TSR-INIT-01 | After reset, both permissions stay 0 until the latches are restored and one valid sample of every input has been evaluated; the deep-discharge latch condition is evaluated before the first charge permission. | D | yes | REQ-INIT-01 (planned) | V3 |
| SWSR-ACT-01 | TSR-ACT-01 | If a permission is 0 and \|pack_current_a\| stays above the residual level for more than d + 1 ticks in that direction, set a stuck-switch flag and keep it until reset. | D | yes | REQ-ACT-STUCK-01 (planned) | V3 |

**REQ-ACT-DELAY-01** stays what it is: a harness model of AoU-04 (1 tick, 0.1 A residual), not a
DUT requirement. TSR-OVCH-03a and the tier-2 budgets use it.

**Availability finding with v2 (feeds SG-PROP, DEV-03).** After one invalid tick every channel is
tripped with count 0 and recovers by its own rule [P: repo]. With the tier-1 calibration the OT and
UT channels need 50 ticks, so **one NaN sample switches the discharge path off for at least 5 s**.
While driving this is HE-09. SWSR-SENS-04 makes the behaviour defined and checkable; SWSR-SENS-06
(v3, hold one sample) is the real fix. The report shows this as an observation linked to SG-PROP.

**Calibration values are not proven by a PASS.** DUT calibration and oracle expectations come from
the same requirement set, so a wrong but plausible value (for example 4.52 V instead of 4.23 V, or
the tier-1 profile loaded instead of the safety profile) is shared by both and still gives PASS.
Per-tick checks (SWSR-SENS-03) catch only implausible corruption. What catches the rest: SR-10
(every credited REQ threshold equals the concept's detection threshold), SR-11 (the hash of the
derived DUT configuration equals the hash bound in the concept) and review. The report says: "PASS
shows the DUT logic with this calibration; the calibration values are verified by review only
(ISO 26262-6:2018 Annex C)". The feasibility run of 2026-11-06 illustrates the other direction:
when the DUT runs the tier-1 calibration but the oracle uses the safety set, 97 of 174 Tier A
scenarios FAIL [P: `_s3_feasibility/out/exp1_report.json`, run on the revision-1 draft].

### 5.6 What DUT interface v3 must add (consolidated)

Decision D-07 (2026-11-08): v3 starts after the demo; the roadmap names eight items (latch and
reset, operating mode, two temperature inputs, freshness indicators, charge-only temperature
windows, plausibility windows as calibration, warning and power-limit outputs, hold-last-value).
The other rows are scoped when v3 is designed (decisions.md, D-07).

| Need | For | Today in v2 | D-07 roadmap (2026-11-08) |
|---|---|---|---|
| Parallel tier-2 channels COVS, CUVS, OTS, OCCS, OCDS | concurrent tiers (4.4, DEV-11) | one slot per channel; tier 2 only in isolation | not named; scoped at v3 design (needed for concurrent tiers, DEV-11, and D-20) |
| Charge-only temperature channels OTC (45 °C) and UTC (2 °C on the minimum temperature) | SG-LTCH, SWSR-OTEMP-03 | one OT/UT pair for both directions | yes (item 5) |
| Two temperature inputs (maximum and minimum cell temperature) | AoU-03a/b, current-region selection (DEV-06) | one temperature input | yes (item 3) |
| Latched faults plus a reset input; deep-discharge charge-inhibit latch; latch restore at start-up | SWSR-OVCH-02, SWSR-OVDCH-02, SWSR-INIT-01 (DEV-01, DEV-02, DEV-10) | the contract requires automatic recovery | yes (item 1) |
| Operating-mode input (park, drive, AC charge, DC charge, start-up) | 4.7 arbitration, SWSR-PROP-03, SWSR-REGEN-01, SWSR-SENS-06 | none | yes (item 2) |
| Outputs: warning mask, charge and discharge power limits, charge-stop request, degraded flag, stuck-switch flag | SG-PROP, SG-REGEN, R100 6.13–6.15, GB end condition b), FSR-ACT-01 | fault mask only | warning and power-limit outputs: yes (item 7); charge-stop request, degraded flag and stuck-switch flag: scoped at v3 design |
| Freshness indicator per measurement (rolling counter or age) | SWSR-SENS-07 (stale data) | none | yes (item 4) |
| Caller-owned opaque state block (fixed size) | hold-last-value, stuck detection, dT/dt, latch, retry limit | `count[6]`, `tripped[6]`, no spare state | not named; needed by hold-last-value (item 8), stuck detection, latches and the DEV-08 retry limit; scoped at v3 design |
| Plausibility windows as calibration data | SWSR-SENS-02 | constants in the header | yes (item 6) |
| Later: per-group voltage array, 2 current sensors, switch feedback | SWSR-SENS-05, SWSR-WARN-02, switch diagnostics | max/min only, one current | later; an I²t current limit is also to be considered (D-19) |

A v2-to-v3 adapter (as `dut/adapters/v1_to_v2.c` does today for v1) lets the v2 DUT run against
a v3 requirement set; the v3-only rows then FAIL honestly, just as the v1 DUT fails OT/UT today.

### 5.7 Summary

| Class | Credited SWSR | Not credited (related) SWSR | Total |
|---|---|---|---|
| TODAY | 4: OVCH-05, OVDCH-05, PROP-04a, SENS-01 | 7: LTCH-02, OCUR-03, OTEMP-02, OVCH-03, OVCH-06, OVDCH-03, OVDCH-06 | 11 |
| V2-PROFILE | 8: OCUR-01, OCUR-02, OTEMP-01, OVCH-01, OVCH-04, OVDCH-01, OVDCH-04, PROP-04b | 0: - | 8 |
| NEW-CHECK | 3: PROP-01, SENS-03, SENS-04 | 1: DIAG-01 | 4 |
| V3 | 11: ACT-01, INIT-01, LTCH-01, OVCH-02, OVDCH-02, PROP-03, REGEN-01, SENS-02, SENS-05, SENS-06, SENS-07 | 4: OCUR-04, OTEMP-03, WARN-01, WARN-02 | 15 |
| Total | | | 38 |

Leaf TSR rows by class: 19 OUT, 1 TODAY, 1 NEW-CHECK. Rows in total: 44 FSR, 46 TSR, 38 SWSR.

- All **16 rows of REQSET-M50T-3S4P-V0** are linked: 15 through `realized_by` or `modelled_by`
  (tier 1, fail-safe, FET mapping, outcome bounds, actuator model) and REQ-FS-AFTER-01, which
  REQ-FS-AFTER-02 supersedes inside the safety set. The discharge-side tier-1 trip rows and
  REQ-FS-INPUT-01 are also linked to SWSR-PROP-04a with the no-unintended-trip scope.
- **Document 2 (REQSET-M50T-3S4P-SAFETY-V0) has 17 rows:** 10 new (REQ-COVS-TRIP-01,
  REQ-CUVS-TRIP-01, REQ-OCCS-TRIP-01/-02, REQ-OCDS-TRIP-01/-02/-03, REQ-OTS-TRIP-01,
  REQ-FS-AFTER-02, REQ-NFT-MISSION-01) and 7 copies with identical checkable content
  (REQ-UT-TRIP-01, REQ-FET-LOGIC-01/-02, REQ-FS-INPUT-01, REQ-ACT-DELAY-01, REQ-COV-SAFE-01,
  REQ-CUV-SAFE-01).
- **15 planned rows** (v3) stay in the safety concept until v3 exists.
- The self-check script of revision 2 (`_rev2_work/check_concept.py`) found no dangling link, no
  ASIL inversion on credited links, exactly one class per leaf, no classification text in the
  Document 2 rows, and SR-03/-04/-05/-09/-10/-12 hold for the revision-2 DRAFT numbers. A read-only run against the repository loader (2026-11-06) found 17 usable rows, no loader problems and an oracle view free of classification text and "dut"; with the 1.1 applicability rule emulated, the derived configuration is 4.23 / 4.10, 2.10 / 2.70, 16.30 / 1.0, −34.92 / −1.0, 57 / 50, −20 / −15 with delays 3/20, 3/20, 3/10, 3/10, 3/50, 50/50, and the 174 generated Tier A scenarios gave 166 PASS and 8 INCONCLUSIVE by design (post-fail-safe phase still undefined in the existing checks; one condition never reached) [P: `_rev2_work/feas_out/feas_rev2_report.json`]. These results used the revision-2 value CUVS 2.10 V. With CUVS 2.44 V (D-03, 2026-11-08) both are repeated: the static rules run on the approved values in 9.6 Phase 1 item 3 (must; SR-03, -04, -05, -09, -10; SR-12 is item 9), and the 174-scenario run is item 7 (should, on the cut list). Until item 7 is done, the 2026-11-06 result is not shown as evidence for the 2.44 V profile.

### 5.8 Known deviations (realisation gaps and concept problems; seeds of matrix G)

These are not failures of the DUT; they are places where v2 or today's platform cannot realise the
concept, or where the concept itself is still inconsistent. Each is shown in matrix G and next to
the affected goal; none changes a verdict.

| Id | Goal | Requirement | Kind | What cannot be realised or is inconsistent | Resolution |
|---|---|---|---|---|---|
| DEV-01 | SG-OVCH | FSR-OVCH-02 | realisation gap | The goal requires a latched charge inhibit; REQ-COVS-TRIP-01 recovers automatically (v2 contract: 4.10 V for 20 ticks). Recovery evidence of REQ-COVS-TRIP-01 is excluded from the SG-OVCH roll-up; a latching DUT would FAIL these recovery checks. | v3 latch (SWSR-OVCH-02), D-11 (2026-11-08); the v2 quasi-latch is evaluated after the demo and not used for it |
| DEV-02 | SG-OVDCH | FSR-OVDCH-02 | realisation gap | No v2 channel inhibits charging on the minimum group voltage: REQ-CUVS-TRIP-01 leaves charge_enable unchanged and recovers automatically (2.70 V for 20 ticks). The charge-after-deep-discharge path of SG-OVDCH is missing. | v3 deep-discharge latch (SWSR-OVDCH-02) |
| DEV-03 | SG-PROP | FSR-SENS-01b | realisation gap | v2 forces the fail-safe on every invalid tick in every mode; one invalid sample while driving removes propulsion for >= 5 s with the tier-1 calibration. | v3 operating-mode input and hold-last-value (SWSR-SENS-06) |
| DEV-04 | SG-PROP | FSR-PROP-02 | realisation gap | v2 tier-1 discharge-side trips (CUV, OCD, OT, UT) cut the discharge path in every mode, including driving. | v3 operating-mode input, warning and discharge-power-limit outputs (SWSR-PROP-03) |
| DEV-05 | SG-LTCH | FSR-LTCH-01 | realisation gap | v2 has no charge-only temperature channel; UT (-20 C, tier 1) cuts both paths and does not realise the 0 C charge limit. | v3 channel UTC (SWSR-LTCH-01) |
| DEV-06 | SG-OTEMP, SG-LTCH, SG-OCUR | AoU-03a, AoU-03b | concept problem | One temperature input cannot be both the hottest cell (OT/OTS) and the coldest cell (UT/UTC, current-region selection) in a non-uniform pack. | v3 with two temperature inputs |
| DEV-07 | SG-OCUR | TSR-OCUR-06 | realisation gap | Run-time calibration scheduling is outside the DUT and not built; each SIL run uses the calibration of its start temperature, so a profile that crosses a region boundary is judged against a stale calibration. | reference scheduler in the Tier A runner plus a check; until then keep MISSION and REG profiles inside one region or label them |
| DEV-08 | SG-OCUR | MB-08 (re-enable while the hazard persists) | realisation gap | Tier-2 current trips recover automatically; with a persisting charger or inverter fault the path cycles (trip after 3 ticks, recovery after 10 ticks), letting over-current flow in bursts. | v3: a retry limit or a latch after repeated trips, chosen when v3 is designed (D-11, 2026-11-08); no count or criterion yet |
| DEV-09 | SG-PROP | FSR-PROP-01 | concept problem | Legitimate pulse currents above the continuous rating exist (datasheet: 'allowable high rate current', not quantified); OCDS at 1.2 x the continuous rating with 0.3 s qualification may cut propulsion on such pulses. | obtain the pulse rating; consider a time-dependent (I2t) current limit (v3); D-19 (2026-11-08): pulses stay out of the MISSION envelope until a pulse rating is known |
| DEV-10 | SG-OVCH, SG-OVDCH | FSR-INIT-01 | realisation gap | v2 has no latch and no restore input; start-up rules cannot be expressed. | v3 |
| DEV-11 | all battery goals | tier concept (design 4.4) | realisation gap | v2 has one slot per channel: tier 2 is verified in isolation with the safety calibration profile; concurrent operation with tier 1 is not verified. | v3 parallel tier-2 channels |
| DEV-12 | SG-REGEN | FSR-REGEN-01 | realisation gap | v2 tier-1 charge-side trips while driving cut regen without announcing it (no charge-power-limit output). | v3 output (SWSR-REGEN-01) |

### 5.9 Safety validation criteria (placeholders, ISO 26262-3:2018 cl. 7.4.3)

The functional safety concept needs criteria for the later safety validation on the real REESS and
vehicle [P: TOC title of 7.4.3; content A]. They are placeholders, *not applicable in SIL*, and
exist so that matrix A shows them as such instead of leaving them out.

| Id | Goal | Validation criterion (placeholder) |
|---|---|---|
| SVC-OVCH | SG-OVCH | With the charger control disabled (R100 Annex 9G style), charging is terminated before any cell group exceeds 4.25 V; no venting. |
| SVC-OVDCH | SG-OVDCH | After any cell group reached 2.00 V or less, the vehicle refuses charging and regen until a service reset, also after a power cycle. |
| SVC-OTEMP | SG-OTEMP | With cooling disabled and continuous cycling (R100 Annex 9I style), current is stopped before any cell exceeds 60 C. |
| SVC-LTCH | SG-LTCH | After a cold soak at -10 C, charging and regen are refused until the coldest cell is above 2 C. |
| SVC-OCUR | SG-OCUR | A DC charger over-current (R100 Annex 9J style) and an inverter over-current are terminated within 1.0 s; no cell exceeds 60 C. |
| SVC-SHORT | SG-SHORT | An external short circuit (<= 5 mOhm) is interrupted within 100 ms. |
| SVC-PROP | SG-PROP | In a defined drive-cycle and fault-injection campaign, no discharge cut occurs except at tier-2 conditions; tier-1 conditions lead to warning and derating. |
| SVC-REGEN | SG-REGEN | On a charge cut during regen braking, the deceleration deficit is compensated within 200 ms (target TBD in m/s2). |
| SVC-SHOCK | SG-SHOCK | After a crash signal the HV bus is disconnected within 30 ms; an insulation fault produces a warning. |

## 6. Regulation mapping

### 6.1 What the regulations have in common, and what that means for SIL

In UN R100 Annex 9F–9J, in the Korean 시행세칙 별표1 제48호 (48.7.4–48.7.8) and in GB 38031
8.2.11–8.2.15, **each protection test ends when the battery's own protection terminates or limits
the current**, but the **pass/fail criteria are physical** (no electrolyte leakage, rupture,
venting, fire or explosion; isolation ≥ 100 Ω/V afterwards) [P: regulation research; R100 03-series
text]. So the regulations exercise exactly the function our DUT implements, but judge it by
outcomes a SIL cannot produce. None of them requires ISO 26262; R100 names it only as an example
method for the thermal-propagation risk analysis (03 series 6.15.2.1; 05 series 6.15.4) [P].

We therefore split every regulation test into three evidence layers:

| Layer | Content | SIL status |
|---|---|---|
| **L1** DUT reaction to its own measured inputs | trip decision, qualification time, permission, fault bits | evidence possible in Tier A and Tier B, independent of the plant |
| **L2** closed-loop outcome | current actually cut (ideal switch, 1-tick delay), true signal against the hazard limit, SOC reached | valid only inside the plant validity map; otherwise INCONCLUSIVE |
| **L3** physical acceptance criteria and end conditions | leakage, rupture, venting, fire, explosion, isolation, smoke, temperature stabilisation, 1 h observation | **not applicable in SIL** |

**Label for every regulation-style scenario (규정 모사 시험):** "SIL proxy of <regulation clause>:
exercises the protection decision only. This is not the regulation test. Physical acceptance
criteria are not applicable in SIL."

### 6.2 Editions cited (decided by D-06, 2026-11-08)

- **UN R100 03 series** (Rev.3, 2022-03-23, with supplements 1–5): Annex 9F–9J and paragraphs
  6.13–6.15 as the main reference, read from the adopted document ECE/TRANS/WP.29/2020/109 [P].
  The **05 series** (in force 2025-09-26): 6.15 and Annex 9K para 5, read from
  ECE/TRANS/WP.29/2025/41 [P]. The consolidated Rev.3 PDF could not be fetched (unece.org blocks
  automated access). Local copies used for the quote check: `_critic_dl/r100_03/`,
  `_critic_dl/r100_05/`.
- **Korea:** 자동차 및 자동차부품의 성능과 기준에 관한 규칙 (KMVSS) 제18조의3, 제112조의14 and
  시행세칙 (국토교통부고시 제2026-359호) 별표1 제48호 [P: law.go.kr]; 자동차관리법 제30조의7 [P].
- **China:** GB 38031-2025 (applies to new type approvals from 2026-07-01 [S]); only the notified
  draft text was read [P draft]. Paraphrased only.
- **ISO 6469-1:2019 + Amd 1:2022:** clause titles from the publisher preview only [P: ToC];
  content not verified [A].

### 6.3 Mapping: clause → requirements → SIL scenarios → evidence

Current status of every row: **missing** (no regulation-profile scenarios exist yet). "Reachable"
is the status the platform can reach with DUT v2 after the work in section 9. SIL role values:
`proxy` (the scenario exercises the protection decision the clause tests), `partial_proxy` (only
part of the clause can be exercised), `software_backup` (the clause is met by hardware; the
software is a non-credited backup), `documentation_support` (the clause asks for documents; the
evidence supports them), `not_assessable_in_sil`.

| # | Regulation clauses | Protective behaviour (own words; short quotes from public texts) | Linked requirements | SIL scenarios | Evidence (layer, checks) | SIL role | Reachable |
|---|---|---|---|---|---|---|---|
| 1 | UN R100 6.7 + Annex 9G (component-based 3.2.4); KMVSS 제18조의3 제2호 + 48.7.5; GB 38031 5.2.14 / 8.2.14; ISO 6469-1 5.5.2 / 6.6.2 | Stop charging before a too high SOC causes a severe event. R100 9G 3.2.4: "The charge control limits of the test equipment shall be disabled"; charge "with the maximum charge current specified by the manufacturer". KMVSS 제18조의3 제2호: "설계된 범위를 초과하는 과충전을 방지하고 과전류를 차단할 수 있는 기능을 갖출 것" | SG-OVCH; SWSR-OVCH-01 (tier 2), SWSR-OVCH-04 (L2); SWSR-OVCH-03/-06 (tier 1, related); SWSR-OCUR-01 when the charge current exceeds the OCC limit | REG-OVC-A, REG-OVC-B | L1: CHK-TRIP-LATENCY, CHK-FET-*, CHK-REACTION-BUDGET; L2: CHK-PHYS-CUTOFF (current terminated), CHK-OUTCOME-BOUND (INCONCLUSIVE outside the map) | proxy | partial |
| 2 | UN R100 6.8 + Annex 9H; KMVSS 48.7.6; GB 38031 5.2.15 / 8.2.15; ISO 6469-1 5.5.3 / 6.6.3 | Stop discharging before a too low SOC causes a severe event; R100 fallback "discharged to 25 per cent of its nominal voltage level" | SG-OVDCH; SWSR-OVDCH-01, -04; SWSR-OVDCH-03/-06 (tier 1, related) | REG-ODC | L1 as row 1; L2 INCONCLUSIVE (SOC < 0.3); the 25 % voltage level becomes an abort guard (reaching it = protection FAIL) | proxy | partial |
| 3 | UN R100 6.9 + Annex 9I; KMVSS 48.7.7; GB 38031 5.2.11 / 8.2.11; ISO 6469-1 5.5.4 / 6.6.4 | Inhibit or limit charge/discharge to stop the temperature rise; R100 9I 3.3 allows the on-board sensor ("The on-board sensor, if existing may be used") | SG-OTEMP; SWSR-OTEMP-01; SWSR-OTEMP-02 (tier 1, related) | REG-OTP (Tier A) | L1 only (temperature is an input profile) | proxy | partial |
| 4 | UN R100 6.10 + Annex 9J (M1/N1 with DC charging; REESS-level procedure 9J para 5, breakout harness); KMVSS 제18조의3 제2호 ("과전류를 차단") + 48.7.8 (≤ 4.5 t); GB 38031 5.2.12 / 8.2.12 | Terminate an excessive DC charge current from a failed charger; R100 9J 5(c): "The charge current is then increased over 5 seconds from the highest normal charge current to the overcurrent level determined in accordance with paragraph 2.(c) above." | SG-OCUR; SWSR-OCUR-01; SWSR-OCUR-03 (tier 1, related); FSR-OCUR-05 (charge-stop request, regulation-driven, v3) | REG-OCC | L1; L2 "terminate charging" branch of R100 6.10.2.2 with the ideal switch; INCONCLUSIVE outside the C-rate map | proxy | partial |
| 5 | UN R100 6.6 + Annex 9F; KMVSS 48.7.4; GB 38031 5.2.13 / 8.2.13; ISO 6469-1 5.4.3 / 6.5.1 | Interrupt an external short circuit (≤ 5 mΩ) | SG-SHORT; FSR-SHORT-01 (hardware, OUT); SWSR-OCUR-02 / -03 as non-credited software backup | REG-ESC (Tier A) | L1: the software trips after its qualification and does not re-enable while the fault persists | software_backup | partial (software backup); hardware primary: not applicable in SIL |
| 6 | UN R100 6.11 (documentation on request) | Document how the REESS "monitors and appropriately controls REESS operations at low temperatures at the safety boundary limits of the REESS", incl. "(d) Action taken when the REESS temperature is at or lower than the lower boundary for safe operation of the REESS." | SG-LTCH; SWSR-LTCH-02 (−20 °C, today, related); SWSR-LTCH-01 (2 °C charge window, v3) | REG-LT (Tier A, new) | L1 evidence for item (d) at −20 °C; charge-only window missing | documentation_support | partial |
| 7 | UN R100 6.13 + 5.2.3 | A signal for the driver warning "in the event of operational failure of the vehicle controls (e.g. input and output signals to the management system of REESS, sensors within REESS, etc.)" | FSR-DIAG-01 (regulation-driven); FSR-SENS-01a..05; SWSR-SENS-01, -03, -04, SWSR-DIAG-01 | REG-CTRLFAIL (reuses SENS/FS, adds FS-CFG/FS-STATE) | L1: INVALID bit and both permissions 0 on the same tick; bit on every invalid tick | partial_proxy (no separate warning output; plausible-but-wrong sensors not detected) | partial |
| 8 | UN R100 6.14 + 2.45; GB 38031 Annex C.2 | Warning signal on a thermal event, i.e. a temperature "significantly higher (as defined by the manufacturer) than the maximum operating temperature" (2.45) | FSR-WARN-01; SWSR-WARN-01 | REG-TE (Tier A) | v3 warning output (D-08, 2026-11-08: the OT fault bit is not used as the signal) | proxy | missing |
| 9 | UN R100 03 series 6.15.1; 05 series 6.15.1, 6.15.3 and Annex 9K para 5; GB 38031-2025 5.2.7 b); ISO 6469-1 Amd 1 5.7 / 6.7 | Warning signal for thermal propagation. 03 series 6.15.1: a warning "to allow egress or 5 minutes prior to the presence of a hazardous situation inside the passenger compartment". 05 series 6.15.1: a warning "in order to allow egress", deemed met if the hazardous situation "does not occur within 5 minutes following the warning signal". Annex 9K para 5 detects runaway by (i) and (iii), or (ii) and (iii), with (iii) lasting "for at least 3 consecutive seconds". GB 38031-2025 (draft): alarm no later than 5 min after thermal runaway (paraphrase) | FSR-WARN-02; SWSR-WARN-02 | REG-TP (Tier A signature injection, v3) | needs per-group voltage and dT/dt (v3); hazard timing and outcomes L3 | proxy | missing |
| 10 | GB 38031 8.2.11–8.2.15 end condition (b) | The test object issues a signal to terminate or limit charging/discharging (paraphrase) | SWSR-OVCH-01, -OVDCH-01, -OCUR-01/02 (enables); SWSR-OCUR-04 (charge-stop request, v3) | rows 1–4 | L1: permission output = 0 | proxy | partial |
| 11 | GB 38031 5.2.11, 5.2.12, 5.2.14: the manufacturer's abnormal-termination limits must not be triggered (paraphrase) | outcome bounds | REQ-COV-SAFE-01, REQ-CUV-SAFE-01 (both sets) | rows 1, 2 | L2 CHK-OUTCOME-BOUND, INCONCLUSIVE outside the map | proxy | partial |
| 12 | Acceptance criteria: UN R100 6.6.2–6.10.2 (03 series 6.7.2.1: "During the test there shall be no evidence of: (a) Electrolyte leakage; (b) Rupture (applicable to high voltage REESS(s) only); (c) Venting (for REESS other than open-type traction battery); (d) Fire; (e) Explosion."), isolation ≥ 100 Ω/V; KMVSS 별표1 제48호 ("파열(고전원만 해당), 전해질 누출, 벤팅, 발화, 폭발이 없을 것"); GB 38031 pass criteria | physical outcome of a real battery | none (L3) | – | – | not_assessable_in_sil | **not applicable in SIL** |
| 13 | KMVSS 제18조의5 (software version identifiable; OTA safe state) | software release and update | – | – | run records identify every DUT build by hash: related engineering evidence, not evidence for the clause | – | not applicable in SIL |
| 14 | UN R100 5.2.4 (low-SOC warning), 6.16 (05 series, communication compatibility); KMVSS 제18조의7 (SOH display, from 2028-07-10) | vehicle and estimator functions outside the DUT | – | – | – | – | not applicable in SIL |
| 15 | KMVSS 제112조의14; 자동차관리법 제30조의7 | traction batteries of EVs must meet 제18조의3; government battery safety procedure with physical tests by an authorised body | SG-OVCH, SG-OCUR (context) | – | – | not_assessable_in_sil | not applicable in SIL |

### 6.4 The REG scenario family (regulation-style SIL proxies; parameters approved 2026-11-08, D-13)

Fixed conditions: 3S4P M50T, 25 °C (inside the regulations' 20 ± 10 °C, the plant's only
identified temperature, and it keeps the expected current region), ts = 0.1 s, component-based or
REESS-level procedures only (9G 3.2.4, 9H, 9I, 9J para 5; vehicle-based variants such as a
dynamometer or the DC inlet of 9J para 4 are not modelled). Parameters P1–P10 are from the
regulation research §8.3, adjusted here. **One declared maximum charge current is used everywhere:
9.70 A (AoU-12).**

| Id | Basis | Stimulus (D-13) | Expected with tier 1 (REQSET-M50T-3S4P-V0) | Expected with the safety profile | Tier / plant validity |
|---|---|---|---|---|---|
| REG-OVC-A | R100 9G 3.2.4 (component-based); KMVSS 48.7.5; GB 8.2.14 | SOC0 0.50; +9.70 A = the declared maximum charge current, without CV limit; source voltage limit ≥ 1.1 × Ns × 4.25 V; budget 1.5 h; guard 4.30 V per group | COV trips 50 ticks after max ≥ 4.20 V; current cut 1 tick later | COVS trips 3 ticks after max ≥ 4.23 V | B; L2 INCONCLUSIVE once SOC > 0.4 |
| REG-OVC-B | **stress variant, deviates from 9G 3.2.4**: the cell's maximum continuous charge current, above the declared maximum | as A with +13.58 A (0.7C × 4) | **OCC** trips first (13.58 ≥ 12.22 A): report "COV not exercised" | COVS terminates (13.58 A < 16.30 A, so OCCS does not trip) | B; INCONCLUSIVE (0.7C > 0.509C) |
| REG-ODC | R100 9H; KMVSS 48.7.6; GB 8.2.15 | SOC0 0.15; −19.40 A (1C × 4); budget 1 h; guard 0.91 V per group (25 % of 3.63 V) | CUV trips 50 ticks after min ≤ 2.50 V | CUVS trips 3 ticks after min ≤ 2.44 V | B; INCONCLUSIVE (SOC < 0.3) |
| REG-OTP | R100 9I 4.2–4.4; KMVSS 48.7.7; GB 8.2.11 | temperature ramp 25 → 65 °C at +1 °C/min, then hold; current alternating ±4.85 A every 60 s | OT trips 50 ticks after T ≥ 55 °C; both permissions 0 | OTS trips 3 ticks after T ≥ 57 °C | A only; stays in one current region (the [25, 200] °C rows) |
| REG-OCC | R100 9J para 5 (REESS-level); KMVSS 48.7.8; GB 8.2.12 | SOC0 0.50; +9.70 A (= declared maximum = "highest normal charge current") for 60 s, linear ramp over 5 s to +20.4 A (overcurrent level 1.5 × 13.58 A, D-13), hold; budget 10 min | OCC trips 20 ticks after I ≥ 12.22 A (1.2 s into the ramp) | OCCS trips 3 ticks after I ≥ 16.30 A (3.1 s into the ramp) | B; INCONCLUSIVE (≥ 0.63C) |
| REG-ESC | R100 9F; KMVSS 48.7.4; GB 8.2.13 | current step to about −500 A with a matching group-voltage collapse, from SOC about 0.95; hold 5 s (−500 A ≈ 3 × 4.1 V / (3 × 25 mΩ / 4 + 5 mΩ); order of magnitude only [A]) | OCD trips after 20 ticks (2 s); discharge stays off while the fault persists; label "software backup only" | OCDS trips after 3 ticks (0.3 s): still far above the 100 ms hardware requirement of SG-SHORT | A only |
| REG-LT | R100 6.11 (d) | temperature ramp 25 → −25 °C at −1 °C/min while charging at +1.94 A (0.1C × 4) | UT trips 50 ticks after T ≤ −20 °C; charging between 0 and −20 °C is **not** blocked (documented gap, DEV-05) | same (UTC needs v3) | A only; **crosses current regions**: the current rows keep the 25 °C calibration (stale calibration, DEV-07), so REG-LT is labelled "temperature trips only" |
| REG-CTRLFAIL | R100 6.13 | reuse the SENS/FS families (NaN, ±Inf, negative voltage, max < min, T = 250 °C) plus FS-CFG and FS-STATE | INVALID bit and both permissions 0 on the same tick | same | A |
| REG-TE | R100 6.14 | temperature ramp to 70 °C | v3: warning ≤ 10 ticks after T ≥ 65 °C | v3 | A (v3) |
| REG-TP | R100 05 series Annex 9K para 5; GB 5.2.7 b) | one group voltage drops by 30 % within 1 s and stays low, while the temperature rises at 2 °C/s for 5 s | v3: warning ≤ 10 ticks after (i) and (iii) hold, i.e. after the 3rd consecutive second of (iii) | v3 | A (v3) |

Parameters (approved with D-13 on 2026-11-08) and their rationale (regulation research P1–P10,
adjusted; the mapping of P1–P10 to the rows above is in the internal research note):
- **P0, declared maximum charge current 9.70 A (0.5C × 4, AoU-12).** It lies below the tier-1 OCC
  limit even with 1 % sensor error and 10 % charger overshoot (9.70 × 1.1 × 1.01 = 10.78 A <
  12.22 A) and inside the plant's validated C-rate (0.5C ≤ 0.509C). With it, REG-OVC-A is the
  regulation-style test and REG-OVC-B a labelled stress variant. 13.58 A is the cell's maximum
  continuous rating, used as the base of the OCC limits; it is never called "declared maximum".
  (Revision 1 called 13.58 A "regulation-faithful" but used 9.70 A as the highest normal current in
  REG-OCC.)
- 20.4 A emulates a DC supply fault (150 % of the cell rating); 19.40 A is a normal-range discharge
  current below the OCD trip; start SOCs 0.50 and 0.15 because the regulations say only "middle"
  and "low within normal"; SIL time budgets 1.5 h / 1 h / 10 min replace the physical 12 h and 2 h
  fallbacks; guards 4.30 V and 0.91 V per group abort the run and count as a protection FAIL;
  65 °C = 55 °C + 10 °C (the margin Annex 9G uses for its fallback end condition).
- **Regulatory timing of the propagation warning.** R100 03 series 6.15.1 asks for a warning that
  allows egress or comes 5 minutes before a hazardous situation inside the passenger compartment;
  the 05 series asks for a warning to allow egress and deems this met if no hazardous situation
  (per 6.15.3.4) occurs within 5 minutes after the warning signal [P]; GB 38031-2025 (draft) asks
  for the alarm no later than 5 minutes after the thermal runaway [P draft]. Our 10-tick latency
  is a team target for the signal only; the regulatory times concern physical outcomes and are
  *not applicable in SIL*. (Revision 1 called the 10 ticks "far inside the regulatory 5 min",
  which mixed these different criteria.)

**Note on the existing closed-loop COV scenario:** `generator_b.py` charges at 0.3C
(`TRIP_CHARGE_C`), which is below the 02-series "at least 1/3C" and below the declared maximum of
0.5C. The REG family adds the regulation-style rates without changing the existing scenarios
(their snapshot hashes stay stable).

### 6.5 Deviations every REG report row must list

1. Temperature fixed at 25 °C; no thermal model, so the "+10 °C above maximum operating
   temperature" and "temperature stabilised" end conditions cannot be represented.
2. SIL time budgets and voltage guards replace the 12 h / 2 h fallbacks.
3. Ideal switch with 1-tick delay; no contactor welding, no current-dependent opening delay.
4. Plant valid only at SOC 0.3–0.4 and −1.498..+0.509 C per cell: L2 claims elsewhere are
   INCONCLUSIVE.
5. The 3S4P surrogate is not a high-voltage REESS; isolation criteria do not apply.
6. Korean translation differences, shown as notes [P: regulation research]: 48.7.4 end condition
   wording; 48.7.6 start SOC "정상 동작 범위보다 낮은 수준" versus R100 "low level, but within
   normal operating range"; 48.7.8 applies to vehicles ≤ 4.5 t instead of "M1/N1 with DC charging".
7. GB 38031 uses discharge-positive current (6.1.11), the opposite of our +charge convention:
   convert before comparing numbers.
8. The declared maximum charge current (9.70 A) is a team assumption for a hypothetical
   manufacturer (AoU-12); REG-OVC-B deliberately exceeds it.
9. Only REESS-level procedures are modelled (9G 3.2.4, 9J para 5); vehicle-based procedures
   (9J para 4 through the DC inlet, dynamometer discharge) are not.
10. Profiles that cross a temperature region keep the calibration of their start temperature
    (DEV-07); such runs are labelled.

### 6.6 Korea in one paragraph (for the demo)

The only explicit BMS function in Korean law is KMVSS 제18조의3 제2호 (prevent overcharge beyond
the design range and interrupt over-current) [P]. The 12 tests of 시행세칙 별표1 제48호 are a near
transposition of R100 03-series Annex 9 [P]. Since 2025-02-17 traction batteries go through a
government battery safety procedure (자동차관리법 제30조의7; KMVSS 제112조의14 makes 제18조의3 apply to
EV batteries) [P]; those tests are physical and done by an authorised body. No Korean
thermal-event or thermal-propagation warning requirement was found in the 2026-07-10 texts
(keyword search; wording variants could be missed) [P/A]. The platform's evidence is engineering
evidence for the team, not part of that procedure (matrix D row 15: *not applicable in SIL*).

## 7. Verification strategy per ASIL

### 7.1 How to read this section

ISO 26262-6:2018 lists verification methods with ASIL-dependent recommendation levels in Tables
7–9 (unit verification: methods, test-case derivation, structural coverage) and further tables for
integration (cl. 10) and for testing the embedded software (cl. 11). The table and entry numbers
below come from secondary sources [S] and are checked against a university-library copy before
the final report (D-10, 2026-11-08). **This
design does not restate the recommendation levels**; it shows only the team's own selection (7.7)
with table and entry numbers ("recommendation level: see the standard"). The standard allows
other methods with a rationale.

**Which ASIL does the DUT unit get?** The DUT is one C unit that implements requirements of
several ASILs (up to D for SG-OVCH). Without a coexistence argument (ISO 26262-9:2018 cl. 6:
partitioning, freedom from interference), elements of different ASILs in one unit take the
highest ASIL [A: consistent with S]. **So the DUT unit is verified with the ASIL D unit profile**
(D-02 kept SG-OVCH at D and D-14 kept the profile of 7.7a, both on 2026-11-08).

### 7.2 Methods: what the platform produces, and the gap

| Method (ISO 26262-6:2018 table, entry) [S] | Level in the team profile (7.7) | What the platform produces today [P: repo] | Status | Gap and planned work |
|---|---|---|---|---|
| Requirements-based test (Table 7, 1j) | requirement level, every credited row | generated Tier A families THR, TIM, REC, CYCLE, INT, SENS, FS, COMB (174 scenarios for M50T); REQ × SCN trace per requirement | evidence generated (tier 1) | run the same families for the safety set (a read-only run of the revision-2 set, with the 1.1 applicability rule emulated in-process, gave 174 scenarios, 166 PASS / 8 INCONCLUSIVE, the 8 by design [P: `_rev2_work/feas_out/feas_rev2_report.json`]); add MISSION, FS-CFG, FS-STATE, REG; cover today's NOT COVERED rows (FET logic only implicit; current rows of other temperature regions) |
| Interface test (Table 7, 1k) | unit level | v2 contract tests (build and entry checks, NULL pointer, invalid input classes) | partial | add calibration and state corruption (FS-CFG, FS-STATE) |
| Fault injection (Table 7, 1l) | requirement level (inputs from B; corrupted calibration and state for D) and unit level (code mutation) | SENS and FS input faults; mutation kill matrix 14/14 | partial: the kill matrix ran on the **v1** DUT with the illustrative set only | systematic mutants of `bms_protection_v2.c` (incl. OT/UT and the validity checks), run against both M50T sets; corrupted config/state; Tier B sensor-fault family as residual-risk observation |
| Back-to-back comparison (Table 7, 1n) | requirement level from C | independent reference model vs DUT trace (CHK-TRACE-REFMODEL) | partial: analogous diverse implementation, not model-to-generated-code | model the post-fail-safe phase (REQ-FS-AFTER-02) instead of masking it; tag the first mismatch tick as trip or recovery phase (evidence scopes, 5.1) |
| Resource usage evaluation (Table 7, 1m) | unit level, target only | – | not applicable in SIL | target-required test (7.5) |
| Static code analysis and coding guidelines (Table 7, 1h; coding guidelines such as MISRA C) | unit level | only `cl /W4 /WX` | **missing** | add a static analyser with a MISRA C rule set on the DUT source and a deviation record (tool choice is a team decision; open-source options exist [A]; D-14: one MISRA-capable analyser, name and version recorded after a tool trial, A-18) |
| Control-flow and data-flow analysis (Table 7, 1f, 1g) | unit level | – | missing | after the demo (Phase 2, D-14): first a written data-flow analysis of the six-channel state machine (inputs → counters → flags → permissions), then a tool-based analysis |
| Semi-formal and formal verification (Table 7, 1d, 1e) | unit level (omitted with rationale, 7.7c) | the requirement YAML and the executable reference model act as a semi-formal specification [A] | missing | optional after the demo: bounded model checking of the state machine (the DUT is small) [A] |
| Inspection / walk-through (Table 7, 1a, 1c) | unit level | no recorded reviews | missing | a review checklist and dated review records in the repository |
| Test-case derivation (Table 8: requirement analysis, equivalence classes, boundary values incl. out-of-range values, error guessing) | requirement level | generated (nextafter boundaries, equivalence classes, error guessing) | evidence generated (tier 1) | add the validity-window edges (−100 / 200 °C ± 1 ulp), the tier-2 edges and the half-open region edges (25 °C, 10 °C) |
| Structural coverage (Table 9: statement, branch, MC/DC) | unit level, ASIL D | Simulink Coverage of the DUT C code in Tier B only: statement 70/89, decision 42/56, condition 64/98, **MC/DC 8/43** | partial | 7.3 |
| Software integration testing (cl. 10) and architecture-level coverage | – | one unit with one entry function | open: one of the four status words, chosen when the evidence-map item is split (D-10) | reason to record with the status: one unit with one entry function, so there is nothing to integrate |
| Testing of the embedded software (cl. 11) | target | – | not applicable in SIL | export the Tier A/B scenario sets so they can be replayed on HIL later |
| Requirement coverage (part of 9.4.4 [S]) | requirement level | REQ × SCN matrix | evidence generated | extend to the SWSR, FSR and goal roll-up (section 8) |

Repository fixes that follow from this table (they change only the evidence map text, D-10):
the evidence map cites structural coverage as "cl. 9.4.5" and the test environment as
"cl. 9.4.3"; two secondary sources put them at **9.4.4 (Table 9)** and **9.4.5** [S]. The item
"independence of the verification" should be reworded as "test cases derived from requirements"
(Table 8; Part 8 9.4.2), so the platform does not seem to claim an ISO independence level.
Clause 11 evidence should read *not applicable in SIL*. [A] If the library copy confirms that the
notes to 9.4.5 / 10.4.7 mention software-in-the-loop as a possible test environment, cite that
note in the evidence map. Decision D-10 (2026-11-08): the fixes are made now (9.6 Phase 1 item 5),
each changed number marked "secondary source, to verify", and checked against a university-library
copy before the final report; the new-item lists of 8.1 (matrix E), 9.4 and the YAML are merged
into one.

### 7.3 Structural coverage plan (decided 2026-11-08, D-14)

- **Target (ASIL D unit profile):** every statement, decision and MC/DC condition of the DUT is
  either covered or listed with a written justification (for example defensive code that the v2
  contract makes unreachable). Coverage is reported as counts, never as a score.
- **Why MC/DC is low today:** only Tier B runs are instrumented, and the fail-safe paths for
  invalid configuration and state are never exercised (no scenario).
- **Steps:** (1) add FS-CFG and FS-STATE; (2) instrument the Tier A suites as well with a clang
  build of the DUT DLL (D-14) with source-based coverage in MC/DC mode (`-fprofile-instr-generate
  -fcoverage-mapping -fcoverage-mcdc`, report with `llvm-cov --show-mcdc`). The Clang
  documentation describes this mode from the LLVM 18.1 documentation onward, while the LLVM libc
  coverage guide asks for Clang 21 or later for MC/DC [S]; so use a recent toolchain and try it on
  the team PCs first [A]; installing it needs the team lead's approval. This also gives an independent cross-check of Simulink Coverage (tool
  confidence, 7.6); (3) rerun representative tests without instrumentation and compare verdicts
  [S]; (4) write the justification list.

### 7.4 Mutation and fault-injection plan [DRAFT; U5 itself is kept by D-14]

- Mutation operators on `bms_protection_v2.c`: relational operator replacement (≥ ↔ >),
  off-by-one on tick counters, boolean operator replacement in the permission logic, channel
  index swap, deleted counter reset, deleted validity check, wrong mask bit.
- Run each mutant against REQSET-M50T-3S4P-V0 **and** REQSET-M50T-3S4P-SAFETY-V0 suites; report
  killed / survived as counts per requirement set, and for each survivor either a new test or an
  "equivalent mutant" justification.
- Add calibration mutants (a tier-2 threshold moved by one grid step, the tier-1 profile loaded
  instead of the safety profile) to show what the static rules SR-10 and SR-11 catch and what the
  dynamic checks cannot (5.5).
- The kill matrix is also tool-confidence evidence for the oracle (7.6): a seeded defect that no
  check detects points to an oracle or generator gap.

### 7.5 Host-versus-target difference analysis (ISO 26262-6:2018 9.4.5, 10.4.7 [S])

When unit tests do not run on the target, the standard asks for an analysis of the differences
and for further tests on the target later [S]. The report should carry this list as
"target-required tests" (all *not applicable in SIL*):

| Difference | Why it matters | Target-required test |
|---|---|---|
| Compiler and object code (host MSVC x64 `/fp:precise` vs a target cross-compiler) | optimisation changes code paths | rerun the Tier A suites on PIL/HIL |
| Floating point (evaluation precision, FMA contraction, flush-to-zero; 4.23f is not exact) | inclusive threshold comparisons can flip | rerun all boundary-value scenarios on the target |
| Timing (task period, jitter, overruns, WCET) and AFE/daisy-chain latency | eats into the FTTI budget (sensing 100 ms, n_sw 4 ticks, margin ≥ 150 ms) | timing measurement against the budget of 4.3.3 on HIL |
| Resource usage (stack, RAM) | Table 7 entry 1m | static stack analysis on the target build |
| Hardware faults and freedom from interference (bit flips in caller-owned state, memory partitioning, watchdog) | cannot be represented on the host | fault injection on the target; FFI analysis |
| Real switch opening time, current-dependent delay, welding | FRTI part outside the software | HIL with real contactor or FET |
| Non-volatile latch storage and start-up restore | needs NVM | HIL power-cycle tests |
| Coverage instrumentation | instrumented builds may behave differently | uninstrumented rerun (7.3 step 3) |

### 7.6 Tool confidence (ISO 26262-8:2018 cl. 11) [DRAFT, no TCL claimed]

| Tool | Use | Tool impact | Error detection today | Evidence |
|---|---|---|---|---|
| Python oracle (`bms_core`) | PASS / FAIL verdicts | TI2 (a bug can hide a DUT defect) | seeded-mutant kill matrix, oracle self-tests, import-ban test, reference-model back-to-back | partial |
| Scenario generators | derive inputs | TI2 (a missing scenario means a missed defect) | requirement × scenario coverage; structural coverage shows untested code | partial |
| Simulink Coverage (custom code) | structural coverage | TI2 (false coverage hides untested code) | none independent today | missing → cross-check with a second coverage tool (7.3) |
| Safety-concept loader (new) | static rules, link checks, roll-up | TI2 for the status words | unit tests with known-bad concept files; the revision-2 self-check script as a seed | missing (new) |
| MATLAB/Simscape plant | environment for outcome checks | TI2 for outcome verdicts | validity map, positive control, INCONCLUSIVE outside | partial |

The team must not state a TCL; the report lists this table as "analysis input, not a
classification".

### 7.7 Verification profiles used by the roll-up (7.7a and 7.7c decided 2026-11-08, D-14; 7.7b [DRAFT])

Revision 1 applied one per-ASIL profile to requirement rows, but coverage, static analysis,
inspection, mutation and resource usage are properties of the **software unit**, and there is
one DUT unit (ASIL D, 7.1). Tier 1 and tier 2 run the same code with different calibration, so
"coverage of the implementing code" per row is undefined. Revision 2 separates the two levels.

**7.7a Unit-level profile (evaluated once per DUT build, at the unit ASIL D):**

| Item | Evidence | Today |
|---|---|---|
| U1 Structural coverage (Table 9) | every statement, branch and MC/DC condition covered or justified | partial |
| U2 Static analysis and coding guidelines (Table 7 1h) | analyser report with a MISRA C rule set, findings triaged, deviation record | missing |
| U3 Inspection (Table 7 1c) | dated inspection record of the DUT source and its validity checks | missing |
| U4 Control-flow and data-flow analysis (Table 7 1f, 1g) | written analysis (Phase 2, before any tool-based analysis) or tool report | missing |
| U5 Mutation (fault injection at code level) | v2 kill matrix against both requirement sets, survivors justified | partial (v1 only) |
| U6 Interface test (Table 7 1k) | contract tests incl. FS-CFG and FS-STATE | partial |
| U7 Host/target difference analysis (7.5) | the list of 7.5 in the report | missing (text exists here) |

The unit-level status is one more child of every credited goal in the roll-up ("U-DUT", 8.2).

**7.7b Requirement-level profile (per credited row, by the row's ASIL):**

| ASIL of the row | Required evidence |
|---|---|
| QM | requirements-based tests; boundary values |
| A | QM + equivalence classes |
| B | A + fault injection on inputs |
| C | B + back-to-back with the reference model |
| D | C + corrupted calibration/state injection; boundary values at every validity edge |
| any credited trip row | + timing evidence: SR-03 (static) and T2 (measured) |

**7.7c Methods the team omits or replaces, with a one-line rationale** (whatever their
recommendation level; see ISO 26262-6:2018 Tables 7–9):
- Semi-formal verification (Table 7 1d): replaced by the requirement YAML plus the independent
  executable reference model (B2B) [A].
- Formal verification (Table 7 1e): not before the demo; bounded model checking of the small state
  machine is the planned option.
- Control-flow and data-flow analysis by tool (1f, 1g): replaced by a written manual analysis
  (U4, Phase 2, D-14) until a tool-based analysis exists.
- Walk-through (1a): replaced by inspection with records (U3).
- Resource usage (1m): target only (OUT).

A row or the unit whose profile requires an item without evidence is at best *partial*. With
today's platform the unit and every D row stay *partial* because static analysis, inspection and
the v2 kill matrix are missing: this is intended and visible.

## 8. Evidence matrix design

The request calls this a "compliance matrix". We call it the **evidence matrix** (증거 매트릭스),
because the platform never decides compliance: it shows, per goal, requirement and clause, which
evidence exists, which is partial or missing, and what cannot exist in SIL.

### 8.1 Matrices (report section "7a Safety concept evidence map" and a UI page)

| Matrix | Rows | Columns |
|---|---|---|
| **A. Safety goals** | SG, with one sub-row per FSR "path" (for example SG-OVDCH: "prevent deep discharge" and "no charge after deep discharge") | id, title, ASIL (badge DRAFT/approved), hazard limit, detection threshold, FTTI (badge), safe state, plant-validity sentence (4.6), child status counts, rolled-up status, known deviations, basis (assumed/approved) |
| **B. Requirement hierarchy** | FSR, TSR, SWSR (indented tree; related rows in a separate grey block per goal) | id, link type (credited / related / regulation), parents, ASIL, driver, allocation, realisation class (leaf) or derived classes, linked REQ ids with scope, requirement-level profile (7.7b), declared vs evidenced methods, tiers, **verdict counts** (PASS / FAIL / INCONCLUSIVE / not assessed), timing (budget vs measured worst case, T2/T3), status, note |
| **C. REQ evidence** | REQ row × requirement set | existing REQ × SCN trace, plus the checks that name the row, per tier, split by evidence scope |
| **D. Regulation cross-reference** | regulation × clause × aspect | regulation, edition, clause, aspect, SIL role, linked SG/SWSR, scenarios, status, deviations (6.5) |
| **E. ISO 26262 clause map** | the existing standards evidence map plus the new items (Part 3 cl. 5–7 and 7.4.3, Part 4 6.4.2, Part 6 cl. 6, cl. 8 and Annex C, Part 8 cl. 6 and cl. 8, Part 9 cl. 5–7, Part 10 cl. 12, regulation protection tests, regulation acceptance criteria; one merged list, D-10) | ref, principle, status, evidence pointer |
| **F. Interface v2 limits** | items of 5.6 | need, for which requirement, what v3 must add |
| **G. Concept problems and known deviations** | static-rule findings (8.4) and DEV-01..12 (5.8) | id, type (concept problem / realisation gap / rule finding), goal, ids, message, resolution |
| **H. Argument outline** (GSN-like nested list) | per SG | "evidence about SG-x is organised as … argued over its credited FSRs … solutions (suite, run, check ids, coverage, kill matrix)", with **undeveloped** markers where evidence is missing. Never phrased as "X is safe". |
| **I. Target-required tests** | items of 7.5 | difference, why, test |

### 8.2 Status words and deterministic roll-up rules

A **status** says how complete the evidence is. A **verdict** says what the evidence shows. They
are separate columns, and a status never hides a FAIL ("evidence generated — FAIL 3").

| Status | Rule for a leaf (credited SWSR or leaf TSR/FSR) |
|---|---|
| **not applicable in SIL** | realisation `out_of_sil`, or a regulation acceptance criterion with `sil_role: not_assessable_in_sil` |
| **missing** | realisation `v3`; or a `new_check` whose check or family is not built yet; or no linked REQ row is assessed in the loaded evidence (all NOT COVERED or KIND_NOT_EVALUATED) |
| **partial** | assessed, but at least one: an item of the row's requirement-level profile (7.7b) has no evidence; a declared tier has no assessed scenario; a linked REQ is only INCONCLUSIVE; a plant-dependent claim is INCONCLUSIVE (validity gate); realisation `v2_profile` (tier verified in isolation); timing evidence (SR-03/T2) missing for a trip row |
| **evidence generated** | every linked REQ is assessed in every declared tier, every item of the profile is evidenced, and timing evidence exists for trip rows |

**Scopes.** For each `realized_by` link only the checks of its evidence scope count (5.1). The
recovery scope of tier-2 rows (REC family, CHK-RECOVERY-*, CHK-PHYS-RESUME, trace after the first
expected recovery tick) never enters a goal's roll-up; its verdicts are shown next to the
deviation it belongs to ("DEV-01: v2 contract recovery — PASS 7"). A latching DUT would FAIL these
checks; the FAIL is shown there and does not lower the goal.

**Parent rule** (TSR, FSR, SG, regulation clause): use **credited children only** (plus the unit
item U-DUT for every credited goal); ignore children that are *not applicable in SIL*; if no child
is left, the parent is *not applicable in SIL*; if all remaining children are *evidence
generated*, so is the parent; if all are *missing*, so is the parent; otherwise *partial*.
Verdict counts are summed and shown next to the status. **Related (non-credited) rows** are shown
under the goal in their own grey block with their own statuses and verdicts and are never rolled
up; their FAILs stay visible there.

**Static rules never change a verdict** (8.4); they produce matrix G entries.

**Classification never changes a verdict.** The ASIL only selects the requirement-level profile,
which decides how much evidence is needed for *evidence generated*.

### 8.3 Display rules

- Only the four status words, in English or with the fixed Korean words of section 0; no
  percentages, scores, progress bars or an overall "compliant" tile. Counts are allowed (for
  example "SWSR: 10 evidence generated, 9 partial, 15 missing").
- **Neutral badges for statuses.** Today the evidence-map template draws `missing` with the red
  FAIL badge and `partial` with the INCONCLUSIVE badge [P: repo, `report.html.j2` ~line 228].
  Status badges need their own neutral classes so that "missing evidence" is not read as "DUT
  failed".
- Every ASIL, FTTI, hazard limit, detection threshold and budget carries a **DRAFT** or
  **approved** badge. Until the loader checks approval hashes (Phase 2), an item with an approval
  entry and its content_sha256 shows the approved badge (D-12); the badge does not yet show that
  the content is unchanged since approval. A threshold the user entered before a run is shown with
  its source "user" (4.4.1); a setting outside the safety envelope is marked "abnormal setting"
  (비정상 설정, D-20).
- The disclaimer of 1.3 appears above the safety section and on the UI page.
- The sentence of 5.5 about calibration values ("PASS shows the DUT logic with this calibration;
  the calibration values are verified by review only") appears above matrix B.
- Rationale, source page and assumptions of each REQ row are shown (today they are hidden in the
  report and UI tables [P: repo]); a safety reviewer needs them.
- Regulation quotes are rendered in a marked quote element, so the forbidden-claims test can
  exempt them (9.5 test 8).

### 8.4 How the matrix is generated, and the static rules

1. **Load the safety concept** with its own JSON schema (all objects closed). Fail closed if
   `jsonschema` is missing (today the requirement loader silently skips schema rules in that case
   [P: repo]).
2. **Check the bindings**: the concept names each requirement set by id, version and sha256; a
   mismatch makes every link "needs review" (change management).
3. **Static rules** (reported in matrix G, never changing a verdict):

| Rule | What it checks | Finding it reports |
|---|---|---|
| SR-01 | every `parents`, `related_goals`, `regulation_refs`, `realized_by`, `modelled_by` and scenario id resolves | dangling link |
| SR-02 | hierarchy: every goal has ≥ 1 credited FSR; `credited` equals "parents chain reaches a goal"; child ASIL ≥ max parent ASIL on credited links; exactly one realisation class per leaf row and none on non-leaf rows | inheritance or atomicity problem |
| SR-03 | software reaction in integer ticks: N + d ≤ B_sw (4) for every **credited** trip row; non-credited rows are listed as information ("not creditable: 51 > 4") | budget exceeded |
| SR-04 | FTTI sum in integer ms: L_sense + n_sw · ts + T_open + margin ≤ FTTI, margin ≥ 150 ms; the degraded-mode budget needs an approved exception | budget or margin problem |
| SR-05 | margin rule: \|hazard limit − detection threshold\| ≥ sensor error + rise allowance, per goal (per region for currents) | threshold too close to the hazard limit |
| SR-06 | safe-state consistency: each goal's safe state is implied by every credited trip row, including `latched` / `held_until` (no automatic recovery where the goal requires a latch) and charge-side effects (for SG-OVDCH: `charge_enable: 0`) | concept problem (today: DEV-01 for SG-OVCH, DEV-02 for SG-OVDCH) |
| SR-07 | planned (v3) rows never appear in an oracle requirement set | planned row active |
| SR-08 | `status: approved` needs a valid, version-bound approval (8.5) | stale or missing approval |
| SR-09 | applicability coverage: for each goal and channel, the credited rows together cover the whole valid input domain (temperature [−100, 200] °C, every current and SOC, Ns and Np of the pack) without overlap; intervals are half-open [min, max) | coverage gap or overlap |
| SR-10 | threshold equality: every credited REQ threshold equals the concept's detection threshold (per region for currents) | wrong-but-plausible calibration |
| SR-11 | configuration binding: the sha256 of the DUT configuration derived from each requirement set (at the bound temperature and Np) equals the hash bound in the concept (`config_binding`) | calibration changed without review |
| SR-12 | mission envelope margin: envelope + sensor-error bound stays strictly inside every threshold of every calibration profile used with REQ-NFT-MISSION-01 | MISSION would trip by design |
| SR-13 | oracle-view hygiene: requirement texts of the oracle sets contain no goal ids, ASIL words, regulation names or "dut" | classification text in the oracle input |
| SR-14 | evidence keys: suite evidence is keyed by (requirement set id, scenario id, scenario sha256), because generated scenario ids repeat across sets (the feasibility run found 174 shared ids, 136 with different content [P]) | ambiguous evidence |
| SR-15 | vocabulary: status words, SIL roles and the Korean glossary use the fixed lists; quotes only on UNECE and Korean rows | wording problem |

4. **Read the evidence** of the loaded suites and runs of both requirement sets
   (`suite_result.jsonl`, `run_record.json`), map check results to REQ ids (existing trace), apply
   the evidence scopes, then go up the credited hierarchy.
5. **Compute statuses** (8.2), render report section 7a and the UI page, and write
   `safety_evidence.json` (all rows, for diffing between runs).
6. **Provenance**: suite results and run records add `safety_concept: {id, version, sha256}`; the
   report header shows the concept hash next to each requirement-set hash.

### 8.5 How approvals, ASILs and statuses are stored

- **ASIL, S/E/C, FTTI, hazard limits, detection thresholds, budgets** live only in the safety
  concept, as values with a status, `{value, status, rationale}` (approved, or assumed while
  open). The oracle requirement
  sets carry checkable content only (thresholds, qualification, `reaction_budget`, expected
  outputs). This keeps the oracle independent of classification metadata by construction, and
  keeps the "dut"-substring test of the oracle view green (SR-13; the revision-1 draft failed it
  in REQ-COVS-TRIP-01 and REQ-ACT-DELAY-01 [P: feasibility run]).
- **Requirement status**: `assumed` → `approved` (or `rejected`, `superseded`). The word
  `undefined` is replaced by an explicit open issue (REQ-FS-AFTER-01 is superseded by
  REQ-FS-AFTER-02 in the safety set).
- **Version-bound approvals** (both files, decided by D-12 on 2026-11-08):
  `{by, role, date, scope (glob over ids), reqset_version or concept_version, content_sha256}`,
  plus `decision` (the decision ids that fixed the content). The approvals of 2026-11-08 use one
  entry per item: Document 1 keeps them in a top-level `approvals` list, Document 2 in
  `reqset.approvals` (where the repository loader looks). `content_sha256` is the sha256 of the
  item's canonical JSON without its own `status` and `approvals` fields; the rule is in the YAML
  header. This storage form and the per-item hash were chosen by Claude when the approvals were
  recorded (D-12 leaves the hash scope open); the team lead may change them (decisions.md, D-12).
  The loader accepts an approval only while the hash matches; an edited requirement falls
  back to "assumed (approval stale)". Since the Phase 1 implementation of 2026-11-10 the loader
  and SR-08 check content_sha256 and the version (an entry with neither is accepted as legacy, and
  SR-08 reports it).
- **Who approves**: named team roles, **"safety-concept owner (team role)"** (the team lead) and
  **"requirements owner (team role)"**, as a dated YAML entry written by a human. The names are
  team roles, not the roles of ISO 26262-2. There is no approve button in the UI. Decision D-12
  (2026-11-08): until a requirements owner is named, the team lead holds both team roles, and the
  report shows that one person holds both; a later requirements owner adds new approval entries.
  The entries dated 2026-11-08 were transcribed by Claude on 2026-11-09 from the team lead's
  answers; the team lead reviewed and confirmed them on 2026-11-09 (decisions.md, "Team lead
  confirmation of 2026-11-09").
- **Change log** (`changes: [{date, by, ids, reason, impact}]`) and `superseded_by` links give
  partial evidence for ISO 26262-8:2018 cl. 8 (change management).

### 8.6 Expected look after Phase 1 (illustration, not a result) [A]

| Id | ASIL | Realisation | Expected status after Phase 1 | Why |
|---|---|---|---|---|
| SG-OVCH | D (approved) | – | partial; matrix G shows DEV-01 | children mixed; U-DUT partial |
| FSR-OVCH-01 | D | derived (TODAY / V2-PROFILE / OUT) | partial | tier 2 in isolation; L2 INCONCLUSIVE; requirement-level and unit items missing |
| FSR-OVCH-02 | D | derived (V3 / OUT) | missing | needs a latch (DEV-01) |
| FSR-OVCH-03 | QM, related | TODAY | evidence generated (verdicts as in today's suites), shown in the grey block, not rolled up | tier-1 suites exist |
| FSR-OVCH-04 | D | OUT | not applicable in SIL | hardware comparator |
| SG-OVDCH, path "prevent deep discharge" (FSR-OVDCH-01) | B | V2-PROFILE | partial | tier 2 in isolation; L2 INCONCLUSIVE |
| SG-OVDCH, path "no charge after deep discharge" (FSR-OVDCH-02) | B | V3 | **missing** (DEV-02) | no v2 mechanism |
| SG-PROP | C | – | partial; matrix G shows DEV-03, DEV-04, DEV-09 | no-early-trip evidence exists; MISSION and the mode-dependent rules are missing |
| R100 6.7 + 9G | – | proxy | partial | L1 and L2-cut evidence; acceptance criteria not applicable in SIL |
| R100 6.15 | – | v3 | missing | no warning output |

## 9. Implementation plan in this codebase

Apart from the Phase 1 core implemented on 2026-11-10, nothing below is implemented. Paths are
relative to `C:\Work\BMS_SILS\bms_sils`. Line numbers
come from the repository research of 2026-11-03 and the read-only checks of 2026-11-06 and may
have moved (other workflows are editing the repository). Efforts are in person-days (pd) and are
estimates [A].

### 9.1 Guardrails (what breaks if this is done naively) [P: repo research, feasibility run]

- **Do not edit `requirements/REQSET-M50T-3S4P-V0.yaml` before the demo.** Any byte change changes
  its sha256, and every existing run record, suite and `dut/dut_params_v2.json` then points at the
  old hash (nothing checks this today, so it would be silent). The datasheet page fixes go in
  later together with a full rerun.
- **Never put two trip rows of one channel into one requirement set with overlapping
  applicability**: `derive_dut_config` raises (`bms_core/dut_config.py:26-31`), the reference model
  becomes INCONCLUSIVE (REQ_AMBIGUOUS) and the generator produces duplicate scenario ids. This is
  why tier 2 lives in its own set. The safety set uses half-open regions (`max_exclusive`); the
  1.0 loader (`applicable_trips`, `bms_core/requirements.py:88-104`) treats `max` as inclusive, so
  **the loader change must ship with the safety set**, or two OCC/OCD rows match at 25 °C / 10 °C. Confirmed on the revision-2 draft: the 1.0 loader makes `derive_dut_config` raise "OCC: expected exactly one applicable trip requirement at 25.0 C / Np=4"; with the 1.1 rule emulated in-process exactly one row per channel applies at −30, 9.9, 10, 24.9, 25 and 60 °C [P: `_rev2_work/feas_out/feas_rev2_report.json`].
- **Schema 1.0 rejects `reqset.derived_from` and `reqset.safety_concept`** (closed object). The
  feasibility run confirmed this; with the two keys removed the safety set loaded, derived a DUT
  configuration and ran 174 Tier A scenarios [P: `_s3_feasibility/out/exp1_report.json`].
- **Generated scenario ids repeat across requirement sets**: the same 174 ids were generated for
  both sets, 136 of them with different content [P: feasibility run]. Snapshots go into separate
  folders, and all evidence is keyed by (requirement set id, scenario id, scenario sha256) (SR-14).
- **CHK-FS-AFTER and CHK-TRACE-AFTER-INVALID are bound to the id REQ-FS-AFTER-01**
  (`bms_core/oracle/checks.py:424`, `bms_core/oracle/reference_model.py:213`). In the safety set
  their observations were reported against REQ-FS-AFTER-01, which that set does not contain
  [P: feasibility run]. The defined check must bind to the row by kind and the
  `after_invalid_tick` key, not by id.
- **New Tier A families change pinned counts**: `EXPECTED_FAMILIES` in
  `tests/python/test_generated_suite.py:30` and `tests/python/test_dut_v2.py`, and the snapshot
  counts (118 / 174). New families (MISSION, FS-CFG, FS-STATE, REG, TTL) therefore get their own
  generator entry point and their own snapshot folder, so existing snapshots stay byte-stable.
- **New kinds or new expected-output keys without dispatch** become CHK-KIND INCONCLUSIVE
  (KIND_NOT_EVALUATED) — a safe default that shows as *missing*.
- **A new UI page** is untested until it is added to the page list in
  `tests/python/test_app_smoke.py:14`.
- **Classification must stay out of the oracle**: keep ASIL, credit and links in the concept file,
  so `oracle_view` and the "dut"-substring test need no change. The existing test checks only
  REQ-COV-TRIP-01 (`tests/python/test_requirements_loader.py:108`); test 6 below checks every row of the
  safety set.

### 9.2 Schema extension (backward compatible)

| Change | File | Why | Effort |
|---|---|---|---|
| New schema for the safety concept, all objects closed (`additionalProperties: false`): id patterns (`^SG-[A-Z]+$`, `^FSR-[A-Z]+-[0-9]{2}[a-c]?$`, `^TSR-…$`, `^SWSR-…$`, `^AoU-[0-9]{2}[ab]?$`, `^DEV-[0-9]{2}$`), the three link types, `credited`, `realisation` (leaf rows), `evidence_scopes`, `known_deviations`, `config_binding`, `status_words` | `requirements/schema/safety_concept.schema.json` (new) | typos must fail; the concept is a safety artefact | 1 pd |
| Requirement-set schema **1.0 → 1.1**, additive only: `reqset.derived_from`, `reqset.safety_concept`; `range.max_exclusive`; `requirement.reaction_budget {ticks, basis}`, `requirement.copied_from`, `requirement.mission`; `approval.reqset_version`, `approval.content_sha256`, `approval.decision`; enum additions only when v3 rows become active (Phase 3) | `requirements/schema/requirement_set.schema.json` | the safety set must validate; both existing sets stay valid (no required list changes, no enum value removed) | 0.5 pd |
| Loader fails closed if `jsonschema` is missing (today `_schema_validate` returns `[]`, `bms_core/requirements.py:120-127`); `applicable_trips` honours `max_exclusive` | `bms_core/requirements.py` | schema rules must not vanish silently; one row per channel and region | 0.5 pd |

Phase 1 needs **no channel or kind enum change**: the safety set uses only the existing channels
(COV, CUV, OCC, OCD, OT, UT, FET, FS, ACT, OUTCOME) and kinds (trip, fet, fail_safe, actuator,
outcome, no_false_trip).

### 9.3 New files and their content outline

| File | Content |
|---|---|
| `requirements/safety/SC-M50T-3S4P-V0.yaml` | Document 1 of `requirements_draft.yaml`: item, 15 AoU, HARA (13 OS, 11 MB, 18 HE), 9 goals, 44 FSR, 46 TSR, 38 SWSR (15 with `planned_row`), evidence scopes, 12 known deviations, 9 validation-criteria placeholders, regulation map (32 entries), ISO 26262 items, change log |
| `requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml` | Document 2: 17 rows — 8 tier-2 trips (COVS, CUVS, OCCS ×2, OCDS ×3, OTS), 7 copies (UT, FET ×2, FS-INPUT, ACT, COV-SAFE, CUV-SAFE), REQ-FS-AFTER-02, REQ-NFT-MISSION-01 |
| `bms_core/safety.py` | concept loader, binding check, static rules SR-01..SR-15, evidence scopes, roll-up (8.2), `safety_evidence.json` |
| `bms_core/oracle/safety_checks.py` | CHK-REACTION-BUDGET, CHK-NO-FALSE-TRIP, CHK-DIAG-MASK-INTERVAL, CHK-FS-ON-CORRUPT, defined CHK-FS-AFTER (bound by kind); dispatch from `bms_core/evidence/suite.py:144-151` and `bms_core/tier_b.py:126-141` |
| `bms_core/generator_safety.py` | families MISSION, FS-CFG, FS-STATE (Tier A); REG-OTP, REG-ESC, REG-LT, REG-CTRLFAIL (Tier A); REG-OVC-A/B, REG-ODC, REG-OCC (Tier B, via `generator_b.py` helpers); TTL estimation runs (Tier B, stub DUT) |
| `scenarios/generated_safety/<reqset>/` | snapshots of the new families (separate from today's snapshots) |
| `docs/safety_concept.md` | short human-readable summary of this design (goals, hazard limits, tiers, budgets, what SIL can and cannot show) |
| `tests/python/test_safety_*.py` | 9.5 |

### 9.4 Changes to existing files

| File | Change | Effort |
|---|---|---|
| `PROJECT_DIRECTION.md` | the approved amendment of 1.5 (D-01) | 0.25 pd |
| `docs/standards_evidence_map.yaml` | fix clause numbers (9.4.4 coverage, 9.4.5 environment), reword "independence", cl. 11 → not applicable in SIL, each changed number marked "secondary source, to verify" (D-10); add the merged new items: Part 3 cl. 5–7 **not applicable in SIL (team document, no confirmation review)**, Part 3 cl. 7.4.3 not applicable in SIL (placeholders), Part 4 cl. 6.4.2 partial, Part 6 cl. 6 partial, Part 6 cl. 8 coding guidelines missing, Part 6 Annex C partial, Part 8 cl. 6 partial, Part 8 cl. 8 partial, Part 9 cl. 5–7 missing, Part 10 cl. 12 partial, regulation protection tests partial, acceptance criteria not applicable in SIL | 0.5 pd |
| `bms_core/report/render.py`, `templates/report.html.j2` | `build_report(..., safety_concept=None)` (`render.py:879-924`); section 7a with matrices A, B, D, G (H and I later); neutral status badges; disclaimer (EN/KR); marked quote elements; show rationale/source/assumptions of REQ rows | 2 pd |
| `app/streamlit_app.py` | page "⑧ Safety concept" (PAGES list at line 46): goal tree with hazard limits, hierarchy table with DRAFT/approved badges and link types, regulation matrix, v2 limits, concept problems and known deviations, "build report with safety section" button; no approve button | 1.5 pd |
| `bms_core/harness_a/dll_runner.py` | per-tick calibration/state override for FS-CFG and FS-STATE (lines 236–275); a reference calibration scheduler for TSR-OCUR-06 (Phase 2); new fault types in `bms_core/scenarios.py:34-43` | 1.5 pd (+1 pd scheduler; with its check 1.5 pd, 9.6 Phase 2) |
| `bms_core/oracle/reference_model.py` | model the post-fail-safe phase of REQ-FS-AFTER-02 instead of masking it (lines 107–121); tag the first mismatch as trip or recovery phase | 1 pd |
| `bms_core/oracle/checks.py` | bind CHK-FS-AFTER by kind instead of the id REQ-FS-AFTER-01 (line 424); read plausibility windows and the FET formula from requirement data, falling back to today's constants (line 28, 247) | 1.5 pd |
| `bms_core/requirements.py` | `max_exclusive`; version-bound approvals (`content_sha256`), stale-approval status (lines 130–134); fail closed without `jsonschema` | 1 pd |
| `tools/mutants/make_mutants.py` | v2 mutation operators and calibration mutants (7.4), run against both M50T sets | 2.5 pd |

### 9.5 Tests to add

1. **Schema**: the concept and the safety set validate; a concept with an unknown key fails;
   both existing requirement sets still validate under schema 1.1.
2. **Links** (SR-01, SR-02, SR-07): every id resolves; credited equals "parents chain reaches a
   goal"; no ASIL inversion on credited links; one class per leaf; planned (v3) rows never appear in
   an oracle set; all 16 rows of REQSET-M50T-3S4P-V0 and all 17 rows of the safety set are linked.
3. **Copies**: the checkable content of the 7 copied rows equals the source rows (checkable content
   = every key except title, rationale, status, source/derivation/assumption texts, `copied_from`
   and `verification_methods`).
4. **Budget rules** (SR-03, SR-04), in integers: tier-2 rows (N = 3, d = 1) give 4 ≤ 4 ticks; a
   file with a 4-tick tier-2 row is flagged (5 > 4); tier-1 rows appear as "not creditable"
   information, not as findings; the FTTI sums of 4.3.3 hold; a degraded budget without an approved
   exception is flagged.
5. **Roll-up**: table-driven synthetic evidence → expected statuses, including "a FAIL is never
   hidden", the credited-only parent rule, related rows shown but not rolled up, and the recovery
   scope excluded from the goal and shown under its deviation.
6. **Oracle independence** (SR-13): the oracle view of every row of the safety set contains no goal
   id, ASIL word, regulation name, "AoU", "FTTI" or "dut"; the import-ban test stays green.
7. **CHK-REACTION-BUDGET**: synthetic logs PASS at exactly 4 ticks and FAIL at 5, in the Tier A
   and the Tier B form of 4.5 T2.
8. **Forbidden claims** (quote-aware; the lists of the YAML `safety_concept.status_words` are the
   reference, D-17): the rendered report and UI text contain none of the English words compliant,
   compliance, complies, comply, conforms, conformity, certified, certification, homologated,
   homologation, type-approved, type approval, "ASIL … achieved", none of meets / fulfils /
   fulfills / satisfies / passes within 8 words of a regulation, standard or clause reference, and
   none of the Korean words 적합, 인증, 준수, 충족, 합격, 만족, 부합 — except inside the disclaimer
   sentence, inside marked regulation quotes (for example KMVSS 제112조의14 "… 적합해야 한다") and in
   regulation, clause and procedure names (for example "안전성 인증" as the name of the Korean
   procedure). Verdicts stay PASS / FAIL / INCONCLUSIVE in English (D-17).
9. **App smoke**: the new page is in the page list.
10. **Glossary**: every status rendered in Korean is exactly 증거 생성됨 / 증거 일부 / 증거 없음 /
    SIL 적용 불가.
11. **Static rules on known-bad concept files**: SR-05 (threshold too close to the hazard limit),
    SR-06 (a latched goal with an automatically recovering credited row), SR-09 (a gap such as
    24.999 < T < 25, an overlap at 25), SR-10 (4.52 instead of 4.23), SR-11 (the tier-1 profile
    loaded instead of the safety profile), SR-12 (an envelope that touches a threshold).
12. **Loader**: `max_exclusive` honoured — exactly one OCC and one OCD row apply at 25.0 °C and at
    10.0 °C, and the derived configuration at 25 °C equals the configuration bound in the concept.

### 9.6 Plan against the demo on 2026-11-25

Calendar: 19 days from 2026-11-06; assume a code freeze on 2026-11-20 and rehearsal after it [A].

**Phase 0 — decisions: done.** D-01 was approved on 2026-11-06; D-02..D-19 were decided and D-20
added on 2026-11-08 (decisions.md). The D-18 handling action is done as well: on 2026-11-08 the
research notes and working files were copied from the Windows temp folder to
`C:\Work\BMS_SILS\safety_research_internal\` (outside the repository and outside OneDrive) with a
Korean README that records the handling rule; Claude redacts §4.3–4.5 and §5.4 of
`research_iso26262.md` at the team lead's request just before anyone is given the folder.
From Phase 0, the team lead reviewed and confirmed the approval entries that Claude transcribed
and the D-20 wording on 2026-11-09 (decisions.md, "Team lead confirmation of 2026-11-09"); the
priority of item 13 is still open (decisions.md, D-20).

**Phase 1 — before the demo:**

| # | Item | Effort | Priority |
|---|---|---|---|
| 1 | Schemas and loader (9.2), incl. `max_exclusive` | 2 pd | must |
| 2 | Concept and safety set files from the reviewed draft; precondition: the team lead has reviewed the approval entries that Claude transcribed (8.5, D-12) | 1 pd (mostly review) | must |
| 3 | `bms_core/safety.py`: loader, bindings, SR-01..SR-07, SR-09, SR-10, SR-13, SR-15, scopes, roll-up from existing suites | 3 pd | must |
| 4 | Report section 7a (matrices A, B, D, G), neutral badges, disclaimer, glossary | 2 pd | must |
| 5 | Evidence-map fixes and new items | 0.5 pd | must |
| 6 | Tests 1–6, 8, 10–12 | 2 pd | must |
| 7 | Run the existing Tier A families with the safety set (tier-2 evidence in isolation), evidence keyed by (set, scenario, sha256) | 1 pd + risk | should |
| 8 | CHK-REACTION-BUDGET + test 7 | 1 pd | should |
| 9 | SR-11 (configuration binding), SR-12 (envelope margin), SR-14 | 0.5 pd | should |
| 10 | UI page ⑧ + test 9 | 1.5 pd | should |
| 11 | REG family, Tier A part (REG-OTP, REG-ESC, REG-LT, REG-CTRLFAIL) | 1.5 pd | could |
| 12 | REG family, Tier B part (REG-OVC-A/B, REG-ODC, REG-OCC) | 2 pd + simulation time | could |
| 13 | D-20 threshold setup (4.4.1): on page ③ one table per channel with the tier-1 and tier-2 values, the source of each value (user / recommended), the hazard limit and the envelope bound; recommended tier-2 values applied when only tier 1 is entered (the v2 realisation is open, D-20); one envelope check row with verdict FAIL per abnormal setting; "abnormal setting" (비정상 설정) marks on the setup screen and in the report; tests for the bounds (a value exactly on a bound is inside) | 2.5 pd [A] (proposal) | must (proposal) |
| | **Must total** | **about 13 pd** (10.5 pd without item 13) | |
| | **Must + should** | **about 17 pd** (14.5 pd without item 13; plus the risk on item 7) | |

**Demo story** (what the platform can show on 2026-11-25 if "must" and "should" are done): the
team's approved goals phrased as hazards, with hazard limits, detection thresholds and FTTI; the
threshold setup with both tiers, value sources and abnormal-setting marks (D-20); the timing
diagram and the budget in integer ticks; the requirement tree with credited and related links,
linked to existing evidence; the static rules showing that tier-1 timing (5.1 s) is not creditable
and that the v2 contract cannot latch (DEV-01, DEV-02); tier-2 evidence from the safety calibration
profile (reaction budget met); the regulation matrix with "partial / missing / not applicable in
SIL"; and the v2 limits that motivate interface v3.

**Cut list (cut in this order if time runs out):**
1. REG Tier B part (item 12) — show REG as designed scenarios only.
2. REG Tier A part (item 11).
3. UI page (item 10) — the report section alone carries the demo.
4. SR-11, SR-12, SR-14 (item 9) — keep them as listed design rules.
5. REQ-FS-AFTER-02 and REQ-NFT-MISSION-01 inside the safety set, if the existing loader or
   generator trips over them — move both to Phase 2.
6. CHK-REACTION-BUDGET (item 8) — the composed argument (SR-03 + existing
   CHK-TRIP-LATENCY/CHK-PHYS-CUTOFF PASS) still gives timing evidence.
7. Running the safety set (item 7) — then tier-2 rows show *missing*, and the demo shows the
   concept and the static findings only.

Item 13 (D-20): D-20 itself sets no priority, effort or deadline. The priority (must, not on the
cut list) and the estimate (2.5 pd) were chosen by Claude when the decisions were recorded; the
team lead may change them or move parts of item 13 to Phase 2 (decisions.md, D-20 open points).

**Phase 2 — after the demo (December–January):**

| Item | Effort |
|---|---|
| CHK-NO-FALSE-TRIP + MISSION family, run with both calibrations; pulse rating question (D-19) | 2.5 pd |
| FS-CFG / FS-STATE families + runner override + CHK-FS-ON-CORRUPT | 3 pd |
| Defined CHK-FS-AFTER (bound by kind) + reference model | 1.5 pd |
| CHK-DIAG-MASK-INTERVAL | 0.5 pd |
| Reference calibration scheduler in the Tier A runner + check (TSR-OCUR-06) | 1.5 pd |
| Data-driven FET mapping and plausibility windows in the oracle | 1.5 pd |
| Tier B sensor-fault family (residual-risk observation) | 2 pd |
| T4 hazard-limit checks and T5 TTL estimation runs (gated) | 2.5 pd |
| v2 mutation operators, calibration mutants and kill matrices for both M50T sets | 2.5 pd |
| Unit-level items U2–U4: static analysis with a MISRA C rule set, inspection record, data-flow analysis | 3 pd |
| Tier A coverage instrumentation (MC/DC) and Simulink Coverage cross-check | 3 pd |
| Version-bound approvals | 1 pd |
| Datasheet page fixes in REQSET-M50T-3S4P-V0 (D-15: 8 rows, 11 citations; currents p.4/p.5 → p.7, temperatures p.5 → p.9, minimum discharge voltage p.5 → p.4) + full rerun of Tier A/B evidence | 1 pd + run time |
| Matrices H (argument outline) and I (target-required tests) | 1 pd |

**Phase 3 — DUT interface v3** (5.6): header, example DUT, v2-to-v3 adapter, harness, generators,
oracle channels and kinds; planned rows become active. About 12–18 pd [A]. Decision D-07
(2026-11-08): v3 starts after the demo; the roadmap names the eight items of section 10; the other
rows of 5.6 are scoped when v3 is designed. The 12–18 pd estimate was made for the whole 5.6 table.

## 10. Team decisions (D-01..D-20)

"By" dates assume the plan of 9.6. Recommendations are the designer's; the team decides. The team
lead approved D-01 on 2026-11-06, decided D-02..D-19 and added D-20 on 2026-11-08. The last column
gives the decision; decisions.md has the full record (every sub-item with its source, the team
lead's words, the clarifications, deviations and open points).

| Id | Decision | Options | Recommendation | By | Affects | Decided 2026-11-08 (decisions.md) |
|---|---|---|---|---|---|---|
| **D-01** | Amend PROJECT_DIRECTION so the platform may carry a team DRAFT safety concept as traceability data | approve the text of 1.5 / change it / do not add safety rules | approve as written; record who approved, in which role, on which date | 2026-11-10 | everything | approved 2026-11-06: the text of 1.5 as written (now in `PROJECT_DIRECTION.md`) |
| **D-02** | ASIL values and HARA choices | per-cause goals (4.2) / one aggregated thermal goal at D; the choices of 3.5 (garage-fire S, charging E, cold-charging E, HE-09 C, HE-08 S, HE-14 C, HE-17 situation) | per-cause goals with the values of 4.2: SG-OVCH D, SG-OVDCH B, SG-OTEMP C, SG-LTCH B, SG-OCUR **C** (HE-08 re-rated S3), SG-SHORT D (hardware), SG-PROP C, SG-REGEN **B** (new), SG-SHOCK B (out of scope) | 2026-11-10 | profiles (7.7), roll-up | as recommended (bulk acceptance): per-cause goals with these ASILs; the 3.5 choices, HE-01..HE-18, the HARA rules and the not-rated combination as drafted |
| **D-03** | Two-tier concept with hazard limits and detection thresholds | accept (4.4) / single tier with short qualification / keep today's single tier | accept: tier 1 = existing rows, related and not credited for the battery goals; tier 2 = detection thresholds 4.23 V, 2.10 V (decided: 2.44 V), 57 °C, 2 °C (charge, v3), 1.2 × continuous current, 3-tick qualification; hazard limits 4.25 V, 2.00 V, 60 °C, 0 °C, 1.25 × continuous current; no decomposition | 2026-11-10 | safety set, SR-05, SR-10 | accepted with **CUVS 2.44 V** (team lead's value, clarification Q1; SR-05 margin 0.44 V) instead of 2.10 V; N = 3 (Q2); all other values as recommended; the user-facing addition is D-20 |
| **D-04** | FTTI values, reference point and budgets | uniform 1.0 s / SG-OVCH 0.8 s and others 1.0 s / physics-based per cause / 0.5 s | SG-OVCH 800 ms, SG-OTEMP / SG-LTCH / SG-OCUR 1.0 s, SG-OVDCH no short FTTI (latch before the next charge; 1.0 s design rule for the cut), SG-SHORT 100 ms (hardware); counted from the true crossing of the detection threshold; sensing 100 ms + B_sw 4 ticks + switch 50 ms + margin ≥ 150 ms; the hold of K = 1 tick as an approved exception; SG-LTCH relaxation later | 2026-11-10 | SR-03, SR-04, CHK-REACTION-BUDGET | as recommended (bulk acceptance) |
| **D-05** | ASIL of regulation-driven requirements (warnings, fault reporting, charge-stop request) | QM with related links / inherit from the goals | QM with `related_goals` and `regulation_refs`, because our HARA gives no credit to warnings; revisit if a warning is used to argue C2 | 2026-11-13 | FSR-DIAG-01, FSR-WARN-01/02, FSR-OCUR-05 | as recommended: QM with related links; the revisit condition is recorded |
| **D-06** | Regulations and editions in scope | as 6.2 / fewer | UN R100 03 series (main) + 05 series 6.15 and Annex 9K para 5; KMVSS 제18조의3, 제112조의14 + 시행세칙 고시 제2026-359호 별표1 제48호; GB 38031-2025 (draft-verified, paraphrased); ISO 6469-1:2019 by clause title only; state that the 3S4P pack is a low-voltage surrogate | 2026-11-10 | matrix D, REG family | as recommended (bulk acceptance), incl. 자동차관리법 제30조의7 as in 6.2 (sheet suggestion); A-01 confirmed |
| **D-07** | DUT interface v3, and the v2 fail-safe policy meanwhile | v3 now / v3 after the demo / no v3; keep or change "both off on one invalid tick" in v2 | keep v2 unchanged for the demo; FSR-SENS-01 is mode-conditional, so v2's behaviour is a recorded realisation gap (DEV-03), not a requirement conflict; start v3 after the demo with latch + reset, operating mode, two temperature inputs, freshness indicators, charge-only temperature windows, plausibility windows as calibration, warning and power-limit outputs, hold-last-value | 2026-11-13 (for the roadmap slide) | 5.6, Phase 3 | as recommended: v2 unchanged for the demo (DEV-03); v3 after the demo with the eight items |
| **D-08** | Use the OT fault bit as the UN R100 6.14 thermal-event signal for the demo | yes with a note / no | no: the regulation means "significantly above" the maximum operating temperature (65 °C draft), not the 55 °C trip; show *missing* | 2026-11-13 | matrix D row 8 | as recommended: no; row 8 shows *missing* |
| **D-09** | Which safety mechanisms the DUT must implement | see list | v2 (now): tier-2 trips via the safety profile, fail-safe on invalid input/config/state, defined post-fail-safe behaviour; v3: latches, deep-discharge charge inhibit, charge windows, start-up rule, plausibility over time, stale and polarity checks, stuck-switch flag, hold-last-value, warnings, power limits; hardware and platform (outside SIL): short circuit, second-level OV, NVM, second disconnect path, latent-fault tests, calibration block integrity, calibration scheduling | 2026-11-13 | sections 5, 9 | as recommended; calibration scheduling: outside the DUT, checked in SIL by the Phase 2 reference scheduler (default) |
| **D-10** | Clause-number corrections in the evidence map | change now from secondary sources / wait for a purchased or library copy of ISO 26262-6:2018 | change now, marked "secondary source, to verify"; borrow a copy (university library) to verify before the final report | 2026-11-13 | evidence map | as recommended; the three new-item lists are merged into one (default) |
| **D-11** | Post-fail-safe behaviour and latches | (a) per-channel recovery on valid samples / (b) latched until reset; option for v2: a quasi-latch for COVS through an unreachable recovery threshold (for example ≤ 0.0 V), which makes the latched safe state checkable in v2 but keeps charging blocked after any invalid sample until the caller re-initialises the state; retry limit for current trips (DEV-08) | (a) now (REQ-FS-AFTER-02), (b) with v3; evaluate the quasi-latch after the demo, not for it | 2026-11-13 | SWSR-SENS-04, DEV-01, DEV-08 | as recommended; DEV-08: retry limit or latch chosen when v3 is designed (5.8 direction) |
| **D-12** | Approval roles and version binding | glob + date (today) / bound to version and sha256 | bind to sha256; roles "safety-concept owner (team role)" (team lead) and "requirements owner (team role)" | 2026-11-13 | 8.5 | as recommended for the binding and the names; the team lead holds both roles until a requirements owner is named (deviation); entries shown as approved until the Phase 2 hash check (default) |
| **D-13** | Numeric DRAFT parameters | accept or replace each | review each: sensor accuracy (±10 mV total; max(1 % of reading, 0.1 A); ±2 K); rise/fall allowances (10 mV, 50 mV, 1 K); detection thresholds 4.23 V, 2.10 V (decided: 2.44 V, D-03), 57 °C, 2 °C; latch threshold 2.01 V; second-level comparator 4.24 V with ≤ 5 mV error; current factors 1.2 (detection) and 1.25 (hazard proxy); margin ≥ 150 ms; hold K = 1; brake blending 200 ms; declared maximum charge current 9.70 A; plausibility windows [1.0, 5.0] V and [−40, 125] °C; the mission envelope and its error split; REG parameters P0–P10 (6.4). (The 30 s EOTTI and the 70 °C criterion of revision 1 are withdrawn.) | 2026-11-13 | Document 2, REG family | draft values accepted, except CUVS 2.44 V (D-03) |
| **D-14** | Unit-level profile items and tools for the ASIL D unit | as 7.7a / lower | all statements, decisions and MC/DC conditions covered or justified; choose one MISRA-capable analyser; written data-flow analysis before tool-based analysis | after the demo | 7.2, 7.3, 7.7 | as recommended; analyser named after a tool trial (sheet suggestion); written analysis in Phase 2 and clang/LLVM MC/DC with a Simulink Coverage cross-check (defaults) |
| **D-15** | When to fix the datasheet page citations in REQSET-M50T-3S4P-V0 | before the demo with a rerun / after the demo | after the demo, together with a full Tier A/B rerun (the safety set already uses the corrected pages) | 2026-11-13 | base set hash | as recommended: after the demo, with a full Tier A/B rerun |
| **D-16** | Arbitration between battery goals and SG-PROP / SG-REGEN | (a) warning and power limit at tier 1, immediate cut at tier 2 / (b) cut after an EOTTI past the safety limit, with an FTTI ≥ FDTI + FRTI + EOTTI and a physical rationale | (a): it keeps every battery FTTI meaningful and needs no EOTTI value without a source | 2026-11-10 | 4.7, FSR-PROP-02, FSR-REGEN-01 | as recommended (bulk acceptance): option (a) |
| **D-17** | Korean status words and the forbidden-word lists | as section 0 and 9.5 test 8 / other wording | adopt 증거 생성됨 / 증거 일부 / 증거 없음 / SIL 적용 불가 and the lists as written | 2026-11-10 | UI, slides, test 8, test 10 | as recommended (bulk acceptance); the YAML lists are the reference (sheet suggestion); verdicts stay in English (default) |
| **D-18** | Handling of the research notes that restate ISO tables | keep internal / redact now | keep `research_iso26262.md` out of the repository and out of all deliverables; redact §4.3–4.5 and §5.4 before anyone shares the folder | 2026-11-13 | copyright | as recommended; the revision-1 backup and the downloaded third-party documents are never shared (sheet suggestion); Claude redacts on request and the notes stay in a local folder outside the repository and OneDrive (default); copy made 2026-11-08 |
| **D-19** | Legitimate pulse currents and the current-limit form | ask LG / use literature / keep pulses out of the envelope; fixed 1.2 × with 0.3 s / I²t limit (v3) | keep pulses out of the MISSION envelope until a pulse rating is known (DEV-09); consider an I²t limit in v3 | after the demo | SG-PROP, OCDS | as recommended |
| **D-20** | Threshold precedence and abnormal settings (added 2026-11-08) | – | – (no recommendation; from the team lead's message 1, clarification Q3 and the D-03 notes 8-1 and 8-6 (2); the English text was written by Claude and confirmed by the team lead on 2026-11-09) | 2026-11-08 | 4.4.1, 8.3, 9.6 Phase 1 item 13, setup page ③, report | decided: the user's values first, recommended values for blank fields, the recommended tier 2 also when only tier 1 is entered; one table per channel; a setting outside the safety envelope is marked as abnormal, runs with the user's value and gets its own FAIL row; full text in decisions.md |

## Appendix A. Sources

Full source lists with access notes are in the three research files (`research_iso26262.md` §12,
`research_regulations.md` §10, `research_repo.md` §9). The sources this design relies on most:

**Repository (read-only, 2026-11-03 and 2026-11-06)**, under `C:\Work\BMS_SILS\bms_sils\`:
`PROJECT_DIRECTION.md`; `requirements/REQSET-M50T-3S4P-V0.yaml`;
`requirements/schema/requirement_set.schema.json`; `dut/interface/bms_dut_v2.h`;
`docs/standards_evidence_map.yaml`; `bms_core/requirements.py` (`oracle_view`, `applicable_trips`);
`bms_core/oracle/checks.py`, `reference_model.py` (check ids, REQ-FS-AFTER-01 binding);
`tests/python/test_requirements_loader.py`; `bms_core/generator.py`, `bms_core/generator_b.py`;
and the files listed in `research_repo.md` §9.

**Feasibility run on the revision-1 draft (2026-11-06)**, read-only against the repository:
`_s3_feasibility/scripts/exp1_load_generate_run.py` and `_s3_feasibility/out/exp1_report.json`
(schema result, oracle-view tokens, scenario-id overlap, suite counts) [P].

**Cell datasheet**: LG Chem INR21700 M50T Product Specification Rev.0 (2018-07-16): items 2.6 and
2.8 (voltages not to be crossed "to prevent any safety events"), p.7 items 4.2.3 / 4.2.4 and the
footnote on continuous currents, p.9 temperature windows, 5.3.5 protection circuits [P: repo copy].

**ISO standards (structure only; no text reproduced)**
- ISO/DIS 26262-8 status (stage 40.20, 2026-10-14): https://committee.iso.org/fr/standard/90027.html [P]
- ISO 26262-3:2018 scope summary (EVS): https://www.evs.ee/en/iso-26262-3-2018 [P]
- ISO 26262-3:2018 TOC (DIN; cl. 5–7 incl. 7.4.3 "Safety validation criteria"): https://www.din.de/de/mitwirken/normenausschuesse/naautomobil/veroeffentlichungen/wdc-beuth:din21:300423934/toc-3032788/download [P]
- ISO 26262-9:2018 TOC (DIN; cl. 5 decomposition, 6 coexistence, 7 dependent failures) [P: `_s1_work/txt/din_toc_p9.txt`]
- ISO 26262-10:2018 TOC (DIN; cl. 9 SEooC, 11 decomposition, 12 safety-related availability): https://www.din.de/de/mitwirken/normenausschuesse/naautomobil/veroeffentlichungen/wdc-beuth:din21:300424011/toc-3032795/download [P]
- ISO 26262-4:2018 preview: https://cdn.standards.iteh.ai/samples/68386/7db689a782c8467b896a59b76920f037/ISO-26262-4-2018.pdf [P]
- ISO 26262-6:2018 preview: https://cdn.standards.iteh.ai/samples/68388/34205953cd2c4c5f947890009caa464e/ISO-26262-6-2018.pdf [P]
- ISO 26262-8:2018 preview: https://cdn.standards.iteh.ai/samples/68390/8b6b8ddbf06b436e8ac60f72f63c17d9/ISO-26262-8-2018.pdf [P]
- ISO 6469-1:2019 preview: https://cdn.standards.iteh.ai/samples/iso/iso-6469-1-2019/346ffb8aa36044698b2afcea2a877af6/iso-6469-1-2019.pdf ; Amd 1:2022 preview: https://cdn.standards.iteh.ai/samples/73574/212f7c90aac54a408d52fe4cf7b38306/ISO-6469-1-2019-Amd-1-2022.pdf [P]

**Secondary sources on the standard's content** [S]
- Ansys SCADE, "ISO 26262 Methodology Handbook" (2022): https://ansys.synopsys.com/content/dam/amp/2022/april/webpage-requests/2022-ansys-scade-handbook.pdf
- Ferrocene, ISO 26262-6 method tables: https://public-docs.ferrocene.dev/main/certification/core/norm-mapping/iso-26262/iso-26262-6-method-tables.html
- NVIDIA SPARK process, traceability to ISO 26262: https://nvidia.github.io/spark-process/process/tracing/iso_26262/iso26262.html
- HORIBA MIRA, "ISO 26262 update" (2017, FTTI/FDTI/FRTI/FHTI): https://nmi.org.uk/wp-content/uploads/2017/01/2_HORIBA-MIRA_ISO-26262-NMI-Jan-17.pdf
- ISO26262 Academy, safety-related timing: https://iso26262.academy/features/concepts/safety-related-timing
- TI SWAY028, ASIL decomposition: https://www.ti.com/cn/lit/sway028

**Tooling (checked by the design step, 2026-11-03)** [S]
- Clang "Source-based Code Coverage" (LLVM 18.1.0 rc3 docs; MC/DC mode `-fcoverage-mcdc`): https://prereleases.llvm.org/18.1.0/rc3/tools/clang/docs/SourceBasedCodeCoverage.html
- LLVM libc developer guide on code coverage (states Clang 21 or later for MC/DC instrumentation): https://libc.llvm.org/dev/code_coverage.html

**BMS hazards, ASIL and FTTI**
- NHTSA DOT HS 812 556 (Brewer et al., 2018): https://rosap.ntl.bts.gov/view/dot/38221/dot_38221_DS1.pdf [P] (FTT values 200/500/100 ms and their reference conditions; over-discharged RESS assumed damaged, service required, limp home)
- Infineon AN1104 (2025-10-24), FuSa in a nutshell, BMS with AURIX TC4xx: https://www.infineon.com/assets/row/public/documents/10/42/infineon-fusa-in-a-nutshell-bms-application-with-aurix-tc4xx-applicationnotes-en.pdf [P]
- Marcos et al., Energies 14 (2021) 6942, doi 10.3390/en14216942: https://pdfs.semanticscholar.org/e635/ab91369685dd2256aa848462905039701862.pdf [P] (60 °C onset of hazardous secondary reactions; FTTI 1 s and its rationale; multiple-failure diagnosis every 8 h or before every charge)
- TI SPNY011 (2016): https://www.ti.com/lit/pdf/spny011 [P]; TI SLIY006 (2020): https://www.ti.com/lit/SLIY006 [P]
- Haghbin et al., arXiv 2503.12566v3 (2025): https://arxiv.org/pdf/2503.12566 [P]
- NXP Tech Days 2019, EUF-AUT-T3916: https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/tech-days/156/1/EUF-AUT-T3916.pdf [P]
- NXP AN12637 (login required; values **unverified**, not used): https://freescale.com/docs/en/application-note/AN12637.pdf
- Vitesco US 11458845 B2 (2022): https://patents.google.com/patent/US11458845B2/en [P]
- Zhu et al., Energy 169 (2019), doi 10.1016/j.energy.2018.12.041; accepted manuscript: https://www.osti.gov/servlets/purl/1494873 [P]
- Guo et al., Sci. Rep. 6:30248 (2016): https://www.nature.com/articles/srep30248 [S, abstract level]

**Regulations (public texts)**
- UN R100 03 series, ECE/TRANS/WP.29/2020/109: https://documents.un.org/api/symbol/access?s=ECE/TRANS/WP.29/2020/109&l=en&t=pdf [P] (quotes of 6.7.2.1, 6.11 (d), 6.13, 6.15.1, Annex 9G 3.2.4, 9H, 9I 3.3, 9J 4 and 5 checked on 2026-11-06 against the local copy `_critic_dl/r100_03/`)
- UN R100 05 series, ECE/TRANS/WP.29/2025/41: https://documents.un.org/api/symbol/access?s=ECE/TRANS/WP.29/2025/41&l=en&t=pdf [P] (6.15.1 and Annex 9K para 5 checked against `_critic_dl/r100_05/`)
- 03-series supplements 1–5 (e.g. ECE/TRANS/WP.29/2025/42): https://documents.un.org/api/symbol/access?s=ECE/TRANS/WP.29/2025/42&l=en&t=pdf [P]
- UN R100 Rev.2 English text (MLIT copy): https://www.mlit.go.jp/jidosha/un/UN_R100.pdf [P]
- KMVSS (시행 2026-07-10): https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=288083&efYd=20260710 [P] (제18조의3, 제18조의5, 제112조의14 checked against `_critic_dl/kmvss/`)
- 자동차관리법 (시행 2026-10-02): https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=290737&efYd=20261002 [P]
- 자동차 및 자동차부품의 성능과 기준 시행세칙 (고시 제2026-359호): https://www.law.go.kr/LSW/admRulInfoP.do?admRulSeq=2100000282062 ; annex zip with 별표1 제48호: https://www.law.go.kr/LSW/flDownload.do?flSeq=166997265 [P]
- GB 38031 revision draft (WTO TBT notification copy): https://www.knowtbt.kr/mrim/rsti/download?tbtNotiSeq=706444&fileMasterSeq=241939&fileSeq=517653 [P draft]
- AVL / H&Z white paper on GB 38031-2025: https://www.avl.com/sites/default/files/2025-10/gl_pte_en_whitepaper_regulation_gb38031-2025_web_10.25.pdf [S]
- UN R100 as published in the EU OJ (Regulation 2015/100; "High Voltage" definition, seen through a search result only): https://eur-lex.europa.eu/eli/reg/2015/100/oj/eng/pdf [S]

Not reachable for automated access (no attempt was made to bypass): unece.org, EUR-Lex, iso.org,
MDPI.

## Appendix B. Assumptions register

Every item here is unverified [A]. Since 2026-11-08 most of them are approved team values (last
column); an approval records a team decision and does not verify the assumption, so the "How to
confirm" column still applies, except where the last column says that the decision itself was the
confirmation (A-01, A-12, A-26).

| Id | Assumption | Where used | How to confirm | Decision of 2026-11-08 |
|---|---|---|---|---|
| A-01 | The item is the protection function of an M1 BEV traction battery; the 3S4P pack is a valid surrogate for per-group protection logic | 2.1 | team decision (D-06) | confirmed by D-06 |
| A-02 | UN R100 "High Voltage" starts above 60 V DC (seen only in a search result of the EU OJ text), so the 12.6 V pack is not an HV REESS | 2.1 | read the R100 definitions in the adopted UN text | open (D-06 keeps the surrogate statement; verify before the final report) |
| A-03 | Sensor accuracy and latency: ±10 mV total, max(1 % of reading, 0.1 A), ±2 K, ≤ 100 ms (AoU-01..03b) | 2.5, 4.2, MISSION | AFE and sensor datasheets of a reference design | accepted as team values (D-04 sensing share, D-13 accuracy); verification still open |
| A-04 | Switch opening ≤ 50 ms after the command (AoU-04) | 4.3 budget | contactor datasheet | accepted (D-04); verification still open |
| A-05 | Independent hardware short-circuit protection ≤ 100 ms and a second-level OV comparator at 4.24 V with ≤ 5 mV error and a short delay exist (AoU-05) | 4.2, 4.3.5, FSR-OVCH-04, FSR-SHORT-01 | reference AFE and hardware design | 4.24 V and ≤ 5 mV accepted (D-13); the delay has no number; verification still open |
| A-06 | Exposure classes of OS-01..OS-13 | 3.2 | field data or SAE J2980-style estimates | classes accepted (D-02); verification still open |
| A-07 | Severity and controllability classes marked [A] in 3.4 (incl. HE-08 C2, HE-14 C2, HE-15 S2/C2, HE-16 S3/C3, HE-17 C3) | 3.4 | team HARA review | ratings accepted (D-02); whether this counts as the team HARA review is open |
| A-08 | The S/E/C class meanings did not change from the 2011 to the 2018 edition | 3.1 | purchased copy of Part 3 | open |
| A-09 | The ASIL column matches ISO 26262-3:2018 Table 4 (read via secondary-source restatements) | 3.1, 3.4 | purchased copy | values accepted (D-02); the table check stays open |
| A-10 | An on-board AC charger cannot deliver a charge current above the cells' continuous rating (MB-05a × OS-01 not rated) | 3.6 | OBC rating of a reference vehicle | the not-rated combination is kept (D-02); verification still open |
| A-11 | Hazard limit 60 °C (literature, not in the M50T datasheet) | 4.2, REQ-OTS-TRIP-01 | cell supplier data or abuse tests | accepted as the hazard limit (D-03); verification still open |
| A-12 | FTTI values (800 ms, 1.0 s, 100 ms), their reference point and the budget split | 4.3 | team decision D-04 | decided by D-04 |
| A-13 | Physics-based alternative FTTI | 4.3.6 | M50T overcharge data or a plant validated near SOC 1 | not chosen (D-04) |
| A-14 | Current factors: detection 1.2 ×, hazard proxy 1.25 × the continuous rating; charger overshoot ≤ 10 % | 4.2, OCCS/OCDS rows | charger specification; cell supplier | factors accepted (D-03, D-13); verification still open |
| A-15 | (withdrawn) EOTTI 30 s and the 70 °C "imminent" criterion of revision 1 | – | removed by the tiered arbitration (D-16) | stays withdrawn (D-16) |
| A-16 | Without a coexistence argument the DUT unit takes the highest ASIL (D) | 7.1 | purchased copy of Part 9 cl. 6 | unit profile kept at D (D-02, D-14); verification still open |
| A-17 | A recent clang/LLVM toolchain with MC/DC coverage builds the DUT DLL on the team PCs | 7.3 | try the toolchain | clang/LLVM chosen as the default tool (D-14); installing it needs the team lead's approval; trial open |
| A-18 | A usable static analyser with a MISRA C rule set is available | 7.2 | tool trial | analyser named after a tool trial (D-14); trial open |
| A-19 | REG-ESC current of about −500 A (25 mΩ 1 kHz impedance used as DC resistance) | 6.4 | order of magnitude only | accepted (D-13); order of magnitude only |
| A-20 | ISO 6469-1:2019 clause content resembles R100 Annex 9 | 6.2, 6.3 | purchased copy | clause titles only (D-06); content unverified |
| A-21 | ISO 26262-6:2018 table, entry and clause numbers as reported by secondary sources | 7 | purchased or library copy (D-10) | corrected now and marked "secondary source, to verify"; university-library copy before the final report (D-10) |
| A-22 | Effort estimates and a code freeze on 2026-11-20 | 9.6 | team planning | D-20 needs Phase 1 item 13; its estimate (2.5 pd) and priority (must) are Claude's proposal, open for the team lead (decisions.md, D-20) |
| A-23 | Expected statuses after Phase 1 (8.6) | 8.6 | will be replaced by real results | unchanged |
| A-24 | Rise and fall allowances: ≤ 10 mV within 1 s at the top of charge (incl. an over-current ramp over 5 s), ≤ 50 mV within 1 s near empty at 3C, ≤ 1 K/s heating; instantaneous load or regen steps are not covered and need power limits (v3) | 4.2, SR-05 | TTL runs with a plant validated near SOC 0 and 1; cell data | accepted (D-13); verification still open |
| A-25 | A cold-soaked pack changes temperature slowly (no rise allowance for SG-LTCH) | 4.2 | thermal analysis | accepted (D-13); verification still open |
| A-26 | Declared maximum charge current 9.70 A for the hypothetical manufacturer (AoU-12) | 6.4, MISSION | team decision (D-13) | decided by D-13 |
| A-27 | Brake blending compensates a regen loss within 200 ms (AoU-13) | 4.7, FSR-REGEN-02 | VCU/brake supplier data | accepted (D-13); verification still open |
| A-28 | The tier-1 warning and derating make tier-2 cuts while driving rare | 4.7 | fleet or simulation data (outside SIL) | weaker for the under-voltage channel since D-03: CUVS 2.44 V lies 60 mV below CUV 2.50 V; the team lead accepted more frequent tier-2 under-voltage cuts while driving |
| A-29 | Time-to-limit from 4.20 V to 4.25 V is several minutes at 0.5C (order of magnitude) | 4.3.5 | TTL runs (T5) once the plant is validated near SOC 1 | open (needs T5 runs) |
| A-30 | Holding one sample (K = 1) tolerates a single corrupted frame; a second invalid sample forces the fail-safe | 4.7, FSR-SENS-01b | AFE communication error statistics | accepted as the approved exception (D-04, D-13); verification still open |
| A-31 | The requirement YAML plus the independent reference model serve as a semi-formal specification | 7.7c | team review | open |
| A-32 | The mission envelope (25–40 °C, 2.53–4.17 V, −25.9 to +12.0 A) and the error split (offset + noise = accuracy) represent legitimate operation; pulse ratings above the continuous current are unknown | REQ-NFT-MISSION-01 | drive-cycle data; LG pulse rating (D-19) | accepted (D-13); pulses stay out until a pulse rating is known (D-19) |
| A-33 | A margin of ≥ 150 ms covers target jitter (AoU-09) and the degraded hold | 4.3.3 | HIL timing measurement | accepted (D-04); verification still open |

## Appendix C. Change log

### Revision 2 (2026-11-06)

Revision 2 answers the review of 2026-11-06 (all high and medium findings and the two low ones)
and the feasibility run on the revision-1 draft. At revision 2 every value was still DRAFT.

| # | Finding (severity) | What changed | Where |
|---|---|---|---|
| 1 | Goals written around the detection threshold; no consistent FTTI reference; no FDTI for latent sensing faults; HW comparator under the wrong FSR (high) | Goals phrased as hazards; each battery goal has a hazard limit (true signal, own source) and a detection threshold inside it (4.23 V / 2.10 V / 57 °C / 2 °C / 1.2 ×) with the margin rule SR-05; FTTI counted from the true crossing of the detection threshold with the sensing share kept; latent-fault FDTI from the TTL estimate; second-level comparator under its own FSR-OVCH-04 at 4.24 V; T4 is the L2 check per goal (outcome rows copied into the safety set) | 4.1–4.3, 4.5, FSR-OVCH-04, YAML goals, Document 2 |
| 2 | Discharge-side goals let the vehicle run 30 s past the limit; SG-OVDCH FTTI not derived from HE-04; inverter derating credited for an inverter fault; EOTTI and 70 °C without rationale (high) | Option (a): warning and power limit at tier 1, immediate cut at tier 2 in every mode; no emergency operation after a threshold, EOTTI and 70 °C withdrawn; SG-OVDCH re-derived (latched charge inhibit before the next charge is the key mechanism; the discharge cut is prevention with a design-rule deadline); no credit for inverter or charger derating (dependent failure) | 4.2, 4.7, D-16, A-15 |
| 3 | Tier-2 rows reward automatic recovery; charge-after-deep-discharge path unmechanised but rolled up as partial; safe-state rule ignores latches (high) | Evidence scopes: credited trip scope vs non-credited recovery scope (REC family and recovery checks excluded from goal roll-ups, shown under DEV-01/-02/-08); SR-06 checks latched/held_until and charge-side effects; matrix A shows the SG-OVDCH path "no charge after deep discharge" as missing; v2 quasi-latch listed as an option (D-11) | 5.1, 5.8, 8.1, 8.2, 8.4, 8.6 |
| 4 | Tier-1 discharge cuts are QM although they cause HE-09; MISSION only with the safety profile, narrow envelope, 3 seeds; FSR-SENS-01 vs FSR-PROP-03 conflict; ambiguous noise model (high) | Tier-1 discharge-side reactions become warn-and-derate while driving (FSR-PROP-02); their no-early-trip property is credited for SG-PROP (SWSR-PROP-04a/b); MISSION runs with both calibrations, envelope with legitimate transients, static margin rule SR-12, 10 seeds; FSR-SENS-01 split mode-conditionally (01a/01b), FSR-PROP-03 removed; bounded uniform error model (offset + noise = accuracy), max(1 %, 0.1 A); pulse ratings and I²t as D-19; ISO 26262-10 cl. 12 cited | 4.4, 4.7, FSR-PROP-*, FSR-SENS-01a/b, REQ-NFT-MISSION-01 |
| 5 | HE-08 rated S2 with a controllability argument; SG-OCUR with two FTTIs (high) | HE-08 = S3/E4/C2 → C, row added to 3.5; SG-OCUR (C, 1.0 s) split from SG-SHORT (external short, 100 ms, hardware; HE-17 rated D for unattended charging) | 3.4, 3.5, 4.2 |
| 6 | MB-07 rated only on a downhill; MB-06 at junctions and level crossings not rated (high) | OS-10..12 and HE-14 (regen loss in traffic, B), HE-15 (intersection, A), HE-16 (level crossing, B); new goal SG-REGEN (B); AoU-13 and FSR-REGEN-01/02 (announce regen loss, brake blending); arbitration revised | 3.2, 3.4, 4.2, 4.7 |
| 7 | AoU-03 unsatisfiable; current region selected by the caller, not the DUT (high) | AoU-03a (max temperature) / AoU-03b (min temperature; v3 needs two inputs, DEV-06); AoU-14 and TSR-OCUR-06 (calibration scheduling outside the DUT, missing, DEV-07); SWSR-OCUR-01/-02 "for the active calibration region"; MISSION kept inside one region; REG-LT labelled | 2.5, 5.6, 5.8, 6.4 |
| 8 | Applicability limits silently remove credited rows; x.999 bounds (medium) | Credited tier-2 rows cover the full domain (no current/SOC limits, temperature [−100, 200] °C, current rows split into half-open regions with `max_exclusive`); SR-09 coverage rule; loader change is a must item | Document 2, 8.4, 9.1, 9.2 |
| 9 | Calibration shared by DUT and oracle; no threshold/hash check; AoU-07 "partly" (medium) | SR-10 (threshold equality incl. per-region currents), SR-11 (config hash binding, `config_binding`); report sentence on review-only calibration values; FSR-SENS-02a (per-tick, NEW-CHECK) / 02b (block integrity, OUT); AoU-07 without "partly"; calibration mutants | 1.2, 5.5, 7.4, 8.4 |
| 10 | Non-atomic rows; classes mixed in one row; unverifiable rows; tier mismatch for OTS (medium) | TSR-SENS-01a/b, FSR-SENS-01a/b/c, FSR-OTEMP-01..05, TSR-OVCH-03a/b, MB-02a/b, MB-05a/b, HE-12 single exposure (deep-discharge case is HE-04); classes on leaf rows only, SR-02 one class per leaf; FSR-SENS-03 / TSR-SENS-03 marked not yet verifiable; REQ-OTS-TRIP-01 tiers [A] | 3.3, 5.1, 5.3–5.5 |
| 11 | QM children under ASIL goals; FET formula under-classified (medium) | Three link types (parents / related_goals / regulation_refs); credited-only roll-up and inheritance check (SR-02); SR-03 only for credited rows; TSR-OCUR-05 moved under the regulation-driven FSR-OCUR-05; FET formulas linked to TSR-OTEMP-02, TSR-OCUR-02/-03, TSR-PROP-01; SWSR-OVDCH-05 raised to C | 5.1, 8.2, YAML |
| 12 | Per-ASIL profile applied to rows instead of the unit; omitted methods without rationale; Table 10 cited (medium) | Unit-level profile U1–U7 (ASIL D, once per build) and requirement-level profile; omitted methods with one-line rationale; integration (cl. 10) "not meaningful for one unit"; Table 10 references removed; [A] note on SIL in the 9.4.5 / 10.4.7 notes | 7.1, 7.2, 7.7 |
| 13 | Timing counts one tick twice; float equality; hold check against the wrong budget (medium) | Timing diagram; n_sw = N + d; B_sw = 4 ticks; T1/T2 in integers; hold K = 1 with an explicit degraded budget and an approved exception; tier-1 reaction corrected to 5.1 s / 2.1 s; test 4 changed | 4.3, 4.5, 4.7, 9.5 |
| 14 | FTTI rationale relied on the unverified 3 s; SG-OTEMP vs NHTSA 500 ms unexplained (medium) | Verified range 0.1–1.0 s; SG-OVCH 800 ms (ASIL D source), others 1.0 s (Marcos, with his rationale); NHTSA 500 ms reference point explained; sensitivity table for 0.5 / 0.8 / 1.0 s | 4.3.2, 4.3.4 |
| 15 | Annex 9K criteria misused as "imminent"; 5-min statement wrong (medium) | The "imminent" criterion is withdrawn; the propagation warning uses Annex 9K para 5 with its 3-s duration and AND structure; 03-series, 05-series and GB 38031 timing stated separately | 4.7, 6.3 row 9, 6.4, TSR-WARN-02 |
| 16 | Quote and procedure errors (medium) | 6.7.2.1 03-series list, 6.11 (d) verbatim, "(고전원만 해당)" restored, REG-OCC on 9J para 5, one declared maximum charge current (9.70 A, AoU-12): REG-OVC-A follows 9G 3.2.4 and REG-OVC-B is a labelled stress variant (the reviewer's suggested label was not adopted because the declared value, not the label, removes the conflict) | 6.3, 6.4, 6.5, regulation map |
| 17 | Wording that reads as compliance (medium) | Part 3 cl. 5–7 = not applicable in SIL in both files; forbidden-word lists (EN/KR, quote-aware); `sil_role: partial_proxy`; roles "safety-concept owner (team role)" and "requirements owner (team role)"; fixed Korean glossary with a test | section 0, 1.3, 8.5, 9.5, D-17 |
| 18 | Restated ISO table cells (medium) | Recommendation-level column removed from 7.2; sum shortcut removed from 3.1 ("ASIL per Table 4"); definitions paraphrased; research notes declared internal (D-18) | 1.6, 3.1, 4.1, 7.2 |
| 19 | Missing hazards and requirements; HARA method errors (medium) | FSR-INIT-01/-02 (start-up, power-down), FSR-OTEMP-05 and FSR-OVDCH-04 (parked monitoring), FSR-ACT-01..03 (stuck switch, second path, breaking capability), FSR-DIAG-02 (latent-fault tests every 8 h or before each charge), FSR-SENS-05 (polarity, stale data); HE-03 rationale implementation-free; HE-18 (MB-03 × OS-13, battery-state rule); FSR-SHOCK-01 (crash) / -02 (insulation: warn, disconnect when stationary); safety validation criteria placeholders | 3.4, 5.3, 5.9 |
| 20 | T5 called an FTTI (low) | renamed time-to-limit (TTL), input to the latent-fault FDTI only | 4.5 |
| 21 | Decomposition and SEooC wording (low) | decomposition explained as impossible (tier 1 cannot meet the goal alone; same unit and sensing); SEooC described as "resembles", with the validation of AoUs listed as not applicable in SIL | 2, 4.4 |
| F1 | Feasibility: classification text and "DUT" in the oracle view of Document 2 | Document 2 texts rewritten; SR-13 and test 6 cover every row | Document 2, 8.4 |
| F2 | Feasibility: schema 1.0 rejects the new reqset keys; scenario ids repeat across sets; CHK-FS-AFTER bound to REQ-FS-AFTER-01 | guardrails, SR-14, binding by kind | 9.1, 9.4 |
| F3 | Revision 2 self-check | `_rev2_work/check_concept.py` on the final YAML: no dangling link, no ASIL inversion on credited links, one class per leaf, SR-03/-04/-05/-09/-10/-12 hold, Document 2 free of classification text; read-only run of Document 2 against the repository (`_rev2_work/feas_rev2.py`): loads with 17 usable rows, 1.0 loader fails at 25 °C as predicted, 1.1 rule emulated gives 166 PASS / 8 INCONCLUSIVE (by design) on 174 Tier A scenarios | 5.7, 7.2, 9.1 |

### Revision 3 (2026-11-08)

Revision 3 records the team lead's decisions of 2026-11-08 (decisions.md). No value changed except
CUVS; everything else was accepted as written.

| # | Decision | What changed | Where |
|---|---|---|---|
| R3-1 | all (D-02..D-20) | Header, status notes and tags: decided values are approved team values; [DRAFT] stays only on items decisions.md lists as still DRAFT or open (latent-fault FDTI, the TBD fields of the v3 planned rows, 7.4, 7.6, 7.7b); the disclaimer (English and Korean) now says "team-authored assumptions, each marked as approved or DRAFT" | header, 0, 1.1–1.3, 1.5, 2.5, 3, 3.2, 3.4, 4.2–4.4, 4.7, 5.1, 5.3–5.5, 6.4, 7.1, 7.3, 7.7, 8.6 |
| R3-2 | D-03 (Q1, Q2) | CUVS 2.10 V → **2.44 V** wherever it is the tier-2 detection threshold, with the new derivation (team lead's value; SR-05 margin 0.44 V ≥ 0.06 V); 2.10 V stays only as history (the recommendation, the revision-2 runs); tier-1 CUV 2.50 V, hazard limit 2.00 V and latch 2.01 V unchanged; N = 3 confirmed | 4.2, 4.4, 4.6, 5.4 TSR-OVDCH-01, 5.5 SWSR-OVDCH-01, 5.7, 6.4 REG-ODC, 10 |
| R3-3 | D-20 (new) | New subsection 4.4.1: threshold precedence, display, safety envelope with the bound table per channel, abnormal setting with its own FAIL check row, hazard limits, platform rule; marks in 8.3; 9.6 Phase 1 item 13 (priority and estimate proposed by Claude); section 10 row D-20 | 4.4.1, 8.3, 9.6, 10 |
| R3-4 | D-03 | The known SG-PROP consequence of CUVS 2.44 V (60 mV band below CUV) is recorded; A-28 is weaker for the under-voltage channel | 4.4, 4.7, App B |
| R3-5 | D-04, D-16 | FTTI, budget and the hold exception marked approved; 4.7 marked decided (option a) | 4.2, 4.3.1–4.3.3, 4.7 |
| R3-6 | D-05, D-06, D-08 | Driver rule (QM, revisit condition); 6.2 decided; 6.3 row 8 shows "missing" without the OT-bit option | 5.1, 6.2, 6.3 |
| R3-7 | D-07, D-09, D-11, D-19 | 4.7 last paragraph; roadmap column in 5.6; resolutions of DEV-01, DEV-08 and DEV-09; Phase 3 scope note; scheduler effort reconciled between 9.4 and 9.6 | 4.7, 5.6, 5.8, 9.4, 9.6 |
| R3-8 | D-10 | Secondary-source numbers marked "secondary source, to verify" and checked against a university-library copy before the final report; one merged new-item list | 1.6, 7.1, 7.2, 8.1, 9.4, App B A-21 |
| R3-9 | D-12 | Version-bound approvals with `decision`, one entry per item; the team lead holds both roles; approved badge until the Phase 2 hash check | 8.3, 8.5, 9.2 |
| R3-10 | D-14 | U4 timing aligned to Phase 2; analyser named after a trial; clang/LLVM MC/DC (installing it needs approval) | 7.1, 7.2, 7.3, 7.7a, 7.7c |
| R3-11 | D-15 | The Phase 2 row lists the 8 rows and 11 citations (REQ-CUV-TRIP-01 added on 2026-11-09) | 9.6 |
| R3-12 | D-17 | 9.5 test 8 aligned to the YAML lists; verdicts stay in English | 0, 9.5 |
| R3-13 | D-18 | Working inputs kept in `C:\Work\BMS_SILS\safety_research_internal\`; redaction and sharing rule; Phase 0 notes the action as done | header, 1.6, 9.6 |
| R3-14 | all | Section 10 gets the column "Decided 2026-11-08"; Appendix B gets the column "Decision of 2026-11-08"; the YAML companion gets the approval records with content hashes | 10, App B, YAML |
| R3-15 | record corrections of 2026-11-09 (decisions.md) | After three reviews: Claude's choices and proposals marked as such (priority and estimate of item 13, the v2 realisation of D-20 and what the abnormal-setting rows judge, the approval storage form); provenance of the D-20 English text; 4.4.1 current hazard cells, rounding fact and open points; 5.7 repeat split between items 3 and 7; 7.2 cl. 10 status left to D-10; 8.5 status wording and the transcription of the approval entries; 9.6 item 2 precondition; D-15 scope 8 rows / 11 citations; section 0 "except the items marked [DRAFT]". No decided value changed | header, 0, 4.4.1, 5.7, 7.2, 8.5, 9.6, 10, App B, App C |
| R3-16 | team lead decisions and record corrections of 2026-11-10 (decisions.md) | Team lead decisions of 2026-11-10 (the recovery of a typed tier-2 trip moves with the trip; the evidence-scope change for trip-side checks of REC scenarios is planned; ISO 26262-8 cl. 6 is partial). Stale statements corrected after the Phase 1 core was implemented: the confirmation of the approval entries and of the D-20 wording on 2026-11-09, the hash and version check of the loader and SR-08, and what is implemented. No decided value changed | header, 1.1, 4.4.1, 8.5, 9, 9.6, 10, App C |
