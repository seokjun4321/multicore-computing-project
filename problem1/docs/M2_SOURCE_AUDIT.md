# M2 소스 감사 — 첫 O3 파일럿 아키텍처

기준일: **2026-11-19**. 검토 대상은 gem5 **v24.1.0.3**, commit **`b9da2bfe1e21f6efa2730edd4e80e58c5d965458`**이다. 첫 실행 후보는 `blackscholes / simsmall / 1 core / worker 1 / fetch·issue·commit 4`이다.

**이 문서는 고정 버전 소스와 구성 논리를 검토한 기록이다. 이 감사 과정에서 gem5를 실행하거나 KVM→O3 전환·벤치마크·ROI를 검증하지 않았다.** 실제 적용값과 실행 성공 여부는 해당 실행의 `config.json`, `config.ini`, 종료 이벤트 및 ROI 통계로 확인해야 한다. M1 부팅·파일 점검 PASS는 별도의 기존 증거이며, M2 측정 성공으로 승격하지 않는다.

## 1. 파라미터의 성격과 현재 선택

이번 단계부터 본실험 후보 아키텍처 값을 입력한다. 아래의 **팀 설계 선택**, **고정 버전 기본값 유지**, **정확성 수정**을 구분한다. 소스 코드에 기본값이 있다는 사실은 과제에서 그 값을 강제했다는 뜻이 아니다. 과제 요구사항 여부는 `Project.pdf`의 해당 문구와 별도로 대조해야 한다.

| 항목 | M2 첫 파일럿 후보 | 성격·이유 |
| --- | --- | --- |
| ISA / CPU | X86 / `X86O3CPU` | 확보한 X86 워크로드를 timing CPU에서 실행 |
| 코어 / 하드웨어 스레드 | 1코어 / 코어당 1스레드 | 첫 ROI 파일럿의 팀 설계 선택 |
| 보드·CPU 클록 | 요청값 3 GHz | 모든 비교에서 고정할 후보; 호스트 i7의 실클록과 무관 |
| fetch / issue / commit | 4 / 4 / 4 | 이후 2·4·8 비교를 위한 팀 설계 선택 |
| decode / rename / dispatch / writeback / squash | 모두 8 | 고정 버전 기본값 유지 |
| ROB / IQ / LQ / SQ | 192 / 64 / 32 / 32 entries | 고정 버전 기본값 유지 |
| L1I / L1D | 코어당 각각 32 KiB, 8-way | 팀 설계 선택 |
| 공유 L2 | 총 2 MiB, 16-way, 1 bank | 팀 설계 선택; 코어 수 비교에서도 총용량 고정 |
| 캐시 라인 / 일관성 | 64 bytes / MESI Two Level | 기존 프로토콜 사용, 라인 크기 명시 |
| replacement / prefetch | TreePLRU / 비활성 | Ruby 기본 replacement와 MESI L1 기본 정책 유지 |
| L1 set index 시작 비트 | **6** | 고정 버전 stdlib 구성의 잘못된 64 입력을 바로잡는 정확성 수정 |
| 메모리 | 원본 `DDR3_1600_8x8`, 단일 채널, 주소범위 2 GiB | 타이밍·전류·rank 기본값 유지; 용량 경고와 모델 한계 기록 |
| McPAT / HotSpot 가정 | 미정 | 이번 CPU 파일럿으로 공정·전압·floorplan·냉각 조건을 확정하지 않음 |

향후 코어 1·4·8 및 폭 2·4·8은 실험 설계안이다. 첫 파일럿이 성공하기 전에 전체 조합의 실행 가능성이나 측정 완료를 주장하지 않는다.

## 2. O3 기본값과 X86 재정의

`BaseO3CPU.py`와 `X86CPU.py`를 함께 읽어야 한다. 일반 O3의 기본값만 읽으면 X86의 CC 레지스터 수, 기능 유닛 및 TSO 설정을 놓친다. [S1], [S2]

**직렬화 이름은 별도다.** Python 구성 클래스 `X86O3CPU`는 `type`을 재정의하지 않으므로 JSON 및 `cpu.type`에는 부모의 **`BaseO3CPU`**가 나타난다. `MetaSimObject`가 클래스 이름으로 type을 자동 생성하지 않으며 `get_config_as_dict()`는 `self.type`을 기록한다. 따라서 JSON은 BaseO3CPU와 X86 ISA를 함께 검사하고, 전환 후 Python 클래스 `X86O3CPU` 및 C++ `switchedOut()` 활성 상태를 따로 확인한다. [SimObject 직렬화 소스](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/m5/SimObject.py)

