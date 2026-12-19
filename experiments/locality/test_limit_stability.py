"""Exercise deadline repeatability with synthetic work and no guest execution."""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import limit_stability as study
from experiments.locality.contest import AC, TLE, WA
from experiments.locality.test_working_set import synthetic_run


def observation(spec, run):
    sample = dict(synthetic_run(spec), cpu_ns=run + 1, wall_ns=run + 10, instructions=1_000_000)
    return study.revision.compact(spec, sample)


def archive(specs, *, additional=False, instructions=None):
    captures = []
    for i in range(study.RUNS):
        rows = [observation(spec, i) for spec in specs]
        if instructions is not None:
            rows[0]["instructions"] = instructions[i]
        host = dict(model="cpu", kernel="kernel", cpu=1, timeout=900)
        captures.append(dict(meta=study.contract(i < study.FIXED, additional=additional), host=host, observations=rows,
                             observations_sha256=study.model.fingerprint(rows)))
    with mock.patch.object(study.revision, "read", side_effect=captures):
        return study.pack(range(study.RUNS))


class Registered(TestCase):
    def test_original_deadlines(self):
        self.check_registration(
            study.ARCHIVE, additional=False,
            digest="7b8e724969b604680c51c55d00f4de13513ee15be0e1900433093ac29a676ee8",
            host_digest="da61ff8cadff7fe754ce4374584420cc3f887254592819758b2a3e68d383ade2",
            inputs=66, identical=56, max_ns=47_085, requests=162, limits=136, split=1,
            timeouts=31, missed=0, early=0)

    def test_later_deadlines(self):
        self.check_registration(
            study.EXTRA_ARCHIVE, additional=True,
            digest="65a6411bcb5952f77cd32e58b51fb33441e50608b17eb21c6ad9489e19341c7b",
            host_digest="b4be91800c7d80aebb4bd2dc8f0c0e6777282e8173a1f04065cd71111189b7a7",
            inputs=165, identical=150, max_ns=1_132_128, requests=392, limits=392, split=11,
            timeouts=168, missed=0, early=0)

    def check_registration(self, path, *, additional, digest, host_digest, inputs, identical, max_ns,
                           requests, limits, split, timeouts, missed, early):
        data = study.revision.read(path)
        host = study.revision.read(path.with_name("host-" + path.name))
        self.assertEqual(study.model.fingerprint(data), digest)
        self.assertEqual(study.model.fingerprint(host), host_digest)
        matches = study.compare_builds(data["captures"][0], host, additional=additional)
        self.assertEqual(matches, inputs)
        result = study.score(data, additional=additional)
        for key, runs, same, spread in (("fixed", 2, inputs, 0), ("all", 5, identical, max_ns)):
            group = result[key]
            self.assertEqual((group["n"], group["runs"]), (inputs, runs))
            self.assertEqual(group["crossings"], [])
            self.assertEqual((group["same_work"], group["same_estimate"], group["max_ns"]), (same, same, spread))
            for kind, n in (("requests", requests), ("distinct_cpu_limits", limits)):
                votes = group[kind]
                self.assertEqual((votes["n"], votes["split"], votes["flips"]), (n, split, 0))
                expected = dict(n=n, native_timeouts=timeouts, false_pass=missed, false_timeout=early)
                self.assertEqual(votes["per_run"], [expected] * runs)


