"""Check the conditional scan and synthetic crossovers without executing clients."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import permutations
from struct import pack, unpack_from
from unittest import TestCase, mock

from experiments.locality import split_scan as study
from experiments.locality.test_fixtures import activity_v2


def synthetic():
    native = study.model.native
    rows, reps = [], Counter()
    for spec, arm in study.stream.crossover(study.cases()):
        name = spec["case"]
        reps[name, arm] += 1
        factor = 1 if spec["form"] in ("indexed", "backward") else 2
        ns = 100 * reps[name, arm] * factor
        row = dict(case=name, variant=arm, arm="native" if arm == "native" else "v15", cpu_ns=ns, wall_ns=2 * ns)
        if arm != "native":
            row.update(study.expected(spec))
            row["locality"] = dict(dict.fromkeys(native.COUNTERS, 0), version=1)
            row["rep_locality"] = dict(dict.fromkeys(native.REP_LOCALITY, 0), version=1)
            target = study.plan(spec["form"], spec["pattern"])[1]
            extra = activity_v2(load_delay_x4=factor * 100, periodic_changes=min(target["changes"], 2))
            row["activity"] = dict(dict.fromkeys(native.ACTIVITY, 0), pressure_x128=500_000, **extra, **target)
        rows.append(row)
    return dict(meta=study.identity(), cpu=6, model="synthetic", kernel="test", rows=rows)


class SplitScan(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_dispatch_inputs_memory_and_work(self):
        specs = list(study.cases())
        self.assertEqual(study.model.fingerprint(specs),
                         "5ee0686c8fdc6ec4332e3dc18ce9ad479bf699f8a94cc03d0645d07c24948714")
        self.assertEqual(len({s["input_sha256"] for s in specs}), 12)
        for spec in specs:
            form, pattern = spec["form"], spec["pattern"]
            raw, active, answer = study.fixture(form, pattern)
            self.assertEqual(study.benchmark.sha(raw), spec["input_sha256"])
            layout = unpack_from("<I", raw)[0]
            self.assertEqual(tuple(study.STEPS)[layout], form)
            memory = list(unpack_from("<12288I", raw, 4096))
            initial = memory.copy()
            # Recompute the full pass, including any feedback through
            # the source. A second pass must reproduce all three arrays.
            for _ in range(2):
                used = bytearray()
                for i in range(4096):
                    src = i if form in ("forward", "opposed") else 4095 - i
                    if form == "fixed-source":
                        src = 0
                    if form == "alias":
                        src = 8191 - i
                    if form == "neighbor":
                        src = 8192 - i
                    cost = 4096 + i if form == "forward" else 8191 - i
                    if form == "fixed-cost":
                        cost = 4096
                    used.append(memory[src] != 0xffffffff)
                    if used[-1]:
                        out = cost + 4096 if form == "separate" else cost
                        memory[out] = min(memory[cost], memory[src] + 7)
                self.assertEqual(used, active)
                self.assertEqual(study.benchmark.sha(pack("<12288I", *memory)), answer)
                self.assertEqual(answer, spec["expected_sha256"])
            self.assertEqual(initial == memory, form == "alias" or pattern == "skip")
            self.assertEqual(sum(active), {"skip": 0, "update": 4096, "mixed": 2048}[pattern])
            self.assertEqual(spec["updates"], 2560 * sum(active))
            self.assertEqual(spec["visits"], 10_485_760)
            body = (11 if layout < 3 else 12) * sum(active)
            bypass = (6 if layout < 3 else 7) * active.count(0)
            self.assertEqual(spec["instructions"], 35 + 2560 * (7 + body + bypass))

    def test_conditional_sites_and_address_overlap(self):
        indexed = dict(blocks=28159, addresses=28155, regions=8, branch_pairs=28153, changes=6)
        stepped = dict(blocks=30721, addresses=30717, regions=8, branch_pairs=30715, changes=10)
        for form in study.STEPS:
            expected = indexed if form in study.INDEXED else stepped
            pages = {"alias": 4, "neighbor": 5, "fixed-source": 5, "fixed-cost": 5}.get(form, 8)
            self.assertEqual(study.plan(form, "update")[1], dict(expected, regions=pages))
        self.assertEqual(study.plan("indexed", "mixed")[1],
                         dict(blocks=21762, addresses=17913, regions=8, branch_pairs=21753, changes=3977))
        self.assertEqual(study.plan("backward", "mixed")[1],
                         dict(blocks=24320, addresses=19090, regions=8, branch_pairs=24311, changes=3894))
        self.assertEqual(study.plan("indexed", "skip")[1],
                         dict(blocks=15361, addresses=7670, regions=4, branch_pairs=15354, changes=0))

    def test_first_last_and_outer_latch_samples(self):
        head = 25 + 4
        end = head + 11 * 4096
        targets = [0, head-1, head, head+2, head+3, head+10, end-3, end, end+1, end+2, end+3, end+7]
        with mock.patch.object(study, "sample_positions", return_value=targets):
            _, expected = study.plan.__wrapped__("indexed", "update")
        self.assertEqual(expected, dict(blocks=12, addresses=6, regions=3, branch_pairs=5, changes=1))

    def test_six_orders_and_equal_work_comparisons(self):
        orders = defaultdict(list)
        for row in self.data["rows"]:
            orders[row["case"]].append(row["variant"])
        for labels in orders.values():
            self.assertCountEqual(zip(*[iter(labels)] * 3), permutations(("before", "current", "native")))
        with mock.patch.object(study.model, "estimate_ns", side_effect=lambda work, _: work["load_delay_x4"]):
            result = study.score(self.data)
        self.assertEqual((result["inputs"], result["launches"]), (12, 216))
        self.assertEqual(result["cases"][0]["native_ns"], 350)
        work = {s["case"]: (s["instructions"], s["updates"]) for s in result["cases"]}
        self.assertEqual(len(result["comparisons"]), 7)
        for c in result["comparisons"]:
            self.assertEqual(work[c["case"]], work[c["reference"]])
            self.assertEqual(c["relative"], dict(native=2, before=2, current=2))

    def test_reject_changed_identity_schedule_work_or_samples(self):
        for field in ("source_sha256", "binary_sha256", "cases_sha256", "before", "current", "before_source"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                study.score(dict(self.data, meta=dict(self.data["meta"], **{field: ""})))
        rows = self.data["rows"]
        for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]]):
            with self.assertRaises(ValueError):
                study.score(dict(self.data, rows=changed))
        for arm, field in (("before", "instructions"), ("current", "movs_entries"), ("before", "changes"),
                           ("current", "addresses"), ("before", "branch_pairs"), ("current", "regions"),
                           ("before", "version"), ("current", "version")):
            data = deepcopy(self.data)
            for row in data["rows"]:
                if row["case"] == "backward-mixed" and row["variant"] == arm:
                    if field == "version":
                        row["activity"] = dict({k: row["activity"][k] for k in study.model.native.ACTIVITY}, version=1)
                    else:
                        target = row if field in row else row["activity"]
                        target[field] += 1
            with self.subTest(arm=arm, field=field), self.assertRaises(ValueError):
                study.score(data)
