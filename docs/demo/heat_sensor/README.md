# Demo files: thermal network, temperature sensors and the air over a run

Files for the demo step 6b "heat model and sensors" of [`../../demo_script.md`](../../demo_script.md): layouts of the
pack repository's layout editor, their thermal network files, and closed-loop scenarios. They are kept here, outside
`scenarios/` (whose files `tests/python/test_scenario_hashes.py` pins), and no test reads them.

## 한국어 요약

- **시연용 두 시나리오(`SCN-CL-OT-AIR-*`)**: 3S4P(S5), 팩 저장소 열 회로망, 공기 60 °C → 420초 뒤 30 °C, 24 A 방전 뒤 5 A.
  센서를 가운데 셀 하나에만 붙인 경우와 모서리 셀에도 붙인 경우입니다. 둘 다 모든 검사 PASS(과온 차단, 회복, 다시 방전).
  센서가 가운데 하나뿐이면 364초에 차단했고 그때 센서 없는 모서리 셀은 57.1 °C였습니다. 모서리에도 붙이면 292초에
  차단했습니다(55.2 °C).
- **질문 대비 두 시나리오(`SCN-CL-OT-SENSOR-*`)**: 공기 44 °C에서 팩이 스스로만 데워지는 경우입니다. 차단은 일어나지만
  온도가 문턱을 너무 천천히 지나 판정은 INCONCLUSIVE(ONSET_AMBIGUOUS)입니다. 왜 공기 온도를 바꾸는지 설명할 때 씁니다.
- 열 숫자는 팩 저장소가 배치 비교용으로 추정한 값이며 실측 팩과 비교한 적이 없습니다.

## Files

| file | what |
|---|---|
| `3s4p_t1_center.layout.json` | 3S4P grid, 2 mm gap; temperature sensor `t1` on cell `c2_2` (the middle), voltage sensor `v1` at a free place. Byte for byte the platform's test file `tests/fixtures/pack_layout/3s4p_grid.layout.json` |
| `3s4p_t1_corner.layout.json` | the same layout with `t1` on cell `c1_1` (a corner), written with `serialize` of the pack repository's `tools/layout_editor/check_layout.py`; no error of its checks |
| `3s4p_t1_center.thermal.json`, `3s4p_t1_corner.thermal.json` | `tools/layout_editor/export_thermal_network.py <layout>` of the pack repository at `4aade65`: the same 29 heat paths and resistances, no base plate; they differ in the layout they name and in the cell of `t1` |
| `SCN-CL-OT-AIR-ONE-SENSOR-01.yaml` | the demo: stage S5, 3S4P, cells from 44 °C, air 60 °C until 420 s and 30 °C from 421 s, 24 A discharge then 5 A from 421 s, 1000 s; heat model `network` with `3s4p_t1_center.*`; one temperature sensor on cell 2-2 (`t1`) |
| `SCN-CL-OT-AIR-TWO-SENSOR-01.yaml` | the same with sensors on cells 2-2 and 1-1 |
| `SCN-CL-OT-SENSOR-CENTER-01.yaml`, `SCN-CL-OT-SENSOR-CORNER-01.yaml` | for questions: air at 44 °C all the time, 24 A, the pack heats itself; the firmware reads `t1` of `3s4p_t1_center.*` or `3s4p_t1_corner.*`; 950 s and 1150 s |

## Run them (pre-flight)

From the clone the app runs in, with MATLAB R2026a, for each scenario file:

```
py -3.12 -m bms_core run-b docs\demo\heat_sensor\SCN-CL-OT-AIR-ONE-SENSOR-01.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --adapter batch
py -3.12 -m bms_core run-b docs\demo\heat_sensor\SCN-CL-OT-AIR-TWO-SENSOR-01.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --adapter batch
```

Each writes a `runs\RUN-<date>-<n>` folder that page ⑥ lists (about 80 s each; the first run after a new harness builder
also builds the model, about a minute more). Page ⑥ draws the cells at the positions of the layout file the job names.

## What the runs gave (2026-11-20, work tree at main `7837eeb` plus the changes of this pull request, MATLAB R2026a)

Shipped example firmware (`dut_v2_example`), DUT configuration of the requirement set (OT trips at 55 °C after 50 ticks,
recovers below 50 °C):

| scenario | run | verdict | OT trip | hottest cell at the trip | recovery |
|---|---|---|---|---|---|
| `SCN-CL-OT-AIR-ONE-SENSOR-01` (sensor 2-2) | `RUN-20261120-0005` | PASS, every check | 364.2 s | 57.1 °C, cell 1-1 (no sensor) | 702.2 s, then 5 A again |
| `SCN-CL-OT-AIR-TWO-SENSOR-01` (sensors 2-2, 1-1) | `RUN-20261120-0006` | PASS, every check | 291.7 s | 55.2 °C, cell 1-1 (sensed) | 641.2 s, then 5 A again |
| `SCN-CL-OT-SENSOR-CENTER-01` (air 44 °C, `t1` on 2-2) | `RUN-20261120-0001` | INCONCLUSIVE (ONSET_AMBIGUOUS); cutoff and trace PASS | 700.2 s | 55.07 °C, cell 2-2 | — |
| `SCN-CL-OT-SENSOR-CORNER-01` (air 44 °C, `t1` on 1-1) | `RUN-20261120-0002` | INCONCLUSIVE (ONSET_AMBIGUOUS); cutoff and trace PASS | 885.5 s | 58.01 °C, cell 2-2 (no sensor) | — |

In hot air the cells at the edge of the pack, which meet the air best, warm first; with one sensor in the middle the
firmware trips 73 s later than with a second sensor on the corner, while that corner is 1.9 K hotter. When the pack
only heats itself the middle cells warm most, and a sensor on the corner trips 185 s later than one in the middle.
Those two runs are INCONCLUSIVE: the temperature passes 55 °C at about 0.8 K per minute, the firmware trips at
55.07 °C and the cells then cool, so the temperature never leaves the ±0.5 °C tolerance band of the requirement and the
moment the firmware had to trip is not defined ([`../../pack_thermal.md`](../../pack_thermal.md), section "Temperature
sensors and the air over a run").

`SCN-CL-OT-AIR-TWO-SENSOR-01` with the ISL94202 adapter firmware of the adapter trials (a monitor IC with its own
temperature protection behind Renesas FSP host code; descriptor `work_isl94202\build\descriptor.json` outside the
repository): PASS, every check; OT at 291.7 s, recovery at 641.2 s.
