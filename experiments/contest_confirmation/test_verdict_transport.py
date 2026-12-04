import gzip
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verdict_fixtures.execute import execute


class VerdictTransportTest(unittest.TestCase):
    def test_non_object_terminal_is_transport_failure_and_next_case_is_collected(self):
        with TemporaryDirectory() as directory:
            packet = Path(directory)
            rows = []
            for name in ("broken", "next"):
                request = f'{{"problem_id":"{name}"}}'.encode()
                (packet / f"{name}.json.gz").write_bytes(gzip.compress(request))
                rows.append(dict(case_id=name, request_sha256=sha256(request).hexdigest()))

            for invalid in (b"null", b"[]", b"42"):
                with self.subTest(invalid=invalid):
                    responses = [BytesIO(b"event: result\ndata: " + invalid + b"\n\n"),
                                 BytesIO(b'event: result\ndata: {"status":"Runtime Error"}\n\n')]
                    with patch("urllib.request.urlopen", side_effect=responses) as send:
                        broken, following = [execute("http://127.0.0.1:8080", packet, row, "")
                                             for row in rows]

                    self.assertEqual(send.call_count, 2)
                    self.assertEqual(broken, dict(rows[0], transport_ok=False, transport_error="ValueError"))
                    self.assertEqual(following["case_id"], "next")
                    self.assertEqual(following["request_sha256"], rows[1]["request_sha256"])
                    self.assertTrue(following["transport_ok"])
                    self.assertEqual(following["status"], "Runtime Error")
