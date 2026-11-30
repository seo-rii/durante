"""Forecast models fitted on the 18 cells of the primary contest size ladder."""
from fractions import Fraction
from itertools import combinations
from statistics import median

from experiments.contest_size_clock.score import PROBLEMS, SIZES, affine


def stationary_point(gram, rhs, active):
    """Solve the normal equations on one face. A singular face has a lower-rank subface."""
    matrix = [[gram[i][j] for j in active] + [rhs[i]] for i in active]
    for k in range(len(active)):
        pivot = next((r for r in range(k, len(matrix)) if matrix[r][k]), None)
        if pivot is None:
            return None
        matrix[k], matrix[pivot] = matrix[pivot], matrix[k]
        matrix[k] = [x / matrix[k][k] for x in matrix[k]]
        for r in range(len(matrix)):
            if r != k:
                factor = matrix[r][k]
                matrix[r] = [x - factor * y for x, y in zip(matrix[r], matrix[k])]
    return [row[-1] for row in matrix]


def fit_cycles_bytes(cells):
    """Minimize sum(((offset + cycles_price*C + bytes_price*B) / actual - 1)**2)."""
    observations = [(cell['median_native_ns'], median(cell['features']['cycles']), median(cell['features']['bytes']))
                    for cell in cells]
    return dict(zip(('offset_ns', 'cycles', 'bytes'), fit_affine_features(observations)))


def fit_affine_features(observations, *, fixed_offset=None):
    """Minimize squared relative errors with one or two prices and a free or given offset."""
    if fixed_offset is not None and fixed_offset < 0:
        raise ValueError('fixed offset must be nonnegative')
    targets = []
    rows = []
    for actual, *values in observations:
        time = Fraction(actual)
        if time <= 0 or len(values) not in (1, 2) or min(values) < 0:
            raise ValueError('positive native time and one or two nonnegative features required')
        scaled = tuple(Fraction(x) / time for x in values)
        if fixed_offset is None:
            rows.append((1 / time, *scaled))
            targets.append(Fraction(1))
        else:
            rows.append(scaled)
            targets.append(1 - Fraction(fixed_offset) / time)
    prices = nonnegative_prices(rows, targets)
    if fixed_offset is not None:
        prices.insert(0, float(fixed_offset))
    return prices


def nonnegative_prices(rows, targets):
    """Solve a nonnegative least-squares fit on the small exact design matrix."""
    if len(rows) != len(targets):
        raise ValueError('one target required per observation')
    if not rows:
        raise ValueError('at least one observation required')
    n = len(rows[0])
    if any(len(r) != n for r in rows):
        raise ValueError('inconsistent feature dimensions')

    gram = [[sum(r[i] * r[j] for r in rows) for j in range(n)] for i in range(n)]
    rhs = [sum(row[i] * target for row, target in zip(rows, targets)) for i in range(n)]
    best, best_loss = [Fraction(0)] * n, sum(target**2 for target in targets)
    for size in range(1, n + 1):
        for active in combinations(range(n), size):
            prices = stationary_point(gram, rhs, active)
            if prices is None or min(prices) < 0:
                continue
            candidate = [Fraction(0)] * n
            for i, value in zip(active, prices):
                candidate[i] = value
            loss = sum((sum(x * p for x, p in zip(row, candidate)) - target) ** 2
                       for row, target in zip(rows, targets))
            if loss < best_loss:
                best, best_loss = candidate, loss
    return list(map(float, best))


def ladder_models(cells):
    expected = {(problem, solver, size) for problem, solvers in PROBLEMS.items()
                for solver in solvers for size in SIZES}
    if len(cells) != len(expected) or {(c['problem'], c['solver'], c['size']) for c in cells} != expected:
        raise ValueError('expected the eighteen distinct primary size-ladder cells')
    return {
        'ladder_affine': affine([(c['forecast_ns']['connectivity'], c['median_native_ns']) for c in cells]),
        'ladder_cycles_bytes': fit_cycles_bytes(cells),
        'unseen_cycles_bytes': {
            p: fit_cycles_bytes([c for c in cells if c['problem'] != p]) for p in PROBLEMS
        },
    }
