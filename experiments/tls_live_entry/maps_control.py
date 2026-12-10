#!/usr/bin/env python3
"""Show that a program reading /proc/self/maps counts the runtime's own layout.

glibc's pthread_getattr_np() parses /proc/self/maps to find the main thread's
stack, and Rust's standard library calls it while starting. The lines it
parses include the runtime's and the client's mappings, so its instruction
count follows their layout. The fixture runs the same loop with and without
that call, under the baseline client with two runtime heap reservations and
under the candidate client. Without the call every count must agree.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from collect import collect  # noqa: E402

SOURCE = r"""
#define _GNU_SOURCE
#include <pthread.h>
#include <stdio.h>
#include <string.h>
int main(int argc, char **argv) {
    volatile unsigned long sum = 0;
    size_t size = 0;
    if (argc > 1 && !strcmp(argv[1], "call")) {
        pthread_attr_t attr;
        void *stack;
        pthread_getattr_np(pthread_self(), &attr);
        pthread_attr_getstack(&attr, &stack, &size);
    } else if (argc > 1) {
        /* Count the lines the call would parse; this run's work is not compared. */
        int c;
        FILE *maps = fopen("/proc/self/maps", "r");
        while ((c = fgetc(maps)) != EOF) size += c == '\n';
        fclose(maps);
        printf("%zu\n", size);
        return 0;
    }
    /* As in Rust's startup: the call comes first, then the program's work. */
    for (unsigned long i = 0; i < 20000000; ++i) sum += i;
    printf("%d\n", size > 0);
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--payload", type=Path, help="also run each Rust solver's first prepared case")
    parser.add_argument("--no-clock", action="store_true", help="measure without -live_work_v1")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        (work / "maps.c").write_text(SOURCE)
        # Dynamically linked, as the Rust solvers are.
        subprocess.run(["cc", "-O2", "-pthread", str(work / "maps.c"), "-o", str(work / "maps")], check=True)
        clients = {}
        for name, path in (("b", args.baseline), ("c", args.candidate)):
            (work / name).mkdir()
            clients[name] = work / name / "libdurante.so"
            shutil.copy2(path, clients[name])
        arms = (("baseline", "b", "32M"), ("baseline_heap64", "b", "64M"), ("candidate", "c", "32M"))

        def measure(arm, client, heap, argv, stdin=None):
            records = Path(tempfile.mkdtemp(dir=work))
            live = records / "live"
            live.write_bytes(bytes(48))
            (records / "out").mkdir()
            process = subprocess.Popen(
                ["setarch", "-R", str(args.sdk / "bin64/drrun"), "-quiet", "-follow_children",
                 "-disable_traces", "-vm_size", "32M", "-vmheap_size", heap, "-c", str(clients[client]),
                 "-outdir", str(records / "out"), "-rep_bytes", "-cpuid_profile", "x86-64-v2",
                 *([] if args.no_clock else ["-live_work_v1", str(live)]), "--", *argv],
                stdin=stdin, stdout=subprocess.PIPE)
            output = process.communicate()[0]
            assert process.returncode == 0, arm
            report = collect(records / "out", process.pid)
            assert report["complete"] and report["valid"], report
            return report["instructions"], output

        result = {"no_call": {}, "call": {}, "maps_lines": {}}
        for arm, client, heap in arms:
            count, output = measure(arm, client, heap, [str(work / "maps")])
            assert output == b"0\n"
            result["no_call"][arm] = count
            count, output = measure(arm, client, heap, [str(work / "maps"), "call"])
            assert output == b"1\n"
            result["call"][arm] = count
            result["maps_lines"][arm] = int(measure(arm, client, heap, [str(work / "maps"), "lines"])[1])
        if args.payload:
            cases = json.loads((args.payload / "cases.json").read_text())
            first = {}
            for case in cases:
                if case["language"] == "RUST2024":
                    first.setdefault(case["binary"], case["case"])
            for binary, case in sorted(first.items()):
                for arm, client, heap in arms:
                    with (args.payload / "corpus" / (case + ".in")).open("rb") as stdin:
                        count, output = measure(arm, client, heap, [str(args.payload / "bin" / binary)], stdin)
                    assert output == (args.payload / "corpus" / (case + ".out")).read_bytes()
                    result.setdefault(case, {})[arm] = count
        print(json.dumps(result, indent=1))
        if len(set(result["no_call"].values())) != 1:
            raise SystemExit("counts differ without reading /proc/self/maps")


if __name__ == "__main__":
    main()
