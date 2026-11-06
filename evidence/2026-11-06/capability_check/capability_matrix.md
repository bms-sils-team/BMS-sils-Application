# Capability check (2026-11-03): matrix, gaps to build, runs

This is a Markdown rendering, made on 2026-11-06 by the evidence curator, of the key `summary` of
`capcheck_result.json` in this folder (the merged result of the two capability checks K1 and K2,
checked against the run records on 2026-11-03). The text of every field is copied without change;
only headings, numbering and labels are added. So that Markdown viewers show the text unchanged,
three characters are escaped in the raw file: a `<` that would open an HTML tag (as in `<k1>`) is
written `&lt;`, every `*` is written `\*`, and a `_` at the start or end of a word is written `\_`.
Commands are shown as code without any escape. The keys `k1` and `k2` of the same JSON file hold
the two separate results before the merge.

`capcheck_summary.txt` (also in this folder, unchanged) is the earlier plain-text rendering of the
same key. It cuts the summary after 4000 characters and 5 evidence fields and 1 gaps field after
600 characters, and it has no run list; this file has the complete texts.

Paths in the texts: `<k1>` and `<k2>` are the work folders of the two checks in a temporary
scratch folder of the session (named in the summary below); the files the matrix cites from them
are copied to `work_files/k1/` and `work_files/k2/`. `runs/_capcheck_k1` and `runs/_capcheck_k2`
are copied to `_capcheck_k1/` and `_capcheck_k2/` (see `../README.md` for what was left out).

## Summary

Merged capability matrix from K1 (pack topology and fault injection) and K2 (team firmware path), checked against the run records on 2026-11-03.

Where things are:
- Run folders: C:/Work/BMS_SILS/bms_sils/runs/\_capcheck_k1 (23 runs) and C:/Work/BMS_SILS/bms_sils/runs/\_capcheck_k2 (19 runs).
- K1 and K2 work files: &lt;k1> = C:/Users/hyuns/AppData/Local/Temp/claude/C--Users-hyuns/cc986323-c597-4128-989b-39f3f76d5ebc/scratchpad/capcheck/k1, and &lt;k2> is the same path ending in /k2.
- My read-only scripts: C:/Users/hyuns/AppData/Local/Temp/claude/dc338a5a1d306070/cc986323-c597-4128-989b-39f3f76d5ebc/scratchpad/merge_check. I edited no repository file.

What I re-checked in this merge:
- Re-read all 42 run records.
- Compared the Tier A suites scenario by scenario.
- Recomputed the fault windows and how long the real hazard lasted, from signals.csv (what the DUT saw) against plant.csv (the real values).
- Re-hashed the CSV files said to be identical.
- Re-read the current code. Other workflows edited app/streamlit_app.py, bms_core/tier_b.py and bms_core/cli.py at 13:26-13:38 today, and the K1/K2 findings still hold. Line numbers below are from that state.

Everything matched, with two corrections:
- The defective team copy's 23 FAILs are 20 COV scenarios plus 3 combined (COMB) scenarios. K2's text said 22 COV.
- K1 says a sensor fault can hide a hazard for up to 10.9 s. That figure includes the 4.9 s the requirement already allows before a trip. The extra exposure caused by the fault is 4-6 s.

(1) Can the M50T pack be built with the Ns x Np the user sets? Works, with limits.
- The UI accepts Ns 1-16 and Np 1-8. The engine builds one M50T parallel-cell library per Np and one test harness per Ns x Np.
- In this check, 1S1P, 2S3P, 2S4P, 4S2P, 4S4P and 16S8P were built and run in closed loop. These runs used the Python API and run-b, not the UI.
- plant.csv has one voltage column per series group. Groups with different SOC or cell deviations show different voltages. The trip, FET, cutoff and resume checks pass on every topology.
- Limits:
  - The oracle ignores the Np a requirement applies to. So the OCD requirement written for 4 cells in parallel (4P) is reported PASS on 1P, 2P, 3P and 8P packs.
  - Over-current requirements (OCC/OCD), dut-config and the UI thresholds exist only for Np = 4. After Np changes, the UI silently keeps the Np = 4 thresholds.
  - The cell model is 25 °C only. It is validated in one SOC bin (cell stage S5) or none (stage S3), so checks that depend on the cell model are INCONCLUSIVE almost everywhere.
  - No SOC or per-cell current is logged, so the promised V/I/SOC graph has no SOC.
  - 16S8P works, but 4 s of simulation takes 395 s and 4.5 GB.

(2) Can a team attach its host-BMS C sources and headers, and are they run and judged? Possible via CLI/files only.
- Built by hand with the platform's flags, a renamed correct team copy gives a byte-identical DLL. It gets the same verdicts on all 174 Tier A scenarios.
- A copy that trips COV one tick early FAILs exactly the 23 scenarios an independent model predicted.
- In Tier B, run-b --dut-desc runs sources from outside the repo. The correct copy logs byte-identical CSVs and gets coverage per team file; the defective copy FAILs.
- Missing or wrong today:
  - The UI offers only the two built-in DUTs, and its 'entry found' check is a text search.
  - The build script has three fixed targets.
  - In Tier A, a build or interface failure is not reported as INCONCLUSIVE. It ends in a traceback or 'DLL not found', with exit 1, the same code as a FAIL.
  - A wrong entry signature shows up as 170 logic FAILs.
  - A failed rebuild leaves the old DLL in place, so code that does not compile gets 167 PASS.
  - In Tier B, a failed team build leaves an empty cached harness that breaks later runs.
  - Header changes are not in the recorded hash.
- What real host code needs:
  - a thin v2 adapter and HAL stubs;
  - all state in the caller's count/tripped arrays (hidden static state gave 3 FAILs that depend on run order);
  - float32-exact comparisons, unless the team agrees a tolerance (integer-mV code gave 10 FAILs).
- The v2 interface cannot carry per-group voltages, several temperatures or FET feedback.

(3) Can faults be injected? Works, with limits.
- In closed loop, five sensor faults work on the max-group-voltage and current inputs: offset, frozen, NaN dropout, quantize and noise. Offset also works on the temperature input. Each changes the DUT input only inside the requested window, and exactly as specified.
- Tier A generates 48 sensor-fault and fail-safe (SENS + FS) scenarios: 41 PASS, 0 FAIL, 7 INCONCLUSIVE. The 7 are INCONCLUSIVE because the behaviour after a fail-safe (REQ-FS-AFTER-01) is not defined.
- Limits:
  - By design, the trip checks judge what the DUT saw, and nothing checks the real plant. So a fault that hides a real hazard still gets PASS. With the max-voltage sensor frozen, the real voltage stayed at or above 4.20 V for 10.9 s before the trip, against 4.9 s without the fault.
  - The UI fault tab truncates seconds to ticks, drops applied faults when the page reruns, and accepts a quantize step of 0, which becomes NaN.
  - Intermittent faults are rejected in closed loop.
  - Faults on the min-group-voltage input were not tried in closed loop here.
  - Actuator (stuck FET), in-run plant (short circuit, resistance rise), communication and per-group sensor faults cannot be injected with v2 and the current harness.

Before the demo on 11/25:
- Efforts are developer-days for one developer working with the assistant, including tests and one re-run. Team decisions are not counted.
- The P0 items in gaps_to_build add up to about 7-10 days:
  - firmware attach in the UI, with a generic build, an interface check at build time, INCONCLUSIVE on build or interface failure, and protection of the harness cache (G1-G6, about 5-7 days);
  - an applicability check in the oracle, DUT settings that follow Np, and a derived SOC panel (G7-G9, 1.5 days);
  - fault-tab fixes (G10, 0.5-1 day);
  - one team decision on the Tier A tolerance for integer firmware (G11).
- The plan freezes features on 11/14, which is 8 working days from 11/04, so this is tight.
- If it does not fit, the minimum honest set takes about 2 days:
  - correct the UI and document claims, and show team firmware through the CLI (G6);
  - add the applicability check and the DUT-settings reset (G7, G8);
  - fix the fault tab (G10);
  - keep team builds away from the 3S4P demo harness.
- After the demo (P2): the v3 interface, actuator, plant and communication faults, a thermal model, and faster large packs.

## Capability matrix (33 rows)

### 1. Q1 overall: LG M50T pack built with the series/parallel structure the user sets (Ns x Np)

