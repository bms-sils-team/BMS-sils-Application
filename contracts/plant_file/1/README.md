# plant_file/1: the plant files of the M50T cell and the cell struct

## 한국어 요약

LG INR21700-M50T 셀 모델의 식별 결과 파일(`engine/plant/*.json`)과 MATLAB 판독기가 만드는 셀 구조체를 적은 계약
C03입니다. 파일에는 형식 키가 없고, 배치는 식별 모델 v2(`docs/identification_m50t.md`)의 것입니다. S1(2026-11-11)은 이
배치에 `bms-sils/plant-file/1`이라는 이름을 붙였을 뿐, 코드와 파일은 한 바이트도 바뀌지 않습니다. 단계 파일
`m50t_s1.json`~`m50t_s7.json`은 SOC 표(OCV, R0), RC 쌍(0~2개), S6의 히스테리시스, 엄격한 구간별 유효범위 지도
(`validity`), 출처(`identified_from`)를 담습니다. 함께 있는 `m50t_spread.json`(셀 간 편차)과 `shipped_stage.json`(시연에
쓰는 단계의 결정)도 이 계약에 넣었습니다. 파일은 식별 연구만 다시 만들고(`test_ident_m50t_real.m`이 바이트 단위로 확인),
손으로 고치지 않으며, `m50t_s0.json`은 두지 않습니다. 커널은 읽은 셀 구조체에서 `cell_validity` 등 셀 사실을
result.json에 쓰고, 판정의 유효범위 게이트는 그것만 읽습니다. 테스트가 9개 파일 모두가 스키마를 지키는지 확인합니다.

2026-11-30에 단계 파일 `m50t_s7.json`이 더해졌고(배치는 그대로, 히스테리시스 없음) `shipped_stage.json`은 S7을
가리킵니다. S1~S6 파일의 `identified_from.shipped_stage`는 여전히 "S5"입니다. S1~S6 안에서의 규칙 3 결정이고, 이
파일들의 바이트를 바꾸지 않으려고 그대로 두었습니다. 실행이 쓰는 단계는 `shipped_stage.json`의 값뿐입니다.

## Status and identity

| item | value |
|---|---|
| contract | C03 `bms-sils/plant-file/1` (plant files and cell struct); the files carry no format key: their layout is that of identification model v2 (`docs/identification_m50t.md`) |
| status | in force: this text describes the files and readers at `b6c25e8`; the readers check part of it (below). The stage file of S7 was added on 2026-11-30 (`ab2cc59`), in the same layout |
| schema | [`plant_file.schema.json`](plant_file.schema.json) (`$id` `bms-sils/plant-file/1`): the root describes a stage file; `$defs/spread` and `$defs/shipped_stage` the two companion files |
| files | `engine/plant/m50t_s1.json` .. `m50t_s7.json` (stage files; `m50t_s7.json` since 2026-11-30), `m50t_spread.json`, `shipped_stage.json` |
| producer | CELL, on the lead's laptop only: `bms_engine.ident.run_m50t_study` (stage files and, through `select_shipped_stage`, `shipped_stage.json`), `bms_engine.ident.run_m50t_spread` (`m50t_spread.json`) |
| readers | MATLAB `bms_engine.m50t_cell_params(stage)` (the cell struct the kernel hands to the pack); Python `bms_core/generator_b.py` (`load_stage_plant`, `StagePlant`, `available_stages`, `shipped_stage`, `default_stage`, `load_spread`); `bms_core/report/render.py` (`plant_validity_context`); the app (stage list) |
| consumers | PACK (through the kernel), GEN, INIT, RPT, UI; JDG only through the cell facts the kernel writes into result.json (`cell_validity`, `cell_capacity_ah`, `cell_stage`, C16) |
| owner | the lead (CELL) |

## Stage file `m50t_<stage>.json`

N = the number of SOC breakpoints (25 in every committed file), M = the number of temperature breakpoints (3).

