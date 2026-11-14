# Changelog: bms-sils/plant-port/1.0

## 한국어 요약

플랜트 포트 계약의 변경 기록입니다. 2026-11-11(S1)에 설계 3.4절(C26)을 초안으로 적었고, 아직 어떤 코드도 이를 쓰지
않습니다. 2026-11-13에 예약 이름 세 개(`log_telemetry`, `SimCustomInitializer`, `SimCustomSourceCode`)를 더했습니다.
2026-11-14에 예약 이름 세 개(`log_commands`, `log_report`, 변수 `dut_commands_ts`)를 더했습니다.

## 1.0 draft, addition of 2026-11-14

- `reserved_names.yaml`: the logged signals `log_commands` and `log_report`, and the model-workspace variable
  `dut_commands_ts` (new key `conditional_variables`; it starts with the reserved prefix `dut_`). The kernel uses them
  only in the harness of a DUT with the command or the report entry; the harness of a DUT without one is unchanged.
  Still a draft, not enforced.

## 1.0 draft, addition of 2026-11-13

- `reserved_names.yaml`: the logged signal `log_telemetry` and the model settings `SimCustomInitializer` and
  `SimCustomSourceCode`. The kernel uses them only in the harness of a DUT with an optional entry (reset, telemetry);
  the harness of a DUT without one is unchanged. Still a draft, not enforced.

## 1.0 draft (2026-11-11, step S1)

- Draft of design section 3.4 (C26): the five functions, the ports, the rules, and the reserved names read from
  `b6c25e8` (`reserved_names.yaml`). Not enforced: no plugin exists before step S3.
