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
| gauge IC + host MCU example | `dut/examples/gauge_host` (descriptor `dut/dut_gauge_host_example.json`) | built on demand: UI page ② as team firmware, or `bms_core.dut_build build` | a model of the gauge IC, the host application (the firmware under test) and a bridge to the v2 entry; same verdicts as the v2 example; README in the folder |
| gauge IC + host MCU example with SMBus | `dut/examples/gauge_host_smbus` (descriptor `dut/dut_gauge_host_smbus_example.json`) | built on demand, as above | host MCU firmware with internal state (the firmware under test) and a simulated board: virtual gauge with registers, simulated SMBus, step, reset and telemetry entry; same verdicts as the v2 example; README in the folder |
| AFE IC + host MCU example with I2C | `dut/examples/afe_host_i2c` (descriptor `dut/dut_afe_host_i2c_example.json`) | built on demand, as above | host MCU firmware with internal state (the firmware under test): it reads a virtual TI BQ76952 over a simulated I2C bus, makes every protection decision in the units of the monitor (1 mV, 10 mA, 0.1 K) and estimates the state of charge with the algorithm of foxBMS 2 (BSD-3-Clause); Tier A 141 / 26 / 7, the 26 FAILs being scenarios whose deciding value the registers cannot separate from a threshold; with its declared measurement resolution (below) 159 / 0 / 33 ([README](../dut/examples/afe_host_i2c/README.md)) |

Build these with `tools\build_dut_dll.ps1` (five targets since 2026-11-21: the v1, v2 and v1-as-v2 examples, and the
AFE IC + host MCU and gauge IC + host MCU examples, whose sources come from their descriptors; page ② offers both as
built-in choices). Since 2026-11-06 every target goes
through `bms_core/dut_build.py`, the same builder team firmware uses (rules below), and
writes a `build_record.json` that the Tier A loader checks against the DLL and the run
records embed. The v1 and v2 DLLs are byte-identical to the ones built before
(`0646d464...`, `af6ca54e...` with cl 19.44.35215); the v1-behind-the-adapter DLL changed
from `378d4644...` to `f53a666c...` (the old one could not be reproduced even with the old
command line) and gives identical logs on all 174 M50T scenarios.

## Team firmware

### What the code must provide

- One exported function `int bms_dut_step_v2(...)` with exactly the signature of
  `dut/interface/bms_dut_v2.h` above (C linkage; a thin wrapper around your own functions is
  fine, see `dut/adapters/v1_to_v2.c`; the wrapper holds no protection logic of its own).
- One call = one 0.1 s tick; slot order COV CUV OCC OCD OT UT; thresholds and delays come in
  through the arrays, never compiled in.
- All state through the caller-owned `count_*` / `tripped_*` arrays. Firmware that keeps state of
  its own, in static or global variables, is still built and run since 2026-11-13: see "Firmware
  with internal state" below (a variant with static state and no reset gave 3 FAILs that depend
  on the run order in the capability check, gap G18).
- Comparisons in float32 on the float inputs: `threshold_abs_tierA = 0` in
  `requirements/REQSET-M50T-3S4P-V0.yaml` makes integer-mV code FAIL 10 one-ulp boundary
  scenarios unless the team agrees a tolerance (gap G11, a team decision).
- Nothing that needs the MCU: HAL calls, interrupts, AFE registers, RTOS, NVM and CAN must be
  behind the entry point or stubbed. The platform does not emulate hardware; an MCU header such
  as `stm32f4xx_hal.h` does not exist on the host and stops the build.
- Only `.c` and `.h` files are used. If you keep a copy of `bms_dut_v2.h`, it must be identical
  in code to the platform's (comments and blank space may differ).

DUT configuration (`dut_params*.json`: thresholds, delays) is DUT data. The harness passes it to
the code; the oracle never reads it. The UI's "apply recommended values" writes it from the
requirement set; on the command line:
`python -m bms_core dut-config --reqset requirements/REQSET-M50T-3S4P-V0.yaml --temperature 25 --np 4 --out dut/dut_params_v2.json`.

### Firmware with internal state

Decided by the team lead on 2026-11-13: firmware that keeps state in static or global variables is
run as it is, and its results say so.

- **What the builder records.** After compiling, the builder reads the object files and lists every
  variable that lies in writable memory: variables at file scope (external or `static`) and
  `static` variables inside a function. A `const` table is not listed. The list is the block
  `internal_state` of `build_record.json` (name, scope, function, linkage, source file), written
  by DUT builder 1.3.0 or later. It comes from what the compiler made, so comments, macros and
  conditional compilation cannot hide a variable.
- **The optional reset entry.** Such firmware can define `void bms_dut_reset_v2(void)`
  (`dut/interface/bms_dut_v2_reset.h`), which puts its variables back to their start values. The
  builder then exports it next to the step entry, and the host runner (Tier A) calls it before
  every scenario. Another form of the definition is
  `interface_failed`.
