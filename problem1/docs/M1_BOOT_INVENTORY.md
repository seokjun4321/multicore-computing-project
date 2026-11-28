# M1 — 부팅용 아키텍처 설정과 게스트 파일 점검

기준: **2026-11-19, 한국 시간**. 커널·이미지 확보 결과는 [`bce3a71`](https://github.com/seokjun4321/multicore-computing-project/commit/bce3a71313f7cfa4d361a55de55cd2c2f8572e81)의 `problem1/resources.lock.json`에 보존됐다. 두 파일 모두 공식 MD5를 통과했고, 실제 압축 해제된 디스크 크기는 **25,769,803,776 bytes = 24 GiB**다.

이 문서는 첫 게스트 부팅과 파일 점검 절차를 보존한다. **사용자 WSL에서 `m1-boot-ee_jmid2` 실행이 PASS했다.** 실제 Ubuntu 18.04.2 / Linux 4.19.83 / PARSEC 3.0-beta-20150206, 필수 18개와 정적 ROI 8개 점검이 모두 PASS이며 오류 수는 0이다. 공유된 로그와 실행기의 핵심 설정 자동 대조를 근거로 한다. 실제 ROI·O3 검증은 [M2 첫 파일럿](M2_O3_PILOT.md)에서 수행한다.

## 1. 아키텍처 파라미터 설정 단계 — M1 부팅 확인용

이번부터 gem5가 구성할 하드웨어의 값을 실제로 입력한다. 아래 수치는 **부팅·파일 점검을 위한 임시 설정**이며, M2의 O3 성능·전력·온도 실험 기준은 별도로 설명하고 확정한다. 설정 원본은 [`../configs/m1-boot.json`](../configs/m1-boot.json)이다.

| 입력 항목 | 이번 값 | 의미와 선택 이유 |
| --- | --- | --- |
| ISA | X86 | 확보한 커널·이미지와 기존 빌드에 맞춤 |
| CPU 모델 | KVM | 빠른 OS 부팅과 게스트 파일 점검 |
| 코어 / 하드웨어 스레드 | 1코어, 코어당 1스레드 | 파일 점검에 필요한 최소 구성 |
| 기준 클록 | 3 GHz | 참고 예제의 임시 보드 설정을 사용; 호스트 CPU의 실클록이나 KVM 실행 속도와 구분 |
| 일관성 프로토콜 | Ruby MESI Two Level | 이미 빌드한 프로토콜 사용 |
| L1 명령어 캐시 | 32 KiB, 8-way | 참고 MESI 구성의 값 유지 |
| L1 데이터 캐시 | 32 KiB, 8-way | 참고 MESI 구성의 값 유지 |
| L2 캐시 | 256 KiB, 16-way, 1 bank | 총 256 KiB; 단일 코어 부팅용 구성 |
| 캐시 라인 | 64 bytes | 해당 버전의 기본값을 명시 |
| 프리페치 | 비활성 | 고정 버전 MESI L1 구현의 기본 동작 |
| 메모리 모델 / 용량 | 단일 채널 `SimpleMemory`, 2 GiB | 부팅용 단순 모델; 당시 WSL 가용 메모리 약 5.36 GiB에서 여유 확보 |
| 단순 메모리 지연 / 변동 | 30 ns / 0 ns | SimpleMemory 기본 수치를 명시 |
| 단순 메모리 대역폭 | 12.8 GiB/s | SimpleMemory 기본 수치를 명시; DDR4 구성을 확정한 값은 아님 |

KVM 실행 경로는 `atomic_noncaching`을 사용하므로, 이 단계에서 생성되는 캐시 통계나 실행 시간을 본실험 성능 자료로 해석하지 않는다. O3의 fetch·issue·commit 폭은 M2 구성에서 다룬다.

다음은 하드웨어 설계값과 구분할 실행 옵션이다.

| 실행 옵션 | 값 | 이유 |
| --- | --- | --- |
| KVM `usePerf` | `False` | 부팅 점검에서 호스트 perf 카운터 권한에 의존하지 않음 |
| KVM 시뮬레이션 quantum | stdlib 기본 1 ms | 해당 버전의 이벤트 큐 조정 규칙 유지 |
| 호스트 실행 제한 | 기본 900초 | 부팅이 멈췄을 때 생성한 gem5 프로세스를 종료하고 로그 보존 |
| 커널·이미지 | 검증한 로컬 파일 | 자원 조회 서버에 다시 접근하지 않음 |

나머지 장치·Ruby 세부값과 Linux 부팅 인자는 gem5 v24.1.0.3의 기본 동작을 사용하며, 실제 `config.json`과 `config.ini`를 보존한다. 호스트 실행기는 선택한 CPU·스레드·캐시·메모리·클록 값이 생성된 JSON에 반영됐는지도 검사한다. 1 ps 단위의 gem5 tick에서 3 GHz 클록 주기는 333 tick으로 반올림되며, 원시 표현을 요약 파일에도 남긴다.

## 2. 실행 전에 준비된 것

- gem5 v24.1.0.3 X86 + MESI Two Level + KVM 빌드.
- 사용자 계정의 `/dev/kvm` 접근과 기본 KVM API·빈 VM 생성 성공.
- `problem1/external/resources/vmlinux-4.19.83`.
- `problem1/external/resources/parsec.img`.
- 두 파일의 출처·MD5·SHA-256을 기록한 `problem1/resources.lock.json`.

이번 실행은 이미 검증한 대용량 파일의 존재와 크기를 다시 확인한다. 24 GiB 이미지 전체 해시를 매번 재계산하지 않는다. 부팅 보드는 원본 디스크를 읽기 전용 backing image로 두고 COW 방식으로 연결하므로, 게스트의 부팅 중 쓰기를 원본 이미지에 저장하지 않는다.

## 3. 실행 방법

저장소 최상위에서 먼저 설정을 확인한다.

```bash
python3 problem1/scripts/run_m1_boot.py
```

이 명령은 파라미터만 출력한다. 출력한 값을 읽은 뒤 실제 부팅을 실행한다.

```bash
python3 problem1/scripts/run_m1_boot.py --run
```

실행기는 매번 새로운 `problem1/results/m1-boot-.../` 폴더를 만든다. 화면에는 gem5 초기화 출력, 10초 간격의 `BOOT_RUNNING` 상태와 게스트의 `M1_CHECK` 결과가 나타난다. 900초는 **사용자 PC의 경과 시간 제한**이다. 시간 제한을 바꿀 때는 `--timeout-seconds`를 사용할 수 있다.

중단하려면 `Ctrl+C`를 누른다. 실행기는 자신이 시작한 gem5 프로세스를 종료하고, 이미 생성한 출력 파일을 보존한다. 재실행하면 새 결과 폴더가 만들어진다.

## 4. 게스트에서 확인할 내용

게스트 시작 스크립트가 `m5 readfile`로 전달된 Bash 코드를 실행하도록 한다. 과거 공식 이미지 제작 스크립트와 선택한 gem5의 PARSEC 예제에서 확인한 시작 방식이며, 실제 이미지에서도 동작하는지는 이번 실행으로 확인한다.

점검 내용은 다음과 같다.

1. 게스트 Linux 버전, OS 설명, `/sbin/m5` 등의 유틸리티.
2. `/home/gem5/parsec-benchmark`와 실제 `version` 파일의 값.
3. `parsecmgmt`, 네 workload의 `amd64-linux.gcc-hooks` 실행 파일과 `simsmall.runconf`.
4. `blackscholes`의 `in_4K.txt`, `canneal`의 `100000.nets`, `freqmine`의 `kosarak_250k.dat`를 포함하는 입력 tar 목록.
5. `streamcluster`의 내부 데이터 생성 설정. 해당 `simsmall` 구성에는 외부 입력 tar를 요구하지 않는다.
6. ROI hook 빌드 설정·소스와, 확인 가능한 경우 실행 파일의 ROI 심볼.

입력 tar는 목록만 읽고 추출하지 않는다. 관리 도구·벤치마크·빌드 명령은 실행하지 않는다. 정적 hook 소스나 심볼 도구가 없으면 확인하지 못한 내용을 `UNKNOWN`으로 기록한다. 정적 자료가 존재하면서 필요한 활성화 표시가 없는 경우는 `FAIL`이다.

성공 표시가 있어도 실제 `WORKBEGIN`/`WORKEND` 이벤트는 아직 측정하지 않았으므로 **`ROI_RUNTIME_VERIFIED=NO`**를 유지한다.

## 5. 결과 판정과 파일

gem5가 종료했다는 사실만으로 성공 판정하지 않는다. 다음 조건을 함께 확인한다.

- gem5 프로세스가 정상 종료했고, 마지막 이벤트가 정상 `m5 exit`이다.
- 게스트 점검의 시작·완료 표시와 `PASS`, 오류 수 0이 있다.
- 필수 파일·입력에 대한 **18개 점검이 각각 한 번씩 PASS**했다.
- 생성된 `config.json`의 주요 파라미터가 요청한 값과 일치한다.

정상 완료 시 다음이 출력된다.

```text
M1_BOOT_INVENTORY=PASS
BOOT_SUMMARY=/.../problem1/results/m1-boot-.../m1_boot_summary.json
ROI_EXECUTION_VERIFIED=NO; PROJECT_METRICS_VALID=NO
```

| 결과 파일 | 내용 |
| --- | --- |
| `host_run.json` | 실제 명령, 실행 제한, 입력 코드·프로필의 SHA-256 |
| `m1_requested.json` | 요청한 파라미터, 자원 기록과 로컬 경로 |
| `config.json`, `config.ini` | gem5가 실제로 생성한 구성 |
| `gem5.log` | gem5 출력과 오류 |
| `*.device` | 게스트 직렬 콘솔. 보통 `board.pc.com_1.device` |
| `m1_exit.json` | 실제 종료 이벤트·코드·tick |
| `m1_boot_summary.json` | 최종 판정, 필수/선택 점검, 실제 파라미터 요약 |
| `stats.txt` | 부팅 진단용 통계. Project 1 실험 결과에서 제외 |

일부 정적 ROI 증거가 `UNKNOWN`이면 요약에서 해당 항목을 따로 확인한다. `PASS`는 부팅·필수 파일 점검의 성공이며 M2의 O3 ROI 측정 성공을 뜻하지 않는다.

실패하면 `m1_boot_summary.json`, `gem5.log`, 게스트 콘솔을 함께 확인한다. 소스나 체크섬을 임의로 바꾸거나 이미지를 다시 다운로드하기 전에 실패 원인을 구분한다.

## 6. 검증 범위와 다음 단계

준비 단계에서 고정 버전의 API·설정 직렬화·종료 이벤트를 대조하고, 게스트 파일 점검은 작은 가짜 파일 묶음과 모의 m5 유틸리티로 검사했다. 이후 위 명령의 사용자 WSL 로그로 실제 부팅·파일 점검 PASS를 확인했다.

부팅·파일 점검이 끝나면 실제 PARSEC 버전과 ROI 관련 증거를 검토한 뒤, **M2의 본실험용 아키텍처 파라미터**를 설명한다. 이후 `blackscholes / simsmall / c1_w4 / worker 1`의 전체 ROI를 O3로 실행해 변환기에 사용할 자료를 확보한다.

## 근거

- [고정 버전의 PARSEC 예제](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/configs/example/gem5_library/x86-parsec-benchmarks.py).
- [KVM 설정과 quantum](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/processors/base_cpu_processor.py).
- [SimpleMemory wrapper](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/memory/simple.py), [기본 수치](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/SimpleMemory.py).
- [Ruby 구성](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/cachehierarchies/ruby/mesi_two_level_cache_hierarchy.py), [X86 보드](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/boards/x86_board.py).
- [공식 이미지 시작 스크립트의 과거 소스](https://gem5.googlesource.com/public/gem5-resources/+/e8750727cae130be03bb7714721ef9351f09915a/src/parsec/disk-image/parsec/runscript.sh).
