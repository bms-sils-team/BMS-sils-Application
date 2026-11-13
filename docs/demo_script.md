# Demo script (final presentation)

The demo follows the six steps of the definition of done ([`project_focus.md`](project_focus.md) section 4)
and then shows that firmware with a defect is caught: the **main path**, about 8 minutes. The detailed steps
of the earlier script are kept in the appendix, for questions.

## 한국어 요약

- 시연은 **주 경로 6단계 + 결함 펌웨어 검출**로 약 8분입니다: ① 팩 설정 → ② 펌웨어 첨부(빌드·인터페이스
  확인) → ③ 판정 기준 확인 → ④ 시나리오 생성과 결함 주입 → ⑤ 실행 → ⑥ 판정·그래프·리포트, 그다음 결함
  있는 펌웨어를 넣어 FAIL이 나오는 것을 보입니다.
- 주 경로의 숫자와 화면 문구는 2026-11-12에 앱을 실제로 구동해 확인했습니다: 시나리오 108개, 정상 펌웨어
  101 PASS · 7 INCONCLUSIVE · 0 FAIL, COV를 한 틱 일찍 차단하는 결함본은 10건 FAIL(전부 COV 시나리오).
- 시간 배분은 계획값입니다. 사람이 시계를 재며 통과시킨 적은 아직 없고, 2026-11-18 리허설에서 확정합니다.
- 주 경로는 MATLAB 없이 진행됩니다. 폐루프는 저장된 실행 기록으로 보이고, 현장에서 폐루프를 직접 돌릴지는
  리허설에서 정합니다.
- 예전 10단계 대본은 번호를 그대로 둔 채 부록(질문 대비)으로 옮겼습니다. 사전 점검 절차는 그대로입니다.

## Pre-flight (the day before, online)

1. `.\tools\build_dut_dll.ps1` (all three DUT targets build through `bms_core.dut_build`, unit test PASS, exit code 0),
   then `py -3.12 -m bms_core healthcheck`: the three DLL rows say "build record verified", the MSVC row is OK and the
   harness cache lists `bms_harness_3s4p_<key>.slx`.
2. `py -3.12 -m pytest tests/python -q` (all green). If the closed-loop snapshot test fails with "snapshot written by generator ... regenerate it" or "snapshot designed on ..., but the shipped stage is ...", regenerate the snapshot (`py -3.12 -m bms_core generate-b --reqset requirements\REQSET-M50T-3S4P-V0.yaml`) and rerun the closed-loop suite before the demo; the two network tests of `test_get_data.py` skip unless `BMS_SILS_NET_TESTS=1`.
3. Start MATLAB R2026a, run `matlab.engine.shareEngine('BMS_SILS')`, leave it idle.
   Run one closed-loop scenario once (`py -3.12 -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml`)
   so the harness and the custom code are compiled and cached (one harness per DUT and topology,
   `engine/harness/bms_harness_3s4p_01d36beb.slx` for the example on the demo laptop). If the closed loop of the team
   firmware is to be shown too, attach and build it on page ② first, then run it once the same way with the descriptor
   that page wrote (`--dut-desc runs\ui\fw\<copy>\build\<build>\descriptor.json`; the exact command is shown under the
   build result). The harness is keyed by the source paths, so a descriptor that names `tests\fixtures\team_fw\ok`
   itself builds a different harness, and the first UI run of the copy would then build its own in front of the
   audience (about 75 s at 3S4P). Steps 3a and 3b themselves need no MATLAB.
4. `.\app\run_app.ps1`, open http://localhost:8501, keep a pre-built `reports\report_demo.html` as the fallback.
   The UI listens on 127.0.0.1 only (`app/.streamlit/config.toml` sets the same for a direct `streamlit run`), and the
   app refuses a browser that connects from another address: page ② compiles C sources and loads the DLL into the app,
   so the UI must not be reachable from the network. Present from the laptop itself. `.\app\run_app.ps1 -Lan` is the
   explicit opt-in for LAN access (read its warning, `Get-Help .\app\run_app.ps1 -Detailed`); do not use it on the
   venue's network: anyone on that network could then open the UI and start runs.
5. Close other applications (RAM); keep the laptop on mains power.

