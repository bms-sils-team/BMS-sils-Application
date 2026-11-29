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

## 1, addition of 2026-11-29 (additive): the charge a load asked for while the charge FET was off

한국어: 충전 FET이 꺼진 동안 부하가 충전(회생)을 요청한 실행의 파일에 `refused_charge_use`가 더해졌습니다. 얼마 동안,
얼마의 전류가 팩으로 들어가지 못했는지와, 그 실행이 회생하는 부하를 선언했는지(`declared`)를 담습니다. 선언이 없으면
아무것도 판정하지 않는다는 것과 선언하는 곳을 문장(`text`)이 말합니다. 선택 항목이고 기존 항목은 그대로입니다. 리드의
결정(2026-11-29)입니다.

- `refused_charge_use`: optional, only in the file of a run in which such a request was refused. Told for a run without
  a charger (`stimulus.charger` of its job) whose request returns current (it has a discharge part and a charge part)
  or that declares a load that regenerates (`pack.regeneration`). Keys: `request_from`, `refused_s`, `stretches`,
  `longest_stretch_s`, `longest_stretch_from_s`, `first_time_s`, `peak_refused_a`, `peak_tick`, `refused_charge_as`,
  `before_first_connection_s`, `declared` (the declaration of the run, or null) and `text` (one line).
- The ticks are the ones CHK-REFUSED-CHARGE counts (`bms_core/oracle/refused_charge.py:refused_charge_use`, ORC), so
  with a declaration the numbers are the ones of that check. Without one the file is the only place that says it.
- A run in which only this is to be told now has a file where it had none. Producer and consumers as before (the
  lines of `run-b`, page ⑥ of the app); a file written before this addition is read as before. No key of
  `run_record.json`, no check id.

## 1, second change of 2026-11-29 (a text, and one key the schema lacked)

한국어: 키는 그대로입니다. 충전 경로와 방전 경로가 따로인 실행(`fet_arrangement`가 `parallel`)의 `refused_charge_use.text`가
"아무것도 판정하지 않으며, 그런 팩이라면 방전 경로로 받았을 충전을 팩 모델이 들여보내지 않았다"고 말합니다(리드 결정,
2026-11-29: 그런 실행은 CHK-REFUSED-CHARGE를 받지 않음). 안내 문장의 "pack page of the app"은 "run page of the app"이
되었습니다(앱에서 선언하는 자리가 ⑤ 화면으로 옮겨짐).

- `refused_charge_use.text` of a run with separate charge and discharge paths (`fet_arrangement` `"parallel"` in the
  file) says that nothing judges the refused charge, whatever the run declares, and what the numbers then are: charge
  the pack model did not let in, which such a pack would have taken through its discharge path
  (`bms_core/recovery.py:refused_use_lines`). Such a run gets no CHK-REFUSED-CHARGE since the same day
  (`contracts/check_registry.yaml`). `declared` still holds what the run declares.
- The lines that say where to declare a body diode or a load that regenerates name "the run page of the app": the
  inputs moved from page ① to page ⑤. A file written before reads as before.
- `fet_arrangement` (`"parallel"`), top level: the producer has written this key since 2026-11-24 for a run that
  declares separate charge and discharge paths (commit 9b17c13), and the schema did not have it, so the file of such
  a run did not validate. Found by a new test that validates one (`tests/python/test_recovery_run.py`). The schema
  and the document now name the key as it is written; no file and no producer changes.

한국어 (위 항목): 충전 경로와 방전 경로가 따로인 실행의 파일에는 2026-11-24부터 최상위 키 `fet_arrangement`(`"parallel"`)가
쓰였는데 스키마에 이 키가 없어서 그런 파일은 스키마 검사를 통과하지 못했습니다. 쓰이는 그대로 스키마와 문서에 더했습니다.
파일과 생성 코드는 바뀌지 않았습니다.
