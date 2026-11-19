# 멀티코어컴퓨팅 Project 1 — 진행 현황과 상세 실행 계획

- 작성 기준: **2026-11-19, 한국 시간**
- 팀: **3인**. 아래 A/B/C는 제안된 책임 구분이며 실명 배정은 아직 하지 않았다.
- 우선순위: **Project 1의 성능·전력·온도 평가 흐름을 먼저 완성**한다.
- 저장소 내 위치: `docs/PROJECT1_STATUS_AND_PLAN.md`
- 현재 작업 기준 경로: `/home/seokj/multicore-computing-project/problem1`
- 증거 범위: 사용자가 공유한 WSL 실행 로그, 준비한 시작 패키지·패치·검증 코드, 과제 안내문을 대조했다. M0 문서는 `e46a551`, 호환성 패치는 `10f75c8`, 소스·실험 기본 파일은 `94d194a`에서 GitHub에 반영됐다. 사용자 로그와 원격 커밋을 대조했다. 추가 WSL 점검에서 세 external checkout HEAD의 기준 일치와 KVM 접근·API 버전 12·빈 VM 생성 성공을 확인했다. 실행 파일·추가 변경·빌드 기록의 최종 대조와 실제 guest 부팅은 남아 있다.[^git-history]

## 1. 현재 상태와 다음 목표

**gem5, McPAT, HotSpot의 소스 확보·빌드·개별 기본 예제 검증은 완료했다. 실제 PARSEC 실행을 O3 CPU로 측정하는 구성, gem5 → McPAT 변환, McPAT → HotSpot 변환, 전체 실험 자동화는 아직 구현·통합 검증 전이다.**

현재 확보한 세 결과는 각각 다른 예제의 결과다. gem5의 Hello 실행, McPAT의 Penryn 전력, HotSpot의 EV6/gcc 온도를 하나의 CPU 실험 결과로 합쳐 해석하지 않는다.

**다음 핵심 목표:** `blackscholes / PARSEC 3.0 / simsmall / c1_w4 / worker 1` 한 건에서, 같은 ROI의 실행 시간·전력·정상상태 온도를 끝까지 연결하고 검증한다. 이후 코어 수와 폭 변경을 확인한 뒤 전체 실험으로 확장한다.

### 1.1 상태표

| 영역 | 현재 상태 | 완료 또는 미완료의 의미 |
| --- | --- | --- |
| 실행 환경 확인 | 완료 | WSL2 Ubuntu, x86_64, 자원과 빌드 도구 확인 |
| WSL 프로젝트의 Git 연결·게시 | 완료 | 원격 추적 설정과 문서·패치·소스/실험 기본 파일 push 확인; 마지막 확인 커밋 `94d194a` |
| 패치 보존·검사 | 완료 | HotSpot 묶음 체크섬 13개와 두 패치의 역적용 가능 검사 통과 |
| 공식 소스와 기준 버전 선택 | 완료 | 세 도구의 출발 소스와 고정 커밋 결정 |
| gem5 빌드·기본 실행 | 완료 | X86 빌드와 Hello 실행·통계 출력 확인 |
| McPAT 빌드·기본 실행 | 완료 | 호환성 수정 후 Penryn 예제의 전력·면적 출력 확인 |
| HotSpot 빌드·기본 실행 | 완료 | 경고 수정, 재빌드, 수정 전후 온도 출력 동일 확인 |
| 환경·소스·패치 보조 코드 | 준비됨 | 환경 점검, 소스 다운로드, 패치 적용·회귀 확인 코드 |
| 실험 목록 | 초안 준비됨 | 5개 하드웨어 설정 × 4개 workload; 실행 가능한 gem5 구성은 아님 |
| PARSEC 자원 확보·실행 | 미검증 | 후보는 있으나 실제 이미지·입력·부팅·ROI 완료 확인 필요 |
| 과제용 O3 구성 | 미구현·미검증 | 코어 수·폭·캐시·메모리·주파수를 반영한 실행 구성 필요 |
| gem5 → McPAT glue | 미구현 | 실제 설정·ROI 통계를 XML로 변환해야 함 |
| McPAT → HotSpot glue | 미구현 | 블록별 전력·면적을 floorplan·전력 입력으로 변환해야 함 |
| 전체 실행·수집 자동화 | 미구현 | 실행 상태, 원시 자료, 결과 행을 같은 실험 ID로 묶어야 함 |
| 전체 sweep·그림·분석 | 진행 전 | 과제 조건을 만족한 통합 실험 결과는 아직 없음 |

`완료`는 이 표에 적힌 범위에 한정한다. 예를 들어 Hello 성공은 PARSEC/O3 성공을, KVM 빌드 지원은 실제 KVM 부팅 성공을 의미하지 않는다. 진행률을 임의의 백분율로 환산하지 않고 단계별 산출물로 관리한다.

### 1.2 지금 할 일과 후속 작업의 경계

| 우선순위 | 지금 착수할 일 | 다음 단계로 넘길 결과 |
| --- | --- | --- |
| P0 | 현재 환경·소스·패치·검증 기록 정리 | 팀원이 같은 상태를 재현할 기준 |
| P0 | PARSEC 실행 자원과 기준 O3 구성 준비 | 실제 `config`와 ROI `stats` |
| P0 | A/B/C 간 데이터 형식 합의 | 변환기 입력·출력 계약 |
| P1 | 두 glue code 구현과 단일 사례 통합 | 검증된 성능·전력·온도 한 행 |
| P1 | 코어 수·폭 변경 전달 확인 | 다중 구성에서의 일관성 |
| P2 | 전체 20개 실험·수집·그림·분석 | Project 1 결과와 분석 근거 |

기존 세 도구의 빌드·기본 예제 검증은 완료로 유지한다. 소스·패치·빌드 조건을 바꾸거나 새 오류가 발생했을 때 필요한 검증만 다시 수행한다.

## 2. 과제 요구사항과 팀의 선택

과제는 gem5 + McPAT + HotSpot을 연결해 멀티코어 out-of-order 실행의 성능·전력·온도를 평가하도록 요구한다. Project 1 제출 코드의 중심은 **glue code**다.[^assignment]

| 항목 | 과제에서 요구한 내용 | 이번 계획의 선택 또는 해석 |
| --- | --- | --- |
| CPU | 멀티코어 out-of-order | gem5 O3 CPU 사용 |
| Workload | PARSEC 3.0, `simsmall`, ROI only | 실행 자원에서 버전·입력·ROI 지원 확인 |
| 프로그램 | blackscholes, canneal, freqmine, streamcluster | 네 프로그램 모두 실행 |
| Sweep A | 1·4·8코어, issue width 고정 | fetch·issue·commit 폭을 4로 고정하는 계획 |
| Sweep B | fetch·issue·commit 폭 2·4·8, 코어 수 고정 | 4코어 고정 계획 |
| 성능 | 각 sweep의 가장 작은 구성 대비 speedup | ROI simulated time의 비율로 산출 |
| 전력 | 칩 전체 평균 전력, dynamic + static, W | ROI runtime dynamic과 선택한 누설 모델을 합산 |
| 온도 | 정상상태 온도, ℃ | 실리콘 블록 중 최고 정상상태 온도를 대표값으로 사용 |

**구분할 사항:** 고정값 4는 과제에서 예시로 제시한 수치이며, 위 계획에서 팀이 채택한 값이다. `Tmax`를 대표 온도로 쓰는 방식과 worker 수를 코어 수에 맞추는 방식도 팀의 측정 정책이다. 이를 과제에서 강제한 조건으로 기술하지 않는다.

보고서는 Project 1과 Project 2를 합쳐 그림·표 포함 **최대 6페이지**다. 팀원이 직접 작성하고, AI를 코딩에 어떻게 사용했는지 Conclusion에 기록한다. 이 파일은 작업 계획서이며 제출 보고서 본문은 아니다.[^assignment]

## 3. 지금까지 완료한 작업과 증거

### 3.1 실행 환경

