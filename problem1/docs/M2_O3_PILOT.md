# M2 — 첫 blackscholes 전체 ROI의 O3 측정

기준일: **2026-11-19, 한국 시간**. 사용자 WSL의 첫 `m2-blackscholes-c1w4-zr663fqw`에서 전체 O3 ROI와 원시 자료 감사가 PASS했다. **현재 실행기는 NoC reset 수정의 빌드 기록과 WORKBEGIN 전후 probe를 추가로 요구한다.** [M3 입력 감사·수정 절차](M3_INPUT_AUDIT.md)에 따라 수정 빌드를 먼저 수행한다. 수정 후 WSL 실행 검증은 아직 대기 중이다.

## 1. 이번에 하는 일

**아키텍처 파라미터 설정 단계 — M2 본실험 후보 구성.** `blackscholes / simsmall / gcc-hooks / 1 core / worker 1 / fetch·issue·commit 4` 한 건의 **전체 ROI**를 실행한다. CPU 전환·측정 경계·실제 파라미터·프로그램 정상 종료를 함께 확인한 뒤, 그 실행의 원시 자료를 McPAT 변환기 개발에 사용한다.

한 번의 성공은 첫 O3 파일럿의 성공이다. 20개 조합, 전력·온도, 물리 CPU와의 모델 일치, Black-Scholes 가격의 수치적 정답까지 검증했다는 뜻은 아니다. 이 코드는 첫 1코어 구성만 허용한다. 4/8코어와 다른 workload의 실행 계약은 후속 단계에서 검증한다.

M1과 달라지는 주요 사항:

| 항목 | M1 부팅·파일 점검 | M2 첫 ROI 파일럿 |
| --- | --- | --- |
| 실행 CPU | KVM만 사용 | KVM 부팅 후 `X86O3CPU`로 전환 |
| L2 | 256 KiB, 1 bank | 공유 총 2 MiB, 1 bank |
| 메모리 | SimpleMemory, 2 GiB | DDR3-1600 타이밍 모델, 2 GiB 주소범위 |
| L1 주소 index | upstream helper가 64를 입력 | **올바른 시작 비트 6을 명시** |
| 이벤트 큐 / quantum | stdlib KVM 설정, 1 ms | 모든 객체 queue 0, quantum 0 |
| 프로그램 실행 | 파일을 읽고 점검 | blackscholes 실제 계산 및 결과 파일 검사 |
| 통계 | 부팅 진단 | WORKBEGIN reset → WORKEND dump의 전체 ROI |

이전 M1 결과는 부팅·파일 점검 증거로 보존한다. M1 통계를 성능·전력 입력으로 재사용하지 않는다.

## 2. 선택한 값과 이유

실행 가능한 설정의 기준 파일은 [`m2-o3-pilot.json`](../configs/m2-o3-pilot.json)이다. 값의 출처와 숨은 기본값은 [고정 소스 감사](M2_SOURCE_AUDIT.md)에 정리했다. 다음은 과제의 수치 강제가 아니라 **팀의 후보 설계**다.

### CPU와 측정 대상

| 항목 | 값·단위 | 선택 이유와 비교 정책 |
| --- | --- | --- |
| ISA / CPU | X86 / O3 | 이미 확보한 x86 gcc-hooks 실행 파일을 OoO timing 모델에서 실행 |
| 코어 수 | 1 core | 코어 수 sweep의 최소 구성부터 검증; 이후 1/4/8 변경 |
| 코어당 hardware thread | 1 | SMT 비활성, 모든 비교에서 고정할 후보 |
| PARSEC worker | 1 | 첫 코어 수에 맞춤. 프로그램의 main/보조 thread 수와 별개 |
| fetch / issue / commit | 4 / 4 / 4 per cycle | 첫 기준 폭; 이후 폭 sweep에서 세 필드를 2/4/8로 함께 변경 |
| decode / rename / dispatch / writeback / squash | 각각 8 per cycle | 고정 버전 기본값 유지. 폭 8 실험을 별도의 4-wide 단계로 제한하지 않음 |
| ROB / IQ | 192 / 64 entries | 기본값 유지, 이번·후속 비교에서 고정할 후보 |
| LQ / SQ | 32 / 32 entries | 기본값 유지 |
| 물리 int / FP / vector / CC 레지스터 | 256 / 256 / 256 / 1280 | X86 기본값 유지. CC는 int의 5배라는 X86 재정의 반영 |
| fetch buffer / queue | 64 bytes / 32 micro-ops per thread | 기본값 유지 |
| 분기예측 / FU | TournamentBP / DefaultX86FUPool | 고정 소스의 기본 구성 유지; FU 수를 폭과 함께 자동 확대하지 않음 |
| 메모리 순서 | X86 TSO, `needsTSO=True` | X86 기본 모델 유지 |
| 요청 CPU·캐시·네트워크 클록 | 3 GHz | 모든 비교에서 고정할 후보, 실제 호스트 i7 클록과 무관 |
| global tick 주파수 | 10^12 ticks/s, 1 ps/tick | 시간 단위를 명시해 ROI 시간 계산과 모델 간 변환의 기준으로 사용 |

