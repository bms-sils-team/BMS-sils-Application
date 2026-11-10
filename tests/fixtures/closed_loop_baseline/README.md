# Closed-loop baseline of 2026-11-10 (reference of gate G-CL)

## 한국어 요약

이 폴더는 2026-11-10에 커밋 `f43646a`의 깨끗한 작업 트리에서 MATLAB batch 어댑터로 기록한 폐루프(Tier B) 실행
24개의 기준선입니다. 게이트 G-CL의 기준입니다. 폐루프를 바꾸지 않아야 하는 변경은 이 로그를 바이트 그대로, 판정
결과를 검사 필드 하나하나까지 그대로 다시 만들어야 합니다. 이것은 동등성 확인을 위한 개발 증거이며 시연 증거나
릴리스 증거가 아닙니다.

- 구성: `suite1`(생성 시나리오 11개와 예제 301·302·303, 기록된 결과 PASS 8 / INCONCLUSIVE 6), `suite2`(추가
  시나리오 9개, 시나리오 파일은 `scenarios/`에 함께 보관, PASS 4 / INCONCLUSIVE 5), `runb`(301의 `run-b` 한 번,
  결정성 확인용). 실행 폴더마다 signals.csv, plant.csv, job.json은 원본 바이트 그대로이고, result.json과
  run_record.json은 PC 경로와 호스트 이름만 자리표시자로 바꿨습니다. 두 suite의 suite_result.json(경로 없음)은
  기록된 추적성과 개수를 비교하려고 그대로 넣었습니다. 커버리지 데이터와 MATLAB 로그는 넣지 않았습니다.
- 자리표시자 규칙: 실행한 작업 트리는 `<repo>`, 기록 출력 폴더는 `<out>`, 사용자 임시 폴더는 `<tmp>`, 사용자
  폴더는 `<home>`, Program Files는 `<programfiles>`, `"host"` 값은 `<host>`입니다. 경로의 앞부분만 바꾸고 나머지는
  그대로 둡니다. `MANIFEST.tsv`에 파일마다 원본과 저장본의 크기와 SHA-256이 있습니다.
- `.gitattributes`의 `* -text` 때문에 git이 이 폴더의 줄바꿈을 바꾸지 않습니다(CSV와 job.json은 CRLF입니다).
- 저장소 루트의 `.gitignore`는 이름이 `runs`인 폴더를 모두 무시합니다. 이 폴더의 `.gitignore`(`!runs/`)가
  `suite1/runs`와 `suite2/runs`를 다시 포함시킵니다. 이 파일이 없으면 git이 실행 폴더 23개를 아무 메시지 없이 빼고
  커밋합니다. 테스트가 git으로 이 폴더의 모든 파일이 무시되지 않는지 확인합니다.
- 비교 도구는 `tools/regression/compare_closed_loop.py`이고 종료 코드는 0 일치, 1 불일치, 2 사용 오류입니다.
  MATLAB 없이 기록된 폴더만 다시 판정하려면 `--rejudge`만 줍니다.
- 이 폴더는 팀장이 새 기준선을 승인할 때만 바뀝니다.

## What this is

The 24 closed-loop (Tier B) runs that were recorded on 2026-11-10 at commit `f43646a`
(`f43646a39c8fbbfe636e3dad2081638f088e4366`) in a clean worktree, with the batch adapter, on the team lead's laptop, the
canonical gate machine (docs/architecture_modules.md, section 8). They are the reference of gate G-CL: a change that is
meant to leave the closed loop as it is must give these logs byte for byte and these results field by field.

This is development evidence for equivalence checks. It is not demo evidence and not release evidence; demo evidence is
recorded separately, from the demo commit.

The fixture was taken from the recording folder on 2026-11-11 (step S1, decision ARCH-03). It changes only when the team
lead approves a new baseline; then all 24 runs are recorded again and frozen again with the command below.

## Contents

