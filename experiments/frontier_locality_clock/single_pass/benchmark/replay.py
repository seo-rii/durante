"""Check the two observed reports against separate probes and compare whole-launch CPU."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
from experiments.frontier_locality_clock.combined_report import parse_combined
from experiments.frontier_locality_clock.observation import parse_report
from experiments.frontier_locality_clock.single_pass.benchmark import prepare as package
from experiments.frontier_short_clock.replay import replay_panel
from experiments.frontier_short_clock.prepare import encoded

FREEZE = 'd9947caf38dd87af620388dd99b31c5ce2b16460'
PREDICTIONS_SHA = '8e6a48934e9a9448529a5b227e18d88a948edc98bf8772e7f6899550da2982d6'


def report_row(row, read):
    mode = row['mode']
    parse = {'locality': parse_report, 'single_pass': parse_combined}[mode]
    path = f't{row["index"]:03d}/{mode}.json'
    raw = read(path)
    assert sha256(raw).hexdigest() == row['report_sha256']
    row['report'] = parse(raw, row['pid'])
    return [path]


def score(rows, cases):
    blind_raw = (package.LOCALITY / 'predictions.json').read_bytes()
    assert sha256(blind_raw).hexdigest() == PREDICTIONS_SHA
    blind = json.loads(blind_raw)
    samples = defaultdict(lambda: defaultdict(dict))
    counts = {}
    for row in rows:
        name, mode, rep = (row[k] for k in ('graph', 'mode', 'rep'))
        assert row['solver'] == 'frontier' and row['cpu_ns'] > 0 and rep not in samples[name][mode]
        samples[name][mode][rep] = row['cpu_ns']
        expected = blind[name]
        if mode == 'histogram':
            measured = {k:row['sites'].get(s, 0) for k,s in (('queue_visits','16013'),('fill_visits','919126'),('reads','16027'))}
        elif mode == 'locality':
            measured = {k:row['report'][k] for k in ('reads','misses')}
        elif mode == 'single_pass':
            full = row['report']
            measured = {k:full[k] for k in ('queue_visits', 'fill_visits')}
            measured.update({k:full['locality'][k] for k in ('reads', 'misses')})
            counts[name] = measured
        else:
            assert mode == 'native'
            continue
        assert all(value == expected[k] for k,value in measured.items()), (name, mode, measured)
    cells = []
    for c in cases:
        name = c['case']
        assert c['input_sha256'] == blind[name]['input_sha256']
        by_mode = samples.pop(name)
        assert set(by_mode) == set(package.MODES) and all(set(reps)==set(range(5)) for reps in by_mode.values())
        times = {m:[by_mode[m][i] for i in range(5)] for m in package.MODES}
        center = {m:median(t) for m,t in times.items()}
        two = center['histogram'] + center['locality']
        cells.append(dict(case=name, input_sha256=c['input_sha256'], stdout_sha256=c['stdout_sha256'],
                          features=counts[name], samples_cpu_ns=times, median_cpu_ns=center,
                          separate_medians_sum_ns=two, separate_over_single=two/center['single_pass'],
                          single_over_native=center['single_pass']/center['native']))
    assert not samples and len(cells) == len(counts) == 6
    return dict(cells=cells, median_case_cpu_ns={m:median(c['median_cpu_ns'][m] for c in cells) for m in package.MODES},
                median_case_separate_over_single=median(c['separate_over_single'] for c in cells),
                median_case_single_over_native=median(c['single_over_native'] for c in cells))


def replay(payload=None, registered=None):
    return replay_panel(HERE, FREEZE, package.export, package, score, 120, payload, registered,
                        extra_readers={'locality': report_row, 'single_pass': report_row})


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--payload', type=Path)
    cli.add_argument('--registered-files', type=Path)
    cli.add_argument('--write', action='store_true')
    args = cli.parse_args()
    data = encoded(replay(args.payload, args.registered_files))
    dest = HERE / 'results.json'
    if args.write:
        dest.write_bytes(data)
    else:
        assert dest.read_bytes() == data
    print('Verified 240 launches, six fixed inputs and all four counters on both CPU-1 Milan boots.')