**클록 양자화:** 요청 3 GHz는 gem5의 1 ps tick에서 333 ticks/cycle로 반올림되므로, 생성된 모델의 주파수는 `10^12 / 333 ≈ 3.003003003 GHz`다. ROI 시간은 tick으로 계산하고, 이후 McPAT 주파수도 실제 clock period에서 계산해야 한다. 요청 문자열 3 GHz만 보고 다른 단계에 정확히 3000 MHz를 넣지 않는다.

`X86O3CPU`는 Python 구성 클래스이며 `config.json`의 SimObject `type`은 **`BaseO3CPU`**다. 검사기는 `BaseO3CPU` + X86 ISA + O3 파라미터를 확인하고, 전환 후 Python 클래스와 C++ `switchedOut()` 상태를 별도로 확인한다.

### 캐시·일관성·네트워크

| 항목 | 값 | 선택 이유와 비교 정책 |
| --- | --- | --- |
| Private L1I | 코어당 32 KiB, 8-way | 명령 캐시 후보. 코어당 용량을 유지 |
| Private L1D | 코어당 32 KiB, 8-way | 데이터 캐시 후보. 코어당 용량을 유지 |
| Shared L2 | **전체 2 MiB**, 16-way, 1 bank | 코어 수 sweep에서도 총용량 고정 후보. 코어당 L2가 2 MiB인 구성이 아님 |
| cache line | 64 bytes | 모든 계층 공통 |
| L1/L2 set index 시작 비트 | 6 / 6 | 64-byte line의 offset 6비트 뒤에서 index 시작 |
| coherence | MESI_Two_Level | 기존 빌드의 Ruby 프로토콜 사용 |
| replacement | TreePLRURP | 기본 tree pseudo-LRU, 정확한 LRU로 표기하지 않음 |
| prefetch | 비활성 | 기본 MESI L1 정책 유지 |
| L1/L2 controller 처리 제한 | 각각 4 transitions/cycle | 고정 버전 기본값 유지. CPU issue 폭과 별도 |
| network | SimplePt2Pt simple network | 컨트롤러별 switch와 switch 간 전결합. mesh/Garnet으로 표기하지 않음 |

프로토콜 request/response 지연, 배열 지연, mandatory queue, link 지연은 각각 다른 필드다. 이를 임의로 합산해 하나의 hit latency라고 쓰지 않는다. 명시하지 않은 값은 **고정 gem5 소스와 실제 `config.json/config.ini` 전체**로 보존한다. `M2_CONFIG_CHECK=PASS`는 선택된 핵심 필드의 검사 통과이며 모든 기본값의 개별 검사나 실측 CPU 보정 완료를 뜻하지 않는다.

### 메모리 모델의 가정

M2는 `SingleChannelDDR3_1600(size="2GiB")`, 원본 `DDR3_1600_8x8`를 사용한다. 1채널, rank 2개, rank당 device 8개, device당 512 MiB, rank당 bank 8개이며 `tCK=1.25 ns`, `tCL/tRCD/tRP=13.75 ns`, `tRFC=260 ns` 등 원본 값을 유지한다.

이때 명목 장치 조직은 8 GiB인데 guest 주소 공간은 2 GiB다. gem5는 할당된 주소범위에서 row 수를 계산하므로 **이 구성은 축소 주소범위를 가진 연구용 타이밍 모델**이다. 실제 2 GiB DIMM이나 8 GiB DIMM의 부분 사용을 정확히 재현했다고 주장하지 않는다. X86Board의 작은 주소공간 제약과 현재 호스트 메모리를 고려한 첫 파일럿 후보이며, 전체 sweep 전에 이 가정을 유지할지 검토한다.

