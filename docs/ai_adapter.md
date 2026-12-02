# Host MCU adapter drafted by a language model

Firmware written for a microcontroller often does not build on a PC as it is. A host MCU adapter closes that gap
without touching the firmware. This page describes the adapter that a language model drafts and a person approves
(decision of the team lead of 2026-11-16), and since 2026-11-27 the adapter that the platform writes from its tables
without a model ("Adapters from the platform's tables", below). Code: [`bms_core/adapter_ai.py`](../bms_core/adapter_ai.py)
and [`bms_core/adapter_rules.py`](../bms_core/adapter_rules.py), commands `python -m bms_core adapter-draft` and
`adapter-approve`, and the tab "Host MCU adapter" on page ② of the app.

## 한국어 요약

- **표로 쓰는 어댑터(2026-11-27)**: 플랫폼에 표가 있는 제조사 라이브러리(지금은 STM32 HAL과 Infineon cyhal)의 펌웨어는
  모델 없이 이 PC에서 초안을 씁니다. 같은 펌웨어면 늘 같은 파일이 나오고, 아무것도 보내지 않으며, 빌드와 탐침까지
  30초 안팎입니다. 대역 함수는 표의 행(인자를 플랫폼 부품으로 옮기는 작은 어휘)으로, `main` 파일은 시작부와 루프 한
  바퀴로 나눈 사본으로, 계약 진입 함수는 ② 화면의 보드 논리(예: `MCU_Power_off := MCU.PWR_HOLD = Low`)로 만듭니다.
  표에 없는 이름은 ② 화면에 빨갛게 보이고, 그런 펌웨어는 모델 경로를 씁니다. 승인 전에 탐침(행마다 확인, 짧은 계약
  실행, 가상 게이지가 답하지 않는 명령 목록)을 돌려 기록에 남깁니다. 판정이 아니라 승인하는 사람을 위한 정보입니다.
  자세한 것은 아래 "Adapters from the platform's tables".
- **CAN과 시리얼(2026-11-28)**: 표로 쓰는 초안이 CAN과 UART를 쓰는 펌웨어도 받습니다.
  - 플랫폼 부품 두 개: `sim_can`(CAN 컨트롤러 4개까지, 송신 버퍼, 수신 FIFO 2개, 필터, 알림, 응답하는 버스, 기록)과
    `sim_serial`(펌웨어가 보내는 바이트의 기록; 받는 것은 없음).
  - 표의 행: STM32 HAL의 FDCAN(STM32G0와 STM32G4; 두 계열의 HAL 헤더, 레지스터 비트, 메시지 RAM이 같음을 확인),
    STM32 HAL과 cyhal의 UART 보내기.
  - 시스템이 펌웨어에 보내는 프레임은 ② 화면 보드 논리의 줄로 씁니다. 예: `CAN.RX 0x030 every 100 ms while
    Cmd.HEARTBEAT := chg, dsg, 0, 0, 0, 0, 0, 0`, `CAN_ACK := Cmd.HEARTBEAT`, `CAN_Power_off := MCU.BUCK_IN = Low`.
    CAN 행이 있는 펌웨어면 ② 화면이 이 칸들을 보여 주고, 다른 칸처럼 입력하는 대로 확인합니다.
  - 승인 전 탐침이 펌웨어가 보낸 프레임과 보드가 보낸 프레임을 ID별 표로 남기고, ② 화면이 그 표를 보여 줍니다(실행
    기록과 계약은 그대로).
  - 사용자 펌웨어 원본(STM32G0 + FDCAN)을 포함한 네 펌웨어가 첫 시도에 빌드됐고, 승인된 모델 어댑터와 비교한
    판정용 출력이 Tier A 174건에서 모두 같았습니다. 같은 날 사람이 승인한 뒤의 공식 실행에서도 네 펌웨어 모두
    Tier A 174건과 폐루프의 판정이 모델 어댑터와 같았고, 폐루프의 신호·플랜트 파일은 바이트까지 같았습니다.
    자세한 것과 한계는 아래 "CAN and serial ports".
- **통신 프레임 표(2026-11-28)**: 프레임 안의 값을 보드 논리가 다룹니다. 번역만 하고, 판단은 펌웨어 몫입니다.
  - 펌웨어로 가는 프레임에 이 팩의 측정값을 싣습니다. 예: `CAN.RX 0x100 bytes 0-1 little signed := Pack.Current_A * 100`.
    값은 계약 입력 네 개와 가상 게이지와 같은 스택 전압이고, 카운터와 체크섬(sum8, xor8, crc8)도 넣을 수 있습니다.
    측정값은 조건에 쓸 수 없고, 값이 유한한 수가 아닌 주기에는 그 프레임을 보내지 않습니다.
  - 펌웨어가 보낸 프레임의 비트를 신호로 읽습니다(`CAN.TX 0x200 byte 0 bit 1`). 처음 오기 전에는 0이고, 다음
    프레임까지 유지되며, 시간 초과는 없습니다. `CHG_SWITCH`·`DSG_SWITCH`는 가상 게이지 FET과 직렬인 스위치이고,
    `MCU_Power_off`도 이 신호로 쓸 수 있습니다.
  - ② 화면의 "Frame table"은 플랫폼이 정한 행(값 5개, 스위치 2개, MCU 전원 차단)을 코드 스캔이 먼저 채우고, 빈칸은
    요청하면 모델(이 PC의 claude 명령줄 도구)이 채웁니다. 사람이 "Use"를 체크한 행만 보드 논리가 됩니다.
  - 이 줄이 없는 보드의 진입 함수는 전과 바이트까지 같습니다. 자세한 것과 한계는 아래 "The frame table".
- **펌웨어가 가진 값(텔레메트리, 2026-11-28)**: 표로 쓰는 초안이 실행 화면의 "펌웨어가 가진 값"을 채웁니다.
  - 그전에는 전원 유지 신호 하나만 채워서, 실행 화면의 펌웨어 값 칸과 그래프가 비어 있었습니다.
  - 값은 펌웨어가 게이지에서 **마지막으로 읽은 것**입니다. 플랫폼의 버스 부품이 모든 읽기를 보므로, 펌웨어 코드의
    변수 이름도 모델도 필요 없습니다: DAStatus1(0x71)의 셀 전압 → 최고·최저 셀 전압, Current(0x0A) → 팩 전류,
    Temperature(0x08) 또는 DAStatus2(0x72)의 셀 온도 → 온도, RelativeStateOfCharge(0x0D) → 잔량.
  - 펌웨어가 읽지 않은 값, 마지막 읽기가 거절된 값(버스 단절 등), MCU 전원이 없거나 멈춘 동안의 값은 "값 없음"입니다.
    펌웨어 자체의 상태 워드와 펌웨어가 읽은 뒤 가공한 값은 가져오지 않습니다.
  - 승인 전 탐침이 "이 펌웨어가 어느 레지스터를 몇 번 읽었고 값이 어땠는지"를 기록합니다. 판정용 출력은 바뀌지
    않습니다. 자세한 것은 아래 "The values the firmware has".
- **워크스페이스 통째로(2026-11-30)**: 제조사 도구의 워크스페이스를 그대로 줘도 됩니다(STM32CubeIDE 프로젝트와
  `Drivers`, ModusToolbox 응용과 BSP·`mtb_shared`, MSPM0 SDK 예제 배치). 제조사 라이브러리는 API 헤더 이름과
  `#include`만으로 찾아 빼고, 펌웨어 자신의 파일만 빌드·해시·전송·복사합니다. 도구가 프로젝트마다 생성한 설정
  헤더(`ti_msp_dl_config.h` 등)는 펌웨어 쪽에 남깁니다. ② 화면의 "Not copied"에 뺀 폴더가 맨 앞에 나옵니다. 자세한
  것은 아래 "A whole workspace".
- **Infineon PDL의 CAN FD(2026-12-01)**: PSoC 4의 CAN FD 블록을 PDL(`cy_canfd`)로 쓰는 펌웨어도 표로 초안을 씁니다.
  - `Cy_CANFD_Init`처럼 한 번에 여러 일을 하는 함수는 표의 헬퍼가 PDL 소스와 같은 순서로 합니다(콜백 보관, 버퍼·FIFO·
    필터 설정, 수신 인터럽트 켬, 시작). 펌웨어가 등록하고 켠 인터럽트 처리기(`Cy_SysInt_Init`, `NVIC_EnableIRQ`)가
    프레임이 올 때 불리고, 그 안의 `Cy_CANFD_IrqHandler`가 FIFO의 프레임을 수신 콜백으로 넘깁니다.
  - 펌웨어가 이름으로 쓰는 레지스터(IE, IR, `CANFD_TXBTIE`)는 대역 구조체의 칸입니다. 예: `CANFD_TXBTIE`를 0으로 쓰면
    송신 완료 콜백이 오지 않습니다(실제와 같음).
  - `sim_can`에 펌웨어가 고르는 송신 버퍼를 더했습니다(`SimCan_SendAt`, `SimCan_TxPending`). 한 틱에 기다리던 프레임은
    ID가 낮은 것부터 나갑니다(M_CAN의 전용 버퍼). 기존 함수의 동작은 그대로입니다.
  - 오류 카운터·bus-off·오류 인터럽트는 ST 표와 같이 모델하지 않습니다. 자세한 것은 아래 "CAN and serial ports".
- **TI MSPM0 DriverLib(2026-12-01)**: MSPM0의 DriverLib로 쓴 펌웨어도 표(`mspm0_driverlib`)로 초안을 씁니다.
  - DriverLib의 I2C는 한 번의 전송을 여러 호출로 나눕니다(FIFO에 넣기, 구간 시작, 상태 보기, 받은 바이트 꺼내기). 새 부품
    `sim_i2c`가 그 걸음을 바이트 단위로 받고, 구간이 바이트를 다 가지면 그 순간 가상 게이지에 닿습니다(FIFO 8바이트).
  - CAN은 `sim_can`에 걸음을 더했습니다(써 두기·요청, 보기·확인, 일어난 일 플래그). 송신은 Tx FIFO의 put 순서대로
    나갑니다. 기존 함수의 동작은 그대로입니다.
  - 펌웨어의 인터럽트 처리기(`GROUP1_IRQHandler`, SysConfig가 `MCAN0_INST_IRQHandler`로 이름 붙인 CANFD0 처리기,
    `SysTick_Handler`)는 펌웨어가 정의했을 때만 불립니다. 1 ms 틱의 주기는 SysConfig 헤더의 `CPUCLK_FREQ`로 계산하고,
    없으면 표의 기본값을 쓰고 초안에 그렇게 적습니다.
  - 전용 송신 버퍼, 필터 요소, 비트 타이밍, 오류 상태는 모델하지 않습니다. 자세한 것은 아래 "I2C step by step".
- **무엇인가**: MCU용으로 쓴 펌웨어는 PC에서 그대로 빌드되지 않는 경우가 많습니다. 제조사 라이브러리 헤더(STM32 HAL,
  CMSIS, RTOS)를 포함하거나, 계약 함수 `bms_dut_step_v2`가 없거나, 측정값을 드라이버에서 읽기 때문입니다. 어댑터는 그
  틈을 메우는 파일입니다: 제조사 헤더를 대신하는 헤더, 그리고 계약 함수에서 펌웨어의 함수를 부르는 C 파일 하나.
  손으로 쓴 예가 `dut/adapters/v1_to_v2.c`입니다. 이 기능은 그 초안을 언어 모델이 쓰게 하고 사람이 승인합니다.
- **플랫폼이 지키는 것**
  - 펌웨어 파일은 바꾸지 않습니다. 초안은 파일을 **추가**만 하고, 빌드에서 뺄 펌웨어 `.c` 파일(예: 시작 코드가 든
    `main.c`)을 이유와 함께 지정할 수 있습니다. 펌웨어 파일의 SHA-256을 전후로 비교합니다.
  - 어댑터에는 보호 논리를 넣지 않습니다. 초안의 C 파일에서 계약 입력·임계값·지연을 비교하는 줄을 찾아 검토자에게
    먼저 보여 줍니다. 이 검색은 후보를 찾을 뿐이고 아무것도 증명하지 않습니다.
  - 사람이 승인합니다. 빌드되는 초안도 초안일 뿐이고, 승인 전에는 어떤 실행도 그것을 쓰지 않습니다. 승인한 사람의
    이름이 기록에 남습니다.
  - 판정은 그대로 결정적인 코드가 합니다. 모델은 PASS / FAIL을 정하지 않습니다. 빌드되는 초안이 나오지 않으면 그것은
    DUT 빌드 문제(INCONCLUSIVE)이지 펌웨어의 FAIL이 아닙니다.
  - 동의 없이는 소스가 이 PC 밖으로 나가지 않습니다(명령줄은 `--send-sources`, 앱은 체크 상자).
  - 승인 뒤에 펌웨어나 어댑터 파일이 바뀌면 그 빌드의 실행은 막힙니다(다시 초안·승인).
- **모델을 부르는 두 경로**
  - `cli`: 이 PC에 설치되어 로그인된 `claude` 명령줄 도구를 터미널 없이 실행합니다. API 키가 필요 없고, 로그인한
    계정(월정액)의 사용량을 씁니다. 이 PC의 주인이 자기 계정으로 쓰는 용도입니다.
  - `api`: `anthropic` 패키지와 API 키(`ANTHROPIC_API_KEY`)로 Claude API를 부릅니다. 토큰만큼 따로 과금되며, 다른
    사람에게 배포하는 경우의 방식입니다. 이 PC에는 API 키가 없어 실제 API 호출로는 확인하지 못했습니다(2026-11-23
    현재도 같음). 2026-11-23에 실제 `anthropic` 패키지를 이 PC 안의 대역 서버(127.0.0.1)에 연결해 요청 형식과 응답
    처리까지는 확인했습니다.
- **MSVC 없이 쓰기(2026-11-23)**: 독립 실행 묶음([`standalone.md`](standalone.md))에는 MSVC도, PDF를 읽는 패키지도
  없습니다. 그래서 두 가지를 더했습니다. 기본 동작은 그대로이고, 둘 다 이름으로 고를 때만 씁니다.
  - **clang 빌드**: `adapter-draft --toolchain clang`(clang으로 빌드하는 앱의 ② 화면도 같음)은 어댑터의 모든 빌드
    (펌웨어 단독, 초안, 승인, 부품 새로 받기, 게이지 설정 빌드)를 함께 넣은 clang으로 합니다. 기록에 `toolchain`이
    남고, 승인과 그 뒤의 빌드는 초안을 만든 컴파일러를 따릅니다. 모델이 MSVC용으로 쓴 초안 14건(사람이 승인한 8건
    포함)을 기록된 파일 그대로 clang으로 빌드해 보니 14건 모두 빌드됐고, Tier A 로그가 MSVC 빌드와 비트 단위로
    같았습니다. 같은 날 실제 모델에게 clang 빌드로 초안 두 건을 새로 요청했습니다(작은 시험 펌웨어, 그리고 파일
    19개짜리 RTOS 예시 펌웨어). 둘 다 첫 시도에 빌드됐고, 같은 파일을 MSVC도 빌드했으며, 두 DLL의 Tier A 로그가
    비트 단위로 같았습니다. 승인은 하지 않았습니다.
  - **두 컴파일러의 차이**: clang 빌드는 MSVC도 거부하는 것만 오류로 처리합니다(빌더 1.2.0). 그 전에는 MSVC가 받는
    펌웨어를 clang이 거부하는 경우가 있었습니다. 반대로 MSVC만 거부하는 것(캐스트 없는 축소 변환, 쓰지 않는 지역
    변수 등)은 clang 빌드에서 걸러지지 않습니다. 목록은 [`standalone.md`](standalone.md)에 있습니다.
  - **PDF를 쪽 그대로**: `--pdf-as pages`는 고른 쪽을 텍스트로 읽지 않고 PDF로 잘라 보내며(pypdf), 모델이 쪽마다
    이미지와 텍스트로 직접 읽습니다. 두 경로 모두 됩니다(`cli`는 2026-11-23 저녁부터). 입력 토큰이 텍스트로 보낼
    때보다 더 들고, 보내기 전에 그 범위를 보여 줍니다.
    - `cli` 경로(월정액 계정)는 실제 초안으로 확인했습니다. BQ76952 매뉴얼 49쪽을 PDF 그대로 보낸 초안이 첫 시도에
      빌드됐고, 예전에 텍스트로 읽어 만든(사람이 승인한) 초안과 레지스터 21개 중 20개의 주소가 같았으며, 상태
      레지스터의 비트 위치도 같았습니다. 입력 토큰은 텍스트 때의 약 1.75배였습니다(10만 → 17.6만).
    - 이 방식은 `claude` 도구의 공식 문서에 없는 동작(문서 블록 입력)에 기대고 있습니다. 그래서 도구가 쪽을
      모델에 넘기지 않은 것으로 보이면(입력 토큰 수가 쪽 수에 비해 너무 적으면) 그 답을 받지 않습니다.
    - `api` 경로(API 키, 토큰만큼 과금)로 실제 Claude API에 보낸 확인은 아직 없습니다.
- **무엇이 전송되는가**: 요청문(규칙, 계약 헤더 2개, 손으로 쓴 예제 어댑터, 펌웨어 폴더의 모든 `.c`·`.h` 파일, 적었다면
  요청자 메모)이 Anthropic으로 갑니다. `cli` 경로에서는 그 도구가 모든 요청에 덧붙이는 정보(작업 폴더, 운영체제, 로그인 계정)도 함께
  갑니다. 작업 폴더는 빈 임시 폴더로 지정합니다.
- **쓰는 법**: 앱 ② 페이지에서 팀 펌웨어를 첨부한 뒤 "Host MCU adapter" 탭에서(그대로는 빌드되지 않을 펌웨어면 이 탭이
  맨 앞에 옵니다) 동의 → 초안 → 매핑과 파일
  검토 → 이름을 적고 승인. 명령줄은 `adapter-draft <폴더> --send-sources` 다음 `adapter-approve <작업 폴더> --by <이름>`.
- **플랫폼 폴더를 옮기거나 지운 뒤(2026-11-27)**: 승인된 빌드의 `descriptor.json`에는 승인할 때 쓰던 플랫폼 폴더의
  `dut/interface` 경로가 절대 경로로 들어 있습니다. 그 폴더(예: 병합 뒤에 지운 git 작업 트리)가 없어지면 폐루프 실행이
  `DUT_MISSING_SOURCE`로 INCONCLUSIVE가 됩니다. 승인된 내용은 그대로인데 경로만 낡은 것입니다. `adapter-descriptor <작업
  폴더>`가 지금 플랫폼의 경로로 그 파일을 다시 씁니다. 승인도, 빌드도, 모델 호출도 하지 않습니다. 펌웨어 파일·초안
  파일·플랫폼 부품·DLL이 승인 때의 것이 아니거나, 계약 헤더가 승인 빌드 때와 한 바이트라도 다르면 거절합니다.
- **② 화면의 네 부분(2026-11-24)**: 팀 펌웨어 화면을 번호가 붙은 네 부분으로 나눴습니다. ① 구성(Gauge IC + Host MCU 또는
  AFE + Host MCU 중 하나), ② Host MCU(펌웨어 첨부, 찾은 제조사 라이브러리, 실행 시점, 펌웨어가 부르는 라이브러리 함수를
  이름으로 분류한 표), ③ IC(버스 주소, CHG·DSG FET 상태를 읽는 곳, 모든 FET을 끄는 명령, 여섯 보호를 IC가 하는지 펌웨어가
  하는지를 적는 짧은 양식과 기존 메모·문서 첨부), ④ 확인·빌드(초안, 승인, 빌드: 전과 같음). ②의 표는 모델 없이 소스의
  이름만 본 스캔이라 틀릴 수 있고, 분류하지 못한 이름은 짐작하지 않고 "Not sorted"로 둡니다. CAN·UART·USB 함수는
  "No effect"에 넣습니다(CAN은 모델하지 않음). ③의 답은 채운 칸마다 "이름: 값" 한 줄로 요청자 메모 앞에 붙어 초안
  요청에 들어가고, 보내기 전에 화면에 그대로 보입니다. 빈칸은 아무것도 묻지 않습니다. 초안은 여전히 모델이 쓰고 사람이
  승인합니다: 이 답만으로 모델 없이 어댑터를 만드는 기능은 아직 없습니다.
