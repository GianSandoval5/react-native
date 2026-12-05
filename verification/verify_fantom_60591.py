#!/usr/bin/env python3
import json, subprocess
from pathlib import Path
ROOT=Path.cwd()
OUT=ROOT/'verification-results'
OUT.mkdir(exist_ok=True)
BASE='27acce22615ee0682eb018826a000240da90c2d9'
SOURCE=ROOT/'private/react-native-fantom/runner/snapshotUtils.js'
TEST='private/react-native-fantom/runner/__tests__/snapshotUtils-test.js'
results={'base':BASE,'commands':[]}
def run(name,args,timeout=900):
 p=subprocess.run(args,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=timeout)
 (OUT/(name+'.log')).write_text(p.stdout)
 results['commands'].append({'name':name,'args':args,'exit':p.returncode})
 (OUT/'results.json').write_text(json.dumps(results,indent=2))
 print(name,'exit',p.returncode,flush=True)
 if p.returncode:print(p.stdout[-10000:],flush=True)
 return p
assert run('node',['node','--version']).returncode==0
assert run('yarn',['yarn','--version']).returncode==0
assert run('install',['yarn','install','--non-interactive','--frozen-lockfile'],1200).returncode==0
# The documented preinstall hook changes these tracked placeholders.
assert run('restore-install-placeholders',['git','restore','--source=HEAD','--','yarn.lock','packages/react-native/package.json']).returncode==0
patched=SOURCE.read_bytes()
try:
 SOURCE.write_bytes(subprocess.check_output(['git','show',BASE+':private/react-native-fantom/runner/snapshotUtils.js']))
 p=run('baseline-regressions',['yarn','jest',TEST,'--runInBand','--ci','--json','--outputFile='+str(OUT/'baseline-tests.json')])
 data=json.loads((OUT/'baseline-tests.json').read_text())
 failures=[a['fullName'] for t in data['testResults'] for a in t['assertionResults'] if a['status']=='failed']
 assert p.returncode==1 and len(failures)==2 and all('leaves the entire source unchanged' in x for x in failures),failures
 results['baseline_failures']=failures
 run('baseline-flow',['yarn','flow-check','--max-workers','2','--json'])
finally:
 SOURCE.write_bytes(patched)
failed=[]
for name,args in [
 ('patched-fantom-jest',['yarn','jest','private/react-native-fantom','--runInBand','--ci','--json','--outputFile='+str(OUT/'patched-tests.json')]),
 ('format',['yarn','prettier','--check',str(SOURCE.relative_to(ROOT)),TEST]),
 ('lint',['yarn','eslint','--max-warnings','0',str(SOURCE.relative_to(ROOT)),TEST]),
 ('flow',['yarn','flow-check','--max-workers','2','--json']),
 ('source-clean',['git','diff','--exit-code','--','packages','private','yarn.lock'])]:
 if run(name,args).returncode:failed.append(name)
data=json.loads((OUT/'patched-tests.json').read_text())
results['patched_counts']={k:data[k] for k in ['numPassedTests','numFailedTests','numPendingTests','numPassedTestSuites','numFailedTestSuites']}
results['failed_checks']=failed
results['complete']=not failed
(OUT/'results.json').write_text(json.dumps(results,indent=2))
print('RESULTS',json.dumps(results['patched_counts']),flush=True)
assert not failed,failed