| path | what |
|---|---|
| `suite1/` | suite 1: the 11 scenarios of `scenarios/generated_b/REQSET-M50T-3S4P-V0` and `scenarios/examples/SCN-COV-CL-301`, `-302`, `-303`; recorded 8 PASS, 6 INCONCLUSIVE |
| `suite2/` | suite 2: the 9 extra scenarios of `scenarios/` (301 at 10 and 40 degC, 301 on 4S2P, an OT temperature offset, a CUV vmin offset, a temperature NaN dropout, an OT ramp with a frozen temperature, synthetic mode, current noise); recorded 4 PASS, 5 INCONCLUSIVE |
| `runb/` | one `run-b` of SCN-COV-CL-301 (determinism: its logs equal those of suite 1's run of the same scenario) |
| `scenarios/` | the 9 extra scenario files of suite 2, byte copies (LF) |
| `<suite>/suite_result.json` | the suite result as `suite-b` wrote it (counts, traceability, every check), a byte copy; it holds no machine path |
| `<run folder>/signals.csv`, `plant.csv`, `job.json` | byte copies (CRLF, as the recording wrote them) |
| `<run folder>/result.json`, `run_record.json` | copies with the placeholder rule below applied; line endings as recorded (result.json LF, run_record.json CRLF) |
| `MANIFEST.tsv` | every data file with its stored and its original size and SHA-256 |
| `.gitattributes` | `* -text`: git never converts line endings in this folder |
| `.gitignore` | `!runs/`: the repository's root `.gitignore` ignores every folder named `runs/` (run outputs); this line keeps `suite1/runs/` and `suite2/runs/`, which hold 23 of the 24 run folders, so that a commit never leaves them out |

Not included (they stay with the recording): the coverage folders, `matlab_batch.log`, the suites' `.jsonl` summaries,
the harness cache, the MATLAB test logs, the pytest outputs and the recording's own manifest (it holds machine paths).

| run folder | scenario | pack | stimulus | faults | verdict | reason codes |
|---|---|---|---|---|---|---|
| `runb/RUN-20261110-0001` | SCN-COV-CL-301 | 3S4P, S3, 25 degC | plant | - | INCONCLUSIVE | NOT_REACHED_BY_DESIGN, PLANT_UNVALIDATED |
| `suite1/runs/RUN-20261110-0001` | SCN-CL-COV-CHARGE-01 | 3S4P, S5, 25 degC | plant | - | PASS | NOT_REACHED_BY_DESIGN |
| `suite1/runs/RUN-20261110-0002` | SCN-CL-COV-NSNP-SPREAD-01 | 3S4P, S5, 25 degC | plant | - | PASS | NOT_REACHED_BY_DESIGN |
| `suite1/runs/RUN-20261110-0003` | SCN-CL-COV-SAFE-01 | 3S4P, S5, 25 degC | plant | - | INCONCLUSIVE | PLANT_OUT_OF_VALIDITY |
| `suite1/runs/RUN-20261110-0004` | SCN-CL-CUV-DISCHARGE-01 | 3S4P, S5, 25 degC | plant | - | PASS | NOT_REACHED_BY_DESIGN |
| `suite1/runs/RUN-20261110-0005` | SCN-CL-CUV-SAFE-01 | 3S4P, S5, 25 degC | plant | - | INCONCLUSIVE | PLANT_OUT_OF_VALIDITY |
| `suite1/runs/RUN-20261110-0006` | SCN-CL-OCC-STEP-01 | 3S4P, S5, 25 degC | plant | - | PASS | all OK |
| `suite1/runs/RUN-20261110-0007` | SCN-CL-OCC-VALIDITY-DEMO-01 | 3S4P, S5, 25 degC | plant | - | INCONCLUSIVE | PLANT_OUT_OF_VALIDITY |
| `suite1/runs/RUN-20261110-0008` | SCN-CL-OCD-STEP-01 | 3S4P, S5, 25 degC | plant | - | PASS | all OK |
| `suite1/runs/RUN-20261110-0009` | SCN-CL-OCD-VALIDITY-INSIDE-01 | 3S4P, S5, 25 degC | plant | - | PASS | all OK |
| `suite1/runs/RUN-20261110-0010` | SCN-CL-OT-RAMP-01 | 3S4P, S5, 25 degC | plant | - | PASS | NOT_REACHED_BY_DESIGN |
| `suite1/runs/RUN-20261110-0011` | SCN-CL-UT-RAMP-01 | 3S4P, S5, 25 degC | plant | - | PASS | NOT_REACHED_BY_DESIGN |
| `suite1/runs/RUN-20261110-0012` | SCN-COV-CL-301 | 3S4P, S3, 25 degC | plant | - | INCONCLUSIVE | NOT_REACHED_BY_DESIGN, PLANT_UNVALIDATED |
| `suite1/runs/RUN-20261110-0013` | SCN-OCD-CL-302 | 3S4P, S3, 25 degC | plant | - | INCONCLUSIVE | PLANT_UNVALIDATED |
| `suite1/runs/RUN-20261110-0014` | SCN-COV-CL-303 | 3S4P, S3, 25 degC | plant | frozen vmax | INCONCLUSIVE | NOT_REACHED_BY_DESIGN, PLANT_UNVALIDATED |
| `suite2/runs/RUN-20261110-0015` | SCN-COV-CL-301-4S2P | 4S2P, S3, 25 degC | plant | - | INCONCLUSIVE | NOT_REACHED_BY_DESIGN, PLANT_UNVALIDATED |
| `suite2/runs/RUN-20261110-0016` | SCN-COV-CL-301-T10 | 3S4P, S3, 10 degC | plant | - | INCONCLUSIVE | NOT_REACHED_BY_DESIGN, PLANT_UNVALIDATED |
| `suite2/runs/RUN-20261110-0017` | SCN-COV-CL-301-T40 | 3S4P, S3, 40 degC | plant | - | INCONCLUSIVE | NOT_REACHED_BY_DESIGN, PLANT_UNVALIDATED |
| `suite2/runs/RUN-20261110-0018` | SCN-CUV-CL-VFAULT | 3S4P, S5, 25 degC | plant | offset vmin | PASS | all OK |
| `suite2/runs/RUN-20261110-0019` | SCN-FS-CL-TEMPNAN | 3S4P, S5, 25 degC | plant | nan_dropout temp | INCONCLUSIVE | REQ_UNDEFINED |
| `suite2/runs/RUN-20261110-0020` | SCN-OCC-CL-INOISE | 3S4P, S5, 25 degC | plant | noise i | PASS | NOT_REACHED_BY_DESIGN |
| `suite2/runs/RUN-20261110-0021` | SCN-OT-CL-RAMP-FROZEN | 3S4P, S5, 25 degC | plant | frozen temp | PASS | NOT_REACHED_BY_DESIGN |
| `suite2/runs/RUN-20261110-0022` | SCN-OT-CL-SYNTHETIC | 3S4P, S5, 25 degC | synthetic | - | INCONCLUSIVE | NOT_REQUESTED |
| `suite2/runs/RUN-20261110-0023` | SCN-OT-CL-TEMPFAULT | 3S4P, S5, 25 degC | plant | offset temp | PASS | all OK |

The run ids repeat between `runb/` and `suite1/` because `run-b` and `suite-b` numbered their folders independently.

## How it was recorded

In a clean worktree at `f43646a` (a sibling of the main clone, so that `..\data` was found), with Python 3.12 (`-P`,
`PYTHONPATH` = the worktree), MATLAB R2026a Update 5, MSVC 19.44 for the DUT host build and coverage on (the default).
`<repo>` is that worktree and the working directory, `<out>` the recording folder:

```
python -P -m bms_core suite-b scenarios\generated_b\REQSET-M50T-3S4P-V0 scenarios\examples\SCN-COV-CL-301.yaml scenarios\examples\SCN-OCD-CL-302.yaml scenarios\examples\SCN-COV-CL-303.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --adapter batch --out <out>\closed_loop\suite1
python -P -m bms_core suite-b <out>\scenarios_extra --reqset requirements\REQSET-M50T-3S4P-V0.yaml --adapter batch --out <out>\closed_loop\suite2
python -P -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --adapter batch --out <out>\closed_loop\runb
```

All three ended with exit 0 (1277.6 s, 618.7 s and 69.3 s). `suite-b` writes its run folders to `<repo>\runs` whatever
`--out` says; they were copied into `<out>\closed_loop\suite1\runs` and `suite2\runs`. The first run built the harness
`bms_harness_3s4p_6b80ea31` (builder 0.4.0) and the 4S2P run built `bms_harness_4s2p_6b80ea31`; the other runs used
the cache. `<out>\scenarios_extra` held the 9 files that are now in `scenarios/`.

The fixture was made from the recording folder with

```
py -3.12 -P tools\regression\compare_closed_loop.py --freeze <out> --out tests\fixtures\closed_loop_baseline
```

which takes `<repo>` and `<out>` from the recording's manifest, checks every source file against the recording's own
file list (size and SHA-256), copies or converts it, and writes `.gitattributes`, `.gitignore` and `MANIFEST.tsv`.
Freezing the same folder twice gives the same bytes.

## Placeholder rule (result.json and run_record.json)

The two JSON files of every run held absolute paths of the recording laptop (the worktree, the temporary folder of the
DUT host build, the compiler) and its host name. The rule works on the JSON text and replaces, in this order, every
occurrence of:

1. an explicit root, the longest first: `<repo>` for the worktree that ran the jobs, `<out>` for the recording folder;
2. `<tmp>` for `X:\Users\<name>\AppData\Local\Temp`, `<home>` for `X:\Users\<name>`, `<programfiles-x86>` for
   `X:\Program Files (x86)` and `<programfiles>` for `X:\Program Files`, with any drive letter, either separator and in
   any case;
3. the value of every `"host"` key: `<host>`.

Only the root of a path is replaced; the rest of the path keeps its separators, so `X:\...\engine\plant\m50t_s3.json`
becomes `<repo>\engine\plant\m50t_s3.json`. Nothing else changes: the freeze refuses a converted file that still holds
an absolute path, and one whose parsed JSON differs from the original anywhere but in those roots and host names.
`compare_closed_loop.py` reads a candidate's two JSON files through the same rule (with the candidate's own worktree as
`<repo>`), so a different checkout folder, user or PC does not show as a difference.