- **2026-11-16에 확인한 것**(실제 모델 호출, `cli` 경로): 저장소의 두 시험용 펌웨어에서 첫 시도에 빌드되는 초안이
  나왔습니다. 계약 함수가 없는 펌웨어는 어댑터를 붙여 Tier A 스위트 174건에서 167 PASS / 7 INCONCLUSIVE / 0 FAIL(기준
  펌웨어와 같은 수), 제조사 헤더를 포함한 펌웨어는 어댑터를 붙여 폐루프 1건(`SCN-CL-OCC-STEP-01`) PASS였습니다.
- **플랫폼 부품(가상 게이지)**: 게이지 IC를 SMBus·I2C로 읽고 채널 보호를 그 IC에 맡기는 호스트 펌웨어에는 어댑터가
  게이지 모델을 새로 쓰지 않습니다. 초안이 부품 `virtual_gauge`를 지정하면 플랫폼의 가상 게이지(예제
  `dut/examples/gauge_host_smbus`의 것) 사본이 함께 빌드되고, 펌웨어의 버스 호출이 그 게이지에 닿습니다. 보호 임계값과
  지연은 실행의 DUT 설정(③ 화면, 게이지 설정 파일 `.gg.csv`에서 읽은 값 포함)이 게이지 안에서 동작합니다. 즉 "팩 설정 +
  게이지 설정 + MCU 펌웨어 → 변환 → 시뮬레이션"이 한 흐름으로 이어집니다. 어댑터는 상태·보호 레지스터를 스스로
  답하지 않습니다.
- **가상 게이지가 답하는 범위(2026-11-17 확장)**: 워드 7개(Temperature, Voltage, Current, AverageCurrent, RSOC,
  RemainingCapacity, FullChargeCapacity), 블록 6개(SafetyStatus, PFStatus, OperationStatus, GaugingStatus, DAStatus1,
  DAStatus2), ManufacturerAccess의 수동 FET 제어·셧다운(0x0010)·수동 영구 고장 키입니다. 어댑터는 펌웨어가 전제로 하는
  직렬 셀 수를 `VGauge_SetSeriesCells`로 정하고 매핑의 configuration에 적습니다. 충전기 전압은 계약에 없으므로, 펌웨어가
  PACK 전압으로 충전기를 감지한다면 어댑터가 `VGauge_SetBusVoltage`에 넘기는 값을 매핑의 inputs에 적고 open_questions에
  올립니다. 나머지 데이터 플래시 값은 게이지 헤더의 빌드 상수이며, 초안과 승인 빌드에서는 기본값입니다.
- **게이지 설정 파일의 데이터 플래시로 다시 빌드(2026-11-17)**: 승인된 어댑터가 가상 게이지로 빌드된 것이면, 게이지 설정
  파일(`.gg.csv`)의 나머지 값(플래그 임계값, 충전 종료, 영구 고장, 셧다운 시간, 셀 수, 용량)을 넣어 다시 빌드할 수
  있습니다. 명령줄은 `adapter-gauge <작업 폴더> <파일>`, 앱은 ③ 화면의 "Use these settings as the DUT configuration"입니다.
  데이터 플래시는 임계값·지연과 같은 DUT의 설정이므로 어댑터의 파일, 매핑, 승인 기록은 그대로입니다. 새 빌드는
  `<작업 폴더>/build_gauge_<12자리>`에 자기 기록(`gauge_flash` 항목 포함)과 함께 생깁니다. 승인 전이거나 파일이 바뀐
  어댑터, 가상 게이지가 없는 어댑터는 받지 않습니다. 자세한 내용은 [`gauge_settings.md`](gauge_settings.md).
- **요청자 메모(2026-11-17)**: 초안을 요청하는 사람이 규칙이 정해 두지 않은 선택을 메모로 적을 수 있습니다. 예: 충전기
  전압, 직렬 셀 수, MCU 주변 보드의 배선, 펌웨어에 입력이 없는 명령(셧다운 요청, 고장 리셋)을 어떻게 전달할지. 앱은 ②
  화면의 "Notes for the draft (optional)" 입력란, 명령줄은 `--notes "글"` 또는 `--notes-file <파일>`입니다. 메모는
  요청문에 그대로 들어가고 어댑터 기록(`requester_notes`)에 남아, 승인하는 사람이 무엇을 요청했는지 봅니다. 메모는
  규칙을 풀지 못합니다: 어댑터에 보호 논리를 넣으라거나 펌웨어 파일을 바꾸라는 메모는 따르지 않고 open_questions에
  적도록 요청문의 규칙 13이 정합니다. 메모가 없으면 요청문은 전과 같습니다.
- **UTF-8로 저장한 소스(2026-11-17)**: 한글 주석처럼 ASCII 밖의 글자가 든 UTF-8 파일은 코드 페이지가 949인 Windows에서
  `/utf-8` 없이는 C4819로 빌드가 막힙니다. 이제 플랫폼이 파일을 보고 정합니다: 폴더의 `.c`·`.h`가 모두 UTF-8이고 그중
  하나라도 ASCII 밖의 글자가 있으면 어댑터의 모든 빌드(그리고 ② 화면의 팀 펌웨어 빌드)에 `/utf-8`을 씁니다. 플래그는
  기록에 남고, 폐루프용 디스크립터에도 들어가 폐루프 실행 전 호스트 빌드가 같은 플래그로 돕니다(그 전에는 Tier A는
  돌고 폐루프는 사전 검사에서 막혔습니다). 명령줄의 `--flags`로 직접 정할 수도 있습니다.
- **다른 레지스터 맵의 게이지 IC와 참고 문서(2026-11-18)**: 플랫폼의 가상 게이지는 한 계열(TI BQ41Z50)의 레지스터
  맵을 가집니다. 다른 IC(다른 제조사의 것 포함)를 읽는 펌웨어는 주소·비트 위치·단위가 달라 그대로는 전송이 실패합니다.
  이제 초안을 요청할 때 그 IC의 문서(데이터시트, 참조 매뉴얼, 설정 내보내기 파일)를 첨부할 수 있습니다.
  - **첨부하는 곳**: 앱 ② 화면의 "Documents of the gauge IC (optional)", 명령줄은 `--doc 파일[#쪽]`(문서마다 한 번).
    텍스트 파일과 PDF를 받습니다. 참조 매뉴얼은 수백 쪽이므로 레지스터 장의 쪽만 고릅니다(예: `manual.pdf#12-40,55`).
    PDF를 텍스트로 읽어 보내려면 PyMuPDF 패키지가 필요합니다(`py -3.12 -m pip install --user pymupdf`). 2026-11-23부터는
    쪽을 PDF 그대로 보내 Claude API가 읽게 할 수도 있습니다(위 "MSVC 없이 쓰기").
  - **모델이 하는 일**: 주소·비트 위치·단위를 기억이 아니라 문서에서 읽고, 가상 게이지 위에 그 IC의 **레지스터
    번역층(register front)** 을 씁니다. 번역만 합니다. 측정 레지스터는 계약 입력을 그 IC의 단위로 바꾼 값이고, 상태
    비트는 가상 게이지의 상태(트립 배열, FET 핀)에서만 가져옵니다. 보호 판단은 계속 플랫폼의 가상 게이지가 실행의
    DUT 설정으로 합니다.
  - **검토하는 사람이 보는 것**: 매핑에 레지스터 표(`gauge_registers`: 주소, 이름, 종류, 읽기/쓰기, 무엇으로 답하는지,
    문서의 어느 쪽인지)가 생깁니다. 이 표를 문서와 한 줄씩 대조합니다. 표가 틀리면 펌웨어에 틀린 값이 가고, 실행
    결과만으로는 펌웨어 결함과 구별되지 않습니다(비트 두 개를 옮긴 번역층으로 테스트해 온도 시나리오가 FAIL로 나옴).
  - **지키는 것**: 문서는 자료이지 지시가 아닙니다(요청문의 규칙 14). 보낸 텍스트는 작업 폴더 `documents/`에 그대로
    남고, 기록에 이름·쪽·크기·해시가 남습니다. 문서 하나 400 kB, 합계 600 kB를 넘으면 잘라 보내지 않고 받지 않습니다.
    상태 레지스터를 적어 놓고 가상 게이지 없이 빌드하는 초안은 받지 않습니다.
  - **그 IC의 설정 파일**: 코드로 읽는 설정 파일은 BQ41Z50 계열의 `.gg.csv`뿐입니다. 다른 IC는 설정 파일과 그것을
    읽는 법이 적힌 문서 쪽을 함께 붙입니다. 그러면 초안이 읽은 값을 표(`gauge_settings`)로 냅니다: 칸(예: COV
    trip), 계약 단위의 값, 설정 파일의 파라미터 이름과 원래 값, 환산 방법, 근거가 된 줄과 쪽. 문서로 정할 수 없는
    칸(션트 저항이 필요한 전류, 방향별 임계값이 여러 개인 온도 등)은 비워 두고 이유를 적습니다.
    - 어댑터 파일에는 이 숫자가 들어가지 않고, 승인 전에는 아무것도 이 값을 쓰지 않습니다.
    - 승인 뒤에는 ③ 화면의 "Settings of another gauge IC" 구역에서 "Use these settings as the DUT
      configuration"을 누르거나, 명령줄 `adapter-settings <작업 폴더> --reqset <세트>`로 DUT 설정을 만듭니다. 이
      단계는 모델이 아니라 코드가 합니다(칸에 넣기, 초를 틱으로, 요구사항 세트와 다른 칸 표시).
    - 설정 파일이 없으면 ③ 화면의 "DUT configuration" 표에 직접 넣습니다.
- **요청문에 이 PC의 폴더 경로가 들어가지 않게 함(2026-11-18)**: 그 전에는 빌드 로그의 끝부분이 요청문에 그대로 들어가,
  컴파일러가 출력한 파일의 전체 경로(펌웨어 폴더, 작업 폴더)가 함께 전송됐습니다. 이제 펌웨어 폴더, 작업 폴더, 플랫폼
  폴더, 임시 폴더, 사용자 홈 폴더는 `<firmware>`, `<work>`, `<platform>`, `<temp>`, `<home>`으로 바꿔서 보냅니다.
- **문서 첨부로 확인한 것(2026-11-18)**
  - 모델 호출 없는 테스트: 가상의 게이지 IC(주소·단위·상태 비트 위치가 다름)와 그 "데이터시트", 다른 제조사 MCU
    라이브러리(Infineon HAL의 I2C 호출)를 쓰는 호스트 펌웨어, 준비한 답안으로 Tier A 174건이 FAIL 없이 판정됐습니다.
  - 실제 모델 호출 2건(`cli` 경로, 저장소 밖): ① 위의 가상 IC 펌웨어 + 가상 데이터시트(모델이 기억으로 알 수 없는
    문서)는 첫 시도에 빌드됐고(226초) 레지스터 표 6줄이 데이터시트와 일치했습니다. ② TI BQ76952(가상 게이지와
    레지스터 맵이 다른 모니터·보호 IC)를 TI MSPM0 DriverLib로 읽는 호스트 펌웨어 + 참조 매뉴얼 SLUUBY2B의 54쪽
    (148 kB)은 첫 시도에 빌드됐고(468초) 레지스터 21개의 표가 매뉴얼의 표 번호와 함께 나왔습니다.
  - 두 초안 모두 같은 날 저녁 팀장이 승인해 실행했습니다. 둘 다 Tier A 174건이 167 PASS / 7 INCONCLUSIVE / 0 FAIL
    (기준 펌웨어와 같은 수)이고, 폐루프 `SCN-CL-OT-RAMP-01`(MATLAB)이 모든 검사 PASS입니다. Simulink 하네스 안에서도
    모델이 쓴 번역층이 펌웨어와 함께 빌드됐습니다. 다른 제조사(ADI, ST) 사이트는 스크립트로 문서를 받을 수 없어 실제
    문서 시험은 TI 문서로 했습니다. 다른 제조사 문서도 사람이 저장해 첨부하면 같은 경로로 갑니다.
  - 설정 파일까지 첨부한 실제 호출 2건(같은 날 저녁): ① 가상 IC의 설정 파일(17줄)에서 24칸 중 18칸을 읽었고 준비해
    둔 값과 모두 같았습니다. 파일에 없는 복귀 지연 6칸은 비워 두었습니다. ② BQ76952는 매뉴얼의 보호 설정 쪽
    (179~190쪽)과 매뉴얼 기본값으로 손으로 쓴 설정 파일, "션트 1 mΩ" 메모로 22칸을 읽었고, 매뉴얼에서 손으로 계산한
    값과 모두 일치했습니다(예: COV 86 × 50.6 mV = 4.3516 V, 지연 6.6 ms + 74 × 3.3 ms = 250.8 ms, OCC 4 A). 충전·방전
    방향 값이 다른 OT의 임계값·복귀값은 선택이 필요해 비워 두었습니다.
  - ①의 초안은 팀장이 승인해 실행했습니다. 요구사항 기준 설정으로는 167 PASS / 7 INCONCLUSIVE / 0 FAIL. 승인된
    18칸으로 만든 DUT 설정은 요구사항 세트와 한 칸(COV 트립 4.25 V, 세트는 4.2 V)이 다르고, 그 설정으로는 147 PASS /
    20 FAIL / 7 INCONCLUSIVE이며 FAIL은 전부 COV 요구사항 시나리오입니다.
  - ②의 초안도 팀장이 승인해 실행했습니다. 요구사항 기준 설정으로는 167 PASS / 7 INCONCLUSIVE / 0 FAIL입니다. 승인된
    22칸으로 만든 DUT 설정으로는 **174건 전부 FAIL**인데, 보호 판정이 아닙니다. 이 IC는 과전류 보호를 반대 방향 전류로
    풀기 때문에 OCC 복귀 임계값이 -0.2 A, OCD 복귀 임계값이 +0.2 A입니다. 가상 게이지의 설정 검사는 0의 반대편에 있는
    이 두 값을 받지 않아 매 틱 페일세이프로 답했습니다. 초안은 파일을 맞게 읽었고, 빠진 것은 플랫폼이 실행 전에 알려
    주는 말이었습니다. 이제 `adapter-settings`와 ③ 화면이 이런 칸을 실행 전에 알려 줍니다.
  - 같은 날 밤 팀장 결정으로 가상 게이지가 이 복귀 임계값을 실제 IC처럼 받게 했습니다(OCC는 방전 전류로, OCD는 충전
    전류로 복귀). 바뀐 게이지로 빌드한 예제에 이 두 값을 넣으면 Tier A가 127 PASS / 40 FAIL / 7 INCONCLUSIVE이고 FAIL은
    전부 요구사항 세트 기준의 OCC·OCD 복귀 누락입니다. 이미 승인된 네 어댑터는 초안 때 복사한 게이지로 빌드하므로 전과
    같이 답합니다. 그런 빌드의 안내문이 이 사실을 알려 줍니다. 2026-11-19부터는 모델을 다시 부르지 않고 플랫폼 부품만
    오늘의 것으로 바꿔 다시 빌드하는 명령 `adapter-refresh-parts <작업 폴더>`가 있습니다. 바꾼 뒤에는 어댑터가 다시
    초안 상태가 되어 사람이 다시 승인합니다(이전 승인은 기록에 남음).
  - 그래서 ②의 초안을 같은 펌웨어·문서·메모로 다시 만들었고(설정 22칸은 이전 초안과 칸·값이 같음), 팀장이 그날 밤
    승인했습니다. 요구사항 기준 설정으로는 167 PASS / 7 INCONCLUSIVE / 0 FAIL, 게이지 설정으로는 32 PASS / 135 FAIL /
    7 INCONCLUSIVE입니다. 이번에는 페일세이프가 한 틱도 없고, FAIL은 TI 기본값이 시연 팩 요구사항과 22칸에서 달라서
    나온 판정입니다(이른 트립, 트립 누락, 복귀 누락 등).
  - 세 번째 IC(2026-11-19): 다른 제조사의 Renesas ISL94202(3~8셀 모니터·보호 IC)와, Renesas RA MCU의 FSP I2C 호출(끝나면
    콜백이 불리는 방식)로 쓴 호스트 펌웨어로 실제 호출을 했습니다. 데이터시트 112쪽(332 kB)과 설정 샘플을 첨부했고 첫
    시도에 빌드됐습니다(594초). 레지스터 15줄과 설정 15칸이 호출 전에 데이터시트로 정리해 둔 값과 모두 같습니다. 이 IC는
    온도를 서미스터 전압으로만 주는데, 초안이 데이터시트 Table 70으로 계약의 온도를 그 전압으로 바꿨습니다. 같은 날 밤
    사람이 승인해 실행했습니다. 요구사항 기준 설정으로 Tier A 167 PASS / 7 INCONCLUSIVE / 0 FAIL, 폐루프
    `SCN-CL-OT-RAMP-01`(MATLAB) 모든 검사 PASS입니다. IC 기본값으로 만든 설정(요구사항과 13칸이 다름)으로는 58 PASS /
    109 FAIL / 7 INCONCLUSIVE이고 페일세이프는 없습니다. FAIL은 설정이 다른 COV·CUV·OCC·OCD·UT 시나리오에서 나왔고,
    임계값이 요구사항과 같은 OT 시나리오는 OCD와 겹친 1건을 빼고 모두 PASS입니다.
  - 그 과정에서 찾아 고친 것: 답안 형식에서 두 표가 선택 항목이던 때, 모델이 서술로는 표를 채웠다고 하면서 표 자체를
    빼먹은 답이 한 번 나왔습니다. 이제 답안 형식이 두 표를 반드시 요구합니다(없으면 빈 표).
- **가상 게이지로 확인한 것(2026-11-16)**: 게이지를 읽는 작은 호스트 펌웨어(준비한 답안, 모델 호출 없음)가 Tier A
  스위트 174건에서 FAIL 없이 판정됐습니다. 실제 호스트 펌웨어 프로젝트(응용 파일 17개, 저장소 밖)에는 실제 모델
  호출로 첫 시도에 빌드되는 초안이 나왔습니다(9분). 이 초안은 사람의 승인 전이라 아직 실행하지 않았습니다.
