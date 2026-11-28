#!/usr/bin/env python3
"""Capture kernel exit status for named orphaned gem5 simulations on Linux."""

import argparse
import ctypes
import datetime
import errno
import json
import os
from pathlib import Path
import signal
import sys


PTRACE_CONT = 7
PTRACE_GETEVENTMSG = 0x4201
PTRACE_SEIZE = 0x4206
PTRACE_LISTEN = 0x4208
PTRACE_O_TRACEEXIT = 1 << 6
PTRACE_EVENT_EXIT = 6
PTRACE_EVENT_STOP = 128
WAIT_ALL_TRACED_THREADS = 0x40000000
JOB_CONTROL_SIGNALS = {signal.SIGSTOP, signal.SIGTSTP, signal.SIGTTIN, signal.SIGTTOU}

libc = ctypes.CDLL(None, use_errno=True)
libc.ptrace.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
libc.ptrace.restype = ctypes.c_long


def ptrace(request, pid, data=0):
    value = libc.ptrace(request, pid, None, data)
    if value == -1:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(pid))
    return value


def current_time():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def gem5_identity(pid, directory):
    process = Path("/proc") / str(pid)
    status = (process / "stat").read_text().rsplit(")", 1)[1].split()
    command = [os.fsdecode(argument) for argument in (process / "cmdline").read_bytes().split(b"\0") if argument]
    executable = (process / "exe").resolve(strict=True)
    if (int(status[1]) != 1 or executable.name != "gem5.opt" or
            "--outdir=" + str(directory) not in command or process.stat().st_uid != os.getuid()):
        raise ValueError(f"PID {pid} is not this user's orphan gem5 for {directory}")
    return {
        "pid": pid,
        "process_start_ticks": int(status[19]),
        "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "executable": str(executable),
        "command": command,
        "outdir": str(directory),
    }


def process_rss_high_water_bytes(pid):
    try:
        entries = (Path("/proc") / str(pid) / "status").read_text().splitlines()
        for entry in entries:
            if entry.startswith("VmHWM:"):
                _, number, unit = entry.split()
                if unit == "kB":
                    return int(number) * 1024
    except (OSError, ValueError):
        return None
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="New JSON Lines file, outside the live run directories")
    parser.add_argument("targets", metavar="PID=OUTDIR", nargs="+")
    args = parser.parse_args()
    active = {}
    exit_events = {}
    failed = False
    with args.evidence.open("x", encoding="utf-8") as output:
        def record(event, **details):
            output.write(json.dumps({"event": event, "observed_at_utc": current_time(), **details}) + "\n")
            output.flush()
            os.fsync(output.fileno())

        for target in args.targets:
            try:
                raw_pid, separator, raw_directory = target.partition("=")
                if not separator or int(raw_pid) <= 1 or not Path(raw_directory).is_absolute():
                    raise ValueError("Expected PID=absolute OUTDIR")
                pid = int(raw_pid)
                directory = Path(raw_directory).resolve(strict=True)
                if pid in active:
                    raise ValueError(f"Duplicate PID {pid}")
                identity = gem5_identity(pid, directory)
                # SEIZE does not stop the process. TRACEEXIT delivers an event at
                # kernel exit, without tracing system calls or single-stepping.
                ptrace(PTRACE_SEIZE, pid, PTRACE_O_TRACEEXIT)
            except (OSError, ValueError, IndexError) as error:
                record("attach_failed", target=target, error=str(error))
                failed = True
                continue
            if gem5_identity(pid, directory) != identity:
                raise ValueError(f"Process identity changed during attach for PID {pid}")
            active[pid] = identity
            record("attached", **identity, vmhwm_bytes=process_rss_high_water_bytes(pid))

        while active:
            pid, status = os.waitpid(-1, WAIT_ALL_TRACED_THREADS)
            identity = active[pid]
            if os.WIFEXITED(status) or os.WIFSIGNALED(status):
                exit_event = exit_events.pop(pid, None)
                record("reaped", **identity, wait_status=status, returncode=os.waitstatus_to_exitcode(status),
                       exit_event_status=exit_event)
                if status != exit_event:
                    failed = True
                del active[pid]
                continue
            if not os.WIFSTOPPED(status):
                continue
            event = status >> 16
            stopped_signal = os.WSTOPSIG(status)
            if event == PTRACE_EVENT_EXIT:
                message = ctypes.c_ulong()
                try:
                    ptrace(PTRACE_GETEVENTMSG, pid, ctypes.byref(message))
                    high_water = process_rss_high_water_bytes(pid)
                finally:
                    # Resume the already-exiting task before writing evidence.
                    try:
                        ptrace(PTRACE_CONT, pid)
                    except OSError as error:
                        if error.errno != errno.ESRCH:
                            raise
                exit_events[pid] = message.value
                record("kernel_exit", **identity, wait_status=message.value, vmhwm_bytes=high_water)
            elif event == PTRACE_EVENT_STOP and stopped_signal in JOB_CONTROL_SIGNALS:
                ptrace(PTRACE_LISTEN, pid)
            else:
                ptrace(PTRACE_CONT, pid, stopped_signal if event == 0 else 0)
    return int(failed)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))