class Deadlines(TestCase):
    def test_equality_flips_and_split_oracle_variants(self):
        # The first two requests share 1 ms. At 2 ms just one variant has
        # a contrary trial, excluding the entire CPU limit from that view.
        def cell(ms, mode, votes):
            return dict(cell=f"{ms}-{mode}", mode=mode, limit_ms=ms,
                        oracle_sha256="bad" if mode == "wrong" else "good",
                        trials=[dict(status=s) for s in votes])

        spec = dict(case="x", panel=study.transfer_limits.DC, binary_sha256="elf", input_sha256="input",
                    expected_sha256="good", limits=[cell(1, "correct", [AC] * 6), cell(1, "wrong", [WA] * 6),
                                                   cell(2, "correct", [TLE] * 6), cell(2, "wrong", [TLE, WA] * 3)])
        estimates = [1_000_000, 1_000_000, 1_000_001, 2_000_001, 1_000_000]
        data = archive([spec], instructions=estimates)

        def times(rows, prices):
            return {key: [r["instructions"] for r in rows] for key in prices}

        with mock.patch.object(study, "references", return_value=[spec]), \
                mock.patch.object(study.contest.validation, "times", side_effect=times):
            result = study.score(data)
            runs = study.validate(data)
            cells = [study.decisions(run, study.model.read_model()) for run in runs]
            kept = study.compare(runs, cells, keep_limits=True)
        fixed, all_runs = result["fixed"], result["all"]
        self.assertEqual(kept.pop("unanimous_predictions"), [
            dict(case="x", limit_ms=1, native_timeout=False, estimates_ns=estimates)])
        self.assertEqual(kept, all_runs)
        self.assertEqual((fixed["same_work"], fixed["same_estimate"], fixed["requests"]["flips"]), (1, 1, 0))
        self.assertEqual((all_runs["same_work"], all_runs["same_estimate"], all_runs["max_ns"]), (0, 0, 1_000_001))
        requests, limits = all_runs["requests"], all_runs["distinct_cpu_limits"]
        self.assertEqual((requests["n"], requests["split"], requests["flips"]), (3, 1, 3))
        self.assertEqual((limits["n"], limits["split"], limits["flips"]), (1, 1, 1))
        self.assertEqual(all_runs["crossings"], [
            dict(case="x", limit_ms=1, native_timeout=False, estimates_ns=estimates)])
        self.assertEqual([r["false_pass"] for r in requests["per_run"]], [1, 1, 1, 0, 1])
        self.assertEqual([r["false_timeout"] for r in requests["per_run"]], [0, 0, 2, 2, 0])
        self.assertEqual([r["false_timeout"] for r in limits["per_run"]], [0, 0, 1, 1, 0])

    def test_real_receipts_with_identical_synthetic_work(self):
        data = archive(study.references())
        result = study.score(data)
        for label, repeats in (("fixed", 2), ("all", 5)):
            group = result[label]
            self.assertEqual((group["n"], group["same_work"], group["same_estimate"], group["max_ns"]),
                             (66, 66, 66, 0))
            for key, n in (("requests", 162), ("distinct_cpu_limits", 136)):
                self.assertEqual((group[key]["n"], group[key]["flips"]), (n, 0))
                self.assertEqual([r["n"] for r in group[key]["per_run"]], [n] * repeats)

        # A zero-length REP still records an entry, which carries no price.
        last = data["captures"][-1]
        last["observations"][0]["movs_entries"] += 1
        last["observations_sha256"] = study.model.fingerprint(last["observations"])
        data["captures_sha256"] = study.model.fingerprint(data["captures"])
        group = study.score(data)["all"]
        self.assertEqual((group["same_work"], group["same_estimate"]), (65, 66))


