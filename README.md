# 멀티코어 프로세서의 성능·전력·온도 분석

성균관대학교 멀티코어컴퓨팅 Project 1의 실험 코드와 결과입니다. gem5에서 네 개의 프로그램을 실행하고, 같은 측정 구간의 하드웨어 활동을 McPAT과 HotSpot에 전달해 실행 시간, 칩 평균 전력, 최고 정상상태 온도를 구합니다.

[보고서 초안](problem1/report/보고서-초안.md) · [20개 구성의 결과표](problem1/report/results/summary.csv) · [성능·전력·온도 도표](problem1/report/figures/performance-power-temperature.pdf) · [구성요소별 전력 도표](problem1/report/figures/component-power.pdf) · [글루코드의 원리와 파일 위치](#글루코드의-원리와-파일-위치) · [구현 안내서](docs/implementation-guide.md)

## 실험 구성

병렬 프로그램 모음인 PARSEC 3.0의 `simsmall` 입력으로 `blackscholes`, `canneal`, `freqmine`, `streamcluster`를 실행했습니다. 각 프로그램이 지정한 측정 시작부터 종료까지의 전체 구간을 집계했습니다.

| 비교 항목 | 바꾸는 설정 | 고정하는 설정 | 속도 향상의 기준 |
| --- | --- | --- | --- |
| 코어 수 | 1, 4, 8코어 | 명령어 인출·발행·커밋 폭 4 | 같은 프로그램의 1코어, 폭 4 |
| 명령 처리 폭 | 인출·발행·커밋 폭을 함께 2, 4, 8로 설정 | 4코어 | 같은 프로그램의 4코어, 폭 2 |

공통인 4코어·폭 4를 한 번씩 실행하므로 프로그램별 5개, 총 20개 조합입니다. 속도 향상은 기준 실행 시간을 비교 대상 실행 시간으로 나눈 값입니다. [실험 설정](problem1/configs/experiments.json)

본 실험의 20개 구성은 McPAT 메모리 포트 4개를 사용합니다. [보조 실험 · blackscholes 1코어·폭 4에서 메모리 포트 4개와 2개 비교](problem1/validation/memory-port-sensitivity/)

## 1. 실행 환경 준비

실험에는 x86-64 Linux, Python 3.11 이상, 게스트 Linux를 부팅할 수 있는 커널 가상화 장치(KVM)가 필요합니다. 기준 실험은 Windows의 Linux용 하위 시스템(WSL 2)에서 Ubuntu 24.04와 Python 3.12.3으로 실행했습니다. Windows에 Ubuntu가 없으면 관리자 PowerShell에서 `wsl --install -d Ubuntu-24.04`를 실행하고 안내에 따라 재부팅한 뒤 Ubuntu를 열어 사용자 계정을 만듭니다. 이후 명령은 모두 Ubuntu의 Bash에서 실행합니다. [Microsoft WSL 설치 안내](https://learn.microsoft.com/ko-kr/windows/wsl/install)

기준 환경에서 커널·디스크 이미지와 보관한 압축 파일은 약 32 GiB, gem5 빌드 폴더는 약 4.7 GiB를 차지했습니다. 패키지와 소스, 실험 결과를 포함해 저장소를 둘 파일시스템에 약 50 GiB 이상의 여유 공간을 권장합니다.

```bash
cd ~
df -h .
sudo apt update
sudo apt install -y git pre-commit build-essential scons m4 pkg-config curl ca-certificates \
  python3-dev python3-matplotlib zlib1g-dev libprotobuf-dev protobuf-compiler \
  libboost-all-dev libgoogle-perftools-dev libpng-dev libhdf5-dev \
  libelf-dev libcapstone-dev python3-pydot

git clone https://github.com/seokjun4321/multicore-computing-project.git
cd multicore-computing-project
python3 --version
uname -m
```

`uname -m` 출력이 `x86_64`인지 확인합니다. 다음 검사는 일반 사용자 권한으로 빈 가상 머신을 만들었다가 닫습니다. `KVM 사용 가능`이 출력되면 도구 설치로 진행합니다.

```bash
python3 - <<'PY'
import fcntl
import os
import sys

try:
    with open("/dev/kvm", "r+b", buffering=0) as device:
        if fcntl.ioctl(device, 0xAE00, 0) != 12:  # KVM_GET_API_VERSION
            sys.exit("KVM API 버전을 확인하세요.")
        os.close(fcntl.ioctl(device, 0xAE01, 0))  # KVM_CREATE_VM
except OSError as error:
    sys.exit(f"KVM을 사용할 수 없습니다 ({error}).")
print("KVM 사용 가능")
PY
```

`Permission denied`가 뜨면 `ls -l /dev/kvm`에서 소유 그룹을 확인합니다. 그룹이 `kvm`이면 `sudo usermod -aG kvm "$USER"`를 실행한 뒤 다시 로그인해 위 검사를 반복합니다. 장치가 없거나 가상 머신을 만들 수 없으면 호스트의 하드웨어 가상화 설정을 확인합니다. WSL 2나 가상 머신에서는 중첩 가상화도 필요합니다. 새 터미널을 열었을 때는 `cd ~/multicore-computing-project`로 돌아옵니다.

## 2. 도구와 입력 파일 설치

gem5 실행 파일과 게스트 디스크가 없는 새 복사본에서 시작합니다. 아래 명령은 gem5 24.1.0.3, McPAT 1.3, HotSpot 7.0의 고정 소스와 게스트 Linux 커널을 받습니다. PARSEC가 설치된 디스크 이미지는 공식 서버에서 압축 파일 약 8.08 GB를 받아 24 GiB로 풉니다. 실제 파일은 `problem1/external/`에 저장됩니다. [도구 버전](problem1/sources.lock.json) · [입력 파일과 체크섬](problem1/resources.lock.json)

```bash
python3 problem1/scripts/fetch_sources.py
(cd problem1/external/gem5 && pre-commit install -t pre-commit -t commit-msg)
python3 problem1/scripts/prepare_parsec_resources.py --download \
  --output problem1/external/resources/acquisition.lock.json
```

두 번째 명령은 gem5가 첫 빌드에서 확인하는 Git 훅을 설치합니다. `--output`은 이 컴퓨터에서 다운로드한 파일의 검증 기록을 지정합니다. 다운로드가 끊기면 마지막 명령을 다시 실행해 남은 파일을 이어받습니다.

다음 명령은 위에서부터 하나씩 실행하고 앞 명령이 성공한 뒤 다음으로 넘어갑니다. gem5를 처음 컴파일한 뒤 공유 2차 캐시 수정을 반영해 다시 빌드합니다. `--jobs 2`는 호스트에서 동시에 실행할 컴파일 작업 수입니다. 메모리 부족으로 중단되면 해당 빌드 명령의 값을 `--jobs 1`로 바꿔 재시도합니다. McPAT의 기본 빌드는 32비트 컴파일 옵션을 사용하므로 `CXX=g++ CC=gcc`를 지정해 x86-64 호스트용으로 빌드합니다. HotSpot은 패치 전후 계산 결과를 비교하므로 원본을 먼저 빌드합니다.

```bash
python3 problem1/scripts/gem5_stats_reset.py --apply-and-build --jobs 2
python3 problem1/scripts/build_shared_cache_model.py --apply-and-build --jobs 2
git -C problem1/external/mcpat apply ../../patches/mcpat-gcc-compat.patch
make -C problem1/external/mcpat -j2 CXX=g++ CC=gcc
make -C problem1/external/hotspot -j1 SUPERLU=0
bash problem1/patches/hotspot-warning-fix/apply-hotspot-warning-fix.sh problem1/external/hotspot
```

gem5 컴파일 도중 WSL이나 컴퓨터가 재시작되면 같은 저장소 폴더로 돌아와 중단된 빌드 명령을 다시 실행합니다. 다운로드가 끝난 커널과 디스크는 그대로 사용합니다. SCons는 종료 시점에 저장된 빌드 기록에 따라 일부 소스를 다시 컴파일할 수 있습니다.

Ubuntu 24.04.4의 빈 복사본에서 확인한 소요 시간은 커널·디스크 다운로드 및 검증 31분 30초, WSL 재시작 후 성공한 첫 gem5 빌드 약 71분, 공유 캐시 패치 재빌드 4분 37초였습니다. 첫 빌드 시간은 중단된 이전 시도에서 쓴 시간을 제외한 값입니다. [새 설치 검증 기록](problem1/validation/first-run-from-source.json)

설치가 끝나면 다음 명령으로 실험용 gem5 빌드를 확인합니다. 다음 실험부터는 3절에서 시작합니다. 패치를 적용한 소스에서 `fetch_sources.py`를 다시 실행하면 기존 변경을 감지해 중단합니다.

```bash
python3 problem1/scripts/build_shared_cache_model.py --verify
test -x problem1/external/mcpat/mcpat && test -x problem1/external/hotspot/hotspot && echo "전력·온도 도구 준비 완료"
```

## 3. 첫 실험 실행

첫 명령은 실험 계획 20개를 출력합니다. 실제 실행 전에 관리자가 필요한 실행 파일과 빌드 기록을 점검합니다. 누락 파일이 표시되면 2절에서 해당 도구의 설치를 마친 뒤 다시 실행합니다. 두 번째 명령은 그중 `blackscholes` 한 조합을 1코어·명령 처리 폭 4로 실행합니다. 기준 컴퓨터에서 이 조합의 gem5 단계에 걸린 실제 시간은 약 16분이었습니다. 처음 설치할 때의 다운로드·컴파일 시간은 별도입니다.

```bash
python3 problem1/scripts/run_experiments.py
python3 problem1/scripts/run_experiments.py --run --case blackscholes_1core_width4 \
  --results-dir problem1/results/reproduced
```

실행 중 진행 상태를 확인하려면 다른 Ubuntu 터미널에서 `tail -f` 뒤에 실행기가 출력한 `gem5.log` 경로를 붙입니다. `GEM5_RUNNING`은 호스트에서 시뮬레이터가 계속 실행 중이라는 표시입니다.

실행이 끝나면 터미널의 `EXPERIMENT_SUMMARY`가 결과표 경로를 표시합니다. 다음 명령으로 완료 상태와 세 측정값을 확인합니다. 결과표와 저장 폴더는 기존 데이터와 대조할 수 있도록 이 조합의 식별자 `blackscholes_c1_w4`를 사용합니다. `c1`은 1코어, `w4`는 폭 4를 뜻합니다. 새 결과 폴더에서 시작했다면 완료 조합은 `1/20`이며 다른 19개는 대기 상태입니다. 비교용 기준값은 **시뮬레이션 측정 구간 0.0298602초, 칩 평균 전력 43.27 W, 최고 정상상태 온도 56.24 °C**입니다. 빈 복사본에서 직접 빌드한 도구와 새 디스크로 실행한 결과는 0.0298569초, 43.2662 W, 56.24 °C였습니다. 이 단일 명령으로 성능·전력·온도 세 단계가 한 번에 완료됐으며, 실제 소요 시간은 14분 49초였습니다. 첫 실행의 성공 여부는 아래 명령이 확인하는 `complete` 상태와 4절의 원자료 검증 결과로 판단합니다. [기준 결과표](problem1/report/results/summary.csv)

```bash
python3 - <<'PY'
import json
from pathlib import Path

summary = json.loads(Path("problem1/results/reproduced/summary.json").read_text())
row = next(r for r in summary["rows"] if r["id"] == "blackscholes_c1_w4")
if row["status"] != "complete":
    raise SystemExit(row.get("error") or row["status"])
print(f"완료 {summary['complete_cases']}/{summary['total_cases']}")
print(f"{row['id']}  {row['roi_seconds']:.7f} s  "
      f"{row['average_power_w']:.2f} W  {row['steady_state_temperature_c']:.2f} °C")
PY
```

개별 산출물은 `problem1/results/reproduced/blackscholes_c1_w4/attempt-*/`에 생성됩니다. 각 시도의 `manifest.json`이 단계별 상태와 실제 결과 위치를 기록합니다. 단계별 요약 파일은 `gem5/gem5-summary.json`, `mcpat/power-summary.json`, `hotspot/thermal-summary.json`입니다. 중간에 실패하면 터미널에 표시된 시도 폴더의 `gem5.log`, `mcpat.log`, `hotspot.log` 중 해당 단계의 로그를 확인합니다. 원인을 해결한 뒤 같은 단일 구성 명령을 다시 실행하면 검증된 단계를 재사용하고 실패한 단계부터 이어갑니다.

## 4. 전체 실험, 결과 검증과 도표 생성

20개 조합을 모두 재현하려면 다음 명령을 실행합니다. 같은 결과 폴더를 지정하면 검증된 첫 조합을 재사용합니다. `--gem5-timeout`은 조합 하나의 부팅부터 게스트 종료까지 허용할 시간(초)이며, `--continue-on-error`는 한 조합이 실패해도 다음 조합을 시도합니다.

```bash
python3 problem1/scripts/run_experiments.py --run --continue-on-error \
  --gem5-timeout 43200 --results-dir problem1/results/reproduced
```

전체 실행 후 다음 명령으로 설정, 원시 통계, 전력·온도 출력을 대조하고 도표를 생성합니다. 터미널에 `EXPERIMENT_VERIFICATION=PASS`와 `VERIFIED_CASES=20/20`이 표시되면 전체 검증이 끝난 것입니다. 첫 조합만 완료한 시점의 전체 검증은 `INCOMPLETE`와 `1/20`을 반환합니다. 검증을 반복하거나 도표를 다시 저장할 때는 각각 새 기록 파일명과 새 출력 폴더를 지정합니다.

```bash
python3 problem1/scripts/verify_experiments.py \
  --results-dir problem1/results/reproduced \
  --audit-json problem1/results/reproduced/audit.json
python3 problem1/scripts/plot_results.py \
  --summary problem1/results/reproduced/summary.json \
  --audit problem1/results/reproduced/audit.json \
  --outdir problem1/results/reproduced-figures
```

기존 실험으로 도표만 다시 만들려면 저장소에 포함된 결과를 입력합니다. 검증 기록에 적힌 절대 경로는 당시 실행 위치입니다. 새 컴퓨터에서 원시 출력을 다시 검증할 때는 위의 `reproduced` 폴더를 사용합니다.

```bash
python3 problem1/scripts/plot_results.py \
  --summary problem1/report/results/summary.json \
  --audit problem1/report/results/audit.json \
  --outdir problem1/results/reference-figures
```

## 글루코드의 원리와 파일 위치

글루코드는 gem5, McPAT, HotSpot을 차례로 실행하고 한 도구의 출력을 다음 도구가 읽을 수 있는 입력으로 변환하는 코드입니다. 3절의 첫 실험 명령이 호출하는 진입점은 [problem1/scripts/run_experiments.py](problem1/scripts/run_experiments.py)입니다. 이 파일의 `build_command` 함수는 선택한 실험의 gem5 결과 폴더를 McPAT 변환기에 `--evidence-dir`로 전달하고, 이어서 McPAT 결과 폴더를 HotSpot 변환기에 `--power-run-dir`로 전달합니다.

| 단계 | 입력을 어떻게 처리하고 무엇을 전달하는가 | 구현 파일 |
| --- | --- | --- |
| 벤치마크 → gem5 측정 통계 | 게스트에서 PARSEC 프로그램을 실행합니다. gem5는 비순차 실행 코어에서 측정 시작 신호(`WORKBEGIN`)를 받으면 통계를 초기화하고, 종료 신호(`WORKEND`)에서 저장합니다. 실행 스크립트는 전체 `stats.txt`에서 이 구간만 골라 `roi_stats.txt`에 쓰고 실행 시간과 코어별 명령·사이클을 `gem5-summary.json`에 기록합니다. | [게스트 실행](problem1/scripts/run_guest_benchmark.sh) · [gem5 구성과 측정 신호 처리](problem1/configs/configure_workload_simulation.py) · [통계 수집](problem1/scripts/run_gem5_workload.py) |
| gem5 통계 → McPAT 전력 | 하드웨어 구성(`config.json`)과 같은 구간의 코어·캐시·온칩 네트워크 활동(`roi_stats.txt`)을 McPAT 입력인 `input.xml`로 바꿉니다. 항목별 변환 근거는 `mapping.json`에 남깁니다. McPAT 출력(`mcpat.txt`)에서 실행 중 동적 전력과 누설 전력을 합산해 칩 평균 전력을 `power-summary.json`에 기록합니다. | [McPAT 변환 및 실행](problem1/scripts/run_mcpat.py) · [코어 항목 변환](problem1/scripts/mcpat_core_model.py) · [캐시·네트워크 항목 변환](problem1/scripts/mcpat_uncore_model.py) · [전력 출력 해석](problem1/scripts/mcpat_output_parser.py) |
| McPAT 전력 → HotSpot 온도 | `mcpat.txt`의 블록별 면적으로 칩 배치도(`chip.flp`)를 만들고, 같은 블록 순서로 구간 평균 전력(`power.ptrace`)을 씁니다. 블록 전력의 합이 칩 평균 전력과 일치하는지 확인한 뒤 공통 냉각 조건으로 HotSpot을 실행합니다. `steady.txt`에서 실리콘 블록의 최고 정상상태 온도를 찾아 섭씨로 바꾸고 `thermal-summary.json`에 기록합니다. | [HotSpot 입력 생성 및 결과 해석](problem1/scripts/run_hotspot.py) · [냉각 조건](problem1/configs/thermal-model.config) |

첫 실험에서 이 과정을 추적하려면 3절의 `attempt-*/manifest.json`을 엽니다. 각 단계의 `directory`가 위 표의 파일이 저장된 폴더입니다. [결과 검증 코드](problem1/scripts/verify_experiments.py)는 원시 출력과 요약값을 대조합니다. [검증 테스트](problem1/tests/)와 [제출용 코드 파일 목록](problem1/scripts/package_submission.py)도 저장소에 포함되어 있습니다.

제출용 글루코드와 검증된 결과는 다음 명령으로 묶습니다.

```bash
mkdir -p problem1/results
python3 problem1/scripts/package_submission.py \
  --results-dir problem1/report/results \
  --audit problem1/report/results/audit.json \
  --figures-dir problem1/report/figures \
  --output problem1/results/project1-glue.zip
```
