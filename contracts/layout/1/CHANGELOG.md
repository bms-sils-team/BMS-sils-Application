# Changelog: bms-sils/layout/1

## 한국어 요약

배치 파일 머리말 계약의 변경 기록입니다. 2026-11-11(S1)에 설계 3.4절(C28)을 초안으로 적었습니다. 2026-11-19에 플랫폼의
판독기(`bms_core/pack_host.py`)가 생겼고 형식은 그대로입니다. 아직 어떤 실행도 배치 파일을 쓰지 않습니다.

## 1 draft, note of 2026-11-19 (no change of the format)

- The platform has a reader: `bms_core/pack_host.py` (`read_layout`, `layout_problems`), used by page ① of the app.
  It checks the rules of this README with the schema of this folder; the format, the schema and the example do not
  change. The README's status line says so.

## 1 draft (2026-11-11, step S1)

- Draft of design section 3.4 (C28): `README.md` and `layout.schema.json` (the header) with an example. Not enforced:
  no layout file and no reader exist yet.