- Status: **works with limits**
- Evidence: In this check six topologies other than the 3S4P default were built and run in closed loop: 1S1P, 2S3P, 2S4P, 4S2P, 16S8P (K1: runs/\_capcheck_k1/K1-T-\*, K1-F-\*) and 4S4P (K2: runs/\_capcheck_k2/B\_\*). Each run used its own harness bms_harness\_&lt;Ns>s&lt;Np>p on a per-Np M50T library bms_pack\_&lt;Np>p_rc2h (read back from result.json in this merge), plant.csv has exactly Ns group-voltage columns, and the DUT-behaviour checks (trip latency, FET, fault mask, recovery, physical cutoff/resume, reference trace) pass on every topology. Runs went through bms_core.tier_b.run_tier_b / run-b, not through the UI. The 3S4P default was not re-run here (its last closed-loop suite is runs/SUITE-B-20261102-182412 per docs/demo_script.md).
- Limits or gaps: The structure itself is built correctly; judgement and visibility around it are limited: no applicability check in the oracle, OCC/OCD requirements and DUT thresholds only for Np = 4, 25 °C-only cell physics with a narrow validated region, no SOC or per-cell logging, 16S8P too slow for suites. Gaps: G7, G8, G9, G13, G14, G15, G16, G25.

### 2. Q1 UI page 1 (Pack & cell) inputs reach the engine

- Status: **works with limits**
- Evidence: K1 AppTest (&lt;k1>/ui_check.json): Ns 1-16, Np 1-8, temperature -40..80 °C, deviation seed 0-10000, capacity spread 0-10 %, R0/RC/tau spread 0-20 % (defaults from engine/plant/m50t_spread.json); 16S8P shows a 16 x 8 deviation table; Ns 17 is clamped to 16. The UI's \_pack_section output for seed 1 equals the deviation and initial_soc matrices of K1's scenario copies, which reach job.json (e.g. runs/\_capcheck_k1/K1-T-2S3P/job.json: ns 2, np 3, initial_soc 2 x 3).
- Limits or gaps: Initial SOC only per group (a comma list cycled over Ns); no per-cell SOC, ocv_pct (fixed 0) or initial hysteresis input. Queueing replaces the scenario's whole pack block, including a stage the example pins (S3) and its own r0 matrix. Only scenarios/examples are offered for closed loop (no scenarios/generated_b). The sidebar shows the previous topology until the next rerun. Gaps: G8, G16.

### 3. Q1 Build and closed-loop run on non-default topologies; group SOC and cell deviations show in the group voltages

- Status: **works (verified now)**
- Evidence: Fresh builds (library + harness; run_job wall time; simulation time): 2S3P 67.5 + 65.4 s, 156.0 s, 16.6 s; 4S2P 22.8 + 19.3 s, 53.5 s, 10.8 s; 1S1P 13.6 + 10.9 s, 28.6 s, 3.8 s; 2S4P harness 44.3 s (4p library cached), 61.2 s (K1-F-V-BASE); 4S4P harness 96.4 s, 153.9 s (K2 B_example). Cached harness: 4.9-12.5 s per run; first simulation in a fresh engine session 37-55 s. Group SOC 0.60/0.50 on 2S3P gives 3.5425/3.4424 V at t = 0 under -30 A; 4S2P SOC 0.65/0.60/0.55/0.50 gives 3.4622/3.4113/3.3610/3.3109 V; 1S1P 3.0177 V at 6.2C. Cell deviations from UI seed 1 shift the 2S3P group voltages under -30 A by -0.55/-1.20 mV (measured spread) and -4.6/-14.8 mV (UI maximum spread) (K1-T-2S3P-SPREAD-MEAS / -MAX). Every topology: OCD trip tick 19, recovery tick 29, CHK-PHYS-CUTOFF and CHK-PHYS-RESUME PASS; the overall verdict is INCONCLUSIVE only because the REQ-CUV-SAFE-01 outcome bound is PLANT_UNVALIDATED (S3 map empty).
- Limits or gaps: Run with coverage off and the Np = 4 DUT parameters (dut/dut_params_v2.json) on every Np, because no DUT config can be derived for other Np. Build times were measured while another workflow's MATLAB was running. Cells inside a group are not individually visible (no per-cell log). Gaps: G13, G14.

### 4. Q1 UI maximum 16S8P (128 cells)

- Status: **works with limits**
- Evidence: runs/\_capcheck_k1/K1-T-16S8P (4 s simulated, 41 ticks): bms_pack_8p_rc2h 47.8 s, bms_harness_16s8p 212.1 s, simulation 134.0 s, run_job 395.0 s; MATLAB peak RSS 4525 MB, lowest system commit headroom 303 MB; 16 group-voltage columns; OCD trip 19, recovery 29, cutoff/resume PASS. Cached rerun runs/\_capcheck_k1/K1-T-16S8P-CACHED: 170.4 s, peak RSS 3.3 GB; signals.csv and plant.csv byte-identical to the first run (re-hashed in this merge: 5162f8b1…, d7f80879…).
- Limits or gaps: About 34-36 times slower than real time; on this 16 GB laptop with a second MATLAB session the commit headroom nearly ran out. Long scenarios or suites at this size are not practical before the demo. Gaps: G16 (warning), G25.

### 5. Q1 What the plant model supports: temperature effect and validated operating region

- Status: **works with limits**
- Evidence: K1: the S5 OCV and R0 tables are identical at the three temperature breakpoints and the validity temperature is [25, 25] °C, so the temperature input changes the DUT input and requirement applicability but not the cell's electrical behaviour (K1-F-T-OFFSET: plant at 25 °C throughout). S5's validity map is one SOC bin [0.3, 0.4) at -1.498..+0.509 C; S3, which the closed-loop examples pin, has an empty map. Re-read in this merge: the 7 completed K1-T runs (S3) report plant_envelope 'unvalidated' and the 14 K1-F runs (S5) 'outside'.
- Limits or gaps: Plant-dependent outcome bounds (4.25 V / 2.0 V) are INCONCLUSIVE in almost every run; trip, FET and cutoff checks are not gated. No thermal model (plan decision: no data for it), so over/under-temperature can be driven only through the temperature input or a sensor fault. Widening the validated region is model work outside this check. Gaps: G16 (say it in the UI), G24 (thermal model).

### 6. Q1 SOC and per-cell current/SOC in the logs and graphs (team documents promise V/I/SOC graphs)

- Status: **not implemented**
- Evidence: Checked in this merge: plant.csv holds only t, v_group_1..v_group_Ns, i_pack_a and i_cmd_a (header of runs/\_capcheck_k1/K1-T-2S3P/plant.csv; 19 columns for 16S8P). The run plot (bms_core/report/render.py plot_run, used by UI page 6 and the report) has four panels: V, A, trip, FET. The SOC used by the validity gate is computed in Python from the logged current, assuming the current splits equally inside a group (K1).
- Limits or gaps: The SOC spread and circulating current inside a parallel group, which per-cell deviations create, cannot be seen; the promised SOC graph is missing. Gaps: G9 (derived SOC panel), G14 (real logging).

### 7. Q1 Oracle checks requirement applicability (Np, temperature) before judging a run

- Status: **not implemented**
- Evidence: REQ-OCC-TRIP-01 and REQ-OCD-TRIP-01 have applicability np 4..4, but bms_core/tier_b.py judge_tier_b_full (lines 105-153, re-read today) never reads applicability: REQ-OCD-TRIP-01 was judged PASS (CHK-TRIP-LATENCY, trip tick 19) on 1S1P, 2S3P, 4S2P and 16S8P. On 1S1P the 4P threshold -26.19 A is 5.4C per cell. Applicability is used only by requirements.applicable_trips (generator, dut-config, UI generation): generate --np 3 drops OCC/OCD (SENS+FS 48 -> 36 scenarios) and dut-config fails for Np other than 4 ('OCC: expected exactly one applicable trip requirement').
- Limits or gaps: A run record can be read as 'OCD conforms at any Np'. No requirement set has OCC/OCD values for other Np, although bms_core/recommend.py already scales OCC/OCD with np_cells. Gaps: G7, G13.

### 8. Q1 UI DUT thresholds follow a change of Np or temperature

- Status: **works with limits**
- Evidence: K1 AppTest: choosing Np = 3 first gives the warning 'No complete recommendation ... OCC ... Np=3', dut_params None and a disabled 'Queue closed-loop selection' button. Deriving at Np = 4 and then switching to Np = 3 keeps derived_from.np = 4 and OCD -26.19 A, with the caption 'DUT config recommended'.
- Limits or gaps: So in the UI a closed-loop run at Np other than 4 is either blocked or silently uses 4P thresholds. dut_params is reset only when the requirement set changes; the caption says 'edited in UI' when params is None. Gaps: G8, G13.

### 9. Q1 Validation of pack inputs given in scenario or job files (deviation and initial_soc shapes)

