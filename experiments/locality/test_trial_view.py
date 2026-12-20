"""Validate the values and identity checks behind the offline trial viewer."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import mock_open, patch
import json
import re

from . import trial_view as view
from collect import Invalid


def panel():
    def series(candidate):
        def row(key, i):
            return dict(case=key, references=[27+i, 3+i, 6+i], estimates=[candidate+i, 220])

        timings = {k: [row(k, 0), row(k, 1)] for k in ("A</script>", "B", "C")}
        return dict(timings=timings, methods=dict(pairs=[("B", "A</script>")]),
                    sizes=dict(pairs=[("B", "C")]))
    return dict(arms=dict(base=series(60), plus=series(44)))


class Trials(TestCase):
    def test_registered_suites_are_selectable_in_both_views(self):
        from . import trial_installed

        template = (view.replay.model.HERE / "trial_view.html").read_text(encoding="utf-8")
        choices = template.split("const suites = {", 1)[1].split("}", 1)[0]
        names = set(re.findall(r'\b(\w+)\s*:', choices))
        self.assertTrue({"worker_density", "density"} <= names)
        for group in trial_installed.GROUPS.values():
            for batch in group:
                key = "transfer" if batch is view.limits.TRANSFER else batch.prefix
                self.assertIn(key, names)
                self.assertIn({"transfer": "worker", "extension": "worker_extra"}.get(key, "worker_" + key),
                              names)

    def test_units_and_orientation(self):
        with patch.object(view.replay, "AXES", {"ranking": ("methods", "sizes")}):
            data = view.compact({"ranking": panel()})["ranking"]
        self.assertEqual(data["timings"]["B"], [[9, 54, 120, 88], [11, 56, 122, 90]])
        self.assertEqual(data["pairs"]["methods"], [("B", "A</script>")])
        self.assertEqual(data["pairs"]["sizes"], [("B", "C")])

    def test_no_mixed_snapshots(self):
        original = panel()
        with patch.object(view.replay, "AXES", {"ranking": ("methods", "sizes")}):
            for mode in ("sign", "core", "case", "time", "overflow", "different", "dangling"):
                changed = deepcopy(original)
                plus = changed["arms"]["plus"]
                b = plus["timings"]["B"]
                if mode == "sign":
                    plus["methods"]["pairs"][0] = ("A</script>", "B")
                elif mode == "core":
                    b.pop()
                elif mode == "case":
                    b[0]["case"] = "unknown"
                elif mode == "time":
                    b[1]["estimates"][0] = 0
                elif mode == "overflow":
                    b[1]["estimates"][0] = 2**53
                elif mode == "different":
                    b[0]["references"][0] += 1
                else:
                    for arm in changed["arms"].values():
                        arm["timings"].pop("C")
                with self.subTest(mode=mode), self.assertRaises(Invalid):
                    view.compact({"ranking": changed})

    def test_no_crossing_or_script_breakout(self):
        a = dict(candidate="x", panels={"ranking": panel()})
        b = dict(candidate="x", panels={"relay": panel()})
        with patch.multiple(view.replay, STUDIES=b["panels"], TRANSFER=a["panels"],
                            AXES={k: ("methods", "sizes") for k in ("ranking", "relay")}):
            page = view.html(a, b)
            self.assertIn("기존 v15", page)
            self.assertIn("Durante 후보", page)
            payload = page.split('id="data">')[1].split("</script>")[0]
            self.assertNotIn("<", payload)
            self.assertIn("A</script>", json.loads(payload)["transfer"]["ranking"]["timings"])
            self.assertEqual(page.count("</script>"), 2)
            with self.assertRaises(Invalid):
                view.html(a, a)
            with self.assertRaises(Invalid):
                view.html(a, dict(b, candidate="y"))
        self.assertEqual(view.LABELS.keys(), view.replay.AXES.keys())

    def test_dispatch_first_report_and_worker_grids(self):
        from . import trial_dispatch, trial_projection, trial_startup, worker_clock

        # Exercise both grids and both held-out choices with small registered
        # captures. Only replace the inputs to the viewer, never a file pin.
        frozen = view.replay.model.read_model()
        batches = dict(density=view.limits.DENSITY, arrays=view.limits.ARRAYS, affine=view.limits.AFFINE)
        runs, groups = [{}, {}], {}
        for key, batch in batches.items():
            for run, original in zip(runs, trial_projection.originals(batch), strict=True):
                run.update(original)
            groups[key] = trial_startup.measurements(
                batch, {k: study.score([run[k] for run in runs]) for k, study in batch.studies.items()})
        extra = view.limits.ARRANGEMENTS
        held = trial_projection.transfer(extra, view.phase_replay.WRITEBACK.candidate, frozen)
        with patch.object(trial_dispatch, "BATCHES", batches), patch.object(view.limits, "UNSEEN", extra), \
                patch.object(trial_projection, "paired_groups", return_value=(runs, groups)), \
                patch.object(trial_projection, "transfer", return_value=held) as transfer:
            page = view.dispatch_html()
            transfer.assert_called_once_with(extra, trial_dispatch.CLIENTS["plus"], frozen)
            groups["affine"]["deadlines"] = batches["arrays"].deadlines
            with self.assertRaisesRegex(Invalid, "deadline grid"):
                view.dispatch_html()
        self.assertNotIn("기존 v15", page)
        self.assertNotIn("후보", page)
        self.assertIn("Milan 원본", page)
        self.assertIn("워커 환산", page)
        data = json.loads(page.split('id="data">')[1].split("</script>")[0])
        self.assertTrue(data["dispatch"])
        self.assertEqual(data["candidate"], trial_dispatch.CLIENTS["plus"])
        choices = dict(worker_unseen=extra, worker_density=batches["density"],
                       worker_calibration=batches["arrays"], worker_calibration_long=batches["affine"])
        self.assertEqual(data["worker_limits"].keys(), choices.keys())
        for suite, batch in choices.items():
            self.assertEqual(data["worker_limits"][suite], list(batch.deadlines))
            self.assertEqual(data[suite].keys(), batch.studies.keys())

        density = groups["density"]
        for name, study in batches["density"].studies.items():
            pairs = data["worker_density"][name]["pairs"]
            self.assertEqual(pairs["builds"], [list(pair) for pair in view.replay.build_pairs(study)])
            self.assertEqual(pairs.keys(), {*view.replay.AXES[name], "builds"})
        for i, spec in enumerate(density["specs"]):
            name, label = spec["problem"], spec["label"]
            result = data["worker_density"][name]
            for cpu, run in enumerate(runs):
                row = next(r for r in run[name]["rows"] if r["arm"] == "plus" and r["case"] == label)
                work = view.replay.model.features(dict(row, arm="v15"))
                raw = view.replay.model.estimate_ns(work, frozen)
                clock = worker_clock.WORKER(raw, work, frozen)
                first, a, b = density["finishes"][name, label][cpu]
                self.assertEqual(result["timings"][label][cpu], [a + b, 2 * first, 2 * raw, 2 * clock])
            votes = [[[int(v == view.limits.votes.AC) for v in density["cells"][i, ms][f"cpu{cpu}"]]
                      for cpu in data["cpus"]] for ms in density["deadlines"]]
            self.assertEqual(result["votes"][label], votes)

    def test_rows_compare_both_clients_on_one_worker_clock(self):
        from . import trial_rows

        page = view.rows_html()
        self.assertIn("복사 추적 전", page)
        self.assertIn("복사 추적 후", page)
        self.assertNotIn("Milan 원본", page)
        data = json.loads(page.split('id="data">')[1].split("</script>")[0])
        self.assertTrue(data["rows"])
        self.assertNotIn("dispatch", data)
        self.assertNotIn("installed", data)
        base, plus = trial_rows.CLIENTS["base"], trial_rows.CLIENTS["plus"]
        self.assertEqual((data["control"], data["candidate"]), (base, plus))
        other = view.replay.model.NEW_CLIENT
        for control, candidate in ((base, other), (other, plus), (plus, base)):
            with self.subTest(control=control), self.assertRaises(Invalid):
                view.render(dict(rows=True, control=control, candidate=candidate))

        suites = {"worker_calibration", "worker_calibration_long", "worker_density", "worker_unseen"}
        self.assertEqual(data["worker_limits"].keys(), suites)
        panels = [panel for suite in suites for panel in data[suite].values()]
        self.assertEqual((len(panels), sum(len(p["timings"]) for p in panels)), (60, 1780))
        suite, label = "worker_calibration_long", "rust-trie/262144/wide"
        panel = data[suite]["prefixes"]
        # Half-nanoseconds, using the three native finishes at 2048 ms.
        cpu = data["cpus"].index(0)
        self.assertEqual(panel["timings"][label][cpu], [372_168_000, 369_620_000, 41_350_004, 62_184_496])
        votes = dict(zip(data["worker_limits"][suite], panel["votes"][label], strict=True))
        self.assertEqual(votes[64][cpu], [0, 0, 0])
        self.assertEqual(votes[128][cpu], [0, 1, 1])
        self.assertEqual(votes[128][data["cpus"].index(2)], [1, 1, 1])

    def test_rows_cli_selects_the_copy_comparison(self):
        with patch.object(view, "rows_html", return_value="page") as rows, \
                patch("sys.argv", ["trial_view", "--rows", "view.html"]), \
                patch("pathlib.Path.open", mock_open()) as output:
            view.main()
            rows.assert_called_once_with()
            output().write.assert_called_once_with("page")

    def test_installed_worker_uses_its_first_report_and_own_native_votes(self):
        from . import phase_summary, trial_installed, trial_package, trial_projection

        # Three small, disjoint registered batches exercise the installed path
        # without replaying the whole calibration corpus or needing a live server.
        frozen = view.replay.model.read_model()
        history = dict(arrays=view.limits.ARRAYS, lineage=view.limits.LINEAGE)
        sources = {k: trial_projection.transfer(b, next(iter(b.studies.values())).clients["plus"], frozen)
                   for k, b in history.items()}
        extra = view.limits.TRANSFERS
        specs = view.limits.registered(extra)
        native, measured, seen, first = [], {}, set(), {}
        for cpu in trial_installed.CPUS:
            native.append(view.limits.read(cpu, extra))
            data = trial_installed.read(cpu, extra.prefix)
            measured[cpu] = trial_installed.validated_work(data, cpu, seen, extra.prefix)
            for row in data["rows"]:
                first.setdefault((cpu, row["request_sha256"]), row["result"])
        cells = view.limits.vote_cells(native, specs, deadlines=extra.deadlines)
        finishes = view.trial_worker.finish_times(native, specs, max(extra.deadlines))
        with patch.object(phase_summary, "HISTORY", history), patch.object(view.limits, "UNSEEN", extra), \
                patch.object(trial_installed, "GROUPS", {k: (b,) for k, b in history.items()}), \
                patch.object(trial_projection, "history", return_value=sources), \
                patch.object(trial_package, "BATCH", extra), \
                patch.object(trial_package, "measurements", return_value=(native, measured, [])):
            page = view.installed_html()
        self.assertIn("Aonohako #342", page)
        self.assertIn("v15 설치본", page)
        self.assertNotIn("Dispatch", page)
        self.assertNotIn("후보", page)
        data = json.loads(page.split('id="data">')[1].split("</script>")[0])
        self.assertTrue(data["installed"])
        self.assertNotIn("dispatch", data)
        self.assertNotIn("worker_density", data)
        self.assertEqual(data["candidate"], view.replay.model.NEW_CLIENT)
        choices = dict(worker_unseen=extra, worker_calibration=history["arrays"],
                       worker_calibration_long=history["lineage"])
        self.assertEqual(data["worker_limits"], {k: list(b.deadlines) for k, b in choices.items()})
        for suite, batch in choices.items():
            self.assertEqual(data[suite].keys(), batch.studies.keys())
            for name in batch.studies:
                self.assertEqual(data[suite][name]["pairs"].keys(), {*view.replay.AXES[name], "builds"})
        for i, spec in enumerate(specs):
            name, label = spec["problem"], spec["label"]
            panel = data["worker_unseen"][name]
            for j, cpu in enumerate(trial_installed.CPUS):
                answer = view.replay.model._simulate(first[cpu, spec["packet"]], frozen, None)
                initial, a, b = finishes[name, label][j]
                self.assertEqual(panel["timings"][label][j], [a + b, 2 * initial, 2 * answer["estimated_cpu_ns"],
                                                              2 * answer["worker_projection"]["estimated_cpu_ns"]])
                expected = [[int(v == view.limits.votes.AC) for v in cells[i, ms][f"cpu{cpu}"]]
                            for ms in extra.deadlines]
                self.assertEqual([vote[j] for vote in panel["votes"][label]], expected)
        with patch.object(phase_summary, "HISTORY", history), \
                patch.object(trial_package, "viewer_groups", return_value=dict(sources, density={}, unseen={})), \
                self.assertRaisesRegex(Invalid, "projection batches"):
            view.installed_html()

    def test_sparse_view_keeps_new_and_previous_problems_separate(self):
        from . import phase_summary, trial_installed, trial_projection, trial_sparse, trial_v15r1, worker_clock

        with patch.object(phase_summary, "HISTORY", {}), patch.object(trial_installed, "GROUPS", {}), \
                patch.object(trial_projection, "history", return_value={}), \
                patch.object(trial_sparse, "fit", side_effect=AssertionError("unexpected fit")):
            page = view.sparse_html()
        self.assertIn("기존 환산식", page)
        self.assertIn("후보 환산식", page)
        self.assertIn("사전 등록 검증", page)
        self.assertIn("실제 채점에는 쓰지 않습니다", page)
        data = json.loads(page.split('id="data">')[1].split("</script>")[0])
        self.assertTrue(data["installed"] and data["sparse"])
        self.assertEqual(data["candidate"], view.replay.model.R1_CLIENT)
        self.assertEqual(set(data["worker_limits"]), {"worker_unseen", "worker_prospective"})
        self.assertEqual(data["worker_unseen"].keys(), view.replay.UNSEEN.keys())
        self.assertEqual(data["worker_prospective"].keys(), view.replay.PROSPECTIVE.keys())
        frozen = view.replay.model.read_model()
        for cpu, core in ((0, 0), (2, 1)):
            archive = trial_v15r1.read("prospective", cpu)
            first = trial_v15r1.checked(archive, "prospective", cpu, set())[:72]
            for row in first:
                panel = data["worker_prospective"][row["problem"]]
                work = view.replay.model.features(row)
                raw = view.replay.model.estimate_ns(work, frozen)
                self.assertEqual(panel["timings"][row["label"]][core][2:],
                                 [2 * clock(raw, work, frozen) for clock in (worker_clock.WORKER, trial_sparse.SPARSE)])
                self.assertEqual(len(panel["votes"][row["label"]]), 8)
        with self.assertRaisesRegex(Invalid, "installation"):
            view.render(dict(installed=True, sparse=True, candidate=view.replay.model.NEW_CLIENT))

    def test_v15r1_selects_the_revised_worker_and_labels_both_vote_sources(self):
        from . import phase_summary, trial_v15r1

        # The projection itself uses the same installed-report path as v15.
        # Only the archive reader, pinned client and native sources change.
        with patch.object(trial_v15r1, "viewer_groups") as groups, \
                patch.object(view, "projection_html", return_value="page") as project, \
                patch("sys.argv", ["trial_view", "--v15r1", "view.html"]), \
                patch("pathlib.Path.open", mock_open()) as output:
            view.main()
            groups.assert_called_once_with()
            project.assert_called_once_with(groups.return_value, phase_summary.HISTORY,
                                            view.replay.model.R1_CLIENT, "installed")
            output().write.assert_called_once_with("page")
        page = view.render(dict(installed=True, candidate=view.replay.model.R1_CLIENT))
        self.assertIn("v15r1 설치본", page)
        self.assertIn("첫 계측값 하나", page)
        self.assertIn("실제 채점에는 쓰지 않습니다", page)
        self.assertIn("이전 워커의 네이티브 CPU 시간과 판정", page)
        self.assertIn("같은 v15r1 워커", page)
        self.assertNotIn("v15 설치본", page)
        self.assertNotIn("Aonohako #342", page)
        with self.assertRaisesRegex(Invalid, "installed client"):
            view.render(dict(installed=True, candidate=view.replay.model.R1_HOST_CLIENT))

    def test_arithmetic_study_and_worker_coverage(self):
        def study(name, **fields):
            return dict(candidate=view.replay.trial.ARITHMETIC, panels={name: panel()}, **fields)

        direct = study("fractions")
        worker = study("fractions")
        a, b = study("ranking"), study("relay")
        a["panels"]["range_min"] = panel()
        small = study("ranking")
        with patch.multiple(view.replay, STUDIES=b["panels"], TRANSFER=a["panels"], ARITHMETIC=direct["panels"],
                            AXES={k: ("methods", "sizes") for k in ("fractions", "ranking", "relay", "range_min")}), \
                patch.object(view.limits, "registered", side_effect=lambda batch: [
                    dict(problem="ranking" if batch is view.limits.TRANSFER else "fractions")]):
            page = view.html(a, b, worker=small, arithmetic=direct, worker_arithmetic=worker)
            data = json.loads(page.split('id="data">')[1].split("</script>")[0])
            self.assertEqual(data["candidate"], view.replay.trial.ARITHMETIC)
            self.assertEqual(data["worker"].keys(), {"ranking"})
            self.assertEqual(data["arithmetic"].keys(), data["worker_arithmetic"].keys())
            with self.assertRaisesRegex(Invalid, "incomplete worker"):
                view.html(a, b, worker=a)
            with self.assertRaisesRegex(Invalid, "incomplete worker"):
                view.html(a, b, worker_arithmetic=worker)
            with self.assertRaisesRegex(Invalid, "incomplete arithmetic"):
                view.html(a, b, arithmetic=dict(direct, candidate=view.replay.trial.PHASE))
            with self.assertRaisesRegex(Invalid, "different client"):
                view.html(a, b, arithmetic=direct, worker_arithmetic=dict(worker, candidate=view.replay.trial.PHASE))

    def test_long_grid_and_stream_studies_share_the_feedback_client(self):
        def study(*names):
            return dict(candidate=view.replay.trial.FEEDBACK, panels={k: panel() for k in names})

        a, b = study("ranking"), study("relay")
        seq = study(*view.replay.SEQUENCES)
        long = study(*view.replay.SUSTAINED)
        rank = study(*view.replay.THRESHOLDS)
        axes = {name: ("methods", "sizes") for group in (a, b, seq, long, rank) for name in group["panels"]}
        with patch.multiple(view.replay, STUDIES=b["panels"], TRANSFER=a["panels"], AXES=axes), \
                patch.object(view.limits, "registered", side_effect=lambda batch: [
                    dict(problem=k) for k in batch.studies]):
            page = view.html(a, b, sequences=seq, sustained=long, worker_sequences=seq, worker_sustained=long,
                             thresholds=rank, worker_thresholds=rank)
            payload = json.loads(page.split('id="data">')[1].split("</script>")[0])
            self.assertEqual(payload["limits"], [2, 4, 8, 16, 32, 64, 128, 256])
            self.assertIn("thresholds", payload["worker_thresholds"])
            for key in ("worker_sustained", "worker_complexity", "worker_thresholds"):
                self.assertEqual(payload["worker_limits"][key], [16, 32, 64, 128, 256, 512, 1024, 2048])
            self.assertEqual(payload["worker_sequences"].keys(), seq["panels"].keys())
            self.assertEqual(payload["worker_sustained"].keys(), long["panels"].keys())
            with self.assertRaisesRegex(Invalid, "incomplete sustained"):
                view.html(a, b, sustained=dict(long, candidate=view.replay.trial.ARITHMETIC))
            with self.assertRaisesRegex(Invalid, "incomplete sequences"):
                view.html(a, b, sequences=long)
            with self.assertRaisesRegex(Invalid, "incomplete worker"):
                view.html(a, b, sustained=long, worker_sustained=study("paths"))
        with self.assertRaisesRegex(Invalid, "different clients"):
            view.phase_studies(arithmetic=True, feedback=True)

    def test_transfers_use_the_same_candidate_and_short_limits(self):
        def study(*names):
            return dict(candidate=view.replay.trial.TRAFFIC, panels={name: panel() for name in names})

        a, b, extra = study("ranking"), study("relay"), study(*view.replay.TRANSFERS)
        axes = {k: ("methods", "sizes") for k in ("ranking", "relay", *extra["panels"])}
        specs = [dict(problem=name) for name in extra["panels"]]
        with patch.multiple(view.replay, STUDIES=b["panels"], TRANSFER=a["panels"], AXES=axes), \
                patch.object(view.limits, "registered", return_value=specs):
            page = view.html(a, b, transfers=extra, worker_transfers=extra)
            payload = json.loads(page.split('id="data">')[1].split("</script>")[0])
            self.assertNotIn("worker_transfers", payload["worker_limits"])
            self.assertEqual(payload["worker_transfers"].keys(), view.replay.TRANSFERS.keys())
            with self.assertRaisesRegex(Invalid, "incomplete transfers"):
                view.html(a, b, transfers=dict(extra, candidate=view.replay.trial.ROTATION))
            with self.assertRaisesRegex(Invalid, "different client"):
                view.html(a, b, transfers=extra, worker_transfers=dict(extra, candidate=view.replay.trial.ROTATION))
        with self.assertRaisesRegex(Invalid, "different clients"):
            view.phase_studies(traffic=True, rotation=True)

    def test_arrays_use_the_same_candidate_and_short_limits(self):
        def study(*names):
            return dict(candidate=view.replay.trial.FOOTPRINT, panels={name: panel() for name in names})

        a, b, extra = study("ranking"), study("relay"), study(*view.replay.ARRAYS)
        axes = {k: ("methods", "sizes") for k in ("ranking", "relay", *extra["panels"])}
        specs = [dict(problem=name) for name in extra["panels"]]
        with patch.multiple(view.replay, STUDIES=b["panels"], TRANSFER=a["panels"], AXES=axes), \
                patch.object(view.limits, "registered", return_value=specs):
            page = view.html(a, b, arrays=extra, worker_arrays=extra)
            payload = json.loads(page.split('id="data">')[1].split("</script>")[0])
            self.assertNotIn("worker_arrays", payload["worker_limits"])
            self.assertEqual(payload["worker_arrays"].keys(), view.replay.ARRAYS.keys())
            with self.assertRaisesRegex(Invalid, "incomplete arrays"):
                view.html(a, b, arrays=dict(extra, candidate=view.replay.trial.TRAFFIC))
            with self.assertRaisesRegex(Invalid, "different client"):
                view.html(a, b, arrays=extra, worker_arrays=dict(extra, candidate=view.replay.trial.TRAFFIC))
        with self.assertRaisesRegex(Invalid, "different clients"):
            view.phase_studies(footprint=True, traffic=True)

    def test_records_use_the_same_candidate_and_long_limits(self):
        def study(*names):
            return dict(candidate=view.replay.trial.OVERLAP, panels={name: panel() for name in names})

        a, b, extra = study("ranking"), study("relay"), study(*view.replay.RECORDS)
        axes = {k: ("methods", "sizes") for k in ("ranking", "relay", *extra["panels"])}
        specs = [dict(problem=name) for name in extra["panels"]]
        with patch.multiple(view.replay, STUDIES=b["panels"], TRANSFER=a["panels"], AXES=axes), \
                patch.object(view.limits, "registered", return_value=specs):
            page = view.html(a, b, records=extra, worker_records=extra)
            payload = json.loads(page.split('id="data">')[1].split("</script>")[0])
            self.assertEqual(payload["worker_limits"]["worker_records"], list(view.limits.RECORDS.deadlines))
            self.assertEqual(payload["worker_records"].keys(), view.replay.RECORDS.keys())
            with self.assertRaisesRegex(Invalid, "incomplete records"):
                view.html(a, b, records=dict(extra, candidate=view.replay.trial.FOOTPRINT))
            with self.assertRaisesRegex(Invalid, "different client"):
                view.html(a, b, records=extra, worker_records=dict(extra, candidate=view.replay.trial.FOOTPRINT))
        with self.assertRaisesRegex(Invalid, "different clients"):
            view.phase_studies(overlap=True, footprint=True)

    def test_routes_use_the_same_candidate_and_long_limits(self):
        def study(*names):
            return dict(candidate=view.replay.trial.DEPTH, panels={name: panel() for name in names})

        a, b, extra = study("ranking"), study("relay"), study(*view.replay.ROUTES)
        axes = {k: ("methods", "sizes") for k in ("ranking", "relay", *extra["panels"])}
        specs = [dict(problem=name) for name in extra["panels"]]
        with patch.multiple(view.replay, STUDIES=b["panels"], TRANSFER=a["panels"], AXES=axes), \
                patch.object(view.limits, "registered", return_value=specs):
            page = view.html(a, b, routes=extra, worker_routes=extra)
            payload = json.loads(page.split('id="data">')[1].split("</script>")[0])
            self.assertEqual(payload["worker_limits"]["worker_routes"], list(view.limits.ROUTES.deadlines))
            self.assertEqual(payload["worker_routes"].keys(), view.replay.ROUTES.keys())
            with self.assertRaisesRegex(Invalid, "incomplete routes"):
                view.html(a, b, routes=dict(extra, candidate=view.replay.trial.OVERLAP))
            with self.assertRaisesRegex(Invalid, "different client"):
                view.html(a, b, routes=extra, worker_routes=dict(extra, candidate=view.replay.trial.OVERLAP))
        with self.assertRaisesRegex(Invalid, "different clients"):
            view.phase_studies(depth=True, overlap=True)

    def test_cursors_keep_query_votes_and_allow_replayed_routes(self):
        def study(*names):
            return dict(candidate=view.replay.trial.CURSORS, panels={k: panel() for k in names})

        a, b = study("ranking"), study("relay")
        routes, queries = study(*view.replay.ROUTES), study(*view.replay.QUERIES)
        axes = dict(view.replay.AXES, ranking=("methods", "sizes"), relay=("methods", "sizes"))
        for suite in (routes, queries):
            for key, entry in suite["panels"].items():
                for arm in entry["arms"].values():
                    arm[axes[key][1]] = dict(pairs=[("A</script>", "C")])
        worker = deepcopy(queries)
        votes = [[[1, 1, 1], [0, 0, 0]] for _ in range(8)]
        for entry in worker["panels"].values():
            entry["votes"] = {k: votes for k in entry["arms"]["plus"]["timings"]}
        specs = [dict(problem=name) for name in queries["panels"]]
        with patch.multiple(view.replay, STUDIES=b["panels"], TRANSFER=a["panels"], AXES=axes), \
                patch.object(view.limits, "registered", return_value=specs):
            page = view.html(a, b, routes=routes, queries=queries, worker_queries=worker)
            payload = json.loads(page.split('id="data">')[1].split("</script>")[0])
            self.assertEqual(payload["worker_limits"]["worker_queries"], [16, 32, 64, 128, 256, 512, 1024, 2048])
            self.assertEqual(payload["worker_queries"].keys(), {"ledger", "tallies"})
            self.assertEqual(payload["worker_queries"]["ledger"]["votes"]["B"], votes)
            self.assertIn("mixes", payload["queries"]["tallies"]["pairs"])
            self.assertNotIn("votes", payload["queries"]["ledger"])
            self.assertIn("worker_queries:", page)
            with self.assertRaisesRegex(Invalid, "incomplete queries"):
                view.html(a, b, queries=dict(queries, candidate=view.replay.trial.DEPTH))
            with self.assertRaisesRegex(Invalid, "different client"):
                view.html(a, b, queries=queries, worker_queries=dict(worker, candidate=view.replay.trial.DEPTH))
            with self.assertRaisesRegex(Invalid, "incomplete worker"):
                view.html(a, b, queries=queries, worker_queries=study("ledger"))
        with self.assertRaisesRegex(Invalid, "different clients"):
            view.phase_studies(cursors=True, depth=True)

    def test_each_client_uses_its_own_registered_campaign(self):
        from . import phase_summary

        with patch.object(phase_summary, "studies", return_value=({"development": {}}, {})) as selected:
            for name, campaign in view.CAMPAIGNS.items():
                selected.reset_mock()
                studies = view.phase_studies(**{name: True})
                selected.assert_called_once_with(campaign)
                for key in ("density", "worker_density"):
                    if campaign is view.phase_replay.WRITEBACK:
                        self.assertEqual(studies[key]["panels"].keys(), view.replay.DENSITY.keys())
                    else:
                        self.assertNotIn(key, studies)
            self.assertTrue(view.covers(view.limits.ARRANGEMENTS, view.replay.trial.WRITEBACK))
            self.assertTrue(view.covers(view.limits.DENSITY, view.replay.trial.WRITEBACK))
            self.assertFalse(view.covers(view.limits.DENSITY, view.replay.trial.BRANCHES))
            self.assertFalse(view.covers(view.limits.ARRANGEMENTS, view.replay.trial.BRANCHES))
            for batch in (view.limits.GRIDS, view.limits.CHALLENGES):
                self.assertTrue(view.covers(batch, view.replay.trial.WRITEBACK))
            self.assertTrue(view.covers(view.limits.CHALLENGES, view.replay.trial.BRANCHES))
            self.assertFalse(view.covers(view.limits.CHALLENGES, view.replay.trial.ADDRESS))
            self.assertTrue(view.covers(view.limits.GRIDS, view.replay.trial.BRANCHES))
            self.assertFalse(view.covers(view.limits.GRIDS, view.replay.trial.ADDRESS))
            self.assertTrue(view.covers(view.limits.STRUCTURES, view.replay.trial.BRANCHES))
            self.assertTrue(view.covers(view.limits.STRUCTURES, view.replay.trial.ADDRESS))
            self.assertFalse(view.covers(view.limits.STRUCTURES, view.replay.trial.LAYOUT))
            self.assertTrue(view.covers(view.limits.SCANS, view.replay.trial.ADDRESS))
            self.assertTrue(view.covers(view.limits.SCANS, view.replay.trial.LAYOUT))
            self.assertFalse(view.covers(view.limits.SCANS, view.replay.trial.TRAVERSAL))
            for batch in (view.limits.SEARCHES, view.limits.WORKLOADS):
                self.assertTrue(view.covers(batch, view.replay.trial.LAYOUT))
                self.assertTrue(view.covers(batch, view.replay.trial.TRAVERSAL))
                self.assertFalse(view.covers(batch, view.replay.trial.RECURRENCE))
            self.assertTrue(view.covers(view.limits.STRINGS, view.replay.trial.TRAVERSAL))
            self.assertTrue(view.covers(view.limits.STRINGS, view.replay.trial.RECURRENCE))
            self.assertTrue(view.covers(view.limits.LINEAGE, view.replay.trial.RECURRENCE))
            self.assertFalse(view.covers(view.limits.STRINGS, view.replay.trial.RESIDENT))
            self.assertTrue(view.covers(view.limits.LINEAGE, view.replay.trial.RESIDENT))
            self.assertTrue(view.covers(view.limits.QUERIES, view.replay.trial.RESIDENT))
            self.assertFalse(view.covers(view.limits.LINEAGE, view.replay.trial.CURSORS))
            with self.assertRaisesRegex(Invalid, "unknown campaign"):
                view.phase_studies(unknown=True)

    def test_long_integer_recurrence_requires_one_rotation_client(self):
        def study(name):
            return dict(candidate=view.replay.trial.ROTATION, panels={name: panel()})

        a, b, long = study("ranking"), study("relay"), study("affine")
        axes = {k: ("methods", "sizes") for k in ("ranking", "relay", "affine")}
        with patch.multiple(view.replay, STUDIES=b["panels"], TRANSFER=a["panels"], AXES=axes), \
                patch.object(view.limits, "registered", return_value=[dict(problem="affine")]):
            page = view.html(a, b, affine=long, worker_affine=long)
            payload = json.loads(page.split('id="data">')[1].split("</script>")[0])
            self.assertEqual(payload["worker_limits"]["worker_affine"], [16, 32, 64, 128, 256, 512, 1024, 2048])
            self.assertEqual(payload["worker_affine"].keys(), payload["affine"].keys())
            with self.assertRaisesRegex(Invalid, "incomplete affine"):
                view.html(a, b, affine=dict(long, candidate=view.replay.trial.FEEDBACK))
            with self.assertRaisesRegex(Invalid, "different client"):
                view.html(a, b, affine=long, worker_affine=dict(long, candidate=view.replay.trial.FEEDBACK))
        with self.assertRaisesRegex(Invalid, "different clients"):
            view.phase_studies(feedback=True, rotation=True)

    def test_worker_votes_preserve_limits_and_cores(self):
        data = panel()
        labels = data["arms"]["base"]["timings"]
        rows = [[[0, 1, 1], [1, 0, 1]] for _ in view.limits.limits.LIMITS]
        data["votes"] = {k: deepcopy(rows) for k in labels}
        with patch.object(view.replay, "AXES", {"ranking": ("methods", "sizes")}):
            compact = view.compact({"ranking": data})["ranking"]
            self.assertEqual(compact["votes"]["B"], rows)
            for target in ([], rows[:-1], [pair[:1] for pair in rows],
                           [[[1, 1, 2], [0, 1, 0]]] * len(rows),
                           [[[True, 1, 1], [1, 1, 0]]] * len(rows)):
                data["votes"]["B"] = target
                with self.assertRaises(Invalid):
                    view.compact({"ranking": data})
            del data["votes"]["B"]
            with self.assertRaisesRegex(Invalid, "unmatched worker"):
                view.compact({"ranking": data})
