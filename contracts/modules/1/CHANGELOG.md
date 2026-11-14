# Changelog: bms-sils/modules/1

## 한국어 요약

모듈 지도의 변경 기록입니다. 2026-11-11(S1)에 설계 부록 A를 `contracts/modules.yaml`로 옮겼고, S1 상태에 맞춘 네 곳만
고쳤습니다(저장소가 GitHub 조직으로 옮겨진 것 포함). 2026-11-14에 새 파일 `bms_core/long_run.py`(호스트 실행기의 장시간
실행 모드)를 RUN 모듈의 파일로 등록했습니다. 허용 목록, 계층, 기존 파일의 담당은 바뀌지 않았습니다.

## 1, addition of 2026-11-14 (additive)

- New file `bms_core/long_run.py` with the default owner RUN (`files`, and the `today` list of RUN): the long-run
  mode of the host runner. It imports CELL names (the plant-file readers in `bms_core/generator_b.py`), DUT
  (`bms_core/dut_build.py`, `bms_core/harness_a`, `open_dut`) and CON (`__version__`), all in the `allowed` list
  of RUN.
- `bms_core/report/long_run.py` (the overview plot of a long run) is covered by the entry `bms_core/report/**`
  (RPT), and the tick stepper by `bms_core/harness_a/**` (DUT). The command `cmd_long_run` in `bms_core/cli.py`
  keeps the file's default owner CLI: it calls RUN and RPT, which CLI may.
- No allowance, layer, owner of an existing file or debt changes.

## 1 (2026-11-11, step S1)

- `contracts/modules.yaml` is Appendix A of the design (revised 2026-11-10, approved 2026-11-11), with every path,
  name and line reference checked again against `b6c25e8`.
- Four changes for the S1 state: `tools/regression/compare_closed_loop.py` moved from `planned_files` to `files`
  (S1 creates it); `bms_core/contracts/**` stays planned for the first code that reads a contract (S1 adds no product
  code); the module CON names `contracts/**` under `today`; `repos` names the organization `bms-sils-team`, which
  owned the platform repository when `origin` was checked on 2026-11-11 (ARCH-01 option A), and the pack
  repository planned there.
