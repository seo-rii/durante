"""Measure four matched treatments of the same static executable per input."""
from . import walk_measure as trial
from collect import require


def study(source, inputs, archive, registration, digest, *, candidate=trial.BALANCED, legacy_order=True):
    """The last two input coordinates form the four positions in a Williams square."""
    name = source.SOURCE.stem
    prefix = name + "/"
    treatments = tuple(dict.fromkeys(args[-2:] for args in source.SAMPLES))
    samples = tuple(dict.fromkeys(args[:-2] for args in source.SAMPLES))
    require(len(treatments) == 4 and len(source.SAMPLES) == len(samples) * len(treatments)
            and set(source.SAMPLES) == {s + t for s in samples for t in treatments},
            "incomplete assembly control")

    def labels():
        return [prefix + source.label(*args) for args in source.SAMPLES]

    def prepare(root):
        plan, cases = source.prepare(root)
        require(set(plan["samples"]) == set(cases) and len(cases) == len(source.SAMPLES)
                and set(labels()) == {prefix + k for k in cases}, "wrong assembly samples")
        build = dict(command=plan["commands"], binary=plan["binary"])
        return (dict(sources={source.SOURCE.name: plan["source"]}, builds={name: build},
                     samples=plan["samples"], comparisons=plan["comparisons"]),
                {prefix + k: v for k, v in cases.items()})

    def schedule(cpu):
        slots = tuple(map(str, range(len(treatments))))
        row = {str(i) + "/" + "/".join(map(str, s)): prefix + source.label(*(s + t))
               for s in samples for i, t in enumerate(treatments)}
        # Older archives always start with the first input after
        # each input has had a turn. New panels keep rotating.
        order = trial.four_build_schedule(cpu, slots, samples, legacy_order=legacy_order)
        return [(row[k], arm) for k, arm in order]

    def comparisons(timings):
        return {key: trial.contrasts(timings, ((prefix + a, prefix + b) for a, b in pairs))
                for key, pairs in source.comparisons().items()}

    return trial.Study(inputs, archive, registration, digest, dict(base=trial.CONTROL, plus=candidate),
                       {name: list(source.COMMANDS)}, prepare, schedule, labels, comparisons, isolated_timer=True)