예상 경고는 `DRAM device capacity (8192 Mbytes) does not match the address range assigned (2048 Mbytes)`다. 경고를 없애기 위해 device_size·refresh timing·전류 가정을 임의로 바꾸지 않는다. 이는 L1 index 결함과 구분되는 **공개한 모델 가정**이다. DRAM의 전류·전압 기본값을 Project 1 전체 칩 전력으로 사용하지 않으며, McPAT 공정·코어 전압·누설 및 HotSpot 가정은 아직 정하지 않았다.

## 3. 측정 흐름과 정확성 수정

| 순서 | 실행 모델 | 동작 | ROI 포함 여부 |
| --- | --- | --- | --- |
| Linux 부팅·입력 준비 | KVM | 이미지 버전·실행 파일·runconf·라이브러리·입력·해시 확인 | 제외 |
| 첫 `m5 exit` | KVM → O3 | O3 활성화와 timing memory mode 확인 | 제외 |
| 프로그램 초기화 | O3 | 입력 읽기·할당, 자연스럽게 형성되는 캐시/예측 상태 유지 | 제외 |
| WORKBEGIN | O3 | 통계 reset 1회 | 여기부터 시작 |
| 전체 계산 | O3 | blackscholes의 내부 반복과 worker 생성·join | 포함 |
| WORKEND | O3 | 통계 dump 1회 | 여기까지 포함 |
| 출력·정리·최종 exit | O3 | 실제 return code 0, 출력 count/finite 값, 완료 marker 검사 | 제외 |

ROI 안의 반복 수를 줄이거나, warmup이라는 이유로 앞부분을 자르거나, 명령 수 한도로 일부만 실행하지 않는다. 카운터만 reset하며 캐시/예측기를 비우지 않는다. 초기화에 의한 상태 형성이 충분한 정상상태 warmup이라는 뜻도 아니다.

### A. ROI 종료 이벤트의 quantum 지연 방지

고정 버전 SwitchableProcessor는 KVM이 있으면 quantum을 1 ms로 설정한다. `exitSimLoop()`는 quantum을 더해서 종료를 예약하므로 O3의 WORKBEGIN/WORKEND도 늦어질 수 있다. 시간 차이가 비슷해 보여도 집계된 활동 구간이 달라지는 문제다.

이번 Board subclass는 **모든 컴포넌트 연결 후, C++ 객체 생성 전** 전체 `eventq_index=0`, `sim_quantum=0`을 설정한다. quantum만 바꾸고 다중 큐를 남기지 않는다. 생성된 JSON에서도 전체 큐와 quantum을 검사한다. 이 정책의 첫 1코어 부팅·전환은 이번 실제 실행으로 검증하며, 후속 4/8코어 성공을 미리 주장하지 않는다.

### B. L1 index의 64 → 6 수정

고정 MESI L1 helper는 `start_index_bit`에 line bytes 64를 그대로 넣는다. 해당 값은 CacheMemory의 주소 shift로 전달되므로 정확성 문제다. 계층의 `incorporate_cache()` 후 L1I/D에 6을 명시하고, 실제 생성값을 검사한다. **프로젝트 Python 설정만 수정하며 gem5 재빌드는 요구하지 않는다.**

### C. 실제 프로그램 종료 코드 보존

검토한 PARSEC `parsecmgmt`는 실행 파이프라인의 benchmark 종료 코드를 보존하지 않고 마지막에 0으로 끝날 수 있다. 이번에는 guest의 runconf가 정해진 형식과 일치하는지 확인한 뒤, 임시 작업 폴더에서 실제 binary를 다음 인수로 실행한다.

```bash
"$binary" 1 in_4K.txt prices.txt
```

실제 child의 return code, 출력 행수, 유한한 수인지 검사한다. 이는 구조 검증이며 가격의 수치적 정답 비교는 아니다. binary뿐 아니라 실제 해석한 shared `libhooks`의 경로·SHA-256도 남긴다. 이미지의 동적 링크 구성이 예상과 다르면 preflight에서 중단한다.

### D. ROI dump를 직접 식별

gem5는 프로세스 종료 때 통계를 한 번 더 dump할 수 있다. 따라서 `stats.txt`의 마지막 블록을 쓰지 않는다. 다음 두 값이 동시에 맞는 유일한 블록을 `roi_stats.txt`로 보존한다.

