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
    rows = []
    for cell in cells:
        time = Fraction(cell['median_native_ns'])
        cycles = Fraction(median(cell['features']['cycles']))
        byte_count = Fraction(median(cell['features']['bytes']))
        if time <= 0 or min(cycles, byte_count) < 0:
            raise ValueError('positive native time and nonnegative features required')
        rows.append((1 / time, cycles / time, byte_count / time))
    if not rows:
        raise ValueError('at least one observation required')

    gram = [[sum(r[i] * r[j] for r in rows) for j in range(3)] for i in range(3)]
    rhs = [sum(r[i] for r in rows) for i in range(3)]
    best, best_loss = [Fraction(0)] * 3, Fraction(len(rows))
    for size in range(1, 4):
        for active in combinations(range(3), size):
            prices = stationary_point(gram, rhs, active)
            if prices is None or min(prices) < 0:
                continue
            candidate = [Fraction(0)] * 3
            for i, value in zip(active, prices):
                candidate[i] = value
            loss = sum((sum(x * p for x, p in zip(r, candidate)) - 1) ** 2 for r in rows)
            if loss < best_loss:
                best, best_loss = candidate, loss
    return dict(zip(('offset_ns', 'cycles', 'bytes'), map(float, best)))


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
