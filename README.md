# BMS SILS: requirement-based SIL verification of BMS protection software

Software-in-the-loop platform that verifies host-compiled Pure-C BMS protection
logic (COV/CUV/OCC/OCD, later OT/UT) against an **independent, human-approved
requirement set**, with a Simscape Battery plant identified from public LG
INR21700-M50T measurements. Verdicts are PASS / FAIL / INCONCLUSIVE and every run
leaves a reproducible evidence record (versions, hashes, signals, checks).

> Scope and principles: [`PROJECT_DIRECTION.md`](PROJECT_DIRECTION.md). This is a
> verification platform that applies selected ISO 26262 / Automotive SPICE
> verification principles. It issues no certification or capability-level claims.

## Status (2026-11-01)

| part | state |
|---|---|
| DUT interface v2 (`dut/interface/bms_dut_v2.h`, `docs/dut_interface.md`) | temperature input, 6 channels (COV CUV OCC OCD OT UT), flat arrays; the platform contract |
| DUT examples (`dut/`) | `Core` = unchanged PoC (v1); `examples/protection_v2` = native v2; `adapters/v1_to_v2.c` presents v1 as v2. All three built to DLLs by `tools/build_dut_dll.ps1` |
| M50T conformance | `REQSET-M50T-3S4P-V0` at 25 °C / Np=4: 174 generated scenarios, native v2 DUT **0 FAIL** (7 designed INCONCLUSIVE); v1 DUT behind the adapter fails exactly the OT/UT requirements (38) |
| Requirement sets (`requirements/`) | `REQSET-M50T-3S4P-V0` (M50T datasheet-derived incl. OT/UT, all `assumed`) and `REQSET-POC-ILLUSTRATIVE` (PoC regression values) |
| Oracle (`bms_core/oracle`) | event checks + requirement-derived reference-model trace; reads **no** DUT configuration |
| Tier A harness (`bms_core/harness_a`) | ctypes driver for the DUT DLL through `bms_protection_caller_step` (the Simulink C Caller entry; struct entry selectable), ~2 ms per 100-tick scenario |
| Scenario generator (`bms_core/generator.py`) | THR / TIM / REC / CYCLE / INT / SENS / COMB / FS families; snapshots per requirement set in `scenarios/generated/<reqset id>/` (118 illustrative, 174 M50T) |
| Suite + evidence (`bms_core/evidence`) | `suite_result.json` + `.jsonl` per run, traceability REQ x SCN, mutation kill matrix |
| Mutation testing (`tools/mutants`) | 14 seeded defects, **14/14 killed** by the generated suite (`reports/kill_matrix.md`) |
| CLI (`python -m bms_core`) | `dut-config` (requirement set -> DUT config), `generate`, `run` (one scenario -> run record), `suite` (folder -> verdict JSONL), `mutants` (kill matrix), `replay` (existing log -> verdict) |
| Tier B closed loop (`engine/+bms_engine`) | static Ns x Np Simscape harness (Detailed cells, per-cell deviation + SOC, sensor-fault injector, bidirectional FET with 1-tick actuator delay, v2 C Caller), `run_job` -> `signals.csv` / `plant.csv` / `result.json`; `python -m bms_core run-b` judges it (tick checks, reference trace, physical cutoff/resume, outcome bounds). `SCN-COV-CL-301` PASS end to end |
| Closed-loop scenario generator (`bms_core/generator_b.py`) | COV charge / Ns x Np spread / CUV discharge / OCC + OCD step cycles / OT + UT sensor ramps / plant-validity demo, derived from the applicable requirements (`generate-b`, `suite-b`) |
| Plant validity gate (`bms_core/oracle/plant_validity.py`) | every cell parameter stage declares its SOC / C-rate / temperature validity envelope; a closed-loop run outside it is INCONCLUSIVE (PLANT_OUT_OF_VALIDITY), never PASS or FAIL |
| Plant identification (`engine/+bms_engine/+ident`) | ECM simulate, OCV from C/10, R0 from GITT drops, RC from relaxation, validation on several hold-outs (RMSE / max / capacity), incremental study S0..S4 with stage table, per-hold-out table and overlays; self-validated on a synthetic cell (`engine/tests/test_ident_synthetic.m`) |
| Data loaders (`engine/+bms_engine/+data`) | Imperial M50T RPT records (Zenodo 7235858: `imperial_rpt`, GITT pulse segmentation, CC-CV charge segment, BoL cell list) with column mapping by header name, SHA-256 and citation in every record; cross-check loaders `chen2020` (LG M50, Maccor export) and `ctu2025` (LG M50LT); `tools/verify_data.py` checks the data folder against `docs/data_manifest.yaml` (17 of 22 entries hashed on 2026-11-01). Tests `engine/tests/test_data_imperial.m`, `test_data_crosscheck.m` |
| Identification on real data (`docs/identification_m50t.md`) | Imperial Expt 5 cell D, RPT0: C/10 capacity **4.8600 Ah**; **S3** (OCV + R0(SOC) + 1 RC pair) is the first stage passing the primary hold-out (5-pulse GITT: RMSE **17.87 mV**, max 31.77 mV, capacity error 0.00 %); S3 at 50 % SOC: R0 26.30 mOhm, R1 18.02 mOhm, tau1 100.8 s. S3 misses the 0.5C hold-out by RMSE only (22.64 mV), the aged RPT1 hold-out fails (RMSE 47.05 mV, +4.38 % capacity error from ageing; BoL parameters, no ageing model), S4 (charge-averaged OCV) is worse than S3 on the discharge hold-outs. Leakage guard in `provenance.json`; `engine/plant/m50t_s3.json` / `m50t_s4.json` shipped with a declared validity of SOC 0.05..1, 25 degC, -1C..+0.3C (wider than the hold-outs, which are all discharges at 0.5C or less). The closed-loop runs on disk still use stage S0. Outputs `runs/ident_m50t_cellD/`. Data: Kirkaldy et al., Zenodo 10.5281/zenodo.7235858 (CC BY 4.0), paper 10.1021/acsaem.2c02047 (full citation in `docs/references.md`) |
| Cell-to-cell spread (`runs/ident_m50t_spread/`) | 17 Imperial BoL cells (8 Expt 5 + 9 Expt 1): capacity 4.8576 Ah mean, std 0.37 %; R0 at 50 % SOC 26.17 mOhm, std 1.03 %; R1 17.75 mOhm (2.3 %), tau1 98.5 s (2.5 %). Capacity within 0.0005 % and R0 within 0.2 % of Imperial's extracted values on every cell; basis for the pack's per-cell deviation inputs |
| MATLAB adapters (`bms_core/adapters`) | `batch` (matlab -batch, cancellable, process tree ended on timeout) and `engine` (MATLAB Engine for Python: shared session `BMS_SILS` or a private one); measured: first job in a session ~3 min (custom-code compile + coverage instrumentation), every further job ~13 s versus ~50 s per batch job; `auto` picks the engine only when a shared session is running |
| Structural coverage | Simulink Coverage of the DUT source in every closed-loop run (statement / decision / condition / MC/DC, cvhtml next to the run); `python -m bms_core coverage` merges the union over runs into `reports/coverage/` and the report shows it |
| Report (`bms_core/report`) | self-contained HTML: requirement table with status badges, traceability REQ x SCN, suite tables, run plots + check tables, kill matrix, auto-filled limitations, standards evidence map with disclaimer (`python -m bms_core report`) |
| UI (`app/streamlit_app.py`) | 7 pages: pack & cell, firmware (DUT), requirements & DUT thresholds (recommended values, editable), scenarios (examples, generated families, fault injection), run (Tier A in-process, closed loop via a background MATLAB worker with cancel), results (plots + checks + provenance), report. `.\app\run_app.ps1` |

