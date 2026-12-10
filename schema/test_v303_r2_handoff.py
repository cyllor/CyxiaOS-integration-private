"""V303 handoff structural fixtures, never executes request argv or authorizes writes."""
import copy
import hashlib
import json
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).parent
DESIGN = 'af39191ee6028e7fddd29835e881681ea7e6ca1f'
BRANCH = 'work/v0303-unified-integration'
OLD_DESIGN = 'a4912279823f4cdd7adffb6f390ebd62eb13ee20'
OLD_BRANCH = BRANCH
COUNT = 0

def check(schema, fixture, expected):
    global COUNT
    assert Draft202012Validator(schema).is_valid(fixture) == expected
    COUNT += 1

def load(name):
    raw = (ROOT / name).read_bytes()
    return raw, json.loads(raw)

def inspect(old_name, new_name, old_sha, version):
    raw, old = load(old_name)
    assert hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == old_sha
    _, new = load(new_name)
    for s in (old, new):
        Draft202012Validator.check_schema(s)
    expected = copy.deepcopy(old)
    expected['title'] = new['title']
    expected['properties']['schema_version']['const'] = version
    expected['properties']['design_sha']['const'] = DESIGN
    expected['properties']['target_branch']['const'] = BRANCH
    assert expected == new, 'structural constraints changed unexpectedly'
    return old, new

oldc, c = inspect('candidate-v3.json', 'candidate-v4.json', '5ab84b8220d392fa59e4e88ae3429c5cfbea9caa', 4)
oldr, r = inspect('validation-request-v2.json', 'validation-request-v3.json', 'c772c586adda494ea52cb38de8fc55009ff8d27d', 3)
candidate = dict(schema_version=4, package_id='FIXTURE-ONLY', source_repo='cyllor/CyxiaOS',
                 base_sha=DESIGN, design_sha=DESIGN, target_branch=BRANCH, files=['tools/a.py'],
                 patch_sha256='a'*64, evidence_sha256='b'*64,
                 tests=[dict(command='fixture only', exit_code=None, source_tree_sha='c'*40, result='NOT_RUN')])
request = dict(schema_version=3, kind='validation_request', request_id='FIXTURE-ONLY',
               task_id='Automation_'+'a'*32, run_id=None, source_repo='cyllor/CyxiaOS',
               base_sha=DESIGN, head_sha=DESIGN, checkout_sha=DESIGN, source_tree_sha='c'*40,
               design_sha=DESIGN, design_refs=['F15'], target_branch=BRANCH, related_package=None,
               integrable=False, production_patch=None, status='REQUESTED_NOT_RUN', inputs=[],
               experiments=[dict(id='CASE-01', argv=['fixture-only'], target='x86_64', profile='release',
                                 features=['os-runtime'], proof_class='AUXILIARY', timeout_seconds=60,
                                 assertions=['fixture assertion'], result='NOT_RUN', exit_code=None)])
for old, new, fixture, version in ((oldc,c,candidate,3),(oldr,r,request,2)):
    check(new, fixture, True)
    check(old, fixture, False)
    historic = copy.deepcopy(fixture)
    historic.update(schema_version=version, design_sha=OLD_DESIGN, target_branch=OLD_BRANCH)
    check(old, historic, True)
    check(new, historic, False)
    for key, value in [('schema_version', version), ('design_sha', OLD_DESIGN),
                       ('design_sha', '681a26b97527348e60e53641caaa1c49514678b3'),
                       ('target_branch', 'work/v0302-unified-cpu-refactor'), ('target_branch','CyxiaOS-V0.30'),
                       ('source_repo','cyllor/other')]:
        item=copy.deepcopy(fixture); item[key]=value; check(new,item,False)
for result, code, expected in [('PASS',0,True),('FAIL',1,True),('NOT_RUN',0,False),('PASS',None,False),('UNKNOWN',None,True)]:
    item=copy.deepcopy(candidate);item['tests'][0].update(result=result,exit_code=code);check(c,item,expected)
for key,value in [('integrable',True),('production_patch','patch.diff'),('status','PASS')]:
    item=copy.deepcopy(request);item[key]=value;check(r,item,False)
item=copy.deepcopy(request);item['experiments'][0]['exit_code']=0;check(r,item,False)
item=copy.deepcopy(request);item['inputs']=[dict(path='inputs/../escape',bytes=1,sha256='a'*64)];check(r,item,False)
print(f'{COUNT}/{COUNT} structural assertions passed; no grant or product verdict')
