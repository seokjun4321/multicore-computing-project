#!/usr/bin/env python3
"""Read-only, best-effort environment report for the Project 1 toolchain.

Run this on the machine that will build and run the simulators. No packages are
installed, no network requests are made, and no permissions are changed. A missing
tool or /dev/kvm is reported without making the command fail. KVM access checks
are only preliminary; an actual simulation must establish whether KVM works.

Usage:
    python3 scripts/check_env.py
    python3 scripts/check_env.py --output environment.json
    python3 scripts/check_env.py --output environment.json --overwrite

The report omits hostname, IP addresses, usernames, environment variables, and
executable paths. It always describes the environment where this script runs.
"""

import argparse
import datetime
import json
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import sys


def read_text(path):
    """An unavailable optional system file is an unknown value, not a failure."""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return ""


def positive_int(value):
    try:
        number = int(value.strip())
        return number if number > 0 else None
    except (AttributeError, TypeError, ValueError):
        return None


def cgroup_directories(controller):
    """Find common Linux cgroup mounts, including enclosing limits when visible.

    Unusual mount locations may not be detected. Values are supplementary to
    sched_getaffinity and /proc/meminfo, rather than a claim about every host.
    """
    roots = [Path("/sys/fs/cgroup")]
    if controller == "cpu":
        roots += [Path("/sys/fs/cgroup/cpu"), Path("/sys/fs/cgroup/cpu,cpuacct")]
    else:
        roots.append(Path("/sys/fs/cgroup/memory"))

    group_paths = []
    for line in read_text("/proc/self/cgroup").splitlines():
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        controllers, group_path = parts[1], Path(parts[2].lstrip("/"))
        if ".." in group_path.parts:
            continue
        if not controllers or controller in controllers.split(","):
            group_paths.append(group_path)

    directories = []
    for root in roots:
        for group_path in group_paths:
            current = root / group_path
            while current != root and root in current.parents:
                directories.append(current)
                current = current.parent
        directories.append(root)
    return list(dict.fromkeys(directories))


def cpu_quota():
    limits = []
    for directory in cgroup_directories("cpu"):
        fields = read_text(directory / "cpu.max").split()
        if len(fields) == 2:
            quota, period = positive_int(fields[0]), positive_int(fields[1])
            if quota is not None and period is not None:
                limits.append(quota / period)
        quota = positive_int(read_text(directory / "cpu.cfs_quota_us"))
        period = positive_int(read_text(directory / "cpu.cfs_period_us"))
        if quota is not None and period is not None:
            limits.append(quota / period)
    return min(limits) if limits else None


def cpu_info():
    info = read_text("/proc/cpuinfo")
    model = None
    virtualization_flags = set()
    for line in info.splitlines():
        key, separator, value = line.partition(":")
        if not separator:
            continue
        key, value = key.strip().lower(), value.strip()
        if model is None and key in ("model name", "hardware"):
            model = value
        if key in ("flags", "features"):
            virtualization_flags.update(set(value.split()) & {"vmx", "svm"})

    if model is None:
        model = platform.processor() or None

    logical_count = os.cpu_count()
    affinity_count = None
    try:
        affinity_count = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        pass

    process_count = affinity_count
    if process_count is None:
        counter = getattr(os, "process_cpu_count", None)
        try:
            process_count = counter() if counter else logical_count
        except OSError:
            process_count = logical_count

    quota = cpu_quota()
    capacities = [value for value in (process_count, quota) if value is not None]
    return {
        "model": model,
        "logical_cpu_count": logical_count,
        "process_cpu_count": process_count,
        "process_cpu_count_source": "sched_getaffinity" if affinity_count is not None
        else "os.process_cpu_count" if hasattr(os, "process_cpu_count")
        else "os.cpu_count_fallback",
        "cgroup_quota_cpus": quota,
        "effective_process_cpu_capacity": min(capacities) if capacities else None,
        "virtualization_flags": sorted(virtualization_flags),
        "virtualization_flags_note": "vmx/svm availability does not establish KVM usability; an empty list can also mean unreported flags",
    }


def memory_info():
    values = {}
    for line in read_text("/proc/meminfo").splitlines():
        match = re.match(r"^(MemTotal|MemAvailable):\s+(\d+)\s+kB\s*$", line)
        if match:
            values[match.group(1)] = int(match.group(2)) * 1024

    total = values.get("MemTotal")
    available = values.get("MemAvailable")
    source = "/proc/meminfo" if values else None
    if total is None:
        try:
            pages, page_size = os.sysconf("SC_PHYS_PAGES"), os.sysconf("SC_PAGE_SIZE")
            if pages > 0 and page_size > 0:
                total = pages * page_size
                source = "os.sysconf_total_only"
        except (AttributeError, OSError, ValueError):
            pass

    limits, headrooms = [], []
    for directory in cgroup_directories("memory"):
        for limit_name, usage_name in (
            ("memory.max", "memory.current"),
            ("memory.limit_in_bytes", "memory.usage_in_bytes"),
        ):
            limit = positive_int(read_text(directory / limit_name))
            # Very large cgroup-v1 values are unlimited sentinels.
            if limit is None or limit >= (1 << 60):
                continue
            limits.append(limit)
            try:
                used = int(read_text(directory / usage_name).strip())
                if used >= 0:
                    headrooms.append(max(0, limit - used))
            except ValueError:
                pass

    total_candidates = ([total] if total is not None else []) + limits
    available_candidates = ([available] if available is not None else []) + headrooms
    return {
        "system_total_bytes": total,
        "system_available_bytes": available,
        "system_memory_source": source,
        "cgroup_limit_bytes": min(limits) if limits else None,
        "cgroup_headroom_bytes": min(headrooms) if headrooms else None,
        "effective_total_bytes": min(total_candidates) if total_candidates else None,
        "effective_available_estimate_bytes": min(available_candidates) if available_candidates else None,
        "note": "Availability is a point-in-time estimate; cgroup headroom includes charged file cache and can be conservative.",
    }