| 항목 | 공유된 확인 결과 |
| --- | --- |
| OS | WSL2 Ubuntu 24.04.4 LTS |
| 아키텍처 | x86_64 |
| 호스트 CPU | Intel Core i7-1165G7, 4코어·8논리 CPU |
| WSL 메모리 | 약 7.6 GiB; 가용량은 실행 시점에 따라 달라짐 |
| Swap | 약 2 GiB |
| Python | 3.12.3 |
| C++ 컴파일러 | g++ 13.3.0 |
| SCons | 4.5.2 |
| 저장 위치 | Windows 마운트 경로가 아닌 WSL의 `~/multicore-computing-project` |
| 실제 C: 여유 공간 | 당시 약 371 GiB; 대용량 자원 확보 전 현재 값 재확인 |

Linux 파일시스템에 표시된 약 1 TB는 가상 디스크의 논리 용량이므로 실제 Windows 디스크의 여유 공간과 구분한다. VirtualBox는 현재 선택한 실행 경로의 필수 요소가 아니다. WSL에서 개별 도구가 실행된 것은 확인했으며, 8코어 O3 본실험의 메모리·소요 시간은 첫 실험들에서 측정해야 한다.[^logs]

추가 WSL 점검에서 `/dev/kvm` 읽기·쓰기 가능, `KVM_API_VERSION=12`, `KVM_CREATE_VM=OK`를 확인했다. 당시 가용 RAM은 약 5.36 GiB, C: 여유 공간은 약 366G였다. 환경 JSON은 `problem1/results/m1-check-0mMg6qr2/environment.json`에 있다. 이 기본 검사는 실제 Linux 부팅이나 gem5 CPU 전환을 수행하지 않았다.

### 3.2 소스 기준

| 도구 | 기준 버전 | 고정한 upstream commit |
| --- | --- | --- |
| gem5 | v24.1.0.3 | `b9da2bfe1e21f6efa2730edd4e80e58c5d965458` |
| McPAT | 1.3 계열 | `74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c` |
| HotSpot | 7.0 계열 | `f18831e48cef5d62580585cca0d7fab6c71bc3cc` |
| gem5-resources | 선택적 레시피 참고 | `672d04917020934d452b2e767e97875c34693dee` |

현재 동작 상태는 **upstream commit + 적용 패치 + 빌드 옵션**으로 재현한다. `sources.lock.json`의 기존 커밋은 유지하고, 패치와 실행 자원의 버전·체크섬을 추가 기록한다. gem5-resources 레시피 커밋은 실행 이미지 자체의 체크섬을 대신하지 않는다.[^starter]

### 3.3 gem5

- [x] X86 빌드 완료 및 `--build-info` 확인.
- [x] Ruby / MESI_Two_Level 지원이 포함된 빌드 확인.
- [x] Hello 예제의 정상 종료와 설정·통계 파일 생성 확인.
- [x] pydot/Graphviz 준비와 기본 예제의 메모리 용량 불일치 정리.
- [x] 남은 legacy statistics 알림을 실행 실패와 구분.

현재 실행한 simple 계열 예제는 **단일 X86TimingSimpleCPU, SE 모드**다. 과제용 멀티코어 O3 및 full-system PARSEC 실행 구성은 아직 없다. Hello 확인용 `simple_checked.py`에서 사용한 LPDDR2/512 MiB 설정은 smoke test용이며, 본실험 메모리 사양으로 자동 승계하지 않는다.

관련 확인 출력: `Hello world!` 및 마지막 활성 thread 종료. 확인용 결과 경로는 `problem1/results/smoke_hello_checked/`다. `--version` 대신 `--build-info`를 사용한다.[^logs]

### 3.4 McPAT

- [x] 공개 소스를 준비하고 실행 가능한 빌드 확보.
- [x] `Sleep_tx::compute_penalty()` 반환형을 실제 동작에 맞게 수정하는 호환성 패치 준비·진행.
- [x] 불필요한 `Wire wreset();` 선언 제거 등 빌드 정리.
- [x] Penryn 예제의 전력·면적 출력 확인.

| Penryn 예제 지표 | 확인된 값 |
| --- | ---: |
| 공정·코어·클록 | 45 nm / 2코어 / 2600 MHz |
| 면적 | 92.0211 mm² |
| Runtime Dynamic | 36.1433 W |
| Total Leakage | 9.27425 W |
| 위 두 출력값의 합 | 45.41755 W |

위 값은 예제 확인용이다. 프로젝트의 공정·주파수나 실제 workload 전력으로 확정한 값이 아니다. 사용자가 공유한 것은 전력·면적 출력이며, 이전 McPAT 실행의 종료 코드 자체는 해당 메시지에 포함되지 않았다. 이후 통합 실행기는 종료 코드와 원시 출력을 함께 기록한다.[^logs]

관련 결과 경로: `problem1/results/smoke_mcpat/mcpat.txt`. 호환성 패치는 `problem1/patches/mcpat-gcc-compat.patch`이며 `10f75c8`에 보존됐다. 정확한 SHA-256과 기준 upstream commit은 `problem1/sources.lock.json`의 `patches`에 기록했다. 사용자 WSL에서 `git apply --reverse --check`가 통과했으며, 실제 checkout HEAD와 패치 외 변경은 별도로 대조한다.[^git-history]

### 3.5 HotSpot

- [x] 고정 커밋 빌드와 기본 EV6/gcc 예제 실행.
- [x] 무시된 `fgets` 결과와 문자열 길이 관련 경고 원인 수정.
- [x] 사용자 WSL에서 패치 적용·전체 재빌드·경고 0 확인.
- [x] 사용자 WSL에서 수정 전후 `.steady` 전체 파일이 동일함을 확인.

```text
HOTSPOT_BUILD_EXIT=0
HOTSPOT_WARNING_COUNT=0
HOTSPOT_SMOKE_EXIT=0
STEADY_COMPARE=IDENTICAL
CHIP_BLOCK_COUNT=30
CHIP_HOTTEST_BLOCK=IntReg_1
CHIP_TMAX_K=343.01
CHIP_TMAX_C=69.86
STEADY_SHA256=1a5b1b8a12a4d76d9784b6e862253d70687dd043eb6c7adf79e0aa22ab001b13
```

검증 기록 위치:

```text
/home/seokj/multicore-computing-project/problem1/results/hotspot-warning-fix-crDqTBns
```

패치 위치: `problem1/patches/hotspot-warning-fix/hotspot-input-validation.patch`.

기본 예제의 132행 온도 출력이 동일했다. 69.86℃는 HotSpot의 EV6/gcc 예제 결과다. 별도로 수행한 입력·경계값 확인 22개는 지원 작업 환경의 GCC 14.2에서 통과한 결과이며, 위 WSL 로그가 그 22개를 모두 사용자 PC에서 재실행했다는 의미는 아니다.[^logs][^hotspot-check]

### 3.6 기존 보조 코드와 아직 없는 코드

| 이미 준비한 항목 | 역할 |
| --- | --- |
| `check_env.py` | 실행 환경 조사 |
| `fetch_sources.py` | 고정 커밋 다운로드·확인 |
| `sources.lock.json` | 소스 revision 및 자원 후보 기록 |
| `configs/experiments.json` | 실험 조합 목록; 실제 gem5 실행 구성은 아님 |
| McPAT·HotSpot 패치 | 외부 도구의 호환성·경고 처리 |
| HotSpot 적용·검증 스크립트 | 패치, 빌드, 예제 비교, 온도 요약 |

**아직 없는 핵심 기능:** 실제 O3 ROI 실행 구성, gem5 → McPAT XML 생성, McPAT → HotSpot 입력 생성, 전체 실행·결과 수집. 문서와 호환성 패치에 이어 `problem1/` 아래 소스·패치 목록, 실험 목록, `check_env.py`와 `fetch_sources.py`의 게시도 확인했다. 기존 외부 소스·빌드와 원시 결과는 로컬에 유지한다. 환경 점검 스크립트는 패키지 설치나 KVM 동작 검사를 수행하지 않으며, 다운로드 스크립트는 수정된 기존 checkout을 덮어쓰지 않고 중단한다.[^starter][^git-history]

## 4. 구현 전에 확정할 공통 조건

