# Capability status: what the app can do today (state of 2026-11-03/06)

Dated note of 2026-11-30: the checks on this page ran on the then shipped cell stage S5. Since 2026-11-30 the shipped
stage is S7 ([`identification_m50t.md`](identification_m50t.md) section 7); this page is not rewritten.

## Update of 2026-11-06: P0 gaps G1-G10 implemented

The P0 gaps G1-G10 of this check were implemented on 2026-11-06 (G11 waits for the team decision on the
Tier A tolerance). The rest of this page records the capability check of 2026-11-03 as it was found and is
not rewritten; this section says what changed and where the new evidence is. The end-to-end checks ran on
the demo laptop with the check's own team-firmware variants (now kept as `tests/fixtures/team_fw`, see its
`README.md`) and wrote their outputs to `runs/_p0_e2e/` (git-ignored, like all of `runs/`): `tierA/`,
`tierB/`, `ui/` and `closed_loop_regression/`, each with a `summary.json`.

What a team gets now for Q2: attach the C sources and headers in the UI (folder path or zip) or on the
command line, build them with the platform's rules, and have Tier A and the closed loop judge them; a DUT
that does not build or does not match the interface is INCONCLUSIVE with a DUT_* reason and exit code 3,
never PASS or FAIL. What it must provide and how it is built: `docs/dut_interface.md`, "Team firmware".

