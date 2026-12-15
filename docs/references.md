# References used in this repository

Every document, dataset and standard the platform's requirements, plant model, methods or
evidence refer to. Keep this list current when a new source is used; reports cite from here.

## 1. Cell specification (cited; the PDF is not in the repository)

- LG Chem, *INR21700 M50T Product Specification*, Rev. 0, 2018-07-16 (document no. LRB-PS-CY18.2Wh-M50T).
  Used for these values only: charge/discharge voltage limits (4.20 V / 2.50 V), protection references
  (4.25 V / 2.00 V), continuous current limits per temperature region with those regions (given in mA:
  0.3C = 1,455 mA, i.e. 1C = 4,850 mA), and for the datasheet baseline S0 the nominal energy (18.2 Wh),
  the nominal voltage (3.63 V) and the AC impedance, and for the thermal model the maximum weight (70.0 g).
  It states no capacity in Ah (18.2 Wh / 3.63 V = 5.01 Ah); the 5.0 Ah of the S0 datasheet baseline
  (`engine/+bms_engine/m50t_cell_params.m`) is a nominal value, not one printed in this document. The
  identified cell models S1 to S7 take nothing from it (section 2). Cited in
  `requirements/REQSET-M50T-3S4P-V0.yaml` (every threshold's `source`) and in `bms_core/recommend.py`.
  The values and their pages: `references/M50T_SPEC_REFERENCE.md`. The PDF was kept in the repository
  until 2026-12-14 and removed before the repository was made public (its pages carry LG Chem's
  "CONFIDENTIAL" marking).

## 2. Public measurement datasets and their papers (CC BY 4.0 unless noted)

| dataset | DOI | paper |
|---|---|---|
| Imperial College London, M50T RPT data of the cycle-ageing study (archive `Battery Degradation Data.zip`; LG M50T = LG GBM50T2170; 25 degC RPTs: 0.1C and 0.5C discharges, 25- and 5-pulse GITT, hybrid CC-pulse; extracted capacities and 0.1 s resistances). **Used for the plant identification** (`docs/identification_m50t.md`): fitting data of S1-S7 and hold-outs H1-H4 | Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: "Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes" [data set]. Zenodo. https://doi.org/10.5281/zenodo.7235858. Licence CC BY 4.0. | Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., "Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes", *ACS Applied Energy Materials* 5 (2022) 13367-13376, 10.1021/acsaem.2c02047 |
| Imperial College London, `Battery_Degradation_Data_example_notebook.ipynb` (one file of this name on 10637534 and one inside the 7235858 archive; the two copies differ): the authors' own reading of the CSV layout (Time (s), Voltage (V), Current (mA), Charge (mA.h), Temperature (degC); RPT and test-type folder layout); current negative on discharge as in the CSV files | part of 10.5281/zenodo.10637534 and 10.5281/zenodo.7235858 | format reference for `engine/+bms_engine/+data/imperial_rpt.m` (column mapping by header name, sign convention) |
| Imperial College London, comprehensive M50T cycle-ageing data, Expt 4 (WLTP drive-cycle ageing, control; archive `Expt 4 - Drive Cycle Aging (Control).zip`, LG M50T = LG GBM50T2170). **Used for the plant identification** (`docs/identification_m50t.md`): drive-cycle and charge hold-outs H5-H12 (ageing set 1 raw BioLogic `.mpr` of cells B, D, E, F, converted by `tools/convert_mpr.py`), their RPT0 C/10 capacity references, the M50T references of the rule-4 Oxford cell-type decision, and the RPT0 records of the 8 Expt 4 cells as extra BoL cells in the 25-cell spread | Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: "Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells" [data set]. Zenodo. https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0. | Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., "Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells", *Journal of Power Sources* 603 (2024) 234185, 10.1016/j.jpowsour.2024.234185 |
| Imperial College London, cell cooling coefficient data, base-cooled LG M50T (optional thermal) | 10.5281/zenodo.6421061 | Marzook M.W. et al., thermal evaluation of lithium-ion cells (cell cooling coefficient), 2022 |
| Oxford Brookes University, motorsport battery digital twin with LG M50T laboratory data (archive `Battery_Digital_Twin.zip`, `data/laboratory/lg_m50/measured/`: 3 cells x 5 dynamic profiles at 25 degC). **Used for the plant identification** since model v2 (`docs/identification_m50t.md` sections 3.3-3.4): hold-outs H13-H27; rule 4 counts only cell 0036 as M50T, cells 0047 / 0048 are reported as `cell_type_uncertain`. Zenodo lists the record as resource type Software; the archive README licenses its code under MIT; only the measured data is used | Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte [data set]. Zenodo. https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0. | article of the same title, submitted for publication (record README) |
| Mendeley Data, 4-cell parallel ladder (M50T, module validation) | 10.17632/zh58byr53c.2 | Piombo G. et al., *Data in Brief* (2024) |
| Warwick WMG, LG M50 constant-current data (cross-check; since model v2 also the LG M50 reference of the rule-4 Oxford cell-type decision, never fitted) | Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E. (2020). Experimental data for "Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models" [data set]. Zenodo. https://doi.org/10.5281/zenodo.4032561. Licence CC BY 4.0. | Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E., "Development of experimental techniques for parameterization of multi-scale lithium-ion battery models", *J. Electrochem. Soc.* 167 (2020) 080534, 10.1149/1945-7111/ab9050 |
| CTU Prague, LG M50LT dynamic tests (cross-check); data set by Klusoňová N., Bouzek K., Paušová Š. (Zenodo record creators) | 10.5281/zenodo.17348838 | Klusoňová N., Kekula F., Kasper J., Zemen J., Sadil J., Knap V., "Impact of particle size distribution on the behaviour of lithium-ion batteries under dynamic operation", *Monatshefte für Chemie* 157 (2026) 869-876 (online 2025-12-29), 10.1007/s00706-025-03422-5 |
| Warwick WMG, calendar-ageing dataset "LGM50" (deferred: cell type to confirm) | 10.5281/zenodo.14577286 | AK J., Widanage W.D., *Applied Energy* (2025), 10.1016/j.apenergy.2024.125221 |
| Imperial College London, parallel-connected pack ageing (Kokam; method reference only) | 10.5281/zenodo.10207731 | Naylor Marlow M., Wu B., 2023, 10.21203/rs.3.rs-2535223/v1 |

The citations of the four data sets the identification uses (7235858, 10637534, 23627601,
4032561) are written exactly as the engine writes them (`engine/+bms_engine/+data/citation.m`):
in the plant files' `source`, in `runs/ident_m50t_cellD/provenance.json` (`citation`,
`datasets[].citation`) and the study `README.md`, and, for the two Imperial sets, in
`runs/ident_m50t_spread/spread.json` and `engine/plant/m50t_spread.json` (`citation`). There each
citation ends "Licence CC BY 4.0 (<what the set is used for>)." The creator lists are those of the
Zenodo records (https://zenodo.org/api/records/<id>), complete; Zenodo lists "Offer, Gregory J"
on 7235858 and "Offer, Gregory" on 10637534, hence "Offer G.J." and "Offer G.". The papers keep
their own author lists (column 3). The licence text is https://creativecommons.org/licenses/by/4.0/;
the citation strings name the licence but carry no link, so give that link next to them wherever they
are reproduced (slides, reports), and say that the results are derived from the data (CC BY 4.0
section 3(a)(1)).

Survey of all Zenodo records mentioning the LG M50 family: `docs/data_sources.md`
(method and full table) and `reports/zenodo_survey_2026-10-31.json` (raw metadata; it keeps at
most four creators per record).

## 3. Standards and guidance (applied as engineering practice, no conformity claim)

- ISO 26262-6:2018 (software unit verification methods, structural coverage), ISO 26262-8:2018
  (verification independence, confidence in software tools), tailored in
  `references/SAFETY_STANDARDS_TAILORING_NOTES.txt` and mapped to evidence in `docs/standards_evidence_map.yaml`.
- Automotive SPICE 4.0, SWE.4 / SWE.5 / SWE.6 / SUP.8 (same two files).
- UN Regulation No. 100 (charge-related test conditions referenced for the 1/3C charge scenario idea).
- Disclaimer text: `PROJECT_DIRECTION.md`.

## 4. Tools and their documentation

- MathWorks R2026a: Simscape Battery (`batteryCell`, `batteryParallelAssembly`, `buildBattery`,
  per-cell percent-deviation parameters), Simulink C Caller and custom-code coverage
  (`SimAnalyzeCustomCode`, `CovEnable`, `cvhtml`, `cvload`), MATLAB Engine for Python,
  `galvani` 0.5.0 (Bio-Logic .mpr reader, Python, https://github.com/echemdata/galvani, GPLv3+; used
  unmodified as an installed package by `tools/convert_mpr.py` to convert the Expt 4 `.mpr` files of
  Zenodo 10637534).
- Microsoft Visual C++ 2022 (MSVC x64) with `/Brepro` for reproducible DUT builds.
- Python packages pinned in `requirements.txt`.

## 5. Industry context consulted for the DUT boundary (plan research, 2026-10)

- Virtual-ECU practice (dSPACE V-ECU level 1, Vector vECU level 1) and open BMS firmware (foxBMS):
  application-layer SIL with HAL/AFE stubbed, which fixes the DUT boundary used here
  (`docs/dut_interface.md`, `docs/architecture.md`).
- Texas Instruments BQ76952 / BQ41Z50 datasheets: AFE-level protections and the OTC/OTD/UTC/UTD
  naming used for the charge-/discharge-specific temperature channels listed as a stretch item.
