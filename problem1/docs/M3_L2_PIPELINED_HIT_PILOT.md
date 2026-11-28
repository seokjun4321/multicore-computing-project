# M3 보완: MESI L2 단일-bank pipelined-hit 프로토타입

Status: **SOURCE-LEVEL / STATIC TESTS PASS; gem5 SLICC BUILD AND REAL ROI NOT YET VERIFIED**.
This is a **new experimental architectural configuration**, not a repair that can be applied retroactively to previous ROI statistics.

## 0. Why this is not simply setting `dataAccessLatency=10`

Pinned gem5 v24.1.0.3 has `CacheMemory::checkResourceAvailable()` returning true when `resourceStalls=false`; `BankedArray` treats `dataAccessLatency` as the bank occupancy interval when reservations are used. Assigning `dataAccessLatency=10` and enabling stalls would *also* create a roughly 10-cycle occupancy, inconsistent with a 10-cycle *pipelined* SRAM that can initiate a new access every cycle.

The McPAT L2 timing sweep held size=2 MiB, assoc=16, bank=1, throughput target=1 cycle, and varied latency target. Warning was present at 1/4/8, absent at 10/12/16; for latency 1 and 10 the printed reports differed only by the warning line. Reported power=43.3164 W and area=156.301 mm² are the **old model's** results, not numbers measured for this new gem5 model.

## 1. Proposed experimental architecture parameters — clearly changed

| Parameter | Old baseline | This experiment | Meaning |
|---|---|---|---|
| `l2_hit_data_latency` SLICC controller param | not present; direct-hit response uses 2-cycle `l2_response_latency` | **10 cycles** | Delay from direct L2 hit transition until outgoing data response is ready; this **includes** what was previously the 2-cycle response enqueue latency. It does not include inbound/outbound network and L1 handling. |
| `L2cache.resourceStalls` | false | **true** | Honor generated resource annotations rather than treating data-array resources as unlimited. |
| `L2cache.dataAccessLatency` | 1 cycle | **1 cycle** | Shared data-array *initiation resource occupancy*, **not** the SRAM physical data access latency. |
| Data-array resource annotations | none | 5 direct-data-read and 6 fill/writeback transitions | Only these transitions reserve the one data bank, one initiation per cycle. |
| All others (CPU, O3 widths, clock, L2 size/assoc, directory, DRAM, network, core count, benchmark input) | verified c1_w4 values | **unchanged** | Keep the comparison controlled. |

Model limitations: this is a transaction-level latency and bank-initiation *surrogate*, **not** cycle-accurate internal SRAM 10-stage modeling. On a cache fill, data can be forwarded directly from the incoming memory response (`to_l1_latency=1`) while the L2 bank write starts; this is an assumed bypass path, not a physical SRAM writeback latency claim. The tag lookup, protocol transitions, output queues, network, writeback and owner forwarding retain their old timings. Simultaneous reads/writes share one initiation resource only when their transitions are annotated. A physical implementation may need extra hazard buffering and more detailed coherence-timing tests.

## 2. Source patch implementation

- `problem1/external/gem5/src/mem/ruby/protocol/MESI_Two_Level-L2cache.sm` only: introduces a **separate** data-hit response latency parameter with a default of 2 cycles for compatibility and switches only `d`, `dd`, `ds` direct data responses to it.
- Defines `RequestType:DataArrayRead/Write` and forwards `checkResourceAvailable` and `recordRequestType` to `L2cache`. Annotations cover data reads on 5 direct-hit transitions and writes on 6 fill/writeback transitions. SLICC compiler should generate resource stalls on unavailable banks before executing a transition.
- The existing `CacheMemory.cc`, `BankedArray.cc` and `RubyCache.py` are **not changed**. For the new profile, `resourceStalls=true`, `dataAccessLatency=1`, `dataArrayBanks=1` mean bank occupancy only through the initiating cycle; the separately enqueued response becomes ready after 10 cycles.
- `m2_o3_pilot.py` reads the new profile and applies these parameters before gem5 object instantiation. `m2_contract.py` now validates them from actual serialized `config.json` and ensures incorrect or missing params fail. The unmodified baseline profile remains supported.
- `m2_l2_build.py` checks the exact upstream source revision, existing NoC stats reset patch, external protocol patch, build success and binary/source hashes before it considers the executable usable. The runner records the model script and binary hashes, and never overwrites an earlier experiment folder.

## 3. Validation contract (never mark an unrun test PASS)

| Stage | Required evidence | Status |
|---|---|---|
| SHA-256 baseline/source and new patch static check | exact hashes; 5 reads and 6 writes | PASS offline |
| Python syntax and profile-to-config gate | old profile accepted; new profile accepted, wrong stall setting rejected | PASS offline |
| `git apply --check` of **both** patches | local files unchanged from recorded baseline | PASS on reconstructed scratch tree; **user WSL pending** |
| SLICC compiler + gem5.opt incremental build | `scons: done building targets`, no compiler errors, manifest | **PENDING** |
| New actual config.ini/config.json | L2 read latency parameter=10, resourceStalls=true, one bank II1; other parameters stable | **PENDING** |
| Directed hit/miss, fill/writeback and bank pressure tests | **measured** hit response timing and 1/cycle bank initiation, correct output/order | **PENDING** |
| Full `blackscholes / simsmall / c1_w4` ROI | O3 active, correct event order, network reset probe, program exit 0 | **PENDING** |
| Power update | generate new XML with L2 latency target=10 using *new ROI*, keep model physical assumptions explicit | **PENDING** |

**Do not infer precise internal SRAM timing from generated config, absence of McPAT warnings, or the O3 ROI success marker alone.** Directed timing and functionality evidence is essential before marking the new L2 model as a validated simulation configuration.

## 4. How to run (after applying the bundle safely)

```bash
cd ~/multicore-computing-project
python3 problem1/scripts/m2_l2_build.py
python3 problem1/scripts/run_m2_pilot.py \
  --profile problem1/configs/m2-o3-l2-pipeline.json
```

These are plan-only commands. Once the source patch and new project files are in place:

```bash
python3 problem1/scripts/m2_l2_build.py --apply-and-build --jobs 2
python3 problem1/scripts/m2_l2_build.py --verify
```

**Stop here and check `L2_SLICC_BUILD=PASS` and `L2_BINARY_PROVENANCE=PASS` before starting a costly run.** Compilation cannot be tested in this artifact-producing environment because the pinned complete gem5 build tree and the simulator executable exist only on the user's WSL.

Only after build and a directed timing validation pass, run:

```bash
python3 problem1/scripts/run_m2_pilot.py --run \
  --profile problem1/configs/m2-o3-l2-pipeline.json
```

The new runner writes to a **fresh** `problem1/results/m2-blackscholes-c1w4-*` folder. Its `run_id` and input snapshot identify the L2-pipeline architecture. Never replace prior `409eux8o` stats or reuse the old 43.3164 W with a new ROI.

## 5. Things this stage deliberately does not solve

- This is not a measurement of best possible SRAM microarchitecture at 45nm; CACTI timing and access organization require separate validation.
- The single-bank read and write initiation resource includes six selected write transitions and five selected read transitions. Other paths and tag accesses remain at the original approximate timing.
- The accessLatency field remains 1 because upstream BankedArray couples that field to bank occupancy; the **10-cycle data-ready time is in the MESI controller's separate message-queue latency**.
- One 1-core experiment is not validation for 4/8 cores, shared L2 contention, or full 20-scenario sweep.
- Any change in L2 model timing mandates fresh gem5 ROI counters, new McPAT XML and an explicit provenance record before a HotSpot temperature estimate.
