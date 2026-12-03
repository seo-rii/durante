"""Exercise the SDK archive cache and HTTP retries without a large release download."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import ssl
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "toolkit"))
import sdk_archive

ASSET = b"pinned archive contents\n"
DIGEST = sha256(ASSET).hexdigest()


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.archive = self.root / "sdk.tar.gz"
        self.responses = []
        self.requests = 0
        self.lock = threading.Lock()
        self.release = threading.Event()
        self.both_started = threading.Event()
        self.pause = False
        case = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                with case.lock:
                    case.requests += 1
                    status, payload, length = case.responses.pop(0)
                    if case.requests == 2:
                        case.both_started.set()
                self.send_response(status)
                if length is not None:
                    self.send_header("Content-Length", str(length))
                self.end_headers()
                if case.pause:
                    case.release.wait(5)
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/pinned.tar.gz"
        space = patch.object(sdk_archive.shutil, "disk_usage", return_value=SimpleNamespace(free=3 * 1024**3))
        self.space = space.start()
        self.addCleanup(space.stop)
        sleep = patch.object(sdk_archive.time, "sleep")
        self.sleep = sleep.start()
        self.addCleanup(sleep.stop)

    def fetch(self):
        return sdk_archive.ensure_archive(self.archive, self.url, len(ASSET), DIGEST)

    def test_transient_status_then_success_and_warm_cache(self):
        self.responses = [(500, b"", 0), (503, b"", 0), (200, ASSET, len(ASSET))]
        self.assertEqual(self.fetch(), DIGEST)
        self.assertEqual(self.archive.read_bytes(), ASSET)
        self.space.return_value.free = 0
        self.assertEqual(self.fetch(), DIGEST)
        self.assertEqual(self.requests, 3)
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2)])
        self.assertEqual(list(self.root.iterdir()), [self.archive])

    def test_transient_errors_are_bounded(self):
        self.responses = [(503, b"", 0)] * 4
        with self.assertRaises(urllib.error.HTTPError) as exc:
            self.fetch()
        self.assertEqual(exc.exception.code, 503)
        self.assertEqual(self.requests, 4)
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2), call(4)])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_truncated_transfer_restarts_from_an_empty_file(self):
        self.responses = [(200, ASSET[:4], len(ASSET)), (200, ASSET, len(ASSET))]
        self.assertEqual(self.fetch(), DIGEST)
        self.sleep.assert_called_once_with(1)
        self.assertEqual(list(self.root.iterdir()), [self.archive])

    def test_permanent_http_error_does_not_retry(self):
        self.responses = [(404, b"", 0)]
        with self.assertRaises(urllib.error.HTTPError) as exc:
            self.fetch()
        self.assertEqual(exc.exception.code, 404)
        self.sleep.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_wrong_content_never_reaches_cache(self):
        for payload, length in ((b"x" * len(ASSET), len(ASSET)), (ASSET[:3], 3),
                                (ASSET[:3], None), (ASSET + b"x", None)):
            with self.subTest(length=length, payload=payload):
                self.responses = [(200, payload, length)]
                with self.assertRaisesRegex(SystemExit, "size|SHA-256"):
                    self.fetch()
                self.sleep.assert_not_called()
                self.assertEqual(list(self.root.iterdir()), [])

    def test_corrupt_existing_archive_is_rejected_without_download(self):
        for payload in (b"short", b"x" * len(ASSET)):
            with self.subTest(payload=payload):
                self.archive.write_bytes(payload)
                with self.assertRaisesRegex(SystemExit, "size|SHA-256"):
                    self.fetch()
                self.assertEqual(self.archive.read_bytes(), payload)
                self.assertEqual(self.requests, 0)

    def test_cold_download_preserves_free_space_guard(self):
        self.space.return_value.free -= 1
        with self.assertRaisesRegex(SystemExit, "3 GiB"):
            self.fetch()
        self.assertEqual(self.requests, 0)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_transport_failure_and_certificate_error(self):
        timeout = urllib.error.URLError(TimeoutError("timed out"))
        with patch.object(sdk_archive.urllib.request, "urlopen", side_effect=timeout) as requests:
            with self.assertRaises(urllib.error.URLError):
                self.fetch()
            self.assertEqual(requests.call_count, 4)
        certificate = urllib.error.URLError(ssl.SSLCertVerificationError("certificate verification failed"))
        with patch.object(sdk_archive.urllib.request, "urlopen", side_effect=certificate) as requests:
            with self.assertRaises(urllib.error.URLError):
                self.fetch()
            self.assertEqual(requests.call_count, 1)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_concurrent_cold_downloads_only_publish_complete_archives(self):
        self.pause = True
        self.responses = [(200, ASSET, len(ASSET))] * 2
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(self.fetch) for _ in range(2)]
            try:
                self.assertTrue(self.both_started.wait(5))
                self.assertFalse(self.archive.exists())
            finally:
                self.release.set()
            self.assertEqual([f.result(timeout=5) for f in futures], [DIGEST, DIGEST])
        self.assertEqual(self.archive.read_bytes(), ASSET)
        self.assertEqual(list(self.root.iterdir()), [self.archive])


if __name__ == "__main__":
    unittest.main()
