"""Cross short qword reuse distances with adjacent and 2 KiB-spaced positions."""
from . import default_model as model, loop_controls, stream, vector_sweep as sweep
from collect import require

ARCHIVE = model.HERE / "vector-ring.json.gz"
WORDS = (1, 2, 4, 8)
STRIDES = (1, 256)
SHIFTS = (0, 2, 4, 7)


def fixture(words, stride, shift):
    require(words in WORDS and stride in STRIDES and shift in SHIFTS, "invalid ring")
    # Even a one-word ring receives a different mask and stride. Both
    # versions must touch only word zero and return the same full array.
    return sweep.qword_fixture(words, stride, shift, stride)


def cases():
    return sweep.grid(WORDS, STRIDES, SHIFTS, fixture)


def identity():
    return sweep.identity(cases)


def build(work):
    return sweep.build(work, registered=cases, inputs=fixture)


def capture(args, work, files):
    return loop_controls.capture(args, work, files, identity(), cases())


def geometry(words, stride, shift):
    # The countdown wraps at the masked span, including untouched gaps.
    return sweep.geometry(words * stride, stride, shift)


def score(data):
    return sweep.score(data, registered=cases, plan=geometry)


if __name__ == "__main__":
    stream.run(__doc__, ARCHIVE, build, capture, score)
