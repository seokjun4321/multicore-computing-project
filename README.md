# 멀티코어 프로세서의 성능·전력·온도 분석

성균관대학교 멀티코어컴퓨팅 Project 1의 실험 코드와 결과입니다. gem5에서 네 개의 프로그램을 실행하고, 같은 측정 구간의 하드웨어 활동을 McPAT과 HotSpot에 전달해 실행 시간, 칩 평균 전력, 최고 정상상태 온도를 구합니다.

[보고서 초안](problem1/report/보고서-초안.md) · [20개 구성의 결과표](problem1/report/results/summary.csv) · [성능·전력·온도 도표](problem1/report/figures/p1-sweeps.pdf) · [구성요소별 전력 도표](problem1/report/figures/p1-component-power.pdf)

## 실험 구성

PARSEC 3.0 벤치마크의 `simsmall` 입력으로 `blackscholes`, `canneal`, `freqmine`, `streamcluster`를 실행했습니다. 각 프로그램이 지정한 측정 시작부터 종료까지의 전체 구간을 집계했습니다.

| 비교 항목 | 바꾸는 설정 | 고정하는 설정 | 속도 향상의 기준 |
| --- | --- | --- | --- |
| 코어 수 | 1, 4, 8코어 | 명령어 인출·발행·커밋 폭 4 | 같은 프로그램의 1코어, 폭 4 |
| 명령 처리 폭 | 인출·발행·커밋 폭을 함께 2, 4, 8로 설정 | 4코어 | 같은 프로그램의 4코어, 폭 2 |

공통인 4코어·폭 4를 한 번씩 실행하므로 프로그램별 5개, 총 20개 조합입니다. 속도 향상은 기준 실행 시간을 비교 대상 실행 시간으로 나눈 값입니다. [실험 설정](problem1/configs/experiments.json)

## 1. 실행 환경 준비

아래 명령은 Ubuntu 24.04의 Bash 기준입니다. 실험에는 x86-64 Linux와 현재 사용자가 읽고 쓸 수 있는 커널 가상화 장치 `/dev/kvm`이 필요합니다. 검증 환경은 Windows의 Linux용 하위 시스템 2에서 실행한 Ubuntu 24.04, Python 3.12.3입니다. 디스크 이미지 원본과 압축 파일에만 약 32 GiB가 필요하므로 소스, 빌드, 실행 결과를 위한 여유 공간도 확보합니다.

```bash
sudo apt update
sudo apt install -y git pre-commit build-essential scons m4 pkg-config curl ca-certificates \
  python3-dev python3-matplotlib zlib1g-dev libprotobuf-dev protobuf-compiler \
  libboost-all-dev libgoogle-perftools-dev libpng-dev libhdf5-dev \
  libelf-dev libcapstone-dev python3-pydot

git clone https://github.com/seokjun4321/multicore-computing-project.git
cd multicore-computing-project
python3 --version
test -c /dev/kvm && test -r /dev/kvm && test -w /dev/kvm && echo "가상화 장치 접근 가능"
```

Python은 3.11 이상을 사용합니다. 장치가 보이는데 접근 권한이 부족하면 `ls -l /dev/kvm`으로 소유 그룹을 확인합니다. 그룹이 `kvm`이면 `sudo usermod -aG kvm "$USER"` 실행 후 다시 로그인합니다. 장치 자체가 없으면 호스트의 가상화 설정을 확인합니다. 이후 명령의 작업 위치는 복제한 저장소의 최상위 폴더입니다.

## 2. 도구와 입력 파일 설치

새로 복제한 환경에서 다음 명령을 한 번 실행합니다. 내려받는 대상은 gem5 24.1.0.3, McPAT 1.3, HotSpot 7.0의 고정 소스와 PARSEC가 설치된 x86 Linux 디스크 이미지 및 커널입니다. 실제 파일은 `problem1/external/`에 저장됩니다. [도구 버전](problem1/sources.lock.json) · [입력 파일과 체크섬](problem1/resources.lock.json)

```bash
python3 problem1/scripts/fetch_sources.py
(cd problem1/external/gem5 && pre-commit install -t pre-commit -t commit-msg)
python3 problem1/scripts/prepare_parsec_resources.py --download \
  --output problem1/external/resources/acquisition.lock.json
```

두 번째 명령은 gem5가 첫 빌드에서 확인하는 Git 훅을 미리 설치합니다. `--output`은 이번 컴퓨터에서 다운로드한 파일의 검증 기록을 지정합니다. 이어서 네트워크 통계 초기화와 공유 2차 캐시 타이밍 수정을 순서대로 반영해 gem5를 빌드합니다. McPAT과 HotSpot에는 저장소에 포함한 호환성 패치를 적용합니다.

