"""Build the identical-stdin CPU comparisons for the ordinary Aonohako worker."""
import argparse
import base64
from dataclasses import dataclass
import gzip
from itertools import product
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import ModuleType

from . import default_model as model, device_cpp, device_long, device_memory, device_rust, device_window
from . import long_worker as worker, revision
from collect import require, uint


@dataclass(frozen=True)
class Panel:
    name: str
    registration: str
    count: int
    seeds: tuple[int, ...]
    languages: dict[str, ModuleType]
    compiler: str = "g++"

    @property
    def problems(self):
        return {task: lang for lang, module in self.languages.items() for task in module.SIZES}

    @property
    def inputs(self):
        return model.HERE / (self.name + "-inputs.json.gz")

    def source(self, lang):
        # Window controls change the input to the original median binaries.
        module = self.languages[lang]
        stem = (device_cpp if module is device_window else module).__name__.split(".")[-1]
        return stem + (".cpp" if lang == "CPP20" else ".rs")


STANDARD = Panel("device", "ff9335bbceb6364c22fa7c112735298b4234f7f3fc850bb73b37c8c752de2dd8", 256,
                 (0x6A09E667, 0xBB67AE85), {"CPP20": device_cpp, "RUST2024": device_rust})
LONG = Panel("device-long", "b921cd5ef7cc623a4850e97441758c9781615921d5659d3b603a388f5420b465", 64,
             (0x3C6EF372,), {"CPP20": device_long})
CLANG = Panel("device-clang", "379115b5087bea4481e36c4838db55a6b920ae56a55a5e19f0b43fc31f8e8a97", LONG.count,
              LONG.seeds, LONG.languages, compiler="clang++")
WINDOW = Panel("device-window", "11b70461edf4a67cbe4383c69d2131738a2bf849fa0af72e2d9600d9e3e0b765", 32,
               (0xA54FF53A, 0x510E527F), {"CPP20": device_window})
MEMORY = Panel("device-memory", "6a3e415dc2123b334a3a35e5cba27624b31a4ed123a3e20d424dc9499cee4378", 64,
               (0x9B05688C,), {"RUST2024": device_memory})


def select_panel(parser):
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--long", dest="panel", action="store_const", const=LONG)
    choice.add_argument("--clang", dest="panel", action="store_const", const=CLANG)
    choice.add_argument("--window", dest="panel", action="store_const", const=WINDOW)
    choice.add_argument("--memory", dest="panel", action="store_const", const=MEMORY)
    parser.set_defaults(panel=STANDARD)


def plan(panel=STANDARD):
    """Keep pairs adjacent, mixing sizes, problems, distributions and seeds."""
    problems = panel.problems
    inputs = list(product(problems, range(4), range(2), range(len(panel.seeds))))
    for task, level, variant, trial in sorted(inputs, key=model.fingerprint):
        lang = problems[task]
        module = panel.languages[lang]
        n = module.SIZES[task][level]
        # Within each problem each algorithm goes first exactly half the
        # time, even conditional on one size, distribution or seed.
        first = (level + trial + variant) % 2
        for method in (first, 1 - first):
            name = module.ALGORITHMS[task][method]
            yield dict(case=f"{task}/{n}/{variant}/{trial}/{name}", problem=task, level=level, n=n,
                       variant=variant, seed=panel.seeds[trial], language=lang, method=method, algorithm=name)


def commands(panel):
    for i in (0, 1):
        if "CPP20" in panel.languages:
            yield ("CPP20", i), [panel.compiler, "-std=gnu++20", "-O2", "-static", "-Wall", "-Wextra", "-Werror",
                                 "-pedantic", f"-DMETHOD={i}", panel.source("CPP20")]
        if "RUST2024" in panel.languages:
            yield ("RUST2024", i), ["rustc", "--edition", "2024", "-O", "-Dwarnings",
                                    *(["--cfg", "method_b"] if i else []), panel.source("RUST2024")]


def build(root, panel):
    paths = {}
    for key, cmd in commands(panel):
        path = root / f"{key[0]}-{key[1]}"
        (root / cmd[-1]).write_bytes((model.HERE / cmd[-1]).read_bytes())
        subprocess.run([*cmd, "-o", path], cwd=root, check=True)
        paths[key] = path
    return paths


