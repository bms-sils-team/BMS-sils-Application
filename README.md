# BMS SILS: requirement-based SIL verification of BMS protection software

Software-in-the-loop platform that verifies host-compiled Pure-C BMS protection
logic (COV/CUV/OCC/OCD, later OT/UT) against an **independent, human-approved
requirement set**, with a Simscape Battery plant identified from public LG
INR21700-M50T measurements. Verdicts are PASS / FAIL / INCONCLUSIVE and every run
leaves a reproducible evidence record (versions, hashes, signals, checks).

> Scope and principles: [`PROJECT_DIRECTION.md`](PROJECT_DIRECTION.md). This is a
> verification platform that applies selected ISO 26262 / Automotive SPICE
> verification principles. It issues no certification or capability-level claims.

## Status (2026-11-02)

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
| Tier B closed loop (`engine/+bms_engine`) | static Ns x Np Simscape harness (Detailed cells with one RC pair, `RCPairs = "rc1"`, library `bms_pack_4p_rc1`; per-cell deviation + SOC, sensor-fault injector, bidirectional FET with 1-tick actuator delay, v2 C Caller), `run_job` -> `signals.csv` / `plant.csv` / `result.json`; `python -m bms_core run-b` judges it (tick checks, reference trace, physical cutoff/resume, outcome bounds). The cell parameters come from the identified stage **S3** (`engine/plant/m50t_s3.json`: OCV + R0(SOC) + R1/tau1(SOC), 4.8600 Ah). Plant check `engine/tests/test_plant_rc_consistency.m` (3S4P, 660 s incl. 300 s WLTP): logged group voltage vs `ecm_simulate` max 0.0009 mV, RMSE 0.0003 mV (limit 3 mV) while the RC branch contributes up to 32.8 mV (`runs/plant_rc_consistency/consistency.json`, rerun 2026-11-02 on the current S3 file). R1/tau1 are equal in every cell (no per-cell RC deviation) and the RC voltage starts at 0 V |
| Closed-loop scenario generator (`bms_core/generator_b.py`, v0.2.0) | 10 scenarios per requirement set, designed on the plant stage (default S3, `--cell-stage`): COV charge / Ns x Np spread (25-cell spread from `engine/plant/m50t_spread.json`) / CUV discharge / OCC + OCD step cycles / OT + UT sensor ramps / plant-validity demo, plus two outcome scenarios (`SCN-CL-COV-SAFE-01`, `SCN-CL-CUV-SAFE-01`, `expect: bound_holds`). Initial SOCs are solved from the stage's OCV + R0 so the condition holds at t = 0; each scenario's notes predict its envelope status (`generate-b`, `suite-b`) |
| Plant validity gate (`bms_core/oracle/plant_validity.py`, `docs/architecture.md`) | the envelope gates **only plant-dependent checks**, i.e. the outcome bounds (`kind: outcome`, e.g. max group voltage <= 4.25 V on the plant log). Outside the envelope each CHK-OUTCOME-BOUND becomes INCONCLUSIVE (PLANT_OUT_OF_VALIDITY, measured value kept as evidence) and one CHK-PLANT-VALIDITY is INCONCLUSIVE; inside, CHK-PLANT-VALIDITY is PASS and the bound is judged. Trip / recovery timing, FET, fault mask, fail-safe, reference trace and physical cutoff/resume are judged on the logged DUT inputs and never gated. A run without outcome requirements gets no CHK-PLANT-VALIDITY; its envelope status is recorded as run information (`results.plant_envelope`, report column, limitations line) |
| Closed loop on S3 (rerun 2026-11-02, `runs/SUITE-B-20261102-062357`) | 13 scenarios (10 generated + examples 301/302/303), engine adapter: **9 PASS, 4 INCONCLUSIVE, 0 FAIL**. PASS: the 7 generated trip scenarios (COV charge, Ns x Np spread, CUV discharge, OCC and OCD steps, OT and UT ramps), `SCN-CL-COV-SAFE-01` (outcome bound judged: max group voltage 4.212 V <= 4.25 V at +0.30C, SOC 0.84..0.98) and `SCN-COV-CL-301` (COV trip on tick 49 and outcome bound judged: 4.2206 V at +0.41C, SOC 0.90..0.98). Both judged bounds are inside the S3 box only under the lenient union rule: the 0.3C charges H4 and H10 fail the top SOC region, and 301's +0.41C exceeds every sustained-charge hold-out (+0.31C); the box's +0.48C bound comes from WLTP regeneration peaks. INCONCLUSIVE: `SCN-CL-CUV-SAFE-01` (SOC 0.004..0.070 outside [0.1, 1]), `SCN-CL-OCC-VALIDITY-DEMO-01` (by design, +1.00C), `SCN-OCD-CL-302` (-1.54C; OCD trip and physical cutoff/resume checks PASS), `SCN-COV-CL-303` (+0.62C outside; in addition the real min group voltage reaches the frozen max-group value of 4.1948 V at 42.6 s, the DUT goes fail-safe on min > max and the no-trip claim becomes FAILSAFE_BEFORE_CONDITION: a scenario problem on S3, where the real top group already crosses 4.20 V at 7.85 s, so the example needs a shorter run). Coverage union of `bms_protection_v2.c` over the 13 runs: statement 81/89, decision 47/56, condition 66/98, MC/DC 10/43. Earlier S0 runs moved to `runs/_obsolete_S0_2026-11-02/` |
| Plant identification (`engine/+bms_engine/+ident`) | ECM simulate, OCV from C/10, R0 from GITT drops, RC from relaxation, validation on several hold-outs (RMSE / max / capacity), incremental study S0..S4 with stage table, per-hold-out table and overlays; self-validated on a synthetic cell (`engine/tests/test_ident_synthetic.m`) |
| Data loaders (`engine/+bms_engine/+data`) | Imperial M50T RPT records (Zenodo 7235858: `imperial_rpt`, GITT pulse segmentation, CC-CV charge segment, BoL cell list; Expt 4 of Zenodo 10637534: `imperial_rpt("expt4", ...)`, `imperial_expt4_drive` drive-cycle / charge segments from `.mpr` files converted by `tools/convert_mpr.py` (galvani 0.5.0)) with column mapping by header name, SHA-256 and citation in every record; cross-check loaders `chen2020` (LG M50, Maccor export) and `ctu2025` (LG M50LT); `tools/verify_data.py` checks the data folder against `docs/data_manifest.yaml` (all 23 entries present and hashed, exit 0, on 2026-11-02). Tests `engine/tests/test_data_imperial.m`, `test_data_expt4.m`, `test_data_crosscheck.m` |
| Identification on real data (`docs/identification_m50t.md`) | Imperial Expt 5 cell D, RPT0: C/10 capacity **4.8600 Ah**; R1 from the relaxation amplitude with the pulse-duration saturation correction, R1/tau1 placed at the relaxation SOC. **S3** (OCV + R0(SOC) + 1 RC pair) is the first stage passing the primary hold-out H1 (5-pulse GITT, core SOC 0.1..0.9: RMSE **16.17 mV**, max 32.64 mV); S3 at 50 % SOC: R0 26.30 mOhm, R1 16.43 mOhm, tau1 81.0 s. 12 hold-outs (Expt 5 RPTs and Expt 4 drive cycles / charges, Zenodo 10637534): S3 passes H1, H5 (0.3C CC charge, 7.72 mV), H6/H7 (WLTP cells D/E, 11.41 / 11.14 mV) and H9 (WLTP at 40 degC, not evidence for 40 degC); it fails H2 (0.5C discharge, RMSE 22.00 mV), H4 (charge from rest, 39.40 mV, hysteresis), H10 (full CC-CV charge, 49.57 mV), H11/H12 (WLTP to 2.5 V, max 95.92 / 96.07 mV at SOC 0.10), H3 (aged, 49.67 mV) and H8 (10 degC). **Validity envelope derived by code** (`derive_envelope`, union of passing hold-out x SOC-region pairs): S3 SOC 0.10..1.00, -1.319..+0.482 C per cell, 25 degC (was hand-typed SOC 0.05..1, -1..+0.3 C). The union rule is lenient: in the core region 4 of 9 counted hold-outs pass, the passing WLTP and charge pairs cover only SOC above about 0.77 (in the lower core only H1, the 0.5C GITT discharge, passes), and a strict rule would leave no validated region; the plant file's `basis` lists every failing pair. Outside the envelope R1 at SOC 0 is 191.7 mOhm (extrapolated from a truncated last GITT pulse), which near-empty CUV runs use. Outputs `runs/ident_m50t_cellD/`. Data: Kirkaldy et al., Zenodo 10.5281/zenodo.7235858 and 10.5281/zenodo.10637534 (CC BY 4.0), papers 10.1021/acsaem.2c02047 and 10.1016/j.jpowsour.2024.234185 (full citation in `docs/references.md`) |
| Cell-to-cell spread (`runs/ident_m50t_spread/`, `engine/plant/m50t_spread.json`) | 25 Imperial BoL cells (8 Expt 5 + 9 Expt 1 + 8 Expt 4): capacity 4.8588 Ah mean, std 0.39 %; R0 at 50 % SOC 26.27 mOhm, std 1.58 %; R1 16.08 mOhm (2.86 %), tau1 78.6 s (2.75 %). Capacity within 0.0005 % and R0 within 0.22 % of Imperial's extracted values on every cell; the closed-loop generator reads the spread file for the per-cell deviation inputs |
| MATLAB adapters (`bms_core/adapters`) | `batch` (matlab -batch, cancellable, process tree ended on timeout) and `engine` (MATLAB Engine for Python: shared session `BMS_SILS` or a private one; `run_job` is called with `nargout=0` and the result read from `result.json`, because the engine cannot return the struct array of the plant validity evidence); measured on the S3 rerun with a cached harness: first job 46.6 s, every further job 5.0..11.5 s, 13 scenarios in about 2.5 min incl. engine start and shutdown; `auto` picks the engine only when a shared session is running |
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
py -3.12 -m bms_core replay tests\fixtures\spike_s6\signals_COV.csv --reqset requirements\REQSET-POC-ILLUSTRATIVE.yaml --req REQ-COV-TRIP-01-ILL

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

