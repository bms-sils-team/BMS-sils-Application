# Changelog: bms-sils/plant-csv/1

## 한국어 요약

plant.csv 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 형식을 처음 문서와 열 규칙으로 적었고, 1.1의 예약 열 이름은
초안입니다.

## 1 (2026-11-11, step S1)

- First written specification of today's format: `README.md` and the machine-readable `columns.yaml` (the column
  order for Ns groups, the time base, the readers).
- The column names of declared pack outputs for job/1.1 are reserved (draft): `temp_cell_<k>_<j>_c`,
  `soc_cell_<k>_<j>`, `i_cell_<k>_<j>_a`, `temp_amb_c`; no new column may start with `v_group_`.
- No writer or reader changes; every recorded file keeps its bytes.