## Quick start (Windows, team laptop)

Team repository: `https://github.com/hyunsue010381-rgb/BMS-sils-Application` (private; ask the owner for access).

```powershell
git clone https://github.com/hyunsue010381-rgb/BMS-sils-Application.git
cd BMS-sils-Application
```

Prerequisites: MATLAB R2026a (+ Simulink, Simscape Battery, Simulink Coverage),
Visual Studio 2022 Build Tools (MSVC x64), **python.org Python 3.12** (the Microsoft
Store build is not supported by the MATLAB engine).

```powershell
# 1. Python deps (user site; no venv needed)
py -3.12 -m pip install --user numpy scipy pandas matplotlib pydantic jinja2 pyyaml jsonschema pytest streamlit galvani

# 2. Build the DUT DLLs (v1 example + unit test, native v2 example, v1 behind the v2 adapter); each target writes a build_record.json
.\tools\build_dut_dll.ps1

# 3. Run the test suite (oracle, loader, Tier A regression anchors, back-to-back model vs DUT)
$env:PYTHONPATH = (Get-Location).Path
py -3.12 -m pytest tests/python -q

# 4. Run one Tier A scenario and read its run record
py -3.12 -m bms_core run scenarios\examples\SCN-COV-TIM-INTERRUPT-01.yaml --reqset requirements\REQSET-POC-ILLUSTRATIVE.yaml
#    -> runs\RUN-<date>-<n>\run_record.json, signals.csv

# 5. Evaluate an existing tick log (e.g. exported by MATLAB) against one requirement
py -3.12 -m bms_core replay testsixtures\spike_s6\signals_COV.csv --reqset requirements\REQSET-POC-ILLUSTRATIVE.yaml --req REQ-COV-TRIP-01-ILL

# 6. Regenerate the scenario snapshot and run the whole generated suite (one verdict per line in the .jsonl)
py -3.12 -m bms_core generate --reqset requirements\REQSET-POC-ILLUSTRATIVE.yaml --req REQ-COV-TRIP-01-ILL REQ-CUV-TRIP-02-ILL REQ-OCC-TRIP-01-ILL REQ-OCD-TRIP-01-ILL REQ-FS-INPUT-01
py -3.12 -m bms_core suite scenarios\generated\REQSET-POC-ILLUSTRATIVE --reqset requirements\REQSET-POC-ILLUSTRATIVE.yaml
#    -> runs\SUITE-<stamp>\suite_result.json, suite_result.jsonl

# 7. M50T conformance of the v2 example DUT: derive the DUT config from the requirement set, generate, run
py -3.12 -m bms_core dut-config --reqset requirements\REQSET-M50T-3S4P-V0.yaml --temperature 25 --np 4 --out dut\dut_params_v2.json
py -3.12 -m bms_core generate --reqset requirements\REQSET-M50T-3S4P-V0.yaml
py -3.12 -m bms_core suite scenarios\generated\REQSET-M50T-3S4P-V0 --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-params dut\dut_params_v2.json
#    add --dll build\dut_v1_as_v2\bms_dut_v2.dll to see the v1 DUT fail the OT/UT requirements

# 8. Mutation testing: build 14 seeded-defect DUTs, then the kill matrix (reports\kill_matrix.md)
py -3.12 tools\mutants\make_mutants.py
py -3.12 -m bms_core mutants --reqset requirements\REQSET-POC-ILLUSTRATIVE.yaml

# 9. Tier B closed loop (MATLAB R2026a via matlab -batch; first run builds the 4P library ~50 s and the 3S4P harness ~45 s)
py -3.12 -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml
#    -> runs\RUN-<date>-<n>\{job.json, signals.csv, plant.csv, result.json, run_record.json, matlab_batch.log}
#    MATLAB-only smoke test: matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/smoke_tier_b.m')"
#    Demo speed-up: in MATLAB run  matlab.engine.shareEngine('BMS_SILS')  and keep it idle; run-b/UI then use it (--adapter auto)

# 9a. Generated closed-loop scenarios (8 per requirement set at 25 °C / 3S4P) and the sequential Tier B suite (~10 min)
py -3.12 -m bms_core generate-b --reqset requirements\REQSET-M50T-3S4P-V0.yaml
py -3.12 -m bms_core suite-b scenarios\generated_b\REQSET-M50T-3S4P-V0 --reqset requirements\REQSET-M50T-3S4P-V0.yaml
#    Identification pipeline self-test (synthetic cell): matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_synthetic.m')"

# 9a'. Public measurement data (outside the repo, see docs/data_sources.md): download into ..\data\<folder>\, then verify the copies
#      against docs/data_manifest.yaml (SHA-256; --update fills the manifest after a first verified download; --no-hash for a quick listing)
py -3.12 tools\verify_data.py
#      Real-data identification of the M50T on Imperial cell D (study + plant files) and the 17-cell spread (needs ..\data\zenodo_7235858 extracted):
#      matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); bms_engine.ident.run_m50t_study(); bms_engine.ident.run_m50t_spread()"
#      -> runs\ident_m50t_cellD\{study.json, study.csv, study_holdouts.csv, study_overlay*.png, provenance.json, README.md}, runs\ident_m50t_spread\
#      Full check with the plan's assertions: run('engine/tests/test_ident_m50t_real.m'); details and numbers: docs/identification_m50t.md

# 9b. Union of the DUT source coverage over the closed-loop runs (needs MATLAB, ~30 s)
py -3.12 -m bms_core coverage

# 10. HTML report from the evidence on disk (latest suite + every RUN-* folder + kill matrix), or pick files with --suite/--run/--kill;
#     --identification adds the stage table, per-hold-out table and overlays of the real-data identification
py -3.12 -m bms_core report --reqset requirements\REQSET-M50T-3S4P-V0.yaml --latest --identification runs\ident_m50t_cellD\study.json --out reports\report.html

# 11. Web UI (http://localhost:8501); the UI calls the same bms_core functions as the CLI
.\app\run_app.ps1

# 12. Demo pre-flight (DLLs, requirement sets, MATLAB, shared session, harness cache, evidence)
py -3.12 -m bms_core healthcheck
```