- **Without a reset entry** the firmware is still judged, but a run starts with whatever the run
  before it left behind, so a result can depend on the order of the runs.
- **The closed loop (Tier B)** calls the reset entry when the simulation starts, so every run starts
  from the start state of the firmware, also the second run in the same MATLAB session. The job names
  the entry to the engine (`job.dut.reset_entry`, written from the record of the host compile check).
  Without an ok host compile check, and for firmware without a reset entry, nothing is called, and the
  start state of the firmware is left to Simulink. In a check on MATLAB R2026a (2026-11-13: two
  simulations in one session, firmware without the reset call) the second simulation also started with
  the static variables at their initial values. The platform does not rely on that behaviour of
  Simulink; where a reset entry exists it calls it. `engine/tests/test_dut_optional_entries.m` records
  what it observes.
- **The note.** The build, every Tier A result and every closed-loop result of such firmware carry
  a note with the number and the names of the variables and what was done about the reset (for a
  closed-loop result: whether the engine called the reset entry in that run). The
  platform does not check MISRA C: the note recommends a review of these variables against MISRA
  C:2012 Rules 8.7 and 8.9 (advisory), which concern the linkage and the scope of objects. The
  note is run information and never changes a verdict.

Fixtures: `tests/fixtures/team_fw/static_state` (with the reset entry: the same verdicts as the
copy without internal state) and `static_state_noreset` (3 FAILs on the 174 M50T scenarios that
come from state left by an earlier scenario).

Example: `dut/examples/gauge_host_smbus`. Its host firmware keeps a static status block, its
simulated board keeps the registers of a virtual gauge, and its reset entry is a power-on reset of
the whole board.

### Measurement resolution (Tier A, since 2026-11-21)

Decided on 2026-11-21 (the asymmetric rule). Firmware that reads its inputs through a monitor that rounds (the AFE IC +
host MCU example reads cell voltages in mV, the current in 10 mA and the temperature in 0.1 K) cannot tell a value one
float step from a threshold apart from the threshold, and the Tier A requirement set judges without tolerance. Its
descriptor can declare the steps:

```json
"measurement_resolution": {"max_group_voltage_v": 0.001, "min_group_voltage_v": 0.001, "pack_current_a": 0.01,
                           "temperature_c": 0.1}
```

- **What it changes.** A FAIL that the steps explain becomes INCONCLUSIVE with the reason code `BELOW_RESOLUTION`; the
  reason text names the exact result. For the checks of a trip requirement (false trip, trip and recovery latency, the
  enables while tripped, the fault-mask bit) the requirement is judged again with its band widened to the step of its
  input, and the FAILs are excused only when that judgement has none. For the trace (`CHK-TRACE-REFMODEL`) they are
  excused only when every mismatching sample lies at a tick where the reference trace of the inputs moved one step
  down or up differs from the exact one. Every PASS and every other FAIL stays as it is: a PASS shows that the firmware
  did what the requirement asks for these inputs (`bms_core/evidence/suite.py` `excuse_below_resolution`).
- **The probes.** The boundary values of the generated scenarios lie one float step from the thresholds, so with the
  rule alone a threshold of the firmware could be off by much more than a step unnoticed. With a declaration the suite
  therefore gets the scenarios of the family `RES` for every verified trip requirement whose input has a step: two
  steps beyond the trip threshold the firmware must trip and later recover two steps inside the recovery side
  (`BEYOND`), two steps short of it it must never trip (`SHORT`), and two steps short of the recovery threshold it must
  stay latched (`LATCHED`) (`bms_core/generator.py` `gen_resolution`). A threshold off by more than two steps FAILs.
- **What is refused.** The steps must belong to inputs of the contract, be finite numbers above 0, and none may be
  coarser than the Tier B tolerance of a requirement on that input (`resolution_problems`); otherwise the suite does
  not run. Only Tier A reads the declaration; the closed loop judges with its own tolerances, as before.
- **Where it comes from.** `python -m bms_core suite ... --dut-desc <descriptor>`; page ⑤ passes it for a built-in
  choice of page ②, which shows it. The suite result records it (`measurement_resolution`), and the report prints it
  above the suite's table.
- **The example.** The AFE IC + host MCU example declares the steps of its monitor. Its 174 Tier A scenarios give
  141 PASS / 26 FAIL / 7 INCONCLUSIVE without the declaration and, with it and its 18 probes,
  159 PASS / 0 FAIL / 33 INCONCLUSIVE. The native example run with a COV trip 10 mV late, an OT trip 1 degC late or a
  CUV recovery 50 mV off FAILs on the probes with the same declaration.

### Telemetry: what the firmware has

Decided by the team lead on 2026-11-13: the result plots compare, per battery quantity, the value of
the virtual pack with the value the firmware sees. The v2 contract carries only what is judged, so
a DUT hands out the rest through a second optional entry.

