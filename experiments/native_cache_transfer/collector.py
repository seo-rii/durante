"""Acquire a fixed list of already-sealed correct native submissions with Callgrind."""
import base64
import gzip
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import resource
import shutil
import signal
from statistics import median
import subprocess
import tempfile
import time

TRIAL=Path('/trial')
EVENTS='Ir Dr Dw I1mr D1mr D1mw ILmr DLmr DLmw Bc Bcm Bi Bim'.split()
OPTIONS=['--tool=callgrind','--cache-sim=yes','--branch-sim=yes','--dump-instr=yes','--collect-jumps=no','--I1=32768,8,64','--D1=32768,8,64','--LL=33554432,16,64']
GEOMETRY={'I1 cache: 32768 B, 64 B, 8-way associative','D1 cache: 32768 B, 64 B, 8-way associative','LL cache: 33554432 B, 64 B, 16-way associative'}
def h(x):return sha256(x).hexdigest()
def dump(path,obj):
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(obj,sort_keys=True,allow_nan=False)+'\n');temp.replace(path)
def event_data(path):
    desc=set();found={}
    with path.open('rt',errors='strict') as f:
        for line in f:
            key,sep,values=line.partition(': ')
            values=values.rstrip()
            if key=='desc':desc.add(values)
            if key in ('events','positions','summary','totals'):
                if key in found:raise ValueError('repeated header')
                found[key]=values.split()
    if found.get('positions')!=['instr','line'] or found.get('events')!=EVENTS or not GEOMETRY<=desc:
        raise ValueError('incomplete geometry or events')
    cols=[]
    for k in ('summary','totals'):
        v=[int(token) for token in found[k]]
        if not 0<len(v)<=len(EVENTS) or min(v)<0:raise ValueError('invalid counts')
        cols.append(dict(zip(EVENTS,v+[0]*(len(EVENTS)-len(v)),strict=True)))
    if cols[0]['Ir']<=0 or cols[0]['Dr']<=0 or cols[0]['Dw']<=0:raise ValueError('empty summary')
    return cols
def compress(source,destination):
    with source.open('rb') as inp,destination.open('xb') as out,gzip.GzipFile(filename='',mtime=0,mode='wb',compresslevel=5,fileobj=out) as gz:
        shutil.copyfileobj(inp,gz)
def ancestor_cap():
    resource.setrlimit(resource.RLIMIT_FSIZE,(16<<20,16<<20))
def run_one(key,case,deadline,out):
    cohort,name=key.split('/')
    source=TRIAL/'inputs'/('seed4' if cohort=='short' else cohort)/(name+'.json.gz')
    wire=gzip.decompress(source.read_bytes());assert h(wire)==case['request_sha256']
    req=json.loads(wire);stdin=req['stdin'].encode();expected=req['expected_stdout'].encode()
    program,=req['binaries'];elf=base64.b64decode(program['data_b64'],validate=True)
    assert h(elf)==case['artifact_digests']['Main'] and h(expected)==case['expected_sha256'] and h(stdin)==case['input_sha256']
    assert elf[:7]==b'\x7fELF\x02\x01\x01' and int.from_bytes(elf[18:20],'little')==62
    rec=dict(status='unavailable',request_sha256=h(wire),stdin_sha256=h(stdin),expected_sha256=h(expected),artifact_sha256=h(elf),
             stdout_sha256=None,tool_cpu_ns=None,tool_wall_ns=None,timeout_s=deadline,events={})
    archive=out/'raw'/cohort/name;archive.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        work=Path(temp);(work/'Main').write_bytes(elf);(work/'Main').chmod(0o500);(work/'stdin').write_bytes(stdin)
        cmd=[str(TRIAL/'tool/usr/bin/valgrind'),*OPTIONS,'--callgrind-out-file=callgrind.out','--log-file=valgrind.log','./Main']
        env=dict(os.environ,VALGRIND_LIB=str(TRIAL/'tool/usr/libexec/valgrind'),LC_ALL='C',PATH='/usr/bin:/bin')
        with (work/'stdin').open('rb') as inp,(work/'stdout').open('wb') as stdout,(work/'stderr').open('wb') as stderr:
            start=time.monotonic_ns()
            child=subprocess.Popen(cmd,stdin=inp,stdout=stdout,stderr=stderr,cwd=work,env=env,start_new_session=True,preexec_fn=ancestor_cap)
            timed_out=False
            while True:
                pid,status,ru=os.wait4(child.pid,os.WNOHANG)
                if pid:break
                if time.monotonic_ns()-start>=deadline*10**9:
                    try:os.killpg(child.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
                    _,status,ru=os.wait4(child.pid,0);timed_out=True;break
                time.sleep(.02)
            child.returncode=os.waitstatus_to_exitcode(status);rec['returncode']=child.returncode
            rec['tool_wall_ns']=time.monotonic_ns()-start;rec['tool_user_ns']=round(ru.ru_utime*1e9);rec['tool_system_ns']=round(ru.ru_stime*1e9);rec['tool_cpu_ns']=rec['tool_system_ns']+rec['tool_user_ns']
        actual=(work/'stdout').read_bytes();rec['stdout_sha256']=h(actual);rec['stdout_bytes']=len(actual)
        raw={}
        for leaf in ('stdout','stderr','valgrind.log','callgrind.out'):
            pp=work/leaf
            if pp.exists():
                dest=archive/(leaf+'.gz');compress(pp,dest)
                raw[leaf]=dict(bytes=pp.stat().st_size,sha256=h(pp.read_bytes()),gzip_sha256=h(dest.read_bytes()))
        rec['raw']=raw
        if timed_out:rec['status']='timeout'
        elif child.returncode:rec['reason']='tool or target exited nonzero'
        elif actual!=expected:rec['status']='incorrect'
        else:
            try:rec['events'],rec['raw_totals']=event_data(work/'callgrind.out');rec['status']='complete'
            except (ValueError,KeyError,OSError) as e:rec['reason']=str(e)
    dump(archive/'receipt.json',rec)
    return rec
def main():
    out=Path.cwd();protocol=json.loads((TRIAL/'protocol.json').read_bytes())
    refs=json.loads((TRIAL/'references.json').read_bytes())
    names=sorted(refs,key=lambda n:h(('durante-cachegrind-native92-v1/'+n).encode()))
    assert [r['name'] for r in protocol['enrolled']]==names and len(names)==92 and os.sched_getaffinity(0)=={1}
    assert protocol['options']==OPTIONS
    assert sum(r['wall_s'] for r in protocol['enrolled'])==5050
    output={}
    for row in protocol['enrolled']:
        key=row['name'];c=refs[key]
        seconds=min(240,max(30,20+math.ceil(60*median(c['ordinary_ns'])/1e9)));assert row['wall_s']==seconds
        try:output[key]=run_one(key,c,seconds,out)
        except (ValueError,AssertionError,OSError) as e:
            output[key]=dict(status='unavailable',events={},tool_cpu_ns=None,tool_wall_ns=None,stdin_sha256=c['input_sha256'],
                artifact_sha256=c['artifact_digests']['Main'],expected_sha256=c['expected_sha256'],stdout_sha256=None,request_sha256=c['request_sha256'],reason=f'{type(e).__name__}: {e}')
        dump(out/'events.json',output)
    print('retained',len(output),'registered outcomes',flush=True)
if __name__=='__main__':main()
