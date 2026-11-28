# gem5 아키텍처 설정과 소스 근거

기준 실험은 gem5 24.1.0.3의 x86 비순차 실행 코어를 사용했습니다. 공통 하드웨어는 공유 캐시 프로필에 정의하며 실행기는 각 조합의 코어 수·워커 수와 인출·발행·커밋 폭을 적용합니다. 원본 프로필의 한 코어와 폭 4는 첫 조합의 값입니다. [공통 프로필](../configs/workload-shared-cache.json) · [실험 행렬](../configs/experiments.json) · [시스템 구성 코드](../configs/configure_workload_simulation.py)

| 항목 | 적용 값과 해석 |
| --- | --- |
| CPU | 코어당 하드웨어 스레드 1개. 인출·발행·커밋 폭은 함께 2, 4, 8 중 하나로 설정합니다. 디코드·리네임·디스패치·쓰기·스쿼시 폭은 8입니다. |
| 명령 처리 자원 | 재정렬 버퍼 192개, 통합 발행 큐 64개, 로드·스토어 큐 각각 32개, 물리 정수·부동소수점 레지스터 각각 256개입니다. 폭 변경 시 큐 용량과 기능 유닛 수는 고정합니다. |
| x86 특성 | 분기 예측기는 TournamentBP이며 x86용 기능 유닛과 총 저장 순서(TSO)를 사용합니다. 생성된 JSON에는 부모 형식 `BaseO3CPU`가 기록되므로 검증기는 ISA·실제 전환 이벤트도 대조합니다. |
| 개인·공유 캐시 | 명령어·데이터 1차 캐시는 코어마다 각각 32 KiB, 8-way입니다. 공유 2차 캐시는 2 MiB, 16-way, 단일 뱅크입니다. 64바이트 캐시 라인의 인덱스 시작 비트는 6이며 프리페치는 끕니다. |
| 일관성과 네트워크 | MESI Two Level과 컨트롤러 간 완전 연결형 SimpleNetwork를 사용합니다. 코어 수에 따라 컨트롤러와 링크 수도 달라집니다. |
| 시간 | 요청값은 3 GHz입니다. tick이 1 ps이므로 실제 직렬화된 클록 주기는 333 ticks입니다. 실행 시간은 호스트 경과 시간과 별도로 이벤트 tick 차에서 계산합니다. |
| 메모리 | 단일 채널 DDR3-1600, 2 GiB 주소 범위입니다. 기본 소자·랭크 구성의 명목 용량은 8 GiB이며 축소된 주소 범위가 행 수에 반영됩니다. 이는 비교 실험을 위한 모델입니다. |

캐시 설정은 Ruby 객체를 생성한 뒤 실제 `config.json`에서 확인합니다. 주기 단위 지연은 클록 도메인과 프로토콜 경로에 따라 해석합니다. 공유 캐시 직접 적중의 응답 큐 지연과 뱅크 점유 시간은 별도 파라미터입니다. [공유 캐시 타이밍](shared-cache-timing.md)

구현 근거는 고정 커밋의 기본 CPU, x86 재정의, 캐시 인덱스, 프로토콜 및 메모리 소스에서 확인할 수 있습니다. [기본 CPU](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/cpu/o3/BaseO3CPU.py) · [x86 CPU](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/arch/x86/X86CPU.py) · [Ruby 캐시](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/ruby/structures/CacheMemory.cc) · [DRAM 인터페이스](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/src/mem/DRAMInterface.py)