- **The optional telemetry entry.** `void bms_dut_telemetry_v2(float values[8])`
  (`dut/interface/bms_dut_v2_telemetry.h`). The platform calls it once after every call of the
  step entry. The DUT writes all eight values; a value it does not have is written as
  `BMS_DUT_V2_TLM_NONE`. The entry must not change the state of the firmware.

  | index | value | unit |
  |---|---|---|
  | 0 | highest series-group voltage as the firmware has it | V |
  | 1 | lowest series-group voltage as the firmware has it | V |
  | 2 | pack current as the firmware has it, + charge | A |
  | 3 | cell temperature as the firmware has it | degC |
  | 4 | state of charge the firmware reads or estimates | % |
  | 5 | a status word of the firmware (0 .. 16777215); its bits are the firmware's own | |
  | 6 | 1 while the firmware holds its own supply, 0 when it has let it go | |
  | 7 | free for the firmware | |

- **What the builder does** (DUT builder 1.4.0 or later). When the sources define the entry, the DLL
  exports it and `build_record.json` names it in the block `telemetry`. The parameter is one array
  or pointer of `float` and there is no return value; another form is `interface_failed`. Since
  builder 1.5.0 the export file of a DUT with an optional entry is written for that build, next to the
  DLL (`<name>.def`: the step entry and the optional entries the sources define, in the order reset,
  command, telemetry, report); `build_record.json` names it with `"generated": true`. A DUT without an
  optional entry keeps the platform's `tools/bms_dut_v2.def`.
- **Where the values go.** The host runner (Tier A) asks after every tick. The run log then has the
  columns `fw_max_group_voltage_v`, `fw_min_group_voltage_v`, `fw_pack_current_a`,
  `fw_temperature_c`, `fw_soc_pct`, `fw_status`, `fw_supply_hold` and `fw_spare`, and a run folder
  gets the file `telemetry.csv` next to `signals.csv` (`contracts/signals_csv/1`, part 1.1; named
  in the run record as `artifacts.telemetry_csv`). `signals.csv` itself is unchanged.
- **The plots.** The run plot of the report and of the UI draws these values over the DUT inputs
  ("as the firmware has it" against "seen by DUT", also in the temperature panel), adds a panel of the
  difference between both in mV, mA and mK, and in a closed-loop run draws the state of charge the
  firmware has in the SOC panel. The level of the supply-hold pin (value 6) is drawn in the FET panel,
  below the FET permissions; when it changes, the title of that panel names the change and its time.
- **Never judged.** The values are run information. No check reads them and they never change a
  verdict; the oracle keeps judging the FET permissions, the fault mask and the trip states.
- **The closed loop (Tier B)** calls the entry after every step through a second C Caller block of
  the harness and writes the same `telemetry.csv` into the run folder (`job.dut.telemetry_entry`,
  `artifacts.telemetry_csv` in result.json and in the run record). The harness of a DUT with an
  optional entry has its own DUT key; a DUT without one gets the harness model, the job and the result
  it had before.

Example: `dut/examples/gauge_host_smbus/sim/sim_telemetry.c` hands out the values the host read
from the virtual gauge over the simulated SMBus. They show the rounding of the registers (25.00
degC is read as 25.05 degC), the range of the Current register (-38.5 A is read as -32.768 A) and
the last value the host keeps over a tick without a measurement.

### Commands and reports: what reaches the pack, and what it sends out

Decided by the team lead on 2026-11-13: firmware of a pack also takes things from outside the pack
and sends things out, and the platform must be able to drive and record both. It is done in two
steps. Step one, described here: the platform gives the commands, records commands and reports, and
draws them. Step two, not built yet: checks that judge how the firmware answers a command.

- **The optional command entry.** `void bms_dut_command_v2(const float commands[16])`
  (`dut/interface/bms_dut_v2_command.h`). The platform calls it once before every call of the step
  entry, with the values that hold in that tick. A value is a level, not an event. A slot without a
  value is `BMS_DUT_V2_CMD_NONE`.

  | index | name | meaning | default |
  |---|---|---|---|
  | 0 | `charge_request` | 1: the system asks the pack to allow charging, 0: to block it | 1 |
  | 1 | `discharge_request` | 1: the system asks the pack to allow discharging, 0: to block it | 1 |
  | 2 | `shutdown_request` | 1: the system asks the pack to shut down | 0 |
  | 3 | `charger_present` | 1: a charger is connected | 0 |
  | 4 | `button` | 1: the button of the pack is pressed | 0 |
  | 5 | `fault_reset` | 1: the system asks the pack to clear its latched faults | 0 |
  | 6 | `heartbeat` | 1: the system controller is heard, 0: its messages have stopped | 1 |
  | 7 | `heater_request` | reserved: 1: the system asks for the heater | 0 |
  | 8 | `fan_request` | reserved: 1: the system asks for the fan | 0 |
  | 9 | `balancing_request` | reserved: 1: the system allows cell balancing | 0 |
  | 10 .. 15 | `spare_10` .. `spare_15` | free for the firmware and its scenarios | no value |

  The defaults are those of a pack that runs on its own. Slots 7 to 9 are reserved: the virtual pack
  has no thermal model and no balancing yet, so nothing in the simulation answers them.

