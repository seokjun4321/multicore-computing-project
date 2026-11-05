# Multicore Computing Project
멀티코어컴퓨팅 수업의 3인 팀 프로젝트입니다. gem5, McPAT, HotSpot을 연결해 멀티코어 Out-of-Order 프로세서의 성능·전력·온도를 평가하고, 이를 바탕으로 아키텍처 개선안을 실험합니다.

현재는 Project 1의 평가 흐름을 먼저 완성하는 것을 우선 목표로 진행합니다.
진행 상태: 환경 준비 및 초기 설계

소스 버전 후보, 환경 점검·소스 다운로드 스크립트, 실험 목록을 별도의 시작 패키지로 준비했습니다. 실제 팀 실행 환경에서의 빌드, PARSEC O3 실행, 도구 간 통합 및 결과 수집은 아직 완료하지 않았습니다. 아래 디렉터리 구성과 작업 절차는 초기 구축 계획을 포함합니다.

1. 프로젝트 범위
구분	목표	주요 작업
Project 1	성능·전력·온도 평가 흐름 구축	gem5 → McPAT → HotSpot 연결, 코어 수·명령어 처리 폭 변화 실험, 결과 분석
Project 2	기존 아키텍처 기법 구현 및 개선	기법 선정, 기존 방식의 한계 분석, 개선안 구현, 동일 조건에서 비교


과제 요구사항은 수업의 Project.pdf를 기준으로 합니다. Project 1을 먼저 검증한 뒤, 같은 평가 흐름을 Project 2에 활용합니다.
2. Project 1 평가 흐름
단계	도구 및 구현 대상	입력	산출물
성능 시뮬레이션	gem5	CPU·캐시·메모리 설정, PARSEC 워크로드	ROI 실행 시간, 하드웨어 설정, 활동 통계
전력 평가	McPAT 및 변환 코드	gem5 설정·ROI 통계를 반영한 XML	평균 동적·누설 전력, 블록별 전력·면적
온도 평가	HotSpot 및 변환 코드	블록별 전력, floorplan, 냉각 조건	정상상태 블록별 온도
결과 분석	수집·시각화 코드	실행별 성능·전력·온도	CSV, 비교 그래프, 분석 근거


직접 구현할 핵심은 gem5 설정·통계 → McPAT 입력과 McPAT 출력 → HotSpot 입력의 변환 코드입니다. 실제 출력 형식을 확인한 후 구현하며, 세 도구가 같은 하드웨어와 측정 구간을 나타내도록 검증합니다.
3. 소스 및 실행 자원
별도로 배포된 수업용 시작 소스가 없어, 아래 공개 저장소를 출발점으로 사용합니다.
도구 소스
도구	소스 저장소	시작 버전 후보
gem5	gem5/gem5	v24.1.0.3
McPAT	HewlettPackard/mcpat	README의 1.3 버전 기준
HotSpot	uvahotspot/HotSpot	7.0 계열
gem5 Resources	gem5/gem5-resources	이미지 제작 방법·자원 참고용


시작 패키지의 sources.lock.json에 아래 commit을 기록했습니다. 소스 revision은 확인했으며, 이 조합의 통합 실행 호환성은 검증 예정입니다.
도구	고정할 commit
gem5	b9da2bfe1e21f6efa2730edd4e80e58c5d965458
McPAT	74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c
HotSpot	f18831e48cef5d62580585cca0d7fab6c71bc3cc
gem5 Resources — 선택 사항	672d04917020934d452b2e767e97875c34693dee


PARSEC 소스·입력·이미지
우선 gem5의 x86 Full-System PARSEC 예제를 활용하는 경로를 검토합니다.
- 벤치마크 소스 참고: darchr/parsec-benchmark. gem5 공식 튜토리얼에서 사용하는 ROI 계측용 소스이며, 저장소는 PARSEC 3.0 beta 기반임을 명시합니다.
- 이미지 제작·구성 참고: gem5 Resources의 PARSEC 디렉터리.
- 선택한 gem5 버전의 실행 예제: x86-parsec-benchmarks.py.
해당 gem5 예제에서 사용하는 자원 후보는 다음과 같습니다.
자원	ID	자원 버전
커널	x86-linux-kernel-4.19.83	1.0.0
PARSEC 디스크 이미지	x86-parsec	1.0.0


