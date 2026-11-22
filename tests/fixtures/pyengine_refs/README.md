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

Made with: `matlab -batch "cd('<tree>'); addpath('tools/standalone/matlab'); export_refs('<out>', '<job.json>')"`.
