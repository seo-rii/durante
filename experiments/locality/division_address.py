"""Compare a table indexed by a division remainder with a cleared index."""
from statistics import median
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from collect import require

SOURCE = model.HERE / "division_address.S"
ARCHIVE = model.HERE / "division-address.json.gz"
BINARY_SET = "d2e578fc84569c5c9683139c54e9d8085128ad12603545ca88c6ce243771573a"
ROUNDS = 3 * (1 << 20)
DEPTHS = (1, 2, 4)
SPANS = (1 << 10, 1 << 18, 1 << 22)
FORMS = ("direct", "copy", "clobber", "register", "direct2", "clobber2")


def cases():
    for depth in DEPTHS:
        for span in SPANS:
            for form in FORMS:
                yield dict(case=f"{depth}-{span}-{form}", depth=depth, span=span, form=form,
                           expected_sha256=benchmark.sha(b""))


def expected(spec):
    # Nine setup instructions (including one REP STOSD), three at exit.
    # Each turn has five instructions to the first DIV, three for each
    # additional DIV, three for the comparison and three for loop control.
    step = 11 + 3 * (spec["depth"] - 1) + int(spec["form"].endswith("2"))
    return dict(instructions=12 + ROUNDS * step, movs_bytes=0, stos_bytes=4 * spec["span"],
                movs_entries=0, stos_entries=1)


def build(work):
    files = {}
    obj = work / "loop.o"
    for spec in cases():
        form = spec["form"].removesuffix("2")
        flags = dict(SPAN=spec["span"], ROUNDS=ROUNDS, DEPTH=spec["depth"], SECOND=int(form != spec["form"]),
                     REGISTER=int(form == "register"), COPY=int(form in ("copy", "clobber")),
                     CLOBBER=int(form == "clobber"))
        path = work / spec["case"]
        subprocess.run(["gcc", "-c", SOURCE, "-o", obj, *(f"-D{k}={v}" for k, v in flags.items())], check=True)
        subprocess.run(["ld", "-o", path, obj], check=True)
        files[spec["case"]] = benchmark.Case(path, b"", spec["expected_sha256"], instructions=None)
    digests = {name: benchmark.sha(case.binary.read_bytes()) for name, case in files.items()}
    require(model.fingerprint(digests) == BINARY_SET, "different division-address binaries")
    return files


def identity():
    return loop_controls.identity(cases(), benchmark.sha(SOURCE.read_bytes()), binaries_sha256=BINARY_SET,
                                  prior=(transfer.PREVIOUS, transfer.PREVIOUS_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, fixed = [], {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        size = 4 * spec["span"]
        for arm, inputs in observations.items():
            require(inputs["divides"] > 0 and not any(inputs[k] for k in
                    ("serial_pairs", "parallel_pairs", "indirect", "movs_wide_bytes", "movs_stream_bytes",
                     "stos_stream_bytes")) and inputs["stos_wide_bytes"] == (size if size > 1 << 20 else 0),
                    "unexpected division or REP activity")
            # The second load changes the block length. Within each length
            # the address path cannot affect the sampled instruction stream.
            key = arm, spec["depth"], spec["span"], spec["form"].endswith("2")
            samples = tuple(inputs[k] for k in ("blocks", "branch_pairs", "changes", "divides"))
            require(fixed.setdefault(key, samples) == samples, "different division sample positions")
        old, new = observations["before"], observations["current"]
        rows.append(dict(case=spec["case"], depth=spec["depth"], span=spec["span"], form=spec["form"],
                         native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                         current_ns=model.estimate_ns(new, prices), before_pressure_x128=old["pressure_x128"],
                         current_pressure_x128=new["pressure_x128"]))

    # Pair at identical table size and division depth before taking medians.
    lookup = {(r["depth"], r["span"], r["form"]): r for r in rows}
    ratios = {}
    for left, right in (("direct", "clobber"), ("copy", "clobber"), ("direct2", "clobber2"),
                        ("register", "direct")):
        ratios[f"{left}_over_{right}"] = {
            arm: median(lookup[d, s, left][arm + "_ns"] / lookup[d, s, right][arm + "_ns"]
                        for d in DEPTHS for s in SPANS) for arm in ("native", "before", "current")
        }
    return loop_controls.comparison(data, rows, median_ratios=ratios)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
