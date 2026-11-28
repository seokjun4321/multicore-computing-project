# M1 — 커널과 PARSEC 이미지 확보

기록 기준: **2026-11-19, 한국 시간**. 이 단계는 게스트 소프트웨어 파일의 다운로드와 무결성 확인이다. 실제 Linux 부팅, PARSEC 입력·ROI 점검, O3 측정은 후속 단계다.

## 1. 이번에 확인된 실행 환경

사용자가 공유한 WSL 점검 결과에 근거한다.

| 항목 | 확인 결과 |
| --- | --- |
| OS / ISA | WSL2 Ubuntu 24.04, x86_64 |
| 호스트 CPU | Intel Core i7-1165G7, 논리 CPU 8개 |
| WSL 메모리 | 총 약 7.60 GiB, 당시 가용 약 5.36 GiB |
| 실제 Windows C: 여유 공간 | `df -h /mnt/c` 출력에서 약 366G |
| KVM 접근 | 현재 계정의 읽기·쓰기 가능, `kvm` 그룹 포함 |
| KVM 기본 요청 | `KVM_API_VERSION=12`, `KVM_CREATE_VM=OK` |
| 소스 HEAD | gem5·McPAT·HotSpot 모두 `sources.lock.json`의 기준 커밋과 일치 |

환경 JSON은 사용자 WSL의 `problem1/results/m1-check-0mMg6qr2/environment.json`에 저장됐다. JSON의 `candidate_accessible_not_tested`는 그 스크립트가 접근 권한만 조사했다는 의미다. 이후 별도 Python 검사에서 KVM API 확인과 빈 VM 생성·닫기를 수행했다. 실제 guest 부팅과 CPU 전환은 아직 확인하지 않았다.

## 2. 아키텍처 파라미터를 다루는 시점

사용자 요청에 따라, CPU·캐시·메모리·클록 등의 값을 입력하거나 바꾸기 전에 **「아키텍처 파라미터 설정 단계」**라고 명시하고 다음을 설명한다.

1. 설정할 항목, 값, 단위와 의미.
2. 과제 요구사항·팀의 설계 선택·도구 기본값 중 어느 근거를 사용하는지.
3. 선택 이유와 성능·전력·온도 비교에 미칠 영향.
4. 해당 값이 부팅 확인용 임시 설정인지 본실험의 고정값·변경값인지.
5. 생성된 `config.json` 또는 `config.ini`에서 실제 반영을 확인할 방법.

**이 원칙은 M1의 첫 부팅 설정부터 적용한다.** M2까지 기다리지 않는다. 호스트의 CPU 수·RAM, 다운로드 크기와 저장 경로는 별도의 환경 정보로 관리한다. 전력 모델의 공정·전압·누설 조건과 열 모델의 면적·배치·냉각 조건을 정할 때도 모델 입력임을 알린다.

이번 `prepare_parsec_resources.py`는 URL·경로·파일 크기·체크섬을 처리한다. gem5를 import하거나 CPU·보드·캐시·메모리를 생성하지 않고, 시뮬레이션도 시작하지 않는다.

## 3. 공식 배포 파일을 직접 사용하는 이유

gem5 v24.1.0.3의 기본 자원 조회 설정은 MongoDB 기반 서비스에 연결한다. 이번 확인에서 해당 인증 엔드포인트는 **HTTP 410 Gone**을 반환했다. 이는 자원 조회 경로의 문제이며 사용자 gem5 빌드 실패를 뜻하지 않는다.

공식 `gem5-resources` 저장소에 남아 있는 자원 목록과 실제 배포 파일은 확인할 수 있었다. 다음 고정 자료를 사용한다.

