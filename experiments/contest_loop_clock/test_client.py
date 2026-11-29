"""Check the profiling client against named branches in a static assembly fixture."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile


def test_fixture(drrun, client, executable):
    # The ELF fixture is statically linked. Read its link-time image base rather
    # than assuming the linker always emits the traditional 0x400000 mapping.
    headers = subprocess.check_output(["readelf", "-lW", executable], text=True).splitlines()
    base = min(int(s.split()[2], 16) for s in headers if s.lstrip().startswith("LOAD "))
    symbols = {}
    for line in subprocess.check_output(["nm", "-an", executable], text=True).splitlines():
        fields = line.split()
        if len(fields) == 3:
            symbols[fields[2]] = int(fields[0], 16) - base
    expected = sorted(
        [(symbols[site], symbols[target], visits) for site, target, visits in
         [(".inner_branch", ".inner", 21), (".outer_branch", ".outer", 3),
          (".loop_branch", ".loop", 2), (".shared_branch", ".shared", 9)]]
    )
    with tempfile.TemporaryDirectory() as temp:
        for ix, options in enumerate([["-disable_traces"], ["-disable_traces", "-max_bb_instrs", "1"], []]):
            path = Path(temp) / f"sites-{ix}.json"
            cmd = [str(drrun), "-quiet", *options, "-c", str(client), "-out", str(path), "--", str(executable)]
            subprocess.run(cmd, check=True, timeout=30)
            result = json.loads(path.read_bytes())
            assert result["schema"] == result["threads"] == 1 and result["complete"] is True
            assert result["cpuid_profile"] == "x86-64-v2" and result["pid"] > 0
            assert [(s["offset"], s["target"], s["visits"]) for s in result["sites"]] == expected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("drrun", "client", "executable"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    test_fixture(args.drrun.resolve(), args.client.resolve(), args.executable.resolve())
