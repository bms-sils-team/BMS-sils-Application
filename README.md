# BMS SILS: requirement-based SIL verification of BMS protection software

Software-in-the-loop platform that verifies host-compiled Pure-C BMS protection
logic (COV/CUV/OCC/OCD, later OT/UT) against an **independent, human-approved
requirement set**, with a Simscape Battery plant identified from public LG
INR21700-M50T measurements. Verdicts are PASS / FAIL / INCONCLUSIVE and every run
leaves a reproducible evidence record (versions, hashes, signals, checks).

**Project focus (decided 2026-11-11): a firmware verification platform.** A virtual
LG M50T battery pack and BMS protection firmware (C code) run in a closed loop on a
PC, and the firmware is verified automatically against requirements.

- What BMS SILS is, what is verified and what is not, the definition of done:
  [`docs/project_focus.md`](docs/project_focus.md)
- How well the platform works, with the evidence behind every number:
  [`docs/performance_validation.md`](docs/performance_validation.md)

> Scope and principles: [`PROJECT_DIRECTION.md`](PROJECT_DIRECTION.md). This is a
> verification platform that applies selected ISO 26262 / Automotive SPICE
> verification principles. It issues no certification or capability-level claims.

## Status (2026-11-06)

| part | state |
|---|---|
| DUT interface v2 (`dut/interface/bms_dut_v2.h`, `docs/dut_interface.md`) | temperature input, 6 channels (COV CUV OCC OCD OT UT), flat arrays; the platform contract |
| DUT examples (`dut/`) | `Core` = unchanged PoC (v1); `examples/protection_v2` = native v2; `adapters/v1_to_v2.c` presents v1 as v2. All three built to DLLs by `tools/build_dut_dll.ps1`, which since 2026-11-06 runs `bms_core/dut_build.py`, the builder team firmware uses (the v1 and v2 DLLs are byte-identical to before; the v1-behind-the-adapter DLL changed hash and gives identical logs on all 174 M50T scenarios) |
| Team firmware as the DUT (`bms_core/dut_build.py`, UI page ②, [`docs/dut_interface.md`](docs/dut_interface.md)) | a folder of `.c` / `.h` files is attached in the UI by path or zip (only `.c` / `.h` copied, unsafe zips refused) or built on the command line (`python -m bms_core.dut_build build / describe / verify`). MSVC x64 is found with vswhere (`BMS_VCVARS64` overrides); every source is compiled with `/W4 /WX /TC /O2 /fp:precise` and the contract header force-included (`/FI dut/interface/bms_dut_v2.h`), so an entry with the wrong signature fails the build, and since builder 1.1.0 (2026-11-09) an interface probe compiles the preprocessed sources without their warning pragmas, so `#pragma warning(disable: 4028)` cannot hide a mismatch; the entry definition and the export are checked; the old DLL and record (and the DLL the folder's previous record names) are deleted before every build; `build_record.json` is always written (status `ok` / `build_failed` / `interface_failed` / `toolchain_missing`, compiler, flags, SHA-256 of every source, header and the DLL). Tier A judges a v2 DLL only with a build record that proves its signature check and unchanged sources (`--allow-unverified-dll` overrides the first) and runs it in a worker process, so a DUT that calls `exit()` / `abort()` or loops ends only that scenario (DUT_RUNTIME). **A DUT build or interface problem is never a FAIL and never a PASS**: every affected scenario is INCONCLUSIVE with DUT_BUILD_FAILED / DUT_INTERFACE / DUT_MISSING_SOURCE / DUT_RECORD_MISMATCH / DUT_RUNTIME, the suite and run records are still written, and the command ends with exit code 3 (FAIL 1, usage error 2). End-to-end check of 2026-11-06 with the capability-check fixtures (`tests/fixtures/team_fw`, outputs in `runs/_p0_e2e/`): the correct team copy builds byte-identical to the example and gets its verdicts on all 174 Tier A scenarios and its checks and byte-identical logs in the closed loop (own keyed harness); the defective copy FAILs exactly the 23 scenarios of the capability check; HAL include, missing entry and wrong signature give 174 INCONCLUSIVE and exit 3 in Tier A and INCONCLUSIVE before MATLAB starts in Tier B; a failed rebuild into the folder of a good build leaves no DLL and no stale PASS |
| Host MCU adapter drafted by a language model (`bms_core/adapter_ai.py`, UI page ②, [`docs/ai_adapter.md`](docs/ai_adapter.md)) | for firmware that does not build on the PC as it is (vendor headers, no contract entry): a model drafts stand-in headers and a bridge to `bms_dut_step_v2`, the platform checks and builds the draft (at most three answers), a person reads the mapping and approves, and every run of that DUT names the adapter. The firmware files are never changed, the model never judges, and no source leaves the PC without consent (`adapter-draft --send-sources`, `adapter-approve --by`). Two backends: the `claude` command line tool that is logged in on this PC, or the Claude API with a key (not yet run against the real API). Checked on 2026-11-16 with the two fixtures that do not build alone: a draft built on the first answer each time; with the adapter 167 PASS / 7 INCONCLUSIVE in Tier A and one closed-loop PASS. Since 2026-11-18 a request can carry the documents of a gauge IC whose register map the platform's virtual gauge does not have (`adapter-draft --doc file[#pages]`, or page ②: a data sheet, a reference manual, a settings export; text or PDF): the draft adds the register front of that IC on top of the virtual gauge, a translation of addresses, bits and units with a table that names the page of the document for every register, and every decision of a gauge stays in the platform's code. Checked with an invented IC in the tests (Tier A, no FAIL) and with two real calls of the model, one of them with 54 pages of a manufacturer's reference manual: a draft built on the first answer each time. Both, approved by the team lead, then ran: 167 PASS / 7 INCONCLUSIVE / 0 FAIL in Tier A and one closed-loop PASS each. On 2026-11-19 a monitor of another manufacturer (Renesas ISL94202) behind firmware with the I2C calls of the Renesas FSP built on the first answer too, with 15 register rows and 15 settings that equal the data sheet; approved and run: 167 PASS / 7 INCONCLUSIVE / 0 FAIL in Tier A with the configuration of the requirement set, one closed-loop PASS, and with the IC's defaults (13 slots unlike the set) FAILs only where the settings differ. A request no longer holds a folder path of this PC. An attached export of the settings of such an IC is read by the draft too: it lists the thresholds and delays it read, slot by slot with the parameter, the conversion and the page (`mapping.gauge_settings`); no adapter file holds one of them, and after the approval code turns them into the DUT configuration (`adapter-settings`, or page ③). Run on 2026-11-18 with a real draft that the team lead approved: 18 slots from the draft, one of them unlike the requirement set, and the suite failed in the 20 scenarios of that requirement and in no other. A second approved draft, for the manufacturer's IC, held two recovery thresholds on the other side of 0 (that IC releases an over-current protection on a current in the other direction); the virtual gauge of that build did not take them and answered every tick with the fail-safe. Since then the settings say such a thing before a run, and the virtual gauge takes such a threshold and recovers as the IC does (the adapters drafted before keep the copy of the gauge of their day). Since 2026-11-27 firmware on a vendor library the platform has a table for (STM32Cube HAL, Infineon cyhal) gets its draft from those tables on this PC, without a model (`adapter-draft --backend rules --board <file>`; docs, "Adapters from the platform's tables"); since 2026-11-28 the tables cover the FDCAN of the STM32G0 and the STM32G4 and sending on a UART, with the platform parts `sim_can` and `sim_serial`, the frames the board sends written as lines of the board logic (`CAN.RX 0x030 every 100 ms while Cmd.HEARTBEAT := ...`), and the frames of the probe in the record of the draft and on page ②; also measured values of the pack in those frames (`CAN.RX 0x100 bytes 0-1 little signed := Pack.Current_A * 100`), bits of the firmware's frames as signals of the board (`DSG_SWITCH := CAN.TX 0x200 byte 0 bit 1`, a switch in series with the FET of the gauge), and the frame table of page ② that a scan of the code fills (docs, "The frame table"); and such a draft hands the platform the values the firmware has, which are what it last read from the gauge over the bus (cell voltages, current, temperature, state of charge; the tap of the platform part `gauge_smbus`, no name of the firmware and no model; docs, "The values the firmware has") |
| Team firmware page in four parts, with a scan by name and a form (`bms_core/adapter_intake.py`, UI page ②, [`docs/ai_adapter.md`](docs/ai_adapter.md), "Use") | the page for MCU firmware has four numbered parts: 1 Structure (Gauge IC + Host MCU or AFE + Host MCU), 2 Host MCU and 3 IC side by side, 4 Check and build. Part 2 names the vendor library from the headers the copy does not hold, says what `main()` calls before and inside its loop, and lists the library functions the firmware calls, sorted by their names into the operations of an adapter (bus read, pin write, time ...), without a language model; a name no rule places is listed as not sorted. Part 3 is a short form (bus address, where the FET states are read, the command that turns every FET off, who runs the six protections) whose filled fields go into the draft request as lines of the requester notes. The scan proposes and proves nothing, CAN is not modelled, and the draft is still written by the model and approved by a person (`tests/python/test_adapter_intake.py`, `tests/python/test_app_adapter_page.py`, 2026-11-24) |
| The flow of one cycle in the UI (`app/streamlit_app.py`, pages ① to ⑤; 2026-11-24) | three changes for a person who works through the pages. **A draft that runs beside the page** (page ②): "Draft an adapter" no longer holds the page behind a spinner; the tab shows the step the draft is in (the lines the command line prints, an attempt as "attempt k of n", an attempt that was not accepted with its reason), the time since the start and since the step began, and no percentage, because how long the model takes is not known; other pages can be used meanwhile, no second draft of the same copy can be started, and the runs of a build approved before are blocked from the moment the new draft starts. **The settings of one cycle are kept**: what is typed and chosen on pages ① to ⑤ is still there after another page was shown (every text, number, choice and tick widget with a key; the comment "the settings of one cycle are kept" in the app says how and why it works). Buttons, uploads and table editors are left alone, and a page says in one line when an uploaded file has to be chosen again. A new session starts with the defaults, and a run that is queued without a change gets what it got before. **Page ⑤ before a run**: above the button that queues, a list of what the closed-loop queue will run (the pack with the state of charge it starts with, the DUT and whether it is built, the engine, every selected closed-loop scenario with its length, a run until Stop named as such), plain notes for what follows from the page itself (more than one scenario, a run until Stop, a DUT that is not built), and a button next to every scenario that takes it out of the selection. Tests: `tests/python/test_app_draft_progress.py`, `tests/python/test_app_kept_settings.py`, `tests/python/test_app_run_before.py` |
| Settings of a gauge IC (`bms_core/gauge_gg.py`, UI page ③, [`docs/gauge_settings.md`](docs/gauge_settings.md)) | the data flash export of a gauge IC (`.gg.csv`) is read by code, without a model: its main protection settings (COV, CUV, OCC, OCD, OT, UT with their delays; 20 of the 24 slots) become the DUT configuration of the virtual gauge, and the slots that differ from the requirement set, and settings that contradict themselves, are listed before any run (`gauge-config`). Test file `dut/data_flash/m50t_3s4p_test.gg.csv`, written by hand with the settings of the demo pack: mapped, it equals `dut/dut_params_v2.json` slot by slot. Since 2026-11-17 the rest of the data flash that the virtual gauge has (33 values: flags, charge termination, permanent failures, shutdown times, cell count, capacity) sets the gauge of a build through one written source file, and an approved adapter that builds with the virtual gauge is built again with it, with the adapter and its approval unchanged (`adapter-gauge`, or "Use these settings" on page ③, which also keeps the files that were used for a later session). Closed-loop check of 2026-11-17: the shipped example with a data flash that enables a permanent failure opens both FETs on the tick the file sets, and passes with the gauge of the header. The table of the reader is that of one IC family; the settings of another gauge IC come from an adapter draft that read its export and that a person approved, and code puts them into the slots (`bms_core.gauge_gg.drafted_settings`, since 2026-11-18) |
| Cell layout and heat model of the pack (`bms_core/pack_thermal.py`, `engine/+bms_engine`, UI pages ① and ⑥, [`docs/pack_thermal.md`](docs/pack_thermal.md)) | the layout of the cells by numbers (square or hexagonal, gap) with a picture; an optional heat model (`pack.thermal` of a closed-loop scenario): one thermal mass per cell, a resistance to the air from a layout exposure model, heat paths between neighbours in a group and between groups; the firmware can get the hottest or the coldest cell as its temperature. The cell tables do not depend on temperature, so voltages and currents are unchanged (largest difference 1e-14), and a job without the key gets the harness it got before. The heat numbers are an assumption of this project and were not compared with a measured pack. `engine/tests/test_pack_thermal.m`: heat balance 1.0000; closed-loop trial of 2026-11-16: a 3S4P pack heats itself to the OT threshold, the example firmware cuts both FETs on the 50th tick (PASS), the older firmware without a temperature channel does not (FAIL). Since 2026-11-19 page ① also reads a layout file of the pack repository's drag-and-drop layout editor (contract bms-sils/layout/1, `bms_core/pack_host.py`) and its thermal network file (a draft format), checks both and draws the cells at the positions of the file, coloured by the network's steady state. Since 2026-11-20 a closed-loop run can take the numbers of that network (heat model `network`: one resistance per pair of cells of the file and an optional base plate, one Simscape component, `engine/tests/test_heat_paths.m`), and temperature sensors on cells of the user's choice (the firmware gets the hottest for over-temperature and the coldest for under-temperature) and air that changes during a run (hot air: a judged OT trip, then cool air: its recovery) |
| Load settings, a run until Stop and the picture of the closed loop (`bms_core/scenarios.py`, `engine/+bms_engine/run_job.m`, `bms_core/adapters/live.py`, `bms_core/report/circuit.py`, UI pages ④ ⑤ ⑥, [`docs/live_run.md`](docs/live_run.md)) | page ④ makes a closed-loop scenario from the current a load or a charger asks of the pack (constant, step, square, sine) and verifies the trip requirements that apply to it; page ⑤ runs a closed-loop scenario in pieces, shows the closed loop as a circuit with its values while it runs, and Stop ends the run with everything up to there recorded and judged; page ⑥ shows a finished run at a moment of a slider. The logs of a run in pieces are byte for byte those of the same job in one call, and a run that Stop ended is the run of the same scenario with its stop time there (`engine/tests/test_live_run.m`, 2026-11-16). The picture is run information, never a check |
| The state of the FETs when a run starts (`bms_core/oracle/reference_model.py`, `bms_core/oracle/applicability.py`, `engine/+bms_engine/run_job.m`, UI page ①, [`docs/start_state.md`](docs/start_state.md)) | a run declares whether its pack is connected from the first tick (`on`, the default) or starts with both FETs off and connects by itself within a deadline (`off`, `startup_s`). With `off` an enable that is still off is not held against the firmware before it has connected, at most until the deadline; CHK-STARTUP-CONNECT judges the deadline, and every tick after the connection is judged as before. In the closed loop no current flows before the firmware has connected; a Tier A run begins every scenario with a lead-in of nominal input as long as the deadline. A run that declares nothing is judged and recorded as before (`tests/python/test_start_state.py`, `engine/tests/test_initial_fets.m`, 2026-11-17) |
| Responses of the pack to a command or a pack condition (`bms_core/oracle/responses.py`, UI page ③, [`docs/pack_responses.md`](docs/pack_responses.md)) | a run declares how its pack answers a command from outside (a shutdown request, a charger) or a condition of its own (a DUT input beyond a threshold for a time), as rules "when this happens, these FETs are in this state within this time". The rules are written for what the pack shows from outside, so one form holds for gauge ICs whose shutdown has other thresholds and times. A command a rule names no longer ends the judged part of a run; CHK-PACK-RESPONSE judges each answer; after the answer of a rule that shuts the pack down only the enables are judged. Declared on page ③, with `--responses FILE`, or as `pack.responses` of a closed-loop scenario; a run that declares no rule is judged and recorded as before (`tests/python/test_pack_responses.py`, 2026-11-18) |
| Body diode limit of a back-to-back FET pair (`bms_core/oracle/body_diode.py`, UI page ①, [`docs/body_diode_check.md`](docs/body_diode_check.md)) | a closed-loop run declares that its charge and discharge FET are back to back and what a body diode takes (forward voltage, largest power, the time the power may be above it: the person's numbers from the data sheet of the FET). CHK-BODY-DIODE then says whether a current passed the body diode of a FET that was off while the other one was on, for how long, and whether forward voltage times current stayed within the limit. The pack model has no diode: the check gives the current and the time, not a temperature. Declared on page ① or as `pack.body_diode` of a closed-loop scenario; a run that declares nothing is judged and recorded as before (`tests/python/test_body_diode.py`, 2026-11-24) |
| Charge current that the open charge FET refuses (`bms_core/oracle/refused_charge.py`, UI page ①, [`docs/refused_charge_check.md`](docs/refused_charge_check.md)) | a closed-loop run declares that the source of its charge current does not stop by itself (a load that regenerates), with the capacitance at the pack terminals and the voltage the open charge FET takes between drain and source (the person's numbers). CHK-REFUSED-CHARGE then says whether the scenario asked to charge while the charge FET was off, for how long, and how soon the refused current would raise the terminals by that voltage. The pack model has no bus: the check is an estimate of the case in which nothing else takes the current, and it says whether and how soon, not how high. Declared on page ① or as `pack.regeneration` of a closed-loop scenario; a run that declares nothing is judged and recorded as before (`tests/python/test_refused_charge.py`, 2026-11-24) |
| A charger with a voltage setting, CC-CV (`bms_core/pyengine/charger.py`, `bms_core/scenarios.py`, [`docs/charger_model.md`](docs/charger_model.md)) | a closed-loop scenario declares a charger (`stimulus.charger`: the voltage per series group, optionally a cut-off current). The charge part of the requested current is then the current setting of a charger that goes from constant current to constant voltage, decided once per tick from the states of the pack; the discharge part stays a current source. Only the Python engine models it, and the MATLAB engine is not started for such a job. `charge_scenario` makes such a scenario from settings; `load_scenario(..., regeneration_within_load=True)` refuses a load that gives back more current than it draws. Nothing judges the charger: it is recorded with the conditions of the run and in `result.json` |
| Recovery advice and body diode use of a run (`bms_core/oracle/recovery_advice.py`, `bms_core/recovery.py`, UI page ⑥, [`docs/recovery_advice.md`](docs/recovery_advice.md)) | information for a person who chooses a recovery level or a FET, not a check: a judged closed-loop run folder gets `recovery_advice.json` when it has something to say. For a verified voltage protection (COV, CUV) that tripped it says whether the channel recovered, how far the signal stayed short of the recovery level, the current that passed the body diode of the FET the protection holds off (with a declared diode its power and heat), when the channel would have recovered with another level (read from the run, exact up to that recovery; the tick of the platform's reference model), and what the signal returned to by itself after the trip cut a current. For every run it says which body diode carried a current, for how long and how much, also without a declared diode. `run-b` prints the lines, the report shows them under the run, and page ⑥ shows a card and can run the scenario again with one recovery level changed (a trial copy of the requirement set and one slot of the DUT configuration; no file is changed). A level that was tried can then be made the level of the session: the session runs with a copy of its requirement set under `runs/ui/session/` and with that slot of its DUT configuration, the sidebar and page ③ say so, and page ③ goes back. No check id, no verdict, and the run record keeps its keys. |
| M50T conformance | `REQSET-M50T-3S4P-V0` at 25 °C / Np=4: 174 generated scenarios, native v2 DUT **0 FAIL** (7 designed INCONCLUSIVE); v1 DUT behind the adapter fails exactly the OT/UT requirements (38) |
| Requirement sets (`requirements/`) | `REQSET-M50T-3S4P-V0` (M50T datasheet-derived incl. OT/UT, all `assumed`) and `REQSET-POC-ILLUSTRATIVE` (PoC regression values) |
| Oracle (`bms_core/oracle`) | event checks + requirement-derived reference-model trace; reads **no** DUT configuration. A sample inside the threshold tolerance band of a requirement decides nothing: a trip whose condition qualifies only inside the band is not judged (ONSET_AMBIGUOUS), and since 2026-11-28 neither is a recovery whose condition does (RECOVERY_AMBIGUOUS; it was a FAIL with EARLY_RECOVERY before; [`docs/architecture.md`](docs/architecture.md), "Verdict semantics") |
| Tier A harness (`bms_core/harness_a`) | ctypes driver for the DUT DLL through the entry the Simulink C Caller calls (`bms_dut_step_v2` for a v2 DUT; `bms_protection_caller_step` for the v1 example, whose struct entry is selectable with `--entry step`), ~3 ms per 100-tick scenario (2.7 ms measured on 2026-11-03 over the 174 M50T scenarios; about 4 ms per scenario with the oracle). The DUT is checked before the first scenario (`bms_core/evidence/suite.py` `open_dut`): a build record next to the DLL must describe the loaded bytes and unchanged sources, a v2 DLL needs a record that proves its signature check, a v2 configuration needs the exported `bms_dut_step_v2` (no fallback to the v1 entry), and the DLL is loaded from a copy named by its SHA-256 (the build folder is never locked, a rebuilt DLL is really reloaded) in a worker process (`bms_core/harness_a/worker.py`: a scenario whose call ends the worker or exceeds 5 s + 1 ms per tick is INCONCLUSIVE DUT_RUNTIME, the next one gets a new worker) |
| Scenario generator (`bms_core/generator.py`) | THR / TIM / REC / CYCLE / INT / SENS / COMB / FS families; snapshots per requirement set in `scenarios/generated/<reqset id>/` (118 illustrative, 174 M50T) |
| Suite + evidence (`bms_core/evidence`) | `suite_result.json` + `.jsonl` per run, traceability REQ x SCN **per requirement** (`trace.py`: a requirement's verdict in a scenario comes from the checks whose `req_id` names it, so a trip requirement whose trip checks pass is PASS even where the same scenario's outcome bound is INCONCLUSIVE; a verified requirement no check names counts as not assessed; a FAIL check that names no verified requirement, or a scenario FAIL without any FAIL check, is a FAIL of every requirement the scenario verifies, so a scenario FAIL always shows), mutation kill matrix |
| Mutation testing (`tools/mutants`) | 14 seeded defects, **14/14 killed** by the generated suite (`reports/kill_matrix.md`) |
| CLI (`python -m bms_core`) | `dut-config` (requirement set -> DUT config), `generate`, `run` (one scenario -> run record), `suite` (folder -> verdict JSONL), `mutants` (kill matrix), `replay` (existing log -> verdict), `run-b` / `suite-b` (closed loop), `healthcheck` (demo pre-flight), `long-run` (since 2026-11-14: hours or days of simulated time in the host runner with the firmware executed in every tick, a quasi-static pack, a sparse log and an event list; not judged, exit code 3 when a DUT problem ended the run; [`docs/long_run.md`](docs/long_run.md)). Exit codes of the judging commands: 0 finished without a FAIL, 1 at least one FAIL, 2 usage error, 3 DUT problem (build, interface, record, or a DUT that ended its worker or did not return; a FAIL wins over 3); `mutants`: 1 a judged mutant survived, else 3 a mutant's DLL could not be judged (not run, left out of the kill rate); `run` / `suite` take `--ns / --np / --temperature`, the pack a Tier A run stands for, for the applicability guard; `run` / `suite` / `mutants` take `--allow-unverified-dll` |
| Tier B closed loop (`engine/+bms_engine`) | Ns x Np Simscape harness, one per DUT (`engine/harness/bms_harness_<ns>s<np>p_<DUT key>.slx` with its `.json` sidecar; the key hashes the entry, the source paths and file hashes and the include folders; harness builder 0.4.0 builds in a private folder and moves the model into the cache only after the whole build succeeded, so a failed team build leaves the cache unchanged and no team build touches the example's harness; at most 8 keyed harnesses are kept, `BMS_HARNESS_CACHE_LIMIT`; the unkeyed `bms_harness_<ns>s<np>p.*` files of earlier builders are no longer used) (Detailed cells with two RC pairs and the one-state OCV hysteresis, `RCPairs = "rc2"`, `HysteresisModel = "oneStateModel"`, library `bms_pack_<np>p_rc2h`; per-cell deviation of capacity, R0, OCV, RC resistances (`rc_pct`) and RC time constants (`tau_pct`) + SOC + initial hysteresis state, sensor-fault injector, bidirectional FET with 1-tick actuator delay, v2 C Caller), `run_job` -> `signals.csv` / `plant.csv` / `result.json` (with the harness used, the DUT's per-file source and header hashes, and for a failed run an `error_class`: `dut_build_failed`, `dut_interface`, `dut_missing_source` or `engine_error`, with an English `error_reason`); before MATLAB starts, `run-b` / `suite-b` check that every DUT file exists, that the entry is `bms_dut_step_v2`, that the sources pass the Tier A build rules and that the host build returns from a short smoke run in a worker process (`bms_core/tier_b.py` `preflight_dut`; without MSVC team firmware is INCONCLUSIVE DUT_BUILD_FAILED because its signature cannot be verified); a job holds a lock file next to its harness so no MATLAB session's cache bound removes it while it runs; `python -m bms_core run-b` judges it (tick checks, reference trace, physical cutoff/resume, outcome bounds). Stages without a second RC pair or without hysteresis get negligible placeholders (R = 1e-7 Ohm, tau 1 s; hysteresis 0 V). The harness sets `ZeroCrossControl = DisableAll` (with the hysteresis model the default zero-crossing detection chatters at rest and stops the run; every run prints a Simscape warning about it), and `run_job` rejects a nonzero instantaneous hysteresis voltage with Np > 1 (`bms_engine:runJob:instantaneousHysteresis`: R2026a cannot initialise it in a parallel group). The cell parameters come from the shipped stage **S5** (`engine/plant/shipped_stage.json` -> `engine/plant/m50t_s5.json`: OCV + R0(SOC) + 2 RC pairs (SOC), 4.8600 Ah, no hysteresis). Plant check `engine/tests/test_plant_rc_consistency.m` on the shipped stage (3S4P, 660 s incl. 300 s WLTP): logged group voltage vs `ecm_simulate` max 0.0004 mV, RMSE 0.0002 mV (limit 3 mV) while the RC branches contribute up to 44.0 mV (`runs/plant_rc_consistency/consistency.json`, plant file SHA-256 2c56cb6a..., rerun 2026-11-06 on the plant files of the 2026-11-03 regeneration). `engine/tests/test_ecm_simscape_equivalence.m` (5 cases on the 3S4P harness, 1080 s incl. 300 s WLTP: 1 or 2 RC pairs, with and without hysteresis, with RC/tau deviations): worst max 0.0015 mV (limit 1 mV) while the second pair contributes up to 61.7 mV, the hysteresis up to 23.7 mV and the deviations up to 32.0 mV; the instantaneous-hysteresis rejection is checked too (`runs/ecm_simscape_equivalence/`, rerun 2026-11-06). Both use identical cells per group; `engine/tests/test_parallel_group_equivalence.m` checks the parallel split itself: a heterogeneous 3S4P group on S6 (per-cell SOC 0.12..0.62, initial hysteresis state -1..+1 and all five deviations, capacity -5..+5 %, 600 s of -1C / +0.5C / -2C steps and rests) against an independent group solver that reads its tables from the plant JSON itself (the test asserts that the tables `bms_engine.m50t_cell_params` hands to the plant equal them, so a loader defect cannot hide on both sides), max 0.0003 mV (limit 1 mV) while an equal current split would be off by 67.92 mV, a model without the hysteresis by 20.71 mV and a model without any one of the five deviation types by 1.33..2.70 mV, each asserted above the limit (`runs/parallel_group_equivalence/summary.json`, rerun 2026-11-06 with the same numbers as the run of 2026-11-03). These three plant checks and `engine/tests/smoke_tier_b.m` ran again on 2026-11-06 with harness builder 0.4.0 (keyed harness) and gave the same numbers, and `engine/tests/test_harness_cache_integrity.m` passed (`runs/_p0_e2e/matlab_tests/`; again on 2026-11-09 with the harness lock files, 196.6 s, next to the new `engine/tests/test_harness_cache_lock.m`, 116.7 s, `runs/harness_cache_lock/summary.json`). `result.json` also carries run information that is never a verdict: `warnings` (a JSON array) and `pack_initial_hysteresis_state_ignored` when a job sets an initial hysteresis state on a stage without hysteresis; the report, the app and `run-b` show them |
| Closed-loop scenario generator (`bms_core/generator_b.py`, v0.3.2) | 10 scenarios per requirement set, designed on the plant stage (default: the shipped stage of `engine/plant/shipped_stage.json`, today S5; `--cell-stage` overrides): COV charge / Ns x Np spread (capacity, R0, RC and tau spread from `engine/plant/m50t_spread.json`) / CUV discharge / OCC + OCD step cycles / OT + UT sensor ramps / plant-validity demo, plus two outcome scenarios (`SCN-CL-COV-SAFE-01`, `SCN-CL-CUV-SAFE-01`, `expect: bound_holds`), plus the **positive control** of the plant validity gate when a validated bin admits an OCD (else OCC) trip, as on S5: `SCN-CL-OCD-VALIDITY-INSIDE-01` verifies the same OCD trip requirement as the OCD step plus the CUV outcome bound with the whole run inside the validated bin (on S5 every group starts at SOC 0.35 in [0.3, 0.4) and the request is -27.5 A = 1.05 x the OCD threshold = -1.415 C per cell), so its outcome bound is judged, while the validity demo's bound outside the map is INCONCLUSIVE; with an empty map (S3) no control is generated and `generate-b` prints why. Initial SOCs are solved from the stage's OCV + R0 so the condition holds at t = 0; on a stage with the one-state OCV hysteresis (S6) each design uses the hysteresis branch of its current (OCV + Mmax(SOC) when charging, OCV - Mmax(SOC) when discharging) and starts every cell on it (`pack.initial_hysteresis_state` +1 / -1, written only on such a stage), so `generate-b --cell-stage` works on every stage S0..S6. The COV / CUV designs never draw more than the current trip of their direction allows (OCC / OCD less twice its Tier B tolerance), since that trip would cut the current before the voltage condition held and the reference trace would fail a correct DUT; a channel whose condition no SOC reaches at t = 0 below it is left out and the generator log says why. On S6 that is the CUV channel (OCV - Mmax - R0 * abs(I) reaches 2.49 V only at 2C, the OCD trip is at 1.34C per cell), so S6 gets 9 scenarios; run in the closed loop on 2026-11-06 into a scratch folder (kept in `evidence/2026-11-06/closed_loop/s6_check_2026-11-06/`) they gave 7 PASS, 2 INCONCLUSIVE (both predicted by their notes), 0 FAIL, each starting at its design voltage. S0..S5 are designed as before. The outcome scenarios search rates and starting SOCs that keep every group in validated bins of the stage's map and say in their notes when none exists. Each scenario's notes predict its envelope status; on S5 all 11 predictions (10 outside, the positive control inside) matched the runs of `runs/SUITE-B-20261103-164352` (`generate-b`, `suite-b`) |
| Requirement applicability (`bms_core/oracle/applicability.py`) | before a verified requirement is judged, its `applicability` (tiers, ns, np, temperature, requested current, initial SOC) is compared with what the run declares (Tier B: the job's pack and the current levels in force until the end of the run; Tier A: `--ns / --np / --temperature`, not checked when not declared); a requirement that does not apply gets one CHK-APPLICABILITY INCONCLUSIVE NOT_APPLICABLE and none of its checks, and one whose current range a later level of the request leaves is judged on the run before that level only (`judged_until_s`), so the 4P OCD requirement is no longer reported PASS on other Np (2S3P run in `runs/_p0_e2e/tierB`; the K1 runs 1S1P / 2S3P / 4S2P / 16S8P re-judge NOT_APPLICABLE, the 14 3S4P runs re-judge byte-identically) |
| Plant validity gate (`bms_core/oracle/plant_validity.py`, `docs/architecture.md`) | the envelope gates **only plant-dependent checks**, i.e. the outcome bounds (`kind: outcome`, e.g. max group voltage <= 4.25 V on the plant log). Outside the envelope each CHK-OUTCOME-BOUND becomes INCONCLUSIVE (PLANT_OUT_OF_VALIDITY, measured value kept as evidence) and one CHK-PLANT-VALIDITY is INCONCLUSIVE; inside, CHK-PLANT-VALIDITY is PASS and the bound is judged (the positive control `SCN-CL-OCD-VALIDITY-INSIDE-01` exercises this path). Trip / recovery timing, FET, fault mask, fail-safe, reference trace and physical cutoff/resume are judged on the logged DUT inputs and never gated. A run without outcome requirements gets no CHK-PLANT-VALIDITY; its envelope status is recorded as run information (`results.plant_envelope`, report column, limitations line). The envelope is the stage's strict validity map (rule "strict-per-bin v2"): a plant sample is inside only when its Coulomb-counted cell SOC lies in a validated SOC bin and its per-cell C-rate in that bin's range; an empty map gives PLANT_UNVALIDATED, and every run outside the map records its first violating sample (time, group, SOC, C-rate, reason). The per-cell SOC and C-rate are the equal split of the pack current (`plant.csv` logs no cell current), exact only for identical cells: a run whose parallel cells start at different SOCs or differ in OCV is never shown inside (currents circulate between them; status `unknown`, PLANT_UNVALIDATED), and with only capacity / R0 / RC / tau deviations the status is kept with an "approximate (unequal cells)" note |
| Closed loop on S5 (rerun 2026-11-03 on the plant files of the 2026-11-03 regeneration and generator 0.3.2, `runs/SUITE-B-20261103-164352`) | 14 scenarios (11 generated on the shipped stage S5 + examples 301/302/303, which pin S3), engine adapter: **8 PASS, 6 INCONCLUSIVE, 0 FAIL**; every `result.json` records the SHA-256 of the committed plant file of its stage (S5 2c56cb6a..., S3 fadfb07a...). S5 validates one SOC bin, [0.3, 0.4) at -1.498..+0.509 C; only the positive control runs there, every other generated run is outside the map from its first sample (the trip verdicts do not depend on it). PASS: the 7 generated trip scenarios (COV charge and Ns x Np spread, COV trip on tick 49; CUV discharge, tick 49; OCC and OCD steps, trip on tick 19, cutoff and resume; OT and UT ramps, tick 109) and the positive control `SCN-CL-OCD-VALIDITY-INSIDE-01` (`RUN-20261103-0009`: OCD trip tick 19, recovery tick 29, cutoff and resume; the whole run inside the map, SOC 0.347..0.350 at -1.415..0 C per cell, so CHK-PLANT-VALIDITY is PASS and the CUV outcome bound is judged: PASS, lowest group voltage 3.4154 V >= 2.0 V (far from the 2.0 V bound: this shows the gate's inside path, not margin at the voltage limit; the report labels the run as the positive control and says so in its limitations)). INCONCLUSIVE, all designed or predicted by the scenario notes: `SCN-CL-COV-SAFE-01` (PLANT_OUT_OF_VALIDITY, first sample outside at t = 0: SOC 0.976 at +0.30 C is in no validated bin; plant log alone 4.2131 V <= 4.25 V), `SCN-CL-CUV-SAFE-01` (PLANT_OUT_OF_VALIDITY, SOC 0.005 at -0.90 C; plant log 2.4286 V >= 2.0 V), `SCN-CL-OCC-VALIDITY-DEMO-01` (by design: SOC 0.500 at +1.00 C; OCC trip tick 19, recovery tick 29, cutoff and resume PASS; plant log 3.855 V). The three examples pin S3, whose strict map is empty, so their outcome bounds are PLANT_UNVALIDATED while every DUT-behaviour check passes: `SCN-COV-CL-301` (v1.0.1, COV trip tick 49, current zero from 5.0 s; plant log 4.2187 V at +0.41C), `SCN-OCD-CL-302` (v1.0.1, OCD trip tick 19, cutoff and resume; plant log 3.5968 V at -1.54C), `SCN-COV-CL-303` (v1.1.2, 29.9 s, max-group sensor frozen at 4.1929 V from 2.0 s: no trip and no fail-safe; the real top group crosses 4.20 V at 10.15 s and reaches 4.2145 V, the real min group stays below the frozen value, 4.1866 V at 29.9 s, 6.3 mV margin). Rerun on 2026-11-06 after the P0 changes (DUT builder, failure semantics, applicability guard, keyed harness builder 0.4.0): `runs/SUITE-B-20261106-191029` (runs `RUN-20261106-0001..0014`, engine adapter, 175.3 s of `run_job` time with the cached harness) gives the same verdicts and checks, byte-identical `signals.csv` and `plant.csv`, the same plant envelopes, coverage and traceability as `SUITE-B-20261103-164352`; only the harness file name differs (`bms_harness_3s4p_01d36beb`; comparison in `runs/_p0_e2e/closed_loop_regression/comparison.json`). All 14 scenarios of 2026-11-03 gave the same verdicts and checks and byte-identical `signals.csv` and `plant.csv` as in the previous suite `SUITE-B-20261102-182412` (2026-11-02); only the scenario hashes (generator 0.3.2 in the 11 generated ones, notes of 301 / 302 / 303, now v1.0.1 / v1.0.1 / v1.1.2) and the plant-file hashes (a regeneration that changed metadata only) changed, and the envelope of the Ns x Np spread run now carries the "approximate (unequal cells)" note. Coverage union of `bms_protection_v2.c` over the 14 runs: statement 70/89, decision 42/56, condition 64/98, MC/DC 8/43 (the positive control covers what the OCD step covers); it is lower than the S3 v1 suite (81/47/66/10) because 303 no longer reaches the fail-safe path (statement 57 against 77 in the old 303 run); the 12 other runs shared with that suite cover the same as before. The runs are `runs/RUN-20261103-0001..0014` (examples 301 / 302 / 303: 0012 / 0013 / 0014). Run ids are not reused any more: a new id is one more than the highest number of its day in `runs/` and `runs/_obsolete*/`, and its folder is created exclusively (`bms_core/run_ids.py`); before 2026-11-03 the number counted the day's folders in `runs/`, so `RUN-20261102-<n>` names a different run in each of the obsolete folders below. The previous suite `SUITE-B-20261102-182412` (generator 0.3.1, 8 PASS, 6 INCONCLUSIVE, S5 e0a81648..., S3 2ae497bc...) and its runs `RUN-20261102-0001..0014` are in `runs/_obsolete_prefix2_2026-11-02/`; the S5 suite before it, `SUITE-B-20261102-103443` (generator 0.3.0, 7 PASS, 6 INCONCLUSIVE, recorded with the plant files from before the canonical regeneration: S5 b9dc865b..., S3 b064e645..., same simulated numbers), its runs `RUN-20261102-0001..0013` and its console logs are in `runs/_obsolete_S5_prefix_2026-11-02/`; the S3 v1 runs and `SUITE-B-20261102-062357` (9 PASS, 4 INCONCLUSIVE under the lenient union box) are in `runs/_obsolete_S3v1_2026-11-02/`; the S3 suite stopped on an adapter error, `SUITE-B-20261102-022040` (no `suite_result.json`), with its runs `RUN-20261102-0001..0006` and its console log, is in `runs/_obsolete_S3_adapter_error_2026-11-02/`; earlier S0 runs are in `runs/_obsolete_S0_2026-11-02/` |
| Plant identification (`engine/+bms_engine/+ident`) | ECM simulate, OCV from C/10, R0 from GITT drops, RC from relaxation, second RC pair from the whole 1 h rest (`fit_pulses`, tau2 > 3 tau1), one-state OCV hysteresis (`fit_hysteresis`, Simscape `oneStateModel`, instantaneous term 0), validation on several hold-outs (RMSE / max / capacity, plus per-SOC-bin metrics in `validate_ecm`), incremental study S0..S6 with stage table, per-hold-out table, per-bin table and overlays, strict validity maps (`derive_validity_map`) and the shipped-stage decision (`select_shipped_stage`); self-validated on a synthetic cell (`engine/tests/test_ident_synthetic.m`, parts A-D incl. two RC pairs and hysteresis) |
| Data loaders (`engine/+bms_engine/+data`) | Imperial M50T RPT records (Zenodo 7235858: `imperial_rpt`, GITT pulse segmentation, CC-CV charge segment, BoL cell list; Expt 4 of Zenodo 10637534: `imperial_rpt("expt4", ...)`, `imperial_expt4_drive` drive-cycle / charge segments from `.mpr` files converted by `tools/convert_mpr.py` (galvani 0.5.0)) with column mapping by header name, SHA-256 and citation in every record; cross-check loaders `chen2020` (LG M50, Maccor export) and `ctu2025` (LG M50LT); Oxford Brookes laboratory records `oxford2026` (Zenodo 23627601, 3 cells x 5 dynamic profiles; `tools/get_data.py` extracts the `lg_m50` members next to the archive by the rule of `oxford2026_extract`, and the identification study and the tests read them with `Extract = false`, so they never write into the data folder: a missing member stops them with a pointer to `tools/get_data.py`) with the rule-4 cell-type decision `oxford2026_cell_type`; `tools/verify_data.py` checks the data folder against `docs/data_manifest.yaml` (all 23 entries present and hashed, exit 0, on 2026-11-02). Tests `engine/tests/test_data_imperial.m`, `test_data_expt4.m`, `test_data_crosscheck.m` |
| Identification on real data (`docs/identification_m50t.md`, "Model v2 (2026-11-02)") | Imperial Expt 5 cell D, RPT0: C/10 capacity **4.8600 Ah**; SOC breakpoints refined below SOC 0.2 (25 points), RC values held flat below the lowest relaxation SOC (S3 R1 at SOC 0: 63.5 mOhm, was 191.7 extrapolated). 27 hold-outs: H1..H12 (Imperial Expt 5 RPTs and Expt 4 drive cycles / charges) and H13..H27 (Oxford Brookes, 3 cells x 5 profiles). Rule 4 counts only cell 0036 (H13..H17) as M50T; cells 0047 / 0048 (H18..H27) are reported as `cell_type_uncertain`. Core RMSE / max on the primary hold-out H1 (5-pulse GITT): S3 **14.37 / 30.71 mV** (pass), S5 19.18 / 47.11 mV (pass), S6 15.66 / 52.03 mV (fails on max). Passes per stage: S3 14 records (H1, H5-H7, H9, H18, H19, H21-H27), S5 5 (H1, H2, H6, H7, H9), S6 6 (H4, H6, H7, H9, H10, H25), S4 5, S2 2, S0/S1 none; H11/H12 (WLTP to 2.5 V) and H13..H17 fail every stage. **Strict validity maps** (rule "strict-per-bin v2", per SOC bin of 0.1: every counted hold-out with >= 60 s there must meet RMSE <= 20 mV and max <= 50 mV): S0..S4 validate no bin; S5 validates SOC [0.3, 0.4) at -1.4979..+0.5088 C; S6 [0.2, 0.3) at -1.4973..+0.5094 C (both on the same 10 counted hold-outs; the C-rate extremes come from cell 0036). **Shipped stage S5** by rule 3 (coverage S5 0.20066968 against S6 0.20066873; `engine/plant/shipped_stage.json`). S5 rests on the rule-4 decision to count Oxford cell 0036: with no Oxford cell counted S6 would ship with 3 validated bins (SOC 0.2..0.5, coverage 0.5405), with all three counted no stage would validate a bin; the decision was fixed before any model result and is kept (`rule4_sensitivity` in `shipped_stage.json`, report section 1c). S5 at 50 % SOC: R0 26.30 mOhm, R1 15.03 mOhm, tau1 64.6 s, R2 8.98 mOhm, tau2 631 s. S6 adds the one-state hysteresis (rate 44.53, Mmax 18.7 mV at SOC 0.5, initial state +1). Plant files contract v2 `engine/plant/m50t_s1..s6.json`, each citing the four data sets in full in `source`. The plant files are deterministic: no wall-clock time and no machine path; `identified_from` records the generator, study folder, options, the data set DOIs by role (`dataset_doi` the fitting set, `holdout_dataset_dois` the other sets that give hold-outs, `reference_dataset_dois` the rule-4 reference, which gives none), the SHA-256 of the 35 study inputs and the rule-4 decision (not the code version or the MATLAB release: the commit that holds the files identifies those), and `engine/tests/test_ident_m50t_real.m` regenerates them into a temporary folder and checks all 8 files in `engine/plant` byte for byte against the committed ones (last PASS 2026-11-03, `runs/ident_m50t_cellD/logs/test_ident_m50t_real_final_2026-11-03.log`). Outputs `runs/ident_m50t_cellD/` (canonical regeneration of 2026-11-03: `study.json` created 2026-11-03T06:18:42Z, every number equal to the regeneration of 2026-11-02; console logs of both in `logs/`; pre-v2 reference in `before_v2_2026-11-02/`). Data: Kirkaldy et al., Zenodo 10.5281/zenodo.7235858 and 10.5281/zenodo.10637534; Mori et al., Zenodo 10.5281/zenodo.23627601; Chen et al., Zenodo 10.5281/zenodo.4032561 (rule-4 reference only); all CC BY 4.0 (full citations in `docs/references.md`) |
| Cell-to-cell spread (`runs/ident_m50t_spread/`, `engine/plant/m50t_spread.json`) | 25 Imperial BoL cells (8 Expt 5 + 9 Expt 1 + 8 Expt 4): capacity 4.8588 Ah mean, std 0.39 %; R0 at 50 % SOC 26.27 mOhm, std 1.58 %; R1 16.08 mOhm (2.86 %), tau1 78.6 s (2.75 %); with two RC pairs per cell R1 2.35 %, R2 2.76 %, tau1 2.66 %, tau2 1.99 %, giving `rc_pct_std` 2.356 (spread of R1+R2) and `tau_pct_std` 2.076 (R-weighted tau). Capacity within 0.0005 % and R0 within 0.22 % of Imperial's extracted values on every cell; the closed-loop generator reads the spread file for the per-cell capacity, R0, RC and tau deviation inputs |
| MATLAB adapters (`bms_core/adapters`) | `batch` (matlab -batch, cancellable, process tree ended on timeout) and `engine` (MATLAB Engine for Python: shared session `BMS_SILS` or a private one; `run_job` is called with `nargout=0` and the result read from `result.json`, because the engine cannot return the struct array of the plant validity evidence); measured on the rerun of 2026-11-03 (`runs/SUITE-B-20261103-164352`) with a cached harness (`harness_built` false): first job 56.9 s, every further job 5.2..13.3 s except one outlier, the 302 job at 312.8 s (sim 311.3 s; its `signals.csv` and `plant.csv` are byte-identical to those of the 2026-11-02 run, which took 9.9 s; cause not investigated); sum of the 14 `run_job` times in `result.json` `wall_s` 467.7 s, 154.9 s without that job (181.0 s for all 14 on 2026-11-02); `auto` picks the engine only when a shared session is running |
| Structural coverage | Simulink Coverage of the DUT source in every closed-loop run (statement / decision / condition / MC/DC, cvhtml next to the run); `python -m bms_core coverage` merges the union over runs into `reports/coverage/` and the report shows it when every run it merged is a run of the report (`report --coverage-union` takes another union file; otherwise the report says why it shows coverage per run only) |
| Report (`bms_core/report`) | self-contained HTML: requirement table with status badges, per-requirement traceability REQ x SCN (recomputed from the stored checks, so older suite files render per requirement too; a requirement that no scenario verifies but a check failed on shows as "FAIL (observed)"; with `--latest`, the suite with the latest `created_utc` and every `RUN-*` folder, a run counts once only when it is that suite's own execution, so a later FAIL of a suite scenario always shows), suite tables (positive controls of the validity gate labelled as such there, in the run table, the run sections and the traceability), run plots (closed-loop runs with a group-SOC panel derived from the logged pack current by the validity gate's equal-sharing rule and labelled as derived; the plant logs no SOC) + check tables (with each run's first sample outside the validity map and the engine's run warnings), identification tables, section 1c (validity map of every stage, shipped-stage decision, the rule-4 sensitivity table, plant-file citation), kill matrix, auto-filled limitations, standards evidence map with disclaimer (`python -m bms_core report`) |
| UI (`app/streamlit_app.py`) | 7 pages: pack & cell, firmware (DUT: team firmware attached by folder path or zip and built with `bms_core.dut_build`, which is what a session starts with, or one of the shipped examples behind the choice "a shipped example"; the interface status is the build result), requirements & DUT thresholds (recommended values, editable; re-derived or cleared when Np or the temperature changes, and runs are blocked with the reason when no OCC / OCD requirement applies), scenarios (examples, generated families, load settings of your own closed-loop run; a scenario carries its sensor faults in its file, and the form that added faults to queued runs was removed on 2026-11-24), run (Tier A in-process, closed loop via a background MATLAB worker with cancel; a team DUT whose build failed runs INCONCLUSIVE in Tier A and is not started in the closed loop), results (plots with the derived group-SOC panel + checks + provenance), report. `.\app\run_app.ps1` |

## Documents

- [`docs/capability_status.md`](docs/capability_status.md): what the app can do today for the team
  lead's three questions (state of 2026-11-03/06): the M50T virtual pack with a user-set Ns x Np
  works, with limits; the team's host-BMS C sources and headers as the DUT are possible through the
  CLI and files only; fault injection works, with limits. With the run folders behind every
  statement, the limits and the prioritised gap list G1-G26 with effort; the P0 gaps G1-G10 were implemented on
  2026-11-06 (its section "Update of 2026-11-06" names the new evidence).
- [`docs/plant_model_accuracy.md`](docs/plant_model_accuracy.md): how close the virtual M50T cell
  and pack are to public measurements, how the accuracy was improved step by step, and what can be
  claimed today (figures in `docs/figures/accuracy/`).
- [`docs/cell_modeling_data_guide.md`](docs/cell_modeling_data_guide.md): which data a new cell type
  needs, from the single cell to an Ns x Np pack, written from the M50T experience.
- [`docs/identification_m50t.md`](docs/identification_m50t.md): the full record of the real-data
  identification (data per stage, hold-outs, results, limitations, re-run).
- [`evidence/README.md`](evidence/README.md): the dated evidence snapshot kept in git, because
  `runs/` and `reports/*.html` are not (the capability check is in
  `evidence/2026-11-06/capability_check/`).
- [`docs/safety/README.md`](docs/safety/README.md): the safety concept and its decision record
  (revision 3, decided by the team lead on 2026-11-08, DRAFT items marked); its machine files are
  in `requirements/safety/` and `requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml` (safety core of
  2026-11-10).
- Platform: [`docs/architecture.md`](docs/architecture.md),
  [`docs/dut_interface.md`](docs/dut_interface.md), [`docs/demo_script.md`](docs/demo_script.md);
  data and sources: [`docs/data_sources.md`](docs/data_sources.md),
  [`docs/references.md`](docs/references.md); scope: [`PROJECT_DIRECTION.md`](PROJECT_DIRECTION.md).

## Quick start (Windows, team laptop)

Team repository: `https://github.com/bms-sils-team/BMS-sils-Application` (private; the team lead gives access).

```powershell
git clone https://github.com/bms-sils-team/BMS-sils-Application.git
cd BMS-sils-Application
```

Prerequisites: MATLAB R2026a (+ Simulink, Simscape Battery, Simulink Coverage),
Visual Studio 2022 Build Tools (MSVC x64), **python.org Python 3.12** (the Microsoft
Store build is not supported by the MATLAB engine).

The `matlab -batch` lines below `cd` into `C:/Work/BMS_SILS/bms_sils`, the folder of the demo laptop:
put your clone's folder there (cloning with `git clone <url> C:\Work\BMS_SILS\bms_sils` keeps them as
written), and if more than one MATLAB release is installed, call
`& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe"` instead of `matlab` (the CLI and the app already use
that path; the environment variable `BMS_MATLAB_EXE` overrides it). `runs/` and `reports/*.html` are not
in git: a fresh clone has no run folders, suites or identification outputs until you produce them
(a dated copy of the evidence behind this README is in `evidence/`, see `evidence/README.md`).

```powershell
# 1. Python deps (user site; no venv needed)
py -3.12 -m pip install --user numpy scipy pandas matplotlib pydantic jinja2 pyyaml jsonschema pytest streamlit galvani

# 2. Build the DUT DLLs (v1 example + unit test, native v2 example, v1 behind the v2 adapter) through bms_core.dut_build;
#    each target writes a build_record.json (exit code 0 = all built, 1 = the v1 unit test failed, 2 = unknown target,
#    3 = a build or interface check failed, see the record). Run it again after a pull that changes bms_core/dut_build.py:
#    Tier A judges a v2 DLL only with a record of DUT builder 1.1.0 or later (2026-11-09; the DLL bytes stay the same)
.\tools\build_dut_dll.ps1

# 2a. Team firmware as the DUT (docs/dut_interface.md, "Team firmware": what the code must provide, the build rules)
#     UI: page ② Firmware (DUT) -> "team firmware" -> folder path or zip -> "Copy the .c and .h files ..." -> "Build for
#     Tier A (MSVC)"; the status shown is the build result, Tier A then runs the team DLL and the closed loop its sources
#     (the build uses the copy: after editing your sources, copy them again before building). CLI:
py -3.12 -m bms_core.dut_build describe <team folder>          # proposed sources / include dirs, is the entry defined?
py -3.12 -m bms_core.dut_build build --source <team folder>\Core\Src\team_bms_protect.c --include <team folder>\Core\Inc --out build\team
py -3.12 -m bms_core suite scenarios\generated\REQSET-M50T-3S4P-V0 --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-params dut\dut_params_v2.json --dll build\team\bms_dut_v2.dll
#     closed loop: a descriptor {"entry": "bms_dut_step_v2", "sources": [...], "include_dirs": [...]} (absolute or repo-relative paths)
py -3.12 -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-desc <descriptor>.json
#     a build or interface problem: every scenario INCONCLUSIVE (DUT_BUILD_FAILED / DUT_INTERFACE / DUT_MISSING_SOURCE), exit code 3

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

# 9. Tier B closed loop (MATLAB R2026a via matlab -batch; first run builds the 4P library bms_pack_4p_rc2h and the 3S4P harness, about 25 s and 56 s when rebuilt on 2026-11-02, timed by hand, no log kept;
#    the example 301 pins stage S3, generated scenarios use the shipped stage)
py -3.12 -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml
#    -> runs\RUN-<date>-<n>\{job.json, signals.csv, plant.csv, result.json, run_record.json, matlab_batch.log}
#    MATLAB-only smoke test: matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/smoke_tier_b.m')"
#    Demo speed-up: in MATLAB run  matlab.engine.shareEngine('BMS_SILS')  and keep it idle; run-b/UI then use it (--adapter auto)

# 9a. Generated closed-loop scenarios (10 per requirement set at 25 °C / 3S4P, plus the positive control of the validity gate when the
#     stage's map allows one, designed on the shipped stage of engine\plant\shipped_stage.json by default, S5 on 2026-11-02;
#     regenerate after the plant files in engine\plant or the generator version change, the snapshot test compares them) and the
#     sequential Tier B suite with the three examples (one private MATLAB engine; with a cached harness the 14 `run_job` calls took 181.0 s in total
#     on 2026-11-02 and 467.7 s on 2026-11-03, when one slow 302 job alone took 312.8 s; engine start and shutdown not included)
py -3.12 -m bms_core generate-b --reqset requirements\REQSET-M50T-3S4P-V0.yaml
py -3.12 -m bms_core suite-b scenarios\generated_b\REQSET-M50T-3S4P-V0 scenarios\examples\SCN-COV-CL-301.yaml scenarios\examples\SCN-OCD-CL-302.yaml scenarios\examples\SCN-COV-CL-303.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --adapter engine
#    -> runs\SUITE-B-<stamp>\suite_result.json; each run_record.json carries results.plant_envelope (inside / outside / unvalidated,
#       measured SOC / C-rate, first violating sample)
#    Inside vs outside the validated map: SCN-CL-OCD-VALIDITY-INSIDE-01 (positive control: the same OCD trip requirement as
#       SCN-CL-OCD-STEP-01, whole run inside the S5 bin, so its outcome bound is judged) next to SCN-CL-OCC-VALIDITY-DEMO-01
#       (outside the map: its outcome bound is INCONCLUSIVE, PLANT_OUT_OF_VALIDITY); the trip checks are judged the same way in both
#    Plant check (shipped stage vs ecm_simulate): matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_plant_rc_consistency.m')"
#    ECM vs Simscape equivalence (2 RC + hysteresis + deviations): same call with run('engine/tests/test_ecm_simscape_equivalence.m')
#    Heterogeneous parallel group vs an independent group solver (S6; per-cell SOC, hysteresis state and deviations):
#      same call with run('engine/tests/test_parallel_group_equivalence.m')
#    Identification pipeline self-test (synthetic cell): matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_synthetic.m')"

# 9a'. Public measurement data (outside the repo): get it with py -3.12 tools\get_data.py (section "Public measurement data (not in git)"
#      below, docs/data_sources.md), and verify the copies at any time against docs/data_manifest.yaml
#      (SHA-256; --update fills the manifest after a first verified download; --no-hash for a quick listing)
py -3.12 tools\verify_data.py
#      Real-data identification of the M50T on Imperial cell D (study S0..S6, validity maps, shipped stage, plant files) and the 25-cell spread
#      (needs ..\data\zenodo_7235858 extracted, the Expt 4 members of ..\data\zenodo_10637534 and the lg_m50 members of
#      ..\data\zenodo_23627601, see docs/data_sources.md; the study takes about 3 to 4 minutes (177.5 s in
#      runs\ident_m50t_cellD\logs\ident_m50t_study_v2.log; 186.8 s and 236.1 s in the canonical regenerations of 2026-11-02 and
#      2026-11-03, logs\canonical_regeneration_<date>.log), the spread about 1.5 minutes (runs\ident_m50t_spread\spread.json elapsed_s 94.3 s)):
#      matlab -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); bms_engine.ident.run_m50t_study(); bms_engine.ident.run_m50t_spread()"
#      -> runs\ident_m50t_cellD\{study.json, study.csv, study_holdouts.csv, study_regions.csv, study_bins.csv, validity_maps.json
#         ({maps, rule4_sensitivity}), shipped_stage.json, oxford_cell_type.json (the recorded rule-4 decision: read when present, never rewritten),
#         envelope_s*.json (legacy union), checks.json, study_overlay*.png, provenance.json, README.md}, runs\ident_m50t_spread\,
#         engine\plant\m50t_s1..s6.json, shipped_stage.json, m50t_spread.json (deterministic: no wall-clock fields)
#      Full check: run('engine/tests/test_ident_m50t_real.m') regenerates everything into a temporary folder (it never writes engine\plant
#      or runs\) and checks the 8 regenerated plant files byte for byte against engine\plant; details and numbers: docs/identification_m50t.md

# 9b. Union of the DUT source coverage over the closed-loop runs (needs MATLAB, ~30 s)
py -3.12 -m bms_core coverage

# 10. HTML report from the evidence on disk (latest suite + every RUN-* folder + kill matrix), or pick files with --suite/--run/--kill;
#     --identification adds the stage table, per-hold-out table and overlays of the real-data identification
#     (only once step 9a' has written runs\ident_m50t_cellD\study.json; without it the report leaves that section out)
py -3.12 -m bms_core report --reqset requirements\REQSET-M50T-3S4P-V0.yaml --latest --identification runs\ident_m50t_cellD\study.json --out reports\report.html

# 11. Web UI (http://localhost:8501); the UI calls the same bms_core functions as the CLI
.\app\run_app.ps1

# 12. Demo pre-flight (DLLs and their build records, MSVC, requirement sets, MATLAB, shared session, keyed harness cache, evidence)
py -3.12 -m bms_core healthcheck
```

MATLAB engine from Python needs no installation: the engine ships with R2026a, and
`bms_core/adapters/engine.py` adds `C:\Program Files\MATLAB\R2026a\extern\engines\python\dist`
to the import path when `matlab.engine` is not importable, so `PYTHONPATH` can stay as set in step 3
(if you set it yourself, join both folders with `;`). For the demo, start MATLAB first and run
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
  branch, Commit, Publish branch for the first push of a new branch and Push origin after
  that, Create Pull Request).

## Layout

```
dut/            interface/ (v2 contract header), Core/ (v1 example, unchanged), examples/protection_v2/ (native v2),
                examples/gauge_host/ (gauge IC + host MCU example: gauge model, host application, bridge),
                examples/gauge_host_smbus/ (the same pack type with a simulated SMBus: host firmware with internal
                state, virtual gauge, simulated board),
                examples/afe_host_i2c/ (AFE IC + host MCU with a simulated I2C bus: the host decides every protection on
                the registers of a virtual TI BQ76952 and estimates the state of charge with the algorithm of foxBMS 2),
                adapters/v1_to_v2.c, dut_params.json / dut_params_v2.json (DUT config; the oracle never reads it)
requirements/   REQSET-*.yaml, schema/requirement_set.schema.json
bms_core/       requirements.py (loader/validator), recommend.py (M50T datasheet-derived defaults),
                oracle/ (checks.py, reference_model.py, applicability.py, plant_validity.py), harness_a/ (DLL runner, worker process),
                dut_build.py (DUT builder: build, interface check, build record),
                scenarios.py, generator.py, generator_b.py (closed loop), dut_config.py, run_ids.py (run folder ids, never reused),
                evidence/ (suite.py, trace.py, kill_matrix.py),
                tier_b.py + adapters/batch.py (MATLAB job runner), oracle/physical.py, report/ (render.py, templates/), cli.py,
                long_run.py (long runs of the host runner, not judged; docs/long_run.md) + report/long_run.py (their plot)
scenarios/      examples/ (hand-written), generated/<reqset id>/ (Tier A snapshots), generated_b/<reqset id>/ (closed-loop snapshots)
tests/          python/ (pytest), unit/ (C unit test), fixtures/team_fw/ (team-firmware variants of the capability check)
tools/          build_dut_dll.ps1, bms_dut_v2.def, bms_protection.def, mutants/
engine/         +bms_engine (build_pack_library, build_harness, run_job, m50t_cell_params, env_info),
                +bms_engine/+data (Imperial M50T, Oxford Brookes 2026, Chen 2020, CTU 2025 loaders), +bms_engine/+ident (fits, study, run_m50t_study, run_m50t_spread),
                plant/ (m50t_s1..s6.json: identified cell parameter stages with their strict validity map; shipped_stage.json: the stage
                the closed loop uses; m50t_spread.json: cell-to-cell spread),
                harness/ (generated .slx + lib/, git-ignored), tests/ (smoke_tier_b.m, test_data_*.m, test_ident_*.m,
                test_plant_rc_consistency.m, test_ecm_simscape_equivalence.m, test_parallel_group_equivalence.m,
                test_harness_cache_integrity.m, test_harness_cache_lock.m, jobs/)
legacy/         previous per-function PoC code and builders (reference only)
references/     LG M50T product specification (PDF, Rev. 0), its extracted values (M50T_SPEC_REFERENCE.md),
                safety-standards tailoring notes
docs/           dut_interface.md, architecture.md, demo_script.md, standards_evidence_map.yaml (rendered into every report),
                data_sources.md + data_manifest.yaml (public datasets, kept outside the repo in ../data),
                identification_m50t.md (real-data identification: data per stage, hold-outs, results, limitations, re-run),
                plant_model_accuracy.md + figures/accuracy/ (model accuracy against measurements), cell_modeling_data_guide.md
                (data needed for the next cell type), capability_status.md (what the app can do today, gaps G1-G26),
                safety/ (safety concept and decision record, revision 3; docs/safety/README.md)
evidence/       dated evidence snapshots kept in git (evidence/README.md; capability check: evidence/2026-11-06/capability_check/)
runs/, build/, Output/, slcov_output/   generated, git-ignored
```

## Key rules

- **The oracle never reads DUT configuration.** Expected values come from the
  requirement set; `tests/python/test_oracle_poc_replay.py::test_oracle_package_never_imports_dut`
  and the mismatch tests enforce it.
- **Every requirement carries `status`** (`assumed` until a dated `approvals` entry
  covers it). Reports show the basis next to every verdict.
- **A DUT build or interface problem is never a FAIL and never a PASS.** Every affected scenario is INCONCLUSIVE
  with a DUT_* reason code (DUT_BUILD_FAILED, DUT_INTERFACE, DUT_MISSING_SOURCE, DUT_RECORD_MISMATCH, and
  DUT_RUNTIME for a DUT that ends its worker process or does not return in time), the records are still written,
  and the CLI exits with 3, not with 1, the code of a FAIL.
- **INCONCLUSIVE is a first-class result** (plant-dependent outcome bound outside the plant's validated range,
  requirement not applicable to the run's pack or conditions (NOT_APPLICABLE),
  requirement undefined, ambiguous onset, simulation error). It is never silently
  turned into PASS or FAIL. The one exception is explicit: a scenario generated as
  `no_trip` / `no_fail_safe` reports "condition never reached" as PASS with reason
  `NOT_REACHED_BY_DESIGN`, because not reaching the condition is its design.
- **Tier A drives the same entry point as Simulink** (`bms_dut_step_v2` for the v2 contract,
  `bms_protection_caller_step` for the v1 example).
  The mutation run showed that driving the struct API alone leaves the wrapper's
  slot mapping untested (`wrapper_cuv_index_swap` survived until the switch).
- Public datasets are CC BY 4.0: cite DOI + authors + paper and name the licence with its link,
  https://creativecommons.org/licenses/by/4.0/ (exact citations in `docs/references.md`,
  data folder and files in `docs/data_sources.md`).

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
  the name, size and SHA-256 of every file we download (`docs/data_manifest.yaml`); the
  archive members the loaders read are checked by size and CRC-32 against their archive
  when they are extracted, and every record a loader reads carries its own SHA-256 in the
  outputs. So any copy can be checked against exactly the files our results come from.
  CC BY 4.0 requires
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
