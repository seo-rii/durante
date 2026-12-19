"""Keep the original refinement test separate from subsequent design work."""
import gzip
from hashlib import sha256
import json
import unittest

from experiments.locality import default_model as m


def replay():
    import numpy as np

    raw = gzip.decompress((m.HERE / "preview.json.gz").read_bytes())
    m.require(sha256(raw).hexdigest() == "aaaf08667ebff2c4cbe16dbbae028fe5d677407a0835266abd9d06acf83ce9d6",
              "changed preview observations")
    preview = json.loads(raw, object_pairs_hook=m.unique)
    prices = preview["model"]
    m.require(m.fingerprint(prices) == "ca4cca89d009730de264b1c62478e81a1214ce7a3e8702986973df3b1f233281",
              "changed preview prices")

    # Match each historical counter vector to the same registered input and
    # seven references. No timings from the new client enter the comparison.
    groups = {}
    for group, name in (("native", "native216"), ("fresh", "fresh128"),
                        ("atlas", "atlas512"), ("refine", "refine128")):
        _, rows = m.capture(m.HERE / (name + ".jsonl"), group)
        for row, values in zip(rows, preview["observations"][group], strict=True):
            m.require(row["case"] == values[0], "changed registration order")
            row.update(zip((*m.native.BASE, "locality", "activity"), values[1:], strict=True))
        groups[group] = rows
    train = groups["native"] + groups["fresh"]
    data = [[r["request_sha256"], r["gce_samples_ns"], m.native.all_features(r, early=True)] for r in train]
    m.require(m.fingerprint(data) == prices["training"]["counters_and_reference_sha256"],
              "changed preview training data")
    result = {}
    # Reproduce the original per-row loss before equal weighting by problem.
    work = m.fit(train, m.WORK, balance=False)
    m.require(m.fingerprint(work) == "390fe48eed2b171becbd39890071c3a6a9eb0bf859c4fb406269a13a9d754a2b",
              "changed preview baseline")
    for candidate, fit in (("work", work), ("ordinary", prices)):
        result[candidate] = {}
        for name in ("atlas", "refine"):
            rows = groups[name]
            predicted = np.array([m.estimate_ns(m.native.all_features(r, early=True), fit) for r in rows])
            result[candidate][name] = {
                "accuracy": m.native.metric(rows, predicted / 1e6, lambda _: True),
                "limits": m.integer_limits(rows, predicted),
            }
    return result


class Preview(unittest.TestCase):
    def test_held_out_refinement(self):
        old = replay()
        work, estimate = (old[name]["refine"]["accuracy"] for name in ("work", "ordinary"))
        self.assertEqual((work["n"], work["within_30pct"], work["within_30pct_or_10ms"]), (128, 105, 125))
        self.assertEqual((estimate["n"], estimate["within_30pct"], estimate["within_30pct_or_10ms"]),
                         (128, 112, 121))
        self.assertEqual(old["ordinary"]["refine"]["limits"],
                         dict(stable_inputs=119, false_pass=37, false_timeout=1, both_correct=81))


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
