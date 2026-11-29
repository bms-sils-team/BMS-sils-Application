# Claude rules: BMS SILS platform repository

These rules load into every Claude session in this repository: the team lead's sessions, and the teammate's sessions
in a read-only platform clone (section "Teammate sessions in this clone"). They are the short form of section 9 of
`docs/architecture_modules.md`, the module architecture the team lead approved on 2026-11-11; the reasons, the gate
definitions (section 8) and the details are there. Module ownership: `contracts/modules.yaml`. The team lead and the
teammate are new to GitHub: Claude does every git step, under these rules. Where README.md, a fixture README or a
docstring shows a command or a git step differently (branch names, plain `git pull`, `python` or `py` without
`-3.12 -P`, `git push --force`), this file holds.

## 한국어 요약

- 사용자에게는 한국어로 답하고, 코드·저장소 문서·커밋 메시지는 영어로 씁니다. 팀 문서에는 `## 한국어 요약`을 둡니다.
- MATLAB은 R2026a만 전체 경로로 실행하고, Python은 3.12를 `-P`와 PYTHONPATH(클론 루트)로 실행합니다.
- 커밋, push, 풀 리퀘스트 생성·병합, 태그, 팩 가져오기는 사용자가 이 세션에서 요청할 때만 합니다.
- 모든 변경은 브랜치에서 만들어 병합 커밋 하나로 main에 넣습니다. gh가 있으면 Claude가 PR을 만들고 팀장이 승인한 뒤
  병합하며, 없으면 비교 링크를 주고 사용자가 PR을 만듭니다. main에 직접 커밋·push하지 않고, force push나 push된 이력
  수정은 하지 않으며(설계 규칙 9.1-11보다 일부러 엄격합니다), 되돌릴 때는 git revert를 씁니다.
- 11/15~11/25는 시연 동결 기간이라 팀장이 승인한 시연 수정만 main에 들어갑니다.
- 시연 클론 밖에서는 Tier B 명령에 항상 `--adapter batch`를 붙입니다(G-CL-SHARED만 예외). 공유 MATLAB 세션이 켜져
  있는 동안 다른 트리에서 UI나 shareEngine을 띄우지 않고, 공유 세션 안에서는 `cd`, `addpath`, `restoredefaultpath`를
  하지 않습니다.
- 병합 전에 바뀐 모듈의 게이트를 돌립니다. MATLAB 게이트와 G-CL은 커밋한 뒤 그 커밋의 새 형제 작업 트리에서 돌리고,
  통과하기 전에는 push하지 않습니다.
- 요구사항 V0·POC, DUT v2 헤더, evidence의 기존 파일, 재판정·기준선 픽스처 같은 보호 경로는 팀장 결정 없이 바꾸지
  않고, 게이트를 통과시키려고 테스트·스냅샷·픽스처·기대값을 고치지 않습니다.
- 원시 데이터는 저장소 밖에 둡니다. 팩 코드는 S3 전에는 팀장 결정과 LOOP 게이트로만, S3부터는 가져오기 도구로만
  바뀝니다(참조 플러그인은 동결).
- 표준·규정에 대한 상태는 D-17 상태어로만 쓰고, 판정은 PASS / FAIL / INCONCLUSIVE 영어 그대로 씁니다. ISO 본문은
  옮기지 않고 부·조항·표 번호로만 인용하며, 연구 노트는 저장소 밖에 둡니다(D-18).
- 팀원 세션에서 이 클론은 읽기 전용입니다(`git fetch`, 태그로 `switch --detach`, `git status`만).
- "작업 시작", "커밋해줘", "올려줘", "릴리스 만들어줘", "가져와줘", "폐루프로 확인해줘"에 Claude가 하는 일은 맨 아래
  절에 있습니다.

## Language and wording

- Answer the user in Korean. Write code, comments, repository documents and commit messages in plain English; every
  team document gets a `## 한국어 요약` section.
- Statements about standards or regulations use only the four D-17 status words: evidence generated / partial /
  missing / not applicable in SIL (증거 생성됨 / 증거 일부 / 증거 없음 / SIL 적용 불가). Verdicts stay PASS / FAIL /
  INCONCLUSIVE in English on every screen, Korean ones included.
- Make no claim about standards or regulations beyond those status words. Before a commit, run
  `find_forbidden(text, exemptions=exemptions_for(<repository path>))` of `bms_core.safety_vocab` on every new or
  changed document and stop on a finding; keep the same words out of commit messages, pull-request texts and release
  notes. Korean text uses none of the words of the `anywhere_ko` list (`bms_core/safety_vocab.py`, `DEFAULT_LISTS`;
  they match inside longer words too). `tests/python/test_contracts.py` scans `contracts/**`, this file,
  `docs/architecture_modules.md`, `docs/architecture.md` and the baseline fixture's README.
