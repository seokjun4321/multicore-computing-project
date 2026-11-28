# M3 첫 McPAT 연결 검증 기록

2026-11-19, **제작·검증 환경에서 실제로 실행한 McPAT 결과**다. 입력 gem5 ROI는 사용자가 WSL에서 실행해 전달한 `m2-blackscholes-c1w4-409eux8o`다. 사용자의 PC에서 이번 McPAT 실행까지 완료한 것으로 기록하지 않는다.

## 결과와 범위

- `M3_MCPAT_PIPELINE=PASS`, native 종료 코드 0, 호스트 실행 38.129244643001584초.
- Runtime Dynamic 23.0008 W + ungated static 20.3156 W = **43.3164 W**.
- ROI 0.029799544293초에 대한 모델 에너지 1.2908089804133052 J.
- 10개 원시 증거 감사, 7개 출력 합계 검사 PASS. CPU 6 + uncore 9 + 출력 parser 7 = 22개 테스트 PASS.
- **L2 latency 목표 미달 경고 1개가 남아 있다.** 실제 칩 보정·회로 타이밍 정합·HotSpot·전체 행·20조합 검증은 완료되지 않았다.

`m3_summary.json`의 PASS는 변환과 실행·합계 검사의 성공이다. 이 수치는 선언한 회로 근사의 예비 전력 추정이며 최종 보고서 실험값으로 확정하지 않는다. 배포 코드와 실행에 저장된 13개 입력 해시가 일치함도 확인했다.

## 파일

| 파일 | 의미 |
| --- | --- |
| `input.xml` | 실제 검증한 native 입력 |
| `mcpat.txt`, `mcpat.stderr.txt` | 원문 stdout, stderr; stderr는 빈 파일 |
| `mapping.json` | 모든 직접값·계산값·대리지표·제외 범위의 출처 |
| `m3_summary.json` | 중복 없이 계산한 전체 모델 전력, component 계층, 출력 검증 |
| `run_manifest.json` | 실제 명령, 입력·코드·소스·바이너리 SHA-256; 경로는 제작 환경 경로 |
| `validation.json` | 원시 입력 해시, 빌드·실행·테스트·archive 검증 영수증 |
| `l2-timing-diagnostic.json`, `l2-timing-trace.txt` | 별도 진단 실행에서 얻은 선택 L2 SRAM의 실제 계산 timing |
| `l2-timing-instrumentation.patch` | 진단용 출력 추가만 기록; 사용자 소스에 적용할 패치가 아님 |
| `SHA256SUMS` | 이 디렉터리 자료의 바이트 보존 확인 |

모델 설정 원본은 `../../configs/m3-mcpat-model.json`, 실행 지침과 가정 표는 [M3_MCPAT_PILOT.md](../../docs/M3_MCPAT_PILOT.md)에 있다.

## L2 진단의 해석

선택된 L2 array의 access time은 3.237513910681095 ns, cycle time은 0.15287275804018194 ns다. 요청한 latency는 0.333000333 ns였으며 access time은 3003 MHz 기준 약 9.722254 cycles다. 올림한 10 cycles는 **그 선택 조직의 접근 시간**이며 모든 가능한 cache 설계의 최소값이 아니다.

진단은 별도 소스 사본에 출력만 추가해 수행했다. 입력 XML을 바꾸지 않았고, 진단 stdout은 원본 `mcpat.txt`와 SHA-256까지 같다. 진단 패치를 production McPAT이나 gem5에 적용하지 않았다. gem5 L2의 `resourceStalls=false`, request/response latency 2 cycles, network/queue 처리까지 고려해 성능 모델과 물리 timing 예산을 별도 검토해야 한다.

## 재현

저장소에서 기존 GCC 호환성 패치를 적용한 McPAT 소스·실행 파일과 검증된 M2 결과 폴더가 있을 때:

```bash
python3 problem1/scripts/run_m3_mcpat.py --run \
  --evidence-dir problem1/results/m2-blackscholes-c1w4-409eux8o
```

새 결과 폴더에 `m3-mcpat-evidence.zip`도 생성된다. 이 폴더의 참조 결과를 새 실행 결과로 덮어쓰지 않는다. 현재 reference의 컴파일러·native word size는 `validation.json`을 확인한다. 다른 호스트의 시간·바이너리 해시는 달라질 수 있다. 같은 XML을 만들었는지와 power/accounting 결과·경고를 먼저 대조한다.
