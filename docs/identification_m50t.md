# Identification of the LG INR21700-M50T plant on real data (model v2, 2026-11-02)

This document describes how the cell parameter stages S0..S6 of the Simscape Battery plant were
identified on public Imperial College London measurements of the LG M50T, how every stage was
checked against 27 hold-out records (Imperial charges, discharges and WLTP drive cycles, and the
Oxford Brookes laboratory profiles), how the strict per-bin validity map of every stage and the
shipped stage are derived from that evidence, what the numbers are, where the model is weak and
how to reproduce the run.

Every number below is copied from a generated output file:
- the v2 study `runs/ident_m50t_cellD/` of the canonical regeneration of 2026-11-03
  (`study.json` `created_utc` 2026-11-03T06:18:42Z, `provenance.json` `created_utc`
  2026-11-03T06:15:46Z; console log `logs/canonical_regeneration_2026-11-03.log`; the one of
  2026-11-02, whose numbers it reproduced, is `logs/canonical_regeneration_2026-11-02.log`):
  `study.json`, `study.csv`, `study_holdouts.csv`, `study_regions.csv`,
  `study_bins.csv`, `validity_maps.json` (a JSON object `{maps, rule4_sensitivity}`: the strict
  map of each of the 7 stages, and the rule-4 sensitivity of section 3.4), `shipped_stage.json`,
  `checks.json`, `oxford_cell_type.json` (the rule-4 decision, created 2026-11-02T00:32:59Z and
  only read since), `provenance.json`, `README.md`, `m50t_s0..s6.json`, `envelope_s0..s6.json`
  (legacy union boxes), `study_overlay.png` and `study_overlay_<j>.png`;
- the spread of the canonical regeneration of 2026-11-02, `runs/ident_m50t_spread/` (`spread.json`
  `created_utc` 2026-11-02T08:13:51Z, `elapsed_s` 94.3 s; `spread.csv`, `spread_hist.png`; the
  regeneration of 2026-11-03 ran the study only, `m50t_spread.json` is unchanged), and the log of
  the first v2 spread run `spread_v2.log`, whose values the regeneration reproduced;
- the state before model v2 (the study of 2026-11-02T00:10:56Z, S0..S4 x H1..H12) in
  `runs/ident_m50t_cellD/before_v2_2026-11-02/` (`README.md`, `checks.json`, the then shipped
  `plant_m50t_s3.json` / `plant_m50t_s4.json` / `plant_m50t_spread.json`, `spread.json`);
- the state before the first round of corrections in `runs/ident_m50t_cellD/before_2026-11-02/`
  and its sensitivity runs in `runs/ident_m50t_cellD/method_corrections/`;
- `engine/plant/m50t_s1.json` .. `m50t_s6.json`, `shipped_stage.json` (the regeneration of
  2026-11-03) and `m50t_spread.json` (that of 2026-11-02), without any wall-clock field (section 6);
- the test logs `runs/ident_m50t_cellD/logs/test_ident_synthetic_v2.log` and
  `test_ident_m50t_real_v2.log` (first v2 runs; section 6 has the last results and their logs).

The canonical regeneration of 2026-11-02 changed no number of the earlier v2 outputs:
`study_holdouts.csv` and `study_bins.csv` are byte-identical to those of the previous v2
generation, and the plant files differ from their predecessors only in metadata (the citation
strings, `identified_from`, the removed `created_utc`, and the `rule4_sensitivity` added to
`shipped_stage.json`); every numeric value is the same. The regeneration of 2026-11-03 changed no
number either: the six stage files differ from those of 2026-11-02 only in `identified_from`
(`holdout_dataset_dois` now lists only the data sets that give hold-outs, 10637534 and 23627601;
the rule-4 reference 4032561 moved to the new `reference_dataset_dois`), `shipped_stage.json` only
in its `basis` text (section 3.7), and in `runs/ident_m50t_cellD/` only `shipped_stage.json`, the
`basis` line and the generation time of `README.md`, the `created_utc` of `study.json` and
`provenance.json` and the embedded creation time of the overlay PNGs (their pixel data is
identical) changed; every other output there is byte-identical.

Related: `docs/data_sources.md` (datasets and the data folder), `docs/references.md` (citations),
`docs/architecture.md` (where the plant and the validity gate sit), `engine/+bms_engine/+ident/*.m`
(the code).

## 1. Data and conventions

Four data sets, all CC BY 4.0. The results below are derived from them (attribution). Each
citation is written exactly as the engine writes it into its outputs (`bms_engine.data.citation`;
creator lists as on the Zenodo records, which list "Offer, Gregory J" on 7235858 and
"Offer, Gregory" on 10637534); the paper and the use follow it.

- **Fitting data and hold-outs H1-H4.**
  Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: "Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes" [data set]. Zenodo. https://doi.org/10.5281/zenodo.7235858. Licence CC BY 4.0.
  Paper: ACS Applied Energy Materials 5 (2022) 13367-13376, doi 10.1021/acsaem.2c02047. Used:
  Expt 5 (0-100 % SoC ageing range, 25 degC RPTs), cell D, RPT0 (beginning of life) for fitting;
  RPT1 of the same cell (after 78 ageing cycles) as an ageing hold-out; the RPT0 records of the
  Expt 1 and Expt 5 BoL cells for the spread.
- **Drive-cycle and charge hold-outs H5-H12, Expt 4 spread cells, rule-4 M50T references.**
  Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: "Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells" [data set]. Zenodo. https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0.
  Paper: Journal of Power Sources 603 (2024) 234185, doi 10.1016/j.jpowsour.2024.234185. Used:
  Expt 4 (WLTP drive-cycle ageing, control), ageing set 1 raw BioLogic files of cells B (10 degC),
  D and E (25 degC), F (40 degC), converted by `tools/convert_mpr.py`, segmented by
  `bms_engine.data.imperial_expt4_drive`; the RPT0 0.1C discharges for the capacity references; the
  RPT0 records of all 8 Expt 4 cells for the spread.
- **Hold-outs H13-H27.**
  Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte [data set]. Zenodo. https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0.
  Oxford Brookes University; Zenodo lists the record as resource type Software, and the archive
  README licenses its code under MIT; only the measured data is used. Archive
  `Battery_Digital_Twin.zip`, `data/laboratory/lg_m50/measured/`: 3 cells (0036, 0047, 0048) x 5
  dynamic profiles, 25 degC chamber, 1 s logging, read by `bms_engine.data.oxford2026` from the
  members extracted next to the archive. The manifest labels the cell "LG M50", the README and the
  record text "LG M50T"; rule 4 (section 3.4) decides from the data.
- **Rule-4 LG M50 reference only.**
  Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E. (2020). Experimental data for "Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models" [data set]. Zenodo. https://doi.org/10.5281/zenodo.4032561. Licence CC BY 4.0.
  Paper: J. Electrochem. Soc. 167 (2020) 080534, doi 10.1149/1945-7111/ab9050.
