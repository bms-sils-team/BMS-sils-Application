# Fixtures: layout files and thermal network files of the pack repository

Test files of the platform's reader of the files that the pack repository writes (`bms_core/pack_host.py`,
`bms_core/pack_thermal.py`; `tests/python/test_pack_host.py`, `tests/python/test_app_pack_layout.py`).

## 한국어 요약

- 팩 저장소의 배치 편집기가 만든 배치 파일 두 개(팩 저장소 PR #1, 커밋 `78aebf1`의 시험용 파일을 바이트 그대로 복사)와,
  그 배치마다 열 회로망 파일입니다.
- 열 회로망 파일 세 개는 2026-11-20에 팩 저장소(main `4aade65`, PR #2)가 만든 파일로 바꿨습니다. 두 개는 그 저장소의 시험
  파일을 바이트 그대로 복사했고, 바닥판이 있는 것은 그 저장소의 명령(`export_thermal_network.py --base-plate`)으로 만들었습니다.
  숫자는 전에 플랫폼이 만든 파일과 모두 같고, 설명 문장(`assumptions`)만 다릅니다.
- 판정기는 이 파일들을 읽지 않습니다. 열 모델 `network`의 시험(`engine/tests/test_heat_paths.m`,
  `tests/python/test_pack_thermal_network.py`)이 이 파일들을 씁니다.

## Files

| file | bytes | SHA-256 (first 12) | what |
|---|---|---|---|
| `3s4p_grid.layout.json` | 1695 | `d26cb13c1b73` | 3S4P grid, 2 mm spacing, a temperature sensor on cell (2, 2) and a voltage sensor at a free place; `tests/layout_editor/fixtures/3s4p_grid.layout.json` of the pack repository at `78aebf1`, byte for byte |
| `4s3p_staggered.layout.json` | 1586 | `3b589e891046` | 4S3P staggered rows; the same source |
| `3s4p_grid.thermal.json` | 3673 | `58ba18b270ce` | thermal network of `3s4p_grid.layout.json`: 29 paths, no base plate; `tests/layout_editor/fixtures/3s4p_grid.thermal.json` of the pack repository at `4aade65`, byte for byte |
| `3s4p_grid_plate.thermal.json` | 3675 | `65286dcd2cd1` | the same with the base plate of the parameter file (1 / 0.139 W/K): `export_thermal_network.py 3s4p_grid.layout.json --base-plate` of the pack repository at `4aade65` |
| `4s3p_staggered.thermal.json` | 4221 | `159f93d4ed3d` | thermal network of `4s3p_staggered.layout.json`: 38 paths, 6 of them between groups that are not neighbours; the same source, byte for byte |

## How the thermal network files were made

Since 2026-11-20 they are the pack repository's own files (main `4aade65`, its pull request #2 that implements the
format): the command `tools/layout_editor/export_thermal_network.py` with the model `thermal_model.py` and the priors of
`m50t_thermal.json`. Every number equals the one of the files the platform had made before from that model (described
below); only the sentence `assumptions` and with it the bytes differ.

Before 2026-11-20:

With the pack repository's model of pull request #1 (`plugins/m50t_pack/thermal_ref/thermal_model.py`,
`cell_thermal(params, "auto")`, which uses the priors of `m50t_thermal.json` because no identification has run;
`network_from_layout`, `steady_state`), in the draft format of `bms_core.pack_thermal.NETWORK_SCHEMA`: every number
rounded to 9 significant digits, the paths sorted by (k1, j1, k2, j2), the reference the steady state for 1 W in every
cell at 25 degC, written as JSON with two-space indent and LF. The byte form of the files that the pack repository
will write may differ (its canonical writer); the reader parses JSON, so only the SHA-256 changes. When the pack
repository delivers its files, they replace these, and the tests that name numbers keep them (the numbers come from
the same model).
