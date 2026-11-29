# The closed-loop scenarios generated on stage S5

`REQSET-M50T-3S4P-V0/` holds byte copies of the 11 files of `scenarios/generated_b/REQSET-M50T-3S4P-V0` as they were
until 2026-11-30: the set that generator 0.3.2 designed on cell stage S5, the stage the platform shipped from
2026-11-02. On 2026-11-30 the shipped stage became S7 (`docs/identification_m50t.md` section 7) and
`scenarios/generated_b` was generated again on it by generator 0.3.3 (9 files: on S7 the generator designs no CUV
scenario). The two folders therefore hold different scenarios under the same ids, with different evidence keys.

What uses these copies:

- suite 1 of the closed-loop baseline of 2026-11-10 (`tests/fixtures/closed_loop_baseline`, gate G-CL) ran them; G-CL
  runs suite 1 from this folder (CLAUDE.md, "폐루프로 확인해줘");
- the tests that pair a scenario with a run recorded on S5 (`tests/python/test_contracts.py`,
  `test_failure_semantics.py`, `test_safety_suite_integration.py`), so that the scenario and its recording are of one
  stage.

The files are never edited or regenerated. `tests/fixtures/scenario_hashes/MANIFEST.tsv` pins them
(`tests/python/test_scenario_hashes.py`).
