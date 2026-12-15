# Third-party material

The repository is under the MIT License ([`LICENSE`](LICENSE)), copyright 2026 the BMS SILS team. These parts come
from others and keep their own terms.

## Source code

- **foxBMS 2**: `dut/examples/afe_host_i2c/firmware/soc_counting.c` is derived from foxBMS 2 (the algorithm is
  described in `soc_counting.h`). Copyright (c) 2010 - 2026, Fraunhofer-Gesellschaft zur Foerderung der angewandten
  Forschung e.V. BSD-3-Clause. The full notice, its conditions and disclaimer, and the list of changes are at the top
  of `soc_counting.c`. This product includes parts of foxBMS(R).

## Data (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/)

- The identified cell parameters in `engine/plant/*.json`, and the identification results and figures in `docs/` and
  `evidence/`, are computed from the public datasets listed in [`docs/references.md`](docs/references.md), section 2:
  Zenodo 7235858 and 10637534 (Kirkaldy et al.), 23627601 (Mori et al.; data only) and 4032561 (Chen et al.). No raw
  data is included.
- The module check (`docs/module_blind_check.md`) uses Piombo G., Fasolato S., Heymer R., Hidalgo M.F., Faraji Niri M.,
  Raimondo D.M., Marco J., Onori S. (2024), Mendeley Data V2, https://doi.org/10.17632/zh58byr53c.2.

## Documents

- LG Chem, *INR21700 M50T Product Specification*, Rev. 0, 2018-07-16: cited, not stored.
  [`references/M50T_SPEC_REFERENCE.md`](references/M50T_SPEC_REFERENCE.md) lists the few values the platform takes
  from it, with their pages.

## Interfaces of vendor libraries (no vendor file included)

- `dut/adapter_tables/*.yaml` declare, in the team's own text, identifiers, prototypes, constant values and structure
  members of the public APIs of STM32Cube HAL (STMicroelectronics, BSD-3-Clause), CMSIS-Core (Arm, Apache-2.0),
  Infineon cyhal and PDL (Apache-2.0) and TI MSPM0 DriverLib (BSD-3-Clause), so that firmware written for them
  compiles on a PC. No source file, comment or header of the vendors is copied. A firmware workspace brings its own
  vendor library, which the adapter leaves out.

## Tools that are not included

- MATLAB, Simulink, Simscape and Simscape Battery are not part of the repository. The legacy library `battery_lib/`
  is generated on each PC by `build_generic_1s4p.m` (Simscape Battery `buildBattery`) and is not tracked.
- The tools a standalone bundle ships with keep their licences: [`tools/standalone/NOTICE.md`](tools/standalone/NOTICE.md).

Product names are trademarks of their owners.