# 9. Tier B closed loop on cell stage S3 (MATLAB R2026a via matlab -batch; first run builds the 4P RC library, measured 22.8 s, and the 3S4P harness, 55.0 s)
py -3.12 -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml
#    -> runs\RUN-<date>-<n>\{job.json, signals.csv, plant.csv, result.json, run_record.json, matlab_batch.log}
#    MATLAB-only smoke test: matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/smoke_tier_b.m')"
#    Demo speed-up: in MATLAB run  matlab.engine.shareEngine('BMS_SILS')  and keep it idle; run-b/UI then use it (--adapter auto)

# 9a. Generated closed-loop scenarios (10 per requirement set at 25 °C / 3S4P, designed on stage S3 by default; regenerate after
#     the plant files in engine\plant change, the snapshot test compares them) and the sequential Tier B suite with the three
#     examples (one private MATLAB engine; 13 scenarios took about 2.5 min with a cached harness on 2026-11-02)
py -3.12 -m bms_core generate-b --reqset requirements\REQSET-M50T-3S4P-V0.yaml
py -3.12 -m bms_core suite-b scenarios\generated_b\REQSET-M50T-3S4P-V0 scenarios\examples\SCN-COV-CL-301.yaml scenarios\examples\SCN-OCD-CL-302.yaml scenarios\examples\SCN-COV-CL-303.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --adapter engine
#    -> runs\SUITE-B-<stamp>\suite_result.json; each run_record.json carries results.plant_envelope (inside / outside, measured SOC / C-rate)
#    Plant check (identified RC cell vs ecm_simulate): matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_plant_rc_consistency.m')"
#    Identification pipeline self-test (synthetic cell): matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_synthetic.m')"

