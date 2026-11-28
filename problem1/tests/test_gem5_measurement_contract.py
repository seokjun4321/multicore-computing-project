"""Focused regressions for wrong ROI selection and false success reporting.

These synthetic records do not constitute a gem5 or PARSEC execution test.
Run: python3 -m unittest discover -s problem1/tests -p 'test_gem5_measurement_contract.py'
"""

import copy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gem5_measurement_contract import select_roi_stats, validate_events
from run_gem5_workload import REQUIRED_GUEST_CHECKS, guest_errors, inspect_guest


CPU = "board.processor.switch0.core"
EVENTS = {
    "status": "COMPLETE",
    "active_cpu_types": ["BaseO3CPU"],
    "active_cpu_python_classes": ["X86O3CPU"],
    "active_cpu_paths": [CPU],
    "active_memory_mode": "timing",
    "events": [
        {"event": "EXIT", "tick": 1000, "code": 0, "action": "SWITCH_TO_O3", "switch_complete_tick": 1100},
        {"event": "WORKBEGIN", "tick": 2000, "code": 0, "action": "RESET_STATS"},
        {"event": "WORKEND", "tick": 5000, "code": 0, "action": "DUMP_STATS"},
        {"event": "EXIT", "tick": 8000, "code": 0, "action": "FINISH"},
    ],
}


def block(final_tick, elapsed_tick, instructions=120, operations=220):
    return "\n".join([
        "---------- Begin Simulation Statistics ----------",
        "finalTick {}".format(final_tick), "simTicks {}".format(elapsed_tick),
        "simFreq 1000000000000", "simSeconds 0.000000", "simInsts 110",
        CPU + ".numCycles 90", CPU + ".commitStats0.numInsts " + str(instructions),
        CPU + ".commitStats0.numOps " + str(operations),
        # Legitimate unused stats may be nan. Only required counters are checked.
        "unrelated_unused_ratio nan",
        "---------- End Simulation Statistics ----------", "",
    ])


def good_console():
    lines = ["WORKLOAD_GUEST_BEGIN", "WORKLOAD_SWITCH_REQUEST=1"]
    lines.extend("WORKLOAD_CHECK\t{}\tPASS\tfixture".format(name) for name in sorted(REQUIRED_GUEST_CHECKS))
    info = {"worker_count": "1", "build_configuration": "gcc-hooks", "input_size": "simsmall",
            "benchmark_argc": "4", "benchmark_argv_1": "1",
            "benchmark_argv_2": "in_4K.txt", "benchmark_argv_3": "prices.txt"}
    lines.extend("WORKLOAD_INFO\t{}\t{}".format(key, value) for key, value in info.items())
    for key in ("binary:sha256", "hooks_library:sha256", "runconf:sha256", "input_archive:sha256",
                "input_file:sha256", "parsec_version:sha256", "output_sha256"):
        lines.append("WORKLOAD_INFO\t{}\t{}".format(key, "a" * 64))
    lines.extend(["WORKLOAD_BENCHMARK_EXIT_CODE=0", "WORKLOAD_GUEST_ERROR_COUNT=0", "WORKLOAD_GUEST_STATUS=PASS", "WORKLOAD_GUEST_END"])
    return "\n".join(lines) + "\n"


class Gem5MeasurementContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def stats(self, text):
        path = self.directory / "stats.txt"
        path.write_text(text)
        return select_roi_stats(path, EVENTS)

    def console(self, text):
        path = self.directory / "console.device"
        path.write_text(text)
        return guest_errors(inspect_guest(path))

    def test_selects_roi_not_postprocessing_dump(self):
        metrics, raw = self.stats(block(5000, 3000) + block(8000, 6000, 200, 400))
        self.assertEqual(metrics["statistics_dump_index"], 0)
        self.assertEqual(metrics["roi_seconds"], 3e-9)
        self.assertIn("finalTick 5000", raw)
        self.assertNotIn("finalTick 8000", raw)
        self.assertEqual(metrics["cpus"][0]["architectural_instructions"], 120)
        self.assertEqual(metrics["cpus"][0]["retired_operations"], 220)

    def test_rejects_wrong_reset_even_with_right_end(self):
        with self.assertRaisesRegex(ValueError, "exactly one dump"):
            self.stats(block(5000, 4000))

    def test_rejects_ambiguous_duplicate_roi_dump(self):
        with self.assertRaisesRegex(ValueError, "exactly one dump"):
            self.stats(block(5000, 3000) * 2)

    def test_rejects_nonfinite_required_counter(self):
        with self.assertRaisesRegex(ValueError, "Invalid statistic"):
            self.stats(block(5000, 3000, instructions="nan"))

    def test_missing_workend_is_not_a_partial_success(self):
        events = copy.deepcopy(EVENTS)
        del events["events"][2]
        with self.assertRaisesRegex(ValueError, "event order"):
            validate_events(events)

    def test_wrong_active_cpu_is_rejected(self):
        events = copy.deepcopy(EVENTS)
        events["active_cpu_python_classes"] = ["X86KvmCPU"]
        with self.assertRaisesRegex(ValueError, "O3 core"):
            validate_events(events)

    def test_good_guest(self):
        self.assertEqual(self.console(good_console()), [])

    def test_actual_nonzero_benchmark_rc_is_rejected(self):
        text = good_console().replace("WORKLOAD_BENCHMARK_EXIT_CODE=0", "WORKLOAD_BENCHMARK_EXIT_CODE=7")
        self.assertTrue(self.console(text))

    def test_late_serial_failure_overrides_pass_marker(self):
        self.assertTrue(self.console(good_console() + "WORKLOAD_CHECK\tfinal_serial_drain\tFAIL\tdrain failed\n"))

    def test_duplicate_and_missing_checks_are_rejected(self):
        text = good_console().replace("WORKLOAD_CHECK\toutput_data\tPASS\tfixture\n", "")
        self.assertTrue(self.console(text))
        self.assertTrue(self.console(good_console() + "WORKLOAD_CHECK\toutput_data\tPASS\tduplicate\n"))


if __name__ == "__main__":
    unittest.main()
