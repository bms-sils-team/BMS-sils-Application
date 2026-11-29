# Public measurement data for the M50T plant model (kept OUTSIDE the repo in ../data)

The datasets below are used to identify and validate the LG INR21700-M50T cell model.
They are excluded from the repository (`.gitignore`: `data/`). One command gets them:
`py -3.12 tools\get_data.py` downloads (or, with `--source`, copies from a teammate's data root)
the files listed in `data_manifest.yaml` into the data root (`C:\Work\BMS_SILS\data\<folder>\`,
or `BMS_SILS_DATA`), checks them against the manifest, extracts the members used and converts the
Expt 4 `.mpr` files; the README section "Public measurement data (not in git)" lists its options.
`python tools/verify_data.py` checks the copies at any time (SHA-256 against the manifest).

All records are CC BY 4.0 unless noted (licence text: https://creativecommons.org/licenses/by/4.0/):
cite the dataset DOI, its authors and the linked paper, name the licence with that link and say that
the results are derived from the data, in every report and presentation that uses results derived
from them. The four data sets
the identification uses are cited exactly as the engine writes them into its outputs:

- Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: "Lithium-ion battery degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes" [data set]. Zenodo. https://doi.org/10.5281/zenodo.7235858. Licence CC BY 4.0.
- Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: "Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells" [data set]. Zenodo. https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0.
- Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte [data set]. Zenodo. https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0.
- Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E. (2020). Experimental data for "Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models" [data set]. Zenodo. https://doi.org/10.5281/zenodo.4032561. Licence CC BY 4.0.

`docs/references.md` holds these with the papers and every other source.

## Zenodo survey, 2026-10-31 (every record whose metadata mentions the LG M50 family)

Method: Zenodo REST API queries ("INR21700-M50T", "M50T", "LG M50T", "LG M50", "LGM50",
"INR21700", author and chemistry terms), then each record's metadata (title, description,
files, license, related DOIs) read back and the cell designation taken from the record's own
text. Records whose "M50" is unrelated to batteries (concrete grade, taxonomy figures, ...)
were dropped. Survey artefact: `reports/zenodo_survey_2026-10-31.json`.

| record | institution, year | cell (record text) | content | size | license | our use |
|---|---|---|---|---|---|---|
| [7235858](https://zenodo.org/records/7235858) | Imperial (Kirkaldy et al.), 2022 | **M50T** ("LG M50T, LG GBM50T2170") | 25 °C RPTs of the cycle-ageing study: C/10 (pseudo-OCV), GITT pulses with relaxation, hybrid pulses; processed | 0.85 GB, 1 zip | CC BY 4.0 | **identification (S1–S7)**, hold-outs H1-H4, 17 of the 25 spread cells |
| [10637534](https://zenodo.org/records/10637534) | Imperial (Kirkaldy et al.), 2024 | **M50T** ("LG M50T, LG GBM50T2170") | full ageing study, 40 cells, 10/25/40 °C; Expt 4 = WLTP drive-cycle ageing (raw Biologic .mpr) | 49.4 GB total; **Expt 4 zip ≈ 11.4 GB** | CC BY 4.0 | **identification hold-outs H5-H12** (Expt 4 set 1: first drive cycles and charges of cells D, E at 25 °C, B at 10 °C, F at 40 °C), their RPT0 C/10 capacity references, and the RPT0 records of the 8 Expt 4 cells in the 25-cell spread; Expt 5 not needed (7235858 covers the 25 °C RPTs) |
| [6421061](https://zenodo.org/records/6421061) | Imperial (Marzook et al.), 2022 | **M50T** ("Base Cooled LG M50T") | cell cooling coefficient measurements (thermal characterisation, base cooling) | 0.11 GB (M50.zip + 30Q.zip + ReadMe) | CC BY 4.0 | optional: thermal parameters if a thermal model is attempted later |
| [23627601](https://zenodo.org/records/23627601) | Oxford Brookes (Mori et al.), 2026 | **M50T** ("laboratory data on LG M50T cells") | PINN digital-twin release incl. laboratory M50T data, model and inference code (record title "Motorsport battery digital twin: physics-informed neural networks solving the Single Particle Model with Electrolyte") | 0.92 GB | CC BY 4.0 (data), MIT (code) | **hold-outs H13-H27** since model v2 (2026-11-02): `data/laboratory/lg_m50/measured/`, 3 cells x 5 dynamic profiles at 25 °C; the archive's manifest says "LG M50", so rule 4 decides per cell from the data: only cell 0036 (H13-H17) is counted as M50T, cells 0047 / 0048 (H18-H27) are reported as `cell_type_uncertain` (`runs/ident_m50t_cellD/oxford_cell_type.json`, `docs/identification_m50t.md` section 3.4) |
| [23538218](https://zenodo.org/records/23538218) | Imperial (Asheruddin et al.), 2026 | Molicel P45B (+ analysis outputs of the M50T dataset) | P45B RPT/ageing CSVs; degradation-mode analysis outputs for the Kirkaldy M50T set | 0.24 GB | CC BY 4.0 | reference only (no new M50T measurements) |
| [23124893](https://zenodo.org/records/23124893) | Shanghai Univ. (Zhong), 2026 | M50T mentioned (replication on the Imperial set) | derived tables / simulation code; **0 files** on the record | 0 | CC BY 4.0 | not usable |
| [14577286](https://zenodo.org/records/14577286) | Warwick WMG (AK, Widanage), 2024 | "LGM50" in record; paper reads LGM-50T | calendar ageing, 39 storage conditions (0/25/45 °C), electrical tests at 25 °C; .mat | 10.3 GB | CC BY 4.0 | deferred until the cell type is confirmed with the authors (candidate for cell-to-cell spread statistics) |
| [19322528](https://zenodo.org/records/19322528) | Southeast Univ. (Ji et al.), 2026 | LG M50 (not T) | infrared thermal imaging under 4 protocols, PyTorch .pth | 1.2 GB | CC BY 4.0 | cross-generation check only |
| [4032561](https://zenodo.org/records/4032561) | Warwick WMG (Chen et al.), 2020 | LG M50 (not T) | 3 cells, constant-current discharges C/10..1.5C | 1.8 MB | CC BY 4.0 | cross-generation check; LG M50 reference (C/10 capacity, rested voltage) of the rule-4 Oxford cell-type decision; never fitted |
| [17348838](https://zenodo.org/records/17348838) | CTU Prague (Klusoňová et al.), 2025 | LG M50LT (not T) | 1 cell, dynamic (WLTC-type) and constant-current tests | 3.7 MB | CC BY 4.0 | cross-generation check only |
| [19879680](https://zenodo.org/records/19879680) | OTH Amberg-Weiden (Reil et al.), 2026 | LG M50 **synthetic** (PyBaMM OKane2022) | simulated degradation data | 14.5 GB | CC BY-NC-SA 4.0 | not measurement data; licence not compatible with our CC BY reuse |
| [10207731](https://zenodo.org/records/10207731) | Imperial (Naylor Marlow, Wu), 2023 | Kokam pouch cells (not M50) | parallel-connected pack ageing, EIS, OCV | 17.3 GB | CC BY 4.0 | parallel-connection method reference only |
| [23315924](https://zenodo.org/records/23315924), [23589793](https://zenodo.org/records/23589793), [23753694](https://zenodo.org/records/23753694), [23753700](https://zenodo.org/records/23753700) | independent researcher (Satte), 2026 | LG M50 as model cell | thermal-runaway modelling notes and code | < 0.2 GB each | MIT | not data |
| [23608584](https://zenodo.org/records/23608584) | independent (Shakeel, Daood), 2026 | LG M50 (thermocouple cells cited) | core-temperature estimation code | 4 MB | MIT | not data |
| [19052626](https://zenodo.org/records/19052626) | About:Energy (Dickinson et al.), 2026 | Molicel INR21700-P45B | ECM parameter set + validation data | 13 MB | CC BY 4.0 | not M50 |
| [10891871](https://zenodo.org/records/10891871) | Popp, 2024 | Samsung INR21700-50E | capacity + HPPC | 15 GB | CC BY-NC 4.0 | not M50 |

Non-Zenodo but M50T: Mendeley Data [10.17632/zh58byr53c.2](https://data.mendeley.com/datasets/zh58byr53c/2)
(Piombo et al., 2024, Data in Brief): 4-cell parallel ladder with per-cell currents at 10/25/40 °C
and 0/1/3 mΩ interconnects — the only M50T **module** measurement set (1S4P validation).

## What to download (team)

`py -3.12 tools\get_data.py` gets the identification set; `--set small` only the two cross-check
sets, `--set all` also the optional thermal and Mendeley module data. Sizes from
`data_manifest.yaml`:

| folder (`C:\Work\BMS_SILS\data\`) | file(s) | size | why |
|---|---|---|---|
| `zenodo_7235858/` | `Battery Degradation Data.zip` | 0.85 GB | identification: C/10, GITT, hybrid pulses at 25 °C |
| `zenodo_10637534/` | `Expt 4 - Drive Cycle Aging (Control).zip`, `experiment_metadata.xlsx`, example notebook | ≈ 11.4 GB | hold-out validation (WLTP, 10/25/40 °C) |
| `mendeley_zh58byr53c/` (optional) | record archive (Mendeley "Download All" zip) | 0.76 GB | 1S4P module validation |
| `zenodo_6421061/` (optional) | `M50.zip`, `ReadMe.txt` | 0.09 GB | thermal characterisation, if a thermal model is attempted |
| `zenodo_23627601/` | `Battery_Digital_Twin.zip`, `README.md`, `LICENSE.txt` | 0.92 GB | Oxford Brookes laboratory profiles, hold-outs H13-H27 (`tools/get_data.py` extracts the 83 `lg_m50` data members next to the archive; the identification study and the tests read them with `oxford2026(..., Extract = false)` and never write into the data folder) |
| `zenodo_4032561/`, `zenodo_17348838/` | all CSV | 5.5 MB | cross-generation sanity checks |

## Data on disk, 2026-11-02

State of `C:\Work\BMS_SILS\data\` as reported by `python tools/verify_data.py` after the
manifest update of 2026-11-02 (23 present, 23 hash OK, 0 missing, 0 pending, 0 errors, exit 0;
the manifest holds the SHA-256 of every present file). The optional thermal, digital-twin and
Mendeley archives were downloaded on 2026-11-02 between 01:36 and 01:51 local time (download
log `data\_downloads_watch.log`: MD5 equal to Zenodo for `M50.zip` and `Battery_Digital_Twin.zip`;
the Mendeley archive is checked by its zip CRC only, Mendeley publishes no checksum). Since model v2
(2026-11-02) the digital-twin archive is used (hold-outs H13-H27), and since 2026-11-29 the
Mendeley archive (the module check, `docs/module_blind_check.md`); the thermal archive is not used
yet:

| folder | present | verified | still to download |
|---|---|---|---|
| `zenodo_7235858/` | `Battery Degradation Data.zip` (850,389,987 B) extracted to `Battery Degradation Data\` (Timeseries Data from RPTs, Extracted Data - Main, Extracted Data - Degradation Modes, example notebook) | SHA-256 `c669d13c6512ed7daa72e7c96217ed3b2a6423152fe74cf8b0ff4482adc43094`, equal to the `.zip.sha256` sidecar and the manifest | nothing |
| `zenodo_10637534/` | `Expt 4 - Drive Cycle Aging (Control).zip` (11,376,117,549 B, 1170 entries, 32.1 GB uncompressed), partly extracted (see below); `experiment_metadata.xlsx` (21,913 B), `Battery_Degradation_Data_example_notebook.ipynb` (16,008 B; not identical to the notebook of the same name inside the 7235858 archive) | zip: MD5 equal to Zenodo, SHA-256 `9148274d9dc2279e6da7893a2bbf067277fad859db8887f3b9cb42c84395cc01`, equal to the `.zip.sha256` sidecar and the manifest; the other two hashed in the manifest | nothing (Expt 5 not needed) |
| `zenodo_4032561/` | `LGM50_cell02..04.csv` | hashed | nothing |
| `zenodo_17348838/` | `VZ1_041_021_CVUT_D_0001..0009_v1.csv`, `ReadMeFile_v1.txt` | hashed | nothing |
| `zenodo_6421061/` | `M50.zip` (90,006,795 B, extracted to `M50\`), `ReadMe.txt` | hashed | nothing |
| `zenodo_23627601/` | `Battery_Digital_Twin.zip` (921,344,286 B), `README.md`, `LICENSE.txt` (data CC BY 4.0, code MIT); the 83 data members of `Battery_Digital_Twin/data/laboratory/lg_m50/` (70 csv, 8 json, 5 txt, 60,899,218 B) extracted next to the archive at their in-archive paths on 2026-11-02 (no code, UI or model files) | archive, README and licence hashed in the manifest; every loaded record carries its SHA-256 (`checks.json` `oxford_records`) | nothing |
| `mendeley_zh58byr53c/` | `Full factorial design of experiments dataset for parallel-connected lithium-ion cells imbalanced performance investigation.zip` (758,227,888 B, extracted next to it) | hashed (zip CRC checked) | nothing |

What is already used from this: the Imperial RPT time series feed the loaders in
`engine/+bms_engine/+data/` and the real-data identification (`docs/identification_m50t.md`,
outputs in `runs/ident_m50t_cellD/` and `runs/ident_m50t_spread/`); the Oxford Brookes
laboratory profiles are hold-outs H13-H27 (`bms_engine.data.oxford2026`, test
`engine/tests/test_data_oxford.m`); the Chen 2020 and CTU 2025 CSVs feed the cross-check loaders
and `engine/tests/test_data_crosscheck.m`, and the Chen 2020 C/10 capacities and rested voltages
are the LG M50 reference of the rule-4 cell-type decision; the single-cell records of the Mendeley
set and its module records at 25 degC feed the module check (`bms_engine.data.piombo2024`,
`bms_engine.data.piombo2024_module`, `docs/module_blind_check.md`) and are never used for the
shipped plant files. Every loaded record
carries the SHA-256 of its file and the citation (`rec.sha256`, `rec.source`).

### Expt 4 (Zenodo 10637534): extracted members, converter, loaders

Citation:
- data set (as the engine writes it): Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: "Lithium-ion battery degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells" [data set]. Zenodo. https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0.
- paper: Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y., "Lithium-ion battery
  degradation: comprehensive cycle ageing data and analysis for commercial 21700 cells",
  J. Power Sources 603 (2024) 234185, https://doi.org/10.1016/j.jpowsour.2024.234185.

Cell LG M50T. Expt 4 = WLTP class 3 drive-cycle ageing over 0-100 % SoC: cells A B C at 10 degC
(rig 2), D E at 25 degC, F G H at 40 degC (rig 5); RPTs at 25 degC.

Extracted on 2026-11-02 next to the zip, at the in-archive paths under
`zenodo_10637534\Expt 4 - Drive Cycle Aging (Control)\` (each member's size and CRC32 equal to
the archive; the raw files are never modified):

| member | content |
|---|---|
| `Processed Timeseries Data\` (all 280 CSV, 1,115,852,317 B) | RPT time series of cells A..H, same layout and columns as 7235858 (`<test> Voltage Curves\cell X\Expt 4 - cell X - RPT<k> - <test> data.csv`) |
| `Settings\`, `Summary Data\` (all) | cycler program (`.mps`), WLTP current profile, Performance Summary per cell (C/10 capacity, 0.1 s resistance per RPT), per-cycle and per-set summaries |
| `Raw Data\Degradation Cycling\Set 1\` (9 of the Set 1 `.mpr`, 848,722,387 B) | cell B (10 degC) parts 1-2, cell D (25 degC) parts 1-3, cell E (25 degC) parts 1-2, cell F (40 degC) parts 1-2 |

Not extracted: Sets 2..9, the Set 1 files of cells A C G H, `Raw Data\Performance Checks\` (raw
RPTs; the processed RPT CSVs cover them).

Converter: `python tools/convert_mpr.py <file.mpr> [...]` (galvani 0.5.0) writes
`zenodo_10637534\derived\<same relative path>.csv` (columns `t_s, i_a, v_v, temp_c, ns,
half_cycle, flags, row`; A, V, s, degC, +charge/-discharge) and a `.json` sidecar (source path,
source SHA-256 and size, galvani version, file start time, row counts, every dropped-row rule
with its count and the step blocks where it applies, sign check). Rules: `nan`;
`v_out_of_range` (v outside [2.0, 4.4] V; the program's safety limits are 2.45 / 4.25 V);
`fault_step` (remaining rows of a step whose rows are at least 50 % out of range);
`time_not_increasing` (after rounding to 0.1 ms). All 9 files are converted (478,208,460 B of CSV
plus 9 `.json` sidecars).

| .mpr (Set 1) | rows | kept | SHA-256 (first 16) |
|---|---|---|---|
| `... 10degC - cell B_CC2` | 1,109,075 | all | `e341a17c1929c354` |
| `... 10degC - cell B  (part 2)_CC2` | 830,644 | all | `275e82dc5f975c4d` |
| `... 25degC - cell D_CE1` | 391,770 | 107,261 | `2cccab16f04d514c` |
| `... 25degC - cell D (part 2)_CE1` | 836,927 | all | `e8ed6577d58918c6` |
| `... 25degC - cell D (part 3)_CE1` | 1,541,518 | all | `464bb5f6f3913f6f` |
| `... 25degC - cell E_CE2` | 1,143,737 | all | `d2085a2f2dffda3a` |
| `... 25degC - cell E  (part 2)_CE2` | 874,029 | all | `f28644a8dc68c605` |
| `... 40degC - cell F_CE3` | 1,135,213 | all | `c89845d0c3e47ac2` |
| `... 40degC - cell F  (part 2)_CE3` | 880,574 | all | `de174032cf2d16cc` |

Data quirks found while converting (2026-11-02):
- Cell D part 1 ends in a lead fault: from t = 129,127.39 s (row 107,261, at the end of the
  4th drive-cycle step, the cell at 3.07 V and still discharging) the voltage alternates
  between -0.16 V and 10.16 V while the program races through its loop (steps 5/8 in 3-row
  blocks), then rest step 11 logs out-of-range readings mixed with in-range noise until the file
  ends 56.7 h later (t = 333,073.8 s). `v_out_of_range` drops 238,148 rows
  and `fault_step` 46,361 (all in that rest step, |i| < 7 mA); nothing else in the 9 files is
  dropped, and no file has NaN or non-increasing time.
- The step numbers differ between parts (part 1: 0 rest, 1 CC 1.5 A, 2 CV 4.2 V to 50 mA, 3 rest
  4 h, 4 rest 30 s, 5 CC -5 A for 250 mAh, 6 WLTP "urban profile" to 2.5 V, 8 CC 1.5 A, 9 CV;
  parts 2/3 renumber these), so segments are found by step behaviour, not by step number.
- Part 1 of every cell starts with two short loops before the programmed ones: the WLTP step
  stops after one pass (3600 s, at about 3.95 V) and the recharge is CC only (no CV, no rest);
  the third pre-discharge runs at -150 mA instead of -5 A. The `.mps` in `Settings\` is the
  "(new)" program and does not show these edits.
- Part files have their own start time (sidecar `start_datetime`); the gaps between parts are
  hours to days (cell D: part 1 ends 2020-07-27 06:04, part 2 starts 12:40).

Loaders (MATLAB, `engine/+bms_engine/+data/`): `imperial_expt4_drive(cell, Segment = ...)`
returns `first_discharge` / `first_charge` / `first_full_discharge` / `first_full_charge` of
a cell from the derived CSVs (checked by `engine/tests/test_data_expt4.m`);
`imperial_rpt("expt4", cell, rpt, test)` reads the processed RPT CSVs;
`imperial_bol_cells(IncludeExpt4 = true)` lists the 8 Expt 4 cells with their ageing
temperature.

`tools/verify_data.py` usage: `python tools/verify_data.py` (hash every present file against the
manifest; mismatches exit 1, missing files do not), `--no-hash` (presence and size only),
`--update` (fill `size_bytes` / `sha256` of present entries whose hash is null and set the
top-level `verified` note), `--manifest` / `--data-root` to point elsewhere. Downloads:
`tools/get_data.py` (one command for a whole set; it uses `tools/fetch_data.py` for the Zenodo
files), or `tools/fetch_data.py` / a resumable `curl` for a single archive.

Large archives: browsers often fail on the 11 GB file (sleep, Wi-Fi drop, no resume). Use a
resumable download instead: `tools/get_data.py` (run the same command again after a drop),
`tools/fetch_data.py` (Range resume + retries + checksum) or
`curl -L -C - --retry 20 --retry-all-errors -o <file> "<url>"`.

Rules
- Keep the original archive file names; do not rename or re-encode raw files.
- Converted/derived files go to `<folder>/derived/` and are regenerated by
  `tools/convert_mpr.py` (Bio-Logic .mpr) or `engine/+bms_engine/+data/*.m`; they are also
  ignored by git. Archive members may be extracted next to the archive at their in-archive path.
- Record the SHA-256 of each downloaded archive in `data_manifest.yaml` (`sha256:` field)
  after the first download so every team member can verify their copy.