- **AFE + 호스트 MCU 구조(2026-11-24)**
  - 가상 게이지는 보호를 스스로 판단하고 FET를 스스로 끕니다. AFE는 측정만 하고 호스트가 쓴 대로 FET를 여닫습니다.
    그래서 호스트가 직접 판단하는 펌웨어에는 가상 게이지가 맞지 않고, 두 번째 플랫폼 부품 `virtual_afe`를 더했습니다
    (`dut/parts/virtual_afe`). 초안은 두 부품 중 **하나만** 씁니다. 펌웨어가 보호를 게이지 IC에 맡기면
    `virtual_gauge`, 펌웨어가 판단하고 IC를 통해 FET를 여닫으면 `virtual_afe`입니다.
  - 이 부품은 아무것도 판단하지 않습니다. 제어 주기마다 받은 측정값(셀 전압, 스택 전압, 전류, 온도)을 SI 단위로
    들고 있고, 호스트가 쓴 FET 요청 두 개를 그대로 FET 핀으로 내주며, "새 측정값" 플래그와 ALERT 핀 수준을
    가집니다. 임계값·지연·보호가 없고, **AFE 칩이 하드웨어로 가진 보호(과전압, 저전압, 과전류, 단락)는 모델에
    없습니다.** 레지스터 맵도 없습니다. 실제 IC의 레지스터(주소, 원시 카운트, 게인과 오프셋, 비트 위치)는 초안이
    데이터시트를 보고 이 부품 위에 씁니다(게이지의 레지스터 번역층과 같은 방식).
  - **펌웨어 자체 파일의 경고**: 다른 회사의 펌웨어는 MCU 컴파일러에 맞춰 쓴 것이라 `/W4 /WX`를 통과하지 못하는
    경우가 많고, 펌웨어 파일은 고칠 수 없습니다. 그래서 어댑터를 붙인 빌드에서는 펌웨어 자체 파일의 경고를 오류로
    보지 않고 세어서 기록합니다(빌드 기록의 `warn_only`: 전체, 파일별, 코드별). 초안 파일과 플랫폼 부품은 지금처럼
    경고가 곧 오류입니다. 펌웨어 단독 빌드와 그 밖의 모든 빌드는 그대로이고, 명령줄 옵션이나 DUT 설명 파일로는 이
    규칙을 켤 수 없습니다. 컴파일러가 선언을 추측한 경고처럼 PC에서 동작을 바꿀 수 있는 것은 "먼저 읽을 것"으로
    따로 적습니다.
- **한계**: 두 시험용 펌웨어는 파일 하나짜리입니다. 드라이버가 여러 개인 실제 프로젝트에서는 아직 돌려 보지
  않았습니다. 모델의 답은 부를 때마다 다를 수 있으므로 초안은 파일로 고정하고 해시로 묶습니다. 빌드되고 스위트도
  통과하지만 매핑이 틀린 어댑터가 있을 수 있습니다. 그래서 매핑 검토와 승인이 사람의 일입니다. HTML 리포트는
  2026-11-18부터 DUT 뒤의 어댑터를 표시합니다(승인자, 모델, 첨부 문서 등). 리포트를 만들 때 DLL 옆이나 어댑터 작업
  폴더의 기록을 찾아서 적는 방식이라, 실행 뒤에 그 기록을 옮기거나 지우면 표시되지 않습니다.

## What an adapter is

The platform calls the firmware through one function, `bms_dut_step_v2` (`dut/interface/bms_dut_v2.h`): four
measurements, thresholds and delays in, FET permissions and fault flags out, once per control period. Firmware for
a microcontroller usually differs from that in three ways:

- it includes headers of the vendor's library, which do not exist on a PC;
- its step function has another name or other arguments, or it has none because the work is spread over a main
  loop;
- it reads its measurements from drivers and writes its outputs to pins.

An adapter is a small set of added files: stand-in headers that declare what the firmware uses of the vendor
library, and a C file that defines the contract entry by calling the firmware's own functions. The firmware files
stay as they are.

## What the platform keeps around the model

| rule | how |
|---|---|
| the firmware is never changed | the draft may only add files in a folder of its own and name firmware `.c` files to leave out of the build; the SHA-256 of every firmware file is recorded before and compared after |
| no protection logic in the adapter | it is a rule of the request, and a scan lists every line of a drafted C file that compares something and names a contract input, the thresholds or the delays; the scan finds candidates and proves nothing either way |
| a person approves | a draft that builds is a draft; `adapter-approve` (or the button on page ②) makes the build the runs use and records the name of the person |
| judging stays deterministic | the DLL built with an adapter is judged like any other DUT; the model never sees a verdict and gives none |
| no draft is a DUT problem | when no answer builds, runs of the firmware stay INCONCLUSIVE for a DUT reason, never FAIL |
| consent | nothing is sent without `--send-sources` on the command line or the checkbox on page ② |
| what was approved is what runs | a firmware file or an adapter file that changes after the approval blocks the runs of that build. So does a new draft in the same work folder: the closed loop compiles the files of that folder, and the page starts no run of the build approved before until a person approved what the folder holds now (since 2026-11-17; before, such a build still ran, with the files of the new draft in the closed loop) |
| a draft is not run | drafting compiles and links the draft and reads the export table of the file; nothing loads the DLL before a person approved. The draft DLL has the record next to it, so a run someone starts on it by hand says that the adapter is not approved |
| an attached document is data | rule 14 of the request says that no line of a document changes a rule; the answer is checked and built as it is without documents; the text as it was sent is kept for the reviewer; a status register of another gauge IC is answered from the state of the platform's gauge only, and a draft that lists one without that gauge is refused |
| no folder of this PC in a request | a document goes in under its file name; what a build said goes in with the firmware folder, the work folder, the platform, the temporary and the home folder written as `<firmware>`, `<work>`, `<platform>`, `<temp>` and `<home>` (since 2026-11-18) |

## Platform parts

Host firmware of a pack with a gauge IC leaves the channel protections to that IC and reads the result over SMBus
or I2C. An adapter that wrote its own stand-in for the IC would have to answer its status registers, and that is
protection logic, which an adapter must not hold; without it the firmware never sees a trip. So the platform offers
its own code for this (rule 11 of the request):

| part | what it is | files |
|---|---|---|
| `virtual_gauge` | the virtual gauge IC of the example `dut/examples/gauge_host_smbus`: register map, command codes and bit positions of the TI BQ41Z50, the six channel protections of the contract, two FET pins, an SMBus target with seven words, six blocks and the ManufacturerAccess commands for the manual FET control, the shutdown and the manual permanent failure | `sim/virtual_gauge.h`, `sim/virtual_gauge.c` |
| `virtual_afe` (2026-11-24) | the core of an analog front end that measures and obeys its host: the measurement of each control period in SI units, the two FET requests the host wrote, a new-measurement flag with a period and the level of an alert pin. No threshold, no delay, no protection, no register map | `dut/parts/virtual_afe/virtual_afe_core.h`, `virtual_afe_core.c` |

A draft builds with one part at most (`check_draft` refuses an answer that names both). Who decides the protections
says which one: firmware that leaves them and the FETs to a gauge IC gets the virtual gauge, firmware that compares
the measurements with its own limits and switches the FETs by writing to its IC gets the virtual AFE (section
"The virtual AFE" below).

A draft names a part in `platform_parts`. The platform then copies the files of the part into `<work>/platform/`
and compiles them with the drafted files; the copies and their SHA-256 are in the record
(`draft.platform_parts`), a changed copy blocks the approval, and a drafted file may not have the name of a file of
the part. The copies stay what they were: when the platform changes a file of a part afterwards, the builds of the
adapter still compile the copy, and their notes name the file (`platform_parts_note`, since 2026-11-18).
`adapter-refresh-parts <work>` (`refresh_platform_parts`, since 2026-11-19) takes the parts of today for the drafted
files: it copies them again and builds, asks no model and changes no drafted file. The adapter is then a draft again,
because what its build does changed with the parts; a person approves it again, and the record keeps the approval of
before (`approvals_before`) and every refresh with the SHA-256 of each file before and after (`parts_refreshed`). With the
part the adapter steps the gauge once per call with the thresholds, the delays and the count
and tripped arrays of the contract, lets the bus transfers of the firmware's own driver reach
`VGauge_ReadWord` / `VGauge_WriteWord` / `VGauge_ReadBlock`, and takes the FET permissions from the pins of the gauge.

What the gauge answers (since 2026-11-17; the table of commands is in the example's
[README](../dut/examples/gauge_host_smbus/README.md), the complete description in `sim/virtual_gauge.h`, which the
request shows to the model):

- the words Temperature 0x08, Voltage 0x09, Current 0x0A, AverageCurrent 0x0B, RelativeStateOfCharge 0x0D,
  RemainingCapacity 0x0F and FullChargeCapacity 0x10;
- the blocks SafetyStatus 0x51, PFStatus 0x53, OperationStatus 0x54, GaugingStatus 0x56, DAStatus1 0x71 (cell
  voltages, BAT and PACK voltage, currents, powers) and DAStatus2 0x72;
- on ManufacturerAccess 0x00 the manual FET control, the shutdown command 0x0010 with [SDM] and the gauge's own
  SHUTDOWN, and the manual permanent failure key.

The adapter sets what the gauge cannot know from the contract, through calls that are no bus transfers:

- `VGauge_SetSeriesCells`: the number of cells in series the firmware is written for (1 to 4; the gauge keeps it
  over a power-on). The adapter calls it before the first step and in the reset entry and names the number in
  `mapping.configuration`. This is a call and not a build constant, because the app drafts and builds an adapter
  without build flags.
- `VGauge_SetBusVoltage`: the voltage of a charger at the pack terminal. It is not part of the contract. An adapter
  for firmware that detects its charger by the PACK voltage states the voltage it hands over in `mapping.inputs`
  and lists it under `open_questions`.
- `VGauge_InjectPermanentFail`, `VGauge_OperationStatus` and `VGauge_IsShutDown` for a board that injects a
  permanent failure, wires a flag pin of the gauge or looks whether the gauge is off.

The other data flash values of the gauge (permanent failure thresholds, flag thresholds, charge termination, ship
times, cell count, capacity, security mode) are build constants of its header with the defaults of the manual, and
the draft and the approved build use those defaults. Since 2026-11-17 an approved adapter is built again with the
values of a gauge export:

```
py -3.12 -P -m bms_core adapter-gauge <work dir> <file.gg.csv> [--out <dir>]
```

`bms_core.adapter_ai.gauge_build` is handed what the reader of gauge exports makes of the file for the copy of the
header this adapter builds with (`bms_core.gauge_gg.build_file`: the constants, and one C file that defines those
the export has a row for and includes `virtual_gauge.c`). It writes that file to
`<work>/gauge_flash/<12 digits>/virtual_gauge_flash.c` and builds the approved sources with it in place of the copy
of `virtual_gauge.c`. The adapter module does not read exports itself. The data flash is configuration of the DUT, as the
thresholds and delays of the DUT configuration are, so nothing of the adapter changes: the drafted files and the
copies of the part are checked against the record as for an approval, the record of the work folder is not
written, and the approval stays. The build (`<work>/build_gauge_<12 digits>` unless `--out` names another folder)
gets a record of its own that names the same approval, its own DLL and sources and the data flash (`gauge_flash`),
the descriptor for closed-loop runs and `gauge_flash.json`. The note that every run of such a build carries names
the export and says that the build was made with it after the approval of the adapter. The command is refused for an adapter that is not
approved, whose files changed since the draft was built or that does not build with the virtual gauge, and for an
export with a row the gauge cannot take. A new draft in the same work folder removes these builds. In the app,
"Use these settings as the DUT configuration" on page ③ does the same for the approved adapter of page ②
([`gauge_settings.md`](gauge_settings.md), "The data flash of a build"). A single value can still be set by hand
with a define among the compiler flags of the adapter's builds, for example
`adapter-draft <folder> --send-sources --flags "/O2 /fp:precise /DVGAUGE_PF_ENABLE=1"`.

This closes the path from the settings to the run: the pack of page ①, the DUT configuration of page ③ (derived
from the requirement set or read from a gauge settings file, [`gauge_settings.md`](gauge_settings.md)), the
firmware of page ② and its adapter. The thresholds and delays of the run act inside the gauge.

For a command that the firmware needs and the gauge does not acknowledge, the adapter may answer a measurement
register from the contract inputs in the gauge's units and must list it in `assumptions`. It never answers a
status, safety or protection register.

### The virtual AFE (2026-11-24)

The virtual gauge decides: it runs the six channel protections and switches its FET pins itself. An analog front
end does neither. It measures, and it switches a FET when its host writes the bit. Host firmware of such a pack
reads the cell voltages, compares them with its own limits and writes the FET bits; behind the virtual gauge that
firmware would be overruled by protections it does not have. A draft for it that named no part could not answer the
status register of its IC at all (a data-ready bit, the FET bits), because a status register needs the state of a
platform part behind it. In the first real request for AFE firmware of a third party (2026-11-24) one answer was
refused because it answered the status register of its IC without a part, and the next one named the virtual gauge,
the wrong part. So the platform got a second part.

`dut/parts/virtual_afe/virtual_afe_core.h` is the complete description, and the request shows it to the model:

- **It measures.** `VAfeCore_Measure` takes the four inputs of the contract and the control period once per call of
  the entry and holds them in SI units. The contract gives the highest and the lowest group voltage only: cell 1
  reads the highest, cell 2 the lowest and every further cell their mean (the rule of the virtual gauge and of
  `dut/examples/afe_host_i2c`), and the stack voltage is their sum. `VAfeCore_SetSeriesCells` sets the number of
  cells (1 to 32).
- **It obeys.** `VAfeCore_SetChargeFet` and `VAfeCore_SetDischargeFet` take what the host wrote, and
  `VAfeCore_ChargeFetOn` and `VAfeCore_DischargeFetOn`, the FET permissions of the contract, give it back. After a
  power-on both are off. No measurement changes them.
- **It says when a measurement is new.** An IC converts with a period of its own (`VAfeCore_SetMeasurementPeriod`).
  The part sets a flag with the first valid measurement at or after the end of each period, the host clears it
  (`VAfeCore_ClearNewMeasurement`), and `VAfeCore_AlertPin` is high while it is set. A register front serves a
  data-ready bit and an alert pin from it.
- **It says whether the measurement was valid.** An input of the contract that is not finite or out of its range is
  not held, sets no flag and makes `VAfeCore_MeasurementValid` 0; the register front then does not acknowledge a
  read of a measurement register, which the firmware sees as a failed transfer.
- **It decides nothing.** It has no threshold, no delay and no protection, and it compares a measured value only
  with the bounds of a valid input. **The protections that an AFE has in hardware (over-voltage, under-voltage,
  over-current in discharge, short circuit) are not modelled**: a bit that reports one reads as inactive, always,
  and a run shows what the firmware does, not what the IC would do on its own.
- **It has no register map.** The registers of the firmware's IC (addresses, raw counts, gain and offset, bit
  positions, registers that only keep what the host wrote) are a register front that the draft writes on top of the
  part from the document of the IC, listed in `mapping.gauge_registers` like the front of a gauge IC (rule 14).
  Without a document the draft writes no front, and the transfers of the firmware fail.

The protections are the firmware's own. Where the firmware takes its limits from a configuration, the thresholds
and delays of the run go there; firmware whose limits are constants of its code keeps them, the mapping says so,
and the DUT configuration of page ③ then has no effect on it. A requirement set for such firmware is written from
what the firmware is specified to do, not from the shipped set of the demo pack.

`dut/parts/virtual_afe/example/` is the example the request shows (`example_board.c`): the register front of an
invented four-cell monitor, the board functions and the contract entries, around a small made-up host firmware
(`example_fw.c`, which is the file with the protection logic). `tests/python/test_adapter_afe_part.py` builds it as
a prepared draft and calls the part directly.

`dut/examples/afe_host_i2c` keeps its own model of one IC (the TI BQ76952, with its subcommands and data memory).
The part shares no code with it, and neither changed with the other.

## The firmware's own files are compiled as they are (2026-11-24)

Every source of a DUT is compiled with `/W4 /WX`, and the flags that would switch a warning off are refused. That
is right for firmware written for this platform. Firmware of a third party was written for an MCU compiler, cannot
be edited (an adapter never changes a firmware file) and usually has warnings at `/W4`: the first one tried had
thirteen, most of them conversions without a cast. Under the old rule no draft for it could build.

So the build of firmware **with a drafted adapter** names the folder of the firmware's own files
(`warn_only` of `bms_core.dut_build.build_dut` and of the clang builder; `bms_core.adapter_ai` passes it for each
draft, the approval, a refresh of the parts and a build with the data flash of a gauge):

- a source under that folder is compiled with the same flags without `/WX`. Its warnings are counted in the build
  record (`warn_only`: the folder, the sources, their flags, the count in all, per code and per file) and in the
  adapter record (`build.firmware_warnings`), and pages ② and the command line say the sentence of
  `bms_core.dut_build.warn_only_note` wherever they show such a build. A warning of a header that several sources
  include is counted once;
- the drafted files and the platform part are compiled with warnings as errors, as before. So is a warning that the
  compile of a firmware file reports in a file outside the firmware folder (a stand-in header of the adapter);
- the signature check of the entry does not depend on the rule: a warning that says the entry is defined in the
  old style or contradicts the contract header is `interface_failed` whatever file defines it, and the interface
  probe reads every source;
- leaving out `/WX` changes no code: firmware without a warning gives the same DLL, byte for byte, with and without
  the rule (a test compares);
- some warnings can change what the firmware does on a PC: the compiler guessed a declaration or a type (a call of
  a function that no header declares, which also shows a stand-in that declares less than the firmware calls), a
  pointer does not fit an integer of the PC, a value is used before it is set. They are counted like the others and
  named to be read first (`WARNINGS_TO_READ_FIRST`);
- the clang builder does the same with its own flags (`OWN_WARNING_FLAGS`): the warnings are reported and none is
  an error, including those that clang makes errors by itself and MSVC only warns about.

Nothing else has the rule. The firmware alone ("Build as it is", the first build of a draft) is compiled with
`/W4 /WX` as before, and so is every shipped DUT; their flags, their DLLs and the keys of their records are what
they were. The command line of the builder has no word for the rule and a DUT descriptor cannot ask for it. The
closed loop builds the sources of a descriptor with the rule only when the adapter record of the work folder
vouches for them (`bms_core.adapter_ai.warn_only_folder`: a drafted file among the sources lies in the adapter
folder of a work folder whose record names the firmware folder). The MATLAB engine compiles the same sources with
its own settings, as it always did.

## A whole workspace (2026-11-30)

A person can give the workspace of a vendor's tools as it is, as a folder or a zip: an STM32CubeIDE project with its
`Drivers`, a ModusToolbox application with its BSP and `mtb_shared`, a project of the MSPM0 SDK next to the part of
the SDK it builds against. The vendor's library in it is what an adapter stands in for, so the platform leaves it
out (`bms_core.dut_build.vendor_library`). Its only knowledge of a vendor is the names of the headers of each library
(`VENDOR_LIBRARIES`, the table that the scan by name of page ② uses as well); the rest is read from the `#include`
lines:

1. A library is there when the workspace holds two API headers of it with different names (`stm32g0xx_hal.h` and
   `stm32g0xx_hal_gpio.h`, `cyhal.h` and `cyhal_gpio.h`, `driverlib.h` and `dl_gpio.h` ...). One header with such a
   name may be the firmware's own, a fake for a build on a PC for example.
2. The firmware's side starts in the folders of the `.c` files that define `main` (or `hal_entry`). The headers they
   include, the headers those include, and the sources that pair with or include such a header join it round by round.
   A source pairs with the header of its name in the nearest folder.
3. The library's side starts at the API headers of the libraries that are there, outside the folders of `main`, and
   follows their `#include` lines. It never enters the folders of `main`, a header that pairs with a source there and
   lies near it (`Core/Inc/main.h`), a header that such a source includes by a name that is no API name, nor a header
   that a vendor's tool generates or a project writes for itself (`ti_msp_dl_config.h` of SysConfig, `hal_data.h` of
   Renesas FSP, `definitions.h` of Microchip Harmony, `FreeRTOSConfig.h`). Those hold the project's pins, clocks,
   driver instances and settings: they name their library on page ② but stay with the firmware wherever the tool put
   them (Code Composer Studio writes `ti_msp_dl_config.h` to `Debug`). A source that pairs with a library header, or
   that pairs with none, lies next to library headers and includes only them, is a source of the library.
4. The largest folders that hold a file of the library and none of the firmware's side are left out whole; a folder
   with both stays as it is.
