"""Measure complete work-clock CLI invocations on the registered guest CPU."""
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'output'
HASH = lambda data: hashlib.sha256(data).hexdigest()
ARMS = ('baseline', 'candidate')

def schedule(plan, phase):
    for pair, size, budget, position in plan['protocol']['rounds'][::2]:
        assert position == 0
        for i, solver in enumerate(plan['cases']):
            for pos in (0, 1):
                arm = ARMS[(pair + i + pos + (phase == 'repeat')) % 2]
                yield pair, solver, size, budget, arm

def cpu_us():
    u = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round(1000000 * (u.ru_utime + u.ru_stime))

def assess(report, status, stdout_sha, expected, tight, limit):
    execution, clock = report['execution'], report['work_budget']
    assert execution['cleanup_complete'] and execution['records_cleanup_complete']
    assert clock['overflow_mask'] == 0 and clock['limit'] == limit
    assert clock['unit'] == 'instructions_plus_movs_stos_bytes_v1'
    counts = [clock[k] for k in ('instructions', 'movs_bytes', 'stos_bytes')]
    if tight:
        assert status != 0 and clock['status'] == 'exceeded' and clock['observation'] == 'live'
        assert execution['state'] == 'work_budget_exceeded' and execution['work_budget_killed_processes'] == 1
        assert sum(counts) > limit
    else:
        assert status == 0 and execution['state'] == 'complete' and execution['exit_code'] == 0
        assert clock['observation'] == 'terminal' and clock['status'] == 'within_budget'
        m = report['measurement']
        assert m['complete'] and m['quality'] == 'uninterrupted' and m['cpuid_profile'] == 'x86-64-v2'
        assert [m['instructions'],m['rep_breakdown']['movs_bytes'],m['rep_breakdown']['stos_bytes']] == counts
        assert stdout_sha == expected
    return counts

def main(phase):
    plan = json.loads((ROOT / 'plan.json').read_bytes())
    config = plan['protocol']
    cg = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().split('::')[-1].strip().lstrip('/')
    pinned = sorted(os.sched_getaffinity(0))
    siblings = Path('/sys/devices/system/cpu/cpu1/topology/thread_siblings_list').read_text().strip()
    assert pinned == [1] and siblings == (cg / 'cpuset.cpus.effective').read_text().strip() == '1'
    boot = HASH(Path('/proc/sys/kernel/random/boot_id').read_text().strip().encode())
    def steal():
        return int(next(l for l in Path('/proc/stat').read_text().splitlines() if l.startswith('cpu1 ')).split()[8])
    first = steal()
    # The runtime and target see identical client paths, working directory and environment across arms.
    client, report_file = ROOT / 'active.so', ROOT / 'result.json'
    with (OUT / 'trials.jsonl').open('x') as fp:
        for index, (pair, solver, size, budget, arm) in enumerate(schedule(plan,phase)):
            family = config['solvers'][solver]
            fixture = plan['cases'][solver]
            if size == 'tiny':
                data, answer = (x.encode() for x in config['tiny'][family])
                expected = HASH(answer)
            else:
                data = (ROOT / 'inputs' / family).read_bytes()
                assert HASH(data) == fixture['stdin_sha256']
                expected = fixture['expected_sha256']
            exe = ROOT / 'bin' / solver
            assert HASH(exe.read_bytes()) == fixture['elf_sha256']
            shutil.copyfile(ROOT / (arm + '.so'), client)
            limit = config['short_budget'] if budget == 'tight' else 2**64 - 1
            args = [ROOT / 'durante','run','--drrun',ROOT / 'dynamorio/bin64/drrun','--client',client,
                    '--report',report_file,'--cpuid-profile','x86-64-v2','--work-budget',str(limit),
                    '--timeout-ms','120000','--',exe]
            start = cpu_us()
            r = subprocess.run(args,input=data,capture_output=True,timeout=130)
            elapsed = cpu_us() - start
            info = json.loads(report_file.read_bytes())
            stdout = HASH(r.stdout)
            assess(info, r.returncode, stdout, expected, budget == 'tight', limit)
            report_file.unlink()
            row = dict(index=index,pair=pair,solver=solver,size=size,budget=budget,arm=arm,cpu_us=elapsed,
                       returncode=r.returncode,stdout_sha256=stdout,report=info)
            fp.write(json.dumps(row,separators=(',',':'))+'\n')
            fp.flush()
    host = dict(boot_sha256=boot, cpus=pinned, siblings=siblings, phase=phase, steal_ticks=steal()-first)
    (OUT / 'platform.json').write_text(json.dumps(host)+'\n')

if __name__ == '__main__':
    main(sys.argv[1])
