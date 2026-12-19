"""Check paired reads, store dependencies and the two-block loop without timing gates."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack_into, unpack_from
from unittest import TestCase, mock

from experiments.locality import read_overlap as study
from experiments.locality.test_fixtures import activity_v2


# Instructions, regular samples, branch pairs, changes, updates and latches.
COUNTS = {
    256: (302383127, 73841, 49435, 438, 49371, 24268),
    2048: (302039063, 73757, 49165, 64, 49157, 24580),
    8192: (302002199, 73748, 49224, 12, 49225, 24518),
}


def synthetic():
    native = study.model.native
    scale = dict(forward=10, opposed=9, same=7, ahead=15, behind=45)
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        repeats[name, arm] += 1
        ns = repeats[name, arm] * 100 * scale[spec["layout"]] * (2 if spec["branch"] == "taken" else 1)
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            _, blocks, pairs, changes, updates, _ = COUNTS[spec["words"]]
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), blocks=blocks, branch_pairs=pairs,
                                   changes=changes, pressure_x128=1000000, addresses=updates, regions=1,
                                   **activity_v2(periodic_changes=3 if arm == "current" else 0))
        rows.append(row)
    return dict(meta=study.identity(), model="synthetic", kernel="test", cpu=0, rows=rows)


class ReadOverlap(TestCase):
    def test_both_latches_preserve_every_original_input_output_and_work_count(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "9ce2f3a63946bdf4e293ede033208b764af7ad88278afd6cd9d5d66434d46c87")
        self.assertEqual(len({s["case"] for s in specs}), 30)
        self.assertEqual(len({s["input_sha256"] for s in specs}), 15)
        self.assertEqual(len({s["expected_sha256"] for s in specs}), 12)
        self.assertEqual(study.BINARY_SHA256["taken"],
                         "9aaa01ae1ac3f5177e2da601c47d350d09b2b75b30b0e1cc2cbd6d7831078335")
        self.assertEqual(len(set(study.BINARY_SHA256.values())), 2)
        for branch in ("taken", "fallthrough"):
            original = []
            for spec in specs:
                if spec["branch"] == branch:
                    old = dict(spec)
                    old["case"] = old["case"].removeprefix(old.pop("branch") + "-")
                    original.append(old)
            self.assertEqual(study.model.fingerprint(original),
                             "4ef60b24fe9c2c6fd81cfe5b66599af4e309c27aa8480116412fff0746d1edfe")

    def test_disjoint_traversals_read_identical_values_in_opposite_directions(self):
        specs = list(study.cases())
        for words in COUNTS:
            same_size = [s for s in specs if s["words"] == words]
            self.assertEqual({s["instructions"] for s in same_size}, {COUNTS[words][0]})
            separate = {}
            for spec in same_size:
                layout = spec["layout"]
                raw = study.fixture(words, layout)
                self.assertEqual((len(raw), study.benchmark.sha(raw)), (65664, spec["input_sha256"]))
                n, passes, offset, step = unpack_from("<IIii", raw)
                self.assertEqual((n, n * passes, passes), (words, 33554432, spec["passes"]))
                self.assertEqual(step, -4 if layout == "opposed" else 4)
                if layout in ("forward", "opposed"):
                    positions = [64 + offset + i * step for i in range(words)]
                    self.assertEqual(sorted(positions), list(range(32896, 32896 + 4 * words, 4)))
                    values = [unpack_from("<I", raw, p)[0] for p in positions]
                    separate[layout] = (raw[60:68 + 4 * words], values, spec["expected_sha256"])
                else:
                    self.assertEqual(offset, dict(same=0, ahead=4, behind=-4)[layout])
            self.assertEqual(separate["opposed"], separate["forward"])

    def test_closed_form_matches_in_place_simulation_through_both_guards(self):
        for layout in study.LAYOUTS:
            memory = bytearray(study.fixture(256, layout))
            n, _, offset, step = unpack_from("<IIii", memory)
            for turn in range(1, 36):
                for i in range(n):
                    p = 64 + 4 * i
                    x = unpack_from("<I", memory, p)[0]
                    y = unpack_from("<I", memory, 64 + offset + i * step)[0]
                    pack_into("<I", memory, p, (x + 2 * y) & 0xffffffff)
                if turn in (1, 2, 17, 31, 32, 35):
                    self.assertEqual(memory[60:68 + 4 * n], study.output(n, layout, turn))

    def test_branch_histories_skip_pointer_latches_and_nested_exits(self):
        for words, (_, blocks, pairs, changes, updates, latches) in COUNTS.items():
            exits = {256: 220, 2048: 32, 8192: 6}[words]
            shared = (dict(blocks=blocks, branch_pairs=pairs, changes=changes), updates, latches)
            self.assertEqual(study.samples(words, "taken"), (*shared, updates - exits))
            self.assertEqual(study.samples(words, "fallthrough"), (*shared, exits))
        end, last = 13 + study.span(256), COUNTS[256][0] - 10
        positions = [12, 13, 16, 17, 23, end - 9, end - 3, end - 2, end + 4, last - 1, last]
        for branch, taken in (("taken", 2), ("fallthrough", 1)):
            with mock.patch.object(study, "sample_positions", return_value=positions):
                plan = study.samples.__wrapped__(256, branch)
            self.assertEqual(plan, (dict(blocks=11, branch_pairs=3, changes=3), 3, 2, taken))

    def test_distinct_clients_and_all_orders_with_opposed_faster(self):
        with mock.patch.multiple(study.model, NEW_CLIENT=study.transfer.BEFORE_INDEXED_CLIENT, NEW_SOURCE=study.transfer.BEFORE_INDEXED):
            with mock.patch.object(study.stream, "measure") as measure:
                with self.assertRaisesRegex(ValueError, "two distinct clients"):
                    study.capture(None, None, {})
                measure.assert_not_called()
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
        self.assertEqual((result["authority"], result["inputs"], result["launches"]), ("diagnostic_only", 30, 540))
        self.assertEqual([(p["branch"], p["words"]) for p in result["comparisons"]],
                         [(b, n) for b in ("taken", "fallthrough") for n in COUNTS])
        for pair in result["comparisons"]:
            self.assertEqual(pair["opposed_over_forward"], dict(native=0.9, before=1, current=1))
            self.assertEqual(pair["behind_over_ahead"], dict(native=3, before=1, current=1))
        self.assertEqual([(p["words"], p["layout"]) for p in result["matched"]],
                         [(n, a) for n in COUNTS for a in study.LAYOUTS])
        for pair in result["matched"]:
            self.assertEqual(pair["taken_over_fallthrough"], dict(native=2, before=1, current=1))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["changes"]):
            for row in study.score(data)["cases"]:
                self.assertEqual((row["before_ns"], row["current_ns"]), (row["changes"], row["changes"] - 3))

    def test_reject_wrong_identity_schedule_work_or_sample_history(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for field in ("before", "current_source", "model_sha256", "source_sha256", "binary_sha256", "cases_sha256"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: ""})))
        changed = deepcopy(data)
        hashes = changed["meta"]["binary_sha256"]
        hashes["fallthrough"] = hashes["taken"]
        with self.assertRaises(ValueError):
            study.score(changed)
        rows = data["rows"]
        for altered in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(data, rows=altered))
        for field in ("instructions", "movs_entries", "blocks", "branch_pairs", "changes", "indirect"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "fallthrough-256-forward" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in rows if r["variant"] == "before")["activity"]["pressure_x128"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