| 파라미터 | 고정 버전 기본값 | 이번 후보 | 근거 |
| --- | ---: | ---: | --- |
| `fetchWidth`, `issueWidth`, `commitWidth` | 각각 8 | 각각 4 | `BaseO3CPU.py` 89, 120, 128행 |
| `decodeWidth`, `renameWidth`, `dispatchWidth` | 각각 8 | 유지 | 같은 파일 101, 108, 119행 |
| `wbWidth`, `squashWidth` | 각각 8 | 유지 | 같은 파일 121, 129행 |
| `fetchBufferSize` / `fetchQueueSize` | 64 bytes / 32 micro-ops per thread | 유지 | 같은 파일 90–93행 |
| `numROBEntries` / `numIQEntries` | 192 / 64 | 유지 | 같은 파일 173–174행 |
| `LQEntries` / `SQEntries` | 32 / 32 | 유지 | 같은 파일 140–141행 |
| `numRobs` | 1 | 유지 | 같은 파일 158행 |
| `numPhysIntRegs` / `numPhysFloatRegs` | 256 / 256 | 유지 | 같은 파일 160–165행 |
| `numPhysVecRegs` / `numPhysVecPredRegs` / `numPhysMatRegs` | 256 / 32 / 2 | 유지 | 같은 파일 166–170행 |
| `numPhysCCRegs` | 일반 O3: 0; **X86: int 레지스터 수 × 5** | **1280** | `X86CPU.py` 97행 |
| `branchPred` | `TournamentBP` | 유지 | `BaseO3CPU.py` 190–192행 |
| `fuPool` | **X86는 `DefaultX86FUPool`** | 유지 | `X86CPU.py` 69–106행 |
| `needsTSO` | 일반 O3: False; **X86: True** | **True** | `X86CPU.py` 89행 |

기능 유닛 수도 폭에서 자동으로 결정되지 않는다. `DefaultX86FUPool`에는 IntALU 6개, X86 IntMultDiv 2개, FP_ALU 4개, FP_MultDiv 2개, SIMD_Unit 4개, RdWrPort 4개 등이 포함된다. X86 정수 나눗셈 micro-op 지연도 일반 `IntMultDiv`와 다르게 재정의된다. 물리 레지스터·기능 유닛의 구성과 ISA별 사용 여부를 보존하고, 이를 실제 Intel 제품의 구조라고 설명하지 않는다. [S2], [S3]

### 폭 실험 해석

`w2`, `w4`, `w8`은 **fetch·issue·commit 세 파라미터를 함께 변경하는 실험**이다. issue 폭 하나만의 효과라고 보고하면 안 된다. decode·rename·dispatch·writeback·squash를 8로 고정하면 해당 폭들이 8 미만으로 제한하는 상황은 피하지만, 모든 병목이 사라지는 것은 아니다. 기능 유닛 수·종속성·분기·큐 크기·캐시·메모리 제한은 유지된다.

McPAT 입력을 만들 때도 모든 폭을 `w`로 채우면 안 된다. 예를 들어 이번 후보의 decode 폭은 8이고 issue 폭은 4다. gem5의 실제 구성 필드별 대응과 x86 micro-op·명령어 통계의 차이를 별도로 검증해야 한다.

## 3. L1 set index 결함: O3 실행 전에 수정할 이유

64-byte 라인의 offset은 6비트다. 32 KiB, 8-way L1에는 `32768 / (8 × 64) = 64`개 set이 있으므로 set index는 주소의 6–11번 비트를 사용해야 한다.

고정 버전의 stdlib MESI L1 생성자는 `start_index_bit=self._cache_line_size`를 사용한다. 입력된 line size가 64이면 index **비트 번호**에도 64가 들어간다. 이것은 경고를 지우기 위한 변경과 성격이 다르며, 측정할 캐시의 주소 해석을 바로잡는 수정이다. [S4]

