"""Post-registration bounds for nonnegative prices on observed original threshold pairs."""
from itertools import product


def compare_pair(ac, tle, fields):
    # If the TLE cell can have a positive coordinate where the AC cell can
    # have zero, this sample supplies no finite upper bound on their ratio.
    ratios = [1.0]  # also allows a nonnegative fixed intercept
    for key in fields:
        high, low = tle['high'][key], ac['low'][key]
        if low == 0:
            if high:
                return None
        else:
            ratios.append(high / low)
    max_ratio = max(ratios)
    native_ratio = tle['native_min'] / ac['native_max']
    return dict(ac=ac['cell'], tle=tle['cell'], observed_native_ratio_floor=native_ratio,
                nonnegative_prediction_ratio_ceiling=max_ratio,
                unavoidable_max_error_percent=100 * max(0, native_ratio - max_ratio) / (native_ratio + max_ratio))


def bounds(result):
    groups = {'instructions_rep': ('instructions', 'movs', 'stos'),
              'cycles_bytes': ('cycles', 'bytes'),
              'all_five': ('instructions', 'movs', 'stos', 'cycles', 'bytes')}
    native = {}
    for boot in ('primary', 'repeat'):
        for c in result['known'][boot]['cells']:
            key = c['graph'], c['solver']
            native.setdefault(key, []).extend(c['native_cpu_ns'])
    signal = {(c['graph'], c['solver']): c['standalone']['both'] for c in result['feature_consistency']['cells']}
    by_class = {'AC': [], 'TLE': []}
    for c in result['known']['primary']['cells']:
        labels = set(c['nominal_labels'])
        if len(labels) == 1:
            key = c['graph'], c['solver']
            counts = signal[key]
            by_class[labels.pop()].append(dict(cell=list(key), native_min=min(native[key]), native_max=max(native[key]),
                                               low={k: v['minimum'] for k, v in counts.items()},
                                               high={k: v['maximum'] for k, v in counts.items()}))
    result = {}
    for name, fields in groups.items():
        pairs = [compare_pair(a, t, fields) for a, t in product(by_class['AC'], by_class['TLE'])]
        finite = [p for p in pairs if p is not None]
        result[name] = dict(unanimous_pairs=len(pairs), finite_pairs=len(finite),
                            dominated_pairs=[p for p in finite if p['nonnegative_prediction_ratio_ceiling'] <= 1],
                            strongest_relative_witness=max(finite, key=lambda p: p['unavoidable_max_error_percent'], default=None))
    return result
