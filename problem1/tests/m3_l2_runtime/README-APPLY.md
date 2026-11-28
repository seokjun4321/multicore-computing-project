# M3 L2 directed runtime probe — first validation gate

**2026-11-20. No source changes, no gem5 recompile, no PARSEC execution.**

This package exercises the experimental **patched** gem5 v24.1.0.3
`MESI_Two_Level` protocol. It compares 2-cycle and 10-cycle direct L2 hit
response settings using **one executable** and a small deterministic 64-KiB
working set (L1D=32KiB / L2=2MiB). The optional 4-core run stresses the
single bank. The default workload takes a few thousand memory accesses,
not a full benchmark run.

This is a **low-cost first runtime gate**, not a proof of 10 physical SRAM
pipeline stages or per-access 10-cycle data ready time. An exact L2 event-to-
message-ready timing trace will be a separate directed instrumentation gate if
this probe succeeds. SimpleBoard + TimingSimpleCPU in SE mode is intentionally
not the FS O3 PARSEC configuration, though the patched L2 controller, cache
sizes, coherence protocol, board-clock and NoC type are the same.

## Install without modifying existing M2/M3 code

Extract `m3-l2-directed-runtime-20261120.zip` to Windows Downloads:

```bash
python3 -m zipfile -e \
  /mnt/c/Users/seokj/Downloads/m3-l2-directed-runtime-20261120.zip \
  /mnt/c/Users/seokj/Downloads
```

Verify the bundle. Files must be preserved byte-for-byte from the ZIP.

```bash
(
  set -e
  cd ~/multicore-computing-project
  B=/mnt/c/Users/seokj/Downloads/m3-l2-directed-runtime-20261120
  (cd "$B" && sha256sum -c SHA256SUMS)
  test ! -e problem1/tests/m3_l2_runtime
  mkdir -p problem1/tests
  cp -a "$B" problem1/tests/m3_l2_runtime
  python3 -m py_compile problem1/tests/m3_l2_runtime/*.py
)
```

The `test ! -e` check prevents overwriting an earlier copy. If it fails, do
not delete the existing folder. Inspect its contents before deciding how to
handle it.

## Run

```bash
cd ~/multicore-computing-project
python3 problem1/scripts/m2_l2_build.py --verify && \
python3 problem1/tests/m3_l2_runtime/run_m3_l2_runtime_probe.py
```

The driver invokes gem5 for the following cases:

1. `control_hit2_single` — one X86 TimingSimpleCPU, 2-cycle direct L2 hit.
2. `candidate_hit10_single` — **same** gem5 binary and workload, 10-cycle.
3. `candidate_hit10_pressure4` — four SE TimingSimpleCPUs to stress the
   single-bank initiation constraint. Four processes may exit at different
   moments; the 4-core diagnostic is not a full multicore functional proof.

Each case writes a new directory under
`problem1/results/m3-l2-directed-runtime-*/` containing `config.json`,
`config.ini`, raw `stats.txt`, the original gem5 log, optional per-core
benchmark outputs, and `ruby.debug.log` with resource-access initiation ticks.
The driver also writes `validation_report.json` and an evidence ZIP.

**If you have trouble with the multicore pressure stage**, try the
non-overwriting test again with `--skip-pressure` (creates a *new* result
folder). If there is a configuration error, share the first error rather
than modifying the gem5 source or replacing built binaries.

The driver calls `verify_l2_build_manifest()` first, which rejects a stale
or unrelated gem5 binary, changed L2 patch, or missing NoC reset fix. It
compiles the C workload with `gcc -static -O2` and verifies its SHA-256.
Host timeout defaults to 360 seconds per case and is a **stop limit**, not a
predicted runtime.

## What constitutes evidence?

- The requested `l2_hit_data_latency` / single-bank resource settings are
  checked against **generated** `config.json` before the SE workload runs.
- C workload must terminate with its deterministic checksum correct.
- Actual L2 `m_demand_hits` and `numDataArrayReads` must be positive.
- 10-cycle single-core run must be *slower in simulated ticks* than 2-cycle
  single-core run, with the same checksum and other modeled parameters.
- RubyStats debug trace timestamps of L2 data-array initiations are checked;
  more than one start per tick for a single bank is flagged, not ignored.
- Four-core pressure **does not** need to show stalls to pass the one-core
  timing sensitivity gate. No stall observation is `OBSERVED_NO_STALLS`, not
  evidence that the modeled bank can sustain peak concurrent traffic.
- It is not a direct measure of absolute 10-cycle L2 hit latency. To prove
  that precisely, use a separate event-to-message-ready trace and check
  produced C++ scheduling against the output queue after this stage.

`M3_L2_VALIDATION_STATUS=TIMING_SENSITIVITY_PASS` is therefore a **limited
functional/timing-sensitivity gate**, not a declaration of full model accuracy.
No existing `m2-*`, `m3-*`, or pinned source file is overwritten.

If no PASS, open `validation_report.json` and the affected case `gem5.log`;
do not treat a failed/missing output field as zero.

Please send `M3_L2_EVIDENCE_ZIP=...` in full. Copy the ZIP to Downloads with
`cp -n` or another no-overwrite operation if ChatGPT can't read WSL paths.
