# M3 입력 감사와 SimpleNetwork 통계 초기화 수정

기준일: **2026-11-19, 한국 시간**. 대상은 사용자 WSL의 첫 실행
`m2-blackscholes-c1w4-zr663fqw`다. 원시 자료는 사용자가 전달한
`m2-blackscholes-c1w4-evidence.zip`에서 읽었다.

**결론:** 첫 O3 성능 파일럿과 원시 증거의 일관성은 PASS다.
그러나 고정 gem5의 SimpleNetwork 통계 reset 누락 때문에 기존 network
집계는 ROI 전 활동을 포함한다. 이 값으로 NoC 전력을 계산하지 않는다.
최소 수정과 새 실행 검사를 준비했고, **사용자 WSL의 수정 후 빌드·실행은 아직 대기 중**이다.
McPAT XML·전력·HotSpot 온도는 아직 생성하지 않았다.

## 1. 실제 증거 확인

| 항목 | 원시 파일 확인값 |
| --- | --- |
| 입력 ZIP SHA-256 | `e13ecdd578f004d5c3060923cc337d521af57cf301447021a2fe8c77393b7119` |
| ROI stats SHA-256 | `edf2ab0bfb4f823ddb346d0f4bcc34ac1641b3848346c062b05c1bdc49b6606f` |
| ROI 시간 | **0.029798173998 s** |
| O3 architectural instructions | **136,086,959** |
| O3 retired operations | **251,362,582** |
| O3 numCycles | **89,386,673** |
| architectural IPC | **1.5224524465744462** |
| operations/cycle | **2.812081192461431** |
| 호스트 전체 시간 | **988.6903520650085 s = 16분 28.690초** |
| 최종 sampled peak gem5 RSS | **1,328,185,344 B = 1266.65625 MiB** |
| config JSON/INI | 동일한 489개 객체, 4,129개 직접 대응 필드 일치 |
| 보존 입력 | 7개 모두 host_run 기록 및 당시 전달 코드의 SHA-256과 일치 |
| 게스트 검사 | 필수 18개 모두 PASS, 실제 benchmark rc 0 |

RSS는 gem5 프로세스의 샘플 최대값으로, WSL 전체나 보장된 실제 최대값이 아니다.
이전 콘솔 heartbeat 961초/1200.4 MiB는 최종 값이 아니었다.

이벤트는 `EXIT → WORKBEGIN → WORKEND → EXIT` 순서이고 실제 active CPU는
`board.processor.switch.core` / `BaseO3CPU` / Python `X86O3CPU`, memory mode는
`timing`이다. config의 `switched_out=true`와 `atomic_noncaching`은 초기 부팅
구성값이므로 런타임 상태와 혼동하지 않는다.

기존 stats.txt는 dump 2개이며 첫 번째만 ROI다. 두 번째의 0.050461246242초는
ROI 이후 처리를 포함한다. roi_stats.txt는 첫 블록과 byte 단위로 일치한다.

검사기는 업로드한 Python/shell 파일을 실행하지 않고 데이터로 해시한다.
원시 증거가 변조되지 않았다는 절대적 보증이나 실물 CPU 검증으로 확대하지 않는다.
커널·디스크·gem5 binary·benchmark binary·가격 파일 자체는 ZIP에 없어서 다시
해시하거나 기준 가격과 수치 비교한 것은 아니다.

### 시간 분모에서 발견한 차이

```text
ROI ticks / clock period = 29,798,173,998 / 333 = 89,484,006 cycles
89,484,006 = numCycles 89,386,673 + quiesceCycles 97,333
```

idleCycles 149,482는 numCycles 안에 이미 포함된다. 다시 더하지 않는다.
전력/에너지의 분모는 전체 ROI 시간으로 유지한다. 많은 power_state residency
필드는 ROI 차이 대신 절대 finalTick을 담고 있어 이 분모로 사용하지 않는다.

요청 클록은 3 GHz이지만 실제 주기는 333 ps, 주파수는
3003.003003… MHz다. pinned McPAT는 clock 필드를 정수 MHz로 파싱하므로
표현·시간 정규화 정책을 명시해야 한다. 아직 McPAT 클록을 입력하지 않았다.

