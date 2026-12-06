"""Synthetic manifest structure tests only; no candidate or product acceptance."""
import copy
import hashlib
import json
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).parent
old = (ROOT / 'candidate-v1.json').read_bytes()
assert hashlib.sha1(b'blob ' + str(len(old)).encode() + b'\0' + old).hexdigest() == 'a8bcf0ac3fe374a437d0940af46772b840ecf583'
v1 = json.loads(old)
v2 = json.loads((ROOT / 'candidate-v2.json').read_bytes())
for schema in (v1, v2):
    Draft202012Validator.check_schema(schema)
old_validator = Draft202012Validator(v1)
new_validator = Draft202012Validator(v2)
fixture = dict(schema_version=2, package_id='R157-CPU-V302-TIMER-ARM-BOUNDS-01', source_repo='cyllor/CyxiaOS', base_sha='1efa40872422c6c242475efabad948b56a82361d', design_sha='82081bf009310850100be8c6bddaa1b64631dc67', target_branch='work/v0302-unified-cpu-refactor', files=['crates/kernel-core/src/v0302/time.rs','crates/kernel-core/tests/v0302_timer_bounds.rs'], patch_sha256='a'*64, evidence_sha256='b'*64, tests=[dict(command='synthetic fixture only', exit_code=None, source_tree_sha='c'*40, result='NOT_RUN')])
legacy = copy.deepcopy(fixture)
legacy.update(schema_version=1, design_sha='9fa707058cbd93fa0489e48c983e081271c80da1')
legacy['tests'][0].update(result='FAIL',exit_code=1)
rebound = copy.deepcopy(legacy)
rebound['design_sha'] = fixture['design_sha']
cases = [('legacy v1 unchanged',old_validator,legacy,True),('v1 rejects rebound design',old_validator,rebound,False),('v2 accepts exact published design shape',new_validator,fixture,True),('v2 rejects legacy',new_validator,legacy,False)]
for key, val, name in [('design_sha','9fa707058cbd93fa0489e48c983e081271c80da1','old design'),('design_sha','681a26b97527348e60e53641caaa1c49514678b3','unresolved source'),('design_sha','8e24c45f6afbfc95074de69452a0d0e40c7eaaa6','unapproved alternate source'),('target_branch','CyxiaOS-V0.30','L2'),('target_branch','work/v0301-refactor-r01','history'),('schema_version',1,'wrong version'),('source_repo','cyllor/other','wrong repository'),('patch_sha256','a'*63,'short digest'),('files',[],'empty files'),('files',['a','a'],'duplicate files'),('tests',[],'empty tests'),('unexpected',True,'extra field')]:
    item=copy.deepcopy(fixture); item[key]=val
    cases.append((name,new_validator,item,False))
for result, code, expected in [('PASS',0,True),('FAIL',1,True),('PASS',None,False),('FAIL',None,False),('NOT_RUN',0,False),('UNKNOWN',None,True),('UNKNOWN',1,True)]:
    item=copy.deepcopy(fixture); item['tests'][0].update(result=result,exit_code=code)
    cases.append((f'{result} exit={code}',new_validator,item,expected))
for name, validator, instance, expected in cases:
    actual=validator.is_valid(instance)
    assert actual == expected, (name, actual, expected)
    print(f'{name}: {"ACCEPT" if actual else "REJECT"} (expected)')
print(f'{len(cases)}/{len(cases)} schema assertions passed; no authorization or product verdict')
