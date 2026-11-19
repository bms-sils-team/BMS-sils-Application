# Fixtures: layout files and thermal network files of the pack repository

Test files of the platform's reader of the files that the pack repository writes (`bms_core/pack_host.py`,
`bms_core/pack_thermal.py`; `tests/python/test_pack_host.py`, `tests/python/test_app_pack_layout.py`).

## 한국어 요약

- 팩 저장소의 배치 편집기가 만든 배치 파일 두 개(팩 저장소 PR #1, 커밋 `78aebf1`의 시험용 파일을 바이트 그대로 복사)와,
  그 배치마다 열 회로망 파일입니다.
- 열 회로망 파일은 2026-11-19에 팩 저장소에 제안한 초안 형식(`bms-sils/thermal-network/draft`)이고, 같은 PR의 열 모델
  (`thermal_model.py`, 사전값)로 계산했습니다. 팩 저장소가 같은 형식의 파일을 만들면 그 파일로 바꿉니다.
- 판정기는 이 파일들을 읽지 않습니다. 아직 어떤 실행도 쓰지 않습니다.

## Files

| file | bytes | SHA-256 (first 12) | what |
|---|---|---|---|
| `3s4p_grid.layout.json` | 1695 | `d26cb13c1b73` | 3S4P grid, 2 mm spacing, a temperature sensor on cell (2, 2) and a voltage sensor at a free place; `tests/layout_editor/fixtures/3s4p_grid.layout.json` of the pack repository at `78aebf1`, byte for byte |
| `4s3p_staggered.layout.json` | 1586 | `3b589e891046` | 4S3P staggered rows; the same source |
| `3s4p_grid.thermal.json` | 3761 | `d8b5897d2599` | thermal network of `3s4p_grid.layout.json`: 29 paths, no base plate |
| `3s4p_grid_plate.thermal.json` | 3763 | `aeba9325facb` | the same with the base plate of the parameter file (1 / 0.139 W/K) |
| `4s3p_staggered.thermal.json` | 4309 | `bcfb2d042ad8` | thermal network of `4s3p_staggered.layout.json`: 38 paths, 6 of them between groups that are not neighbours |

## How the thermal network files were made

With the pack repository's model of pull request #1 (`plugins/m50t_pack/thermal_ref/thermal_model.py`,
`cell_thermal(params, "auto")`, which uses the priors of `m50t_thermal.json` because no identification has run;
`network_from_layout`, `steady_state`), in the draft format of `bms_core.pack_thermal.NETWORK_SCHEMA`: every number
rounded to 9 significant digits, the paths sorted by (k1, j1, k2, j2), the reference the steady state for 1 W in every
cell at 25 degC, written as JSON with two-space indent and LF. The byte form of the files that the pack repository
will write may differ (its canonical writer); the reader parses JSON, so only the SHA-256 changes. When the pack
repository delivers its files, they replace these, and the tests that name numbers keep them (the numbers come from
the same model).