## 2. 네트워크 카운터가 잘못된 구간을 포함하는 이유

고정 commit `b9da2bfe1e21f6efa2730edd4e80e58c5d965458`의 reset 경로는 다음과 같다.

1. `m5.stats.reset()`이 root 통계 reset을 호출한다.
2. `Group::resetStats()`가 하위 통계 그룹으로 재귀한다.
3. `Switch::resetStats()`는 `perfectSwitch.clearStats()`만 호출한다.
4. 부모 reset을 호출하지 않아 Switch 아래 throttle/port-buffer 통계가 남는다.
5. 전체 network 집계는 throttle의 합이므로 같은 구간 오류를 이어받는다.

기존 network forwarding count **2,719,352**, bytes **68,443,456**은 진단용으로만
보존한다. 수치가 양수이고 내부 합계가 맞아도 ROI만의 활동이라는 증거는 아니다.
기존 파일에 시작 누적 baseline이 없어서 정확한 ROI 값을 사후에 빼낼 수 없다.
다른 계측 지점의 internal-link buffer 수치로 대체하거나 비율로 보정하지 않는다.

최소 소스 수정은 한 줄이다.

```diff
 void Switch::resetStats()
 {
+    BasicRouter::resetStats();
     perfectSwitch.clearStats();
 }
```

패치: [`gem5-simple-network-stats-reset.patch`](../patches/gem5-simple-network-stats-reset.patch).
원본 SHA-256은 `d330d0c029c9fff526ac2c94be8a543cac29e8fd72af780fbba5725acf03cd6c`,
수정본은 `40beeecaf0c10fe38e2d881a3a8916084f2bfbacf9d6495c7d475c5999d2accd`다.
별도 원본 fixture에서 apply/reverse 검사와 원본 복원은 통과했다.
사용자 binary가 수정됐다는 증거는 후속 빌드에서 새로 생성한다.

### 수정의 범위

코어 수, fetch/issue/commit 폭, 캐시 크기·연관도·지연, DRAM, 클록, 입력,
worker 수를 변경하지 않는다. `m2-o3-pilot.json`은 이전 실행과 byte 동일하다.
이번 변경은 통계 reset과 증거 수집이다. 서로 다른 실행에서 IPC와 network
카운터를 섞지 않고, 새 실행의 성능·활동 통계를 한 묶음으로 사용한다.

## 3. 새 실행에서 수정 효과를 직접 검증하는 방법

WORKBEGIN에서 다음을 수행한다. 이 사이에 시뮬레이션을 진행하지 않는다.

1. reset 직전 통계를 dump한다.
2. 기존과 같이 통계를 한 번 reset한다.
3. 같은 tick에서 reset 직후 통계를 dump한다.
4. 전체 ROI를 실행하고 WORKEND에서 dump한다.
5. 실제 프로그램 종료와 출력 검사를 완료한다.

**고정 버전의 dump 캐시 처리:** v24.1은 같은 tick의 두 번째 전역 dump를
생략하고, reset도 `lastDump`를 초기화하지 않는다. 따라서 reset 직후에만
`m5.stats.lastDump=-1`로 dump 캐시를 무효화하여 새로 prepare/dump한다.
이 값은 이벤트 tick이나 CPU 주파수가 아니다. 버전 전용 계측이며 전후 tick
동일성을 검사한다. 단순히 `dump(); reset(); dump()`만 호출하면 probe가 생기지 않는다.

호스트 검사는 5개 외부 링크와 20개 directed 내부 링크에 대응하는 25개 throttle의
`total_msg_count`, `total_msg_bytes`, `total_data_msg_bytes`가 모두 reset 직후 0인지
확인한다. 세 scalar는 원본 소스에서 nozero가 아니므로 누락은 오류다.
전체 network Formula만 source의 nozero 규칙에 따라 0 생략을 허용한다.

