"""Regression contract for the corrected c1_w4 CPU model.

Fixture values are a minimized copy of the real m2-blackscholes-c1w4-409eux8o
config/ROI (config SHA256 37d228fab86329c589972274917df7b74ecdde086cea66c5ae7d50a7f1f8f87d;
ROI SHA256 a26a1aadb4a6ff94f900e3cc0d9eeeb22a45aa6e01e9ea1843dceaec185bb3e8).
They are input evidence, not copied McPAT example activities. No executable
file from the run is imported. The tests require only Python's standard library.
"""
import copy
import json
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mcpat_core_model import CPU_PATH, build_cpu, default_policy

FIXTURE = json.loads(r'''
{
  "config": {
    "board": {
      "clk_domain": {
        "clock": [
          333
        ],
        "type": "SrcClockDomain"
      },
      "processor": {
        "switch": [
          {
            "core": {
              "LQEntries": 32,
              "SQEntries": 32,
              "branchPred": {
                "btb": {
                  "associativity": 1,
                  "instShiftAmt": 2,
                  "numEntries": 4096,
                  "tagBits": 16,
                  "type": "SimpleBTB"
                },
                "choiceCtrBits": 2,
                "choicePredictorSize": 8192,
                "globalCtrBits": 2,
                "globalPredictorSize": 8192,
                "indirectBranchPred": {
                  "indirectSets": 256,
                  "indirectTagSize": 16,
                  "indirectWays": 2,
                  "type": "SimpleIndirectPredictor"
                },
                "localCtrBits": 2,
                "localHistoryTableSize": 2048,
                "localPredictorSize": 2048,
                "numThreads": 1,
                "ras": {
                  "numEntries": 16,
                  "numThreads": 1,
                  "type": "ReturnAddrStack"
                },
                "type": "TournamentBP"
              },
              "clk_domain": "board.clk_domain",
              "commitWidth": 4,
              "cpu_id": 0,
              "decodeWidth": 8,
              "dispatchWidth": 8,
              "fetchBufferSize": 64,
              "fetchQueueSize": 32,
              "fetchWidth": 4,
              "fuPool": {
                "FUList": [
                  {
                    "count": 6,
                    "opList": [
                      {
                        "opClass": "IntAlu"
                      }
                    ]
                  },
                  {
                    "count": 2,
                    "opList": [
                      {
                        "opClass": "IntMult"
                      },
                      {
                        "opClass": "IntDiv"
                      }
                    ]
                  },
                  {
                    "count": 4,
                    "opList": [
                      {
                        "opClass": "FloatAdd"
                      },
                      {
                        "opClass": "FloatCmp"
                      },
                      {
                        "opClass": "FloatCvt"
                      }
                    ]
                  },
                  {
                    "count": 2,
                    "opList": [
                      {
                        "opClass": "FloatMult"
                      },
                      {
                        "opClass": "FloatMultAcc"
                      },
                      {
                        "opClass": "FloatMisc"
                      },
                      {
                        "opClass": "FloatDiv"
                      },
                      {
                        "opClass": "FloatSqrt"
                      }
                    ]
                  },
                  {
                    "count": 0,
                    "opList": [
                      {
                        "opClass": "MemRead"
                      },
                      {
                        "opClass": "FloatMemRead"
                      },
                      {
                        "opClass": "SimdUnitStrideLoad"
                      },
                      {
                        "opClass": "SimdUnitStrideMaskLoad"
                      },
                      {
                        "opClass": "SimdStridedLoad"
                      },
                      {
                        "opClass": "SimdIndexedLoad"
                      },
                      {
                        "opClass": "SimdUnitStrideFaultOnlyFirstLoad"
                      },
                      {
                        "opClass": "SimdWholeRegisterLoad"
                      }
                    ]
                  },
                  {
                    "count": 4,
                    "opList": [
                      {
                        "opClass": "SimdAdd"
                      },
                      {
                        "opClass": "SimdAddAcc"
                      },
                      {
                        "opClass": "SimdAlu"
                      },
                      {
                        "opClass": "SimdCmp"
                      },
                      {
                        "opClass": "SimdCvt"
                      },
                      {
                        "opClass": "SimdMisc"
                      },
                      {
                        "opClass": "SimdMult"
                      },
                      {
                        "opClass": "SimdMultAcc"
                      },
                      {
                        "opClass": "SimdMatMultAcc"
                      },
                      {
                        "opClass": "SimdShift"
                      },
                      {
                        "opClass": "SimdShiftAcc"
                      },
                      {
                        "opClass": "SimdDiv"
                      },
                      {
                        "opClass": "SimdSqrt"
                      },
                      {
                        "opClass": "SimdFloatAdd"
                      },
                      {
                        "opClass": "SimdFloatAlu"
                      },
                      {
                        "opClass": "SimdFloatCmp"
                      },
                      {
                        "opClass": "SimdFloatCvt"
                      },
                      {
                        "opClass": "SimdFloatDiv"
                      },
                      {
                        "opClass": "SimdFloatMisc"
                      },
                      {
                        "opClass": "SimdFloatMult"
                      },
                      {
                        "opClass": "SimdFloatMultAcc"
                      },
                      {
                        "opClass": "SimdFloatMatMultAcc"
                      },
                      {
                        "opClass": "SimdFloatSqrt"
                      },
                      {
                        "opClass": "SimdReduceAdd"
                      },
                      {
                        "opClass": "SimdReduceAlu"
                      },
                      {
                        "opClass": "SimdReduceCmp"
                      },
                      {
                        "opClass": "SimdFloatReduceAdd"
                      },
                      {
                        "opClass": "SimdFloatReduceCmp"
                      },
                      {
                        "opClass": "SimdExt"
                      },
                      {
                        "opClass": "SimdFloatExt"
                      },
                      {
                        "opClass": "SimdConfig"
                      },
                      {
                        "opClass": "SimdAes"
                      },
                      {
                        "opClass": "SimdAesMix"
                      },
                      {
                        "opClass": "SimdSha1Hash"
                      },
                      {
                        "opClass": "SimdSha1Hash2"
                      },
                      {
                        "opClass": "SimdSha256Hash"
                      },
                      {
                        "opClass": "SimdSha256Hash2"
                      },
                      {
                        "opClass": "SimdShaSigma2"
                      },
                      {
                        "opClass": "SimdShaSigma3"
                      }
                    ]
                  },
                  {
                    "count": 1,
                    "opList": [
                      {
                        "opClass": "SimdPredAlu"
                      }
                    ]
                  },
                  {
                    "count": 0,
                    "opList": [
                      {
                        "opClass": "MemWrite"
                      },
                      {
                        "opClass": "FloatMemWrite"
                      },
                      {
                        "opClass": "SimdUnitStrideStore"
                      },
                      {
                        "opClass": "SimdUnitStrideMaskStore"
                      },
                      {
                        "opClass": "SimdStridedStore"
                      },
                      {
                        "opClass": "SimdIndexedStore"
                      },
                      {
                        "opClass": "SimdWholeRegisterStore"
                      }
                    ]
                  },
                  {
                    "count": 4,
                    "opList": [
                      {
                        "opClass": "MemRead"
                      },
                      {
                        "opClass": "MemWrite"
                      },
                      {
                        "opClass": "FloatMemRead"
                      },
                      {
                        "opClass": "FloatMemWrite"
                      },
                      {
                        "opClass": "SimdUnitStrideLoad"
                      },
                      {
                        "opClass": "SimdUnitStrideStore"
                      },
                      {
                        "opClass": "SimdUnitStrideMaskLoad"
                      },
                      {
                        "opClass": "SimdUnitStrideMaskStore"
                      },
                      {
                        "opClass": "SimdStridedLoad"
                      },
                      {
                        "opClass": "SimdStridedStore"
                      },
                      {
                        "opClass": "SimdIndexedLoad"
                      },
                      {
                        "opClass": "SimdIndexedStore"
                      },
                      {
                        "opClass": "SimdUnitStrideFaultOnlyFirstLoad"
                      },
                      {
                        "opClass": "SimdWholeRegisterLoad"
                      },
                      {
                        "opClass": "SimdWholeRegisterStore"
                      }
                    ]
                  },
                  {
                    "count": 1,
                    "opList": [
                      {
                        "opClass": "IprAccess"
                      }
                    ]
                  }
                ]
              },
              "isa": [
                {
                  "LongModeAddressSize": [
                    12336,
                    0,
                    0,
                    0
                  ],
                  "type": "X86ISA"
                }
              ],
              "issueWidth": 4,
              "mmu": {
                "dtb": {
                  "next_level": null,
                  "size": 64,
                  "type": "X86TLB"
                },
                "itb": {
                  "next_level": null,
                  "size": 64,
                  "type": "X86TLB"
                }
              },
              "numIQEntries": 64,
              "numPhysCCRegs": 1280,
              "numPhysFloatRegs": 256,
              "numPhysIntRegs": 256,
              "numPhysMatRegs": 2,
              "numPhysVecPredRegs": 32,
              "numPhysVecRegs": 256,
              "numROBEntries": 192,
              "numRobs": 1,
              "numThreads": 1,
              "path": "board.processor.switch.core",
              "power_gating_on_idle": false,
              "renameWidth": 8,
              "type": "BaseO3CPU",
              "wbWidth": 8
            }
          }
        ]
      }
    }
  },
  "stats": {
    "board.processor.switch.core.branchPred.BTBLookups": "10384959",
    "board.processor.switch.core.branchPred.BTBUpdates": "78191",
    "board.processor.switch.core.branchPred.condPredicted": "5016649",
    "board.processor.switch.core.branchPred.corrected_0::DirectCond": "145962",
    "board.processor.switch.core.branchPred.corrected_0::IndirectCond": "0",
    "board.processor.switch.core.branchPred.indirectHits": "1706936",
    "board.processor.switch.core.branchPred.indirectLookups": "1707328",
    "board.processor.switch.core.branchPred.indirectMisses": "392",
    "board.processor.switch.core.branchPred.ras.pops": "1748746",
    "board.processor.switch.core.branchPred.ras.pushes": "1749203",
    "board.processor.switch.core.commitStats0.numFpInsts": "165090427",
    "board.processor.switch.core.commitStats0.numInsts": "136093013",
    "board.processor.switch.core.commitStats0.numIntInsts": "126646885",
    "board.processor.switch.core.commitStats0.numOps": "251374157",
    "board.processor.switch.core.commitStats0.numVecInsts": "0",
    "board.processor.switch.core.decode.decodedInsts": "255742618",
    "board.processor.switch.core.executeStats0.numCCRegReads": "30593071",
    "board.processor.switch.core.executeStats0.numCCRegWrites": "28617090",
    "board.processor.switch.core.executeStats0.numFpRegReads": "256092119",
    "board.processor.switch.core.executeStats0.numFpRegWrites": "155163101",
    "board.processor.switch.core.executeStats0.numIntRegReads": "114038943",
    "board.processor.switch.core.executeStats0.numIntRegWrites": "74701850",
    "board.processor.switch.core.executeStats0.numLoadInsts": "39689304",
    "board.processor.switch.core.executeStats0.numMiscRegReads": "90913237",
    "board.processor.switch.core.executeStats0.numMiscRegWrites": "2328",
    "board.processor.switch.core.executeStats0.numStoreInsts": "8316266",
    "board.processor.switch.core.fpInstQueueReads": "334464185",
    "board.processor.switch.core.fpInstQueueWakeupAccesses": "166011846",
    "board.processor.switch.core.fpInstQueueWrites": "168530087",
    "board.processor.switch.core.idleCycles": "149681",
    "board.processor.switch.core.instsIssued": "254541303",
    "board.processor.switch.core.intInstQueueReads": "264009923",
    "board.processor.switch.core.intInstQueueWakeupAccesses": "87226444",
    "board.processor.switch.core.intInstQueueWrites": "89040500",
    "board.processor.switch.core.mmu.dtb.rdAccesses": "39693799",
    "board.processor.switch.core.mmu.dtb.rdMisses": "4416",
    "board.processor.switch.core.mmu.dtb.wrAccesses": "8317670",
    "board.processor.switch.core.mmu.dtb.wrMisses": "1417",
    "board.processor.switch.core.mmu.itb.rdAccesses": "0",
    "board.processor.switch.core.mmu.itb.rdMisses": "0",
    "board.processor.switch.core.mmu.itb.wrAccesses": "16348523",
    "board.processor.switch.core.mmu.itb.wrMisses": "388",
    "board.processor.switch.core.numCycles": "89394912",
    "board.processor.switch.core.quiesceCycles": "93209",
    "board.processor.switch.core.rename.fpLookups": "257870468",
    "board.processor.switch.core.rename.intLookups": "114274263",
    "board.processor.switch.core.rob.reads": "293630812",
    "board.processor.switch.core.rob.writes": "509387016",
    "board.processor.switch.core.statIssuedInstType_0::FloatAdd": "23173902",
    "board.processor.switch.core.statIssuedInstType_0::FloatCmp": "0",
    "board.processor.switch.core.statIssuedInstType_0::FloatCvt": "340",
    "board.processor.switch.core.statIssuedInstType_0::FloatDiv": "0",
    "board.processor.switch.core.statIssuedInstType_0::FloatMemRead": "31804328",
    "board.processor.switch.core.statIssuedInstType_0::FloatMemWrite": "5124912",
    "board.processor.switch.core.statIssuedInstType_0::FloatMisc": "0",
    "board.processor.switch.core.statIssuedInstType_0::FloatMult": "0",
    "board.processor.switch.core.statIssuedInstType_0::FloatMultAcc": "0",
    "board.processor.switch.core.statIssuedInstType_0::FloatSqrt": "0",
    "board.processor.switch.core.statIssuedInstType_0::InstPrefetch": "0",
    "board.processor.switch.core.statIssuedInstType_0::IntAlu": "90936855",
    "board.processor.switch.core.statIssuedInstType_0::IntDiv": "2125",
    "board.processor.switch.core.statIssuedInstType_0::IntMult": "1554",
    "board.processor.switch.core.statIssuedInstType_0::IprAccess": "0",
    "board.processor.switch.core.statIssuedInstType_0::Matrix": "0",
    "board.processor.switch.core.statIssuedInstType_0::MatrixMov": "0",
    "board.processor.switch.core.statIssuedInstType_0::MatrixOP": "0",
    "board.processor.switch.core.statIssuedInstType_0::MemRead": "7946119",
    "board.processor.switch.core.statIssuedInstType_0::MemWrite": "3244878",
    "board.processor.switch.core.statIssuedInstType_0::No_OpClass": "2051",
    "board.processor.switch.core.statIssuedInstType_0::SimdAdd": "305",
    "board.processor.switch.core.statIssuedInstType_0::SimdAddAcc": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdAes": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdAesMix": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdAlu": "29319485",
    "board.processor.switch.core.statIssuedInstType_0::SimdCmp": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdConfig": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdCvt": "674",
    "board.processor.switch.core.statIssuedInstType_0::SimdDiv": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdExt": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatAdd": "16251742",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatAlu": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatCmp": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatCvt": "16013957",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatDiv": "1638469",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatExt": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatMatMultAcc": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatMisc": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatMult": "23835777",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatMultAcc": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatReduceAdd": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatReduceCmp": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdFloatSqrt": "409604",
    "board.processor.switch.core.statIssuedInstType_0::SimdIndexedLoad": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdIndexedStore": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdMatMultAcc": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdMisc": "4833995",
    "board.processor.switch.core.statIssuedInstType_0::SimdMult": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdMultAcc": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdPredAlu": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdReduceAdd": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdReduceAlu": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdReduceCmp": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdSha1Hash": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdSha1Hash2": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdSha256Hash": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdSha256Hash2": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdShaSigma2": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdShaSigma3": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdShift": "231",
    "board.processor.switch.core.statIssuedInstType_0::SimdShiftAcc": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdSqrt": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdStridedLoad": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdStridedStore": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdUnitStrideFaultOnlyFirstLoad": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdUnitStrideLoad": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdUnitStrideMaskLoad": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdUnitStrideMaskStore": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdUnitStrideSegmentedLoad": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdUnitStrideSegmentedStore": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdUnitStrideStore": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdWholeRegisterLoad": "0",
    "board.processor.switch.core.statIssuedInstType_0::SimdWholeRegisterStore": "0",
    "board.processor.switch.core.statIssuedInstType_0::total": "254541303",
    "board.processor.switch.core.vecInstQueueReads": "0",
    "board.processor.switch.core.vecInstQueueWakeupAccesses": "0",
    "board.processor.switch.core.vecInstQueueWrites": "0",
    "simFreq": "1000000000000",
    "simTicks": "29799544293"
  },
  "timebase": {
    "actual_elapsed_cycles": 89488121,
    "cycle_scale": "0.999999",
    "roi_seconds": "0.029799544293",
    "total_cycles": "89488031.511879",
    "xml_clock_mhz": 3003
  }
}
''')

