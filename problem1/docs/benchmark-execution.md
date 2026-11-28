# 벤치마크 실행과 성능 측정

네 벤치마크 모두 PARSEC 3.0의 `simsmall` 입력으로 실행합니다. 조합마다 워커 수를 시뮬레이션 코어 수와 일치시킵니다. `blackscholes`, `canneal`, `freqmine`은 이미지에 설치된 입력을 사용하고 `streamcluster`는 공식 실행 인자에 따라 점을 생성합니다. [실험 조합](../configs/experiments.json) · [게스트 실행 코드](../scripts/run_guest_benchmark.sh)

| 순서 | 동작 | 측정 범위 |
| --- | --- | --- |
| 부팅과 입력 준비 | KVM으로 Linux를 부팅하고 실행 파일, 입력, 라이브러리와 공식 실행 인자를 확인합니다. | 구간 시작 전 |
| CPU 전환과 초기화 | 게스트의 첫 종료 이벤트에서 비순차 실행 코어로 전환하고 프로그램 초기화를 진행합니다. 이때 형성된 캐시·분기예측 상태를 유지합니다. | 구간 시작 전 |
| 계산 시작 | 프로그램의 `WORKBEGIN`에서 통계를 초기화하고 직전·직후의 네트워크 카운터를 기록합니다. | 측정 시작 |
| 계산 종료 | `WORKEND`에서 전체 구간의 통계를 기록합니다. | 측정 종료 |
| 프로그램 종료 | 실제 종료 코드, 게스트 점검과 출력을 확인합니다. | 구간 종료 후 |

호스트는 구간 시작과 종료가 각각 한 번 발생했는지, 비순차 실행 코어가 활성 상태였는지, 저장한 통계가 해당 이벤트의 tick과 일치하는지 확인합니다. 게스트는 프로그램을 직접 호출해 종료 코드를 보존하고 직렬 콘솔의 `WORKLOAD_GUEST_STATUS`에 점검 결과를 기록합니다. `blackscholes`는 출력 가격 개수와 유한한 수치 형식도 검사합니다. 다른 워크로드에서는 유효한 구간, 종료 코드, 비어 있지 않은 출력을 확인합니다.

## 한 조합의 성능 통계 확인

설치 후 다음 명령은 해당 조합의 gem5 단계까지 실행합니다. 성능·전력·온도를 모두 계산하려면 같은 명령에서 `--stop-after gem5`를 생략합니다. 이미 검증된 단계는 같은 결과 폴더에서 재사용합니다.

```bash
python3 problem1/scripts/run_experiments.py --run --case blackscholes_1core_width4 \
  --stop-after gem5 --results-dir problem1/results/reproduced
```

터미널에 표시된 시도 폴더의 `gem5/`를 엽니다. `gem5-summary.json`에는 판정과 측정값, `host_run.json`과 `inputs/`에는 실행 명령과 입력 이력, `config.json`에는 생성된 장치와 파라미터가 있습니다. `stats.txt`는 전체 통계이며 `roi_stats.txt`는 측정 구간만 추출한 통계입니다. [성능 통계 검증](performance-evidence.md) · [기준 실험 결과](../report/results/summary.csv)
