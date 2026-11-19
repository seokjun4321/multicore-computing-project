# HotSpot 빌드 경고 수정 패치

멀티코어컴퓨팅 Project 1 / 작성일: 2026-11-19 (한국 시간)

## 적용 대상

- 공식 저장소: https://github.com/uvahotspot/HotSpot
- 고정 커밋: `f18831e48cef5d62580585cca0d7fab6c71bc3cc`
- 사용자가 빌드한 환경: Ubuntu 24.04.4 / WSL2 / x86_64 / GCC 13.3.0
- 패치 작성·검증 환경: Debian / x86_64 / GCC 14.2.0, `SUPERLU=0`

사용자의 컴퓨터에 직접 적용한 결과가 아니다. 아래 스크립트를 WSL에서 실행하면 해당 컴퓨터에서 패치 적용, 재빌드, 온도 결과 비교를 수행한다.

## 빠른 적용

Windows의 `C:\Users\seokj\Downloads`에 `hotspot-warning-fix.zip`을 다운로드한 뒤, **Ubuntu WSL 터미널**에서 실행한다.

```bash
cd ~/multicore-computing-project/problem1
python3 -m zipfile -e /mnt/c/Users/seokj/Downloads/hotspot-warning-fix.zip patches
bash patches/hotspot-warning-fix/apply-hotspot-warning-fix.sh "$PWD/external/hotspot"
```

다운로드 위치나 파일명이 다르면 ZIP 경로만 실제 위치에 맞게 바꾼다. 이미 압축을 풀었다면 그 안의 `apply-hotspot-warning-fix.sh`에 HotSpot 소스 경로를 인자로 전달하면 된다.

스크립트는 다음을 순서대로 수행한다.

1. 고정 커밋과 패치 적용 가능 여부를 확인한다. 처음 패치를 적용할 때 대상 파일에 별도의 변경이 있으면 덮어쓰지 않고 중단한다.
2. 기존 실행 파일을 결과 폴더에 보관하고 기본 `example1`의 block steady-state 결과를 저장한다.
3. 동봉한 패치를 적용한다.
4. `make clean` 이후 `make -j1 SUPERLU=0`으로 재빌드한다. 세 경고 종류가 다시 발생하면 빌드가 실패하도록 설정한다.
5. 같은 예제를 다시 실행하고 수정 전후 `.steady` 파일을 바이트 단위로 비교한다.
6. floorplan의 실제 실리콘 블록만 대상으로 최고 온도를 계산하고 요약을 출력한다.

실행 결과는 매번 새 `problem1/results/hotspot-warning-fix-XXXXXXXX/` 폴더에 기록한다. 원본 빌드 로그 `build-hotspot.log`는 유지된다. 최근 결과 폴더 경로는 `problem1/results/hotspot-warning-fix-latest.txt`에 기록한다.

처음 적용할 때의 핵심 성공 조건:

```text
HOTSPOT_BUILD_EXIT=0
HOTSPOT_WARNING_COUNT=0
HOTSPOT_SMOKE_EXIT=0
STEADY_COMPARE=IDENTICAL
```

이미 패치를 적용한 상태에서 다시 실행하면 재빌드와 예제 검사를 수행하며, 원본과의 비교는 `STEADY_COMPARE=SKIPPED_ALREADY_PATCHED`로 표시한다. 이것은 원본 비교를 새로 수행했다는 뜻이 아니다.

## 무엇을 수정했는가

| 구분 | 수정 내용 |
| --- | --- |
| `fgets` 반환값 무시 | 실제 읽기 성공 여부를 검사한다. 정상 EOF는 각 읽기 함수의 목적에 맞춰 루프 종료 또는 필수 행 부족 오류로 처리하고, I/O 오류는 즉시 오류로 종료한다. |
| 문자열 길이 초과 가능성 | 경고가 발생한 이름·경로·오류 메시지 출력에 크기가 제한된 `vsnprintf` 기반 검사를 사용한다. 길이 초과나 포맷 오류는 명시적으로 종료한다. |
| 불완전한 물성·레이어 파일 | 첫 번째 입력 검사에서 끝나지 않은 레코드를 거부하여 잘못 계산된 배열 크기로 다음 읽기를 진행하지 않는다. |
| Microchannel 배열 경계 | 기존 행·열 개수 검사를 배열에 쓰기 전에 수행한다. |

변경 파일은 `flp.c`, `flp_desc.c`, `hotspot.c`, `materials.c`, `microchannel.c`, `temperature_block.c`, `temperature_grid.c`, `util.c`, `util.h`의 9개다. 열 모델 수식과 예제 파라미터는 수정하지 않았다. 기존 CRLF 파일의 줄바꿈도 유지했다.