- Status: **works with limits**
- Evidence: runs/\_capcheck_k1/K1-T-2S3P-DEVSHAPE (the 3 x 4 r0_pct matrix on 2S3P) and K1-T-4S2P-SOCLIST (a per-group 1-D SOC list on 4S2P) both end as CHK-ENGINE INCONCLUSIVE SIMULATION_ERROR with MATLAB:getReshapeDims:notSameNumel (24.5 s and 0.17 s); the stored reason is MATLAB's Korean-locale text (re-read in this merge).
- Limits or gaps: Not a false FAIL, but the reason does not tell the user what to fix. docs/architecture.md and plant_validity.group_initial_socs allow a per-group list cycled over Ns; run_job rejects it (the UI expands the list itself). A transposed matrix with the right element count would be reordered column-major without an error (code reading, not run). Gap: G15.

### 10. Q2 overall: a team attaches the C sources and headers planned for its host BMS; the platform builds, runs and judges them

- Status: **possible via CLI/files only**
- Evidence: By hand it works end to end. A renamed correct team copy built with the platform's flags (cl /W4 /WX /TC /O2 /fp:precise /LD, tools/bms_dut_v2.def, /Brepro) is byte-identical to the shipped DLL (sha256 af6ca54e…) and gives the same verdicts on all 174 Tier A scenarios; a copy that trips COV one tick early FAILs exactly the 23 scenarios an independent model predicted; Tier B run-b --dut-desc runs sources outside the repo, logs byte-identical CSVs for the correct copy, reports coverage per team file, and FAILs the defective copy.
- Limits or gaps: No UI path and no generic build; the promise 'build or interface failure = INCONCLUSIVE, never FAIL' does not hold in Tier A; a failed rebuild leaves a stale DLL (PASS for code that does not compile) or an empty cached harness; header changes are not in the recorded hash. Real firmware also needs an adapter, HAL stubs, caller-owned state and float32-exact comparisons or an agreed tolerance. Gaps: G1-G6, G11, G17, G18, G22, G26.

### 11. Q2 UI page 2 (Firmware): attach a team folder by upload or path

- Status: **not implemented**
- Evidence: Re-read app/streamlit_app.py as modified 2026-11-03 13:38: DUT_CHOICES (lines 49-52) lists two built-in DUTs (dut/dut_v2_example.json, dut/dut_v1_as_v2.json); page_firmware (242-264) offers only a radio choice between them; there is no file_uploader, path input or descriptor editor; page_run uses the fixed dll/desc of the chosen entry.
- Limits or gaps: The page text (263-264) tells teams to add a descriptor and 'build it with the same script', and says a build/interface failure is reported as INCONCLUSIVE; neither is true today. Gaps: G5, G6.

### 12. Q2 UI page 2 interface check ('sources present', 'entry found')

- Status: **failed**
- Evidence: The check is a substring search in the source text (lines 250-251). K2 applied the same expression to its descriptors: the copy that does not compile (HAL include) and the copy whose entry name appears only in a comment both show 'sources present: yes, entry found: yes' (&lt;k2>/logs/ui_check_replica.log).
- Limits or gaps: No compile, export or signature check. The 'Tier A DLL sha256' metric hashes any existing file, including a 0-byte DLL. Gaps: G1, G5.

### 13. Q2 Build team sources into a Tier A DLL

- Status: **possible via CLI/files only**
- Evidence: tools/build_dut_dll.ps1 (unchanged since 2026-10-27) has three hard-coded targets (v1, v2, v1_as_v2; other names throw) and no source or output arguments; the UI button only runs it. K2's &lt;k2>/build_variant.ps1 mirrors its flags and .def and rebuilt both the example and the renamed team copy to the shipped hash af6ca54e….
- Limits or gaps: The vcvars path is hard-coded to VS 2022 Community (the README asks for Build Tools). On failure the script throws without writing a record and leaves the previous DLL and build_record.json in place. Gap: G1.

### 14. Q2 Tier A: a correct team DLL passed with --dll gives the same verdicts as the shipped example

- Status: **works (verified now)**
- Evidence: runs/\_capcheck_k2/A_shipped and A_ok: 167 PASS / 0 FAIL / 7 INCONCLUSIVE each on the 174-scenario M50T suite (input snapshot in &lt;k2>/snapshot). Re-compared in this merge: same verdict and identical (check, requirement, verdict, reason) entries for all 174 scenarios. A DLL path outside the repo is accepted.
- Limits or gaps: CLI only; suite_result.json records only the DLL path and sha256. Gap: G17.

### 15. Q2 Tier A: a defective team copy FAILs where expected and nowhere else

- Status: **works (verified now)**
- Evidence: runs/\_capcheck_k2/A_bad (COV trips on tick N-1 instead of N): 144 PASS / 23 FAIL / 7 INCONCLUSIVE. K2's independent COV model, written from the interface contract only, predicted the same 23 scenarios and no other change. Re-counted in this merge: 20 COV scenarios plus 3 COMB scenarios that include COV; all 23 have TRACE_MISMATCH, 21 EARLY_TRIP, 2 FALSE_TRIP.
- Limits or gaps: COV SENS NOISE, FROZEN, OFFSET-AWAY and DROPOUT scenarios never hold the condition for 49 ticks, so they cannot reveal this defect (as predicted). No gap.

### 16. Q2 Tier A: build or interface failure reported as INCONCLUSIVE

- Status: **failed**
- Evidence: broken_hal (C1083 stm32f4xx_hal.h): no DLL, 'DUT DLL not found', exit 1. broken_noentry linked with the platform .def: LNK2001 leaves a 0-byte bms_dut_v2.dll, which gives an OSError WinError 193 traceback, exit 1. The same source linked with the team's own .def: AttributeError 'function bms_protection_caller_step not found' from the v1 fallback (bms_core/harness_a/dll_runner.py 142-161), exit 1. No suite_result.json in any of the three cases.
- Limits or gaps: Exit 1 is also the code for 'the suite has a FAIL', so CI cannot tell them apart. docs/dut_interface.md (61-73) and docs/standards_evidence_map.yaml ('interface checks (build/entry)') describe behaviour the code does not have. Gaps: G2, G6.

### 17. Q2 Tier A: entry signature (ABI) check

- Status: **not implemented**
- Evidence: runs/\_capcheck_k2/A_sigmismatch (measurement inputs declared double, contract header not included): it exports bms_dut_step_v2, so it runs and gives 4 PASS / 170 FAIL reported as MISSED_TRIP, EARLY_TRIP and similar, i.e. as logic defects. Compiling the same source with /FI bms_dut_v2.h turns C4028 into C2220 under /WX, so a build-time check is feasible.
- Limits or gaps: ctypes cannot see the signature and C linkage does not check types; an interface mismatch is reported as FAIL, against the 'never FAIL' promise. Gap: G1.

### 18. Q2 Protection against stale build products after a failed rebuild (Tier A DLL, Tier B harness cache)

- Status: **failed**
- Evidence: Tier A: after building the correct copy and then the non-compiling copy into the same folder, the old DLL stayed (same hash and time) and the suite gave 167 PASS / 0 FAIL / 7 INCONCLUSIVE (runs/\_capcheck_k2/A_stale_after_failed_build): source that does not compile, verdict PASS. Tier B: engine/+bms_engine/build_harness.m deletes the .slx (line 84), saves an empty model (89-90) and writes the sidecar only after success (306-308); after the two failed team builds the 4S4P harness was a 25,557-byte empty model with the defective DUT's sidecar, and rerunning the defective DUT gave INCONCLUSIVE Simulink:Engine:NoBlocksInModel in 15 s (B_bad_again). K2 copied that cache to &lt;k2>/logs/poisoned_cache_4s4p and deleted it.
- Limits or gaps: One failed team build on the shared 3S4P harness would block every later demo run until someone deletes the files; the UI keeps showing the old DLL hash. Gaps: G1, G4.

### 19. Q2 Tier B: team sources outside the repo run in closed loop (run-b --dut-desc) and are judged

- Status: **works (verified now)**
- Evidence: SCN-COV-CL-301 copy on 4S4P (&lt;k2>/scn/SCN-COV-CL-301-K2-4S4P.yaml). B_example vs B_ok (correct team copy): the same 9 checks; signals.csv and plant.csv byte-identical (re-hashed in this merge: c67fd0d0…, 07f87d33…); COV trip tick 49, charge current zero from 5.0 s; coverage for team_bms_protect.c: statement 66/89, decision 37/56, condition 53/98, MC/DC 1/43. Overall INCONCLUSIVE only because the S3 outcome bound is PLANT_UNVALIDATED. B_bad (defective copy): trip on tick 48, CHK-FALSE-TRIP FAIL and CHK-TRACE-REFMODEL FAIL (73 COV ticks differ), verdict FAIL.
- Limits or gaps: CLI only. Every .c change rebuilds the whole harness (96.4 s at 4S4P; 135-176 s per run), and all DUTs share one harness file per Ns x Np, so runs with different DUTs keep rebuilding each other's cache. suite-b ignores --out for its RUN folders (bms_core/cli.py cmd_suite_b, line 323). Gaps: G20, G26.