- Cell: LG M50T (LG GBM50T2170). Files are read in place from `C:\Work\BMS_SILS\data\`; raw files
  are never modified.
- Conventions (repository-wide): current in A, +charge / -discharge; time in s rebased to 0 per
  record; temperature in degC; SOC = 1 at the end of a CC-CV 4.2 V charge (C/100 cut-off) followed
  by a rest, SOC = 0 at the 2.5 V cut-off of a C/10 discharge. Per-cell C-rates are relative to the
  stage capacity. The hysteresis state h is +1 on the charge branch and -1 on the discharge branch.

Every plant file `engine/plant/m50t_s<k>.json` carries these four citations in full (complete
creator lists, exact record titles, DOI links, licence, each followed by the data set's role in
brackets) in `source`; `provenance.json` carries them in `citation` and in `datasets[].citation`,
the study `README.md` lists them, and `spread.json` and `m50t_spread.json` carry the two Imperial
citations in `citation`.

### Data used per stage (identification set, Expt 5 cell D RPT0)

| stage | data added | model | source record |
|---|---|---|---|
| S0 | datasheet only: 5.0 Ah (18.2 Wh / 3.63 V; the spec states no Ah value), 2.50-4.20 V, AC impedance 25 mOhm | linear OCV + scalar R0 | none (baseline) |
| S1 | one C/10 discharge, measured C/10 capacity 4.8600 Ah | OCV(SOC) table + scalar R0 | `RPT0 - 0.1C discharge data.csv` |
| S2 | 25-pulse GITT pulse drops (first post-onset sample) | OCV(SOC) + R0(SOC) | `RPT0 - 25-pulse GITT 0.5C discharge data.csv`, rest before the first pulse to the end |
| S3 | GITT relaxation, first 10 min of each rest | + one RC pair (R1, tau1)(SOC) | same GITT25 range |
| S4 | 0.3C CC-CV charge segment, IR-corrected, hysteresis averaged | charge/discharge-averaged OCV | charge segment of `RPT0 - 5-pulse GITT 0.5C discharge data.csv` |
| S5 | GITT relaxation, whole rest (<= 3600 s), two exponentials | S3 structure with two RC pairs (R1, tau1, R2, tau2)(SOC), tau2 > 3 tau1 | same GITT25 range |
| S6 | one-state OCV hysteresis from the C/10 discharge and the 0.3C CC-CV charge, IR/RC corrected with the S5 dynamics | S5 + one-state hysteresis (Simscape `oneStateModel`, instantaneous term 0): centre OCV(SOC), Mmax(SOC), scalar rate | the S1 and S4 records |

Identification set notes (`checks.json`, `README.md`): GITT25 has 25 pulses at 0.5C, median pulse
288.2 s, 1 h rests; the first pulse starts rested at 4.1844 V; the 25th pulse is truncated to 43.9 s
by the 2.5 V limit. The S4/S6 charge segment moves 4.8271 Ah (99.32 % of the C/10 capacity, a full
charge) from rest at 2.938 V after the discharge to the cut-off (first sample under charge current
2.986 V, `checks.json` `charge_start_v`) to the CV cut-off 0.0508 A; it
ends rested at 4.1839 V. S4 capacity 4.8436 Ah; every other identified stage uses 4.8600 Ah.

## 2. Method corrections, first round (2026-11-02)

An independent review of the 2026-11-01 study found derivation errors. They were corrected before
any new hold-out number was computed:

| # | finding | correction (code) |
|---|---|---|
| (a) | `fit_pulses` took R1 = relaxation amplitude / \|i\|, which assumes the RC voltage saturated during the pulse | R1 = A / (\|i\| (1 - exp(-Tp / tau1))) with the pulse duration Tp |
| (b) | R1 and tau1 were placed at the pulse onset SOC | R1 and tau1 at the relaxation SOC; R0 stays at the onset SOC |
| (c) | the capacity error of H1/H2 compared the model with the capacity it was fitted on | `capacity_ref_is_fit`: the error is NaN and not counted |
| (d) | `validate_ecm` silently used all samples when no sample lay inside SOC 0.1..0.9 | NaN metrics, `window_empty = true`, no pass |
| (e) | `fit_ocv` classified the full GITT5 charge as partial | full when charged Ah >= 0.98 x C/10 capacity |
| (f) | the README cited the archive name, not the record title | record titles cited |
| (g) | overlay colours differed between panels | one fixed colour per stage |

BEFORE and AFTER on the three original hold-outs (core RMSE / max in mV; BEFORE =
`before_2026-11-02/study_holdouts.csv`; "c, d, e only" = `method_corrections/no_rc_corrections/`;
"+ (a)" = `method_corrections/saturation_only/`; AFTER = `before_v2_2026-11-02/README.md`):

| stage, hold-out | BEFORE | c, d, e only | + (a) | AFTER (+ (a), (b)) |
|---|---|---|---|---|
| S3, H1 | 17.87 / 31.77 PASS | 17.87 / 31.77 PASS | 16.89 / 30.61 PASS | 16.17 / 32.64 PASS |
| S3, H2 | 22.64 / 34.19 FAIL | 22.64 / 34.19 FAIL | 22.22 / 35.86 FAIL | 22.00 / 34.83 FAIL |
| S3, H3 | 47.05 / 147.36 FAIL | 47.05 / 147.36 FAIL | 47.46 / 149.20 FAIL | 49.67 / 161.21 FAIL |
| S4, H1 | 36.29 / 80.65 FAIL | 34.27 / 68.98 FAIL | 28.34 / 64.03 FAIL | 29.27 / 80.33 FAIL |
| S4, H2 | 44.20 / 76.18 FAIL | 42.13 / 64.61 FAIL | 35.36 / 59.67 FAIL | 36.83 / 75.96 FAIL |
| S4, H3 | 74.83 / 235.46 FAIL | 71.23 / 224.63 FAIL | 65.63 / 219.70 FAIL | 68.10 / 235.88 FAIL |

The full v1 result tables (S0..S4 x H1..H12, regions of S3 and S4, parameters at 50 % SOC) are in
`before_v2_2026-11-02/README.md`; the v1 lenient union envelope of S3 (SOC 0.10..1.00, current
-1.3193..+0.4825 C) with its evidence pairs is in `before_v2_2026-11-02/plant_m50t_s3.json`.

## 3. Model v2 (2026-11-02)

### 3.1 Rules fixed before any v2 result

1. Acceptance criteria unchanged: RMSE <= 20 mV, max |error| <= 50 mV, |capacity error| <= 3 % where
   the reference is independent. H1 stays the primary hold-out.
2. Strict validity map, rule "strict-per-bin v2" (`derive_validity_map`): model SOC of every hold-out
   sample by Coulomb counting (soc0, model capacity); SOC bins of width 0.1; for each (hold-out,
   bin) with >= 60 s of samples, RMSE and max |error| over the samples in the bin; it passes when
   RMSE <= 20 mV and max <= 50 mV. A bin is VALIDATED for a stage when at least one counted hold-out
   has >= 60 s in it and every counted hold-out with >= 60 s in it passes there. Counted: not aged,
   25 degC chamber, cell confirmed as M50T (rule 4), capacity criterion passing where independent.
   Validated C-rate range = [min, max] of the per-cell C-rate of the counted samples in the bin,
   extended to 0. Temperature [25 25]. The old union box is kept only as
   `validity.legacy_union_box`.
3. Shipped stage (`select_shipped_stage`): the stage whose map has the largest coverage = sum over
   validated bins of 0.1 x (c_rate_hi - c_rate_lo); ties to the lower stage number; if no stage
   validates any bin, the first stage meeting the criteria on H1, with `validity.empty = true`.
4. Oxford Brookes records: added as H13 onward and reported for every stage; counted only if the
   data identify the cell as M50T by a criterion written before any model is evaluated on them.
5. Every hold-out result is reported; method changes apply to every stage they concern.

### 3.2 Method changes and their BEFORE / AFTER

Low-SOC handling (all stages, `identification_study`, `fit_pulses`):
- SOC breakpoints 0:0.025:0.2 then 0.25:0.05:1 (25 points, was 21 uniform).
- A pulse shorter than 90 % of the nominal duration does not enter the RC fits (its R0 is kept):
  1 pulse excluded (the 43.9 s truncated last pulse; `checks.json` `n_pulses_rc_excluded`).
- RC values held flat below the lowest used relaxation SOC 0.0136 (was linear extrapolation).

Effect on the S3 table (`before_v2_2026-11-02/checks.json` vs `checks.json`): R1 at SOC 0
191.67 -> 63.53 mOhm; R1 at SOC 0.05 36.59 mOhm in both; per-pulse R1 range 11.43..122.66 ->
11.43..63.53 mOhm; saturation factor range 1.005..2.767 -> 1.005..1.446; relaxation SOC range
0.0073..0.9588 -> 0.0136..0.9588; tau1 54.8..245.0 s unchanged.

BEFORE (`before_v2_2026-11-02/README.md`) and AFTER (`study_holdouts.csv`), S3 and S4 on H1..H12,
core RMSE / max |error| in mV and the largest end-region error (SOC < 0.1 or > 0.9):

| stage, hold-out | BEFORE core | BEFORE ends max | AFTER core | AFTER ends max |
|---|---|---|---|---|
| S3, H1 | 16.17 / 32.64 PASS | 317.88 | 14.37 / 30.71 PASS | 243.25 |
| S3, H2 | 22.00 / 34.83 FAIL | 153.94 | 20.35 / 32.90 FAIL | 47.39 |
| S3, H3 | 49.67 / 161.21 FAIL | 440.42 | 49.06 / 165.08 FAIL | 441.59 |
| S3, H4 | 39.40 / 49.54 FAIL | 50.91 | 41.29 / 51.47 FAIL | 52.84 |
| S3, H5 | 7.72 / 33.20 PASS | 26.46 | 7.83 / 31.26 PASS | 28.39 |
| S3, H6 | 11.41 / 35.46 PASS | 56.03 | 10.23 / 33.53 PASS | 54.10 |
| S3, H7 | 11.14 / 35.00 PASS | 55.67 | 10.00 / 33.07 PASS | 53.74 |
| S3, H8 | 30.31 / 79.22 FAIL | 111.00 | 28.77 / 77.29 FAIL | 109.07 |
| S3, H9 | 7.14 / 22.49 PASS | 40.71 | 7.35 / 23.27 PASS | 38.78 |
| S3, H10 | 49.57 / 147.44 FAIL | 185.26 | 50.36 / 149.83 FAIL | 216.88 |
| S3, H11 | 14.81 / 95.92 FAIL | 154.13 | 14.06 / 94.23 FAIL | 243.47 |
| S3, H12 | 13.58 / 96.07 FAIL | 137.03 | 12.81 / 94.52 FAIL | 223.99 |
| S4, H1 | 29.27 / 80.33 FAIL | 316.80 | 31.29 / 82.65 FAIL | 214.46 |
| S4, H2 | 36.83 / 75.96 FAIL | 171.91 | 38.88 / 78.30 FAIL | 154.22 |
| S4, H3 | 68.10 / 235.88 FAIL | 552.43 | 70.10 / 238.19 FAIL | 558.21 |
| S4, H4 | 26.17 / 34.82 FAIL | 34.77 | 24.34 / 32.89 FAIL | 32.86 |
| S4, H5 | 15.73 / 45.52 PASS | 7.66 | 17.47 / 47.46 PASS | 6.83 |
| S4, H6 | 22.05 / 48.01 FAIL | 60.77 | 23.84 / 49.95 FAIL | 60.34 |
| S4, H7 | 21.68 / 47.55 FAIL | 60.35 | 23.47 / 49.48 FAIL | 59.90 |
| S4, H8 | 41.28 / 91.76 FAIL | 116.13 | 43.03 / 93.70 FAIL | 115.71 |
| S4, H9 | 14.76 / 35.04 PASS | 44.10 | 16.47 / 36.97 PASS | 43.50 |
| S4, H10 | 26.85 / 61.52 FAIL | 184.80 | 24.69 / 59.78 FAIL | 322.88 |
| S4, H11 | 33.03 / 165.52 FAIL | 231.37 | 35.03 / 167.89 FAIL | 335.25 |
| S4, H12 | 31.42 / 155.33 FAIL | 224.41 | 33.41 / 157.97 FAIL | 317.86 |

No pass/fail changes for S0..S4 on H1..H12. S3 H2 moves from 22.00 to 20.35 mV RMSE and still fails.
The end-region maxima of the full WLTP discharges and the full charge grow (S3 H11 154.13 -> 243.47
mV, H10 185.26 -> 216.88 mV): the refined breakpoints below SOC 0.2 now follow the steep
pseudo-OCV knee closely, where the coarser grid averaged it (likely cause; not tested); the H1 and
H2 end-region maxima fall.

**S5, second RC pair** (`fit_pulses` two-pair fit): two exponentials over the whole rest
(<= 3600 s), tau2 > 3 tau1, saturation factor per pair, values at the relaxation SOC: R1
6.7..61.6 mOhm, tau1 13.9..89.9 s, R2 5.2..184.0 mOhm, tau2 193..1689 s, pair-2 saturation factor
1.29..6.37, relaxation fit RMSE 0.25..2.93 mV; OCV corrected with mean(R0 + R1 + R2) at C/10. At 50 %
SOC: R1 15.03 mOhm, tau1 64.6 s, R2 8.98 mOhm, tau2 631 s (S3: R0 26.30 mOhm, R1 16.43 mOhm, tau1
81.0 s). (`README.md`, `checks.json`.)

**S6, one-state hysteresis** (`fit_hysteresis`, new). The model is the Simscape Battery R2026a
one-state hysteresis exactly as `ecm_simulate` implements it: v = OCVc(SOC) + h Mmax(SOC) +
R0 i + v1 + v2, dh/dt = rate / Q (i - |i| h), with the instantaneous term Minst = 0 (a parallel
group cannot run a nonzero instantaneous term in R2026a). Identification records only: the C/10
discharge (h0 = +1: it starts at SOC 1 right after the CC-CV charge) and the 0.3C CC-CV charge
segment (h0 = -1: it starts rested at 2.938 V after a discharge to the cut-off). The 25-pulse GITT
initial charge was NOT used, so H4 stays a hold-out. Method:
- the S5 R0 and RC voltages are simulated on each record and subtracted (IR/RC correction); for a
  given rate, h(t) is known and the corrected voltage is linear in the table values, so the centre
  OCV (25 breakpoints) and Mmax (12 knots: SOC 0, 0.05, 0.1, 0.2, ..., 1.0) follow from weighted
  linear least squares with Mmax >= 0 and a weak second-difference penalty (1e-3); every record has
  the same total weight, samples weighted by their time step;
- the rate minimises the residual over the samples with model SOC >= 0.05 (log scan 0.5..2000 and
  `fminbnd`). Below 5 % SOC the OCV is a C/10 pseudo-OCV and the S5 RC tables are held flat; on a
  probe that included them, the residual there pulled the rate to the scan bound (a model defect,
  not hysteresis). This window was fixed on the fitting records before any S6 hold-out result.

S6 parameters (`checks.json`, `engine/plant/m50t_s6.json`):

| item | value |
|---|---|
| rate (dimensionless) | 44.53; h moves 95 % between the branches over 0.0674 of SOC (3 / rate) |
| Mmax knots [mV] at SOC 0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0 | 151, 87.4, 32.2, 1.49, 20.7, 1.91, 18.7, 12.4, 0, 7.09, 18.4, 39 |
| Mmax at SOC 0.5 | 18.7 mV |
| instantaneous_v | 0 |
| initial_state in the plant file | +1 (the state after the CC-CV charge that defines SOC 1; a job sets `pack.initial_hysteresis_state` for another history) |
| centre OCV strictly increasing | true |
| fit RMSE, C/10 discharge (all / SOC >= 0.05; S5 on the same record) | 6.34 / 3.68 mV (21.70 mV) |
| fit RMSE, 0.3C CC-CV charge (all / SOC >= 0.05; S5 on the same record) | 12.72 / 6.29 mV (50.49 mV) |
| sensitivity: the GITT25 pulse train (fitting data) added as a third record | rate 36.91 (not shipped) |

Hysteresis start state of every hold-out (fixed from the record histories before any S6 result,
`study.json` `holdouts[].h0` and `h0_basis`): -1 for H5 and H10 (charges that follow a discharge),
+1 for every other record (discharges and profiles that start after the CC-CV charge). H4 is a
charge but starts on the charge branch: the GITT25 file starts resting and the voltage drifts
-0.24 mV over the 110 s before the charge onset (`checks.json` `h4_rest_drift_mv`), i.e. it relaxes
downwards after a charge.

Synthetic check (`test_ident_synthetic.m`, `logs/test_ident_synthetic_v2.log`, Part D): on a two-RC
truth with hysteresis (rate 60, Mmax 12..22 mV) S6 recovers the rate within -11.7 % (52.99) and Mmax
within 0.29 mV over SOC 0.1..0.9, and its RMSE on a charge hold-out that starts after a discharge is
0.70 mV against 30.35 mV for S5. On a truth without hysteresis (Part B) S6 finds Mmax <= 2.15 mV and
still passes (0.33 mV). Part C (two-RC truth): S5 recovers R1, R2, tau1, tau2 within 0.82, 4.87,
1.56 and 6.27 %.

### 3.3 Hold-outs

H1..H12 are unchanged (section 4). H13..H27 are the Oxford Brookes records, cell by cell: H13-H17
cell 0036 profiles 1-5 (A123, LG HG2, Panasonic 18650PF, TU Berlin, Uniform RW), H18-H22 cell 0047,
H23-H27 cell 0048; soc0 1 (start rested after the charge to 4.2 V), h0 +1, no independent capacity
reference (capacity criterion not applicable). The full list with records, sample counts, durations,
soc0, h0 and flags is in `README.md`.

### 3.4 Rule 4: Oxford Brookes cell type (`oxford_cell_type.json`, created 2026-11-02T00:32:59Z)

Written and computed by `bms_engine.data.oxford2026_cell_type` before any model was evaluated on
these records (seen before the criterion: the authors' manifest summary and the first CSV rows, no
model output). Per cell, Q_c = the largest charge delivered to 2.5 V over its records and
d = (Q_c - E_T) / (E_M - E_T), with E_T = 4.7433 Ah (M50T full-WLTP delivered charge, Imperial
H11/H12: 4.7330 and 4.7536 Ah) and E_M = 4.8894 Ah (the Chen 2020 LG M50 C/10 capacity scaled by
the M50T dynamic/C10 ratio). Counted as M50T only if d <= 0.25, Q_c >= 4.5977 Ah, every estimated rested
start voltage is in 4.15..4.20 V, and >= 3 records end at the cut-off.

| cell | Q_c [Ah] | d | decision |
|---|---|---|---|
| 0036 | 4.6141 | -0.88 | M50T, counted (H13-H17) |
| 0047 | 4.8588 | 0.79 | cell_type_uncertain (M50-like), reported, not counted (H18-H22) |
| 0048 | 4.8355 | 0.63 | cell_type_uncertain (ambiguous), reported, not counted (H23-H27) |

Caveat: the three cells were tested together and are probably one type; 0036 passes only because it
delivers less than its two siblings (4.6141 Ah against 4.8588 and 4.8355 Ah), just above the
4.5977 Ah floor. The rule was applied as written.

**Sensitivity of the shipped stage to this decision (reported, never applied).** The study
recomputes rule 2 (the strict maps) and rule 3 (the shipped stage) for three counted sets that
differ only in the Oxford cells; criteria, the 60 s minimum and every other flag stay as fixed
(`rule4_sensitivity` in `validity_maps.json`, `shipped_stage.json` and
`engine/plant/shipped_stage.json`):

| case | Oxford cells counted | shipped stage | validated bins of the shipped stage | coverage |
|---|---|---|---|---|
| as decided (the recorded decision) | 0036 | S5 | [0.3, 0.4) -1.4979..+0.5088 C | 0.2007 |
| no Oxford cell counted | none | S6 | [0.2, 0.3) -1.3191..+0.4825 C; [0.3, 0.4) -1.3190..+0.4826 C; [0.4, 0.5) -1.3189..+0.4825 C | 0.5405 |
| all three counted | 0036, 0047, 0048 | S3 (fallback: first stage meeting the criteria on H1) | none (empty map) | 0 |

In plain words: S5 and its one-bin map follow from counting Oxford cell 0036. With no Oxford cell
counted, S6 would ship with 3 validated bins (SOC 0.2..0.5; S5 would keep [0.3, 0.4) at coverage
0.1802), and the C-rate extremes of those bins would come from the Imperial WLTP hold-outs H11
(largest discharge rate) and H12 (largest regen rate) instead of from cell 0036
(`study_bins.csv`). With all three Oxford cells counted, no stage validates any bin. The decision
was fixed before any model result (rule 4, section 3.1) and is kept; the sensitivity is reported
next to it and changes neither the counted flags, nor the maps, nor the shipped stage.

### 3.5 Results per stage and hold-out (core SOC 0.1..0.9)

RMSE / max |error| in mV (`study_holdouts.csv`); **bold** = PASS (all applicable criteria). Stage
capacities: S0 5.0000 Ah, S1..S3 4.8600 Ah, S4 4.8436 Ah, S5 and S6 4.8600 Ah.

| hold-out | S0 | S1 | S2 | S3 | S4 | S5 | S6 |
|---|---|---|---|---|---|---|---|
| H1 (primary) | 347.03 / 603.70 | 37.05 / 55.20 | 33.99 / 51.49 | **14.37 / 30.71** | 31.29 / 82.65 | **19.18 / 47.11** | 15.66 / 52.03 |
| H2 | 321.56 / 513.49 | 44.56 / 59.05 | 40.59 / 55.02 | 20.35 / 32.90 | 38.88 / 78.30 | **19.62 / 41.85** | 20.93 / 44.52 |
| H3 (aged) | 287.20 / 476.40 | 74.23 / 214.12 | 69.87 / 203.45 | 49.06 / 165.08 | 70.10 / 238.19 | 38.96 / 139.97 | 33.56 / 139.36 |
| H4 | 169.80 / 184.95 | 93.47 / 103.44 | 91.42 / 101.14 | 41.29 / 51.47 | 24.34 / 32.89 | 20.61 / 28.81 | **8.52 / 11.21** |
| H5 | 152.85 / 180.86 | 56.96 / 64.50 | 55.03 / 62.28 | **7.83 / 31.26** | **17.47 / 47.46** | 26.44 / 47.41 | 31.52 / 38.66 |
| H6 | 88.85 / 124.54 | 22.82 / 61.09 | 21.21 / 55.84 | **10.23 / 33.53** | 23.84 / 49.95 | **19.68 / 37.34** | **9.34 / 26.42** |
| H7 | 89.14 / 124.89 | 22.75 / 60.40 | 21.15 / 55.14 | **10.00 / 33.07** | 23.47 / 49.48 | **19.31 / 37.10** | **9.08 / 26.18** |
| H8 (10 degC) | 76.42 / 117.31 | 37.40 / 106.62 | 35.20 / 99.53 | 28.77 / 77.29 | 43.03 / 93.70 | 38.83 / 81.73 | 27.99 / 68.85 |
| H9 (40 degC) | 95.20 / 131.26 | 20.11 / 44.83 | **19.09 / 39.73** | **7.35 / 23.27** | **16.47 / 36.97** | **12.40 / 28.74** | **6.43 / 22.51** |
| H10 | 490.25 / 759.07 | 105.03 / 220.91 | 102.46 / 214.55 | 50.36 / 149.83 | 24.69 / 59.78 | 16.17 / 70.64 | **8.60 / 24.32** |
| H11 | 356.08 / 566.41 | 20.99 / 140.78 | 19.03 / 115.81 | 14.06 / 94.23 | 35.03 / 167.89 | 18.09 / 82.13 | 13.04 / 94.58 |
| H12 | 357.23 / 570.29 | 20.51 / 146.84 | 18.60 / 121.04 | 12.81 / 94.52 | 33.41 / 157.97 | 16.95 / 80.07 | 12.03 / 93.45 |
| H13 | 281.59 / 475.43 | 87.50 / 250.55 | 80.66 / 228.92 | 39.38 / 153.24 | 58.93 / 225.55 | 34.61 / 107.10 | 38.50 / 114.39 |
| H14 | 319.17 / 526.45 | 49.20 / 212.44 | 45.52 / 191.51 | 34.73 / 154.53 | 55.63 / 221.77 | 33.39 / 131.27 | 31.03 / 138.62 |
| H15 | 345.88 / 558.44 | 25.99 / 149.83 | 24.52 / 133.04 | 24.15 / 120.58 | 43.40 / 193.70 | 26.79 / 112.89 | 23.82 / 122.88 |
| H16 | 307.98 / 506.39 | 54.99 / 231.79 | 50.80 / 209.95 | 34.71 / 166.15 | 55.14 / 242.12 | 31.53 / 138.64 | 30.36 / 143.42 |
| H17 | 283.34 / 488.78 | 79.11 / 244.81 | 72.80 / 217.30 | 36.59 / 157.43 | 56.63 / 234.87 | 32.13 / 115.31 | 35.59 / 120.00 |
| H18 (uncertain) | 311.93 / 512.62 | 62.72 / 109.91 | 56.52 / 101.42 | **18.50 / 39.35** | 30.96 / 56.76 | 36.05 / 71.08 | 43.93 / 74.31 |
| H19 (uncertain) | 355.65 / 601.16 | 22.15 / 50.55 | 19.82 / 51.94 | **12.01 / 43.34** | **19.93 / 47.32** | 25.98 / 64.02 | 31.49 / 62.86 |
| H20 (uncertain) | 380.94 / 616.94 | 22.65 / 91.60 | 23.57 / 89.36 | 16.10 / 73.98 | **11.25 / 31.69** | 17.06 / 76.30 | 19.70 / 59.38 |
| H21 (uncertain) | 341.96 / 556.70 | 27.07 / 58.00 | 23.61 / 52.34 | **12.09 / 41.68** | 23.66 / 63.09 | 25.23 / 58.00 | 31.17 / 64.51 |
| H22 (uncertain) | 314.23 / 528.92 | 55.14 / 87.07 | 49.53 / 80.51 | **17.77 / 43.54** | 30.14 / 62.20 | 35.70 / 79.13 | 43.15 / 78.87 |
| H23 (uncertain) | 313.56 / 513.84 | 61.07 / 106.54 | 54.89 / 98.28 | **18.02 / 38.15** | 29.51 / 55.56 | 37.30 / 71.79 | 45.38 / 76.50 |
| H24 (uncertain) | 354.58 / 599.27 | 22.19 / 48.80 | **19.70 / 47.31** | **11.17 / 37.28** | 20.57 / 52.42 | 25.20 / 58.65 | 30.69 / 61.42 |
| H25 (uncertain) | 376.96 / 608.20 | 19.38 / 64.46 | 20.16 / 62.90 | **12.22 / 48.98** | **13.55 / 42.65** | 13.92 / 55.55 | **16.19 / 44.59** |
| H26 (uncertain) | 341.37 / 555.44 | 27.16 / 55.61 | 23.63 / 51.23 | **11.69 / 38.55** | 23.93 / 67.28 | 24.82 / 56.79 | 30.81 / 61.85 |
| H27 (uncertain) | 315.12 / 529.47 | 54.15 / 85.38 | 48.54 / 78.69 | **17.33 / 42.82** | 29.20 / 59.19 | 36.40 / 78.81 | 43.99 / 79.35 |

Passes per stage: S0 none; S1 none; S2 H9, H24; S3 H1, H5, H6, H7, H9, H18, H19, H21..H27; S4 H5,
H9, H19, H20, H25; S5 H1, H2, H6, H7, H9; S6 H4, H6, H7, H9, H10, H25. First stage passing on H1:
S3 (S5 passes H1 too; S6 fails H1 on its maximum, 52.03 mV). Capacity error where it applies is as
in v1 (`study_holdouts.csv`): S1..S3, S5, S6 +4.38 % on H3 and +0.08..+0.29 % on the Expt 4
hold-outs; S0 fails the capacity criterion on H5..H7 and H9..H12. Overlays: `study_overlay.png` (H1) and
`study_overlay_<j>.png` (H<j>), stages S0..S6 in fixed colours.

What S6 changes: the charge hold-outs that start on the other branch or from rest now pass (H4
41.29 -> 8.52 mV with S3, H10 50.36 -> 8.60 mV) and the 25 degC WLTP discharges improve slightly
(H6 9.34, H7 9.08 mV). It loses H1 (max 52.03 mV at model SOC 0.588, `study.json`) and H5, a CC
charge from SOC 0.77 straight after the first WLTP discharge (RMSE 31.52 mV against 7.83 mV for S3;
criterion 20 mV).

### 3.6 Per-bin results and the strict validity map of every stage

Per (stage, hold-out, bin) metrics: `study_bins.csv`; maps: `validity_maps.json` (`maps`) and
`engine/plant/m50t_s<k>.json` `validity`. Counted hold-outs: H1, H2, H4, H5, H6, H7, H10, H11, H12
and H13..H17 (cell 0036); not counted for any stage: H3 (aged), H8, H9 (other temperature), H18..H27
(cell type uncertain); for S0 also H5..H7 and H10..H12 (capacity error +3.08..+3.18 %). Each cell
below: **V** (validated, number of assessed counted hold-outs) or the failing counted hold-outs out
of the assessed ones.

| SOC bin | S0 | S1 | S2 | S3 | S4 | S5 | S6 |
|---|---|---|---|---|---|---|---|
| [0.0, 0.1) | 4/4 fail: H1 H2 H14 H15 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 9/10 fail: H1 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 |
| [0.1, 0.2) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 8/10 fail: H10 H11 H12 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 8/10 fail: H10 H11 H12 H13 H14 H15 H16 H17 | 8/10 fail: H2 H11 H12 H13 H14 H15 H16 H17 |
| [0.2, 0.3) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 8/10 fail: H1 H2 H10 H11 H13 H14 H16 H17 | 5/10 fail: H10 H13 H14 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 3/10 fail: H11 H12 H15 | **V** (10) |
| [0.3, 0.4) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 6/10 fail: H2 H10 H13 H14 H16 H17 | 9/10 fail: H1 H2 H11 H12 H13 H14 H15 H16 H17 | **V** (10) | 1/10 fail: H13 |
| [0.4, 0.5) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 7/10 fail: H1 H2 H10 H13 H14 H16 H17 | 9/10 fail: H1 H2 H11 H12 H13 H14 H15 H16 H17 | 1/10 fail: H1 | 2/10 fail: H13 H17 |
| [0.5, 0.6) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 8/10 fail: H1 H2 H10 H11 H12 H13 H16 H17 | 5/10 fail: H2 H10 H13 H16 H17 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 7/10 fail: H1 H2 H10 H13 H14 H16 H17 | 6/10 fail: H1 H2 H13 H14 H16 H17 |
| [0.6, 0.7) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 9/10 fail: H1 H2 H10 H11 H12 H13 H14 H16 H17 | 7/10 fail: H1 H2 H10 H13 H14 H16 H17 | 2/10 fail: H2 H10 | 10/10 fail: H1 H2 H10 H11 H12 H13 H14 H15 H16 H17 | 6/10 fail: H1 H2 H13 H14 H16 H17 | 6/10 fail: H1 H2 H13 H14 H16 H17 |
| [0.7, 0.8) | 7/7 fail: H1 H2 H13 H14 H15 H16 H17 | 12/13 fail: H1 H2 H5 H6 H7 H10 H11 H12 H13 H14 H16 H17 | 11/13 fail: H1 H2 H5 H6 H7 H10 H11 H12 H13 H16 H17 | 1/13 fail: H10 | 5/13 fail: H1 H5 H6 H7 H11 | 3/13 fail: H5 H6 H7 | 3/13 fail: H5 H13 H17 |
| [0.8, 0.9) | 8/8 fail: H1 H2 H4 H13 H14 H15 H16 H17 | 13/14 fail: H1 H2 H4 H5 H6 H7 H10 H11 H12 H13 H14 H16 H17 | 11/14 fail: H1 H2 H4 H5 H6 H7 H10 H13 H14 H16 H17 | 2/14 fail: H4 H10 | 10/14 fail: H1 H2 H4 H6 H7 H10 H11 H14 H16 H17 | 4/14 fail: H1 H2 H4 H5 | 1/14 fail: H5 |
| [0.9, 1.0) | 8/8 fail: H1 H2 H4 H13 H14 H15 H16 H17 | 11/14 fail: H1 H2 H4 H5 H6 H7 H10 H13 H14 H16 H17 | 10/14 fail: H1 H2 H4 H5 H6 H7 H10 H13 H16 H17 | 10/14 fail: H1 H2 H4 H6 H7 H10 H13 H14 H16 H17 | 11/14 fail: H1 H2 H6 H7 H11 H12 H13 H14 H15 H16 H17 | 11/14 fail: H1 H2 H6 H7 H11 H12 H13 H14 H15 H16 H17 | 1/14 fail: H5 |

Validity maps (rule "strict-per-bin v2", temperature 25..25 degC):

| stage | validated bins and C-rate range | evidence (counted hold-outs assessed) | coverage | empty |
|---|---|---|---|---|
| S0 | none | - | 0 | true |
| S1 | none | - | 0 | true |
| S2 | none | - | 0 | true |
| S3 | none | - | 0 | true |
| S4 | none | - | 0 | true |
| S5 | [0.3, 0.4): -1.4979..+0.5088 C | H1, H2, H10, H11, H12, H13, H14, H15, H16, H17 | 0.2006697 | false |
| S6 | [0.2, 0.3): -1.4973..+0.5094 C | H1, H2, H10, H11, H12, H13, H14, H15, H16, H17 | 0.2006687 | false |

Per-bin RMSE / max [mV] of five counted hold-outs for S3, S5 and S6 (`study_bins.csv`; "-" = less
than 60 s in the bin):

| bin | S3 H1 | S3 H2 | S3 H10 | S3 H11 | S3 H13 | S5 H1 | S5 H2 | S5 H10 | S5 H11 | S5 H13 | S6 H1 | S6 H2 | S6 H10 | S6 H11 | S6 H13 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| [0.0, 0.1) | 125.54 / 243.25 | 18.81 / 47.39 | 153.79 / 216.88 | 68.27 / 243.47 | 207.17 / 329.85 | 126.80 / 227.10 | 46.31 / 63.16 | 91.17 / 233.03 | 48.67 / 200.69 | 154.04 / 266.64 | 60.35 / 127.77 | 24.18 / 44.27 | 65.51 / 327.95 | 90.84 / 292.53 | 164.93 / 280.42 |
| [0.1, 0.2) | 11.25 / 18.04 | 7.11 / 16.72 | 85.53 / 149.83 | 26.72 / 94.23 | 89.90 / 153.24 | 8.21 / 19.28 | 17.93 / 29.01 | 29.47 / 70.64 | 28.23 / 82.13 | 58.61 / 107.10 | 14.40 / 29.85 | 26.06 / 32.70 | 18.15 / 24.32 | 26.07 / 94.58 | 52.04 / 114.39 |
| [0.2, 0.3) | 14.03 / 17.77 | 16.15 / 20.14 | 56.95 / 66.26 | 13.83 / 31.21 | 36.52 / 58.84 | 9.81 / 15.42 | 5.43 / 8.92 | 17.94 / 25.34 | 21.41 / 38.97 | 13.50 / 32.80 | 1.19 / 2.39 | 4.68 / 6.94 | 5.42 / 11.53 | 14.99 / 31.30 | 11.04 / 22.66 |
| [0.3, 0.4) | 12.31 / 22.26 | 23.27 / 25.90 | 31.43 / 45.02 | 10.99 / 33.19 | 21.90 / 32.90 | 13.34 / 18.96 | 10.35 / 13.62 | 7.04 / 14.16 | 16.59 / 36.65 | 13.97 / 23.04 | 4.94 / 9.11 | 4.61 / 7.36 | 9.40 / 11.81 | 8.46 / 28.32 | 27.03 / 38.13 |
| [0.4, 0.5) | 21.42 / 22.10 | 28.34 / 30.52 | 35.86 / 46.16 | 11.52 / 33.76 | 28.90 / 39.84 | 23.16 / 25.15 | 10.96 / 14.62 | 6.59 / 13.64 | 18.98 / 37.62 | 19.65 / 31.30 | 8.29 / 9.73 | 8.57 / 20.07 | 4.48 / 5.43 | 8.33 / 23.97 | 34.45 / 49.20 |
| [0.5, 0.6) | 14.29 / 30.71 | 31.97 / 32.90 | 51.62 / 54.39 | 11.68 / 33.74 | 38.27 / 46.29 | 21.63 / 47.11 | 24.00 / 39.49 | 20.33 / 23.31 | 12.99 / 30.92 | 42.79 / 57.92 | 17.81 / 52.03 | 32.84 / 42.40 | 2.49 / 5.21 | 8.66 / 26.84 | 53.23 / 62.56 |
| [0.6, 0.7) | 19.31 / 29.30 | 20.83 / 30.60 | 47.14 / 54.36 | 11.43 / 33.42 | 18.68 / 31.78 | 33.21 / 41.29 | 33.75 / 41.85 | 12.20 / 19.73 | 8.93 / 20.08 | 53.47 / 64.46 | 37.00 / 43.95 | 37.57 / 44.52 | 7.94 / 10.70 | 13.33 / 27.80 | 57.67 / 67.26 |
| [0.7, 0.8) | 10.18 / 23.90 | 5.28 / 9.63 | 30.30 / 34.84 | 9.98 / 31.27 | 18.91 / 32.24 | 15.94 / 30.89 | 16.13 / 30.34 | 12.97 / 19.79 | 15.15 / 32.94 | 18.52 / 35.49 | 9.86 / 22.00 | 12.20 / 22.86 | 6.49 / 10.64 | 5.28 / 21.42 | 25.55 / 45.82 |
| [0.8, 0.9) | 13.43 / 16.82 | 13.12 / 16.46 | 40.65 / 46.45 | 7.95 / 31.62 | 8.30 / 16.23 | 23.28 / 30.84 | 22.96 / 30.29 | 8.85 / 17.97 | 16.37 / 35.28 | 9.31 / 20.68 | 8.72 / 18.59 | 8.41 / 18.04 | 3.72 / 7.10 | 7.55 / 24.36 | 10.55 / 20.32 |
| [0.9, 1.0] | 25.78 / 38.49 | 25.16 / 37.58 | 30.48 / 52.40 | 13.24 / 24.45 | 25.31 / 44.26 | 35.54 / 50.09 | 34.92 / 49.20 | 14.20 / 29.23 | 27.65 / 36.19 | 32.70 / 53.37 | 7.92 / 18.05 | 7.31 / 16.70 | 6.44 / 10.10 | 5.79 / 23.75 | 7.15 / 21.30 |

Reading the maps:
- S3, the v1 shipped stage, validates no bin under the strict rule. The full CC-CV charge H10 fails
  it in every bin; the counted Oxford cell 0036 (H13..H17) fails it in most bins.
- S6 failing counted hold-outs from SOC 0.2 up: none in [0.2, 0.3), H13 in [0.3, 0.4), H13 and
  H17 in [0.4, 0.5), six (H1, H2, H13, H14, H16, H17) in [0.5, 0.6) and [0.6, 0.7) (H1, H2 RMSE
  37.00 / 37.57 mV in [0.6, 0.7)), H5, H13 and H17 in [0.7, 0.8), only H5 in [0.8, 0.9) and
  [0.9, 1.0]. S6 has the fewest failures of all stages only in [0.2, 0.3), [0.8, 0.9) and
  [0.9, 1.0]; S5 has fewer in [0.3, 0.5) (0 and 1) and S3 fewer in [0.5, 0.8) (5, 2 and 1).
- The C-rate range of both validated bins comes from the Oxford profiles of cell 0036 (peak
  discharge -7.2796 A in H13, `study.json`) and their regen; no Imperial hold-out reaches it in those
  bins.

### 3.7 Shipped stage (rule 3, `engine/plant/shipped_stage.json`)

**S5 is shipped.** Coverage by stage: S1..S4 0; S5 0.20066968; S6 0.20066873 (one validated bin
each). S5 has the largest coverage and is shipped with `validity.empty = false` and the single
validated bin SOC [0.3, 0.4), -1.4979..+0.5088 C at 25 degC. The two coverages agree to five significant digits:
both bins have the same ten counted hold-outs and nearly the same extreme currents, the difference
is above the 1e-12 tie tolerance, and the rule was applied as fixed. A wider tie tolerance would
still ship S5, because ties go to the lower stage number; S6 is not shipped under any tolerance,
and either way the closed loop has one validated SOC bin. H1 passes for S3 and S5
(`h1_pass_stages`), which only matters for the empty-map fallback that did not apply. The decision
text written by `select_shipped_stage` (`basis`) prints enough decimals to tell the two stages
apart and names the runner-up: "S5 has the largest validated coverage, 0.200670 (1 validated
bin); next S6 0.200669 (1 validated bin), 9.5e-07 lower" (the files of the 2026-11-02 regeneration
read "S5 has the largest validated coverage 0.2007 (1 bins)", which made the decision look like a
tie; the regeneration of 2026-11-03 changed only this text).

The shipped stage rests on the rule-4 decision (section 3.4, `rule4_sensitivity` in
`shipped_stage.json`): with Oxford cell 0036 counted, as recorded, rule 3 ships S5 with its one
bin; with no Oxford cell counted it would ship S6 with 3 validated bins (SOC 0.2..0.5, coverage
0.5405); with all three Oxford cells counted no stage would validate a bin and S3 would ship with
an empty map. The decision was fixed before any model result and is applied as recorded.

Consequence for the closed loop: an outcome claim is gated as inside only while every cell of every
group stays in SOC 0.3..0.4 within -1.4979..+0.5088 C (`bms_core.oracle.plant_validity`); outside
it, the gate reports PLANT_OUT_OF_VALIDITY (PLANT_UNVALIDATED is reserved for a stage with an empty
map, such as S3 used by the example scenarios).

### 3.8 Cell-to-cell spread v2 (`runs/ident_m50t_spread/`, `engine/plant/m50t_spread.json`)

`run_m50t_spread` now also fits two RC pairs on every BoL cell's GITT25 (25 cells: Expt 5 A..H, Expt 1
A B D E F J K L M, Expt 4 A..H). The one-pair values (capacity, R0, R1, tau1) are unchanged
from v1 (`before_v2_2026-11-02/plant_m50t_spread.json`). Two-pair values at SOC 0.5 (log
`spread_v2.log`, `spread.json`):

| group | n | R1 [mOhm] (std %) | R2 [mOhm] (std %) | tau1 [s] (std %) | tau2 [s] (std %) | R1 + R2 [mOhm] (std %) | R-weighted tau [s] (std %) |
|---|---|---|---|---|---|---|---|
| Expt 5 (0-100) | 8 | 14.88 (1.37) | 8.84 (2.29) | 63.3 (1.76) | 638 (1.92) | 23.72 (1.45) | 278 (2.36) |
| Expt 1 (0-30) | 9 | 14.78 (2.76) | 8.78 (2.84) | 62.7 (3.16) | 634 (1.77) | 23.56 (2.70) | 276 (1.37) |
| Expt 4 | 8 | 14.74 (2.79) | 8.81 (3.36) | 62.5 (2.96) | 647 (1.97) | 23.55 (2.87) | 281 (2.13) |
| all | 25 | 14.80 (2.35) | 8.81 (2.76) | 62.8 (2.66) | 640 (1.99) | 23.61 (2.36) | 278 (2.08) |

`m50t_spread.json` gains `rc_pct_std` 2.356 (spread of R1 + R2: one job percent deviation `rc_pct`
scales every RC resistance of a cell) and `tau_pct_std` 2.076 (spread of the R-weighted time
constant (R1 tau1 + R2 tau2) / (R1 + R2): `tau_pct` scales every time constant), plus `two_rc`
{r1 2.345, r2 2.758, tau1 2.656, tau2 1.992 %}. Kept: capacity_pct_std 0.387, r0_pct_std 1.582,
r1_pct_std 2.857, tau1_pct_std 2.753 (one pair).

### 3.9 Limitations and physically odd findings (v2)

- **The counted Oxford cell is the worst-fitting one.** Cell 0036 (H13..H17), the only Oxford cell
  counted by rule 4, fails every stage (S3 core RMSE 24.15..39.38 mV), while the two uncertain cells
  0047/0048 pass S3 on 9 of 10 records. Cell 0036 delivered 4.6141 Ah against the model's 4.8600 Ah,
  so the Coulomb-counted model SOC runs ahead of the cell towards the end of each profile (likely
  cause of its low-SOC errors; not tested). Rule 4 counted the cell that differs most from the Imperial
  M50T reference capacity, because the rule tests "not M50-like" rather than "M50T-like".
- **The shipped stage hangs on that one classification.** S5 and its one-bin map follow from
  counting cell 0036. With no Oxford cell counted, S6 would ship with 3 validated bins (SOC
  0.2..0.5, coverage 0.5405); with all three Oxford cells counted, no stage validates a bin and
  every outcome claim would be INCONCLUSIVE (section 3.4, `rule4_sensitivity`). The decision was
  fixed before any model result and is kept; the report prints the same three cases in section 1c
  next to the decision.
- **S5/S6 fail around SOC 0.5..0.7 on 0.5C discharges.** S5 and S6 fail H1 and H2 in [0.5, 0.7)
  (S6 H1 RMSE 37.00 mV in [0.6, 0.7)), where S3 passes H1. The two-pair fit is not smooth there
  (`study.json` `pulse_fit.two_rc`): from relaxation SOC 0.6294 to 0.7941 tau1 falls from 54.4 to
  13.9 s and tau2 from 1688.9 to 192.7 s, and at 0.8353 they return to 89.9 / 802.7 s; S6 inherits
  the S5 dynamics (likely cause; not tested).
- **S6 Mmax alternates between knots** (1.49, 20.7, 1.91, 18.7, 12.4, 0 mV at SOC 0.2..0.7) and is
  151 mV at SOC 0 and 39 mV at SOC 1. Physical hysteresis of a Si-graphite cell should vary smoothly;
  the knots absorb the rate-dependent RC error between the C/10 discharge and the 0.3C charge, and
  the end values absorb the pseudo-OCV at SOC 0 and the start of the C/10 discharge. A stronger
  smoothness penalty raised the fit residual on the fitting records (probe only, not shipped).
- **The rate is identified from full reversals only.** Both fitting records reverse h at the SOC
  ends; no fitting record reverses in mid-SOC. The rate is 44.53 (36.91 with the GITT25 pulse train
  added). H5, a charge from SOC 0.77 straight after a WLTP discharge (no rest, h0 = -1), fails S6
  with an RMSE of 31.52 mV (criterion 20 mV; its max |error| of 38.66 mV is within 50 mV) while S3
  (discharge-branch OCV) fits it with an RMSE of 7.83 mV (`study_holdouts.csv`): either the cell
  stays near the discharge branch on a short partial reversal, or the unrelaxed slow polarisation
  of the preceding discharge (the model starts relaxed) explains it (not tested). The one-state
  model has no minor loops.
- **Instantaneous hysteresis is fixed at 0** because R2026a cannot initialise a parallel group with a
  nonzero instantaneous term; the closed loop rejects it (`bms_engine:runJob:instantaneousHysteresis`).
- **The plant hysteresis start state is +1.** Correct for any scenario that starts after a full
  charge; a scenario that starts after a discharge must set `pack.initial_hysteresis_state = -1`.
- **The shipped map is one SOC bin.** Rule 3 picks S5 over S6 on the sixth significant digit of the coverage;
  most closed-loop outcome claims (COV at the top, CUV at the bottom) will be INCONCLUSIVE
  (PLANT_OUT_OF_VALIDITY). In the latest closed-loop suite (`runs/SUITE-B-20261103-164352`,
  `suite_result.json`) 6 of the 7 outcome-bound checks (CHK-OUTCOME-BOUND) are INCONCLUSIVE: the
  three on S5 (SCN-CL-COV-SAFE-01, SCN-CL-CUV-SAFE-01, SCN-CL-OCC-VALIDITY-DEMO-01) with
  PLANT_OUT_OF_VALIDITY, and the three examples that pin S3, whose map is empty (SCN-COV-CL-301,
  SCN-OCD-CL-302, SCN-COV-CL-303), with PLANT_UNVALIDATED. The seventh, the positive control
  SCN-CL-OCD-VALIDITY-INSIDE-01, stays inside the validated bin and is judged PASS (lowest group
  voltage 3.4154 V against the 2.0 V bound, far from the limit).
- **Bottom bin [0, 0.1) fails for every stage and every counted hold-out** that reaches it: the C/10
  pseudo-OCV below about 5 % SOC (the rested cell sits near 2.94 V, the C/10 curve ends at 2.5 V)
  and the flat RC tables below SOC 0.0136. The refined breakpoints make the end-region maxima of
  H10..H12 larger (section 3.2).
- **Temperature.** No temperature dependence: the plant files have a temperature axis (0, 25 and
  45 degC, `temp_bp_k`), but its 0 and 45 degC columns are copies of the identified 25 degC column
  (`notes` of `engine/plant/m50t_s<k>.json`); H8 (10 degC) fails every stage; H9 (40 degC) passes
  several but is not counted.
- **Ageing.** H3 (after 78 cycles) fails every stage; its capacity error is the ageing of the cell.
- **One identification cell.** Everything is identified on Expt 5 cell D; the Expt 4 and Oxford
  hold-outs and the 25-cell spread show how far other cells are from it.
- `jsonencode` writes 1-element struct arrays as JSON objects; readers must accept both. The plant
  `validity.map` and `validity.bins` are always written as arrays.

## 4. Hold-outs H1..H12 (never used for fitting)

| id | label | record | samples | duration [s] | soc0 | h0 | capacity reference [Ah] | capacity check | flags |
|---|---|---|---|---|---|---|---|---|---|
| H1 | GITT 5-pulse (BoL, cell D) | Expt 5 RPT0 5-pulse GITT, pulse segment | 91056 | 43124 | 1.0000 | +1 | 4.8600 (fitting capacity) | n/a | **primary**, discharge |
| H2 | 0.5C discharge (BoL, cell D) | Expt 5 RPT0 0.5C discharge | 6896 | 6893 | 1.0000 | +1 | 4.8600 (fitting capacity) | n/a | discharge |
| H3 | Hybrid CC-pulse 0.5C (RPT1, after 78 cycles, cell D) | Expt 5 RPT1 hybrid CC-pulse 0.5C | 66002 | 6567 | 1.0000 | +1 | 4.6562 (RPT1 C/10) | applies | **aged**, discharge |
| H4 | charge 0.3C partial (BoL, Expt 5 cell D) | initial CC-CV charge + rest of the RPT0 25-pulse GITT file | 5868 | 11802 | 0.8186 | +1 | 4.8600 (fitting capacity) | n/a | charge |
| H5 | charge 0.3C CC to 4.2 V, no CV (Expt 4 cell D, set 1) | `first_charge` | 2090 | 2088 | 0.7731 | -1 | 4.8460 | applies | charge |
| H6 | drive cycle WLTP (Expt 4 cell D, set 1, 25 degC) | `first_discharge` | 3809 | 3804 | 1.0000 | +1 | 4.8460 | applies | mixed |
| H7 | drive cycle WLTP (Expt 4 cell E, set 1, 25 degC) | `first_discharge` | 3809 | 3804 | 1.0000 | +1 | 4.8505 | applies | mixed |
| H8 | drive cycle at 10 degC (Expt 4 cell B) | `first_discharge` | 3809 | 3804 | 1.0000 | +1 | 4.8562 | applies | **other_temperature**, mixed |
| H9 | drive cycle at 40 degC (Expt 4 cell F) | `first_discharge` | 3809 | 3804 | 1.0000 | +1 | 4.8532 | applies | **other_temperature**, mixed |
| H10 | charge 0.3C CC-CV full (Expt 4 cell D, set 1) | `first_full_charge` | 13707 | 13701 | 0.0180 | -1 | 4.8460 | applies | charge |
| H11 | drive cycle WLTP to 2.5 V (Expt 4 cell D, set 1, 25 degC) | `first_full_discharge` | 25210 | 25195 | 1.0000 | +1 | 4.8460 | applies | mixed |
| H12 | drive cycle WLTP to 2.5 V (Expt 4 cell E, set 1, 25 degC) | `first_full_discharge` | 25444 | 25429 | 1.0000 | +1 | 4.8505 | applies | mixed |

H4 starts from a rest at 4.0476 V, charges 0.8817 Ah at 0.3C to the CV cut-off, then rests 7260 s;
soc0 = 1 - 0.8817 / 4.8600 = 0.8186; it ends one sample before the S2/S3/S5 fitting range of the
same file. H5 is a CC-only 0.3C charge to 4.2 V right after the first WLTP discharge (soc0
forward-anchored). H6..H9 are a 5 A step of 250 mAh plus one 3600 s WLTP pass from the rested full
state. H11/H12 run WLTP to the 2.5 V cut-off right after a CV cut-off; H10 is the CC-CV charge after
H11 from 2.626 V (soc0 end-anchored). Details per segment: `checks.json` `expt4_records`. Expt 4
capacity references (`fit_ocv` on each cell's RPT0 0.1C) equal the Performance Summary values within
1e-4 relative (asserted by the test).

## 5. Leakage guard

`provenance.json` lists every file with its SHA-256, the index range and the time range used for
fitting, for each hold-out (H1..H27) and as a capacity reference. Same-file fitting/hold-out pairs
are checked for overlap; two exist and both are disjoint (`overlap_check.passed = true`,
`pairs_checked = 2`):
- GITT25 file (sha256 `9bffee10dfc4...`): S2/S3/S5 fit 11922.1..128312.6 s, H4 120.1..11922.0 s (gap
  0.100 s).
- GITT5 file (sha256 `12c274f79d0a...`): S4/S6 fit (charge segment) 120.1..21356.1 s, H1
  21356.4..64480.7 s (gap 0.250 s).

The S6 fit uses only the C/10 discharge and the GITT5 charge segment, both already fitting data; its
sensitivity run adds the GITT25 fitting range. No Expt 4 or Oxford file is used for fitting.
`test_ident_m50t_real.m` re-checks every same-file pair.

## 6. How to re-run

Prerequisites: MATLAB R2026a, the data sets under `C:\Work\BMS_SILS\data\` (or `BMS_SILS_DATA`):
`zenodo_7235858`, `zenodo_10637534` (Expt 4 set 1 `.mpr` of cells B, D, E, F converted with
`tools/convert_mpr.py`), `zenodo_23627601` (`Battery_Digital_Twin.zip` and its lg_m50 data
members extracted next to it). `py -3.12 tools\get_data.py` gets, checks, extracts and converts
them in one command (README, "Public measurement data (not in git)"). The study and the tests read
the Oxford records with `oxford2026(..., Extract = false)`: the data folder is read-only input, so a
missing member stops them with a pointer to `tools\get_data.py` instead of being extracted there
(`oxford2026` called directly still extracts by default).

The rule-4 decision is read from `runs/ident_m50t_cellD/oxford_cell_type.json` (option
`Rule4File`, the same file whatever `OutDir` is), never rewritten, and copied byte for byte into
`OutDir`; it is computed from the data only when that record is missing, e.g. on a fresh clone
(`runs/` is not in git). `engine/tests/test_data_oxford.m` checks that the computation reproduces
the recorded decision.

Study (writes `runs/ident_m50t_cellD/`, copies `m50t_s1..s6.json` with the derived maps and
`shipped_stage.json` to `engine/plant/`; the first v2 generation took 177.5 s,
`logs/ident_m50t_study_v2.log`, the canonical regenerations 186.8 s on 2026-11-02 and 236.1 s on
2026-11-03, `logs/canonical_regeneration_2026-11-02.log` and `..._2026-11-03.log`), then the spread
(writes `runs/ident_m50t_spread/` and `engine/plant/m50t_spread.json`; 94.3 s in the canonical
regeneration of 2026-11-02, `spread.json` `elapsed_s`):

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); bms_engine.ident.run_m50t_study(); bms_engine.ident.run_m50t_spread()"
```

