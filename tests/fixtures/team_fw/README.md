# Team-firmware fixtures (DUT build and load regression)

Small copies of the team-firmware variants that the capability check of 2026-11-03 (part K2) used to test the
path "a team attaches its host-BMS C sources as the DUT" (`docs/capability_status.md`, Q2). Each folder has the
layout of a host project: `Core/Src/team_bms_protect.c` and `Core/Inc/`. All of them start from `ok`, a renamed
copy of the native v2 example `dut/examples/protection_v2/bms_protection_v2.c`; the files are copied unchanged
from the check (SHA-256 of `ok/Core/Src/team_bms_protect.c` b49a047e..., of `bad/...` 1e7d428c..., the values in
`docs/capability_status.md`).

`tests/python/test_dut_build.py` builds every folder with `bms_core.dut_build.build_dut` (MSVC x64, the platform
flags `/W4 /WX /TC /O2 /fp:precise`, the interface header `dut/interface/bms_dut_v2.h` force-included with `/FI`,
`tools/bms_dut_v2.def`, `/Brepro`) and checks the status below.

| folder | what it is | expected build status | expected verdicts |
|---|---|---|---|
| `ok` | correct team copy: the v2 example renamed, only its header comment changed; `Core/Inc/bms_dut_v2.h` is an identical copy of the contract header | `ok`; the DLL exports `bms_dut_step_v2` and is byte-identical to the shipped example (`af6ca54e...` with cl 19.44.35215) | same logs and verdicts as the shipped example |
| `bad` | defect in the logic: COV trips on the (N-1)-th qualifying tick instead of the N-th (a team "compensation" of the FET delay) | `ok` (it is well-formed code) | FAIL on the COV timing scenarios (the oracle judges it; 23 of the 174 M50T scenarios in the check) |
| `broken_hal` | includes `stm32f4xx_hal.h` and calls `HAL_GetTick()`, a habit of MCU code | `build_failed` (C1083, the HAL header does not exist on the host) | none: every scenario INCONCLUSIVE, DUT_BUILD_FAILED |
| `broken_noentry` | the step function is named `TeamBms_ProtectionStep`; `bms_dut_step_v2` appears only in a comment and as the prototype in the copied contract header. `team_bms.def` is the team's own export file (exports the team name) | `interface_failed` (no object defines `bms_dut_step_v2`; with `team_bms.def` too) | none: INCONCLUSIVE, DUT_INTERFACE |
| `sigmismatch` | `bms_dut_step_v2` is defined with `double` measurement inputs and its file includes `team_cfg.h` (the contract macros without the prototype) instead of the contract header, so it compiles on its own | `interface_failed`, only because the contract header is force-included: C4028 becomes an error under `/WX` | none: INCONCLUSIVE, DUT_INTERFACE (without the check it exported the entry and gave 170 false logic FAILs) |
| `sigmismatch_pragma` | `sigmismatch` with one line `#pragma warning(disable: 4028)` before the definition (added 2026-11-09 from the review of 2026-11-08, which built it `ok` and got 170 false logic FAILs in Tier A and a FAIL in the closed loop) | `interface_failed`: the interface probe compiles the preprocessed source without its warning pragmas | none: INCONCLUSIVE, DUT_INTERFACE |
| `sigmismatch_kr` | `sigmismatch` with the entry defined in the old (K&R) style: an identifier list, the four measurement inputs declared `double` after the `)` (definition on line 118). MSVC reports no C4028 for such a definition, only C4131 (level 4). Added 2026-11-09 from the final check of the P0 work | `interface_failed`: the entry must be defined in prototype form (DUT builder 1.2.0; builder 1.1.0 gave `build_failed` on C4131) | none: INCONCLUSIVE, DUT_INTERFACE |
| `sigmismatch_kr_pragma` | `sigmismatch_kr` with one line `#pragma warning(disable: 4131)` before the definition (definition on line 119). The final check of 2026-11-09 built it `ok` with builder 1.1.0 and got 170 false logic FAILs in Tier A; the Tier B pre-flight let it through | `interface_failed`: the interface probe finds the old-style definition in the preprocessed text and compiles that text with C4131 as an error | none: INCONCLUSIVE, DUT_INTERFACE |
| `static_state` | `ok` with internal state (added 2026-11-13, `tests/python/test_dut_internal_state.py`): the counters and trip states live in two file-scope `static` arrays, the arrays of the caller are ignored, and the optional reset entry `bms_dut_reset_v2` puts them back | `ok`; the DLL exports the step entry and the reset entry; the build record lists `s_count` and `s_tripped` | same verdicts as `ok` on all 174 M50T scenarios: the host runner calls the reset before every scenario; every result carries the note about internal state |
| `static_state_noreset` | `static_state` without the reset entry | `ok`; the build record lists the two variables and no reset entry | 3 of the 174 scenarios FAIL because of state left by the scenario before (`SCN-OCC-CYCLE-X3-01`, `SCN-OCC-SENS-FROZEN-01`, `SCN-OCD-SENS-FROZEN-01` in suite order); the note says that a result can depend on the runs before it |

The test also derives variants in a temporary folder instead of keeping more fixtures: the `ok` copy whose
`bms_dut_v2.h` has two slot macros swapped (the check's `hdr` variant: a modified copy of the contract header
behind the same include guard, `interface_failed`), the `ok` copy with `long long` as the return type of the
entry (C2371, `interface_failed`), and `sigmismatch` with the other ways of hiding C4028 (`#pragma warning(push,
0)`, `__pragma`, `_Pragma`, a definition written through a macro that hides it), all `interface_failed`, next to
`ok` with its own `#pragma warning(disable: 4100 4189)`, which still builds the same DLL. For the old-style entry
it derives `sigmismatch_kr` with `push, 0`, with `__pragma` and with the identifier list written through a macro,
and the `ok` copy with its entry in the K&R style with the contract's float types (the build fails on C4244 in the
body) or with empty parentheses `()` (also behind `push, 0`): all `interface_failed` with the old-style reason. The
`ok` entry defined as `(void)` behind `push, 0` is `interface_failed` on C4026, and an old-style helper function
whose C4131 a pragma hides still builds (the record notes it).

Not copied: the check's `mv_int` (integer-mV comparisons, a tolerance question, G11), `static_state` (hidden
state, G18) and `hdr` (derived in the test, see above). The original work folder of the check lives in a
temporary session folder and is not in git.
