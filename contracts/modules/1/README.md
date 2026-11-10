# modules/1: the module map (`contracts/modules.yaml`)

## 한국어 요약

`contracts/modules.yaml`은 플랫폼의 기능 모듈 23개와 SAF의 하위 모듈 VOCAB, 동결된 LEGACY를 코드에 연결하는
지도입니다(계약 C32).
모든 Python 파일의 기본 담당 모듈, 섞인 파일에서 다른 모듈이 가진 이름, 여러 모듈로 나뉠 이름(split), 모듈마다 허용된
import 목록과 계층, 그리고 오늘의 경계 위반 20개(DEBT)를 적습니다. 경계 테스트(`tests/python/test_module_boundaries.py`)가
이 파일로 import 규칙을 검사하고, 두 저장소의 `CLAUDE.md`가 이 파일을 가리킵니다. 내용은 설계 문서 부록 A이며
2026-11-11 팀장 승인 뒤 S1 상태에 맞춘 세 가지 변경만 있습니다(파일 머리 주석).

## Status and identity

| item | value |
|---|---|
| contract | C32 `bms-sils/modules/1` |
| status | in force from S1: approved by the team lead on 2026-11-11 with the design (`docs/architecture_modules.md`, Appendix A) |
| file | [`../../modules.yaml`](../../modules.yaml) |
| producer | the lead |
| consumers | `tests/python/test_module_boundaries.py` (rules R2-R4 of the design), the `CLAUDE.md` of both repositories, `tests/python/test_contracts.py` (paths and names exist) |

## Keys

| key | meaning |
|---|---|
| `schema`, `reference_commit` | `bms-sils/modules/1`; the commit the paths, names and line numbers were checked against |
| `layers` | layer number -> module ids (L0 CON, VOCAB ... L9 CLI, UI); a module may import only lower layers its `allowed` list names |
| `outside_python` | modules without Python code (PACK, LAYOUT, SENSE, ACT, LEGACY), checked by MATLAB tests and the conformance kit |
| `repos` | the platform and the pack repository with the access of the lead and the teammate |
| `resolution` | the rules R-A1..R-A8 that map files, names and imports to modules |
| `files` | the default owner of every Python file under `bms_core/`, `app/` and `tools/` (glob patterns allowed) |
| `planned_files` | files that later steps create, with their owner and step |
| `names` | per mixed file, the top-level names that belong to another module than the file's default owner |
| `split` | names with one current owner whose code later goes to several modules, each part of a named debt |
| `modules` | per module id: `name`, `owner`, `repo`, `today` (where the code is now), `target` (after the demo), `allowed` (a module id, or `{module: [names]}`), notes |
| `other_paths` | owners of the tracked paths that are not Python files |
| `debt` | today's departures (`DEBT-01` .. `DEBT-20`): import-level debts carry a machine-checked `match`, mixed files a `file`, the others are checked by their own tests or gates; each names the step that removes it |

## Changes

- A new Python file gets its `files` entry in the same change; a name moved to another module gets its `names` entry.
- An allowance, an owner, a layer or a debt changes only on the lead's decision; a debt is deleted in the change that
  removes its departure (the boundary test fails on a stale debt, rule R-A8).
- Paths and names are checked against the code by `tests/python/test_contracts.py` and the boundary test.