### 20. Q2 Tier B: build or interface failure reported as INCONCLUSIVE

- Status: **works with limits**
- Evidence: B_broken_hal: CHK-ENGINE INCONCLUSIVE SIMULATION_ERROR (Simulink:CustomCode:CustomCodeLibBuildError; C1083 stm32f4xx_hal.h in engine.error_report). B_broken_noentry: INCONCLUSIVE SIMULATION_ERROR ('bms_dut_step_v2' undefined, CustomCodeUndefinedFcnFilteredOut).
- Limits or gaps: No DUT-specific reason code; the reason is Simulink's Korean-locale message including a MATLAB hyperlink tag. A source file missing on disk is found only after MATLAB ran: FileNotFoundError in bms_core/tier_b.py \_sha_files (line 213), no run_record.json, exit 1 like a FAIL (B_missing_src). Tier B compiles custom code with Simulink defaults, not /W4 /WX. Gap: G3.

### 21. Q2 Provenance of the team code in run records

- Status: **works with limits**
- Evidence: Tier B: one combined SHA-256 over the .c files goes into result.json engine.dut.sources_sha256 and run_record dut.sources_sha256 (correct copy b49a047e…, defective 1e7d428c…). Tier A: suite_result.json has dut_dll and dut_dll_sha256; a single-run record copies a build_record.json found next to the DLL without checking it (A_run_mismatch_demo claims the example's artifact af6ca54e… while the loaded DLL is 94df3c97…) and has null for a team DLL (A_run_bad).
- Limits or gaps: Headers, include directories, the descriptor and compiler flags are not recorded: B_hdr (DUT checks PASS) and B_hdr_after (FAIL, MISSED_TRIP, after swapping two slot macros in a header) carry the same sources_sha256 b49a047e…. The git field names the platform commit, not the team code. Gaps: G2, G17.

### 22. Q2 Real host-BMS code behind the v2 entry (HAL, static state, fixed point)

- Status: **works with limits**
- Evidence: HAL includes do not compile on the host (broken_hal, both tiers). An adapter that keeps state in statics instead of count_in/tripped_in gives 164 / 3 / 7 in suite order (FAIL: SCN-OCC-CYCLE-X3-01, SCN-OCC-SENS-FROZEN-01, SCN-OCD-SENS-FROZEN-01) while SCN-OCC-CYCLE-X3-01 run alone PASSes (A_static_state, A_static_state_alone). Integer-mV COV/CUV comparisons give 157 / 10 / 7 (A_mv_int: THR-JUSTBELOW, REC-JUSTBEYOND, REC-INTERRUPT, TIM-INTERRUPT, INT-DUTY for both COV and CUV).
- Limits or gaps: What the code must provide: an exported int bms_dut_step_v2(max/min group voltage, pack current, temperature as float, thresholds[12], delays[12], count_in[6], tripped_in[6], count_out[6], tripped_out[6], charge/discharge enable, fault_mask) with dut/interface/bms_dut_v2.h included; one call = one 0.1 s tick; slot order COV CUV OCC OCD OT UT; all state through the caller-owned arrays (v2 has no reset entry); HAL/AFE/RTOS/NVM/CAN stubbed behind the entry; a thin adapter like dut/adapters/v1_to_v2.c with no protection logic of its own. threshold_abs_tierA = 0 in REQSET-M50T makes 1 mV-resolution code FAIL boundary scenarios: a team decision. Gaps: G11, G18.

### 23. Q2 What the v2 interface can carry from real BMS code

- Status: **not implemented**
- Evidence: dut/interface/bms_dut_v2.h: inputs are max/min group voltage (the harness reduces the Ns group voltages with MinMax), one pack current and one temperature; six fixed channels; outputs are two FET enables, six trips and a fault mask; state is 6 x (count, tripped). The full group voltages exist only in plant.csv.
- Limits or gaps: Cannot carry per-group or per-cell voltages and indices, several temperatures, sensor disagreement, separate charge/discharge temperature windows, FET feedback, precharge, warnings, current limits (CCL/DCL), balancing, fault codes, init/reset or multi-rate tasks. Gap: G22 (v3, after the demo).

### 24. Q3 overall: fault injection

- Status: **works with limits**
- Evidence: Closed loop: offset, frozen, nan_dropout, quantize and noise on max_group_voltage_v and pack_current_a, plus offset on temperature_c, changed the DUT input only inside the requested window and exactly as specified (14 runs, runs/\_capcheck_k1/K1-F-\*; windows recomputed in this merge). Tier A: generated SENS and FS families, 48 scenarios, 41 PASS / 0 FAIL / 7 INCONCLUSIVE.
- Limits or gaps: Only sensor faults on the four aggregated DUT inputs. Trip checks judge what the DUT saw (by design) and nothing checks the real plant exposure, so a fault that hides a real hazard still gives PASS. The UI fault tab has three defects. Intermittent and stuck-at-value faults, actuator, in-run plant, communication and per-group sensor faults are not possible. min_group_voltage_v was not injected in closed loop in this check (Tier A SENS covers it). Gaps: G10, G12, G19, G21-G24.

### 25. Q3 Closed-loop sensor faults offset, frozen, nan_dropout, quantize, noise (max_group_voltage_v, pack_current_a; offset also on temperature_c)

- Status: **works (verified now)**
- Evidence: signals.csv (what the DUT saw) vs plant.csv (true), recomputed in this merge: voltage faults set for ticks 10-89 differ on exactly 10-89 (frozen from tick 30, the first tick the true value moved), current faults set for 20-79 on 20-79 (frozen from 40), NaN dropout on 50-59; zero difference outside. Effects (2S4P, stage S5): vmax offset +0.05 V -> COV trip tick 59 (no fault: 79); vmax frozen at 4.16066 V -> 139; vmax noise sigma 0.02 V, seed 7 -> 129; vmax quantize 0.1 V -> reads 4.2 = threshold, trip 59, CHK-ONSET INCONCLUSIVE ONSET_AMBIGUOUS; current offset +10 A, frozen, or quantize 25 A -> OCD trip 99 (no fault: 59); current noise sigma 3 A -> trip 59, recovery 89 (no fault: 69); NaN for 10 ticks -> fail-safe (status -1, both FETs off, mask 0x8000003F), CHK-FS-ON-INVALID PASS, after-behaviour INCONCLUSIVE (REQ-FS-AFTER-01 undefined); temperature +35 °C -> DUT sees 60 °C, OT trip 59, recovery 119, plant stays 25 °C.
- Limits or gaps: One fault per signal (a later entry wins). frozen ignores value (no stuck-at-X). Quantize step 0 becomes NaN in both tiers, i.e. a different fault. Rounding of exact halves differs (Tier A rounds half to even, Tier B away from zero: -12.5 A at step 25 A reads -0 vs -25). The same seed gives different noise in Tier A (PCG64) and Tier B (MATLAB twister). After a 1 s NaN dropout the v2 DUT keeps discharge blocked for about 5.9 s and charge to the end of the run (observed, not judged). Gap: G21.

### 26. Q3 Verdict reflects the real plant hazard under a sensor fault (time from real hazard to safe state vs FTTI)

- Status: **not implemented**
- Evidence: Recomputed in this merge from plant.csv: without a fault the true max group voltage is >= 4.20 V for 4.9 s (49 ticks, the qualification time) before COV trips; with vmax frozen 10.9 s (109 ticks; K1: peak 4.2356 V), with vmax noise 9.9 s (99 ticks). True current <= -26.19 A lasts 1.9 s before OCD trips without a fault and 5.9 s with current offset, frozen or quantize. All of these runs are PASS, because the trip checks use the DUT's input. No FTTI or exposure check exists in bms_core (searched today); the only plant-side check is the outcome bound (4.25 V / 2.0 V), which these scenarios did not include, which is gated by the validity map, and which 4.2356 V would pass anyway.
- Limits or gaps: A frozen, noisy or offset sensor can keep a real over-voltage or over-current 4-6 s beyond the requirement's qualification time with a PASS on record. Needs a plant-side check against FTTI plus sensor-plausibility requirements (stuck, rate, range, redundancy); ASIL and FTTI values are team decisions. Gap: G12.

### 27. Q3 Closed-loop intermittent, stuck-at value, gain, drift, spike or delay faults, and several faults per signal

- Status: **not implemented**
- Evidence: scenario_to_job raises ValueError: fault type 'intermittent' is not supported in Tier B (&lt;k1>/check_mapping.json). run_job knows type codes 1-5 only. Tier A realise_tier_a handles intermittent, but no generator uses it (the INT family is a square-wave stimulus, not a fault).
- Limits or gaps: Intermittent and duty-cycle faults cannot be checked in closed loop. Gap: G21.

### 28. Q3 UI page 4 fault-injection tab -> job -> run_job

- Status: **works with limits**
- Evidence: All 5 UI types x 4 signals map to run_job codes 1-5 (dropout_nan -> nan_dropout, temperature_c -> temp) (&lt;k1>/check_mapping.json). AppTest: from 0.3 s -> t0_tick 2, to 2.3 s -> t1_tick 22 (&lt;k1>/ui_fault_persist.json). Re-read today in app/streamlit_app.py: int(t0 / ts) and int(t1 / ts) at line 345; value/step/sigma defaults to 0.0 (line 340); the Examples tab reloads closed-loop specs from disk on every rerun (316-323).
- Limits or gaps: Truncation moves 1990 of 6001 inputs (0-600 s in 0.1 s steps) one tick early; quantize with the default 0 becomes NaN and fail-safe; an applied fault disappears when the Scenarios page reruns (it survives only if you go straight to Run), so in practice one fault at a time; no seed, period, duty or stuck-value input; 'to <= from' is silently ignored. Checked headless; no UI-driven closed-loop run was made. Gap: G10.

### 29. Q3 Tier A generated sensor-fault and fail-safe scenarios (M50T, 25 °C, Np 4)

- Status: **works (verified now)**
- Evidence: generate --families SENS,FS: 48 scenarios. SENS 36 = 6 channels x (OFFSET-INTO, OFFSET-AWAY, NOISE, FROZEN, DROPOUT-NAN, QUANT); FS 12 = NaN vmax/vmin/I, +Inf I, -Inf vmax, negative V, max < min, NaN T, T out of range, zero V, max = min, AFTER. With build/dut_v2/bms_dut_v2.dll (af6ca54e…): 41 PASS / 0 FAIL / 7 INCONCLUSIVE, the 7 being the 6 DROPOUT-NAN scenarios and FS-INPUT-AFTER (REQ-FS-AFTER-01 undefined); re-read in this merge from &lt;k1>/tierA/suite_np4/suite_result.json. At Np 3: 36 scenarios (OCC/OCD dropped).
- Limits or gaps: The invalid-configuration and corrupted-state cases that REQ-FS-INPUT-01 names are not generated. QUANT is designed as trip_if_observable, so an unobservable crossing counts as PASS. Fail-safe after-behaviour cannot be judged until REQ-FS-AFTER-01 is defined. Gap: G19.

### 30. Q3 Actuator faults (charge/discharge FET stuck closed or open, slow opening)

- Status: **not implemented**
- Evidence: The harness FET is an ideal switch: i_cmd = max(req,0)\*CE_d + min(req,0)\*DE_d with a fixed 1-tick unit delay. job.json has no actuator-fault entry; run_job injects only into vmax, vmin, i and temp; v2 has no FET feedback input.
- Limits or gaps: If injected today, a stuck FET would make CHK-PHYS-CUTOFF FAIL against the DUT, which has no input to detect it; diagnostic requirements and FET feedback (v3) are needed for a fair verdict. Gaps: G23, G22.

### 31. Q3 Plant faults during a run (R0 rise, internal or external short, open parallel cell, thermal runaway)

- Status: **not implemented**
- Evidence: Cell parameters are per-run constants set with SimulationInput.setVariable; the generated ParallelAssembly1.ssc has no fault parameters; the harness has series groups, one controlled current source and voltage sensors, with no switched short or open elements; no thermal model (fixed temperature by plan decision).
- Limits or gaps: Only static stand-ins set before the run (cell deviations, initial SOC differences). Gap: G24.

### 32. Q3 Per-group or per-cell sensor faults, communication loss or stale data, tick loss or jitter

- Status: **not implemented**
- Evidence: The injector sits after MinMax on the aggregated vmax/vmin; the DUT gets no per-group voltages, pack voltage or redundant sensor. The DUT is a C function called every tick (docs/dut_interface.md: AFE/HAL/communication out of scope), with no data-valid flag, alive counter or timestamp input.
- Limits or gaps: A fault on one group's sensor, a sum-of-groups vs pack-voltage plausibility check, or a vmax-only fault on a 1S pack cannot be modelled realistically (a negative offset on 1S makes max < min and goes straight to fail-safe). Stale data can only be imitated with frozen or NaN, which the DUT cannot tell apart from real values. Gap: G22.

### 33. Q3 DUT configuration or state corruption

- Status: **possible via CLI/files only**
- Evidence: A hand-edited dut_params JSON works in both tiers; Tier A also accepts an initial_state argument; the v2 DUT goes fail-safe through config_is_valid / state_is_valid. tests/python/test_legacy_port.py covers the v1 DLL only.
- Limits or gaps: Not in the FS generator or the UI; no corruption during a Tier B run. Gap: G19.

## Gaps to build (26)

- G1 · P0 · Q2 · 1-1.5 d · Generic DUT builder (new bms_core/dut_build.py, or arguments for tools/build_dut_dll.ps1): sources, include dirs and output folder as inputs; vcvars found with vswhere instead of the hard-coded VS 2022 Community path; previous DLL and build_record.json deleted before building; compile with /FI dut/interface/bms_dut_v2.h /W4 /WX so a wrong entry signature fails the build (C4028 -> C2220, shown by K2); export checked after linking; build_record.json always written (status ok / build_failed / interface_failed, compiler version and flags, SHA-256 of every .c and .h, log tail).
- G2 · P0 · Q2 · 0.5-1 d · Tier A failure semantics (bms_core/cli.py \_dut, cmd_run, cmd_suite; bms_core/evidence/suite.py run_suite; bms_core/harness_a/dll_runner.py 142-161): a missing or unloadable DLL, a missing bms_dut_step_v2 or a failed build_record gives suite_result.json and run records with every scenario INCONCLUSIVE (DUT_BUILD_FAILED / DUT_INTERFACE) and an exit code other than FAIL's 1; no silent v1 fallback for a v2 descriptor; refuse a build_record whose artifact hash differs from the loaded DLL.
- G3 · P0 · Q2 · 0.5 d · Tier B pre-flight and failure classes (bms_core/tier_b.py run_tier_b): check every descriptor file before MATLAB starts; map Simulink CustomCodeLibBuildError and CustomCodeUndefinedFcnFilteredOut (and the port-layout assert in build_harness.m) to DUT_BUILD_FAILED / DUT_INTERFACE INCONCLUSIVE with the compiler line as the reason; always write run_record.json.
- G4 · P0 · Q2 · 1-1.5 d · Harness-cache integrity (engine/+bms_engine/build_harness.m 63-90 and 306-308): build into a temporary file and swap it in only on success (at minimum delete the sidecar before rebuilding), and keep team DUT builds from overwriting the shared demo harness (e.g. one harness file per DUT source hash). Re-test with a failing and then a passing team build.
- G5 · P0 · Q2 · 1.5-2 d · UI page 2 firmware attach (app/streamlit_app.py DUT_CHOICES 49-52, page_firmware 242-264, page_run): folder path input and/or zip upload copied to runs/ui/fw/&lt;sha>/, list of .c/.h with hashes, generated descriptor preview, Build through G1, interface status taken from the build result (compiled, export found, signature checked) instead of the text search; Tier A and Tier B then use the chosen team DUT; AppTest for the page.
- G6 · P0 · Q2 · 0.25 d · Until G1-G5 land, correct the claims: the UI text at streamlit_app.py 263-264, docs/dut_interface.md 61-73 and docs/standards_evidence_map.yaml ('interface checks (build/entry)') promise INCONCLUSIVE on build/interface failure, which Tier A does not do.
- G7 · P0 · Q1 · 0.5 d · Applicability guard in the oracle (bms_core/tier_b.py judge_tier_b_full and the Tier A run/suite path): compare each verified requirement's applicability (ns, np, temperature, current) with the run's pack and return INCONCLUSIVE NOT_APPLICABLE instead of a verdict; regression test on the 1S1P and 2S3P records in runs/\_capcheck_k1.
- G8 · P0 · Q1 · 0.5 d · UI DUT config follows the pack: re-derive or clear dut_params when Np or temperature changes, block a run with a clear message when no OCC/OCD requirement applies, fix the 'edited in UI' caption when params is None and the sidebar that lags one rerun.
- G9 · P0 · Q1 · 0.5 d · SOC in the run graph (the team documents promise V/I/SOC): a group-SOC panel in bms_core/report/render.py plot_run, computed from the logged current with the equal-sharing rule the validity gate already uses and labelled 'derived'; real per-cell logging is G14.
- G10 · P0 · Q3 · 0.5-1 d · UI fault tab (app/streamlit_app.py 333-346): round(t / ts) instead of int(); keep applied faults in session state so a rerun does not drop them; one fault per signal on several signals; per-type validation (quantize step > 0, noise sigma > 0, to > from); a seed input; AppTest.
- G11 · P0 team decision, then 0.5 d · Q2 · Tier A tolerance for real firmware: threshold_abs_tierA = 0 in requirements/REQSET-M50T-3S4P-V0.yaml makes 1 mV-resolution code FAIL 10 one-ulp boundary scenarios (A_mv_int). Decide between a measurement-resolution tolerance and 'the DUT must compare in float32', then implement and document it.
- G12 · P1, recommended for the demo's sensor-fault step · Q3 · 1-1.5 d + team FTTI values · Plant-side exposure check: from plant.csv, time from the true signal crossing the trip threshold to the safe state (current cut) against qualification time + FTTI; until FTTI is approved, report it next to the PASS as INCONCLUSIVE REQ_UNDEFINED or as an observation (vmax frozen: 10.9 s vs 4.9 s). Sensor-plausibility requirements (stuck, rate, range, redundancy) go into the safety design.
- G13 · P1 · Q1 · 1-1.5 d + team approval of values · OCC/OCD requirements for Np other than 4: Np-parameterised entries, or one requirement set per Np generated with bms_core/recommend.py (it already scales with np_cells), status assumed, so dut-config, UI recommendations and judged OCC/OCD work for Np 1-8.
- G14 · P1 · Q1 · 1.5-2 d · Real SOC and current logging from Simscape: per-group SOC, and per-cell current and SOC where affordable, into plant.csv and the plot; measure the cost at 16S8P; rebuild the cached harnesses.
- G15 · P1 · Q1 · 0.5 d · Python-side pack input check before MATLAB: Ns x Np shapes for initial_soc and deviation, per-group lists expanded as plant_validity.group_initial_socs allows, transposed matrices rejected, an English error message instead of MATLAB's reshape error.
- G16 · P1 · Q1/Q3 · 0.5-0.75 d · UI pack and scenario pages: offer scenarios/generated_b next to the examples; warn before overwriting a stage or deviation matrix the scenario pins; warn above a tested pack size (16S8P: 395 s for 4 s simulated, 4.5 GB peak); say that temperature changes only the DUT input (the cell model is 25 °C). Per-cell SOC and ocv_pct inputs only if time allows.
- G17 · P1 · Q2 · 0.5 d · Provenance: per-file SHA-256 of sources and of the headers in the include dirs, descriptor hash, compiler and flags, in Tier A suite/run records and Tier B run records (B_hdr vs B_hdr_after: different behaviour, same recorded hash).
- G18 · P1 · Q2 · 0.5-1 d · Hidden-state check for team code: run the suite a second time in another order, or repeat a tick with the same count/tripped input, and flag different outputs (static-state variant: 3 order-dependent FAILs); state 'all state through the arrays, no statics' in docs/dut_interface.md.
- G19 · P1 · Q3 · 0.5-1 d + team definition · Fail-safe coverage: generate the invalid-configuration and corrupted-state cases that REQ-FS-INPUT-01 names (Tier A, through params and initial_state); define REQ-FS-AFTER-01 so the 7 Tier A scenarios and the NaN closed-loop runs stop being INCONCLUSIVE (about 0.5 d to add the check once it is defined).
- G20 · P1 · Q2 · 0.5 d · CLI hygiene for parallel use: suite-b RUN folders under --out (bms_core/cli.py cmd_suite_b uses ROOT/runs, line 323); the engine adapter attaches only to the named shared session.
- G21 · P2 · Q3 · 1.5-2 d · Closed-loop fault model breadth (engine/+bms_engine/run_job.m injector, job schema, bms_core/tier_b.py scenario_to_job): intermittent (period, duty), stuck-at value, gain, drift/ramp, spike, delay, several faults per signal; one rounding rule and a pre-generated noise sequence shared by both tiers (today half-to-even vs away-from-zero, PCG64 vs MATLAB twister). Needs a rebuild of every cached harness.
- G22 · P2 · Q2/Q3 · 2-3 weeks · DUT interface v3 (dut/interface/bms_dut_v3.h, harness, oracle, requirement schema, generator): per-group voltage array with indices, several temperatures with a sensor map, stack voltage, optional second current sensor, FET feedback, per-sensor valid flags, timestamp or alive counter; outputs for FET commands incl. precharge, per-channel trips with indices, warnings, CCL/DCL, balancing mask, fault codes; caller-owned state blob with init/reset and a version query; a versioned config struct with separate charge/discharge temperature windows. Prerequisite for per-group sensor faults, communication/stale-data faults and fair actuator-fault verdicts.
- G23 · P2 · Q3 · 2-3 d · Actuator faults (charge/discharge FET stuck closed or open, slow opening, partial conduction) in the harness FET model and job schema, with diagnostic requirements; a fair DUT verdict needs FET feedback (G22).
- G24 · P2 · Q3 · 3-5 d · Plant faults during a run: switched short resistance across a group or cell, time-varying R0 or capacity, an open parallel cell; and a thermal model (needs data, e.g. Zenodo 6421061) so over-temperature becomes a plant hazard.
- G25 · P2 · Q1 · 3-5 d · Large-pack speed: a reduced model that lumps identical cells, or solver tuning (16S8P: 395 s for 4 s simulated, 170 s cached, 4.5 GB peak).
- G26 · P2 · Q2 · 2-3 d · Separate the DUT custom code from the Simscape plant (model reference or a DUT library) so a .c change no longer rebuilds the whole harness (96.4 s at 4S4P) and different DUTs stop rebuilding each other's cache.

## Runs and cross-checks (25)

### 1. Merge cross-check 1: re-read all 42 capability-check run records (read-only)

- Command: `C:/Users/hyuns/AppData/Local/Programs/Python/Python312/python.exe -I C:/Users/hyuns/AppData/Local/Temp/claude/dc338a5a1d306070/cc986323-c597-4128-989b-39f3f76d5ebc/scratchpad/merge_check/summarize_runs.py C:/Work/BMS_SILS/bms_sils/runs`
- Result: 23 K1 + 19 K2 folders. Model, pack library, harness_built, cell stage, ticks, simulation and wall times, and every check verdict and reason agree with K1/K2 (e.g. K1-T-16S8P bms_harness_16s8p / bms_pack_8p_rc2h, sim 134.0 s, wall 395.0 s; K1-T-2S3P wall 156.0 s; K1-F-V-FROZEN COV trip tick 139, PASS; B_bad FAIL on CHK-FALSE-TRIP and CHK-TRACE-REFMODEL; B_missing_src has result.json but no run_record.json). Plant envelope: the 7 completed K1-T runs (S3) 'unvalidated', the 14 K1-F runs (S5) 'outside'. Engine error texts are valid Korean-locale MATLAB messages (not garbled).

### 2. Merge cross-check 2: Tier A suites compared scenario by scenario

- Command: `C:/Users/hyuns/AppData/Local/Programs/Python/Python312/python.exe -I C:/Users/hyuns/AppData/Local/Temp/claude/dc338a5a1d306070/cc986323-c597-4128-989b-39f3f76d5ebc/scratchpad/merge_check/compare_suites.py C:/Users/hyuns/AppData/Local/Temp/claude/C--Users-hyuns/cc986323-c597-4128-989b-39f3f76d5ebc/scratchpad/capcheck/k1/tierA/suite_np4/suite_result.json`
- Result: A_shipped vs A_ok: identical verdict and check entries for 174/174 scenarios (both DLL sha256 af6ca54e…). A_bad: 23 verdict changes, all to FAIL: 20 COV scenarios + 3 COMB (COMB-COV-OCC, COMB-COV-OCD, COMB-UT-COV); K2's text said '22 COV', the records say 20 + 3. FAIL reasons: TRACE_MISMATCH in all 23, EARLY_TRIP 21, FALSE_TRIP 2. A_sigmismatch 4 PASS / 170 FAIL; A_mv_int 157/10/7; A_static_state 164/3/7 (FAIL SCN-OCC-CYCLE-X3-01, SCN-OCC-SENS-FROZEN-01, SCN-OCD-SENS-FROZEN-01); A_static_state_alone 1 PASS; A_stale_after_failed_build 167/0/7. K1 SENS+FS: 48 scenarios, 41 PASS / 7 INCONCLUSIVE (6 DROPOUT-NAN + FS-INPUT-AFTER).

### 3. Merge cross-check 3: fault windows and true-hazard duration, signals.csv vs plant.csv

- Command: `C:/Users/hyuns/AppData/Local/Programs/Python/Python312/python.exe -I C:/Users/hyuns/AppData/Local/Temp/claude/dc338a5a1d306070/cc986323-c597-4128-989b-39f3f76d5ebc/scratchpad/merge_check/check_faults.py`
- Result: Sensed differs from true only inside each window: V offset/noise/quantize ticks 10-89, V frozen 30-89 (true value constant before 30), V NaN 50-59; I offset/noise/quantize 20-79, I frozen 40-79, I NaN 50-59. Trip ticks: V no-fault 79, offset 59, frozen 139, noise 129, quantize 59; I no-fault 59, offset/frozen/quantize 99, noise 59. True vmax >= 4.20 V before the COV trip: 49 ticks without fault (qualification time), 109 frozen, 99 noise, 29 offset and quantize. True current <= -26.19 A before the OCD trip: 19 ticks without fault, 59 with offset/frozen/quantize, 19 with noise. So K1's 'masked up to 10.9 s' includes the 4.9 s the requirement allows; the extra exposure is 6.0 s (frozen), 5.0 s (noise) and 4.0 s (current offset/frozen/quantize).

### 4. Merge cross-check 4: CSV identity and current code state

- Command: `sha256sum on runs/_capcheck_k2/{B_example,B_ok}/RUN-20261103-0001/{signals,plant}.csv and runs/_capcheck_k1/{K1-T-16S8P,K1-T-16S8P-CACHED}/{signals,plant}.csv under C:/Work/BMS_SILS/bms_sils; Read/Grep of app/streamlit_app.py (modified 13:38), bms_core/tier_b.py (13:34), bms_core/cli.py (13:26), bms_core/report/render.py, engine/+bms_engine/build_harness.m; Grep 'applicab' and 'FTTI|observab|exposure' in bms_core; header of plant.csv`
- Result: Both CSV pairs byte-identical (B: c67fd0d0…/07f87d33…; 16S8P: 5162f8b1…/d7f80879…). Current code still shows the K1/K2 findings: DUT_CHOICES fixed (streamlit_app.py 49-52), substring entry check (250-251), int(t0 / ts) (345), judge_tier_b_full without applicability (tier_b.py 105-153), suite-b RUN folders under ROOT/runs (cli.py 323), plot_run with four panels (V, A, trip, FET), no FTTI or exposure check; plant.csv columns are t, v_group_1..Ns, i_pack_a, i_cmd_a.

### 5. K1: UI driven headless (streamlit AppTest; no MATLAB, nothing queued)

- Command: `cd C:/Users/hyuns/AppData/Local/Temp/claude/C--Users-hyuns/cc986323-c597-4128-989b-39f3f76d5ebc/scratchpad/capcheck/k1 (= <k1>); C:/Users/hyuns/AppData/Local/Programs/Python/Python312/python.exe -P ui_check.py; python.exe -P ui_fault_persist.py`
- Result: Ns 1-16, Np 1-8, 16 x 8 deviation table at 16S8P. Np = 3 first: warning and run disabled; Np 4 -> 3: Np 4 thresholds kept. 0.3 s / 2.3 s -> ticks 2 / 22; value default 0. A fault disappears after a Scenarios-page rerun. UI \_pack_section equals K1's scenario copies (ui_check.json, ui_fault_persist.json).

### 6. K1: static mapping checks

- Command: `cd <k1>; PYTHONPATH=C:/Work/BMS_SILS/bms_sils python.exe -P check_mapping.py`
- Result: 20 UI type x signal pairs -> run_job codes 1-5; intermittent -> ValueError; int(t/ts) moves 1990 of 6001 inputs one tick early; quantize step 0 -> NaN; applicable_trips at Np 1/2/3/8 without OCC/OCD; derive_dut_config fails for Np other than 4 (check_mapping.json).

### 7. K1: closed-loop topologies 2S3P, 4S2P, 1S1P (SCN-OCD-CL-302 copies, -30 A, 10 s)

- Command: `cd <k1>; python.exe -P drive_k1.py plan1.json summary1.json, then plan2.json (private R2026a matlab.engine + bms_core.tier_b.run_tier_b(adapter='engine', coverage=False); out = C:/Work/BMS_SILS/bms_sils/runs/_capcheck_k1/K1-T-2S3P, K1-T-4S2P, K1-T-1S1P)`
- Result: 2S3P: 3p library 67.5 s + harness 65.4 s, run_job 156.0 s, sim 16.6 s, 2 v_group columns (3.5425/3.4424 V). 4S2P: 22.8 + 19.3 s, 53.5 s, 4 columns. 1S1P: 13.6 + 10.9 s, 28.6 s, 3.0177 V at 6.2C. OCD trip 19, recovery 29, cutoff/resume PASS; INCONCLUSIVE only from REQ-CUV-SAFE-01 PLANT_UNVALIDATED. REQ-OCD-TRIP-01 (Np 4 only) PASS on all three.

### 8. K1: cell deviations from UI seed 1 on 2S3P (measured and maximum spread)

- Command: `cd <k1>; python.exe -P drive_k1.py plan2.json (K1-T-2S3P-SPREAD-MEAS, K1-T-2S3P-SPREAD-MAX); python.exe -P compare_dev.py`
- Result: Cached harness, run_job 37.8 s / 12.5 s. Group voltage change vs no deviation at -30 A: -0.55/-1.20 mV (measured spread), -4.6/-14.8 mV (UI maximum); at rest +0.01/+0.04 and +0.08/+0.29 mV. Verdicts unchanged (compare_dev.json).

### 9. K1: wrong-shaped pack inputs

- Command: `cd <k1>; python.exe -P drive_k1.py plan2.json (K1-T-2S3P-DEVSHAPE: 3 x 4 r0_pct on 2S3P; K1-T-4S2P-SOCLIST: 1-D per-group SOC list on 4S2P)`
- Result: Both MATLAB:getReshapeDims:notSameNumel -> CHK-ENGINE INCONCLUSIVE SIMULATION_ERROR, 24.5 s and 0.17 s.

### 10. K1: UI maximum 16S8P, 4 s simulated, then a rerun on the cached harness

- Command: `cd <k1>; python.exe -P drive_k1.py plan3.json (K1-T-16S8P); python.exe -P drive_k1.py plan4.json (K1-T-16S8P-CACHED)`
- Result: 8p library 47.8 s, harness 212.1 s, sim 134.0 s, run_job 395.0 s, peak RSS 4525 MB, lowest commit headroom 303 MB, 16 v_group columns, all 3.70648 V (same SOC). OCD PASS, overall INCONCLUSIVE (CUV-SAFE gate). Cached: run_job 170.4 s, RSS 3.3 GB, CSVs byte-identical.

### 11. K1: voltage-sensor faults on 2S4P, stage S5 (SOC 0.97/0.85, 3 s rest then 0.5C charge, 15 s)

- Command: `cd <k1>; python.exe -P drive_k1.py plan2.json (K1-F-V-BASE; -OFFSET +0.05 V, -FROZEN, -NOISE sigma 0.02 V seed 7, -QUANT step 0.1 V, all ticks 10-89; -NAN ticks 50-59; -QUANT0 step 0, ticks 50-52)`
- Result: 2S4P harness built in 44.3 s. COV trip: no fault 79, offset 59, frozen 139, noise 129, quantize 59 (CHK-ONSET INCONCLUSIVE ONSET_AMBIGUOUS). NaN: 10 ticks fail-safe, CHK-FS-ON-INVALID PASS, after-behaviour INCONCLUSIVE (REQ_UNDEFINED). Step 0: 3 NaN ticks, fail-safe. All other verdicts PASS.

### 12. K1: current-sensor faults on 2S4P, stage S5 (SOC 0.6, -20 A then -35 A from 4 s, 12 s)

- Command: `cd <k1>; python.exe -P drive_k1.py plan2.json (K1-F-I-BASE; -OFFSET +10 A, -FROZEN, -QUANT step 25 A, -NOISE sigma 3 A seed 7, ticks 20-79; -NAN ticks 50-59)`
- Result: OCD trip: no fault 59, offset/frozen/quantize 99, noise 59 (recovery 89 vs 69). NaN: fail-safe PASS, CHK-PHYS-RESUME NOT_REQUESTED, overall INCONCLUSIVE. Others PASS.

### 13. K1: temperature-sensor offset +35 °C, ticks 10-69, during -0.5C discharge

- Command: `cd <k1>; python.exe -P drive_k1.py plan3.json (K1-F-T-OFFSET)`
- Result: DUT sees 60 °C, plant 25 °C. OT trip 59, recovery 119, both FETs off 6.0-11.9 s. PASS (the DUT reacts correctly to its false input).

### 14. K1: Tier A SENS + FS generation and suite (M50T, 25 °C, Np 4; generation also at Np 3)

- Command: `cd <k1>; PYTHONPATH=C:/Work/BMS_SILS/bms_sils python.exe -P -m bms_core generate --reqset requirements/REQSET-M50T-3S4P-V0.yaml --families SENS,FS --out tierA/scen_np4 (and --np 3 --out tierA/scen_np3); python.exe -P -m bms_core suite tierA/scen_np4 --reqset requirements/REQSET-M50T-3S4P-V0.yaml --dut-params dut/dut_params_v2.json --out tierA/suite_np4/suite_result.json`
- Result: 48 scenarios (SENS 36, FS 12): 41 PASS / 0 FAIL / 7 INCONCLUSIVE (REQ_UNDEFINED). Np 3: 36 scenarios (no OCC/OCD).

### 15. K2: team firmware variants built with cl (ok, bad, broken_hal, broken_noentry, hdr, sigmismatch, mv_int, static_state)

- Command: `<k2> = C:/Users/hyuns/AppData/Local/Temp/claude/C--Users-hyuns/cc986323-c597-4128-989b-39f3f76d5ebc/scratchpad/capcheck/k2; <k2>/build_variant.ps1 -Name <variant> -Sources <k2>/team_fw/<variant>/Core/Src/team_bms_protect.c -Includes <k2>/team_fw/<variant>/Core/Inc -Def <k2>/snapshot/bms_dut_v2.def, i.e. vcvars64 && cl /nologo /W4 /WX /TC /O2 /fp:precise /I <inc> /LD <src> /Fe:bms_dut_v2.dll /link /DEF:<def> /Brepro`
- Result: example_rebuilt and ok: af6ca54e…, identical to the shipped DLL. bad 94df3c97…. broken_hal: C1083 stm32f4xx_hal.h, no DLL. broken_noentry: LNK2001/LNK1120 and a 0-byte DLL. With the team .def: a DLL without the entry (9b14fbaf…). sigmismatch builds (3a78ed22…) but fails with /FI bms_dut_v2.h (C4028 -> C2220). mv_int 09fd85e9…, static_state db2a1008….

### 16. K2: Tier A suite with the shipped DLL, the correct team copy and the defective copy, plus the independent prediction

- Command: `PYTHONPATH=C:/Work/BMS_SILS/bms_sils GIT_OPTIONAL_LOCKS=0 C:/Users/hyuns/AppData/Local/Programs/Python/Python312/python.exe -P -m bms_core suite <k2>/snapshot/scenarios_A --reqset <k2>/snapshot/REQSET-M50T-3S4P-V0.yaml --dut-params <k2>/snapshot/dut_params_v2.json --dll <DLL> --out C:/Work/BMS_SILS/bms_sils/runs/_capcheck_k2/<A_shipped|A_ok|A_bad>/suite_result.json; python -P <k2>/predict_and_compare.py <scenarios_A> <reqset> <dut_params> A_shipped A_bad A_ok`
- Result: A_shipped and A_ok: 167/0/7, exit 0, identical per scenario. A_bad: 144/23/7, exit 1; 23 predicted = 23 observed, no other change.

### 17. K2: Tier A with broken DUTs

- Command: `Same suite command with --dll <k2>/build/broken_hal/bms_dut_v2.dll (missing), <k2>/build/broken_noentry/bms_dut_v2.dll (0 bytes), <k2>/build/broken_noentry_teamdef/team_bms.dll`
- Result: All exit 1 and no suite_result.json: 'DUT DLL not found'; OSError WinError 193 traceback; AttributeError function 'bms_protection_caller_step' not found. No INCONCLUSIVE.

### 18. K2: Tier A after a failed rebuild into the same folder

- Command: `build_variant.ps1 ok into <k2>/build/stale_demo, then broken_hal into the same folder (C1083); suite with that folder's bms_dut_v2.dll, --out C:/Work/BMS_SILS/bms_sils/runs/_capcheck_k2/A_stale_after_failed_build/suite_result.json`
- Result: DLL unchanged (af6ca54e…, same time); suite exit 0, 167 PASS / 0 FAIL / 7 INCONCLUSIVE.

### 19. K2: Tier A single-run records and build provenance

- Command: `python -P -m bms_core run <scenarios_A>/SCN-COV-TIM-N-01.yaml --reqset … --dut-params … --dll <k2>/build/bad/bms_dut_v2.dll --out C:/Work/BMS_SILS/bms_sils/runs/_capcheck_k2/A_run_bad; the same with <k2>/build/mismatch_demo/bms_dut_v2.dll (example build_record.json placed next to it), --out C:/Work/BMS_SILS/bms_sils/runs/_capcheck_k2/A_run_mismatch_demo`
- Result: Both FAIL (EARLY_TRIP, TRACE_MISMATCH). build_record is null in the first; in the second the example's record (source 538a1bf7…, artifact af6ca54e…) is copied unchecked while dll_sha256 is 94df3c97….

### 20. K2: Tier A with a wrong signature, integer-mV comparisons and hidden static state

- Command: `Suite command with --dll <k2>/build/sigmismatch/bms_dut_v2.dll, <k2>/build/mv_int/bms_dut_v2.dll, <k2>/build/static_state/bms_dut_v2.dll; static_state rerun on SCN-OCC-CYCLE-X3-01 alone`
- Result: sigmismatch 4 PASS / 170 FAIL (MISSED_TRIP etc.). mv_int 157/10/7 (one-ulp boundary FALSE_TRIP, EARLY_RECOVERY, EARLY_TRIP). static_state 164/3/7 in suite order, 1 PASS alone.

### 21. K2: UI page 2 check expression applied to the team descriptors

- Command: `python <k2>/ui_check_replica.py <k2>/desc/team_ok.json <k2>/desc/team_bad.json <k2>/desc/team_broken_hal.json <k2>/desc/team_broken_noentry.json`
- Result: All four: 'sources present: yes, entry found: yes', including the two broken ones.

### 22. K2: Tier B with the shipped example and the correct team copy (SCN-COV-CL-301 on 4S4P, batch adapter)

- Command: `PYTHONPATH=C:/Work/BMS_SILS/bms_sils python -P -m bms_core run-b <k2>/scn/SCN-COV-CL-301-K2-4S4P.yaml --reqset <k2>/snapshot/REQSET-M50T-3S4P-V0.yaml --dut-params <k2>/snapshot/dut_params_v2.json --dut-desc C:/Work/BMS_SILS/bms_sils/dut/dut_v2_example.json (then <k2>/desc/team_ok.json) --out C:/Work/BMS_SILS/bms_sils/runs/_capcheck_k2/B_example (then B_ok) --adapter batch --timeout 900`
- Result: INCONCLUSIVE (exit 3) for both: DUT checks PASS, COV trip tick 49, outcome bound PLANT_UNVALIDATED (S3). 4S4P harness built in 96.4 s, 153.9 s total. B_ok: same 9 checks, CSVs byte-identical, sources_sha256 b49a047e…, coverage 66/89 statements on team_bms_protect.c.

### 23. K2: Tier B header-only change

- Command: `run-b with --dut-desc <k2>/desc/team_hdr.json (B_hdr); modify_hdr.py swaps BMS_DUT_V2_COV/CUV in the header; run-b again (B_hdr_after)`
- Result: B_hdr equals the example; B_hdr_after reuses the harness (harness_built false) and FAILs (MISSED_TRIP, TRACE_MISMATCH). Both records carry sources_sha256 b49a047e….

### 24. K2: Tier B with the defective team copy

- Command: `run-b with --dut-desc <k2>/desc/team_bad.json --out C:/Work/BMS_SILS/bms_sils/runs/_capcheck_k2/B_bad`
- Result: FAIL (exit 1): trip_cov on tick 48, CHK-FALSE-TRIP FAIL, CHK-TRACE-REFMODEL FAIL (73 COV ticks), CHK-PHYS-CUTOFF PASS (cut from 4.9 s).

### 25. K2: Tier B with broken DUTs, the poisoned cache, and a missing source file

- Command: `run-b with --dut-desc <k2>/desc/team_broken_hal.json (B_broken_hal), <k2>/desc/team_broken_noentry.json (B_broken_noentry), then <k2>/desc/team_bad.json again (B_bad_again), and <k2>/desc/team_missing_src.json (B_missing_src)`
- Result: Broken: INCONCLUSIVE (exit 3) CHK-ENGINE SIMULATION_ERROR (CustomCodeLibBuildError C1083; CustomCodeUndefinedFcnFilteredOut). B_bad_again: INCONCLUSIVE Simulink:Engine:NoBlocksInModel in 15.1 s (empty 25,557-byte model and the bad sidecar reused); K2 then backed up and deleted the 4S4P cache. B_missing_src: result.json says 'cannot read …team_bms_protekt.c', Python raises FileNotFoundError (tier_b.py \_sha_files), no run_record.json, exit 1.
