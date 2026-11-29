"""Registered cells, raw feature extraction and price freeze for this panel."""
import hashlib
import json
import statistics
import struct
from pathlib import Path

from model import fit, predict

GRAPHS = ('dc-ordered', 'dc-shuffled', 'dc-braided', 'dc-tree')
SOLVERS = ('rollback', 'block_dsu', 'search', 'rebuild', 'component_labels', 'component_scan')
NEW = 'lazy_snapshot'
MODES = ('ordinary', 'latency', 'both')
TRAIN = tuple((g, s) for g in GRAPHS[:3] for s in SOLVERS[:4])


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def schedule():
    # Rotate modes and workloads within each repetition. All forecasts are sealed
    # before the first fresh native observation.
    result = []
    for solvers, modes in ((SOLVERS, MODES), ((NEW,), MODES), ((NEW,), ('native',))):
        cells = [(g, s) for g in GRAPHS for s in solvers]
        for rep in range(3):
            ordered = cells[rep:] + cells[:rep]
            if rep == 1:
                ordered.reverse()
            for i, (graph, solver) in enumerate(ordered):
                offset = (i + rep) % len(modes)
                for mode in modes[offset:] + modes[:offset]:
                    result.append((graph, solver, rep, mode))
    return result


def counters(report, mode, live):
    assert report['valid'] and report['complete'] and report['quality'] == 'uninterrupted', report
    assert report['process_count'] == report['image_count'] == 1
    assert report['cpuid_profile'] == 'x86-64-v2' and report['rep_telemetry_status'] == 'movs_stos_only'
    assert report['processes'][0]['exit_code'] == report['unsupported_rep_entries'] == 0
    rep = report['rep_breakdown']
    instr, movs, stos = report['instructions'], rep['movs_bytes'], rep['stos_bytes']
    assert struct.unpack('<6Q', live) == (1, 0, instr, movs, stos, 0)
    assert ('latency_bound' in report) == (mode in ('latency', 'both'))
    assert ('memory_operand_bytes' in report) == (mode == 'both')
    values = dict(instructions=instr, movs=movs, stos=stos)
    if mode in ('latency', 'both'):
        values['cycles'] = report['latency_bound']['cycles_x16'] / 16
    if mode == 'both':
        values['bytes'] = report['memory_operand_bytes']['bytes']
    return values


def feature(rows, graph, solver):
    series = [r['features'] for r in rows if (r['graph'], r['solver'], r['mode']) == (graph, solver, 'both')]
    assert len(series) == 3
    return {k: statistics.median(v[k] for v in series) for k in series[0]}


def frozen_fit(rows, training):
    assert [(r['graph'], r['solver']) for r in training] == list(TRAIN)
    return fit([dict(**feature(rows, r['graph'], r['solver']), native_ns=r['native_ns']) for r in training])


def forecasts(rows, prices):
    return {g: predict(prices, feature(rows, g, NEW)) for g in GRAPHS}


def historical(directory, phase):
    """Read an original aonohako full-clock and 64ms HTTP journal."""
    import tarfile
    with tarfile.open(Path(directory) / (phase + '.tar.gz')) as archive:
        return [json.loads(line) for line in archive.extractfile('output/trials.jsonl')]


def training_labels(journal):
    result = []
    for graph, solver in TRAIN:
        rows = [r for r in journal if r['cell'] == [graph, solver, 4000, 'full-clock'] and r['arm'] == 'native']
        assert sorted(r['rep'] for r in rows) == [0, 1, 2]
        assert all(r['result']['status'] == 'Accepted' for r in rows)
        result.append(dict(graph=graph, solver=solver, native_ns=statistics.median(r['result']['cpu_time_ns'] for r in rows)))
    return result
