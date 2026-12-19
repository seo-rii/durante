"""Common deadlines must cover ties, split votes, and disagreeing solvers."""
from collections import Counter
from copy import deepcopy
import json
from unittest import TestCase, mock

from . import device_limits as study
from collect import Invalid

w = study.worker
AC, TLE = study.AC, study.TLE


def cell(pair, method, actual, predicted, limit=4):
    return dict(pair=pair, problem="p", method=method, native=Counter(actual),
                predicted=predicted, predicted_ns=limit * 1_000_000 + int(predicted == TLE), limit_ms=limit)


class CommonLimits(TestCase):
    def test_both_implementations_are_adjacent_and_alternate(self):
        for panel in (study.device.STANDARD, study.device.LONG, study.device.CLANG,
                      study.device.WINDOW, study.device.MEMORY):
            with self.subTest(panel=panel.name):
                self.check_schedule(panel)

    def check_schedule(self, panel):
        specs = study.device.registered(panel)
        leaders = Counter()
        for pair in range(len(specs) // 2):
            turns = list(w.fixed_schedule(pair))
            self.assertEqual(len(turns), 48)
            self.assertEqual(Counter(turns),
                             {(2 * pair + b, ms): 3 for b in (0, 1) for ms in (2, 4, 8, 16, 32, 64, 128, 256)})
            for (a, ms), (b, other) in zip(turns[::2], turns[1::2], strict=True):
                self.assertEqual((a ^ b, ms), (1, other))
            self.assertEqual(Counter(i % 2 for i, _ in turns[::2]), {0: 12, 1: 12})
            for limit in w.FIXED_LIMITS:
                first = [specs[i]["method"] for i, ms in turns[::2] if ms == limit]
                self.assertEqual(first, [first[0], 1 - first[0], first[0]])
                leaders[specs[2 * pair]["problem"], limit] += sum(first)
        leads_per_method = 3 * len(specs) // (4 * len(panel.problems))
        self.assertEqual(leaders, {(p, ms): leads_per_method for p in panel.problems for ms in w.FIXED_LIMITS})

    def test_both_prediction_schedules_must_match_the_native_registration(self):
        panel = study.device.LONG
        data = dict(meta=dict(cpu=2))
        valid = [dict(spec=s) for s in study.device.registered(panel)]
        other = [dict(spec=s) for s in study.device.registered(study.device.CLANG)]
        with mock.patch.object(study, "validate", return_value={}), \
                mock.patch.object(study.crossover, "prior_scale", return_value=1):
            with self.assertRaisesRegex(Invalid, "missing prediction schedule"):
                study.score(data, {"forward": valid}, panel=panel)
            for wrong in (other, valid[::-1], valid[:-1]):
                with self.assertRaisesRegex(Invalid, "mismatched deadline"):
                    study.score(data, {"forward": wrong, "reverse": valid}, panel=panel)

    def test_preflight_rejects_reverse_or_reused_core_before_launch(self):
        for cpu, reverse, error in (("1", False, SystemExit), ("3", False, SystemExit), ("2", True, Invalid)):
            with mock.patch("sys.argv", ["limits", "--cpu", cpu, "--check", "requests.gz"]), \
                    mock.patch.object(study.device, "check", return_value=reverse), \
                    mock.patch("sys.stderr"), self.assertRaises(error):
                study.main()

    def test_the_longer_deadlines_preserve_order_and_cannot_cross(self):
        self.assertEqual(w.SUSTAINED_LIMITS, (16, 32, 64, 128, 256, 512, 1024, 2048))
        for pair in range(16):
            self.assertEqual(list(w.fixed_schedule(pair, w.SUSTAINED_LIMITS)),
                             [(i, ms * 8) for i, ms in w.fixed_schedule(pair)])
        with self.assertRaisesRegex(ValueError, "unregistered"):
            list(w.fixed_schedule(0, w.SUSTAINED_LIMITS[:-1]))
        lines = [w.canonical(dict(limits=dict(time_ms=w.LIMIT), work_measurement=True, binaries=[i])) + b"\n"
                 for i in (0, 1)]
        packets = w.fixed_bodies(lines, w.SUSTAINED_LIMITS)
        self.assertEqual(len(packets), 16)
        for (i, ms), packet in packets.items():
            self.assertIn(ms, w.SUSTAINED_LIMITS)
            self.assertEqual(json.loads(packet), dict(limits=dict(time_ms=ms), binaries=[i]))

    def test_change_only_meter_and_deadline_and_reuse_no_verdict(self):
        originals = [dict(limits=dict(time_ms=w.LIMIT, memory_mb=5), work_measurement=True,
                          stdin="x", binaries=[i]) for i in (0, 1)]
        lines = [w.canonical(o) + b"\n" for o in originals]
        packets = w.fixed_bodies(lines)
        for (i, ms), packet in packets.items():
            expected = deepcopy(originals[i])
            del expected["work_measurement"]
            expected["limits"]["time_ms"] = ms
            self.assertEqual(w.canonical(expected), packet)
        with self.assertRaisesRegex(ValueError, "unexpected device packet"):
            w.fixed_bodies((lines[0][:-1], lines[1]))

        calls = []

        def execute(body):
            calls.append(body)
            return w.digest(str(len(calls)).encode()), {"stdout": str(len(calls))}

        with mock.patch.object(w, "execute", side_effect=execute), mock.patch("builtins.print") as emit:
            w.replay_fixed(iter(lines))
        result = json.loads(emit.call_args.args[0])
        self.assertEqual((len(calls), len(set(calls))), (48, 16))
        for n, (trial, (index, ms)) in enumerate(zip(result["trials"], w.fixed_schedule(0), strict=True)):
            receipt = trial["receipt"]
            self.assertEqual((trial["index"], trial["limit_ms"]), (index, ms))
            self.assertEqual(receipt["request_sha256"], w.digest(packets[index, ms]))
            self.assertEqual(receipt["stdout_sha256"], w.digest(str(n + 1).encode()))

    def test_count_one_winner_once_and_exclude_mixed_votes(self):
        examples = []
        for i, (a, b) in enumerate(((AC, TLE), (TLE, AC), (TLE, TLE), (AC, AC))):
            examples.extend([cell(i, 0, [AC], a), cell(i, 1, [TLE], b)])
        examples += [cell(4, 0, [AC, TLE], AC), cell(4, 1, [TLE], TLE),
                     cell(5, 0, [AC], AC), cell(5, 1, [AC], TLE)]
        self.assertEqual(study.separated(examples), dict(pairs=6, split=1, equal=1, separated=4, correct=1,
                                                          both_pass=1, both_timeout=1, inverted=1,
                                                          distinct_separated=4,
                                                          order=dict(consistent=4, conflict=0, correct=1, tie=2,
                                                                     inverted=1, gap_at_ms_resolution=1)))

    def test_one_winner_per_input_even_when_several_deadlines_separate_it(self):
        rows = []
        for ms in (4, 8):
            rows += [dict(cell(0, 0, [AC], AC, ms), predicted_ns=3_100_000),
                     dict(cell(0, 1, [TLE], AC, ms), predicted_ns=3_900_000)]
        result = study.separated(rows)
        self.assertEqual((result["separated"], result["both_pass"]), (2, 2))
        self.assertEqual(result["order"], dict(consistent=1, conflict=0, correct=1, tie=0,
                                               inverted=0, gap_at_ms_resolution=0))
        rows[-1]["native"], rows[-2]["native"] = rows[-2]["native"], rows[-1]["native"]
        result = study.separated(rows)
        self.assertEqual((result["order"]["consistent"], result["order"]["conflict"]), (0, 1))

    def test_any_certain_timeout_decides_a_submission_even_if_other_inputs_split(self):
        examples = [cell(0, 0, [AC], AC), cell(0, 1, [TLE], TLE),
                    cell(1, 0, [AC], AC), cell(1, 1, [TLE, AC], AC)]
        suite = study.suite(examples)
        self.assertEqual(suite["submissions"], 2)
        self.assertEqual(suite["pairs"]["correct"], 1)
        examples[1]["native"] = {AC: 3}
        self.assertEqual(study.suite(examples)["pairs"]["split"], 1)
        examples[3]["native"] = {AC: 3}
        self.assertEqual(study.suite(examples)["unanimous"]["false_timeouts"], 1)

    def test_fixed_registration_rejects_swaps_reuse_and_invalid_limits(self):
        data = study.read()
        group = data["rows"][0]["trials"]
        first, second = group[:2]
        for changed in (dict(first, limit_ms=0), dict(first, index=True), second):
            group[0] = changed
            with self.assertRaisesRegex(Invalid, "limit|index|schedule"):
                study.validate(data)
        group[0] = first
        group[1] = dict(second, receipt=dict(second["receipt"], sse_sha256=first["receipt"]["sse_sha256"]))
        with self.assertRaisesRegex(Invalid, "reused"):
            study.validate(data)
        group[1] = second
        group[0] = dict(first, receipt=dict(first["receipt"], request_sha256="0"*64))
        with self.assertRaisesRegex(Invalid, "inconsistent"):
            study.validate(data)

    def test_all_integer_limit_ties_finish(self):
        specs = [dict(input_sha256="same", problem="p", method=i) for i in range(2)]
        votes = {(i, ms): {TLE if ms < 16 or i == 1 and ms == 16 else AC: 3}
                 for ms in w.FIXED_LIMITS for i in range(2)}
        result = study.score_times(specs, votes, [16_000_000, 16_000_001])
        self.assertEqual(result["all"]["unanimous"]["correct"], 16)
        self.assertEqual(result["paired_limits"]["correct"], 1)
        self.assertEqual(result["all"]["trials"]["correct"], 48)