한 사람이 조건을 임의 변경하지 않도록 기준 파일과 변경 기록을 관리한다. 아래 미확정 값은 M2 또는 해당 모델 연결 전에 선택하고 기록한다.

**사용자 요청 — 아키텍처 파라미터 안내:** CPU 코어 수·폭·버퍼·캐시·메모리·클록 등을 입력하거나 바꾸기 전에 **「아키텍처 파라미터 설정 단계」**라고 명시한다. 각 값의 의미·단위·선택 근거, 비교 중 고정/변경 여부, 부팅 확인용 임시 설정/본실험 기준을 설명한다. 이 원칙은 **M1의 첫 부팅 구성부터** 적용한다. 전력·열 모델의 수치를 정할 때도 모델 입력임을 구분해 알린다. 호스트 자원 점검과 파일 다운로드 옵션은 별도의 환경 정보다.

| 항목 | 현재 판단 | 확정 시점·책임 |
| --- | --- | --- |
| 기준 workload | blackscholes, simsmall | 채택한 첫 실행 목표 / A |
| 기준 구성 | 1코어, fetch·issue·commit 각 4, worker 1 | 채택한 첫 실행 목표 / A |
| 본실험 CPU | O3 | 필수 / A |
| 나머지 O3 파라미터 | ROB/IQ/LSQ·decode·rename·dispatch·FU 등 미확정 | M2 / A, B 검토 |
| 주파수 | 미확정; Hello 1 GHz·Penryn 2.6 GHz를 자동 채택하지 않음 | M2 / A+B |
| 캐시·메모리·인터커넥트 | 계층, 용량, 연관도, 지연, 공유 방식 및 통계 매핑 미확정 | M2 / A+B |
| Classic/Ruby 선택 | 빌드 지원과 실제 구성 선택을 구분 | M2 / A+B |
| PARSEC 커널·이미지 | 후보만 있음; 실제 내용·버전·체크섬 확인 필요 | M1 / A |
| Worker 정책 | 코어 수에 맞추는 계획; 프로그램별 전달 방식 확인 | M1~M2 / A |
| 공정·전압·누설 모델 | 미확정; 모든 비교에서 일관되게 유지 | M3 / B |
| 칩에 포함할 전력 범위 | 코어·캐시·인터커넥트 등 범위와 모델의 일치 확인 | M3~M4 / B+C |
| 열 블록 분할·배치 | 코어별 전력과 공유 자원을 표현할 규칙 필요 | M4 / C, B 검토 |
| 냉각·주변 온도 | 수치 미확정; 같은 비교에서 조건 유지 | M4 / C |
| 대표 온도 | 실리콘 블록 중 정상상태 최대값, ℃ | 팀 선택으로 기록 / C |

폭 실험에서는 fetch·issue·commit을 함께 바꾼다. 다른 폭과 버퍼 크기는 자동으로 따라 바꾸지 말고, 고정할 값과 그 영향을 기준 설정에 명시한다. 코어 수 실험에서는 코어 수·worker 정책과 이에 따른 구조 변화 외의 공통 조건을 유지한다.

## 5. 단계별 상세 실행 계획

아래 M0~M8은 **현재 정리 중인 M0와 후속 작업**이다. 완료 여부는 명령 실행 유무가 아니라 산출물과 통과 조건으로 판단한다. 산출물 파일명은 제안이며 아직 해당 기능을 구현했다는 뜻이 아니다.

| 단계 | 목표 | 주 담당 | 의존성 |
| --- | --- | --- | --- |
| M0 | 재현 기록과 기준 정책 정리 | A, B/C 확인 | 현재 로그·패치 |
| M1 | PARSEC 자원과 부팅 경로 검증 | A | M0의 소스 기준 |
| M2 | 첫 실제 O3 ROI 산출물 확보 | A | M1 |
| M3 | gem5 → McPAT 변환 완성 | B | M2의 실제 구성·통계 |
| M4 | McPAT → HotSpot 변환 완성 | C | M3의 실제 전력·면적 |
| M5 | 한 실험 전체 연결·수집 | A+B+C | M2~M4 |
| M6 | 코어 수·폭 변경 전달 검증 | A+B+C | M5 |
| M7 | 20개 고유 실험 완료 | A 실행, B/C 검토 | M6 |
| M8 | 지표·그림·분석·제출 정리 | 전원 | M7 |

### M0. 현재 환경과 수정 내용을 재현 가능한 기록으로 고정

**목적:** 이미 확보한 정상 동작 상태를 팀의 공통 출발점으로 남긴다.

**완료한 기록**

- M0 문서·`.gitignore` 게시와 원격 추적 설정 확인(`e46a551`).
- 두 호환성 패치·HotSpot 검증 묶음과 줄바꿈 보존 속성 게시(`10f75c8`).
- 사용자 WSL에서 HotSpot 체크섬 13개와 두 패치의 역적용 가능 검사 통과.
- `sources.lock.json`에 패치 경로·기준 upstream commit·SHA-256과 게시 이력 기록.
- 사용자 WSL의 세 external checkout HEAD와 기록한 upstream commit의 일치 확인.

**남은 일**

1. 패치 외의 로컬 변경을 확인하고, 재현에 필요한 gem5 Hello 설정 등을 보존한다. 역적용 가능 검사는 다른 변경의 부재나 HEAD 일치를 증명하지 않는다.
2. 세 실행 파일의 SHA-256, 컴파일러, 검증한 빌드 명령·옵션, 원시 로그 위치를 기록한다.
3. 확보한 환경 JSON의 요약과 소스·빌드 근거를 환경 문서에 반영한다. 원시 JSON은 `problem1/results/` 아래에 두어 Git에서 제외한다.
4. 4장의 공통 조건에 담당자와 확정 시점을 적는다. 나머지 수치는 실제 구성·모델 검토 후 채운다.

**산출물 제안:** `problem1/docs/environment.md`, `problem1/docs/decisions.md`, 보완한 `problem1/sources.lock.json`, 패치 목록과 기존 검증 로그 경로.

**통과 조건:** 같은 upstream 소스에 어떤 패치와 명령을 적용했는지 다른 팀원이 추적할 수 있다. 현재 실행 가능한 checkout을 보존하며, 전체 재설치·초기화를 진행 조건으로 삼지 않는다.

### M1. PARSEC 실행 자원과 실제 부팅 경로 확인

**목적:** 선택한 gem5에서 지정 workload와 입력을 실행할 기반을 확보한다.

**검토할 출발 후보**

| 자원 | 기록된 후보 ID | 후보 버전 |
| --- | --- | --- |
| x86 Linux kernel | `x86-linux-kernel-4.19.83` | `1.0.0` |
| PARSEC disk image | `x86-parsec` | `1.0.0` |

이는 선택한 gem5 태그의 PARSEC 예제에서 확인한 후보이며, 다운로드·부팅·O3 호환성 확인이 끝난 자원이 아니다. 레시피의 소스 저장소만 clone하면 `simsmall` 입력과 실행 이미지까지 준비된다고 가정하지 않는다.[^parsec]

**2026-11-19 자원 조회 경로 확인:** gem5 v24.1.0.3의 기본 자원 서비스가 HTTP 410을 반환했다. 이에 고정한 공식 `gem5-resources` 커밋의 이전 `resources.json`(목록 버전 `22.1`)에서 URL·MD5를 추출해 직접 확보하는 경로를 준비했다. 현대식 자원 버전 `1.0.0`을 검증했다고 주장하지 않으며, gem5는 기존 `24.1.0.3` 빌드를 사용한다. [M1 실행 안내](../problem1/docs/M1_RESOURCE_PREPARATION.md)와 `problem1/configs/m1-resources.json`에 근거와 한계를 기록했다.

**할 일**

