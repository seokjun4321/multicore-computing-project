# M3: 검증한 gem5 ROI에서 첫 McPAT 전력 모델까지

기록 기준: 2026-11-19 한국 시간. 대상은 `blackscholes / simsmall / c1_w4 / worker 1`의 수정 후 실행 `m2-blackscholes-c1w4-409eux8o` 한 건이다. 이 문서는 코드·측정·모델 선택 기록이며 제출용 실험 분석 보고서가 아니다.

## 1. 무엇이 준비됐는가

수정 후 사용자 WSL 원시 증거의 10개 독립 검사를 통과했다. 이 입력을 읽어 CPU·캐시·directory·NoC·통합 메모리 컨트롤러의 McPAT XML을 만들고, 실행 종료 코드와 출력의 전력 합계를 검사하는 코드를 추가한다. gem5를 다시 실행하는 단계는 아니다.

**현재 실행 검증: 제작 환경의 실제 McPAT 변환·실행·합계 검사 PASS.** 마지막 검증 실행은 종료 코드 0, 호스트 38.129244643001584초다. L2 latency 미달 경고 1개를 보존했다. 사용자 WSL에서 새 McPAT 변환 실행은 아직 확인하지 않았다. HotSpot 연결, 전체 20개 구성, 실제 칩과의 물리 정확도 검증은 완료되지 않았다.

| 파일 | 역할 |
| --- | --- |
| `configs/m3-mcpat-model.json` | 이번에 선택한 전력 모델 파라미터·가정·제외 범위의 단일 기록 |
| `scripts/run_m3_mcpat.py` | 원시 증거 감사 → XML 생성 → McPAT 실행 → 결과 검증 |
| `scripts/m3_mcpat_cpu.py` | 측정 O3 코어 경로의 구성·활동량과 native CPU 모델 연결 |
| `scripts/m3_mcpat_uncore.py` | L1/L2·coherence metadata·NoC·MC 매핑 |
| `scripts/m3_mcpat_output.py` | 계층을 보존한 출력 해석, 합계·누설·평균 전력·에너지 검사 |
| 실행 폴더의 `mapping.json` | 각 입력의 출처·공식·근사·제외 항목 |
| 실행 폴더의 `run_manifest.json` | 사용 입력·코드·바이너리 해시와 실제 실행 명령 |

이번 구현은 이 한 건으로 범위를 제한했다. 다른 core count·폭·프로그램에 그대로 사용하지 않는다. 새 구성이나 지원하지 않는 활동이 들어오면 실패하도록 검사한다. 모델 JSON을 임의로 바꾸면 실행도 거부한다. 모델 변경은 설명·변환 코드·검증을 함께 갱신해야 한다.

## 2. 이미 확인된 gem5 입력

사용자 제공 ZIP SHA-256:

```text
7b5388b67b436e1005103bc76577e44680198c5f10202cbeb14f8f2380eba340
```

| 항목 | 값 | 해석 |
| --- | --- | --- |
| ROI ticks | 29,799,544,293 | WORKBEGIN 이후 reset부터 WORKEND까지 |
| ROI 시간 | 0.029799544293 s | 정확한 tick 차이 / 10^12 |
| O3 `numCycles` | 89,394,912 | quiesce를 별도로 제외하는 원시 카운터 |
| quiesce cycles | 93,209 | ROI 전체 시간 복원에 포함 |
| elapsed cycles | 89,488,121 | numCycles + quiesceCycles |
| idle cycles | 149,681 | 이미 numCycles 안에 포함; 다시 더하지 않음 |
| architectural instructions | 136,093,013 | micro-ops와 구분 |
| committed micro-ops | 251,374,157 | gem5 `numOps` |
| architectural IPC | 1.5223798531173676 | numInsts / numCycles |
| 실제 clock period | 333 ticks = 333 ps | 요청 문자열 3 GHz와 정확히 같지는 않음 |
| 실제 사용자 호스트 실행 시간 | 908.6265507659991 s | 시뮬레이션 ROI 시간과 구분 |
| corrected NoC forwarding | 1,952,997 messages / 44,951,208 bytes | 물리 flit 수가 아님 |

