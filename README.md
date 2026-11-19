# Multicore Computing Project

멀티코어컴퓨팅 수업의 **3인 팀 프로젝트**입니다. gem5, McPAT, HotSpot을 연결해 멀티코어 Out-of-Order 프로세서의 **성능·전력·온도**를 평가하고, 이를 바탕으로 아키텍처 개선안을 실험합니다.

현재는 **Project 1의 평가 흐름을 먼저 완성하는 것**을 우선 목표로 진행합니다.

> **진행 상태 — 2026-11-19: 세 도구의 개별 준비 완료, M1 자원 확보 착수**
>
> 사용자 WSL에서 gem5 빌드·Hello 실행, McPAT Penryn 출력, HotSpot 경고 수정·재빌드·예제 결과 동일 확인까지 진행했습니다. PARSEC O3 실행, gem5 → McPAT / McPAT → HotSpot glue code와 통합 실험은 아직 구현·검증 전입니다.

**상세 계획:** [Project 1 진행 현황과 M0–M8 실행 계획](docs/PROJECT1_STATUS_AND_PLAN.md). 아래 M0는 확인한 실행 증거와 남은 기록 작업을 정리합니다.

## M0. 실행 환경과 재현 기준 정리

기준일: **2026-11-19 (한국 시간)**. 아래 실행 상태는 사용자가 공유한 WSL 로그를 근거로 한다. README·상세 계획·`.gitignore`는 `e46a551`에서, McPAT·HotSpot 패치와 검증 자료는 `10f75c8`에서, 소스·실험 목록과 준비 스크립트는 `94d194a`에서 GitHub `main`에 반영됐다. 사용자 로그와 원격 커밋을 대조했고, 추가 WSL 점검에서 세 external checkout의 HEAD도 기준과 일치했다. 실행 파일·추가 변경·빌드 기록을 보완하면서 M1 자원 확보를 진행한다.