5. A file outside the folders of `main` with the name and the bytes of a file in them is a copy that a build made
   (the makefile of the MSPM0 SDK generates the configuration into `gcc/` next to the project's own copy). It goes
   too, or every function in it would be defined twice.
6. Nothing is left out without `main`, for firmware that defines `bms_dut_step_v2`, or when no source of the library
   is among the files of step 4.

An `#include` is resolved as a compiler finds it: next to the including file, else by the end of its path, else by
the file name alone, and of several candidates the nearest one.

Every listing of a firmware folder applies the rule: `describe_folder` (the descriptor, the hashes an approval keeps,
what a draft of a model sends), `firmware_texts` (the drafts from the tables, and the scan with clang, whose include
path then holds only the firmware's folders) and the intake of page ②. A listing reads up to 20,000 files and looks
for the library in up to 256 MB of C text; `firmware_texts` refuses a folder over either limit rather than give a
part of it. Page ② takes a zip of up to 64 MB, reads a zip or a folder within those limits and copies the firmware's
files only; the caps of a copy (2,000 files, 16 MB) count those, and a refusal says whether a library was found. What
was left out is in the list "Not copied" of page ②, one row per folder and before the other rows, and in the keys
`vendor_library` and `vendor_library_folders` of `describe_folder`; `adapter-draft` prints one line. A folder of
firmware alone is listed as before, and its notes are those it had: the notes of the rule come only with files left
out. An adapter drafted before 2026-11-30 from a folder that holds a vendor library listed those files too; such an
adapter is drafted again (none of the work folders of this PC, checked on 2026-11-30).

Checked on 2026-11-30 with the single-pack firmware given as three workspaces, outside the repository (STM32G0B1 in
STM32CubeIDE, PSoC 4100S Max in ModusToolbox, MSPM0G3507 with the MSPM0 SDK): 73 of 90, 2,303 of 2,313 and 309 of 322
C files were left out, and what stays is the firmware's own files, byte for byte, in 0.2 to 2 s. The tests of this
repository show on made-up trees that a draft from the tables of a workspace is the draft of the firmware alone, file
for file.

## Notes of the requester

The rules leave some choices open, because the contract does not carry everything a board has: the voltage of a
charger at the pack terminal, the number of cells in series, the wiring of the board around the MCU, or the way a
command reaches firmware that has no input for it (a shutdown request, a fault reset). The person who asks for a
draft can decide these in notes (since 2026-11-17): the field "Notes for the draft (optional)" on page ②, or
`--notes "TEXT"` / `--notes-file <file>` on the command line.

- The notes go into every request of that draft as they are, near its end, and rule 13 of the request tells the
  model to follow them and to list each one it followed in `assumptions`, beginning with "requester note:".
- A note lifts no rule. Rule 13 names what a note cannot ask for: protection logic in the adapter, a changed
  firmware file, a status or protection register that the adapter answers. Such a note is not followed and is
  listed in `open_questions`. The checks of an answer (below) and the lines to read first are the same with and
  without notes.
- The record keeps the notes (`requester_notes`: the text, its size and its SHA-256), the page shows them with the
  draft, and the copy of the record next to the approved DLL carries them. Whoever approves reads what was asked.
- Notes are text of at most 8 kB (UTF-8). Notes with a control character, with a line that begins like the frame
  of a file in the request (`----- BEGIN`, `----- END`), or longer than that are refused before anything is sent;
  they are never cut short. Without notes the request is the one it was before.

## Reference documents and other gauge ICs

The virtual gauge has the register map of one IC family (TI BQ41Z50). Firmware written for a gauge IC with another
map, of the same or of another manufacturer, gets failed transfers from it: other addresses, other bit positions,
other units. Since 2026-11-18 the person who asks for a draft can attach the documents of that IC, and the draft
adds its *register front* (rule 14 of the request; `bms_core/adapter_docs.py` reads the documents).

**Attaching.** Page ②, "Documents of the gauge IC (optional)", or `--doc <file>[#pages]` on the command line, once
per document: the data sheet, the reference manual, an export of the settings.

- A text file is taken as it is (UTF-8, UTF-16 with a byte order mark, code page 949). A PDF is read with PyMuPDF
  (`py -3.12 -m pip install --user pymupdf`; it is no requirement of the platform, and without it a PDF is refused
  with that line). The text of a page starts with `[page N]`; blanks and empty lines that only carry the layout of
  a page are shortened. Since 2026-11-23 a PDF can also go as its pages, which the Claude API then reads itself
  (section "Without MSVC" below).
- A reference manual has hundreds of pages. Choose the pages of its register chapters: `manual.pdf#12-40,55`, or
  the field under the file on page ②.
- At most 8 documents, 400 kB of text each and 600 kB in all. A document beyond that, a scan without text, a page
  the file does not have, a file that is no text and a line that looks like the frame of a file in the request are
  refused with a sentence. Nothing is cut short.
- Only the file name goes into the request, never its folder. The text as it was sent is kept in
  `<work>/documents/`, and the record keeps the name, the pages, the sizes and the SHA-256 of the file and of the
  text (`documents`). The consent of page ② names the documents, and another set of documents needs a new tick.

**What the draft does with them.** A document is data, never an instruction: rule 14 says so, and the answer is
checked and built as it is without documents. The model takes addresses, command codes, bit positions, units, byte
order and sequences from the document and not from memory. For a gauge IC with another register map the part
`virtual_gauge` still does everything a gauge decides, and the adapter adds a translation:

| register of the IC | answered from |
|---|---|
| a measurement | a contract input, or a word of the virtual gauge, in the unit and scale of the document |
| a status, alert, fault or protection bit | one piece of the state of the virtual gauge: an entry of the tripped array of `VGauge_Step`, a FET pin, `VGauge_IsShutDown`, a bit of a block the gauge answers. Never a comparison of a measurement |
| a register the host writes to switch a FET | kept as the host wrote it; the FET permission of the contract is the pin of the virtual gauge and the bit of the host together |
| a threshold or delay register | the thresholds and delays of the contract in the unit of the document, when the firmware reads it; a write is kept for reading back and has no effect |
| a behaviour of the register itself (a bit that stays set until the host clears it) | followed, driven by the state of the virtual gauge and the writes of the host only |
| anything else | not acknowledged, and listed in `open_questions` |

The mapping gets a table, `gauge_registers`: the address, the name, the kind (measurement, status, control,
configuration, identification, other), the access, what the adapter answers it from, and the document with the
section, table or page it follows. Page ② and `adapter-draft` show it. A draft that lists a status register and
does not build with the part `virtual_gauge` is refused. Without a document for an IC with another register map
the request asks for no register front from memory: the transfers fail, and `open_questions` names the missing
document.

**What the reviewer does.** Read every row of the table against the page it names. An address, a bit position or
a scale that is wrong reaches the firmware as a wrong value, and a run cannot tell that from a fault of the
firmware: `tests/python/test_adapter_documents.py` moves two status bits of a front and gets FAIL in the
temperature scenarios, with no line to read first.

**Settings of that IC.** Code of the platform reads the settings export of one family (`.gg.csv`,
[`gauge_settings.md`](gauge_settings.md)). For another IC the export is attached as a document, with the pages
that say how it is read, and the draft lists what it read in `mapping.gauge_settings`:

- one entry per slot of the DUT configuration that the export and the documents settle: the slot (`COV trip`,
  `OCD recovery delay`, ...), the value in the unit of the contract (V, A with a discharge current negative, degC,
  and s for a delay), the name of the parameter in the export, its value as the export writes it, how the one
  becomes the other, and the line and page it comes from;
- a slot the documents do not settle is left out and named in `open_questions`: a scale the attached pages do not
  give, a value that needs a fact of the board (a sense resistor), a protection with one threshold per temperature
  range or direction where the one slot needs a choice. A note of the requester can give the fact or make the
  choice;
- the adapter itself takes none of the numbers: no drafted file holds one, and the entries are checked for their
  form only (a known slot, its unit, a finite number, no negative delay, the sign of a current trip). Whether a
  value is the one of the export is what the person who approves compares, row by row.

After the approval the entries can be used: `adapter-settings <work dir> --reqset <set.yaml>` writes the DUT
configuration (`dut_params_gauge.json`, the `--dut-params` of the runs), and page ③ shows the part "Settings of
another gauge IC" with "Use these settings as the DUT configuration". Code does that
step, not a model (`bms_core.gauge_gg.drafted_settings`): it puts the approved values into their slots, turns
seconds into ticks, keeps the value derived from the requirement set for a slot without an entry, says which
settings contradict themselves, and lists the slots that differ from the requirement set before any run. Before
the approval nothing uses the entries. Without an export, the thresholds and delays are entered in the table "DUT
configuration" of page ③ by hand.

## Checking an answer

An answer is checked before any of it is written to disk: its form (a JSON schema), relative paths that end in `.c`
or `.h` and are not names of firmware files, ASCII only, no `#pragma`, no call or system header that reaches
outside the program (files, processes, the network, the console, real time), no e-mail address and no absolute
path, no status register of a register front without the part `virtual_gauge`, and the entries of
`mapping.gauge_settings` in their form (each slot once, in its unit, a finite number, no negative delay, the trip
threshold of a current protection with the sign of its direction). An answer that is refused, or that does not
build under the platform flags (`/W4 /WX /TC`, the contract header forced in), goes back to the model with the
reason, at most three times by default. The form asks a model for three lists also when they are empty
(`platform_parts`, `mapping.gauge_registers`, `mapping.gauge_settings`); a draft that was stored without them, and
a prepared answer of a test, are accepted as they are.

## Where the draft is made

| backend | what it is | needs |
|---|---|---|
| `cli` | the `claude` command line tool that is installed and logged in on this PC, run without a terminal | the tool and its login; no API key. The usage is that of the logged-in account (a subscription) |
| `api` | the Claude API through the `anthropic` package | `py -3.12 -m pip install --user anthropic` (the standalone bundle holds the package) and an API key in `ANTHROPIC_API_KEY`. The requests are billed to that key by the token |

Both take a PDF as its pages (below).

The `cli` backend is meant for the owner of the PC on their own account. The documentation of the Claude Agent SDK,
as read on 2026-11-16, says that a product offered to others does not offer claude.ai login or its rate limits to
its users without prior approval and uses API keys instead; the `api` backend is the one for that case. The `cli`
backend gives the tool no tools, no saved session and none of the user's customisations, runs it in an empty
temporary folder and does not hand on an API key of the environment. It waits at most 30 minutes for one answer
(15 until 2026-11-18; a request with 54 pages of a reference manual took 8 minutes).

What reaches Anthropic is the request text: the rules, the two contract headers, the example adapter
`dut/adapters/v1_to_v2.c`, every `.c` and `.h` file of the firmware folder (at most 200 files and 800 kB; a
larger folder is refused as a whole, never cut short), the text of the attached documents and the notes of the
requester when there are any. The `cli` backend also sends what that tool adds to every
request of its own: the working folder (the empty temporary one), the platform and the account it is logged in
with.

The request also holds what a build said: the end of the build log of the firmware alone, and of a draft that did
not build. A compiler names the files it compiled by their full paths. Since 2026-11-18 these go in without the
folders of this PC: the firmware folder, the work folder of the adapter, the platform, the temporary folder and
the home folder of the user are written as `<firmware>`, `<work>`, `<platform>`, `<temp>` and `<home>`, and a log
tail that was cut begins with a whole line. Before that the paths were sent as the compiler printed them.

## Without MSVC: clang builds, and a PDF that the model reads itself (2026-11-23)

The standalone build ([`standalone.md`](standalone.md)) has no MSVC and no package that reads PDFs. Two additions let
the adapter draft work there. The full installation does what it did: both are chosen by name.

**The compiler of an adapter's builds.** `adapter-draft --toolchain clang` (and page ② of an app that builds with
clang, `BMS_SILS_TOOLCHAIN=clang`) makes every build of the adapter with the clang of llvm-mingw
(`bms_core/dut_build_clang.py`) in place of MSVC: the firmware alone, each draft, the approval, a refresh of the
platform parts and a build with the data flash of a gauge. The record keeps `"toolchain": "clang"`; the record of a
draft that is built with MSVC has the keys it had. The compiler belongs to the draft: an adapter is approved and
built again with the compiler it was drafted with, and page ② says so when the app builds with the other one. Rule 7
of the request names the compiler. For clang it says that the build makes the warnings errors that MSVC reports too,
and it asks for code that MSVC compiles as well, because the closed loop of another PC may compile the same files
with it.

What was checked: the fourteen drafts that models wrote for MSVC between 2026-11-16 and 2026-11-22 (eight of them
approved by a person) were built with clang from their recorded files, without a model and without an approval. 14
of 14 build as they are, and the Tier A logs of the 174 generated M50T scenarios and 100,000 ticks of boundary inputs
equal those of their MSVC DLLs bit for bit, 14 of 14.

Two new drafts were then asked for with clang builds, on 2026-11-23 through the `cli` backend (`claude-opus-5-5`,
effort high). Nobody approved either.

- The test firmware `tests/fixtures/team_fw/broken_hal`: it includes a vendor header, and its own static variable is
  the one that builder 1.1.0 refused. The firmware alone does not build, and the first attempt built with clang: a
  stand-in for the header and a tick counter behind it, two files, 67 s for a request of 77 kB.
- The RTOS example firmware of 2026-11-22 (19 files: STM32 HAL, FreeRTOS behind CMSIS-RTOS2, a BQ76952 monitor), with
  the documents and notes of its first draft, the manual as text: the first attempt built with clang after 15
  minutes (a request of 296 kB, 112,000 output tokens): seven files, 47 kB, with stand-ins for the HAL and the RTOS,
  a register front and the virtual gauge as a platform part.

MSVC builds the files of both drafts as they are, and for both the Tier A logs and 100,000 ticks of boundary inputs
of the clang DLL and the MSVC DLL are equal bit for bit. So a model follows rule 7 as it is worded for clang, and
neither draft held what MSVC alone refuses. Two drafts are no proof for every draft: what the clang build does not
check stays unchecked (below).

**What the two compilers accept.** The clang build is not the MSVC build. Until builder 1.2.0 it made every warning of
`-Wall -Wextra` an error and so refused firmware that MSVC builds. The test fixture `broken_hal` showed it: its own
file has a static variable that is set and never read, and an adapter may not change a firmware file, so such
firmware could get no adapter. Since 1.2.0 a warning of clang is an error only where MSVC refuses the same construct
(`WARNING_ERRORS` of `bms_core/dut_build_clang.py`, measured on 217 small constructs,
`tests/fixtures/compiler_parity/cases.json`, which `tools/regression/compiler_parity.py` measures again).
[`standalone.md`](standalone.md) lists what is left: two constructs that only clang refuses, both of them text that
only MSVC knows, and 36 that only MSVC refuses, for which clang has no warning that would not also refuse code MSVC
takes. A draft that is built with clang is therefore not checked for
a narrowing conversion without a cast or for an unused local. Rule 7 asks the model for both, and the MSVC build of
another PC would refuse them.

**A PDF as its pages.** `--pdf-as pages` sends the chosen pages of a PDF as a PDF instead of as text. Page ② does so
by itself where no reader of PDFs is installed, as in the standalone build, and offers a tick box where both ways
are open. The pages are cut out with pypdf (`py -3.12 -m pip install --user pypdf`; BSD-3-Clause), nothing of them
is read on the PC, and the model reads them itself, every page as an image with its text: a table, or a bit field
drawn as a figure, reaches the model as it is printed. Both backends take such a PDF, as a document block in front
of the text. The request text names the PDF and says which page of the original each of its pages is. The record
keeps its name, pages, size and SHA-256 with the kind `pdf_pages`, and `<work>/documents/` holds the PDF as it went.

- At most 150 pages and 30 MB of PDFs in one request; through the `cli` backend at most 7 MB (below). A protected PDF
  is refused. The whole file goes when no page is chosen.
- The cost: 1,500 to 3,000 tokens of text and at most 1,568 of image are counted for a page (the documentation of
  the Claude API, read on 2026-11-23), more than the text of the same pages costs. Page ② and `adapter-draft` say
  the range before anything is sent. With the `api` backend the key pays for them; with the `cli` backend they count
  against the usage of the logged-in account.
- The `cli` backend (since the evening of 2026-11-23) hands the PDFs to the `claude` tool as document blocks of one
  user message, in the tool's stream-json input (`--input-format stream-json --output-format stream-json
  --verbose`), still without any tool for the model. The documentation of the tool describes image blocks for this
  input and says nothing about documents (read 2026-11-23; version 2.1.330 of the tool takes them). The backend
  therefore checks what came back: a tool that does not take the message ends with an error, and an answer for
  which the tool counted fewer input tokens than the pages alone need (1,000 a page) is refused, because a draft
  made without the pages would name registers from memory. The PDFs go through the standard input of the tool,
  whose documentation names a cap of 10 MB for piped input: the backend takes at most 7 MB of PDFs with one request
  (a PDF of 8.6 MB went through in a probe).
- Checked without a model: the page selections of the two drafts with real manuals (61 of the 207 pages of the
  BQ76952 manual, 121 of the 153 pages of the ISL94202 data sheet), cut by the platform with pypdf 7.1.1. Every page
  of the PDF that would go has the text and the size of the chosen page of the original, 61 of 61 and 121 of 121,
  and none has the text of the page after it; the files are 1.1 MB and 1.5 MB.
- Checked with a model, through the `cli` backend on the logged-in account (2026-11-23, `claude-opus-5-5`):
  - a made-up register map of three pages, pages 2-3 sent: the answer quotes the codes printed on the two pages and
    names them as pages 2 and 3 of the original;
  - the first BQ76952 draft of 2026-11-18 again, with the same firmware, notes and 49 pages of the manual, this time
    as PDF pages and built with clang. The first attempt built after 7.6 minutes (176,000 input tokens where the
    request with the text of the pages had taken 100,000; about 57,500 output tokens in both). MSVC builds the
    same files, and the two DLLs are equal bit for bit on the Tier A scenarios and the boundary inputs. Its
    register table and that of the draft of 2026-11-18, which a person had approved, name 21 registers each: 20
    are the same register at the same address with the same kind and access, the status registers have every bit
    both name at the same position, and each draft has one subcommand the other leaves out (EXIT_CFGUPDATE,
    SHUTDOWN). One bit answers differently: PF_EN of Manufacturing Status follows the setting of the gauge in one
    draft and reads 0 in the other, and each mapping says so. Nobody approved the new draft.
- The request of the `api` backend was made with the real `anthropic` package (2.12.0) against a stand-in for the
  API on 127.0.0.1: it got the PDF as a document block in front of the text, and its streamed answer became the
  draft. The smoke check of the bundle drafts an adapter that way ([`standalone.md`](standalone.md)).
- **Not checked: a request to the real Claude API with a key.** This PC has no API key, and such a request is
  billed by the token. What the model makes of pages it reads itself was seen through the `cli` backend only.

## Use

On page ② of the app, with "team firmware" chosen, the page has four numbered parts (since 2026-11-24). Each part
stands behind a fold (since 2026-12-02): its head is the dark bar with the number and the name of the part, and at
the right of the bar one line says where the part stands (the structure that is chosen, how many library functions
were sorted, how many fields of the form are filled, whether there is a draft, an approval or a build). A click on
the bar folds the part away or opens it again; a part that is done can be folded, so that the page shows what is
still to do. The parts start open, and a part stays as it was left for the session, also after a look at another
page. Folded or open, everything in a part is there and counts as before.

1. **Structure**: one of "Gauge IC + Host MCU" (the IC measures, protects and switches the FETs; the MCU reads it and
   sends commands) and "AFE + Host MCU" (the IC measures; the MCU protects and switches the FETs). Nothing is chosen
   at first, and a draft can be asked for without a choice.
2. **Host MCU**: attach the firmware (a folder or a zip). The page then names the vendor library from the headers the
   copy does not hold, says when the firmware runs (one call of the contract entry per tick of the requirement set;
   what `main()` calls before and inside its loop) and lists the library functions the firmware calls, sorted by
   their names into bus read, bus write, pin write, pin read, time, delay, SPI transfer, analog read, event, no
   effect and not sorted. A function no rule placed can be sorted by hand.
3. **IC**: with a structure chosen, a short form: the bus address of the IC, where the firmware reads the state of
   the CHG and of the DSG FET, which command turns every FET off and what the IC does after it, and which of the six
   protections the IC runs by itself (all six for a gauge IC, none for an AFE, until the person says otherwise). An
   AFE also gets the two fields of how the firmware switches the FETs. The cells in series are those of page ① and
   are not asked again. Below the form: the free notes as before, the documents of the IC, and, once a draft is
   there, the registers and settings it read.

   Part 3 goes to a draft by a language model only: its form, its notes and its documents are lines and files of
   that request. The draft from the platform's tables reads nothing of it, because the virtual gauge of the platform
   answers the firmware's own bus calls as they are. For a copy the tables take (a table for its vendor headers, a
   start-up and a loop, and a row for every library function it calls) the part therefore starts folded, its head
   says "for a draft by a language model only", and its first line says why (since 2026-12-02). It stays open when a
   field of its form is filled already, and with an AFE chosen as the structure it is as it was: the tables have no
   part for an AFE. The grey text of an empty field is an example of an answer, not a value read from the firmware.
4. **Check and build**: the tab "Host MCU adapter" (it comes first for a copy that will not build as it is: a vendor
   header, or no entry of the contract): choose where the draft is made, tick the consent, press "Draft an adapter",
   read the mapping, the stand-ins, the lines to read first and the drafted files, write your name and press
   "Approve and build with the adapter". The run page then names the adapter. The tabs "Build as it is" and "Copied
   files" are there as before.

   The draft runs beside the page. While it runs, the tab shows the step it is in, in the words of the command line
   (the files of the copy are got ready, the firmware alone is built, attempt k of n asks the model, the firmware is
   built with the draft, an attempt was not accepted, with the reason), the time since the start and since the step
   began, and the steps before. It shows no percentage: how long the model takes is not known beforehand. The other
   pages can be used meanwhile, and the tab shows the draft again when you come back. No second draft of the same
   copy can be started while one runs, and the runs of a build approved before are blocked from the moment the new
   draft starts, because it empties the folder the closed loop compiles from. A draft that has started cannot be
   stopped from the page.

What parts 2 and 3 are, and what they are not (`bms_core/adapter_intake.py`):

- The table of part 2 is a scan by name of the copied sources, made without a language model: the names that are
  called inside a function body and that the copy does not define, a prototype not counted, a name in a comment or a
  string not counted. It reads no vendor header and compiles nothing. A row can be wrong, and a name it cannot place
  is listed as not sorted, never guessed. "No effect" holds set-up, clocks, power modes, watchdogs, USB and LIN
  functions. CAN and UART functions are "Bus (CAN, serial)": the platform parts `sim_can` and `sim_serial` take them
  (since 2026-11-28; before, they were "No effect" with "CAN is not modelled"). The draft does not use the table: the
  model reads the sources itself.
- The answers of part 3 reach the draft only as notes of the requester (rule 13): one line "name: value" per filled
  field, in front of what the person typed below the form. The page shows these lines before anything is sent, and
  the adapter record keeps them. An empty field asks nothing. For example:

  ```
  structure: Gauge IC + Host MCU (the IC measures, protects and switches the FETs; the MCU reads it and sends commands)
  cells in series: 4
  bus address of the IC: 0x0B
  CHG FET state is read from: command 0x54, bit 2
  command that turns every FET off: 0x0010 written to command 0x00
  protections done by the IC: COV, CUV, OCC, OCD, OT, UT
  protections done by the firmware: none
  library function BSP_Board_Rev: no effect
  ```

- A note lifts no rule, and neither does a line of the form. No adapter is made from these answers without a model
  yet: the draft is still written by the model and approved by a person, exactly as before.

From the command line:

```
py -3.12 -P -m bms_core adapter-draft <firmware folder> --send-sources [--backend cli|api] [--work <dir>]
                                      [--notes "TEXT" | --notes-file <file>] [--doc <file>[#pages] ...]
                                      [--pdf-as text|pages] [--toolchain msvc|clang]
py -3.12 -P -m bms_core adapter-approve <work dir> --by "<name>"
py -3.12 -P -m bms_core adapter-settings <work dir> --reqset <set.yaml>     (a draft that read a settings export)
py -3.12 -P -m bms_core suite <scenarios> --reqset <set.yaml> --dut-params dut/dut_params_v2.json --dll <work dir>/build/bms_dut_v2.dll
py -3.12 -P -m bms_core run-b <scenario> --reqset <set.yaml> --dut-desc <work dir>/build/descriptor.json --adapter batch
```

`adapter-draft` ends with 0 when a draft built, 3 when none did and 2 when it could not start (no consent, no
backend, a folder that cannot be sent). `run`, `suite`, `long-run`, `run-b` and `suite-b` print a note for a DUT
that runs behind a drafted adapter.

Compiler flags and sources saved as UTF-8. Firmware saved as UTF-8 needs `/utf-8` on a Windows with another code
page (949 for Korean): the compiler otherwise reports C4819 for every file with a character outside ASCII, a
comment in Korean for example, and the platform flags turn that into an error.

- Since 2026-11-17 the flags are chosen from the files (`bms_core.dut_build.utf8_source_flags`): when every `.c`
  and `.h` file of the folder is UTF-8 and at least one holds a character outside ASCII, every build of the
  adapter uses `/O2 /fp:precise /utf-8`. `adapter-draft` prints that line, and page ② shows the flags under the
  descriptor of the copy; the same holds there for a copy that builds without an adapter. A folder of ASCII files
  keeps the builder's defaults, and so does a folder with a file in another encoding (a file saved in code page
  949 is not UTF-8, and `/utf-8` would be an error for it).
- `--flags "..."` on the command line sets the flags by hand, in place of the builder's default optimisation flags
  and of this choice. The platform flags `/W4 /WX /TC` always apply.
- The record keeps the flags, the approval builds with them, and the descriptor for closed-loop runs names them
  (`flags`): the pre-flight of the closed loop builds the sources on the host with these flags
  (`bms_core.tier_b.descriptor_flags`). Before 2026-11-17 that pre-flight built with the default flags and refused
  firmware that Tier A ran. The job and the harness do not get the flags: the build of the harness inside Simulink
  has its own compiler settings, and whether it takes a given UTF-8 file shows in the run.

## The work folder

```
<work>/adapter/               the drafted files of the last attempt
<work>/documents/             the text of the attached documents as it was sent, one file each; a PDF that went as
                              its pages lies here as that PDF
<work>/attempt_01.json ...    every answer of the model with what the check and the build said
<work>/plain_build/           the build of the firmware alone
<work>/draft_build/           the build of the last attempt (a draft: not for judging)
<work>/build/                 the approved build: the DLL, its build record, a copy of the adapter record and
                              descriptor.json for closed-loop runs
<work>/gauge_flash/<12>/      a data flash file of the virtual gauge, written by adapter-gauge from a gauge export
<work>/build_gauge_<12>/      the approved adapter built with that file: what build/ holds, with a record that
                              names the data flash, and gauge_flash.json
<work>/adapter_record.json    backend, model, hashes of the firmware and the drafted files, the notes of the
                              requester, the attached documents (names, pages, sizes, hashes), the mapping, the
                              lines to read first, the attempts and the approval
```

The record next to a DLL counts only when it names the SHA-256 of that DLL.

`descriptor.json` holds absolute paths, and one of them is not a path of the work folder: the last include folder is
`dut/interface` of the working copy of the platform that took the approval (the contract header). When that working
copy is removed or moved, for example a git worktree that is deleted after its branch was merged, a closed-loop run
with the descriptor ends INCONCLUSIVE with DUT_MISSING_SOURCE ("DUT file not found: .../dut/interface (include
folder)"), although nothing of what was approved changed. Since 2026-11-27

```
py -3.12 -P -m bms_core adapter-descriptor <work dir>
```

writes the descriptor again with the folder of the platform that runs the command
(`bms_core.adapter_ai.write_descriptor_of_today`). It approves nothing, builds nothing and asks no model: it reads the
approval as a new session of the app does and refuses when a firmware file, a drafted file, a platform part or the
DLL is not the one of the approval, and when the contract header of this platform is not, byte for byte, the one the
approved build was compiled with (the SHA-256 in `build_record.json`). The record, the DLL and the approval stay what
they were. A build with the data flash of a gauge export (`build_gauge_<12>/`) has its own descriptor; `adapter-gauge`
writes it with that build.

What showed it (2026-11-27): six adapters approved on 2026-11-16 and 2026-11-18 named a working copy that was removed
on 2026-11-22. Two of them (TI BQ76952 behind TI MSPM0 DriverLib, a made-up gauge behind the Infineon HAL) were run on
the eleven generated closed-loop scenarios with a descriptor written this way: the verdicts of the platform's own
example, scenario by scenario (8 PASS, 3 INCONCLUSIVE by design of the scenario, no FAIL).

## What was checked on 2026-11-16

With the `cli` backend and real calls of the model, on the two fixtures of `tests/fixtures/team_fw` that do not
build on their own:

| fixture | what it lacks | draft | then |
|---|---|---|---|
| `broken_noentry` | the step function is named `TeamBms_ProtectionStep` | built on the first answer (41 s): one C file that defines the entry and passes every argument on | Tier A suite of 174 scenarios: 167 PASS, 7 INCONCLUSIVE, 0 FAIL, the counts of the reference firmware |
| `broken_hal` | includes `stm32f4xx_hal.h`, calls `HAL_GetTick()` | built on the first answer (62 s): a stand-in header, a tick counter and the reset entry | closed-loop run `SCN-CL-OCC-STEP-01`: PASS; the harness compiled the adapter files and called the reset entry |

The tests (`tests/python/test_adapter_ai.py`, `tests/python/test_app_adapter.py`) call no model: they use canned
answers and test the two backends up to the process and the client they would call.

With the platform part `virtual_gauge` (second half of 2026-11-16):

- `tests/python/test_adapter_platform_parts.py`, no model: a host application written by the test (it reads
  SafetyStatus over a vendor I2C call, compares no measured value itself and switches both FETs off through the
  gauge while it reports a temperature fault) with a prepared adapter that names the part. The firmware alone does
  not build; with the adapter and the part it builds, and the Tier A suite of 174 scenarios judges it without a
  FAIL. (The gauge opens one FET only for a temperature fault; switching both off is the host's part, which is why
  the test application has that policy.)
- A real host firmware project, with a real call of the model through the `cli` backend: 17 application files of
  an STM32G0 application that reads a TI gauge over I2C and talks CAN (kept outside this repository; sources saved
  as UTF-8, so `--flags "/O2 /fp:precise /utf-8"`). Without the part (first half of the day) the draft built on the
  second answer, with a gauge stand-in of its own whose safety status always read 0. With the part the draft built
  on the first answer (540 s): the firmware's own gauge driver stays in the build, every transfer at the gauge's
  address reaches the virtual gauge with SMBus PEC framing, and the adapter answers no command itself. The draft is
  not approved and has not been run. Its open questions say what a run would show: this firmware keeps both FETs
  off until a command arrives over CAN or a charger voltage appears, and the contract has no input for either; and
  it reads several registers through block access that the virtual gauge does not offer yet.

## What was checked on 2026-11-18 (documents and a register front)

Without a model (`tests/python/test_adapter_documents.py`, `tests/python/test_app_adapter_documents.py`): an
invented gauge IC with another bus address, 16-bit registers in other units, a status word with its own bit
positions and a register that holds a FET off; its "data sheet" as a text file; a host application for it that
uses the I2C calls of another vendor library (`cyhal_i2c_master_mem_read` / `_write`) than the other adapter
tests; and a prepared answer with the register front of that IC on top of the virtual gauge.

- Reading documents: text in three encodings, the chosen pages of a PDF, and every refusal with its sentence.
- The request: the documents after the firmware and before the notes, and the request of a draft without
  documents as it was. No folder of this PC in the request, also not in what a build said.
- The run: the firmware behind the front, Tier A suite of 174 scenarios, no FAIL (the counts of the platform's own
  gauge example). The same front with two status bits moved: FAIL in scenarios of the temperature requirements
  only, and nothing of the platform notices the wrong table.
- Page ②: the uploader, the field for the pages of a PDF, the consent that names the documents and asks again
  for another set, the documents and the register table with the draft.

With real calls of the model through the `cli` backend (`claude-opus-5-5`), firmware and work folders kept
outside this repository:

| firmware | document | draft |
|---|---|---|
| a host application for the invented IC of the tests, with the `cyhal` I2C calls (2 files) | its invented data sheet, a text file of 1.5 kB that no model can know from memory | built on the first answer (226 s): a stand-in `cyhal.h`, the register front and the entry. The 6 rows of `gauge_registers` are the 6 registers of the data sheet, with its bit positions and scales. Compared with the data sheet row by row when the check was made: no difference |
| a host application for a 3-cell pack with a TI BQ76952 monitor and protector, with the I2C controller calls of the MSPM0 DriverLib (`DL_I2C_fillControllerTXFIFO`, `DL_I2C_startControllerTransfer`, ...; 7 files, written for this check) | the technical reference manual of that IC, SLUUBY2B (207 pages), pages 13-16, 29-36, 53-54, 73-75 and 91-122: 148 kB of text | built on the first answer (468 s, a request of 225 kB): a stand-in for the SysConfig header with a simulated I2C controller, the register front (direct commands and the subcommand protocol on 0x3E / 0x3F with the transfer buffer) and the entry; `main.c` left out. 21 rows in `gauge_registers`, each with the table of the manual it follows. Compared with the text of the manual when the check was made (command codes, bit positions, units, the FET control subcommands and their latch): the rows the firmware uses agree with it; the row of the checksum 0x60, which the firmware does not read, takes one of two readings that a sentence of the manual allows |

Both drafts were approved by the team lead the same evening, and then run with the DUT configuration of the
requirement set:

| draft | Tier A, the suite of 174 scenarios | closed loop, `SCN-CL-OT-RAMP-01` (MATLAB R2026a, `matlab -batch`) |
|---|---|---|
| the invented IC, firmware with the `cyhal` calls | 167 PASS, 7 INCONCLUSIVE, 0 FAIL | PASS with every check (108 s) |
| the BQ76952, firmware with the MSPM0 DriverLib calls | 167 PASS, 7 INCONCLUSIVE, 0 FAIL | PASS with every check (95 s) |

These are the counts of the reference firmware. The checks of the closed-loop run are the trip in time, both
enables off while the over-temperature holds, the fault mask, the cut-off of the current in the plant, and the
trace against the reference. In both drafts the firmware read every trip through the status registers of its own
IC and held both FETs off while a temperature protection was active: through the FET register of the invented
IC, and through the subcommand ALL_FETS_OFF of the BQ76952, after it had set [FET_EN] with the toggle subcommand
in its first period. The harness inside Simulink compiled each drafted register front with its firmware and the
copy of the virtual gauge.

What the record of the BQ76952 draft says about its front holds in these runs: it sets both direction bits of a
temperature protection (the contract has one channel for both directions), keeps [FET_EN] clear until the
firmware toggles it, and reads 0 for every bit the virtual gauge has no state for (a second level, the
short-circuit protection); the model listed them under `open_questions`, with the remark that the manual pages it
was given do not hold the default scale of two units.

Only the manual of an IC of the manufacturer whose family the virtual gauge models could be fetched by a script
for this check; the sites of two other manufacturers did not answer one. A document of another manufacturer goes
the same way once a person has saved it: the request reads text, not a brand.

The settings of the IC (the same evening). Without a model, in the same two test files: the entries of a prepared
answer are checked for their form; approved entries become the configuration by code, seconds as ticks;
`adapter-settings` and page ③ refuse them before the approval; and with settings that differ from the requirement
set in one slot (COV trips at 4.25 V where the set asks for 4.2 V) the Tier A suite fails scenarios of that
requirement and of no other. With real calls of the model, the same two firmware folders:

| firmware | documents | what the draft read |
|---|---|---|
| the host application for the invented IC | its data sheet and an invented export of the settings: 17 lines `NAME = value`, the units in one comment line | built on the first answer (230 s). 18 of 24 slots, each the value prepared for the tests. The six recovery delays are left out, because the export has none; the open questions ask whether a delay of the export is the trip delay only, and whether the release of the discharge protection is a discharge current |
| the host application for the BQ76952 | the pages of the manual as before and pages 179-190, the protection settings (181 kB of text in all); a hand-written export in the layout of a data memory export with the default values of the manual; a note of the requester: the sense resistor is 1 mOhm | built on the first answer (579 s, a request of 262 kB). 22 of 24 slots. Worked out by hand from the manual when the check was made, all 22 agree: COV 86 x 50.6 mV = 4.3516 V, its recovery by the hysteresis at 4.2504 V, its delay 6.6 ms + 74 x 3.3 ms = 250.8 ms, OCC 2 x 2 mV over 1 mOhm = 4 A, OCD -8 A, the recovery delays from the one recovery time. The trip and the recovery threshold of OT are left out: the export has one pair for charge (55 / 50 degC) and one for discharge (60 / 55 degC), and no note makes the choice. The recovery threshold of OCD, +0.2 A in the export, is listed as it is, with an open question, because the comment of the contract header expects it at or below 0 |

One more call for the invented IC, made while the answer form held the two lists of rule 14 as optional, left both
out, although its own assumptions named `mapping.gauge_settings`. The form now asks for both lists (empty when
there is nothing to list), in front of the assumptions and the open questions; the call in the table above is the
repeated one. What is stored and what a test prepares may still lack the lists.

The draft of the first row was approved by the team lead and run:

- with the DUT configuration of the requirement set, the Tier A suite gave 167 PASS, 7 INCONCLUSIVE, 0 FAIL;
- `adapter-settings` wrote the configuration from the approved entries: 18 slots from the draft, 6 from the
  requirement set, slot by slot the configuration that the tests prepare. One slot differs from the requirement
  set: COV trips at 4.25 V where the set asks for 4.2 V;
- with that configuration the suite gave 147 PASS, 20 FAIL, 7 INCONCLUSIVE. Every FAIL is a scenario of
  REQ-COV-TRIP-01 with a missed trip at 4.2 V: the runs judge the firmware with the settings of its gauge against
  the requirement set, and fail where the two differ.

The draft of the second row was approved by the team lead and run as well:

- with the DUT configuration of the requirement set, the Tier A suite gave 167 PASS, 7 INCONCLUSIVE, 0 FAIL;
- `adapter-settings` wrote the configuration from the approved entries: 22 slots from the draft, 2 from the
  requirement set, all 22 unlike the requirement set, four trip delays rounded to ticks (250.8 ms to 3 ticks, 19.8 ms
  and 9.9 ms to 1 tick);
- with that configuration the suite gave 174 FAIL, and none of them is a judgement of a protection. Two of the
  approved entries are values that the configuration check of the virtual gauge does not take: the recovery
  threshold of OCC is -0.2 A and that of OCD is +0.2 A, because this IC releases an over-current protection on a
  current in the other direction. The virtual gauge answered every tick with the fail-safe. With one of the two
  slots at 0 the answer stays the fail-safe; with both at 0 the first ticks are ordinary ones.

The two entries are a faithful reading of the export, and the draft had listed the value of OCD under its open
questions. What was missing is the word of the platform before the run: `adapter-settings` and page ③ named a
recovery threshold on the wrong side of its trip threshold and nothing else. They now say it
([`gauge_settings.md`](gauge_settings.md), "What it tells before a run").

On the same evening the team lead decided that the virtual gauge takes such a recovery threshold, as the IC does:
a tripped OCC is released by a discharge current, a tripped OCD by a charge current. The shipped gauge example,
built with the changed gauge and run with these two thresholds in the settings of the demo pack, gives 127 PASS,
40 FAIL and 7 INCONCLUSIVE in the Tier A suite, every FAIL a missed recovery of OCC or OCD against the requirement
set. The four approved adapters of this check build with the copy of the gauge that their drafts were built with,
so they answer as before; their notes now say that the platform has changed the gauge since. To build with it, an
adapter was drafted again that night; since 2026-11-19 `adapter-refresh-parts` takes the parts of today without a
model, and the adapter is approved again.

The draft for the BQ76952 with its settings was therefore asked for again, with the same firmware, documents and
notes. It built on the first answer with the changed gauge (a call before it ended without an answer, when the
network connection of the PC dropped): 20 register rows, the registers of the earlier draft and two more
subcommands that switch a FET off, and the same 22 settings, slot by slot and value by value. The team lead
approved it the same night:

- with the DUT configuration of the requirement set, the Tier A suite gives 167 PASS, 7 INCONCLUSIVE, 0 FAIL;
- `adapter-settings` names no inconsistent setting and says of the two recovery thresholds that the virtual gauge
  takes them;
- with the configuration from its settings the suite gives 32 PASS, 135 FAIL, 7 INCONCLUSIVE, and no tick with a
  valid input is a fail-safe. The defaults of the manual are now judged against the requirement set of the demo
  pack, from which they differ in 22 slots: early and missed trips and missed, early and late recoveries, in the
  scenarios of all six protections. The twelve scenarios of the fail-safe requirement give the 11 PASS and the
  one INCONCLUSIVE of the reference.

The register rows of this draft were compared with the rows of the approved earlier draft, not again with the
manual.

## What was checked on 2026-11-19 (a monitor of another manufacturer)

A third IC and a fourth MCU library, chosen because a public data sheet could be fetched by a script: the Renesas
ISL94202, a stand-alone monitor and protector for 3 to 8 cells (I2C; its protections and its FET drive are inside
the IC, as in the BQ76952), and a host application for a Renesas RA MCU with the I2C master calls of the FSP
(`R_IIC_MASTER_Write`, `R_IIC_MASTER_Read`; a transfer ends with a call of the firmware's callback). The firmware
(7 files, outside the repository) was written for this check from the data sheet FN8889 Rev.3.00: it reads the
status, the three cell voltages on the cell inputs 1, 2 and 8, the pack current and the thermistor voltage, and it
takes the FET control of the monitor (µCFET) and holds both FETs off while any temperature bit is set.

| request | what the draft holds |
|---|---|
| the firmware; pages 13-20, 32-122 and 129-150 of the data sheet (332 kB of text); a hand-written settings sample with the factory defaults of the register list (25 fields); four notes (the cells on the inputs 1, 2 and 8, the default configuration, a 1 mOhm sense resistor, the thermistor circuit of Figure 39) | built on the first answer (594 s, a request of 408 kB): a stand-in for the FSP whose transfers end at once with the firmware's own callback, a register front at the 7-bit address 0x28, and the entry. 15 register rows, each equal to the register list that was made from the data sheet before the call (address, bit positions, scale); three of them were checked again against the text that was sent. While the host holds µCFET, the charge and the discharge permission are the pin of the virtual gauge AND the bit the host wrote. The monitor gives a temperature as a thermistor voltage only; the front turns the temperature of the contract into that voltage by Table 70 of the data sheet. 15 of 24 settings, each equal to the value computed from the data sheet: COV 4.2503 / 4.1495 V and 1 s, CUV 2.6995 / 2.9996 V and 1 s, OCC 8 A and 0.16 s, OCD -32 A and 0.16 s, OT 55 / 50 degC, UT -10 / 5 degC. Left out, each with its reason under `open_questions`: the recovery of the over-current protections (the IC releases them when the charger or the load is gone, not at a current), the recovery delay of CUV, and the delays of the temperature protections (the IC has no setting for them) |

Its copies of the platform parts are the virtual gauge of today, recovery on a current in the other direction
included. A person approved it the same night (`adapter-approve`), and it was run:

| run | result |
|---|---|
| Tier A, the suite of 174 scenarios, the DUT configuration of the requirement set | 167 PASS, 7 INCONCLUSIVE, 0 FAIL: the counts of the reference firmware |
| `adapter-settings` | 15 slots from the approved entries, 9 from the requirement set; 13 slots differ from the set (COV 4.2503 / 4.1495 V, CUV 2.6995 / 2.9996 V, OCC 8 A, OCD -32 A, UT -10 / 5 degC, the delays of 1 s and 0.16 s); none is inconsistent, none recovers on a current in the other direction |
| Tier A with that configuration | 58 PASS, 109 FAIL, 7 INCONCLUSIVE; no tick with a valid input is a fail-safe. The FAILs are early and missed trips and missed recoveries in the scenarios of COV, CUV, OCC, OCD and UT, whose settings differ from the set. The thresholds of OT equal those of the set, and 25 of the 26 scenarios of that requirement pass; the one FAIL is the combination of OT with OCD, whose trip differs |
| closed loop, `SCN-CL-OT-RAMP-01` (MATLAB R2026a, `matlab -batch`, 164 s) | PASS with every check: the trip in time, both enables off while the over-temperature holds, the fault mask, the cut-off of the current in the plant, the trace against the reference. The harness inside Simulink compiled the drafted register front, the stand-in of the FSP with its callbacks and the firmware |

## Adapters from the platform's tables (2026-11-27)

For firmware on a vendor library the platform has a table for, the draft is written on this PC without a model: the
same firmware always gets the same bytes, nothing is sent and no consent is asked, and a draft with its build and
its probes takes about half a minute. The draft is checked, built, recorded and approved like a draft of a model
(the backend "rules" of `draft_adapter`; its record says so: `RULES_NOTE`, `consent.given` false, one attempt).
Firmware the tables do not cover keeps the way of a model. The plan of 2026-11-27 decided this, after the lead
compared 21 approved adapters: each draft of a model had its own bus framing, pin table and clock.

What the draft holds, and where it comes from:

- **Stand-ins of the vendor library** (`bms_core/adapter_rules.py`): the platform tables
  `dut/adapter_tables/stm32_hal.yaml` (STM32Cube HAL), `cyhal.yaml` (Infineon cyhal, ModusToolbox) and, since
  2026-12-01, `mspm0_driverlib.yaml` (TI MSPM0 DriverLib) hold the
  platform's own minimal declarations, written from the public APIs, and one row per vendor function. A row says
  what its stand-in does in a small vocabulary: `constant` (a fixed result and fixed members of an argument),
  `translate` (`pin_write`, `pin_read`, `pin_toggle`, `pin_config`, `bus_read`, `bus_write`, `tick_ms`, and since
  2026-11-28 the `can_*` and `serial_*` operations of the section "CAN and serial ports": the arguments go to a
  platform part) and `callback` (`call`, `pin_edges`, `timer_start`, `timer_stop`: the firmware's own function is
  called back). An expression of a row may name the function's parameters, the names
  of its table, the words of C and the constants of `sim_mcu`, nothing else (`check_row`): no row can read a
  measurement, a threshold or a delay. The draft gets `sil_sdk.h` (the declarations and prototypes the firmware
  uses), one stand-in for every vendor header the firmware includes, `sil_glue.h` and `sil_stubs.c`.
- **The main file, split** (`bms_core/adapter_split.py`): `sil_main.c` is a copy of the firmware's main file in
  which `main` (or `hal_entry`) is its start-up (`SilFw_Start`) and one pass of its endless loop
  (`SilFw_LoopOnce`), cut along the syntax tree of the bundled clang. A `continue` of the loop ends the pass, a
  `return` of `main` and every other endless loop without an exit (an error handler) halt the MCU
  (`SimMcu_Halt`), locals before the loop become static, and `SilFw_ResetStatics` gives the variables of the main
  file their first values at every start of the MCU. A `break` of the loop, a `goto`, a loop through a macro and an
  `#if` that crosses a cut are refused. The main file itself stays out of the build, as before.
- **The entry of the contract** (`bms_core/adapter_board.py`): `sil_entry.c`, from the *board logic* of page 2, the
  facts of the board no file of the firmware holds. One slot a line, for example
  `MCU_Power_off := MCU.PWR_HOLD = Low`, `MCU_Wake := rise(Cmd.BUTTON) OR rise(Cmd.CHARGER_PRESENT)`,
  `MCU.SHUTDN := NOT Cmd.BUTTON`, `FAULT_RESET := restart`, `SHUTDOWN_REQUEST := call AppShutdown_Request()`,
  `CHARGER := Cmd.CHARGER_PRESENT`. Signals are `Cmd.<command>`, `GaugeIC.<state>` and `MCU.<pin>` (a pin name of
  the firmware's headers, or a pin as the table writes one); operators `AND`, `OR`, `NOT`, `= Low`, `= High`,
  `rise()`, `fall()`. Every name is checked and every line turned into C; no other C is taken from the page.
- **Platform parts**: `virtual_gauge` (the gauge IC: protections, FET pins, registers), `sim_mcu` (pins, the
  time of the MCU, timers, pin edges, a halt) and `gauge_smbus` (the bytes of the bus to the gauge, with a log of
  the commands and a tap of the last read of SafetyStatus and, since 2026-11-28, of the measurement registers);
  since 2026-11-28 `sim_can` and `sim_serial` for firmware that uses a CAN controller or sends on a serial port;
  since 2026-12-01 `sim_i2c` for firmware whose I2C calls are the steps of a transfer.

One call of `bms_dut_step_v2` is one control period: the commands of the period and the charger; a latched supply
that MCU_Wake gives back; the virtual gauge; a supply that is a level (without MCU_Wake: NOT MCU_Power_off); after a
reset of the MCU its start-up, else its time moved on by the period (with the callbacks of its timers); the input
pins, the pin edges and the call of a command; one pass of the loop; the outputs; at the end, the loss of a latched
supply. The FET permissions are the FET pins of the virtual gauge. The fault mask is SafetyStatus as the firmware
itself last read it over the bus while the MCU runs (a refused read gives -1 with every channel and INVALID), and the
trip states of the gauge while the MCU does not run or has not read it since its start.

**What the tables lack** is shown before any draft. The scan of `bms_core/adapter_surface.py` lists every function,
type, constant and struct member the firmware uses from its vendor library; a name without a row is red on page 2.
The person can fill it with a row of the team table of this PC (`runs/ui/adapter_rows/<sdk>.yaml`, outside git),
with a review mark: `right`, `unsure` or `wrong` (a row marked `wrong` is not used). Until every name has a row the
draft stays with the model.

**Probes before the approval.** After a draft from the tables built, it is built once more with probes and run in a
child process (`python -m bms_core.adapter_rules probe`): every row with a probe in its table calls its stand-in with
fixed arguments and checks the platform part; a short run of the contract checks that the start-up ends without a
halt, that both FETs come on and that an over-current pulse switches the discharge FET off; and the bus log names
every command the firmware sent that the virtual gauge did not answer, with the line of the firmware that defines
it. The record keeps this as `probes`; page 2 and `adapter-draft` show it. It is information for the person who
approves, not a verdict.

**Use.** Page 2, tab "Host MCU adapter": the simulation slots fill as the copy is attached, the board logic is typed
slot by slot, and "Draft with the platform rules (no model)" makes the draft. On the command line:

```
python -m bms_core adapter-draft <folder> --backend rules --board board.txt --cells 4 --charger-v 16.8 [--toolchain clang]
python -m bms_core adapter-approve <work folder> --by <name>
```

**What was checked on 2026-11-27.**

- Tests with firmware made up for them (`tests/python/test_adapter_rules.py`, `test_adapter_split.py`,
  `test_adapter_board.py`, `test_adapter_rules_backend.py`, `test_adapter_sim_parts.py`, `test_app_adapter_slots.py`):
  an STM32 HAL and a cyhal application are scanned, their stand-ins written and built with MSVC and with clang, and
  pins, edges, timers and the gauge do what the rows say; main files are split and run pass by pass, with ten cases
  the split refuses; a whole adapter is stepped through the contract (start-up, time, fault mask from the firmware's
  own read, shutdown call, loss of the supply, wake, key edge, restart); a draft goes through `draft_adapter` and the
  command line and is approved; two drafts of the same inputs are the same bytes; page 2 fills its slots, checks the
  board logic, drafts without consent and keeps a row of the team for a red name.
- The single-pack pair of 2026-11-24 (the same application on an ST STM32G0 and an Infineon PSoC 4, each with a TI
  BQ41Z50 gauge; firmware of the lead, kept outside the repository): with the board logic of the notes the model
  drafts were asked with, both drafts from the tables built at the first attempt with MSVC (about 33 s with the
  probes; about 22 s with clang), and every probe passed. Compared with the approved model adapter of the ST version
  on the same inputs, bit for bit, the outputs that the checks read (the return value, both FET permissions, the
  fault mask, the trip states and the delay counters) were the same for both drafts from the tables in all 174
  generated Tier A scenarios (19,559 ticks), in four sequences with commands from outside the pack and in 100,000
  ticks at and around the thresholds. The telemetry differs, which no check reads: the entry from the tables gives
  the supply hold only, the model adapters read voltages and the state of charge from a structure of the firmware
  (as of that day; since 2026-11-28 the entry gives what the firmware read from the gauge, section "The values the
  firmware has").
  The bus log of both names the commands the firmware sends and the virtual gauge does not answer (0x0E, 0x17, 0x4F,
  0x77 and six blocks of 0x44), as for the model adapters.
- After a person approved both drafts, the runs of the platform on the approved builds, under the conditions of
  2026-11-24 (4S4P, 25 degC, FETs off at the start, the response rule of the low-voltage shutdown), gave scenario by
  scenario the verdicts of the approved model adapters: the Tier A suite of 174 scenarios 109 PASS, 57 FAIL and 8
  INCONCLUSIVE for both versions (the FAILs are places where the policy of the firmware differs from the requirement
  set, as on 2026-11-24); the closed loop of `SCN-SP-CL-LOWBAT-SHUTDOWN-01` with the Python engine PASS with the same
  nine checks, its `signals.csv` and `plant.csv` byte for byte those of the model adapters; and the eleven
  closed-loop scenarios of the FET cut-off matrix 8 PASS and 3 INCONCLUSIVE (by design), each the verdict of the
  model adapter of the same version.

### CAN and serial ports (2026-11-28)

Firmware that talks to a system controller over CAN, or reports on a serial port, now gets its draft from the tables
too (plan of 2026-11-28: CAN and a minimal serial port, the frames logged and shown before the approval, the run
record and the contract unchanged). Before, the tables had no CAN or UART row and such firmware kept the way of a
model.

**Two platform parts** (`dut/parts/`, also open to a draft of a model through rule 11 of the request):

| part | what it is |
|---|---|
| `sim_can` | up to 4 CAN controllers; each with the transmit buffers and the depths of its two receive FIFOs that the stand-in of the vendor's set-up gives, the global rule of each kind of identifier (FIFO 0, FIFO 1 or reject; remote frames rejected or not), 32 filters of each kind (range, dual or mask; the first that matches decides), the notifications of a new frame in FIFO 0 or 1 and of sent buffers, and a log. A frame waits in its buffer until the bus moves on (`SimCan_BusTick`): with an acknowledge every waiting frame is sent and logged, without one none is and the last error is ACK. A stand-in may instead put a frame into a transmit buffer it chooses (`SimCan_SendAt`, the dedicated buffers of an M_CAN, refused while that buffer waits): such frames go out in the order of arbitration (the lower identifier first, a standard frame before an extended one with the same base, a data frame before a remote one), and `SimCan_TxPending` gives the mask of the waiting buffers; a controller takes frames one way at a time (2026-12-01). The frames of the board go through the filters into a FIFO (`SimCan_Deliver`); a frame for a full FIFO is dropped and counted. The events reach the firmware's callbacks through a handler of the adapter, run as firmware code. Error counters and bus-off are not modelled |
| `sim_serial` | up to 8 serial ports, by a key the stand-in chooses (the USART instance of an STM32, the transmit pin of cyhal): per port the writes, the bytes, the time of the last write and its last 32 bytes. Nothing is received |

The log of `sim_can` keeps, per controller, direction (sent by the firmware, or sent by the board) and identifier,
the frames, the first and the last time, the shortest and the longest gap, the bytes of the last frame, and for the
board's frames those rejected by the filters and those dropped; at most 64 identifiers, and per controller the
periods in which frames waited without an acknowledge. A reset of the MCU clears the controllers, not the log.

**Rows of the tables.**

- STM32Cube HAL, FDCAN (`HAL_FDCAN_Init`, `DeInit`, `ConfigGlobalFilter`, `ConfigFilter`, `ConfigInterruptLines`,
  `ActivateNotification`, `DeactivateNotification`, `Start`, `Stop`, `AddMessageToTxFifoQ`, `GetTxFifoFreeLevel`,
  `GetRxFifoFillLevel`, `GetRxMessage`, `GetProtocolStatus`): for the STM32G0 and the STM32G4, whose FDCAN has a
  message RAM of fixed layout (3 transmit buffers, 2 receive FIFOs of 3 frames). The rows were written from the HAL
  of the STM32G0 (STM32Cube FW_G0 V1.6.3); the STM32G4 was compared with it the same day (FW_G4 V1.6.0): the 200
  definitions, the structures and the functions of `stm32g4xx_hal_fdcan.h`, the 92 bit positions of the FDCAN
  registers in the device header and the message RAM of `stm32g4xx_hal_fdcan.c` are those of the STM32G0, only the
  address of the message RAM differs. The `FDCAN3` of the STM32G47x and G48x is the third controller of `sim_can`. A
  row now has the key `headers` (patterns of the vendor header the firmware includes); for firmware of another
  family the names stay red with the reason. The
  declarations keep the fields and types of the HAL (`uint32_t Identifier` among them: the firmware's own files
  build without `/WX`). The section `can_events` of the table says which callbacks of the firmware an event calls
  (`HAL_FDCAN_RxFifo0Callback`, `RxFifo1Callback`, `TxBufferCompleteCallback`); the transmit callback comes only for
  the buffers the firmware switched on in `BufferIndexes`, as on the MCU, and a callback the firmware does not define
  is not called.
- STM32Cube HAL, UART: `HAL_UART_Transmit` sends to the port of its instance (`sim_serial`); `HAL_UART_Init`,
  `DeInit` and `HAL_HalfDuplex_Init` succeed; `HAL_UART_Receive` times out; `HAL_UART_Receive_IT` and `_DMA` succeed
  and never complete. Sending with `_IT` or `_DMA` needs a completion callback and has no row.
- Infineon cyhal, UART: `cyhal_uart_init` (the transmit pin is the port's key), `set_baud` (the rate asked for is
  the rate given), `write` and `putc` send, `read` gives 0 bytes, `getc` times out, `free`.
- Infineon PDL, CAN FD (2026-12-01; rows of the table `cyhal` with `headers: ['^cy_pdl\.h$']`, written from the
  source of mtb-pdl-cat2 2.23.0, `cy_canfd.c`): channel 0 of `CANFD0` is controller 0 of `sim_can`, with classic
  frames of at most 8 bytes. `Cy_CANFD_Init` and `Cy_CANFD_IrqHandler` are bundles, done by the helper `pdl_canfd`
  of the table as the PDL does them: the init keeps the callbacks in the context, sets up the transmit buffers, the
  depths of the FIFOs, the global rule and the filters, enables the receive interrupts and the transmission
  interrupt of every used buffer and starts the controller; the handler takes one cause per call (every frame of
  FIFO 0 to the receive callback, else of FIFO 1, else a completed transmission to the transmit callback). An event
  of `sim_can` sets its flag in the stand-in of IR (a completed transmission only for a buffer whose bit of TXBTIE
  is set) and, while a flag of IR is enabled in IE, calls the handler the firmware registered for interrupt line 0
  (`Cy_SysInt_Init`) and switched on (`NVIC_EnableIRQ`). The registers the firmware reaches by name (IE, IR,
  `CANFD_TXBTIE`) are fields of the stand-in `CANFD_Type`; `Cy_CANFD_SetInterruptMask`, `GetInterruptMask` and
  `ClearInterrupt` set and read them. `Cy_CANFD_UpdateAndTransmitMsgBuffer` puts the frame into the buffer the
  firmware chooses and is refused while that buffer waits, `Cy_CANFD_GetTxBufferStatus` says PENDING while it waits
  (else IDLE: a transmission that occurred is not told apart), `Cy_CANFD_GetLastError` gives the last error code in
  the place of the PSR (0, 3 for ACK, 7 once read). Dedicated receive buffers and a filter to one, the bit timing,
  error counters, bus-off and the error callback are not modelled; no error flag is ever set.
- The operations of the vocabulary: `can_init`, `can_filter_global`, `can_filter`, `can_notify_on`,
  `can_notify_off`, `can_start`, `can_stop`, `can_send`, `can_tx_free`, `can_tx_pending`, `can_rx_level`,
  `can_receive`, `can_status`, `can_call`, `serial_write`, `serial_put`. Since 2026-12-01 `can_send` takes a
  `buffer` (the transmit buffer the firmware chooses), `can_status` may give a value (`returns`) instead of a
  status, `can_tx_pending` gives the mask of the waiting buffers (`sil_pending`), and `can_call` is a `call` of a
  helper of the table that drives a CAN controller (the draft then holds `sim_can`); a `call` or `can_call` may
  return what its helper gave (`sil_result`), and one of a function that returns a value must say what it returns.
  A row may name its slot of page 2 (`slot`) when it is not the slot of its operation. A row still only moves arguments; the calls of `SimCan_` and `SimSerial_` are written
  by the platform (`FORBIDDEN_WORDS`), and a draft without CAN or serial rows is byte for byte what it was before.
- Page 2 has five more slots of the MCU library: `Virtual_can_config`, `Virtual_can_send`, `Virtual_can_receive`,
  `Virtual_can_event` and `Virtual_serial_write`, one row each with the firmware's functions in it, where it calls
  them and what the slot does ("not used by this firmware" when it has none).
- The entry of `can_events` also says how the firmware names the controllers (`controllers: '^FDCAN([1-3])$'`, the
  group counting them from 1, or from `count_from`: `CANFD0` of the PDL is controller 0). Page 2 names the
  controllers of the CAN lines and of the frames with it; nothing that is built uses it. A call of `can_events` may
  be a helper of the table (`SilCy_CanEvent` of the PDL); page 2 lists only functions of the firmware there.

**The frames of the board** are lines of the board logic. One frame a line, with an identifier, 1 to 8 bytes (each
0 to 255, or a condition that gives 0 or 1) and when it is sent:

```
CAN.RX 0x030 every 100 ms while Cmd.HEARTBEAT := chg, dsg, 0, 0, 0, 0, 0, 0
CAN.RX 0x031 on rise(Cmd.FAULT_RESET) := 1
CAN2.RX 0x18FF50E5 extended every 1000 ms := 0x10, 0
CAN_ACK := Cmd.HEARTBEAT
CAN_Power_off := MCU.BUCK_IN = Low
```

`CAN.RX` goes to the first controller the firmware sets up, `CAN2.RX` to the second; `extended` marks a 29-bit
identifier. The period is a multiple of the control period (a frame of the board goes at most once a period).
`CAN_ACK` says whether another node acknowledges the firmware's frames (empty: always), `CAN_Power_off` whether the
transceiver has no supply (empty: never). Every name is checked as in the other slots; a board with CAN lines needs
firmware with a CAN controller.

On page 2 the CAN part of the board logic shows for firmware with a CAN row of the tables (the sample the lead
approved on 2026-11-28): the controllers the firmware names, with the place, a box for the CAN lines, and `CAN_ACK`
and `CAN_Power_off`. A line is checked as it is typed, with the reason of the platform (for example "every 50 ms: a
frame of the board goes at most once per control period, so its period is a multiple of 100 ms"), and the line
"Checked:" names every CAN line with its controller, its bytes and when it goes. Firmware without a CAN row does not
get this part.

**One period with CAN.** After the start-up of the MCU (or its time moved on), the input pins, the pin edges and the
call of a command, the entry reads `CAN_ACK`, `CAN_Power_off` and the conditions of the CAN lines; then the bus of
every controller moves on (frames out while acknowledged and supplied), the frames of the board that are due are
delivered (while supplied), the events reach the firmware's callbacks, and the loop makes its pass. While the MCU has
no supply the conditions are still read, so that `rise` and `fall` keep their memory.

**Probes before the approval.** The system probe of 140 periods (14 s) adds `probes.frames` to the record: the
frames of every identifier (sent by the firmware, or sent by the board with those rejected and dropped), the serial
ports, and notes that are information, not verdicts: frames of the board that were dropped or rejected, a controller
the firmware started and sent nothing on, periods in which frames waited without an acknowledge. `adapter-draft`
prints them, and page 2 shows them under the probes: one row per controller and identifier (the bus, who sent it,
the frames, the gaps, the last bytes), the board's lines first and then the firmware's by their number of frames,
six rows and the others folded; then the serial ports and the notes.

**What was checked on 2026-11-28.**

- Tests with firmware made up for them (`tests/python/test_adapter_sim_bus.py`, `test_adapter_can_serial.py`): the
  two parts built with MSVC and with clang; the FDCAN rows only for the STM32G0 and the STM32G4; no row calls a part
  itself; CAN lines that are taken and that are refused, with the reason; an STM32G0 application that lets current
  flow only while a host sends 0x123 with byte 0 = 1 at least once a second, drafted from the tables with MSVC and
  with clang, approved by the test and stepped through the contract: no FET without the host, both FETs on within
  three periods of the frame, both off again after the second the firmware waits; a UART application of the HAL and
  one of cyhal whose bytes are in the log; the command line prints the frames and the note of a bus without an
  acknowledge. Added the same day with the decision on the screen: the same application as an STM32G4 one on
  `FDCAN3` (the same rows, the third controller, its frames in the probe), the names of the controllers, and page 2
  with it in Streamlit's AppTest (`test_app_adapter_slots.py`: the rows of the bus slots, a CAN line refused and then
  taken, the draft and the table of its frames; firmware without CAN gets the slots empty and no CAN part).
- Four firmware projects outside the repository, drafted from the tables at the first attempt with MSVC and
  compared, before any approval, with the approved model adapter of the same firmware on the same inputs, bit for
  bit (the outputs the checks read):
  - the firmware of the lead (STM32G0B1 with FDCAN1 and a BQ41Z50; it sends 18 identifiers and lets current flow
    only on the command frame 0x030 of the system controller), with the board logic of the notes its model adapter
    was asked with and the three CAN lines above: 25 rows (9 of FDCAN), 15 probes passed, both FETs on from 3 s, 140
    frames 0x030 delivered, no note. The same outputs in all 174 Tier A scenarios and in four sequences with commands
    from outside; in 100,000 ticks at and around the thresholds the same FETs, trip states and counters, and in 5
    ticks another return value and fault mask, all with both FETs off and every channel tripped. The rule of the
    fault mask differs there: the entry from the tables gives what the firmware last read over the bus, the model
    adapter the state of the gauge in a period the firmware does not read it.
  - the single-pack version of that firmware (the same frames sent, nothing received but a fan frame): the same
    outputs in all 174 scenarios, the four sequences and the 100,000 ticks.
  - the vendor example of 2026-11-23 on the STM32 HAL (USART2) and on cyhal (PSoC 6; one row of the team for
    `cyhal_syspm_sleep`, marked unsure): 7 probes passed each, 1,807 bytes in 139 writes on each port with the same
    last 32 bytes, and the same outputs in all 174 scenarios, the four sequences and the 100,000 ticks.
  - The telemetry and the report differ in every one of them, which no check reads.
- The lead approved the four drafts the same day, and the official runs followed (Python engine, platform
  `e883457`), each against a run of the approved model adapter of the same firmware under the same conditions:
  - Tier A, all 174 scenarios with the verdict of the model adapter in each of the four: the firmware of the lead
    72 PASS / 95 FAIL / 7 INCONCLUSIVE, its single-pack version 109 / 57 / 8, the vendor example 167 / 0 / 7 on
    each MCU. The FAILs are those of the firmware; its model adapter has them in the same scenarios.
  - Every closed loop (REGEN, CHARGER and SHUTDOWN of the firmware of the lead, LOWBAT of the single-pack version,
    OT of each vendor example) with the same verdict and the same checks, and with `signals.csv` and `plant.csv`
    equal byte for byte to those of the model adapter.

### I2C step by step, and TI MSPM0 DriverLib (2026-12-01)

Firmware on TI DriverLib for the MSPM0 gets its draft from the tables (stage 3 of the plan of 2026-11-30). DriverLib
does in several calls what the HAL of ST does in one: a read of the gauge is "put the command into the transmit
FIFO, start a write of one byte without STOP, wait, start a read with a repeated START, take the bytes", and a
frame is "write it into the element of the put index, then ask for that element". The platform takes such steps
with one controller per bus, whatever the vendor:

| part | what it is |
|---|---|
| `sim_i2c` (new) | up to 4 I2C controllers byte by byte: a transmit FIFO of the depth the stand-in gives, phases with or without START and STOP, the received bytes, a status (busy, the bus held, not acknowledged at the address or at a byte). A phase ends the moment it has its bytes: a write reaches `GaugeSmbus_Write`, one command byte without STOP is kept for the read after a repeated START (`GaugeSmbus_Read`), a STOP alone releases the bus. A write longer than the FIFO waits busy for the bytes the firmware puts while it runs |
| `sim_can` (added) | the steps of an M_CAN: `SimCan_Stage` and `SimCan_Commit` (a frame written into the element of the put index of the transmit FIFO, then asked for: the frames go out in the order they were asked for), `SimCan_Peek` and `SimCan_Ack` (the oldest frame of a receive FIFO read without taking it out, then acknowledged up to a slot), the put and get indexes, and the flags of what happened since they were cleared (a frame in FIFO 0 or 1, a frame that went out with its buffers), whatever the notifications. The functions of before are unchanged |

The vocabulary of the tables gained `i2c_put`, `i2c_start`, `i2c_get`, `i2c_rx_level`, `i2c_status`, `i2c_flush`
and `can_stage`, `can_commit`, `can_peek`, `can_ack`, `can_flags`, `can_flags_clear`; `can_tx_free` and
`can_rx_level` may set the members of a status (`sets`, with `sil_put` and `sil_get`), `pin_read` gives the mask of
the pins read that are high (`sil_levels`), and a row of a function that returns nothing needs no result. An entry
of `pin_events` or `can_events` may name a call `before` of a helper of the table: it runs first for every event
(the flag of the pin, the lines of the module) and gives 0 when the MCU would call nothing. `timer_start` may name
a `handler` of the firmware (an interrupt vector such as `SysTick_Handler`) in place of a trampoline; a function
the firmware names through a macro of its headers counts as defined (SysConfig: `#define MCAN0_INST_IRQHandler
CANFD0_IRQHandler`). A table may read a whole number from a macro of the firmware's files (`defines`, here
`CPUCLK_FREQ`): the stand-ins see it as `SIL_DEFINE_<name>`, and without it they take the default of the table and
the draft says so. The scan of the firmware takes an unknown name that begins a declaration (`Name var;`) for a
type, so that a local of a type such as `DL_MCAN_TxBufElement` is not a red name.

The table `mspm0_driverlib` was written from the public API of MSPM0 SDK 2.11.00.07 and checked against its
DriverLib sources (`dl_i2c.c`, `dl_mcan.c`) and the device header of the MSPM0G350x. Its rows: the GPIO of ports
A and B (`setPins`, `clearPins`, `togglePins`, `readPins`, `enableOutput`; the polarity of a pin, its interrupt
and its flag, `DL_GPIO_getPendingInterrupt` and `DL_Interrupt_getPendingGroup` for the vector `GROUP1_IRQHandler`);
the I2C controller (FIFOs of 8 bytes); the MCAN as SysConfig sets it up (the message RAM and the global filter take
effect when the module leaves its initialization mode; `DL_MCAN_getOpMode` and `DL_MCAN_isMemInitDone` answer at
once, so the waits of the generated set-up end); the SysTick of a millisecond at the CPU clock of the firmware;
the clock, power and pin set-up functions without effect. `ti_msp_dl_config.c` stays in the firmware's build.
The stand-ins of the headers SysConfig includes are deeper than two folders (`ti/devices/msp/msp.h`,
`ti/driverlib/m0p/dl_core.h`): a drafted header may be, when the firmware includes it by that path.
Not modelled: dedicated transmit buffers (the controller does not start with them), filter elements, dedicated
receive buffers, the bit timing, the error flags and counters, a phase without START that goes on with bytes, and
a device on the bus other than the gauge.

### The frame table (2026-11-28)

Firmware that gets measured values of the pack in CAN frames (from a current sensor, a measuring board) or that opens
a contactor or cuts its own supply through another node over CAN gets that from the board logic too (plan of
2026-11-28; the lead decided: values of this pack only, firmware with a gauge IC only, CAN only, DBC files later). The
board translates between bits and values; what the firmware decides with them stays the firmware's: a measured value
never stands in a condition, and a field compares nothing.

**Values in the frames of the board.** A `CAN.RX` line with `byte` or `bytes` after the identifier is a field of the
frame that the line with `every` or `on` sends; that line gives 0 in the bytes of its fields:

```
CAN.RX 0x100 every 100 ms while Cmd.HEARTBEAT := 0, 0, 0, 0, 0
CAN.RX 0x100 bytes 0-1 little signed := Pack.Current_A * 100
CAN.RX 0x100 byte 2 := Pack.Temperature_C + 40
CAN.RX 0x100 byte 3 bits 0-3 := counter
CAN.RX 0x100 byte 4 := crc8 0x1D init 0xFF xor 0xFF
```

| part | what it is |
|---|---|
| place | `byte n`, `bytes n-m little` or `big` (2 to 4 bytes; little: byte n is the least significant), `byte n bit k`, `byte n bits k-l`; `signed` for two's complement |
| measured value | `Pack.Current_A` (+ while charging), `Pack.MaxCell_V`, `Pack.MinCell_V`, `Pack.Voltage_V` (the stack as the virtual gauge gives it: cell 1 the highest, cell 2 the lowest, the others their mean), `Pack.Temperature_C`: the inputs of the contract in this period, with at most one factor (`* k`, `/ k`) and one offset (`+ c`, `- c`), rounded to the nearest integer (halves away from 0) and kept in the range of the field |
| other values | a number; a condition (0 or 1); `counter` (one more in every frame the board sends of that line, from 0 at the power-on); a checksum of the other bytes of the frame, written last: `sum8`, `xor8`, `crc8 <polynomial> [init x] [xor y]` (most significant bit first, not reflected) |

A frame is not sent in a period in which one of its measured values is not a finite number: the board makes up no
value, and the probe counts such periods. A factor of 0 is not taken.

**Frames of the firmware.** `CAN.TX <id> [extended] byte n bit k`, or `byte n = v` and `byte n bits k-l = v`, reads
the last frame of that identifier the firmware sent on the bus, from the log of `sim_can` (`CAN2.TX`: the second
controller): 0 before the first frame, then held until the next. There is no time-out: the platform adds no protection
of another node. Such a signal stands in any condition:

```
CHG_SWITCH := CAN.TX 0x200 byte 0 bit 0
DSG_SWITCH := CAN.TX 0x200 byte 0 bit 1
MCU_Power_off := CAN.TX 0x201 byte 0 = 0xA5 OR MCU.PWR_HOLD = Low
```

`CHG_SWITCH` and `DSG_SWITCH` are switches in series with the FETs of the virtual gauge (a contactor, a relay, a FET
that another node or a pin drives): a FET permission is that of the gauge AND its switch. A switch can open a path,
never close one the gauge opened; the trip states and the fault mask stay those of the gauge. A frame the firmware
queues in one period goes out at the bus tick of the next: a switch follows one period after the firmware queued it,
the supply two (the supply is decided before the bus moves in a period).

A board without these lines gets the entry it got before, byte for byte (20 boards with and without CAN and serial
lines compared with the code of `fc353ae`), and `sim_can` is unchanged. The entry still names no contract input in a
comparison: `review_items` finds only its NULL check.

**Page 2.** For firmware with CAN rows the board logic has a frame table under its CAN part (the sample the lead
approved on 2026-11-28): one row per value the platform can carry and per thing a frame of the firmware can do on the
board (the charge switch, the discharge switch, and the cut of the MCU supply, which goes OR with `MCU_Power_off` of
the slots); the frames of the values with their length, when they are sent, the counter and the checksum.

- A scan of the frames (`adapter_split.frame_scan`) reads the syntax tree of the .c files that call a send or receive
  function of the table, with the stand-in headers: the identifiers the firmware compares or sets, the bytes it
  assembles or fills (order, sign, factor and offset from the code) and the variables. A function the bytes are handed
  to is read one call deep; so is a function that gets the header and the bytes of a received frame together (its
  comparisons split the frames), and a send function that takes the identifier and the bytes as parameters is read
  at its callers (one call up). An identifier the firmware computes while it runs stays unknown. A variable whose name
  says what it is (current, a cell voltage, temperature; dsg, chg, power) fills its row, with the factor of a unit in
  the name (mA, cA, mV); the cells say "scan" and the place.
- "Ask a language model for the blanks" sends, after a consent that names it, the blank rows, the frames found and the
  lines of the firmware around them (and the functions a received frame is checked with) to the claude command line
  tool of this PC (`adapter_rules.frames_request`, `FRAMES_SCHEMA`). Its cells go into blank cells only and are marked
  "model"; an answer at a place the board language does not take is left out with the reason (`frames_answer`).
- A row counts only when its Use is ticked; its lines join the other lines of the board logic and are checked with
  them.

**Probes before the approval.** The system probe adds to `probes.frames`, through functions of the entry that only the
probe build exports: per field of a measured value the frames that carried it, the lowest and the highest value (raw and
in its unit) and how often it was kept in range; per frame of the board the periods it was held back; per signal how
often it was 1 and whether its frame came; per switch the periods it was closed. Notes: a field kept in range, a frame
held back, a frame of the firmware never sent, a switch never closed. `adapter-draft` prints them, and page 2 shows
them under the frames of the probe.

**What was checked on 2026-11-28** (`tests/python/test_adapter_frames.py`, `test_app_adapter_slots.py`; made-up
firmware): an STM32G0 application with a gauge that hears a CAN current sensor (frame 0x100: the current in 10 mA, the
temperature, a 4-bit counter and a CRC-8 SAE J1850 that it checks), closes a contactor node over CAN and asks a power
node to cut its supply, drafted from the tables with MSVC and with clang.

- The probe: the sensor frame carried -40 to 0 A in its 140 frames, the switches were closed in 139 of 140 periods,
  and the power frame the firmware never sent has a note.
- At -60 A the firmware's own limit (-50 A for three frames) opens the discharge path one period after its third
  frame; at -40 A its path stays closed and the virtual gauge cuts after its five periods; the power frame takes the
  supply two periods after the command.
- With a wrong checksum the firmware never takes the sensor; with a counter that stands still it takes the first frame
  and lets go after its 500 ms.
- The scan finds the frames of that firmware and of three others: identifiers in cases and in an if/else if, a value
  in big-endian order, an extended frame, a helper one call deep (read) and one two calls deep (not read), a send
  function that takes the identifier (read at its callers), a handler that gets the header and the bytes; the bytes
  of an I2C word are no frame.
- Page 2 in AppTest: the cells from the scan, a refused cell, the lines of the rows in use, a draft and its probe, and
  a model (replaced) that fills only the blanks, with an answer at a place no frame has left out.
- The firmware of the lead and its single-pack version (outside the repository, read only): the scan reads their CAN
  file in 0.3 s and finds the command frame 0x30 (byte 0 → `chg`, byte 1 → `dsg`, the layout of the CAN line its
  draft has), the fan frame, and the 18 identifiers they send (those of the probe; one identifier computed while the
  firmware runs stays unknown). It fills no row: these firmware projects get no measured value over CAN and drive no
  node with a frame, so their rows stay empty, as they should.
- The six drafts from the tables of 2026-11-27 and 2026-11-28, drafted again with this code, have the same drafted
  files and part copies, byte for byte.

### The values the firmware has (telemetry, 2026-11-28)

The contract has an optional entry with which a DUT hands the platform the values its firmware works with
(`bms_dut_telemetry_v2`, `dut/interface/bms_dut_v2_telemetry.h`): eight values that are logged next to the judged
signals and drawn as "the firmware has" in the plots and the Run page. No check reads them. Until 2026-11-28 the entry
of a draft from the tables filled one of them, the supply of the MCU, so a run with such an adapter showed no firmware
value. A model draft fills them from a structure of the firmware, which takes the names of that firmware.

**Where the values come from.** Firmware of a pack with a gauge IC has what it read from that IC, and every read goes
through the bus part of the platform. So the part keeps what the firmware last read (`dut/parts/gauge_smbus`, its tap),
and the entry gives that back in the units of the contract. No name of the firmware is used, nothing is typed on
page 2, and no model is asked:

| Value of the telemetry | Register of the gauge the firmware reads | What is taken |
|---|---|---|
| highest and lowest cell voltage [V] | DAStatus1 `0x71`, directly or through ManufacturerBlockAccess `0x44` | the highest and the lowest of the cell voltages of the cells the pack has (page 1), mV |
| pack current [A] | Current `0x0A` | the signed word, mA, + charge |
| temperature [degC] | Temperature `0x08`, or DAStatus2 `0x72` (directly or through `0x44`) | the word, or the cell temperature of the block, 0.1 K: whichever the firmware asked for last |
| state of charge [%] | RelativeStateOfCharge `0x0D` | the word |
| supply hold | (the board) | 1 while the MCU has its supply |
| status word, spare | (the firmware's own) | not filled |

**When a value has none.** A register the firmware has not read since its last start has no value. A register whose
last read was refused has none either: a lost bus, a gauge that answers nothing in that period, and for a block
through `0x44` a selection that was refused. A read that takes fewer bytes than the value needs gives none (two cells
of DAStatus1 for a pack of four). While the MCU has no supply, and while it stands in a halt (the endless loop of an
error handler), nothing has a value but the supply. A value the firmware reads only now and then stays the one it read
last, as it does in the firmware.

**The tap of the bus part.** `GaugeSmbus_TapWord` gives the last read of a word command, `GaugeSmbus_TapBlock` that of
DAStatus1 or DAStatus2 with the data bytes the firmware took, each as read, refused or none since `GaugeSmbus_TapClear`
(the start of the MCU), with a number that counts the reads so that the later of two is known. The tap changes
nothing on the bus, and the entry only reads it: the outputs of the contract and the firmware are the same with and
without a call of the telemetry entry.

**Before the approval.** The probe of a draft calls the entry after every period of its run of the contract and
keeps, in `probes.telemetry`, for each value the periods in which the firmware had it, the first of them, its range
and the range of the pack, and how often the firmware read each register. Notes (information, no verdict) name a
value whose register the firmware never read, a value that never came although it asked, and a value that was
missing in some periods. `adapter-draft` prints them, and the mapping of the draft has a row for the telemetry.
Page 2 says it in one line under the probes, "Firmware values in a run" with a `✓` or a `–` for the cell voltages,
the current, the temperature and the state of charge, and keeps the registers, the reads and the ranges behind a
fold: few words on the page on purpose (the sample the lead approved on 2026-11-28).

**What does not change.** The outputs the checks read are the same as before. An adapter that was approved before
keeps its approval and runs as it did, without these values: its copies of the bus part and its entry are the ones
that were approved. A new draft has them.

**What was checked on 2026-11-28.**

- `tests/python/test_adapter_sim_parts.py`: the tap of the part with MSVC and with clang (words, the two blocks
  directly and through `0x44`, the bytes the firmware took, the number of the read, a refused read, a refused
  selection on a lost bus while the block selected before is left alone).
- `tests/python/test_adapter_telemetry.py`, with firmware made up for it that keeps what it reads in variables of its
  own and hands them to the test: in every period the telemetry equals the firmware's own values exactly, and the
  pack's within the step of the register; a value read every fourth pass stays what the firmware keeps; a current of
  -40 A reads -32.768 A, the end of the register. On a lost bus, in a halt and without a supply nothing has a value,
  and the values come back with the bus, a restart and the wake. A firmware that reads two cells directly for a pack
  of two; the temperature from the word and the block in turn, where the one asked for last counts. Three runs of
  one sequence with trips, a shutdown and a wake, with no call, one call and three calls of the entry after every
  period: the same outputs and the same passes of the firmware. A draft from the tables with its mapping, its probe
  and its notes, and the command line.
- Page 2 in AppTest (`tests/python/test_app_adapter_slots.py`: the line and the rows behind the fold for the firmware
  that reads two cells and the temperature) and in the running app with both made-up firmware projects (Edge
  headless, a separate port; the pictures are kept outside the repository).
- The six drafts from the tables of 2026-11-27 and 2026-11-28 (the firmware of the lead and its single-pack
  versions, the two vendor examples; outside the repository, nothing approved), drafted again: in each of them only
  `sil_entry.c` and the copy of `gauge_smbus` differ from the approved draft. The outputs the checks read are those
  of the approved draft, bit for bit, in the 174 generated Tier A scenarios, in four sequences with commands and in
  100,000 ticks at and around the thresholds. In its probe each of the six has all five values: 3.7 V for the cells,
  the current from -32.768 A (the end of the register, for the pulse of -40 A) to 0 A, 25.05 degC and 47 %.
- Against the model adapters of the same firmware, which read the firmware's own variables, over the 19,559 ticks
  of those scenarios: where both have a value, the highest cell voltage, the current and the state of charge are
  equal in every tick for four of the five pairs, and within 5e-7 V and 2e-6 A for the fifth, whose model adapter
  converts with other arithmetic; the temperature is within 2.3e-5 degC. The lowest cell voltage differs in 3 ticks
  of one scenario with an input of 0 V: the tap gives the 0 V the firmware read, the model adapter the firmware's
  own lowest value, which leaves a cell at 0 out (the first limit of this section's values, below). Where a read
  failed, a model adapter goes on giving the value the firmware keeps (46 to 220 ticks), and the tap gives none.

## Limits

- The two fixtures are one-file firmware. A project with several drivers, a main loop instead of a step function
  and state spread over modules has been drafted for and built once (above), not approved and not run.
- The virtual gauge acknowledges seven words, six blocks and three commands of ManufacturerAccess (the list
  above; until 2026-11-17 it was three words, three blocks and the manual FET control). Firmware that depends on
  other registers gets failed transfers for them; widening the gauge is platform work, not adapter work.
- The gauge is a model with stated simplifications (`sim/virtual_gauge.h`): cells 3 and 4 are the mean of the
  highest and the lowest cell, the charging algorithm, ChargingStatus and BatteryStatus are not modelled, the
  permanent failures are SUV, SOV and the manual one, and the gauge shuts itself down by command only. No draft
  of a model has been built or run against the widened gauge yet.
- A register front (rule 14) is a translation that a model wrote from a document. The platform checks its form,
  that it builds, and that a status register has the platform's gauge behind it. It cannot check an address, a bit
  position or a scale: that is the reviewer's work, row by row, against the pages the table names. A wrong row
  shows in a run like a fault of the firmware.
- Behind a register front the protections are the six channel protections of the contract, in the virtual gauge,
  with the DUT configuration of the run. What the other IC has beyond them (a second level, a short-circuit
  protection, latches, a recovery that needs the host, its own shutdown below a voltage) is not modelled, and a
  status bit for it reads inactive. The front names such bits in `open_questions`.
- The settings export of an IC with another register map is read by the model, not by code. What it lists in
  `mapping.gauge_settings` is checked for its form only: a value that the model read wrongly, or converted with a
  wrong scale, passes every check and becomes the DUT configuration when a person uses it. The person who approves
  compares every row with the export; the list of slots that differ from the requirement set, which page ③ and
  `adapter-settings` show before any run, catches a wrong value only where it also differs from the set. A new
  export needs a new draft and a new approval.
- The settings of a draft set the thresholds and delays of the six protections and nothing else. What else the IC
  has in its settings (levels, latches, a shutdown voltage, balancing) is not part of the DUT configuration.
- The recovery threshold of an over-current protection can lie on the other side of 0 in the settings of an IC: the
  protection is then released by a current in the other direction (the defaults of the BQ76952 and of the family
  of the virtual gauge). A draft lists such a value as the export has it, and the virtual gauge takes it since
  2026-11-18. Firmware that runs its own protections may refuse it, as the example firmware does; page ③ and
  `adapter-settings` say both before a run.
- The virtual AFE models no protection of the IC. A real AFE trips its own over-voltage, under-voltage,
  over-current and short-circuit comparators whatever its host does; behind the part only the firmware switches a
  FET. A run therefore says what the firmware does and nothing about the hardware protections of the IC, and
  firmware that relies on them (for a short circuit, typically) shows no reaction to that fault.
- The part gives every cell beyond the second the mean of the highest and the lowest, as the contract gives no
  more. Firmware that balances cells, estimates a state of charge per cell or looks at the spread sees these values.
  The values change every control period, whatever the conversion time of the IC is; only the flag follows it.
- Firmware whose limits are constants of its code does not take the thresholds and delays of a run. The shipped
  requirement set and the DUT configuration of page ③ then describe another pack than the one the firmware
  protects: a verdict against them says how the firmware differs from that set, not that the firmware is wrong.
- The counted warnings of the firmware's own files are counted, not judged. A conversion that loses data loses it
  on the MCU too; a guessed declaration or a pointer that does not fit an integer can behave differently on a PC,
  and the build goes on all the same. The list to read first names the codes, and reading them is the reviewer's.
- An adapter builds with copies of the platform parts as they were when it was drafted (`<work>/platform/`). A
  later change of the platform, a correction of the virtual gauge included, does not reach it: its builds do what
  the copies do. The note of every run of such a build, the approval, `adapter-settings` and pages ② and ③ say
  which files the platform has changed since. To build with the platform as it is, `adapter-refresh-parts` takes
  the parts of today for the drafted files and a person approves the adapter again. A drafted file that relies on a
  behaviour of the gauge of before builds all the same: what the parts changed is the reviewer's to read.
- The text of a PDF is what the PDF gives: the columns of a table can come out in an order of their own, a figure
  (a timing diagram, a bit field drawn as a picture) has no text, and a scan has none at all. The text as it was
  sent lies in `<work>/documents/` for the reviewer. PyMuPDF, which reads the PDF, is an optional package under its
  own licence (AGPL or commercial); the platform does not require it, and a text file needs no package. The pages
  can go as they are instead (section "Without MSVC"): the model then sees tables and figures as they are printed,
  for more input tokens. One real draft has been made that way (49 pages of the BQ76952 manual, through the `cli`
  backend); its register table agrees with that of the draft made from the text. One manual is one manual: how a
  model reads the scanned pages or the drawings of another is not shown.
- A PDF as its pages through the `cli` backend rests on what the `claude` tool does with a document block in its
  stream-json input, which its documentation does not describe. Another version of the tool may refuse it or drop
  it. A refusal ends the draft with the tool's error; a drop is caught by the count of input tokens (fewer than
  1,000 a page), which is a threshold and no proof that every page was read.
- The request offers the optional entries of the contract (rule 12: commands from outside, telemetry, report) since
  the evening of 2026-11-16, and a prepared answer that defines the command entry builds and exports it
  (`tests/python/test_adapter_platform_parts.py`). No answer of a model has used it in an approved run yet: whether
  firmware that waits for a command from outside then lets current flow is not shown.
- The notes of the requester (rule 13) are tested with prepared answers: that they reach every request and the
  record, and that notes which cannot be sent stop the draft. How a model follows a note, and whether it lists a
  note it must not follow, shows only in its answer; the reviewer reads `assumptions` and `open_questions` for it.
- The `api` backend has not been run against the real API: this PC has no key, and its requests are billed by the
  token. On 2026-11-23 its request was made with the real `anthropic` package against a stand-in on 127.0.0.1
  (section "Without MSVC"), which shows the form of the request and the reading of a streamed answer, not what the
  API says to it.
- A draft that is built with clang is checked for less than one that is built with MSVC: clang has no warning for 36
  of the constructs that MSVC refuses ([`standalone.md`](standalone.md)), a narrowing conversion without a cast and
  an unused local among them. Such a draft builds with clang and is refused by the MSVC build of another PC. The
  three real drafts that were built with clang so far (section "Without MSVC") also build with MSVC; that is what
  three drafts show, and rule 7 asks for it, but no check of the clang build enforces it.
- The answers of a model differ from call to call. A draft is therefore fixed as files, hashed, and bound to the
  approval; drafting again gives another adapter that needs its own approval.
- The frame table (section "The frame table") carries the values of this pack only: the four inputs of the contract
  and the stack voltage the virtual gauge gives; a cell voltage of each cell, a second temperature or a value of
  another pack or node has no row. It writes classic frames of at most 8 bytes with fields at fixed places: no
  multiplexed signal, no transport over several frames, no request and answer, no time-out of another node and no
  fault of the bus. It is for firmware with a gauge IC: the trip states and the fault mask stay those of the virtual
  gauge, and a switch only opens a path. The scan of the frames reads one call deep and fills rows by the names of
  variables, which can be wrong: a person reads every row before ticking Use. DBC files and UART frames are not read
  yet. No approved adapter has used these lines so far; they were checked with made-up firmware.
- An adapter can build and pass a suite and still map something wrongly (a swapped channel, a wrong period). The
  platform shows the mapping and the lines to read first; whether the mapping is right is the reviewer's decision.
- The HTML report names the adapter behind a DUT since 2026-11-18, by a look-up when the report is built
  (`bms_core.adapter_ai.report_note`): next to the DLL that a suite or a Tier A run names, and in the work folder
  of the adapter whose drafted files a closed-loop run compiled (also when a draft keeps its files in a folder of
  its own named `adapter`, as in `adapter/adapter/`: since 2026-11-21 the look-up goes on to the work folder above
  it, where before such a run got no line). It says who approved, the backend, the platform
  parts, the size of a register front and of the settings a draft read, and the documents. A record that was moved
  or deleted since the run is not found, and the report then says nothing about an adapter; a suite result or a run
  record itself still does not hold the fact, so a report without the line is no record of a run without an
  adapter. The report says this under its limitations when it carries such a line.
- The contract does not pass the control period. The request tells the model the period of the requirement set
  (`--period-ms`, 100 ms by default); firmware that keeps time gets it from the adapter as a constant.
- Drafts from the platform's tables (2026-11-27) cover the STM32Cube HAL and Infineon cyhal, firmware with a gauge
  IC that the virtual gauge stands for, and a bare-metal main loop; since 2026-11-28 also the FDCAN of the STM32G0
  and the STM32G4 and sending on a UART. The STM32G4 rests on the comparison of its HAL with that of the STM32G0
  (above); no firmware of an STM32G4 other than the made-up one of the tests has been drafted. An RTOS start (`osKernelStart`), firmware that writes the registers of its MCU itself, the
  structure of an AFE, bxCAN (`HAL_CAN_*`), the FDCAN of other STM32 families (their message RAM is not described
  yet, and on some it is configurable), CAN FD frames of more than 8 bytes or with a switched bit rate, the CAN of
  cyhal, receiving on a UART, sending with `_IT` or `_DMA`, SPI and USB have no rows yet: such firmware keeps the way
  of a model, or its names are filled by rows of the team.
- A frame the firmware sends goes over the bus when the bus moves on, once a control period before the pass of the
  loop. On the MCU the bus empties a transmit buffer within a fraction of a millisecond, so firmware that sends more
  frames in one pass than it has buffers finds them full in the simulation (`GetTxFifoFreeLevel` 0) where the board
  would not. The frames of a pass are on the bus in the next period.
- The bus has no error model: no error counters, no error passive, no bus-off, no error callback. Without an
  acknowledge the frames wait and the last error is ACK, nothing more. Frames of other packs on the same bus and the
  faults of a bus (a stuck level, a lost frame) are not modelled either.
- The frames are in the record of the draft (`probes.frames`), not in the record of a run: what the firmware sends
  during a scenario is neither kept nor read, and its telemetry and report frames are not interpreted. The lead
  decided on 2026-11-28 not to add a trace of the frames to the run record. The values the firmware has come from
  its reads of the gauge instead (section "The values the firmware has").
- The values the firmware has, in a draft from the tables (2026-11-28): they are the registers of the gauge as the
  firmware read them, so a value the firmware works out itself after the read (a filter, a calibration, a state of
  charge of its own) is not shown, and neither is its status word; a draft of a model can fill those from the
  firmware's variables. Only the registers of the table above count: firmware that reads AverageCurrent `0x0B`
  instead of Current, or only the stack voltage `0x09`, gets no current or no cell voltage. The virtual gauge gives
  cell 1 the highest and cell 2 the lowest cell voltage and the others their mean, so the highest and the lowest are
  the pack's, and which cell holds them is not. The register front of another IC (a model draft with a document)
  and the virtual AFE have no tap.
- A constant that the vendor header defines and the firmware tests only inside `#ifdef` (for example
  `FDCAN_INTERRUPT_LINE0` around `HAL_FDCAN_ConfigInterruptLines`) is not seen by the scan of the firmware, and the
  stand-in header does not define it: the code inside that `#ifdef` is left out of the build, where the MCU build has
  it. For the interrupt lines this changes nothing in the simulation, which has none.
- The entry of the tables gives the fault mask that the firmware last read over the bus. While the firmware does not
  read the gauge (for example during its shutdown sequence) that value can be older than the state of the gauge;
  against the model adapter of the lead's firmware this showed in 5 of 100,000 boundary ticks, never in a FET, a
  trip state or a counter.
- In a draft from the tables a wait of the firmware takes no simulated time, as in the drafts of a model before:
  one control period stands for one pass of the loop. A loop of the firmware that waits until the time of the MCU
  has moved on never ends inside one period.
- `SilFw_ResetStatics` sets the variables of the main file again at a restart of the MCU. The variables of the other
  files of the firmware keep their values: their own start-up functions set them, as on the drafts of a model.
- A whole workspace (2026-11-30): when the library of a name is there, a header of the firmware outside the folders of
  `main` with an API name of it (`task.h`, `queue.h` and `timers.h` of FreeRTOS, `r_filter.h` next to Renesas FSP)
  starts the library's side and its folder is left out; the list "Not copied" and `vendor_library` show it with the
  reason. A library whose headers have no name in the table (a USB class driver, a file system, a network stack)
  stays with the firmware when its files are reached from the firmware's side. A source of a library that includes a
  header of the firmware (a template a vendor ships) joins the firmware's side, and the folders above it stay. A
  listing that stops at 20,000 files, or holds more than 256 MB of C text, leaves nothing out.