Tests (one MATLAB process each):

```powershell
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_synthetic.m')"
& "C:\Program Files\MATLAB\R2026a\bin\matlab.exe" -batch "cd('C:/Work/BMS_SILS/bms_sils'); addpath('engine'); run('engine/tests/test_ident_m50t_real.m')"
```

**Deterministic plant files.** The 8 files in `engine/plant/` (`m50t_s1..s6.json`,
`shipped_stage.json`, `m50t_spread.json`) hold no wall-clock time and no machine-dependent path, so
a regeneration from unchanged code and data gives the same bytes whatever `OutDir` and `PlantDir`
are. Instead of a creation time, `identified_from` of `m50t_s<k>.json` records the generator
(`bms_engine.ident.run_m50t_study`), the repo-relative study folder `runs/ident_m50t_cellD` and study
file, the options (`SocRange`, `Cell`, `IncludeOxford`, `Criteria`, `PulseFit`), the data set DOIs
(`dataset_doi` the fitting data set 7235858, which also gives H1-H4; `holdout_dataset_dois` the
other data sets that give hold-outs, 10637534 and 23627601; `reference_dataset_dois` the rule-4
LG M50 reference 4032561, which gives no hold-out),
35 inputs with their role and SHA-256 (3 fitting records, the 27 hold-outs and 5 capacity
references; 29 distinct files), the content of the rule-4 decision (record,
criterion version, counted and `cell_type_uncertain` cells, `derived_by`), the first stage passing
H1 and the shipped stage. `m50t_spread.json` records `bms_engine.ident.run_m50t_spread`,
`runs/ident_m50t_spread`, its options and the SHA-256 of the C/10 and 25-pulse GITT files of each of
the 25 cells. `shipped_stage.json` has no creation time and carries `rule4_sensitivity`. The
creation times stay in `runs/`: `study.json`, `provenance.json`, the study `README.md` and
`spread.json`. Run records name the plant file by its SHA-256 (`result.json` `cell_file_sha256`).