| gap | implemented | evidence (2026-11-06) | still open |
|---|---|---|---|
| G1 generic DUT builder | `bms_core/dut_build.py` (`build_dut`, `describe_folder`, `verify_build_record`; CLI `python -m bms_core.dut_build build / describe / verify`), used by `tools/build_dut_dll.ps1` for its targets (three examples, and since 2026-11-21 the two host examples): MSVC found with vswhere (`BMS_VCVARS64` overrides), old DLL and record deleted before building, every source compiled with `/W4 /WX` and `/FI dut/interface/bms_dut_v2.h`, entry definition (COFF) and export (PE) checked, a modified copy of the contract header refused, `build_record.json` always written (status `ok` / `build_failed` / `interface_failed` / `toolchain_missing`, compiler, flags, SHA-256 of every source and header, English reason) | `tests/python/test_dut_build.py` (30 tests). `runs/_p0_e2e/tierA/summary.json`: `ok` builds byte-identical to the shipped example (`af6ca54e...`), `bad` builds, `broken_hal` build_failed (C1083 `stm32f4xx_hal.h`), `broken_noentry` and `sigmismatch` (C4028) interface_failed, the check's `hdr` variant interface_failed; a failed rebuild into the folder of a good build leaves no DLL. `build/` rebuilt by the script on 2026-11-06: v1 `0646d464...` and v2 `af6ca54e...` unchanged, v1-as-v2 `378d4644...` -> `f53a666c...` (identical logs on all 174 M50T scenarios) | `tools/mutants/make_mutants.py` builds the mutants with its own `cl` line (without `/WX` on purpose) and finds MSVC through the same vswhere search; its DLLs get no build record |
| G2 Tier A failure semantics | `bms_core/evidence/suite.py` `open_dut` checks the DLL and its build record before the first scenario; `bms_core/harness_a/dll_runner.py` raises `DutLoadError` with a DUT_* code instead of OSError / AttributeError, has no fallback from v2 to the v1 entry and loads a shadow copy named by the SHA-256; every scenario of a DUT that cannot be judged gets one CHK-DUT INCONCLUSIVE (DUT_BUILD_FAILED / DUT_INTERFACE / DUT_RECORD_MISMATCH), the suite and run records are still written; CLI exit codes 0 no FAIL, 1 FAIL, 2 usage error, 3 DUT problem (`bms_core/cli.py`) | `tests/python/test_failure_semantics.py` (35 tests). `runs/_p0_e2e/tierA`: `broken_hal`, `broken_noentry`, `sigmismatch` each 174 INCONCLUSIVE with DUT_BUILD_FAILED / DUT_INTERFACE / DUT_INTERFACE and exit 3 (a single `run` too, with its run record); `bad` FAILs exactly the 23 scenarios of `A_bad` with the same checks, exit 1; `ok` gives the same verdicts and checks as the shipped example on all 174 scenarios, exit 0; after a good build and a failed one in the same folder, 174 INCONCLUSIVE instead of the 167 PASS of `A_stale_after_failed_build` | a v1 DLL without any build record (the mutants) is still judged, with `build_record_status: absent`; since 2026-11-09 a v2 DLL is judged only with a record that proves its signature check (else DUT_RECORD_MISMATCH, unless `--allow-unverified-dll`), see "Review of 2026-11-08" below |
| G3 Tier B pre-flight and failure classes | `bms_core/tier_b.py` `preflight_dut` before MATLAB starts: every descriptor file must exist (DUT_MISSING_SOURCE) and the sources must pass the Tier A build (DUT_BUILD_FAILED / DUT_INTERFACE; skipped without MSVC); `engine/+bms_engine/run_job.m` classifies its errors by MATLAB identifier into `result.json` `error_class` (`dut_build_failed`, `dut_interface`, `dut_missing_source`, `engine_error`) with an English `error_reason`, which `run-b` maps to the same codes; the run record is always written | `runs/_p0_e2e/tierB/summary.json`: `broken_hal` DUT_BUILD_FAILED, `broken_noentry` and `sigmismatch` DUT_INTERFACE, a missing source DUT_MISSING_SOURCE, each in 1-6 s with `engine_status: not_run` and exit 3 (the check's `B_missing_src` ended with a FileNotFoundError and no record). `engine/tests/test_harness_cache_integrity.m` (rerun 2026-11-06, PASS): the same failures inside Simulink give `dut_build_failed` (C1083, C1189) and `dut_interface` (entry not defined, not declared, 3-argument and `double` prototypes) | Simulink still compiles the custom code with its own settings (a mismatching signature is only a warning there); the pre-flight applies the Tier A rules first, and since 2026-11-09 it refuses team firmware when no host compiler can check it |
| G4 harness-cache integrity | `engine/+bms_engine/build_harness.m` 0.4.0: one harness per DUT and topology (`bms_harness_<Ns>s<Np>p_<DUT key>.slx`, key over entry, source paths and hashes, include folders), built in a private folder and moved into the cache only after the whole build succeeded, sidecar written last, at most 8 kept (`BMS_HARNESS_CACHE_LIMIT`); `result.json` names the harness used | `engine/tests/test_harness_cache_integrity.m` PASS (180 s, `runs/harness_cache_integrity/summary.json`): failed builds leave the cache entries byte-identical, the example and the team copy run again from the cache with the same signals. `runs/_p0_e2e/tierB`: the correct team copy builds its own `bms_harness_3s4p_803c4f5f` (72.9 s) next to the example's `bms_harness_3s4p_01d36beb`; the cache files are unchanged by the broken runs; the example and the team copy then run from the cache with identical logs. Closed-loop regression below | every `.c` edit of a team copy still builds a new harness (about 30-75 s at 3S4P; G26). The unkeyed `bms_harness_<Ns>s<Np>p.*` files of the earlier builders are no longer used and may be deleted |
| G5 UI firmware attach | page ② "team firmware": folder path or zip upload; only `.c` / `.h` copied into `runs/ui/fw/<content SHA-256>/src` (unsafe zips refused as a whole, size caps); file list with hashes, descriptor proposal of `describe_folder`, "Build for Tier A (MSVC)" through `build_dut`; the interface status is the build result; Tier A runs the team DLL, the closed loop its descriptor, only after a passed build of an unchanged copy | `tests/python/test_app_firmware.py` (22 tests). `runs/_p0_e2e/ui/summary.json` (AppTest with the fixtures): `ok` attached by path and by zip (same content folder), build ok with a DLL byte-identical to the example, Tier A run without a FAIL; `broken_hal` shows build_failed and "Runs of this firmware are INCONCLUSIVE (DUT_BUILD_FAILED), never PASS or FAIL", its Tier A run is all INCONCLUSIVE and the closed-loop button is disabled; a zip with a `..` member is refused | no UI-driven closed-loop run of team firmware was made in these checks (the queue was checked with a recorder in the tests, the run itself through `run-b`) |
| G6 claims corrected | the page text, `docs/dut_interface.md` and `docs/standards_evidence_map.yaml` now describe the behaviour the code has (the build and interface checks above) | `test_page_text_makes_no_false_claims`; this update | none |
| G7 applicability guard | `bms_core/oracle/applicability.py`: before a verified requirement is judged, its applicability (tiers, ns, np, temperature, requested current, initial SOC) is compared with the run's conditions (Tier B: the job; Tier A: `--ns / --np / --temperature`); outside it one CHK-APPLICABILITY INCONCLUSIVE NOT_APPLICABLE and none of its checks | `tests/python/test_applicability.py` (13 tests: the K1 runs 1S1P, 2S3P, 4S2P and 16S8P re-judged NOT_APPLICABLE for REQ-OCD-TRIP-01; the 14 runs of `SUITE-B-20261103-164352` re-judged byte-identically). `runs/_p0_e2e/tierB`: a 2S3P copy of SCN-OCD-CL-302 gives REQ-OCD-TRIP-01 NOT_APPLICABLE (np 3 outside [4, 4]), exit 0 | Tier A checks the pack only when it is declared; OCC/OCD requirements for Np other than 4 are G13 |
| G8 UI DUT configuration follows the pack | the DUT configuration is re-derived when Np or the temperature changes, or cleared with a note; runs are blocked with the reason per channel when no OCC / OCD requirement applies; the caption and the sidebar follow the current pack | `tests/python/test_app_smoke.py` (4 new tests). `runs/_p0_e2e/ui`: Np 4 -> 3 clears the configuration and blocks runs ("no OCD trip requirement applies at Np 3"), 3 -> 4 re-derives the Np 4 values | none |
| G9 SOC in the run graph | `bms_core/report/render.py` `plot_run`: a group-SOC panel for closed-loop runs, Coulomb-counted from the logged pack current with the validity gate's equal-sharing rule and the stage capacity, labelled "derived (equal current sharing), not logged by the plant" (page ⑥ and the report) | `tests/python/test_app_smoke.py` (plot tests). `runs/_p0_e2e/ui`: the plot of `runs/RUN-20261103-0001` has the panels V, A, SOC, trip, FET and page ⑥ shows the caption | real per-cell SOC and current logging is G14 |
| G10 UI fault tab | seconds rounded to ticks (`round`, not `int`), faults kept in the session across reruns and pages, one fault per signal on several signals, per-type validation (step > 0, sigma > 0, to > from), noise seed, remove buttons | `tests/python/test_app_faults.py` (12 tests). `runs/_p0_e2e/ui`: 0.3 s -> tick 3 and 2.3 s -> tick 23 (`int` gave 2 and 22), two faults kept after a rerun and a page change, quantize step 0 refused | the fault types themselves are unchanged (G21) |

**Closed-loop regression.** The 14-scenario suite of 2026-11-03 was rerun on 2026-11-06 with the new code
exactly as recorded (`suite-b`, engine adapter, the 11 generated scenarios and the examples 301, 302, 303):
`runs/SUITE-B-20261106-191029` (runs `RUN-20261106-0001..0014`, 175.3 s of `run_job` time with the cached
harness) gives the same 8 PASS / 6 INCONCLUSIVE, the same checks of every run, byte-identical `signals.csv`
and `plant.csv`, the same job files, plant envelopes, coverage and traceability as `SUITE-B-20261103-164352`;
the only difference is the harness file name (`bms_harness_3s4p_01d36beb`, keyed). Comparison:
`runs/_p0_e2e/closed_loop_regression/comparison.json`.

**Tests.** Full pytest suite green on the final working copy (2026-11-08: 491 passed, 2 skipped network
tests; log `runs/_p0_e2e/pytest_final.log`); MATLAB on 2026-11-06:
`engine/tests/test_harness_cache_integrity.m`, `smoke_tier_b.m` and `test_plant_rc_consistency.m` PASS, and
`test_ecm_simscape_equivalence.m` and `test_parallel_group_equivalence.m` PASS with their documented numbers
(logs in `runs/_p0_e2e/matlab_tests/`).

**Review of 2026-11-08 (fixed 2026-11-09).** A review of the P0 work found ways around the rules above; all
of them now end INCONCLUSIVE with a DUT_* reason and exit code 3 (or keep the recorded verdict), with tests in
`tests/python/test_dut_build.py`, `test_failure_semantics.py` and `test_applicability.py`:
- a `#pragma warning(disable: 4028)` (or `push, 0`, `__pragma`, `_Pragma`, a definition through a macro) hid
  the signature mismatch, which then gave 170 logic FAILs in Tier A and a FAIL in the closed loop: the DUT
  builder (1.1.0) compiles the preprocessed sources once more without their warning pragmas
  (fixture `tests/fixtures/team_fw/sigmismatch_pragma`);
- a DUT that called `exit(0)` ended the Tier A suite with exit code 0 and no result, `abort()` with
  0xC0000409, an endless loop never returned: Tier A runs the DUT in a worker process with a time limit
  (DUT_RUNTIME for that scenario), and the Tier B pre-flight runs the host build for a few hundred ticks in
  that worker before MATLAB starts;
- a failed build with another `--name` left the old DLL, which was judged; a hand-built v2 DLL without a
  record, or built with `--interface-header none`, was judged; a DLL whose sources changed after the build
  was judged as ok: the builder deletes the DLL of the folder's previous record, `--interface-header none`
  is refused for the v2 entry, and the Tier A check refuses a DLL whose folder record names another DLL,
  whose recorded sources changed, or (v2) whose signature check no record proves (`--allow-unverified-dll`);
- an unloadable mutant counted as survived: it is listed as not run and left out of the kill rate;
- a current level scheduled after the end of a Tier B run made a recorded FAIL NOT_APPLICABLE: only levels
  in force count, and a later out-of-range level limits the judgement to the run before it;
- a non-v2 entry in a Tier B descriptor, and team firmware without a host compiler, are refused before
  MATLAB; a harness used by a job of another MATLAB session for longer than 15 minutes could be evicted
  while it ran: a job now holds a lock file next to its harness (`engine/tests/test_harness_cache_lock.m`).

The final check of 2026-11-09 found one more way around the signature check, fixed the same day: the entry
defined in the old (K&R) style (an identifier list, the measurement inputs declared `double`) with
`#pragma warning(disable: 4131)` in front of it built `ok` (MSVC reports no C4028 for an old-style
definition), and the Tier A suite gave 170 logic FAILs. The DUT builder 1.2.0 refuses any old-style
definition of the entry, whatever pragmas the sources hold (fixtures `tests/fixtures/team_fw/sigmismatch_kr`
and `sigmismatch_kr_pragma`: `interface_failed`, all 174 scenarios INCONCLUSIVE with DUT_INTERFACE, exit
code 3; the Tier B pre-flight refuses them before MATLAB). One case is left open on purpose: the Tier B
smoke run uses its own inputs only (nominal values, every trip and recovery threshold of the DUT params,
NaN), so a DUT that hangs or ends MATLAB only under closed-loop conditions outside those inputs is not
found by the pre-flight. Its run is reported as CHK-ENGINE SIMULATION_TIMEOUT (after the job's timeout,
1200 s by default) or SIMULATION_ERROR: INCONCLUSIVE with exit code 0, not DUT_RUNTIME.

**Initial state of charge (2026-11-16; before: the list of 2026-11-10).** Page ① has a table in place of the
comma separated list: a state of charge of the pack, a random difference of rested voltage between the series
groups (± mV, with a seed), an Override per group, and the rested cell voltage of every value. Every group always
has a value, so the warning of 2026-11-10 about a number of values that differs from Ns is gone with the list
(`tests/python/test_app_soc_table.py`; it replaces `test_app_initial_soc.py` by a decision of the team lead). The
first pack still starts at 0.99, 0.93 and 0.90.

## 요약 (한국어)

- **2026-11-06 업데이트:** 아래 요약은 2026-11-03 점검 당시 상태입니다. 그 뒤 P0 항목 G1-G10이 구현되었습니다(G11은 팀 결정 대기). 팀 펌웨어를 UI(폴더 경로 또는 zip)나 CLI로 붙여 빌드·판정할 수 있고, 빌드나 인터페이스 문제는 PASS/FAIL이 아니라 DUT_* 사유의 INCONCLUSIVE와 exit code 3으로 기록됩니다. 근거와 남은 한계는 위의 "Update of 2026-11-06" 절에 있습니다.
- 팀장이 물은 세 가지, (1) 사용자가 정한 Ns x Np의 M50T 가상 팩, (2) 팀의 호스트 BMS C 소스·헤더를 DUT로 연결, (3) 결함 주입에 대해 앱이 지금 무엇을 할 수 있는지를 2026-11-03 기능 점검 결과로 정리했습니다. 점검이 가리킨 코드는 2026-11-06까지 바뀌지 않았습니다(아래 "How current this is").
- (1) **동작함, 제한 있음.** UI는 Ns 1-16, Np 1-8을 받고, 1S1P, 2S3P, 2S4P, 4S2P, 4S4P, 16S8P를 실제로 만들어 closed loop로 돌렸습니다. 트립, FET, 차단, 재개 판정은 모든 구성에서 PASS였습니다. 제한: oracle이 요구사항의 Np 적용 범위를 보지 않아 4P용 OCD 요구사항이 1P, 2P, 3P, 8P에서도 PASS로 기록됩니다. OCC/OCD 요구사항과 DUT 임계값은 Np = 4만 있습니다. 셀 모델은 25 °C 전용이고 검증 구간은 SOC 한 구간(S5)뿐입니다. SOC와 셀별 전류는 로그에 없습니다. 16S8P는 4 s 시뮬레이션에 395 s와 4.5 GB가 듭니다.
- (2) **CLI와 파일로만 가능.** 손으로 빌드한 올바른 팀 사본은 Tier A 174개 시나리오에서 예제와 같은 판정을 받았습니다. 한 tick 일찍 트립하도록 만든 결함 사본은 미리 예측한 23개 시나리오에서만 FAIL했습니다. Tier B(`run-b --dut-desc`)도 동작했습니다. 아직 없는 것: UI 첨부, 범용 빌드, Tier A에서 빌드·인터페이스 실패를 INCONCLUSIVE로 보고하는 처리(지금은 FAIL과 같은 exit 1), 실패한 재빌드 뒤 남는 예전 DLL과 빈 harness 캐시에 대한 보호, 헤더 해시 기록.
- (3) **동작함, 제한 있음.** closed loop에서 센서 결함 5종(offset, frozen, NaN dropout, quantize, noise)이 요청한 구간에만 정확히 들어갑니다. Tier A의 센서·fail-safe 시나리오 48개는 41 PASS / 0 FAIL / 7 INCONCLUSIVE입니다. 제한: 판정은 DUT가 본 값으로만 하므로, 센서 결함이 실제 과전압이나 과전류를 4-6 s 더 숨겨도 PASS로 남습니다. UI 결함 탭에 결함이 3개 있고, intermittent 결함은 closed loop에서 거부됩니다. 액추에이터, 운전 중 plant, 통신, 그룹별 센서 결함은 아직 주입할 수 없습니다.
- 채워야 할 빈 곳은 G1-G26입니다(P0 11개, P1 9개, P2 6개). P0 합계는 개발자 1명 기준 약 7-10일입니다. 11/14 기능 동결까지 맞추기 어려우면 약 2일짜리 최소 세트(G6, G7, G8, G10, 팀 빌드를 3S4P 데모 harness와 분리)를 권합니다.
- 근거: `runs/_capcheck_k1/`(run 23개), `runs/_capcheck_k2/`(run 19개). `runs/`는 git에 없으므로, git에 들어가는 사본은 `evidence/2026-11-06/capability_check/`에 있습니다.

## About this page

The team lead asked three questions about the app: can it build the LG M50T virtual pack with the
Ns x Np the user sets (Q1), can the team attach the C sources and headers of its host BMS as the
device under test (Q2), and can it inject faults (Q3). This page gives the answers as the
capability check of 2026-11-03 found them, with the run folders behind every statement, the limits,
and the prioritised list of gaps G1-G26 with their effort.

**How the check was done (2026-11-03).** Two parts ran against the working copy of that day:
K1 (pack topology and fault injection) and K2 (team firmware path). They used the Python API and
the CLI (`run-b`, `run`, `suite`, `generate`) with MATLAB R2026a (a private MATLAB engine in K1,
`--adapter batch` in K2) and drove the UI headless with Streamlit AppTest; no closed-loop run was
started from the UI. A merge step then re-read all 42 run records, compared the Tier A suites
scenario by scenario, recomputed the fault windows and how long the real hazard lasted from
`signals.csv` (what the DUT saw) against `plant.csv` (the real values), re-hashed the CSV files said
to be identical, and re-read the code after other work had edited `app/streamlit_app.py`,
`bms_core/tier_b.py` and `bms_core/cli.py` at 13:26-13:38 that day. Everything matched, with two
corrections, both applied on this page: the defective team copy's 23 FAILs are 20 COV scenarios plus
3 combined (COMB) scenarios (K2 had written 22 COV), and the 10.9 s for which a sensor fault hid a
real hazard includes the 4.9 s the requirement already allows before a trip, so the extra exposure
caused by the fault is 4-6 s. Line numbers in the tables are those of the code of 2026-11-03.

**How current this is (2026-11-06).** Every code file the findings name was last changed before the
merged result of the check was written (2026-11-03 16:32 local time); file times on 2026-11-06,
local time: `app/streamlit_app.py` 2026-11-03 13:38, `bms_core/tier_b.py` 13:34,
`bms_core/cli.py` 13:26, `bms_core/evidence/suite.py` 13:26, `bms_core/oracle/plant_validity.py` and
`bms_core/report/render.py` 15:21, `engine/+bms_engine/build_harness.m`, `build_pack_library.m` and
`run_job.m` 2026-11-02, `bms_core/harness_a/dll_runner.py`, `tools/build_dut_dll.ps1`,
`dut/interface/bms_dut_v2.h` and `requirements/REQSET-M50T-3S4P-V0.yaml` 2026-10-27. Code changed
after the check (`bms_core/evidence/trace.py`, 2026-11-03 16:42, traceability;
`bms_core/generator_b.py`, 2026-11-06 14:14, closed-loop scenario designs; the notes of the three
closed-loop examples; tests) touches none of the findings. Spot checks of the code on 2026-11-06
found these findings unchanged: the two fixed DUT choices and the substring entry check of the
firmware page (`app/streamlit_app.py` lines 49 and 250-251), the INCONCLUSIVE promise on that page
(263-264), `int(t0 / ts)` in the fault tab (345), `suite-b` run folders under `ROOT / "runs"`
(`bms_core/cli.py` 323), the four-panel run plot (`bms_core/report/render.py` `plot_run`), and the
hard-coded VS 2022 Community `vcvars64.bat` and the three fixed targets of
`tools/build_dut_dll.ps1`. So no gap was closed between the check and the morning of 2026-11-06. One documentation step of G6 was taken on 2026-11-06: `docs/dut_interface.md` then
carried a status note under its "Plugging in team firmware" steps. Later that day the P0 gaps G1-G10 were implemented;
see "Update of 2026-11-06" at the top (the status note, the UI text and `docs/standards_evidence_map.yaml` were
replaced with the new behaviour).

**Status words.** The status column uses the check's five words: *works (verified now)* (run in this
check and judged as expected), *works with limits*, *possible via CLI/files only* (not through the
UI), *not implemented*, and *failed* (the app offers or promises it, and the check showed that it
does not work). `<k1>` and `<k2>` are the work folders of K1 and K2 (scripts, AppTest outputs, the
team firmware variants and their descriptors, logs) in a temporary session folder of the demo
laptop; they are not in git themselves ("Where the evidence is" says what was kept). Run folder
names without a path are in `runs/_capcheck_k1/` (`K1-*`) or `runs/_capcheck_k2/` (`A_*`, `B_*`).