**확인한 게시 이력:** [M0 문서 — e46a551](https://github.com/seokjun4321/multicore-computing-project/commit/e46a55178ef056e5cd7d6693a5b7c68ec8796893), [호환성 패치 — 10f75c8](https://github.com/seokjun4321/multicore-computing-project/commit/10f75c861472c8613be89dc4780ff7dd05f51e1e), [소스·실험 기본 파일 — 94d194a](https://github.com/seokjun4321/multicore-computing-project/commit/94d194a3133c9db03933a57d776205388511d52e).

### 현재 완료한 범위

| 항목 | 확인한 내용 | 상태 |
| --- | --- | --- |
| 실행 환경 | WSL2 Ubuntu 24.04.4, x86_64, Python 3.12.3, g++ 13.3.0, SCons 4.5.2 | 확인 완료 |
| Git 연결·게시 | `main`의 원격 추적, M0 문서·패치·소스/실험 기본 파일 push | `94d194a`까지 반영 확인 |
| 패치 보존 | HotSpot 체크섬 13개 통과, 두 패치의 역적용 가능 검사 통과, 원본 바이트 보존 속성 설정 | 저장소에 보존 완료 |
| gem5 | X86 빌드, `--build-info`, Hello 실행과 설정·통계 출력 | 기본 검증 완료 |
| McPAT | 호환성 수정 진행 후 Penryn 예제의 면적·전력 출력 | 기본 출력 확인 완료 |
| HotSpot | 패치 적용, 전체 재빌드, 경고 0, 수정 전후 예제 온도 파일 동일 | 기본 검증 완료 |
| 실험 목록 | 5개 하드웨어 설정 × 4개 workload | 설계 초안 준비 |
| PARSEC·O3·glue code | 실제 ROI 구성과 두 도구 간 변환 | 구현·통합 검증 전 |

gem5 Hello, McPAT Penryn, HotSpot EV6/gcc는 서로 다른 독립 예제다. 해당 예제의 시간·전력·온도를 하나의 프로젝트 실험 결과로 합쳐 해석하지 않는다. `experiments.json`도 실행 가능한 gem5 구성 파일이 아닌 실험 목록이다.

사용자 WSL에서 `/dev/kvm` 읽기·쓰기, `KVM_API_VERSION=12`, `KVM_CREATE_VM=OK`를 확인했다. 이는 기본 KVM 요청의 성공이며 실제 guest 부팅·CPU 전환은 후속 검증 대상이다. 환경 기록은 `problem1/results/m1-check-0mMg6qr2/environment.json`에 저장됐다. 기존 빌드·기본 예제 검사는 완료로 유지하고, 새 변경이나 오류가 생겼을 때 필요한 범위만 다시 확인한다.

### 재현할 upstream 기준

| 도구 | 버전·용도 | 기준 commit |
| --- | --- | --- |
| [gem5](https://github.com/gem5/gem5) | v24.1.0.3 | `b9da2bfe1e21f6efa2730edd4e80e58c5d965458` |
| [McPAT](https://github.com/HewlettPackard/mcpat) | 1.3 계열 | `74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c` |
| [HotSpot](https://github.com/uvahotspot/HotSpot) | 7.0 계열 | `f18831e48cef5d62580585cca0d7fab6c71bc3cc` |
| [gem5-resources](https://github.com/gem5/gem5-resources) | 선택적 이미지 제작 레시피 참고 | `672d04917020934d452b2e767e97875c34693dee` |

정상 동작 상태는 **upstream commit + 적용 패치 + 빌드 옵션**의 조합으로 기록한다. 레시피 커밋은 실제 실행 이미지의 버전·체크섬을 대신하지 않는다.

### 적용 변경과 기록 위치

아래 경로는 사용자 WSL의 저장소 최상위 `~/multicore-computing-project` 기준이다. `patches/`의 두 패치와 HotSpot 검증 묶음은 Git에 보존했다. `external/`의 소스·빌드와 `results/`의 사용자 실행 결과는 `.gitignore`로 제외해 로컬에 유지한다.

| 항목 | 변경·증거 | 경로 또는 확인할 기록 |
| --- | --- | --- |
| gem5 Hello 설정 | `simple_checked.py`의 용량 일치 및 시각화 준비; 본실험 메모리 모델과 구분 | `problem1/external/gem5/configs/learning_gem5/part1/simple_checked.py` |
| gem5 검증 출력 | Hello 정상 종료와 config/stats 생성 | `problem1/results/smoke_hello_checked/` |
| McPAT 호환성 수정 | `compute_penalty()` 반환형 정리, 불필요한 `Wire wreset();` 선언 제거 | `problem1/patches/mcpat-gcc-compat.patch` |
| McPAT 예제 출력 | Penryn 2코어, Runtime Dynamic 36.1433 W, Total Leakage 9.27425 W | `problem1/results/smoke_mcpat/mcpat.txt` |
| HotSpot 경고 수정 | 입력 읽기 결과·문자열 길이 검사 및 관련 경계 처리 | `problem1/patches/hotspot-warning-fix/hotspot-input-validation.patch` |
| HotSpot 적용 기록 | 원본/수정본 예제, 재빌드 로그, 요약 | `problem1/results/hotspot-warning-fix-crDqTBns/` |

사용자가 공유한 HotSpot 최종 요약:

```text
HOTSPOT_BUILD_EXIT=0
HOTSPOT_WARNING_COUNT=0
HOTSPOT_SMOKE_EXIT=0
STEADY_COMPARE=IDENTICAL
CHIP_HOTTEST_BLOCK=IntReg_1
CHIP_TMAX_K=343.01
CHIP_TMAX_C=69.86
STEADY_SHA256=1a5b1b8a12a4d76d9784b6e862253d70687dd043eb6c7adf79e0aa22ab001b13
```

HotSpot은 `SUPERLU=0`, `-O3`, `-D_FORTIFY_SOURCE=2`와 `-Werror=unused-result`, `-Werror=format-overflow`, `-Werror=format-truncation`을 적용해 빌드했다. 위 SHA-256은 예제 `.steady` 파일의 값이며 패치나 실행 파일의 해시가 아니다.

추가 입력·경계값 검사 22개는 패치 제작 환경의 GCC 14.2에서 통과했다. 사용자의 WSL 로그는 재빌드와 기본 예제 비교를 확인한 자료다. 이전 McPAT 메시지에는 출력 본문만 있어, 실행 종료 코드 자체는 별도로 확인되지 않았다.

### M0에서 남은 확인

- [x] 사용자 WSL 프로젝트의 Git 초기화와 `origin/main` 추적을 완료했다.
- [x] M0 문서를 `e46a551`, 호환성 패치를 `10f75c8`로 push하고 동기화 상태를 확인했다.
- [x] HotSpot 묶음의 체크섬 13개와 두 패치의 `git apply --reverse --check`가 통과했다.
- [x] 두 패치의 경로·기준 upstream commit·SHA-256을 `problem1/sources.lock.json`에 기록했다.
- [x] 실제 gem5·McPAT·HotSpot checkout HEAD가 위 upstream 기준과 일치함을 확인했다.
- [ ] 패치 외의 로컬 변경과 Hello 설정을 확인하고, 재현에 필요한 변경을 보존한다.
- [ ] 세 실행 파일의 SHA-256을 실제 WSL 파일에서 계산해 기록한다.
- [ ] 세 도구의 검증한 빌드 명령·옵션·컴파일러와 원시 로그 위치를 기록한다.
- [x] README 수정본에 실제 환경·개별 도구 검증 결과를 반영한다.
- [ ] 남은 실제 환경·빌드 기록을 정리해 저장소에 반영한다.

아래는 **사용자 WSL의 저장소 최상위에서 실행할 읽기 전용 확인 예시**다. 원격 설정이나 소스를 변경하지 않는다.

```bash
git remote -v
git status --short --branch
git rev-parse HEAD
for tool in gem5 mcpat hotspot; do
  git -C "problem1/external/$tool" rev-parse HEAD
done
sha256sum problem1/patches/mcpat-gcc-compat.patch \
  problem1/patches/hotspot-warning-fix/hotspot-input-validation.patch
sha256sum problem1/external/gem5/build/X86/gem5.opt \
  problem1/external/mcpat/mcpat problem1/external/hotspot/hotspot
```

게시한 패치의 해시는 [sources.lock.json](problem1/sources.lock.json)의 `patches`에 기록했다. 역적용 가능 검사는 현재 소스에 패치가 대응함을 확인하지만, 다른 수정이 없거나 HEAD가 기준 commit과 같다는 보장은 아니다. `.gitattributes`의 `-text`는 패치와 HotSpot 묶음의 줄바꿈 자동 변환을 막아 체크섬을 유지한다. `fetch_sources.py`는 새 환경의 소스 준비용이며, 기존 checkout에 로컬 변경이 있으면 수정 없이 중단한다.

**M0 완료 기준:** 다른 팀원이 어떤 공식 소스에 어떤 패치와 빌드 옵션을 적용했는지 추적할 수 있고, 로컬 실행 증거와 GitHub에 남긴 기록의 관계가 확인돼 있다.

### 다음 단계: M1 → M2

| 단계 | 작업 | 완료 기준 |
| --- | --- | --- |
| M1 | PARSEC 커널·이미지·입력 확보, 버전·SHA-256 기록, 부팅·ROI 지원 확인 | 실제 실행 자원과 네 workload의 `simsmall`·ROI 지원을 확인 |
| M2 | `blackscholes / simsmall / c1_w4 / worker 1`의 과제용 O3 구성·실행 | 전체 ROI의 실제 config, stats, 실행 로그, simulated time 확보 |

**현재 실행 안내:** [M1 커널·PARSEC 이미지 확보](problem1/docs/M1_RESOURCE_PREPARATION.md). 기본 자원 조회 서비스의 HTTP 410에 대응해 고정한 공식 이전 자원 목록의 배포 파일을 직접 확보하고, 최종 MD5와 SHA-256을 확인하는 스크립트를 추가했다. 자원 확보 완료와 실제 부팅 검증은 별도로 기록한다.

**아키텍처 파라미터 안내 원칙:** 첫 부팅 구성을 포함해 CPU·폭·캐시·메모리·클록 값을 입력하거나 바꾸기 전에 「아키텍처 파라미터 설정 단계」라고 명시한다. 값·단위·선택 이유·고정/변경 여부와 부팅용 임시값/본실험값을 설명한다. 이번 자원 확보 스크립트가 처리하는 값은 다운로드 URL·저장 경로·파일 크기·체크섬이다.

기록된 자원 후보는 `x86-linux-kernel-4.19.83` v1.0.0과 `x86-parsec` v1.0.0이며, 실제 다운로드·부팅·O3 호환성은 확인해야 한다. M2 산출물을 기준으로 gem5 → McPAT XML 변환과 McPAT → HotSpot 전력·floorplan 변환을 구현한다.

## 1. 프로젝트 범위

| 구분 | 목표 | 주요 작업 |
|---|---|---|
| **Project 1** | 성능·전력·온도 평가 흐름 구축 | gem5 → McPAT → HotSpot 연결, 코어 수·명령어 처리 폭 변화 실험, 결과 분석 |
| **Project 2** | 기존 아키텍처 기법 구현 및 개선 | 기법 선정, 기존 방식의 한계 분석, 개선안 구현, 동일 조건에서 비교 |

과제 요구사항은 수업의 `Project.pdf`를 기준으로 합니다. Project 1을 먼저 검증한 뒤, 같은 평가 흐름을 Project 2에 활용합니다.

## 2. Project 1 평가 흐름

| 단계 | 도구 및 구현 대상 | 입력 | 산출물 |
|---|---|---|---|
| 성능 시뮬레이션 | gem5 | CPU·캐시·메모리 설정, PARSEC 워크로드 | ROI 실행 시간, 하드웨어 설정, 활동 통계 |
| 전력 평가 | McPAT 및 변환 코드 | gem5 설정·ROI 통계를 반영한 XML | 평균 동적·누설 전력, 블록별 전력·면적 |
| 온도 평가 | HotSpot 및 변환 코드 | 블록별 전력, floorplan, 냉각 조건 | 정상상태 블록별 온도 |
| 결과 분석 | 수집·시각화 코드 | 실행별 성능·전력·온도 | CSV, 비교 그래프, 분석 근거 |

직접 구현할 핵심은 **gem5 설정·통계 → McPAT 입력**과 **McPAT 출력 → HotSpot 입력**의 변환 코드입니다. 실제 출력 형식을 확인한 후 구현하며, 세 도구가 같은 하드웨어와 측정 구간을 나타내도록 검증합니다.

## 3. 소스 및 실행 자원

별도로 배포된 수업용 시작 소스가 없어, 아래 공개 저장소를 출발점으로 사용합니다.

### 도구 소스

| 도구 | 소스 저장소 | 사용한 기준 버전 |
|---|---|---|
| gem5 | [gem5/gem5](https://github.com/gem5/gem5) | `v24.1.0.3` |
| McPAT | [HewlettPackard/mcpat](https://github.com/HewlettPackard/mcpat) | README의 1.3 버전 기준 |
| HotSpot | [uvahotspot/HotSpot](https://github.com/uvahotspot/HotSpot) | 7.0 계열 |
| gem5 Resources | [gem5/gem5-resources](https://github.com/gem5/gem5-resources) | 이미지 제작 방법·자원 참고용 |

[problem1/sources.lock.json](problem1/sources.lock.json)에 아래 commit과 적용할 패치를 기록했습니다. **각 도구의 개별 예제는 확인했으며, 같은 PARSEC 실행을 연결한 통합 호환성은 검증 예정입니다.** 사용자 WSL의 실제 checkout과 패치 상태는 M0에서 이 기준과 대조합니다.

| 도구 | 고정할 commit |
|---|---|
| gem5 | `b9da2bfe1e21f6efa2730edd4e80e58c5d965458` |
| McPAT | `74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c` |
| HotSpot | `f18831e48cef5d62580585cca0d7fab6c71bc3cc` |
| gem5 Resources — 선택 사항 | `672d04917020934d452b2e767e97875c34693dee` |

### PARSEC 소스·입력·이미지

우선 gem5의 x86 Full-System PARSEC 예제를 활용하는 경로를 검토합니다.

- **벤치마크 소스 참고:** [darchr/parsec-benchmark](https://github.com/darchr/parsec-benchmark). gem5 공식 튜토리얼에서 사용하는 ROI 계측용 소스이며, 저장소는 PARSEC 3.0 beta 기반임을 명시합니다.
- **이미지 제작·구성 참고:** [gem5 Resources의 PARSEC 디렉터리](https://github.com/gem5/gem5-resources/tree/stable/src/parsec).
- **선택한 gem5 버전의 실행 예제:** [x86-parsec-benchmarks.py](https://github.com/gem5/gem5/blob/v24.1.0.3/configs/example/gem5_library/x86-parsec-benchmarks.py).

해당 gem5 예제에서 사용하는 자원 후보는 다음과 같습니다.

| 자원 | ID | 자원 버전 |
|---|---|---|
| 커널 | `x86-linux-kernel-4.19.83` | `1.0.0` |
| PARSEC 디스크 이미지 | `x86-parsec` | `1.0.0` |

소스 코드, `simsmall` 입력 데이터, 실행용 디스크 이미지는 각각 확보 여부를 확인해야 합니다. 소스 저장소를 clone하는 것만으로 입력 데이터와 실행 이미지까지 준비되지는 않습니다. 자원 다운로드 후에는 PARSEC 버전, 네 워크로드, 입력 크기, ROI 지원을 확인하고 체크섬을 기록합니다.

**예제의 측정 CPU 기본값은 TIMING이므로, 과제의 OoO 조건에 맞게 O3로 변경해야 합니다.** 커널·이미지의 실제 다운로드와 O3 실행은 아직 검증하지 않았습니다.

## 4. 실행 환경

개별 도구를 검증한 실행 환경은 다음과 같습니다. 자원 수치는 사용자가 공유한 로그 시점의 값입니다.

| 확인 항목 | 확인한 내용 |
|---|---|
| OS·가상화 | WSL2 Ubuntu 24.04.4 LTS, x86_64 |
| CPU | Intel Core i7-1165G7, 4코어·8논리 CPU |
| WSL 메모리 | 약 7.6 GiB RAM, 약 2 GiB swap |
| 빌드 도구 | Python 3.12.3, g++ 13.3.0, SCons 4.5.2 |
| 작업 경로 | `~/multicore-computing-project/problem1` |
| KVM | `/dev/kvm` 존재·gem5 지원 빌드 확인; 최신 접근 권한과 실제 부팅은 미검증 |
| 실제 디스크 여유 | 당시 Windows C: 약 371 GiB; 대용량 이미지 다운로드 전 재확인 |

x86은 여기서 선택한 **시뮬레이션 대상**입니다. 과제 문서가 호스트 PC를 x86으로 제한한 것은 아닙니다. KVM 가속을 활용하는 경로는 호스트와 게스트 아키텍처의 일치 및 KVM 지원 여부를 추가로 확인해야 합니다.

현재 WSL에서 세 도구의 개별 기본 검증까지 진행했습니다. VirtualBox를 추가 구성할 필요는 없습니다. PARSEC의 실제 부팅 방식은 M1에서 검증하며, 첫 O3 실행의 소요 시간과 메모리 사용량을 측정한 뒤 전체 실험 일정과 동시 실행 수를 정합니다. Linux 가상 디스크에 표시된 약 1 TB는 실제 Windows 디스크의 여유 공간과 구분합니다.

## 5. 저장소 구성 계획

문서·호환성 패치와 함께 소스 목록·실험 목록·두 준비 스크립트를 관리합니다. 아래 표의 구성·변환 코드와 실험 결과 생성은 후속 작업입니다.

| 경로 | 용도 |
|---|---|
| `README.md` | 프로젝트 소개, M0 증거와 남은 작업, 협업·실행 안내 |
| `docs/PROJECT1_STATUS_AND_PLAN.md` | 완료 현황, M0–M8 상세 계획, 입출력 계약과 검증 기준 |
| `problem1/sources.lock.json` | 도구 소스 버전 및 자원 후보 |
| `problem1/configs/experiments.json` | 20개 실험의 설계 목록; 실행 가능한 gem5 설정 파일은 아님 |
| `problem1/configs/` | gem5·McPAT·HotSpot 설정 추가 예정 |
| `problem1/scripts/check_env.py` | 현재 실행 환경을 JSON으로 기록 |
| `problem1/scripts/fetch_sources.py` | 새 환경에서 고정한 upstream 소스 확보 |
| `problem1/scripts/` | 변환·실험·분석 코드 추가 예정 |
| `problem1/patches/` | McPAT·HotSpot 호환성 패치와 HotSpot 검증 자료 |
| `problem1/external/` | 내려받은 외부 도구 소스 |
| `problem1/results/` | 실행별 설정, 원시 로그, 전력·온도 출력 |
| `problem1/figures/` | 보고서에 사용할 비교 그래프 |
| `problem2/` | 선정한 기법의 구현, 개선안 및 diff |
| `docs/` | 공통 실험 조건, 진행 기록, 보고서 자료 |

외부 소스, 대용량 이미지, 빌드 산출물, 원시 실행 결과는 별도 관리하고, 재현에 필요한 설정·스크립트·소스 revision과 정리된 결과를 저장소에 기록합니다.

## 6. 시작하기

**이미 세 도구를 빌드한 환경:** 남은 소스·실행 파일·빌드 기록을 정리하면서 M1의 PARSEC 자원 검증으로 진행합니다. 아래 소스 다운로드 절차는 새 팀원이나 새 환경을 위한 안내입니다.

### 저장소 준비

새 팀원은 이 저장소를 clone하면 `problem1/sources.lock.json`, 실험 목록과 두 준비 스크립트를 함께 받습니다. 기존 시작 ZIP을 다시 복사할 필요는 없습니다. `external/`과 `results/`는 Git에 포함하지 않으므로 각 실행 환경에서 준비합니다.

아래 명령은 **저장소 최상위 디렉터리의 Linux 터미널**에서 실행합니다. 두 준비 스크립트에는 **Python 3.8 이상과 Git**이 필요합니다. gem5 등 각 도구의 빌드 의존성은 선택한 버전에 맞춰 별도로 준비합니다.

### 환경 점검

```bash
mkdir -p problem1/results/m0
python3 problem1/scripts/check_env.py --output problem1/results/m0/envcheck.json
```

실제 실험에 사용할 머신에서 실행합니다. 기존 출력 파일을 갱신할 때는 `--overwrite`를 추가합니다. 이 JSON은 Git에서 제외되는 로컬 기록이며, 팀 공유용 요약은 환경 문서에 반영합니다. 디스크 값은 명령을 실행한 파일시스템의 용량이므로 WSL에서는 Windows 물리 디스크의 여유 공간도 별도로 확인합니다. KVM 항목은 접근 권한 점검이며 실제 부팅·ROI 성공 여부는 M1·M2에서 확인합니다.

### 소스 다운로드

먼저 다운로드 계획을 확인합니다.

```bash
python3 problem1/scripts/fetch_sources.py --dry-run
```

공통 실행 머신에 세 도구를 모두 준비하려면 다음 명령을 사용합니다.

```bash
python3 problem1/scripts/fetch_sources.py
```

담당 도구만 준비하려면 다음 중 해당 명령을 사용합니다.

```bash
# A: gem5
python3 problem1/scripts/fetch_sources.py --only gem5

# B: McPAT
python3 problem1/scripts/fetch_sources.py --only mcpat

# C: HotSpot
python3 problem1/scripts/fetch_sources.py --only hotspot
```

기본 다운로드 경로는 `problem1/external/`입니다. gem5 Resources가 필요하면 `--only gem5-resources`로 별도 다운로드합니다.

이 스크립트는 기록된 commit의 소스를 가져옵니다. 빌드와 호환성 패치 적용은 별도 단계이며, 커널·이미지 다운로드와 변환 코드 실행도 후속 작업입니다. 기존 checkout의 HEAD가 기준과 다르거나 수정·미추적 파일이 있으면 중단합니다. 현재 패치·빌드된 사용자 환경에서는 이 다운로드 명령을 다시 실행할 필요가 없습니다. 현재 개별 검증 결과는 M0에 정리했고, 과제용 실험 명령은 M1·M2에서 확정합니다.

## 7. Project 1 실험 설계

### 공통 조건

| 항목 | 설정 |
|---|---|
| CPU | Out-of-Order, gem5 O3 |
| 벤치마크 | PARSEC 3.0 |
| 워크로드 | `blackscholes`, `canneal`, `freqmine`, `streamcluster` |
| 입력 | `simsmall` |
| 측정 구간 | ROI 전체; 부팅·초기화 구간 제외 |
| 코어 수 실험 | 1·4·8코어, fetch/issue/commit 폭 4로 고정 |
| 폭 실험 | fetch/issue/commit 폭 2·4·8, 코어 수 4로 고정 |

두 실험에서 사용할 고정값을 각각 **4-wide와 4코어**로 선택한 초기 설계입니다. fetch·issue·commit은 같은 폭으로 변경합니다. decode·rename·dispatch 등 나머지 폭은 값을 명시하고, 함께 변경한다면 변경 이유를 기록합니다.

### 고유 하드웨어 설정

| 설정 ID | 코어 수 | fetch / issue / commit 폭 | worker 수 계획 | 비교에서의 역할 |
|---|---:|---:|---:|---|
| `c1_w4` | 1 | 4 / 4 / 4 | 1 | 코어 수 실험 기준 |
| `c4_w4` | 4 | 4 / 4 / 4 | 4 | 두 실험에서 공통 사용 |
| `c8_w4` | 8 | 4 / 4 / 4 | 8 | 코어 수 증가 비교 |
| `c4_w2` | 4 | 2 / 2 / 2 | 4 | 폭 실험 기준 |
| `c4_w8` | 4 | 8 / 8 / 8 | 4 | 폭 증가 비교 |

**고유 설정 5개 × 워크로드 4개 = 총 20개 실험**입니다. `c4_w4`는 나머지 조건까지 동일할 때 두 비교에서 재사용합니다. 검증 및 재실행은 별도로 발생할 수 있습니다.

worker 수를 코어 수에 맞추는 것은 팀의 제안된 실험 정책입니다. 프로그램별 worker 설정과 추가 스레드 동작을 로그로 확인합니다.

전체 실험 전에는 클럭, ROB/IQ, 캐시·메모리·인터커넥트, 공정·전압, floorplan 구성 규칙과 냉각 조건을 공통 설정으로 확정합니다. 코어 수에 따라 달라지는 자원은 그 변경 규칙을 명시합니다.

### 측정 지표

| 지표 | 정의 |
|---|---|
| 코어 수에 따른 speedup | 같은 워크로드의 `T(1, 4) / T(N, 4)` |
| 폭에 따른 speedup | 같은 워크로드의 `T(4, 2) / T(4, W)` |
| 평균 전력 | 칩 전체 runtime 동적 전력 + 누설 전력, W |
| 정상상태 온도 | 실리콘 블록 중 정상상태 최대 온도, °C |

`T(N, W)`는 N코어·W-wide 설정에서 측정한 **gem5 ROI의 simulated execution time**입니다. 호스트 PC의 실제 대기 시간은 실행 비용 기록에만 사용합니다.

대표 온도를 블록별 정상상태 최대값으로 정하는 것은 팀의 초기 정의입니다. 모든 실험에 같은 정의를 적용하며, 시간에 따른 순간 최고 온도와 구분합니다.

전력은 McPAT의 runtime 동적 전력과 선택한 누설 전력 모델로 계산합니다. Peak Dynamic/TDP를 ROI 평균 전력으로 사용하지 않으며, 상위 블록과 하위 블록 전력을 중복 합산하지 않습니다. 최초 온도 평가는 고정 누설 전력을 포함한 ROI 평균 블록 전력을 입력으로 사용합니다.

## 8. 3인 역할 분담안

담당자 이름은 팀 내 협의 후 추가합니다.

| 담당 | 주요 책임 | 다음 담당자에게 전달할 산출물 |
|---|---|---|
| **A — gem5·PARSEC·통합** | 환경 구성, O3 설정, ROI 계측, 실험 실행 | `config.json` 또는 `config.ini`, ROI `stats.txt`, 실행 로그, ROI 시간, 측정 CPU 경로 |
| **B — McPAT** | 설정·통계 매핑, XML 생성, 전력·면적 검증 | 칩 dynamic/static/total 전력, 중복 없는 블록별 전력, 면적 근거 |
| **C — HotSpot·결과 정리** | floorplan, 전력 입력 매핑, 온도 평가, 그래프 | floorplan, 전력 입력, 온도 출력, 결과 표·그래프 |

공통 실행 환경의 개별 도구 검증은 진행한 상태입니다. A는 첫 실제 O3 ROI 자료를 확보하고, B는 gem5 통계와 McPAT XML의 매핑 표를, C는 블록 분할·floorplan·전력 합계 검증 규칙을 준비합니다. A→B는 측정 구간과 통계 이름을, B→C는 블록 이름·전력 단위·면적 정의를 먼저 합의합니다. 각자 환경을 구성하는 팀원은 같은 소스·패치 기준을 적용합니다.

## 9. 진행 순서와 완료 기준

- [x] 공개 소스 후보와 초기 실험 목록 정리
- [x] 소스·패치 목록, 실험 목록과 환경 점검·소스 다운로드 스크립트 준비
- [x] 공통 실행 머신의 WSL·CPU·메모리·빌드 환경 확인
- [x] gem5 X86 빌드·Hello 정상 실행 확인
- [x] McPAT 호환성 수정 후 Penryn 전력·면적 출력 확인
- [x] HotSpot 경고 수정·재빌드·수정 전후 예제 결과 동일 확인
- [x] 사용자 WSL 프로젝트의 Git 초기화와 기존 원격 `main` 이력 연결
- [x] M0 문서와 McPAT·HotSpot 패치를 GitHub `main`에 반영
- [ ] M0: 실제 checkout·실행 파일·빌드 기록을 최종 대조해 남은 재현 기록 보완
- [ ] M1: PARSEC 커널·디스크 이미지·입력 확보와 실제 부팅 검증
- [ ] `blackscholes / simsmall / c1_w4`의 O3 ROI 실행
- [ ] 같은 실행의 성능 → 전력 → 온도 연결
- [ ] `blackscholes / simsmall / c4_w4`로 설정 변경 반영 확인
- [ ] 나머지 워크로드·설정으로 확장하여 20개 결과 수집
- [ ] 비교 그래프·분석 정리
- [ ] Project 2 기법 선정 및 구현·개선 실험

첫 통합 실행은 다음 조건을 모두 확인하면 완료로 판단합니다.

1. 지정한 워크로드와 `simsmall` 입력의 ROI가 정상 종료된다.
2. ROI를 O3 CPU로 측정하고, 성능과 전력에 사용한 통계의 구간이 일치한다.
3. 코어 수와 fetch·issue·commit 폭이 gem5와 McPAT에 일관되게 반영된다.
4. 칩 전력과 중복 없이 분할한 HotSpot 블록 전력의 합이 일치한다.
5. floorplan의 블록명, 면적·길이 단위, 온도 단위를 확인한다.
6. 설정·로그·원시 출력과 도구 revision을 보존해 같은 실행을 재현할 수 있다.

## 10. 결과 기록 및 협업

실행별로 다음 정보를 남깁니다.

- 워크로드, 입력 크기, worker 수, 코어 수, 처리 폭
- 코드 commit, 도구·커널·이미지 버전 및 실행 명령
- gem5 설정·ROI 통계·실행 로그
- McPAT 입력 XML·출력, HotSpot 설정·floorplan·전력 입력·온도 출력
- ROI 시간, 정규화 speedup, 동적·누설·총 전력, 정상상태 대표 온도
- 실패 원인, 재실행 여부, 호스트 실행 시간

코어 수·폭 변화에 따른 speedup, 전력의 구성 요소와 dynamic/static 비중, 온도 변화를 함께 분석합니다. core·cache·interconnect 분류가 중복되지 않도록 집계 기준을 기록합니다.

작업 브랜치는 `feat/gem5-roi`, `feat/mcpat-mapping`, `feat/hotspot-flow`처럼 역할별로 나누고, 공통 설정이나 입출력 형식을 바꿀 때는 팀원 검토 후 반영하는 방식을 제안합니다.

## 11. 보고서 및 제출

- 보고서는 **Project 1과 Project 2를 합쳐 최대 6페이지**이며 그림·표를 포함합니다.
- Project 1은 평가 흐름을 연결하는 코드와 결과를 정리합니다.
- Project 2는 기존 기법과 개선안의 구현 변경분을 diff 중심으로 정리합니다.
- 최종 보고서는 팀이 직접 작성하며, AI 코딩 도구를 사용했다면 Conclusion에 사용 내용을 명시합니다.
- 제출 ZIP 이름은 `팀번호_이름1_이름2_이름3.zip` 형식을 따릅니다.
- 정확한 마감 시각과 최종 제출 조건은 iCampus 공지를 확인합니다.

## 12. 참고 자료

- 수업 `Project.pdf`: 프로젝트 개요 p.2, Project 1 요구사항·분석 p.3–5, Project 2 p.6–7, 보고서·제출 p.8
- [gem5 v24.1.0.3 릴리스](https://github.com/gem5/gem5/releases/tag/v24.1.0.3)
- [gem5 빌드 문서](https://www.gem5.org/documentation/general_docs/building) — 선택한 릴리스에 맞는 요구사항 확인
- [gem5 PARSEC 튜토리얼](https://www.gem5.org/documentation/gem5art/tutorials/parsec-tutorial)
- [gem5 v24.1.0.3 PARSEC 실행 예제](https://github.com/gem5/gem5/blob/v24.1.0.3/configs/example/gem5_library/x86-parsec-benchmarks.py)
- [McPAT 저장소 및 README](https://github.com/HewlettPackard/mcpat)
- [HotSpot 저장소 및 문서](https://github.com/uvahotspot/HotSpot)

외부 소스의 출처와 라이선스 고지를 유지하며, 자체 변환 코드와 도구 원본의 변경 사항을 구분해 관리합니다.
