"""Native votes and first meter runs share exactly the same executable and stdin."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace
import gzip
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import trial_limits as study
from collect import Invalid


class TrialLimits(TestCase):
    def test_worker_launcher_accepts_each_registered_schedule(self):
        # Stop before the first Docker call. This checks the executable
        # argument parser, including the actual grid selected for capture.
        from . import trial_installed
        script = Path(__file__).with_name("capture_long.sh")
        parse = r"""
docker() {
    if [[ -n $page_policy ]]; then printf '%s\n' "$page_policy" >&2; fi
    if [[ $worker_tag != durante_v15 ]]; then printf '%s\n' "$worker_tag" "$server_family" >&2; fi
    printf '%s\n' "$study" "$checker" "$capture" "${flags[@]}" >&2
    return 73
}
source "$@"
"""

        def dispatch(option):
            result = subprocess.run(["bash", "-c", parse, "capture", script,
                                     ".", ".", "unused", "2", ".", option, script],
                                    capture_output=True, text=True, timeout=5)
            return result.returncode, result.stderr.splitlines()

        for batch in vars(study).values():
            if not isinstance(batch, study.Batch):
                continue
            name = batch.prefix
            action = "--capture-sustained" if batch.deadlines == study.worker.SUSTAINED_LIMITS else "--capture-fixed"
            flags = [] if name == "trial" else ["--" + name]
            with self.subTest(batch=name):
                self.assertEqual(dispatch(f"--{name}-limits"),
                                 (73, ["trial-limits", "trial_limits", action, "--cpu", "2", *flags]))
        for name in ("", *trial_installed.GROUPS):
            flags = ["--group", name] if name else []
            option = "--trial-installed" + ("-" + name if name else "")
            with self.subTest(installed=name):
                self.assertEqual(dispatch(option), (73, ["trial-installed", "trial_installed",
                                                        "--capture-registered", "--cpu", "2", *flags]))
        for name in ("native", "unseen", *trial_installed.GROUPS):
            capture = "--capture-fixed" if name == "native" else "--capture-alternating"
            with self.subTest(v15r1=name):
                self.assertEqual(dispatch(f"--v15r1-{name}"),
                                 (73, ["durante_v15r1", "v15r1", f"v15r1-{name}", "trial_v15r1", capture,
                                       "--cpu", "2", "--group", name]))
        for name in ("reuse", "reuse-native", "links-grid", "links-grid-native",
                     "routing-sum", "routing-sum-native", "owner-span", "owner-span-native",
                     "ids-steps", "ids-steps-native", "join-pairs", "join-pairs-native",
                     "price-flow", "price-flow-native", "depot-zone", "depot-zone-native",
                     "badge-aisle", "badge-aisle-native", "stamp-queue", "stamp-queue-native"):
            capture = "--capture-fixed" if name.endswith("-native") else "--capture-alternating"
            self.assertEqual(dispatch(f"--ready-{name}"),
                             (73, ["durante_v15r1", "ready", f"ready-{name}", "trial_ready", capture,
                                   "--cpu", "2", "--group", name]))
        for name, family, checker in (
                ("ready-windows", "ready", "trial_ready_windows"),
                ("ready-owner-windows", "ready", "trial_owner_windows"),
                ("ready-checked-windows", "ready", "trial_checked_windows"),
                ("ready-join-windows", "ready", "trial_join_windows"),
                ("ready-price-windows", "ready", "trial_price_windows"),
                ("ready-depot-windows", "ready", "trial_depot_windows"),
                ("ready-badge-windows", "ready", "trial_badge_windows"),
                ("ready-stamp-windows", "ready", "trial_stamp_windows"),
                ("window-limits", "v15r1", "trial_window_replay"),
                ("grid-recheck", "v15r1", "trial_grid_recheck"),
                ("report-recheck", "v15r1", "trial_report_recheck")):
            self.assertEqual(dispatch(f"--{name}"),
                             (73, ["durante_v15r1", family, name, checker, "--capture-windows", "--cpu", "2"]))
        for name in ("native", "metered"):
            capture = "--capture-fixed" if name == "native" else "--capture-registered"
            self.assertEqual(dispatch(f"--package-{name}"),
                             (73, [f"package-{name}", "trial_package", capture, "--cpu", "2", "--kind", name]))
        for mode in ("default", "small"):
            self.assertEqual(dispatch(f"--density-{mode}"),
                             (73, [mode, "trial-limits", "trial_limits", "--capture-fixed", "--cpu", "2", "--density"]))
        for option in ("--v15r1", "--v15r1-", "--v15r1-unknown", "--v15r1-metered", "--v15r1-access-limits",
                       "--density-huge", "--trial-installed-unknown", "--trial-installed-", "--unknown-limits",
                       "--trial-limits-extra", "--device-limits-bad", "--ready", "--ready-native",
                       "--ready-original", "--ready-reuse-extra", "--v15r1-links-grid", "--ready-links-grid-extra",
                       "--ready-windows-native", "--ready-windows-extra", "--v15r1-ready-windows",
                       "--ready-owner-windows-native", "--v15r1-owner-span", "--ready-owner-span-extra",
                       "--ready-checked-windows-native", "--v15r1-ids-steps", "--ready-ids-steps-extra",
                       "--ready-join-windows-native", "--v15r1-join-pairs", "--ready-join-pairs-extra",
                       "--ready-price-windows-native", "--v15r1-price-flow", "--ready-price-flow-extra",
                       "--ready-depot-windows-native", "--v15r1-depot-zone", "--ready-depot-zone-extra",
                       "--ready-badge-windows-native", "--v15r1-badge-aisle", "--ready-badge-aisle-extra",
                       "--ready-stamp-windows-native", "--v15r1-stamp-queue", "--ready-stamp-queue-extra"):
            self.assertEqual(dispatch(option)[0], 2)
        self.assertEqual(dispatch("--device-limits-long"),
                         (73, ["device-limits", "device_limits", "--capture-fixed", "--cpu", "2", "--long"]))

    def test_accept_only_exact_inline_bytes(self):
        for data in (b"", b"0\n", bytes(range(128)), "동등".encode("utf-8")):
            self.assertEqual(study.inline(data).encode("utf-8"), data)
        for data in (b"\xff", b"abc\x80", b"\xc0\x80\n", b"\xe3"):
            self.assertIsNone(study.inline(data))

    def test_fixed_digests_match_independently_encoded_native_packets(self):
        worker = study.worker
        limits = (*worker.FIXED_LIMITS, *worker.SUSTAINED_LIMITS, worker.LIMIT)
        text = '{"time_ms":20000,"work_measurement":true}\n\0한글'
        case = dict(language="CPP20", stdin=text, expected_stdout=text)
        binary = "AQID" * 65536
        body = worker.request(case, binary, True, worker.LIMIT, output_bytes=8192)
        expected = [worker.digest(worker.request(case, binary, False, ms, output_bytes=8192)) for ms in limits]
        with patch.object(worker, "native_packets", side_effect=AssertionError("unexpected slow path")):
            self.assertEqual(study.fixed_digests(body, limits), expected)

        # Ambiguous fields and unfamiliar layouts use the general encoder.
        extra = dict(time_ms=worker.LIMIT, wall_time_ms=60000)
        for field in ("z", "additional"):
            raw = dict(limits=extra, work_measurement=True, **{field: extra})
            body = worker.canonical(raw)
            at = worker.native_packets(body)
            self.assertEqual(study.fixed_digests(body, limits), [worker.digest(at(ms)) for ms in limits])

    def test_requests(self):
        specs = study.registered()
        plan = list(study.enrollment())
        self.assertEqual(len(plan), 360)
        expected = [r["case"] for r in plan if r["problem"] in ("digits", "border")
                    or r["problem"] == "ranking" and "/limited/" in r["label"]
                    or r["problem"] == "islands" and "/896/" not in r["label"]]
        self.assertEqual([s["case"] for s in specs], expected)
        self.assertEqual(Counter(r["problem"] for r in specs),
                         dict(border=96, digits=72, ranking=48, islands=32))
        self.assertEqual(len({x for s in specs for x in s["fixed"]}), 248 * len(study.limits.LIMITS))
        with self.assertRaises(Invalid):
            study.registered(replace(study.TRANSFER, registration="0" * 64))

    def test_extension_requests(self):
        rows = study.registered(study.EXTENSION)
        self.assertEqual(Counter(r["problem"] for r in rows), dict(closure=48, bundles=48, echo=48))
        self.assertEqual([r["case"] for r in rows], [r["case"] for r in study.enrollment(study.EXTENSION)])
        self.assertEqual(len({d for r in rows for d in r["fixed"]}), 144 * len(study.limits.LIMITS))
        with self.assertRaises(Invalid):
            study.registered(replace(study.EXTENSION, prefix=study.TRANSFER.prefix))

    def test_holdout_requests(self):
        batch = study.HOLDOUT
        rows = study.registered(batch)
        self.assertEqual(Counter(r["problem"] for r in rows),
                         dict(skyline=48, divisor=48, tiles=48, radius=48, reach=48))
        self.assertEqual([r["case"] for r in rows], [r["case"] for r in study.enrollment(batch)])
        self.assertEqual(len({d for r in rows for d in r["fixed"]}), 240 * len(study.limits.LIMITS))
        with self.assertRaises(Invalid):
            study.registered(replace(batch, prefix=study.EXTENSION.prefix))

    def test_unseen_problems_are_independent_of_every_calibration_binary(self):
        from . import phase_summary
        held = study.registered(study.UNSEEN)
        self.assertEqual(Counter(s["problem"] for s in held), dict(midrank=24, routecost=24, windowmax=24))
        self.assertEqual(len({s["binary_sha256"] for s in held}), 12)
        self.assertEqual(len({d for s in held for d in s["fixed"]}), 8 * 72)
        self.assertEqual(study.WORKER_KERNELS[study.UNSEEN.registration], "6.1.0-59-cloud-amd64")
        prior = [s for batch in (*phase_summary.HISTORY.values(), study.DENSITY) for s in study.enrollment(batch)]
        for field in ("problem", "binary_sha256"):
            self.assertTrue({s[field] for s in held}.isdisjoint(s[field] for s in prior))
        for a, b in zip(held[::2], held[1::2], strict=True):
            self.assertEqual(a["input_sha256"], b["input_sha256"])
            self.assertEqual(a["expected_sha256"], b["expected_sha256"])
            self.assertEqual(a["language"], b["language"])
            self.assertNotEqual(a["method"], b["method"])

    def test_unseen_votes_use_registered_workers_and_fresh_receipts(self):
        batch = study.UNSEEN
        specs = study.registered(batch)
        data = [study.read(cpu, batch) for cpu in study.trial.CPUS]
        cells = study.vote_cells(data, specs, deadlines=batch.deadlines)
        self.assertEqual(set(cells), {(i, ms) for i in range(72) for ms in batch.deadlines})
        later = Counter()
        for votes in cells.values():
            self.assertEqual({cpu: len(v) for cpu, v in votes.items()}, {"cpu0": 3, "cpu2": 3})
            values = votes["cpu0"][1:] + votes["cpu2"][1:]
            later[values[0] if len(set(values)) == 1 else "mixed"] += 1
        self.assertEqual(later, {study.votes.AC: 438, study.votes.TLE: 120, "mixed": 18})
        with self.assertRaises(Invalid):
            study.vote_cells(data[::-1], specs, deadlines=batch.deadlines)
        data[1]["rows"][0]["trials"][0] = deepcopy(data[0]["rows"][0]["trials"][0])
        with self.assertRaisesRegex(Invalid, "reused trial vote"):
            study.vote_cells(data, specs, deadlines=batch.deadlines)

    def test_no_reordered_or_truncated_request(self):
        rows = [dict(packet=study.worker.digest(v)) for v in (b"abc", b"123")]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "requests"
            for data in (b"abc\n123\n", b"abc\n123", b"123\nabc\n", b"abc\n", b"abc\n123\n123\n"):
                path.write_bytes(gzip.compress(data))
                if data == b"abc\n123\n":
                    study.check(path, rows)
                else:
                    with self.assertRaises(ValueError):
                        study.check(path, rows)

    def test_two_estimates_per_core_and_first_votes_are_held_out(self):
        ac, tle = study.votes.AC, study.votes.TLE
        specs = [dict(problem="p", label=k, case="p/" + k, method=k, input_sha256="same") for k in "ab"]
        cells = {}
        for i, cutoff in enumerate((4, 8)):
            for ms in study.limits.LIMITS:
                expected = ac if ms >= cutoff else tle
                opposite = tle if expected == ac else ac
                cells[i, ms] = dict(cpu0=[opposite, expected, expected], cpu2=[expected] * 3)

        def sample(label, t):
            return dict(case=label, estimates=[t, t + 1], work=t, spec=dict(problem="p"))

        timings = {"a": [sample("a", 4_000_000), sample("a", 4_000_001)],
                   "b": [sample("b", 8_000_000), sample("b", 8_000_000)]}
        panels = {"p": dict(arms=dict(plus=dict(timings=timings)))}
        result = study.predictions(specs, cells, panels, "plus")
        held = result["held_out"]
        self.assertEqual((held["forward"]["correct"], held["reverse"]["correct"]), (16, 15))
        self.assertEqual((held["cpu0"]["correct"], held["cpu2"]["correct"]), (0, 16))
        self.assertEqual(result["prediction_flips"], 2)
        self.assertEqual(result["winners"]["n"], 1)
        self.assertEqual(result["winners"]["forward"]["correct"], 1)
        self.assertEqual(result["winners"]["reverse"]["both_timeout"], 1)
        bounds = result["boundaries"]["held_out"]
        self.assertEqual((bounds["forward"]["both"], bounds["reverse"]["both"]), (2, 1))
        self.assertNotIn("predictions", cells[0, 4])
        cells[1, 4]["cpu0"][-1] = ac
        result = study.predictions(specs, cells, panels, "plus")
        self.assertEqual(result["held_out"]["forward"]["n"], 15)
        self.assertEqual(result["winners"]["n"], 0)
        timings["b"][1]["estimates"].pop()
        with self.assertRaisesRegex(Invalid, "different measured"):
            study.predictions(specs, cells, panels, "plus")

    def test_duplicate_response_between_cpus(self):
        receipt = dict(sse_sha256="x", result=dict(status=study.votes.AC))
        response = dict(rows=[dict(trials=[dict(index=0, limit_ms=2, receipt=receipt)])])
        with patch.object(study, "validate"), self.assertRaisesRegex(Invalid, "reused"):
            study.vote_cells([response, deepcopy(response)], [])

    def test_bad_pass_counts(self):
        for count in (True, 1, 2.0, 4):
            with self.assertRaises(Invalid):
                study.votes.compare([{}], passes=count)
            with self.assertRaises(Invalid):
                study.votes.boundaries({}, passes=count)

    def test_registered_worker_transitions(self):
        result = study.registered_score()
        self.assertEqual((result["authority"], result["inputs"], result["launches"]),
                         ("diagnostic_only", 248, 11904))
        for arm, flips in (("base", 1), ("plus", 0)):
            row = result[arm]
            self.assertEqual((row["n"], row["consensus"], row["prediction_flips"]), (1984, 1862, flips))
            self.assertEqual((row["boundaries"]["bracketed"], row["boundaries"]["one_sided"]), (222, 26))
            self.assertEqual(row["winners"]["distinct_pairs"], 24)
            for k, correct, bounds, winners in (("cpu0", 1875, 214, 22), ("cpu2", 1869, 207, 18),
                                               ("forward", 1837, 178, 5), ("reverse", 1837, 178, 5)):
                self.assertEqual((row["held_out"][k]["n"], row["held_out"][k]["correct"]), (1885, correct))
                self.assertEqual(row["boundaries"]["held_out"][k]["both"], bounds)
                self.assertEqual(row["winners"][k]["correct"], winners)
            self.assertEqual(row["winners"]["scale_ceiling"]["forward"],
                             dict(ordered=24, maximum=19, monotone=20))

    def test_registered_extension(self):
        data = study.registered_score(study.EXTENSION)
        self.assertEqual((data["inputs"], data["launches"]), (144, 6912))
        for name, first, second in (("base", (1073, 108), (1071, 106)), ("plus", (1072, 107), (1072, 107))):
            row = data[name]
            self.assertEqual((row["n"], row["consensus"], row["prediction_flips"]), (1152, 1087, 2))
            self.assertEqual((row["boundaries"]["bracketed"], row["boundaries"]["one_sided"]), (142, 2))
            self.assertEqual((row["winners"]["n"], row["winners"]["distinct_pairs"]), (33, 29))
            for k, correct, bounds, winners in (("cpu0", 1102, 137, 31), ("cpu2", 1092, 127, 30),
                                               ("forward", *first, 27), ("reverse", *second, 27)):
                self.assertEqual((row["held_out"][k]["n"], row["held_out"][k]["correct"]), (1107, correct))
                self.assertEqual(row["boundaries"]["held_out"][k]["both"], bounds)
                self.assertEqual(row["winners"][k]["correct"], winners)
                self.assertEqual(row["winners"][k]["inverted"], 0)
            self.assertEqual(row["winners"]["scale_ceiling"]["forward"],
                             dict(ordered=33, maximum=33, monotone=33))

    def test_registered_holdout(self):
        data = study.registered_score(study.HOLDOUT)
        self.assertEqual((data["inputs"], data["launches"]), (240, 11520))
        for arm, bracket in (("base", 75), ("plus", 74)):
            row = data[arm]
            self.assertEqual((row["n"], row["consensus"], row["prediction_flips"]), (1920, 1855, 0))
            self.assertEqual((row["boundaries"]["bracketed"], row["boundaries"]["one_sided"]), (227, 13))
            self.assertEqual((row["winners"]["n"], row["winners"]["distinct_pairs"]), (69, 37))
            for k, missed, extra, bounds, winners in (("cpu0", 4, 4, 219, 67), ("cpu2", 3, 4, 221, 67),
                                                      ("forward", 154, 0, bracket, 36),
                                                      ("reverse", 154, 0, bracket, 36)):
                vote = row["held_out"][k]
                self.assertEqual((vote["n"], vote["missed_timeouts"], vote["false_timeouts"]),
                                 (1869, missed, extra))
                self.assertEqual(row["boundaries"]["held_out"][k]["both"], bounds)
                self.assertEqual(row["winners"][k]["correct"], winners)
                self.assertEqual(row["winners"][k]["inverted"], 0)
            self.assertEqual(row["winners"]["scale_ceiling"]["forward"],
                             dict(ordered=69, maximum=67, monotone=69))

    def test_arithmetic_worker(self):
        batch = study.ARITHMETIC
        specs = study.registered(batch)
        self.assertEqual([s["case"] for s in specs], [s["case"] for s in study.enrollment(batch)])
        self.assertEqual({s["problem"] for s in specs}, {"fractions", "newton"})
        with self.assertRaises(Invalid):
            study.registered(replace(batch, prefix=study.HOLDOUT.prefix))
        data = study.registered_score(batch)
        self.assertEqual((data["inputs"], data["launches"]), (96, 4608))
        for name, lost, extra, bracket, inverted in (("base", 68, 2, 30, 0), ("plus", 44, 3, 49, 1)):
            row = data[name]
            self.assertEqual((row["n"], row["consensus"], row["prediction_flips"]), (768, 742, 0))
            self.assertEqual(row["boundaries"]["bracketed"], 94)
            self.assertEqual((row["winners"]["n"], row["winners"]["distinct_pairs"]), (8, 8))
            for key, missed, false, both, wins, flips in (("cpu0", 1, 7, 86, 6, 0), ("cpu2", 1, 3, 90, 6, 0),
                                                          ("forward", lost, extra, bracket, 1, inverted),
                                                          ("reverse", lost, extra, bracket, 1, inverted)):
                actual = row["held_out"][key]
                self.assertEqual((actual["n"], actual["missed_timeouts"], actual["false_timeouts"]),
                                 (750, missed, false))
                self.assertEqual(row["boundaries"]["held_out"][key]["both"], both)
                self.assertEqual((row["winners"][key]["correct"], row["winners"][key]["inverted"]),
                                 (wins, flips))

    def test_new_inputs_on_both_deadline_grids(self):
        # Correct timeouts and the identity of a sole finisher are separate tests.
        for batch, sizes, limit, eligible, first, matches, winners in (
                (study.SEQUENCES, dict(cargoes=48, sensors=48), 256, 754, (751, 749), (706, 703), (6, 0, 0)),
                (study.SUSTAINED, dict(paths=12, primes=12, rolling=12), 2048, 288, (288, 285),
                 (268, 268), (15, 6, 6)),
                (study.COMPLEXITY, dict(common=12, connectivity=12), 2048, 190, (190, 190),
                 (181, 183), (16, 10, 12)),
                (study.THRESHOLDS, dict(thresholds=40), 2048, 314, (313, 312),
                 (307, 308), (9, 4, 5)),
                (study.AFFINE, dict(affine=12), 2048, 96, (96, 96), (94, 94), (16, 15, 15)),
                (study.ACCESS, dict(transpose=24, paircounts=24, readcalls=12), 256, 459, (458, 458),
                 (414, 415), (42, 8, 8)),
                (study.TRANSFERS, dict(writecalls=12, visitset=24, prefilled=12), 256, 363, (362, 362),
                 (301, (326, 327)), (32, 0, 18)),
                (study.ARRAYS, dict(epochs=20, radix=20), 256, 307, (306, 306),
                 (281, 290), (7, 4, 4)),
                (study.RECORDS, dict(records=24), 2048, 186, (185, 186),
                 (168, 173), (2, 1, 0)),
                (study.ROUTES, dict(pursuit=24, neighbors=24), 2048, 368, (368, 367),
                 (337, 338), (15, 1, 2)),
                (study.QUERIES, dict(ledger=24, tallies=24), 2048, 370, (368, 369),
                 (349, 351), (14, 8, 9)),
                (study.LINEAGE, dict(ancestors=24), 2048, 186, (185, 185),
                 (179, 184), (4, 2, 3)),
                (study.STRINGS, dict(edits=24, tails=24), 2048, 375, (374, 375),
                 (371, 371), (7, 7, 7)),
                (study.SEARCHES, dict(junctions=24, substrings=24), 2048, 381, (378, 378),
                 (375, 375), (10, 6, 6)),
                (study.WORKLOADS, dict(choices=24, bilinear=24), 2048, 375, (373, 370),
                 (362, 362), (16, 10, 10)),
                (study.SCANS, dict(screens=24, tickets=24), 2048, 371, (370, 371),
                 (358, 359), (12, 7, 7)),
                (study.STRUCTURES, dict(merges=24, plots=24), 2048, 376, (373, 376),
                 (372, 372), (0, 0, 0)),
                (study.GRIDS, dict(canvas=24, packs=24), 2048, 378, (376, 377),
                 (373, 373), (6, 4, 4)),
                (study.CHALLENGES, dict(inverses=24, mirrors=24, opcodes=24, prefixes=24), 2048,
                 764, (761, 763), (746, 746), (14, 3, 3)),
                (study.ARRANGEMENTS, dict(brackets=24, lanes=24), 2048, 382, (382, 382),
                 (376, 378), (8, 3, 5)),
                (study.DENSITY, dict(colors=24, spans=24), 256, 372, (370, 371),
                 (337, 341), (21, 7, 9))):
            specs = study.registered(batch)
            self.assertEqual(Counter(r["problem"] for r in specs), sizes)
            self.assertEqual([r["case"] for r in specs], [r["case"] for r in study.enrollment(batch)])
            self.assertEqual(len({d for r in specs for d in r["fixed"]}), 8 * len(specs))
            self.assertEqual(max(batch.deadlines), limit)
            data = study.registered_score(batch)
            candidate = (study.trial.WRITEBACK if batch in (study.ARRANGEMENTS, study.DENSITY) else
                         study.trial.BRANCHES if batch in (study.GRIDS, study.CHALLENGES) else
                         study.trial.ADDRESS if batch is study.STRUCTURES else
                         study.trial.LAYOUT if batch is study.SCANS else
                         study.trial.TRAVERSAL if batch in (study.SEARCHES, study.WORKLOADS) else
                         study.trial.RECURRENCE if batch is study.STRINGS else
                         study.trial.RESIDENT if batch is study.LINEAGE else
                         study.trial.CURSORS if batch is study.QUERIES else
                         study.trial.DEPTH if batch is study.ROUTES else
                         study.trial.OVERLAP if batch is study.RECORDS else
                         study.trial.FOOTPRINT if batch is study.ARRAYS else
                         study.trial.TRAFFIC if batch is study.TRANSFERS else
                         study.trial.ROTATION if batch in (study.AFFINE, study.ACCESS) else study.trial.FEEDBACK)
            self.assertEqual(data["candidate"], candidate)
            self.assertEqual(data["launches"], 48 * len(specs))
            for i, arm in enumerate(("base", "plus")):
                result = data[arm]
                self.assertEqual(result["prediction_flips"],
                                 int(batch in (study.TRANSFERS, study.ROUTES) or
                                     (batch is study.ACCESS and arm == "plus")))
                self.assertEqual(result["winners"]["n"], winners[0])
                held = result["held_out"]
                self.assertEqual((held["cpu0"]["correct"], held["cpu2"]["correct"]), first)
                counts = matches[i] if isinstance(matches[i], tuple) else (matches[i],) * 2
                for direction, correct in zip(("forward", "reverse"), counts, strict=True):
                    self.assertEqual((held[direction]["n"], held[direction]["correct"]), (eligible, correct))
                    self.assertEqual(result["winners"][direction]["correct"], winners[i + 1])
            runs = [study.read(c, batch) for c in study.trial.CPUS]
            wrong = study.limits.LIMITS if limit == 2048 else study.worker.SUSTAINED_LIMITS
            with self.assertRaisesRegex(Invalid, "different common deadline schedule"):
                study.vote_cells(runs, specs, deadlines=wrong)

    def test_kernel_is_selected_by_the_registered_requests(self):
        before = study.read(0, study.ARRANGEMENTS)
        after = study.read(0, study.DENSITY)
        self.assertNotEqual(before["meta"]["kernel"], after["meta"]["kernel"])
        for batch, run, other in ((study.ARRANGEMENTS, before, after), (study.DENSITY, after, before)):
            with self.subTest(batch=batch.prefix):
                changed = dict(run, meta=dict(run["meta"], kernel=other["meta"]["kernel"]))
                with self.assertRaisesRegex(Invalid, "different worker, host or configuration"):
                    study.validate(changed, 0, study.registered(batch), deadlines=batch.deadlines)

    def test_votes_match_the_registered_cpu_and_batch(self):
        raw = study.read(0)
        specs = study.registered()
        with self.assertRaises(Invalid):
            study.validate(raw, 2, specs)
        with patch.object(study.revision, "read", return_value=raw), self.assertRaises(Invalid):
            study.read(2)
        wrong = deepcopy(raw)
        wrong["rows"][0]["trials"][0]["index"] = True
        with self.assertRaises(Invalid):
            study.validate(wrong, 0, specs)
