# DUT interface (what the platform expects from the protection software)

The DUT is the **protection policy layer** of a BMS: pure C (or C/C++ with a C entry
point) that turns measured values into trip flags and FET permissions, one call per
BMS tick. HAL, AFE drivers, communication and scheduling are out of scope; the
harness plays the role of the AFE/sensor path and of the FET driver. This is the same
split that production SIL setups use (application layer on the PC, AFE/HAL stubbed or
modelled), so the verdicts are about the protection logic and nothing else.

## v2 contract (`dut/interface/bms_dut_v2.h`)

```c
int bms_dut_step_v2(float max_group_voltage_v, float min_group_voltage_v,
                    float pack_current_a, float temperature_c,
                    const float thresholds[12], const uint32_t delays[12],
                    const uint32_t count_in[6], const int32_t tripped_in[6],
                    uint32_t count_out[6], int32_t tripped_out[6],
                    int32_t *charge_enable_out, int32_t *discharge_enable_out,
                    uint32_t *fault_mask_out);
```

| slot | channel | signal | trips when | recovers when | inhibits |
|---|---|---|---|---|---|
| 0 | COV | max_group_voltage_v | `>= trip` | `<= recovery` | charge |
| 1 | CUV | min_group_voltage_v | `<= trip` | `>= recovery` | discharge |
| 2 | OCC | pack_current_a (+charge) | `>= trip` (> 0) | `<= recovery` | charge |
| 3 | OCD | pack_current_a (−discharge) | `<= trip` (< 0) | `>= recovery` (<= 0) | discharge |
| 4 | OT | temperature_c | `>= trip` | `<= recovery` | both |
| 5 | UT | temperature_c | `<= trip` | `>= recovery` | both |

- `thresholds` / `delays` are `[slot0 trip, slot0 recovery, slot1 trip, ...]`; delays in ticks, >= 1.
- Tick semantics: trip on the N-th consecutive qualifying tick (inclusive compare), recover
  on the M-th consecutive recovery-qualifying tick, counter reset on any non-qualifying tick.
- `charge_enable = NOT(COV | OCC | OT | UT)`, `discharge_enable = NOT(CUV | OCD | OT | UT)`.
- `fault_mask` bit = slot index; bit 31 = INVALID.
- Fail-safe: NULL pointer -> return -1, nothing written. Any other invalid input
  (non-finite, negative voltage, max < min, temperature outside [-100, 200] °C),
  invalid configuration or invalid state -> that tick returns -1 with every channel
  tripped, counts 0, both permissions 0, `fault_mask = 0x3F | 0x80000000`.
  The ticks after a fail-safe tick are intentionally unspecified (REQ-FS-AFTER-01).
- The state is caller-owned: feed `count_out`/`tripped_out` of tick k into tick k+1
  (the harness and the Simulink Unit Delay loop do exactly this).

Why one OT/UT pair: the M50T datasheet has separate charge (0..45 °C) and discharge
(−20..55 °C) windows. v2 enforces the discharge window with a single pair and inhibits
both directions (assumption A-OT-2 in `bms_core/recommend.py`). Charge-specific
channels (OTC/UTC/OTD/UTD, the BQ76952 naming) are a documented stretch item.

## What ships

| DUT | source | built DLL | notes |
|---|---|---|---|
| v1 example (unchanged PoC) | `dut/Core` | `build/dut/bms_protection.dll` | 4 channels, entry `bms_protection_caller_step` |
| v1 through the v2 adapter | `dut/Core` + `dut/adapters/v1_to_v2.c` | `build/dut_v1_as_v2/bms_dut_v2.dll` | OT/UT never trip -> OT/UT requirements FAIL (honest); temperature validity and fail-safe representation handled by the adapter |
| v2 example (native) | `dut/examples/protection_v2` | `build/dut_v2/bms_dut_v2.dll` | 6 channels, used for the M50T demo |

Build all three with `tools\build_dut_dll.ps1`; every target writes a
`build_record.json` (compiler, flags, source and artifact SHA-256) that the run
records embed.

## Plugging in team firmware

1. Put the sources in a folder; expose `bms_dut_step_v2` with the signature above
   (a thin wrapper around your own functions is fine, see `dut/adapters/v1_to_v2.c`).
2. The harness compiles the folder with MSVC (`cl /W4 /WX /TC`, host x64) and checks
   that the entry symbol exists. A build or interface failure is reported as
   **INCONCLUSIVE ("DUT build/interface failed")**, never as FAIL.
3. DUT configuration (`dut_params*.json`: thresholds, delays) is DUT data. The
   harness passes it to the code; the oracle never reads it. The UI's "apply
   recommended values" writes this file from the requirement set; on the command line:
   `python -m bms_core dut-config --reqset requirements/REQSET-M50T-3S4P-V0.yaml --temperature 25 --np 4 --out dut/dut_params_v2.json`.
4. Anything that needs the MCU (HAL calls, interrupts, AFE registers) must be behind
   the entry point or stubbed; the platform does not emulate hardware.

> **Status (capability check of 2026-11-03, details and evidence in `docs/capability_status.md`).**
> Step 2 describes the target, not today's code. `tools\build_dut_dll.ps1` builds only its three
> fixed targets, so a team folder is built by hand with the same `cl` flags and passed to Tier A
> with `--dll`, or compiled by Simulink with its own defaults through `run-b --dut-desc` (Tier B).
> In Tier A a missing DLL, an empty DLL or a DLL without the entry ends with a traceback or "DUT DLL
> not found" and exit code 1, the code of a FAIL; an entry with the wrong signature runs and shows up
> as logic FAILs; a failed rebuild leaves the old DLL in place. In Tier B a build or interface
> failure is INCONCLUSIVE (SIMULATION_ERROR, no DUT-specific reason code), except a source file
> missing on disk, which ends with a FileNotFoundError, no run record and exit code 1
> (`B_missing_src`). Real host code also has
> to keep all its state in the caller-owned arrays (a variant with static state gave 3 FAILs that
> depend on the run order) and compare in float32 unless a tolerance is agreed (integer-mV
> comparisons gave 10 FAILs). Gaps G1-G6, G11, G18.

## Tier A vs Tier B use of the entry point

- Tier A (Python, ctypes) calls the DLL tick by tick with float32 inputs and exact
  control of every sample; this is where boundary, timing, fault-injection and
  mutation evidence comes from.
- Tier B (Simulink) calls the same entry through a C Caller block inside the
  closed loop with the Simscape M50T pack; Simulink Coverage instruments the same
  source (`SimAnalyzeCustomCode`).