class Installation(TestCase):
    def test_actual_layout_affinity_and_full_installation(self):
        args = SimpleNamespace(cpu=4, timeout=900, drrun=Path("root/bin64/drrun"))
        clients = dict(v14=Path("old.so"), v15=Path("current.so"))
        files = dict(drrun=args.drrun, core=Path("root/lib64/release/libdynamorio.so"),
                     client=clients["v15"], v14=clients["v14"])
        engine = {k: study.benchmark.sha(bytes(path)) for k, path in files.items()}
        host = {"cpu": {"model name": "cpu"}, "kernel": "kernel"}
        proc = {"personality": "00040000", "randomize_va_space": "2"}
        with (mock.patch.object(study.revision, "engine", return_value=engine),
              mock.patch.object(study, "contract", side_effect=lambda fixed, **kw: fixed),
              mock.patch.object(study.benchmark.overhead, "host_identity", return_value=host),
              mock.patch.object(study.os, "sched_getaffinity", return_value={4}) as affinity,
              mock.patch.object(Path, "read_bytes", lambda path: bytes(path)),
              mock.patch.object(Path, "read_text", lambda path: proc[path.name])):
            self.assertIs(study.installation(args, clients)[0], True)
            proc["personality"] = "0"
            self.assertIs(study.installation(args, clients)[0], False)
            for key in files:
                with self.subTest(key=key), mock.patch.dict(engine, {key: "changed"}), self.assertRaises(ValueError):
                    study.installation(args, clients)
            with mock.patch.dict(proc, randomize_va_space="0"), self.assertRaisesRegex(ValueError, "ASLR"):
                study.installation(args, clients)
            affinity.return_value = {4, 5}
            with self.assertRaisesRegex(ValueError, "affinity"):
                study.installation(args, clients)