```text
finalTick == WORKEND tick
simTicks  == WORKEND tick - WORKBEGIN tick
roi_seconds = simTicks / simFreq
```

O3의 `commitStats0.numInsts`는 architectural instruction, `commitStats0.numOps`는 micro-op을 포함하는 operation 수다. 두 지표를 따로 기록한다. `simInsts`는 정의가 달라 architectural instruction 합계와 같다고 강제하지 않는다. 전체 시스템 ROI 통계에는 해당 구간의 OS 활동도 포함된다.

## 4. 실행 방법

M1 패치를 이미 적용한 현재 저장소에 M2 패치를 적용한 뒤 아래를 실행한다. 기본 명령은 **설정 출력만** 수행하며 gem5·다운로드·결과 폴더 생성을 시작하지 않는다.

```bash
cd ~/multicore-computing-project
python3 problem1/scripts/run_m2_pilot.py
```

현재 실행기는 SimpleNetwork reset 수정의 빌드 기록을 요구한다. 먼저 `python3 problem1/scripts/gem5_stats_reset.py --apply-and-build --jobs 2`로 수정 빌드를 완료한 뒤 실제 한 건을 실행한다. 상세 근거는 [M3 입력 감사](M3_INPUT_AUDIT.md)를 참조한다.

```bash
python3 problem1/scripts/run_m2_pilot.py --run
```

기본 호스트 시간 제한은 **7200초(2시간)**다. 이는 예상 소요 시간이 아니라 중단을 위한 실행 옵션이며, 아키텍처 파라미터나 simulated time 한도가 아니다. 첫 실행의 전체 호스트 시간은 988.690초였으며 재실행 시간은 보장하지 않는다. 30초마다 `M2_RUNNING` 경과 시간과 gem5 RSS 추정 최고값이 출력된다.

```bash
python3 problem1/scripts/run_m2_pilot.py --run --timeout-seconds 14400
```

시간 제한이나 `Ctrl+C`로 중단한 결과는 FAIL이며 부분 ROI를 본실험 값으로 쓰지 않는다. 재실행은 새 결과 폴더를 만든다. 실행기는 자신이 시작한 gem5 프로세스 그룹만 종료한다. 최초 실행은 하나만 돌린다.

## 5. 성공 조건과 반환할 자료

성공 판정에는 다음이 모두 필요하다.

1. gem5 정상 종료와 실행 전 핵심 설정 검사 PASS.
2. 모든 SimObject가 event queue 0, quantum 0이며 요청한 CPU·캐시·DRAM 핵심 값 일치.
3. 정확히 `EXIT → WORKBEGIN → WORKEND → EXIT`. O3 runtime 활성 상태와 timing memory mode 확인.
4. 지정된 guest 검사 **18개가 각각 한 번 PASS**, 추가 FAIL 없음.
5. worker·실제 argv·artifact 해시가 기록되고 benchmark 실제 종료 코드가 0.
6. 지정 ROI와 정확히 일치하는 유일한 stats 블록, 양의 ROI 시간·O3 사이클·명령·operation 수.
7. 실행 중 설정·게스트·검증 코드·resource lock·통계 수정의 빌드 기록이 바뀌지 않음.
8. source/patch/binary build provenance와 WORKBEGIN 전후 네트워크 reset 검사 PASS.

정상 완료 출력 예시의 **형식**은 다음과 같다. 아래는 실제 실행 결과가 아니다.

```text
M2_O3_ROI=PASS
M2_NETWORK_RESET=PASS
M2_SUMMARY=/.../m2-blackscholes-c1w4-.../m2_summary.json
POWER_THERMAL_METRICS_VALID=NO; FULL_EXPERIMENT_ROW_COMPLETE=NO
ROI_SIMULATED_SECONDS=...
O3_ARCHITECTURAL_IPC=...
```

