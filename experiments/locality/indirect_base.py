"""Compare lookup locality when a loaded base or a scaled index is overwritten."""
from functools import cache
from itertools import pairwise, product
from struct import pack
import subprocess

from . import benchmark, default_model as model, loop_controls, stream
from .loop_controls import expected
from collect import require
from locality_client import sample_positions

SOURCE = model.HERE / "indirect_base.S"
ARCHIVE = model.HERE / "indirect-base.json.gz"
SOURCE_SHA256 = "d5c87868d2601814c777e2dc24a167c8984279442e7c6705f295ad2bea639e8f"
BINARY_SHA256 = "13544c2c108ee7ef19b1dabe57b49631293178280c270525ccc5ff98c8fb5a90"
FORMS = ("keep", "base", "index", "second")
WORDS = (1 << 11, 1 << 20)
ORDERS = {"linear": (1, 0), "random": (0x9E3779B1, 0xFFFFFFFF)}
CAPACITY, VISITS = max(WORDS), 1 << 23
# Setup, full-table fill, dispatch, then the nine-instruction index block
# and the ten-instruction lookup. A jump, write and exit finish each run.
START = 20 + 6 * CAPACITY + 4
END = START + 19 * VISITS
INSTRUCTIONS = END + 14


def stdin(form, words, order):
    return pack("<IIII", FORMS.index(form), words - 1, *ORDERS[order])


def index(i, words, order):
    multiplier, mix = ORDERS[order]
    x = (i * multiplier) & (words - 1)
    return x ^ ((x >> 5) & mix)


def answer(words, order, visits=VISITS):
    # Odd multiplication and a right xor-shift both permute a power-of-two
    # range. So does the table itself. The second application must recover
    # every original index, giving a zero bitwise OR of the mismatches.
    require(words > 0 and not words & (words - 1) and visits % words == 0, "partial permutation")
    return pack("<QQQ", visits * (words - 1) // 2, 0, index(visits - 1, words, order))


@cache
def plan():
    """Resolve fixed instruction positions before looking at any measurements."""
    fill, lookups = [], []
    for blocks, position in enumerate(sample_positions(INSTRUCTIONS), 1):
        if 20 <= position < START - 4:
            fill.append((position - 20) // 6)
        elif START <= position < END:
            visit, offset = divmod(position - START, 19)
            if offset >= 9:
                lookups.append(visit)
        else:
            require(position == 0, "unexpected setup or exit sample")
    require(fill[-1] < CAPACITY - 1 and lookups[-1] < VISITS - 1, "sampled a loop exit")
    return blocks, len(fill), tuple(lookups)


def samples(form):
    blocks, fill, lookups = plan()
    # Only the slot holding the base pointer is read directly. The second
    # lookup depends on both the slot and the first result, counting once.
    n = len(lookups)
    return dict(blocks=blocks, branch_pairs=fill + n - 2, changes=0, addresses=n, regions=1,
                indirect=n * (2 if form == "second" else 1))


@cache
def far_hops(words, order):
    # The second lookup reverses the address order, preserving distances.
    offsets = (4 * index(i, words, order) for i in plan()[2])
    return sum(abs(b - a) >= 32768 for a, b in pairwise(offsets))


def cases():
    for form, words, order in product(FORMS, WORDS, ORDERS):
        yield dict(case=f"{form}-{words}-{order}", form=form, words=words, order=order,
                   instructions=INSTRUCTIONS, visits=VISITS, far_hops=far_hops(words, order),
                   input_sha256=benchmark.sha(stdin(form, words, order)),
                   expected_sha256=benchmark.sha(answer(words, order)))


def check_source():
    require(benchmark.sha(SOURCE.read_bytes()) == SOURCE_SHA256, "different indirect assembly")


def build(work):
    check_source()
    binary = work / "indirect-base"
    obj = binary.with_suffix(".o")
    subprocess.run(["gcc", "-c", f"-DCAPACITY={CAPACITY}", f"-DVISITS={VISITS}", SOURCE, "-o", obj], check=True)
    subprocess.run(["ld", "-static", "--build-id=none", "-o", binary, obj], check=True)
    require(benchmark.sha(binary.read_bytes()) == BINARY_SHA256, "different indirect binary")
    return {s["case"]: benchmark.Case(binary, stdin(s["form"], s["words"], s["order"]),
                                      s["expected_sha256"], s["instructions"]) for s in cases()}


def identity():
    check_source()
    return loop_controls.identity(cases(), SOURCE_SHA256, binary_sha256=BINARY_SHA256)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, hidden = {}, {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        form, words, order = spec["form"], spec["words"], spec["order"]
        target = samples(form)
        for work in observations.values():
            require(all(work[k] == v for k, v in target.items()) and work["pressure_x128"] > 0
                    and not work.get("periodic_changes", 0)
                    and not any(work[k] for k in ("serial_pairs", "parallel_pairs", "divides",
                                                 "excess_x4", *model.native.REP_LOCALITY)),
                    f"{spec['case']}: unexpected indirect samples")
        old, new = observations["before"], observations["current"]
        if form in ("base", "index"):
            # The baseline loses an address component at the load and only
            # sees the fixed pointer slot. Its work must ignore index order.
            require(hidden.setdefault(form, old) == old, "baseline saw a hidden table")
        rows[form, words, order] = dict(spec, **target, native_ns=native_ns,
                                        before_ns=model.estimate_ns(old, prices),
                                        current_ns=model.estimate_ns(new, prices),
                                        before_pressure_x128=old["pressure_x128"],
                                        current_pressure_x128=new["pressure_x128"])

    def ratio(left, right):
        return {arm: rows[left][arm + "_ns"] / rows[right][arm + "_ns"]
                for arm in ("native", "before", "current")}

    comparisons = [dict(form=form, words=words,
                        random_over_linear=ratio((form, words, "random"), (form, words, "linear")))
                   for form, words in product(FORMS, WORDS)]
    footprints = [dict(form=form, order=order,
                       large_over_small=ratio((form, WORDS[1], order), (form, WORDS[0], order)))
                  for form, order in product(FORMS, ORDERS)]
    matched = [dict(words=words, order=order,
                    **{form + "_over_keep": ratio((form, words, order), ("keep", words, order))
                       for form in FORMS[1:]}) for words, order in product(WORDS, ORDERS)]
    return loop_controls.comparison(data, list(rows.values()),
                                    comparisons=comparisons, footprints=footprints, matched=matched)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