Last results:
- `test_ident_synthetic.m`: "identification self-test PASS" (`logs/test_ident_synthetic_v2.log`;
  the reruns of 2026-11-02 and 2026-11-03 after the regenerations printed the same Part B-D
  numbers, `logs/test_ident_synthetic_2026-11-03.log`).
- `test_ident_m50t_real.m` now writes study, spread and plant files into a fresh temporary folder
  and never writes `engine/plant` or `runs/`. It checks (a) that every file in `engine/plant` and
  the recorded rule-4 decision have the same SHA-256 before and after the test and (b) that the 8
  regenerated plant files are byte-identical to the committed ones; besides the earlier assertions
  it checks the rule-4 sensitivity against an independent recomputation, the full citations, that
  every list is a JSON array, and that no plant file holds a wall-clock field or a machine path.
  Its runs after the canonical regenerations passed: "M50T real-data identification test PASS
  (7 stages x 27 hold-outs, shipped S5, 25 spread cells; committed plant reproduced byte for byte;
  300 s)" on 2026-11-02 (`logs/test_ident_m50t_real_final_2026-11-02.log`) and the same line with
  329 s on 2026-11-03 against the files of that day's regeneration
  (`logs/test_ident_m50t_real_final_2026-11-03.log`); `logs/test_ident_m50t_real_v2.log` is the
  first v2 run, which still wrote into `runs/` and `engine/plant`. These console logs are local
  evidence (`runs/` is not in git).

A new identification result makes the closed-loop scenario snapshot stale (the generator reads
`engine/plant/shipped_stage.json`, the shipped stage's validity and `m50t_spread.json`); regenerate
it with `python -m bms_core generate-b --reqset requirements/REQSET-M50T-3S4P-V0.yaml`.
