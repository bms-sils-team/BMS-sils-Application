# Fixtures: defective copies of the gauge IC + host MCU example with SMBus

`tests/python/test_dut_gauge_host_smbus.py` builds these folders with the platform builder and judges them
with the generated M50T suite. Each folder is a full copy of `dut/examples/gauge_host_smbus` (eight sources,
five headers) with one change in the driver of the gauge, so it can also be attached on UI page ② as team
firmware.

## 한국어 요약

- SMBus 예제(게이지 IC + 호스트 MCU)의 결함본입니다. 예제 폴더를 그대로 복사한 뒤 게이지 드라이버의 한 곳만
  바꿨습니다.
- 두 결함 모두 호스트와 게이지 사이의 통신에 있습니다. SMBus를 시뮬레이션하기 때문에 판정으로 드러납니다.
- 앱 ② 화면에서 팀 펌웨어로 첨부해 시연에 쓸 수 있습니다.

| folder | change | expected |
|---|---|---|
| `mfc_enable_missing` | only `firmware/gauge_drv.c`: the driver sends the word that switches both FETs off without the word that enables the manual FET control first; the virtual gauge ignores it, as the IC would | builds; FAIL in the 38 scenarios in which OT or UT trips (FET_MISMATCH and TRACE_MISMATCH), every other scenario as for the example |
| `status_byte_order` | only `firmware/gauge_drv.c`: the four bytes of a status block are put together in the wrong order, so the host reports other protections than the gauge has tripped | builds; FAIL in 113 scenarios (FAULTMASK_BIT_MISSING and TRACE_MISMATCH, in 57 of them FET_MISMATCH too), every other scenario as for the example |

The C unit test of the example (`tests/unit/test_gauge_host_smbus.c`) fails on both copies.

A change of `dut/examples/gauge_host_smbus` must be copied into these folders; the test compares the files.