- 공식 저장소 커밋: `672d04917020934d452b2e767e97875c34693dee`.
- 목록 파일: [`resources.json`](https://github.com/gem5/gem5-resources/blob/672d04917020934d452b2e767e97875c34693dee/resources.json).
- 목록의 버전 표기: `22.1`.
- 목록 전체 SHA-256: `470493489a0a5f09d87f5abb251b237590d7461efab37bd6d2511ee8cfdc40ef`.
- 현재 [공식 목록 주소](https://resources.gem5.org/resources.json)의 내용도 위 파일과 바이트 단위로 일치했다.

**`22.1`은 이 자원 목록의 배포 표기다. 설치한 gem5는 계속 `24.1.0.3`을 사용한다.** 앞서 예제에서 확인했던 현대식 `resource_version="1.0.0"` 레코드는 이번 조회로 확인하지 못했으므로, 이번 파일을 검증된 `1.0.0` 자원으로 기록하지 않는다. 실제 부팅 호환성도 후속 실행으로 확인한다.

## 4. 확보한 파일

정확한 URL·출처·기준 해시는 [`../configs/m1-resources.json`](../configs/m1-resources.json)에 기록했다. 원래 목록의 HTTP 주소에 대해 HTTPS 배포 주소의 응답을 확인해 사용한다.

| 역할 | 최종 파일 | 다운로드 크기 | 공식 MD5를 비교할 대상 |
| --- | --- | --- | --- |
| Linux 커널 | `vmlinux-4.19.83` | 24,487,616 bytes, 약 23.35 MiB | 커널 파일 |
| PARSEC 디스크 | `parsec.img` | gzip 파일 8,084,838,113 bytes, 약 7.53 GiB | **압축 해제된 `parsec.img`** |

사용자 WSL의 다운로드·검증 실행이 완료됐고, 결과는 `bce3a71`의 [`../resources.lock.json`](../resources.lock.json)에 기록됐다. 압축 해제된 디스크의 실제 크기는 **25,769,803,776 bytes = 24 GiB**다. 두 최종 파일 모두 공식 MD5 비교를 통과했고 SHA-256도 기록했다. 다운로드 크기를 최종 이미지 크기로 해석하지 않는다. gzip 압축 파일도 보존하므로 두 파일을 함께 저장할 공간이 필요하다.

공식 목록은 이 디스크를 X86용 PARSEC와 Ubuntu 18.04를 포함한 이미지로 설명한다. 실제 PARSEC 버전, 네 workload의 실행 파일, `simsmall` 입력과 ROI hook의 사용 가능 여부는 후속 부팅·파일 점검으로 확인한다. [M1 부팅 안내](M1_BOOT_INVENTORY.md)에 임시 아키텍처 값과 실행 방법을 정리했다.

## 5. 실행 방법

필요 도구는 Python 3.8 이상과 `curl`이다. 패키지는 자동 설치하지 않는다. 아래 명령의 기준 위치는 저장소 최상위다. **현재 사용자 WSL에서는 이미 확보·검증을 완료했으므로 다운로드를 다시 실행할 필요가 없다.** 아래 절차는 새 환경이나 중단 후 복구할 때 사용한다.

먼저 다운로드 계획을 출력한다. 이 명령은 파일 다운로드나 쓰기를 수행하지 않는다.

```bash
python3 problem1/scripts/prepare_parsec_resources.py
```

실제로 커널과 이미지를 확보하려면 다음을 실행한다. 커널부터 처리한 뒤 디스크 이미지로 진행한다.

```bash
python3 problem1/scripts/prepare_parsec_resources.py --download
```

한 자원만 처리할 때는 `--only kernel` 또는 `--only disk`를 추가한다. `curl`이 없는 경우 오류 메시지를 확인하고 `sudo apt-get install curl`로 준비한 뒤 재실행한다.

로그도 보존하려면 다음과 같이 실행한다.

```bash
(
  set -euo pipefail
  cd ~/multicore-computing-project
  mkdir -p problem1/results
  m1_download_dir=$(mktemp -d "$PWD/problem1/results/m1-download-XXXXXXXX")
  python3 problem1/scripts/prepare_parsec_resources.py --download 2>&1 \
    | tee "$m1_download_dir/prepare.log"
  printf 'DOWNLOAD_LOG=%s\n' "$m1_download_dir/prepare.log"
)
```

## 6. 중단·재실행과 검증

- 전송 중단 시 남은 `.part`를 이용해 같은 다운로드 명령으로 이어받는다.
- 기존 최종 파일은 먼저 해시를 확인한다. 기준 MD5와 다른 파일은 덮어쓰지 않고 오류를 보고한다.
- 압축 해제는 임시 파일에 수행하고, 공식 MD5와 일치한 뒤 최종 경로로 옮긴다.
- SHA-256도 함께 계산해 실제 받은 파일의 재현 기록으로 남긴다. SHA-256은 현장에서 계산한 값이고, 공식 비교 기준은 목록에 제공된 MD5다.
- 다운로드·해시 검사 결과는 `problem1/resources.lock.json`에 기록한다. 일부 자원만 끝났을 수 있으므로 두 자원의 기록을 모두 확인한다.
- 다운로드·압축 해제 파일은 `problem1/external/resources/`에 두며, 현재 `.gitignore`의 `external/` 규칙으로 Git에서 제외된다.

네트워크·압축 해제·체크섬 오류가 발생하면 원시 로그와 오류를 먼저 확인한다. 받은 파일의 MD5가 기준과 다른 상황에서 기준 해시를 임의로 새 값으로 바꾸지 않는다.

## 7. 자원 확보 뒤의 순서

1. 두 최종 파일의 공식 MD5 비교와 로컬 SHA-256 기록을 확인한다.
2. **아키텍처 파라미터 설정 단계**를 명시하고, 부팅 확인에 사용할 임시 CPU·캐시·RAM·클록 값을 설명한다.
3. 로컬 `KernelResource(local_path=...)`, `DiskImageResource(local_path=..., root_partition="1")`를 사용하는 부팅 구성을 만든다. 이 API는 별도의 자원 서버 조회 없이 로컬 파일을 사용할 수 있다.
4. Linux 부팅과 네 workload·입력·ROI 지원을 확인한다.
5. M2에서 본실험의 O3 구성과 ROI 통계 수집을 검증한다.

자원 다운로드 완료와 M1 전체 완료는 구분한다. M1의 마지막 통과 조건에는 실제 guest 부팅과 workload·입력·ROI 지원 확인이 포함된다.

## 근거

- 위 사용자 WSL 출력 및 `environment.json` 경로.
- [고정한 공식 자원 목록](https://github.com/gem5/gem5-resources/blob/672d04917020934d452b2e767e97875c34693dee/resources.json).
- [v24.1.0.3 기본 자원 서비스 설정](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5_default_config.py).
- [v24.1.0.3 자원 API](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/resources/resource.py).
- [원본 다운로드·MD5 처리](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/resources/downloader.py).