25개 throttle × 3종 forwarding 카운터의 reset 직후 값은 모두 0이다. 전체 네트워크·message 종류·throttle 합계가 일치한다. 실행별 `config.json/config.ini`, 10개 입력 스냅샷, 빌드/실행 manifest, 이벤트와 선택 통계 블록을 대조했다. reset 수정 전 결과와 수정 후 결과의 통계를 섞지 않는다.

## 3. 전력 모델 파라미터 설정 단계

아래 수치는 과제가 지정한 실리콘 사양이나 사용자 PC 사양이 아니다. 측정된 gem5 논리 구성에 native McPAT 회로 모델을 대응시키기 위한 선택이다. **실제 입력에서 직접 가져온 값, 계산한 값, 물리 모델 가정**을 구분한다.

### 3.1 공통 기술·전압·시간

| 항목 | 값 | 근거와 고정 정책 |
| --- | --- | --- |
| 공정 | 45 nm | 이번 분석 모델의 고정 기준 |
| 장치 종류 | HP, `device_type=0` | native 고성능 회로 모델 |
| 코어·캐시·NoC·MC 전압 | 1.0 V | 공통 on-chip 가정; DRAM 칩 전압을 대신하지 않음 |
| 누설 기준 온도 | 350 K = 76.85 °C | McPAT 입력 온도. HotSpot 측정 결과·주변 온도가 아님 |
| 배선 예측 | conservative, `interconnect_projection_type=1` | 비교 전 고정한 wire 모델 |
| long-channel / power gating | 0 / 0 | 조건부 누설 절감을 사용하지 않음 |
| native 주파수 | 3003 MHz | 정수 MHz를 받는 native 모델에 맞춘 값 |
| 가상 / 물리 주소 폭 | 48 / 48 bit | 생성된 게스트 CPUID `LongModeAddressSize=0x3030` |
| 기본 페이지 | 4096 bytes | native TLB의 페이지 표현 |
| DVFS·온도 반복 피드백 | 없음 | 동일한 기준 전압·350 K 누설을 사용 |

초기 검토의 일반적인 52-bit 물리 주소 가정은 실제 설정의 CPUID와 대조해 **계산 실행 전에 48-bit로 수정했다**. RAM 용량의 주소 비트 수와도 구분한다.

주파수를 반올림한 뒤 측정 시간을 바꾸지 않도록 다음 관계를 강제한다.

```text
exact_roi_seconds = 29,799,544,293 / 10^12
actual_elapsed_cycles = 89,394,912 + 93,209 = 89,488,121
actual_elapsed_cycles × 333 = 29,799,544,293 ticks

xml_cycles_scale = 0.999999
xml_total_cycles = 89,488,031.511879
xml_total_cycles / (3003 × 10^6) = 0.029799544293 s
xml_busy_cycles = (numCycles − idleCycles) × scale
xml_idle_cycles = (idleCycles + quiesceCycles) × scale
```

XML의 소수 cycle 값은 **분석용 정규화 값**이다. 원시 gem5 cycle 카운터를 수정하지 않는다. 명령어·메모리 접근·message 수 같은 이벤트 카운터는 주파수 비율로 조정하지 않는다. 최종 전력에 추가 보정계수를 곱하지도 않는다.

### 3.2 CPU