소스 코드, simsmall 입력 데이터, 실행용 디스크 이미지는 각각 확보 여부를 확인해야 합니다. 소스 저장소를 clone하는 것만으로 입력 데이터와 실행 이미지까지 준비되지는 않습니다. 자원 다운로드 후에는 PARSEC 버전, 네 워크로드, 입력 크기, ROI 지원을 확인하고 체크섬을 기록합니다.

예제의 측정 CPU 기본값은 TIMING이므로, 과제의 OoO 조건에 맞게 O3로 변경해야 합니다. 커널·이미지의 실제 다운로드와 O3 실행은 아직 검증하지 않았습니다.
4. 실행 환경
초기 구현은 Linux 환경에서 x86 PARSEC 시스템을 시뮬레이션하는 구성을 우선 검토합니다.
확인 항목	기록할 내용
실행 머신	OS, CPU 모델·아키텍처, 사용 가능한 CPU 수
메모리·저장 공간	사용 가능한 RAM, 디스크 여유 공간
빌드 도구	Python, Git, C/C++ 컴파일러, SCons, Make 버전
가속 환경	KVM 사용 여부, 실제 동작 여부
가상화 환경	WSL·VM 사용 여부와 할당 자원


x86은 여기서 선택한 시뮬레이션 대상입니다. 과제 문서가 호스트 PC를 x86으로 제한한 것은 아닙니다. KVM 가속을 활용하는 경로는 호스트와 게스트 아키텍처의 일치 및 KVM 지원 여부를 추가로 확인해야 합니다.

팀의 실제 PC 사양과 빌드 결과는 아직 확인 전입니다. 첫 실행의 소요 시간과 자원 사용량을 측정한 뒤 전체 실험 일정과 동시 실행 수를 정합니다.
5. 저장소 구성 계획
아래는 초기 구축 시 사용할 구조입니다. 시작 패키지를 배치하거나 각 기능을 구현한 뒤 해당 경로가 생성됩니다.
경로	용도
README.md	프로젝트 소개 및 협업·실행 안내
problem1/README.md	시작 패키지의 상세 안내
problem1/sources.lock.json	도구 소스 버전 및 자원 후보
problem1/configs/experiments.json	20개 실험의 설계 목록; 실행 가능한 gem5 설정 파일은 아님
problem1/configs/	gem5·McPAT·HotSpot 설정 추가 예정
problem1/scripts/	환경 점검·소스 다운로드 스크립트, 변환·실험·분석 코드 추가 예정
problem1/external/	내려받은 외부 도구 소스
problem1/results/	실행별 설정, 원시 로그, 전력·온도 출력
problem1/figures/	보고서에 사용할 비교 그래프
problem2/	선정한 기법의 구현, 개선안 및 diff
docs/	공통 실험 조건, 진행 기록, 보고서 자료


외부 소스, 대용량 이미지, 빌드 산출물, 원시 실행 결과는 별도 관리하고, 재현에 필요한 설정·스크립트·소스 revision과 정리된 결과를 저장소에 기록합니다.
6. 시작하기
시작 패키지 배치
별도로 준비한 project1-starter.zip을 풀고, project1-starter/ 안의 파일과 하위 폴더를 problem1/에 복사합니다. .gitignore도 함께 배치합니다. 이 문서는 저장소 최상위 README.md로 사용합니다.

아래 명령은 해당 파일 배치를 마친 뒤 저장소 최상위 디렉터리의 Linux 터미널에서 실행합니다. 시작 패키지 실행에는 Python 3.8 이상과 Git이 필요합니다. gem5 등 각 도구의 빌드 의존성은 선택한 버전에 맞춰 별도로 준비합니다.
환경 점검
python3 problem1/scripts/check_env.py --output problem1/envcheck.json
실제 실험에 사용할 머신에서 실행합니다. 기존 출력 파일을 갱신할 때는 --overwrite를 추가합니다. 이 점검 결과는 KVM을 이용한 gem5 실행 성공을 보장하지 않으므로, 실제 부팅과 ROI 실행으로 추가 확인합니다.
소스 다운로드
먼저 다운로드 계획을 확인합니다.
python3 problem1/scripts/fetch_sources.py --dry-run
공통 실행 머신에 세 도구를 모두 준비하려면 다음 명령을 사용합니다.
python3 problem1/scripts/fetch_sources.py
담당 도구만 준비하려면 다음 중 해당 명령을 사용합니다.
# A: gem5
python3 problem1/scripts/fetch_sources.py --only gem5

