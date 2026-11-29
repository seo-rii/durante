"""Zero-intercept clock fits evaluated in nanoseconds."""
from fractions import Fraction
from math import ceil, fsum


FEATURES = ("instructions", "cycles", "bytes")
MODELS = {
    "fitted_i": ("instructions",),
    "fitted_cycles": ("cycles",),
    "fitted_bytes": ("bytes",),
    "fitted_i_bytes": ("instructions", "bytes"),
    "fitted_cycles_bytes": ("cycles", "bytes"),
}
FIXED_PRICES = {"fixed_178282": 178282, "fixed_444139": 444139}


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def fit(rows):
    """Minimize sum((predicted_ns / native_ns - 1)**2) on the supplied rows."""
    columns = {key: [] for key in FEATURES}
    for row in rows:
        native = Fraction(row["native_ns"])
        if native <= 0:
            raise ValueError("native_ns must be positive")
        for key, column in columns.items():
            value = Fraction(row[key])
            if value < 0:
                raise ValueError(f"{key} must be nonnegative")
            column.append(value / native)
    if not columns["instructions"]:
        raise ValueError("empty training set")

    # Exact normal equations also detect collinear columns without a tolerance.
    squares = {key: _dot(column, column) for key, column in columns.items()}
    totals = {key: sum(column) for key, column in columns.items()}
    axis = {key: totals[key] / squares[key] if squares[key] else 0 for key in FEATURES}
    result = {}
    for name, keys in MODELS.items():
        candidates = [{key: axis[key]} for key in keys]
        if len(keys) == 2:
            a, b = keys
            mixed = _dot(columns[a], columns[b])
            det = squares[a] * squares[b] - mixed * mixed
            if det:
                first = (totals[a] * squares[b] - totals[b] * mixed) / det
                second = (totals[b] * squares[a] - totals[a] * mixed) / det
                if first >= 0 and second >= 0:
                    candidates.append({a: first, b: second})

        def residual(coefficients):
            return sum((sum(value * columns[key][i] for key, value in coefficients.items()) - 1) ** 2
                       for i in range(len(columns["instructions"])))

        best = min(candidates, key=residual)
        result[name] = {key: float(best.get(key, 0)) for key in FEATURES}
    return result


def predict(models, features):
    """Return continuous fitted ns and the two registered whole-ns clock estimates."""
    predicted = {
        name: fsum(coefficients[key] * features[key] for key in FEATURES)
        for name, coefficients in models.items()
    }
    work = sum(Fraction(features[key]) for key in ("instructions", "movs", "stos"))
    for name, numerator in FIXED_PRICES.items():
        predicted[name] = float(ceil(work * numerator / 1_000_000))
    return predicted
