"""Replay both captures, including the difference between a flag and a verdict."""
import unittest

from experiments.locality.analyze import HERE, LOADS, read, score


class Replay(unittest.TestCase):
    def test_registered_evidence(self):
        first, last = [score(read(HERE / name)) for name in ("before.json", "results.json")]
        # The second client varies the sample spacing deterministically.
        # A fixed 4096-instruction stride can alias a repeating cycle.
        self.assertEqual(first["median_samples"][LOADS[0]]["serial_pairs"], 2302)
        self.assertEqual(last["median_samples"][LOADS[0]]["serial_pairs"], 2301)
        for result in (first, last):
            self.assertEqual(result["serial_flags"], ["load_scattered_serial", "pointer_holdout",
                             "pointer_permuted", "walk1_holdout", "walk1_permuted"])
            self.assertEqual(result["parallel_flags"], ["load_scattered_parallel", "walk4_holdout", "walk4_permuted"])
            historic = result["historical_96ms"]
            self.assertEqual(historic["previous"], historic["either"])
            self.assertEqual(historic["previous"]["false_positive"], 44)
            self.assertEqual(historic["serial"], {"true_negative": 126, "true_positive": 16, "false_positive": 20})
            self.assertEqual(result["local_transfer"]["by_solver"]["separate"]["within_30pct_or_10ms"], 17)
            self.assertEqual(result["local_transfer"]["group_walks"]["separate"]["within_30pct_or_10ms"], 13)
            self.assertEqual(result["work_variation"], {})

    def test_invalid_version_or_inconsistent_distance(self):
        run = read(HERE / "results.json")
        sample = next(r["locality"] for r in run["rows"] if r["arm"] == "v15")
        for key, bad in (("version", 2), ("parallel_pairs", True),
                         ("serial_far", sample["serial_pairs"] + 1)):
            previous, sample[key] = sample[key], bad
            with self.assertRaisesRegex(ValueError, "invalid"):
                score(run)
            sample[key] = previous

    def test_clock_publication_does_not_change_sampling(self):
        live, plain = [read(HERE / name) for name in ("results.json", "no-clock.json.gz")]
        self.assertEqual(live["meta"] | {"clock": False}, plain["meta"])
        self.assertIs(live["meta"]["clock"], True)
        self.assertIs(plain["meta"]["clock"], False)
        self.assertEqual(score(live)["median_samples"], score(plain)["median_samples"])
        for name in live["cases"]:
            # Three freshly built overhead fixtures can differ in ELF
            # metadata. Both captures check exact work and stdout.
            if name not in ("startup", "loop", "rep"):
                self.assertEqual(live["cases"][name], plain["cases"][name])
        def counters(row):
            return {k: v for k, v in row.items() if k not in ("cpu_ns", "wall_ns")}

        for a, b in zip(live["rows"], plain["rows"], strict=True):
            self.assertEqual(counters(a), counters(b))

    def test_refuse_incomplete_or_mislabeled_comparisons(self):
        run = read(HERE / "results.json")
        row = run["rows"].pop()
        with self.assertRaisesRegex(ValueError, "missing"):
            score(run)
        run["rows"].append(row)
        run["cases"]["walk1_holdout"]["binary"] = run["cases"]["walk4_holdout"]["binary"]
        with self.assertRaisesRegex(ValueError, "identity"):
            score(run)

    def test_identical_bad_controls_do_not_cancel(self):
        run = read(HERE / "results.json")
        for row in run["rows"]:
            if row["case"] == LOADS[0] and row["arm"] != "native":
                row["instructions"] += 1
        with self.assertRaisesRegex(ValueError, "fixed work"):
            score(run)


if __name__ == "__main__":
    unittest.main()