- **The optional report entry.** `void bms_dut_report_v2(float values[16])`
  (`dut/interface/bms_dut_v2_report.h`). The platform calls it once after every call of the step
  entry. The DUT writes all sixteen values; a value it does not have is `BMS_DUT_V2_RPT_NONE`. The
  entry must not change the state of the firmware.

  | index | name | meaning | unit |
  |---|---|---|---|
  | 0 | `charge_voltage_v` | charge voltage the pack asks of a charger | V |
  | 1 | `charge_current_a` | charge current the pack asks of a charger | A |
  | 2 | `charge_limit_a` | highest charge current the pack grants the system | A |
  | 3 | `discharge_limit_a` | highest discharge current the pack grants the system | A |
  | 4 | `alive_counter` | a counter the firmware raises with every report it sends | |
  | 5 | `fault_pin` | 1: the fault output of the pack is active | |
  | 6 | `power_mode` | 0: running, 1: low power, 2: shut down | |
  | 7 .. 9 | `heater_drive`, `fan_drive`, `balancing_active` | reserved: 1: the firmware drives it | |
  | 10 .. 15 | `spare_10` .. `spare_15` | free for the firmware | |

- **Telemetry or report?** Telemetry is what the firmware has measured or read. The report is what it
  sends out of the pack.
- **What the builder does** (DUT builder 1.5.0 or later). When the sources define an entry, the DLL
  exports it and `build_record.json` names it in the block `command` or `report`. A definition in
  another form is `interface_failed`: the command entry takes one array or pointer of `const float`,
  the report entry one array or pointer of `float`, and neither returns a value.
- **In a scenario.** A Tier A segment can carry `commands`, a map from a command name to a number
  (`contracts/scenario/1`):

  ```yaml
  segments:
    - {ticks: 30, values: {max_group_voltage_v: 4.0, min_group_voltage_v: 3.9}}
    - {ticks: 90, values: {max_group_voltage_v: 4.0, min_group_voltage_v: 3.9}, commands: {shutdown_request: 1}}
  ```

  A command a segment leaves out has its default in that segment. A scenario without commands
  keeps the evidence key it had. A closed-loop (Tier B) scenario gives a schedule in its stimulus,
  held from each breakpoint to the next like the current request:

  ```yaml
  stimulus:
    mode: plant
    stop_time_s: 6.0
    request: {t: [0.0], i_a: [-5.0]}
    commands: {t: [0.0, 3.0], values: {shutdown_request: [0, 1]}}
  ```
- **Where the values go.** The run log of the host runner (Tier A) gets the columns `cmd_<name>` and
  `rpt_<name>`, and a run folder of either tier gets `commands.csv` and `report.csv` next to
  `signals.csv` (`contracts/signals_csv/1`, part 1.2; `artifacts.commands_csv` and
  `artifacts.report_csv` in the run record). `signals.csv` and `telemetry.csv` are unchanged.
- **The plots.** The run plot draws the commands that leave their default as rows, the requests and
  limits of the report as lines, and its flags as rows, with a row that shows whether the alive
  counter moves.
- **How such a run is judged.** The requirement set describes the protections of the pack. It does
  not describe how the pack answers a command, so the reference model of the requirements cannot
  tell whether FETs that open after a shutdown request are right. A run of a DUT with the command
  entry, in either tier, is therefore judged on the part before the first command that leaves its
  default; in the closed loop the plant log is cut at the same time as the DUT log. One check,
  `CHK-COMMAND-RESPONSE` INCONCLUSIVE with the reason code `REQ_UNDEFINED`, says from which tick on
  the run is recorded and not judged; the verdict of such a run is INCONCLUSIVE. A command that
  leaves its default in the first tick (a charger that is there from the start) leaves no tick to
  judge: the run then has this one check, and its plant envelope says that the judged part holds
  no plant sample. A scenario whose
  commands stay at their defaults is judged as before, and so is every run of a DUT without the
  command entry, which is never given a command. Two checks of the closed loop are the exception
  (since 2026-12-05, decided by the lead): `CHK-BODY-DIODE` and `CHK-REFUSED-CHARGE` read the FET
  states and the current, not a requirement row, and judge the whole run, the ticks after the
  command included; their reasons and the one of `CHK-COMMAND-RESPONSE` say so. A run that declares
  them therefore also has them when its command leaves its default in the first tick, and one whose
  body diode went over its declared limit after the command is FAIL.
