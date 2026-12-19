"""Vary scalar store-to-load dependencies without changing the trip count."""
import subprocess

from . import benchmark, default_model as model, loop_controls, stream, transfer
from .loop_controls import expected
from collect import require

SOURCE = model.HERE / "carry.S"
ARCHIVE = model.HERE / "carry.json.gz"
BINARY_SET = "70da111e475c93b129187c89081a745bb201e9fd0e2bc76cb23e0fe514bb213c"
WORDS = 1 << 15
ROUNDS = 512
FORMS = ("advance", "reverse", "copy")
VARIANTS = ("next", "four", "separate", "clear", "alias")
DEPTHS = (1, 2, 3, 4, 6, 8)


def cases():
    for depth in DEPTHS:
        for form in FORMS:
            width = 8 if form == "reverse" else 4
            # Three setup instructions, four per pass outside the loop, ten at exit.
            instructions = 13 + ROUNDS * (4 + WORDS * (5 + depth + int(form == "copy")))
            for variant in VARIANTS:
                distance = 4 if variant == "four" else 1
                # Each chain begins with zero. A disjoint destination never feeds back.
                steps = {"clear": 0, "separate": 1}.get(variant, WORDS // distance)
                expected = benchmark.sha((depth * steps).to_bytes(width, "little"))
                yield dict(case=f"{form}-{variant}-{depth}", form=form, variant=variant, depth=depth,
                           distance=distance, width=width, instructions=instructions, expected_sha256=expected)


def build(work):
    files = {}
    obj = work / "loop.o"
    for spec in cases():
        form, variant = spec["form"], spec["variant"]
        flags = dict(WORDS=WORDS, ROUNDS=ROUNDS, WIDTH=spec["width"], DEPTH=spec["depth"],
                     DIST=spec["distance"], STEP=-1 if form == "reverse" else 1,
                     BASE="%r9" if variant in ("separate", "alias") else "%r8",
                     TABLE="other" if variant == "separate" else "source",
                     RESET=int(variant == "clear"), COPY=int(form == "copy"), REVERSE=int(form == "reverse"))
        path = work / spec["case"]
        subprocess.run(["gcc", "-c", SOURCE, "-o", obj, *(f"-D{k}={v}" for k, v in flags.items())], check=True)
        subprocess.run(["ld", "-o", path, obj], check=True)
        files[spec["case"]] = benchmark.Case(path, b"", spec["expected_sha256"], spec["instructions"])
    digests = {k: benchmark.sha(case.binary.read_bytes()) for k, case in files.items()}
    require(model.fingerprint(digests) == BINARY_SET, "different store-to-load binaries")
    return files


def identity():
    return loop_controls.identity(cases(), benchmark.sha(SOURCE.read_bytes()), binaries_sha256=BINARY_SET,
                                  prior=(transfer.PREVIOUS, transfer.PREVIOUS_CLIENT))


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def score(data):
    prices = model.read_model()
    rows, fixed, carried = [], {}, {}
    for spec, observations, native_ns in loop_controls.runs(data, identity(), cases(), expected):
        name = spec["case"]
        old, new = observations["before"], observations["current"]
        for arm, inputs in (("before", old), ("current", new)):
            require(inputs["blocks"] > 0 and not any(inputs[k] for k in
                    ("serial_pairs", "parallel_pairs", "divides", "indirect", *model.native.REP_LOCALITY)),
                    "unexpected operation")
            fixed_key = arm, spec["form"], spec["depth"]
            # All five controls execute the same instructions except the single
            # arithmetic operation and the store's destination and displacement.
            fields = {k: v for k, v in inputs.items()
                      if k not in ("pressure_x128", "excess_x4", "change_excess_min")}
            require(fixed.setdefault(fixed_key, fields) == fields, "unrelated store-to-load counter change")
            if spec["variant"] in ("next", "alias"):
                require(carried.setdefault(fixed_key, inputs) == inputs, "lost alias across registers")
        rows.append(dict(case=name, depth=spec["depth"], variant=spec["variant"], form=spec["form"],
                         native_ns=native_ns, before_ns=model.estimate_ns(old, prices),
                         current_ns=model.estimate_ns(new, prices), excess_x4=new["excess_x4"]))

    return loop_controls.comparison(data, rows)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
