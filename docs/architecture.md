# Architecture

```
[Streamlit UI / CLI] ──job.json──▶ [MATLAB bms_engine.run_job]  (Tier B, closed loop)
        │                                  │  static harness bms_harness_<ns>s<np>p.slx
        │                                  ▼
        │                     signals.csv · plant.csv · result.json · coverage/
        ▼                                  │
[bms_core: requirements · generator · oracle · evidence · report] ◀──────┘
        │
        └─────▶ [DUT DLL via ctypes] (Tier A, tick level, ~1 ms per scenario)
```

**Rule: MATLAB never judges.** The engine simulates, logs what the DUT saw and did, and
records provenance. Verdicts come from `bms_core.oracle`, which reads the requirement set
and the logs only (an import-ban test and DUT-vs-requirement mismatch tests enforce it).

## Pieces

| layer | module | responsibility |
|---|---|---|
| requirements | `bms_core/requirements.py`, `requirements/*.yaml`, `schema/` | load, validate (schema + semantic rules), approvals, derived ticks / float32 values |
| recommendation | `bms_core/recommend.py`, `bms_core/dut_config.py` | datasheet-derived thresholds with source/derivation/assumptions; DUT config derived from a requirement set at given conditions |
| scenarios | `bms_core/scenarios.py`, `generator.py`, `generator_b.py` | spec format (symbolic float32 values, faults), Tier A families, closed-loop families |
| harness A | `bms_core/harness_a/dll_runner.py` | ctypes driver for v1/v2 DUT DLLs (auto-detected), float32-exact stimulus |
| harness B | `engine/+bms_engine/` | pack library (Simscape Battery, Detailed cells, per-cell deviation), static harness with sensor-fault injector, bidirectional FET model, v2 C Caller, Simulink Coverage, CSV export |
| oracle | `bms_core/oracle/` | event checks (trip/recovery latency, FET, mask), fail-safe check, reference-model trace, physical cutoff/resume, outcome bounds, plant validity gate |
| evidence | `bms_core/evidence/` | suite runs, traceability, mutation kill matrix |
| report | `bms_core/report/` | self-contained HTML with plots, coverage, limitations, standards evidence map |
| UI | `app/streamlit_app.py` | 7 pages, background MATLAB worker with cancel |
| plant identification | `engine/+bms_engine/+ident/` | ECM simulate, OCV/R0/RC fits, hold-out validation, incremental study S0..S4 |

## Verdict semantics

- PASS / FAIL / INCONCLUSIVE per check, aggregated FAIL > INCONCLUSIVE > PASS.
- INCONCLUSIVE sources: condition not reached, requirement undefined or invalid, ambiguous
  onset inside the tolerance band, simulation error, plant outside its validity envelope,
  behaviour after a fail-safe tick (REQ-FS-AFTER-01).
- A scenario's designed outcome class (`expect`) may turn a *specific* INCONCLUSIVE into PASS
  with reason `NOT_REACHED_BY_DESIGN` (e.g. "condition never reached" on a no-trip
  scenario); the mapping is explicit in `bms_core/evidence/suite.py`.
- Tick semantics: trip on the N-th consecutive qualifying tick (inclusive float32
  comparison), recovery on the M-th consecutive recovery-qualifying tick, counters reset
  on any non-qualifying tick; fail-safe on an invalid input tick.

## Industry context

Production SIL setups (virtual ECU level 1, AFE/HAL stubbed) verify the application
layer of the BMS, not the MCU image; the AFE's own hardware protections sit below it.
This platform follows the same split: the DUT is the protection policy behind one C
entry point (`docs/dut_interface.md`).

## Reproducibility

Every run record carries the DUT source and DLL hashes (reproducible `/Brepro` builds),
compiler and flags, requirement-set and scenario hashes, MATLAB version and toolboxes,
harness model hash, solver settings and seeds. Snapshots of generated scenarios are
committed per requirement set and checked against a fresh generation by the tests.
