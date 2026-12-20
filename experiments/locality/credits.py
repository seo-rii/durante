"""Read a transfer count, account count, mode (hubs or full) and nonzero xorshift64 seed.

Balances start at zero and may be negative. Advance xorshift64 by left
13, right 7 and left 17 for each transfer. Reduce bits 44..63 modulo
the account count for the source and bits 24..43 modulo 16 (hubs) or
the account count (full) for the destination. Move one plus bits 8..23
modulo three. Add the sum of all squared balances after each transfer,
including transfers to the same account, and print the total.

After t transfers both total credit and total debt are at most 3t.
Thus each snapshot is at most 18t². The weighted solver's partial sum
repeats the latest snapshot for the remaining steps, so both running
totals are bounded by 18N³ = 486 * 2^54 < 2^63.
"""
from functools import lru_cache
from itertools import product

from . import default_model as model, walk_measure as trial
from collect import require

SEED = 0xBD1037C68F5249A1
N = 786_432
SIZES = (1024, 32768, 262144, 1048576)
ORDERS = ("hubs", "full")
SAMPLES = tuple(product(SIZES, ORDERS))
COMPILERS = ("gcc", "rust")
METHODS = ("running", "weighted")
COMMANDS = trial.solver_commands("credits", METHODS)
BUILDS = tuple(COMMANDS)
INPUTS = model.HERE / "credits-inputs.json.gz"
ARCHIVE = model.HERE / "credits.json.gz"
REGISTRATION = "6c41247096558f866455d786a4b370884af627a21dba8ca1a1d45c4841eb4317"
PIN = None


def transfers(n, accounts, mode, state):
    mask = (1 << 64) - 1
    targets = 16 if mode == "hubs" else accounts
    for _ in range(n):
        state ^= (state << 13) & mask
        state ^= state >> 7
        state ^= (state << 17) & mask
        yield (state >> 44) % accounts, (state >> 24) % targets, 1 + ((state >> 8) & 65535) % 3


def integral(accounts, events):
    """Charge each constant balance for the number of snapshots it survives."""
    balance = [0] * accounts
    since = [0] * accounts
    total = t = 0
    for t, (a, b, amount) in enumerate(events, 1):
        if a == b:
            continue
        for i, change in ((a, -amount), (b, amount)):
            old = balance[i]
            total += old * old * (t - since[i])
            balance[i] = old + change
            since[i] = t
    return total + sum(v * v * (t + 1 - start) for v, start in zip(balance, since, strict=True))


def solve(n, accounts, mode, seed):
    require(all(type(x) is int for x in (n, accounts, seed)) and 1 <= n <= N
            and 16 <= accounts <= SIZES[-1] and accounts.bit_count() == 1
            and mode in ORDERS and 0 < seed < 2**64, "invalid credit transfers")
    return integral(accounts, transfers(n, accounts, mode, seed))


@lru_cache(maxsize=len(SAMPLES), typed=True)
def generate(accounts, mode):
    require(type(accounts) is int and (accounts, mode) in SAMPLES, "unknown credit sample")
    total = solve(N, accounts, mode, SEED)
    return f"{N} {accounts} {mode} {SEED}\n".encode(), f"{total}\n".encode()


def prepare(root):
    samples = ((f"{a}/{o}", *generate(a, o)) for a, o in SAMPLES)
    return trial.prepare(root, ("credits.cpp", "credits.rs"), COMMANDS, samples,
                         seed=SEED, count=N, hubs=16)


def labels():
    for build, accounts, mode in product(BUILDS, SIZES, ORDERS):
        yield f"{build}/{accounts}/{mode}"


def schedule(cpu):
    return trial.four_build_schedule(cpu, BUILDS, SAMPLES)


def comparisons(timings):
    return trial.solver_comparisons(timings, METHODS, SIZES, ORDERS)


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, dict(base=trial.CONTROL, plus=trial.DISPATCH),
                    COMMANDS, prepare, schedule, labels, comparisons, isolated_timer=True)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
