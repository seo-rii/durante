"""Common client receipts and native crossover checks for assembly controls."""
from statistics import median

from . import benchmark, default_model as model, independent, revision, stream, transfer
from collect import require


def new_page(sets, page):
    """Replay a page-aligned guest with four LRU ways per set."""
    # A fixed base just rotates the set numbers. Dict order runs
    # from oldest to newest, the opposite of the client's tag array.
    group = sets[page % len(sets)]
    cold = page not in group
    group.pop(page, None)
    group[page] = None
    if len(group) > 4:
        del group[next(iter(group))]
    return cold


class ComparisonPages:
    """A common page shift permutes both sets of indices."""
    def __init__(self, *, previous=False):
        self.sets = [{} for _ in range(64)]
        self.alternate = None if previous else [None] * 67

    def insert(self, page):
        if not new_page(self.sets, page):
            return False
        if self.alternate is None:
            return True
        slot = page % len(self.alternate)
        cold = self.alternate[slot] != page
        self.alternate[slot] = page
        return cold


def expected(spec):
    return dict(instructions=spec["instructions"], movs_bytes=0, stos_bytes=0, movs_entries=0, stos_entries=0)


def identity(specs, source, *, binary_sha256=None, binaries_sha256=None,
             prior=(transfer.BEFORE_LOOPS, transfer.BEFORE_LOOPS_CLIENT)):
    """Keep single-ELF and set digests in their original archive fields."""
    require((binary_sha256 is None) != (binaries_sha256 is None), "missing or ambiguous binary identity")
    engine = revision.engine()
    binaries = (dict(binary_sha256=binary_sha256) if binaries_sha256 is None
                else dict(binaries_sha256=binaries_sha256))
    return dict(before_source=prior[0], current_source=model.NEW_SOURCE, before=prior[1],
                current=engine["client"], core=engine["core"], drrun=engine["drrun"],
                model_sha256=model.FROZEN_SHA256, source_sha256=source, **binaries,
                cases_sha256=model.fingerprint(list(specs)),
                client_options=benchmark.CLIENT.copy(), clock=False, aslr_disabled=True)


def capture(args, work, files, meta, specs):
    require(meta["before"] != meta["current"] and meta["before_source"] != meta["current_source"],
            "loop controls require two distinct clients")
    return stream.measure(args, work, files, meta, stream.crossover(specs), keep_entries=True)


def runs(data, identity, specs, expected):
    """Validate each six-order crossover before comparing its counter sets."""
    require(set(data) == {"meta", "model", "kernel", "cpu", "rows"} and model.exact_object(data["meta"], identity),
            "different loop experiment")
    require(type(data["cpu"]) is int and data["cpu"] >= 0 and
            all(isinstance(data[k], str) and data[k] for k in ("model", "kernel")), "invalid host")
    times, observations = {}, {}
    base = {"case", "arm", "variant", "cpu_ns", "wall_ns"}
    measured = base.union(model.native.BASE, model.native.REP_ENTRIES, {"activity", "locality", "rep_locality"})
    specs = list(specs)
    require(len({spec["case"] for spec in specs}) == len(specs), "repeated control")
    for (spec, arm), row in zip(stream.crossover(specs), data["rows"], strict=True):
        name = spec["case"]
        native = arm == "native"
        require(set(row) == (base if native else measured) and row["case"] == name and row["variant"] == arm
                and row["arm"] == ("native" if native else "v15"), "different loop schedule or fields")
        require(all(type(row[k]) is int and 0 < row[k] < 2**64 for k in ("cpu_ns", "wall_ns")), "invalid timing")
        if native:
            times.setdefault(name, []).append(row["cpu_ns"])
            continue
        exact = expected(spec)
        require(model.exact_object({k: row[k] for k in exact}, exact), "wrong loop work")
        inputs = independent.validate_activity(row, identity[arm + "_source"])
        by_arm = observations.setdefault(name, {})
        require(by_arm.setdefault(arm, inputs) == inputs, "unstable loop features")
    for spec in specs:
        name = spec["case"]
        yield spec, observations[name], median(times[name])


def comparison(data, rows, **details):
    """Compare both clients with the same per-input native median."""
    def errors(arm):
        values = [abs(r[arm] / r["native_ns"] - 1) for r in rows]

        def within(tenths):
            return sum(10 * abs(r[arm] - r["native_ns"]) <= tenths * r["native_ns"] for r in rows)

        return dict(median=median(values), within_20=within(2), within_30=within(3), worst=max(values))

    return dict(host=data["model"], launches=len(data["rows"]), inputs=len(rows),
                before=errors("before_ns"), current=errors("current_ns"), cases=rows, **details)
