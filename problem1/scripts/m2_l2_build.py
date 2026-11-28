#!/usr/bin/env python3
"""Prepare and authenticate the experimental L2 pipeline gem5 binary.

Only the pinned MESI L2 protocol file is patched. An existing network stats
reset fix remains in place. This is a build/provenance gate, NOT a timing test.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
GEM5 = ROOT / "external" / "gem5"
GEM5_BIN = GEM5 / "build" / "X86" / "gem5.opt"
SOURCE = GEM5 / "src" / "mem" / "ruby" / "protocol" / "MESI_Two_Level-L2cache.sm"
SWITCH_SOURCE = GEM5 / "src" / "mem" / "ruby" / "network" / "simple" / "Switch.cc"
PATCH = ROOT / "patches" / "gem5-mesi-l2-pipelined-hit.patch"
CURRENT = ROOT / "results" / "l2-pipeline-build-current.json"
HEAD = "b9da2bfe1e21f6efa2730edd4e80e58c5d965458"
SOURCE_BEFORE = "9afa3b4ddd4b9dd058da6d5b133567d1f5019959822e6843e8242251d09843af"
SOURCE_AFTER = "a574344483dfc7a0a154409fc1200e146358991dbfd116bc418c6c4ba4d4c53e"
PATCH_SHA = "a048964028a024bb6e880d677a59e6765116db9f5d6e8552c289a55c2806b3ae"
SWITCH_AFTER = "40beeecaf0c10fe38e2d881a3a8916084f2bfbacf9d6495c7d475c5999d2accd"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def head():
    p = subprocess.run(["git", "-C", str(GEM5), "rev-parse", "HEAD"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    require(p.returncode == 0 and p.stdout.strip() == HEAD,
            "gem5 source HEAD changed: " + p.stderr.strip())


def prepare_source(apply=False):
    head()
    require(sha(PATCH) == PATCH_SHA, "L2 patch hash differs from vetted bundle")
    require(sha(SWITCH_SOURCE) == SWITCH_AFTER,
            "Network forwarding stats reset fix is missing or changed")
    digest = sha(SOURCE)
    if digest == SOURCE_BEFORE:
        if not apply:
            return "L2_PATCH_NOT_YET_APPLIED"
        cmd = ["git", "-C", str(GEM5), "apply", "--check", str(PATCH)]
        subprocess.run(cmd, check=True)
        cmd.remove("--check")
        subprocess.run(cmd, check=True)
        require(sha(SOURCE) == SOURCE_AFTER, "L2 patch did not generate expected source")
        return "L2_PATCH_APPLIED"
    require(digest == SOURCE_AFTER,
            "MESI L2 source has unknown edits: do not overwrite or force-apply")
    return "L2_PATCH_ALREADY_PRESENT"


def verify_l2_build_manifest(binary=GEM5_BIN):
    """Fail closed on stale binary, modified sources, or wrong build lineage."""
    require(CURRENT.is_file(), "No completed L2 binary manifest; run --apply-and-build first")
    info = json.loads(CURRENT.read_text())
    require(info.get("schema_version") == 1 and
            info.get("purpose") == "project1-l2-pipelined-mesi-pilot" and
            info.get("source_head") == HEAD and
            info.get("source_sha256") == SOURCE_AFTER and
            info.get("switch_sha256") == SWITCH_AFTER and
            info.get("patch_sha256") == PATCH_SHA, "Untrusted L2 build manifest")
    prepare_source(apply=False)
    require(sha(binary) == info.get("gem5_binary_sha256"),
            "gem5 binary hash differs from the completed L2 build")
    # A build manifest and matching hashes are provenance evidence, not
    # mathematical proof that a compiler generated a particular binary.
    return info


def build(jobs):
    status = prepare_source(apply=True)
    (ROOT / "results").mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="l2-pipeline-build-", dir=ROOT / "results"))
    logfile = folder / "build.log"
    started = time.monotonic()
    cmd = ["scons", "build/X86/gem5.opt", "-j" + str(jobs)]
    print("BUILD_COMMAND=" + " ".join(cmd), flush=True)
    print("SOURCE_PATCH_STATUS=" + status, flush=True)
    print("BUILD_LOG=" + str(logfile), flush=True)
    with logfile.open("w", encoding="utf-8") as out:
        proc = subprocess.Popen(cmd, cwd=GEM5, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                bufsize=1)
        for line in proc.stdout:
            out.write(line)
            out.flush()
            # Preserve full compiler output, including interactive SCons hook prompts.
            print(line.rstrip(), flush=True)
        rc = proc.wait()
    require(rc == 0 and "scons: done building targets." in logfile.read_text(),
            "L2 experimental gem5 build failed; original binary/manifest not overridden")
    build_info = subprocess.run([str(GEM5_BIN), "--build-info"],
                                capture_output=True, text=True)
    require(build_info.returncode == 0 and "gem5 version 24.1.0.3" in build_info.stdout,
            "Unexpected binary build-info after compilation")
    (folder / "build-info.txt").write_text(build_info.stdout)
    manifest = {
        "schema_version": 1, "purpose": "project1-l2-pipelined-mesi-pilot",
        "status": "COMPLETE", "built_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source_head": HEAD, "patch_sha256": PATCH_SHA,
        "source_sha256": sha(SOURCE), "switch_sha256": sha(SWITCH_SOURCE),
        "gem5_binary_sha256": sha(GEM5_BIN),
        "build_info_sha256": sha(folder / "build-info.txt"),
        "build_elapsed_host_seconds": time.monotonic() - started,
        "build_log": str(logfile), "build_log_sha256": sha(logfile),
        "model_scope": "10-cycle direct L2 hit response, one data-array bank request per cycle; "
                       "other coherence response paths remain baseline; not physically calibrated",
        "validation_limit": "scons succeeded; SLICC generated correctly. This is NOT full-system or ROI correctness.",
    }
    (folder / "build_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    # Update only the pointer after the new build has passed all checks.
    tmp = CURRENT.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=2) + "\n")
    tmp.replace(CURRENT)
    verify_l2_build_manifest()
    print("L2_SLICC_BUILD=PASS")
    print("L2_BUILD_MANIFEST=" + str(folder / "build_manifest.json"))
    print("L2_BUILD_CURRENT=" + str(CURRENT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--apply-and-build", action="store_true")
    group.add_argument("--verify", action="store_true")
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    require(1 <= args.jobs <= 8, "Expected 1..8 host build jobs")
    if args.apply_and_build:
        build(args.jobs)
    elif args.verify:
        verify_l2_build_manifest()
        print("L2_BINARY_PROVENANCE=PASS")
    else:
        print("ARCHITECTURE PARAMETER STAGE: experimental MESI L2 pipeline model")
        print("L2 direct data-hit output readiness: 10 cycles (was 2 cycles)")
        print("L2 data-array initiation interval: 1 cycle per bank; tag/miss/forward paths unchanged")
        print("Existing gem5 O3, DDR, L2 size/associativity, CPU clock and PARSEC workload unchanged")
        print("No files changed; add --apply-and-build to modify external source and compile")
        print("Current source state: " + prepare_source(apply=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
        print("L2_BUILD_ERROR: " + str(exc), file=sys.stderr)
        sys.exit(1)
