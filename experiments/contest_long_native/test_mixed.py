"""Check the registered language mix, source identities and separation from earlier inputs."""

from collections import Counter
import json
import unittest

import corpus
import mixed


class MixedRegistrationTest(unittest.TestCase):
    def test_shape_and_separation(self):
        rows = json.loads((corpus.HERE / "mixed-manifest.json").read_bytes())["cases"]
        hashes = {row["stdin_sha256"] for row in rows}
        self.assertEqual(len(rows), 100)
        self.assertEqual(len({row["case_id"] for row in rows}), 100)
        self.assertEqual(len(hashes), 100)
        self.assertEqual(len({row["source_sha256"] for row in rows}), 18)
        self.assertEqual(Counter(row["language"] for row in rows),
                         {"CPP20": 20, "RUST2024": 20, "JAVA21": 15, "ERLANG": 15, "PYPY3": 15, "JAVASCRIPT": 15})
        self.assertEqual({r["source"] for r in rows if r["case_id"].startswith("native-")},
                         set(corpus.SOURCES.values()))
        for row in rows:
            self.assertEqual(row["source_sha256"], corpus.digest((corpus.ROOT / row["source"]).read_bytes()))
            self.assertLess(row["stdin_bytes"], 26 << 20)
            self.assertLessEqual(row["stdout_bytes"], 2 << 20)
        for archive in (corpus.HERE / "manifest.json", mixed.HUNDRED / "manifest.json",
                        mixed.HUNDRED / "validation-v2.json"):
            prior = json.loads(archive.read_bytes())["cases"]
            self.assertFalse(hashes.intersection(r["stdin_sha256"] for r in prior), archive.name)


if __name__ == "__main__":
    unittest.main()
