# layout/1: the header of a layout file (`layouts/*.layout.json`) (DRAFT)

## 한국어 요약

**초안입니다. 아직 배치 파일도, 이를 읽는 코드도 없습니다.** 팀원의 드래그앤드롭 배치 편집기가 만드는 배치 파일의
머리말 형식입니다(계약 C28). 머리말에는 `ns`, `np`, 단위(mm), 셀마다 위치(`k`, `j`, `id`, `x_mm`, `y_mm`, 회전), 센서
목록이 있고, 본문(`plugin`)은 팩 플러그인만 읽습니다. 플랫폼(PHOST)은 MATLAB을 시작하기 전에 머리말만 검사합니다:
ns와 np가 job과 같은지, 모든 셀 (k, j)가 정확히 한 번씩 있는지, 센서가 있는지, 파일의 SHA-256이 job에 적힌 값과 같은지.
판정기(오라클)는 배치 파일을 읽지 않습니다. 형식은 [`layout.schema.json`](layout.schema.json)에 있습니다.

## Status and identity

| item | value |
|---|---|
| contract | C28 `bms-sils/layout/1` |
| status | **draft, not enforced**: no layout file and no reader exist yet; the layout editor (M05 LAYOUT) and PHOST's pre-flight (S3d) are the first producer and reader |
| schema | [`layout.schema.json`](layout.schema.json) (draft, the header only) |
| file | pack repository `layouts/*.layout.json` |
| producer | LAYOUT (the teammate's layout editor, pack repository) |
| consumers | PACK (the body), PHOST (the header pre-flight), the UI preview, RPT; never ORC |
| identity | the SHA-256 of the file bytes, referenced from job/1.1 as `pack.options.layout {file, sha256}`; the platform records it |

## Header

- `schema`: `bms-sils/layout/1`; `ns`, `np`: the pack size the layout is for; `units`: `mm`.
- `cells`: one entry per cell with `k` (series group 1..ns, the group of plant.csv `v_group_<k>`), `j` (parallel
  position 1..np, the column of the `initial_soc` and deviation rows), `id`, `x_mm`, `y_mm` and an optional
  `rotation_deg`.
- `sensors`: `[{id, kind temperature or voltage, at}]`, `at` being a cell id or a position `{x_mm, y_mm}`.
- `plugin`: the body, private to the pack plugin.

Rules the schema cannot state, checked by PHOST's `layout_problems(header, ns, np, sha256)` before MATLAB starts (a
violation is SCENARIO_INVALID): `ns` and `np` equal the job's; every cell (k, j) with 1 <= k <= ns and 1 <= j <= np
appears exactly once; cell ids and sensor ids are unique; a sensor's `at` names an existing cell; the file's SHA-256
equals the one in the job.

Without a thermal model the layout has no physical effect; a plugin that receives one says so in its `facts`
([`../../plant_port/1.0/`](../../plant_port/1.0/README.md)).

## Example (illustration only: a 2S2P layout with invented positions)

```json
{
  "schema": "bms-sils/layout/1",
  "ns": 2,
  "np": 2,
  "units": "mm",
  "cells": [
    {"k": 1, "j": 1, "id": "C11", "x_mm": 0.0, "y_mm": 0.0},
    {"k": 1, "j": 2, "id": "C12", "x_mm": 22.0, "y_mm": 0.0},
    {"k": 2, "j": 1, "id": "C21", "x_mm": 0.0, "y_mm": 22.0, "rotation_deg": 180},
    {"k": 2, "j": 2, "id": "C22", "x_mm": 22.0, "y_mm": 22.0, "rotation_deg": 180}
  ],
  "sensors": [{"id": "T1", "kind": "temperature", "at": "C12"}],
  "plugin": {"housing": "two-row holder"}
}
```

`tests/python/test_contracts.py` checks that the draft schema is a valid JSON Schema and that this example fits it,
including the rule that every (k, j) appears exactly once.
