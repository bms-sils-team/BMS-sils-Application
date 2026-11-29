# Reference data of the Python closed-loop engine

## 한국어 요약

Python 폐루프 엔진(`bms_core/pyengine`)을 시험할 때 쓰는 MATLAB 기준 자료입니다. 2026-11-22에 MATLAB R2026a로
`tools/standalone/matlab/export_refs.m`을 돌려 만들었습니다. 시뮬레이션은 하지 않았고, job 파일에서 시간 격자와
noise 수열만 뽑았습니다. 2026-11-23에는 기록된 MATLAB 실행이 없던 두 가지를 MATLAB R2026a로 새로 돌려
기록했습니다(`run-b`, `--adapter batch`). lumped 열 모델(`heat_lumped_500s/`)과 FET을 끈 채 시작하는 팩
(`fets_off_spread_12s/`)입니다. 테스트는 Python 엔진의 입출력이 허용 오차 안인지, 다시 판정한 결과가 기록된 판정·검사와
같은지 봅니다. 2026-11-28에는 직렬 1·2·4개에 병렬 4개인 팩(1S4P, 2S4P, 4S4P)에서 생성 폐루프 시나리오 11개씩을 MATLAB
R2026a로 기록했습니다(`shapes_4p/`, 33건). 같은 세 형상에서 열 모델을 켠 실행도 1건씩 기록했습니다(`shapes_4p_heat/`,
3건). 직렬 3개인 팩은 폐루프 기준선(`tests/fixtures/closed_loop_baseline`)에 있습니다.

## Contents

- `RUN-20261110-0020.json`: for the job of `tests/fixtures/closed_loop_baseline/suite2/runs/RUN-20261110-0020` (the
  noise fault on the pack current, seed 7):
  - `tgrid`: `(0:ts:stop_time_s)'` of `bms_engine.run_job`, every value with 17 significant digits;
  - `noise.i`: `sigma * randn(size(tgrid))` after `rng(seed, "twister")`, the sequence `bms_engine.run_job` draws,
    which numpy cannot reproduce.

The tests check that `bms_core.pyengine.grid.colon` gives this grid bit for bit, and that the engine, given this
sequence, logs the inputs and outputs the MATLAB run recorded.

- `heat_network_500s/`: the first 500 s of a closed-loop run with the heat model "network" that MATLAB R2026a recorded
  on 2026-11-21 (the run RUN-20261121-0003 of the demonstration folder, SCN-CL-OT-AIR-TWO-SENSOR-01: 3S4P, 29 heat
  paths, the sensor cells 2-2 and 1-1, the air at 60 degC until 420 s and 30 degC after 421 s, 24 A discharge until
  421 s, OT trip at 291.7 s). `job.json` is the run's job with `stop_time_s` 500 and the id suffix `-500S`;
  `signals.csv` holds the run's rows up to 500 s byte for byte; `plant.csv` holds its rows at whole seconds (the
  comparison uses the rows both logs have). Nothing was simulated for the fixture.

Made with: `matlab -batch "cd('<tree>'); addpath('tools/standalone/matlab'); export_refs('<out>', '<job.json>')"`.

Two closed-loop runs that MATLAB R2026a recorded on 2026-11-23 for these tests, each the run folder of one `run-b`
with `--reqset requirements/REQSET-M50T-3S4P-V0.yaml --adapter batch` (and Simulink Coverage, as `run-b` runs by
default) from a working tree of the branch `lead/standalone` whose MATLAB code is that of main 661e5a0:

- `heat_lumped_500s/`: `run-b` of the scenario file kept here, `SCN-PYREF-HEAT-LUMPED-01.yaml`: the pack, the sensors,
  the air and the current of `heat_network_500s` with the heat model "lumped" in place of the network file, its numbers
  from the layout options square, 2 mm, forced cooling (eight paths between the groups). OT trip at 365.2 s; verdict
  INCONCLUSIVE (CHK-ONSET ONSET_AMBIGUOUS: the sensed temperature creeps through the tolerance band of the OT threshold
  and peaks at 55.49 degC; CHK-PHYS-CUTOFF and CHK-TRACE-REFMODEL PASS). `plant.csv` holds the run's rows at whole
  seconds (501 of its 10003 rows).
