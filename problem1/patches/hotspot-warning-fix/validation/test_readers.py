#!/usr/bin/env python3
"""Targeted executable-level regression checks for the HotSpot warning patch."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("hotspot", type=Path)
parser.add_argument("baseline_steady", type=Path)
parser.add_argument("output_dir", type=Path)
args = parser.parse_args()
root = args.hotspot.resolve()
output = args.output_dir.resolve()
output.mkdir(parents=True, exist_ok=True)
example = root / "examples/example1"
checks = []

def invoke(name, changes=None, expected=0, message=None):
    opts = {
        "-c": "example.config", "-f": "ev6.flp", "-p": "gcc.ptrace",
        "-materials_file": "example.materials", "-model_type": "block",
        "-steady_file": str(output / (name + ".steady")),
    }
    opts.update(changes or {})
    cmd = [str(root / "hotspot")]
    for key, value in opts.items():
        cmd += [key, str(value)]
    result = subprocess.run(cmd, cwd=example, capture_output=True, text=True,
                            timeout=30)
    log = result.stdout + result.stderr
    (output / (name + ".log")).write_text(log)
    ok = result.returncode == expected and (message is None or message in log)
    checks.append({"name": name, "passed": ok, "exit": result.returncode,
                   "expected_exit": expected, "expected_message": message})
    if not ok:
        raise AssertionError(f"{name}: exit={result.returncode}\n{log}")
    return output / (name + ".steady")

steady = invoke("block_example1")
baseline_bytes = args.baseline_steady.read_bytes()
assert steady.read_bytes() == baseline_bytes, "Steady-state results differ"
checks.append({"name": "baseline_byte_identical", "passed": True,
               "sha256": hashlib.sha256(baseline_bytes).hexdigest()})

# Valid records with no final newline must still be processed by file scanners.
materials = output / "materials-no-final-newline.materials"
materials.write_bytes((example / "example.materials").read_bytes().rstrip(b"\r\n"))
assert invoke("materials_no_final_newline", {"-materials_file": materials}).read_bytes() == baseline_bytes
floorplan = output / "floorplan-no-final-newline.flp"
floorplan.write_bytes((example / "ev6.flp").read_bytes().rstrip(b"\r\n"))
assert invoke("floorplan_no_final_newline", {"-f": floorplan}).read_bytes() == baseline_bytes

incomplete_material = output / "incomplete.materials"
incomplete_material.write_text("silicon\nsolid\n130.0\n")
invoke("incomplete_material", {"-materials_file": incomplete_material}, 1,
       "incomplete material record")
incomplete_layer = output / "incomplete.lcf"
incomplete_layer.write_text("0\nY\nY\n")
invoke("incomplete_layer", {"-model_type": "grid", "-grid_rows": 16,
       "-grid_cols": 16, "-grid_layer_file": incomplete_layer},
       1, "incomplete layer configuration record")

# Reading a directory through stdio produces EISDIR on this Linux environment.
invoke("input_io_error", {"-materials_file": output}, 1,
       "failed to read input file")
empty_trace = output / "empty.ptrace"
empty_trace.write_bytes(b"")
invoke("missing_trace_header", {"-p": empty_trace}, 1,
       "not enough names in trace file")

# Initial temperature files are read only when transient output is requested.
short_trace = output / "one-sample.ptrace"
short_trace.write_bytes(b"".join((example / "gcc.ptrace").read_bytes().splitlines(keepends=True)[:2]))
truncated = output / "short.init"
truncated.write_bytes(b"".join(baseline_bytes.splitlines(keepends=True)[:-1]))
transient = {"-p": short_trace, "-o": output / "transient.ttrace"}
invoke("missing_temperature_row", {**transient, "-init_file": truncated}, 1,
       "not enough lines in temperature file")
extra = output / "extra.init"
extra.write_bytes(baseline_bytes + b"extra 300")
invoke("extra_temperature_row_without_newline", {**transient, "-init_file": extra},
       1, "too many lines in temperature file")
valid_init = output / "no-newline.init"
valid_init.write_bytes(baseline_bytes.rstrip(b"\r\n"))
invoke("valid_temperature_without_final_newline", {**transient, "-init_file": valid_init})

blocks = {line.split()[0] for line in (example / "ev6.flp").read_text().splitlines()
          if line.strip() and not line.lstrip().startswith("#")}
temps = {name: float(value) for name, value in
         (line.split() for line in steady.read_text().splitlines()) if name in blocks}
assert len(temps) == len(blocks) == 30
hottest = max(temps, key=temps.get)
report = {"checks": checks, "passed": len(checks), "failed": 0,
          "silicon_blocks": len(temps), "steady_rows": len(steady.read_text().splitlines()),
          "hottest_block": hottest, "maximum_kelvin": temps[hottest],
          "maximum_celsius": round(temps[hottest] - 273.15, 2)}
(output / "reader-results.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
