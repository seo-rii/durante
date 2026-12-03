"""Minimum number of closed intervals whose union covers [0, target], or -1."""

import sys


def minimum_cover(target, intervals):
    ordered = sorted(intervals)
    end = index = count = 0
    while end < target:
        farthest = end
        while index < len(ordered) and ordered[index][0] <= end:
            farthest = max(farthest, ordered[index][1])
            index += 1
        if farthest == end:
            return -1
        end = farthest
        count += 1
    return count


if __name__ == "__main__":
    values = iter(map(int, sys.stdin.buffer.read().split()))
    target, count = next(values), next(values)
    print(minimum_cover(target, [(next(values), next(values)) for _ in range(count)]))
