import json
from pathlib import Path
import subprocess
import sys
import tempfile

launcher, reference, inline, binary = sys.argv[1:]
with tempfile.TemporaryDirectory() as folder:
    reports = []
    for name, client in (("reference", reference), ("inline", inline)):
        output = Path(folder) / name
        subprocess.run([launcher, "-quiet", "-disable_traces", "-c", client, "-out", str(output), "--", binary], check=True)
        reports.append(json.loads(output.read_bytes()))
    a, b = reports
    if a != b or (a["store_visits"], a["repeated_destinations"], a["top_repeats"]) != (11, 7, 4):
        raise ValueError(reports)
