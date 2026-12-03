"""Check fixed Linux perf counting events on this calling thread in an x86-64 process."""

import ctypes
import errno
import fcntl
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import platform
import struct
import sys
import time

EVENTS = {
    "cycles": (0, 0),
    "instructions": (0, 1),
    "cache_references": (0, 2),
    "cache_misses": (0, 3),
    "branches": (0, 4),
    "branch_misses": (0, 5),
    "task_clock": (1, 1),
}
# This probe uses the documented 64-byte PERF_ATTR_SIZE_VER0 structure.
# Fields through flags match linux/perf_event.h; the remaining sixteen bytes are zero.
ATTR = struct.Struct("=IIQQQQQ16x")
RESET, ENABLE, DISABLE = 0x2403, 0x2400, 0x2401


def compute():
    value = 17
    for _ in range(60_000):
        value = (value * 1664525 + 1013904223) & 0xffffffff
    return value


def memory():
    table = bytearray(range(256)) * 16_384
    value = 0
    for index in range(60_000):
        value += table[(index * 65_521) % len(table)]
    return value


def run(kernel, fd=None):
    if fd is not None:
        fcntl.ioctl(fd, RESET, 0)
        fcntl.ioctl(fd, ENABLE, 0)
    start = time.thread_time_ns()
    try:
        checksum = kernel()
    finally:
        elapsed = time.thread_time_ns() - start
        if fd is not None:
            fcntl.ioctl(fd, DISABLE, 0)
    result = dict(checksum=checksum, thread_cpu_ns=elapsed)
    if fd is not None:
        raw = os.read(fd, 24)
        count, enabled, running = struct.unpack("=QQQ", raw)
        result.update(count=count, time_enabled_ns=enabled, time_running_ns=running)
    return result


def describe_error(code):
    return {"errno": code, "symbol": errno.errorcode.get(code, "UNKNOWN")}


def measure():
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise ValueError("requires the x86-64 Linux syscall ABI")
    syscall = ctypes.CDLL(None, use_errno=True).syscall
    syscall.restype = ctypes.c_long
    kernels = {"compute": compute, "memory": memory}
    baseline = {name: run(fn) for name, fn in kernels.items()}
    events = {}
    for name, (kind, config) in EVENTS.items():
        # Request only this thread (pid=0), any CPU (-1), no grouping (-1),
        # start disabled, exclude kernel/hypervisor, return enabled/running time.
        attr = ctypes.create_string_buffer(ATTR.pack(kind, ATTR.size, config, 0, 0, 3, 0x61), ATTR.size)
        fd = syscall(298, ctypes.byref(attr), 0, -1, -1, 8)
        if fd < 0:
            events[name] = {"open": describe_error(ctypes.get_errno())}
            continue
        events[name] = {"open": "ok"}
        try:
            for workload, kernel in kernels.items():
                sample = run(kernel, fd)
                assert sample["checksum"] == baseline[workload]["checksum"]
                events[name][workload] = sample
        except OSError as exc:
            events[name]["read_or_control"] = describe_error(exc.errno)
        finally:
            os.close(fd)
    return dict(architecture=platform.machine(), kernel=platform.release(), baseline=baseline, events=events)


def serve():
    class Handler(BaseHTTPRequestHandler):
        measurement = None

        def do_GET(self):
            if self.path != "/measure":
                self.send_error(404)
                return
            if Handler.measurement is None:
                Handler.measurement = json.dumps(measure(), sort_keys=True).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(Handler.measurement)))
            self.end_headers()
            self.wfile.write(Handler.measurement)

        def log_message(self, *_):
            pass

    HTTPServer(("", int(os.environ.get("PORT", "8080"))), Handler).serve_forever()


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        serve()
    elif not sys.argv[1:]:
        print(json.dumps(measure(), indent=2, sort_keys=True))
    else:
        raise SystemExit("pass --serve or run without arguments")