1. 선택한 버전의 공식 PARSEC 예제와 자원 설명을 확인하고, 실제 다운로드 경로·크기·로컬 저장 위치를 기록한다.
2. 다운로드한 커널·이미지의 버전, SHA-256, 라이선스/출처 정보를 기록한다.
3. 이미지 안의 PARSEC 버전, 네 workload 실행 파일, `simsmall` 입력, ROI 계측 지원을 확인한다.
4. 프로그램별 worker 지정 방식과 실제 실행 명령을 기록한다. 추가 보조 thread와 요청한 worker 수를 구분한다.
5. KVM을 사용할 경우 현재 세션의 접근 권한과 실제 guest 부팅을 확인한다. 부팅·종료 이벤트와 로그를 보관한다.
6. KVM 경로가 막히면 원인을 분리하고 검증 가능한 다른 부팅 경로나 팀의 Linux 머신을 선택한다. KVM 자체를 과제의 필수 완료 조건으로 삼지 않는다.

파일 확보만 수행하는 `problem1/scripts/prepare_parsec_resources.py`는 아키텍처 설정을 생성하지 않는다. 실제 부팅 코드에서 필요한 CPU·캐시·메모리·주파수는 먼저 설명하고, 임시 부팅용 설정과 M2의 본실험 설정을 구분한다.

**산출물 제안:** `resources.lock.json`, `docs/workloads.md`, 부팅 로그와 실행 명령 기록.

**통과 조건:** 선택한 방식으로 실제 guest를 부팅할 수 있고, 지정한 벤치마크·입력·ROI 지원이 존재함을 확인했다. 후보 이름만 기록한 상태는 완료가 아니다.

### M2. `blackscholes / simsmall / c1_w4`의 실제 O3 ROI 확보

**목적:** 변환기 개발의 기준이 될 실제 하드웨어 구성과 활동 통계를 만든다.

**할 일**

1. `configs/run_parsec.py` 등 과제용 실행 구성을 만든다. 공식 예제를 사용할 때 측정 CPU가 O3인지 확인한다. 기록된 시작 예제의 TIMING 기본값을 그대로 측정 CPU로 사용하지 않는다.[^parsec]
2. `cores`, `fetch_width`, `issue_width`, `commit_width`, worker 수를 실험 목록에서 받도록 한다.
3. 나머지 O3·캐시·메모리·클록 조건을 명시하고 `baseline.json` 등 공통 기준에 기록한다.
4. 빠른 부팅, O3 전환, 예열, ROI 시작·종료를 구분해 실행 흐름을 작성한다.
5. ROI 시작에서 측정 통계를 초기화하고 종료 시 해당 구간 통계를 저장한다. 여러 dump가 있으면 선택한 블록 또는 구간을 기록한다.
6. `config.json`/`config.ini`에서 실제 CPU 종류와 파라미터를 확인한다. 실행 인자나 디렉터리 이름만으로 적용 여부를 판단하지 않는다.[^gem5-output]
7. 실제 측정 CPU의 통계 경로, 시작·종료 tick, simulated time, 프로그램 종료 상태를 기록한다.
8. 호스트 소요 시간과 최대 메모리를 따로 기록하여 뒤의 실행 일정·동시 실행 수 판단에 사용한다.

**ROI·예열 정책**

- KVM 실행이 O3의 상세 캐시·분기예측 상태까지 예열했다고 가정하지 않는다.
- 예열을 사용한다면 ROI 전에 정한 구간에서 수행하고, 그 정책을 기록한다.
- ROI 진입 때 O3로 전환하는 방식을 쓰면 해당 초기 상태의 비용을 포함해 **전체 지정 ROI**를 측정한다.
- 예열을 이유로 지정 ROI 앞부분을 임의로 삭제하지 않는다. 통계 초기화와 하드웨어 상태 초기화도 구분한다.

**산출물:** 실제 구성 파일, 원시 통계, 실행 로그, `roi.json`.

**통과 조건:** 프로그램과 ROI가 정상 종료했고, 전체 측정 구간을 O3로 실행했다. 코어 수·폭이 의도와 같으며, 양수인 ROI simulated time과 해당 구간의 활동 통계를 확보했다.

### M3. gem5 → McPAT 변환과 전력 추출

**목적:** 실제 gem5 구성과 ROI를 나타내는 McPAT 입력을 자동 생성한다.

**할 일**

1. M2의 실제 `config`와 `stats`를 사용해 매핑 표를 작성한다. CPU 전환 전 경로와 측정 CPU 경로를 구분한다.
2. 각 필드에 원본 경로, 의미, 단위, 코어/칩 집계 범위, 변환식, 누락 시 처리를 적는다.
3. 입력을 **구성값 / 활동 카운터 / 모델 상수·가정**으로 구분한다. 예제 XML의 수치를 근거 없이 남기지 않는다.
4. 코어 수·폭·버퍼·캐시·주파수와 ROI 명령·사이클·접근 활동을 XML에 반영한다. 필요한 통계가 없으면 원인을 보고하고 실패 처리한다. 명시한 모델 기본값이나 근사는 매핑 표에 따로 기록한다.
5. 코어별 활동이 다른 경우 각 코어의 전력을 추적할 수 있는 방식으로 입력·출력을 구성한다. 대표 코어 합산 모드를 쓰면 집계 의미와 한계를 명시한다.
6. McPAT을 실행하고 원시 출력·종료 코드와 정리된 `power.json`을 보관한다.
7. ROI 평균 전력에는 `Runtime Dynamic`과 선택한 누설 모델을 사용한다. `Peak Dynamic`을 평균 동적 전력으로 대체하지 않는다.
8. 부모 합계와 자식 블록의 중복, 이미 합산된 `Total Cores`의 재곱, 누설전력 항목의 이중 합산을 검사한다.[^mcpat]

**산출물 제안:** `gem5_to_mcpat.py`, 검토한 XML 템플릿, `mapping.md`, 생성한 `input.xml`, `output.txt`, `power.json`.

**통과 조건:** 같은 O3 ROI에 대한 전력이 산출된다. 실제 gem5와 XML의 코어 수·폭·클록·캐시가 대응하고, 필수 활동 통계가 빠지지 않았으며, 선택한 칩 범위의 전력 집계가 맞는다.

### M4. McPAT → HotSpot 변환과 온도 추출

**목적:** 실제 실험의 전력을 일관된 칩 배치에 적용하여 정상상태 온도를 얻는다.

**할 일**

1. M3의 전력·면적 항목을 중복 없는 열 블록에 대응시킨다. 초기에는 코어별 블록과 공유 캐시·인터커넥트 등 분석에 필요한 단위로 구성한다.
2. 모델에 포함할 칩 내부 구성요소와 외부 요소의 경계를 명시한다. 누락된 내부 전력을 버리거나 다른 블록에 임의로 더하지 않는다.
3. 면적에 기반해 가로·세로 비율과 배치를 정하는 규칙을 작성한다. 면적만으로 배치가 자동 결정된다고 가정하지 않는다.
4. 면적 `mm²`를 기하 면적 `m²`로 변환하고, 길이·좌표는 `m` 단위로 floorplan에 기록한다. 블록의 중복·누락·겹침·비양수 크기를 검사한다.
5. 같은 하드웨어 구성에서는 workload가 바뀌어도 같은 floorplan과 냉각 조건을 사용한다. 코어 수·폭이 바뀌어 면적이 달라지면 같은 생성 규칙으로 해당 구성의 floorplan을 만든다.
6. ROI 평균 블록 전력으로 `.ptrace`를 생성한다. 첫 구현은 정상상태 평가에 필요한 평균 전력 전달을 우선하고, 세밀한 시계열·transient 분석은 확장 항목으로 둔다.
7. floorplan 블록 이름과 power trace 헤더의 대응, 열별 전력 순서, 칩 전력 보존을 확인한다.[^hotspot-format]
8. HotSpot을 실행하고 `.steady`에서 실리콘 블록만 골라 ℃로 환산한 뒤 `thermal.json`에 저장한다.

**산출물 제안:** `mcpat_to_hotspot.py`, 구성별 `floorplan.flp`, `power.ptrace`, 열 설정·물성 파일, 원시 `.steady`, `thermal.json`.

**통과 조건:** 같은 실험의 블록 전력이 HotSpot에 전달되고, 전력 합계·블록 이름·단위·배치 검사를 통과한다. 정상 종료한 출력에서 실리콘 정상상태 온도를 얻는다.

