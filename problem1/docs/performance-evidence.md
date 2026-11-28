# 성능 통계와 온칩 네트워크 카운터 검증

gem5는 부팅과 초기화부터 프로그램 종료까지 여러 번 통계를 출력합니다. 성능·전력 계산에는 프로그램이 표시한 전체 측정 구간(ROI)의 통계 블록 하나를 사용합니다. 검증기는 종료 tick과 경과 tick이 시작·종료 이벤트와 동시에 일치하는 블록을 선택합니다. 새 실행의 `gem5/stats.txt`, `gem5/roi_stats.txt`, `gem5/gem5-summary.json`에서 전체 기록과 선정된 구간을 대조할 수 있습니다. [성능 측정 코드](../scripts/gem5_measurement_contract.py) · [원시 증거 감사 코드](../scripts/audit_gem5_evidence.py)

| 지표 | 계산과 확인 |
| --- | --- |
| 실행 시간 | `(WORKEND tick − WORKBEGIN tick) / simFreq`. 기준 구성은 초당 10¹² ticks입니다. |
| 코어별 처리량 | 코어가 커밋한 아키텍처 명령어 수를 해당 코어의 `numCycles`로 나눕니다. 여러 코어의 집계 IPC는 명령어 수의 합을 코어 사이클 수의 합으로 나눕니다. |
| 전력 계산의 시간 기준 | 측정 구간의 경과 시간을 모든 코어에 공통 적용합니다. 코어가 일시 정지한 시간도 경과 시간에 포함되며, McPAT의 정수 MHz 표현은 이 시간을 보존하도록 환산합니다. |
| 캐시·메모리 | 캐시 수요 요청과 미스, 컨트롤러의 수락 요청, DRAM이 발행한 버스트는 서로 다른 경계에서 집계합니다. 측정 경계에 남은 진행 중 요청도 고려합니다. |

## 네트워크 카운터 초기화

고정 버전의 SimpleNetwork에서 스위치가 통계를 초기화할 때 하위 전달 장치의 합계 카운터가 남을 수 있습니다. 프로젝트 패치는 초기화가 하위 장치까지 전달되도록 합니다. `WORKBEGIN`에서 시뮬레이션 시간을 진행하지 않고 초기화 직전과 직후 통계를 출력합니다. 동일 tick의 중복 출력을 생략하는 gem5의 캐시를 이 두 번째 출력에 한해 갱신합니다. [초기화 패치](../patches/gem5-simple-network-stats-reset.patch) · [실행 중 검증](../scripts/gem5_stats_reset.py)

검증기는 초기화 전에 실제 통신이 있었는지, 직후의 장치별 메시지 수·메시지 바이트·데이터 바이트가 0인지, 구간 종료 시 전달 장치의 합이 네트워크 총계와 일치하는지 확인합니다. 이 검사를 통과한 메시지 수를 McPAT의 전송 단위로 바꾸는 과정에는 메시지 크기와 모델 전송 단위 폭에 대한 별도 가정이 적용됩니다. [전력 변환 모델](power-model.md)

## 확인 방법

README의 첫 조합을 실행한 뒤 다음 명령을 실행합니다. 완료된 조합에 대해 원시 통계, 전력 입력, 온도 출력과 요약을 대조합니다. 한 조합만 실행했다면 전체 상태는 `INCOMPLETE`이며 검증한 조합 수는 `1/20`입니다. 저장소에 배포한 기존 실험의 검증 기록은 `PASS`, `20/20`입니다. [기존 전체 검증 기록](../report/results/audit.json)

```bash
python3 problem1/scripts/verify_experiments.py --results-dir problem1/results/reproduced
```

단일 코어의 초기 개발 과정에서 작성한 CPU 계수 검토에는 직접 측정값·유도값·근사 항목의 출처를 기록했습니다. 보고서의 결과를 비교할 때는 최종 공유 캐시 설정으로 실행한 결과표를 사용합니다. [초기 CPU 매핑 검토](evidence/single-core-cpu-mapping-audit.json) · [최종 결과표](../report/results/summary.csv)
