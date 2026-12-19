"""Protect operand matching, the separate step and the six native crossovers."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import unpack
from unittest import TestCase, mock

from experiments.locality import divider_slack as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, width, chain = spec["case"], spec["width"], spec["mode"] == "chain"
        repeats[name, arm] += 1
        ns = repeats[name, arm] * width * (2 if chain else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            counts = study.samples(width).copy()
            divides = counts.pop("sampled_divides")
            hidden = divides // 2 if arm == "current" and not chain else 0
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), **counts, divides=divides,
                                   pressure_x128=width * (3 if chain else 1), **activity_v2(overlapped_divides=hidden))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class DividerSlack(TestCase):
    def test_identical_dividends_with_or_without_first_quotient(self):
        totals = [0] * 4
        for i in range(97):
            a = study.FIRST_A + i * (study.DA + 1)
            offset = study.FIRST_B - study.QA + i * study.DB
            q, r = divmod(a, study.DA)
            self.assertEqual(offset + q, offset + study.QA + i)
            b = offset + q
            self.assertEqual(b, study.FIRST_B + i * (study.DB + 1))
            for j, value in enumerate((q, r, *divmod(b, study.DB))):
                totals[j] += value
        for width in study.WIDTHS:
            raw = unpack("<8Q", study.answer(width, 97))
            self.assertEqual(list(raw[:4]), totals)
            self.assertEqual(raw[4:], tuple(v * 97 * ((width - 12) // 4) for v in (3, 5, 7, 11)))
        last = study.TRIPS - 1
        self.assertLess(study.QA + last, 1 << 32)
        for first, base, q, r in ((study.FIRST_A, study.DA, study.QA, study.RA),
                                  (study.FIRST_B, study.DB, study.QB, study.RB)):
            self.assertEqual(divmod(first + (base + 1) * last, base), (q + last, r + last))

    def test_registered_pairs_and_samples(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "eaf659f6ff22428b32ec513f3b6b3f72e05170fe7c34a8dd28bcdfa91899ac1a")
        for a, b in zip(specs[::2], specs[1::2], strict=True):
            self.assertEqual(a | dict(case=b["case"], mode="chain"), b)
            trips = 1 << 24
            self.assertEqual(a["instructions"], 14 + (4 + a["width"]) * trips + 18)
            self.assertEqual((a["divides"], a["conditional_branches"], a["jumps"]),
                             (2 * trips, trips + 1, trips + 1))
        for width, blocks, pairs, divides in ((12, 65546, 49233, 98468), (40, 180250, 163788, 131372),
                                               (64, 278602, 262012, 130802)):
            self.assertEqual(study.samples(width), dict(blocks=blocks, branch_pairs=pairs, changes=0,
                                                        sampled_divides=divides))
        end = 14 + (1 << 24) * 44
        with mock.patch.object(study, "sample_positions", return_value=(0, 14, 18, 33, 34, end - 1, end)):
            self.assertEqual(study.samples.__wrapped__(40),
                             dict(blocks=7, branch_pairs=3, changes=1, sampled_divides=4))

    def test_distinct_clients_required(self):
        with mock.patch.multiple(study.model, NEW_SOURCE=study.transfer.BEFORE_INDEXED, NEW_CLIENT=study.transfer.BEFORE_INDEXED_CLIENT):
            with self.assertRaisesRegex(ValueError, "two distinct clients"):
                study.capture(None, None, {})

    def test_ratios_and_six_orders(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        self.assertEqual((data["meta"]["before_source"], data["meta"]["before"]),
                         (study.transfer.BEFORE_INDEXED, study.transfer.BEFORE_INDEXED_CLIENT))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda x, _: x["pressure_x128"]):
            result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 16, 288))
        self.assertEqual(result["cases"][0]["native_ns"], 42)
        for width, pair in zip(study.WIDTHS, result["comparisons"], strict=True):
            self.assertEqual(pair["chain_over_free"], dict(native=2, before=3, current=3))
            for mode in ("free", "chain"):
                self.assertEqual(pair[mode + "_over_short"], dict.fromkeys(("native", "before", "current"), width / 12))

    def test_reject_changed_inputs_work_or_sample_order(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for key in ("before", "current_source", "source_sha256", "cases_sha256", "binaries_sha256", "model_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{key: ""})))
        rows = data["rows"]
        for wrong in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=wrong))
        for key in ("instructions", "movs_entries", "blocks", "branch_pairs", "changes", "divides", "indirect"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["variant"] == "current" and row["case"] == "free-40":
                    target = row if key in row else row["activity"]
                    target[key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in rows if r["variant"] == "before")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
