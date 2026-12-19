"""Verify a load-order swap and the paired ratios without native timing gates."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import pack
from unittest import TestCase, mock

from experiments.locality import read_order as study
from experiments.locality.test_fixtures import activity_v2

COUNTS = {
    "u8-u32": dict(blocks=9161, addresses=8196, branch_pairs=9156, changes=2),
    "u16-u64": dict(blocks=10119, addresses=8191, branch_pairs=10114, changes=0),
}


def synthetic():
    rows, repeats = [], Counter()
    native = study.model.native
    for spec, arm in study.stream.crossover(study.cases()):
        case = spec["case"]
        repeats[case, arm] += 1
        factor = {"add": 2, "cmov": 3, "independent": 1}[spec["path"]]
        narrow = spec["order"] == "narrow"
        if arm == "native":
            factor *= 2 if narrow == (spec["layout"] == "fresh") else 1
        elif arm == "current" and narrow:
            factor *= 2
        ns = repeats[case, arm] * 100 * factor
        row = dict(case=case, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            counts, pages = study.samples(spec["form"], spec["layout"])
            # The candidate may observe the wider page trace in either order.
            regions = pages[spec["order"] if arm == "before" else "wide"]
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), **counts, regions=regions,
                                   pressure_x128=10000 * factor, **activity_v2(periodic_changes=counts["changes"]))
        rows.append(row)
    return dict(meta=study.identity(), cpu=5, model="synthetic", kernel="test", rows=rows)


class ReadOrder(TestCase):
    def test_same_work_and_input_for_adjacent_order_pairs(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "5d6c934cea88c16449755407c49396ffac5e4d0e68f76b9bc0bde9ebc101cfd6")
        self.assertEqual(Counter(s["instructions"] for s in specs), {37493820: 12, 41425980: 12})
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 12)
        for i, (a, b) in enumerate(zip(*[iter(specs)] * 2, strict=True)):
            orders = ("narrow", "wide")
            self.assertEqual((a["order"], b["order"]), orders if i % 2 == 0 else orders[::-1])
            self.assertEqual({k: a[k] for k in a if k not in ("order", "case")},
                             {k: b[k] for k in b if k not in ("order", "case")})
            n, w = study.FORMS[a["form"]]
            self.assertEqual((a["visits"], a["chunk"]), (4194304, 4096))
            self.assertEqual(a["narrow_bytes"], n * (4194304 if a["layout"] == "fresh" else 4096))
            self.assertEqual(a["wide_bytes"], w * 4194304)
            self.assertEqual(a["input_sha256"], study.benchmark.sha(pack("<I", a["layout"] == "fresh")))

    def test_replay_actual_scalar_operations_across_chunk_boundaries(self):
        chunk, chunks = 128, 5
        for form, layout, path in product(study.FORMS, study.LAYOUTS, study.PATHS):
            n, w = study.FORMS[form]
            start = chunk * chunks * n + 64
            space = start + chunk * chunks * w + 64
            memory = bytearray()
            seed = 0x0101010101010101
            for _ in range(space // 64):
                memory.extend(pack("<Q", seed) * 8)
                seed = (seed + (1 << 48)) % (1 << 64)
            memory[start:start + w] = bytes([255]) * w
            step = -w if path == "independent" else w

            def load(i, size):
                return int.from_bytes(memory[i:i + size], "little")

            modulus = 1 << (w * 8)
            ends = []
            for i in range(chunk * chunks):
                x = load(start + i * w, w)
                y = load((i % chunk if layout == "hot" else i) * n, n)
                if path == "cmov":
                    value = y if x + y >= modulus else x + y
                else:
                    value = (x + y + 1) % modulus
                dst = start + i * w + step
                memory[dst:dst + w] = value.to_bytes(w, "little")
                if (i + 1) % chunk == 0:
                    ends.append(value)
            answer = pack("<QQQ", load(start + step, w), load(dst, w), sum(ends) % (1 << 64))
            self.assertEqual(study.output(form, layout, path, chunk, chunks), answer, (form, layout, path))

    def test_only_the_order_of_two_machine_instructions_may_change(self):
        for form, small, large in (("u8-u32", "0fb6140e", "8b048f"), ("u16-u64", "0fb7144e", "488b04cf")):
            left, right = (b"pre" + bytes.fromhex(code) + b"post" for code in (small + large, large + small))
            study.check_pair(form, left, right)
            for a, b in ((left, left), (left, right + b"x"), (left * 2, right * 2), (right, left)):
                with self.assertRaisesRegex(ValueError, "mismatched read order"):
                    study.check_pair(form, a, b)

    def test_replay_sampled_first_address_in_both_orders(self):
        for form, fresh, hot, wide in (("u8-u32", 1024, 1, 4096), ("u16-u64", 2048, 2, 7925)):
            for layout, narrow in (("fresh", fresh), ("hot", hot)):
                counts, pages = study.samples(form, layout)
                self.assertEqual(counts, COUNTS[form])
                self.assertEqual(pages, dict(narrow=narrow, wide=wide))

    def test_ratio_errors_and_symmetric_spreads_against_both_native_directions(self):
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
        self.assertEqual(result["cases"][0]["native_ns"], 1400)
        self.assertEqual((len(result["comparisons"]), len(result["matched"])), (12, 8))
        for pair in result["comparisons"]:
            fresh = pair["layout"] == "fresh"
            self.assertEqual(pair["narrow_over_wide"], dict(native=2 if fresh else 0.5, before=1, current=2))
            self.assertEqual(pair["spread"], dict(native=1, before=0, current=1))
            self.assertEqual(pair["ratio_error"], dict(before=0.5 if fresh else 1, current=0 if fresh else 3))
        self.assertEqual(result["order_summary"]["before"]["median_ratio_error"], 0.75)
        self.assertEqual(result["order_summary"]["current"]["worst_ratio_error"], 3)
        for item in result["matched"]:
            self.assertEqual(item["add_over_independent"], dict(native=2, before=2, current=2))
            self.assertEqual(item["cmov_over_independent"], dict(native=3, before=3, current=3))

    def test_reject_changed_registration_work_and_prior_pages(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        self.enterContext(mock.patch.object(study.model, "estimate_ns", return_value=100))
        data = synthetic()
        for field in ("binaries_sha256", "source_sha256", "cases_sha256", "before_source", "current"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: None})))
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][:-1]))
        for field in ("instructions", "movs_entries", "blocks", "addresses", "regions", "branch_pairs",
                      "changes", "indirect", "divides", "write_evictions"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "u8-u32-hot-cmov-narrow" and row["variant"] == "before":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in data["rows"] if r["variant"] == "current")["activity"]["excess_x4"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