## Q1. The M50T virtual pack with the Ns x Np the user sets: works, with limits

- The UI accepts Ns 1-16 and Np 1-8. The engine builds one M50T parallel-cell library per Np and one
  test harness per Ns x Np.
- In this check 1S1P, 2S3P, 2S4P, 4S2P, 4S4P and 16S8P were built and run in closed loop. These runs
  used the Python API and `run-b`, not the UI.
- `plant.csv` has one voltage column per series group. Groups with different SOC or cell deviations
  show different voltages. The trip, FET, cutoff and resume checks pass on every topology.
- Limits:
  - The oracle ignores the Np a requirement applies to. So the OCD requirement written for 4 cells
    in parallel (4P) is reported PASS on 1P, 2P, 3P and 8P packs.
  - Over-current requirements (OCC/OCD), `dut-config` and the UI thresholds exist only for Np = 4.
    After Np changes, the UI silently keeps the Np = 4 thresholds.
  - The cell model is 25 °C only. It is validated in one SOC bin (cell stage S5) or none (stage S3),
    so checks that depend on the cell model are INCONCLUSIVE almost everywhere.
  - No SOC or per-cell current is logged, so the promised V/I/SOC graph has no SOC.
  - 16S8P works, but 4 s of simulation takes 395 s and 4.5 GB.
- The default 3S4P pack was not re-run in this check. Its latest closed-loop suite, run after the
  check, is `runs/SUITE-B-20261103-164352` (14 scenarios: 11 on S5, the three examples on S3;
  8 PASS, 6 INCONCLUSIVE, 0 FAIL; runs `RUN-20261103-0001..0014`; `suite_result.json`).

