# Fixtures: defective copies of the gauge IC + host MCU example

`tests/python/test_dut_gauge_host.py` builds these folders with the platform builder and judges them with the
generated M50T suite. Each folder is a full copy of `dut/examples/gauge_host` (three sources, two headers) with
one change, so it can also be attached on UI page ② as team firmware.

## 한국어 요약

- 게이지 IC + 호스트 MCU 예제의 결함본입니다. 예제 폴더를 그대로 복사한 뒤 한 곳만 바꿨습니다.
- 앱 ② 화면에서 팀 펌웨어로 첨부해 시연에 쓸 수 있습니다.

| folder | change | expected |
|---|---|---|
| `temperature_policy_missing` | only `host/host_app.c`: the host leaves a temperature fault to the gauge, which disables only the direction in use | builds; FAIL in the 38 scenarios in which OT or UT trips (FET_MISMATCH and TRACE_MISMATCH), every other scenario as for the example |

A change of `dut/examples/gauge_host` must be copied into these folders; the test compares the files.
