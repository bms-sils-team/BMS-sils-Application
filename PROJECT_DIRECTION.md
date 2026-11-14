# BMS SILS project direction

## Fixed project objective

The primary objective of this project is to verify the functional behavior and
robustness of host-compilable BMS Pure-C protection software in a closed-loop
software-in-the-loop (SIL) environment.

The project does **not** attempt to certify a product as ISO 26262 compliant or
to determine an Automotive SPICE capability level. Relevant parts of ISO 26262
and Automotive SPICE are used as references for making the C-code verification
process, traceability, and evidence package technically defensible.

In one sentence:

> This is a C-code verification platform that applies selected verification
> principles from ISO 26262 and Automotive SPICE; it is not a standards
> certification or process-assessment tool.

This principle is the baseline for future design decisions, implementation,
documentation, and explanations of the project.

## Project focus (decision of 2026-11-11)

On 2026-11-11 the team lead fixed the focus of the remaining work and of the
final demo (2026-11-25): the **firmware verification platform**. The virtual
battery pack is the test partner and the requirement set is the basis of every
verdict; neither is a topic of its own. Until the demo no new function is
added: the work is to tidy, to prove and to present. How much of the safety
concept and of the virtual pack the demo shows is decided on 2026-11-18.

One exception was decided on 2026-11-13: support for packs of the type gauge
IC + host MCU starts before the demo (`docs/project_focus.md`, section 8).

- [`docs/project_focus.md`](docs/project_focus.md): what BMS SILS is, the
  project in one sentence, what is verified and what is not (chip types, pack
  configurations, vendor libraries), the definition of done, what is on hold
  and what follows after the demo.
- [`docs/performance_validation.md`](docs/performance_validation.md): the
  measured performance of the platform, with the target, the evidence and the
  command behind every number, and the limits.

This decision changes no rule of this page. It brings the work back to the
objective above.

## Verification target

The initial device under test is a hardware-independent Pure-C BMS protection
module with a defined input/output contract. The first supported functions are:

- COV: cell overvoltage protection
- CUV: cell undervoltage protection
- OCC: charge overcurrent protection
- OCD: discharge overcurrent protection
- Trip qualification delay
- Recovery threshold and recovery delay
- Hysteresis, repeated-trip counting, and latch/reset behavior as later
  extensions

The SIL environment shall compare the software behavior against an independent,
user-approved protection requirement. It shall not infer the expected result
from the implementation being tested.

For example, a threshold read from the C source is a property of the DUT, not
automatically the correct answer. The expected threshold, delay, recovery
condition, and required FET state must come from a separate requirement or
test-oracle definition.

## Core verification outputs

The platform should ultimately produce engineering results such as:

- requirement-based PASS, FAIL, or INCONCLUSIVE
- Trip and Recovery latency
- charge/discharge permission and FET command behavior
- false-trip and missed-trip detection
- boundary-value behavior immediately below, at, and above a threshold
- behavior under intermittent faults, sensor offset, noise, and frozen signals
- regression results between software versions
- structural coverage where the available toolchain supports it
- a minimal reproducible scenario for each detected failure
- explicit model-validity limits and unverified areas

`INCONCLUSIVE` is required when the requirement is ambiguous, an input is
missing, or the scenario lies outside the validated range of the battery model.

## Role of ISO 26262

The project refers primarily to software-level verification concepts associated
with ISO 26262 Part 6, such as:

- software safety requirement-based verification
- software unit verification
- software integration and verification
- boundary-value and fault-oriented testing
- structural coverage and regression evidence
- traceability between requirements, tests, and results

Supporting-process concepts from ISO 26262 Part 8, including configuration,
change, documentation, and confidence in software tools, may be reflected in
the evidence package when feasible.

The application must not output claims such as `ISO 26262 certified`,
`ISO 26262 compliant`, or `ASIL-D achieved`. HARA, ASIL determination, safety
goals, hardware development, safety management, confirmation measures, and the
complete safety case remain outside the SIL application's judgment scope.

### Team-authored draft safety concept (amendment of 2026-11-06, decision D-01)

The platform may carry a team-authored, DRAFT safety concept (safety goals,
ASIL values, time budgets, hazard limits, detection thresholds, safe states,
regulation references) as traceability metadata. It never determines, derives
or judges these values. Checkable content of a safety requirement (a time
budget, a safe state, a plausibility window) is verified like any other
requirement (PASS / FAIL / INCONCLUSIVE). Classification metadata (ASIL, S/E/C,
credit, regulation references) never changes a verdict. Statements about
standards and regulations use only: evidence generated / partial / missing /
not applicable in SIL.

This paragraph adopts, word for word, the amendment proposed in
`docs/safety/design_ev_bms_safety.md` section 1.5. It was approved by the team
lead (safety-concept owner role) on 2026-11-06; the decision record is
`docs/safety/decisions.md`. The rule above about HARA, ASIL determination and
safety goals still holds: the values are team decisions, and the platform only
stores and traces them.

## Role of Automotive SPICE

The project uses selected Automotive SPICE 4.0 verification-process concepts as
an evidence structure:

- SWE.4: verification of individual protection software units
- SWE.5: verification of integrated protection components and their interfaces
- SWE.6: verification of the integrated software against software requirements
- SWE.1: requirement definition and analysis only to the extent needed to
  establish an independent test oracle
