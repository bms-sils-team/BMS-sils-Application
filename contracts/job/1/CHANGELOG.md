# Changelog: bms-sils/job/1

## 한국어 요약

job/1 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 코드가 쓰고 읽는 형식을 처음 문서와 스키마로 적었고, 코드와
파일은 바뀌지 않았습니다.

## 1 (2026-11-11, step S1)

- First written specification of the job as `bms_core/tier_b.py:scenario_to_job` writes it and
  `engine/+bms_engine/run_job.m` reads it at `b6c25e8`: `README.md` and `job.schema.json`.
- The pack section is split by owner into the configuration partition (C06, PHOST) and the initial-state partition
  (C07, INIT); keys and bytes are unchanged.
- No code changes and no recorded file changes its bytes. The schema is not enforced by the code; the key check of
  S3d and the 1.1 additions follow in later steps.
