"""Run an ordinary and profiled smoke fixture under the measurement UID."""

import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

from guest_collect import OPTIONS, event_data


def main():
    tmp = Path("/tmp")
    mode = stat.S_IMODE(tmp.stat().st_mode)
    if os.getuid() != 65534 or os.getgid() != 65534 or mode != 0o1777:
        raise SystemExit("smoke must run under the measurement UID with a writable sticky /tmp")
    with tempfile.NamedTemporaryFile(dir=tmp) as marker:
        marker.write(b"Callgrind temporary file check\n")
        marker.flush()
    fixture = Path("/trial/smoke")
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as sandbox:
        work = Path(sandbox)
        native = subprocess.run([fixture], cwd=work, capture_output=True, check=True, timeout=10)
        env = dict(os.environ, VALGRIND_LIB="/trial/tool/usr/libexec/valgrind", LC_ALL="C", PATH="/usr/bin:/bin")
        profiled = subprocess.run(
            ["/trial/tool/usr/bin/valgrind", *OPTIONS, "--callgrind-out-file=callgrind.out",
             "--log-file=valgrind.log", fixture],
            cwd=work, env=env, capture_output=True, check=True, timeout=30,
        )
        if native.stdout != b"195000\n" or profiled.stdout != native.stdout:
            raise ValueError("smoke stdout differs")
        counts, totals = event_data(work / "callgrind.out")
    print(json.dumps(dict(
        uid=os.getuid(), gid=os.getgid(), tmp_mode=oct(mode), stdout=native.stdout.decode("ascii"),
        fixture_sha256=hashlib.sha256(fixture.read_bytes()).hexdigest(), summary=counts, totals=totals,
    ), sort_keys=True))


if __name__ == "__main__":
    main()
