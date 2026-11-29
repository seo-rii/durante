"""Check complete CLI records, live stops, CPU pinning and paired end-to-end costs."""
import argparse
from collections import defaultdict
from fractions import Fraction as F
import json
from posixpath import normpath
from pathlib import Path
import re
from statistics import median
import tarfile

from guest import HASH, assess, schedule

HERE = Path(__file__).resolve().parent
FREEZE = 'e42a4a35b1154737df01da76ebb36543cf2dc264'
REG = 'b1eed25a7c4e3b766cddf5d30db10c8b5b298c522ed424f8bceb5841492b4448'
EXEC = re.compile(r'\[(\d+)\].*sched_process_exec:\s+filename=(\S+)\s+pid=(\d+)\s')
BASE = '/var/tmp/durante-pr/'

def read(name, root=HERE):
    return json.loads((root / name).read_bytes())

def verify_trace(trace, rows):
    processes = defaultdict(list)
    for line in trace.splitlines():
        m = EXEC.search(line)
        if m:
            cpu, path, pid = m.groups()
            processes[int(pid)].append((int(cpu),path))
    seen = set()
    for r in rows:
        pid = r['report']['execution']['root_pid']
        events = processes[pid]
        assert pid not in seen and events and all(cpu == 1 for cpu, _ in events)
        seen.add(pid)
        paths = [normpath(path) for _, path in events]
        assert paths == [BASE+'dynamorio/bin64/drrun', BASE+'dynamorio/lib64/release/libdynamorio.so'], paths
    return len(seen)

def cold_cost(cells):
    cold = sum(F(v['paired_median']) <= F(95,100) for k,v in cells.items() if '/tiny/' in k)
    no_regression = all(F(v['paired_median']) <= F(105,100) for k,v in cells.items() if k.endswith('/full/ample'))
    return dict(cold_improvements=cold,full_without_material_regression=no_regression,
                passes=cold >= 3 and no_regression)


def score(rows, plan, phase, accept=cold_cost):
    pairs = defaultdict(dict)
    values = defaultdict(set)
    for i, (row, task) in enumerate(zip(rows, schedule(plan, phase), strict=True)):
        pair, solver, size, budget, arm = task
        assert row['index'] == i and [row[k] for k in ('pair','solver','size','budget','arm')] == list(task)
        assert type(row['cpu_us']) is int and row['cpu_us'] > 0
        config = plan['protocol']
        expected = (plan['cases'][solver]['expected_sha256'] if size == 'full' else
                    HASH(config['tiny'][config['solvers'][solver]][1].encode()))
        tight = budget == 'tight'
        work = assess(row['report'], row['returncode'], row['stdout_sha256'], expected, tight,
                      config['short_budget'] if tight else 2**64-1)
        if not tight:
            values[solver,size].add(tuple(work))
        key = (solver,size,budget,pair)
        assert arm not in pairs[key]
        pairs[key][arm] = row['cpu_us']
    assert len(rows) == 192 and len(values) == 8 and all(len(v) == 1 for v in values.values())
    by_cell = defaultdict(list)
    for (solver,size,budget,pair), sample in sorted(pairs.items()):
        assert set(sample) == {'baseline','candidate'}
        by_cell[solver,size,budget].append(sample)
    cells = {}
    for (solver,size,budget), samples in by_cell.items():
        assert len(samples) == config['pairs']
        ratios = [F(s['candidate'],s['baseline']) for s in samples]
        cells['/'.join([solver,size,budget])] = dict(
            baseline_median_us=median(x['baseline'] for x in samples),
            candidate_median_us=median(x['candidate'] for x in samples),
            paired_median=str(median(ratios)), faster_pairs=sum(r < 1 for r in ratios))
    return dict(cells=cells, **accept(cells),
                unanimous_counts={'/'.join(k):list(next(iter(v))) for k,v in values.items()},
                live_stops=sum(r['budget']=='tight' for r in rows),completed=sum(r['budget']=='ample' for r in rows))


def replay(payload=None, *, root=HERE, freeze=FREEZE, registration_hash=REG, accept=cold_cost):
    reg, plan = read('registration.json', root), read('plan.json', root)
    assert HASH((root/'registration.json').read_bytes()) == registration_hash
    assert HASH((root/'plan.json').read_bytes()) == reg['payload']['plan.json']
    assert HASH((HERE/'guest.py').read_bytes()) == reg['payload']['guest.py']
    assert {k:v for k,v in plan['protocol'].items() if k!='rounds'} == read('protocol.json', root)
    assert reg['expected_rows']=={'.':192}
    if payload:
        assert HASH(payload.read_bytes()) == reg['archive_sha256']
        with tarfile.open(payload) as tar:
            assert {m.name:HASH(tar.extractfile(m).read()) for m in tar} == reg['payload']
    hosts = read('evidence/cloud.json', root)
    assert set(hosts) == {'primary','repeat'}
    for field in ('boot_sha256','boot_disk_id','instance_id'):
        assert len({h[field] for h in hosts.values()}) == 2
    result = {}
    for phase, host in hosts.items():
        platform = host['platform']
        assert platform['machine_type']=='n2d-standard-4' and platform['cpu_platform']=='AMD Milan'
        assert platform['threads_per_core']==1 and not platform['external_ip'] and not platform['service_account']
        assert host['exit']==0 and host['registration_commit']==freeze and host['archive_sha256']==reg['archive_sha256']
        cleanup=host['cleanup']
        assert cleanup['instance_http']==cleanup['boot_disk_http']==404 and cleanup['key_removed']
        p=root/'evidence'/(phase+'.tar.gz')
        assert HASH(p.read_bytes())==host['raw_sha256']
        with tarfile.open(p) as tar:
            placement=json.load(tar.extractfile('output/platform.json'))
            rows=list(map(json.loads,tar.extractfile('output/trials.jsonl')))
            trace=tar.extractfile('output/exec-trace.txt').read().decode()
        assert placement['phase']==phase and placement['boot_sha256']==host['boot_sha256']
        assert placement['cpus']==[1] and placement['siblings']=='1' and placement['steal_ticks']>=0
        result[phase]=dict(**score(rows,plan,phase,accept),trace_verified_processes=verify_trace(trace,rows),steal_ticks=placement['steal_ticks'])
    assert result['primary']['unanimous_counts']==result['repeat']['unanimous_counts']
    return result

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--payload',type=Path)
    p.add_argument('--verify',action='store_true')
    args=p.parse_args()
    result=replay(args.payload)
    if args.verify:
        assert result==read('results.json')
        print("Verified 384 CLI executions, 256 terminal counts and 128 live work-budget stops.")
    else:
        print(json.dumps(result,indent=2))
