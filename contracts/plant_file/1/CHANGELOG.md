# Changelog: bms-sils/plant-file/1

## 한국어 요약

plant-file/1 계약의 변경 기록입니다. 2026-11-11(S1)에 식별 모델 v2의 파일 배치와 MATLAB 셀 구조체를 처음 문서와
스키마로 적었고, 코드와 파일은 바뀌지 않았습니다.

## 1 (2026-11-11, step S1)

- First written specification of the plant files in `engine/plant/` (six stage files and the two companion files)
  and of the cell struct of `bms_engine.m50t_cell_params` at `b6c25e8`: `README.md` and `plant_file.schema.json`
  (design table 3.2: C03, named `bms-sils/plant-file/1` in S1).
- No code changes and no file changes its bytes; the files still carry no format key.