### M5. 첫 사례 전체 연결

**목적:** 한 명령 또는 한 실행기가 같은 사례의 모든 단계를 연결하게 한다.

**할 일**

1. `run_one.py` 등 실행기가 실험 목록에서 한 case를 선택하도록 한다.
2. gem5 → ROI 추출 → XML 생성 → McPAT → 열 입력 생성 → HotSpot → 지표 수집을 연결한다.
3. 모든 단계에 공통 `run_id`를 전달하고 중간 파일·명령·종료 코드·도구/패치 버전을 보관한다.
4. 실행 중, 단계 완료, 실패, 최종 검증 완료를 구분한다. 파일이 존재한다는 이유만으로 성공 처리하지 않는다.
5. 기존 결과를 덮어쓰지 않도록 실행별 디렉터리를 만들고, 재사용할 경우 입력·소스·정책 해시를 대조한다.
6. 첫 `blackscholes_c1_w4`의 시간·전력·온도 한 행을 원시 파일까지 역추적해 검토한다.

**산출물:** 실제 한 건의 결과 디렉터리, `run.json`, `metrics.json`, 단계별 로그.

**통과 조건:** 동일 workload·하드웨어·ROI에서 유효한 성능·전력·온도가 모두 산출되고 M2~M4 검사도 통과한다. 예제 전력·온도를 끼워 넣은 연결은 완료로 처리하지 않는다.

### M6. 코어 수와 폭 변경이 전체 흐름에 반영되는지 확인

**목적:** 첫 사례에만 맞춘 하드코딩을 제거하고 실험 축을 검증한다.

**검증 순서 제안**

1. `blackscholes_c1_w4` → `blackscholes_c4_w4`: 코어 수 변경과 코어별 통계·전력·열 블록 대응 확인.
2. `blackscholes_c4_w4` → `blackscholes_c4_w2`: fetch·issue·commit 폭 변경과 다른 고정 조건 유지 확인.
3. `blackscholes_c4_w8`, `blackscholes_c8_w4`: 나머지 범위에서 설정·실행 자원·출력 매핑 확인.
4. 성공한 결과는 입력과 정책이 같을 때 전체 20개 목록의 결과로 재사용한다.

**통과 조건:** 변경한 값이 실제 gem5 설정과 McPAT 모델에 전달되고, 열 모델에도 채택한 규칙대로 반영된다. 코어 수나 폭 증가가 항상 성능 향상으로 이어져야 한다는 조건을 두지 않는다. 검증 대상은 설정 적용과 비교의 일관성이다.

### M7. 전체 실험 실행·결과 수집

**할 일**

1. 나머지 세 workload의 `c1_w4`를 먼저 확인해 실행 인자·ROI 계측·통계 누락 여부를 검증한다.
2. 8장의 20개 조합을 실행한다. 이미 검증된 동일 사례는 재사용한다.
3. 초기에는 상세 시뮬레이션을 순차 실행하고, 실제 최대 메모리·소요 시간을 근거로 동시 실행 수를 결정한다.
4. 실패 원인과 마지막 성공 단계를 기록한다. 중간 결과나 다른 설정의 결과를 성공 행에 섞지 않는다.
5. `collect_results.py`로 검증 완료 사례만 수집하고, 기대한 20개 조합의 누락·중복을 검사한다.

**산출물:** 20개 고유 사례의 원시 결과, 실행 목록, `results.csv`, 실패·재실행 이력.

**통과 조건:** 20개 조합 모두에 유효한 ROI·전력·온도가 있으며, 공통 `c4_w4`를 두 sweep에서 일관되게 사용한다.

### M8. 그래프·분석·제출 정리

**할 일**

1. 코어 수 sweep과 폭 sweep의 정규화 기준을 각각 적용한다.
2. 각 workload의 speedup·평균 칩 전력·정상상태 온도 그래프를 만든다. dynamic/static 및 core/cache/interconnect 분해도 분석 근거로 활용한다.
3. 변화가 작은 경우도 원시 통계·모델 조건과 함께 해석한다. 관측한 결과와 원인에 대한 추정을 구분한다.
4. 측정 조건, 통계 매핑, 전력 집계, floorplan·냉각 가정, 한계를 문서화한다.
5. 실행 절차와 glue code를 정리하고, 팀원이 결과 한 건을 재생성하거나 원시 자료로 검산할 수 있게 한다.
6. 팀원이 보고서를 작성한다. P1+P2 합계 6페이지 제한과 AI 사용 설명을 반영한다.[^assignment]

**통과 조건:** 그림이 검증된 결과표에 연결되고, 제출 코드와 재현 방법이 있으며, 성능·전력·온도 변화의 근거와 모델 가정이 설명되어 있다.

## 6. 팀원 간 입력·출력 계약

아래는 **구현할 데이터 계약**이다. 실제 통계를 확보한 뒤 스키마 버전을 고정한다. 모든 산출물에는 같은 `run_id`와 원시 파일 경로를 포함하고, 필수 값이 비어 있으면 검증 완료로 표시하지 않는다.

### 6.1 A → B: 실제 구성과 ROI

| 인계 파일/항목 | 필수 내용 |
| --- | --- |
| `config.json` 또는 `config.ini` | 실제 시뮬레이션 객체·파라미터 전체 |
| 원시 `stats.txt` | 원본 dump 보존; 선택한 ROI 구간 명시 |
| `roi.json`의 실험 정보 | run ID, benchmark, input, 요청한 worker 수와 확인한 실행 인자 |
| `roi.json`의 CPU 정보 | 실제 O3 종류, 코어 수, fetch/issue/commit 폭, 측정 CPU 경로 |
| `roi.json`의 시간 정보 | ROI 시작·종료 tick, `simFreq`, ROI seconds, 선택 통계 블록·구간 |
| 실행·정책 정보 | 명령, 종료 상태, CPU 전환·예열·통계 초기화 정책, 소스·자원 버전 |

파일 이름이나 `c4_w8`이라는 ID 대신 실제 구성·통계에서 값이 맞는지 확인한다. 초기 fixture는 변환기 개발용으로만 쓰고 본실험 결과에 집계하지 않는다.

### 6.2 B → C: 칩과 블록별 전력·면적

| `power.json` 필드 그룹 | 필수 내용 |
| --- | --- |
| 식별·측정 구간 | run ID, ROI seconds, 하드웨어 구성 해시 |
| 모델 조건 | 공정, 전압, 주파수, 누설·온도 가정, McPAT 옵션 |
| 단위 | 전력 `W`, 면적 `mm²` |
| Processor | runtime dynamic, 선택한 leakage, total |
| 각 block | 유일한 이름, dynamic, leakage, total, 면적, 원시 component 경로 |
| 검증·출처 | XML·원시 출력 경로, 합계 차이·허용오차, 종료 상태 |

블록 목록은 서로 겹치지 않는 분할이어야 한다. 가능하면 코어별 활동을 보존해 각 코어 전력을 전달한다. 집계된 전력을 균등 분배하는 근사를 쓴다면 분배 규칙과 온도 해석의 한계를 기록한다.

### 6.3 C → 결과 수집: 온도와 열 조건

| `thermal.json` 필드 그룹 | 필수 내용 |
| --- | --- |
| 식별·입력 | run ID, 하드웨어 구성·floorplan·냉각 설정 해시 |
| 온도 | 실리콘 블록별 정상상태 ℃, 최고값, 해당 블록명 |
| 원시 자료 | `.flp`, `.ptrace`, `.config`, `.materials`, `.steady`, 실행 로그 경로 |
| 검증 | 전력 합계·블록 대응 결과, 단위 변환 기록, 종료 상태 |

온도 최고값을 구할 때 heat spreader·heatsink·내부 node를 포함하지 않는다. 원시 온도 단위를 확인하고 K→℃ 환산을 한 번만 수행한다.

## 7. 지표 정의와 통합 검증 규칙

### 7.1 성능과 시간