# 9a'. Public measurement data (outside the repo, see docs/data_sources.md): download into ..\data\<folder>\, then verify the copies
#      against docs/data_manifest.yaml (SHA-256; --update fills the manifest after a first verified download; --no-hash for a quick listing)
py -3.12 tools\verify_data.py
#      Real-data identification of the M50T on Imperial cell D (study, derived envelopes, plant files) and the 25-cell spread
#      (needs ..\data\zenodo_7235858 extracted and the Expt 4 members of ..\data\zenodo_10637534, see docs/data_sources.md):
#      matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); bms_engine.ident.run_m50t_study(); bms_engine.ident.run_m50t_spread()"
#      -> runs\ident_m50t_cellD\{study.json, study.csv, study_holdouts.csv, study_regions.csv, envelope_s3.json, envelope_s4.json, checks.json,
#         study_overlay*.png, provenance.json, README.md}, runs\ident_m50t_spread\, engine\plant\m50t_s3.json, m50t_s4.json, m50t_spread.json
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

## Working together (branches and pull requests)

The repository is private on a free GitHub account, and on that plan GitHub cannot
protect `main`. The team therefore keeps one rule by hand: **nobody pushes to `main`
directly. Every change reaches `main` through a pull request (PR) that another team
member has looked at.**

1. Start from the latest `main` and create a branch for one topic:
   ```powershell
   git switch main
   git pull
   git switch -c <your-name>/<topic>       # for example  seongbin/report-layout
   ```