```bash
python3 problem1/scripts/gem5_stats_reset.py --apply-and-build --jobs 2
python3 problem1/scripts/m2_l2_build.py --apply-and-build --jobs 2
git -C problem1/external/mcpat apply ../../patches/mcpat-gcc-compat.patch
make -C problem1/external/mcpat
make -C problem1/external/hotspot -j1 SUPERLU=0
bash problem1/patches/hotspot-warning-fix/apply-hotspot-warning-fix.sh problem1/external/hotspot
```

## 3. 단일 구성과 전체 실험 실행

첫 명령은 실행할 조합을 출력합니다. 두 번째 명령은 `blackscholes`를 1코어·폭 4로 실행해 성능 측정부터 온도 계산까지 확인합니다. 세 번째 명령은 같은 결과 폴더에서 완료 단계의 입력과 산출물을 확인하고 나머지 조합을 실행합니다.

```bash
python3 problem1/scripts/run_p1_matrix.py
python3 problem1/scripts/run_p1_matrix.py --run --case blackscholes_c1_w4 \
  --results-dir problem1/results/reproduced
python3 problem1/scripts/run_p1_matrix.py --run --continue-on-error \
  --gem5-timeout 43200 --results-dir problem1/results/reproduced
```

`--gem5-timeout`은 조합 하나의 부팅부터 게스트 종료까지 허용할 시간(초)입니다. `--continue-on-error`는 한 조합이 실패해도 다음 조합을 시도합니다. 실패한 조합은 원인을 해결한 뒤 같은 결과 폴더로 다시 실행할 수 있습니다. 저장된 기준 결과에서 첫 조합의 측정 시간은 0.0298602초, 평균 전력은 43.27 W, 최고 정상상태 온도는 56.24 °C입니다.

## 4. 결과 검증과 도표 생성

전체 실행 후 다음 명령으로 20개 조합의 설정, 원시 통계, 전력·온도 출력을 대조합니다. 검증 기록의 `status`가 `PASS`이고 `verified_cases`가 20이면 전체 조합을 확인한 것입니다. 도표를 저장할 때는 새 출력 폴더 이름을 지정합니다.

```bash
python3 problem1/scripts/verify_p1_matrix.py \
  --results-dir problem1/results/reproduced \
  --audit-json problem1/results/reproduced/audit.json
python3 problem1/scripts/plot_p1_matrix.py \
  --summary problem1/results/reproduced/summary.json \
  --audit problem1/results/reproduced/audit.json \
  --outdir problem1/results/reproduced-figures
```

기존 실험으로 도표만 다시 만들려면 저장소에 포함된 결과를 입력합니다. 검증 기록에 적힌 절대 경로는 당시 실행 위치입니다. 새 컴퓨터에서 원시 출력을 다시 검증할 때는 위의 `reproduced` 폴더를 사용합니다.

```bash
python3 problem1/scripts/plot_p1_matrix.py \
  --summary problem1/report/results/summary.json \
  --audit problem1/report/results/audit.json \
  --outdir problem1/results/reference-figures
```

## 구현 구조

| 단계 | 입력과 처리 | 주요 코드 |
| --- | --- | --- |
| 성능 측정 | gem5로 Linux를 부팅하고 비순차 실행 코어로 전환합니다. 벤치마크의 시작 신호에서 통계를 초기화하고 종료 신호에서 실행 시간, 코어별 명령·사이클, 캐시·온칩 네트워크 활동을 저장합니다. | [시스템 구성](problem1/configs/m2_o3_pilot.py) · [실행 및 통계 수집](problem1/scripts/run_m2_pilot.py) |
| 전력 계산 | 같은 구간의 활동 계수와 하드웨어 구성을 McPAT 입력으로 변환합니다. 실행 중 동적 전력과 누설 전력을 합산해 칩 평균 전력을 구합니다. | [전력 계산](problem1/scripts/run_m3_mcpat.py) · [코어 통계 변환](problem1/scripts/m3_mcpat_cpu.py) · [캐시·네트워크 통계 변환](problem1/scripts/m3_mcpat_uncore.py) |
| 온도 계산 | McPAT의 블록별 면적과 전력으로 HotSpot 배치도와 전력 입력을 만듭니다. 동일한 냉각 조건에서 계산한 실리콘 블록 중 가장 높은 정상상태 온도를 기록합니다. | [온도 계산](problem1/scripts/run_m4_hotspot.py) · [냉각 조건](problem1/configs/m4-hotspot.config) |
| 실험 관리 | 조합마다 세 단계를 연결하고 결과를 표로 모읍니다. 별도 검증 스크립트가 원시 파일과 요약값을 대조합니다. | [실험 실행](problem1/scripts/run_p1_matrix.py) · [결과 검증](problem1/scripts/verify_p1_matrix.py) · [테스트](problem1/tests/) |

제출용 연결 코드와 검증된 결과를 묶는 명령은 다음과 같습니다.

```bash
mkdir -p problem1/results
python3 problem1/scripts/package_p1_glue.py \
  --results-dir problem1/report/results \
  --audit problem1/report/results/audit.json \
  --figures-dir problem1/report/figures \
  --output problem1/results/project1-glue.zip
```
