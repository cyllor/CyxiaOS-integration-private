"""Bounded source-level reconstruction, not a native page table walk."""
import hashlib, json, re, subprocess, sys, tempfile, zipfile
from pathlib import Path
P=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
archives={16056586171:'bfb60f68affc0894390132e09b2ec231576291991cddb9070040f92469e9399d',16054939652:'28575a723d51e4c82e60686cd9b12ad924131bc46a46e33d8f026be1cb704020'}
source=(P/'kernel_space.before.rs').read_bytes();after=(P/'kernel_space.after.rs').read_bytes()
assert subprocess.check_output(['git','hash-object',str(P/'kernel_space.before.rs')],text=True).strip()=='55104bc5bd514e80d00041c2feb79f6369fdf9c1'
reports=[]; first=None
for aid,d in archives.items():
    raw=(P.parent/f'R208-{aid}.zip').read_bytes();assert sha(raw)==d
    with zipfile.ZipFile(P.parent/f'R208-{aid}.zip') as z:
        assert z.testzip() is None
        b=z.read('x86-candidate-on/build/kernel.elf');m=json.loads(z.read('x86-candidate-on/build/build-manifest.json'))
        assert sha(b)==m['artifacts']['kernel.elf'] and sha(source)==m['sources']['crates/arch-x86_64/src/kernel_space.rs']
        assert m['profile']=='dev' and m['features']==['os-runtime','v0302-candidate'] and m['ram_mib']==1024
        reports.append({'artifact':aid,'zip_sha256':d,'elf_sha256':sha(b),'source_sha256':sha(source),'profile':m['profile'],'ram_mib':m['ram_mib']})
        if first is None:first=b
        else:assert first==b
with tempfile.NamedTemporaryFile() as tmp:
    tmp.write(first);tmp.flush();symout=subprocess.check_output(['readelf','-sW',tmp.name],text=True)
syms={};stacks=[]
for line in symout.splitlines():
    fields=line.split()
    if len(fields)>=8 and fields[0].endswith(':'):
        sym=fields[7]
        if sym.startswith('__') or sym.startswith('x86_ap_trampoline'):syms[sym]=int(fields[1],16)
        if re.search(r'7runtime6STACKS17h',sym):stacks.append((int(fields[1],16),int(fields[2],0)))
assert len(stacks)==1
KERNEL_BASE=0xffff800000000000;RAM=1<<30;PAGE=4096;TRAMP=0x7000;MAIL=0x8000
text=(syms['__text_start']-KERNEL_BASE,syms['__text_end']-KERNEL_BASE)
rodata=(syms['__rodata_start']-KERNEL_BASE,syms['__rodata_end']-KERNEL_BASE)
base,stack_size=stacks[0];base-=KERNEL_BASE
# Exact repr(C, align(4096)) Stacks: guard, kernel, trap_guard, trap, ist_guard, ist.
stride=4096+65536+4096+32768+4096+16384;assert stride*3==stack_size
starts=[syms[x]-KERNEL_BASE for x in ('__stack_guard_start','__trap_stack_guard','__df_stack_guard')]
starts += [base+i*stride+j for i in range(3) for j in (0,4096+65536,4096+65536+4096+32768)]
assert len(set(starts))==12 and all(g%PAGE==0 for g in starts)
assert syms['x86_ap_trampoline_end']-syms['x86_ap_trampoline_start']==278