# B: McPAT
python3 problem1/scripts/fetch_sources.py --only mcpat

# C: HotSpot
python3 problem1/scripts/fetch_sources.py --only hotspot
기본 다운로드 경로는 problem1/external/입니다. gem5 Resources가 필요하면 --only gem5-resources로 별도 다운로드합니다.

이 스크립트는 기록된 commit의 소스를 가져옵니다. 도구 빌드, 커널·이미지 다운로드, 변환 코드 실행은 다음 구현 단계입니다. 검증한 빌드·실험 명령은 준비되는 대로 이 문서에 추가합니다.
7. Project 1 실험 설계
공통 조건
항목	설정
CPU	Out-of-Order, gem5 O3
벤치마크	PARSEC 3.0
워크로드	blackscholes, canneal, freqmine, streamcluster
입력	simsmall
측정 구간	ROI 전체; 부팅·초기화 구간 제외
코어 수 실험	1·4·8코어, fetch/issue/commit 폭 4로 고정
폭 실험	fetch/issue/commit 폭 2·4·8, 코어 수 4로 고정


두 실험에서 사용할 고정값을 각각 4-wide와 4코어로 선택한 초기 설계입니다. fetch·issue·commit은 같은 폭으로 변경합니다. decode·rename·dispatch 등 나머지 폭은 값을 명시하고, 함께 변경한다면 변경 이유를 기록합니다.
고유 하드웨어 설정
설정 ID	코어 수	fetch / issue / commit 폭	worker 수 계획	비교에서의 역할
c1_w4	1	4 / 4 / 4	1	코어 수 실험 기준
c4_w4	4	4 / 4 / 4	4	두 실험에서 공통 사용
c8_w4	8	4 / 4 / 4	8	코어 수 증가 비교
c4_w2	4	2 / 2 / 2	4	폭 실험 기준
c4_w8	4	8 / 8 / 8	4	폭 증가 비교


고유 설정 5개 × 워크로드 4개 = 총 20개 실험입니다. c4_w4는 나머지 조건까지 동일할 때 두 비교에서 재사용합니다. 검증 및 재실행은 별도로 발생할 수 있습니다.

worker 수를 코어 수에 맞추는 것은 팀의 제안된 실험 정책입니다. 프로그램별 worker 설정과 추가 스레드 동작을 로그로 확인합니다.

전체 실험 전에는 클럭, ROB/IQ, 캐시·메모리·인터커넥트, 공정·전압, floorplan 구성 규칙과 냉각 조건을 공통 설정으로 확정합니다. 코어 수에 따라 달라지는 자원은 그 변경 규칙을 명시합니다.
측정 지표
지표	정의
코어 수에 따른 speedup	같은 워크로드의 T(1, 4) / T(N, 4)
폭에 따른 speedup	같은 워크로드의 T(4, 2) / T(4, W)
평균 전력	칩 전체 runtime 동적 전력 + 누설 전력, W
정상상태 온도	실리콘 블록 중 정상상태 최대 온도, °C


T(N, W)는 N코어·W-wide 설정에서 측정한 gem5 ROI의 simulated execution time입니다. 호스트 PC의 실제 대기 시간은 실행 비용 기록에만 사용합니다.

대표 온도를 블록별 정상상태 최대값으로 정하는 것은 팀의 초기 정의입니다. 모든 실험에 같은 정의를 적용하며, 시간에 따른 순간 최고 온도와 구분합니다.

전력은 McPAT의 runtime 동적 전력과 선택한 누설 전력 모델로 계산합니다. Peak Dynamic/TDP를 ROI 평균 전력으로 사용하지 않으며, 상위 블록과 하위 블록 전력을 중복 합산하지 않습니다. 최초 온도 평가는 고정 누설 전력을 포함한 ROI 평균 블록 전력을 입력으로 사용합니다.
8. 3인 역할 분담안
담당자 이름은 팀 내 협의 후 추가합니다.
담당	주요 책임	다음 담당자에게 전달할 산출물
A — gem5·PARSEC·통합	환경 구성, O3 설정, ROI 계측, 실험 실행	config.json 또는 config.ini, ROI stats.txt, 실행 로그, ROI 시간, 측정 CPU 경로
B — McPAT	설정·통계 매핑, XML 생성, 전력·면적 검증	칩 dynamic/static/total 전력, 중복 없는 블록별 전력, 면적 근거
C — HotSpot·결과 정리	floorplan, 전력 입력 매핑, 온도 평가, 그래프	floorplan, 전력 입력, 온도 출력, 결과 표·그래프