class Additional(TestCase):
    def test_combined_deadlines_reject_reused_pairs_requests_and_votes(self):
        first, later = study.references(), study.references(additional=True)
        all_rows = first + later
        study.check_registrations(all_rows, 231, 566)
        source = first[0]
        other = next(r for r in later if "native_sha256" in r["limits"][0]["trials"][0])
        request, cell = source["limits"][0], other["limits"][0]
        # A native receipt is identified by its digest, including across
        # archives which use different keys for it.
        for target, changes in (
            (other, {k: source[k] for k in ("binary_sha256", "input_sha256")}),
            (cell, {"request_sha256": request["request_sha256"]}),
            (cell["trials"][0], {"native_sha256": request["trials"][0]["trial_sha256"]}),
            (cell, {"trials": cell["trials"][:-1]}),
        ):
            with mock.patch.dict(target, changes), self.assertRaisesRegex(ValueError, "registrations"):
                study.check_registrations(all_rows, 231, 566)

    def test_all_additional_reference_batches_are_pinned_and_ordered(self):
        batches = {}
        with ExitStack() as stack:
            for panel, n, count in zip(study.EXTRA_PANELS, (54, 32, 43, 36), (70, 109, 99, 125), strict=True):
                name = next(iter(panel.PINS))
                batch = [dict(panel=name, binary_sha256=name, input_sha256=str(i), limits=[]) for i in range(n)]
                field = "trial_sha256" if panel is study.deadline_holdout else "native_sha256"
                for i in range(count):
                    key = f"{name}/{i}"
                    trials = [{field: f"{key}/{j}"} for j in range(6)]
                    batch[i % n]["limits"].append(dict(request_sha256=key, trials=trials))
                batches[panel.ARCHIVE] = {"reference": batch}
                stack.enter_context(mock.patch.object(panel, "REFERENCE", study.model.fingerprint(batch)))
                stack.enter_context(mock.patch.object(panel, "inputs", side_effect=lambda rows, args: iter(rows)))
            stack.enter_context(mock.patch.object(study.revision, "read", side_effect=batches.__getitem__))
            rows = study.references(additional=True)
            self.assertEqual(len(rows), 165)
            args = SimpleNamespace(aonohako=Path("A"), libdir=Path("lib"))
            self.assertEqual(list(study.additional_inputs(rows, args)), rows)
            self.assertEqual(args.sources, args.aonohako)
            rows[-1]["limits"].pop()
            with self.assertRaisesRegex(ValueError, "receipts"):
                study.references(additional=True)

    def test_original_and_additional_captures_cannot_mix(self):
        specs = [dict(case="x", binary_sha256="elf", input_sha256="input")]
        original, additional = archive(specs), archive(specs, additional=True)
        meta = additional["captures"][0]["meta"]
        self.assertEqual(meta["panels"], ["deadline_holdout", "margin_holdout", "worker_holdout",
                                          "envelope_holdout"])
        self.assertEqual(meta["reference_sha256"], [panel.REFERENCE for panel in study.EXTRA_PANELS])
        self.assertIs(meta["clock"], True)
        mixed = deepcopy(additional)
        mixed["captures"][-1] = original["captures"][-1]
        mixed["captures_sha256"] = study.model.fingerprint(mixed["captures"])
        with (mock.patch.object(study, "references", return_value=specs),
              mock.patch.object(study.validation, "times") as price):
            for data, mode in ((original, True), (additional, False), (mixed, True)):
                with self.assertRaisesRegex(ValueError, "contract"):
                    study.score(data, additional=mode)
            price.assert_not_called()

    def test_wrong_answer_at_equality_and_split_vote(self):
        limits = [dict(cell="equal", limit_ms=1, trials=[dict(status=WA)] * 6),
                  dict(cell="split", limit_ms=2, trials=[dict(status=TLE), dict(status=WA)] * 3)]
        spec = dict(case="test", panel=study.worker_holdout.VERDICTS, binary_sha256="elf", input_sha256="input",
                    expected_sha256="answer", oracle_sha256="oracle", limits=limits)
        ns = [1_000_000, 1_000_000, 1_000_001, 2_000_001, 1_000_000]
        data = archive([spec], additional=True, instructions=ns)
        frozen = study.model.read_model()

        def ordinary(rows, prices):
            self.assertEqual(prices, {"ordinary": frozen})
            return {"ordinary": [r["instructions"] for r in rows]}

        with (mock.patch.object(study, "references", return_value=[spec]),
              mock.patch.object(study.validation, "times", side_effect=ordinary) as price):
            result = study.score(data, additional=True)
        self.assertEqual(price.call_count, study.RUNS)
        self.assertEqual((result["fixed"]["same_estimate"], result["all"]["same_estimate"]), (1, 0))
        for key in ("requests", "distinct_cpu_limits"):
            fixed, combined = result["fixed"][key], result["all"][key]
            self.assertEqual((fixed["n"], fixed["split"], fixed["flips"]), (1, 1, 0))
            self.assertEqual((combined["n"], combined["split"], combined["flips"]), (1, 1, 1))
            self.assertEqual([r["false_timeout"] for r in combined["per_run"]], [0, 0, 1, 1, 0])

    def test_registered_requests_take_the_place_of_all_source_directories(self):
        common = ["test", "--packets", "registered.gz", "--client", "client",
                  "--v14", "old", "--drrun", "drrun", "--archive", "new.gz"]
        for extra in (["--capture"], ["--additional", "--capture-host"]):
            with (mock.patch("sys.argv", common + extra), mock.patch.object(Path, "exists", return_value=False),
                  mock.patch.object(study.tempfile, "TemporaryDirectory"), mock.patch.object(study, "capture") as capture,
                  mock.patch.object(study.revision, "write")):
                study.main()
                args = capture.call_args.args[0]
                self.assertEqual(args.packets, Path("registered.gz"))
                self.assertIsNone(args.aonohako)
        for extra in ([], ["--capture", "--aonohako", "sources"], ["--capture-host", "--shared", "archive"]):
            with mock.patch("sys.argv", common + extra), mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                study.main()

    def test_cli_routes_the_new_inputs_and_replay_archive_separately(self):
        argv = ["test", "--additional", "--capture", "--aonohako", "A", "--libdir", "lib", "--client", "client",
                "--v14", "old", "--drrun", "drrun", "--archive", "new.gz"]
        with (mock.patch("sys.argv", argv), mock.patch.object(Path, "exists", return_value=False),
              mock.patch.object(study.tempfile, "TemporaryDirectory"), mock.patch.object(study, "capture") as capture,
              mock.patch.object(study.revision, "write") as write):
            study.main()
            args = capture.call_args.args[0]
            self.assertEqual((args.additional, args.aonohako, args.libdir), (True, Path("A"), Path("lib")))
            write.assert_called_once_with(Path("new.gz"), capture.return_value)
        for extra, path in ((False, study.ARCHIVE), (True, study.EXTRA_ARCHIVE)):
            with (mock.patch("sys.argv", ["test", "--additional"] if extra else ["test"]),
                  mock.patch.object(study.revision, "read") as read,
                  mock.patch.object(study, "score", return_value={}) as score,
                  mock.patch("builtins.print")):
                study.main()
                read.assert_called_once_with(path)
                score.assert_called_once_with(read.return_value, additional=extra)


