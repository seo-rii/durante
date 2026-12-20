"""Keep nearest-XOR construction fixed while changing the number of queries."""
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (benchmark, default_model as model, row_origins, trial_automaton, trial_counters,
               trial_entry as entry, trial_xornearest, xornearest as xor)
from collect import require


def prepare(root):
    with TemporaryDirectory(dir=root) as directory:
        plan, original = xor.prepare(Path(directory))
        require(model.fingerprint(plan) == xor.REGISTRATION, "different dictionary or binaries")
        cases = {}
        for width in xor.SIZES:
            data = f"{width} 1 {width} {xor.SEED}\n".encode()
            expected = b"%d %d\n" % xor.solve(width, 1, width, xor.SEED)
            for build in xor.BUILDS:
                label = f"{build}/{width}"
                full = original[label + "/global"]
                cases[label + "/one"] = benchmark.Case(full.binary, data, benchmark.sha(expected))
                cases[label + "/all"] = full
        return row_origins.register_cases(root, {"xor-count": cases})


PANEL = replace(trial_xornearest.PANEL, prepare=prepare,
                registration="99358daa514d360f7ca5862fbf612816ee3bb7cc88aa602178e436519fd7132b")
PINS = {
    1: "0276b1326eda5792e7f62c0749100ad5907fdbf07c8a957b49a035616d28f73c",
    2: "9565aacf2f265f54293a5610098f6c72e3e3acf8292ad7f3517a9751c83c4613",
}


def cases():
    return trial_counters.pinned("xor-count-inputs.json.gz", PANEL.registration)


def read(cpu):
    require(type(cpu) is int and cpu in PANEL.cpus, "unexpected query-count CPU")
    return trial_counters.pinned(f"xor-count-cpu{cpu}.json.gz", PINS[cpu])


def score():
    pairs = {f"{build}/{bits}": (f"xor-count/{build}/{bits}/one", f"xor-count/{build}/{bits}/all")
             for build in xor.BUILDS for bits in xor.SIZES}
    return trial_automaton.evaluate(PANEL, read, cases(), partial(trial_automaton.compare_pairs, pairs=pairs))


if __name__ == "__main__":
    entry.command_line(__doc__, PANEL, score, register=True)