On a machine that has not run the closed-loop suite (a fresh clone: `runs/` and `reports/*.html` are not
in git), run README steps 9a (`generate-b`, then `suite-b` with the three examples), 9b (`coverage`) and 10
with `--out reports\report_demo.html` before the demo. The run ids in this script are those of the Tier B suite
named in appendix step 8, on the demo laptop; a new `RUN-<date>-<n>` is one more than the highest number of
that day in `runs/` and `runs/_obsolete*/` (never reused), so after any rerun look each scenario up
by its id in the report's run table. The rerun of the same 14 scenarios on 2026-11-06 after the P0 changes
(`runs/SUITE-B-20261106-191029`, runs `RUN-20261106-0001..0014` in the same order) gave identical verdicts, checks and
logs, so either run of a scenario can be shown. Appendix step 9a needs
`runs/ident_m50t_cellD/`, which only the real-data identification writes (README step 9a', about 13 GB
of data).

## Main path (about 8 minutes)

The numbers and the quoted messages of steps 2, 4, 5 and 7 were produced by the app itself on 2026-11-12, in a
scripted run of these steps with the fixtures named here. Step 6 shows a stored run; its numbers were read
from the run record again on 2026-11-13. The times are a plan: nobody has walked the path against a clock yet,
and rehearsal 1 (2026-11-18) fixes them.

| step | page | what to do | what the screen shows | what to say | time |
|---|---|---|---|---|---|
| 1 Pack | ① Pack & cell | 3S4P, 25 °C, cell stage S5 (the shipped stage); point at the group SOCs and the deviation inputs | the caption with the validity map of the stage | "The virtual pack is the test partner. LG M50T cells, identified from public measurements; the series and parallel counts are set here. The model is validated in one SOC range only, and the platform says so." | 0:45 |
| 2 Firmware | ② Firmware (DUT) | "team firmware"; folder `tests\fixtures\team_fw\ok`; "Copy the .c and .h files of this folder"; "Build for Tier A (MSVC)" | the file list with SHA-256, then "Build ok: compiled with the contract header forced in (/FI dut/interface/bms_dut_v2.h, /W4 /WX) and `bms_dut_step_v2` exported." | "This is how a team attaches its own C sources. Only .c and .h files are copied and hashed. The platform compiles them with our contract header forced in, so an entry with the wrong signature cannot build. What we verify is the application layer behind this one function: the protection decisions and the FET policy. Drivers and hardware are outside." | 1:15 |
| 3 Criteria | ③ Requirements & thresholds | scroll the requirement table (status `assumed`; `undefined` for REQ-FS-AFTER-01); the thresholds are pre-filled; "Save as DUT configuration" | the message that names the saved file | "The oracle judges only against this requirement set. It never reads the configuration of the firmware: a threshold in the C code is a property of the firmware, not the correct answer. Empty fields get the value derived from the M50T product specification." | 0:45 |
| 4 Scenarios and fault injection | ④ Scenarios, tab "Generated families (Tier A)" | add SENS to the families (THR, TIM and FS are preselected); "Generate from the requirement set" | "108 scenarios generated and selected" | "Scenarios are generated from the requirements, not written by hand: boundary values one float step around each threshold, timing one tick before, at and after the delay, invalid inputs, and sensor faults: an offset, a frozen value, noise, a coarse resolution, an invalid value." | 0:45 |
| 5 Run | ⑤ Run | "Run Tier A selection" | after about a second: "101 PASS, 7 INCONCLUSIVE: no FAIL; 7 of 108 scenarios are INCONCLUSIVE (reasons in the table below)." | "108 scenarios on the PC in about a second, and no FAIL. The 7 INCONCLUSIVE all come from one requirement the team has not defined yet: what the firmware must do after an invalid input ends. The platform does not guess a verdict." | 1:00 |
| 6 Verdicts, plots, report | ⑥ Results, then ⑦ Report | ⑥: the suite of step 5 (verdict and reason codes per scenario); then open the stored closed-loop run `runs\RUN-20261103-0012` (`SCN-COV-CL-301`): plots and check table. ⑦ or the pre-built `reports\report_demo.html`: traceability, kill matrix, coverage, limitations | group voltages, pack current and FET commands with the trip on tick 49 (4.9 s); a check table with the 7 DUT-behaviour checks PASS, and the outcome bound and the plant validity check INCONCLUSIVE (PLANT_UNVALIDATED) | "Now the closed loop with the virtual pack. Charging at 8 A, the top group starts above the 4.20 V threshold. COV trips on tick 49, the charge FET opens, and the current is zero from 5.0 s: what the firmware decided changed what the pack did. One check is INCONCLUSIVE: the bound on the pack voltage depends on the cell model, and the model stage this example pins has no validated range. The platform says what it cannot judge, and the report keeps the basis of every verdict." | 2:00 |
| 7 Defective firmware | ② then ⑤ | ②: folder `tests\fixtures\team_fw\bad`, copy, build ("Build ok": it is well-formed code); ⑤: "Run Tier A selection" | the red box "10 of 108 scenarios FAIL: team firmware a5f4de0dde4e does not meet the requirements they verify (reason codes in the table below). 91 PASS, 10 FAIL, 7 INCONCLUSIVE."; in the table all ten are COV scenarios, with EARLY_TRIP or FALSE_TRIP | "The same sources with one change: the team 'compensated' the FET delay and trips COV one tick early. It compiles without a warning. The platform finds it: 10 FAILs, all in COV scenarios, a trip one tick, 0.1 s, before the requirement allows. No other channel fails." | 1:30 |

