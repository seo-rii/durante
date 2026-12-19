"""Native-only crossovers and a counterexample to changing the common price table."""
import json

from . import default_model as model, device, device_metrics as metrics, device_native as native
from . import device_replay as replay, revision, timing_certificate
from collect import require

CPU0 = model.HERE / "device-native-cpu0.json.gz"
CPU2 = model.HERE / "device-native-cpu2.json.gz"
BUILD0 = model.HERE / "device-compiler-cpu0.json.gz"
BUILD2 = model.HERE / "device-compiler-cpu2.json.gz"
WINDOW0 = model.HERE / "device-window-cpu0.json.gz"
WINDOW2 = model.HERE / "device-window-cpu2.json.gz"
MEMORY0 = model.HERE / "device-memory-cpu0.json.gz"
MEMORY2 = model.HERE / "device-memory-cpu2.json.gz"
PINS = {
    MEMORY0: "3a80c44352c888e339b819fd9421f0043d1168707af177134b7512f36bdc7515",
    MEMORY2: "5842423ab70f1c77b3a4f265d3146818abd1e3850d9aa97a78cfd855364cea21",
    WINDOW0: "a4ed0d7b56295cd5db090392fccf33d8ae52ae843713f113e8a2c012c0f9b9d8",
    WINDOW2: "00e096c0bcb33686c36f8af9f3c7e725e400587cf5974383607a4bc3f79a3ccb",
    BUILD0: "8935e16c08f9e875f1f27e99bc672566075a0150b2e5c03fbb605f7aa098190d",
    BUILD2: "84556425c6c2d1b29cd0429d4ea5ee30943f6765987dd62b0dfa9a1d6d0dbcbb",
    CPU0: "ac69c492646955a7d6279d729add1e8619ce2e06483032a2660654baf928b38d",
    CPU2: "f052bee1874cb6534211a0c06ea009bf92eae72bbb58a6cc71ce0890280eb24e",
}

# A contrast is (slower input, faster input, positive multiplicity).
WITNESS = (("jumps/90000/0/1/deque", "jumps/90000/1/1/deque", 4),
           ("match/880000/0/0/kmp", "match/880000/1/0/kmp", 1))

# Here every native median (worker and direct) has the same direction.
# Each direct core agrees in >=14/16 rounds and has at least a 20% gap.
DIRECT_WITNESS = (
    ("match/220000/1/1/z", "match/220000/1/1/kmp", 1),
    ("lca/96000/1/1/binary_lifting", "lca/96000/0/1/binary_lifting", 1),
    ("median/96000/0/0/two_multisets", "median/96000/1/0/two_multisets", 1),
    ("median/24000/0/1/two_multisets", "median/24000/1/1/two_multisets", 1),
)


def prove(terms, witness):
    """Even choosing a separate run for each term cannot make both differences positive."""
    columns = timing_certificate.KEYS
    balance = {k: 0 for k in columns}
    require(witness, "empty order witness")
    for slow, fast, copies in witness:
        require(type(copies) is int and copies > 0 and slow != fast, "invalid order witness")
        for key in columns:
            balance[key] += copies * (max(terms[slow][key]) - min(terms[fast][key]))
    require(all(x <= 0 for x in balance.values()), "not a contradiction for every nonnegative price vector")
    return balance


def billed_terms():
    """Reconstruct all 22 billed quantities, including the interactions and REP terms."""
    names = {name for a, b, _ in WITNESS + DIRECT_WITNESS for name in (a, b)}
    terms = {name: {k: [] for k in timing_certificate.KEYS} for name in names}
    frozen = model.read_model()
    for reverse, path in enumerate((replay.FORWARD, replay.REVERSE)):
        specs = device.registered(reverse=bool(reverse))
        for spec, group in zip(specs, replay.read(path)["rows"], strict=True):
            name = spec["case"]
            if name not in names:
                continue
            for t in group["trials"]:
                if t["arm"] != "metered":
                    continue
                report = t["receipt"]["result"]["work_measurement"]
                work = model.report_features(report, frozen["engine"])
                for key, values in terms[name].items():
                    values.append(model.priced_units(work, key))
    require(all(len(v) == 6 for row in terms.values() for v in row.values()), "missing ordinary term")
    return terms


