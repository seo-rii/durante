import sys
import time

if sys.stdin.buffer.read(1) == b"e":
    raise RuntimeError("intentional verdict fixture")

arena = bytearray(192 * 1024 * 1024)
for offset in range(0, len(arena), 4096):
    arena[offset] = 7
time.sleep(0.25)
assert arena[-4096] == 7
