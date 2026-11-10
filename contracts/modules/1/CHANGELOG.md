# Changelog: bms-sils/modules/1

## 한국어 요약

모듈 지도의 변경 기록입니다. 2026-11-11(S1)에 설계 부록 A를 `contracts/modules.yaml`로 옮겼고, S1 상태에 맞춘 네 곳만
고쳤습니다(저장소가 GitHub 조직으로 옮겨진 것 포함).

## 1 (2026-11-11, step S1)

- `contracts/modules.yaml` is Appendix A of the design (revised 2026-11-10, approved 2026-11-11), with every path,
  name and line reference checked again against `b6c25e8`.
- Four changes for the S1 state: `tools/regression/compare_closed_loop.py` moved from `planned_files` to `files`
  (S1 creates it); `bms_core/contracts/**` stays planned for the first code that reads a contract (S1 adds no product
  code); the module CON names `contracts/**` under `today`; `repos` names the organization `bms-sils-team`, which
  owned the platform repository when `origin` was checked on 2026-11-11 (ARCH-01 option A), and the pack
  repository planned there.