class Capture(TestCase):
    def setUp(self):
        specs = [dict(case=k, input_sha256=k, binary_sha256="elf") for k in ("a", "b")]
        self.data = archive(specs)
        patch = mock.patch.object(study, "references", return_value=specs)
        patch.start()
        self.addCleanup(patch.stop)

    def rejected(self, data):
        data["captures_sha256"] = study.model.fingerprint(data["captures"])
        with mock.patch.object(study.contest, "decisions") as price, self.assertRaises(ValueError):
            study.score(data)
        price.assert_not_called()

    def test_second_compiler_is_fixed_layout_and_cannot_supply_a_repeat(self):
        original = study.references()
        primary = self.data["captures"][0]
        other = deepcopy(primary)
        other["meta"]["client"] = study.model.HOST_CLIENT
        with self.assertRaisesRegex(ValueError, "capture contract"):
            study.validate_run(other, original, True)
        with self.assertRaisesRegex(ValueError, "capture contract"):
            study.validate_run(primary, original, True, host_build=True)
        with self.assertRaisesRegex(ValueError, "fixed layout"):
            study.validate_run(other, original, False, host_build=True)
        for field in ("wall_ns", "cpu_ns"):
            other["observations"][0][field] += 17
        other["observations_sha256"] = study.model.fingerprint(other["observations"])
        self.assertEqual(study.compare_builds(primary, other), 2)
        other["observations"][0]["instructions"] += 1
        other["observations_sha256"] = study.model.fingerprint(other["observations"])
        with self.assertRaisesRegex(ValueError, "different compiler counters"):
            study.compare_builds(primary, other)

    def test_changed_host_or_contract_rejected_before_pricing(self):
        for section, key, value in (("host", "cpu", 2), ("host", "cpu", True), ("host", "kernel", "other"),
                                    ("meta", "clock", 1), ("meta", "aslr_disabled", 0), ("meta", "client", "other"),
                                    ("meta", "v14", "other"), ("meta", "core", "other"), ("meta", "drrun", "other"),
                                    ("meta", "engine_options", []), ("meta", "client_options", []),
                                    ("meta", "reference_sha256", [])):
            with self.subTest(section=section, key=key, value=value):
                data = deepcopy(self.data)
                data["captures"][-1][section][key] = value
                self.rejected(data)

    def test_missing_reused_or_wrong_layout_repeat(self):
        for indices in ((0, 1, 2, 3), (0, 0, 2, 3, 4), (0, 2, 1, 3, 4)):
            with self.subTest(indices=indices):
                self.rejected(dict(captures=[self.data["captures"][i] for i in indices]))
        self.data["captures"].reverse()
        with self.assertRaisesRegex(ValueError, "schedule"):
            study.validate(self.data)

    def test_invalid_observation_even_with_new_hashes(self):
        for change in (lambda rows: rows.reverse(), lambda rows: rows.pop(),
                       lambda rows: rows[0].update(binary_sha256="other"),
                       lambda rows: rows[0].update(input_sha256="other"),
                       lambda rows: rows[0].update(arm="native"),
                       lambda rows: rows[0]["rep_locality"].update(stos_wide_bytes=1)):
            data = deepcopy(self.data)
            last = data["captures"][-1]
            change(last["observations"])
            last["observations_sha256"] = study.model.fingerprint(last["observations"])
            self.rejected(data)
        self.data["captures"][0]["observations"][0]["instructions"] += 1
        self.rejected(self.data)