class CpuMappingTests(unittest.TestCase):
    def setUp(self):
        self.fixture = copy.deepcopy(FIXTURE)
        self.policy = default_policy()

    def build(self):
        return build_cpu(self.fixture["config"], self.fixture["stats"], self.policy, self.fixture["timebase"])

    def test_minimum_array_padding_keeps_logical_queue_and_events(self):
        before = copy.deepcopy(self.fixture)
        core, notes = self.build()
        evidence = next(n for n in notes if n["field"] == "instruction_buffer_size")
        self.assertEqual(self.fixture, before)
        self.assertEqual(self.fixture["config"]["board"]["processor"]["switch"][0]["core"]["fetchQueueSize"], 32)
        self.assertEqual(evidence["sources"]["logical_uops"], 32)
        self.assertEqual(evidence["sources"]["logical_bytes"], 128)
        self.assertEqual(evidence["sources"]["logical_bundles"], 8)
        self.assertEqual(core["params"]["instruction_buffer_size"], 16)
        self.assertEqual(evidence["sources"]["physical_slots"], 64)
        self.assertEqual(evidence["sources"]["physical_bytes"], 256)
        self.assertEqual(evidence["sources"]["event_count_scaling"], "none")
        self.assertEqual(core["stats"]["total_instructions"], 255742618)
        self.assertIn("cacti/const.h#L135", self.policy["source_references"]["cacti_minimum_array_rows"])

    def test_exact_native_time_and_unscaled_fu_activity(self):
        core, _ = self.build()
        cs = core["stats"]
        seconds = Decimal(cs["total_cycles"]) / (Decimal(core["params"]["clock_rate"]) * 1000000)
        self.assertEqual(seconds, Decimal("0.029799544293"))
        self.assertEqual(Decimal(cs["busy_cycles"]) + Decimal(cs["idle_cycles"]), Decimal(cs["total_cycles"]))
        self.assertEqual(cs["ialu_accesses"], 90936855)
        self.assertEqual(cs["mul_accesses"], 3679)
        self.assertEqual(cs["fpu_accesses"], 115478481)
        self.assertEqual(cs["cdb_alu_accesses"], 74698171)

    def test_missing_measured_stat_and_missing_zero_bin_fail(self):
        for suffix in ("rob.reads", "statIssuedInstType_0::FloatCmp"):
            with self.subTest(suffix=suffix):
                self.fixture = copy.deepcopy(FIXTURE)
                self.fixture["stats"].pop(CPU_PATH + "." + suffix)
                with self.assertRaisesRegex(ValueError, "Missing"):
                    self.build()

    def test_invalid_counter_and_unsupported_activity_fail(self):
        cases = [("rob.reads", "nan"), ("rob.reads", "-1"), ("rob.reads", "1.5"),
                 ("statIssuedInstType_0::IprAccess", "1"), ("statIssuedInstType_0::FutureOp", "1"),
                 ("executeStats0.numVecRegReads", "1")]
        for suffix, value in cases:
            with self.subTest(suffix=suffix, value=value):
                self.fixture = copy.deepcopy(FIXTURE)
                self.fixture["stats"][CPU_PATH + "." + suffix] = value
                with self.assertRaises(ValueError):
                    self.build()

    def test_changed_geometry_or_timebase_requires_review(self):
        self.fixture["config"]["board"]["processor"]["switch"][0]["core"]["issueWidth"] = 8
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.build()
        self.fixture = copy.deepcopy(FIXTURE)
        self.fixture["timebase"]["cycle_scale"] = "1"
        with self.assertRaisesRegex(ValueError, "scale"):
            self.build()
        self.fixture = copy.deepcopy(FIXTURE)
        self.policy["instruction_buffer_representation"]["minimum_physical_bundles"] = 8
        with self.assertRaisesRegex(ValueError, "policy"):
            self.build()

    def test_source_proven_suppression_is_explicit(self):
        _, notes = self.build()
        exclusions = next(n for n in notes if n["field"] == "coverage_exclusions")
        suppressed = exclusions["sources"]["source_suppressed_zero_counters"]
        self.assertEqual(len(suppressed), 4)
        self.assertTrue(all(v["inferred_value"] == 0 and "prereq(self)" in v["source_proof"] for v in suppressed.values()))
        self.assertGreater(exclusions["sources"]["unmodeled_nonzero_or_zero_event_counts"]["executeStats0.numCCRegWrites"], 0)


if __name__ == "__main__":
    unittest.main()
