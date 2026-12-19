"""Compare repeated ordinary v15 measurements with and without ASLR."""
import argparse
import json
from pathlib import Path

from . import default_model as model, parallel, revision
from collect import require

ARCHIVE = model.HERE / "stability.json.gz"
EXTRA = ("2", "3", "4", "5", "aslr")


def initial():
    revised = revision.read()
    _, rows, *_ = revision.validate(revised)
    fresh = [r for r in rows if r["panel"] == "fresh"]
    header = dict(revised["hosts"]["fresh"], panels=["fresh"], client_options=["-rep_bytes"],
                  clock=True, aslr_disabled=True, **{k: v for k, v in revision.engine().items() if k != "v14"})
    return {"fresh": (header, fresh),
            "parallel": (model.native.load(parallel.INPUTS, "parallel")[0], parallel.load())}


def pack(directory, panels):
    result = {}
    for group in panels:
        result[group] = {}
        for index in EXTRA:
            header, rows = model.native.load(directory / f"{group}-{index}.jsonl", group,
                                             randomized=index == "aslr")
            result[group][index] = dict(header=header, rows=[revision.compact(r, r) for r in rows])
    return result


def compare(data, panels):
    require(set(data) == set(panels), "different repeat panels")
    result = {}
    frozen = model.read_model()
    for group, (header, first) in panels.items():
        require(set(data[group]) == set(EXTRA), "incomplete repeat schedule")
        trials = [first]
        for index in EXTRA:
            trial = data[group][index]
            expected = dict(header, aslr_disabled=index != "aslr")
            require(model.fingerprint(trial["header"]) == model.fingerprint(expected),
                    "different repeat host, layout or client")
            trials.append(revision.attach(first, trial["rows"]))
        result[group] = model.variability(
            trials[:-1], trials[-1], frozen,
            lambda r: r["problem"] == "parallel-divisor-interval" or r["problem"].startswith("thread-"))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--pack", type=Path, help="directory with fresh-2 through parallel-aslr JSONL captures")
    args = parser.parse_args()
    panels = initial()
    data = pack(args.pack, panels) if args.pack else revision.read(args.archive)
    result = compare(data, panels)
    if args.pack:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2))
