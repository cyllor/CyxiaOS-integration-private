"""Structural fixtures only; never executes request commands or authorizes writes."""
import copy
import json
import pathlib
from jsonschema import Draft202012Validator

schema = json.loads(pathlib.Path(__file__).with_name('validation-request-v1.json').read_text())
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
fixture = dict(schema_version=1, kind='validation_request', request_id='FIXTURE-01',
               task_id='Automation_' + 'a'*32, run_id=None, source_repo='cyllor/CyxiaOS',
               base_sha='1'*40, head_sha='2'*40, checkout_sha='3'*40, source_tree_sha='4'*40,
               design_sha='82081bf009310850100be8c6bddaa1b64631dc67', design_refs=['F15'],
               target_branch='work/v0302-unified-cpu-refactor', related_package=None,
               integrable=False, production_patch=None, status='REQUESTED_NOT_RUN', inputs=[],
               experiments=[dict(id='CASE-01', argv=['fixture-only'], target='x86_64',
                                 profile='release', features=['os-runtime'], proof_class='RUNTIME_QEMU',
                                 timeout_seconds=60, assertions=['fixture assertion'], result='NOT_RUN', exit_code=None)])


def check(name, path, value, expected=False, delete=False):
    obj = copy.deepcopy(fixture)
    target = obj
    for key in path[:-1]:
        target = target[key]
    if path:
        if delete:
            del target[path[-1]]
        else:
            target[path[-1]] = value
    actual = validator.is_valid(obj)
    print(f'{name}: {"PASS" if actual == expected else "FAIL"}')
    assert actual == expected, name


if __name__ == '__main__':
    check('no-patch no-input request', [], None, True)
    check('known related package', ['related_package'], 'PACKAGE-01', True)
    check('bound input', ['inputs'], [dict(path='inputs/test.py', bytes=10, sha256='a'*64)], True)
    check('known run', ['run_id'], 'run-fixture', True)
    for key, value in [('kind','candidate'), ('schema_version',2), ('integrable',True),
                       ('production_patch','patch.diff'), ('status','PASS'), ('source_repo','other/repo'),
                       ('target_branch','CyxiaOS-V0.30'), ('design_sha','a'*40), ('base_sha','a'*39),
                       ('checkout_sha','a'*40+'\n'), ('request_id','../escape'), ('task_id','unknown'),
                       ('design_refs',[]), ('experiments',[]), ('authorization','approved'),
                       ('patch_sha256','a'*64)]:
        check('reject '+key, [key], value)
    for key, value in [('result','PASS'), ('exit_code',0), ('timeout_seconds',0),
                       ('timeout_seconds',21601), ('assertions',[]), ('argv',[]),
                       ('features',['a','a']), ('proof_class','FULL_ACCEPTANCE')]:
        check('reject experiment '+key+str(value), ['experiments',0,key], value)
    for path in ['../x','/tmp/x','inputs/../x','inputs/x\n','inputs/x//y']:
        check('reject unsafe path '+repr(path), ['inputs'], [dict(path=path,bytes=1,sha256='a'*64)])
    check('reject oversized input', ['inputs'], [dict(path='inputs/x',bytes=268435457,sha256='a'*64)])
    check('missing checkout', ['checkout_sha'], None, delete=True)
    check('missing patch discriminator', ['production_patch'], None, delete=True)
    check('missing explicit NOT_RUN', ['experiments',0,'result'], None, delete=True)
