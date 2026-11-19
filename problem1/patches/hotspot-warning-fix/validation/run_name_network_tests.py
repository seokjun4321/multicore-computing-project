#!/usr/bin/env python3
"""Build and run real HotSpot function tests; expected error exits are successes."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('hotspot_source', type=Path, help='patched HotSpot tree containing libhotspot.a')
args = parser.parse_args()
source = args.hotspot_source.resolve()
base = Path(__file__).resolve().parent
assert (source / 'libhotspot.a').is_file(), 'Build patched HotSpot first'
executable = base / 'name_network_cases'
compile_cmd = [os.environ.get('CC', 'gcc'), '-O2', '-D_FORTIFY_SOURCE=2',
               '-DVERBOSE=1', '-DMATHACCEL=0', '-DSUPERLU=0',
               '-I', str(source), str(base / 'name_network_cases.c'),
               str(source / 'libhotspot.a'), '-lm', '-o', str(executable)]
subprocess.run(compile_cmd, check=True)

results = []

def case(label, arguments, expected_code, expected_stderr='', workdir=None):
    completed = subprocess.run([str(executable), *arguments], cwd=workdir,
                               capture_output=True, text=True, timeout=15)
    passed = (completed.returncode == expected_code and
              completed.stderr == expected_stderr and
              (expected_code != 0 or 'PASS ' in completed.stdout))
    results.append({'case': label, 'passed': passed,
                    'returncode': completed.returncode,
                    'stdout': completed.stdout, 'stderr': completed.stderr})
    print(('PASS' if passed else 'FAIL') + ' ' + label +
          ' (exit=' + str(completed.returncode) + ')')

limit_error = 'error: formatted string exceeds buffer capacity\n'
for prefix in ['path', 'grid', 'rim']:
    case(prefix + ' supported boundary', [prefix + '-boundary'], 0)
    case(prefix + ' oversized rejection', [prefix + '-overflow'], 1, limit_error)

missing_error = 'error: block ' + 'x' * 511 + ' not found\n'
case('full 511-char missing block diagnostic', ['missing-flp'], 1, missing_error)
case('full 511-char missing description diagnostic', ['missing-desc'], 1, missing_error)

with tempfile.TemporaryDirectory(prefix='network-cases-', dir=base) as directory:
    directory = Path(directory)
    (directory / 'too_many_columns.csv').write_text('2,0\n')
    (directory / 'too_many_rows.csv').write_text('2\n0\n')
    (directory / 'no_final_newline.csv').write_text('2')
    case('microchannel rejects second column', ['network', 'too_many_columns.csv'], 1,
         'error: Microchannel row 0 has more cells than num_columns(1)\n', directory)
    case('microchannel rejects second row', ['network', 'too_many_rows.csv'], 1,
         'error: Microchannel has more rows than num_rows(1)\n', directory)
    case('microchannel 1x1 final line without newline', ['network', 'no_final_newline.csv'], 0,
         workdir=directory)

report = {'compiler_command': compile_cmd, 'results': results,
          'passed': sum(item['passed'] for item in results), 'total': len(results)}
(base / 'name_network_results.json').write_text(json.dumps(report, indent=2) + '\n')
print(str(report['passed']) + '/' + str(report['total']) + ' passed')
raise SystemExit(0 if report['passed'] == report['total'] else 1)
