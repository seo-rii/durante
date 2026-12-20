"""Check that vertex renumbering preserves the ordered graph in both directions."""
from collections import Counter
from itertools import product
from pathlib import Path
from shutil import which
import struct
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from . import scc_layout as layout
from .test_districts import ANSWERS, INVALID, SMALL, brute
from collect import Invalid


def logical_graph(raw):
    """Undo the permutation in forward and reverse adjacency lists, including repeated arcs."""
    n, = struct.unpack_from("<I", raw)
    order = struct.unpack_from(f"<{n}I", raw, 4)
    inverse = {u: old for old, u in enumerate(order)}
    if set(inverse) != set(range(n)):
        raise ValueError("invalid order")
    edges = list(struct.iter_unpack("<III", raw[4 + 4 * n:]))
    incoming = [[] for _ in range(n)]
    for u in order:
        for v in edges[u]:
            incoming[v].append(u)
    return tuple([[inverse[v] for v in rows[u]] for u in order] for rows in (edges, incoming))


class Layout(TestCase):
    def test_same_vertex_order_and_incoming_rows(self):
        for n, width, seed in (*SMALL, (256, 32, 9), (2048, 2048, 12)):
            a, b = [layout.encode(n, width, seed, key) for key in layout.LAYOUTS]
            self.assertEqual(logical_graph(a), logical_graph(b))
            self.assertEqual(struct.unpack_from(f"<{n}I", a, 4), tuple(range(n)))
            if n > 20:
                self.assertNotEqual(a, b)
        for args in (*INVALID, (1, 1, True)):
            with self.assertRaises(Invalid):
                layout.encode(*args, "identity")
        with self.assertRaises(Invalid):
            layout.encode(1, 1, 0, "other")

    def test_both_orders_and_all_repeats(self):
        labels = layout.labels()
        self.assertEqual(len(set(labels)), 24)
        want = {(key, arm): n for key in labels for arm, n in (("native", 8), ("base", 2), ("plus", 2))}
        forward, reverse = [layout.schedule(cpu) for cpu in layout.trial.CPUS]
        for runs in forward, reverse:
            self.assertEqual(Counter(runs), want)
        self.assertEqual(forward[:192], reverse[:192][::-1])
        for offset in (192, 240):
            self.assertEqual(forward[offset:offset + 48], reverse[offset:offset + 48][::-1])

    def test_layout_timings_use_the_first_report_and_all_native_references(self):
        timings = layout.worker_times()
        panels = layout.revision.read(layout.ARCHIVE)
        frozen = layout.model.read_model()
        for cpu, panel in zip((0, 2), panels, strict=True):
            self.assertEqual(set(timings[cpu]), set(layout.labels()))
            for name, result in timings[cpu].items():
                rows = [r for r in panel["rows"] if r["case"] == name]
                native = sorted(r["cpu_ns"] for r in rows if r["arm"] == "native")
                self.assertEqual(len(native), 8)
                self.assertEqual(result["native_x2"], native[3] + native[4])
                first, _ = [r for r in rows if r["arm"] == "plus"]
                work = layout.model.features(dict(first, arm="v15"))
                estimate = layout.model.estimate_ns(work, frozen)
                self.assertEqual(result["worker_ns"], layout.worker_clock.WORKER(estimate, work, frozen))
                self.assertEqual(result["instructions"], first["instructions"])

    @skipUnless(which("rustc"), "Rust required")
    def test_both_storage_formats_on_registered_and_small_graphs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, programs = layout.prepare(root)
            self.assertEqual(plan["samples"], layout.STUDY.plan()["samples"])
            self.assertEqual(set(programs), set(layout.labels()))
            samples = []
            for label, raw, answer in layout.samples():
                n, shape, _ = label.split("/")
                self.assertEqual(len(raw), 4 + 16 * int(n))
                self.assertEqual(answer, f"{ANSWERS[int(n)][shape]}\n".encode())
                samples.append((raw, answer))
            for args, key in product(SMALL, layout.LAYOUTS):
                samples.append((layout.encode(*args, key), f"{brute(*args)}\n".encode()))
            good = layout.encode(2, 2, 0, "identity")
            bad = (b"", bytes(4), struct.pack("<I", 65537), good[:-1], good + b"!",
                   good[:8] + bytes(4) + good[12:], good[:4] + struct.pack("<I", 2) + good[8:],
                   good[:-4] + struct.pack("<I", 2))
            for method in layout.COMMANDS:
                for raw, answer in samples:
                    p = subprocess.run([root / method], input=raw, capture_output=True, timeout=10, check=True)
                    self.assertEqual((p.stdout, p.stderr), (answer, b""))
                for raw in bad:
                    p = subprocess.run([root / method], input=raw, capture_output=True, timeout=10)
                    self.assertGreater(p.returncode, 0)
                    self.assertEqual(p.stdout, b"")