The judging code reads only `cell_validity`, `cell_capacity_ah` and `cell_stage` from result.json, never a path, so the
stored folders judge again exactly as recorded (`--rejudge`).

## MANIFEST.tsv

Tab-separated, one row per data file, sorted by path, with the columns `path` (in this folder), `bytes` and `sha256`
(stored), `original_path` (in the recording folder), `original_bytes` and `original_sha256`, and `rule`: `byte-copy`
(stored = original) or `paths-replaced` (the rule above). README.md, `.gitattributes`, `.gitignore` and MANIFEST.tsv
itself are the fixture's own files and are not listed. `tests/python/test_compare_closed_loop.py` checks every row, that
the folder holds nothing else and, where git is available, that git ignores none of its files;
`compare_closed_loop.py` refuses to compare against a fixture whose files differ from the manifest (exit 2).

## How to compare (G-CL)

In a fresh sibling worktree of the candidate commit (its `engine\harness` starts empty, so no cached harness hides a
builder change), from the worktree's root with `PYTHONPATH` set to it (with `-P` Python puts neither the current
folder nor the script's folder on `sys.path`), always with `--adapter batch`:

```
py -3.12 -P -m bms_core suite-b scenarios\generated_b\REQSET-M50T-3S4P-V0 scenarios\examples\SCN-COV-CL-301.yaml scenarios\examples\SCN-OCD-CL-302.yaml scenarios\examples\SCN-COV-CL-303.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --adapter batch --out <gate>\suite1
py -3.12 -P -m bms_core suite-b tests\fixtures\closed_loop_baseline\scenarios --reqset requirements\REQSET-M50T-3S4P-V0.yaml --adapter batch --out <gate>\suite2
py -3.12 -P -m bms_core run-b scenarios\examples\SCN-COV-CL-301.yaml --reqset requirements\REQSET-M50T-3S4P-V0.yaml --adapter batch --out <gate>\runb
py -3.12 -P tools\regression\compare_closed_loop.py --candidate <gate>\suite1 --candidate <gate>\suite2 --candidate <gate>\runb --all --rejudge --json <gate>\compare_closed_loop.json
```

`--candidate` takes one folder; repeat it for every folder.

The comparison finds the suites' run folders in the worktree's `runs\`. It must end with exit 0: signals.csv,
plant.csv and job.json byte-identical in all 24 folders; the results of every run record identical (verdict, every
field of every check, `plant_envelope`, `designed_outcome_met`, `applicability`); both suite results identical
(counts, traceability, every check); every candidate folder and every fixture folder judged again to its recorded
checks. Engine facts (harness and model name and hash, coverage, cell facts, environment) are only listed, times are
not compared. Exit 1 names the file and the field that differ; a differing CSV is summarised per column (largest
absolute difference, first differing row).

Quick check: one `run-b` of SCN-COV-CL-301 and `compare_closed_loop.py --candidate <its run folder>`.
Judging only, no MATLAB (for a change of the judging code): `compare_closed_loop.py --rejudge`.
A tolerance mode for other PCs (G-CL-TOL) waits for decision ARCH-14; the per-column differences of the JSON report are
what it will judge.