def reconstruct(code):
    c=code.decode();assert 'const P: u64 = 1;' in c and 'const W: u64 = 2;' in c and 'const NX: u64 = 1 << 63;' in c
    flags=c.split('let flags = if address == 0',1)[1].split('(*leaves.add(i)).0[j] = flags;',1)[0]
    # Strictly pin all old branches plus the one candidate branch; reject model drift.
    compact=lambda x:re.sub(r'\s+','',re.sub(r'//[^\n]*','',x))
    common='''|| address >= layout.ram_bytes || layout.guards.iter().any(|&(a, b)| (a..b).contains(&address)) {0}'''
    tail='''else if (layout.text.0..layout.text.1).contains(&address) {address | P} else if (layout.rodata.0..layout.rodata.1).contains(&address) {address | P | NX} else {address | P | W | NX};'''
    special='''else if address == crate::ap_boot::TRAMPOLINE_PHYSICAL {address | P | NX}'''
    candidate=compact(flags)==compact(common+special+tail)
    assert candidate or compact(flags)==compact(common+tail), 'unrecognized PTE predicate'
    assert '(*low_pt).0[7] = 0x7000 | P;' in c and '(*low_pt).0[8] = 0x8000 | P | W | NX;' in c
    assert '(*root).0[256] = physical(pdpt) | P | W;' in c and '(*root).0[0] = physical(low_pdpt) | P | W;' in c
    assert '(*low_pdpt).0[0] = physical(low_pd) | P | W;' in c and '(*low_pd).0[0] = physical(low_pt) | P | W;' in c
    guard=c.split('pub unsafe fn set_direct_permissions(physical: u64, writable: bool) -> Result<(), Error> {',1)[1].split('return Err(Error::Address);',1)[0]
    expected='if physical == 0'+(' || physical == crate::ap_boot::TRAMPOLINE_PHYSICAL' if candidate else '')+' || physical >= RUNTIME_RAM_BYTES || physical % 4096 != 0 {'
    assert compact(guard)==compact(expected)
    assert 'entry.write_volatile((old & !W) | NX | if writable { W } else { 0 });' in c
    P,W,NX=1,2,1<<63
    def leaf(a):
        if a==0 or a>=RAM or a in starts:return 0
        if candidate and a==TRAMP:return a|P|NX
        if text[0]<=a<text[1]:return a|P
        if rodata[0]<=a<rodata[1]:return a|P|NX
        return a|P|W|NX
    high=[leaf(a) for a in range(0,RAM,PAGE)]
    low={TRAMP:TRAMP|P,MAIL:MAIL|P|W|NX}
    conflicts=[a for a,l in low.items() if l&P and high[a//PAGE]&P and (((l&W)!=0 and not high[a//PAGE]&NX) or ((high[a//PAGE]&W)!=0 and not l&NX))]
    def set_perm(a,w):
        if a==0 or (candidate and a==TRAMP) or a>=RAM or a%PAGE:return None
        old=high[a//PAGE]
        if not old&P or old&0x000ffffffffff000!=a:return None
        return (old&~W)|NX|(W if w else 0)
    checks={'trampoline_alias_not_writable':not high[TRAMP//PAGE]&W,'trampoline_high_nx':bool(high[TRAMP//PAGE]&NX),'trampoline_low_rx':low[TRAMP]==TRAMP|P,'trampoline_cannot_regrant_rw':set_perm(TRAMP,True) is None,'trampoline_rejects_general_permission_api':set_perm(TRAMP,False) is None,'mailbox_low_rw_nx':low[MAIL]==MAIL|P|W|NX,'mailbox_high_rw_nx':high[MAIL//PAGE]==MAIL|P|W|NX,'guard_pages_unmapped':all(high[a//PAGE]==0 for a in starts),'null_unmapped':high[0]==0,'text_rx':all(high[a//PAGE]==a|P for a in range(*text,PAGE)),'rodata_ro_nx':all(high[a//PAGE]==a|P|NX for a in range(*rodata,PAGE)),'normal_data_permission_transition':set_perm(0x9000,True)==0x9000|P|W|NX and set_perm(0x9000,False)==0x9000|P|NX,'invalid_permission_inputs_rejected':all(set_perm(a,True) is None for a in (0,1,RAM,RAM+PAGE,*starts)),'no_low_high_wx_alias_conflict':not conflicts}
    return high,low,checks,conflicts
old,lo,red,oc=reconstruct(source);new,ln,green,nc=reconstruct(after)
changed=[i*PAGE for i,(a,b) in enumerate(zip(old,new)) if a!=b];assert changed==[TRAMP] and lo==ln
assert oc==[TRAMP] and not nc and all(green.values())
assert {k for k,v in red.items() if not v}=={'trampoline_alias_not_writable','trampoline_cannot_regrant_rw','trampoline_rejects_general_permission_api','no_low_high_wx_alias_conflict'}
result={'class':'source_reconstruction_with_historical_elf_NOT_RUNTIME','archives':reports,'source_before_sha256':sha(source),'source_after_sha256':sha(after),'text':list(map(hex,text)),'rodata':list(map(hex,rodata)),'guard_pages':[hex(x) for x in starts],'trampoline_bytes':278,'leaf_pages':len(old),'changed_leaf_pages':[hex(x) for x in changed],'old_alias_conflicts':[hex(x) for x in oc],'new_alias_conflicts':[hex(x) for x in nc],'old_trampoline_high_pte':hex(old[TRAMP//PAGE]),'new_trampoline_high_pte':hex(new[TRAMP//PAGE]),'low_trampoline_pte':hex(lo[TRAMP]),'old_checks':red,'new_checks':green,'native_page_table_walk':'NOT_RUN','rust_build':'NOT_RUN','formal_verdict':False}
(P/'ap-alias-audit.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2));print(f"static obligations: RED {sum(red.values())}/{len(red)} GREEN {sum(green.values())}/{len(green)}")
