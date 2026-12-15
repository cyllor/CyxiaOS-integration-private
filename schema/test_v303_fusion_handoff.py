"""Structural fixtures only: no request execution, no grant, no product verdict."""
import copy
import hashlib
import json
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).parent
DESIGN = 'e77c66a89b3458200d61a239f1790cddc3d193d8'
DIGEST = '3235af6b3353ed97b069a379d5457236247e6964cbc3697367a5a889b3cd72c1'
OLD = 'af39191ee6028e7fddd29835e881681ea7e6ca1f'
BRANCH = 'work/v0303-unified-integration'
COUNT = 0

def load(name, expected_blob=None):
    raw = (ROOT / name).read_bytes()
    if expected_blob:
        assert hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == expected_blob
    schema = json.loads(raw)
    Draft202012Validator.check_schema(schema)
    return schema

def check(schema, obj, expected):
    global COUNT
    assert Draft202012Validator(schema).is_valid(obj) == expected, obj
    COUNT += 1

def replace(schema, fixture, key, value):
    bad = copy.deepcopy(fixture)
    bad[key] = value
    check(schema, bad, False)

oldc = load('candidate-v4.json', '89cc8a9acad9a5d8a75c95b41e6387de2e602cc1')
oldr = load('validation-request-v3.json', 'bca8176320527ead5ecaac434df77e146c8490d6')
c = load('candidate-v5.json')
r = load('validation-request-v4.json')
base = '1'*40
tree = '2'*40
historicc = dict(schema_version=4, package_id='FIXTURE-ONLY', source_repo='cyllor/CyxiaOS',
    base_sha=base, design_sha=OLD, target_branch=BRANCH, files=['tools/a.py'],
    patch_sha256='a'*64, evidence_sha256='b'*64,
    tests=[dict(command='fixture-only', exit_code=None, source_tree_sha=tree, result='NOT_RUN')])
historicr = dict(schema_version=3, kind='validation_request', request_id='FIXTURE-ONLY',
    task_id='Automation_'+'a'*32, run_id=None, source_repo='cyllor/CyxiaOS', base_sha=base,
    head_sha=base, checkout_sha=base, source_tree_sha=tree, design_sha=OLD, design_refs=['F15'],
    target_branch=BRANCH, related_package=None, integrable=False, production_patch=None,
    status='REQUESTED_NOT_RUN', inputs=[], experiments=[dict(id='CASE-01', argv=['fixture-only'],
    target='x86_64', profile='release', features=[], proof_class='AUXILIARY', timeout_seconds=60,
    assertions=['fixture assertion'], result='NOT_RUN', exit_code=None)])
candidate = dict(historicc, schema_version=5, design_sha=DESIGN, design_source_set_sha256=DIGEST,
    task_id='Automation_'+'a'*32, run_id=None, base_tree=tree, head_sha='3'*40, head_tree='4'*40,
    patch_bytes=1, evidence_bytes=1, design_refs=['F15'])
request = dict(historicr, schema_version=4, design_sha=DESIGN, design_source_set_sha256=DIGEST, base_tree=tree)
for old, new, historic, fixture in ((oldc,c,historicc,candidate),(oldr,r,historicr,request)):
    check(old,historic,True)
    check(new,historic,False)
    check(new,fixture,True)
    check(old,fixture,False)
    for key,value in [('schema_version',historic['schema_version']),('design_sha',OLD),
                      ('design_source_set_sha256','0'*64),('target_branch','CyxiaOS-V0.30'),
                      ('target_branch','work/v0302-unified-cpu-refactor'),('source_repo','cyllor/other'),
                      ('base_tree','invalid')]:
        replace(new,fixture,key,value)
    for key in ('design_source_set_sha256','base_tree','task_id','run_id'):
        bad=copy.deepcopy(fixture); del bad[key]; check(new,bad,False)
for key,value in [('patch_bytes',0),('evidence_bytes',0),('head_tree','invalid'),('design_refs',[])]:
    replace(c,candidate,key,value)
for result,code,expected in [('PASS',0,True),('PASS',1,False),('FAIL',0,False),('FAIL',101,True),
                             ('NOT_RUN',None,True),('NOT_RUN',0,False),('PASS',None,False),('UNKNOWN',None,True)]:
    item=copy.deepcopy(candidate); item['tests'][0].update(result=result,exit_code=code); check(c,item,expected)
for key,value in [('integrable',True),('production_patch','patch.diff'),('status','PASS')]:
    replace(r,request,key,value)
item=copy.deepcopy(request); item['experiments'][0]['exit_code']=0; check(r,item,False)
item=copy.deepcopy(request); item['inputs']=[dict(path='inputs/../escape',bytes=1,sha256='a'*64)]; check(r,item,False)
print(f'{COUNT}/{COUNT} structural assertions passed; no grant or product verdict')
