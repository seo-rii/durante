"""Validate named input recovery without launching a guest or scoring the panel."""
from io import BytesIO
import json
import tarfile
from unittest import TestCase, mock

from experiments.locality import named_inputs as study
from experiments.locality.archive_panel import digest


class NamedInputs(TestCase):
    def test_content_addressed_archive_requires_each_original_once(self):
        blobs = {digest(value): value for value in (b"source", b"binary", b"input", b"answer")}
        spec = {key + "_sha256": sha for key, sha in zip(("program", "binary", "input", "expected"), blobs)}

        def read(entries):
            stream = BytesIO()
            with tarfile.open(fileobj=stream, mode="w:gz") as bundle:
                for sha, data in entries:
                    member = tarfile.TarInfo("content/" + sha)
                    member.size = len(data)
                    bundle.addfile(member, BytesIO(data))
            return study.contents(stream.getvalue(), {"case": spec})

        items = list(blobs.items())
        self.assertEqual(read(items), blobs)
        for changed in (items[:-1], items + items[:1], items[:-1] + [(items[-1][0], b"wrong")]):
            with self.assertRaises(ValueError):
                read(changed)

    def test_seven_ordinary_receipts_match_original_request_and_output(self):
        binding = dict(worker_nonce="worker", boot_id="boot")
        row = dict(binary_sha256="binary", input_sha256="input", expected_sha256="answer", request_sha256="body")
        cpu = dict(selected_source="wait_rusage", wait_user_ns=81, wait_system_ns=19, rusage_baseline_ns=40)
        audit = dict(cpu, wait_target_ns=60, process_clock_peak_ns=55)
        trial = dict(binding, **cpu, accounting=audit, cpu_ns=60, case="rice", artifacts={"Main": "binary"},
                     binary_sha256="binary", input_sha256="input", request_sha256="body", mode="ordinary",
                     valid=True, status="Accepted", exit_code=0, verdict_source="stdout", stdout_truncated=None,
                     stdout_bytes=3, stdout_sha256="answer", stderr_bytes=0, stderr_truncated=None,
                     stderr_sha256=digest(b""))

        def read(count=7, **invalid):
            packet = dict(row, gce_samples_ns=[])
            trials = [dict(trial, ordinal=i, rep=i) for i in range(1, count + 1)]
            trials[-1].update(invalid)
            raw = b"\n".join(json.dumps(t).encode() for t in trials)
            study.samples({"rice": (packet, b"elf", b"input", 3)}, binding, raw, 12_000)
            return packet["gce_samples_ns"]

        self.assertEqual(read(), [60] * 7)
        for key, bad in dict(count=6, rep=1, ordinal=2, case="money", worker_nonce="another", binary_sha256="other",
                             input_sha256="other", request_sha256="other", stdout_sha256="other", stdout_bytes=4,
                             mode="instrumented", selected_source="process_clock", status="Wrong Answer", cpu_ns=100,
                             accounting=dict(audit, process_clock_peak_ns=61)).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                read(**{key: bad})
        with self.assertRaises(ValueError):
            read(count=8)

    def test_new_inputs_can_be_shared_by_languages_but_not_previous_panels(self):
        rows = [dict(language=language, input_sha256=problem) for language in ("CPP20", "RUST2024")
                for problem in ("rice", "money")]
        with mock.patch.object(study, "recover", return_value=[(row, b"", b"") for row in rows]), \
                mock.patch.object(study, "prior_inputs", return_value={"old"}) as prior:
            self.assertEqual(study.references(None), rows)
            prior.return_value.add("money")
            with self.assertRaises(ValueError):
                study.references(None)
        with self.assertRaises(ValueError):
            next(study.inputs(rows, None))

    def test_registration_pin_precedes_archive_access(self):
        with mock.patch.object(study, "git", return_value=b"{}") as source, self.assertRaises(ValueError):
            study.references("unused")
        source.assert_called_once_with("unused", study.ROOT + "registration.json", study.AONOHAKO)
