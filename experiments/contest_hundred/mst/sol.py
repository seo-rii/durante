"""Minimum spanning tree weight via Kruskal's algorithm."""

import sys

values = iter(map(int, sys.stdin.buffer.read().split()))
n, m = next(values), next(values)
edges = [(next(values), next(values), next(values)) for _ in range(m)]
parent = list(range(n))
size = [1] * n


def find(v):
    while parent[v] != v:
        parent[v] = parent[parent[v]]
        v = parent[v]
    return v


weight = 0
for u, v, cost in sorted(edges, key=lambda e: e[2]):
    a, b = find(u), find(v)
    if a != b:
        if size[a] < size[b]:
            a, b = b, a
        parent[b] = a
        size[a] += size[b]
        weight += cost
print(weight)
