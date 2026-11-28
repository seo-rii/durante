import json
from pathlib import Path
import subprocess
import sys
import tempfile

runner, client, fixture = sys.argv[1:]
with tempfile.TemporaryDirectory() as folder:
    for mode in ("empty", "overflow"):
        output = Path(folder) / mode
        p = subprocess.run([runner, "-quiet", "-disable_traces", "-c", client, "-out", str(output), mode, "--", fixture],
                           capture_output=True, text=True)
        if mode == "overflow":
            if p.returncode == 0 or "site visit count overflow" not in p.stderr or output.read_bytes():
                raise ValueError("wrapped counter was not rejected")
        else:
            p.check_returncode()
            d = json.loads(output.read_bytes())
            if (d["store_visits"], d["repeated_destinations"], d["top_repeats"]) != (5, 2, 2):
                raise ValueError(d)
