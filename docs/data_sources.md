# Public measurement data for the M50T plant model (kept OUTSIDE the repo in ../data)

The datasets below are used to identify and validate the LG INR21700-M50T cell model.
They are excluded from the repository (`.gitignore`: `data/`); every team member downloads
the files listed in `data_manifest.yaml` into `C:\Work\BMS_SILS\data\<folder>\` and runs
`python tools/verify_data.py` to check the copies (SHA-256 against the manifest).

All records are CC BY 4.0 unless noted: cite the dataset DOI, its authors and the linked
paper in every report and presentation that uses results derived from them
(`docs/references.md` holds the citation list).

## Zenodo survey, 2026-10-31 (every record whose metadata mentions the LG M50 family)

Method: Zenodo REST API queries ("INR21700-M50T", "M50T", "LG M50T", "LG M50", "LGM50",
"INR21700", author and chemistry terms), then each record's metadata (title, description,
files, license, related DOIs) read back and the cell designation taken from the record's own
text. Records whose "M50" is unrelated to batteries (concrete grade, taxonomy figures, ...)
were dropped. Survey artefact: `reports/zenodo_survey_2026-10-31.json`.

| record | institution, year | cell (record text) | content | size | license | our use |
|---|---|---|---|---|---|---|
| [7235858](https://zenodo.org/records/7235858) | Imperial (Kirkaldy et al.), 2022 | **M50T** ("LG M50T, LG GBM50T2170") | 25 °C RPTs of the cycle-ageing study: C/10 (pseudo-OCV), GITT pulses with relaxation, hybrid pulses; processed | 0.85 GB, 1 zip | CC BY 4.0 | **identification (S1–S5)** |
| [10637534](https://zenodo.org/records/10637534) | Imperial (Kirkaldy et al.), 2024 | **M50T** ("LG M50T, LG GBM50T2170") | full ageing study, 40 cells, 10/25/40 °C; Expt 4 = WLTP drive-cycle ageing (raw Biologic .mpr) | 49.4 GB total; **Expt 4 zip ≈ 11.4 GB** | CC BY 4.0 | **validation hold-out (Expt 4, 25 °C first cycles)**; Expt 5 not needed (7235858 covers the 25 °C RPTs) |
| [6421061](https://zenodo.org/records/6421061) | Imperial (Marzook et al.), 2022 | **M50T** ("Base Cooled LG M50T") | cell cooling coefficient measurements (thermal characterisation, base cooling) | 0.11 GB (M50.zip + 30Q.zip + ReadMe) | CC BY 4.0 | optional: thermal parameters if a thermal model is attempted later |
| [23627601](https://zenodo.org/records/23627601) | Oxford Brookes (Mori et al.), 2026 | **M50T** ("laboratory data on LG M50T cells") | PINN digital-twin release incl. laboratory M50T data, model and inference code | 0.92 GB | CC BY 4.0 | optional: extra validation profiles once the data format is inspected |
| [23538218](https://zenodo.org/records/23538218) | Imperial (Asheruddin et al.), 2026 | Molicel P45B (+ analysis outputs of the M50T dataset) | P45B RPT/ageing CSVs; degradation-mode analysis outputs for the Kirkaldy M50T set | 0.24 GB | CC BY 4.0 | reference only (no new M50T measurements) |
| [23124893](https://zenodo.org/records/23124893) | Shanghai Univ. (Zhong), 2026 | M50T mentioned (replication on the Imperial set) | derived tables / simulation code; **0 files** on the record | 0 | CC BY 4.0 | not usable |
| [14577286](https://zenodo.org/records/14577286) | Warwick WMG (AK, Widanage), 2024 | "LGM50" in record; paper reads LGM-50T | calendar ageing, 39 storage conditions (0/25/45 °C), electrical tests at 25 °C; .mat | 10.3 GB | CC BY 4.0 | deferred until the cell type is confirmed with the authors (candidate for cell-to-cell spread statistics) |
| [19322528](https://zenodo.org/records/19322528) | Southeast Univ. (Ji et al.), 2026 | LG M50 (not T) | infrared thermal imaging under 4 protocols, PyTorch .pth | 1.2 GB | CC BY 4.0 | cross-generation check only |
| [4032561](https://zenodo.org/records/4032561) | Warwick WMG (Chen et al.), 2020 | LG M50 (not T) | 3 cells, constant-current discharges C/10..1.5C | 1.8 MB | CC BY 4.0 | cross-generation check only |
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

| folder (`C:\Work\BMS_SILS\data\`) | file(s) | size | why |
|---|---|---|---|
| `zenodo_7235858/` | `Battery Degradation Data.zip` | 0.85 GB | identification: C/10, GITT, hybrid pulses at 25 °C |
| `zenodo_10637534/` | `Expt 4 - Drive Cycle Aging (Control).zip`, `experiment_metadata.xlsx`, example notebook | ≈ 11.4 GB | hold-out validation (WLTP, 10/25/40 °C) |
| `mendeley_zh58byr53c/` | record archive | (check on the page) | 1S4P module validation |
| `zenodo_6421061/` (optional) | `M50.zip`, `ReadMe.txt` | 0.11 GB | thermal characterisation, if a thermal model is attempted |
| `zenodo_23627601/` (optional) | `Battery_Digital_Twin.zip`, `README.md` | 0.92 GB | extra M50T laboratory profiles for validation |
| `zenodo_4032561/`, `zenodo_17348838/` | all CSV | 5.5 MB | cross-generation sanity checks |

## Data on disk, 2026-11-01

State of `C:\Work\BMS_SILS\data\` as reported by `python tools/verify_data.py` (17 present,
17 hash OK, 4 missing, 1 pending, 0 errors; the manifest holds the SHA-256 of every present file):

| folder | present | verified | still to download |
|---|---|---|---|
| `zenodo_7235858/` | `Battery Degradation Data.zip` (850,389,987 B) extracted to `Battery Degradation Data\` (Timeseries Data from RPTs, Extracted Data - Main, Extracted Data - Degradation Modes, example notebook) | SHA-256 `c669d13c6512ed7daa72e7c96217ed3b2a6423152fe74cf8b0ff4482adc43094`, equal to the `.zip.sha256` sidecar and the manifest | nothing |
| `zenodo_10637534/` | `experiment_metadata.xlsx` (21,913 B), `Battery_Degradation_Data_example_notebook.ipynb` (16,008 B; not identical to the notebook of the same name inside the 7235858 archive) | both hashed in the manifest | `Expt 4 - Drive Cycle Aging (Control).zip` (11.38 GB; browser download in progress, see the `.watch.log` next to it) |
| `zenodo_4032561/` | `LGM50_cell02..04.csv` | hashed | nothing |
| `zenodo_17348838/` | `VZ1_041_021_CVUT_D_0001..0009_v1.csv`, `ReadMeFile_v1.txt` | hashed | nothing |
| `zenodo_6421061/` | `ReadMe.txt` | hashed | `M50.zip` (optional) |
| `zenodo_23627601/` | folder absent | | `Battery_Digital_Twin.zip`, `README.md` (optional) |
| `mendeley_zh58byr53c/` | folder absent | | record archive (file name not yet known; the manifest entry is a placeholder reported as "pending") |

What is already used from this: the Imperial RPT time series feed the loaders in
`engine/+bms_engine/+data/` and the real-data identification (`docs/identification_m50t.md`,
outputs in `runs/ident_m50t_cellD/` and `runs/ident_m50t_spread/`); the Chen 2020 and CTU 2025
CSVs feed the cross-check loaders and `engine/tests/test_data_crosscheck.m`. Every loaded record
carries the SHA-256 of its file and the citation (`rec.sha256`, `rec.source`).

`tools/verify_data.py` usage: `python tools/verify_data.py` (hash every present file against the
manifest; mismatches exit 1, missing files do not), `--no-hash` (presence and size only),
`--update` (fill `size_bytes` / `sha256` of present entries whose hash is null and set the
top-level `verified` note), `--manifest` / `--data-root` to point elsewhere. Downloads: use
`tools/fetch_data.py` or a resumable `curl` for the large archives.

Large archives: browsers often fail on the 11 GB file (sleep, Wi-Fi drop, no resume). Use a
resumable download instead, e.g. `tools/fetch_data.py` (Range resume + retries + checksum) or
`curl -L -C - --retry 20 --retry-all-errors -o <file> "<url>"`.

Rules
- Keep the original archive file names; do not rename or re-encode raw files.
- Converted/derived files go to `<folder>/derived/` and are regenerated by
  `engine/+bms_engine/+data/*.m`; they are also ignored by git.
- Record the SHA-256 of each downloaded archive in `data_manifest.yaml` (`sha256:` field)
  after the first download so every team member can verify their copy.
