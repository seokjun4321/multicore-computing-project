"""Uncore regression checks for measured ROI data and router naming.

Set MCPAT_EVIDENCE_DIR to the corrected m2-blackscholes-c1w4-409eux8o directory.
Tests intentionally use real measurements instead of rebuilding an expected
fixture by the same formulas as the converter. The full evidence is not in Git.
"""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gem5_measurement_contract import read_stat_blocks
from mcpat_uncore_model import RUBY, _network_activity, build_uncore, default_policy


class UncoreEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        location = os.environ.get("MCPAT_EVIDENCE_DIR")
        if not location:
            raise unittest.SkipTest("MCPAT_EVIDENCE_DIR not supplied; corrected raw evidence required")
        root = Path(location)
        cls.config = json.loads((root / "config.json").read_text())
        cls.stats = read_stat_blocks(root / "stats.txt")[2][0]
        cls.timebase = {"xml_clock_mhz": 3003, "total_cycles": "89488031.511879",
                        "roi_seconds": "0.029799544293", "cycle_scale": "0.999999",
                        "actual_elapsed_cycles": 89488121}

    def build(self, *, config=None, stats=None, policy=None):
        return build_uncore(config if config is not None else self.config,
                            stats if stats is not None else self.stats,
                            policy if policy is not None else default_policy(), self.timebase)

    def test_corrected_real_roi_counts_and_parser_order(self):
        result = self.build()
        self.assertEqual([c["id"] for c in result["system_children"]],
                         ["system.L1Directory0", "system.L20", "system.NoC0", "system.mc",
                          "system.niu", "system.pcie", "system.flashc"])
        dcache = result["core_children"][1]["stats"]
        self.assertEqual(dcache, {"read_accesses": 34842275, "write_accesses": 8241792,
                                  "read_misses": 161754, "write_misses": 28140})
        directory, l2, noc, mc = result["system_children"][:4]
        self.assertEqual(directory["stats"]["read_accesses"], 592799)
        self.assertEqual(directory["stats"]["write_accesses"], 592799)
        self.assertEqual(l2["stats"]["read_accesses"], 168955)
        self.assertEqual(l2["stats"]["write_accesses"], 28140)
        self.assertEqual(noc["stats"]["total_accesses"], 3785949)
        self.assertEqual(mc["stats"], {"memory_reads": 2440, "memory_writes": 3079,
                                      "memory_accesses": 5519})
        self.assertEqual(mc["params"]["addressbus_width"], 48)
        self.assertEqual(result["system_params"]["homogeneous_L2Directories"], 0)
        self.assertEqual(result["system_params"]["homogeneous_L3s"], 0)
        self.assertEqual(result["system_children"][4]["params"]["number_units"], 0)
        self.assertEqual(result["system_children"][5]["params"]["number_units"], 0)
        self.assertEqual(result["system_children"][6]["params"]["number_flashcs"], 0)

    def test_missing_measured_count_fails_instead_of_becoming_zero(self):
        for field in ("board.memory.mem_ctrl.writeReqs", RUBY + "L1Cache_Controller.NP.Load",
                      RUBY + "Directory_Controller.M_DWR.Data",
                      RUBY + "network.routers4.throttle04.total_msg_count"):
            with self.subTest(field=field):
                damaged = dict(self.stats)
                del damaged[field]
                with self.assertRaisesRegex(ValueError, "required measured counter missing"):
                    self.build(stats=damaged)

    def test_negative_or_nonfinite_counter_fails(self):
        for value in ("-1", "NaN", "Infinity", "1.5"):
            with self.subTest(value=value):
                damaged = dict(self.stats)
                damaged["board.memory.mem_ctrl.readReqs"] = value
                with self.assertRaisesRegex(ValueError, "finite nonnegative integer"):
                    self.build(stats=damaged)

    def test_cache_demand_identity_corruption_fails(self):
        damaged = dict(self.stats)
        damaged[RUBY + "l1_controllers.L1Dcache.m_demand_accesses"] = "43084068"
        with self.assertRaisesRegex(ValueError, "do not sum"):
            self.build(stats=damaged)

    def test_unreviewed_multicore_upgrade_traffic_fails(self):
        damaged = dict(self.stats)
        damaged[RUBY + "L2Cache_Controller.SS.L1_UPGRADE"] = "1"
        with self.assertRaisesRegex(ValueError, "unreviewed L2 demand"):
            self.build(stats=damaged)

    def test_message_byte_mismatch_fails(self):
        damaged = dict(self.stats)
        damaged[RUBY + "network.msg_byte.Control"] = "3192177"
        with self.assertRaisesRegex(ValueError, "count/byte identity failed"):
            self.build(stats=damaged)

    def test_unreset_network_counter_fails(self):
        damaged = dict(self.stats)
        key = RUBY + "network.routers0.throttle00.total_msg_count"
        damaged[key] = str(int(damaged[key]) + 100000)
        with self.assertRaisesRegex(ValueError, "disagree with corrected per-throttle"):
            self.build(stats=damaged)

    def test_missing_topology_link_fails(self):
        damaged = deepcopy(self.config)
        damaged["board"]["cache_hierarchy"]["ruby_system"]["network"]["int_links"].pop()
        with self.assertRaisesRegex(ValueError, "directed full connection"):
            self.build(config=damaged)

    def test_undeclared_physical_policy_change_fails(self):
        policy = default_policy()
        policy["noc"]["flit_bits"] = 64
        with self.assertRaisesRegex(ValueError, "policy differs"):
            self.build(policy=policy)


