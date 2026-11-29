# Changelog: bms-sils/plant-file/1

## 한국어 요약

plant-file/1 계약의 변경 기록입니다. 2026-11-11(S1)에 식별 모델 v2의 파일 배치와 MATLAB 셀 구조체를 처음 문서와
스키마로 적었고, 코드와 파일은 바뀌지 않았습니다. 2026-11-30에 단계 파일 `m50t_s7.json`이 더해졌고
`shipped_stage.json`이 S7을 가리키게 됐습니다. 배치와 스키마는 그대로이고, S1~S6 파일은 바이트가 같습니다.

## 1, addition of 2026-11-30 (additive)

- A seventh stage file, `engine/plant/m50t_s7.json` (stage S7 of the cell study, commit `ab2cc59`), in the layout of
  the other stage files: the keys of this contract, two RC pairs, no `hysteresis`. No new key and no schema change:
  the pattern of `stage` (`^S[1-9]$`) already holds it.
- `engine/plant/shipped_stage.json` names `S7` (rule 3 over S1..S7; `S5` before).
- The six files of S1..S6 and `m50t_spread.json` keep their bytes. Their `identified_from.shipped_stage` therefore
  still reads `S5`: the rule-3 decision among S1..S6. The file of S7 carries `S7`, the decision among all stages, and
  says so in its `note`. `README.md` now says what this key is (provenance) and that the stage of a run comes from
  `shipped_stage.json` only.
- `README.md`: seven stage files and nine files in all, `stage` `S1` .. `S7`, "Today `S7`".
- Consumers in the same change: `scenarios/generated_b` was generated again on S7 (generator 0.3.3, 9 scenarios; the
  generator designs no CUV scenario on S7), the 11 scenarios generated on S5 are kept as byte copies in
  `tests/fixtures/generated_b_s5` for the recordings made with them, and `tests/python/test_contracts.py` validates
  seven stage files. The closed-loop baseline of 2026-11-10 and every other recording keep the stage they name.

## 1 (2026-11-11, step S1)

- First written specification of the plant files in `engine/plant/` (six stage files and the two companion files)
  and of the cell struct of `bms_engine.m50t_cell_params` at `b6c25e8`: `README.md` and `plant_file.schema.json`
  (design table 3.2: C03, named `bms-sils/plant-file/1` in S1).
- No code changes and no file changes its bytes; the files still carry no format key.