| capability | status | evidence | limits | gaps |
|---|---|---|---|---|
| overall: LG M50T pack built with the series/parallel structure the user sets (Ns x Np) | **works with limits** | In this check six topologies other than the 3S4P default were built and run in closed loop: 1S1P, 2S3P, 2S4P, 4S2P, 16S8P (K1: `runs/_capcheck_k1/K1-T-*`, `K1-F-*`) and 4S4P (K2: `runs/_capcheck_k2/B_*`). Each run used its own harness `bms_harness_<Ns>s<Np>p` on a per-Np M50T library `bms_pack_<Np>p_rc2h` (read back from result.json in this merge), plant.csv has exactly Ns group-voltage columns, and the DUT-behaviour checks (trip latency, FET, fault mask, recovery, physical cutoff/resume, reference trace) pass on every topology. Runs went through bms_core.tier_b.run_tier_b / run-b, not through the UI. The 3S4P default was not re-run here; its latest closed-loop suite, run after this check, is runs/SUITE-B-20261103-164352 (8 PASS, 6 INCONCLUSIVE, 0 FAIL; the check named the suite before it, SUITE-B-20261102-182412, since moved to runs/_obsolete_prefix2_2026-11-02/). | The structure itself is built correctly; judgement and visibility around it are limited: no applicability check in the oracle, OCC/OCD requirements and DUT thresholds only for Np = 4, 25 °C-only cell physics with a narrow validated region, no SOC or per-cell logging, 16S8P too slow for suites. | G7, G8, G9, G13, G14, G15, G16, G25 |
| UI page 1 (Pack & cell) inputs reach the engine | **works with limits** | K1 AppTest (`<k1>/ui_check.json`): Ns 1-16, Np 1-8, temperature -40..80 °C, deviation seed 0-10000, capacity spread 0-10 %, R0/RC/tau spread 0-20 % (defaults from engine/plant/m50t_spread.json); 16S8P shows a 16 x 8 deviation table; Ns 17 is clamped to 16. The UI's `_pack_section` output for seed 1 equals the deviation and initial_soc matrices of K1's scenario copies, which reach job.json (e.g. runs/_capcheck_k1/K1-T-2S3P/job.json: ns 2, np 3, initial_soc 2 x 3). | Initial SOC only per group (a comma list cycled over Ns); no per-cell SOC, ocv_pct (fixed 0) or initial hysteresis input. Queueing replaces the scenario's whole pack block, including a stage the example pins (S3) and its own r0 matrix. Only scenarios/examples are offered for closed loop (no scenarios/generated_b). The sidebar shows the previous topology until the next rerun. | G8, G16 |
| Build and closed-loop run on non-default topologies; group SOC and cell deviations show in the group voltages | **works (verified now)** | Fresh builds (library + harness; run_job wall time; simulation time): 2S3P 67.5 + 65.4 s, 156.0 s, 16.6 s; 4S2P 22.8 + 19.3 s, 53.5 s, 10.8 s; 1S1P 13.6 + 10.9 s, 28.6 s, 3.8 s; 2S4P harness 44.3 s (4p library cached), 61.2 s (K1-F-V-BASE); 4S4P harness 96.4 s, 153.9 s (K2 B_example). Cached harness: 4.9-12.5 s per run; first simulation in a fresh engine session 37-55 s. Group SOC 0.60/0.50 on 2S3P gives 3.5425/3.4424 V at t = 0 under -30 A; 4S2P SOC 0.65/0.60/0.55/0.50 gives 3.4622/3.4113/3.3610/3.3109 V; 1S1P 3.0177 V at 6.2C. Cell deviations from UI seed 1 shift the 2S3P group voltages under -30 A by -0.55/-1.20 mV (measured spread) and -4.6/-14.8 mV (UI maximum spread) (K1-T-2S3P-SPREAD-MEAS / -MAX). Every topology: OCD trip tick 19, recovery tick 29, CHK-PHYS-CUTOFF and CHK-PHYS-RESUME PASS; the overall verdict is INCONCLUSIVE only because the REQ-CUV-SAFE-01 outcome bound is PLANT_UNVALIDATED (S3 map empty). | Run with coverage off and the Np = 4 DUT parameters (dut/dut_params_v2.json) on every Np, because no DUT config can be derived for other Np. Build times were measured while another workflow's MATLAB was running. Cells inside a group are not individually visible (no per-cell log). | G13, G14 |
| UI maximum 16S8P (128 cells) | **works with limits** | runs/_capcheck_k1/K1-T-16S8P (4 s simulated, 41 ticks): bms_pack_8p_rc2h 47.8 s, bms_harness_16s8p 212.1 s, simulation 134.0 s, run_job 395.0 s; MATLAB peak RSS 4525 MB, lowest system commit headroom 303 MB; 16 group-voltage columns; OCD trip 19, recovery 29, cutoff/resume PASS. Cached rerun runs/_capcheck_k1/K1-T-16S8P-CACHED: 170.4 s, peak RSS 3.3 GB; signals.csv and plant.csv byte-identical to the first run (re-hashed in this merge: 5162f8b1..., d7f80879...). | About 34-36 times slower than real time; on this 16 GB laptop with a second MATLAB session the commit headroom nearly ran out. Long scenarios or suites at this size are not practical before the demo. | G16 (warning), G25 |
| What the plant model supports: temperature effect and validated operating region | **works with limits** | K1: the S5 OCV and R0 tables are identical at the three temperature breakpoints and the validity temperature is [25, 25] °C, so the temperature input changes the DUT input and requirement applicability but not the cell's electrical behaviour (K1-F-T-OFFSET: plant at 25 °C throughout). S5's validity map is one SOC bin [0.3, 0.4) at -1.498..+0.509 C; S3, which the closed-loop examples pin, has an empty map. Re-read in this merge: the 7 completed K1-T runs (S3) report plant_envelope 'unvalidated' and the 14 K1-F runs (S5) 'outside'. | Plant-dependent outcome bounds (4.25 V / 2.0 V) are INCONCLUSIVE in almost every run; trip, FET and cutoff checks are not gated. No thermal model (plan decision: no data for it), so over/under-temperature can be driven only through the temperature input or a sensor fault. Widening the validated region is model work outside this check. | G16 (say it in the UI), G24 (thermal model) |
| SOC and per-cell current/SOC in the logs and graphs (team documents promise V/I/SOC graphs) | **not implemented** | Checked in this merge: plant.csv holds only t, v_group_1..v_group_Ns, i_pack_a and i_cmd_a (header of runs/_capcheck_k1/K1-T-2S3P/plant.csv; 19 columns for 16S8P). The run plot (bms_core/report/render.py plot_run, used by UI page 6 and the report) has four panels: V, A, trip, FET. The SOC used by the validity gate is computed in Python from the logged current, assuming the current splits equally inside a group (K1). | The SOC spread and circulating current inside a parallel group, which per-cell deviations create, cannot be seen; the promised SOC graph is missing. | G9 (derived SOC panel), G14 (real logging) |
| Oracle checks requirement applicability (Np, temperature) before judging a run | **not implemented** | REQ-OCC-TRIP-01 and REQ-OCD-TRIP-01 have applicability np 4..4, but bms_core/tier_b.py judge_tier_b_full (lines 105-153, re-read today) never reads applicability: REQ-OCD-TRIP-01 was judged PASS (CHK-TRIP-LATENCY, trip tick 19) on 1S1P, 2S3P, 4S2P and 16S8P. On 1S1P the 4P threshold -26.19 A is 5.4C per cell. Applicability is used only by requirements.applicable_trips (generator, dut-config, UI generation): generate --np 3 drops OCC/OCD (SENS+FS 48 -> 36 scenarios) and dut-config fails for Np other than 4 ('OCC: expected exactly one applicable trip requirement'). | A run record can be read as 'OCD conforms at any Np'. No requirement set has OCC/OCD values for other Np, although bms_core/recommend.py already scales OCC/OCD with np_cells. | G7, G13 |
| UI DUT thresholds follow a change of Np or temperature | **works with limits** | K1 AppTest: choosing Np = 3 first gives the warning 'No complete recommendation ... OCC ... Np=3', dut_params None and a disabled 'Queue closed-loop selection' button (the button 'Start' since 2026-11-29). Deriving at Np = 4 and then switching to Np = 3 keeps derived_from.np = 4 and OCD -26.19 A, with the caption 'DUT config recommended'. | So in the UI a closed-loop run at Np other than 4 is either blocked or silently uses 4P thresholds. dut_params is reset only when the requirement set changes; the caption says 'edited in UI' when params is None. | G8, G13 |
| Validation of pack inputs given in scenario or job files (deviation and initial_soc shapes) | **works with limits** | runs/_capcheck_k1/K1-T-2S3P-DEVSHAPE (the 3 x 4 r0_pct matrix on 2S3P) and K1-T-4S2P-SOCLIST (a per-group 1-D SOC list on 4S2P) both end as CHK-ENGINE INCONCLUSIVE SIMULATION_ERROR with MATLAB:getReshapeDims:notSameNumel (24.5 s and 0.17 s); the stored reason is MATLAB's Korean-locale text (re-read in this merge). | Not a false FAIL, but the reason does not tell the user what to fix. docs/architecture.md and plant_validity.group_initial_socs allow a per-group list cycled over Ns; run_job rejects it (the UI expands the list itself). A transposed matrix with the right element count would be reordered column-major without an error (code reading, not run). | G15 |

## Q2. The team's host-BMS C sources and headers as the DUT: possible via CLI/files only

- Built by hand with the platform's flags, a renamed correct team copy gives a byte-identical DLL.
  It gets the same verdicts on all 174 Tier A scenarios.
- A copy that trips COV one tick early FAILs exactly the 23 scenarios an independent model predicted.
- In Tier B, `run-b --dut-desc` runs sources from outside the repository. The correct copy logs
  byte-identical CSVs and gets coverage per team file; the defective copy FAILs.
- Missing or wrong today:
  - The UI offers only the two built-in DUTs, and its "entry found" check is a text search.
  - The build script has three fixed targets.
  - In Tier A, a build or interface failure is not reported as INCONCLUSIVE. It ends in a traceback
    or "DLL not found", with exit 1, the same code as a FAIL.
  - A wrong entry signature shows up as 170 logic FAILs.
  - A failed rebuild leaves the old DLL in place, so code that does not compile gets 167 PASS.
  - In Tier B, a failed team build leaves an empty cached harness that breaks later runs.
  - Header changes are not in the recorded hash.
- What real host code needs: a thin v2 adapter and HAL stubs; all state in the caller's
  count/tripped arrays (hidden static state gave 3 FAILs that depend on run order); float32-exact
  comparisons, unless the team agrees a tolerance (integer-mV code gave 10 FAILs). The v2 interface
  cannot carry per-group voltages, several temperatures or FET feedback.