2. Change, test, then commit only the files you meant to change (never `runs/`, `build/`,
   data or other ignored files):
   ```powershell
   py -3.12 -m pytest tests/python -q      # plus the MATLAB tests of the part you changed
   git status                              # shows what changed
   git add <file> <file>
   git commit -m "Short description of the change"
   ```
3. Push the branch:
   ```powershell
   git push -u origin <your-name>/<topic>
   ```
   GitHub then shows **Compare & pull request** on the repository page. Open the PR, write
   what you changed and how you tested it, and ask a teammate to review it.
4. After the review, merge on GitHub (**Merge pull request**) and delete the branch with the
   button on the PR page. Then update your own copy:
   ```powershell
   git switch main
   git pull
   git branch -d <your-name>/<topic>
   ```

- If `main` moved on while you worked, bring it into your branch before merging:
  `git switch main`, `git pull`, `git switch <your-name>/<topic>`, `git merge main`; fix
  any conflicts, test again and push.
- Never use `git push --force` on `main`, and never commit passwords or tokens.
- Prefer windows to commands? GitHub Desktop does the same steps (Current branch > New
  branch, Commit, Push origin, Create Pull Request).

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
                plant/ (m50t_s3.json, m50t_s4.json: identified cell parameter stages with derived validity envelope; m50t_spread.json: cell-to-cell spread),
                harness/ (generated .slx + lib/, git-ignored), tests/ (smoke_tier_b.m, test_data_*.m, test_ident_*.m, jobs/)
legacy/         previous per-function PoC code and builders (reference only)
references/     LG M50T product specification (PDF, Rev. 0), its extracted values (M50T_SPEC_REFERENCE.md),
                safety-standards tailoring notes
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
- **INCONCLUSIVE is a first-class result** (plant-dependent outcome bound outside the plant's validated range,
  requirement undefined, ambiguous onset, simulation error). It is never silently
  turned into PASS or FAIL. The one exception is explicit: a scenario generated as
  `no_trip` / `no_fail_safe` reports "condition never reached" as PASS with reason
  `NOT_REACHED_BY_DESIGN`, because not reaching the condition is its design.
- **Tier A drives the same entry point as Simulink** (`bms_protection_caller_step`).
  The mutation run showed that driving the struct API alone leaves the wrapper's
  slot mapping untested (`wrapper_cuv_index_swap` survived until the switch).
- Public datasets are CC BY 4.0: cite DOI + authors + paper (see `docs/data_sources.md`).

## Public measurement data (not in git)

**Running the app needs none of it.** The identified cell parameters are committed in
`engine/plant/`, so the closed loop, the scenario generators, Tier A, the report, the UI and
the Python tests run without the raw data (the few tests that read raw files skip
themselves when the files are missing). Download the data to look at the measurements or to
re-run the identification and its MATLAB tests.

Why the data is not in the repository:
- **Size.** The identification set is about 13 GB to download (the Expt 4 archive alone is
  11.4 GB) and about 19 GB on disk after extraction. GitHub refuses files over 100 MB and
  recommends keeping repositories small, and every clone would have to carry all of it.
- **The originals are archived already.** Every dataset is published under CC BY 4.0 with a
  DOI on Zenodo or Mendeley Data, which keep the files permanently. The repository records
  the name, size and SHA-256 of every file we use (`docs/data_manifest.yaml`), so any copy
  can be checked against exactly the files our results come from. CC BY 4.0 requires
  attribution: cite the datasets as listed in `docs/references.md`.

