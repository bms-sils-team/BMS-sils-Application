# Changelog: bms-sils/plant-port/1.0

## 한국어 요약

플랜트 포트 계약의 변경 기록입니다. 2026-11-11(S1)에 설계 3.4절(C26)을 초안으로 적었고, 아직 어떤 코드도 이를 쓰지
않습니다. 2026-11-13에 예약 이름 세 개(`log_telemetry`, `SimCustomInitializer`, `SimCustomSourceCode`)를 더했습니다.
2026-11-14에 예약 이름 세 개(`log_commands`, `log_report`, 변수 `dut_commands_ts`)를 더했습니다.
2026-11-16에 열 모델이 있는 팩의 하네스만 갖는 기록 신호 `log_t_cells`와 변수 일곱 개(새 키 `thermal_variables`)를
더했습니다. 2026-11-20에 열 회로망 파일로 만든 열 모델의 하네스만 갖는 변수 두 개(`pack_r_paths`, `pack_r_plate`)를
`thermal_variables`에 더했습니다.

## 1.0 draft, third addition of 2026-11-20

- `thermal_variables`: `temp_sense_mask` (1 x Ns*Np, 1 for a cell with a temperature sensor) and `temp_split_k` (K)
  replace `temp_cell_index` (block "T sensed" in place of "T cell"); `ambient_ts` (a timeseries in K, the air over the
  run) replaces `ambient_k` (the block "Ambient" is a controlled temperature source). Harness builder 0.4.2. Still a
  draft, not enforced.

## 1.0 draft, second addition of 2026-11-20

- `thermal_variables`: `temp_cell_index`, the cell the DUT gets with `temp_source` 4 ((k - 1) * Np + j of
  `log_t_cells`; block "T cell" of every harness with heat paths, harness builder 0.4.1). Still a draft, not enforced.

## 1.0 draft, addition of 2026-11-20

- `thermal_variables`: `pack_r_paths` (1 x M, K/W, one resistance per path of a thermal network file) and
  `pack_r_plate` (K/W), the parameters of the block "Heat paths" that only the harness of the heat model "network"
  has (`build_harness.m:assign_thermal_defaults`, `run_job.m:set_heat_variables`). Still a draft, not enforced.

## 1.0 draft, addition of 2026-11-16

- `reserved_names.yaml`: the logged signal `log_t_cells` (the cell temperatures of a pack with heat paths) and the
  new key `thermal_variables` with the model-workspace variables only the harness of such a pack has:
  `cell_thermal_mass`, `cell_r_intercell`, `cell_r_intergroup`, `ambient_k`, `temp_source`, `pack_r_amb_<k>` and
  `pack_temp0_<k>` (`build_harness.m:assign_thermal_defaults`, `run_job.m:set_heat_variables`). They are pack
  variables of today's pack code in the platform; the harness of a pack without heat paths has none of them.
  `tests/python/test_pack_thermal_engine.py` checks the list against the two MATLAB functions. Still a draft, not
  enforced.

## 1.0 draft, addition of 2026-11-14

- `reserved_names.yaml`: the logged signals `log_commands` and `log_report`, and the model-workspace variable
  `dut_commands_ts` (new key `conditional_variables`; it starts with the reserved prefix `dut_`). The kernel uses them
  only in the harness of a DUT with the command or the report entry; the harness of a DUT without one is unchanged.
  Still a draft, not enforced.

## 1.0 draft, addition of 2026-11-13

- `reserved_names.yaml`: the logged signal `log_telemetry` and the model settings `SimCustomInitializer` and
  `SimCustomSourceCode`. The kernel uses them only in the harness of a DUT with an optional entry (reset, telemetry);
  the harness of a DUT without one is unchanged. Still a draft, not enforced.

## 1.0 draft (2026-11-11, step S1)

- Draft of design section 3.4 (C26): the five functions, the ports, the rules, and the reserved names read from
  `b6c25e8` (`reserved_names.yaml`). Not enforced: no plugin exists before step S3.
