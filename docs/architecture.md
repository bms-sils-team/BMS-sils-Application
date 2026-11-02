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
  onset inside the tolerance band, simulation error, a plant-dependent outcome bound judged
  outside the cell model's validity envelope (see "Plant validity gate"), behaviour after a
  fail-safe tick (REQ-FS-AFTER-01).
- A scenario's designed outcome class (`expect`) may turn a *specific* INCONCLUSIVE into PASS
  with reason `NOT_REACHED_BY_DESIGN` (e.g. "condition never reached" on a no-trip
  scenario); the mapping is explicit in `bms_core/evidence/suite.py`. The plant validity
  demo (`expect: out_of_validity`) is the one designed INCONCLUSIVE that stays
  INCONCLUSIVE: its PLANT_OUT_OF_VALIDITY checks are annotated as designed, never turned
  into PASS, and the run record states whether the designed outcome happened
  (`results.designed_outcome_met`).
- Tick semantics: trip on the N-th consecutive qualifying tick (inclusive float32
  comparison), recovery on the M-th consecutive recovery-qualifying tick, counters reset
  on any non-qualifying tick; fail-safe on an invalid input tick.

## Plant validity gate

Code: `bms_core/oracle/plant_validity.py` (`evaluate_plant_validity` = pure envelope
evaluation, `gate_plant_dependent` = applying it), called from `judge_tier_b_full` in
`bms_core/tier_b.py`.

**What the envelope is.** Every identified cell parameter stage
(`engine/plant/m50t_<stage>.json`) declares `validity`: the SOC range, the per-cell C-rate
range (relative to the stage capacity, negative = discharge) and the temperature range.
`bms_engine.ident.derive_envelope` computes it from the hold-outs, never from the fitting data
(docs/identification_m50t.md section 8): each hold-out is split into the SOC regions bottom
(< 0.1), core (0.1..0.9) and top (> 0.9); a (hold-out, region) pair passes when it holds at
least 60 s of samples, RMSE <= 20 mV, max |error| <= 50 mV and, where it applies, the
capacity criterion; only non-aged 25 degC hold-outs count. The SOC range is the union of the
passing regions, the C-rate range is the min / max over all passing pairs (extended to 0) and
the temperature is fixed at [25 25] (not identified). The `evidence` array lists the passing
pairs and `basis` every pair that failed. The rule is lenient: one passing pair validates a
region and the C-rate bounds come from the pairs together, so "inside" means inside that
box, not that a hold-out covered the same SOC and current. For S3 the core region passes on 4
of 9 counted hold-outs; no SOC region passes on every counted hold-out. S0 (datasheet
baseline) declares no envelope (`validity` is empty, the datasheet window is kept only as
`operating_window`), so outcome bounds on S0 runs are PLANT_UNVALIDATED.

**What it measures for a run.** From the engine's `result.json` (stage, capacity,
validity), the job (pack, initial SOC per cell, temperature) and `plant.csv`: per-cell
C-rate min/max of the pack current, SOC min/max by Coulomb counting from the emptiest and
fullest cell, and the fixed pack temperature (no thermal model; a temperature profile in
the stimulus only changes what the DUT's sensor reports). Status: `inside`, `outside`,
`unvalidated` (no envelope declared, or an empty derived envelope) or `unknown` (no plant
log).

**What it gates, and why only that.**

| check | depends on cell-model accuracy? | gated |
|---|---|---|
| CHK-OUTCOME-BOUND (requirements of kind `outcome`, e.g. max_group_voltage_v <= 4.25 V on the plant log) | yes: the value *is* a model prediction | yes |
| trip / recovery latency, condition reached, FET formula, fault mask, fail-safe, reference trace | no | no |
| CHK-PHYS-CUTOFF / CHK-PHYS-RESUME | no (actuator model, REQ-ACT-DELAY-01) | no |

The DUT-behaviour checks compare what the DUT did with what the requirement says it must
do *for the inputs it was given*; those inputs are logged tick by tick, and the oracle
recomputes the expected outputs from them. A less accurate plant produces a different input
trajectory, not a wrong judgement of the DUT's response to the trajectory it saw: the
verdict "COV tripped exactly N ticks after max_group_voltage_v first reached 4.20 V" is true
for that log whatever the cell parameters. The physical cutoff check reads the plant current
after the trip, which the ideal FET switch determines, not the cell parameters. What a
less accurate plant does weaken is representativeness (would a real pack reach that
condition at that time?); the report states this as a limitation, not as a verdict.

Outcome claims are different: "the group voltage never exceeds 4.25 V" is a statement about
the true cell voltage, which here is the cell model's output. Such a claim needs a model
validated where the run went (SOC, C-rate, temperature) and, for its margin, the model
error from the hold-outs (tens of mV against a 50 mV gap between the 4.20 V trip and the
4.25 V bound).

**Rules.**

- Outside the envelope (or unvalidated / unknown): every PASS or FAIL CHK-OUTCOME-BOUND
  becomes INCONCLUSIVE with reason PLANT_OUT_OF_VALIDITY (PLANT_UNVALIDATED), keeping its
  expected / measured values as evidence and naming the ungated result in the reason; one
  run-level CHK-PLANT-VALIDITY (req_id = the outcome requirement ids) is INCONCLUSIVE with
  the declared and measured envelope. An outcome check that is already INCONCLUSIVE (no
  plant log, undefined bound) keeps its own reason.
- Inside: CHK-PLANT-VALIDITY PASS for those ids, and the outcome checks are judged.
- A scenario without outcome requirements gets no CHK-PLANT-VALIDITY: an envelope status is
  not evidence about the DUT and is never a PASS check. Its status (inside / outside,
  measured SOC / C-rate / temperature, issues, stage, basis) is run information: run record
  `results.plant_envelope`, the plant envelope column of the report's run table and a line
  in the report's limitations.
- The closed-loop generator (`bms_core/generator_b.py`) follows this split: trip scenarios
  verify only trip requirements; SCN-CL-COV-SAFE-01 / SCN-CL-CUV-SAFE-01 verify the outcome
  bounds with currents inside the stage envelope when it allows them (otherwise the nominal
  current, and the notes predict the INCONCLUSIVE); SCN-CL-OCC-VALIDITY-DEMO-01 verifies an
  outcome bound at a 1C charge, outside the derived S3 (+0.48C) and S4 (+0.31C) envelopes
  (`expect: out_of_validity`).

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
