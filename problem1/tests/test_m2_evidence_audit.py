"""Regression checks using the original, separately supplied M2 evidence.

Fixture: m2-blackscholes-c1w4-zr663fqw from the user's original evidence ZIP.
Set M2_EVIDENCE_TEST_DIR to that extracted original result directory, then run:
python3 -m unittest discover -s problem1/tests -p 'test_m2_evidence_audit.py'
The large simulation outputs are intentionally not committed as test fixtures.
Every mutation below affects a temporary copy, never the original evidence.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_m2_evidence import audit_evidence, main
from m2_contract import read_stat_blocks, sha256
from gem5_stats_reset import (
    GEM5_COMMIT, NETWORK, PATCH, PATCHED_SHA256, PATCH_SHA256, SOURCE,
    verify_network_reset,
)


FIXTURE = os.environ.get("M2_EVIDENCE_TEST_DIR")


@unittest.skipUnless(FIXTURE, "Set M2_EVIDENCE_TEST_DIR to a real M2 evidence folder")
class M2EvidenceAudit(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.evidence = self.directory / "evidence"
        shutil.copytree(Path(FIXTURE), self.evidence)

    def tearDown(self):
        self.temp.cleanup()

    def rewrite_summary(self, change):
        path = self.evidence / "m2_summary.json"
        summary = json.loads(path.read_text())
        change(summary)
        path.write_text(json.dumps(summary))

    def failed_check(self, name):
        report = audit_evidence(self.evidence)
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["power_valid"])
        self.assertTrue(any(check["name"] == name and check["status"] == "FAIL"
                            for check in report["checks"]), report["errors"])
        return report

    def corrected_metadata_fixture(self):
        """Synthetic reset probes/metadata over a real fixture; not a gem5 run."""
        event_path = self.evidence / "m2_event_record.json"
        events = json.loads(event_path.read_text())
        events["events"][1]["network_reset_probe"] = "before_and_after"
        event_path.write_text(json.dumps(events))
        (self.evidence / "m2_events.jsonl").write_text(
            "".join(json.dumps(event) + "\n" for event in events["events"]))
        begin = events["events"][1]["tick"]
        stats_path = self.evidence / "stats.txt"
        original_blocks = read_stat_blocks(stats_path)

        def probe_dump(after):
            lines = []
            for line in original_blocks[0][1].splitlines(keepends=True):
                fields = line.split(maxsplit=2)
                if len(fields) < 2 or line.startswith("---"):
                    lines.append(line)
                    continue
                key, value = fields[:2]
                if key == "finalTick":
                    value = str(begin)
                elif key == "simTicks":
                    value = "0" if after else str(begin)
                elif key == "simSeconds":
                    value = "0" if after else str(begin / 1e12)
                elif after and key != "simFreq":
                    value = "0"
                lines.append(key + " " + value + (" " + fields[2].rstrip() if len(fields) > 2 else "") + "\n")
            return "".join(lines)

        stats_path.write_text(probe_dump(False) + probe_dump(True)
                              + "".join(raw for _, raw in original_blocks))
        host_path = self.evidence / "host_run.json"
        host = json.loads(host_path.read_text())
        manifest = {
            "schema_version": 1, "status": "BUILT", "gem5_source_head": GEM5_COMMIT,
            "patch_sha256": PATCH_SHA256, "patched_source_sha256": PATCHED_SHA256,
            "gem5_binary_sha256": host["gem5_binary_sha256"],
            "architecture_parameters_changed": False,
        }
        script = Path(__file__).resolve().parents[1] / "scripts/gem5_stats_reset.py"
        extras = [
            ("07-gem5_stats_reset.py", "scripts/gem5_stats_reset.py", script.read_bytes()),
            ("08-gem5-simple-network-stats-reset.patch", "patches/gem5-simple-network-stats-reset.patch", PATCH.read_bytes()),
            ("09-gem5-stats-reset-build.json", "external/gem5-stats-reset-build.json", json.dumps(manifest).encode()),
        ]
        for filename, original, contents in extras:
            path = self.evidence / "inputs" / filename
            path.write_bytes(contents)
            host["input_sha256"]["/recorded/project/problem1/" + original] = sha256(path)
        host["statistics_reset_build"] = manifest
        host["gem5_tracked_changes"] = SOURCE
        host_path.write_text(json.dumps(host))
        proof = verify_network_reset(stats_path, events, self.evidence / "config.json")
        (self.evidence / "m2_network_reset_check.json").write_text(json.dumps(proof))

        def update(summary):
            summary["event_record"] = events
            summary["roi_measurement"]["statistics_dump_index"] = 2
            summary["roi_measurement"]["total_statistics_dumps"] = 4
            summary["network_reset_check"] = proof
            summary["network_roi_activity_valid"] = True
        self.rewrite_summary(update)

    def test_corrected_metadata_and_runtime_probe_are_recomputed(self):
        self.corrected_metadata_fixture()
        report = audit_evidence(self.evidence)
        self.assertEqual(report["status"], "PASS", report["errors"])
        self.assertTrue(report["readiness"]["noc_roi_activity_valid"])
        self.assertTrue(report["raw_network_diagnostics"]["forwarding_totals_roi_valid"])
        self.assertFalse(report["power_valid"])
        self.assertFalse(report["raw_network_diagnostics"]["mcpat_mapping_valid"])

    def test_corrected_claim_without_build_and_runtime_proof_is_rejected(self):
        self.rewrite_summary(lambda summary: summary.update(network_roi_activity_valid=True))
        self.failed_check("corrected_network_reset_proof")

    def test_changed_build_binary_identity_is_rejected_with_consistent_snapshot_hash(self):
        self.corrected_metadata_fixture()
        manifest_path = self.evidence / "inputs/09-gem5-stats-reset-build.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["gem5_binary_sha256"] = "a" * 64
        manifest_path.write_text(json.dumps(manifest))
        host_path = self.evidence / "host_run.json"
        host = json.loads(host_path.read_text())
        host["statistics_reset_build"] = manifest
        host["input_sha256"]["/recorded/project/problem1/external/gem5-stats-reset-build.json"] = sha256(manifest_path)
        host_path.write_text(json.dumps(host))
        report = self.failed_check("corrected_network_reset_proof")
        self.assertTrue(any("binary hash differs" in error for error in report["errors"]))

    def test_nonzero_after_reset_counter_is_rejected(self):
        self.corrected_metadata_fixture()
        path = self.evidence / "stats.txt"
        after_values, after_raw = read_stat_blocks(path)[1]
        name = next(key for key in after_values
                    if key.startswith(NETWORK + ".routers") and key.endswith(".total_msg_count"))
        changed = re.sub(r"^" + re.escape(name) + r"\s+0(?=\s)",
                         name + " 1", after_raw, count=1, flags=re.MULTILINE)
        self.assertNotEqual(changed, after_raw)
        path.write_text(path.read_text().replace(after_raw, changed, 1))
        report = self.failed_check("corrected_network_reset_proof")
        self.assertTrue(any("did not reset" in error for error in report["errors"]))

    def test_real_evidence_recomputes_metrics_and_separates_power_readiness(self):
        report = audit_evidence(self.evidence)
        self.assertEqual(report["status"], "PASS", report["errors"])
        self.assertEqual(report["roi_measurement"]["roi_ticks"], 29798173998)
        self.assertEqual(report["roi_measurement"]["statistics_dump_index"], 0)
        self.assertEqual(report["timebases"]["roi_elapsed_cycles"], 89484006)
        self.assertEqual(report["timebases"]["o3_numCycles"], 89386673)
        self.assertEqual(report["timebases"]["o3_quiesceCycles"], 97333)
        self.assertFalse(report["power_valid"])
        self.assertFalse(report["readiness"]["mcpat_xml_ready"])
        self.assertTrue(report["readiness"]["ready_for_mapping_review"])
        self.assertNotIn("ruby_network", report["raw_activity"])
        self.assertFalse(report["raw_network_diagnostics"]["mcpat_mapping_valid"])
        self.assertFalse(any(".power_state." in key for values in report["raw_activity"].values()
                             if isinstance(values, dict) for key in values))

    def test_changed_input_snapshot_is_rejected(self):
        path = self.evidence / "inputs/02-m2_guest_blackscholes.sh"
        path.write_bytes(path.read_bytes() + b"\n# altered snapshot\n")
        self.failed_check("input_snapshot_hashes_and_requested_metadata")

    def test_additional_declared_snapshot_is_checked_without_executing_it(self):
        path = self.evidence / "inputs/07-extra-test.py"
        path.write_text("raise RuntimeError('This archived file must never execute')\n")
        host_path = self.evidence / "host_run.json"
        host = json.loads(host_path.read_text())
        host["input_sha256"]["/recorded/project/problem1/scripts/extra-test.py"] = sha256(path)
        host_path.write_text(json.dumps(host))
        report = audit_evidence(self.evidence)
        self.assertEqual(report["status"], "PASS", report["errors"])
        self.assertEqual(len(report["provenance"]["input_snapshots"]), 8)
        self.assertFalse(report["raw_network_diagnostics"]["mcpat_mapping_valid"])
        path.write_bytes(path.read_bytes() + b"# changed\n")
        self.failed_check("input_snapshot_hashes_and_requested_metadata")

    def test_final_dump_cannot_be_substituted_even_with_updated_hash(self):
        final_dump = read_stat_blocks(self.evidence / "stats.txt")[-1][1]
        path = self.evidence / "roi_stats.txt"
        path.write_text(final_dump)
        self.rewrite_summary(lambda summary: summary["roi_measurement"].update(
            roi_stats_sha256=sha256(path)))
        self.failed_check("unique_roi_bytes_hash_and_summary_metrics")

    def test_changed_summary_counter_is_rejected(self):
        self.rewrite_summary(lambda summary: summary["roi_measurement"]["cpus"][0].update(
            architectural_instructions=136086960))
        self.failed_check("unique_roi_bytes_hash_and_summary_metrics")

    def test_changed_ini_parameter_is_rejected(self):
        path = self.evidence / "config.ini"
        text = path.read_text()
        self.assertEqual(text.count("\nissueWidth=4\n"), 1)
        path.write_text(text.replace("\nissueWidth=4\n", "\nissueWidth=5\n"))
        self.failed_check("config_json_ini_consistency")

    def test_cli_refuses_overwrite_and_does_not_change_evidence(self):
        before = {str(path.relative_to(self.evidence)): sha256(path)
                  for path in self.evidence.rglob("*") if path.is_file()}
        output = self.directory / "audit.json"
        arguments = ["--evidence-dir", str(self.evidence), "--output", str(output)]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(arguments), 0)
            first = output.read_bytes()
            self.assertEqual(main(arguments), 2)
            self.assertEqual(output.read_bytes(), first)
        after = {str(path.relative_to(self.evidence)): sha256(path)
                 for path in self.evidence.rglob("*") if path.is_file()}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
