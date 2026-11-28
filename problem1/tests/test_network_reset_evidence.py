"""Check reset evidence handling with the real dump layout and controlled probes.

The constructed probes exercise the checker; they are not a patched gem5 run.
"""

import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from evidence_files import evidence_path
from gem5_stats_reset import NETWORK, verify_network_reset
from gem5_measurement_contract import read_stat_blocks


EVIDENCE = os.environ.get("GEM5_EVIDENCE_TEST_DIR")


@unittest.skipUnless(EVIDENCE, "Set GEM5_EVIDENCE_TEST_DIR to the original gem5 evidence")
class NetworkResetEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.source = Path(EVIDENCE)
        self.temp = tempfile.TemporaryDirectory()
        self.output = Path(self.temp.name) / "stats.txt"
        self.events = json.loads(evidence_path(self.source, "gem5-event-record.json").read_text())
        self.events["events"][1]["network_reset_probe"] = "before_and_after"
        self.blocks = read_stat_blocks(self.source / "stats.txt")
        self.before = dict(self.blocks[0][0])
        self.before["finalTick"] = str(self.events["events"][1]["tick"])
        self.before["simTicks"] = self.before["finalTick"]
        self.after = dict(self.before)
        self.after["simTicks"] = "0"
        for key in list(self.after):
            if key.startswith(NETWORK + "."):
                if ".msg_count." in key or ".msg_byte." in key or ".msg_bytes." in key:
                    del self.after[key]  # pinned nozero vector/formula output
                elif key.endswith((".total_msg_count", ".total_msg_bytes", ".total_data_msg_bytes")):
                    self.after[key] = "0"  # unconditional scalars

    def tearDown(self):
        self.temp.cleanup()

    def run_check(self, before=None, after=None, roi=None):
        before = self.before if before is None else before
        after = self.after if after is None else after
        roi = self.blocks[0][0] if roi is None else roi
        def serialize(values):
            return ("---------- Begin Simulation Statistics ----------\n"
                    + "".join(key + " " + str(value) + "\n" for key, value in values.items())
                    + "---------- End Simulation Statistics   ----------\n")
        self.output.write_text(serialize(before) + serialize(after) + serialize(roi) + self.blocks[1][1])
        return verify_network_reset(self.output, self.events, self.source / "config.json")

    def test_zero_after_reset_and_correct_roi_selection(self):
        result = self.run_check()
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["roi_dump_index"], 2)
        self.assertEqual(result["throttle_count"], 25)
        self.assertEqual(result["totals"]["after"]["total_msg_count"], 0)

    def test_old_run_without_probes_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unique WORKBEGIN"):
            verify_network_reset(self.source / "stats.txt", self.events, self.source / "config.json")

    def test_uncleared_child_counter_is_rejected(self):
        after = dict(self.after)
        key = next(key for key in after if key.startswith(NETWORK) and key.endswith(".total_msg_count"))
        after[key] = "1"
        with self.assertRaisesRegex(ValueError, "did not reset"):
            self.run_check(after=after)

    def test_missing_zero_scalar_is_not_assumed_zero(self):
        after = dict(self.after)
        key = next(key for key in after if key.startswith(NETWORK) and key.endswith(".total_msg_bytes"))
        del after[key]
        with self.assertRaisesRegex(ValueError, "Missing"):
            self.run_check(after=after)

    def test_aggregate_mismatch_is_rejected(self):
        roi = dict(self.blocks[0][0])
        key = next(key for key in roi if key.startswith(NETWORK + ".msg_count."))
        roi[key] = str(int(roi[key]) + 1)
        with self.assertRaisesRegex(ValueError, "aggregate/throttle mismatch"):
            self.run_check(roi=roi)


if __name__ == "__main__":
    unittest.main()