- SUP.8: version and configuration identification where feasible

The expected output is evidence that can support these activities, not an
Automotive SPICE capability-level rating. Organizational process capability
must be assessed from a much broader set of project and organizational evidence
by qualified assessors.

## Planned evidence chain

Each automated result should be traceable through the following chain:

```text
Requirement ID
  -> approved threshold, timing, recovery, and output criteria
  -> C function or integrated protection component under test
  -> generated or selected SIL scenario
  -> simulation and assertion result
  -> waveform, timing metrics, and coverage
  -> software/model/tool versions and reproducibility data
```

The standards-mapping view should report which evidence was generated, which
evidence is missing, and which item is not applicable. It must not convert this
mapping into a certification verdict or a misleading compliance score.

## Scope boundary

### Included in the initial project

- PC-host execution of Pure-C BMS protection logic
- a validated virtual battery model and closed-loop signal exchange
- deterministic requirement-based verdicts
- automated boundary, delay, recovery, and fault-injection scenarios
- test-result traceability and reproducible reports
- optional AI assistance for requirement structuring, adapter suggestions,
  scenario proposals, and failure explanation, subject to human approval

### Not claimed by the initial project

- automatic validation of arbitrary STM32 or AUTOSAR project folders
- verification of HAL, MCAL, BSW, AFE physical communication, or analog hardware
- target-processor timing, compiler, FPU, endian, or memory-behavior verification
- PIL, HIL, vehicle-level safety validation, or production release approval
- automatic HARA or ASIL determination
- complete ISO 26262 compliance or Automotive SPICE assessment

## Relationship between AI and the verification engine

AI may help translate natural-language requirements into a reviewable schema,
suggest signal mappings, propose missing tests, and explain deterministic logs.
AI must not invent safety thresholds or issue the final safety verdict.

Simulation, assertions, timing calculations, coverage, and PASS/FAIL decisions
must be performed by deterministic and reproducible verification logic using
human-approved requirements.

## Current implementation status (2026-11-12)

The flow of the definition of done (`docs/project_focus.md`, section 4) works
from the pack setup to the report. The details, with the run folders behind
every statement, are in the status table of `README.md` and in
`docs/capability_status.md`.

Implemented:

- DUT contract v2 (`dut/interface/bms_dut_v2.h`): one step function with a
  temperature input and six protection channels (COV, CUV, OCC, OCD, OT, UT);
  two example DUTs and one adapter example. Team firmware is attached as a
  folder or a zip and built with an interface check; a build or interface
  problem is INCONCLUSIVE, never PASS or FAIL.
- Independent requirement sets with a schema (`requirements/`):
  `REQSET-M50T-3S4P-V0`, derived from the LG M50T product specification (every
  value still `assumed`), and the illustrative set of the first proof of
  concept. The oracle reads no DUT configuration.
- Scenario generators (eight host families and the closed-loop scenarios),
  sensor-fault injection, and deterministic verdicts PASS / FAIL /
  INCONCLUSIVE with the requirement applicability check and the plant validity
  gate.
- Two ways to run: Tier A on the host (milliseconds per scenario) and Tier B
  in the closed loop with an Ns x Np Simscape pack. Its cell parameters were
  identified from public LG M50T measurements; the validated range is stated
  in `docs/plant_model_accuracy.md`. Since 2026-11-14 the host runner also
  makes long runs (`docs/long_run.md`): hours or days of simulated time with
  the firmware executed in every tick against a quasi-static pack, recorded
  with a sparse log and an event list, and not judged.
- Evidence: run and suite records with versions and hashes, traceability per
  requirement, a mutation kill matrix, structural coverage of the DUT source,
  a self-contained HTML report, and a web UI of seven pages.
- A team-authored DRAFT safety concept as traceability metadata (the amendment
  of 2026-11-06 above): the loader with hash-bound approvals, the static rules
  and the evidence roll-up (`docs/safety/README.md`). Its report, CLI and UI
  parts are not built, and the scope shown at the demo is on hold.
- The module architecture (`docs/architecture_modules.md`): written contracts
  (`contracts/`), the module map, and a separate pack repository for the
  teammate. Taking the pack code out of the harness (step S3) follows after
  the demo.

Not implemented:

- AI assistance of any kind (requirement structuring, adapter suggestions,
  scenario proposals, failure explanation).
- Adapter kits for vendor libraries, a charger model, and the verification of
  an RSOC algorithm (`docs/project_focus.md`, sections 3 and 5). For packs of
  the type gauge IC + host MCU two examples exist since 2026-11-13
  (`dut/examples/gauge_host`, and `dut/examples/gauge_host_smbus` with a
  simulated SMBus and host firmware that keeps internal state), and both tiers
  reset such firmware and log and plot the values it has. Since 2026-11-14 both
  tiers also give such firmware commands from outside the pack and record and
  plot them with the reports it sends; the answer to a command is not judged
  yet. A check of the state of charge is not implemented
  (`docs/project_focus.md`, section 8).
- A thermal model of the pack, and the comparison with a measured 1S4P module.
- A managed Simulink Test suite and automated fault search.

The first proof of concept (separate COV, CUV, OCC and OCD functions with
generic 1S4P Simscape demonstrations) is kept unchanged as the frozen legacy
loop (`legacy/`, `run_bms_scenario.m`).

