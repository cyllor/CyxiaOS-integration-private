import hashlib,json,pathlib,subprocess,sys,zipfile,shutil,io
root=pathlib.Path(__file__).resolve().parent
archive=root.parent/'R211-preparation.zip'
expected='ed6af0e6b144dd46f39eca2b8c86e172334c93dad65f93a1003033228042e2ed'
sha=lambda b:hashlib.sha256(b).hexdigest()
assert sha(archive.read_bytes())==expected
out=root/'reproduced-package'
assert not out.exists(), 'Use a new output directory, do not overwrite evidence'
with zipfile.ZipFile(archive) as z:
 assert z.testzip() is None
 assert z.read('commit.txt').strip()==b'6c3899fc0e9536d385507f19fbfa556a02b74888'
 assert z.read('tree.txt').strip()==b'04ede22f0c69dce07ea69b1fbb858858ecb50cd1'
 man=json.loads(z.read('package/package_manifest.json'))
 fresh='package/results/ci-47842310721-1/'
 before={r['path']:z.read('package/'+r['path']) for r in man['files']}
 assert len(before)==len(man['files'])==64
 for r in man['files']:
  b=before[r['path']];assert len(b)==r['bytes'] and sha(b)==r['sha256'],r['path']
 for n in ['package_manifest.json','SHA256SUMS.txt']:before[n]=z.read('package/'+n)
 for n,b in before.items():
  p=out/n;assert p.resolve().is_relative_to(out.resolve());p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
 assert len(list(p for p in out.rglob('*') if p.is_file()))==66
 old=json.loads(z.read(fresh+'run_summary.json'))
 for c in old['commands']:
  assert c['returncode']==0
  for stream in ['stdout','stderr']:assert sha(z.read(fresh+c['stage']+'.'+stream+'.txt'))==c[stream+'_sha256']
 old_models={g:json.loads(z.read(fresh+g+'_model_results.json')) for g in ['core','security']}
 for g,j in old_models.items():assert sha(before['models/'+g+'_models.py'])==j['script_sha256']
 print('archive/member/manifest/log checks passed',len(z.namelist()),len(before),len(old['commands'])*2,flush=True)
 # separately confirm baseline ZIP CRC and exact embedded source digests
 baseline=before['baseline/CyxiaOS-V0.30.3_设计文档包.zip']; reg=json.loads(before['contracts/freeze_register.json'])
 with zipfile.ZipFile(io.BytesIO(baseline)) as inner:
  assert inner.testzip() is None
  for f in reg['source_documents']:assert sha(inner.read('CyxiaOS-V0.30.3/'+f['path']))==f['sha256']
  inner_count=len(inner.namelist())
 snap=json.loads(before['source_snapshot/source_manifest.json'])
 for f in snap['selected_files']:
  b=before['source_snapshot/git/'+f['path']]; assert len(b)==f['bytes'] and sha(b)==f['sha256'];assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==f['git_blob_sha1']
 print('historical source bindings',len(reg['source_documents']),len(snap['selected_files']),flush=True)
cmd=[sys.executable,'-B',str(out/'tools/run_all.py'),'--output','results/r211-reproduction']
proc=subprocess.run(cmd,capture_output=True,timeout=90)
(root/'reproduction.stdout').write_bytes(proc.stdout);(root/'reproduction.stderr').write_bytes(proc.stderr)
print('runner exit',proc.returncode,proc.stdout.decode(),proc.stderr.decode(),flush=True)
assert proc.returncode==0
newroot=out/'results/r211-reproduction'; new=json.loads((newroot/'run_summary.json').read_bytes())
fields=['models','finite_reachable_states','finite_edges_checked','deliberate_mutations_detected','validator_fixture_count','cli_negative_cases','identity_count','open_freeze_check_items','unbound_deployment_parameters','formal_MODEL_CHECK_status','native_runtime_status','formal_gates']
assert all(new[k]==old[k] for k in fields)
# Check entire model-specific output, excluding host elapsed-time observations.
def normalize(x):
 if isinstance(x,dict):return {k:normalize(v) for k,v in x.items() if k!='elapsed_seconds_host_only'}
 if isinstance(x,list):return [normalize(v) for v in x]
 return x
rows=[]
for g,j in old_models.items():
 n=json.loads((newroot/(g+'_model_results.json')).read_bytes())
 for a,b in zip(j['models'],n['models'],strict=True):
  match=normalize(a)==normalize(b)
  rows.append({'model':a['model'],'group':g,'full_model_equal_excluding_host_elapsed_seconds':match,'baseline_states':a['baseline'].get('reachable_states',a['baseline'].get('reachable_states_discovered')),'baseline_edges':a['baseline'].get('examined_edges',a['baseline'].get('transitions_checked')),'mutation_count':len(a.get('negative_controls',a.get('guard_mutations',[])))})
 print(g,'model rows',rows[-len(j['models']):],flush=True)
assert len(rows)==6
# compare invariant summaries even if witness traversal depends on Python version
for r in rows:assert r['full_model_equal_excluding_host_elapsed_seconds'],r
assert all((out/p).read_bytes()==b for p,b in before.items())
added=[str(p.relative_to(out)) for p in out.rglob('*') if p.is_file() and str(p.relative_to(out)) not in before];assert all(p.startswith('results/r211-reproduction/') for p in added)
report={'artifact_sha256':expected,'outer_members':91,'inner_members':inner_count,'manifest_files':64,'canonical_files_unchanged':66,'historical_source_commit':snap['source_commit'],'historical_source_documents':len(reg['source_documents']),'historical_source_files':len(snap['selected_files']),'ci_run':47842310721,'local_python':sys.version,'command':cmd,'returncode':proc.returncode,'summary':{k:new[k] for k in fields},'models':rows,'new_files':added,'formal_verdict':False,'limits':'Producer replay, not independent transition-system proof or runtime evidence. No replacement of normative source.'}
(root/'audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print('PASS canonical inventory unchanged, six model results match except host elapsed time')
