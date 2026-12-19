"""Check the complete native Atlas replay and the split by earlier measured pairs."""
import base64
from collections import Counter
import gzip
from io import BytesIO
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from unittest import TestCase

from experiments.locality import atlas_inputs, atlas_replay as replay, default_model as model, revision


class PacketSources(TestCase):
    def test_archived_transfers_local_wires_and_bank_wires(self):
        sha = atlas_inputs.native_panel.sha
        binary, stdin, answer = b"solver", b"4\n", b"16\n"
        body = json.dumps(dict(lang="CPP20", entry_point="Main", stdin=stdin.decode(),
                               expected_stdout=answer.decode(),
                               binaries=[dict(name="Main", data_b64=base64.b64encode(binary).decode())])).encode()
        spec = dict(language="CPP20", artifact_digests={"Main": sha(binary)},
                    input_sha256=sha(stdin), expected_sha256=sha(answer), request_sha256=sha(body))
        packet = gzip.compress(body)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "gce").mkdir()
            with tarfile.open(root / "gce/native-transfer.requests.tar", "w") as archive:
                member = tarfile.TarInfo("packed.json.gz")
                member.size = len(packet)
                archive.addfile(member, BytesIO(packet))
            (root / "local.json.gz").write_bytes(packet)
            (root / "bank/wires").mkdir(parents=True)
            (root / "bank/wires/next.json.gz").write_bytes(packet)
            rows = [(dict(case="packed", panel="legacy"), dict(spec, packet_file="native-transfer/packed.json.gz")),
                    (dict(case="local", panel="legacy"), dict(spec, packet_file=str(root / "local.json.gz"))),
                    (dict(case="next", panel="new"), dict(spec, packet_file="next.json.gz", algorithm_bank="bank"))]
            self.assertEqual(list(atlas_inputs.packets(rows, root, root)),
                             [(r, binary, stdin, answer) for r, _ in rows])
            row, wire = rows[-1]
            for change in (dict(packet_file="wrong.json.gz"), dict(language="RUST2024"),
                           dict(artifact_digests={"Main": sha(b"other")}), dict(input_sha256=sha(answer)),
                           dict(expected_sha256=sha(stdin)), dict(request_sha256=sha(packet))):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    list(atlas_inputs.packets([(row, dict(wire, **change))], root, root))


class AtlasWorker(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = revision.read(replay.ARCHIVE)
        cls.reference = cls.data["reference"]

    def test_full_registration(self):
        self.assertEqual(model.fingerprint(self.data), "49866a341efa0e2951eed953b500153400ea91b189227564e90b88cf63feb4b7")
        self.assertEqual(model.fingerprint(self.reference), atlas_inputs.REFERENCE)
        self.assertEqual(len({r["request_sha256"] for r in self.reference}), 2150)
        self.assertEqual(sum(len(r["gce_samples_ns"]) for r in self.reference), 15050)
        labels = replay.partition(self.reference)
        self.assertEqual(Counter((label, spec["language"]) for label, spec in zip(labels, self.reference, strict=True)),
                         {("new", "CPP20"): 896, ("new", "RUST2024"): 128,
                          ("legacy", "CPP20"): 75, ("legacy", "RUST2024"): 45,
                          ("reused", "CPP20"): 700, ("reused", "RUST2024"): 306})
        self.assertEqual({row["result"]["status"] for row in self.data["rows"]}, {"Accepted"})

    def test_new_historical_labels_are_not_new_inputs(self):
        prior = replay.previous()
        rows = self.reference
        extra = [r for label, r in zip(replay.partition(rows), rows, strict=True) if label != "reused"]
        self.assertEqual(len(extra), 1144)
        self.assertEqual(len({r["input_sha256"] for r in extra}), 1132)
        self.assertTrue({r["binary_sha256"] for r in extra} <= {binary for binary, _ in prior})
        self.assertTrue({r["input_sha256"] for r in extra}.isdisjoint(stdin for _, stdin in prior))
        self.assertEqual(sum(min(r["gce_samples_ns"]) > 0 for r in extra), 1144)

    def test_duration_panels_preserve_short_inputs_and_show_solver_concentration(self):
        result = replay.score(self.data)
        for label, n, problems in (("additional", 1144, 52), ("median_at_least_20ms", 67, 8), ("long", 27, 1)):
            group = result[label]
            self.assertEqual(sum(group["problems"].values()), n)
            self.assertEqual(len(group["problems"]), problems)
            self.assertEqual(group["ordinary"]["n"], n)
            self.assertEqual(group["work"]["n"], n)
        curve = result["scaling"]["fresh"]
        self.assertEqual(curve, dict(n=768, median_pct=4.46, p95_pct=16.31, within_20pct=747,
                                    within_30pct=764, stable_order=350, correct_order=350))
        held = result["scaling"]["single_inputs_disjoint_from_training"]
        self.assertEqual((held["n"], held["problems"], held["within_20pct"], held["within_30pct"]),
                         (27, 11, 18, 24))
        stable = result["repeated_native"]["both_native_gates"]
        self.assertEqual(stable["within_20pct"]["incompatible"], 0)
        self.assertEqual(stable["separable_limits"]["n"], 5)
        self.assertEqual(result["long"]["problems"], {"coins": 27})
        self.assertEqual(result["additional"]["native_at_most_10ms"], 1046)
        screen = result["additional"]["reference_screen"]
        self.assertEqual((screen["native_gates_and_within_20pct"], screen["native_gates"]), (24, 60))
        self.assertEqual(result["additional"]["ordinary"]["within_30pct"], 1115)
        self.assertEqual(result["additional"]["work"]["within_30pct"], 1003)
        self.assertEqual(result["long"]["ordinary"]["within_30pct"], 22)
        self.assertEqual(result["long"]["ordinary"]["within_20pct"], 8)
        self.assertEqual(result["long"]["hypothetical_10pct_limits"],
                         dict(stable_inputs=27, false_pass=7, false_timeout=14, both_correct=6))
        self.assertLessEqual(screen["native_gates"], screen["all_at_least_20ms"])
        self.assertLessEqual(screen["all_at_least_20ms"], 67)
        for name, count, both20, both30 in (("all", 494, 382, 458), ("training", 176, 159, 169),
                                            ("other", 318, 223, 289), ("both_native_gates", 116, 82, 107)):
            repeated = result["repeated_native"][name]
            self.assertEqual(repeated["n"], count)
            self.assertEqual(repeated["within_20pct"]["both"], both20)
            self.assertEqual(repeated["within_30pct"]["both"], both30)

    def test_reject_reused_worker_receipt(self):
        replies = list(self.data["rows"])
        replies[1] = dict(replies[1], sse_sha256=replies[0]["sse_sha256"])
        with self.assertRaisesRegex(ValueError, "reused worker receipt"):
            replay.score(dict(self.data, rows=replies))

    def test_reject_changed_median_samples_and_omissions(self):
        first = self.reference[0]
        times = sorted(first["gce_samples_ns"])
        times[-1] += 1  # The median can agree after a change.
        for records in (self.reference[:-1], self.reference[::-1],
                        [dict(first, gce_samples_ns=times)] + self.reference[1:]):
            with self.assertRaises(ValueError):
                replay.partition(records)
        for change in (dict(rows=self.data["rows"][::-1]), dict(rows=self.data["rows"][:-1])):
            with self.assertRaisesRegex(ValueError, "requests"):
                replay.score(dict(self.data, **change))
