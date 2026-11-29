"""Replay every terminal record, on-guest calibration and forecast before scoring."""
import argparse
import gzip
import subprocess
import types
import json
import tarfile
from pathlib import Path

from ordering import bounds
from stats import score
from study import GRAPHS, NEW, counters, digest, encoded, forecasts, frozen_fit, historical, schedule, training_labels

HERE = Path(__file__).resolve().parent


def read_inputs(directory, registration):
    known = {}
    for phase, expected in registration['native_archives'].items():
        assert digest((directory / (phase + '.tar.gz')).read_bytes()) == expected, phase
        known[phase] = historical(directory, phase)
    journal = known['primary']
    expected = {}
    for graph in GRAPHS:
        rows = [r for r in journal if r['cell'][0] == graph and r['cell'][2:] == [4000, 'full-clock']]
        assert len(rows) == 36
        hashes = {digest(r['stdout'].encode()) for r in rows}
        assert len(hashes) == 1
        expected[graph] = hashes.pop()
    return known, dict(expected=expected, training=training_labels(journal))


def reader(expected_hash, commit):
    root = HERE.parents[1]
    data = (root / 'collect.py').read_bytes()
    if digest(data) != expected_hash:
        data = subprocess.check_output(['git', '-C', root, 'show', commit + ':collect.py'])
    assert digest(data) == expected_hash
    module = types.ModuleType('registered_durante_collector')
    exec(compile(data, 'collect.py', 'exec'), module.__dict__)
    return module


def check_journal(archive, platform, plan, parser):
    by_name = {m.name: m for m in archive.getmembers()}
    assert len(by_name) == len(archive.getmembers())
    assert all(m.isfile() or m.isdir() for m in by_name.values())
    files = {name for name, m in by_name.items() if m.isfile()}
    expected_files = {'output/' + name for name in ('platform.json', 'trials.jsonl', 'fit.json', 'forecast.json')}

    def raw(name):
        return archive.extractfile(by_name['output/' + name]).read()

    rows = [json.loads(line) for line in raw('trials.jsonl').splitlines()]
    order = schedule()
    assert len(rows) == len(order) == 264
    meta = json.loads(raw('platform.json'))
    assert meta['affinity'] == [1] and meta['siblings'] == '1' and meta['boot_sha256'] == platform['raw']['boot_sha256']
    fit_raw, forecast_raw = raw('fit.json'), raw('forecast.json')
    assert encoded(frozen_fit(rows[:216], plan['training'])) == fit_raw
    prices = json.loads(fit_raw)
    assert encoded(forecasts(rows[:252], prices)) == forecast_raw
    fit_hash, prediction_hash = digest(fit_raw), digest(forecast_raw)
    previous = 0
    for i, (row, cell) in enumerate(zip(rows, order)):
        g, s, rep, mode = cell
        assert (row['graph'], row['solver'], row['rep'], row['mode']) == cell and row['index'] == i
        assert row['stdout_sha256'] == plan['expected'][g]
        assert previous <= row['start_ns'] < row['end_ns']
        previous = row['end_ns']
        assert row['user_us'] >= 0 and row['system_us'] >= 0
        assert row['cpu_ns'] == (row['user_us'] + row['system_us']) * 1000 > 0
        assert row['fit_sha256'] == (fit_hash if s == NEW else None)
        assert row['forecast_sha256'] == (prediction_hash if mode == 'native' else None)
        if mode == 'native':
            assert 'features' not in row
            continue
        pid = row['pid']
        name = 't%03d/records/process-%d.jsonl' % (i, pid)
        live = 't%03d/live.bin' % i
        expected_files.update(('output/' + name, 'output/' + live))
        report = parser.aggregate({pid: parser.parse_records(pid, raw(name))}, pid)
        assert counters(report, mode, raw(live)) == row['features']
    assert expected_files == files, files ^ expected_files
    return rows, prices


def evaluate(reference):
    registration = json.loads((HERE / 'registration.json').read_bytes())
    hashes = {v['file']: v['sha256'] for v in registration['files']}
    for name in ('model.py', 'study.py', 'guest.py'):
        assert digest((HERE / name).read_bytes()) == hashes[name]
    assert digest((HERE / 'lazy_snapshot.cpp').read_bytes()) == registration['lazy_source_sha256']
    receipts = json.loads((HERE / 'evidence/cloud.json').read_bytes())
    raw = HERE / 'evidence/guest.tar.gz'
    assert receipts['registration']['payload_sha256'] == registration['archive_sha256']
    assert receipts['registration']['remote_head'] == receipts['registration']['commit']
    assert receipts['registration']['registration_sha256'] == digest((HERE / 'registration.json').read_bytes())
    cloud = receipts['platform']
    assert (cloud['threads_per_core'], cloud['machine_type'], cloud['cpu_platform']) == (1, 'n2d-standard-4', 'AMD Milan')
    assert cloud['disk_auto_delete'] and not (cloud['service_account'] or cloud['external_ip'])
    assert receipts['guest_exit']['returncode'] == 0 and receipts['raw']['rows'] == 264
    assert receipts['raw']['local_sha256'] == receipts['raw']['remote_sha256'] == digest(raw.read_bytes())
    assert receipts['cleanup']['instance_http'] == receipts['cleanup']['boot_disk_http'] == 404
    cleanup = receipts['independent_cleanup']
    assert cleanup['instances'] == cleanup['disks'] == 404 and cleanup['key_absent'] and receipts['cleanup']['key_removed']
    assert cleanup['name'] == receipts['attempt']['name']
    known, plan = read_inputs(reference, registration)
    assert digest(encoded(plan)) == hashes['panel.json']
    with tarfile.open(raw) as archive:
        rows, prices = check_journal(archive, receipts, plan, reader(hashes['reader.py'], receipts['registration']['commit']))
    result = score(rows, prices, known, plan)
    groups = {boot: v['groups']['historical_holdout'] for boot, v in result['known'].items()}
    groups['fresh'] = result['fresh']['methods']
    improvement = {}
    for name, methods in groups.items():
        base, candidate = methods['fixed_178282'], methods['fitted_cycles_bytes']
        improvement[name] = (candidate['median_absolute_error_percent'] < base['median_absolute_error_percent']
                             and candidate['within_20_percent'] > base['within_20_percent'])
    classifications = [cell['predictions']['fitted_cycles_bytes']['verdict']
                       for cell in result['known']['primary']['cells']]
    cost = {}
    for mode in ('ordinary', 'latency', 'both', 'native'):
        runs = [r for r in rows if r['mode'] == mode]
        cost[mode] = dict(trials=len(runs), cpu_ns=sum(r['cpu_ns'] for r in runs),
                          elapsed_ns=sum(r['end_ns'] - r['start_ns'] for r in runs))
    return dict(prices=prices, exploratory_bounds=bounds(result), primary_transfer_gate=all(improvement.values()), improvements=improvement,
                all_unanimous_original_verdicts_match=not any(v.startswith('false_') for v in classifications),
                collection_totals=cost, **result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path, help="aonohako 64ms study's evidence directory")
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('replay requires assertions')
    result = evaluate(args.reference)
    encoded_result = encoded(result)
    path = HERE / 'results.json.gz'
    if args.write:
        with path.open('wb') as out, gzip.GzipFile(filename='', fileobj=out, mode='wb', mtime=0) as zipped:
            zipped.write(encoded_result)
    else:
        assert gzip.decompress(path.read_bytes()) == encoded_result
    print('Verified 264 scheduled trials, 252 terminal reports and live snapshots, 12 original training cells, four pre-native forecasts, both source HTTP archives and cleanup.')