| 항목 | 모델 값 | 직접 대응 또는 근사 |
| --- | --- | --- |
| 코어 / HW thread | 1 / 1 | 생성된 측정 O3 구성 |
| fetch / issue / commit | 4 / 4 / 4 | 생성된 측정 O3 구성 |
| decode | 8 | 실제 기본값 유지; 임의로 4로 바꾸지 않음 |
| ROB | 192 entries | 실제 구성 |
| LQ / SQ | 32 / 32 entries | 실제 구성 |
| physical int / FP register | 256 / 256 | native 두 register class로 대응 |
| rename-visible int / FP 이름 | 38 / 48 | x86 micro/special/alias 이름 포함; GPR 개수가 아님 |
| unified IQ 64 | int 32 + FP 32 | 용량 합 보존. native 분리 배열의 포트·공유 구조는 근사 |
| pipeline depth | 12,12 | native OoO 회로의 추상화. gem5의 실제 물리 12단계라는 뜻이 아님 |
| ALU / MUL / FPU equivalent | 6 / 2 / 10 | scalar·shared SIMD FU를 한 번씩 배정. 물리 등가성의 불확실성이 큼 |
| instruction buffer | 16 packed bundles = 256 B | 논리 fetch queue 32 uops의 128 B를 CACTI 최소 16행으로 padding |
| rename | RAM, checkpoint 0 | native RRAT heuristic 사용 |
| duty factors | 모두 1 | clock-gating 활용률을 측정하지 않아 임의 할인하지 않음 |
| branch predictor | Tournament + BTB + RAS | native 저장 구조·태그·update heuristic 근사 포함 |

**Instruction-buffer 보정의 이유:** 처음에는 `ceil(fetchQueueSize / issueWidth)=8`개의 16-byte bundle로 만들었다. native CACTI가 `no valid data array organizations found`로 종료했고, 별도 진단 빌드로 실패 배열이 InstBuffer임을 확인했다. 고정 소스 `cacti/const.h`의 `MINSUBARRAYROWS=16`과 `cacti/parameter.cc`의 행 수 검사가 원인이다. 최종 native 모델은 최소 16행을 사용한다. 이는 물리 저장 공간을 과대 표현하는 명시적 근사이며, gem5 fetch queue를 64 uops로 바꾼 것이 아니다. 사용 통계는 그대로 유지한다. 진단용 소스 수정은 배포 바이너리·패치에 포함하지 않는다.

CPU 활동량의 주요 연결은 다음과 같다.

| 대상 | 사용한 gem5 정보 | 한계 |
| --- | --- | --- |
| ROB/IQ/RF | 해당 read/write/wakeup 카운터 | native 구조와 회로가 완전히 동일하지는 않음 |
| native total instructions | speculative decoded uops | committed ISA instruction 수와 다름 |
| rename writes | executed RF writes | rollback·rename 후 취소의 정확한 RAT write count가 아님 |
| ALU/MUL/FPU access | issued operation class 합 | latency 또는 SIMD lane 수를 추가 곱하지 않음 |
| CDB | integer RF writes에서 issued MUL/DIV를 분리, FP RF writes | 실제 producer별 broadcast를 측정한 값이 아님 |
| RAS function_calls | (pushes + pops) / 2 | native 동일 read/write 사용에 맞춘 평균; 서로 다른 access energy는 보존하지 못함 |
| TLB | read + write accesses/misses | instruction fetch 분류도 합산, 기본 page geometry로 모델링 |

별도 CC/misc register 회로, SimpleIndirectPredictor, vector/predicate/matrix 전용 회로와 일부 특수 FU는 native 대응이 불완전해 제외 범위를 기록한다. **일부 제외 회로는 실제 활동이 0이 아니다. 따라서 전체 물리 칩 전력을 완벽히 포괄한다고 주장하지 않는다.** 지원하지 않는 vector 등의 활동이 나오면 중단하는 검사도 있다. 누락 통계를 임의의 0으로 채우지 않는다. 예외적으로 고정 `src/cpu/base.cc`에서 자기 자신을 prerequisite로 삼아 0이면 출력하지 않는 것이 확인된 네 vector/predicate RF 카운터는 그 근거를 명시해 해석한다. 이를 일반적인 누락 필드의 0 대입 규칙으로 확대하지 않는다.

### 3.3 Cache, coherence metadata, NoC, memory controller

