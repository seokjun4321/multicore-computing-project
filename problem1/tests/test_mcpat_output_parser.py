"""Power-reporting failures: duplicate hierarchy, leakage policy and precision."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mcpat_output_parser import parse_mcpat_output


OUTPUT = """McPAT (version 1.3 of Feb, 2015) results (current print level is 5)
Processor:
  Area = 10 mm^2
  Peak Power = 23 W
  Total Leakage = 3 W
  Peak Dynamic = 20 W
  Subthreshold Leakage = 2 W
  Gate Leakage = 1 W
  Runtime Dynamic = 5 W

  Total Cores: 1 cores
  Device Type= ITRS high performance device type
    Area = 7 mm^2
    Peak Dynamic = 15 W
    Subthreshold Leakage = 1.5 W
    Gate Leakage = 0.7 W
    Runtime Dynamic = 3 W

  Total L2s:
    Area = 3 mm^2
    Peak Dynamic = 5 W
    Subthreshold Leakage = 0.5 W
    Gate Leakage = 0.3 W
    Runtime Dynamic = 2 W
*****************************************************************************************
Core:
      Area = 7 mm^2
      Peak Dynamic = 15 W
      Subthreshold Leakage = 1.5 W
      Gate Leakage = 0.7 W
      Runtime Dynamic = 3 W
      Instruction Fetch Unit:
        Area = 2 mm^2
        Subthreshold Leakage = 0.4 W
        Gate Leakage = 0.2 W
        Runtime Dynamic = 1 W
          Instruction Cache:
            Area = 1 mm^2
            Subthreshold Leakage = 0.2 W
            Gate Leakage = 0.1 W
            Runtime Dynamic = 0.5 W
      Memory Management Unit:
        Area = 1 mm^2
        Subthreshold Leakage = 0.1 W
        Runtime Dynamic = 0.2 W
      Integer ALUs (Count: 4 ):
        Area = 0.1 mm^2
        Subthreshold Leakage = 0.01 W
        Gate Leakage = 0.001 W
        Runtime Dynamic = 0.02 W
*****************************************************************************************
L2
      Area = 3 mm^2
      Subthreshold Leakage = 0.5 W
      Gate Leakage = 0.3 W
      Runtime Dynamic = 2 W
"""


class McpatOutputTests(unittest.TestCase):
    def test_runtime_power_and_exact_roi_energy_do_not_double_count_children(self):
        parsed = parse_mcpat_output(OUTPUT, "0.029799544293")
        self.assertEqual(parsed["processor"]["average_power_w"], 8)
        self.assertEqual(parsed["processor"]["energy_j"], 0.238396354344)
        self.assertNotEqual(parsed["processor"]["average_power_w"], 23)
        self.assertTrue(parsed["timing_warning_free"])
        self.assertIsNone(parsed["timing_constraints_satisfied"])
        core = parsed["components"][1]
        self.assertEqual(core["children"][0]["children"][0]["name"], "Instruction Cache")
        self.assertEqual(core["children"][2]["name"], "Integer ALUs (Count: 4 )")
        self.assertNotIn("gate_leakage_w", core["children"][1]["metrics"])

    def test_bad_numbers_or_roi_are_rejected(self):
        for token in ("nan", "inf", "-1", "1e999"):
            with self.subTest(token=token), self.assertRaises(ValueError):
                parse_mcpat_output(OUTPUT.replace("Runtime Dynamic = 5 W", "Runtime Dynamic = " + token + " W", 1), 1)
        for duration in (0, -1, float("nan"), float("inf"), True):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                parse_mcpat_output(OUTPUT, duration)

    def test_wrong_total_leakage_or_component_sum_rejected(self):
        for old, new in (("Total Leakage = 3 W", "Total Leakage = 4 W"),
                         ("Runtime Dynamic = 5 W", "Runtime Dynamic = 6 W"),
                         ("Area = 10 mm^2", "Area = 11 mm^2")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                parse_mcpat_output(OUTPUT.replace(old, new, 1), 1)

    def test_missing_or_duplicate_top_metrics_and_multiple_processor_rejected(self):
        cases = [OUTPUT.replace("  Gate Leakage = 1 W\n", "", 1),
                 OUTPUT.replace("  Gate Leakage = 1 W\n", "  Gate Leakage = 1 W\n  Gate Leakage = 1 W\n", 1),
                 OUTPUT + OUTPUT]
        for case in cases:
            with self.subTest(case=case[:20]), self.assertRaises(ValueError):
                parse_mcpat_output(case, 1)

    def test_timing_warning_from_stdout_is_visible(self):
        parsed = parse_mcpat_output("Warning: L2 array structure cannot satisfy latency constraint.\n" + OUTPUT, 1)
        self.assertFalse(parsed["timing_constraints_satisfied"])
        self.assertFalse(parsed["timing_warning_free"])
        self.assertEqual(len(parsed["timing_constraint_warnings"]), 1)

    def test_long_channel_and_power_gating_contract_is_enforced(self):
        for marker in ("Using Long Channel Devices When Appropriate\n",
                       "Subthreshold Leakage with power gating = 0.2 W\n"):
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                parse_mcpat_output(marker + OUTPUT, 1)

    def test_printed_rounding_allowed_but_not_arbitrary_percentage(self):
        rounded = OUTPUT.replace("Total Leakage = 3 W", "Total Leakage = 3.00001 W", 1)
        # Sum of one printed parent and its two operands can straddle one ULP.
        parsed = parse_mcpat_output(rounded, 1)
        self.assertEqual(parsed["processor"]["static_leakage_w"], 3)
        with self.assertRaises(ValueError):
            parse_mcpat_output(rounded.replace("Total Leakage = 3.00001 W", "Total Leakage = 3.0001 W", 1), 1)


if __name__ == "__main__":
    unittest.main()