| 소스 위치·함수 | 확인한 논리 | 결과 |
| --- | --- | --- |
| `l1_cache.py` 65–84행 | `cache_line_size`를 저장하고 L1I/D의 `start_index_bit`에 그대로 전달 | 입력 64 bytes가 비트 번호 64로 사용됨 |
| `RubyCache.py` 41행 | 정상 기본값의 설명은 `6` for 64-byte line | 명시된 잘못된 64가 이 기본값을 덮어씀 |
| `CacheMemory.cc` 70–85행, 생성자 | `m_start_index_bit = p.start_index_bit` | log2 변환이나 범위 보정 없음 |
| 같은 파일 105–126행, `init()` | set 수와 그 log2만 계산 | 시작 비트는 수정하지 않음 |
| 같은 파일 137–143행, `addressToCacheSet()` | `bitSelect(address, start, start + set_bits - 1)` | 이 L1에서 `bitSelect(addr, 64, 69)` |
| `Address.cc` 40–45행, `bitSelect()` | `bits<Addr>(addr, big, small)` 호출 | 하위 경계 64를 그대로 전달 |
| `types.hh` 147행 / `bitfield.hh` 79–85행 | `Addr`는 `uint64_t`; 구현은 `(val >> last) & mask(nbits)` | **64-bit 값의 64-bit right shift: C++ undefined behavior** |

이 경로에는 shift 크기 64를 안전하게 처리하는 guard나 추후 `ceilLog2` 보정이 없다. 컴파일러·실행 환경에 따라 결과가 달라질 수 있으므로 잘못된 설정에서의 유효 캐시 용량이나 miss rate를 한 가지 수치로 단정하지 않는다. 해당 상태의 O3 캐시 성능값은 신뢰할 수 없다. [S5], [S6], [S7], [S8], [S28]

**수정 방법:** 프로젝트의 cache hierarchy 설정에서 stdlib의 `incorporate_cache(board)` 후 각 L1I/D의 `start_index_bit`를 `log2(cache_line_size)`, 즉 6으로 명시한다. instantiate 전에 수행하는 파라미터 수정이므로 이 수정만을 위해 외부 gem5 소스나 바이너리를 재빌드할 필요는 없다. 실제 `config.json`에서 모든 L1의 값이 6인지 검사한다.

L2는 기존 `getIndexBit()`가 `log2(line_size) + log2(num_l2_banks)`를 계산하므로, 이번 64-byte·1-bank 구성에서 6으로 정상이다. [S9]

M1은 `atomic_noncaching`으로 부팅·파일을 점검한 단계다. 그 PASS를 O3 캐시 동작의 검증으로 사용하지 않았으므로, 이 발견이 기존 M1의 파일 점검 성공을 취소하지는 않는다.

## 4. 일관성·캐시·네트워크의 추가 고정값

### eviction 알림과 L2 용량

`BaseCPUCore.requires_send_evicts()`는 ISA가 X86 또는 ARM이면 CPU 모델 검사보다 먼저 `True`를 반환한다. 따라서 X86 KVM core로 계층을 만들었어도 MESI L1의 `send_evictions=True`이며, 이 설정 때문에 O3 전환 후 LSQ에 필요한 eviction 알림이 꺼지는 문제는 없다. 실제 연결·CPU 전환 성공은 실행으로 확인해야 한다. [S4], [S10]

`MESITwoLevelCacheHierarchy`는 private L1·shared L2 구조이며 각 L2 bank에 `l2_size`를 그대로 전달한다. 현재 `2MiB × 1 bank = 총 2MiB`다. 나중에 bank 수만 늘리면 총용량도 늘어나므로, bank 수와 총 L2 용량을 혼동하지 않는다. replacement는 기본 `TreePLRURP`이며 정확한 LRU로 표기하지 않는다. [S5], [S11]

### 지연 필드는 의미별로 구분

