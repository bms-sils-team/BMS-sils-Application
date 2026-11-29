# Architecture

> **Module architecture.** [`architecture_modules.md`](architecture_modules.md), approved by the team lead on
> 2026-11-11, divides the platform into 23 functional modules and gives their contracts, dependency rules, gates,
> migration plan and the rules for Claude; the machine-readable module map is
> [`contracts/modules.yaml`](../contracts/modules.yaml). This page describes how the platform works today.
>
> 2026-11-11 팀장이 승인한 모듈 구조(23개 기능 모듈, 계약, 의존 규칙, 게이트, 이전 계획, Claude 규칙)는
> `docs/architecture_modules.md`에, 모듈 지도는 `contracts/modules.yaml`에 있습니다.

```
[Streamlit UI / CLI] ──job.json──▶ [MATLAB bms_engine.run_job]  (Tier B, closed loop)
        │   (DUT pre-flight first)         │  harness per DUT: bms_harness_<ns>s<np>p_<DUT key>.slx
        │                                  ▼
        │                     signals.csv · plant.csv · result.json · coverage/
        ▼                                  │
[bms_core: requirements · generator · oracle · evidence · report] ◀──────┘
        │
        └─────▶ [bms_core.dut_build: DLL + build_record.json] ──▶ [DUT DLL via ctypes]
                                                    (Tier A, tick level, ~3 ms per 100-tick scenario)
```

**Rule: MATLAB never judges.** The engine simulates, logs what the DUT saw and did, and
records provenance. Verdicts come from `bms_core.oracle`, which reads the requirement set
and the logs only (an import-ban test and DUT-vs-requirement mismatch tests enforce it).

## 한국어 요약

이 문서는 플랫폼이 오늘 동작하는 방식을 설명합니다. 2026-11-11 팀장이 승인한 모듈 구조는
`docs/architecture_modules.md`에, 기계 판독용 모듈 지도는 `contracts/modules.yaml`에 있습니다.

- 흐름: UI와 CLI가 job.json을 MATLAB `bms_engine.run_job`에 넘기면(Tier B 폐루프) 엔진이 signals.csv, plant.csv,
  result.json을 기록하고, `bms_core`가 요구사항 세트와 로그만 읽고 판정합니다. Tier A는 DUT DLL을 ctypes로 틱 단위로
  직접 구동합니다.
- 규칙: MATLAB은 판정하지 않습니다. 판정은 `bms_core.oracle`이 요구사항 세트와 로그만으로 합니다.
- 판정: 검사마다 PASS / FAIL / INCONCLUSIVE이고 FAIL > INCONCLUSIVE > PASS 순서로 모읍니다. DUT 빌드·인터페이스
  문제는 DUT_* 사유의 INCONCLUSIVE이고, 실행 조건이 범위 밖인 요구사항은 NOT_APPLICABLE이 되어 판정하지 않습니다.
  추적성은 요구사항별로 계산합니다.
- 플랜트 유효범위 게이트: 셀 모델 정확도에 기대는 결과 상한 검사(CHK-OUTCOME-BOUND)만, 실행이 식별된 셀 모델의 검증
  범위(SOC 구간과 C-rate) 밖으로 나가면 INCONCLUSIVE로 바꿉니다. DUT 동작 검사는 게이트하지 않습니다.
- 재현성: 실행 기록에 DUT 소스와 DLL, 요구사항 세트, 시나리오, 하네스, 플랜트 파일의 해시가 남습니다.

## Pieces

