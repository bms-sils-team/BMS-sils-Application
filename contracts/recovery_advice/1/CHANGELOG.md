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
