"""Maximum cardinality bipartite matching by successive augmenting paths."""

import sys

values = iter(map(int, sys.stdin.buffer.read().split()))
left, right, m = next(values), next(values), next(values)
adj = [[] for _ in range(left)]
for _ in range(m):
    adj[next(values)].append(next(values))
matched = [-1] * right
seen = [-1] * right


def augment(v, pass_id):
    for w in adj[v]:
        if seen[w] != pass_id:
            seen[w] = pass_id
            if matched[w] == -1 or augment(matched[w], pass_id):
                matched[w] = v
                return True
    return False


sys.setrecursionlimit(2 * left + 100)
print(sum(augment(v, v) for v in range(left)))