Notes for the main path:

- **No MATLAB is needed.** The closed loop is shown from a stored run. Whether one closed-loop run is started
  live on ⑤ is decided at rehearsal 1. It needs a scenario whose result with the pack of page ① was rehearsed
  (a queued example takes the pack of page ①, appendix step 5) and a warm shared MATLAB session (pre-flight
  step 3). The job queue starts a worker for every queued run, also for one that is queued in the moment the
  previous run ends (`tests/python/test_app_job_runner.py`).
- **If there is time, or if asked:** firmware that cannot be built (appendix step 3b; with the selection of
  step 4 the screen says "108 INCONCLUSIVE: the DUT could not be judged (DUT_BUILD_FAILED: ...)"), and the old
  firmware without a temperature channel (appendix step 7; with the selection of step 4 it is "18 of 108
  scenarios FAIL", every one an OT or UT scenario).
- **If something fails:** the pre-built `reports\report_demo.html`, then the pre-recorded video.
- The label "team firmware a5f4de0dde4e" is the hash of the copied files. It changes only when the fixture
  changes.

## Appendix: detailed steps, for questions

The earlier script with its numbering. Steps 6 and 7 select the families THR and TIM only (60 scenarios); the
selector starts with THR, TIM and FS.

| step | what to show | what to say |
|---|---|---|
| 1 | `requirements/REQSET-M50T-3S4P-V0.yaml` in the editor: one requirement with id, source page, derivation, assumptions, `status: assumed` | "The oracle judges only against this file. The DUT never sees it, the oracle never sees the DUT's configuration." |
| 2 | UI ① Pack: 3S4P, 25 °C, cell stage S5 (the shipped stage; caption: "validity map (strict-per-bin v2): SOC [0.30, 0.40] -1.498..+0.509 C, 25..25 degC", closed intervals as the gate checks them), group SOC, deviation seed and the capacity / R0 / RC / tau spread inputs | "M50T cell identified on public data with two RC pairs, Ns x Np parameterised, per-cell deviation from a 25-cell spread. The model is validated only where every counted hold-out passes: for S5 that is one SOC bin, and we say so." |
| 3 | UI ② Firmware: native v2 example; "Tier A DLL: judged", the caption "build record: status ok, entry signature checked against the contract header and export found", DLL sha `af6ca54e...` | "The DUT is the protection policy layer behind one C entry point; HAL is out of scope, like production SIL setups." |
| 3a | UI ② Firmware: "team firmware", folder `tests\fixtures\team_fw\ok` (a renamed copy of the example laid out like a host project, `Core/Src` + `Core/Inc`), "Copy the .c and .h files": the file list with SHA-256 and the proposed descriptor; "Build for Tier A (MSVC)": "Build ok", build and interface both "passed", DLL sha `af6ca54e...`, the same bytes as the example; ④ generate THR + TIM, ⑤ Run Tier A: the same verdicts as the example (or open `runs\_p0_e2e\tierA\summary.json`: all 174 M50T scenarios identical) | "This is how the team attaches its own sources. Only .c and .h files are copied and hashed. The platform compiles them with its own flags and with our contract header forced in, so an entry with the wrong signature cannot compile, and it checks that the entry is defined and exported. The interface status on this page is that build result, not a search in the text." |
| 3b | Same page, folder `tests\fixtures\team_fw\broken_hal` (includes `stm32f4xx_hal.h`, as MCU code does), copy and Build: "Build failed: team_bms_protect.c(7): fatal error C1083: cannot open include file 'stm32f4xx_hal.h'. Runs of this firmware are INCONCLUSIVE (DUT_BUILD_FAILED), never PASS or FAIL, until it builds: fix the sources and copy them again, ..." (the compiler output stays folded under it, labelled as MSVC's own text: it is in Korean on the demo laptop); ⑤ Run: the page says every run of this firmware is INCONCLUSIVE and closed-loop runs are not started (the closed loop compiles the same sources); Run Tier A: every scenario INCONCLUSIVE with DUT_BUILD_FAILED. Then switch ② back to the native v2 example | "Firmware that does not build is never judged: no old DLL is left behind, no PASS and no FAIL, only INCONCLUSIVE with the reason. On the command line the exit code is 3, not the code of a FAIL, so CI can tell them apart. The same holds for a missing entry or a wrong signature (DUT_INTERFACE), and in the closed loop the check runs before MATLAB starts." |
| 4 | UI ③ Requirements: table with the status of every requirement (`assumed`, and `undefined` for REQ-FS-AFTER-01, the behaviour after a fail-safe tick; the report shows them as badges); DUT thresholds pre-filled with the recommended values; save | "Empty fields get the datasheet-derived recommendation. This is DUT data, separate from the requirement set." |
| 5 | UI ④ Scenarios: `SCN-COV-CL-301` in the examples table; ⑥ Results: the pre-computed `RUN-20261103-0012` (the example as written, from the closed-loop suite of step 8). Do not queue it on ⑤ for this step: a queued closed-loop run takes the pack of page ① (stage S5 with that page's SOCs and deviations) in place of the example's S3 pack (G16), so its numbers differ from the ones below; page ⑤ says so for every selected scenario that pins its own pack | "Closed loop on the identified S3 cell (the example pins S3) with its RC dynamics: at 8 A the top group starts at 4.216 V, above the 4.20 V threshold, the others at 4.154 V and 4.139 V. COV trips on tick 49 (4.9 s), the charge FET opens and the current is zero from 5.0 s: those 7 DUT-behaviour checks PASS. The 4.25 V outcome bound on the plant log would hold (max 4.2187 V), but it is not judged: S3's strict validity map is empty, no SOC bin is passed by every counted hold-out, so the bound is INCONCLUSIVE (PLANT_UNVALIDATED). Before the strict rule this run was a PASS on a lenient union box." |
| 6 | ④ generate THR + TIM families; ⑤ Run Tier A (instant) | "Boundary values one float32 step around the threshold, N−1 / N / N+1 timing: the same oracle, 60 scenarios (six M50T channels) in under a second." |
| 7 | ② switch to "v1 example behind the adapter"; ⑤ Run Tier A on the THR + TIM selection of step 6: the red box "14 of 60 scenarios FAIL: v1 example behind the v2 adapter does not meet the requirements they verify ... 46 PASS, 14 FAIL", every FAIL an OT or UT scenario with MISSED_TRIP (the closed-loop OT ramp `SCN-CL-OT-RAMP-01` comes from `generate-b`, which page ④ does not offer, G16) | "The old firmware has no temperature channel: the OT and UT requirements FAIL with MISSED_TRIP. Honest verdicts, no hidden pass." |
| 8 | `SCN-CL-OCC-VALIDITY-DEMO-01` (run `RUN-20261103-0007`), then the report's Tier B run table with the plant envelope column | "1C charge. The OCC trip checks depend only on what the DUT logged, so they are judged: trip on tick 19, recovery on tick 29, cutoff and resume, all PASS. The 4.25 V outcome bound depends on the cell model, and this run (SOC 0.50 at +1.00 C) lies in no validated bin of the S5 map, so it is INCONCLUSIVE (PLANT_OUT_OF_VALIDITY), with the measured 3.855 V kept as evidence and the first sample outside named in the report. INCONCLUSIVE is a first-class result, and here it is the designed one. Of 14 closed-loop scenarios (`runs/SUITE-B-20261103-164352`): 8 PASS, 6 INCONCLUSIVE, 0 FAIL. Every INCONCLUSIVE is an outcome bound the plant cannot support; every trip, FET, cutoff and trace check passes." |
| 8a | (if asked about sensor faults) `SCN-COV-CL-303`, `RUN-20261103-0014` | "Max-group sensor frozen at 4.1929 V from 2.0 s while charging at 0.62C on the S3 cell. The real top group passes 4.20 V at 10.15 s and reaches 4.2145 V; the DUT cannot see it and does not trip, which is the designed no-trip outcome. The run is 29.9 s long, so the real min group stays below the frozen value (4.1866 V at the end, 6.3 mV margin) and the DUT never goes fail-safe. The no-trip claim is reported as NOT_REACHED_BY_DESIGN; the outcome bound is INCONCLUSIVE (PLANT_UNVALIDATED) because S3 has no validated bin. A frozen sensor hides an over-voltage that the plant log shows." |
| 8b | Positive control `SCN-CL-OCD-VALIDITY-INSIDE-01` (generated since generator 0.3.1, now 0.3.2; run `RUN-20261103-0009` of `runs/SUITE-B-20261103-164352`: PASS, inside the map at SOC 0.347..0.350 and -1.415..0 C per cell, CHK-PLANT-VALIDITY PASS, CUV outcome bound PASS) next to the run of step 8, in the report's run table (plant envelope column; the report labels it "positive control (gate inside path; bound far from the limit)" there, in its run section and in the traceability) and check tables | "Inside versus outside the validated map. This scenario verifies the same OCD trip requirement as the OCD step, judged by the same trip, cutoff and recovery checks, plus the CUV outcome bound. It is designed to stay inside the one validated S5 bin: every group starts at SOC 0.35 in [0.3, 0.4) and the request is -27.5 A, 1.05 x the OCD threshold, -1.415 C per cell, inside -1.498..+0.509 C. So the plant validity check is PASS and the outcome bound is judged, while in step 8 the outcome bound is INCONCLUSIVE because that run is outside the map. The trip checks are judged the same way in both. At SOC 0.35 the CUV bound is far away (the design predicts 3.43 V at the start; the run's lowest group voltage is 3.415 V, against 2.0 V), so this shows the gate's inside path, not margin at the voltage limit." |
| 9 | The pre-built `reports\report_demo.html` (README step 10: the latest suite, the closed-loop suite of step 8, with every run folder, the kill matrix, the coverage union and the identification). A report built on ⑦ is about the session instead: it offers the session's Tier A suites with the DUT of each, takes by default only the suites of the latest suite's DUT (at this point the v1 adapter's, with its 14 FAILs), warns when the chosen suites judge different DUTs, and adds the closed-loop suite only when "Also include the latest command-line suite" is ticked. Scroll: section 1c (validity map of every stage, shipped stage S5 and why, the rule-4 sensitivity table), per-requirement traceability (a trip requirement is PASS where its trip checks pass, even in a scenario whose outcome bound is INCONCLUSIVE), kill matrix 14/14, coverage union (S5 suite, 14 runs: statement 70/89, decision 42/56, condition 64/98, MC/DC 8/43), limitations, standards evidence map | "Every verdict carries its basis: assumed vs approved requirements, plant stage and its validity map, coverage, tool-confidence evidence, and the disclaimer. Coverage is lower than on the old suite because the shortened 303 no longer drives the fail-safe path." |
| 9a | Plant credibility: report section "Identification" (built with `--identification runs\ident_m50t_cellD\study.json`), or `runs\ident_m50t_cellD\README.md` + `study_overlay.png`: stage table S0..S6, per-hold-out table (27 hold-outs), per-bin table, validity maps, shipped-stage decision | "The cell is identified on public Imperial M50T data (Kirkaldy et al., Zenodo 7235858 and 10637534, CC BY 4.0, cell D) and checked on 27 records the fit never saw, 15 of them from Oxford Brookes (Mori et al., Zenodo 23627601, CC BY 4.0); only one Oxford cell is counted as M50T by a rule written before any model saw the data. On the primary GITT hold-out S3 has RMSE 14.37 mV, max 30.71 mV; S5, with a second RC pair, 19.18 / 47.11 mV. The strict rule validates an SOC bin only when every counted hold-out passes there: S0 to S4 validate nothing, S5 validates SOC 0.3..0.4, S6 SOC 0.2..0.3, and S5 is shipped on coverage. That is a small validated region, shown as it is. S5 follows from counting that one Oxford cell: with no Oxford cell counted S6 would ship with three validated bins, with all three counted no stage would validate any bin; the rule was fixed before any model result, so we keep it and show the sensitivity next to it. The plant files are deterministic: a test regenerates them from code and data and finds the committed files byte for byte. The Simscape plant reproduces the identified S5 model to 0.0004 mV, and a parallel group of four different cells matches an independent group solver to 0.0003 mV." |
| 10 | Q&A | fallback: `reports\report_demo.html`, pre-recorded video |

Timing of this full version: steps 1–4 with 3a and 3b four to five minutes, steps 5–8 four minutes, step 9 two
minutes. If MATLAB is slow: show the pre-computed RUN folders in ⑥ Results instead of re-running.
