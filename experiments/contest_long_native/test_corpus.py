"""Cross-check long input generators and their oracles at small sizes."""

import heapq
from collections import deque
from random import Random
import unittest

import corpus


class OraclesTest(unittest.TestCase):
    def test_lcs(self):
        data, expected = corpus.lcs(Random(41), 129, 97)
        a, b = data.split()
        row = [0] * (len(b) + 1)
        for char in a:
            next_row = [0]
            for i, symbol in enumerate(b):
                next_row.append(row[i] + 1 if char == symbol else max(next_row[-1], row[i + 1]))
            row = next_row
        self.assertEqual(int(expected), row[-1])

    def test_convolution(self):
        data, expected = corpus.convolution(Random(42), 61, 83)
        _, a, b = data.splitlines()
        x, y = list(map(int, a.split())), list(map(int, b.split()))
        product = [0] * (len(x) + len(y) - 1)
        for i, v in enumerate(x):
            for j, w in enumerate(y):
                product[i + j] += v * w
        self.assertEqual(list(map(int, expected.split())), product)

    def test_grid(self):
        for h, w in ((31, 28), (28, 31)):
            data, expected = corpus.grid(Random(43), h, w)
            board = data.splitlines()[1:]
            distances = {(0, 0): 0}
            queue = deque(distances)
            while queue:
                y, x = queue.popleft()
                for row, column in ((y + 1, x), (y, x + 1), (y - 1, x), (y, x - 1)):
                    cell = (row, column)
                    if (0 <= row < h and 0 <= column < w and board[row][column] == ord(".")
                            and cell not in distances):
                        distances[cell] = distances[y, x] + 1
                        queue.append(cell)
            self.assertEqual(list(map(int, expected.split())), [distances[h - 1, w - 1], len(distances)])

    def test_coins(self):
        data, expected = corpus.coins(Random(44), 10001, 19)
        target, _, *coins = map(int, data.split())
        dp = [0] + [target + 1] * target
        for coin in coins:
            for i in range(coin, target + 1):
                dp[i] = min(dp[i], dp[i - coin] + 1)
        self.assertEqual(int(expected), dp[target])

    def test_paths(self):
        data, expected = corpus.paths(Random(45), 171, 4)
        lines = data.splitlines()
        n, count = map(int, lines[0].split())
        graph = [[] for _ in range(n + 1)]
        self.assertEqual(len(lines) - 1, count)
        for edge in lines[1:]:
            u, v, w = map(int, edge.split())
            graph[u].append((v, w))
        distances = {1: 0}
        queue = [(0, 1)]
        while queue:
            dist, u = heapq.heappop(queue)
            if distances[u] == dist:
                for v, w in graph[u]:
                    if v not in distances or dist + w < distances[v]:
                        distances[v] = dist + w
                        heapq.heappush(queue, (dist + w, v))
        self.assertEqual(list(map(int, expected.split())), [distances[n], len(distances), sum(distances.values())])

    def test_wall(self):
        data, expected = corpus.wall(Random(46), 41, 650)
        lines = data.splitlines()
        n, count = map(int, lines[0].split())
        self.assertEqual(len(lines) - 1, count)
        heights = [0] * n
        for line in lines[1:]:
            op, a, b, h = map(int, line.split())
            for i in range(a, b + 1):
                heights[i] = (max if op == 1 else min)(heights[i], h)
        self.assertEqual(list(map(int, expected.split())), heights)


if __name__ == "__main__":
    unittest.main()