- Never reproduce text of ISO or other paid standards (clause wording, table contents, recommendation levels); cite
  them by part, clause and table number only (`docs/safety/README.md`).
- D-18: research notes (`research_*.md`) stay outside the repository and every deliverable. Never read the folder
  `safety_research_internal`, with one exception the lead decided in D-18 8-5: when the lead explicitly asks for
  the redaction before the folder is shared, open only the files to redact, redact what D-18 names, and copy none
  of their content into the repository, a deliverable or a message.

## Tools

- MATLAB: only R2026a, by its full path `C:\Program Files\MATLAB\R2026a\bin\matlab.exe` (the documented default;
  `BMS_MATLAB_EXE` overrides it). An older MATLAB is also on the PATH: never call bare `matlab`. One repository per
  MATLAB session: outside the demo clone, a fresh `matlab -batch` per task.
- MATLAB in a worktree: `cd` into that worktree, never into the main-clone path that the `matlab -batch` lines of
  README.md and `docs/identification_m50t.md` name (`C:/Work/BMS_SILS/bms_sils`); replace their bare `matlab` by the
  full path. Before trusting a MATLAB gate, check in its log that `version('-release')` is `2026a` and that
  `which('bms_engine.run_job')` lies inside that worktree.
- Python: 3.12 only, with `-P` and `PYTHONPATH` set to the clone root (`-P` keeps the current folder off `sys.path`;
  without `PYTHONPATH`, `import bms_core` fails): `py -3.12 -P ...`, or by its full path (documented default of a
  python.org per-user install: `%LOCALAPPDATA%\Programs\Python\Python312\python.exe`). Never bare `python` or `py`:
  other versions are installed.
