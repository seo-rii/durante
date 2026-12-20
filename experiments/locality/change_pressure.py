"""One experimental branch correction on the counters of an ordinary report."""
from . import worker_clock
from collect import require, uint


def adjustment(work, frozen):
    """Extra ns on a validated feature vector. 'changes' already excludes periodic changes."""
    blocks, branches, changes, addresses, regions = (
        uint(work[key], key) for key in ("blocks", "branch_pairs", "changes", "addresses", "regions"))
    require(changes <= branches <= blocks and regions <= addresses <= blocks,
            "inconsistent branch or address samples")
    if not changes or not regions:
        return 0
    # Both fractions saturate. Do not round either counter ratio ahead
    # of time, even if its numerator or denominator exceeds 64 bits.
    price = frozen["prices"]["changes"]
    numerator = 2 * changes * price * min(branches, 3 * changes)**4 * regions**2 * addresses
    denominator = frozen["ticks_per_ns"] * branches**4 * (regions + 64)**2 * blocks
    return numerator // denominator


def project(raw_ns, work, frozen):
    return worker_clock.WORKER(raw_ns, work, frozen) + adjustment(work, frozen)
