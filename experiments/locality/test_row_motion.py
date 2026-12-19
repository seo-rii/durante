"""Check the serialized row cycles and replay a synthetic crossover."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack_from
from unittest import TestCase, mock

from experiments.locality import row_motion as study
from experiments.locality.test_fixtures import activity_v2


COUNTS = dict(blocks=18185, addresses=1795, regions=1024, changes=0)


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        factor = {"linear": 2, "reverse": 1, "alternating": 4, "shuffled": 6}[spec["order"]]
        ns = repeats[name, arm] * 100 * spec["width"] * factor
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            delay = 100 * (factor if arm == "current" else 1)
            row["activity"] = dict(**COUNTS, branch_pairs=18181 - (spec["form"] == "split"),
                                   indirect=0, divides=0, excess_x4=0, pressure_x128=500_000,
                                   **activity_v2(load_delay_x4=delay))
        rows.append(row)
    return dict(meta=study.identity(), cpu=5, model="synthetic", kernel="test", rows=rows)


class RowMotion(TestCase):
    def test_fixed_signed_hops_and_link_checksums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "3dc8b31e3468562b202c933c5e1bf46961e802a1df810b6ed3492ea2c5484f36")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 16)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 4)
        self.assertEqual({s["instructions"] for s in specs}, {74_515_072})
        self.assertEqual({s["visits"] for s in specs}, {4_194_341})
        self.assertEqual({s["table_bytes"] for s in specs}, {32 << 20, 64 << 20})
        self.assertLess(4_194_341 * 4_194_342 // 2 * (1 << 20), 1 << 64)
        for order in study.ORDERS:
            data = study.stdin("direct", 8, order)
            links = memoryview(data)[4096:].cast("I")
            first = row = unpack_from("<I", data, 8)[0]
            self.assertEqual(len(links), 1 << 20)
            starts = []
            # Follow the serialized table for a whole cycle. Each transition
            # occurs four or five times, with a different number of prefixes
            # including it at each position in the walk.
            total = prefixes = distance = lengths = 0
            for i in range(1 << 20):
                if i % 8 == 0:
                    starts.append(row)
                nxt = links[row]
                delta = nxt - row
                if i % 8 < 7 and delta != (7, -6, 5, -4, 3, -2, 1)[i % 8] * (1 << 17):
                    self.fail(f"{order}: wrong internal hop at {i}")
                repeats = 4 + (i < 37)
                weight = repeats * (4_194_341 - i) - (1 << 20) * repeats * (repeats - 1) // 2
                total += nxt * repeats
                prefixes += nxt * weight
                distance += abs(delta) * repeats
                lengths += abs(delta) * weight
                row = nxt
                if i == 36:
                    final = row
            self.assertEqual(row, first)
            self.assertEqual(sorted(starts), list(range(1 << 17)))
            if order == "linear":
                self.assertEqual(starts, sorted(starts))
            elif order == "reverse":
                self.assertEqual(starts, sorted(starts, reverse=True))
            elif order == "alternating":
                self.assertEqual(starts[::2] + starts[1::2][::-1], sorted(starts))
            output = pack("<5Q", final, total, prefixes, distance, lengths)
            for s in (s for s in specs if s["order"] == order):
                payload = pack("<II", int(s["form"] == "split"), s["width"]) + data[8:]
                self.assertEqual(s["input_sha256"], study.benchmark.sha(payload))
                self.assertEqual(s["expected_sha256"], study.benchmark.sha(output))

    def test_samples_separate_motion_at_equal_work(self):
        for form, pairs, reads, fixed in (("direct", 18181, 16373, 14358), ("split", 18180, 14312, 12553)):
            counters, visits = study.plan(form)
            self.assertEqual(counters, dict(COUNTS, branch_pairs=pairs))
            self.assertEqual(len(visits), reads)
            for s in (s for s in study.cases() if s["form"] == form):
                self.assertEqual((s["row_samples"], s["fixed_samples"]), (reads, fixed))
                self.assertEqual(s["increasing"] + s["decreasing"], fixed - 7)
                if s["order"] in ("linear", "reverse"):
                    opposite = "decreasing" if s["order"] == "linear" else "increasing"
                    # Each of the seven displacements wraps three times.
                    self.assertEqual((s[opposite], s["reversals"], s["origin_moves_1mib"]), (21, 42, 21))
                else:
                    self.assertGreater(s["reversals"], 6000)
                    self.assertGreater(s["origin_moves_1mib"], 4500)

    def test_client_identity_six_orders_and_ratios(self):
        prior = study.transfer
        with mock.patch.multiple(study.model, NEW_CLIENT=prior.BEFORE_INDEXED_CLIENT, NEW_SOURCE=prior.BEFORE_INDEXED):
            with mock.patch.object(study.stream, "measure") as measure:
                with self.assertRaisesRegex(ValueError, "two distinct clients"):
                    study.capture(None, None, {})
                measure.assert_not_called()
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        meta = data["meta"]
        self.assertEqual((meta["before_source"], meta["before"]), (prior.BEFORE_INDEXED, prior.BEFORE_INDEXED_CLIENT))
        self.assertEqual((meta["clock"], meta["client_options"]), (False, ["-rep_bytes"]))
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["load_delay_x4"]):
            result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 16, 288))
        self.assertEqual(result["cases"][0]["native_ns"], 5600)
        self.assertEqual((len(result["comparisons"]), len(result["widths"])), (4, 8))
        for item in result["comparisons"]:
            self.assertEqual(item["reverse_over_linear"], dict(native=0.5, before=1, current=0.5))
            self.assertEqual(item["alternating_over_linear"], dict(native=2, before=1, current=2))
            self.assertEqual(item["shuffled_over_linear"], dict(native=3, before=1, current=3))
            self.assertEqual(item["shuffled_over_alternating"], dict(native=1.5, before=1, current=1.5))
        for item in result["widths"]:
            self.assertEqual(item["wide_over_narrow"], dict(native=2, before=1, current=1))

    def test_reject_changed_identity_schedule_work_and_counters(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current", "before_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: ""})))
        rows = data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=changed))
        for field in ("instructions", "movs_entries", "blocks", "addresses", "regions",
                      "branch_pairs", "changes", "divides", "indirect"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "split-8-reverse" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in rows if r["variant"] == "before")["activity"]["load_delay_x4"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