class PaddedRouterActivityTests(unittest.TestCase):
    def setUp(self):
        path = RUBY + "network"
        self.network = {
            "path": path,
            "data_msg_size": 72,
            "routers": [{"path": f"{path}.routers{index:02d}"} for index in range(12)],
        }
        self.stats = {
            path + ".msg_count.Control": "2",
            path + ".msg_byte.Control": "16",
            path + ".msg_count.Response_Data": "3",
            path + ".msg_byte.Response_Data": "216",
            path + ".msg_count.Writeback_Data": "1",
            path + ".msg_byte.Writeback_Data": "72",
        }
        self.scalars = ("total_msg_count", "total_msg_bytes", "total_data_msg_bytes")
        for router in range(12):
            for port in range(12):
                self.set_throttle(router, port, (0, 0, 0))
        self.set_throttle(0, 0, (2, 16, 0))
        self.set_throttle(9, 11, (3, 216, 216))
        self.set_throttle(10, 1, (1, 72, 72))

    def throttle_prefix(self, router, port):
        return f"{self.network['path']}.routers{router}.throttle{port:02d}."

    def set_throttle(self, router, port, values):
        prefix = self.throttle_prefix(router, port)
        for key, value in zip(self.scalars, values):
            self.stats[prefix + key] = str(value)

    def test_uses_unpadded_stats_for_config_with_padded_router_paths(self):
        activity = _network_activity(self.stats, self.network, 128, sparse=True)
        self.assertEqual(activity["messages"], 6)
        self.assertEqual(activity["bytes"], 304)
        self.assertEqual(activity["data_payload_bytes"], 288)
        self.assertEqual(activity["forwarding_flit_equivalents"], 22)

    def test_missing_zero_port_group_fails_cardinality_check(self):
        prefix = self.throttle_prefix(8, 7)
        for key in self.scalars:
            del self.stats[prefix + key]
        with self.assertRaisesRegex(ValueError, "missing or duplicated: router throttle count"):
            _network_activity(self.stats, self.network, 128, sparse=True)

    def test_missing_throttle_scalar_fails_lookup(self):
        del self.stats[self.throttle_prefix(9, 11) + "total_data_msg_bytes"]
        with self.assertRaisesRegex(ValueError, r"required measured counter missing: .*routers9\.throttle11\.total_data_msg_bytes"):
            _network_activity(self.stats, self.network, 128, sparse=True)


if __name__ == "__main__":
    unittest.main()
