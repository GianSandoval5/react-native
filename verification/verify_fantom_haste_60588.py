#!/usr/bin/env python3
import json
import subprocess
from pathlib import Path

ROOT = Path.cwd()
OUT = ROOT / 'verification-results'
OUT.mkdir(exist_ok=True)
BASE = '53d3cdaee946e791b32ba637ecfeb947f9e1a56b'
SOURCE = ROOT / 'private/react-native-fantom/config/jest.config.js'
TEST = 'private/react-native-fantom/config/__tests__/jestConfig-test.js'
results = {'base': BASE, 'commands': []}


def run(name, args, timeout=900):
    process = subprocess.run(args, cwd=ROOT, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, timeout=timeout)
    (OUT / (name + '.log')).write_text(process.stdout)
    results['commands'].append({'name': name, 'args': args, 'exit': process.returncode})
    (OUT / 'results.json').write_text(json.dumps(results, indent=2))
    print(name, 'exit', process.returncode, flush=True)
    if process.returncode:
        print(process.stdout[-12000:], flush=True)
    return process


assert run('node', ['node', '--version']).returncode == 0
assert run('install', ['yarn', 'install', '--non-interactive', '--frozen-lockfile'], 1200).returncode == 0
assert run('restore-install-placeholders', ['git', 'restore', '--source=HEAD', '--', 'yarn.lock', 'packages/react-native/package.json']).returncode == 0
assert run('format-write', ['yarn', 'prettier', '--write', str(SOURCE.relative_to(ROOT)), TEST]).returncode == 0
(OUT / 'formatted-jest.config.js.txt').write_bytes(SOURCE.read_bytes())
(OUT / 'formatted-jestConfig-test.js.txt').write_bytes((ROOT / TEST).read_bytes())
patched = SOURCE.read_bytes()
try:
    SOURCE.write_bytes(subprocess.check_output(['git', 'show', BASE + ':private/react-native-fantom/config/jest.config.js']))
    process = run('baseline-regressions', ['yarn', 'jest', TEST, '--runInBand', '--ci', '--json', '--outputFile=' + str(OUT / 'baseline-tests.json')])
    data = json.loads((OUT / 'baseline-tests.json').read_text())
    failures = [a for t in data['testResults'] for a in t['assertionResults'] if a['status'] == 'failed']
    assert process.returncode == 1 and len(failures) == 2, failures
    assert all('Haste module naming collision' in '\n'.join(a['failureMessages']) for a in failures)
    results['baseline_failures'] = [a['fullName'] for a in failures]
    assert run('baseline-flow', ['yarn', 'flow-check', '--max-workers', '2', '--json']).returncode == 0
finally:
    SOURCE.write_bytes(patched)

failed = []
for name, args in [
    ('patched-fantom-jest', ['yarn', 'jest', 'private/react-native-fantom', '--runInBand', '--ci', '--json', '--outputFile=' + str(OUT / 'patched-tests.json')]),
    ('format-check', ['yarn', 'prettier', '--check', str(SOURCE.relative_to(ROOT)), TEST]),
    ('lint', ['yarn', 'eslint', '--max-warnings', '0', str(SOURCE.relative_to(ROOT)), TEST]),
    ('flow', ['yarn', 'flow-check', '--max-workers', '2', '--json']),
]:
    if run(name, args).returncode:
        failed.append(name)
data = json.loads((OUT / 'patched-tests.json').read_text())
results['patched_counts'] = {k: data[k] for k in ['numPassedTests', 'numFailedTests', 'numPendingTests', 'numPassedTestSuites', 'numFailedTestSuites']}
results['failed_checks'] = failed
results['complete'] = not failed
(OUT / 'results.json').write_text(json.dumps(results, indent=2))
assert not failed, failed
