# plant_csv/1: the continuous plant log (`plant.csv`)

## 한국어 요약

`plant.csv`는 팩의 실제 값(직렬 그룹 전압 Ns개, 팩 전류, FET를 거친 전류 지령)을 솔버 시간마다 적은 기록입니다(계약 C15,
오늘 형식 그대로). 쓰는 곳은 커널(`run_job.m`) 하나뿐입니다. 열은 `t`, `v_group_1` .. `v_group_<Ns>`, `i_pack_a`,
`i_cmd_a` 순서이고 규칙은 [`columns.yaml`](columns.yaml)에 있습니다. `t`는 틱 격자가 아니라 솔버 시간이며 0에서
시작해 끝 시간까지 계속 증가합니다. 1.1(나중)에서는 팩이 선언한 출력 열(`temp_cell_<k>_<j>_c` 등)을 같은 시간 축에
더할 수 있지만, 어떤 새 열도 `v_group_`으로 시작할 수 없습니다. 판정기와 보고서가 그 접두사로 그룹 전압을 고르기
때문입니다.

2026-11-16 추가: job에 `pack.thermal`(팩의 열 모델)이 있으면 `i_cmd_a` 뒤에 셀 온도 열 `temp_cell_<k>_<j>_c`(그룹
순서대로 Ns × Np개)와 주변 온도 열 `temp_amb_c`가 붙습니다. 열 모델이 없는 실행의 파일은 전과 같습니다.

## Status and identity

| item | value |
|---|---|
| contract | C15 `bms-sils/plant-csv/1` (+1.1 columns later) |
| status | in force (today's format, unchanged); no version marker in the file |
| rules | [`columns.yaml`](columns.yaml) (machine-readable) |
| producer | LOOP: `engine/+bms_engine/run_job.m` l.262-273 (MATLAB `writetable`), in plant and in synthetic mode; since 2026-11-22 also the Python engine, RUN: `bms_core/pyengine/loop.py` (chosen by name only) |
| consumers | ORC (`bms_core/oracle/physical.py:load_plant_csv`, `evaluate_physical_cutoff`, `evaluate_outcome_bound`, `plant_validity`, `safety_checks`), JDG, RPT (`plot_run`) |
| owner | the lead |

## Rules

- Comma-separated text, the first line names the columns, no quoting; CRLF from MATLAB on Windows, readers accept LF
  and CRLF.
- Columns in this order: `t`; `v_group_1` .. `v_group_<Ns>` with Ns = `job.pack.ns`; `i_pack_a`; `i_cmd_a`.
- `t` holds the solver output times of the continuous plant (variable step; `ode23t`, `MaxStep` 0.05 s): strictly
  increasing, first 0, last `stop_time_s`. It is not the tick grid; checks that compare plant samples with ticks map a
  sample at time t to tick k when `t >= k * ts_s + 1e-9`. The Python engine (addition of 2026-11-22) writes a fixed
  grid instead: every tick and the points between two ticks at most 0.05 s apart (ts / 2 for the 0.1 s tick), so its
  files have fewer rows than the MATLAB engine's for the same job; consumers count rows, never assume their number.
- `v_group_<k>`: the voltage across series group k at its own terminals, in V; group 1 sits at the pack's + terminal.
- `i_pack_a`: the true pack current in A, +charge, interpolated linearly onto the `v_group` times.
- `i_cmd_a`: the FET-gated current command in A (the actuator's output, before the pack), previous-value interpolation
  onto the same times.
- Only in a run whose job has `pack.thermal` (addition of 2026-11-16), after `i_cmd_a`: `temp_cell_<k>_<j>_c` for
  k = 1..Ns and j = 1..Np, group by group, the temperature of cell j of group k in degC from the heat model of the
  pack, interpolated linearly onto the `v_group` times; then `temp_amb_c`, the ambient temperature of the heat model
  (constant in a run). These are outputs of a model that was not compared with a measured pack.
- Every value is a finite decimal number in every recorded run.
- In synthetic mode the pack is still simulated with a zero request, so the file is written as in plant mode.
- The oracle reads columns by name (`load_plant_csv`); `evaluate_outcome_bound` and `report/render.py:plot_run` take
  every column whose name starts with `v_group_` as a group voltage.

## Planned minor version 1.1 (draft, not in force)

From job/1.1 the kernel may add columns for outputs a pack plugin declares (C26, C27), on the same time base and
numeric only, with the reserved names `temp_cell_<k>_<j>_c`, `soc_cell_<k>_<j>`, `i_cell_<k>_<j>_a` and `temp_amb_c`.
The two temperature names are in use since 2026-11-16 for the heat model of today's pack code (above); the other two
stay reserved.
No new column may start with `v_group_`. The kernel stays the only writer. Runs without the new columns re-judge
unchanged.

## Tests

`tests/python/test_contracts.py` checks every `plant.csv` next to a recorded job (`tests/fixtures/rejudge`, the
closed-loop baseline, `evidence/2026-11-06`): the header is exactly the column list for the job's Ns, every row has
every column, every value is finite, `t` increases strictly from 0 to `stop_time_s`, and no column outside the list
uses a reserved prefix.