| layer | module | responsibility |
|---|---|---|
| requirements | `bms_core/requirements.py`, `requirements/*.yaml`, `schema/` | load, validate (schema + semantic rules), approvals, derived ticks / float32 values |
| recommendation | `bms_core/recommend.py`, `bms_core/dut_config.py` | datasheet-derived thresholds with source/derivation/assumptions; DUT config derived from a requirement set at given conditions |
| scenarios | `bms_core/scenarios.py`, `generator.py`, `generator_b.py` | spec format (symbolic float32 values, faults), Tier A families, closed-loop families |
| DUT build | `bms_core/dut_build.py`, `tools/build_dut_dll.ps1` | builds DUT C sources into a Tier A DLL with the platform flags and the contract header force-included (`/W4 /WX`, `/FI`) plus an interface probe that warning pragmas cannot switch off (builder 1.1.0), checks the entry definition and export, deletes the old DLL (and the DLL the previous record of the folder names) first and always writes `build_record.json` (status `ok` / `build_failed` / `interface_failed` / `toolchain_missing`, per-file SHA-256, compiler, flags); `describe_folder` proposes a descriptor for a team folder (`docs/dut_interface.md`) |
| harness A | `bms_core/harness_a/dll_runner.py`, `bms_core/harness_a/worker.py`, `bms_core/evidence/suite.py` `open_dut` | ctypes driver for v1/v2 DUT DLLs, float32-exact stimulus, run in a worker process per suite (a DUT that exits, crashes fatally or does not return in time ends only its worker: DUT_RUNTIME for that scenario); the expected interface comes from the build record or the file name (auto-detected only without either, no fallback from v2 to the v1 entry), a build record next to the DLL must describe the loaded bytes and unchanged sources, a v2 DLL needs a record that proves its signature check, the bytes are loaded from a shadow copy named by their SHA-256; every problem is a `DutLoadError` / DUT_* reason, never a traceback |
| harness B | `engine/+bms_engine/` | pack library (Simscape Battery, Detailed cells with two RC pairs and the one-state OCV hysteresis, library `bms_pack_<np>p_rc2h`; per-cell deviation of capacity, R0, OCV, RC resistances and RC time constants), one harness per DUT and Ns x Np (builder 0.4.0: file `bms_harness_<ns>s<np>p_<DUT key>.slx`, built in a private folder and moved into the cache only after a successful build, sidecar written last, at most 8 kept, never one a running job holds a lock file for) with sensor-fault injector, bidirectional FET model, v2 C Caller, Simulink Coverage, CSV export |
| oracle | `bms_core/oracle/` | requirement applicability guard (`applicability.py`), event checks (trip/recovery latency, FET, mask), fail-safe check, reference-model trace, physical cutoff/resume, outcome bounds, plant validity gate |
| evidence | `bms_core/evidence/` | suite runs, per-requirement traceability (`trace.py`), mutation kill matrix |
| report | `bms_core/report/` | self-contained HTML with plots, coverage, limitations, standards evidence map |
| UI | `app/streamlit_app.py` | 7 pages (team firmware attach and build on page ②), background MATLAB worker with cancel |
| plant identification | `engine/+bms_engine/+ident/` | ECM simulate (0-2 RC pairs, one-state hysteresis), OCV/R0/RC/hysteresis fits, hold-out validation per SOC bin, incremental study S0..S7, strict validity maps, shipped-stage decision |

