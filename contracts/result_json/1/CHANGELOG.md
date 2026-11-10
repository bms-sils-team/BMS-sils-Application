# Changelog: bms-sils/result-json/1

## 한국어 요약

result.json 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 형식을 처음 문서와 스키마로 적었고, `plant`·`loop` 블록(1.1)은
S3의 초안입니다.

## 1 (2026-11-11, step S1)

- First written specification of the keys `engine/+bms_engine/run_job.m` writes at `b6c25e8`: `README.md` and
  `result.schema.json`. The schema also accepts the older results without `error_class`, `error_reason` and `harness`
  (written before commit `90ef9a5`, 2026-11-09) and the one-element forms of MATLAB `jsonencode`.
- No writer or reader changes; every recorded file keeps its bytes.