B와 C는 A의 첫 실행을 기다리는 동안 각각 McPAT과 HotSpot의 공식 예제로 빌드와 입출력을 확인합니다. A→B는 측정 구간과 통계 이름을, B→C는 블록 이름·전력 단위·면적 정의를 먼저 합의합니다.
9. 진행 순서와 완료 기준
- [x] 공개 소스 후보와 초기 실험 목록 정리
- [x] 환경 점검·소스 다운로드 스크립트를 시작 패키지로 준비
- [ ] 팀 실행 머신 선정 및 환경 점검
- [ ] gem5·McPAT·HotSpot 빌드와 개별 예제 확인
- [ ] blackscholes / simsmall / c1_w4의 O3 ROI 실행
- [ ] 같은 실행의 성능 → 전력 → 온도 연결
- [ ] blackscholes / simsmall / c4_w4로 설정 변경 반영 확인
- [ ] 나머지 워크로드·설정으로 확장하여 20개 결과 수집
- [ ] 비교 그래프·분석 정리
- [ ] Project 2 기법 선정 및 구현·개선 실험
첫 통합 실행은 다음 조건을 모두 확인하면 완료로 판단합니다.
1. 지정한 워크로드와 simsmall 입력의 ROI가 정상 종료된다.
2. ROI를 O3 CPU로 측정하고, 성능과 전력에 사용한 통계의 구간이 일치한다.
3. 코어 수와 fetch·issue·commit 폭이 gem5와 McPAT에 일관되게 반영된다.
4. 칩 전력과 중복 없이 분할한 HotSpot 블록 전력의 합이 일치한다.
5. floorplan의 블록명, 면적·길이 단위, 온도 단위를 확인한다.
6. 설정·로그·원시 출력과 도구 revision을 보존해 같은 실행을 재현할 수 있다.
10. 결과 기록 및 협업
실행별로 다음 정보를 남깁니다.
- 워크로드, 입력 크기, worker 수, 코어 수, 처리 폭
- 코드 commit, 도구·커널·이미지 버전 및 실행 명령
- gem5 설정·ROI 통계·실행 로그
- McPAT 입력 XML·출력, HotSpot 설정·floorplan·전력 입력·온도 출력
- ROI 시간, 정규화 speedup, 동적·누설·총 전력, 정상상태 대표 온도
- 실패 원인, 재실행 여부, 호스트 실행 시간
코어 수·폭 변화에 따른 speedup, 전력의 구성 요소와 dynamic/static 비중, 온도 변화를 함께 분석합니다. core·cache·interconnect 분류가 중복되지 않도록 집계 기준을 기록합니다.

작업 브랜치는 feat/gem5-roi, feat/mcpat-mapping, feat/hotspot-flow처럼 역할별로 나누고, 공통 설정이나 입출력 형식을 바꿀 때는 팀원 검토 후 반영하는 방식을 제안합니다.
11. 보고서 및 제출
- 보고서는 Project 1과 Project 2를 합쳐 최대 6페이지이며 그림·표를 포함합니다.
- Project 1은 평가 흐름을 연결하는 코드와 결과를 정리합니다.
- Project 2는 기존 기법과 개선안의 구현 변경분을 diff 중심으로 정리합니다.
- 최종 보고서는 팀이 직접 작성하며, AI 코딩 도구를 사용했다면 Conclusion에 사용 내용을 명시합니다.
- 제출 ZIP 이름은 팀번호_이름1_이름2_이름3.zip 형식을 따릅니다.
- 정확한 마감 시각과 최종 제출 조건은 iCampus 공지를 확인합니다.
12. 참고 자료
- 수업 Project.pdf: 프로젝트 개요 p.2, Project 1 요구사항·분석 p.3–5, Project 2 p.6–7, 보고서·제출 p.8
- gem5 v24.1.0.3 릴리스
- gem5 빌드 문서 — 선택한 릴리스에 맞는 요구사항 확인
- gem5 PARSEC 튜토리얼
- gem5 v24.1.0.3 PARSEC 실행 예제
- McPAT 저장소 및 README
- HotSpot 저장소 및 문서
외부 소스의 출처와 라이선스 고지를 유지하며, 자체 변환 코드와 도구 원본의 변경 사항을 구분해 관리합니다.
