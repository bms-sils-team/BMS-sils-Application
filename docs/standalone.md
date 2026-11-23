# The standalone build: BMS SILS without MATLAB and MSVC

## 한국어 요약

MATLAB, Simulink, MSVC, Python이 없는 Windows PC에서 `bms_sils.exe` 하나로 앱을 쓰게 하는 묶음입니다. 폐루프는
Python 엔진(`bms_core/pyengine`)이 돌리고, 펌웨어는 함께 넣은 clang(llvm-mingw)이 빌드하며, 코드 커버리지는 LLVM으로
잽니다. MATLAB 엔진과 MSVC는 그대로 기본값이고, 이 묶음은 그 둘이 없는 PC를 위한 선택지입니다. Python 엔진은 기록된
MATLAB 실행과 비교했습니다(아래 "Compared with MATLAB"). 묶음은 `tools\standalone\build_standalone.ps1`로 만들고
`tools\standalone\smoke_standalone.py`로 점검합니다.

## What it is

One folder, `dist\bms_sils`, with `bms_sils.exe`:

- the app (`app/streamlit_app.py`) and the platform (`bms_core`), with Python and the packages of
  `tools/standalone/requirements-standalone.txt` (PyInstaller, `tools/standalone/bms_sils.spec`);
- the closed loop of the Python engine (`bms_core/pyengine`: the cells of each parallel group solved together in steps of
  at most 2 ms, the heat model, the sensor faults and the firmware DLL tick by tick), which writes the files of the MATLAB
  engine; they are judged by the same oracle;
- the clang of llvm-mingw (`toolchain\llvm-mingw-<release>`, the x86_64 parts), which builds the firmware DLLs
  (`bms_core/dut_build_clang.py`) under the build contract of the MSVC build, and measures code coverage with LLVM;
- the files the platform reads at run time (requirement sets, scenarios, DUT examples, cell parameters, contracts).

The launcher (`bms_core/standalone.py`) sets `BMS_SILS_ENGINE=python` and `BMS_SILS_TOOLCHAIN=clang` (a value set in
the environment is kept): page ⑤ starts with the Python engine, page ② builds with clang. It serves the app on
127.0.0.1 only. Runs, builds and reports go into the bundle folder (`runs\`, `build\`, `reports\`).

## Build it (on a PC of the team)

Needs python.org Python 3.12 (`py -3.12`), the internet for the packages, and the llvm-mingw release of
`tools/standalone/toolchain.json` in `<parent of the repository>\_toolchains\`.

    powershell -ExecutionPolicy Bypass -File tools\standalone\build_standalone.ps1
    py -3.12 -P tools\standalone\smoke_standalone.py

The build makes its own virtual environment (`<parent of the repository>\_venvs\standalone`); the user's Python is not
changed. The bundle of 2026-11-23 is 683 MB (the toolchain about 360 MB of it).

The smoke check copies the bundle to another folder, as onto another PC, and runs the copy as on a PC without MATLAB,
MSVC or Python (PATH reduced to System32, MATLAB and MSVC pointed to files that do not exist, the user's profile replaced
by an empty folder that must stay empty). Its steps and the result of 2026-11-23 (10 of 10):

| step | result |
|---|---|
| a child process the bundle does not run | ends with 2, no app started |
| healthcheck | the Python engine and clang found |
| the five example DLLs built with the bundled clang | every record verified |
| Tier A: the 174 scenarios generated from REQSET-M50T-3S4P-V0, clang build of the v2 example | 167 PASS, 7 INCONCLUSIVE; the verdict of every scenario equals the one of the MSVC build of the working tree |
| closed loop of SCN-COV-CL-301 with the Python engine | engine ok, LLVM coverage ok; its verdict and signals.csv equal those of the same run made from the working tree |
| report of that run | names the engine |
| the app | answers on 127.0.0.1 only; headless Edge shows its seven pages |
| the user's profile | still empty |

## Use it (on any Windows PC, x64)

1. Copy `dist\bms_sils` to the PC (a folder the user can write to, for example under Documents).
2. Start `bms_sils.exe`. The browser opens the app (http://127.0.0.1:8501, or the next free port); the console window
   keeps the app running, and closing it stops the app.
3. Once: page ② "Build the example DLLs with the bundled clang (llvm-mingw)" builds the built-in examples for Tier A.
4. Then as in the full installation: pack, firmware, requirements, scenarios, run (Tier A and the closed loop of the
   Python engine), results, report.

## Compared with MATLAB

The tolerances were fixed before the first comparison (plan of 2026-11-22). `tools/regression/compare_engines.py`
runs recorded MATLAB runs again with the Python engine:

| what | recorded MATLAB runs | result |
|---|---|---|
| the closed-loop baseline (tests/fixtures/closed_loop_baseline) | 24 | every run within 1 mV and 1e-6 A on every tick; DUT outputs, verdicts, checks and plant envelope equal (largest voltage difference 1e-7 V) |
| heat model "network", sensors, air profile, telemetry, commands, report, live runs (demonstration folder) | 9 | within the tolerances; cell temperatures within 5e-6 K (tolerance 0.1 K); 7 telemetry values one step of the firmware's resolution apart, at listed ticks whose inputs differ |
| code coverage of two recorded runs | 2 | MC/DC 1 of 43 conditions in both tools |
| heat model "lumped" (layout options, forced cooling, eight paths between the groups), two sensor cells, air profile; recorded for this comparison on 2026-11-23 (tests/fixtures/pyengine_refs/heat_lumped_500s) | 1 | within the tolerances; DUT outputs equal on every tick (OT trip at 365.2 s in both); cell temperatures within 5e-6 K; verdict (INCONCLUSIVE, ONSET_AMBIGUOUS) and checks equal |
| a pack that starts with its FETs off (the spread job of the baseline, startup_s 5; recorded on 2026-11-23, tests/fixtures/pyengine_refs/fets_off_spread_12s) | 1 | within the tolerances (largest voltage difference 1.3e-8 V); no current in the first tick in both; verdict PASS and checks equal, CHK-STARTUP-CONNECT included |

The heat of a cell in the Python engine is i²R0 + v1²/R1 + v2²/R2; with i²R0 alone the cell temperatures of a recorded
run were 1.7 K off.

## What differs from the full installation

- Noise faults draw their numbers with numpy, not with MATLAB's `randn`: the same seed gives other numbers, and the
  result names the source (`kernel.noise`).
- clang instead of MSVC: the Tier A logs of the generated M50T scenarios and of 10^5 ticks of boundary inputs equal
  those of the MSVC DLLs bit for bit for the four v2 examples; every team-firmware fixture gets the status and reason
  code of the MSVC build.
- Code coverage is LLVM source-based coverage (line, region, branch, MC/DC, function), counted otherwise than Simulink
  Coverage (statement, decision, condition, MC/DC); the two are never merged (`coverage.tool`, report section 5c).
- Not in the bundle: the MATLAB engine (page ⑤ still offers MATLAB, which needs MATLAB R2026a on the PC), the Python
  package of the API backend of the adapter draft (the command-line backend needs none), scipy.

## Licences

`licenses\` of the bundle holds the licence files of Python, of every bundled package and of llvm-mingw (LLVM:
Apache-2.0 WITH LLVM-exception; the mingw-w64 runtime and headers: ZPL 2.1 and public-domain parts). PyInstaller's
bootloader is GPL-2.0 with an exception that allows bundles under any licence.
