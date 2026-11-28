#!/usr/bin/env python3
"""Observe L2 direct-hit queue enqueue and actual earliest-ready ticks.

Only built-in gem5 debug flags are used; no gem5 source edits or rebuild.
This is NOT a transistor-level pipeline proof or an L1 delivery-latency proof.
Install beside the already validated configure_cache_timing_probe.py and cache_timing_probe.c.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[2]
GEM5 = ROOT / 'external/gem5/build/X86/gem5.opt'
PROBE = SCRIPT.with_name('configure_cache_timing_probe.py')
WORKLOAD_SRC = SCRIPT.with_name('cache_timing_probe.c')
CLOCK_TICKS = 333
EXPECTED_SIMTICKS = {2: 312228459, 10: 322963380}
EXPECTED_CHECKSUM = 'CACHE_TIMING_CHECKSUM=522240 EXPECTED=522240 N_LINES=1024 ROUNDS=4'
HEADER = re.compile(r'^\s*(\d+):\s+([^:]+):\s*(.*)$')
ADDR = re.compile(r'\baddr\s*[:=]\s*\[?\s*(0x[\da-fA-F]+)', re.I)
L2_STATE = re.compile(r'\bState\s*:\s*(?:L2Cache_State_)?(SS|M)\b')
REQ = re.compile(r'\bType\s*:\s*(GETS|GETX|GET_INSTR)\b')
RESPONSE = re.compile(r'\bType\s*=\s*(DATA_EXCLUSIVE|DATA)\b')
READY = re.compile(r'Enqueue arrival_time:\s*(\d+)', re.I)
SIMTICKS = re.compile(r'^\s*simTicks\s+(\d+)\b', re.M)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok: bool, msg: str) -> None:
    if not ok:
        raise RuntimeError(msg)


def events(path: Path):
    """Yield DPRINTF events; include continuation lines in a message body."""
    last = None
    with path.open('rt', encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.rstrip('\n')
            m = HEADER.match(line)
            if m:
                if last is not None:
                    yield last[0], last[1], '\n'.join(last[2])
                last = [int(m.group(1)), m.group(2), [m.group(3)]]
            elif last is not None:
                last[2].append(line)
        if last is not None:
            yield last[0], last[1], '\n'.join(last[2])


def analyze_trace(file: Path, target: int):
    reads = Counter()
    request_pairs = defaultdict(list)
    queued = []
    queue_unparsed = []
    n_all = 0
    for tick, source, body in events(file):
        n_all += 1
        if '.l2_controllers.L2cache' in source and 'Recorded statistic: DataArrayRead' in body:
            reads[tick] += 1
        if ('.l2_controllers' in source and '.L2cache' not in source
                and '.responseFromL2Cache' not in source and 'Addr:' in body
                and 'State:' in body):
            st = L2_STATE.search(body)
            req = REQ.search(body)
            a = ADDR.search(body)
            if st and req and a:
                request_pairs[(tick, int(a.group(1), 16))].append(
                    {'state': st.group(1), 'request_type': req.group(1)})
        if '.l2_controllers.responseFromL2Cache' in source and 'Enqueue arrival_time:' in body:
            r = READY.search(body)
            a = ADDR.search(body)
            t = RESPONSE.search(body)
            if r and a and t and ('[ResponseMsg:' in body or 'ResponseMsg:' in body):
                queued.append({'enqueue_tick': tick, 'ready_tick': int(r.group(1)),
                               'addr': int(a.group(1), 16), 'response_type': t.group(1),
                               'queue': source})
            elif re.search(r'\bType\s*=\s*DATA(?:_EXCLUSIVE)?\b', body):
                # Ignore valid non-data responses (ACK, MEMORY_ACK, etc.).
                queue_unparsed.append({'tick': tick, 'source': source, 'preview': body[:220]})
    verified, expected_fail, unmatched = [], [], []
    for item in queued:
        key = item['enqueue_tick'], item['addr']
        request = request_pairs.get(key, [])
        row = dict(item)
        row['delta_ticks'] = row['ready_tick'] - row['enqueue_tick']
        row['delta_cycles'] = row['delta_ticks'] / CLOCK_TICKS
        row['data_array_read_at_tick'] = reads[item['enqueue_tick']]
        row['matching_ss_m_request'] = request
        if reads[item['enqueue_tick']] == 1 and len(request) == 1:
            if row['delta_ticks'] == target * CLOCK_TICKS:
                verified.append(row)
            else:
                expected_fail.append(row)
        else:
            unmatched.append(row)
    return {
        'target_cycles': target, 'dprintf_event_count': n_all,
        'raw_l2_response_enqueues': len(queued), 'raw_l2_data_read_timestamps': sum(reads.values()),
        'verified_direct_hits': len(verified), 'wrong_queue_ready_ticks': len(expected_fail),
        'unmatched_response_enqueues': len(unmatched), 'unparsed_response_enqueues': len(queue_unparsed),
        'direct_hit_examples': verified[:12], 'wrong_ready_examples': expected_fail[:15],
        'unmatched_examples': unmatched[:12], 'unparsed_examples': queue_unparsed[:8],
        'observed_direct_hit_delta_ticks': dict(Counter(r['delta_ticks'] for r in verified)),
        'notes': 'This measures the actual MessageBuffer enqueue-to-earliest-ready delta. L1 delivery and physical SRAM stages are not measured.',
    }


def config_check(path: Path, target: int) -> dict:
    data = json.loads(path.read_text())
    found = []
    def walk(x):
        if isinstance(x, dict):
            if 'l2_hit_data_latency' in x:
                found.append(x)
            for val in x.values():
                walk(val)
        elif isinstance(x, list):
            for val in x:
                walk(val)
    walk(data)
    require(len(found) == 1, 'Expected one L2 controller in config.json')
    ctrl = found[0]
    require(int(ctrl['l2_hit_data_latency']) == target, 'Unexpected L2 hit cycles')
    l2 = ctrl['L2cache']
    require(int(l2['dataAccessLatency']) == 1 and int(l2['dataArrayBanks']) == 1,
            'Unexpected bank initiation settings')
    require(str(l2['resourceStalls']).lower() in ('true', '1'), 'L2 resource stalls not enabled')
    rb = ctrl['responseFromL2Cache']
    require('l2_controllers.responseFromL2Cache' in rb['path'], 'Unexpected response queue path')
    require(not bool(rb['ordered']), 'Queue is ordered, may require FIFO timing review')
    return {'hit_cycles': target, 'data_access_latency': int(l2['dataAccessLatency']),
            'data_array_banks': int(l2['dataArrayBanks']),
            'resource_stalls': l2['resourceStalls'], 'response_buffer_path': rb['path'],
            'response_queue_ordered': rb['ordered'], 'response_queue_randomization': rb['randomization']}


def execute(cmd: list[str], outfile: Path, timeout_s: int) -> tuple[int, bool, float]:
    begin = time.monotonic()
    with outfile.open('w') as f:
        proc = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=ROOT,
                                start_new_session=True)
        try:
            rc = proc.wait(timeout=timeout_s)
            timed_out = False
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(proc.pid, signal.SIGKILL)
            rc = proc.wait()
    return rc, timed_out, time.monotonic() - begin


def test_parser() -> None:
    with tempfile.TemporaryDirectory() as temp:
        p = Path(temp) / 'debug.log'
        p.write_text('''258473934: board.cache_hierarchy.ruby_system.l2_controllers: Addr: 0x3a400 State: SS Req: L1Cache-0 Type: GETS Dest: L2Cache-0
258473934: board.cache_hierarchy.ruby_system.l2_controllers.L2cache: Recorded statistic: DataArrayRead
258473934: board.cache_hierarchy.ruby_system.l2_controllers.responseFromL2Cache: Enqueue arrival_time: 258477264, Message: [ResponseMsg: addr = [0x3a400, line 0x3a400] Type = DATA Sender = L2Cache-0 Destination = [NetDest (0) 1] DataBlk = [0x1 0x2]]
258475000: board.cache_hierarchy.ruby_system.l2_controllers.responseFromL2Cache: Enqueue arrival_time: 258475333, Message: [ResponseMsg: addr = [0x3b400, line 0x3b400] Type = DATA Sender = L2Cache-0 Destination = []]\n''')
        t = analyze_trace(p, 10)
        assert t['verified_direct_hits'] == 1 and t['wrong_queue_ready_ticks'] == 0, t
        assert t['unmatched_response_enqueues'] == 1, t
        p.write_text(p.read_text().replace('258477264', '258477597'))
        t = analyze_trace(p, 10)
        assert t['verified_direct_hits'] == 0 and t['wrong_queue_ready_ticks'] == 1, t
        p.write_text('''258473934: board.cache_hierarchy.ruby_system.l2_controllers: Addr: 0x3a400 State: M Req: L1Cache-0 Type: GETX Dest: L2Cache-0
258473934: board.cache_hierarchy.ruby_system.l2_controllers.L2cache: Recorded statistic: DataArrayRead
258473934: board.cache_hierarchy.ruby_system.l2_controllers.responseFromL2Cache: Enqueue arrival_time: 258474600, Message: [ResponseMsg: addr = [0x3a400, line 0x3a400] Type = DATA_EXCLUSIVE Sender = L2Cache-0]\n''')
        t = analyze_trace(p, 2)
        assert t['verified_direct_hits'] == 1, t
    print('SELF_TEST=PASS (synthetic parsing, latency-check rejection, DATA_EXCLUSIVE)')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test', action='store_true', help='Only test the parser, no gem5 run')
    ap.add_argument('--debug-start', type=int, default=258450000)
    ap.add_argument('--debug-end', type=int, default=259250000)
    ap.add_argument('--timeout', type=int, default=240)
    ap.add_argument('--min-hits', type=int, default=5)
    args = ap.parse_args()
    if args.self_test:
        test_parser()
        return
    require(0 < args.debug_start < args.debug_end < 10**12, 'Invalid debug window')
    require(1 <= args.min_hits <= 50, 'min-hits must be 1..50')
    require(30 <= args.timeout <= 3600, 'timeout must be 30..3600 seconds')
    require(all(f.is_file() for f in [GEM5, PROBE, WORKLOAD_SRC]),
            'Place script beside existing configure_cache_timing_probe.py and cache_timing_probe.c')
    sys.path.insert(0, str(ROOT / 'scripts'))
    from build_shared_cache_model import verify_l2_build_manifest
    manifest = verify_l2_build_manifest()
    binary_sha = digest(GEM5)
    target = ROOT / 'results'
    target.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix='cache-hit-queue-trace-', dir=target))
    print('CACHE_TIMING_TRACE_DIR=' + str(output), flush=True)
    binary = output / 'l2_pressure_static'
    compile_cmd = ['gcc', '-std=c11', '-O2', '-static', '-fno-tree-vectorize',
                   '-Wall', '-Wextra', '-o', str(binary), str(WORKLOAD_SRC)]
    compilation = subprocess.run(compile_cmd, capture_output=True, text=True, timeout=120)
    (output / 'workload_build.log').write_text(' '.join(compile_cmd)+'\n'+compilation.stdout+compilation.stderr)
    require(compilation.returncode == 0 and binary.is_file(), 'Workload compilation failed')
    results = {}
    for cycles in (2, 10):
        case = output / ('hit_%02d' % cycles)
        case.mkdir()
        cmd = [str(GEM5), '--outdir='+str(case), '--json-config=config.json',
               '--dump-config=config.ini',
               '--debug-flags=RubySlicc,RubyQueue,RubyStats',
               '--debug-start='+str(args.debug_start), '--debug-end='+str(args.debug_end),
               '--debug-file=l2_enqueue.debug.log', str(PROBE), '--binary', str(binary),
               '--hit-cycles', str(cycles), '--cores', '1']
        rc, timeout, host = execute(cmd, case / 'gem5.log', args.timeout)
        info = {'cycles': cycles, 'returncode': rc, 'timeout': timeout, 'host_seconds': host,
                'argv': cmd, 'gem5_binary_sha256': binary_sha,
                'config_ok': False, 'checksum_ok': False, 'stats_sim_ticks': None}
        if rc == 0 and not timeout:
            try:
                info['config'] = config_check(case / 'config.json', cycles)
                info['config_ok'] = True
                guest = (case / 'guest_core_0.txt').read_text().strip()
                info['guest_output'] = guest
                info['checksum_ok'] = guest == EXPECTED_CHECKSUM
                stats_match = SIMTICKS.search((case / 'stats.txt').read_text())
                require(stats_match is not None, 'simTicks absent from stats')
                info['stats_sim_ticks'] = int(stats_match.group(1))
                info['expected_sim_ticks_match'] = info['stats_sim_ticks'] == EXPECTED_SIMTICKS[cycles]
                info['queue_trace'] = analyze_trace(case / 'l2_enqueue.debug.log', cycles)
            except (OSError, KeyError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
                info['validation_error'] = str(exc)
        results[str(cycles)] = info
        summary = info.get('queue_trace', {})
        print('CASE={} RC={} VERIFIED_DIRECT_HITS={} WRONG_READY_TICKS={} HOST_S={:.1f}'.format(
            cycles, rc, summary.get('verified_direct_hits', 'NA'),
            summary.get('wrong_queue_ready_ticks', 'NA'), host), flush=True)
        (case / 'case_summary.json').write_text(json.dumps(info, indent=2)+'\n')
    per_case_pass = {}
    for cycles in (2, 10):
        row = results[str(cycles)]
        tr = row.get('queue_trace', {})
        per_case_pass[str(cycles)] = bool(
            row['returncode'] == 0 and not row['timeout'] and row['config_ok']
            and row['checksum_ok'] and row.get('expected_sim_ticks_match')
            and tr.get('verified_direct_hits', 0) >= args.min_hits
            and tr.get('wrong_queue_ready_ticks', 0) == 0
            and tr.get('unparsed_response_enqueues', 0) == 0)
    report = {'schema': 'cache-hit-queue-ready-probe-v1',
              'status': 'QUEUE_READY_DELTA_PASS' if all(per_case_pass.values()) else 'NEEDS_REVIEW',
              'per_case_pass': per_case_pass,
              'debug_start_tick': args.debug_start, 'debug_end_tick': args.debug_end,
              'ticks_per_cycle': CLOCK_TICKS, 'min_verified_hits': args.min_hits,
              'model_boundary': ('Verifies actual MessageBuffer earliest-ready tick relative to enqueue. '
                                 'Does not prove arrival/consumption at L1 or physical SRAM pipeline stages.'),
              'gem5_binary_sha256': binary_sha, 'probe_source_sha256': digest(PROBE),
              'workload_source_sha256': digest(WORKLOAD_SRC),
              'workload_binary_sha256': digest(binary),
              'driver_source_sha256': digest(SCRIPT),
              'build_manifest': manifest,
              'run_conditions': results,
              'created_utc': dt.datetime.now(dt.timezone.utc).isoformat()}
    (output / 'validation_report.json').write_text(json.dumps(report, indent=2)+'\n')
    (output / 'README_RESULTS.txt').write_text(
        'Trace-only SE 1-core 2 vs 10-cycle L2 direct-hit queue readiness.\n'
        'This is not FS/O3 nor an SRAM physical pipeline timing measurement.\n'
        'Inspect case summaries and l2_enqueue.debug.log to validate timestamps.\n')
    zpath = output / 'cache-hit-queue-trace-evidence.zip'
    with zipfile.ZipFile(zpath, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(output.rglob('*')):
            if f.is_file() and f not in (zpath, binary) and f.stat().st_size < 100*1024*1024:
                z.write(f, arcname=f.relative_to(output))
    print('CACHE_TIMING_QUEUE_READY_STATUS=' + report['status'])
    print('CACHE_TIMING_QUEUE_EVIDENCE_ZIP=' + str(zpath))
    if report['status'] != 'QUEUE_READY_DELTA_PASS':
        sys.exit(1)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print('CACHE_TIMING_QUEUE_ERROR=' + str(exc), file=sys.stderr)
        sys.exit(1)