def operating_system_info():
    release = platform.release()
    kernel_text = release.lower() + " " + read_text("/proc/version").lower()
    distro = {}
    for line in read_text("/etc/os-release").splitlines():
        key, separator, value = line.partition("=")
        if separator and key in ("NAME", "VERSION_ID"):
            distro[key.lower()] = value.strip().strip("\"'")
    return {
        "system": platform.system(),
        "release": release,
        "architecture": platform.machine(),
        "distribution": distro or None,
        "is_wsl": platform.system() == "Linux" and
        ("microsoft" in kernel_text or "wsl" in kernel_text),
        "running_python_version": platform.python_version(),
    }


def kvm_info():
    path = Path("/dev/kvm")
    exists = path.exists()
    readable = os.access(path, os.R_OK) if exists else False
    writable = os.access(path, os.W_OK) if exists else False
    return {
        "device_exists": exists,
        "readable": readable,
        "writable": writable,
        "acceleration_status": "candidate_accessible_not_tested" if readable and writable
        else "unavailable_or_unconfirmed",
        "note": "No device was opened and no KVM operation was attempted. Confirm actual acceleration with the first simulation; missing KVM is not a hard failure.",
    }


def disk_info():
    try:
        usage = shutil.disk_usage(Path.cwd())
        return {"scope": "current_working_directory_filesystem",
                "total_bytes": usage.total, "free_bytes": usage.free}
    except OSError:
        return {"scope": "current_working_directory_filesystem",
                "total_bytes": None, "free_bytes": None}


def tool_info(name):
    executable = shutil.which(name)
    if executable is None:
        return {"found": False, "version": None, "probe_status": "missing"}
    try:
        result = subprocess.run(
            [executable, "--version"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=8, check=False,
        )
    except subprocess.TimeoutExpired:
        return {"found": True, "version": None, "probe_status": "timeout"}
    except OSError:
        return {"found": True, "version": None, "probe_status": "could_not_execute"}

    # Extract only version tokens. Raw version output can contain local paths.
    output = result.stdout + "\n" + result.stderr
    patterns = {
        "git": r"\bgit version\s+(\S+)",
        "python3": r"\bPython\s+(\S+)",
        "scons": r"\bv(\d+(?:\.\d+)+(?:[A-Za-z0-9.+_-]*))",
        "make": r"\bGNU Make\s+(\S+)",
    }
    if name in ("gcc", "g++"):
        first_line = output.splitlines()[0] if output.splitlines() else ""
        match = re.search(r"\b(\d+(?:\.\d+)+(?:[A-Za-z0-9.+_-]*))\s*$", first_line)
    else:
        match = re.search(patterns[name], output)
    return {
        "found": True,
        "version": match.group(1) if match else None,
        "probe_status": "ok" if result.returncode == 0 and match else
        "version_unparsed" if result.returncode == 0 else "probe_failed",
    }


def collect_report():
    return {
        "schema_version": 1,
        "collected_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "scope": "environment_where_this_script_is_run",
        "os": operating_system_info(),
        "cpu": cpu_info(),
        "memory": memory_info(),
        "disk": disk_info(),
        "kvm": kvm_info(),
        "tools": {name: tool_info(name) for name in
                  ("git", "g++", "gcc", "python3", "scons", "make")},
        "limitations": [
            "This describes your PC only if you run it on your PC.",
            "Null values mean unavailable or unknown; missing tools do not fail this command.",
            "Linux resource limits are best-effort; unusual cgroup mounts may not be detected.",
            "This is an environment inventory, not a simulator build or execution test.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, help="Also save the JSON to a file; existing files are refused by default.")
    parser.add_argument("--overwrite", action="store_true", help="Explicitly permit replacing --output.")
    args = parser.parse_args()
    if args.overwrite and args.output is None:
        parser.error("--overwrite requires --output")

    serialized = json.dumps(collect_report(), indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if args.output is not None:
        try:
            with args.output.open("w" if args.overwrite else "x", encoding="utf-8") as stream:
                stream.write(serialized)
        except FileExistsError:
            parser.error("output already exists; choose a new filename or explicitly use --overwrite")
        except OSError as error:
            parser.error("could not save output: " + (error.strerror or type(error).__name__))
    sys.stdout.write(serialized)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