또한 reset 전 실제 트래픽이 양수였는지, ROI 종료의 network 합계와 throttle 합계,
control/data bytes 관계를 대조한다. 평균값의 0/0 NaN은 이 검사에서 사용하지 않는다.
ROI stats는 dump 순번으로 고르지 않고 종료 tick·elapsed ticks로 식별한다.
새 실행에서는 일반적으로 probe 2개 + ROI + 최종의 4개 dump가 생긴다.

정상 완료에 필요한 추가 출력:

```text
GEM5_STATS_RESET_BUILD=PASS
M2_NETWORK_RESET=PASS
M2_O3_ROI=PASS
```

build PASS는 컴파일·링크 및 hash 기록이고, network PASS는 실제 reset 검증이다.
두 검증 모두 필요하다. 이후에도 McPAT NoC 모델의 flit·router·wire 대응은 별도다.

## 4. 사용자 WSL 실행

먼저 이번 프로젝트 패치를 적용한 뒤 다음 순서로 실행한다.

```bash
cd ~/multicore-computing-project
python3 problem1/scripts/gem5_stats_reset.py --apply-and-build --jobs 2
```

`--jobs 2`는 호스트 빌드 병렬도이며 시뮬레이션 코어 수가 아니다.
기존 build 디렉터리를 이용한다. 새 clone, clean build, 이미지 재다운로드는 하지 않는다.
빌드 시간은 재링크와 호스트 상태에 따라 달라지므로 보장하지 않는다.

build PASS 이후:

```bash
python3 problem1/scripts/run_m2_pilot.py --run
```

한 번에 순서대로 수행하려면 두 명령을 `&&`로 연결한다. 새 고유 결과 폴더를
생성하므로 첫 실행은 보존된다. 재실행 시간은 첫 실행의 약 16분 29초를 참고만 한다.

빌드 provenance는 `external/gem5-stats-reset-build.json`에 저장한다.
실행기는 소스 HEAD·정확한 패치·수정 source hash·binary hash를 확인하고,
이 manifest와 helper·패치도 inputs 스냅샷에 보존한다. 임의의 다른 gem5 tracked
변경이나 오래된 binary/manifest가 있으면 먼저 오류로 알린다.

원시 증거 감사만 재현하려면:

```bash
python3 problem1/scripts/audit_m2_evidence.py \
  --evidence-dir problem1/results/m2-blackscholes-c1w4-zr663fqw \
  --output problem1/results/m2-first-pilot-audit.json
```

이 명령은 gem5를 실행하지 않는다. 출력 파일은 새 경로여야 한다. 기존 파일을 덮어쓰지 않는다.

## 5. 현재 데이터에서 복원할 수 있는 cache demand

| 분류 | Read-class accesses / misses | Store 또는 GETX-class accesses / misses |
| --- | ---: | ---: |
| L1I | 16,346,631 / 6,771 | 해당 demand 분류 없음 |
| L1D | 34,842,840 / 161,647 | 8,240,935 / 28,213 |
| L2 | 168,418 / 1,674 | 28,213 / 712 |

L1D는 E/M.Load hit + NP.Load miss, E/M.Store hit + NP.Store miss로 복원했다.
L2 read-class는 GETS 161,647 + GET_INSTR 6,771이고 GETX는 28,213이다.
각 read/write 합, miss 합, hit 합이 CacheMemory의 m_demand_*와 정확히 맞는다.
top-level Load/Store는 stalled 재시도를 포함하므로 그대로 쓰지 않는다.

이 값은 **프로토콜 요청 분류**다. L1 Store에는 RMW read가 섞이고, L2 GETX는
독점 권한/데이터 요청이므로 물리 배열 write 횟수와 같지 않다. L2 PUTX 189,855건도
demand 합계 밖이며 clean/dirty 분리 없이 모두 write로 더하면 안 된다.
McPAT 자체가 miss/fill/buffer 활동을 유도하므로 더하는 방법에 따라 이중 계산이 생긴다.

지금의 복원식은 이번 1코어·prefetch off 경로에 한정한다. 멀티코어에서 생기는
upgrade·forwarding·coalescing 전이는 별도 검토한다. 없는 통계를 일괄 0으로 채우지 않는다.

