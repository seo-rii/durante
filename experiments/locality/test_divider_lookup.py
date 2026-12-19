"""Validate exact DIV operands, lookup traces and counter replay without timing gates."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations, product
from struct import unpack
from unittest import TestCase, mock

from experiments.locality import divider_lookup as study
from experiments.locality.test_fixtures import activity_v2

# (blocks, branch pairs, raw sampled divides)
COUNTS = {
    (11, 36): (49161, 36906, 32866),
    (11, 44): (57359, 45108, 32712),
    (11, 64): (77858, 65547, 32710),
    (21, 36): (52234, 39972, 32756),
    (21, 44): (60429, 48106, 32780),
    (21, 64): (80930, 68547, 32710),
}

# Independently pinned first-five-position counts and normalized pressure
# increases. All additions must vanish for the hot 16 KiB footprint.
OFFSETS = {
    (11, 36): (0, 0), (11, 44): (5150, 0), (11, 64): (5214, 0),
    (21, 36): (0, 12490052), (21, 44): (5102, 12468417), (21, 64): (5080, 12676480),
}


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        case = spec["case"]
        repeats[case, arm] += 1
        chain = spec["mode"] == "chain"
        scale = spec["width"] * (3 if spec["bits"] == study.LARGE else 1)
        ns = repeats[case, arm] * scale * (2 if chain else 1)
        row = dict(case=case, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            blocks, pairs, divides = COUNTS[spec["bits"], spec["width"]]
            window, pressure = OFFSETS[spec["bits"], spec["width"]]
            hidden = window if arm == "current" and not chain else 0
            cost = scale * (3 if chain else 1) + (pressure if arm == "current" else 0)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=blocks, branch_pairs=pairs,
                                   divides=divides, pressure_x128=cost,
                                   **activity_v2(overlapped_divides=hidden))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=5, rows=rows)


class DividerLookup(TestCase):
    def test_equal_dividends_remainders_addresses_and_sums(self):
        for size, bits, seed in study.PROFILES:
            p = study.parameters(size, bits, seed)
            n = 1 << bits
            self.assertEqual((p["ENTRIES"], p["Q_STEP"] % 2, p["R_STEP"] % 2), (n, 1, 1))
            trips = 2 * n + 257 if bits == 11 else 257
            totals = [0] * 4
            for i in range(trips, 0, -1):
                # Replay IMUL and ADD as 32-bit operations, then the mask.
                q = ((i * p["Q_STEP"] + p["Q_START"]) & 0xffffffff) & (n - 1)
                r = ((i * p["R_STEP"] + p["R_START"]) & 0xffffffff) & (n - 1)
                copy = p["BASE_Q"] + q
                a = (copy << bits) + r
                self.assertLess(a, 1 << size)
                quotient, first = divmod(a, n)
                b = p["BASE_B"] + quotient
                self.assertEqual(b, p["BASE_B"] + copy)
                self.assertLess(b, 1 << size)
                second_q, second = divmod(b, n)
                self.assertEqual((first * 8, second * 8), (r * 8, ((p["BASE_B"] + copy) & (n - 1)) * 8))
                for j, value in enumerate((first ^ p["SALT"], second ^ p["SALT"], quotient, second_q)):
                    totals[j] += value
            for width in study.WIDTHS:
                words = unpack("<10Q", study.answer(size, bits, seed, width, trips))
                self.assertEqual(words[:4], tuple(t % (1 << 64) for t in totals))
                self.assertEqual(words[4:8], tuple(x * trips * ((width - 12) // 4) for x in (3, 5, 7, 11)))
                self.assertEqual(words[8:], (a, second))
            # Each full sweep has two equal data sums. The asymmetric
            # tail distinguishes swapped stream outputs at capture size.
            sweep = unpack("<10Q", study.answer(size, bits, seed, 36, n))
            self.assertEqual(sweep[:2], (n * (n - 1) // 2,) * 2)
            full = unpack("<10Q", study.answer(size, bits, seed, 36))
            self.assertNotEqual(full[0], full[1])

    def test_registered_pairs_and_instruction_counts(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "855539a244a1e3323bc3f2919885ce4603715e622fd116cde5a843aa66faf09a")
        self.assertEqual(Counter(s["size"] for s in specs), {64: 24, 32: 6})
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 15)
        for a, b in zip(specs[::2], specs[1::2], strict=True):
            self.assertEqual({a["mode"], b["mode"]}, {"free", "chain"})
            self.assertEqual(a | dict(mode=b["mode"], case=b["case"]), b)
            trips = (1 << 22) + 257
            n = 1 << a["bits"]
            self.assertEqual(a["table_bytes"], n * 8)
            self.assertEqual(a["instructions"], 3 + 6 * n + 11 + trips * (12 + a["width"]) + 20)
            self.assertEqual((a["divides"], a["lookups"]), (2 * trips, 2 * trips))
            self.assertEqual((a["conditional_branches"], a["jumps"]), (n + trips + 1, trips + 2))

    def test_only_the_index_register_byte_can_change(self):
        free, chain = [b"prefix" + bytes.fromhex(code) + b"tail" for code in ("488d040f", "488d0407")]
        study.check_pair(free, chain)
        for a, b in ((free, free), (free, chain[:-1]), (chain, free), (free * 2, chain * 2)):
            with self.assertRaisesRegex(ValueError, "different divider lookup pair"):
                study.check_pair(a, b)

    def test_sample_windows_and_distinct_back_edges(self):
        for key, (blocks, pairs, divides) in COUNTS.items():
            self.assertEqual(study.samples(*key), dict(blocks=blocks, branch_pairs=pairs, changes=0,
                                                       sampled_divides=divides, independent_window=OFFSETS[key][0],
                                                       motion_pressure=OFFSETS[key][1]))
        begin = 3 + 6 * 2048 + 11
        body = begin + 12
        end = begin + study.TRIPS * 48
        targets = (0, 3, begin - 12, begin - 1, begin, body, body + 15, body + 16, end - 1, end)
        with mock.patch.object(study, "sample_positions", return_value=targets):
            self.assertEqual(study.samples.__wrapped__(11, 36),
                             dict(blocks=10, branch_pairs=4, changes=2, sampled_divides=4,
                                  independent_window=0, motion_pressure=0))

    def test_pins_six_orders_and_native_ratios(self):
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
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 30, 540))
        self.assertEqual(result["cases"][0]["native_ns"], 126)
        self.assertEqual(result["cases"][0]["current_overlapped_divides"], 0)
        self.assertEqual(result["cases"][3]["current_overlapped_divides"], 5150)
        self.assertEqual((len(result["comparisons"]), len(result["footprints"])), (15, 12))
        for row in result["comparisons"]:
            large = row["table_bytes"] == 16 << 20
            width = row["width"]
            pressure = OFFSETS[21 if large else 11, width][1]
            cost = width * (3 if large else 1)
            ratio = (3 * cost + pressure) / (cost + pressure)
            self.assertEqual(row["chain_over_free"], dict(native=2, before=3, current=ratio))
            self.assertEqual(row["ratio_error"], dict(before=0.5, current=abs(ratio / 2 - 1)))
            for mode in study.MODES:
                self.assertEqual(row[mode + "_over_short"]["native"], width / 36)
                self.assertEqual(row[mode + "_over_short"]["before"], width / 36)
        for row in result["footprints"]:
            base = row["width"] * (3 if row["mode"] == "chain" else 1)
            ratio = (3 * base + OFFSETS[21, row["width"]][1]) / base
            self.assertEqual(row["large_over_hot"], dict(native=3, before=3, current=ratio))

    def test_reject_changed_identity_schedule_or_raw_work(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        self.enterContext(mock.patch.object(study.model, "estimate_ns", return_value=100))
        data = synthetic()
        for field in ("before", "current_source", "source_sha256", "cases_sha256", "binaries_sha256", "model_sha256"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: None})))
        rows = data["rows"]
        for wrong in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=wrong))
        for arm, field in product(("before", "current"), ("instructions", "movs_entries", "blocks", "branch_pairs",
                                                          "changes", "divides", "addresses", "indirect",
                                                          "overlapped_divides", "pressure_x128")):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["variant"] == arm and row["case"] == "free-u64-b11-17-36":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in rows if r["variant"] == "current")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
