# Contracts of the BMS SILS platform

## 한국어 요약

이 폴더는 모듈 사이에 오가는 데이터 형식(계약)의 단일 보관소입니다(모듈 M01 CON). 계약마다 id
`bms-sils/<이름>/<버전>`, 만드는 쪽(생산자), 읽는 쪽(소비자), 상태(시행 중 / 초안 / 예정)가 있고, 아래 표에 33개 전부를
적었습니다. 25개는 오늘 이미 쓰는 형식에 이름과 문서를 붙인 것이고(재사용), 7개는 새 계약이며, 열 파라미터 형식 1개는
열 모델이 생길 때 추가됩니다. S1(2026-11-11)에서는 코드는 한 줄도 바꾸지 않고 다음을 적었습니다: 오늘 코드 그대로의
job/1과 JSON 스키마(팩 구성·초기 상태 구획 포함), 시나리오 형식과 증거 키(scenario/1), 식별된 셀의 플랜트 파일과 셀
구조체(plant-file/1), 초기 상태 형태 테스트 벡터, signals.csv·plant.csv·result.json 규칙, 검사 id 등록부(CHK-PACK은
예약), 모듈 지도, 그리고 초안 3개(플랜트 포트 1.0, 팩 플러그인 매니페스트 1, 배치 파일 머리말 1).
초안은 아직 어떤 코드도 쓰거나 검사하지 않습니다. `tests/python/test_contracts.py`가 기록된 실제 파일들이 이 계약에 맞는지
확인합니다. 계약을 바꿀 때는 버전과 변경 기록을 함께 고치고, 생산자와 소비자를 한 풀 리퀘스트에서 바꿉니다.

## What is here