| capability | status | evidence | limits | gaps |
|---|---|---|---|---|
| overall: a team attaches the C sources and headers planned for its host BMS; the platform builds, runs and judges them | **possible via CLI/files only** | By hand it works end to end. A renamed correct team copy built with the platform's flags (cl /W4 /WX /TC /O2 /fp:precise /LD, tools/bms_dut_v2.def, /Brepro) is byte-identical to the shipped DLL (sha256 af6ca54e...) and gives the same verdicts on all 174 Tier A scenarios; a copy that trips COV one tick early FAILs exactly the 23 scenarios an independent model predicted; Tier B run-b --dut-desc runs sources outside the repo, logs byte-identical CSVs for the correct copy, reports coverage per team file, and FAILs the defective copy. | No UI path and no generic build; the promise 'build or interface failure = INCONCLUSIVE, never FAIL' does not hold in Tier A; a failed rebuild leaves a stale DLL (PASS for code that does not compile) or an empty cached harness; header changes are not in the recorded hash. Real firmware also needs an adapter, HAL stubs, caller-owned state and float32-exact comparisons or an agreed tolerance. | G1-G6, G11, G17, G18, G22, G26 |
| UI page 2 (Firmware): attach a team folder by upload or path | **not implemented** | Re-read app/streamlit_app.py as modified 2026-11-03 13:38: DUT_CHOICES (lines 49-52) lists two built-in DUTs (dut/dut_v2_example.json, dut/dut_v1_as_v2.json); page_firmware (242-264) offers only a radio choice between them; there is no file_uploader, path input or descriptor editor; page_run uses the fixed dll/desc of the chosen entry. | The page text (263-264) tells teams to add a descriptor and 'build it with the same script', and says a build/interface failure is reported as INCONCLUSIVE; neither is true today. | G5, G6 |
| UI page 2 interface check ('sources present', 'entry found') | **failed** | The check is a substring search in the source text (lines 250-251). K2 applied the same expression to its descriptors: the copy that does not compile (HAL include) and the copy whose entry name appears only in a comment both show 'sources present: yes, entry found: yes' (`<k2>/logs/ui_check_replica.log`). | No compile, export or signature check. The 'Tier A DLL sha256' metric hashes any existing file, including a 0-byte DLL. | G1, G5 |
| Build team sources into a Tier A DLL | **possible via CLI/files only** | tools/build_dut_dll.ps1 (unchanged since 2026-10-27) has three hard-coded targets (v1, v2, v1_as_v2; other names throw) and no source or output arguments; the UI button only runs it. K2's `<k2>/build_variant.ps1` mirrors its flags and .def and rebuilt both the example and the renamed team copy to the shipped hash af6ca54e.... | The vcvars path is hard-coded to VS 2022 Community (the README asks for Build Tools). On failure the script throws without writing a record and leaves the previous DLL and build_record.json in place. | G1 |
| Tier A: a correct team DLL passed with --dll gives the same verdicts as the shipped example | **works (verified now)** | runs/_capcheck_k2/A_shipped and A_ok: 167 PASS / 0 FAIL / 7 INCONCLUSIVE each on the 174-scenario M50T suite (input snapshot in `<k2>/snapshot`). Re-compared in this merge: same verdict and identical (check, requirement, verdict, reason) entries for all 174 scenarios. A DLL path outside the repo is accepted. | CLI only; suite_result.json records only the DLL path and sha256. | G17 |
| Tier A: a defective team copy FAILs where expected and nowhere else | **works (verified now)** | runs/_capcheck_k2/A_bad (COV trips on tick N-1 instead of N): 144 PASS / 23 FAIL / 7 INCONCLUSIVE. K2's independent COV model, written from the interface contract only, predicted the same 23 scenarios and no other change. Re-counted in this merge: 20 COV scenarios plus 3 COMB scenarios that include COV; all 23 have TRACE_MISMATCH, 21 EARLY_TRIP, 2 FALSE_TRIP. | COV SENS NOISE, FROZEN, OFFSET-AWAY and DROPOUT scenarios never hold the condition for 49 ticks, so they cannot reveal this defect (as predicted). | none |
| Tier A: build or interface failure reported as INCONCLUSIVE | **failed** | broken_hal (C1083 stm32f4xx_hal.h): no DLL, 'DUT DLL not found', exit 1. broken_noentry linked with the platform .def: LNK2001 leaves a 0-byte bms_dut_v2.dll, which gives an OSError WinError 193 traceback, exit 1. The same source linked with the team's own .def: AttributeError 'function bms_protection_caller_step not found' from the v1 fallback (bms_core/harness_a/dll_runner.py 142-161), exit 1. No suite_result.json in any of the three cases. | Exit 1 is also the code for 'the suite has a FAIL', so CI cannot tell them apart. docs/dut_interface.md (61-73) and docs/standards_evidence_map.yaml ('interface checks (build/entry)') describe behaviour the code does not have. | G2, G6 |
| Tier A: entry signature (ABI) check | **not implemented** | runs/_capcheck_k2/A_sigmismatch (measurement inputs declared double, contract header not included): it exports bms_dut_step_v2, so it runs and gives 4 PASS / 170 FAIL reported as MISSED_TRIP, EARLY_TRIP and similar, i.e. as logic defects. Compiling the same source with /FI bms_dut_v2.h turns C4028 into C2220 under /WX, so a build-time check is feasible. | ctypes cannot see the signature and C linkage does not check types; an interface mismatch is reported as FAIL, against the 'never FAIL' promise. | G1 |
| Protection against stale build products after a failed rebuild (Tier A DLL, Tier B harness cache) | **failed** | Tier A: after building the correct copy and then the non-compiling copy into the same folder, the old DLL stayed (same hash and time) and the suite gave 167 PASS / 0 FAIL / 7 INCONCLUSIVE (runs/_capcheck_k2/A_stale_after_failed_build): source that does not compile, verdict PASS. Tier B: engine/+bms_engine/build_harness.m deletes the .slx (line 84), saves an empty model (89-90) and writes the sidecar only after success (306-308); after the two failed team builds the 4S4P harness was a 25,557-byte empty model with the defective DUT's sidecar, and rerunning the defective DUT gave INCONCLUSIVE Simulink:Engine:NoBlocksInModel in 15 s (B_bad_again). K2 copied that cache to `<k2>/logs/poisoned_cache_4s4p` and deleted it. | One failed team build on the shared 3S4P harness would block every later demo run until someone deletes the files; the UI keeps showing the old DLL hash. | G1, G4 |
| Tier B: team sources outside the repo run in closed loop (run-b --dut-desc) and are judged | **works (verified now)** | SCN-COV-CL-301 copy on 4S4P (`<k2>/scn/SCN-COV-CL-301-K2-4S4P.yaml`). B_example vs B_ok (correct team copy): the same 9 checks; signals.csv and plant.csv byte-identical (re-hashed in this merge: c67fd0d0..., 07f87d33...); COV trip tick 49, charge current zero from 5.0 s; coverage for team_bms_protect.c: statement 66/89, decision 37/56, condition 53/98, MC/DC 1/43. Overall INCONCLUSIVE only because the S3 outcome bound is PLANT_UNVALIDATED. B_bad (defective copy): trip on tick 48, CHK-FALSE-TRIP FAIL and CHK-TRACE-REFMODEL FAIL (73 COV ticks differ), verdict FAIL. | CLI only. Every .c change rebuilds the whole harness (96.4 s at 4S4P; 135-176 s per run), and all DUTs share one harness file per Ns x Np, so runs with different DUTs keep rebuilding each other's cache. suite-b ignores --out for its RUN folders (bms_core/cli.py cmd_suite_b, line 323). | G20, G26 |
| Tier B: build or interface failure reported as INCONCLUSIVE | **works with limits** | B_broken_hal: CHK-ENGINE INCONCLUSIVE SIMULATION_ERROR (Simulink:CustomCode:CustomCodeLibBuildError; C1083 stm32f4xx_hal.h in engine.error_report). B_broken_noentry: INCONCLUSIVE SIMULATION_ERROR ('bms_dut_step_v2' undefined, CustomCodeUndefinedFcnFilteredOut). | No DUT-specific reason code; the reason is Simulink's Korean-locale message including a MATLAB hyperlink tag. A source file missing on disk is found only after MATLAB ran: FileNotFoundError in bms_core/tier_b.py `_sha_files` (line 213), no run_record.json, exit 1 like a FAIL (B_missing_src). Tier B compiles custom code with Simulink defaults, not /W4 /WX. | G3 |
| Provenance of the team code in run records | **works with limits** | Tier B: one combined SHA-256 over the .c files goes into result.json engine.dut.sources_sha256 and run_record dut.sources_sha256 (correct copy b49a047e..., defective 1e7d428c...). Tier A: suite_result.json has dut_dll and dut_dll_sha256; a single-run record copies a build_record.json found next to the DLL without checking it (A_run_mismatch_demo claims the example's artifact af6ca54e... while the loaded DLL is 94df3c97...) and has null for a team DLL (A_run_bad). | Headers, include directories, the descriptor and compiler flags are not recorded: B_hdr (DUT checks PASS) and B_hdr_after (FAIL, MISSED_TRIP, after swapping two slot macros in a header) carry the same sources_sha256 b49a047e.... The git field names the platform commit, not the team code. | G2, G17 |
| Real host-BMS code behind the v2 entry (HAL, static state, fixed point) | **works with limits** | HAL includes do not compile on the host (broken_hal, both tiers). An adapter that keeps state in statics instead of count_in/tripped_in gives 164 / 3 / 7 in suite order (FAIL: SCN-OCC-CYCLE-X3-01, SCN-OCC-SENS-FROZEN-01, SCN-OCD-SENS-FROZEN-01) while SCN-OCC-CYCLE-X3-01 run alone PASSes (A_static_state, A_static_state_alone). Integer-mV COV/CUV comparisons give 157 / 10 / 7 (A_mv_int: THR-JUSTBELOW, REC-JUSTBEYOND, REC-INTERRUPT, TIM-INTERRUPT, INT-DUTY for both COV and CUV). | What the code must provide: an exported int bms_dut_step_v2(max/min group voltage, pack current, temperature as float, thresholds[12], delays[12], count_in[6], tripped_in[6], count_out[6], tripped_out[6], charge/discharge enable, fault_mask) with dut/interface/bms_dut_v2.h included; one call = one 0.1 s tick; slot order COV CUV OCC OCD OT UT; all state through the caller-owned arrays (v2 has no reset entry); HAL/AFE/RTOS/NVM/CAN stubbed behind the entry; a thin adapter like dut/adapters/v1_to_v2.c with no protection logic of its own. threshold_abs_tierA = 0 in REQSET-M50T makes 1 mV-resolution code FAIL boundary scenarios: a team decision. | G11, G18 |
| What the v2 interface can carry from real BMS code | **not implemented** | dut/interface/bms_dut_v2.h: inputs are max/min group voltage (the harness reduces the Ns group voltages with MinMax), one pack current and one temperature; six fixed channels; outputs are two FET enables, six trips and a fault mask; state is 6 x (count, tripped). The full group voltages exist only in plant.csv. | Cannot carry per-group or per-cell voltages and indices, several temperatures, sensor disagreement, separate charge/discharge temperature windows, FET feedback, precharge, warnings, current limits (CCL/DCL), balancing, fault codes, init/reset or multi-rate tasks. | G22 (v3, after the demo) |

### What team code must provide (v2 contract, from the check)

- An exported `int bms_dut_step_v2(...)` with the signature of `dut/interface/bms_dut_v2.h` (max/min
  group voltage, pack current, temperature as float, `thresholds[12]`, `delays[12]`, `count_in[6]`,
  `tripped_in[6]`, `count_out[6]`, `tripped_out[6]`, charge/discharge enable, `fault_mask`), with that
  header included.
- One call = one 0.1 s tick; slot order COV CUV OCC OCD OT UT.
- All state through the caller-owned arrays (v2 has no reset entry).
- HAL / AFE / RTOS / NVM / CAN stubbed behind the entry.
- A thin adapter like `dut/adapters/v1_to_v2.c`, with no protection logic of its own.
- Comparisons in float32: `threshold_abs_tierA = 0` in `requirements/REQSET-M50T-3S4P-V0.yaml` makes
  1 mV-resolution code FAIL boundary scenarios, unless the team decides on a tolerance (G11).

### Attaching team code (updated 2026-11-06)

Superseded by the P0 work: attach the folder on page ② of the UI, or build it with
`py -3.12 -m bms_core.dut_build build --source <a.c> --include <dir> --out <folder>` and run Tier A with `--dll`
and the closed loop with `run-b --dut-desc <descriptor>.json` (`docs/dut_interface.md`, "Team firmware"). A failed
build or interface check is now reported as INCONCLUSIVE (DUT_*) with exit code 3, a failed rebuild leaves no
DLL, and each DUT has its own harness file, so nothing has to be deleted by hand after a failed team build. The
path the check used on 2026-11-03, kept for the record:

1. **Build for Tier A** with the flags of `tools/build_dut_dll.ps1`, from a shell where
   `vcvars64.bat` of Visual Studio 2022 has run (`<repo>` is the repository folder):
   `cl /nologo /W4 /WX /TC /O2 /fp:precise /I <repo>\dut\interface /I <your include dirs> /LD <your sources> /Fe:bms_dut_v2.dll /link /DEF:<repo>\tools\bms_dut_v2.def /Brepro`.
   Build into a new or emptied folder and read the compiler output yourself: a failed build is not
   reported as INCONCLUSIVE, and a failed rebuild leaves the previous DLL in place (G1, G2).
2. **Tier A**: the M50T suite of README step 7 with `--dll <your folder>\bms_dut_v2.dll` (174
   scenarios in `scenarios\generated\REQSET-M50T-3S4P-V0`). Exit code 1 means a FAIL or a DLL that
   could not be loaded; read the console (G2).
3. **Tier B**: a descriptor like `dut/dut_v2_example.json` (`entry`, `sources`, `include_dirs`;
   sources outside the repository worked in the check) and
   `py -3.12 -m bms_core run-b <scenario> --reqset requirements\REQSET-M50T-3S4P-V0.yaml --dut-desc <descriptor>.json`.
   Every `.c` change rebuilds the harness of that Ns x Np, which all DUTs share (G26). Run team code
   on another topology than the 3S4P demo harness (a scenario copy with another `pack.ns` /
   `pack.np`; K2 used a copy of SCN-COV-CL-301 on 4S4P), and after a failed team build delete
   `engine/harness/bms_harness_<Ns>s<Np>p.slx` and its `.json` sidecar before the next run, as K2 did
   with its 4S4P cache (G4).

## Q3. Fault injection: works, with limits

- In closed loop, five sensor faults work on the max-group-voltage and current inputs: offset,
  frozen, NaN dropout, quantize and noise. Offset also works on the temperature input. Each changes
  the DUT input only inside the requested window, and exactly as specified.
- Tier A generates 48 sensor-fault and fail-safe (SENS + FS) scenarios: 41 PASS, 0 FAIL,
  7 INCONCLUSIVE. The 7 are INCONCLUSIVE because the behaviour after a fail-safe (REQ-FS-AFTER-01)
  is not defined.
- Limits:
  - By design, the trip checks judge what the DUT saw, and nothing checks the real plant. So a fault
    that hides a real hazard still gets PASS. With the max-voltage sensor frozen, the real voltage
    stayed at or above 4.20 V for 10.9 s before the trip, against 4.9 s without the fault.
  - The UI fault tab truncates seconds to ticks, drops applied faults when the page reruns, and
    accepts a quantize step of 0, which becomes NaN.
  - Intermittent faults are rejected in closed loop.
  - Faults on the min-group-voltage input were not tried in closed loop here.
  - Actuator (stuck FET), in-run plant (short circuit, resistance rise), communication and per-group
    sensor faults cannot be injected with v2 and the current harness.

| capability | status | evidence | limits | gaps |
|---|---|---|---|---|
| overall: fault injection | **works with limits** | Closed loop: offset, frozen, nan_dropout, quantize and noise on max_group_voltage_v and pack_current_a, plus offset on temperature_c, changed the DUT input only inside the requested window and exactly as specified (14 runs, `runs/_capcheck_k1/K1-F-*`; windows recomputed in this merge). Tier A: generated SENS and FS families, 48 scenarios, 41 PASS / 0 FAIL / 7 INCONCLUSIVE. | Only sensor faults on the four aggregated DUT inputs. Trip checks judge what the DUT saw (by design) and nothing checks the real plant exposure, so a fault that hides a real hazard still gives PASS. The UI fault tab has three defects. Intermittent and stuck-at-value faults, actuator, in-run plant, communication and per-group sensor faults are not possible. min_group_voltage_v was not injected in closed loop in this check (Tier A SENS covers it). | G10, G12, G19, G21-G24 |
| Closed-loop sensor faults offset, frozen, nan_dropout, quantize, noise (max_group_voltage_v, pack_current_a; offset also on temperature_c) | **works (verified now)** | signals.csv (what the DUT saw) vs plant.csv (true), recomputed in this merge: voltage faults set for ticks 10-89 differ on exactly 10-89 (frozen from tick 30, the first tick the true value moved), current faults set for 20-79 on 20-79 (frozen from 40), NaN dropout on 50-59; zero difference outside. Effects (2S4P, stage S5): vmax offset +0.05 V -> COV trip tick 59 (no fault: 79); vmax frozen at 4.16066 V -> 139; vmax noise sigma 0.02 V, seed 7 -> 129; vmax quantize 0.1 V -> reads 4.2 = threshold, trip 59, CHK-ONSET INCONCLUSIVE ONSET_AMBIGUOUS; current offset +10 A, frozen, or quantize 25 A -> OCD trip 99 (no fault: 59); current noise sigma 3 A -> trip 59, recovery 89 (no fault: 69); NaN for 10 ticks -> fail-safe (status -1, both FETs off, mask 0x8000003F), CHK-FS-ON-INVALID PASS, after-behaviour INCONCLUSIVE (REQ-FS-AFTER-01 undefined); temperature +35 °C -> DUT sees 60 °C, OT trip 59, recovery 119, plant stays 25 °C. | One fault per signal (a later entry wins). frozen ignores value (no stuck-at-X). Quantize step 0 becomes NaN in both tiers, i.e. a different fault. Rounding of exact halves differs (Tier A rounds half to even, Tier B away from zero: -12.5 A at step 25 A reads -0 vs -25). The same seed gives different noise in Tier A (PCG64) and Tier B (MATLAB twister). After a 1 s NaN dropout the v2 DUT keeps discharge blocked for about 5.9 s and charge to the end of the run (observed, not judged). | G21 |
| Verdict reflects the real plant hazard under a sensor fault (time from real hazard to safe state vs FTTI) | **not implemented** | Recomputed in this merge from plant.csv: without a fault the true max group voltage is >= 4.20 V for 4.9 s (49 ticks, the qualification time) before COV trips; with vmax frozen 10.9 s (109 ticks; K1: peak 4.2356 V), with vmax noise 9.9 s (99 ticks). True current <= -26.19 A lasts 1.9 s before OCD trips without a fault and 5.9 s with current offset, frozen or quantize. All of these runs are PASS, because the trip checks use the DUT's input. No FTTI or exposure check exists in bms_core (searched today); the only plant-side check is the outcome bound (4.25 V / 2.0 V), which these scenarios did not include, which is gated by the validity map, and which 4.2356 V would pass anyway. | A frozen, noisy or offset sensor can keep a real over-voltage or over-current 4-6 s beyond the requirement's qualification time with a PASS on record. Needs a plant-side check against FTTI plus sensor-plausibility requirements (stuck, rate, range, redundancy); ASIL and FTTI values are team decisions. | G12 |
| Closed-loop intermittent, stuck-at value, gain, drift, spike or delay faults, and several faults per signal | **not implemented** | scenario_to_job raises ValueError: fault type 'intermittent' is not supported in Tier B (`<k1>/check_mapping.json`). run_job knows type codes 1-5 only. Tier A realise_tier_a handles intermittent, but no generator uses it (the INT family is a square-wave stimulus, not a fault). | Intermittent and duty-cycle faults cannot be checked in closed loop. | G21 |
| UI page 4 fault-injection tab -> job -> run_job | **works with limits** | All 5 UI types x 4 signals map to run_job codes 1-5 (dropout_nan -> nan_dropout, temperature_c -> temp) (`<k1>/check_mapping.json`). AppTest: from 0.3 s -> t0_tick 2, to 2.3 s -> t1_tick 22 (`<k1>/ui_fault_persist.json`). Re-read today in app/streamlit_app.py: int(t0 / ts) and int(t1 / ts) at line 345; value/step/sigma defaults to 0.0 (line 340); the Examples tab reloads closed-loop specs from disk on every rerun (316-323). | Truncation moves 1990 of 6001 inputs (0-600 s in 0.1 s steps) one tick early; quantize with the default 0 becomes NaN and fail-safe; an applied fault disappears when the Scenarios page reruns (it survives only if you go straight to Run), so in practice one fault at a time; no seed, period, duty or stuck-value input; 'to <= from' is silently ignored. Checked headless; no UI-driven closed-loop run was made. | G10 |
| Tier A generated sensor-fault and fail-safe scenarios (M50T, 25 °C, Np 4) | **works (verified now)** | generate --families SENS,FS: 48 scenarios. SENS 36 = 6 channels x (OFFSET-INTO, OFFSET-AWAY, NOISE, FROZEN, DROPOUT-NAN, QUANT); FS 12 = NaN vmax/vmin/I, +Inf I, -Inf vmax, negative V, max < min, NaN T, T out of range, zero V, max = min, AFTER. With build/dut_v2/bms_dut_v2.dll (af6ca54e...): 41 PASS / 0 FAIL / 7 INCONCLUSIVE, the 7 being the 6 DROPOUT-NAN scenarios and FS-INPUT-AFTER (REQ-FS-AFTER-01 undefined); re-read in this merge from `<k1>/tierA/suite_np4/suite_result.json`. At Np 3: 36 scenarios (OCC/OCD dropped). | The invalid-configuration and corrupted-state cases that REQ-FS-INPUT-01 names are not generated. QUANT is designed as trip_if_observable, so an unobservable crossing counts as PASS. Fail-safe after-behaviour cannot be judged until REQ-FS-AFTER-01 is defined. | G19 |
| Actuator faults (charge/discharge FET stuck closed or open, slow opening) | **not implemented** | The harness FET is an ideal switch: i_cmd = `max(req,0)*CE_d` + `min(req,0)*DE_d` with a fixed 1-tick unit delay. job.json has no actuator-fault entry; run_job injects only into vmax, vmin, i and temp; v2 has no FET feedback input. | If injected today, a stuck FET would make CHK-PHYS-CUTOFF FAIL against the DUT, which has no input to detect it; diagnostic requirements and FET feedback (v3) are needed for a fair verdict. | G23, G22 |
| Plant faults during a run (R0 rise, internal or external short, open parallel cell, thermal runaway) | **not implemented** | Cell parameters are per-run constants set with SimulationInput.setVariable; the generated ParallelAssembly1.ssc has no fault parameters; the harness has series groups, one controlled current source and voltage sensors, with no switched short or open elements; no thermal model (fixed temperature by plan decision). | Only static stand-ins set before the run (cell deviations, initial SOC differences). | G24 |
| Per-group or per-cell sensor faults, communication loss or stale data, tick loss or jitter | **not implemented** | The injector sits after MinMax on the aggregated vmax/vmin; the DUT gets no per-group voltages, pack voltage or redundant sensor. The DUT is a C function called every tick (docs/dut_interface.md: AFE/HAL/communication out of scope), with no data-valid flag, alive counter or timestamp input. | A fault on one group's sensor, a sum-of-groups vs pack-voltage plausibility check, or a vmax-only fault on a 1S pack cannot be modelled realistically (a negative offset on 1S makes max < min and goes straight to fail-safe). Stale data can only be imitated with frozen or NaN, which the DUT cannot tell apart from real values. | G22 |
| DUT configuration or state corruption | **possible via CLI/files only** | A hand-edited dut_params JSON works in both tiers; Tier A also accepts an initial_state argument; the v2 DUT goes fail-safe through config_is_valid / state_is_valid. tests/python/test_legacy_port.py covers the v1 DLL only. | Not in the FS generator or the UI; no corruption during a Tier B run. | G19 |

## Gaps to build (G1-G26)

Priorities and efforts as the check set them on 2026-11-03. Efforts are developer-days for one
developer working with the assistant, including tests and one re-run; team decisions are not
counted. None of these gaps was closed by the check's follow-up on the morning of 2026-11-06 (see "How current this
is"); the P0 gaps G1-G10 were implemented later that day (marked below; evidence in "Update of 2026-11-06").

| gap | priority | question | effort | what to build |
|---|---|---|---|---|
| G1 | P0 | Q2 | 1-1.5 d | **Implemented 2026-11-06** (see "Update of 2026-11-06"). Generic DUT builder (new bms_core/dut_build.py, or arguments for tools/build_dut_dll.ps1): sources, include dirs and output folder as inputs; vcvars found with vswhere instead of the hard-coded VS 2022 Community path; previous DLL and build_record.json deleted before building; compile with /FI dut/interface/bms_dut_v2.h /W4 /WX so a wrong entry signature fails the build (C4028 -> C2220, shown by K2); export checked after linking; build_record.json always written (status ok / build_failed / interface_failed, compiler version and flags, SHA-256 of every .c and .h, log tail). |
| G2 | P0 | Q2 | 0.5-1 d | **Implemented 2026-11-06** (see "Update of 2026-11-06"). Tier A failure semantics (bms_core/cli.py `_dut`, cmd_run, cmd_suite; bms_core/evidence/suite.py run_suite; bms_core/harness_a/dll_runner.py 142-161): a missing or unloadable DLL, a missing bms_dut_step_v2 or a failed build_record gives suite_result.json and run records with every scenario INCONCLUSIVE (DUT_BUILD_FAILED / DUT_INTERFACE) and an exit code other than FAIL's 1; no silent v1 fallback for a v2 descriptor; refuse a build_record whose artifact hash differs from the loaded DLL. |
| G3 | P0 | Q2 | 0.5 d | **Implemented 2026-11-06** (see "Update of 2026-11-06"). Tier B pre-flight and failure classes (bms_core/tier_b.py run_tier_b): check every descriptor file before MATLAB starts; map Simulink CustomCodeLibBuildError and CustomCodeUndefinedFcnFilteredOut (and the port-layout assert in build_harness.m) to DUT_BUILD_FAILED / DUT_INTERFACE INCONCLUSIVE with the compiler line as the reason; always write run_record.json. |
| G4 | P0 | Q2 | 1-1.5 d | **Implemented 2026-11-06** (see "Update of 2026-11-06"). Harness-cache integrity (engine/+bms_engine/build_harness.m 63-90 and 306-308): build into a temporary file and swap it in only on success (at minimum delete the sidecar before rebuilding), and keep team DUT builds from overwriting the shared demo harness (e.g. one harness file per DUT source hash). Re-test with a failing and then a passing team build. |
| G5 | P0 | Q2 | 1.5-2 d | **Implemented 2026-11-06** (see "Update of 2026-11-06"). UI page 2 firmware attach (app/streamlit_app.py DUT_CHOICES 49-52, page_firmware 242-264, page_run): folder path input and/or zip upload copied to `runs/ui/fw/<sha>/`, list of .c/.h with hashes, generated descriptor preview, Build through G1, interface status taken from the build result (compiled, export found, signature checked) instead of the text search; Tier A and Tier B then use the chosen team DUT; AppTest for the page. |
| G6 | P0 | Q2 | 0.25 d | **Implemented 2026-11-06** (see "Update of 2026-11-06"). Until G1-G5 land, correct the claims: the UI text at streamlit_app.py 263-264, docs/dut_interface.md 61-73 and docs/standards_evidence_map.yaml ('interface checks (build/entry)') promise INCONCLUSIVE on build/interface failure, which Tier A does not do. |
| G7 | P0 | Q1 | 0.5 d | **Implemented 2026-11-06** (see "Update of 2026-11-06"). Applicability guard in the oracle (bms_core/tier_b.py judge_tier_b_full and the Tier A run/suite path): compare each verified requirement's applicability (ns, np, temperature, current) with the run's pack and return INCONCLUSIVE NOT_APPLICABLE instead of a verdict; regression test on the 1S1P and 2S3P records in runs/_capcheck_k1. |
| G8 | P0 | Q1 | 0.5 d | **Implemented 2026-11-06** (see "Update of 2026-11-06"). UI DUT config follows the pack: re-derive or clear dut_params when Np or temperature changes, block a run with a clear message when no OCC/OCD requirement applies, fix the 'edited in UI' caption when params is None and the sidebar that lags one rerun. |
| G9 | P0 | Q1 | 0.5 d | **Implemented 2026-11-06** (see "Update of 2026-11-06"). SOC in the run graph (the team documents promise V/I/SOC): a group-SOC panel in bms_core/report/render.py plot_run, computed from the logged current with the equal-sharing rule the validity gate already uses and labelled 'derived'; real per-cell logging is G14. |
| G10 | P0 | Q3 | 0.5-1 d | **Implemented 2026-11-06** (see "Update of 2026-11-06"). UI fault tab (app/streamlit_app.py 333-346): round(t / ts) instead of int(); keep applied faults in session state so a rerun does not drop them; one fault per signal on several signals; per-type validation (quantize step > 0, noise sigma > 0, to > from); a seed input; AppTest. |
| G11 | P0 (team decision first) | Q2 | team decision, then 0.5 d | Tier A tolerance for real firmware: threshold_abs_tierA = 0 in requirements/REQSET-M50T-3S4P-V0.yaml makes 1 mV-resolution code FAIL 10 one-ulp boundary scenarios (A_mv_int). Decide between a measurement-resolution tolerance and 'the DUT must compare in float32', then implement and document it. |
| G12 | P1, recommended for the demo's sensor-fault step | Q3 | 1-1.5 d + team FTTI values | Plant-side exposure check: from plant.csv, time from the true signal crossing the trip threshold to the safe state (current cut) against qualification time + FTTI; until FTTI is approved, report it next to the PASS as INCONCLUSIVE REQ_UNDEFINED or as an observation (vmax frozen: 10.9 s vs 4.9 s). Sensor-plausibility requirements (stuck, rate, range, redundancy) go into the safety design. |
| G13 | P1 | Q1 | 1-1.5 d + team approval of values | OCC/OCD requirements for Np other than 4: Np-parameterised entries, or one requirement set per Np generated with bms_core/recommend.py (it already scales with np_cells), status assumed, so dut-config, UI recommendations and judged OCC/OCD work for Np 1-8. |
| G14 | P1 | Q1 | 1.5-2 d | Real SOC and current logging from Simscape: per-group SOC, and per-cell current and SOC where affordable, into plant.csv and the plot; measure the cost at 16S8P; rebuild the cached harnesses. |
| G15 | P1 | Q1 | 0.5 d | Python-side pack input check before MATLAB: Ns x Np shapes for initial_soc and deviation, per-group lists expanded as plant_validity.group_initial_socs allows, transposed matrices rejected, an English error message instead of MATLAB's reshape error. |
| G16 | P1 | Q1/Q3 | 0.5-0.75 d | UI pack and scenario pages: offer scenarios/generated_b next to the examples; warn before overwriting a stage or deviation matrix the scenario pins; warn above a tested pack size (16S8P: 395 s for 4 s simulated, 4.5 GB peak); say that temperature changes only the DUT input (the cell model is 25 °C). Per-cell SOC and ocv_pct inputs only if time allows. |
| G17 | P1 | Q2 | 0.5 d | Provenance: per-file SHA-256 of sources and of the headers in the include dirs, descriptor hash, compiler and flags, in Tier A suite/run records and Tier B run records (B_hdr vs B_hdr_after: different behaviour, same recorded hash). |
| G18 | P1 | Q2 | 0.5-1 d | Hidden-state check for team code: run the suite a second time in another order, or repeat a tick with the same count/tripped input, and flag different outputs (static-state variant: 3 order-dependent FAILs); state 'all state through the arrays, no statics' in docs/dut_interface.md. |
| G19 | P1 | Q3 | 0.5-1 d + team definition | Fail-safe coverage: generate the invalid-configuration and corrupted-state cases that REQ-FS-INPUT-01 names (Tier A, through params and initial_state); define REQ-FS-AFTER-01 so the 7 Tier A scenarios and the NaN closed-loop runs stop being INCONCLUSIVE (about 0.5 d to add the check once it is defined). |
| G20 | P1 | Q2 | 0.5 d | CLI hygiene for parallel use: suite-b RUN folders under --out (bms_core/cli.py cmd_suite_b uses ROOT/runs, line 323); the engine adapter attaches only to the named shared session. |
| G21 | P2 | Q3 | 1.5-2 d | Closed-loop fault model breadth (engine/+bms_engine/run_job.m injector, job schema, bms_core/tier_b.py scenario_to_job): intermittent (period, duty), stuck-at value, gain, drift/ramp, spike, delay, several faults per signal; one rounding rule and a pre-generated noise sequence shared by both tiers (today half-to-even vs away-from-zero, PCG64 vs MATLAB twister). Needs a rebuild of every cached harness. |
| G22 | P2 | Q2/Q3 | 2-3 weeks | DUT interface v3 (dut/interface/bms_dut_v3.h, harness, oracle, requirement schema, generator): per-group voltage array with indices, several temperatures with a sensor map, stack voltage, optional second current sensor, FET feedback, per-sensor valid flags, timestamp or alive counter; outputs for FET commands incl. precharge, per-channel trips with indices, warnings, CCL/DCL, balancing mask, fault codes; caller-owned state blob with init/reset and a version query; a versioned config struct with separate charge/discharge temperature windows. Prerequisite for per-group sensor faults, communication/stale-data faults and fair actuator-fault verdicts. |
| G23 | P2 | Q3 | 2-3 d | Actuator faults (charge/discharge FET stuck closed or open, slow opening, partial conduction) in the harness FET model and job schema, with diagnostic requirements; a fair DUT verdict needs FET feedback (G22). |
| G24 | P2 | Q3 | 3-5 d | Plant faults during a run: switched short resistance across a group or cell, time-varying R0 or capacity, an open parallel cell; and a thermal model (needs data, e.g. Zenodo 6421061) so over-temperature becomes a plant hazard. |
| G25 | P2 | Q1 | 3-5 d | Large-pack speed: a reduced model that lumps identical cells, or solver tuning (16S8P: 395 s for 4 s simulated, 170 s cached, 4.5 GB peak). |
| G26 | P2 | Q2 | 2-3 d | Separate the DUT custom code from the Simscape plant (model reference or a DUT library) so a .c change no longer rebuilds the whole harness (96.4 s at 4S4P) and different DUTs stop rebuilding each other's cache. |

### Before the demo on 11/25 (planning notes of the check)

- The P0 items add up to about 7-10 days:
  - firmware attach in the UI, with a generic build, an interface check at build time, INCONCLUSIVE
    on build or interface failure, and protection of the harness cache (G1-G6, about 5-7 days);
  - an applicability check in the oracle, DUT settings that follow Np, and a derived SOC panel
    (G7-G9, 1.5 days);
  - fault-tab fixes (G10, 0.5-1 day);
  - one team decision on the Tier A tolerance for integer firmware (G11).
- The plan freezes features on 11/14, which is 8 working days from 11/04, so this is tight.
- Status on 2026-11-06: G1-G10 are implemented ("Update of 2026-11-06"); G11 waits for the team decision.
- If it does not fit, the minimum honest set takes about 2 days:
  - correct the UI and document claims, and show team firmware through the CLI (G6);
  - add the applicability check and the DUT-settings reset (G7, G8);
  - fix the fault tab (G10);
  - keep team builds away from the 3S4P demo harness.
- After the demo (P2): the v3 interface, actuator, plant and communication faults, a thermal model,
  and faster large packs.

## Where the evidence is

- `runs/_capcheck_k1/` (K1, 23 run folders): topologies `K1-T-1S1P`, `K1-T-2S3P`,
  `K1-T-2S3P-SPREAD-MEAS`, `K1-T-2S3P-SPREAD-MAX`, `K1-T-2S3P-DEVSHAPE`, `K1-T-4S2P`,
  `K1-T-4S2P-SOCLIST`, `K1-T-16S8P`, `K1-T-16S8P-CACHED`; voltage-sensor faults on 2S4P `K1-F-V-BASE`,
  `-OFFSET`, `-FROZEN`, `-NOISE`, `-QUANT`, `-QUANT0`, `-NAN`; current-sensor faults on 2S4P
  `K1-F-I-BASE`, `-OFFSET`, `-FROZEN`, `-NOISE`, `-QUANT`, `-NAN`; temperature-sensor offset
  `K1-F-T-OFFSET`.
- `runs/_capcheck_k2/` (K2, 19 folders): Tier A suites `A_shipped`, `A_ok`, `A_bad`, `A_sigmismatch`,
  `A_mv_int`, `A_static_state`, `A_static_state_alone`, `A_stale_after_failed_build`; Tier A single
  runs `A_run_bad`, `A_run_mismatch_demo`; Tier B runs `B_example`, `B_ok`, `B_bad`, `B_bad_again`,
  `B_broken_hal`, `B_broken_noentry`, `B_hdr`, `B_hdr_after`, `B_missing_src`. Each single run and
  Tier B case wrote its run into its own folder as `RUN-20261103-0001`; that is not the run of the
  same name in `runs/`. The Tier A runs with broken builds (broken_hal, broken_noentry) wrote no
  `suite_result.json`, so they have no folder; their output is in K2's logs.
- `runs/` is not in git. The evidence snapshot `evidence/2026-11-06/capability_check/` keeps the
  capability-check evidence in the repository; `evidence/README.md` says what the snapshot holds.
- This page is written from the merged results of the check, `capcheck_summary.txt` and
  `capcheck_result.json` (written 2026-11-03 16:32 in a temporary session folder; byte-identical
  copies in `evidence/2026-11-06/capability_check/`), and checked against the run folders above.
  Changed from the check's wording: hash
  prefixes end in three dots, and the sentence on the 3S4P default in the first row of the Q1 table
  names the suite run after the check instead of the one the check named.
