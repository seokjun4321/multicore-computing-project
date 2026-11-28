# 게스트 부팅과 벤치마크 설치 점검

커널이나 이미지 설치 문제를 찾을 때 사용하는 선택적 진단입니다. 게스트 Linux를 부팅해 PARSEC 설치, 네 벤치마크의 실행 파일과 `simsmall` 입력, 측정 구간을 표시하는 훅의 정적 흔적을 확인합니다. 일반적인 첫 실험은 [README](../../README.md)의 단일 구성 명령으로 바로 실행할 수 있습니다.

## 실행

도구와 입력 설치를 끝낸 뒤 저장소 최상위에서 실행합니다. 첫 명령은 설정을 출력하고 두 번째 명령은 부팅합니다.

```bash
python3 problem1/scripts/run_boot_inventory.py
python3 problem1/scripts/run_boot_inventory.py --run
```

실행기는 `problem1/results/boot-inventory-…/` 아래에 시도별 폴더를 만들고 실제 경로를 터미널에 표시합니다. 기본 제한은 호스트 경과 시간 900초입니다. 필요하면 `--timeout-seconds`로 늘릴 수 있습니다. 부팅 중 디스크 쓰기에는 별도 복사 계층을 사용해 다운로드한 원본 이미지를 보존합니다.

## 판정과 점검 파일

`inventory-summary.json`의 `status`가 `PASS`이면 게스트 필수 점검, 요청한 하드웨어 구성, gem5 정상 종료 검사를 통과한 것입니다. 실패하면 같은 폴더의 `gem5.log`, 직렬 콘솔 `*.device`, `inventory-exit.json`을 함께 확인합니다. `config.json`과 `config.ini`는 gem5가 실제 생성한 구성을 담습니다.

진단 구성은 KVM 가상 코어 1개, 3 GHz 보드 클록, 2 GiB 단순 메모리, 코어 전용 32 KiB 명령어·데이터 캐시와 256 KiB 2차 캐시를 사용합니다. 이때의 통계는 부팅 진단에만 사용합니다. 성능 분석용 공유 캐시는 2 MiB이며, 벤치마크 실행 중에 관찰한 이벤트로 측정 구간을 검증합니다. [진단 설정](../configs/boot-inventory.json) · [성능 측정 절차](benchmark-execution.md)