MATLAB engine from Python needs no installation: set
`PYTHONPATH=C:\Program Files\MATLAB\R2026a\extern\engines\python\dist` (the
engine ships with R2026a). For the demo, start MATLAB first and run
`matlab.engine.shareEngine('BMS_SILS')`; the app connects to that idle session.

Closed-loop PoC examples (MATLAB R2026a, from this folder):

```matlab
results = run_bms_scenario("ALL");   % COV, CUV, OCC, OCD -> Output/<SCENARIO>/
```

## Layout

```
dut/            interface/ (v2 contract header), Core/ (v1 example, unchanged), examples/protection_v2/ (native v2),
                adapters/v1_to_v2.c, dut_params.json / dut_params_v2.json (DUT config; the oracle never reads it)
requirements/   REQSET-*.yaml, schema/requirement_set.schema.json
bms_core/       requirements.py (loader/validator), recommend.py (M50T datasheet-derived defaults),
                oracle/ (checks.py, reference_model.py), harness_a/ (DLL runner),
                scenarios.py, generator.py, dut_config.py, evidence/ (suite.py, kill_matrix.py),
                tier_b.py + adapters/batch.py (MATLAB job runner), oracle/physical.py, report/ (render.py, templates/), cli.py
scenarios/      examples/ (hand-written), generated/<reqset id>/ (Tier A snapshots), generated_b/<reqset id>/ (closed-loop snapshots)
tests/          python/ (pytest), unit/ (C unit test)
tools/          build_dut_dll.ps1, bms_protection.def, mutants/
engine/         +bms_engine (build_pack_library, build_harness, run_job, m50t_cell_params, env_info),
                +bms_engine/+data (Imperial M50T, Chen 2020, CTU 2025 loaders), +bms_engine/+ident (fits, study, run_m50t_study, run_m50t_spread),
                plant/ (m50t_s3.json, m50t_s4.json: identified cell parameter stages with validity),
                harness/ (generated .slx + lib/, git-ignored), tests/ (smoke_tier_b.m, test_data_*.m, test_ident_*.m, jobs/)
legacy/         previous per-function PoC code and builders (reference only)
references/     M50T spec notes, safety-standards tailoring notes (PDF is git-ignored: confidential)
docs/           dut_interface.md, architecture.md, demo_script.md, standards_evidence_map.yaml (rendered into every report),
                data_sources.md + data_manifest.yaml (public datasets, kept outside the repo in ../data),
                identification_m50t.md (real-data identification: data per stage, hold-outs, results, limitations, re-run)
runs/, build/, Output/, slcov_output/   generated, git-ignored
```

