"""Drive the single-report CLI with the worker's own answer for every oracle."""
from copy import deepcopy
import json
import subprocess
import sys
from unittest import TestCase

from experiments.locality import contest, cutoff_replay, default_model as model, limit_stability
from experiments.locality import oracle_replay as study, revision, worker_inputs, worker_replay
from collect import Invalid


class AlternateAnswer(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = list(map(revision.read, (study.ARCHIVE, *study.REPEATS)))

    def test_alternate_answer_on_the_same_binary_and_input(self):
        self.assertEqual([model.fingerprint(d) for d in self.runs],
                         ["cbd2859593cd8e1c9025ed3c2907856011ebbcdffb83fa26a31643856916dbd4",
                          "f4803e9d4cba5457a3826927b7cb6a039f34981686ba3672898bc450b6108689",
                          "f49210290cd5a0d1fdc71bc0ef82a17b2c85063735a428ce0deebd0d527d5da2"])
        summary = study.score(*self.runs)
        self.assertEqual((summary["pairs"], len(summary["runs"])), (8, 3))
        for run in summary["runs"]:
            self.assertEqual(run["unanimous"]["actual_to_predicted"][contest.WA][contest.WA], 13)
            self.assertEqual((run["trials"]["n"], run["trials"]["correct"]), (78, 78))

    def test_reject_original_verdict_duplicate_execution_or_reordered_requests(self):
        first = self.runs[0]
        data = deepcopy(first)
        data["rows"][0]["result"]["status"] = contest.AC
        with self.assertRaisesRegex(Invalid, "verdict"):
            study.score(data)
        with self.assertRaisesRegex(Invalid, "reused worker receipt"):
            study.score(first, first)
        with self.assertRaisesRegex(Invalid, "requests or order"):
            study.score(dict(first, rows=first["rows"][::-1]))


class RegisteredCLI(TestCase):
    def test_every_registered_limit_with_its_own_answer(self):
        # Use the actual worker status with the same judge answer. Changing
        # the oracle can turn an AC into a WA even with identical stdout.
        frozen = model.read_model()
        seen = set()
        original = limit_stability.references() + limit_stability.references(additional=True)
        sources = [(original, (worker_replay.ARCHIVE, *worker_replay.REPEATS), 391, worker_inputs.REQUESTS)]
        for source in (cutoff_replay.panel, cutoff_replay.recombined_limits):
            direct, *paths = cutoff_replay.archives(source)
            rows = revision.read(direct)["reference"]
            cutoff_replay.registration(source, rows)
            sources.append((rows, paths, *cutoff_replay.schedule(source)))
        specs = [row for rows, *_ in sources for row in rows]
        limit_stability.check_registrations(specs, 255, 662)
        extra = study.references()
        sources.append((extra, (study.ARCHIVE, *study.REPEATS), len(extra), study.REQUESTS))
        for repeat in range(3):
            replies = {}
            for rows, paths, count, requests in sources:
                batch = revision.read(paths[repeat])
                worker_replay.check_header(batch, count=count, requests=requests)
                # The first registration also has 160 timing-only cases.
                receipts = batch["rows"][:len(rows)]
                worker_replay.checked_receipts(rows, receipts, frozen, seen)
                for spec, row in zip(rows, receipts, strict=True):
                    key = spec["binary_sha256"], spec["input_sha256"], spec.get("oracle_sha256", spec["expected_sha256"])
                    self.assertNotIn(key, replies)
                    replies[key] = row["result"]
            self.assertEqual(len(replies), 263)

            bodies, labels = [], []
            used = set()
            for spec in specs:
                oracle = spec.get("oracle_sha256", spec["expected_sha256"])
                for cell in spec["limits"]:
                    key = spec["binary_sha256"], spec["input_sha256"], cell.get("oracle_sha256", oracle)
                    used.add(key)
                    # Native outcomes never go to the predictor.
                    bodies.append(dict(replies[key], limit_ms=cell["limit_ms"]))
                    labels.append({trial["status"] for trial in cell["trials"]})
            self.assertEqual(used, set(replies))
            self.assertEqual(len(bodies), 662)
            stream = "".join(json.dumps(row) + "\n" for row in bodies)
            command = [sys.executable, "-S", "-B", model.__file__, "--report", "-", "--jsonl"]
            result = subprocess.run(command, input=stream.encode(), capture_output=True, check=True)
            counts = {contest.AC: 0, contest.WA: 0, contest.TLE: 0, "split": 0}
            for votes, raw in zip(labels, result.stdout.splitlines(), strict=True):
                report = model.decode_report(raw)
                self.assertFalse(report["trusted_verdict_eligible"])
                if len(votes) == 1:
                    verdict, = votes
                    self.assertEqual(report["simulated_verdict"], verdict)
                    counts[verdict] += 1
                else:
                    counts["split"] += 1
            self.assertEqual(counts, {contest.AC: 340, contest.WA: 61, contest.TLE: 249, "split": 12})