- Shared MATLAB session: the default adapter `auto` joins any shared session and re-points it to the calling tree
  (`bms_core/adapters/engine.py:get_engine` runs `cd` and `addpath` of that tree). Outside the demo clone (the main
  clone, by default `C:\Work\BMS_SILS\bms_sils` as README's quick start documents):
  - every command that runs Tier B (`run-b`, `suite-b`, later the conformance kit) passes `--adapter batch`, and code
    that calls `bms_core.tier_b.run_tier_b` passes `adapter="batch"` (its default is `auto` too);
  - never run `cd`, `addpath` or `restoredefaultpath` in a shared session, and start no UI and no
    `matlab.engine.shareEngine` while a shared session exists;
  - G-CL-SHARED is the one exception: it starts its own shared session and uses `--adapter engine`, only when
    `py -3.12 -P -m bms_core healthcheck` lists no shared session, never while the demo session runs;
  - branch work of S2b, S3 and S4 runs only when the laptop is free, never while the demo's shared session is in use
    (ARCH-02).
  In the demo pre-flight, check `which('bms_engine.run_job')` in the shared session and restart the session if it
  points outside the demo clone.
- Raw data stays outside the repository (`..\data`, or the folder `BMS_SILS_DATA` names); never commit datasets or
  copies of them.
- After a rollback that touches MATLAB code, and whenever a clone moves to another tag, list and then delete the
  harness caches (`engine/harness/*.slx`, `engine/harness/*.json`, `engine/harness/lib/`, root `*.slxc`, `slprj/`),
  or use a fresh worktree. During the freeze never delete the demo clone's harness cache.

## Git

- Commit, push, open or merge a pull request, tag or import only when the user asks for it in this session (the six
  requests below).
- Before any git command confirm the repository (`git rev-parse --show-toplevel`) and run git as `git -C <clone>`.
  The parent folder of the clones holds an empty git repository until the ARCH-07 clean-up removes it: a git command
  there acts on the whole folder.
- Before a git command that changes something, say in one Korean sentence what it does and why; show `git status`
  and `git diff --stat` before and the result after.
- Never commit to main and never push main. One topic per branch `lead/<topic>`, made from an updated main; one
  worktree per parallel task (`git worktree add`, a sibling folder); never switch branches in a tree with
  uncommitted work. On main or on a detached HEAD, create a topic branch before committing.
- Worktrees: `main` is checked out in the main clone, so git refuses `git switch main` in a linked worktree. There,
  run `git fetch` and `git switch -c lead/<topic> origin/main` (a new worktree from the main clone:
  `git worktree add -b lead/<topic> ..\bms_sils_<topic> origin/main`), and update main only in the main clone
  (`git -C <main clone> pull --ff-only`). Never work around the refusal (`--ignore-other-worktrees`, `-f`).
- One Claude session per working tree: write the lock `<git rev-parse --git-dir>/claude-session.lock` (session and
  time; never tracked) at "작업 시작" and remove it when the task ends; if another session's lock is there, stop and
  ask.
- Every change reaches main as one branch merged with one merge commit: a pull request with `gh` when it is installed
  (ARCH-06), else the compare link. Never squash or rebase merges. Never force push and never rewrite pushed history
  (no rebase, amend or reset of pushed commits): this is stricter than design rule 9.1-11 on purpose, and where they
  differ this file holds. Roll back with `git revert` (`git revert -m 1 <merge>` for a merge).
- Stage by explicit path; never `git add -A`, `git add .`, `git add -u` or `git commit -a`. Never commit run outputs
  (`runs/` in the clone root or anywhere else; the one exception is the baseline fixture's
  `tests/fixtures/closed_loop_baseline/*/runs/`, which the fixture's own `.gitignore` keeps), `build/`,
  `reports/*.html`, the root `data/` folder or other copies of datasets, `engine/harness/`, `slprj/`, `*.slxc`,
  `Output/`, `slcov_output/`, coverage outputs, passwords or tokens. A file over 10 MB needs the lead's decision.
- Before staging, run `git status --porcelain --ignored -uall -- <paths to stage>`: a file meant for the commit that
  shows `!!` is ignored by a `.gitignore` rule, and `git add <folder>` would leave it out without a message. Stop and
  report it.
- Keep LF line endings. Stop if `git diff` shows whole-file changes. Before a commit run `git ls-files --eol` on
  `requirements/*.yaml`, `engine/plant/`, `tests/fixtures/` and `contracts/testvectors/`, and stop on `w/crlf` for a
  text-normalised file (folders marked `-text` keep their bytes as stored).
- Only after an explicit, specific yes in this session: `git reset --hard`, discarding changes
  (`git checkout -- <file>`, `git restore`), `git clean` (list first), `git stash drop`, deleting a branch with
  unmerged work, moving or deleting a pushed tag, removing a worktree (first show that it holds no uncommitted work).
  Without that yes never discard uncommitted work, and before such a command show what would be lost. Never use
  `--no-verify`.
- Conflicts: stop, show the files and both versions in plain Korean, resolve only as the user chooses, test again.
- Tags only when the lead asks (`platform-vX.Y.Z`, `demo-<date>`), always annotated.
- Commit message: a short English subject; a body with what, why, the gates and their results; the attribution lines
  the session's instructions give.

## Scope, guarded paths and the freeze

- Each task names its modules (`contracts/modules.yaml`); a change needed in another module stops and becomes a
  separate change.
- Demo freeze 2026-11-15 to 2026-11-25: main takes only demo fixes the lead approved, each with the full gate set; no
  pack import; no harness-builder change; other work only on `lead/*` branches in worktrees, merged after the demo.
- Guarded paths change only on an explicit lead decision in the session, with the named gates:
  - never (a new version is a new file): `requirements/REQSET-M50T-3S4P-V0.yaml`,
    `requirements/REQSET-POC-ILLUSTRATIVE.yaml`, `dut/interface/bms_dut_v2.h`, the existing files under
    `evidence/**` (a new dated snapshot `evidence/<date>/` is added only when the lead asks, as before the demo),
    `tests/fixtures/rejudge/**`, and LEGACY (`battery_lib/**`, `legacy/**`, the root PoC `.m` files,
    `scenarios/*.m`);
  - `tests/fixtures/closed_loop_baseline/**`: only for a new baseline the lead approved, frozen with
    `tools/regression/compare_closed_loop.py --freeze` (it writes the folder's `.gitattributes` and `.gitignore`);
  - `engine/plant/**`: only through the identification study and `test_ident_m50t_real`;
  - `scenarios/generated*/**`: only by running the generators after a version bump, with the snapshot tests, and in
    the same commit regenerate `tests/fixtures/scenario_hashes/MANIFEST.tsv` with
    `py -3.12 -P tests/python/test_scenario_hashes.py --write` and show the changed rows;
  - `requirements/safety/**`, `docs/safety/**`: only for the lead's recorded decisions, with D-12 approvals
    (`tools/safety/apply_approvals.py`);
  - `contracts/**`: version bump and changelog; producer and consumers in the same pull request; a note for the
    teammate when the pack side changes; a pack-facing contract also needs a new platform tag and a `platform.lock`
    move in the pack repository.
- Pack code: until S3, today's pack code (`contracts/modules.yaml`, PACK `today`: `build_pack_library.m` and the pack
  parts of `build_harness.m` and `run_job.m`) changes only on the lead's decision, with the LOOP gates. From S3,
  `engine/plugins/pack/**` and `plugins.lock.json` change only through `tools/plugins/import_pack.py`, except the
  reference plugin `m50t_rc2h`, which is frozen: a change of it, its creation in S3a and S3b included, is a lead
  decision with G-STRUCT, G-CL and G-ML. The teammate never edits pack code in this clone.
- When a gate fails, stop and report. Never edit a test, snapshot, fixture, baseline or expected value to make a gate
  pass without the lead's decision.

## Teammate sessions in this clone

In the teammate's sessions this clone is read-only in the git sense (design rule 9.3-3):

- Only `git fetch --tags`, `git switch --detach <tag in platform.lock>` and `git status`; no edit of a tracked file, no
  branch, no commit, no push. The git-ignored outputs that runs write here (`runs/`, `engine/harness/`, `build/`,
  `slprj/`, root `*.slxc`) are expected.
- Before switching to another tag, list and then delete the harness caches (section Tools).
- Every Tier B command passes `--adapter batch`.
- The six requests below are the lead's. The teammate works in the pack repository (its own `CLAUDE.md`); for a
  platform change, write the request text for the lead.

## Gates before a merge

Run the gates of every module the change touches and write them with their results into the commit body (gates that
need the commit: into the pull-request text). In a fresh tree, build the DUT DLLs first (`.\tools\build_dut_dll.ps1`);
G-PY and G-A need them. G-PY runs from the clone root, in PowerShell:
`$env:PYTHONPATH = (Get-Location).Path; $env:BMS_REQUIRE_DLLS = '1'; cmd /c "chcp 949 >nul & py -3.12 -P -m pytest tests/python -q -rs"`,
with no new failure or skip against the reference count of that tree state. MATLAB gates and G-CL run on the
candidate commit in a fresh sibling worktree with `--adapter batch` (G-CL-SHARED: section Tools).

| module | gates | also |
|---|---|---|
| CON | G-PY (`test_contracts`), G-BOUNDARY | version bump and changelog; a pack-facing contract also needs a new platform tag and a `platform.lock` move |
| REQ | G-HASH, G-RJ, G-A | new sets as new files only |
| CELL | `test_ident_m50t_real`, MATLAB ident tests, `test_generator_b`; then regenerate `generated_b`, G-CL | lead's laptop only; never ship `m50t_s0.json`; LF only |
| PHOST, INIT, FLT | unit tests, G-HASH, G-JOB, G-PY; G-CL when job bytes or the injector can change | injector change bumps `builder_version` until S3 |
| SCN, GEN | G-HASH, G-A, snapshot tests | generator change: GEN_VERSION bump and snapshot regeneration in the same commit, with the lead's approval |
| LOOP, SENSE, ACT, MATLAB parts of FLT and DUT | G-STRUCT, G-CL, G-ML; G-CL-SHARED when path or session handling changes | harness-structure change bumps `builder_version` until S3 |
| DUT, DCFG | `test_dut_build`, `test_failure_semantics`, G-A | builder change bumps `BUILDER_VERSION` and rebuilds `build/`; example DLLs byte-identical |
| ORC, JDG | G-BOUNDARY, G-RJ, G-A, `tools/regression/compare_closed_loop.py --rejudge` | same check order, ids and reason text; oracle allow-list unchanged |
| SAF | `test_safety_*`, `test_settings`, G-HASH | a recorded lead decision first |
| EVD | `compare_suites` exit 0, record key-set tests, G-RJ | `OLD_RECORD_KEYS` stay |
| RPT | `test_report`, G-REP | |
| RUN, CLI, UI, RUN tools | `test_failure_semantics`, `test_generated_suite`, `test_app_*`, `test_healthcheck`, G-PY; for a RUN tool also the gates it serves (G-CL, G-PACK) | pinned UI labels and widget keys stay; monkeypatched seams keep working |
| PACK (today's code, until S3) | G-STRUCT, G-CL, G-ML | lead's decision |
| PACK (vendored, from S3) | G-PACK, G-ML, G-CL | imports only; reference plugin frozen |

## The six requests

**"작업 시작"**: confirm the repository; check the session lock (stop and ask if another session holds it, else write
it); run `git status`, `git log -1 --oneline`, `git fetch`, `git worktree list`. Report in Korean: the branch,
uncommitted changes (and whether Claude made them in this session), whether `origin/main` moved, open branches, the
worktrees, whether a shared MATLAB session runs. If the tree holds changes Claude did not make in this session, ask
before anything else. Name the modules the task touches (during the freeze: approved demo fixes only). On a clean
tree: in the main clone `git switch main`, `git pull --ff-only`, `git switch -c lead/<topic>`; in a linked worktree
`git switch -c lead/<topic> origin/main` after the fetch; or a new worktree for a parallel task. Say which gates will
run before the merge.

**"커밋해줘"**: show `git status` and `git diff --stat`; stop on whole-file changes, guarded or never-committed paths,
a file over 10 MB, `w/crlf` on a byte-pinned path, or a file meant for the commit that
`git status --porcelain --ignored -uall -- <paths>` shows as `!!`. On main or a detached HEAD, create a topic branch first
(the changes come along). Run the D-17 scan on new or changed documents and the gates of the touched modules that run
in this tree (G-PY and the other Python gates); on a failure stop and report in Korean. Stage by explicit path, show
`git diff --cached --stat`, commit. When MATLAB gates or G-CL apply, they need the commit: create a fresh sibling
worktree at it (`git worktree add --detach ..\bms_sils_gate_<topic> <commit>`), build the DLLs there, run them with
`--adapter batch`, and put their results into the pull-request text (or, while the commit is unpushed, into its
message with `git commit --amend`); never push before they pass. Report in Korean the commit hash, the files and the
gate results.

**"올려줘"**: check that the branch is not main and that the last commit's gates passed, the MATLAB gates included;
`git fetch`; if main moved, merge `origin/main` into the branch (never rebase pushed work) and rerun the gates.
`git push -u origin <branch>`. With `gh`: `gh pr create` with an English title and description (Korean summary,
gates). Without `gh`: give `https://github.com/<owner>/<repo>/compare/main...<branch>?expand=1` with the ready title
and text; the user clicks "Create pull request". The lead reviews. After the lead's yes:
`gh pr merge --merge --delete-branch`, or the lead clicks "Merge pull request" -> "Confirm merge" (a merge commit;
never squash or rebase). Then in the main clone `git switch main`, `git pull --ff-only`, `git branch -d <branch>`.
In a linked worktree `--delete-branch` may fail, because gh then switches to main, which the main clone holds: leave
it out there, delete the merged remote branch with `git push origin --delete <branch>` and update main with
`git -C <main clone> pull --ff-only`.

**"릴리스 만들어줘"**: only when the lead asks: an annotated tag `platform-vX.Y.Z` or `demo-<date>` on the named commit
after the full gate set; push the tag; write the text the teammate needs to move `platform.lock`.

**"가져와줘"**: import a pack release (the import tool exists from S3). Ask for the tag if it is missing; refuse
during the freeze and say why. On `lead/pack-<id>-vX.Y.Z` run
`tools/plugins/import_pack.py --repo <pack repo> --tag <tag>`; then G-PACK, G-ML, G-CL (G-CL-TOL and the lead's
review when `electrical_change` is true) and G-PY; commit the vendored files, `plugins.lock.json` and the conformance
report; push; pull request. The default pack does not change (ARCH-10).

**"폐루프로 확인해줘"**: quick check: one `run-b` of `scenarios/examples/SCN-COV-CL-301.yaml` with
`--reqset requirements/REQSET-M50T-3S4P-V0.yaml --adapter batch`, then
`py -3.12 -P tools/regression/compare_closed_loop.py --candidate <run folder>` against
`tests/fixtures/closed_loop_baseline/`. Full check: G-CL in a fresh sibling worktree: rerun the 24 baseline runs (two
`suite-b` suites and one `run-b`, all with `--adapter batch`; about 35 minutes; the fixture's README lists the
commands; since the regeneration on the shipped stage S7 of 2026-11-30, suite 1 runs the 11 scenarios generated on S5
that the baseline recorded, `tests\fixtures\generated_b_s5\REQSET-M50T-3S4P-V0`, in place of the
`scenarios\generated_b\REQSET-M50T-3S4P-V0` its README names), then, with one `--candidate` per folder,
`compare_closed_loop.py --candidate <gate>\suite1 --candidate <gate>\suite2 --candidate <gate>\runb --all --rejudge`.
Report a Korean table: per scenario the verdict and "identical" or the file and field that differ.