- **The closed loop (Tier B)**, since 2026-11-14. The job names the entries the sources define
  (`job.dut.command_entry`, `job.dut.report_entry`) and carries the schedule (`job.stimulus.commands`).
  The harness of such a DUT has two more C Caller blocks: "DUT command" hands the DUT the sixteen
  command values of the tick, and the first DUT input passes through it, so Simulink runs it before
  the step; "DUT report" asks the DUT after the step. `run_job.m` writes `commands.csv` and
  `report.csv`. The harness of a DUT with these entries has its own DUT key; a DUT without them gets
  the harness model, the job and the result it had before.

Example: `dut/examples/gauge_host_smbus`. Its host opens both FETs while the system wants no output
and while the system controller is not heard, shuts the pack down on request, and reports what it
asks of a charger, the current limits it grants, an alive counter, its fault output and its power
mode (`README.md` of the example, "The system: commands and reports").

### A bus fault: the host MCU does not reach its IC (2026-11-24)

A fifth optional entry, `dut/interface/bms_dut_v2_bus.h`. It is of another kind than the four above: the firmware
under test does not define it. The simulation part of a DUT with a bus between a host MCU and its IC defines it, and
the platform takes the bus away with it during a run:

```c
void bms_dut_bus_lost_v2(int32_t lost);
```

- `lost` other than 0: from now on every transfer of the firmware on the bus fails (no acknowledge), a read and a
  write alike, so nothing the firmware writes reaches the IC. 0: the bus works again. A level that holds until the
  next call.
- Only the bus is taken away. The model of the IC goes on in every tick: its measurement stays valid, it protects
  and it drives its FET pins by its own decisions. That is the difference to a measurement that is not valid (every
  input NaN), where the IC cannot protect and the virtual gauge holds both FETs off.
- The platform's virtual gauge defines the entry (`dut/examples/gauge_host_smbus/sim/virtual_gauge.c`; the level is
  `VGauge_SetBusLost`). So the shipped gauge IC + host MCU example has it, and so has team firmware behind an
  adapter that builds with the platform part `virtual_gauge`. No drafted file defines it. An adapter that was
  drafted before 2026-11-24 builds with its own copies of the platform part: it gets the entry when the parts of
  today are taken for it (`adapter-refresh-parts`, or the button on the adapter page; no model is asked), after which
  a person approves it again, as for every change of a platform part.
- The builder handles it like an optional entry, from a table of its own (`bms_core.dut_build.FAULT_ENTRIES`): the
  definition must have this form and external linkage, the export file written for the build lists it, and the build
  record names it in the block `bus` (builder 1.6.0). The definition may be in a `.c` file that a source includes by
  name, as the data flash file of a virtual gauge includes `virtual_gauge.c`.
- The Python engine looks for the entry in the DLL; a job names nothing for it. It calls the entry before the
  entries of a tick in which the level changes (`stimulus.bus_lost` of the job, job/1, or the switch COM BUS LOST of a
  run that goes on, `docs/live_run.md`). The MATLAB engine is not given a job with a lost bus. The host runner
  (Tier A) does not call it.
- A DUT with an AFE has no such entry yet; the fault is not offered for it.

### How it is built (`bms_core/dut_build.py`)

- MSVC x64 is found with vswhere (Visual Studio 2022, any edition or the Build Tools, with the
  C++ x64 tools; else a newer one with those tools). The environment variable `BMS_VCVARS64`
  (full path of `vcvars64.bat`) overrides the search. No compiler gives the status
  `toolchain_missing` with a reason that says what to install.
- Before building, `build_record.json`, `build.log` and the previous `<name>.dll/.lib/.exp` of
  the output folder are deleted, and so is the DLL the previous record of that folder names when
  it had another name (`--name`), so a failed build never leaves an old DLL behind.
- Every source is compiled with the platform flags `cl /nologo /W4 /WX /TC /O2 /fp:precise`
  and the contract header force-included (`/FI dut/interface/bms_dut_v2.h`), so a definition of
  `bms_dut_step_v2` whose signature differs from the contract does not compile (for example
  C4028 under `/WX`). The folder of the contract header is added to the include path. The v2
  entry is always built against the contract header (`--interface-header none` is refused for it,
  exit code 2).
- A warning pragma in the team code cannot switch that check off (builder 1.1.0, 2026-11-09):
  after the compile, every source is preprocessed with the contract header force-included, every
  `#pragma warning(...)`, `__pragma(warning(...))` and `_Pragma("warning(...)")` is removed from
  the preprocessed text, and the text is compiled once more with the declaration-conflict warnings
  (C4026 C4028 C4029 C4030 C4031 C4211 C4273; C4026 since 1.2.0) as errors. A conflict on the
  entry, also when the definition is written through a macro, is `interface_failed`; pragmas the
  team uses for its own code (for example `#pragma warning(disable: 4100)`) change nothing. The
  record keeps the result in `interface_probe`.
