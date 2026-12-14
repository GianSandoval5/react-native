#!/usr/bin/env python3
import json
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path.cwd()
OUT = ROOT / 'verification-results'
OUT.mkdir(exist_ok=True)
BASE = '843ba9889bb451d3ae2df57f7d8364df698598d6'
SOURCE = ROOT / 'packages/react-native/ReactCommon/react/renderer/components/text/BaseTextShadowNode.cpp'
TEST = SOURCE.parent / 'tests/BaseTextShadowNodeTest.cpp'
BUILD = ROOT / 'private/react-native-fantom/build/tester'
TARGETS = ['react_renderer_components_text_tests', 'react_renderer_attributedstring_tests']
results = {'base': BASE, 'commands': [], 'baseline': [], 'patched': []}


def save():
    (OUT / 'results.json').write_text(json.dumps(results, indent=2))


def run(name, args, timeout=1800):
    try:
        p = subprocess.run(args, cwd=ROOT, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        data = e.stdout or b''
        if isinstance(data, bytes):
            data = data.decode(errors='replace')
        (OUT / (name + '.log')).write_text(data)
        results['commands'].append({'name': name, 'args': args, 'exit': None, 'timeout': timeout})
        save()
        raise
    (OUT / (name + '.log')).write_text(p.stdout)
    results['commands'].append({'name': name, 'args': args, 'exit': p.returncode})
    save()
    print(name, 'exit', p.returncode, flush=True)
    if p.returncode:
        print(p.stdout[-18000:], flush=True)
    return p


def require(name, args, timeout=1800):
    assert run(name, args, timeout).returncode == 0, name


for name, args in [('node', ['node', '--version']), ('yarn', ['yarn', '--version']),
                   ('java', ['java', '-version']), ('compiler', ['clang++-18', '--version'])]:
    require(name, args)
require('os-release', ['cat', '/etc/os-release'])
require('cxx-include-search', ['clang++-18', '-E', '-x', 'c++', '-v', '/dev/null'])
sdk = Path(os.environ.get('ANDROID_SDK_ROOT') or os.environ['ANDROID_HOME'])
cmake = sdk / 'cmake/3.30.5/bin/cmake'
if not cmake.exists():
    require('install-required-cmake', [str(sdk / 'cmdline-tools/latest/bin/sdkmanager'), 'cmake;3.30.5'], 600)
require('cmake', [str(cmake), '--version'])
ndk = sdk / 'ndk/28.2.13676358'
if not ndk.exists():
    require('install-required-ndk', [str(sdk / 'cmdline-tools/latest/bin/sdkmanager'), 'ndk;28.2.13676358'], 900)
results['ndk_source_properties'] = (ndk / 'source.properties').read_text()
save()
# The root build assigns ndkPath from this environment variable, overriding -PndkPath.
os.environ['ANDROID_NDK'] = str(ndk)
os.environ['ANDROID_NDK_VERSION'] = '28.2.13676358'
require('install-locked-dependencies', ['yarn', 'install', '--non-interactive', '--frozen-lockfile'], 1200)
require('build-codegen', ['yarn', '--cwd', 'packages/react-native-codegen', 'build'], 600)
paths = [str(SOURCE.relative_to(ROOT)), str(TEST.relative_to(ROOT))]
require('format-write', ['node', 'scripts/clang-format.js', *paths], 600)
for path in [SOURCE, TEST]:
    (OUT / (path.name + '.txt')).write_bytes(path.read_bytes())
patched = SOURCE.read_bytes()
try:
    SOURCE.write_bytes(subprocess.check_output(['git', 'show', BASE + ':' + paths[0]]))
    require('configure-baseline', ['./gradlew', '--no-daemon', '--max-workers=2',
            ':private:react-native-fantom:configureFantomTester'], 1800)
    require('build-baseline', [str(cmake), '--build', str(BUILD), '--target', *TARGETS, '--parallel', '2'], 2400)
    binaries = list(BUILD.rglob(TARGETS[0]))
    binaries = [p for p in binaries if p.is_file() and os.access(p, os.X_OK)]
    assert len(binaries) == 1, binaries
    text_binary = binaries[0]
    for case, should_pass in [
        ('rawTextIsMerged', True),
        ('onlyEmptyRawTextDoesNotCreateFragments', True),
        ('emptyRawTextDoesNotMergeAcrossTextAttributes', False),
        ('emptyRawTextDoesNotAppendToAttachment', False),
        ('leadingEmptyRawTextPreservesParagraphAttributes', False),
    ]:
        name = 'baseline-' + case
        p = run(name, [str(text_binary), '--gtest_filter=BaseTextShadowNodeTest.' + case,
                      '--gtest_output=xml:' + str(OUT / (name + '.xml'))], 120)
        assert (p.returncode == 0) == should_pass, (case, p.returncode)
        assert case in p.stdout, 'Expected test did not start'
        results['baseline'].append({'case': case, 'exit': p.returncode, 'expected_pass': should_pass})
        save()
finally:
    SOURCE.write_bytes(patched)
    reports = ROOT / 'private/react-native-fantom/build/reports'
    if reports.exists():
        for path in reports.glob('*.log'):
            shutil.copy2(path, OUT / ('gradle-' + path.name))

require('build-patched', [str(cmake), '--build', str(BUILD), '--target', *TARGETS, '--parallel', '2'], 1200)
for target in TARGETS:
    binaries = [p for p in BUILD.rglob(target) if p.is_file() and os.access(p, os.X_OK)]
    assert len(binaries) == 1, (target, binaries)
    xml = OUT / ('patched-' + target + '.xml')
    require('patched-' + target, [str(binaries[0]), '--gtest_output=xml:' + str(xml)], 300)
    suite = ET.parse(xml).getroot()
    assert int(suite.attrib.get('failures', 0)) == 0 and int(suite.attrib.get('errors', 0)) == 0
    results['patched'].append({'target': target, **suite.attrib})
require('format-check', ['node', 'scripts/clang-format.js', '--check', *paths], 600)
require('diff-check', ['git', 'diff', '--check'])
(OUT / 'functional.patch').write_bytes(subprocess.check_output(['git', 'diff', '--binary', BASE, '--', *paths]))
results['worktree_status'] = subprocess.check_output(['git', 'status', '--porcelain'], text=True)
results['complete'] = True
save()
