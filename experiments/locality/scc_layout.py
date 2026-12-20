"""Hold graph traversal order fixed while changing vertex numbers and transpose storage."""
from itertools import product
from random import Random
import struct

from . import default_model as model, districts, revision, walk_measure as trial, worker_clock
from collect import require

INPUTS = trial.HERE / "scc-layout-inputs.json.gz"
ARCHIVE = trial.HERE / "scc-layout.json.gz"
REGISTRATION = "28590676294662b518690695d8a72a425b0f0c0d724c3855183ace8fac25b64d"
PIN = "86835e70c5ae4a300e75db8a46d1c925af94a3762b8bb004717593cf2b2c99a4"
COMMANDS = {
    "nested": ["rustc", "--edition", "2024", "-O", "-Dwarnings", "scc_layout.rs"],
    "csr": ["rustc", "--edition", "2024", "-O", "-Dwarnings", "--cfg", "csr", "scc_layout.rs"],
}
LAYOUTS = ("identity", "permuted")
SHUFFLE = 0x6E414D45


def encode(n, width, seed, layout):
    """Map each old vertex u to order[u] in every source row, target and search root."""
    require(all(type(v) is int for v in (n, width, seed)) and 1 <= width <= n <= 65536 and n % width == 0
            and 0 <= seed < 2**32 and layout in LAYOUTS, "invalid layout control")
    order = list(range(n))
    if layout == "permuted":
        Random(SHUFFLE ^ n).shuffle(order)
    raw = bytearray(4 + 16 * n)
    struct.pack_into(f"<{n + 1}I", raw, 0, n, *order)
    for u, row in enumerate(order):
        for j in range(3):
            seed = (1664525 * seed + 1013904223) & 0xffffffff
            target = u - u % width + ((seed * width) >> 32)
            struct.pack_into("<I", raw, 4 + 4 * n + 12 * row + 4 * j, order[target])
    return bytes(raw)


def samples():
    for n, shape in districts.SAMPLES:
        width = districts.LOCAL if shape == "local" else n
        _, expected = districts.generate(n, shape)
        for layout in LAYOUTS:
            yield f"{n}/{shape}/{layout}", encode(n, width, districts.SEED, layout), expected


def prepare(root):
    return trial.prepare(root, ("scc_layout.rs",), COMMANDS, samples(), seed=districts.SEED, shuffle=SHUFFLE)


def labels():
    return [f"{method}/{n}/{shape}/{layout}"
            for method, (n, shape), layout in product(COMMANDS, districts.SAMPLES, LAYOUTS)]


def schedule(cpu):
    # Rotate the graphs and alternate both method order and vertex layout.
    native = []
    for i in range(8):
        start = i % len(districts.SAMPLES)
        for n, shape in districts.SAMPLES[start:] + districts.SAMPLES[:start]:
            for method in reversed(COMMANDS) if i % 4 >= 2 else COMMANDS:
                for layout in reversed(LAYOUTS) if i % 2 else LAYOUTS:
                    native.append((f"{method}/{n}/{shape}/{layout}", "native"))
    return trial.schedule(cpu, native, labels())


def comparisons(timings):
    renumber = [(f"{m}/{n}/{s}/identity", f"{m}/{n}/{s}/permuted")
                for m, (n, s) in product(COMMANDS, districts.SAMPLES)]
    storage = [(f"nested/{n}/{s}/{layout}", f"csr/{n}/{s}/{layout}")
               for (n, s), layout in product(districts.SAMPLES, LAYOUTS)]
    return dict(renumber=trial.contrasts(timings, renumber), storage=trial.contrasts(timings, storage))


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, districts.STUDY.clients, COMMANDS,
                    prepare, schedule, labels, comparisons, isolated_timer=True, timer_seconds=60)


def worker_times():
    """Apply the worker clock to the first direct Dispatch report for each program and CPU."""
    panels = revision.read(ARCHIVE)
    require(model.fingerprint(panels) == PIN, "different layout measurements")
    timings = STUDY.score(panels)["arms"]["plus"]["timings"]
    frozen = model.read_model()
    result = {}
    for i, (cpu, panel) in enumerate(zip(trial.CPUS, panels, strict=True)):
        first = {}
        for row in panel["rows"]:
            if row["arm"] == "plus":
                first.setdefault(row["case"], row)
        result[cpu] = {}
        for name, pair in timings.items():
            work = model.features(dict(first[name], arm="v15"))
            ns = worker_clock.WORKER(pair[i]["estimates"][0], work, frozen)
            result[cpu][name] = dict(native_x2=model.native.twice_median(pair[i]["references"]),
                                     worker_ns=ns, instructions=work["instructions"])
    return result


if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
