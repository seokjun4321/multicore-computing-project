# 공유 2차 캐시의 직접 적중 지연과 처리 간격

실험의 공유 2차 캐시는 2 MiB, 16-way, 단일 데이터 뱅크입니다. 직접 적중 시 응답을 준비하는 지연과 새 데이터 배열 요청을 시작할 수 있는 최소 간격을 별도 값으로 설정합니다. 이 구성을 네 벤치마크의 20개 비교 조합에 적용했습니다. [워크로드 프로필](../configs/workload-shared-cache.json) · [전체 검증 기록](../report/results/audit.json)

| 모델 항목 | 설정 | 성능 모델에서의 의미 |
| --- | ---: | --- |
| 직접 적중 응답 지연 | 10사이클 | 해당 MESI 전이에서 출력 데이터 응답이 준비되기까지의 지연입니다. 왕복 네트워크와 1차 캐시 처리는 별도로 발생합니다. |
| 데이터 배열 요청 간격 | 1사이클 | 뱅크 자원 충돌 검사를 활성화해 한 사이클에 지정한 읽기·쓰기 중 하나를 시작하게 합니다. |
| 대상 전이 | 읽기 5개, 쓰기 6개 | 직접 적중 데이터 읽기와 채움·되쓰기 관련 전이에 공유 데이터 뱅크 사용을 표시합니다. |
| 채움 시 전달 | 입력 데이터에서 직접 전달 | 응답 전달과 뱅크 쓰기 시작이 겹칠 수 있는 우회 경로를 가정합니다. |

원본 gem5 `BankedArray`의 `dataAccessLatency`는 자원 예약 시 뱅크 점유 시간에도 쓰입니다. 이 필드를 1사이클로 두고 프로토콜에 별도의 응답 지연 필드를 추가했습니다. 물리 SRAM의 내부 파이프라인·배선·소자 수준 지연은 이 구성의 검증 범위를 벗어납니다. McPAT에서도 2차 캐시의 처리 간격 목표는 1사이클, 접근 지연 목표는 10사이클로 설정합니다. [MESI 패치](../patches/gem5-mesi-l2-pipelined-hit.patch) · [전력 모델 설정](../configs/mcpat-shared-cache.json)

## 빌드와 확인

저장소 최상위에서 README의 네트워크 통계 패치 빌드를 마친 뒤 실행합니다.

```bash
python3 problem1/scripts/build_shared_cache_model.py --apply-and-build --jobs 2
python3 problem1/scripts/build_shared_cache_model.py --verify
```

빌드 도구는 고정 gem5 커밋, 네트워크 통계 패치, 공유 캐시 소스와 생성된 실행 파일의 해시를 확인합니다. 실제 벤치마크 실행에서는 생성된 `gem5/config.json`에 단일 뱅크, 자원 충돌 검사, 요청 시작 간격과 직접 적중 지연이 반영됐는지 다시 확인합니다. 별도 타이밍 진단은 같은 접근 패턴에서 지연 설정을 바꿨을 때의 측정치와 단일 뱅크 요청 간격을 검사합니다. [타이밍 진단 안내](../tests/shared_cache_validation/README.md) · [측정 설정 검증 코드](../scripts/gem5_measurement_contract.py)