메모리 컨트롤러 요청은 read 2,412 / write 3,071, 모두 64B로 확인된다.
실제 DRAM issued burst 2,410 / 3,068과 다르다. DMA·OS와 queue 경계 차이를 포함하므로
L2 miss만으로 memory activity를 대체하지 않는다.

## 6. 실제 McPAT 입력 전에 설명하고 정할 모델 파라미터

**여기부터는 전력 모델의 파라미터 설정 단계다. 아래 항목은 아직 선택·입력하지 않았다.**

| 결정 묶음 | 왜 별도 선택이 필요한가 |
| --- | --- |
| 공정 nm·소자 유형·전압 V·누설 평가 온도 K | 성능 실행은 물리 공정/열 조건을 결정하지 않음. gem5의 기본 1V는 검증된 공정 선택이 아님 |
| 누설·long-channel·power-gating 정책 | 어떤 static power를 합산할지 고정해야 함 |
| 클록·시간·명령어 단위 | McPAT 정수 MHz, quiesce 포함 ROI 시간, x86 micro-op 근사를 함께 정해야 함 |
| IQ·FU·레지스터·pipeline 표현 | gem5 unified IQ 64를 McPAT int/FP 각각 64에 넣으면 용량을 두 배로 표현. 공유 SIMD FU도 ALU/MUL/FPU와 일대일 대응하지 않음 |
| branch/rename/CDB·활동 범위 | 일부 카운터는 합계만 존재하고 모델의 소비 정의가 다름 |
| cache·directory·NoC·MC 포함 범위 | 요청·배열·fill·coherence·flit 활동과 실제 구조를 구분해야 함 |
| floorplan·냉각·주변온도 | HotSpot 단계에서 별도로 설명·입력 |

실제 `numIntInsts=126,635,491`, `numFpInsts=165,090,427`은 독립된 flag에 따른
중복 분류라 합을 전체 명령 수로 사용하지 않는다. SSE도 실제 실행됐으며
`vecAluAccesses=0`을 근거로 SIMD 활동이 없다고 처리하지 않는다.

56개 CPU 매핑의 값·근거·미정 사항은
[`m2-c1w4-cpu-mapping-audit.json`](evidence/m2-c1w4-cpu-mapping-audit.json)에 있다.
직접 값/계산 값/명시적 근사가 필요한 값/미정인 값을 구분했다. 예제 XML의 수치를
채워 넣은 전력 결과를 실험 결과로 게시하지 않는다.

## 7. 검증 범위와 Git 기록

원시 증거 감사, 부정 입력 검사, 네트워크 검증기 모의 probe, source patch의
apply/reverse를 확인했다. 모의 probe는 검증기 로직을 확인한 것이며 수정된 gem5의
실제 실행 증거가 아니다. 새 binary와 runtime probe의 실제 PASS는 사용자 WSL에서 확인한다.

실행 당시 project HEAD는 `bce3a71`이고 M1/M2 변경은 modified/untracked였다.
이는 당시 상태이며 현재 원격 상태를 증명하지 않는다. 이번 문서·코드와 기존 M1/M2
파일을 commit할 때 external 소스·이미지·results는 기존 ignore 정책을 유지한다.

## 근거

- [gem5 Group reset](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/base/stats/group.cc#L86-L95)
- [Switch reset와 집계](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/network/simple/Switch.cc#L138-L176)
- [동일 tick dump 억제·reset](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/python/m5/stats/__init__.py#L387-L445)
- [Throttle 카운터](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/network/simple/Throttle.cc)
- [SimpleNetwork 링크·집계](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/network/simple/SimpleNetwork.cc)
- [MESI L1](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/protocol/MESI_Two_Level-L1cache.sm), [MESI L2](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/protocol/MESI_Two_Level-L2cache.sm)
- [O3 CPU cycles](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/cpu/o3/cpu.cc), [명령 분류](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/cpu/o3/commit.cc)
- [McPAT README](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/README), [core](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/core.cc), [XML parser](https://github.com/HewlettPackard/mcpat/blob/74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c/XML_Parse.cc)
