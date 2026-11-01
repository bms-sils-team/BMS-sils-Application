# Demo script (final presentation, ~10 min)

Pre-flight (the day before, online):
1. `.\tools\build_dut_dll.ps1` (all three DUT targets build, unit test PASS).
2. `py -3.12 -m pytest tests/python -q` (all green).
3. Start MATLAB R2026a, run `matlab.engine.shareEngine('BMS_SILS')`, leave it idle.
   Run one closed-loop scenario once (`py -3.12 -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml`)
   so the harness and the custom code are compiled and cached.
4. `.\app\run_app.ps1`, open http://localhost:8501, keep a pre-built `reports\report_demo.html` as the fallback.
5. Close other applications (RAM); keep the laptop on mains power.

| step | what to show | what to say |
|---|---|---|
| 1 | `requirements/REQSET-M50T-3S4P-V0.yaml` in the editor: one requirement with id, source page, derivation, assumptions, `status: assumed` | "The oracle judges only against this file. The DUT never sees it, the oracle never sees the DUT's configuration." |
| 2 | UI ① Pack: 3S4P, 25 °C, group SOC 0.99 / 0.93 / 0.90, deviation seed | "M50T cell, Ns x Np parameterised, per-cell deviation." |
| 3 | UI ② Firmware: native v2 example, entry symbol found, DLL sha | "The DUT is the protection policy layer behind one C entry point; HAL is out of scope, like production SIL setups." |
| 4 | UI ③ Requirements: table with status badges; DUT thresholds pre-filled with the recommended values; save | "Empty fields get the datasheet-derived recommendation. This is DUT data, separate from the requirement set." |
| 5 | UI ④ Scenarios: select `SCN-COV-CL-301`; ⑤ Run: queue; ⑥ Results | "Closed loop: group voltages spread, the top group crosses 4.20 V, trip on tick N, charge FET off, current zero one tick later: PASS with the physical cutoff check." |
| 6 | ④ generate THR + TIM families; ⑤ Run Tier A (instant) | "Boundary values one float32 step around the threshold, N−1 / N / N+1 timing: the same oracle, 40 scenarios in a second." |
| 7 | ② switch to "v1 example behind the adapter"; run the OT ramp scenario | "The old firmware has no temperature channel: the OT requirement FAILs with MISSED_TRIP. Honest verdicts, no hidden pass." |
| 8 | `SCN-COV-CL-303` (frozen sensor) and `SCN-CL-OCC-VALIDITY-DEMO-01` | "Frozen sensor: PASS, because the DUT did the right thing with what it saw, and the plant log shows the gap. 1C charge: INCONCLUSIVE, because the plant is not validated there. INCONCLUSIVE is a first-class result." |
| 9 | ⑦ Report: build, scroll: traceability, kill matrix 14/14, coverage union, limitations, standards evidence map | "Every verdict carries its basis: assumed vs approved requirements, plant stage, coverage, tool-confidence evidence, and the disclaimer." |
| 9a | Report section "Identification" (built with `--identification runs\ident_m50t_cellD\study.json`), or `runs\ident_m50t_cellD\README.md` + `study_overlay.png`: stage table S0..S4 over the three hold-outs and the H1 overlay | "The cell parameters are identified on public Imperial M50T data (Kirkaldy et al., Zenodo 7235858, CC BY 4.0, cell D) and checked on three records the fit never saw. S3 meets the criteria on the GITT hold-out with 17.9 mV RMSE, misses the 0.5C discharge by RMSE (22.6 mV) and fails the aged cell; every miss is shown as FAIL. The closed-loop runs so far use the S0 datasheet baseline; the declared validity envelope of S3 reaches beyond these hold-outs (-1C, charge)." |
| 10 | Q&A | fallback: `reports\report_demo.html`, pre-recorded video |

Timing budget: steps 1–4 three minutes, steps 5–8 five minutes, step 9 two minutes.
If MATLAB is slow: show the pre-computed RUN folders in ⑥ Results instead of re-running.
