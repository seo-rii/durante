"""Generate a three-size input ladder for each of six registered C++ submissions."""
import argparse
import hashlib
import heapq
import json
from pathlib import Path


def xorshift32(seed):
    """The unsigned generator used by the shortest-path submissions."""
    state = seed
    while True:
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        yield state


def distance_sum(vertices, extra, max_weight, seed):
    """Binary-heap Dijkstra on the directed graph encoded in the four input integers."""
    random = xorshift32(seed)
    graph = [[] for _ in range(vertices)]
    for u, edges in enumerate(graph):
        edges.append(((u + 1) % vertices, 1 + next(random) % max_weight))
    for _ in range(extra):
        u = next(random) % vertices
        v = (u + 1 + next(random) % (vertices - 1)) % vertices
        graph[u].append((v, 1 + next(random) % max_weight))

    distances = [vertices * max_weight] * vertices
    distances[0] = 0
    queue = [(0, 0)]
    while queue:
        cost, u = heapq.heappop(queue)
        if cost != distances[u]:
            continue
        for v, weight in graph[u]:
            if cost + weight < distances[v]:
                distances[v] = cost + weight
                heapq.heappush(queue, (cost + weight, v))
    return sum(distances)


def paths_input(vertices):
    # A directed cycle guarantees reachability. Keep edge density, costs and seed fixed.
    args = (vertices, 2 * vertices, 15, 193627021)
    return ' '.join(map(str, args)) + '\n', distance_sum(*args)


def letters(length, seed):
    random = xorshift32(seed)
    return ''.join(chr(ord('a') + next(random) % 16) for _ in range(length))


def edit_distance(left, right):
    """Unit-cost Wagner–Fischer recurrence, independent of the submitted binaries."""
    previous = list(range(len(left) + 1))
    for row, b in enumerate(right, 1):
        current = [row]
        for column, a in enumerate(left, 1):
            current.append(min(previous[column] + 1, current[-1] + 1,
                               previous[column - 1] + (a != b)))
        previous = current
    return previous[-1]


def edit_input(length):
    # Prefixes of two independent symbol streams, with the same 7:5 aspect ratio.
    left = letters(length, 126679)
    right = letters(length * 7 // 5, 341293)
    return f'{left}\n{right}\n', edit_distance(left, right)


def coins_input(largest):
    # k coins cover the target: use q copies of M-31, r copies of M-1 and
    # eight copies of M. The combined deficit from k*M is less than M,
    # so even k-1 copies of the largest coin cannot reach the target.
    deficit = largest // 2
    q, r = divmod(deficit, 31)
    count = q + r + 8
    target = count * largest - deficit
    coins = [1, largest // 5, largest // 3, largest - 31, largest - 1, largest]
    return f"{target} {len(coins)}\n" + ' '.join(map(str, coins)) + '\n', count


def cases():
    """Input map keyed by case name. Size is vertices, first-string length, or largest coin."""
    catalog = {}
    families = [
        ('paths', '20011', ['radix', 'block8'], [853, 4993, 24007], paths_input),
        ('edit', '2879', ['block-myers', 'one-row'], [257, 1283, 4609], edit_input),
        ('coins', '3610093', ['residue', 'bundles'], [449, 2437, 12011], coins_input),
    ]
    for family, problem, solvers, sizes, generate in families:
        for scale, size in zip(('small', 'medium', 'large'), sizes):
            stdin, answer = generate(size)
            catalog[f'{family}-{scale}'] = dict(
                family=family, problem=problem, scale=scale, size=size,
                stdin=stdin, expected_stdout=f'{answer}\n', solvers=solvers.copy(),
            )
    return catalog


def export(directory, catalog):
    inputs = directory / 'inputs'
    inputs.mkdir(parents=True, exist_ok=True)
    manifest = []
    for name, row in catalog.items():
        data = row['stdin'].encode('ascii')
        (inputs / name).write_bytes(data)
        for solver in row['solvers']:
            manifest.append(dict(
                case=name, solver=solver, problem=row['problem'], size=row['scale'],
                input_size=row['size'], input_sha256=hashlib.sha256(data).hexdigest(),
                stdout_sha256=hashlib.sha256(row['expected_stdout'].encode('ascii')).hexdigest(),
            ))
    (directory / 'corpus.json').write_text(
        json.dumps({'cases': manifest}, indent=2, sort_keys=True) + '\n', encoding='ascii')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output_directory', type=Path)
    export(parser.parse_args().output_directory, cases())