```text
ROI_seconds = (ROI_end_tick - ROI_start_tick) / simFreq

Core_sweep_speedup(workload, cN_w4)
  = ROI_seconds(workload, c1_w4) / ROI_seconds(workload, cN_w4)

Width_sweep_speedup(workload, c4_wN)
  = ROI_seconds(workload, c4_w2) / ROI_seconds(workload, c4_wN)
```

실제 선택한 통계 구간이 위 ROI와 일치하는지 대조한다. 해당 구간의 `simTicks`를 사용할 때에도 reset·dump 기준을 확인한다. 호스트에서 기다린 wall time은 실행 일정과 자원 평가에만 사용한다.

정규화는 workload별로 수행한다. 같은 `c4_w4`의 원시 실행 결과라도 두 sweep의 기준이 다르므로 정규화 값은 각각 계산한다.

### 7.2 전력

```text
P_chip = P_runtime_dynamic + P_static
P_block_i = P_dynamic_i + P_static_i
sum(P_block_i) ≈ P_chip
```

칩 범위와 누설 모델을 먼저 고정한다. 출력의 반올림·유효숫자와 블록 수를 근거로 절대/상대 허용오차를 정하고 기록한다. 불일치가 크면 누락·중복·단위·코어 집계 의미를 확인하며, 허용오차를 늘려 통과시키지 않는다.

McPAT의 이미 집계된 누설 값에 gate leakage 등을 다시 더하지 않는다. 에너지로부터 전력을 구하는 경우도 분모는 동일 ROI 시간이어야 한다.

### 7.3 면적·배치·온도

```text
area_m2 = area_mm2 × 10^-6
temperature_C = temperature_K - 273.15
chip_Tmax_C = max(실리콘 블록의 정상상태 temperature_C)
```

면적에서 길이를 정할 때 먼저 단위를 맞춘다. floorplan 블록 이름과 power trace 헤더의 집합을 일치시키고, 각 헤더 열에 해당하는 전력값을 같은 순서로 기록한다. 같은 하드웨어에는 같은 물리 배치·냉각 조건을 적용한다.[^hotspot-format]

초기 버전은 명시한 기준 온도·누설 모델에서 계산한 ROI 평균 전력을 사용한다. 온도에 따른 누설을 반복 계산하는 결합 모델을 도입하려면 별도의 수렴 규칙·검증을 추가한다. 이를 첫 연결 성공의 필수 조건으로 두지 않는다.

### 7.4 새로 구현할 기능에 필요한 검증

- 필수 통계 누락과 잘못된 CPU 경로를 오류로 검출한다.
- ROI 밖의 dump를 잘못 선택한 경우를 검출한다.
- 코어 수·폭·주파수·캐시가 실제 config와 XML에서 일치하는지 검사한다.
- 부모/자식 전력 중복, 이미 합산된 전력의 재곱, 누설 중복을 검사한다.
- 전력·면적·시간·온도 값이 유한한지와 각 물리량의 유효 범위를 확인한다.
- floorplan/power의 이름 중복·누락, 순서 불일치, 단위 변환 오류를 검사한다.
- 전력 모델의 칩 범위와 열 모델의 실리콘 블록 범위가 대응하는지 확인한다.
- 단계 실패를 최종 성공으로 집계하지 않는지 확인한다.

구현 형태를 그대로 반복하는 테스트를 늘리기보다 실제 형식의 작은 입력, 경계 사례, 첫 실제 실행과 설정 변경 사례를 사용한다. 이미 끝낸 외부 도구 기본 검증은 새 변경이 있을 때 필요한 범위만 재실행한다.

## 8. 전체 실험 목록과 결과 형태

### 8.1 다섯 하드웨어 구성

| ID | 코어 | Fetch | Issue | Commit | Worker 정책 | 사용 sweep |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| `c1_w4` | 1 | 4 | 4 | 4 | 1 worker | Core 기준 |
| `c4_w4` | 4 | 4 | 4 | 4 | 4 workers | Core·Width 공통 |
| `c8_w4` | 8 | 4 | 4 | 4 | 8 workers | Core |
| `c4_w2` | 4 | 2 | 2 | 2 | 4 workers | Width 기준 |
| `c4_w8` | 4 | 8 | 8 | 8 | 4 workers | Width |

Worker 수는 제안된 정책이며 각 프로그램의 실제 인자·환경변수 전달과 동작을 확인한다. 공유 자원 크기를 코어 수에 따라 어떻게 유지·변경하는지도 공통 기준에 기록한다.

### 8.2 20개 고유 실행의 현재 상태

| Workload / simsmall | c1_w4 | c4_w4 | c8_w4 | c4_w2 | c4_w8 |
| --- | --- | --- | --- | --- | --- |
| blackscholes | 미검증·첫 목표 | 미검증 | 미검증 | 미검증 | 미검증 |
| canneal | 미검증 | 미검증 | 미검증 | 미검증 | 미검증 |
| freqmine | 미검증 | 미검증 | 미검증 | 미검증 | 미검증 |
| streamcluster | 미검증 | 미검증 | 미검증 | 미검증 | 미검증 |

공통 `c4_w4`는 workload·입력·worker·소스·자원·하드웨어·측정 정책이 같을 때 재사용한다. 같은 이름이라도 조건이 바뀌었다면 별도 실행 버전으로 기록한다.

### 8.3 결과표의 최소 열

`run_id`, `benchmark`, `input`, `cores`, `fetch_width`, `issue_width`, `commit_width`, `workers`, `roi_seconds`, `runtime_dynamic_w`, `static_w`, `total_power_w`, `max_steady_temp_c`, `hottest_block`, `status`, `hardware_config_hash`, `source_manifest_hash`.

speedup은 검증된 raw time과 sweep별 기준을 이용해 분석 단계에서 계산한다. 실패·미완료 행의 성능·전력을 0으로 채워 평균이나 그래프에 넣지 않는다.

## 9. 저장소와 산출물 구조

아래 경로는 저장소 최상위 기준이다. **'예정' 항목은 아직 구현되지 않은 제안**이며, 기능을 더 적은 파일로 묶어도 된다.

| 경로 | 상태 | 역할 |
| --- | --- | --- |
| `docs/PROJECT1_STATUS_AND_PLAN.md` | M0 문서 게시 완료; 진행에 맞춰 갱신 | 완료·계획·통과 조건 |
| `problem1/sources.lock.json` | `94d194a`에 포함 | upstream·패치 기준과 해시 |
| `problem1/resources.lock.json` | 예정 | 커널·이미지·입력 버전·해시 |
| `problem1/configs/experiments.json` | `94d194a`에 포함 | 20개 실험의 설계 목록 |
| `problem1/scripts/check_env.py` | `94d194a`에 포함 | 실행 호스트의 환경 JSON 기록 |
| `problem1/scripts/fetch_sources.py` | `94d194a`에 포함 | 새 환경에서 고정 upstream 소스 확보 |
| `problem1/configs/m1-resources.json` | 이번 M1 변경에서 추가 | 공식 배포 URL·최종 MD5·목록 출처 |
| `problem1/scripts/prepare_parsec_resources.py` | 이번 M1 변경에서 추가 | 커널·이미지 이어받기 및 무결성 확인 |
| `problem1/docs/M1_RESOURCE_PREPARATION.md` | 이번 M1 변경에서 추가 | 환경 점검 근거·파일 확보·파라미터 안내 원칙 |
| `problem1/configs/baseline.json` | 예정 | 공통 하드웨어·전력·열 조건 |
| `problem1/configs/run_parsec.py` | 예정 | 실제 gem5 O3·PARSEC 실행 구성 |
| `problem1/configs/mcpat/base.xml` | 예정 | 검토한 전력 모델 템플릿 |
| `problem1/configs/thermal/` | 예정 | 열 설정·물성·구성별 floorplan 규칙 |
| `problem1/scripts/extract_roi.py` | 예정 | ROI 구간·통계 선택·메타데이터 |
| `problem1/scripts/gem5_to_mcpat.py` | 예정 | 설정·활동을 McPAT XML로 변환 |
| `problem1/scripts/mcpat_to_hotspot.py` | 예정 | 전력 정리·열 입력 생성 |
| `problem1/scripts/run_one.py` | 예정 | 한 사례 실행·실패 상태 기록 |
| `problem1/scripts/run_sweep.py` | 예정 | 목록 기반 실행·검증된 결과 재사용 |
| `problem1/scripts/collect_results.py` | 예정 | 성공 사례 결과표 수집 |
| `problem1/scripts/plot_results.py` | 예정 | 두 sweep의 지표 그림 생성 |
| `problem1/docs/mapping.md` | 예정 | 통계·전력·열 블록 매핑과 근사 |
| `problem1/docs/environment.md` | 예정 | 환경·패치·빌드·실행 검증 기록 |
| `problem1/docs/decisions.md` | 예정 | 공통 조건과 변경 이유 |
| `problem1/patches/` | McPAT·HotSpot 검사 및 게시 완료 | 패치와 HotSpot 검증 묶음 보관 |
| `problem1/results/` | 기본 검증 결과 존재 | 실제 실험 결과는 별도 하위 경로에 생성 |

