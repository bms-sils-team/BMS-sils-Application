# Fixture: what the MSVC build and the clang build refuse

`cases.json` holds 217 small C constructs with what each of the two DUT builds says about them: MSVC
(`bms_core/dut_build.py`, `/W4 /WX /TC`) and the clang of llvm-mingw (`bms_core/dut_build_clang.py`, its list of
warnings that are errors). It is the measurement behind that list (`WARNING_ERRORS`, builder 1.2.0 of 2026-11-23) and
behind the rule of the list: what the MSVC build accepts, the clang build accepts too. The differences that remain
are listed in [`docs/standalone.md`](../../../docs/standalone.md).

## 한국어 요약

- 작은 C 구문 217개와, 두 DUT 빌드(MSVC, clang)가 각각 받는지 거부하는지, 그때 어떤 경고·오류를 냈는지를 담은
  파일입니다. clang 빌드에서 어떤 경고를 오류로 처리할지 정한 근거입니다.
- 규칙: MSVC 빌드가 받는 것은 clang 빌드도 받습니다. 남은 차이(clang만 거부 2개, MSVC만 거부 36개)는
  `docs/standalone.md`에 있습니다.
- 손으로 고치지 않습니다. `tools/regression/compiler_parity.py --write`가 두 컴파일러로 다시 재서 씁니다. 구문을 더할
  때는 `name`, `source`, `header`만 적고 그 명령을 돌립니다.
- `tests/python/test_dut_build_clang.py`가 모든 구문을 두 컴파일러로 다시 빌드해 이 파일과 비교합니다.

## The file

`schema` is `bms-sils/compiler-parity/1`. `measured` names the date, the two compilers and the version of the clang
builder. Every entry of `cases`:

| key | what |
|---|---|
| `name` | the construct, one name each |
| `source` | the C text, compiled after the line `#include <stdint.h>` |
| `header` | `null`, or the text of a header written next to the source as `probe.h` |
| `msvc`, `clang` | `accept` or `refuse`: the exit code of that compiler |
| `msvc_says` | the C numbers of the warnings and errors MSVC named (without C2220, "warning treated as error") |
| `clang_says` | the `-W` names clang put behind its warnings and errors; for an error without one, its first line |

Measured on 2026-11-23 with MSVC 19.44.35215 and clang 23.1.5 (llvm-mingw 20261104):

| | constructs |
|---|---|
| both accept | 126 |
| both refuse | 53 |
| only clang refuses | 2 |
| only MSVC refuses | 36 |

## Measuring again

    py -3.12 -P tools/regression/compiler_parity.py                  compare with this file (exit 1: a verdict differs)
    py -3.12 -P tools/regression/compiler_parity.py --write          write the measurement into this file
    py -3.12 -P tools/regression/compiler_parity.py --flags="..."    try other warning flags of clang (never written)

Do not edit a verdict by hand. A new construct gets `name`, `source` and `header`, and `--write` measures it. After
another MSVC or another llvm-mingw release, `--write` and read the difference: a construct that moved to "only clang
refuses" is firmware that the MSVC build takes and the clang build would not, and the list of the builder is then
changed, not the fixture. `tests/python/test_dut_build_clang.py` compiles every construct with both compilers and
names the two constructs that only clang may refuse.

## Limits

- The constructs are a sample that a person and a model chose: common firmware habits and the warnings of level 4.
  A construct that is not in the file is not covered by the rule; it shows when firmware with it is built.
- The verdicts belong to the two compilers named in `measured`. Another MSVC can report another warning; the test
  that compiles with MSVC then fails and says which construct moved.
- A verdict says whether a source compiles. That the two DLLs of a source behave alike is another check
  (`tests/python/test_dut_build_clang.py`: Tier A logs and boundary inputs, bit for bit).
