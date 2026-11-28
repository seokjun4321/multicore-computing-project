"""Regression tests for selective retries and the matrix rollup."""
import csv
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_experiments as runner


EIGHT_CORE_CASE = "blackscholes_c8_w4"
OTHER_CASE = "canneal_c4_w4"


class MatrixResumeTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        _, self.cases = runner.load_matrix()

    def test_public_case_names_preserve_all_published_result_ids(self):
        names = runner.case_names(self.cases)
        public = {name: key for name, key in names.items() if name != key}
        self.assertEqual(len(public), 20)
        self.assertEqual(set(public.values()), set(self.cases))
        self.assertEqual(public["blackscholes_1core_width4"], "blackscholes_c1_w4")
        for key in self.cases:
            self.assertEqual(names[key], key)

    def passing_stage(self, stage, directory, case, previous, profile, inputs):
        metrics = {
            "gem5": {"roi_seconds": 1.0, "architectural_ipc": 1.5},
            "mcpat": {"runtime_dynamic_w": 3.0, "static_leakage_w": 2.0, "average_power_w": 5.0},
            "hotspot": {"steady_state_temperature_c": 49.0, "peak_silicon_block": "core0_logic"},
        }
        index = runner.STAGES.index(stage)
        prior = runner.STAGES[index - 1]
        return {
            "status": "PASS",
            "directory": str(directory),
            "artifacts_sha256": {},
            "dependencies_sha256": inputs,
            "predecessor_sha256": previous[prior]["artifacts_sha256"] if index else None,
            "metrics": metrics[stage],
            "model_assumptions": {},
        }

    def seed_failure(self, case_id, failing_stage, message):
        case = self.cases[case_id]
        attempt = self.root / case_id / "attempt-20000101T000000000000Z-test"
        attempt.mkdir(parents=True)
        manifest = attempt / "manifest.json"
        stages = {}
        for stage in runner.STAGES[:runner.STAGES.index(failing_stage)]:
            stages[stage] = {
                **self.passing_stage(stage, attempt / stage, case, stages, {}, {}),
                "manifest": str(manifest),
            }
        stages[failing_stage] = {
            "status": "FAIL",
            "error": message,
            "directory": str(attempt / failing_stage),
            "command": ["fixture"],
            "host_elapsed_seconds": 1.0,
        }
        runner.write_json(manifest, {"schema_version": 1, "status": "failed", "case": case, "stages": stages})
        return manifest

    def run_selected(self, case_id, *, stop_after="hotspot", returncode=0, missing_power_tool=False):
        argv = [
            str(runner.__file__), "--run", "--case", case_id, "--stop-after", stop_after,
            "--results-dir", str(self.root),
        ]
        with (
            patch.object(sys, "argv", argv),
            patch.object(runner, "runtime_inputs", side_effect=lambda stage, profile:
                         {"external/mcpat/mcpat": None} if stage == "mcpat" and missing_power_tool else {}),
            patch.object(runner, "stage_record", side_effect=self.passing_stage),
            patch.object(runner.subprocess, "run", return_value=subprocess.CompletedProcess([], returncode)) as run,
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            status = runner.main()
        return status, run

    def test_missing_downstream_tool_stops_full_run_before_simulation(self):
        status, run = self.run_selected(OTHER_CASE, missing_power_tool=True)
        self.assertNotEqual(status, 0)
        run.assert_not_called()
        self.assertFalse((self.root / OTHER_CASE).exists())

    def test_performance_only_run_does_not_require_power_tool(self):
        status, run = self.run_selected(OTHER_CASE, stop_after="gem5", missing_power_tool=True)
        self.assertEqual(status, 0)
        self.assertEqual(run.call_count, 1)

    def read_row(self, case_id):
        summary = runner.read(self.root / "summary.json")
        row = next(row for row in summary["rows"] if row["id"] == case_id)
        with (self.root / "summary.csv").open(encoding="utf-8", newline="") as handle:
            csv_row = next(row for row in csv.DictReader(handle) if row["id"] == case_id)
        self.assertEqual(csv_row["status"], row["status"])
        self.assertEqual(csv_row["error"], row.get("error", ""))
        return row

    def test_successful_selective_run_preserves_unrelated_failure(self):
        message = "gem5: native bootstrap failed"
        self.seed_failure(EIGHT_CORE_CASE, "gem5", message)

        status, run = self.run_selected("canneal_4core_width4")

        self.assertEqual(status, 0)
        self.assertEqual(run.call_count, 3)
        self.assertEqual(self.read_row(OTHER_CASE)["status"], "complete")
        failed_row = self.read_row(EIGHT_CORE_CASE)
        self.assertEqual(failed_row["status"], "failed")
        self.assertEqual(failed_row["error"], message)

    def test_retry_clears_failure_after_successful_validation_of_failed_stage(self):
        old_manifest = self.seed_failure(EIGHT_CORE_CASE, "mcpat", "mcpat: prior power stage failed")
        old_bytes = old_manifest.read_bytes()

        status, run = self.run_selected(EIGHT_CORE_CASE)

        self.assertEqual(status, 0)
        self.assertEqual(run.call_count, 2)
        row = self.read_row(EIGHT_CORE_CASE)
        self.assertEqual(row["status"], "complete")
        self.assertNotIn("error", row)
        self.assertEqual(old_manifest.read_bytes(), old_bytes)

    def test_stop_after_earlier_stage_retains_later_failure(self):
        message = "hotspot: steady-state solve failed"
        self.seed_failure(EIGHT_CORE_CASE, "hotspot", message)

        status, run = self.run_selected(EIGHT_CORE_CASE, stop_after="gem5")

        self.assertEqual(status, 0)
        run.assert_not_called()
        row = self.read_row(EIGHT_CORE_CASE)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error"], message)
        self.assertEqual(set(row["evidence"]), {"gem5", "mcpat"})

    def test_new_failure_in_selected_case_sets_nonzero_exit_status(self):
        status, run = self.run_selected(EIGHT_CORE_CASE, returncode=2)

        self.assertEqual(status, 1)
        run.assert_called_once()
        row = self.read_row(EIGHT_CORE_CASE)
        self.assertEqual(row["status"], "failed")
        self.assertIn("gem5: exit code 2", row["error"])