**실행별 결과 경로 제안:** `problem1/results/<benchmark>/<config_id>/<run_id>/`

| 하위 항목 | 내용 |
| --- | --- |
| `run.json` | 입력·소스·정책·단계 상태·명령·시간·자원 |
| `gem5/` | 원시 config/stats/log와 ROI 정보 |
| `mcpat/` | 입력 XML, 원시 출력, 블록별 전력·면적 |
| `hotspot/` | floorplan, power trace, 열 설정, 원시 온도·요약 |
| `metrics.json` | 검증 완료한 최종 지표와 출처 |

원시 자료는 덮어쓰지 않고 보관한다. 대용량 이미지·외부 도구 전체 빌드 산출물은 저장소에 무조건 추가하지 않으며, 재현에 필요한 출처·해시·설정·패치·코드와 정리된 결과를 중심으로 관리한다. GitHub 반영 여부는 실제 커밋·원격 상태를 확인한 뒤 완료 표시한다.

## 10. 3인 역할 분담과 병행 작업

| 담당 | 주 책임 | 지금 병행할 수 있는 일 | 인계 완료 기준 |
| --- | --- | --- | --- |
| A — 사용자 우선 제안 | gem5·PARSEC·실행기·통합 | M0 기록, M1 자원, M2 실제 O3 ROI | 실제 config·ROI stats·실행 로그 전달 |
| B | McPAT 모델·변환·전력 검증 | XML 필드 조사, 매핑 표·스키마 초안 | 실제 ROI의 XML·전력·면적·검증 결과 전달 |
| C | 열 모델·변환·온도·수집 | 블록 분할·배치·냉각 정책, 입출력 처리 초안 | 실제 전력 기반 열 입력·온도·검증 결과 전달 |

초안 개발은 병행하되 최종 매핑은 실제 앞 단계 산출물로 검증한다. B와 C가 사용하는 예제·fixture는 실제 실험 데이터와 구분한다. 각 담당자는 자기 코드뿐 아니라 입력을 어떻게 해석했고 어떤 가정을 했는지도 설명할 수 있어야 한다.

**교차 검토:** A는 B의 XML이 실제 구성·ROI와 맞는지, B는 C의 열 입력이 칩 전력을 보존하는지, C는 수집한 지표가 원시 결과를 올바르게 가리키는지 확인한다. 한 공용 설정 파일을 동시에 수정하기보다 담당별 출력 파일을 분리하고 스키마를 합의한다.

사용자가 대부분의 작업을 먼저 진행하는 경우에도 M0~M8 순서는 유지한다. 팀원에게는 실제 ROI 산출물이 나온 시점부터 M3·M4 검토와 분석을 인계할 수 있다.

## 11. 실행 일정과 자원 관리

현재 자료만으로 전체 20개 실험의 완료 시간은 확정하지 않는다. 상세 시뮬레이션 시간은 workload·코어·캐시·가속 경로에 따라 달라지므로 단계 완료 기준으로 일정을 운영한다.

| 작업 구간 | 핵심 목표 | 함께 할 일 | 다음 구간 진입 기준 |
| --- | --- | --- | --- |
| 첫 작업 구간 | M0~M2 | B/C의 계약·모델 초안 | 실제 O3 ROI 자료 확보 |
| 연결 구현 구간 | M3~M5 | 매핑·전력 보존·온도 검토 | 검증된 첫 통합 사례 |
| 확장 확인 구간 | M6 | 메모리·실행 시간 기록 | 코어 수·폭 변경 정상 반영 |
| 전체 실행 구간 | M7 | 완료 사례의 그래프 초안·분석 메모 | 20개 유효 사례 |
| 마무리 구간 | M8 | 재현 설명·제출 구성 | 코드·그림·분석 연결 완료 |

첫 실험의 wall time·최대 메모리를 기록하고, 다른 workload의 기준 실행으로 추정치를 보완한다. blackscholes 한 건의 시간만으로 나머지 프로그램의 시간을 확정하지 않는다. 8코어 O3의 자원 사용량을 확인하기 전에는 여러 상세 실행을 동시에 시작하는 것을 기본 운영으로 잡지 않는다.

### 11.1 막혔을 때의 처리

| 실제 막힘 | 우선 확인할 것 | 진행 방법 |
| --- | --- | --- |
| KVM 부팅 실패 | 세션 권한, 실제 실행 오류, 커널·이미지·CPU 구성 | 원인 분리 후 검증 가능한 부팅 방식 또는 머신 선택 |
| 메모리 부족·강제 종료 | 최대 RSS, 가용 RAM, swap, 동시 작업 | 순차 실행, 자원 여유 확보, 실행 머신 조정 |
| ROI가 없거나 비정상 종료 | workload 명령, 입력 경로, ROI 계측·이벤트 | 해당 사례를 실패로 표시하고 원인을 고침 |
| 필수 통계 누락 | CPU 모델·전환 후 경로·캐시 모델·dump 선택 | 실제 데이터에 맞는 매핑 수정; 0 대체로 통과시키지 않음 |
| 전력 합계 불일치 | 부모/자식 중복, uncore 누락, 코어 집계·누설 정책 | 구성요소 범위와 매핑을 교정 |
| 이름·면적·온도 이상 | 단위, 블록 대응, 배치, 냉각·물성 | 원시 입력과 대조하여 교정 |
| 결과 재사용 불가 | 소스·패치·자원·설정·정책 해시 차이 | 다른 실행 버전으로 분리하고 필요한 단계만 재실행 |

과제의 `simsmall`·전체 ROI를 임의로 줄여 얻은 결과를 최종 실험으로 대체하지 않는다. 작은 입력이나 짧은 구간은 명시적으로 개발용 확인에만 사용한다.

## 12. 실행 상태와 변경 관리

실행 상태의 제안 값은 `planned`, `running`, `gem5_done`, `mcpat_done`, `hotspot_done`, `validated`, `failed`다. 각 단계의 명령·종료 코드·오류 원인·산출물을 기록한다. 마지막 도구가 종료했더라도 의미·합계·단위 검사를 통과해야 `validated`가 된다.

| 변경 종류 | 갱신할 기록 | 다시 확인할 범위 |
| --- | --- | --- |
| 외부 소스·패치·빌드 옵션 | 소스/패치/바이너리 해시, 환경 기록 | 영향받은 기본 검증과 기준 통합 사례 |
| CPU·캐시·클록·메모리 | 기준 구성, 실제 config | 영향받은 gem5 이후 결과 |
| 통계 매핑·McPAT 조건 | 매핑 표·XML·모델 조건 | 동일 원시 ROI에서 전력 이후 단계 |
| 열 블록·floorplan·냉각 | 열 설정·배치 규칙·해시 | 동일 전력의 온도 이후 단계 |
| 수집·정규화·그림 | 분석 코드·결과표 버전 | 해당 후처리; 원시 실험 재실행 필요 여부 판단 |

원시 데이터를 충분히 보관하면 후처리 수정 때문에 모든 시뮬레이션을 다시 돌리는 일을 줄일 수 있다. `fetch_sources.py`는 다운로드 도구이며, 현재 패치된 checkout을 초기화하거나 업데이트하는 명령으로 사용하지 않는다.

