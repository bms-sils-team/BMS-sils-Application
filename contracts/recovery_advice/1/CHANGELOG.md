# Changelog: bms-sils/recovery-advice/1

## 한국어 요약

`recovery_advice.json`의 변경 기록입니다. 2026-11-24에 처음 만들었습니다: 폐루프 실행 폴더에 생기는 선택 파일이고,
걸린 전압 보호의 복귀 조언과 바디 다이오드 사용을 담습니다. 판정이 아니며 실행 기록(`run_record.json`)의 키는 바뀌지
않습니다.

## 1 (2026-11-24)

- New optional file of a closed-loop run folder, next to `run_record.json` (contract C19): the recovery advice for
  the verified voltage protections that tripped, and the body diode use of the run.
- Producer `bms_core/recovery.py` (RUN), called by `bms_core/tier_b.py:run_tier_b` after a run was judged; numbers
  from `bms_core/oracle/recovery_advice.py` and `bms_core/oracle/body_diode.py:body_diode_use` (ORC). Consumers: the
  lines of `run-b` (CLI), a section of a run in the HTML report (RPT), page ⑥ of the app (UI).
- No key of `run_record.json` and no check: a run without the file keeps every byte of its record and of its report.

## 1, addition of 2026-11-24 (additive): what can be changed

한국어: 선언한 바디 다이오드 한계를 넘은 실행의 파일에 "바꿀 수 있는 것" 문장 목록(`body_diode_use.changes`)과, FET별로
어떤 보호 플래그가 서 있었는지(`tripped_while`), 한계를 넘은 가장 긴 시간(`longest_over_limit_s`), 검사와 같은 기준으로
한계를 넘었는지(`limit_exceeded`)가 더해졌습니다. 모두 선택 항목이고 기존 항목은 그대로입니다.

- `body_diode_use.by_fet.<fet>`, with a declared diode only: `tripped_while` (the protection flags of the log that
  were set in a tick whose enables left the diode to carry the current), `longest_over_limit_s` and `limit_exceeded`
  (above the limit on consecutive ticks that span more than `for_s`, as CHK-BODY-DIODE counts it). The entry of a run
  without a declaration is the one it was.
- `body_diode_use.changes`: optional list of sentences, only for a run whose declared limit was exceeded: the facts of
  the run and the places where it can change (the current, the FET, the state, the part). Information, no verdict.
- Producer and consumers as before; a file written before this addition is read as before (the readers work the
  sentences out from the fields it has). No key of `run_record.json`, no check id.
