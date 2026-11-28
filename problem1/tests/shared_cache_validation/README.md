# 공유 2차 캐시 타이밍 검사

이 검사는 같은 gem5 실행 파일에서 공유 2차 캐시의 직접 적중 응답 지연을 2사이클과 10사이클로 설정해 비교한다. 고정된 64 KiB 작업 집합은 32 KiB의 1차 데이터 캐시보다 크고 2 MiB의 2차 캐시에 들어간다. 별도의 짧은 작업을 사용하므로 기본 벤치마크 실행과 독립적으로 검사할 수 있다. [설치와 빌드](../../../README.md) · [모델 범위](../../docs/shared-cache-timing.md)

## 실행

저장소 최상위에서 빌드를 검증한 후 실행한다. 기본 검사는 1코어 비교와 4코어 단일 뱅크 부하 검사를 수행한다. 1코어 비교만 실행하려면 마지막 명령에 `--skip-pressure`를 추가한다.

```bash
(cd problem1/tests/shared_cache_validation && sha256sum -c SHA256SUMS)
python3 problem1/scripts/build_shared_cache_model.py --verify
python3 problem1/tests/shared_cache_validation/run_cache_timing_probe.py
```

매번 `problem1/results/cache-timing-runtime-*/`에 새 폴더를 생성한다. `validation_report.json`에서 체크섬, 실제 2차 캐시 적중 수, 데이터 배열 읽기 수와 두 구성의 시뮬레이션 시간을 확인한다. `TIMING_SENSITIVITY_PASS`는 동일 작업의 결과가 일치하면서 10사이클 설정에서 실행 시간이 증가했다는 판정이다. 4코어 부하에서 정체가 관측됐는지는 별도 필드로 기록한다.

## 응답 큐 타이밍 추적

```bash
python3 problem1/tests/shared_cache_validation/trace_cache_hit_timing.py --self-test
python3 problem1/tests/shared_cache_validation/trace_cache_hit_timing.py
```

첫 명령은 로그 판독기만 검사한다. 두 번째 명령은 gem5 디버그 출력에서 직접 적중 요청과 응답 큐의 준비 시점을 대조한 후 `problem1/results/cache-hit-queue-trace-*/`에 결과를 쓴다. 이 검사가 관찰하는 값은 컨트롤러 큐의 지연이다. 실제 칩에서의 종단 간 메모리 지연에는 네트워크 전송과 경합 등 다른 요인도 포함된다.