- The entry must be defined in prototype form (builder 1.2.0, 2026-11-09). MSVC does not check an
  old-style (K&R) definition, `int bms_dut_step_v2(a, b, ...) double a; ... {`, against the
  prototype: it reports no C4028, only C4131, a level-4 warning that a pragma switches off, and the
  DLL then exports an entry that reads its inputs with the wrong types (170 false logic FAILs in the
  final check of 2026-11-09). Any old-style definition of the entry, also with empty parentheses
  `()`, is `interface_failed` ("the entry must be defined in prototype form; an old-style (K&R)
  definition is not checked against bms_dut_v2.h") whatever pragmas the sources hold: the probe
  finds it in the preprocessed text and also compiles with C4131 as an error, and a failed `/W4 /WX`
  compile is classified the same way. An old-style helper function of the team's own code is only
  noted in the record. A DLL built by builder 1.1.0 keeps its record and is still accepted by the
  Tier A check: rebuild team firmware built with 1.1.0.
- One build has another rule for some of its sources (builder 1.6.0, 2026-11-24): firmware with a
  drafted host adapter ([`ai_adapter.md`](ai_adapter.md), "The firmware's own files are compiled
  as they are"). That firmware was written for an MCU compiler and is under test as it is, so its
  own files are compiled without `/WX` and their warnings are counted in the record (`warn_only`).
  The drafted files, the platform part and the signature check of the entry keep the rules above.
  Team firmware attached as it is, the shipped examples and the command line of the builder do not
  have this rule, and a DUT descriptor cannot ask for it.
- The objects must define the entry; the DLL is linked with `tools/bms_dut_v2.def` and
  `/Brepro` (the same sources and flags give the same SHA-256) and must export it.
- A header that carries the include guard of the contract header (`BMS_DUT_V2_H`) but differs
  from it in code is an interface failure: the force-included platform header would otherwise
  silently replace the team's edited copy.
- `build_record.json` is always written: `status` (`ok`, `build_failed`, `interface_failed`,
  `toolchain_missing`), the compiler (path, version, how it was found), flags, the SHA-256 of
  every source, of every header in the include folders and of every header the compiler opened,
  of the contract header, the .def and the DLL, the descriptor hash, a log tail and a one-line
  English `reason` (MSVC on the demo laptop prints Korean messages; `build.log` keeps them).
  Only an `ok` build leaves a DLL. A symbol the .def file lists that no source defines is
  `interface_failed` too.
- `python -m bms_core.dut_build verify <dll>` checks a DLL against that record: same file name,
  status `ok`, the DLL's SHA-256, and the recorded sources and opened headers unchanged since the
  build (a source edited after the build makes the DLL stale: rebuild). For a folder whose last
  build failed it quotes that record's status and reason.
- Sources saved as UTF-8 (2026-11-17). The compiler reads a file without a byte order mark in the
  code page of the system. On a Windows with code page 949 a UTF-8 file with a character outside
  ASCII, a comment in Korean for example, gives C4819, and `/WX` makes it an error: the copy does
  not build although its code is correct. `utf8_source_flags(files)` chooses the flags for a set of
  files: `/O2 /fp:precise /utf-8` when all of them are UTF-8 and one holds such a character, else
  the defaults. Page ② uses it for every build of a team copy and shows the flags under the
  descriptor; `adapter-draft` uses it when no `--flags` are given. The builder itself is unchanged
  and builds with the flags it is handed: on the command line pass
  `--flags "/O2 /fp:precise /utf-8"` to `bms_core.dut_build build`. A descriptor may name the
  flags (`"flags": ["/O2", "/fp:precise", "/utf-8"]`); the pre-flight of a closed-loop run builds
  with them.

| build status | example (fixtures in `tests/fixtures/team_fw`) | reason code of every run |
|---|---|---|
| `ok` | `ok` (byte-identical to the shipped example), `bad` (well-formed code, wrong logic) | none: the DUT is judged (PASS / FAIL / INCONCLUSIVE) |
| `build_failed` | `broken_hal`: `team_bms_protect.c(7): fatal error C1083: cannot open include file 'stm32f4xx_hal.h'` | DUT_BUILD_FAILED (DUT_MISSING_SOURCE when a source or include folder does not exist) |
| `interface_failed` | `broken_noentry` (entry name only in a comment), `sigmismatch` (inputs declared `double`: C4028), `sigmismatch_pragma` (the same with `#pragma warning(disable: 4028)`), `sigmismatch_kr` and `sigmismatch_kr_pragma` (the entry in the old K&R style, without and with `#pragma warning(disable: 4131)`), a modified copy of `bms_dut_v2.h` | DUT_INTERFACE |
| `toolchain_missing` | no MSVC x64 | DUT_BUILD_FAILED |

### Attaching it

- **UI, page ② Firmware (DUT)**: choose "team firmware", give a folder path or upload a zip.
  Only `.c` and `.h` files are copied, into `runs/ui/fw/<first 12 hex of the content SHA-256>/src`
  (a zip with absolute paths, `..`, drive letters, links or reserved names is refused as a whole;
  size caps apply). The page lists the files with their hashes and the descriptor that
  `describe_folder` proposes, and "Build for Tier A (MSVC)" runs the builder. The interface status
  the page shows is that build result (compiled, entry defined and exported, signature checked),
  never a text search. Tier A then runs the team DLL; a closed-loop run is started only for a
  team DUT whose build passed and whose copy is unchanged since it was made. The build uses that
  copy, not your folder: after editing your sources, copy them again, then build. The build goes to
  `runs/ui/fw/<copy>/build/<first 12 hex of the descriptor SHA-256>/` (`bms_dut_v2.dll`,
  `build_record.json`, `build.log` and a `descriptor.json` for `run-b`; the page shows the matching
  command lines). Tier A suites started on page ⑤ are written to
  `runs/ui/SUITE-ui-<stamp>/suite_result.json`, closed-loop runs to `runs/RUN-<date>-<n>/`.
- **CLI**:
  ```powershell
  py -3.12 -m bms_core.dut_build describe <team folder>             # proposes sources, include dirs; says whether the entry is defined
  py -3.12 -m bms_core.dut_build build --source <a.c> [--source <b.c>] [--include <dir>] --out <build folder>
  py -3.12 -m bms_core suite scenarios\generated\REQSET-M50T-3S4P-V0 --reqset requirements\REQSET-M50T-3S4P-V0.yaml `
      --dut-params dut\dut_params_v2.json --dll <build folder>\bms_dut_v2.dll
  py -3.12 -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml `
      --dut-desc <descriptor>.json                                   # {"entry", "sources", "include_dirs"[, "flags"]}, paths absolute or repo-relative
  ```
  `py -3.12 -m bms_core.dut_build verify <dll>` checks a DLL against the record next to it.

### Failure semantics and exit codes

A problem of the DUT build or of its interface is never a FAIL of the DUT's logic and never a
PASS: every affected scenario is INCONCLUSIVE with one `CHK-DUT` check whose reason code says why,
and the suite and run records are still written.

- **Tier A** (`bms_core/evidence/suite.py` `open_dut`, `bms_core/harness_a/dll_runner.py`): the DLL
  is checked before the first scenario. DUT_BUILD_FAILED: no DLL, an empty or non-x64 file, a DLL
  that cannot be loaded, or a build record next to it whose status is `build_failed` /
  `toolchain_missing` (the last build of that folder failed). DUT_INTERFACE: the record says
  `interface_failed`, or the DLL does not export `bms_dut_step_v2` for a v2 configuration (there
  is no fallback to the v1 entry), or a call into the DUT raises (an access violation inside the
  DUT). DUT_RECORD_MISMATCH: the build record does not describe the loaded bytes (its DLL SHA-256
  differs), cannot be read, names another DLL (the last build of that folder made another file, so
  this one is left over), or its sources or opened headers changed after the build
  (`build_record_status: stale`: rebuild); and a DLL that exports `bms_dut_step_v2` whose signature
  check no build record proves: no record, a record built without the contract header or against
  another version of it, or a record of the builder before 1.1.0 (whose check a warning pragma
  could switch off). Such a DLL is judged only with `--allow-unverified-dll` (run, suite, mutants),
  and the suite records `interface_check: unverified`. A v1 DLL without a record (the mutants) is
  judged as before. The loader works on a copy named by the SHA-256 in the temp folder, so it never
  locks the build folder and a rebuilt DLL at the same path is really loaded.
- **Tier A runs the DUT in a worker process** (`bms_core/harness_a/worker.py`, since 2026-11-09):
  `run`, `suite`, `mutants` and the UI load the DLL in a child Python process and send it one
  scenario at a time. A DUT that calls `exit()` or `abort()`, crashes fatally, or does not return
  within 5 s + 1 ms per tick (`BMS_DUT_TIME_LIMIT_S` changes the 5 s) ends or blocks only that worker:
  the scenario is INCONCLUSIVE with DUT_RUNTIME (the reason names the exit code or the limit), the
  next scenario runs in a new worker, and the suite result is always written. Before, `exit(0)`
  ended the suite with exit code 0 and no result, `abort()` with 0xC0000409, and an endless loop
  never returned. The suite result records the mode (`dut_check.isolation`) and the restarts.
- **Tier B** (`bms_core/tier_b.py` `preflight_dut`, `engine/+bms_engine/run_job.m`): before MATLAB
  starts, every descriptor file must exist (DUT_MISSING_SOURCE), the entry must be `bms_dut_step_v2`
  (the harness's C Caller has the v2 signature; any other entry is DUT_INTERFACE without compiling),
  the sources must pass the same host build as Tier A (DUT_BUILD_FAILED / DUT_INTERFACE), and the
  host-built DLL must return from a smoke run of a few hundred ticks in a worker process (nominal,
  every trip and recovery threshold of the job's DUT params, NaN): a DUT that ends the process or
  loops is DUT_RUNTIME, one whose call raises DUT_INTERFACE. The smoke run sees only those inputs: a
  DUT that hangs or ends MATLAB only under closed-loop conditions outside them (for example a group
  voltage beyond a trip threshold that the smoke run never applies) is not found before MATLAB
  starts, and its run is reported as CHK-ENGINE SIMULATION_TIMEOUT (after the job's timeout, 1200 s
  by default) or SIMULATION_ERROR: INCONCLUSIVE with exit code 0, not DUT_RUNTIME. Without MSVC the
  signature cannot be checked on the host, and Simulink's own build only warns on a mismatching
  signature: team firmware (sources outside the repository's `dut/` folder) is then DUT_BUILD_FAILED
  ("interface not verifiable"), while the shipped examples still run and the run record says
  `interface_verified: false`. Errors of the Simulink custom-code build are classified by `run_job`
  from MATLAB error identifiers into `result.json` `error_class` (`dut_build_failed`,
  `dut_interface`, `dut_missing_source`, `engine_error`) with an English `error_reason`; the first
  three give the same DUT_* codes, any other engine error stays CHK-ENGINE SIMULATION_ERROR. Each DUT
  gets its own harness file `engine/harness/bms_harness_<Ns>s<Np>p_<DUT key>.slx` (key: entry,
  source paths and file hashes, include folders), built in a private folder and moved into the
  cache only after the whole build succeeded, so a failed team build leaves the cache unchanged and
  never touches the example's harness (harness builder 0.4.0; at most 8 keyed harnesses,
  `BMS_HARNESS_CACHE_LIMIT`). While a job runs it holds a lock file `<model>.inuse-<pid>-<ms>` next to
  its harness, so the cache bound of no MATLAB session removes that harness during the job (locks
  older than 6 hours are left by a job that ended without its cleanup and are deleted).

Exit codes of the judging commands (`run`, `suite`, `run-b`, `suite-b`, `replay`): **0** finished
without a FAIL (PASS and INCONCLUSIVE, including NOT_APPLICABLE and the plant validity gate);
**1** at least one FAIL; **2** usage error (bad arguments or input files, MATLAB not found) or an
unexpected error (printed with its traceback, never a verdict);
**3** DUT problem: the DUT could not be built, loaded or called, ended its worker process or did not
return in time (every affected scenario INCONCLUSIVE with a DUT_* reason). A FAIL wins over 3.
`mutants` ends with 1 when a judged mutant survived, else 3 when a mutant's DLL could not be judged
(it is listed as not run and left out of the kill rate), else 0. `python -m bms_core.dut_build`
and `tools\build_dut_dll.ps1` use 0 built, 2 usage error (also an output path that is a file),
3 build or interface problem, and 1 for a failed v1 unit test.

Verified end to end on 2026-11-06 with the fixtures (`runs/_p0_e2e/`, summary in
`docs/capability_status.md`): the correct copy gives the same verdicts and checks as the shipped
example on all 174 Tier A scenarios and the same checks and byte-identical logs in the closed
loop; the defective copy FAILs exactly the 23 scenarios of the capability check; the three broken
copies give 174 INCONCLUSIVE with DUT_BUILD_FAILED / DUT_INTERFACE and exit code 3 in Tier A and
INCONCLUSIVE before MATLAB starts in Tier B; a failed rebuild into the folder of a good build
leaves no DLL and no stale PASS. The review of 2026-11-08 found ways around these rules (a warning
pragma hiding C4028, a build with another name into the same folder, a record-less hand build,
sources edited after the build, a DUT that exits or loops); the fixes of 2026-11-09 and their tests
are in `tests/python/test_dut_build.py` and `tests/python/test_failure_semantics.py`. The final check
of 2026-11-09 found one more: an old-style (K&R) definition of the entry with C4131 switched off by a
pragma built `ok` and gave 170 logic FAILs; builder 1.2.0 refuses it (fixtures `sigmismatch_kr`,
`sigmismatch_kr_pragma`: `interface_failed`, every scenario INCONCLUSIVE with DUT_INTERFACE, exit code 3).

## Tier A vs Tier B use of the entry point

- Tier A (Python, ctypes) calls the DLL tick by tick with float32 inputs and exact
  control of every sample; this is where boundary, timing, fault-injection and
  mutation evidence comes from.
- Tier B (Simulink) calls the same entry through a C Caller block inside the
  closed loop with the Simscape M50T pack; Simulink Coverage instruments the same
  source (`SimAnalyzeCustomCode`).