| 항목 | 값·모델 | 근거 또는 근사 |
| --- | --- | --- |
| L1I / L1D | 각 32 KiB, 64 B line, 8-way, 1 bank | 실제 gem5 구성 |
| shared L2 | 2 MiB, 64 B line, 16-way, 1 bank | 실제 gem5 구성 |
| cache throughput / latency | 1 / 1 cycle | Ruby array 설정을 참조한 목표. 45 nm 실제 타이밍 달성의 증거가 아님 |
| cache 보조 buffer | miss/fill/prefetch/writeback 각 16 entries | 일반적인 제어 overhead 가정; 실제 prefetch 실행을 뜻하지 않음 |
| coherence metadata | 별도 256 KiB, 32,768 × 8-byte records | combined L2 state/owner/sharer + directory의 대체 모델 |
| directory activity | state dispatch마다 read 1 + rewrite 1 | 실제 SRAM access count나 엄밀한 전력 상한이 아님 |
| directory misses | 0 | 명시적인 ideal all-hit 가정 |
| NoC topology | 5 routers, 각 5 input / 5 output ports | 실제 fully connected graph에서 유도 |
| native flit / VC / buffer | 128 bit / 3 / VC당 8 flits | SimpleNetwork의 물리 flit 측정이 아닌 회로 표현 가정 |
| NoC wire geometry | 5×1, coverage 1, routing overhead 0.5 | 완전 연결 그래프의 정확한 배치 복원이 아님 |
| MC / channel / ranks | 1 / 1 / 2 | 실제 구성 |
| MC clock / transfer rate | 800 MHz / 12,800 MB/s | tCK 1250 ps, DDR×2, 64-bit data bus; decimal MB |
| MC queues | request window 96, IO buffer 64 | read32/write64의 native 대체 표현 |
| MC PHY | 포함, `LVDS=0` | generic non-LVDS 계수. 특정 DDR3 PHY 실측 보정이 아님 |
| ECC overhead | native 1/8 확장 유지 | native MC의 64→72 data bits/line bytes. gem5 timing에는 반영하지 않음 |
| 외부 DRAM 칩·주변장치 회로 | 제외 | on-chip MC/PHY와 실제 DMA traffic은 포함 |

NoC activity는 message 종류마다 `ceil(message_bytes / 16)`을 적용해 합산한 **3,785,949 forwarding-flit equivalents**다. 원시 message가 이미 forwarding 방문을 집계하므로 router 수나 hop 수를 한 번 더 곱하지 않는다.

| 구역 | 검증된 ROI activity |
| --- | --- |
| L1I | reads 16,347,057, misses 7,202 |
| L1D | reads 34,842,275, writes 8,241,792, read misses 161,754, write misses 28,140 |
| L2 | read-class 168,955, write-class 28,140, read misses 1,698, write misses 718 |
| combined directory | reads 592,799, rewrites 592,799 |
| MC accepted requests | reads 2,440, writes 3,079; 각각 64-byte request |

L2 GETX를 write-class로 사용하는 등의 cache activity는 demand-request 기반 근사다. PUTX를 모두 dirty data write로 더하지 않는다. ROI 경계에서 in-flight 요청이 남을 수 있어 L1 miss 수와 다음 단계 요청 수의 일치를 억지로 맞추지 않는다. MC accepted requests와 DRAM issued bursts도 구분한다.

## 4. 출력과 성공 판정

평균 전력과 에너지는 다음과 같이 계산한다.

```text
static_leakage_w = Subthreshold Leakage + Gate Leakage
average_power_w = Runtime Dynamic + static_leakage_w
energy_j = average_power_w × exact_roi_seconds
```

`Peak Dynamic`은 workload의 평균 동적 전력이 아니다. Processor 값과 바로 아래 `Total ...` 그룹의 합을 비교하며, 상세 Core/L1/TLB 등을 다시 더하지 않는다. 출력은 6자리 유효숫자로 반올림되므로 이 출력 정밀도에 따른 합계 오차만 허용한다. 상세 구성에서 원래 출력되지 않는 면적·gate leakage는 0으로 만들지 않는다.

실행 결과에서 반드시 별도로 읽을 항목:

- `status=PASS`: 선언한 모델의 변환·실행·출력 합계 검사를 통과했다는 뜻.
- `timing_warning_free`: native McPAT이 latency/throughput 경고를 출력했는지.
- `timing_constraints_satisfied=false`: 출력에서 타이밍 미달이 확인됨. 경고가 없을 때도 물리 signoff를 증명할 수 없어 `null`로 기록.
- `physical_accuracy_validated=false`: 실제 칩 보정은 하지 않았음.
- `power_thermal_metrics_valid=false`, `full_experiment_row_complete=false`: HotSpot까지 연결한 행이 아님.
- `sweep_ready=false`: 다른 19개 조합으로 바로 확대하지 않음.

