# Project 1 첫 통합 실험

2026-11-21, 한국 시간

| 벤치마크 | 입력 | 코어 | Fetch / Issue / Commit | ROI | Architectural IPC | 코어 수 기준 speedup | Dynamic | Static | 전체 평균 전력 | 정상상태 최고 온도 |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| blackscholes | simsmall | 1 | 4 / 4 / 4 | 0.029860199910 s | 1.519543199612 | 1.0000× | 22.9505 W | 20.3156 W | 43.2661 W | 56.24 °C |

ROI는 PARSEC의 WORKBEGIN–WORKEND 구간이며 gem5의 세 번째 통계 덤프(index 2)를 사용했다. Architectural IPC는 136,108,642개 커밋 명령어를 O3 활성 89,572,078 cycles로 나눴다. 전체 ROI 경과는 89,670,270 cycles다. 코어 수 sweep에서 이 구성이 기준이다. Width sweep의 기준은 4코어/2-wide다.

McPAT은 45 nm HP, 1.0 V, 누설 기준 350 K와 3003 MHz로 계산했다. L2 처리 간격은 1 cycle, 접근 지연 목표는 10 cycles다. 해당 실행에서 McPAT timing constraint warning은 없었다. Static은 subthreshold leakage 19.038 W와 gate leakage 1.2776 W의 합이다. 전체 전력의 범위는 McPAT에서 모델링한 온칩 부품이며 외부 DRAM과 호스트 전력은 제외한다.

HotSpot에는 ROI 평균 전력을 유지하는 정상상태를 요청했다. McPAT의 Processor 면적 156.301 mm²에서 한 변 12.502 mm의 정사각형 다이를 만들고 코어 로직, L1I, L1D, 공유 L2, directory, NoC, 메모리 컨트롤러에 사각형 블록을 배정했다. 코어 로직은 코어 합계에서 L1I와 L1D를 뺀 값이다. 면적과 각 전력 항목의 출력 반올림 차이를 보정한 뒤 trace 합계 43.2661 W와 ROI 에너지 약 1.291934395 J를 확인했다. NoC는 하나의 등가 블록이며 배치는 McPAT 면적을 사용하는 비교용 가정이다.

주변 온도 45 °C, 40 mm 스프레더, 60 mm 히트싱크, 대류 저항 0.1 K/W, 대류 열용량 140.4 J/K를 고정한다. 패키지 물성은 HotSpot 예제를 따랐다. 블록 모델에서 실리콘 블록 중 최고 온도인 329.39 K(56.24 °C)를 대표 지표로 기록한다. 최고 블록은 `core0_logic`이고 면적 가중 평균은 54.21 °C다. HotSpot에는 McPAT에서 구한 누설을 고정 입력으로 전달했다. 이 온도는 ROI 평균 부하가 지속될 때 수렴하는 값이다.

원시 자료는 아래 경로에 있다.

- gem5 `problem1/results/m2-blackscholes-c1w4-mwjzcyx_/`의 `stats.txt`, `roi_stats.txt`, `m2_summary.json`. ROI SHA-256은 `687d0a4cdecb8d9411ec5924be475b354269945efc90cc6c360a785a9ed85045`.
- McPAT `problem1/results/m3-mcpat-c1w4-o_7_1ji3/`의 `input.xml`, `mcpat.txt`, `mapping.json`, `m3_summary.json`.
- HotSpot `problem1/results/m4-hotspot-svudii_d/`의 `chip.flp`, `power.ptrace`, `hotspot.config`, `steady.txt`, `block_model.json`, `m4_summary.json`.

기존 작업 폴더에서 계산한 McPAT 결과로 HotSpot을 다시 실행할 수 있다.

```bash
python3 problem1/scripts/run_m4_hotspot.py \
  --m3-run-dir problem1/results/m3-mcpat-c1w4-o_7_1ji3
```

멀티코어 연결에는 활성 코어마다 상세 `Core` 출력이 필요하다. McPAT에서 `homogeneous_cores=0`으로 각 코어 XML과 활동량을 개별 입력하면 `-print_level 5`가 코어별 면적과 전력을 출력한다. 기존 첫 행과 같은 온도 산출법을 사용하도록 각 코어와 L1을 독립 배치하며, 통합 다중 코어 결과가 나온 후 검증한다.

AI 도구는 통합 스크립트 구현, 실행 및 실험 증거 정리에 사용했다.
