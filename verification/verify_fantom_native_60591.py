#!/usr/bin/env python3
import json,os,subprocess
from pathlib import Path
ROOT=Path.cwd()
os.environ['LD_LIBRARY_PATH']=str(ROOT/'private/react-native-fantom/build/tester')
OUT=ROOT/'verification-results'
OUT.mkdir(exist_ok=True)
BASE='27acce22615ee0682eb018826a000240da90c2d9'
SOURCE=ROOT/'private/react-native-fantom/runner/snapshotUtils.js'
FIXTURE=ROOT/'packages/react-native/src/private/testing/fantom/__tests__/InlineSnapshotConflictRegression-itest.js'
HEADER="""/**
 * Copyright (c) Meta Platforms, Inc. and affiliates.
 *
 * This source code is licensed under the MIT license found in the
 * LICENSE file in the root directory of this source tree.
 *
 * @flow
 * @format
 */
import '@react-native/fantom/src/setUpDefaultReactNativeEnvironment';
"""
results={'base':BASE,'functional_head':'9b7d88b4e6612f8790e1a8646530dff76e73a7ed','upstream_native_run':47513132193,'artifact_id':15929642904,'commands':[]}
def run(name,args,timeout=600):
 p=subprocess.run(args,cwd=ROOT,env=os.environ.copy(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=timeout)
 (OUT/(name+'.log')).write_text(p.stdout)
 results['commands'].append({'name':name,'args':args,'exit':p.returncode})
 (OUT/'results.json').write_text(json.dumps(results,indent=2))
 print(name,'exit',p.returncode,flush=True)
 if p.returncode:print(p.stdout[-9000:],flush=True)
 return p
def execute(name,expected,update=False):
 args=['yarn','fantom',str(FIXTURE.relative_to(ROOT)),'--runInBand','--ci=false','--json','--outputFile='+str(OUT/(name+'.json'))]
 if update:args.append('-u')
 p=run(name,args)
 assert p.returncode==expected,(name,p.returncode)
 return p
def write(body):
 FIXTURE.parent.mkdir(parents=True,exist_ok=True)
 FIXTURE.write_text(HEADER+body)
def shared(arg='',second='b'):
 return "function check(value) {\n  expect(value).toMatchInlineSnapshot("+arg+");\n}\ntest('first', () => check('a'));\ntest('second', () => check('"+second+"'));\n"
patched=SOURCE.read_bytes()
assert not FIXTURE.exists()
try:
 assert run('node',['node','--version']).returncode==0
 assert run('install',['yarn','install','--non-interactive','--frozen-lockfile'],1200).returncode==0
 assert run('codegen',['yarn','--cwd','packages/react-native-codegen','build']).returncode==0
 assert run('binary-libraries',['ldd','private/react-native-fantom/build/tester/fantom_tester']).returncode==0
 write("test('first', () => {\n  expect('a').toMatchInlineSnapshot();\n});\ntest('second', () => {\n  expect('b').toMatchInlineSnapshot();\n});\n")
 execute('control-create',0)
 execute('control-read',0)
 SOURCE.write_bytes(subprocess.check_output(['git','show',BASE+':private/react-native-fantom/runner/snapshotUtils.js']))
 write(shared())
 before=FIXTURE.read_text()
 execute('baseline-create',0)
 assert FIXTURE.read_text()!=before
 (OUT/'baseline-written-source.js').write_text(FIXTURE.read_text())
 execute('baseline-read',1)
 SOURCE.write_bytes(patched)
 for name,arg,update in [('patched-create','',False),('patched-update','\x60"old"\x60',True)]:
  write(shared(arg))
  before=FIXTURE.read_bytes()
  p=execute(name,1,update)
  assert 'Multiple inline snapshots for the same call have different values' in p.stdout
  assert FIXTURE.read_bytes()==before
 write(shared(second='a'))
 execute('identical-create',0)
 execute('identical-read',0)
 results['complete']=True
finally:
 SOURCE.write_bytes(patched)
 FIXTURE.unlink(missing_ok=True)
 (OUT/'results.json').write_text(json.dumps(results,indent=2))