| 설정 | 원본 값 | 의미·주의 |
| --- | --- | --- |
| L1 `l1_request_latency` / `l1_response_latency` | 2 / 2 cycles | 프로토콜 메시지를 큐에 넣을 때 사용하는 지연 |
| L1 `to_l2_latency` | 1 cycle | 해당 L2 방향 프로토콜 메시지에 사용하는 지연 |
| L2 `l2_request_latency` / `l2_response_latency` | 2 / 2 cycles | L2 프로토콜 메시지 경로의 지연 |
| L2 `to_l1_latency` | 1 cycle | 해당 L1 방향 프로토콜 메시지에 사용하는 지연 |
| controller `mandatory_queue_latency` | 1 cycle | sequencer가 top-level mandatory queue에 요청을 넣을 때 사용하는 기본 지연 |
| RubyCache `dataAccessLatency` / `tagAccessLatency` | 1 / 1 cycles | 데이터·태그 배열 리소스 설정; 프로토콜 메시지 지연과 다른 필드 |
| RubyCache `dataArrayBanks` / `tagArrayBanks` | 1 / 1 | L2 bank 수와 별개인 배열 내부 파라미터 |
| RubyCache `resourceStalls` | False | `checkResourceAvailable()`가 배열 리소스 충돌로 stall시키지 않음 |
| MESI L1/L2 `transitions_per_cycle` | 각각 4 | 상태기계의 처리 제한; CPU issue 폭과 별개 |

근거는 SLICC L1/L2 프로토콜, RubyCache, controller 및 sequencer 소스다. [S5], [S12], [S13], [S14], [S15], [S29]

위의 1·2 cycles를 모두 더해서 “L1 hit latency”나 “L2 hit latency”라고 쓰면 안 된다. `mandatoryQueueLatency()`는 기본 hit 경로 지연을 제공하고, 프로토콜 경로·응답 처리·네트워크·대기 상태에 따라 추가 시간이 달라진다. 배열의 `data/tagAccessLatency=1`도 전체 접근 지연 1 cycle을 보장하지 않는다. `resourceStalls=False`인 점까지 같이 기록한다.

### 네트워크

stdlib `SimplePt2Pt`는 Garnet이나 mesh가 아닌 **컨트롤러별 switch와 switch 간 전결합 연결을 갖는 simple network**다. 코어 수를 바꾸면 연결되는 controller·switch·link 수가 달라질 수 있다. [S16]

| 기본 필드 | 값 |
| --- | --- |
| 가상 네트워크 수 | 3 |
| `BasicLink.latency` | 1 cycle |
| `BasicRouter.latency` | 1 cycle |
| Switch `int_routing_latency` / `ext_routing_latency` | 기본 각각 1 cycle |
| 내부·외부 link `bandwidth_factor` | 각각 16 |
| SimpleNetwork `endpoint_bandwidth` | 1000, bandwidth adjustment factor |
| SimpleNetwork `buffer_size` | 0, infinite buffering을 뜻하는 기본값 |

단위가 설명되지 않은 bandwidth factor를 곧바로 GB/s로 옮기지 않는다. 실제 객체별 link/router 지연·클록·buffer 값을 dump에 보존해야 한다. [S17], [S18], [S19]

## 5. 클록 상속과 3 GHz의 tick 양자화

`AbstractBoard.__init__()`는 보드의 `SrcClockDomain`에 요청한 `clk_freq`를 설정한다. L1 controller와 sequencer에는 보드 클록을 명시한다. RubySystem과 RubyController는 `ClockedObject`의 `Parent.clk_domain`을 상속하며, proxy 해석은 적합한 속성을 찾을 때까지 조상으로 올라간다. 검토한 기본 stdlib 경로에는 RubySystem·L2를 1 GHz로 고정하는 별도 override가 없다. **따라서 별도 설정이 없다면 Ruby/L2/network도 보드 3 GHz를 상속하는 것이 소스상 기대값이다.** 실제 생성된 clock domain 경로와 주기는 `config.json`에서 검증한다. [S4], [S11], [S20], [S21], [S22], [S23]

L2·Ruby·network를 1 GHz로 명시하려면 이를 원본 기본값 보존으로 설명하지 말고 별도의 uncore 설계 선택으로 기록해야 한다. CPU와 다른 클록에서 동작하는 파라미터의 cycle을 CPU cycle로 환산 없이 합산하면 안 된다.

1 ps tick을 사용하는 경우 3 GHz의 이상적인 주기는 약 333.333 ps다. gem5의 시간 변환은 정수 tick으로 반올림하므로 생성되는 주기는 **333 ticks = 333 ps**이고, 그 역수는 약 **3.003003003 GHz**다. 이것은 호스트 CPU 속도의 측정값이 아니라 시뮬레이터 시간 표현의 결과다. [S24]

