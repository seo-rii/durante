"""Check static guard targets, exact work and synthetic crossover receipts."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import guard_chain as study
from experiments.locality.test_fixtures import activity_v2


# Dynamic instructions, regular samples and samples inside a guard.
COUNTS = {(3, 4): (67108893, 16376, 12249), (3, 8): (117440541, 28669, 24581),
          (5, 4): (100663325, 24573, 20434), (5, 8): (184549405, 45059, 41047),
          (8, 4): (150994973, 36865, 32720), (8, 8): (285212701, 69645, 65500)}


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, reads, n = spec["case"], spec["reads"], spec["guards"]
        repeats[name, arm] += 1
        factor = (2 if reads else 1) * (3 if spec["path"] == "taken" else 1)
        ns = 100 * repeats[name, arm] * factor
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            _, blocks, hits = COUNTS[n, spec["width"]]
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=blocks, branch_pairs=blocks - n - 2,
                                   addresses=hits if reads else 0, regions=int(bool(reads)),
                                   pressure_x128=10000 * (factor if arm == "current" else 1), **activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), cpu=7, model="synthetic", kernel="test", rows=rows)


class GuardChain(TestCase):
    def test_matched_layouts_and_one_bit_selects_the_path(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "da8928240876f23e748e49957d4cb1e6801247a8aaf25c895f594d120d5d291e")
        self.assertEqual(Counter(Counter(s["input_sha256"] for s in specs).values()), {2: 12})
        for index, ((n, width), (work, _, _)) in enumerate(COUNTS.items()):
            group = [s for s in specs if (s["guards"], s["width"]) == (n, width)]
            self.assertCountEqual([(s["reads"], s["path"]) for s in group],
                                  [(r, p) for r in (0, 2) for p in ("fallthrough", "taken")])
            for spec in group:
                taken = int(spec["path"] == "taken")
                a, b = 0x5b61d432, 0x5b61d432 + taken
                raw, result = pack("<III", index, a, b), pack("<QQ", a << 22, b << 22)
                self.assertEqual(study.fixture(n, width, spec["path"]), (raw, result))
                self.assertEqual(spec["input_sha256"], study.benchmark.sha(raw))
                self.assertEqual(spec["expected_sha256"], study.benchmark.sha(result))
                self.assertEqual((spec["instructions"], spec["taken"]), (work, taken * n * (1 << 22)))

    def test_both_orders_visit_every_site_once_with_short_distinct_targets(self):
        def image(moves):
            raw = bytearray()
            for n, width in COUNTS:
                order = [0, *range(n - 1, 0, -1), n]
                targets = dict(zip(order[:-1], order[1:], strict=True))
                step = len(moves) + width
                for i in range(n):
                    distance = (targets[i] - i) * step
                    self.assertTrue(0 < abs(distance) <= 511 and distance != step)
                    raw += moves + b"\x90" * (width - 4) + bytes.fromhex("39 d0 75") + pack("b", distance - step)
                raw += bytes.fromhex("49 01 c2 49 01 d3 ff c9 75") + pack("b", -(n * step + 10))
            return bytes(raw)

        reg = image(bytes.fromhex("44 89 c0 44 89 ca"))
        mem = image(bytes.fromhex("8b 46 04 8b 56 08"))
        study.check_layout(reg, mem)
        with self.assertRaisesRegex(ValueError, "operands"):
            study.check_layout(reg, mem + b"\x90")
        with self.assertRaisesRegex(ValueError, "targets"):
            # Redirect the first conditional to its own head in both images.
            study.check_layout(*(x[:9] + pack("b", -10) + x[10:] for x in (reg, mem)))

    def test_sampled_guards_have_one_history_per_site_and_one_address_per_read_block(self):
        for (n, width), (_, blocks, hits) in COUNTS.items():
            for reads in (0, 2):
                self.assertEqual(study.samples(n, width, reads),
                                 dict(blocks=blocks, branch_pairs=blocks - n - 2, changes=0,
                                      addresses=hits if reads else 0, regions=int(bool(reads))))
        stop = COUNTS[3, 4][0] - 13
        positions = [0, 15, 16, 19, 20, 24, 28, 32, stop - 1, stop]
        with mock.patch.object(study, "sample_positions", return_value=positions):
            self.assertEqual(study.samples.__wrapped__(3, 4, 2),
                             dict(blocks=10, branch_pairs=3, changes=1, addresses=5, regions=1))

    def test_independent_native_medians_and_all_six_orders(self):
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
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["pressure_x128"]):
            result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 24, 432))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        self.assertEqual((len(result["comparisons"]), len(result["matched"])), (12, 12))
        for item in result["comparisons"]:
            self.assertEqual(item["taken_over_fallthrough"], dict(native=3, before=1, current=3))
        for item in result["matched"]:
            self.assertEqual(item["two_over_zero"], dict(native=2, before=1, current=2))

    def test_reject_changed_registration_schedule_work_and_raw_history(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for field in ("binary_sha256", "source_sha256", "cases_sha256", "before", "current_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: None})))
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][:-1]))
        for field in ("instructions", "movs_entries", "blocks", "branch_pairs", "changes",
                      "addresses", "regions", "indirect", "divides"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "3-4-2-taken" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
                    if field == "changes":
                        target["periodic_changes"] = 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in data["rows"] if r["variant"] == "before")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