| path | contract | status |
|---|---|---|
| [`job/1/`](job/1/README.md) | C05 job/1 with the pack-section partitions C06 (configuration) and C07 (initial state) and the job part of C08 (stimulus): README, `job.schema.json`, CHANGELOG | in force (today's format) |
| [`scenario/1/`](scenario/1/README.md) | C04 scenario record (ScenarioSpec YAML) and evidence key, with the scenario part of C08: README, `scenario.schema.json`, CHANGELOG | in force (today's format) |
| [`plant_file/1/`](plant_file/1/README.md) | C03 plant files of the identified M50T cell and the MATLAB cell struct: README, `plant_file.schema.json`, CHANGELOG | in force (today's format) |
| [`testvectors/initial_state_shapes.json`](testvectors/initial_state_shapes.json) | C07 shape rule: cases with what each of today's readers does and the planned INIT decision | in force for today's readers; the INIT decision is a draft |
| [`signals_csv/1/`](signals_csv/1/README.md) | C14 signals.csv: README, `columns.yaml`, CHANGELOG; part 1.1 `telemetry.csv`: `telemetry_columns.yaml`; part 1.2 `commands.csv` and `report.csv`: `commands_columns.yaml`, `report_columns.yaml` | in force |
| [`plant_csv/1/`](plant_csv/1/README.md) | C15 plant.csv: README, `columns.yaml`, CHANGELOG | in force (1.1 columns reserved, draft) |
| [`result_json/1/`](result_json/1/README.md) | C16 result.json: README, `result.schema.json`, CHANGELOG | in force (1.1 blocks draft) |
| [`check_registry.yaml`](check_registry.yaml) | C17 check ids, reason codes and verdicts | in force; CHK-PACK reserved |
| [`modules.yaml`](modules.yaml), [`modules/1/`](modules/1/README.md) | C32 module map (design Appendix A) and its spec (README, CHANGELOG) | in force |
| [`plant_port/1.0/`](plant_port/1.0/README.md) | C26 plant port: README, `reserved_names.yaml`, CHANGELOG | **draft, not enforced** |
| [`pack_plugin/1/`](pack_plugin/1/README.md) | C27 pack-plugin manifest: README, `manifest.schema.json`, CHANGELOG | **draft, not enforced** |
| [`layout/1/`](layout/1/README.md) | C28 layout-file header: README, `layout.schema.json`, CHANGELOG | **draft, not enforced** |

## Conventions (design section 3.1)

- Each contract has an id `bms-sils/<name>/<major.minor>` and lives in `contracts/<name>/<version>/` with a README
  (with a Korean summary), a JSON Schema where the data is JSON or YAML, rules in YAML where the data is CSV, and a
  CHANGELOG. Tests validate real files against it.
- The producer owns a contract. The plant port is the exception: its consumer (LOOP, the lead) owns it, because it
  states what the loop needs.
- Minor version = new optional fields that mean nothing when absent; a file uses a minor version only when it uses one
  of its features, so today's files keep their bytes. Major version = anything else; it needs a team-lead decision, and
  producer and consumers change in one platform pull request (plus a pack release when the pack side changes).
- Readers accept every older minor version and refuse an unknown major version with an English message before MATLAB
  starts. Today this does not hold yet (DEBT-14): unknown scenario, pack and stimulus keys are dropped or passed through
  and ignored, and an error found inside MATLAB ends as CHK-ENGINE SIMULATION_ERROR with exit 0. From S3d a Python key
  check refuses unknown keys in every job/1 section before MATLAB with the reserved check CHK-PACK (reason codes
  PACK_CONTRACT and CONTRACT_VERSION; `run-b` and `suite-b` exit 2).
- A new optional scenario field is left out of `ScenarioSpec.to_dict` while it holds its default, so evidence keys do
  not move.
- Status words of this folder: **in force** (describes today's files and code; the tests check real files against
  it), **draft** (agreed shape for a later step; no code writes, reads or enforces it yet), **planned** (no text yet;
  the step that writes it is named).

## All contracts (design section 3.2)

Where a contract keeps its specification outside this folder, the spec column names that place; "planned" names the
folder a later step writes.

| ID | contract | version | producer | consumers | reused / new | status | spec |
|---|---|---|---|---|---|---|---|
| C01 | requirement set | `bms-sils/requirement_set/1.1` | REQ (lead) | ORC (`oracle_view` rows only), GEN, DCFG, SAF, JDG, RPT, UI | reused | in force | `requirements/schema/requirement_set.schema.json` |
| C02 | safety concept | `bms-sils/safety_concept/0.3` | lead | SAF, REQ loader | reused | in force | `requirements/schema/safety_concept.schema.json` |
| C03 | plant files and cell struct | `bms-sils/plant-file/1` (identification model v2 layout; the files carry no format key) | CELL | PACK (through the kernel), GEN, INIT, RPT, UI; JDG through result.json `cell_validity` | reused | in force | [`plant_file/1/`](plant_file/1/README.md); details in `docs/identification_m50t.md` |
| C04 | scenario (ScenarioSpec YAML) and evidence key | `bms-sils/scenario/1` (+ the optional segment key `commands` and, for Tier B, `stimulus.commands` since 2026-11-14); each file has its own `version`; key (reqset id, scenario id, sha256) | SCN, GEN, UI | RUN, LOOP, JDG, EVD, SAF | reused | in force | [`scenario/1/`](scenario/1/README.md); evidence keys pinned by `tests/python/test_scenario_hashes.py` (S1) |
| C05 | job | `bms-sils/job/1` (+ optional `dut.reset_entry`, `dut.telemetry_entry` since 2026-11-13; +1.1 additive, draft) | LOOP | `run_job.m`, PACK (through the kernel), ORC (pack and stimulus as declared conditions), RPT, EVD | reused + additive | in force | [`job/1/`](job/1/README.md) |
| C06 | pack-configuration partition of `job.pack` | part of C05 | PHOST | LOOP, PACK, ORC (`unequal_cells`, ns and np in applicability) | reused keys, partition named | in force | [`job/1/`](job/1/README.md) |
| C07 | initial-state partition of `job.pack` | part of C05 | INIT | PACK, ORC (applicability SOC, validity gate), RPT, SAF | reused keys, partition named | in force | [`job/1/`](job/1/README.md), [`testvectors/initial_state_shapes.json`](testvectors/initial_state_shapes.json) |
| C08 | stimulus | part of C04 and C05 | SCN | LOOP, DUT (Tier A), ORC (`hold_schedule`) | reused | in force | [`job/1/`](job/1/README.md) (job part), [`scenario/1/`](scenario/1/README.md) (scenario part) |
| C09 | fault (scenario form and engine form) | 1 (+2 additive later) | SCN, GEN, UI | FLT, LOOP (injector), DUT (Tier A), RPT, SAF | reused | in force | engine form in [`job/1/`](job/1/README.md); folder `fault/1/` and `testvectors/faults.json` planned (FLT) |
| C10 | DUT interface v2 | v2 (+ the optional reset and telemetry entries since 2026-11-13) | lead | DUT, LOOP (C Caller), ORC (slot order, mask bits) | reused | in force | `dut/interface/bms_dut_v2.h`, `bms_dut_v2_reset.h`, `bms_dut_v2_telemetry.h`, `docs/dut_interface.md` |
| C11 | DUT descriptor | 1 | DUT (`describe_folder`), UI | DUT, LOOP | reused | in force | today `bms_core/dut_build.py`, `bms_core/tier_b.py:preflight_dut`; folder `dut_descriptor/1/` planned |
| C12 | DUT parameters | 1 | DCFG, SAF (`settings.dut_configs`) | DUT (Tier A), LOOP (`job.dut.params`); never ORC | reused | in force | today `bms_core/dut_config.py`; folder `dut_params/1/` planned |
| C13 | DUT build record | `bms_sils.dut_build_record/1` (+ blocks `internal_state` and `telemetry` since builder 1.3.0 and 1.4.0) | DUT (`bms_core/dut_build.py`; since 2026-11-22 also `bms_core/dut_build_clang.py`, the same record with `builder.module` naming it, and for its builds with coverage (builder 1.1.0) the block `coverage` {`tool` llvm, `flags`, `link_flags`, `exports`, `runtime`}) | DUT, EVD, UI, LOOP (the optional entries of the job) | reused | in force | `bms_core/dut_build.py`, `bms_core/dut_build_clang.py` |
| C14 | signals.csv | 1 (+1.1 additive: the optional file telemetry.csv; +1.2 additive: the optional files commands.csv and report.csv) | LOOP (Tier B), DUT Tier A runner (Tier A) | ORC (`SignalLog.from_csv`), RPT, compare tools; telemetry.csv, commands.csv, report.csv: RPT only | reused, unchanged | in force | [`signals_csv/1/`](signals_csv/1/README.md) |
| C15 | plant.csv | 1 (+1.1 columns, draft) | LOOP | ORC (`physical`, `plant_validity`, `safety_checks`), JDG, RPT | reused + additive | in force | [`plant_csv/1/`](plant_csv/1/README.md) |
| C16 | result.json | 1 (+ optional `dut.reset_entry`, `dut.telemetry_entry`, `artifacts.telemetry_csv` since 2026-11-13; +1.1 blocks, draft) | LOOP (every key, the cell facts included); from S3 also the plugin's `plant` block | JDG, EVD, RPT, UI, `adapters.normalise_engine_notes`, `classify_engine_error` | reused + additive | in force | [`result_json/1/`](result_json/1/README.md) |
| C17 | CheckResult, check ids, reason codes | 1 | ORC, JDG, RUN, SAF | EVD, RPT, SAF, compare tools | reused | in force | `bms_core/oracle/checks.py:CheckResult`, [`check_registry.yaml`](check_registry.yaml) |
| C18 | run conditions and applicability record | 1 | ORC | run record `results.applicability` | reused | in force | `bms_core/oracle/applicability.py` |
| C19 | run_record.json | Tier A shape and Tier B shape (+ since 2026-11-24 the optional file recovery_advice.json next to it in a closed-loop run folder, `bms-sils/recovery-advice/1`; the record itself has no key for it) | EVD; the optional file: RUN (`bms_core/recovery.py`) | SAF (`read_evidence`), RPT, UI, compare tools; the optional file: CLI, RPT, UI | reused | in force | key sets pinned in `tests/python/test_safety_suite_integration.py`; schema planned (S12); the optional file: [`recovery_advice/1/`](recovery_advice/1/README.md) |
| C20 | suite_result.json and .jsonl | 1 | EVD (the .jsonl lines are written by `cli.py:cmd_suite` and `cmd_suite_b` with different fields) | SAF, RPT, UI, compare tools | reused | in force | `bms_core/evidence/suite.py`; schema planned (S12) |
| C21 | D-20 settings record | `bms-sils/settings/1` (effective sets FORMAT settings-1.3) | SAF | RUN, EVD, RPT | reused | in force | `bms_core/settings.py` |
| C22 | safety evidence | `bms-sils/safety-evidence/1` | SAF | RPT | reused | in force | `bms_core/safety_rollup.py` |
| C23 | kill matrix | 1 | EVD | RPT | reused | in force | `reports/kill_matrix.json` |
| C24 | compare reports | `bms-sils/compare-suites/1`; `compare-closed-loop/1` | `compare_suites.py` (EVD), `compare_closed_loop.py` (RUN tool, S1) | gates, lead | reused (+1 tool) | in force | `tools/regression/` |
| C25 | harness identity and workspace-variable list | builder 0.4.0 | LOOP | healthcheck, tests, result.json `harness` | reused (+pack identity from S3) | in force | `engine/+bms_engine/build_harness.m` header and signature (l.127-131); loop variables in [`plant_port/1.0/reserved_names.yaml`](plant_port/1.0/reserved_names.yaml) |
| C26 | plant port | `bms-sils/plant-port/1.0` | the lead (spec); implemented by PACK | LOOP | new | **draft** | [`plant_port/1.0/`](plant_port/1.0/README.md) |
| C27 | pack-plugin manifest | `bms-sils/pack-plugin/1` | PACK | PHOST, LOOP, UI, RPT | new | **draft** | [`pack_plugin/1/`](pack_plugin/1/README.md) |
| C28 | layout header | `bms-sils/layout/1` | LAYOUT | PACK (body), PHOST (pre-flight), UI preview, RPT; never ORC | new | **draft** | [`layout/1/`](layout/1/README.md) |
| C29 | plugins lock | `bms-sils/plugins-lock/1` (`plugins.lock.json`, platform root; owned by PHOST) | the import tool (RUN tool) | PHOST registry, LOOP, healthcheck, pytest lock check | new | planned (S3) | `plugins_lock/1/` planned |
| C30 | platform lock | `bms-sils/platform-lock/1` (`platform.lock`, pack repository root) | Claude in the pack repository, on the lead's instruction | `tools/pack_check.ps1` | new | planned (S2) | `platform_lock/1/` planned |
| C31 | pack conformance report | `bms-sils/pack-conformance/1` | the kit (PHOST MATLAB levels, run by the RUN tool `check_pack_plugin.py`) | import gate, release notes, lead | new | planned (S2b/S3) | `pack_conformance/1/` planned |
| C32 | module map | `bms-sils/modules/1` | lead | `test_module_boundaries.py`, both `CLAUDE.md` files | new | in force | [`modules.yaml`](modules.yaml), [`modules/1/`](modules/1/README.md) |
| C33 | thermal parameters (only with a thermal pack) | `bms-sils/thermal-params/1` | PACK (teammate) | its own plugin; `thermal_validity` echoed into the `plant` block | new, later | planned (with a thermal model) | pack repository `plugins/<id>/data/thermal/` |

Count: 25 contracts are today's formats given an id and a written place (C01-C25), 7 are new (C26-C32), plus one
pack-owned data format that appears only with a thermal model (C33).

## Changing a contract (CLAUDE.md, rule 9.2-2)

- Bump the version and add a CHANGELOG entry; change producer and consumers in the same pull request; write a note for
  the teammate when the pack side is affected.
- A pack-facing contract (C26, C27, C28, C29, C30, C31, C33) also needs a new platform tag and a `platform.lock` move
  in the pack repository.
- A new check id, reason code or verdict of a check id needs its entry in `check_registry.yaml` in the same change.
- Gates: G-PY (`tests/python/test_contracts.py`) and G-BOUNDARY.

## What `tests/python/test_contracts.py` checks

- The schemas of this folder are valid JSON Schema (2020-12); the draft schemas accept the examples of their READMEs.
- job/1 accepts every `job.json` of `tests/fixtures/rejudge`, `tests/fixtures/closed_loop_baseline` and
  `evidence/2026-11-06`, the MATLAB smoke job, and the job today's `scenario_to_job` builds from every committed Tier B
  scenario; all of them use only the documented keys.
- scenario/1 accepts every committed scenario file (`scenarios/**/*.yaml`, the 9 baseline extras and, since
  2026-11-30, the 11 closed-loop scenarios generated on stage S5 that `tests/fixtures/generated_b_s5` keeps); their
  `generator`, `pack` and `stimulus` use only documented keys; the reader keeps every evidence key through
  `to_dict` and `from_dict`; the schema's input names, fault kinds and `expect` values equal the code's.
- plant-file/1 accepts the seven stage files and the two companion files of `engine/plant/`; the table sizes agree with
  the breakpoints; the Python reader loads every stage; no `m50t_s0.json` is shipped.
- The column rules hold for every `signals.csv` and `plant.csv` of those run folders (and the oracle's replay
  fixtures); result.json validates and agrees with its logs.
- The check registry covers every check id the code can emit and every check id, reason code and verdict recorded in
  `evidence/2026-11-06`, the re-judge fixtures and the baseline; no listed id is stale.
- The initial-state vectors match today's readers; canonical forms mean the same to every reader.
- The reserved names of the plant port equal the variables `build_harness.m:assign_defaults` sets.
- The module map's paths and names exist.
- No text of this folder holds a forbidden word of `bms_core.safety_vocab.find_forbidden` (decision D-17), and
  neither do `CLAUDE.md`, `docs/architecture_modules.md`, `docs/architecture.md` and the baseline fixture's README.
- Git ignores no file of this folder and of `tests/fixtures/` (where the tree is a git working tree).
