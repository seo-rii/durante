"""Check worker packet identity and oracle choice without running a guest."""
from copy import deepcopy
import io
from types import SimpleNamespace
from unittest import TestCase, mock

from experiments.locality import worker_inputs as worker
from experiments.locality.archive_panel import digest


def packet(name, *, wrong_solver=False):
    binary, stdin, answer = name.encode(), b"input", b"right\n"
    row = dict(case=name, binary_sha256=digest(binary), input_sha256=digest(stdin),
               expected_sha256=digest(b"wrong\n" if wrong_solver else answer))
    if wrong_solver:
        row["oracle_sha256"] = digest(answer)
    return row, binary, stdin, answer


class WorkerInputs(TestCase):
    def test_preflight_requires_the_same_final_newline_as_the_worker(self):
        raw = b"one\ntwo"
        expected = worker.model.fingerprint([digest(b"one"), digest(b"two")])
        with mock.patch.object(worker.gzip, "open", return_value=io.BytesIO(raw + b"\n")):
            self.assertEqual(worker.check_requests("file", count=2, expected=expected), expected)
        with (mock.patch.object(worker.gzip, "open", return_value=io.BytesIO(raw)),
              self.assertRaisesRegex(ValueError, "truncated")):
            worker.check_requests("file", count=2, expected=expected)

    def test_slice_checks_transmitted_guest_and_hashes_of_skipped_requests(self):
        import base64
        import json

        elf = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00" + bytes(44)
        spec, _, stdin, expected = packet("target")
        spec.update(language="CPP20", binary_sha256=digest(elf))
        raw = json.dumps(dict(lang="CPP20", entry_point="Main", stdin=stdin.decode(),
                              expected_stdout=expected.decode(),
                              binaries=[dict(name="Main", data_b64=base64.b64encode(elf).decode())])).encode()
        lines = [b"prior", raw, b"later"]
        pin = worker.model.fingerprint(list(map(digest, lines)))

        def read(start, received=lines):
            with (mock.patch.object(worker, "REQUESTS", pin),
                  mock.patch.object(worker, "check_requests") as checked,
                  mock.patch.object(worker.gzip, "open", return_value=io.BytesIO(b"\n".join(received) + b"\n"))):
                rows = list(worker.packets("path", [spec], start=start))
                checked.assert_called_once_with("path")
                return rows

        self.assertEqual(read(1), [(spec, elf, stdin)])
        for start in (-1, 0, 2, 3):
            with self.assertRaises(ValueError):
                read(start)
        with self.assertRaises(ValueError):
            read(1, [b"prior", raw, b"different"])

    def test_reference_order_and_answer_sources(self):
        contest = packet("contest", wrong_solver=True)
        shared = packet("shared")
        shared[0]["limits"] = [dict(mode="wrong", oracle_sha256=digest(b"wrong\n"))]
        extra = packet("later", wrong_solver=True)
        extra[0].update(oracle="right\n", output="wrong\n")
        seeded = packet("seeded")
        want = [contest, shared, extra, seeded]
        before = deepcopy(want)
        args = SimpleNamespace(aonohako="A", payload="pilot", shared="shared", dc="dc", libdir="libs")

        def references(*, additional=False):
            return [extra[0]] if additional else [contest[0], shared[0]]

        def later(rows, opts):
            self.assertEqual(rows, [extra[0]])
            self.assertEqual(opts.libdir, args.libdir)
            opts.sources = opts.aonohako
            yield extra[:3]

        archive = {"reference": [seeded[0]]}
        with (mock.patch.object(worker.limit_stability, "references", references),
              mock.patch.object(worker.limit_stability, "additional_inputs", later),
              mock.patch.object(worker.contest, "registered", return_value=[contest]) as early,
              mock.patch.object(worker.transfer_limits, "registered", return_value=[shared]) as transfer,
              mock.patch.object(worker.revision, "read", return_value=archive),
              mock.patch.object(worker.corpus_transfer, "REFERENCE", worker.model.fingerprint(archive["reference"])),
              mock.patch.object(worker.corpus_inputs, "inputs", return_value=[seeded]) as corpus):
            self.assertEqual(list(worker.inputs(args)), before)
            self.assertEqual(want, before)
            self.assertFalse(hasattr(args, "sources"))
            early.assert_called_once_with("A", "pilot", with_oracle=True)
            transfer.assert_called_once_with("A", "shared", "dc", with_oracle=True)
            self.assertTrue(corpus.call_args.kwargs["with_oracle"])
            self.assertEqual(corpus.call_args.args[1].sources, "A")
            seeded[0]["case"] = "changed"
            with self.assertRaises(ValueError):
                list(worker.inputs(args))

    def test_reject_reordering_missing_bytes_and_solver_answer_as_oracle(self):
        a, b = packet("a", wrong_solver=True), packet("b")
        original = [a[0], b[0]]
        for bad in ([a], [b, a], [a, b, b], [a, a], [(dict(a[0], case="other"), *a[1:]), b],
                    [(a[0], b"other", *a[2:]), b], [(*a[:2], b"other", a[3]), b],
                    [(*a[:3], b"wrong\n"), b], [a, (*b[:3], b"wrong\n")]):
            with self.assertRaises(ValueError):
                list(worker._checked(original, bad))
        a[0]["output"] = "right\n"
        with self.assertRaises(ValueError):
            list(worker._checked(original, [a, b]))

    def test_registered_panels_have_distinct_pairs_and_different_wrong_answer_controls(self):
        original = worker.limit_stability.references()
        later = worker.limit_stability.references(additional=True)
        seeded = worker.revision.read(worker.corpus_transfer.ARCHIVE)["reference"]
        self.assertEqual(worker.model.fingerprint(seeded), worker.corpus_transfer.REFERENCE)
        self.assertEqual((len(original), len(later), len(seeded)), (66, 165, 160))
        rows = original + later + seeded
        self.assertEqual(len({(r["binary_sha256"], r["input_sha256"]) for r in rows}), 391)
        self.assertEqual(len({r["case"] for r in rows}), 391)
        for batch, count in ((original, 9), (later, 13), (seeded, 0)):
            self.assertEqual(sum(r.get("oracle_sha256", r["expected_sha256"]) != r["expected_sha256"]
                                 for r in batch), count)
        for row in later:
            self.assertEqual(digest(row["oracle"].encode()), row["oracle_sha256"])
            self.assertEqual(digest(row["output"].encode()), row["expected_sha256"])
        wrong = [(row, c) for row in original for c in row["limits"] if c.get("mode") == "wrong"]
        self.assertEqual(len(wrong), 13)
        for row, cell in wrong:
            self.assertNotIn("oracle_sha256", row)
            self.assertNotEqual(cell["oracle_sha256"], row["expected_sha256"])
