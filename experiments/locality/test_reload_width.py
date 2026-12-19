"""Check exact scalar reloads and synthetic crossover records without timing gates."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack
from unittest import TestCase, mock

from experiments.locality import reload_width as study
from experiments.locality.test_fixtures import activity_v2


COUNTS = {
    1: dict(blocks=24530, addresses=24526, regions=4, branch_pairs=24525, changes=22),
    4: dict(blocks=36798, addresses=36792, regions=4, branch_pairs=36794, changes=12),
}


def synthetic():
    native = study.model.native
    rows, repeats = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        case = spec["case"]
        repeats[case, arm] += 1
        factor = {"next": 4, "four": 2, "clear": 1}[spec["variant"]] * (4 // spec["width"])
        ns = repeats[case, arm] * 100 * factor
        row = dict(case=case, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=ns + 1)
        if arm != "native":
            row.update(study.loop_controls.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), **COUNTS[spec["depth"]],
                                   pressure_x128=10000 * (factor if arm == "current" else 1),
                                   excess_x4=100 * factor, **activity_v2(periodic_changes=2))
        rows.append(row)
    return dict(meta=study.identity(), cpu=5, model="synthetic", kernel="test", rows=rows)


class ReloadWidth(TestCase):
    def test_replay_two_passes_with_truncation_and_extension(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "484672271d284e59098b2f07591f51c5984c471d875e3da564361ce2bd7bde8c")
        self.assertEqual(Counter(s["instructions"] for s in specs), {100483092: 15, 150716436: 15})
        self.assertEqual(study.STDIN, b"".join(bytes([n]) * 4 for n in range(0xb0, 0xb4)))
        for s in specs:
            width, depth = s["width"], s["depth"]
            distance = 4 if s["variant"] == "four" else 1
            self.assertEqual((s["visits"], s["distance"]), (4088 * 4096, distance))
            self.assertEqual(s["input_sha256"], study.benchmark.sha(study.STDIN))
            memory = bytearray(4 * 4096)
            memory[:16] = study.STDIN
            end = 4 * (4087 + distance)
            memory[end:end + 4] = b"\xa5" * 4
            for _ in range(2):
                for src in range(0, 4 * 4088, 4):
                    value = int.from_bytes(memory[src:src + width], "little", signed=s["signed"])
                    value = value + depth if s["variant"] != "clear" else 0
                    register = pack("<I", value % (1 << 32))
                    dst = src + 4 * distance
                    memory[dst:dst + width] = register[:width]
                self.assertEqual(memory[:4 * distance], study.STDIN[:4 * distance])
                output = bytes(memory[end:end + 4]) + register
                self.assertEqual(study.benchmark.sha(output), s["expected_sha256"], s["case"])

    def test_last_register_distinguishes_sign_extension_at_both_distances(self):
        for bits in (8, 16):
            for depth in (1, 4):
                for variant in ("next", "four", "clear"):
                    unsigned, signed = [study.output(f"{kind}{bits}", variant, depth) for kind in ("u", "i")]
                    self.assertEqual(unsigned[:4], signed[:4])
                    self.assertEqual(unsigned[4:] == signed[4:], variant == "clear")
                    if variant != "clear":
                        self.assertEqual((unsigned[-1], signed[-1]), (0, 255))

    def test_sampling_setup_inner_loop_and_both_back_edges(self):
        for depth, counts in COUNTS.items():
            self.assertEqual(study.samples(depth), counts)
        end, stop = 9 + 4 + 4088 * 6, 100483092 - 11
        positions = [0, 9, 10, 11, 16, 17, end - 3, end - 2, end + 2, stop - 1, stop]
        with mock.patch.object(study, "sample_positions", return_value=positions):
            self.assertEqual(study.samples.__wrapped__(1),
                             dict(blocks=11, addresses=5, regions=2, branch_pairs=5, changes=3))

    def test_six_orders_and_fixed_depth_comparisons(self):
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
        self.assertEqual(result["cases"][0]["native_ns"], 5600)
        self.assertEqual((len(result["comparisons"]), len(result["matched"])), (10, 6))
        for item in result["comparisons"]:
            self.assertEqual(item["next_over_four"], dict(native=2, before=1, current=2))
            self.assertEqual(item["next_over_clear"], dict(native=4, before=1, current=4))
        for item in result["matched"]:
            self.assertEqual(item["u8_over_u32"], dict(native=4, before=1, current=4))
            self.assertEqual(item["u16_over_u32"], dict(native=2, before=1, current=2))
            for key in ("i8_over_u8", "i16_over_u16"):
                self.assertEqual(item[key], dict(native=1, before=1, current=1))

    def test_reject_different_work_addresses_and_unstable_samples(self):
        self.enterContext(mock.patch.multiple(study.model, NEW_SOURCE="a" * 40, NEW_CLIENT="b" * 64))
        data = synthetic()
        for field in ("binaries_sha256", "source_sha256", "cases_sha256", "before_source", "current"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(data, meta=dict(data["meta"], **{field: None})))
        with self.assertRaises(ValueError):
            study.score(dict(data, rows=data["rows"][:-1]))
        for field in ("instructions", "movs_entries", "blocks", "addresses", "regions",
                      "branch_pairs", "changes", "indirect", "divides"):
            changed = deepcopy(data)
            for row in changed["rows"]:
                if row["case"] == "i8-next-1" and row["variant"] == "current":
                    target = row if field in row else row["activity"]
                    target[field] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(changed)
        next(r for r in data["rows"] if r["variant"] == "before")["activity"]["excess_x4"] += 1
        with self.assertRaisesRegex(ValueError, "unstable loop"):
            study.score(data)
