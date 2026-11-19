# Cell layout and heat model of the virtual pack

The virtual pack can give every cell a temperature of its own. This page describes the layout of the cells, the
heat model built on it and what a run then records (decision of the team lead of 2026-11-16: the pack features are
added to the pack code of the platform now, the split into a pack plugin follows after the demo). Code:
[`bms_core/pack_thermal.py`](../bms_core/pack_thermal.py) (layout and numbers),
`engine/+bms_engine/build_pack_library.m`, `build_harness.m`, `build_intergroup_heat.m` and `run_job.m` (the model),
page ① of the app, and the key `pack.thermal` of a closed-loop scenario.

## 한국어 요약

- **무엇인가**: 셀 배치(정사각 또는 육각, 셀 사이 간격)를 숫자로 정하고 그림으로 확인합니다. 열 모델을 켜면 셀마다 온도가
  하나씩 생깁니다. 셀은 자기 손실로 데워지고, 이웃이 가리지 않은 옆면으로 공기에 열을 내보내며, 이웃 셀과 열을
  주고받습니다(같은 병렬 그룹 안, 그리고 이웃 그룹 사이).
- **전기 값은 바뀌지 않습니다**: 셀 표(OCV, 저항)가 온도에 따라 달라지지 않기 때문입니다. 열 모델을 켠 실행과 끈 실행의
  전압·전류는 같습니다(엔진 테스트에서 차이 1e-14). 열 모델은 온도만 계산합니다.
- **펌웨어가 받는 온도**를 고를 수 있습니다: 시나리오의 온도(지금까지와 같음), 가장 뜨거운 셀, 가장 차가운 셀. 센서 결함
  주입은 어느 쪽이든 그 신호에 그대로 적용됩니다. 그래서 팩이 스스로 데워져 과온 보호가 걸리는 상황을 폐루프로 볼 수
  있습니다.
- **숫자의 출처**: 셀 질량 70 g(사양서의 최대 중량), 비열 1000 J/(kg·K)(가정), 공기 열전달 계수 자연 8 / 강제
  30 W/(m²·K)(가정), 공기 열전도도 0.026 W/(m·K). 배치가 냉각에 주는 영향은 "노출 모델"이라는 **이 프로젝트의 가정**으로
  계산하며, 실측 팩과 비교한 적이 없습니다. 파일 `engine/thermal/m50t_thermal.json`의 `provenance`가 값마다 출처를
  적습니다.
- **확인한 것(2026-11-16)**
  - 엔진 테스트 `engine/tests/test_pack_thermal.m`: 열 수지 1.0000(셀이 저장하고 내보낸 열 384.0 J = 셀의 옴 손실
    384.0 J), 열 모델 유무에 따른 전기 값 차이 1e-14, 펌웨어가 받은 온도와 가장 뜨거운 셀의 차이 0.0000 K.
  - 폐루프 시험 실행(3S4P, 44 °C에서 25 A 방전): 518.2 s에 가장 뜨거운 셀이 55.0 °C에 닿았고 예제 펌웨어가 50번째
    틱(523.1 s)에 양쪽 FET를 끊었습니다. 판정 PASS. 9001틱 계산에 74.7초. 같은 실행에 온도 채널이 없는 구형 예제
    펌웨어를 넣으면 FAIL(MISSED_TRIP)입니다.
- **한계**
  - 그룹당 셀이 1개인 팩(Np = 1)에는 셀 사이 열 경로가 없습니다(생성되는 그룹 블록에 연결 포트가 없음). 각 셀은
    공기와만 열을 주고받습니다.
  - 주변 온도는 실행 동안 고정입니다. 셀 내부 온도 차, 복사, 팩 안에서 데워지는 공기, 셀 양 끝·홀더·탭·버스바를 통한
    열 전달은 없습니다.
  - 온도가 전기 모델로 되돌아가지 않습니다. 판정기의 플랜트 유효 범위(25 °C)는 그대로이고, 열 모델의 온도는 그 범위
    판단에 쓰이지 않습니다.
  - 온도가 임계값을 천천히 지나면 판정기가 트립 시점을 좁게 판정하지 못합니다(허용오차 ±0.5 °C). 위 시험 실행의 허용
    구간은 157초였고, 실행이 짧아 온도가 55.5 °C를 넘는 구간이 없으면 INCONCLUSIVE(ONSET_AMBIGUOUS)가 됩니다.
  - DUT 임계값은 선언한 팩 온도(고정)의 온도 구간으로 정해집니다. 실행 중 셀 온도가 다른 구간으로 넘어가도 바뀌지
    않습니다.