CACTI의 timing 경고는 stdout에 출력되므로 stderr만 검사하지 않는다. 경고를 제거하려고 gem5 latency나 native 목표를 조용히 변경하지 않는다. 원래 메시지를 `mcpat.txt`와 JSON에 함께 보존한다.

이번 L2의 `dataAccessLatency=1`은 시뮬레이션 전체 L2 hit latency가 아니다. 실제 `resourceStalls=false`에서는 Ruby array resource reservation이 활성화되지 않으며, L2 controller의 request/response latency는 각각 2 cycles, `to_l1_latency`는 1이다. 따라서 native 1-cycle SRAM 목표를 end-to-end L2 hit 시간으로 설명하지 않는다. 경고가 남은 상태에서 회로 타이밍과 gem5 성능이 물리적으로 정합한다고 주장할 수 없다. 최종 power/temperature 비교 전에 이 모델 선택을 재검토해야 한다.

### 실제 첫 전력 결과

아래는 사용자의 corrected ROI를 **제작 환경에서 실제 native McPAT에 넣어 계산한 예비 모델 추정치**다. 최종 실험값이나 사용자 WSL의 새 McPAT 실행 결과로 표시하지 않는다. 개발 과정의 실패 실행, uncore-only 진단, Penryn parser fixture 수치를 사용하지 않았다.

| 항목 | 결과 |
| --- | --- |
| Runtime Dynamic | 23.0008 W |
| Subthreshold Leakage | 19.038 W |
| Gate Leakage | 1.2776 W |
| Static Leakage 합 | 20.3156 W |
| 모델 평균 전력 | **43.3164 W** |
| 정확한 ROI에 대한 모델 에너지 | 1.2908089804133052 J |
| 모델 면적 | 156.301 mm² |
| native 종료 코드 / 출력 합계 검사 | 0 / 7개 PASS |
| stdout timing warning / stderr | L2 latency 경고 1개 / 빈 파일 |

일반적인 실제 프로세서 측정치와 비교해 정확성이 검증된 수치가 아니다. 특히 FPU equivalent, register/queue 표현, 누설 온도, metadata와 NoC 배치·일부 회로 누락이 영향을 준다. 모델 면적도 실제 제작 가능한 floorplan의 면적으로 확정하지 않는다.

별도 진단에서 선택된 L2 SRAM의 access time은 **3.237513910681095 ns = 약 9.722254 cycles**였다. 1-cycle 목표보다 크다. 올림 10 cycles는 이 선택 조직의 값이며 더 빠른 다른 조직이 없다는 증명이 아니다. 진단의 stdout은 본 실행과 바이트까지 같고, 진단용 출력 추가는 배포 McPAT 소스에 적용하지 않았다. [진단 자료](../validation/m3-mcpat-pilot/l2-timing-diagnostic.json)를 함께 보존한다.

## 5. 사용자 WSL에서 실행

새 패치를 적용한 뒤 프로젝트 최상위에서 실행한다. 결과 폴더 이름은 실제로 검증한 기존 M2 폴더를 지정한다.

```bash
cd ~/multicore-computing-project
python3 problem1/scripts/run_m3_mcpat.py
python3 problem1/scripts/run_m3_mcpat.py --run \
  --evidence-dir problem1/results/m2-blackscholes-c1w4-409eux8o
```

첫 명령은 선택한 모델과 실행 계획만 출력한다. 두 번째 명령은 기존 파일의 감사·XML 생성·McPAT 계산을 수행한다. 자동 생성되는 새 `problem1/results/m3-mcpat-c1w4-*` 폴더에 결과를 남긴다. 원래 M2 결과를 덮어쓰지 않으며, `--outdir`로 지정한 경로가 이미 있으면 거부한다.

