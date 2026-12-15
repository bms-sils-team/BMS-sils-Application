# BMS SILS standalone bundle: notices

This folder is the standalone build of the BMS SILS platform: `bms_sils.exe` with Python, the platform, a C compiler
and the files the platform reads. This page says whose work is inside and under which terms each part came. It is a
reading of the licence files and of the metadata of the parts, not a legal review.

## 한국어 요약

- 이 폴더에는 BMS SILS 플랫폼, Python과 그 패키지, C 컴파일러(llvm-mingw), 공개 측정 데이터에서 만든 셀 모델 파일이
  들어 있습니다.
- **플랫폼 자체**: MIT 라이선스입니다(2026-12-14부터, 저작권 2026 BMS SILS team). 라이선스 전문은 아래 "The platform
  itself"에 있습니다. 다른 사람에게 줄 때는 이 고지 파일과 `licenses` 폴더를 함께 주세요.
- **다른 사람의 소프트웨어**: `licenses` 폴더에 라이선스 파일이 있고, 목록은 `licenses\THIRD_PARTY.md`입니다.
- **데이터**: 셀 모델은 CC BY 4.0 공개 데이터에서 만든 결과입니다. 이 결과를 보고서나 발표에 쓸 때는 아래 "Data"의
  출처와 라이선스를 표시해야 합니다.
- 실행 파일에는 서명이 없어 Windows가 처음 실행할 때 경고할 수 있습니다.
- 이 문서는 라이선스 파일을 읽고 정리한 것이지 법률 검토가 아닙니다.

## The platform itself

BMS SILS is a university capstone project of the team `bms-sils-team`. Since 2026-12-14 its repository
(https://github.com/bms-sils-team/BMS-sils-Application) is public under the MIT License, and this bundle may be passed
on with this notice and the folder `licenses`. The licence of the platform:

    MIT License

    Copyright (c) 2026 BMS SILS team

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.

## Python and its packages

- Python: `licenses\Python-LICENSE.txt`.
- The packages: `licenses\THIRD_PARTY.md` lists every package of the environment the bundle was built from, with its
  version, the licence its own metadata names and its licence files in `licenses`.
- The program that starts the bundle is the bootloader of PyInstaller. PyInstaller is under the GNU General Public
  License, version 2 or later, with an exception for the bootloader that allows bundles made with it to go out under
  other terms (its licence file is listed under `pyinstaller` in `licenses\THIRD_PARTY.md`).
- The DLLs next to `bms_sils.exe` that are no Python modules come with the python.org build of Python 3.12: the C
  runtime of Microsoft (`VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `ucrtbase.dll`, `api-ms-win-*.dll`; the section
  "Additional Conditions for this Windows binary build" of `licenses\Python-LICENSE.txt` gives their terms), OpenSSL
  (`libcrypto-3.dll`, `libssl-3.dll`; Apache License 2.0), libffi (`libffi-8.dll`; MIT licence) and SQLite
  (`sqlite3.dll`; public domain). The Python documentation lists the terms of everything Python incorporates
  (https://docs.python.org/3.12/license.html); the bundle carries no licence file of its own for these three.

## The C compiler

`toolchain\` holds the x86_64 parts of llvm-mingw, which builds the firmware DLLs: clang and lld of the LLVM project
(Apache License 2.0 with LLVM Exceptions) and the runtime and headers of mingw-w64 (Zope Public License 2.1 and
parts in the public domain). The licence file of the release is `licenses\llvm-mingw-LICENSE.TXT`.

## Source of others inside the platform

`dut\examples\afe_host_i2c\firmware\soc_counting.c` and `soc_counting.h` are derived from foxBMS 2 (copyright
Fraunhofer-Gesellschaft zur Foerderung der angewandten Forschung e.V., BSD-3-Clause). The copyright notice, the
conditions, the disclaimer and the list of changes are at the top of the `.c` file. This product includes parts of
foxBMS(R).

## Data

The cell model files `engine\plant\m50t_s1.json` to `m50t_s7.json` and `m50t_spread.json` are results derived from
public measurement data of LG INR21700-M50T cells. No measurement file is inside the bundle: only the parameters
that were identified from them. The records are under the Creative Commons Attribution 4.0 licence (CC BY 4.0,
https://creativecommons.org/licenses/by/4.0/). A report or a presentation that uses results derived from them cites
the data set with its DOI and authors, names the licence with that link and says that the results are derived from
the data:

- Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y. (2022). Data from: "Lithium-ion battery
  degradation: measuring rapid loss of active silicon in silicon-graphite composite electrodes" [data set]. Zenodo.
  https://doi.org/10.5281/zenodo.7235858. Licence CC BY 4.0. Paper: https://doi.org/10.1021/acsaem.2c02047.
- Kirkaldy N., Samieian M.A., Offer G., Marinescu M., Patel Y. (2024). Data from: "Lithium-ion battery degradation:
  comprehensive cycle ageing data and analysis for commercial 21700 cells" [data set]. Zenodo.
  https://doi.org/10.5281/zenodo.10637534. Licence CC BY 4.0. Paper: https://doi.org/10.1016/j.jpowsour.2024.234185.
- Mori F.S.M., Costa A.G., Morrey D., Collier G. (2026). Motorsport battery digital twin: physics-informed neural
  networks solving the Single Particle Model with Electrolyte [data set]. Zenodo.
  https://doi.org/10.5281/zenodo.23627601. Licence CC BY 4.0.
- Chen C.-H., Brosa Planella F., O'Regan K., Gastol D., Widanage W.D., Kendrick E. (2020). Experimental data for
  "Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models" [data
  set]. Zenodo. https://doi.org/10.5281/zenodo.4032561. Licence CC BY 4.0. Paper:
  https://doi.org/10.1149/1945-7111/ab9050.

Every cell model file names the data it was identified from (`source`, `identified_from`), and the report of a run
prints that citation. The numbers of `engine\thermal\m50t_thermal.json` are assumed values, apart from the mass of a
cell, which is the maximum weight of the product specification of the cell; the file says so value by value
(`provenance`).

## Good to know before the first start

- `bms_sils.exe` is not signed: Windows may warn at the first start (SmartScreen).
- The app answers on this PC only (127.0.0.1). Runs, builds and reports are written into this folder.
- The tab "Host MCU adapter" sends the attached firmware sources and documents to Anthropic, and only after the tick
  of consent on the page. Nothing else of the bundle uses the network.
