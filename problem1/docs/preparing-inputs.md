# 게스트 커널과 PARSEC 디스크 이미지

gem5는 게스트 Linux 커널과 PARSEC 3.0이 설치된 디스크 이미지를 별도 파일로 읽습니다. 아래 명령은 저장소 최상위에서 실행합니다. 전체 도구 설치 순서는 [README](../../README.md)에 있습니다.

| 입력 | 로컬 파일 | 전송 크기 | 준비된 파일 크기 |
| --- | --- | ---: | ---: |
| x86 Linux 4.19.83 커널 | `problem1/external/resources/vmlinux-4.19.83` | 24,487,616 B | 24,487,616 B |
| PARSEC가 설치된 Ubuntu 18.04 디스크 | `problem1/external/resources/parsec.img` | 8,084,838,113 B (gzip) | 25,769,803,776 B (24 GiB) |

## 다운로드와 검증

```bash
python3 problem1/scripts/prepare_parsec_resources.py --download \
  --output problem1/external/resources/acquisition.lock.json
```

준비 도구는 공식 배포 파일을 내려받고 디스크 압축을 해제한 뒤 최종 파일의 MD5를 배포 목록과 대조합니다. 이 컴퓨터에서 읽은 크기와 SHA-256은 `acquisition.lock.json`에 저장합니다. 기준 실험에서 기록한 두 파일의 SHA-256과 경로는 저장소의 별도 기록에서 비교할 수 있습니다. [다운로드 목록](../configs/benchmark-resources.json) · [기준 검증 기록](../resources.lock.json)

다운로드가 중단되면 같은 명령을 다시 실행합니다. 이미 완료한 파일을 검사하고 남은 전송은 부분 파일에서 재개합니다. 압축 파일도 보관하므로 디스크 입력과 커널에 약 32 GiB가 필요합니다. 다운로드 계획만 확인하려면 같은 명령에서 `--download`를 생략합니다.

기준 실험의 입력은 gem5 공식 자원 목록 버전 22.1에 기록된 파일입니다. 이 숫자는 자원 목록 버전이며 실행에 사용한 gem5는 24.1.0.3입니다. 커널 부팅과 게스트 프로그램의 설치 상태는 필요할 때 별도 검사할 수 있습니다. [게스트 부팅 점검](boot-inventory.md)
