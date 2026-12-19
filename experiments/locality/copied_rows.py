"""Follow one table cycle with and without a copy at the loop latch."""
import subprocess

from . import benchmark, trial_rows, walk_measure as trial

SOURCE = trial.HERE / "copied_rows.S"
INPUTS = trial.HERE / "copied-rows-inputs.json.gz"
ARCHIVE = trial.HERE / "copied-rows.json.gz"
REGISTRATION = "ecb5d1480abd11d79e2ca455d323a8ada63386f3807758f7b3b675d081041a3b"
PIN = "494d4529c451de578c165ff2f8f4fb6780a03c7cd9fe0c400d0a52be73026be6"
BITS = (12, 19, 22)
REGISTERS = {"direct": "%r8d", "copied": "%r13d"}
COMMANDS = {
    f"{form}-{bits}": [
        "gcc", "-nostdlib", "-static", "-no-pie", "-Wl,--build-id=none",
        f"-DRESULT={register}", f"-DCYCLE={1 << bits}", "-o", f"{form}-{bits}", SOURCE.name,
    ]
    for bits in BITS for form, register in REGISTERS.items()
}


def labels():
    return [name + "/empty" for name in COMMANDS]


def prepare(root):
    source = SOURCE.read_bytes()
    (root / SOURCE.name).write_bytes(source)
    # Three setup instructions, nine per initialized row, five more
    # before the first bounds check, fourteen per visit and five to exit.
    instructions = 3 + 9 * (1 << 22) + 5 + 14 * (1 << 22) + 5
    digest = benchmark.sha(b"")
    empty = dict(size=0, stdin=digest, stdout=digest, instructions=instructions)
    builds, cases = {}, {}
    for name, command in COMMANDS.items():
        subprocess.run(command, cwd=root, check=True)
        binary = root / name
        builds[name] = dict(command=command, binary=benchmark.sha(binary.read_bytes()))
        cases[name + "/empty"] = benchmark.Case(binary, b"", digest, instructions)
    return dict(sources={SOURCE.name: benchmark.sha(source)}, builds=builds, samples={"empty": empty}), cases


def schedule(cpu):
    # Swap which form starts each pair on alternate rounds and rotate
    # the sizes. The second CPU reverses the native and metered orders.
    native = []
    for i in range(8):
        start = i % len(BITS)
        for bits in BITS[start:] + BITS[:start]:
            forms = reversed(REGISTERS) if i % 2 else REGISTERS
            native.extend((f"{form}-{bits}/empty", "native") for form in forms)
    return trial.schedule(cpu, native, labels())


def comparisons(timings):
    same_size = [(f"direct-{n}/empty", f"copied-{n}/empty") for n in BITS]
    groups = dict(copy=trial.contrasts(timings, same_size))
    for form in REGISTERS:
        pairs = [(f"{form}-{a}/empty", f"{form}-{b}/empty") for a, b in zip(BITS, BITS[1:])]
        groups[form] = trial.contrasts(timings, pairs)
    return groups


STUDY = trial.Study(INPUTS, ARCHIVE, REGISTRATION, PIN, trial_rows.CLIENTS, COMMANDS, prepare,
                    schedule, labels, comparisons, isolated_timer=True, timer_seconds=60)

if __name__ == "__main__":
    trial.command_line(STUDY, __doc__)
