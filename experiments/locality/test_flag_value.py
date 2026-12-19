"""Check full-word SETB results and paired estimates using synthetic timings."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import unpack
from unittest import TestCase, mock

from experiments.locality import flag_value as study
from experiments.locality.test_fixtures import activity_v2

# Blocks, memory-source addresses, sampled branch pairs, raw changes.
COUNTS = {0: (32783, 32769, 32771, 24), 2: (40984, 40969, 40970, 28), 5: (53269, 53262, 53262, 44)}


def synthetic():
    rows, repeats = [], Counter()
    native = study.model.native
    for spec, arm in study.stream.crossover(study.cases()):
        case = spec["case"]
        repeats[case, arm] += 1
        factors = dict(clear=2, extend=4, gap=1)
        if arm == "native" and spec["source"] == "memory":
            factors = dict(clear=4, extend=2, gap=1)
        factor = 1 if arm == "before" else factors[spec["form"]]
        ns = repeats[case, arm] * 100 * factor
        row = dict(case=case, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            counts = study.samples(spec["source"], spec["ops"])
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), **counts,
                                   pressure_x128=10000 * factor, **activity_v2(periodic_changes=2))
        rows.append(row)
    return dict(meta=study.identity(), cpu=5, model="synthetic", kernel="test", rows=rows)


class FlagValue(TestCase):
    def test_register_and_memory_conditions_match_for_every_word(self):
        seed, step, limit, *keys = unpack("<2051I", study.STDIN)
        key = seed
        flags = []
        for x in keys:
            self.assertEqual(key, x)
            flags.append(int(x < limit))
            key = (key + step) % (1 << 32)
        self.assertEqual((flags[0], sum(flags)), (0, 1017))
        for use in study.USES:
            *values, final = unpack("<2049I", study.output(use))
            self.assertEqual(final, key)
            for i, (value, flag) in enumerate(zip(values, flags, strict=True)):
                expected = flag
                if use == "select":
                    expected *= step
                elif use != "store":
                    expected += 384
                    expected ^= i
                    if use == "long":
                        expected = (expected + 4 * expected + 3 + seed) % (1 << 32)
                        expected ^= step
                self.assertEqual(value, expected, (use, i))

    def test_same_output_instructions_and_visits_across_triplets(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "bf1ef4b2ed348fbc77306486216630b5295c3c67663d0b2c0bdc41e364d7911b")
        self.assertEqual(Counter(s["instructions"] for s in specs), {134266904: 6, 167821336: 12, 218152984: 6})
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 4)
        self.assertEqual({s["input_sha256"] for s in specs}, {study.benchmark.sha(study.STDIN)})
        self.assertEqual({s["visits"] for s in specs}, {16777216})
        for group in zip(*[iter(specs)] * 3, strict=True):
            self.assertCountEqual([s["form"] for s in group], ("clear", "extend", "gap"))
            for field in ("source", "use", "ops", "expected_sha256", "instructions"):
                self.assertEqual(len({s[field] for s in group}), 1)

    def test_equal_width_instruction_sequences_and_unchanged_suffix(self):
        for source, compare in (("register", "4539d3"), ("memory", "4439148e")):
            code = dict(clear=f"4031c0{compare}0f92c0478d1c03",
                        extend=f"{compare}0f92c00fb6c0478d1c03",
                        gap=f"{compare}0f92c0478d1c030fb6c0")
            files = {k: b"head" + bytes.fromhex(v) + b"tail" for k, v in code.items()}
            study.check_triplet(source, files)
            for form, changed in (("gap", files["extend"]), ("extend", files["extend"][:-1]),
                                  ("clear", files["clear"].replace(b"\x40\x31", b"\x31"))):
                with self.assertRaisesRegex(ValueError, "mismatched flag value"):
                    study.check_triplet(source, dict(files, **{form: changed}))

    def test_fixed_address_and_branch_observations_for_each_depth(self):
        for source, (ops, counts) in product(study.SOURCES, COUNTS.items()):
            blocks, reads, pairs, changes = counts
            memory = source == "memory"
            self.assertEqual(study.samples(source, ops),
                             dict(blocks=blocks, addresses=reads if memory else 0, regions=2 if memory else 0,
                                  branch_pairs=pairs, changes=changes))

    def test_both_ratio_directions_and_the_gap_control(self):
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
        self.assertEqual(len(result["comparisons"]), 8)
        for cell in result["comparisons"]:
            memory = cell["source"] == "memory"
            self.assertEqual(cell["extend_over_clear"], dict(native=0.5 if memory else 2, before=1, current=2))
            self.assertEqual(cell["gap_over_clear"], dict(native=0.25 if memory else 0.5, before=1, current=0.5))
            self.assertEqual(cell["extend_over_gap"], dict(native=2 if memory else 4, before=1, current=4))
            self.assertEqual(cell["ratio_error"]["extend_over_clear"],
                             dict(before=1 if memory else 0.5, current=3 if memory else 0))
        summary = result["ratio_summary"]
        self.assertEqual(summary["extend_over_clear"]["before"], dict(median_ratio_error=0.75, worst_ratio_error=1))
        self.assertEqual(summary["extend_over_clear"]["current"], dict(median_ratio_error=1.5, worst_ratio_error=3))
        self.assertEqual(summary["gap_over_clear"]["before"]["worst_ratio_error"], 3)
        self.assertEqual(summary["extend_over_gap"]["current"]["median_ratio_error"], 0.5)

    def test_changed_identity_schedule_or_counters_are_rejected(self):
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
                if row["case"] == "memory-short-gap" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in data["rows"] if r["variant"] == "before")["activity"]["excess_x4"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