기록에는 요청한 `3GHz`, 실제 `clock=[333]`, `simFreq=10^12 ticks/s`를 함께 남긴다. ROI 시간은 simulator의 tick/second 값을 사용한다. McPAT 연계 시 사용할 MHz와 cycle/time 변환도 요청값과 실효값 중 무엇을 사용하는지 일관되게 정해야 한다.

## 6. DDR3 2 GiB 주소범위와 용량 경고

### 유지할 원본 파라미터

`DDR3_1600_8x8`는 Micron 4-Gbit 소자에 근거한 원본 모델이다. 이번 후보는 소자 density·rank·타이밍·전류를 임의 변경하지 않고 2 GiB 주소범위를 할당한다. [S25]

| 항목 | 원본 값 |
| --- | --- |
| `device_size` | 512 MiB = 4 Gbit |
| `device_bus_width` / `devices_per_rank` | 8 bits / 8개, 채널 데이터 폭 64 bits |
| `ranks_per_channel` / `banks_per_rank` | 2 / 8 |
| `device_rowbuffer_size` | 소자당 1 KiB, rank 전체 8 KiB |
| 원본 nominal 용량 | `512MiB × 8 × 2 = 8GiB` |
| 이번 할당 주소범위 | 2 GiB |
| `tCK` / `tBURST` | 1.25 ns / 5 ns |
| `tRCD` / `tCL` / `tRP` | 각각 13.75 ns |
| `tRAS` / `tRFC` / `tREFI` | 35 ns / 260 ns / 7.8 μs |
| 원본 DRAM `VDD` | 1.5 V; CPU/McPAT 전압을 결정하는 값이 아님 |
| 주소 매핑 / page policy / scheduling | `RoRaBaCoCh` / `open_adaptive` / `frfcfs` |

주소 매핑·page policy·scheduling 기본값은 인터페이스와 컨트롤러 소스에서 확인했다. [S30], [S31], [S32]

주소범위와 원본 용량이 다르므로 다음 형태의 경고를 예상한다.

```text
DRAM device capacity (8192 Mbytes) does not match the address range assigned (2048 Mbytes)
```

이 경고를 없애려고 `device_size`만 줄이지 않는다. 또한 이 메시지가 호스트 RAM 8 GiB를 추가로 할당했다는 뜻이라고 설명하지 않는다. 시뮬레이션 주소범위와 호스트 프로세스 실제 메모리 사용량은 별도다.

### 주소범위는 row 수에도 영향을 준다

`DRAMInterface` 생성자는 다음 두 계산을 별도로 수행한다. [S26]

1. 경고용 nominal 용량: `device_size × devices_per_rank × ranks_per_channel`.
2. `rowsPerBank`: **할당된 주소범위**를 `rowBufferSize × banksPerRank × ranksPerChannel`로 나눔.

이번 설정의 row 수는 `2GiB / (8KiB × 8 × 2) = 16,384 rows/bank`다. 같은 원본의 전체 8 GiB 주소범위였다면 65,536 rows/bank다. 따라서 **실제 8 GiB DIMM의 일부 2 GiB만 사용하는 상황을 그대로 재현한 모델이라고 단정할 수 없다.** 정확한 설명은 “4-Gbit 소자의 원본 타이밍·전류와 dual-rank 구성을 유지하면서 주소범위와 row 수를 축소한 연구용 메모리 모델”이다.

이 가정을 모든 비교에서 고정하면 비교의 기준을 일관되게 유지할 수 있지만, 실제 제품의 절대 성능·DRAM 전력 정확성까지 보장하지는 않는다.

### DDR4로 바꾸거나 density를 줄이지 않은 이유

원본 `DDR4_2400_8x8`는 **1 GiB/device × 8 devices × 2 ranks = 16 GiB**다. 2 GiB 주소범위를 지정해도 자동으로 정확한 2 GiB DDR4 부품 모델이 되지 않는다. 1 rank·256 MiB/device로 바꾸면 산술적인 총용량은 2 GiB지만, rank 병렬성과 density에 따른 refresh·IDD 전류 가정도 검토해야 한다. DDR4로 변경하면 bank group·bank 수·타이밍·대역폭도 바뀐다. 단지 경고를 없애기 위해 이런 변경을 도입하지 않는다. [S27]

