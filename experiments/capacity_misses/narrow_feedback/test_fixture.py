"""Run the static workload under the diagnostic and check exact visit counts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def check(runner, client, program):
    with tempfile.TemporaryDirectory() as temporary:
        result = Path(temporary) / "counts.json"
        with subprocess.Popen([runner, "-quiet", "-disable_traces", "-c", client, "-out", result,
                               "--", program]) as p:
            if p.wait() != 0:
                raise RuntimeError("fixture failed")
        counts = json.loads(result.read_bytes())
        assert counts == dict(pid=p.pid, feedback_visits=16, other_word_loop_visits=19), counts


if __name__ == "__main__":
    check(*sys.argv[1:])
