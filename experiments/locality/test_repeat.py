import copy
import gzip
import json
import unittest

from experiments.locality import stability
from experiments.locality.repeat import replay
from experiments.locality.score_native import HERE, load
from experiments.locality.startup import check_runs


class RepeatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = load(HERE / "fresh128.jsonl", "fresh")
        cls.repeats = json.loads(gzip.decompress((HERE / "repeats.json.gz").read_bytes()))

    def test_unchanged_inputs_repeat(self):
        result = replay(self.first, self.repeats)
        self.assertEqual(result["all"]["n"], 128)
        self.assertEqual(len(result["all"]["single_round_ratios"]), 5)
        self.assertEqual(result["single_thread"]["n"], 112)
        self.assertEqual(result["multithread"]["n"], 16)
        for key in ("v14", "v15", "locality", "activity", "between_only"):
            self.assertEqual(result["single_thread"]["varied"][key], [])

    def test_reject_incomplete_changed_or_reordered_captures(self):
        with self.assertRaisesRegex(ValueError, "four"):
            replay(self.first, self.repeats[:-1])
        for which in ("missing", "header", "case", "baseline", "order"):
            with self.subTest(which=which):
                trials = copy.deepcopy(self.repeats)
                meta, rows = trials[1]
                if which == "missing":
                    rows.pop()
                elif which == "header":
                    meta["client"] = "a" * 64
                elif which == "case":
                    rows[0]["gce_samples_ns"][0] += 1
                elif which == "baseline":
                    del rows[0]["v14"]
                else:
                    rows[0]["first"] = "v15" if rows[0]["first"] == "v14" else "v14"
                with self.assertRaises(ValueError):
                    replay(self.first, trials)

    def test_suffix_must_match_across_clients_and_paths(self):
        data = json.loads((HERE / "startup.json").read_bytes())
        for key in ("client", "v14", "drrun"):
            self.assertEqual(self.first[0][key], data["sha256"]["v15" if key == "client" else key])
        rows = data["rows"]
        check_runs(rows)
        rows[1]["after"] += 1
        with self.assertRaisesRegex(ValueError, "post-read"):
            check_runs(rows)


class RevisedRepeats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panels = stability.initial()
        cls.data = stability.revision.read(stability.ARCHIVE)

    def test_fixed_layout_reproduces_single_thread_samples(self):
        self.assertEqual(stability.model.fingerprint(self.data),
                         "1104f3698fc31a4af68a72e727f857f99676e30cc564ed9283095cffc55bde34")
        results = stability.compare(self.data, self.panels)
        for group, single, multi in (("fresh", 112, 16), ("parallel", 32, 32)):
            for arm in ("five_fixed_runs", "randomized_vs_fixed"):
                self.assertEqual(results[group][arm]["single_thread"]["n"], single)
                self.assertEqual(results[group][arm]["multithread"]["n"], multi)
            fixed = results[group]["five_fixed_runs"]["single_thread"]
            self.assertEqual(fixed["work_changed"], 0)
            self.assertEqual(fixed["estimate_changed"], 0)

    def test_different_cpu_or_layout_or_unmatched_repetitions_fail(self):
        for key in ("cpu", "aslr_disabled", "client", "missing", "identity", "count"):
            data = copy.deepcopy(self.data)
            current = data["fresh"]["2"]
            if key == "missing":
                del data["fresh"]["aslr"]
            elif key == "identity":
                current["rows"].reverse()
            elif key == "count":
                current["rows"][0]["instructions"] = False
            else:
                current["header"][key] = None
            with self.subTest(key=key), self.assertRaises(ValueError):
                stability.compare(data, self.panels)


if __name__ == "__main__":
    unittest.main()