명목 DDR3-1600 x64의 전송률에서 계산한 peak는 **12.8 GB/s**이며, **12.8 GiB/s가 아니다**. M1의 SimpleMemory `12.8GiB/s`와 수치 문자열만 보고 동일한 메모리라고 취급하지 않는다. 이것은 peak 전송률의 산술값이고, 실제 관측 bandwidth는 접근 패턴·타이밍·컨트롤러 대기 등에 따라 달라진다.

## 7. McPAT·HotSpot 연계에서 이어갈 사항

- **실제 config를 매핑한다.** 코어 수·각 pipeline 폭·ROB/IQ/LSQ·레지스터·기능 유닛·각 cache 크기와 bank 수를 profile의 축약 기호만으로 복원하지 않는다.
- **CPU·캐시 전력과 DRAM 전력을 구분한다.** DDR3 모델의 VDD·IDD를 CPU 전압·공정으로 옮기지 않는다. 외부 DRAM 칩, 메모리 컨트롤러, NoC가 어디까지 전력 합계와 floorplan에 포함되는지 별도로 정해야 한다.
- **공유 L2를 중복 합산하지 않는다.** 코어당 L1과 전체 공유 L2의 개수를 구분한다. SimplePt2Pt를 하나의 McPAT NoC 항목에 대응시킨다면 그 근사 방법도 설명해야 한다.
- **ROI 전용 값을 사용한다.** 부팅 KVM의 통계, ROI 전후 실행 구간, stats dump 블록을 혼합하지 않는다. KVM→O3 시작 시 cache warmup 상태와 초기 측정 정책도 기록한다.
- **공정·전압·누설·열 경계조건은 미정이다.** 기존 McPAT smoke 예제의 45 nm·2600 MHz나 HotSpot 예제의 온도를 본실험 값으로 복사하지 않는다.

## 8. 검증 범위와 실행 후 확인 항목

이 감사에서 완료한 것은 고정 소스의 파라미터·상속·함수 경로 대조와 계산이다. 원본 소스의 확인용 사본은 작업용 임시 위치에만 보관했으며, 외부 gem5 소스나 사용자 머신은 수정하지 않았다. L1 index 수정은 프로젝트 구성 코드에서 구현하고 실제 생성된 SimObject 값으로 확인해야 한다.

실행 후에는 다음 증거를 확인한다.

- 선택된 O3 core와 그 모든 폭·queue·register·branch predictor·FU 설정.
- L1I/D 각각 `start_index_bit=6`, size·assoc·line size, `send_evictions=True`, prefetch 비활성.
- L2 bank 수 1과 각 bank 2 MiB, replacement 및 프로토콜 지연값.
- 실제 clock domain 참조와 주기. Ruby/L2/network를 근거 없이 1 GHz로 간주하지 않음.
- DDR3 클래스·device/rank 값과 2 GiB 주소범위, 예상 capacity warning의 값.
- KVM→O3 전환, 실제 ROI 시작·종료, 정상 workload 완료와 ROI 통계의 의미.

소스 검토만으로 이 항목들의 실행 검증 상태를 PASS로 표시하지 않는다. 이후 실제 실행 결과가 다르면 원시 config·로그를 기준으로 profile 또는 이 기록을 함께 수정한다.

## 고정 소스 목록

모든 gem5 링크는 동일한 commit을 가리킨다. 본문의 행 번호는 이 commit의 파일 기준이다.

