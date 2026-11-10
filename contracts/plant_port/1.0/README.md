# plant_port/1.0: the port between the closed-loop kernel and a pack plugin (DRAFT)

## 한국어 요약

**초안입니다. 아직 어떤 코드도 이 계약을 쓰거나 검사하지 않습니다.** 플랜트 포트는 폐루프 커널(플랫폼, 팀장)과 팩
플러그인(팀원) 사이의 MATLAB 경계입니다(계약 C26). 플러그인은 `+bms_pack_<id>` 패키지 하나와 함수 다섯 개
(`manifest`, `build`, `defaults`, `variables`, `facts`)를 내놓고, 입력 하나(FET를 거친 전류 지령 `i_cmd_a`)와 출력 두 개
(직렬 그룹 전압 `v_group_v` Ns개, 팩 전류 `i_pack_a`)를 가집니다. 센싱, 결함 주입, DUT 호출, FET 모델, 요청 전류는 모두
플러그인 밖의 플랫폼 블록이므로, 팩 안에 무엇을 넣어도 DUT 루프는 바뀌지 않습니다. 플러그인은 루프 변수(`temp_ts`,
`syn_*`, `inj_*`, `dut_*`, `log_*` 등, [`reserved_names.yaml`](reserved_names.yaml))와 모델 설정을 건드리지 않고,
`result.json`에는 `plant` 블록만 채웁니다. 소비자인 루프가 이 계약을 가지며(팀장 담당), 오늘 팩 코드를 그대로 옮긴
참조 플러그인 `m50t_rc2h` 1.0.0은 S3에서 만들어집니다.

## Status and identity

| item | value |
|---|---|
| contract | C26 `bms-sils/plant-port/1.0` |
| status | **draft, not enforced.** No plugin exists yet: today the pack is spread over `build_pack_library.m`, `build_harness.m` and `run_job.m` (DEBT-10). The S2b bench (on a branch) uses this draft; the seam of S3 makes it the kernel's only way to a pack |
| owner | the consumer LOOP (the lead), the one exception to "the producer owns a contract": the port states what the loop needs |
| implemented by | PACK: the frozen reference plugin `m50t_rc2h` in the platform (`engine/plugins/pack/m50t_rc2h/`, from S3) and the teammate's plugins in the pack repository (`plugins/<id>/`) |
| reserved names | [`reserved_names.yaml`](reserved_names.yaml) |

## The five functions (MATLAB package `+bms_pack_<id>`)

- `m = manifest()`: the content of the plugin's `manifest.json` ([`../../pack_plugin/1/`](../../pack_plugin/1/README.md)).
- `b = build(sys, ns, np, cfg, cell0, lib_dir, structural_sha256)`: adds blocks only below `sys`, the parent the kernel
  gives (`<model>/Pack` from step S3b; the model root in the intermediate step S3a, for the reference plugin only).
  Returns `library`, `blocks` (every block it created) and `ports` {`in_i_cmd_a`, `out_v_group_v`, `out_i_pack_a`, and
  the optional ones}. `structural_sha256` is computed once by PHOST from the manifest's structural options and the
  layout SHA-256; the plugin uses it in its library name and records it in the library sidecar, and the kernel asserts
  that the sidecar matches before it reuses a library or a cached harness. `cell0` is the built-in S0 cell struct the
  library is created with today (`build_harness.m:build_harness` l.123). `lib_dir` is the kernel's library folder
  (today `engine/harness/lib`); the kernel puts it on the MATLAB path, so plugin code needs no `bms_engine` call.
- `d = defaults(ns, np)`: name/value pairs for the model-workspace defaults of every variable the plugin uses.
- `v = variables(cfg, init, cell, ns, np, tgrid)`: name/value pairs that the kernel sets with
  `SimulationInput.setVariable`; every name lies in the manifest namespace.
- `f = facts(cfg, cell, init)`: the plugin's part of the `plant` block of `result.json` (applied features, inputs it
  ignored, warnings, `thermal_validity`). It never returns `cell_*` or any other top-level key: the kernel refuses
  them, because the plant validity gate reads the cell facts and those come from the cell struct the kernel loaded.

## Ports

| port | name | type and unit | meaning |
|---|---|---|---|
| In1 | `i_cmd_a` | double scalar, A | the FET-gated current command, +charge = into the pack's + terminal, held at the tick rate |
| Out1 | `v_group_v` | 1 x Ns double, V, continuous | element k = voltage of series group k, group 1 at the + terminal, measured at the AFE sense points |
| Out2 | `i_pack_a` | double, A, continuous | pack current, +charge = into group 1 |
| Out3 (optional) | `temp_cell_c` | 1 x Ns*Np, degC | cell temperatures, index (k-1)*Np + j |
| Out4 (optional) | `soc_cell` | 1 x Ns*Np | cell SOCs |
| Out5 (optional) | `i_cell_a` | 1 x Ns*Np, A | cell currents |
| In2 (optional) | `t_ambient_c` | scalar, degC, tick rate | ambient temperature (from job/1.1 `stimulus.ambient`) |

The kernel logs Out1 and Out2 into plant.csv (`v_group_<k>`, `i_pack_a`) and, from job/1.1, the declared optional
outputs under the reserved column names of [`../../plant_csv/1/`](../../plant_csv/1/README.md).

## Rules

- The pack current equals the command (ideal current imposition, which REQ-ACT-DELAY-01, CHK-PHYS-CUTOFF,
  CHK-PHYS-RESUME and CHK-REACTION-BUDGET assume); no algebraic loop; deterministic (two runs byte-identical).
- Blocks only below `sys`; the kernel compares the block list and the parameters of every block the plugin did not
  create with the list before the call, and stops on any difference.
- Variables only in the manifest namespace and never a reserved name: the loop variables, the reserved prefixes
  `syn_`, `inj_`, `dut_`, `log_` and the logged signals of [`reserved_names.yaml`](reserved_names.yaml).
- No model-level settings (solver, `MaxStep`, `ZeroCrossControl`, custom code and coverage settings are the kernel's);
  a plugin may only declare needs in its manifest. No `set_param` at run time.
- Package and library names are unique per plugin and per generated structure.
- Cell parameters only from the struct handed in; a plugin never identifies, edits or ships cell tables.
- An input the plugin cannot honour gives a flag and a warning in `facts`, never silence (as
  `pack_initial_hysteresis_state_ignored` does today).
- Pack code contains no `bms_engine.` reference and no `+bms_engine` package; the kernel calls a pack only through
  the five functions (design rule R7).
- A contract or plug-in mismatch is raised in MATLAB with an identifier `bms_engine:plantPort:*` and the
  result.json `error_class` `pack_contract`, which RUN maps to the reserved check CHK-PACK
  ([`../../check_registry.yaml`](../../check_registry.yaml)).

## Reference plugin `m50t_rc2h` 1.0.0 (from S3)

An exact extraction of today's pack code: the library name `bms_pack_<np>p_rc2h` stays, and today's variable names stay
as an explicit name list instead of a prefix (`reference_plugin_variables` in `reserved_names.yaml`). It is frozen,
owned by the lead and pinned file by file in `plugins.lock.json`; a new reference version needs a lead decision plus
the gates G-CL and G-ML.

## Changes to this contract

The lead decides; a minor version adds optional ports or functions that mean nothing when absent; anything else is a
major version, changed in one platform pull request together with the kernel and the reference plugin, a new platform
tag and a note for the teammate (rule 9.2-2).