기본 timeout 600초는 중단 보호값이며 소요 시간 예측이 아니다. 중단 시 자신이 시작한 McPAT process group만 종료한다. 외부 소스의 HEAD와 기존 GCC 호환성 패치 적용 결과를 정확한 파일 해시로 검사한다. 추가로 손댄 source가 있으면 확인을 위해 중단한다. 사용자의 기존 실행 파일 해시를 기록하지만, 재빌드하지 않은 바이너리와 source가 실제로 대응하는지는 독립적으로 증명하지 못한다.

핵심 산출물:

```text
evidence-audit.json      이전 gem5 원시 자료의 독립 검사
model.json              이 실행에 사용한 모델 가정
mapping.json            config/stat → XML 항목별 출처와 근사
input.xml               실제 native McPAT 입력
inputs/                 변환 입력·사용 코드 스냅샷
run_manifest.json       입력·바이너리·소스 해시와 실행 명령
mcpat.txt               stdout 원문, timing warning 포함
mcpat.stderr.txt        stderr 원문
m3_summary.json         실행·회계 검사 및 모델 전력·에너지
m3-mcpat-evidence.zip    위 결과와 입력 스냅샷을 묶은 전달용 파일
```

입력·생성 XML·바이너리 변경 여부를 실행 후 다시 검사한다. 누락/NaN/음수/합계 불일치·잘못된 ROI·미지원 구성은 정상 결과로 저장하지 않는다.

## 6. 검증 범위와 다음 단계

검증용 코드에는 실제 corrected ROI를 사용하는 regression과 출력 parser의 손상 사례 검사가 있다. 원시 증거를 Git에 복제하지 않으며, 환경 변수로 경로를 지정한다.

```bash
M3_EVIDENCE_DIR="$PWD/problem1/results/m2-blackscholes-c1w4-409eux8o" \
  python3 -m unittest discover -s problem1/tests -p 'test_m3_mcpat*.py' -v
```

CPU 6개, 실제 raw uncore 9개, 출력 parser 7개를 합친 **22개 테스트가 PASS**했다. 전체 검증 영수증과 실제 native 출력은 [validation/m3-mcpat-pilot](../validation/m3-mcpat-pilot/README.md)에 기록했다. 입력 XML SHA-256은 `28cdbeb9320b463e5b98fb02fa52380ce3687151ac2982b972e609eb92d35b51`, stdout SHA-256은 `43966276389ae6d89cc6a8bfbfa24de167e890cdf356fc14bf84a38150f8016c`다. 제작 환경에서의 실제 McPAT 계산은 사용자의 WSL에서 새로 실행했다는 뜻이 아니다.

다음은 이 제한된 모델의 한계·타이밍 경고를 정리하고, 사용자 WSL 결과를 대조한 후 M4에서 전력·면적을 중복 없는 thermal block으로 나누는 일이다. HotSpot floorplan, block 이름, 공기 온도·package/heatsink 설정은 **별도의 열 모델 파라미터 설정 단계**로 설명한 뒤 적용한다. 같은 ROI의 성능·전력·온도가 한 행으로 연결되기 전에는 전체 sweep을 시작하지 않는다.

## 7. 고정 소스 근거

- [McPAT XML parser](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/XML_Parse.cc): native 이름·형·component 순서.
- [McPAT core](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/core.cc): CPU 구조·활동량·runtime consumer.
- [McPAT shared cache](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/sharedcache.cc), [NoC](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/noc.cc), [memory controller](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/memoryctrl.cc): uncore 회로 모델과 활동량을 사용하는 계산 경로.
- [McPAT processor](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/processor.cc): 계층·면적·Runtime Dynamic 및 leakage 출력.
- [CACTI minimum rows](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/cacti/const.h), [array geometry checks](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/cacti/parameter.cc), [timing warnings](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/array.cc): 최소 배열 제약 및 경고 보존 근거.
- [gem5 X86ISA](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/arch/x86/X86ISA.py): guest CPUID address widths.
- 세부 field별 고정 소스 URL은 모델 JSON과 실행별 `mapping.json`에 함께 기록한다.