- **S1**: [BaseO3CPU.py — O3 기본 파라미터](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/cpu/o3/BaseO3CPU.py)
- **S2**: [X86CPU.py — CC·TSO·X86 FU pool 재정의](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/arch/x86/X86CPU.py)
- **S3**: [FuncUnitConfig.py — 기능 유닛 수와 지연](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/cpu/o3/FuncUnitConfig.py)
- **S4**: [MESI L1Cache — index 입력·clock·eviction·prefetch](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/cachehierarchies/ruby/caches/mesi_two_level/l1_cache.py)
- **S5**: [RubyCache.py — replacement·배열 지연·resourceStalls](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/structures/RubyCache.py)
- **S6**: [CacheMemory.cc — 생성자·init·set index·resource 검사](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/structures/CacheMemory.cc)
- **S7**: [Address.cc — bitSelect](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/common/Address.cc)
- **S8**: [bitfield.hh — bits의 shift 구현](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/base/bitfield.hh)
- **S9**: [MESI L2Cache — bank index 계산](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/cachehierarchies/ruby/caches/mesi_two_level/l2_cache.py)
- **S10**: [BaseCPUCore — requires_send_evicts](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/processors/base_cpu_core.py)
- **S11**: [MESITwoLevelCacheHierarchy — L1/L2·network 생성](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/cachehierarchies/ruby/mesi_two_level_cache_hierarchy.py)
- **S12**: [MESI_Two_Level L1 SLICC — 프로토콜 지연](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/protocol/MESI_Two_Level-L1cache.sm)
- **S13**: [MESI_Two_Level L2 SLICC — 프로토콜 지연](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/protocol/MESI_Two_Level-L2cache.sm)
- **S14**: [Controller.py — mandatory queue 등 기본값](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/slicc_interface/Controller.py)
- **S15**: [Sequencer.cc — mandatory queue에 요청 enqueue](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/system/Sequencer.cc)
- **S16**: [SimplePt2Pt — topology 생성](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/cachehierarchies/ruby/topologies/simple_pt2pt.py)
- **S17**: [BasicLink.py — link latency·bandwidth factor](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/network/BasicLink.py)
- **S18**: [BasicRouter.py — router latency](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/network/BasicRouter.py)
- **S19**: [SimpleNetwork.py — buffer·routing latency](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/network/simple/SimpleNetwork.py)
- **S20**: [AbstractBoard — 보드 clock 생성](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/boards/abstract_board.py)
- **S21**: [ClockedObject — Parent.clk_domain 기본값](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/sim/ClockedObject.py)
- **S22**: [proxy.py — 조상 검색과 unproxy](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/m5/proxy.py)
- **S23**: [RubySystem.py — ClockedObject 상속](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/system/RubySystem.py)
- **S24**: [ticks.py — 시간의 정수 tick 반올림](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/m5/ticks.py)
- **S25**: [DDR3 interface — 원본 소자·타이밍·전류](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/memory/dram_interfaces/ddr3.py)
- **S26**: [dram_interface.cc — 용량 경고·rowsPerBank 계산](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/dram_interface.cc)
- **S27**: [DDR4 interface — 원본 16 GiB 구성](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/memory/dram_interfaces/ddr4.py)
- **S28**: [types.hh — Addr는 uint64_t](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/base/types.hh)
- **S29**: [AbstractController.hh — mandatoryQueueLatency 설명·반환](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/slicc_interface/AbstractController.hh)
- **S30**: [MemInterface.py — 주소 매핑](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/MemInterface.py)
- **S31**: [DRAMInterface.py — page policy](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/DRAMInterface.py)
- **S32**: [MemCtrl.py — scheduling](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/MemCtrl.py)

[S1]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/cpu/o3/BaseO3CPU.py
[S2]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/arch/x86/X86CPU.py
[S3]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/cpu/o3/FuncUnitConfig.py
[S4]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/cachehierarchies/ruby/caches/mesi_two_level/l1_cache.py
[S5]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/structures/RubyCache.py
[S6]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/structures/CacheMemory.cc
[S7]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/common/Address.cc
[S8]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/base/bitfield.hh
[S9]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/cachehierarchies/ruby/caches/mesi_two_level/l2_cache.py
[S10]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/processors/base_cpu_core.py
[S11]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/cachehierarchies/ruby/mesi_two_level_cache_hierarchy.py
[S12]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/protocol/MESI_Two_Level-L1cache.sm
[S13]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/protocol/MESI_Two_Level-L2cache.sm
[S14]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/slicc_interface/Controller.py
[S15]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/system/Sequencer.cc
[S16]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/cachehierarchies/ruby/topologies/simple_pt2pt.py
[S17]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/network/BasicLink.py
[S18]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/network/BasicRouter.py
[S19]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/network/simple/SimpleNetwork.py
[S20]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/boards/abstract_board.py
[S21]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/sim/ClockedObject.py
[S22]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/m5/proxy.py
[S23]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/system/RubySystem.py
[S24]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/m5/ticks.py
[S25]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/memory/dram_interfaces/ddr3.py
[S26]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/dram_interface.cc
[S27]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/gem5/components/memory/dram_interfaces/ddr4.py
[S28]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/base/types.hh
[S29]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/slicc_interface/AbstractController.hh
[S30]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/MemInterface.py
[S31]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/DRAMInterface.py
[S32]: https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/MemCtrl.py