일반 파일 읽기에서는 정상적으로 읽힌 마지막 행을 개행 유무와 관계없이 처리한다. 단, 전력 trace 헤더와 수치 행에 대한 원래의 명시적 개행 조건은 유지한다. 이번 패치는 보고된 경고 경로를 수정한 것이며, 기존 모든 입력 파서에 대한 전체 안전성 검토를 의미하지 않는다.

## 확인한 결과

원본을 아래 조건으로 빌드하여 사용자가 보낸 것과 같은 경고 36개를 재현했다.

```bash
make -j1 SUPERLU=0 \
  EXTRAFLAGS='-D_FORTIFY_SOURCE=2 -Wformat-overflow=1 -Wunused-result'
```

- 원본: `-Wunused-result` 26개, `-Wformat-overflow` 10개, 빌드 종료 0.
- 수정본: 경고 0개, 오류 0개, 빌드 종료 0.
- 수정본 빌드 옵션: `-D_FORTIFY_SOURCE=2 -Werror=unused-result -Werror=format-overflow -Werror=format-truncation`.
- HotSpot 기본 `example1` block steady-state: 수정 전후 **132행 전체 바이트 동일**.
- 결과 SHA-256: `1a5b1b8a12a4d76d9784b6e862253d70687dd043eb6c7adf79e0aa22ab001b13`.
- floorplan의 실리콘 블록 30개 중 최고: `IntReg_1`, **343.01 K = 69.86 °C**.
- 실행 파일 읽기 경로 확인 11개와 실제 라이브러리 함수 경계값 확인 11개, 총 22개 통과.
- 별도 깨끗한 고정 커밋 사본에서 적용 스크립트의 원본 실행 → 패치 적용 → 재빌드 → 수정본 실행 → 전체 결과 비교를 끝까지 통과. 로그는 `validation/installer.log`.

위 온도는 동봉된 EV6/gcc 예제의 검증값이다. 프로젝트의 gem5/McPAT 결과를 연결한 온도나 PARSEC 실험 결과가 아니다. 사용자 컴퓨터에서는 스크립트의 원본/수정본 직접 비교가 우선 판단 기준이다.

검사 범위는 정상 예제, 정상 EOF, 개행 없는 마지막 입력 행, 누락된 필수 행, 초과 온도 행, 실제 읽기 오류, 불완전한 물성·레이어 레코드, 긴 경로·grid·rim 이름, 긴 미존재 블록 이름 진단, microchannel 행·열 초과다.

## 패치만 수동 적용할 경우

`hotspot-input-validation.patch`를 `problem1/patches/` 등의 경로에 보관하고 다음처럼 적용할 수 있다. 이 방법은 자동 스크립트 대신 선택할 때 사용한다.

```bash
cd ~/multicore-computing-project/problem1/external/hotspot
git apply --check ../../patches/hotspot-warning-fix/hotspot-input-validation.patch
git apply ../../patches/hotspot-warning-fix/hotspot-input-validation.patch
```

그 후 전체 재빌드가 필요하다. 자동 적용 스크립트를 썼다면 위 명령을 추가로 실행할 필요가 없다.

원상복구가 필요할 때에는 같은 패치에 `git apply --reverse --check`가 성공하는지 확인한 후 `git apply --reverse`로 해당 변경만 되돌리고 재빌드한다. `git reset --hard`는 사용하지 않는다.

## 검증 자료와 재실행

`validation/`에 원본/수정본 빌드 로그, 기준 온도 결과, 검사 결과 JSON, 재실행 가능한 C/Python 검사 코드를 포함했다.

패치를 적용하고 빌드한 뒤 추가 검증을 원할 때:

```bash
python3 validation/run_name_network_tests.py /absolute/path/to/hotspot
python3 validation/test_readers.py /absolute/path/to/hotspot \
  /absolute/path/to/results/before.steady /absolute/path/to/test-output
```

두 번째 명령의 기준 파일은 가능하면 자신의 컴퓨터에서 패치 적용 전에 생성한 `before.steady`를 사용한다. 일부 실패 입력에 대한 예상 종료 코드 1은 검사가 성공했다는 뜻이다. 초기 온도 파일 검사는 실제 읽기 경로를 실행하기 위해 transient 출력 옵션도 사용한다.

팀 공유에는 공식 소스 커밋, 이 패치, 적용 스크립트, 확인된 빌드 옵션을 함께 기록한다. 패치 적용으로 `git status`에 위 9개 소스 파일의 수정 표시가 생기는 것은 정상이다.
