"""Sweep independent integer work around a fixed register dependency."""
from itertools import pairwise, product
from pathlib import Path
from struct import pack
import subprocess
import sys

from . import assembly_clock, benchmark, walk_measure as trial
from collect import require

SOURCE = Path(__file__).with_name("issue.S")
COMMANDS = (["as", "--64", "issue.S", "-o", "issue.o"],
            ["ld", "-static", "--build-id=none", "-o", "issue", "issue.o"])
ITERATIONS = 1 << 22
WORK = (0, 4, 8, 12, 16, 24, 32)
CHAINS = ("add", "imul")
COPIES = ("mov", "lea")
SAMPLES = tuple(product(WORK, CHAINS, COPIES))


def label(work, chain, copy):
    return f"{work}/{chain}/{copy}"


def fixture(work, chain, copy):
    require(type(work) is int and (work, chain, copy) in SAMPLES, "invalid issue control")
    raw = bytes((WORK.index(work), CHAINS.index(chain), COPIES.index(copy)))
    modulus = 1 << 64
    if chain == "add":
        carried = -143 + 39 * ITERATIONS
    else:
        # x' = 55*x + 255. Reduce the power modulo 54*2^64 so that
        # dividing the geometric sum by 54 remains exact modulo 2^64.
        power = pow(55, ITERATIONS, 54 * modulus)
        carried = -143 * power + 255 * ((power - 1) // 54)
    lanes = [ITERATIONS * sum(range(i, work + 1, 8)) for i in range(1, 9)]
    output = pack("<10Q", carried % modulus, *lanes, (carried + sum(lanes)) % modulus)
    # Dispatch skips padding. One jump follows the final loop branch.
    instructions = 25 + (8 + work) * ITERATIONS + 1 + 28
    return raw, output, instructions


def comparisons():
    pairs = {chain: [[label(w, chain, copy) for w in pair] for pair, copy in product(pairwise(WORK), COPIES)]
             for chain in CHAINS}
    pairs["span"] = [[label(w, chain, copy) for w in (WORK[0], WORK[-1])]
                     for chain, copy in product(CHAINS, COPIES)]
    pairs["chains"] = [[label(w, chain, copy) for chain in CHAINS] for w, copy in product(WORK, COPIES)]
    pairs["copies"] = [[label(w, chain, copy) for copy in COPIES] for w, chain in product(WORK, CHAINS)]
    return pairs


def prepare(root):
    source = SOURCE.read_bytes()
    (root / SOURCE.name).write_bytes(source)
    for command in COMMANDS:
        subprocess.run(command, cwd=root, check=True)
    elf = root / SOURCE.stem
    plan = dict(source=benchmark.sha(source), binary=benchmark.sha(elf.read_bytes()),
                commands=list(COMMANDS), samples={}, comparisons=comparisons())
    cases = {}
    for args in SAMPLES:
        name = label(*args)
        raw, output, count = fixture(*args)
        case = benchmark.Case(elf, raw, benchmark.sha(output), count)
        plan["samples"][name] = dict(stdin=benchmark.sha(raw), size=len(raw),
                                     stdout=case.stdout_sha256, instructions=count)
        cases[name] = case
    return plan, cases


INPUTS = trial.HERE / "issue-inputs.json.gz"
ARCHIVE = trial.HERE / "issue.json.gz"
REGISTRATION = "f0f62c1b540e7627ec892524db3901675e4fa194340d70db8bf7c053f64ec469"
PIN = "340db8b9113321e6d1d196df8bd7c03712c3e7fde66addb0f44ec20a033cea71"
STUDY = assembly_clock.study(sys.modules[__name__], INPUTS, ARCHIVE, REGISTRATION, PIN,
                             candidate=trial.BRANCHES, legacy_order=False)


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