- `fets_off_spread_12s/`: `run-b` of `scenarios/generated_b/REQSET-M50T-3S4P-V0/SCN-CL-COV-NSNP-SPREAD-01.yaml` with
  `--initial-fets off --startup-s 5`: the job of `closed_loop_baseline/suite1/runs/RUN-20261110-0002` with
  `pack.initial_fets` "off". No current in the first tick, 5.832 A from the second; COV trip at 5.0 s; verdict PASS
  with every check, CHK-STARTUP-CONNECT included. `plant.csv` is complete.

In both, `job.json` and `signals.csv` are byte copies; `run_record.json` went through the placeholder rule of
`tools/regression/compare_closed_loop.py` (`<repo>` for the working tree, `<out>` for the folder that received the
runs, `<tmp>` and `<host>`), as the closed-loop baseline stores its records: its `scenario.path` of the lumped run
names the temporary folder the scenario file was run from, of which the copy here is byte for byte. The tests run
each folder through `tools/regression/compare_engines.py --fixture <folder>`: the Python engine's inputs and outputs
within the tolerances, and its logs, judged again, give the recorded verdict and checks.

Packs of other series counts, recorded by MATLAB R2026a in the night of 2026-11-28 for these tests (the runs that
started after midnight carry the date 2026-11-29 in their run id), each the run folder of one
`run-b --reqset requirements/REQSET-M50T-3S4P-V0.yaml --adapter batch --no-coverage` (the native example DUT) from a
clean working tree of main 49e6131:

- `shapes_4p/<shape>/<scenario id>/` for the shapes `1s4p`, `2s4p` and `4s4p`: the 11 closed-loop scenarios that
  `generate-b --reqset requirements/REQSET-M50T-3S4P-V0.yaml --ns <N> --np 4` makes for the shape: 33 runs. On every
  shape MATLAB recorded 8 PASS and 3 INCONCLUSIVE (SCN-CL-COV-SAFE-01, SCN-CL-CUV-SAFE-01 and
  SCN-CL-OCC-VALIDITY-DEMO-01, which are made to end so). The pack of 3 in series is not here: its 11 scenarios are the set generated on S5
  (`tests/fixtures/generated_b_s5/REQSET-M50T-3S4P-V0`; `scenarios/generated_b` until 2026-11-30), recorded in
  `tests/fixtures/closed_loop_baseline/suite1`. Every reference here names its stage (S5 in all); none is on S7, the
  stage shipped since 2026-11-30, so the Python engine has no MATLAB recording on the tables of S7 yet (same
  structure as S5: two RC pairs, no hysteresis; other numbers). The
  over-current requirements of the set are written for 4 cells in parallel, which is why these shapes keep that
  number. `plant.csv` is complete.
- `shapes_4p_heat/<shape>/<scenario id>/` for the same three shapes: one run each with the heat model "lumped" (layout
  options square, 2 mm, forced cooling), of the scenario file kept next to it (`SCN-PYREF-HEAT-LUMPED-<SHAPE>-01.yaml`,
  made for these tests and kept outside `scenarios/`): stage S5, every cell starts at 50 degC in air of 85 degC, 24 A
  discharge, temperature sensors on two cells (1-2 and 1-1 on 1S4P, 2-2 and 1-1 on 2S4P, 3-2 and 1-1 on 4S4P), 150 s.
  The cells do not warm alike (those at the corners take more heat from the air), the firmware trips on
  over-temperature (at 81.4 s, 102.2 s and 102.5 s) and the current stops. A pack of one series group has no heat path
  between groups, the other two have 4 and 12. Verdict INCONCLUSIVE in all three (CHK-RECOVERY-COND
  CONDITION_NEVER_MET: the pack does not cool down within the run; every other check PASS). `plant.csv` holds the
  run's rows at whole seconds (151 of its 3003 rows).

In all of them `job.json` and `signals.csv` are byte copies; `run_record.json` went through the placeholder rule above,
with `<out>` for the folder that held the scenario files and received the runs.
`tests/python/test_pyengine_shapes.py` runs every folder through `tools/regression/compare_engines.py`.
