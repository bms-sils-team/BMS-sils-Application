# Changelog: bms-sils/scenario/1

## 한국어 요약

scenario/1 계약의 변경 기록입니다. 2026-11-11(S1)에 오늘 코드가 읽고 쓰는 시나리오 형식과 증거 키를 처음 문서와
스키마로 적었고, 코드와 파일은 바뀌지 않았습니다.

## 1 (2026-11-11, step S1)

- First written specification of the scenario record as `bms_core/scenarios.py:ScenarioSpec` reads and writes it at
  `b6c25e8`, with the evidence key: `README.md` and `scenario.schema.json` (design table 3.2: C04, and the scenario
  part of C08).
- No code changes and no scenario file changes its bytes. The schema is not enforced by the code: unknown top-level
  keys are still dropped (DEBT-14) until the strict reader of S7.
