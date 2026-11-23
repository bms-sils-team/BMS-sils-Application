# Changelog: bms-sils/plant-csv/1

## 한국어 요약

plant.csv 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 형식을 처음 문서와 열 규칙으로 적었고, 1.1의 예약 열 이름은
초안입니다. 2026-11-16에 열 모델이 있는 실행의 셀 온도 열과 주변 온도 열을 더했습니다. 열 모델이 없는 실행의 파일은
전과 같습니다. 2026-11-20부터 `temp_amb_c`는 job에 공기 온도 프로파일(`ambient_profile`)이 있으면 그 값을 따릅니다.
2026-11-22에 Python 엔진(`bms_core/pyengine`)이 두 번째 생산자가 되었습니다. 열은 같고, 시각 격자만 고정 간격입니다.

## 1, addition of 2026-11-22 (additive)

- A second producer: the Python closed-loop engine (`bms_core/pyengine/loop.py`, RUN), chosen by name only. Same
  columns and number format (MATLAB `writetable`: CRLF, 15 significant digits). `t` is a fixed grid (every tick and
  the points between two ticks at most 0.05 s apart) instead of the steps of a variable-step solver.
- The files of the MATLAB engine are unchanged.

## 1, addition of 2026-11-20

- `temp_amb_c` is the job's `ambient_profile` at every sample when the job has one (linear between its points, held
  after the last); without a profile it is the constant ambient, as before. No column is added.

## 1, addition of 2026-11-16 (additive)

- Only in a run whose job has `pack.thermal`: the columns `temp_cell_<k>_<j>_c` (Ns x Np, group by group) and
  `temp_amb_c` after `i_cmd_a` (`columns.yaml` `with_heat_model`). The names are the ones reserved for 1.1.
- A run without the heat model writes the file it wrote before; every recorded file keeps its bytes. The readers take
  columns by name; `report/render.py:plot_run` already draws columns of these names.

## 1 (2026-11-11, step S1)

- First written specification of today's format: `README.md` and the machine-readable `columns.yaml` (the column
  order for Ns groups, the time base, the readers).
- The column names of declared pack outputs for job/1.1 are reserved (draft): `temp_cell_<k>_<j>_c`,
  `soc_cell_<k>_<j>`, `i_cell_<k>_<j>_a`, `temp_amb_c`; no new column may start with `v_group_`.
- No writer or reader changes; every recorded file keeps its bytes.
