"""Run only on the registered CPU1 SMT-off guest using the manifest's payload."""
import json
import os
import platform
import signal
import subprocess
import time
from pathlib import Path

import reader
from study import NEW, counters, digest, encoded, forecasts, frozen_fit, schedule

ROOT = Path.cwd()
OUT = ROOT / 'output'
RUNTIME = ROOT / 'runtime'
DR = RUNTIME / 'dynamorio'


def platform_record():
    def read(path):
        return Path(path).read_text().strip()
    return dict(affinity=sorted(os.sched_getaffinity(0)), siblings=read('/sys/devices/system/cpu/cpu1/topology/thread_siblings_list'),
                boot_sha256=digest(read('/proc/sys/kernel/random/boot_id').encode()), kernel=platform.release(),
                model=next(line.split(':')[-1].strip() for line in read('/proc/cpuinfo').splitlines() if line.startswith('model name')))


def trial(number, graph, solver, rep, mode, plan):
    dest = OUT / ('t%03d' % number)
    dest.mkdir()
    target = [str(ROOT / 'bin' / solver)]
    live = dest / 'live.bin'
    if mode != 'native':
        records = dest / 'records'
        records.mkdir()
        live.write_bytes(bytes(48))
        options = ['-outdir', str(records), '-rep_bytes', '-cpuid_profile', 'x86-64-v2',
                   '-live_work_v1', str(live), '-live_work_require_eligible']
        if mode in ('latency', 'both'):
            options.append('-latency_bound')
        if mode == 'both':
            options.append('-memory_operand_bytes')
        target = [str(DR / 'bin64/drrun'), '-quiet', '-root', str(DR), '-client', str(RUNTIME / 'lib/libdurante.so'),
                  '00000000', ' '.join(options), '-follow_children', '-disable_traces', '-vm_size', '32M', '-vmheap_size', '32M', '--', *target]
    # GNU setarch execs the next program. With one static process, wait4 of the
    # child measures the whole launch (including the small setarch cost).
    with (ROOT / 'inputs' / graph).open('rb') as inp, (dest / 'stdout').open('wb') as out, (dest / 'stderr').open('wb') as err:
        start = time.monotonic_ns()
        p = subprocess.Popen(['setarch', 'x86_64', '-R', *target], stdin=inp, stdout=out, stderr=err)
        try:
            signal.alarm(120)
            pid, status, ru = os.wait4(p.pid, 0)
        except BaseException:
            p.kill()
            p.wait()
            raise
        finally:
            signal.alarm(0)
        end = time.monotonic_ns()
        p.returncode = os.waitstatus_to_exitcode(status)
    assert p.returncode == 0 and pid == p.pid, (graph, solver, mode, p.returncode)
    output_hash = digest((dest / 'stdout').read_bytes())
    assert output_hash == plan['expected'][graph]
    (dest / 'stdout').unlink()
    assert (dest / 'stderr').stat().st_size == 0, (dest / 'stderr').read_text()[:250]
    (dest / 'stderr').unlink()
    user_us, system_us = round(ru.ru_utime * 1e6), round(ru.ru_stime * 1e6)
    row = dict(index=number, graph=graph, solver=solver, rep=rep, mode=mode, pid=pid, start_ns=start, end_ns=end,
               user_us=user_us, system_us=system_us, cpu_ns=(user_us + system_us) * 1000, stdout_sha256=output_hash)
    if mode != 'native':
        row['features'] = counters(reader.collect(records, pid), mode, live.read_bytes())
    return row


def timed_out(signum, frame):
    raise TimeoutError('120s per-trial safeguard')


def main():
    platform_info = platform_record()
    assert platform_info['affinity'] == [1] and platform_info['siblings'] == '1'
    OUT.mkdir()
    (OUT / 'platform.json').write_bytes(encoded(platform_info))
    plan = json.loads(Path('panel.json').read_bytes())
    signal.signal(signal.SIGALRM, timed_out)
    rows = []
    fit_hash = prediction_hash = None
    with (OUT / 'trials.jsonl').open('x', buffering=1) as journal:
        for n, (g, s, r, m) in enumerate(schedule()):
            if s == NEW and fit_hash is None:
                assert n == 216
                prices = frozen_fit(rows, plan['training'])
                frozen = encoded(prices)
                (OUT / 'fit.json').write_bytes(frozen)
                fit_hash = digest(frozen)
            if m == 'native' and prediction_hash is None:
                assert n == 252
                frozen = encoded(forecasts(rows, prices))
                (OUT / 'forecast.json').write_bytes(frozen)
                prediction_hash = digest(frozen)
            row = trial(n, g, s, r, m, plan)
            row.update(fit_sha256=fit_hash, forecast_sha256=prediction_hash)
            journal.write(json.dumps(row, allow_nan=False) + '\n')
            rows.append(row)


if __name__ == '__main__':
    main()
