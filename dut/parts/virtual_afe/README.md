# Platform part "virtual_afe"

The core of a virtual analog front end (AFE, a battery monitor IC) for drafted host adapters
([`docs/ai_adapter.md`](../../../docs/ai_adapter.md), "Platform parts"). It is a model, not firmware under test.

| file | what it is |
|---|---|
| `virtual_afe_core.h` | the description of the part and its calls; the request for an adapter draft shows it to the model |
| `virtual_afe_core.c` | the part: one measurement per control period in SI units, the two FET requests of the host, the new-measurement flag |
| `example/example_board.c` | what an adapter adds around host firmware: the register front of an invented IC, the board functions, the contract entries; the request shows it as the example |
| `example/example_fw.c`, `example_fw.h` | a small host firmware made up for the example; the only file here with protection logic |

## 한국어 요약

- 호스트 MCU 어댑터 초안이 쓰는 플랫폼 부품입니다. 시험 대상 펌웨어가 아니라 모델입니다.
- AFE(배터리 모니터 IC)의 핵심만 가집니다: 제어 주기마다 받은 측정값(SI 단위), 호스트가 쓴 FET 요청 두 개,
  "새 측정값" 플래그와 ALERT 핀 수준.
- 아무것도 판단하지 않습니다. 임계값·지연·보호가 없고, AFE 칩이 하드웨어로 가진 보호(과전압, 저전압, 과전류,
  단락)는 모델에 없습니다. 레지스터 맵도 없어서, 실제 IC의 레지스터는 초안이 그 IC의 문서를 보고 이 부품 위에
  씁니다.
- 초안은 이 부품과 가상 게이지 중 하나만 씁니다. 보호를 게이지 IC에 맡기는 펌웨어는 가상 게이지, 스스로 판단하고
  IC를 통해 FET를 여닫는 펌웨어는 이 부품입니다.
- `example/`은 요청문에 예시로 들어가는 파일입니다. 그 안의 IC와 펌웨어는 지어낸 것입니다.

## What it does

The part measures and obeys. It decides nothing: it has no threshold, no delay and no protection, and the
protections that an AFE has in hardware (over-voltage, under-voltage, over-current, short circuit) are not
modelled. It has no register map: the registers of a concrete IC are a register front that a draft writes on top of
it from the document of that IC.

`bms_core/adapter_ai.py` (`PLATFORM_PARTS`) copies the two files of the part into the work folder of an adapter
that names it and compiles them with the drafted files, with warnings as errors. A draft builds with this part or
with the virtual gauge (`dut/examples/gauge_host_smbus/sim/virtual_gauge.*`), never with both: the gauge decides the
protections and the FETs itself.

`dut/examples/afe_host_i2c` has a model of one IC, the TI BQ76952, with its own register map. That model and this
part share no code.

Tests: `tests/python/test_adapter_afe_part.py` (the part called directly, the example as a prepared draft, the
check of a draft, the request).