- **쓰는 법**: 앱 ① 페이지의 "Cell layout and heat model"에서 배치·간격을 정하고 열 모델을 켭니다. 시나리오 파일에서는
  `pack.thermal`에 선택 사항을 적습니다.
- **팩 저장소의 배치 파일(2026-11-19)**: 팀원의 배치 편집기(드래그 앤 드롭)가 만든 배치 파일(`.layout.json`)과 그 배치의
  열 회로망 파일(`.thermal.json`, 팩 저장소에 제안한 초안 형식)을 ① 화면에서 올리면, 플랫폼이 계약대로 검사하고 파일의
  좌표로 그림을 그립니다. 열 회로망이 있으면 셀당 발열과 주변 온도를 넣어 정상 상태 온도를 색으로 보여 줍니다.
  **아직 실행에는 쓰지 않습니다**: 폐루프의 열 모델은 위의 정사각·육각 배치와 간격으로 계속 만듭니다. 셀 쌍마다 저항을
  받는 엔진 변경은 다음 단계입니다.

## Layout files of the pack repository (since 2026-11-19)

The layout editor of the pack repository (`tools/layout_editor/index.html`, pull request #1 there) places the cells
and the sensors by drag and drop and saves a layout file (`layouts/<name>.layout.json`, contract C28
`bms-sils/layout/1`, `contracts/layout/1/`). Its heat model writes, for one layout, a thermal network file
(`layouts/<name>.thermal.json`): the thermal mass of a cell, the resistance of every cell to the ambient, one
resistance per pair of cells that it joins, an optional base plate and the steady state for 1 W in every cell as a
reference. That format is a draft that the platform proposed to the pack repository on 2026-11-19
(`bms_core.pack_thermal.NETWORK_SCHEMA`); it becomes a contract when the pack repository writes such files.

What the platform does with them today:

| step | code | what |
|---|---|---|
| read | `bms_core.pack_host.read_layout`, `bms_core.pack_thermal.read_thermal_network` | the bytes of a file; its identity is the SHA-256 of the bytes. Bytes that are no such file (a byte-order mark, no UTF-8, no JSON object, too large) are refused with one sentence |
| check a layout | `bms_core.pack_host.layout_problems(header, ns, np, sha256)` | the schema of the header (it refuses every field it does not name, except inside `plugin`); ns and np of the pack; every (k, j) exactly once; unique cell and sensor ids; a sensor on an existing cell; the SHA-256 a job names |
| check a network | `bms_core.pack_thermal.thermal_network_problems` | its schema; ns and np; Ns rows of Np values; every path joins two cells of the pack, the first cell in the order (k, j) first, sorted, no pair twice; it names the layout file it was read with and has its sensors; the steady state of its numbers lies within 1e-6 K of the reference it states |
| show | page ①, "Layout file of the layout editor (pack repository)"; `bms_core.pack_thermal.layout_file_png` | the cells at the positions of the file with the housing and the sensors; with a network, coloured by the steady state for the heat per cell and the ambient given on the page |

A run does not use either file yet: the heat model of the closed loop is built from the layout and spacing of a
scenario as described below. The test files are the two layouts of the pack repository's pull request #1 and their
networks (`tests/fixtures/pack_layout/`). On these layouts the two models differ: 3S4P grid, 2 mm gap, 1 W per cell,
25 degC, the pack repository's model gives 34.1 to 38.7 degC and the platform's exposure model below 41.0 to
60.2 degC with the same h of 30 W/(m2 K). Neither was compared with a measured pack.

What the closed loop needs to take a network: a job section with one resistance per path (pairs inside a group and
between any two groups, not only neighbouring rows) and the base plate, and a harness that builds a thermal resistor
per path. That is a change of the job contract and of the engine, with the MATLAB gates.

## The layout

Series group k = 1..Ns is one row of cells, the parallel position j = 1..Np the place in the row. With the cell
radius r (10.5 mm) and the gap between the surfaces of two cells, the pitch is p = 2 r + gap:

| layout | centre of cell (k, j) | neighbours of an inner cell |
|---|---|---|
| `square` | x = (j - 1) p, y = (k - 1) p | 4 |
| `hexagonal` | x = (j - 1) p + ((k - 1) mod 2) p / 2, y = (k - 1) p sqrt(3) / 2 | 6 |

Two cells are neighbours when their centres are at most 1.01 p apart. `bms_core.pack_thermal.layout_png` draws the
layout; page ① shows it for the numbers of the page.

## The numbers

Every cell is one thermal mass (mass times specific heat, 70 J/K with the file's values). The resistances come
from the exposure model, with the side surface A = 2 pi r H (the ends are not counted) and the share s of that
surface that faces one neighbour (1/4 square, 1/6 hexagonal):

| quantity | formula | 3S4P, square, gap 2 mm, natural cooling |
|---|---|---|
| blocked part of a facing sector | b = clamp(1 - gap / (2 r), 0, 1) | 0.905 |
| resistance of a cell to the air | 1 / (h A max(0.05, 1 - n s b)), n = its neighbours | corner 49.4, edge 84.2, inner 284.2 K/W |
| resistance between two neighbours | max(gap, 0.1 mm) / (k_air s A) | 66.6 K/W |

A cell inside the pack gives its heat to the air worse than a cell at the edge, and that one worse than a cell at a
corner. From a gap of one cell diameter on, every cell is as free as a single cell.

`engine/thermal/m50t_thermal.json` holds the values with their provenance: the mass is the maximum weight of the
product specification; the specific heat and the two heat transfer coefficients are assumed round values; the
conductivity is that of still air. Its `thermal_validity` is null: there is no range in which the temperatures of
this model were compared with a measurement.

## What the engine builds

Only for a job with `pack.thermal`:

- the library `bms_thermal_pack_<np>p_rc2h`: the same cell block with the same tables, each cell with a lumped
  thermal mass, a resistance to the ambient node of its group and a resistance to its neighbours in the row;
- one block "Heat k-(k+1)" per pair of neighbouring groups with the paths between their cells
  (`build_intergroup_heat.m` writes the Simscape component for the number of cells and the paths);
- the block "Ambient" (one temperature for the run), one Probe block per group that reads the cell temperatures,
  and the block "T source" that hands the firmware the temperature of the stimulus, the hottest cell or the coldest
  cell. The hold and the injector of the temperature signal follow as before.

The paths between groups change blocks, so they are part of the name key and of the build signature of the
harness; every other value is a variable of the run. A job without `pack.thermal` gets the harness it got before:
the same name, the same build signature and the same blocks.

## What a run records

- `plant.csv`: after `i_cmd_a`, the columns `temp_cell_<k>_<j>_c` (group by group) and `temp_amb_c`.
- `result.json`: `pack_thermal` with the model, the temperature the firmware got, the ambient and start
  temperature and the range of the cell temperatures; `pack_library` names the library with heat paths.
- The run plot draws the cell temperatures next to the temperature the DUT saw (a pack with more than 12 cells:
  their range with the hottest and the coldest cell). Page ⑥ shows the cells coloured by temperature at the moment
  the hottest cell peaked.

They are engine facts and never a verdict. No gate reads them.

## Options of a scenario

```yaml
pack:
  ns: 3
  np: 4
  temperature_c: 44.0          # every cell starts here; also the ambient unless ambient_c is given
  thermal:
    thermal_model: lumped      # none (default) | lumped
    topology: square           # square (default) | hexagonal
    cell_spacing_mm: 2.0       # 0..50
    cooling: natural           # natural (default) | forced
    h_w_per_m2k: null          # 1..500; null: the value of the data file for the cooling
    ambient_c: null            # -40..85; null: temperature_c
    temperature_source: pack_max   # stimulus (default) | pack_max | pack_min
```

`scenario_to_job` turns the options into the numbers of the job (`contracts/job/1/README.md`, section
`pack.thermal`). Options the pack cannot honour end the run as CHK-SCENARIO SCENARIO_INVALID before MATLAB starts.
The options are part of the scenario record, so a scenario with them has an evidence key of its own.

## What was checked on 2026-11-16

`engine/tests/test_pack_thermal.m` (MATLAB R2026a, 2S2P and 2S1P, stage S0, 16 A discharge for 60 s):

| check | result |
|---|---|
| a job without the heat model keeps its harness name; the paths change the name, their order does not | passed |
| voltages, current and every DUT output with and without the heat model | largest difference 1e-14 |
| heat the cells store and give to the air against their ohmic loss | 384.0 J of 384.0 J (ratio 1.0000) |
| temperature the DUT got with `pack_max` against the hottest cell of `plant.csv` | 0.0000 K apart |
| an open path between the groups leaves them further apart; one more path brings them closer | passed |
| one cell per group: the path the job names is left out with a warning | passed |

One closed-loop trial with the shipped example firmware (3S4P, stage S5, every cell and the ambient at 44 degC,
natural cooling, 25 A discharge, the firmware gets the hottest cell; the scenario is not part of `scenarios/`):

| what | value |
|---|---|
| hottest cell reaches 55.0 degC (the OT threshold) | tick 5182, 518.2 s |
| the firmware trips OT and opens both FETs | tick 5231, 523.1 s: the 50th tick at or above the threshold |
| pack current after the trip | 0.0 A |
| cell temperatures over the run | 44.0 to 55.66 degC; the inner cells are the hottest |
| verdict | PASS (trip latency, both FET outputs, fault mask, physical cutoff, reference trace) |
| computing time | 9001 ticks in 74.7 s |
| the same run with the older example firmware, which has no temperature channel | FAIL: MISSED_TRIP (and the reference trace differs); the pack keeps discharging |

The temperature keeps rising a little after the cutoff: the slow RC pair of stage S5 gives off what it stored.
The same scenario with a stop time of 640 s instead of 900 s was INCONCLUSIVE (ONSET_AMBIGUOUS): the temperature
had not yet stayed above 55.5 degC, the upper edge of the tolerance band, so the oracle could not bound the trip.

## Limits

- A layout file and a thermal network file of the pack repository are read, checked and shown on page ①, and no run
  uses them yet (section "Layout files of the pack repository").
- A pack with one cell per group has no heat path between its cells: the generated group of one cell has no port
  for one. Each of its cells exchanges heat with the air only; the job names no path and the engine says so.
- The ambient temperature is constant in a run. There is no temperature difference inside a cell, no radiation, no
  air that warms on its way through the pack, and no heat through the ends of the cells, the holders, the tabs or
  the busbars.
- Temperature does not act back on the electrical model. The plant validity map is that of the fixed pack
  temperature (25 degC for the shipped stages); a run at another declared temperature is outside it as before.
- A temperature that creeps through the tolerance band of a requirement (0.5 degC for OT in Tier B) gives a wide
  trip window, or no verdict when the run ends before the signal leaves the band.
- The thresholds of the DUT are those of the declared pack temperature. They do not follow the cell temperatures
  of the run into another temperature region of the requirement set.
- The heat numbers are a model of this project. Use them to see how firmware reacts to a pack that warms, not as a
  prediction of the temperatures of a real pack.