## 13. 바로 사용할 작업 체크리스트

### 완료로 유지할 항목

- [x] WSL·CPU·메모리·기본 빌드 환경 확인.
- [x] 세 도구의 출발 소스·기준 버전 선택.
- [x] gem5 X86 빌드와 Hello 기본 실행 확인.
- [x] McPAT 호환성 처리와 Penryn 출력 확인.
- [x] HotSpot 경고 수정·사용자 WSL 재빌드·예제 결과 동일 확인.
- [x] 5개 구성 × 4개 workload의 실험 목록 초안 준비.
- [x] WSL 프로젝트의 Git 초기화·원격 주소 등록·기존 `main` 이력 연결 확인.
- [x] M0 문서 게시(`e46a551`)와 호환성 패치 보존(`10f75c8`) 확인.
- [x] HotSpot 체크섬 13개·두 패치 역적용 가능 검사 통과.

### 지금 착수할 항목

- [x] 실제 완료 상태를 반영한 README·상세 계획 수정본을 준비했다.
- [x] README·상세 계획과 호환성 패치의 GitHub 반영을 확인했다.
- [x] 소스·패치 목록, 실험 목록과 두 준비 스크립트를 저장소에 추가할 변경을 준비했다.
- [ ] A/B/C 담당자를 정한다.
- [ ] 실제 WSL 파일에 근거한 환경·소스·패치 기록을 보완한다.
- [ ] 실제 checkout HEAD·추가 diff·실행 파일 해시·빌드 옵션을 최종 대조한다.
- [ ] PARSEC 커널·이미지·입력 후보를 실제로 확보·검증한다.
- [x] KVM 접근·API 버전 확인·빈 VM 생성이 가능한지 점검했다.
- [ ] 실제 guest 부팅 방식과 gem5의 KVM 실행을 검증한다.
- [ ] 기준 O3 구성과 고정 파라미터를 확정한다.
- [ ] `blackscholes_c1_w4`의 실제 config·ROI stats를 확보한다.
- [ ] 팀원 간 ROI·전력·온도 스키마와 필수 검사 항목을 합의한다.

### 이어서 수행할 항목

- [ ] gem5 → McPAT 매핑 표와 변환기를 구현한다.
- [ ] 같은 ROI의 칩·블록 전력과 합계를 검증한다.
- [ ] 블록 분할·배치·냉각 조건을 확정한다.
- [ ] McPAT → HotSpot 변환기와 실리콘 온도 수집을 구현한다.
- [ ] 첫 사례 전체 연결과 원시 자료 추적을 통과한다.
- [ ] 코어 수·폭 변경이 모든 단계에 반영되는지 확인한다.
- [ ] 네 workload·20개 고유 조합을 검증 완료한다.
- [ ] sweep별 정규화·그래프·원인 분석을 정리한다.
- [ ] glue code·재현 절차·보고서와 AI 사용 기록을 준비한다.

### 첫 통합 사례의 최종 완료 조건

- [ ] 지정 PARSEC 버전·simsmall·worker 설정을 확인했다.
- [ ] 전체 ROI를 O3로 실행했고, 부팅·준비 활동이 측정에 섞이지 않았다.
- [ ] 성능 시간과 전력 활동 통계가 같은 구간을 나타낸다.
- [ ] gem5의 실제 하드웨어 설정이 McPAT 입력에 전달된다.
- [ ] 선택한 누설 모델과 runtime dynamic으로 칩 전력을 계산했다.
- [ ] 중복 없는 열 블록 전력의 합이 정의한 칩 전력과 맞는다.
- [ ] 블록 이름·면적·길이·온도 단위와 배치를 검증했다.
- [ ] 실리콘 블록의 정상상태 온도를 추출했다.
- [ ] 원시 파일·명령·종료 코드·소스·패치·자원·정책을 보관했다.
- [ ] 다른 팀원이 입력부터 최종 지표까지 추적할 수 있다.

## 14. 근거와 참고 자료

문서의 완료 상태는 실행 로그에, 과제 요구사항은 제공된 PDF에 근거한다. 아직 정하지 않은 수치와 구현 파일은 계획으로 표시했다. 공식 문서의 최신 예제를 사용할 때에도 채택한 고정 버전의 API·소스와 대조한다.

[^assignment]: 수업에서 제공한 `Project.pdf`, p.2–5 및 p.8. Project 1 연결 목표·glue code 제출, PARSEC·sweep·지표, 분석 요구, P1+P2 보고서 6페이지·AI 사용 정책을 확인했다. p.4의 고정 4-wide/4-core는 예시이며 정상상태 온도의 집계 방식을 최고값으로 강제하지 않는다.

[^logs]: 대화에서 사용자가 제공한 WSL 환경 출력, gem5 빌드·`--build-info`·Hello/통계 출력, McPAT Penryn 출력, HotSpot 패치 적용·재빌드·원본/수정본 비교 로그. 기록 시점의 값이며 현재 가용 자원을 실시간으로 조사한 결과는 아니다. Git 게시 근거는 아래 게시 이력에서 별도로 확인했다.

[^git-history]: 사용자 WSL의 push·상태·체크섬·`git apply --reverse --check` 출력과 원격 `main`을 대조했다. [M0 문서 — e46a551](https://github.com/seokjun4321/multicore-computing-project/commit/e46a55178ef056e5cd7d6693a5b7c68ec8796893), [패치 보존 — 10f75c8](https://github.com/seokjun4321/multicore-computing-project/commit/10f75c861472c8613be89dc4780ff7dd05f51e1e), [소스·실험 기본 파일 — 94d194a](https://github.com/seokjun4321/multicore-computing-project/commit/94d194a3133c9db03933a57d776205388511d52e). 이 문서에서 원격 게시를 완료로 표시한 범위는 해당 세 커밋이다.

[^starter]: 앞서 준비한 시작 패키지에서 `sources.lock.json`, `configs/experiments.json`, `check_env.py`, `fetch_sources.py`를 `problem1/`에 배치했다. 소스·실험 메타데이터를 갱신했으며 두 스크립트의 동작은 유지했다. 실험 목록의 `result_directory`는 구성별 기본 경로이고, 향후 실행기는 그 아래에 고유 `run_id`를 붙여 각 시도의 원시 결과를 보존한다. 목록은 실행 가능한 gem5 구성과 구분한다.

[^hotspot-check]: 앞서 전달한 `hotspot-warning-fix.zip`의 README·패치·검증 기록. 사용자 실행 기록은 `problem1/results/hotspot-warning-fix-crDqTBns/`에 저장됐다. 지원 환경의 별도 경계값 검사와 사용자 WSL의 적용·기본 예제 검증을 구분했다.

[^gem5-output]: [gem5 공식 문서 — Understanding gem5 statistics and output](https://www.gem5.org/documentation/learning_gem5/part1/gem5_stats/). `config.ini`/`config.json`의 실제 구성과 `stats.txt`의 활동 통계를 구분하는 근거. [사용한 릴리스](https://github.com/gem5/gem5/releases/tag/v24.1.0.3).

[^parsec]: [선택한 gem5 태그의 x86 PARSEC 예제](https://github.com/gem5/gem5/blob/v24.1.0.3/configs/example/gem5_library/x86-parsec-benchmarks.py), [gem5-resources의 PARSEC 레시피](https://github.com/gem5/gem5-resources/tree/stable/src/parsec). 후보 커널·이미지 식별자와 실행 흐름의 참고 자료이며 실제 자원 다운로드·O3 실행 성공을 대신하지 않는다.

[^mcpat]: [HewlettPackard/McPAT 공식 저장소와 README](https://github.com/HewlettPackard/mcpat). XML의 구성·활동 통계 입력, 계층적 출력, 동일/서로 다른 구성요소의 집계 의미를 확인하는 자료.

[^hotspot-format]: [HotSpot 공식 저장소](https://github.com/uvahotspot/HotSpot), [공식 File Types 문서](https://github.com/uvahotspot/HotSpot/wiki/File-Types). Floorplan의 이름·길이·좌표와 power trace의 블록별 W 입력 형식을 확인하는 자료.