**Simscape plant settings that matter for the evidence (R2026a).** The cell block is the
Battery Equivalent Circuit with `RCPairs = "rc2"` and `HysteresisModel = "oneStateModel"`;
stages without a second pair or without hysteresis get negligible placeholders (R = 1e-7 Ohm,
tau 1 s; hysteresis voltages 0 V), so one library serves every stage. Two R2026a behaviours
constrain the harness: (1) with the hysteresis model in a parallel group, the default
zero-crossing detection chatters on `abs` / `sign` of the cell currents at rest and stops the
run, even when the hysteresis voltages are 0, so the harness sets
`ZeroCrossControl = DisableAll` (every run prints a Simscape warning about it); (2) a nonzero
instantaneous hysteresis voltage cannot be initialised in a parallel group (Np > 1): transient
initialisation fails at the first rest, so `run_job` rejects that combination
(`bms_engine:runJob:instantaneousHysteresis`) and identified hysteresis uses
`instantaneous_v = 0`. The equivalence of the harness with `bms_engine.ident.ecm_simulate` is
checked by `engine/tests/test_ecm_simscape_equivalence.m` (5 cases, worst max 0.0015 mV,
`runs/ecm_simscape_equivalence/equivalence.json`) and, on the shipped stage, by
`engine/tests/test_plant_rc_consistency.m` (max 0.0004 mV on S5 and, since 2026-11-30, on the shipped S7, `runs/plant_rc_consistency/consistency.json`).
`ecm_simulate` extrapolates the SOC tables linearly while Simscape holds the nearest value, so
the two agree only while the stage's SOC breakpoints span 0..1 (true for every plant file).
Both tests use identical cells in each group, where every cell carries I_pack / Np by
construction. The parallel split itself is checked by
`engine/tests/test_parallel_group_equivalence.m`: the S6 stage (two RC pairs, one-state
hysteresis) on 3S4P with per-cell initial SOC (0.12..0.62 inside one group), initial hysteresis
state (-1..+1) and deviations of capacity (-5..+5 %), R0, OCV, RC resistance and RC time
constant, 600 s of rest / -1C / rest / +0.5C / rest / -2C / rest, against an independent group
solver written outside Simscape (per step of at most 2 ms the cell currents of a group solve "equal
terminal voltage, sum = group current"). The solver reads its tables from the plant JSON itself,
not through `bms_engine.m50t_cell_params`, and the test asserts that the tables this loader hands to
the plant equal the JSON (orientation, every temperature column, RC rows, hysteresis vectors), so a
loader defect cannot hide on both sides. The logged group voltages agree to max 0.0003 mV
(tolerance 1 mV) while an equal current split would differ by 67.92 mV, a model without the
hysteresis by 20.71 mV, and a model without any one deviation type by 1.33..2.70 mV (each asserted
above the tolerance, so a plant that dropped one would fail); circulating currents at rest reach
10.01 A (`runs/parallel_group_equivalence/summary.json`, rerun 2026-11-06 with the same numbers as
the run of 2026-11-03). The same test checks
that the instantaneous-hysteresis rejection holds for a heterogeneous group.

**Run information from the engine (not verdicts).** Besides the logs, `run_job` writes engine
facts to `result.json`: the plant file and its SHA-256 (`cell_file`, `cell_file_sha256`), the
stage, model and solver data, and `warnings`, a JSON array of sentences that is present only when
there is one. Today one case writes a warning: a job that gives `pack.initial_hysteresis_state`
for a stage without a hysteresis model runs normally (the state has no electrical effect) and
`result.json` records `pack_initial_hysteresis_state_ignored: true` plus the sentence
(`test_parallel_group_equivalence.m` checks this on S5). The run record carries both in its
`engine` section; the report's run section, the app's results page and `python -m bms_core run-b`
show them, marked as run information. They never change a check.

**The pack current of a tick, and the charger.** The current of tick k is the requested current of
the scenario (`stimulus.request`, + charge), its charge part times the charge permission and its
discharge part times the discharge permission that the DUT gave in tick k - 1 (REQ-ACT-DELAY-01).
The discharge part is a current source: a load draws its current whatever the pack voltage is. The
charge part is a current source too, unless the scenario declares a charger with a voltage setting
(`stimulus.charger`, addition of 2026-11-24): then it is the current setting of a charger that gives
the smaller of the request and the current at which the pack terminals reach `group_voltage_v` x Ns
(constant current, then constant voltage), decided once per tick from the states of the pack.
Only the Python engine models that charger, and the MATLAB engine is not started for such a job
(`docs/charger_model.md`, `contracts/job/1/README.md`). The charger is the surroundings of the pack:
it is recorded with the conditions of the run and in `result.json` (`kernel.charger`), and nothing
judges it.

## Verdict semantics

- PASS / FAIL / INCONCLUSIVE per check, aggregated FAIL > INCONCLUSIVE > PASS.
- INCONCLUSIVE sources: condition not reached, requirement undefined or invalid, ambiguous
  onset inside the tolerance band (ONSET_AMBIGUOUS), a recovery whose condition holds only
  inside that band (RECOVERY_AMBIGUOUS; see "The tolerance band" below), simulation error, a
  plant-dependent outcome bound judged
  outside the cell model's validity envelope (see "Plant validity gate"), behaviour after a
  fail-safe tick (REQ-FS-AFTER-01), a verified requirement that does not apply to the run
  (NOT_APPLICABLE, see "Requirement applicability"), and a DUT that could not be built, loaded
  or called (DUT_* reason codes, see "DUT problems").
- A scenario's designed outcome class (`expect`) may turn a *specific* INCONCLUSIVE into PASS
  with reason `NOT_REACHED_BY_DESIGN` (e.g. "condition never reached" on a no-trip
  scenario); the mapping is explicit in `bms_core/evidence/suite.py`. The plant validity
  demo (`expect: out_of_validity`) is the one designed INCONCLUSIVE that stays
  INCONCLUSIVE: its PLANT_OUT_OF_VALIDITY checks are annotated as designed, never turned
  into PASS, and the run record states whether the designed outcome happened
  (`results.designed_outcome_met`).
- The tolerance band. A requirement gives its thresholds a band per tier (`tolerance`: in
  Tier B 2 mV, 50 mA and 0.5 degC for the shipped set, 0 in Tier A): how well the value the
  DUT saw is known. A sample inside the band decides nothing, on the way into a trip and on
  the way out of it alike (`bms_core/oracle/checks.py`):
  - a trip whose condition qualifies only inside the band is not judged (CHK-ONSET,
    ONSET_AMBIGUOUS), whether the DUT tripped or not;
  - a recovery whose condition holds only inside the band, and that came no earlier than
    the band allows, is not judged (CHK-RECOVERY-LATENCY, RECOVERY_AMBIGUOUS). Until
    2026-11-28 it was a FAIL with EARLY_RECOVERY: a closed-loop run in which the pack cooled
    to 49.91 degC and stayed there, and the firmware recovered on the 50th tick at or below
    its 50.0 degC as the requirement asks, was a FAIL although the reference trace matched
    in every tick. A recovery sooner than the band allows, or without a sample that could
    qualify, is still an EARLY_RECOVERY, and a DUT that stays tripped inside the band is
    judged as before (CHK-RECOVERY-COND, CONDITION_NEVER_MET);
  - where the condition qualifies for certain, the band widens the window the trip or the
    recovery is expected in, as before.
  Such a run is INCONCLUSIVE and not a PASS: to get a judged recovery, let the signal leave
  the band (for OT: cool the pack below 49.5 degC).
- Tick semantics: trip on the N-th consecutive qualifying tick (inclusive float32
  comparison), recovery on the M-th consecutive recovery-qualifying tick, counters reset
  on any non-qualifying tick; fail-safe on an invalid input tick.

**DUT problems.** A problem of the DUT build or of its interface is never a FAIL of the DUT's logic
and never a PASS. Tier A checks the DLL before the first scenario (`open_dut`): no DLL, an empty,
non-x64 or unloadable file, or a build record whose status is `build_failed` / `toolchain_missing`
gives DUT_BUILD_FAILED; a record saying `interface_failed`, a v2 configuration without the exported
`bms_dut_step_v2`, or a call into the DUT that raises gives DUT_INTERFACE; a build record that does
not describe the loaded bytes, names another DLL (left over from an earlier build of that folder) or
records sources and headers that changed after the build gives DUT_RECORD_MISMATCH, and so does a
DLL that exports `bms_dut_step_v2` without a build record that proves its signature check (no
record, a record without the contract header, another version of it, or a builder before 1.1.0)
unless the run allows unverified DLLs (`--allow-unverified-dll`). The DUT runs in a worker process
(`bms_core/harness_a/worker.py`): a DUT that ends that process or does not return within 5 s + 1 ms
per tick gives DUT_RUNTIME for that scenario, and the next one runs in a new worker. Tier B runs a
pre-flight before MATLAB starts (`bms_core/tier_b.py` `preflight_dut`: every descriptor file exists,
else DUT_MISSING_SOURCE; the entry is `bms_dut_step_v2`, else DUT_INTERFACE; the sources pass the
Tier A build rules, else DUT_BUILD_FAILED / DUT_INTERFACE; the host build returns from a smoke run
in a worker process, else DUT_RUNTIME; without a host compiler, team firmware is DUT_BUILD_FAILED
because its signature cannot be verified) and maps the engine's own classification of a failed
custom-code build (`result.json` `error_class`) to the same codes. Every affected scenario then gets
one CHK-DUT INCONCLUSIVE with that code instead of its checks, the suite and run records are still
written, and the CLI ends with exit code 3 (0: no FAIL, 1: at least one FAIL, which wins over 3, 2:
usage error). A v1 DLL without any build record (the mutants) is judged, and the suite records that
no record was found; a mutant whose DLL cannot be judged is listed as not run in the kill matrix.

**Requirement applicability** (`bms_core/oracle/applicability.py`). Before a verified requirement is
judged, its `applicability` (tiers and the closed ranges of ns, np, temperature, requested current
and initial SOC) is compared with what the run declares: in Tier B the job's pack and current
request, in Tier A the conditions given with `--ns / --np / --temperature` (a dimension the run does
not declare is not checked, and the record says so). A requirement that does not apply gets exactly
one CHK-APPLICABILITY, INCONCLUSIVE with reason NOT_APPLICABLE, and none of its own checks; the
reference trace of the requirements that do apply takes the trip flag of such a channel from the log
without judging it. The requested current is a schedule: only the levels in force on the tick grid
until the end of the run count (as `run_job` holds them), and when the level at the start is in the
requirement's range but a later one is not (a charge-then-discharge profile against the charge-only
COV requirement), the requirement is judged on the logs before that level only (`judged_until_s`;
its checks say so, and the reference trace follows its channel's logged flag from there). The
per-requirement result is run information (`results.applicability`).

**Traceability is per requirement** (`bms_core/evidence/trace.py`; `suite_result.json`
`traceability` with its rule in `traceability_basis`, Tier A and Tier B). The verdict of
requirement R in scenario S aggregates only the checks of S whose `req_id` names R (a
comma-separated `req_id`, as on CHK-ENGINE, CHK-REQ-USABLE, CHK-TRACE-REFMODEL and
CHK-PLANT-VALIDITY, names each of its requirements), with the same FAIL > INCONCLUSIVE > PASS
rule. The scenario verdict still aggregates every check. So in a scenario that verifies a trip
requirement and an outcome bound, the trip requirement is PASS when its trip checks pass even
though the gated outcome bound, and with it the scenario, is INCONCLUSIVE. Edge rules:
- a requirement in `verifies` that no check names was not assessed by that scenario: it counts as
  INCONCLUSIVE and as `not_assessed`;
- checks that name a requirement the scenario does not verify (the REQ-FS-AFTER-01 observations
  after a fail-safe tick) are recorded as `observed` and change no count;
- a scenario stored without checks, or whose checks name no requirement at all (older or
  hand-written files), gives each verified requirement the scenario verdict
  (`scenario_verdict_used`), or FAIL when one of its checks failed;
- a FAIL check that names no verified requirement (an empty `req_id`, or only ids outside
  `verifies`), or a scenario recorded as FAIL without any FAIL check, cannot be attributed and is
  a FAIL of every verified requirement ("unattributed FAIL"), so a scenario FAIL always shows on
  the requirements it verifies;
- verdicts are read case-insensitively, `req_id` lists may also be separated by semicolons or
  spaces, and a check verdict other than PASS / FAIL / INCONCLUSIVE counts as INCONCLUSIVE.

The report recomputes the matrix from the checks stored in every suite result and run record, so
suite files written before this rule render per requirement too (a suite file without any checks
falls back to its stored matrix). A requirement that no scenario verifies but an observation
failed on shows as "FAIL (observed)", not "NOT COVERED". `report --latest` loads the suite with
the latest `created_utc` (Tier A or B; not the last folder name, since "SUITE-B-..." sorts after
every "SUITE-2026...") and every `RUN-*` folder, and counts a run only once when that suite
already contains the same execution: a Tier B suite file names the run folder of each result
(`run_id`, written from 2026-11-03 on), and only that folder with the same scenario hash and
verdict is the suite's own; for an older suite file without run ids the scenario hash, the DUT
hash and the verdict must all match. A later run of a suite scenario with another DUT or another
verdict, e.g. a FAIL, is always counted on its own. Run folder ids (`RUN-<day>-<n>`,
`bms_core/run_ids.py`) are one more than the highest number of the day in `runs/` and
`runs/_obsolete*/` and the folder is created exclusively, so moving or deleting runs never makes
a later run reuse an id or write into another run's folder.

## Plant validity gate

Code path: `bms_core/tier_b.py` `judge_tier_b_full` -> `run_plant_envelope` (reads the
run's `result.json`: `cell_stage`, `cell_capacity_ah`, `cell_validity`; `job.json`: pack;
`plant.csv`) -> `bms_core/oracle/plant_validity.py` `evaluate_plant_validity` (pure
evaluation; `_evaluate_map` for a v2 map, the box branch for v1) -> `gate_plant_dependent`
(applies the status to the outcome checks only). The run record keeps the result as
`results.plant_envelope`.

**What the validity is (v2 map, rule "strict-per-bin v2", fixed 2026-11-02).** Every
identified cell parameter stage (`engine/plant/m50t_<stage>.json`) declares `validity`,
computed from hold-outs, never from the fitting data (docs/identification_m50t.md). The
model SOC of every hold-out sample comes from Coulomb counting; the SOC axis is cut into
bins of width 0.1; for each (hold-out, bin) with at least 60 s of samples the RMSE and max
|error| over that bin are computed, and the pair passes when RMSE <= 20 mV and max <= 50 mV.
A bin is validated when at least one counted hold-out has 60 s in it and every counted
hold-out with 60 s in it passes there (counted: not aged, 25 degC chamber, cell confirmed as
M50T, capacity criterion passing where independent). Its C-rate range is the min / max
per-cell C-rate (current / model capacity, negative = discharge) of the counted hold-outs'
samples in that bin (charge limit 0 when none charges there). The plant file carries
`validity.map = [{soc_lo, soc_hi, c_rate_lo, c_rate_hi, n_counted, holdouts}]` (validated
bins only), `validity.rule`, `validity.basis` (every failing counted (hold-out, bin) pair),
`validity.empty` (no bin validated), `validity.temperature_c` ([25 25], temperature not
identified) and, for reference only, `validity.legacy_union_box` (the lenient union box of
the earlier rule, never used by the gate). The closed loop uses the shipped stage
(`engine/plant/shipped_stage.json`: the stage whose map has the largest coverage = sum over
validated bins of 0.1 x C-rate range width; ties to the lower stage; if no stage validates a
bin, the first stage meeting the criteria on H1 with `validity.empty = true`). S0 (datasheet
baseline) declares no validity (its datasheet window is only an operating window for scenario
design), so outcome bounds on S0 runs are PLANT_UNVALIDATED. Older plant files and results
with a v1 box (`soc`, `current_c_rate`, `temperature_c`, optional `empty`) are still evaluated
as a box.

**What it measures for a run.** From the job and `plant.csv`: per group, the SOC of every
distinct initial cell SOC of that group (a scalar, a per-group list cycled over Ns, or Ns x
Np rows) Coulomb-counted with the pack current shared equally by the Np cells and the stage
capacity; the per-cell C-rate (pack current / (stage capacity x Np)); the fixed pack
temperature (no thermal model; a temperature profile in the stimulus only changes what the
DUT's sensor reports). v2 map: the run is `inside` when every plant sample of every group
lies in a validated bin (edges closed, tolerance 1e-6 on SOC and C-rate; the engine's bins are
half-open [lo, hi), so a sample exactly on the edge between a validated and an unvalidated bin
counts as inside) with its C-rate in
that bin's range, and the temperature is in `temperature_c`; otherwise `outside`, and the
issues and `results.plant_envelope.first_violation` give the first violating sample (time,
group, initial SOC, SOC, C-rate, why: SOC in no validated bin, or C-rate outside the range of
the bins holding that SOC) with the number of samples of that cell outside. v1 box: SOC
min / max from the emptiest and fullest cell and C-rate min / max must lie in the box.
The equal split is exact only for identical cells, and `plant.csv` logs no cell current. When the
cells of a parallel group start at different SOCs or have different OCV deviations, currents
circulate between them even at zero pack current, so the per-cell C-rate is not bounded by the
log: such a run is never shown `inside` (status `unknown`, gated as PLANT_UNVALIDATED, the
reason in the issues). When they differ only in capacity, R0, RC resistance or time constant
(e.g. SCN-CL-COV-NSNP-SPREAD-01, or the deviations the app draws), the status is kept and
`results.plant_envelope.approximation` (also in the summary and in the CHK-PLANT-VALIDITY
reason) says that the per-cell C-rate and SOC are the equal split.
Status: `inside`, `outside`, `unvalidated` (no validity declared, an empty map or an empty
box) or `unknown` (no plant log, a judged part without a plant sample, or unequal cells as
above). A judged part has no plant sample when the first command from outside comes in the
first tick of the run (`docs/dut_interface.md`, "How such a run is judged"): the envelope then
holds the temperature only, and the issue says that SOC and current were not evaluated.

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
  becomes INCONCLUSIVE, keeping its expected / measured values as evidence and naming the
  ungated result in the reason; one run-level CHK-PLANT-VALIDITY (req_id = the outcome
  requirement ids) is INCONCLUSIVE with the declared and measured envelope. The reason code
  says why: PLANT_OUT_OF_VALIDITY when the run leaves a non-empty map (or a v1 box), i.e. the
  stage is validated somewhere but not where the run went; PLANT_UNVALIDATED when the stage has
  an empty or missing map (S3 under the strict rule, S0, which declares no validity) or no
  envelope could be evaluated (status `unknown`). An outcome check that is already INCONCLUSIVE
  (no plant log, undefined bound) keeps its own reason.
- Inside: CHK-PLANT-VALIDITY PASS for those ids, and the outcome checks are judged.
- A scenario without outcome requirements gets no CHK-PLANT-VALIDITY: an envelope status is
  not evidence about the DUT and is never a PASS check. Its status (inside / outside,
  measured SOC / C-rate / temperature, issues, stage, basis) is run information: run record
  `results.plant_envelope`, the plant envelope column of the report's run table and a line
  in the report's limitations.
- The closed-loop generator (`bms_core/generator_b.py`, version 0.3.3, default stage = the
  shipped stage, fallback S3) follows this split: trip scenarios verify only trip
  requirements; SCN-CL-COV-SAFE-01 / SCN-CL-CUV-SAFE-01 verify the outcome bounds. With a v2
  map the generator tries the nominal rate (0.3C charge / 0.5C discharge), then each bin's
  limit and lower rates in 0.05C steps, and moves the condition group further into the
  condition and the other groups further away from it until every group's predicted
  trajectory (full request over the run, and at rest after the cutoff) lies in validated
  bins; when no such design exists it keeps the nominal rate and the notes state that the
  claim will be INCONCLUSIVE. The notes name where the rate comes from (nominal, reduced or
  raised) and the predicted status separately, so they never call a run inside and outside at
  once. SCN-CL-OCC-VALIDITY-DEMO-01 verifies an outcome bound at a 1C charge (raised above the
  largest validated charge rate if a map validates 1C), outside the stage's validity
  (`expect: out_of_validity`). SCN-CL-COV-NSNP-SPREAD-01 draws per-cell capacity, R0, RC
  resistance and RC time constant deviations from engine/plant/m50t_spread.json (job fields
  `pack.deviation.capacity_pct / r0_pct / rc_pct / tau_pct`, `ocv_pct` 0). On a stage with the
  one-state OCV hysteresis (S6; since generator 0.3.2) every design uses the hysteresis branch of
  its current direction: the voltage at t = 0 is OCV + Mmax(SOC) + R0*I when charging and
  OCV - Mmax(SOC) - R0*|I| when discharging, the rested voltage after a cutoff OCV +- Mmax, and the
  job starts every cell on that branch (`pack.initial_hysteresis_state` +1 or -1; the plant file's
  default is +1), which the request keeps. Stages without hysteresis get no such field and the
  same designs as before; `generate-b --cell-stage` works on every stage S0..S7 (an error during
  the generation stops it with a message and exit code 2, writing nothing). The COV and CUV
  designs (trip and outcome) raise their rate at most to the current trip of their direction,
  OCC when charging and OCD when discharging, less twice its Tier B tolerance
  (`current_trip_limit`): beyond it that trip would cut the current before the voltage condition
  held for its N ticks, and the reference trace, which models only the verified requirement,
  would report the correct DUT as FAIL. A channel whose condition no SOC reaches at t = 0 below
  that limit is left out and the generator log says why. On the identified S6 that is the CUV
  channel: OCV - Mmax - R0*|I| reaches 2.49 V only at 2C (-38.88 A on 3S4P), while the OCD trip
  is at -26.19 A (1.34C per cell). A run of the earlier 2C design on 2026-11-06 showed exactly
  that failure (OCD trip on tick 19, CUV condition never held for 50 ticks, TRACE_MISMATCH);
  the 9 scenarios S6 now gets gave 7 PASS, 2 INCONCLUSIVE (both predicted by their notes) and 0 FAIL in the closed
  loop, each starting at its design voltage (e.g. COV 4.2106 V designed, 4.21062 V in
  `plant.csv`), in a scratch folder (not `runs/`). On S7, the shipped stage since 2026-11-30, the CUV channel
  is left out as well: its OCV table goes through the rested voltages and stands at 2.69 V at SOC 0, so the static
  t = 0 condition is not met below the OCD trip (2.492 V at SOC 0 and 1.3C, 10 mV of margin asked), and S7 gets 9
  scenarios. The design rule decides this, not the cell: in a run the RC voltages and the falling SOC carry a
  discharged pack below 2.5 V (3S4P on S7: from SOC 5 % at 1C after 105 s).
- Positive control of the gate (since generator 0.3.1): SCN-CL-OCD-VALIDITY-INSIDE-01 verifies the
  same OCD trip requirement as SCN-CL-OCD-STEP-01 (same expect and stop time, so the trip,
  cutoff, recovery and re-trip checks are judged as there) plus the CUV outcome bound, with the
  whole run predicted inside one validated bin: the request is 1.05 x the OCD threshold when that
  fits the bin's C-rate range (else the middle of the admissible window), every group starts so
  that its SOC stays at least 0.01 inside the bin's edges, and the current after the trip (0 A)
  lies in the range too. CHK-PLANT-VALIDITY is then PASS and the outcome bound is judged: the
  gate's inside path, next to the validity demo's outside path. When no OCD trip fits, the
  generator tries OCC with the COV bound (SCN-CL-OCC-VALIDITY-INSIDE-01); with an empty map (S3)
  or when no trip current fits it generates no control, and the generator log (printed by
  `generate-b`) and the validity demo's notes say why. In the validated bin of the positive control (S5: [0.3, 0.4); S7: [0.4, 0.5)) the CUV bound
  (2.0 V) is far from the cell voltage, so a PASS there shows the gate path, not margin at the
  voltage limit; the report marks the control as such in its run table, run section and
  traceability, and its limitations name the outcome claims judged inside the map.

## Industry context

Production SIL setups (virtual ECU level 1, AFE/HAL stubbed) verify the application
layer of the BMS, not the MCU image; the AFE's own hardware protections sit below it.
This platform follows the same split: the DUT is the protection policy behind one C
entry point (`docs/dut_interface.md`).

## Reproducibility

Every run record carries the DUT source and DLL hashes (reproducible `/Brepro` builds),
compiler and flags, requirement-set and scenario hashes, MATLAB version and toolboxes,
harness model hash, solver settings and seeds. A Tier A suite or run record embeds the checked
build record of its DLL (SHA-256 of every source, of every header in the include folders and of
every header the compiler opened, the descriptor hash, compiler and flags) and its status; a Tier B
run record names the DUT files with their hashes, the descriptor hash, the pre-flight result and the
harness the job used (`result.json` `harness`: model, DUT key, built or cached, file hash). Snapshots of generated scenarios are
committed per requirement set and checked against a fresh generation by the tests.

**Deterministic plant identity.** The committed plant files (`engine/plant/m50t_s1..s7.json`,
`shipped_stage.json`, `m50t_spread.json`) hold no wall-clock time and no machine-dependent path,
so code and data alone fix their bytes. `identified_from` says what produced them: the generator
(`bms_engine.ident.run_m50t_study` / `run_m50t_spread`), the repo-relative study folder, the
options, the SHA-256 of every input record (35 inputs of the study: fitting records, hold-outs and
capacity references; the C/10 and 25-pulse GITT files of the 25 spread cells) and, for the stage
files, the content of the rule-4 decision (record, criterion version, counted and
`cell_type_uncertain` cells), not its file hash: the record holds its own creation time and lives
in the gitignored `runs/`, so the plant bytes do not depend on when or where the decision was
recorded. Creation times stay in the gitignored study outputs (`study.json`, `provenance.json`,
`spread.json`). `engine/tests/test_ident_m50t_real.m` regenerates study, spread
and plant files into a temporary folder and asserts that all 9 plant files equal the committed ones
byte for byte and that `engine/plant` and the recorded rule-4 decision are unchanged after the
test. A closed-loop run names its plant by SHA-256 (`result.json` `cell_file_sha256`, copied into
the run record), so the parameters behind a verdict are identified exactly. A run recorded before
the plant files lost their wall-clock fields carries the hash of the earlier file; its numbers
equal those of the committed file (introduction of `docs/identification_m50t.md`), but only a
rerun records the new hash.
