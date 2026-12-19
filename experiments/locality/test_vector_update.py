"""Check paired SIMD update inputs, sampled offsets and synthetic crossover records."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import unpack, unpack_from
from unittest import TestCase, mock

from experiments.locality import vector_update as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name, reads, depth = spec["case"], spec["extra_reads"], spec["depth"]
        fixed = spec["step_bytes"] == 0
        repeats[name, arm] += 1
        ns = repeats[name, arm] * 100 * (reads + 1) * depth * (2 if fixed else 1)
        row = dict(case=name, arm="native" if arm == "native" else "v15", variant=arm, cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            pressure = 26 + 32889 * 32 + 98232 * (32, 53, 75)[reads]
            if arm == "before":
                pressure += (98231 if fixed else 8546) * 299
            else:
                same = (448, 427, 405)[reads] if depth == 1 else (533, 512, 491)[reads]
                if fixed:
                    pressure += 98229 * same
                else:
                    pressure += 299 if depth == 1 else 384
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=131122, branch_pairs=131119,
                                   addresses=98232, regions=1, pressure_x128=pressure, **activity_v2())
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class VectorUpdate(TestCase):
    def test_complete_arrays_and_independent_sums(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "b02db9eaaeb9e247381db674406177c0a6ae270b9ad2e86cd5311dc20a37dfb7")
        self.assertEqual(study.model.fingerprint(study.BINARIES),
                         "c35fff649cd7f9da88cd3e83d9cf226c4f105aa39cd8365b3cf0e9b8adee1e9e")
        self.assertEqual(Counter(s["binary"] for s in specs), dict.fromkeys(study.BINARIES, 2))
        for s in specs:
            raw, result = study.fixture(s["step_bytes"])
            self.assertEqual((len(raw), study.benchmark.sha(raw)), (2180, s["input_sha256"]))
            self.assertEqual((s["visits"], s["instructions"]), (33554432, 536870943))
            step, *deltas = unpack_from("<4I", raw, 2056)
            self.assertEqual((step, deltas), (s["step_bytes"], [3, 5, 11]))
            seeds = unpack_from("<512I", raw)
            sides = unpack_from("<I60xI", raw, 2112)
            self.assertEqual(sides, (31, 57))
            values = unpack("<514I", result)
            for i, seed in enumerate(seeds):
                repeats = (65536 if step else 33554432 if i == 0 else 0)
                self.assertEqual(values[i], seed + repeats * sum(deltas))
            self.assertEqual(values[512:], tuple(x * s["visits"] for x in sides))
            self.assertEqual(study.benchmark.sha(result), s["expected_sha256"])

    def test_nearby_sampled_destinations_wrap_and_intervening_blocks(self):
        counts = dict(blocks=131122, branch_pairs=131119, addresses=98232, regions=1)
        self.assertEqual(study.sample_plan(0), dict(counts, close_updates=98231, same_updates=98231,
                                                   warmup_near=0, stationary_updates=98229, paired_updates=0,
                                                   changing_updates=0))
        self.assertEqual(study.sample_plan(4), dict(counts, close_updates=8546, same_updates=324,
                                                   warmup_near=1, stationary_updates=0, paired_updates=0,
                                                   changing_updates=98216))
        # Byte offsets 4, 68, 136, 0. A 64-byte difference still qualifies.
        targets = [0, 20, 24, 20 + 8 * 16, 35 + 16 * 16, 24 + 33 * 16, 24 + 511 * 16]
        with mock.patch.object(study, "sample_targets", return_value=list(zip(targets, range(len(targets))))):
            self.assertEqual(study.sample_plan.__wrapped__(0)["close_updates"], 3)
            self.assertEqual(study.sample_plan.__wrapped__(4)["close_updates"], 1)

    def test_forwarding_history_and_fallback_expire_after_eight_samples(self):
        for gap in (8, 9):
            # Probe twenty separate pairs. The next sample repeats the
            # previous address, then a distant one follows immediately.
            visits = [2 * i for i in range(20)]
            samples = [(0, 0)] + [(24 + i * 16, 16) for i in visits]
            samples.extend((20 + i * 16, 1) for i in range(39, 38 + gap))
            samples.extend(((24 + (38 + gap) * 16, 1), (24 + (40 + gap) * 16, 1)))

            def offset(i):
                return (19 if i == 38 + gap else i // 2) * 128

            with self.subTest(gap=gap), mock.patch.object(study, "sample_targets", return_value=samples):
                counts = study.update_geometry(start=20, index=4, update=12, visits=64,
                                               instructions=1055, offset=offset)
                self.assertEqual((counts["close_updates"], counts["same_updates"]), (1, 1))
                self.assertEqual(counts["stationary_updates"], 2 if gap == 8 else 0)
                self.assertEqual((counts["warmup_near"], counts["changing_updates"]), (0, 0))

    def test_probes_classify_later_samples_and_age_out_one_pair_at_a_time(self):
        # Successive sampled offsets are far apart. The first probe
        # changes its address. Each subsequent probe stays stationary.
        def offset(i):
            return (i // 2) * 128 + (4 if i == 1 else 0)

        for first_phase, changing in ((16, 20), (15, 0)):
            samples = [(0, 0), (24, first_phase)] + [(24 + 32 * i, 32) for i in range(1, 22)]
            with self.subTest(first_phase=first_phase), mock.patch.object(study, "sample_targets", return_value=samples):
                counts = study.update_geometry(start=20, index=4, update=12, visits=64,
                                               instructions=1055, offset=offset)
                self.assertEqual((counts["changing_updates"], counts["stationary_updates"]), (changing, 1))
                self.assertEqual(counts["close_updates"], 0)

    def test_transition_needs_both_regular_and_adjacent_visits(self):
        # The first probe sees a move. The next three regular updates
        # all use a fresh word. Only an adjacent repeat and a fourth
        # regular visit to the same word can resume full forwarding.
        samples = [(0, 0)] + [(24 + 32 * i, 1 if i else 16) for i in range(5)]
        for mismatch in (None, 7, 8):
            def offset(i):
                return (i if i < 2 or i == mismatch else 2) * 128

            with self.subTest(mismatch=mismatch), mock.patch.object(study, "sample_targets", return_value=samples):
                counts = study.update_geometry(start=20, index=4, update=12, visits=64,
                                               instructions=1055, offset=offset)
                self.assertEqual(counts["stationary_updates"], int(mismatch is None))
                self.assertEqual(counts["changing_updates"], 3 + int(mismatch is not None))
                self.assertEqual(counts["paired_updates"], 0)

    def test_reject_self_comparison(self):
        with mock.patch.multiple(study.model, NEW_SOURCE=study.transfer.BEFORE_INDEXED, NEW_CLIENT=study.transfer.BEFORE_INDEXED_CLIENT):
            with self.assertRaisesRegex(ValueError, "two distinct clients"):
                study.capture(None, None, {})

    def test_six_orders_and_matched_ratios(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        meta = data["meta"]
        self.assertEqual((meta["before_source"], meta["before"]), (study.transfer.BEFORE_INDEXED, study.transfer.BEFORE_INDEXED_CLIENT))
        self.assertEqual((meta["clock"], meta["client_options"]), (False, ["-rep_bytes"]))
        orders = defaultdict(list)
        for row in data["rows"]:
            orders[row["case"]].append(row["variant"])
        for order in orders.values():
            self.assertCountEqual(zip(*[iter(order)] * 3), permutations(("native", "before", "current")))
        result = study.score(data)
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 12, 216))
        for row, pair in zip(result["cases"], result["comparisons"], strict=True):
            self.assertEqual(pair["case"], row["case"])
            self.assertEqual(pair["over_sweep"]["native"], 1 if row["step_bytes"] else 2)
            self.assertEqual(pair["over_zero_reads"]["native"], 1 + row["extra_reads"])
            self.assertEqual(pair["over_one_add"]["native"], row["depth"])
            self.assertEqual(pair["over_one_add"]["before"], 1)
            self.assertEqual(row["current_ns"] < row["before_ns"], bool(row["step_bytes"]))
            depth_ratio = pair["over_one_add"]["current"]
            if row["depth"] == 1:
                self.assertEqual(depth_ratio, 1)
            elif row["step_bytes"]:
                self.assertLess(abs(depth_ratio - 1), .001)
            else:
                self.assertGreater(depth_ratio, 1.1)

    def test_reject_wrong_binary_schedule_work_or_missing_baseline_reserve(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        rows = data["rows"]
        bad = dict(data["meta"]["binaries_sha256"], unexpected="0" * 64)
        with self.assertRaises(ValueError):
            study.score(dict(data, meta=dict(data["meta"], binaries_sha256=bad)))
        for altered in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=altered))
        for field in ("instructions", "movs_entries", "addresses", "branch_pairs", "pressure_x128"):
            for arm in ("before", "current"):
                changed = deepcopy(data)
                for row in changed["rows"]:
                    if row["case"] == "depth-1-reads-0-step-0" and row["variant"] == arm:
                        target = row if field in row else row["activity"]
                        target[field] += 1
                with self.subTest(field=field, arm=arm), self.assertRaises(ValueError):
                    study.score(changed)
        next(r for r in rows if r["variant"] == "current")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
