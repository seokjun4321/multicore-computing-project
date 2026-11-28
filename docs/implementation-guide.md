# Project 1 구현 안내

이 프로젝트는 PARSEC 프로그램이 같은 작업 구간을 실행하는 동안의 성능, 칩 전력, 정상상태 온도를 비교한다. 새 컴퓨터에서 실행할 때는 최상위 안내서의 순서대로 환경을 준비한다. [설치와 첫 실험](../README.md)

## 한 행이 만들어지는 과정

| 단계 | 구현 | 확인할 근거 |
| --- | --- | --- |
| 실험 선택 | 네 프로그램과 다섯 하드웨어 조합을 읽는다. 명령어 인출·발행·커밋 폭을 함께 바꾸고 작업 스레드 수를 코어 수에 맞춘다. | [실험 목록](../problem1/configs/experiments.json) · [실행 관리자](../problem1/scripts/run_experiments.py) |
| 성능 측정 | Linux 부팅 후 gem5의 비순차 실행 코어로 전환한다. 프로그램의 시작·종료 신호 사이에서만 통계를 수집한다. 멀티코어 구성은 부팅 체크포인트에서 측정용 프로세스로 복원한다. | [시스템 구성](../problem1/configs/configure_workload_simulation.py) · [게스트 실행](../problem1/scripts/run_guest_benchmark.sh) · [측정 검증](../problem1/scripts/audit_gem5_evidence.py) |
| 전력 계산 | 검증된 통계에서 코어, 캐시, 디렉터리, 네트워크와 메모리 컨트롤러 활동을 추출해 McPAT 입력을 만든다. 동적 전력과 누설 전력을 합한 칩 평균 전력을 기록한다. | [전력 모델](../problem1/docs/power-model.md) · [McPAT 변환기](../problem1/scripts/run_mcpat.py) |
| 온도 계산 | McPAT의 면적과 블록별 평균 전력을 HotSpot의 배치도와 전력 입력으로 바꾼다. 고정 냉각 조건에서 실리콘 블록의 최대 정상상태 온도를 구한다. | [온도 모델](../problem1/docs/thermal-model.md) · [HotSpot 변환기](../problem1/scripts/run_hotspot.py) |
| 결과 검증 | 실행 관리자와 별도로 원시 성능 자료, 전력 입력 XML, 열 모델 배치도, 온도 출력을 다시 대조한다. 검증된 행만 표와 도표에 사용한다. | [독립 검증](../problem1/scripts/verify_experiments.py) · [도표 생성](../problem1/scripts/plot_results.py) |

## 파일과 식별자

새 실험에서는 시도마다 `manifest.json`을 만든다. 하위 폴더 `gem5/`, `mcpat/`, `hotspot/`에는 각각 `gem5-summary.json`, `power-summary.json`, `thermal-summary.json`이 생긴다. 실행 관리자가 결과 폴더의 `summary.json`과 `summary.csv`에 각 조합의 상태와 지표를 모은다.

명령행의 `blackscholes_1core_width4`는 Black-Scholes를 1코어, 처리 폭 4로 실행하는 구성이다. 결과표의 고정 행 식별자 `blackscholes_c1_w4`는 발표된 데이터와 새 실행 결과를 연결한다. gem5 소스의 `O3CPU`는 비순차 실행 프로세서의 공식 모델명이며, `m5`는 게스트에서 시뮬레이터에 신호를 보내는 공식 도구다.

## 기존 실험 자료의 호환성

공개한 20개 행의 요약과 검증 기록은 생성 당시 바이트와 SHA-256을 유지한다. 따라서 해당 JSON의 경로, 당시 파일명, 모델 식별자, 게스트 로그에는 예전 단계 표기가 남아 있다. 검증기는 원본과 새 형식을 구별하고 선택된 형식의 파일명, 기록된 해시, 실제 내용을 대조한다. 원본을 읽을 때 파일명을 바꾸면 해시 또는 경로 검사가 실패할 수 있다. 당시 실행 관리자 자체까지 동일하게 재현할 때 사용할 버전도 보관되어 있다. [공개 결과](../problem1/report/results/) · [명칭 변경 전 코드](https://github.com/seokjun4321/multicore-computing-project/tree/d1a450941ac47495ef0abc0ad993818cdc236621)

공유 캐시의 직접 적중 지연을 결정한 배경과 온도 모델의 가정은 각 주제 문서에서 확인할 수 있다. 보고서 수치는 공개 결과표를 기준으로 한다. [공유 캐시 타이밍](../problem1/docs/shared-cache-timing.md) · [보고서 초안](../problem1/report/보고서-초안.md)
