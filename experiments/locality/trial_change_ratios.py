"""Compare method speed ratios and unambiguous orders within each compiler and input."""
from collections import defaultdict
from collections.abc import Mapping
from fractions import Fraction

from . import device_metrics
from collect import require


def _four(rows, name):
    require(isinstance(rows, Mapping) and name in rows, "missing method reading")
    values = rows[name]
    require(isinstance(values, (list, tuple)) and len(values) == 4
            and all(type(n) is int and n > 0 for n in values), "invalid method reading")
    return values


def summarize(names, native, readings):
    """Pool native runs for ratios but require a 1.25× gap on each CPU for order."""
    require(names and all(isinstance(n, str) for n in names) and len(names) == len(set(names)),
            "missing or duplicate method names")
    require(isinstance(readings, Mapping) and readings, "missing clients")
    groups = defaultdict(list)
    for name in sorted(names):
        problem, _, label = name.partition("/")
        build, _, sample = label.partition("/")
        compiler, _, method = build.partition("-")
        require(problem and compiler and method and sample, "invalid method label")
        groups[problem, compiler, sample].append(name)

    factors = {arm: [] for arm in readings}
    errors = {arm: [] for arm in readings}
    clear = 0
    for pair in groups.values():
        require(len(pair) == 2, "expected two methods per compiler and input")
        left, right = pair
        a, b = (_four(native, name) for name in pair)
        if sum(a) > sum(b):
            left, right = right, left
            a, b = b, a
        target = Fraction(sum(b), sum(a))
        separated = all(5 * sum(a[i:i + 2]) <= 4 * sum(b[i:i + 2]) for i in (0, 2))
        clear += separated
        for arm, rows in readings.items():
            x, y = _four(rows, left), _four(rows, right)
            factors[arm].append(max(device_metrics.factor(Fraction(y[i], x[i]), target) for i in (0, 2)))
            if separated and any(x[i] >= y[i] for i in (0, 2)):
                errors[arm].append(dict(faster=left, slower=right))

    clients = {arm: dict(factors=device_metrics.spread(values), correct=clear - len(errors[arm]), errors=errors[arm])
               for arm, values in factors.items()}
    return dict(pairs=len(groups), clear=clear, clients=clients)
