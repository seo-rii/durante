"""Verify equal indexed accesses and replay synthetic first-address observations."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack
from unittest import TestCase, mock

from experiments.locality import copied_index as study
from experiments.locality.test_fixtures import activity_v2

COUNTS = dict(blocks=12813, branch_pairs=12808, changes=0, indirect=0, divides=0, excess_x4=0)
TRACES = {
    "hot": {"primary": (7242, 16), "anchor": (7242, 17), "omitted": (2637, 16)},
    "spread": {"primary": (7242, 5034), "anchor": (7242, 2253), "omitted": (2637, 2252)},
}


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        form, layout = spec["form"], spec["layout"]
        factor = {"direct": 2, "zero": 1, "sign": 4, "override": 3}[form]
        ns = repeats[name, arm] * 100 * factor * (3 if layout == "spread" else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            trace = "anchor" if spec["extra"] == "anchor" else "omitted"
            if form == "direct" or (arm == "current" and form != "override" and spec["extra"] != "anchor"):
                trace = "primary"
            addresses, regions = TRACES[layout][trace]
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            pressure = 10_000 * (factor if arm == "before" else 1)
            row["activity"] = dict(**COUNTS, addresses=addresses, regions=regions,
                                   pressure_x128=pressure, **activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), cpu=5, model="synthetic", kernel="test", rows=rows)


class CopiedIndex(TestCase):
    def test_preserve_work_and_weighted_page_values(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "65211ca56471ef9b8e9553a302f0abcf52b461cbe719a8a3624caecfbd341385")
        self.assertEqual(len(specs), 24)
        for layout, pages in (("hot", 16), ("spread", 8192)):
            group = [s for s in specs if s["layout"] == layout]
            self.assertEqual(len(group), 12)
            self.assertEqual({s["input_sha256"] for s in group}, {study.benchmark.sha(pack("<I", pages - 1))})
            self.assertEqual({s["instructions"] for s in group}, {52_469_796})
            self.assertEqual({s["visits"] for s in group}, {2_097_152})
            # The 32-bit multiply wraps before the page mask is applied.
            total = sum(i * (1 + ((i * 4051 & 0xffffffff) & (pages - 1))) for i in range(2_097_152, 0, -1))
            expected = pack("<3Q", total, total, 19 * 2_097_152)
            self.assertEqual(study.output(layout), expected)
            self.assertEqual({s["expected_sha256"] for s in group}, {study.benchmark.sha(expected)})

    def test_direct_and_extended_load_machine_code(self):
        direct, zero, sign = (bytes.fromhex(code) for code in
                              ("4489c24889d6438b0496", "4489c24889d6418b04b6", "4963d14889d6418b04b7"))
        study.check_variants(direct, zero, sign)
        for a, b, c in ((direct, sign, zero), (direct, zero, sign + b"x"),
                        (direct * 2, zero * 2, sign * 2), (b"", b"", b"")):
            with self.assertRaisesRegex(ValueError, "mismatched copied index"):
                study.check_variants(a, b, c)

    def test_sampled_page_reuse_rejects_bad_extensions(self):
        for layout, mask in (("hot", 15), ("spread", 8191)):
            fixed, traces = study.samples(layout)
            self.assertEqual(fixed, dict(blocks=12813, branch_pairs=12808, changes=0,
                                         indirect=0, divides=0, write_evictions=0))
            histories = defaultdict(list)
            for pos in study.sample_positions(52_469_796):
                if pos < 40_983:
                    continue
                visit, offset = divmod(pos - 40_983, 25)
                if offset < 11:
                    continue
                count = 2_097_152 - visit
                page = (count * 4051) & mask
                index = page * 1024
                dirty = (count << 32) | index
                negative = (index - 8192 * 1024) & 0xffffffff
                signed = unpack("<i", pack("<I", negative))[0]
                wrong = index ^ 32768
                self.assertLess(signed, 0)
                self.assertEqual(dirty & 0xffffffff, index)
                self.assertEqual(8192 * 4096 + signed * 4, page * 4096)
                self.assertEqual((wrong & ~65535) | (index & 65535), index)
                first = offset < 20
                histories["primary"].append(page)
                histories["anchor"].append(8192 if first else page)
                histories["dirty"].append(dirty // 1024 if first else page)
                histories["unsigned"].append(8192 + negative // 1024 if first else page)
                histories["partial"].append(wrong // 1024 if first else page)
                if not first:
                    histories["omitted"].append(page)
            # Use an independent most-recent-first queue for each set.
            observed = {}
            for name, history in histories.items():
                sets = defaultdict(list)
                misses = 0
                for page in history:
                    ways = sets[page & 1023]
                    if page in ways:
                        ways.remove(page)
                    else:
                        misses += 1
                    ways.insert(0, page)
                    del ways[4:]
                observed[name] = len(history), misses
            for name, counts in TRACES[layout].items():
                self.assertEqual(observed[name], counts)
                self.assertEqual(traces[name], dict(zip(("addresses", "regions"), counts)))
            for name in ("dirty", "unsigned", "partial"):
                self.assertNotIn(observed[name], TRACES[layout].values())

    def test_six_orders_and_diagnostic_ratios(self):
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
        self.assertEqual(result["cases"][0]["native_ns"], 700)
        self.assertEqual((len(result["comparisons"]), len(result["layouts"])), (18, 12))
        for item in result["comparisons"]:
            ratio = {"zero": 0.5, "sign": 2, "override": 1.5}[item["form"]]
            self.assertEqual(item["over_direct"], dict(native=ratio, before=ratio, current=1))
        for item in result["layouts"]:
            self.assertEqual(item["spread_over_hot"], dict(native=3, before=1, current=1))
        for item in result["cases"]:
            prior = "anchor" if item["extra"] == "anchor" else "omitted"
            self.assertEqual(item["before_trace"], "primary" if item["form"] == "direct" else prior)
            direct = item["form"] == "direct"
            visible = item["form"] != "override" and item["extra"] != "anchor"
            self.assertEqual(item["current_trace"], "primary" if direct or visible else prior)

    def test_reject_changed_work_identity_or_false_copy(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for field in ("source_sha256", "binaries_sha256", "cases_sha256", "before", "current", "before_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: ""})))
        rows = data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=changed))
        for field in ("instructions", "stos_entries", "blocks", "branch_pairs", "changes", "divides",
                      "indirect", "write_evictions", "addresses", "regions"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "spread-stack-sign" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        for case, trace in (("spread-single-zero", "omitted"), ("spread-stack-sign", "omitted"),
                            ("spread-anchor-zero", "primary"), ("spread-anchor-sign", "primary")):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == case and row["variant"] == "current":
                    addresses, regions = TRACES["spread"][trace]
                    row["activity"].update(addresses=addresses, regions=regions)
            with self.subTest(case=case), self.assertRaises(ValueError):
                study.score(changed)
        for arm, form in (("before", "zero"), ("current", "override")):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == f"hot-anchor-{form}" and row["variant"] == arm:
                    row["activity"].update(addresses=7242, regions=16)
            with self.subTest(arm=arm), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in rows if r["variant"] == "before")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
