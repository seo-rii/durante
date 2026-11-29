import copy
import unittest

from guest import schedule
from replay import HERE, counters, raw, read, summarize


class MilanCounterTransfer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proto = read(HERE / "protocol.json")
        cls.cases = read(HERE / "registration.json")["cases"]
        _, cls.rows = raw(HERE / "evidence/primary.tar.gz")

    def test_balanced_order_per_cell(self):
        orders = {}
        for rep, target, size, mode, arm in schedule(self.proto):
            if arm != "native":
                orders.setdefault((target, size, mode), {}).setdefault(rep, []).append(arm)
        self.assertEqual(len(orders), 12)
        for reps in orders.values():
            ranks = [tuple(reps[i]) for i in range(4)]
            self.assertEqual(ranks[0], ranks[2])
            self.assertEqual(ranks[1], ranks[3])
            self.assertEqual(set(ranks), {("base", "candidate"), ("candidate", "base")})

    def test_missing_trial_or_wrong_order(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            summarize(self.rows[:-1], self.proto, self.cases)
        swapped = self.rows.copy()
        swapped[-2], swapped[-1] = swapped[-1], swapped[-2]
        with self.assertRaisesRegex(ValueError, "order"):
            summarize(swapped, self.proto, self.cases)

    def test_incomplete_report_and_wrong_profile(self):
        report = next(x["report"] for x in self.rows if x["mode"] == "plain")
        modified = copy.deepcopy(report)
        modified["measurement"]["valid"] = False
        with self.assertRaisesRegex(ValueError, "incomplete"):
            counters(modified, "plain", "x86-64-v2")
        with self.assertRaisesRegex(ValueError, "virtual CPU"):
            counters(report, "plain", "x86-64-v1")

    def test_incompatible_counting_contracts(self):
        report = next(x["report"] for x in self.rows if x["mode"] == "plain")
        for field, wrong in (("metric", "retired_instructions"), ("scope", "single_thread"),
                             ("rep_bytes_enabled", False), ("rep_telemetry_status", "disabled")):
            with self.subTest(field=field):
                modified = copy.deepcopy(report)
                modified["measurement"][field] = wrong
                with self.assertRaisesRegex(ValueError, "work metric, scope or REP telemetry"):
                    counters(modified, "plain", "x86-64-v2")

    def test_signed_difference_even_when_output_matches(self):
        rows = copy.deepcopy(self.rows)
        row = next(r for r in rows if r["target"] == "bfs-static" and r["size"] == "minimal"
                   and r["arm"] == "candidate" and r["mode"] == "plain" and r["rep"] == 0)
        before = summarize(rows, self.proto, self.cases)
        row["report"]["measurement"]["instructions"] += 11
        after = summarize(rows, self.proto, self.cases)

        def delta(result):
            cell, = [c for c in result["cells"] if c["target"] == "bfs-static"
                     and c["size"] == "minimal" and c["mode"] == "plain"]
            return cell["fields"]["instructions"]["candidate_minus_base"][0]

        self.assertEqual(delta(after), delta(before) + 11)


if __name__ == "__main__":
    unittest.main()