| key | type | meaning |
|---|---|---|
| `stage` | `S1` .. `S7` | the identification stage |
| `source` | string | what the tables were identified from |
| `capacity_ah` | number | the model capacity |
| `soc_bp` | N numbers in [0, 1] | SOC breakpoints |
| `temp_bp_k` | M numbers | temperature breakpoints (273.15, 298.15, 318.15 K); the identified values are replicated over them, because temperature is not identified |
| `ocv_v`, `r0_ohm` | N rows of M numbers | OCV and R0 tables |
| `n_rc` | 0, 1 or 2 | the number of RC pairs |
| `r_rc_ohm`, `tau_rc_s` | `n_rc` rows of N numbers | RC resistances and time constants |
| `r1_ohm`, `tau1_s` | N numbers | the first RC pair once more (the v1 layout's fields, kept when `n_rc` >= 1) |
| `has_rc` | boolean | `n_rc` >= 1 |
| `v_range_v` | [min, max] | the voltage range of the cell block; `null` stands for an open upper bound (JSON has no Inf; the MATLAB reader turns it into Inf) |
| `notes` | string | what the stage adds |
| `hysteresis` | object, S6 only | the one-state OCV hysteresis: `model` (`oneStateModel`), `max_v` (N numbers or one), `instantaneous_v` (0 in the identified stage), `rate`, `initial_state` (in [-1, 1]; the state of a job without `pack.initial_hysteresis_state`) |
| `validity` | object | the strict per-bin validity map (below) |
| `identified_from` | object | provenance (below) |

`validity` (rule "strict-per-bin v2", fixed 2026-11-02; `docs/architecture.md`, "Plant validity gate"): `rule`,
`rule_text`, `map` (the validated SOC bins: `soc_lo`, `soc_hi`, `c_rate_lo`, `c_rate_hi`, `n_counted`, `holdouts`),
`empty` (no bin validated), `coverage` (sum over validated bins of 0.1 x the C-rate range width), `temperature_c`
([25, 25]: temperature is not identified), `basis` (every failing counted pair), `bins` (every SOC bin with
`validated`, `n_assessed` and `reason`), `legacy_union_box` (the lenient box of the earlier rule, for reference only,
never used by the gate) and `derived_by`.

`identified_from`: `generator`, `study_folder` (repository-relative), `study_file`, `options`, `dataset_doi`,
`holdout_dataset_dois`, `reference_dataset_dois`, `rule4_decision` (the content of the rule-4 record: `record`,
`criterion_version`, `counted_cells`, `cell_type_uncertain_cells`, `derived_by`), `inputs` (35 records, each `role`
and `sha256`), `first_stage_passing`, `shipped_stage` and `note`. The files hold no wall-clock time and no machine path
(design rule R12), so code and data alone fix their bytes.

`identified_from.shipped_stage` is provenance: the rule-3 decision of the study as the file records it. In the files
of S1 to S6 it is `S5`, the decision among S1..S6 as it stood until S7 was added on 2026-11-30; the value was kept so
that these six files kept their bytes. In the file of S7 it is `S7`, the decision among all stages, and the `note` of
that file says so. No reader takes the stage of a run from this key: the stage a run uses when its job names none is
the one of `shipped_stage.json` (below).

## Companion files

- `m50t_spread.json`: the measured cell-to-cell spread of 25 cells: `n_cells`, `capacity_pct_std`, `r0_pct_std`,
  `r1_pct_std`, `tau1_pct_std`, `rc_pct_std`, `tau_pct_std`, `two_rc` (the two-pair fit), `rc_definition`, `source`,
  `citation` (datasets and their licence), `identified_from` and `groups` (per experiment). `load_spread` reads the
  capacity, R0, RC-resistance and RC-time-constant spreads; the generator draws the deviations of
  SCN-CL-COV-NSNP-SPREAD-01 from them.
- `shipped_stage.json`: the stage the closed loop uses when a job names none (rule 3): `stage`, `validity_empty`,
  `coverage_by_stage`, `n_validated_bins_by_stage`, `h1_pass_stages`, `basis`, `rule`, `derived_by` and
  `rule4_sensitivity`. Today `S7` (since 2026-11-30; `S5` before).

## The cell struct (MATLAB)

`bms_engine.m50t_cell_params(stage)` reads `engine/plant/m50t_<stage>.json` (or `File = ...`) and returns the cell
struct the kernel hands to the pack: the file's tables (`ocv_v`, `r0_ohm` as N x M), `n_rc`, `has_rc`, `r_rc_ohm`,
`tau_rc_s` (n_rc x N), `r1_ohm` and `tau1_s` (when `n_rc` >= 1), the normalised `hysteresis` (always present; model
`none` and zeros when unused), the N x M harness tables (`r1_table_ohm`, `tau1_table_s`, `r2_table_ohm`, `tau2_table_s`,
`hyst_max_table_v`, `hyst_inst_table_v`, `hyst_rate_table`, `hyst_initial_state`; unused parts get electrically
negligible values), `v_range_v` (`null` read as Inf), `stage`, `source` (`file:<path>`), `source_citation` (the file's
`source`), `validity`, `notes`, `file` and `file_sha256` (the SHA-256 of the exact bytes read). It also reads the v1
layout (`has_rc` with `r1_ohm`, `tau1_s` and no `n_rc`), which no committed file uses. S0 is built in that function
from the datasheet (no file, no validity; `operating_window` for information only), and no `m50t_s0.json` is ever
shipped, because it would replace the built-in S0.

The reader refuses (MATLAB error `bms_engine:cellParams`) an `n_rc` outside 0..2, RC tables of the wrong size or
with non-positive values, a hysteresis model other than `none` or `oneStateModel`, negative hysteresis voltages, a
non-positive rate and an initial state outside [-1, 1]. The kernel writes the `cell_*` facts of result.json
(`cell_validity`, `cell_capacity_ah`, `cell_stage`, `cell_file`, `cell_file_sha256` and the others of C16) from the
struct it loaded; no pack plugin writes or widens them (design M03, M11, C16).

## Rules

- Plant files are written only by the identification study on the lead's laptop and checked byte for byte by
  `engine/tests/test_ident_m50t_real.m` (all 9 files); never by hand.
- Thermal data never goes into these files (it is pack-owned data, C33).
- After a change of the files: regenerate `scenarios/generated_b`, then G-CL (design M03).

## Tests

`tests/python/test_contracts.py`: the schema is a valid JSON Schema; the seven stage files validate against it and the
two companion files against its `$defs`; the table sizes agree with `soc_bp`, `temp_bp_k` and `n_rc`; the Python
reader loads every stage; `shipped_stage.json` names a stage file. `engine/tests/test_ident_m50t_real.m` pins the bytes
(MATLAB, G-ML of CELL).