| 파일 | 의미 |
| --- | --- |
| `host_run.json`, `inputs/` | 실제 명령·호스트 제한·코드 해시·실행 입력 복사본·binary hash·Git 상태 |
| `gem5-build-info.txt`, `m2_requested.json` | 실제 binary 버전과 요청 profile·resource lock |
| `config.json`, `config.ini` | **초기 구성**: KVM active/O3 switched-out으로 생성됨. ROI 시점 상태는 이벤트 기록을 함께 확인 |
| `m2_config_check.json` | 게스트 실행 전 핵심 설정의 검사 결과 |
| `gem5.log`, `*.device` | 시뮬레이터와 게스트 전체 로그·해시·실제 인수·검사 결과 |
| `m2_events.jsonl`, `m2_event_record.json` | 이벤트 순서·tick·switch 완료 tick·active CPU 경로·timing mode |
| `stats.txt` | WORKBEGIN 전후 probe·ROI·최종 dump를 포함하는 원본 |
| `m2_network_reset_check.json` | reset 직후 throttle 0 및 ROI 집계 검증 |
| `roi_stats.txt` | tick으로 식별한 ROI 블록. 전체 실행 FAIL이면 이 파일이 있어도 유효 결과로 취급하지 않음 |
| `m2_summary.json` | 최종 PASS/FAIL·이유, simulated time·IPC, host elapsed/RSS, 검증 한계 |

첫 결과는 마지막 화면 출력과 `m2_summary.json`을 우선 공유한다. 실패하면 `gem5.log`, `*.device`, `m2_event_record.json`도 함께 확인한다. 결과 디렉터리는 Git에서 제외된다. 디스크 이미지를 다시 받거나 프로그램·반복 수·측정 구간을 바꾸기 전에 실패 원인을 구분한다.

## 6. 준비 단계에서 검증한 범위

- 고정 gem5의 클래스·파라미터·직렬화·CPU 전환·이벤트 큐·통계 등록 및 PARSEC 소스를 대조했다.
- Python 구문, Bash 구문, plan-only 경로와 patch 적용 가능성을 검사했다.
- 합성 통계·이벤트·콘솔 자료로 ROI 블록 오선택, 누락/중복 이벤트·검사, nonfinite 카운터, 실제 rc 7, PASS 뒤 late failure 등 거짓 성공 방지 검사를 수행했다.
- tiny ELF와 shared libhooks fixture로 정상 argv, rc 7, NaN, overflow, library 부재, 중복/symlink 입력 member, runconf 불일치를 검사했다. PTY fixture에서는 serial drain이 terminal 설정을 바꾸지 않는지도 확인했다.

이 검사는 **실제 PARSEC 계산이나 gem5 실행 테스트가 아니다.** 실제 kernel/image/O3 조합의 실행 성공은 사용자 WSL의 위 실행으로 확인한다. 단위 검사는 다음으로 다시 실행할 수 있다.

```bash
python3 -m unittest discover -s problem1/tests -p test_m2_contract.py
```

## 7. 이후 단계

M2 PASS 후 실제 `config`와 `roi_stats`의 필드로 gem5→McPAT 매핑 표를 만든다. 직접 관측·계산·추정·미지원 값을 구분하고 없는 활동 통계를 조용히 0으로 채우지 않는다. 공정·전압·누설·온도 가정을 설명한 뒤 McPAT 한 건을 연결한다. 이후 HotSpot의 전력 분할·면적·배치·냉각 조건을 정하고 한 행의 성능·전력·온도를 완성한다.

전체 sweep은 그 한 행을 검증하고 4코어의 worker/ROI/파라미터 전달까지 확인한 뒤 수행한다. 코어 수 비교는 `c1_w4`, 폭 비교는 `c4_w2`가 각각 기준이다.

## 근거

- [O3/캐시/DRAM/클록의 고정 소스 감사와 32개 원본 링크](M2_SOURCE_AUDIT.md).
- [SwitchableProcessor의 quantum과 알려진 전환 문제](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/processors/switchable_processor.py).
- [exitSimLoop의 예약 시점](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/sim/sim_events.cc).
- [단일/다중 이벤트 큐의 실행 조건](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/sim/simulate.cc).
- [CPU 전환 및 종료 시 자동 통계 dump](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/m5/simulate.py).
- [고정 공식 resource 소스의 parsecmgmt](https://github.com/gem5/gem5-resources/blob/672d04917020934d452b2e767e97875c34693dee/src/deprecated/parsec/disk-image/parsec/parsec-benchmark/bin/parsecmgmt).
- [blackscholes ROI와 출력 순서](https://github.com/gem5/gem5-resources/blob/672d04917020934d452b2e767e97875c34693dee/src/deprecated/parsec/disk-image/parsec/parsec-benchmark/pkgs/apps/blackscholes/src/blackscholes.c).
- [통계의 instruction/operation 구분](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/cpu/o3/commit.cc).
