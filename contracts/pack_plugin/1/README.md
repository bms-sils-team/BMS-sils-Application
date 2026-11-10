# pack_plugin/1: the pack-plugin manifest (`manifest.json`) (DRAFT)

## 한국어 요약

**초안입니다. 아직 플러그인도, 이 파일을 읽는 코드도 없습니다.** 팩 플러그인마다 `manifest.json` 하나가 있어 플러그인의
신원(id, 버전), 구현하는 플랜트 포트 버전, 변수 이름 공간, 기능(열 모델, 배치, 주변 온도 입력 등), 사용자 옵션(셀 간격
등과 그것이 모델 구조를 바꾸는지), 선언한 추가 출력, 데이터 파일의 출처와 라이선스, 시험한 크기, 파일 목록과 해시를
적습니다(계약 C27). 형식은 [`manifest.schema.json`](manifest.schema.json)에 있습니다. 플랫폼(PHOST)은 이 파일로 옵션을
검사하고 팩 신원을 만들며, 전기적 동작이 바뀌는 릴리스는 `electrical_change: true`와 메이저 버전으로 표시해야 합니다.
작성은 팀원(팩 저장소), 읽기는 플랫폼입니다.

## Status and identity

| item | value |
|---|---|
| contract | C27 `bms-sils/pack-plugin/1` |
| status | **draft, not enforced**: no plugin and no reader exist before step S3; the S2b bench (on a branch) is the first user |
| schema | [`manifest.schema.json`](manifest.schema.json) (draft) |
| file | pack repository `plugins/<id>/manifest.json`; a vendored release in the platform at `engine/plugins/pack/<id>/manifest.json`; the reference plugin at `engine/plugins/pack/m50t_rc2h/manifest.json` |
| producer | PACK (the teammate's plugins; the lead for the frozen reference plugin) |
| consumers | PHOST (option and layout checks, registry, identity, structural SHA-256), LOOP (`manifest()` of the plant port), UI (the options form of page 1), RPT |

## Fields

| field | meaning |
|---|---|
| `schema` | `bms-sils/pack-plugin/1` |
| `id`, `version` | plugin id (`^[a-z][a-z0-9_]*$`) and semantic version: patch = no output changes; minor = a new optional capability or option with today's behaviour when absent; major = a contract change or an electrical change |
| `contract` | the plant-port version the plugin implements, `bms-sils/plant-port/1.0` ([`../../plant_port/1.0/`](../../plant_port/1.0/README.md)) |
| `package`, `library_prefix` | MATLAB package `bms_pack_<id>` and the prefix of the generated library names |
| `var_namespace` | the prefix of every model-workspace variable of the plugin, or the explicit list of the reference plugin; never a reserved name |
| `cell` | `LG INR21700-M50T` (fixed) |
| `electrical_change` | true when the electrical behaviour differs from the previous release (a semver major; the lead's review, re-recorded evidence and a new baseline follow) |
| `capabilities` | booleans `thermal`, `layout`, `ambient_input`, `initial_temperature`, `per_cell_outputs`, `plant_faults` |
| `options` | one entry per option name: `type` (number, integer, enum, bool or file), `unit`, `min`, `max`, `values`, `default`, `structural`, `label`, `help`; a structural option enters the structural SHA-256 (library name and harness key) |
| `outputs` | the optional outputs the plugin declares: `temp_cell_c`, `soc_cell`, `i_cell_a` |
| `sensing_node` | where `v_group_v` is measured; required when the plugin adds resistance between the cells and the sense points (decision ARCH-20) |
| `parameter_files` | every data file the plugin reads: `path`, `sha256`, `provenance {source, citation, licence, method}` |
| `thermal_validity` | the declared thermal validity of a thermal plugin (C33), or null |
| `tested_sizes` | `[{ns, np, sim_s_per_s}]` |
| `files` | every file of the plugin with its SHA-256 |
| `source` | `{repo, tag, commit}` |

Licences: every file under `parameter_files` needs a licence that allows use and redistribution in the private platform
repository with attribution (as the CC BY 4.0 datasets of `docs/data_manifest.yaml`); the import tool and the
conformance kit refuse a plugin without it, and no public dataset is committed.

## Example (illustration only: the values are invented to show the format)

```json
{
  "schema": "bms-sils/pack-plugin/1",
  "id": "m50t_pack",
  "version": "0.1.0",
  "contract": "bms-sils/plant-port/1.0",
  "package": "bms_pack_m50t_pack",
  "library_prefix": "bms_pack_m50t_pack",
  "var_namespace": "mpk_",
  "cell": "LG INR21700-M50T",
  "electrical_change": false,
  "capabilities": {"thermal": false, "layout": true, "ambient_input": false, "initial_temperature": false,
                   "per_cell_outputs": false, "plant_faults": false},
  "options": {
    "cell_spacing_mm": {"type": "number", "unit": "mm", "min": 0.5, "max": 10, "default": 1.0, "structural": true,
                        "label": "Gap between neighbouring cells", "help": "No electrical effect without a thermal model"},
    "layout": {"type": "file", "default": null, "structural": true, "label": "Layout file (layout/1)"}
  },
  "outputs": [],
  "parameter_files": [],
  "thermal_validity": null,
  "tested_sizes": [{"ns": 3, "np": 4, "sim_s_per_s": 3.0}],
  "files": [{"path": "+bms_pack_m50t_pack/build.m", "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}],
  "source": {"repo": "pack", "tag": null, "commit": null}
}
```

`tests/python/test_contracts.py` checks that the draft schema is a valid JSON Schema and that this example fits it.
