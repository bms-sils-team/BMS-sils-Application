# Reference data of the Python closed-loop engine

## 한국어 요약

Python 폐루프 엔진(`bms_core/pyengine`)을 시험할 때 쓰는 MATLAB 기준 자료입니다. 2026-11-22에 MATLAB R2026a로
`tools/standalone/matlab/export_refs.m`을 돌려 만들었습니다. 시뮬레이션은 하지 않았고, job 파일에서 시간 격자와
noise 수열만 뽑았습니다.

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