def answer(path, text):
    run = subprocess.run([path], input=text, capture_output=True, check=True, timeout=20)
    value = uint(int(run.stdout), "solver answer")
    require(not run.stderr and run.stdout == f"{value}\n".encode(), "invalid solver output")
    return run.stdout


def sources(panel):
    files = [panel.source(lang) for lang in panel.languages]
    files.extend(Path(m.__file__).name for m in panel.languages.values())
    if panel is WINDOW:
        files.append(Path(device_cpp.__file__).name)
    return {name: worker.digest((model.HERE / name).read_bytes()) for name in files}


def generate(out, panel=STANDARD, *, reverse=False):
    """Generate a complete packet file, independently registered before timing."""
    with TemporaryDirectory() as tmp:
        paths = build(Path(tmp), panel)
        for lang, module in panel.languages.items():
            for control in module.controls():
                text = module.make(*control)
                expected = f"{module.oracle(text)}\n".encode()
                for i in (0, 1):
                    require(answer(paths[lang, i], text) == expected, f"failed control {lang} {i} {control}")

        elfs = {k: p.read_bytes() for k, p in paths.items()}
        encoded = {k: base64.b64encode(elf).decode() for k, elf in elfs.items()}
        schedule = list(plan(panel))
        if reverse:
            schedule.reverse()
        rows = []
        with gzip.open(out, "xb", compresslevel=1) as stream:
            for i in range(0, len(schedule), 2):
                pair = schedule[i:i+2]
                s = pair[0]
                lang = s["language"]
                text = panel.languages[lang].make(s["problem"], s["n"], s["variant"], s["seed"])
                require(0 < len(text) <= 2_000_000, "invalid stdin size")
                a, b = (answer(paths[lang, method], text) for method in (0, 1))
                require(a == b, f"different answers for {s['case']}")
                case = dict(language=lang, stdin=text.decode("ascii"), expected_stdout=a.decode("ascii"))
                for spec in pair:
                    key = lang, spec["method"]
                    ordinary = worker.request(case, encoded[key], True, worker.LIMIT)
                    native = worker.request(case, encoded[key], False, worker.LIMIT)
                    rows.append(dict(spec, binary_sha256=worker.digest(elfs[key]), input_sha256=worker.digest(text),
                                     input_bytes=len(text), expected_sha256=worker.digest(a), output=int(a),
                                     ordinary=worker.digest(ordinary), native=worker.digest(native)))
                    stream.write(ordinary + b"\n")
    return dict(sources=sources(panel), rows=rows[::-1] if reverse else rows)


def registered(panel=STANDARD, *, reverse=False):
    data = revision.read(panel.inputs)
    require(model.fingerprint(data) == panel.registration and data["sources"] == sources(panel),
            "different CPU comparison registration or sources")
    rows = data["rows"]
    require(len(rows) == panel.count, "missing CPU comparison cases")
    for s, row in zip(plan(panel), rows, strict=True):
        require(model.exact_object({k: row[k] for k in s}, s), "different CPU comparison schedule")
    return rows[::-1] if reverse else rows


def requests(rows, key):
    return model.fingerprint([s[key] for s in rows])


def check(path, panel=STANDARD):
    """Recognize only complete forward and reverse registrations."""
    with gzip.open(path, "rb") as stream:
        hashes = []
        for line in stream:
            require(line.endswith(b"\n"), "truncated worker request")
            hashes.append(worker.digest(line[:-1]))
    rows = registered(panel)
    if hashes == [s["ordinary"] for s in reversed(rows)]:
        return True
    require(hashes == [s["ordinary"] for s in rows], "different device requests")
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    op = parser.add_mutually_exclusive_group(required=True)
    op.add_argument("--prepare", type=Path)
    op.add_argument("--check", type=Path)
    parser.add_argument("--reverse", action="store_true")
    select_panel(parser)
    args = parser.parse_args()
    panel = args.panel
    if args.prepare:
        result = generate(args.prepare, panel, reverse=args.reverse)
        require(model.fingerprint(result) == panel.registration, "different solver builds, data or outputs")
    elif args.reverse:
        parser.error("--reverse requires --prepare")
    reverse = check(args.prepare or args.check, panel)
    print("reverse" if reverse else "forward", requests(registered(panel, reverse=reverse), "ordinary"))


if __name__ == "__main__":
    main()