def evidence(schedules, controls, terms, *, direct):
    witness = DIRECT_WITNESS if direct else WITNESS
    balance = prove(terms, witness)
    timings = []
    for slow, fast, copies in witness:
        pair = dict(slow=slow, fast=fast, copies=copies)
        for direction in metrics.DIRECTIONS:
            for is_worker, source in ((True, schedules), (False, controls)):
                rows = {r["case"]: r for r in source[direction]}
                a, b = (rows[k]["references"] for k in (slow, fast))
                m, n = model.native.twice_median(a), model.native.twice_median(b)
                ratio = dict(median_ratio=m / n, trials=len(a), slow_min_ns=min(a), fast_max_ns=max(b))
                if is_worker:
                    require(m > n and (direct or (min(a) > max(b) and 4 * m >= 5 * n)),
                            "worker ordering or margin changed")
                    ratio["estimated_ratio"] = rows[slow]["estimates"][0] / rows[fast]["estimates"][0]
                else:
                    ratio["rounds_slower"] = sum(x > y for x, y in zip(a, b, strict=True))
                    if direct:
                        require(5 * m >= 6 * n and ratio["rounds_slower"] >= 14,
                                "direct ordering or margin changed")
                pair.setdefault(direction, {})["worker" if is_worker else "direct"] = ratio
        timings.append(pair)
    return dict(contrasts=timings, upper_bound_by_term=balance)


def round_winner(first, second, minimum):
    """Compare trials within the same acquisition round. Size pairs may span blocks."""
    wins, losses = metrics.paired_wins(first, second)
    return int(wins >= minimum) - int(losses >= minimum)


def consistent(pairs, *, compilers=False):
    pairs = list(pairs)
    result = {}
    for minimum in (14, 16):
        total = both = work = conflict = 0
        failures = []
        for a, b in pairs:
            x, y = (round_winner(left, right, minimum) for left, right in zip(a, b, strict=True))
            conflict += x * y < 0
            if not x or x != y:
                continue
            total += 1
            if all(x * (r["estimates"][0] - l["estimates"][0]) > 0 for l, r in zip(a, b, strict=True)):
                both += 1
            else:
                first, second = a[0]["case"], b[0]["case"]
                failures.append(["gcc/" + first, "clang/" + second] if compilers else [first, second])
            work += all(x * (r["work"] - l["work"]) > 0 for l, r in zip(a, b, strict=True))
        result[str(minimum)] = dict(agree=total, conflict=conflict, durante=both, work=work, failures=failures)
    return result


def matched(schedules, *, panels=native.STANDARD):
    controls = {}
    paths = (CPU0, CPU2)
    if panels == native.BUILDS:
        paths = BUILD0, BUILD2
    elif panels == native.WINDOW:
        paths = WINDOW0, WINDOW2
    elif panels == native.MEMORY:
        paths = MEMORY0, MEMORY2
    for direction, path, cpu in zip(metrics.DIRECTIONS, paths, native.CPUS, strict=True):
        data = revision.read(path)
        require(model.fingerprint(data) == PINS[path] and data["meta"]["cpu"] == cpu, "different direct control")
        direct = native.validate(data, panels=panels)
        controls[direction] = []
        for row, reference in zip(schedules[direction], direct, strict=True):
            require(model.exact_object(row["spec"], reference["spec"]), "unmatched direct control")
            controls[direction].append(dict(reference, paired=True, work=row["work"], estimates=row["estimates"],
                                            charges=row["charges"]))
    return controls


def comparisons(controls, panel):
    forward, reverse = controls["forward"], controls["reverse"]
    groups = metrics.indexed(forward, reverse, panel)
    counts = {key: consistent(metrics.neighbors(groups, axis)) for key, axis in metrics.AXES.items()}
    return dict(launches=len(groups) * 2 * native.ROUNDS, order_by_round=counts,
                comparisons=metrics.compare(forward, reverse, panel))


def registered_score(schedules=None):
    if schedules is None:
        schedules, _ = replay.results(device.STANDARD)
    controls = matched(schedules)
    terms = billed_terms()
    return dict(comparisons(controls, device.STANDARD),
                price_limit=evidence(schedules, controls, terms, direct=False),
                direct_price_limit=evidence(schedules, controls, terms, direct=True))


def panel_score(schedules, panel):
    return comparisons(matched(schedules, panels=(panel,)), panel)


def compiler_score(gcc, clang):
    aligned = matched({d: gcc[d] + clang[d] for d in metrics.DIRECTIONS}, panels=native.BUILDS)
    a = {d: rows[:device.LONG.count] for d, rows in aligned.items()}
    b = {d: rows[device.LONG.count:] for d, rows in aligned.items()}
    first, second = comparisons(a, device.LONG), comparisons(b, device.CLANG)
    return dict(launches=first["launches"] + second["launches"], long=first, clang=second,
                order_by_round=consistent(metrics.compiler_pairs(a, b), compilers=True),
                compiler=metrics.compilers(a, b))


if __name__ == "__main__":
    print(json.dumps(registered_score(), indent=2, allow_nan=False))