## Key rules

- **The oracle never reads DUT configuration.** Expected values come from the
  requirement set; `tests/python/test_oracle_poc_replay.py::test_oracle_package_never_imports_dut`
  and the mismatch tests enforce it.
- **Every requirement carries `status`** (`assumed` until a dated `approvals` entry
  covers it). Reports show the basis next to every verdict.
- **INCONCLUSIVE is a first-class result** (plant outside its validated range,
  requirement undefined, ambiguous onset, simulation error). It is never silently
  turned into PASS or FAIL. The one exception is explicit: a scenario generated as
  `no_trip` / `no_fail_safe` reports "condition never reached" as PASS with reason
  `NOT_REACHED_BY_DESIGN`, because not reaching the condition is its design.
- **Tier A drives the same entry point as Simulink** (`bms_protection_caller_step`).
  The mutation run showed that driving the struct API alone leaves the wrapper's
  slot mapping untested (`wrapper_cuv_index_swap` survived until the switch).
- Public datasets are CC BY 4.0: cite DOI + authors + paper (see `docs/data_sources.md`).

## Data (not in git)

See `docs/data_sources.md` and `docs/data_manifest.yaml`. Download into
`..\data\<record_id>\` (about 12.3 GB for the recommended set) and check the copies with
`py -3.12 tools\verify_data.py`. On 2026-11-01 the identification set (Zenodo 7235858, 0.85 GB,
extracted) and the cross-check CSVs are present and hashed; the Expt 4 drive-cycle archive (11.38 GB) is a
browser download in progress and the Mendeley module data are still pending.
