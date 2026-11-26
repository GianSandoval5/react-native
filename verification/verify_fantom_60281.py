#!/usr/bin/env python3
# Copyright (c) Meta Platforms, Inc. and affiliates.
# This source code is licensed under the MIT license in the repository root.
"""Build and execute actual Fantom/Hermes tests on the base and patch."""
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
os.environ['LD_LIBRARY_PATH'] = str(ROOT / 'private/react-native-fantom/build/tester')
OUT = ROOT / 'verification-results'
BASE = 'dce80ca65a1848e4131f1292c31c87f36bed1e10'
SOURCE = ROOT / 'private/react-native-fantom/tester/src/render/RenderOutput.cpp'
TEST = 'private/react-native-fantom/src/__tests__/Fantom-itest.js'
RESULTS = {'base': BASE, 'commands': []}
OUT.mkdir(exist_ok=True)

def run(name, args):
    print(f'::group::{name}', flush=True)
    print(subprocess.list2cmdline(args), flush=True)
    with (OUT / f'{name}.log').open('w') as log:
        result = subprocess.run(args, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    print((OUT / f'{name}.log').read_text(errors='replace')[-14000:], flush=True)
    print('::endgroup::', flush=True)
    RESULTS['commands'].append({'name': name, 'args': args, 'exit': result.returncode})
    save()
    return result.returncode

def save():
    (OUT / 'results.json').write_text(json.dumps(RESULTS, indent=2))

def require(name, args):
    code = run(name, args)
    if code:
        raise RuntimeError(f'{name} failed with exit {code}; inspect the complete log')

def build(name):
    require(name, ['yarn', 'workspace', '@react-native/fantom', 'build'])
    shutil.copy2(ROOT / 'packages/react-native/ReactAndroid/hermes-engine/build/hermes/lib/libhermesvm.so', ROOT / 'private/react-native-fantom/build/tester/libhermesvm.so')

def main():
    patched = SOURCE.read_bytes()
    try:
        SOURCE.write_bytes(subprocess.check_output(['git', 'show', f'{BASE}:private/react-native-fantom/tester/src/render/RenderOutput.cpp'], cwd=ROOT))
        build('baseline-native-build')
        code = run('baseline-fantom', ['yarn', 'fantom', TEST, '--ci', '--runInBand', '--json', '--outputFile=' + str(OUT / 'baseline.json')])
        data = json.loads((OUT / 'baseline.json').read_text())
        failed = [a for f in data['testResults'] for a in f['assertionResults'] if a['status'] == 'failed']
        expected = ['keeps nested fragment children as arrays in object output', 'nested text']
        if code == 0 or len(failed) != 2:
            raise RuntimeError('Expected exactly two JSON-contract regressions; infrastructure failures do not count')
        for name in expected:
            if not any('getRenderedOutput toJSON ' + name in a['fullName'] for a in failed):
                raise RuntimeError('Unexpected failing test: ' + name)
        if not all('children' in str(a.get('failureMessages', [])) for a in failed):
            raise RuntimeError('Expected children-shape assertion failure not observed')
        RESULTS['baseline_expected_regression'] = True
    finally:
        SOURCE.write_bytes(patched)
        save()
    build('patched-native-build')
    require('patched-fantom', ['yarn', 'fantom', TEST, 'private/react-native-fantom/src/__tests__/FantomTextMeasurement-itest.js', 'packages/react-native/Libraries/Text/__tests__/Text-itest.js', '--ci', '--runInBand', '--json', '--outputFile=' + str(OUT / 'patched.json')])
    data = json.loads((OUT / 'patched.json').read_text())
    passed = [a for f in data['testResults'] for a in f['assertionResults'] if a['status'] == 'passed']
    for name in ['keeps nested fragment children as arrays in object output', 'preserves nested JSX text when fragment content changes']:
        if not any(name in a['fullName'] for a in passed):
            raise RuntimeError('New regression was not executed: ' + name)
    require('source-restored', ['git', 'diff', '--exit-code', '--', 'private/react-native-fantom'])
    RESULTS['complete'] = True
    save()

if __name__ == '__main__':
    main()
