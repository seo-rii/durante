"""Measure five alternating launches of four observers per selected input on pinned CPU 1."""
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time

from combined_report import parse_combined
import loop_guest
from observation import parse_report
import prior_guest
from study import encoded


def observe(i, name, solver, rep, mode, plan):
    dest = prior_guest.OUT / f't{i:03d}'
    dest.mkdir()
    report = dest / f'{mode}.json'
    client, validate = {'locality': ('libfrontier_locality.so', parse_report),
                        'single_pass': ('libfrontier_single_pass.so', parse_combined)}[mode]
    root, dr = Path.cwd(), prior_guest.DR
    cmd = ['setarch', 'x86_64', '-R', dr/'bin64/drrun', '-quiet', '-root', dr, '-disable_traces',
           '-vm_size', '32M', '-vmheap_size', '32M', '-c', root/'profile'/client, '-out', report, '--', root/'bin'/solver]
    with (root/'inputs'/name).open('rb') as stdin, tempfile.TemporaryFile(dir=dest) as out, tempfile.TemporaryFile(dir=dest) as err:
        start = time.monotonic_ns()
        p = subprocess.Popen(cmd, stdin=stdin, stdout=out, stderr=err)
        try:
            signal.alarm(120)
            pid, status, used = os.wait4(p.pid, 0)
            end = time.monotonic_ns()
            p.returncode = os.waitstatus_to_exitcode(status)
        except BaseException:
            p.kill()
            p.wait()
            raise
        finally:
            signal.alarm(0)
        out.seek(0)
        err.seek(0)
        assert p.returncode == 0 and pid == p.pid and not err.read(1), (name, mode, p.returncode)
        stdout = sha256(out.read()).hexdigest()
    assert stdout == plan['expected'][name]
    raw = report.read_bytes()
    validate(raw, pid)
    user, system = round(used.ru_utime * 1e6), round(used.ru_stime * 1e6)
    return dict(index=i, graph=name, solver=solver, rep=rep, mode=mode, pid=pid, start_ns=start, end_ns=end,
                user_us=user, system_us=system, cpu_ns=1000*(user+system), stdout_sha256=stdout,
                report_sha256=sha256(raw).hexdigest())


def main():
    plan = json.loads(Path('panel.json').read_bytes())
    platform = prior_guest.platform_record()
    assert platform['affinity'] == [1] and platform['siblings'] == '1'
    prior_guest.OUT.mkdir()
    (prior_guest.OUT/'platform.json').write_bytes(encoded(platform))
    signal.signal(signal.SIGALRM, prior_guest.timed_out)
    with (prior_guest.OUT/'trials.jsonl').open('x', buffering=1) as journal:
        for i, (name, solver, rep, mode, arm) in enumerate(plan['order']):
            if mode == 'histogram':
                row = loop_guest.profiled_trial(i, name, solver, rep, plan)
            elif mode == 'native':
                row = prior_guest.trial(i, name, solver, rep, mode, plan)
            else:
                row = observe(i, name, solver, rep, mode, plan)
            journal.write(json.dumps(dict(row, arm=arm), allow_nan=False) + '\n')


if __name__ == '__main__':
    main()