| folder (in the data root) | dataset | files | download | used for |
|---|---|---|---|---|
| `zenodo_7235858` | [Zenodo 7235858](https://zenodo.org/records/7235858): Imperial College London, LG M50T reference performance tests (Kirkaldy et al. 2022) | `Battery Degradation Data.zip` | 0.85 GB | identification (C/10, GITT, pulses), hold-outs H1-H4 |
| `zenodo_10637534` | [Zenodo 10637534](https://zenodo.org/records/10637534): Imperial College London, LG M50T cycle ageing, Expt 4 drive cycles (Kirkaldy et al. 2024) | `Expt 4 - Drive Cycle Aging (Control).zip`, `experiment_metadata.xlsx`, example notebook | 11.4 GB | drive-cycle and charge hold-outs H5-H12, 25-cell spread |
| `zenodo_23627601` | [Zenodo 23627601](https://zenodo.org/records/23627601): Oxford Brookes University, motorsport battery digital twin with LG M50 laboratory profiles (Mori et al. 2026) | `Battery_Digital_Twin.zip`, `README.md`, `LICENSE.txt` | 0.92 GB | hold-outs H13-H27 |
| `zenodo_4032561` | [Zenodo 4032561](https://zenodo.org/records/4032561): LG M50 parameterisation data (Chen et al. 2020) | 3 CSV | 1.8 MB | cross-check; LG M50 reference of the Oxford cell-type decision |
| `zenodo_17348838` | [Zenodo 17348838](https://zenodo.org/records/17348838): Czech Technical University in Prague, LG M50LT WLTC data (Klusoňová et al. 2025) | 9 CSV, readme | 3.7 MB | cross-check |
| `zenodo_6421061` (optional) | [Zenodo 6421061](https://zenodo.org/records/6421061): cell cooling coefficient data of base-cooled LG M50T and Samsung 30Q cells (Marzook et al. 2022) | `M50.zip`, `ReadMe.txt` | 0.09 GB | a later thermal model |
| `mendeley_zh58byr53c` (optional) | [Mendeley Data zh58byr53c v2](https://data.mendeley.com/datasets/zh58byr53c/2): parallel-connected cells, 1S4P modules of LG M50T and other cells (Piombo et al. 2024) | one "Download All" zip | 0.76 GB | the planned 1S4P module check |

Get it with one command, from the repository root:

```powershell
py -3.12 tools\get_data.py --dry-run        # what would be downloaded and the disk space needed; changes nothing
py -3.12 tools\get_data.py                  # the identification set: download, check, extract, convert
py -3.12 tools\get_data.py --set small      # only the two small cross-check sets (5.5 MB): a quick test
py -3.12 tools\get_data.py --set all        # also the optional thermal and Mendeley module data
py -3.12 tools\get_data.py --source E:\BMS_SILS\data   # copy from a teammate's copy instead of downloading
```

- **Where it goes.** The data root is the folder `data` next to the repository folder: for a
  clone in `C:\Work\BMS_SILS\bms_sils` it is `C:\Work\BMS_SILS\data`. To use another folder,
  set the environment variable `BMS_SILS_DATA` once, for example
  `setx BMS_SILS_DATA "D:\BMS_SILS_data"`, then open a new terminal and restart MATLAB
  (MATLAB and the tools all read it; `--data-root` alone affects only that one run).
- **It is slow, and it resumes.** Zenodo often serves well under 1 MB/s per connection, so the
  11.4 GB archive can take hours. After a network drop or a shutdown, run the same command
  again: it continues where it stopped. Copying from a teammate's disk with `--source` is much
  faster; every copied file is checked against the manifest.
- **Everything is checked.** Downloads are checked against the MD5 published by Zenodo and
  every file against the SHA-256 in `docs/data_manifest.yaml`; a second run does nothing.
  `py -3.12 tools\verify_data.py` checks the whole folder at any time.
- Converting the Expt 4 `.mpr` files needs `galvani`: `py -3.12 -m pip install --user galvani`.
- Prefer a browser? The record pages above have a download button per file. Put each file
  into its folder and run `py -3.12 tools\get_data.py`: it checks, extracts and converts what
  is there and downloads only what is missing.

What is in every file, what is extracted and why: `docs/data_sources.md`.
